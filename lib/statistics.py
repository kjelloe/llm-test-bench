#!/usr/bin/env python3
"""
statistics.py — Aggregate benchmark results into a sharable dataset.

Reads output/*.json result files (or specified files) and produces a flat
dataset with one row per model per run (default) or one row per task per run
(--detail).  Useful for comparing results across hardware or model versions.

Usage:
    python3 statistics.py [OPTIONS] [FILE ...]

Options:
    --format {json,csv,markdown}   output format  (default: markdown)
    --out PATH                     write to file instead of stdout
    --detail                       one row per task (default: summary per model)
    FILE ...                       result JSON files  (default: output/*.json)
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent

# ── Task difficulties (best-effort; ok if lib unavailable) ────────────────────
try:
    sys.path.insert(0, str(SCRIPT_DIR))
    from lib.tasks import TASK_MAP
    DIFFICULTIES: dict[str, int] = {t.id: t.difficulty for t in TASK_MAP.values()}
except Exception:
    DIFFICULTIES = {}

try:
    from lib.test_results import record_build, record_score
except Exception:
    def record_score(r: dict) -> float:
        return 1.0 if r.get("tests_pass") else 0.0

    def record_build(r: dict) -> dict | None:
        return None


# ── Loaders ───────────────────────────────────────────────────────────────────

def load_file(path: Path) -> tuple[list[dict], dict | None]:
    """Return (results, hardware) from a result JSON.  Raises on bad format. Records the stall watchdog
    aborted (a hung server, not a model result) are left out."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        # old flat-list format; must contain result records
        if not data or "task" not in data[0]:
            raise ValueError("not a results file")
        return [r for r in data if not r.get("stalled")], None
    if isinstance(data, dict) and "results" in data:
        results = data["results"]
        if not results or "task" not in results[0]:
            raise ValueError("not a results file")
        hw = data.get("hardware")
        return [r for r in results if not r.get("stalled")], _inference_view(hw) if hw and hw.get("inference_host") else hw
    raise ValueError("unrecognised file format")


def _inference_view(hw: dict) -> dict:
    """MLX runs infer on another machine (a Mac): describe that one, not the GPUs of the machine that graded the tasks.
    Unified memory is reported as RAM, never as VRAM; unrecorded facts stay empty."""
    if hw["inference_host"].get("service") == "openrouter":
        return {"gpu": [], "accelerator": "hosted (OpenRouter)", "cpu": "", "ram_total_gb": "", "platform": "",
                "llama_server_version": "", "server_name": "openrouter", "order_independent": None}
    host = hw["inference_host"].get("host") or {}
    chip = host.get("chip") or "Apple Silicon (not recorded)"
    return {
        "gpu": [],
        "accelerator": f"{chip} (MLX, unified memory)",
        "cpu": chip,
        "ram_total_gb": host.get("memory_gb") or "",
        "platform": f"macOS {host['macos']}" if host.get("macos") else "",
        "llama_server_version": host.get("mlx_lm") or "",
        "server_name": "mlx-lm",
        "order_independent": hw.get("order_independent"),
    }


# ── Hardware helpers ──────────────────────────────────────────────────────────

def _hw_gpu(hw: dict | None) -> str:
    """'2× RTX 3090 24GB (48GB total)' for multi-GPU, 'RTX 5060 Ti 16GB' for single."""
    gpus = (hw or {}).get("gpu") or []
    if not gpus:
        return (hw or {}).get("accelerator") or ""
    total_vram = sum(round(g.get("vram_total_mb", 0) / 1024) for g in gpus)
    if len(gpus) == 1:
        g = gpus[0]
        return f"{g.get('name', '')} {round(g.get('vram_total_mb', 0) / 1024)}GB".strip()
    names = [g.get("name", "") for g in gpus]
    vrams = [round(g.get("vram_total_mb", 0) / 1024) for g in gpus]
    if len(set(names)) == 1:
        return f"{len(gpus)}× {names[0]} {vrams[0]}GB ({total_vram}GB total)"
    parts = [f"{n} {v}GB" for n, v in zip(names, vrams)]
    return " + ".join(parts) + f" ({total_vram}GB total)"


def _hw_gpu_count(hw: dict | None) -> int | str:
    gpus = (hw or {}).get("gpu") or []
    return len(gpus) if gpus else ""


def _hw_total_vram_gb(hw: dict | None) -> int | str:
    gpus = (hw or {}).get("gpu") or []
    if not gpus:
        return ""
    return sum(round(g.get("vram_total_mb", 0) / 1024) for g in gpus)


def _hw_compute_cap(hw: dict | None) -> float | str:
    gpus = (hw or {}).get("gpu") or []
    if not gpus:
        return ""
    return gpus[0].get("compute_cap") or ""


def _hw_cpu(hw: dict | None) -> str:
    return (hw or {}).get("cpu") or ""


def _hw_ram(hw: dict | None) -> float | str:
    return (hw or {}).get("ram_total_gb") or ""


def _hw_platform(hw: dict | None) -> str:
    return (hw or {}).get("platform") or ""


def _hw_gpu_field(hw: dict | None, field: str, default="") -> str | int | float:
    gpus = (hw or {}).get("gpu") or []
    return gpus[0].get(field, default) if gpus else default


def _hw_str(hw: dict | None, field: str) -> str:
    return str((hw or {}).get(field) or "")


# ── HF scout enrichment ───────────────────────────────────────────────────────

def _load_scout_state(script_dir: Path) -> dict[str, dict]:
    """Return {repo_id: repo_record} from output/hf-scout-state.json, or {}."""
    path = script_dir / "output" / "hf-scout-state.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("repos", {})
    except Exception:
        return {}


def _scout_downloads(scout: dict[str, dict], hf_repo: str) -> int | str:
    if not hf_repo or hf_repo not in scout:
        return ""
    return scout[hf_repo].get("downloads") or ""


def _scout_gguf_gb(scout: dict[str, dict], hf_repo: str) -> float | str:
    """Size (GB) of the suggested GGUF file from the scout state."""
    if not hf_repo or hf_repo not in scout:
        return ""
    rec = scout[hf_repo]
    sug = rec.get("suggested_file")
    if not sug:
        return ""
    size = next((f["size"] for f in rec.get("files", []) if f["name"] == sug), None)
    if not size:
        return ""
    return round(size / 1024 ** 3, 1)


# ── Context summary helpers ───────────────────────────────────────────────────

_CONTEXT_TASKS = [
    "context_8k", "context_32k", "context_64k", "context_128k", "context_256k",
]
_CTX_COL = {t: t.replace("context_", "ctx_") for t in _CONTEXT_TASKS}

_SHORT_ERROR: dict[str, str] = {
    "CTX_TRUNCATED":                "TRUNC",
    "SKIPPED_CTX":                  "SKIP_CTX",
    "SKIPPED_VRAM":                 "SKIP_VRAM",
    "SKIPPED_ENV":                  "SKIP_ENV",
    "TOOL_ERROR":                   "T/O",
    "NO_BLOCKS":                    "FAIL",
    "TESTS_STILL_FAIL":             "FAIL",
    "EDITED_NONEDITABLE_FILE":      "FAIL",
    "BASELINE_PASSED_INVALID_TASK": "FAIL",
}


# ── Row builders ──────────────────────────────────────────────────────────────

def _run_date(path: Path) -> str:
    mtime = path.stat().st_mtime
    return datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%d")


_INFRA_ERROR_KINDS = frozenset({"CTX_TRUNCATED", "TOOL_ERROR", "SKIPPED_CTX", "SKIPPED_VRAM", "SKIPPED_ENV"})


def _difficulty_summary(recs: list[dict]) -> str:
    """'L1:6/6 L2:4/5 L3:2/3' — skip levels with no tasks.

    Infrastructure failures (TOOL_ERROR, SKIPPED_CTX, SKIPPED_VRAM, CTX_TRUNCATED)
    are excluded from the count so hardware limits don't penalise capability scores.
    """
    by_level: dict[int, list[bool]] = {}
    for r in recs:
        if r.get("error_kind") in _INFRA_ERROR_KINDS:
            continue
        lvl = DIFFICULTIES.get(r["task"], 0)
        if lvl:
            by_level.setdefault(lvl, []).append(r["tests_pass"])
    parts = []
    for lvl in sorted(by_level):
        passes = sum(by_level[lvl])
        total = len(by_level[lvl])
        parts.append(f"L{lvl}:{passes}/{total}")
    return "  ".join(parts)


def summary_rows(path: Path, results: list[dict], hw: dict | None,
                 scout: dict[str, dict] | None = None) -> list[dict]:
    """One row per (model, backend) pair."""
    run_date = _run_date(path)
    gpu = _hw_gpu(hw)
    cpu = _hw_cpu(hw)
    ram_gb = _hw_ram(hw)
    platform = _hw_platform(hw)

    # Group by model + backend
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in results:
        key = (r["model"], r.get("backend", "ollama"))
        groups.setdefault(key, []).append(r)

    gpu_count         = _hw_gpu_count(hw)
    total_vram_gb     = _hw_total_vram_gb(hw)
    compute_cap       = _hw_compute_cap(hw)
    gpu_driver        = _hw_gpu_field(hw, "driver")
    vram_free_mb      = _hw_gpu_field(hw, "vram_free_mb")
    gpu_temp_c        = _hw_gpu_field(hw, "temp_c")
    gpu_power_limit_w = _hw_gpu_field(hw, "power_limit_w")
    cuda_toolkit      = _hw_str(hw, "cuda_toolkit")
    llama_server_ver  = _hw_str(hw, "llama_server_version")
    ollama_ver        = _hw_str(hw, "ollama_version")
    storage           = ((hw or {}).get("models_storage") or {}).get("transport", "")

    rows = []
    for (model, backend), recs in groups.items():
        passed = sum(1 for r in recs if r["tests_pass"])
        total = len(recs)
        toks = [r["tok_per_s"] for r in recs if r.get("tok_per_s", 0) > 0]
        avg_tok = round(sum(toks) / len(toks), 1) if toks else 0.0
        total_wall = round(sum(r["wall_s"] for r in recs), 1)
        hf_repo = next((r["hf_repo"] for r in recs if r.get("hf_repo")), "")

        err_counts: dict[str, int] = {}
        for r in recs:
            k = r.get("error_kind") or ""
            if k:
                err_counts[k] = err_counts.get(k, 0) + 1

        _scout = scout or {}
        rows.append({
            "source_file":        path.name,
            "run_date":           run_date,
            "gpu":                gpu,
            "gpu_count":          gpu_count,
            "total_vram_gb":      total_vram_gb,
            "compute_cap":        compute_cap,
            "gpu_driver":         gpu_driver,
            "vram_free_mb":       vram_free_mb,
            "gpu_temp_c":         gpu_temp_c,
            "gpu_power_limit_w":  gpu_power_limit_w,
            "cpu":                cpu,
            "ram_gb":             ram_gb,
            "platform":           platform,
            "cuda_toolkit":       cuda_toolkit,
            "llama_server_ver":   llama_server_ver,
            "server_name":        _server_name(hw, backend),
            "ollama_ver":         ollama_ver,
            "models_storage":     storage,
            "model":              model,
            "backend":            backend,
            "hf_repo":            hf_repo,
            "hf_downloads":       _scout_downloads(_scout, hf_repo),
            "hf_gguf_gb":         _scout_gguf_gb(_scout, hf_repo),
            "tasks_passed":       passed,
            "tasks_total":        total,
            "pass_pct":           round(passed / total * 100, 1) if total else 0.0,
            "avg_tok_per_s":      avg_tok,
            "total_wall_s":       total_wall,
            "skill":              _difficulty_summary(recs),
            "slow":               sum(1 for r in recs if r.get("slow")),
            "ctx_truncated":      err_counts.get("CTX_TRUNCATED", 0),
            "skipped_vram":       err_counts.get("SKIPPED_VRAM", 0),
            "skipped_ctx":        err_counts.get("SKIPPED_CTX", 0),
            "no_blocks":          err_counts.get("NO_BLOCKS", 0),
            "tests_still_fail":   err_counts.get("TESTS_STILL_FAIL", 0),
            "tool_error":         err_counts.get("TOOL_ERROR", 0),
        })
    return rows


def _server_name(hw: dict | None, backend: str) -> str:
    """Engine that llama_server_ver belongs to: "llama-server", "vllm", or "" when there is none.

    Result files from before 2026-09-16 lack hw["server_name"]; their version came from the vllm
    binary on vllm runs and from llama-server otherwise."""
    name = _hw_str(hw, "server_name")
    if name:
        return name
    if not _hw_str(hw, "llama_server_version"):
        return ""
    return "vllm" if backend == "vllm" else "llama-server"


def detail_rows(path: Path, results: list[dict], hw: dict | None,
                scout: dict[str, dict] | None = None) -> list[dict]:
    """One row per task record."""
    run_date          = _run_date(path)
    gpu               = _hw_gpu(hw)
    gpu_count         = _hw_gpu_count(hw)
    total_vram_gb     = _hw_total_vram_gb(hw)
    compute_cap       = _hw_compute_cap(hw)
    gpu_driver        = _hw_gpu_field(hw, "driver")
    vram_free_mb      = _hw_gpu_field(hw, "vram_free_mb")
    gpu_temp_c        = _hw_gpu_field(hw, "temp_c")
    gpu_power_limit_w = _hw_gpu_field(hw, "power_limit_w")
    cpu               = _hw_cpu(hw)
    ram_gb            = _hw_ram(hw)
    platform          = _hw_platform(hw)
    cuda_toolkit      = _hw_str(hw, "cuda_toolkit")
    llama_server_ver  = _hw_str(hw, "llama_server_version")
    ollama_ver        = _hw_str(hw, "ollama_version")
    storage           = ((hw or {}).get("models_storage") or {}).get("transport", "")

    _scout = scout or {}
    rows = []
    for r in results:
        m = r.get("metrics") or {}
        hf_repo = r.get("hf_repo", "")
        rows.append({
            "source_file":        path.name,
            "run_date":           run_date,
            "gpu":                gpu,
            "gpu_count":          gpu_count,
            "total_vram_gb":      total_vram_gb,
            "compute_cap":        compute_cap,
            "gpu_driver":         gpu_driver,
            "vram_free_mb":       vram_free_mb,
            "gpu_temp_c":         gpu_temp_c,
            "gpu_power_limit_w":  gpu_power_limit_w,
            "cpu":                cpu,
            "ram_gb":             ram_gb,
            "platform":           platform,
            "cuda_toolkit":       cuda_toolkit,
            "llama_server_ver":   llama_server_ver,
            "server_name":        _server_name(hw, r.get("backend", "ollama")),
            "ollama_ver":         ollama_ver,
            "models_storage":     storage,
            "model":              r["model"],
            "backend":            r.get("backend", "ollama"),
            "hf_repo":            hf_repo,
            "hf_downloads":       _scout_downloads(_scout, hf_repo),
            "hf_gguf_gb":         _scout_gguf_gb(_scout, hf_repo),
            "task":               r["task"],
            "difficulty":         DIFFICULTIES.get(r["task"], ""),
            "pass":               r["tests_pass"],
            "partial":            record_score(r),
            "build_errors":       (record_build(r) or {}).get("errors", ""),
            "unity_errors":       len((record_build(r) or {}).get("unity", [])) if record_build(r) else "",
            "slow":               r.get("slow", False),
            "error_kind":         r.get("error_kind") or "",
            "tok_per_s":          r.get("tok_per_s", 0.0),
            "wall_s":             r.get("wall_s", 0.0),
            "prompt_tokens":      m.get("prompt_eval_count", ""),
            "gen_tokens":         m.get("eval_count", ""),
            "num_ctx":            m.get("num_ctx", ""),
            "ctx_truncated":      r.get("ctx_truncated", False),
            "response_truncated": r.get("response_truncated", False),
        })
    return rows


def context_summary_rows(path: Path, results: list[dict], hw: dict | None) -> list[dict]:
    """One condensed row per (model, backend) — context speed profile.

    Context task columns show tok/s on pass (with ~ suffix for PASS_BUT_SLOW),
    a short error code on failure, or — when the task was not run.
    The ctx_256k column is always included here; main() drops it if all rows are —.
    """
    run_date = _run_date(path)
    total_vram_gb = _hw_total_vram_gb(hw)

    groups: dict[tuple[str, str], list[dict]] = {}
    for r in results:
        key = (r["model"], r.get("backend", "ollama"))
        groups.setdefault(key, []).append(r)

    rows = []
    for (model, backend), recs in groups.items():
        passed = sum(1 for r in recs if r["tests_pass"])
        total = len(recs)
        by_task = {r["task"]: r for r in recs}

        row: dict = {
            "run_date":  run_date,
            "model":     model,
            "backend":   backend,
            "vram_gb":   total_vram_gb,
            "pass_pct":  f"{round(passed / total * 100, 1) if total else 0.0}%",
        }

        for task_id in _CONTEXT_TASKS:
            col = _CTX_COL[task_id]
            r = by_task.get(task_id)
            if r is None:
                row[col] = "—"
            elif r["tests_pass"]:
                val = f"{r.get('tok_per_s', 0.0):.1f}"
                if r.get("slow"):
                    val += "~"
                row[col] = val
            else:
                ek = r.get("error_kind") or ""
                row[col] = _SHORT_ERROR.get(ek, "FAIL")

        rows.append(row)
    return rows


# ── Sorting ───────────────────────────────────────────────────────────────────

_EMPTY_VALS = {"", "—", "none", "null"}


def _apply_sort(rows: list[dict], col: str, reverse: bool) -> list[dict]:
    """Sort rows by col, direction controlled by reverse.  Empties always last.

    Tries numeric sort first (strips trailing ~/%); falls back to case-insensitive
    string sort if any value cannot be parsed as float.  The two groups (empties
    and non-empties) are sorted independently so empties are always appended at
    the end regardless of direction.
    """
    def _raw(row: dict) -> str:
        v = row.get(col, "")
        return "" if (v is None or str(v).strip().lower() in _EMPTY_VALS) else str(v)

    empties = [r for r in rows if _raw(r) == ""]
    rest    = [r for r in rows if _raw(r) != ""]

    def _num_key(row: dict) -> float:
        return float(_raw(row).rstrip("~%").strip())

    try:
        rest.sort(key=_num_key, reverse=reverse)
    except ValueError:
        rest.sort(key=lambda r: _raw(r).lower(), reverse=reverse)

    return rest + empties


# ── Formatters ────────────────────────────────────────────────────────────────

def fmt_json(rows: list[dict]) -> str:
    return json.dumps(rows, indent=2, ensure_ascii=False)


def fmt_csv(rows: list[dict]) -> str:
    """Semicolon-delimited, every cell double-quoted (Nordic CSV)."""
    if not rows:
        return ""
    buf = io.StringIO()
    keys = list(rows[0].keys())
    writer = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(keys)
    for row in rows:
        writer.writerow([row.get(k, "") for k in keys])
    return buf.getvalue()


def fmt_markdown(rows: list[dict]) -> str:
    if not rows:
        return "_No results._\n"
    keys = list(rows[0].keys())
    # column widths
    widths = {k: len(k) for k in keys}
    for row in rows:
        for k in keys:
            widths[k] = max(widths[k], len(str(row.get(k, ""))))

    def _row(values: list[str]) -> str:
        cells = (f" {v:<{widths[k]}} " for k, v in zip(keys, values))
        return "|" + "|".join(cells) + "|"

    sep = "|" + "|".join("-" * (widths[k] + 2) for k in keys) + "|"
    lines = [
        _row(keys),
        sep,
        *(_row([str(row.get(k, "")) for k in keys]) for row in rows),
    ]
    return "\n".join(lines) + "\n"


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Aggregate benchmark results into a sharable dataset",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "files", nargs="*", metavar="FILE",
        help="Result JSON files (default: all output/*.json)",
    )
    parser.add_argument(
        "--format", choices=["json", "csv", "markdown"], default="markdown",
        dest="fmt",
        help="Output format (default: markdown)",
    )
    parser.add_argument(
        "--out", metavar="PATH",
        help="Write to file instead of stdout",
    )
    parser.add_argument(
        "--detail", action="store_true",
        help="One row per task instead of one row per model",
    )
    parser.add_argument(
        "--summary", action="store_true",
        help=(
            "Context speed profile: one row per model with pass%% and "
            "tok/s for each context size (8k/32k/64k/128k/256k). "
            "ctx_256k column is omitted when no model ran that task."
        ),
    )
    parser.add_argument(
        "--sort-by", nargs="+", metavar=("COLUMN", "DIR"),
        help=(
            "Sort by column name, with optional direction: asc or desc. "
            "Examples: --sort-by model  /  --sort-by pass_pct desc  "
            "(default: run_date desc)"
        ),
    )
    args = parser.parse_args()

    # Parse --sort-by into (column, reverse)
    sort_col = "run_date"
    sort_reverse = True   # default: newest first
    if args.sort_by:
        sort_col = args.sort_by[0]
        if len(args.sort_by) >= 2:
            direction = args.sort_by[1].lower()
            if direction not in ("asc", "desc"):
                parser.error(f"--sort-by direction must be 'asc' or 'desc', got {args.sort_by[1]!r}")
            sort_reverse = direction == "desc"
        else:
            sort_reverse = False   # explicit column with no direction → asc

    # Resolve input files
    _NON_RESULT_FILES = {"compare-history.json", "hf-scout-state.json"}
    if args.files:
        paths = [Path(f) for f in args.files]
    else:
        output_dir = SCRIPT_DIR / "output"
        paths = sorted(p for p in output_dir.glob("*.json")
                       if p.name not in _NON_RESULT_FILES)
        if not paths:
            sys.exit("No result files found in output/")

    scout = _load_scout_state(SCRIPT_DIR)

    all_rows: list[dict] = []
    for path in paths:
        try:
            results, hw = load_file(path)
        except Exception as exc:
            print(f"Skipping {path.name}: {exc}", file=sys.stderr)
            continue
        if args.summary:
            rows = context_summary_rows(path, results, hw)
        elif args.detail:
            rows = detail_rows(path, results, hw, scout)
        else:
            rows = summary_rows(path, results, hw, scout)
        all_rows.extend(rows)

    if not all_rows:
        sys.exit("No data found.")

    # Drop ctx_256k column from --summary output when no model ran that task
    if args.summary and all(r.get("ctx_256k", "—") == "—" for r in all_rows):
        for r in all_rows:
            r.pop("ctx_256k", None)

    # Validate sort column exists, then sort
    if sort_col not in all_rows[0]:
        available = ", ".join(all_rows[0].keys())
        sys.exit(f"Unknown sort column {sort_col!r}. Available: {available}")
    all_rows = _apply_sort(all_rows, sort_col, sort_reverse)

    formatters = {"json": fmt_json, "csv": fmt_csv, "markdown": fmt_markdown}
    output = formatters[args.fmt](all_rows)

    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"Written to {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(output)


if __name__ == "__main__":
    main()
