"""img2three: render src/createModel.ts headless and score it against the reference views (tests/i2t.json sets the views
and the tiers). The scorer and its node_modules live in task_data/_shared/ThreeScorer (BENCH_SHARED_DIR, set by the
harness; setup-img2three.sh installs them and the reference views)."""
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "tests" / "i2t.json").read_text())


def scorer() -> Path:
    shared = os.environ.get("BENCH_SHARED_DIR")
    if not shared:
        pytest.fail("BENCH_SHARED_DIR is not set (task_data/_shared of llm-test-bench; run setup-img2three.sh first)")
    d = Path(shared) / "ThreeScorer"
    link = ROOT / "node_modules"
    if not link.exists():
        link.symlink_to(d / "node_modules")
    return d


@pytest.fixture(scope="session")
def result() -> dict:
    d = scorer()
    out = ROOT / "score.json"
    r = subprocess.run(["node", str(d / "score.mjs"), "--model", "src/createModel.ts", "--ref", "reference/ref-views.json",
                        "--out", str(out), "--views", ",".join(CFG["views"]), "--png-dir", "renders"],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode or not out.exists():
        pytest.fail(f"the scorer failed: {r.stdout[-2000:]}{r.stderr[-2000:]}")
    res = json.loads(out.read_text())
    print("SCORE", json.dumps({"views": res["views"], "depth_ratio": res["depth_ratio"], "stats": res["stats"]}))
    return res


def mean(res: dict, key: str) -> float:
    return sum(res["views"][v][key] for v in CFG["views"]) / len(CFG["views"])


def test_typecheck():
    d = scorer()
    r = subprocess.run(["node", str(d / "node_modules" / "typescript" / "bin" / "tsc"), "-p", "tsconfig.json"],
                       cwd=ROOT, capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stdout[-3000:]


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
