"""--backend openrouter: the hosted-API additions to lib/openai_ext_client.py, lib/openrouter_catalog.py, and bench.py
end to end, all against the MLX tests' stand-in server (nothing reaches OpenRouter)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from lib import openai_ext_client as ext
from lib import openrouter_catalog as orc
from lib.ollama_client import OllamaError
from tests.test_mlx_client import CORRECT_CALC, StandIn, _completion

REPO = Path(__file__).resolve().parent.parent
GLM = {"id": "z-ai/glm-4.7", "context_length": 8192, "pricing": {"prompt": "0.0000004", "completion": "0.00000175"},
       "reasoning": {"mandatory": False, "default_enabled": False, "supported_efforts": ["low", "medium", "high"]}}
KIMI = {"id": "moonshotai/kimi-k2.6", "context_length": 262144, "pricing": {}, "reasoning": {"supported_efforts": ["high"]}}


@pytest.fixture
def server():
    s = StandIn()
    s.catalog = {"z-ai/glm-4.7": GLM, "moonshotai/kimi-k2.6": KIMI}
    yield s
    s.close()


def _chat(server, **kw):
    args = dict(base_url=server.url, model="z-ai/glm-4.7", messages=[{"role": "user", "content": "hi"}], timeout=5)
    return ext.chat(**(args | kw))


def test_key_and_extra_body_are_sent(server):
    _chat(server, api_key="sk-test", extra_body={"reasoning": {"enabled": True}, "provider": {"order": ["X"]}})
    assert server.headers[0]["Authorization"] == "Bearer sk-test"
    assert server.requests[0]["reasoning"] == {"enabled": True} and server.requests[0]["provider"] == {"order": ["X"]}


def test_no_key_sends_no_auth(server):
    _chat(server)
    assert "Authorization" not in server.headers[0]


def test_hosted_notes(server):
    body = _completion() | {"provider": "DeepInfra", "service_tier": "default"}
    body["usage"] |= {"cost": 0.0123, "completion_tokens_details": {"reasoning_tokens": 77}}
    server.reply = (200, body)
    notes = _chat(server, api_key="k").backend_notes
    assert notes["provider"] == "DeepInfra" and notes["service_tier"] == "default"
    assert notes["cost_usd"] == pytest.approx(0.0123) and notes["reasoning_tokens"] == 77


def test_error_body_raises_with_its_message(server):
    server.reply = (200, {"error": {"message": "Provider returned error", "code": 502}})
    with pytest.raises(OllamaError, match="Provider returned error"):
        _chat(server, api_key="k")


def test_429_is_retried(server, monkeypatch):
    monkeypatch.setattr(ext, "RETRY_WAITS_S", (0, 0, 0))
    server.replies = [(429, {"error": "slow down"}), (503, {"error": "busy"})]
    assert _chat(server, api_key="k").content == "hello" and len(server.requests) == 3


def test_401_is_not_retried(server, monkeypatch):
    monkeypatch.setattr(ext, "RETRY_WAITS_S", (0, 0, 0))
    server.replies = [(401, {"error": "bad key"})]
    with pytest.raises(OllamaError, match="HTTP 401"):
        _chat(server, api_key="k")
    assert len(server.requests) == 1


def test_resolve_variants(server):
    assert orc.resolve(server.url, "z-ai/glm-4.7:nitro")["id"] == "z-ai/glm-4.7"
    with pytest.raises(orc.CatalogError, match="unavailable"):
        orc.resolve(server.url, "z-ai/glm-4.7:free")
    with pytest.raises(orc.CatalogError, match="Batch API"):
        orc.resolve(server.url, "z-ai/glm-4.7:batch")


def test_api_key_from_dotenv_never_openai(tmp_path):
    (tmp_path / ".env").write_text("OTHER=1\nOPENROUTER_API_KEY=sk-from-file\n")
    assert orc.api_key(env={}, repo=tmp_path) == "sk-from-file"
    assert orc.api_key(env={"OPENROUTER_API_KEY": "sk-env"}, repo=tmp_path) == "sk-env"
    assert orc.api_key(env={"OPENAI_API_KEY": "sk-openai"}, repo=tmp_path / "none") is None


def _bench(tmp_path, *args, key="sk-test"):
    env = {"PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin", "HOME": str(tmp_path),
           "BENCH_OR_DOTENV": str(tmp_path / "no.env")}   # never the repo's real .env
    if key:
        env["OPENROUTER_API_KEY"] = key
    return subprocess.run([sys.executable, "bench.py", "--backend", "openrouter", *args], cwd=REPO,
                          capture_output=True, text=True, timeout=180, env=env)


def test_bench_end_to_end_two_models(server, tmp_path):
    body = _completion(content=CORRECT_CALC) | {"provider": "DeepInfra"}
    body["usage"]["cost"] = 0.01
    server.reply = (200, body)
    out = tmp_path / "r.json"
    proc = _bench(tmp_path, "--or-url", server.url, "--models", "z-ai/glm-4.7:nitro,moonshotai/kimi-k2.6",
                  "--tasks", "python_safe_div,context_16k", "--out", str(out),
                  "--or-provider", '{"order":["DeepInfra"],"allow_fallbacks":false}')
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    data = json.loads(out.read_text())
    recs = {(r["model"], r["task"]): r for r in data["results"]}
    rec = recs[("z-ai/glm-4.7:nitro", "python_safe_div")]
    assert rec["tests_pass"] and rec["backend"] == "openrouter" and rec["backend_notes"]["provider"] == "DeepInfra"
    assert recs[("z-ai/glm-4.7:nitro", "context_16k")]["error_kind"] == "SKIPPED_CTX"     # catalog context 8192
    assert recs[("moonshotai/kimi-k2.6", "python_safe_div")]["tests_pass"]
    hw = data["hardware"]
    assert hw["server_name"] == "openrouter" and hw["inference_host"]["service"] == "openrouter"
    assert hw["inference_host"]["provider_prefs"] == {"order": ["DeepInfra"], "allow_fallbacks": False}
    assert "order_independent" not in hw
    sent = [r for r in server.requests if r["model"] == "z-ai/glm-4.7:nitro"][0]
    assert sent["provider"]["order"] == ["DeepInfra"] and sent["reasoning"] == {"enabled": False}
    assert "$0.0" in proc.stdout


def test_bench_without_key_fails_clearly(server, tmp_path):
    proc = _bench(tmp_path, "--or-url", server.url, "--models", "z-ai/glm-4.7", "--tasks", "python_safe_div", key=None)
    assert proc.returncode != 0 and "OPENROUTER_API_KEY" in proc.stderr


def test_bench_rejects_unavailable_model_and_unsupported_effort(server, tmp_path):
    assert "unavailable" in _bench(tmp_path, "--or-url", server.url, "--models", "z-ai/glm-4.7:free",
                                   "--tasks", "python_safe_div").stderr
    assert "Batch API" in _bench(tmp_path, "--or-url", server.url, "--models", "z-ai/glm-4.7:batch",
                                 "--tasks", "python_safe_div").stderr
    assert "does not support reasoning effort" in _bench(tmp_path, "--or-url", server.url, "--models", "moonshotai/kimi-k2.6",
                                                         "--or-reasoning-effort", "low", "--tasks", "python_safe_div").stderr


def test_statistics_and_header_name_the_hosted_service():
    from lib.hw_snapshot import hw_summary
    from lib.statistics import _inference_view
    hw = {"inference_host": {"service": "openrouter", "provider_prefs": {"order": ["DeepInfra"]}}, "gpu": [{"name": "RTX 4090"}]}
    assert _inference_view(hw)["server_name"] == "openrouter" and _inference_view(hw)["gpu"] == []
    assert "OpenRouter" in hw_summary(hw) and "MLX" not in hw_summary(hw)
