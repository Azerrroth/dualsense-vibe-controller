# 开源和上游参考

本仓库没有把其他项目的代码直接复制进运行时；以下来源用于核对设备协议、字段语义和可维护方向。

| 来源 | 用途 | 本项目边界 |
|---|---|---|
| [Linux `hid-playstation`](https://github.com/torvalds/linux/blob/master/drivers/hid/hid-playstation.c) | Sony DualSense HID 驱动的上游实现，核对 USB/蓝牙报告、校准和输出能力 | Linux 内核代码不能直接替代 macOS 用户态服务 |
| [libusb/hidapi](https://github.com/libusb/hidapi) | 跨平台 USB/蓝牙 HID 枚举和读写 | 本项目通过 Python `hidapi` 使用，当前只接受 USB DualSense |
| [nondebug/dualsense](https://github.com/nondebug/dualsense) | HID descriptor 和 DualSense 功能资料汇总 | 作为协议参考，不作为运行依赖 |
| [dualsensectl](https://github.com/nowrep/dualsensectl) | 麦克风 LED、灯条等控制语义的独立实现 | 该工具面向 Linux；本项目自行实现最小 USB 静音输出报告 |
| [Apple launchd 说明](https://support.apple.com/guide/terminal/script-management-with-launchd-apdc6c1077b5/mac) | 用户 LaunchAgent 生命周期 | 本项目动态生成逐机 plist，不提交开发机绝对路径 |
| [Apple Service Management](https://developer.apple.com/documentation/servicemanagement/updating-helper-executables-from-earlier-versions-of-macos) | macOS 13+ 登录项与辅助程序的长期演进方向 | 当前源码版继续使用用户 LaunchAgent；签名发布版可迁移到 `SMAppService` |

## 为什么仍保留自己的薄实现

现有通用手柄映射工具通常能完成按钮到键鼠的转换，但本项目的核心链路还包括：

- 明确选择 DualSense USB Audio 输入。
- L2 按住说话与 HID 硬件静音同步。
- Mic 键与橙色指示灯状态一致。
- 面向 Vibe Coding 的左手方向键默认布局。
- 单一页面完成设备、音频、权限和映射验收。

因此运行时只依赖 `hidapi` 和 `PyYAML`，协议实现保持小而可测试；新增报告字段时应先与 Linux 上游和至少两只实物手柄交叉验证。
