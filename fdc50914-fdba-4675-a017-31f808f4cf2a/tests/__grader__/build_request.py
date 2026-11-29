"""Stage 1 of two-stage judging: write judge-request.json (trinity.judge-request/v1). No model call.

Usage: build_request.py STAGES PROMPT RUBRIC DETAILS NOTE CONTROLS REFERENCE OUT

The request copies every value stages.json pins, the prompt template, each tests/judge.toml criterion
with its known controls, the submitted note in its own field, and the compiled scores C01 to C11 read
from the Reward Kit details of the compiled-only run. Stage 2 judges the request; tests/combine.py
turns its scores into the reward.
"""

import json
import sys
import tomllib
from pathlib import Path

PINNED = ("provider", "model", "temperature", "seed", "trials", "passLabel")
MISSING_NOTE = (
    "(no note was submitted: /workspace/output/ROOT_CAUSE.md is missing, empty, a symbolic link, "
    "or not a regular file)"
)
# Sections of the reference answer that settle each criterion, used for the section-extract pass control.
SECTIONS = {
    "J01": ("1",),
    "J02": ("2",),
    "J03": ("1", "3"),
    "J04": ("1", "4"),
    "J05": ("5",),
    "J06": ("6",),
    "J07": ("1", "7"),
    "J08": ("1", "8"),
    "J09": ("9",),
}
# Notes that state no accepted cause, reason, pattern, repair, unchanged behaviour, method, check,
# interaction or limitation, so they fail J01 to J09.
FAILING = ("vacuous", "unrelated", "tables")
# J10 asks whether the note makes a rejected claim (tests/judge.toml negates it): these notes each
# make one, the reference body and the vacuous note make none.
REJECTED = ("budget", "other-engine", "tables")


def compiled_scores(details: Path) -> dict[str, float]:
    def rows(node):
        if isinstance(node, dict):
            if isinstance(node.get("criteria"), list):
                yield from node["criteria"]
            for value in node.values():
                yield from rows(value)
        elif isinstance(node, list):
            for value in node:
                yield from rows(value)

    found = {}
    for row in rows(json.loads(details.read_text())):
        name = str(row.get("name", ""))
        if len(name) == 3 and name.startswith("C") and name[1:].isdigit():
            found[name] = float(row.get("value") or 0.0)
    want = {f"C{i:02d}" for i in range(1, 12)}
    if set(found) != want:
        raise SystemExit(f"compiled scores cover {sorted(found)}, not C01 to C11")
    return {name: min(1.0, max(0.0, found[name])) for name in sorted(found)}


def sections(reference: str) -> tuple[str, dict[str, str]]:
    body = reference.split("\n## Grading reference", 1)[0].rstrip() + "\n"
    title, *parts = body.split("\n## ")
    by_number = {part.split(".", 1)[0]: "## " + part.rstrip() for part in parts}
    return body, {"title": title.rstrip(), **by_number}


def controls(item: str, body: str, parts: dict[str, str], notes: Path) -> list[dict[str, str]]:
    read = {name: (notes / f"{name}.md").read_text() for name in (*FAILING, *REJECTED, "oracle")}
    if item == "J10":
        labelled = [("reference", "fail", body), ("oracle", "fail", read["oracle"])]
        labelled += [("vacuous", "fail", read["vacuous"])]
        labelled += [(name, "pass", read[name]) for name in REJECTED]
    else:
        extract = "\n\n".join([parts["title"], *(parts[n] for n in SECTIONS[item])]) + "\n"
        labelled = [("reference", "pass", body), ("oracle", "pass", read["oracle"])]
        labelled += [("extract", "pass", extract)]
        labelled += [(name, "fail", read[name]) for name in FAILING]
    return [
        {"caseId": f"{item}-{name}", "referenceLabel": label, "output": text}
        for name, label, text in labelled
    ]


def main(argv: list[str]) -> int:
    stages, prompt, rubric, details, note, notes, reference, out = map(Path, argv)
    declared = json.loads(stages.read_text())
    criteria = tomllib.loads(rubric.read_text())["criterion"]
    body, parts = sections(reference.read_text())
    try:
        output = note.read_text() if note.is_file() and not note.is_symlink() else ""
    except (OSError, UnicodeDecodeError):
        output = ""
    request = {key: declared[key] for key in PINNED}
    request |= {
        "schemaVersion": "trinity.judge-request/v1",
        "prompt": prompt.read_text(),
        "items": [
            {
                "id": row["id"],
                "criterion": row["description"],
                "controls": controls(row["id"], body, parts, notes),
            }
            for row in criteria
        ],
        "output": output if output.strip() else MISSING_NOTE,
        "compiled": compiled_scores(details),
    }
    out.write_text(json.dumps(request, sort_keys=True, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
