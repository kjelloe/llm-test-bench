---
name: bench-history
description: Look up a model's past benchmark results, its config notes, an earlier investigation, or a task group's tables and findings in llm-test-bench. Use before running, scouting or comparing a model, before changing a task in gamedev/fastengine/fastengine_gl/rust, when a question names an earlier run (t1..t136), or when adding new results.
---

# Benchmark history lookup

CLAUDE.md keeps the rules and summaries; the detail moved out on 2026-12-13 (verbatim, nothing dropped):

| File | Holds |
|---|---|
| `docs/claude/model-results.md` | Per-model table (one row per model × GPU config, ~100 models), per-model budget/template notes, the precision canaries and cross-GPU sweeps in full, model & task insights, old scout notes, extended investigations (qwen3.8-flash-next pin and bisection, DeepSeek-V4.1 PoC, forks, MTP, tiel-coder) |
| `docs/claude/task-groups.md` | gamedev / gamedev_diag / fastengine / fastengine_diag / fastengine_gl / rust: task tables with levels, sources and traps, every wave's result tables, findings reported to other projects, backlogs |
| `docs/claude/vllm-notes.md` | vLLM backend: plugin, AWQ/GPTQ, the 5060 Ti box's runs, concurrency tables, WSL notes |
| `reports/models-status-December-2026.md` (symlink into llm-service-provider) | Latest score per kept model, recomputed from `output/` |
| `docs/plan-2026-10-10.md` | Dated run log and decisions (t-numbers), newest at the end |
| `docs/open-tasks.md` | What is queued, waiting, or on the maydo list |
| `output/*.json` | Raw records; `lib.test_results.record_score` gives partial credit |

## How to look things up

- A model: `grep -n "<model name>" docs/claude/model-results.md` (table rows start with `| <model>`), then the scorecard row, then
  `grep -n "<model>" docs/plan-2026-10-10.md` for later runs.
- A task: `grep -n "<task_id>" docs/claude/task-groups.md`; levels live in `lib/tasks.py`.
- A run: `grep -n "t1NN" docs/plan-2026-10-10.md CLAUDE.md`.

## When adding results

- New model results: a row in `docs/claude/model-results.md`'s table (one row per model × GPU config), a line in the plan doc,
  and the scorecard when the model is kept. Only a change of pick or a new rule goes into CLAUDE.md itself.
- Task-group tables keep the `| \`task\` | L |` shape: `tests/test_task_levels_doc.py` reads levels from them.
- Keep CLAUDE.md under ~100k characters; move detail here instead of growing it.
