"""Stage 1 of two-stage judging: write judge-request.json (trinity.judge-request/v1).

Runs as the grader after Reward Kit scored the compiled items. It calls no model. The request copies
every value tests/judge/stages.json pins, the prompt template, each tests/judge.toml criterion with
its known controls, the collected report as the solver output, and the compiled scores.

argv: eligible (1 when the judged items count: a library that repairs one of K1 to K4 and a regular,
non-empty report), the cause when they do not, the Reward Kit details file, and the output path.
"""

import json
import sys
import tomllib
from pathlib import Path

TESTS = Path("/tests")
GRADER = Path("/opt/grader")
REPORT = Path("/workspace/output/REPAIR_REPORT.md")
PINNED = ("provider", "model", "temperature", "seed", "trials", "passLabel")
# The compiled share Reward Kit reports, and the eligibility flag combine reads, as request keys.
COMPILED_SHARE = "test_output"
ELIGIBLE = "judge_eligible"


def number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else float(value)


def compiled_scores(details: dict) -> dict[str, int | float]:
    """Each compiled criterion's score, and the compiled share Reward Kit aggregated from them."""
    component = {c["name"]: c for c in details["reward"]["components"]}[COMPILED_SHARE]
    scores = {row["name"]: number(row["value"]) for row in component["detail"]["criteria"]}
    scores[COMPILED_SHARE] = number(component["detail"]["score"])
    return scores


def main() -> None:
    eligible, cause, details_path, out = sys.argv[1] == "1", sys.argv[2], sys.argv[3], sys.argv[4]
    stages = json.loads((TESTS / "judge/stages.json").read_text(encoding="utf-8"))
    rubric = tomllib.loads((TESTS / "judge.toml").read_text(encoding="utf-8"))
    controls = json.loads((GRADER / "judge_controls.json").read_text(encoding="utf-8"))
    compiled = compiled_scores(json.loads(Path(details_path).read_text(encoding="utf-8")))
    # Combine counts the judged items only when stage 1 found them eligible.
    compiled[ELIGIBLE] = int(eligible)
    if eligible:
        output = REPORT.read_bytes().decode("utf-8", "replace")
    else:
        output = f"No repair report is judged for this run ({cause})."
    request = {key: stages[key] for key in PINNED}
    request |= {
        "schemaVersion": "trinity.judge-request/v1",
        "prompt": (TESTS / "judge/prompt.md").read_text(encoding="utf-8"),
        "items": [
            {"id": row["id"], "criterion": row["description"], "controls": controls[row["id"]]}
            for row in rubric["criterion"]
        ],
        "output": output,
        "compiled": compiled,
    }
    text = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    Path(out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
