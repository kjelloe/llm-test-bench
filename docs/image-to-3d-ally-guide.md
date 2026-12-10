# Making 3D models from pictures via SVG — a guide for coding agents on this rig

For an agent (Claude Code, Pi, ...) working on one of the browser games that needs a 3D model of something it has a picture of.
Background and numbers: `docs/image-to-3d-findings.md`. All paths are on the 3-GPU rig; tools live in `~/GIT/llm-test-bench`.

## Before you start: the GPU

Both steps that need a model (tracing, TRELLIS.2) need a GPU of their own. **Since 2026-12-08 the helper lane (Qwen4-35B-A3B)
holds only GPU0, so the two RTX 3090s (GPU1, GPU2) are free for these tools: no lane window needed.** Both scripts default to
GPU1 (`I2T_GPU=1`) and refuse a GPU that already holds a model; use `I2T_GPU=2` if GPU1 is busy (a benchmark, or another agent).
**Never use GPU0 and never stop the lane** (other agents use it).

```bash
cd ~/GIT/llm-test-bench && ./image-to-svg.sh /path/picture.png /path/out.svg          # GPU1, port 8097
I2T_GPU=2 ./image-to-mesh.sh /path/picture.png /path/out.glb                           # GPU2
```

`image-to-svg.sh` starts its own small llama-server on port 8097 (`I2T_PORT` to change it if two agents trace at once). Tracing
takes seconds, TRELLIS.2 about a minute.

**The lane cannot read pictures** (it runs without its vision encoder: a request with an image gets HTTP 400). So do not send
the picture to `local-strong`; send text: your own description of the picture (shapes, sizes, colours, parts — the best-scoring
route in our tests) or the traced SVG, and ask for Three.js or Blender code.

## Route B: picture → SVG → code you write (editable, procedural)

Best for flat-styled game objects (props, buildings, signs, simple vehicles) you want as code you can tweak later.

### 1. Trace the picture

```bash
./image-to-svg.sh picture.png traced.svg            # drawings, flat art (temperature 0.3)
./image-to-svg.sh photo.jpg traced.svg --photo      # photos (0.6; greedy decoding loops on photos)
```

Out comes an SVG of about 1024 × 1024 with named layers, e.g. `<g id="background">`, `<g id="ground-shadow">`,
`<g id="awning">`, `<g id="produce">`: exact outlines, coordinates and fill colours of every part. Open it in a browser to check
it; if a part is missing, run again (a different seed is tried automatically only when the answer hits the token cap).

### 2. Build the model from the SVG

Read the SVG and turn each layer into geometry. The SVG is a **front view**: x right, y down, 1024 px across. Choose a scale (for a
market stall ~100 px = 1 m), put the origin at the object's base centre, and map `x_3d = (x - cx) / scale`, `y_3d = (base_y - y) /
scale`. Depth is not in the SVG: give each part a plausible thickness, and make round things round (cylinders for posts, a cone or
pyramid for a roof seen front-on). Use the SVG's hex colours directly.

**Three.js** (what the games load): a module exporting `createModel(): THREE.Object3D`, +Y up, front facing +Z, built from three's
geometries and `MeshStandardMaterial({ color: '#hex' })`, no texture files.

**Blender** (better for curved and lofted shapes: fuselages, wings, awnings): a script with a `build()` that creates the parts,
then exported to glTF for `GLTFLoader`:

```bash
~/opt/blender/blender -b --factory-startup --python my_model.py     # my_model.py builds the scene and ends with:
# bpy.ops.export_scene.gltf(filepath="out.glb", export_format="GLB", export_yup=True, export_apply=True)
```

In Blender Z is up and the object's front faces **-Y** (the exporter turns that into three's +Y up / +Z front). Base Color is
linear: convert SVG hex with the `hex_color()` helper in `task_data/_shared/ThreeScorer/task_template_bpy/model.py`. Real operator
and modifier signatures for Blender 5.3: `task_data/_shared/BpyApi/bpy-5.3-api.txt` — the most common failure is an invented
keyword (`primitive_cone_add` takes `radius1`/`radius2`, not `radius`).

### 3. Check it against the trace

```bash
S=~/GIT/llm-test-bench/task_data/_shared/ThreeScorer
node $S/score.mjs --svg traced.svg --drop-ids background,ground-shadow --dump ref.json     # once per picture
node $S/score.mjs --model createModel.ts --ref ref.json --views front --out score.json --png-dir renders   # Three.js
node $S/score.mjs --glb out.glb          --ref ref.json --views front --out score.json --png-dir renders   # Blender/glTF
```

`score.json` gives `iou` (silhouette overlap, 0-1) and `colour` (0-1) for the front view; `renders/front.png` shows what you
built. 0.8+ silhouette is a good match; look at the render, fix the biggest difference, repeat. (A `.ts` module needs
`node_modules` beside it with three: symlink `$S/node_modules`.) The scorer only sees the front; check side and top in the render
or in a viewer yourself.

## Route A: picture → ready mesh (TRELLIS.2)

When you need a believable 3D object fast and do not need code:

```bash
./image-to-mesh.sh picture.png out.glb       # ~1-2 min on GPU1; I2T_SEED to vary
```

Expect: the right shape (0.84-0.85 silhouette on our test drawings, a recognisable Spitfire from one photo), textures darker than
flat art, arbitrary facing, ~200k triangles in a unit cube. Finish in Blender: rotate to face front, scale to real size, adjust
colours, decimate for the game, export glTF.

## Which route

| Need | Route |
|---|---|
| a prop or scenery piece, quickly | A (TRELLIS.2) |
| an object you will edit or animate in code, flat-styled art | B, Three.js |
| a complex curved object you want as code (vehicle, aircraft) | B, Blender |
| a character or anything organic | A, then clean up |

Local LLMs as the coder in route B work but are unreliable (0.2-0.8 on the same subject between runs); a frontier coding agent is
the better coder for step 2. The best local ones are Inkling-2-Mini on Strata with reasoning effort low and, on stock llama.cpp, Qwen4-35B-A3B (`qwen4:35b-a3b`
in `models/24gb.txt`, one 4090, ~115 tok/s, 6/16 text image tasks). Inkling (one 4090, ~96 tok/s; config
`~/GIT/Strata-data/bench/inkling2mini-low.json`, run via `strata-run.sh`): 8 of 16 text image tasks pass, incl. the Spitfire in
Blender. Next: Hy4-flash Q2_K_L (`hy4-flash-q2`, all three GPUs, ~28 tok/s): 0.64 from the SVG, 0.58 in Blender. Report what you made and how it scored to the operator; results feed `docs/image-to-3d-findings.md`.
