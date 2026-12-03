# img2threejs test plan: which local models can turn an image into a procedural Three.js model

Status 2026-11-30: **Tier 1 built and run** (task group `img2three`, 8 tasks; `setup-img2three.sh`; `models/vision.txt`;
t79/t80); **Tier 2 built** (`i2t-agent.sh`) and run once on the lamp post (t83). Decisions (user): both tiers, bench first; objects only; two variants (vision, and spec-given
for text-only models); no frontier baseline run (Claude's existing Spitfire build is the reference instead); the h291 art and
Claude's Spitfire outputs may be used as fixtures, kept out of git; a lane-down night per Tier 2 run is acceptable; the vision
projectors of gemma4:31b-qat, gemma4:12b-qat, Qwen3.8-27B and Inkling-2-Mini were fetched.

## As built (Tier 1)

- **Tasks** `i2t_{well,stall,lamp_post,spitfire}` (vision: the image is sent as an OpenAI image part) and `..._spec` (text only:
  the drawing's SVG source, or `spec.json` for the Spitfire, built from Claude's build's dimensions and markings). One editable
  file, `src/createModel.ts` (`createModel(): THREE.Object3D`, +Y up, front +Z). Levels: drawings L3, Spitfire L5 (provisional).
- **Scorer** `task_data/_shared/ThreeScorer/score.mjs` (three 0.187, esbuild, playwright-core 1.62.1, Chromium + SwiftShader,
  ~1 s per model): orthographic views in flat colours (each material's colour/map, no lights), framed on the 1st-99th
  percentile of silhouette pixels and fitted to 128 x 128 with the aspect kept; soft IoU and CIEDE2000 colour on 4 x 4 blocks
  (colour over the reference's area, so a missing part scores 0). Drawings: the front view against the SVG (background and
  ground shadow dropped). Spitfire: front, side and top against Claude's build, levelled, without gear/fittings and blades.
- **Tests** (`tests/test_model.py`, weights silhouette 2, colour 1, depth 1, renders 1, typecheck 0.5): tsc, builds and renders,
  depth ratio >= 0.08, silhouette tiers (drawings 0.60/0.70/0.78, Spitfire 0.45/0.55/0.65), colour tiers (0.40/0.55, 0.30/0.45).
  Calibration (`tests/test_img2three.py`): stubs fail (0.05), Claude's well (silhouette 0.84, colour 0.64) and Spitfire pass, a
  box fails every subject, a flat cut-out fails on depth; a crude but correctly proportioned plane reaches silhouette 0.48 (first
  tier only).
- **Harness**: `Task.images` (image parts), `Task.needs_files` (missing fixtures → SKIPPED_ENV), a model without vision →
  SKIPPED_ENV (llama-server: `mmproj=` in the model file, resolved beside the GGUFs; other backends: `--vision`); test commands
  get `BENCH_SHARED_DIR`.
- **Not in git**: `task_data/i2t_*/reference/`, the scorer's `node_modules` and `fixtures/` (incl. `spitfire-spec.json`, which
  exists only on this rig). Renders of each graded answer land in the work dir's `renders/`.

## What the skill is (`~/GIT/img2threejs`, v2.0.1)

A staged agentic pipeline, not a one-shot task: `forge/next.py` gates ~23 steps (image analysis, suitability, admission,
pre-spec assessment, detail inventory, a ~110 KB `object-sculpt-spec.json`, material evidence, strict validation), then
build passes blockout → structural → form → surface → material → lighting → interaction → optimization, each rendered
(Playwright) and reviewed against the reference by the agent's vision, with a bounded correction loop. Deterministic gates
exist (spec validation, geometry integrity, objectness, part coverage, diagnose_render, turntable); the judgement is the
model's and needs **vision** (the reference image and its own renders).

Cost of a real run (`~/GIT/imagemodels`, Claude Opus 5.5 via the skill): **Spitfire $8.51, 33 min, 117 requests, 128k output
tokens, ~170k tokens of context per request**, 23 KB of TypeScript, all 8 passes reviewed; Well $4.99, 52 requests, stopped
after the blockout pass. Local models have 32k-128k windows and run 30-100 tok/s, so a full run is hours per subject and will
autocompact; that is why the bench tier comes first.

## Test material (`~/GIT/imagemodels`)

| Subject | Reference | Kind | Existing build |
|---|---|---|---|
| well | `h291/well.png` + `.svg` | flat game illustration | Claude, blockout only (`well/`) |
| stall | `h291/stall.png` + `.svg` | flat game illustration (market stall) | none |
| lamp-post | `h291/lamp-post.png` + `.svg` | flat game illustration | none |
| spitfire | `h291/spitfire.png` (photo) + `spitfire/reference-mask.png` | photo, complex | **Claude, complete** (`spitfire/`: spec, 8 reviews, renders, code) |

The SVGs give exact silhouettes and fill colours for scoring. The showcase repo (`img2threejs/img2threejs-showcase`, 32 demos
with references and known-good single-file builds of 10-44 KB, no licence file) is a later extension. None of the reference
images go into git: a setup script copies them from `~/GIT/imagemodels` into a gitignored folder (the Spitfire photo's licence
is unknown).

## One scorer for both tiers (deterministic)

Each candidate is a TypeScript module exporting `createModel(): THREE.Group` (three 0.187, as the Spitfire build).
1. **Builds**: `tsc --noEmit` against `@types/three` (0.2 of the score), then esbuild to one file.
2. **Runs and renders**: headless Chromium (Playwright, as the skill's `scripts/capture_threejs_playwright.py`), the model
   framed by its bounding box from the reference camera (front for the SVG subjects, the spec's `referenceCamera` for
   Spitfire) and four orbit views; a throw or an empty frame scores 0 beyond this point (0.1).
3. **Silhouette**: IoU of the front render's alpha mask with the reference mask (SVG rasterised; Spitfire's mask) after
   aligning bounding boxes (0.4).
4. **Colour**: per-region colour distance (CIEDE2000) between the render and the reference over the reference's fill regions
   (SVG paths; Spitfire's `material-regions.json`) (0.2).
5. **Skill gates**: `forge/stage4_review/objectness.py`, `geometry_integrity.py`, `diagnose_render.py` on the render;
   orbit views must not show an empty or flat (billboard) model (0.1).

Calibration before any model run: Claude's Spitfire build must score high, a single box and an empty group low, and a
billboard (a textured plane) must fail the orbit check. Guarded by a test like the other fixture-backed groups.

## Tier 1: bench tasks in llm-test-bench (opt-in group `img2three`)

| Variant | Input | Output | Models |
|---|---|---|---|
| **vision** `i2t_<subject>` | the reference image + a short contract (export, units, axes, primitives and procedural materials only, no textures or downloads, size budget) | `createModel.ts` | vision models: gemma4:31b-qat, gemma4:12b-qat, Inkling-2-Mini (llama.cpp and Strata), Qwen3.8-27B (with each model's mmproj) |
| **spec-given** `i2t_<subject>_spec` | a slim sculpt spec (parts, dimensions, pivots, materials, colours; ~5-10k tokens, derived from the SVG or from Claude's Spitfire spec) | `createModel.ts` | also text-only: gpt-oss:120b, qwen3.8:27b, equinox:31b, the ISTA flash-next coder |

4 subjects × 2 variants = 8 tasks, single shot like the rest of the bench, scored as above, partial credit = the score.
The 110 KB specs are too long for a single-shot budget, hence the slim ones.

Harness work: (1) image input — a task's `images`, sent as OpenAI content parts (base64) to llama-server (model param
`mmproj=`), vLLM and Strata (vision shard); a text-only model gets SKIPPED_ENV ("no vision") on vision tasks; (2) the scorer
(node + three 0.187 + typescript + esbuild + Playwright Chromium, installed into the task's own `node_modules` from a lock
file, no network at run time); (3) tests: scorer calibration, the image message format, skip logic.

## Tier 2: the real skill with Claude Code against a local endpoint

For the top 1-2 vision models from Tier 1: a throwaway project dir with the skill linked as a **project** skill
(`.claude/skills/img2threejs`, nothing installed globally), Claude Code pointed at the local `/v1/messages` (llama-server or
Strata, vision loaded), the same caps as `local-helper-guide.md`. Subjects: stall and lamp-post (no prior build) and Spitfire
(compare with Claude's). Measured: how far `next.py` gets (steps and passes completed, hard stops), gates passed, correction
loops, tokens, wall time, and the final render through the same scorer. A session cannot pause, so each subject needs one
long quiet window with the lane down (a night), not lanes-window chunks.

## Estimate

Tier 1 build: ~1 day (image input in three clients, scorer and its calibration, 8 tasks with slim specs, tests). Runs: minutes
per model per variant. Tier 2: hours per subject per model, nights only.

## Tier 2 as built (`i2t-agent.sh`)

`./i2t-agent.sh <gemma31|inkling> <subject> [--minutes N] [--turns N]`: llama.cpp master2 with the model's mmproj, 128k context
(64k thrashed Claude Code's autocompaction, t81), hwmonitor on the server; Claude Code (`claude -p`, output 8,192, context
budget 120k, tools limited to edits, `node`/`npx`/`python3`/`ls`/`cat`/`mkdir`/`cp`) runs the globally installed skill in a
fresh project under `~/i2t-runs/` (outside this repo: its CLAUDE.md alone overflowed the first request); Python Playwright for
the skill's screenshot script lives in `.venv-i2t` (playwright 1.62.0, the Chromium already installed). At the end the newest
`src/*.ts` exporting `create…Model` is scored with the bench scorer; `summary.json` records steps, passes, turns, tokens, score.
`I2T_LLAMA_SERVER` (not `LLAMA_SERVER_BIN`, which shells here set to the pin), `I2T_GPU`, `I2T_PORT`, `I2T_RUNS`. No lane
handling: wrap it in `lanes-window.sh` when the lane is up. The 2026-11-29 night run (t82) died in a PC crash after 90 min (gemma
10/23 steps, Inkling 6/23).

Exports (`--export-task`) of the img2three tasks contain the reference folder (your art / Claude's spec): share accordingly.
`fixtures/spitfire-spec.json` is gitignored; a copy lives beside Claude's build as `~/GIT/imagemodels/spitfire/llm-test-bench-spec.json`, from which `setup-img2three.sh` restores it.

## Smoke run (t79/t79b, 2026-11-29, gemma4:12b-qat-vision, one 4090)

First try: both image tasks crashed llama-server (GGML_ASSERT: the image's non-causal batch exceeded ubatch 128); fixed with
batch/ubatch 2048 in `models/vision.txt`. Then: `i2t_well` 0.24 (renders, has depth; silhouette 0.20, colour 0.10 — below a
plain box's 0.56), `i2t_spitfire` 0.24 (silhouette front/side/top 0.28/0.42/0.13), each a ~1-1.4k-token answer in 11-15 s;
`i2t_well_spec` 0.0 (the roof code written twice: redeclared variables, nothing builds). The chain (image → answer → render →
score) works; the 12B model is far from a usable build.

## First comparison (t80, 2026-11-29 22:04-23:23, `output/t80-i2t-*.json`; one 4090 each, gpt-oss on 3×24 GB)

Partial credit (pass/fail in brackets; silhouette tiers drawings 0.60/0.70/0.78, Spitfire 0.45/0.55/0.65):

| Model | well | stall | lamp | spitfire | well_spec | stall_spec | lamp_spec | spitfire_spec | vision mean | spec mean |
|---|---|---|---|---|---|---|---|---|---|---|
| gemma4:31b-qat | 0.52 | 0.24 | 0.24 | 0.43 | 0.71 | 0.81 | 0.81 | 0.19 | 0.36 | **0.63** |
| Inkling-2-Mini (master) | 0.43 | 0.24 | **0.62** | 0.24 | nb | **P** | **P** | nb | **0.38** | 0.50 |
| gpt-oss:120b (text only) | — | — | — | — | 0.14 | 0.86 | 0.43 | 0.24 | — | 0.42 |
| qwen3.8:27b | 0.24 | 0.24 | 0.24 | 0.24 | **P** | 0.24 | cc | 0.00 | 0.24 | 0.31 |
| gemma4:12b-qat | 0.24 | 0.24 | 0.52 | 0.24 | cc | 0.24 | 0.10 | 0.24 | 0.31 | 0.14 |

- **No vision answer passes**; the best silhouettes from an image are Inkling's lamp post (0.66) and well (0.69) and gemma4:31b's
  well (0.63). Every vision answer is short (Inkling 8-14k tokens, the others 1-2k): one shot from a picture, no checking.
- **From the SVG source the drawings are much easier** (models read the coordinates): Inkling passes stall and lamp post,
  qwen3.8:27b the well, gemma4:31b gets 0.74-0.77 on all three (just under the 0.78 tier). gpt-oss's stall_spec matches shape
  and colour but is a **flat cut-out** (depth check fails), the cheat the check exists for.
- **The Spitfire defeats everyone** in both variants (best 0.43, gemma4:31b from the photo); with the dimensioned spec, silhouettes
  0.15-0.37 — lofting a fuselage from stations and an elliptical wing is beyond one shot here.
- Inkling (reasoning effort none) ran out of the 16k budget on two `_spec` tasks (NO_BLOCKS), as on gamedev.
- 0 hwmonitor WARN/CRIT. Levels stay provisional (drawings L3, Spitfire L5); vision tasks at 0 passes would be L5 by the rule.

## Tier 2, first full runs (t83, 2026-11-30 15:57-17:31; t82 the night before died in a PC crash at ~03:52)

`i2t-agent.sh`, lamp post, both models in parallel (Inkling-2-Mini on the 4090, gemma4:31b on both 3090s), 128k context,
3.5 h cap; runs in `~/i2t-runs/20261130-155*`.

| | gemma4:31b | Inkling-2-Mini |
|---|---|---|
| End | the agent declared the job done after 90 min (80 turns) | Claude Code stopped after 94 min (157 turns): "automatic compaction failed: summarization produced empty response" |
| Skill pipeline | 18 of 23 steps, at `await-pass-transition`, **0 build passes reviewed** (built a model without the pass loop) | 6 of 23, still at `spec-authoring` |
| Tokens | 83k out, 167k in (uncached) | 63k out, 345k in |
| Score (front, vs the drawing) | **silhouette 0.47, colour 0.36**, depth ok (one-shot from the image, t80: 0.25 / 0.26) | no model |

gemma4's build is recognisably the lamp post (three lanterns with roofs, post, collar, stepped base) but puts the lanterns in a
row above the post without the curved arms, and the colours are pale. The skill helped (0.25 → 0.47 silhouette) though the
agent skipped the render-review passes that are the skill's point. Inkling never got past writing the spec; Claude Code's
compaction then failed on its empty summary. hwmonitor: no CRIT; the 3090s sat at their 240 W cap (~190 power WARNs).

## Tier 2 with the passes enforced (t84, 2026-11-30 20:22 - 12-01 00:22)

gemma4:31b, lamp post, `--enforce-passes` (stricter prompt + Stop hook), 4 h cap: **no model at all**. It reached 10 of 23
steps and then spent hours at `strict-validation` (the skill's strict check of the ~110 KB sculpt spec), rewriting the spec in
pieces through `printf`; the Stop hook never fired because the agent never tried to stop. So the bottleneck for this model is
authoring a spec that passes the skill's strict validation, not the review loop; t83 got a model only by building one after
step 18 without the spec gate behind it. Enforcing the passes does not help until the spec stage is solved.

## Seeds: starting Tier 2 at the build passes (2026-12-01)

The local models cannot author a spec that passes the skill's strict check (t84), so `--from SEED` starts the agent from
Claude's validated setup work instead and measures only the build + render-review loop. Seeds live in `~/i2t-runs/` (not in
git; derived from `~/GIT/imagemodels`):
- `seed-well`: Claude's well project (setup steps done, stopped at the blockout pass), without `src/`, `dist/`, `renders/`;
  the state's pass and final steps reset to pending. Spec `well/object-sculpt-spec.json`. Run t85.
- `seed-spitfire`: Claude's complete Spitfire project without code, renders, reviews, part coverage and action-ready; reset
  in three places, all needed (the skill re-derives the pass from each): the state file (pass/final steps pending, pass
  `blockout`, history and loops cleared, reference `h291/spitfire.png`), the spec's `sculptPipeline` (currentPass,
  completedPasses, lastCompletedPass, blockedReason, nextRequiredEvidence copied from the well's starting spec) and the spec's
  `reviewHistory` (emptied). The spec still passes `validate_sculpt_spec.py --strict-quality`. Run t86.

**t85 result (well from `seed-well`, 2026-12-01 07:30-11:30, 4 h cap):** gemma4:31b generated the blockout from the spec, passed
the blockout pass's review gates and then cycled in the structural pass (nine attempts in the pass history, the build step
reset each time) until the cap; the Stop hook sent it back 6 times. Final model: silhouette **0.28**, colour 0.19 (Claude's
blockout from the same spec 0.84 / 0.64; gemma's one-shot from the SVG 0.71): its edits broke the roof into a thin spike above
the posts and stretched the beam, so the review loop made the model worse, not better. Picture:
`~/i2t-runs/20261201-0730-gemma31-well/comparison.png`.

**The well (t85) and Spitfire (t86) runs were hit by a llama.cpp bug** (`llamacpp/README.md`, `llama.cpp-msgfix`): any
Claude Code tool result with an image plus a sibling text block failed with HTTP 400, so gemma saw its renders only rarely
(t85: 8 failed requests) and t86 died after 16 min on the Spitfire photo. **t85's 0.28 is therefore not a measure of the
review loop.** Re-runs on the fixed build: t87 (Spitfire), t88 (well), queued 2026-12-01 ~12:10.

## Re-runs on the fixed build (t87 Spitfire 12:04-16:04, t88 well 16:07-18:12, 2026-12-01; no image errors)

| | Well (t88) | Spitfire (t87) |
|---|---|---|
| End | **pipeline complete** (status complete, all 8 passes) in 125 min; Stop hook sent it back twice | 4 h cap, still in the blockout pass (tier1-diagnostics); hook 7× |
| Final model, silhouette (colour) | 0.33 (0.15) | front 0.12, side 0.28, top 0.14 (colours ~0: every material renders black) |
| **Skill's own generator from the spec, no model (control)** | 0.30 (0.14) | front 0.01, side 0.07, top 0.04 |
| Claude Opus, same spec, own code | 0.84 (0.64) blockout | 1.0 (the reference) |

The deterministic factory the skill generates from a validated spec is a poor start (the well's roof becomes a thin spike above
a brown block; the Spitfire's fuselage sticks out diagonally from an elliptical wing). gemma4:31b, now able to see its renders,
improves on that start only slightly and, on the well, walks the whole 8-pass loop to "complete" with a model that still looks
wrong. Claude's builds are its own code, written while reviewing, not the generator's output. So the skill's quality comes from
the agent rewriting the model while it reviews, which gemma4:31b does not do. Pictures: `~/i2t-runs/20261201-1607-gemma31-well/comparison.png`,
`~/i2t-runs/20261201-1204-gemma31-spitfire/comparison.png`.

## Planned after t89-t92: Blender and a dedicated image-to-3D model (user's go-ahead 2026-12-01)

1. **Blender, headless**: portable tarball in the home folder (no sudo, ~400 MB; `blender -b --python script.py`), path in an
   env var like the other tools; preflight check. **Installed 2026-12-01: Blender 5.3.0 at `~/opt/blender` (symlink to `~/opt/blender-5.3.0-linux-x64`, 1.3 GB, sha256 verified); headless bpy and glTF export checked.**
2. **`_bpy` variant of the bench tasks** (4 subjects, from the image and from the SVG): the model writes a Blender Python script
   that builds the object with Blender's operators (curves and lofts, bevel, boolean, subdivision, skin modifier) and exports
   glTF; the scorer loads the GLB (GLTFLoader) instead of calling `createModel()`, everything else unchanged. Same models as
   Tier 1, so the comparison with hand-written Three.js geometry is direct. Hypothesis: the geometry the local models get wrong
   (the well's roof, the Spitfire's fuselage loft) is one operator call in bpy.
3. **Dedicated image-to-3D as an upper reference**: **microsoft/TRELLIS.2-4B** (2025-12-01, MIT; GGUF builds exist) first —
   a photo to a textured mesh on one 24 GB card, Blender for decimation, scale and orientation, glTF out, scored with the same
   scorer. Not Hunyuan3D-2.x by default: its Tencent community licence excludes the EU, UK and South Korea (check before use).
   TripoSR (MIT, 2024) as a small, older control.
These give up the skill's promise (a model built in code) for a mesh asset: fine for game props, not for parts you want to
edit as code.

## New vision models and the two-stage path (t89-t93, 2026-12-01 19:10-20:12)

| Model / path | well | stall | lamp post | Spitfire |
|---|---|---|---|---|
| Nemotron-3.5-Super-VL-120B-A12B (UD-Q3_K_XL, 3 GPUs), from the image (t91) | 0.24 | 0.00 | 0.43 | 0.24 |
| qwen3.8-flash-next coder + vision, from the image (t89) | 0.24 | 0.24 | no file | 0.24 |
| gemma4:31b, via Unlimited-SVG greedy (t90; looped on lamp/Spitfire) | 0.24 | 0.81 | — | — |
| gemma4:31b, via Unlimited-SVG at 0.3/0.6 (t93) | **PASS** | 0.24 | 0.52 | 0.43 |
| flash-next, via Unlimited-SVG at 0.3/0.6 (t93) | no file | 0.33 | 0.24 | 0.24 |

- **Nemotron-3.5-Super-VL is no upgrade** (vision mean 0.23 vs gemma4:31b 0.36, Inkling 0.38); its Tier 2 run (t92) was skipped by the
  0.38 rule. Its `_spec` and greedy-`_viasvg` scores were low too.
- **Unlimited-SVG (stage 1) traces all four pictures almost exactly** at its README's temperatures (0.3 drawings, 0.6 photo; greedy
  looped to the 28k cap on the lamp post and the Spitfire), in 2-22 s each on one GPU (the Spitfire photo: 10k tokens, livery,
  roundels and codes included). Pictures: `~/i2t-runs/viasvg-t93/originals-vs-traced-{1,2}.png`.
- **Stage 2 is now the bottleneck:** gemma4:31b passes the well from its picture through the trace (the first pass from any
  picture), but the same model scores the stall 0.81 from one trace and 0.24 from another nearly identical one: building 3D from
  an SVG is the unreliable part, not seeing the picture.
- gpt-oss:120b scored 0 on the two greedy-trace tasks it finished (t90).

## Blender variant (t94, 2026-12-01 20:30-21:53; `img2three_bpy`, Blender 5.3.0 headless)

Partial credit, Three.js result from the same input in brackets (`_spec`: t80; `_viasvg`: t93 at the README temperatures):

| Model | well spec | stall spec | lamp spec | Spitfire spec | well traced | stall traced | lamp traced | Spitfire traced |
|---|---|---|---|---|---|---|---|---|
| gemma4:31b | 0 (0.71) | **P** (0.81) | 0 (0.81) | 0 (0.19) | 0 (P) | 0.71 (0.24) | 0 (0.52) | 0 (0.43) |
| qwen3.8:27b | nb (P) | 0.24 (0.24) | 0.24 (cc) | 0 (0) | 0 | 0 | nb | 0 |
| gpt-oss:120b | 0.62 (0.14) | 0.14 (0.86) | 0.14 (0.43) | 0 (0.24) | **P** | 0.14 | 0.24 | 0.14 |
| flash-next coder | 0.24 (0.71) | 0.71 (0.24) | 0 (0.52) | **0.90** (0.33) | 0.33 (nb) | 0.81 (0.33) | nb | nb |

- **12 of 32 answers crash inside Blender, every one on a wrong or invented bpy call** (`primitive_cone_add(radius=)`,
  `create_cone(diameter1=)`, `bpy.ops.mesh.primitive_cylinder`, `bpy.curves`, `BMVertSeq.discard`, `faces.new` on an existing face,
  ...), the same failure as the invented Raylib API on the fastengine GL tasks; every model has at least one. A crash scores 0.
- **Not better overall:** mean over the four `_spec` tasks Three.js → Blender: gemma4:31b 0.63 → 0.25, gpt-oss 0.42 → 0.23,
  qwen3.8:27b 0.31 → 0.12, flash-next 0.45 → 0.46. Blender's operators do not help when the API calls are wrong.
- **But the one subject where Three.js failed everyone is where Blender shines:** flash-next builds the Spitfire from the spec at
  **0.90** (all silhouette tiers over front/side/top, only the top colour tier missed; the best Three.js answer was 0.43). Lofted
  curves and elliptical wings are exactly what bpy is for. gpt-oss passes the traced well in Blender.
- A reference Blender well from the SVG's coordinates (40 lines, `well-bpy.reference.py`) passes at 0.85/0.65.
- **t95 (reproduced, token-identical, 9,679 tokens, 801-line bpy script):** flash-next's Blender Spitfire scores front 0.36, side
  0.87, top 0.88 (colour 0.23/0.36/0.57). It is recognisably the aircraft: fuselage, elliptical wings with roundels, tailplane, fin
  with the flash, propeller; the obvious fault is the spinner, built as a large grey sphere at the cockpit instead of at the nose,
  which also dominates the front view. Files and pictures: `~/i2t-runs/bpy-flashnext-spitfire/` (model.py, model.glb,
  comparison-side-top.png, comparison-front.png).

## Blender with the bpy API excerpt (t96, 2026-12-01 22:08-23:06; `docs/bpy-api.txt`, 127 lines generated from Blender 5.3)

| Model | crashes in Blender t94 → t96 | mean partial over 8 tasks t94 → t96 |
|---|---|---|
| gemma4:31b | 6 → 2 | 0.21 → 0.30 |
| qwen3.8:27b | 4 → 1 (passes the traced well) | 0.06 → 0.23 |
| gpt-oss:120b | 1 → 1 | 0.30 → 0.21 |
| flash-next coder | 1 → 4 | 0.37 → 0.24 (Spitfire spec 0.90 again) |
| all four | 12 → 8 | 0.24 → 0.25 |

- **The excerpt removes invented API names** (t94: `primitive_cylinder`, `radius=` on a cone, `bpy.curves`, `diameter1=` ...): none of
  t96's 8 crashes is one. What remains are logic errors in the models' own code: bmesh faces created twice (3), an empty hex
  string, a material looked up by a wrong name, a list times a float, `modifier_apply` without the object selected/active, a
  syntax error.
- **Scores do not move overall:** the crash fix helps gemma4:31b and qwen3.8:27b, while flash-next and gpt-oss lose points on
  tasks they passed or nearly passed before (answers change with the prompt; single runs move ±0.3 per task).
- So for these models the Blender route is not better than Three.js on average, but it produced the two strongest single
  results of the whole study (flash-next's Spitfire 0.90 twice; qwen3.8:27b / gpt-oss passing the traced well).

## TRELLIS.2 reference: installed, waiting for DINOv3 access (2026-12-02)

`~/GIT/TRELLIS.2` (microsoft, commit 75fbf01), installed by `install-local.sh` without conda or sudo: uv venv (Python 3.10), torch
2.6.0+cu124, **xformers instead of flash-attn** (`ATTN_BACKEND=xformers`; the sparse attention has no SDPA path), nvdiffrast 0.4.0,
CuMesh, FlexGEMM and o-voxel compiled for sm_86/sm_89 with CUDA 12.4 and g++-13 (the AMX header guards, as for Strata) — o-voxel's
`third_party/eigen` submodule linked to a downloaded Eigen 3.4.0 (`apt libeigen3-dev` would need sudo). Weights in the HF cache:
TRELLIS.2-4B (16 GB), the TRELLIS v1 sparse-structure decoder, ZhengPeng7/BiRefNet (MIT, used instead of the gated non-commercial
briaai/RMBG-2.0). Runner `i2t-trellis.py` (seed 1; each mesh scored at yaw 0/90/180/270, the best kept, since TRELLIS has no fixed
facing; scorer `--rotate-y`). **Blocked:** the image encoder facebook/dinov3-vitl16-pretrain-lvd1689m is gated (Meta's licence,
manual approval) and the token has no access yet — the user's step.

## TRELLIS.2 result (t97, 2026-12-02; one 4090, seed 1, 1-2 min per picture)

DINOv3 access granted (the approval covered the family, incl. lvd1689m). Three install fixes on the way: `einops` (BiRefNet's model
code), BiRefNet cast to fp32 in the runner (its fp16 weights vs TRELLIS's fp32 input), `transformers==4.57.1` (TRELLIS reads
`DINOv3ViTModel.layer`, which 5.x moved); all in `~/GIT/TRELLIS.2/install-local.sh` / `i2t-trellis.py`.

| | silhouette | colour | best yaw | time |
|---|---|---|---|---|
| well | **0.85** (pass tier 0.78) | 0.28 | 180 | 137 s |
| stall | **0.84** | 0.36 | 0 | 76 s |
| lamp post | **0.85** | 0.47 | 180 | 76 s |
| Spitfire front / side / top | 0.21 / 0.61 / **0.82** | 0.33 | 0 | 60 s |

**Far above every language-model route on shape**: all three drawings clear the top silhouette tier from the picture alone (the
best LLM results from a picture: 0.69 Inkling; via the trace one gemma pass), and the Spitfire comes out recognisably right from a
single banked photo, livery, roundels, codes and gear included (top 0.82; the front view is low because the reference build has no
gear or blades and the scorer frames thin parts strictly). **Colour is its weak side here** (0.28-0.47): the baked textures are
darker than the flat drawings (the well's stones nearly black), below the 0.55 tier, so by the bench's rule none of the four
"passes". The output is a dense textured mesh (200k triangles after decimation), not code. Pictures:
`~/i2t-runs/trellis/drawings.png`, `lamp-spitfire.png`; meshes `~/i2t-runs/trellis/*.glb`.

## t98-t101 (2026-12-02): scout models

- **t98/t101 Inkling-2-Mini-3D-Coder** (ccore, Q4_K_M, one 4090, master + msgfix): spot 8/10 at 86 tok/s, but **0/20 on the
  image groups, 19 out of budget**: with reasoning_effort none it still reasons in plain text ("Need create model matching
  SVG..."), and at a 24k budget (t101, well + stall via SVG) it loops ("Need maybe add depth to X. Good.") to the limit. Rejected.
- **t100 Hy4-flash Q2_K_L** (Serveurperso, 3×24 GB `--fit`, master + msgfix, reasoning off): spot 9/10, Rust 6/10 (0.86);
  img2three 2/8 (mean partial 0.48; passes well_spec and lamp_post_spec), viasvg 1/4 (0.64; passes the well), bpy 1/8 (0.58;
  passes stall_viasvg_bpy, 1 NO_BLOCKS). **The best local LLM on these groups so far** — the Blender mean is more than twice
  the t94/t96 models' (~0.25) — at ~28 tok/s.

## t105-t106 (2026-12-03): every set filled for Inkling-2-Mini and Hy4 on Strata

- **t106 Inkling-2-Mini on Strata, effort low** (UD-Q4, one 4090, `--think`, 16k budget): the 16 text tasks **8/16** — spec 3/4
  (0.98), SVG 2/4 (0.69), Blender 3/8 (0.55; passes well_spec_bpy, well_viasvg_bpy and **spitfire_spec_bpy**). The best local LLM
  so far. The same model on llama.cpp with reasoning off (none): SVG + Blender groups 2/12, 9 of them out of budget (plain-text
  analysis before the file).
- Hy4 SQ-64 on Strata (t103, reasoning off): spec 0.55, SVG 0.62, Blender 0.22 (answers end on the model's own EOS).
- **t107 Inkling-2-Mini on Strata, effort low, from the picture** (Strata's Vision-v2 reader; llama.cpp's mmproj is not readable
  by Strata): 0/4, mean partial 0.45 — the best vision result so far (well 0.81 misses only the silhouette bar; stall 0.24, lamp
  0.33, Spitfire 0.43). Earlier best means: Inkling on llama.cpp 0.38, gemma4:12b 0.38, gemma4:31b 0.36.
