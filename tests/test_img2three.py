"""img2three: the scorer separates good builds from cheats, and every task fails on its stub. Needs setup-img2three.sh
(node_modules and the reference material, not in git); skipped without it."""
import shutil
from pathlib import Path

import pytest

from lib.tasks import TASK_DATA_DIR, TASK_GROUPS, TASK_MAP, missing_requirements, prepare_workdir, run_tests_scored

SC = TASK_DATA_DIR / "_shared" / "ThreeScorer"
CLAUDE = SC / "fixtures" / "claude-spitfire"
WELL = Path.home() / "GIT" / "imagemodels" / "well" / "src" / "createWellModel.ts"
ready = (SC / "node_modules" / "three").exists() and all(not missing_requirements(TASK_MAP[t]) for t in TASK_GROUPS["img2three"])
pytestmark = pytest.mark.skipif(not ready, reason="run setup-img2three.sh first")

BOX = "import * as THREE from 'three';\nexport function createModel() { const g = new THREE.Group(); " \
      "g.add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial({ color: '#8a6a40' }))); return g; }\n"
BILLBOARD = "import * as THREE from 'three';\nexport function createModel() { const g = new THREE.Group(); " \
            "g.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.MeshBasicMaterial({ color: '#888888' }))); return g; }\n"


def grade(task_id: str, files: dict[str, str] | None = None) -> tuple[bool, dict]:
    task = TASK_MAP[task_id]
    work = prepare_workdir(task)
    try:
        for rel, text in (files or {}).items():
            (work / rel).write_text(text)
        ok, _out, score, _ = run_tests_scored(task, work)
        return ok, score
    finally:
        shutil.rmtree(work)


@pytest.mark.parametrize("task_id", TASK_GROUPS.get("img2three", []))
def test_stub_fails(task_id):
    ok, score = grade(task_id)
    assert not ok and score["score"] < 0.1


def test_claude_spitfire_passes_both_spitfire_tasks():
    files = {"src/createModel.ts": (CLAUDE / "createModel.ts").read_text(),
             "src/createSpitfireModel.ts": (CLAUDE / "createSpitfireModel.ts").read_text()}
    for tid in ("i2t_spitfire", "i2t_spitfire_spec"):
        ok, score = grade(tid, files)
        assert ok, score


@pytest.mark.skipif(not WELL.exists(), reason="Claude's well build is not on this machine")
def test_claude_well_passes_the_well():
    files = {"src/createModel.ts": "import { createWellModel } from './createWellModel';\n"
                                   "export function createModel() { return createWellModel().root; }\n",
             "src/createWellModel.ts": WELL.read_text()}
    ok, score = grade("i2t_well", files)
    assert ok, score


@pytest.mark.parametrize("task_id", ["i2t_well", "i2t_stall", "i2t_lamp_post", "i2t_spitfire"])
def test_a_box_fails(task_id):
    ok, score = grade(task_id, {"src/createModel.ts": BOX})
    assert not ok and score["score"] < 0.6, score


def test_a_flat_cutout_fails_the_depth_check():
    ok, score = grade("i2t_well", {"src/createModel.ts": BILLBOARD})
    assert not ok and any("has_depth" in f for f in score["failed"])


# --- Blender variant (img2three_bpy) ---
from lib.tasks import blender_path  # noqa: E402

bpy_ready = ready and blender_path().exists() and all(not missing_requirements(TASK_MAP[t]) for t in TASK_GROUPS["img2three_bpy"])
BPY_BOX = '''import bpy
def build():
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
'''


@pytest.mark.skipif(not bpy_ready, reason="needs Blender (~/opt/blender) and setup-img2three.sh")
@pytest.mark.parametrize("task_id", TASK_GROUPS.get("img2three_bpy", []))
def test_bpy_stub_fails(task_id):
    ok, score = grade(task_id)
    assert not ok and score["score"] < 0.1, score


@pytest.mark.skipif(not bpy_ready, reason="needs Blender (~/opt/blender) and setup-img2three.sh")
def test_bpy_reference_well_passes_and_a_box_fails():
    ref = (TASK_DATA_DIR / "i2t_well_spec_bpy" / "model.reference.py").read_text()
    ok, score = grade("i2t_well_spec_bpy", {"model.py": ref})
    assert ok, score
    ok, score = grade("i2t_well_spec_bpy", {"model.py": BPY_BOX})
    assert not ok and score["score"] < 0.6, score


def test_bpy_tasks_carry_the_canonical_api_excerpt():
    canonical = (TASK_DATA_DIR / "_shared" / "BpyApi" / "bpy-5.3-api.txt").read_text()
    for tid in TASK_GROUPS["img2three_bpy"]:
        task = TASK_MAP[tid]
        assert "docs/bpy-api.txt" in task.context_files
        assert (TASK_DATA_DIR / task.subdir / "docs" / "bpy-api.txt").read_text() == canonical, tid


@pytest.mark.skipif(not blender_path().exists(), reason="needs Blender (~/opt/blender)")
def test_bpy_api_excerpt_generator_reproduces_it(tmp_path):
    import subprocess
    out = tmp_path / "api.txt"
    subprocess.run([str(blender_path()), "-b", "--factory-startup", "--python",
                    str(TASK_DATA_DIR / "_shared" / "BpyApi" / "make_api.py"), "--", str(out)],
                   capture_output=True, text=True, timeout=300, check=True)
    assert out.read_text() == (TASK_DATA_DIR / "_shared" / "BpyApi" / "bpy-5.3-api.txt").read_text()
