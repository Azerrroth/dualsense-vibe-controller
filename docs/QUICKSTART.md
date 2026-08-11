# 新 Mac 快速开始

这份 SOP 面向拿到仓库和普通 Sony DualSense 后，第一次在另一台 Mac 上安装的人。正常情况下不需要修改 Python、Swift 或 LaunchAgent 文件。

## 前提条件

- macOS 13 或更高版本。
- Sony 原装普通 DualSense，USB 产品 ID 为 `0x0CE6`。
- 可传数据的 USB-C 线；只支持充电的线不行。
- 当前用户可以安装 Homebrew 软件包，或机器上已经有 Python 3.9+、ffmpeg 和 Apple Command Line Tools。

## Step 1：USB 连接

用数据线将 DualSense 直接连接 Mac。此项目的按键、触摸和麦克风完整链路以 USB 为验收路径；不要在首次安装时同时尝试蓝牙。

在“系统设置 → 声音 → 输入”中应能看到 **DualSense Wireless Controller**。看不到时先更换数据线或接口，不要继续改代码。

## Step 2：一键安装

```bash
cd /path/to/dualsense-vibe-controller
./install.sh
```

安装脚本会：

1. 检查 macOS 和 Apple Command Line Tools。
2. 找到合适的 Python；缺少 ffmpeg 时通过 Homebrew 安装。
3. 创建仓库私有 `.venv` 并安装固定版本依赖。
4. 按当前仓库路径编译、签名原生权限宿主。
5. 动态生成并安装当前用户的 LaunchAgent。
6. 运行测试后启动控制服务。

## Step 3：首次授权

```bash
./service.sh permissions
```

1. 接受 macOS 的麦克风权限弹窗。
2. 在“隐私与安全性 → 辅助功能”中开启 **DualSense Vibe Controller**。
3. 回到终端运行：

```bash
./service.sh restart
./doctor.sh
```

macOS 不允许脚本替用户勾选辅助功能权限，因此这一步必须由本机用户完成一次。

## 验证方法

打开 <http://127.0.0.1:8765/>，按顺序验证：

1. 顶部显示 `USB LINK` 和 `USB MIC READY`。
2. 按 L2，压力值变化，麦克风解除静音；松开后橙灯亮起并恢复静音。
3. 在麦克风测试区录制 3 秒并回放。
4. 在“观察模式”检查方向键和面部按键，再开启“控制输出”。
5. 单指移动触摸板；两指同步上下滑动，页面应连续滚动。

`./doctor.sh` 中不应出现 `FAIL`。若出现，按 [故障排查](TROUBLESHOOTING.md) 的同名检查项处理。

## 日常启动

安装完成后服务由 launchd 管理，登录后自动启动。需要手动控制时：

```bash
./service.sh start
./service.sh stop
./service.sh status
```
