#!/bin/zsh
SCRIPT_DIR="${0:A:h}"

if "$SCRIPT_DIR/service.sh" restart; then
  /usr/bin/open "http://127.0.0.1:8765/"
  print "\n服务已重启，控制页面正在打开。"
else
  print "\n重启失败，请查看上面的错误信息。"
fi

print "此窗口将在 3 秒后关闭…"
sleep 3
