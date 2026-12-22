#!/bin/bash
# The 40-email exam: eval/run.py with the project's own Python (Playwright). Example: ./scripts/eval.sh both 3
cd "$(dirname "$0")/.." && exec .tools/venv/bin/python eval/run.py "$@"
