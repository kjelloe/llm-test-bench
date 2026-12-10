#!/usr/bin/env bash
# Trace any picture as an editable SVG with Unlimited-SVG (baidu, MIT; 0.5B active, one GPU, seconds per picture).
#   ./image-to-svg.sh <picture.png|jpg> <out.svg> [--photo]
# --photo: temperature 0.6 (photos); default 0.3 (drawings, flat art). Greedy decoding loops on most pictures (its README).
# Needs a free GPU (I2T_GPU, default 1: the helper lane holds GPU0 on this rig, the two 3090s are free) and llama.cpp with
# the DeepSeek-OCR path (I2T_LLAMA_SERVER, default ~/GIT/llama.cpp-master2). Models in allmodels/ (Unlimited-SVG-Q8_0.gguf +
# mmproj-Unlimited-SVG-F16.gguf). Up to three seeds if an answer hits the token cap. Prints a JSON line with tokens and seconds.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 2 ] || { sed -n 2,8p "$0"; exit 2; }
IN=$(realpath "$1") OUT=$2 TEMP=0.3
[ "${3:-}" = --photo ] && TEMP=0.6
BIN=${I2T_LLAMA_SERVER:-$HOME/GIT/llama.cpp-master2/build/bin/llama-server}
MD=$HERE/allmodels PORT=${I2T_PORT:-8097} GPU=${I2T_GPU:-1}
# The helper lane holds GPU0 (since 2026-12-08); a GPU that already holds a model would run out of memory: refuse with a hint.
used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -i "$GPU" 2>/dev/null || echo 0)
[ "${used:-0}" -lt 2000 ] || { echo "GPU $GPU already uses ${used} MiB (the lane, or a benchmark): pick another with I2T_GPU=1 or 2" >&2; exit 3; }
SC=$HERE/task_data/_shared/ThreeScorer
if curl -s -o /dev/null "http://127.0.0.1:$PORT/health"; then echo "ERROR port $PORT is taken" >&2; exit 1; fi
TMP=$(mktemp -d)
CUDA_VISIBLE_DEVICES=$GPU "$BIN" -m "$MD/Unlimited-SVG-Q8_0.gguf" --mmproj "$MD/mmproj-Unlimited-SVG-F16.gguf" -ngl 999 -fa on \
    -c 32768 --parallel 1 -b 2048 -ub 2048 --host 127.0.0.1 --port "$PORT" > "$TMP/server.log" 2>&1 &
srv=$!
trap 'kill $srv 2>/dev/null; wait $srv 2>/dev/null; rm -rf "$TMP"' EXIT
for _ in $(seq 1 60); do curl -sf -o /dev/null "http://127.0.0.1:$PORT/health" && break; sleep 3; done
node "$SC/tools-pad.mjs" "$IN" "$TMP/in.png" 2048
python3 - "$PORT" "$TMP/in.png" "$TEMP" "$OUT" <<'PY'
import base64, json, re, sys, time, urllib.request
port, src, temp, out = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
img = base64.b64encode(open(src, "rb").read()).decode()
for seed in (1, 2, 3):
    body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
            {"type": "text", "text": "SVG:"}]}], "temperature": temp, "seed": seed, "max_tokens": 28000}
    t0 = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=3600))
    text = r["choices"][0]["message"]["content"] or ""
    finish = r["choices"][0].get("finish_reason")
    m = re.search(r"<svg[\s\S]*</svg>", text)
    svg = m.group(0) if m else text
    if not m and "<g" in text and "</svg>" in text:   # some answers omit the opening tag
        svg = '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">\n' + text[text.index("<g"):]
    print(json.dumps({"out": out, "seed": seed, "temperature": temp, "tokens": r.get("usage", {}).get("completion_tokens"),
                      "finish": finish, "seconds": round(time.time() - t0, 1)}))
    if finish != "length":
        break
open(out, "w").write(svg)
PY
