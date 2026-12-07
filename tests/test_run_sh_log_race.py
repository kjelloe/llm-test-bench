"""run.sh: parallel starts (hosted-model runs) each claim their own log number and never fail on the run-latest.log symlink."""
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_parallel_starts_get_distinct_logs(tmp_path):
    head = REPO.joinpath("run.sh").read_text().split("_RUN_START=")[0]
    (tmp_path / "logs").mkdir()
    script = tmp_path / "r.sh"
    script.write_text(head + 'echo "LOG=$_LOG_FILE"\n')
    procs = [subprocess.Popen(["bash", str(script)], cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
             for _ in range(6)]
    outs = [p.communicate(timeout=30)[0] for p in procs]
    assert all(p.returncode == 0 for p in procs), outs
    logs = {line.split("=", 1)[1] for o in outs for line in o.splitlines() if line.startswith("LOG=")}
    assert len(logs) == 6
    assert (tmp_path / "logs" / "run-latest.log").is_symlink()
