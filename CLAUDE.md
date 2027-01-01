### Working Agreement for AI Assistants (Claude / local model)

You are helping build a local benchmark harness repo. Optimize for correctness, reproducibility, and maintainability.

**Where the detail lives (since 2026-12-13):** per-model results and investigations in `docs/claude/model-results.md`, task-group
tables and results in `docs/claude/task-groups.md`, vLLM notes in `docs/claude/vllm-notes.md`; the `bench-history` skill says how to
look things up. Keep this file to rules and summaries (under ~100k characters).

#### Repository Principles

- Prefer robust, simple parsing and strict validation.
- Fail loudly with categorized errors instead of "best-effort" silent behavior.
- Keep tasks deterministic and small.
- Do not add large dependencies unless clearly justified.

#### Code Style

- Python 3.12 compatible, stdlib-first.
- Small functions, clear names, type hints where helpful.
- Use `subprocess.run(..., timeout=...)` for all external commands.
- Never shell out with `shell=True`.

#### Safety & Determinism

- Default `temperature=0` and `seed=1`.
- `num_predict` default 400; thinking models need 8000+ (reasoning eats the budget before BEGIN_FILE). Every coding task has a
  `min_predict` floor (8000-24000); `compare.sh` passes `--num-predict 8000`. Per-model budget notes (gpt-oss:20b's plain-text
  "semi-thinking", gemma4:26b's preamble, qwen3.5:35b over-reasoning, carnice MTP): `docs/claude/model-results.md`.
- **Reasoning is OFF for Qwen3/Qwen4-family models on llama-server unless `--think`** (`enable_thinking: false`); the `thinking`
  keyword in `models/*.txt` only switches the system prompt. gpt-oss and deepseek-r1 reason regardless.
- **Not every template obeys `enable_thinking`:** Hy4-flash and Inkling 2 read only `reasoning_effort` — their model lines carry
  `chat_template_kwargs={"reasoning_effort":"no_think"|"none"}`. Read `tokenizer.chat_template` from a new GGUF before its first
  run; first answers opening with "We need ..." prose before BEGIN_FILE are the sign.
- **Order-independent by default (since 2026-10-14):** `--parallel 1` and no prompt cache; `BENCH_ORDER_INDEPENDENT=0` undoes it.
- `--warmup` (on in `compare.sh`) loads the model before the first task.
- `--model-timeout` default 300 s (`compare.sh` 1200); a task's own `model_timeout` raises it: effective `max(global, task)`.
#### Per-Model Benchmark Results (summary; full table in `docs/claude/model-results.md`)

The full one-row-per-(model, GPU config) table, every model's notes and the investigation histories live in
**`docs/claude/model-results.md`** (add new results there as table rows). The latest score per kept model, recomputed from
`output/`, is the scorecard `reports/models-status-December-2026.md`. The `bench-history` skill says how to look things up.

Current picks (December 2026):

| Tier | Pick | Why |
|---|---|---|
| Lane (GPU0) | **Qwen4-35B-A3B on Strata v0.2.32** (since 12-17), 4 × 256k, int8 KV | spot 9-10/10 at ~300 tok/s; gamedev 0.88 / fastengine 0.70-0.80 with reasoning (≈ gpt-oss:120b) |
| 8 GB | gemma4:12b-qat (6.5 GB), bonsai-2.5:27b-q2 (7.7 GB) | default set 34/37 each |
| 16 GB | qwen3.8-27b-gsqrco (11 GB); qwen4:35b-a3b-q2k (n-gram table in RAM) | default 35/36; 38/39 |
| 24 GB, llama.cpp | **qwen4:35b-a3b** (Q4_K_M or unsloth UD-Q4_K_XL) | default 38/39 incl. node_paratrooper and 256k on one 4090, ~130 tok/s; gamedev 0.72 off, 0.92 with reasoning (UD file) |
| 24 GB, others | **muse-glimmer:30b-int4** (dense, 15.7 GB, effort low: default 37/39, gamedev 0.77, fastengine 0.64, Rust 0.76 — t140/t144), qwen3.8:27b (38/38, f16 KV), gemma4:31b-qat (gamedev 0.73), inkling-2-mini on Strata effort low (best image-to-3D code) | |
| 2 × 24 GB | **Mistral 5 Nano = nemochonk-nano:95b-a7b-iq3s** (ISTA IQ3_S 40 GB, effort high, --num-ctx 65536): spot 9/10, **gamedev 0.927** = hosted (t144/t145) | best local gamedev; fastengine/Rust pending |
| 3 × 24 GB | gpt-oss:120b (gamedev 0.86, fastengine 0.75; the former lane), hy4-flash-q2 (38/39, Rust 0.86) | |
| Hosted reference | **Mistral 5 Nano (gamedev 0.92, fastengine 0.94, Rust 0.90 for $0.21 — single run, t141)**; DeepSeek-V4-Pro (gamedev 0.77), GLM-5.1 (fastengine 0.87) | OpenRouter, see below |

Rules that still bite (detail in the moved file):
- **f16 KV for qwen3.6:27b and qwen3.8:27b** (q8_0 drops `_EMPTY = None` in `python_hashmap`); not a rule for other models.
- **Never pass speculative-decoding flags** (`--spec-type draft-mtp`): they break temperature-0 determinism. An MTP head in a
  GGUF is harmless without them.
- **A3B MoE models fail `node_para_entities`** (L6 step 3); dense models and Qwen3.6-A3B pass.
- `node_paratrooper` (L6-full) is a knife-edge task: passes depend on file, GPU split, server mode and boot; repeat before trusting.
- qwen3.8-flash-next stays on llama.cpp pin `67a17c17c` (later builds regressed it).
#### Cross-Cutting Rules & Precision Canaries (summary; full text in `docs/claude/model-results.md`)

- **`python_hashmap` is the precision canary:** q8_0 KV or C4-calibrated GPTQ makes some models drop `_EMPTY = None`. Fix with
  f16 KV for the affected architectures (qwen3.6:27b, qwen3.8:27b), never by changing the task stub. Many models also fail it on
  logic (wrong tombstones) at any precision.
- **Cross-GPU floating-point sensitivity is general:** splitting a model across GPUs changes reduction order and can flip a
  close-call task either way (2 of 8 pre-selected borderline pairs flipped; split arity rarely matters). Treat a single-config
  result as provisional for any model+task with a history of precision or binary sensitivity; verify on the deployed split.
#### Edit Protocol Enforcement

- Model output must be ONLY:
  - one or more `BEGIN_FILE path ... END_FILE` blocks
- Reject:
  - markdown fences
  - explanations
  - edits to non-allowed files
- If output is invalid, classify error and save a truncated snippet for debugging.

#### Task Authoring Rules

- Baseline tests MUST fail on unmodified `task_data/`.
- After the correct fix, tests MUST pass.
- Editable file allow-list should be as small as possible (ideally one file).
- Provide context files as needed (tests, config, package file).

#### Repository Layout (quick reference)

```
bench.py            CLI runner
install.sh          Interactive dependency installer
run.sh              Venv setup + bench.py wrapper; exports TMPDIR=~/.cache/bench-tmp when unset (/tmp is a shared RAM disk; 2026-12-08); parallel starts claim distinct logs/run-NN.log (noclobber) and swap run-latest.log atomically (2026-12-07, tests/test_run_sh_log_race.py: two hosted runs started in one second used to kill the second); sources .gpu-mode; bootstraps a missing venv pip via ensurepip before installing requirements.txt (Debian/Ubuntu boxes without python3-pip otherwise hit a confusing externally-managed-environment error, see the Debian pip finding below; added 2026-09-24, test_run_sh_pip_bootstrap.py); auto-starts hwmonitor in background (--no-hwmonitor to skip); logs to logs/run-NN.log (run-latest.log symlink); BENCH_NO_LOG=1 prevents double-logging from compare.sh; in multi-GPU mode with 3+ GPUs, aborts before launching if power limits look unsafe for MAX_PSU_WATT (default 1200, override to match your PSU) — SKIP_POWER_CHECK=1 bypasses (added 2026-08-29 after a hard-crash incident, see hw-upgrade-july-2026.md)
lanes-window.sh     Run a GPU command in a quiet window of llm-service-provider's lane (it holds every GPU): waits for
                    `llmctl idle 30` (no helper request for 30 min), stops the backend, runs, starts it again on any exit
                    (2026-10-26, tests/test_lanes_window.py). Since 2026-12-31 the command runs in its own session: a signal
                    (Ctrl-C, kill, `timeout` on the whole group) is passed on, the command gets LANES_GRACE s (120) to end,
                    then the backend starts from its own session (a group-wide `timeout` had killed the restart: lane down 5 h)
setup-img2three.sh  Installs the img2three scorer (task_data/_shared/ThreeScorer) and copies the references from ~/GIT/imagemodels
image-to-svg.sh     any picture -> editable SVG (Unlimited-SVG, one GPU, seconds; --photo for photos) (2026-12-02); default GPU1, port 8097, refuses a GPU in use (GPU0 = the lane)
image-to-mesh.sh    any picture -> textured GLB (TRELLIS.2-4B in ~/GIT/TRELLIS.2, one GPU, ~1-2 min) (2026-12-02); default GPU1, refuses a GPU in use
docs/image-to-3d-findings.md    what the image-to-3D study found and the working pipeline (read first);
docs/image-to-3d-ally-guide.md  how a coding agent makes models from pictures via SVG on this rig
i2t-svg-stage.sh    img2three two-stage path, stage 1: Unlimited-SVG (baidu, 0.5B active) traces each reference picture as an SVG for
                    the _viasvg / _viasvg_bpy tasks (temperature 0.3 drawings / 0.6 photo: greedy loops) (2026-12-01)
i2t-agent.sh        img2three Tier 2: the img2threejs skill run by Claude Code against a local vision model (llama.cpp master2 + mmproj,
                    128k), in ~/i2t-runs/, scored with the same scorer; needs .venv-i2t (Python Playwright 1.62.0) (2026-11-30)
or-models.sh        OpenRouter catalog for --backend openrouter: models with context/$/reasoning/seed, or --endpoints <id> (hosts, quant)
                    (lib/openrouter_catalog.py; key OPENROUTER_API_KEY in the env or .env; models/openrouter.txt) (2026-12-06)
strata-run.sh       Benchmark one model on a Strata engine through --backend openai-ext: start its server (Niko1221/Strata (Strata >= 0.2.2x: terminal/serve/server.py, STRATA_PYTHON for a checkout without a venv)
                    or a fork from a JSON config, STRATA_DIR/STRATA_ENGINE; ro99/strata with --ro99 <strata-server args>, WSL libcuda
                    first on LD_LIBRARY_PATH), wait until it serves, run ./run.sh, stop it on any exit (2026-11-11, tests/test_strata_run.py)
gpu-mode.sh         List GPUs; toggle/set single vs. multi-GPU mode; writes .gpu-mode (gitignored, sourced by run.sh)
gpuclock.sh         GPU clock lock for multi-GPU runs: status | lock [--memory] | unlock [--memory] [--print]; under WSL an
                    elevated PowerShell (UAC) or the printed admin command; run.sh --lock-clocks / BENCH_LOCK_CLOCKS=auto|prompt|off
                    calls it before multi-GPU runs (added 2026-10-14, tests/test_gpuclock.py)
mlx-host-info.sh    Run on the Mac serving an MLX model: chip, unified memory, macOS, mlx/mlx-lm versions as JSON
                    (bench.py --mlx-host-info); models/m3pro-36gb.mlx = the first tester's model list (M3 Pro 36 GB)
powerlimit.sh       GPU power cap; uniform mode (all GPUs, called by compare.sh) or --per-gpu (4090@300W, 3090@280W); WSL2-aware
compare.sh          Runs the canonical models/default.txt set (10 models as of 2026-09-15) (model-timeout 1200, num-predict 8000); auto-names output by backend (results-compare.json / results-compare-ls.json); sets BENCH_NO_LOG=1 to suppress per-run log duplication; logs to logs/compare-NN.log
compare-results.sh  Merge two result JSONs and print speed summary + full task table for backend comparison
statistics.sh       Aggregate all output/*.json into one sharable dataset: summary/detail/context-speed
                     tables, VRAM-scalability estimation, CSV/JSON export; --export bundles output/*.json
                     into a portable file, --import pulls an export (or a plain results file) back into
                     output/ on another machine — used to pull in the vLLM box's benchmark exports (see
                     docs/reports/qwen3.8-27b-nvfp4-2x-rtx5060ti-vllm-export.json)
fetch-hf.sh         Download GGUF files from HuggingFace Hub based on hf: fields in models/*.txt; pre-checks repos for 404/deleted before downloading
search-hf.sh        Search HuggingFace Hub for GGUF files; suggests models/*.txt lines to paste
scout-hf.sh         Periodic HF Hub scanner; diffs against saved state (output/hf-scout-state.json); use --vllm for AWQ/GPTQ/FP8 transformers repos (state: output/hf-scout-vllm-state.json); --no-save for dry-run; --show-all to include unchanged repos; GGUF mode also reads HF's top-50 trending GGUF list (`[trending]` in the output, `--no-trending` to skip; a repo seen only there is not reported GONE when it drops off; added 2026-11-07, tests/test_scout_trending.py)
preflight.sh        Dependency checker. Run it first on a new box: dotnet_sas needs .NET 9+; the rust group cargo (+ a Vulkan device for rs_wgsl_lambert)
how-to-vllm.md      vLLM on an RTX 50xx (Blackwell) box: setup, GGUF plugin, model picks (models/16gb.vllm, models/2x16gb.vllm)
how-to-test-flash-next.md  Step-by-step: qwen3.8-flash-next on 16 GB VRAM + RAM + NVMe expert paging
test-plan-5060ti.md Plan for the RTX 5060 Ti box: qwen3.8-27b-gsqrco (llama-server) and first vLLM tests
vllm-plan.md        Copy-paste steps: Qwen3.5-9B AWQ on vLLM for agentic tool calling (RTX 5060 Ti 16 GB)
                    (the second-card upgrade lives in the serving repo:
                    ~/GIT/llm-service-provider/upgrade-dual-5060.md — tp=2 Qwen3.8-27B target,
                    capacity and DDR5 sizing, benchmark steps point back here)
docs/HOME_LAB_GUIDE.md     llama.cpp vs vLLM home-lab guide, recommended models by VRAM tier; §2.5 holds external Mac Studio M5 Ultra numbers
docs/gpt-oss-120b-speed-debug-plan.md  Evidence + test plan for gpt-oss:120b's hangs and long-answer slowdown on 3×24 GB (2026-10-09)
docs/mlx-mac-plan.md       --backend mlx: what needs a Mac (tester validation checks V1-V7, then managed server, memory/
                           thermal telemetry, macOS run.sh/preflight) and what can be done from Linux (2026-11-04)
docs/plan-2026-10-10.md    The ordered plan from 2026-10-10: hang control + A/B arms, re-runs, new gamedev tasks, model runs
reports/            Symlink to ../llm-service-provider/reports/: the monthly model-status reports; models-status-December-2026.md
                    is the current scorecard (latest score per kept model, recomputed from output/ with record_score); every month gets an
                    md + dark html in the August 2026 layout (reports/REPORT-STRUCTURE.md; html via `python3 reports/make_html.py <md>`); update it
                    when a kept model gets new results
next-runs.md        Local run log on this rig, git-ignored on purpose (2026-10-14); references to it are local notes
hw-upgrade-july-2026.md    Hardware state/crash-incident log + VRAM-tier upgrade analysis for the
                    3-GPU rig; git-ignored on purpose (local). October 2026 addendum corrects the
                    "node_paratrooper never passes" premise and adds the vLLM-concurrency axis.
hwmonitor/
  crash-evidence.sh After an unexplained reboot: the Windows record of the last N crashes (bugcheck, freeze gap, WHEA, dumps, RAM speed)
  hwmonitor.py      Live hardware watchdog: GPU temp/power/VRAM, CPU temp, RAM; WARN/CRIT on threshold breach; aborts bench.py on CRIT (SIGINT → SIGTERM)
  SPEC.md           hwmonitor specification and threshold reference
lib/
  tasks.py                Task definitions, prompt builder, subprocess helpers
  ollama_client.py        Ollama /api/chat client
  llama_server_client.py  LlamaServerManager (spawn/stop llama-server) + chat() for OpenAI-compatible API
  vllm_client.py          VLLMManager (spawn/stop vllm serve) + chat() for OpenAI-compatible API
  mlx_client.py           --backend mlx (2026-11-04): chat() for an mlx_lm.server the harness does NOT own (often a Mac;
                          requests always name default_model, since naming another makes mlx-lm load it); honest metrics
                          (no timings → tok_per_s 0), backend_notes, order independence verified from cached_tokens
  openai_ext_client.py    --backend openai-ext (2026-11-11): an OpenAI-compatible server the harness does NOT own, on this
                          machine's GPUs (e.g. Strata's strata-server); --ext-url, --ext-label "engine version" (required,
                          recorded as server_name/version), --ext-model if it lists several; tok/s only from llama.cpp-style
                          `timings`; order independence verified from cached_tokens; local GPU telemetry and hwmonitor stay on
  model_config.py         Parse models/*.txt 3-field format → ModelConfig dataclasses
  parsing.py              BEGIN_FILE/END_FILE parser + allow-list validator
  reporting.py            Comparison table (paginated), failure detail, JSON writer
  hw_snapshot.py          GPU/CPU/RAM snapshot (nvidia-smi, /proc/cpuinfo, /proc/meminfo)
  gpu_monitor.py          pynvml GPU telemetry; multi-GPU aware (sums VRAM across all handles, takes max of util);
                          stall watchdog (2026-10-12): every GPU idle 300 s with a request open → bench stops the
                          server, records "stalled" (statistics leave it out); BENCH_STALL_ABORT_S=0 disables
  load_check.py           Pre-flight warning (run.sh, every run) for competing work: processes >50% of a core, GPUs
                          already holding >3 GB VRAM, and (multi-GPU mode, --multi-gpu) GPU core clocks not locked
                          (2026-10-12, see Known Issues); BENCH_ABORT_ON_BUSY=1 aborts instead (added 2026-10-09 after a
                          stuck Unity smoke test pegged a core for 70+ min; the teammate's Unity builder shares this rig)
  power_check.py          Pre-flight GPU power-limit safety check for 3+ GPU runs; evaluate() unit-tested in tests/test_power_check.py; called by run.sh (added 2026-08-29)
  history.py              Run history writer and header printer
  test_results.py         Partial credit: per-test outcomes from runner output → weighted score (record test_score; added 2026-10-08);
                          C# build errors with Unity-rule flags (record build_errors; added 2026-10-09)
logs/
  run-NN.log          Per-run output (tee from run.sh); keeps last 10; run-latest.log symlink
  compare-NN.log      Per-compare output (tee from compare.sh); compare-latest.log symlink
llamacpp/
  build-llama.sh      Build helper (symlinked as ~/GIT/llama.cpp/my-build.sh) — detects CUDA/GPU
                      archs, builds with -DGGML_CUDA=ON -DGGML_CUDA_GRAPHS=ON (added 2026-09-04,
                      required for GGML_CUDA_GRAPH_OPT=1 to do anything — see qwen3.8-flash-next
                      notes below), optional install + systemd service prompts
  README.md           Setup checklist, architecture minimum-commit table, troubleshooting
  hangwatch.sh        Captures gdb/perf/dmon evidence when a run's current task stalls with idle GPUs
                      (multi-GPU hang, finding 10); needs ptrace_scope=0; tests/test_hangwatch.py
tests/
  test_parsing.py             Parser unit tests  →  python3 -m pytest tests/
  test_model_config.py        Model config parser unit tests
  test_llama_server_client.py llama_server_client._parse_body unit tests (reasoning_content, timings, content/thinking split) + foreign-port-occupant startup guard + LLAMA_SERVER_PORT env override
  test_llama_server_flags.py  _bool_flag unit tests (--load-mode none vs legacy --no-mmap, by binary --help support)
  test_harness_e2e.py         End-to-end mock-chat_fn self-test of run_one() + comparison table + skill-level logic
  test_power_check.py         lib/power_check.evaluate() unit tests
  test_load_check.py          lib/load_check.evaluate() unit tests (CPU hogs, busy GPUs, own process tree ignored) + clock_warnings()
  test_task_requires.py       Task.requires → missing_requirements, SKIPPED_ENV is an infrastructure skip
  test_gpuclock.py            gpuclock.sh against a stand-in nvidia-smi: printed lock/unlock commands, PowerShell quoting, status verdict
  test_task_levels_doc.py     task levels in SPEC.md and CLAUDE.md's task tables match lib/tasks.py (added after the 2026-10-14 re-level left SPEC stale)
  test_export_task.py         --export-task bundling unit tests (every opt-in task: its files present, no *.reference.*, no dotnet bin/obj); also pins the TASK.md format that
                              llm-service-provider's `selftest.sh --bench` parses ("## Files you may
                              edit" bullets, the fenced line under "## Check your work", **Setup:**)
  test_hwmonitor.py           hwmonitor threshold state-machine unit tests; exits when its --pid is gone
  test_hangwatch.py           llamacpp/hangwatch.sh "task still in progress" detection
  test_lanes_window.py        lanes-window.sh: waits for idle, stops, runs, restarts even on failure, leaves a stopped backend alone
  test_stall_watch.py         bench's stall watchdog (all GPUs idle with a request open → stop, record stalled; statistics drop it)
  test_reporting.py           lib/reporting skill-level scoring unit tests
  test_hw_snapshot.py         hw_summary unit tests (results header names the right serving engine)
  test_scout_trending.py      scout_hf's trending pass: HF trending query, dropping off trending is not GONE
  test_mlx_client.py          MLX client against a stand-in mlx-lm server (fields, errors, timeouts, missing usage, cache
                              hits, reasoning while off) + bench.py --backend mlx end to end (grades python_safe_div)
  test_openrouter.py          --backend openrouter: key/extra_body, provider/cost notes, error bodies, 429 retry, model
                              resolution (variants, 404, :batch, effort), bench end to end with two models (stand-in only)
  test_openai_ext_client.py   openai-ext client against the MLX stand-in server (served-model id, timings, reasoning while off)
                              + bench.py --backend openai-ext end to end
  test_strata_run.py          strata-run.sh against stand-in Niko/ro99 servers (and the 0.2.2x layout: terminal/serve, STRATA_PYTHON): run.sh gets the endpoint and label (STRATA_ENGINE for
                              forks), WSL libcuda first for ro99, refuses an occupied port, a crash during load fails the run
  test_rust_tasks.py          the rust group: every reference passes end to end through run_one while the stub fails, cargo partial
                              credit and rustc build errors parse, the fixture generators reproduce fixtures/ byte for byte
  test_statistics_server_name.py  statistics._server_name unit tests (llama_server_ver column attribution)
  test_powerlimit_output.py   powerlimit.sh WSL2 PowerShell one-liner regression test (skipped off-WSL2)
  test_run_sh_pip_bootstrap.py  run.sh venv/pip setup regression guard (ensurepip fallback, venv-python pip invocation — see Debian pip finding below)
  test_test_results.py        partial-credit parsing (xunit/node:test/pytest per-test lines + summary counts) and weighting
  test_unity_shim_sync.py     gamedev guards (incl. every test_weights key names a real test): per-task UnityEngine shim copies match task_data/_shared/UnityShim,
                              every gamedev task has a *.reference.* solution, parity fixtures match the JS spec;
                              every fixture generator (JS under Node, Python, three/Chromium via Playwright) regenerates
                              its fixtures byte for byte (incl. the GL fixtures rendered by fastengine's own code under llvmpipe:
                              fe_gl_shader_port, fe_gl_shadow, fe_gl_instanced, fe_gl_nested), and none is left unguarded; GL tasks carry the canonical Raylib-cs
                              API excerpt, which its generator reproduces; weight keys may also name tests in a
                              hidden grader the test command runs (cs_test_movement)
task_data/
  python_safe_div/        L1 Python pytest task (19 coding tasks total, L1–L5)
  csv_nordic_property/    L3 data task: implement solution.py against 5 000-row Nordic CSV; min_predict=20000 num_ctx=32768 model_timeout=600
  context_8k/             L1 context retrieval at ~5.5k tokens (6 context tasks total)
  multihop_forward/       L3 two-hop retrieval (multihop_reverse is its mirror task)
  distractor_notes/       L2 decoy-resistant retrieval
  multihop_chain_5/       L4 5-hop config inheritance (correct answer: 90; sibling distractor: 45; top-level distractor: 30)
  multihop_cross_5/       L4 5-doc cross-reference (correct: oncall-emea-w-high; criticality distractor: oncall-emea-w-crit)
  _shared/RaylibApi/      the Raylib-cs 8.1.0 API excerpt every fe_gl_* task gets as docs/raylib-cs-api.txt, and ApiDump/
                          (its reflection generator); never a task itself
  _shared/UnityShim/      canonical minimal UnityEngine shim (Vector2/3, Quaternion incl. LookRotation, Mathf incl.
                          sRGB curves, Color/Color32, Mesh, GameObject/Transform, KeyCode/Input with test hooks,
                          MonoBehaviour base, Debug); copied into each
                          C# gamedev task's shim/ (task dirs must stay self-contained); never a task itself
  cs_*/, crossplay_*/     gamedev C# tasks: GameClient.sln, src/ at netstandard2.1 + LangVersion 9.0 (Unity's
                          constraints), xunit tests at net9.0; reference solutions are *.reference.cs (excluded
                          from compile and from --export-task)
  node_room_authority/, node_seat_reconnect/   gamedev Node tasks (node:test, no npm deps)
  cs_test_movement/, fe_test_css_color/   the "write the tests" tasks: tests/…/MovementTests.cs is editable; grade.reference.d/ (a pytest
                          grader plus 12 faulty Movement.cs versions) is the test command and is never exported or shown
  bash_accept_matrix/, bash_timeout_kill/, bash_kill_by_port/   gamedev bash tasks (pytest drives the script;
                          *.reference.sh solutions; tests kill leftovers by session id, see the uutils note)
  fe_*/                   fastengine C# tasks: Fastengine.sln, src/Fastengine at net10.0 (latest C#, no Unity shim),
                          xunit tests; fixtures from the real thing wherever possible: three's own code under Node
                          (fe_three_geometry, fe_render_order, fe_object3d; js/three.reference.mjs is three r162, not
                          exported), three rendered in Chromium (fe_output_color), Chromium's layout (fe_flex_wrap),
                          the game's i18n.js (fe_i18n), an independent Python reader (fe_ttf_metrics);
                          *.reference.cs adapted from fastengine's own code
  fe_gl_*/                fastengine GL tasks: src/Fastengine (Raylib-cs 8.1.0, net10.0), tools/SceneRunner (draws the
                          scenes under xvfb-run + llvmpipe, saves PNGs), tests/test_*.py (pytest probes them; pngread.py)
  fe_bash_package/, fe_bash_stamp/, fe_bash_job/   fastengine bash tasks (pytest drives the script, *.reference.sh)
  fastengine_diag/        18 multiple-choice questions, same layout and generator pattern as gamedev_diag
  gamedev_diag/           21 multiple-choice questions: questions/<id>.md, answers/<id>.txt (stub "?"),
                          tests/answer_key.json (salted sha256 of the letter), answers.reference.json (human key)
Task groups (--task-group):
  coding    19 coding tasks (L1–L5)
  web       4 web tasks (Express/FastAPI)
  l6 / para 4 stepped Paratrooper tasks (L3–L6; 'para' is alias for 'l6')
  l6_full   1 from-scratch Paratrooper task (node_paratrooper; needs --num-predict 24000)
  context   6 context retrieval tasks (8k–256k)
  multihop  5 multihop + distractor tasks (2-hop forward/reverse, 1 distractor, chain_5, cross_5)
  spot      10-task candidate spot check (standard evaluation subset)
  gamedev   32 Unity-client C#, Node-authority and build-pipeline bash tasks (L2-L5, re-levelled 2026-10-14 by pass rate), from the user's
            multiplayer games (boombrawl, CarrierDominion, RetroMultiCiv, Fireline) and the Unity
            builder's task list; OPT-IN (lib/tasks.py OPT_IN_GROUPS): excluded from a run with no
            --tasks/--task-group; see "Game-dev task group" below
  gamedev_diag  21 multiple-choice diagnosis questions (diag_*), one task each; also OPT-IN
  fastengine    17 tasks (14 C#, 3 bash) for the second build engine (.NET 10 on Raylib-cs), OPT-IN; see "fastengine task group"
  fastengine_diag  18 multiple-choice questions (fdiag_*), OPT-IN
  fastengine_gl    9 tasks needing an OpenGL context (xvfb-run + Mesa llvmpipe), OPT-IN; see "fastengine GL tasks"
  rust      10 Rust tasks from bj-engine (crates graded by cargo test --offline; one WGSL shader on wgpu/lavapipe), OPT-IN; see "Rust task group"
  img2three 8 image-to-Three.js tasks (4 subjects x vision/_spec; headless render + silhouette/colour score), OPT-IN; needs
            ./setup-img2three.sh (references not in git) and, for vision, models/vision.txt (mmproj=); docs/img2threejs-test-plan.md
            (results t80: no vision pass, best partial Inkling 0.38 / gemma4:31b 0.36; _spec gemma4:31b 0.63; Tier 2 t83:
            gemma4:31b via the skill 18/23 steps, lamp post silhouette 0.47; t100 Hy4-flash Q2_K_L: 0.48 / SVG 0.64 / Blender 0.58; **t106 Inkling-2-Mini on Strata effort low the best LLM: 8/16 text tasks, spec 0.98, SVG 0.69, Blender 0.55, one 4090**)
  img2three_viasvg  4 tasks: the coder builds from Unlimited-SVG's trace of the picture (./i2t-svg-stage.sh first), OPT-IN
  img2three_bpy     8 tasks: the model writes a Blender script (model.py build(), docs/bpy-api.txt generated from Blender 5.3),
            exported to glTF and scored the same way; Blender at ~/opt/blender (BLENDER), OPT-IN. Results t94/t96: no better than
            Three.js on average (0.25), crashes 12 -> 8 with the API excerpt; flash-next's Spitfire 0.90 (the best of the study)
  ctxcode   24 tasks (2026-12-06): cs_port_movement / cs_port_helm / cs_coord_bam / node_para_combat unchanged inside real repo
            source (CarrierDominion JS, task_data/_shared/ctxpad, make_pad.reference.py) at ~64k / 128k / 200k-token prompts,
            _end (padding first) and _deep (the task's files first); same tests and references; private=True keeps them off
            hosted backends; OPT-IN. For coding at depth and KV-type sweeps. t127: Qwen4 holds 23/24 to 200k (f16, q4_0)
```

#### Pre-flight: check for an active external-facing serving instance

The sibling repo `~/GIT/llm-service-provider` (separate git repo) may be actively serving
llama.cpp or vLLM to a remote agent pipeline through an SSH tunnel on this same rig's GPUs —
that is its entire purpose, not benchmarking. **Before starting any GPU-consuming run in this
repo** (`run.sh`, `compare.sh`, or any `--task-group` run that spawns llama-server/vllm),
check whether it is active:

```bash
~/GIT/llm-service-provider/status.sh
# equivalent: ~/GIT/llm-service-provider/bin/llmctl status
```

Look at the `backend:` line and the `llm-backend` / `vllm-local-*` unit states — if active, a
benchmark run here will compete for the same GPU VRAM/compute and can disrupt real external
traffic being served through the tunnel. Coordinate before launching a benchmark (stopping it
via `llmctl stop backend` there would interrupt a live remote pipeline, so don't do that
unilaterally — check with whoever/whatever depends on it first).

**Since 2026-12-08 the rig's lane is Qwen4-35B-A3B on Strata (v0.2.29 since 2026-12-10, t133; **v0.2.32 since 2026-12-17, t137**), GPU0 only** (llm-service-provider profile `rig-qwen4`, selected by
its gitignored `config/profile`; 4 slots × 256k since 2026-12-13 (was 64k; KV past 32k per slot in ~10 GB pinned RAM), `--vram-reserve-mib 2048` since 12-17 (the
Windows desktop runs on the 4090 and stuttered at 512), int8 KV, reasoning off unless asked; `qwen4-lane-plan.md`, `qwen4-capabilities.md`).
**GPU resets are Windows' 2-second GPU timeout (TDR) (understood 2026-12-25):** since 12-05 Windows' NVIDIA log has 80 resets
(nvlddmkm 153) on all three cards under llama.cpp, Strata and PyTorch alike — the lane's 4090 (GPUID 100) most, mostly while a 3090
worked; `\Device\Video12` is the driver's name for every NVIDIA GPU here, the GPU is the event's GPUID (100 4090, 300 GPU1, 600 GPU2).
On 12-25 16:24 a reset on GPU2 (an ACE-Step render) hung the PC and it bugchecked (0x133 DPC_WATCHDOG_VIOLATION, the 8th crash).
**TdrDelay/TdrDdiDelay = 60 is live since that reboot (16:28)**; the same render then ran clean (3.3 s, no driver event). **The
no-3090-work rule was LIFTED 2026-12-27 (user)** after ~44 h without a driver event through a 3090 model load beside the lane,
two nights of two-GPU runs, music renders and an ally session: single-GPU tests on GPU1/GPU2 beside the lane again (RAM rules below
still hold), always wrapped in `./gpu0-guard.sh <pid>` (it stops the job at any NVIDIA error); GPU0 or splits still via
`./lanes-window.sh`. **After ANY NVIDIA driver error (nvlddmkm), no new GPU work until the PC has rebooted** (9th crash, 2027-01-01:
a 4090 FECS fault at 02:44, then a Z-Image load on GPU1 at 03:43 stalled WSL's GPU channel and froze the PC ~04:00). The music worker sits on GPU2 (~7.6-12 GB, worker-service-provider `music/`) with its own guard** Before that:
**GPU1 and GPU2 (the 3090s) are free while it serves:** a single-GPU benchmark there (`--single-gpu 1` / `2`, or a Strata config with
`gpu: [1]`) needs no lane window; anything on GPU0 or across GPUs still goes through `./lanes-window.sh`. **The lane must stay up
for the allies' work (user, 2026-12-08).** "Quiet" for a 3090-only queue means nothing besides the lane: the lane's Strata alone keeps
the 1-min load ~5.5 (~3.5 cores while serving), so gate on load < 8 and GPU1+GPU2 free, not load < 4. **RAM is the real limit (outage 2026-12-11): at most one
model server loading at a time beside the lane, ~25 GB RAM kept free** (the lane 40-50 GB at 256k; a Strata reload needs headroom). **No second 256k Strata server beside the lane, even with one
slot (2026-12-14): the WSL VM fills its 80 GB with the page cache and the Windows host, and with it the whole PC, hangs**.
**`/tmp` is a RAM disk, capped at 20 GB since 2026-12-25** (`/etc/fstab`; was half the VM, 41 GB): on 12-25 renders in other
sessions' scratchpads (`/tmp/claude-1000/...`, 15 GB in one) plus the lane filled RAM and swap, the kernel thrashed (load 116) and the
user killed the lane's engine (Strata restarted it). Big output goes to `~/.cache/<project>`; queues keep `TMPDIR=~/.cache/bench-tmp`.
The lane's units carry `OOMScoreAdjust` -800/-900 so an OOM kill picks other processes. **earlyoom** (since 12-25) sends SIGTERM at
4% RAM available (~3 GB), SIGKILL at 2%; `--avoid` protects `strata`/`strata-host`/sshd/systemd. **Since 2026-12-31 it kills the largest
process (`--sort-by-rss`), not node/chrome first:** with `--prefer node|chrome` it ended 43 small processes (the dev PC's battery runs,
the music worker) in four events 12-28..12-31 while the real hog (a Skred session's 35 GB `node --test`) went 4th or never. Each kill
appends the top RSS processes to `/var/log/earlyoom-snapshots.log`. Interactive sessions (Claude Code, its renders and tests) run in
WSL's `/init.scope` with no memory cap; a heavy session can be started as `systemd-run --user --scope -p MemoryHigh=20G -p MemoryMax=26G -- claude ...`.
A Strata test server is also named `strata-host`, so earlyoom spares it: queues keep their own RAM guards. Rollback to gpt-oss:120b on all three GPUs: empty `config/profile`, `bin/llmctl restart all`.
Before that (2026-10-25 → 12-08) the lane was ONE gpt-oss:120b on all three GPUs (`local-strong`, 128k; `local-coder` **Keep each `lanes-window.sh` step short (lesson of 2026-11-26):** the lane stays down for the whole wrapped command, so one
16-hour step (Inkling-2-Mini's gamedev+fastengine at ~8 tok/s on a 2-GPU split) locked the porting out (two 503s). Wrap chunks
of ~1-2 h (e.g. a task group split into `--tasks` lists), so the lane comes back between them.
is an alias of it), so while it is up there is no free GPU here: wrap a benchmark as `./lanes-window.sh -- ./run.sh ...`
(waits for 30 minutes without helper requests, stops the lane, restarts it afterwards), or `bin/llmctl stop`/`start` by hand (it needs the core clock lock, `./gpuclock.sh lock`, after a reboot). The paragraph
below describes the two-lane setup it replaced (rollback kept in that repo's `presets/models.ini`).
**On this rig since 2026-10-24 the lanes run locally** (gateway + llama router, tunnel paused, autostart off, so nothing
comes up after a reboot unless started): `local-coder` = tiel-coder:35b on GPU0 (4090, ~21.6 GB) and `local-strong` =
gemma4:31b-qat on GPU1 (3090, ~23.0 GB, 98,304 ctx with q8_0 KV since 2026-10-25; chosen over qwen3.8:27b by an A/B
through real Claude Code, see that repo's SPEC). Claude Code helpers need `CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192` (guide). Before a benchmark here: `~/GIT/llm-service-provider/bin/llmctl stop`, afterwards `bin/llmctl start`; a
single-GPU run can instead use the free GPU2 (`--single-gpu 2`). Coding agents on this PC may use the lanes as helpers per
`~/GIT/llm-service-provider/local-helper-guide.md`.

**On the RTX 5060 Ti box this is no longer hypothetical**: its units are enabled, so a lane is
serving on boot and holds most of the 16 GB card. Since 2026-09-16 that lane may be **llama-server
running `qwen3.8-flash-next`** (this repo's own 37/38 model, served through
`profiles/rtx5060ti/models.ini` with `--fit` + NVMe expert paging, ~10.5 GB VRAM and ~75 GB of page
cache) rather than the vLLM 9B — check `backend:` in the status output, because the flash-next lane
competes for page cache as well as VRAM, and a benchmark started beside it will thrash both. `bin/llmctl stop` frees the GPU (the gateway and
its request log stay up, and the pipeline would get a 503); `bin/llmctl start` puts it back. Its
tunnel is disabled for now, so stopping the backend there disrupts only local clients.

**Port collision, not just GPU contention (confirmed 2026-09-24):** `llm-service-provider`'s
`llm-gateway` binds `127.0.0.1:8080` — the exact same fixed port `lib/llama_server_client.py`
always used for its own llama-server subprocess. If that gateway is active and you run a
llama-server-backend benchmark, `LlamaServerManager._start()`'s readiness poll used to succeed
instantly against the *gateway* instead of your own (never-actually-bound) subprocess, and every
task then failed with a misleading `TOOL_ERROR: model 'None' not found` that looks like a
model/task problem, not an infra one. Fixed: `_start()` now checks for a foreign `/health`
responder before spawning and raises loudly instead (`tests/test_llama_server_client.py::
test_start_refuses_foreign_occupant`); the port is also overridable via `LLAMA_SERVER_PORT` for
running llama-server-backend benchmarks alongside an active gateway. **Since 2026-10-08 the harness
default IS 8099** (`lib/llama_server_client.py`), so no override is needed next to the gateway. The guard had a hole until
2026-10-08: with its backend down the gateway answers `/health` with **503**, and `HTTPError` (a
`URLError` subclass) was swallowed as "port free", so llama-server then died on "couldn't bind
:8080". Any HTTP answer now counts as occupied (the test covers 200 and 503). **This means any past
llama-server-backend benchmark result recorded while the gateway happened to be active is
suspect** — it would have failed loudly as TOOL_ERROR post-fix, so a suspiciously bad/uniform
result predating 2026-09-24 alongside `llm-service-provider` being live is worth re-running, not
trusting as-is.

#### Known Issues

- **`bench.py` has no hwmonitor integration at all — it is `run.sh`-only, confirmed 2026-10-03.**
  hwmonitor is started/stopped by `run.sh` around its call into `bench.py`; invoking `bench.py`
  directly (e.g. for a quick targeted task without the `run.sh` wrapper) silently runs with zero
  hardware monitoring — there is no equivalent flag on `bench.py` itself to opt back in. Given
  this rig's documented hard-crash history under sustained multi-GPU load (see
  `hw-upgrade-july-2026.md`) and the standing "hwmonitor always on" practice, prefer `./run.sh`
  over bare `python bench.py` for any real GPU-consuming run, even a single targeted task —
  reserve direct `bench.py` calls for `--list-tasks`/`--export-task`/other non-GPU operations.
- **FIXED 2026-09-16: `--no-mmap` removal in mainline llama.cpp past `14a9d09f7`** (2026-09-09):
  upstream removed `--mmap`/`--no-mmap`/`--mlock`/`--direct-io`, replaced by
  `--load-mode {auto,none,mmap,mlock,mmap+mlock,dio}`, and every `models/*.txt` file uses `no_mmap`.
  `lib/llama_server_client.py` (`_bool_flag`) now reads each binary's `--help` once: if it lists
  `--load-mode` it emits `--load-mode none`, otherwise the legacy `--no-mmap` (release 10094, the
  unsloth fork). `none` is exactly what `--no-mmap` set (`common/arg.cpp:2705`:
  `load_mode = value ? MMAP : NONE`). The pinned `67a17c17c` has both flags and gets
  `--load-mode none`. Tests: `tests/test_llama_server_flags.py`. Evidence, in case the wording is
  questioned again (it was, 2026-09-16): `14a9d09f7`'s subject says "officially deprecate" but the
  commit is 86 deletions removing the argument definitions, and `git grep no-mmap 14a9d09f7 --
  common tools` finds nothing; the DEPRECATED warnings came earlier, with the `--load-mode` PR. Only `no_mmap` is translated; no
  model file uses `mlock` or `direct_io`. Still to do on a rebuild: `llm-service-provider`'s
  `presets/models.ini` passes `no-mmap = true` straight to the router (comment added there).
- **Results depend on task order with the default server settings (CONFIRMED 2026-10-13).** llama-server runs 4 slots
  on one unified KV cache and caches prompts, so a request's cell layout and batching depend on the requests before it,
  and with them the floating-point reduction order: gpt-oss:120b `node_paratrooper` PASSES alone on a fresh server
  (5,908 tokens, 3/3) but FAILS inside a full run; prompt cache off alone does not fix it (only 13/39 answers match).
  **With `--parallel 1` and `cache_prompt: false` (`BENCH_CACHE_PROMPT=0`, model param `parallel=1`) the answer is
  the same alone and inside the 24-task sequence (5,841 tokens, a FAIL), and the sequence repeats token-identically
  24/24.** So pass/fail on knife-edge tasks is configuration-dependent; the gpt-oss L6-full PASS (3/3) holds only for
  a fresh default server. `output/t1*-*.json`.
  **The default since 2026-10-14 (user's decision):** `lib/llama_server_client.py` starts llama-server with `--parallel 1`
  (unless the model file sets `parallel`) and sends `cache_prompt: false`; `BENCH_ORDER_INDEPENDENT=0` restores the server
  defaults, `BENCH_CACHE_PROMPT=1/0` overrides the cache alone. Results carry `hardware.order_independent: true`; older
  records (no key) used the server defaults, so a close-call task can differ from them — compare like with like.
  **Full default profiles in that mode (2026-10-13, `BENCH_CACHE_PROMPT=0` + `parallel=1`, `output/t3-*-np1.json`):**
  gpt-oss:120b 37/39 (3×24 GB, core clock locked; one flip against its default-server full run: `csv_nordic_property`
  FAIL→PASS; `node_paratrooper` still FAILS), gemma4:31b-qat 35/36 eligible (one 4090, 64k+ skipped by max_ctx 32768;
  only `node_paratrooper` fails), **qwen3.8:27b 38/38 eligible** (one 4090, incl. `node_paratrooper` PASS at 44.6 tok/s;
  only context_256k skipped). qwen3.8:27b's context_128k ran at **32.7 tok/s** on one GPU against the documented 10.2;
  probably because one slot needs a smaller KV allocation than four (not separately tested).
- **Multi-GPU decode needs the GPU core clocks locked (2026-10-12).** Under Windows/WSL the driver drops each GPU of
  a layer split to P8 (210 MHz core, 405 MHz memory) mid-answer, because each one idles while the others compute;
  long answers then decode ~7× slower (gpt-oss:120b 3×24 GB, 4,000 tokens: 9.8 vs 69.5 tok/s; qwen3.8-flash-next
  4-10 vs 27). Lock once per boot: `./gpuclock.sh lock` (2026-10-14; under WSL an elevated PowerShell via UAC, else
  it prints the admin-PowerShell command; `status`, `unlock`, `--memory`, `--print`), or `./run.sh --lock-clocks` /
  `BENCH_LOCK_CLOCKS=auto` to lock automatically before a multi-GPU run (default `prompt` only prints the hint, `off`
  skips). The raw command is `nvidia-smi -lgc 1500,2500` in an admin Windows shell (undo `-rgc`). **Every multi-GPU speed number on this rig recorded without it is
  low**, including the gamedev wall times of gpt-oss:120b and qwen3.8-flash-next and the 2026-10-09 pin-vs-master
  comparison; pass/fail results are unaffected (clocks don't change the arithmetic). Single-GPU runs are not
  affected (the GPU never idles long enough).
  **Re-measured with the lock (R3, 2026-10-12, `output/r3-*.json`):** spot set gpt-oss:120b **10/10 at 80.4 tok/s**
  (documented 56.1; includes the first-ever gpt-oss `node_paratrooper` PASS, 40/40 in 87 s, repeats queued),
  qwen3.5-122b:a10b 9/10 at 40.8 (37.4), laguna-s-2.1:118b-iq4 9/10 at 64.3 (54.3); qwen3.8-flash-next 3-task
  control on the pin 27.2/27.6/31.2 and on master `8a1a9b512` 28.4/28.7/29.8 tok/s (no gap); Swift-1.5 27.4/29.7/
  33.4 (no faster than its base, as recorded). **So the "speed regression after the pin" (bisected to
  `c61b98b875` on 2026-10-03) does not reproduce with locked clocks: those bisect steps measured a downclocking
  rig, so treat that root cause as unconfirmed.** The `node_paratrooper` capability loss at `bed0a8566` is a
  separate (numerics) question and still stands.
- **FIXED 2026-10-14: a long llama-server session could freeze on its own stderr.** The harness captured llama-server's
  stderr through a pipe nobody read; llama-server logs every request, so after a few dozen requests in one session the
  64 KB pipe filled and the server blocked mid-request on the write (`anon_pipe_write` in its thread wchan, 0% CPU, GPUs
  idle) until the client timeout. Seen 64 tasks into qwen3.8:27b-nvfp4-mix's 71-task gamedev+fastengine session, rescued
  by draining the pipe from outside. Now a thread drains it and keeps the last 200 lines for crash messages
  (`_drain`, `tests/test_llama_server_client.py`). The stall watchdog had not fired either: it counted a GPU as idle only
  at ≤1%, and under WSL the display GPU idles at 1-3%, so its threshold is now 5%. This is NOT the multi-GPU hang below
  (that one spins in libcuda at full CPU); a TOOL_ERROR timeout late in a long single-model session before 2026-10-14
  may have been this one.
- **Models split across GPUs can hang (2026-10-09/10)**: a request stalls with the GPUs idle and the server
  spin-waiting on a scheduler host→device copy, until the client timeout — seen on gpt-oss:120b (3×24 GB)
  and deepseek-r1:32b (2×24 GB), both long-answer models. Treat multi-GPU TOOL_ERRORs as suspect, not as
  capability failures. Plan: `docs/gpt-oss-120b-speed-debug-plan.md`. Since the 2026-10-12 reboot: 0 hangs in 34 split
  answers plus the five previously hung tasks; all nine captured hangs happened while the clocks were dropping, so
  the clock lock may cure this too. **R1 (2026-10-12, clocks locked): 0 hangs** in 63 deepseek-r1:32b split answers
  and gpt-oss:120b's five longest gamedev answers (68-74 tok/s), and gpt-oss:120b's whole gamedev + diag set (49
  requests). **But the lock does NOT cure it:** qwen3.8-flash-next hung at 13:18 on `diag_mirror_scene` (R4, clocks
  locked, all GPUs 0% in P5 at 1,500 MHz); perf shows the same signature as the 2026-10-10 captures (the server
  spinning in libcuda + `clock_gettime`, waiting on a completion that never comes). gdb was refused (ptrace_scope is
  back to 1 after the reboot). Capture in `output/debug-2026-10-12/hangs-r4/`. So two separate problems: the
  downclock (fixed) and a rare lost GPU completion in the WSL path (open; seen on 3 models, split configs only).
  **Since 2026-10-12 a hang costs 5 minutes, not 40:** bench's stall watchdog stops the server when every GPU has been
  idle for 300 s with a request open (`BENCH_STALL_ABORT_S`, 0 = off); the record gets `stalled: true` and
  `statistics.sh` leaves it out. hangwatch (180 s) still captures first.
- **gpt-oss:120b gamedev answers changed across the 2026-10-12 reboot (OPEN).** Same binary, driver, prompt
  (5,051 tokens) and context, yet `cs_ws_client` and `cs_tick_interp` (PASS on 2026-10-09) now FAIL 0.94/0.92,
  `cs_port_webaudio` and `cs_port_qr` give different answers too. Within the boot it is deterministic (`cs_tick_interp`
  alone ×2, after another task, after `cs_port_webaudio` as on 10-09, and with `--fit off`: identical 4,331 tokens),
  and `cs_mesh_winding` gave the same 6,642 tokens before and after the clock lock. Untested: unlocking the clocks
  (`nvidia-smi -rgc`) and re-running one task — **DONE 2026-10-12: unlocked, both tasks give byte-identical answers
  (4,331 and 6,437 tokens), so the clock state does not change the arithmetic; the change came with the reboot.**
  **Reboot test DONE 2026-10-14 (after a forced Windows Update reboot; core clocks locked, same `67a17c17c`, driver
  610.88, default server settings via `BENCH_ORDER_INDEPENDENT=0`, alone on a fresh server):** `cs_tick_interp` gave a
  THIRD answer, 4,584 tokens, PASS, byte-identical on a repeat (`output/reboot2-tick-interp*.json`). Three boots, three
  answers: 4,970 PASS (to 2026-10-12), 4,331 FAIL (×7 in the 10-12 boot), 4,584 PASS (10-14). **gpt-oss:120b's split
  answers are deterministic within a boot and change between boots**; cause open (something set at boot or driver
  load, not the clocks, the binary or the prompt). So a repeat within one boot does not confirm a multi-GPU close call.
  **Accepted as noise for now (user, 2026-10-15):** re-run a gpt-oss:120b close call in another boot before trusting it.
  Until explained, treat a single multi-GPU pass/fail on a long answer
  as provisional, the same class as the cross-GPU sensitivity below.
  **R4 (2026-10-12, clocks locked, all 28 gamedev + 21 diag):** gpt-oss:120b 13/28 (partial 0.80), diag 18/21, 0 hangs,
  77.6 tok/s, 32 min for all 49 (was hours); 8 gamedev flips against its pre-reboot runs, both ways.
  qwen3.8-flash-next 12/28 (partial 0.65 without the hung one), diag 19/21, 28.3 tok/s, **no flip at all** against
  its earlier runs — so the answer change is gpt-oss-specific (its explicit `tensor_split=1|1|1` layer split vs
  flash-next's `--fit` placement is the obvious difference), not a machine-wide change. One flash-next hang
  (`diag_mirror_scene`, the same question that hung deepseek-r1:32b split on 2026-10-10). **Not a reproducer:** the
  same question alone ×3 (plus `diag_emission_keyword`) on a fresh server passed in 1-17 s; the hang came 34 requests
  into a long run, so it looks tied to server/driver state over time, not to a prompt. Step 3 (same model, all 49
  requests again, memory locked too, gdb armed): no hang. About one hang in ~150 split-model requests today.
  **Night 2026-10-13: 186 more split requests (deepseek-r1:32b 2-way + flash-next, both diag sets ×3) with no hang**,
  plus ~250 more in the other night runs: the hang is rare now (1 in ~600 since the reboot).
- **`next-runs.md` and `hw-upgrade-july-2026.md` are local and git-ignored (user's decision, 2026-10-14).** References
  to them (this file, models/*.txt, ARCHITECTURE.md, SPEC.md, ...) only resolve on this rig; a fresh clone lacks them.
- **After every reboot (a forced Windows Update reboot on 2026-10-14 cost a queue):** (1) reapply the power limits
  (`./powerlimit.sh --per-gpu` in an admin Windows shell; `run.sh` refuses 3-GPU runs until then, and so does
  llm-service-provider's `llmctl start` for its 3-GPU lane since 2026-10-25, `POWER_GUARD=1` on this rig only); (2) `./gpuclock.sh lock`
  for multi-GPU runs; (2b) the lane does not start by itself: `~/GIT/llm-service-provider/bin/llmctl start backend`, then `start gateway` and
  `start lanewatch` (plain `start` is the backend only; 2027-01-01 the gateway stayed down until started); (3) set `BENCH_BACKEND=llama-server` — Ollama now starts with Windows and otherwise answers the
  requests (TOOL_ERROR "model 'gpt-oss:120b' not found" in 4 s); (4) scratchpad queue scripts under `/tmp` are gone.
  Windows Update auto-restart is blocked by policy since 2026-10-14 (`NoAutoRebootWithLoggedOnUsers=1`, `AUOptions=3`
  under `HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU`; works only while signed in).
- **Unexplained hard crashes (6 since 2026-08-29; the 4th under CPU-only load, the 5th a hang at near idle on 2026-11-05,
  the 6th a ~2 h hang on 2026-11-12 ~22:47 with the GPUs idle and the CPU loaded by other agents' playtests). After it the
  user updated the BIOS to 1103 (2026-09-22) and kept EXPO 6400; count crashes from 2026-11-13. CPU temperature is not
  monitored (N/A under WSL; the user judges the cooler ample).** After one, run
  `hwmonitor/crash-evidence.sh` and add a row to the crash log in `hw-upgrade-july-2026.md` (hypotheses there; leading: the
  2×48 GB DDR5 at EXPO 6400), and `git fsck` any repo that was being written (the 2026-10-21 crash emptied 35 git objects).
- **New box: run `./preflight.sh` before the first benchmark.** The RTX 5060 Ti box had only .NET
  SDK 8, so `dotnet_sas` failed as TOOL_ERROR in 0.9s: a false negative that looks like a model
  failure in the results table. Fixed by installing `dotnet-sdk-9.0`.

#### How to Run

```bash
# Install missing dependencies interactively
./install.sh

# Check all dependencies
./preflight.sh

# Full benchmark (models/default.txt set × 39 tasks; gamedev (32), gamedev_diag (21), fastengine (17), fastengine_diag (18) and fastengine_gl (9) are opt-in via --task-group)
./compare.sh

# Single model / subset of tasks
./run.sh --models qwen2.5-coder:7b --tasks python_safe_div

# See what tasks exist — id, difficulty, group, description — before picking one to export
python3 bench.py --list-tasks

# Export a task as a shareable, self-contained package (TASK.md + PROMPT.txt + starting files)
# for another coding agent to attempt directly — no model/backend needed for this mode.
python3 bench.py --export-task node_paratrooper --export-dir ~/share/l6-full-challenge

# Same, to a scratch dir — the L6-full task, the hardest in the benchmark (see CLAUDE.md above)
python3 bench.py --export-task node_paratrooper --export-dir /tmp/mytestdir

# Any other task works the same way — e.g. the L5 precision-canary task
python3 bench.py --export-task python_hashmap --export-dir /tmp/mytestdir-hashmap

# Run the harness's own unit tests — MUST activate the venv first (see note below)
source .venv/bin/activate && python -m pytest tests/ -v
```

**Always activate `.venv` before running pytest directly** (`source .venv/bin/activate && python
-m pytest tests/`), don't invoke `.venv/bin/python3 -m pytest` or a system `python3 -m pytest`
by path. Two failure modes if you skip this, both confirmed 2026-09-06: (1) system `python3` has
no `pytest` installed at all → immediate `No module named pytest`; (2) invoking pytest via
`.venv/bin/python3` directly (without activating) passes 93/94 but spuriously fails
`test_harness_e2e.py::test_run_one_pass` — that test's mock coding task shells out to run
`python -m pytest` inside a scratch workdir, and its `shutil.which("python")` PATH-detection
fallback reflects the *invoking shell's* PATH, not the interpreter you launched pytest with;
without `.venv/bin` on PATH it falls back to bare `python3`, which is the same pytest-less system
interpreter from failure mode (1). `run.sh` always sources the venv first, so this never affects
real benchmark runs — it only bites ad hoc `pytest` invocations that skip activation.

**What the test suite needs from outside this repo** (checked 2026-12-10). Only the venv is required: on a fresh clone the suite
passes, and every test below skips itself when its dependency is missing, except the two package caches at the end.

| Dependency | Used by | Without it |
|---|---|---|
| `~/GIT/CarrierDominion` | `test_ctxcode.py`: regenerating the ctxcode padding byte for byte (the padding itself is committed) | skipped |
| `~/GIT/bj-engine` | `test_rust_tasks.py`: regenerating Rust fixtures from bj-engine's code | skipped |
| `~/GIT/boombrawl/node_modules/playwright-core` | `test_unity_shim_sync.py`, `test_rust_tasks.py`: re-rendering fixtures in Chromium (CSS colour/flex, three.js output colour, audio ramps) | skipped |
| `~/GIT/imagemodels` (copied in by `setup-img2three.sh`) | `test_img2three.py`: the image-to-3D references and one well model built there | skipped |
| `~/opt/blender` (or `BLENDER`) | `test_img2three.py`: the Blender-script tasks | skipped |
| `dotnet` (.NET 9 + 10), `node`, `cargo`, `xvfb-run` + Mesa, `git` on PATH | the C#, Node, Rust and OpenGL task tests | skipped |
| **`~/.cargo` crate cache** (incl. wgpu 30) + a Vulkan device (lavapipe) | the Rust tasks build with `cargo test --offline` | **fails** with cargo installed but the cache empty: fill it once (`cargo fetch` in a rust task) |
| **NuGet** (internet or a filled `~/.nuget`) | the C# tasks' `dotnet restore` (xunit, Newtonsoft.Json) | **fails** offline with an empty cache |

Not dependencies: `test_export_task.py` only pins a file format that llm-service-provider's `selftest.sh` also reads; the
llama-server, Strata, MLX and OpenRouter client tests run against stand-in servers inside the tests (no real engine, no network).

#### Deliverables Expectations

When asked to implement features:
- Provide a minimal working implementation first.
- Add at least one test for any non-trivial parser or scoring logic.
- Update `SPEC.md` / `ARCHITECTURE.md` if behavior changes.

#### vLLM backend (summary; full notes in `docs/claude/vllm-notes.md`)

- Model files `models/*.vllm`. GGUF goes through the official `vllm-gguf-plugin` (K-quants for MoE; `qwen35moe` needs
  `--hf-config-path`); HF-format AWQ/GPTQ: `gguf-file` `-`. vLLM runs need `LLAMA_MODELS_DIR` exported.
- Single request: vLLM is ~4× slower than llama-server; it wins at concurrency. For `context_*` tasks vLLM's `tok_per_s` is
  prefill speed in disguise (no prefill/decode split): check prompt tokens and wall time before calling it a regression.
- `vllm_client.py` sends `chat_template_kwargs.enable_thinking` like llama-server. fp8 KV: re-check `python_hashmap`.
- The vLLM ally's box (2× RTX 5060 Ti) serves Qwen4-35B-A3B NVFP4 at tp=2 (window F build `fde35c463`, 2026-12-12):
  `how-to-vllm.md` §6d. Earlier: Qwen3.8-27B NVFP4 tp=2, 27/28 coding at ~32 tok/s.
#### Model & Task Insights (moved to `docs/claude/model-results.md`)

Dense beats MoE on multi-step data tasks (csv_nordic, csv_parser); GGUF Q4_K_M on llama-server beats C4-GPTQ on vLLM for 27B
dense; test 33 of `node_paratrooper` (freefall crush) is a capability gap, not a spec gap — do not change the test; noctrex MXFP4
only helps where the base quant fails. Old scout notes are in the moved file.
#### Extended Model Investigations (moved to `docs/claude/model-results.md`)

qwen3.8-flash-next's rebuild/regression/bisection history (why it stays pinned to `67a17c17c`), the DeepSeek-V4.1-Flash fork PoC,
the adaptive-KV-streaming and ik_llama.cpp forks, MTP findings, tiel-coder:35b.
#### Opt-in task groups (summary; tables, findings and results in `docs/claude/task-groups.md`)

All opt-in (`lib/tasks.py OPT_IN_GROUPS`), never in a bare run. Task tables with levels and every wave's results:
**`docs/claude/task-groups.md`** (`tests/test_task_levels_doc.py` checks those levels against `lib/tasks.py`).

- **`gamedev` (32) + `gamedev_diag` (21 MC):** Unity-client C#, Node authority and bash tasks from the user's multiplayer games
  and the Unity builder's list. C# `src/` builds at **netstandard2.1 + LangVersion 9.0** against a minimal UnityEngine shim
  (`task_data/_shared/UnityShim`, copies guarded by `tests/test_unity_shim_sync.py`); tests at net9.0 xunit. References are
  `*.reference.*` (never compiled or exported).
- **`fastengine` (17) + `fastengine_diag` (18):** the second build engine (.NET 10 on Raylib-cs); fixtures from the real thing
  (three r162 under Node or Chromium, Chromium's layout, the game's own JS).
- **`fastengine_gl` (9):** need a GL context: `xvfb-run` + Mesa llvmpipe; every task carries the Raylib-cs 8.1.0 API excerpt
  (`task_data/_shared/RaylibApi`). `Task.requires` gives SKIPPED_ENV when the display stack is missing.
- **`rust` (10):** bj-engine incidents, std-only crates graded by `cargo test --offline`; `rs_wgsl_lambert` runs WGSL on
  wgpu/lavapipe.
- **Validation for every task:** the stub fails, the reference passes end to end, single-bug mutants are caught. A model's
  wrong-but-plausible answer is a better test of the test than a hand-made mutant.
- **Levels follow the top-ten pass rate** (≥80% L2, 50-79% L3, 20-49% L4, <20% L5); canaries (`cs_coord_convert`, `fe_i18n`,
  `fe_bash_package`) keep L2. **Rank models on mean partial credit** (pass counts move ±2 between run conditions); the diag sets
  are a floor check, not a ranking.
- Most failures are compile errors (C# 11 features, missing usings, invented APIs): a compile-and-test loop matters more than the
  model. `build_errors` on each record counts them, flagging Unity-rule ones.
#### Other engines under evaluation (not benchmarked)

- **bj-engine** (`~/GIT/bj-engine`, separate repo): native Linux/Windows clients for the same three.js + Node `ws` games,
  in **Rust on Bevy 0.19** (0.20 since 2026-11-12; Rust tasks since 2026-11-14: "Rust task group" above), built for the high graphics tier (shadows, bloom, lighting) on RTX cards; Boombrawl M0–M5 done
  as of 2026-10-21. The user is evaluating it next to fastengine for lighting/shadow builds. **Rust tasks: the `rust` group since 2026-11-14** (the user decided 2026-10-22 to wait; built after the bj-engine ally's incident list). Their observation: work in that engine seems to need frontier models
  (Claude Opus, Fable), which fits the GL results here (0/10 on every hard `fastengine_gl` task). Read-only from this repo.
- **Since 2026-10-26 the bj-engine coding ally also uses the local lane** (llm-service-provider, gpt-oss:120b) as a helper for
  contained Rust work; the message it got keeps shaders, render pipeline and ECS architecture with the ally (untested in Rust).
- **Decisions 2026-10-22 (user):** the `fastengine_gl` tasks stay as they are (no hints for the shared misses), and the GL
  results are not reported to fastengine's ally (model errors, nothing for fastengine to fix).

#### Hosted models (OpenRouter, `--backend openrouter`, added 2026-12-06)

Mid-range open-weight models too big for this rig (Kimi K2.x, GLM-4.7/5.1, DeepSeek-V4-Pro, MiniMax-M3), run on the same
tasks through OpenRouter for a reference above the local models. The user funds the account ($25 on 2026-12-06); real runs
send task content (incl. game and fastengine excerpts) to third-party hosts, so each run needs the user's go-ahead. Pin hosts
with `--or-provider` (`./or-models.sh --endpoints <id>` shows each host's quantization: Kimi K2.6 is int4/fp4 on most, GLM-5.1
fp8); records keep `backend_notes.provider` and `cost_usd`. Speed is not comparable (no decode timing, shared hosts); wall
time includes queueing.

- **GLM-4.7 smoke (`output/or-smoke.json`, reasoning on, 8k budget, DeepInfra): spot 8/10 for $0.10**, 49.6k reasoning tokens;
  passes python_hashmap, node_csv_parser, expr_eval, node_para_core; csv_nordic_property and node_paratrooper ran out of the
  8k budget while reasoning (NO_BLOCKS), so hosted reasoning models need `--num-predict 24000`.
- **or-cmp1** (from 2026-12-06 04:10): Kimi K2.6, GLM-5.1, DeepSeek-V4-Pro on spot + gamedev + fastengine, reasoning on
  (the model file's `thinking`), 24k budget, hosts DeepInfra then Chutes, no fallback. **Hosted answers are slow: Kimi K2.6
  averaged ~11 min per task** (long reasoning at host speed), so one model's 59 tasks take ~11 h; the models now run as parallel
  processes (`--checkpoint-dir output/ckpt-<run>`), which is safe for hosted runs (no local GPU). Spend: ~$0.09 per task for Kimi.
- **Results (2026-12-06/07; reasoning on; answers that ran out of 24k re-run at 48k and merged; credit-refused requests left
  out; `output/or-*.json`):**

  | Model (host, quant) | Spot | Gamedev 28 | New four | Fastengine 16 | Rust | GL | Image 16 | Cost |
  |---|---|---|---|---|---|---|---|---|
  | DeepSeek-V4-Pro (DeepInfra, fp8) | 10/10 | 0.81 (22) | 0.98 | 0.78 (11) | 0.89 (8) | **0.71 (5/9)** | 0/16 (14 past 48k) | $12.71 |
  | GLM-5.1 (Chutes, fp8) | 9/10 | 0.79 (21) | 0.75 | **0.91 (13)** | 0.86 (8) | 0.56 (4/9) | 0/16 (24k; 48k re-run unpaid) | $9.47 |
  | Kimi K2.6 (DeepInfra/Chutes, fp4/int4) | 9/10 | 0.62 (16) | 0.75 | 0.52 (6) | 0.30 (3) | 0.34 (2/9) | 0/15 (24k) | $14.11 |
  | DeepSeek-V4-Pro, repeat at 48k (2026-12-07) | — | 0.74 (19) | 0.98 | 0.72 (7) | 0.89 (8) | — | — | $4.13 |
  | GLM-5.1, repeat at 48k | — | 0.70 (19) | 0.75 | 0.84 (12) | 0.86 (8) | — | — | $3.3 |
  | **Means of two runs** | | **DeepSeek 0.77, GLM-5.1 0.75** | | **GLM-5.1 0.87, DeepSeek 0.75** | DeepSeek 0.89, GLM-5.1 0.86 | | | |
  | **Kimi K2.7-code** (CoreWeave, int4; 48k, 2026-12-07) | — | 0.78 (21) | 0.97 | 0.68 (10) | — | — | — | $3.11 |
  | MiniMax-M3 (DeepInfra/Parasail, fp8; 48k) | — | 0.56 (14) | 0.70 | 0.51 (6) | 0.74 (7) | — | — | $1.86 |
  | GLM-4.7 (DeepInfra, fp4; 48k from the start) | 8/10 (8k) | 0.45 (11) | 0.72 | 0.51 (6) | 0.56 (5) | — | — | $3.06 |
  | **Mistral 5 Nano** (= NemoChonk-Nano-95B-A7B; host Mistral; 48k, reasoning on; t141, 2026-12-21) | 9/10 | **0.92 (25)** | 1.00 | **0.94 (15)** | **0.90 (9)** | — | — | **$0.21** |
  | *Qwen4-35B-A3B, Strata, reasoning 32k, one 4090* | 10/10 | 0.88 (4 runs) | — | 0.70 (4 runs) | 0.77 (2 runs) | 4-5/9 | 0.70 (9/16) | local |

  **GLM-5.1's fastengine 0.91 and DeepSeek's GL 5/9 are the best scores of any model on those sets**; Qwen4 on Strata stays
  ahead on gamedev and image code. Out-of-budget answers are the hosted models' weak point: 20-46 per model even after the 48k
  re-run (GLM-4.7 46 of 59 at 48k), and the image tasks (long Three.js/Blender files) run past 48k almost always. **Hosted
  answers are not repeatable**: the accidental second GLM-5.1 / DeepSeek pass (or-cmp1.json) gave 0 of 59 identical answers,
  10-15 pass flips, gamedev ±0.06 — read single hosted runs within that. First $40 spent by 2026-12-07 02:17 (the
  HTTP 402 records are in `output/stale/`); a second $25 (user, 2026-12-07) went only on comparisons with Qwen4: the GLM-5.1 /
  DeepSeek repeats, MiniMax-M3, Rust repeats and Kimi K2.7-code (~$11; ~$14 left, no hosted runs planned). The 48k image re-runs
  for GLM-5.1 and Kimi were skipped on purpose: image answers ran past 48k for every hosted model.

#### What NOT to do

- Don't implement multi-turn autonomous "agent loops" in v1.
- Don't auto-install dependencies or mutate the user's environment.
- Don't rely on network services beyond Ollama and package restores already required by tasks.
- Don't use `shell=True` in subprocess calls.
- Don't add a `prompting.py` — prompt building lives in `tasks.py`.
