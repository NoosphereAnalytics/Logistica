#!/usr/bin/env bash

# Exit on any error
set -euo pipefail

run_py() {
  if command -v uv >/dev/null 2>&1; then
    if uv run python3 "$@"; then
      return 0
    fi
    echo "uv run failed; falling back to system Python for $1" >&2
  fi
  PYTHONPATH="$(pwd)" python3 "$@"
}

# Find all test scripts matching test_*.py or *_test.py
find tests \( -name "test_*.py" -o -name "*_test.py" \) | while read -r test_script; do
  echo "Running test: $test_script"
  run_py "$test_script"
done

# IMPORT LINTER
if command -v lint-imports >/dev/null 2>&1; then
  lint-imports --config import-linter.ini || true
fi
