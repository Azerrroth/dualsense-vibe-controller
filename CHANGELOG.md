# Changelog

## 0.3.0 — 2026-08-11

- 普通安装和代码升级不再自动重编译、重签原生权限宿主，避免 TCC 授权因 CDHash 变化而静默失效。
- 增加显式 `./ds5 rebuild-native` 命令；只有原生宿主确实需要升级时才改变签名并重新授权。
- 补充“系统设置显示开启但辅助功能仍未授权”的陈旧 TCC 条目修复流程。
- 将安装、启动、停止、重启、权限、诊断、日志和卸载统一到根目录 `./ds5`。
- 移除重复 Finder 与根目录脚本入口，并增加“根目录只能有一个可执行入口”的回归测试。
- 增加 MIT 许可证、贡献规范、行为准则、安全策略、支持说明和开发者指南。
- 增加 GitHub Issue Forms、PR 模板、Dependabot、自动 Release 分类和 macOS/Python 矩阵 CI。
- CI 使用 `actions/checkout@v6` 与 `actions/setup-python@v6`，验证 Python、Swift、zsh、plist、JavaScript 和 Markdown 链接。

## 0.2.0 — 2026-08-11

- 将验证原型整理为独立、可迁移的 macOS 仓库。
- 增加仓库私有 Python venv 和已验证依赖锁定。
- 按目标 Mac 的用户名与克隆路径动态生成 LaunchAgent。
- 原生权限宿主改为自动使用仓库 venv，不再包含开发机路径。
- 增加 `./ds5 doctor`，统一检查工具链、HID、USB Audio、权限和服务。
- 增加新 Mac 安装、迁移、兼容性、架构、排障和发布验收文档。
- 移除 Python 3.13 已删除的 `audioop` 依赖。
- 保留 USB 麦克风、L2 PTT、硬件静音灯、按键映射和触摸板滚动能力。

## 0.1.0 — 2026-08-11

- 在参考 Mac 上完成普通 DualSense USB 原型验证。
