# Open tasks (2026-12-08)

Kept short; the dated detail is in `docs/plan-2026-10-10.md`.

## Waiting on others

- **Porting ally: one real porting session on the Qwen4 lane.** The last check of the lane switch: scope, turns, tool-call loops and
  wall time on real C#/Unity work, which `selftest` cannot show. Start it when the porting ally is ready; reasoning on for that work
  (`reasoning_effort: "high"`, 32k output tokens).
- **vLLM ally (2× RTX 5060 Ti): ctxcode 64k/128k on their NVFP4-KV lane.** They said they will send the score; ours to compare:
  llama.cpp f16 15/16, q4_0 15/16, q8_0 14/16, Strata fp16 16/16 and q4_0 16/16 on that subset. Their KV numbers are in
  `how-to-vllm.md` §6d.
- **NAS: archive Hy4-flash Q2_K_L (+ mmproj) and copy the three files gone upstream** (Qwen3.8-27B-Q4_K_M original, ornith-1.0-35b,
  byteshape IQ4_XS; these stay on this disk too). Commands are in the 2026-12-08 session; the NAS is not mounted yet.
- **bj-engine's project: `~/GIT/bj-engine` holds 545 GB**, likely Rust build output. Theirs to clean; ask its ally.

## Decisions for the user

- **Report Strata's two-GPU verify crash upstream?** Draft: `docs/strata-2gpu-verify-crash.md` (review first; it suggests one cheap
  local test, `--conversation-cache-mib 0`, before sending).
- **Hosted ceiling run:** one frontier model on gamedev (~$10-20; sends task content out). Not planned.

## Queued (runs whenever the lane is quiet, `lanes-window.sh`)

- **t131** (done 2026-12-08 13:19; results in CLAUDE.md): Strata one GPU 256k window on ctxcode_hard 128k/200k; llama.cpp on the unsloth UD file
  with reasoning high, then low, on gamedev + fastengine (engine vs quant, and effort low on llama.cpp); Qwen4 Q2_K on ctxcode.
- t130 (done 09:02): Qwen4 Strata at effort low = effort high (gamedev 0.86, fastengine 0.70, same token count).

## The lane (switched 2026-12-08)

- The helper lane is now **Qwen4-35B-A3B on Strata v0.2.27, one GPU (GPU0), 4 slots × 64k, int8 KV, reasoning off unless the client
  asks**, as llm-service-provider's profile **`rig-qwen4`** (selected by the gitignored `config/profile`; the repo default stays
  gpt-oss on llama.cpp). It comes up whenever no benchmark step runs; rollback to gpt-oss:120b: empty `config/profile`, then
  `bin/llmctl restart all`.
- Up and verified 2026-12-08 17:25 (smoke, selftest, reasoning off/on). Still to do: tell the allies the lane
  model changed (`qwen4-capabilities.md` is the text to point them to); the gateway's automatic reasoning-on rule for C# requests
  (`qwen4-lane-plan.md` step 3b) is not built — allies ask for reasoning themselves.

## Lane fixes 2026-12-08/09 (a client's bug report)

Structured output on Strata is validated, not constrained; the schema check was off (missing `jsonschema`) — the lane now runs on
its own venv with it (restart when the lane is quiet), the gateway re-asks schema misses and returns 422 instead of 502, and
`qwen4-strata` is a lane alias; since 2026-12-09 (second report) a failed check's 422 carries the last reply, and a request can
opt out (`"strict": false` / `X-AW-Structured: passthrough`). Clients still validate. Constrained decoding would need a Strata feature: a possible upstream ask,
the user's call.

## Queued

- **t132 (2026-12-09, waits for "nothing besides the lane": load < 8 for 10 min and both 3090s free — the lane alone keeps load ~5.5):** Strata v0.2.29 vs v0.2.27 with Qwen4 on GPU1 (RTX 3090; the lane keeps GPU0): spot ×2
  (2nd reversed: repeatability), gamedev + fastengine once each. v0.2.29 built in its own worktree `~/GIT/Strata-0229`. Decides
  whether the lane moves to v0.2.29 (user's call).

## Maydo (logged 2026-12-09, not queued; GPU1/GPU2 need no lane window)

1. Ternary-Bonsai-2.5-27B `Q2_0` (prism-ml, 7.7 GB, stock llama.cpp) and MiniCPM5-15B-A2.5B (openbmb, Q4_K_M 9.1 GB): spot, then the
   default set if they pass — the 8 GB and 12 GB tier picks. ~1 h each on a 3090 + ~17 GB of downloads.
2. ISTA-DASLab Qwen4-35B-A3B GSQ-RCO IQ3_S (16.6 GB + the n-gram file Q8_0 21.8 GB, in RAM) vs our Q2_K on spot, gamedev, ctxcode —
   the 16 GB-tier Qwen4. ~2 h + 38 GB.
3. Strata's two-GPU verify crash on the two 3090s with `--conversation-cache-mib 0`, then with the cache on: the evidence the
   upstream draft (`docs/strata-2gpu-verify-crash.md`) lacks. ~1.5 h, GPU0 untouched.
4. Hosted ceiling: one frontier model on gamedev (~$10-20, sends task content out) — needs the user's go-ahead at the time.
5. A 4th/5th Qwen4 reasoning run, only if a decision hangs on ±0.03.

## Later (not queued)

- A fourth Qwen4 reasoning run is done (means of four); a fifth only if a decision hangs on ±0.03.
- GLM-5.1 / Kimi image tasks at a larger budget: skipped (hosted image answers ran past 48k).
