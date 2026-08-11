#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PYTHON_BIN="$SCRIPT_DIR/.venv/bin/python3"

if [[ ! -x "$PYTHON_BIN" ]]; then
  print -u2 "未找到 .venv。请先运行：./install.sh"
  exit 1
fi

exec "$PYTHON_BIN" "$SCRIPT_DIR/scripts/doctor.py" "$@"
