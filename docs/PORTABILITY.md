# 迁移与配置边界

## 换另一台 Mac

在新 Mac 上克隆或复制仓库后，运行：

```bash
./install.sh
./service.sh permissions
./doctor.sh
```

不要复制以下生成物：

- `.venv/`：包含当前 Mac 的 Python 可执行文件和原生扩展。
- `.runtime/`：包含按当前绝对路径生成的 App 和 LaunchAgent。
- `~/Library/LaunchAgents/com.haozheli.dualsense-vibe-controller.plist`。
- 麦克风或辅助功能权限数据库。

安装脚本会在新机器上重建这些内容。

## 为什么不能在每次升级时重签原生 App

源码安装使用 ad-hoc 签名。macOS TCC 会把辅助功能授权绑定到该二进制的 CDHash；如果重复编译和签名，即使系统设置仍显示原条目为开启，运行中的 `AXIsProcessTrusted()` 也可能返回未授权。

因此普通的 Python、网页和配置升级只运行 `./install.sh` 或 `./service.sh restart`，脚本会保留已有的有效原生 App。只有 `native/ServiceLauncher.swift` 本身必须升级时，才显式运行：

```bash
./service.sh rebuild-native
```

该命令会改变权限身份，并明确提示重新完成一次麦克风和辅助功能授权。

## 换另一只普通 DualSense

直接换线连接即可。设备发现依据 Sony VID、标准 DualSense PID 和 USB bus，不依赖旧手柄的序列号或设备路径。

如果新手柄只有充电、`doctor.sh` 同时看不到 HID 和音频，优先更换数据线。如果能看到 HID 但看不到 USB Audio，检查手柄型号、USB Hub 和 macOS 声音输入列表。

## 移动仓库目录

LaunchAgent 含有安装时的绝对路径。移动仓库后在新位置运行：

```bash
./service.sh restart
```

脚本会重新生成 plist 并重新加载服务。不要手工编辑 `~/Library/LaunchAgents` 中的文件。

## 迁移个性化配置

可以复制旧机器的 `config.yaml`，但建议先与新版 `config.example.yaml` 对照。以下字段通常需要逐机确认：

- `audio.device_name`：普通 DualSense 通常保持默认名称。
- `codex.command`：Codex CLI 的命令名或绝对路径。
- `codex.cwd`：新机器上存在的工作目录；默认 `~`。
- `controller.control_enabled`：新机器尚未完成辅助功能授权时应保持 `false`。

录音和动作统计在 `data/`，是否迁移由用户决定，不影响功能。

## 仍然需要人工完成的步骤

macOS 的麦克风与辅助功能属于 TCC 隐私权限。仓库可以触发授权、打开正确设置页并检查结果，但不能绕过系统替用户批准。每台新 Mac 首次安装时必须手动确认一次。
