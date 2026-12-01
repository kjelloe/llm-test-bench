#!/usr/bin/env bash
# Prepares the img2three tasks (task group img2three): installs the scorer's node_modules (three 0.187, TypeScript, esbuild,
# playwright-core) and copies the reference material, which stays out of git, from IMAGEMODELS_DIR (default ~/GIT/imagemodels):
# the h291 drawings (well, stall, lamp-post: PNG for the vision tasks, SVG for the _spec tasks), the Spitfire photo, and
# Claude's Spitfire build (img2threejs skill), whose views are the Spitfire reference. Then renders every reference.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=${IMAGEMODELS_DIR:-$HOME/GIT/imagemodels}
SC="$HERE/task_data/_shared/ThreeScorer"
TD="$HERE/task_data"
[ -d "$SRC/h291" ] || { echo "ERROR no $SRC/h291 (set IMAGEMODELS_DIR)" >&2; exit 1; }
command -v node >/dev/null || { echo "ERROR node is not installed" >&2; exit 1; }
[ -d "$SC/node_modules/three" ] || (cd "$SC" && npm ci --no-audit --no-fund)
mkdir -p "$SC/fixtures/claude-spitfire"
cp "$SRC"/spitfire/src/createSpitfireModel.ts "$SC/fixtures/claude-spitfire/"
cat > "$SC/fixtures/claude-spitfire/createModel.ts" <<'TS'
import * as THREE from 'three';
import { createSpitfireModel } from './createSpitfireModel';
// Claude's build (img2threejs skill), levelled ('reference' pose without bank) and without the parts the photo does not
// show the same way: landing gear and fittings (merged in 'fittings'), and the propeller blades (a blur in the photo).
export function createModel(): THREE.Object3D {
  const m = createSpitfireModel();
  m.root.rotation.set(THREE.MathUtils.degToRad(m.dimensions.pitchDeg), 0, 0, 'YXZ');
  m.parts.fittings.visible = false;
  m.parts.blades.visible = false;
  return m.root;
}
TS
ln -sfn "$SC/node_modules" "$SC/fixtures/claude-spitfire/node_modules"
for s in well stall lamp_post spitfire; do mkdir -p "$TD/i2t_$s/reference" "$TD/i2t_${s}_spec/reference"; done
for s in well stall lamp_post; do
    f=${s/_/-}
    cp "$SRC/h291/$f.png" "$TD/i2t_$s/reference/reference.png"
    cp "$SRC/h291/$f.svg" "$TD/i2t_${s}_spec/reference/drawing.svg"
    # elements 0 and 1 of each drawing are the background and the ground shadow, not the object
    node "$SC/score.mjs" --svg "$SRC/h291/$f.svg" --drop 0,1 --dump "$TD/i2t_$s/reference/ref-views.json" >/dev/null
    cp "$TD/i2t_$s/reference/ref-views.json" "$TD/i2t_${s}_spec/reference/"
done
node "$SC/tools-resize.mjs" "$SRC/h291/spitfire.png" "$TD/i2t_spitfire/reference/reference.png" 1024
# The Spitfire spec (dimensions and markings from Claude's build) is kept beside that build in IMAGEMODELS_DIR.
[ -f "$SC/fixtures/spitfire-spec.json" ] || cp "$SRC/spitfire/llm-test-bench-spec.json" "$SC/fixtures/spitfire-spec.json"
cp "$SC/fixtures/spitfire-spec.json" "$TD/i2t_spitfire_spec/reference/spec.json"
node "$SC/score.mjs" --model "$SC/fixtures/claude-spitfire/createModel.ts" --dump "$TD/i2t_spitfire/reference/ref-views.json" >/dev/null
cp "$TD/i2t_spitfire/reference/ref-views.json" "$TD/i2t_spitfire_spec/reference/"
for s in well stall lamp_post spitfire; do   # the _viasvg tasks: same reference views; their drawing.svg comes from ./i2t-svg-stage.sh
    mkdir -p "$TD/i2t_${s}_viasvg/reference"; cp "$TD/i2t_$s/reference/ref-views.json" "$TD/i2t_${s}_viasvg/reference/"
done
for s in well stall lamp_post spitfire; do   # the Blender tasks: _spec_bpy gets the _spec task's input, _viasvg_bpy the traced SVG
    for v in _spec_bpy _viasvg_bpy; do mkdir -p "$TD/i2t_$s$v/reference"; cp "$TD/i2t_$s/reference/ref-views.json" "$TD/i2t_$s$v/reference/"; done
    cp "$TD/i2t_${s}_spec/reference/"{drawing.svg,spec.json} "$TD/i2t_${s}_spec_bpy/reference/" 2>/dev/null || true
    [ -f "$TD/i2t_${s}_viasvg/reference/drawing.svg" ] && cp "$TD/i2t_${s}_viasvg/reference/drawing.svg" "$TD/i2t_${s}_viasvg_bpy/reference/"
done
echo "img2three: references ready in task_data/i2t_*/reference"
