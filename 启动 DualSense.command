#!/bin/zsh
SCRIPT_DIR="${0:A:h}"

if "$SCRIPT_DIR/service.sh" open; then
  print "\n服务已启动，控制页面正在打开。"
else
  print "\n启动失败，请查看上面的错误信息。"
fi

print "此窗口将在 3 秒后关闭…"
sleep 3
