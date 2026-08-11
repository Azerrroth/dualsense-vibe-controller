# Contributing

感谢你改进 DS5 Vibe Controller。项目优先保证普通 DualSense 的 USB 麦克风、硬件静音和 macOS 权限链路稳定，再扩展更多手柄或连接方式。

## 开始开发

```bash
git clone <repository-url>
cd dualsense-vibe-controller
./ds5 install --no-start
./ds5 test
```

需要观察真实设备时再运行 `./ds5 dev`。如果常驻服务已经启动，请先执行 `./ds5 stop`，避免两个进程竞争同一个 HID 设备或 8765 端口。

## 提交规则

使用短小、可验证的 Conventional Commits：

- `feat:` 新能力。
- `fix:` 用户可见缺陷。
- `refactor:` 不改变行为的结构调整。
- `docs:` 仅文档。
- `test:` 测试或测试基础设施。
- `ci:` GitHub Actions 与自动化。
- `chore:` 维护工作。

不要伪造提交日期、作者、测试结果或实物兼容性。逻辑上可拆分的改动应分别提交，但每条提交都必须对应真实文件变化。

## 修改边界

### HID 报告或硬件输出

修改字节偏移、标志位或报告长度时，PR 必须同时提供：

1. 单元测试或匿名化报告 fixture。
2. 参考来源，例如 Linux `hid-playstation` 或公开协议资料。
3. 至少一只实物 DualSense 的 USB 验证结果。
4. 麦克风静音、橙灯和旧按键行为的回归结果。

### 原生权限宿主

普通 Python、网页和配置改动不得触发原生 App 重签。只有确实修改 `native/ServiceLauncher.swift` 的版本才使用 `./ds5 rebuild-native`，并在发布说明中明确提示用户重新授权。

### 新硬件或蓝牙

在至少两台 Mac 和两只目标设备上跑完 [发布验收清单](docs/RELEASE_CHECKLIST.md) 前，只能标记为实验支持，不能修改 `docs/COMPATIBILITY.md` 中的正式承诺。

## Pull Request 检查

- [ ] `./ds5 test` 全部通过。
- [ ] `git diff --check` 无错误。
- [ ] 新行为有测试和用户文档。
- [ ] 没有提交 `config.yaml`、录音、日志、`.venv/` 或 `.runtime/`。
- [ ] 没有开发机绝对路径、设备序列号或 HID path。
- [ ] 权限、麦克风和控制输出的安全默认值没有被放宽。

问题报告和诊断信息格式见 [SUPPORT.md](SUPPORT.md)。
