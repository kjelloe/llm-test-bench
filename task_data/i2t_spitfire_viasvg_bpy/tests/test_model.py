"""img2three, Blender variant: run model.py's build() in headless Blender (tools/run_blender.py exports model.glb), then score
the glTF like the Three.js tasks (tests/i2t.json: views and tiers). Blender: BLENDER, default ~/opt/blender/blender; the
scorer and its node_modules: BENCH_SHARED_DIR (task_data/_shared of llm-test-bench)."""
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "tests" / "i2t.json").read_text())
BLENDER = os.environ.get("BLENDER", str(Path.home() / "opt" / "blender" / "blender"))


def scorer() -> Path:
    shared = os.environ.get("BENCH_SHARED_DIR")
    if not shared:
        pytest.fail("BENCH_SHARED_DIR is not set (task_data/_shared of llm-test-bench; run setup-img2three.sh first)")
    return Path(shared) / "ThreeScorer"


@pytest.fixture(scope="session")
def blender_run() -> subprocess.CompletedProcess:
    glb = ROOT / "model.glb"
    if glb.exists():
        glb.unlink()
    return subprocess.run([BLENDER, "-b", "--factory-startup", "--python", "tools/run_blender.py", "--", str(glb)],
                          cwd=ROOT, capture_output=True, text=True, timeout=600)


@pytest.fixture(scope="session")
def result(blender_run) -> dict:
    d = scorer()
    out = ROOT / "score.json"
    r = subprocess.run(["node", str(d / "score.mjs"), "--glb", "model.glb", "--ref", "reference/ref-views.json",
                        "--out", str(out), "--views", ",".join(CFG["views"]), "--png-dir", "renders"],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode or not out.exists():
        pytest.fail(f"the scorer failed: {r.stdout[-2000:]}{r.stderr[-2000:]}")
    res = json.loads(out.read_text())
    print("SCORE", json.dumps({"views": res["views"], "depth_ratio": res["depth_ratio"], "stats": res["stats"]}))
    return res


def mean(res: dict, key: str) -> float:
    return sum(res["views"][v][key] for v in CFG["views"]) / len(CFG["views"])


def test_blender_build(blender_run):
    errs = [l for l in (blender_run.stdout + blender_run.stderr).splitlines() if "Error" in l or "Traceback" in l]
    assert blender_run.returncode == 0 and (ROOT / "model.glb").exists() and not errs, "\n".join(errs[-20:]) or blender_run.stderr[-3000:]


def test_builds_and_renders(result):
    assert result["build"] and not result["error"], result["error"]


def test_has_depth(result):
    assert result["depth_ratio"] >= CFG["min_depth_ratio"], f"flat model: depth ratio {result['depth_ratio']:.3f}"


@pytest.mark.parametrize("tier", CFG["silhouette"], ids=lambda t: f"silhouette_{round(t * 100)}")
def test_silhouette(result, tier):
    assert mean(result, "iou") >= tier, f"silhouette overlap {mean(result, 'iou'):.3f} < {tier} ({result['views']})"


@pytest.mark.parametrize("tier", CFG["colour"], ids=lambda t: f"colour_{round(t * 100)}")
def test_colour(result, tier):
    assert mean(result, "colour") >= tier, f"colour match {mean(result, 'colour'):.3f} < {tier} ({result['views']})"
