# 故障排查

先运行：

```bash
./doctor.sh
./service.sh status
```

不要在没有诊断结果的情况下反复重装或改 HID 字节偏移。

## `DualSense USB HID` 失败

1. 确认手柄通过 USB 连接，不是仅蓝牙连接。
2. 换一根明确支持数据传输的 USB-C 线。
3. 暂时绕过扩展坞，直连 Mac。
4. 确认是 Sony 普通 DualSense，而不是第三方兼容手柄或尚未支持的 Edge。

## `DualSense USB audio` 失败

先打开“系统设置 → 声音 → 输入”，查找 `DualSense Wireless Controller`。

- HID 和音频都没有：优先怀疑线缆或接口。
- HID 有、音频没有：重插 USB、换接口，并检查设备型号。
- 系统声音中有、doctor 没有：运行 `brew reinstall ffmpeg`，再执行 `./service.sh restart`。

## `Microphone permission` 失败

```bash
./service.sh permissions
```

在“隐私与安全性 → 麦克风”中允许 **DualSense Vibe Controller**。如果之前明确拒绝过，macOS 可能不再弹窗，只能从系统设置修改。

## `Accessibility` 警告

在“隐私与安全性 → 辅助功能”中允许 **DualSense Vibe Controller**，然后：

```bash
./service.sh restart
```

没有此权限时页面仍能显示按键，但不会向其他应用发送快捷键、鼠标或滚动事件。

### 开关显示开启，但 doctor 仍然提示未授权

这通常表示旧版本曾重新编译并 ad-hoc 重签原生 App，系统设置保留的是旧 CDHash 对应的陈旧条目。先确认仓库中只有一份 App，然后只重置辅助功能记录：

```bash
tccutil reset Accessibility com.haozheli.dualsense-vibe-controller
./service.sh restart
./service.sh permissions
```

重新开启系统设置中新出现的条目，再运行 `./doctor.sh`。麦克风如果已经显示 `authorized` 且录音正常，不要连带重置。

## 服务启动失败或端口被占用

```bash
./service.sh stop
lsof -nP -iTCP:8765 -sTCP:LISTEN
./service.sh start
```

如果占用者不是本仓库的 LaunchAgent，请在对应程序中正常停止它，不要直接删除未知进程文件。

查看最近日志：

```bash
tail -n 120 ~/Library/Logs/DualSenseVibeController.stderr.log
tail -n 120 ~/Library/Logs/DualSenseVibeController.stdout.log
```

## L2 有压力值，但语音输入法没有响应

1. 确认控制页面的“控制输出”已经开启。
2. 使用页面中的快捷键测试按钮验证 `fn` 能否触发输入法。
3. 确认 macOS 默认输入设备是 `DualSense Wireless Controller`。
4. 确认输入法本身启用了 `fn` 按住说话。

本仓库负责发送 `fn` 并管理手柄硬件静音，不控制第三方输入法的内部设置。

## 两指不能滚动

1. 确认“触摸板模式”是鼠标。
2. 开启“双指滚动”。
3. 两指并排、同步滑动，不要按下触摸板。
4. 观察页面事件流是否出现 `2F SCROLL began/changed/ended`。
5. 方向相反时切换“自然滚动”。
