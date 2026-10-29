# 基础音频处理验收记录（2026-11-01）

任务：`docs/media/AUDIO_MIX_CONTROLS_V0_1.md` §基础音频处理（`AUD-REQ-105`/`AUD-REQ-112`）的
首版交付：三带参数 EQ、压缩器、Program 限制器、Element 范围响度分析与显式归一化，
接真实 Program Preview、真实 Export backend 与正式 Workspace 音频面板。

## 1. 自动证据

| 范围 | 证据 |
| --- | --- |
| 持久值与格式 | `tests/core/test_audio_effects_values.py`（范围闭包、旁通恒等、v0.17 往返与拒绝矩阵、缺省 limiter 兼容路径） |
| 编辑事务 | `tests/editing/test_audio_effects_edits.py`（单事务、同值 no-op、锁轨零副作用、Undo/Redo、Save/Reopen、旁通持久化） |
| 共享 DSP（真实 WAV → `decode_and_mix_audio`） | `tests/media/test_audio_effects_dsp.py`：峰值带增益 +6 dB（±0.15）、压缩器稳态静态曲线（±0.1）、限制器天花板（采样峰值 ≤ 上限）、旁通与无效果逐字节一致、相邻窗口与一次处理逐样本一致、新会话回到零状态 |
| 响度 | `tests/media/test_audio_loudness.py`：-6 dBFS 1 kHz 立体声 ≈ -6.02 LUFS、10 倍幅度 = 20 LU、静音/短窗口无整合响度、插入链电平进入测量、取消 |
| 分析与归一化 owner | `tests/app/test_audio_analysis.py`：提案数学、越界拒绝、无响度拒绝、最新请求/跨元素/cancel/close 接受矩阵、revision 失效、从真实 Program 窗口规划 |
| 真实 Export | `tests/export/test_audio_effects_export_backend.py`：真实 PyAV + AAC 的 EQ +6 dB（±0.6）、压缩器显著衰减、限制器 −6 dBFS 天花板（解码后 ±0.06）、Preview 共享 mix 与导出逐窗口一致（±15%，覆盖 AAC 有损） |
| 原生 DSP 单测 | `cargo test`：`audio_effects`（频响、稳态/attack/release、天花板、无延迟、分块一致、跳变重置）与 `audio_loudness`（BS.1770 参考级、10 倍幅度、真实峰值、静音、短窗口、立体声、门限、44.1 kHz、增量喂入一致） |
| 正式 Workspace | `tests/ui/test_qt_audio_processing_semantic.py`：真实控件选择 Element、EQ Apply、压缩器 Apply、Timeline Undo/Redo、限制器 Apply、无 Program 窗口时的 typed 提示且零事务、提案/接受一次事务、保存后文档逐值恢复；锁轨时处理控件禁用且零事务 |
| 全量门 | `python -m pytest`：`6140 passed, 6 skipped`（含 offscreen UI） |

## 2. 人工/环境证据边界（`DEFERRED`）

- 物理声卡输出、真实监听响度与限制器听感：**DEFERRED**（本轮未使用物理设备）。
- 正式 Windows GUI 的窗口/DPI/RHI/焦点/真实鼠标体验：**DEFERRED**；本轮 UI 证据来自
  真实 Workspace 控件 + Qt offscreen 语义 Driver。
- 严格实时性能（48 kHz 立体声下 EQ+压缩器+限制器的 CPU 预算）：**DEFERRED**，未形成
  正式性能证据；实现为单遍逐样本处理，未做基准测试。

## 3. 正式入口复验步骤（本地 Windows console）

1. `movix tests/fixtures/media/multi_audio_project.movix.json`
2. 打开 Audio 库标签 → Audio mix 页，选择 `clip-a1` 的 `second-audio` 元素。
3. Equalizer 填写 peaking 1000 Hz / +6 dB / Q 1 → `Apply equalizer`，播放确认中频变亮。
4. Compressor 填写 threshold -24、ratio 4 → `Apply compressor`。
5. Program limiter 勾选启用、ceiling -1、release 50 → `Apply program limiter`。
6. `Analyze loudness` 查看 LUFS/峰值，输入目标 -16 → `Propose normalization` →
   `Accept normalization`，确认 Element 电平变化一次、Undo 一次即回滚。
7. `Ctrl+S` 后重新打开工程，确认 EQ/压缩器/限制器与电平逐值恢复。
8. 导出一次，确认导出声音与 Preview 一致且峰值不超过上限。

检查：窗口无 traceback、控件宽度正常、锁定轨时控件禁用、中文文案完整。
