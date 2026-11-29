#!/bin/sh
# Stage 3 entry (tests/judge/stages.json "combine"): runs tests/combine.py with no network.
exec python3 -B /tests/combine.py "$@"
