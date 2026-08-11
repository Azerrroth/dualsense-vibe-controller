#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PYTHON_BIN="$SCRIPT_DIR/.venv/bin/python3"

if [[ ! -x "$PYTHON_BIN" ]]; then
  print -u2 "未找到独立运行环境。请先运行：./install.sh --no-start"
  exit 1
fi

cd "$SCRIPT_DIR"
exec "$PYTHON_BIN" -m vibe_controller.app --open "$@"
