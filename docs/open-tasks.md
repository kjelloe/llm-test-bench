# Open tasks (2026-12-08)

Kept short; the dated detail is in `docs/plan-2026-10-10.md`.

## Waiting on others

- **Porting ally: one real porting session on the Qwen4 lane.** The last check of the lane switch: scope, turns, tool-call loops and
  wall time on real C#/Unity work, which `selftest` cannot show. Start it when the porting ally is ready; reasoning on for that work
  (`reasoning_effort: "high"`, 32k output tokens).
- **DONE vLLM ally (2× RTX 5060 Ti), window G kept 2026-12-19** (= F on speed, has the QSA fix): ctxcode 64k 7/8, 128k 7/8,
  200k 7/8 (all misses the flaky cs_coord_bam; 21/24 vs our 23/24 on llama.cpp f16); pool 294-310k on cached starts (`how-to-vllm.md`
  §6d). Ours to compare:
  llama.cpp f16 15/16, q4_0 15/16, q8_0 14/16, Strata fp16 16/16 and q4_0 16/16 on that subset. Their KV numbers are in
  `how-to-vllm.md` §6d.
- **vLLM ally rebuild: done 2026-12-12** (main fde35c463 kept; small consistent gains, host RAM 39 → 26 GiB; `how-to-vllm.md` §6d).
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

- The helper lane is now **Qwen4-35B-A3B on Strata (v0.2.32 since 2026-12-17; v0.2.29 12-10 → 12-17, the rollback), one GPU (GPU0), 4 slots × 256k (since 2026-12-13; was 64k), int8 KV, reasoning off unless the client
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

- **t135 done 2026-12-11** (results in the plan doc; caused a lane outage, see there):  GPU1 = maydo 8 (Qwen4 with 8/12/16 experts per token, spot + gamedev);
  GPU2 = maydo 1 (Bonsai-2.5-27B Q2_0, MiniCPM5-15B-A2.5B: spot, default set if >= 8/10); then both 3090s = maydo 6 (Strata v0.2.29
  two-GPU verify crash, int8 KV, ctxcode 128k/200k, conversation cache on and off).

- **t134 done (2026-12-10):** the lane on v0.2.29, 4090: reasoning off gamedev 0.73 / fastengine 0.44; on (32k) 0.88 / 0.80.

- **t132 done 2026-12-10:** Strata v0.2.29 is 1.3-2.2× faster than v0.2.27 for Qwen4 on a 3090 at equal quality (within noise).
  **Done 2026-12-10:** t133 (the lane setup on v0.2.29 on GPU1) passed everything; the GPU0 lane runs v0.2.29 since 13:45 (smoke 15/15,
  selftest OK). Rollback: Strata-main (v0.2.27) in the profile.

## Now: lane watch (2026-12-11 04:40 → 12-12 04:40)

- **The 3090s stay idle for 24 h** while the lane (v0.2.29, GPU0) is watched for faults. No fault → resume 3090 tests one at a time
  (maydo 10). A fault with nothing beside it → roll back to v0.2.27 (`STRATA_DIR` in profile rig-qwen4 host.env + strata.json, then
  `bin/llmctl restart backend`).

- **Watch result (12-11 04:40 → 12-12 04:40): one fault (22:25), one watcher restart, a 3090 in use in 5 of 288 five-minute
  intervals (the gem-x renders), and the fault fell inside that window; clean otherwise, incl. the last 6 h.**
- **Watch result so far (12-11 23:40):** a third fault at 22:25 during another session's gem-x renders on GPU1. All three faults
  with a 3090 in use. The user decides: keep v0.2.29 with quiet 3090s, or a day on v0.2.27 with the same traffic.
- **The lane is local only:** the gateway listens on 127.0.0.1:8080 and the tunnel is paused (`./tunnel.sh off`). A user on another
  machine reported "host unreachable" on 12-11: open the tunnel (`./tunnel.sh on`) or a LAN listener for one IP, on the user's word.
- **Battery runner LAN route (12-11):** sshd also on 192.168.0.183:2022 for the ally at 192.168.0.103 (keys' `from=`, Hyper-V firewall
  rule `aw-tests-lan`; `~/GIT/batteryrunner/PLAN.md` decision 7). **Working since 2026-12-17** (the ally fixed its side; logins from .103,
  probes every ~10 min). The dev PC reported 4 outages; sshd was up throughout (since 12-11, 0 restarts, no errors), so the
  connections never reached it (WSL mirrored networking: Hyper-V vSwitch NIC changes 12-16 15:46 and 12-17 21:15; the PC hangs of
  12-14). Since 12-17 22:18: `aw-portwatch.service` (root, Restart=always; `/usr/local/sbin/aw-portwatch.sh`, source in
  `~/GIT/batteryrunner/bin/`) checks the SSH banner on both addresses every 30 s and after 2 misses logs the state and restarts
  ssh.socket + ssh.service (`journalctl -u aw-portwatch`); ssh.service has `Restart=always` (drop-in `restart-always.conf`).
  **Cause found 2026-12-18:** the PC's LAN link is WiFi (Realtek 8922AE WiFi 7); its driver logged "adapter is not functioning
  properly" (rtwlane711 5002) on 12-14 01:03 and 04:18 and 12-18 06:31 and 07:23 — four, likely the dev's four outages. Each time
  Windows resets the adapter, WSL's mirrored networking rebuilds its virtual NICs (Hyper-V VmSwitch delete/create) and
  192.168.0.183 is gone from eth2 for ~30-60 s; sshd and its listener stay up, and an sshd restart does not help (06:32 test). Other
  single misses (03:47 both addresses, 04:13, 09:00) recovered within 30 s by themselves (slow banner under load). Watcher changed
  to skip the restart while the address is missing (reinstall with sudo). Fix options: a network cable (best), or the Realtek
  driver update / power saving off for the WiFi adapter.

- **t136 (2026-12-14):** Strata v0.2.30 built (`~/GIT/Strata-0230`, engine 0.1.79; v0.2.31 of 12-14 keeps that NVIDIA engine,
  so no separate build). **Swift-Qwen4 Q4_K_XL, reasoning 32k: gamedev 0.70, fastengine 0.52 vs unsloth UD-Q4_K_XL (t131)
  0.84 / 0.62 on the same 49 tasks: rejected** (`output/t136-swift-think32k-*.json`). The v0.2.30 lane setup (4 × 256k, GPU1)
  and the kv-resident A/B did not run: a 256k Strata test server beside the 256k lane (40-50 GB) filled the 80 GB WSL VM and the
  whole PC hung intermittently (Windows starved; Linux still showed 37 GB available). Stopped at 00:27, 17:55 and 21:02. The
  4-slot lane-setup test is dropped (the lane has served 256k for a day). **Re-queued for the night 2026-12-14/15**: from 00:10
  once the lane is idle 15 min (by 05:00), `lanes-window.sh` stops the lane, the one-slot A/B runs alone on GPU1 with model-file
  cache eviction each minute and a 15 GB RAM guard, end 07:00, lane restarted after. Maydo 16; 17's Swift half done.
  **Ran 2026-12-15 00:35-02:35, lane down, RAM fine: `--kv-resident 32768` vs fully resident KV on ctxcode_hard (16 tasks,
  128k/200k, one slot, GPU1): partial 0.77 vs 0.76, 8 vs 10 full passes; every difference is on cs_tick_interp (a noisy task) plus
  one crossplay 200k answer, both directions — no systematic answer change from kv-resident on NVIDIA. The lane keeps it.**
  Lane back up 02:36. `output/t136-st0230-hard-256k{,-nokvres}.json`.

## Maydo (logged 2026-12-09, not queued; GPU1/GPU2 need no lane window)

1. Ternary-Bonsai-2.5-27B `Q2_0` (prism-ml, 7.7 GB, stock llama.cpp) and MiniCPM5-15B-A2.5B (openbmb, Q4_K_M 9.1 GB): spot, then the
   default set if they pass — the 8 GB and 12 GB tier picks. ~1 h each on a 3090 + ~17 GB of downloads.
2. ISTA-DASLab Qwen4-35B-A3B GSQ-RCO IQ3_S (16.6 GB + the n-gram file Q8_0 21.8 GB, in RAM) vs our Q2_K on spot, gamedev, ctxcode —
   the 16 GB-tier Qwen4. ~2 h + 38 GB.
3. Strata's two-GPU verify crash on the two 3090s with `--conversation-cache-mib 0`, then with the cache on: the evidence the
   upstream draft (`docs/strata-2gpu-verify-crash.md`) lacks. ~1.5 h, GPU0 untouched.
4. Hosted ceiling: one frontier model on gamedev (~$10-20, sends task content out) — needs the user's go-ahead at the time.
5. A 4th/5th Qwen4 reasoning run, only if a decision hangs on ±0.03.
6. Re-check Strata's two-GPU verify crash on **v0.2.29** first (two 3090s, ~1 h, no lane impact); if it is gone, the long-context
   two-GPU option is usable and nothing needs reporting (replaces item 3's order: v0.2.29 first, then the cache on/off test).
8. Qwen4 with more active experts: our GGUF on llama.cpp with `--override-kv qwen4exp.expert_used_count=int:12/16` on a 3090 (spot +
   gamedev): does quality rise (A10B beat A3B before) and at what speed? No download. (Prompted by Veloxy-Qwen4-35B-A9B, 12-10.)
9. Nanbeige4.3-3B (looped 3B agentic, GGUF ~2 GB): spot, with item 1's small-tier candidates.
10. After the lane watch: 3090 tests one at a time (one model server loading beside the lane, ~25 GB RAM free), and check whether lane
    faults line up with test starts and stops — that decides whether tests beside the lane are safe under WSL at all.
11. Bonsai-2.5-27B on gamedev + fastengine (vs gemma4:12b-qat), then Nanbeige4.3-3B (item 9) and the ISTA Qwen4 GSQ-RCO (item 2).
12. Strata upstream report: **likely moot since 2026-12-20** — the single-GPU lane faults follow NVIDIA driver resets of the 4090
    (item 24), not a Strata bug; the two-GPU verify crash draft stays as it is. Send only on the user's word.
13. Waiting on others, unchanged: the porting session on the lane, the vLLM ally's ctxcode score, the NAS move.
14. Swift-Qwen4-35B-A3B GSQ-RCO IQ3_S (ukisai, 58 GB with the n-gram shard) and AtomicChat's Qwen4 Pi-LoRA step 070 vs our Qwen4 on
    spot + gamedev (one 3090 each, one at a time beside the lane). REAP-Qwen4-27B-A3B Q4_K_M (31 GB) only if a 16-24 GB Qwen4 is wanted.
15. llama.cpp master past master3 (qwen4exp QSA row lists `d521ac526c`, PLE conv): a new worktree, Qwen4 3-task speed check + ctxcode
    on a 3090 vs master3.
16. **DONE 2026-12-17 (t137): v0.2.32 lane setup on GPU0 (lane stopped) passed** — smoke 12/12, bench 6/6 seq 90 s / par 64 s
    (t133 on v0.2.29 GPU1: 243 / 148 s), game-dev 3/4 (node_room_authority), structured 10/10, alias 200, soak 10/10 at 60-80 s;
    built with the same q4_lite recipe (`~/GIT/Strata-0232`, `strata 0.1.81`; the package's main `strata` is a q4_lite build).
    **Lane switched to v0.2.32 on 2026-12-17 21:20** (host.env + strata.json exe/cwd; rollback v0.2.29). Delete `~/GIT/Strata-main`
    once v0.2.32 has settled (user; about a week without faults). Was: **Strata v0.2.32 for the lane** (replaces v0.2.30; 2026-12-15, engine 0.1.81): on NVIDIA every Qwen4 build now runs on the
    main `strata` engine (`strata-q4-lite` is gone from the NVIDIA package; our lane binary is a `-DSTRATA_GEOMETRY=q4_lite` build:
    check how the main engine is built from source and whether it takes our UD-Q4_K_XL pack and trunk unchanged). Its notes: main
    engine 2-8% behind q4-lite in prompt time with 3-4 chats on 24 GB, writing about equal. Lane setup test **with the lane down**
    (256k beside the lane hangs the PC), on GPU0 if possible. kv-resident A/B done (t136: no answer change).
17. **t138 done 2026-12-18: QUASAR-QAT Q4_K_M rejected** — reasoning 32k gamedev 0.74 / fastengine 0.41 vs unsloth UD-Q4_K_XL
    0.84 / 0.62 (t131, same 49 tasks); off: spot 9/10, gamedev 0.64 vs ggml-org Q4_K_M 0.68 (t113); no NVIDIA driver events during
    the run. Was: QUASAR-QAT Qwen4 Q4_K_M (21.5 GB vs unsloth UD-Q4_K_XL on llama.cpp (spot + gamedev, reasoning off and high) — a smaller file
    for 24 GB cards and the Strix Halo. Swift-Qwen4 done (t136, rejected).
40. **Network (2027-01-01):** ssh drops coincide with the dev PC vanishing from ARP for a moment; this PC's WiFi is clean (5 GHz ch 100 = DFS, 100%, 1201 Mbit/s, no errors). Ask the network admin to move 5 GHz to a non-DFS channel (36-48) and check the router log for radar/DFS events. (t149 Agnes full profile queued 01-02..01-04.)
39. **Image-model follow-ups for Nornloom (2027-01-01): DONE 18:56** (512 ~4/8, Turbo ~3/8 with base LoRA, painted 6/8 + 2 borderline; reply 3). Were: 512x512 with the pixel LoRA, Z-Image-Turbo
    (base LoRA, no LoRA, a Turbo-trained LoRA), then the **painted test on drummyfish's "Fantasy RPG Icons" 1-3** (OpenGameArt, CC0,
    one painter, 128 px, painted backgrounds). **Later candidates:** (1) **Flare weapon icons 2** (Clint Bellanger, CC0,
    opengameart.org/content/flare-weapon-icons-2): 10 painted-over-render weapons, 256 px, one light and angle, flat black background;
    all weapons, so pair it with the other Flare icon sets or judge on non-weapon subjects; (2) **Glitch sprites** (Tiny Speck, CC0,
    opengameart.org/content/glitch-sprite-assets-huge-collection, 2 x 185 MB 7z): soft, no outlines, transparent, a studio style;
    mostly small sprites and animation strips, props not buildings; archive 1 is in ~/.cache/zimage-trial/style/glitch. Best of all
    would be the ally's designer's own painted building icons, if they agree.
38. **2027-01-01:** (b2) **Agnes spot 10/10 (t148, 91 tok/s, node_paratrooper PASS): full profile next.** (a) Z-Image trial DONE: LoRA 7/8 same hand (6/8 at 16 px), baseline 0/8; ~80 s / 1024 picture, 23.3 GB peak on a 3090; reply sent via Kjell.
    (b) Agnes 3.1 Flash downloaded, not run: spot first, lane-down window (36 GB, spills to RAM). (c) t146 remainder (fe_solo_server
    + 3 fastengine, Rust) waits: the 4090 faulted on that split. (d) NAS: compare checksums, then delete the 4 local archive files
    and mark their model lines. (e) January 2027 report not started. (f) earlyoom snapshot review ~01-07.
37. **2026-12-31:** (a) **t147: Strata v0.2.47 passed the lane setup on GPU1** (smoke 12/12, bench 6/6 seq 155 s / par 151 s,
    game-dev 4/4 505 s, structured 10/10, soak 10/10 at 100-183 s; 4 x 64k beside the lane): ≈ or better than v0.2.29 on a 3090,
    not the claimed +49% (a 4090 claim). **Next: the lane switch on the 4090** (`~/GIT/Strata-0247`, build with gcc-13; profile
    rig-qwen4 strata.json/host.env), a short lane-down window, user's go-ahead. (b) t146 Mistral 5 Nano fastengine 11/13 (0.85) so
    far; fe-b's last 4 + Rust on 01-01 02:00. (c) Fixed: lanes-window under `timeout` (the 5 h outage), lanewatch's 3 h net
    (`config/lane-hold`), the music guard's blind stop. (d) The aw-music door also forwards to the lane (8080) for LAN/VPN allies;
    the dev PC is at 192.168.0.102 now (allowed beside .103; a DHCP reservation is the network admin's). (e) earlyoom by RSS +
    snapshots: read `/var/log/earlyoom-snapshots.log` ~01-07, then the battery slice cap 48 -> ~24 GB.
36. **Open 2026-12-30:** (a) t146 Mistral 5 Nano fastengine + Rust queued nightly 02:00-07:00 (12-31..01-02; night 1 not quiet,
    Skred renders). (b) **Strata v0.2.47 lane test** on GPU1 beside the lane (Qwen4 +49% gen / +77% at 128K on 4090 per notes).
    (c) **Mistral 5 Nano IQ2_XXS (28 GB) on Strata, one 24 GB card** (notes: ~200 tok/s on a 4090): a possible one-card lane with
    gamedev ~0.9; test on GPU1 first. (d) vLLM ally: stay on window G (v0.36.0 lacks the QSA fix); window H only on a later main.
35. **No-3090-work rule LIFTED 2026-12-27 (user):** ~44 h without an NVIDIA driver event since TdrDelay 60 went live. Tests on
    GPU1/GPU2 beside the lane again under `gpu0-guard.sh`; the reset watch keeps running; the helper guide tells the allies. Next:
    the Strata v0.2.44 lane test (on GPU1 beside the lane now possible), Mistral 5 Nano fastengine/Rust (two GPUs: still a lane window).
34. **t145 done (night 2026-12-26/27, 00:53-03:38, lane down): local Mistral 5 Nano (ISTA IQ3_S, effort high, 48k, --num-ctx
    65536) gamedev 0.927, 29/32 — identical to hosted (t141) and the best local gamedev score of any model** (Qwen4/Strata with
    reasoning 0.88), at ~82 tok/s on the 4090 + a 3090. 0 answers context-capped (t144 had 17), 2 budget-capped. No NVIDIA driver
    event. It needs both cards (40 GB), so it is not a one-card lane; next: fastengine and Rust, and Strata v0.2.44's Nano engine.
33. **t144 done (night 2026-12-25/26, started 05:10 once quiet):** **Muse-Glimmer-1.5-30B INT4, effort low, one 3090 beside
    the lane: default set 37/39 (0.974; only node_paratrooper and context_256k fail), fastengine 0.635 (9/17), Rust 0.764 (6/10)**
    at ~30 tok/s — with gamedev 0.77 (t140) a full profile: the best single-card all-rounder after Qwen4 with reasoning.
    **Mistral 5 Nano locally (ISTA IQ3_S, effort high, GPU0+GPU1, lane down 06:03-07:52): spot 9/10 (= hosted), gamedev 0.458 —
    but 17 of 32 answers were cut by the CONTEXT (the tasks' 24,576/32,768), not the 48k budget: no --num-ctx was passed. Of the 15
    that fit, 14 passed.** ~93-95 tok/s on the unlocked 2-GPU split. Re-run gamedev with `--num-ctx 65536`. bench now flags such
    answers (`ctx_full`) and warns at start when --num-predict cannot fit (`cac30bc`, tests/test_answer_room.py). **TDR record: Muse
    loaded and ran on GPU1 beside the lane 05:10-06:02 (the first model load on a 3090 beside the lane since TdrDelay 60), then two
    GPUs for 1 h 50 min: no NVIDIA driver event, no guard stop, no lane fault.**
32. **The music worker (GameWorks §1012) is live for the dev PC (2026-12-25 21:17):** ACE-Step 1.5 as `aw-music` on GPU2
    (worker-service-provider `music/`), acceptance 1-7 + the ally side of 8 passed (the dev PC through the `aw-music` ssh door,
    from 10.8.0.6); the host tunnel (2227) was refused (the host's `PermitListen`) and is off by the user's choice until the dev PC
    has tested. A 30 s render takes 3.3 s, a restart 14.7 s. It counts as 3090 work beside the lane for the TDR question.
31. **Headless Chrome on GPU1 (trial, 2026-12-25 17:30):** another session's three Playwright pages (`dbg_feel.mjs`) held ~10
    cores in SwiftShader (CPU WebGL), load 40. Tested: `DISPLAY=:0 GALLIUM_DRIVER=d3d12 MESA_D3D12_DEFAULT_ADAPTER_NAME=3090` +
    `--use-gl=angle --use-angle=gl --enable-gpu --ignore-gpu-blocklist` → WebGL renderer "D3D12 (NVIDIA GeForce RTX 3090)", memory
    on GPU1 (the first 3090 by name), no driver event, lane unaffected; `--use-angle=vulkan` stays llvmpipe. Message sent to the
    allies (one session at a time, report times); setup in llm-service-provider `local-helper-guide.md`. Also a TDR-fix check: match
    the sessions' times against the reset watch (`output/reset-watch-20261225/`, running since 17:18).
30. **2026-12-25 16:24 crash and the TDR finding.** `aw-music-try.sh`'s first render on GPU2 (ACE-Step, PyTorch) was reset by
    Windows (nvlddmkm 153 "GpuRcReset TDR occurred on GPUID:600"); the PC hung ~4 min and bugchecked **0x133 DPC_WATCHDOG_VIOLATION**
    (Param1 1), minidump `C:\Windows\Minidump\122526-10890-01.dmp` (not analysed: cdb is refused from WSL; WinDbg as admin,
    `!analyze -v`). The month's 80 resets by GPUID: 12-05..07 43 × 4090 + 6 × GPU1 under gpt-oss/llama.cpp on all three cards (before
    the Strata lane), 12-10..22 31 × 4090 (Strata lane, mostly with a 3090 busy), 12-25 1 × GPU2 (PyTorch alone) → **Windows' 2 s TDR
    limit, not llama.cpp, Strata or our polling.** TdrDelay 60 became live with that reboot; the same render then ran clean (3.3 s for
    30 s of audio, no event; music acceptance 1-7 passed). The guards matched `\Device\Video12`, which is every NVIDIA GPU (stricter
    than meant, safe); the music guard now also never looks back past the boot and names the GPU. Next: a few clean days, then retry
    3090 work beside the lane under the guard. Reset watch logs: `output/reset-watch-20261225/`.
29. **Memory runaway 2026-12-25 ~12:15-14:17:** RAM + 24 GB swap full, load 116, 98% system time; the user killed the lane's
    `strata-host` (35 GB, the biggest process, so the one the kernel kept reclaiming from), Strata restarted the engine 14:21, lane
    ok 14:22. Cause: the RAM-disk `/tmp` at ~33 GB (one session's renders 15 GB in its scratchpad, morrowind-skred 4.8 GB, two older
    sessions 4.5 GB each) on top of the lane and other sessions. Done: 41 old scratch folders (21 GB, untouched > 12 h) deleted;
    `/tmp` capped at 20 GB in `/etc/fstab` (8.3 GB used after); allies told to write big output to `~/.cache/<project>`; lane units
    `OOMScoreAdjust` -800/-900 (llm-service-provider, needs `./install.sh`). Open: earlyoom (none installed; with swap the box
    thrashes rather than kills).
28. **2026-12-22/23: both runs failed to happen.** t143 (Muse-Glimmer on GPU2 beside the lane): the 4090 reset (nvlddmkm 153 at
    12:08:27, 40 s after the model began loading on GPU2; another at 12:09:26) and `gpu0-guard.sh` stopped it after 61 s, as designed
    — **GPU2 is no safer than GPU1: no 3090 work while the lane serves.** The lane survived both resets (no restart). t142 (v0.2.37
    lane setup) skipped at 05:00: its gate `pgrep -f q-t143.sh` matched a leftover shell of my own launch command — gate on PIDs.
    **t142 re-queued for 2026-12-24 00:10-05:00** (build ok: `~/GIT/Strata-0237`, strata 0.1.89). Muse's remaining sets need lane-down
    windows (1-2 h chunks).
27. **t142 done 2026-12-24 (lane stopped 00:10-00:34): Strata v0.2.37 lane setup on GPU0 passed everything** — smoke 12/12,
    bench 6/6 seq 82 s / par 84 s (v0.2.32 t137: 90 / 64 s), **game-dev 4/4** (v0.2.32 3/4), structured 10/10, alias 200, soak
    10/10 at 81-91 s (v0.2.32 60-80 s). Not switched: v0.2.41/0.2.42 (engine 0.1.93/0.1.94) followed with more Qwen4 speed work,
    so the next lane test should use v0.2.42. Was: **Strata v0.2.37 (2026-12-21) — the next lane candidate:** a Qwen4-only engine release ("performance, long-context,
    concurrency, stability"; other engines unchanged): on an RTX 4090 Compact-v3 prompt reading 2.24× (4K) / 1.92× (16K),
    UD-Q4_K_XL writing +17-24% elsewhere, DFlash 2 drafting on by default (claimed bit-exact), auto KV spill for 128K-512K, an 11.8M-
    token soak. Test like t137: build `--target strata` (q4_lite), lane setup on GPU0 with the lane stopped (lanes-window), then
    switch with v0.2.32 as rollback. Check whether DFlash 2 needs a draft file for our UD-Q4 pack and whether it changes answers.
26. **Battery lane 2026-12-22 00:06-00:27:** the dev PC's neighbour entry cycled INCOMPLETE/FAILED again; a manual longer ping
    fixed it; aw-portwatch now flushes an unresolved entry and pings 3 × 2 s (installed 09:07, batteryrunner PLAN.md §14).
25. **t141 done 2026-12-21 (user go-ahead): Mistral 5 Nano on OpenRouter** (host Mistral, reasoning on, 48k budget; $0.21 in
    all): **spot 9/10, gamedev 0.93 (29/32; older 28: 0.92, 25 passes; new four 1.00), fastengine 0.89 (15/17; older 16: 0.94),
    Rust 0.90 (9/10)**, one answer out of budget per set — the best scores on every one of these sets, hosted or local, from one
    run (hosted answers vary ±0.06). It is NemoChonk-Nano-95B-A7B: our local Q2_K at effort low gave spot 8/10 and 0.47 on 17
    gamedev tasks (t140), so the quant and the effort level cost a lot. Next: Strata v0.2.36's own engine (Compact 35.5 GiB / Ultra
    47 GiB, ~100-140 tok/s on a 4090 per its notes) with reasoning on, lane stopped.
24. **Lane outage 2026-12-20 04:47-07:30 (first on v0.2.32), during t140's NemoChonk run on GPU1+GPU2:** Strata SIGABRT at
    04:47 (a request with 0 tokens in 397 s); lanewatch's `llmctl restart backend` hung 600 s (systemd SIGKILLed a stuck
    `nvidia-smi`), the unit came back at 05:19-05:28, died again ~06:07 and ~06:44, and the one-restart-an-hour limit kept it dead
    until 07:28 (lane ok 07:30). The gateway itself timed out twice (04:41, 06:34). **Windows' NVIDIA driver log: 31 FECS
    exceptions (nvlddmkm 13) and 8 GPU resets (153 = TDR) since 12-17, every one GPUID 100 (\Device\Video12 is every NVIDIA GPU, see item 30) = GPUID 0x100 = bus 01:00 =
    the 4090** (the lane's and the desktop's card), and all while a 3090 was busy (SelfForge 12-17, Muse-Glimmer and NemoChonk
    12-20 from 02:19). So the fault chain is: work on a 3090 → driver resets the 4090 → lane engine aborts. **Done 12-20:**
    TdrDelay/TdrDdiDelay = 60 set by the user (active after the next Windows reboot — the host has run since 11-30); lanewatch
    restarts again within the hour after the lane served (max 3/h, llm-service-provider 6bfd270); 3090 work beside the lane only on
    GPU2 under `./gpu0-guard.sh <pid>` as a trial (user: "the other 3090"; GPU2 sits on its own x4 link, bus 06:00).
23. **t140 done (night 2026-12-19/20):** **Muse-Glimmer-1.5-30B INT4, effort low, one 3090: spot 8/10, gamedev 0.77 (24/32
    passes)** at ~28 tok/s — above Qwen4 with reasoning off (0.64-0.72) on one card; fails para_core/paratrooper. NemoChonk-Nano
    Q2_K on two 3090s: spot 8/10 (same two misses, 1 out of budget) at ~61 tok/s (clocks not locked); gamedev cut at 17/32 by the
    07:30 end (partial 0.47). Was: **t140 running (night 2026-12-19/20, from ~01:10):** llama.cpp master4 `f81a5a79b0` (`~/GIT/llama.cpp-master4`, built with
    the AMX header workaround). Muse-Glimmer-1.5-30B INT4 on GPU1 and NemoChonk-Nano Q2_K on GPU1+GPU2, both `reasoning_effort` low
    (neither template has an off: Muse low/medium/high/xhigh default xhigh, NemoChonk low/high/max default high), 16k budget:
    spot, then gamedev. Files `allmodels/muse-glimmer/`, `allmodels/nemochonk/` (SHA256 checked).
22. **New, missed by the scouts until 2026-12-20 (the trending query hit HF's 429 and my reading filtered too hard):**
    **Muse-Glimmer-1.5-30B** (meta-models, 12-10, Apache-2.0; dense 30B with a vision encoder, built for agentic coding, 1M
    context; INT4 QAT as Q4_K **15.7 GB** + a 1.9 GB DFlash-2 drafter; claims DeepSWE 74.1, Terminal-Bench 34.9) — a 16/24 GB-tier
    candidate: spot + default set + gamedev on GPU1. **NemoChonk-Nano-95B-A7B-Preview** (Mistral 5, 12-17; 512 experts, 6.7B active,
    MTP; llama.cpp master since #35028/#35052 of 12-17/18; ggml-org Q2_K 44.2 GB, MXFP4 53.4 GB; Strata v0.2.35 runs it, Compact
    35.5 GiB) — a 2× 3090 (Q2_K) or Strata one-GPU candidate. Both need a llama.cpp master past 12-18 (new worktree).
21. **t139 (night 2026-12-18/19): inconclusive, re-run.** loyal-6gb (31 tok/s on a 3090): csv_nordic 13/14, node_slugify a
    repetition loop at temperature 0 (NO_BLOCKS at 8,000 tokens), then the server was gone and bench died after 3 of 39 tasks on a
    race between the stall watch's `stop()` and the main loop's (fixed 2026-12-20: `stop()` under a lock,
    `test_concurrent_stop_does_not_raise`). Sharp template A/B: only the two reasoning-off arms ran, and slowly (`-ngl 999` made
    `--fit` abort, so the layout was not the planned one; seq bench 1,292 s): **same pass rates (add, seq 6/6, par 6/6) but Sharp
    used 68% more output tokens on seq (7,260 vs 4,327) and 41% more on par** — no sign of its claimed savings; not adopted.
20. **New 2026-12-18 evening:** ManniX-ITA Qwen4-27B-A3B-Coder (Qwen4-35B-A3B with 64 of 256 experts per layer pruned for coding /
    tool use, rebuilt 12-17; IQ3_M 24.9 GB / IQ4_XS 27.2 GB incl. an 11.5 GB 4-bit n-gram table; the tiel-coder author) — spot +
    gamedev on GPU1 vs qwen4:35b-a3b-q2k. vLLM `d49ef3b98`: DSpark/DFlash speculative decoding for Qwen4Exp (serving speed for the
    ally; changes greedy outputs, keep out of benchmarks).
19. **t139 queued for the night 2026-12-18/19 (GPU1, 00:10-07:30):** loyal-6gb on the default set (patched llama.cpp
    `~/GIT/llama.cpp-loyal` = 1f1e6cb26 + LoyalAI's TQ1_0/Hadamard patch), then the Sharp-template A/B on Qwen4 UD-Q4_K_XL via
    Claude Code selftest (`~/GIT/Strata-data/usability-t139/`, 4 arms: stock/sharp × reasoning off/high). Note: Sharp maps
    `medium` to high and is terse by default. QUASAR files deleted 12-18. Was: **New 2026-12-18:** Nail-Qwen4-35B-A3B (unsloth UD quants with a "Sharp" agentic chat template; same weights, so try the
    template alone on the lane's Claude Code selftest first) and LoyalAI loyal-6gb (ternary Qwen3.8-27B, 5.7 GB; vs Bonsai-2.5-27B Q2_0
    for the 8 GB tier).
18. **SelfForge done (t137): IQ2_XS spot 3/10, gamedev 0.08 (0/32): rejected, file deleted 12-17.** ISTA K-quants still open. Was: SelfForge-35B (joshuaswarren, Qwen4-35B-A3B coding LoRA trained on compile-and-verify loops; Q4_K_M
    36.1 GB, IQ2_XS 23.1 GB) and ISTA-DASLab's K-quant GSQ-RCO Qwen4 builds (Q4_K_S: same top answer 97.1%, KL 0.021 vs unsloth
    UD-Q4_K_XL 97.7% / 0.015; Strata v0.2.32 4090: Q4_K_S 8,094 tok/s reading 16k, 406 writing with MTP) — spot + gamedev on GPU1
    with a short window, one at a time.
7. Remove the v0.2.27 worktree `~/GIT/Strata-main` after about a week on v0.2.29 (it is the lane's rollback until then).

## Later (not queued)

- A fourth Qwen4 reasoning run is done (means of four); a fifth only if a decision hangs on ±0.03.
- GLM-5.1 / Kimi image tasks at a larger budget: skipped (hosted image answers ran past 48k).
