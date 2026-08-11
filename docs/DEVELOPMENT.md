# 开发与维护

## 本地环境

```bash
./ds5 install --no-start
./ds5 test
```

真实设备调试使用 `./ds5 dev`。常驻服务和开发服务不能同时运行：

```bash
./ds5 stop
./ds5 dev --verbose
```

完成后按 `Ctrl+C` 退出，再执行 `./ds5 start` 恢复常驻服务。

## 代码区域

| 路径 | 责任 |
|---|---|
| `ds5` | 唯一公开 CLI 和命令路由 |
| `scripts/` | 安装、LaunchAgent、doctor 和回归测试的内部实现 |
| `native/` | 稳定的 macOS TCC 权限宿主 |
| `vibe_controller/` | HID、音频、键鼠、事件和 HTTP 服务 |
| `static/` | 本地配置与测试页面 |
| `tests/` | 报告解析、输出、安全默认值和可移植性测试 |
| `docs/` | 用户、维护者和发布文档 |

## 常用验证

```bash
./ds5 test
./ds5 doctor
git diff --check
```

只检查无实物硬件环境：

```bash
./ds5 doctor --skip-hardware
```

## 权限身份规则

`native/ServiceLauncher.swift` 编译出的 App 是麦克风和辅助功能的 TCC 身份。源码安装使用 ad-hoc 签名，其 Designated Requirement 会绑定 CDHash。

- Python、HTML、CSS、JavaScript、文档和配置更新：只需 `./ds5 restart`。
- 原生宿主确实改变：运行 `./ds5 rebuild-native`，并重新批准两项权限。
- 不要删除 `.runtime` 作为普通排障步骤。

## 发布流程

1. 更新 `vibe_controller.__version__`、`native/Info.plist` 和 `CHANGELOG.md`。
2. 执行 `./ds5 test` 与 `./ds5 doctor`。
3. 在另一台 Mac 和另一只普通 DualSense 上完成 [发布验收清单](RELEASE_CHECKLIST.md)。
4. 提交 `chore: release vX.Y.Z`。
5. 创建带说明的 annotated tag：`git tag -a vX.Y.Z -m "DS5 Vibe Controller vX.Y.Z"`。
6. 推送分支和标签后，在 GitHub Release 附上兼容性、升级和重新授权说明。

未经另一台 Mac 实物验收的版本可以打预发布标签，但不能宣称已经跨机器验证。
