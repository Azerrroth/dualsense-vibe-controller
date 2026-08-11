#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_ROOT="${SCRIPT_DIR:h}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python3"

if [[ ! -x "$PYTHON_BIN" ]]; then
  print -u2 "未找到独立运行环境。请先运行：./ds5 install --no-start"
  exit 1
fi

cd "$PROJECT_ROOT"
exec "$PYTHON_BIN" -m vibe_controller.app --open "$@"
