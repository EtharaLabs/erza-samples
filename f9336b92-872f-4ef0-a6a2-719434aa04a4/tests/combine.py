#!/usr/local/bin/python3
"""Stage 3 of two-stage judging: combine the stage 1 compiled scores and the stage 2 judged scores.

Runs offline in the pinned public runtime (python:3.12-slim, standard library only) with /tests,
/judge/judge-request.json and /judge/judge-scores.json read-only and /logs/verifier writable. It
applies the aggregation of tests/reward.toml: a weighted mean of the compiled criteria C01 to C09
(weights 39, as tests/test_output.py registers them) and of the judged criteria J01 to J07
(tests/judge.toml weights, 13), weighted 39 to 13. A negated criterion scores 1 when the judge
did not find what it describes. The compiled gate (none of C01 to C05 passed) zeroes the reward.
It always writes compiled, the compiled criteria's weighted mean. It runs no criterion and calls
no model; a stage 2 gap writes no reward.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

TESTS = Path("/tests")
REQUEST = Path("/judge/judge-request.json")
SCORES = Path("/judge/judge-scores.json")
OUTPUT = Path("/logs/verifier/reward.json")
COMPILED_WEIGHTS = {
    "C01": 5, "C02": 5, "C03": 5, "C04": 5, "C05": 5, "C06": 5, "C07": 3, "C08": 3, "C09": 3,
}
GATE = ("C01", "C02", "C03", "C04", "C05")
COMPILED_SHARE, JUDGED_SHARE = 39.0, 13.0


def _score(value: object) -> float:
    if type(value) not in (int, float) or not 0 <= value <= 1:  # type: ignore[operator]
        raise SystemExit(f"combine: score {value!r} is not a number in [0, 1]")
    return float(value)  # type: ignore[arg-type]


def main() -> int:
    request = json.loads(REQUEST.read_text(encoding="utf-8"))
    scores = json.loads(SCORES.read_text(encoding="utf-8"))
    compiled = {item: _score(request["compiled"][item]) for item in COMPILED_WEIGHTS}
    rubric = tomllib.loads((TESTS / "judge.toml").read_text(encoding="utf-8"))["criterion"]
    items = {item.get("id"): item for item in scores.get("items", []) if isinstance(item, dict)}
    judged: dict[str, tuple[float, float]] = {}
    for row in rubric:
        item = items.get(row["id"])
        # Stage 2 writes outcome "scored" only when it scored every item; a gap writes no reward.
        if scores.get("outcome") != "scored" or item is None:
            raise SystemExit(f"combine: stage 2 did not score {row['id']}, so no reward is written")
        passed = _score(item.get("score"))
        judged[row["id"]] = (float(row["weight"]), 1.0 - passed if row.get("negate") else passed)
    compiled_mean = sum(COMPILED_WEIGHTS[k] * v for k, v in compiled.items()) / sum(
        COMPILED_WEIGHTS.values()
    )
    judged_mean = sum(w * v for w, v in judged.values()) / sum(w for w, _ in judged.values())
    reward = (COMPILED_SHARE * compiled_mean + JUDGED_SHARE * judged_mean) / (
        COMPILED_SHARE + JUDGED_SHARE
    )
    if not any(compiled[item] for item in GATE):
        reward = 0.0
    OUTPUT.write_text(
        json.dumps({"compiled": round(compiled_mean, 6), "reward": round(reward, 6)}, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
