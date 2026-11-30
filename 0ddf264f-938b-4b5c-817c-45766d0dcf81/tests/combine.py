"""Stage 3 of two-stage judging for the Pagecraft chain-repair task: stage 1 and 2 scores to a reward.

Runs on the pinned public runtime with no network, a read-only root and the standard library alone. It reads
the bound stage 1 request (/judge/judge-request.json) and stage 2 scores (/judge/judge-scores.json), takes the
compiled weights from tests/test_output.py and the judged weights from tests/judge.toml, and writes
/logs/verifier/reward.json with the root aggregate of tests/reward.toml as `reward` and the compiled share as
`compiled`. Gates, as in stage 1: a note that is absent or blank, or no passing compiled outcome check among
c01-c11, k1, k2, sets `reward` to 0 and keeps `compiled`. A stage 2 gap, a missing or extra item, or a score
outside [0, 1] writes nothing and exits 1, so no reward is claimed. It runs no criterion and calls no model.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tomllib
from pathlib import Path

TESTS = Path("/tests")
REQUEST = Path("/judge/judge-request.json")
SCORES = Path("/judge/judge-scores.json")
OUTPUT = Path("/logs/verifier/reward.json")
NOTE_FRAME = "=== /app/output/note.md ===\n"
OUTCOME = re.compile(r"(c(0[1-9]|1[01])|k[12])_")
# Field names and values of the stage 2 scores record and tests/reward.toml, read from one place.
NAME_FIELD = "name"
ROOT_REWARD = "reward"
OUTCOME_FIELD = "outcome"
STATUS_FIELD = "status"
SCORED = "scored"
REQUEST_DIGEST_FIELD = "requestSha256"
ABSENT_NOTE = "(absent)"
REGISTERED = re.compile(r'^criteria\.\w+\(weight=(\d+), name="(\w+)"\)$', re.MULTILINE)


class CombineError(ValueError):
    pass


def _score(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise CombineError(f"{where} is not a score in [0, 1]")
    return float(value)


def compiled_weights(tests: Path) -> dict[str, int]:
    weights = {name: int(w) for w, name in REGISTERED.findall((tests / "test_output.py").read_text())}
    if not weights:
        raise CombineError("test_output.py registers no compiled criterion")
    return weights


def judged_weights(tests: Path) -> dict[str, int]:
    rows = tomllib.loads((tests / "judge.toml").read_text(encoding="utf-8"))["criterion"]
    if any(row.get("negate") for row in rows):
        raise CombineError("a negated judged criterion has no combine rule here")
    return {str(row["id"]): int(row["weight"]) for row in rows}


def root_weights(tests: Path) -> dict[str, float]:
    rewards = tomllib.loads((tests / "reward.toml").read_text(encoding="utf-8"))["reward"]
    root = next(row for row in rewards if row.get(NAME_FIELD) == ROOT_REWARD)
    return {key: float(value) for key, value in root["weights"].items()}


def judged_scores(scores: dict[str, object], expected: set[str]) -> dict[str, float]:
    items = scores.get("items")
    if scores.get(OUTCOME_FIELD) != SCORED or not isinstance(items, list):
        raise CombineError("stage 2 did not score every item")
    found: dict[str, float] = {}
    for item in items:
        if not isinstance(item, dict) or item.get(STATUS_FIELD) != SCORED:
            raise CombineError("stage 2 recorded a gap")
        identity = str(item.get("id"))
        if identity in found:
            raise CombineError(f"stage 2 scored {identity} twice")
        found[identity] = _score(item.get("score"), f"judged {identity}")
    if set(found) != expected:
        raise CombineError("stage 2 items differ from tests/judge.toml")
    return found


def weighted(scores: dict[str, float], weights: dict[str, int]) -> float:
    return sum(weights[name] * scores[name] for name in weights) / sum(weights.values())


def note_present(output: object) -> bool:
    if not isinstance(output, str) or not output.startswith(NOTE_FRAME):
        raise CombineError("the request output is not the framed note")
    body = output[len(NOTE_FRAME) :].removesuffix("\n")
    return body != ABSENT_NOTE and bool(body.strip())


def combine(tests: Path, request: dict[str, object], scores: dict[str, object]) -> dict[str, float]:
    compiled_w, judged_w = compiled_weights(tests), judged_weights(tests)
    raw = request.get("compiled")
    if not isinstance(raw, dict) or set(raw) != set(compiled_w):
        raise CombineError("the request compiled scores differ from test_output.py")
    compiled = {str(key): _score(value, f"compiled {key}") for key, value in raw.items()}
    judged = judged_scores(scores, set(judged_w))
    shares = {"test_output": weighted(compiled, compiled_w), "judge": weighted(judged, judged_w)}
    root = root_weights(tests)
    if set(root) != set(shares):
        raise CombineError("tests/reward.toml weights name other components")
    reward = sum(root[key] * shares[key] for key in root) / sum(root.values())
    outcome_passed = any(v > 0 for k, v in compiled.items() if OUTCOME.match(k))
    if not note_present(request.get("output")) or not outcome_passed:
        reward = 0.0
    return {"reward": round(reward, 6), "compiled": round(shares["test_output"], 6)}


def main() -> int:
    try:
        raw_request = REQUEST.read_bytes()
        request = json.loads(raw_request)
        scores = json.loads(SCORES.read_text(encoding="utf-8"))
        if scores.get(REQUEST_DIGEST_FIELD) != hashlib.sha256(raw_request).hexdigest():
            raise CombineError("the scores judged another request")
        reward = combine(TESTS, request, scores)
        OUTPUT.write_text(json.dumps(reward, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, KeyError, StopIteration, TypeError, ValueError) as error:
        print(f"combine refused: {error}", file=sys.stderr)
        return 1
    print(json.dumps(reward, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
