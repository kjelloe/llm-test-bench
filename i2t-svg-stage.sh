#!/usr/bin/env bash
# img2three two-stage path, stage 1: Unlimited-SVG (baidu, MIT; 0.5B-active DeepSeek-OCR MoE) traces each subject's reference
# picture as an SVG, written to task_data/i2t_<subject>_viasvg/reference/drawing.svg for the _viasvg tasks (stage 2: a coder
# model builds the 3D model from that SVG, as the _spec tasks do from the original drawing). Run after ./setup-img2three.sh;
# needs a free GPU (I2T_GPU, default 0) and llama.cpp with the DeepSeek-OCR path (I2T_LLAMA_SERVER, default master2).
#   ./i2t-svg-stage.sh [subject ...]        (default: well stall lamp_post spitfire)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BIN=${I2T_LLAMA_SERVER:-$HOME/GIT/llama.cpp-master2/build/bin/llama-server}
MD=$HERE/allmodels PORT=${I2T_PORT:-8096} GPU=${I2T_GPU:-0}
SC=$HERE/task_data/_shared/ThreeScorer
SUBJECTS=${*:-well stall lamp_post spitfire}
LOG=$HERE/output/i2t-svg-stage-$(date +%Y%m%d-%H%M).log
if curl -s -o /dev/null "http://127.0.0.1:$PORT/health"; then echo "ERROR port $PORT is taken" >&2; exit 1; fi
CUDA_VISIBLE_DEVICES=$GPU "$BIN" -m "$MD/Unlimited-SVG-Q8_0.gguf" --mmproj "$MD/mmproj-Unlimited-SVG-F16.gguf" ${I2T_SVG_ARGS:-} \
    -ngl 999 -fa on -c 32768 --parallel 1 -b 2048 -ub 2048 --host 127.0.0.1 --port "$PORT" > "$LOG.server" 2>&1 &
srv=$!
trap 'kill $srv 2>/dev/null; wait $srv 2>/dev/null' EXIT
for _ in $(seq 1 60); do curl -sf -o /dev/null "http://127.0.0.1:$PORT/health" && break; sleep 3; done
for s in $SUBJECTS; do
    src=$HERE/task_data/i2t_$s/reference/reference.png
    [ $s = spitfire ] && src=$HOME/GIT/imagemodels/h291/spitfire.png
    dst=$HERE/task_data/i2t_${s}_viasvg/reference
    mkdir -p "$dst"
    node "$SC/tools-pad.mjs" "$src" "$dst/input-2048.png" 2048
    python3 - "$PORT" "$dst" <<'PY' | tee -a "$LOG"
import base64, json, re, sys, time, urllib.request
port, dst = sys.argv[1:]
img = base64.b64encode(open(f"{dst}/input-2048.png", "rb").read()).decode()
body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
        {"type": "text", "text": "SVG:"}]}], "temperature": 0, "seed": 1, "max_tokens": 28000}
t0 = time.time()
r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
    json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=3600))
text = r["choices"][0]["message"]["content"] or ""
m = re.search(r"<svg[\s\S]*</svg>", text)
open(f"{dst}/drawing.svg", "w").write(m.group(0) if m else text)
print(json.dumps({"dst": dst, "svg_found": bool(m), "chars": len(text), "tokens": r.get("usage", {}).get("completion_tokens"),
                  "finish": r["choices"][0].get("finish_reason"), "seconds": round(time.time() - t0, 1)}))
PY
done
