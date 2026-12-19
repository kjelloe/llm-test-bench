"""Unit tests for llama_server_client._parse_body response parsing and startup safety."""

import http.server
import importlib
import os
import socket
import threading

import pytest

from lib import llama_server_client as lsc
from lib.llama_server_client import _parse_body
from lib.model_config import ModelConfig

_ELAPSED = 1_000_000_000  # 1 s in nanoseconds (arbitrary)


def test_llama_server_port_env_override(monkeypatch):
    """_PORT is read from LLAMA_SERVER_PORT at import time (see CLAUDE.md's pre-flight port-
    collision section, 2026-09-24) — reload the module with the env var set to prove the actual
    read path works, not just that _PORT can be monkeypatched directly."""
    monkeypatch.setenv("LLAMA_SERVER_PORT", "19191")
    try:
        reloaded = importlib.reload(lsc)
        assert reloaded._PORT == 19191
        assert reloaded._BASE_URL == "http://127.0.0.1:19191"
        assert reloaded._HEALTH_URL == "http://127.0.0.1:19191/health"
    finally:
        monkeypatch.delenv("LLAMA_SERVER_PORT", raising=False)
        importlib.reload(lsc)  # restore the default (8099) for every later test in this file


def test_llama_server_port_default_is_8099():
    # Not 8080: llm-service-provider's gateway binds that (moved 2026-10-08).
    assert lsc._PORT == 8099


@pytest.mark.parametrize("status", [200, 503])
def test_start_refuses_foreign_occupant(monkeypatch, tmp_path, status):
    """A pre-existing /health responder on our port (e.g. llm-service-provider's gateway,
    which also binds :8080) must raise loudly instead of being silently treated as our own
    freshly-started server (see next-runs.md, 2026-09-24). The gateway answers 503 while its
    backend is down, which must also count as occupied (2026-10-08)."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    free_port = s.getsockname()[1]
    s.close()

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", free_port), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setattr(lsc, "_PORT", free_port)
        monkeypatch.setattr(lsc, "_BASE_URL", f"http://127.0.0.1:{free_port}")
        monkeypatch.setattr(lsc, "_HEALTH_URL", f"http://127.0.0.1:{free_port}/health")
        mgr = lsc.LlamaServerManager(models_dir=str(tmp_path))
        cfg = ModelConfig(ollama_name="x", gguf_file="x.gguf")
        with pytest.raises(RuntimeError, match="already serving something else"):
            mgr._start(cfg, 8192)
    finally:
        httpd.shutdown()
        thread.join(timeout=5)


def test_reasoning_content_fallback():
    """When content is empty, reasoning_content is used as the answer."""
    body = {
        "choices": [{"message": {
            "content": "",
            "reasoning_content": "BEGIN_FILE calc.py\npass\nEND_FILE\n",
        }}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 10},
    }
    resp = _parse_body(body, _ELAPSED)
    assert resp.content == "BEGIN_FILE calc.py\npass\nEND_FILE\n"
    assert resp.thinking == ""


def test_content_wins_when_present():
    """When content is non-empty, it is used and reasoning_content goes to thinking."""
    body = {
        "choices": [{"message": {
            "content": "BEGIN_FILE calc.py\npass\nEND_FILE\n",
            "reasoning_content": "let me think...",
        }}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 10},
    }
    resp = _parse_body(body, _ELAPSED)
    assert resp.content == "BEGIN_FILE calc.py\npass\nEND_FILE\n"
    assert resp.thinking == "let me think..."


def test_both_empty():
    """Both content and reasoning_content absent → empty content, empty thinking."""
    body = {"choices": [{"message": {}}], "usage": {}}
    resp = _parse_body(body, _ELAPSED)
    assert resp.content == ""
    assert resp.thinking == ""


def test_finish_reason_captured():
    """finish_reason is read from choices[0].finish_reason."""
    body = {
        "choices": [{"finish_reason": "length", "message": {"content": "x"}}],
        "usage": {},
    }
    resp = _parse_body(body, _ELAPSED)
    assert resp.finish_reason == "length"


def test_finish_reason_absent_is_empty():
    """finish_reason defaults to empty string when not present."""
    body = {"choices": [{"message": {"content": "x"}}], "usage": {}}
    resp = _parse_body(body, _ELAPSED)
    assert resp.finish_reason == ""


def test_timings_used_when_present():
    """predicted_ms timing is used when predicted_per_second is absent."""
    body = {
        "choices": [{"message": {"content": "x"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        "timings": {"predicted_ms": 500.0, "prompt_ms": 100.0},
    }
    resp = _parse_body(body, _ELAPSED)
    assert resp.metrics.eval_duration == 500_000_000
    assert resp.metrics.prompt_eval_duration == 100_000_000


def test_predicted_per_second_preferred_over_ms():
    """predicted_per_second wins over predicted_ms when both are present."""
    # 20 tokens at 100 tok/s → 200 ms → 200_000_000 ns
    body = {
        "choices": [{"message": {"content": "x"}}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 20},
        "timings": {
            "predicted_ms": 0.0,        # would give wrong answer if used
            "predicted_per_second": 100.0,
            "prompt_ms": 5000.0,
        },
    }
    resp = _parse_body(body, _ELAPSED)
    assert resp.metrics.eval_duration == 200_000_000
    assert resp.metrics.prompt_eval_duration == 5_000_000_000


def test_predicted_per_second_fixes_zero_ms_fallback():
    """When predicted_ms=0 (short context-task generation), predicted_per_second gives the correct rate."""
    # Without this fix the old code fell back to wall-clock elapsed_ns (1 s),
    # giving 20 / 1 = 20 tok/s instead of the actual 115 tok/s.
    body = {
        "choices": [{"message": {"content": "x"}}],
        "usage": {"prompt_tokens": 32768, "completion_tokens": 20},
        "timings": {"predicted_ms": 0.0, "predicted_per_second": 115.0},
    }
    resp = _parse_body(body, _ELAPSED)
    # 20 / 115 * 1e9 ≈ 173_913_043
    assert abs(resp.metrics.eval_duration - 173_913_043) < 10
    # tok_per_s should now reflect the server-reported rate, not wall-clock
    assert abs(resp.metrics.tok_per_s - 115.0) < 0.1


def test_fallback_to_wall_when_no_timings():
    """Without any timing fields, eval_duration falls back to elapsed_ns."""
    body = {
        "choices": [{"message": {"content": "x"}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    resp = _parse_body(body, _ELAPSED)
    assert resp.metrics.eval_duration == _ELAPSED


def test_missing_gguf_files_lists_only_absent_files(tmp_path):
    (tmp_path / "here.gguf").write_bytes(b"x")
    cfgs = [ModelConfig(ollama_name="a", gguf_file="here.gguf"),
            ModelConfig(ollama_name="b", gguf_file="gone.gguf"),
            ModelConfig(ollama_name="c", gguf_file="")]
    assert lsc.missing_gguf_files(cfgs, str(tmp_path)) == [str(tmp_path / "gone.gguf")]


def test_bench_cache_prompt_0_sends_cache_prompt_false(monkeypatch):
    import json as _json
    import urllib.request
    from lib import llama_server_client as lsc
    sent = []

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return _json.dumps({"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}],
                                            "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode()

    def fake_urlopen(req, timeout=None):
        sent.append(_json.loads(req.data))
        return Resp()
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.delenv("BENCH_CACHE_PROMPT", raising=False)
    monkeypatch.setenv("BENCH_ORDER_INDEPENDENT", "0")      # the old default: the server's prompt cache
    lsc.chat("http://x", "m", [{"role": "user", "content": "hi"}])
    monkeypatch.setenv("BENCH_CACHE_PROMPT", "0")
    lsc.chat("http://x", "m", [{"role": "user", "content": "hi"}])
    monkeypatch.delenv("BENCH_CACHE_PROMPT")
    monkeypatch.delenv("BENCH_ORDER_INDEPENDENT")           # the default since 2026-10-14
    lsc.chat("http://x", "m", [{"role": "user", "content": "hi"}])
    assert "cache_prompt" not in sent[0] and sent[1]["cache_prompt"] is False and sent[2]["cache_prompt"] is False


def test_stderr_is_drained_so_a_chatty_server_never_blocks():
    """llama-server logs every request to stderr; an unread pipe (64 KB) froze one mid-request (2026-10-14)."""
    import subprocess
    import sys
    import time
    from lib.llama_server_client import _drain
    script = "import sys\nfor i in range(20000): sys.stderr.write(f'line {i} ' + 'x' * 40 + '\\n')\nprint('done')"
    proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    tail = _drain(proc.stderr)
    out = proc.stdout.read()
    assert proc.wait(timeout=20) == 0 and out.strip() == b"done"
    time.sleep(0.2)
    assert len(tail) == 200 and tail[-1].startswith("line 19999")


def test_order_independent_by_default(monkeypatch):
    from lib.llama_server_client import cache_prompt, order_args
    monkeypatch.delenv("BENCH_ORDER_INDEPENDENT", raising=False)
    monkeypatch.delenv("BENCH_CACHE_PROMPT", raising=False)
    assert order_args({}) == ["--parallel", "1"] and cache_prompt() is False
    assert order_args({"parallel": "4"}) == []          # a model file's own setting wins
    monkeypatch.setenv("BENCH_CACHE_PROMPT", "1")
    assert cache_prompt() is True                       # explicit override either way
    monkeypatch.delenv("BENCH_CACHE_PROMPT")
    monkeypatch.setenv("BENCH_ORDER_INDEPENDENT", "0")
    assert order_args({}) == [] and cache_prompt() is True   # the old server defaults


def test_chat_sends_enable_thinking_from_think(monkeypatch):
    """Reasoning is off unless think=True: the model file's `thinking` keyword does not reach the request (2026-10-23)."""
    import io
    import json as _json
    import urllib.request
    from lib import llama_server_client as lsc
    sent = []

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        sent.append(_json.loads(req.data))
        return _Resp(_json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
                                  "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    lsc.chat("http://x", "m", [{"role": "user", "content": "hi"}])
    lsc.chat("http://x", "m", [{"role": "user", "content": "hi"}], think=True)
    assert [p["chat_template_kwargs"]["enable_thinking"] for p in sent] == [False, True]


def test_crash_report_names_exit_code_and_last_stderr(tmp_path):
    """A server that dies mid-request: the TOOL_ERROR record must say why (t34 lost the cause)."""
    import subprocess, sys, time
    from lib.llama_server_client import _drain
    mgr = lsc.LlamaServerManager(models_dir=str(tmp_path))
    assert mgr.crash_report() is None  # no server
    mgr._proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.stderr.write('CUDA error: an illegal memory access\\n'); sys.exit(134)"],
                                 stderr=subprocess.PIPE)  # binary, like the real server's pipe
    mgr._stderr_tail = _drain(mgr._proc.stderr)
    mgr._proc.wait()
    report = mgr.crash_report()
    assert "exited with code 134" in report and "illegal memory access" in report


def test_crash_report_is_none_while_the_server_runs(tmp_path):
    import subprocess, sys
    mgr = lsc.LlamaServerManager(models_dir=str(tmp_path))
    mgr._proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    try:
        assert mgr.crash_report() is None
    finally:
        mgr._proc.kill(); mgr._proc.wait()


def test_crash_report_on_a_dropped_connection_keeps_the_running_server_s_log(tmp_path):
    """t38: the connection closed but llama-server kept running; its log still says what it was doing."""
    import subprocess, sys, time
    from lib.llama_server_client import _drain
    mgr = lsc.LlamaServerManager(models_dir=str(tmp_path))
    mgr._proc = subprocess.Popen([sys.executable, "-c", "import sys, time; sys.stderr.write('srv  slot 0: aborting\\n'); sys.stderr.flush(); time.sleep(5)"],
                                 stderr=subprocess.PIPE)
    mgr._stderr_tail = _drain(mgr._proc.stderr)
    try:
        time.sleep(0.5)
        report = mgr.crash_report(dropped=True)
        assert report.startswith("llama-server still running") and "aborting" in report
    finally:
        mgr._proc.kill(); mgr._proc.wait()


def test_concurrent_stop_does_not_raise(monkeypatch, tmp_path):
    """t139 (2026-12-19): the stall watch's stop() and the main loop's stop() overlapped; the second saw _proc go None mid-call
    and bench died with AttributeError, ending a 39-task run after 3 tasks."""
    import subprocess
    import time
    monkeypatch.setattr(lsc, "_wait_port_free", lambda port: None)
    mgr = lsc.LlamaServerManager(models_dir=str(tmp_path))
    mgr._proc = subprocess.Popen(["bash", "-c", "trap 'sleep 0.5; exit 0' TERM; sleep 30 & wait"],
                                 stderr=subprocess.PIPE)
    time.sleep(0.2)
    errors = []
    def stop():
        try:
            mgr.stop()
        except Exception as e:
            errors.append(e)
    threads = [threading.Thread(target=stop) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert errors == [] and mgr._proc is None
