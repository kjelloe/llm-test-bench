"""ctxcode: base tasks unchanged inside a long real-repo context (lib/tasks.py, task_data/_shared/ctxpad)."""
import filecmp
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from bench import run_one
from lib.tasks import (CHARS_PER_TOKEN, CTXCODE_BASES, CTXCODE_HARD_BASES, CTXCODE_SIZES, DEFAULT_TASKS, TASK_DATA_DIR, TASK_GROUPS,
                       TASK_MAP, build_prompt, export_task, prepare_workdir)
from tests.test_rust_tasks import _answer, _chat

IDS = TASK_GROUPS["ctxcode"] + TASK_GROUPS["ctxcode_hard"]
REPO = Path(__file__).resolve().parent.parent


def test_group_shape_and_opt_in():
    assert len(IDS) == (len(CTXCODE_BASES) + len(CTXCODE_HARD_BASES)) * len(CTXCODE_SIZES) * 2
    assert not {t.id for t in DEFAULT_TASKS} & set(IDS)
    for tid in IDS:
        t, base = TASK_MAP[tid], TASK_MAP[tid.split("_", 1)[1].rsplit("_", 2)[0]]
        assert t.private and t.subdir == base.subdir and t.test_cmd == base.test_cmd and t.editable_files == base.editable_files
        assert set(base.context_files) <= set(t.context_files)
        pad = [c for c in t.context_files if c.startswith("repo/")]
        own = [c for c in t.context_files if not c.startswith("repo/")]
        first_own = t.context_files.index(own[0])
        assert (first_own == len(pad)) if tid.endswith("_end") else (first_own == 0)


@pytest.mark.parametrize("tid", [i for i in IDS if "movement" in i or "combat" in i or "heightmap" in i])
def test_prompt_size_matches_its_label(tid):
    t = TASK_MAP[tid]
    w = prepare_workdir(t)
    try:
        k = len(build_prompt(t, w)) / CHARS_PER_TOKEN / 1000
    finally:
        shutil.rmtree(w)
    label = int(tid.rsplit("_", 2)[1].rstrip("k"))
    assert label <= k <= label * 1.06, f"{tid}: {k:.1f}k tokens"
    assert k * 1000 + 32000 <= t.num_ctx


def test_workdir_is_the_base_task_plus_the_padding(tmp_path):
    t = TASK_MAP["ctxcode_cs_port_helm_128k_deep"]
    w = prepare_workdir(t)
    try:
        for rel in t.context_files + t.editable_files:
            src = TASK_DATA_DIR / t.subdir / rel if not rel.startswith("repo/") else \
                TASK_DATA_DIR / "_shared/ctxpad/carrierdominion" / rel.removeprefix("repo/CarrierDominion/")
            assert filecmp.cmp(w / rel, src, shallow=False), rel
    finally:
        shutil.rmtree(w)
    export_task(t, tmp_path / "x")
    assert (tmp_path / "x" / t.context_files[-1]).is_file() and not list((tmp_path / "x").rglob("*.reference.*"))


def test_padding_regenerates_byte_for_byte(tmp_path):
    repo = Path.home() / "GIT" / "CarrierDominion"
    if not (repo / ".git").exists():
        pytest.skip("CarrierDominion checkout not present")
    gen = TASK_DATA_DIR / "_shared/ctxpad/make_pad.reference.py"
    copy = tmp_path / "ctxpad"
    copy.mkdir()
    shutil.copy(gen, copy / gen.name)
    subprocess.run([sys.executable, str(copy / gen.name)], check=True, timeout=300)
    assert (copy / "MANIFEST.txt").read_bytes() == (TASK_DATA_DIR / "_shared/ctxpad/MANIFEST.txt").read_bytes()
    assert not filecmp.dircmp(copy / "carrierdominion", TASK_DATA_DIR / "_shared/ctxpad/carrierdominion").diff_files


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="dotnet not installed")
@pytest.mark.parametrize("tid", ["ctxcode_cs_port_helm_200k_deep", "ctxcode_cs_coord_bam_64k_end",
                                 "ctxcode_cs_port_heightmap_200k_end", "ctxcode_node_seat_reconnect_128k_deep"])
def test_reference_passes_end_to_end(tid):
    task = TASK_MAP[tid]
    rec = run_one(model="mock", task=task, client_url="http://unused", num_ctx=task.num_ctx, temperature=0.0,
                  seed=1, num_predict=400, model_timeout=60, chat_fn=_chat(_answer(task)))
    assert rec["baseline_failed"] is True
    assert rec["tests_pass"] is True, str(rec.get("error_detail"))[-1500:]


def test_hard_padding_has_no_second_copy_of_the_task_files():
    for tid in TASK_GROUPS["ctxcode_hard"]:
        t = TASK_MAP[tid]
        own = {Path(c).name for c in t.context_files if not c.startswith("repo/")}
        assert not {Path(c).name for c in t.context_files if c.startswith("repo/")} & own, tid
