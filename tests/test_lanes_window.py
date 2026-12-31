"""lanes-window.sh against a stand-in llmctl and systemctl: waits for idle, stops, runs, always restarts."""
import os
import stat
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "lanes-window.sh"


def _exe(path: Path, body: str) -> None:
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _run(tmp_path: Path, active: bool, idle_after: int, cmd: list[str]) -> tuple[int, list[str]]:
    log = tmp_path / "log"
    count = tmp_path / "idle-calls"
    count.write_text("0")
    _exe(tmp_path / "llmctl", f"""echo "$@" >> {log}
case "$1" in
  units) echo llm-backend ;;
  idle) n=$(($(cat {count}) + 1)); echo $n > {count}; [ $n -gt {idle_after} ] ;;
esac
""")
    _exe(tmp_path / "systemctl", "exit 0\n" if active else "exit 3\n")
    env = {**os.environ, "LLMCTL": str(tmp_path / "llmctl"), "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    rc = subprocess.run([str(SCRIPT), "--idle", "30", "--poll", "0", "--", *cmd], env=env,
                        capture_output=True, text=True, timeout=30).returncode
    calls = log.read_text().splitlines() if log.exists() else []
    return rc, [c for c in calls if c != "units"]


def test_waits_for_idle_then_stops_runs_and_restarts(tmp_path):
    rc, calls = _run(tmp_path, active=True, idle_after=2, cmd=["true"])
    assert rc == 0
    assert calls == ["idle 30", "idle 30", "idle 30", "stop", "start"]


def test_restarts_even_when_the_command_fails(tmp_path):
    rc, calls = _run(tmp_path, active=True, idle_after=0, cmd=["sh", "-c", "exit 7"])
    assert rc == 7
    assert calls[-2:] == ["stop", "start"]


def test_leaves_a_stopped_backend_alone(tmp_path):
    rc, calls = _run(tmp_path, active=False, idle_after=0, cmd=["true"])
    assert rc == 0
    assert calls == []


def _run_signalled(tmp_path: Path, cmd: str, outer: list[str], grace: str = "5") -> tuple[int, list[str]]:
    """Like _run, but the wrapped command and llmctl share one log, so the order of 'command ended' and 'start' shows."""
    log = tmp_path / "log"
    _exe(tmp_path / "llmctl", f"""echo "$@" >> {log}
case "$1" in units) echo llm-backend ;; esac
""")
    _exe(tmp_path / "systemctl", "exit 0\n")
    env = {**os.environ, "LLMCTL": str(tmp_path / "llmctl"), "PATH": f"{tmp_path}:{os.environ['PATH']}",
           "LANES_GRACE": grace, "LOG": str(log)}
    rc = subprocess.run([*outer, str(SCRIPT), "--idle", "0", "--poll", "0", "--", "sh", "-c", cmd], env=env,
                        capture_output=True, text=True, timeout=60).returncode
    lines = log.read_text().splitlines() if log.exists() else []
    return rc, [c for c in lines if c != "units"]


# The wrapped command takes a second to clean up on SIGTERM, like run.sh stopping its llama-server.
_SLOW_EXIT = 'trap "sleep 1; echo command-ended >> $LOG; exit 143" TERM; echo command-started >> $LOG; sleep 30 & wait'


def test_timeout_on_the_whole_group_still_restarts_after_the_command(tmp_path):
    # `timeout` signals its whole process group; on 2026-12-31 that killed the restart and the lane stayed down 5 h.
    rc, calls = _run_signalled(tmp_path, _SLOW_EXIT, ["timeout", "2"])
    assert rc == 124
    assert calls == ["idle 0", "stop", "command-started", "command-ended", "start"]


def test_sigterm_to_the_script_ends_the_command_then_restarts(tmp_path):
    rc, calls = _run_signalled(tmp_path, _SLOW_EXIT, ["timeout", "--foreground", "2"])
    assert calls == ["idle 0", "stop", "command-started", "command-ended", "start"]


def test_a_command_that_ignores_sigterm_is_killed_after_the_grace(tmp_path):
    cmd = 'trap "" TERM; echo command-started >> $LOG; sleep 30'
    rc, calls = _run_signalled(tmp_path, cmd, ["timeout", "2"], grace="1")
    assert calls[-1] == "start"
    assert calls.count("start") == 1
