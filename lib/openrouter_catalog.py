"""OpenRouter catalog (`--backend openrouter`, `or-models.sh`): resolve a model ID, list models, list a model's hosts.

A model ID is `vendor/slug[:catalog-variant][:routing-variant...]`. Catalog variants (`:free`, `:batch`) are separate
catalog entries; routing variants (`:nitro`, `:floor`, `:exacto`) are accepted on any ID and resolve server-side to
the base entry. `GET <base>/v1/model/{id}` does that resolution, so it is the check, not membership in `/v1/models`
(which never lists routing variants). The base URL is `https://openrouter.ai/api` (the clients append `/v1/...`).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://openrouter.ai/api"
REJECTED_SUFFIXES = {
    "batch": "is for OpenRouter's Batch API, not chat completions",
    "online": "is deprecated",
    "thinking": "is deprecated (use --think or --or-reasoning-effort)",
}


class CatalogError(Exception):
    pass


def api_key(env: dict | None = None, repo: Path | None = None) -> str | None:
    """OPENROUTER_API_KEY from the environment, else from the repo's git-ignored .env (BENCH_OR_DOTENV names another file).
    Never OPENAI_API_KEY."""
    env = os.environ if env is None else env
    if env.get("OPENROUTER_API_KEY"):
        return env["OPENROUTER_API_KEY"].strip()
    dotenv = Path(env["BENCH_OR_DOTENV"]) if env.get("BENCH_OR_DOTENV") else \
        (repo or Path(__file__).resolve().parent.parent) / ".env"
    if dotenv.is_file():
        for line in dotenv.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip().removeprefix("export ").strip() == "OPENROUTER_API_KEY" and value.strip():
                return value.strip().strip('"').strip("'")
    return None


def _get(url: str, timeout: int = 20) -> dict:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "llm-test-bench"}),
                                    timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        raise CatalogError(f"HTTP {exc.code} from {url}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise CatalogError(f"cannot reach {url}: {exc}") from exc


def check_suffixes(model_id: str) -> None:
    for part in model_id.split(":")[1:]:
        if part in REJECTED_SUFFIXES:
            raise CatalogError(f"{model_id!r}: the :{part} variant {REJECTED_SUFFIXES[part]}")


def resolve(base: str, model_id: str) -> dict:
    """The catalog entry behind `model_id` (routing variants resolve to the base entry); CatalogError on 404."""
    check_suffixes(model_id)
    try:
        body = _get(f"{base.rstrip('/')}/v1/model/{urllib.parse.quote(model_id, safe='/:')}")
    except CatalogError as exc:
        if "HTTP 404" in str(exc):
            raise CatalogError(f"{model_id!r}: model unavailable on OpenRouter (404)") from exc
        raise
    return body.get("data", body) if isinstance(body, dict) else {}


def reasoning_info(entry: dict) -> dict:
    r = entry.get("reasoning") if isinstance(entry.get("reasoning"), dict) else {}
    return {"mandatory": bool(r.get("mandatory")), "default_enabled": bool(r.get("default_enabled")),
            "supported_efforts": list(r.get("supported_efforts") or [])}


def models(base: str = DEFAULT_BASE) -> list[dict]:
    body = _get(f"{base.rstrip('/')}/v1/models")
    return body.get("data", []) if isinstance(body, dict) else []


def endpoints(base: str, model_id: str) -> list[dict]:
    body = _get(f"{base.rstrip('/')}/v1/models/{urllib.parse.quote(model_id.split(':')[0], safe='/')}/endpoints")
    data = body.get("data", body) if isinstance(body, dict) else {}
    return data.get("endpoints", []) if isinstance(data, dict) else []


def _per_million(price) -> str:
    try:
        return f"{float(price) * 1e6:.2f}"
    except (TypeError, ValueError):
        return "?"


def main(argv: list[str]) -> int:
    base = os.environ.get("BENCH_OR_URL", DEFAULT_BASE)
    if argv[:1] == ["--endpoints"]:
        if len(argv) != 2:
            print("usage: or-models.sh --endpoints <model-id>", file=sys.stderr)
            return 2
        rows = endpoints(base, argv[1])
        print(f"{'provider':<22} {'tag':<26} {'quant':<8} {'tier':<10} {'out $/M':>8}  seed")
        for e in rows:
            params = e.get("supported_parameters") or []
            print(f"{str(e.get('provider_name')):<22} {str(e.get('tag')):<26} {str(e.get('quantization')):<8} "
                  f"{str(e.get('service_tier') or '-'):<10} {_per_million((e.get('pricing') or {}).get('completion')):>8}  "
                  f"{'yes' if 'seed' in params else 'no'}")
        return 0
    filters = [a.lower() for a in argv]
    print(f"{'id':<52} {'context':>9} {'in $/M':>7} {'out $/M':>8}  reasoning  seed")
    for m in sorted(models(base), key=lambda m: m.get("id", "")):
        mid = m.get("id", "")
        if mid.endswith(":batch") or (filters and not any(f in mid.lower() for f in filters)):
            continue
        params = m.get("supported_parameters") or []
        p = m.get("pricing") or {}
        print(f"{mid:<52} {m.get('context_length') or 0:>9} {_per_million(p.get('prompt')):>7} "
              f"{_per_million(p.get('completion')):>8}  {'yes' if 'reasoning' in params else 'no':<9}  "
              f"{'yes' if 'seed' in params else 'no'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except CatalogError as exc:
        print(f"or-models: {exc}", file=sys.stderr)
        sys.exit(1)
