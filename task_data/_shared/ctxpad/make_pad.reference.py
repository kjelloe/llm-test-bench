"""Builds task_data/_shared/ctxpad/: CarrierDominion's own JavaScript at a pinned commit, the padding of the ctxcode tasks
(a real game repo around a coding task, at 64k-200k tokens). Run from the repo root with the CarrierDominion checkout at
~/GIT/CarrierDominion (or CD_REPO); writes carrierdominion/<path> and MANIFEST.txt, byte for byte the same on every run.

    python3 task_data/_shared/ctxpad/make_pad.reference.py
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

COMMIT = "5223471"
REPO = Path(os.environ.get("CD_REPO", Path.home() / "GIT" / "CarrierDominion"))
OUT = Path(__file__).resolve().parent
KEEP = re.compile(r"\.(js|mjs|cjs)$")
DROP = re.compile(r"vendor|node_modules|\.min\.|three|dist/|fixtures")
# the base tasks' own sources (cs_port_helm's helm functions, cs_coord_bam's coords) stay out, so the padding never holds a
# second copy of what a task is about
EXCLUDE = {"client/main.js", "client/render/coords.js"}


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True, timeout=60).stdout


def main() -> None:
    paths = sorted(p for p in git("ls-tree", "-r", "--name-only", COMMIT).decode().splitlines()
                   if KEEP.search(p) and not DROP.search(p) and p not in EXCLUDE)
    shutil.rmtree(OUT / "carrierdominion", ignore_errors=True)
    lines = [f"CarrierDominion {COMMIT}: {len(paths)} files (path, characters)"]
    for p in paths:
        data = git("show", f"{COMMIT}:{p}")
        dest = OUT / "carrierdominion" / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        lines.append(f"{p}\t{len(data.decode('utf-8'))}")
    (OUT / "MANIFEST.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
