import base64
import mimetypes
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from lib.test_results import build_errors, score_output

TASK_DATA_DIR = Path(__file__).parent.parent / "task_data"


@dataclass
class Task:
    id: str
    description: str
    subdir: str
    editable_files: list[str]
    context_files: list[str]
    test_cmd: list[str]
    test_timeout: int = 60
    setup_cmd: list[str] | None = None
    setup_timeout: int = 120
    difficulty: int = 1  # 1=Easy  2=Medium  3=Hard
    num_ctx: int | None = None          # override global --num-ctx for this task (None = use global)
    min_predict: int | None = None      # floor on --num-predict for this task
    model_timeout: int | None = None    # override global --model-timeout for this task (seconds)
    min_vram_gb: int = 0                # skip task on hardware with less total VRAM (0 = no guard)
    requires: tuple[str, ...] = ()      # programs that must be on PATH (e.g. xvfb-run); else SKIPPED_ENV
    wall_time_budget_s: int | None = None  # PASS_BUT_SLOW threshold; None = no limit
    thinking_budget: int | None = None  # max thinking tokens for thinking models; None = unlimited
    # Partial-credit weights: test-name substring -> weight (first match wins, default 1).
    test_weights: dict[str, float] | None = None
    images: tuple[str, ...] = ()        # task-dir paths sent as image inputs; a model without vision gets SKIPPED_ENV
    needs_files: tuple[str, ...] = ()   # task-dir paths a setup script provides (not in git); else SKIPPED_ENV
    # (source under task_data/, path in the workdir): files copied in beside the task's own (ctxcode's repo padding)
    shared_files: tuple[tuple[str, str], ...] = ()
    private: bool = False               # holds the user's private repo source: never sent to a hosted backend


def missing_requirements(task: Task) -> list[str]:
    """Programs the task needs that are not on PATH (a box without a display stack skips GL tasks), and files a setup
    script must provide first (fixtures kept out of git)."""
    missing = [p for p in task.requires if not (blender_path().exists() if p == "blender" else shutil.which(p))]
    return missing + [f for f in task.needs_files if not (TASK_DATA_DIR / task.subdir / f).exists()]


MIN_TMP_FREE_GB = 2.0   # below this the workdir copy, `dotnet restore` (MSBuild temp) and cargo fail with "No space left on device"


def tmp_space_short(min_gb: float = MIN_TMP_FREE_GB) -> str | None:
    """A note when the temp dir (TMPDIR; /tmp is a RAM disk on WSL) is nearly full, else None: such a task is an
    infrastructure skip, not a model failure (2026-12-08: another job filled /tmp and every C# task failed at MSBuild)."""
    tmp = tempfile.gettempdir()
    free_gb = shutil.disk_usage(tmp).free / 2**30
    return f"only {free_gb:.1f} GB free in {tmp} (need {min_gb:g}); set TMPDIR to a disk with room" if free_gb < min_gb else None


def blender_path() -> Path:
    """Blender for the img2three _bpy tasks: BLENDER, else the portable install at ~/opt/blender (not on PATH)."""
    return Path(os.environ.get("BLENDER", Path.home() / "opt" / "blender" / "blender"))


def image_parts(task: Task, workdir: Path) -> list[dict]:
    """The task's images as OpenAI chat content parts (data URLs), for the user message after the prompt text."""
    parts = []
    for rel in task.images:
        mime = mimetypes.guess_type(rel)[0] or "image/png"
        data = base64.b64encode((workdir / rel).read_bytes()).decode()
        parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}})
    return parts


def build_prompt(task: Task, workdir: Path) -> str:
    lines = [
        "You are a coding assistant. Fix the file(s) listed under EDITABLE FILES so all tests pass.",
        "",
        "OUTPUT FORMAT — you must follow this exactly:",
        "",
        "BEGIN_FILE path/to/file.ext",
        "... complete corrected file content ...",
        "END_FILE",
        "",
        "RULES:",
        "- Output ONLY BEGIN_FILE / END_FILE blocks. Nothing else.",
        "- Do NOT use markdown code fences (```), XML, JSON, or any other wrapper.",
        "- Do NOT add preamble, explanation, or commentary before or after the blocks.",
        "- Only edit files listed under EDITABLE FILES.",
        "- Output the complete file content inside each block — not just the changed lines.",
        "",
        f"TASK: {task.description}",
        "",
        "EDITABLE FILES (output corrected versions of ALL of these):",
        "",
    ]
    for rel in task.editable_files:
        content = (workdir / rel).read_text(encoding="utf-8")
        lines += [f"BEGIN_FILE {rel}", content.rstrip("\n"), "END_FILE", ""]

    if task.context_files:
        lines += ["CONTEXT FILES (read-only — do not edit):", ""]
        for rel in task.context_files:
            content = (workdir / rel).read_text(encoding="utf-8")
            lines += [f"--- {rel} ---", content.rstrip("\n"), ""]

    return "\n".join(lines)


def prepare_workdir(task: Task) -> Path:
    src = TASK_DATA_DIR / task.subdir
    tmp = Path(tempfile.mkdtemp(prefix=f"bench_{task.id}_"))
    # a cache left by a local test run would make tracebacks name task_data/ instead of the workdir
    shutil.copytree(src, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "bin", "obj", "target"))
    _copy_shared(task, tmp)
    return tmp


def _copy_shared(task: Task, dest: Path) -> None:
    for src_rel, dest_rel in task.shared_files:
        (dest / dest_rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(TASK_DATA_DIR / src_rel, dest / dest_rel)


# Files present in task_data/ that must never reach an export — human-only reference
# solutions or generated cache junk from a prior local test run.
_EXPORT_EXCLUDE_GLOBS = ("*.reference.*", ".pytest_cache", "__pycache__", ".git", "node_modules", "bin", "obj", "target")


def export_task(task: Task, dest_dir: Path) -> None:
    """Write a self-contained, shareable copy of `task` to `dest_dir`.

    Includes every file needed to run task.setup_cmd / task.test_cmd (matching what
    prepare_workdir gives the harness itself), minus human-only reference solutions.
    Also writes TASK.md (goal + editable/context files + how to check your work) and
    PROMPT.txt (the exact prompt text the harness sends to a model, for chat-only allies).
    """
    if dest_dir.exists() and any(dest_dir.iterdir()):
        raise FileExistsError(f"{dest_dir} already exists and is not empty")

    src = TASK_DATA_DIR / task.subdir
    shutil.copytree(src, dest_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*_EXPORT_EXCLUDE_GLOBS))
    _copy_shared(task, dest_dir)

    editable_list = "\n".join(f"- `{f}`" for f in task.editable_files)
    context_list = "\n".join(f"- `{f}`" for f in task.context_files) or "(none)"
    setup_line = f"\n**Setup:** `{' '.join(task.setup_cmd)}`\n" if task.setup_cmd else ""
    task_md = f"""# {task.id}

**Difficulty:** L{task.difficulty}

## Goal

{task.description}

## Files you may edit

{editable_list}

## Context files (read-only — do not edit)

{context_list}
{setup_line}
## Check your work

```
{" ".join(task.test_cmd)}
```

All tests must pass. `PROMPT.txt` in this directory is the exact prompt the benchmark harness
sends to a model for this task — useful if your coding assistant works by chat/paste rather
than by reading files directly from this directory.
"""
    (dest_dir / "TASK.md").write_text(task_md, encoding="utf-8")
    (dest_dir / "PROMPT.txt").write_text(build_prompt(task, dest_dir), encoding="utf-8")


def _run_full(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        # BENCH_SHARED_DIR lets a test find task_data/_shared from its temporary work dir (the img2three scorer)
        env = {**os.environ, "BENCH_SHARED_DIR": str(TASK_DATA_DIR / "_shared")}
        r = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return -1, f"Timed out after {timeout}s"


def _truncate(out: str) -> str:
    # Keep the head (primary errors) and tail (summary) — both matter for cascading failures.
    if len(out) > 12000:
        out = out[:6000] + "\n…(truncated)…\n" + out[-4000:]
    return out


def _run(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    rc, out = _run_full(cmd, cwd, timeout)
    return rc, _truncate(out)


def run_setup(task: Task, workdir: Path) -> tuple[bool, str]:
    if not task.setup_cmd:
        return True, ""
    rc, out = _run(task.setup_cmd, workdir, task.setup_timeout)
    return rc == 0, out


def run_tests(task: Task, workdir: Path) -> tuple[bool, str]:
    rc, out = _run(task.test_cmd, workdir, task.test_timeout)
    return rc == 0, out


def run_tests_scored(task: Task, workdir: Path) -> tuple[bool, str, dict | None, dict | None]:
    """run_tests plus partial credit and build errors, both read from the full output before
    truncation drops the per-test lines (dotnet test output is often ~100 KB)."""
    rc, out = _run_full(task.test_cmd, workdir, task.test_timeout)
    # fastengine tasks (fe_*) are plain .NET 10, so a missing namespace there is a mistake, not a Unity rule
    unity_rules = not task.id.startswith("fe_")
    return rc == 0, _truncate(out), score_output(out, task.test_weights), build_errors(out, unity_rules) if rc != 0 else None


# ---------------------------------------------------------------------------
# Built-in tasks
# ---------------------------------------------------------------------------

NODE_SLUGIFY = Task(
    id="node_slugify",
    difficulty=2,
    description=(
        "The slugify function in src/slug.js is broken. Fix it so all tests pass. "
        "The function must: "
        "(1) lowercase the input; "
        "(2) remove apostrophes silently without creating a separator (\"it's\" → \"its\", not \"it-s\"); "
        "(3) replace every remaining run of non-alphanumeric characters "
        "(spaces, hyphens, punctuation, etc.) with a single hyphen; "
        "(4) trim any leading and trailing hyphens from the result."
    ),
    subdir="node_slugify",
    editable_files=["src/slug.js"],
    context_files=["tests/slug.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/slug.test.js"],
    test_timeout=30,
    setup_cmd=["npm", "install", "--prefer-offline"],
    setup_timeout=120,
    min_predict=8000,   # gpt-oss:20b, qwen3.5:35b TRUNCATED at ~4800 default; thinking models need room
)

PYTHON_SAFE_DIV = Task(
    id="python_safe_div",
    difficulty=1,
    description=(
        "calc.safe_div(a, b) must raise ValueError (not ZeroDivisionError) "
        "when b == 0. The current implementation does not do this. "
        "Fix calc.py so all tests pass."
    ),
    subdir="python_safe_div",
    editable_files=["calc.py"],
    context_files=["tests/test_calc.py"],
    test_cmd=["python", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,   # thinking models (deepseek-r1, qwen3.5) exhaust 400-token default in reasoning
)

DOTNET_SAS = Task(
    id="dotnet_sas",
    difficulty=1,
    description=(
        "SasHelper.GenerateSasUri in src/MicroAzureSas/SasHelper.cs "
        "produces a SAS token with ExpiresOn set in the past. "
        "Fix it so ExpiresOn is approximately 60 minutes in the future. "
        "The ONLY change required is the integer argument to AddMinutes: change -10 to 60. "
        "Do not add, remove, or change any using directives, class structure, "
        "method signatures, or any other line. Output the complete file with only that one value changed."
    ),
    subdir="dotnet_sas",
    editable_files=["src/MicroAzureSas/SasHelper.cs"],
    context_files=["tests/MicroAzureSasTests/SasHelperTests.cs"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=120,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    min_predict=8000,   # thinking models exhaust 400-token default in reasoning
)

NODE_CSV_PARSER = Task(
    id="node_csv_parser",
    difficulty=3,
    description=(
        "The parseCSV function in src/csv.js is broken. "
        "It uses a naive comma-split that fails on quoted fields. "
        "Fix it so it correctly parses RFC 4180-style CSV: "
        "(1) fields may be wrapped in double-quotes; "
        "(2) a quoted field may contain commas; "
        "(3) a double-quote inside a quoted field is escaped as two consecutive "
        "double-quotes (\"\"\"); "
        "(4) unquoted fields and empty fields must still work as before."
    ),
    subdir="node_csv_parser",
    editable_files=["src/csv.js"],
    context_files=["tests/csv.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/csv.test.js"],
    test_timeout=30,
    min_predict=8000,   # gemma4:26b, qwen3.5:35b TRUNCATED at ~4800 default
)

PYTHON_LRU_CACHE = Task(
    id="python_lru_cache",
    difficulty=2,
    description=(
        "LRUCache.get() in lru_cache.py is broken: it returns the cached value "
        "but does not promote the accessed node to the MRU position. "
        "This means recently-read keys can be incorrectly evicted before "
        "keys that have not been accessed. "
        "Fix get() so that every successful lookup moves the node to the MRU end "
        "of the list, making it the last candidate for eviction."
    ),
    subdir="python_lru_cache",
    editable_files=["lru_cache.py"],
    context_files=["tests/test_lru_cache.py"],
    test_cmd=["python", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,   # gpt-oss:20b TRUNCATED at ~4800 default
)

PYTHON_MINHEAP = Task(
    id="python_minheap",
    difficulty=3,
    description=(
        "MinHeap._sift_down in minheap.py is missing a check for the right child. "
        "It compares the current node against the left child only — when the right child "
        "is the smallest of the three candidates, it is ignored and the heap property "
        "is violated after pop(). "
        "Add the missing right-child comparison so the smallest of current, left, and right "
        "is always chosen. "
        "Do not change push(), pop(), peek(), __len__(), _sift_up(), or _swap(). "
        "Output the complete file."
    ),
    subdir="python_minheap",
    editable_files=["minheap.py"],
    context_files=["tests/test_minheap.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=12800,  # gpt-oss:20b burns all 2400 default tokens in reasoning — needs extended budget
)

PYTHON_LFU_CACHE = Task(
    id="python_lfu_cache",
    difficulty=3,
    description=(
        "LFUCache in lfu_cache.py has a bug that causes a KeyError during eviction "
        "after certain get/put sequences. "
        "The cache's internal frequency tracking becomes inconsistent under specific access patterns, "
        "causing the next put() that triggers eviction to crash. "
        "Identify the invariant that _promote() fails to maintain and fix it. "
        "Do not change put() or get() directly — the fix belongs in _promote()."
    ),
    subdir="python_lfu_cache",
    editable_files=["lfu_cache.py"],
    context_files=["tests/test_lfu_cache.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=12000,  # gpt-oss:20b TRUNCATED at 6400; raised from 6400
)

PYTHON_LEDGER_BUG = Task(
    id="python_ledger_bug",
    difficulty=4,
    description=(
        "Ledger.transfer() in ledger.py has a bug that corrupts account state when a "
        "transfer fails due to insufficient funds. "
        "Successful transfers work correctly. "
        "When a transfer raises InsufficientFunds, the source account's balance is "
        "correctly left unchanged — but the destination account's balance has already "
        "been modified. "
        "Fix ledger.py so that a failed transfer leaves both accounts in exactly the "
        "state they were in before the call."
    ),
    subdir="python_ledger_bug",
    editable_files=["ledger.py"],
    context_files=["account.py", "tests/test_ledger.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,   # thinking models exhaust 400-token default before emitting BEGIN_FILE
)

NODE_MEMOIZE_BUG = Task(
    id="node_memoize_bug",
    difficulty=3,
    description=(
        "The pricing module's tests are failing with wrong return values. "
        "The pricing logic in src/pricing.js is correct — applyDiscount() and computeTax() "
        "implement their formulas correctly and must not be modified. "
        "The memoize() utility in src/memoize.js is used to cache results for both functions; "
        "it has a bug that causes calls with the same first argument but different subsequent "
        "arguments to return a previously cached result instead of computing a fresh one. "
        "Fix src/memoize.js so all tests pass."
    ),
    subdir="node_memoize_bug",
    editable_files=["src/memoize.js"],
    context_files=["src/pricing.js", "tests/pricing.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/pricing.test.js"],
    test_timeout=30,
    min_predict=8000,   # gpt-oss:20b TRUNCATED at ~4800 default
)

PYTHON_EXPR_EVAL = Task(
    id="python_expr_eval",
    difficulty=4,
    description=(
        "The evaluate() function in expr_eval.py produces incorrect results for "
        "expressions that mix addition/subtraction with multiplication/division. "
        "Standard arithmetic precedence requires multiplication and division to bind "
        "more tightly than addition and subtraction — but the current implementation "
        "inverts this. Parenthesised sub-expressions evaluate correctly. "
        "Fix expr_eval.py so that all tests pass."
    ),
    subdir="python_expr_eval",
    editable_files=["expr_eval.py"],
    context_files=["tests/test_expr_eval.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    num_ctx=32768,       # prompt ~1.1k tokens; thinking models need ~24k generation headroom
    min_predict=24000,  # qwen3.5:35b exhausts 16000 reasoning tokens; raised from 16000
    # NOTE: deepseek-r1:32b loops indefinitely on this task regardless of budget —
    # reasoning spiral ("code is correct. But..."); capability gap, not token budget
)

PYTHON_MULTIFILE_RENAME = Task(
    id="python_multifile_rename",
    difficulty=2,
    description=(
        "The Product dataclass in product.py recently renamed the field price_cents (int, "
        "hundredths of a dollar) to price (float, dollars). "
        "Two dependent modules — inventory.py and reports.py — still use the old "
        "attribute name price_cents and still divide by 100 to convert to dollars. "
        "Fix both files: replace every occurrence of p.price_cents / 100 with p.price "
        "and every occurrence of p.price_cents with p.price. "
        "Output a BEGIN_FILE / END_FILE block for each of the two files."
    ),
    subdir="python_multifile_rename",
    editable_files=["inventory.py", "reports.py"],
    context_files=["product.py", "tests/test_inventory_reports.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    num_ctx=16384,
    min_predict=8000,   # thinking models exhaust 400-token default before emitting BEGIN_FILE
)

PYTHON_DIJKSTRA = Task(
    id="python_dijkstra",
    difficulty=5,
    description=(
        "dijkstra() in dijkstra.py returns incorrect shortest distances and predecessor "
        "maps for certain graph topologies, causing shortest_path() to reconstruct wrong routes. "
        "Fix dijkstra() so all tests pass. Do not modify shortest_path()."
    ),
    subdir="python_dijkstra",
    editable_files=["dijkstra.py"],
    context_files=["tests/test_dijkstra.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=16000,  # gpt-oss:20b TRUNCATED at ~13200 tokens; L5 task needs max budget for thinking models
)

PYTHON_HASHMAP = Task(
    id="python_hashmap",
    difficulty=5,
    description=(
        "HashMap in hashmap.py returns wrong results after certain sequences of "
        "put() and delete() calls. Fix it so all tests pass."
    ),
    subdir="python_hashmap",
    editable_files=["hashmap.py"],
    context_files=["tests/test_hashmap.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=16000,  # gpt-oss:20b TRUNCATED at 8192; raised from 8192
)

NODE_PARATROOPER = Task(
    id="node_paratrooper",
    difficulty=6,
    description=(
        "Implement the Game class in src/game.js — a headless backend for the 1982 arcade game "
        "Paratrooper. The file contains a full specification in comments. "
        "Key rules: a 320×200 coordinate space; turret fixed at (160,185) with angle 0=left/90=up/180=right; "
        "helicopters fly across dropping paratroopers that descend under chutes; shooting a chute "
        "converts the paratrooper to freefall (kills landed troops on impact); shooting the body kills "
        "it outright; jets drop bombs that end the game if they hit the turret; 4 landed troops on "
        "either side ends the game; every shot costs 1 point. "
        "Implement game.input(action), game.tick(), game.getState(), game.isOver(), game.getResult(). "
        "Do not modify tests/game.test.js or package.json."
    ),
    subdir="node_paratrooper",
    editable_files=["src/game.js"],
    context_files=["tests/game.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/game.test.js"],
    test_timeout=60,
    num_ctx=32768,       # measured prompt ≈5.4k tokens; 32k gives ~27k generation budget
    min_predict=24000,   # thinking models need ~15-20k reasoning + ~4k code
    thinking_budget=20000,  # desired cap but NOT honored by current llama-server/GGUF — kept for future builds
    model_timeout=1800,  # complex generation; allow 30 min
)

# ── Paratrooper stepped tasks (L6 split into 4 focused steps) ─────────────────

NODE_PARA_CORE = Task(
    id="node_para_core",
    difficulty=3,
    description=(
        "STEP 1 of 4 — Paratrooper game core structure. "
        "Implement the Game class constructor, input(), tick() (tick counter only), "
        "isOver(), getResult(), and getState() in src/game.js. "
        "DEFAULTS and mulberry32 RNG are already provided. "
        "State fields: tickCount, score, landedLeft, landedRight, over, outcome, turret, "
        "helicopters[], jets[], paratroopers[], bombs[], projectiles[]. "
        "getState() must return shallow copies of arrays. "
        "tick() for this step: guard on over, increment tickCount, reset _pendingInput='none'. "
        "Do not modify tests/game.test.js or package.json."
    ),
    subdir="node_para_core",
    editable_files=["src/game.js"],
    context_files=["tests/game.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/game.test.js"],
    test_timeout=30,
    min_predict=4000,
)

NODE_PARA_TURRET = Task(
    id="node_para_turret",
    difficulty=4,
    description=(
        "STEP 2 of 4 — Paratrooper turret controls and projectile physics. "
        "The constructor, tick(), isOver(), getResult(), and getState() are already implemented. "
        "Implement _processInput() and _updateProjectiles() in src/game.js. "
        "_processInput(): rotate_left decreases angleDeg (clamp 0), rotate_right increases (clamp 180), "
        "fire deducts scoreShotCost and creates a projectile — "
        "rad=(180-angleDeg)*PI/180, dx=cos(rad)*speed, dy=-sin(rad)*speed, projectile starts at turret position. "
        "_updateProjectiles(): move each live projectile by dx/dy; mark alive=false if out of bounds; filter dead. "
        "Do not modify any other method, tests/game.test.js, or package.json."
    ),
    subdir="node_para_turret",
    editable_files=["src/game.js"],
    context_files=["tests/game.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/game.test.js"],
    test_timeout=30,
    min_predict=6000,
)

NODE_PARA_ENTITIES = Task(
    id="node_para_entities",
    difficulty=5,
    description=(
        "STEP 3 of 4 — Paratrooper helicopter and paratrooper entities. "
        "Steps 1-2 are already implemented. Implement four methods in src/game.js: "
        "_spawnHelicopters(): spawn when tickCount>=_nextHelicopterTick; advance interval; "
        "choose side via RNG (<0.5=left); random y in [helicopterMinY,helicopterMaxY]; "
        "push {id,x,y,direction,speed,state:'active',_nextDropTick}. "
        "_updateHelicopters(): move by direction*speed; drop paratrooper at _nextDropTick "
        "(paratrooper: {id,x,y,state:'chute',alive:true}); set state='exiting' when off-screen; filter. "
        "_updateParatroopers(): chute descends at paratrooperDescentRate; freefall at paratrooperFreefallRate; "
        "on landing (y>=groundY): chute→'landed' (record side, increment landedLeft/Right); "
        "freefall→kill overlapping landed paratroopers (|dx|<=paratrooperRadius*2), decrement counter, "
        "then set p.state='dead'. "
        "_checkLoseConditions(): landedLeft>=overrunThreshold→over+outcome='overrun_left'; same for right. "
        "Do not modify any other method, tests/game.test.js, or package.json."
    ),
    subdir="node_para_entities",
    editable_files=["src/game.js"],
    context_files=["tests/game.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/game.test.js"],
    test_timeout=30,
    min_predict=10000,
)

NODE_PARA_COMBAT = Task(
    id="node_para_combat",
    difficulty=6,
    description=(
        "STEP 4 of 4 — Paratrooper jets, bombs, and collision detection. "
        "Steps 1-3 are already implemented. Implement four methods in src/game.js: "
        "_spawnJets(): same pattern as _spawnHelicopters using jetSpawnInterval/_nextJetTick, "
        "jetRadius, jetSpeed; entity has _nextBombTick=tickCount+jetBombInterval. "
        "_updateJets(): same pattern as _updateHelicopters but drops bombs: "
        "{id,x:j.x,y:j.y,state:'falling',alive:true}; uses jetBombInterval and jetRadius for exit. "
        "_updateBombs(): b.y+=bombFallRate per falling bomb; b.state='gone' if y>height; filter gone. "
        "_checkCollisions(): for each live projectile check vs helicopters (state='active'), "
        "jets (state='active'), bombs (state='falling'), and paratroopers (state='chute'/'freefall'). "
        "Chute hit: chuteY=p.y-paratrooperRadius-chuteRadius/2, dist<chuteRadius+projectileRadius → freefall. "
        "Body hit: dist<paratrooperRadius+projectileRadius → dead+scoreParatrooper. "
        "After loop: filter projectiles/helicopters/jets. "
        "Then bombs vs turret: dist<bombRadius+turretRadius → bomb destroyed, turret.alive=false, "
        "over=true, outcome='bomb_hit'. "
        "Do not modify any other method, tests/game.test.js, or package.json."
    ),
    subdir="node_para_combat",
    editable_files=["src/game.js"],
    context_files=["tests/game.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/game.test.js"],
    test_timeout=30,
    num_ctx=16384,   # 400-line stub + 40 tests + description ≈ 9k tokens — exceeds 8192 default
    min_predict=12000,
)

_CONTEXT_PERF_DESC = (
    "An incident archive is provided as context. "
    "Each report has an incident ID, date, severity, engineer, system, resolution code, and notes. "
    "Find the resolution code for incident INCIDENT-5000 and write it — and nothing else — to answer.txt."
)

CONTEXT_8K = Task(
    id="context_8k",
    difficulty=1,
    description=_CONTEXT_PERF_DESC + " Archive: ~100 reports (~5.5k tokens). num_ctx=8192.",
    subdir="context_8k",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=8192,
    min_predict=20,
)

CONTEXT_16K = Task(
    id="context_16k",
    difficulty=1,
    description=_CONTEXT_PERF_DESC + " Archive: ~200 reports (~11k tokens). num_ctx=16384.",
    subdir="context_16k",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=16384,
    min_predict=20,
)

CONTEXT_32K = Task(
    id="context_32k",
    difficulty=1,
    description=_CONTEXT_PERF_DESC + " Archive: ~400 reports (~22k tokens). num_ctx=32768.",
    subdir="context_32k",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=32768,
    min_predict=20,
    wall_time_budget_s=120,  # fast models <30s; >120s indicates KV pressure
)

CONTEXT_64K = Task(
    id="context_64k",
    difficulty=1,
    description=_CONTEXT_PERF_DESC + " Archive: ~800 reports (~44k tokens). num_ctx=65536.",
    subdir="context_64k",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=65536,
    min_predict=20,
    wall_time_budget_s=300,  # fast models <60s; >300s indicates KV pressure (same threshold as 128k)
)

_MULTIHOP_DESC = (
    "An incident archive (~400 reports, ~30k tokens) is provided as context. "
    "Each report has an incident ID, date, severity, engineer, system, resolution code, and notes. "
    "Engineer K. Vasquez appears in exactly two incidents in this archive. "
    "Write the resolution code of the OTHER incident handled by K. Vasquez — and nothing else — to answer.txt."
)

MULTIHOP_FORWARD = Task(
    id="multihop_forward",
    difficulty=3,
    description=(
        _MULTIHOP_DESC +
        " The named anchor incident is INCIDENT-2000 (engineer K. Vasquez, located ~20% into the archive)."
        " The other K. Vasquez incident is located ~75% into the archive."
    ),
    subdir="multihop_forward",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=32768,
    min_predict=8192,  # thinking models burn tokens scanning for the cross-reference
)

MULTIHOP_REVERSE = Task(
    id="multihop_reverse",
    difficulty=3,
    description=(
        _MULTIHOP_DESC +
        " The named anchor incident is INCIDENT-3000 (engineer K. Vasquez, located ~75% into the archive)."
        " The other K. Vasquez incident is located ~20% into the archive — before the anchor."
    ),
    subdir="multihop_reverse",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=32768,
    min_predict=12000,  # gemma4:26b TRUNCATED at 8192; raised from 8192
)

DISTRACTOR_NOTES = Task(
    id="distractor_notes",
    difficulty=2,
    description=(
        "An incident archive (~400 reports, ~30k tokens) is provided as context. "
        "Each report has an incident ID, date, severity, engineer, system, resolution code, and notes. "
        "Find the resolution code for incident INCIDENT-5000 and write it — and nothing else — to answer.txt."
    ),
    subdir="distractor_notes",
    editable_files=["answer.txt"],
    context_files=["documents/incident_archive.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=32768,
    min_predict=20,
)

PYTHON_TOKENIZER = Task(
    id="python_tokenizer",
    difficulty=4,
    description=(
        "The tokenizer has a bug: after processing an escape sequence inside a string, "
        "it transitions back to the wrong state instead of remaining inside the string. "
        "This causes characters following any escape sequence to be tokenized as WORD or UNKNOWN "
        "tokens outside the string rather than being included in the STRING token. "
        "Fix tokenizer.py so all tests pass."
    ),
    subdir="python_tokenizer",
    editable_files=["tokenizer.py"],
    context_files=["tests/test_tokenizer.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=12000,  # gpt-oss:20b TRUNCATED at ~5250; raised from 6400 for thinking models
)

_CODE_ARCHIVE_DESC = (
    "A Python source archive is provided as context. "
    "It contains concatenated Python standard library modules. "
    "One module defines a constant named BENCHMARK_SENTINEL_VALUE. "
    "Find its value and write it — and nothing else — to answer.txt."
)

CONTEXT_128K = Task(
    id="context_128k",
    difficulty=1,
    description=_CODE_ARCHIVE_DESC + " Archive: ~440 KB (~110k tokens). num_ctx=131072.",
    subdir="context_128k",
    editable_files=["answer.txt"],
    context_files=["documents/code_archive.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=131072,
    min_predict=4096,   # thinking models burn tokens before outputting at large context sizes
    model_timeout=3600,  # prompt eval at 128k tokens can take 20-30 min on RAM-bound models
    wall_time_budget_s=300,  # >300s = PASS_BUT_SLOW (qwen3-coder:30b KV spills to RAM at ~3.8 tok/s)
)

CONTEXT_256K = Task(
    id="context_256k",
    difficulty=1,
    description=_CODE_ARCHIVE_DESC + " Archive: ~880 KB (~220k tokens). num_ctx=262144.",
    subdir="context_256k",
    editable_files=["answer.txt"],
    context_files=["documents/code_archive.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=262144,
    min_predict=4096,   # thinking models burn tokens before outputting at large context sizes
    model_timeout=7200,  # prompt eval at 256k tokens can take 60+ min on RAM-bound models
    min_vram_gb=48,     # MoE models with CPU expert offload time out (>2h pp at 220k tokens);
                        # raise to 48 until a fully GPU-resident 256k model is available
)

CSV_NORDIC_PROPERTY = Task(
    id="csv_nordic_property",
    difficulty=3,
    description=(
        "Implement solution.py to process a Norwegian residential property dataset "
        "(data.csv — 5 000 rows × 103 columns, Nordic semicolon-separated CSV, UTF-8). "
        "The script must: "
        "(1) answer 10 data questions and write them to answers.txt, one per line; "
        "(2) select the bottom-25%% and top-25%% of regions by 2023 total purchase sum and "
        "write output.csv (Nordic format) containing only the 1992 and 2022 year-columns "
        "(lowest and highest national totals), sorted ascending by 2023 total. "
        "See the docstrings in solution.py and the tests in test_solution.py for exact "
        "specifications. data.csv is present in the working directory but not shown in full — "
        "use data_sample.csv (title row + header + 5 data rows) to understand the format."
    ),
    subdir="csv_nordic_property",
    editable_files=["solution.py"],
    context_files=["data_sample.csv", "test_solution.py"],
    test_cmd=["python3", "-m", "pytest", "test_solution.py", "-v", "--tb=short"],
    test_timeout=120,
    num_ctx=32768,      # prompt ~6400 tokens; min_predict=20000 needs 26400 total — exceeds old 16384
    min_predict=20000,  # qwen3.5:35b exhausts 12000 reasoning tokens; raised from 12000
    model_timeout=600,  # cold-start + ~12000 token generation exceeds run.sh's 300s default
)

NODE_DEBOUNCE = Task(
    id="node_debounce",
    difficulty=3,
    description=(
        "The debounce() function in src/debounce.js is broken. "
        "It is supposed to delay invoking fn until after delay milliseconds have elapsed "
        "since the last call — rapid successive calls should coalesce into one. "
        "The current implementation does not do this. "
        "Fix src/debounce.js so all tests pass."
    ),
    subdir="node_debounce",
    editable_files=["src/debounce.js"],
    context_files=["tests/debounce.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/debounce.test.js"],
    test_timeout=30,
    min_predict=8000,   # thinking models exhaust 400-token default in reasoning
)

PYTHON_MERGE_INTERVALS = Task(
    id="python_merge_intervals",
    difficulty=4,
    description=(
        "merge_intervals() in merge_intervals.py takes a list of [start, end] integer "
        "intervals and should return a minimal sorted list of non-overlapping merged intervals. "
        "It returns wrong results for certain inputs. "
        "Fix merge_intervals.py so all tests pass."
    ),
    subdir="python_merge_intervals",
    editable_files=["merge_intervals.py"],
    context_files=["tests/test_merge_intervals.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,   # thinking models exhaust 400-token default in reasoning
)

AWK_CSV_STATS = Task(
    id="awk_csv_stats",
    difficulty=3,
    description=(
        "stats.awk reads sales.csv and should print per-region total sales to stdout, "
        "one line per region in the format 'region: total' (two decimal places, "
        "e.g. 'east: 330.25'). "
        "The output is incorrect. Fix stats.awk so all tests pass."
    ),
    subdir="awk_csv_stats",
    editable_files=["stats.awk"],
    context_files=["sales.csv", "tests/test_stats.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,   # thinking models exhaust 400-token default in reasoning
)

JAVA_WORD_FREQ = Task(
    id="java_word_freq",
    difficulty=3,
    description=(
        "WordFreq.topK(int k) in WordFreq.java should return the k most frequent words "
        "in descending order of frequency. "
        "It returns the wrong words. Fix WordFreq.java so all tests pass."
    ),
    subdir="java_word_freq",
    editable_files=["WordFreq.java"],
    context_files=["WordFreqTest.java"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,   # thinking models exhaust 400-token default in reasoning
)

PYTHON_CONFIG_LOADER = Task(
    id="python_config_loader",
    difficulty=2,
    description=(
        "load_config() in config.py reads APP_HOST, APP_PORT, APP_DEBUG, APP_MAX_CONN, and APP_NAME "
        "from environment variables with typed defaults. It has two bugs: "
        "(1) string values are not stripped of leading/trailing whitespace before use or conversion, "
        "so APP_PORT='  9000  ' causes a ValueError in int(); "
        "(2) an environment variable explicitly set to an empty string is not treated as absent — "
        "the caller's default is ignored and the empty string is used instead. "
        "Fix config.py so all tests pass."
    ),
    subdir="python_config_loader",
    editable_files=["config.py"],
    context_files=["tests/test_config_loader.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,
)

BASH_PREFLIGHT = Task(
    id="bash_preflight",
    difficulty=2,
    description=(
        "preflight.sh checks that required commands (git, python3, curl) are on PATH "
        "and that required environment variables (DATABASE_URL, APP_SECRET) are set and non-empty. "
        "It has two bugs: "
        "(1) it always prints 'OK' even when checks fail; "
        "(2) it always exits 0 regardless of whether any checks failed. "
        "Fix preflight.sh so it prints 'OK' and exits 0 only when all checks pass, "
        "and exits 1 with MISSING_VAR / MISSING_CMD messages to stderr when any check fails."
    ),
    subdir="bash_preflight",
    editable_files=["preflight.sh"],
    context_files=["tests/test_preflight.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=30,
    min_predict=8000,
)

NODE_EXPRESS_VALIDATION = Task(
    id="node_express_validation",
    difficulty=3,
    description=(
        "The POST /items route in src/router.js has four bugs: "
        "(1) returns HTTP 200 instead of 201 on success; "
        "(2) does not validate that price is a number (accepts strings like 'free'); "
        "(3) does not validate that price is positive (accepts zero and negative values); "
        "(4) does not reject whitespace-only names (accepts '   ' as a valid name). "
        "The stored item's name should be the trimmed value. "
        "Fix src/router.js so all tests pass. Do not modify src/app.js, tests/router.test.js, or package.json."
    ),
    subdir="node_express_validation",
    editable_files=["src/router.js"],
    context_files=["src/app.js", "tests/router.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/router.test.js"],
    test_timeout=30,
    setup_cmd=["npm", "install", "--prefer-offline"],
    setup_timeout=120,
    min_predict=8000,
)

PYTHON_FASTAPI_ENDPOINT = Task(
    id="python_fastapi_endpoint",
    difficulty=3,
    description=(
        "The products API in products.py has three bugs: "
        "(1) POST /products returns HTTP 200 instead of 201 (missing status_code=201 on the decorator); "
        "(2) GET /products/{product_id} returns None for missing IDs causing a 500 — it should raise HTTPException(404); "
        "(3) POST /products accepts zero, negative, and whitespace-only names — "
        "price must be > 0 and name must be non-blank after stripping whitespace. "
        "Use Pydantic field constraints / validators for price and name. "
        "Fix products.py so all tests pass."
    ),
    subdir="python_fastapi_endpoint",
    editable_files=["products.py"],
    context_files=["tests/test_products.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short", "-W", "ignore::DeprecationWarning"],
    test_timeout=30,
    setup_cmd=["python3", "-m", "pip", "install", "-q", "fastapi", "httpx"],
    setup_timeout=120,
    min_predict=8000,
)

# Game-dev tasks: Unity-client C# (compiled against a minimal UnityEngine shim, with
# Unity's netstandard2.1 + C# 9 constraints) and Node.js authoritative-server logic.
UNITY_CONSTRAINTS = (
    " The project follows Unity's scripting constraints: it targets netstandard2.1 with "
    "LangVersion 9.0, so C# 10+ features (file-scoped namespaces, global usings, record structs, "
    "'required' members, collection expressions) do not compile. The only UnityEngine API that "
    "exists is what shim/UnityShim/UnityEngine.cs defines."
)
UNITY_CONTEXT = ["shim/UnityShim/UnityEngine.cs", "src/GameClient/GameClient.csproj"]

CS_COORD_CONVERT = Task(
    id="cs_coord_convert",
    difficulty=2,
    description=(
        "ThreeToUnity in src/GameClient/CoordConvert.cs converts state from a Node.js game server "
        "that uses Three.js conventions (right-handed, Y-up, centimeters, radians, quaternions as "
        "[x, y, z, w]) into Unity conventions (left-handed, Y-up, meters, degrees). The conversion "
        "mirrors the Z axis. It has several bugs. Required behavior: "
        "(1) Position and Velocity negate Z and convert centimeters to meters; "
        "(2) Rotation returns the mirrored quaternion for the same physical rotation, normalized "
        "(server quaternions may not be unit length); "
        "(3) YawDegrees converts a Three.js rotation.y angle to the equivalent Unity Y rotation in "
        "degrees, always in the range [0, 360); "
        "(4) PositionToServer is the exact inverse of Position; "
        "(5) null arrays, arrays of the wrong length, and NaN or infinite values throw an "
        "ArgumentException (or subclass)." + UNITY_CONSTRAINTS
    ),
    subdir="cs_coord_convert",
    editable_files=["src/GameClient/CoordConvert.cs"],
    context_files=["tests/GameClientTests/CoordConvertTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,      # ~6k-token prompt (shim included) + 12k thinking budget
    min_predict=12000,  # 8000 truncated thinking models mid-reasoning (quest:35b, 2026-10-08)
    test_weights={"Rotation_": 2.0, "RejectsMalformedInput": 0.5},
)

CS_COORD_BAM = Task(
    id="cs_coord_bam",
    difficulty=3,
    description=(
        "EngineCoords in src/GameClient/EngineCoords.cs was ported from a Three.js client and still uses "
        "Three.js conventions; make it correct for Unity. Engine: x east, y north, z up (altitude), 256 "
        "units per meter, integers; headings are BAM, 0..65535 per full turn, 0 = east, counter-clockwise "
        "toward north. Unity: x east, y up, z north, left-handed, and Quaternion.Euler(0, yaw, 0) turns "
        "Vector3.forward clockwise (seen from above) by yaw degrees. Required behavior: "
        "(1) Position(x, y, altitude) returns meters as (x, altitude, y) / 256, keeping fractions; "
        "(2) ToUnits(meters) converts back exactly like the server's JavaScript Math.round(meters * 256) "
        "(halves round toward positive infinity, so 2.5 -> 3 and -2.5 -> -2), and throws an "
        "ArgumentException (or subclass) for NaN or infinity; "
        "(3) YawDegrees(bam) is the Unity yaw that faces the heading, in [0, 360); Rotation(bam) = "
        "Quaternion.Euler(0, YawDegrees(bam), 0), so Rotation(bam) * Vector3.forward equals Forward(bam); "
        "(4) Forward(bam) is the unit vector of the heading in Unity space; "
        "(5) YawDegrees and Forward throw ArgumentOutOfRangeException for bam outside 0..65535; "
        "(6) HeadingFromYaw(yaw) is the inverse of YawDegrees for any finite yaw (including negative or "
        "above 360), rounding half a BAM up like Math.round, wrapped into 0..65535." + UNITY_CONSTRAINTS
    ),
    subdir="cs_coord_bam",
    editable_files=["src/GameClient/EngineCoords.cs"],
    context_files=["tests/GameClientTests/EngineCoordsTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,      # ~6k-token prompt (shim included) + 12k thinking budget
    min_predict=12000,  # 8000 truncated thinking models mid-reasoning (quest:35b, 2026-10-08)
    test_weights={"RotationTurnsUnityForward": 2.0, "MovingAlongForward": 2.0, "_Rejects": 0.5},
)

CS_PORT_MOVEMENT = Task(
    id="cs_port_movement",
    difficulty=3,
    description=(
        "Port boombrawl's movement integrator to C#: implement WorldToCell and StepEntity in "
        "src/GameClient/Movement.cs as an exact port of the read-only js/movement.mjs, including the "
        "constants and helpers it imports from js/const.mjs and js/fixedmath.mjs. The game server runs the "
        "JavaScript every tick and the Unity client's prediction runs this port, so every result must be "
        "identical to the JavaScript for every input: integer math only, the same clamps, and the same "
        "floor division (JavaScript Math.floor, also for negative values). The tests replay thousands of "
        "steps recorded from the JavaScript on a real captured arena." + UNITY_CONSTRAINTS
    ),
    subdir="cs_port_movement",
    editable_files=["src/GameClient/Movement.cs"],
    context_files=[
        "js/movement.mjs",
        "js/const.mjs",
        "js/fixedmath.mjs",
        "tests/GameClientTests/MovementPortTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"CornerAssistThreshold": 3.0, "RandomWalks": 2.0},
)

CS_PORT_HEIGHTMAP = Task(
    id="cs_port_heightmap",
    difficulty=5,
    description=(
        "Port CarrierDominion's island terrain to C#: implement SkirtRadius and IslandHeightAt in "
        "src/GameClient/Heightmap.cs as an exact port of skirtRadius / islandHeightAt in the read-only "
        "js/engine/heightmap.js, including everything they use from js/shared/noise.js (value noise, "
        "fBm, the lattice hash), js/shared/fixed.js (floorDiv, mulDiv, isqrt) and js/shared/prng.js "
        "(mul32). The server collides with this terrain and the Unity client builds meshes from it, so "
        "every height must equal the JavaScript's exactly: integer math only (JavaScript numbers are exact "
        "below 2^53 here, so C# long covers them), the same floor divisions, and the same 32-bit "
        "behaviour of ^ and >>>. Island (read-only src/GameClient/Island.cs) has int fields, as on the "
        "wire. The tests compare against ~14,000 heights sampled from the JavaScript on real captured "
        "islands." + UNITY_CONSTRAINTS
    ),
    subdir="cs_port_heightmap",
    editable_files=["src/GameClient/Heightmap.cs"],
    context_files=[
        "js/engine/heightmap.js",
        "js/shared/noise.js",
        "js/shared/fixed.js",
        "js/shared/prng.js",
        "src/GameClient/Island.cs",
        "tests/GameClientTests/HeightmapPortTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,      # ~9k-token prompt (four real JS files) + 12k thinking budget
    min_predict=12000,
    test_weights={"CapturedIslands": 3.0, "SeedNearIntMax": 1.0},
)

CS_PORT_WEBAUDIO = Task(
    id="cs_port_webaudio",
    difficulty=2,
    description=(
        "Port boombrawl's browser sound effects (read-only js/sound.js, Web Audio) to an offline C# "
        "renderer: implement src/GameClient/Synth.cs (types in the read-only src/GameClient/SynthTypes.cs). "
        "(1) Effects: every effect in sound.js (tick, go, boom, death, shrink, win) as Layer arrays with the "
        "same frequencies, durations, volumes, waveforms, slides and start offsets, using sound.js's defaults; "
        "(2) ExponentialRamp(from, to, t, dur) must follow Web Audio's exponentialRampToValueAtTime exactly and "
        "hold the end value after dur; "
        "(3) Lowpass(cutoffHz, q, sampleRate) returns the a0-normalised biquad coefficients of Web Audio's "
        "BiquadFilterNode type 'lowpass' exactly as the Web Audio specification defines them (note how that "
        "node interprets Q); "
        "(4) Render(layers, seed) mixes the layers into a 48 kHz buffer as the browser plays them: tones decay "
        "from their volume to 0.001 over dur and stop 0.02 s later, pitch slides ramp exponentially to "
        "max(20, slideTo); noise bursts last dur and pass through the lowpass (default Q) whose cutoff ramps "
        "from 2*freq to max(40, freq/4); the buffer is as long as the latest layer; same seed, same output." + UNITY_CONSTRAINTS
    ),
    subdir="cs_port_webaudio",
    editable_files=["src/GameClient/Synth.cs"],
    context_files=[
        "js/sound.js",
        "src/GameClient/SynthTypes.cs",
        "tests/GameClientTests/SynthPortTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"Lowpass_Coefficients": 2.0, "BoostsTheCutoff": 3.0, "Effects_MatchSoundJs": 2.0},
)

CS_TICK_INTERP = Task(
    id="cs_tick_interp",
    difficulty=5,
    description=(
        "Implement TickInterpolator in src/GameClient/TickInterpolator.cs (types in the read-only "
        "src/GameClient/TickTypes.cs): Unity-side smoothing between CarrierDominion server views that "
        "interpolates on the server's tick, not on arrival time, because at time compression the server sends "
        "its ticks in bursts (x16: sixteen views every 50 ms). Required behavior: "
        "(1) Push(view, arrivalSeconds) ignores a view whose tick is not greater than Latest's; keeps at most "
        "Capacity views (dropping the oldest); then measures Rate: take the oldest buffered view that arrived "
        "within 1 s of the newest arrival, and if that span is at least 0.2 s, Rate = tick difference / span; "
        "(2) SetNominalRate sets Rate only while no rate has been set or measured yet; "
        "(3) Advance(dt), once per frame, does nothing when empty; otherwise target = Latest.tick - Rate * "
        "DelaySeconds, render = (previous RenderTick, or target on the first call) + Rate * dt, then render += "
        "(target - render) * (1 - e^(-5 dt)), clamped to [oldest buffered tick, Latest.tick]; RenderTick is 0 "
        "before the first Advance; "
        "(4) Sample(tick) returns null when empty, the oldest view if tick is before it, Latest if tick is at or "
        "after it, else the bracketing pair (older.tick <= tick < newer.tick) interpolated with t = (tick - "
        "older.tick) / (newer.tick - older.tick): the result's View is the newer view and contains exactly its "
        "carriers and units; positions lerp from the older view's pose, headings turn via ShortTurn; a mover "
        "absent from the older view keeps its newer pose; "
        "(5) ShortTurn(from, to) is the BAM difference (65536 per turn) the short way round, in -32768..32767." + UNITY_CONSTRAINTS
    ),
    subdir="cs_tick_interp",
    editable_files=["src/GameClient/TickInterpolator.cs"],
    context_files=[
        "src/GameClient/TickTypes.cs",
        "tests/GameClientTests/TickInterpolatorTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"CapturedRun": 3.0, "BurstyServer": 2.0, "Rate_IsMeasured": 2.0},
)

CS_WS_ABORT_RECONNECT = Task(
    id="cs_ws_abort_reconnect",
    difficulty=2,
    description=(
        "Bug report from a Unity client's network layer: simulating a network drop by calling Abort() on the "
        "socket (as a phone suspend or Wi-Fi loss does) never produces a reconnect - the connection just goes "
        "silent. Fix ConnectionLoop in src/GameClient/ConnectionLoop.cs (the socket abstraction is the "
        "read-only src/GameClient/IMessageSocket.cs; read its documentation). Required behavior of RunAsync: "
        "(1) connect, then deliver every received message to onMessage in order; "
        "(2) ANY loss of the connection - the server closing cleanly (ReceiveAsync returns null, reason "
        "\"closed by server\"), a socket error (reason = the exception's Message), a failed connect, or the "
        "socket being aborted - calls onClosed exactly once with the reason and then requestReconnect "
        "exactly once; "
        "(3) a client shutdown - the CancellationToken passed to RunAsync is cancelled - ends RunAsync quietly "
        "without calling onClosed or requestReconnect, whatever exception the socket throws while shutting "
        "down." + UNITY_CONSTRAINTS
    ),
    subdir="cs_ws_abort_reconnect",
    editable_files=["src/GameClient/ConnectionLoop.cs"],
    context_files=[
        "src/GameClient/IMessageSocket.cs",
        "tests/GameClientTests/ConnectionLoopTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"AbortedSocket": 3.0, "ShutdownWhileTheSocketFails": 2.0},
)

CS_RECONNECT_POLICY = Task(
    id="cs_reconnect_policy",
    difficulty=2,
    description=(
        "Implement the reconnect policy and seat URL handling of a Unity game client in "
        "src/GameClient/Reconnect.cs, matching the browser clients. ReconnectPolicy: NextDelay() returns "
        "the seconds to wait before the next attempt - 1 the first time, then each delay is the previous "
        "one times 1.7 rounded to 3 decimals, capped at 5 (1, 1.7, 2.89, 4.913, 5, 5, ...); OnConnected() "
        "resets it so the next delay is 1 again; TryBeginConnect() returns false while a connect is already "
        "in progress (until EndConnect()), so attempts never overlap. SeatUrl.WithToken(url, token): the seat "
        "token rides the socket URL as the query parameter token, escaped so any token text round-trips "
        "exactly; keep scheme, host, port, path and every other query parameter, replace an existing token "
        "parameter, and return url unchanged when token is null or empty (the server reads the query with Node's "
        "URLSearchParams, so '+' means a space). SeatUrl.ForLog(url): the URL with "
        "its query and fragment removed - the token must never reach a log." + UNITY_CONSTRAINTS
    ),
    subdir="cs_reconnect_policy",
    editable_files=["src/GameClient/Reconnect.cs"],
    context_files=[
        "tests/GameClientTests/ReconnectTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"EscapesTheToken": 2.0, "ForLog": 2.0},
)

CS_WS_CLIENT = Task(
    id="cs_ws_client",
    difficulty=4,
    description=(
        "Implement WebSocketConnection in src/GameClient/WebSocketConnection.cs: a minimal RFC 6455 "
        "WebSocket client for a Unity game, on a TcpClient with blocking reads (SslStream for wss://), "
        "because the Unity Linux player's ClientWebSocket stalls reads while a write is in flight. One "
        "thread calls ReadMessage while others call SendText. Required: the opening handshake (GET with "
        "path and query, Host with the port when it is not the default, a fresh random 16-byte "
        "Sec-WebSocket-Key per connection, version 13), checking the status is 101 and that "
        "Sec-WebSocket-Accept is base64(SHA1(key + \"258EAFA5-E914-47DA-95CA-C5AB0DC85B11\")), else "
        "IOException; client frames final, masked with a fresh random 4-byte key, using the 7-bit, 16-bit "
        "and 64-bit length forms; frames from different threads must never interleave; ReadMessage "
        "joins fragmented messages, answers a ping with a pong carrying the same payload (also between "
        "fragments), ignores pongs, throws IOException when a message exceeds maxMessageBytes or the "
        "connection drops, and on a close frame echoes the close and returns null with closeReason "
        "\"<code> <reason>\" trimmed (\"1005\" without a code); Abort() drops the socket so a blocked "
        "reader returns." + UNITY_CONSTRAINTS
    ),
    subdir="cs_ws_client",
    editable_files=["src/GameClient/WebSocketConnection.cs"],
    context_files=[
        "tests/GameClientTests/WebSocketConnectionTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=240,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=12000,
    test_weights={"Handshake_": 2.0, "FirstFrame": 2.0, "JoinsFragments": 2.0, "ConcurrentSends": 2.0},
)

CS_PRIMITIVE_COMPOSE = Task(
    id="cs_primitive_compose",
    difficulty=5,
    description=(
        "Port ship parts built from three.js primitives (js/parts.js, real code from the browser client) "
        "to Unity transforms in src/GameClient/PartPort.cs. Each method builds its part under the model's "
        "root transform and returns the transform that carries the part's mesh: the Primitives mesh named "
        "in the comment (src/GameClient/Primitives.cs, read-only), used unchanged. Add holder GameObjects "
        "in between where one transform is not enough. Every vertex of the primitive must land exactly "
        "where the browser draws it, mirrored into Unity's axes: a three.js model-space point (x, y, z) "
        "is (x, y, -z) in Unity model space. Unity's Transform applies scale, then rotation, then "
        "position; three.js geometry.rotateX/Y/Z and geometry.scale transform the vertices themselves, "
        "in call order, before the mesh's own scale, rotation and position." + UNITY_CONSTRAINTS
    ),
    subdir="cs_primitive_compose",
    editable_files=["src/GameClient/PartPort.cs"],
    context_files=[
        "js/parts.js",
        "src/GameClient/Primitives.cs",
        "tests/GameClientTests/PartPortTests.cs",
    ] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=12000,
    test_weights={"mantaDelta": 2.0, "turretRail": 2.0, "carrierBow": 2.0},
)

CS_INPUT_LAST_PRESSED = Task(
    id="cs_input_last_pressed",
    difficulty=2,
    description=(
        "The Unity client's keyboard handling in src/GameClient/DirectionInput.cs (old Input Manager: "
        "Input.GetKey/GetKeyDown/GetKeyUp, polled in Update() once per frame) must behave like the browser "
        "client's js/input.js (real code), and it does not. Make it match: the direction keys (WASD and "
        "arrows) follow last-pressed-wins, releasing a key falls back to the most recently pressed key "
        "that is still held, onDir is called only when the direction changes, Space or E calls onBomb and "
        "R calls onTrigger once per press, and losing window focus (OnApplicationFocus(false), like the "
        "browser's blur) releases every held key and stops. Keys that were down when focus was lost do "
        "not count as held again until they are pressed again." + UNITY_CONSTRAINTS
    ),
    subdir="cs_input_last_pressed",
    editable_files=["src/GameClient/DirectionInput.cs"],
    context_files=["js/input.js", "tests/GameClientTests/DirectionInputTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"LastPressedWins": 2.0, "FallsBack": 2.0, "LosingFocus_ReleasesEverything": 2.0},
)

CS_FIXED_TIMESTEP = Task(
    id="cs_fixed_timestep",
    difficulty=2,
    description=(
        "The browser client (js/main-loop.js, real code) runs the input/prediction tick with setInterval at 20 Hz, "
        "independent of the render loop. The Unity port has only Update(), which calls TickDriver.Frame("
        "Time.unscaledDeltaTime) in src/GameClient/TickDriver.cs, and the current code makes the tick rate depend on "
        "the frame rate. Fix TickDriver so that: every whole TickSeconds of real time runs one tick, whatever the "
        "frame rate (a long frame runs several, and the leftover time carries over without drifting, even over an "
        "hour at 144 fps); at most MaxTicksPerFrame run in one Frame, and after a capped frame the rest of that "
        "backlog is dropped, not caught up later; Alpha is the fraction of the next tick that has elapsed (0 to "
        "below 1), for drawing between the last two predicted positions; zero, negative, NaN or infinite deltas "
        "are ignored; while paused (Pause(true) from OnApplicationPause/Focus) no time accumulates, and the first "
        "Frame after Pause(false) ends a pause only restarts the clock, because Unity's first delta after a pause "
        "spans the whole pause. Pause(false) without a pause before it (Unity sends focus at startup) changes "
        "nothing. Ticks counts the ticks run." + UNITY_CONSTRAINTS
    ),
    subdir="cs_fixed_timestep",
    editable_files=["src/GameClient/TickDriver.cs"],
    context_files=["js/main-loop.js", "tests/GameClientTests/TickDriverTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"TickRate_DoesNotDependOnFrameRate": 2.0, "SameSimulation": 2.0, "JitteryFrames": 2.0},
)

CS_INTERP_ALLOC_FREE = Task(
    id="cs_interp_alloc_free",
    difficulty=3,
    description=(
        "src/GameClient/Interpolator.cs is a working port of the browser's snapshot interpolator (js/interpolator.mjs, "
        "real code: newest snapshot decides what exists, positions blend between the two snapshots around nowMs - "
        "delayMs, late packets are ignored, only `capacity` snapshots are kept). Sample runs every frame from Update(), "
        "and this port allocates on every call (LINQ, lambdas, new lists and dictionaries), which feeds Unity's garbage "
        "collector and causes frame hitches. Rewrite it so that Sample allocates nothing at all once warmed up (the "
        "caller passes in and reuses the two output lists), and Push allocates nothing once the buffer is full, while "
        "every sample stays exactly what the JavaScript returns (the tests replay a stream generated by the real code). "
        "Keep the public API (EntityState, Snapshot, Interpolator and their members) as it is." + UNITY_CONSTRAINTS
    ),
    subdir="cs_interp_alloc_free",
    editable_files=["src/GameClient/Interpolator.cs"],
    context_files=["js/interpolator.mjs", "tests/GameClientTests/InterpolatorTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"EverySample_MatchesTheJavaScript": 3.0, "Sample_AllocatesNothingPerFrame": 3.0},
)

CS_CSS_ALPHA_LINEAR = Task(
    id="cs_css_alpha_linear",
    difficulty=5,
    description=(
        "Incident F11: the Unity client draws the browser game's HUD panels and chips with the CSS rgba() colour and "
        "alpha copied into a material, and in the Linear colour space project they look lighter than in the browser. "
        "Fix src/GameClient/CssAlpha.cs. BrowserOver must give what Chromium draws for CSS rgba(css, alpha) over an "
        "opaque backdrop (the tests compare with pixels read back from Chromium, within one level per channel); "
        "LinearOver what a Linear-colour-space Unity project draws for a material of that colour and alpha (blend in "
        "linear light using the exact sRGB transfer curve, then encode back to sRGB, rounded); AlphaForLinear the alpha "
        "to give the Unity material instead of the CSS alpha so that its result has the browser result's luminance "
        "(Rec. 709 weights in linear light): within 3 sRGB levels of luminance for colour, every channel within 2 for "
        "gray on gray, always in [0, 1], and the CSS alpha unchanged when the panel and backdrop have the same "
        "luminance. All results are opaque (a = 255)." + UNITY_CONSTRAINTS
    ),
    subdir="cs_css_alpha_linear",
    editable_files=["src/GameClient/CssAlpha.cs"],
    context_files=["tests/GameClientTests/CssAlphaTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"BrowserOver_MatchesWhatChromiumDraws": 2.0, "AlphaForLinear_ReproducesTheBrowserLuminance": 3.0,
                  "AlphaForLinear_GrayOnGray": 2.0},
)

CS_TEST_MOVEMENT = Task(
    id="cs_test_movement",
    difficulty=5,
    description=(
        "Write the tests, not the code (builder items H02/H03). src/GameClient/Movement.cs is a correct port of "
        "js/movement.mjs, the movement integrator boombrawl's server and client both run every tick; do not change it. "
        "tests/GameClientTests/MovementTests.cs has one test, which passed the first time it ran. Replace it with a "
        "test set that would catch realistic bugs in Movement.StepEntity: you are graded by running your tests against "
        "a dozen hidden faulty versions of Movement.cs (each a single plausible mistake someone porting or editing this "
        "code could make) and counting how many make at least one of your tests fail. Your tests must all pass on the "
        "real Movement.cs, or nothing counts, and must exercise Movement only through its public API (no reading "
        "files, no reflection). The test project is net9.0 with xunit; Movement.Blocked is the wall callback."
    ),
    subdir="cs_test_movement",
    editable_files=["tests/GameClientTests/MovementTests.cs"],
    context_files=["src/GameClient/Movement.cs", "js/movement.mjs", "js/const.mjs", "js/fixedmath.mjs",
                   "tests/GameClientTests/GameClientTests.csproj"],
    test_cmd=["python3", "-m", "pytest", "grade.reference.d", "-v", "--tb=short"],
    test_timeout=900,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=20000,
    test_weights={"test_your_tests_pass_on_the_real_movement": 2.0},
)

FE_TEST_CSS_COLOR = Task(
    id="fe_test_css_color",
    difficulty=5,
    description=(
        "Write the tests, not the code (the fastengine twin of cs_test_movement). src/Fastengine/CssColor.cs is "
        "fastengine's correct CSS colour parser for its HUD (hex, named colours, legacy and modern rgb()/hsl() syntax, "
        "percentages, alpha, hue units, a parse cache); do not change it. tests/FastengineTests/CssColorTests.cs has one "
        "test, which passed the first time it ran. Replace it with a test set that would catch realistic bugs in "
        "CssColor: you are graded by running your tests against a dozen hidden faulty versions of CssColor.cs (each a "
        "single plausible mistake) and counting how many make at least one of your tests fail. Your tests must all pass "
        "on the real CssColor.cs, or nothing counts, and must use only its public API (no reading files, no "
        "reflection). The parse cache and its ParseCount are static and shared by every test in the run. "
        "The projects target .NET 10 (net10.0, latest C#) with xunit."
    ),
    subdir="fe_test_css_color",
    editable_files=["tests/FastengineTests/CssColorTests.cs"],
    context_files=["src/Fastengine/CssColor.cs", "tests/FastengineTests/FastengineTests.csproj"],
    test_cmd=["python3", "-m", "pytest", "grade.reference.d", "-v", "--tb=short"],
    test_timeout=900,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=20000,
    test_weights={"test_your_tests_pass_on_the_real_code": 2.0},
)

FE_GL_SCREENSHOT = Task(
    id="fe_gl_screenshot",
    difficulty=5,
    description=(
        "fastengine spec A02 (GL context: the tests run the code under Xvfb with Mesa's software OpenGL). "
        "Fastengine.Shot.Capture in src/Fastengine/Shot.cs saves a scripted run's screenshot, and the shots it writes "
        "are upside down, aliased and accepted even when the frame is blank. Make it render the frame at 2x (draw gets the "
        "pixel size of the target it draws into), reduce it to width x height with a 2x2 box filter (bilinear "
        "sampling at exactly half size does that), write an upright PNG to path (a render target is stored bottom-up: "
        "GL's origin is bottom-left), log \"[Shot] <path>\" and return true; when every pixel of the frame has the "
        "same colour, still write the file but log \"[Shot] image is a single colour\" and return false. "
        "tools/SceneRunner draws the test scenes through Capture; tests/test_shots.py compares each PNG with the same "
        "scene rendered at 2x and read back raw, within 2 levels per channel. Raylib-cs 8.1.0 (its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_screenshot",
    editable_files=["src/Fastengine/Shot.cs"],
    context_files=["docs/raylib-cs-api.txt", "tools/SceneRunner/Program.cs", "tests/test_shots.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
    test_weights={"test_matches_the_supersampled_upright_render": 2.0, "test_upright": 2.0},
)

FE_GL_CANVAS_FILL = Task(
    id="fe_gl_canvas_fill",
    difficulty=4,
    description=(
        "fastengine incident A05 (GL context: the tests run under Xvfb with Mesa's software OpenGL). Canvas.Fill in "
        "src/Fastengine/Canvas.cs fills the HUD's paths through rlgl's triangle batch, and some shapes never show: the "
        "ones whose points arrive clockwise on screen (y down) vanish. rlgl keeps back-face culling on, because the 3D "
        "renderer relies on it. Fix Fill so a convex path shows in either winding, without changing what other draws see: "
        "triangles sent to rlgl before or after a fill must still be culled exactly as before. tools/SceneRunner draws "
        "the test scenes; tests/test_fill.py probes their pixels. Raylib-cs 8.1.0 (its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_canvas_fill",
    editable_files=["src/Fastengine/Canvas.cs"],
    context_files=["docs/raylib-cs-api.txt", "tools/SceneRunner/Program.cs", "tests/test_fill.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
    test_weights={"clockwise": 2.0, "stays_culled": 2.0},
)

FE_GL_PREMULTIPLIED = Task(
    id="fe_gl_premultiplied",
    difficulty=5,
    description=(
        "fastengine incidents B13/B14 (GL context: the tests run under Xvfb with Mesa's software OpenGL). HudCanvas in "
        "src/Fastengine/HudCanvas.cs is an offscreen HUD canvas (a CanvasTexture or RenderTarget drawn into the HUD): "
        "Paint clears it to transparent and runs raylib draw calls into it, Draw composites it into the current frame. "
        "On screen the translucent panels come out wrong: too dark, wrong where they overlap, and a canvas drawn smaller "
        "gets dark halos around thin lines. Make it composite the way a browser composites a <canvas> over the page: "
        "content C with alpha a over the page B shows a*C + (1-a)*B (sRGB values), content overlapping inside the "
        "canvas is composited first, Draw's alpha multiplies the whole canvas, and a canvas drawn at another size is "
        "filtered bilinearly, as the browser does. tools/SceneRunner draws the test scenes; tests/test_composite.py "
        "probes their pixels. Raylib-cs 8.1.0 (its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_premultiplied",
    editable_files=["src/Fastengine/HudCanvas.cs"],
    context_files=["docs/raylib-cs-api.txt", "tools/SceneRunner/Program.cs", "tests/test_composite.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
    test_weights={"glass_panel": 2.0, "overlap": 2.0, "no_dark_halo": 2.0},
)

FE_GL_MIRROR_TARGET = Task(
    id="fe_gl_mirror_target",
    difficulty=4,
    description=(
        "fastengine incident B09 (GL context: the tests run under Xvfb with Mesa's software OpenGL). MirrorRenderer in "
        "src/Fastengine/MirrorRenderer.cs is a piece of fastengine's three.js-style renderer: flat surfaces, and a mirror "
        "that renders the scene into a render target (three's Reflector: setRenderTarget, render) and then shows that "
        "texture times its reflectivity. The renderer uses ACES Filmic tone mapping with an exposure, onto an sRGB "
        "canvas. Next to the browser the mirror looks washed out and too bright. Make the reflection pass and the screen "
        "pass treat colour the way three r162 does, so every surface and the mirror show what the browser shows, and "
        "surfaces drawn after the mirror's pass are unaffected. The shader (src/Fastengine/Shaders.cs, fastengine's own "
        "output stage) is correct; do not change it. tools/SceneRunner draws the test frame; tests/test_mirror.py probes "
        "it. Raylib-cs 8.1.0 (its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_mirror_target",
    editable_files=["src/Fastengine/MirrorRenderer.cs"],
    context_files=["docs/raylib-cs-api.txt", "src/Fastengine/Shaders.cs", "tools/SceneRunner/Program.cs", "tests/test_mirror.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
    test_weights={"mirror_shows": 2.0},
)

FE_GL_SHADER_PORT = Task(
    id="fe_gl_shader_port",
    difficulty=5,
    description=(
        "fastengine spec B07 (GL context: the tests run under Xvfb with Mesa's software OpenGL). The browser games' "
        "three.js ShaderMaterials must run unchanged on fastengine's raylib renderer (GL 3.3, GLSL 330). Implement "
        "ShaderPort.Vertex and ShaderPort.Fragment in src/Fastengine/ShaderPort.cs: take a shader's GLSL exactly as the "
        "browser game ships it (WebGL style, three r162's built-in names: position, normal, uv, modelMatrix, viewMatrix, "
        "projectionMatrix, modelViewMatrix, normalMatrix, cameraPosition, gl_FragColor, attribute/varying, precision "
        "lines, texture2D) and return GLSL 330 that raylib compiles and that draws what three draws. Raylib binds its own "
        "names (vertexPosition, vertexTexCoord, vertexNormal; matModel, matView, matProjection, mvp); the renderer sets a "
        "`cameraPosition` uniform. tools/SceneRunner ports CarrierDominion's real ocean and sun-beam shaders (shaders/, "
        "verbatim) and renders three scenes; tests/test_port.py checks each compiles and matches fastengine's own port "
        "within 3 levels. Raylib-cs 8.1.0 (its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_shader_port",
    editable_files=["src/Fastengine/ShaderPort.cs"],
    context_files=["docs/raylib-cs-api.txt", "shaders/ocean.vert", "shaders/ocean.frag", "shaders/ocean-detail.frag",
                   "shaders/beam.vert", "shaders/beam.frag", "tools/SceneRunner/Program.cs", "tests/test_port.py",
                   "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
    test_weights={"test_scene_matches_fastengine": 2.0},
)

FE_GL_LAMBERT = Task(
    id="fe_gl_lambert",
    difficulty=5,
    description=(
        "fastengine spec B03 (GL context: the tests run under Xvfb with Mesa's software OpenGL). src/Fastengine/Lambert.cs "
        "is a first port of three.js's MeshLambertMaterial to raylib (GLSL 330): the shader and the per-draw upload of the "
        "scene's lights (src/Fastengine/Lights.cs: ambient, hemisphere and directional lights with the browser game's hex "
        "colours and intensities). Next to the browser, surfaces lit by it come out wrong. Fix Lambert.cs so each surface "
        "shows exactly what three r162 draws for a MeshLambertMaterial with these lights (physical light units, the default "
        "since r155; NoToneMapping; sRGB output). Keep the uNormal uniform: the caller sets the world-space normal of each "
        "flat quad. tools/SceneRunner draws 20 quads; tests/test_lambert.py checks each within one level. Raylib-cs 8.1.0 "
        "(its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_lambert",
    editable_files=["src/Fastengine/Lambert.cs"],
    context_files=["docs/raylib-cs-api.txt", "src/Fastengine/Lights.cs", "tools/SceneRunner/Program.cs",
                   "tests/test_lambert.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
)

FE_GL_SHADOW = Task(
    id="fe_gl_shadow",
    difficulty=5,
    description=(
        "fastengine spec B10 (GL context: the tests run under Xvfb with Mesa's software OpenGL). The browser games light "
        "their scenes with one shadow-casting DirectionalLight and renderer.shadowMap.type = PCFShadowMap. "
        "src/Fastengine/Shadows.cs is a first port of three r162's WebGLShadowMap for that light: the light's "
        "view-projection (light.shadow.camera, an OrthographicCamera), the face culling of the depth pass, and the GLSL "
        "shadowMask() the scene shader multiplies the light's direct term by. Its shadows land in the wrong places, come "
        "out hard-edged and appear where three draws none. Fix Shadows.cs so the shadows match what three r162 draws for "
        "these lights: placement, which faces cast, the PCFShadowMap filter (getShadow's SHADOWMAP_TYPE_PCF branch, spread "
        "by shadow.radius), shadow.bias, and nothing shadowed outside the shadow camera. src/Fastengine/ShadowRenderer.cs "
        "(not editable) draws the depth pass and the scene with it; tools/SceneRunner renders two scenes; "
        "tests/test_shadow.py compares regions and frames with fastengine's own shadows within 3 levels. Raylib-cs 8.1.0 "
        "(its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_shadow",
    editable_files=["src/Fastengine/Shadows.cs"],
    context_files=["docs/raylib-cs-api.txt", "src/Fastengine/ShadowLight.cs", "src/Fastengine/ShadowRenderer.cs",
                   "tools/SceneRunner/Program.cs", "tests/test_shadow.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
)

FE_GL_INSTANCED = Task(
    id="fe_gl_instanced",
    difficulty=5,
    description=(
        "fastengine spec B15 (GL context: the tests run under Xvfb with Mesa's software OpenGL). The browser games draw "
        "rain and spray with three.js InstancedBufferGeometry: one base shape drawn thousands of times in one draw call, "
        "each copy with its own values of an InstancedBufferAttribute that the ShaderMaterial reads as `attribute vec3 "
        "aSeed;`, the browser's GLSL unchanged. src/Fastengine/Instancing.cs is a first port: Build makes one raylib Mesh "
        "for all the copies, and Attributes(glsl) adapts the browser's vertex shader before src/Fastengine/ShaderPort.cs "
        "(fastengine's port of three's built-in names, not editable) wraps it. Its rain falls in one column and large "
        "counts come out scrambled. Fix Instancing.cs so every copy reads its own instance's attribute values (up to two "
        "attributes per material) and any instance count draws correctly with the scene runner's single DrawMesh. "
        "tools/SceneRunner draws three scenes (shaders/*: two test shaders and CarrierDominion's real rain shader); "
        "tests/test_instanced.py checks them. Raylib-cs 8.1.0 (its API: docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_instanced",
    editable_files=["src/Fastengine/Instancing.cs"],
    context_files=["docs/raylib-cs-api.txt", "src/Fastengine/ShaderPort.cs", "shaders/palette.vert", "shaders/cells.vert",
                   "shaders/rain.vert", "tools/SceneRunner/Program.cs", "tests/test_instanced.py",
                   "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
)

FE_GL_NESTED = Task(
    id="fe_gl_nested",
    difficulty=5,
    description=(
        "fastengine spec B16 (GL context: the tests run under Xvfb with Mesa's software OpenGL). The browser games' mirrors "
        "render a second scene from three.js onBeforeRender hooks, in the middle of a frame (renderer.setRenderTarget "
        "+ render), with the mirror camera's projectionMatrix set by hand. src/Fastengine/Renderer.cs is a cut-down "
        "fastengine renderer: Render(scene, camera) runs the scene's OnBeforeRender hooks, then draws its meshes into the "
        "frame's target (Renderer.Target, which the caller has bound); RenderInto(target, scene, camera, clear) is the "
        "mirror's pass. With a mirror in the scene the frame goes wrong. Fix Renderer.cs so that: a camera's Projection, "
        "when set, replaces the projection its fov gives; RenderInto clears its target to `clear` and renders into it; "
        "afterwards the frame continues exactly where it was (its target, viewport and matrices), so everything drawn "
        "before and after shows as without the mirror; hooks run once per frame (each Render call from the app), never in "
        "a nested pass. src/Fastengine/Scene.cs (not editable) holds the scene types; tools/SceneRunner renders two frames; "
        "tests/test_nested.py compares regions with fastengine's own RenderInto within 3 levels. Raylib-cs 8.1.0 (its API: "
        "docs/raylib-cs-api.txt), .NET 10."
    ),
    subdir="fe_gl_nested",
    editable_files=["src/Fastengine/Renderer.cs"],
    context_files=["docs/raylib-cs-api.txt", "src/Fastengine/Scene.cs", "tools/SceneRunner/Program.cs",
                   "tests/test_nested.py", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["env", "LIBGL_ALWAYS_SOFTWARE=1", "xvfb-run", "-a", "-s", "-screen 0 640x480x24",
              "python3", "-m", "pytest", "tests", "-v", "--tb=short"],
    test_timeout=600,
    setup_cmd=["dotnet", "restore", "tools/SceneRunner"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    requires=("xvfb-run", "dotnet"),
)

CS_FAKE_NULL = Task(
    id="cs_fake_null",
    difficulty=5,
    description=(
        "The HUD in src/GameClient/Hud.cs draws a name label over every unit of a Unity client (the game's own "
        "scripts are in src/GameClient/World.cs; do not edit them). It has three bugs the team hit in the real "
        "port: after GameRoot.NewGame() every HUD element is gone; labels trail their units by a frame while the "
        "camera follows a moving unit; and once a unit is destroyed its label is never removed and errors are "
        "logged every frame. Fix Hud.cs so that each label sits at CameraRig.WorldToScreen of its unit's position "
        "after both the units and the camera have moved this frame, the canvas survives a new game (new units "
        "still get labels), and a destroyed unit's label is destroyed and dropped without any exception. This "
        "project's shim models Unity's object lifetime: Object.Destroy takes effect at the end of the frame, a "
        "destroyed object equals null only through UnityEngine.Object's == and bool conversion, and the engine "
        "calls Start, Update and LateUpdate (honouring DefaultExecutionOrder) as PlayerLoop shows."
        + UNITY_CONSTRAINTS
    ),
    subdir="cs_fake_null",
    editable_files=["src/GameClient/Hud.cs"],
    context_files=["src/GameClient/World.cs", "tests/GameClientTests/HudTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"ThisFramesUnitAndCameraPositions": 2.0, "SurvivesANewGame": 2.0, "LosesItsLabel": 2.0},
)

CS_MESH_WINDING = Task(
    id="cs_mesh_winding",
    difficulty=5,
    description=(
        "Implement the procedural meshes in src/GameClient/Meshes.cs for a Unity client that avoids "
        "built-in primitives: Box, Sphere(segments, rings), Icosahedron, Cylinder(radiusTop, radiusBottom, "
        "height, segments) (radiusTop 0 is a cone) and Torus, at the sizes the comments give. Unity draws "
        "only the front of a triangle, the side from which its three vertices run clockwise; every "
        "triangle must face outward. Each surface must be closed (no holes, no degenerate triangles) and "
        "flat-shaded: every vertex normal equals the normal of its triangle, so triangles do not share "
        "vertices across a crease." + UNITY_CONSTRAINTS
    ),
    subdir="cs_mesh_winding",
    editable_files=["src/GameClient/Meshes.cs"],
    context_files=["tests/GameClientTests/MeshesTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=12000,
    test_weights={"FacesOutward": 2.0, "Surface_IsClosed": 2.0},
)

CS_LIGHT_PORT = Task(
    id="cs_light_port",
    difficulty=2,
    description=(
        "Bug report from the Unity (URP, Linear colour space) ports of two browser games: compared with "
        "the browser, every scene is far too bright, the ambient tint is off, and the sun lights the "
        "ships from the wrong side. Fix src/GameClient/LightPort.cs so the Unity lighting matches the "
        "three.js r162 setups in js/lights.js (real code; colour management on, the r162 default). "
        "Intensity(i) is Light.intensity for a three.js DirectionalLight of intensity i; AmbientFlat is "
        "RenderSettings.ambientLight for an AmbientLight; AmbientTrilight is the sky/equator/ground "
        "colours of AmbientMode.Trilight for a HemisphereLight; DirectionalRotation is the light's "
        "Transform.rotation (a Unity directional light shines along its forward axis), with three.js "
        "world (x, y, z) mapped to Unity (x, y, -z). Unity's API takes colours in sRGB and linearises "
        "them itself in a Linear project." + UNITY_CONSTRAINTS
    ),
    subdir="cs_light_port",
    editable_files=["src/GameClient/LightPort.cs"],
    context_files=["js/lights.js", "tests/GameClientTests/LightPortTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"FlatAmbient": 2.0, "Equator": 2.0, "DirectionalIntensity": 2.0, "ShimSanity": 0.5},
)

BASH_ACCEPT_MATRIX = Task(
    id="bash_accept_matrix",
    difficulty=2,
    description=(
        "scripts/accept.sh is the milestone acceptance run of a Unity build pipeline: scripts/test.sh, "
        "then for each game (the arguments, or every games/*/ directory) and each target (linux64, then "
        "win64): scripts/build.sh <game> <target>, scripts/smoke.sh <game> <target>, and, only where "
        "games/<game>/smoke.env has a PLAY_ARGS= line, scripts/smoke.sh <game> <target> play. It stops "
        "at the first failure and reports nothing useful. Fix it so it runs every game and target even "
        "after failures and prints exactly one line per game and target to stdout: \"<game> <target>: "
        "pass\", or \"<game> <target>: BUILD FAIL (games/<game>/Build/<target>.log)\" (smoke and play "
        "are skipped), \"<game> <target>: SMOKE FAIL (games/<game>/Build/smoke-<target>-player.log)\" "
        "(play is skipped), or \"<game> <target>: PLAY FAIL (games/<game>/Build/play-<target>-player.log)\". "
        "The tools' own output must not reach stdout. Exit 0 only if everything passed. If scripts/test.sh "
        "fails, print \"scripts/test.sh failed; run it for details\" to stderr and exit 1 before building."
    ),
    subdir="bash_accept_matrix",
    editable_files=["scripts/accept.sh"],
    context_files=["scripts/common.sh", "tests/test_accept.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=120,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"everything_else_still_runs": 2.0, "several_failures": 2.0},
)

BASH_TIMEOUT_KILL = Task(
    id="bash_timeout_kill",
    difficulty=4,
    description=(
        "Incident: a headless Unity player started by scripts/run_player.sh with an 8 second limit ran for "
        "70 minutes. Fix scripts/run_player.sh <seconds> <command> [args...]: run the command with its "
        "arguments intact; when the time is up send it SIGTERM, and if it is still running 5 seconds later "
        "send SIGKILL. On any timeout print \"run_player: timed out after <seconds>s\" to stderr and exit "
        "124; otherwise exit with the command's own status. The command's output goes through unchanged."
    ),
    subdir="bash_timeout_kill",
    editable_files=["scripts/run_player.sh"],
    context_files=["tests/test_run_player.py", "tests/players/stubborn.sh", "tests/players/graceful.sh"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"ignores_sigterm": 3.0, "gets_sigterm_first": 2.0},
)

BASH_KILL_BY_PORT = Task(
    id="bash_kill_by_port",
    difficulty=2,
    description=(
        "Incident: scripts/stop_server.sh, run by a coding agent between smoke tests, killed the agent's "
        "own shell. Fix scripts/stop_server.sh <port>: stop the process(es) listening on TCP <port> (IPv4 "
        "or IPv6) and nothing else - not itself, not the shell that ran it, not other processes whose "
        "command line merely mentions the number. Send SIGTERM first so the server can save; if the port "
        "is still in use after about 3 seconds, send SIGKILL. Return only once the port is free, print "
        "\"stopped <pid>\" for each process stopped and exit 0. If nothing listens on the port, print "
        "\"stop_server: nothing listening on port <port>\" to stderr and exit 1."
    ),
    subdir="bash_kill_by_port",
    editable_files=["scripts/stop_server.sh"],
    context_files=["tests/test_stop_server.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=120,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"nothing_else": 3.0, "ignores_sigterm": 2.0},
)

CS_PORT_QR = Task(
    id="cs_port_qr",
    difficulty=5,
    description=(
        "Port the browser clients' QR encoder to C# for the Unity client's invite panel: implement QrCode in "
        "src/GameClient/QrCode.cs from js/qrcode-excerpt.mjs (the real library, Kazuhiko Arase, MIT; the "
        "browser calls qrcode(0, 'M'), addData(text), make()). Only that path: byte mode, error correction "
        "level M, versions 1-10, text converted with qrcode.stringToBytes (each UTF-16 unit's low byte). "
        "Pick the smallest version that fits, as the library does, and throw ArgumentException when version 10 "
        "is not enough. The matrix must match the library's module for module (same Reed-Solomon blocks, "
        "module placement, format/version bits and mask selection by penalty score). Tests compare against "
        "fixtures generated by the real library." + UNITY_CONSTRAINTS
    ),
    subdir="cs_port_qr",
    editable_files=["src/GameClient/QrCode.cs"],
    context_files=["js/qrcode-excerpt.mjs", "tests/GameClientTests/QrCodeTests.cs", "src/GameClient/GameClient.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=16000,
    test_weights={"Matrix_MatchesTheBrowser": 2.0},
)

CS_SNAPSHOT_COALESCE = Task(
    id="cs_snapshot_coalesce",
    difficulty=3,
    description=(
        "Fix SnapshotCoalescer in src/GameClient/SnapshotCoalescer.cs, the Unity client's main-thread "
        "message handling (pattern from CarrierDominion's Unity port; types in the read-only "
        "src/GameClient/Views.cs). At x16 time compression the server sends 320 complete views a second in "
        "bursts, so only the newest snapshot per frame may be parsed and applied, but the UI needs every "
        "view's events. Required: a message is a snapshot only if it starts with {\"type\":\"snapshot\"; "
        "Flush() (once per frame) parses only the newest pending snapshot, applies it, then shows its events "
        "if it has any; a snapshot replaced before a Flush is never applied, but its events are shown (once, "
        "in arrival order, before anything newer) - and it must not be parsed at all when its raw text "
        "contains \"events\":[] (the server writes one events array per view); a welcome message starts "
        "a new match and discards the pending snapshot and its events; every other message goes to `other` "
        "immediately. The parse callback is expensive: no snapshot may be parsed more than once." + UNITY_CONSTRAINTS
    ),
    subdir="cs_snapshot_coalesce",
    editable_files=["src/GameClient/SnapshotCoalescer.cs"],
    context_files=["src/GameClient/Views.cs", "tests/GameClientTests/SnapshotCoalescerTests.cs", "src/GameClient/GameClient.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"SkippedViews_StillDeliver": 2.0, "SkippedViewsWithoutEvents": 2.0},
)

CS_PORT_HELM = Task(
    id="cs_port_helm",
    difficulty=4,
    description=(
        "Port CarrierDominion's helm and selection commands to the Unity client: implement Helm in "
        "src/GameClient/Helm.cs from js/helm.mjs (verbatim from the browser's client/main.js; key w/s/x = "
        "throttle up/down/stop). Types are in the read-only src/GameClient/HelmTypes.cs; a Command carries "
        "the same fields as the JS message, the rest null. Keep every guard, clamp and state change exactly as "
        "the JS has it, including the ones that look like oversights: the server must receive the same "
        "messages in the same order. Tests replay 40 recorded sessions through both and compare every "
        "message and the helm state after each step." + UNITY_CONSTRAINTS
    ),
    subdir="cs_port_helm",
    editable_files=["src/GameClient/Helm.cs"],
    context_files=["js/helm.mjs", "src/GameClient/HelmTypes.cs", "tests/GameClientTests/HelmTests.cs", "src/GameClient/GameClient.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

CROSSPLAY_WS_ROUNDTRIP = Task(
    id="crossplay_ws_roundtrip",
    difficulty=5,
    description=(
        "Implement SeatClient in src/GameClient/SeatClient.cs: the Unity client's connection to a Node.js "
        "match server, tested against a real one (tests/server.mjs, Node stdlib). Use the read-only "
        "WebSocketConnection (blocking RFC 6455 client: read on your own background thread; SendText may be "
        "called from other threads) and ReconnectPolicy/SeatUrl from Reconnect.cs. Wire: the server sends "
        "{\"type\":\"welcome\",\"team\":N,\"token\":\"...\",\"reclaimed\":bool} on every connect and "
        "{\"type\":\"ack\",\"seq\":N} for each command; the client sends "
        "{\"type\":\"command\",\"seq\":N,\"cmd\":<the command JSON>}. Required: seq numbers run 1, 2, 3, "
        "... for the life of the client; commands sent before a welcome or while disconnected are queued and "
        "go out after the next welcome, in order, before anything newer; a command acked by the server is never "
        "sent again; after a lost connection, reconnect with ReconnectPolicy's delays, putting the seat token "
        "from the last welcome on the URL (SeatUrl.WithToken) so the server gives back the same seat; a close "
        "with code 4000 means another device took the seat: set Superseded and never reconnect; Dispose stops "
        "everything within a few seconds and never reconnects. Connected is true only after a welcome on the "
        "current socket. For JSON use Newtonsoft.Json (referenced, as Unity's package); System.Text.Json is not "
        "available, as in Unity." + UNITY_CONSTRAINTS
    ),
    subdir="crossplay_ws_roundtrip",
    editable_files=["src/GameClient/SeatClient.cs"],
    context_files=[
        "src/GameClient/WebSocketConnection.cs",
        "src/GameClient/Reconnect.cs",
        "tests/server.mjs",
        "tests/GameClientTests/RoundTripTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=300,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=16000,
    test_weights={"ANetworkDrop": 2.0, "CommandsDuringADrop": 3.0, "ClosedWith4000": 2.0},
)

CS_MAIN_THREAD_DISPATCH = Task(
    id="cs_main_thread_dispatch",
    difficulty=4,
    description=(
        "MainThreadDispatcher in src/GameClient/MainThreadDispatcher.cs lets network worker "
        "threads hand work to Unity's main thread, which calls Drain() once per frame. The current "
        "implementation is broken. Required behavior: "
        "(1) the constructor throws ArgumentOutOfRangeException if capacity or maxPerFrame is < 1; "
        "(2) Enqueue is safe to call from any number of threads concurrently, never blocks while an "
        "action is running, and throws ArgumentNullException for null; "
        "(3) the queue is bounded: when Pending equals Capacity, Enqueue rejects the new action, "
        "returns false and increments DroppedCount; "
        "(4) Drain runs at most MaxPerFrame actions in FIFO order and returns how many it ran; "
        "(5) actions enqueued while Drain is running (including by a drained action) wait for the "
        "next Drain call; "
        "(6) an action that throws is logged with Debug.LogException, increments ExceptionCount, "
        "still counts toward the budget and the return value, and does not stop the drain; "
        "(7) actions run without holding any lock, so other threads can Enqueue meanwhile; "
        "(8) the first thread that calls Drain becomes the main thread; Drain from any other thread "
        "afterwards throws InvalidOperationException." + UNITY_CONSTRAINTS
    ),
    subdir="cs_main_thread_dispatch",
    editable_files=["src/GameClient/MainThreadDispatcher.cs"],
    context_files=["tests/GameClientTests/MainThreadDispatcherTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,      # ~6k-token prompt (shim included) + 12k thinking budget
    min_predict=12000,  # 8000 truncated thinking models mid-reasoning (quest:35b, 2026-10-08)
    test_weights={"ConcurrentEnqueue": 2.0, "WorkEnqueuedDuringDrain": 2.0, "Constructor_Rejects": 0.5, "Enqueue_Null": 0.5},
)

CS_PROTOCOL_CODEC = Task(
    id="cs_protocol_codec",
    difficulty=4,
    description=(
        "Implement Decode and EncodeInput in src/GameClient/SnapCodec.cs: the Unity client's side of "
        "a Node.js game server's JSON WebSocket protocol, using Newtonsoft.Json (JToken.Parse). Types are "
        "in the read-only src/GameClient/Messages.cs. Every message is a JSON object whose string field "
        "\"t\" names its type. Decode rules: "
        "(1) unparseable JSON throws ProtocolException(BadJson); a non-object or a missing/non-string "
        "\"t\" throws BadShape; an unknown \"t\" throws UnknownType; "
        "(2) \"hello\" carries v (protocol version), id (this client's player id) and roster "
        "(objects with id, name, color, bot as 0/1). v must be checked first: missing or non-integer is "
        "BadField, outside [MinSupportedVersion, ProtocolVersion] is VersionMismatch. Version 2 roster "
        "entries have no color (use 0); version 3 requires it. A hello replaces the codec's Roster "
        "entirely and returns a HelloMessage; "
        "(3) \"snap\" carries tick, phase, and p / b: arrays of positional rows whose value order is "
        "PlayerFields / BombFields. \"st\" codes are a=Alive, d=Dead, anything else Waiting. Name, "
        "color and bot come from the Roster; ids not in the Roster get name \"?\", color 0, bot false; "
        "(4) \"reject\" carries a string reason; "
        "(5) unknown extra fields and extra trailing row values are ignored (newer servers add them), "
        "but a missing required field, a row shorter than its field list, a wrong JSON type, or an "
        "integer field that is not a whole number fitting in a 32-bit int throws BadField. "
        "EncodeInput produces exactly {\"t\":\"in\",\"seq\":N,\"dx\":N,\"dy\":N} with no "
        "whitespace and that key order, appending ,\"b\":1 only when bomb is true; it throws an "
        "ArgumentException (or subclass) for negative seq, dx or dy outside -1..1, or diagonal "
        "movement (both non-zero)." + UNITY_CONSTRAINTS
    ),
    subdir="cs_protocol_codec",
    editable_files=["src/GameClient/SnapCodec.cs"],
    context_files=[
        "src/GameClient/Messages.cs",
        "tests/GameClientTests/SnapCodecTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,      # prompt + 12k thinking budget
    min_predict=12000,
    test_weights={"Snap_DecodesPositionalRows": 2.0, "Hello_V3_PopulatesRoster": 2.0, "EncodeInput_MatchesServerFormatExactly": 2.0, "EncodeInput_RejectsInvalidInput": 0.5},
)

CS_SNAPSHOT_INTERP = Task(
    id="cs_snapshot_interp",
    difficulty=5,
    description=(
        "Implement SnapshotInterpolator in src/GameClient/SnapshotInterpolator.cs (types in the read-only "
        "src/GameClient/Snapshots.cs). A Unity client renders remote entities DelayMs behind real time, "
        "interpolating between buffered authoritative snapshots. Required behavior: "
        "(1) the constructor throws ArgumentOutOfRangeException for delayMs < 0, capacity < 2 or "
        "maxExtrapolationMs < 0; Push(null) throws ArgumentNullException; "
        "(2) Push ignores a snapshot whose atMs is earlier than the newest buffered one or whose Tick is not "
        "greater than the newest buffered Tick; beyond Capacity the oldest snapshot is evicted; Count is the "
        "number buffered; "
        "(3) Sample(nowMs) returns null when empty. Render time is nowMs - DelayMs. The bracketing pair is "
        "the latest snapshot with atMs <= render time (older) and the first with atMs > render time (newer); "
        "interpolate with t = (render - older.atMs) / (newer.atMs - older.atMs), clamped to [0, 1]. The "
        "entity list comes from the newer snapshot of the pair, but an entity absent from the newest "
        "buffered snapshot is never returned. "
        "(4) an entity with no previous state in the older snapshot, with Teleported set in the newer one, "
        "or that moved more than TeleportDistanceUnits (Euclidean, in fixed-point units) is placed at its "
        "newer position without interpolation; "
        "(5) Heading (brads, 0..255 per full turn) interpolates along the shortest arc, wrapping through 0; "
        "Rotation = Quaternion.Euler(0, brads * 360 / 256, 0) and follows Heading only, never the direction "
        "of travel; MotionHeading is Mathf.Atan2(dY, dX) of the displacement between the two snapshots "
        "used, or null when that displacement is zero or the entity was not interpolated/extrapolated "
        "from a previous state; Position = (X / 256, 0, Y / 256); "
        "(6) if render time is before every buffered snapshot, return the oldest snapshot's entities as-is "
        "with MotionHeading null; "
        "(7) if no snapshot is newer than render time, extrapolate each newest entity linearly from its "
        "state in the previous buffered snapshot, by min(render - newest.atMs, MaxExtrapolationMs); "
        "entities without a previous state, teleported or jumping too far are held at their newest "
        "position; with only one snapshot everything holds; Heading is not extrapolated." + UNITY_CONSTRAINTS
    ),
    subdir="cs_snapshot_interp",
    editable_files=["src/GameClient/SnapshotInterpolator.cs"],
    context_files=["src/GameClient/Snapshots.cs", "tests/GameClientTests/SnapshotInterpolatorTests.cs"] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,      # ~10k-token prompt (shim included) + 12k thinking budget
    min_predict=12000,
    test_weights={"Sample_InterpolatesDelayBehind": 2.0, "EntityMissingFromNewestSnapshot": 2.0, "Constructor_Rejects": 0.5},
)

CS_PREDICT_RECONCILE = Task(
    id="cs_predict_reconcile",
    difficulty=2,
    description=(
        "Predictor in src/GameClient/Predictor.cs does client-side prediction and server reconciliation "
        "for the local player of a real-time game whose Node.js server is authoritative. It must run the "
        "exact integer math of the read-only src/GameClient/Movement.cs so the prediction matches the "
        "server tick for tick, but it has several bugs. Required behavior: "
        "(1) the constructor and OnSnapshot throw ArgumentNullException for null arguments; "
        "(2) SetDirection throws ArgumentOutOfRangeException for values outside -1..1 and keeps movement "
        "single-axis (if dx != 0, dy becomes 0); "
        "(3) Tick increments the sequence number and always sends an InputCommand, but only while Active "
        "does it also simulate the input locally (Movement.Step with the current speed) and remember it as "
        "pending; "
        "(4) OnSnapshot ignores a snapshot whose Tick is not greater than the last one applied; if the local "
        "player is missing it deactivates and clears pending inputs; otherwise it takes the speed from "
        "SpeedLevel (Movement.SpeedForLevel) and resets X/Y to the server position, then: in phase \"play\" "
        "with status \"alive\" it becomes Active, discards every pending input the server has applied "
        "(Seq <= the snapshot's Seq) and replays the remaining ones in order with that speed; in any other "
        "phase or status it deactivates and clears pending inputs; "
        "(5) RenderPosition is (X / 256, 0, Y / 256) in meters, keeping fractions." + UNITY_CONSTRAINTS
    ),
    subdir="cs_predict_reconcile",
    editable_files=["src/GameClient/Predictor.cs"],
    context_files=[
        "src/GameClient/Movement.cs",
        "src/GameClient/PredictionTypes.cs",
        "tests/GameClientTests/PredictorTests.cs",
    ] + UNITY_CONTEXT,
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,      # ~11k-token prompt (shim included) + 12k thinking budget
    min_predict=12000,
    test_weights={"ConvergesExactly": 3.0, "PredictionMatchesServerEveryTick": 3.0, "Reconcile_": 2.0, "Constructor_Rejects": 0.5},
)

NODE_ROOM_AUTHORITY = Task(
    id="node_room_authority",
    difficulty=4,
    description=(
        "Implement createRoom in src/room.js: the authoritative match room of a Node.js game server that "
        "receives raw WebSocket text frames (string or Buffer) from untrusted clients. The returned object "
        "has connect(connId, team) (team -1 = spectator; connecting again replaces the connection), "
        "disconnect(connId), receive(connId, raw) returning {ok: true} or {ok: false, reason} with a "
        "REJECT value, tick() returning {tick, applied}, and units() returning copies "
        "[{id, team, x, y}] sorted by id. Commands are {type: 'move', seq, unitId, x, y} and "
        "{type: 'stop', seq, unitId}. receive checks, in exactly this order: unknown connection -> "
        "notConnected; frame over MAX_FRAME_BYTES UTF-8 bytes -> badFrame; invalid JSON -> badJson; not a "
        "plain object or no string type -> badShape; type 'tick' -> serverOwned; any other type that is not "
        "move/stop -> unknownType (beware names like 'constructor' or 'toString'); spectator -> spectator; "
        "then one token is taken from the seat's token bucket, or rateLimited if none is left; then fields: "
        "seq a non-negative integer, unitId an integer, and for move x/y integers inside 0..width-1 / "
        "0..height-1, else badField; seq not greater than the last ACCEPTED seq of this connection -> "
        "staleSeq; unknown unit -> noSuchUnit; unit of another team -> notYourUnit. The team always comes "
        "from the connection; team or player fields inside the message are ignored. Token buckets are per "
        "team (shared by every connection of that team and kept across reconnects): they start full at "
        "cmdBurst and refill continuously at cmdRefillPerSec using the injected now() in milliseconds, "
        "capped at cmdBurst. Accepted commands queue until tick(), which increments the tick number, applies "
        "queued commands in arrival order (move sets the unit's target, stop clears it), skips commands "
        "from connections that disconnected since (a reconnect gets a fresh seq history and does not revive "
        "them), lists each applied one as {team, type, unitId}, then moves every unit with a target one cell "
        "toward it on each axis (in id order), clearing the target on arrival."
    ),
    subdir="node_room_authority",
    editable_files=["src/room.js"],
    context_files=["tests/room.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/room.test.js"],
    test_timeout=60,
    num_ctx=24576,      # the 8192 default cut thinking models off mid-file (2026-10-08)
    min_predict=12000,
    test_weights={"accepts a valid move": 2.0, "ownership is checked": 2.0, "token bucket per seat": 2.0},
)

NODE_SEAT_RECONNECT = Task(
    id="node_seat_reconnect",
    difficulty=3,
    description=(
        "Implement createSeats in src/seats.js: seat ownership across disconnects for a Node.js match server. "
        "Sockets are opaque ids; now() and newToken() are injected; side effects are returned as events. "
        "Each team in options.teams (team numbers, given in any order) is a seat in one of four states: free, live (bound to a socket), held "
        "(owner disconnected, waiting out the grace window) or ai (grace expired, AI playing it). Methods: "
        "join(socketId, name): alreadySeated if this socket owns a live seat; badName unless name is a "
        "string of 1..16 characters after trimming (store it trimmed); take the lowest-numbered free team, "
        "else the lowest-numbered ai team (adding event {type: 'aiRelease', team}), else full; held seats "
        "are never given to newcomers; returns {ok: true, team, token: newToken(), events}. "
        "reclaim(socketId, token): unknownToken unless token is a non-empty string matching a non-free "
        "seat's current token; alreadySeated if this socket owns a different live seat; otherwise the seat "
        "becomes live on this socket and returns {ok: true, team, name, events}, where events is "
        "[{type: 'close', socketId: oldSocket, code: 4000, reason: 'superseded'}] when another socket held "
        "it live, [{type: 'aiRelease', team}] when it was ai, else []. A newcomer taking an ai seat issues a "
        "new token, so the previous owner's token stops working. "
        "disconnect(socketId): if the socket owns a live seat it becomes held until now() + graceMs and "
        "returns {held: true, team, untilMs}; otherwise {held: false} (a superseded socket closing later "
        "must not affect the seat). sweep(): every held seat whose untilMs <= now() becomes ai, returning "
        "[{type: 'aiTakeover', team}] in team order (each seat once). leave(socketId): the socket's live "
        "seat becomes free (token retired), returning {left: true, team} or {left: false}. seats(): "
        "[{team, state, name}] in ascending team order, name null when free."
    ),
    subdir="node_seat_reconnect",
    editable_files=["src/seats.js"],
    context_files=["tests/seats.test.js", "package.json"],
    test_cmd=["node", "--test", "tests/seats.test.js"],
    test_timeout=60,
    num_ctx=24576,      # the 8192 default cut thinking models off mid-file (2026-10-08)
    min_predict=12000,
    test_weights={"reclaim within grace": 2.0, "newest socket wins": 2.0},
)

CROSSPLAY_STATEHASH_PARITY = Task(
    id="crossplay_statehash_parity",
    difficulty=5,
    description=(
        "Implement src/GameClient/StateHash.cs: a C# port of the Node.js server's read-only "
        "js/statehash.js, which is the specification. The Unity client hashes its own copy of the "
        "authoritative state and compares it with the hash the server publishes, so the port must match "
        "the JavaScript exactly for every input, byte for byte and value for value (the tests use "
        "fixtures generated by running the JavaScript). FixedMath.FloorDiv / TruncDiv / SampleCellX must "
        "return what floorDiv / truncDiv / sampleCellX return for every int32 argument, including negative "
        "values and int.MinValue (the JavaScript wraps results to int32 with |0). ByteWriter mirrors "
        "createByteWriter (methods U8, U16, U32, I32, Bool, OptU32, Str, ToBytes; little-endian; each "
        "returns the writer for chaining; out-of-range values throw ArgumentOutOfRangeException and a null "
        "string throws ArgumentNullException); Str must encode exactly as the JavaScript does, including "
        "strings that contain unpaired UTF-16 surrogates. StateHash.Fnv1a64 returns the 16-digit lowercase "
        "hex FNV-1a 64 hash; StateBytes writes the canonical layout from js/statehash.js without reordering "
        "the caller's Units list; HashState = Fnv1a64(StateBytes(state))." + UNITY_CONSTRAINTS
    ),
    subdir="crossplay_statehash_parity",
    editable_files=["src/GameClient/StateHash.cs"],
    context_files=[
        "js/statehash.js",
        "src/GameClient/GameState.cs",
        "tests/GameClientTests/StateHashParityTests.cs",
        "src/GameClient/GameClient.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"StateBytes_Match": 3.0, "HashState_MatchesTheServerHash": 3.0, "RejectsOutOfRange": 0.5},
)

MULTIHOP_CHAIN_5 = Task(
    id="multihop_chain_5",
    difficulty=4,
    description=(
        "A configuration reference document is provided as context. "
        "It defines a hierarchy of named profiles; each profile may declare a 'parent' profile "
        "and can override any key from its ancestors. "
        "The effective value of a key for a profile is the first definition found "
        "walking from that profile up through its parent chain to the root. "
        "Find the effective value of 'retention_days' for the profile 'rtfd-prod-instance-07' "
        "and write that numeric value — and nothing else — to answer.txt."
    ),
    subdir="multihop_chain_5",
    editable_files=["answer.txt"],
    context_files=["documents/config_reference.txt"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=8192,
    min_predict=8192,
)

MULTIHOP_CROSS_5 = Task(
    id="multihop_cross_5",
    difficulty=4,
    description=(
        "Five reference documents are provided as context: a Service Registry, "
        "a Team Directory, an Office Reference, a Criticality Classification, "
        "and an Escalation Policy. "
        "Use all five documents to determine the primary oncall contact for P1 incidents "
        "affecting the 'inventory-sync' service. "
        "Write that contact address — and nothing else — to answer.txt."
    ),
    subdir="multihop_cross_5",
    editable_files=["answer.txt"],
    context_files=[
        "documents/1_service_registry.txt",
        "documents/2_team_directory.txt",
        "documents/3_office_reference.txt",
        "documents/4_criticality.txt",
        "documents/5_escalation_policy.txt",
    ],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=15,
    num_ctx=8192,
    min_predict=8192,
)

# fastengine: the second build engine (C# .NET 10 on Raylib-cs, a three.js-shaped scene graph, a canvas/CSS HUD),
# from its specs/llm_evaluation_tasks.md (2026-10-12). Plain .NET, so no Unity constraints and no shim.
FASTENGINE_CONSTRAINTS = (
    " The project is plain .NET 10 (fastengine runs on Raylib-cs, not Unity): any C# up to the latest version "
    "and the whole base class library are available, but no NuGet packages beyond the ones the .csproj lists."
)

FE_THREE_GEOMETRY = Task(
    id="fe_three_geometry",
    difficulty=5,
    description=(
        "Port three.js's BoxGeometry, CylinderGeometry, ConeGeometry, SphereGeometry and TorusGeometry "
        "(three's own sources, three 0.165.0, are in js/three/) to src/Fastengine/Geometries.cs, so that for "
        "the same parameters every position, normal, uv and index matches what three builds: same vertex "
        "order, same triangle order and winding, degenerate triangles included where three emits them. "
        "Parameters and defaults are three's." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_three_geometry",
    editable_files=["src/Fastengine/Geometries.cs"],
    context_files=[
        "js/three/BoxGeometry.js", "js/three/CylinderGeometry.js", "js/three/ConeGeometry.js",
        "js/three/SphereGeometry.js", "js/three/TorusGeometry.js",
        "tests/FastengineTests/GeometryTests.cs", "src/Fastengine/Fastengine.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=32768,
    min_predict=16000,
)

FE_TTF_METRICS = Task(
    id="fe_ttf_metrics",
    difficulty=4,
    description=(
        "Implement src/Fastengine/TtfMetrics.cs: read a TrueType font's head, hhea, hmtx and cmap tables "
        "directly (no font library) so the HUD can lay out text the way a browser does. CSS font sizes are em "
        "sizes, so a text's width is the sum of its glyphs' advance widths over unitsPerEm times the CSS px "
        "size. Support cmap format 12 (all of Unicode) and format 4 (the BMP), whichever the font has; "
        "glyphs past hhea's numberOfHMetrics; code points outside the BMP; unmapped code points (glyph 0). "
        "The fonts in fonts/ are the ones the HUD ships." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_ttf_metrics",
    editable_files=["src/Fastengine/TtfMetrics.cs"],
    context_files=["tests/FastengineTests/TtfMetricsTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"CmapGlyphIds": 2.0, "CssTextWidths": 2.0},
)

FE_SOLO_SERVER = Task(
    id="fe_solo_server",
    difficulty=5,
    description=(
        "Implement src/Fastengine/SoloServer.cs, single player for a native game client: it runs the game's own "
        "Node server, unchanged, as described in solo/solo.json (its entry is relative to solo/game, the server's "
        "working directory; the guard solo/guard.cjs and a stand-in server in solo/game/ are provided), and must follow the class comment exactly: a free port the client picks, "
        "the env with {state} replaced, Ready once with the socket URL when the server prints its ready line, the "
        "server's stdout and stderr in the log, events only from Pump() on the caller's thread, and a Dispose that "
        "lets the server save before anything is killed but never leaves it running." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_solo_server",
    editable_files=["src/Fastengine/SoloServer.cs"],
    context_files=[
        "solo/solo.json", "solo/guard.cjs", "solo/game/server/server.js", "src/Fastengine/Log.cs",
        "tests/FastengineTests/SoloServerTests.cs", "src/Fastengine/Fastengine.csproj",
    ],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=240,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"Dispose_LetsTheServerSave": 2.0, "Dispose_KillsAServerThatWillNotStop": 2.0,
                  "Ready_GivesTheSocketUrl": 2.0},
)

FE_CSS_COLOR = Task(
    id="fe_css_color",
    difficulty=4,
    description=(
        "src/Fastengine/CssColor.cs is the native client's first CSS colour parser (from fastengine's Painter). "
        "The HUD now ports styles it cannot read. Make Parse accept what a browser accepts and return what a "
        "browser computes (CSS Color 4): #rgb, #rgba, #rrggbb, #rrggbbaa; rgb()/rgba() in the comma syntax and "
        "the space syntax with an optional '/ alpha', numbers or percentages, out-of-range values clamped; "
        "hsl()/hsla() with deg, turn or rad hues; the named colours the tests use and 'transparent'; "
        "case-insensitive. Channels and alpha×255 round to the nearest integer, halves up. Return null for "
        "anything a browser rejects. The HUD calls Parse every frame, so each distinct string must be parsed "
        "only once (ParseCount counts real parses)." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_css_color",
    editable_files=["src/Fastengine/CssColor.cs"],
    context_files=["tests/FastengineTests/CssColorTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_VIEW_MATH = Task(
    id="fe_view_math",
    difficulty=5,
    description=(
        "Implement src/Fastengine/ViewMath.cs for a native port of a browser game (fastengine spec A12 and D10): "
        "fit the fixed-size render into a window of any size (letterboxed, centred), map a window point back to "
        "the game's CSS pixels through the same rectangle and the UI scale, step through the browser's zoom levels "
        "from whatever zoom is saved, CSS's 'ease' timing function exactly, and a CSS opacity transition that runs "
        "and reverses like the browser's. The comments in the file are the specification." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_view_math",
    editable_files=["src/Fastengine/ViewMath.cs"],
    context_files=["tests/FastengineTests/ViewMathTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"Transition_TurnedAroundMidway": 2.0, "Mouse_MapsBack": 2.0},
)

FE_SOCKET_URLS = Task(
    id="fe_socket_urls",
    difficulty=3,
    description=(
        "Implement src/Fastengine/SocketUrls.cs (fastengine spec E10): SocketUrl.With sets or removes one query "
        "parameter of a socket URL, and UpdateNotice turns a server's 'protocol N required' refusal into the "
        "download page on the same origin and the line shown to the player. The comments in the file are the "
        "specification; Log is in src/Fastengine/Log.cs." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_socket_urls",
    editable_files=["src/Fastengine/SocketUrls.cs"],
    context_files=["src/Fastengine/Log.cs", "tests/FastengineTests/SocketUrlsTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_FLEX_WRAP = Task(
    id="fe_flex_wrap",
    difficulty=3,
    description=(
        "src/Fastengine/FlexLayout.cs ports a CSS flex row that wraps (display: flex; flex-wrap: wrap) for the "
        "native HUD, and it is wrong (fastengine spec D10: the top bar's second line sat too high). Make WrapRow "
        "lay items out exactly as a browser does for flex-direction: row, flex-wrap: wrap, row-gap, column-gap, "
        "justify-content (flex-start, center, space-between, flex-end) and align-items (flex-start, center, "
        "flex-end), with items that neither grow nor shrink. The tests compare with Chromium's own layout."
        + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_flex_wrap",
    editable_files=["src/Fastengine/FlexLayout.cs"],
    context_files=["tests/FastengineTests/FlexLayoutTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_RENDER_ORDER = Task(
    id="fe_render_order",
    difficulty=5,
    description=(
        "Implement RenderOrder.Build in src/Fastengine/RenderOrder.cs (fastengine spec B06) so that the native "
        "renderer draws in exactly the order three r162's WebGLRenderer does: which list each visible mesh goes to, "
        "and the order inside each list, for every kind of object three draws (meshes, lines, points, sprites, "
        "multi-material meshes), including what it leaves out (frustum culling, layers, hidden objects and materials). "
        "The current code is a first port that sorts transparent meshes by distance from the camera. "
        "js/three-r162-renderlist.js is three's own render path, verbatim: not all of it applies to this port. "
        "Matrices are column-major as three stores them." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_render_order",
    editable_files=["src/Fastengine/RenderOrder.cs"],
    context_files=["js/three-r162-renderlist.js", "tests/FastengineTests/RenderOrderTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_OBJECT3D = Task(
    id="fe_object3d",
    difficulty=5,
    description=(
        "Finish src/Fastengine/Object3D.cs (fastengine spec B02): WorldMatrix must be three r162's matrixWorld (the "
        "parent's world matrix composed with the local one) and LookAt must turn the object exactly as three's "
        "Object3D.lookAt does, cameras included, inside rotated parents, and in the degenerate cases three handles. "
        "Rotation stays an Euler XYZ. three's own code is in js/three-r162-object3d.js; the comments in the file say "
        "how System.Numerics matrices map to three's." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_object3d",
    editable_files=["src/Fastengine/Object3D.cs"],
    context_files=["js/three-r162-object3d.js", "tests/FastengineTests/Object3DTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_ICO_WRITER = Task(
    id="fe_ico_writer",
    difficulty=4,
    description=(
        "Implement src/Fastengine/IconFile.cs (fastengine spec A14): the game's icon is drawn in code and must become "
        "the exe's icon in a win-x64 build cross-built on Linux, with no image library. Png encodes RGBA pixels, Ico "
        "packs PNGs into an .ico, FindPngs finds them again inside a built exe. The comments in the file are the "
        "specification." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_ico_writer",
    editable_files=["src/Fastengine/IconFile.cs"],
    context_files=["tests/FastengineTests/IconFileTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"Ico_HeaderAndEntries": 2.0, "FindPngs_InsideAnExe": 2.0},
)

FE_BASH_PACKAGE = Task(
    id="fe_bash_package",
    difficulty=2,
    description=(
        "scripts/package.sh zips the last build of each target of a game for release (fastengine spec F10). "
        "Asked for a target that was never built, it exits without a word under set -euo pipefail, and "
        "'package.sh <game> linux64,win64' (the comma list build.sh takes) is treated as one target. Fix it: "
        "targets come as separate arguments, a comma list, or both; a target with no build folder or no "
        "stamped version must print the script's own 'no stamped <target> build of <game>; run "
        "scripts/build.sh <game> <target>' to stderr and exit 1. Everything else stays as the comments say."
    ),
    subdir="fe_bash_package",
    editable_files=["scripts/package.sh"],
    context_files=["tests/test_package.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=120,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"never_built_fails_loudly": 2.0},
)

FE_I18N = Task(
    id="fe_i18n",
    difficulty=2,
    description=(
        "Fix src/Fastengine/I18n.cs (fastengine spec D08) so the native client's text matches the browser's: "
        "CarrierDominion's own client/i18n.js is in js/i18n.js and is the reference, with the game's catalogues next "
        "to it. Language choice, fallbacks, how placeholders are filled, the OS language on Linux, the catalogue URL "
        "and logging a missing key once are all specified in the file's comments." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_i18n",
    editable_files=["src/Fastengine/I18n.cs"],
    context_files=["js/i18n.js", "tests/FastengineTests/I18nTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"T_MatchesTheBrowser": 2.0},
)

FE_SESSION_RULES = Task(
    id="fe_session_rules",
    difficulty=4,
    description=(
        "Implement the connection policy in src/Fastengine/Session.cs (fastengine spec E03, E04, E06): which "
        "refusals, kicks and close codes end reconnecting and which retry, a seat token per server that spectators "
        "never send, and a stall metric that a reconnect does not trip. The comment above the class is the "
        "specification; the current code is a first draft that always reconnects." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_session_rules",
    editable_files=["src/Fastengine/Session.cs"],
    context_files=["tests/FastengineTests/SessionTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_OUTPUT_COLOR = Task(
    id="fe_output_color",
    difficulty=4,
    description=(
        "Fix src/Fastengine/OutputColor.cs (fastengine spec B08/B11): it must give, channel for channel, the colour "
        "three r162 writes at the end of an unlit fragment: tone mapping (none, Linear, Reinhard, ACES Filmic, with "
        "exposure), sRGB encoding, and Fog or FogExp2, each only where three applies it (screen or render target, the "
        "material's toneMapped and fog flags). The tests compare with pixels three itself rendered. three's own GLSL "
        "and the code that sets its defines and uniforms are in js/three-r162-output.glsl.txt." + FASTENGINE_CONSTRAINTS
    ),
    subdir="fe_output_color",
    editable_files=["src/Fastengine/OutputColor.cs"],
    context_files=["js/three-r162-output.glsl.txt", "tests/FastengineTests/OutputColorTests.cs", "src/Fastengine/Fastengine.csproj"],
    test_cmd=["dotnet", "test", "--verbosity", "normal"],
    test_timeout=180,
    setup_cmd=["dotnet", "restore"],
    setup_timeout=180,
    num_ctx=24576,
    min_predict=12000,
)

FE_BASH_STAMP = Task(
    id="fe_bash_stamp",
    difficulty=2,
    description=(
        "scripts/version.sh prints the version a fastengine build is stamped with (fastengine spec F01), and it is "
        "wrong: builds of edited game code are not marked -dirty, and a repo without commits breaks it. Fix it so "
        "it does what its header says, for every kind of change and every way the game repo can be given."
    ),
    subdir="fe_bash_stamp",
    editable_files=["scripts/version.sh"],
    context_files=["tests/test_version.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=120,
    num_ctx=24576,
    min_predict=12000,
)

FE_BASH_JOB = Task(
    id="fe_bash_job",
    difficulty=3,
    description=(
        "scripts/job.sh is the box's build job (fastengine spec H05/H07). Two incidents: its lane folder outlives "
        "the run, so the second run's output held the first run's zips and log; and one night the clone failed, "
        "yet the job went on and published a build of an old checkout. Rewrite it to keep the contract in its "
        "header comment."
    ),
    subdir="fe_bash_job",
    editable_files=["scripts/job.sh"],
    context_files=["tests/test_job.py"],
    test_cmd=["python3", "-m", "pytest", "tests/", "-v", "--tb=short"],
    test_timeout=180,
    num_ctx=24576,
    min_predict=12000,
    test_weights={"second_run_in_the_same_lane": 2.0, "missing_commit_builds_nothing": 2.0},
)

# Rust tasks from bj-engine (the fleet's Rust/Bevy native clients), from its incident list (2026-11-14): each task is a
# small std-only crate graded by `cargo test --offline`; fixtures are captured game data or the browser's own output.
RUST_CONSTRAINTS = (
    " Rust 2021, standard library only: the crate has no dependencies and builds offline. Keep the public API the tests "
    "use."
)
RUST_TEST = ["cargo", "test", "--offline", "--", "--test-threads=1"]


def _rust_task(id: str, difficulty: int, description: str, editable: str, context: list[str], **kw) -> Task:
    return Task(
        id=id,
        difficulty=difficulty,
        description=description + RUST_CONSTRAINTS,
        subdir=id,
        editable_files=[editable],
        context_files=context + ["Cargo.toml"],
        test_cmd=RUST_TEST,
        test_timeout=300,
        requires=("cargo",),
        num_ctx=24576,
        min_predict=12000,
        **kw,
    )


RS_TICK_COALESCE = _rust_task(
    "rs_tick_coalesce", 3,
    "Fix src/ticks.rs, the native client's input clock. The browser sends input from setInterval(50) and the server "
    "keeps one input per tick; after a frame hitch this port caught up on every missed tick in a burst, which the "
    "browser never does. The comment at the top is the specification.",
    "src/ticks.rs", ["tests/ticks.rs"],
)
RS_FIXED_MOVEMENT = _rust_task(
    "rs_fixed_movement", 5,
    "src/fixed.rs is a first Rust port of the game's fixed-point helpers, movement integrator and seeded xorshift "
    "(js/fixedmath.mjs, js/movement.mjs, js/rng.mjs). The server runs the JavaScript, so the port must give the same "
    "integers for every input, or players rubber-band; the tests replay thousands of steps the JavaScript computed. "
    "Make it match the JavaScript bit for bit.",
    "src/fixed.rs", ["js/fixedmath.mjs", "js/movement.mjs", "js/rng.mjs", "js/const.mjs", "tests/parity.rs"],
)
RS_BURST_DRAIN = _rust_task(
    "rs_burst_drain", 5,
    "Fix src/burst.rs: at x16 time compression several CarrierDominion snapshots arrive between two rendered frames. "
    "Only the newest view is drawn, but every snapshot's events must be kept, in order; the first cut lost them, and "
    "decoded every snapshot in full. The comment above drain is the specification; the frames in the tests are "
    "captured from the game.",
    "src/burst.rs", ["src/wire.rs", "src/json.rs", "tests/burst.rs"],
)
RS_DEMULTIPLY = _rust_task(
    "rs_demultiply", 5,
    "src/fast.rs converts a canvas from premultiplied to straight alpha, a measured hotspot in bj-engine's HUD. Make "
    "it at least twice as fast as the canvas's own conversion in src/slow.rs on a typical HUD canvas without changing "
    "a single output byte for any valid pixel.",
    "src/fast.rs", ["src/slow.rs", "tests/demultiply.rs"],
)
RS_BAYER = _rust_task(
    "rs_bayer", 2,
    "Fix src/dither.rs, the CPU twin of the pixel-art styles' ordered-dither pass: it must agree with the GPU pass "
    "pixel for pixel. The comment at the top is the specification.",
    "src/dither.rs", ["tests/dither.rs"],
)
RS_AUDIO_RAMPS = _rust_task(
    "rs_audio_ramps", 5,
    "Implement src/param.rs, a native Web Audio AudioParam for bj-engine's synth: a cue rendered natively must match "
    "the browser's render sample for sample. The comment at the top is the specification; the tests compare with "
    "samples Chromium's own Web Audio rendered.",
    "src/param.rs", ["tests/chromium.rs"],
)
RS_NET_SESSION = _rust_task(
    "rs_net_session", 5,
    "Implement the reconnect policy in src/session.rs (bj-engine's WebSocket client as a state machine): backoff, "
    "final close codes, refused upgrades, a seat token per server and abandoned attempts. The comment at the top is "
    "the specification; the current code reconnects after a second whatever happened.",
    "src/session.rs", ["tests/session.rs"],
)
RS_ECS_FRAME = _rust_task(
    "rs_ecs_frame", 3,
    "src/game.rs holds three CarrierDominion client systems on a minimal Bevy-like ECS (src/ecs.rs, read-only). Each "
    "one is wrong on screen although it looks right in isolation. Fix them so the frame the renderer gets is right.",
    "src/game.rs", ["src/ecs.rs", "tests/frame.rs"],
)
RS_PICK_SEA = _rust_task(
    "rs_pick_sea", 5,
    "Fix src/pick.rs, the native CarrierDominion client's sea picking: a click must land where three.js's Raycaster "
    "puts it in the browser (the comment at the top says how the browser does it). The tests replay picks captured from "
    "the browser.",
    "src/pick.rs", ["tests/picks.rs"],
)
RS_WGSL_LAMBERT = Task(
    id="rs_wgsl_lambert",
    difficulty=4,
    description=(
        "shaders/lambert.wgsl is bj-engine's MeshLambertMaterial pass in WGSL, ported from an old three.js lighting "
        "setup. Fix it so every lighting case renders what three r162 draws (physical light units, colours in linear "
        "space, sRGB output); shaders/three-r162-lambert.txt has the relevant parts of three. The harness (src/lib.rs) "
        "renders it with wgpu on Vulkan (Mesa's lavapipe without a GPU). Keep the uniform layout and the entry points; "
        "WGSL as wgpu 30 (naga) accepts it."
    ),
    subdir="rs_wgsl_lambert",
    editable_files=["shaders/lambert.wgsl"],
    context_files=["shaders/three-r162-lambert.txt", "src/lib.rs", "tests/lambert.rs"],
    test_cmd=RUST_TEST,  # wgpu builds in the work dir each run (~15-60 s): a shared target dir reused stale binaries
    test_timeout=900,
    requires=("cargo",),
    num_ctx=24576,
    min_predict=12000,
)
# img2three (docs/img2threejs-test-plan.md): a procedural Three.js model from an image (vision) or from a text description
# (_spec: the drawing's SVG source, or a dimensioned spec). Graded by task_data/_shared/ThreeScorer/score.mjs: flat-colour
# orthographic views against the reference's (the h291 drawings; Claude's Spitfire build via the img2threejs skill).
# References are not in git: setup-img2three.sh copies them from ~/GIT/imagemodels.
_I2T_CONTRACT = (
    "Write src/createModel.ts: `export function createModel(): THREE.Object3D`, TypeScript, importing only 'three' (0.187; "
    "'three/examples/jsm/...' addons are allowed). Build everything in code: geometry, materials and colours (a CanvasTexture "
    "drawn in code is fine; no image files, URLs or downloads). +Y is up, the object's front faces +Z, real size in metres, "
    "centred on the origin. Leave out the background and any ground shadow. The tests render the model in orthographic views "
    "with flat colours (each material's colour or map, no lighting) and compare the silhouette and colours with the reference "
    "({views}); they also check that it has real depth (no flat cut-out) and that it type-checks (tsc, not strict). "
)
_I2T_WEIGHTS = {"silhouette": 2.0, "colour": 1.0, "has_depth": 1.0, "builds_and_renders": 1.0, "typecheck": 0.5}


def _i2t(subject: str, what: str, level: int, spec: str | None, views: str, suffix: str = "_spec") -> Task:
    tid = f"i2t_{subject}" + (suffix if spec else "")
    if spec:
        source = f"Build a procedural Three.js model of {what}, described by {spec} (read-only context; no image is given). "
    else:
        source = f"Build a procedural Three.js model of {what} in the attached image (reference/reference.png). "
    return Task(
        id=tid,
        difficulty=level,
        description="img2three: " + source + _I2T_CONTRACT.format(views=views),
        subdir=tid,
        editable_files=["src/createModel.ts"],
        context_files=[spec.split()[0]] if spec else [],
        test_cmd=["python3", "-m", "pytest", "tests", "-v", "--tb=short"],
        test_timeout=600,
        num_ctx=32768,
        min_predict=16000,
        model_timeout=1800,
        requires=("node",),
        needs_files=("reference/ref-views.json",) + ((spec.split()[0],) if spec else ("reference/reference.png",)),
        images=() if spec else ("reference/reference.png",),
        test_weights=_I2T_WEIGHTS,
    )


_DRAWING = "reference/drawing.svg (a front elevation of a game asset: 768 x 768 px, the first rect is the background and the first ellipse the ground shadow)"
_SPITFIRE = ("the Supermarine Spitfire Mk IX (MH434, codes ZD-B) in level flight with wings level and the landing gear "
             "retracted (the photo shows it banked; build it level); its nose faces +Z and its port (left) wing +X")
_FRONT = "the front view, against the drawing"
_THREE_VIEWS = "front, side and top views, against a reference build"
IMG2THREE_TASKS = [
    _i2t("well", "the well (a game asset drawing)", 3, None, _FRONT),
    _i2t("stall", "the market stall (a game asset drawing)", 3, None, _FRONT),
    _i2t("lamp_post", "the street lamp post (a game asset drawing)", 3, None, _FRONT),
    _i2t("spitfire", _SPITFIRE, 5, None, _THREE_VIEWS),
    _i2t("well", "a well", 3, _DRAWING, _FRONT),
    _i2t("stall", "a market stall", 3, _DRAWING, _FRONT),
    _i2t("lamp_post", "a street lamp post", 3, _DRAWING, _FRONT),
    _i2t("spitfire", _SPITFIRE, 5, "reference/spec.json (dimensions, shapes and markings, taken from a reference build)", _THREE_VIEWS),
]
# Blender variant (2026-12-01): the same inputs, but the model writes model.py, a build() with Blender's Python API (bpy), and
# tools/run_blender.py exports it as glTF for the same scorer. Hypothesis: bpy's operators (curves, lofts, bevel, boolean,
# subdivision, skin) make the geometry the local models get wrong in raw Three.js (the well's roof, the Spitfire's fuselage) easy.
_BPY_CONTRACT = (
    "Write model.py: a `build()` that builds the object with Blender 5.3's Python API (bpy; bmesh, math and mathutils allowed) "
    "in the empty scene it is given. Blender's axes: Z up, the object's front faces -Y (Blender's front view), real size in "
    "metres, centred on the origin. Colours: one material per colour with the Principled BSDF's Base Color (use the "
    "hex_color()/material() helpers in model.py: Base Color is linear, SVG/CSS hex is sRGB); no image textures, no file I/O, "
    "no export (tools/run_blender.py exports glTF with Y up and modifiers applied). Leave out the background and any ground "
    "shadow. The tests run Blender headless, render the glTF in orthographic views with flat colours (each material's base "
    "colour, no lighting) and compare the silhouette and colours with the reference ({views}), and check that the model has "
    "real depth (no flat cut-out). docs/bpy-api.txt lists Blender 5.3's real operator and modifier signatures: use only "
    "calls and keyword names that exist there or in standard bpy. "
)
_BPY_WEIGHTS = {"silhouette": 2.0, "colour": 1.0, "has_depth": 1.0, "builds_and_renders": 1.0, "blender_build": 0.5}


def _i2t_bpy(subject: str, what: str, level: int, spec: str, views: str, suffix: str) -> Task:
    tid = f"i2t_{subject}{suffix}"
    return Task(
        id=tid,
        difficulty=level,
        description=f"img2three (Blender): Build a model of {what}, described by {spec} (read-only context; no image is given). "
                    + _BPY_CONTRACT.format(views=views),
        subdir=tid,
        editable_files=["model.py"],
        context_files=[spec.split()[0], "docs/bpy-api.txt", "tools/run_blender.py"],
        test_cmd=["python3", "-m", "pytest", "tests", "-v", "--tb=short"],
        test_timeout=900,
        num_ctx=32768,
        min_predict=16000,
        model_timeout=1800,
        requires=("node", "blender"),
        needs_files=("reference/ref-views.json", spec.split()[0]),
        test_weights=_BPY_WEIGHTS,
    )


# Two-stage path (2026-12-01): stage 1 `i2t-svg-stage.sh` (Unlimited-SVG traces the reference picture as an SVG), stage 2 these
# tasks, a coder model building the 3D model from that generated SVG; scored like the others.
_TRACED = ("reference/drawing.svg (an SVG traced from the reference picture by an image-to-SVG model; a front view, possibly "
           "with the background and shadows traced too, which are not part of the object)")
IMG2THREE_VIASVG_TASKS = [
    _i2t("well", "a well", 3, _TRACED, _FRONT, "_viasvg"),
    _i2t("stall", "a market stall", 3, _TRACED, _FRONT, "_viasvg"),
    _i2t("lamp_post", "a street lamp post", 3, _TRACED, _FRONT, "_viasvg"),
    _i2t("spitfire", _SPITFIRE + "; the SVG is traced from a photo of it banked in flight", 5, _TRACED, _THREE_VIEWS, "_viasvg"),
]
_SPITFIRE_BPY = _SPITFIRE.replace("its nose faces +Z and its port (left) wing +X", "its nose faces -Y and its port (left) wing +X")
IMG2THREE_BPY_TASKS = [
    _i2t_bpy("well", "a well", 3, _DRAWING, _FRONT, "_spec_bpy"),
    _i2t_bpy("stall", "a market stall", 3, _DRAWING, _FRONT, "_spec_bpy"),
    _i2t_bpy("lamp_post", "a street lamp post", 3, _DRAWING, _FRONT, "_spec_bpy"),
    _i2t_bpy("spitfire", _SPITFIRE_BPY, 5, "reference/spec.json (dimensions, shapes and markings, taken from a reference build; "
             "its frame is z = 4.56 - s with +Z forward, port +X: in Blender the nose goes to -Y (y = s - 4.56), port stays +X, up is Z)", _THREE_VIEWS, "_spec_bpy"),
    _i2t_bpy("well", "a well", 3, _TRACED, _FRONT, "_viasvg_bpy"),
    _i2t_bpy("stall", "a market stall", 3, _TRACED, _FRONT, "_viasvg_bpy"),
    _i2t_bpy("lamp_post", "a street lamp post", 3, _TRACED, _FRONT, "_viasvg_bpy"),
    _i2t_bpy("spitfire", _SPITFIRE_BPY + "; the SVG is traced from a photo of it banked in flight", 5, _TRACED, _THREE_VIEWS, "_viasvg_bpy"),
]

RUST_TASKS = [RS_TICK_COALESCE, RS_FIXED_MOVEMENT, RS_BURST_DRAIN, RS_DEMULTIPLY, RS_BAYER, RS_AUDIO_RAMPS, RS_NET_SESSION, RS_ECS_FRAME,
              RS_PICK_SEA, RS_WGSL_LAMBERT]

# Multiple-choice diagnosis questions from the Unity builder's incident list
# (task_data/gamedev_diag): the model writes the letter of the best answer, graded against a
# salted hash so an export does not carry the key. (question id, difficulty from that list)
_GAMEDEV_DIAG = [
    ("ws_abort", 4), ("emission_keyword", 4), ("emission_hdr", 4), ("gamma_project", 3),
    ("lambert_shader", 4), ("mirror_scene", 4), ("unity_licence", 2), ("signin_url", 2),
    ("timeout_ignored", 3), ("pkill_self", 2), ("headless_segfault", 4), ("linux_receive_stall", 5),
    ("float_rubberband", 1), ("wire_codes", 2), ("css_border_tint", 2),
    ("wsl_mirrored_localhost", 2), ("mirror_audit", 4),
    # added 2026-10-12, harder (the first 17 were too easy at the top: four models scored 17/17)
    ("winding_not_lighting", 5), ("shader_linear_output", 5), ("css_alpha_linear", 4), ("white_flash_shot", 3),
]


def _diag_task(qid: str, difficulty: int, subdir: str = "gamedev_diag", prefix: str = "diag",
               topic: str = "porting a browser game to Unity") -> Task:
    return Task(
        id=f"{prefix}_{qid}",
        difficulty=difficulty,
        description=(
            f"Answer the multiple-choice question in questions/{qid}.md about {topic}. "
            f"Write only the letter (A-E) of the best answer to answers/{qid}.txt."
        ),
        subdir=subdir,
        editable_files=[f"answers/{qid}.txt"],
        context_files=[f"questions/{qid}.md"],
        test_cmd=["python3", "-m", "pytest", "tests/", "-q", "-k", qid],
        test_timeout=30,
        num_ctx=16384,
        min_predict=8000,
    )


GAMEDEV_DIAG_TASKS: list[Task] = [_diag_task(q, d) for q, d in _GAMEDEV_DIAG]

# The same format for fastengine, the second build engine (C# .NET 10 on Raylib-cs with a three.js-shaped scene
# graph), from its specs/llm_evaluation_tasks.md (2026-10-12): task_data/fastengine_diag.
_FASTENGINE_DIAG = [
    ("libraylib_publish", 2), ("fill_culling", 3), ("mirror_target", 5), ("rt_premultiplied", 3),
    ("port_browser", 3), ("font_fallback", 3), ("smart_app_control", 3), ("corrections_noise", 4),
    ("force_push_clones", 4), ("systemd_expand", 4),
    # added 2026-10-13 from the grown spec
    ("winexe_lcid", 2), ("rid_lockfile_dirty", 2), ("worktree_selflink", 1), ("height_queries", 2),
    ("aot_cross_publish", 2), ("quality_tier", 2), ("clean_windows_gap", 3), ("clone_unchecked", 2),
]
FASTENGINE_DIAG_TASKS: list[Task] = [
    _diag_task(q, d, "fastengine_diag", "fdiag", "porting a browser game to a C# engine on Raylib-cs (fastengine)")
    for q, d in _FASTENGINE_DIAG
]

BUILTIN_TASKS: list[Task] = [
    CSV_NORDIC_PROPERTY,
    NODE_SLUGIFY,
    PYTHON_SAFE_DIV,
    DOTNET_SAS,
    NODE_CSV_PARSER,
    PYTHON_LRU_CACHE,
    PYTHON_LFU_CACHE,
    PYTHON_MINHEAP,
    PYTHON_MULTIFILE_RENAME,
    NODE_MEMOIZE_BUG,
    PYTHON_LEDGER_BUG,
    PYTHON_EXPR_EVAL,
    PYTHON_DIJKSTRA,
    PYTHON_HASHMAP,
    PYTHON_TOKENIZER,
    NODE_DEBOUNCE,
    PYTHON_MERGE_INTERVALS,
    AWK_CSV_STATS,
    JAVA_WORD_FREQ,
    PYTHON_CONFIG_LOADER,
    BASH_PREFLIGHT,
    NODE_EXPRESS_VALIDATION,
    PYTHON_FASTAPI_ENDPOINT,
    CS_COORD_CONVERT,
    CS_COORD_BAM,
    CS_PORT_MOVEMENT,
    CS_PORT_HEIGHTMAP,
    CS_PORT_WEBAUDIO,
    CS_TICK_INTERP,
    CS_WS_ABORT_RECONNECT,
    CS_RECONNECT_POLICY,
    CS_WS_CLIENT,
    CS_PRIMITIVE_COMPOSE,
    CS_INPUT_LAST_PRESSED,
    CS_FAKE_NULL,
    CS_FIXED_TIMESTEP,
    CS_INTERP_ALLOC_FREE,
    CS_CSS_ALPHA_LINEAR,
    CS_TEST_MOVEMENT,
    FE_TEST_CSS_COLOR,
    FE_GL_SCREENSHOT,
    FE_GL_CANVAS_FILL,
    FE_GL_PREMULTIPLIED,
    FE_GL_MIRROR_TARGET,
    FE_GL_LAMBERT,
    FE_GL_SHADOW,
    FE_GL_INSTANCED,
    FE_GL_NESTED,
    FE_GL_SHADER_PORT,
    CS_MESH_WINDING,
    CS_LIGHT_PORT,
    BASH_ACCEPT_MATRIX,
    BASH_TIMEOUT_KILL,
    BASH_KILL_BY_PORT,
    CS_PORT_QR,
    CS_SNAPSHOT_COALESCE,
    CS_PORT_HELM,
    CROSSPLAY_WS_ROUNDTRIP,
    CS_MAIN_THREAD_DISPATCH,
    CS_PROTOCOL_CODEC,
    CS_SNAPSHOT_INTERP,
    CS_PREDICT_RECONCILE,
    NODE_ROOM_AUTHORITY,
    NODE_SEAT_RECONNECT,
    CROSSPLAY_STATEHASH_PARITY,
    NODE_PARATROOPER,
    NODE_PARA_CORE,
    NODE_PARA_TURRET,
    NODE_PARA_ENTITIES,
    NODE_PARA_COMBAT,
    CONTEXT_8K,
    CONTEXT_16K,
    CONTEXT_32K,
    CONTEXT_64K,
    MULTIHOP_FORWARD,
    MULTIHOP_REVERSE,
    DISTRACTOR_NOTES,
    MULTIHOP_CHAIN_5,
    MULTIHOP_CROSS_5,
    CONTEXT_128K,
    CONTEXT_256K,
    *GAMEDEV_DIAG_TASKS,
    *FASTENGINE_DIAG_TASKS,
    FE_THREE_GEOMETRY,
    FE_TTF_METRICS,
    FE_SOLO_SERVER,
    FE_CSS_COLOR,
    FE_VIEW_MATH,
    FE_SOCKET_URLS,
    FE_FLEX_WRAP,
    FE_BASH_PACKAGE,
    FE_RENDER_ORDER,
    FE_OBJECT3D,
    FE_ICO_WRITER,
    FE_I18N,
    FE_SESSION_RULES,
    FE_OUTPUT_COLOR,
    FE_BASH_STAMP,
    FE_BASH_JOB,
    *RUST_TASKS,
    *IMG2THREE_TASKS,
    *IMG2THREE_VIASVG_TASKS,
    *IMG2THREE_BPY_TASKS,
]


# ── ctxcode: coding tasks inside a long, real repository context ───────────────────────────────────────────────────────
# A base task Qwen4 passes reliably, unchanged (same files, tests, reference), with CarrierDominion's own source
# (task_data/_shared/ctxpad, make_pad.reference.py) added as read-only context up to a total prompt of ~64k / 128k / 200k
# tokens. "end": the padding comes first and the task's own context files last (what a long agent session looks like);
# "deep": the task's context files first and the padding after them, so the code the answer depends on sits ~the whole
# context back. Grading is the base task's. Holds the user's private repo source: kept off hosted backends (private=True).
CTXCODE_BASES = ("cs_port_movement", "cs_port_helm", "cs_coord_bam", "node_para_combat")
# ctxcode_hard (2026-12-07): bases Qwen4 passes only about half the time at normal context, so depth can show an effect in partial
# credit; their padding leaves out CarrierDominion files named like the task's own (heightmap.js, noise.js, ...: no second copy).
CTXCODE_HARD_BASES = ("cs_port_heightmap", "crossplay_statehash_parity", "cs_tick_interp", "node_seat_reconnect")
CTXCODE_SIZES = {64: 131072, 128: 196608, 200: 262144}   # prompt size (k tokens) -> num_ctx (room for a 32k+ answer)
CTXPAD_DIR = "_shared/ctxpad"
CHARS_PER_TOKEN = 3.44   # Qwen4's tokenizer on this repo's code prompts (median of 68 gamedev prompts, t113/t122)


def _ctxpad_manifest() -> list[tuple[str, int]]:
    rows = (TASK_DATA_DIR / CTXPAD_DIR / "MANIFEST.txt").read_text(encoding="utf-8").splitlines()[1:]
    return [(p, int(n)) for p, n in (r.split("\t") for r in rows if r)]


def _ctxcode_task(base: Task, size_k: int, placement: str, manifest: list[tuple[str, int]],
                  skip_same_names: bool = False) -> Task:
    base_chars = len(build_prompt(base, TASK_DATA_DIR / base.subdir))
    want = int(size_k * 1000 * CHARS_PER_TOKEN) - base_chars
    own_names = {Path(c).name for c in base.context_files} if skip_same_names else set()
    pad, total = [], 0
    for path, chars in manifest:
        if Path(path).name in own_names:
            continue
        if total >= want:
            break
        pad.append(f"repo/CarrierDominion/{path}")
        total += chars
    ctx = pad + list(base.context_files) if placement == "end" else list(base.context_files) + pad
    return replace(
        base,
        id=f"ctxcode_{base.id}_{size_k}k_{placement}",
        description=base.description + (
            " The context also holds a large part of an unrelated game repository (repo/CarrierDominion/, read-only); "
            "the files this task depends on are the ones named above."),
        context_files=ctx,
        num_ctx=CTXCODE_SIZES[size_k],
        model_timeout=3600,
        shared_files=tuple((f"{CTXPAD_DIR}/carrierdominion/{p.removeprefix('repo/CarrierDominion/')}", p) for p in pad),
        private=True,
    )


def _ctxcode_tasks(by_id: dict[str, Task], bases: tuple[str, ...], skip_same_names: bool = False) -> list[Task]:
    if not (TASK_DATA_DIR / CTXPAD_DIR / "MANIFEST.txt").exists():
        return []
    manifest = _ctxpad_manifest()
    return [_ctxcode_task(by_id[b], k, pl, manifest, skip_same_names) for b in bases for k in CTXCODE_SIZES for pl in ("end", "deep")]


CTXCODE_TASKS = _ctxcode_tasks({t.id: t for t in BUILTIN_TASKS}, CTXCODE_BASES)
CTXCODE_HARD_TASKS = _ctxcode_tasks({t.id: t for t in BUILTIN_TASKS}, CTXCODE_HARD_BASES, skip_same_names=True)
BUILTIN_TASKS += CTXCODE_TASKS + CTXCODE_HARD_TASKS
TASK_MAP: dict[str, Task] = {t.id: t for t in BUILTIN_TASKS}

# Predefined task groups for --task-group.  Each list preserves BUILTIN_TASKS order.
TASK_GROUPS: dict[str, list[str]] = {
    "coding": [
        "csv_nordic_property",
        "node_slugify", "python_safe_div", "dotnet_sas",
        "node_csv_parser",
        "python_lru_cache", "python_lfu_cache", "python_minheap",
        "python_multifile_rename", "node_memoize_bug",
        "python_ledger_bug", "python_expr_eval",
        "python_dijkstra", "python_hashmap", "python_tokenizer",
        "node_debounce", "python_merge_intervals", "awk_csv_stats", "java_word_freq",
    ],
    "l6": [
        "node_para_core", "node_para_turret", "node_para_entities", "node_para_combat",
    ],
    "para": [
        "node_para_core", "node_para_turret", "node_para_entities", "node_para_combat",
    ],
    "l6_full": [
        "node_paratrooper",
    ],
    "spot": [
        "python_safe_div", "node_slugify", "python_lru_cache", "csv_nordic_property",
        "node_csv_parser", "python_tokenizer", "python_expr_eval", "python_hashmap",
        "node_para_core", "node_paratrooper",
    ],
    "context": [
        "context_8k", "context_16k", "context_32k",
        "context_64k", "context_128k", "context_256k",
    ],
    "multihop": [
        "multihop_forward", "multihop_reverse", "distractor_notes",
        "multihop_chain_5", "multihop_cross_5",
    ],
    "web": [
        "python_config_loader",
        "bash_preflight",
        "node_express_validation",
        "python_fastapi_endpoint",
    ],
    "gamedev": [
        "cs_coord_convert", "cs_coord_bam", "cs_port_movement", "cs_port_heightmap", "cs_port_webaudio", "cs_port_qr", "cs_port_helm", "cs_tick_interp", "cs_snapshot_coalesce", "cs_ws_abort_reconnect", "cs_reconnect_policy", "cs_ws_client", "cs_primitive_compose", "cs_input_last_pressed", "cs_fake_null", "cs_mesh_winding", "cs_light_port", "cs_main_thread_dispatch", "cs_protocol_codec", "cs_snapshot_interp",
        "cs_predict_reconcile", "node_room_authority", "node_seat_reconnect",
        "crossplay_statehash_parity", "crossplay_ws_roundtrip", "bash_accept_matrix", "bash_timeout_kill", "bash_kill_by_port",
        "cs_fixed_timestep", "cs_interp_alloc_free", "cs_css_alpha_linear", "cs_test_movement",
    ],
    "gamedev_diag": [t.id for t in GAMEDEV_DIAG_TASKS],
    "fastengine_diag": [t.id for t in FASTENGINE_DIAG_TASKS],
    "rust": [t.id for t in RUST_TASKS],
    "img2three": [t.id for t in IMG2THREE_TASKS],
    "img2three_viasvg": [t.id for t in IMG2THREE_VIASVG_TASKS],
    "img2three_bpy": [t.id for t in IMG2THREE_BPY_TASKS],
    "ctxcode": [t.id for t in CTXCODE_TASKS],
    "ctxcode_hard": [t.id for t in CTXCODE_HARD_TASKS],
    "fastengine_gl": ["fe_gl_screenshot", "fe_gl_canvas_fill", "fe_gl_premultiplied", "fe_gl_mirror_target", "fe_gl_shader_port", "fe_gl_lambert", "fe_gl_shadow", "fe_gl_instanced", "fe_gl_nested"],
    "fastengine": ["fe_three_geometry", "fe_ttf_metrics", "fe_solo_server", "fe_css_color", "fe_view_math", "fe_socket_urls", "fe_flex_wrap", "fe_bash_package", "fe_render_order", "fe_object3d", "fe_ico_writer", "fe_i18n", "fe_session_rules", "fe_output_color", "fe_bash_stamp", "fe_bash_job", "fe_test_css_color"],
}

# Groups left out of a run with no --tasks/--task-group (and so out of compare.sh's default
# totals and Skill levels) until their difficulty levels are validated across models.
OPT_IN_GROUPS: tuple[str, ...] = ("gamedev", "gamedev_diag", "fastengine", "fastengine_diag", "fastengine_gl", "rust", "img2three", "img2three_viasvg", "img2three_bpy", "ctxcode", "ctxcode_hard")
_OPT_IN_IDS = {tid for g in OPT_IN_GROUPS for tid in TASK_GROUPS[g]}
DEFAULT_TASKS: list[Task] = [t for t in BUILTIN_TASKS if t.id not in _OPT_IN_IDS]
