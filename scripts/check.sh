#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_ROOT="${SCRIPT_DIR:h}"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python3"

if [[ ! -x "$PYTHON_BIN" ]]; then
  print -u2 "未找到 .venv。请先运行：./ds5 install"
  exit 1
fi

cd "$PROJECT_ROOT"
"$PYTHON_BIN" -m unittest discover -s tests -v
"$PYTHON_BIN" -m compileall -q vibe_controller scripts
"$PYTHON_BIN" scripts/check_docs.py
if command -v node >/dev/null 2>&1; then
  node --check static/app.js
else
  print "提示：未安装 Node.js，已跳过前端语法附加检查。"
fi
