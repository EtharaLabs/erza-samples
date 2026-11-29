#!/bin/bash
# Verifier entry point for the Pagecraft chain-repair task.
# Stage 1 of two-stage judging (tests/judge/stages.json). This verifier runs with no network and makes no
# model call. Order: clear stale outputs -> change set of /app/repo vs the pristine defective tree (before
# any restore) -> graded copy with agent pytest config and conftest.py removed -> byte-exact restore of
# protected files, sha256 verified -> note check -> Reward Kit over the compiled criteria alone (no
# --output, so it writes /logs/verifier/reward.json and reward-details.json) -> judge-request.json
# (trinity.judge-request/v1) for stage 2 -> reward gate on the note and on c01-c11, k1, k2.
# The reward written here is the compiled share; stage 3 (tests/combine.py) adds the judged share from the
# stage 2 scores. The gate only ever lowers the reward to 0 with a named reason.
set -euo pipefail

TESTS_DIR="${TESTS_DIR:-/tests}"
APP_DIR="${APP_DIR:-/app}"
LOG_DIR="${LOG_DIR:-/logs/verifier}"
export PAGECRAFT_VERIFIER_STATE="${PAGECRAFT_VERIFIER_STATE:-/tmp/pagecraft-verifier}"
STATE="$PAGECRAFT_VERIFIER_STATE"
PY="${VERIFIER_PYTHON:-python3}"

mkdir -p "$LOG_DIR"
rm -f "/logs/verifier/reward.txt" "$LOG_DIR/reward.json" "$LOG_DIR/reward-details.json" \
      "$LOG_DIR/judge-request.json"
# Fail closed: whatever ends this script, set -e included, a run that wrote no reward scores 0.
# reward.txt carries the same number as the reward key of reward.json.
write_reward_files() {
    [ -s "$LOG_DIR/reward.json" ] || echo "{\"reward\": 0.0}" > "$LOG_DIR/reward.json"
    "$PY" -c 'import json, sys; print(float(json.load(open(sys.argv[1]))["reward"]))' "$LOG_DIR/reward.json" \
        > "/logs/verifier/reward.txt" 2>/dev/null \
        || { echo "{\"reward\": 0.0}" > "$LOG_DIR/reward.json"; echo 0.0 > "/logs/verifier/reward.txt"; }
}
trap write_reward_files EXIT
rm -rf "$STATE"
mkdir -p "$STATE"

fail_closed() {
    # Restore or preparation failure: reward 0 with the reason named.
    "$PY" - "$LOG_DIR" "$1" <<'PYEOF'
import json, sys
from pathlib import Path
log, reason = Path(sys.argv[1]), sys.argv[2]
(log / "reward.json").write_text(json.dumps({"reward": 0.0}, indent=2))
(log / "reward-details.json").write_text(json.dumps({"reward": {"score": 0.0, "fail_closed": reason}}, indent=2))
PYEOF
    echo "verifier failed closed: $1" >&2
    exit 0
}

[ -d "$APP_DIR/repo" ] && [ ! -L "$APP_DIR/repo" ] || fail_closed "missing or non-directory $APP_DIR/repo"

# Pristine defective tree (shipped as a tarball so Reward Kit discovery never imports its .py files).
mkdir -p "$STATE/pristine"
tar -xf "$TESTS_DIR/pristine_defective/repo.tar" -C "$STATE/pristine" || fail_closed "cannot unpack pristine tree"

# 1. Change set of /app/repo against the pristine tree, computed before anything is restored.
"$PY" - "$STATE/pristine/repo" "$APP_DIR/repo" "$STATE/changeset.json" <<'PYEOF' || fail_closed "change set computation failed"
import difflib, fnmatch, hashlib, json, os, stat, sys
from pathlib import Path

pristine, live, out = (Path(a) for a in sys.argv[1:4])
# Build and tool by-products named by the vendored .gitignore; never counted as a change.
IGNORED_DIRS = {"_site", ".pagecraft", "__pycache__", ".pytest_cache", ".venv", "venv", "env",
                "dist", "build", ".eggs", ".git", ".idea", ".vscode", ".mypy_cache", ".ruff_cache"}
IGNORED_GLOBS = ("*.pyc", "*.egg-info", ".DS_Store", "*.swp", "*.swo", "*~")

def ignored(rel: str) -> bool:
    parts = rel.split("/")
    return any(p in IGNORED_DIRS for p in parts) or any(fnmatch.fnmatch(p, g) for p in parts for g in IGNORED_GLOBS)

def walk(root: Path) -> dict:
    entries = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        base = Path(dirpath)
        for name in dirnames + filenames:
            path = base / name
            rel = path.relative_to(root).as_posix()
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                continue
            kind = "link" if stat.S_ISLNK(mode) else ("file" if stat.S_ISREG(mode) else "other")
            if kind == "link":
                digest = "link:" + os.readlink(path)
            elif kind == "file":
                try:
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:
                    # Unreadable agent file (e.g. mode 0600 owned by the agent):
                    # it cannot equal the pristine bytes, so count it as changed.
                    digest = "unreadable"
            else:
                digest = "other"
            entries[rel] = (kind, digest)
    return entries

def text(path: Path) -> list[str]:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
            return []
        return path.read_text(encoding="utf-8").splitlines()
    except (UnicodeDecodeError, OSError):
        return []

before, after = walk(pristine), walk(live)
rows = []
for rel in sorted(before.keys() | after.keys()):
    a, b = before.get(rel), after.get(rel)
    if a == b:
        continue
    if a is None:
        status = "added"
    elif b is None:
        status = "deleted"
    elif a[0] != b[0]:
        status = "type_changed"
    else:
        status = "modified"
    added = []
    if status in {"added", "modified"} and b[0] == "file":
        old = text(pristine / rel) if status == "modified" else []
        added = [l[1:] for l in difflib.unified_diff(old, text(live / rel), lineterm="", n=0)
                 if l.startswith("+") and not l.startswith("+++")]
    unreadable = b is not None and b[1] == "unreadable"
    rows.append({"path": rel, "status": status, "ignored": ignored(rel), "unreadable": unreadable,
                 "added_text": "\n".join(added)[:200_000]})
out.write_text(json.dumps({"entries": rows}, indent=2, sort_keys=True))
print(f"change set: {sum(1 for r in rows if not r['ignored'])} tracked, {sum(1 for r in rows if r['ignored'])} ignored")
PYEOF

# 2. Graded copy: the repository as the agent left it, minus build by-products.
mkdir -p "$STATE/graded"
"$PY" - "$APP_DIR/repo" "$STATE/graded/repo" <<'PYEOF' || fail_closed "cannot copy graded tree"
import shutil, sys

def copy_readable(src, dst):
    # An agent file the verifier cannot read is left out of the graded copy;
    # the change set above already counts it as changed.
    try:
        return shutil.copy2(src, dst)
    except PermissionError:
        print(f"skipped unreadable {src}", file=sys.stderr)
        return dst

shutil.copytree(sys.argv[1], sys.argv[2], symlinks=True, copy_function=copy_readable,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "_site", ".pagecraft", ".venv", ".git"))
PYEOF
GRADED="$STATE/graded/repo"

# Remove agent-written conftest.py files and pytest config overrides from the graded copy.
find "$GRADED" \( -name conftest.py -o -name pytest.ini -o -name .pytest.ini -o -name tox.ini -o -name setup.cfg \) \
    \( -type f -o -type l \) -print -delete || fail_closed "cannot remove pytest overrides"

# 3. Byte-exact restore of protected files from the pristine copy, verified by sha256.
"$PY" - "$STATE/pristine/repo" "$GRADED" "$TESTS_DIR/pristine_defective/PROTECTED.sha256" <<'PYEOF' || fail_closed "protected restore failed or sha256 mismatch"
import hashlib, shutil, sys
from pathlib import Path
pristine, graded, sums = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
expected = {}
for line in sums.read_text().splitlines():
    digest, rel = line.split("  ", 1)
    expected[rel] = digest
tests = graded / "tests"
if tests.is_symlink() or (tests.exists() and not tests.is_dir()):
    tests.unlink()
elif tests.is_dir():
    shutil.rmtree(tests)
for rel, digest in sorted(expected.items()):
    src, dst = pristine / rel, graded / rel
    if hashlib.sha256(src.read_bytes()).hexdigest() != digest:
        sys.exit(f"pristine copy of {rel} does not match its recorded sha256")
    if dst.is_symlink() or dst.is_file():
        dst.unlink()
    elif dst.is_dir():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(src.read_bytes())
    if dst.is_symlink() or not dst.is_file() or hashlib.sha256(dst.read_bytes()).hexdigest() != digest:
        sys.exit(f"restored {rel} failed sha256 verification")
restored = sorted(p.relative_to(graded).as_posix() for p in tests.rglob("*") if p.is_file())
if restored != sorted(r for r in expected if r.startswith("tests/")):
    sys.exit("restored tests/ tree differs from the pristine protected set")
print(f"restored {len(expected)} protected files")
PYEOF

# 4. Note check: a missing, non-regular or whitespace-only note closes the reward gate in step 7.
# The judge request is still written (it frames such a note as absent or blank), so stage 3 also scores it 0.
NOTE="$APP_DIR/output/note.md"
note_ok=0
if [ -f "$NOTE" ] && [ ! -L "$NOTE" ]; then
    "$PY" - "$NOTE" <<'PYEOF' && note_ok=1
import sys
from pathlib import Path
try:
    body = Path(sys.argv[1]).read_bytes()
except OSError:
    sys.exit(1)
sys.exit(0 if body.decode("utf-8", errors="replace").strip() else 1)
PYEOF
fi

# 5. Compiled score. No model call: Reward Kit scores only the compiled criteria of test_output.py, through
# the compiled-only layout, and writes /logs/verifier/reward.json and reward-details.json (no --output).
rewardkit "${COMPILED_DIR:-/opt/grader/compiled}" || fail_closed "compiled rewardkit exited non-zero"

# 6. Stage 1 judge request (trinity.judge-request/v1): every value tests/judge/stages.json pins, the prompt of
# tests/judge/prompt.md, each tests/judge.toml criterion with the known controls of tests/judge_controls.json,
# the framed note as the solver output, and the compiled score of every compiled criterion.
"$PY" - "$TESTS_DIR" "$NOTE" "$LOG_DIR" <<'PYEOF' || fail_closed "judge request could not be written"
import json, sys, tomllib
from pathlib import Path
tests, note, log = (Path(a) for a in sys.argv[1:4])
BOUND = 4 * 1024 * 1024
PINNED = ("provider", "model", "temperature", "seed", "trials", "passLabel")

def framed(text: str) -> str:
    return f"=== /app/output/note.md ===\n{text}\n"

def rows(node):
    if isinstance(node, dict):
        if isinstance(node.get("criteria"), list):
            yield from node["criteria"]
        for value in node.values():
            yield from rows(value)
    elif isinstance(node, list):
        for value in node:
            yield from rows(value)

stages = json.loads((tests / "judge/stages.json").read_text(encoding="utf-8"))
prompt = (tests / "judge/prompt.md").read_text(encoding="utf-8")
rubric = tomllib.loads((tests / "judge.toml").read_text(encoding="utf-8"))["criterion"]
controls = json.loads((tests / "judge_controls.json").read_text(encoding="utf-8"))["controls"]
if note.is_file() and not note.is_symlink():
    with note.open("rb") as handle:
        body = handle.read(BOUND).decode("utf-8", errors="replace")
else:
    body = "(absent)"
compiled = {}
for row in rows(json.loads((log / "reward-details.json").read_text(encoding="utf-8"))):
    name, value = row.get("name"), row.get("value")
    if not isinstance(name, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
        sys.exit("a compiled criterion has no name or numeric score")
    compiled[name] = min(float(value), compiled.get(name, float(value)))
if len(compiled) != 16:
    sys.exit(f"expected 16 compiled criteria, found {len(compiled)}")
known = [
    {"caseId": c["caseId"], "referenceLabel": c["referenceLabel"], "output": framed(c["note"])}
    for c in controls
]
request = {key: stages[key] for key in PINNED} | {
    "schemaVersion": "trinity.judge-request/v1",
    "prompt": prompt,
    "items": [{"id": r["id"], "criterion": r["description"], "controls": known} for r in rubric],
    "output": framed(body),
    "compiled": compiled,
}
text = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
(log / "judge-request.json").write_text(text + "\n", encoding="utf-8")
print(f"judge request: {len(request['items'])} judged items, {len(compiled)} compiled scores")
PYEOF

# 7. Reward gate on the compiled share: a failed note check, or no passing compiled outcome check among
# c01-c11, k1, k2, sets the reward key to 0 and records the reason; r1-r3 never keep the gate open. A details
# file that cannot be read, or that names fewer than all of c01-c11, k1, k2, fails closed.
"$PY" - "$LOG_DIR" "$note_ok" <<'PYEOF' || fail_closed "gate_input_unreadable"
import json, re, sys
from pathlib import Path
log, note_ok = Path(sys.argv[1]), sys.argv[2] == "1"
details = json.loads((log / "reward-details.json").read_text())
main = json.loads((log / "reward.json").read_text())
outcome = re.compile(r"(c(0[1-9]|1[01])|k[12])_")
seen = {}

def walk(node):
    if isinstance(node, dict):
        for c in node.get("criteria") or []:
            if isinstance(c, dict) and isinstance(c.get("name"), str) and outcome.match(c["name"]):
                seen[c["name"]] = float(c.get("value", 0.0))
        for value in node.values():
            walk(value)
    elif isinstance(node, list):
        for value in node:
            walk(value)

walk(details)
if len(seen) != 13 or "reward" not in main:
    sys.exit("reward-details.json does not name all of c01-c11, k1, k2, or reward.json has no reward key")
reason = None if note_ok else "note_missing_or_empty"
if reason is None and not any(v > 0 for v in seen.values()):
    reason = "no_outcome_check_passed"
if reason is not None:
    main["reward"] = 0.0
    details["gate"] = {"closed": True, "reason": reason}
    (log / "reward.json").write_text(json.dumps(main, indent=2))
    (log / "reward-details.json").write_text(json.dumps(details, indent=2))
    print(f"reward gate closed: {reason}", file=sys.stderr)
PYEOF
