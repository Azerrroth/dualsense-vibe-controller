#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_ROOT="${SCRIPT_DIR:h}"
START_SERVICE=1

usage() {
  print "Usage: ./ds5 install [--no-start]"
}

for argument in "$@"; do
  case "$argument" in
    --no-start) START_SERVICE=0 ;;
    -h|--help) usage; exit 0 ;;
    *) print -u2 "Unknown option: $argument"; usage; exit 2 ;;
  esac
done

if [[ "$(uname -s)" != "Darwin" ]]; then
  print -u2 "This repository currently supports macOS only."
  exit 1
fi

if ! xcrun --find swiftc >/dev/null 2>&1 || ! xcrun --find clang >/dev/null 2>&1; then
  print -u2 "缺少 Apple Command Line Tools。请先运行：xcode-select --install"
  exit 1
fi

python_is_supported() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1
}

select_python() {
  local candidate
  for candidate in "${DS5_PYTHON:-}" \
    "$(command -v python3 2>/dev/null || true)" \
    /opt/homebrew/bin/python3.12 \
    /usr/local/bin/python3.12 \
    /usr/bin/python3; do
    if [[ -n "$candidate" && -x "$candidate" ]] && python_is_supported "$candidate"; then
      print -r -- "$candidate"
      return 0
    fi
  done
  return 1
}

PYTHON_SOURCE="$(select_python || true)"
if [[ -z "$PYTHON_SOURCE" ]]; then
  if command -v brew >/dev/null 2>&1; then
    print "正在通过 Homebrew 安装 Python 3.12…"
    brew install python@3.12
    PYTHON_SOURCE="$(brew --prefix python@3.12)/bin/python3.12"
  else
    print -u2 "需要 Python 3.9+。请先安装 Homebrew 或设置 DS5_PYTHON=/path/to/python3。"
    exit 1
  fi
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  if command -v brew >/dev/null 2>&1; then
    print "正在通过 Homebrew 安装 ffmpeg（用于 DualSense USB 麦克风录音）…"
    brew install ffmpeg
    rehash
  else
    print -u2 "缺少 ffmpeg。请先安装 Homebrew 后运行：brew install ffmpeg"
    exit 1
  fi
fi

cd "$PROJECT_ROOT"
if [[ ! -x .venv/bin/python3 ]]; then
  print "正在创建独立 Python 环境…"
  "$PYTHON_SOURCE" -m venv .venv
fi

print "正在安装固定版本依赖…"
.venv/bin/python3 -m pip install --disable-pip-version-check --upgrade pip
.venv/bin/python3 -m pip install --disable-pip-version-check -r requirements-lock.txt

if [[ ! -f config.yaml ]]; then
  cp config.example.yaml config.yaml
  print "已创建本机配置：config.yaml"
fi

./scripts/service.sh build
./scripts/check.sh

if (( START_SERVICE )); then
  ./scripts/service.sh start
  print ""
  print "安装完成： http://127.0.0.1:8765/"
  print "首次使用请运行 ./ds5 permissions，并在系统设置中批准辅助功能。"
else
  print "安装和自检完成；服务未启动。"
fi
