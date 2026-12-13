### Working Agreement for AI Assistants (Claude / local model)

You are helping build a local benchmark harness repo. Optimize for correctness, reproducibility, and maintainability.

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
- `num_predict` default is 400 for simple/instruct models. Use 8000+ for thinking models
  (qwen3.5, gpt-oss:120b, deepseek-r1, etc.) — their reasoning tokens consume the budget
  before the answer. All 19 coding tasks now have `min_predict` set (8000–24000) so they
  floor the budget even when `--num-predict` is not passed; previously python_safe_div,
  dotnet_sas, python_multifile_rename, python_ledger_bug, node_debounce,
  python_merge_intervals, awk_csv_stats, and java_word_freq had `min_predict=None` and
  silently failed with NO_BLOCKS TRUNCATED for thinking models on bare `./run.sh` calls.
  `compare.sh` sets `--num-predict 8000` explicitly; 4800 was insufficient
  for gemma4:26b verbose preamble tasks and gpt-oss:20b complex tasks; 2400 was too few for
  qwen3.5:35b on basic tasks; 1200 was too few for gpt-oss:120b on complex tasks (CSV parser
  ran out mid-reasoning). Note: gpt-oss:20b and gemma4:26b are NOT thinking models — do not
  mark them `thinking` in model files; the "After your reasoning" prefix causes planning loops.
  - **gpt-oss:20b "semi-thinking"**: generates verbose reasoning in plain text output (not
    `reasoning_content`) on L2+ tasks; exhausts 4800 token budget before BEGIN_FILE on
    python_expr_eval and python_tokenizer; needs 8000+ for those tasks (compare.sh now uses
    8000). At 8000 tokens the reasoning length is non-deterministic — in the 2026-05-25
    official compare.sh run, verbose reasoning exhausted the budget before BEGIN_FILE on
    python_minheap, python_dijkstra, python_hashmap, python_tokenizer, and node_para_combat
    → 22/33 (down from 26/33 in the 2026-05-24 run; same root cause, different reasoning
    length). Skill <L1 because context_64k also fails with a wrong answer (TESTS_STILL_FAIL
    — retrieves RC-5000 instead of correct value; passes at context_32k and context_128k;
    appears to be a retrieval failure specific to that context depth, not a token budget
    issue). Results for this model are inherently variable between runs.
    **CONTEXT (2×24 GB, CONFIRMED 2026-08-13, ls 10094)**: 4/6 — ctx_8k *82.6 (7.6s),
    ctx_16k *75.7 (10.9s), ctx_32k *71.5 (15.8s), ctx_128k *39.3 (81.3s) PASS; ctx_64k
    TESTS_STILL_FAIL *55.4 (36.1s — consistent with prior known wrong-retrieval at this depth);
    ctx_256k CTX_TRUNCATED — architecture hard limit n_ctx_train=131072 (same as qwen2.5-coder:32b);
    max_ctx=262144 was wrong, corrected to max_ctx=131072 in 2x24gb.txt. GPU1 max 63°C.
    **MULTIHOP (2×24 GB, CONFIRMED 2026-08-13, ls 10094)**: 2/3 — forward PASS *13.4 tok/s
    (178.5s — verbose reasoning ~2380 tokens), reverse PASS *59.3 tok/s (23.1s), distractor
    FAIL TESTS_STILL_FAIL *71.9 tok/s (24.2s). Speed non-deterministic — same semi-thinking
    variability as coding tasks. GPU1 max 58°C.
    Adding `thinking` does NOT help — it causes a different planning loop. It is correctly
    left without the `thinking` flag.
  - **gemma4:26b verbose preamble**: generates a long task description + approach summary
    before BEGIN_FILE regardless of the system prompt; exhausts 4800 tokens on complex tasks
    (node_csv_parser, python_lru_cache, python_tokenizer, multihop_forward, csv_nordic_property).
    Needs 8000+ for L2+ tasks; compare.sh now uses 8000 which fixes many tasks.
    CONFIRMED 2026-07-22 (--num-predict 16000 candidate run): node_csv_parser STILL TRUNCATED at
    16000 tokens (135s, 119 tok/s — full 16k budget consumed by preamble + partial code); verbose
    preamble is structural and does not improve with higher budget. csv_nordic_property at 16k:
    TESTS_STILL_FAIL quickly (22s, ~2.6k tokens — capability gap, not budget issue).
    Also causes NO_BLOCKS on node_para_entities (L6 step 3): the step 3 prompt includes
    reference implementations for steps 1-2, making the context significantly larger;
    verbose preamble exhausts the budget before END_FILE even at 8000 tokens.
  - **qwen3.5:35b over-reasoning**: even python_hashmap at min_predict=16000 is exhausted
    by reasoning alone (wall 100s × 158 tok/s ≈ all 16000 tokens); consider 24000 for that task.
    Passes context_128k at 104.4 tok/s (2026-05-20 default run) — retrieval questions are
    answered quickly and don't exhaust budget. Budget exhaustion applies to coding tasks at
    131k context: thinking tokens fill the 8000 budget before BEGIN_FILE (response_truncated,
    plain-text reasoning emitted). Use 16000+ num_predict for coding tasks at large context.
    Despite over-reasoning on simpler tasks, achieves L6 4/4 on stepped tasks (2026-05-19,
    149 tok/s) — the only model to pass node_para_entities (step 3) in the coding5 set.
    In the default 7-model set (2026-05-20): gpt-oss:20b and qwen2.5-coder:14b also pass
    step 3, but gpt-oss:20b fails step 4 (NO_BLOCKS) and qwen2.5-coder:14b fails steps 1, 2,
    4. qwen3-coder:30b (now qwen3-coder:30b-1m in default.txt since 2026-05-24) fails step 3
    despite perfect 19/19 on coding tasks; the 1M variant has identical L6 behavior.
  - **carnice:35b MTP overhead**: MTP head causes ~4-5× speed penalty vs base qwen3.6 (41 tok/s
    coding-only, 27 tok/s full run with context, vs 134 tok/s base). Full 29-task run takes 96 min
    vs 10 min for qwen3.6. Context speed collapses to 6.2 tok/s at 128k (1504s) — slower than
    RAM-bound gpt-oss:120b (16.9 tok/s). Also prone to NO_BLOCKS on complex tasks (node_para_core,
    node_para_entities, csv_nordic_property, node_paratrooper, python_merge_intervals): verbose
    reasoning exhausts 8000-token budget before emitting BEGIN_FILE. python_merge_intervals
    specifically: 8000 tokens entirely consumed by reasoning at 270s even with min_predict=8000;
    needs ~12000+ for carnice on this task. 17/19 coding (2026-05-24) but impractical for any
    workload beyond short coding tasks on 24 GB.
    Spec decoding (--spec-type draft-mtp) disabled — harms determinism at temperature=0.
  - **qwen3-coder:30b partial-method-completion**: on tasks with "Do not modify any other
    method" instruction, may output just the class body and drop module-level declarations
    (DEFAULTS, mulberry32) — produces `ReferenceError: DEFAULTS is not defined` at runtime.
    Step 2 stub now includes explicit "Output the complete file" instruction. Otherwise
    achieves 15/15 on coding tasks; passes L6 step 4 (full scaffolding eliminates the issue).
- **Reasoning is OFF for Qwen3-family models on llama-server unless `--think` is passed (verified 2026-10-23,
  `bench.py`: `think=args.think`, default False → `enable_thinking: false`).** The `thinking` keyword in `models/*.txt` only
  switches the system prompt (and the planning-loop warnings above concern the "After your reasoning" prompt). So every
  qwen3.5/3.6/3.8 result in this file ran without reasoning; gpt-oss and deepseek-r1 reason regardless. A model sold on
  reasoning efficiency (Swift 1.5) can only show it with `--think`. **First measurement (t28, 2026-10-23):** reasoning on
  gives qwen3.8:27b no extra pass on the spot set (9/10 vs 10/10 off) for 6× the tokens; it ran out of budget on
  node_paratrooper. These single-shot tasks reward reasoning off.
- **Not every template obeys `enable_thinking` (2026-11-19).** Tencent Hy4-flash's reads only `reasoning_effort` (max/high/low/no_think,
  default high), so with the harness default it still reasons — in plain text, out of budget (5/10). Reasoning off for such a model:
  `chat_template_kwargs={"reasoning_effort":"no_think"}` in its model line (passed as one argument, `tests/test_llama_server_flags.py`).
  A new model whose first answers open with "We need ..." prose before BEGIN_FILE is the sign to check its template.
  Same for **Inkling 2** (2026-11-25): its template reads only `reasoning_effort` (default 0.9 = high; "none" = off), so its model
  line carries `chat_template_kwargs={"reasoning_effort":"none"}`; Kolibri-1.1's template does honour `enable_thinking`. Read
  `tokenizer.chat_template` from the GGUF (gguf-py `GGUFReader`) before a new model's first run.
- **Order-independent by default (since 2026-10-14):** llama-server gets one slot (`--parallel 1`) and no prompt cache, so
  an answer does not depend on the tasks before it (Known Issues "task order"); `BENCH_ORDER_INDEPENDENT=0` to undo.
- `--warmup` sends a 5-token dummy prompt to each model before the benchmark loop to force
  model load from RAM/disk. Eliminates the cold-start wall-time penalty on the first task
  (gpt-oss:120b first task was 399s cold vs 68s warm). Enabled by default in `compare.sh`.
- Default `--model-timeout` is 300s for `bench.py`. `compare.sh` sets `--model-timeout 1200`
  because large RAM-bound models (gpt-oss:120b) at ~1–2 tok/s need up to
  ~1200s for 1200 tokens; 300s causes spurious TOOL_ERROR timeouts on those models.
  Individual tasks may raise it with `model_timeout` on the Task dataclass (e.g. context_128k
  uses 3600s and context_256k uses 7200s because prompt-eval alone can exceed 1200s). The
  effective timeout is `max(--model-timeout, task.model_timeout)` since 2026-10-09 — before that a
  task's value REPLACED the global one, so csv_nordic_property's 600s cut off slow models even
  under `--model-timeout 2400` (TOOL_ERROR results for slow models on tasks with a smaller
  `model_timeout` before that date are suspect).
  Note: qwen3-coder:30b at context_128k (ctx=131072) on RTX 3090 24GB ran at 3.8 tok/s for
  1870s — KV cache for a 30B model at 131072 ctx fills ~24GB and partially spills. Within
  the 3600s per-task timeout but adds 31 minutes to the compare run.

#### Per-Model Benchmark Results

One row per (model, GPU config) — the same model can score differently across configs (see the
cross-GPU floating-point sensitivity rule below), so config is part of the key, not a footnote.
"—" = not run at that config. Coding/Web/L6-stepped/Multihop are "pass/total"; L6-full is the
single `node_paratrooper` from-scratch task (PASS/FAIL/untested); Context is the highest
successfully-reached ctx tier (not the per-tier speed breakdown, which is dropped except where a
specific tier's number is cross-referenced elsewhere in this file — those are called out in Notes).

| Model | Config | Coding | Web | L6-step | L6-full | Context | Multihop | tok/s | Notes |
|---|---|---|---|---|---|---|---|---|---|
| qwen3-coder:30b-1m | 2×24GB | — | — | — | — | 6/6 (256k) | 3/3 | 49.1 avg (ctx) | q8_0 KV. context_256k 13.6 tok/s — slower than quest:35b (52.4) and noctrex-qwen3.6:35b (46.1) at same ctx; "1M" long-context arch pays per-token overhead even at 256k despite smaller KV. multihop 56.1 avg. max_ctx=262144. |
| devstral-small-2 | 1×24GB | 17/19 | — | — | — | 5/6 (128k) | 3/3 | 54.6 (coding) | Mistral/lmstudio dense 24B Q4_K_M, q8_0 KV. FAILS: csv_nordic_property (L3), node_slugify (L2, genuine regex/casing capability gap, not format) → Skill L1. PASS incl. python_hashmap (L5, q8_0 KV fine on this non-qwen3.6/3.8 arch) + python_dijkstra. Speed 53.8–56.2 tok/s narrow range (dense). llama-server ~54 tok/s vs ollama ~17 tok/s (3.2×). |
| devstral-small-2 | 2×24GB | — | — | — | — | 5/6 (128k) | 3/3 | 26.8 (ctx) | 3.6× faster at ctx_128k vs single-GPU (18.6 vs ~5.2 tok/s). multihop 27.9 avg. Full profile: 17/19 coding + 5/6 ctx + 3/3 multihop, Skill L1 (node_slugify cap). max_ctx=131072 (256k SKIPPED_CTX). |
| qwen2.5:72b-q4 | 3×24GB | spot 6/10 | — | — | FAIL | — | — | 8.7 | REJECTED (below 8/10). bartowski Q4_K_M, 44.2 GB, tensor_split=1\|1\|1, q8_0 KV. PASS: safe_div, slugify, lru_cache, csv_nordic (346s), csv_parser, expr_eval. FAIL: tokenizer, **hashmap (genuine capability gap, not q8_0 precision — Qwen2.5-coder:32b passes hashmap at q8_0)**, node_para_core, paratrooper. csv_nordic+csv_parser PASS here proves the prior 48GB 4/8 failures were a ctx=16384 artifact, not a capability gap. 6× slower than gpt-oss:120b (55 tok/s) at lower quality; coding fine-tune (qwen2.5-coder:32b, 19/19) beats this larger instruct model. Not added to any model set. |
| llama3.3:70b | 2×24GB (4090+3090) | spot 5/7 | — | — | — | 32768 (confirmed safe) | — | 19.8 | CONFIRMED 2026-06-14, bartowski Q4_K_S (~37GB), tensor_split=1\|1, q8_0 KV, PCIe-bound (no NVLink). PASS: csv_nordic_property, python_tokenizer, node_para_core. FAIL: python_hashmap, node_csv_parser (TESTS_STILL_FAIL). ~11GB KV across both cards. |
| llama3.3:70b | 3×24GB (tensor_split=1\|1\|1) | spot 6/10 | — | — | — | — | — | 17.4 | CONFIRMED 2026-06-23, Q4_K_M (~40GB), q8_0 KV, max_ctx=65536. FAIL: node_csv_parser, python_hashmap, csv_nordic_property, node_para_core. **SKIPPED/not downloaded further** — dominated by qwen3-next:80b (better quality + faster on the same 72GB tier); kept as a reference config only, not promoted. |
| qwen2.5-coder:32b-q4 | 2×24GB | 19/19 | 4/4 | — | FAIL | 32768 (hard cap) | 3/3 | 36.5 | Full 33-task 2026-06-26: 28/33, Skill L2 (38-task scoring includes L6). CODING PERFECT incl. csv_nordic, csv_parser, expr_eval (where deepseek-r1:32b loops forever), dijkstra, para_turret/entities/combat. FAILS: node_para_core (L3 game-logic gap, shared with qwen3-next:80b, quest:35b), paratrooper (universal wall). **Context ceiling: server silently caps ctx=32768 regardless of max_ctx config, confirmed even at 72GB VRAM (3×24GB) — not a VRAM artifact, internal to GGUF metadata (likely RoPE/n_ctx_train).** context_64k/128k → CTX_TRUNCATED; 256k → SKIPPED_CTX. python_hashmap PASS at q8_0 KV (the q8_0 precision issue is specific to 27B dense, not 32B). Web 4/4 incl. fastapi (field_validator+.strip()). Added to 24gb.txt + 2x24gb.txt. |
| deepseek-r1:32b | 2×24GB | 18/19 | — | 3/4† | — | 4/6 (64k) | 3/3 | 31.4 (coding), 18.2 (multihop) | Q4_K_M ~20GB, max_ctx=32768 hard cap on 24GB. FAIL: python_expr_eval — infinite reasoning spiral ("code is correct. But..."), not fixable by budget/ctx. ctx_128k NO_BLOCKS (thinking exhausts 8000-budget at 128k prompt, ~1584 reasoning tokens at ctx_64k alone); ctx_256k SKIPPED_CTX (arch limit 131072). †L6-stepped not separately run; full 33-task score was 23/29 eligible (~29 tok/s, 2026-05-22). |
| qwq:32b | 1×24GB | — | — | — | — | — | — | ~6 | Q5_K_M ~22GB. Effectively unusable on 24GB — KV thrashing. 11/24 tasks pass. Server silently caps max_ctx 65536→32768 under VRAM pressure. Needs true 32GB; set max_ctx=32768 to avoid CTX_TRUNCATED. |
| codestral:22b | 1×24GB | — | — | — | — | hard 32k limit | FAIL | ~50 | Dense 22B ~14GB. 15/24. Hard architecture limit of 32k tokens (Codestral v0.1, baked into weights) — CTX_TRUNCATED on 64k/128k/multihop/distractor. No workaround. |
| mellum2:12b-thinking | 1×24GB | 13/19 | — | 2/4 | FAIL | SKIPPED_CTX ≥64k | 2/3 | 254.1 | JetBrains MXFP4 A2.5B, ~6.5GB, Ampere+ required. Full 33-task: 20/33, Skill L1. Fastest model at the time. FAILS: csv_nordic, node_slugify (L2, caps Skill), multifile_rename, node_debounce, dijkstra, **hashmap (hard ceiling for thinking models — 12000-token think budget entirely consumed, not fixable by budget)**. SURPRISE PASSES: node_para_core (where qwen2.5-coder:32b-q4 fails), node_csv_parser (where qwen3-next:80b/quest:35b fail), para_turret. Multihop: passes forward+distractor, fails reverse. |
| mellum2.1:12b-thinking (JetBrains, Q4_K_M 7.5 GB, needs llama.cpp master) | 1×24GB | spot 6/10 | — | — | FAIL | — | — | ~195 | RETRY 2026-10-29 (`output/t32-mellum21-spot.json`, master 522021325, one 4090): REJECTED. Fails csv_nordic, expr_eval, python_hashmap, paratrooper (no truncation). The 2026-10-21 run on master 1242be66f6 (4/10 at 3.7 tok/s, 4090 at ~60 W) was a speed problem only; no op on the CPU now (GGML_SCHED_DEBUG). |
| deepseek-v4.1-flash-1017 (ISTA GSQ-RCO IQ1_M, 223 GB: 112 GB backbone + 111 GB Engram on disk; 763B MoE) | 3×24GB via --fit, llama.cpp master 522021325 | 18/19 (reasoning off; python_hashmap PASSES with reasoning on) | 3/4 (fastapi: connection dropped, infra) | 4/4 | FAIL (off: 39/40, test at game.test.js:166; on: out of 24k budget) | 3/3 within its 32k cap | 5/5 | 6.2 (off) / 10.0 (on) | Spot 2026-11-01 reasoning off 8/10 (`t37`); rest of the default set + diag sets the same day (`t38`): coding 11/11, web 3/4, L6-stepped 4/4 (a chain completer), context 8k-32k 3/3, multihop 5/5, gamedev_diag 19/21, fastengine_diag 18/18. **Reasoning on (effort 50, `t38-dsv41-think-spot`): spot 9/10 at 10.0 tok/s, python_hashmap PASS** (the 1.75-bit build fails it with reasoning off), 43.8k tokens in 79 min; node_paratrooper ran out of its 24k budget. Prefill only 61 tok/s; the largest model run on stock llama.cpp here. Capability reference, not a practical model. |
| deepseek-v4.1-flash-1017-coder (ISTA GSQ-RCO Coder IQ2_XXS, half the experts pruned for code: 72.1 GB backbone + the 110.6 GB Engram on disk, 183 GB) | 3×24GB via --fit, llama.cpp master 6cb3e672e | 17/19 (reasoning off) | 4/4 | 4/4 | FAIL (off 37/40; on: out of 24k budget) | 3/3 within its 32k cap | 5/5 | 11.8 (spot) / ~18 (rest) | Spot 2026-11-03 (`t41`) 8/10, rest of the profile + reasoning-on spot (`t42`, 23:29-00:58, lane window). **Coding 17/19 off**: python_hashmap 6/11 (tombstones, as the unpruned IQ1_M) and python_dijkstra EDITED_NONEDITABLE_FILE (wrote `diijkstra.py`: a one-token slip at 1 bit). Web 4/4 (unpruned 3/4 by a dropped connection), L6-stepped 4/4, multihop 5/5, gamedev_diag 20/21, fastengine_diag 17/18. **Reasoning on (effort 50): spot 8/10** — hashmap PASSES (as the unpruned build), but csv_nordic fails 14/14 tests and paratrooper runs out of 24k; unpruned 9/10. 38.9k tokens in 50 min. The pruning kept the profile within a task of the unpruned build at ~2-3× its speed; still a capability reference, not a lane model. **GGUF deleted 2026-11-04.** |
| inkling-2-small (Thinking Machines, 594B MoE, 17B active, 8 of 384 experts; unsloth UD-IQ1_M 178.5 GB) | 3×24GB via --fit + SSD paging, llama.cpp PR #32187 `a45f662666` | spot 9/10 | — | — | FAIL (out of the 24k budget) | — | — | 1.2-1.9 | Spot 2026-11-15 (`output/t61-inkling2-small-spot.json`, reasoning off, 5 h): PASSES every task that finished, incl. python_hashmap, node_csv_parser, python_expr_eval, node_para_core; csv_nordic_property and node_paratrooper hit the 3,600 s timeout (prefill 4-8 tok/s on their 5-6k-token prompts, decode 1.2-1.9 tok/s: 178.5 GB exceeds 72 GB VRAM + 80 GB RAM, so experts page from the SSD); **re-run with a 2 h limit (t62, `output/t62-inkling2-small-timeouts.json`, night 2026-11-16): csv_nordic_property PASS 14/14 (6,973 tokens, 90 min), node_paratrooper ran out of its 24,000-token budget (NO_BLOCKS, 94 min) → spot 9/10**, the score of the best 3×24 GB models. GGUF deleted 2026-11-16. **Probably ran at high reasoning effort, not off:** Inkling-2-Mini's template (2026-11-25) reads only `reasoning_effort` (default 0.9 = high; "none" = off) and ignores `enable_thinking`; the Small's file is deleted, so its own template could not be checked. Needs PR #32187's llama.cpp (`~/GIT/llama.cpp-inkling-pr`): master e574a17b0's merged Inkling 2 support (#32217) refuses unsloth's files (missing `inkling2.attention.relative_length`). Capability reference, not practical here. |
| hy4-flash (Tencent Hy4 flash, 220B MoE = 155.5B + 63.5B Engram, 12B active; AngelSlim IQ2_AH 135 GB: 71.6 GB backbone + 63.4 GB Engram) | 3×24GB via --fit, llama.cpp PR #32517 `0a054d0b02` (`~/GIT/llama.cpp-hy4`) | 17/19 | 4/4 | 4/4 | FAIL (38/40) | 6/6 (256k: 10.2 tok/s, 992 s; t66) | 5/5 | ~22 | **Full default set 2026-11-19: 33/36 eligible in 25 min, 36/39 with t66's context_64k-256k (all PASS at `max_ctx=262144`; 128k 11.9, 256k 10.2 tok/s, prefill 327/204)** (`output/t65b-hy4-flash-spot.json` + `-rest`, reasoning off via `chat_template_kwargs={"reasoning_effort":"no_think"}`; 64k+ SKIPPED_CTX by its max_ctx). Fails csv_nordic (13/14), python_merge_intervals (a 10-token file) and node_paratrooper (38/40). **Reasoning on (t124, 2026-12-06): the Q2_K_L file's template accepts only `reasoning_effort` no_think/high (no low: every request HTTP 400); at high all 10 gamedev answers reasoned past 32k (~30 min each), so the run was stopped — reasoning off stays Hy4's setting.** **Rust 6/10 (partial 0.73, `t65b-hy4-flash-rust`): the most Rust passes of any model** (gpt-oss:120b 5/10, 0.82). 70.5 GB VRAM, decode ~22 tok/s, prefill ~500. **The template ignores `enable_thinking: false`** (it reads only `reasoning_effort`: max/high/low/no_think, default high): the first spot (t65) ran at high effort, reasoned in plain text and ran out of budget on 5 tasks (5/10). Needs the PR build (UI assets copied from the master build: the tagless worktree asked for UI release b2062). **Gamedev/fastengine (t65c, `output/t65c-hy4-flash-gd-fe.json`, 106 min at 20 tok/s, no stall): gamedev 15/32 (older 28: 14/28, partial 0.63; new four 1/4), fastengine 3/16 + 1 = 4/17 (older 16: 0.54)**, 9 of 49 do not compile. Mid-table (qwen3.6:27b 0.67, flash-next 0.62; gpt-oss:120b 0.86 / 0.75 stays the C# pick); passes `cs_snapshot_interp` (0/27 in the first wave) and `crossplay_statehash_parity`. **t66:** Rust in reversed order token-identical 10/10 (6/10 again); **GGUF deleted 2026-11-23** (results kept; Strata's Hy4 uses its own `.strata` packs, so this file cannot serve that comparison); **reasoning effort low** (`--think`, 16k budget): spot 4/10 — six tasks reason past the budget (NO_BLOCKS), so reasoning off is the mode for these tasks (as for qwen3.8/swift). |
| hy4-flash-q2 (Serveurperso Q2_K_L 95.5 GB; `hy_v4_flash` in master since #32960, 2026-11-25; in `3x24gb.txt` since 2026-12-02) | 3×24GB `--fit`, llama.cpp master (`~/GIT/llama.cpp-master2` or `-msgfix`) | **19/19** | 4/4 | 4/4 | FAIL | **6/6 (256k: 6.1 tok/s, 501 s)** | 5/5 | 28-35 | Scout 2026-12-02 (`output/t100-hy4q2-*.json`, reasoning off via `reasoning_effort: no_think`, Engram mmap'd): spot 9/10 (IQ2_AH: 8/10 at 21), **Rust 6/10, partial 0.86** (IQ2_AH 0.73), **img2three the best LLM so far** (picture+spec 0.48, SVG 0.64, Blender 0.58 mean partial; 4 passes of 20). Needs no PR build. **Full default set (t102, 2026-12-02, 95 min incl. gamedev/fastengine): 38/39, only node_paratrooper fails** (IQ2_AH 36/39). **Gamedev older 28: 0.76 (15/28)** — second only to gpt-oss:120b (0.86), above gemma4:31b-qat (0.73); new four 0/4 (0.50); **fastengine 16: 0.50 (3/16)** (gpt-oss 0.75); 8 of 49 do not compile, no NO_BLOCKS. |
| hy4-flash on **Strata** (Strata's own SQ-64 `.strata` pack 62 GB + Engram-Q8 67.6 GB; v0.2.24 `strata-hy4` in `~/GIT/Strata-main/build-hy4`, config `~/GIT/Strata-data/bench/hy4-sq64.json`) | 3×24GB layer split, all 56 GB of experts in VRAM, drafting off, reasoning none | **19/19** | 4/4 | 4/4 | FAIL | 5/5 (128k, Strata's cap) | 5/5 | **77-92** | t103 (2026-12-02): **~3× llama.cpp's speed** (Q2_K_L: 28-32). Rust 5/10, partial 0.74 (Q2_K_L 0.86); 16 text image tasks: spec 0.55, SVG 0.62 (≈ llama.cpp), **Blender 0.22 vs 0.58**: two Blender answers stop mid-file (finish "stop" at ~3,200 tokens, no END_FILE), one repeats a line to the 16k limit. **Checked (2026-12-02, streamed probe with `STRATA_DEBUG=1`): the model itself emits Hy4's EOS (id 120025) mid-code, at the same token on every repeat** (3,208 / 3,220 tokens) — Strata's stop handling is right; the SQ-64 build (or Strata's Hy4 numerics) ends the answer early where llama.cpp's Q2_K_L finishes the file. The Hy4 engine rejects `logprobs`. Files kept (`allmodels/hy4-strata/`, 130 GB). Strata's NVIDIA Hy4 GGUF engine takes only Q4_K-family experts, so the Q2_K_L file cannot run there. Server start needs `CC=gcc-13 CXX=g++-13` builds (`__cxa_call_terminate` link error with g++-15). **Full set t105 (2026-12-03, 44 min): default 37/38 (only node_paratrooper), gamedev older 28 0.67 (14/28; llama.cpp Q2_K_L 0.76), new four 3/4, fastengine 0.45 (3/16; 0.50), 12 of 49 do not compile; gamedev_diag 21/21, fastengine_diag 18/18, fastengine_gl 1/9 (0.28).** Same default score at ~3× the speed; a bit weaker on the long C# answers. |
| xing4.1-preview (XingChen-AGI, Apache-2.0, 285B MoE / 17B active, DeepSeek-V3.2 shape; zephel01 91.9 GB GGUF from the FP8 checkpoint) | 3×24GB `--fit` + RAM, llama.cpp master (`deepseek32`) | spot 7/10 | — | — | FAIL | — | — | 17-19 | t104 (2026-12-02): fails csv_nordic (0.93), python_hashmap (0.45), paratrooper (0.88). **Rust 3/10, 0.41; image tasks 0/16 (mean ~0.15)**, 7 of 26 answers out of format: it writes agent-style answers (`<tool_call>bash ... cat`, "Let me first analyze...") although reasoning is off (the template honours `enable_thinking`). A coding-*agent* model; single-shot file output is not its mode. **GGUF deleted 2026-12-02** (entry kept, fetch-hf.sh restores). Far below Hy4-flash Q2_K_L (9/10, Rust 0.86, image 0.48-0.64) at ~half its speed. Not promoted. |
| ling-3.2-air (inclusionAI, MIT, 2026-11-23; 104B MoE / 7.4B active, KDA + MLA hybrid, vision; bartowski IQ4_XS 71 GB) | 3×24GB `--fit`, llama.cpp master3 (`bailingmoe3`) | 18/19 | — | — | FAIL | 5/5 (to 128k; 256k skipped by max_ctx) | 3/5 | ~50 | t121 (2026-12-05, a scout miss found late): default 35/38 eligible, diag 37/39, but **gamedev 0.27 (2/28), fastengine 0.12, Rust 0.38, GL 0/9, image ~0.05** — general coding yes, game/graphics code no. Not a pick. |
| flint-v1.1 (RecursiveSI, 39.8B MoE / 2.5B active, ggml-org Q4_K_M 23.4 GB) | 3×24GB `--fit`, llama.cpp master | spot 8/10 at 24k (6/10 at 8k) | — | — | FAIL | — | — | 87 | t110/t110b (2026-12-03): the template has no reasoning switch and the model reasons in plain text: at 8k-12k budgets spot 6/10, Rust 0/10, image 0/16 (out of budget); **at `--num-predict 24000` spot 8/10, passing python_hashmap, node_csv_parser and node_para_core** (v1: 7/10 on agent-format habits). A reasoning model, not a format failure. **t111 at 24k: Rust 0.16 (1/10, 6 out of budget), gamedev older 28 0.33 (9/28, 18 out of budget), new four 0/4** — its plain-text reasoning outgrows even 24k on longer tasks; useful only for short coding answers. |
| designworld-35b (FineEnvs DesignWorld-35B-RL, Qwen3.6-35B-A3B vision tuned with RL to recreate designs from screenshots; Q4_K_M 22.3 GB) | 3×24GB `--fit`, master | spot 9/10 | — | — | — | — | — | 92 | t110: strong coder (spot 9/10) but **image tasks 0/20** (picture 0.08, spec 0.18, SVG 0.12, Blender 0.03; 9 out of budget): the design-editor agent training does not transfer to one-shot 3D code. |
| inkling-3dcoder (ccore/Inkling-2-Mini-3D-Coder, a Three.js-scene LoRA merged into Inkling-2-Mini, Q4_K_M 17.5 GB) | 1×24GB, master | spot 8/10 | — | — | — | — | — | 86 | t98/t101 (2026-12-02): **0/20 image tasks**, 19 out of budget: reasons in plain text despite `reasoning_effort: none`, loops to 24k. Rejected. |
| qwen3.8-35b-a3b-distill (empero-ai, Qwen3.6-35B-A3B distilled from Qwen3.8, IQ4_XS 19.6 GB) | 1×24GB | spot 6/10 | — | — | FAIL | — | — | ~135 | Spot 2026-11-02 (`output/t40-spot-distill.json`, pin, order-independent). REJECTED. Fails csv_nordic, node_csv_parser, python_hashmap, paratrooper: the A3B class's usual misses; the distillation (1.3M downloads) does not change them. tiel-coder:35b stays the fast single-GPU coder. |
| phi4-reasoning-plus:14b | 1×24GB | 0/13 | — | — | — | — | — | ~58 | INCOMPATIBLE — loops in reasoning planning phase, never emits BEGIN_FILE at any budget (confirmed 4800 and 12000). Trained for inline answers, not structured file blocks. Do not benchmark. |
| qwen3-next:256e | 2×24GB | spot 6/10 | — | — | FAIL | — | — | 93.1 | mradermacher Q4_K_M 23.3GB. REJECTED. PASS: safe_div, lru_cache, **csv_nordic (87.3, unusual for 23GB)**, tokenizer, expr_eval, **node_para_core (88.7, unusual)**. FAIL: node_slugify (regex bug, genuine capability gap, caps Skill L1), csv_parser (quoted-comma), hashmap (same L5 ceiling as other A3B), paratrooper. 256E routing unlocks csv_nordic+para_core but not the hashmap ceiling. |
| llama4-scout:17b | 1×24GB, 3×24GB | spot 7/10 | — | — | FAIL | 1/1 (128k, slow) | — | 3.3 (1GPU) / 10-29 (3GPU) | MoE 17B active/109B total, ~60GB hybrid, mostly CPU-bound on 24GB. 3×24GB spot CONFIRMED 2026-08-11: REJECTED. FAIL: csv_nordic (structural, 237s, not a timeout artifact), hashmap, paratrooper. PASS: csv_parser, expr_eval, node_para_core. Prior "19/24" was SKIP-inflated; real capability ≈7/10. Not worth 3x24gb.txt — same ~60GB footprint as gpt-oss:120b at far lower quality. |
| glm4.7-flash | 1×24GB | 17/19→18/19‡ | 3/4 | 4/4 | FAIL | 5/6 (128k)§ | 3/3 | 112 (2026-06-22) / 110.9 (33-task) / 56.7 (2×24GB ctx) | Zhipu/noctrex MXFP4, ~16GB, single RTX 4090. Full 33-task 2026-06-26: 29/33, Skill L4. FAILS: hashmap, dijkstra (both L5), paratrooper, context_256k (capability gap at 476s/45tok/s, not OOM). SURPRISE: passes para_entities+para_combat (full L6-stepped chain, one of the few compact single-GPU completers). Requires ./gpu-mode.sh single (else auto-splits across both GPUs). ‡REGRESSION 2026-07-23 (llama-server 10094, kq-mask #25370): python_config_loader FAIL (was PASS) — caps web/Skill at L1 on that binary; csv_nordic still PASS. §2×24GB context: 5/5 PASS 8k-128k at 56.7 avg (256k SKIPPED_CTX); tensor_split PCIe overhead makes single-GPU faster for this 16GB model (73.6/63.3 vs 56.7 at 64k/128k). Multihop 2×24GB: 3/3 at 70.5 avg. Added to 24gb.txt. |
| qwen3-30b:2507 | 1×24GB | 18/19 | 3/4 | 3/4 | FAIL | 4/6 (64k) | 3/3 | ~163 | unsloth Q4_K_M A3B MoE ~17GB. Full 37-task 2026-07-03: 32/37, Skill L2 (web fastapi fail caps it; L4 coding-only). FAIL: hashmap (L5 capability gap), fastapi_endpoint, **para_entities (CONFIRMED genuine capability gap at ctx=32768, not a ctx-window issue — A3B MoE cannot do L5 game-state regardless of ctx; contrast gemma4:31b-qat which PASSES entities)**. ctx_128k TOOL_ERROR (KV exhaustion at 131072); 256k SKIPPED_CTX. |
| qwen3-30b:2507 | 2×24GB | — | — | — | — | 5/5 (128k) | 3/3 | 78.7 (ctx) | ctx_128k 43.8 tok/s, slower than 2026-07-22's 63.4 (different binary — ls10094 tensor_split overhead). 256k SKIPPED_CTX (arch limit 131072). multihop 77.7 avg. max_ctx=65536 (single GPU) / 131072 (2×24GB). Added to 24gb.txt + 2x24gb.txt. |
| qwen3-30b:deepseek | 1×24GB | spot 7/10 | — | — | FAIL | — | — | 185.9 | noctrex Qwen3-30B-A3B DeepSeek-Distill-2507 MXFP4, ~15.9GB, Ampere+. REJECTED (below 8/10). FAIL: csv_nordic (distillation regressed it — qwen3-30b:2507 base passes), hashmap (base gap), paratrooper. No reasoning spiral on expr_eval (PASS, 8.4s — distillation did not import DeepSeek's spiral bug). +14% speed vs 2507 base irrelevant given quality regression. Do not use. |
| qwen3-coder:30b-mxfp4 | 1×24GB | 18/19 | — | — | FAIL | — | — | 172 | Face314 MXFP4 A3B, ~15.9GB, Ampere+. Same Qwen3-Coder-30B-A3B arch as qwen3-coder:30b-1m; same hashmap capability gap. MXFP4 ~7% slower than Q4_K_M (172 vs 185) for ~1GB VRAM saving, no quality difference — **rule: for A3B MoE, Q4_K_M preferred over MXFP4 on RTX 4090** (confirmed again on Qwen3.5-35B, noctrex MXFP4 was 25% slower than bartowski Q4_K_M). Skill L4 coding. Added to 24gb.txt. |
| lfm2:8b | 1×24GB | spot 3/10 | — | — | — | — | — | 320.8 | Liquid AI MXFP4 A1B, ~4.5GB. Speed record (beats mellum2:12b's 254). Terrible quality: fails slugify, csv_nordic, csv_parser, expr_eval, hashmap, paratrooper; node_para_core NO_BLOCKS (format failure at L3). Not useful beyond L1. Do not add to any model set. |
| ernie4.5:21b | 1×24GB | spot 5/10 | — | — | — | — | — | 190 | Baidu/noctrex MXFP4 A3B, ~11.5GB. First Baidu model tested. Fails slugify, csv_nordic, csv_parser, hashmap. Cold-start 51s. Rejected. |
| Huihui-MoE-24B-A8B | 1×24GB | spot 4/10 | — | — | FAIL | — | — | 132.6 | mradermacher i1-Q4_K_M, ~13.9GB, no Ampere+ needed. REJECTED. FAIL: slugify (NO_BLOCKS, `<think>` block never exits — format pathology, same family as huihui-60b's bracket-wrapper), csv_nordic (capability gap), csv_parser (NO_BLOCKS TRUNCATED), hashmap (capability gap not format), node_para_core. A8B active does NOT beat A3B (qwen3-30b:2507 scores 8/10 at 181 tok/s with A3B) — architecture/training dominates active-param count. Do not retry. |
| Huihui-MoE-23B-A4B | 1×24GB | spot 6/10 | — | — | FAIL | — | — | 150.6 | mradermacher i1-Q4_K_M, ~13.3GB, no Ampere+ needed. REJECTED (below 8/10). PASS: safe_div, slugify, lru_cache, **csv_nordic**, tokenizer, node_para_core (format compliance clean through L3, unlike A8B sibling). FAIL: csv_parser (quick capability fail, clean format), expr_eval/hashmap/paratrooper (all NO_BLOCKS TRUNCATED — 8000-token think-loop pathology only above L3). A4B is an architectural improvement over A8B but still unusable above L3 at 8000-token budget; untested whether 16000+ fixes expr_eval (hashmap likely a capability gap regardless, per A8B's clean TESTS_STILL_FAIL on it). Token efficiency 0.078 p/k. |
| GroveMoE-Inst | 1×24GB | 0/10 | — | — | — | — | — | 124.7 | inclusionAI/noctrex MXFP4, ~17.1GB, Ampere+. REJECTED — inference corruption, not a capability failure: all 10 tasks emit `!!!` garbage (154k tokens, zero useful output). `grovemoe` arch not correctly supported by llama-server 10094. Needs a build with grovemoe support to retry. |
| Moonlight-16B-A3B | 1×24GB | spot 4/10 | — | — | FAIL | — | — | 175.7 (125-197 range) | Kimi/noctrex MXFP4 A3B, ~8.7GB, Ampere+. REJECTED. PASS: safe_div, lru_cache, tokenizer, node_para_core (same surprise pass as mellum2:12b — Kimi handles L3 game-state). FAIL: slugify (caps Skill L1), csv_nordic, csv_parser, expr_eval, hashmap. Same A3B ceiling as ernie4.5:21b/lfm2:8b; new arch family, no quality edge. Do not benchmark further. |
| granite4:small | 1×24GB | spot 7/10 | — | — | FAIL | — | — | 77.6 | IBM Granite 4.0 H-Small/noctrex MXFP4, ~18.5GB. Much slower than expected for MXFP4 (~110 est). Passes csv_parser+node_para_core; fails csv_nordic, hashmap. Below threshold. |
| qwen3-coder-reap:25b | 1×24GB | spot 7/10 | — | — | FAIL | — | — | 155 | noctrex MXFP4 A3B, ~13.1GB. REAP post-training; fails csv_nordic, hashmap, paratrooper. Inferior to qwen3-30b:2507 on quality and speed. Rejected. |
| qwen3-next:80b | 2×24GB, 3×24GB | 29/32 eligible | — | — | FAIL | 6/6 (incl. 256k on 3×24GB) | 3/3 | 109.3 (2×24GB full-run 2026-06-24) / 64.0 (2×24GB ctx, ls10094) | bartowski Q4_K_M ~45GB **DOES NOT FIT on 2×24GB** (cudaMalloc fails 23.9GB on device0, tensor_split=1\|1) — minimum tier 3×24GB, tensor_split=1\|1\|1. noctrex MXFP4 (~41GB) does fit on 48GB. Fails node_para_core, para_entities, paratrooper. Skill L2. context_256k OOM on 2×24GB (48GB) but CONFIRMED PASS on 3×24GB (72GB) at 37.7 tok/s — KV footprint smaller than estimated. max_ctx=262144 in 3x24gb.txt, 131072 in 2x24gb.txt. Abliterated=uncensored. |
| Qwen3-VL-235B-A22B Q3_K_M | 2×24GB (37GB resident + ~75GB DDR5) | spot (partial) | — | — | FAIL | — | — | 2.8 | unsloth 112GB, capability preview 2026-06-28, ngl=30→37, tensor_split=1\|1. **PASS python_hashmap (L5) — definitive at Q3, every <80B model tested fails this.** PASS node_para_core (where qwen3-next:80b, qwen2.5-coder:32b-q4 fail; quest:35b also passes — not a universal A3B gap). FAIL paratrooper (TESTS_STILL_FAIL at 1588s/3.8k tokens — correct constructor, wrong game loop, same universal wall; not a timeout). Clearly a higher tier than all <80B models on the two hardest discriminators, but still hits the universal L6-full wall. 72s startup. |
| qwopus3.6:35b | 1×24GB | 19/19 | 3/4 | 2/4→4/4‡ | FAIL | 5/6 (128k single-GPU) | 3/3 | 160.0 (full 37-task) / 161.8 (coding) | jashepp, Qwen3.6-35B-A3B coder fine-tune, MXFP4 Q8_0-Imatrix, ~19.8GB, Ampere+. Full 37-task 2026-07-22: Skill L4, fastest model with perfect coding at the time. Web FAIL: fastapi_endpoint (coder fine-tune breaks whitespace validation). Same base as noctrex-qwen3.6:35b (32/33) but jashepp's recipe runs +34% faster. ‡Single-GPU para_entities: GPU froze during prefill at ctx=32768 (VRAM exhaustion, 0 tok/s/3600s) — RESOLVED at 2×24GB: 4/4 PASS at 122.7 avg (tensor_split frees VRAM headroom). agents-a1:35b (same jashepp family, different base): FAIL csv_nordic, 7/10, 159.8 tok/s, Skill L2 — rejected; qwopus3.6's Qwen3.6-35B-A3B base explains the quality gap. |
| qwopus3.6:35b | 2×24GB | — | — | 4/4 | FAIL | 5/6 (128k) | 3/3 | 77.4 (ctx, ls10094) / 83.8 (multihop) | f16 KV. 4090 spikes to 350W TDP. max_ctx=32768 (1GPU) / 131072 (2×24GB). ctx_64k dropped from prior-binary 114.7→81.7 tok/s on ls10094 (-29%, consistent binary overhead for MXFP4 MoE). Added to 24gb.txt + 2x24gb.txt. |
| equinox:31b | 1×24GB | 19/19 | 4/4 | 3/4 | FAIL | 32k hard cap (1GPU) | 3/3 | 35.5 | jashepp dense 31B MXFP4 Q8_0-Imatrix, ~16.4GB, Ampere+. Full 37-task 2026-07-04: 32/37, Skill L4. **Only single-24GB model confirmed with 19/19 coding + 4/4 web simultaneously** (original basis for the "dense ≥31B" fastapi cutoff rule, later revised — see fastapi discriminator notes below). FAIL: **para_entities (CONFIRMED genuine capability gap at ctx=32768 on 2×24GB, NOT a ctx-window artifact — generates a full wrong-logic implementation, not NO_BLOCKS)**, paratrooper. PASSES combat only because the step-4 scaffold supplies a reference entities impl. f16 KV (weights ~16.4GB + f16 KV at 64k ≈27.4GB > 24GB, hence 32k single-GPU cap). |
| equinox:31b | 2×24GB | — | — | — | — | 5/5 (128k) | 3/3 | 23.1 (ctx) / 22.6 (multihop) | python_hashmap PASS at 37.8 tok/s (no q8_0-style regression at tensor_split=1\|1, f16 KV maintained). Slower than 2026-07-22 binary (31.1/27.3 at 64k/128k) — ls10094 overhead on dense MXFP4 31B context. max_ctx=131072. |
| gemma4:31b-qat | 1×24GB | 18/19 | 4/4 | 3/4→4/4(2×24GB) | FAIL | 32k (1GPU) | — | 42.3 (coding) / 42.2 (web) | lmstudio-community dense 31B QAT Q4_0, ~16.4GB, no Ampere+ needed. Full 2026-07-24/25: 31/37, Skill L4. QAT (quantization-aware training) strictly better than PTQ Q4_K_M at same bit rate. **PASS csv_nordic (dense arch fixes the Gemma4 A4B MoE structural gap), dijkstra+hashmap (QAT int4 preserves L5 precision at f16 KV)**. Web 4/4 PERFECT incl. fastapi — the "dense ≥31B" fastapi rule originally rested on this + equinox:31b, later revised (QAT A4B 26B also passes, see below). 2026-10-13 one slot + no prompt cache: 35/36 eligible (only node_paratrooper fails; node_csv_parser and node_para_entities PASS). **KV type on a 3090 (2026-10-25, `t29-*`, same GPU2): f16 9/10 at 26.9 tok/s, q8_0 8/10 at 26.3** — python_hashmap passes with q8_0 too (Gemma is not in the qwen3.6/3.8 f16-only class); only node_csv_parser flips. Basis for llm-service-provider's 96k q8_0 strong lane. |
| gemma4:31b-qat | 2×24GB | — | — | 4/4 | FAIL | 5/5 (128k) | 3/3 | 23.7 (ctx) / 23.4 (multihop) / 32.5 (L6-stepped) | **L6-stepped 4/4 PASS confirmed — completes the full stepped chain** (core/turret/entities/combat), unlike equinox:31b at the same 31B-dense tier which FAILS entities — QAT training format + Gemma4 architecture, not just "dense 31B", determine L5 game-state capability. paratrooper TESTS_STILL_FAIL (constructor PASS, game loop wrong — universal wall holds). Same ~40-43 tok/s speed tier as equinox:31b. f16 KV, max_ctx=32768(1GPU)/131072(2×24GB). Added to both. |
| qwen3-48b:a4b | 1×24GB | spot 4/10 | — | — | — | — | — | 145→13.2 (collapses under ctx) | DavidAU Qwen3-48B-A4B 12-expert distill, Q4_K_M, ~19GB. REJECTED. node_slugify FAIL caps Skill L1. csv_nordic TOOL_ERROR — server froze during prefill at ctx=32768 (VRAM exhaustion, same kernel-stall class as qwopus3.6:35b's entities hang). Severe KV thrash (145→35→13.2 tok/s as ctx/generation grows). 12-expert distill merge degrades quality. Do not retry. |
| huihui-60b | 2×24GB | spot 4/10 | — | — | — | — | — | 154.4 | noctrex Huihui-MoE-60B-A3B MXFP4, 2-part ~30.3GB, Ampere+. REJECTED. node_slugify NO_BLOCKS — wraps output in `[thinking: BEGIN_FILE ...]`, parser never finds standalone BEGIN_FILE (format pathology). Even if fixed, remaining A3B ceiling failures (csv_nordic, csv_parser, tokenizer, hashmap, paratrooper) cap at 5/10. Same A3B pattern as qwen3-30b:2507/ornith:35b family. Do not retry. |
| laguna-s-2.1:118b (IQ3_XXS) | 2×24GB | 17/19 | — | — | — | — | — | 96.1 | Poolside 118B MoE A8B, wimmmm IQ3_XXS, ~42.1GB. Full 19-task coding 2026-07-27: Skill L3. ~8B active/token, largest A8B tested. FAIL: csv_nordic (TESTS_STILL_FAIL, 68s, wrong solution — later CORRECTED, see IQ4_XS row: this IS a precision gap not structural), csv_parser (quoted-comma, structural, unchanged by quant). PASS incl. **hashmap (L5 precision preserved at 3-bit!)**. python_dijkstra anomaly 38.3 tok/s under KV pressure. IQ4_XS (58.4GB) OOMs on 2×24GB (29.2GB/GPU). |
| laguna-s-2.1:118b-iq4 (IQ4_XS) | 3×24GB | 18/19 | 4/4 | 4/4 | — | 6/6 (256k with q8_0 KV + `--fit`, 2026-10-13; see Notes) | 3/3 | 54.3 (coding) / 56.4 (web) | tensor_split=1\|1\|1, ./gpu-mode.sh multi + --model-timeout 1200. **csv_nordic flips to PASS at IQ4_XS** (vs FAIL at IQ3_XXS) — CORRECTS the prior assessment: this is a precision gap, not structural; csv_parser still FAILS at IQ4_XS too (structural, unchanged by quant tier). L6-stepped CONFIRMED 2026-08-13 4/4 — **key finding: A8B active params clear the para_entities wall that blocks all A3B models**. Context 3/3 PASS 8k-32k, 64k+ SKIPPED_CTX (max_ctx=32768 task default) — **outdated: with a raised max_ctx it passes 64k and 128k on the pin; 2026-10-13 `max_ctx=262144`: context_128k PASS on the pin (41.4 tok/s) and on master `cbe28bb3cb` (32.6), same answer; context_256k does not start with f16 KV (cudaMalloc of the 5 GB KV buffer fails on GPU0), nor with q8_0 KV on a hand split (the 1.3 GB compute buffer then fails on GPU0 or GPU1); **with q8_0 KV and `fit=on,fit_target=512` (no ngl/tensor_split) context_256k PASSES on the pin (24.4 tok/s, 677 s) and on master (13.3 tok/s, 684 s), same answer RC-8803 — laguna's 256k ceiling is real, the old SKIPPED_CTX was only its max_ctx.** The YaRN beta fix for laguna (`f441d2d9db`, newer than that master) only reads `yarn_beta_fast/slow` from the GGUF, and this GGUF holds 32/1, the built-in defaults, so it changes nothing for this file. Multihop 3/3. Full profile: 18/19 coding+4/4 web+4/4 L6-stepped+3/3 ctx(8k-32k)+3/3 multihop. |
| qwen3-coder-rtpurbo:30b | 1×24GB | 18/19 | 2/4 | — | — | — | — | 211.4 (coding, speed record at this quality tier) | mradermacher Qwen3-Coder-30B-A3B RTPurbo, i1-Q4_K_M, ~17.3GB, no Ampere+ needed. **csv_nordic + csv_parser PASS (base qwen3-coder:30b-1m fails both — RTPurbo post-training fixed them)**. FAIL: hashmap (base Qwen3-Coder gap, shared by all variants). Web FAIL: config_loader (partial-method-completion, same gap as 1m), fastapi (A3B coder pattern — Field(min_length=1)). 31% faster than qwopus3.6:35b (161.8, 19/19). Token efficiency 2.308 p/k. Added to 24gb.txt. (Same-scout GLM-4.7-Flash-REAP: 6/10 REJECTED — REAP regressed both csv_nordic+csv_parser vs base glm4.7-flash.) |
| gpt-oss:120b | 3×24GB | 19/19 | 4/4 | 4/4 | **PASS 3/3 on a fresh default server since 2026-10-12** (40/40, ~72 tok/s; FAILS inside a full run and with `--parallel 1`, see Known Issues "task order") | 5/5 (128k; 256k SKIPPED_CTX, arch limit 131072) | 3/3 | 56.1 (coding, ls10094) / ~55 (full run) | OpenAI MXFP4 single-file ~60GB, ggml-org, 3×24GB required, tensor_split=1\|1\|1. Full 37-task 2026-08-11: 32/34 eligible, Skill L6. **First model with PERFECT 19/19 coding + PERFECT 4/4 web simultaneously, and first to complete the full L6-stepped chain.** csv_nordic 10.4 tok/s (thinking+large prefill); others 20-76. thinking=true confirmed working, no planning loops at 3×24GB. On single 24GB needs n_cpu_moe=35 CPU offload (~17 tok/s RAM-bound); fully GPU-resident at 3×24GB. max_ctx=131072 (q8_0 KV GQA footprint smaller than estimated — fits comfortably at 72GB split 3 ways). GPU max 66°C. **2026-10-12, core clocks locked (`nvidia-smi -lgc 1500,2500`): spot 10/10 at 80.4 tok/s, and `node_paratrooper` PASSES 3/3** (the two standalone repeats byte-identical, 5,908 tokens; the in-spot run a different, also passing answer) — the 4th model ever to pass L6-full, the first at 3×24 GB with a standard file and binary. Earlier FAILs ran on downclocking GPUs and before the 2026-10-12 reboot (whose answer changes on gamedev are still unexplained, Known Issues), so which of the two flipped it is open. `cs_fake_null` PASS (only model of the top six). 2026-10-13 one slot + no prompt cache: full set 37/39 (csv_nordic_property PASS, node_paratrooper FAIL). **Pin vs master `522021325` (0.8.0-dev, with the CUDA MoE and dense gate/up+GLU fusions), 2026-10-28, spot set A-B-B-A (`output/t31-*`): no speed gain** — decode 76.0 (pin) vs 74.8 tok/s (master), prefill 802 vs 814 tok/s, both 9/10 (node_paratrooper fails); each binary repeats its own answers token for token, the two binaries' answers differ on 7 of 10 tasks. **Again vs master `bcb015287` (0.9.0, CUDA MoE layout #31047), 2026-11-07, A-B-B-A (`output/t45-*`): prefill +44% (790 → 1,135 tok/s), decode equal (71.8 vs 71.8), wall −7%; master 9/10, pin 8/10 (pin loses csv_nordic_property 13/14 — a close call); each binary token-identical to itself, the two differ on 9 of 10 answers.** **Gamedev (32) + fastengine (17) in one boot (t46 master, t47 pin, 2026-11-07): master 24/49 (0.65), pin 22/49 (0.67), equal within noise (the pin's older other-boot records read 29/49, 0.80); decode 72.3 vs 72.4. The lane moved to master that day** (llm-service-provider `LLAMA_SERVER` in host.env; the bench keeps the pin). |
| qwen3.5-122b:a10b | 3×24GB | 19/19 | 4/4 | 4/4 | FAIL | 5/5 (128k; 256k OOM, VRAM ceiling) | 3/3 | 37.4 (coding) | jamiefutch Qwen3.5-122B-A10B MXFP4 MTP-merged, ~65.1GB, 3×24GB required, Ampere+, q8_0 KV. **A10B active params break both A3B ceilings**: hashmap PASS 29.0 tok/s, node_para_core PASS 18.9 (both fail for most A3B MoE). java_word_freq PASS (gemma4:26b-qat otherwise 18/19 fails this specific task). csv_nordic PASS 16.1 tok/s (thinking+prefill, like gpt-oss:120b). No expr_eval spiral (unlike deepseek-r1:32b). **MTP head merged into single GGUF — zero speed penalty** (unlike carnice:35b-mtp's separate-head 4-5× penalty). 37.4 avg slower than gpt-oss:120b's ~55 — A10B more compute-heavy than gpt-oss MoE (consistent with A3B→A10B 3.3× active-param scaling). context_256k OOM (65.1GB weights leave ~6.9GB/GPU KV; 131072 fits, 262144 doesn't). Requires ./gpu-mode.sh multi + --model-timeout 1200. |
| ornith:1.5-122b (ornith-ai, Qwen3.5-122B-A10B base + MTP head, Q4_K_M 75.8 GB) | 3×24GB via --fit | spot 9/10 | — | — | FAIL (38/40) | — | — | ~35 | Spot 2026-10-25 (`output/t30-ornith122-spot.json`, pin, order-independent, clocks locked, 7.7 min). Only node_paratrooper fails; hashmap, csv_nordic, node_csv_parser, node_para_core PASS. Same score as its base qwen3.5-122b:a10b (9/10 at 40.8) and a little slower; needs all 3 GPUs. Not run further; in `candidates.txt`. |
| qwen3.8:27b | 1×24GB | 19/19 | 4/4 | 4/4 | **PASS — first ever**, file-specific outlier (see below) | 256k (2×24GB only; 1GPU drops to ~10 tok/s past 64k) | 5/5 | 44.9 (coding) / 45.5 (web) / 45.6 (L6-stepped) | unsloth Q4_K_M, ~18.4GB, no Ampere+ needed, thinking=true, **f16 KV required** (q8_0 causes hashmap `_EMPTY` omission — same rule as qwen3.6:27b). **NEW Gated DeltaNet hybrid**: 64 layers = 16 Gated-Attention + 48 DeltaNet (linear recurrent); only 16/64 accumulate KV → ~16KB/token vs ~128KB/token standard dense (≈2.1GB total KV even at max_ctx=131072). Requires llama-server ≥2026-08-13 (qwen35.cpp merge, commit 27df9199d+; now pinned to **67a17c17c**, see rebuild history below). See the dedicated node_paratrooper investigation paragraph immediately below this table for the full cross-GPU root-cause story (PASS single-GPU, FAILS at explicit tensor_split=1\|1 on 2×24GB, PASSES again at 3×24GB — floating-point reduction-order non-determinism, confirmed via byte-diff of generated code) and the later file-specificity finding (of 6 independently-quantized builds × 3 GPU configs, only this exact original GGUF ever passes on both single-GPU and 3-GPU; see "qwen3.8:27b rebuild/outlier" in Extended Model Investigations and `models/candidates.txt` for the regression history across later llama.cpp commits). ctx_128k single-GPU is SLOW (10.2 tok/s, not the ~34 tok/s the 8k-64k trend predicts) but this is a general single-GPU-VRAM-saturation pattern, not DeltaNet-specific — dense qwen3.6:27b is even slower (4.6 tok/s) at the same depth on the same hardware. 2×24GB (3-GPU auto-dist, no tensor_split): context_256k PASS 19.0 tok/s/358.4s, 4× faster wall-clock than the single-GPU 128k run despite 2× the tokens. 27/27 PASS (19 coding+4 web+4 L6-stepped) confirmed unaffected by the paratrooper config-sensitivity at tensor_split=1\|1. Added to 24gb.txt + 2x24gb.txt. **2026-10-13, one slot + no prompt cache (order-independent): 38/38 eligible incl. node_paratrooper, context_128k 32.7 tok/s on one GPU** (Known Issues "task order"). |
| qwen3.8:27b-nvfp4-mix (cdiamond, NVFP4 + Q5/Q6 mixed, 17.1 GB, MTP embedded) | 1×24GB | 19/19 | 4/4 | 4/4 | FAIL (37/40) | 64k (max_ctx 65536 in its config) | 5/5 | 43.9 | **Full default set 2026-10-13: 36/39 in 13 min** (`output/t2-nvfp4-full.json`; only node_paratrooper fails, 128k/256k SKIPPED_CTX by its own max_ctx). CONFIRMED 2026-10-12 spot (`output/night-nvfp4-spot.json`, pin 67a17c17c, core clock locked). Same speed as the original Q4_K_M on the 4090 although Ada has no native FP4. PASS python_hashmap (f16 KV), csv_nordic_property, node_csv_parser, node_para_core. A 1 GB smaller alternative to the Q4_K_M. Added to `24gb.txt` 2026-10-13. |
| swift-1.5:27b (UkisAI Swift 1.5 on dense Qwen3.8-27B, ukisai Q4_K_M 17.4 GB) | 1×24GB | spot 9/10 | — | — | FAIL (39/40, test 33) | — | — | 44.8 | Scouted 2026-10-23 (`output/t27-spot-swift27.json`, pin, order-independent, reasoning off as for every Qwen3 run here). Same tasks, nearly the same token counts as qwen3.8:27b in the same mode (683 vs 683 on expr_eval, 4,399 vs 4,504 on paratrooper), which passes 10/10 (`t22-spot-pin-qwen38`); Swift only loses node_paratrooper's test 33. With reasoning off its "58.5% fewer thinking tokens" cannot show. **With `--think` (t28, 2026-10-23, `--num-ctx 32768 --num-predict 16000`): both 9/10** (node_paratrooper runs out of its 24k budget mid-reasoning, NO_BLOCKS, for both); Swift uses 51k tokens against the base's 74k (−30%; −46% without paratrooper) and 20 vs 28 min — the claim holds against its base, **but reasoning off is 4-6× cheaper for the same or better score** (qwen3.8:27b off 10/10 in 5 min). In `candidates.txt`; not promoted. |
| nanbeige4.3:33b (Nanbeige, dense 33B Llama arch, bartowski Q4_K_M 20.8 GB) | 2×24GB (tensor_split=1\|1, f16 KV) | spot 8/10 | — | — | FAIL (6/40, crash in _spawnHelicopter) | — | — | 37.5 | Spot 2026-11-06 (`output/t43-nanbeige-spot.json`, pin, order-independent, lane window). Reasoning off: fails node_csv_parser (`const row` reassigned, 5/6) and node_paratrooper; passes csv_nordic, hashmap, expr_eval, node_para_core. python_safe_div passes but loops ("Final answer." + the same file repeated to the 8,000-token limit). **Reasoning on (`--think`, 32k/16k, `t43-nanbeige-think-spot`): 7/10**, 61k tokens in 31 min; csv_nordic and paratrooper run out of budget (NO_BLOCKS), csv_parser the same bug. Its card's lead over Qwen3.8-27B (agentic harnesses, max thinking) does not show on these single-shot tasks: qwen3.8:27b is 10/10 off at ~45 tok/s on ONE GPU; Nanbeige needs two (KV ~208 KiB/token f16). Not promoted; in `candidates.txt`. GGUF deleted 2026-11-07. |
| qwen-concept:27b (ConceptCountry, Qwen3.8-27B with nine down-projections rewritten by "weight-space" editing, Q4_K_M 16.8 GB) | 1×24GB | spot 9/10 | — | — | FAIL (36/40) | — | — | 44.1 | Spot 2026-11-14 (`output/t55b-qwen-concept-27b-spot.json`, pin, order-independent, f16 KV, reasoning off). Same speed as its base; loses only node_paratrooper (36/40), which the base qwen3.8:27b passes in the same mode (10/10, `t22-spot-pin-qwen38`). Not promoted. |
| dsv4pro-qwen3.5:9b (Jackrong DeepSeek-V4-Pro-Qwen3.5-9B, dense 9B distilled from DeepSeek-V4-Pro, MTP head, Q4_K_M 5.8 GB) | 1×24GB | spot 7/10 | — | — | FAIL (6/40) | — | — | 117.1 | Spot 2026-11-14 (`output/t55a-dsv4pro-qwen35-9b-spot.json`, pin, reasoning off), 2 min. Fails csv_nordic (13/14), python_hashmap (6/11), node_paratrooper; passes node_csv_parser and node_para_core. Below gemma4:12b-qat (9/10, 19/19 coding at 83 tok/s); rejected, GGUF deleted. |
| nemotron-3.5-bolt:e4b (NVIDIA post-train of Gemma-4-E4B for voice/device assistants, 8B / 4B effective; unsloth UD-Q4_K_XL 5.1 GB) | 1×24GB | spot 8/10 | — | — | FAIL (36/40) | — | — | 119.5 | Spot 2026-11-17 (`output/t63-nemotron-bolt-e4b-spot.json`, pin, reasoning off, 2 min, 7 GB VRAM). Fails python_tokenizer (5/10) and node_paratrooper; PASSES python_hashmap, csv_nordic_property, node_csv_parser, python_expr_eval, node_para_core. One below gemma4:12b-qat (9/10 at 86 tok/s) and faster; Rust 0/10, partial 0.18 (t64; gemma4:12b-qat 0.39). Not promoted; GGUF deleted 2026-11-18. |
| **inkling-2-mini** (Thinking Machines, **in `24gb.txt` since 2026-11-28, user; needs `LLAMA_SERVER_BIN` = master2**, 26.2B MoE / 3.4B active, middle 12 of 24 layers run three times; unsloth UD-Q4_K_M 16.6 GB) | 1×24GB, llama.cpp master `~/GIT/llama.cpp-master2` (Inkling 2 Mini #32694; the pin cannot load it) | **19/19** | 4/4 | 4/4 | FAIL (out of the 24k budget) | 3/3 within its 32k cap | 5/5 | 59.6 | **Full default set 2026-11-25: 35/36 eligible** (`output/t68-inkling2mini-spot.json` + `-rest`; 64k+ SKIPPED_CTX by its max_ctx), 22.9 GB VRAM peak. **Reasoning off needs `chat_template_kwargs={"reasoning_effort":"none"}`**: its template reads only reasoning_effort (default 0.9 = high). **Rust 6/10, partial 0.69** (`t68-inkling2mini-rust`; three answers ran out of budget, NO_BLOCKS) — ties Hy4-flash's 6 passes on ONE 4090. **2×24 GB (t70, GPU0+1 tensor_split 1|1, 64k ctx): decode only ~8 tok/s** (vs 60 on one 4090; cause not profiled), so gamedev+fastengine took 16 h: **gamedev 12/32 (older 28: 11/28, partial 0.41), fastengine 9/17 (older 16: 9/16, partial 0.67 — ties the most fastengine passes)**; 18 of 49 NO_BLOCKS at the 12k-16k budget, the answers opening with long plain-text analysis although reasoning_effort is none. **48k-budget retry:** rs_burst_drain and rs_net_session PASS (Rust would be 8/10), node_paratrooper and rs_audio_ramps hit the 3,600 s limit at that speed. **One-4090 re-run (t71, 2026-11-27, 7 chunks, 59.6 tok/s, 140 min): identical scores** — gamedev 12/32 (older 28 0.41), fastengine 9/17 (older 16 0.67), 20 NO_BLOCKS: the split's slowness did not change one answer; the budget (verbose plain-text analysis before the file) is the limit. **Every set filled (t106, 2026-12-03).** Strata effort low (UD-Q4, one 4090, ~96 tok/s): default 37/38 incl. **context 8k-128k 5/5** (a 128k config; llama.cpp entry caps at 32k), gamedev_diag + fastengine_diag 38/39, fastengine_gl 1/9 (0.36), **text image tasks 8/16 (spec 0.98, SVG 0.69, Blender 0.55; passes the Spitfire in Blender from the spec) — the best local LLM on image-to-3D code**. llama.cpp effort none: diag 34/39 (4 out of budget), GL 2/9 (0.28, 5 out of budget), SVG/Blender image groups 2/12 (9 out of budget): the plain-text analysis habit again; a little reasoning on Strata is what makes this model work. **Effort medium (t116, 0.7): gamedev 0.73, fastengine 0.62, Rust 0.89, image 6/16 at ~2% more tokens — within noise of low; effort high spot 9/10. Low stays the setting.** Effort **high on its 38 tasks under 0.9 at low (t118):** 5/38 now pass (0 at low), partial 0.25 → 0.36, +4% tokens (gains on C#/Node/bash gamedev and fastengine, none on image/Rust). **Effort high, full gamedev + fastengine (t119): gamedev 0.78 (19/28) — the best single-GPU gamedev score — new four 0.70, fastengine 0.53 (7/16; low 0.69, same passes), same tokens as low.** **Effort high at a 32k budget (t124, 2026-12-06): gamedev 0.73 (17/28), new four 0.52, fastengine 0.62 (7/16), none out of budget, 82 tok/s** — within noise of 16k; Qwen4 Strata with reasoning (0.88 / 0.72) stays ahead. Effort changes move single sets by ±0.07 at the same token count: read them as noise-level, high slightly ahead on gamedev. **Pictures on Strata (t107, 2026-12-03; Strata's own `Inkling-2-Mini-Vision-v2.strata` reader, 0.64 GB, config `inkling2mini-low-vision.json`): 0/4 but mean 0.45, the best from-the-picture result yet** (well 0.81, 7/8 checks; stall 0.24, lamp 0.33, Spitfire 0.43; earlier best 0.38). llama.cpp's mmproj cannot be used by Strata (architecture "clip"). |
| **qwen4:35b-a3b** (Qwen, Apache-2.0, released 2026-12-03; **t112-t119 ran ggml-org's first upload, re-uploaded 12-04 (n-gram table IQ4_NL, 32.9 GB): the entry uses the re-upload since 12-05, t120 compares**; 35B MoE / 3B active, 256 experts, 40 layers, 1M ctx, vision; arch `qwen4exp` with an n-gram table, ggml-org Q4_K_M 36 GB) | 1×24GB `--fit` (n-gram table mmap'd in RAM), llama.cpp master past `74e7f44650` (`~/GIT/llama.cpp-master3`, `72a780e6a6`) | **18/19** | 4/4 | 4/4 | **PASS 40/40 (26 s)** | **6/6 incl. 256k on one 4090 (64 tok/s, 85 s)** | 5/5 | **130** | t112 (2026-12-04, reasoning off, f16 KV): passes csv_nordic, python_hashmap, node_para_core, **node_paratrooper 40/40 at 3,335 tokens** — the first fast A3B MoE to pass both the hashmap canary and L6-full, ~3× qwen3.8:27b's speed on the same card. Fails node_csv_parser 0/6 (a trailing empty field on every row). **Full profile t113 (2026-12-04, ~1.5 h): default 38/39; gamedev older 28 0.72 (14/28, ≈ gemma4:31b-qat 0.73), new four 0.37; fastengine 0.40 (0/16); diag 36/39; GL 1/9 (0.33); Rust 0.77 (3/10); images from the picture 0.33, spec 0.64 (2/4), SVG 0.62 (1/4), Blender 0.51 (3/8) — 6/16 text image passes, second only to Inkling on Strata (8/16)**; 13 of 105 code answers do not compile, none out of budget. The strongest single-GPU all-rounder on stock llama.cpp. **Reasoning on (t114, `--think`, 20k): gamedev 0.69 (17/28 passes vs 14), fastengine 0.62 (8/16 vs 0/16), Rust 0.66 (5/10 vs 3/10), new four 0.25; 5.5× the tokens, 14 answers out of budget** — reasoning fixes fastengine. **As a helper lane (t115, real Claude Code via selftest, llama-server master3, 4 slots × 64k on ONE 4090): add.js 2/2, 6 bench tasks 6/6 in 169 s sequential / 265 s parallel (gpt-oss on 3 GPUs 184 / 337 s), install-free game-dev 3/4 in 792 s (gpt-oss 4/4, 634 s)**; the miss was one reply past Claude Code's 8,192 output cap (server reasoning left on). Scripts/results `~/GIT/Strata-data/usability-t115/`. **t117/t118 (2026-12-04/05):** reasoning on runs away on long graphics answers (image tasks 0/16 and GL 8/9 out of a 20k budget); budget sweep (`--think`): gamedev 0.66 @12k, 0.69 @20k, **0.77 (20/28) @32k** (its best; fastengine 0.43 / 0.62 / 0.53); lane game-dev with Claude Code's output cap at 16,384: **4/4** (1,150 s); **KV q8_0 = f16** (15/16 spot+context, hashmap and 256k pass); **reversed-order spot token-identical 10/10**; **Q8_0 (49 GB)** vs Q4_K_M: gamedev 0.74 vs 0.72, fastengine 0.48 vs 0.40, new four 0.60 vs 0.37, but 41 vs 130 tok/s (more of it in RAM) — Q4_K_M stays the pick. **t120 (2026-12-05): ggml-org's re-upload (32.9 GB, n-gram table IQ4_NL) ≈ the first file (gamedev 0.71, fastengine 0.49) at 111 tok/s; its imatrix Q2_K (27.9 GB) spot 9/10 at 119 tok/s; **Q2_K profile (t123): default 38/39, gamedev 0.69, fastengine 0.46, Rust 0.64, diag 34/39, GL 1/9 (0.28), text image 4/16 (0.55) at ~110-120 tok/s** — near the 4-bit file at 15% less size. 3 GPUs (t121): spot 9/10, gamedev 0.73 at 65 tok/s — no gain over one GPU. Lane soak (t121, one 4090): 12/12 parallel bench rounds (72 agent tasks) in 1 h, game-dev 4/4, no slowdown; RSS 17 → 33 GB = the model file paged in.** |
| **qwen4 on Strata** (unsloth UD-Q4_K_XL at Strata's pinned revision, Strata v0.2.27 main engine built with `-DSTRATA_GEOMETRY=q4_lite` → `~/GIT/Strata-main/build-q4lite/strata`; config `~/GIT/Strata-data/bench/qwen4-strata.json`) | 1×24GB (4090), int8 KV, `--spec 2` with a uniform expert profile (a native pack needs it even without MTP), drafting off, reasoning off | spot **10/10** | — | — | **PASS** | — | — | **265-339** | **t122 (2026-12-05): spot 10/10 at 339 tok/s, gamedev older 28 0.78 (16/28) — joint-best one-GPU score, without reasoning — new four 0.77 (3/4), fastengine 0.45 (2/16), at 265-292 tok/s: ~2.5× llama.cpp (same model 111-130 tok/s, gamedev 0.71-0.72).** Prep: trunk view `terminal/tools/qwen4_split_gguf.py`, pack `terminal/tools/iq_pack.py --compat-bf16` (Strata's venv: needs `regex`), `qwen4_family.write_uniform_profile`, args from `qwen4_family.gguf_engine_args(..., profile=...)`; scratchpad prep script t120b-prep.py. Download: plain `curl -C -` (hf Xet stalled). Determinism of `--spec 2` not yet checked. Strata v0.2.27 side checks (t121): Hy4 SQ-64 on the v0.2.27 engine 40% slower (50-60 tok/s) and a bit worse than on v0.2.24 (pack deleted after); Inkling on engine 0.1.74 = 0.1.70 (gamedev 0.71, 96 tok/s); gpt-oss:120b on llama.cpp master3 spot 9/10 at 85 tok/s (lane rollback OK). **t123 (2026-12-05): NOT token-repeatable — a reversed-order spot repeat differs on all 10 answers (9/10 pass), so single Strata scores carry run-to-run noise. Rest of the profile: default 38/39 (context 8k-128k at 160-220 tok/s), Rust 0.82 (5/10), GL 2/9, diag 34/39, image spec 0.30 / SVG 0.55 / Blender 0.58. As a Claude Code lane (4 slots, `qwen4-strata-agent-p4.json`, results `~/GIT/Strata-data/usability-t123/`): add.js 2/2 (7 s, 4 s), 6 bench tasks 6/6 in 50 s sequential / 52 s parallel, game-dev 4/4 in 289 s — the fastest lane measured (gpt-oss 184 / 337 / 634 s).** **Reasoning on (t123, `--think --num-predict 32000`): gamedev older 28 0.91 (25/28), fastengine 0.77 (10/16), none out of budget, 214-221 tok/s — the best gamedev and fastengine scores of any model here, above gpt-oss:120b (0.86 / 0.75) on one GPU at ~3× its speed (single sample: not token-repeatable).** **t124 (2026-12-06): two repeats of that run give gamedev 0.90 / 0.82 and fastengine 0.71 / 0.67 → mean of three 0.88 (24/28 passes typical) and 0.72** — level with gpt-oss's 0.86 / 0.75, at ~220 tok/s. Reasoning 32k on the other sets: **Rust 0.93 (8/10), GL 4/9 (0.58), text image tasks 9/16 (0.70) — the best Rust and GL results of any model**, image level with Inkling's best; none out of budget except 2 image answers. `STRATA_PREFILL_CPU_SHARE=0` (config `qwen4-strata-det.json`) makes 5-6 of 10 spot answers repeat token for token (spot 9/10 each), not all. **Lane trial with reasoning on (4 slots): 40 soak rounds of the 6-task bench, 240 agent tasks, all pass, ~43 s per round; game-dev 3/4 in 280 s** (bash_timeout_kill fails; reasoning off was 4/4 in 289 s). Strata's own **Balanced `.strata` build** (22.6 GB, `strata-q4-lite`, t123): spot 9/10, gamedev 0.72, fastengine 0.45 at ~114 tok/s — slower than the UD-Q4 path and no better. Strata v0.2.28 (tagged 2026-12-05) changes only Qwen4 installs and Mac drafting; runs stay on v0.2.27. **t132 (2026-12-10, RTX 3090): v0.2.29 (engine 0.1.77, `~/GIT/Strata-0229`, build `--target strata` only) is 1.3-2.2× faster than v0.2.27 (spot 237 vs 110 tok/s, gamedev+fastengine 184 vs 146) at equal quality within noise (spot 9/10 both, gamedev 0.81 vs 0.71, fastengine 0.42 vs 0.52; same 5/10 token-repeatability)**. **t133 lane setup on v0.2.29 (GPU1) passed; the lane runs v0.2.29 since 2026-12-10. t134 (the lane's 4090): spot 9/10 at 318 tok/s; reasoning off gamedev 0.73, fastengine 0.44; reasoning on (32k) gamedev 0.88 (24/28), fastengine 0.80 (12/16, the best single fastengine run); on the 4090 v0.2.29 is about as fast as v0.2.27.** **t125-t127
(2026-12-06/07):** with reasoning on: coding 19/19, web/L6/multihop/context 18/18 within the 64k config, context_128k PASS, diag
38/39; a second Rust run 0.60 (first 0.93: Rust is noisy) and GL 5/9. **48k budget on its 10 hardest gamedev tasks (t126): 5/10
twice, none out of budget — the same rate as at 32k: budget is not the limit.** **Two GPUs (`qwen4-strata-2gpu-256k.json`,
layer split, no KV streaming): spot 9/10 at 210 tok/s, context 8k-256k 6/6 (256k in 101 s)**; as a 4-slot 128k Claude Code lane
(`qwen4-strata-2gpu-p4.json`) every step passes (bench 91 s sequential / 54 s parallel, game-dev 4/4 in 344 s, 5 soak rounds) —
a working long-context lane, a bit slower than one GPU at 64k. **ctxcode (t127, coding inside 64k-200k of real repo source): 
coding holds to 200k** — llama.cpp f16 KV 23/24, q4_0 23/24, q8_0 19/24 (no trend: single-answer noise); Strata fp16 23/24, q4_0
23/24, k8v4 21/24; `_deep` (the needed files 200k back) no harder than `_end`. **Strata on the two-GPU split
faults the GPU in its speculative `verify` step** ("unspecified launch failure"): int8 KV 6 of 12 answers at 128k+ (t127), but
**fp16 too: 4 crashes at 64k-200k in t128** (none in t127's fp16 run) — a Strata bug in the `--spec 2` path on a layer split
that int8 triggers more often, not an int8 problem alone; k8v4 aborted twice at 200k (host memory). One GPU (int8 + KV
streaming) has not faulted. **llama.cpp q8_0's 19/24 is deterministic, not noise**: reversed order (t128) fails the same five
(cs_port_movement / cs_coord_bam at 64k and 200k) that f16 and q4_0 pass — knife-edge answers q8_0 tips. **t128:** Strata fp16
with reasoning on ctxcode 22/22 of the answers that finished; **`ctxcode_hard`** (bases Qwen4 passes ~half the time): llama.cpp
f16 0.69 at normal context → 0.68 inside 64k-200k (no effect); Strata 2-GPU fp16 0.86 → 0.72 and 0.75 → 0.57 in two runs (a
~0.15 drop: a hint, 4 bases only), `_end` below `_deep` there. The 2-GPU 4×128k lane with fp16 KV: 40/40 soak rounds and
game-dev pass, but ~97 s a round (one-GPU lane 43 s). **t129 (2026-12-07):** a 4th reasoning run on gamedev/fastengine
(0.88 / 0.64) → **4-run means 0.88 / 0.70** (runs 0.91/0.90/0.82/0.88, 0.77/0.71/0.67/0.64); one GPU (the lane config, int8 +
KV streaming): ctxcode 64k 8/8, ctxcode_hard 0.83 at normal length → 0.71 at 64k (the 128k tasks are 134-136k Strata tokens,
over that config's 131,072 window: not run); llama.cpp f16 ctxcode_hard reversed: 0.69 → 0.66 / 0.66 / 0.71 (64k/128k/200k) —
**llama.cpp shows no depth effect in two runs, Strata drops ~0.12-0.15 in three**; llama.cpp with reasoning on ctxcode 22/24
(off 23/24: reasoning adds nothing for these). Strata's `--spec` cannot go below 2 for a native Qwen4 pack, so the split's
verify fault cannot be tested away. **Reasoning effort:** Qwen4's template takes `reasoning_effort` xhigh/high/low/off and
defaults to high, so every "reasoning on" Qwen4 run here was high. **t130/t131 (2026-12-08):** Strata effort low = high
(gamedev 0.86, fastengine 0.70, same tokens). **llama.cpp on the same unsloth UD-Q4_K_XL file Strata runs, reasoning high 32k:
gamedev 0.92 (24/28), fastengine 0.66** — so the old llama.cpp 0.77 came from ggml-org's first Q4_K_M upload, not the engine;
effort low there: 0.85 / 0.63 at **half the tokens** (324k vs 635k). Strata one GPU, 256k window: ctxcode_hard 0.83 at normal
length → 0.71 / 0.74 / 0.64 at 64k / 128k / 200k (the Strata depth loss holds and is largest at 200k). **Q2_K on ctxcode 24/24**
(64k-200k) — 2-bit weights keep long-context coding. |
| gpt-oss:120b, reasoning effort **high** (`gpt-oss:120b-high`) | 3×24GB | — | — | — | — | — | — | 65 | t124 (2026-12-06), gamedev + fastengine at a 32k budget: **40 of 49 answers run out of budget while reasoning** (gamedev 0.06, 1/28; fastengine 0.19), so effort high needs far more than 32k on these tasks. **At 64k on the 11 gamedev tasks medium fails (t125): 2/11, 6 still out of budget** — effort high is a dead end here. Medium (the lane's default, 0.86 / 0.75) stays its setting. |
| dsv41-flash-coding (nace-ai, DSV4.1-Flash-1017 with 200 of 384 experts kept for code, IQ1_S 71.8 GB + its 110.6 GB IQ4_NL Engram via `ple=`) | 3×24GB `--fit`, llama.cpp master `~/GIT/llama.cpp-master2` | **19/19** | 3/4 | 4/4 | FAIL (39/40) | 3/3 within its 32k cap | 5/5 | 20.3 | **Default set 2026-11-27: 34/36 eligible** (`output/t71-dsv41coding-spot.json` + `-rest-1..3`; spot 9/10): fails python_config_loader and node_paratrooper (39/40); 64k+ SKIPPED_CTX by its max_ctx. **Rust 2/10, partial 0.59** (`t71-dsv41coding-rust`; compiles, wrong answers). Better than ISTA's pruned Coder (17/19 coding, 8/10 spot) at a similar size class, and the main file loads only together with its Engram table (`per_layer_token_embd.weight`). WSL memory: 67 GB RSS + the Engram in page cache took the VM to 1 GB free and 10 GB swap during the run — the host lagged. Not promoted; both files deleted 2026-11-28. |
| kolibri-1.1 (Aleph Alpha, 75B MoE / 3.44B active, Apache-2.0; Q4_K_M 45.5 GB) | 3×24GB `--fit` (49.5 GB VRAM), llama.cpp PR #32891 (`~/GIT/llama.cpp-kolibri`) | **19/19** | 3/4 | 3/4 (entities FAIL) | FAIL | 3/3 within its 32k cap | 4/5 | 53.4 | **Default set 2026-11-25: 32/36 eligible** (`output/t68-kolibri-spot.json` + `-rest`): fails python_fastapi_endpoint, node_para_entities, node_paratrooper, multihop_chain_5; spot 9/10. **Rust 0/10, partial 0.37** (`t68-kolibri-rust`): every answer compiles and runs but fails most tests (rs_pick_sea 0/7, rs_wgsl_lambert 1/20) — perfect Python/JS coding, no Rust. Honours `enable_thinking: false`. Not promoted; GGUF and PR worktree deleted 2026-11-26. |
| daisyrose:27b (RadixArk, RL-only post-train of Qwen3.8-27B; bartowski Q4_K_M 17.3 GB) | 1×24GB, llama.cpp master (`~/GIT/llama.cpp-master2`: bartowski's b12412 file lacks the tensor layout the pin expects, `ssm_beta.weight`) | spot 9/10 | — | — | FAIL | — | — | 46.2 | Spot 2026-11-26 (`output/t68b-daisyrose-spot.json`, f16 KV, reasoning off): only node_paratrooper fails. Its base qwen3.8:27b passes 10/10 (`t22-spot-pin-qwen38`), so the RL post-train adds nothing here. Not promoted; GGUF deleted 2026-11-26. |
| sensenova-loop:9b (SenseTime, 9B looped transformer: 24 of 32 layers run twice; Q4_K_M 5.8 GB) | 1×24GB, llama.cpp PR #32588 `e8ba1dcdb9` | spot 7/10 | — | node_para_core FAIL (6/7) | FAIL (0/40) | — | — | 75 | Spot 2026-11-20 (`output/t67-sensenova-loop-9b-spot.json`, reasoning off, 3 min, 10.5 GB VRAM). PASSES csv_nordic_property, node_csv_parser, python_expr_eval, python_tokenizer; fails python_hashmap (writes `_TOMBSTONE = (_TOMBSTONE,)`: NameError at import), node_para_core, node_paratrooper. Below gemma4:12b-qat (9/10 at 86); not promoted; GGUF and PR build deleted 2026-11-20. |
| qwopus3.8:27b-coder (Jackrong, coder fine-tune of Qwen3.8-27B, Q4_K_M 16.8 GB) | 1×24GB | spot 8/10 | — | — | FAIL (38/40) | — | — | 44.3 | Spot 2026-11-07 (`output/t44-qwopus38-spot.json`, pin, order-independent, f16 KV, reasoning off). Fails **python_hashmap** (5/11 at 433 tokens — its base qwen3.8:27b passes with the same f16 KV, so the fine-tune lost it) and node_paratrooper. Same speed as the base, two tasks worse. Not promoted; found by the trending scan. |
| flint (RecursiveSI, coding-agent MoE 39.8B/A2.5B, unsloth UD-Q3_K_XL 18.5 GB, needs llama.cpp master) | 1×24GB, master bcb015287 | spot 7/10 | — | node_para_core FAIL | FAIL | — | — | 138.6 | Spot 2026-11-07 (`output/t46-flint-spot.json`, 20.8 GB VRAM, reasoning off). PASSES python_hashmap (unlike the A3B class), node_csv_parser, expr_eval; fails on agent-format habits: csv_nordic NO_BLOCKS in 4 s (a 'let me look at the test file' preamble, no file), node_para_core leaves a literal `...content...` in game.js, node_paratrooper writes to the placeholder `path/to/file.ext`. REJECTED; GGUF deleted. Found by the trending pass. |
| qwen3.8-flash-next-coder (**GGUF deleted 2026-12-02**, fetch-hf.sh restores; ISTA GSQ-RCO-Coder, half the experts pruned for code, IQ1_M 58.4 GB: 29.6 GB transformer + 28.8 GB n-gram shard) | 3×24GB via --fit, pin 67a17c17c | 19/19 | 4/4 | 4/4 | FAIL (38/40) | 6/6 (256k: 18.3 tok/s, 517 s) | 5/5 | ~40 | **Full default set 2026-11-07: 38/39 in 29 min** (`output/t46-fncoder-full.json`; only node_paratrooper fails) — the best flash-next profile (AD 36/39 in 40 min, csv_nordic PASSES here). Spot (t44) 9/10 at 36.2, prefill 403. **~34 GB VRAM after load** (AD 58.9): the n-gram shard stays mmap'd. **2×24 GB (`CUDA_VISIBLE_DEVICES=0,1`, t46): spot 9/10 at 59 tok/s, 33 GB** — faster than on three GPUs. No fault after context_64k (AD's caveat). Loads on the pin (stock layout). **Replaced flash-next-ad in 3x24gb.txt and added to 2x24gb.txt 2026-11-07 (user's decision); AD rollback commented there.** **Gamedev/fastengine 2026-11-07 (`t48`, 80 min at 38 tok/s): gamedev 8/32 (older 28: 8/28, 0.43), fastengine 3/17 (16: 3/16, 0.54), diag 20/21 + 17/18 — worse than AD (12/28 0.50, 9/16 0.66): 19 of 49 code answers do not compile, mostly syntax errors (CS1003/CS1513, none from Unity's rules) — the 1-bit pruned build slips on C# syntax. Not a C# pick; gpt-oss stays.** |
| qwen3.8-flash-next on **Strata** (Niko1221/Strata v0.2.13.1-152, `--backend openai-ext` via `strata-run.sh`, configs in `~/GIT/Strata-data/bench/`) | 3×24GB | spot only | — | — | **PASS 40/40, deterministic** (UD-Q4, split 16,32) | — | — | 36.5 (UD-Q4) / 62.9 (coder) | 2026-11-11/12, `t49`-`t53`, caches off, no draft layer. **unsloth UD-Q4_K_XL** (111 GB, does not fit VRAM): auto split 5/10 at 21.0 (46% GPU expert-cache hit: the auto split put 33 layers on the 4090), `--layer-split 16,32` **7/10 at 36.5** (llama.cpp same file 6/10 at 20.7), node_paratrooper PASS and a reversed-order repeat token-identical; misses are the model's missing END_FILE (csv_nordic, csv_parser, para_core). **ISTA coder IQ1_M** (fits VRAM): 7/10 at 59.6 auto / 62.9 split (llama.cpp 9/10 at 59 on 2 GPUs); loses csv_nordic + csv_parser on every split. The layer split changes answers (GPU vs CPU experts). Not promoted; UD-Q4 files deleted 2026-11-12. **Edge0-145B on the **edge0-strata** fork: own row above (35/38 on one 4090). **ro99/strata** (`~/GIT/strata_other`, a different engine; safetensors) with gemma4:31b (BCCard GPTQ MXFP4A16 of stock Gemma-4-31B-it) on both 3090s, 32K context (`t54`, 2026-11-13): **8/10** (fails node_csv_parser, node_paratrooper), reversed repeat token-identical, but prefill 4-23 tok/s and decode ~17 tok/s, 83 min for the spot set; its fast path needs all layers on one card (~16K context only). Needs `/usr/lib/wsl/lib` first on `LD_LIBRARY_PATH` (strata-run.sh does it). Not pursued; checkpoint deleted 2026-11-13. **Inkling-2-Mini on Strata 0.2.23's strata-inkling** (t73, 2026-11-28; the SAME unsloth UD-Q4_K_M GGUF as llama.cpp, one 4090, fp16 KV, no draft, tail-skip off; built with CMake in `~/GIT/Strata-0223/build-ink`, tokenizer from thinkingmachines' tokenizer.json + template): **spot 9/10 at 99.5 tok/s** vs llama.cpp 9/10 at 60.8, **reversed repeat token-identical**, 2.4 vs 11.5 min. **Answers are 2-4× shorter** (node_csv_parser 453 vs 2,059 tokens, hashmap 797 vs 1,796) and node_paratrooper now finishes (38/40, 5,168 tokens) where llama.cpp ran out of its 24k budget: llama.cpp most likely still generated hidden reasoning under effort "none" (not verified); Strata reports none (it maps enable_thinking false to level 0). **Game-dev on Strata (t74, 7 chunks + Rust, 97 tok/s, 30 min vs llama.cpp's 140):** gamedev older 28 11/28 **0.54** (llama.cpp 0.41), fastengine older 16 **3/16, 0.57** (llama.cpp 9/16, 0.67), Rust **5/10, 0.73** (llama.cpp 6/10, 0.69); out-of-budget answers 2 vs 20, but **13 do not compile vs 5** — the terse answers finish, the hidden reasoning llama.cpp likely does buys correctness on the harder C#. Net: about equal quality, ~4.7× faster on Strata. **With reasoning effort LOW on Strata (t75, 2026-11-29; `"reasoning_effort": "low"` in the config + `--think`, 16k budget): spot 9/10, gamedev older 28 18/28, partial 0.71; fastengine older 16 7/16, 0.69; 0 out of budget, 11 do not compile; 36 min at 97 tok/s, only 29% more tokens than effort none.** That puts a one-4090 model next to gemma4:31b-qat (0.73) on gamedev, behind only gpt-oss:120b (0.86, three GPUs): a little reasoning is what Inkling needs, and Strata makes it cheap. **Rust at effort low (t76): 7/10, partial 0.88 — the best Rust result of any model** (gpt-oss:120b 0.82 / 5, Hy4-flash 0.73 / 6), 27k tokens. **Swift-1.5-Flash-Next GSQ-RCO IQ3_S** (UkisAI, 83.7 GB, fits VRAM; t63, 2026-11-17): Strata `--layer-split 16,32` **8/10 at 65.6 tok/s with node_paratrooper PASS 40/40**, reversed repeat token-identical (misses: csv_nordic and expr_eval without END_FILE); the pin with `--fit` 8/10 at 39.0 (expr_eval 12/15, paratrooper 36/40). Same score as its Q4_K_M (9/10 on llama.cpp, 10-09) within a task; Strata 1.7× faster on a file that fits VRAM. Rust on Strata (t64): 2/10, partial 0.29 — 7 answers without END_FILE. GGUF and Strata pack deleted 2026-11-18. The Strata config must give the first shard as `--ple-gguf` too (the n-gram table sits in shard 1 of this file, not shard 2). |
| edge0-145b (Edge0, "latent MoE" from Qwen3.8-Flash-Next, 48 layers × 512 experts, 10 active, Q3_K 40.8 GiB + 51 GB FP8 n-gram table; own licence) | 1×24GB + RAM, edge0-strata `da9cc52` (Niko Strata fork), CUDA 12.4 + g++-13 | 17/19 | 4/4 | 4/4 | FAIL (35-37/40) | 5/5 (128k: 40 tok/s, 46 s; 256k SKIPPED_CTX) | 4/5 | 33.5 | **Full default set 2026-11-14: 35/38 eligible in 16.7 min** (`output/t58-edge0-145b-full.json`): fails python_merge_intervals (1/10), node_paratrooper, multihop_chain_5. Spot 9/10 at 32-36 tok/s in four runs (`t56`, `t57b`; t57 8/10). 6,589 experts in the 4090's cache, 37 GiB in RAM on the CPU; prefill 330-1,600 tok/s. Config `~/GIT/edge0-models/bench/edge0-145b-q3k.json`: no `--mtp`, caches off, `--adapt-swaps 0 --pcie-frac 0`, `STRATA_ROUTE_TAIL_SKIP=0` (the fork skips missed rank-7+ experts by default), `STRATA_IQ_MT_MIN=1`, `STRATA_PREFILL_CPU_SHARE=0`; the fork rejects `--lookup-max-t`. **Not reproducible across server restarts** (identical within a server; varies per start, timing-dependent CPU/GPU expert scheduling), so close calls are provisional. Below qwen3.8:27b on one GPU (38/38); not promoted. |
| qwen3.8:27b-byteshape (ShapeLearn IQ4_XS-3.84bpw, 13.1 GB, MTP embedded) | 1×24GB | 19/19 | 4/4 | 4/4 | FAIL (39/40, test 33) | 128k (1 GPU) | 5/5 | 49.3 | **Full default set 2026-10-15: 37/38 eligible in 13 min** (`output/t14-full-qwen3-8-27b-byteshape.json`, order-independent mode, pin 67a17c17c), only node_paratrooper fails; spot 9/10 at 52 tok/s. Same score as the original Q4_K_M at 5 GB less and slightly faster; python_hashmap PASS (f16 KV). Fits a 16 GB card by size (untested there). Scouted and promoted to `24gb.txt` 2026-10-15. Gamedev 9/28 (0.57, 8 do not compile), diag 19/21; fastengine 2/16 (0.58): no gamedev edge over its siblings (Q4_K_M 0.61, nvfp4-mix 0.56). |
| lfm2.5:24b-a2b (Liquid AI, lfm2moe ~2B active, QAD-Q4_0 12.6 GB) | 1×24GB | 18/19 | 2/4 | 1/4 | FAIL (NO_BLOCKS, 24k budget) | 64k (128k NO_BLOCKS) | 5/5 | 235.8 | **Full default set 2026-10-15: 30/38 eligible in 14 min** at `--num-predict 8000` (`output/t14-full-lfm2-5-24b-a2b.json`). Coding 18/19 (only csv_nordic, 0.93) incl. python_hashmap, node_csv_parser, expr_eval — far above lfm2:8b (3/10) and the A3B class at ~1.5× their speed. Fails config_loader + fastapi (MoE pattern), para_turret; entities/combat/paratrooper ran out of budget at 8000. **L6 at `--num-predict 24000 --num-ctx 32768` (2026-10-15, `output/t15-l6-lfm25-*.json`): core PASS, turret 0.65, entities 0.76, combat 0.68 (all complete files, wrong logic), paratrooper still out of budget at 24k — a capability gap, not a budget one. The `thinking` flag changes nothing (token-identical answers).** A fast coding model, not an L6 one. |
| gemma4:12b-qat (lmstudio-community dense 12B QAT Q4_0, 6.5 GB) | 1×24GB | 19/19 | 3/4 | 3/4 | FAIL | 64k (max_ctx 65536) | 5/5 | 82.7 | **Full default set 2026-10-21: 34/37 eligible in 6.8 min** (`output/t21-full-gemma4-12b-qat.json`, order-independent, pin 67a17c17c); spot 9/10 at 86 tok/s. Perfect coding incl. csv_nordic and python_hashmap (f16 KV) at a third of gemma4:31b-qat's size and twice its speed; fails python_fastapi_endpoint and node_para_entities (its 31B sibling passes both). The strongest model under 8 GB tested here. Scouted 2026-10-21 (back on HF after a July removal); **added to `24gb.txt` and `16gb.txt` 2026-10-21 (user)**. fastengine_gl: canvas_fill PASS, B07 0/6 (`t22`/`t24`). **Gamedev/fastengine 2026-10-22 (`t26`, 31 min at 90 tok/s): gamedev 4/32 (0.37; the older 28 0.32, 11 do not compile), diag 16/21; fastengine 0/17 (0.30), diag 14/18 — a coding model, not a game-port one.** Passes `cs_css_alpha_linear` (second ever, after swift-1.5) but misses the floor task `cs_fixed_timestep` (0.91). |
| qwen3.5:27b | 2×24GB | 19/19 | 4/4 | 4/4 | FAIL | 6/6 (256k) | 3/3 | 28.4 (coding) | bartowski dense Q4_K_M, ~16GB, thinking=true, q8_0 KV. CONFIRMED 2026-08-13 complete profile — **Skill L6, every task group perfect except paratrooper**. Web 4/4 incl. fastapi — **first dense 27B to pass fastapi, BREAKS the "dense ≥31B" cutoff; revised rule: all dense models pass fastapi regardless of size**. L6-stepped 4/4 incl. entities — **dense 27B passes where A3B MoE of the same generation (qwen3.5:35b) fails, confirming the entities gap is MoE-architectural, not generational**. Dramatically faster than qwen3.6:27b at ctx=32768 (~28 vs ~12 tok/s) — q8_0 KV (NOT f16; the f16 rule applies only to qwen3.6:27b/qwen3.8:27b) gives 2× memory efficiency here while still preserving hashmap precision. max_ctx=131072. GPU max 65-69°C. |
| **python_fastapi_endpoint web-group cross-model table** (various configs, 2026-07-02 through 2026-08-13) | — | — | — | — | — | — | — | — | qwen3.5-122b:a10b 4/4@38.4; qwen3.5:27b 4/4@27.8 (breaks dense≥31B); qwen3.6:35b-A3B unsloth 4/4@101.1 (same base as noctrex, confirms Qwen3.6-A3B instruct passes regardless of quant format); noctrex-qwen3.6:35b 4/4@116.7; equinox:31b 4/4@40.3; qwen2.5-coder:32b-q4 4/4@33.3; gemma4:31b-qat 4/4@42.2 (confirms dense≥31B is architectural, not Qwen-specific); **gemma4:26b-qat 4/4@126.6 — BREAKS dense≥31B, first MoE and first sub-31B model to pass, QAT Q4_0 is the likely differentiator**; qwen3-coder:30b-1m 2/4@150.8 (FAIL config_loader+fastapi, partial-method-completion); quest:35b 2/4@131.2(ollama)/107.5(ls10094) (FAIL config_loader+fastapi, RL fine-tune A3B); glm4.7-flash 3/4@112.8 (FAIL fastapi, Field(min_length=1) accepts "   " as valid); qwen3-30b:2507 3/4@162.1 (same FAIL pattern); qwopus3.6:35b 3/4@161.8 (FAIL fastapi despite sharing noctrex's passing base — fine-tune-dependent, not architecture); qwen3-coder-rtpurbo:30b 2/4@192.9 (same 2-task FAIL as 1m); qwen3.5:35b 3/4@119.4 (FAIL fastapi, PASS the other 3). **Revised discriminator (2026-08-13): dense passes regardless of size; MoE passes only when standard-instruction or QAT; post-trained MoE (coder/RL/agentic) uniformly fails; thinking doesn't help MoE.** Second discriminator, python_config_loader: fails models with Python *structural* gaps (qwen3-coder:30b-1m, quest:35b — both also fail python_multifile_rename). |
| north-mini-code | 1×24GB | spot 6/10 | — | — | — | — | FAIL (distractor) | 141 | Cohere 30B MoE 3B active, Q4_K_M, ~18GB. Format non-compliant on complex tasks — agentic training emits verbose prose/markdown before code, exhausting 8000-token budget before BEGIN_FILE on csv_nordic, tokenizer, node_para_core (all NO_BLOCKS). Token efficiency 0.130 p/k (worst seen). Passes hashmap where format compliance holds. distractor_notes TESTS_STILL_FAIL (wrong retrieval). Do not benchmark further without a format fix. |
| gemma4:26b | 1×24GB | spot 7/10 | — | — | FAIL | — | — | 124.4 | noctrex Gemma4 A4B MXFP4, ~15.4GB, Ampere+. SKIP (below 8/10). PASS incl. **hashmap (L5! — first confirmed Gemma4 A4B pass on this canary)**, node_para_core. FAIL: csv_nordic (wrong solution at ~2.6k tokens), csv_parser (TRUNCATED — 16k budget consumed by verbose preamble, structural, not fixable by more budget). hashmap PASS distinguishes this from stronger-looking rejects (glm4-tulu:32b, glm4.7-flash) that also fail it. |
| gemma4:26b-qat | 1×24GB | 18/19 | 4/4 | 3/4(1GPU)→4/4(2×24GB) | FAIL | 6/6 (256k, 2×24GB) | PASS | 129.3 (coding) / 126.6 (web) | lmstudio-community Gemma4 A4B QAT Q4_0, ~13.4GB, no Ampere+ needed. Spot 9/10→promoted→18/19 full coding. FAIL: java_word_freq only (4.38s quick capability fail). **BREAKS "dense ≥31B" fastapi cutoff — first non-dense-≥31B pass; QAT Q4_0 is the likely key, not active-param count.** QAT vs MXFP4 (same arch, different quant) comparison: csv_nordic FAIL→PASS, csv_parser TRUNCATED→PASS, fastapi untested→PASS — **QAT eliminates the verbose-preamble pathology entirely and fixes both CSV capability and fastapi validation**. L6-stepped single-GPU 3/4 (entities NO_BLOCKS — ctx=8192 default, a window issue not capability) → 2×24GB --num-ctx 32768: 4/4 PASS. Effective Skill L3 (java_word_freq caps; hashmap+dijkstra PASS). context_256k PASS at same speed tier as 128k (62.4 vs 62.7 tok/s) — architecture handles 262144 cleanly at only 13.4GB weights. Added to 2x24gb.txt. |
| glm4-tulu:32b | 1×24GB | spot 6/10 | — | — | FAIL | — | — | 40.6 | mradermacher ZhipuAI GLM-4-32B dense, Tulu i1-Q4_K_M, ~19.7GB. SKIP. FAIL: csv_nordic, **hashmap (dense GLM-4-32B does not pass the canary; Tulu fine-tune makes no difference)**, node_para_core. Dominated by glm4.7-flash (29/33 @111 tok/s) despite being 4GB larger. Same ~41 tok/s speed tier as qwen2.5-coder:32b-q4/equinox:31b but worse quality than both. Rejected. |
| quest:35b | 2×24GB (3-GPU auto / tensor_split=1\|1) | 17/19 | 2/4 | 4/4 | FAIL | 6/6 (256k) | 3/3 | 100.0 (coding, ls10094) / 97.3 (tensor_split=1\|1 spot) | Almost certainly Qwen3.6-A3B base (entities PASS = strong Qwen3.6 discriminator). **llama-server 10094 kq-mask regression swapped two failures vs ollama: python_multifile_rename FAIL(ollama)→PASS(ls10094); python_hashmap PASS(ollama)→FAIL(ls10094)**. Web FAIL: config_loader+fastapi (RL fine-tune A3B pattern, matches ollama result). L6-stepped 4/4 (11th completer), very slow at 3-GPU auto-dist (no tensor_split in config: core 24.9→combat 10.5 tok/s, needs --model-timeout 600) vs 97.3 tok/s once tensor_split=1\|1 is set (now fixed in 2x24gb.txt). context_256k 52.4 tok/s — 3× faster than qwen3.5:27b dense (16.4) at same ctx (MoE A3B efficiency). **⚠ UPDATE 2026-09-26: on the current pinned 67a17c17c binary, python_hashmap is itself GPU-split-dependent for this model — 3/3 PASS single-GPU, 3/3 FAIL at 2×24GB tensor_split=1\|1 (confirmed via the cross-GPU sensitivity sweep below) — the "17/19"/FAIL-hashmap figure above was measured on ls10094; on 67a17c17c this task's result depends on which GPU split is used. Treat any single-config hashmap result for this model as provisional.** |
| qwen3.6:35b-A3B (unsloth UD-Q4_K_M) | 2×24GB | 17/19 | 4/4 | 4/4 | — | 6/6 (256k) | 3/3 | 99.7 (coding) / 71.0 (ctx) / 97.4 (L6-stepped) / 86.7 (multihop) | thinking=true, f16 KV. FAIL: csv_nordic (kq-mask regression, same as noctrex variant), csv_parser (quoted-comma structural gap — noctrex's MXFP4 build passes this, Q4_K_M at ls10094 does not). PASS hashmap (f16 KV correct for this arch), dijkstra. Web 4/4 confirms Qwen3.6-A3B base instruction model passes fastapi (no coder/RL penalty). Full profile Skill L6 (17/19+4/4+4/4+6/6+3/3). |
| qwen3.5:35b | 2×24GB | 3/4 (web only shown) | 3/4 | FAIL (entities) | FAIL | 6/6 (256k) | 3/3 | 77.2 (ctx) / 93.4 (multihop) | A3B MoE Qwen3.5 generation. **FAILS para_entities (CONFIRMED genuine capability gap at ctx=32768/num-predict=16000, TESTS_STILL_FAIL 103.4 tok/s — not a ctx-window issue)**; core/turret/combat PASS. Web FAIL fastapi only (3/4). context_256k 55.7 tok/s — between noctrex Qwen3.6 (46.1) and quest:35b (52.4). Key architectural finding alongside qwen3.5:27b: **the entities gap is A3B-MoE-specific, not a Qwen3.5-generation issue** — dense Qwen3.5:27b passes entities, A3B Qwen3.5:35b fails it. |
| noctrex-qwen3.6:35b | 2×24GB | 32/33 (full-run 2026-06-24)→34/37‡ | 4/4 | 4/4 | FAIL | 6/6 (256k) | 3/3 | 121 (2026-06-24 full run) / 68.0 (ctx, ls10094) | MXFP4 MoE. L6-stepped 4/4 (the 2026-07-23 single-GPU entities FAIL was a ctx=8192 window issue, resolved at --num-ctx 32768 on 2×24GB). Web 4/4 incl. fastapi (field_validator+.strip()). ‡REGRESSION 2026-07-23 (ls10094 kq-mask #25370): csv_nordic UNEXPECTED FAIL (was PASS 2026-06-24/07-03) — regression confirmed stable across later binaries too (still FAILS as of the 2026-08-15 binary-regression spot-check). context_256k 46.1 tok/s (ls10094) vs prior-binary 75 tok/s — consistent binary overhead pattern. No `thinking` flag set for this MXFP4 config. |
| qwen3.6:27b | 2×24GB (3-GPU auto, f16 KV) | 35/37 | — | 4/4 | FAIL | 4/6 (64k; 128k NO_BLOCKS slow-but-passes control, 256k SKIPPED/TOOL_ERROR history) | — | 43.9 (2026-07-23 compare) / 40.2 (2026-06-24) | Dense 27B, f16 KV required (hashmap precision rule). 2026-07-23 compare: 35/37, Skill L5; context_256k TOOL_ERROR 7200s (max_ctx cap now fixed in default.txt). L6-stepped 4/4 CONFIRMED at --num-ctx 32768 (very slow: core 13.4→combat 9.6 tok/s over 417s, needs --model-timeout 600 — dense attention at 32k ctx is O(n) bandwidth-bound, ~3.75GB KV causes 3×+ slowdown vs 8k). Served as the DENSE-27B ctx_128k control for qwen3.8:27b's DeltaNet investigation: 4.6 tok/s/2275.9s — actually *worse* than qwen3.8:27b's 10.2 tok/s at the same depth, proving the single-GPU slowdown past 64k is a general VRAM-saturation pattern, not DeltaNet-specific. Binary-regression spot-check (2026-08-15, same build as qwen3.8:27b): hashmap PASS 44.4 tok/s, no drift. Also confirmed to also FAIL paratrooper on single-GPU (not just its documented 3-GPU auto-dist config) — a genuine large capability gap, not qwen3.8:27b-style config sensitivity. |
| **2×24GB full-run compare, 2026-06-24** | — | — | — | — | — | — | — | — | qwen3.6:27b 32/33@40.2, noctrex-qwen3.6:35b 32/33@121 — both fail only paratrooper (universal wall). quest:35b 29/33@131.8, Skill L1 (python_multifile_rename fails on this older ollama binary — later reversed on ls10094). context_256k: qwen3.6:27b 26 (prior binary), noctrex 75, quest:35b 73. |
| **2026-07-23 default.txt single-GPU compare** (llama-server 10094, 8/9 models run, gpt-oss:120b skipped — GGUF not downloaded) | — | — | — | — | — | — | — | — | qwen3.6:27b 35/37@43.9 Skill L5; noctrex-qwen3.6:35b 34/37@140.9 L2 (csv_nordic UNEXPECTED FAIL regression); qwen3.5:35b 33/37@159.9 L2; equinox:31b 32/37@40.5 L4; qwen3-30b:2507 31/37@177.3 L2; glm4.7-flash 31/37@131.8 L1 (config_loader UNEXPECTED FAIL regression); qwen2.5-coder:14b 27/37@83.2 L2; gpt-oss:20b 25/37@227.8 <L1 (9 NO_BLOCKS — non-deterministic model, see below). **Cross-pattern: each model regressed on a DIFFERENT task (noctrex→csv_nordic, glm4.7-flash→config_loader), ruling out task-level flakiness — the ls10094 kq-mask f16 change (#25370) shifted attention model-architecture-specifically, not fixable without a new binary or bisect.** Prior-binary scores: noctrex 34/37→35/37, glm4.7-flash 31/37→32/37. |
| gpt-oss:20b | 1×24GB | varies 22-26/33 | — | — | — | 4/6 (stable fail at 64k) | 2/3 | 227.8 | **Non-deterministic at temperature=0** — verbose "semi-thinking" in plain-text output (not reasoning_content) has variable length between identical runs (22/33 to 26/33 observed), exhausting the 4800-8000 budget inconsistently on python_minheap/dijkstra/hashmap/tokenizer/para_combat. Needs 8000+ for expr_eval/tokenizer. Stable failure: context_64k TESTS_STILL_FAIL (wrong retrieval, RC-5000 instead of correct value — a retrieval bug specific to that depth, not budget). Skill <L1. Adding `thinking` does NOT help (different planning loop) — correctly left without it. Consider excluding from the canonical comparison set given the non-determinism. |
| gpt-oss-120b Fable-5 (Q5_0, 75.1GB) | 3×24GB | — | — | — | FAIL | — | — | 7.8-9.2 | CONFIRMED REJECTED 2026-08-12. 6-7× slower than GPU-resident base gpt-oss:120b (55 tok/s). Fable-5 distillation does not fix the L6 universal wall (paratrooper still fails). See `candidates.txt` for full results. |
| qwen3.8-flash-next (official unsloth UD-Q4_K_XL, ~106GB 4-part) | 3×24GB via --fit | — | — | node_para_core FAILS 6/6 | **PASS on 67a17c17c, 2nd confirmed ever** (2026-09-03, 6/6 repeat-verified); **FAILS 3/3 deterministically on bed0a8566, see Notes** | **6/6 incl. 256k, CONFIRMED on production 67a17c17c** (128k: 12.2 tok/s/703.4s; 256k: 11.3 tok/s/1365.1s — re-verified 2026-10-03, replacing the earlier bed0a8566-only numbers) | — | ~22-24 (183-244s per run, 67a17c17c) | qwen4exp architecture (Gated DeltaNet + QSA hybrid + N-gram Embedding + MTP), needs mainline llama.cpp ≥ the qwen4exp merge (now pinned 67a17c17c). Unlike qwen3.8:27b's pass this is NOT tied to one irreplaceable file — standard rebuildable unsloth quant + standard binary. **Does NOT complete the full L6-stepped chain** (node_para_core step-1 fails reliably) — a from-scratch paratrooper pass in isolation, a genuinely different achievement from the stepped-chain completers. `--fit on --fit-target 4096` only (never combine with `-ngl`/`--tensor-split`, they conflict with --fit's auto-placement and cause OOM fallback). Context_128k/256k are notably slower (12.2/11.3 tok/s) than this model's short-task baseline (~22-24 tok/s) — long-context decode is genuinely slower here on this architecture at this VRAM tier, a real number not an artifact (⚠ this specific re-verification run was invoked via bare `bench.py`, not `./run.sh`, so hwmonitor did NOT cover it — see the bench.py/hwmonitor gap note in Known Issues; no crash occurred and pre/post snapshots were normal, but treat as unmonitored, not as a clean pass on that front). **THIRD REGRESSION CONFIRMED 2026-10-03 at commit `bed0a8566`** (608 commits past the pin, included the qwen4exp MTP/tensor-split/GDN-fix cluster that motivated the attempt — see Extended Model Investigations below): python_hashmap 23.0→8.16 tok/s (−64.5%), python_expr_eval 23.2→6.38 tok/s (−72.5%), python_safe_div ~19-24→30.47 tok/s (faster, same short-task-spared pattern as both priors). **Worse than a speed regression this time: node_paratrooper FAILS 3/3, deterministically (identical eval_count=5311 every run)** — the first of the three rebuild attempts to actually lose a confirmed capability, not just slow it down. Reverted back to the `67a17c17c` pin same day. **SPEED REGRESSION ROOT-CAUSED 2026-10-03 via `git bisect`: commit `c61b98b875` ("model: add NVIDIA Nemotron-3-Puzzle-75B-A9B support", #25444)** — changed `build_moe_ffn`'s per-decode-step expert-aggregation loop in `src/llama-graph.cpp` from reading `hparams.n_expert_used` (a plain scalar field) to calling `hparams.n_expert_used(il)` (a per-layer accessor function), to support Nemotron-3-Puzzle's heterogeneous per-layer expert counts. For qwen4exp (uniform expert count, no per-layer variation) this is value-equivalent but not performance-equivalent — 5/5 bisection steps in the `67a17c17c`(good)→`49c0dc82b`(bad) range came back bad, confirmed to sit at commit-graph position 1 of 35 (not the "82 commits" figure used elsewhere in this doc — that number was computed differently and is off; real `git rev-list --count` distance is 35). Mechanism confirmed via direct diff inspection, not just bisection — see `next-runs.md` for the full trail. **This explains the speed regression common to all three rebuild attempts (49c0dc82b, d81aef199, bed0a8566) — it's one bug, present from very early past the pin, not three unrelated issues.** The separate node_paratrooper capability loss (only present at bed0a8566, not at d81aef199) is a DIFFERENT, later-introduced regression — NOT bisected (Phase 2, ~213-commit range, was not attempted; Phase 1 alone took ~4 hours). Full rebuild/regression history (now reaffirmed a third time, after 49c0dc82b, d81aef199, and bed0a8566) in Extended Model Investigations below and `next-runs.md`. **2026-10-21, order-independent mode (the default since 10-14): node_paratrooper FAILS on the pin too, 39/40 ×2, identical 4,291 tokens (`output/t23-fn-para-pin-*.json`)** — the 6/6 pin passes all ran with the old server defaults (four slots + prompt cache), so this pass is a property of that mode, like gpt-oss's. Master 1242be66f6 gives 39/40 ×3 (4,373 tokens) in the same mode. |
| qwen3.8-flash-next-ad (AtomicChat AD-4.27bpw Q4_K_M, 94.5 GB: 56 GB backbone + 38 GB n-gram table) | 3×24GB via --fit, pin 67a17c17c | 18/19 | 4/4 | 4/4 (node_para_core PASS; unsloth build FAILS it 6/6) | FAIL (39/40) | 6/6 (256k: 7.6 tok/s, 781 s) | 4/5 (see Notes) | 34.3 | **Full default set 2026-10-30: 36/39 in 40 min** (`output/t34-full-flashnext-ad.json`); spot 8/10 at 34.3 tok/s vs the unsloth build's 6/10 at 20.7 in the same window (t33), 2× the prefill, 58.9 GB VRAM against 69.8 (the whole backbone on the GPUs; the n-gram table read from disk). Fails csv_nordic (missing END_FILE, the model's habit) and paratrooper (39/40). **Stability caveat:** the first request after context_64k on one server crashed (t34, multihop_reverse) or stalled (t35, multihop_forward) twice in three sequences (t36 clean; unsloth clean 1/1); the same tasks alone pass 3/3. **Replaced the unsloth entry in 3x24gb.txt 2026-10-30 (user's decision)**; rollback commented there. **Itself replaced by the ISTA coder build 2026-11-07** (38/39 vs 36/39, ~34 vs 58.9 GB VRAM); its GGUF deleted the same day (still on HF). **Gamedev/fastengine 2026-11-02 (`t39`, 85 min at 33.7 tok/s): gamedev 12/28, partial 0.50 (unsloth build 12/28, 0.62: seven AD C# answers do not compile where the unsloth ones were near misses; AD gains cs_ws_client and cs_light_port, loses node_room_authority and bash_kill_by_port); fastengine 9/16 (the most passes of any model), partial 0.66; new four 2/4 (0.72); diag 20/21, 18/18; no fault in 89 requests.** |
| swift-1.5-flash-next (UkisAI fine-tune of qwen3.8-flash-next, Q4_K_M 119.5 GB, gated) | 3×24GB via --fit, pin 67a17c17c | spot 9/10 | — | node_para_core PASS (base FAILS 6/6) | FAIL 21/40 (base PASSES; 1 run) | — | — | 4.2-28.6 (7.6-13 on long tasks) | CONFIRMED 2026-10-09. Gains node_csv_parser and node_para_core over base, loses node_paratrooper; gamedev first nine 6/9 (base 5/9). Not faster than base on this rig despite its "1.8× faster" claim. Different trade-offs, not a clear upgrade. Detail in `candidates.txt`. |
| qwen3.8-flash-next-16gb (same file/commit) | 1×16GB + CPU/NVMe expert paging | 18/19 | 4/4 | 4/4 | **PASS, 2/2** | 5/5 (128k; 256k SKIPPED_VRAM, min_vram_gb=48 guard) | 5/5 | 18.1 avg | RTX 5060 Ti 16GB + 88GB WSL RAM, CONFIRMED 2026-09-14/15, 37/38 eligible. Unlike the 3×24GB config above, **node_para_core PASSES here (2/2) and the full L6-stepped chain completes** — probably the different numerics of a 1-GPU+CPU-experts split vs. 3-GPU --fit (same class of effect as qwen3.8:27b's tensor_split sensitivity) rather than a capability difference. Only csv_parser fails (same format gap as the 3×24GB build). Recipe: `--fit on --fit-target 512 --no-repack` (never `--no-mmap`/`--mlock`), move model files off `/mnt/c` (WSL 9p, ~190MB/s) onto WSL ext4 first. |
| qwen3.8-flash-next-24gb (same recipe, one tier up) | 1×24GB + CPU expert offload | spot 8/10 | — | — | **PASS** | — | — | 16.7 avg | CONFIRMED 2026-09-26. **Slower than the 16GB box (16.7 vs 18.4 tok/s) despite 50% more VRAM** — contradicts the "more VRAM → faster" hypothesis this test was designed to check. node_para_core FAILS here (matches the 3×24GB rig, not the 16GB box) while paratrooper still PASSES — a 3rd independent VRAM tier to pass this task with this recipe, reasonably reproducible unlike qwen3.8:27b's file-specific pass. csv_parser fails as usual. |
| ornith:1.5-35b (jashepp, MXFP4 Q8_0-Imatrix) | 1×24GB | — | — | 4/4 | 1 PASS / 6 attempts (not reproducible) | — | — | ~155 | CONFIRMED 2026-08-24, 14th L6-stepped completer. entities PASS suggests Qwen3.6-A3B base, same lineage as qwopus3.6:35b. Unlike qwen3.8:27b/ornith:1.0-35b, paratrooper here is NOT reliably reproducible (1/6) — treat as a one-off, not a confirmed capability. Full entry in `candidates.txt`. |
| ornith:1.5-9b (jashepp, MXFP4 Q8_0-Imatrix, ~8.9GB) | 1×24GB | 17/19 | 3/4 | 3/4 | untested | 32k (hard cap, 3/3 within) | 3/5 | 79.3 (coding) / ~88 (web+L6+ctx) | CONFIRMED 2026-08-28 coding; web/L6/context/multihop CONFIRMED 2026-10-03. Fastest confirmed model in the 16GB/12GB tiers by a wide margin. FAILS csv_nordic_property + python_lfu_cache (both L3). PASSES node_csv_parser (L3) + python_hashmap (L5, strong for 9B-class). **Lineage clarified 2026-10-03: FAILS node_para_entities (TESTS_STILL_FAIL)** — the Qwen3.5-A3B-lineage signature, NOT Qwen3.6-A3B like the rest of the ornith family (ornith:1.0-35b, ornith:1.5-35b both PASS entities); core/turret/combat PASS (combat via step-4 reference scaffold). Web: FAILS python_fastapi_endpoint (TESTS_STILL_FAIL) — consistent with the A3B-MoE-fails/dense-passes fastapi pattern. Context: 3/3 PASS within the model's own max_ctx=32768 cap (8k/16k/32k); 64k+ SKIPPED_CTX as expected, not a capability gap. Multihop: 3/5 — PASS forward/reverse/distractor, FAILS multihop_chain_5 + multihop_cross_5 (both fast fails, not timeouts). Requires Ampere+ (MXFP4). f16 KV. hwmonitor WARN (GPU0 ~99-101% of 260W cap, routine, no CRIT). |
| **ornith:1.0-35b** (ornith-ai, Q4_K_M, ~21GB, no Ampere+) | 1×24GB | 18/19‡ | 3/4 | 4/4 | **PASS, 3/3 MD5-identical — 3rd ever, 2nd model (after qwen3.8:27b) to also complete the full L6-stepped chain, at ~3× its speed** | 3/3 (conservative 32k cap, see 2×24GB row) | 5/5 | ~131 (coding) | CONFIRMED 2026-09-25. Standard GGUF, no pinned commit, no irreplaceable file, no exotic quant — unlike both prior paratrooper passes. Web 3/4 (FAILS config_loader, NO_BLOCKS). ‡**Corrected from an original 8/10 spot-check** — see 2×24GB row; a 3×3 repeat matrix found python_hashmap reliably FAILS single-GPU (3/3) and csv_nordic_property's original single-GPU FAIL was a one-off anomaly (CLOSED 2026-09-26: replayed the exact original request sequence, ruled out session-state; 9/9 passes since, no trigger found). Real single-GPU score: 18/19 (hashmap only). Multi-GPU re-verification CONFIRMED 2026-09-25: 2-GPU explicit tensor_split=1\|1 FAILS paratrooper (149.3 tok/s/35.7s); 3-GPU explicit tensor_split=1\|1\|1 PASSES (13.0 tok/s/343.9s, much slower) — **the qwen3.8:27b cross-GPU fragility precedent holds exactly on a 2nd independent model**, confirmed via code diff (genuinely different, not just differently-flagged, generated code at each config). Use single-GPU to reliably reproduce the L6-full pass. Config variants (`-2gpu`,`-3gpu`) kept in `candidates.txt`. Added to `models/24gb.txt`. |
| ornith:1.0-35b | 2×24GB (tensor_split=1\|1, max_ctx=262144) | **19/19 (verified)** | — | 4/4 | FAIL (see single-GPU row) | **6/6 incl. 256k** (76.6 tok/s/132.1s) | 5/5 | 152.8 (coding/web/L6, 27/27 PASS) / 102.0 (ctx+multihop) | CONFIRMED 2026-09-26. **python_hashmap is a genuine, reliable cross-GPU flip — 3/3 FAIL single-GPU, 3/3 PASS here** — opposite direction from node_paratrooper's usual PASS(1GPU)→FAIL(2GPU) pattern, same underlying floating-point reduction-order mechanism. The single-GPU max_ctx=32768 cap was just conservative, not the real ceiling — matches other 35B-class MoE at this VRAM tier. |

**L6-stepped chain completers** (4/4 PASS on node_para_core/turret/entities/combat), by config: 3×24GB — gpt-oss:120b (~55 tok/s), qwen3.5-122b:a10b (~17 tok/s), laguna-s-2.1:118b-iq4 (~21 tok/s). 2×24GB (`--num-ctx 32768`) — noctrex-qwen3.6:35b (~91), qwen3.6:35b-A3B unsloth (~97), qwopus3.6:35b (~123), gemma4:26b-qat (~82), gemma4:31b-qat (~32), qwen3.6:27b (~12, f16 KV, needs `--model-timeout 600` for combat), qwen3.5:27b (~27, q8_0 KV — 10th completer, confirms the entities gap is A3B-MoE-specific not generational), quest:35b (~97 with tensor_split=1\|1; `--model-timeout 600` for combat). 1×24GB default ctx (compact MoE, no `--num-ctx` override needed) — glm4.7-flash (~111). 1×24GB `--num-ctx 32768` — ornith:1.5-35b (~155, 14th), ornith:1.0-35b (~131, 15th, **also passes L6-full**). 1×16GB + CPU/NVMe paging — qwen3.8-flash-next-16gb (~18, 16th; see table above). 1×24GB, llama.cpp master, `--num-ctx 32768`-class default — inkling-2-mini (~60, 2026-11-25). 3×24GB — hy4-flash (~22, 2026-11-19). **qwen3.8:27b is the only single-24GB default-ctx=8192 completer** (DeltaNet's tiny KV footprint lets the step-3 prompt fit without a ctx override) and the first to also pass L6-full.

**Running a Strata 0.2.2x engine on a GGUF (recipe, 2026-11-28; t73/t74):** Strata 0.2.23 runs the user's own `.gguf` on its
per-family engines (Inkling, Hy4, Qwen3.6). (1) A separate worktree, never the old `~/GIT/Strata` checkout (2,456 commits behind, holds
someone's uncommitted edit): `git -C ~/GIT/Strata worktree add --detach ../Strata-0223 origin/main`. (2) Build the family engine with
its CMake, not the stale `engine/src/inkling2/cuda/build_cuda.sh` (it links without `ink_host_avx2.cpp`): `cmake -S engine/src/inkling2
-B build-ink -DSTRATA_ENABLE_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES="86;89" -DCMAKE_CUDA_HOST_COMPILER=g++-13 -DCMAKE_CUDA_FLAGS="-D_AMXTILEINTRIN_H_INCLUDED
-D_AMXINT8INTRIN_H_INCLUDED -D_AMXBF16INTRIN_H_INCLUDED -D_AMXFP16INTRIN_H_INCLUDED -D_AMXCOMPLEXINTRIN_H_INCLUDED"` (nvcc 12.4 cannot
parse g++-13's AMX headers; the GPU code uses no AMX). (3) Tokenizer: the server only builds it from a `.strata` or from
`tokenizer.json` + `chat_template.jinja` beside its tokenizer folder (fetch them from the base repo, convert with
`terminal/tools/inkling_tokenizer.py`). (4) Config `~/GIT/Strata-data/bench/inkling2mini.json` (exe = the built engine, `--native <gguf>`,
`--gpu 0 --gpus 1 --kv fp16 --draft off --parallel 1`, env `STRATA_INK_TAIL_SKIP=off`); run with
`STRATA_DIR=~/GIT/Strata-0223 ./strata-run.sh <config> -- ...` (since 2026-12-02 a second worktree `~/GIT/Strata-main` holds v0.2.24, engine 0.1.72, with `build-ink` (t99) and `build-hy4`, the Hy4-Flash GGUF engine: `cmake -S engine -B build-hy4 -DSTRATA_ENABLE_CUDA=ON -DSTRATA_BUILD_HY4_FLASH=ON -DSTRATA_BUILD_TESTS=OFF` plus the same arch/host/AMX flags; checked out at **v0.2.27** since 2026-12-05 with `build-q4/strata-q4-lite`, the standalone Qwen4 engine: `cmake -S engine/src/q4lite -B build-q4 -DQ4LITE_CUDA_ARCH="86;89"`, `CC=gcc-13 CXX=g++-13`, same AMX flags. Strata's Qwen4 GGUF path takes only unsloth's UD quants at a pinned revision and needs a prepared trunk view + pack (`tools/qwen4_split_gguf.py`, `tools/iq_pack.py --compat-bf16`, ~25 GB extra); the t120b prep script builds the config with `qwen4_family.gguf_engine_args`) (it finds `terminal/serve/server.py`; STRATA_PYTHON defaults to the old
checkout's venv). Strata maps `enable_thinking: false` to the Inkling level "none". **Serving it as a helper lane** is planned and designed in `~/GIT/llm-service-provider/strata-lane-plan.md` (usability test
t77 = Phase A, real Claude Code agents via that repo's `selftest.sh`; Phase B = the integration options B1-B3). **Phase A result (2026-11-29): 22/22 real Claude Code agent tasks pass (gpt-oss: same), short tasks as fast or faster, but long sessions slow: decode falls to 12-34 tok/s at 15-30k-token prompts and a turn can think past Strata's 6,144 budget, so two game-dev tasks took ~29 min (gpt-oss 95-330 s).** **t78: the slowdown is Strata's 4-slot setup** (decode at 48k depth 10 tok/s with 4 slots, 82 with 1; the two slow tasks 518/400 s at 1 slot, effort low). **B2 built 2026-11-29** in llm-service-provider (`llmctl backend strata`, 1 slot; needs its `./install.sh` once).

**Coverage fill t108 (2026-12-03, 677 tasks, `output/t108-*.json`):** every kept model with its GGUF on disk now has every newer task
set (gamedev, fastengine, both diag sets, fastengine_gl, Rust, the text image tasks). Highlights: qwen3.8-27b-gsqrco (16 GB pick, 11 GB)
default 35/36, gamedev 0.59, diag 35/39; the fast A3B coders (tiel-coder, ornith:1.0-35b, glm4.7-flash) and gpt-oss:20b 0.17-0.35 on
gamedev and ~0.1 on image code; Hy4 Q2_K_L diag 37/39, GL 1/9; nobody passes more than 1/9 GL. Table in the December scorecard. **t109:** gemma4:26b-qat refetched and filled: default 37/39, gamedev 0.46, fastengine 0.23, diag 33/39, GL 0/9, Rust 0.34, image ~0.15 at 155 tok/s (its dense sibling gemma4:31b-qat: gamedev 0.73).

**Entities (L5, step 3) capability gap is A3B-MoE-architecture-specific, not generational or vendor-specific**: FAILS — qwen3.5:35b, qwen3-30b:2507, qwen3-coder:30b-1m (all Qwen3.5 A3B MoE lineage, confirmed 2026-08-13 at ctx=32768, genuine capability gap not a ctx-window artifact — coder fine-tunes inherit the base's gap). PASSES — qwen3.5:27b (dense, same generation as the A3B that fails — proves the gap is architectural not generational), all Qwen3.6-A3B variants (noctrex, unsloth, qwopus3.6, quest:35b), Gemma4 QAT (26b/31b), GLM4.7-flash. core/turret/combat PASS regardless — only step 3 (entities) discriminates.

**Node_paratrooper (L6-full) is config-sensitive to the GPU split, root cause confirmed — this is qwen3.8:27b's own investigation (CLOSED 2026-08-23) and the first-discovered instance of the broader cross-GPU floating-point sensitivity documented in Cross-Cutting Rules below.** Three GPU configs tested on the one irreplaceable original Q4_K_M file that first broke this wall (2026-08-15): single RTX 4090 **PASS** (45.5 tok/s, 103s, MD5-identical across repeats — genuine determinism); 2×24GB 3-GPU auto-dist (no explicit tensor_split) **PASS** (10.1 tok/s, 453s); 2×24GB explicit `tensor_split=1|1` (the config in `2x24gb.txt`) **reproducibly FAILS** (3 runs, 28.2-28.3 tok/s, TESTS_STILL_FAIL every time); 3×24GB explicit `tensor_split=1|1|1` **PASS** (9.6 tok/s, 474s, CONFIRMED 2026-08-16, one run, not re-verified for reproducibility). **Root cause, confirmed by diffing the generated `game.js` with `--keep-workdirs`**: lines 1-268 (constructor, spawning, input) are byte-identical between the single-GPU PASS and the 2-GPU FAIL; the first divergence is a naming choice at line 269 (loop variable `pr` vs `p`/`proj`) that cascades autoregressively and lands on wrong logic for the hardest test (33, freefall-lands-on-landed — the PASS version correctly checks horizontal distance + tracks `killedLanded`, the FAIL version checks full 2D distance with no kill tracking). **Isolating the trigger**: a degenerate `tensor_split=1|0` (100% on one GPU, through the multi-GPU code path) produces a BYTE-IDENTICAL output to true single-GPU — proving the divergence requires *actual* cross-device computation, not merely "using the tensor_split parameter". **Conclusion**: cross-GPU tensor-split causes a tiny floating-point reduction-order difference (summing partial activations across devices isn't bit-identical to single-device summation) that is usually invisible but can flip an extremely close top-1 greedy-decoding token choice, here at an early stylistic decision that cascades to broken logic later in the same generation — a known class of multi-GPU numerical non-determinism, not a capability regression. All other task groups (27/27: 19 coding + 4 web + 4 L6-stepped) are confirmed UNaffected by this at tensor_split=1\|1 — the effect is specific to node_paratrooper's long, complex from-scratch generation. Spot-checked 2 other models' documented paratrooper FAILs on a different GPU config (qwen3.6:27b, noctrex-qwen3.6:35b) — both FAIL on every config tested, confirming those are genuine large capability gaps, not qwen3.8:27b-style near-miss config sensitivity.
**File-specificity, investigation CLOSED 2026-08-23**: tested 6 independently-quantized Q4_K_M-tier-and-up builds of this same base model × 3 GPU configs. Only the ONE original file (now upstream-deleted and irreplaceable — do not delete the local copy, it was briefly, accidentally lost once already and recovered via pinned-revision + SHA256 verification) ever passes on both single-GPU AND 3-GPU. Every other build (unsloth Dynamic V3 at Q4_K_M/Q5_K_M/Q8_K_XL, unsloth's older-pipeline Q8_0, bartowski Q4_K_M) FAILS on every clean config tested. bartowski's Q5_K_M is the only other build with any clean PASS (single-GPU 5/5) but FAILS 5/5 at 3-GPU, so it does not share the original's split-independence. `python_hashmap` PASSES on every build regardless (f16 KV rule unaffected). **"First model to pass node_paratrooper" is a property of one specific GGUF file, not the Qwen3.8-27B/Gated-DeltaNet architecture — there is no "right precision" or "right quant house" fix.** Practical recommendation: use bartowski's Q5_K_M (`qwen3.8:27b-q5km`) single-GPU if you don't have the irreplaceable original; use the original if 3-GPU capacity is available. Full build-by-build detail in `models/candidates.txt` (`qwen3.8:27b-ud`, `qwen3.8:27b-bartowski`) and `memory/project_benchmark_findings.md`.

**Scout/engine-regression housekeeping notes**: `dotnet_sas` net8→net9 fix (2026-06-21) — both csproj files targeted `net8.0` but the host runs .NET 9.0.17; all prior dotnet_sas failures across every model predating this fix were false negatives (preflight.sh now requires .NET 9+; treat any older dotnet_sas failure as suspect). MoE weight quantization experiment (2026-06-22): qwen3.5:35b Q6_K vs Q4_K_M produced identical failures (hashmap+tokenizer) at 36% slower speed — Q4→Q6 weight precision changes nothing for MoE capability; do not repeat this experiment for other MoE models. Always include the full contents of relevant files in prompts to prevent hallucinated file structure.

**CPU-MoE paging (llama-server)**: MoE models slightly over VRAM capacity can run via mmap paging — flags `-ngl 999 --n-cpu-moe N --no-repack`, keeping the expert FFN tensors of the first N layers CPU-resident (mmap'd, page-cached) while attention stays on GPU. **Must omit `no_mmap` from the model config** (it forces full RAM residency and defeats paging); add `n_cpu_moe=N,no_repack` instead — both pass through the existing underscore→hyphen flag converter, no code changes needed. Speed rule of thumb on 86GB DDR5 (~90GB/s): ~53 tok/s for A3B active, ~10 tok/s for A15B. Best fit: a model ≤4GB over the VRAM limit, so a small N (4-8 layers) sheds just enough to leave throughput near GPU speeds — dense models gain nothing (every weight touched every token = disk thrash). **Calibration lesson (gpt-oss-120b Fable-5, 2026-08-12)**: an initial n_cpu_moe=8 estimate was 4× too low — with tensor_split=1\|1\|1 the KV cache is also split across GPUs, so even 51MiB of KV on GPU2 OOM'd up to n_cpu_moe=24; n_cpu_moe=30 (32% of layers) was the first working value. Rule: for a model 3GB over budget, expect to offload ~30% of MoE layers, not ~8%. (Fable-5's own benchmark result is in the table above — rejected, no capability improvement over the base model.)

#### Cross-Cutting Rules & Precision Canaries

- **`python_hashmap` is a precision canary**: this L5 task is acutely sensitive to KV cache and
  quantization precision. With q8_0 KV or GPTQ INT4 (C4 calibration), models omit `_EMPTY = None`
  from the module-level definitions while correctly implementing the tombstone algorithm — a single
  wrong token at a precision boundary. With f16 KV (llama-server) or ollama's internal format,
  the same model passes cleanly. Use `cache_type_k=f16,cache_type_v=f16` for any 27B dense model
  whose python_hashmap fails with q8_0 KV. Do not change the task stub to paper over this.
  This precision sensitivity is specific to the qwen3.6:27b and qwen3.8:27b architectures (NOT all 27B models):
  qwen3.5:27b passes python_hashmap cleanly with q8_0 KV (confirmed 2026-06-27). qwen3.8:27b (DeltaNet hybrid)
  requires f16 KV for the same reason — confirmed 2026-08-15. Dense 32B Q4_K_M with q8_0 KV passes cleanly
  (qwen2.5-coder:32b-q4 confirmed 2026-06-18).
  Rule: use f16 KV for qwen3.6:27b and qwen3.8:27b; do not apply to other 27B models. bf16 KV has
  wider dynamic range at the same memory cost but has not been tested here — f16 has been stable and
  sufficient. Only worth trying if a model fails with f16 KV in an unexpected way. MoE models:
  Q4_K_M vs Q6_K confirmed identical scores for qwen3.5:35b (2026-06-22) — MoE weight
  quantization does not affect task outcomes; do not use higher MoE quant to fix failures.
  Also a capability discriminator: some models fail due to wrong tombstone logic regardless of
  quantization (noctrex-qwen3-coder:30b TESTS_STILL_FAIL, qwen2.5-r1:32b TESTS_STILL_FAIL,
  glm4.7-flash TESTS_STILL_FAIL, deepseek-r1:32b TESTS_STILL_FAIL, qwen3-30b:2507
  TESTS_STILL_FAIL, qwen3-coder:30b-mxfp4 TESTS_STILL_FAIL, glm4-tulu:32b TESTS_STILL_FAIL,
  qwen3-48b:a4b TESTS_STILL_FAIL, huihui-60b TESTS_STILL_FAIL,
  quest:35b TESTS_STILL_FAIL with llama-server 10094 f16 KV (was PASS with ollama 2026-06-24 — llama-server 10094 kq-mask regression specific to this model; entities PASS still confirms Qwen3.6 base; ⚠ UPDATE 2026-09-26 — on the current pinned 67a17c17c binary this task's result is itself GPU-split-dependent for quest:35b: 3/3 PASS single-GPU, 3/3 FAIL at 2×24 GB tensor_split=1|1, see the cross-GPU sensitivity paragraph below — treat any single-config result for this model+task as provisional),
  north-mini-code PASS, gemma4:26b PASS, gemma4:31b-qat PASS, qwen3.5-122b:a10b PASS), and thinking models exhaust their
  budget in reasoning before emitting code (mellum2:12b-thinking, qwq:32b, gpt-oss:20b on this task).
  Note: glm4-tulu:32b (dense 32B) fails despite being larger than glm4.7-flash (MoE 16 GB) which
  also fails — dense scale does not fix this gap for the GLM architecture. Gemma4 A4B (MXFP4 MOE)
  passes at 15.4 GB (confirmed 2026-07-22 at f16 KV). Gemma4 dense 31B QAT also PASS (confirmed
  2026-07-24 at f16 KV) — dense Gemma 4 architecture preserves L5 precision at Q4_0.
  qwen3.5-122b:a10b PASS (confirmed 2026-08-13, q8_0 KV) — A10B active-param tier clears the ceiling
  that blocks all A3B models. gpt-oss:120b also passes (thinking model, q8_0 KV).

- **Cross-GPU floating-point sensitivity is a general phenomenon, not a `node_paratrooper`/
  `ornith:1.0-35b` quirk — CONFIRMED 2026-09-26 via a targeted sweep.** Background: `node_paratrooper`
  had shown a reproducible single-GPU-PASS→multi-GPU-FAIL flip across 3 models (`qwen3.8:27b`,
  `qwen3.8-flash-next`, `ornith:1.0-35b`), and `ornith:1.0-35b`'s `python_hashmap` had just shown the
  *opposite* direction (single-GPU-FAIL→2-GPU-PASS) — raising the question of whether that was a
  fluke. Designed a sweep: picked 3 model+task pairs already known to be borderline for *other*
  reasons (documented binary-version-induced flips, unrelated to GPU topology) — `quest:35b` ×
  `python_hashmap`, `glm4.7-flash` × `python_config_loader`, `noctrex-qwen3.6:35b` ×
  `csv_nordic_property` — and ran each at both single-GPU and 2×24 GB `tensor_split=1|1`, 3×
  repeat-verified wherever a disagreement appeared. **Result: 2 of 3 pairs showed a genuine,
  fully-reproducible flip — one in each direction.** `quest:35b`/`python_hashmap`: 3/3 PASS
  single-GPU, 3/3 FAIL 2×24 GB (hurts, matching `node_paratrooper`'s usual pattern).
  `noctrex-qwen3.6:35b`/`csv_nordic_property`: 3/3 FAIL single-GPU, 3/3 PASS 2×24 GB (helps,
  matching `ornith:1.0-35b`'s pattern) — a **second** model+task pair in the helping direction.
  `glm4.7-flash`/`python_config_loader` showed no flip (FAIL on both configs) — not every
  borderline task is GPU-split-sensitive. **A 2/3 hit rate on a 3-pair sample pre-selected for
  borderline status is strong evidence this is a real, broad pattern**, not a two-off coincidence:
  cross-GPU floating-point reduction-order non-determinism at greedy decoding can flip *any*
  sufficiently close-call task result, in either direction, on any model, once real computation is
  split across ≥2 physical GPUs. Direction is not a property of the task or the model — the same
  task (`python_hashmap`) flips in opposite directions on different models (hurts `quest:35b`,
  helps `ornith:1.0-35b`), consistent with each case being its own coincidence of which specific
  token choice sits closest to the decision boundary for that exact model. **Practical
  implication: any single-GPU-only (or any single-config-only) benchmark result for a model that
  has EVER shown binary-version or precision sensitivity on a given task should be treated as
  provisional until verified at the GPU split it will actually be deployed on** — this extends well
  beyond `node_paratrooper`. Zero hwmonitor CRIT throughout.
  **Round 2 (5 more pairs — 3 borderline + 2 stable controls) CONFIRMED 2026-09-26: ZERO flips
  (0/5)**, a much steadier picture than round 1's 2/3. Tested: `quest:35b`×`python_multifile_rename`
  (FAIL/FAIL, stable), `qwen3.6:35b-A3B` unsloth × `csv_nordic_property` (FAIL/FAIL, stable —
  **notably, `noctrex-qwen3.6:35b`'s own flip on this exact task does NOT generalize to this other
  Qwen3.6-A3B build**, confirming the boundary-proneness is file-specific, not architecture-wide),
  `qwen3.8-27b-gsqrco-iq3xxs`×`python_hashmap` (PASS/PASS, stable), plus two controls anchored on
  `python_hashmap`: `qwen2.5-coder:32b-q4` (stable PASS, as predicted) and `glm4.7-flash` (stable
  FAIL, as predicted). **Combined hit rate across both rounds: 2 flips out of 8 pre-selected
  borderline pairs (25%)** — still clearly better than the stable controls' 0/2, so "pre-select
  for borderline history" remains a real, useful heuristic, just at a more modest hit rate than
  round 1's small sample suggested. Diminishing returns on further rounds unless new candidates
  surface naturally.
  **Round 3 (2026-10-04) — new dimension, not new pairs: does the flip hold at a 3-way GPU
  split, or is it 2-way-specific?** No new borderline candidates had surfaced since round 2, so
  rather than a fresh blind search, extended the two already-confirmed round-1 flips
  (`quest:35b`×`python_hashmap`, hurts; `noctrex-qwen3.6:35b`×`csv_nordic_property`, helps) to
  explicit 3×24 GB `tensor_split=1|1|1` — a split neither round 1 nor round 2 tested. **Result:
  both flips hold at 3-way exactly as at 2-way, 3/3 each** — `quest:35b`/`python_hashmap` FAILS
  at 3-way (matching 2-way FAIL, not the single-GPU PASS); `noctrex-qwen3.6:35b`/
  `csv_nordic_property` PASSES at 3-way (matching 2-way PASS, not the single-GPU FAIL). Neither
  pair shows a THIRD distinct behavior at 3-way — once cross-GPU computation is involved at all
  (2-way or 3-way), the result is stable in whichever direction that specific model+task pair
  already showed at 2-way; it's "single-GPU vs. any-multi-GPU" that matters for these two pairs,
  not the exact split arity. This contrasts with `node_paratrooper`'s own cross-GPU history
  (qwen3.8:27b: 2-way FAILs, 3-way PASSES — a genuine 3-way-specific difference) — confirming
  split-arity sensitivity is itself per-model-per-task, not a fixed rule. hwmonitor: zero
  WARN/CRIT across all 6 runs (max 40-59°C). Round 3 complete; no further rounds planned unless
  new candidates surface.
  **`ornith:1.0-35b`'s `csv_nordic_property` single-GPU anomaly: CLOSED 2026-09-26.** Replayed the
  exact original spot-check 4-task prefix (`python_safe_div → node_slugify → python_lru_cache →
  csv_nordic_property`, same server session, single-GPU) 3 times — PASSED 3/3, ruling out
  session/request-history state as the explanation (GPU-split sensitivity was already ruled out
  earlier). The task has now passed 9/9 times across every condition tested since the one original
  spot-check FAIL. No reproducible trigger found; not investigated further.
  Full result detail: `next-runs.md`'s 2026-09-26 sweep entries; `memory/project_benchmark_findings.md`.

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
                    (2026-10-26, tests/test_lanes_window.py)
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

**Since 2026-12-08 the rig's lane is Qwen4-35B-A3B on Strata (v0.2.29 since 2026-12-10, t133), GPU0 only** (llm-service-provider profile `rig-qwen4`, selected by
its gitignored `config/profile`; 4 slots × 256k since 2026-12-13 (was 64k; KV past 32k per slot in ~10 GB pinned RAM), int8 KV, reasoning off unless asked; `qwen4-lane-plan.md`, `qwen4-capabilities.md`).
**GPU1 and GPU2 (the 3090s) are free while it serves:** a single-GPU benchmark there (`--single-gpu 1` / `2`, or a Strata config with
`gpu: [1]`) needs no lane window; anything on GPU0 or across GPUs still goes through `./lanes-window.sh`. **The lane must stay up
for the allies' work (user, 2026-12-08).** "Quiet" for a 3090-only queue means nothing besides the lane: the lane's Strata alone keeps
the 1-min load ~5.5 (~3.5 cores while serving), so gate on load < 8 and GPU1+GPU2 free, not load < 4. **RAM is the real limit (outage 2026-12-11): at most one
model server loading at a time beside the lane, ~25 GB RAM kept free** (the lane ~30 GB; a Strata reload needs headroom). Rollback to gpt-oss:120b on all three GPUs: empty `config/profile`, `bin/llmctl restart all`.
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
  for multi-GPU runs; (3) set `BENCH_BACKEND=llama-server` — Ollama now starts with Windows and otherwise answers the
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

#### Model & Task Insights (accumulated findings)

- **Dense vs MoE on multi-step data tasks**: dense 27B consistently beats MoE 35B on
  `csv_nordic_property` and `node_csv_parser` — confirmed across two Qwen generations:
  - qwen3.5:27b (dense) PASS; qwen3.5:35b-A3B (MoE) FAIL csv_nordic
  - qwen3.6:27b (dense) PASS both; qwen3.6:35b-A3B (MoE) FAIL both
  Likely cause: MoE expert routing breaks multi-step analytical reasoning where context
  must be carried across sub-steps. Dense attention is more coherent here.
  Do NOT conclude a dense model is "better overall" — MoE is faster and often stronger
  on single-step coding tasks.

- **GGUF Q4_K_M on llama-server beats GPTQ INT4 on vLLM for 27B dense models**:
  qwen3.6:27b: bartowski GGUF → 19/19 @ 36 tok/s; AxisQuant GPTQ INT4 → 18/19 @ 23 tok/s.
  C4-calibrated GPTQ loses on both quality AND speed for this size class. The f16 KV
  requirement (see python_hashmap precision canary) applies to GGUF; GPTQ lands on the
  wrong side of the same precision boundary. When choosing between GPTQ and GGUF for a
  new 27B model, default to bartowski GGUF Q4_K_M on llama-server.

- **gpt-oss:20b non-determinism**: results vary 22–26/33 between identical compare.sh runs
  due to variable verbose reasoning length at temperature=0. Not a reliable benchmark
  subject. Known stable failure: context_64k retrieval bug (retrieves RC-5000 instead of
  correct value). Consider separating it from the canonical comparison set.

- **L6 from-scratch ceiling is 39/40**: test 33 (freefall crush on landing) has never been
  passed by any model. **Stub investigated 2026-05-29 — spec is NOT the problem.** The rule
  is explicit at `game.js` lines 45–46: "A freefall paratrooper landing on a landed paratrooper
  kills the landed one and decrements the appropriate landedLeft/landedRight counter."
  The test setup is unambiguous (same x=80, freefallRate=200, groundY=190 → lands in one tick).
  Root cause: models implement the standard landing routine (state→'landed', increment counter)
  but miss the secondary crush check in the same tick: scan landed paratroopers for proximity,
  kill the colliding one, decrement its counter. This is a **multi-effect landing event** —
  capability gap, not a spec gap. Do not change the test or the stub.

- **MTP spec decoding breaks benchmarks**: `--spec-type draft-mtp` (carnice, noctrex MTP
  variants) harms temp=0 determinism — confirmed regression on python_hashmap. Never add
  spec flags to benchmark runs. MTP layers in a GGUF (e.g. bartowski qwen3.6:27b b9180+)
  are harmless when spec flags are absent — the head loads but does not speculate.

- **noctrex MXFP4 is architecture-selective** (finding 2026-06-02): MXFP4 only improves results
  when the base quant has meaningful failures to fix. `noctrex-qwen3.6:35b` MXFP4 unlocked
  csv_nordic + node_csv_parser + L6 step 3 (25/29→31/33) because standard Q4_K_M failed those.
  `noctrex-qwen3-coder:30b` MXFP4 scored **29/33** (worse than qwen3-coder:30b-1m Q4_K_M 30/33)
  because the 1M variant already handles those tasks — nothing to unlock. Additionally,
  python_hashmap is **inconsistent**: passes in coding-only run but fails in full run — MXFP4
  precision for this architecture is right at the boundary, not reliably above it. Do not
  assume noctrex MXFP4 is a universal upgrade; check whether the base quant actually fails the
  precision-sensitive tasks first.

- **New model candidates (scout 2026-05-27 / 2026-06-02)**:
  - `Qwen3-Coder-Next` (Qwen/Qwen3-Coder-Next-GGUF) — BENCHMARKED 2026-05-28: **19/19 PERFECT**
    at 16.6 tok/s. ACTUAL SIZE: ~46 GB (4 shards: 15+14+14+3.3 GB) — ~72B dense; the "14.5 GB"
    estimate was shard 1 only. RAM-bound on 24 GB (52% VRAM). Not replacing qwen3-coder:30b-1m
    (9× faster at 150 tok/s). HIGH VALUE for dual-GPU: fully resident on 48 GB → ~35-40 tok/s.
    Added to default.vllm dual-GPU queue (commented).
    ⚠ HF repo (Qwen/Qwen3-Coder-Next-GGUF) GONE per 2026-06-02 scout — may have been renamed.
  - `gemma-4-31B` (unsloth/gemma-4-31B-it-GGUF, ~17.1 GB Q4_K_M) — BENCHMARKED 2026-05-28:
    **18/19**, 34.6 tok/s. FAILS node_csv_parser (ESM syntax: `export function` in CJS context —
    model output format bias, not capability gap). PASSES csv_nordic_property — confirms
    dense-beats-MoE pattern in Gemma 4 generation (gemma4:26b MoE fails csv_nordic at 110 tok/s).
    Peak skill L5 (passes dijkstra + hashmap); Skill L2 due to node_csv_parser L3 wall.
    Not added to default.txt (18/19 at ~35 tok/s doesn't displace any current model).
    ⚠ HF repo (unsloth/gemma-4-31B-it-GGUF) GONE per 2026-06-02 scout — file on disk.
  - `noctrex-qwen3-coder:30b` (noctrex/Qwen3-Coder-30B-A3B-Instruct-MXFP4_MOE-GGUF, 15.9 GB)
    — BENCHMARKED 2026-06-02: **29/33**, 58.9 tok/s avg, Skill L4. See MXFP4 note above.
    Not added to default.txt.
  - `Qwen3-Coder-480B-A35B` — 480B MoE, ~35B active, 36.6 GB Q4_K_M (lmstudio). Added to
    default.vllm dual-GPU queue (commented). Needs MoE GGUF fix first.
  - Devstral-Small-2507/2505 — OLDER versions (July/May 2025); current is 2512. Skip.
  - Devstral-2-123B (46.5 GB) — needs dual GPU; note for when hardware arrives.
  - Qwen3.6-27B-MTP (unsloth) — skip; MTP harms determinism (same as carnice pattern).
  - ⚠ Several unsloth gemma repos GONE per 2026-06-02 scout: unsloth/gemma-4-26B-A4B-it-GGUF
    (active default.txt entry — file must be on disk) and unsloth/Qwen3.6-35B-A3B-GGUF
    (experimental only). All flagged with comments in model config files.

- **New model candidates (scout 2026-06-07)**:
  - `qwen3-coder:30b-480d` (mradermacher i1 Q4_K_M, 480B distill) — BENCHMARKED 2026-06-07:
    **29/33**, 51.5 tok/s, Skill L4. python_hashmap FAILS in full run (passes in coding-only run).
    mradermacher i1 imatrix has the same precision boundary failure as noctrex MXFP4 at 30B A3B.
    NOT added to default.txt. Pattern confirmed: for 30B A3B, only unsloth standard Q4_K_M
    reliably passes python_hashmap in full-run context.
  - `mellum2:12b` (JetBrains, MXFP4_MOE, 6.5 GB) — BENCHMARKED 2026-06-07: **23/33**,
    144.5 tok/s avg, Skill \<L1, Peak L4. Architecture 'mellum' requires llama.cpp ≥ commit
    4fb16eccc (PR #23966, "model: add Mellum architecture"). python_hashmap PASSES — MXFP4
    precision holds at 12B A2.5B (unlike 30B A3B where it fails). Failures: csv_nordic_property,
    node_csv_parser (MoE data ceiling), context_64k TESTS_STILL_FAIL (hard retrieval limit),
    context_128k NO_BLOCKS, multihop both FAIL (12B cannot do 2-hop retrieval at 30k+ context).
    Ties qwen2.5-coder:14b at 23/33 but at 2.1× the speed. NOT added to default.txt.
  - `mellum2:12b-think` (JetBrains thinking variant, 7.0 GB) — BENCHMARKED 2026-06-08:
    **21/33**, 143.5 tok/s. Worse than instruct: thinking regressions (-6) outweigh gains (+4).
    Gains: node_csv_parser, node_para_combat, multihop_forward, multihop_reverse.
    Regressions: node_slugify, python_multifile_rename, node_memoize_bug, node_debounce,
    python_dijkstra, python_hashmap (reasoning tokens exhaust budget before _EMPTY = None).
    Instruct is the better general-purpose variant; thinking only useful if multihop is priority.
  - ⚠ Additional GONE repos per 2026-06-07 scout: noctrex/Qwen3.6-35B-A3B-MTP-MXFP4_MOE-GGUF
    (default.txt entry) and unsloth/Qwen3-Coder-30B-A3B-Instruct-1M-GGUF (default.txt entry).
    Both files must be on disk. All four default.txt GONE entries flagged with ⚠ comments.
#### Extended Model Investigations (qwen3.8-flash-next rebuild history, forks, tiel-coder)

  - **qwen3.8-flash-next** (Qwen's Qwen4-preview architecture, official release 2026-08-26,
    ~106 GB unsloth UD-Q4_K_XL, 4-part): new architecture entirely — Gated DeltaNet + Qwen Sparse
    Attention (QSA) hybrid, Gated Residual, N-gram Embedding (125B main + 51B n-gram embedding +
    4B MTP, 6B activated/token). **Requires a separate llama-server build** — mainline llama.cpp
    (the binary this repo normally uses) does NOT support this architecture; built from
    `unslothai/llama.cpp` @ branch `qwen4exp/qwen3.8-flash-next` (commit `eaf9376`, `0.3.0-dev`)
    at `~/GIT/llama.cpp-qwen4exp`, invoked via `LLAMA_SERVER_BIN=~/GIT/llama.cpp-qwen4exp/build/bin/llama-server`
    (bench.py already honors this env var — no code change needed for that part).
    **Launch config gotcha**: use `--fit on --fit-target 4096` ONLY — both `--n-gpu-layers` and
    `--tensor-split` conflict with `--fit`'s own auto-placement and cause it to abort fitting,
    falling back to a naive single-GPU placement that OOMs. `--fit` correctly auto-distributes
    across all 3 GPUs on its own once those two flags are removed (confirmed 2026-08-28).
    **10-task spot check CONFIRMED 2026-08-29: 9/10 PASS**, but only once given adequate time —
    default per-task timeouts (300-600s) are far too short for this model's default
    `reasoning_effort=xhigh` at its steady-state ~4-7 tok/s on this hardware. First pass at
    default timeouts showed 5 tasks FAIL(TOOL_ERROR) at exactly 0.0 tok/s landing right on the
    timeout boundary — root cause confirmed by reading `llama_server_client.py`: the harness
    sends non-streaming requests (`"stream": false`), so a slow-but-working response is
    indistinguishable from a hang. Retested all 5 at `model_timeout=2400` — all passed, several
    within even the old default, confirming genuine speed/timeout issue, not capability. Only
    real failure: `node_csv_parser` (NO_BLOCKS, format compliance). Includes a `python_hashmap`
    (L5 precision canary) PASS and a `node_paratrooper` (L6-full) PASS — the latter NOT
    independently re-verified given how often single passes on that exact task have failed
    repeat verification this cycle (see qwen3.8:27b/ornith:1.5-35b entries) — treat as promising,
    not confirmed.
    **OPTIMIZATION CONFIRMED 2026-08-29**: `reasoning_effort` wiring was skipped — response
    metrics showed gen_tok counts matching direct task output sizes exactly, i.e. no visible
    reasoning overhead at default settings, so effort-level tuning wasn't expected to help. The
    real finding: `gpu_snapshots` showed only ~60/72 GB VRAM used after load (13.7 GB idle
    despite `fit_target=4096`) and 93% GPU util / 12% mem-bandwidth util during generation — a
    compute-bound signature pointing at unoptimized/early CUDA kernels for the new architecture's
    novel components (QSA indexer, N-gram embedding gather, Gated Residual) in this 2-day-old
    branch, not a placement issue. Tested `fit_target=512` + `batch_size=1024`/`ubatch_size=512`
    (the field report's own values) together: 6-14x speedup on short generations (<100 tokens,
    dominated by fixed per-request overhead) shrinking to a modest 1.2-1.8x on medium/long
    generations, collapsing to noise-level (~1.2x, decode speed literally unchanged at 4.1 tok/s)
    on the single longest task (`node_paratrooper`). Confirms the config change cuts fixed
    overhead, not the actual sustained decode ceiling — a likely kernel-level limit not reachable
    by further flag tuning. Capability held at 9/10 either way. **Promoted this config to primary**
    — strictly faster, zero downside. Further gains likely need upstream kernel work, not more
    config sweeping. Full per-task before/after numbers in `models/candidates.txt`.
    **Unplanned incident**: an unexplained hard PC crash occurred during this sweep (see
    `hw-upgrade-july-2026.md`) — not confirmed caused by this testing, but prompted tightening
    GPU power limits (300/280/280W → 260/240/240W) and adding an automatic pre-flight power-limit
    check to `run.sh` for any 3+ GPU run (see Repository Layout below). All testing after that
    point re-enabled `hwmonitor` and completed cleanly (max 66°C, zero WARN/CRIT).
    **MAINLINE BINARY UPDATE 2026-08-29**: mainline `ggml-org/llama.cpp` merged native qwen4exp
    support (PR #27742) plus the exact graph-split optimization this model needed (PR #27880) and
    several other qwen4exp-specific fixes — the separate unsloth fork is no longer strictly
    required. CONFIRMED performance comparison (fork v2 vs mainline commit c841aeeb8, same
    config, same tasks): NOT a clear speedup, mixed result (one task comparable, one identical,
    one notably slower on mainline) — the graph-split fix likely targets the same fixed-overhead
    class our `fit_target`/batch tuning already captured. **Recommend switching to mainline
    anyway** (`LLAMA_SERVER_BIN=~/GIT/llama.cpp/build/bin/llama-server`, the repo's normal binary
    location) — not for speed, but because it's actively maintained going forward versus a frozen
    fork commit. Fork remains a documented fallback. Full comparison in `models/candidates.txt`.
    **REBUILD CONFIRMED 2026-09-03** at commit `67a17c17c` (~1 month of accumulated qwen4exp
    fixes since `c841aeeb8`, including `b356fa262` — a kv-cells lookup optimization whose own
    commit message reports +4.9% tg measured directly on Qwen3.8-Flash-Next UD-Q4_K_XL — and a
    model-agnostic CUDA MoE fusion). Re-ran the same 3-task comparison: **real, large speedup** —
    `python_hashmap` 6.1→23.0 tok/s (~3.7x), `python_expr_eval` 4.1-6.2→23.2 tok/s (~4-5.7x).
    `python_safe_div` went ~27-32→~19-24 tok/s (~25-30% slower, verified across 6 repeat runs —
    real, not noise). Pattern: all three tasks now converge to roughly the same ~19-23 tok/s
    sustained rate, where before they were wildly split — consistent with the accumulated fixes
    genuinely repairing the per-token decode degradation the earlier optimization sweep diagnosed.
    Net effect for real coding work (hundreds-to-thousands of tokens, not tens): strongly
    positive. **Current recommendation (SUPERSEDED BELOW): rebuild mainline periodically** — this
    architecture is under active upstream development and these gains came from ~1 month of
    accumulated commits. Full detail in `next-runs.md` and `models/candidates.txt`.
    **⚠ REGRESSION CONFIRMED 2026-09-04** at commit `49c0dc82b` (82 commits past `67a17c17c`) —
    rebuilt specifically to test a new multi-GPU CUDA-graph lever (`0ba6499c3`, gated behind
    build flag `-DGGML_CUDA_GRAPHS=ON`, added to `llamacpp/build-llama.sh`, plus runtime env var
    `GGML_CUDA_GRAPH_OPT=1`). Result: **not a win, a clear regression on both counts**.
    `node_paratrooper`: ~22-24 tok/s (67a17c17c) → 13.8 tok/s (49c0dc82b, no graphopt) → 11.3
    tok/s (WITH `GGML_CUDA_GRAPH_OPT=1` — the new lever makes it worse, not better, for this
    3-GPU `--fit` topology). Capability held: PASS both runs (8/8 total confirmed passes for
    this model). `python_hashmap` 23.0→10.3 tok/s (-55%), `python_expr_eval` 23.2→16.9 tok/s
    (-27%), `python_safe_div` ~19-24→31.4 tok/s (the one task that got faster) — same
    short-task-up/long-task-down split as the 67a17c17c improvement, but inverted. Not bisected.
    **"Rebuild periodically" is NOT a one-way ratchet — verify the 3-task speed comparison after
    every rebuild before switching. Current recommendation: pin to commit `67a17c17c` for
    production use of this model; do not enable `GGML_CUDA_GRAPH_OPT=1` for it.** Full detail in
    `next-runs.md` and `models/candidates.txt`.
    **⚠ SECOND, WORSE REGRESSION CONFIRMED 2026-09-25** at commit `d81aef199` (395 commits past
    `67a17c17c`, current `origin/master` as of that date). Rebuilt as part of a routine "verify
    before trusting" check, not chasing a specific lever this time. `python_hashmap`:
    23.0 → **4.4 tok/s (-81%)**. `python_expr_eval`: 23.2 → **4.8 tok/s (-79%)**. `python_safe_div`:
    ~19-24 → 15.5 tok/s (roughly in range, the short task again least affected — same pattern as
    both prior rebuilds). Capability held (all 3 still PASS). This is a substantially worse
    regression than the 2026-09-04 one (-55%/-27%) on the same two tasks — whatever degraded the
    per-token decode rate for this architecture has gotten worse over these 395 commits, not
    better, not bisected. **The pin to `67a17c17c` is reaffirmed, more strongly than before** —
    two independent later commits, 82 and 395 commits out respectively, have both regressed this
    model, zero rebuilds since the pin have improved on it. Rebuilt back to `67a17c17c` afterward
    to restore the correct production binary on this rig (do not leave `origin/master` checked
    out for this model's use). A same-day spot check of `gemma4:26b-qat` on the regressed
    `d81aef199` build also showed a real, if smaller, slowdown (~110 vs the documented ~129 tok/s
    baseline) despite a commit in that range (`c350a40bb`) specifically targeting that model's
    flash-attention shape — possibly a broader regression in this commit range, not isolated to
    qwen4exp, though only one data point so far outside the qwen3.8-flash-next 3-task comparison.
    **⚠ THIRD REGRESSION CONFIRMED 2026-10-03** at commit `bed0a8566` (608 commits past the pin).
    Unlike the first two attempts, this one was NOT a routine check — a specific cluster of
    qwen4exp commits landed since the pin that looked genuinely promising: MTP support
    (`c061df198`), a re-enabled `-sm tensor` true-tensor-split mode (`10f340d1a`, previously
    crashing for this architecture per `#27941`), and the long-flagged GDN L2-norm correctness
    fix (`5fdfa6282`, known since 2026-09-07). Rebuilt, then ran the fullest verification yet: the
    3-task speed check, 3× `node_paratrooper` for determinism, and — for the first time ever on
    this rig — the full 3×24GB context group. **Speed: python_hashmap 23.0→8.16 tok/s (−64.5%),
    python_expr_eval 23.2→6.38 tok/s (−72.5%), python_safe_div ~19-24→30.47 tok/s (faster, the
    short task is spared again — third rebuild in a row showing this exact pattern).**
    **Capability: node_paratrooper FAILS 3/3, deterministically** — `eval_count=5311` identical on
    every run, ruling out flakiness; this is worse than either prior regression, which both held
    PASS while only losing speed. First time a rebuild for this model has cost an actual confirmed
    capability, not just throughput. **New data point from the same session: the 3×24GB context
    group, run for the first time ever, PASSED all 6 tiers including context_256k (8.13 tok/s)**
    — a real answer to the "can this model exceed gpt-oss:120b's hard 131072 ceiling" question,
    and the answer is yes — but this was measured on the regressed binary's degraded decode path,
    so the capability (reaches 256k) is trustworthy while the speed number is not; re-run on
    67a17c17c for a representative number before citing it anywhere. `context_64k` TOOL_ERROR'd on
    the first attempt (timeout, consistent with the slowdown) but PASSED on an immediate retry at
    4.7 tok/s — not evidence of flakiness beyond the timeout margin being too tight for this
    binary's speed. **Reverted back to the `67a17c17c` pin the same day.** Tally: three independent
    later commits (82, 395, and 608 commits past the pin respectively) have now regressed this
    model; zero rebuilds since the original pin have improved it, and this is the first to cost a
    capability outright. The pin stands, more firmly than ever — do not attempt another rebuild of
    this model without a specific, strong reason, and always run the full 3-part verification (not
    just the 3-task speed check) before trusting any future rebuild.
    **TRACK C — SPEED REGRESSION BISECTED, CONFIRMED 2026-10-03.** The qwen4exp-heavy commit
    cluster found 2026-10-02 looked promising enough to justify root-causing the speed regression
    rather than just re-pinning again. Observation that shaped the approach: the 3 regressions
    looked like TWO separate bugs, not one — the speed drop was already present at `49c0dc82b`
    (close to the pin) and stayed present at `bed0a8566` (far from the pin), while the
    `node_paratrooper` capability loss was absent at `d81aef199` (between the two) and only
    appeared at `bed0a8566` — so bisected each separately rather than the full 608-commit span.
    **Phase 1 (speed regression, `67a17c17c` good → `49c0dc82b` bad): bisected to completion in 5
    rebuild+test cycles** (`git bisect`, 3-task speed check per step — every single step came back
    bad, meaning the regression sits almost immediately after the pin, not spread through the
    range; confirmed via `git rev-list --count` that `49c0dc82b` is actually only 35 commits past
    the pin in the real commit graph, not the "82" figure used elsewhere, which was computed some
    other way). **Culprit: commit `c61b98b875` ("model: add NVIDIA Nemotron-3-Puzzle-75B-A9B
    (NemotronHPuzzle) support", #25444, 2026-09-03).** This PR added per-layer MoE expert-count
    support (`n_ff_exp(il)`/`n_expert_used(il)` accessors) for Nemotron-3-Puzzle's heterogeneous
    per-layer expert routing. The change that hits every MoE architecture, confirmed by direct
    diff inspection of `src/llama-graph.cpp`'s `build_moe_ffn` (the per-decode-step expert-
    aggregation loop every MoE model runs): `hparams.n_expert_used` (a plain scalar field read)
    became `hparams.n_expert_used(il)` (a function-call accessor), plus the same change in
    `llm_graph_context`'s constructor (`n_expert_used(cparams.warmup ? hparams.n_expert :
    hparams.n_expert_used())`). For qwen4exp (uniform expert count, no actual per-layer variation
    needed) this is value-equivalent but demonstrably not performance-equivalent — qwen4exp.cpp's
    own diff only touches load-time `n_ff_exp` reads (once per model load, not the issue); the real
    cost is the shared `build_moe_ffn` hot path every decode step runs through. **Root cause
    located, not fully explained**: why a function-call/array-indexing change costs 3-4× decode
    throughput (vs. a scalar field read) would need actual GGML-graph profiling, which a bisection
    can't establish on its own — reporting the confirmed commit and mechanism location, not an
    overclaimed full performance diagnosis. **Phase 2 (capability regression, `d81aef199` good →
    `bed0a8566` bad, ~213-commit range) was NOT attempted** — Phase 1 alone took ~4 hours of real
    wall-clock (5 rebuild+test cycles); Phase 2's test (`node_paratrooper` itself, ~20-25 min/step
    given the regressed decode speed in that range) is comparably expensive, and stopping after a
    clean Phase 1 result was the right call rather than pushing into an equally costly second
    investigation without a fresh decision to do so. hwmonitor: no WARN/CRIT across all 5 steps
    (max 44-64°C). Repo and binary verified restored to the `67a17c17c` pin afterward (build 364).
    **Practical implication: this is confirmed to be ONE bug causing the speed drop in all three
    rebuild attempts, not three unrelated regressions** — but it does not explain the separate,
    later-introduced `node_paratrooper` capability loss, which remains unexplained pending a
    possible future Phase 2. Full bisection trail (every commit tested, its classification, and
    the position-halving verification) in `next-runs.md`.
    **ATTEMPTED FIX, 2026-10-03/04 — CLOSED without success: "pin stands, root cause narrowed
    but not found."** User requested checking whether any of llama.cpp's then-861 remote branches
    already fixed this — none did; the only commit that has ever touched the regressed code
    (`n_expert_used_il` in `build_moe_ffn`) is the culprit itself. Branched `fix/qwen4exp-moe-perf`
    off `origin/master` @ `836d5717` to attempt an actual fix rather than just re-pinning.
    **A straight `git revert c61b98b875` conflicts in 6 files** (`llama-hparams.cpp/.h`,
    `llama-model-loader.cpp`, `llama-model.cpp`, `models/bailingmoe3.cpp`, `models/nemotron-h.cpp`)
    — too many newer architectures (qwen3next, qwen35moe, cohere2moe, deepseek2ocr, exaone-moe,
    kimi-linear, laguna, llama4, mellum, mimo2, minimax-m2/m3, openai-moe, step35) were migrated
    onto the per-layer array infrastructure this commit introduced; a full revert would break all
    of them. **Not viable.**
    Pursued a narrow, targeted fix instead: patched the two `build_moe_ffn`/`llm_graph_context`
    call sites to read `hparams.n_expert_used_arr[il]` directly instead of calling
    `hparams.n_expert_used(il)` (the out-of-line accessor), on the theory that a cross-translation-
    -unit function call was the cost. **Built and tested — DID NOT HELP**: python_hashmap 6.22
    tok/s, python_expr_eval 4.95 tok/s (no better than, arguably slightly worse than, the
    already-regressed `bed0a8566` baseline of 8.16/6.38). Hypothesis empirically disproven.
    **Systematic file-by-file isolation of the remaining 56-file commit, by source analysis
    (not blind rebuilds) given the first empirical test's cost:**
    - `llama-model.cpp` (51 lines, the largest remaining change) — every hunk is either load-time-
      only (`load_hparams`/`load_tensors`/`print_info`, run once at model load) or inside
      `llama_meta_device_get_split_state` (the `LLAMA_SPLIT_MODE_TENSOR`/meta-device callback) —
      confirmed **structurally unreachable** for this model: `common/fit.cpp` throws if
      `split_mode == LLAMA_SPLIT_MODE_TENSOR`, and qwen3.8-flash-next always runs via `--fit`.
      Ruled out without a rebuild.
    - `llama-model-loader.cpp`, `llama-model-saver.cpp` — a one-time backend-buffer-type
      capability probe at load, and model-export/save code (never runs during serving),
      respectively. Ruled out without a rebuild.
    - `models/nemotron-h.cpp`, `models/bailingmoe3.cpp` — different architectures entirely, not
      in qwen4exp's dispatch path.
    - `llama-hparams.h`/`.cpp` (the struct + accessor definitions) — **measured the actual struct
      growth precisely** (compiled a standalone `sizeof()` probe against both the pin's and
      current master's header): `llama_hparams` grew from **31,968 → 36,104 bytes (+4,136 bytes
      exactly)**, confirming the two new 512-entry `uint32_t` arrays, not an estimate. Traced
      where this struct is actually copied by value for qwen4exp (several `llm_graph_input_*`
      classes store `const llama_hparams hparams;` by value, not by reference) and found the one
      relevant copy (`llm_graph_input_mem_hybrid`, via `build_inp_mem_hybrid()`) happens **at most
      once per decode step**, and that object has its own `can_reuse()` caching mechanism
      (untouched by the regression) that often avoids even that. A handful of KB copied
      occasionally cannot plausibly explain a 3-4× throughput regression — **magnitude argument
      against this hypothesis**, not tested via rebuild since the mechanism itself doesn't support
      it strongly enough to justify another ~40-minute cycle.
    **Conclusion, investigation CLOSED 2026-10-04**: every concrete, source-readable hypothesis
    has been either empirically disproven (accessor call) or ruled out by magnitude/reachability
    analysis (struct copy cost, meta-device path, load-time-only files). The actual mechanism is
    most likely GPU-side (CUDA kernel dispatch/scheduling), which cannot be determined by reading
    source — it needs real profiling (`nsys`/`ncu` or `perf`), none of which are installed on this
    rig, and installing them would need `sudo` (not done, a bigger ask left for later if ever
    revisited). **"Pin stands, root cause narrowed but not found."** The `fix/qwen4exp-moe-perf`
    branch (one commit, `78646146f`, the disproven accessor-inlining patch) is kept locally in
    `~/GIT/llama.cpp` for reference — not merged, not used, repo restored to the `67a17c17c` pin.
    **RE-EVALUATION IN PROGRESS 2026-10-09 — master `8a1a9b512` + the new MoE expert cache.** The
    branches that looked promising (`aman/qwen4-opt` = #29751 "fix qwen4exp", the asan fix, the mask
    optimisation #29824) were already inside `bed0a8566`, which regressed; genuinely new since then:
    #29825 (halve indexer memory) and the MoE expert cache (#29887 single-GPU, #30112 multi-GPU,
    `--moe-cache-mib`). Built in a separate worktree `~/GIT/llama.cpp-master` (production pin
    untouched; see `llamacpp/README.md` for the cache/`--fit` interaction). **First control, one run
    each, PROVISIONAL:** `python_hashmap` master (no cache) **14.4 tok/s** vs the pin **5.2 tok/s**
    the same hour, identical output (530 tokens) — but the pin gave 10.6 on 2026-10-08, so the pin's
    own speed is unstable run to run on this rig right now. Cache variants and Swift-1.5 queued
    (`next-runs.md`). **Repeat under the corrected load gate: pin 4.2, master 3.9 tok/s** — the 14.4
    was an outlier. Both binaries sit at ~4-5 tok/s with large run-to-run variance; MoE cache 6/12 GB
    was slower still (3.7/3.4). **No case for moving the pin.**
    **Night 2026-10-13, clocks locked, master `cbe28bb3cb`:** python_hashmap 29.7, expr_eval 28.9, safe_div 32.8 tok/s
    (~10% faster than the pin) but **node_paratrooper FAILS 3/3, identically (39/40, 4,463 tokens)** while the pin PASSES
    (40/40) the same night. The speed gap was the downclock; the capability loss is real. **Keep the pin.**
    **2026-10-21, master `1242be66f6` (1,005 commits past the pin), order-independent mode:** speed equal to the pin (3-task
    check 27.4/27.4/33.8 vs 26.7/29.1/31.7 tok/s, same answers); node_paratrooper 39/40 ×3 on master **and 39/40 ×2 on the pin
    in the same mode** (the pin's passes were old-mode); spot set: gemma4:31b-qat loses node_csv_parser on master (9→8/10).
    **Keep the pin.** Mellum2.1 (needs master) ran at 3.7 tok/s there — retry ~2026-11-04.
  - **DeepSeek-V4.1-Flash via the JigSawPT `dsv41-porte` llama.cpp fork** (552B total params,
    40 layers, 384 routed experts, 189 GiB engram tables; `~/GIT/deepseek-v41-flash-on-5090`
    technical report + `~/GIT/llama.cpp-dsv41` fork clone, tested 2026-10-06/07): a third,
    separate fork from `ds4`/DwarfStar and from mainline — `--moe-stream` streams routed experts
    from NVMe through a VRAM cache + a pinned-RAM "L2" tier. Goal was explicitly "biggest model
    possible," not speed. **Build/download/load all succeeded** despite the fork's own README
    saying "Linux builds are untested... nobody has run them" — clean compile on the first try,
    all 502 GB/11 shards downloaded and byte-verified exact against the HF repo's own metadata
    (hit and fixed one real snag: 2 of the 11 shards needed `hf_xet` installed, the opposite
    problem from the usual "disable Xet" lesson — check the actual error before assuming either
    default). Loaded on a single free 24 GB card (`--moe-stream-cache 18 --moe-stream-l2 32`,
    `-c 32768`) — the single biggest model ever run on this rig.
    **`node_para_core` (L6 step 1, exported via `bench.py --export-task` and sent to the running
    server by hand): PASS, 7/7 tests, on both the 3090 and the 4090**, with byte-identical
    generated code (same MD5) across both — genuine determinism confirmed. 3090: 46m8s (0.69
    tok/s decode). 4090: 33m6s (0.93 tok/s decode) once correctly rebuilt — the first attempt on
    the 4090 used a binary still compiled with `-DCMAKE_CUDA_ARCHITECTURES=86` (Ampere-only),
    forcing PTX JIT fallback on the 4090's `sm_89` and making the "faster" card appear to hang
    (didn't finish in 60 min) — a pure build-targeting artifact. **Lesson: always confirm
    `CMAKE_CUDA_ARCHITECTURES` in `build/CMakeCache.txt` matches the GPU under test before
    trusting any cross-GPU timing on this fork.**
    **`node_paratrooper` (L6-full) was attempted on the (correctly-built) 4090 and abandoned
    after ~8.8 hours — a genuine, valuable negative result, not a model failure.** Streamed via
    SSE to watch tokens arrive live rather than waiting blind: the first ~35 min produced
    completely coherent code (correct restated-spec comments, into `getResult()`/`getState()`),
    but decode throughput collapsed roughly 15x as generation got longer (~90 tokens in 35 min
    vs. only ~1,350 tokens after 7h13min) — independently reproducing, with real numbers on this
    hardware, the original report's own finding that the working set (and disk-miss rate) grows
    with generation length, which a 32 GiB L2 cache (vs. the report's own 72 GiB) can't keep up
    with. **Headline capability ceiling for this rig: short-to-medium tasks (hundreds to ~1,200
    tokens) are practically completable; full from-scratch L6-scale generations are not, at this
    VRAM/RAM tier.** Separately, `--moe-stream-direct` (O_DIRECT) measured **slower** than the
    buffered path here (0.98 vs 1.6 tok/s on a short test) — opposite of the report's own
    native-Windows result, plausibly because WSL2's ext4 root is itself a vhdx on NTFS, so
    bypassing the Linux page cache doesn't remove a layer of virtualization the way it does on
    bare metal; one data point, treat as provisional.
    **Follow-up, 2026-10-08 — two cheap/short tasks, both clean PASS, confirming the capability
    ceiling is about task SIZE, not whether the model can reason or code correctly.**
    `multihop_chain_5` (L4, genuine 5-hop config-inheritance reasoning, tiny ~3.5 KB prompt,
    single-number answer): **PASS**, correct answer `90` (avoided both the sibling distractor
    `45` and the top-level distractor `30`) — confirmed via the task's own pytest. Just **7m25s
    total**, by far the fastest completion in this whole investigation — 918 prompt tokens @
    2.14 tok/s prefill, only 10 completion tokens. `python_hashmap` (L5, this benchmark's own
    signature precision canary): **PASS, 11/11 tests**, including the precision-boundary test
    the canary exists to catch — correctly emitted the module-level `_EMPTY = None` that models
    omit under precision stress. **First time this canary has been checked against a model
    that's low-precision at the architecture level (native fp8/MXFP4), not just KV-cache
    format — it holds clean**, same pattern as `qwen3.5:27b`/`qwen2.5-coder:32b-q4` with q8_0
    KV. 21m11s total; decode rate (0.94 tok/s) matches `node_para_core`'s own 0.93 tok/s on this
    same GPU almost exactly, confirming ~0.9-1.0 tok/s is this hardware's genuine short-task
    decode ceiling for this model, not noise. Full detail, every command, and every number:
    `memory/project_deepseek_v41_flash_poc_plan.md`. **Model files deleted 2026-10-08** to free disk (468 GB);
    the fork build in `~/GIT/llama.cpp-dsv41` is kept, so re-running needs only the ~502 GB re-download.
  - **llama.cpp-adaptive-kv-streaming fork** (`RaymondHuang210129/llama.cpp-adaptive-kv-streaming`,
    investigated 2026-09-01/02): adds `--kv-stream-stage-mib` to `llama-server`, streaming the KV
    cache between pinned host memory and a bounded CUDA pool for long contexts on GPUs too small
    to hold the full KV cache — targets `qwen3.8:27b` specifically (not `qwen3.8-flash-next`; the
    fork predates the qwen4exp merge entirely). Author validated on an RTX 5070 Ti (Blackwell,
    compute capability 12.0). **Crashes reliably on this rig's Ada/Ampere GPUs** the moment
    streaming is engaged — cleanly isolated across 3 controlled runs (2 different KV cache types
    both crashed in 2 different CUDA kernels only when streaming was active; the identical
    non-streaming config worked cleanly). Not pursued further on this hardware; revisit only if a
    Blackwell-generation GPU is added to the rig. A self-contained repro/test script for that
    scenario is saved at `test-adaptive-kv-streaming-blackwell.sh` (repo root) for whenever that
    hardware is available. Full isolation detail in `next-runs.md`;
    memory: `project_adaptive_kv_streaming_fork`.
  - **ik_llama.cpp fork with MTP speculative decoding** (RESULTS 2026-09-04): dedicated qwen4exp
    support plus MTP (NextN) self-speculative decoding for `qwen3.8-flash-next`
    (`qwen3.8-flash-next-ikllama` in `candidates.txt` — note this fork's `--fit` is a bare boolean,
    `fit=on` errors). Needed a separate small "predictor-only" MTP companion GGUF via `-md`
    (unsloth's standard file has no embedded MTP tail); getting that to fit alongside `--fit`'s
    main-model placement on this 3-GPU topology was fragile — `--fit-margin` and `-ngld 0` had no
    effect, only reducing `--ctx-size` to 2048 actually freed enough VRAM. **MTP spec-decoding
    genuinely works** (92.6% draft acceptance rate) but effective throughput was only ~17.1 tok/s
    — slower than mainline's current tuned baseline (~19-24 tok/s, no speculation needed). This
    fork also doesn't honor `enable_thinking:false` for this model (genuine `<think>` reasoning by
    default), making its baseline handicapped versus mainline's zero-reasoning behavior. **Not
    currently a win on this hardware** — the reported ~90 tok/s on a single RTX 5090 elsewhere
    likely reflects Blackwell's bandwidth + no cross-GPU overhead, not reproduced on this 3-way
    Ada/Ampere split.
    **Follow-up (2026-09-04), qwen3.8:27b-GSQ-RCO with an embedded MTP head** (official repo
    ships `-mtp` variants — one file, no separate `-md`/VRAM-fitting fragility): loaded cleanly,
    single GPU. 90.8% draft acceptance rate again, but effective speed (55.52 tok/s) was
    statistically identical to this quant's already-confirmed non-speculative baseline
    (54.9-56.9 tok/s) — zero net gain. **Two data points now show MTP's payoff depends on
    whether the baseline has spare decode headroom to exploit, not on acceptance rate alone** —
    qwen3.8-flash-next's slow/compute-bound baseline saw a real 2.2x gain (still not enough to
    beat mainline); this already-fast, likely bandwidth-saturated baseline saw none. Check
    baseline headroom before expecting a win from MTP on any future test. Full diagnostic detail
    in `next-runs.md`; memory: `feedback_mtp_spec_decoding_lessons`.
    **Reddit tip (2026-09-14), now CONFIRMED (result below)**: a Reddit tip — "stream ngrams off ssd and offload experts
    to cpu" on ≥16 GB VRAM + 64-96 GB RAM — checked against `~/GIT/llama.cpp/src/models/
    qwen4exp.cpp` and confirmed to map to two real mechanisms, not folk wisdom: the huge N-gram
    Embedding table (`per_layer_token_embd` tensor) is created with `TENSOR_READ_LAZY` (rows
    paged from the mmap'd GGUF on demand, requires mmap enabled — already true for this repo's
    config), and "offload experts" is the existing `-ngl 999 --n-cpu-moe N --no-repack` CPU-MoE
    paging technique documented below. Recipe: skip `--fit`, restrict via `CUDA_VISIBLE_DEVICES`
    to match a ≤32 GB VRAM budget, use `-ngl 999 --n-cpu-moe N` explicitly. `N` and resulting
    speed are both genuinely unknown — this ~106 GB model vs. a 16-32 GB VRAM target is a much
    bigger gap than the "~30% of MoE layers per 3 GB overage" rule learned from `gpt-oss-120b`.
    Both this rig (96 GB RAM) and a separate RTX 5060 Ti ×2 box (96 GB DRAM) qualify to try this.
    Full detail in `next-runs.md`; playbook in `how-to-vllm.md` §6.
    **RESULT, CONFIRMED 2026-09-14/15** on 1× RTX 5060 Ti 16 GB (Blackwell) + Ryzen 7 9800X3D, WSL2
    memory=88GB, model on WSL ext4 (`qwen3.8-flash-next-16gb` in candidates.txt): full run
    **37/38 eligible at 18.1 tok/s avg** (1:21:43). Coding 18/19 (only node_csv_parser, the same
    missing-END_FILE format failure as the 3×24 GB rig), web 4/4, L6 stepped 4/4 plus
    node_paratrooper, context 8k-128k 5/5 (128k: 966s at 11.8 tok/s), multihop 5/5.
    context_256k is SKIPPED_VRAM by its own min_vram_gb=48 guard (lib/tasks.py:707).
    **The working recipe differs from the one above**: KEEP `--fit on --fit-target 512` (at
    67a17c17c `--fit` moves MoE experts to CPU by itself, common/fit.cpp:522, so no hand-tuned N)
    and ADD `--no-repack` (without it, CPU-side experts are copied into anonymous RAM and can't be
    re-read from NVMe). Never `--no-mmap`/`--mlock`. The GPU averaged 43 W at 34% util, so decode
    is CPU/RAM-bound. NVMe reads fell from 240-900 MB/s cold to ~30 MB/s once the hot experts sat
    in page cache (~75 GB). **Pitfall: model files on `/mnt/c` (WSL 9p) loaded at ~190 MB/s. Move
    them onto WSL's ext4 first** (the load then took 1m24s). Steps: `how-to-test-flash-next.md`.
  - **tiel-coder:35b** (peculiar-ragdoll, Tiel-Coder-35B-A3B, UD-IQ4_XS, ~16.5 GB, single RTX
    4090, no Ampere+ required, f16 KV): coding-focused Ornith derivative, found via scout
    2026-09-05 — flagged by an external community thread as "Ornith on steroids for coding"
    (9+ independent re-uploads appeared across one scout cycle, a strong trending signal).
    CONFIRMED 2026-09-05 **10-task spot check: 8/10 at ~165 tok/s** — fastest model in this
    VRAM tier (faster than qwopus3.6:35b's 161 and ornith:1.5-35b's 155 tok/s). PASSES
    `python_hashmap` (L5 precision canary) and `csv_nordic_property` — two of the harder
    discriminators in the whole benchmark. FAILS `node_slugify` (L2, TESTS_STILL_FAIL — a
    genuine wrong-output bug, not a format/parsing issue) and `node_paratrooper` (L6-full,
    expected universal wall). **PROMOTED to full 19-task coding run: 18/19 at 163.9 tok/s avg,
    81.2s total** — only `node_slugify` fails; also passes `python_dijkstra` (L5) and every
    other L3 CSV task (`node_csv_parser`, `awk_csv_stats`, `java_word_freq`). Stronger L5
    coverage than `qwen3-coder-rtpurbo:30b` (which fails hashmap) at a comparable coding score
    and speed tier. GPU temps healthy (max 60°C). Added to `models/24gb.txt`.
    **CONFIRMED 2026-09-05 web + L6-stepped (single RTX 4090, --num-ctx 32768)**: **WEB: 4/4
    PASS at ~161 tok/s** — python_config_loader, bash_preflight, node_express_validation,
    python_fastapi_endpoint. Notable: this is a coder fine-tune, and the established rule is
    that post-trained coder fine-tunes FAIL fastapi (qwen3-coder:30b-1m, rtpurbo, qwopus3.6:35b
    all fail it) — tiel-coder:35b is a genuine exception. **L6 STEPPED: 3/4** — node_para_core
    PASS (167.0 tok/s), node_para_turret PASS (164.7 tok/s), node_para_entities **FAIL**
    (TESTS_STILL_FAIL, 161.4 tok/s, 19.4s — clean capability failure at ctx=32768, not a
    context/budget issue), node_para_combat PASS (158.9 tok/s — passes because the step-4
    scaffold provides a reference entities implementation, same pattern as equinox:31b). Does
    NOT complete the full L6 stepped chain — not a 15th completer. GPU temps healthy (max 62°C).
    **CONFIRMED 2026-09-05 context + multihop (single RTX 4090)**: **CONTEXT: 6/6 PASS 8k-256k,
    including 256k on a single GPU** — ctx_8k *100.4 (4.4s), ctx_16k *102.0 (7.4s), ctx_32k *103.8
    (14.6s), ctx_64k *88.9 (29.7s), ctx_128k *111.6 (51.6s), ctx_256k *86.3 (122.0s). Matches
    `ornith:1.5-35b`'s own single-GPU 256k ceiling. **MULTIHOP: 3/5** — forward/reverse/distractor
    PASS (104-140 tok/s), `multihop_chain_5` and `multihop_cross_5` both FAIL(TESTS_STILL_FAIL) —
    the same aggregate 3/5 score as `ornith:1.5-35b` (whose own per-task breakdown was never
    captured, so this is a count match, not confirmed to be the identical two failing tasks) —
    consistent with sharing its lineage either way. GPU temps
    healthy (max 65°C). Full profile: 18/19 coding + 4/4 web + 3/4 L6-stepped (entities FAILS) +
    6/6 context (8k-256k) + 3/5 multihop.

#### Game-dev task group (`--task-group gamedev`, added 2026-10-08)

Purpose: test models on the code a Unity native client + existing Node.js authoritative backend
needs (the stack recommended in `~/GIT/game-engine/*.md`, cross-play with the Three.js browser
clients). The Unity Editor can't run in this harness, so the group covers only what is testable
headless: the engine-agnostic client layers (which the design docs say to keep separate from
GameObjects anyway) and the Node authority logic. Patterns come from the user's four multiplayer
games (`~/GIT/boombrawl`, `~/GIT/CarrierDominion`, `~/GIT/RetroMultiCiv`, `~/GIT/Fireline`: all raw
`ws` + JSON, server-authoritative, integer fixed-point 256 units per cell, no deltas, no wire
version negotiation). The first nine re-implement patterns; since 2026-10-09 (with the user's go-ahead) tasks
may also carry the games' real JS and the Unity builder's C# ports (as `*.reference.*`, never exported) and
captured fixtures.

| Task | L | Source pattern | Main traps |
|---|---|---|---|
| `cs_coord_convert` | 2 | Three.js→Unity (synthetic cm/radians) | mirrored quaternion sign, yaw wrap into [0,360), units |
| `cs_coord_bam` | 3 | CarrierDominion `client/render/coords.js` (engine z-up, 16-bit BAM) | stub is a naive three.js port: Unity yaw is `90 - bam*360/65536`, not the source's unnegated yaw; back-conversion must round like JS `Math.round` (not banker's, not away-from-zero) |
| `cs_main_thread_dispatch` | 4 | doc §5 main-thread rule | thread safety, bounded queue, re-entrant enqueue, no lock while running actions |
| `cs_protocol_codec` | 4 | boombrawl positional snap codec + RetroMultiCiv reject codes, plus a version handshake | Newtonsoft (Unity's package), int32 range, forward-compatible extra fields |
| `cs_snapshot_interp` | 5 | boombrawl/Fireline interpolators | never resurrect, teleport snap, brads shortest arc, heading vs motion (Fireline's real bug), capped extrapolation |
| `cs_predict_reconcile` | 2 | boombrawl `predict.js` + `movement.mjs` | ack `<=`, reset-then-replay order, speed before replay; must match a fixed-point server every tick over a laggy link |
| `node_room_authority` | 4 | CarrierDominion `checkAuthority` + RetroMultiCiv token buckets | identity from connection only, check order, `constructor`/`toString` as message types, per-seat bucket across reconnects |
| `node_seat_reconnect` | 3 | CarrierDominion `reconnect.js`, boombrawl reclaim | newest socket wins (4000), superseded socket's late close must not hold the seat, AI takeover/reclaim, token retirement. **Softened 2026-10-09:** the shared fixture used `teams: [2, 0, 1]`, so missing "teams arrive unsorted" failed 10 of 13 tests; the fixture is now sorted and one dedicated test checks the order (14 tests), and the description says the order is arbitrary. Results before 2026-10-09 were scored on the old tests |
| `crossplay_statehash_parity` | 5 | Fireline `canonical.js` (I32LE + FNV-1a 64) | C# `/` truncates, `int.MinValue / -1`, unit sort order, unpaired surrogates (.NET `Encoding.UTF8` substitutes U+FFFD) |

Second wave, 2026-10-09, from the Unity builder's task list (`~/GIT/unityworks/specs/llm_evaluation_tasks.md`,
builder IDs in brackets). Real code: the games' JS ships in each task's `js/`, the builder's C# is the
`*.reference.*` where one exists, and fixtures are generated by the real JS (guarded by
`test_js_generated_fixtures_match_their_generator`). **No model has run any of these yet.**

| Task | L | Source | Main traps |
|---|---|---|---|
| `cs_port_movement` [B04] | 3 | boombrawl `shared/movement.mjs` + fixed-point helpers, JS-generated fixtures (threshold rows + walks) | integer step must match exactly at every branch threshold |
| `cs_port_heightmap` [B03] | 5 | CarrierDominion `engine/heightmap.js` + noise/prng/trig tables, 8 real islands + a high seed | int32 wrap, table lookups, 13,896 exact samples |
| `cs_port_webaudio` [B08] | 2 | boombrawl `sound.js` | Web Audio lowpass Q is in dB, exponential ramps hold their end value |
| `cs_tick_interp` [C10] | 5 | a captured CarrierDominion run (x16 time compression: 16 ticks per 50 ms burst) | interpolate on server tick at the MEASURED rate, never backwards, newer view decides existence |
| `cs_ws_abort_reconnect` [C05] | 2 | builder incident | `Abort()` surfaces as OperationCanceledException; only the client's own token means shutdown |
| `cs_reconnect_policy` [C04+C09] | 2 | builder's `NetClient`/`PlayerControl.WithToken` | 1 s x1.7 to 5 s rounded to ms, no overlapping connects, token escaped in the URL, `ForLog` strips query and fragment |
| `cs_ws_client` [C06] | 4 | builder's `WebSocketConnection` (blocking RFC 6455), scripted loopback server | buffered header reader swallowing a frame sent with the 101, pings between fragments, limit across fragments, interleaved concurrent sends |
| `cs_primitive_compose` [E07] | 5 | CarrierDominion `world.js` parts | geometry scale after rotation needs a holder; the z mirror negates x/y rotations and mirrors odd-sided primitives |
| `cs_input_last_pressed` [D12] | 2 | boombrawl `input.js` vs the old Input Manager | last pressed wins, release falls back, blur releases and keys held through it don't count |
| `cs_mesh_winding` [D06] | 5 | builder's `Meshes.cs` | clockwise fronts, closed surfaces, flat normals |
| `cs_light_port` [E02+E08] | 2 | boombrawl/CarrierDominion light setups | r162 physical lights need /PI, ambient scaled in linear then back to sRGB, trilight equator is the LINEAR average, direction mirrored |
| `bash_accept_matrix` [I05] | 2 | builder's `scripts/accept.sh` | run everything after failures, one line per game x target, aggregated exit |
| `bash_timeout_kill` [I08] | 4 | builder incident | `timeout -k 5`, exit 124 for both 124 and 137 |
| `bash_kill_by_port` [I09] | 2 | builder incident | kill by listening socket, never `pkill -f` (matches the caller); TERM before KILL; wait for the port |

Third wave, 2026-10-09 evening, chosen to SEPARATE the leaders (the top three were within 0.02 partial
credit): each is graded on many independent cases, so partial credit spreads. All from real code.

| Task | L | Source | Main traps |
|---|---|---|---|
| `cs_port_qr` [B06] | 5 | boombrawl `vendor/qrcode.mjs` (fixtures from the real library; the model gets a versions-1-10 excerpt, the full file is ~15k tokens), builder's `QrCode.cs` as reference | version choice at each capacity boundary, 16-bit length field from version 10, RS blocks, mask penalty, low byte of each UTF-16 unit (chars above U+00FF tested). Graded per version. A mask tie-break mutant survives (no penalty ties in the data) |
| `cs_port_helm` [G02] | 4 | CarrierDominion `client/main.js` helm functions extracted verbatim into `js/helm.mjs`; 40 seeded sessions | piloting resends an unchanged throttle, -25 astern only for the ship, server helm adopted only when not piloting, a lost selection stops piloting, auto-select. Each mutant fails a subset of the 40 sessions |
| `cs_snapshot_coalesce` [C08/C11] | 3 | CarrierDominion `EntityManager.cs` (builder) | newest view per frame, skipped views' events once and in order, no parse for `"events":[]`, welcome discards the pending view, prefix (not substring) routing |
| `crossplay_ws_roundtrip` [5c] | 5 | real Node authority `tests/server.mjs` (stdlib, own RFC 6455) + builder's `WebSocketConnection` | queued commands once and in order across a drop, acked never resent, token reclaim of the same seat, no reconnect after 4000 or Dispose. Reference 5/5 stable, ~8 s per run |
| `cs_fake_null` [D10] (2026-10-12) | 5 | builder's HUD incident; its own shim adds Unity's object lifetime (`Object` ==/bool, `Destroy` at frame end, `MissingReferenceException`, `AddComponent`, `DefaultExecutionOrder`, a `PlayerLoop` test driver) and is exempt from the shim-copy guard so the other prompts don't change | canvas under the game root dies with `NewGame`; labels must run after `CameraRig` (order 100) in LateUpdate; `is null`/`?.` miss a destroyed unit; `Object` clashes with `System.Object`. Stub 1/6, reference 6/6, 7 of 8 mutants caught: removing from the Dictionary inside its foreach survives, because .NET 9 allows it while Unity's Mono throws. Results 2026-10-12: gpt-oss:120b PASS; qwen3.8-flash-next 0.56, qwen3.6:27b and qwen3.8:27b 0.44; gemma4:31b-qat and equinox:31b do not compile (CS0136 scoping, and others) |

Fourth wave, 2026-10-16 (user: "build those, then we test"), from the backlog. Levels set from the first nine models' results.

| Task | L | Source | Main traps | Validation |
|---|---|---|---|---|
| `cs_fixed_timestep` | 2 | boombrawl `client/main.js` (20 Hz `setInterval` tick, rAF render) | accumulate in double (an hour at 144 fps must not drift), `while` not `if`, cap 5 per frame and drop the rest, Alpha, skip the first delta after a pause, `Pause(false)` at startup changes nothing | stub 1/17, ref 17/17, 10/10 mutants |
| `cs_interp_alloc_free` | 3 | boombrawl `client/interpolator.js` (real), fixtures from it under Node | same 388 samples as the JS (newest decides existence, kind from the newer snapshot) with zero bytes allocated per `Sample` and per full-buffer `Push` | stub 3/5 (correct but allocating), ref 5/5, 10/11 (1 equivalent: zero span is unreachable) |
| `cs_css_alpha_linear` | 5 | unityworks F11; fixtures are Chromium's own pixels (Playwright screenshot, 160 panel/backdrop pairs) | the browser blends sRGB values, Unity linear light; exact sRGB curve, not 2.2; solve the alpha on Rec. 709 luminance in linear light; clamp; equal luminance | stub 3/8, ref 8/8, 8/9 (truncating encode is within the ±1 tolerance). Chromium's exact 8-bit rounding is not any simple formula (best 129/160 exact); tests allow ±1 |
| `cs_test_movement` | 5 | unityworks H02/H03 on boombrawl's movement port | **the model writes the tests**; graded by a hidden pytest grader (`grade.reference.d/`, not exported): tests must pass on the real `Movement.cs`, then each of 12 single-fault versions counts when a test fails; no file reading or reflection | stub catches 0/12 (score 0.2), reference test set 12/12 |

All four pass end to end through `run_one` with the reference as the model's answer (baseline fails, score 1.0).

**First model results (night 2026-10-16, `output/t17-new4-*.json`, nine leaders):** `cs_fixed_timestep` 9/9 (too easy;
proposed L2), `cs_interp_alloc_free` 5/9, mean 0.85 (proposed L3; flash-next looped, NO_BLOCKS), `cs_css_alpha_linear`
1/9, mean 0.42 (only swift-1.5; proposed L5; two do not compile), `cs_test_movement` 0/9, mean 0.35 (proposed L5): best
qwen3.8:27b 9/12 faults caught, byteshape 8, gemma4:31b-qat and gpt-oss:120b 7; **four models (equinox, flash-next,
nvfp4-mix, qwen3.6:27b) wrote tests that fail on the correct Movement.cs** — wrong expected values for branchy integer
code — so none of their catches count; swift-1.5 ran out of budget at 12k, and at 20k (t19) also wrote tests that fail on the
real code. **Levels set 2026-10-16 (user): fixed_timestep L2 — kept as a floor task like `fe_bash_stamp`, not hardened —,
interp_alloc_free L3, css_alpha_linear L5, test_movement L5.**

`gamedev_diag` (21 `diag_*` tasks, opt-in; 17 until 2026-10-12): multiple-choice versions of the builder's incident/"why?"
items (C05, D04, D05, E01, E03, E04, I03, I04, I08, I09, J01, J04, B09, L05, F03), 5 options each, the
model writes one letter. Options are written as "cause; fix" of similar length: the first draft had the
correct option longest in 15/15 (and 14/15 after a rewrite), which a length heuristic would exploit;
now it is never the longest or shortest, but it is the median length in 11/15. Skipped: items that are
too easy as MC, give themselves away, or whose answer could not be verified here (J03, WSL localhost).
The builder's agentic/process items (M, H02/B10, I01/I02) are out of scope for now.

**Findings while building the second wave:**
- **The builder's `Models.cs` mirrors odd-sided primitives.** It builds three.js cones/cylinders with
  the three.js vertex formula in Unity's (z-mirrored) axes without mirroring the primitive, so a
  3-sided cone (the manta's delta wing) and 5-sided cylinders (turret rails) come out mirrored about
  their own axis compared with the browser; even-sided ones and boxes are unaffected. Confirmed by
  `cs_primitive_compose`'s mutant run (the builder's approach fails exactly `mantaDelta` and
  `turretRail`). Fix: an extra 180 degree turn about the primitive's axis (or mirror the vertices).
  Not yet reported to the builder.
- **This rig's `timeout` is uutils coreutils 0.8.0, not GNU.** With a child that ignores SIGTERM,
  `timeout -k 2 1` kills it after 3 s (exit 137) but leaves its grandchild running, and `-s KILL`
  returns 124 where GNU returns 137; uutils also moves itself and the child into a new process group,
  so `killpg` on the caller's group misses them. The bash tests clean up by session id for that reason,
  and `bash_timeout_kill` checks only the direct child and the exit status, so it grades the same on GNU.
- **The builder's meshes, `accept.sh` and `WebSocketConnection` pass their tasks unchanged**, and the
  `WithToken` difference (`Uri.ToString()` vs `AbsoluteUri`) does not matter for any token tested.

**The Unity builder's review (2026-10-09, `~/GIT/unityworks/specs/llm_bench_review.md`):**
- The odd-sided mirror finding is confirmed and fixed in their `Models.cs` (five parts get an innermost
  180 degree turn); it is now incident **E11** in their task list. The uutils `timeout` note doesn't
  affect them: their only `timeout` runs inside the player container (GNU 9.4).
- All 15 multiple-choice keys confirmed. Applied: the `timeout_ignored` stem now says GNU timeout; added
  `diag_wsl_mirrored_localhost` (J03, which they verified with `networkingMode=mirrored`; NAT mode is
  unverified, so the stem names mirrored mode) and `diag_mirror_audit` (E11) → **17 questions**. **2026-10-12: +4 harder ones** (the 17 were too easy at the top: four models scored 17/17): `diag_winding_not_lighting` (E05), `diag_shader_linear_output` (E06), `diag_css_alpha_linear` (F11), `diag_white_flash_shot` (L03); the four that everyone answers were kept, so older 17-question scores stay comparable on those 17. Results (2026-10-12, top six): `white_flash_shot` 2/6 right (equinox:31b, qwen3.6:27b); the other three 6/6, so still easy at the top. Don't
  make an IL2CPP variant of `linux_receive_stall`: under IL2CPP even blocking reads stalled, cause unknown.
  The generator with the key is `task_data/gamedev_diag/make_diag.reference.py` (regenerates the
  questions, stubs and hashed key byte for byte).
- Relevance of the 23 tasks: 18 match work they actually did. `cs_coord_convert` only partly (they used
  Euler angles, never quaternions from the wire; still the right trap). `bash_preflight` is generic
  (warm-up only). `crossplay_statehash_parity` becomes real with citygrid (lockstep). `node_room_authority`
  and `node_seat_reconnect` are the game servers' agent's job, not the Unity client's: keep them, but read
  them as a server-agent profile. Their dispatcher drops on overflow with no per-frame cap; ours asks for both.
- Their priorities for new tasks: a real Node server ↔ C# client WebSocket round trip (high: their worst
  bugs were on that seam); one lifecycle task about fake null after `Destroy`, deferred `Destroy` and
  Start/Update/LateUpdate order (NOT coroutines, which they never used); IL2CPP-safe code low priority
  (both their builds use Mono).

C# tasks build `src/` at **netstandard2.1 + LangVersion 9.0** (Unity's constraints: a
file-scoped namespace, `init`, or `System.Runtime.CompilerServices.Unsafe` fails to compile, as in
Unity) against a minimal UnityEngine shim; tests run at net9.0 with xunit. The canonical shim is
`task_data/_shared/UnityShim/`; each task carries a copy, guarded by `tests/test_unity_shim_sync.py`
(also guards reference solutions and regenerates the parity fixtures with `node
js/make-fixtures.js`). Every task was validated three ways: the stub fails, `*.reference.*`
passes, and single-bug mutants of the reference are each caught. Real model runs still found two
weak tests of mine (rotation axis parallel to the test vector; a prediction test that only
compared after the link settled) — trust model results over reference-only validation.

**Results, 2026-10-08 (27 models, 276 result records, ~10 h of GPU time).** Cell = **P** pass, else
weighted partial credit (0-1); `cc` = does not compile, `syn` = JS syntax error (file won't load),
`nb` = no usable file (reasoning loop / budget). Latest valid record per model × task (re-runs replace
the 6 truncated pairs). Configs: single RTX 4090 from `models/24gb.txt`/`default.txt`/`16gb.txt`
unless noted; gpt-oss:120b, qwen3.5-122b:a10b, laguna, qwen3.8-flash-next on 3×24 GB
(`3x24gb.txt`); qwen3.5:27b, qwen3-coder:30b-1m, qwen3.6:35b-A3B, deepseek-r1:32b on 2×24 GB
(`2x24gb.txt`, no single-GPU entry — cross-GPU caveat applies). gpt-oss:120b's and qwen3.8:27b's
first runs predate per-test weights, so some of their cells are unweighted.

| Model | coord (L2) | bam (L3) | disp (L3) | codec (L4) | interp (L4) | predict (L5) | room (L4) | seat (L4) | parity (L5) | pass | partial |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-oss:120b | 0.85 | **P** | **P** | 0.97 | 0.93 | **P** | 0.94 | 0.92 | 0.89 | 3/9 | 0.94 |
| qwen3.8-flash-next | 0.74 | **P** | 0.77 | **P** | 0.94 | **P** | **P** | **P** | 0.92 | 5/9 | 0.93 |
| equinox:31b | 0.74 | **P** | **P** | 0.90 | cc | **P** | 0.95 | **P** | 0.92 | 4/9 | 0.83 |
| qwen3.6:27b | 0.58 | **P** | **P** | 0.97 | cc | **P** | 0.95 | **P** | 0.92 | 4/9 | 0.82 |
| gemma4:31b-qat | 0.74 | **P** | 0.77 | cc | cc | **P** | **P** | **P** | 0.92 | 4/9 | 0.71 |
| qwen3.8:27b | 0.74 | **P** | 0.77 | 0.97 | cc | **P** | 0.95 | **P** | cc | 3/9 | 0.71 |
| gemma4:26b-qat | 0.74 | **P** | 0.23 | 0.94 | cc | **P** | 0.89 | 0.73 | 0.84 | 2/9 | 0.71 |
| qwen3.5-122b:a10b | 0.74 | 0.90 | **P** | cc | 0.64 | **P** | 0.84 | 0.20 | cc | 2/9 | 0.59 |
| qwen3.5:27b | 0.74 | **P** | cc | 0.62 | cc | **P** | syn | **P** | 0.92 | 3/9 | 0.59 |
| laguna-s-2.1:118b-iq4 | 0.74 | 0.90 | cc | 0.94 | cc | **P** | syn | **P** | 0.52 | 2/9 | 0.57 |
| qwen3.6:35b-A3B | 0.74 | 0.37 | 0.77 | 0.84 | cc | **P** | nb | 0.20 | 0.92 | 1/9 | 0.54 |
| qwopus3.6:35b | 0.74 | 0.37 | 0.54 | 0.84 | cc | 0.64 | syn | 0.13 | **P** | 1/9 | 0.47 |
| qwen3.5:35b | 0.48 | 0.37 | 0.54 | cc | cc | **P** | 0.63 | **P** | cc | 2/9 | 0.45 |
| qwen3-coder:30b-1m | 0.48 | 0.27 | 0.54 | cc | cc | 0.95 | 0.84 | 0.40 | 0.44 | 0/9 | 0.44 |
| quest:35b | 0.29 | 0.83 | nb | 0.75 | cc | 0.18 | 0.68 | nb | 0.92 | 0/9 | 0.41 |
| qwen3-30b:2507 | 0.48 | 0.30 | **P** | cc | cc | **P** | 0.42 | syn | cc | 2/9 | 0.36 |
| ornith:1.0-35b | 0.74 | 0.37 | cc | 0.84 | cc | **P** | syn | 0.20 | cc | 1/9 | 0.35 |
| deepseek-r1:32b | 0.74 | 0.63 | cc | 0.71 | cc | **P** | syn | 0.00 | cc | 1/9 | 0.34 |
| devstral-small-2 | 0.48 | 0.37 | cc | cc | cc | 0.90 | 0.68 | 0.20 | 0.44 | 0/9 | 0.34 |
| qwen3-coder-rtpurbo:30b | 0.48 | 0.27 | 0.54 | cc | cc | 0.49 | 0.26 | 0.20 | 0.44 | 0/9 | 0.30 |
| qwen2.5-coder:32b-q4 | 0.42 | 0.30 | cc | cc | cc | **P** | syn | 0.80 | cc | 1/9 | 0.28 |
| gpt-oss:20b | 0.74 | **P** | nb | nb | nb | nb | 0.53 | nb | nb | 1/9 | 0.25 |
| tiel-coder:35b | 0.45 | 0.47 | cc | cc | cc | **P** | syn | 0.20 | cc | 1/9 | 0.24 |
| noctrex-qwen3.6:35b | 0.74 | 0.40 | 0.77 | cc | cc | cc | nb | 0.20 | cc | 0/9 | 0.23 |
| glm4.7-flash | 0.42 | 0.27 | 0.23 | cc | 0.45 | 0.54 | syn | syn | cc | 0/9 | 0.21 |
| ornith:1.5-35b | 0.32 | 0.47 | cc | cc | cc | **P** | nb | syn | cc | 1/9 | 0.20 |
| ornith:1.5-9b | cc | 0.37 | cc | cc | cc | cc | syn | syn | cc | 0/9 | 0.04 |

Per-task: pass rate / mean partial — coord 0/27 / 0.60, bam 9/27 / 0.64, disp 5/27 / 0.42, codec
1/27 / 0.42, interp 0/27 / 0.11, predict 18/27 / 0.80, room 2/27 / 0.43, seat 8/27 / 0.46,
parity 1/27 / 0.41. Every failure was triaged; none was a task defect after the fixes in
"Findings along the way" (two weak tests, the num_ctx/min_predict defect). Determinism: equinox:31b
and qwen3.8:27b re-runs reproduced exactly; qwen3.8-flash-next's re-run was byte-identical.

**What the results say about C#/Unity ability:**
- **Tiers.** ~0.93: gpt-oss:120b and qwen3.8-flash-next (both 3×24 GB and slow here: ~10 and
  ~4.5 tok/s) — nearly every failure is a single test. ~0.82: equinox:31b (35 tok/s) and qwen3.6:27b,
  the best single-GPU C# models. ~0.71: gemma4:31b-qat, qwen3.8:27b, gemma4:26b-qat (the latter at
  ~110 tok/s: best quality per second on one GPU). Below 0.5: every A3B MoE coder/RL fine-tune
  (qwopus, quest, tiel-coder, rtpurbo, qwen3-coder, ornith) and glm4.7-flash.
- **Dense beats MoE for this work**, and coder fine-tunes are not better than their bases —
  consistent with this repo's earlier dense-vs-MoE finding on multi-step tasks.
- **Two universal gaps no model closes.** (1) The Three.js→Unity quaternion mirror: all 27 return
  `(x, y, -z, w)` (the inverse rotation) instead of `(-x, -y, z, w)` — a shared misconception, so
  model choice won't fix it; it needs a reference/test in the real project. (2) Compiling under
  Unity's rules: about half of all C# failures are compile errors (missing `using System.Linq/
  Threading/Newtonsoft.Json`, members invented on read-only types, `Mathf.Min(long, long)` picking
  the float overload, scoping errors, C# 11 `>>>` 7 times). For a Unity agent, a compile-and-test
  loop matters more than the model.
- **New failure class: in-code reasoning loops** — the Qwen3.6-A3B family and quest open the file,
  then reason in code comments until the budget runs out; gpt-oss:20b loops in prose.

**RE-LEVELLED 2026-10-14 (user's decision), superseding the proposal below.** Levels now follow the pass rate of the top ten
models (gpt-oss:120b, gemma4:31b-qat, qwen3.6:27b, equinox:31b, flash-next, swift-1.5, qwen3.8:27b, nvfp4-mix, 122b, laguna;
seven for fastengine): ≥80% → L2, 50-79% → L3, 20-49% → L4, <20% → L5 (L6 stays `node_paratrooper`-class). 27 tasks moved
(the task tables above and below show the new levels; result tables keep the levels of their day). **Canaries keep their
level** — easy tasks with one trap every model misses, high partial credit, 0 passes: `cs_coord_convert` (L2, quaternion
mirror), `fe_i18n` (L2, JS `String()`), `fe_bash_package` (L2, pipefail in `$(...)`); a pass there is news. Some L5s are
hard mostly because answers do not compile (`cs_port_qr` 7/10 cc). Data: `docs/plan-2026-10-10.md` "Re-levelling".

Original proposal (2026-10-08, first nine only): pass rates contradict several
levels. coord L2→L4 (or keep as a named "handedness canary" like `python_hashmap`), disp L3→L4,
codec L4→L5, interp L4→L5, room L4→L5, predict L5→L3 (a fix-the-bugs task with an explicit rule
list is the easiest of the nine), bam/seat/parity keep L3/L4/L5. Even re-levelled, no model passes
every task at L1-L3, so all-pass Skill would read <L1 for everyone: keep `gamedev` opt-in and rank
models by mean partial credit plus pass count instead.

`cs_coord_bam` was added the same day as the rest (it was first only planned); it is a separate task
from `cs_coord_convert` so both coordinate conventions stay covered.

**Findings along the way (2026-10-08) — analysis and status:**
1. **Pass/fail hides near-misses → partial credit, IMPLEMENTED.** qwen3.8:27b's first 8 gamedev
   tasks were 2/8 by pass/fail but scored 0.85 / 0.82 / 0.97 / 0.94 on four of the failures (1-2
   tests each). Every result now carries `test_score` (`{passed, total, score, weighted}`, see
   `lib/test_results.py`), scored from the FULL runner output — dotnet's is ~100 KB and the stored
   `error_detail` keeps only 10 KB, so per-test lines must be read before truncation. Weights are
   per task (`Task.test_weights`, test-name substring → weight, default 1); for gamedev the rule is
   core-contract tests ×2-3 (e.g. exact convergence with the server, byte parity with the JS),
   argument validation ×0.5, the rest ×1, and `test_unity_shim_sync.py` fails if a weight key
   names no test. Shown as "partial credit" in the failure detail, and as a `partial` column in
   `statistics.sh --detail` (older records re-scored, unweighted, from their stored output's
   summary line). Pass/fail stays the headline and the basis of Skill; partial credit is a
   finer signal, not a replacement — a 0.97 that doesn't compile in Unity is still unusable.
2. **IMPLEMENTED 2026-10-09: `build_errors` on every failing record** (`lib/test_results.py`
   `build_errors`/`record_build`, parsed from the full output; older records backfilled from the stored
   output): `{errors: distinct C# errors, codes: {code: n}, unity: [errors caused by Unity's rules]}`. Unity's
   rules = language newer than C# 9 (CS8773), types/namespaces missing from .NET Standard 2.1 (CS0518,
   CS0234 on `System.*`). Shown in the failure report ("did not compile: task (n errors, k from Unity's
   rules)") and as `build_errors`/`unity_errors` columns in `statistics.sh --detail`. First use: nobody
   compiles `cs_port_qr`, but gemma4:31b-qat and equinox:31b are 2 errors away (one is `>>>`), the other
   three 4; over all 27 tasks gemma4:31b-qat fails to compile 3 tasks with 8 distinct errors, the others
   5-8 tasks with 20-44. Original proposal, for the record:
   **"Doesn't compile under Unity" is worth its own metric.** Today a compile
   error is TESTS_STILL_FAIL with `test_score` null (= 0), the same as wrong logic. The Unity
   constraints already catch real model habits (`>>>` = C# 11, `System.Runtime.CompilerServices.
   Unsafe` absent on netstandard2.1). Proposal: when the post-edit test output has `error CS`
   lines, record `build_errors` (the CS codes), and flag `unity_incompatible` for language-version
   / missing-API codes (CS8773, CS8400, CS0518 `IsExternalInit`, CS0103/CS0234/CS0246 on
   framework names) vs. plain compile mistakes (CS0136, CS0173, CS1061...). Cheap, same parse
   point as partial credit.
3. **Port 8080 collision with llm-service-provider's gateway — FIXED both ways.** The guard refuses
   any HTTP answer (the gateway's 503 slipped through before), and with the user's go-ahead the
   harness default moved to 8099, so runs next to the gateway need no override.
4. **No real Unity validation — OUT OF SCOPE for now.** The shim plus netstandard2.1/C# 9 catches
   language and API problems but not Unity runtime behavior (IL2CPP/AOT stripping, main-thread
   rules enforced by the engine, Unity's own Newtonsoft package version). A real check needs the
   Unity Editor on Linux (~10 GB), a Personal licence activated once, and `Unity -batchmode
   -runTests` with the Unity Test Framework against a project template that copies these sources
   in. Worth it only if gamedev results start driving real Unity decisions.
5. **SOLVED 2026-10-12 (GPU clocks dropping to P8 mid-decode, see Known Issues).** **gpt-oss:120b decodes at ~9-12 tok/s on gamedev tasks** (3×24 GB, all on GPU) vs ~70 on
   short-prompt coding tasks. The harness's tok/s is decode-only (llama-server's
   `predicted_per_second`), so this is not prompt processing. It matches this model's historical
   ~10 tok/s on `csv_nordic_property` (also a ~6k-token prompt), so it is a reproducible long-prompt
   decode slowdown on this rig, not a fault in this run; the cause (3-way split at deeper KV,
   q8_0 KV, reasoning length) is NOT established. Wall times per gamedev task: 3-12 min.
6. **Weak tests found by real model runs, not by reference/mutant validation** — fixed (rotation
   axis parallel to the test vector; prediction compared only after settling). Lesson recorded:
   a model's wrong-but-plausible answer is a better test of the test than a hand-made mutant.
7. **Stale results** from pre-fix task versions moved to `output/stale/` so `statistics.sh`
   (which reads every `output/*.json`) doesn't mix them in. Do the same after any future task fix
   that changes outcomes.
8. **Context/budget defect, FIXED 2026-10-08 (sweep 4):** the two Node tasks had no `num_ctx` and ran
   at the 8192 default, so thinking models (qwen3.6:35b-A3B, noctrex-qwen3.6:35b, quest:35b) were cut
   off mid-file (NO_BLOCKS, finish=length); three C# tasks had `min_predict=8000` and truncated quest
   and gpt-oss:20b mid-reasoning. All 9 tasks now use `num_ctx=24576` + `min_predict=12000`, guarded by
   `test_context_fits_prompt_plus_thinking_budget`; the 6 affected (model, task) pairs were re-run.
   **All 6 still failed at the full 12000 tokens**, and for a genuine reason: the Qwen3.6-A3B family
   and quest:35b open BEGIN_FILE, then reason INSIDE the code as comments ("// Actually, let me
   restart the implementation...") until the budget runs out; gpt-oss:20b loops "Ok. Let's
   implement." The fix removed the harness limit; what remains is model behavior (in-code reasoning
   loops), which more budget would not cure.
9. **qwen3.8-flash-next is ~2× slower than documented on this rig now — OPEN.** Gamedev decode ~4.5 tok/s;
   the control `python_hashmap` run gave 10.6 tok/s against the documented 23.0 on the same pinned
   `67a17c17c` and the same `3x24gb.txt` config (no concurrent I/O, 77 GB RAM free — I first wrongly
   blamed a concurrent download). So there are two effects: a rig-level ~2× slowdown since the
   2026-09-03 measurement, and a further ~2× at gamedev's `num_ctx=24576` (with `--fit`, a bigger KV
   cache leaves fewer experts in VRAM). Leading hypothesis for the first, untested: the binary was
   rebuilt with `GGML_CUDA_GRAPHS=ON` (added to build-llama.sh 2026-09-04), while the 23 tok/s
   number predates that flag. Test: rebuild 67a17c17c with `-DGGML_CUDA_GRAPHS=OFF` (~25 min), re-run
   the control. Capability results are unaffected (byte-identical re-run).
   **Update 2026-10-09:** a same-hour pin control gave 5.2 tok/s (vs 10.6 the day before) while
   master `8a1a9b512` gave 14.4 on the same output — the pin's speed is itself unstable here, so treat
   every single flash-next speed number on this rig as provisional until repeated.
   **SOLVED 2026-10-12: the same GPU power-state drop as finding 10.** With the core clock locked
   (`nvidia-smi -lgc 1500,2500`) the pinned `67a17c17c` gives python_hashmap 27.2, python_expr_eval 27.6,
   python_safe_div 31.2 tok/s (all PASS, `output/flashnext-clocklock.json`), above the documented 23. The
   GGML_CUDA_GRAPHS hypothesis is moot, and the 2026-10-09 "pin vs master" speed comparison was measured
   with the GPUs downclocking, so it says nothing about the binaries.
10. **gpt-oss:120b hangs intermittently on 3×24 GB, and its long answers run at ~10 tok/s — OPEN,
   2026-10-09.** During the multi-GPU phase two of the first 13 gamedev tasks hung: the GPUs went idle
   (~20 W, 0% on GPU1/2) while llama-server's main thread spin-waited in `cudaStreamSynchronize` inside
   the scheduler's cross-GPU copy (`ggml_backend_sched_graph_compute_async` →
   `ggml_backend_cuda_buffer_set_tensor`, perf with DWARF unwinding), until the 2,400 s client timeout
   (TOOL_ERROR, 0 tokens). Separately, decode speed follows answer length, not prompt length (48k-token
   prompt still 53 tok/s; answers past ~2,000 tokens ~10 tok/s). perf and gdb are installed since that
   evening (`perf` is the `linux-perf` binary on Ubuntu 26.04; gdb attach needs `ptrace_scope=0`). Full
   evidence, hypotheses and test plan: `docs/gpt-oss-120b-speed-debug-plan.md`.
   **Run result (2026-10-10 01:30):** 3 hangs in 44 requests (`cs_mesh_winding`, `cs_light_port`,
   `cs_predict_reconcile`, each TOOL_ERROR at 2,400 s, 0 tokens) — about one in nine of the long
   gamedev answers, none of the 17 short diag answers. Gamedev 12/27 passed (first-ever pass of
   `cs_coord_convert`; also `cs_tick_interp`, `cs_ws_client`), diag 15/17. The three hung tasks need a
   re-run on a fixed config before they count. `ptrace_scope=0` set by the user 2026-10-10 for P1.
   **P1 captured (02:26–03:02): not gpt-oss-specific.** deepseek-r1:32b (2×24 GB, `tensor_split 1,1`) hung
   on 4 of 17 diag answers; all three gdb dumps show the same stack — a scheduler host→device copy
   (`ggml_backend_cuda_buffer_set_tensor` → `cudaStreamSynchronize`) spinning in the WSL `libcuda.so` with
   every other thread asleep and the GPUs idle. Models that answer briefly never hung on the same split
   configs. A lost copy completion in the WSL GPU path, hitting any split model with long answers.
   Next: deepseek-r1:32b split vs single-GPU control (plan P2b), driver 610.88 noted.
   **P2b done (2026-10-12, after a reboot, machine quiet):** single GPU 0 hangs in 51 answers; split 2 in 51,
   both before the reboot, then 0 in 34. gpt-oss:120b's three hung tasks re-ran on 3×24 GB with no hang
   (`cs_light_port` and `cs_predict_reconcile` PASS, `cs_mesh_winding` FAIL; gamedev now 14/27,
   `output/gamedev2-rerun-gptoss.json`). The split alone does not reproduce the hang on a fresh, quiet
   machine; the lead is concurrent GPU work (the Unity builder's Windows players) or driver state after long
   uptime. qwen3.8-flash-next's two re-ran clean too (`cs_port_helm` PASS 41/41 — second model ever; `cs_light_port`
   NO_BLOCKS, stopped at 756 tokens without END_FILE, its known format habit; `gamedev2-rerun-flashnext.json`).
   Until that is settled, run multi-GPU benchmarks only on a quiet machine.
   **Speed cause found (P2, 2026-10-12): GPU power management.** During a multi-GPU layer-split decode each GPU
   idles while the others compute, and the driver drops it to P8 (210 MHz core, 405 MHz memory) mid-answer
   ("Idle" clock reason, no thermal/power slowdown), so decode decays within an answer: gpt-oss:20b 3-way 159 →
   20 tok/s vs flat 197 on one GPU; qwen3-30b 3-way 128 → 18; 2-way mild; dense deepseek-r1:32b flat. Not
   llama.cpp (graphs, KV type, master, pipeline parallelism all ruled out). Fix to test: "Prefer maximum
   performance" in the NVIDIA Control Panel or `nvidia-smi -lgc` from an admin Windows shell. Multi-GPU speed
   numbers on this rig are affected. Detail: `docs/gpt-oss-120b-speed-debug-plan.md`.
   **FIXED by locking the core clock** (`nvidia-smi -lgc 1500,2500`, admin Windows shell, lost on reboot):
   gpt-oss:120b 3×24 GB on 4,000-token answers 9.8 → 69.5 tok/s (flat ~69 from 500 tokens), prefill 630 → 847.
   **Locking the memory clock too** (`nvidia-smi -i 0 -lmc 10501,10501; nvidia-smi -i 1,2 -lmc 9751,9751`, 2026-10-12):
   **96.6 tok/s** on 4,000-token answers (+39%), flat from 250 tokens; prefill unchanged. Cost: the cards then idle in
   P0 at ~49 W (4090) and ~115-122 W (3090s), ~290 W of idle heat, so lock memory for benchmark sessions only and
   undo with `nvidia-smi -rmc` afterwards (the core lock costs little at idle). qwen3.8-flash-next (`--fit`, 3 GPUs) gains
   less: 28.3 → 33.1 tok/s over all of gamedev + diag (45 min instead of 93), identical answers (step 3).
   **Full default profiles with the core lock (night 2026-10-13, `output/night-full-*.json`):** gpt-oss:120b 36/39 at
   80.9 tok/s in 15 min (fails csv_nordic_property and — inside the full run — node_paratrooper, which passes 3/3 on its
   own and in the spot set: request order matters for that one, via the server's prompt cache); qwen3.5-122b:a10b
   36/39 at 43.5 (fails node_paratrooper, multihop_chain_5); laguna-s-2.1:118b-iq4 36/39 at 65.4 (fails
   python_config_loader, node_paratrooper). context_256k is SKIPPED_CTX for all three.

**Second-wave results, single GPU (2026-10-09, `output/gamedev2-*.json`).** All 23 gamedev tasks on the
four single-GPU leaders, plus qwen3.8:27b run separately the same evening (`gamedev2-B-qwen38.json`) (single RTX 4090, `models/24gb.txt` / `default.txt` for qwen3.6:27b), plus the 17
`diag_*` questions on all 19 single-GPU models. Same cell legend as the first-wave table; `ed` = edited a
file it may not edit. `cs_reconnect_policy` is from the re-run after its test fix (below).

| Task | equinox:31b | qwen3.6:27b | gemma4:31b-qat | qwen3.8:27b | gemma4:26b-qat | pass |
|---|---|---|---|---|---|---|
| `cs_coord_convert` | 0.74 | 0.74 | 0.74 | 0.74 | 0.74 | 0/5 |
| `cs_coord_bam` | **P** | **P** | **P** | **P** | 0.47 | 4/5 |
| `cs_port_movement` | **P** | **P** | **P** | cc | **P** | 4/5 |
| `cs_port_heightmap` | 0.83 | 0.83 | **P** | 0.83 | ed | 1/5 |
| `cs_port_webaudio` | **P** | **P** | **P** | **P** | nb | 4/5 |
| `cs_tick_interp` | 0.92 | cc | 0.92 | 0.31 | cc | 0/5 |
| `cs_ws_abort_reconnect` | **P** | **P** | **P** | **P** | 0.83 | 4/5 |
| `cs_ws_client` | 0.59 | cc | 0.97 | cc | cc | 0/5 |
| `cs_primitive_compose` | cc | 0.06 | ed | 0.06 | 0.06 | 0/5 |
| `cs_input_last_pressed` | **P** | **P** | **P** | **P** | 0.92 | 4/5 |
| `cs_mesh_winding` | nb | 0.57 | nb | cc | nb | 0/5 |
| `cs_light_port` | **P** | **P** | **P** | **P** | 0.66 | 4/5 |
| `bash_accept_matrix` | **P** | **P** | **P** | **P** | **P** | 5/5 |
| `bash_timeout_kill` | 0.67 | **P** | 0.67 | **P** | 0.00 | 2/5 |
| `bash_kill_by_port` | **P** | **P** | **P** | **P** | **P** | 5/5 |
| `cs_main_thread_dispatch` | nb | 0.77 | 0.77 | 0.77 | cc | 0/5 |
| `cs_protocol_codec` | 0.90 | 0.97 | cc | 0.97 | 0.94 | 0/5 |
| `cs_snapshot_interp` | cc | cc | cc | cc | cc | 0/5 |
| `cs_predict_reconcile` | **P** | **P** | **P** | **P** | **P** | 5/5 |
| `node_room_authority` | 0.95 | 0.95 | **P** | 0.95 | 0.89 | 1/5 |
| `node_seat_reconnect` | **P** | **P** | **P** | 0.94 | 0.94 | 3/5 |
| `crossplay_statehash_parity` | 0.92 | 0.92 | 0.92 | cc | 0.84 | 0/5 |
| `cs_reconnect_policy` | **P** | **P** | **P** | **P** | 0.89 | 4/5 |
| **pass / mean partial** | 11/23 / 0.76 | 12/23 / 0.77 | 13/23 / 0.78 | 10/23 / 0.68 | 4/23 / 0.53 | |

**Diagnosis questions (17), single-GPU models:**

| Model | diag | wrong (nb = no answer file: ornith:1.0-35b answered in prose, tiel-coder returned nothing) |
|---|---|---|
| noctrex-qwen3.6:35b | 17/17 | — |
| gemma4:31b-qat | 16/17 | mirror_audit |
| qwen3.6:27b | 16/17 | mirror_audit |
| ornith:1.5-35b | 16/17 | timeout_ignored |
| qwopus3.6:35b | 16/17 | linux_receive_stall |
| qwen3.8:27b | 16/17 | mirror_audit |
| equinox:31b | 15/17 | timeout_ignored, mirror_audit |
| ornith:1.5-9b | 15/17 | timeout_ignored, wire_codes |
| gemma4:26b-qat | 15/17 | unity_licence, mirror_audit |
| tiel-coder:35b | 15/17 | gamma_project (nb), timeout_ignored |
| qwen3-coder-rtpurbo:30b | 14/17 | ws_abort, signin_url, mirror_audit |
| devstral-small-2 | 14/17 | ws_abort, signin_url, mirror_audit |
| gpt-oss:20b | 13/17 | ws_abort, signin_url, timeout_ignored, mirror_audit |
| ornith:1.0-35b | 13/17 | emission_keyword (nb), timeout_ignored, wire_codes (nb), mirror_audit (nb) |
| qwen2.5-coder:32b-q4 | 13/17 | lambert_shader, signin_url, wsl_mirrored_localhost, mirror_audit |
| qwen3.5:35b | 12/17 | emission_keyword, emission_hdr, timeout_ignored, wire_codes, wsl_mirrored_localhost |
| quest:35b | 12/17 | emission_keyword, emission_hdr, timeout_ignored, wire_codes, wsl_mirrored_localhost |
| qwen3-30b:2507 | 11/17 | emission_keyword, lambert_shader, signin_url, timeout_ignored, linux_receive_stall, mirror_audit |
| glm4.7-flash | 8/17 | ws_abort, emission_keyword, lambert_shader, unity_licence, signin_url, timeout_ignored, linux_receive_stall, float_rubberband, wire_codes |

Per question: everyone right on `css_border_tint`, `headless_segfault`, `mirror_scene`, `pkill_self`;
hardest `mirror_audit` 8/19 and `timeout_ignored` 9/19 (7 models picked "timeout counts CPU time").

**What the single-GPU evaluation says:**
- **The MC set is easy for most models** (median 15/17). It separates the bottom (glm4.7-flash 8/17, the
  qwen3-30b/3.5-35b/quest A3B group 11-12) but not the top. Four questions discriminate nothing; harden or
  replace them before treating `gamedev_diag` as a ranking.
- **Knowing is not doing:** all 19 answer `mirror_scene` (the z mirror's rotation rule) correctly as MC,
  while every model in both waves gets the quaternion mirror wrong in code (`cs_coord_convert` 0.74 for all
  four leaders again). A diag pass doesn't predict the coding result.
- **Leaders:** gemma4:31b-qat 13/23 (0.78), qwen3.6:27b 12/23 (0.77), equinox:31b 11/23 (0.76) — close;
  qwen3.8:27b 10/23 (0.68: five compile failures, incl. C# 11 `>>>` (CS8773) on the parity task, the same habit 7 first-wave runs showed);
  gemma4:26b-qat drops to 4/23 (0.53) on the new tasks (compile errors, in-code loops, extra files), so
  the first wave's "best quality per second" call does not hold for this harder set.
- **Hardest new tasks:** `cs_primitive_compose`, `cs_mesh_winding`, `cs_ws_client`, `cs_tick_interp` 0/4.
  Causes: Euler angles passed in radians (`Quaternion.Euler` takes degrees), Unity APIs the shim lacks
  (`MeshFilter`/`AddComponent`), in-code reasoning loops on the icosahedron's face table, half-turn tie
  outside the stated range, compile errors. Easiest: `cs_port_movement`, `bash_accept_matrix`,
  `bash_kill_by_port`, `cs_predict_reconcile` 4/4.
- **One test defect found and fixed:** `cs_reconnect_policy` decoded the token with
  `Uri.UnescapeDataString`, so gemma4:31b-qat's `with+space` failed although the CarrierDominion server reads
  it with `URLSearchParams` (`+` = space). The test now decodes like the server; unescaped tokens still
  fail. The four pairs were re-run; old records in `output/stale/`. Every other failure was checked and is
  a model error (truncations are reasoning loops, not budget: the reference `Meshes.cs` is ~2,500 tokens).
- **Shim growth shifts first-wave results:** the C# prompts include the shim, which grew today, and a few
  first-nine cells moved (equinox `cs_main_thread_dispatch` P→nb loop, qwen3.6:27b P→0.77). Compare waves
  per task with that in mind.

**Third-wave results, single GPU (2026-10-09 night, `output/gamedev2-B-new4-*.json`, `gamedev2-B-rt-*.json`).**
The four separating tasks on the five single-GPU leaders, and the combined score over all 27:

| Task | gemma4:31b-qat | qwen3.6:27b | equinox:31b | qwen3.8:27b | gemma4:26b-qat |
|---|---|---|---|---|---|
| `cs_port_qr` | cc | cc | cc | cc | cc |
| `cs_port_helm` | **P** | cc | cc | cc | cc |
| `cs_snapshot_coalesce` | 0.89 | cc | 0.89 | **P** | 0.22 |
| `crossplay_ws_roundtrip` | 0.64 | 0.36 | cc | cc | cc |

| Model | 23 tasks: pass / partial | +4 new: pass / partial | all 27: pass / partial |
|---|---|---|---|
| gemma4:31b-qat | 13/23 / 0.78 | 1/4 / 0.63 | 14/27 / 0.76 |
| qwen3.6:27b | 12/23 / 0.77 | 0/4 / 0.09 | 12/27 / 0.67 |
| equinox:31b | 11/23 / 0.76 | 0/4 / 0.22 | 11/27 / 0.68 |
| qwen3.8:27b | 10/23 / 0.68 | 1/4 / 0.25 | 11/27 / 0.61 |
| gemma4:26b-qat | 4/23 / 0.53 | 0/4 / 0.06 | 4/27 / 0.46 |

- **They separate.** Over the first 23 the top three were within 0.02; over 27, gemma4:31b-qat leads clearly
  (0.76) ahead of equinox:31b (0.68), qwen3.6:27b (0.67) and qwen3.8:27b (0.61). Only gemma4:31b-qat passes
  `cs_port_helm` and gets past half of `crossplay_ws_roundtrip`.
- **Mostly through compiling under Unity's rules:** 13 of the 20 results don't compile — C# 11 `>>>` again
  (two models on `cs_port_qr`), the JS's two `const wanted` in one function copied into C# (CS0136, three
  models on `cs_port_helm`), missing usings, duplicate members. `cs_port_qr` compiles for nobody, so it
  ranks no one yet; the compile-error metric (finding 2) would show where each model stands on it.
- **One task fix:** `crossplay_ws_roundtrip` referenced no JSON library and didn't say so; three models used
  `System.Text.Json`, which netstandard2.1 and Unity lack. It now references Newtonsoft (Unity's package,
  what the builder's client uses) and the description says so; all five re-run, old records in
  `output/stale/`. The other failures are genuine: a dropped connection never noticed (gemma4:31b-qat),
  acks never read (qwen3.6:27b), a discarded view parsed anyway (`cs_snapshot_coalesce`, two models).

**Multi-GPU results (2026-10-09/10 night, `output/gamedev2-C-*.json`, `gamedev2-A-*.json`).** Hung tasks
(TOOL_ERROR at 2,400 s, finding 10) are left out of the comparisons; they are not capability results.

| Model | config | gamedev | non-hung pass / partial | hung | diag |
|---|---|---|---|---|---|
| gpt-oss:120b | 3×24 GB | all 27 | 12/24 / 0.71; with the 2026-10-12 re-runs 14/27 (light_port, predict_reconcile PASS; mesh_winding FAIL) | (all three re-ran clean) | 15/17 |
| qwen3.8-flash-next | 3×24 GB | the 18 newer | 6/16 / 0.58; with the 2026-10-12 re-runs 7/18 (port_helm PASS 41/41; light_port NO_BLOCKS) | (both re-ran clean) | 17/17 |

Same task sets, mean partial credit (pass count): on flash-next's 16 completed tasks — gemma4:31b-qat
0.76 (8), gpt-oss:120b 0.73 (10), equinox:31b 0.68 (7), qwen3.6:27b 0.61 (8), qwen3.8:27b 0.58 (8),
qwen3.8-flash-next 0.58 (6), gemma4:26b-qat 0.37 (3); on gpt-oss's 24 — gemma4:31b-qat 0.77 (12),
gpt-oss:120b 0.71 (12), equinox:31b 0.68, qwen3.6:27b 0.65, qwen3.8:27b 0.61.
- **laguna-s-2.1:118b-iq4, the 19 newer tasks (3×24 GB, 2026-10-13, `output/t5-laguna-gamedev19.json`):** 6/19, partial
  0.56 (on the same 19: gemma4:31b-qat 11/19 0.70, gpt-oss:120b 9/19 0.73, equinox:31b 0.63, qwen3.6:27b 0.59,
  flash-next 0.57). With the first nine: **8/28, partial ~0.56, the weakest of the 3×24 GB models.** Passes `cs_ws_client`
  (only gpt-oss also does) but fails `bash_kill_by_port` (everyone else passes) and does not compile five C# tasks. Not a
  gamedev candidate; its config stays as is (the 256k recipe is in its table row).
- **gemma4:31b-qat split across 2×24 GB (night 2026-10-13):** gamedev 16/28 (partial 0.74), diag 19/21, no stall;
  two tasks flip to PASS against single GPU (`cs_snapshot_coalesce`, `cs_main_thread_dispatch`) — the cross-GPU
  sensitivity, in the helping direction. The single-GPU leader holds when split.
- **The single-GPU gemma4:31b-qat matches the 3×24 GB gpt-oss:120b on the harder tasks** (gpt-oss passes
  slightly more, gemma scores higher partial credit), while the first nine tasks had gpt-oss (0.94) and
  flash-next (0.93) clearly on top. flash-next drops to qwen3.8:27b's level on the newer tasks.
- gpt-oss:120b is the first model to pass `cs_coord_convert` (the quaternion mirror every other model gets
  wrong), and passes `cs_tick_interp`, `cs_ws_client`, `cs_snapshot_coalesce`.
- **Diag (17), all 27 models:** 17/17 laguna, qwen3.8-flash-next, noctrex-qwen3.6:35b, qwen3.6:35b-A3B;
  16 for seven models incl. qwen3.5-122b:a10b, gemma4:31b-qat, qwen3.8:27b, qwen3.6:27b; down to glm4.7-flash
  8. The 2×24 diag run: qwen3.6:35b-A3B 17, qwen3.5:27b 16, qwen3-coder:30b-1m 13, deepseek-r1:32b 11
  (4 of its 6 misses are hangs). Still too easy at the top to rank the leaders.
- **Diag sets are a floor check, not a ranking (user's decision 2026-10-14).** Over all records only five of the 39 questions
  separate the top ten models (`diag_white_flash_shot`, `diag_mirror_audit`, `diag_timeout_ignored`, `fdiag_smart_app_control`,
  `fdiag_fill_culling`); the 12 "harder" ones added since 10-12 did not help. They still catch weak models. Rank leaders on code.

**Standings in order-independent mode (2026-10-15/16; same mode for every row, so these supersede the mixed table below
for the leaders).** Gamedev = the 28 older tasks, ranked by mean partial credit; new 4 = the fourth wave
(`t17-new4-*`); one RTX 4090 except gpt-oss/flash-next/swift (3×24 GB, clocks locked):

| Model | gamedev 28 partial (ranks) | pass | new 4: pass, partial | source |
|---|---|---|---|---|
| gpt-oss:120b | 0.86 | 20/28 | 1/4, 0.76 | `t16-gptoss` |
| gemma4:31b-qat | 0.73 | 12/28 | 2/4, 0.75 | `t15-gamedev-gemma31-1gpu` |
| qwen3.6:27b | 0.67 | 12/28 | 1/4, 0.49 | `t15-gamedev-qwen36-1gpu` |
| equinox:31b | 0.66 | 13/28 | 2/4, 0.62 | `t15-gamedev-equinox-1gpu` |
| qwen3.8-flash-next | 0.62 | 12/28 | 1/4, 0.37 | `t16-flashnext` |
| swift-1.5-flash-next | 0.61 | 11/28 | 2/4, 0.72 | `t16-swift15` |
| qwen3.8:27b | 0.61 | 11/28 | 2/4, 0.70 | `t17-qwen38-gd32` (clean; the overlapped `t16-qwen38` gave the same answers) |
| qwen3.8:27b-nvfp4-mix | 0.56 | 9/28 | 2/4, 0.66 | `t16-nvfp4mix` |
| gemma4:12b-qat (2026-10-22) | 0.32 | 3/28 | 1/4, 0.72 | `t26-gd-fe-gemma12` |

Against each model's earlier records: the single-GPU ones barely move (qwen3.8:27b and nvfp4-mix identical), the multi-GPU
ones swing — gpt-oss:120b +6 passes (14→20, 0.80→0.86), swift-1.5 -5 (16→11, 0.71→0.61), flash-next ±1 — the
split/boot sensitivity, not a mode effect alone. gpt-oss:120b now leads clearly.

**Standings, all gamedev records to 2026-10-15** (latest valid record per model × task; stalled/TOOL_ERROR left out;
**ranked by partial = mean weighted partial credit over the tasks run** (user's rule, 2026-10-15: pass counts move ±2 between
run conditions, so they are secondary); most models have only the first nine; fastengine = all 16 tasks
on net10.0, `t9-fe16-*`/`t13-fe-*`, diag out of 18):

| Model | gamedev partial (ranks) | gamedev pass | diag | gamedev split 2×24 (2026-10-13/15) | fastengine 16 |
|---|---|---|---|---|---|
| gpt-oss:120b (3×24) | 0.80 | 13/28 | 18/21 | — | 7/16, 0.74 |
| gemma4:31b-qat (1 GPU) | 0.74 | 16/28 | 19/21 | 16/28, 0.74 | 7/16, 0.74 |
| swift-1.5-flash-next (3×24) | 0.71 | 16/28 | 20/21 | — | 7/16, 0.68 (diag 18/18) |
| qwen3.6:27b | 0.67 | 12/28 | 20/21 | 14/28, 0.70 | 2/16, 0.51 |
| equinox:31b | 0.66 | 11/28 | 19/21 | 13/28, 0.70 | 5/16, 0.49 |
| qwen3.8-flash-next (3×24) | 0.65 | 12/28 | 20/21 | — | 7/16, 0.66 |
| qwen3.8:27b | 0.61 | 11/28 | 19/21 | — | 4/16, 0.47 |
| qwen3.8:27b-byteshape (2026-10-15) | 0.57 | 9/28 | 19/21 | — | 2/16, 0.58 (diag 17/18) |
| laguna-s-2.1:118b-iq4 (3×24) | 0.56 | 8/28 | 17/17 | — | — |
| qwen3.8:27b-nvfp4-mix (2026-10-14) | 0.56 | 9/28 | 19/21 | — | 6/16, 0.60 |
| qwen3.5-122b:a10b (3×24, 2026-10-14) | 0.48 | 8/28 | 19/21 | — | 4/16, 0.52 (diag 15/18) |
| gemma4:26b-qat | 0.46 | 4/27 | 15/17 | — | first four only: 0/4, 0.29 |
| qwen3-next:80b (3×24, 2026-10-14) | 0.33 | 1/28 | 15/21 | — | — |
| qwen3.5:27b | 0.59 | 3/9 | 16/17 | — | — |
| everything else (A3B MoE, coder fine-tunes, glm4.7-flash, deepseek-r1, gpt-oss:20b) | 0.04-0.54 | 0-2/9 | 8-17 | — | first four only: ≤0.51 |

Mixed run modes in this table: most rows are the old server defaults; the split column, the 2026-10-14/15 rows and these
one-GPU order-independent re-runs (2026-10-15, `t15-gamedev-*-1gpu`) are not: equinox:31b 13/28 (0.66), qwen3.6:27b 12/28
(0.67), gemma4:31b-qat 12/28 (0.73). Cells move ±2 between modes — compare partial credit, and like with like.

Run 2026-10-14: `qwen3.8:27b-nvfp4-mix` 9/28 (0.56, below its Q4_K_M sibling's 0.61); `swift-1.5-flash-next` on the
19 newer tasks 10/19 (0.66), 16/28 overall (~0.71, ties gemma4:31b-qat on passes; 4 C# tasks do not compile), diag 20/21.
Also 2026-10-14 (3×24 GB, order-independent mode): `qwen3.5-122b:a10b` on the 19 newer tasks 6/19 (0.42; 5 do not compile,
3 NO_BLOCKS), 8/28 overall (0.48), diag 19/21, 47 tok/s; `qwen3-next:80b` 1/28 (0.33; 8 do not compile, only
`cs_port_movement` passes), diag 15/21 (the only model to miss `pkill_self`), 73 tok/s (`output/t11-gamedev*-*.json`). Neither
is a gamedev candidate. Not run on gamedev yet: coder A3B entries
(`qwen3-coder:30b*`, `qwen2.5-coder:14b`) skipped as a class that scores ≤0.44. GLM-5.3-Flash (GLM5-Next, master
only, smallest GGUF 87 GB IQ1_S) would need flash-next-style paging on 72 GB; not downloaded.

**Gamedev backlog (2026-10-08) — suggested next tests and model runs, NOT built/run yet.** The user
will supply their team's specific Unity needs (pipeline, target platforms, which systems agents will
write); re-prioritise this list against that before building anything. Each test idea names the gap
in the current tasks it would close.

*Third wave, proposed from the builder's review (2026-10-09), in priority order — NOT built yet:*
1. **DONE 2026-10-09 (`crossplay_ws_roundtrip`).** **Node ↔ C# WebSocket round trip (L5)**: a real Node authority (stdlib only, its own minimal RFC 6455
   upgrade) and a dotnet client in one test: drop the connection, check reconnect, seat reclaim with the
   token and message order. Two runtimes per test command.
2. **DONE 2026-10-12 (`cs_fake_null`).** **Fake null and lifecycle (L4)**: shim gains `Object.Destroy` (deferred to frame end), Unity's
   overloaded `==` on destroyed objects, `?.`/`??` that bypass it, and a frame driver for
   Start/Update/LateUpdate order (camera after positions, labels after camera). From their D10 incident.
3. **DONE 2026-10-09 (`cs_port_qr`).** **QR port parity (B06, L4)**: byte mode, level M, versions 1-10, module-for-module against the JS
   library (mask penalties; 16-bit length field from version 10).
4. **DONE 2026-10-09 (`cs_snapshot_coalesce`).** **Snapshot coalescing with event merging (C08/C11, L3)**: newest view per frame, every skipped view's
   events delivered once and in order.
5. **DONE 2026-10-16 (`cs_css_alpha_linear`; graded against Chromium's pixels instead of the builder's measurements).** **CSS alpha for linear blending (F11, L4)**: numeric, against their measured pixels.
6. **DONE 2026-10-09 (`cs_port_helm`).** **Command layer port (G02, L2)**: guards, clamps, unchanged values not resent, `{type:'command'}` wrapper.
7. **DONE 2026-10-16 (`cs_test_movement`).** **Mutation-killing tests (H02/H03, L4)**: the model WRITES tests for a given port; graded by how many
   hidden mutants its tests kill (a new grading mode for the harness).
8. **Flex-wrap / inline-block layout (F06/F13, L3)** and **pixel diagnosis (E05/L01)**, numeric or MC.
Dropped on their advice: coroutines, IL2CPP/AOT (item 4 below).

*Suggested tests (2026-10-08 list):*
1. **DONE 2026-10-09** (`cs_port_movement`, `cs_port_heightmap`, `cs_port_webaudio`, `cs_tick_interp`).
   **Port a real engine module JS→C# with parity fixtures** (e.g. boombrawl `shared/movement.mjs`,
   Fireline `client/js/interpolator.js`, CarrierDominion `shared/fixed.js`): closest to the actual
   native-port work; reuses the `crossplay_statehash_parity` fixture pattern (JS generates, C# must
   match). Gap: today's ports are re-implementations of patterns, not of the user's own code.
2. **DONE 2026-10-16 (`cs_fixed_timestep`).** **Frame-rate-independent fixed timestep** (accumulator; the same simulation result at 30, 60 and
   144 fps render rates; the design doc's "display frame rate must not alter gameplay"). Gap: no task
   exercises the tick-vs-frame split.
3. **DONE 2026-10-16 (`cs_interp_alloc_free`).** **Allocation-free hot path**: an Update-style method whose test asserts zero managed allocations
   (`GC.GetAllocatedBytesForCurrentThread` before/after) — the GC-pressure point in the port-strategy
   doc. Gap: nothing measures performance hygiene.
4. **DROPPED 2026-10-09 (builder: both their builds use Mono).** **IL2CPP/AOT-safe code**: banned-API scan (reflection, `dynamic`, `System.Reflection.Emit`,
   `Activator.CreateInstance` on open generics) plus compile — Unity's player builds strip/AOT-compile.
5. **PARTLY DONE 2026-10-09**: the shim now has Transform/GameObject, Mesh, Color, Input/KeyCode and a
   MonoBehaviour base (used by `cs_primitive_compose`, `cs_mesh_winding`, `cs_light_port`,
   `cs_input_last_pressed`); no lifecycle driver or coroutines yet.
   **Unity lifecycle knowledge**: extend the shim with a fake MonoBehaviour driver (Awake → OnEnable
   → Start → FixedUpdate/Update/LateUpdate ordering, coroutines via `IEnumerator`/`yield`, `LayerMask`
   bitmasks). Gap: the nine tasks test C# for Unity, not Unity itself.
6. **PARTLY DONE 2026-10-09**: `cs_ws_client` runs a real RFC 6455 client against a scripted loopback
   server; a Node authority in the same test is still open.
   **Cross-play integration (L6)**: a real WebSocket round trip between a Node authority and a C#
   client (`ClientWebSocket`), including reconnect — the design doc's actual acceptance test. Heavier:
   two runtimes in one test command.
7. **DONE 2026-10-09 (`build_errors`, see finding 2).** **"Doesn't compile under Unity" metric** (harness, not a task): record CS codes, flag
   language-version / missing-API ones separately (see "Findings along the way" item 2). Data so far:
   CS8773 (C# > 9) 7 times, missing-API CS0246/CS0117/CS0103 recurring.
8. **Rotation-convention canary**: keep or split out the Three.js→Unity quaternion mirror (0/27) as a
   named canary like `python_hashmap`, so a model that finally gets it right is visible.

*Run plan for the second wave (2026-10-09).* **Order changed by the user the same day: single-GPU
runs first (B on the four leaders, then A on the other single-GPU models), then an evaluation with the
user; the 2×24 GB diag runs and phase C (3×24 GB) wait for that evaluation.** Single-GPU phases are queued
behind the Swift-1.5 re-run (done 14:53) and the load check (scratchpad `runplan.sh`; outputs `output/gamedev2-*.json`). Each phase gated on the load check
and `llm-service-provider/status.sh`, via `./run.sh` (hwmonitor on). Times are rough.
- **A. Breadth, cheap — `gamedev_diag` on all 27 models** (17 one-letter answers each; thinking models
  still reason, ~1-3 min per model on one GPU, longer on the 3×24 GB ones). Gives a first Unity-knowledge
  ranking without the cost of code tasks, and shows whether the MC set discriminates at all (if most
  models score 13-15/15, harden or drop the easy items).
- **B. Depth on the four best single-GPU models** — equinox:31b, qwen3.6:27b, gemma4:31b-qat,
  gemma4:26b-qat on `--task-group gamedev` (all 23, which re-runs the softened `node_seat_reconnect`
  and gives first results for the 14 new tasks). ~1-2 h per model except gemma4:26b-qat.
- **C. The two 3×24 GB leaders** — gpt-oss:120b on all 23; qwen3.8-flash-next only on the 18 second- and third-wave tasks (the 14 plus `cs_port_qr`, `cs_port_helm`, `cs_snapshot_coalesce`, `crossplay_ws_roundtrip`)
  (its ~4-5 tok/s here makes a full group ~6 h+), after the queued Swift-1.5 re-run.
- **D. Triage**, as for the first wave: read every failure, fix any weak test the models expose (the
  first wave found two), then re-level with the user using both waves' pass rates.
- **E. Only then** widen B to the rest of the 27, and run the cross-GPU check below on whichever
  single-GPU models lead.

*Other suggested model runs:*
1. Cross-GPU sensitivity on the top single-GPU models (equinox:31b, qwen3.6:27b, gemma4:31b-qat) at
   2×24 GB `tensor_split=1|1` — split arity has flipped close calls before. **DONE for all three:** gemma4:31b-qat
   (2026-10-13) 16/28, equinox:31b 13/28 (0.70, single 11/28; flips `cs_ws_client`, `cs_main_thread_dispatch`), qwen3.6:27b
   14/28 (0.70, single 12/28; flips `cs_protocol_codec`, `crossplay_ws_roundtrip`) (night 2026-10-15, `output/t13-gamedev-*`).
   Each gained two passes over its old single-GPU record, but that compared modes too. **Resolved 2026-10-15** with
   single-GPU runs in order-independent mode (`output/t15-gamedev-*-1gpu.json`), passes of 28 (old 1 GPU / new 1 GPU /
   split): equinox 11/13/13, qwen3.6:27b 12/12/14, gemma4:31b-qat 14/12/16. **No consistent split gain**: the cause differs
   per model and gemma's flips go both ways (loses webaudio/helm in the new mode, regains them split). Close-call flips of
   the cross-GPU/order class; a single gamedev cell moves ±2 between conditions, so rank on partial credit.
2. The vLLM box: `qwen3.8-27b:nvfp4-next` (tp=2, 2× RTX 5060 Ti) — needs .NET 9 SDK and Node there. **Deferred (user,
   2026-10-15):** that box is busy serving vLLM and running Chromium playtests; set up .NET 9/10 + Node when it is free.
3. DeepSeek-V4.1-Flash on one or two short gamedev tasks (e.g. `cs_coord_bam`) — its model files were
   deleted 2026-10-08 to free disk, so this first needs the ~502 GB re-download — as a capability
   ceiling; expect ~1 h per task at its measured prefill/decode rates.
4. A frontier coding agent via `--export-task` on all of them, for an upper bound to set levels against.
7. **DONE 2026-10-09/10 (see the second- and third-wave results).** The second wave had no model results: run the top ~6 by
   gamedev partial credit (gpt-oss:120b, qwen3.8-flash-next, equinox:31b, qwen3.6:27b, gemma4:31b-qat,
   gemma4:26b-qat) on `--task-group gamedev gamedev_diag`, then decide the rest.
5. qwen3.8-flash-next speed root cause: rebuild `67a17c17c` with `-DGGML_CUDA_GRAPHS=OFF` and re-run
   the `python_hashmap` control (finding 9).
6. After any task change (re-levelling, softened `node_seat_reconnect` — done 2026-10-09), re-run the
   top ~6 models only, not all 27.

#### fastengine task group (`--task-group fastengine`, `fastengine_diag`, added 2026-10-12)

fastengine is the second build engine for the user's browser games: C# .NET 10 on Raylib-cs (raylib 6, GL 3.3),
a small three.js-shaped scene graph with GLSL, a canvas-2D/CSS HUD, `ClientWebSocket` against the unchanged
Node servers, bash jobs on WSL (`~/GIT/fastengine`, task list `specs/llm_evaluation_tasks.md`, first version
2026-10-12). Its game-side items repeat unityworks' list (already in `gamedev`); these groups take the
fastengine-specific items that are testable headless (no GL context, no Windows). Plan and review:
`docs/plan-2026-10-10.md` "fastengine tasks". Same validation as gamedev (stub fails, reference passes,
single-bug mutants caught, `--export-task` leaves references out); C# at **net10.0, latest C#** (not Unity).

| Task | L | Spec | Source / grading | Validation |
|---|---|---|---|---|
| `fe_three_geometry` | 5 | B01 | three 0.165's own Box/Cylinder/Cone/Sphere/Torus sources in `js/three` (MIT); fixtures from them under Node, byte-identical to the real package; 13 cases graded per case | stub 0/13, ref 13/13, 11/11 mutants. three 0.165 keeps the cone tip's degenerate triangles (later versions drop them) |
| `fe_ttf_metrics` | 4 | D02/D03 | cmap format 12/4, hmtx past numberOfHMetrics, hhea, head on the HUD's bundled DejaVu/Liberation TTFs (licences shipped); fixtures from an independent Python reader, which agrees with the C# reference adapted from fastengine's `Fonts.cs`; a synthetic font covers idRangeOffset+idDelta | stub 0/13, ref 13/13, 7/7 |
| `fe_solo_server` | 5 | E07/E08 | fastengine's real `guard.cjs` + a stand-in server (saves in 400 ms on SIGTERM; CRASH, STUBBORN); Ready once via Pump, logs, `{state}` env, Dispose lets it save then kills | stub 0/7, ref 7/7 ×2, 11/11; tests kill any server they started |
| `fe_css_color` | 4 | D05 | stub is fastengine's real `Painter.Css`; CSS Color 4 values from the spec's formulas; parse-once cache | stub 0/14, ref 14/14, 6/8 (two equivalent survivors) |
| `fe_view_math` | 5 | A12/D10 | fastengine's `App.Fit`/`Mouse`/`NextZoom`, `Painter.Ease`, `CssTransition`; ease values from an exact double-precision Bezier solve | stub 0/17, ref 17/17, 11/11 |
| `fe_socket_urls` | 3 | E10 | fastengine's `SocketUrl.cs` + `UpdateNotice.cs`: set/remove one query parameter, "protocol N required" → `<origin>/native` | stub 0/6, ref 6/6, 8/8 |
| `fe_flex_wrap` | 3 | D10 | CSS flex row with wrap, gaps, justify/align; 23 fixtures from Chromium itself (Playwright, regenerated by the guard where installed); stub is a first port without the row gap | stub 1/23, ref 23/23, 8/8 |
| `fe_bash_package` | 2 | F10 | fastengine's `scripts/package.sh` before commit 06ab93f: a missing build log inside `$(sed ... \| tail -1)` exits silently under pipefail; also takes `linux64,win64` like build.sh | stub 4/9, ref 9/9, 5/5 |
| `fe_render_order` | 5 | B06 | three r162's render path, verbatim (`js/three-r162-renderlist.js`: `WebGLRenderer.render` + `projectObject`, `WebGLRenderList`, `Frustum`, `Plane`, `Layers`, `Sphere.applyMatrix4`; not all of it applies): which list each object goes to and the order inside it (groupOrder, renderOrder, material id, NDC z of the bounding-sphere centre, id; reversed z for transparent). **Hardened twice on 2026-10-14** (7/7 then 4/5 models passed): hidden materials, multi-material meshes (one item per geometry group), sprites (own position, radius 0.7071 for culling), lines and points, a light's children, a nested Group with renderOrder 0, JS's stable sort, then **frustum culling** (planes from projection × view, sphere radius scaled by the largest axis, near/far, frustumCulled off) and **layers** (a non-matching object is skipped but its children are visited). 30 scenes from three itself (culling by three's own `Frustum`). Stub is fastengine's own `Renderer` ordering | stub 2/30, ref 30/30, 8/9 first set + 8/8 + 10/10 later mutants (perspective divide: equivalent) |
| `fe_object3d` | 5 | B02 | fastengine's `Object3D` (System.Numerics, row vectors); WorldMatrix and three's `lookAt` (camera -Z, rotated parents, straight-down and same-position cases), Rotation kept Euler XYZ. 19 scenes, 44 lookAt calls, from three r162 | stub 0/19, ref 19/19, 9/9 |
| `fe_ico_writer` | 4 | A14 | fastengine's `AppIcon.Ico` widened: PNG encoder (CRC, zlib scanlines), ICO directory (0 means 256), finding the PNGs inside an exe; graded by an independent PNG reader in the test | stub 0/8, ref 8/8, 11/11 |
| `fe_i18n` | 2 | D08 | CarrierDominion's own `client/i18n.js` + real catalogues; fixtures from it under Node. pickLang (nb/nn → no), fallback to English then the key, `{var}` filled with JS `String()` (true, null, 1e+21), OS language from LC_ALL/LC_MESSAGES/LANG, catalogue URL on the server's origin, missing key logged once. Stub is fastengine's `I18n` | stub 3/16, ref 16/16, 10/11 (default port: .NET drops it anyway) |
| `fe_session_rules` | 4 | E03/E04/E06 | A connection policy distilled from fastengine's `NetClient` + the game's message handling: refused before welcome / kicked / final close codes stop for good, halted ignored, a resync reconnects at once; seat token per server origin, never sent or saved by spectators; maxGap per connection | stub 1/9, ref 9/9, 10/12 (2 equivalent) |
| `fe_output_color` | 4 | B08/B11 | three r162's tone mapping (None/Linear/Reinhard/ACES with exposure), sRGB encode and Fog/FogExp2 on the CPU; **fixtures are pixels three itself rendered in headless Chromium** (Playwright, SwiftShader WebGL2); excerpt of three's GLSL chunks + `getParameters` + `refreshFogUniforms` | stub (fastengine's approach) 19/42, ref 42/42 within ±1, 11/11 |
| `fe_bash_stamp` | 2 | F01 | fastengine's `build_version`: both short commits, `-dirty` for edited/staged/deleted/untracked in either tree but not for ignored build output, `uncommitted` without a commit (and `-dirty` with only staged files), the game repo as a relative path with spaces or through a symlink. **Hardened 2026-10-14** after 7/7 models passed the first 9 tests | stub 8/14, ref 14/14, 5/5 first set + 5/5 hardening mutants (diff HEAD, counting ignored files, ls-files without --exclude-standard, unquoted path, describe) |
| `fe_bash_job` | 3 | H05/H07 | fastengine's worker `build.sh` reduced: clear the lane's output, work outside the tree and remove it, check every step (exit 1 build, 4 environment), manifest of zips | stub 0/7, ref 7/7, 5/9 (4 equivalent: the clear and fresh work dir make them unobservable) |
| `fe_test_css_color` | 5 | H02/H03 on fastengine (budget 20k, ctx 32k since 2026-10-17) | **the model writes the tests** for the real `CssColor` (fe_css_color's reference); hidden grader `grade.reference.d/` as in `cs_test_movement`: tests must pass on the real code, then 13 single-fault versions (4-digit hex, 8-digit alpha, rounding, 255 vs 256 percent, alpha %, case rules, negative hue, turn units, trim, cache, invalid hex, saturation clamp) | stub catches 0/13 (score 0.13), reference test set 13/13; a lightness-clamp mutant was dropped as equivalent (the final 0-255 clamp hides it) |

`fastengine_diag` (18 `fdiag_*`): A03 libraylib publish, A05 rlgl culling of 2D fills, B09 mirror target
linear/untoned, B14 premultiplied target in the HUD, C04 port the browser not the other port, C09 Chromium
font fallback on the reference box, F05 Smart App Control, G09 corrections bug or noise, H04 force-push and
`--shared` clones, H08 systemd-run expansion; added 2026-10-13: A10 WinExe crash from an LCID under
InvariantGlobalization, F09 per-RID lock file → `-dirty`, G10 worktree `ln -s` self-link → `-dirty`, D11 which media
queries a desktop port keeps; added 2026-10-14: A04 NativeAOT cross-publish, A07 quality tier from
GL_RENDERER, F04 the missing OpenGL 3.3 driver on a clean VM, H07 an unchecked clone building a leftover checkout. Wrong options use the incident's known tempting answer where it
names one; lengths balanced (correct never longest or shortest).

**Finding (2026-10-14, building `fe_render_order`): fastengine's `Renderer` does not draw in three's order.** It sorts
transparent meshes by squared distance from the camera position and opaque ones by renderOrder only; three sorts by
groupOrder, renderOrder, (opaque) material id, then the NDC depth of each mesh's bounding-sphere centre. Off-axis
transparent objects therefore blend in a different order than in the browser (the task's `off_axis_depth_not_distance`
case). Reported and confirmed, see below.
**Finding 2 (2026-10-14, `fe_output_color`): fastengine's fog colour is mixed in linear.** Its shader mixes `uFogColor`
(the linear colour) into the already sRGB-encoded fragment; three r162 converts the fog colour to the output colour space
first (`refreshFogUniforms` → `getUnlitUniformColorSpace`: sRGB on screen, linear into a render target). Distant objects
therefore fade towards a darker colour than in the browser. Spec B11's "the fog colour is linear" is the source of the
mistake. **Finding 3 (`fe_i18n`):** fastengine's `I18n.T` formats values with `Convert.ToString` (`True`, an empty string
for null, `1E+21`) where the browser's `String()` gives `true`, `null`, `1e+21`, and it never logs a missing key.
**Finding 4 (`fe_bash_job`):** the worker's `build.sh` hashes `build.log` into `manifest.json` while its `tee` is still
writing (and prints "== done" after), so the manifest's entry for build.log disagrees with the file. All four were reported 2026-10-14 and **confirmed by fastengine's coding ally as real** (its open items
#44-#47): **#47** manifest/build.log is *guaranteed* stale, not occasional (the "done" line is written after the checksums;
a host that verifies against the manifest would reject every build); **#45** fog colour, likely missed because
CarrierDominion's fog is thin, fix in both shader paths then recheck CarrierDominion's colours; **#46** i18n formatting,
real but nothing visible yet (no current string passes such values), plus the missing-key log; **#44** draw order, matters
for the RetroMultiCiv and City Grid ports (translucent water and markers); fastengine core has no multi-material meshes
and no transmission, so those parts of three's ordering do not apply there (the task still grades three's full rule).
fastengine corrected spec wording B11 and D08 to match. Their planned order: #47, #45, #46, #44, then RetroMultiCiv M0
("next, on your go").

Not built (need a GL context or Windows, or are agentic/process items): A02/A05 as code, B03-B16 rendering on a GL
context, C01 pixel comparison, the Windows-interop items, I01-I06; E04's "name saved once taken" (no such field to test).
**Moved to .NET 10 on 2026-10-14** (as fastengine itself, `6b31868`): every fe_* project targets `net10.0` and the prompt
says ".NET 10"; all 13 C# references pass and all stubs fail as before, a test pins the framework, and `preflight.sh`
warns without the .NET 10 SDK (the gamedev tests still need the .NET 9 runtime). The result table below was measured on
net9.0; the re-run on net10.0 is queued (`t9`).

**Order-independent re-run (night 2026-10-16/17, `output/t18-fe-*.json`, no stall; partial over the 16 older tasks, then
the new write-the-tests task):** gpt-oss:120b 8/16, 0.75 (was 7, 0.74); gemma4:31b-qat 5/16, 0.72 (7, 0.74); flash-next
8/16, 0.69 (7, 0.66); nvfp4-mix 5/16, 0.59 (6, 0.60); equinox:31b 4/16, 0.51 (5, 0.49); qwen3.8:27b 3/16, 0.47 (4, 0.47);
qwen3.6:27b 1/16, 0.45 (2, 0.51). Same order at the top; pass counts move ±2, partial ±0.06. **`fe_test_css_color` gave no
usable result on any of 10 models:** four wrote tests that fail on the correct parser (wrong expected values: `0.5turn` is
cyan, `#f008` alpha 136), and six produced no file — they opened the test file and kept adding tests until the 12k budget
ran out, several in repetition loops (swift-1.5 repeated one assertion; qwen3.8:27b wrote 118 near-identical variants).
Budget raised to 20k / ctx 32k for both write-the-tests tasks (2026-10-17); the six no-file pairs plus swift-1.5's
`cs_test_movement` were re-run (t19, 2026-10-17 03:42-05:07, `output/t19-*.json`). **The loops persist:** all six still
produce no file — five use the full 20k (finish=length), qwen3.8:27b stops by itself at the same 11,615 tokens mid-file.
**That is the finding:** on an open-ended "write tests" brief for code with many input variants (CssColor), these models
keep writing near-duplicate cases instead of a focused set aimed at likely faults; more budget does not cure it.
`fe_test_css_color` stays L5 (0/10 usable). swift-1.5 now finishes `cs_test_movement`, but its tests fail on the real code.

**Current: all 16 tasks on net10.0, seven models (re-run 2026-10-14 07:33-10:18, `output/t9-fe16-*.json`, after the
move to .NET 10 and the hardened 14-test fe_bash_stamp; default server settings; gpt-oss:120b and flash-next on 3×24 GB
with the core clock locked; no stall):**

| Model | geom | ttf | solo | css | view | urls | flex | pkg | order | obj3d | ico | i18n | session | color | stamp | job | pass | partial |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-oss:120b | cc | cc | 0.80 | **P** | 0.95 | **P** | **P** | 0.50 | **P** | 0.11 | **P** | 0.78 | 0.89 | 0.81 | **P** | **P** | 7/16 | 0.74 |
| gemma4:31b-qat | **P** | 0.16 | 0.80 | cc | 0.79 | **P** | **P** | 0.50 | **P** | 0.00 | **P** | 0.78 | 0.89 | 0.86 | **P** | **P** | 7/16 | 0.74 |
| qwen3.8-flash-next | cc | **P** | 0.70 | **P** | cc | nb | **P** | 0.50 | **P** | 0.05 | 0.60 | 0.78 | **P** | **P** | **P** | 0.89 | 7/16 | 0.66 |
| qwen3.8:27b-nvfp4-mix | cc | cc | 0.80 | nb | 0.89 | **P** | 0.57 | 0.50 | **P** | nb | **P** | 0.44 | **P** | **P** | **P** | 0.33 | 6/16 | 0.60 |
| qwen3.6:27b | cc | 0.58 | cc | cc | 0.89 | 0.83 | **P** | 0.50 | **P** | cc | cc | 0.50 | 0.78 | 0.74 | 0.79 | 0.56 | 2/16 | 0.51 |
| equinox:31b | cc | 0.00 | 0.00 | cc | cc | **P** | **P** | 0.50 | **P** | cc | cc | 0.78 | 0.89 | 0.69 | **P** | **P** | 5/16 | 0.49 |
| qwen3.8:27b | cc | **P** | cc | cc | 0.42 | 0.67 | cc | 0.50 | **P** | cc | cc | 0.44 | 0.78 | 0.74 | **P** | **P** | 4/16 | 0.47 |
| swift-1.5-flash-next (2026-10-15, order-independent, 30-scene order) | cc | 0.47 | **P** | 0.07 | **P** | **P** | **P** | 0.50 | **P** | 0.11 | 0.10 | 0.78 | 0.89 | **P** | **P** | 0.89 | 7/16 | 0.68 |
| qwen3.5-122b:a10b (2026-10-15, order-independent, 30-scene order) | **P** | 0.42 | 0.50 | cc | cc | **P** | cc | 0.50 | 0.47 | 0.05 | 0.80 | 0.33 | 0.67 | 0.57 | **P** | **P** | 4/16 | 0.52 |
| qwen3.8:27b-byteshape (2026-10-15, order-independent, 1 GPU) | cc | 0.32 | 0.60 | cc | 0.89 | **P** | 0.83 | 0.50 | 0.93 | cc | 0.80 | 0.72 | 0.89 | 0.74 | **P** | 0.11 | 2/16 | 0.58 |

Night 2026-10-15 (`output/t13-fe-*.json`, 3×24 GB, clocks locked, no stall): **swift-1.5-flash-next 7/16, 0.68, diag 18/18** —
passes `fe_render_order` (30 scenes; only flash-next before), `fe_solo_server` and `fe_view_math` (none of the first seven did);
**qwen3.5-122b:a10b 4/16, 0.52, diag 15/18**; qwen3.8:27b-byteshape (1 GPU, `t15-fe-byteshape`) 2/16, 0.58, diag 17/18. The
per-task line below is still over the first seven.
Per task, pass / mean partial: geom 1 / 0.14, ttf 2 / 0.39, solo 0 / 0.44, css 2 / 0.29, view 0 / 0.56, urls 4 / 0.79,
flex 5 / 0.80, pkg 0 / 0.50, order 7 / 1.00, obj3d 0 / 0.02, ico 3 / 0.51, i18n 0 / 0.64, session 2 / 0.89, color 2 /
0.83, stamp 6 / 0.97, job 4 / 0.83; 23 of 112 do not compile (36 on net9.0).
- **Run-to-run variance is large on single cells.** The same model and task flips between runs (the task order differs,
  and the default server is order-dependent, Known Issues), e.g. gpt-oss:120b went 4 → 7 passes with 8 → 2 compile
  failures, and its net9 compile errors were ordinary ones (missing usings, ambiguous `Math.Floor`, a syntax error), not
  C# 14 features. Read the partial-credit averages (±0.1 between runs) and the shared misses, not single cells.
- **Leaders:** gpt-oss:120b and gemma4:31b-qat tie (7/16, 0.74), flash-next 0.66. gemma4 is the steadiest across runs.
- **Still missed by everyone:** `fe_bash_package` (pipefail), `fe_i18n` (JS `String()`), `fe_object3d`, `fe_solo_server`,
  `fe_view_math` this time. **Was too easy:** `fe_render_order` 7/7 — hardened afterwards (27 scenes, L4; the column
  above is the 24-scene version; on the 27-scene version 4 of 5 models passed, qwen3.8:27b 24/27 on sprite depth; so it
  was hardened again: frustum culling and layers, with the whole render path verbatim instead of a trimmed excerpt, 30
  scenes). **30-scene results (2026-10-14 afternoon, order-independent mode, `output/t11-order30-*.json`):** only
  qwen3.8-flash-next passes (1.00); nvfp4-mix and qwen3.8:27b 0.93, gemma4:31b-qat and gpt-oss:120b 0.90, equinox:31b
  0.53, qwen3.6:27b does not compile. The shared miss is layers: five models return from an object whose layer the camera
  does not see instead of still visiting its children (three's children loop is outside the layer check). `fe_bash_stamp` 6/7 even hardened is kept on purpose as the **floor task**: a model
  that fails it lacks basic git/bash care (it catches qwen3.6:27b).

**Before the move (net9.0, first runs) — the same seven models:**

**All 16 tasks and 18 questions, seven models (2026-10-12..14; `output/fe-*`, `fesolo-*`, `t6-*`, `t7-*`, `t8-*`; default
server settings; gpt-oss:120b and flash-next on 3×24 GB with the core clock locked, the rest on one RTX 4090; cc = does not
compile, nb = no usable file):**

| Model | geom | ttf | solo | css | view | urls | flex | pkg | order | obj3d | ico | i18n | session | color | stamp | job | pass | partial | diag |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gemma4:31b-qat | **P** | 0.00 | 0.80 | cc | 0.37 | 0.67 | **P** | 0.50 | **P** | 0.05 | **P** | 0.78 | 0.89 | 0.86 | **P** | **P** | 6/16 | 0.68 | 17/18 |
| qwen3.8-flash-next | cc | nb | nb | **P** | cc | **P** | **P** | 0.50 | **P** | 0.21 | cc | 0.78 | 0.89 | **P** | **P** | 0.89 | 6/16 | 0.58 | 18/18 |
| equinox:31b | cc | 0.47 | cc | cc | 0.37 | **P** | 0.83 | 0.50 | **P** | cc | 0.70 | 0.72 | 0.78 | 0.69 | **P** | **P** | 4/16 | 0.57 | 16/18 |
| qwen3.8:27b-nvfp4-mix | cc | cc | 0.90 | cc | **P** | **P** | 0.43 | 0.50 | 0.46 | cc | cc | 0.72 | 0.89 | **P** | **P** | 0.33 | 4/16 | 0.51 | 17/18 |
| gpt-oss:120b | cc | cc | 0.80 | cc | **P** | **P** | cc | 0.50 | 0.58 | cc | cc | 0.78 | cc | 0.86 | **P** | **P** | 4/16 | 0.47 | 17/18 |
| qwen3.6:27b | **P** | cc | cc | cc | 0.89 | cc | 0.52 | 0.50 | **P** | cc | cc | 0.50 | 0.78 | 0.74 | **P** | 0.56 | 3/16 | 0.47 | 17/18 |
| qwen3.8:27b | cc | 0.47 | cc | cc | 0.42 | cc | 0.83 | 0.50 | **P** | cc | cc | 0.44 | 0.89 | 0.74 | **P** | **P** | 3/16 | 0.46 | 18/18 |

(`stamp` was the 9-test version; it now has 14.) Per task, pass / mean partial over the seven: geom 2 / 0.29, ttf 0 / 0.14, solo 0 / 0.36, css 1 / 0.14, view 2 / 0.58,
urls 4 / 0.67, flex 2 / 0.66, pkg 0 / 0.50, order 5 / 0.86, obj3d 0 / 0.04, ico 1 / 0.24, i18n 0 / 0.67, session 0 / 0.73,
color 2 / 0.84, stamp 7 / 1.00, job 4 / 0.83.
- **gemma4:31b-qat leads on one GPU (0.68), as on gamedev.** gpt-oss:120b, the gamedev leader, drops to 0.47 here: 8 of its
  16 answers do not compile, even without Unity's limits. Compile errors are 36 of the 112 results.
- **Shared misses, every model:** `fe_bash_package` (all fix the comma list, none the silent `pipefail` exit inside
  `$(...)`), `fe_i18n` (all keep .NET's `Convert.ToString`: `True`, empty for null, `1E+21` instead of the browser's
  `String()`), `fe_session_rules` (a "rejected" on a reconnect before its own welcome must stop; all keep the first
  connection's welcome). Checked after these runs: the references still pass, and the failures read are genuine model errors.
- **Too easy:** `fe_bash_stamp` 7/7 and the 18 diag questions (16-18/18 for everyone) rank nobody; `fe_render_order` 5/7.
  Hardest: `fe_object3d` (nobody compiles a correct lookAt; gemma4 composed world matrices in the wrong order for
  System.Numerics), `fe_ttf_metrics`, `fe_css_color`.

**Earlier, the first four tasks only (2026-10-12, `output/fe-*.json`, `fesolo-*.json`; cc = does not compile, nb =
no usable file); kept for the per-model notes below:**

| Model | geometry | ttf | solo | css | pass | partial | diag |
|---|---|---|---|---|---|---|---|
| gemma4:31b-qat | **P** | 0 (stack overflow) | 0.80 | cc | 1/4 | 0.45 | 9/10 |
| qwen3.6:27b | **P** | cc | cc | cc | 1/4 | 0.25 | 9/10 |
| qwen3.8-flash-next | cc | nb | nb | **P** | 1/4 | 0.25 | 10/10 |
| gpt-oss:120b | cc | cc | 0.80 | cc | 0/4 | 0.20 | 9/10 |
| equinox:31b | cc | 0.47 | cc | cc | 0/4 | 0.12 | 8/10 |
| qwen3.8:27b | cc | 0.47 | cc | cc | 0/4 | 0.12 | 10/10 |

- **Compile errors dominate even without Unity's limits** (15 of 24 code results): `List<>` without a using
  (the csproj has implicit usings off), ambiguous `Math.Floor` (gpt-oss, flash-next), `MathF.Clamp` (does not
  exist), a three-argument `Rgba` (the record needs four), `readonly` fields assigned, CS0136 scoping. The
  compile-and-test loop point from the Unity tasks holds for plain .NET too.
- `fe_solo_server`'s best answers (gemma4:31b-qat, gpt-oss:120b) fail exactly the lifecycle trap: Dispose kills
  the server before it saves. flash-next lost two tasks to its missing-END_FILE habit.
- **Task defect found and fixed:** the class comment did not say solo.json's entry is relative to `solo/game`; all
  six started `solo/<entry>` and timed out waiting for Ready. Comment and description fixed, all six re-run, old
  records in `output/stale/`.
- Diag: 8-10/10, too easy at the top again; `smart_app_control` (3 of 6 wrong) and `font_fallback` discriminate.
- **The other 15 single-GPU models (night 2026-10-13, `output/night-fe-*.json`): no code task passed by any.** Best
  partial: qwen3-coder-rtpurbo:30b 0.51 (geometry 0.85, css 0.71), gemma4:26b-qat 0.29, devstral-small-2 0.21; eleven
  at ≤0.14, mostly compile errors. Diag 5-9/10. The top-six ranking stands (gemma4:31b-qat 0.45 best overall).

#### fastengine GL tasks (`--task-group fastengine_gl`, added 2026-10-17)

The fastengine spec items that need a GL context, which `fastengine` left out. This rig already had Xvfb and Mesa 26.0.3
(llvmpipe: OpenGL 4.5 core; EGL surfaceless works too); a spike drew a GLSL 330 shader into a render texture and read back
exactly albedo·N·L/π gamma-encoded, identical on repeat. fastengine itself renders its core scenes the same way
(`tests/render.sh`: xvfb + llvmpipe vs three r162 in Chromium). Harness: no change to the run flow — the test command is
`env LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a … python3 -m pytest tests`; a task's `tools/SceneRunner` (one process, one GL
context, since contexts are thread-bound) draws the scenes through the model's code and saves PNGs; pytest probes them.
New: `Task.requires` → `SKIPPED_ENV` when `xvfb-run`/`dotnet` is missing (an infrastructure skip, not a failure), and a
`preflight.sh` OpenGL check. Guards: `test_gl_tasks_declare_their_display_stack` (requires + forced llvmpipe), net10.0,
references present. A test run costs ~1.5 s after the build. Plan and analysis: `docs/plan-2026-10-10.md` (2026-10-17).

| Task | L | Spec | What is tested | Validation |
|---|---|---|---|---|
| `fe_gl_screenshot` | 5 | A02 | fastengine's screenshot path: 2x render, halving with bilinear (a 2x2 box filter), upright PNG (GL's origin is bottom-left), `[Shot] path`, single-colour frame → false. Expected = the scene's raw 2x readback flipped and box-filtered, ±2 per channel | stub 2/8, ref 8/8, 8/8 mutants (a first-row-only single-colour check needed a scene with one small mark) |
| `fe_gl_canvas_fill` | 4 | A05 | fastengine's Canvas2D.Fill under rlgl's back-face culling: flush, culling off, draw, flush, culling on. Probes: both windings fill; back-facing triangles before and after a fill stay culled | stub 5/8, ref 8/8, 5/5 (no flush before / after, culling left off or never off, fan) |
| `fe_gl_premultiplied` | 5 | B13/B14 | an offscreen HUD canvas: separate blend factors while painting (premultiplied colour, alpha not squared), premultiplied blend + (a,a,a,a) tint when drawing, bilinear. Expected = the browser's a·C + (1-a)·B, overlap composited first, half-scale lines without a dark halo | stub 2/7, ref 7/7, 6/6 |
| `fe_gl_mirror_target` | 4 | B09 | three r162's colour handling around a mirror: the target pass linear and untoned, toned (ACES, exposure) and encoded once on screen, screen output restored after the pass. Shader verbatim from fastengine; expected computed with the same ACES fit and 8-bit target storage | stub 3/5 (mirror (195,201,208) vs three's (118,139,170), the incident), ref 5/5, 6/6 |
| `fe_gl_shader_port` | 5 | B07 | port a browser three.js ShaderMaterial to raylib's GLSL 330: three's built-in names onto raylib's (`position`/`uv`/`normal` → `vertexPosition`/…, `modelMatrix`/`viewMatrix`/`projectionMatrix` → `matModel`/…, `cameraPosition` uniform, `gl_FragColor`, `attribute`/`varying`, precision, `#include` chunks). Scenes: CarrierDominion's real ocean (Medium and High-tier fragment) and sun-beam shaders, verbatim. **Fixtures are the same scenes rendered with fastengine's own port** (`ShaderPort.reference.cs`, validated by fastengine's render.sh against three r162) under the same llvmpipe, so no renderer mismatch; generator `tools/make_fixtures.reference.py`, guarded byte for byte. Compiled = the scene's own uniform exists (raylib falls back silently) | stub 0/6, ref 6/6, 5/5 mutants (matrix, uv, cameraPosition, position, view/projection). Mesa's compiler accepts `gl_FragColor`, `varying` and `precision` under `#version 330`, so mutants of those are equivalent here (a strict core driver would reject them) |
| `fe_gl_lambert` | 5 | B03 | MeshLambertMaterial with three r162's physical light units in GLSL 330: colours (material and lights) decoded from sRGB, ambient + hemisphere mix(ground, sky, n.y/2 + 1/2) + Σ colour·intensity·max(N·L, 0) with L towards the light, × albedo/π (BRDF_Lambert; no legacy ×π), clamped and sRGB-encoded. 20 flat quads (CarrierDominion-like deck/hull lighting among them), each pixel computed analytically in the test from three's formulas, ±1 | stub (legacy shader: no /π, no decode, no hemisphere, unclamped N·L, light direction reversed) 0/20, ref 20/20, 15/15 mutants |
| `fe_gl_shadow` | 5 | B10 | one shadow-casting DirectionalLight with PCFShadowMap: the light's view-projection (ortho shadow camera with three's GL depth range), back faces into the depth map (three's shadowSide), getShadow's 17-tap PCF spread by shadow.radius, bias, nothing shadowed outside the shadow camera (incl. beyond its far plane). Two scenes (crate, floating ball, a pillar across the shadow camera's edge); **fixtures rendered with fastengine's own ShadowPass/shadowMask** under the same llvmpipe, compared region by region (±3) and as whole frames | stub (projection×view, y flipped, one tap, no bounds check) 2/12, ref 12/12, 11/15 mutants; 4 equivalent in these scenes (no GL depth-range fix, bias sign, no bias, no perspective divide: orthographic and back-face casters hide them) |
| `fe_gl_instanced` | 5 | B15 | three's InstancedBufferGeometry: one mesh, one DrawMesh, every copy reading its own InstancedBufferAttribute values through the browser's unchanged GLSL (fastengine's way: the base shape repeated, the first attribute in raylib's tangent slot as vec4, the second in texcoord2, the declarations mapped by #define), unrolled to a plain triangle list past raylib's 16-bit indices. Scenes: 12 quads with two attributes and 20,000 2×2 px quads (80,000 vertices) checked analytically; CarrierDominion's real rain shader and 11,000 seeded drops against **fixtures from fastengine's own instancing** | stub (tight vec3 stride in the vec4 slot, declarations left unbound, indices wrap at 65,536) 3/19, ref 19/19, 10/10 mutants |
| `fe_gl_nested` | 5 | B16 | a mirror's pass from an onBeforeRender hook in the middle of a frame (fastengine's `RenderInto`): the camera's hand-set projection (an off-centre frustum) replaces its fov's, the mirror's target cleared and rendered, then the frame's target, viewport and matrices back, so 2D drawn before and after and a later frame are untouched; hooks once per frame, never in the nested pass. Fixtures from fastengine's own RenderInto under llvmpipe, 8 regions over two frames plus hook counts | stub (Begin/EndTextureMode, projection ignored, hooks re-run) 3/9, ref 9/9, 10/11 mutants (depth mask before the clear: already on, equivalent) |

**First model results (2026-10-17 17:55-18:29, `output/t20-gl-*.json`, nine leaders, no stall):** `fe_gl_screenshot` 0/9
(all compile errors or no file), `fe_gl_canvas_fill` 3/9 (qwen3.8:27b, byteshape, qwen3.6:27b), `fe_gl_premultiplied`
0/9, `fe_gl_mirror_target` 1/9 (gpt-oss:120b; seven others left the pass logic as it was — the washed-out mirror).
**Most failures do not compile because the models invent Raylib-cs API** (`Rlgl.Draw`, `Rlgl.Disable`,
`TextureFilter.TextureFilterBilinear`, `BlendMode.BlendPremultiplied`, `Raylib.ImageResizeBilinear`, `GetBlendMode`,
`Image.data`): they see only the calls in their file and the scene runner. **Since 2026-10-21 every GL task gets a Raylib-cs API excerpt as a context file** (user's
decision): `docs/raylib-cs-api.txt`, a copy of `task_data/_shared/RaylibApi/raylib-cs-8.1.0-api.txt` (484 lines, ~5k
tokens; 585 since B15), printed by reflection from the Raylib-cs 8.1.0 package by `_shared/RaylibApi/ApiDump` — whole groups (every Rlgl
method and its blend/culling constants, Raylib's texture/render-texture/shader/blend/mode/draw/image-readback calls, the full
relevant enums and structs), never only a task's answer. Guards: every GL task carries it and its copy equals the canonical
file; the generator reproduces it byte for byte. The t20 results above predate it.
**Re-run with the excerpt (t22, 2026-10-21 09:01-09:37, ten models incl. gemma4:12b-qat, `output/t22-gl2-*.json`):**
compile errors 14 → 9 on the nine models that ran both; `fe_gl_screenshot` 0/10 (mean 0.17), `fe_gl_canvas_fill` 3/10 (0.75;
nvfp4-mix, swift-1.5, gemma4:12b — the three that passed in t20 now 0.67), `fe_gl_premultiplied` 0/10 (0.18),
`fe_gl_mirror_target` 2/10 (0.54; gpt-oss, nvfp4-mix). **Levels set by the pass-rate rule (user's order, 3b):** screenshot
L5, canvas_fill L4, premultiplied L5, mirror_target L4.

B07 built 2026-10-21 (`fe_gl_shader_port`, above). **First results (t24, ten models, `output/t24-sp-*.json`): 0/10, every
port fails to compile** (nvfp4-mix and qwen3.6:27b do not even build the C#; flash-next gives no file). Read in gemma4:12b-qat's
and gpt-oss's answers: they rename three's names to raylib's (`matModel`, `vertexPosition`) but never declare them —
three injects those declarations into every ShaderMaterial, raylib binds only what the shader declares — and gpt-oss writes
`modelViewMatrix` as `matModel * matView` (wrong order). A genuine gap; level L5 by the pass-rate rule.

**B03, B10, B15, B16 built 2026-10-21** (user: "make the 4 fastengine GL items"; table above), all from fastengine's own
code at `6ae4ed8`, levels L5 since t25 (0/10 each, below). Grading: B03 analytic (three's formulas in the test),
B10/B15/B16 against fixtures rendered by the reference under the same llvmpipe (generators guarded byte for byte).
**The API excerpt grew the same day** (585 lines, ~6k tokens): B15 needs `Mesh` (`AllocTangents`, `AllocTexCoords2`,
`UploadMesh`), so the generator now also lists meshes, materials, `BeginMode3D`/`EndMode3D`, `Mesh`/`Material`/`MaterialMap`/
`Camera3D` with their instance methods, `MaterialMapIndex` and `CameraProjection`. Every GL task's prompt changed with it;
t22/t24 ran on the 484-line version. Not built: the rest of B (B04-B06, B08, B11-B14 need a full scene renderer or are
covered by `fastengine`), C01 (pixel comparison against Chromium), the Windows items.

**First results (t25, 2026-10-21 23:57 → 10-22 01:34, ten leaders, `output/t25-gl4-*.json`, order-independent, no stall):
0/10 on all four → L5 by the pass-rate rule.** Mean partial: lambert 0.23, shadow 0.13, instanced 0.10, nested 0.28.

| Model | lambert | shadow | instanced | nested |
|---|---|---|---|---|
| qwen3.8:27b | 0.70 | 0.17 | 0.00 | 0.33 |
| qwen3.8:27b-byteshape | 0.45 | 0.08 | 0.00 | 0.33 |
| qwen3.8-flash-next | 0.40 | 0.17 | nb | 0.44 |
| qwen3.8:27b-nvfp4-mix | 0.40 | cc | cc | cc |
| swift-1.5-flash-next | 0.20 | 0.17 | 0.11 | 0.33 |
| gpt-oss:120b | 0.05 | 0.17 | **0.89** | 0.44 |
| gemma4:31b-qat | 0.05 | 0.17 | 0.00 | 0.44 |
| gemma4:12b-qat | 0.05 | 0.17 | 0.00 | cc |
| equinox:31b | 0.00 | 0.17 | 0.00 | cc |
| qwen3.6:27b | 0.00 | 0.08 | cc | 0.44 |

- **Shadow: one shared miss.** Seven models score exactly the "projection × view" mutant (2/12, the same 204 pixels): they
  keep `projection * view`, the order of column-vector math, although the file says System.Numerics uses row vectors (it
  must be `view * projection`), so no shadow lands. The same convention trap as `fe_object3d`.
- **Nested:** the 0.44s are the "frame target not rebound" mutant: the projection override is fixed, but after the mirror's
  pass the frame's target, viewport or matrices are not restored, so the scene goes nowhere; qwen3.8:27b cleared the frame
  instead of the mirror's target.
- **Instanced:** most do not map the attribute declarations (shader falls back, "did not compile") or overrun the mesh
  buffers (gemma4:31b-qat's scene runner aborts with heap corruption); gpt-oss:120b gets everything but the 16-bit index
  limit (0.89). **Lambert:** varied colour-handling errors; qwen3.8:27b closest (0.70, hemisphere wrong).

#### Rust task group (`--task-group rust`, added 2026-11-14)

From `~/GIT/bj-engine` (Rust, Bevy 0.20) and the incident list its coding ally sent (plan doc 2026-11-14). Each task is a
std-only crate in `task_data/rs_*` (`src/<file>.rs` editable, `<file>.reference.rs` never compiled or exported, `tests/*.rs`,
`fixtures/`), graded by `cargo test --offline -- --test-threads=1` in ~2-5 s; `target/` is kept out of work dirs and exports.
Validation as for gamedev: the stub fails, the reference passes end to end (`tests/test_rust_tasks.py`), single-bug mutants
caught (46 of 47; `rs_audio_ramps`' f32-time mutant is equivalent within its 1e-4 tolerance; wave 2, 2026-11-14: 16 of 16). Levels set 2026-11-14 by
the t59 pass rates (9 models, ≥80% L2, 50-79% L3, 20-49% L4, <20% L5).

| Task | L | From | Traps |
|---|---|---|---|
| `rs_tick_coalesce` | 3 | native client burst-caught-up on missed input ticks | one tick per frame on the 50 ms grid, missed beats dropped, grid kept after a late frame, pause/resume starts a new grid |
| `rs_fixed_movement` | 5 | `Math.floor`/`>>> 0` vs Rust `/` and `as` | `div_euclid`, logical shift in xorshift32, integer (not float) movement, `>=` at the corner-assist threshold; 8,378 JS steps + 2,000 rng values |
| `rs_burst_drain` | 5 | CarrierDominion ×16 bursts lost events | every snapshot's events in order, one full decode per frame, a welcome ends the old view, broken frames skipped (captured frames, bj-engine `60a8097`) |
| `rs_demultiply` | 5 | canvas2d's demultiply hotspot | byte-identical to the f64 formula for all valid pixels, ≥2× faster on a 95% opaque/empty canvas |
| `rs_bayer` | 2 | Bayer digits reversed | standard 2/4/8 matrices, thresholds tiled over negative coordinates, `>=` at the threshold, clamping |
| `rs_audio_ramps` | 5 | Web Audio ramp semantics (bj and fastengine) | events sorted by time, exponential from 0 or across signs holds, `t >= end`, setTarget chains; 17 cases rendered by Chromium |
| `rs_net_session` | 5 | kicked kept its token, superseded resumed | 1 s ×1.7 to 5 s, final close codes 4000/4001/4003, 403 final / 401 once, token per server origin, stale generations ignored |
| `rs_ecs_frame` | 3 | the ally's top three Bevy traps | compare before `get_mut` (no re-upload), change the base `light_system` derives from, order the offset after `sync_transforms` |
| `rs_pick_sea` (wave 2) | 5 | CarrierDominion `pickSea` (three's Raycaster) | vertical fov with aspect on x, lookAt basis, rays that point away miss, engine y = -z, JS `Math.round`; 375 captured picks (135 misses), bj-engine `60a8097` |
| `rs_wgsl_lambert` (wave 2) | 4 | bj-engine's Lambert pass, the ally's pick for a render task | WGSL fragment shader on wgpu 30 (Vulkan, lavapipe), 20 lighting cases against three r162's formulas ±1: sRGB decode, /π, hemisphere mix, clamped N·L towards the light, sRGB encode; wgpu 30.0.1 builds offline from the cargo cache in the work dir each run (~15-60 s; a shared target dir reused another work dir's binary, so it is not used) |

**First results (t59, 2026-11-14, `output/t59-rust-*.json`, order-independent; single-GPU models on one 4090, gpt-oss:120b and
the ISTA coder on 3×24 GB, Edge0 on edge0-strata).** Cell = **P** pass, else partial credit; `cc` = does not compile, `nb` = no
usable file. Ranked by mean partial credit.

| Model | tick | move | burst | demul | bayer | audio | net | ecs | pass | partial | tok/s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gemma4:31b-qat | **P** | 0.86 | 0.90 | 0.57 | **P** | 0.47 | 0.93 | **P** | 3/8 | 0.84 | 40 |
| gpt-oss:120b | **P** | 0.86 | **P** | 0.57 | **P** | cc | 0.93 | **P** | 4/8 | 0.79 | 66 |
| qwen3.8:27b-byteshape | **P** | 0.86 | cc | 0.86 | **P** | 0.47 | **P** | **P** | 4/8 | 0.77 | 52 |
| qwen3.8:27b | 0.91 | 0.86 | 0.90 | 0.86 | **P** | cc | 0.64 | **P** | 2/8 | 0.77 | 45 |
| equinox:31b | **P** | 0.86 | cc | 0.57 | **P** | 0.59 | 0.00 | 0.78 | 2/8 | 0.60 | 39 |
| qwen3.8-flash-next-coder | **P** | **P** | cc | nb | **P** | cc | cc | **P** | 4/8 | 0.50 | 35 |
| gemma4:12b-qat | **P** | cc | 0.80 | 0.57 | **P** | 0.00 | cc | 0.56 | 2/8 | 0.49 | 91 |
| edge0-145b (edge0-strata) | **P** | cc | nb | nb | **P** | nb | cc | 0.78 | 2/8 | 0.35 | 26 |
| tiel-coder:35b | 0.09 | nb | 0.70 | 0.86 | 0.40 | cc | cc | 0.78 | 0/8 | 0.35 | 138 |

- **Shared misses:** `rs_demultiply`'s speed (7 of 9 keep the per-pixel f64 division, 1.2-1.4× instead of 2×; none passes);
  `rs_fixed_movement`'s `world_to_cell` (a hand-written floor such as `(w - 255) / 256` overflows at `i32::MIN`, or is wrong
  for -1; only the ISTA coder uses `div_euclid`); `rs_ecs_frame`'s system order (4 leave `bob_offset` unordered, so
  `sync_transforms` overwrites the heave); `rs_audio_ramps` (nobody passes; out-of-order calls and setTarget chains).
- **Compile errors** are 13 of 72 results; Edge0's three `nb` are complete files without END_FILE (the flash-next habit).
- gemma4:31b-qat leads again (as on gamedev); gpt-oss:120b, byteshape and the ISTA coder pass the most (4/8). tiel-coder,
  the fastest single-GPU coder, is last. Edge0 does not carry its 9/10 spot result over to Rust.

**Wave 2 (t60, 2026-11-15 ~01:40-01:55, same models without Edge0):** `rs_pick_sea` 0/8 — gpt-oss:120b, equinox:31b and
byteshape match all 375 captured picks but use Rust's `round` (halves away from zero) where the spec says JS `Math.round`
(0.86); the other five get the camera basis or the aspect wrong (0.14-0.29). `rs_wgsl_lambert` 2/8 — **gpt-oss:120b and the
ISTA coder pass**; four do not compile under naga (scalar arguments to `clamp`/`step` where WGSL wants vectors, a `?` in WGSL),
equinox and gemma4:31b compile but shade wrongly (0.05). **t64 (2026-11-18, `output/t64-rust-*.json`):** Swift-1.5-Flash-Next GSQ-RCO IQ3_S on Strata (split 16,32, 56 tok/s) 2/10, partial 0.29: passes `rs_ecs_frame` and `rs_wgsl_lambert` (third pass ever), 0.93 on net_session, but **7 of 10 answers are complete files without END_FILE** (NO_BLOCKS; no stop sequence is sent, the flash-next family's habit); Nemotron-3.5-Bolt-E4B (one 4090, 120 tok/s) 0/10, 0.18, six do not compile. **Hy4-flash** (Tencent, IQ2_AH on 3×24 GB, PR #32517; t65b, 2026-11-19): **6/10, partial 0.73 — the most passes** (fails tick_coalesce on one type error, demultiply's speed, audio_ramps 13/17, wgsl_lambert does not compile under naga). **Hy4-flash Q2_K_L** (master, t100, 2026-12-02): 6/10, partial 0.86. **ISTA Inkling-2-Mini IQ3_S on Strata main, effort low** (t99): 5/10, 0.69 (gamedev older 28 0.66, fastengine 0.56, 125 tok/s: faster, worse than the UD-Q4). **Inkling-2-Mini on Strata, effort low** (t76, 2026-11-29): **7/10, partial 0.88, the best** (adds fixed_movement and wgsl_lambert over effort none). **DSV4.1-Flash-Coding** (t71): 2/10, partial 0.59. **Kolibri-1.1** (t68): 0/10, partial 0.37 although its Python/JS coding is 19/19. **Inkling-2-Mini** (one 4090, master; t68, 2026-11-25): 6/10, partial 0.69 (three NO_BLOCKS out of budget). **Review 2026-11-19** (12 models, `docs/plan-2026-10-10.md` "Rust tasks review"): the group discriminates (partial 0.18-0.82, Spearman 0.78 vs gamedev with a different middle), demultiply's speed bar (reference 4×) and audio_ramps checked fair, 22% of answers do not compile, a reversed-order repeat is token-identical; rank on partial credit. Over all 10 Rust tasks (partial / passes): **gpt-oss:120b 0.82 / 5**,
byteshape 0.70 / 4, gemma4:31b-qat 0.69 / 3, qwen3.8:27b 0.63 / 2, equinox 0.57 / 2, ISTA coder 0.51 / 5, gemma4:12b 0.39 / 2,
tiel-coder 0.31 / 0 (Edge0 0.35 on wave 1 only); gemma4:31b-qat loses its wave-1 lead. Levels: `rs_pick_sea` L5, `rs_wgsl_lambert` L4.
naga's shader errors now count in `build_errors` (code `WGSL`, once per shader error); t60's records backfilled.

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
