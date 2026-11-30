#!/usr/local/bin/python3 -B
"""Stage 3 combine entry (ADR 0212): stage 1 compiled scores and stage 2 judged scores to the reward.

Runs with no network on the declared runtime, standard library only. Reads /judge/judge-request.json
and /judge/judge-scores.json, and the sealed /tests layout; writes /logs/verifier/reward.json with
`reward` and `compiled`. A stage 2 gap writes nothing and exits 1, so a gap yields no reward.

- compiled: the weighted mean of C01 to C11, weighted as tests/test_output.py registers them.
- judged: the weighted mean of tests/judge.toml criteria; a negated criterion scores 1 - verdict.
- The judged dimension scores 0 when no C01 to C08 passed (the library repairs nothing), and J10,
  which credits the absence of a rejected claim, counts only when one of J01 to J09 is earned.
- reward: tests/reward.toml weights the two dimensions; a failed tests/.gate criterion zeroes
  reward and keeps compiled.
"""

import json
import sys
import tomllib
from pathlib import Path

TESTS = Path("/tests")
REQUEST = Path("/judge/judge-request.json")
SCORES = Path("/judge/judge-scores.json")
OUTPUT = Path("/logs/verifier/reward.json")
# Mirrors the rk.conforms / rk.shipped_tests_pass registrations in tests/test_output.py.
COMPILED_WEIGHTS = {
    "C01": 5, "C02": 5, "C03": 5, "C04": 5, "C05": 1, "C06": 3,
    "C07": 3, "C08": 1, "C09": 1, "C10": 1, "C11": 1,
}
REPAIR = ("C01", "C02", "C03", "C04", "C05", "C06", "C07", "C08")
SUPPORT = tuple(f"J{i:02d}" for i in range(1, 10))
ABSENCE = "J10"


def number(value: object) -> float:
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("a score is not a number in [0, 1]")
    return float(value)


def weighted(scores: dict[str, float], weights: dict[str, float]) -> float:
    return sum(scores[key] * weight for key, weight in weights.items()) / sum(weights.values())


def criteria(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return [row for row in tomllib.loads(path.read_text()).get("criterion") or [] if "id" in row]


def main() -> int:
    request = json.loads(REQUEST.read_text())
    scores = json.loads(SCORES.read_text())
    verdicts: dict[str, float] = {}
    for item in scores.get("items") or []:
        if not isinstance(item, dict) or item.get("status") != "scored":
            print("stage 2 recorded a gap; no reward", file=sys.stderr)
            return 1
        verdicts[str(item["id"])] = number(item["score"])
    compiled = {key: number(request["compiled"][key]) for key in COMPILED_WEIGHTS}
    rows = criteria(TESTS / "judge.toml")
    gates = [str(row["id"]) for row in criteria(TESTS / ".gate/judge.toml")]
    missing = [str(row["id"]) for row in rows if str(row["id"]) not in verdicts]
    missing += [gate for gate in gates if gate not in verdicts]
    if missing:
        print(f"stage 2 scored no {missing}; no reward", file=sys.stderr)
        return 1
    judged = {
        str(row["id"]): 1.0 - verdicts[str(row["id"])] if row.get("negate") else verdicts[str(row["id"])]
        for row in rows
    }
    if not any(compiled[key] > 0 for key in REPAIR):
        judged = dict.fromkeys(judged, 0.0)
    if ABSENCE in judged and not any(judged.get(key, 0.0) > 0 for key in SUPPORT):
        judged[ABSENCE] = 0.0
    top = tomllib.loads((TESTS / "reward.toml").read_text())["reward"][0]["weights"]
    compiled_score = weighted(compiled, COMPILED_WEIGHTS)
    judged_score = weighted(judged, {str(row["id"]): float(row["weight"]) for row in rows})
    reward = (top["test_output"] * compiled_score + top["judge"] * judged_score) / (
        top["test_output"] + top["judge"]
    )
    if any(verdicts[gate] <= 0 for gate in gates):
        reward = 0.0
    OUTPUT.write_text(json.dumps({"compiled": compiled_score, "reward": reward}, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"combine unavailable: {error}", file=sys.stderr)
        raise SystemExit(1) from None
