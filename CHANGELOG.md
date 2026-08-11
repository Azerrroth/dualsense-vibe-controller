# Changelog

## 0.2.0 — 2026-08-11

- 将验证原型整理为独立、可迁移的 macOS 仓库。
- 增加仓库私有 Python venv 和已验证依赖锁定。
- 按目标 Mac 的用户名与克隆路径动态生成 LaunchAgent。
- 原生权限宿主改为自动使用仓库 venv，不再包含开发机路径。
- 增加 `doctor.sh`，统一检查工具链、HID、USB Audio、权限和服务。
- 增加新 Mac 安装、迁移、兼容性、架构、排障和发布验收文档。
- 移除 Python 3.13 已删除的 `audioop` 依赖。
- 保留 USB 麦克风、L2 PTT、硬件静音灯、按键映射和触摸板滚动能力。

## 0.1.0 — 2026-08-11

- 在参考 Mac 上完成普通 DualSense USB 原型验证。
