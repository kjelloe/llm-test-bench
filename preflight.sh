#!/usr/bin/env bash
# Pre-flight check: verifies all dependencies before running the benchmark.
set -uo pipefail

# ── colours ──────────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; BOLD='\033[1m'; NC='\033[0m'

PASS=0; FAIL=0; WARN=0

ok()     { echo -e "  ${GREEN}✓${NC}  $*";            PASS=$((PASS + 1)); }
fail()   { echo -e "  ${RED}✗${NC}  $*";              FAIL=$((FAIL + 1)); }
warn()   { echo -e "  ${YELLOW}~${NC}  $*";           WARN=$((WARN + 1)); }
section(){ echo; echo -e "${BOLD}── $* ──${NC}"; }

# Parse all models/*.txt via model_config.py — outputs TSV: name\tgguf_file\thf_repo
# Falls back to empty if Python/lib not available.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_MODELS_TSV=$(python3 - <<PYEOF 2>/dev/null
import sys
sys.path.insert(0, '$SCRIPT_DIR')
from lib.model_config import load_model_file
from pathlib import Path
seen = set()
for f in sorted((Path('$SCRIPT_DIR') / 'models').glob('*.txt')):
    for cfg in load_model_file(f):
        if cfg.ollama_name in seen:
            continue
        seen.add(cfg.ollama_name)
        print('\t'.join([cfg.ollama_name, cfg.gguf_file or '', cfg.hf_repo or '']))
PYEOF
)

OLLAMA_URL="${OLLAMA_URL:-http://127.0.0.1:11434}"

echo -e "${BOLD}"
echo "╔══════════════════════════════════════╗"
echo "║  ollama-code-bench  preflight check  ║"
echo "╚══════════════════════════════════════╝"
echo -e "${NC}"

# ── 1. GPU ────────────────────────────────────────────────────────────────────
section "GPU"
if command -v nvidia-smi &>/dev/null; then
  mapfile -t GPUS < <(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null)
  if [[ ${#GPUS[@]} -gt 0 ]]; then
    for g in "${GPUS[@]}"; do ok "GPU: $g"; done
  else
    warn "nvidia-smi found but no GPUs reported — Ollama may use CPU"
  fi
else
  warn "nvidia-smi not available — Ollama will use CPU (slower)"
fi

# ── 2. Ollama ─────────────────────────────────────────────────────────────────
section "Ollama"
if curl -sf --max-time 3 "$OLLAMA_URL" &>/dev/null; then
  ok "Ollama reachable at $OLLAMA_URL"
  OLLAMA_UP=true
else
  fail "Ollama not reachable at $OLLAMA_URL — start with: ollama serve"
  OLLAMA_UP=false
fi

# ── 3. Models (ollama + GGUF) ─────────────────────────────────────────────────
section "Models  (models/*.txt)"
MODELS_DIR="${LLAMA_MODELS_DIR:-}"

if [[ "$OLLAMA_UP" == "true" ]]; then
  _OLLAMA_LIST=$(ollama list 2>/dev/null | awk 'NR>1 {print $1}')
else
  _OLLAMA_LIST=""
fi

if [[ -z "$_MODELS_TSV" ]]; then
  warn "Could not parse models/*.txt — is lib/model_config.py present?"
else
  while IFS=$'\t' read -r _name _gguf _hf; do
    [[ -z "$_name" ]] && continue

    # ── ollama status ──
    if [[ "$OLLAMA_UP" == "true" ]]; then
      if echo "$_OLLAMA_LIST" | grep -qxF "$_name"; then
        _ol="${GREEN}ollama ✓${NC}"
        _ol_ok=1
      else
        _ol="${RED}ollama ✗${NC}  (ollama pull $_name)"
        _ol_ok=0
      fi
    else
      _ol="${YELLOW}ollama ?${NC}  (not running)"
      _ol_ok=-1
    fi

    # ── GGUF status ──
    if [[ -z "$_gguf" ]]; then
      _gu="${YELLOW}gguf –${NC}  (not configured)"
      _gu_ok=-1
    elif [[ -z "$MODELS_DIR" ]]; then
      _gu="${YELLOW}gguf ?${NC}  (LLAMA_MODELS_DIR not set)"
      _gu_ok=-1
    elif [[ -f "$MODELS_DIR/$_gguf" ]]; then
      _gu="${GREEN}gguf ✓${NC}  $_gguf"
      _gu_ok=1
    else
      _gu="${RED}gguf ✗${NC}  $_gguf not in \$LLAMA_MODELS_DIR"
      _gu_ok=0
    fi

    # ── pick indicator based on combined status ──
    if   [[ $_ol_ok -eq 1  || $_gu_ok -eq 1  ]]; then
      echo -e "  ${GREEN}✓${NC}  $_name"
      PASS=$((PASS + 1))
    elif [[ $_ol_ok -eq 0  && $_gu_ok -ne 1  ]]; then
      echo -e "  ${RED}✗${NC}  $_name"
      FAIL=$((FAIL + 1))
    else
      echo -e "  ${YELLOW}~${NC}  $_name"
      WARN=$((WARN + 1))
    fi
    echo -e "       $_ol"
    echo -e "       $_gu"

  done <<< "$_MODELS_TSV"
fi
unset _name _gguf _hf _ol _ol_ok _gu _gu_ok _OLLAMA_LIST

# ── 4. Python + pytest ────────────────────────────────────────────────────────
section "Python"
if command -v python3 &>/dev/null; then
  PY_VER=$(python3 --version 2>&1)
  ok "$PY_VER"
  if python3 -m pytest --version &>/dev/null; then
    ok "pytest  $(python3 -m pytest --version 2>&1 | head -1)"
  else
    fail "pytest not installed — pip install pytest"
  fi
else
  fail "python3 not found"
fi

# ── 5. Node.js + npm ──────────────────────────────────────────────────────────
section "Node.js"
if command -v node &>/dev/null; then
  NODE_VER=$(node --version 2>&1)
  ok "node $NODE_VER"
  # node:test --test <file> requires Node 20+
  NODE_MAJOR=$(echo "$NODE_VER" | sed 's/v\([0-9]*\).*/\1/')
  if [[ "$NODE_MAJOR" -lt 20 ]]; then
    warn "Node $NODE_VER detected — Node 20+ recommended for node:test runner"
  fi
  if command -v npm &>/dev/null; then
    ok "npm $(npm --version 2>&1)"
  else
    fail "npm not found"
  fi
else
  fail "node not found — install from https://nodejs.org"
fi

# ── 6. .NET ───────────────────────────────────────────────────────────────────
section ".NET"
if command -v dotnet &>/dev/null; then
  DOTNET_VER=$(dotnet --version 2>&1)
  ok "dotnet $DOTNET_VER"
  DOTNET_MAJOR=$(echo "$DOTNET_VER" | cut -d. -f1)
  if [[ "$DOTNET_MAJOR" -lt 9 ]]; then
    warn ".NET $DOTNET_VER — .NET 9+ required by dotnet_sas and the gamedev C# tasks"
  fi
  # The gamedev C# tests run on net9.0, the fastengine tasks on net10.0 (as fastengine itself, since 2026-10-14).
  dotnet --list-runtimes 2>/dev/null | grep -q '^Microsoft.NETCore.App 9\.' \
    || warn "no .NET 9 runtime — dotnet_sas and the gamedev C# tests run on net9.0"
  dotnet --list-sdks 2>/dev/null | grep -q '^10\.' \
    || warn "no .NET 10 SDK — the fastengine tasks (fe_*) target net10.0"
else
  fail "dotnet not found — https://dotnet.microsoft.com/download"
fi

# ── Display stack for fastengine_gl (software OpenGL under Xvfb) ─────────────
section "OpenGL (fastengine_gl)"
if command -v xvfb-run &>/dev/null; then
  GL=$(LIBGL_ALWAYS_SOFTWARE=1 timeout 30 xvfb-run -a glxinfo -B 2>/dev/null | grep -E 'core profile version string' | sed 's/.*string: //')
  if [[ -n $GL ]]; then ok "xvfb-run + Mesa llvmpipe: OpenGL $GL"
  else warn "xvfb-run works but glxinfo found no OpenGL (install mesa-utils, libgl1-mesa-dri) — fastengine_gl tasks will fail"; fi
else
  warn "no xvfb-run — fastengine_gl tasks are skipped (SKIPPED_ENV); install xvfb, libgl1-mesa-dri and mesa-utils"
fi

# ── Rust group: cargo, and a Vulkan device for rs_wgsl_lambert (lavapipe is enough) ─
section "Rust (rust task group)"
if command -v cargo &>/dev/null; then
  ok "$(cargo --version)"
  if command -v vulkaninfo &>/dev/null; then
    VK=$(timeout 30 vulkaninfo --summary 2>/dev/null | grep -m1 deviceName | sed 's/.*= //')
    if [[ -n $VK ]]; then ok "Vulkan: $VK"
    else warn "vulkaninfo found no Vulkan device (install mesa-vulkan-drivers) — rs_wgsl_lambert will fail"; fi
  else
    warn "no vulkaninfo — cannot check the Vulkan device rs_wgsl_lambert needs (install vulkan-tools, mesa-vulkan-drivers)"
  fi
else
  warn "no cargo — the rust task group is skipped (SKIPPED_ENV); install Rust (rustup)"
fi

# ── img2three groups: the scorer's node_modules and references, Blender for the _bpy tasks ─
section "img2three (img2three, img2three_viasvg, img2three_bpy task groups)"
if [[ -d task_data/_shared/ThreeScorer/node_modules/three && -f task_data/i2t_well/reference/ref-views.json ]]; then
  ok "scorer and references installed"
else
  warn "img2three not set up — run ./setup-img2three.sh (needs ~/GIT/imagemodels); the groups are skipped (SKIPPED_ENV)"
fi
BLENDER_BIN=${BLENDER:-$HOME/opt/blender/blender}
if [[ -x $BLENDER_BIN ]]; then
  ok "Blender: $("$BLENDER_BIN" -b --factory-startup --version 2>/dev/null | head -1)"
else
  warn "no Blender at $BLENDER_BIN — the img2three_bpy group is skipped (portable tarball: docs/img2threejs-test-plan.md)"
fi
[[ -f task_data/i2t_well_viasvg/reference/drawing.svg ]] || warn "no traced SVGs — run ./i2t-svg-stage.sh for the img2three_viasvg/_bpy traced tasks"

# ── 7. Java ───────────────────────────────────────────────────────────────────
section "Java"
if command -v java &>/dev/null; then
  JAVA_VER=$(java -version 2>&1 | head -1)
  ok "java  $JAVA_VER"
  if command -v javac &>/dev/null; then
    ok "javac  $(javac -version 2>&1)"
  else
    warn "javac not found — JDK required for Java tasks (install JDK, not just JRE)"
  fi
else
  fail "java not found — https://adoptium.net (required for java_* tasks)"
fi

# ── 7b. Process tools (gamedev bash tasks, opt-in) ────────────────────────────
section "Process tools (gamedev bash tasks)"
for tool in ss timeout; do
  if command -v "$tool" &>/dev/null; then
    ok "$tool"
  else
    warn "$tool not found — needed by the opt-in gamedev bash tasks (bash_kill_by_port, bash_timeout_kill)"
  fi
done

# ── 8. llama-server (optional — only needed for --backend llama-server) ───────
section "llama-server (optional)"
_ls_bin="${LLAMA_SERVER_BIN:-$(command -v llama-server 2>/dev/null || true)}"
if [[ -n "$_ls_bin" ]]; then
  ok "llama-server found: $_ls_bin"
  if [[ -n "${LLAMA_MODELS_DIR:-}" ]]; then
    ok "LLAMA_MODELS_DIR=$LLAMA_MODELS_DIR"
  else
    warn "LLAMA_MODELS_DIR not set — required for --backend llama-server"
  fi
else
  warn "llama-server not on PATH — needed only for --backend llama-server"
  warn "  Install: https://github.com/ggerganov/llama.cpp/releases"
  warn "  Or set:  export LLAMA_SERVER_BIN=/path/to/llama-server"
fi
unset _ls_bin

# ── 9. vllm (optional — only needed for --backend vllm) ──────────────────────
section "vllm backend (optional)"
VENV="$SCRIPT_DIR/.venv"
_vllm_bin="${VLLM_BIN:-}"
[[ -z "$_vllm_bin" && -x "$VENV/bin/vllm" ]] && _vllm_bin="$VENV/bin/vllm"
[[ -z "$_vllm_bin" ]] && _vllm_bin="$(command -v vllm 2>/dev/null || true)"

if [[ -n "$_vllm_bin" ]]; then
  _py_dir="$(dirname "$_vllm_bin")"
  _vllm_ver=$("$_py_dir/python" -c "import vllm; print(vllm.__version__)" 2>/dev/null || echo "unknown")
  ok "vllm $_vllm_ver  ($_vllm_bin)"
  if [[ -n "${LLAMA_MODELS_DIR:-}" ]]; then
    ok "LLAMA_MODELS_DIR=$LLAMA_MODELS_DIR"
  else
    warn "LLAMA_MODELS_DIR not set — required for --backend vllm"
  fi
  # List model sets
  _vllm_files=("$SCRIPT_DIR"/models/*.vllm)
  if [[ -f "${_vllm_files[0]:-}" ]]; then
    for _vf in "${_vllm_files[@]}"; do
      _vset="$(basename "$_vf" .vllm)"
      _vcount=$(grep -v '^\s*#' "$_vf" | grep -v '^\s*$' | wc -l | tr -d ' ')
      ok "model set '$_vset' ($_vcount models)  →  ./compare.sh --backend vllm $_vset"
    done
  else
    warn "No models/*.vllm files found — create one to use --backend vllm"
  fi
else
  warn "vllm not installed — needed only for --backend vllm"
  warn "  Install: ./install.sh  (answer Y at section 7)"
  warn "  Or:      .venv/bin/pip install vllm && .venv/bin/pip install 'gguf>=0.10.0'"
  warn "  Or set:  export VLLM_BIN=/path/to/vllm"
fi
unset _vllm_bin _vllm_ver _py_dir _vllm_files _vf _vset _vcount

# ── Summary ───────────────────────────────────────────────────────────────────
echo
echo -e "${BOLD}════════════════════════════════════════${NC}"
printf "  PASS: %s   FAIL: %s   WARN: %s\n" "$PASS" "$FAIL" "$WARN"
echo -e "${BOLD}════════════════════════════════════════${NC}"

if [[ $FAIL -gt 0 ]]; then
  echo -e "  ${RED}Preflight FAILED — fix the issues above before running.${NC}"
  exit 1
else
  echo -e "  ${GREEN}Preflight OK — ready to run ./compare.sh${NC}"
  exit 0
fi
