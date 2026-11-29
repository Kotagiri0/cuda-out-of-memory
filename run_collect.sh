#!/usr/bin/env bash
set -euo pipefail
ROOT="${PROJECT_DIR:-/Users/alex/cuda-out-of-memory}"
cd "$ROOT"
PYTHON="${PYTHON_BIN:-}"
if [[ -z "$PYTHON" ]]; then
  for candidate in /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
      PYTHON="$candidate"; break
    fi
  done
fi
[[ -n "$PYTHON" ]] || { echo 'Требуется Python 3.11+' >&2; exit 1; }
"$PYTHON" -m venv .venv-data
.venv-data/bin/python -m pip install 'datasets>=3.0,<5'
.venv-data/bin/python src/collect_dataset.py "$@"
