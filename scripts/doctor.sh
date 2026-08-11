#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_ROOT="${SCRIPT_DIR:h}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python3"

if [[ ! -x "$PYTHON_BIN" ]]; then
  print -u2 "未找到 .venv。请先运行：./ds5 install"
  exit 1
fi

exec "$PYTHON_BIN" "$PROJECT_ROOT/scripts/doctor.py" "$@"
