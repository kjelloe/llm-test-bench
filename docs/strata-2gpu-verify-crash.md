# Strata: GPU fault in the verify step on a two-GPU layer split (Qwen4-35B-A3B)

Draft for the user to review before anything goes upstream (Niko1221/Strata). Written 2026-12-08 from llm-test-bench runs t127-t129.

## Summary

Serving Qwen4-35B-A3B across two GPUs (layer split, `--gpu 0,1`), the Strata engine ends with a CUDA "unspecified launch failure" now and
then, almost always in the speculative `verify` step (once in `prefill copy_i32`). The server restarts the engine; the request that was
running fails with HTTP 503, and after three faults in ten minutes the server stops restarting. It happens with every KV type tried, most
often with int8. **One GPU has never faulted** in the same runs (hundreds of requests, incl. a 40-round Claude Code soak).

**Pattern in the logs:** every fault comes on the first verify (or prompt copy) of a request that follows a long conversation being
**parked in the conversation cache** (70k-212k tokens, 6-15 GB snapshot): `conversation cache: parked 212406 tokens ... bytes=15362182800`
→ next request → `fatal GPU error (verify: unspecified launch failure)`. Suffix drafting is active even with drafting off
(`suffix drafts: 870 of 1881 drafts accepted`), so the verify path runs on every request.

## Environment

- Strata v0.2.27 (`117c554a8`, 2026-12-04), engine 0.1.74.2, main engine built with `-DSTRATA_GEOMETRY=q4_lite`
  (`build-q4lite/strata`), CUDA 12.4 + g++-13, WSL2 (kernel 6.18.33.1), NVIDIA driver 610.88.
- GPUs: RTX 4090 (GPU0) + RTX 3090 (GPU1) for the split; the 4090 alone for the one-GPU runs. Core clocks locked; power limits 260/240 W.
- Model: unsloth Qwen4-35B-A3B-UD-Q4_K_XL at Strata's pinned revision; trunk view from `terminal/tools/qwen4_split_gguf.py`, pack from
  `iq_pack.py --compat-bf16`, a uniform expert profile (`qwen4_family.write_uniform_profile`), args from `qwen4_family.gguf_engine_args`.
- Engine args (two-GPU config `~/GIT/Strata-data/bench/qwen4-strata-2gpu-256k*.json`):
  `--pack ... --native trunk40.gguf --native-dense-gguf trunk40.gguf --ple-gguf <shard 2> --expert-profile expert-profile-40x256.bin
  --expert-cache auto --prefill 4096 --vram-reserve-mib 512 --kv <int8|fp16|q4_0|k8v4> --spec 2 --max-context 262144`, `gpu: [0, 1]`,
  parallel 1, drafting off, no MTP. (`--kv-resident` not set: KV fully in VRAM.)

## What happened (counts)

| Run | KV | Prompts | Requests | Faults |
|---|---|---|---|---|
| t127 | int8 | 64k / 128k / 200k coding tasks | 24 | 5 at 128k+ (+1 abort below) |
| t127 | int8, reasoning on (32k) | same | 24 | 6 at 128k+ |
| t127 | fp16 | same | 24 | 0 |
| t127 | q4_0 | same | 24 | 0 |
| t127 | k8v4 | same | 24 | 2 × SIGABRT at 200k (`memory: 36-38 GiB re...`, host memory; may be separate) |
| t128 | fp16, reasoning on | same | 24 | 2 at 200k |
| t128 | fp16 | harder tasks, 64k-200k, two runs | 48 | 2 (at 64k and 128k) |
| One GPU (int8 + KV streaming, 4 slots) | int8 | lane soak, 240 agent tasks; 64k coding | 300+ | 0 |

Error lines (server log):

    strata serve: fatal GPU error (verify: unspecified launch failure): the engine ends so that the server can start it again
    strata serve: fatal GPU error (verify: commit: unspecified launch failure) ...
    prefill copy_i32: unspecified launch failure
    the GPU reported a fatal error 3 times in 10 minutes, so the engine is not started again

Logs: `~/GIT/Strata-data/bench/qwen4-strata-2gpu-256k.log` (int8, faults at lines 437, 526), `qwen4-strata-2gpu-256k-fp16.log`
(lines 711, 1616), per-run server logs `qwen4-strata-2gpu-256k*-server-2026120*.log`; harness records `~/GIT/llm-test-bench/output/t127-st-*.json`,
`t128-st-fp16-*.json` (error_detail holds the 503 text).

## What was tried

- `--spec 1` to switch the verify window off: refused at load — a native pack needs `--spec T (T >= 2)`.
- KV fp16 / q4_0 instead of int8: fewer faults, not none (fp16 faulted 4 times in t128 after none in t127).
- Nothing on one GPU reproduces it.

## Suggested next checks (not run yet)

**Update 2026-12-11:** on **v0.2.29, two identical 3090s, int8 KV, ctxcode 128k/200k: 16/16, no fault** (t135). But the same verify
fault hit the **single-GPU lane** (v0.2.29, 4090) once at 2026-12-11 01:38 — its first in ~2.5 days of serving — while three other
model servers were loading on the 3090s and RAM was nearly exhausted. So: rarer on v0.2.29, not tied to a split, possibly to memory
pressure. An upstream report now needs that single-GPU case (log `~/.local/state/llm-service-provider/strata-engine.log`, line
~2715268) more than the split one.

**Second lane fault 2026-12-11 04:36:22** (v0.2.29, one 4090): the engine aborted (SIGABRT) with a thread stuck in the WSL GPU
driver call (`dxgvmb_send_sync`), ~1 min after the two-3090 Strata test server shut down. Both lane faults came while other GPU
processes on the 3090s were loading or unloading: under WSL all GPUs share one paravirtual driver channel (dxgkrnl), so GPU work on
the 3090s can disturb the 4090's process. v0.2.27 served two days without a fault, but with no test traffic beside it.

**Third lane fault 2026-12-11 22:25** (SIGABRT), ~25 min into another session's GPU1 video renders (gem-x). Three of three lane
faults with a 3090 in use, none in ~17 h with the 3090s idle.

0. Re-check on v0.2.29 first (the lane moved to it 2026-12-10; ~430 Qwen4 engine commits since v0.2.27): the fault may already be fixed
   there, and an upstream report should name the current version.

1. Same two-GPU fp16 config with **`--conversation-cache-mib 0`** (no parked conversations) on the 128k/200k tasks: if the faults stop, the
   park/restore path on a layer split is the trigger.
2. `--conversation-cache-swap-block-mib` / `--prompt-cache 0` variants, if 1 is inconclusive.
3. `CUDA_LAUNCH_BLOCKING=1` and `compute-sanitizer --tool memcheck` on one faulting request, to get the kernel name and address.
4. The same on two identical cards (both 3090s, `--gpu 1,2`) to rule out the mixed 4090 + 3090 split.

## For the upstream issue (if sent)

Title idea: "Qwen4 native pack, 2-GPU layer split: `verify: unspecified launch failure` after a long conversation is parked".
Include: the environment block, the counts table, the log lines with the preceding `conversation cache: parked ...` line, the `--spec 1`
refusal, and the one-GPU control. Leave out our private task content (the prompts hold game source).

## 2026-12-20: the single-GPU lane faults are driver resets

Windows' NVIDIA log puts every error since 12-17 (31 × nvlddmkm 13, 8 × 153 TDR) on the 4090 that runs the lane, each while a 3090
was busy; the engine aborts after the reset. So the lane faults listed above are not Strata's to fix; this draft's two-GPU verify
crash (a different setup) is untouched by that finding.
