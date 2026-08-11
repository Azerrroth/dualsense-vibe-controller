# 架构与数据路径

本项目把 DualSense 的两套 USB 接口分别处理：HID 负责按钮、触摸与硬件静音控制；USB Audio 负责真实麦克风采集。二者不是同一条数据流。

```mermaid
flowchart LR
  DS5["DualSense / USB"] --> HID["USB HID reports"]
  DS5 --> AUDIO["USB Audio input"]
  HID --> PARSER["hidapi + report parser"]
  PARSER --> MAP["button and touch mapping"]
  MAP --> CG["macOS keyboard, pointer and scroll events"]
  PARSER --> OUT["mute state + orange LED output report"]
  OUT --> DS5
  AUDIO --> FFMPEG["AVFoundation via ffmpeg"]
  FFMPEG --> WAV["local WAV test recordings"]
  LAUNCHD["per-user LaunchAgent"] --> APP["signed native permission host"]
  APP --> SERVICE["Python local service"]
  SERVICE --> PARSER
  SERVICE --> FFMPEG
  SERVICE --> UI["127.0.0.1 dashboard"]
```

## 组件职责

| 组件 | 职责 | 不负责 |
|---|---|---|
| `vibe_controller/controller.py` | USB HID 发现、报告解析、按键转换、静音输出 | 音频采样 |
| `vibe_controller/audio.py` | 枚举 AVFoundation 输入、录制、默认输入切换 | 蓝牙音频破解 |
| `vibe_controller/keyboard.py` | CoreGraphics 键盘事件 | 输入法内部逻辑 |
| `vibe_controller/mouse.py` | 单指指针、点击、双指连续滚动 | 注册成系统原生触控板 |
| `native/ServiceLauncher.swift` | TCC 权限身份、启动 Python 子进程 | 业务映射 |
| `ds5` | 唯一公开入口，统一安装、LaunchAgent 生命周期、权限、日志与诊断 | 绕过 macOS 隐私权限 |
| `scripts/service.sh` | `ds5` 调用的内部生命周期实现 | 面向最终用户的独立入口 |
| `scripts/doctor.py` | 环境、HID、音频、权限和服务验收 | 修改用户配置 |

## 端口与数据

- HTTP/SSE 控制页面仅监听 `127.0.0.1:8765`。
- 本机配置为 `config.yaml`。
- 动作统计为 `data/events.jsonl`。
- 测试录音为 `data/recordings/*.wav`。
- 生成的 App、plist 和权限快照位于 `.runtime/`。
- Python 依赖位于 `.venv/`。

`.runtime/`、`.venv/`、`config.yaml` 和 `data/` 中的用户数据都不进入版本库。
