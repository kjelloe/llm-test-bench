"""llama-server backend: process manager + OpenAI-compatible chat client.

Exposes chat() and unload_model() with the same signatures as ollama_client
so bench.py can select either backend at startup without changing call sites.

One llama-server process per benchmark run. The server is started (or restarted)
by LlamaServerManager.ensure() before each task when the model or ctx-size changes.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
from collections import deque
import urllib.error
import urllib.request
from pathlib import Path

from lib.model_config import ModelConfig
from lib.ollama_client import OllamaError, OllamaMetrics, OllamaResponse

# model file uses short/intuitive names; map to actual llama-server CLI flag names
_PARAM_NAME_MAP: dict[str, str] = {
    "ngl": "n-gpu-layers",
}

# flags stored as boolean True in model files but requiring an explicit value in newer
# llama-server builds (e.g. --flash-attn on instead of bare --flash-attn)
_BOOL_EMIT_VALUE: dict[str, str] = {
    "flash-attn": "on",
}

# llama.cpp 14a9d09f7 (2026-09-09) removed --no-mmap in favour of --load-mode. Builds from before
# --load-mode existed (release 10094, the unsloth qwen4exp fork) only know the legacy flag, and the
# pinned 67a17c17c knows both, so the binary's own --help decides which one to emit.
_LOAD_MODE_EQUIV: dict[str, str] = {
    "no-mmap": "none",
}
_load_mode_support: dict[str, bool] = {}


def _supports_load_mode(bin_path: str) -> bool:
    """True if this llama-server build has --load-mode (checked once per binary)."""
    if bin_path not in _load_mode_support:
        try:
            out = subprocess.run([bin_path, "--help"], capture_output=True, text=True, timeout=60)
            _load_mode_support[bin_path] = "--load-mode" in out.stdout + out.stderr
        except (OSError, subprocess.TimeoutExpired):
            # Keep the legacy flag; a missing binary then fails loudly when the server starts.
            _load_mode_support[bin_path] = False
    return _load_mode_support[bin_path]


def _bool_flag(cli_key: str, bin_path: str) -> list[str]:
    """CLI arguments for a parameter set to True (bare key) in a model file."""
    if cli_key in _LOAD_MODE_EQUIV and _supports_load_mode(bin_path):
        return ["--load-mode", _LOAD_MODE_EQUIV[cli_key]]
    if cli_key in _BOOL_EMIT_VALUE:
        return ["--" + cli_key, _BOOL_EMIT_VALUE[cli_key]]
    return ["--" + cli_key]

# Default 8099, not llama-server's own 8080: ~/GIT/llm-service-provider's gateway binds 8080 and is
# often up on this rig (collision confirmed 2026-09-24; default moved 2026-10-08). Nothing outside
# this harness talks to the llama-server it spawns. Overridable with LLAMA_SERVER_PORT.
_PORT = int(os.environ.get("LLAMA_SERVER_PORT", "8099"))
_BASE_URL = f"http://127.0.0.1:{_PORT}"
_HEALTH_URL = f"{_BASE_URL}/health"


def _wait_port_free(port: int, timeout: float = 8.0) -> None:
    """Block until the TCP port is no longer in use (or timeout expires)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.1)
            try:
                s.connect(("127.0.0.1", port))
            except (ConnectionRefusedError, socket.timeout, OSError):
                return  # port is free
        time.sleep(0.3)


def missing_gguf_files(cfgs: list[ModelConfig], models_dir: str) -> list[str]:
    """GGUF paths that don't exist, so a multi-model run can fail before any model runs
    instead of aborting halfway (only the first file of a split GGUF is checked)."""
    return [str(Path(models_dir) / c.gguf_file) for c in cfgs
            if c.gguf_file and not (Path(models_dir) / c.gguf_file).exists()]


class LlamaServerManager:
    """Manages a single llama-server subprocess for the duration of a benchmark run."""

    def __init__(self, models_dir: str, bin_path: str = "llama-server",
                 debug: bool = False, single_gpu_index: int = -1) -> None:
        self.models_dir = Path(models_dir)
        self.bin_path = bin_path
        self.debug = debug
        self.single_gpu_index = single_gpu_index
        self._proc: subprocess.Popen | None = None
        self._stop_lock = threading.Lock()  # stop() runs from the stall-watch thread too
        self._current_model: str | None = None
        self._current_ctx: int = 0
        self._stderr_tail: deque[str] = deque(maxlen=200)

    @property
    def base_url(self) -> str:
        return _BASE_URL

    def needs_restart(self, cfg: ModelConfig, ctx_size: int) -> bool:
        return (
            self._proc is None
            or self._proc.poll() is not None
            or self._current_model != cfg.ollama_name
            or ctx_size > self._current_ctx
        )

    def ensure(self, cfg: ModelConfig, ctx_size: int,
               num_threads: int | None = None, startup_timeout: int = 600) -> None:
        """Start or restart the server if model changed or ctx grew. No-op if already suitable."""
        if not self.needs_restart(cfg, ctx_size):
            return
        self.stop()
        self._start(cfg, ctx_size, num_threads=num_threads, startup_timeout=startup_timeout)

    def crash_report(self, dropped: bool = False) -> str | None:
        """What the server said when a request failed: its exit code and last stderr lines if it died, or, with
        dropped=True (the connection closed mid-request), its last stderr lines while it still runs. None otherwise.

        "Remote end closed connection" alone does not say why (t34 2026-10-30, qwen3.8-flash-next-ad; t38 2026-11-01,
        DeepSeek-V4.1 on python_fastapi_endpoint, where the server kept running); startup failures already report this."""
        if self._proc is None:
            return None
        alive = self._proc.poll() is None
        if alive and not dropped:
            return None
        time.sleep(0.2)  # let the drain thread take the last lines
        tail = "".join(self._stderr_tail).strip() if not self.debug else ""
        head = ("llama-server still running after the connection dropped" if alive
                else f"llama-server exited with code {self._proc.returncode}")
        return head + (f"\n--- stderr ---\n{tail[-2000:]}" if tail else "")

    def stop(self) -> None:
        """Terminate the running server. No-op if not running. Safe to call from two threads at once."""
        with self._stop_lock:
            proc = self._proc
            if proc is None:
                return
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            if not self.debug and proc.stderr:
                try:
                    proc.stderr.close()
                except Exception:
                    pass
            self._proc = None
            self._current_model = None
            self._current_ctx = 0
        _wait_port_free(_PORT)

    def _start(self, cfg: ModelConfig, ctx_size: int,
               num_threads: int | None = None, startup_timeout: int = 600) -> None:
        # Fail loudly if something else already answers on our port — otherwise _wait_ready's
        # health check succeeds against that foreign server immediately, and every task then
        # fails with a misleading "model 'None' not found" instead of a clear startup error.
        # Any HTTP answer means the port is taken: the llm-service-provider gateway answers 503
        # while its backend is down, and HTTPError (a URLError subclass) must not read as "free".
        occupied = False
        try:
            with urllib.request.urlopen(_HEALTH_URL, timeout=1):
                occupied = True
        except urllib.error.HTTPError:
            occupied = True
        except (urllib.error.URLError, TimeoutError, ConnectionRefusedError):
            pass  # port free, as expected
        if occupied:
            raise RuntimeError(
                f"Port {_PORT} is already serving something else (not started by this "
                "run) — refusing to start here, since requests would silently hit the "
                "wrong server. Check ~/GIT/llm-service-provider/status.sh (its gateway "
                "binds :8080, this harness defaults to :8099) or set LLAMA_SERVER_PORT to a free port."
            )
        if not cfg.gguf_file:
            raise ValueError(
                f"Model {cfg.ollama_name!r} has no GGUF file configured — "
                "required for llama-server backend"
            )
        gguf_path = self.models_dir / cfg.gguf_file
        if not gguf_path.exists():
            raise FileNotFoundError(f"GGUF file not found: {gguf_path}")

        cmd = [
            self.bin_path,
            "-m", str(gguf_path),
            "--ctx-size", str(ctx_size),
            "--port", str(_PORT),
            "--host", "127.0.0.1",
        ]
        if num_threads and num_threads > 0:
            cmd.extend(["--threads", str(num_threads)])
        cmd.extend(order_args(cfg.params))
        params = dict(cfg.params)
        if isinstance(params.get("mmproj"), str) and not Path(params["mmproj"]).is_absolute():
            params["mmproj"] = str(self.models_dir / params["mmproj"])   # beside the GGUFs, like the model file's gguf
        cmd.extend(param_args(params, self.bin_path, single_gpu=self.single_gpu_index >= 0))

        # single_gpu_index: pin the subprocess to one CUDA device.
        # CUDA_VISIBLE_DEVICES is already exported by run.sh so this is redundant for the
        # common path, but setting it explicitly here keeps llama-server correct even when
        # bench.py is called directly without run.sh.
        env = None
        if self.single_gpu_index >= 0:
            env = dict(os.environ)
            env["CUDA_VISIBLE_DEVICES"] = str(self.single_gpu_index)

        # debug=True: inherit terminal so output streams live; useful for startup diagnosis.
        # debug=False: capture stderr so it can be shown on crash/timeout.
        stderr = None if self.debug else subprocess.PIPE
        self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=stderr, env=env)
        if stderr is not None:
            self._stderr_tail = _drain(self._proc.stderr)
        self._current_model = cfg.ollama_name
        self._current_ctx = ctx_size
        try:
            self._wait_ready(startup_timeout)
        except Exception:
            self._current_model = None
            self._current_ctx = 0
            raise

    def _wait_ready(self, timeout: int) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                msg = "llama-server exited unexpectedly during startup"
                if not self.debug:
                    time.sleep(0.2)  # let the drain thread take the last lines
                    stderr_out = "".join(self._stderr_tail).strip()
                    if stderr_out:
                        msg += f"\n--- stderr ---\n{stderr_out[-2000:]}"
                raise RuntimeError(msg)
            try:
                with urllib.request.urlopen(_HEALTH_URL, timeout=2) as r:
                    data = json.loads(r.read())
                    if data.get("status") == "ok":
                        return
            except Exception:
                pass
            time.sleep(1)
        self.stop()
        raise TimeoutError(f"llama-server did not become ready within {timeout}s")


def param_args(params: dict, bin_path: str, single_gpu: bool = False) -> list[str]:
    """Model-file params as llama-server flags. A value is passed as one argument, so a JSON value such as
    chat_template_kwargs={"reasoning_effort":"no_think"} arrives intact; `|` stands for a comma (tensor_split=1|1)."""
    args: list[str] = []
    for key, val in params.items():
        if single_gpu and key == "tensor_split":
            # tensor_split is meaningless (and would error) when only one GPU is visible
            continue
        cli_key = _PARAM_NAME_MAP.get(key, key.replace("_", "-"))
        if val is True:
            args.extend(_bool_flag(cli_key, bin_path))
        else:
            args.extend(["--" + cli_key, str(val).replace("|", ",")])
    return args


def order_independent() -> bool:
    """Since 2026-10-14 the default (BENCH_ORDER_INDEPENDENT=0 restores the old behaviour): one server slot and no prompt
    cache. With llama-server's defaults (4 slots on one unified KV cache, prompts cached) a request's cell layout and
    batching depend on the requests before it, and with them the floating-point reduction order, so a close-call task can
    flip with the task order (gpt-oss:120b node_paratrooper, 2026-10-13). Single requests are no slower this way."""
    return os.environ.get("BENCH_ORDER_INDEPENDENT", "1") != "0"


def order_args(params: dict) -> list[str]:
    """--parallel 1 unless order independence is off or the model file sets parallel itself."""
    return ["--parallel", "1"] if order_independent() and "parallel" not in params else []


def cache_prompt() -> bool:
    """BENCH_CACHE_PROMPT=1/0 overrides; otherwise the prompt cache is on only when order independence is off."""
    explicit = os.environ.get("BENCH_CACHE_PROMPT")
    if explicit in ("0", "1"):
        return explicit == "1"
    return not order_independent()


def _drain(pipe) -> deque[str]:
    """Read the server's stderr for as long as it is open, keeping the last 200 lines for crash messages.
    Without a reader the pipe fills (64 KB) after a few dozen requests' logging and llama-server blocks
    mid-request on the write, idle, until the client times out (2026-10-14, 64 tasks into one session)."""
    tail: deque[str] = deque(maxlen=200)

    def _worker() -> None:
        for line in iter(pipe.readline, b""):
            tail.append(line.decode(errors="replace"))

    threading.Thread(target=_worker, daemon=True, name="llama-server-stderr").start()
    return tail


def _parse_body(body: dict, elapsed_ns: int) -> OllamaResponse:
    """Parse an OpenAI-compatible /v1/chat/completions response dict."""
    choice = (body.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content       = msg.get("content")           or ""
    thinking      = msg.get("reasoning_content") or ""
    finish_reason = choice.get("finish_reason")  or ""
    # Thinking models on llama-server return reasoning in reasoning_content and
    # the actual answer in content. When the model exhausts its token budget
    # inside the reasoning phase, content arrives empty. Fall back so that
    # BEGIN_FILE blocks produced during reasoning are not silently discarded.
    if not content and thinking:
        content  = thinking
        thinking = ""

    usage = body.get("usage") or {}
    prompt_tokens      = usage.get("prompt_tokens", 0)
    completion_tokens  = usage.get("completion_tokens", 0)

    timings         = body.get("timings") or {}
    predicted_ms    = timings.get("predicted_ms")
    predicted_per_s = timings.get("predicted_per_second")
    prompt_ms       = timings.get("prompt_ms")
    # Prefer predicted_per_second (server-native tok/s) because predicted_ms can be
    # 0.0 for very short generations during long prefill, which causes a spurious
    # fallback to wall-clock time and misleadingly low rates on context tasks.
    if predicted_per_s and predicted_per_s > 0 and completion_tokens > 0:
        eval_duration_ns        = int(completion_tokens / predicted_per_s * 1e9)
        prompt_eval_duration_ns = int((prompt_ms or 0) * 1e6)
    elif predicted_ms is not None and predicted_ms > 0:
        eval_duration_ns        = int(predicted_ms * 1e6)
        prompt_eval_duration_ns = int((prompt_ms or 0) * 1e6)
    else:
        eval_duration_ns        = elapsed_ns
        prompt_eval_duration_ns = 0

    return OllamaResponse(
        content=content,
        thinking=thinking,
        finish_reason=finish_reason,
        metrics=OllamaMetrics(
            prompt_eval_count=prompt_tokens,
            eval_count=completion_tokens,
            prompt_eval_duration=prompt_eval_duration_ns,
            eval_duration=eval_duration_ns,
            total_duration=elapsed_ns,
        ),
    )


def chat(
    base_url: str,
    model: str,                   # unused: llama-server is single-model per process
    messages: list[dict],
    num_ctx: int = 8192,          # unused: set at server startup via LlamaServerManager
    temperature: float = 0.0,
    seed: int = 1,
    num_predict: int = 400,
    timeout: int = 300,
    think: bool = False,          # Qwen3: enables thinking via chat_template_kwargs (requires GGUF with enable_thinking in template)
    thinking_budget: int | None = None,  # Qwen3: cap thinking tokens; None = unlimited
    num_thread: int | None = None,  # unused: set at server startup
    keep_alive: str | int | None = None,  # unused: no Ollama keep_alive concept
) -> OllamaResponse:
    url = base_url.rstrip("/") + "/v1/chat/completions"
    payload: dict = {
        "messages": messages,
        "temperature": temperature,
        "seed": seed,
        "max_tokens": num_predict,
        "stream": False,
        # Explicit deterministic sampling — do not rely on llama-server defaults
        # matching Ollama's defaults (they differ in top_k and repeat_penalty).
        "top_p": 1.0,
        "top_k": 1,
        "repeat_penalty": 1.0,
    }
    if not cache_prompt():
        payload["cache_prompt"] = False
    # Always send enable_thinking explicitly so Qwen3 GGUFs (which default to thinking-enabled)
    # are deterministically controlled. think=False → disable; think=True → enable.
    # Other models ignore unknown template variables.
    # Note: assistant prefill is INCOMPATIBLE with enable_thinking — never combine them.
    kwargs: dict = {"enable_thinking": think}
    if think and thinking_budget is not None:
        kwargs["thinking_budget"] = thinking_budget
    payload["chat_template_kwargs"] = kwargs
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t_start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise OllamaError(f"HTTP {exc.code}: {exc.read().decode()[:200]}") from exc
    except urllib.error.URLError as exc:
        raise OllamaError(f"URL error: {exc.reason}") from exc
    except TimeoutError as exc:
        raise OllamaError(f"Timed out after {timeout}s") from exc
    except (ConnectionError, OSError) as exc:
        raise OllamaError(f"Connection error (server crash/OOM?): {exc}") from exc

    elapsed_ns = int((time.monotonic() - t_start) * 1e9)
    return _parse_body(body, elapsed_ns)


def unload_model(base_url: str, model: str, timeout: int = 30) -> None:
    """No-op: lifecycle is managed by LlamaServerManager.stop()."""
    pass
