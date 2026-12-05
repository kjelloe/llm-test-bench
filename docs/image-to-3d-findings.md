# Image to 3D: what we found, and the pipeline that works (2026-11-29 to 12-02)

Question: can local models on this rig (RTX 4090 + 2× RTX 3090) turn a picture into a 3D model for the browser games
(Three.js)? Tested on four subjects: three flat game-asset drawings (well, market stall, lamp post; `~/GIT/imagemodels/h291`)
and one photo (a Spitfire in banked flight). Claude Opus's build of the Spitfire through the img2threejs skill is the reference.
Full log of every run: `docs/img2threejs-test-plan.md` (t79-t97).

## How it was measured

One scorer for everything (`task_data/_shared/ThreeScorer/score.mjs`): the model is rendered headless (Chromium, three 0.187) in
orthographic views with flat colours, and compared with the reference: **silhouette** (soft overlap, 0-1) and **colour**
(CIEDE2000 over the reference's area). Drawings: front view against the drawing; Spitfire: front, side and top against Claude's
build. Also checked: the model has real depth (no flat cut-out). A pass needs silhouette ≥ 0.78 and colour ≥ 0.55 (drawings).
Calibration: Claude's well 0.84 / 0.64, a plain box ~0.5 / fail.

## Results by route

| Route | Best silhouette, drawings | Spitfire | Verdict |
|---|---|---|---|
| Local LLM, one shot from the picture (vision) | 0.69 (Inkling-2-Mini), mostly 0.2-0.5; best mean 0.45 (Inkling on Strata, effort low, t107: well 0.81) | ≤ 0.49 | not usable yet: no pass |
| Local LLM from the drawing's SVG source (text) | passes (gemma4:31b 0.63 mean, Inkling 2 passes) | 0.33 | rough but workable |
| The full img2threejs skill driven by a local LLM (Claude Code, 128k) | 0.47 (gemma4:31b) | stuck | the local models cannot do the skill's spec stage; given Claude's spec they run the loop but barely improve the start |
| **Picture → Unlimited-SVG trace → local LLM writes Three.js** | one pass (gemma4:31b, well); 0.2-0.8 otherwise | 0.43 | trace is excellent, the coder step is unreliable |
| Picture → SVG → local LLM writes a **Blender** script | passes on the well (gpt-oss, qwen3.8:27b) | **0.90** (flash-next, from the spec, twice) | best LLM shapes for complex forms, but 25-40 % of scripts crash on wrong bpy calls |
| Newest vision models (Nemotron-3.5-Super-VL-120B, flash-next + vision) | ≤ 0.43 | 0.24 | no upgrade |
| **Hy4-flash Q2_K_L** (Tencent 220B MoE, 2026-12-02, t100), all routes | passes 4 of 20 (well/lamp from the spec, well from the SVG, stall in Blender) | 0.5-0.6 | **the best LLM on average**: 0.48 picture+spec, 0.64 SVG, 0.58 Blender (others ~0.25 in Blender); 3×24 GB, ~28 tok/s |
| **Inkling-2-Mini on Strata, reasoning effort low** (2026-12-03, t106), text routes | **passes 8 of 16** (well/stall/lamp from the spec, well/stall from the SVG, well twice and the Spitfire in Blender) | Blender from the spec **passes** | **the best local LLM: spec 0.98, SVG 0.69, Blender 0.55** — on ONE 4090 at ~96 tok/s; the same model on llama.cpp with reasoning off gets 2/12 (out of budget) |
| Qwen4-35B-A3B on Strata v0.2.27 (t123) | 4 of 16 (spec 0.30, SVG 0.55, Blender 0.58) | — | faster, not better than on llama.cpp |
| **Qwen4-35B-A3B** (2026-12-04, t113, llama.cpp, one 4090) | 6 of 16 text tasks pass (spec 2, SVG 1, Blender 3); from the picture 0.33 | — | second-best local LLM: spec 0.64, SVG 0.62, Blender 0.51 at ~115 tok/s on stock llama.cpp |
| Inkling-2-Mini-3D-Coder (a Three.js-scene LoRA, t98/t101) | 0/20 | — | reasons in plain text until out of budget, even at 24k: unusable |
| **TRELLIS.2-4B** (Microsoft, MIT; a dedicated image-to-3D model) | **0.84-0.85 on all three** | **0.82 top / 0.61 side** | best by far on shape; colours darker (0.28-0.47); a mesh, not code |

Findings worth keeping:
- **Unlimited-SVG** (baidu, MIT, 0.5B active) traces a picture into clean, layered, editable SVG almost exactly, the Spitfire photo
  included, in 2-22 s on one GPU. It loops at temperature 0: use 0.3 for drawings, 0.6 for photos.
- **Local LLMs see poorly but read SVG well.** The same model goes from 0.24 (picture) to 0.81 (SVG) on the stall.
- **Blender helps complex shapes** (lofted fuselage, elliptical wings: the 0.90 Spitfire) but not on average; the crashes are
  wrong API calls (fixed by a generated API excerpt, `docs/bpy-api.txt`) and logic bugs.
- **A llama.cpp bug** (Anthropic `/v1/messages`: an image tool result plus text in one message → HTTP 400) blinded agentic vision
  runs; fixed locally in `~/GIT/llama.cpp-msgfix`, not yet reported upstream.
- **TRELLIS.2** gives game-ready shapes from one picture in about a minute; its textures are darker than flat art and its facing
  is arbitrary, so plan a quick Blender pass (turn, scale, brighten or re-colour, decimate).

## The pipeline that works today

Two routes, chosen by what you need:

**A. A ready mesh (props, scenery) — TRELLIS.2:**
`./image-to-mesh.sh picture.png out.glb` (one GPU, ~1-2 min) → open in Blender: rotate to face +Z (Three.js) / -Y (Blender), scale
to real size, fix colours, decimate → export glTF → `GLTFLoader` in the game.

**B. Editable code you can tweak (simple, flat-styled objects) — trace, then write code:**
1. `./image-to-svg.sh picture.png traced.svg [--photo]` (one GPU, seconds): the picture as layered SVG with exact coordinates and
   colours.
2. A coder (best: a frontier agent such as Claude; locally Inkling-2-Mini on Strata at effort low (one 4090), else Hy4-flash Q2_K_L on 3×24 GB, with checking) turns the SVG into a Three.js
   `createModel()` or a Blender `build()`, reading positions and colours straight from the SVG.
3. Check it: `node task_data/_shared/ThreeScorer/score.mjs` renders it and gives silhouette/colour against the trace (below).

How another agent uses route B: `docs/image-to-3d-ally-guide.md`.

## Tools in this repo

| Tool | What |
|---|---|
| `image-to-svg.sh` | any picture → SVG (Unlimited-SVG on llama.cpp master2) |
| `image-to-mesh.sh` | any picture → GLB (TRELLIS.2 in `~/GIT/TRELLIS.2`) |
| `task_data/_shared/ThreeScorer/score.mjs` | render and score a Three.js module (`--model`) or a GLB (`--glb`) against an SVG or a reference build |
| `task_data/_shared/BpyApi/bpy-5.3-api.txt` | the Blender 5.3 API excerpt (real signatures) |
| `~/opt/blender/blender` | Blender 5.3.0, headless |
| bench groups `img2three`, `img2three_viasvg`, `img2three_bpy`; `i2t-agent.sh`, `i2t-trellis.py` | the tests behind these numbers |
