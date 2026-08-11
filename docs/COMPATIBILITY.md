# 兼容性矩阵

## 已承诺能力

| 硬件与连接 | 按键/触摸 | 内置麦克风 | 静音灯控制 | 状态 |
|---|---:|---:|---:|---|
| Sony 普通 DualSense + USB | 是 | 是 | 是 | 当前正式路径 |
| Sony 普通 DualSense + 蓝牙 | 否 | 否 | 否 | 当前版本主动拒绝 |
| DualSense Edge + USB | 未验证 | 未验证 | 未验证 | 不承诺 |
| 第三方“PS5 兼容”手柄 | 未验证 | 未验证 | 未验证 | 不承诺 |

## 设备匹配

默认配置使用：

- Sony Vendor ID：`0x054C`（十进制 `1356`）
- 普通 DualSense Product ID：`0x0CE6`（十进制 `3302`）
- 传输：USB

仓库不保存手柄序列号、蓝牙地址或某台 Mac 生成的 HID 路径。因此更换另一只同型号普通 DualSense 不需要修改配置。

## 已验证参考环境

- 日期：2026-08-11
- 架构：Apple Silicon `arm64`
- macOS：26.5.2
- Python HID：hidapi 0.15.0
- YAML：PyYAML 6.0.3
- HID 报告频率：USB 约 250 reports/s
- 麦克风：AVFoundation 中显示为 `DualSense Wireless Controller`

macOS 13+ 和 Intel Mac 是设计支持范围，但仍应按 [发布验收清单](RELEASE_CHECKLIST.md) 在至少一台非参考机器上验证后再扩大承诺。

## 蓝牙边界

当前代码只解析标准 USB 输入报告，并在发现阶段选择 USB bus。这样可以防止“按键似乎可用，但麦克风、输出报告或报告长度不一致”的半工作状态。

在参考 Mac 的实测中，macOS 蓝牙没有把 DualSense 内置麦克风暴露为可用的系统音频输入；直接从蓝牙 HID 报告恢复音频也出现严重丢帧。因此 V0/V1 的可复用路径明确使用 USB，不把 Pico 2 W 或私有蓝牙桥接器作为安装必需项。
