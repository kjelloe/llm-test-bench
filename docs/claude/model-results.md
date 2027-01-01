# Model results and investigations (moved from CLAUDE.md 2026-12-13, verbatim)

The per-model table, budget notes per model, precision canaries, accumulated insights and the long investigation histories. Add new model results as table rows here; the latest score per kept model is in `reports/models-status-<Month>-2026.md`.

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
| swift-qwen4:35b-a3b (ukisai Swift-Qwen4-35B-A3B Q4_K_XL, 36 GB; claims ~50% fewer thinking tokens) | 1×24GB (3090), llama.cpp master3, `--think` 32k, ctx 49152 | — | — | — | — | — | — | — | **t136 (2026-12-14), reasoning 32k on gamedev + fastengine (49 tasks): gamedev 0.70, fastengine 0.52 vs unsloth UD-Q4_K_XL (t131, same settings) 0.84 / 0.62 — rejected.** Token savings not measured. |
| selfforge:35b-a3b-iq2xs (joshuaswarren SelfForge-35B gen3.2, Qwen4-35B-A3B coding LoRA trained on compile-and-verify loops; IQ2_XS 23.1 GB) | 1×24GB (3090), llama.cpp master3, reasoning off, f16 KV | spot 3/10 | — | — | FAIL | — | — | ~100 | **t137 (2026-12-17): spot 3/10, gamedev 0.08 (0/32, 13 answers with build errors, fails the cs_coord_convert canary) — rejected** (Qwen4 Q2_K: 9/10, 0.69). Only the IQ2_XS quant was tried. |
| qwen4:35b-a3b-quasar (QUASAR-QAT Qwen4-35B-A3B Q4_K_M, 21.5 GB + 11.5 GB n-gram split) | 1×24GB (3090), llama.cpp master3, f16 KV | spot 9/10 | — | — | FAIL | — | — | ~99 off / 72 think | **t138 (2026-12-18): reasoning 32k gamedev 0.74 / fastengine 0.41 vs unsloth UD-Q4_K_XL 0.84 / 0.62 (t131, same 49 tasks); reasoning off gamedev 0.64 vs ggml-org Q4_K_M 0.68 (t113) — rejected.** Its AIME/GPQA gains do not carry over to these coding tasks. |
| loyal-6gb:27b-tq1 (LoyalAI, ternary TQ1_0 Qwen3.8-27B, 6.16 GB; llama.cpp 1f1e6cb26 + LoyalAI's patch, `~/GIT/llama.cpp-loyal`) | 1×24GB (3090), f16 KV, reasoning off | 0/3 (run cut short) | — | — | — | — | — | 31 | **t139 (2026-12-19): inconclusive** — csv_nordic 13/14, node_slugify a repetition loop to the 8k budget, then the run died on a harness race (fixed). Re-run before judging. |
| muse-glimmer:30b-int4 (meta-models Muse-Glimmer-1.5-30B, dense 30B + vision, INT4 QAT Q4_K 15.7 GB; Apache-2.0) | 1×24GB (3090), llama.cpp master4 `f81a5a79b0`, f16 KV, `reasoning_effort` low (no off in its template), 16k budget | spot 8/10 | — | — | FAIL | — | — | ~28 | **t140 (2026-12-20): spot 8/10 (fails node_para_core, node_paratrooper), gamedev 0.77 with 24/32 passes, none out of budget** — the best one-card gamedev without full reasoning (Qwen4 off 0.64-0.72). **t144 (2026-12-26, same setup, beside the lane): default set 37/39 (0.974; fails node_paratrooper, context_256k), fastengine 0.635 (9/17), Rust 0.764 (6/10), ~30 tok/s.** |
| nemochonk-nano:95b-a7b-q2k (Mistral NemoChonk-Nano-95B-A7B-Preview, MoE 6.7B active, ggml-org Q2_K 44.2 GB) | 2×24GB (both 3090s), llama.cpp master4, `reasoning_effort` low, 16k budget, clocks not locked | spot 8/10 | — | — | FAIL | — | — | ~61 | **t140 (2026-12-20): spot 8/10 (same two misses, 1 out of budget); gamedev 0.47 on the first 17 tasks (cut at 07:30).** The lane faulted during this run (4090 TDRs). |
| nemochonk-nano:95b-a7b-iq3s (Mistral 5 Nano, ISTA-DASLab GSQ-RCO IQ3_S 40 GB) | 4090 + 3090 (lane stopped), llama.cpp master4, `reasoning_effort` high, 48k budget, clocks not locked | spot 9/10 | — | — | FAIL | — | — | ~94 | **t144 (2026-12-26): spot 9/10 (= hosted t141); gamedev 0.458 — 17 of 32 answers cut by the task's 24,576/32,768 context (no --num-ctx passed), not the budget; 14 of the 15 that fit passed.** **t145 (2026-12-27, --num-ctx 65536): gamedev 0.927, 29/32 passes — the same score as hosted (t141), and the best local gamedev result of any model (Qwen4 on Strata with reasoning 0.88); 0 context-capped, 2 budget-capped, ~82 tok/s on a 4090 + 3090 split (clocks not locked). Fails bash_kill_by_port, bash_timeout_kill, cs_test_movement.** **t146 fastengine (12-31, partial): 11/13 so far, 0.85** (part A 8/9 0.89, part B 3/4 0.75; `fe_css_color` and `fe_object3d` looped to the 48k cap, NO_BLOCKS), ~91-98 tok/s; 4 fastengine tasks and Rust run 01-01 02:00. |
| agnes:3.1-flash-iq4xs (Agnes-AI Agnes 3.1 Flash 42B-A4B, Apache-2.0, released 2026-12-31; qwen4exp, 49 layers, 256 experts / 8 active; Preyazz imatrix IQ4_XS 35.8 GB) | 1×24GB (4090, lane stopped), llama.cpp master4, `--fit` (spills to RAM), f16 KV, reasoning off (template: enable_thinking false -> effort off) | **spot 10/10 incl. node_paratrooper PASS (52 s)** | — | — | — | — | — | — | ~91 tok/s; whole spot set 135 s. **t148 (2027-01-01).** Vendor claims DeepSWE 73.5 vs Qwen4-35B-A3B 61.8. Qwen4 on the same footing (llama.cpp, one 4090, reasoning off): spot 9/10 at ~134 tok/s. Next: full default set, gamedev, fastengine, Rust; with reasoning. |
| mistralai/mistral-5-nano (OpenRouter, host Mistral's own endpoint `mistral/contributor`; quantization not disclosed — OpenRouter lists it as "unknown"; the same model as nemochonk-nano) | hosted, 48k budget; reasoning at the host's default (the request sent no effort, as in every hosted run; median 15.3k reasoning tokens per answer, max 48k) | spot 9/10 | — | — | FAIL (out of budget) | — | — | — | **t141 (2026-12-21): spot 9/10, gamedev 0.93 (29/32; older 28 0.92), fastengine 0.89 (15/17; older 16 0.94), Rust 0.90 (9/10), $0.21 for all four** — best of any model on these sets, single hosted run. Misses: cs_ws_client, bash_timeout_kill, crossplay_ws_roundtrip, fe_test_css_color, fe_object3d, node_paratrooper. |
| qwen4:35b-a3b-ud + Nail "Sharp" chat template (peculiar-ragdoll, same weights) | 1×24GB (3090), llama.cpp master3, 4 × 64k, Claude Code selftest | — | — | — | — | — | — | — | **t139 (2026-12-19), reasoning off: same passes as Qwen4's own template (bench 6/6 seq and par) but 68% / 41% more output tokens** — the claimed savings did not show; not adopted. Reasoning-high arms not run. |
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

