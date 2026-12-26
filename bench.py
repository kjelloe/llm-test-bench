#!/usr/bin/env python3
"""CLI runner for the Ollama / llama-server coding benchmark."""

import argparse
import functools
import json
import os
import shutil
import threading
import time
from pathlib import Path

from lib.gpu_monitor import get_gpu_snapshot, launch_peak_poller, launch_stall_watch, wait_for_gpu_idle
from lib.hw_snapshot import get_hw_snapshot
from lib.ollama_client import OllamaError
from lib.parsing import parse_file_blocks, validate_edits
from lib.reporting import print_comparison_table, print_summary, write_results
from lib.tasks import BUILTIN_TASKS, DEFAULT_TASKS, TASK_MAP, TASK_GROUPS, Task, build_prompt, export_task, image_parts, missing_requirements, prepare_workdir, run_setup, run_tests, run_tests_scored, tmp_space_short


def _safe_model_name(model: str) -> str:
    return model.replace(":", "_").replace("/", "_").replace(" ", "_")


def _write_model_checkpoint(checkpoint_dir: Path, model: str, records: list[dict]) -> None:
    path = checkpoint_dir / f"{_safe_model_name(model)}.json"
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(records, f)
        print(f"  [checkpoint] {model!r} saved ({len(records)} records) → {path.name}")
    except Exception as exc:
        print(f"  [checkpoint] WARNING: could not save {model!r}: {exc}")


def _ctx_full(finish_reason: str | None, eval_count: int, num_predict: int) -> bool:
    """The answer stopped at the context's end, not at the answer budget (t144: --num-predict 48000 with a task's 24,576
    context cut 17 of 32 answers at 14-29k tokens; they read as budget overruns)."""
    return finish_reason == "length" and eval_count < num_predict - 5


def _answer_room_warnings(tasks, num_ctx: int, num_predict: int) -> list[str]:
    """Tasks whose context leaves the answer budget no room beside a small prompt (4,096 tokens)."""
    out = []
    for t in tasks:
        ctx = max(num_ctx, t.num_ctx) if t.num_ctx else num_ctx
        if num_predict + 4096 > ctx:
            out.append(f"{t.id} (ctx {ctx})")
    return out


def _no_blocks_detail(resp, num_predict: int) -> str:
    """Build a diagnostic string for NO_BLOCKS failures."""
    truncated = resp.metrics.eval_count >= num_predict - 5
    parts = []
    if resp.thinking:
        parts.append(f"[thinking: {resp.thinking[:120].replace(chr(10), ' ')}…]")
    raw = resp.content
    if raw:
        snippet = raw[:200] if len(raw) <= 200 else raw[:100] + "\n…\n" + raw[-100:]
        parts.append(snippet)
    if truncated and not raw:
        parts.append(f"[response empty — all {resp.metrics.eval_count} tokens used for thinking]")
    return "\n".join(parts) if parts else "(empty response)"


def _same_machine(url: str) -> bool:
    """MLX inference runs on macOS only, so a harness on another OS is never the inference host — even at 127.0.0.1,
    which is then the end of an SSH tunnel."""
    import platform
    from urllib.parse import urlparse
    return platform.system() == "Darwin" and (urlparse(url).hostname or "") in ("localhost", "127.0.0.1", "::1")


def mlx_order_independent(records: list[dict]) -> bool | None:
    """Verified, not assumed: True when no MLX answer reused another request's prompt cache (usage.cached_tokens = 0),
    False when one did, None when the server reported no cache counts."""
    cached = [r["backend_notes"]["cached_prompt_tokens"] for r in records
              if "cached_prompt_tokens" in (r.get("backend_notes") or {})]
    return None if not cached else not any(cached)


def _finished_thread() -> threading.Thread:
    t = threading.Thread(target=lambda: None)
    t.start()
    return t

def has_vision(args, cfg) -> bool:
    """Image input: llama-server loads a vision projector (mmproj= in the model file); other backends say so with --vision."""
    if args.backend == "llama-server":
        return bool(cfg and cfg.params.get("mmproj"))
    return bool(args.vision)


def run_one(
    model: str,
    task: Task,
    client_url: str,
    num_ctx: int,
    temperature: float,
    seed: int,
    num_predict: int,
    model_timeout: int,
    chat_fn,
    think: bool = False,
    keep_workdir: bool = False,
    num_thread: int | None = None,
    gpu_before: dict | None = None,
    gpu_after: dict | None = None,
    backend: str = "ollama",
    is_thinking: bool = False,
    on_stall=None,
    stall_s: float = 0,
) -> dict:
    record: dict = {
        "model": model,
        "backend": backend,
        "task": task.id,
        "baseline_failed": None,
        "baseline_rc": None,
        "edit_parse_ok": False,
        "edit_policy_ok": False,
        "tests_pass": False,
        "test_score": None,     # partial credit: {passed, total, score, weighted}; see lib/test_results.py
        "build_errors": None,   # C# compile errors: {errors, codes, unity}; see lib/test_results.py
        "response_truncated": False,
        "ctx_truncated": False,
        "ctx_full": False,
        "finish_reason": "",
        "response_snippet": None,
        "response_tail": None,
        "slow": False,
        "edited_files": [],
        "error_kind": None,
        "error_detail": None,
        "metrics": {},
        "tok_per_s": 0.0,
        "wall_s": 0.0,
        "kv_cache": None,
    }
    wall_start = time.monotonic()
    workdir = prepare_workdir(task)
    try:
        # --- setup ---
        if task.setup_cmd:
            ok, out = run_setup(task, workdir)
            if not ok:
                record["error_kind"] = "TOOL_ERROR"
                record["error_detail"] = f"setup failed: {out}"
                return record

        # --- baseline verification ---
        baseline_pass, baseline_out = run_tests(task, workdir)
        record["baseline_rc"] = 0 if baseline_pass else 1
        record["baseline_failed"] = not baseline_pass
        if baseline_pass:
            record["error_kind"] = "BASELINE_PASSED_INVALID_TASK"
            record["error_detail"] = baseline_out
            return record

        # --- model call ---
        prompt = build_prompt(task, workdir)
        effective_num_ctx = max(num_ctx, task.num_ctx) if task.num_ctx else num_ctx
        effective_num_predict = max(num_predict, task.min_predict) if task.min_predict else num_predict
        # Task overrides only ever raise the limit (slow context tasks), never undercut --model-timeout.
        effective_timeout = max(model_timeout, task.model_timeout) if task.model_timeout else model_timeout
        # MLX infers on another machine (or on Apple unified memory): local NVIDIA telemetry would describe the wrong host
        local_gpu = backend not in ("mlx", "openrouter")
        vram_pre = get_gpu_snapshot() if local_gpu else None   # before prompt eval — weights loaded, no KV cache yet
        stop_poll = threading.Event()
        poll_thread, snap_holder = launch_peak_poller(stop_poll) if local_gpu else (_finished_thread(), [])
        stall_thread, stalled = launch_stall_watch(stop_poll, stall_s, on_stall) if on_stall else (None, [])
        try:
            # Use "After your reasoning..." only when we're actually asking the model to think.
            # is_thinking=True with think=False (llama-server no --think) → thinking is disabled
            # via enable_thinking:false, so use the plain system message.
            _system_msg = (
                "After your reasoning, output ONLY BEGIN_FILE/END_FILE blocks. "
                "No markdown, no prose, no explanation."
                if (is_thinking and think) else
                "Output ONLY BEGIN_FILE/END_FILE blocks. No markdown, no prose, no explanation."
            )
            _user = [{"type": "text", "text": prompt}] + image_parts(task, workdir) if task.images else prompt
            _messages = [
                {"role": "system", "content": _system_msg},
                {"role": "user", "content": _user},
            ]
            resp = chat_fn(
                base_url=client_url,
                model=model,
                messages=_messages,
                num_ctx=effective_num_ctx,
                temperature=temperature,
                seed=seed,
                num_predict=effective_num_predict,
                timeout=effective_timeout,
                think=think,
                thinking_budget=task.thinking_budget,
                num_thread=num_thread,
            )
        except OllamaError as exc:
            stop_poll.set()
            poll_thread.join(timeout=2.0)
            err_str = str(exc)
            # llama-server returns HTTP 400 with "exceed_context_size_error" when the
            # server silently capped --ctx-size below our request (e.g. VRAM limit).
            # Treat this the same as Ollama's silent ctx downgrade.
            if "exceed_context_size_error" in err_str or "exceeds the available context size" in err_str:
                record["error_kind"] = "CTX_TRUNCATED"
            else:
                record["error_kind"] = "TOOL_ERROR"
            record["error_detail"] = err_str[:500]
            if stalled:
                # the watchdog stopped the server: a hang, not a capability result (statistics leave it out)
                record["stalled"] = True
                record["error_detail"] = (f"STALLED: every GPU idle for {stalled[0]:.0f}s with the request open; "
                                          f"server stopped by the watchdog. " + record["error_detail"])[:500]
            record["gpu_snapshots"] = {"before_load": gpu_before, "after_load": gpu_after, "peak_during_gen": None}
            return record
        vram_post = get_gpu_snapshot() if local_gpu else None  # after full inference — weights + KV cache
        stop_poll.set()
        poll_thread.join(timeout=2.0)
        peak_snap = snap_holder[0] if snap_holder else None
        record["gpu_snapshots"] = {
            "before_load": gpu_before,
            "after_load": gpu_after,
            "peak_during_gen": peak_snap,
        } if local_gpu else None
        if resp.backend_notes:
            record["backend_notes"] = resp.backend_notes

        m = resp.metrics
        record["metrics"] = {
            "num_ctx": effective_num_ctx,
            "prompt_eval_count": m.prompt_eval_count,
            "eval_count": m.eval_count,
            "prompt_eval_duration_ms": round(m.prompt_eval_duration / 1e6, 1),
            "eval_duration_ms": round(m.eval_duration / 1e6, 1),
            "total_duration_ms": round(m.total_duration / 1e6, 1),
        }
        record["tok_per_s"] = round(m.tok_per_s, 1)
        if resp.backend_notes.get("decode_timing") == "unavailable":
            # only the end-to-end time is known; tok_per_s stays 0 rather than tokens over request time
            record["metrics"]["prompt_eval_duration_ms"] = record["metrics"]["eval_duration_ms"] = None
        # Detect silent num_ctx downgrade: Ollama may cap the context below our request
        # when VRAM is insufficient. Actual chars/token for this workload is ~3-4, so
        # len(prompt)//5 is a conservative floor. Using //4 caused false positives on
        # small code prompts where the actual ratio is ~4.1 chars/token.
        # 0 = the backend reported no usage (unknown), not a truncated prompt
        record["ctx_truncated"] = 0 < m.prompt_eval_count < len(prompt) // 5

        total_kv_tokens = m.prompt_eval_count + m.eval_count
        kv_delta_mb: int | None = None
        kv_mb_per_1k: float | None = None
        if vram_pre and vram_post and total_kv_tokens > 0:
            kv_delta_mb = max(0, vram_post["vram_used_mb"] - vram_pre["vram_used_mb"])
            if kv_delta_mb > 0:
                kv_mb_per_1k = round(kv_delta_mb / total_kv_tokens * 1000, 1)
        record["kv_cache"] = {
            "vram_before_mb": vram_pre["vram_used_mb"] if vram_pre else None,
            "vram_after_mb": vram_post["vram_used_mb"] if vram_post else None,
            "delta_mb": kv_delta_mb,
            "prompt_tokens": m.prompt_eval_count,
            "gen_tokens": m.eval_count,
            "total_tokens": total_kv_tokens,
            "kv_mb_per_1k_tokens": kv_mb_per_1k,
            "gpu_util_peak": peak_snap["gpu_util"] if peak_snap else None,
            "mem_bw_util_peak": peak_snap["mem_bandwidth_util"] if peak_snap else None,
        }
        record["response_truncated"] = m.eval_count >= effective_num_predict - 5
        record["finish_reason"] = resp.finish_reason
        record["ctx_full"] = _ctx_full(resp.finish_reason, m.eval_count, effective_num_predict)
        # Save a snippet of the raw model output for post-hoc debugging
        raw = resp.content
        record["response_snippet"] = (raw[:300] if len(raw) <= 300 else raw[:150] + "\n…\n" + raw[-150:])
        record["response_tail"] = raw[-500:] if len(raw) > 500 else None

        # --- parse edits ---
        edits = parse_file_blocks(resp.content)
        record["edit_parse_ok"] = bool(edits)
        if not edits:
            record["error_kind"] = "CTX_TRUNCATED" if record["ctx_truncated"] else "NO_BLOCKS"
            record["error_detail"] = _no_blocks_detail(resp, effective_num_predict)
            return record

        # --- policy check ---
        violations = validate_edits(edits, task.editable_files)
        record["edit_policy_ok"] = not violations
        if violations:
            record["error_kind"] = "EDITED_NONEDITABLE_FILE"
            record["error_detail"] = "; ".join(violations)[:500]
            return record

        # --- apply edits ---
        for edit in edits:
            target = workdir / edit.path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(edit.content, encoding="utf-8")
        record["edited_files"] = [e.path for e in edits]

        # --- post-edit tests ---
        passed, out, score, build = run_tests_scored(task, workdir)
        record["tests_pass"] = passed
        record["test_score"] = score
        record["build_errors"] = build
        if not passed:
            record["error_kind"] = "TESTS_STILL_FAIL"
            record["error_detail"] = out

    finally:
        record["wall_s"] = round(time.monotonic() - wall_start, 2)
        if task.wall_time_budget_s and record.get("tests_pass") and record["wall_s"] > task.wall_time_budget_s:
            record["slow"] = True
        if keep_workdir:
            print(f"  workdir kept: {workdir}")
        else:
            shutil.rmtree(workdir, ignore_errors=True)

    return record


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark local LLMs on coding tasks (Ollama or llama-server)")
    parser.add_argument("--models", nargs="+", default=None, metavar="MODEL",
                        help="Required unless --export-task is given")
    parser.add_argument("--export-task", default=None, metavar="TASK_ID",
                        help=f"Write a shareable copy of one task (TASK.md + PROMPT.txt + starting "
                             f"files) to --export-dir and exit, without running any model. "
                             f"Choices: {', '.join(TASK_MAP)}")
    parser.add_argument("--export-dir", default=None, metavar="PATH",
                        help="Destination for --export-task (default: ./exports/<task_id>/)")
    parser.add_argument("--list-tasks", action="store_true",
                        help="Print all task IDs (id, difficulty, group, description) and exit")
    _task_sel = parser.add_mutually_exclusive_group()
    _task_sel.add_argument(
        "--tasks", nargs="+", default=None, metavar="TASK_ID",
        help=f"Explicit task IDs (default: all). Choices: {', '.join(TASK_MAP)}",
    )
    _task_sel.add_argument(
        "--task-group", nargs="+", default=None, metavar="GROUP",
        help=(
            f"Task group shorthand; can combine multiple. "
            f"Groups: {', '.join(f'{g} ({len(v)} tasks)' for g, v in TASK_GROUPS.items())}"
        ),
    )
    parser.add_argument(
        "--backend", default=os.environ.get("BENCH_BACKEND", "ollama"),
        choices=["ollama", "llama-server", "vllm", "mlx", "openai-ext", "openrouter"],
        help="Inference backend (default: ollama; env: BENCH_BACKEND). mlx = an already-running mlx-lm server "
             "(--mlx-url), never started or stopped by the harness; openai-ext = an already-running OpenAI-compatible "
             "server on this machine's GPUs, e.g. Strata (--ext-url); openrouter = hosted models through OpenRouter "
             "(OPENROUTER_API_KEY in the environment or .env; several model IDs per run)",
    )
    parser.add_argument(
        "--mlx-url", default=os.environ.get("BENCH_MLX_URL"), metavar="URL",
        help="Base URL of a running mlx_lm.server, e.g. http://127.0.0.1:8085 through an SSH tunnel (--backend mlx; "
             "env: BENCH_MLX_URL). Keep it on a trusted network: mlx-lm's server is not built for exposure",
    )
    parser.add_argument(
        "--ext-url", default=os.environ.get("BENCH_EXT_URL"), metavar="URL",
        help="Base URL of a running OpenAI-compatible server for --backend openai-ext (env: BENCH_EXT_URL)",
    )
    parser.add_argument(
        "--ext-model", default=os.environ.get("BENCH_EXT_MODEL"), metavar="ID",
        help="Model id to request when the --ext-url server lists more than one (env: BENCH_EXT_MODEL)",
    )
    parser.add_argument(
        "--ext-label", default=os.environ.get("BENCH_EXT_LABEL"), metavar="TEXT",
        help="Engine and version serving --ext-url, recorded as the server, e.g. 'strata 0.1.48 abc1234' "
             "(env: BENCH_EXT_LABEL; required for --backend openai-ext)",
    )
    parser.add_argument(
        "--or-url", default=os.environ.get("BENCH_OR_URL", "https://openrouter.ai/api"), metavar="URL",
        help="OpenRouter base URL without /v1 (--backend openrouter; env: BENCH_OR_URL)",
    )
    parser.add_argument(
        "--or-provider", default=os.environ.get("BENCH_OR_PROVIDER"), metavar="JSON",
        help="OpenRouter provider preferences, sent as the request's `provider`, e.g. "
             "'{\"order\":[\"DeepInfra\"],\"allow_fallbacks\":false}' to pin a host (env: BENCH_OR_PROVIDER)",
    )
    parser.add_argument(
        "--or-reasoning-effort", default=os.environ.get("BENCH_OR_REASONING_EFFORT"), choices=["low", "medium", "high"],
        help="Reasoning on at this effort for every OpenRouter model (else reasoning follows --think / the model "
             "file's thinking flag)",
    )
    parser.add_argument(
        "--mlx-host-info", default=os.environ.get("BENCH_MLX_HOST_INFO"), metavar="PATH",
        help="JSON from mlx-host-info.sh run on the inference Mac (chip, memory, macOS, mlx/mlx-lm versions); "
             "recorded as hardware.inference_host.host (--backend mlx)",
    )
    parser.add_argument(
        "--model-file", default=os.environ.get("BENCH_MODEL_FILE"), metavar="PATH",
        help="models/*.txt / *.vllm file for GGUF/param lookup (required for llama-server and vllm; env: BENCH_MODEL_FILE)",
    )
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--num-ctx", type=int, default=int(os.environ.get("DEFAULT_CTX", "8192")))
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--num-predict", type=int, default=400,
                        help="Max tokens to generate. Use 1200+ for thinking models (default: 400)")
    parser.add_argument("--model-timeout", type=int, default=300,
                        help="HTTP request timeout in seconds (default: 300)")
    parser.add_argument("--startup-timeout", type=int, default=600,
                        help="Seconds to wait for llama-server to become ready (default: 600; large mlock models may need 300+)")
    parser.add_argument("--num-thread", type=int, default=10,
                        help="CPU threads for inference; 0 = let backend decide (default: 10)")
    parser.add_argument("--vision", action="store_true", default=False,
                        help="the served model takes image input (tasks with images run; else SKIPPED_ENV). "
                             "llama-server needs no flag: a model with mmproj= in its model file has vision")
    parser.add_argument("--think", action="store_true", default=False,
                        help="Enable thinking/reasoning mode (default: off). On llama-server and vLLM, without it every "
                             "request sends enable_thinking=false, so Qwen3-family models do not reason")
    parser.add_argument("--warmup", action="store_true", default=False,
                        help="Warm up each model before its first task (ollama only; default: off)")
    parser.add_argument("--single-gpu", type=int, default=-1, metavar="INDEX",
                        help="Run on a single GPU (device INDEX). Strips tensor_split from model params "
                             "and sets CUDA_VISIBLE_DEVICES for the llama-server subprocess. "
                             "-1 = use all GPUs (default). Usually set via gpu-mode.sh / .gpu-mode.")
    parser.add_argument("--set-power-limit", type=int, default=None, metavar="WATTS",
                        help="Set GPU power limit via 'sudo nvidia-smi -pl WATTS' before benchmarking")
    parser.add_argument("--out", default=None,
                        help="Output JSON file (default: output/results-YYYYMMDD-HHmmss.json)")
    parser.add_argument("--keep-workdirs", action="store_true",
                        help="Do not delete temp workdirs (useful for debugging)")
    parser.add_argument("--debug", action="store_true",
                        help="Stream server subprocess output live to the terminal instead of "
                             "buffering it (llama-server and vllm backends; useful for diagnosing "
                             "startup failures)")
    parser.add_argument("--checkpoint-dir", default=None, metavar="PATH",
                        help="Directory for per-model resume checkpoints; written after each model completes")
    args = parser.parse_args()

    if args.list_tasks:
        primary_group = {}
        for group, ids in TASK_GROUPS.items():
            if group in ("para", "spot"):  # 'para' duplicates 'l6'; 'spot' is a cross-cutting subset
                continue
            for task_id in ids:
                primary_group.setdefault(task_id, group)
        width = max(len(t.id) for t in BUILTIN_TASKS)
        group_width = max(len(g) for g in primary_group.values())
        for t in sorted(BUILTIN_TASKS, key=lambda t: (t.difficulty, t.id)):
            desc = t.description if len(t.description) <= 70 else t.description[:67] + "..."
            print(f"L{t.difficulty}  {t.id:<{width}}  [{primary_group.get(t.id, '?'):<{group_width}}]  {desc}")
        return

    if args.export_task:
        if args.export_task not in TASK_MAP:
            parser.error(f"Unknown task ID: {args.export_task!r}. Available: {sorted(TASK_MAP)}")
        dest = Path(args.export_dir) if args.export_dir else Path("exports") / args.export_task
        try:
            export_task(TASK_MAP[args.export_task], dest)
        except FileExistsError as e:
            parser.error(str(e))
        print(f"Exported {args.export_task!r} to {dest}/  (see TASK.md and PROMPT.txt)")
        return

    if args.models is None:
        parser.error("--models is required unless --export-task is given")

    if args.out is None:
        from datetime import datetime
        args.out = f"output/results-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"

    # Accept comma-separated values in addition to space-separated, e.g.
    # --tasks "a,b,c" or --tasks a,b c  (any mix)
    args.models = [m for tok in args.models for m in tok.split(",") if m]
    if args.tasks:
        args.tasks = [t for tok in args.tasks for t in tok.split(",") if t]
    if args.task_group:
        args.task_group = [g for tok in args.task_group for g in tok.split(",") if g]

    if args.task_group:
        unknown_groups = [g for g in args.task_group if g not in TASK_GROUPS]
        if unknown_groups:
            parser.error(
                f"Unknown task group(s): {unknown_groups}. "
                f"Available: {sorted(TASK_GROUPS)}"
            )
        selected_ids: set[str] = set()
        for g in args.task_group:
            selected_ids.update(TASK_GROUPS[g])
        tasks_to_run = [t for t in BUILTIN_TASKS if t.id in selected_ids]
    elif args.tasks:
        unknown = [t for t in args.tasks if t not in TASK_MAP]
        if unknown:
            parser.error(f"Unknown task IDs: {unknown}. Available: {sorted(TASK_MAP)}")
        tasks_to_run = [TASK_MAP[t] for t in args.tasks]
    else:
        tasks_to_run = DEFAULT_TASKS

    # ── Backend setup ─────────────────────────────────────────────────────────
    num_thread_opt = args.num_thread if args.num_thread > 0 else None
    llama_manager = None
    model_configs: dict = {}
    bin_path = ""
    models_dir = ""

    if args.backend == "llama-server":
        import shutil
        from lib.llama_server_client import LlamaServerManager, missing_gguf_files
        from lib.llama_server_client import chat as _chat_fn
        from lib.llama_server_client import unload_model as _unload_fn
        from lib.model_config import load_model_file

        models_dir = os.environ.get("LLAMA_MODELS_DIR", "")
        if not models_dir:
            parser.error("LLAMA_MODELS_DIR environment variable must be set for --backend llama-server")
        if not args.model_file:
            parser.error(
                "--model-file is required for --backend llama-server.\n"
                "  Pass it explicitly:  --model-file models/default.txt\n"
                "  Or set the env var:  export BENCH_MODEL_FILE=models/default.txt"
            )

        bin_path = os.environ.get("LLAMA_SERVER_BIN") or shutil.which("llama-server") or ""
        if not bin_path:
            parser.error(
                "llama-server binary not found on PATH.\n"
                "  Install llama.cpp:  https://github.com/ggerganov/llama.cpp/releases\n"
                "  Or point to the binary:  export LLAMA_SERVER_BIN=/path/to/llama-server"
            )

        cfgs = load_model_file(args.model_file)
        model_configs = {c.ollama_name: c for c in cfgs}
        missing = missing_gguf_files([model_configs[m] for m in args.models if m in model_configs], models_dir)
        if missing:
            parser.error("GGUF file(s) not found (fetch with ./fetch-hf.sh):\n  " + "\n  ".join(missing))
        llama_manager = LlamaServerManager(models_dir=models_dir, bin_path=bin_path,
                                            debug=args.debug, single_gpu_index=args.single_gpu)

    elif args.backend == "vllm":
        import shutil
        from lib.vllm_client import VLLMManager
        from lib.vllm_client import chat as _chat_fn
        from lib.vllm_client import unload_model as _unload_fn
        from lib.model_config import load_model_file

        models_dir = os.environ.get("LLAMA_MODELS_DIR", "")
        if not models_dir:
            parser.error("LLAMA_MODELS_DIR environment variable must be set for --backend vllm")
        if not args.model_file:
            parser.error(
                "--model-file is required for --backend vllm.\n"
                "  Pass it explicitly:  --model-file models/default.vllm\n"
                "  Or set the env var:  export BENCH_MODEL_FILE=models/default.vllm"
            )

        bin_path = os.environ.get("VLLM_BIN") or shutil.which("vllm") or ""
        if not bin_path:
            parser.error(
                "vllm binary not found on PATH.\n"
                "  Install vLLM:  .venv/bin/pip install vllm  (or run install.sh)\n"
                "  Or point to the binary:  export VLLM_BIN=/path/to/vllm"
            )

        cfgs = load_model_file(args.model_file)
        model_configs = {c.ollama_name: c for c in cfgs}
        llama_manager = VLLMManager(models_dir=models_dir, bin_path=bin_path, debug=args.debug)

    elif args.backend == "mlx":
        from lib import mlx_client
        from lib.mlx_client import chat as _chat_fn
        from lib.model_config import load_model_file

        if not args.mlx_url:
            parser.error("--mlx-url (or BENCH_MLX_URL) is required for --backend mlx: the URL of a running mlx_lm.server")
        if len(args.models) != 1:
            parser.error("--backend mlx takes exactly one model: an mlx-lm server serves the model it was started with")
        if args.model_file:
            model_configs = {c.ollama_name: c for c in load_model_file(args.model_file)}
            if args.models[0] not in model_configs:
                parser.error(f"Model {args.models[0]!r} not found in {args.model_file}")
        try:
            mlx_info = mlx_client.server_info(args.mlx_url)
        except OllamaError as exc:
            parser.error(f"MLX server not reachable: {exc}")
        mlx_cfg = model_configs.get(args.models[0])
        declared = (mlx_cfg.gguf_file if mlx_cfg and mlx_cfg.gguf_file not in (None, "-") else
                    mlx_cfg.hf_repo if mlx_cfg else None)
        listed = mlx_client.model_listed(declared, mlx_info["models"]) if declared else None
        if declared and not listed:
            print(f"  [mlx] WARNING: {declared!r} is not in the server's /v1/models listing; "
                  f"it may be serving another model")
        host_info = json.loads(Path(args.mlx_host_info).read_text()) if args.mlx_host_info else None
        mlx_inference_host = {
            "backend": "mlx",
            "endpoint": args.mlx_url,
            "same_machine_as_tests": _same_machine(args.mlx_url),
            "declared_model": declared,
            "declared_revision": mlx_cfg.params.get("revision") if mlx_cfg else None,
            "model_listed": listed,
            "server_health": mlx_info["health"],
            "host": host_info,   # None unless --mlx-host-info: then the inference hardware is not recorded
        }

    elif args.backend == "openai-ext":
        from lib import openai_ext_client
        from lib.openai_ext_client import chat as _chat_fn

        if not args.ext_url:
            parser.error("--ext-url (or BENCH_EXT_URL) is required for --backend openai-ext")
        if not args.ext_label:
            parser.error("--ext-label (or BENCH_EXT_LABEL) is required for --backend openai-ext: "
                         "name the engine and version serving it, e.g. 'strata 0.1.48 abc1234'")
        if len(args.models) != 1:
            parser.error("--backend openai-ext takes exactly one model: the server serves what it was started with")
        if args.model_file:
            from lib.model_config import load_model_file
            model_configs = {c.ollama_name: c for c in load_model_file(args.model_file)}
            if args.models[0] not in model_configs:
                parser.error(f"Model {args.models[0]!r} not found in {args.model_file}")
        try:
            ext_served = openai_ext_client.served_model(
                openai_ext_client.server_info(args.ext_url)["models"], args.ext_model)
        except OllamaError as exc:
            parser.error(f"openai-ext server: {exc}")
        # results keep the harness's model name; requests carry the id the server serves
        _chat_fn = functools.partial(openai_ext_client.chat_as, ext_served)

    elif args.backend == "openrouter":
        from lib import openai_ext_client
        from lib import openrouter_catalog as orc

        or_key = orc.api_key()
        if not or_key:
            parser.error("--backend openrouter needs OPENROUTER_API_KEY (environment or the repo's .env); "
                         "OPENAI_API_KEY is never used")
        or_provider = None
        if args.or_provider:
            try:
                or_provider = json.loads(args.or_provider)
            except json.JSONDecodeError as exc:
                parser.error(f"--or-provider is not JSON: {exc}")
        if args.model_file:
            from lib.model_config import load_model_file
            model_configs = {c.ollama_name: c for c in load_model_file(args.model_file)}
        or_models: dict[str, dict] = {}
        for mid in args.models:
            try:
                entry = orc.resolve(args.or_url, mid)
            except orc.CatalogError as exc:
                parser.error(str(exc))
            info = orc.reasoning_info(entry)
            if args.or_reasoning_effort and info["supported_efforts"] and args.or_reasoning_effort not in info["supported_efforts"]:
                parser.error(f"{mid!r} does not support reasoning effort {args.or_reasoning_effort!r} "
                             f"(supported: {info['supported_efforts']})")
            cfg = model_configs.get(mid)
            thinking = bool(args.think or (cfg and cfg.is_thinking) or args.or_reasoning_effort)
            if info["mandatory"] and not thinking:
                print(f"  [openrouter] WARNING: {mid!r} always reasons (reasoning.mandatory); enabled:false is ignored")
            or_models[mid] = {"resolved_id": entry.get("id"), "context_length": entry.get("context_length"),
                              "pricing": entry.get("pricing"), "reasoning": info,
                              "reasoning_forced": info["mandatory"] and not thinking,
                              "reasoning_request": ({"enabled": True, "effort": args.or_reasoning_effort}
                                                    if args.or_reasoning_effort else {"enabled": thinking})}

        def _chat_fn(model: str, **kw):
            extra = {"reasoning": or_models[model]["reasoning_request"]}
            if or_provider is not None:
                extra["provider"] = or_provider
            return openai_ext_client.chat(model=model, api_key=or_key, extra_body=extra, **kw)

    else:
        from lib.ollama_client import chat as _chat_fn
        from lib.ollama_client import unload_model as _unload_fn

    if args.set_power_limit is not None:
        import subprocess as _sp
        _watts = str(args.set_power_limit)
        # Detect WSL2: sudo nvidia-smi -pl is blocked; use powershell.exe instead.
        _is_wsl = False
        try:
            with open("/proc/version") as _pv:
                _is_wsl = "microsoft" in _pv.read().lower()
        except OSError:
            pass
        print(f"Setting GPU power limit to {_watts} W ... ", end="", flush=True)
        try:
            if _is_wsl:
                # Step 1: try direct call (works when Windows user is local admin with UAC off).
                r = _sp.run(
                    ["powershell.exe", "-NoProfile", "-Command", f"nvidia-smi -pl {_watts}"],
                    capture_output=True, text=True, timeout=15,
                )
                if r.returncode != 0 and (
                    "Insufficient" in (r.stderr + r.stdout)
                    or "requires elevated" in (r.stderr + r.stdout).lower()
                    or r.returncode == 1
                ):
                    # Step 2: UAC elevation via Start-Process -Verb RunAs -Wait.
                    # A UAC dialog will appear on the Windows desktop; approve it promptly.
                    print("(UAC prompt) ", end="", flush=True)
                    r = _sp.run(
                        ["powershell.exe", "-NoProfile", "-Command",
                         f"Start-Process nvidia-smi -ArgumentList '-pl {_watts}' -Verb RunAs -Wait"],
                        capture_output=True, text=True, timeout=30,
                    )
            else:
                r = _sp.run(
                    ["sudo", "nvidia-smi", "-pl", _watts],
                    capture_output=True, text=True, timeout=15,
                )
            if r.returncode == 0:
                print("done")
            else:
                msg = (r.stderr or r.stdout).strip().splitlines()[0] if (r.stderr or r.stdout) else "unknown error"
                print(f"WARNING: failed ({msg})")
                if _is_wsl:
                    print(f"  Run in an elevated PowerShell: nvidia-smi -pl {_watts}")
                else:
                    print("  Ensure you have sudo rights and nvidia-smi is on PATH.")
                print("  Continuing without power limit change.")
        except Exception as exc:
            print(f"WARNING: could not set power limit ({exc}); continuing.")

    hw = get_hw_snapshot(
        llama_server_bin=bin_path or None,
        server_name="vllm" if args.backend == "vllm" else "llama-server",
        models_dir=models_dir or None,
    )
    if args.backend == "mlx":
        hw["inference_host"] = mlx_inference_host
    if args.backend == "openrouter":
        hw["server_name"], hw["llama_server_version"] = "openrouter", None
        hw["inference_host"] = {"service": "openrouter", "endpoint": args.or_url, "provider_prefs": or_provider,
                                "reasoning_effort": args.or_reasoning_effort, "models": or_models}
        pinned = (or_provider or {}).get("order") if isinstance(or_provider, dict) else None
        if pinned:   # what the pinned hosts serve (quantization, tier): the same slug can be fp4 on one host, fp8 on another
            for mid, info in or_models.items():
                try:
                    info["pinned_endpoints"] = [
                        {k: e.get(k) for k in ("provider_name", "tag", "quantization", "service_tier", "context_length")}
                        for e in orc.endpoints(args.or_url, mid) if e.get("provider_name") in pinned]
                except orc.CatalogError as exc:
                    info["pinned_endpoints"] = f"unavailable: {exc}"
    if args.backend == "openai-ext":
        # same machine, same GPUs: keep the local snapshot; the engine is whatever the operator declared
        hw["server_name"], _, hw["llama_server_version"] = args.ext_label.partition(" ")
        hw["ext_endpoint"] = args.ext_url
        hw["ext_served_model"] = ext_served
    # GPU VRAM is reported in MiB and is never exactly a round number (e.g. RTX 4090 = 24564 MiB,
    # not 24576). Add 0.1 GB tolerance so 2× "24 GB" cards (49140 MiB = 47.99 GB) pass the 48 GB check.
    total_vram_gb: float = sum(
        g.get("vram_total_mb", 0) for g in (hw.get("gpu") or [])
    ) / 1024.0 + 0.1
    if args.backend in ("mlx", "openrouter"):
        total_vram_gb = 0   # the local GPUs do not run the model; unified memory is not VRAM, max_ctx gates instead

    pairs = [(m, tk) for m in args.models for tk in tasks_to_run]
    # A big answer budget (a reasoning run) only helps if the context has room for it (t144); --num-ctx gives it.
    if args.num_predict >= 16000:
        tight = _answer_room_warnings(tasks_to_run, args.num_ctx, args.num_predict)
        if tight:
            print(f"WARNING: --num-predict {args.num_predict} does not fit beside a prompt in the context of "
                  f"{len(tight)} task(s): {', '.join(tight[:6])}{' ...' if len(tight) > 6 else ''}. "
                  f"Answers there stop at the context's end (ctx_full); pass --num-ctx {args.num_predict + 16384} "
                  f"or more.", flush=True)
    results: list[dict] = []
    completed_models: set[str] = set()
    partial_model_records: dict[str, list[dict]] = {}   # model → already-done records
    completed_pairs: set[tuple[str, str]] = set()       # (model, task_id) already done
    checkpoint_dir_path: Path | None = None

    if args.checkpoint_dir:
        checkpoint_dir_path = Path(args.checkpoint_dir)
        checkpoint_dir_path.mkdir(parents=True, exist_ok=True)
        ckpt_files = sorted(checkpoint_dir_path.glob("*.json"))
        if ckpt_files:
            print(f"  [resume] Scanning {len(ckpt_files)} checkpoint file(s):")
            for ckpt_file in ckpt_files:
                try:
                    with open(ckpt_file, encoding="utf-8") as f:
                        ckpt_records = json.load(f)
                    if not ckpt_records:
                        ckpt_file.unlink(missing_ok=True)
                        continue
                    m_name = ckpt_records[0]["model"]
                    results.extend(ckpt_records)
                    if len(ckpt_records) == len(tasks_to_run):
                        completed_models.add(m_name)
                        print(f"    complete : {m_name!r}  ({len(ckpt_records)} tasks) — skipping")
                    else:
                        partial_model_records[m_name] = ckpt_records
                        for r in ckpt_records:
                            completed_pairs.add((r["model"], r["task"]))
                        print(f"    partial  : {m_name!r}  ({len(ckpt_records)}/{len(tasks_to_run)} tasks) — resuming from task {len(ckpt_records) + 1}")
                except Exception as exc:
                    print(f"    WARNING: could not load {ckpt_file.name}: {exc}")
            pairs = [(m, tk) for m, tk in pairs
                     if m not in completed_models and (m, tk.id) not in completed_pairs]
            parts = []
            if completed_models:
                parts.append(f"{len(completed_models)} model(s) complete")
            if partial_model_records:
                n_done = sum(len(v) for v in partial_model_records.values())
                parts.append(f"{len(partial_model_records)} partial ({n_done} tasks already done)")
            print(f"  [resume] {', '.join(parts) or 'nothing to skip'} — {len(pairs)} task(s) remaining")

    total = len(pairs)
    current_model: str | None = None
    current_ctx: int = 0
    gpu_before: dict | None = None
    gpu_after: dict | None = None

    startup_snap = get_gpu_snapshot()
    system_baseline_vram_mb: int | None = startup_snap["vram_used_mb"] if startup_snap else None

    task_difficulties = {t.id: t.difficulty for t in tasks_to_run}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)

    _ckpt_model: str | None = None
    _ckpt_buf: list[dict] = []

    try:
        for i, (model, task) in enumerate(pairs, 1):
            # Reset per-model buffer when the model changes; pre-populate with any
            # already-completed records so the checkpoint file stays consistent.
            if checkpoint_dir_path is not None and model != _ckpt_model:
                _ckpt_buf = partial_model_records.pop(model, [])
                _ckpt_model = model

            effective_ctx = max(args.num_ctx, task.num_ctx) if task.num_ctx else args.num_ctx
            cfg = None  # set in llama-server path; may inform _is_thinking

            # ── Pre-flight skips (evaluated BEFORE server restart) ─────────────
            def _skip_record(kind: str, detail: str) -> dict:
                return {
                    "model": model, "backend": args.backend, "task": task.id,
                    "baseline_failed": None, "baseline_rc": None,
                    "edit_parse_ok": False, "edit_policy_ok": False,
                    "tests_pass": False, "response_truncated": False,
                    "ctx_truncated": False, "finish_reason": "",
                    "response_snippet": None, "response_tail": None, "slow": False,
                    "edited_files": [], "error_kind": kind, "error_detail": detail,
                    "metrics": {}, "tok_per_s": 0.0, "wall_s": 0.0, "kv_cache": None,
                    "gpu_snapshots": {"before_load": gpu_before, "after_load": gpu_after, "peak_during_gen": None},
                }

            if task.min_vram_gb > 0 and total_vram_gb > 0 and total_vram_gb < task.min_vram_gb:
                print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_VRAM) "
                      f"need {task.min_vram_gb} GB, have {total_vram_gb:.0f} GB")
                _r = _skip_record("SKIPPED_VRAM",
                    f"task requires {task.min_vram_gb} GB VRAM; hardware has {total_vram_gb:.0f} GB")
                results.append(_r)
                if checkpoint_dir_path is not None:
                    _ckpt_buf.append(_r)
                    _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                continue

            missing = missing_requirements(task)
            if not missing and (short := tmp_space_short()):
                missing = [short]
            if not missing and task.images and not has_vision(args, model_configs.get(model)):
                missing = ["image input (mmproj= in the model file, or --vision)"]
            if missing:
                print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_ENV) missing {', '.join(missing)}")
                _r = _skip_record("SKIPPED_ENV", f"task requires {', '.join(missing)} (see preflight.sh, setup-img2three.sh)")
                results.append(_r)
                if checkpoint_dir_path is not None:
                    _ckpt_buf.append(_r)
                    _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                continue

            if llama_manager is not None:
                cfg = model_configs.get(model)
                if cfg is None:
                    parser.error(f"Model {model!r} not found in {args.model_file}")
                # Check ctx limit BEFORE starting the server; prevents an oversized KV
                # cache from being allocated and left running for subsequent tasks.
                if cfg.max_ctx and effective_ctx > cfg.max_ctx:
                    print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_CTX) "
                          f"need ctx={effective_ctx}, model max={cfg.max_ctx}")
                    _r = _skip_record("SKIPPED_CTX",
                        f"task needs ctx={effective_ctx}; model architecture limit is {cfg.max_ctx}")
                    results.append(_r)
                    if checkpoint_dir_path is not None:
                        _ckpt_buf.append(_r)
                        _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                    continue
                if llama_manager.needs_restart(cfg, effective_ctx):
                    if llama_manager._current_model is not None:
                        print(f"  [{args.backend}] stopping {llama_manager._current_model!r} ...",
                              end=" ", flush=True)
                        llama_manager.stop()
                        print("done")
                    gpu_before = wait_for_gpu_idle(baseline_vram_mb=system_baseline_vram_mb)
                    if gpu_before and gpu_before.get("dirty"):
                        print(
                            f"  [gpu] WARNING: VRAM ({gpu_before['vram_used_mb']} MB) did not drain to "
                            f"baseline ({system_baseline_vram_mb} MB + 200) within 10s — "
                            f"before_load snapshot is dirty"
                        )
                    print(f"  [{args.backend}] starting {model!r} ctx={effective_ctx} ...",
                          end=" ", flush=True)
                    t0 = time.monotonic()
                    llama_manager.ensure(cfg, effective_ctx, num_threads=num_thread_opt,
                                         startup_timeout=args.startup_timeout)
                    print(f"done  {time.monotonic() - t0:.1f}s")
                    gpu_after = get_gpu_snapshot()
                    current_model = model
                    current_ctx = effective_ctx
                client_url = llama_manager.base_url

            elif args.backend == "mlx":
                cfg = model_configs.get(model)
                if cfg and cfg.max_ctx and effective_ctx > cfg.max_ctx:
                    print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_CTX) "
                          f"need ctx={effective_ctx}, model max={cfg.max_ctx}")
                    _r = _skip_record("SKIPPED_CTX",
                        f"task needs ctx={effective_ctx}; model limit (max_ctx in {args.model_file}) is {cfg.max_ctx}")
                    results.append(_r)
                    if checkpoint_dir_path is not None:
                        _ckpt_buf.append(_r)
                        _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                    continue
                client_url = args.mlx_url

            elif args.backend == "openai-ext":
                cfg = model_configs.get(model)
                if cfg and cfg.max_ctx and effective_ctx > cfg.max_ctx:
                    print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_CTX) "
                          f"need ctx={effective_ctx}, model max={cfg.max_ctx}")
                    _r = _skip_record("SKIPPED_CTX",
                        f"task needs ctx={effective_ctx}; model limit (max_ctx in {args.model_file}) is {cfg.max_ctx}")
                    results.append(_r)
                    if checkpoint_dir_path is not None:
                        _ckpt_buf.append(_r)
                        _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                    continue
                client_url = args.ext_url

            elif args.backend == "openrouter":
                if task.private:
                    print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_ENV) private repo source")
                    _r = _skip_record("SKIPPED_ENV", "task holds the user's private repo source; not sent to a hosted backend")
                    results.append(_r)
                    if checkpoint_dir_path is not None:
                        _ckpt_buf.append(_r)
                        _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                    continue
                cfg = model_configs.get(model)
                limit = (cfg.max_ctx if cfg and cfg.max_ctx else None) or or_models[model]["context_length"]
                if limit and effective_ctx > limit:
                    print(f"[{i}/{total}] model={model!r}  task={task.id!r} ... SKIP(SKIPPED_CTX) "
                          f"need ctx={effective_ctx}, model max={limit}")
                    _r = _skip_record("SKIPPED_CTX", f"task needs ctx={effective_ctx}; OpenRouter context is {limit}")
                    results.append(_r)
                    if checkpoint_dir_path is not None:
                        _ckpt_buf.append(_r)
                        _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)
                    continue
                client_url = args.or_url

            else:
                # Ollama: restart on model switch only
                if model != current_model:
                    if current_model is not None:
                        print(f"  [gpu] unloading {current_model!r} ...", end=" ", flush=True)
                        _unload_fn(args.ollama_url, current_model)
                        print("done")
                    gpu_before = wait_for_gpu_idle(baseline_vram_mb=system_baseline_vram_mb)
                    if gpu_before and gpu_before.get("dirty"):
                        print(
                            f"  [gpu] WARNING: VRAM ({gpu_before['vram_used_mb']} MB) did not drain to "
                            f"baseline ({system_baseline_vram_mb} MB + 200) within 10s — "
                            f"before_load snapshot is dirty"
                        )
                    gpu_after = None
                    if args.warmup:
                        print(f"  [warmup] {model!r} ...", end=" ", flush=True)
                        t0 = time.monotonic()
                        try:
                            _chat_fn(
                                base_url=args.ollama_url,
                                model=model,
                                messages=[{"role": "user", "content": "Say OK."}],
                                num_ctx=512,
                                temperature=0.0,
                                seed=1,
                                num_predict=5,
                                timeout=args.model_timeout,
                                think=False,
                                num_thread=num_thread_opt,
                                keep_alive=-1,
                            )
                            print(f"done  {time.monotonic() - t0:.1f}s")
                        except Exception as exc:
                            print(f"FAILED ({exc})")
                        gpu_after = get_gpu_snapshot()
                    current_model = model
                client_url = args.ollama_url

            _is_thinking = cfg.is_thinking if cfg is not None else args.think
            print(f"[{i}/{total}] model={model!r}  task={task.id!r} ...", end=" ", flush=True)
            record = run_one(
                model=model,
                task=task,
                client_url=client_url,
                num_ctx=args.num_ctx,
                temperature=args.temperature,
                seed=args.seed,
                num_predict=args.num_predict,
                model_timeout=args.model_timeout,
                chat_fn=_chat_fn,
                think=args.think,
                keep_workdir=args.keep_workdirs,
                num_thread=num_thread_opt,
                gpu_before=gpu_before,
                gpu_after=gpu_after,
                backend=args.backend,
                is_thinking=_is_thinking,
                on_stall=llama_manager.stop if llama_manager is not None else None,
                stall_s=float(os.environ.get("BENCH_STALL_ABORT_S", "300")),
            )
            if model_configs:
                cfg = model_configs.get(model)
                if cfg and cfg.hf_repo:
                    record["hf_repo"] = cfg.hf_repo

            if record.get("error_kind") == "TOOL_ERROR" and llama_manager is not None:
                crash = llama_manager.crash_report(dropped="closed connection" in (record.get("error_detail") or ""))
                if crash:
                    record["server_crash"] = crash
                    record["error_detail"] = f"{record.get('error_detail') or ''}\n{crash}".strip()
            status = "PASS" if record["tests_pass"] else f"FAIL({record.get('error_kind', '?')})"
            trunc = " TRUNCATED" if record.get("response_truncated") else ""
            print(f"{status}{trunc}  {record['wall_s']}s  {record['tok_per_s']} tok/s")
            results.append(record)
            if checkpoint_dir_path is not None:
                _ckpt_buf.append(record)
                _write_model_checkpoint(checkpoint_dir_path, model, _ckpt_buf)

            # llama-server silently caps ctx when VRAM is insufficient; subsequent
            # requests against the same server process hang or error. Force a clean
            # restart before the next task so needs_restart() picks it up.
            # Also restart after TOOL_ERROR: a timeout often means the server GPU
            # kernel is frozen (process alive but unresponsive). Without a restart
            # all subsequent tasks send to the hung server and also time out.
            if record.get("error_kind") in ("CTX_TRUNCATED", "TOOL_ERROR") and llama_manager is not None:
                print(f"  [{args.backend}] {record['error_kind']} — stopping server for fresh restart on next task",
                      flush=True)
                llama_manager.stop()

    finally:
        if llama_manager is not None:
            llama_manager.stop()
        if results and args.backend in ("mlx", "openai-ext"):
            hw["order_independent"] = mlx_order_independent(results)
        if results:
            write_results(results, args.out, hardware=hw)
            print(f"\nResults written to {args.out}")
            print_comparison_table(results, task_difficulties=task_difficulties, model_timeout=args.model_timeout, hardware=hw)
            print_summary(results)
            if args.backend == "openrouter":
                for m in args.models:
                    cost = sum((r.get("backend_notes") or {}).get("cost_usd") or 0 for r in results if r["model"] == m)
                    print(f"  [openrouter] {m}: ${cost:.4f}")


if __name__ == "__main__":
    main()
