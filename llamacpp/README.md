# llamacpp — build helpers

Scripts for building llama.cpp with CUDA support on Ubuntu.

## Prerequisites

### 1. Clone llama.cpp

Clone the repo next to `ollama-code-bench` (or anywhere — the script auto-detects):

```bash
git clone https://github.com/ggerganov/llama.cpp ~/GIT/llama.cpp
```

Or override the path:

```bash
export LLAMA_SRC_DIR=/path/to/llama.cpp
```

### 2. CUDA 12.8+ (required for Blackwell GPUs — RTX 5000 series)

The RTX 5060 Ti and other Blackwell GPUs use compute capability `sm_120a`. CUDA 12.0 and earlier **cannot compile for this architecture** — nvcc will hard-fail with:

```
nvcc fatal : Unsupported gpu architecture 'compute_120a'
```

You need CUDA 12.8 or newer. Install on Ubuntu 24.04:

```bash
# Add NVIDIA's package repo
wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-keyring_1.1-1_all.deb
sudo dpkg -i cuda-keyring_1.1-1_all.deb
sudo apt-get update
sudo apt-get install cuda-toolkit-12-8

# Add to PATH (also add these lines to ~/.bashrc for persistence)
export PATH=/usr/local/cuda-12.8/bin:$PATH
export LD_LIBRARY_PATH=/usr/local/cuda-12.8/lib64:$LD_LIBRARY_PATH

# Verify
nvcc --version   # should print: release 12.8, ...
```

> **Ubuntu 22.04?** Replace `ubuntu2404` with `ubuntu2204` in the URL above.

---

## Build

```bash
# From the ollama-code-bench root:
./llamacpp/build-llama.sh
```

The script will:
1. Detect Ubuntu and CUDA versions — block if CUDA < 12.8 on a Blackwell GPU
2. Check and install missing packages (`cmake`, `build-essential`, `libcurl4-openssl-dev`)
3. Build with `-DGGML_CUDA=ON -DGGML_CUDA_GRAPHS=ON -DCMAKE_BUILD_TYPE=Release -j$(nproc)`
   (`GGML_CUDA_GRAPHS` added 2026-09-04 — required for the `GGML_CUDA_GRAPH_OPT=1` runtime env
   var to do anything at all; it's OFF by default upstream and the env var is a silent no-op
   without it. See the qwen4exp row below before relying on this for multi-GPU speed, though —
   it measured *worse*, not better, on this rig's 3-GPU `--fit` setup.)
4. Verify `llama-server` binary and print its version
5. Prompt to install `llama-server` to `/usr/local/bin`
6. Prompt to install an optional systemd service with MoE-optimised flags

If a previous build failed (e.g. due to wrong CUDA), clean first:

```bash
rm -rf ~/GIT/llama.cpp/build
./llamacpp/build-llama.sh
```

---

## Use with ollama-code-bench

After a successful build:

```bash
# If you chose not to install to /usr/local/bin, point to the local binary:
export LLAMA_SERVER_BIN=~/GIT/llama.cpp/build/bin/llama-server

# Set the GGUF model directory
export LLAMA_MODELS_DIR=/path/to/gguf/models

# Run the benchmark with the llama-server backend
./compare.sh --backend llama-server

# Compare against a previous ollama run
./compare-results.sh output/results-compare.json output/results-compare-ls.json
```

---

---

## Architecture minimum-commit requirements

Some model architectures require a specific minimum llama.cpp commit. Building from the latest `master` is always safe; older checkouts may fail with `unknown model architecture: '<name>'`.

| Architecture | Model | Min commit | PR |
|---|---|---|---|
| `mellum` | JetBrains Mellum2-12B-A2.5B | `4fb16eccc` | #23966 |
| Gated DeltaNet hybrid | qwen3.8:27b | `0d0bfcd4f` (qwen35.cpp merge, ≥ 2026-08-13) | — |
| `qwen4exp` (Gated DeltaNet+QSA hybrid) | qwen3.8-flash-next | `6c84c7d5d` (PR #27742, native support) minimum; **pin to `67a17c17c` for correct speed** | #27742, #27880 |

If you see `error loading model: unknown model architecture: 'mellum'` (or `qwen4exp`, or the
DeltaNet arch name), update and rebuild:

```bash
cd ~/GIT/llama.cpp
git pull
cmake --build build --config Release -j$(nproc)
```

**⚠ For `qwen4exp` (qwen3.8-flash-next) specifically, do NOT just build latest `master`.**
**Three independent later commits have now regressed this model** — `49c0dc82b` (confirmed
2026-09-04, 27–55% slower on longer-generation tasks), `d81aef199` (confirmed 2026-09-25, worse
still: -81%/-79% on the same two tasks), and `bed0a8566` (confirmed 2026-10-03, -64.5%/-72.5%
**and the first to also break `node_paratrooper` capability outright**, not just slow it down).
A newer multi-GPU CUDA-graph optimization (`GGML_CUDA_GRAPH_OPT=1`) also measured *worse* on
this rig's topology, not better. The speed regression has been root-caused via `git bisect` to
commit `c61b98b875` (#25444) — a scalar-to-accessor change in `build_moe_ffn` made for an
unrelated model — but **an actual fix attempt (branch + patch + rebuild, 2026-10-04) did NOT
restore speed**; the investigation is closed as "pin stands, root cause narrowed but not found."
This architecture is under fast-moving, non-monotonic upstream development — **checkout
`67a17c17c` explicitly** (`git checkout 67a17c17c` before building) rather than `master`, and
re-verify speed AND `node_paratrooper` determinism (not just the 3-task speed comparison —
`python_hashmap`, `python_expr_eval`, `python_safe_div`) before trusting any newer commit for
this model. Full history in this repo's `CLAUDE.md` and `next-runs.md`.

---

## Dual-GPU setup (llama-server)

For llama-server on two GPUs, llama.cpp uses `--tensor-split` for dense models and `--n-gpu-layers 999` for MoE models (expert routing handles distribution automatically). For the benchmark harness, add `tensor_split=1|1` (pipe-separated — the harness converts `|` to `,` for the flag) to the model params in the `.txt` model file.

Most dual-GPU work in this repo uses **vLLM** (`tp=2`) since it handles tensor parallelism more reliably for large GGUFs. See `models/2x24gb.vllm` for the ready-to-run dual-GPU model set:

```bash
export LLAMA_MODELS_DIR=/path/to/gguf/models
./compare.sh --backend vllm --model-file models/2x24gb.vllm
```

Models pre-configured for dual 24 GB GPUs (48 GB total): `llama3.3:70b`, `qwq:32b`, `qwen2.5-coder:32b`, `qwen3-coder-next` (commented until GONE repo resolved), `qwen3-coder-480b` (commented until vLLM MoE GGUF fix lands).

**HF_TOKEN required** for `llama3.3:70b` (gated meta-llama repo). Populate `HF_TOKEN.txt` in the repo root or set `HF_TOKEN` in your environment.

---

## Replicating on a new machine — checklist

1. **Clone repos:**
   ```bash
   git clone https://github.com/ggerganov/llama.cpp ~/GIT/llama.cpp
   git clone <this-repo> ~/GIT/ollama-code-bench
   ```

2. **Build llama.cpp** (CUDA support, Ampere/Ada/Blackwell):
   ```bash
   cd ~/GIT/ollama-code-bench
   ./llamacpp/build-llama.sh
   ```

3. **Set environment variables** (add to `~/.bashrc`):
   ```bash
   export LLAMA_SERVER_BIN=~/GIT/llama.cpp/build/bin/llama-server
   export LLAMA_MODELS_DIR=/path/to/gguf/models
   export HF_TOKEN=hf_...          # needed for llama3.3:70b and other gated models
   ```
   Or populate `HF_TOKEN.txt` in the repo root instead of `HF_TOKEN`.

4. **Install Python/Node/dotnet dependencies:**
   ```bash
   ./install.sh
   ./preflight.sh   # verify everything
   ```

5. **Download GGUFs** (models with live HF repos):
   ```bash
   ./fetch-hf.sh models/default.txt
   ./fetch-hf.sh models/2x24gb.vllm   # for dual-GPU models
   ```

6. **⚠ Copy GONE GGUFs manually** — these HF repos no longer exist; files must be
   transferred from the original machine (e.g. via `rsync` or external drive):

   | Model | File | Used in |
   |---|---|---|
   | `noctrex-qwen3.6:35b` | `Qwen3.6-35B-A3B-MTP-MXFP4_MOE.gguf` | `default.txt` |
   | `qwen3-coder:30b-1m` | `Qwen3-Coder-30B-A3B-Instruct-1M-Q4_K_M.gguf` | `default.txt` |
   | `gemma4:26b` | `gemma-4-26B-A4B-it-UD-Q4_K_M.gguf` | `default.txt` |
   | `qwen3-coder-next` | `Qwen3-Coder-Next-Q4_K_M-0000{1-4}-of-00004.gguf` | `experimental.txt` |
   | `gemma4:31b` | `gemma-4-31B-it-Q4_K_M.gguf` | `experimental.txt` |
   | `qwen3.8:27b` (original) | `Qwen3.8-27B-Q4_K_M.gguf` | `24gb.txt`, `2x24gb.txt` — **⚠ genuinely irreplaceable**: this exact file is the *only* build (of 6 independently tested, across every GPU config) confirmed to pass `node_paratrooper` on both single-GPU and 3-GPU. Deleted upstream 2026-08-19; do not delete the local copy. If you don't have it, use `bartowski`'s `Qwen3.8-27B-Q5_K_M.gguf` instead (single-GPU only, see `CLAUDE.md`) |
   | `ornith:1.5-9b` | `Ornith-1.5-9B-MXFP4_Q8_0-Imatrix.gguf` | `12gb.txt`, `16gb.txt` — deleted upstream as of the 2026-08-30 scout |
   | Qwen3.8-Flash-Next MTP companion | `Qwen3.8-Flash-Next-MTP-Q4_K_M.gguf` (store at `allmodels/MTP/`) | `qwen3.8-flash-next-ikllama` in `candidates.txt` (ik_llama.cpp `-md` flag) — source repo `dzannotti/Qwen3.8-Flash-Next-MTP-GGUF` has flip-flopped GONE/back/GONE across the 2026-09-06/07/08 scouts — treat as unreliable, do not depend on it being fetchable; the local copy is the only sure thing |
   | `qwen2.5-coder:32b-q4` / `qwen2.5-coder:32b` | `Qwen2.5-Coder-32B-Instruct-Q4_K_M.gguf` (Q5_K_M also referenced, less critical) | `24gb.txt`, `2x24gb.txt`, `3x24gb.txt` — the strongest coder in this whole benchmark (PERFECT 19/19). Source repo `bartowski/Qwen2.5-Coder-32B-Instruct-GGUF` briefly went GONE per the 2026-09-06 scout, back per 2026-09-07 — both quants fetchable again; the Q4_K_M file was safe locally throughout regardless |
   | `glm4.7-flash` | `GLM-4.7-Flash-MXFP4_MOE.gguf` | `24gb.txt`, `2x24gb.txt`, `3x24gb.txt`, `4x24gb.txt`, `default.txt` — Skill L4, L6-stepped completer. Source repo `noctrex/GLM-4.7-Flash-MXFP4_MOE-GGUF` went GONE per the 2026-09-07 scout; file already downloaded and safe locally, no longer fetchable fresh if ever lost |

   Transfer command (from old machine):
   ```bash
   rsync -avP /path/to/llama_models/*.gguf newmachine:/path/to/llama_models/
   ```

7. **Run the canonical benchmark:**
   ```bash
   ./compare.sh --backend llama-server   # single GPU (default.txt)
   ./compare.sh --backend vllm --model-file models/2x24gb.vllm   # dual GPU
   ```

---

## MoE expert cache (master >= 2026-10-08) and `--fit`

Mainline gained a VRAM cache for MoE experts kept in host memory (`--moe-cache-mib N`; single GPU in
#29887, multi-GPU in #30112, split across GPUs like the layers). It targets exactly the models this
repo runs with `--fit` and spilled experts (qwen3.8-flash-next, Swift-1.5). **`--fit` does not reserve
VRAM for it** — `common/fit.cpp` never reads the cache size — so raise `fit_target` by the cache's
per-GPU share (e.g. a 6144 MiB cache over 3 GPUs → `fit_target` 512 + 2048 = 2560), or the cache
allocation runs out of memory after `--fit` has filled the cards. The pinned `67a17c17c` binary does
not have the flag. A separate master build for testing lives in the worktree `~/GIT/llama.cpp-master`
(same CMake flags as the pin; at `1242be66f6` since 2026-10-21, which lost a leader's pass, so the pin stayed), used via
`LLAMA_SERVER_BIN=~/GIT/llama.cpp-master/build/bin/llama-server`;
the pinned build in `~/GIT/llama.cpp/build` stays the production binary. Evaluation in progress
2026-10-09 (`next-runs.md`).

**A model that needs an unmerged PR** (Inkling 2, Hy4-flash, SenseNova-Loop; 2026-11): build the PR in its own worktree, never in
`~/GIT/llama.cpp-master` (llm-service-provider's lane runs that binary):

```bash
cd ~/GIT/llama.cpp && git fetch origin pull/<N>/head:pr-<N> && git worktree add --detach ../llama.cpp-<name> pr-<N>
cd ../llama.cpp-<name> && cmake -B build -DGGML_CUDA=ON -DGGML_CUDA_GRAPHS=ON -DCMAKE_BUILD_TYPE=Release -DCMAKE_CUDA_ARCHITECTURES="86;89"
cmake --build build -j 12 --target llama-server
```

The first build fails at the web-UI step ("UI: missing required asset(s): workbox[hash].js"): a tagless PR worktree derives
a UI release number that does not exist (b2062). Copy the master build's UI and build again:
`rm -rf build/ui/apps/chat/dist && cp -r ~/GIT/llama.cpp-master/build/tools/ui/dist build/ui/apps/chat/dist` (copying before the
first build does not help: the asset step replaces it). Run with `LLAMA_SERVER_BIN=~/GIT/llama.cpp-<name>/build/bin/llama-server`.
Remove the worktree and branch when the model is deleted (`git worktree remove --force`, `git branch -D pr-<N>`).

**A second master worktree for new models** (2026-11-25): `~/GIT/llama.cpp-master2` (built at origin/master `79c69f4b06`, rebuilt to `8e23278c7c` on 2026-11-28), for
models master supports but the pin and the lane's `~/GIT/llama.cpp-master` (bcb015287) do not: Inkling-2-Mini (#32694),
DeepSeek-V4.1 (nace-ai's Coding file), and **recent Qwen3.8 GGUFs**: bartowski's DaisyRose-27B (quantised with b12412) fails on
the pin with `check_tensor_dims: tensor 'blk.0.ssm_beta.weight' not found` — a file made by a much newer llama.cpp may need
master. Merged support can also be for an earlier checkpoint: KRAFTON's Raon-1-mini release GGUF fails on master with
`wrong number of tensors; expected 736, got 731` because master has only the preview's support (#32176). **Split extra tensors** (an Engram/n-gram table shipped as its own file) load with `--ple`/`--shard FNAME` on master;
in a model line that is `ple=/abs/path/to/table.gguf_file`.

## Troubleshooting

| Error | Fix |
|---|---|
| `Unsupported gpu architecture 'compute_120a'` | Upgrade to CUDA 12.8+ (see above) |
| `unknown model architecture: 'mellum'` | `git pull && cmake --build build -j$(nproc)` in llama.cpp |
| `llama-server binary not found on PATH` | Set `export LLAMA_SERVER_BIN=~/GIT/llama.cpp/build/bin/llama-server` |
| `LLAMA_MODELS_DIR not set` | `export LLAMA_MODELS_DIR=/path/to/gguf` |
| `GGUF file not found` | Run `./fetch-hf.sh` for live repos; copy manually for GONE repos (see table above) |
| OpenSSL warning during cmake | Harmless — HTTPS is disabled but local serving is unaffected |
| Multi-GPU decode starts fast, then decays within an answer (gpt-oss:120b 3×24 GB: ~70 → ~8 tok/s); GPUs at P8/210 MHz while 30-45% busy | The Windows driver downclocks each GPU of a layer split as idle. Lock the core clock once per boot from an admin Windows shell: `nvidia-smi -lgc 1500,2500` (undo `-rgc`); for benchmark sessions also `-lmc` at each card's max memory clock (+17-39%, ~290 W idle, undo `-rmc`). `run.sh` warns when it isn't set. Not a llama.cpp issue (graphs, KV type, master, pipeline parallelism ruled out, 2026-10-12) |
| A split model's request never returns: GPUs idle, server spinning in libcuda (`cudaStreamSynchronize` on a scheduler copy) | Rare lost GPU completion on the WSL path (2026-10-09..12; not fixed by the clock lock). bench's stall watchdog stops the server after 300 s idle and moves on; `llamacpp/hangwatch.sh` captures evidence (gdb needs `ptrace_scope=0`) |
| `llama-server exited unexpectedly` with wrong model running | `_kill_port_occupant` fix is in `lib/llama_server_client.py` — stale server on the harness port (8099 since 2026-10-08, was 8080) is evicted automatically since 2026-06-07 |

**`~/GIT/llama.cpp-master3` (2026-12-04): a third master worktree at `72a780e6a6`** (past `74e7f44650`, #33626 "model: qwen4"),
built like master2 (`-DGGML_CUDA=ON -DGGML_CUDA_GRAPHS=ON -DCMAKE_CUDA_ARCHITECTURES="86;89"`, llama-server only) for Qwen4-35B-A3B,
which neither master2 (11-27) nor the pin can load. The pin and master2 stay as they are.

**`~/GIT/llama.cpp-msgfix` (2026-12-01): master2's commit `8e23278c7c` + one fix, branch `fix/anthropic-tool-result-order`
(`12531d2834`).** llama-server's Anthropic `/v1/messages` converter emitted a user turn's text blocks *before* its tool_result
blocks, so a user message with a tool_result image plus any sibling text (Claude Code adds one for large images: "[Image:
original 3811x2768, displayed at …]") put a user message between the tool call and its result; Gemma 4's template then drops
the result and its media marker, and the request fails with `mtmd_tokenize: number of media markers in text (1) does not match
number of bitmaps (2)` / HTTP 400 "Failed to tokenize prompt". The fix emits the tool messages first (Anthropic's own order).
Repro (gemma4:12b-qat + mmproj): before 3 of 4 tool-result-image shapes fail, after all pass. Upstream master `75bfc7de2e`
(2026-12-01) still has the old order: not yet reported upstream (user's decision). Only `llama-server` is built here
(UI, tests and examples off). Used by `i2t-agent.sh` via `I2T_LLAMA_SERVER`.
