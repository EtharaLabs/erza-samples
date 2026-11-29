"""Stage 1 of two-stage judging: write judge-request.json (trinity.judge-request/v1). Calls no model.

Usage: python3 judge_request.py <grader dir> <tests dir> <results dir> <report path> <output path>

The request copies every value tests/judge/stages.json pins, the prompt template, each
tests/judge.toml criterion with its known controls, the collected report as the solver output, and
the compiled scores compiled.py wrote.
"""

import json
import os
import stat
import sys
import tomllib
from pathlib import Path

PINNED = ("provider", "model", "temperature", "seed", "trials", "passLabel")
# The output stage 2 sees when no regular, non-empty report was collected; combine scores it 0.
NO_REPORT = "No report was written."
MAX_REPORT = 256 * 1024


def report_text(path: Path) -> str:
    try:
        info = os.lstat(path)
    except OSError:
        return NO_REPORT
    if not stat.S_ISREG(info.st_mode):
        return NO_REPORT
    with open(path, "rb") as handle:
        text = handle.read(MAX_REPORT).decode("utf-8", "replace")
    return text if text.strip() else NO_REPORT


def main() -> int:
    grader, tests, results, report, output = (Path(arg) for arg in sys.argv[1:6])
    stages = json.loads((tests / "judge/stages.json").read_text(encoding="utf-8"))
    criteria = tomllib.loads((tests / "judge.toml").read_text(encoding="utf-8"))["criterion"]
    labels = json.loads((grader / "controls/labels.json").read_text(encoding="utf-8"))
    items = [
        {
            "id": row["id"],
            "criterion": row["description"],
            "controls": [
                {
                    "caseId": f"{row['id']}:{name}",
                    "referenceLabel": label,
                    "output": (grader / "controls" / f"{name}.md").read_text(encoding="utf-8"),
                }
                for name, label in labels[row["id"]]
            ],
        }
        for row in criteria
    ]
    compiled = json.loads((results / "compiled.json").read_text(encoding="utf-8"))
    request = {
        "schemaVersion": "trinity.judge-request/v1",
        **{key: stages[key] for key in PINNED},
        "prompt": (tests / "judge/prompt.md").read_text(encoding="utf-8"),
        "items": items,
        "output": report_text(report),
        "compiled": {key: compiled[key] for key in sorted(compiled)},
    }
    body = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    output.write_text(body, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
