"""i2t-agent.sh refuses bad arguments before it touches a GPU (img2three Tier 2)."""
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "i2t-agent.sh"


def run(*args):
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


def test_usage_without_arguments():
    r = run()
    assert r.returncode == 2 and "i2t-agent.sh <gemma31|inkling>" in r.stdout


def test_unknown_model_and_subject_and_option_are_refused():
    assert run("llama", "well").returncode == 2
    assert run("inkling", "teapot").returncode == 2
    assert run("inkling", "well", "--bogus", "1").returncode == 2
