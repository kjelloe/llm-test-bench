#!/usr/bin/env bash
# Tier 2 of the img2three test (docs/img2threejs-test-plan.md): the img2threejs skill, run by Claude Code against a local
# vision model on llama-server, on one subject. Records the transcript, how far the skill's pipeline got, and the final
# build's score from the same scorer as the bench tasks.
#
#   ./i2t-agent.sh <gemma31|inkling|nemotron|flashnext> <well|stall|lamp_post|spitfire> [--minutes 120] [--turns 400] [--enforce-passes] [--from SEED [--spec PATH]]
#
# --enforce-passes: a Claude Code Stop hook refuses to end the session until the skill's state is complete (or stopped by its
# own correction-loop limit), and the prompt names the render-review loop (t83 ended itself at 18/23 steps, no passes).
# --from SEED: start in a copy of a prepared project (a validated spec and the skill's state at the build passes, e.g.
# ~/i2t-runs/seed-well from Claude's well run) and continue the pipeline from there; --spec is the spec's path in it.
#
# Needs: ./setup-img2three.sh done, the lane down (wrap it in ./lanes-window.sh), the skill installed for Claude Code
# (~/.claude/skills/img2threejs), .venv-i2t (Python Playwright for the skill's screenshot script). Output:
# ~/i2t-runs/<time>-<model>-<subject>/ (I2T_RUNS; server.log, transcript.jsonl, the agent's project, renders/, summary.json).
# I2T_GPU (default: 0 for inkling, 1,2 for gemma31), I2T_PORT (8097), I2T_LLAMA_SERVER (default llama.cpp-master2: Inkling needs master).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 2 ] || { sed -n 2,13p "$0"; exit 2; }
MODEL=$1 SUBJ=$2; shift 2
MIN=120 TURNS=400 ENFORCE=0 SEED= SPEC=object-sculpt-spec.json
while [ $# -gt 0 ]; do
    case $1 in --minutes) MIN=$2; shift 2 ;; --turns) TURNS=$2; shift 2 ;; --enforce-passes) ENFORCE=1; shift ;; --from) SEED=$2; shift 2 ;; --spec) SPEC=$2; shift 2 ;; *) echo "unknown option $1" >&2; exit 2 ;; esac
done
# its own variable: shells here export LLAMA_SERVER_BIN as the pinned build, which cannot load Inkling
BIN=${I2T_LLAMA_SERVER:-$HOME/GIT/llama.cpp-master2/build/bin/llama-server}
MD=$HERE/allmodels PORT=${I2T_PORT:-8097}
SKILL=$(readlink -f "$HOME/.claude/skills/img2threejs")
SC=$HERE/task_data/_shared/ThreeScorer
REFDIR=$HERE/task_data/i2t_$SUBJ/reference
case $MODEL in
    # 128k context: at 64k Claude Code's autocompaction thrashed on the skill's documents (t81, 4 of 23 steps in 18 min).
    # gemma4:31b needs both 3090s for that; Inkling's KV cache is small enough for the 4090 alone.
    gemma31) NAME=gemma4-31b-qat GPU=${I2T_GPU:-1,2} CTX=131072
             ARGS=(-m "$MD/gemma-4-31B-it-QAT-Q4_0.gguf" --mmproj "$MD/mmproj-gemma-4-31B-it-QAT-BF16.gguf" -ngl 999 -ctk q8_0 -ctv q8_0) ;;
    # reasoning effort low: the setting that scored best on Strata (t75/t76); its template ignores enable_thinking
    inkling) NAME=inkling-2-mini GPU=${I2T_GPU:-0} CTX=131072
             ARGS=(-m "$MD/Inkling-2-Mini-UD-Q4_K_M.gguf" --mmproj "$MD/mmproj-Inkling-2-Mini-F16.gguf" -ngl 999 -ctk f16 -ctv f16
                   --chat-template-kwargs '{"reasoning_effort":"low"}') ;;
    # 3×24 GB with --fit (never with -ngl/--tensor-split); reasoning off like the bench (the template honours enable_thinking)
    nemotron) NAME=nemotron-3.5-super-vl GPU=${I2T_GPU:-0,1,2} CTX=131072
              ARGS=(-m "$MD/NVIDIA-Nemotron-3.5-Super-VL-120B-A12B-UD-Q3_K_XL-00001-of-00003.gguf"
                    --mmproj "$MD/mmproj-Nemotron-3.5-Super-VL-120B-A12B-BF16.gguf" --fit on --fit-target 512
                    --chat-template-kwargs '{"enable_thinking":false}') ;;
    flashnext) NAME=qwen3.8-flash-next-coder GPU=${I2T_GPU:-0,1,2} CTX=131072
               ARGS=(-m "$MD/Qwen3.8-Flash-Next-GSQ-RCO-IQ1_M-00001-of-00002.gguf" --mmproj "$MD/mmproj-Qwen3.8-Flash-Next-BF16.gguf"
                     --fit on --fit-target 512 --chat-template-kwargs '{"enable_thinking":false}') ;;
    *) echo "model must be gemma31, inkling, nemotron or flashnext" >&2; exit 2 ;;
esac
case $SUBJ in spitfire) VIEWS=front,side,top ;; well|stall|lamp_post) VIEWS=front ;; *) echo "unknown subject $SUBJ" >&2; exit 2 ;; esac
[ -f "$REFDIR/reference.png" ] && [ -f "$REFDIR/ref-views.json" ] || { echo "ERROR run ./setup-img2three.sh first" >&2; exit 1; }
[ -f "$SKILL/SKILL.md" ] || { echo "ERROR the img2threejs skill is not installed for Claude Code" >&2; exit 1; }
[ -x "$HERE/.venv-i2t/bin/python3" ] || { echo "ERROR no .venv-i2t (python3 -m venv .venv-i2t && .venv-i2t/bin/pip install playwright==1.62.0)" >&2; exit 1; }
if curl -s -o /dev/null "http://127.0.0.1:$PORT/health"; then echo "ERROR port $PORT is taken" >&2; exit 1; fi

# Outside this repo: Claude Code loads every CLAUDE.md above the working folder, and this repo's alone is ~100k tokens
# (the first request was 135k against a 64k window, t81).
OUT=${I2T_RUNS:-$HOME/i2t-runs}/$(date +%Y%m%d-%H%M)-$MODEL-$SUBJ
PROJ=$OUT/project
mkdir -p "$PROJ"
if [ -n "$SEED" ]; then
    [ -f "$SEED/.img2threejs/state.json" ] && [ -f "$SEED/$SPEC" ] || { echo "ERROR $SEED has no .img2threejs/state.json or $SPEC" >&2; exit 1; }
    cp -a "$SEED/." "$PROJ/"
fi
cp "$REFDIR/reference.png" "$PROJ/reference.png"
ln -s "$SC/node_modules" "$PROJ/node_modules"
START=$(date +%s)

CUDA_VISIBLE_DEVICES=$GPU "$BIN" "${ARGS[@]}" -fa on -c $CTX --parallel 1 -b 2048 -ub 2048 --jinja \
    --alias "$NAME" --host 127.0.0.1 --port "$PORT" > "$OUT/server.log" 2>&1 &
srv=$!
python3 "$HERE/hwmonitor/hwmonitor.py" --pid "$srv" --quiet --interval 5 --log "$OUT/hwmonitor.log" & hw=$!
cleanup() { kill "$srv" 2>/dev/null || true; wait "$srv" 2>/dev/null || true; kill "$hw" 2>/dev/null || true; }
trap cleanup EXIT
for _ in $(seq 1 120); do
    curl -sf -o /dev/null "http://127.0.0.1:$PORT/health" && break
    kill -0 "$srv" 2>/dev/null || { echo "ERROR llama-server exited during load:"; tail -5 "$OUT/server.log"; exit 1; }
    sleep 5
done
curl -sf -o /dev/null "http://127.0.0.1:$PORT/health" || { echo "ERROR llama-server not ready after 10 min" >&2; exit 1; }
echo "$(date '+%F %T') $NAME serving on :$PORT (GPU $GPU, ctx $CTX); agent on $SUBJ for at most $MIN min / $TURNS turns"

PROMPT="Use the img2threejs skill to rebuild the object in reference.png (this folder) as a procedural Three.js model.
Profile: generic. Work autonomously through the skill's whole pipeline (forge/next.py tells you each step) until it is
complete or cannot continue: there is no user to answer questions, so make reasonable choices and record them. The
skill's code is in $SKILL (run its scripts from there; keep every artifact in this folder). three 0.187, esbuild,
typescript and playwright-core are in ./node_modules; python3 has Playwright (Chromium) for
scripts/capture_threejs_playwright.py. Put the model in src/ as TypeScript exporting a create...Model() function."
if [ -n "$SEED" ]; then
    PROMPT="Continue the img2threejs skill's pipeline in this folder for the object in reference.png. The setup stages are done:
the sculpt spec $SPEC has passed strict validation, and .img2threejs/state.json stands at the first build pass. Do not
rewrite the spec. Profile: generic. There is no user to answer questions: make reasonable choices and record them. The
skill's code is in $SKILL (run its scripts from there; keep every artifact in this folder). three 0.187, esbuild, typescript
and playwright-core are in ./node_modules; python3 has Playwright (Chromium) for scripts/capture_threejs_playwright.py."
fi
if [ $ENFORCE = 1 ]; then
    PROMPT="$PROMPT
This run is about the build passes, so do not stop early. Keep the state file at .img2threejs/state.json and the spec at
$SPEC in this folder. Repeat until the state reports complete: run
python3 $SKILL/forge/next.py --state .img2threejs/state.json $SPEC, do exactly the step it names, record
its evidence. For every build pass (blockout to optimization): render the model with the skill's capture script, look at the
renders next to reference.png, write down what differs, correct the model, and only then let the pass advance. You cannot
end the session before the state is complete; a hook will send you back."
    mkdir -p "$PROJ/.claude/hooks"
    cat > "$PROJ/.claude/hooks/require_complete.py" <<'PY'
"""Stop hook (i2t-agent.sh --enforce-passes): no ending until the img2threejs state is complete or stopped by its own limits."""
import json, os, subprocess, sys
from pathlib import Path
proj = Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
st = proj / ".img2threejs" / "state.json"
status = json.loads(st.read_text()).get("status") if st.exists() else None
if status in ("complete", "stopped"):
    sys.exit(0)
with open(proj.parent / "stop-hook.log", "a") as f:
    f.write(f"blocked status={status}\n")
nxt = ""
try:
    r = subprocess.run(["python3", os.environ["I2T_SKILL"] + "/forge/next.py", "--state", str(st), str(proj / os.environ.get("I2T_SPEC", "object-sculpt-spec.json"))],
                       capture_output=True, text=True, timeout=120, cwd=proj)
    nxt = (r.stdout + r.stderr)[-1500:]
except Exception as e:  # report, do not crash the hook
    nxt = f"(next.py did not run: {e})"
print(f"The img2threejs pipeline is not complete (status: {status}). Continue with the next step:\n{nxt}", file=sys.stderr)
sys.exit(2)
PY
    cat > "$PROJ/.claude/settings.json" <<'JSON'
{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 \"$CLAUDE_PROJECT_DIR\"/.claude/hooks/require_complete.py"}]}]}}
JSON
fi
rc=0
( cd "$PROJ" && timeout "${MIN}m" env -u CLAUDECODE PATH="$HERE/.venv-i2t/bin:$PATH" I2T_SKILL="$SKILL" I2T_SPEC="$SPEC" \
    ANTHROPIC_BASE_URL="http://127.0.0.1:$PORT" ANTHROPIC_API_KEY=local ANTHROPIC_AUTH_TOKEN=local \
    ANTHROPIC_MODEL="$NAME" ANTHROPIC_SMALL_FAST_MODEL="$NAME" CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    CLAUDE_CODE_MAX_OUTPUT_TOKENS=8192 CLAUDE_CODE_MAX_CONTEXT_TOKENS=$((CTX - 8192)) \
    claude -p "$PROMPT" --model "$NAME" --max-turns "$TURNS" --permission-mode acceptEdits --add-dir "$SKILL" \
    --allowedTools 'Read,Glob,Grep,Write,Edit,Skill,TodoWrite,Bash(node:*),Bash(npx:*),Bash(python3:*),Bash(python:*),Bash(ls:*),Bash(cat:*),Bash(mkdir:*),Bash(cp:*)' \
    --output-format stream-json --verbose > "$OUT/transcript.jsonl" 2> "$OUT/claude.err" ) || rc=$?
END=$(date +%s)
echo "$(date '+%F %T') agent ended rc=$rc after $(( (END - START) / 60 )) min"

# Score the newest src/*.ts that exports a create...Model function: the skill's factory returns a Group or { root }.
entry=""
for f in $(ls -t "$PROJ"/src/*.ts "$PROJ"/*/src/*.ts 2>/dev/null); do
    grep -qE "export (async )?function create[A-Za-z0-9]*Model|export const create[A-Za-z0-9]*Model" "$f" && { entry=$f; break; }
done
if [ -n "$entry" ]; then
    cat > "$PROJ/score-entry.ts" <<EOF
import * as mod from './$(realpath --relative-to="$PROJ" "${entry%.ts}")';
export function createModel(): any {
  const f = Object.entries(mod).find(([k, v]) => typeof v === 'function' && /^create\w*Model\$/.test(k));
  const r: any = (f![1] as any)();
  return r && r.isObject3D ? r : r.root;
}
EOF
    node "$SC/score.mjs" --model "$PROJ/score-entry.ts" --ref "$REFDIR/ref-views.json" --views "$VIEWS" \
        --out "$OUT/score.json" --png-dir "$OUT/renders" > /dev/null 2> "$OUT/score.err" || true
fi
python3 - "$OUT" "$MODEL" "$SUBJ" "$rc" "$START" "$END" "${entry:-}" <<'PY'
import json, sys
from pathlib import Path
out, model, subj, rc, t0, t1, entry = sys.argv[1:]
o = Path(out); s = {"model": model, "subject": subj, "rc": int(rc), "minutes": round((int(t1) - int(t0)) / 60, 1),
                    "entry": entry or None}
if (o / "stop-hook.log").exists():
    s["stop_hook_blocks"] = len((o / "stop-hook.log").read_text().splitlines())
res = [json.loads(l) for l in (o / "transcript.jsonl").read_text().splitlines() if l.startswith('{"type":"result"')] \
    if (o / "transcript.jsonl").exists() else []
if res:
    r = res[-1]; s.update(turns=r.get("num_turns"), stop=r.get("subtype"), usage=r.get("usage"))
st = o / "project" / ".img2threejs" / "state.json"
if st.exists():
    d = json.loads(st.read_text()); cl = d.get("checklist") or []
    s.update(state={k: d.get(k) for k in ("status", "currentStep", "currentPass", "stopReason")},
             steps_done=sum(1 for c in cl if c.get("status") == "done"), steps_total=len(cl),
             passes_done=len(d.get("passHistory") or []))
sc = o / "score.json"
if sc.exists():
    d = json.loads(sc.read_text()); s.update(score={"views": d["views"], "depth_ratio": d["depth_ratio"], "error": d["error"]})
(o / "summary.json").write_text(json.dumps(s, indent=1))
print(json.dumps(s))
PY
