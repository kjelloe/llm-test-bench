### Overview

This repo contains a local, reproducible benchmark harness for evaluating LLMs served by **llama-server** (primary, spawned per-model via `LlamaServerManager`) or **Ollama** (secondary) across three capability dimensions:

- **Coding (v1 — implemented):** fix broken code so deterministic tests pass.
- **Context & retrieval (v1 — implemented):** find information in long documents; profile tok/s collapse at different context sizes; multi-hop cross-reference retrieval across document positions.
- **Structured reasoning (v2 — planned):** structured Q&A across multiple documents with match-type grading.
- **Agent tasks (v3 — early design):** use tools to accomplish goals in a real environment.

All implemented tasks share the same harness (`bench.py`), protocol (`BEGIN_FILE/END_FILE` into `answer.txt`), and comparison table. This document covers the implemented architecture and the planned extensions.

For the coding benchmark specifically, the harness scores models on:

- **Correctness:** do tests pass after applying the model's edits?
- **Edit validity:** did the model produce machine-parseable edits?
- **Safety/discipline:** did it modify only allowed files?
- **Performance:** wall-clock time, tokens/sec, prompt/eval token counts

Key design choice: use a **whole-file edit protocol** instead of diffs (more robust for local models).

### Repository Layout

```
# ── Coding benchmark (v1 — implemented) ─────────────────────────────────────
bench.py                  CLI runner — orchestrates model × task matrix
requirements.txt          pytest + nvidia-ml-py (optional; bench runs without it)
install.sh                Interactive installer: checks and installs missing dependencies
run.sh                    Venv setup + bench.py entrypoint; sources .gpu-mode; in multi-GPU mode (3+ GPUs) runs a pre-flight power-limit check (lib/power_check.py) and aborts if unsafe (MAX_PSU_WATT/SKIP_POWER_CHECK env vars; added 2026-08-29 after a hard-crash incident, see hw-upgrade-july-2026.md); before every run warns about competing work — processes above half a core, GPUs already holding >3 GB VRAM (lib/load_check.py; BENCH_ABORT_ON_BUSY=1 aborts instead; added 2026-10-09, the rig is shared with a Unity builder); auto-starts hwmonitor/hwmonitor.py in background (pass --no-hwmonitor to skip — but keep it enabled for sustained/heavy/multi-GPU/new-architecture testing)
gpu-mode.sh               Lists detected GPUs; toggles/sets single vs. multi-GPU mode; writes .gpu-mode (gitignored)
gpuclock.sh               GPU clock lock: status | lock [--memory] | unlock [--memory] [--print]; under WSL runs nvidia-smi in an elevated PowerShell (UAC) or prints the admin command; run.sh calls it before multi-GPU runs when BENCH_LOCK_CLOCKS=auto (--lock-clocks), else prints a hint
compare.sh                Runs a model set (default/extended/full); reads models/*.txt; --num-predict 8000; forwards extra args
configure.sh              Prints current env variable state with set instructions; interactive wizard sets backend, URLs, paths, HF token, and runs the model optimizer (Step 7)
strata-run.sh             Starts a Strata server (Niko1221/Strata or a fork from a JSON config; ro99/strata with --ro99), waits until it serves, runs run.sh --backend openai-ext against it, stops it on any exit
compare-results.sh        Merges two result JSONs and prints speed summary + full task table for backend comparison; thin wrapper for lib/compare_results.py
statistics.sh             Aggregates output/*.json into a flat dataset (markdown/CSV/JSON); supports --summary, --detail, --sort-by; --estimate-vram (VRAM scalability table via lib/estimate_vram.py); --export/--import (cross-hardware result sharing via lib/export.py); thin wrapper
fetch-hf.sh               Downloads GGUF files from HuggingFace Hub based on hf: fields in models/*.txt; thin wrapper for lib/fetch_hf.py
search-hf.sh              Searches HuggingFace Hub for GGUF files; suggests models/*.txt lines to paste; thin wrapper for lib/search_hf.py
scout-hf.sh               Periodically scans HuggingFace for new GGUFs relevant to coding + context benchmarks; diffs against saved state to show new/updated/gone repos; also scans HF's trending GGUF list (2026-11-07); thin wrapper for lib/scout_hf.py
show-all-models.sh        Runs ollama show on every locally installed model
test-adaptive-kv-streaming-blackwell.sh  Standalone, self-contained repro/test script for the RaymondHuang210129/llama.cpp-adaptive-kv-streaming fork on a Blackwell-generation GPU (RTX 50-series) — investigated 2026-09-01/02, crashes on this rig's Ada/Ampere GPUs; not part of the benchmark harness, does not depend on this repo being present on the target machine; run manually when Blackwell hardware is available (see CLAUDE.md and next-runs.md for the investigation)
lib/optimize_models.py    Hardware-aware llama-server param optimizer: detects GPU/VRAM/compute, suggests ngl, split_mode, tensor_split, flash_attn, n_cpu_moe, KV cache type, batch sizes; writes back to models/*.txt; --suggest-ctx prints DEFAULT_CTX for configure.sh
preflight.sh              Dependency checker (GPU, Ollama, models, Python, Node, .NET)
fetch.sh                  Pulls models by set name, set file path, or bare model name
lib/                      Python support modules (imported by bench.py and shell wrappers)
  tasks.py                Task dataclass, built-in task definitions, prompt builder, subprocess helpers
  ollama_client.py        POST /api/chat (non-streaming), metrics extraction; unload_model()
  llama_server_client.py  LlamaServerManager (spawn/restart/stop llama-server process) + chat() for OpenAI-compatible /v1/chat/completions; same interface as ollama_client; order-independent by default (--parallel 1 unless the model sets parallel, cache_prompt false; BENCH_ORDER_INDEPENDENT=0 / BENCH_CACHE_PROMPT=1 restore the server defaults; recorded as hardware.order_independent); a daemon thread drains the server's stderr (last 200 lines kept for crash messages) so a long session never blocks on a full pipe
  vllm_client.py          VLLMManager (spawn/restart/stop vllm serve process) + chat() for OpenAI-compatible /v1/chat/completions; mirrors LlamaServerManager interface exactly
  mlx_client.py           chat() for an external mlx_lm.server (Apple Silicon; never started/stopped/loaded by the harness), server_info()/model_listed() for /health + /v1/models; stdlib only
  openai_ext_client.py    chat() for an OpenAI-compatible server on this machine the harness does not own (Strata); server_info()/served_model() for /v1/models, chat_as() names the served model; tok/s only from llama.cpp-style timings; stdlib only
  openrouter_catalog.py   --backend openrouter: API key (env or .env, never OPENAI_API_KEY), model resolution (GET /v1/model/{id}; routing variants kept, :batch/:online/:thinking rejected), catalog/endpoint listing for or-models.sh; chat goes through openai_ext_client.chat(api_key=, extra_body=) with 429/502/503 retries and provider/cost/reasoning-token notes
  model_config.py         Parses models/*.txt 3-field format (ollama-name gguf-file params) into ModelConfig dataclasses
  parsing.py              BEGIN_FILE/END_FILE parser, allow-list validation
  reporting.py            Comparison table (paginated), failure detail, JSON writer
  gpu_monitor.py          pynvml GPU telemetry: snapshots, peak poller, idle-wait with VRAM drain check
  hw_snapshot.py          Hardware snapshot: GPU list (nvidia-smi — name, VRAM, compute_cap, driver, thermal, power), CPU, RAM, platform, CUDA, Ollama/llama-server versions, storage type
  gpu_monitor.py (stall)  StallClock + launch_stall_watch: during each request, if every GPU stays at ≤1% for 300 s
                          (BENCH_STALL_ABORT_S) bench stops the server; the record is marked "stalled" and
                          statistics.load_file drops it (tests/test_stall_watch.py; added 2026-10-12)
  load_check.py           Pre-flight competing-work check (CPU hogs, busy GPUs; with --multi-gpu also unlocked GPU core clocks, 2026-10-12) for every run; evaluate() is pure and unit-tested (tests/test_load_check.py), main() samples /proc CPU ticks over 2 s (ps %CPU is a lifetime average and misses fresh bursts) plus nvidia-smi, ignoring its own process tree; added 2026-10-09; without /proc (macOS) the CPU check is skipped, not crashed (2026-11-04)
  power_check.py          Pre-flight GPU power-limit safety check for multi-GPU runs; evaluate() is the pure decision function (unit-tested in tests/test_power_check.py), main() wraps it with an nvidia-smi query for run.sh to call; added 2026-08-29
hwmonitor/
  hwmonitor.py            Standalone hardware watchdog: polls GPU (nvidia-smi), CPU (/sys/class/thermal), RAM (/proc/meminfo) at configurable interval; WARN/CRIT on threshold breach; on CRIT sends SIGINT → SIGTERM to bench.py; run.sh starts this automatically in --quiet mode (WARN/CRIT to stderr, data to log only)
  SPEC.md                 hwmonitor specification, threshold reference, CLI flags, integration notes
  history.py              compare-history.json writer (cmd_save) and header printer (cmd_show)
  statistics.py           Dataset builder: default mode (one row per model/backend), --summary (context speed profile: pass% + tok/s per context size with TRUNC/SKIP/FAIL codes and auto-dropped ctx_256k column), --detail (one row per task); --sort-by COLUMN [asc|desc] with run_date desc default; HF scout enrichment (hf_downloads, hf_gguf_gb) cross-referenced from hf-scout-state.json; new summary fields: slow, skipped_vram, skipped_ctx; MLX files (hardware.inference_host) are described by the inference Mac (chip, unified memory as RAM, macOS, mlx-lm version), never by the grading machine's GPUs (2026-11-04)
  compare_results.py      Merges two result JSONs and prints speed summary + full task comparison table
  fetch_hf.py             Downloads GGUF files from HuggingFace Hub based on hf: fields in models/*.txt; skips a model if its exact gguf_file already exists in $LLAMA_MODELS_DIR (no rename/collision handling); sets HF_HUB_DISABLE_XET=1 by default (setdefault — an explicit override wins) after HF's Xet backend repeatedly stalled on large multi-part GGUF downloads (confirmed 2026-08-28/30 on 100+ GB files) with no error, just silently stopping progress. GOTCHA: any ad hoc `hf_hub_download(local_dir=...)` call outside this script (e.g. one-off manual downloads) has the same no-collision behavior and will silently delete/overwrite a same-named file mid-transfer if one already exists at that path — always download to a scratch dir, verify (size/SHA256), then `mv` into place; never point `local_dir` straight at a directory holding files worth keeping. Confirmed the hard way 2026-08-20 (see CLAUDE.md's qwen3.8:27b section) — recovered via a pinned HF revision + the `.metadata` sidecar's saved SHA256.
  search_hf.py            Searches HuggingFace Hub for GGUF files matching model names; suggests models/*.txt lines
  scout_hf.py             Scans HuggingFace Hub across curated coding/context model queries; saves state snapshot; diffs on re-run to report new, updated, and gone repos; VRAM fit labels (✓/~/✗) for 24 GB cards
  estimate_vram.py        VRAM scalability estimation table: reads anchor measurements from output/*.json, applies bandwidth-ratio heuristics to project tok/s at 16V/24V/2×16V/2×24V/2×32V tiers for both 8k and 128k context
  export.py               Cross-hardware result sharing: --export bundles output/*.json into a sharable archive with per-instance ID and GPU slug; --import extracts runs into output/ with collision-free naming (results-import-<gpu_slug>-<instance_id>-<file>.json); same-instance re-import overwrites (update), different instance coexists
output/                   Runtime artifacts — git-ignored, created on first run
  results-compare.json    Written by compare.sh (default set, ollama backend)
  results-compare-ls.json Written by compare.sh --backend llama-server
  results-compare-vl.json Written by compare.sh --backend vllm
  results-<set>.json      Written by compare.sh <set> (e.g. extended, full)
  results.json            Written by run.sh / bench.py --out default
  compare-history.json    Run summaries + per-model history archive
tests/
  conftest.py             sys.path shim
  test_parsing.py             Unit tests for the BEGIN_FILE/END_FILE parser
  test_model_config.py        Unit tests for the models/*.txt parser (ModelConfig, max_ctx, hf: field)
  test_llama_server_client.py Unit tests for llama_server_client._parse_body (reasoning_content fallback, timings, content/thinking split) plus the foreign-port-occupant startup guard and the LLAMA_SERVER_PORT env override (reloads the module with the env var set, not just a monkeypatched constant)
  test_llama_server_flags.py  Unit tests for _bool_flag — emits --load-mode none vs legacy --no-mmap depending on whether the target binary's --help lists --load-mode
  test_harness_e2e.py         End-to-end harness self-test: mock chat_fn exercises run_one() pipeline (PASS / NO_BLOCKS / TESTS_STILL_FAIL / EDITED_NONEDITABLE_FILE) + comparison table render + skill-level logic + llama-server vs Ollama system message; no Ollama or llama-server required
  test_load_check.py          Unit tests for lib/load_check.evaluate() — CPU-hog and busy-GPU flagging, own process tree ignored, ordering; clock_warnings() for unlocked GPU clocks
  test_task_requires.py       Task.requires → missing_requirements and SKIPPED_ENV as an infrastructure skip
  test_gpuclock.py            gpuclock.sh against a stand-in nvidia-smi: printed lock/unlock commands, PowerShell quoting, status verdict
  test_task_levels_doc.py     task levels in SPEC.md and docs/claude/task-groups.md's task tables match lib/tasks.py (added after the 2026-10-14 re-level left SPEC stale)
  test_power_check.py         Unit tests for lib/power_check.evaluate() — safe/unsafe budget math, uncapped-GPU detection, min_gpus threshold, remediation message contents
  test_export_task.py         Unit tests for --export-task (TASK.md/PROMPT.txt/starting-files bundling from lib/tasks.TASK_MAP); every opt-in task exports its editable and context files and no *.reference.* file
  test_hwmonitor.py           Unit tests for hwmonitor's WARN/CRIT threshold state machine and hotspot-probe fallback (mocked subprocess/nvidia-smi)
  test_reporting.py           Unit tests for lib/reporting._skill_level / _peak_skill_level (consecutive-tier vs peak-tier scoring logic)
  test_hw_snapshot.py         Unit tests for hw_summary — the results header attributes llama_server_ver to the right serving engine
  test_statistics_server_name.py  Unit tests for statistics._server_name — same engine-attribution logic, exercised from the aggregation side
  test_powerlimit_output.py   Regression test for powerlimit.sh's WSL2 elevated-PowerShell one-liner (invokes the real script; skipped off-WSL2 since the non-WSL path calls sudo nvidia-smi for real)
  test_hangwatch.py           llamacpp/hangwatch.sh "task still in progress" detection
  test_test_results.py        Partial-credit parsing (xunit, node:test, pytest per-test lines and summary counts; cargo's in test_rust_tasks.py), test_weights, and C# build-error classification (Unity rules)
  test_rust_tasks.py          rust group: every reference passes end to end through run_one while the stub fails; cargo per-test lines and
                              summaries, rustc error[Exxxx] build errors; fixture generators reproduce fixtures/ byte for byte
  test_strata_run.py          strata-run.sh against stand-in Strata servers (Niko/fork, the 0.2.2x terminal/serve layout with STRATA_PYTHON, ro99)
  test_unity_shim_sync.py     Opt-in task guards: UnityShim copies match the canonical one, every gamedev/fastengine task has a *.reference.* solution, every test_weights key names a real test, diag keys match their generator, every fixture generator (Node, Python, Chromium via Playwright, incl. cs_css_alpha_linear's screenshot) regenerates its fixtures byte for byte and none is unguarded; GL tasks carry the canonical Raylib-cs API excerpt and ApiDump regenerates it; weight keys may name tests in a hidden grader the test command runs
  test_run_sh_pip_bootstrap.py  Static regression guard for run.sh's venv/pip setup (ensurepip fallback present; requirements.txt installed via "$VENV/bin/python3" -m pip, never a bare pip — see the Debian externally-managed-environment finding in CLAUDE.md)
task_data/
  node_slugify/           package.json, src/slug.js (baseline), tests/slug.test.js
  python_safe_div/        calc.py (baseline), conftest.py, tests/test_calc.py
  dotnet_sas/             MicroAzureSas.sln, src/…/SasHelper.cs (baseline), tests/…/SasHelperTests.cs
  node_csv_parser/        package.json, src/csv.js (baseline), tests/csv.test.js
  python_lru_cache/       lru_cache.py (baseline), conftest.py, tests/test_lru_cache.py
  python_lfu_cache/       lfu_cache.py (baseline), tests/test_lfu_cache.py
  python_minheap/         minheap.py (baseline), tests/test_minheap.py
  python_multifile_rename/ product.py (context), inventory.py + reports.py (baseline, 2 editable files), tests/
  node_memoize_bug/       package.json, src/memoize.js (baseline), src/pricing.js (context), tests/pricing.test.js
  python_ledger_bug/      ledger.py (baseline), account.py (context), tests/test_ledger.py
  python_expr_eval/       expr_eval.py (baseline), tests/test_expr_eval.py
  python_dijkstra/        dijkstra.py (baseline), tests/test_dijkstra.py
  python_hashmap/         hashmap.py (baseline), tests/test_hashmap.py
  python_tokenizer/       tokenizer.py (baseline), tests/test_tokenizer.py   — min_predict=12000  [state machine: ESCAPE→INIT bug; fix is ESCAPE→STRING]
  csv_nordic_property/    data.csv (5 000 rows × 103 cols, Nordic CSV), data_sample.csv (5-row sample for prompt), solution.py (skeleton), test_solution.py  — min_predict=12000  model_timeout=600  [code-gen from scratch: 10 data questions → answers.txt + quantile transform → output.csv]
  python_config_loader/   config.py (baseline), tests/test_config_loader.py  — min_predict=8000  [L2 web: env-config loader; bugs: no whitespace-strip, empty-string doesn't fall back to default]
  bash_preflight/         preflight.sh (baseline), tests/test_preflight.py  — min_predict=8000  [L2 web: bash prereq checker; bugs: always prints OK, always exits 0; tested via pytest subprocess]
  node_express_validation/ src/app.js (context), src/router.js (baseline), tests/router.test.js, package.json  — setup: npm install  min_predict=8000  [L3 web: Express POST /items; bugs: wrong status 200→201, non-numeric price, negative price, whitespace-only name]
  python_fastapi_endpoint/ products.py (baseline), tests/test_products.py  — setup: pip install fastapi httpx  min_predict=8000  [L3 web: FastAPI products API; bugs: POST returns 200, GET returns 500 for missing→404, no price/name validation]
  node_para_core/         src/game.js (stub), tests/game.test.js (7 tests), package.json  — min_predict=4000  [L6 step 1: constructor, processInput, tick, isOver, getResult, getState; seeded RNG]
  node_para_turret/       src/game.js (step-1 ref + stubs), tests/game.test.js (17 tests)  — min_predict=6000  [L6 step 2: _processInput turret rotation, _updateProjectiles physics; stub header requires "output complete file including DEFAULTS and mulberry32"]
  node_para_entities/     src/game.js (steps 1-2 ref + stubs), tests/game.test.js (29 tests)  — min_predict=10000  [L6 step 3: helicopters, paratroopers chute/freefall/landed, lose conditions]
  node_para_combat/       src/game.js (steps 1-3 ref + stubs), tests/game.test.js (40 tests)  — num_ctx=16384  min_predict=12000  [L6 step 4: jets, bombs, collision detection; prompt ≈9k tokens]
  node_paratrooper/       src/game.js (stub with firing formula hint), src/game.reference.js (406-line reference, human-only — not in context_files), tests/game.test.js (40 tests)  — num_ctx=32768  min_predict=24000  [L6-full: implement entire Game class; use --task-group l6_full]
  context_8k/             documents/incident_archive.txt (~5.5k tok, 100 records), answer.txt (baseline), tests/test_answer.py  — num_ctx=8192   [tok/s profiler]
  context_16k/            documents/incident_archive.txt (~11k tok, 200 records), answer.txt (baseline), tests/test_answer.py   — num_ctx=16384  [tok/s profiler]
  context_32k/            documents/incident_archive.txt (~22k tok, 400 records), answer.txt (baseline), tests/test_answer.py   — num_ctx=32768  [tok/s profiler]
  context_64k/            documents/incident_archive.txt (~44k tok, 800 records), answer.txt (baseline), tests/test_answer.py   — num_ctx=65536  [tok/s profiler]
  multihop_forward/       documents/incident_archive.txt (~30k tok, 400 records), answer.txt (baseline), tests/test_answer.py   — num_ctx=32768  [multi-hop: anchor @20%, answer @75%]
  multihop_reverse/       documents/incident_archive.txt (~30k tok, 400 records), answer.txt (baseline), tests/test_answer.py   — num_ctx=32768  [multi-hop: answer @20%, anchor @75%]
  distractor_notes/       documents/incident_archive.txt (~30k tok, 400 records), answer.txt (baseline), tests/test_answer.py   — num_ctx=32768  [distractor: 3 note-body cross-refs near true INCIDENT-5000 header @50%]
  context_128k/           documents/code_archive.py (~440 KB, ~110k tok Python stdlib), answer.txt (baseline), tests/test_answer.py  — num_ctx=131072  model_timeout=3600s
  context_256k/           documents/code_archive.py (~880 KB, ~220k tok Python stdlib), answer.txt (baseline), tests/test_answer.py  — num_ctx=262144  model_timeout=7200s  min_vram_gb=48 (disabled: MoE CPU offload times out at 220k pp)
  _shared/UnityShim/      UnityEngine.cs + UnityShim.csproj: canonical minimal UnityEngine API (Vector3, Quaternion, Mathf, Debug), copied into every C# gamedev task's shim/
  cs_coord_convert/ cs_coord_bam/ cs_main_thread_dispatch/ cs_protocol_codec/ cs_snapshot_interp/ cs_predict_reconcile/ crossplay_statehash_parity/
                          GameClient.sln; src/GameClient (netstandard2.1, LangVersion 9.0, the editable file + read-only types, *.reference.cs excluded from compile); tests/GameClientTests (net9.0 xunit); crossplay_* also has js/ (the JS spec + make-fixtures.js)  [gamedev, opt-in]
  node_room_authority/ node_seat_reconnect/   src/<module>.js stub + .reference.js, tests/*.test.js (node:test, no npm deps)  [gamedev, opt-in]
  _shared/RaylibApi/      raylib-cs-8.1.0-api.txt (copied into each fe_gl_* task as docs/raylib-cs-api.txt) + ApiDump/ (reflection generator)
  fe_gl_*/                fastengine_gl tasks: src/Fastengine (Raylib-cs), tools/SceneRunner (renders under xvfb-run + llvmpipe), tests/test_*.py, docs/raylib-cs-api.txt  [fastengine_gl, opt-in]
  cs_test_movement/       editable test file; test_cmd runs grade.reference.d/ (pytest grader + 12 mutants of Movement.cs; hidden, not exported): the model's tests must pass on the real code, each mutant they fail on scores  [gamedev, opt-in]
  bash_accept_matrix/ bash_timeout_kill/ bash_kill_by_port/   scripts/<job>.sh stub + .reference.sh, tests/test_*.py (pytest drives the script)  [gamedev, opt-in]
  gamedev_diag/ fastengine_diag/   questions/<id>.md, answers/<id>.txt ("?"), tests/answer_key.json (salted sha256), make_diag.reference.py (the key's source)  [opt-in]
  rs_*/                   rust tasks: Cargo.toml (no dependencies, except rs_wgsl_lambert's pinned wgpu 30.0.1 with its Cargo.lock),
                          src/<file>.rs editable + <file>.reference.rs (not a module, never compiled or exported), tests/*.rs, fixtures/,
                          tools/make_fixtures.reference.* where fixtures are generated; test_cmd cargo test --offline (rs_wgsl_lambert builds
                          wgpu in the work dir each run)  [rust, opt-in]
  fe_*/                   Fastengine.sln; src/Fastengine (net10.0, latest C#, the editable file, *.reference.cs excluded); tests/FastengineTests (xunit, fixtures.json);
                          js/ or tools/ hold the real code the fixtures come from (three r162 as js/three.reference.mjs, not exported; the game's i18n.js) and
                          the generator; fe_bash_* are bash tasks laid out like the gamedev ones  [fastengine, opt-in]

# ── Reasoning benchmark (v2 — planned) ──────────────────────────────────────
compare-reasoning.sh      (planned) Reasoning equivalent of compare.sh
bench-reasoning-models.sh (planned) Model list for reasoning runs
compare-reasoning-history.json  (planned, git-ignored)
task_data_reasoning/
  <task_id>/
    documents/            Source documents (article.txt, data.csv, report.txt, article.pdf)
    answer.txt            Editable baseline (empty — model fills this)
    expected.json         Ground truth: [{id, question, expected, match}]
    tests/
      test_answers.py     Reads answer.txt, scores against expected.json

# ── Agent benchmark (v3 — early design) ─────────────────────────────────────
bench_agent.py            (planned) Multi-turn tool-calling harness
compare-agent.sh          (planned) Agent equivalent of compare.sh
task_data_agent/
  <task_id>/
    goal.txt              Natural language task description
    tools.json            Available tools for this task
    setup/                Seed files placed in workdir before agent runs
    expected/             Expected output files / state for verification
    tests/
      verify.py           Checks workdir state after agent run completes
```

### Goals

- Run locally, offline except for initial package restores (npm, pip, nuget).
- Reproducible runs: deterministic settings (`seed=1`, `temperature=0`), pinned task fixtures.
- Model-agnostic via Ollama `/api/chat`.
- Easy to extend: adding a task means adding a `Task(…)` definition and a `task_data/` subfolder.
- Produce artifacts suitable for CI and dashboards: JSON output + console table.

### Non-goals

- Not a comprehensive "human eval" system.
- Not intended to benchmark multimodal features.
- Not a general agent; it is a benchmark harness with strict IO protocols.

### High-level Flow

For each `(model, task)` pair:

1. **Copy** `task_data/<task.subdir>/` into a fresh `tempfile.mkdtemp()` workdir.
2. **Setup** — run `task.setup_cmd` if present (e.g. `npm install`, `dotnet restore`).
3. **Baseline verification** — run `task.test_cmd`; assert it exits non-zero. If it passes, record `BASELINE_PASSED_INVALID_TASK` and skip.
4. **Prompt** — read editable + context files from workdir; build a structured prompt with the `BEGIN_FILE/END_FILE` format rules (see `tasks.build_prompt`).
5. **Model call** — POST `/api/chat` via `ollama_client.chat()` with `stream=false` and deterministic options.
6. **Parse** — extract `BEGIN_FILE … END_FILE` blocks from raw response text (`parsing.parse_file_blocks`).
7. **Validate** — check all edited paths are in `task.editable_files` (`parsing.validate_edits`).
8. **Apply** — overwrite files in the workdir.
8b. **Crash report** — after a TOOL_ERROR on the llama-server backend, `crash_report()` attaches the exit code and stderr tail of a server that died on its own (`server_crash`).
9. **Test** — re-run `task.test_cmd`; record `tests_pass`, plus `test_score` (partial credit) and `build_errors` (C# compile errors) parsed from the full runner output before it is truncated for `error_detail` (`run_tests_scored`, `lib/test_results.py`).
10. **Cleanup** — delete workdir (unless `--keep-workdirs`).

### System Components

#### `bench.py` — CLI Runner

- Parses CLI args; builds the `(model, task)` matrix.
- **`--list-tasks`** and **`--export-task`** are early-exit modes, checked before the `--models` requirement:
  `--list-tasks` prints every `BUILTIN_TASKS` entry sorted by `(difficulty, id)` with its primary
  `TASK_GROUPS` membership (`para` and `spot` skipped as duplicates/cross-cutting subsets) and returns;
  `--export-task` calls `export_task()` (see `tasks.py` below) and returns — neither runs any backend/model.
- At startup: captures `system_baseline_vram_mb` from `get_gpu_snapshot()` (before any model loads) for use as the VRAM drain reference between models.
- On model switch: calls `unload_model(previous_model)` to explicitly evict weights from VRAM, then calls `wait_for_gpu_idle(baseline_vram_mb=…)` which polls until `gpu_util < 5%` AND `vram_used_mb < baseline + 200 MB` AND VRAM stable between polls (10s timeout; marks snapshot `dirty: true` on timeout and prints a warning).
- If `--warmup`: sends a tiny prompt to each model just before its first task (JIT, not bulk upfront) using `keep_alive=-1` to keep it resident through all its tasks. Captures `gpu_after` snapshot post-warmup.
- Per task in `run_one()`: takes `vram_pre` snapshot before `chat()`, starts `launch_peak_poller()` thread, calls `chat()`, takes `vram_post` immediately after, stops the poller, stores `peak_during_gen`.
- Computes `total_vram_gb` from the hardware snapshot (`sum(gpu.vram_total_mb) / 1024`) once at startup; used for `SKIPPED_VRAM` pre-flight checks.
- Before each `run_one()` call, pre-flight skip checks run: (0) **`SKIPPED_ENV`** — if a program in `task.requires` is not on PATH (`missing_requirements`, e.g. `xvfb-run` for the `fastengine_gl` tasks), a stub result is recorded without calling the model (2026-10-17); (1) **`SKIPPED_VRAM`** — if `task.min_vram_gb > 0` and `total_vram_gb < task.min_vram_gb`, a stub result is recorded and the task is skipped without calling the model; (2) **`SKIPPED_CTX`** (llama-server only) — if `cfg.max_ctx` is set and `effective_ctx > cfg.max_ctx`, a stub result is recorded and the task is skipped without restarting the server.
- Calls `run_one()` per pair; collects result records.
- On completion: writes results to `--out` path (default `output/results.json`) with hardware metadata included, prints the (paginated) comparison table, prints failure detail.
- Hardware snapshot (`hw_snapshot.get_hw_snapshot()`) is taken once at startup and attached to the results JSON and passed to `print_comparison_table` for display.

#### `tasks.py` — Task Library + Prompt Builder

Two responsibilities kept in one module to avoid a thin `prompting.py` abstraction:

- **`Task` dataclass**: `id`, `description`, `subdir`, `editable_files`, `context_files`, `test_cmd`, `test_timeout`, `setup_cmd`, `setup_timeout`, `difficulty` (1=L1/2=L2/3=L3/4=L4/5=L5, used for the Skill column), `num_ctx` (optional per-task context window override — runner uses `max(global, task.num_ctx)`), `min_predict` (optional per-task floor on `--num-predict`; useful when thinking models need extended token budget for reasoning before output), `model_timeout` (optional per-task raise of the model request timeout — the effective value is `max(--model-timeout, task.model_timeout)` since 2026-10-09, it never lowers an explicit global; context_128k and context_256k set 3600s/7200s respectively because prompt-eval alone at those sizes can exceed the default 300s), `min_vram_gb` (optional; if `total_vram_gb < min_vram_gb` the task is skipped before the model call with `SKIPPED_VRAM` — avoids multi-hour timeouts for tasks whose KV cache cannot fit on the hardware, e.g. `context_256k` sets `min_vram_gb=48` to effectively disable it until a fully GPU-resident 256k model is available — MoE models with CPU expert offload timed out at >2h prompt eval for 220k tokens), `test_weights` (optional dict of test-name substring → weight for partial credit; first match wins, default 1), `wall_time_budget_s` (optional; if `tests_pass` and `wall_s > wall_time_budget_s`, the record gets `slow=True` and the cell shows `SLOW` in the comparison table — still counts as a pass for skill/pass rate; `context_128k` sets 300s to flag KV-spill runs where qwen3-coder:30b takes ~1860s). `requires` (tuple of programs that must be on PATH, e.g. `("xvfb-run", "dotnet")`; else `SKIPPED_ENV`, added 2026-10-17).
- **`build_prompt(task, workdir)`**: reads file contents and assembles the user message with `BEGIN_FILE/END_FILE` blocks for editable files and `--- path ---` fenced sections for context files.
- **`prepare_workdir`**, **`run_setup`**, **`run_tests`**: thin subprocess wrappers using `subprocess.run(..., timeout=...)`.
- **`export_task(task, dest_dir)`**: writes a shareable, self-contained copy of one task to `dest_dir` for a human or another coding agent to attempt directly (`bench.py --export-task TASK_ID`). Copies the full `task_data/<subdir>` tree — same source `prepare_workdir` uses, so `setup_cmd`/`test_cmd` work unmodified — filtered through `_EXPORT_EXCLUDE_GLOBS` (`*.reference.*`, `.pytest_cache`, `__pycache__`, `.git`, `node_modules`, and since 2026-10-21 dotnet's `bin` and `obj`, which `prepare_workdir` also skips) to strip human-only reference solutions (e.g. `node_paratrooper`'s `src/game.reference.js`, which is deliberately excluded from `context_files` for the same reason). Also writes `TASK.md` (goal, editable/context files, test command) and `PROMPT.txt` (`build_prompt(task, dest_dir)` — byte-identical to what the harness sends a model, for chat-only agents). Raises `FileExistsError` if `dest_dir` exists and is non-empty, rather than silently overwriting.
- **`BUILTIN_TASKS` / `TASK_MAP`**: the built-in task list (136 tasks total, 39 of them in the default run) and a lookup dict by task id.
- **`TASK_GROUPS`**: predefined group shorthands for `--task-group`: `coding` (19 tasks: L1–L5 coding + data), `l6` (4 stepped Paratrooper tasks: node_para_core / turret / entities / combat), `l6_full` (1 task: node_paratrooper, full implementation from scratch), `context` (6 tasks: context_8k … context_256k), `multihop` (5 tasks: multihop_forward, multihop_reverse, distractor_notes, multihop_chain_5, multihop_cross_5), `web` (4 tasks: python_config_loader, bash_preflight, node_express_validation, python_fastapi_endpoint — slower than coding tasks due to `npm install` / `pip install` setup), `gamedev` (32 Unity-client C#, Node-authority and build-script bash tasks) and `gamedev_diag` (21 multiple-choice `diag_*` tasks built from `_GAMEDEV_DIAG` by `_diag_task`), `fastengine` (17 tasks for the second build engine: 14 net10.0 C#, 3 bash) and `fastengine_diag` (18 `fdiag_*` questions from `_FASTENGINE_DIAG`) and `fastengine_gl` (9 tasks that need an OpenGL context, run under xvfb-run + llvmpipe), see CLAUDE.md. `bench.py` resolves groups by filtering `BUILTIN_TASKS` in order, so combining groups preserves the canonical task sequence. **`OPT_IN_GROUPS` / `DEFAULT_TASKS`**: a run with neither `--tasks` nor `--task-group` uses `DEFAULT_TASKS` (39), which leaves out opt-in groups (currently `gamedev`, `gamedev_diag`, `fastengine`, `fastengine_diag`, `fastengine_gl`) so new, unvalidated tasks can't change canonical totals or Skill levels; `compare.sh`'s task count uses the same list. `ctxcode` / `ctxcode_hard` (24 each, opt-in): base tasks unchanged inside 64k/128k/200k tokens of CarrierDominion source (`task_data/_shared/ctxpad`, generated by `make_pad.reference.py`); the padding reaches the workdir through `Task.shared_files` (copied by `prepare_workdir` and `export_task`), and `Task.private` makes `--backend openrouter` record SKIPPED_ENV instead of sending them.

#### `ollama_client.py` — Ollama Model Adapter

- `chat(...)` — main inference call. Uses `urllib.request` (stdlib); no third-party HTTP library. Accepts `think: bool` (reasoning tokens), `num_thread: int | None` (CPU cap), `keep_alive: str | int | None` (warmup calls use `-1` to keep model resident). Returns `OllamaResponse(content, thinking, metrics, finish_reason)`; `finish_reason` is populated from the `done_reason` field in the Ollama response (`"stop"`, `"length"`, etc.).
- `unload_model(base_url, model, timeout)` — POSTs to `/api/generate` with `keep_alive=0` to immediately evict model weights from VRAM. Fire-and-forget; exceptions swallowed. Called by `bench.py` before each model switch so the VRAM drain wait has something to wait for.
- Also exports `OllamaMetrics`, `OllamaResponse`, `OllamaError` — shared types re-used by `llama_server_client.py`. **`OllamaResponse`** fields: `content` (str), `thinking` (str), `metrics` (OllamaMetrics), `finish_reason` (str, default `""`). The `finish_reason` field allows the harness to distinguish clean EOS stops (`"stop"`) from max-token truncations (`"length"`) — key for diagnosing NO_BLOCKS failures on thinking models.

#### `llama_server_client.py` — llama-server Backend Adapter

Provides the same `chat()` / `unload_model()` signatures as `ollama_client.py` so `bench.py` can select either backend at startup.

- **`param_args(params, bin_path, single_gpu)`** — model-file params → llama-server flags (`_`→`-`, `|`→`,`, booleans via `_bool_flag`, `tensor_split` dropped on one GPU); each value is one argument, so JSON values (`chat_template_kwargs={...}`) arrive intact.
- **`LlamaServerManager`** — manages a single `llama-server` subprocess. Constructor accepts `single_gpu_index: int = -1`; when ≥ 0, strips `tensor_split` from model params and sets `CUDA_VISIBLE_DEVICES=<index>` in the subprocess environment so llama-server sees only that device. Typically set via `bench.py --single-gpu` which is injected by `run.sh` from `.gpu-mode`.
  - `ensure(cfg, ctx_size, num_threads, startup_timeout=600)` — starts or restarts the server if the model changed or `ctx_size` grew beyond the running instance. Blocks until `/health` returns `{"status":"ok"}` (up to `startup_timeout` seconds, default 600; large RAM-bound models with `mlock` may take 300–600s). If the server exits before becoming ready, its full stderr output is captured and included in the raised `RuntimeError` for diagnosis.
  - `stop()` — terminates the process; SIGTERM then SIGKILL on timeout; closes the stderr pipe.
  - Tracks `_current_model` and `_current_ctx` to minimise unnecessary restarts (never downsizes ctx — a server running at 131072 tokens is fine for an 8192-token task).
- **CTX_TRUNCATED recovery:** After any `CTX_TRUNCATED` result, `bench.py` calls `llama_manager.stop()` before the next task. This forces a clean server restart rather than leaving subsequent tasks to hang against an undersized context window.
- `chat(base_url, model, messages, ...)` — POST `/v1/chat/completions` (OpenAI-compatible). `model`, `num_ctx`, `num_thread`, `keep_alive`, `think` are ignored (llama-server is single-model per process; these are configured at startup). Request payload includes explicit deterministic sampling params (`top_p=1.0`, `top_k=1`, `repeat_penalty=1.0`) alongside `temperature` and `seed` — llama-server defaults differ from Ollama's, so these are set explicitly to guarantee equivalent decoding. Response body is parsed by `_parse_body(body, elapsed_ns)`. `tok_per_s` uses `timings.predicted_ms` from the llama.cpp response extension (generation phase only); falls back to `completion_tokens / wall_time` on older builds.
- **`_parse_body(body, elapsed_ns)`** — standalone helper that extracts `content`, `thinking`, `finish_reason`, and metrics from a `/v1/chat/completions` response dict. Reads `message.content` for the answer, `message.reasoning_content` for thinking (the field llama.cpp uses for reasoning models), and `choices[0].finish_reason` for the stop reason (`"stop"` / `"length"`). **Fallback:** when `content` is empty but `reasoning_content` is non-empty, `reasoning_content` is promoted to `content` — this recovers cases where thinking models (gpt-oss:120b, qwen3.5:35b) exhaust their token budget inside the `<think>` phase and produce nothing in the non-reasoning section. Separated from `chat()` so it can be unit-tested without HTTP mocking.
- `unload_model(...)` — no-op; lifecycle is managed by `LlamaServerManager.stop()`.

#### `mlx_client.py` — MLX Backend Adapter (external server)

Same `chat()` signature, but no manager: `bench.py --backend mlx` leaves `llama_manager` at `None` and points
`client_url` at `--mlx-url`, so nothing in the loop starts, stops, restarts or unloads a server. Requests use mlx-lm
0.32's fields (`max_tokens`, `seed`, `top_p`, `chat_template_kwargs.enable_thinking`) and always `model:
"default_model"`, because a request naming another model makes mlx-lm load it. A seed also keeps mlx-lm off its
batched path. Responses: `message.content`/`message.reasoning`, `usage` incl. `prompt_tokens_details.cached_tokens`.
Malformed bodies, HTTP errors, refused connections and timeouts raise `OllamaError` (→ TOOL_ERROR). Metrics: token
counts and the end-to-end time only; durations stay 0/null and `tok_per_s` 0. `OllamaResponse.backend_notes` carries
the effective/unsupported controls and cache/reasoning flags into the record. `run_one` skips local GPU snapshots and
the peak poller for `backend == "mlx"`, and treats `prompt_eval_count == 0` as unknown rather than a truncated prompt.
Startup checks `/health` and `/v1/models` against the declared model; `hw_summary()` then names the inference host
(`hardware.inference_host`) instead of the local GPUs, and never calls unified memory VRAM.

#### `vllm_client.py` — vLLM Backend Adapter

Provides the same `chat()` / `unload_model()` signatures as `ollama_client.py` and `llama_server_client.py`. `bench.py` assigns either a `LlamaServerManager` or a `VLLMManager` to the same `llama_manager` variable — the rest of the model loop is unchanged.

- **`VLLMManager`** — manages a single `vllm serve` subprocess:
  - `ensure(cfg, ctx_size, num_threads, startup_timeout=600)` — starts or restarts the server when the model changes or `ctx_size` grew. Startup uses log-based readiness detection (scans for uvicorn's "Application startup complete." banner in the temp log file) as the primary signal; HTTP `/health` is a secondary fast-path for non-WSL2 environments. Minimum 1200s forced (`_MIN_STARTUP_TIMEOUT`). If the server exits early, its last 8000 chars of stdout/stderr are included in the raised `RuntimeError`.
  - `stop()` — terminates the process; SIGTERM then SIGKILL on timeout; deletes temp log file.
  - Tracks `_current_model` and `_current_ctx`; never downsizes context between tasks.
- **Two loading modes in `_start()`:**
  - **GGUF mode** — `gguf_file` is set and not `"-"`: serves a local file, requires `hf:` field as `--tokenizer` (so `hf:` must be the original model repo, not a GGUF-only repo; the GGUF is downloaded separately via a `models/*.txt` entry):
    ```
    vllm serve <gguf_path>
      --tokenizer <hf_repo>   (tokenizer not embedded in .gguf)
      --quantization gguf     (or --load-format gguf when params set gguf_load_format=legacy;
                               since June 2026 both names are provided by vllm-gguf-plugin)
      --max-model-len <ctx_size>
      --served-model-name <ollama_name>
      --port 8090  --host 0.0.0.0
      [other params from model file]
    ```
  - **HF-format mode** — `gguf_file` absent or `"-"`: serves the HuggingFace repo directly (GPTQ/AWQ/safetensors). vLLM downloads on first run and auto-detects quantization from `config.json`. No `--load-format` or `--tokenizer` flags:
    ```
    vllm serve <hf_repo>
      --max-model-len <ctx_size>
      --served-model-name <ollama_name>
      --port 8090  --host 0.0.0.0
      [other params from model file]
    ```
  `max_model_len`, `max_ctx`, `thinking` are consumed by the harness and never forwarded. Inference calls use `_detect_connect_url()` which tries 127.0.0.1 first, then falls back to the machine's LAN IP (WSL2 mirrored-mode workaround — loopback may be firewalled).
- **HF token:** if `HF_TOKEN` (or `HUGGING_FACE_HUB_TOKEN`) isn't already set, reads `HF_TOKEN.txt` from the repo root, falling back to the legacy `hf-token.txt`, and sets `HF_TOKEN` in the subprocess environment — required for gated models (Llama 3.3). Both file names are gitignored.
- **Xet disabled by default:** sets `HF_HUB_DISABLE_XET=1` in the subprocess environment (`setdefault`, so an explicit value wins), same as `fetch_hf.py`. vLLM downloads HF-format weights on the first `vllm serve`, and the Xet backend silently stalled such a download on 2026-09-15 (weights frozen at 1.0 GB, no error).
- `chat(base_url, model, messages, ...)` — POST `/v1/chat/completions`. `model` is the short `ollama_name` (matches `--served-model-name`). Reads `reasoning_content` for thinking models; promotes it to `content` when `content` is empty (same fallback as llama-server).
- **`_parse_body(body, elapsed_ns)`** — vLLM does not expose llama.cpp `timings` fields, so `eval_duration` is set to wall time and `prompt_eval_duration` to 0. `tok_per_s` in results is therefore `completion_tokens / wall_time`.
- `unload_model(...)` — no-op; lifecycle managed by `VLLMManager.stop()`.

**Port allocation:** vLLM uses port 8090; llama-server uses **8099** by default (8080 until
2026-10-08), overridable via the `LLAMA_SERVER_PORT` env var. Both can coexist on the same machine,
though `bench.py` runs only one backend at a time. The default moved off 8080 because
`~/GIT/llm-service-provider`'s `llm-gateway` binds it (collision confirmed 2026-09-24). Independently,
`LlamaServerManager._start()` refuses to start if ANY HTTP server already answers `/health` on the
chosen port (a 503 included — the gateway answers 503 while its backend is down, which slipped
through until 2026-10-08), instead of silently talking to the wrong server.

#### `model_config.py` — Model Config Parser

Parses the 3-field space-separated format used in `models/*.txt` files.

- **`ModelConfig`** dataclass: `ollama_name`, `gguf_file` (optional), `params` (dict: `str → str | bool`), `hf_repo` (optional), `max_ctx` (optional int — harness-only architecture limit, not forwarded to llama-server), `is_thinking` (bool, default False — harness-only flag controlling the system prompt prefix).
- `parse_model_line(line)` — parses one non-comment line; returns `None` for blank/comment lines.
- `load_model_file(path)` — returns a list of `ModelConfig` objects from a `models/*.txt` file.

Line format:
```
<ollama-name> [<gguf-file> [<key=val,flag,...>]]
```
Boolean params (e.g. `no_mmap`, `mlock`) become `True` in the dict. Key-value params (e.g. `n_cpu_moe=35`) store the string value. During server startup in `llama_server_client.py`, param names are mapped to CLI flags via `_PARAM_NAME_MAP` (e.g. `ngl` → `--n-gpu-layers`) before applying the generic underscore→hyphen rule; `|` in values is replaced with `,` (used by `tensor_split=1|1` to survive the comma-delimited params field: stored as `"1|1"`, emitted as `--tensor-split 1,1`). Boolean params listed in `_BOOL_EMIT_VALUE` emit `--flag value` instead of bare `--flag` — currently `flash_attn` → `--flash-attn on` (newer llama-server builds changed `--flash-attn` from a bare flag to an `on|off|auto` optional-value flag; bare `--flash-attn` would consume the next argument as its value and crash). `ngl` in model params controls GPU layer offload; the harness no longer injects a hardcoded `--n-gpu-layers` — models without `ngl` get llama-server's own default (full offload). `max_ctx=N` is parsed out and stored in `ModelConfig.max_ctx`; it is **not** added to `params` and is never forwarded to llama-server. It is used by `bench.py` to skip tasks whose `effective_ctx` exceeds the model's architecture limit, recording `SKIPPED_CTX`. `thinking` (bare keyword) is parsed out and sets `ModelConfig.is_thinking = True`; also not forwarded to llama-server. It causes the harness to use the `"After your reasoning,"` system prompt prefix for that model.

#### `gpu_monitor.py` — GPU Telemetry

Optional module; requires `nvidia-ml-py` (`pip install nvidia-ml-py`). Fails gracefully with a `RuntimeWarning` if pynvml is unavailable — all functions return `None` and the benchmark continues normally.

- `get_gpu_snapshot() -> dict | None` — single point-in-time sample: `vram_used_mb` (summed across all GPUs), `gpu_util` (max across all GPUs), `mem_bandwidth_util` (max across all GPUs). Multi-GPU aware — initialises handles for all devices returned by `nvmlDeviceGetCount()` at import time.
- `wait_for_gpu_idle(timeout, baseline_vram_mb, …) -> dict | None` — polls every 500ms until all three conditions hold simultaneously: `gpu_util < 5%`, `vram_used_mb < baseline_vram_mb + 200`, and VRAM delta < 50 MB between consecutive polls. Hard timeout: 10s. On timeout: returns last snapshot with `"dirty": True`; clean exit returns snapshot with `"dirty": False`. Used between model loads to ensure `before_load` captures true idle baseline.
- `launch_peak_poller(stop_event, poll_interval) -> (Thread, list)` — background thread that polls every 500ms until `stop_event` is set, then does one final poll. Records the sample with the highest `gpu_util` seen across all polls. Captures genuine peak GPU activity regardless of task duration (replaces the old fixed 5-second delayed snapshot which missed short tasks).

#### `hwmonitor/hwmonitor.py` — Hardware Watchdog

Standalone script launched automatically by `run.sh` in `--quiet` mode alongside every benchmark run. Stdlib-only; no additional dependencies beyond `nvidia-smi`.

- `probe_hotspot() -> bool` — probes `nvidia-smi --query-gpu=temperature.gpu.hotspot` at startup; returns `False` if driver too old (falls back to core temp with a startup notice). Called once, result stored as `hotspot: bool` for the lifetime of the process.
- `collect_gpu(hotspot) -> list[GpuSample]` — single `nvidia-smi` call per interval; queries 8 or 9 fields depending on hotspot support; returns `list[GpuSample]` (one per device). Returns `[]` on any error.
- `collect_cpu_temp() -> float | None` — reads highest value from `/sys/class/thermal/thermal_zone*/temp`; returns `None` on WSL2 (directory absent) or any error.
- `collect_ram() -> tuple[float, float]` — reads `MemTotal` / `MemAvailable` from `/proc/meminfo`; returns `(used_gb, total_gb)`.
- `_eval(key, value, warn, crit, label, prev, out) -> str` — threshold state machine for one metric. Appends `(level, msg)` to `out` only on state transition (OK→WARN, WARN→CRIT, etc.). Returns the new level string. `crit=None` disables CRIT for that metric (power, RAM).
- `check_thresholds(s, t, prev) -> (alerts, new_state)` — applies `_eval` across all GPU/CPU/RAM metrics in a `Sample`; returns transition alerts and the full updated state dict (including carried-forward unchanged keys).
- `abort_bench(pid, abort_timeout, emit) -> None` — sends `SIGINT`; waits `abort_timeout` seconds polling `os.kill(pid, 0)`; sends `SIGTERM` if still alive. Handles `ProcessLookupError` and `PermissionError` gracefully.
- `emit(msg, data=False)` (closure in `main()`) — writes plain text to log; in `--quiet` mode: data lines (`data=True`) go to log only, alert lines go to stderr.

**Integration with `run.sh`:** `run.sh` backgrounds `bench.py`, captures its PID, starts `hwmonitor.py --pid <PID> --quiet --log output/hwmonitor-<ts>.log` in a second background process, waits for bench.py (preserving exit code), then kills/waits hwmonitor. Pass `--no-hwmonitor` to `run.sh` to skip.

#### `parsing.py` — Edit Protocol Parser

- `parse_file_blocks(text)` — regex over `BEGIN_FILE <path>\n…\nEND_FILE`; returns `list[FileEdit]`.
- `validate_edits(edits, allow_list)` — returns violation strings for any path outside the allow-list.

#### `reporting.py` — Output

- `print_comparison_table(results, task_difficulties, model_timeout, hardware)` — paginated ASCII table: rows = models, columns = `Spd` + `Skill` + `Peak` + tasks + summary. When the full table would exceed the terminal width (detected via `shutil.get_terminal_size()`), tasks are split into pages printed as `[1/N]`, `[2/N]`, … with the full summary column repeated on each page. `Skill` = highest consecutive tier (model passes all tasks L1..N); `Peak` = highest level L where the model passes ALL tasks AT level L (not necessarily lower levels — surfaces true ceiling even when one lower-level task fails); both exclude `CTX_TRUNCATED`, `TOOL_ERROR`, `SKIPPED_CTX`, and `SKIPPED_VRAM` (infrastructure limits, not capability gaps). `hardware` (optional dict from `hw_snapshot.get_hw_snapshot()`) is printed as a one-line summary under the table title.
- `print_summary(results)` — three sections: (1) **TOKEN EFFICIENCY** — per-model table of tok/s (pass) | tok/s (fail) | total generated tokens (k) | efficiency = passes / total_k; SLOW passes listed separately; (2) **FAILURE DETAIL** — error kind counts + one-line sample per category; for truncated failures (`response_truncated=True`) the last 200 chars of `response_tail` are shown so the cut-off point is visible.
- `write_results(results, path, hardware)` — JSON dump; wraps results as `{"hardware": {...}, "results": [...]}` when hardware is provided.
- `load_results(path)` — reads both the old flat-list format and the new wrapped format; returns `(results, hardware)`.

#### `lib/hw_snapshot.py` — Hardware Snapshot

Captures a point-in-time hardware description at benchmark start:
- `get_hw_snapshot(llama_server_bin=None, models_dir=None) -> dict` — returns a dict with:
  - `gpu` — list of GPU dicts queried via `nvidia-smi` (two-pass: tries with `compute_cap` first, falls back without for older drivers): `name`, `vram_total_mb`, `vram_free_mb`, `driver`, `temp_c`, `power_draw_w`, `power_limit_w`, `clock_mhz`, `clock_max_mhz`, `compute_cap` (float, e.g. `12.0`; absent on older drivers)
  - `cpu` — model string + logical core count from `/proc/cpuinfo` (Linux) or `sysctl` (macOS)
  - `ram_total_gb` — total system RAM in GB
  - `platform` — `"Linux 6.6.87…"` etc.
  - `cuda_toolkit` — CUDA toolkit version from `nvcc --version` or version files; `""` if not found
  - `ollama_version` — from `ollama --version`; `""` if Ollama not installed
  - `llama_server_version` — from `<bin> --version`; only present when `llama_server_bin` is passed
    (bench.py passes the vllm binary on vllm runs, so this can hold a vLLM version)
  - `server_name` — `llama-server` or `vllm`: which engine `llama_server_version` belongs to (since
    2026-09-16; `lib/statistics.py` infers it from the backend for older files and exports it as `server_name`)
  - `models_storage` — `{"device": str, "transport": str}` for the GGUF/Ollama model directory; transport is one of `nvme`, `ssd`, `hdd`, `windows-drive`, `network-or-virtual`, or a raw fs type
- `hw_summary(hw) -> str` — one-line string suitable for display, e.g. `RTX 5060 Ti 16GB  |  AMD Ryzen 7 5800X3D (16 logical cores)  |  64.0 GB RAM`.

The snapshot is saved in `results.json` as a top-level `"hardware"` field and in `compare-history.json` per run entry, allowing results from different machines or GPUs to be compared. For Ollama runs, `models_storage` auto-detects via `$OLLAMA_MODELS` or `~/.ollama/models`.

#### `lib/optimize_models.py` — Hardware-aware Model Optimizer

Called by `configure.sh` Step 7. Interactive CLI that reads current GPU/RAM state and suggests optimised llama-server startup params for each model in a `models/*.txt` file, then offers to write them back.

- Detects hardware via `nvidia-smi`: GPU count, per-GPU total and free VRAM, compute capability (Ampere/Ada/Blackwell). Falls back to name-based compute inference if `compute_cap` field is unsupported by the driver.
- Detects RAM via `/proc/meminfo`.
- For each model with a GGUF file: measures on-disk size (summing multi-part shards).
- Supports `--suggest-ctx` flag: prints the VRAM-tier recommended `DEFAULT_CTX` integer and exits (used by `configure.sh` to populate the export block without running the interactive optimizer).
- Key decision: **`full_gpu_fit`** = `gguf_gb ≤ total_vram × 0.85` (85% safety margin leaves headroom for KV cache, compute buffers, and display use). This flag drives most suggestions:

  | Condition | Action |
  |-----------|--------|
  | `full_gpu_fit` | `ngl=999`; remove `n_cpu_moe` (experts faster on GPU); remove `mlock`; `cache_type_k/v=f16` (max quality) |
  | `n_cpu_moe` set but not `full_gpu_fit` | `ngl=999` (dense layers to GPU, experts to CPU); `cache_type_k/v=q8_0` |
  | MoE model, no `n_cpu_moe`, not `full_gpu_fit` | add `n_cpu_moe=35` then `ngl=999`; `cache_type_k/v=q8_0` |
  | Large model not fitting any GPU | warn with estimated starting `ngl` value |
  | Model ≥ 8 GB and RAM ≥ 1.2× | `no_mmap` (benchmark timing: eager load, no page-fault variance; see SPEC) |
  | Model ≥ 16 GB, RAM-resident, RAM ≥ 1.5× | `mlock` (pin in RAM, prevent paging) |
  | GPU compute ≥ 8.0 (Ampere+) | `flash_attn` (emitted as `--flash-attn on`; faster attention, lower VRAM at long contexts) |
  | 2+ GPUs | `split_mode=row` (recommended default; `layer` may be faster for single-user PCIe token gen); `tensor_split=N|M` (weighted by free VRAM if GPUs differ by >1 GB, else `1|1`; `|` is sub-separator — CLI builder converts to `,`) |
  | All models | `batch_size` / `ubatch_size` tiered by total VRAM (16 GB: 512/128; 24 GB: 1024/256; 32 GB: 2048/512; 64 GB+: 4096/512) |
  | `turbo4`/`turbo3` cache type | replace with target KV type (`f16` or `q8_0`) |

- Prompts per model: apply / skip / apply-all / skip-all.
- Backs up the model file (`models/default.txt.bak`) before writing.
- Preserves `hf:` fields and inline comments when rewriting lines.

#### `lib/history.py` — Run History Manager

Called by `compare.sh` with two subcommands:
- `history.py show <stats_file> <model> ...` — prints the last-run summary and per-model history in the compare header.
- `history.py save <results_file> <stats_file>` — appends the current run to `output/compare-history.json`, keeping the last 10 runs.

#### `output/compare-history.json` — Run + Model Archive

Written by `compare.sh` (via `lib/history.py save`) after each run. Two top-level sections:

- **`runs`** — last 10 full run summaries (timestamp, models, tasks, overall pass/fail, per-model breakdown). Used by the `compare.sh` header to show estimated runtime for the next run.
- **`model_history`** — dict keyed by model name; each value is a list of that model's last 10 run entries (`timestamp`, `passes`, `total_tasks`, `avg_tok_per_s`, `total_wall_s`, `per_task`). Persists across model set changes — models swapped out of `bench-models.sh` retain their history and appear in the header as "Archived models".

### Data Model

Results are written as a JSON object `{"hardware": {...}, "results": [...]}`. The top-level `"hardware"` field contains the full snapshot from `hw_snapshot.get_hw_snapshot()` (gpu list with driver/thermal/power/compute_cap fields for each GPU, cpu string, ram_total_gb, platform, cuda_toolkit, ollama_version, llama_server_version, models_storage). Multiple GPUs are all recorded — `lib/statistics.py` aggregates them into `gpu_count`, `total_vram_gb`, and a human-readable `gpu` label (e.g. `2× RTX 3090 24GB (48GB total)`). The old flat-list format is still readable via `load_results()`.

#### Result Record

| Field | Type | Notes |
|---|---|---|
| `model` | string | |
| `backend` | string | `"ollama"`, `"llama-server"`, or `"vllm"` |
| `hf_repo` | string | HuggingFace repo (e.g. `bartowski/Qwen2.5-Coder-14B-Instruct-GGUF`); populated for llama-server runs when the model file includes an `hf:` field |
| `task` | string | |
| `baseline_failed` | bool | |
| `baseline_rc` | int | |
| `edit_parse_ok` | bool | |
| `edit_policy_ok` | bool | |
| `tests_pass` | bool | |
| `test_score` | object or null | partial credit from the post-edit test run: `{passed, total, score, weighted, failed}` (`failed` = failing test names, max 50, null when only summary counts were available); `score` is weighted by `Task.test_weights` (test-name substring → weight, default 1); `weighted: false` when only the runner's summary counts were available; null when no test reported (no code, compile error, timeout). `lib/test_results.record_score()` turns any record into 0..1 (1 for a pass), re-scoring older records from their stored output. Added 2026-10-08 |
| `build_errors` | object or null | C# compile errors when the post-edit test run failed to build: `{errors, codes, unity}` — distinct errors (dotnet prints each twice), code → distinct count, and up to 10 errors caused by Unity's rules (`CS8773` language newer than C# 9; `CS0518`, `CS0234` on `System.*` namespaces missing from .NET Standard 2.1) as `"CSxxxx: message"`. Null when the build succeeded or no C# errors were printed. `lib/test_results.record_build()` backfills older records from their stored output. Added 2026-10-09 |
| `edited_files` | list[string] | |
| `error_kind` | string\|null | `NO_BLOCKS`, `CTX_TRUNCATED`, `EDITED_NONEDITABLE_FILE`, `TESTS_STILL_FAIL`, `BASELINE_PASSED_INVALID_TASK`, `TOOL_ERROR`, `SKIPPED_VRAM`, `SKIPPED_CTX`, `SKIPPED_ENV` |
| `error_detail` | string\|null | truncated, max ~500 chars |
| `metrics` | object | `num_ctx`, `prompt_eval_count`, `eval_count`, `prompt_eval_duration_ms`, `eval_duration_ms`, `total_duration_ms` |
| `tok_per_s` | float | |
| `wall_s` | float | total including setup + model + tests |
| `response_truncated` | bool | true if `eval_count >= num_predict - 5` |
| `ctx_truncated` | bool | true if prompt was silently truncated (Ollama capped num_ctx below request); detected when `prompt_eval_count < len(prompt) // 5` |
| `response_snippet` | string\|null | first/last 150 chars of raw model output for debugging |
| `response_tail` | string\|null | last 500 chars of raw output; `null` when output ≤500 chars; shown in failure detail when `response_truncated` |
| `slow` | bool | true when `tests_pass` and `wall_s > task.wall_time_budget_s`; rendered as `SLOW` in comparison table; counts as pass |
| `gpu_snapshots` | object\|null | see below; null if pynvml unavailable |
| `kv_cache` | object\|null | see below; null if pynvml unavailable or inference failed |

**`gpu_snapshots` fields:**

| Field | Notes |
|---|---|
| `before_load` | Snapshot after previous model evicted + VRAM drained to idle. Includes `dirty: true` if the 10s wait timed out with VRAM still above baseline. |
| `after_load` | Snapshot after warmup completes (weights resident). `null` if `--warmup` not used. |
| `peak_during_gen` | Sample with highest `gpu_util` seen across 500ms polls during the `chat()` call. Captures peak GPU activity regardless of task duration. |

Each snapshot: `{vram_used_mb, gpu_util, mem_bandwidth_util}` plus `dirty` (bool) on `before_load`.

**`kv_cache` fields:**

| Field | Notes |
|---|---|
| `vram_before_mb` | VRAM immediately before `chat()` — weights loaded, no KV cache for this request |
| `vram_after_mb` | VRAM immediately after `chat()` returns — weights + full KV cache |
| `delta_mb` | `max(0, vram_after_mb - vram_before_mb)` — KV cache allocation (prompt + output tokens) |
| `prompt_tokens` | `prompt_eval_count` from Ollama metrics |
| `gen_tokens` | `eval_count` from Ollama metrics |
| `total_tokens` | `prompt_tokens + gen_tokens` |
| `kv_mb_per_1k_tokens` | `delta_mb / total_tokens * 1000`; null if delta is 0 |

### Edit Protocol (Whole-file)

Model output must consist solely of one or more blocks:

```
BEGIN_FILE <relative/path>
<full updated file content>
END_FILE
```

Strictness enforced:
- `CTX_TRUNCATED` if the prompt was silently truncated by Ollama (takes precedence over `NO_BLOCKS` when detected).
- `NO_BLOCKS` if `parse_file_blocks` returns empty.
- `EDITED_NONEDITABLE_FILE` if any path is outside the task's `editable_files`.

### Task Authoring Contract

A valid task must satisfy:
1. Baseline tests **fail** (`test_cmd` exits non-zero on unmodified `task_data/`).
2. After the correct minimal fix to `editable_files`, tests **pass**.
3. `editable_files` allow-list is as small as possible (one file for single-bug tasks; two files for cross-module refactoring tasks).
4. `context_files` provide everything the model needs to understand the fix (tests, config, related modules).

### Security / Safety Notes

- Tasks run arbitrary code (tests). Only run trusted task suites.
- Each run gets an isolated `tempfile.mkdtemp()` directory; the source `task_data/` is never modified.
- `subprocess.run` is used throughout; `shell=True` is never used.

### Extensibility

**Adding a task:**

Single-file task:
```python
MY_TASK = Task(
    id="my_task",
    description="Fix the bug in src/foo.py so tests pass.",
    subdir="my_task",           # → task_data/my_task/
    editable_files=["src/foo.py"],
    context_files=["tests/test_foo.py"],
    test_cmd=["python3", "-m", "pytest", "tests/"],
    test_timeout=30,
    difficulty=2,
)
```

Multi-file task with a larger context window:
```python
MY_MULTIFILE_TASK = Task(
    id="my_multifile_task",
    description="A rename propagated in module_a.py but not in module_b.py or module_c.py. Fix both.",
    subdir="my_multifile_task",
    editable_files=["module_b.py", "module_c.py"],   # model must output two BEGIN_FILE blocks
    context_files=["module_a.py", "tests/test_all.py"],
    test_cmd=["python3", "-m", "pytest", "tests/"],
    test_timeout=30,
    difficulty=2,
    num_ctx=16384,              # runner uses max(global --num-ctx, this value)
)
```

Then add `task_data/my_task/` with baseline source + tests, and register the task in `BUILTIN_TASKS`.

**Future: external repo mode** — define tasks in YAML pointing at local repo paths with a test command and editable allow-list.

### Known Constraints

- First run of `npm install` / `dotnet restore` fetches packages from the internet; subsequent runs use the local cache.
- Models that violate the output format produce `NO_BLOCKS`; the harness does not attempt a repair pass.
- Large context windows increase KV cache pressure; speed varies by model quantization and VRAM. Per-task `num_ctx` overrides let individual tasks request more headroom without raising the global default. Known: qwen3-coder:30b (30B MoE, Q4) at ctx=131072 on RTX 3090 24GB drops to ~3.8 tok/s (31 min total) — model weights (~15GB) plus 131k KV cache saturate 24GB VRAM and begin spilling; still within the context_128k 3600s timeout. Running `./configure.sh` to reduce or remove `n_cpu_moe` may recover speed by allowing more model layers to stay GPU-resident.
- **Thinking vs. non-thinking models (llama-server backend):** Only models with `thinking` in their model file (`ModelConfig.is_thinking = True`) receive the `"After your reasoning,"` system prompt prefix. Currently: qwen3.5:35b and gpt-oss:120b. Other models — including gpt-oss:20b and gemma4:26b — use the plain `"Output ONLY BEGIN_FILE/END_FILE blocks"` message. Applying the "After your reasoning" prefix to non-thinking models was observed to cause planning loops: the model fills its context with analysis prose and never transitions to code generation. Per-task `min_predict` overrides handle cases where reasoning alone can exceed the default budget for genuine thinking models — e.g. `python_dijkstra` (16000), `python_lfu_cache` (12000), `python_minheap` (12800), `python_expr_eval` (24000 — raised from 16000 after qwen3.5:35b exhausted 16k tokens; deepseek-r1:32b also fills ctx=16384 with thinking before emitting code — needs `max_ctx=32768`), `python_tokenizer` (12000), `python_hashmap` (16000), `csv_nordic_property` (12000), `multihop_*` (12000), `node_para_combat` (12000). `--num-predict 8000` (compare.sh default) is required for thinking models (qwen3.5:35b, gpt-oss:120b) and verbose non-thinking models; 4800 was insufficient — gpt-oss:120b ran out mid-reasoning on CSV tasks; gemma4:26b and gpt-oss:20b exhausted 4800 tokens on preamble/semi-reasoning before BEGIN_FILE. **gpt-oss:20b "semi-thinking":** despite not being a thinking model, gpt-oss:20b generates verbose reasoning in plain text output (not `reasoning_content`) on L2+ tasks; on python_expr_eval and python_tokenizer it can exhaust even the 8000-token budget. Adding `thinking=True` does not help — it produces planning loops instead. **gemma4:26b verbose preamble:** systematically generates a task-description summary + approach plan before BEGIN_FILE regardless of system prompt; on complex tasks (node_csv_parser, python_lru_cache, python_tokenizer, multihop_forward, csv_nordic_property) this can still exhaust the budget; 8000 tokens resolves most cases. **qwen3.5:35b over-reasoning:** python_hashmap at min_predict=16000 is exhausted entirely by reasoning — wall time (100s × 158 tok/s ≈ 15800 tokens) matches the token cap; consider 24000 for that task.
- Infrastructure failures are excluded from both the `Skill` and `Peak` ratings in the comparison table: `CTX_TRUNCATED`, `TOOL_ERROR`, `SKIPPED_CTX`, `SKIPPED_VRAM`, `SKIPPED_ENV`. Only genuine capability failures (`TESTS_STILL_FAIL`, `NO_BLOCKS`, `EDITED_NONEDITABLE_FILE`) count against the scores.
- `CTX_TRUNCATED` detection uses `prompt_eval_count < len(prompt) // 5` rather than `// 4`. The `// 4` threshold produced false positives on small code prompts (Python code tokenises at ~4.1 chars/token rather than 4.0, putting genuine full-context runs 24 tokens below the floor). The `// 5` floor still reliably catches real truncation events such as Ollama capping a 65k-token context request at 32768 tokens.
- Warmup is JIT per model: each model is warmed up immediately before its first task, not all at the start. Calls use `keep_alive=-1` so the model stays resident through all its tasks; memory-pressure eviction still applies.
- `--num-thread 10` caps CPU threads per inference request; negligible effect on GPU-bound models but reduces heat on the host CPU.
- GPU monitoring requires `nvidia-ml-py` and an NVIDIA GPU. Without it, `gpu_snapshots` and `kv_cache` fields are `null`; the benchmark otherwise runs identically.
- **llama-server backend**: requires `llama-server` binary on `PATH` and `LLAMA_MODELS_DIR` env var pointing to the directory containing GGUF files. `--model-file` (or `BENCH_MODEL_FILE` env var) is required; if omitted, bench.py prints an actionable error showing both the CLI flag and env var alternatives. Models without a GGUF filename in `models/*.txt` cannot be used and will error immediately. `--warmup` is a no-op; `--think` is not: it sets `chat_template_kwargs.enable_thinking` on every request (without it `false`, so Qwen3-family models do not reason; the model file's `thinking` keyword only picks the system prompt; corrected 2026-10-23). `tok_per_s` is wall-time derived (less accurate than Ollama's internal `eval_duration`). Context window is set at server startup; the server restarts automatically when a task requires a larger `num_ctx` than the running instance (never downsizes — a larger-ctx instance serves smaller tasks too). `--num-thread` is passed as `--threads` at startup, not per-request.
- **vllm backend**: uses the `vllm` binary from `VLLM_BIN`, else from `PATH` (`run.sh` activates `.venv`, so without `VLLM_BIN` that is the repo venv's vLLM). GGUF mode needs a vLLM from after the June 2026 move of GGUF support into `vllm-gguf-plugin`, with the plugin installed in the same environment (see `test-plan-5060ti.md`). `--model-file` must be a `.vllm` file (auto-selected by `compare.sh`). Two loading modes: **GGUF mode** (gguf-file field set) requires `LLAMA_MODELS_DIR` and an `hf:` field (used as `--tokenizer`); **HF-format mode** (gguf-file absent or `-`) serves the `hf:` repo directly via HuggingFace hub (GPTQ/AWQ/safetensors) — no local GGUF needed, no `--tokenizer` flag. Uses port 8090. `tok_per_s` is wall-time only (`timings` not available). Multi-GPU: set `tp=N` in the params field. `max_model_len` in the params field acts as both the harness `max_ctx` cap (SKIPPED_CTX) and the `--max-model-len` startup flag. `--num-thread` and `--warmup` are no-ops; `--think` sets `enable_thinking` as on llama-server.
- Ollama keeps the previous model's weights in VRAM after the last request (even when GPU utilisation drops to 0%). `unload_model()` + `wait_for_gpu_idle()` forces a clean drain before each model switch, but if Ollama doesn't evict within 10s the snapshot is marked `dirty: true`.
- KV cache delta (`kv_cache.delta_mb`) covers both prompt and output tokens since the full KV cache is allocated across the complete inference call. Prompt tokens dominate for typical task prompt sizes (400–700 tokens vs. 50–200 generated).

---

## Planned: Reasoning Benchmark (v2)

### Design Approach

Reuse `bench.py` and the `BEGIN_FILE/END_FILE` protocol without modification. The "editable file" is `answer.txt`; the "tests" are a small pytest script that checks answers against `expected.json`. All existing harness features (workdir isolation, timeout handling, metrics, comparison table) apply unchanged.

### High-level Flow

For each `(model, task)` pair:

1. **Copy** `task_data_reasoning/<task.subdir>/` into a fresh workdir.
2. **Baseline verification** — run `pytest tests/`; assert it exits non-zero (empty `answer.txt` fails).
3. **Prompt** — context files are the documents in `documents/`; editable file is `answer.txt`.
4. **Model call** — same `ollama_client.chat()` with larger `--num-ctx` (32768+).
5. **Parse** — extract `BEGIN_FILE answer.txt … END_FILE` from response.
6. **Apply** — write model's `answer.txt` to workdir.
7. **Test** — run `pytest tests/`; `test_answers.py` reads `answer.txt`, compares each Q-line against `expected.json` using the configured match type (`exact`, `normalized`, `numeric`, `contains`).
8. **Cleanup** — delete workdir.

### New Components Required

| Component | What it does |
|---|---|
| `compare-reasoning.sh` | Sources `bench-reasoning-models.sh`; sets `--num-ctx 32768 --num-predict 800`; writes `results-reasoning.json`; updates `compare-reasoning-history.json` |
| `bench-reasoning-models.sh` | Same structure as `bench-models.sh`; may include same models but with different settings |
| `test_answers.py` (per task) | Reads `answer.txt`; parses Q-lines; compares against `expected.json`; fails if any answer is wrong |

### Answer Match Types

```python
# exact:      answer.strip().lower() == expected.strip().lower()
# normalized: strip punctuation/units/extra spaces, then exact
# numeric:    abs(float(answer) - float(expected)) / max(float(expected), 1) <= 0.01
# contains:   expected.strip().lower() in answer.strip().lower()
```

### Settings Differences vs. Coding

| Setting | Coding | Reasoning |
|---|---|---|
| `--num-ctx` | 8192 | 32768–131072 |
| `--num-predict` | 2400 | 400–800 (answers are short) |
| `--think` | Off | Test both on/off |

---

## Planned: Agent Benchmark (v3)

**Status: early design only. No implementation started.**

### Why a New Harness

Agent tasks require a multi-turn conversation loop: the model calls a tool, the harness executes it, the result is appended to the conversation, and the model continues. This cannot be expressed as a single `chat()` call. `bench_agent.py` will implement this loop with a configurable `--max-turns` limit.

### Planned High-level Flow

1. **Setup** — copy `task_data_agent/<task.subdir>/setup/` into workdir; make tools available.
2. **Turn loop** — call `ollama_client.chat()` with accumulated conversation history.
   - If response contains a tool call: execute the tool, append result to history, continue.
   - If response contains no tool call: treat as task completion.
   - If `--max-turns` reached: record `TOOL_ERROR`.
3. **Verify** — run `tests/verify.py`; inspect workdir state; record `tests_pass`.
4. **Cleanup** — delete workdir.

### Tool Interface (planned)

Tools are defined in `tools.json` per task and made available to Ollama via the function-calling API:

```json
[
  {"name": "browser_get",   "description": "Fetch the text content of a URL"},
  {"name": "shell_run",     "description": "Run a shell command and return stdout"},
  {"name": "file_write",    "description": "Write content to a file in the workdir"},
  {"name": "pdf_convert",   "description": "Convert a file to PDF using LibreOffice"}
]
```

### Model Requirement

Only Ollama models with function-calling support can run agent tasks. Models without it will produce `NO_BLOCKS` on the first turn and be scored as a failure. `bench_agent.py` will warn at startup if a model is known to lack tool support.
