#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
PROJECT_ROOT="${SCRIPT_DIR:h}"
LABEL="com.haozheli.dualsense-vibe-controller"
DOMAIN="gui/$(id -u)"
SERVICE_ID="$DOMAIN/$LABEL"
TARGET_PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
GENERATED_PLIST="$PROJECT_ROOT/.runtime/$LABEL.plist"
URL="http://127.0.0.1:8765/"
STDOUT_LOG="$HOME/Library/Logs/DualSenseVibeController.stdout.log"
STDERR_LOG="$HOME/Library/Logs/DualSenseVibeController.stderr.log"
SERVICE_APP="$PROJECT_ROOT/.runtime/DualSense Vibe Controller.app"
LAUNCHER_BIN="$SERVICE_APP/Contents/MacOS/DualSenseVibeController"
NATIVE_SOURCE="$PROJECT_ROOT/native/ServiceLauncher.swift"
NATIVE_INFO="$PROJECT_ROOT/native/Info.plist"
NATIVE_STATUS="$PROJECT_ROOT/.runtime/native-permissions.json"
PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python3"
PATH_VALUE="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

usage() {
  print "Internal command. Use: ./ds5 {start|stop|restart|status|open|permissions|logs|uninstall}"
}

require_runtime() {
  if [[ ! -x "$PYTHON_BIN" ]]; then
    print -u2 "尚未安装独立运行环境。请先运行：./ds5 install"
    return 1
  fi
}

is_loaded() {
  launchctl print "$SERVICE_ID" >/dev/null 2>&1
}

is_ready() {
  curl --silent --fail --max-time 1 "$URL/api/state" >/dev/null 2>&1
}

has_accessibility() {
  curl --silent --fail --max-time 2 "$URL/api/state" 2>/dev/null \
    | "$PYTHON_BIN" -c 'import json,sys; raise SystemExit(0 if json.load(sys.stdin)["keyboard"]["accessibility_granted"] else 1)' \
    >/dev/null 2>&1
}

show_permission_hint() {
  print "辅助功能：未授权（手柄按键暂时不能发送快捷键）"
  print "请在系统设置中开启 DualSense Vibe Controller，或运行 ./ds5 permissions。"
}

build_launcher() {
  local force_rebuild="${1:-0}"
  require_runtime
  local info_target="$SERVICE_APP/Contents/Info.plist"
  # TCC binds an ad-hoc signed app to its CDHash. Re-signing an existing app
  # silently invalidates Accessibility even though System Settings may leave
  # the old toggle enabled. Preserve the installed native host across normal
  # Python/UI updates; rebuilding is an explicit, exceptional operation.
  if [[ "$force_rebuild" != "1" && -x "$LAUNCHER_BIN" && -f "$info_target" ]] \
    && codesign --verify --deep --strict "$SERVICE_APP" >/dev/null 2>&1; then
    return 0
  fi
  print "正在构建原生权限启动器…"
  mkdir -p "$SERVICE_APP/Contents/MacOS"
  cp "$NATIVE_INFO" "$info_target"
  xcrun swiftc -O "$NATIVE_SOURCE" \
    -framework AppKit -framework ApplicationServices -framework AVFoundation \
    -o "$LAUNCHER_BIN"
  chmod 755 "$LAUNCHER_BIN"
  codesign --force --deep --sign - "$SERVICE_APP" >/dev/null
}

render_plist() {
  require_runtime
  mkdir -p "$PROJECT_ROOT/.runtime" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
  "$PYTHON_BIN" "$PROJECT_ROOT/scripts/render_launchd.py" \
    --output "$GENERATED_PLIST" \
    --label "$LABEL" \
    --executable "$LAUNCHER_BIN" \
    --project-root "$PROJECT_ROOT" \
    --path "$PATH_VALUE" \
    --stdout-log "$STDOUT_LOG" \
    --stderr-log "$STDERR_LOG"
}

sync_plist() {
  build_launcher
  render_plist
  if [[ ! -f "$TARGET_PLIST" ]] || ! cmp -s "$GENERATED_PLIST" "$TARGET_PLIST"; then
    cp "$GENERATED_PLIST" "$TARGET_PLIST"
    chmod 644 "$TARGET_PLIST"
    return 0
  fi
  return 1
}

wait_until_ready() {
  local attempt
  for attempt in {1..40}; do
    if is_ready; then
      return 0
    fi
    sleep 0.25
  done
  return 1
}

wait_until_unloaded() {
  local attempt
  for attempt in {1..40}; do
    if ! is_loaded; then
      return 0
    fi
    sleep 0.1
  done
  return 1
}

start_service() {
  require_runtime
  local plist_changed=0
  if sync_plist; then
    plist_changed=1
  fi
  launchctl enable "$SERVICE_ID" >/dev/null 2>&1 || true

  if is_loaded && (( plist_changed )); then
    launchctl bootout "$SERVICE_ID" >/dev/null 2>&1 || true
    wait_until_unloaded || true
  fi

  if is_loaded; then
    if is_ready; then
      print "DualSense 服务已经运行：$URL"
      return 0
    fi
    if ! launchctl kickstart -k "$SERVICE_ID"; then
      wait_until_unloaded || true
      launchctl bootstrap "$DOMAIN" "$TARGET_PLIST"
    fi
  else
    if is_ready; then
      print -u2 "端口 8765 已被非 launchd 进程占用，请先停止旧服务。"
      return 1
    fi
    launchctl bootstrap "$DOMAIN" "$TARGET_PLIST"
  fi

  if ! wait_until_ready; then
    print -u2 "服务启动失败。错误日志：$STDERR_LOG"
    tail -n 30 "$STDERR_LOG" 2>/dev/null || true
    return 1
  fi
  print "DualSense 服务已启动：$URL"
  if ! has_accessibility; then
    show_permission_hint
  fi
}

stop_service() {
  if is_loaded; then
    launchctl bootout "$SERVICE_ID"
    wait_until_unloaded || true
    launchctl disable "$SERVICE_ID" >/dev/null 2>&1 || true
    print "DualSense 服务已停止。"
  elif is_ready; then
    print -u2 "检测到非 launchd 方式启动的旧进程；请在对应终端按 Ctrl+C 停止。"
    return 1
  else
    launchctl disable "$SERVICE_ID" >/dev/null 2>&1 || true
    print "DualSense 服务当前未运行。"
  fi
}

show_status() {
  if is_loaded; then
    local details pid state
    details="$(launchctl print "$SERVICE_ID")"
    pid="$(print -r -- "$details" | awk '/^[[:space:]]*pid = / {print $3; exit}')"
    state="$(print -r -- "$details" | awk '/^[[:space:]]*state = / {print $3; exit}')"
    print "launchd: loaded  state=${state:-unknown}  pid=${pid:-—}"
  else
    print "launchd: not loaded"
  fi
  if is_ready; then
    print "dashboard: ready  $URL"
    if has_accessibility; then
      print "accessibility: granted"
    else
      print "accessibility: not granted"
    fi
    if [[ -f "$NATIVE_STATUS" ]]; then
      print "native permissions: $(tr '\n' ' ' < "$NATIVE_STATUS")"
    fi
    if has_accessibility; then return 0; else return 2; fi
  fi
  print "dashboard: stopped"
  return 1
}

case "${1:-}" in
  build)
    build_launcher
    render_plist
    print "本机运行组件已就绪；现有原生签名身份未改变。"
    ;;
  rebuild-native)
    stop_service || true
    build_launcher 1
    render_plist
    print "原生权限宿主已重新构建。其 CDHash 已改变，需要重新授权麦克风和辅助功能。"
    print "继续运行：./ds5 start && ./ds5 permissions"
    ;;
  start)
    start_service
    ;;
  stop)
    stop_service
    ;;
  restart)
    stop_service || true
    start_service
    ;;
  status)
    show_status
    ;;
  open)
    start_service
    /usr/bin/open "$URL"
    ;;
  permissions)
    start_service
    /usr/bin/open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
    if [[ -d "$SERVICE_APP" ]]; then
      /usr/bin/open -R "$SERVICE_APP"
    fi
    print "在‘隐私与安全性 → 辅助功能’中开启：DualSense Vibe Controller"
    print "如果列表中还没有它，点击 + 并添加已在 Finder 中定位的 App："
    print "$SERVICE_APP"
    print "麦克风权限会在原生启动器首次运行时自动弹窗请求。"
    print "授权后运行：./ds5 restart"
    ;;
  doctor)
    "$PROJECT_ROOT/scripts/doctor.sh"
    ;;
  logs)
    print "stdout: $STDOUT_LOG"
    print "stderr: $STDERR_LOG"
    tail -n 120 -F "$STDOUT_LOG" "$STDERR_LOG"
    ;;
  uninstall)
    stop_service || true
    if [[ -f "$TARGET_PLIST" ]]; then
      rm "$TARGET_PLIST"
      print "已移除登录服务配置：$TARGET_PLIST"
    fi
    ;;
  *)
    usage
    exit 2
    ;;
esac
