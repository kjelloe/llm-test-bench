# img2threejs test plan: which local models can turn an image into a procedural Three.js model

Status 2026-11-29: plan and design, nothing built. Decisions (user): both tiers, bench first; objects only; two variants
(vision, and spec-given for text-only models); no frontier baseline run (Claude's existing Spitfire build is used as the
reference instead).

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

## Open questions for the user

1. May the four `h291` references (your game art) and Claude's Spitfire outputs be used as test fixtures, kept out of git?
2. Tier 2 needs the lane down for a whole night per run: acceptable?
3. Which vision models' mmproj files to fetch (Qwen3.8-27B, gemma4:31b-qat, Inkling-2-Mini; ~1 GB each)?
