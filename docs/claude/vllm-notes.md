# vLLM backend notes (moved from CLAUDE.md 2026-12-13, verbatim)

#### vLLM backend constraints (updated 2026-07-06)

- **2× RTX 5060 Ti, Qwen3.8-27B NVFP4 at tp=2 — CONFIRMED 2026-09-23/24** (`models/2x16gb.vllm`).
  `qwen3.8-27b:nvfp4-next` (vLLM bbd7c24d6e via `VLLM_BIN=~/vllm-env-next/bin/vllm`, W4A4
  FlashInferCutlass kernel, FlashInfer GDN prefill, CUDA graphs): **spot 10/10 at 32.6 tok/s**, incl.
  python_hashmap (PASS ×2 — 4-bit activations do NOT trip the canary on this QAT checkpoint) and
  node_paratrooper (PASS once, 134 s; unrepeated, treat as a data point). The same model on the
  2026-09-06 build ran W4A16 (spot 9/10, 30.0 tok/s): builds before 2026-09-08 lack `13cf9e05c1` and
  `f6326f53bd`, silently. Always read the server log's `for NVFP4 GEMM` line. Harness entries for
  this model need `language_model_only,max_num_seqs=4` or startup OOMs on 16 GB cards. vLLM runs
  need `LLAMA_MODELS_DIR` exported even for HF-format models (bench.py refuses to start without it).
  Serving-side A/B (throughput, TTFT, KV 155,830 tokens): `~/GIT/llm-service-provider/upgrade-dual-5060.md` Step 6.
  Shareable report in `statistics.sh` format plus an export bundle (full run, 128k run, dotnet_sas rerun):
  `docs/reports/qwen3.8-27b-nvfp4-2x-rtx5060ti-vllm.md`. A curated `--export` (the CLI bundles all of
  `output/`) is made by setting `lib.export.OUTPUT_DIR` to a directory holding only the chosen files.
  **FULL RUN 2026-09-24**: coding 19/19, web 4/4, L6 stepped 4/4, context 8k-128k 5/5 (context_128k
  PASS in 71 s at tp=2 vs 1,542 s on one 4090 with llama.cpp), multihop 5/5; node_paratrooper 1/7
  runs (the spot PASS did not repeat). dotnet_sas needs .NET 9: on this bare-metal Ubuntu it lives in
  `~/.dotnet` (dotnet-install.sh), so put `$HOME/.dotnet` FIRST on PATH (`/usr/bin/dotnet` is 8.0).

- **⚠ SUPERSEDED 2026-09-06 — GGUF support moved out-of-tree, no patch needed anymore.**
  Checked a fresh `~/GIT/vllm` checkout (merged from upstream `main` 2026-09-06): the in-tree
  GGUF kernels this "ally's patched flag" note describes were deleted upstream back in June
  2026 (`6635279d8a`, "Migrate GGUF quantization support to plugin") and replaced with an
  official, separately-maintained `vllm-project/vllm-gguf-plugin` package. Plain
  `vllm serve <repo>:<quant_type>` now works — no `--quantization gguf` patch flag needed at
  all. The plugin **natively supports MoE for Qwen3-MoE and Qwen3.5-MoE** (our own model
  lineage) plus DeepSeek-V2/V3 and MiniMax-M2. Two things to know: (1) use K-quants (Q4_K_M,
  Q6_K) for MoE models, not I-Matrix quants (IQ1_M/IQ2_M/IQ3_S/IQ4_XS) — I-Matrix expert layers
  fall back to a slow per-token loop instead of the fast fused MoE kernel, and every model this
  repo has actually promoted is already a K-quant; (2) Qwen3.5-MoE GGUF specifically needs
  `--hf-config-path` pointing at the equivalent HF model, since its `qwen35moe` architecture
  string isn't recognized by HF's own config parser. Neither the plugin nor core vLLM require
  Blackwell/RTX 5000-series hardware for this — `CMakeLists.txt` lists this rig's actual
  compute capabilities (8.6/8.9) as fully supported, and a recent plugin fix ("remove Blackwell
  bf16 restriction") turned out to be unlocking Blackwell to match a path Ampere/Hopper already
  had, not gating anything to Blackwell. **Separately**, this same vLLM checkout now ships a
  native Anthropic Messages API (`vllm/entrypoints/anthropic/`, routes `/v1/messages` and
  `/v1/messages/count_tokens`, matching mainline llama.cpp's own native support) — relevant if
  this harness or any sibling tooling ever needs to speak Anthropic format directly to a
  vLLM-served model instead of going through `vllm_client.py`'s existing OpenAI-compatible
  path. Re-benchmarking the old 15/16-at-31.2-tok/s result below against the new plugin has not
  been done — treat the numbers below as historical (they may well be faster now) until
  someone re-runs it.
- **Plugin update reviewed 2026-09-06** (21 new commits since the above check). Most relevant:
  a **real OOM fix directly hitting our 27B tier** — commit `51b8d7a` ("Release GGUF shard
  tensors when materializing fused weights") fixed fused-layer shard tensors (QKV, merged-
  column) being kept resident twice during loading. Its own commit message gives exact numbers
  for a **27B Q4_K_M GGUF** (our `qwen3.6:27b`/`qwen3.8:27b` weight class): 17.83 GiB of weights
  was ballooning to 22.87 GiB peak and OOM-ing on a 24 GB card; fixed, peak now 19.24 GiB, loads
  with real headroom. A 27B-class GGUF that likely could not load on this plugin a few weeks ago
  should now fit on a single RTX 4090 — worth an actual test before assuming the old 4×
  llama-server-vs-vLLM speed gap still holds at this weight class. Also landed: **Qwen3.5/3.6
  MTP + Gated DeltaNet support** (`4ec8d61`) — dedicated adapters auto-detect an embedded
  `nextn` MTP block in the GGUF (`--speculative-config '{"method":"mtp",...}'`, no separate
  file, same clean pattern already confirmed at zero speed penalty on `qwen3.5-122b:a10b` via
  llama.cpp) plus explicit Gated DeltaNet weight-layout reordering — directly the architecture
  family behind our best single-GPU models, though the adapter's `model_type` map only lists
  `qwen3_5*` strings explicitly and the plugin's own "tested coverage" docs only exercise Qwen
  3.6 in its vision-language form, not this plain-text/MTP path — present in code, not yet in
  their own regression-tested list. Also: Gemma4 GGUF support (`d4c1f0d`, relevant to
  `gemma4:26b-qat`/`31b-qat`), Mellum2 support (`fb973ad`), and CVE-2026-53923 already patched
  in this checkout. Full detail in `next-runs.md`.
- **Recommended first models to try on the vLLM GGUF plugin, by VRAM tier (2026-09-11, not yet
  vLLM-tested — recommendation, not a result)**: the plugin's own README "Tested model coverage"
  table (`~/GIT/vllm-gguf-plugin/README.md`) lists confirmed-working text architectures as Qwen
  2.5 (Q6_K), Qwen 3 dense (Q8_0), Phi 3.5 (IQ4_XS), GPT-2/StableLM (Q4_K_M), Gemma 3/OLMoE
  (Q4_0) — **notably, MXFP4 does not appear anywhere in that table**, and the Qwen3.5/3.6 GDN
  hybrid family and Gemma4 are only confirmed in vision-language form, not plain text/MTP. That
  means most of this repo's best-scoring small/mid models (`glm4.7-flash`, `ornith:*`,
  `quest:35b`, `qwopus3.6:35b`, `noctrex-qwen3.6:35b` — all MXFP4) carry real, untested
  architecture/quant-compatibility risk on this specific plugin, separate from whether they'd
  perform well once loaded.
  - **16 GB single GPU: `qwen2.5-coder:14b`** (Qwen2.5 architecture, Q4_K_M, ~9 GB weights —
    hf:`bartowski/Qwen2.5-Coder-14B-Instruct-GGUF`). Same architecture family the plugin
    explicitly lists as tested (Qwen 2.5), leaving comfortable VRAM headroom for vLLM's own
    loader overhead + KV cache at 16 GB. Not this repo's highest-scoring 16 GB-class model on
    llama-server, but the safest bet for an actual load-and-run success on a first vLLM-GGUF
    attempt — a model that won't load is worth nothing regardless of benchmark score.
  - **2× 16 GB (32 GB, tp=2): `qwen2.5-coder:32b-q4`** (Qwen2.5 architecture, Q4_K_M, ~18.5 GB
    weights — hf:`bartowski/Qwen2.5-Coder-32B-Instruct-GGUF`, PERFECT 19/19 coding on
    llama-server, this repo's strongest coder overall). Same architecture-confidence rationale as
    above, now with real headroom to spare at 32 GB for KV cache and vLLM's loader overhead, and
    the best documented capability of any model that fits this VRAM budget with a confidently
    supported architecture.
  - **Runnable entries since 2026-09-14, AWQ ones run 2026-09-15 (below)**: `models/16gb.vllm` (the 14B smoke
    test) and `models/2x16gb.vllm` (`qwen3.8-27b:nvfp4` via `QUASAR-QAT/Qwen3.8-27B-QUASAR-NVFP4`,
    plus the 32B fallback), for an RTX 5060 Ti box. Qwen3.8-27B does not fit a single 16 GB card:
    every NVFP4 build found is ~17-23 GB of weights. **qwen3.8-flash-next is not a vLLM target on
    consumer hardware**: vLLM main added its architecture in 2026-09, but the official recipe
    budgets ~250 GB aggregate VRAM. On 16 GB it runs via llama-server instead (see the
    qwen3.8-flash-next entry below). Details: `how-to-vllm.md` §6c; test plan: `test-plan-5060ti.md`.
    In GGUF mode the harness passes `hf:` as `--tokenizer`, so a `.vllm` GGUF entry must name the
    ORIGINAL model repo (e.g. `Qwen/Qwen2.5-Coder-14B-Instruct`), not a GGUF-only repo such as
    bartowski's, which has no tokenizer files. Download the GGUF through a `models/*.txt` entry.
    **Updated 2026-09-15**: the first smoke test is now AWQ on stock vLLM
    (`Qwen/Qwen2.5-Coder-7B/14B-Instruct-AWQ`, no plugin), which avoids compiling the plugin's
    CUDA extension on a box where PyTorch is CUDA 13.0 but `nvcc` is 12.8. Install vLLM from
    upstream `main` with `VLLM_USE_PRECOMPILED=1`: `13cf9e05c1` (prefer W4A4 NVFP4 kernels on
    SM120/121) and `f6326f53bd` (FlashInfer Gated DeltaNet prefill on SM12x) are not in the
    0.29.0 release. The harness never tests tool calling, so the plan adds a manual tool-call
    check (`--enable-auto-tool-choice --tool-call-parser hermes` for Qwen2.5-Coder). vLLM `main`
    also gained `--engram-config '{"cpu_offload": true}'` (`3116c5d06b`) for Flash-Next's n-gram
    table, which doesn't change the verdict: its main model still needs far more than 32 GB.
    **First smoke test (2026-09-15) hung on a stalled Hugging Face Xet download** (weights frozen
    at 1.0 GB, process asleep, no error). Fix: `HF_HUB_DISABLE_XET=1`, which `lib/vllm_client.py`
    now sets by default for servers it starts, as `lib/fetch_hf.py` already did. FlashInfer's
    `SM 12.x requires CUDA >= 12.9` warning means FlashInfer's JIT builds can't target SM120 with the
    system CUDA 12.8. Pointing `CUDA_HOME` at the pip `nvidia/cu13` folder does NOT work: its nvcc is
    13.4 but its headers are 13.0, which CCCL rejects ("CUDA compiler and CUDA toolkit headers are
    incompatible"). Install `cuda-toolkit-13-0` (matches PyTorch's CUDA 13.0, within the driver's
    13.1) and set `CUDA_HOME=/usr/local/cuda-13.0`; until then `VLLM_USE_FLASHINFER_SAMPLER=0` lets
    simple models start.
    More from that smoke test: the build helper is `/mnt/c/GIT/vllm/my-build.sh` (in the vLLM
    checkout, not this repo). Never run `vllm serve` from inside that checkout: its stale kernels
    shadow the build. The harness's token fallback now reads `HF_TOKEN.txt` (gitignored), then legacy
    `hf-token.txt` (now also gitignored; it wasn't before). Under WSL, vLLM leaves pinned memory
    off by default (expected startup warning). **Corrected 2026-09-16**: this is a default, not a hard
    block — `CudaPlatformBase.is_pin_memory_available` (`vllm/platforms/cuda.py`) turns it on when
    `VLLM_WSL2_ENABLE_PIN_MEMORY=1` and the WSL2 kernel is >= 4.19.121 (this box runs 6.6.87); only
    older kernels are refused outright. So it does not by itself rule out `--engram-config
    cpu_offload`, though Flash-Next still needs far more than this box's VRAM either way. Don't trust
    `/proc/<pid>/environ` for vLLM processes: `setproctitle` overwrites the start of it. Slow downloads
    that day (~1.2 MB/s) were the network (off-site Wi-Fi), not vLLM, Xet or the token. Full list:
    the troubleshooting section of `test-plan-5060ti.md`. A manual `vllm serve` also needs the venv
    activated: FlashInfer JIT-compiles its sampler during warmup and calls `ninja` from
    `~/vllm-env/bin` (the harness puts that folder on PATH itself).
    **FIRST WORKING vLLM RESULT on the RTX 5060 Ti (2026-09-15, by hand; harness run B4: 14B AWQ `python_safe_div` PASS, 33.5 tok/s)**:
    `Qwen2.5-Coder-7B-Instruct-AWQ` serves at 75-81 tok/s (streaming TTFT 50 ms, KV 119,760 tokens
    at 0.90 memory use), with `CUDA_HOME=/usr/local/cuda-13.0` after installing `cuda-toolkit-13-0`.
    Tool calling with `tool_choice=auto` fails: the 7B model wraps calls in `<tools>` instead of
    `<tool_call>`, so the `hermes` parser misses them; `tool_choice=required` or a named function
    works. Under WSL mirrored networking, `curl` to `127.0.0.1:8000` hangs for vLLM (bound to
    `0.0.0.0`); use the box's address. Details: `test-plan-5060ti.md` B3 and Troubleshooting.
    `Qwen2.5-Coder-14B-Instruct-AWQ` (same day): 43-44 tok/s, TTFT 53 ms, KV 9,152 tokens at
    `--max-model-len 8192 --gpu-memory-utilization 0.92`. 0.95 can't start: Windows holds ~1.1 GiB of
    the card, which `nvidia-smi` inside WSL doesn't show (check `torch.cuda.mem_get_info()`). Tool
    calling fails with `tool_choice=auto` exactly like the 7B (a system prompt only changed `<tools>`
    to `<json>`), so the Qwen2.5-Coder family needs `required`/named tool choice for agentic use.
    **Agentic pick: `cyankiwi/Qwen3.5-9B-AWQ-4bit`** (same day, by hand, `--tool-call-parser qwen3_coder
    --reasoning-parser qwen3`): tool calls PASS with `tool_choice=auto` (thinking on and off), plus
    required, named, a tool round trip and a no-tool question. ~60 tok/s, TTFT 40 ms, 7.55 GiB weights,
    KV 127,272 tokens at 0.92 with `--max-model-len 32768` on that day's build (Gated DeltaNet
    hybrid). **MEASURED PROPERLY 2026-09-17**: the KV pool is **6.75 GiB = 209,615 tokens** and is
    essentially independent of `--max-num-seqs` — 8 slots costs 0.03 GiB (0.5%), A/B/A/B with each
    start gated on an idle GPU, reproducing to the token. The 127,272 figure is NOT reproducible on
    the current build at any setting (even 32k/default gives 178,086); treat it as stale. The trap
    that produced it: servers started back-to-back measure whatever VRAM the previous one has not
    finished releasing, so always wait for `nvidia-smi` to show an idle card before comparing two
    configurations. Steps and results: `vllm-plan.md`. Harness
    entry `qwen3.5:9b-awq` in `models/16gb.vllm`, not yet run (the harness passes any param, `reasoning_parser`
    included, to `vllm serve`). Every `vllm serve` shell needs
    `CUDA_HOME=/usr/local/cuda-13.0`: `~/.bashrc` puts CUDA 12.8 first on PATH, and without it FlashInfer
    fails with a misleading `FlashInfer requires GPUs with sm75 or higher`. 2026-09-16: the
    `llm-service-provider` selftest (Claude Code through its gateway, served as `local-coder`, 65536)
    PASSES in 4 turns and 20 s; Claude Code accepts vLLM's thinking blocks, and prefix caching brings
    time to first token from 7.0 s to ~0.8 s. Now built in as that repo's machine profile `rtx5060ti`
    (one vLLM process for both lanes; `smoke.sh` checks the health status code now): smoke 9/9 and
    selftest both lanes PASS through `serve-vllm.sh` + the gateway. Its systemd units are installed and
    running on that box since 2026-09-16 (`llm-gateway` + `vllm-local-coder`, enabled at boot), so the
    lane holds most of the card: run `~/GIT/llm-service-provider/bin/llmctl stop` before benchmarking
    there. Since 2026-09-16 that lane may instead be llama-server serving `qwen3.8-flash-next`
    (~10.5 GB VRAM plus ~75 GB of page cache) — check `backend:` in its status output. Its `awtunnel` was disabled (`TUNNEL=off`) until the Hetzner host had that box's key; since
    2026-09-24 the tunnel is on and the remote pipeline sends real work to its `local-coder` lane, so a
    benchmark there must stop that lane first (`llmctl stop`, which the pipeline sees as a 503) or be
    coordinated (`./tunnel.sh off` keeps the pipeline out while you benchmark). Also 2026-09-16: that lane now serves a real
    agent all day through `~/GIT/pi-local-dev` (Pi 0.85.1 on Node 22, provider `llm-service-provider`,
    model `local-coder`) — a 79-message games session ended 42 turns on `toolUse` with no token-ceiling
    stop, which is the agentic-use evidence this benchmark itself cannot produce. Two facts from that:
    the lane emits reasoning on every turn whatever the client's thinking setting (the backend lever is
    `--default-chat-template-kwargs '{"enable_thinking": false}'`, which would cover both lanes here),
    and `llmctl stats` records OpenAI-style clients as `kind = chat` with full token/stop/tool detail
    since that day's gateway fix, while `llmctl status` names the model behind each lane.
  - **`qwen3.8-27b:nvfp4-next` CONFIRMED 2026-09-24/25** — the actual benchmark run this whole
    `models/2x16gb.vllm` target was built toward. QUASAR-QAT NVFP4 W4A4, `tp=2`, vLLM main
    (`0.30.1rc1.dev68+gbbd7c24d6`): **27/28 effective coding pass, `python_hashmap` passes
    despite 4-bit activations, ~32 tok/s single-stream, context clean through 128k.**
    `node_paratrooper` (L6-full) borderline (1/7) — the same cross-GPU tensor-split fragility
    already confirmed for `qwen3.8:27b` on llama.cpp, now confirmed on vLLM's `tp=2` path too
    (cross-engine, not an llama.cpp quirk). Real concurrency data from the serving deployment:
    ~35 tok/s at 1 concurrent agent, ~51 tok/s aggregate at 8. `models/2x16gb.vllm` updated with
    the exact config that was run (dropped `enforce_eager`, added `language_model_only` +
    `max_num_seqs=4`). Full writeup: `reports/models-status-Sept-2026.md`'s dedicated vLLM
    section; the raw runs + a shareable `statistics.sh`-format report are now also in
    `docs/reports/qwen3.8-27b-nvfp4-2x-rtx5060ti-vllm-export.json` and `...vllm.md` (pulled
    into this repo 2026-10-04 from the vLLM box) — `./statistics.sh --import
    docs/reports/qwen3.8-27b-nvfp4-2x-rtx5060ti-vllm-export.json` pulls the 3 runs into
    `output/` so they show up in any `statistics.sh` view alongside the llama.cpp rows; not yet
    run, so those rows aren't in `output/` yet. **Practical read**: llama-server + `qwen3.8:27b`
    single-GPU is still faster for one user (45 vs 32 tok/s) and more reliably reaches L6-full;
    vLLM's real win is concurrency. **Reading vLLM's per-task `tok_per_s` column**: vLLM's API
    has no prefill/decode split like llama.cpp's, so the harness divides generated tokens by
    total wall time — for coding tasks (short prompts) that's effectively decode speed, but for
    the `context_*` tasks (which emit ~15 tokens after a 7k-100k-token prompt) the same column
    is actually prefill speed in disguise: context_128k's "0.2 tok/s" is not a catastrophic
    decode collapse, it's 100,534 prompt tokens in 71.1s (~1,414 tok/s prefill). Don't read a low
    vLLM `ctx_*` tok/s figure as a decode regression without checking prompt_tokens/wall_s first.
  - Both picks trade "best documented capability at this VRAM size" for "most likely to actually
    load cleanly on the first try" — deliberately, since this plugin has never been exercised on
    this rig. Once either loads successfully, that's the point to branch out to a GDN-hybrid or
    MXFP4 model and see what actually happens.
- **MoE GGUF — patched vLLM** (2026-07-06, historical): `--quantization gguf` (ally's patched flag, not
  stock `--load-format gguf`) successfully loads Qwen3-Coder-30B-A3B MoE GGUF. Results:
  15/16 eligible tasks PASS at 31.2 tok/s (tp=1, single RTX 4090). python_hashmap TESTS_STILL_FAIL
  (base model gap — same as AWQ; see below). KV headroom caps at ~13760 tokens on single 24 GB
  due to GGUF loader workspace overhead (~5 GB); max_model_len=8192 is the practical ceiling.
  Speed: ~10% faster than AWQ tp=1 (28.5 tok/s) but 4× slower than llama-server (115 tok/s);
  gap is engine-level, not format. Harness uses `--quantization gguf` by default for GGUF mode;
  set `gguf_load_format=legacy` in model params to revert to `--load-format gguf` (legacy).
  Stock vLLM still fails with `Failed to map GGUF parameters: model.layers.X.mlp.experts.*` for
  any MoE / A3B model — the patch is required. Dense models (14B, 32B, 70B) work with stock vLLM.
- **vLLM single-request speed**: ~31 tok/s (GGUF tp=1) / ~28 tok/s (AWQ tp=1) vs llama-server
  ~115 tok/s for the same A3B MoE model — 4× engine-level gap confirmed on both GGUF and AWQ
  paths. tp=2 PCIe adds all-reduce overhead (16.6 tok/s). Crossover point: vLLM wins only at
  concurrent requests (continuous batching). For single-user coding workloads, llama-server is
  the clear choice. AWQ tp=1 is preferred over tp=2 on mismatched PCIe GPUs.
- **python_hashmap and vLLM**: TESTS_STILL_FAIL on AWQ (cpatonn standard base) and GGUF Q4_K_M
  (standard base). Confirms the PASS in qwen3-coder:30b-1m (llama-server) is specific to the 1M
  fine-tune checkpoint — not a GGUF/llama-server precision artifact. Do not apply f16 KV to
  paper over this; it is a base model capability gap.
- **Single-GPU 24 GB ceiling for 32B Q4_K_M**: `max_model_len=8192` with `enforce_eager` +
  `gpu_mem_util=0.94`. Thinking models (deepseek-r1, qwq) hit a 7 680-token effective output
  cap (`max_model_len − 512`) which exhausts the reasoning budget before `BEGIN_FILE` on L3+
  tasks (NO_BLOCKS). Same tasks pass on llama-server at `max_ctx=32768`.
- **Qwen3 thinking control**: `vllm_client.py` sends `chat_template_kwargs: {enable_thinking: think}`
  so vLLM behaviour matches llama-server for thinking/non-thinking variants. Non-Qwen3 models
  ignore this field silently.
- **HF-format mode (GPTQ/AWQ/safetensors)**: omit or set `gguf-file` to `-` in the `.vllm`
  model file; harness serves `hf_repo` directly without `--load-format gguf` or `--tokenizer`.
  Some GPTQ repos (e.g. AxisQuant/Qwen3.6-27b-gptq-int4) trigger vLLM's Mamba/SSM architecture
  handler for pure-transformer models, requiring `enforce_eager,max_num_seqs=1` to bypass CUDA
  graph Mamba-block allocation errors. AxisQuant GPTQ: 18/19 coding, 23 tok/s — worse than
  bartowski GGUF on llama-server (19/19, 36 tok/s) on both quality and speed. GPTQ INT4
  calibrated on C4 generic text fails `python_hashmap` (same `_EMPTY` omission as q8_0 KV).
  **AWQ preferred over GPTQ**: AWQ calibration is more representative than C4-calibrated GPTQ
  for coding tasks. Priority AWQ candidates: Qwen3.6-27B-AWQ (avoids Mamba/SSM config.json
  misdetection), Gemma4-26B-AWQ. Repo IDs to confirm before adding to model files.
- **FP8 KV cache**: param `kv_cache_dtype=fp8` → `--kv-cache-dtype fp8`. Halves KV memory,
  enabling longer contexts (e.g. deepseek-r1:32b 32k→64k on tp=2). **Caution**: verify
  `python_hashmap` does not regress — the task is precision-sensitive at KV boundaries. If it
  fails with fp8 KV, revert that model to `kv_cache_dtype=auto` (fp16 effective).
- **Prefix caching**: param `enable_prefix_caching` (bare boolean) → `--enable-prefix-caching`.
  Always enable for coding benchmarks — reduces TTFT on repeated system prompts. No quality impact.
- **Recommended baseline params for tp=2 coding workloads** (not yet tested on this bench):
  `tp=2,dtype=auto,kv_cache_dtype=fp8,enable_prefix_caching,gpu_mem_util=0.94,max_model_len=65536`
  Two notes from the 2026-09-17 single-card measurements: `max_num_seqs` can be set from the client
  count rather than hoarded (it costs ~0.5% of the KV pool, not the large fraction once assumed),
  and `gpu_mem_util=0.94` only works where nothing else holds the card — under WSL the display GPU
  loses ~1.1 GiB invisibly, which is why the 5060 Ti lane runs 0.92.
- **Concurrency strength — MEASURED 2026-09-17, no longer an open question.** vLLM's primary
  advantage over llama-server is multi-request scheduling, and `vllm bench serve` quantifies it
  (this build ships `vllm bench {serve,latency,throughput,sweep,startup}`; there is also a `BFCL`
  dataset that replays Berkeley Function-Calling traffic, untried here but the obvious next step for
  an agentic lane). On one RTX 5060 Ti with Qwen3.5-9B AWQ, 12k-token prompts, 256-token answers,
  cold prefix cache:
  | `--max-num-seqs` | concurrency | output tok/s | median TTFT | mean TPOT |
  |---|---|---|---|---|
  | 2 | 1 | 28.5 | 4.4 s | 17.8 ms |
  | 2 | 2 | 53.2 | 3.0 s | 24.1 ms |
  | 2 | 4 | 53.5 | 8.3 s | 25.5 ms |
  | 2 | 8 | 39.4 | 46.2 s | 33.3 ms |
  | 8 | 4 | 44.1 | 7.4 s | 59.6 ms |
  | 8 | 8 | 49.9 | 7.5 s | 119.2 ms |
  Aggregate throughput doubles from one client to two and then stops at the slot count; beyond it
  requests queue (at 2 slots and 8 clients, half wait 46 s for a first token and throughput *falls*).
  More slots remove the queue but split the GPU: per-stream decode goes ~30 -> ~8 tok/s at 8-way.
  Per-stream decode alone is ~56 tok/s; 12k-token prefill runs ~2,700 tok/s, which is why the
  concurrency-1 row reads 28.5 (4.4 s of prefill inside each request). Choose `--max-num-seqs` from
  the client count, not from VRAM — KV never binds here (8 x 12k = 96k against 209k available), and
  the flag itself costs only 0.5% of the pool. Real agent traffic is faster than this table because
  it hits the prefix cache 95% of the time; `--dataset-name random` never does.
  **Prompt length decides whether concurrency helps.** Same lane, 4 slots, replaying real
  tool-calling traffic (BFCL: `--dataset-name hf --dataset-path
  gorilla-llm/Berkeley-Function-Calling-Leaderboard`, ~450-token prompts, 24 requests, 2026-09-18):
  | concurrency | duration | output tok/s | median TTFT | mean TPOT |
  |---|---|---|---|---|
  | 1 | 77.3 s | 55.8 | 172 ms | 16.9 ms |
  | 4 | 24.7 s | **176.2** | 191 ms | 20.1 ms |
  **3.1x aggregate throughput with latency essentially unchanged** — the opposite of the 12k-prompt
  table above, where a fourth client only queued. Short prompts make prefill cheap, so the GPU
  spends its time decoding and genuinely parallelises; long prompts make prefill the bottleneck and
  extra clients wait. Agentic traffic is short *per tool call* but carries a large conversation
  prefix, so real sessions land between the two tables — which is exactly why prefix caching matters
  here. 24/24 requests succeeded, so real function schemas round-trip through the lane and its
  `qwen3_coder` parser cleanly; note vLLM's bench measures latency and throughput, NOT tool-call
  correctness (that needs BFCL's own scoring harness).
- **WSL2 mirrored-mode**: startup uses log-based readiness detection; inference uses LAN IP
  fallback. See `lib/vllm_client.py` `_wait_ready()` and `_detect_connect_url()`.

