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

- 正式入口 `python -m movix.application_entry tests/fixtures/media/preview_hard_cut_project.movix.json` 在物理 console 启动后存活 12s，stdout/stderr 无 traceback。
- 自动门：Rust 44 单测、完整 `python -m pytest` 4170 passed；offscreen 语义 Driver 跨 V1→V2 硬切无 stale 帧。
- offscreen 性能 A/B（3 次）：切点邻域 `submit_to_accept`/`loading_gap` p95 改善（p50 有波动），`late_video_drop=28/30` 为 offscreen 事件循环伪影，非物理证据。

| 项 | 结果 | 备注 |
| --- | --- | --- |
| V1→V2 切点画面 | 待用户确认 | 需物理窗口目视 |
| 无 stale/loading 闪烁 | 待用户确认 | offscreen 无 stale 已自动覆盖 |
| Pause/Resume | 待用户确认 | |
| 切点前后 seek/scrub | 待用户确认 | |
| 编辑/Undo/Redo 刷新 | 待用户确认 | |
| 切标签/Close/Exit | 待用户确认 | |
| A1+A2 连续声音 | 待用户确认 | 需物理音频设备 |
| A/V sync | 待用户确认 | |
| 控制台 traceback | 自动入口冒烟无 traceback | 仅启动/退出，不代表完整交互 |

机器/设备/工程/步骤/逐项结果由执行人填写；未执行项保持“待填写/待用户确认”，不得以 offscreen 结果替代。
