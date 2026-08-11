#!/bin/zsh
SCRIPT_DIR="${0:A:h}"

if "$SCRIPT_DIR/service.sh" stop; then
  print "\n服务已停止。"
else
  print "\n停止失败，请查看上面的错误信息。"
fi

print "此窗口将在 3 秒后关闭…"
sleep 3
