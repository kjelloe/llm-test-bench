#!/usr/bin/env bash
# Turn any picture into a textured 3D mesh (GLB) with TRELLIS.2-4B (Microsoft, MIT; ~1-2 min on one 24 GB GPU).
#   ./image-to-mesh.sh <picture.png|jpg> <out.glb>
# Env: I2T_GPU (default 0), I2T_SEED (1), I2T_TRIANGLES (200000), I2T_TEXTURE (1024). Needs ~/GIT/TRELLIS.2 installed
# (install-local.sh) and access to the gated facebook/dinov3-vitl16-pretrain-lvd1689m. On this rig wrap it in
# ./lanes-window.sh while the lane is up. The object comes out in a unit cube, Y up; its facing is not fixed (turn it in Blender
# or three.js), and textures tend to come out darker than flat art.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 2 ] || { sed -n 2,8p "$0"; exit 2; }
CUDA_VISIBLE_DEVICES=${I2T_GPU:-0} exec "$HOME/GIT/TRELLIS.2/.venv/bin/python" "$HERE/i2t-trellis.py" --image "$(realpath "$1")" "$(realpath -m "$2")"
