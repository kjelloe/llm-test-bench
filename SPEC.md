### Product Spec: Local LLM Benchmark Harness

> **⚠ Title/intro updated 2026-09-17** — this doc originally framed the whole project around
> Ollama; the harness has since grown two more backends (`llama-server` — now the default/
> primary choice for serious runs, 2-4× faster than Ollama; `vllm` — for AWQ/GPTQ/FP8/GGUF-
> plugin formats) via `--backend {ollama,llama-server,vllm,mlx,openai-ext,openrouter}`. The body of "Type 1" below was
> already kept current for all three; only this framing paragraph and the title lagged.

#### Problem

We want a repeatable, locally-runnable way to compare locally-served LLMs (via Ollama,
llama-server, or vLLM) across three capability dimensions:

- **Coding** — fix broken code so deterministic tests pass (Node.js, Python, .NET)
- **Reasoning** — read supplied documents and answer structured questions correctly
- **Agent tasks** — use tools to accomplish goals in a real environment (open URL, extract data, produce files)

Each dimension runs as a separate benchmark with its own task suite, scripts, model settings, and history file. Results are not mixed across types.

#### Users

- Developer choosing a "daily driver" or "heavy lifter" local model for coding.
- Researcher or analyst evaluating model document comprehension.
- Engineer assessing agentic capability for automated workflows.

#### Success Metrics (all types)

- Each benchmark runs end-to-end locally with one command.
- Results are reproducible (pinned tasks, deterministic settings).
- Clear pass/fail reporting with failure categorisation.
- Adding a new task takes <30 minutes.

---

### Benchmark Types

| Type | Version | Status | Entry point | Task data |
|---|---|---|---|---|
| Coding | v1 | Implemented | `compare.sh` | `task_data/` |
| Reasoning | v2 | **Implemented — differently than designed below** (see note at start of that section) | `compare.sh --task-group context\|multihop` | `task_data/context_*`, `task_data/multihop_*`, `task_data/distractor_notes` |
| Agent tasks | v3 | Early design only, still not implemented | `compare-agent.sh` | `task_data_agent/` |

---

## Type 1: Coding Benchmark

### Functional Requirements

1) CLI Runner (`bench.py`)
- Entrypoint: `python3 bench.py` (or `./run.sh` which manages the venv).
- Accepts multiple models and runs all tasks for each model.
- Configurable flags:
  - `--models` (required, one or more)
  - `--tasks` (optional subset; default: all built-in)
  - `--backend ollama|llama-server|vllm` (default: `ollama`; env var `BENCH_BACKEND` as fallback; `llama-server` is the de facto default for real benchmark runs — see `CLAUDE.md`)
  - `--model-file PATH` (path to a `models/*.txt` file for GGUF/param lookup; required when `--backend llama-server`; env var `BENCH_MODEL_FILE` as fallback)
  - `--backend mlx` (2026-11-04): `--mlx-url` (env `BENCH_MLX_URL`, required) names an `mlx_lm.server` the harness does not own: it is never started, stopped or asked to load a model (requests name `default_model`); exactly one model per run; `--model-file` optional (`models/*.mlx`: field 2 = served local dir or `-`, params `max_ctx`, `thinking`, `revision`); `--mlx-host-info` (env `BENCH_MLX_HOST_INFO`) = JSON from `mlx-host-info.sh`. Records: no GPU snapshots, `tok_per_s` 0 and `prompt_eval_duration_ms`/`eval_duration_ms` null (no timings from mlx-lm), `backend_notes` = `effective` request settings, `unsupported` controls, `decode_timing: unavailable`, and when they occur `cached_prompt_tokens`, `usage: missing`, `content_from_reasoning`, `reasoning_despite_off`. `hardware.inference_host` = endpoint, `same_machine_as_tests`, `declared_model`/`declared_revision`, `model_listed` (in /v1/models), `server_health`, `host`; `hardware.order_independent` = true only if every reported `cached_prompt_tokens` is 0 (null if none reported). Local VRAM checks (`min_vram_gb`) do not apply; `max_ctx` gates. `run.sh` skips power/clock checks and hwmonitor; `lib/load_check.py` skips its CPU check where there is no `/proc` (macOS). `statistics.sh` describes an MLX file by its inference host (`_inference_view`): gpu column = the chip with "(MLX, unified memory)", VRAM empty, RAM/platform/engine from the Mac.
  - `--backend openai-ext` (2026-11-11): an OpenAI-compatible server on this machine that the harness does not own (Strata engines). `--ext-url` (env `BENCH_EXT_URL`) and `--ext-label "engine version"` (env `BENCH_EXT_LABEL`, recorded as `hardware.server_name` + `llama_server_version`) are required; `--ext-model` (env `BENCH_EXT_MODEL`) when `/v1/models` lists several; exactly one model per run; `--model-file` optional (field 2 `-`, `max_ctx` gates context tasks). Requests are greedy with `chat_template_kwargs.enable_thinking` = `--think`; `tok_per_s` and prefill come only from a llama.cpp-style `timings` object (else 0 and `decode_timing: unavailable`); `hardware.order_independent` from `cached_prompt_tokens` as for MLX; `ext_endpoint`/`ext_served_model` recorded; local GPU snapshots and hwmonitor stay on. `strata-run.sh` wraps it: `<niko-config.json> -- <run.sh args>` (`STRATA_DIR`, `STRATA_ENGINE` for a fork such as edge0) or `--ro99 <strata-server args> -- <run.sh args>`; it refuses when port 8090 (`STRATA_PORT`) already answers, waits up to `STRATA_LOAD_TIMEOUT` s for readiness and stops the server on any exit.
  - `--backend openrouter` (2026-12-06): hosted models through OpenRouter (`--or-url`, default `https://openrouter.ai/api`).
    The key is `OPENROUTER_API_KEY` from the environment or the repo's git-ignored `.env` (never `OPENAI_API_KEY`). Several
    model IDs per run, each resolved at startup with `GET /v1/model/{id}` (routing variants `:nitro`/`:floor`/`:exacto` kept
    verbatim in results; `:batch`, `:online`, `:thinking` rejected; 404 fails). Reasoning goes in the request's `reasoning`
    (`{enabled: --think or the model file's thinking}`, or `--or-reasoning-effort low|medium|high`); `--or-provider JSON` pins
    hosts. Records carry `backend_notes.provider`, `service_tier`, `cost_usd`, `reasoning_tokens`; the hardware record is
    `inference_host.service = openrouter` (catalog context, pricing, reasoning info, pinned endpoints' quantization). 429/502/503
    are retried (2, 8, 30 s). Local GPU checks are skipped, as for mlx. No decode timing (tok/s 0). `or-models.sh` lists the
    catalog and a model's hosts. Models: `models/openrouter.txt`.
  - `--ollama-url` (default: `http://localhost:11434`; ignored when `--backend llama-server`)
  - `--num-ctx` (default: 8192; overridden by `DEFAULT_CTX` env var if set — see §4a)
  - `--temperature` (default: 0.0)
  - `--seed` (default: 1)
  - `--num-predict` (default: 400; compare.sh sets 8000; individual tasks may raise this floor via `Task.min_predict`)
  - `--model-timeout` (default: 300, seconds)
  - `--startup-timeout` (default: 600, seconds; time to wait for llama-server to become ready)
  - `--think` (enable thinking/reasoning mode). **On llama-server it is this flag that turns reasoning on**: without it every request sends `chat_template_kwargs: {enable_thinking: false}`, so Qwen3-family models answer without reasoning even when their `models/*.txt` line says `thinking`; the keyword only picks the system prompt ("After your reasoning, …" when `--think` is also given). Models that reason regardless of that kwarg (gpt-oss, deepseek-r1) still reason. Corrected 2026-10-23; every Qwen3.x llama-server result here so far ran with reasoning off.
    **Templates that ignore `enable_thinking`** (Tencent Hy4-flash reads only `reasoning_effort`, default high) need the setting in the model line: `chat_template_kwargs={"reasoning_effort":"no_think"}` becomes `--chat-template-kwargs`, which llama-server merges into every request (2026-11-19: without it Hy4-flash reasoned at high effort, 5/10; with it 8/10). Check a new model's first answer for plain-text reasoning. Inkling 2 is the same (`"reasoning_effort":"none"`, 2026-11-25).
  - `--warmup` (send a tiny prompt to each model before the benchmark loop to force model load; no-op for llama-server — model is loaded during server startup)
  - `--single-gpu INDEX` (run on a single CUDA device; strips `tensor_split` from model params and sets `CUDA_VISIBLE_DEVICES=INDEX` for the llama-server subprocess; -1 = use all GPUs (default); normally set via `gpu-mode.sh` / `.gpu-mode` rather than directly)
  - `--out` (default: `output/results.json`)
  - `--keep-workdirs` (debug: skip temp dir cleanup)
  - `--list-tasks` (print every task ID sorted by difficulty — `L<n>  id  [group]  description` — and
    exit; no `--models` needed. Use this to find a `TASK_ID` for `--tasks` or `--export-task`.)
  - `--export-task TASK_ID [--export-dir PATH]` (write a shareable, self-contained copy of one task —
    starting files, `TASK.md` with the goal/editable-files/test-command, and `PROMPT.txt` with the exact
    text the harness would send a model — to `PATH` or `./exports/<task_id>/`, then exit without running
    any model; `--models` is not required in this mode. Refuses to write into a non-empty destination.
    Excludes human-only reference solutions, e.g. `node_paratrooper`'s `src/game.reference.js`, from the
    copy. See `lib/tasks.py::export_task`.)
- Prints live progress (`[i/total] model task ... PASS/FAIL wall_s tok/s`).
- Prints a comparison table and failure detail on completion.

2) Shell scripts
- `run.sh`: creates/activates a venv, installs `requirements.txt`, sources `.gpu-mode` (written by `gpu-mode.sh`) if present — in single-GPU mode exports `CUDA_VISIBLE_DEVICES` and appends `--single-gpu INDEX`; in multi-GPU mode (3+ GPUs detected) runs a pre-flight power-limit safety check (`lib/power_check.py`) before launching anything and aborts with remediation guidance if any GPU sits at its hardware power maximum or the configured limits would exceed `MAX_PSU_WATT` (default 1200W) minus `SYSTEM_OVERHEAD_WATT` (default 175W) — `nvidia-smi` power limits reset on every reboot and aren't applied automatically by this repo, see `./powerlimit.sh`; set `SKIP_POWER_CHECK=1` to bypass (added 2026-08-29 after a hard-crash incident during sustained 3-GPU testing, see `hw-upgrade-july-2026.md`); runs `lib/load_check.py` (competing CPU/GPU work; with `--multi-gpu` in multi-GPU mode also unlocked GPU core clocks, since 2026-10-12 — see `docs/gpt-oss-120b-speed-debug-plan.md`; `BENCH_ABORT_ON_BUSY=1` turns warnings into an abort); in multi-GPU mode with unlocked core clocks either prints how to lock them (`BENCH_LOCK_CLOCKS=prompt`, the default) or locks them through `./gpuclock.sh lock` (`--lock-clocks` or `BENCH_LOCK_CLOCKS=auto`; under WSL an elevated PowerShell, so a UAC prompt; `off` skips the check; added 2026-10-14); launches `bench.py` in the background and waits for it (preserving its exit code); auto-starts `hwmonitor/hwmonitor.py --quiet --pid <bench_pid>` in the background so WARN/CRIT appear on stderr while data lines go to `output/hwmonitor-<timestamp>.log`; stops hwmonitor when bench.py exits; pass `--no-hwmonitor` to skip watchdog startup (useful for quick single-task runs) — **but keep it enabled for any sustained/heavy/multi-GPU run or new/experimental model architecture**, since it's the project's actual safety net against thermal/power excursions.
- **Order-independent runs (llama-server; the default since 2026-10-14):** llama-server is started with `--parallel 1` (one slot) unless the model file sets `parallel` itself, and every request sends `cache_prompt: false`. Each answer is then independent of the tasks run before it (llama-server's own defaults, 4 slots on a unified KV cache plus the prompt cache, are not). `BENCH_ORDER_INDEPENDENT=0` restores the server defaults; `BENCH_CACHE_PROMPT=1/0` overrides the cache alone. Results record it as `hardware.order_independent`; records before 2026-10-14 (no key) used the server defaults, so a close-call task can differ from them. vLLM runs are unaffected.
- **Stall watchdog (`bench.py`, llama-server/vLLM backends, 2026-10-12):** while a request is open, if every GPU stays at ≤5% utilisation (≤1% until 2026-10-14; under WSL the display GPU idles at 1-3%) for `BENCH_STALL_ABORT_S` seconds (default 300, 0 disables), bench stops the server, records the task as TOOL_ERROR with `stalled: true` and "STALLED" in `error_detail`, and restarts the server for the next task; `statistics.sh` leaves stalled records out. This caps the cost of the split-model WSL hang at 5 minutes instead of the client timeout.
- **Server crash report (llama-server backend, 2026-10-30):** when a request ends in TOOL_ERROR and the llama-server process has exited on its own, the record gets `server_crash` (exit code plus the last stderr lines, up to 2,000 characters) and the same text is appended to `error_detail` (`LlamaServerManager.crash_report()`). When the connection closed but the server is still running (t38, 2026-11-01), the record gets its last stderr lines instead, headed "still running after the connection dropped". Before this, a mid-request crash left only "Remote end closed connection" (t34, qwen3.8-flash-next-ad).
- `gpu-mode.sh`: lists detected GPUs and toggles/sets single vs. multi-GPU mode. Writes `.gpu-mode` (gitignored) which is sourced by `run.sh`. Usage: `./gpu-mode.sh [show|toggle|single [N]|multi]`. In single-GPU mode, `bench.py` strips `tensor_split` from model params and sets `CUDA_VISIBLE_DEVICES` in the llama-server subprocess environment; `run.sh` also exports `CUDA_VISIBLE_DEVICES` so vLLM and ollama backends inherit it.
- `compare.sh`: reads a model set from `models/<set-name>.txt`; sets `--num-predict 8000 --model-timeout 1200 --startup-timeout 600`; forwards extra args. Default set: `models/default.txt`. Named sets: `./compare.sh extended`, `./compare.sh full`. Prints HF repo names next to each model in the run header. Inherits GPU mode from `run.sh`.
- `configure.sh`: prints current env variable state with per-variable set instructions — covers `OLLAMA_URL`, `LLAMA_SERVER_BIN` (auto-detects from PATH), `LLAMA_MODELS_DIR` (shows GGUF count), `BENCH_BACKEND`, `HF_TOKEN` (masked), `LLAMA_SRC_DIR`. Green ✓ for set, yellow ~ for unset, red ✗ for invalid path. Interactive wizard (Steps 1–7) collects values and prints a ready-to-paste `export` block. **Step 7** (llama-server only): invokes `lib/optimize_models.py` to suggest hardware-aware params for each GGUF model; also detects VRAM tier and suggests a `DEFAULT_CTX` value for the export block. Adjusts suggestions automatically when hardware changes (e.g. upgrading from 1×16 GB to 2×24 GB will suggest removing `n_cpu_moe` from models that now fit fully in VRAM and adding `split_mode=row`, `tensor_split`, and hardware-tiered `batch_size`/`ubatch_size`).
- `statistics.sh`: aggregates all `output/*.json` result files into a flat dataset. Wraps `statistics.py`. Supports `--format {json,csv,markdown}`, `--out PATH`, `--detail` (one row per task instead of per model), and positional file arguments. Also routes `--estimate-vram` to `lib/estimate_vram.py` (VRAM scalability table with `--anchor-vram`, `--ctx`, `--verbose`) and `--export`/`--import` to `lib/export.py` (cross-hardware result sharing: export bundles `output/*.json` with a persistent per-machine instance ID and GPU slug; import extracts runs into `output/` with `results-import-<gpu_slug>-<instance_id>-<file>.json` naming so same-GPU friends coexist and re-imports from the same instance update in-place).
- `install.sh`: interactive installer; checks each dependency (Python, pytest, Node.js 20+, .NET 8, Ollama, models) and offers to install anything missing. Platform-aware: supports apt, dnf, pacman, brew.
- `preflight.sh`: checks all dependencies before a run (GPU, Ollama, models from `models/default.txt`, Python, Node, .NET).
- `fetch.sh`: pulls models by set name (`default`, `extended`), set file path, or bare model name.

2b) Hardware watchdog (`hwmonitor/hwmonitor.py`)
- Standalone script launched automatically by `run.sh` in `--quiet` mode.
- Polls `nvidia-smi` (GPU temp/power/VRAM/util), `/sys/class/thermal` (CPU temp), `/proc/meminfo` (RAM) every `--interval` seconds (default: 2).
- Threshold state machine: emits WARN/CRIT only on state transition (OK→WARN, WARN→CRIT, etc.) — no repeated noise while condition persists.
- On first CRIT: sends `SIGINT` to `--pid` (bench.py); waits `--abort-timeout` seconds (default: 3); sends `SIGTERM` if still alive. Each PID is signalled at most once.
- GPU junction/hotspot temp probed at startup via `nvidia-smi --query-gpu=temperature.gpu.hotspot`; if driver too old, falls back to core temp with a startup notice.
- Output streams: `--quiet` routes data lines to log file only; WARN/CRIT/OK go to stderr; startup header to stderr. Without `--quiet`, all output goes to stdout.
- Log written to `output/hwmonitor-<timestamp>.log` (path overridable with `--log`).
- Default thresholds: GPU core 85°C WARN / 95°C CRIT; GPU junction 90°C WARN / 100°C CRIT; CPU 85°C WARN / 95°C CRIT; GPU power ≥98% of limit WARN; RAM ≥90% WARN.
- CPU temp returns `N/A` on WSL2 (no kernel sensor access).
- See `hwmonitor/SPEC.md` for full CLI reference and threshold table.

3) Task Suite (`tasks.py` + `task_data/`)
- Built-in tasks (214 total, difficulty L1–L6; 39 run by default; the 32 `gamedev`, 21 `gamedev_diag`, 17 `fastengine` and 18 `fastengine_diag`, 9 `fastengine_gl`, 10 `rust`, 8 `img2three`, 4 `img2three_viasvg` and 8 `img2three_bpy` tasks, and the 24 `ctxcode` and 24 `ctxcode_hard` tasks, are opt-in):

  **fastengine tasks (17, opt-in, 2026-10-12/16) — `--task-group fastengine`:** C# for the second build engine
  (fastengine: plain .NET 10 on Raylib-cs, a three.js-shaped scene graph, a canvas/CSS HUD), from its
  `specs/llm_evaluation_tasks.md`; net10.0 with the latest C#, no Unity shim. `fe_three_geometry` (L5, three's
  geometries vertex for vertex, fixtures from three 0.165 itself), `fe_ttf_metrics` (L4, TTF tables read
  directly), `fe_solo_server` (L5, the bundled Node server's lifecycle), `fe_css_color` (L4, CSS Color 4), `fe_view_math` (L5,
  letterbox fit, mouse mapping, zoom steps, CSS easing), `fe_socket_urls` (L3, socket URL query and the protocol-refusal
  page), `fe_flex_wrap` (L3, CSS flex-wrap against Chromium's layout), `fe_bash_package` (L2, bash: pipefail inside
  `$(...)` and a comma target list), `fe_render_order` (L5, three r162's draw order: render lists and
  sort keys, sprites, lines, points, multi-material meshes), `fe_object3d` (L5, three's world matrices and lookAt), `fe_ico_writer` (L4, PNG + ICO without an image
  library, found again inside an exe), `fe_i18n` (L2, the browser's i18n.js), `fe_session_rules` (L4, stop rules, seat tokens per
  server, stall metric), `fe_output_color` (L4, three's tone mapping, sRGB and fog, graded against pixels three rendered in
  Chromium), `fe_bash_stamp` (L2, build version with -dirty), `fe_bash_job` (L3, a build job's lane folder and unchecked steps), `fe_test_css_color` (L5, 2026-10-16: the model writes the tests for fastengine's CSS colour parser; a hidden grader counts how many of 13 faulty versions they catch, like `cs_test_movement`). Fixtures come from the real code
  wherever possible (three r162 under Node or rendered in Chromium, the game's i18n.js). The tasks target net10.0, as
  fastengine itself does since 2026-10-14.
  **fastengine diagnosis (18, opt-in) — `--task-group fastengine_diag`:** `fdiag_*`, same format as
  `gamedev_diag`. Details: `docs/claude/task-groups.md` "fastengine task group".

  **Levels of the gamedev and fastengine tasks were re-set on 2026-10-14 from the leaders' pass rate** (≥80% L2, 50-79% L3,
  20-49% L4, <20% L5); three canaries keep L2 although nobody passes them: `cs_coord_convert`, `fe_i18n`, `fe_bash_package`.
  `tests/test_task_levels_doc.py` keeps the levels written here and in the task tables of `docs/claude/task-groups.md` equal to `lib/tasks.py`.

  **Rust tasks (10, opt-in, 2026-11-14) — `--task-group rust`:** from bj-engine (the fleet's Rust/Bevy native clients) and
  the incidents its coding ally reported. Each task is a small standard-library-only crate graded by `cargo test --offline --
  --test-threads=1` (`requires` cargo); partial credit from cargo's `test <name> ... ok|FAILED` lines, rustc's `error[Exxxx]`
  counted in `build_errors`. Fixtures are the games' captured data, the game's JS run under Node, or Chromium's own Web Audio
  render; only fixture data and the task's own Rust ship (no game JS except the movement files `cs_port_movement` already
  carries). `rs_tick_coalesce` L3 (one input tick per frame on the browser's grid), `rs_fixed_movement` L5 (JS `Math.floor`
  and `>>> 0` semantics in a bit-exact port), `rs_burst_drain` L5 (newest view, every snapshot's events), `rs_demultiply` L5
  (a 2× faster, byte-identical alpha conversion), `rs_bayer` L2 (floor task), `rs_audio_ramps` L5 (Web Audio ramps against
  Chromium), `rs_net_session` L5 (reconnect policy), `rs_ecs_frame` L3 (three Bevy traps on a small ECS shim); wave 2: `rs_pick_sea` L5 (three's Raycaster onto the sea,
  captured picks), `rs_wgsl_lambert` L4 (a WGSL Lambert shader rendered by wgpu 30 on Vulkan/lavapipe against three r162's
  formulas; wgpu builds offline in the work dir, ~15-60 s per run).

  **img2three tasks (8, opt-in, 2026-11-29) — `--task-group img2three`:** a procedural Three.js model (`src/createModel.ts`,
  `createModel(): THREE.Object3D`, +Y up, front +Z) of a game-asset drawing (well, market stall, lamp post) or of a Spitfire
  photo. Vision variants (`i2t_well` L3, `i2t_stall` L3, `i2t_lamp_post` L3, `i2t_spitfire` L5) send the image as an image
  part (`Task.images`; a model without vision is SKIPPED_ENV); `_spec` variants (`i2t_well_spec` L3, `i2t_stall_spec` L3,
  `i2t_lamp_post_spec` L3, `i2t_spitfire_spec` L5) give the drawing's SVG source or a dimensioned spec instead. Graded by
  `task_data/_shared/ThreeScorer/score.mjs` (headless Chromium): flat-colour orthographic views against the reference (the SVG;
  Claude's Spitfire build), soft silhouette IoU and CIEDE2000 colour in tiers, a depth check and tsc. References are not in
  git: `setup-img2three.sh` (`Task.needs_files` → SKIPPED_ENV until run). Tier 2, outside the bench loop: `i2t-agent.sh` runs
  the img2threejs skill through Claude Code on a local vision model and scores its final build the same way. Design:
  `docs/img2threejs-test-plan.md`. **`img2three_viasvg` (4, 2026-12-01):** the same subjects built from an SVG that Unlimited-SVG
  traced from the picture (`i2t-svg-stage.sh`), `i2t_<s>_viasvg` (levels as the `_spec` tasks). **`img2three_bpy` (8,
  2026-12-01):** the model writes `model.py` (a `build()` with Blender's Python API; `docs/bpy-api.txt`, generated from Blender
  5.3 by `_shared/BpyApi/make_api.py`), `tools/run_blender.py` exports glTF, the scorer loads it (`--glb`); `i2t_<s>_spec_bpy`
  and `i2t_<s>_viasvg_bpy`; `requires` blender (BLENDER, default `~/opt/blender/blender`).

  **fastengine GL tasks (9, opt-in, 2026-10-17/21) — `--task-group fastengine_gl`:** tasks that need an OpenGL context. Their
  test command runs pytest under `xvfb-run` with `LIBGL_ALWAYS_SOFTWARE=1` (Mesa's llvmpipe, OpenGL 4.5 core); each task
  has a `tools/SceneRunner` console program (Raylib-cs 8.1.0, .NET 10) that draws the test scenes through the model's code
  and saves PNGs, which the pytest file probes (GL contexts are thread-bound, so not inside xunit). Since 2026-10-21 each also gets
  `docs/raylib-cs-api.txt`, a Raylib-cs 8.1.0 API excerpt generated by reflection (`task_data/_shared/RaylibApi`). `requires=("xvfb-run",
  "dotnet")` → `SKIPPED_ENV` on a box without them; `preflight.sh` checks the stack. Tasks: `fe_gl_screenshot` (L5, A02:
  2x render, box filter, upright PNG, single-colour check), `fe_gl_canvas_fill` (L4, A05: clockwise fills culled by rlgl's
  batch), `fe_gl_premultiplied` (L5, B13/B14: a HUD canvas composited like a browser composites a canvas),
  `fe_gl_mirror_target` (L4, B09: a mirror's target pass linear and untoned), `fe_gl_shader_port` (L5, B07: a browser three.js ShaderMaterial under GLSL 330; CarrierDominion's real ocean and sun-beam shaders; fixtures rendered with fastengine's own port under the same llvmpipe), `fe_gl_lambert` (L5, B03: MeshLambertMaterial with physical light units, pixels computed analytically from three's formulas), `fe_gl_shadow` (L5, B10: a directional light's PCFShadowMap), `fe_gl_instanced` (L5, B15: InstancedBufferGeometry, CarrierDominion's rain shader, past raylib's 16-bit indices), `fe_gl_nested` (L5, B16: a mirror's pass from an onBeforeRender hook mid-frame with a hand-set projection). B10/B15/B16 compare with fixtures rendered by fastengine's own code under the same llvmpipe. Levels of the first five set 2026-10-21 from ten models' pass rates; the last four L5 since t25 (2026-10-22: 0/10 each; shared miss on fe_gl_shadow: `projection * view` in System.Numerics).

  **Game-dev tasks (32, opt-in) — select with `--task-group gamedev`:** Unity-client C# (built at
  netstandard2.1 + C# 9 against a minimal UnityEngine shim, tested with xunit via `dotnet test`),
  Node.js authoritative-server logic (`node --test`) and build-pipeline bash scripts (driven by pytest),
  from the user's multiplayer games and the Unity builder's task list. Not in a
  default all-tasks run, so they don't change the 39-task totals or Skill levels until validated. Tasks:
  `cs_coord_convert` (L2), `cs_coord_bam` (L3), `cs_main_thread_dispatch` (L4), `cs_protocol_codec` (L4), `cs_snapshot_interp`
  (L4), `node_room_authority` (L4), `node_seat_reconnect` (L3), `cs_predict_reconcile` (L2),
  `crossplay_statehash_parity` (L5); second wave (2026-10-09): `cs_port_movement` (L3), `cs_port_heightmap`
  (L4), `cs_port_webaudio` (L2), `cs_tick_interp` (L5), `cs_ws_abort_reconnect` (L2), `cs_reconnect_policy`
  (L3), `cs_ws_client` (L4), `cs_primitive_compose` (L5), `cs_input_last_pressed` (L2), `cs_mesh_winding`
  (L3), `cs_light_port` (L2), `bash_accept_matrix` (L2), `bash_timeout_kill` (L4), `bash_kill_by_port` (L2); third wave (2026-10-09, chosen to
  separate models): `cs_port_qr` (L5), `cs_port_helm` (L4), `cs_snapshot_coalesce` (L3), `crossplay_ws_roundtrip` (L5);
  2026-10-12: `cs_fake_null` (L5, Unity object lifetime, with its own extended shim); fourth wave (2026-10-16, levels
  from the first nine models' results): `cs_fixed_timestep` (L2, a floor task, a 20 Hz tick off Unity's frame loop: no drift, capped
  hitches, pause), `cs_interp_alloc_free` (L3, zero-allocation port of boombrawl's interpolator, fixtures from the real JS,
  allocation measured with `GC.GetAllocatedBytesForCurrentThread`), `cs_css_alpha_linear` (L5, F11: CSS rgba() panels in a
  Linear Unity project, fixtures are Chromium's pixels), `cs_test_movement` (L5, H02/H03: **the model writes the tests**;
  a hidden pytest grader, `grade.reference.d/`, requires them to pass on the real code and counts how many of 12 hidden
  faulty versions of Movement.cs they catch — the "mutation-killing" grading mode, built from the existing test command
  and partial-credit parser, no harness change).

  **Game-dev diagnosis (21, opt-in; 4 harder ones added 2026-10-12) — `--task-group gamedev_diag`:** one multiple-choice question per
  task (`diag_*`, L1–L5); the model writes the letter of the best answer to `answers/<id>.txt`, graded
  against a salted hash. Rules, sources and traps for both groups: `docs/claude/task-groups.md` "Game-dev task group".

  **Web tasks (4) — select with `--task-group web`:**
  - `python_config_loader` (L2) — `load_config()` in `config.py` reads five environment variables with typed defaults; bugs: no whitespace-stripping on values (causing `int()` errors), and empty-string env values don't fall back to defaults. Fix so `APP_PORT='  9000  '` and `APP_NAME=''` behave correctly. `pytest`
  - `bash_preflight` (L2) — `preflight.sh` checks required commands and env vars; bugs: always prints `OK` and always exits 0 even when checks fail. Fix so exit code is 1 and `OK` is not printed on failure. `pytest` (subprocess).
  - `node_express_validation` (L3) — Express `POST /items` route has four bugs: returns 200 instead of 201, accepts non-numeric prices, accepts negative/zero prices, and accepts whitespace-only names. `setup_cmd: npm install --prefer-offline`. `node --test` with `supertest`.
  - `python_fastapi_endpoint` (L3) — FastAPI products API has three bugs: `POST /products` returns 200 instead of 201, `GET /products/{id}` returns 500 for missing IDs instead of 404, and no validation prevents zero/negative prices or blank names. `setup_cmd: pip install fastapi httpx`. `pytest` with `fastapi.testclient.TestClient`.

  **Data tasks (1):**
  - `csv_nordic_property` (L3) — 5 000-row Norwegian residential property dataset (SSB 06726); Nordic CSV (`;`-separated, UTF-8, `..` = missing value), 103 columns (region + 3 metrics × 34 years 1992–2025). Model implements `solution.py` from a skeleton: `answer_questions()` returns 10 scalar answers written to `answers.txt`; `transform()` selects bottom-25% and top-25% of regions by 2023 total purchase sum, outputs a 7-column Nordic CSV (`output.csv`) with only the 1992 and 2022 year-columns, sorted ascending. `num_ctx=16384` (prompt alone is ~6 400 tokens; the 8192 default left only ~1 700 tokens for generation — models started BEGIN_FILE but were cut off before END_FILE); `min_predict=12000` (thinking models exhaust 8000 mid-output; all 6 models still failed at 8000); `model_timeout=600` (cold-start + 12000-token generation exceeds run.sh's 300s default). Known: llama4-scout:17b TOOL_ERROR timeout at 600s (3.3 tok/s ≈ 2000 max tokens, insufficient for full solution). **Cross-GPU floating-point sensitivity (noctrex-qwen3.6:35b, CONFIRMED 2026-09-26):** part of a broader sweep confirming this benchmark's GPU-split sensitivity generalizes beyond `node_paratrooper`/`python_hashmap` — this model reliably FAILS this task on single-GPU (3/3) and reliably PASSES it at 2×24 GB `tensor_split=1|1` (3/3), the helping direction. Same underlying mechanism as `python_hashmap`'s entry above; see that entry and `CLAUDE.md` for the full cross-model sweep detail. **This flip is file-specific, not architecture-wide (CONFIRMED 2026-09-26):** the unsloth `Qwen3.6-35B-A3B-UD-Q4_K_M` build of the same base architecture does NOT show the same flip (FAIL/FAIL, stable on both single-GPU and 2×24 GB) — the boundary-proneness belongs to noctrex's specific MXFP4 file, not to "Qwen3.6-A3B running this task" in general. **`ornith:1.0-35b`'s own single-GPU anomaly on this task (2026-09-25, one FAIL in an otherwise-clean spot check) is UNRELATED and CLOSED** — ruled out both GPU-split sensitivity (3/3 PASS both configs) and session/request-history state (the exact original 4-task prefix replayed 3/3 PASS); the task has passed 9/9 times since that one original failure with no reproducible trigger found. `pytest`

  **Coding tasks (18):**
  - `python_safe_div` (L1) — `calc.safe_div` must raise `ValueError` on zero divisor; `pytest`
  - `dotnet_sas` (L1) — Azure SAS expiry is 10 min in the past; fix to 60 min future; `xUnit`
  - `node_slugify` (L2) — ESM `src/slug.js`; fix punctuation stripping + hyphen collapsing; `node --test`. Known: devstral-small-2 fails this task despite passing all L3–L5 tasks — uses `[^\w]+→'-'` which replaces apostrophes with a hyphen instead of silently removing them ("it's"→"it-s" not "its"); 5/6 subtests pass. codestral:22b passes (same Mistral family, different behaviour).
  - `python_lru_cache` (L2) — `LRUCache.get()` must promote accessed node to MRU position; `pytest`
  - `python_multifile_rename` (L2) — `price_cents` renamed to `price` in `product.py`; fix two dependent files; model must output two `BEGIN_FILE` blocks; `pytest`
  - `node_csv_parser` (L3) — ESM `src/csv.js`; naive comma-split must handle quoted fields with embedded commas and escaped quotes; `node --test`
  - `python_lfu_cache` (L3) — `LFUCache._promote()` must update `min_freq` when a frequency bucket empties; `pytest`
  - `python_minheap` (L3) — `MinHeap._sift_down()` checks left child only; add missing right-child comparison so smallest of current/left/right is always chosen; `pytest`
  - `node_memoize_bug` (L3) — `memoize()` key uses only `String(args[0])`; must use `JSON.stringify(args)` to avoid stale cache on multi-arg calls; `node --test`
  - `python_ledger_bug` (L4) — `Ledger.transfer()` credits the destination before checking the source balance; a failed transfer corrupts the destination; fix by reordering check → debit → credit → log; `pytest`
  - `python_expr_eval` (L4) — `Parser.expr()` loops on `*`/`/` and `Parser.term()` loops on `+`/`-`, inverting arithmetic precedence; fix by swapping the operator sets so `expr` handles `+`/`-` and `term` handles `*`/`/`; `pytest`. `num_ctx=32768` (prompt ~1.1k tokens; thinking models need ~24k generation headroom). `min_predict=24000` (raised from 16000 after qwen3.5:35b exhausted 16k reasoning tokens). Known: deepseek-r1:32b enters a reasoning spiral ("code is correct. But...") and exhausts the full 24k token budget without emitting code — structural capability gap, not fixable with more tokens.
  - `python_tokenizer` (L4) — character-by-character state machine tokeniser; `ESCAPE` state transitions back to `INIT` instead of `STRING`, so characters after any escape sequence leak out of the string as `WORD`/`UNKNOWN` tokens; fix is one word: `INIT` → `STRING`. Discriminator: qwen2.5-coder:14b changes the buffer accumulation line too (wrong fix); gemma4:26b produces NO_BLOCKS TRUNCATED (verbose preamble exhausts 4800-token budget before code). `min_predict=12000` (thinking models need extended budget for reasoning + full-file output). `pytest`
  - `python_dijkstra` (L5) — `dijkstra()` marks nodes visited when enqueued instead of dequeued; shorter paths discovered later are silently ignored; fix by moving `seen.add()` to the dequeue point; `pytest`
  - `python_hashmap` (L5) — `HashMap.delete()` clears slots directly instead of writing a tombstone; breaks linear-probe chains causing `get()` to miss keys inserted after a colliding deletion; `pytest`. Known: qwen3.5:35b (bartowski GGUF) passes with `enable_thinking:false` (llama-server always sends this now); previously failed with unlimited thinking (all 24k tokens consumed by reasoning). qwen3.5:35b at 8000 num_predict fails `test_delete_two_chain_members_tail_still_reachable`: subscripts tombstone slot without `is not _TOMBSTONE` guard, causing `TypeError`. **KV precision (qwen3.6:27b and qwen3.8:27b):** with q8_0 KV the model omits `_EMPTY = None` from module-level definitions — use `cache_type_k=f16,cache_type_v=f16` for these two models. This is NOT a general 27B issue: qwen3.5:27b passes with q8_0 KV (confirmed 2026-06-27); devstral-small-2 (dense 24B) also passes with q8_0 KV (CONFIRMED 2026-08-14) — confirms the f16 KV requirement is specific to the qwen3.6:27b/qwen3.8:27b lineage, not a general sub-30B rule. qwen3.8:27b (Gated DeltaNet hybrid, CONFIRMED 2026-08-15) inherits the same precision boundary despite its different architecture — the module-level `_EMPTY` omission occurs identically with q8_0 KV. **Capability gap:** deepseek-r1:32b, qwen3-30b:2507, qwen3-coder:30b-mxfp4, glm4.7-flash, noctrex-qwen3-coder:30b, qwen2.5-r1:32b, quest:35b (llama-server 10094 kq-mask regression; was PASS with ollama 2026-06-24) all TESTS_STILL_FAIL — wrong tombstone logic regardless of quantization or KV format. Not a budget or precision issue; the probe chain is missing a `is not _TOMBSTONE` guard or similar logic error. Confirmed capability gap in these architectures. **Cross-GPU floating-point sensitivity (ornith:1.0-35b, CONFIRMED 2026-09-26):** a new class of instability distinct from all of the above — this task can flip between single-GPU and tensor_split runs on the *same* model, quant, and KV format, with no config change at all. ornith:1.0-35b (Q4_K_M) reliably FAILS this task on single-GPU (3/3) and reliably PASSES it at 2×24 GB tensor_split=1|1 (3/3) — the opposite direction from `node_paratrooper`'s usual single-GPU-PASS/multi-GPU-FAIL pattern (see that task's entry below), but the same underlying mechanism: cross-GPU floating-point reduction-order non-determinism flipping a close greedy-decoding token choice. Confirms this benchmark's cross-GPU sensitivity is not a one-directional "multi-GPU hurts" effect — it can just as easily flip a borderline capability failure into a pass. `quest:35b` ALSO shows this task GPU-split-sensitive, but in the opposite (hurts) direction — 3/3 PASS single-GPU, 3/3 FAIL at 2×24 GB (CONFIRMED 2026-09-26) — confirming direction is per-model, not a property of this task. A round-2 sweep (`qwen3.8-27b-gsqrco-iq3xxs`, plus stable controls `qwen2.5-coder:32b-q4`/`glm4.7-flash`) found no further flips on this task — the combined hit rate across all tested pairs on this benchmark's borderline model+task candidates is ~25% (2 of 8), not universal. **Round 3 (CONFIRMED 2026-10-04): `quest:35b`'s FAIL also holds at an explicit 3×24 GB `tensor_split=1|1|1` split (3/3), matching the 2-way result — not a third, split-arity-specific behavior.** This closed the cross-GPU sensitivity investigation (no further rounds planned). See `CLAUDE.md`'s ornith:1.0-35b section and `memory/project_benchmark_findings.md` for the full repeat-verification detail.
  - `node_debounce` (L3) — ESM `src/debounce.js`; broken debounce implementation does not coalesce rapid successive calls; fix so `fn` is invoked only after `delay` ms of silence; `node --test`; `min_predict=8000` (thinking models exhaust 400-token default in reasoning)
  - `python_merge_intervals` (L4) — `merge_intervals()` returns wrong results on certain overlapping inputs; fix so intervals are sorted and merged into a minimal non-overlapping list; `pytest`; `min_predict=8000`
  - `awk_csv_stats` (L3) — `stats.awk` reads `sales.csv` and should print per-region totals in `region: total` format (two decimal places); output is incorrect; fix `stats.awk`; `pytest` wrapper; `min_predict=8000`
  - `java_word_freq` (L3) — `WordFreq.topK(int k)` returns the wrong words; fix `WordFreq.java` so the k most frequent words are returned in descending order; JUnit via `pytest` wrapper; `min_predict=8000`

  **L6 stepped game-implementation tasks (4 + 1 full):**
  - `node_para_core` (L3, step 1/4) — implement `Game` constructor, `processInput()`, `tick()`, `isOver()`, `getResult()`, `getState()` for a headless Paratrooper arcade game; seeded mulberry32 RNG; 7 tests; `node --test`. `min_predict=4000`
  - `node_para_turret` (L4, step 2/4) — steps 1-reference provided; implement `_processInput()` (turret rotation) and `_updateProjectiles()` (physics: `rad=(180-angleDeg)*π/180; dx=cos(rad)*speed; dy=-sin(rad)*speed`); 17 cumulative tests; `min_predict=6000`. Stub header instructs model to output the complete file including `DEFAULTS` and `mulberry32` (qwen3-coder:30b dropped the preamble on first run, producing `ReferenceError: DEFAULTS is not defined`).
  - `node_para_entities` (L5, step 3/4) — steps 1-2 reference provided; implement `_spawnHelicopters()`, `_updateHelicopters()`, `_updateParatroopers()` (chute/freefall/landed states), `_checkLoseConditions()`; 29 cumulative tests; `min_predict=10000`. Known: real difficulty wall in the coding5 set — only qwen3.5:35b passes among those 5 models (2026-05-19). In the default 7-model set (2026-05-22), gpt-oss:20b and qwen2.5-coder:14b also pass; qwen3-coder:30b fails despite 15/15 on coding. gemma4:26b NO_BLOCKS: verbose preamble + reference steps 1-2 in prompt exhaust budget before END_FILE. **Context dependency:** default ctx=8192 often produces NO_BLOCKS (step-3 prompt is ~5–7k tokens, leaving <1k for output); requires `--num-ctx 32768` or 2×24 GB for reliable PASS. Exception: qwen3.8:27b (Gated DeltaNet hybrid, only 16/64 layers accumulate KV) passes at DEFAULT ctx=8192 — the tiny KV footprint leaves enough room without needing the larger window. **Architecture-specific gap (CONFIRMED 2026-08-13):** ALL Qwen3.5 A3B MoE models fail at any context size (TESTS_STILL_FAIL at ctx=32768 confirmed for qwen3.5:35b, qwen3-30b:2507, qwen3-coder:30b-1m — genuine capability gap in A3B MoE sparse activation, not context). Dense models (qwen3.5:27b, qwen3.5-122b:a10b, gpt-oss:120b, qwen3.8:27b) and all Qwen3.6 variants pass. L6 stepped-chain completers — all 4 steps (core/turret/entities/combat), not to be confused with the L6-full from-scratch task below (CONFIRMED 2026-08-13/15): gpt-oss:120b, qwen3.5-122b:a10b, laguna-s-2.1:118b-iq4 (3×24 GB); noctrex-qwen3.6:35b, qwen3.6:35b-A3B, qwopus3.6:35b, gemma4:26b-qat, gemma4:31b-qat, qwen3.6:27b, qwen3.5:27b, quest:35b (2×24 GB, --num-ctx 32768); glm4.7-flash, qwen3.8:27b (1×24 GB, default ctx).
  - `node_para_combat` (L6, step 4/4) — steps 1-3 reference provided; implement `_spawnJets()`, `_updateJets()`, `_updateBombs()`, `_checkCollisions()` (projectile/bomb vs all entity types); 40 cumulative tests (full suite); `num_ctx=16384` (~9k token prompt); `min_predict=12000`. Known: all 5 coding5 models pass (2026-05-19) — full scaffolding makes this well-supported; step 4 is not harder than step 3 in practice.
  - `node_paratrooper` (L6-full) — implement the entire `Game` class from scratch (all of above); 40 tests; `num_ctx=32768` (measured prompt ≈5.4k tokens); `min_predict=24000`. Use `--task-group l6_full`. The firing formula (`rad=(180-angleDeg)*PI/180; dy=-sin(rad)*speed`) is included in the stub header — game.reference.js is in the task_data directory for human reference but is NOT given to the model. **Run with `--num-predict 24000 --model-timeout 1800`; compare.sh default (num_predict=8000) is insufficient for this task.** Known results (2026-05-20–22, llama-server, num_predict=24000): qwen3.6:35b-A3B **39/40** (best, tied — 4.2k tokens, 35s); gemma4:26b **39/40** (best, tied — 4.7k tokens, ~95s); devstral-small-2 **38/40** — fails test 33 + test 35; qwen3.5:35b **38/40** — fails test 18 (spawn timing) + test 33; deepseek-r1:32b **32/40**; qwen3-coder:30b **0/40** — constructor broken (fails tests 1-7); nemotron-nano:30b **0/40** — ES module export failure. Test 33 (freefall paratrooper landing kills landed ones below) was the consistent failure across all models through 2026-08-13 — rule is explicit in stub but no model implemented the landed-kill check. Thinking does NOT help by itself: non-thinking models (qwen3.6, gemma4, devstral) outperformed thinking qwen3.5. qwen3-coder is 15/15 on coding tasks but 0/40 here — code editing ≠ from-scratch architecture. Qwen3-VL-235B-A22B Q3_K_M (unsloth, 112 GB, ngl=37 GPU-resident + DDR5 spill, 2.8 tok/s, CONFIRMED 2026-06-28) also TESTS_STILL_FAIL — constructor tests pass but game loop logic wrong; the largest model benchmarked (235B) still hit the wall. **Wall broken (CONFIRMED 2026-08-15): qwen3.8:27b** (unsloth, Qwen3.8-27B Q4_K_M, Gated DeltaNet hybrid architecture, ~18.4 GB, single RTX 4090) is the first model of any size to PASS this task — 45.5 tok/s, 103s, at DEFAULT ctx=8192 (no `--num-ctx 32768` needed). Determinism confirmed: two independent runs at temp=0/seed=1 produced identical MD5 output. Requires a llama-server build ≥ 2026-08-13 (qwen35.cpp merged, commit 0d0bfcd4f) — the harness's default binary 10094 does not support the DeltaNet architecture. The DeltaNet hybrid's linear-recurrent layers (48/64 layers, replacing standard attention) may provide a different inductive bias for iterative game-state update reasoning than pure-attention architectures. **⚠ GPU-CONFIG-SENSITIVE, ROOT CAUSE CONFIRMED (2026-08-15):** four GPU configs tested. Single RTX 4090 (`--single-gpu 0`): PASS, 2 independent runs (103s, 103.8s), identical output MD5 each time. 2×24 GB with 3-GPU auto-distribution (no explicit `tensor_split`): PASS at 10.1 tok/s, 453s. 2×24 GB with explicit `tensor_split=1|1`: **FAIL, reproducibly** — 3 independent runs, TESTS_STILL_FAIL every time at near-identical 28.2-28.3 tok/s/158.6-159.2s (deterministic-per-config, not a flake). **Diagnosed by diffing the actual generated `game.js` with `--keep-workdirs`**: lines 1-268 (constructor, spawning, input handling) are byte-identical between the single-GPU and tensor_split=1|1 outputs; the first divergence is at line 269 (a projectile-loop variable naming choice, `pr` vs `p`/`proj`), which cascades autoregressively and lands on incorrect logic for test 33 (the historically hardest rule — see above) by the end of generation. **Isolated the trigger with a fourth config, `tensor_split=1|0`** (100% of the model on GPU0, but through the multi-GPU/tensor-split code path): PASS, 45.4 tok/s, 104.1s, and the generated file is **byte-identical (same MD5) to the true single-GPU output**. This proves the divergence requires genuine cross-GPU computation (real data split across ≥2 physical devices, forcing cross-device floating-point reduction) — merely invoking the tensor-split code path with a degenerate 1-GPU split is numerically identical to `--single-gpu`. Root cause: cross-GPU reduction is not bit-identical to single-device summation; at greedy decoding (top_k=1, confirmed via the llama-server `/slots` API) this occasionally flips an extremely close top-1 token choice, which then cascades to different downstream generation. Not a capability defect — a known class of multi-GPU floating-point non-reproducibility that this benchmark's binary pass/fail scoring happened to make visible. `context_256k` on the same model was tested across all three original configs and passed on every one — retrieval tasks with a single correct answer appear robust to this effect where complex multi-token game-state generation is not. **Use single-GPU to reliably reproduce the node_paratrooper pass** — `models/2x24gb.txt`'s current config (`tensor_split=1|1`) will FAIL this task. **Explicit 3-way `tensor_split=1|1|1` CONFIRMED 2026-08-16 (3×24 GB rig): PASS**, 9.6 tok/s, 473.9s — closely matches the earlier 3-GPU auto-dist result. Diffed against the single-GPU output: NOT byte-identical (genuinely different generation — e.g. `continue` vs nested `if` for the bomb-vs-turret check, different filter ordering) but still fully correct, all 40 tests pass. This confirms cross-GPU divergence happens at any split (2-way or 3-way alike), but whether the divergence lands on broken logic (2-way, confirmed) or an equally-valid alternate implementation (3-way, this run) appears probabilistic per-instance — not a property of split arity. Treat as one confirmed data point, not proof 3-way splits are categorically safe (unlike the 2-way FAIL, which was reproduced 3 times). **⚠ TIEBREAKER — PASS IS FILE-SPECIFIC, NOT ARCHITECTURE-GENERAL (CONFIRMED 2026-08-20):** 2 more independent Q4_K_M-class GGUF builds of this same base model were tested — unsloth's own newer "Dynamic V3" requant and bartowski's independent quant — and **both FAIL** node_paratrooper (TESTS_STILL_FAIL). Of 3 independently-quantized Q4_K_M-tier builds now tested, only the original file (used for every result above) passes, 2/2, identical MD5; the other 2 fail. Read "first model of any size to pass node_paratrooper" as a property of that one specific GGUF file, not a general capability of the Qwen3.8-27B / Gated-DeltaNet-hybrid architecture — the task appears to sit at a razor's-edge greedy-decoding decision that most quantizations of this model land on the FAIL side of. See `CLAUDE.md`'s qwen3.8:27b section and `next-runs.md` for the full 3-way comparison and the original file's near-loss/recovery incident. **⚠ This paragraph was frozen at the 2026-08-20 tiebreaker; the investigation has since moved on — see `CLAUDE.md` and `memory/project_benchmark_findings.md` for the current state, summarized here:** the tiebreaker was **superseded 2026-08-23** — 3 more builds tested (2 more unsloth Dynamic V3 tiers incl. near-lossless Q8_K_XL, unsloth's own older-pipeline Q8_0, bartowski Q5_K_M) all FAIL on every clean config (single-GPU or 3-GPU), closing the investigation: **the original, irreplaceable, since-deleted-upstream Q4_K_M file is the only build across 6 builds × 3 GPU configs that ever passes on both single-GPU and 3-GPU**; bartowski Q5_K_M is single-GPU-only. Since then, **two more models independently passed this same task**, confirming the wall itself is not qwen3.8:27b-file-specific even though that one file's own pass is: **qwen3.8-flash-next** (Qwen4-preview/qwen4exp architecture, mainline llama.cpp ≥ commit 67a17c17c, `--fit` 3-GPU) passed 6/6 reliably — not tied to an irreplaceable file, but does NOT complete the L6-stepped chain (`node_para_core` fails 6/6 on the same build); and **ornith:1.0-35b** (jashepp Ornith-1.0-35B-A3B) also passed, independently confirmed on multi-GPU, making it the third model overall and the second not tied to a single irreplaceable file. All other L6-full attempts by any model, on any config, still fail — the wall is broken but rare, and cross-GPU floating-point reduction-order sensitivity (documented at length above) remains a real risk for reproducing any of these three passes. **Binary-version sensitivity is a second, distinct risk class, confirmed 2026-10-03**: `qwen3.8-flash-next`'s 6/6 pass is specific to the pinned `67a17c17c` build — on a later rebuild (`bed0a8566`, 608 commits out) the same model/config/file FAILS this task 3/3, deterministically (identical `eval_count=5311` every run), alongside a severe decode-speed regression on unrelated coding tasks. Reverted back to the pin same day. See `CLAUDE.md`'s qwen3.8-flash-next entry for full detail — treat any L6-full pass as tied to its exact llama.cpp commit, not just its exact GPU config. **Update 2026-10-03**: `git bisect` root-caused the accompanying decode-speed regression (present on every rebuild attempt, this one included) to commit `c61b98b875` — a scalar-to-per-layer-accessor change in `build_moe_ffn` made for an unrelated model, value-equivalent but not performance-equivalent for `qwen4exp`. This explains the speed cost but NOT the separate `node_paratrooper` capability loss itself, which remains a distinct, unexplained regression in a different commit range — see `CLAUDE.md`'s qwen3.8-flash-next entry and `next-runs.md` for the full bisection trail.
**Update 2026-10-04**: a real fix attempt for the speed regression (not just re-pinning) was
tried and closed without success — "pin stands, root cause narrowed but not found." See
`CLAUDE.md`'s qwen3.8-flash-next entry for the full attempt (revert conflicts, a disproven
accessor-inlining patch, and systematic file-by-file elimination of the rest of the commit).

  **Context & retrieval tasks (6):**
  - `context_8k` / `context_16k` / `context_32k` / `context_64k` (L1) — incident archive at 4 sizes (100/200/400/800 records); model finds a specific resolution code at 50% depth; primary metric is tok/s collapse as KV cache fills VRAM. `context_32k` wall_time_budget_s=120 (fast GPU models <30s; >120s = KV pressure). `context_64k` wall_time_budget_s=300; may show `CTX_TRUNCATED` on models where Ollama silently caps `num_ctx` below 65536. Known: codestral:22b hard limit 32k tokens (Codestral v0.1) — CTX_TRUNCATED at context_64k (and context_128k, multihop, distractor_notes); no workaround. gpt-oss:20b fails context_64k with a wrong answer (TESTS_STILL_FAIL — correct format, wrong RC value); passes context_32k and context_128k; appears to be a retrieval failure at that specific document depth, not a token budget issue.
  - `context_128k` (L1) — 440 KB Python stdlib code archive (~110k tokens); BENCHMARK_SENTINEL_VALUE at 50% depth; num_ctx=131072, model_timeout=3600s, wall_time_budget_s=300 (PASS_BUT_SLOW threshold). Known: qwen3-coder:30b (30B MoE) at ctx=131072 on RTX 3090 24GB runs at ~3.8 tok/s (1734s) — KV cache for a 30B model at 131072 tokens fills ~24GB and partially spills; still within the 3600s timeout but adds 29 minutes to the compare run. devstral-small-2 (24B dense) similarly spills at ~5.2 tok/s (819s) — same cause, dense 24B model weights + 131k KV cache saturates 24GB VRAM. gpt-oss:120b: SLOW at ~15.9 tok/s (1256s) — RAM-bound; expected. qwen3.5:35b: PASSES at 104.4 tok/s (2026-05-20, llama-server) — retrieval questions are answered quickly within the 8000 num_predict budget. (Earlier note of TESTS_STILL_FAIL was for coding tasks at 131k ctx, where thinking tokens exhaust the budget; retrieval tasks do not have this problem.) qwen2.5-coder:32b Q4_K_M gets SKIPPED_CTX (max_ctx=32768); even at ctx=32768 it TOOL_ERROR times out on 24GB — ~20GB weights leave insufficient KV headroom. deepseek-r1:32b Q4_K_M: SKIPPED_CTX (max_ctx=32768 set). qwq:32b Q5_K_M: server silently caps ctx=65536→32768 when VRAM is exhausted → CTX_TRUNCATED at ctx=131072; even at 32768 it thrashes (~6 tok/s). codestral:22b: CTX_TRUNCATED (Codestral v0.1 hard limit 32k). llama4-scout:17b (60 GB hybrid): PASS SLOW at 3.0 tok/s (1216s); impressive quality but impractical throughput on 24 GB. **qwen3.8:27b (Gated DeltaNet hybrid, ~18.4 GB, single RTX 4090, CONFIRMED 2026-08-15): PASS SLOW at only 10.2 tok/s (1542s)** — unexpected given the model's fast prefill at shorter contexts (34.1 tok/s at ctx_64k, 1760 tok/s prefill rate) and ample VRAM headroom (weights + KV well under 24 GB at this ctx). GPU stayed at 100% util but only ~110W/350W draw (memory-bandwidth-bound, not compute or VRAM-bound). **RESOLVED (CONFIRMED 2026-08-15): NOT DeltaNet-specific.** A direct control test with `qwen3.6:27b` (standard dense attention, same binary, same single-GPU setup) at the identical context depth was *even slower* — only 4.6 tok/s (2275.9s). This is a general single-GPU memory-bandwidth bottleneck for large-KV f16 models near VRAM saturation past 64k, not an architecture-specific defect — DeltaNet's smaller KV footprint actually gives qwen3.8:27b a ~2.2× throughput advantage over standard dense attention at the same depth. Both models handle the same context comfortably faster on 2×24 GB (qwen3.8:27b: 19.0 tok/s at ctx_256k, double the tokens in a quarter of the single-GPU wall-clock time).
  - `context_256k` (L1) — 880 KB Python stdlib code archive (~220k tokens); BENCHMARK_SENTINEL_VALUE at 50% depth; num_ctx=262144, model_timeout=7200s, `min_vram_gb=48` (guards against RAM-bound MoE offload which times out at 220k prompt eval; fully GPU-resident MoE models on 48–72 GB pass cleanly). Confirmed PASS models (2026-08-13, ls 10094, all fully GPU-resident): qwen3.5:35b *55.7 tok/s (188s), qwen3.6:35b-A3B *57.3 tok/s (185s), noctrex-qwen3.6:35b *46.1 tok/s (182s), quest:35b *52.4 tok/s (190s), gemma4:26b-qat *62.4 tok/s (188s — fastest; A4B MoE at 13.4 GB has ample KV headroom on 48 GB), qwen3.5:27b *16.4 tok/s (334s), qwen3.6:27b *19.0 tok/s (376s). qwen3-next:80b PASS on 3×24 GB at 37.7 tok/s (247s) — OOM on 2×24 GB (architecture supports 262144 ctx; VRAM is the constraint). **qwen3.8:27b (Gated DeltaNet hybrid, CONFIRMED 2026-08-15): PASS on 2×24 GB in BOTH tested configs** — 3-GPU auto-dist (no tensor_split): 19.0 tok/s (358.4s); explicit `tensor_split=1|1`: 17.4 tok/s (292.4s). Notably faster wall-clock than this same model's context_128k single-GPU result above despite double the tokens; DeltaNet KV at 262144 ctx fits comfortably regardless of GPU split. Unlike `node_paratrooper` on the same model (see that task's entry above), context_256k is NOT GPU-config-sensitive. Models with insufficient RAM/VRAM will produce `CTX_TRUNCATED`; models with architecture limits below 262144 emit `SKIPPED_CTX` (e.g. qwopus3.6:35b max_ctx=131072, devstral-small-2 max_ctx=131072, gpt-oss:120b n_ctx_train=131072).
  - `multihop_forward` (L3) — 400-record archive (~30k tokens); engineer K. Vasquez appears in exactly two incidents; anchor (INCIDENT-2000) at ~20%, answer at ~75%; model must carry the engineer name from hop 1 to locate hop 2.
  - `multihop_reverse` (L3) — same mechanic, reversed: answer incident at ~20% (before the anchor at ~75%); harder for non-thinking models to reason about, but easier for thinking models that scan forward and flag all K. Vasquez occurrences. Known: gemma4:26b produces NO_BLOCKS TRUNCATED on multihop_forward (verbose preamble exhausts budget); passes reverse. gpt-oss:120b handles both correctly.
  - `distractor_notes` (L2) — 400-record archive (~30k tokens); target is INCIDENT-5000 (header record at ~50%, RC-3847); three other records mention INCIDENT-5000 in their Notes field with distinct decoy RCs at ~15%, ~35%, ~70%. Model must read the record header field, not note-body text. All 6 canonical models pass on llama-server backend.
- **`ctxcode` (24, opt-in, 2026-12-06):** four base tasks (`cs_port_movement`, `cs_port_helm`, `cs_coord_bam`,
  `node_para_combat`) unchanged — same editable file, tests and reference — inside a long context of real repository source
  (CarrierDominion's JavaScript at commit 5223471, `task_data/_shared/ctxpad/`, regenerated byte for byte by
  `make_pad.reference.py`): total prompts of ~64k, 128k and 200k tokens (Qwen4 tokenizer, 3.44 chars/token), `num_ctx`
  131072 / 196608 / 262144. `_end`: padding first, the task's own context files last; `_deep`: the task's context files first,
  then the padding. The padding is copied into the workdir by `Task.shared_files`; `Task.private` keeps these tasks off hosted
  backends (`--backend openrouter` records SKIPPED_ENV). Purpose: coding quality and KV-cache precision at depth. **`ctxcode_hard`** (24, 2026-12-07): the same construction on four bases Qwen4 passes about half the time (`cs_port_heightmap`, `crossplay_statehash_parity`, `cs_tick_interp`, `node_seat_reconnect`), padding without files named like the task's own; read by partial credit against the bases at normal length. Prompt sizes are Qwen4 tokens by llama.cpp's count; Strata counts the "128k" prompts as 134-136k, so a 131,072-token window refuses them.
- Each task must:
  - fail baseline tests deterministically (verified before the model call)
  - specify an editable allow-list (one file by default; two for cross-module tasks)
  - provide context files included verbatim in the prompt
  - define a test command as an argv list with a timeout

4) Model Interaction
- **Ollama backend (default):** POST `/api/chat` (non-streaming) with options: `temperature`, `seed`, `num_ctx`, `num_predict`. Between models: calls `unload_model()` (POST `/api/generate` with `keep_alive=0`) then polls until VRAM drains to near-baseline. Records Ollama-provided metrics: `prompt_eval_count`, `eval_count`, durations (ns). Derives `tok_per_s` from `eval_count / (eval_duration / 1e9)`.
- **llama-server backend:** spawns one `llama-server` subprocess per model (or per context-size change). Uses the OpenAI-compatible `/v1/chat/completions` endpoint on `http://127.0.0.1:8099` (default since 2026-10-08, was 8080; `LLAMA_SERVER_PORT` overrides). GGUF file path and startup params come from the model config file (`models/*.txt`, parsed by `lib/model_config.py`). `--ctx-size` is a startup flag, not per-request; the server is restarted when a task requires a larger context than the running instance. `tok_per_s` uses `timings.predicted_ms` from the llama.cpp response extension (generation phase only); falls back to `completion_tokens / wall_time` on builds that omit `timings`. `think` and `warmup` are no-ops — llama-server does not support the `think` API and the model is loaded during server startup. The harness waits up to `--startup-timeout` seconds (default 600) for the server to become ready; if it exits early, the full stderr is included in the error message. After any `CTX_TRUNCATED` result, the server is stopped immediately so the next task gets a clean restart. **Thinking model handling:** llama-server returns reasoning-model output in `message.reasoning_content` (separate from `message.content`); when `content` is empty the harness falls back to `reasoning_content` so BEGIN_FILE blocks generated during the thinking phase are not lost. When a model has `thinking` set in its model file (`ModelConfig.is_thinking = True`), the system prompt is prefixed with `"After your reasoning,"` to encourage the model to emit the answer in the non-reasoning section. Non-thinking and hybrid models (e.g. gpt-oss:20b, gemma4:26b) use the plain `"Output ONLY BEGIN_FILE/END_FILE blocks"` message — the "After your reasoning" prefix causes those models to produce indefinitely long planning prose without ever emitting code.
- Defaults enforce determinism: `temperature=0`, `seed=1`. The llama-server payload additionally sets `top_p=1.0`, `top_k=1`, `repeat_penalty=1.0` explicitly — llama-server defaults for these differ from Ollama's, so they must be fixed to ensure equivalent decoding across backends.

4a) Model File Format (`models/*.txt`)
- Each non-blank, non-comment line defines one model: `<ollama-name> [<gguf-file> [<params>]]`
- Field 1 (required): Ollama model tag (e.g. `qwen2.5-coder:14b`). Always used for model names passed to bench.py.
- Field 2 (optional): GGUF filename relative to `$LLAMA_MODELS_DIR`. Required for `--backend llama-server`; if absent, the model cannot be run on llama-server.
- Field 3 (optional): comma-separated llama-server startup params. Boolean flags: `no_mmap`, `mlock`, `flash_attn`. Key-value: `n_cpu_moe=35`, `cache_type_k=f16`, `ngl=999`, `batch_size=1024`, `ubatch_size=256`, `fit=on` (llama.cpp's automatic VRAM/RAM placement — added for qwen3.8-flash-next, see `models/candidates.txt`), `fit_target=512` (VRAM margin in MB left for `--fit` to reserve). **`fit` is mutually exclusive with `ngl`/`tensor_split`** — llama.cpp's `--fit` aborts its own placement logic and falls back to a naive single-GPU dump (causing OOM) if either is also set manually; when using `fit`, omit both `ngl` and `tensor_split` from the model line entirely and let `--fit` own device placement across however many GPUs are visible (confirmed 2026-08-28/29). Underscores are converted to hyphens to form CLI flags (e.g. `no_mmap` → `--no-mmap`, `n_cpu_moe=35` → `--n-cpu-moe 35`). **`tensor_split` format:** because the params field is comma-delimited, `tensor_split` uses `|` as a sub-separator for its value — `tensor_split=1|1` is emitted as `--tensor-split 1,1`. **Single-GPU mode:** when `--single-gpu INDEX` is active (set via `gpu-mode.sh`), `tensor_split` is silently stripped before the server starts — passing a multi-GPU split to a server that only sees one CUDA device would cause a startup error. **`ngl` is fully model-file-managed** — stored as `ngl` in the model file, translated to `--n-gpu-layers` at server startup via a name alias map (`_PARAM_NAME_MAP`). Models without `ngl` in their params get llama-server's own default (full offload). **Boolean flags with required values:** some newer llama-server builds changed bare boolean flags into optional-value flags (e.g. `--flash-attn` now expects `on|off|auto`). Boolean model-file params listed in `_BOOL_EMIT_VALUE` emit `--flag value` instead of bare `--flag` — currently `flash_attn` → `--flash-attn on`. **`-np` (parallel slots)** defaults to 1 in llama-server and is not set in model files; increase only after validating memory. **`no_mmap` note:** for general serving, `--mmap` (the llama.cpp default) plus optional `--mlock` is preferred. `--no-mmap` is used here because the harness is a benchmark and eager full model load into anonymous RAM eliminates page-fault timing variance during generation. This is a benchmark-specific choice, not a general inference recommendation. Note: `cache_type_k=turbo4`/`cache_type_v=turbo3` are not supported by all llama.cpp builds; use `q8_0` for broad compatibility. **`max_ctx=N`** is a harness-only field (e.g. `max_ctx=131072` for gpt-oss models with a 128k architecture limit) — it is parsed out of the params string and stored in `ModelConfig.max_ctx`, but never forwarded to llama-server. When a task's `effective_ctx` exceeds `max_ctx`, the harness records `SKIPPED_CTX` and moves to the next task without restarting the server. **`thinking`** is a harness-only boolean flag — sets `ModelConfig.is_thinking = True`, causing the harness to use the `"After your reasoning,"` system prompt prefix for that model. Mark only genuine reasoning models (e.g. qwen3.5:35b, gpt-oss:120b); hybrid or instruction-tuned models should omit it.
- `LLAMA_MODELS_DIR` env var must be set to the directory containing GGUF files when using `--backend llama-server`. Not needed for Ollama runs.
- `DEFAULT_CTX` env var sets the harness's fallback context size for llama-server runs (default: 8192 if unset). `configure.sh` Step 7 auto-suggests a value based on detected VRAM (8192 / 16384 / 32768 / 65536 by VRAM tier) and includes it in the export block. Precedence: task-level `num_ctx` override > `--num-ctx` CLI flag > `DEFAULT_CTX` env var > 8192.

Example:
```
# ollama-name  [gguf-file  [key=val,...]]
gpt-oss:20b
qwen2.5-coder:14b  qwen2.5-coder-14b-Q4_K_M.gguf
qwen3.5:35b        qwen3.5-35b-A22B-Q4_K_M.gguf    n_cpu_moe=35,no_mmap,mlock,cache_type_k=q8_0,cache_type_v=q8_0
gemma4:26b         gemma-4-27b-it-Q4_K_M.gguf       n_cpu_moe=18,no_mmap
```

5) GPU Telemetry (optional; requires `nvidia-ml-py`)
- Three GPU snapshots per model switch: `before_load` (after idle-wait), `after_load` (after warmup).
- One peak-poll result per task: `peak_during_gen` — highest `gpu_util` sample seen across 500ms polls during the `chat()` call.
- Two VRAM readings per task: `vram_before_mb` (before `chat()`) and `vram_after_mb` (after `chat()`); delta used to compute `kv_mb_per_1k_tokens`.
- All GPU fields are `null` if pynvml is unavailable; benchmark otherwise unaffected.

5) Edit Application
- Parse `BEGIN_FILE <path> … END_FILE` blocks from raw model output.
- Reject edits to any file not in the task's editable allow-list.
- Apply edits by overwriting files in the isolated temp workdir.

6) Scoring
- Verify baseline fails before calling the model.
- Re-run tests after applying edits; pass = tests exit 0.
- Failures are categorised:
  - `BASELINE_PASSED_INVALID_TASK` — task fixture is broken
  - `NO_BLOCKS` — model produced no parseable edits
  - `CTX_TRUNCATED` — prompt was silently truncated by Ollama (num_ctx capped below request due to VRAM); detected when `prompt_eval_count < len(prompt) // 5`
  - `EDITED_NONEDITABLE_FILE` — model violated the allow-list
  - `TESTS_STILL_FAIL` — edits applied but tests still fail
  - `TOOL_ERROR` — setup/test runner timeout or crash
  - `SKIPPED_VRAM` — task's `min_vram_gb` exceeds total VRAM; task skipped without calling the model
  - `SKIPPED_ENV` — a program in the task's `requires` (e.g. `xvfb-run` for `fastengine_gl`) is not on PATH; skipped without calling the model (2026-10-17)
  - `SKIPPED_CTX` — task requires a context window larger than the model's `max_ctx` architecture limit; task skipped without restarting the server (llama-server only)

7) Outputs
- `output/results.json` (or the path passed to `--out`): JSON object `{"hardware": {...}, "results": [...]}` where `hardware` is the full snapshot from `hw_snapshot.get_hw_snapshot()` (GPU list with thermal/power/driver fields, CPU string, RAM, platform, CUDA toolkit version, Ollama/llama-server versions, storage device type). Old flat-list format still readable via `load_results()`. Partial results are written to this file even if the run is interrupted mid-way (written in a `finally` block).
- Console comparison table: paginated (one or more `[1/N]` … `[N/N]` sub-tables when task count exceeds terminal width); rows = models, columns = tasks + summary; `Spd` column = assumed speed rank (1 = fastest); `Skill` column = highest L-tier where the model passes ALL tasks at levels 1..N consecutively; `Peak` column = highest level L where the model passes ALL tasks AT level L (ignores lower-level gaps, captures true ceiling). Both exclude `CTX_TRUNCATED`, `TOOL_ERROR`, `SKIPPED_CTX`, and `SKIPPED_VRAM` (infrastructure/hardware constraints, not capability failures). HF repo names are printed in the model legend above the table for llama-server runs.
- Console failure detail: error kind counts + one-line sample per category.
- `output/compare-history.json`: last 10 run summaries with per-model/per-task breakdown and hardware metadata; used to show estimated runtime in the compare header.
- `statistics.sh` / `statistics.py`: post-run export tool; aggregates multiple result files into a flat dataset (one row per model or per task) in JSON, Nordic CSV (`;`-delimited, `QUOTE_ALL`), or Markdown format. Hardware columns include `gpu` (multi-GPU aware: `2× RTX 3090 24GB (48GB total)`), `gpu_count`, `total_vram_gb`, `compute_cap`, plus driver, free VRAM, temperature, power, CPU, RAM, platform, CUDA toolkit, software versions, and storage type. Running `statistics.sh` across result files from different hardware produces a directly comparable dataset — each row carries its full hardware context.

### Result Record Schema

Results file top-level: `{"hardware": {"gpu": [...], "cpu": str, "ram_total_gb": float, "platform": str, "cuda_toolkit": str, "ollama_version": str, "llama_server_version": str, "server_name": str, "models_storage": {"device": str, "transport": str}}, "results": [...]}`.

GPU list entries include: `name`, `vram_total_mb`, `vram_free_mb`, `driver`, `temp_c`, `power_draw_w`, `power_limit_w`, `clock_mhz`, `clock_max_mhz`, `compute_cap` (float, e.g. `12.0`; absent on older drivers that don't support the field). Multiple GPUs are all recorded. The `llama_server_version` field is only present for llama-server and vLLM runs (it holds the vLLM version on vLLM runs); `server_name` (`llama-server` or `vllm`, added 2026-09-16) says which. `lib/statistics.py` exports both, inferring `server_name` from the backend for older files.

Per model × task run:

| Field | Type | Notes |
|---|---|---|
| `model` | string | |
| `backend` | string | `"ollama"` or `"llama-server"` |
| `hf_repo` | string | HuggingFace repo; populated for llama-server runs when `hf:` field present in models/*.txt |
| `task` | string | |
| `baseline_failed` | bool | expected true; false → `BASELINE_PASSED_INVALID_TASK` |
| `baseline_rc` | int | 0 or 1 |
| `edit_parse_ok` | bool | at least one `BEGIN_FILE` block found |
| `edit_policy_ok` | bool | no allow-list violations |
| `tests_pass` | bool | final test run exit code 0 |
| `edited_files` | list[string] | paths actually written |
| `error_kind` | string\|null | see categories above |
| `error_detail` | string\|null | truncated output snippet |
| `metrics` | object | `num_ctx`, `prompt_eval_count`, `eval_count`, `*_duration_ms` |
| `tok_per_s` | float | generation tok/s; llama-server uses `timings.predicted_ms` when available |
| `wall_s` | float | total elapsed seconds including setup + model call + tests |
| `response_truncated` | bool | true if `eval_count >= num_predict - 5` |
| `finish_reason` | string | `"stop"` (clean EOS), `"length"` (hit max_tokens), `""` (unavailable); from Ollama `done_reason` / llama-server `choices[0].finish_reason` |
| `ctx_truncated` | bool | true if prompt was silently truncated (Ollama capped num_ctx below request) |
| `response_snippet` | string\|null | first/last 150 chars of raw model output for debugging |
| `response_tail` | string\|null | last 500 chars of raw output; `null` when output ≤500 chars; shown in failure detail when `response_truncated` |
| `slow` | bool | true when `tests_pass` and `wall_s > task.wall_time_budget_s`; shown as `SLOW` in comparison table (counts as pass for skill/pass rate) |
| `gpu_snapshots` | object\|null | `before_load` (with `dirty` flag), `after_load`, `peak_during_gen`; null if pynvml unavailable |
| `kv_cache` | object\|null | `vram_before_mb`, `vram_after_mb`, `delta_mb`, `prompt_tokens`, `gen_tokens`, `total_tokens`, `kv_mb_per_1k_tokens`; null if pynvml unavailable or inference failed |

### Recommended Settings

| Setting | Value | Notes |
|---|---|---|
| `--num-ctx` | 8192 | Default; increase for large prompt tasks |
| `--num-predict` | 8000 | Thinking models (gpt-oss:120b, qwen3.5:35b) consume 2000–4000 tokens on reasoning before BEGIN_FILE; non-thinking verbose models (gemma4:26b, gpt-oss:20b) also need headroom — 4800 caused NO_BLOCKS on complex tasks |
| `--model-timeout` | 1200 | 120B RAM-bound models can exceed 900s at large context (compare.sh default) |
| `--startup-timeout` | 600 | llama-server with mlock loads ~70 GB from disk; 120s default caused spurious timeouts |
| `--think` | off | Thinking tokens consume budget before the code block appears |
| `--temperature` | 0.0 | Reproducibility |

### Task Authoring Contract

1. Baseline tests **fail** (`test_cmd` exits non-zero on unmodified `task_data/`).
2. After the correct minimal fix to `editable_files`, tests **pass**.
3. `editable_files` allow-list is as small as possible (ideally one file).
4. `context_files` provide everything the model needs to understand the fix (tests, config).
5. Set `min_predict` if the task regularly truncates thinking models before `END_FILE` appears. Set `min_vram_gb` if the task's KV cache is only feasible above a VRAM threshold (e.g. 256K context → `min_vram_gb=24`).

### Example CLI

```bash
# All benchmark models, all tasks
./compare.sh

# Specific model or task subset
./run.sh --models qwen3-coder:30b --tasks python_safe_div node_csv_parser

# Larger context window
./compare.sh --num-ctx 16384

# Keep workdirs for debugging a failure
./run.sh --models qwen2.5-coder:14b --tasks node_csv_parser --keep-workdirs
```

---

## Type 2: Reasoning Benchmark

> **⚠ IMPLEMENTED, but not as designed below (updated 2026-09-17).** Everything from here to
> "Type 3" describes the original plan — a parallel harness with its own scripts
> (`compare-reasoning.sh`), model list, history file, task directory (`task_data_reasoning/`),
> and a bespoke `answer.txt` + `expected.json` scoring system with typed match rules
> (`exact`/`normalized`/`contains`/`numeric`). **That parallel harness was never built.** Instead,
> reasoning/retrieval capability was folded directly into the *existing* coding-benchmark task
> suite as ordinary `Task` entries in `lib/tasks.py` — `context_8k`/`16k`/`32k`/`64k`/`128k`/`256k`,
> `multihop_forward`/`reverse`, `distractor_notes`, `multihop_chain_5`/`cross_5` (10 tasks total,
> select with `--task-group context` or `--task-group multihop`). Confirmed directly:
> `context_8k`'s `editable_files` is `["answer.txt"]` and its `test_cmd` is the same
> `pytest tests/` pattern every coding task uses — so the actual implementation landed on
> essentially the same `answer.txt` + `BEGIN_FILE`/`END_FILE` protocol this section proposes,
> just scored with a task-specific `pytest` check per task instead of a generic
> `expected.json` + match-type engine, and living in `task_data/` rather than a separate
> `task_data_reasoning/` tree. No `compare-reasoning.sh`, no separate history file, no
> `bench-reasoning-models.sh` — it's just more entries in the one task suite `compare.sh`
> already runs. The design below is historical context for *why* the task shape looks the way
> it does, not a description of unbuilt work.

### Overview

Models are given one or more documents (plain text, extracted PDF, CSV, scraped news article) as context and must answer a set of structured questions. Answers are written to a single output file (`answer.txt`) using the same `BEGIN_FILE/END_FILE` protocol as coding tasks — requiring **zero harness code changes**.

**Status (as originally designed here): not implemented — see the warning above this section for what was actually built instead.**

### Functional Requirements

1) Scripts
- `compare-reasoning.sh`: equivalent of `compare.sh` for reasoning tasks; sources `bench-reasoning-models.sh`; sets `--num-ctx 32768 --num-predict 800 --model-timeout 900`.
- `bench-reasoning-models.sh`: canonical model list for reasoning runs (same models as coding initially).
- `compare-reasoning-history.json`: separate history file for reasoning runs.

2) Task Suite (`task_data_reasoning/`)

Each reasoning task:
- Has one editable file: `answer.txt` (empty or placeholder baseline — tests must fail).
- Has one or more context files in `documents/`: the documents to reason about.
- Defines a test command: `python -m pytest tests/ -v --tb=short`.
- The test script reads `answer.txt` and checks each answer against `expected.json`.

3) Answer Protocol

Model output must be a single `BEGIN_FILE answer.txt … END_FILE` block.

Answer file format (one line per question):
```
Q1: <answer>
Q2: <answer>
Q3: <answer>
```

4) Scoring

Each question in `expected.json` specifies a `match` type:

| Match type | Rule |
|---|---|
| `exact` | Case-insensitive string equality after stripping whitespace |
| `normalized` | Strip units, punctuation, and extra whitespace before comparing |
| `contains` | Expected string appears anywhere in the answer |
| `numeric` | Parse both as floats; pass if within ±1% (or absolute ±0.5 for small values) |

Overall task result: `tests_pass = True` only if **all** questions pass. Individual question results are recorded in `error_detail` for later partial-score analysis.

5) Additional Failure Categories (reasoning-specific)

- `WRONG_ANSWERS` — `answer.txt` produced and parseable but one or more answers are incorrect.
- `MALFORMED_ANSWERS` — `answer.txt` does not contain the expected Q-line format.

### Task File Layout

```
task_data_reasoning/
  <task_id>/
    documents/
      article.txt       # plain text — web scrape cleaned to article body only
      article.pdf       # original PDF for reference (text pre-extracted to .txt for prompts)
      data.csv          # supporting tabular data
      report.txt        # long spec or report; note if chunking is needed
    answer.txt          # editable baseline (empty or placeholder — tests must fail)
    expected.json       # ground truth answers
    tests/
      test_answers.py   # reads answer.txt, scores against expected.json
```

**expected.json schema:**
```json
[
  {
    "id":       "Q1",
    "question": "What date was the report published?",
    "expected": "2024-03-15",
    "match":    "exact"
  },
  {
    "id":       "Q2",
    "question": "What was the projected GDP figure mentioned in the article?",
    "expected": "47.3",
    "match":    "numeric"
  },
  {
    "id":       "Q3",
    "question": "Which country ranked first in the index?",
    "expected": "Netherlands",
    "match":    "exact"
  }
]
```

### Recommended Settings

| Setting | Value | Reason |
|---|---|---|
| `--num-ctx` | 32768–131072 | Documents can be large; match to longest document |
| `--num-predict` | 400–800 | Answers are short; leave budget for long-doc prefill |
| `--model-timeout` | 1200 | Long prefill for large context windows |
| `--think` | Test both on/off | Reasoning tokens may help or hurt; worth comparing |
| `--temperature` | 0.0 | Reproducibility |

### Task Authoring Contract

1. Baseline `answer.txt` must be empty or contain wrong answers — tests must fail before the model runs.
2. Questions must have genuinely unambiguous answers determinable solely from the supplied documents.
3. Prefer `exact` or `numeric` match types; use `contains` only when the answer is a proper noun or phrase that could not be accidentally present.
4. Note the document and approximate location of each answer in a comment in `expected.json`.
5. Verify the correct answers manually against the source document before committing.

### Document Types and Sourcing

| File type | Where to put it | Notes |
|---|---|---|
| Web article (scraped) | `documents/article.txt` | Strip nav, ads, and boilerplate; keep article body only |
| Original PDF | `documents/article.pdf` | Keep for reference; extract text to `.txt` for model prompts |
| CSV / data table | `documents/data.csv` | Include as-is — models handle CSV well in context |
| Long report or spec | `documents/report.txt` | Note if chunking is needed for very long docs (>100K tokens) |

---

## Type 3: Agent Benchmark

### Overview

Models are given a natural-language goal and access to tools (browser, shell, file system) and must accomplish it autonomously in a multi-turn conversation. This requires a new harness component (`bench_agent.py`) and is significantly more complex than Types 1 and 2.

**Status: early design only. Not yet implemented.**

### Key Differences from Types 1 and 2

| Aspect | Coding / Reasoning | Agent |
|---|---|---|
| Turns | Single turn | Multi-turn (model calls tools, observes results, continues) |
| Output protocol | `BEGIN_FILE/END_FILE` blocks | Tool-call JSON (Ollama function calling API) |
| Verification | Run tests / check answers | Inspect environment state after task completes |
| Model requirement | Any Ollama model | Must support Ollama function/tool calling |
| Harness | `bench.py` (existing) | `bench_agent.py` (new) |
| Reproducibility | High (deterministic) | Lower (depends on external state, network, timing) |

### Planned Task Types

- **Web extraction**: navigate to a URL, extract a specific data point, write it to a file.
- **File conversion**: read an input file, transform format (e.g. CSV → PDF), verify output.
- **Multi-step research**: retrieve information from multiple sources, produce a summary file.

### Task File Layout

```
task_data_agent/
  <task_id>/
    goal.txt            # natural language task description shown to the model
    tools.json          # which tools are available for this task (browser, shell, file)
    setup/              # seed files placed in workdir before the agent runs
    expected/           # expected output files or state patterns for verification
    tests/
      verify.py         # checks workdir state after agent run completes
```

### Planned Settings

| Setting | Value | Reason |
|---|---|---|
| `--num-ctx` | 32768+ | Multi-turn history accumulates rapidly |
| `--num-predict` | Unlimited per turn | Agent must reason and call tools freely |
| `--think` | On | Complex multi-step goals benefit from reasoning tokens |
| `--temperature` | 0.0 | Reproducibility |
| `--max-turns` | TBD (new flag) | Prevent runaway tool-calling loops |

### Out of Scope (v3 pre-implementation)

- Auto-sandboxing of browser or OS environment.
- Scoring of intermediate steps (only final state is verified).
- Partial credit for partially-completed goals.
- Models without Ollama function-calling support.

---

## Common: Non-functional Requirements

- Works on WSL Ubuntu (primary environment).
- Minimal dependencies: stdlib-only for harness core; `pytest` for task test scripts.
- Timeouts on all subprocess calls and model HTTP calls.
- Temp workdirs deleted after each run (unless `--keep-workdirs`).
- History and results files live in `output/` (git-ignored); the directory is created automatically on first run.

## Common: Out of Scope (current)

- Auto-downloading models (use `fetch.sh`).
- Web UI or HTML dashboard.
- JSONL output format.
- Container sandbox for untrusted task repos.
- Multi-turn repair loops for coding tasks.
- Cross-type combined result tables.

## Future Enhancements

- **Reasoning**: partial scoring with per-question breakdown in results JSON.
- **Reasoning**: paired `--think on/off` runs with automatic delta comparison.
- **Reasoning**: vision-capable model support for PDF screenshots (vs. pre-extracted text).
- **Agent**: `bench_agent.py` with Ollama function-calling loop and `--max-turns` flag.
- **Agent**: browser automation via Playwright for web extraction tasks.
- **All types**: multiple trials per model/task with confidence intervals.
- **All types**: HTML report generation.
- **All types**: external task definitions in YAML (repo path, test command, editable files, context globs).
