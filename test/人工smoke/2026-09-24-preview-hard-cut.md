# 2026-09-24 Program Preview 双源硬切与独立音频连续播放

## 能力与范围

- 能力：正式 Workspace Program Preview 从 V1 连续播放跨到 V2（不同物理文件）硬切；切前显示 V1、切后显示 V2，不闪旧侧帧、不出现逐帧 loading 闪烁；独立 A1+A2 音频跨视频切点保持 Program 时间与设备时钟连续。
- 直接 owner/契约：[AV Preview §25.7/§27.5](../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md)、[Program §28](../../docs/program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)。
- 证据边界：本清单只覆盖本轮跨源切点预热与音频连续播放；Transition/Effect、多视频合成、GPU/硬解、proxy 不在范围。offscreen/QTest 结果不替代物理窗口与声音。

## 前置环境

- Windows 物理 console（非 SSH/offscreen），默认音频设备可用。
- `python -m pip install -e ".[dev,desktop-preview]"`；`import movix._native` 成功。
- 原生环境可重复：`python tools/native/check_native_env.py` 全部 `ok`。
- fixture（随仓库提交，无需额外生成）：
  - `tests/fixtures/media/preview_hard_cut_project.movix.json`（V1=`preview_25fps.mp4` 0.52s → V2=`video_only.mp4` 0.4s，切点 `13/25 s`）
  - 多音频工程：`tests/fixtures/media/multi_audio_project.movix.json`
  - `tests/fixtures/media/preview_project.movix.json`（同源多 Clip 硬切对照）

## 正式入口命令

```powershell
movix tests\fixtures\media\preview_hard_cut_project.movix.json
movix tests\fixtures\media\multi_audio_project.movix.json
movix tests\fixtures\media\preview_project.movix.json
```

## 交互步骤与预期可见结果

双源硬切（`preview_hard_cut_project.movix.json`）：

1. 打开工程后按 Play。切点前画面应为 V1（`preview_25fps.mp4` 的帧号图案）。
2. 观察跨过约 0.52s 的切点：画面应在切点变为 V2（`video_only.mp4`），不得闪回 V1、不得长时间黑屏或逐帧 loading 闪烁。
3. Pause → 切点前/后各 seek 一次 → Resume：画面与 Program 时间码一致，不显示错误一侧的帧。
4. 在 Timeline 上对 V2 clip 做一次 Trim/Move 并 Undo/Redo，再重播：刷新后切点画面仍正确。
5. 切换到另一个标签再切回：旧标签暂停、位置稳定，不自动播放，不显示 stale 帧。
6. Close 标签与 Exit：无 traceback，进程退出干净。

独立音频连续播放（`multi_audio_project.movix.json`）：

7. Play 并听 A1+A2 混音：声音连续，无爆音/变速/静音跳变。
8. 跨任意视频切点：A/V 同步稳定，设备时钟不重启、不重选 audio master。
9. Pause/Resume 与切点前后 seek/scrub：声音从正确位置继续。

## 控制台/artifact 检查

- `movix --debug` 下无 traceback、无未捕获异常；Preview 错误只显示 typed 文案。
- 观察资源不持续增长（session/cache 有界）；连续多次硬切不累积旧 session。

## 结果记录

自动证据（本轮，仅覆盖入口可启动与无 traceback，不代表可见画面/声音）：

- 正式入口在物理 Windows console（P275MV 1920×1080 dpr2，默认音频 `扬声器 (USB2.0 Device)`）分别启动：
  - `movix tests\fixtures\media\preview_hard_cut_project.movix.json` 存活 30s，stdout/stderr 无 traceback。
  - `movix tests\fixtures\media\multi_audio_project.movix.json` 存活 30s，stdout/stderr 无 traceback。
  - `movix tests\fixtures\media\preview_project.movix.json`（同源对照）存活 25s，无 traceback。
- 自动门（前批已过）：Rust `cargo test` 49 passed、完整 `python -m pytest` 4172 passed；offscreen 语义 Driver 跨 V1→V2 硬切无 stale 帧。
- opt-in Workspace 工具切点邻域（scenario B，offscreen，3 次，应用回调非物理 present）：`submit_to_accept` p50 8.3–18.2 / p95 18.0–26.0 ms，`loading_gap` p50 5.9–15.2 / p95 16.3–21.1 ms，`prewarm/promotion` 3/3 次均为 1，`sessions=2`；`late_video_drop=28/30` 为 offscreen 事件循环伪影。

| 项 | 结果 | 备注 |
| --- | --- | --- |
| V1→V2 切点画面 | 用户确认通过（2026-09-25） | 正式物理 Windows 窗口目视 |
| 无 stale/loading 闪烁 | 用户确认通过（2026-09-25） | 主观可见结果；非量化 present 采样 |
| Pause/Resume | 用户确认通过（2026-09-25） | |
| 切点前后 seek/scrub | 用户确认通过（2026-09-25） | |
| 编辑/Undo/Redo 刷新 | 用户确认通过（2026-09-25） | |
| 切标签/Close/Exit | 用户确认通过（2026-09-25） | |
| A1+A2 连续声音 | 用户确认通过（2026-09-25） | 默认物理音频设备听取 |
| A/V sync | 用户确认通过（2026-09-25） | 主观同步观察；非量化时延测量 |
| 控制台 traceback | 三项入口冒烟无 traceback | 仅启动/退出，不代表完整交互 |

2026-09-25 用户回流“人工测试全部通过”，以上可见、可听及交互项据此记录为用户确认；agent 未独立目视或听取。正式入口的物理 present interval、音频延迟和持续资源占用仍无量化证据，不从主观通过推断性能保证。

## 2026-09-25 Preview 音频执行调度迁入 Rust（集成中间态；物理证据 DEFERRED）

### 能力与范围

- 能力：正式 Workspace Program Preview 的音频 work 队列/latest-wins/取消/结果接受已由 `movix._native.NativeAudioExecutor` 拥有，直接消费 Program 执行窗口的独立有序 0..N 音频贡献；共享 `movix.media.decode_and_mix_audio` DSP、`AVPreviewCoordinator` transport/master 与 Qt `QAudioSink` 设备 owner 不变。
- 直接 owner/契约：[AV Preview §24.1/§27.5](../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md)、[Program §28.4](../../docs/program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Audio Playback §13–14](../../docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)。
- 证据边界：本批只改变 Preview 音频调度 owner，不改 DSP 算法、输出格式与 Export 离线调度；offscreen/QTest 通过不替代物理声音、A/V sync、present interval 与持续资源证据。

### 前置环境

- 同上一节：Windows 物理 console（非 SSH/offscreen），默认音频设备可用。
- `python -m pip install -e ".[dev,desktop-preview]"`；`import movix._native` 成功；`python tools/native/check_native_env.py` 全部 `ok`。
- fixture：`tests/fixtures/media/multi_audio_project.movix.json`（A1+A2）、`preview_hard_cut_project.movix.json`（跨视频切点）、`preview_project.movix.json`（同源对照）。

### 正式入口命令

```powershell
movix tests\fixtures\media\multi_audio_project.movix.json
movix tests\fixtures\media\preview_hard_cut_project.movix.json
movix tests\fixtures\media\preview_project.movix.json
```

### 交互步骤与预期可见结果

1. 打开 `multi_audio_project.movix.json`，Play：A1+A2 连续混音，无爆音/变速/静音跳变；跨视频切点 A/V 同步稳定。
2. BUFFERING 期间 Pause 后 Resume（同 generation 重提交）：声音从正确位置继续，无卡死。
3. 播放中触发一次 audio clock underrun/epoch rebuffer（可短暂占用或在外部暂停设备输出）：恢复后声音连续、grid 不跳、无旧 generations 残留声。
4. 切点前后 seek/scrub、编辑后 refresh、Undo/Redo：无 stale PCM，无重复/缺失块。
5. 切标签、Close 与 Exit：无 traceback，进程退出干净，无滞留 worker/线程。

### 控制台/artifact 检查

- `movix --debug` 下无 traceback、无未捕获异常；失败只显示 typed `PlaybackError` 文案。
- 连续多次 seek/rebuffer 后 `NativeAudioExecutor` 的队列/接受身份有界，不累积旧 work。

### 结果记录

- 自动证据（本轮）：`cargo test` 54 passed（含音频 executor 5 条）；`tests/ui/test_qt_audio_playback.py` 13 条、`tests/media/test_native_audio_executor.py` 6 条覆盖真实 PyAV 多贡献混合、latest-wins、A→B→A serial stale、同 generation 重提交、取消、离线错误与关闭；完整 `python -m pytest` 通过（详见交付）。
- 历史执行时物理证据为 `DEFERRED`。共享 Rust 音频 DSP 切换后的双源硬切、连续声音、Pause/Resume、seek/scrub 与主观 A/V sync 已由用户确认通过，统一见[音频 DSP 复验记录](2026-09-13-program-audio-mixer.md#共享-rust-音频-dsp-切换复验)。本节未在该次清单执行的主动 underrun/epoch 恢复、编辑/标签生命周期，以及物理 present interval/资源量化仍待验收。
