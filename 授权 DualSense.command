#!/bin/zsh
SCRIPT_DIR="${0:A:h}"

"$SCRIPT_DIR/service.sh" permissions
print "\n请开启 DualSense Vibe Controller；授权后双击“重启 DualSense.command”。"
print "此窗口将在 8 秒后关闭…"
sleep 8
