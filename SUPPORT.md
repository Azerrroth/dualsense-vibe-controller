# Support

## 提问前

```bash
./ds5 status
./ds5 doctor
./ds5 test
```

优先查看 [快速开始](docs/QUICKSTART.md)、[兼容性矩阵](docs/COMPATIBILITY.md) 和 [故障排查](docs/TROUBLESHOOTING.md)。

## 提交 Issue 时附上

- macOS 版本和 Mac 架构。
- 手柄型号、USB 或蓝牙连接方式。
- `./ds5 version`。
- `./ds5 doctor --json` 的脱敏结果。
- 最小复现步骤和期望行为。

提交前删除用户名、绝对路径、设备序列号、HID path、录音内容和其他个人信息。不要上传完整 `config.yaml`；只粘贴与问题相关且已脱敏的字段。

## 支持优先级

1. 普通 Sony DualSense + USB 的功能回归。
2. 麦克风、硬件静音、权限和输入注入安全问题。
3. 已支持按键与触摸板的稳定性。
4. 新手柄、蓝牙或实验能力。

普通 DualSense 蓝牙麦克风、DualSense Edge 和第三方兼容手柄当前不属于正式支持范围。
