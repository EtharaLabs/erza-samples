"""Stage 1 of two-stage judging: write judge-request.json (trinity.judge-request/v1).

Runs as the grader, offline. It copies every pinned value of tests/judge/stages.json and the prompt
template verbatim, pairs each tests/judge.toml criterion with its known controls, carries the
solver's note as the output, and adds the compiled scores test_output.py computes from the
grader's results file. It calls no model and reads no submitted code.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

PINNED = ("provider", "model", "temperature", "seed", "trials", "passLabel")


def compiled_scores() -> dict[str, int]:
    """C01 to C09 as test_output.py scores them: 1 or 0, every one 0 when the gate fails."""
    sys.path.insert(0, "/tests")
    import test_output as compiled  # noqa: PLC0415 - reads GRADE_RESULTS at import

    gate = compiled._gate()
    scores = {item: compiled._flag(category, "passed") for item, category in compiled.REPAIR.items()}
    scores |= {item: compiled._flag(item, "passed") for item in ("C06", "C07")}
    scores |= {
        item: compiled._results().get(item, {}).get("violated") is False for item in ("C08", "C09")
    }
    return {item: int(gate and passed) for item, passed in sorted(scores.items())}


def main() -> int:
    parser = argparse.ArgumentParser()
    for flag in ("--stages", "--prompt", "--rubric", "--controls", "--note", "--out"):
        parser.add_argument(flag, required=True, type=Path)
    args = parser.parse_args()
    stages = json.loads(args.stages.read_text(encoding="utf-8"))
    controls = json.loads(args.controls.read_text(encoding="utf-8"))
    rubric = tomllib.loads(args.rubric.read_text(encoding="utf-8"))["criterion"]
    request = {key: stages[key] for key in PINNED}
    request |= {
        "schemaVersion": "trinity.judge-request/v1",
        "prompt": args.prompt.read_text(encoding="utf-8"),
        "items": [
            {"id": row["id"], "criterion": row["description"], "controls": controls[row["id"]]}
            for row in rubric
        ],
        "output": args.note.read_text(encoding="utf-8"),
        "compiled": compiled_scores(),
    }
    text = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
