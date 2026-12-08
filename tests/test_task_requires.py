"""Task.requires: a task whose programs are missing is skipped as SKIPPED_ENV, an infrastructure skip (not a failure)."""
from lib.reporting import _INFRA_ERROR_KINDS
from lib.tasks import Task, missing_requirements


def _task(requires):
    return Task(id="t", description="", subdir="t", editable_files=[], context_files=[], test_cmd=["true"], requires=requires)


def test_missing_programs_are_reported():
    assert missing_requirements(_task(("sh", "no-such-program-xyz"))) == ["no-such-program-xyz"]


def test_no_requirements_or_all_present():
    assert missing_requirements(_task(())) == []
    assert missing_requirements(_task(("sh",))) == []


def test_skipped_env_counts_as_infrastructure():
    assert "SKIPPED_ENV" in _INFRA_ERROR_KINDS


def test_files_a_setup_script_provides_are_requirements_too():
    t = Task(id="t", description="", subdir="i2t_well", editable_files=[], context_files=[], test_cmd=["true"],
             needs_files=("reference/no-such-file.json",))
    assert missing_requirements(t) == ["reference/no-such-file.json"]


def test_images_become_data_url_content_parts(tmp_path):
    from lib.tasks import image_parts
    (tmp_path / "ref.png").write_bytes(b"\x89PNG fake")
    t = Task(id="t", description="", subdir="t", editable_files=[], context_files=[], test_cmd=["true"], images=("ref.png",))
    [part] = image_parts(t, tmp_path)
    assert part == {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORyBmYWtl"}}


def test_a_model_has_vision_with_an_mmproj_or_the_flag():
    from types import SimpleNamespace
    from bench import has_vision
    from lib.model_config import ModelConfig
    llama = SimpleNamespace(backend="llama-server", vision=False)
    assert has_vision(llama, ModelConfig("m", "m.gguf", {"mmproj": "mmproj-m.gguf"}))
    assert not has_vision(llama, ModelConfig("m", "m.gguf", {}))
    assert has_vision(SimpleNamespace(backend="openai-ext", vision=True), None)
    assert not has_vision(SimpleNamespace(backend="openai-ext", vision=False), None)


def test_short_temp_space_is_reported(monkeypatch, tmp_path):
    import shutil as _sh
    from lib import tasks
    monkeypatch.setattr(tasks.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(_sh, "disk_usage", lambda p: _sh._ntuple_diskusage(10, 9, int(0.5 * 2**30)))
    assert "0.5 GB free" in tasks.tmp_space_short()
    monkeypatch.setattr(_sh, "disk_usage", lambda p: _sh._ntuple_diskusage(10, 0, 50 * 2**30))
    assert tasks.tmp_space_short() is None
