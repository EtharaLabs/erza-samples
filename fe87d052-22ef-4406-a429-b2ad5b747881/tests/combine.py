"""Stage 3 of two-stage judging: combine the stage 1 request and the stage 2 scores into the reward.

Runs with no network on the pinned runtime, with /tests, /judge/judge-request.json and
/judge/judge-scores.json read-only and /logs/verifier writable. It writes one reward.json holding
`reward` and `compiled`. The reward is the weighted mean that tests/reward.toml declares over the
compiled share (test_output) and the judged share (judge). The judged share is the weighted mean of
the tests/judge.toml criteria, a negated criterion scoring 1 when stage 2 found it not met, and it
counts only when stage 1 marked the run judge_eligible. A gate that scored 0 makes the reward 0. Any
judged item stage 2 left without a score writes no reward.
"""

import json
import sys
import tomllib
from pathlib import Path

TESTS = Path("/tests")
REQUEST = Path("/judge/judge-request.json")
SCORES = Path("/judge/judge-scores.json")
OUT = Path("/logs/verifier/reward.json")
GATES = TESTS / ".gate/judge.toml"
# The request's compiled-score keys stage 1 writes: the compiled share and the judge eligibility flag.
COMPILED_SHARE = "test_output"
ELIGIBLE = "judge_eligible"


def criteria(path: Path) -> list[dict]:
    return tomllib.loads(path.read_text(encoding="utf-8"))["criterion"]


def main() -> int:
    request = json.loads(REQUEST.read_text(encoding="utf-8"))
    scores = json.loads(SCORES.read_text(encoding="utf-8"))
    judged = criteria(TESTS / "judge.toml")
    gates = criteria(GATES) if GATES.exists() else []
    items = {item["id"]: item for item in scores["items"]}
    expected = {row["id"] for row in judged + gates}
    if set(items) != expected or any(item.get("status") != "scored" for item in items.values()):
        print("combine: stage 2 did not score every judged item; no reward", file=sys.stderr)
        return 1
    weights = tomllib.loads((TESTS / "reward.toml").read_text(encoding="utf-8"))["reward"][0]["weights"]
    compiled = float(request["compiled"][COMPILED_SHARE])
    share = 0.0
    if request["compiled"][ELIGIBLE]:
        total = sum(row["weight"] for row in judged)
        met = sum(
            row["weight"] * (1 - items[row["id"]]["score"] if row.get("negate") else items[row["id"]]["score"])
            for row in judged
        )
        share = met / total
    reward = (weights[COMPILED_SHARE] * compiled + weights["judge"] * share) / sum(weights.values())
    if any(items[row["id"]]["score"] == 0 for row in gates):
        reward = 0.0
    OUT.write_text(json.dumps({"compiled": compiled, "reward": reward}, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
