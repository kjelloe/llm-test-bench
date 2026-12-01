"""i2t-agent.sh refuses bad arguments before it touches a GPU (img2three Tier 2)."""
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "i2t-agent.sh"


def run(*args):
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


def test_usage_without_arguments():
    r = run()
    assert r.returncode == 2 and "i2t-agent.sh <gemma31|inkling|nemotron|flashnext>" in r.stdout


def test_unknown_model_and_subject_and_option_are_refused():
    assert run("llama", "well").returncode == 2
    assert run("inkling", "teapot").returncode == 2
    assert run("inkling", "well", "--bogus", "1").returncode == 2


def test_enforce_passes_stop_hook_blocks_until_the_skill_state_is_complete(tmp_path):
    import json
    import re
    text = SCRIPT.read_text()
    frag = re.search(r'^    mkdir -p "\$PROJ/\.claude/hooks"\n.*?^JSON$', text, re.S | re.M).group(0)
    proj = tmp_path / "project"
    proj.mkdir()
    subprocess.run(["bash", "-c", frag], env={"PROJ": str(proj), "PATH": "/usr/bin:/bin"}, check=True, timeout=30)
    json.loads((proj / ".claude" / "settings.json").read_text())
    env = {"CLAUDE_PROJECT_DIR": str(proj), "I2T_SKILL": str(tmp_path / "no-skill"), "PATH": "/usr/bin:/bin"}
    hook = ["python3", str(proj / ".claude" / "hooks" / "require_complete.py")]
    r = subprocess.run(hook, input="{}", env=env, cwd=proj, capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "not complete" in r.stderr
    assert (tmp_path / "stop-hook.log").read_text().count("blocked") == 1
    (proj / ".img2threejs").mkdir()
    for status, rc in (("active", 2), ("stopped", 0), ("complete", 0)):
        (proj / ".img2threejs" / "state.json").write_text(json.dumps({"status": status}))
        assert subprocess.run(hook, input=b"{}", env=env, cwd=proj, timeout=30, capture_output=True).returncode == rc
