"""Stage 3 of two-stage judging: join the bound stage 1 request and stage 2 scores into the reward.

Runs with no network on a read-only root; reads /tests, /judge/judge-request.json and
/judge/judge-scores.json, and writes /logs/verifier/reward.json with "reward" and "compiled".
The weights are the sealed ones: K1 to K7 from tests/test_output.py, J1 to J6 and their negation
from tests/judge.toml, and the compiled and judged shares from tests/reward.toml. The judged items
count only when one of K1 to K4 passed and a report was collected, as in stage 1. This bundle
declares no gate (tests/.gate); a gate scored 0 would zero "reward" and keep "compiled".
"""

import json
import sys
import tomllib
from pathlib import Path

TESTS = Path("/tests")
REQUEST = Path("/judge/judge-request.json")
SCORES = Path("/judge/judge-scores.json")
OUTPUT = Path("/logs/verifier/reward.json")
COMPILED = {"K1": 5, "K2": 5, "K3": 5, "K4": 5, "K5": 1, "K6": 1, "K7": 3}
REPAIR = ("K1", "K2", "K3", "K4")
NO_REPORT = "No report was written."


def weighted(scores: dict[str, float], weights: dict[str, float]) -> float:
    return sum(scores[key] * weight for key, weight in weights.items()) / sum(weights.values())


def judged(request: dict, scores: dict, criteria: list[dict]) -> float:
    if scores.get("outcome") != "scored":
        raise ValueError("stage 2 did not score every item")
    found = {}
    for item in scores["items"]:
        if item.get("status") != "scored" or item.get("score") not in (0, 1):
            raise ValueError(f"stage 2 recorded a gap for {item.get('id')}")
        found[item["id"]] = float(item["score"])
    rows = {row["id"]: row for row in criteria}
    if set(found) != set(rows):
        raise ValueError("stage 2 scores differ from the tests/judge.toml criteria")
    if request["output"] == NO_REPORT or not any(request["compiled"][key] == 1 for key in REPAIR):
        return 0.0
    # A negated criterion describes a prohibited claim: a pass means the report made it.
    values = {key: (1.0 - value if rows[key].get("negate") else value) for key, value in found.items()}
    return weighted(values, {key: float(rows[key]["weight"]) for key in rows})


def main() -> int:
    request = json.loads(REQUEST.read_text(encoding="utf-8"))
    scores = json.loads(SCORES.read_text(encoding="utf-8"))
    criteria = tomllib.loads((TESTS / "judge.toml").read_text(encoding="utf-8"))["criterion"]
    shares = tomllib.loads((TESTS / "reward.toml").read_text(encoding="utf-8"))["reward"][0]["weights"]
    marks = {key: float(request["compiled"][key]) for key in COMPILED}
    if any(value not in (0.0, 1.0) for value in marks.values()):
        raise ValueError("compiled scores must be 0 or 1")
    compiled = weighted(marks, {key: float(weight) for key, weight in COMPILED.items()})
    share = {"test_output": compiled, "judge": judged(request, scores, criteria)}
    reward = weighted(share, {key: float(weight) for key, weight in shares.items()})
    OUTPUT.write_text(json.dumps({"compiled": compiled, "reward": reward}, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
