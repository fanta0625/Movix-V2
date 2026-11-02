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

## 累计人工验收清单

本节是 Preview 首个里程碑的累计人工验收入口：把“能力 × 版本 × 证据边界”集中记录一次，详细步骤仍由各单项 smoke 拥有，不重复复制。本节记录的物理证据必须在本地 Windows 物理 console 执行；正式可见窗口、真实声音、物理输入、DPI/RHI 与设备采样不得用 offscreen、临时 GUI harness 或 tests/examples 窗口替代正式 `movix`。物理 present interval 与音频设备物理延迟在无可用测量方法时标记 `NOT-MEASURED`。2026-11-05 最终集成复审在无目视/听音确认的会话中完成，只补自动证据；各物理项状态不变，新增待验收项见下节。本节只记录清单与状态，不伪造人工结果；已有用户确认保留在其版本下，不因本轮返修重置为从未验证。涉及 Save/Reopen 或修改媒体字节的用例必须使用本任务 `tests/.tmp/<task-id>/` 下的工程/媒体副本或 `Save As`，不得直接改写已提交 fixture 或受保护用户工程。

### 版本与状态图例

| 版本 | 代码态（`git log --oneline` 核实） | 人工确认 |
| --- | --- | --- |
| V-hardcut | `33b3561`/`c825742`（2026-09-25 双源硬切、切点预热、video-only stall 修复） | 用户 2026-09-25 确认 |
| V-audio | `68c8a17` 音频 DSP 工作树（落为 `8c4d0af`）/`d9a3cb2`（音频调度） | 用户确认（[音频复验](2026-09-13-program-audio-mixer.md#共享-rust-音频-dsp-切换复验)） |
| V-canvas | `ee4fde4` + `f9a085b`（Rust 最终帧 + `ProgramCanvasIntent` 原生画布构图，2026-09-28） | 用户 2026-09-28 确认（本轮） |
| V-changed | `0c016d8`（changed media 的 filmstrip/waveform 撤销与恢复，2026-09-28） | 用户 2026-09-28 确认（本轮） |
| V-milestone | `723028d`（2026-09-29 区域级可见更新代理短采的代码态；历史 `integration/preview-engine` 中间态） | 代理短采用户未目视；功能视听沿用 2026-09-28 确认（仅当时范围） |
| 当前 main | `0f83fdd` + 2026-11-05 最终集成复审工作树（转场变速/句柄与 Program instant 音频映射修复未提交） | 自动证据；物理项 `DEFERRED`（见下节） |

状态词：`CONFIRMED` 用户经正式入口观察到；`PENDING` 当前代码态需复验；`NOT-MEASURED` 尚未采集的物理指标；`DEFERRED` 环境确实不可执行或本轮无物理观察条件；`OUT-OF-SCOPE` 后续范围。

### 清单总表

| # | 能力 | 版本 | 状态 |
| --- | --- | --- | --- |
| C01 | Canvas 横竖比例、source/canvas PAR、旋转和镜像 | V-canvas | CONFIRMED（2026-09-28） |
| C02 | Canvas 编辑、Undo/Redo、Save/Reopen | V-canvas | CONFIRMED（2026-09-28） |
| C03 | Preview/Export 构图一致性（含非 1:1 Canvas PAR 的 Export 拒绝） | V-canvas | CONFIRMED（2026-09-28） |
| C04 | 双源硬切与独立多音频；audio-only/video-only/gap/EOS | V-hardcut/V-audio | CONFIRMED（2026-09-28） |
| C05 | play/pause/resume、seek/scrub、编辑刷新、标签切换与 close | V-hardcut | CONFIRMED（基线 2026-09-25；生命周期 2026-09-28） |
| C06 | changed 媒体字节变化、fresh observation、旧 filmstrip/waveform 撤销与恢复 | V-changed | CONFIRMED（2026-09-28） |
| C07 | 物理 present、声音/A-V sync、设备与资源观察 | V-hardcut/V-audio | CONFIRMED（声音/A-V sync/资源）；DXGI 捕获经返修为 Timeline `QQuickView` 表面，Preview present 未证实；区域级可见更新 cadence 代理形式短采已执行（2026-09-29）；设备延迟 NOT-MEASURED |

### 2026-11-05 最终集成复审（自动验收；物理项 DEFERRED）

- 能力：首个生产里程碑的最终集成复审——已交付编辑能力在 Program Preview、Save/Reopen 与真实 PyAV Export 之间语义一致；transport/生命周期、generation/stale/latest-wins、切标签/close/互斥与单一 native 执行器/共享 compositor 接线；本轮修复两处 time-map 集成缺陷（转场标注层/句柄取样、Program instant 音频）。
- 证据：`tests/program`、`tests/app`、`tests/media`、`tests/preflight`、`tests/export`、`tests/core`、`tests/editing` 及 Preview/transport/transition 语义 Driver/teardown 聚焦回归；修复项回归入口见 [Clip 时间映射契约](../../docs/core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md) 与 [AV Preview §27.5](../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md#275-首个生产闭环集成未完成不得合并或发布)。
- 未取得：本轮无目视/听音物理观察，未重跑 `tools/perf/preview_pixel_proxy`；严格 Preview present、最新 GUI 物理复验、物理声音/DPI 与性能均 `DEFERRED`。按 [ADR-0011 阶段限定](../../docs/adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29)，严格 present 不属于首个里程碑关闭必要门。
- 后续正式入口待验收（`DEFERRED`，环境：本地 Windows 物理 console、默认音频设备、固定窗口/DPI）：
  1. 慢速/快速拖动播放头与连续播放（C01–C05 场景），确认画面持续更新、声音连续、Pause/Resume/seek/close 可响应、控制台无 traceback；fixture 与精确步骤复用 C01–C05。
  2. 双源硬切切点（`movix tests/fixtures/media/preview_hard_cut_project.movix.json`）从上层结束前约 1 秒开始播放并重复穿过退出重叠边界：上层立即消失、下层继续；已预热切点不闪「加载中」、无旧残影、声音连续。
  3. 变速 + 转场：`movix` 打开 `tests/fixtures/media/av_sync_preview_project.movix.json`（或 `Save As` 到 `tests/.tmp/` 的副本），对含视频 Clip 在 Inspector「速度」设 `2x` 并 Apply，拖动 Fade To Color 到该 Clip 尾部并 Apply；从淡出前约 1 秒连续播放。预期：淡出区仍按 2× 源映射播放（白闪节奏与淡出前一致，不退回 1×），淡出色与结尾正确；Export 同一工程后回放应与 Preview 一致。控制台无 traceback，Project JSON 只含 `time_map`/`transitions`，无派生数据。
  4. 同工程 `movix` 导出 MP4 后回放：切点、构图、变速区音高/时长与 Preview 一致；导出目标无 `.tmp` 半成品。
- 边界：以上物理步骤未在本轮执行；自动证据不冒充物理 present、声音、DPI 或性能，也不扩大为完整 Preview 产品或发布资格。

### C01 Canvas 横竖比例、source/canvas PAR、旋转和镜像

- 能力：单源视频贡献经 Core display transform（先水平镜像、再顺时针旋转）后，按执行窗口 `ProgramCanvasIntent` 的精确有理数 fit/center/black 构图；横/竖 canvas、非方形 source PAR 与 canvas PAR。
- 版本：V-canvas（当前 HEAD）。
- 正式命令：`movix tests\fixtures\media\preview_project.movix.json`；`movix tests\fixtures\media\preview_anamorphic_project.movix.json`。
- fixture：`preview_project.movix.json` + `preview_25fps.mp4`（160×96）；`preview_anamorphic_project.movix.json` + `preview_anamorphic_2to1.mp4`（声明 2:1 source PAR）。**旋转**可用 `video_rotated.mp4`（容器 display matrix 顺时针 90°）经正式 Media Import 导入新工程；**镜像**必须来自媒体的真实 display matrix——正式 Import 会用 `CadenceProbeMode.FULL_SCAN` 观察并把 `display_transform` 持久为声明，preflight 会把它与物理媒体重新对比，因此**工程级伪造 `mirrored_horizontally=true` 会被正确以 `source_declaration_mismatch` 拒绝**，不能作为镜像输入。仓库无已提交镜像媒体，本轮用仓库自带 ffmpeg 的 `-display_hflip` 重封装生成真实带水平镜像 display matrix 的媒体，再经正式 Import 建立声明。**非 1:1 canvas PAR** 可直接在 Program Settings 的 PAR 输入框设置，无需新 fixture。
- 前置环境：本地物理 Windows console；`python -m pip install -e ".[dev,desktop-preview]"`；`import movix._native` 成功。
- 精确操作：打开工程 → 在 Program Settings 把 canvas 改为 1920×1080、再改为 1080×1920，并分别设置 PAR 1:1 与例如 2:1 → Apply；对 anamorphic 工程检查黑边与三色带；导入旋转/镜像素材工程并播放。
- 预期可见结果：横 canvas 下 160×96 源为 1800×1080 内容 + 左右各 60px 黑边；竖 canvas 为 1080×648 + 上下各 636px 黑边；anamorphic 2:1 源为 1920×576 + 上下各 252px 黑边，红/绿/蓝带顺序与显示轴一致；旋转 90° 后宽高交换、方向正确；镜像左右翻转；无拉伸、无裁剪、无截断。
- 控制台/artifact 检查：`movix --debug` 无 traceback；不可表示或超预算几何只显示 typed `media_image_conversion_failed`，不截断、不降分辨率、不伪造帧。
- 当前状态与证据边界：`CONFIRMED`（2026-09-28，用户经正式 `movix` 回报：横/竖 canvas、source/canvas PAR、旋转 90°、水平镜像、黑边与比例均正确；基于 HEAD `0c016d8` + 本轮重建 native 二进制）。自动回归（offscreen，非人工证据）：`tests/ui/test_qt_preview_canvas.py` 覆盖持久 canvas 构图、竖 canvas、编辑重构图 + Undo/Redo、Save/Reopen 与真实 anamorphic source PAR。

### C02 Canvas 编辑、Undo/Redo、Save/Reopen

- 能力：Program Settings canvas 编辑经统一 history 提交，Preview 按新 canvas 重构图且不显示 stale 帧；Undo/Redo 与 Save/Reopen 保持同一 canvas。
- 版本：V-canvas。
- 正式命令与 fixture：同 C01（`preview_project.movix.json` / `preview_25fps.mp4`）。
- 前置环境：同 C01。
- 精确操作：把 `preview_project.movix.json` 复制到本任务 `tests/.tmp/<task-id>/` 后打开（或用 `Save As` 指向该目录）→ Program Settings 改 canvas 为 1080×1920 → Apply → Undo → Redo → Save → 关闭 → 重开；不得直接 Save 已提交 fixture。
- 预期可见结果：每次 Apply/Undo/Redo 后 Preview 立即按对应 canvas 重构图，无旧帧残留；dirty 与 history entry 正确；Save 后重开仍是 1080×1920。
- 控制台/artifact 检查：`movix --debug` 无 traceback；Project JSON 只持久 `ProgramSettings.canvas`，无派生帧数据。
- 当前状态与证据边界：`CONFIRMED`（2026-09-28，用户经正式 `movix` 回报 Apply/Undo/Redo/Save-Reopen 均按新 canvas 重构图、无旧帧残留）。自动回归：`tests/ui/test_qt_preview_canvas.py`（离线，不替代正式入口）。

### C03 Preview/Export 构图一致性

- 能力：Preview 与 Export 消费同一 Program 贡献/source mapping/层序/§11 fit 语义；bounded anamorphic source PAR（`1/16`–`16`）在 Export 归一化为 square 输出。
- 版本：V-canvas（构图）；V-audio（音频 Export 对照）。
- 正式命令：Preview 用 C01 的工程；Export 走正式 Export 入口把 `preview_project.movix.json` 与 `preview_anamorphic_project.movix.json` 导出为 MP4 后回放。
- fixture：同 C01。
- 前置环境：本地物理 Windows console；Export 需要 PyAV 与 `movix._native` 同时可用，缺失时启动前 `BLOCKED`。
- 精确操作：同一工程分别 Preview 播放与 Export，逐段对比切点、构图、黑边与相对时间；对 anamorphic 源确认 Export 为 square-pixel 输出。
- 预期可见结果：Preview 与 Export 的 source time/层序/构图逐段一致；anamorphic 源在 Export 中按显示轴等比 fit 后 `setsar=1`，不残留非方形像素。
- 控制台/artifact 检查：导出目标为完整文件、无 `.tmp` 半成品；`movix --debug` 无 traceback。
- 非 1:1 Canvas PAR：Export 按现有契约在 `src/movix/export/planning.py` 以 `export_preset_unsupported` 拒绝，**这是既有契约行为，不是待修功能**；Preview 仍支持非 1:1 canvas PAR。
- 当前状态与证据边界：音频/主观 Export 一致性 `CONFIRMED`（2026-09-25，V-audio）；canvas 构图一致性亦由用户于 2026-09-28 经正式入口回报 Preview/Export 逐段一致，且非 1:1 Canvas PAR 的 Export 按契约以 `export_preset_unsupported` 拒绝。

### C04 双源硬切与独立多音频；audio-only/video-only/gap/EOS

- 能力：V1→V2 不同物理文件硬切画面正确、无 stale/loading 闪烁；独立 A1+A2 跨切点连续；audio-only、video-only、gap、零贡献静音与 EOS 均为 first-class。
- 版本：V-hardcut（画面硬切/A1+A2/A-V sync）；V-audio（DSP owner 与多贡献声音）。
- 正式命令：`movix tests\fixtures\media\preview_hard_cut_project.movix.json`；`movix tests\fixtures\media\multi_audio_project.movix.json`；audio-only 用 `movix tests\fixtures\media\audio_only_project.movix.json`；video-only 用 `movix tests\fixtures\media\preview_project.movix.json`。
- fixture：`preview_hard_cut_project.movix.json`（V1=preview_25fps.mp4 0.52s → V2=video_only.mp4）、`multi_audio_project.movix.json`、`audio_only_project.movix.json`、`preview_project.movix.json`。
- 前置环境：本地物理 Windows console，默认音频设备可用。
- 精确操作：见本文件上文“交互步骤与预期可见结果”双源硬切 1–6 与独立音频 7–9；audio-only 工程确认无视频请求且声音正常；video-only 确认规范静音且画面正常；gap/EOS 用 `multi_audio_project` 与含 gap 的工程。
- 预期可见/可听结果：切点前显示 V1、切点后显示 V2，不闪旧侧、不逐帧 loading；A1+A2 连续、无爆音/变速/静音跳变；跨切点主观 A/V sync 稳定；audio-only 有声音无画面；gap 清内容、EOS 停止；失败音频不被降级为规范静音。
- 控制台/artifact 检查：`movix --debug` 无 traceback；session/cache 有界、多次硬切不累积旧 session。
- 当前状态与证据边界：双源硬切、A1+A2 连续声音、主观 A/V sync、gap/EOS/静音语义 `CONFIRMED`（2026-09-25，V-hardcut/V-audio）。audio-only/独立 Audio 曾由历史“独立音频 001S/001S2”任务在本机正式 `movix PATH_TO_PROJECT` 人工 VERIFIED（见 Context，早于 native Preview 视频执行切换）；在本 native 引擎下曾未单独复验；audio-only/video-only 独立场景已由用户于 2026-09-28 经正式入口回报通过。

### C05 play/pause/resume、seek/scrub、编辑刷新、标签切换与 close

- 能力：Program transport 与生命周期；编辑刷新后恢复 fresh 结果；切标签/close 撤销旧接受权。
- 版本：V-hardcut（基础 transport）。
- 正式命令：`movix tests\fixtures\media\preview_hard_cut_project.movix.json`；`movix tests\fixtures\media\multi_audio_project.movix.json`。
- fixture：同 C04。
- 前置环境：本地物理 Windows console。
- 精确操作：见本文件双源硬切步骤 3–6 与音频步骤 2–5；另在播放/暂停下做 Clip trim/move 与 Undo/Redo、AB 双标签切换与 Close/Exit。
- 预期可见/可听结果：Pause/Resume 从稳定位置继续；seek/scrub 使用正确位置、scrub 静音；编辑刷新不显示 stale 帧/PCM；切标签暂停旧标签、B 不沿用 A 状态；Close/Exit 无残留声或迟到结果。
- 控制台/artifact 检查：`movix --debug` 无 traceback；进程退出干净、无滞留 worker。
- 当前状态与证据边界：基础 transport `CONFIRMED`（2026-09-25，V-hardcut）；该确认早于 V-canvas 与 V-changed；其余 transport 场景与物理生命周期（编辑刷新、双标签、Close/Exit）已由用户于 2026-09-28 经正式入口回报通过。

### C06 changed 媒体字节变化、fresh observation、旧 filmstrip/waveform 撤销与显式恢复

- 能力：同一路径媒体字节变化后，fresh observation 将当前签名与持久 `ExpectedMediaBaseline` 分类为 `changed`（`MediaBaselineChanged`）；受影响 Asset 的旧 filmstrip/waveform 接受权被撤销，新字节不得冒充有效节目；显式恢复后才按新 revision 重新取样。owner 与契约：[Expected Media Baseline §18](../../docs/media/EXPECTED_MEDIA_BASELINE_V0_1.md)（changed/missing 区分与恢复矩阵）、[Filmstrip §9](../../docs/media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)、[Waveform §9](../../docs/media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md)。
- 版本：V-changed（`0c016d8`）。
- 正式命令：`movix`（打开任务副本工程）；观察与恢复经正式 Media Panel 的 Recheck 与 Strict Relink/Replace/Stream Reselect review。
- fixture：任务副本。已提交的 `tests/fixtures/media/linked_av_project.movix.json` 其 Asset baseline 为 `None`（unverified），**不能**用于 `changed`；副本需先经正式 Media Import/Replace 建立 baseline。
- 前置环境：本地物理 Windows console；`python -m pip install -e ".[dev,desktop-preview]"`；`import movix._native` 成功；默认音频设备可用（waveform 需要音频流）。
- 准备（A，仅写清单，本轮不实际变更媒体）：
  - 在 `tests/.tmp/<task-id>/c06/` 建立任务副本目录，复制一份含真实视频与音频流的素材（例如 `tests/fixtures/media/av_multistream.mp4`，或用 `tests/fixtures/media/generate_preview_fixture.py` 生成同规格素材）到该目录。
  - 用正式 `movix` 新建工程，**经正式 Media Import 导入副本媒体**，让持久 `ExpectedMediaBaseline` 针对副本建立；把该 Clip 放到 Timeline 使 filmstrip 与 waveform 进入 ready。
  - 用 `Save As` 把工程存到同一副本目录，使工程 target 仍解析到副本媒体（媒体与工程同目录，相对或绝对 target 均可）；不依赖原 fixture 的文件位置。
  - 复制会改变 `file_identity`（device:inode）与 mtime，不能沿用原 fixture 的 baseline；因此必须针对副本重新建立 baseline，而不是假设复制后自动合法。
  - 不改写已提交 fixture（`tests/fixtures/media/*`）或受保护用户工程 `test/测试用/test02.movix`。
- 制造 changed（B）：
  - 先经正式 `movix` 播放/滚动，确认副本媒体的 filmstrip 与 waveform 均为 ready 的有效样本。
  - 在原副本路径上把媒体字节改为**另一份仍可解码**的内容（保持同一容器/stream 结构，例如生成一份同规格、不同像素/PCM 的 MP4），路径不变。
  - 改名/移除文件造成的是 `missing`/`offline`，**不能**代替 `changed`（见 Expected Media Baseline §18.3 矩阵）。
  - 触发 fresh observation 的真实产品操作：在 Media Panel 选中该 Asset 点击 **Recheck**（只读、不建立命令/history），确认其状态为 `changed`/`BLOCKED`；Preview/Export 启动前 preflight 同样以 typed `changed` 阻止消费。
  - **不得先做 Replace 再声称已覆盖 changed 撤销**：Replace 属于下面的显式恢复，不能替代撤销检查本身。
- 检查撤销（C）：
  - 在 Timeline 触发一次使 `project_revision` 变化但不改变该 Asset 的普通结构编辑（或重新激活该标签），使 Timeline resource runtime 重新观察；受影响 card 的 filmstrip/waveform 接受权被撤销（`changed` 观察不被接受，不重建为 READY）。
  - 不得接受新字节为有效节目：观察期内不得出现新的 READY 样本、不得把旧图冒充当前样本、旧观察的迟到交付不得恢复旧图片；cell 显示诚实 `pending`/失败占位，错误原因由同一 Clip 既有 resource visual 表达。
  - 被动观察与派生结果处理（Recheck、filmstrip/waveform 撤销）不改变 Project/history/dirty/revision（[Expected Media Baseline §18.5](../../docs/media/EXPECTED_MEDIA_BASELINE_V0_1.md)）。
- 显式恢复（D）：
  - `changed` 的正式恢复路径是 **Strict Replace**：用 fresh 候选媒体原子替换同一 Asset 的 target、映射 Stream 媒体事实与 baseline，保留 Asset/Stream/binding/Clip identity。
  - **Relink 不重置 expected baseline**：它只在候选 content/revision/stream 与旧 baseline exact match、唯一允许差异为 location 时成立，因此不能接受 changed 字节；恢复原字节后才可用于位置修正。Stream Reselect 对 changed evidence 拒绝并引导独立 Strict Replace。**所有恢复命令不等价。**
  - 恢复成功（一个 Project 事务、恰好一个 history entry、Project revision `+1`、dirty 变化）后 Timeline 从 fresh Project 重建并重新取样；此时才出现按新 revision 的 READY 样本，且不出现旧图回跳。
  - 显式恢复的 history/dirty/revision 副作用按各自 Contract 检查，**不统一要求零副作用**（只有被动观察与派生结果处理要求零工程副作用）。
- 控制台/artifact 检查：`movix --debug` 无 traceback；所有副本与产物只落在 `tests/.tmp/<task-id>/`，不写入已提交 fixture 或受保护用户工程。
- 覆盖关系：[filmstrip smoke](2026-09-28-timeline-filmstrip.md) 的 **F09**（触发 Relink/Replace/Reselect changed 媒体）与 [waveform smoke](2026-09-29-timeline-waveform.md) 的 **W09**（Replace/Relink/Reselect 或修改磁盘文件后重开）覆盖同一 changed 撤销/重建边界；**B06 不是 changed 端到端步骤**——它是“编辑后未受影响 Clip 的图片保留”场景（filmstrip smoke 已知 FAIL F-FAIL-03 的复验）。
- 当前状态与证据边界：`CONFIRMED`（2026-09-28，用户经正式入口回报 Recheck 显示 `changed`、旧样本被撤销、Strict Replace 后才按新 revision 重新出现 READY）。该修复晚于所有历史人工确认，属于**相邻 filmstrip/waveform 修复验收，不是 Rust executor 缺陷**。自动证据（offscreen，非人工）：`0c016d8` 的 filmstrip 23 passed、相关语义 6 passed；完整 pytest 4290 passed / 5 skipped / 4 warnings（退出码 0）。

### C07 物理 present、声音/A-V sync、设备与资源观察

- 能力：§27.4/`PPC-REQ-145`–`151` 要求的物理 console 观察：声音、A/V sync、present interval、loading/drop/rebuffer 与 CPU/GPU/内存峰值。
- 版本：V-hardcut/V-audio（已确认部分）；V-canvas（2026-09-28 用户经正式入口已确认）。
- 正式命令：本文件三项 `movix tests\fixtures\media\*.movix.json` 入口；观察工具见 [preview_workspace_baseline](../../tools/perf/preview_workspace_baseline/README.md)（opt-in、非产品路径）。
- fixture：`preview_hard_cut_project.movix.json`、`multi_audio_project.movix.json`、`preview_project.movix.json`。
- 前置环境：本地物理 Windows console，默认音频设备（历史确认设备示例：P275MV 1920×1080 dpr2 + 默认 USB 音频设备）；`psutil` 可选。
- 精确操作：正式 `movix` 播放并听取声音、观察切点与 seek/scrub；同时/另轮记录应用级 request/decode/Qt accept/panel 阶段与进程 CPU/RSS；本轮已用 PresentMon 独立采集正式进程目标 PID 中捕获的 DXGI swapchain present；该 swapchain 的呈现表面归属已在同日返修中修正为 Timeline `QQuickView` 子窗口（见下文物理性能门节）。
- 预期可见/可听结果：声音连续、主观 A/V sync 稳定；无错误帧/stale；资源不持续增长。
- 控制台/artifact 检查：`movix --debug` 无 traceback；perf 报告落在 `tests/.tmp/`，不承诺阈值。
- 当前状态与证据边界：
  - `CONFIRMED`（2026-09-25 V-hardcut/V-audio；2026-09-28 用户经正式入口复验覆盖 V-canvas/V-changed）：主观声音、主观 A/V sync、DPI/RHI 显示、启动/退出无 traceback、资源不持续增长观察。
  - `MEASURED`（2026-09-28，PresentMon 2.6.0 + PDH + psutil，正式 `movix` 渲染进程）：目标 PID 捕获的 DXGI swapchain present interval（归属为 Timeline `QQuickView` 子窗口，见返修节）、进程 CPU/RSS 与 GPU engine 利用率峰值（实现、数值与测量层见下文 [物理性能门](#物理性能门已有证据与最小剩余工作2026-09-28)）。
  - `MEASURED`（2026-09-29，正式工具 `tools/perf/preview_pixel_proxy/`，agent 执行、程序化读取像素；功能视听证据复用 2026-09-28 用户确认）：正式 `movix` 播放期 Preview 固定屏幕矩形区域级可见更新 cadence 17.7–21.3 次/秒（p50 43–49ms），静止 Preview 0 变化，run1/run2 的 Media 对照 0 变化（run3 只采 Preview、未采对照）；属本阶段接受的最小物理播放证据代理，**不是** present interval，证据不足以归因产品丢帧（见上节“正式短采执行”）。
  - `NOT-MEASURED`：音频设备物理延迟、外部光学 present、DPI/RHI backend、正式进程内部 loading/drop/rebuffer 计数（需 `--debug`，本轮未取）；正式入口持续 CPU/内存峰值不再“沿用应用级基线”而是本轮直接测得。
  - 测量含义：主观 A/V sync/声音确认不等于物理 present cadence 或设备延迟保证；`preview_workspace_baseline` 是应用级回调/进程观察，不是物理 present；PresentMon 测得的是 **Timeline `QQuickView` 子窗口的 DXGI swapchain cadence**（2026-09-28 返修归属），不是 Preview 控件级帧率、不是整窗合成，也不是光学 scanout；单机基线不外推为 SLA。
  - 物理性能门的完整账目、精确缺口与最小下一步见下文 [物理性能门](#物理性能门已有证据与最小剩余工作2026-09-28)。

### 自动证据复用与退出码

本节只复用已登记证据，不因纯文档返修重跑全量。下表每行是**历史代码态**；`V-audio`、`V-canvas` 与 HEAD 是不同代码态，**不能声称完全一致**，其覆盖范围与相对 HEAD 的复用理由见最后一列。HEAD 生产代码在本轮文档返修中未改动；`V-changed` 与当时 HEAD `0c016d8` 为同一提交，其后 `4e0d9f7`/`723028d` 不触及 Preview 执行代码。

| 代码态 | 证据（历史） | 退出码/结果 | 覆盖范围与复用理由 |
| --- | --- | --- | --- |
| V-canvas（`f9a085b`） | Rust 106 passed；Canvas/桥接聚焦 137 passed；hard-cut 修正后独立 10/10；相关回归 3 passed | 均为通过；该批前面全量 pytest 曾 4284 passed / 5 skipped / 1 failed（退出码 1，已知 filmstrip 失败，后由 `0c016d8` 修复） | 只覆盖 Rust `NativeVideoExecutor` 最终帧与 `ProgramCanvasIntent` 原生画布构图及其聚焦回归；不含 `0c016d8` changed-media 撤销修复，因此 Canvas/构图结论可复用、不覆盖 changed-media，也不代表 HEAD |
| V-changed（`0c016d8`） | 完整 `python -m pytest`；随后仅测试返修 | 4290 passed / 5 skipped / 4 warnings，退出码 0；返修后 filmstrip 23 passed、相关语义 6 passed，退出码均 0 | 与当前 HEAD 同一提交；覆盖 changed-media 撤销与共享 filmstrip/waveform 接受回归 |
| V-audio（`68c8a17` DSP 工作树） | Rust 75 passed；聚焦 193 passed / 5 skipped；公共导入与相关检查 575 passed | 完整 pytest 4269 passed / 6 skipped / 1 failed（退出码 1，历史数字保留；稳定失败后已由 `0c016d8` 修复） | 只覆盖音频 decode/resample/mix owner 切换；`ee4fde4`/`f9a085b`（Canvas）与 `0c016d8`（changed media）不改变音频 owner，因此音频结论可复用，但不覆盖 Canvas/PAR 与 changed-media |

- 上述跳过项中的 **5 项 provider/build PCM reference skip** 按 [Audio Contract §15.4](../../docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md#154-仍依赖具体-resampler-的属性与证据缺口) 解释：`provider_reference` 只对冻结 provider/build 记录 PCM SHA-256，属契约允许的环境指纹门控；规范 `window`/`count`/完整覆盖与稳定错误码只要 decoder 可用就始终断言，不因环境漂移跳过。不为消除 skip 改写 golden，也不声称全部音频测试被跳过，更不制造全绿。历史测试数字与失败含义保留，不追溯改写。
- 纯文档返修未使上述历史证据失效；以上证据只覆盖其代码态。当前 HEAD 的 git-ignored `.pyd` 已于 2026-09-28 对 clean 的当前 native 源码强制重编并重新导入核验（见下节）；本轮**实际运行**了 Rust `cargo test` **106 passed**、聚焦 pytest **83 passed**、program/preflight **25 passed**（均退出码 0），但**未重跑全量 pytest**。如后续代码态变化，需按风险补测并报告真实退出码。

### 本轮 native 重建与 Windows 正式入口复验（2026-09-28）

本节只记录可复现的机器证据；**C01–C06 与 C07 已观察项目**于 2026-09-28 由用户经正式 `movix` 集中回报通过（范围见各条与总表），C07 中物理 present、GPU 利用率峰值与音频设备端延迟仍未测量。

- 环境与工具链：`python tools/native/check_native_env.py --json` 退出码 0（rust-toolchain/cargo/msvc-vcvars/ffmpeg-provider/libclang 全部 ok；cargo/rustc 1.98.1）。
- 当前二进制对应关系：`git status` 显示 `native/` clean，HEAD `0c016d8` 不修改 native owner；先 `cargo build --release` 报 fresh，再对全部 `native/movix_native/src/*.rs` 强制重编（`Compiling movix-native`），说明旧 `.pyd` 与源码一致但仅凭 mtime/import 不足；随后安装的新 `.pyd` sha256 `725574444f32d5f3853728df58e0d8da2fc3157f8757c794a583ba01c8f502bc`（`build_native.py --release` 退出码 0，bundle 7 个 provider DLL）。
- 加载共存：新进程经生产 loader `movix.media._native.load_native_module()` 导入 `E:\projects\Movix-V2\src\movix\_native.pyd` 成功，与 PyAV 17.1.0（libavcodec 62.28.101）共存；`NativeAudioMixer()` 可构造。
- Rust 单测：`python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml` → **106 passed; 0 failed**，退出码 0。
- 聚焦自动回归（offscreen，非人工证据）：`tests/ui/test_qt_preview_canvas.py`、`tests/ui/test_qt_timeline_filmstrip.py`、`tests/ui/test_qt_timeline_waveform.py`、`tests/media/test_native_audio_executor.py`、`tests/media/test_preview_video_session.py` → **83 passed**，退出码 0。
- 验收输入（全部在 git-ignored `tests/.tmp/preview-windows-acceptance/`，可丢弃）：committed 5 个工程的副本与媒体；生成 2s/25fps 容器 90°CW 旋转媒体与 `preview_rotated_project.movix.json`；`preview_mirrored_project.movix.json`（媒体由仓库自带 ffmpeg `-display_hflip` 重封装生成真实水平镜像 display matrix，经 `FULL_SCAN` 正式 Import 建立声明）；changed-media 用 `c06/media_a.mp4`（生产 import 路径建立 baseline）+ 结构相同、可解码的 `c06/media_a_changed.mp4`（物理 stream facts 相同、字节/大小不同）与 `c06/changed_media_project.movix.json`、原字节备份 `media_a_original.mp4`。运行手册见 `tests/.tmp/preview-windows-acceptance/RUNBOOK.md`。
- 输入合法性（offscreen 校验）：8 个工程经生产 reader `Project.load_json` 全部加载成功；`preview_rotated/mirrored/anamorphic` 经 `evaluate_full_program`+`compile_program_execution_window` 得到预期的 `ProgramCanvasIntent` 与 display transform（旋转 90° / 镜像 true / 2:1 source PAR）。
- 正式入口启动冒烟：以普通 `movix`（不加 `--debug`，避免写受保护 `movix-debug.log`）打开 `projects/preview_project.movix.json`，12s 后进程存活、控制台无 traceback。
- 输入修正（本轮实际踩到并修正）：首次准备的 `preview_rotated_project` 用默认 cadence probe（`NONE`）持久出 `frame_rate_mode=unknown`，而正式入口观察用 `FULL_SCAN` 得到 `constant`，preflight 判 `source_declaration_mismatch`；`preview_mirrored_project` 首次把镜像写为工程声明但媒体无镜像 display matrix，preflight 同样以 `source_declaration_mismatch` 拒绝。两者都是输入准备错误，**不是产品缺陷**：正式 Media Import 用 `FULL_SCAN`，且 display transform 声明必须与物理媒体一致。已用 `FULL_SCAN` 重探并用真实媒体重建两个工程。
- 输入复验（offscreen，非人工证据）：重建后的旋转工程显示为竖幅适配（`x=100` 在黑边、中心为内容），镜像工程 `mirrored(cx) == 基线(1919-cx)` 逐点成立（8/8）；两者 `has_preview_image=True`、画布 1920×1080。受保镜像输入由仓库自带 ffmpeg `-display_hflip` 重封装生成（不新增依赖）。
- 结果：2026-09-28 用户经正式入口回报 **C01–C06 与 C07 已观察项目通过**（含 Canvas/PAR/旋转/镜像、Canvas 编辑·Undo/Redo·Save-Reopen、Preview/Export 构图一致性、双源硬切与 A1+A2、audio-only/video-only/gap/EOS、生命周期、changed media 的 Recheck/撤销/Strict Replace 恢复）；确认基于当前 HEAD `0c016d8` + 本轮重建 native 二进制。**C07 未测项目仍未完成**：GPU 利用率峰值已测得；DXGI present 事件已捕获但归属经返修正为 Timeline `QQuickView` 表面，Preview present 仍未证实；音频设备端物理延迟为 `NOT-MEASURED`（见下节）。不据此迁移渲染/音频 owner，也不外推为性能达标。
- 证据边界：该确认是用户在其物理桌面上的实际观察，agent 未独立目视或听取；`--debug` 未使用（避免写受保护 `movix-debug.log`），受保护文件未改动。

### 物理性能门：已有证据与最小剩余工作（2026-09-28）

功能验收（C01–C06 与 C07 已观察项目）已完成；[ADR-0011](../../docs/adr/0011-independent-contribution-program-preview-engine.md) 的物理性能门（`Status: Accepted architecture; physical performance remains an open gate` 与 `Ownership And Cutover`：同 fixture 的物理 console run 必须报告 sound、A/V sync、present intervals、loading/drop/rebuffer、peak CPU/GPU/memory）在本轮之前缺 present interval 与 GPU 利用率峰值证据。本轮已对**正式 `movix`** 完成这两项物理采样（官方 PresentMon 2.6.0 + PDH `GPU Engine` + psutil）；GPU 利用率峰值证据已取得，但 present interval 的**呈现表面归属已在 2026-09-28 返修中修正**：捕获到的是 Timeline `QQuickView` 子窗口的 DXGI swapchain，Preview 呈现未被覆盖，因此 present interval 对 Preview 仍为缺口。门是否满足仍需按实际结果评估，且最终集成复审未完成。本节只做账目、测量定义、实际结果与剩余缺口说明，不新增数值 SLA、固定 campaign，也不要求扬声器端物理延迟或购置设备。

#### 已有 artifact（可复用范围与限制）

| 项 | 事实 |
| --- | --- |
| 路径 | `tests/.tmp/preview-perf-physical-baseline/`（`artifacts/physical_baseline.json`+`control_A3.json`、`isolated/*`、`decode/*`；git-ignored、可丢弃） |
| 代码态 | `integration/preview-engine` @ `3aaca4f`（2026-09-25，集成未完成）；**早于**原生画布构图 `f9a085b` 与 changed-media `0c016d8` |
| 采集环境 | 物理 Windows console，`--native`（`offscreen=false`）；Windows 11 10.0.26200；AMD64 Family 25 Model 33，12 logical CPU；P275MV 1920×1080 dpr2（3840×2160）160 Hz；默认 USB 音频设备；PyAV 17.1.0 + FFmpeg 8.0 libs；warm OS cache（未提权、未 flush） |
| 已测（workspace baseline） | worker→Qt accept、`qimage_convert`、panel pixmap/scale/apply、panel paint cadence（**应用级代理**，非 scanout）、app `late_video_drop`/`buffering_entries`/`frame_to_loading`、audio underrun 诊断、process CPU/RSS/VMS/threads 峰值、GPU Engine 计数器实例存在性查询、RGB24→QImage 隔离微基准 |
| 未测（该 artifact `coverage.not_measured` 明确列出） | `session_open`、`session_seek`、`decode_at`、`prefetch_decode`、`rgb_convert_inside_rust`、`submit_to_worker_start`、`worker_start_to_decode_done`、`decode_done_to_accept`；`present_measurement.physical_present_interval.measured = false`（**该 artifact 自身**记录理由：当时 PresentMon 未安装、ETW 需管理员而进程未提权；2026-09-28 已证实 PresentMon 2.6.0 可在本机非提权运行并完成采样，见下节）；GPU 利用率百分比；音频设备端物理延迟；DPI/RHI backend；sound 由人工主观确认（非该 artifact） |
| decode baseline 分项 | `decode/decode_1..3.json` 的 `open`/`seek`/`decode` 分项全为 0 且 `open_calls=0`：该工具包装的是 `av.open` 等 Python/PyAV 路径，未覆盖 Rust 内部阶段，因此这些分项记为**未捕获/不可用**，不是零耗时；`total`/`python_boundary`/`convert` 与 session 计数仍是有效数据。原始 artifact 不改写 |
| 可复用边界 | 只覆盖 `3aaca4f` 的 app/音频/CPU/RSS 与应用级 drop/rebuffer，**不能**外推当前 HEAD 的视频路径（`f9a085b` 已把 display transform + canvas 构图移入 native executor）；该 artifact 物理 present 无任何记录 |
| 本轮正式入口物理采样 | `tests/.tmp/preview-present-validation/run2/`、`run3/`（各含 `present.csv`、`gpu_engine.csv`、`capture.json`）；应用级 harness 补充 `harness/native_A_G_3x.json`；工具 `PresentMon-2.6.0-x64.exe`、`capture.py`。全部 git-ignored；原始数据保留至归属/归档审查完成，不再承诺“复审后即可清理”。2026-09-28 返修的新证据见 `tests/.tmp/preview-present-attribution/` 与归档 `tests/tools/preview_present_attribution/` |
| 本轮代码态 | `integration/preview-engine` @ `0c016d8`（当前 HEAD，集成未完成）；native 二进制为 2026-09-28 对 clean 当前源码重编的 `.pyd` |

README 记录的 2026-09-25 offscreen post-fix 观察（`late_video_drop`/`frame_to_loading` 归零）**不是**物理 present 证据。

`preview_workspace_baseline` 的 `--native` 只表示该诊断 harness 自建 `QApplication`/`WorkspaceWindow` 时改用可见窗口（`offscreen=false`），它仍是诊断 harness，不是正式 `movix` 启动入口；即使窗口可见，也不能单独关闭正式入口物理门。

#### 精确缺口

以下缺口的**状态已按本轮实际结果更新**；证据只覆盖其代码态与所列条件。

1. **物理 present interval**：2026-09-28 已用 PresentMon 2.6.0 对正式 `movix` 采集，但返修确认捕获的是 Timeline `QQuickView` 子窗口的 DXGI swapchain；本次配置下未取得可归属 Preview 的呈现事件，故该缺口对 Preview 仍未关闭。2026-09-29 的非提权 GDI/DWM ETW 采样进一步确认：movix 的 `DirtyRectUpdate` 只给出**整窗**脏区（无法分离 Preview 子区域），且缺 `hLogicalSurface`↔`surfaceLuid` 桥接（见下文续节）；Preview 呈现仍只能靠区域像素采样代理，且需 Accepted 接受。
2. **GPU 利用率峰值**：本轮已用 PDH `GPU Engine(*)\Utilization Percentage` 按 PID/adapter/engine 采集，3D engine 峰值 `0.145%`，其余 engine 与 Video Codec Engine 为 `0%`。
3. **正式进程内部 loading/drop/rebuffer/underrun**：正式入口自身诊断需 `--debug`，而 `--debug` 固定写受保护 `movix-debug.log`，本轮未取；仅由应用级 harness 补充并单独标注来源。
4. **音频设备端物理延迟、DPI/RHI backend、外部光学 present**：仍 `NOT-MEASURED`；sound/A-V sync 沿用 2026-09-25/28 主观确认。
5. **fixture/hash、设备、cold/warm 与竞争条件**：本轮使用固定 1080p Long-GOP fixture（sha256 `e38a223be255be9661f4ff5b443013e29521f7513da2f88fb4d023b58d5076a2`，6 段拼接 36s）与 warm cache；标签/Export/AI 竞争压力未单列（属 §14.1 观察矩阵，不是当前固定门）。

#### 本轮正式入口物理采样（2026-09-28，HEAD `0c016d8`）

工具与归属：

- 官方 **PresentMon 2.6.0** standalone console（`https://github.com/GameTechDev/PresentMon/releases/download/v2.6.0/PresentMon-2.6.0-x64.exe`，SHA-256 `b2a706bc6ad475749e3b7e3409263aa1e6906d45bdcf993f6dbc0f660188f1af`）。以**普通用户**（非管理员；token 含 `BUILTIN\Performance Log Users`）成功启动 ETW 会话，未安装 service/overlay，未持久改 PATH。无官方校验值资产；SHA-256 由本地 `certutil` 计算，签名核验因本机 PowerShell Security 模块不可用未完成。
- 目标进程：正式 `movix` 的渲染进程 `pythonw3.13.exe`，按本任务实例实际 PID 绑定（run2 PID `431808`；启动器为独立进程）。用户另一 `preview-rotated` 实例未受影响。
- 命令（可复现）：`PresentMon-2.6.0-x64.exe --process_id <渲染PID> --session_name <name> --output_file <task>/present.csv --write_display_metadata --timed <秒> --terminate_after_timed --no_console_stats`；同窗用 psutil 以 `0.1s` 间隔采样进程 CPU/RSS/threads，并用 `typeperf "\GPU Engine(*)\Utilization Percentage" -si 1 -sc <秒> -f CSV -o <task>/gpu_engine.csv` 采样 GPU engine。任务本地编排脚本 `tests/.tmp/preview-present-validation/capture.py` 属一次性工具。命令可重新测量，但不能恢复此次历史观察；原始 `present.csv`/`capture.json` 保留在 `tests/.tmp/preview-present-validation/`，在归档审查完成前不清理副本。
- 输入：`tests/.tmp/preview-present-validation/projects/long_playback.movix.json`（6 段 6s 拼接，36s；media SHA-256 `e38a223be255be9661f4ff5b443013e29521f7513da2f88fb4d023b58d5076a2`），经生产 reader `Project.load_json` 校验。
- 设备/窗口：显示器 P275MV 160 Hz，1920×1080 逻辑 / 3840×2160 物理，DPR 2.0；默认 USB 音频设备；warm OS cache（未提权、未 flush）。run2 窗口 `3000×2060`（1500×1030 逻辑），run3 最大化 `3840×2064`（与用户日常全屏一致）。

present interval 结果：

| run | 窗口 | 覆盖播放窗 | presents | 平均 fps | interval p50 | p95 | max | >80ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| run2 | 3000×2060 | 76.3s | 1258 | 16.5 | 51.1ms | 121.4ms | 1307ms | 217/1257 |
| run3 | 3840×2064 | 9.3s（用户回放落在采样窗末端） | 123 | 13.1 | 71.5ms | 151.1ms | 224ms | 42/122 |

- 全部事件属目标 PID，`PresentRuntime=DXGI`、`PresentMode=Composed: Flip`、单一 `SwapChainAddress`（`0x23BEC54B560`）、`VidPnSourceId=0`、`LayerIndex=0`。**原“`QQuickView` 经 `createWindowContainer` 与 Preview 共用顶层窗口同一 swapchain、测得整窗合成 cadence”的推断已撤回**（Qt 官方文档说明 `createWindowContainer` 嵌入的是 native child window，不保证共享 swapchain；Preview 当前经 `QLabel.setPixmap` 显示；只捕获到一个 DXGI swapchain 不能证明其它呈现路径不存在或共用）。归属修正见下文返修节；在归属证实前统一称“正式 `movix` 目标 PID 中捕获的 DXGI swapchain cadence”。
- `MsUntilDisplayed` p50≈10ms、`MsGPUTime` p50≈0.45ms、`MsInPresentAPI` p50≈0.4ms；run2/run3 中曾见约 160 Hz 短突发（21 帧 @6.2ms）。该突发属于被捕获的 DXGI swapchain，**不能证明 Preview 稳态显示能力**；据此推出“稳态瓶颈确定由应用侧决定”同样不成立，已降级为待验证假设。
- run2 的 76.3s 单一连续段（最大间隔 1.3s）可能含用户 <1.5s 的短暂暂停/seek 而未拆分；run3 仅 9.3s 且为全屏。两者都是被捕获 DXGI swapchain 的原始观察，但“cadence 随窗口面积增大而下降”缺乏受控比较，已降级为待验证假设；“低于 25fps 属既有特性而非 Canvas/changed-media 改动引入”也不再作为结论。历史 paint cadence 与当前 DXGI cadence 测量边界不同，只能说明此前也有偏慢观察，不能排除后续退化。

资源结果：

| run | CPU peak | CPU mean | RSS peak | VMS peak | threads | GPU 3D peak | 其余 GPU engine | Video Codec Engine |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| run2 | 190.9% | 11.46% | 855.8 MB | 845.4 MB | 35 | 0.145% | 0% | 0% |
| run3 | 147.3% | 5.43% | 347.3 MB | 385.7 MB | 34 | 0.144% | 0% | 0% |

- CPU 为进程所有线程之和（12 逻辑核），未归一；峰值取整个采样窗（run2 600s / run3 150s，含播放）。GPU 为按 PID/adapter/engine 的 PDH 利用率，**按 engine 分别报告、不相加**；Video Codec Engine 恒 0%，与纯 CPU decode 一致。

应用级 harness 补充（**非正式进程，单独来源，不与正式进程拼成同一轮**）：`python tools/perf/preview_workspace_baseline/main.py --scenario A_single_long_gop,G_committed_two_file_hard_cut --repeats 3 --native`（当前 HEAD，`offscreen=false`）→ A：`drop=0`、`buffering=3/5/4`、`panel_cleared_stable=0`、`submit_to_accept p50≈27.7–35.9ms`、`panel_paint p50≈49–64ms`、`cpu_peak 148–310%`、`sessions=1`；G：`drop=0`、`buffering=1–3`、`submit_to_accept p50≈42–55ms`、`sessions=2`。其 panel 重绘约 15–20 次/秒，是**应用级 Preview 重绘代理**，与返修清洁段的 Timeline 表面 DXGI cadence（p50≈38ms）不是同一测量层，也不等于物理 present；与 2026-09-25 应用级基线的 `panel_paint p50 34–58ms`（随 repeat 退化）同向。

#### 2026-09-28 返修：swapchain 归属与 Preview 覆盖

对同一 HEAD `0c016d8` 的正式 `movix` 实例（隔离工程副本，未用 `--debug`）做最小追加采样，回答“捕获到的 DXGI swapchain 属于哪个表面”：

- **结构证据**：目标 PID 只有一个可见的 native 子窗口（Timeline `QQuickView` 容器，类 `Qt6111QWindowIcon`，物理矩形 `[100,1356] 3000x844`）；Preview 是 `QLabel.setPixmap` 光栅控件，没有 native 子窗口。`src/movix/ui/qt/_timeline_quick_adapter.py` 创建唯一 `QQuickView`；`src/movix/ui/qt/preview_panel.py` 经 `setPixmap` 呈现；全仓未配置 widget RHI 或 Qt 图形 API 覆盖。窗口枚举归档见 `tests/tools/preview_present_attribution/window_enumeration.json`。
- **对照实验**（同 fixture、窗口 `3000x2190`、DPI 192、3840x2160@160Hz，真实 Win32 输入驱动正式入口）：`idle` 0 事件；`raster_hover`（悬停光栅 transport 按钮；Preview 暂停且 Quick 场景静止）0 事件；`timeline_select`（仅在 Qt Quick 内选择 Clip；Preview 暂停）29 事件；`playback`（从 `00:00.000` 单击 Play 后不再交互）667 事件。四阶段 `SwapChainAddress` 均为 `0x1D0314E6860`、`PresentRuntime=DXGI`、`PresentMode=Composed: Flip`，无第二个地址。
- **结论**：被捕获的 DXGI swapchain 是 Timeline `QQuickView` 子窗口的呈现表面，不是顶层光栅窗口，也不是 Preview；本次配置下未取得可归属 Preview 的呈现事件，**不能用这些数据评估 Preview cadence**。其他 Windows 呈现事件能否覆盖当前 Qt raster 路径尚未验证（见下文追加返修节）。
- **清洁连续播放区间**：`playback` 为 28.43s 单一连续段（区间内只有起始 Play 单击，无 seek/pause/resize/遮挡交互），`MsBetweenPresents` p50 38.3ms、均值 42.7ms、p95 66.0ms、max 114.4ms、>80ms 6/666（描述性，非阈值）。它描述的是 **Timeline Quick 场景更新 cadence**，不是 Preview 视频呈现，也不代表整窗合成或光学 scanout；不据此判定 Preview 达标，也不新增 SLA。
- **原始数据**：`tests/.tmp/preview-present-attribution/`（`runs/attr/` 四阶段；`idle`/`raster_hover` 为 0 事件、PresentMon 未生成 CSV，零计数已记录在 summary）；长期归档 `tests/tools/preview_present_attribution/`（`attribution_summary.json`、`playback_clean_present.csv`、`timeline_select_present.csv`、`cadence_analysis.json`、`window_enumeration.json`）；可复用分析工具 `tools/perf/presentmon_cadence/`（`analyze.py` + README），聚焦测试 `tests/tools/test_presentmon_cadence_analysis.py`。
- **证据边界**：`MsBetweenDisplayChange` 是 PresentMon 的 ETW 显示估计，不是外部光学 scanout；连续播放区间由操作记录而非间隔猜测确定；PresentMon 二进制 SHA-256 `b2a706…`、native `.pyd` SHA-256 `725574…`、fixture 媒体 SHA-256 `e38a22…`（签名核验未完成，边界如实保留）。

#### 2026-09-28 追加返修：结论收窄、工具修正与 Qt raster 可观测性调查

本回合不重做 C01–C06 与 Timeline DXGI 归属实验，只修正过度表述、修正分析工具，并调查 Preview 所在 raster 窗口的 Windows 可观测性。

**结论收窄（返修一）**：以下位置原先把本次 DXGI 结果表述为“PresentMon 完全不能观察 Preview”，现统一收窄为：

> 本次配置下捕获的事件与 Timeline `QQuickView` 呈现一致，未取得可归属 Preview 的呈现事件；不能用这些数据评估 Preview cadence。其他 Windows 呈现事件能否覆盖当前 Qt raster 路径，尚未验证。

- 修正位置：`tools/perf/presentmon_cadence/analyze.py` 的 attribution caveat 与 `README.md`、`tests/tools/preview_present_attribution/README.md` 与 `attribution_summary.json`、本文物理性能门各处、`docs/PROJECT_CONTEXT.md` 与 `docs/app/AV_PREVIEW_COORDINATION_V0_1.md §27.5` 的对应摘要。
- `raster_hover=0` 只描述本次刺激与采集结果，不外推所有 raster 视频更新都不可观察。
- 零事件阶段（`idle`/`raster_hover`）不声明拥有已观察到的 `SwapChainAddress`；地址只属于实际产生事件的阶段（`timeline_select`/`playback`）。
- 官方 `PresentMode` 表中的 `Composed: Copy with GPU GDI` / `Composed: Copy with CPU GDI` 各自描述 **DXGI swapchain** 与 GDI 的复制/合成方式，不能反向证明 PresentMon 记录纯 GDI 窗口 blit；其存在只足以说明不能用本次 DXGI 结果否定工具的一切可能能力。

**分析工具修正（返修二，`tools/perf/presentmon_cadence/analyze.py`）**：

- 默认不再用 1500ms gap 启发式分段并删除段首行；只排除每个**呈现表面**（`ProcessID`+`SwapChainAddress`）自己的第一条记录。真实长间隔（含暂停/seek 产生的 stall）保留在 max/p95 分布。
- gap 分段改为独立字段 `gap_segments`，明确是阅读辅助，不是播放状态或连续性证据，不改变整体间隔统计，也不自动删掉 stall。
- 多 PID/swapchain 输入按进程与呈现表面分组输出；`--require-single-surface` 明确拒绝混合输入；`--window-ms START END` 提供显式时间区间选择，区间须来自操作记录。
- 明确 `MsBetweenPresents`（应用 present 起点间隔）与 `MsBetweenDisplayChange`（PresentMon 的 ETW 显示估计）含义、NA/非有限值跳过并计数、边界排除与最近秩分位算法；`>80ms` 仍只是描述性计数。
- 聚焦测试 `tests/tools/test_presentmon_cadence_analysis.py` 6 passed：长间隔保留、混合表面分组、首行/NA/非有限处理、显式窗口选择、最近秩。
- clean capture 复算数值不变：`playback_clean_present.csv` 667 行 → 666 个间隔，presents p50 38.267ms、p95 66.015ms、max 114.418ms；`timeline_select_present.csv` 因保留跨 gap 的长间隔，max 由 620.51ms 修正为 1814.557ms（原始 CSV 未改，`cadence_analysis.json` 已按新算法重生成）。

**Qt raster Preview 的 Windows 可观测性调查（只读，未试采）**：

1. **Qt raster 提交路径**：Preview 是 `QLabel.setPixmap` 光栅控件。Qt 6.11 Windows 平台插件 `QWindowsBackingStore::flush`（`src/plugins/platforms/windows/qwindowsbackingstore.cpp`）对普通窗口使用窗口 DC 上的 GDI `BitBlt`，只有 alpha/分层窗口才用 `UpdateLayeredWindowIndirect`。本机 PySide6 6.11.1 / Qt 6.11.1，`QT_QPA_PLATFORM`/`QSG_RHI_BACKEND`/`QT_QUICK_BACKEND` 未被覆盖，platform 插件目录含 `qwindows.dll`。即该窗口更新进入 GDI/DWM 合成，而不是应用的 DXGI `Present()`。
2. **PresentMon 2.6.0**：只跟踪 DXGI/D3D `Present()`；官方 CSV 文档的 `Composed: Copy with {GPU,CPU} GDI` 是 DXGI swapchain 的 `PresentMode`，不是纯 GDI 窗口 blit。`--process_id` 只绑定目标进程自己的 swapchain，不会捕获 DWM 代其完成的合成，因此本次配置下无法用它测量 Preview。
3. **WPR / ETW（含非提权 `logman` 探测）**：本机 `wpr -profiles` 含 `DesktopComposition`/`GPU`；导出的 `DesktopComposition.wprp` 启用 `Microsoft-Windows-Win32k`、`Microsoft-Windows-Dwm-Core`、`Microsoft-Windows-Dwm-Dwm`、`Microsoft-Windows-DxgKrnl`、`Microsoft-Windows-DirectComposition`、`DX` 等 provider（GUID 与 `logman query providers` 一致）。非提权启动 `GeneralProfile` 的实测结果为：`wpr -start GeneralProfile -filemode` 返回 `0xc5585011`（Failed to enable the policy to profile system performance）；该结果不能当作 `DesktopComposition` 已实测启动失败。导出的 `DesktopComposition.wprp` 同时包含 SystemCollector 和多个 EventProvider，完整 profile 与独立 provider 的权限要求须分别核验；当前 token 仅 `SeShutdown/SeChangeNotify/SeUndock/SeIncreaseWorkingSet/SeTimeZone`，无 `SeSystemProfile`/`SeDebug`/`SeBackup`，`IsInRole(Administrator)=False`。但**单个用户态 provider 可用非提权 `logman` 会话启动**：`logman start <name> -p Microsoft-Windows-Dwm-Core -o <task>.etl -ets` 实测成功（3s 约 3MB，`tracerpt` 可解析）；相同方式对 `Win32k`/`Dwm-Dwm`/`DirectComposition`/`DxgKrnl` 的短时探测未产生事件（未进一步确因）。
4. **身份关联与阶段（Dwm-Core schema 实测）**：对空闲桌面做了一次非提权 `Dwm-Core` 探测并归档 schema（`tests/.tmp/preview-raster-observability/dwm_core_probe_schema.json`，1406 事件）。事件含 `channelHandle`+`processId`（每进程合成 channel 的动画/batch 计数，事件 322/323/472）、`surfaceLuid`+`SrcRect`/`DstRect`/`IsDirectFlipCompatible`（每合成 surface，事件 289/291）、`DirtyGenerated`/`CompositorRendered`/`BatchesProcessed` 计数（事件 387）以及每窗口 clip rect（事件 44）。**本次样本未见 HWND 或控件级身份**，不代表该 provider 的全部事件均无关联能力。DWM-Core/DirectComposition 反映合成阶段，DxgKrnl 涉及 GPU present，均不直接等于 Preview 控件提交语义。现有样本尚不能建立 Preview 更新与呈现时序的关联；Win32k 的 GDI/脏区事件是否可补足关联、独立采集需要何种权限，尚未验证。
5. **非 admin 备选**：外部窗口/全屏像素捕获（GDI BitBlt/`PrintWindow`、WinRT `Windows.Graphics.Capture`、DXGI Desktop Duplication）可在非提权下观察**合成后可见像素**，可裁剪 Preview 区域并按采样率统计变化；但它是采样/窗口区域代理，不是 present interval，且本机无已安装的 WinRT/winsdk 消费者，需要任务自建工具才能试采。它不能替代 ADR-0011 的 present interval 要求。

**未试采的具体理由**：本轮未找到已验证的 provider/参数与 Preview 身份关联方法：现有 PresentMon 数据未覆盖 Preview；非提权 `Dwm-Core` 样本尚未建立所需关联；`GeneralProfile` 启动失败，而 `DesktopComposition` 的实际启动结果、Win32k 独立采集的权限及零事件原因尚未确认。因此未执行正式 `movix` 的追加 trace，也未自行提权/UAC；不把无事件结果当作“渲染未发生”或产品缺陷。本轮不重跑 Timeline DXGI 采集，也不启动完整性能 campaign。

**Preview 物理性能门尚缺的精确证据与最小下一动作**：

- 缺口：Preview 所在 raster 窗口的**呈现/合成更新证据**（present interval 或等效的可见更新 cadence），以及它能否与同一窗口其他控件重绘区分。`PPC-REQ-145` 的“节目 cadence”对 Preview 仍未量化；应用级 `panel_paint` 只是代理。
- 最小下一动作（二选一，均需用户授权，均不改生产渲染路径）：
  1. 由用户授权的**一次**提权 `wpr -start DesktopComposition -filemode` → 正式 `movix` 播放 → `wpr -stop <task>.etl` → `wpaexporter`，检查 Win32k/DWM 的窗口级事件与脏区，验证能否归属 Preview。
  2. 若只接受非提权证据，则先由 Product/Accepted 决策接受“Preview 区域可见更新采样代理”（GDI/WinRT 捕获，采样率上界、窗口区域级、非 present interval），再实现一次性任务采集；即便如此也不得声明 Preview present 达标。
  3. **（2026-09-28 续节更新）** 已实测 `DesktopComposition` 整 profile 非提权不可用（`0x80070005`），但其 EventProvider 可用非提权 `logman -pf` 多 provider 会话采集；**2026-09-29 已执行一次非提权正式 `movix` 播放采样**（见下文“2026-09-28 续”节）：GDI 更新可关联到 movix 窗口的逻辑/DX 共享表面，但**无法分离 Preview 子区域**（稳态脏区为整窗），也缺 `hLogicalSurface`↔`surfaceLuid` 桥接。故选项 1 的提权不再必要；下一步改为在 Preview 屏幕矩形内做区域像素采样代理，需 Product/Accepted 明确接受（**2026-09-29 已试采**：可观察到 ~24/s 区域可见更新并与静止对照区分，见下文“2026-09-29 续”节）。
- 两者都不得把“方法可用”当作“性能达标”，也不得弱化 ADR-0011 / §27.4。

**artifact 与清理**：本轮新增临时数据在 `tests/.tmp/preview-raster-observability/`（WPR 非提权失败输出、导出的 `DesktopComposition.wprp`、PresentMon 2.6.0 官方 README 快照、Qt 6.11 `qwindowsbackingstore.cpp`/`qwindowswindow.cpp` 快照、非提权 `Dwm-Core` 探测的 `dwm_probe.etl` 与 `dwm_core_probe_schema.json`、clean/select 复算 JSON）；长期脚本/测试/证据沿用既有 owner（`tools/perf/presentmon_cadence/`、`tests/tools/test_presentmon_cadence_analysis.py`、`tests/tools/preview_present_attribution/`）。原始 CSV 不改、不删；PresentMon 二进制不提交。`tests/.tmp/preview-raster-observability/` 可在最终集成复审接受后清理；`tests/.tmp/preview-present-validation/` 与 `tests/.tmp/preview-present-attribution/` 的原始数据保留至归属/归档审查完成。

#### 2026-09-28 续：DesktopComposition 可行性验证（非提权，已执行一次正式 movix 播放采样）

本轮目标：判断 Windows ETW 事件能否把 Preview 所在 raster 窗口的 GDI 更新与 DWM 合成/呈现时序关联，并区分 Preview 区域与同窗其他控件重绘。先做非提权准备与空桌面 schema 探针，再执行**一次非提权正式 `movix` 播放采样**（2026-09-29）。下面的结论按问题分开记录，**不把方法可用或某一层的 cadence 当作 Preview 性能达标**。

**工具与 profile（非提权，实测）**：`C:\Windows\System32\wpr.exe`（10.0.26100 CoreSystem）与 WPT `wpaexporter`/`tracerpt` 可用。非提权 `wpr -start DesktopComposition -filemode` 退出码 `5`、`Error code: 0x80070005 (Access is denied)`、`Profile Id: DesktopComposition.Verbose.File`，事后 `wpr -status` = “WPR is not recording”（干净失败，无残留会话）。这与 `GeneralProfile` 的 `0xc5585011` 不同，是 `DesktopComposition` 的**实际启动结果**：其 SystemCollector 是特权 system logger，整 profile 非提权不可用；但这**不**代表其 EventProvider 不可非提权单独采集。

**勘误（provider 独立采集）**：上一节“相同方式对 `Win32k`/`Dwm-Dwm`/`DirectComposition`/`DxgKrnl` 的短时探测未产生事件”**被本轮推翻**。非提权 `logman start <name> -o <task>.etl -pf <providers.txt> -ets` 能一次启用多个 provider 并产生事件（约 2s 空闲桌面样本：Win32k 14645、Dwm-Core 25492、DxgKrnl 31878、DirectComposition 3101，`tracerpt` 可解析）。`logman start` 的 `-p` 只能出现一次（重复 `-p` 报“参数太多”，`logman update trace -p` 未真正追加 provider），多 provider 必须用 `-pf <file>`（每行 `<provider> [keywords] [level]`）。因此**本任务不需要提权**。

**已从真实 ETL 建立的事件/字段关联链**（非文档推断；`analyze.py` 已按此解析真实样本）：

| 测量层 | 事件（provider / task） | 关联字段 | 测量含义 |
| --- | --- | --- | --- |
| GDI/raster 窗口更新 | Win32k `DirtyRectUpdate` | `hwnd` + `DirtyLeft/Top/Right/Bottom` | 应用（Qt backing store）提交的窗口脏矩形；唯一*可能*报告子窗口区域的层，但不保证（本配置实测为整窗脏化，见下） |
| 逻辑表面区域 | Win32k `ModifyRgn` | `hLogicalSurface` + `NumRects`/`rcData` | 逻辑表面区域通知；GDI 窗口常复用 hwnd 值 |
| 合成表面 token | Win32k `TokenCompositionSurfaceObject`/`TokenStateChanged`/`TokenIndependentFlipSkipComplete` | `CompositionSurfaceLuid`+`PresentCount`+`FlipInterval`+`IndependentFlip` | 每合成表面 present 计数；**无 hwnd** |
| DWM GDI 呈现历史 | Dwm-Core `SCHEDULE_PRESENTHISTORYTOKEN_GDI`（及 `_BLT`/`_GDISYSMEM`） | `hLogicalSurface`+`hDxSharedSurface`+`DirtyRegions`+`NumRects` | 合成器消费 GDI/blt token |
| DWM 进程/通道 | Dwm-Core `CHANNELBATCHES_PROCESSED`/`CHANNELANIMATIONS_ACTIVE`/`PROCESS_ATTRIBUTION` | `processId`+`channelHandle` | 进程→合成通道归属 |
| DWM present 调度 | Dwm-Core `SCHEDULE_PRESENT`/`CurrentFrameId` | `tCurrent`/`tPresent`/`FrameId` | 合成器帧/present 调度 |
| 合成表面几何 | Dwm-Core `DISPLAYSURFACE_SWAPCHAINCANDIDATE`/`DISPLAYSURFACE_CANDIDATEATTRIBUTES` | `surfaceLuid`+`SrcRect*`/`DstRect*`/`ClipRect*` | 屏幕上的合成表面几何 |
| 显示 present | DxgKrnl `Present`/`Blit`/`PresentHistoryDetailed` | **`hWindow`**+`Dest.*`+`DirtyRectCount`+`VidPnSourceId`+`FlipInterval` | `Present.hWindow` 把显示 present 关联回同一顶层窗口 |
| 显示 scanout 估计 | DxgKrnl `VSyncDPC`/`VSyncDPCMultiPlane`/`MMIOFlipMultiPlaneOverlay*` | `FrameQPCTime`+`FrameNumber`+脏区 | 显示刷新/flip 时序，非外部光学 scanout |

**sanity check**：空闲样本 DxgKrnl `VSyncDPC` 间隔 p50 `6.2502ms`（≈160Hz），与本机 P275MV 160Hz 显示一致，证明显示层解析有效。

**结构事实（决定能区分什么）**：DWM 合成表面是**整个顶层窗口**（一张 GDI backing store），Preview 不是独立表面，原则上只能靠脏矩形（`DirtyRectUpdate` 与 `Blit`/`PresentHistoryDetailed` 的目标矩形）从 Media 面板/transport 等控件中分离（**本配置实测未成立**，见下）；Timeline 是另一个原生子窗口（Qt `QQuickView`），是不同的表面，不与顶层窗口共享 GDI present。

**测量层与不能支持的结论**：`DirtyRectUpdate` 证明“某窗口收到了某个脏矩形的 GDI 提交”，不证明像素被合成或显示；DWM channel/surface/present 证明合成阶段；`VSyncDPC` 是显示估计。三层必须分别报告，窗口级 cadence 不得命名为 Preview 帧率，方法与“性能达标”互不相干。

**已执行采集（非提权，2026-09-29，HEAD `4e0d9f7`）**：

```powershell
# 1. 独立工程副本（已就绪，git-ignored）：
#    tests/.tmp/preview-desktop-composition/projects/long_playback.movix.json
#    media SHA-256 e38a223be255be9661f4ff5b443013e29521f7513da2f88fb4d023b58d5076a2
movix tests/.tmp/preview-desktop-composition/projects/long_playback.movix.json
# 2. 记录目标身份（PID/顶层 HWND/可见 native 子 HWND）与窗口截图：
python tests/.tmp/preview-desktop-composition/task_tools.py probe --pid <PID> ^
    --screenshot-hwnd <TOP_HWND> --screenshot-out <shots>/before.png
# 3. 有界会话 + 一次真实 Play 点击（无 seek/pause/resize）：
python tests/.tmp/preview-desktop-composition/task_tools.py capture ^
    --session-name MovixDesktopComposition --etl <task>/composition.etl ^
    --main-hwnd <TOP_HWND> --play-x <X> --play-y <Y> --park-x <X2> --park-y <Y2> --seconds 25
# 4. 解析：
tracerpt <task>/composition.etl -o <task>/composition.xml -of XML -y
python tools/perf/etw_composition_attribution/analyze.py <task>/composition.xml ^
    --hwnd <TOP_HWND> --pid <PID> --preview-rect <L,T,R,B> --json-out <task>/report.json
```

- provider 文件（已就绪）`tests/.tmp/preview-desktop-composition/providers_kw.txt`：`Microsoft-Windows-Win32k 0x42e3000 5`、`Microsoft-Windows-Dwm-Core 0x1ffff 6`、`Microsoft-Windows-DxgKrnl 0x8000001 5`、`Microsoft-Windows-DirectComposition 0x101 5`；会话名固定前缀 `MovixDesktopComposition*`，只 `logman stop <本任务会话> -ets`，**禁止 `-ets stop-all` 或触碰他人会话**。
- 采集窗口：启动后等待加载 → 记录身份/截图 → 起会话 → 约 1.5s 后单击 Play → 指针移位停放 → 连续播放约 25s（36s 节目）→ 停会话；期间不 seek/pause/resize/移动无关窗口。预期导出：`tracerpt` XML 的按 provider/task 分组事件，以及 `analyze.py` 的 `measurement_layers`（gdi_window_update / composition_present_surface / display_present）与 `preview_region`。
- 目的：回答（1）是否采到目标 PID/窗口事件；（2）能否从 GDI 更新关联窗口/表面/脏区；（3）能否关联合成/显示时序；（4）能否区分 Preview 区域与同窗其他控件；（5）所得间隔属于应用提交、窗口更新、DWM 合成还是显示估计。若仍无法关联，须交付具体缺失字段/事件/关联链，结束本轮，不再无限扩张 provider。

**实测结果（非提权一次采样，`logman` rc 0，ETL 75,939,840 B / 25.05s，导出 676,637 事件）**：

- 身份：渲染进程 PID `13764`，顶层 HWND `0x50970`（`Movix - Preview present attribution (long playback)`，rect `[720,212,2400,1640]`，DPI 192）；唯一可见 native 子窗口 `0x907de` rect `[720,1212,2400,600]` 即 Timeline `QQuickView`；Preview 为无 native 子窗口的 raster 控件。媒体 SHA-256 `e38a22…`。
- **（1）目标事件**：采到 movix 进程事件——Win32k `DirtyRectUpdate` 1179、`ModifyRgn` 2358、`TokenStateChanged` 7564、`TokenCompositionSurfaceObject` 1974 等；Dwm-Core `SCHEDULE_PRESENTHISTORYTOKEN_GDI` 1176；DxgKrnl `Present`（PID 13764）567。
- **（2）GDI 更新→表面/脏区**：movix 的全部 `DirtyRectUpdate`/`ModifyRgn` 引用同一 `hLogicalSurface 0xFFFFFFFFE11210B9`；Dwm-Core `SCHEDULE_PRESENTHISTORYTOKEN_GDI` 1176 条同时引用该 `hLogicalSurface` 与 `hDxSharedSurface 0x80000382`（`NumRects` 1/2）。即 GDI 更新确实绑定到逻辑/DX 共享表面与区域计数。
- **（3）→合成/显示时序**：**部分**。同一 `hLogicalSurface` 被 DWM 的 GDI present token 消费（合成消费）；显示估计可取自 `VSyncDPC`（4007 条，interval p50 `6.2503ms` ≈ 160Hz）。但**没有任何事件同时携带 Win32k `hLogicalSurface`/`hDxSharedSurface` 与 Dwm-Core/DxgKrnl 的 `surfaceLuid`/`CompositionSurfaceLuid`/`bindId`**，故无法把该 GDI 表面确定性绑定到某个合成表面/overlay flip；该桥接事件（如 `GDISPRITE_LOGICALSURFACE_ASSOCIATION`/`WINDOWNODE_GDISPRITE_ASSOCIATION`）本轮未出现。
- **（4）区分 Preview 区域**：**否**。1179 条 `DirtyRectUpdate` 中 1156 条（98.0%）脏区是**整个客户区** `(0,80,2400,1600)`，仅 23 条为子区域（含 Preview stage `(796,292,2236,586)`、transport `(752,642,2280,828)` 等、不均匀）。raster Preview 共享顶层窗口的唯一 GDI backing store，稳态下应用每帧脏化整窗，故无法按帧从同窗其他控件重绘中分离 Preview 区域。
- **（5）间隔含义**：`DirtyRectUpdate` interval p50 `18.98ms`（均值 19.83ms，≈50/s，跨度 23.12s）是**整窗 GDI 提交/DWM 消费的窗口级 cadence**，不是 Preview 帧率、不是 DWM 合成、不是显示。movix 的 DxgKrnl `Present`（hWindow `0x0`，`PresentHistoryDetailed` dest `(0,0,2400,600)`）是 Timeline `QQuickView` 子窗口，不是 Preview。
- **缺失的具体字段/事件/关联链**：`hLogicalSurface`/`hDxSharedSurface` ↔ 合成 `surfaceLuid`/`bindId` 的桥接字段缺失；每一帧的 Preview 子区域脏矩形缺失（整窗脏化）；movix PID 的 Dwm-Core `CHANNELBATCHES_PROCESSED` 为 0，进程→通道归属也不可用。
- **明确下一选择（不再扩张 provider）**：审计“仅 Preview 屏幕矩形的区域像素捕获”（GDI `BitBlt`/`PrintWindow` 或 WinRT Graphics Capture）作为**有界可见更新采样代理**；它必须显式标注采样率上界、窗口区域级、非 present interval，且在替代 present-interval 门证据前需 Product/Accepted 明确接受。

**本轮新增长期能力（非提权）**：可复用分析工具 [tools/perf/etw_composition_attribution/](../../tools/perf/etw_composition_attribution/README.md)（`analyze.py` + README），聚焦测试 `tests/tools/test_etw_composition_attribution.py`（8 passed，`tests/tools/` 合计 49 passed）；工具只解析 `tracerpt` XML，从不采集/提权。实测蒸馏证据归档 `tests/tools/preview_present_attribution/gdi_dwm_attribution_2026-09-29.json`（原始 ETL/XML 保留在 git-ignored 临时目录，不提交）。

**artifact 与清理**：本轮临时数据在 `tests/.tmp/preview-desktop-composition/`（工程副本与媒体、provider 文件、非提权空桌面对比 ETL、`run/` 下的正式采样 `composition.etl`（75.9 MB）与 `composition.xml`（840 MB）、`report.json`、`correlation.json`、`dirty_seq.json`、前后截图与 region overlay、`logs/`、任务工具）；不覆盖或删除 `tests/.tmp/preview-present-validation/`、`tests/.tmp/preview-present-attribution/`、`tests/.tmp/preview-raster-observability/`。原始 ETL/XML 保留至本次结论归档审查完成（`composition.xml` 过大且为派生，可先按需重生成）；`tests/.tmp/preview-desktop-composition/` 可在归档后清理。受保护文件 `movix-debug.log`、`test/测试用/test02.movix` 未改动；本任务启动的 movix 进程已用 `WM_CLOSE` 关闭，无残留 trace 会话。新改动全部未暂存。

#### 2026-09-29 续：Preview 区域像素采样代理可行性试采（非提权）

目的：验证“仅 Preview 屏幕矩形”的可见像素采样能否在区域级观察到 Preview 更新、并与同窗其他控件区分，作为有界采样代理（非 present interval）。不使用生产埋点、不提权。

**方法**：任务本地工具 `tests/.tmp/preview-desktop-composition/pixel_proxy.py`：`GetDC(NULL)` + `StretchBlt` 将固定屏幕矩形缩到 36px 高 `CreateDIBSection`，每样本取 blake2b 签名并记时；两区域——Preview stage 屏幕 `(1516,504,2956,798)`（= 窗口 `(720,212)` + 窗口坐标 `(796,292,2236,586)`，含视频与左右黑边）与静止对照（Media 面板 `(760,470,1400,860)`）；前后各有一段静止/播放阶段，中间真实点击 Play。四轮结果一致（采样率 79–158 Hz）。

**实测**：

| 轮次 | 采样率 | Preview 播放期变化 | Preview 静止期 | Media 面板对照 |
| --- | --- | --- | --- | --- |
| run1/2/3 | 79 Hz | 522–533 次 / 22s ≈ 23.7–24.2/s，p50 ≈ 37.9ms | 静态 | 单一签名（全程） |
| run4（仅 Preview） | 158 Hz | 513 次 / 22.0s = 23.3/s，p50 43.18ms、p95 62.48ms、max 149.32ms | 几乎静止（3s 内 4 次） | 未采 |

- **结论**：固定 Preview 矩形可观察到 ~24/s 的可见变化（25fps 素材），且静止期不变；Media 面板对照区全程单一签名，证明方法**区域特异**、不是全局重绘。
- **与 ETW 窗口级对比**：上一轮 `DirtyRectUpdate` 整窗脏区 cadence ≈50/s，而 Preview 区域可见变化 ≈24/s——窗口级 cadence **高估** Preview 可见更新率约 2×。
- **测量含义（不得混）**：该方法测的是**固定区域可见像素变化率**（后合成屏幕读取），不是 DXGI/DWM present interval、不是应用内部帧计数、不是光学 scanout；重复且像素相同的帧不会被计为变化。
- **有界性与观测效应**：时间分辨率上限为实际采样间隔（158 Hz → ±6.3ms；79 Hz → ±12.6ms）；GDI 屏幕回读占用普通 CPU，可能扰动系统；矩形固定，窗口尺寸/DPI/布局变化需重新推导。
- **证据边界**：可作为 Preview “区域级可见更新 cadence”最小方案，但**在替代 ADR-0011 present-interval 门证据前需 Product/Accepted 明确接受其测量意义**；不把“方法可行”当作性能达标。该测量意义已于同日由本阶段产品雏形接受，见下节“2026-09-29 收口”。
- **artifact**：`tests/.tmp/preview-desktop-composition/pixel_proxy/{run,run2,run3,run4}/`（`pixel_samples.json`、截图）与 `rects_overlay.png`；蒸馏证据 `tests/tools/preview_present_attribution/preview_pixel_proxy_2026-09-29.json`。本任务 movix 实例已全部 `WM_CLOSE` 关闭，无残留 trace 会话。

#### 2026-09-29 收口：Preview 区域级可见更新 cadence（本阶段接受的最小物理播放证据）

本阶段产品雏形接受**固定 Preview 屏幕矩形的区域级可见像素更新 cadence**作为其**最小 Preview 物理播放证据**；这是在 [ADR-0011](../../docs/adr/0011-independent-contribution-program-preview-engine.md) 严格 present interval 门之外接受的测量代理，不修改或收窄 ADR-0011 的严格物理门。当前有效定义、边界与非目标见 [`docs/app/AV_PREVIEW_COORDINATION_V0_1.md` §27.5](../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md#275-首个生产闭环集成未完成不得合并或发布)。

- **测量含义**：通过正式 `movix` 窗口的固定 Preview 屏幕矩形采样（GDI 屏幕回读 + 缩小后的像素签名），统计相邻采样之间的可见像素变化，并以静止 Preview 与 Media 面板作为对照，证明 Preview 播放期间产生持续的区域级可见变化。
- **不是**：应用内部 frame counter、DXGI/DWM present interval、DWM surface 专属呈现 interval、外部光学 scanout；不能证明像素相同但重复提交的帧、每一视频帧对应一次可见变化、绝对显示刷新率或端到端延迟。不得称为 Preview present interval / Preview FPS / DWM cadence / optical scanout / 严格 frame delivery guarantee。
- **工具与 runbook**：[`tools/perf/preview_pixel_proxy/`](../../tools/perf/preview_pixel_proxy/README.md)（`sample.py` 正式 Windows 短采，`analyze.py` 纯统计与报告）；聚焦测试 `tests/tools/test_preview_pixel_proxy.py`。
- **方法可行性证据**：上文“2026-09-29 续”的四轮试采仅是**方法可行性证据**，蒸馏证据 `tests/tools/preview_present_attribution/preview_pixel_proxy_2026-09-29.json`，用本工具对归档原始样本复算见 `tests/tools/preview_present_attribution/preview_pixel_proxy_reanalysis_2026-09-29.json`（试采把首个样本计为一次变化，本工具不这样计，故静态期计数相差 1）。
- **正式短采已执行（2026-09-29，HEAD `723028d`，agent 执行）**：用本工具的 `sample.py`（非试采脚本）对本机 Windows console 上的**正式** `movix` 实例执行了 3 轮“静止约 3s → 一次真实 Play → 连续播放 22s”短采；被测工程为任务本地 1080p25 long-GOP 副本（media SHA-256 `e38a223b…`，36s），窗口 `2400×1640@(720,212)` DPI 192，native `.pyd` SHA-256 `725574…`（源码自 `0c016d8` 未变）。抽样 Preview 矩形 100% 覆盖视频像素。蒸馏证据 `tests/tools/preview_present_attribution/preview_pixel_proxy_formal_2026-09-29.json`，详细结果见下节。
- **人工证据复用与边界**：agent 只启动正式入口、注入一次真实 Play 点击并程序化读取采样像素，**未独立目视画面或听取声音**。功能视听证据（真实画面、声音、主观 A/V sync）**复用**用户 2026-09-28 对正式 `movix` 的确认：核对 `0c016d8`→`723028d` 之间 Preview 执行代码与 `native/` 均未变、运行 native 二进制同为 SHA-256 `725574…`、机器/显示器（P275MV 1920×1080 dpr2 160Hz）/DPI/默认 USB 音频设备一致，intervening commits 仅 Media import/panel；故未受影响的功能视听证据不再列为“必须重新确认”。本轮短采 fixture 为 video-only，不新增声音/A-V sync 断言。**真正剩余项**只有严格 Preview present/surface cadence 证据（阶段限定与重开条件见 [ADR-0011 `Stage qualification`](../../docs/adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29)）。SSH/offscreen/截图/测试 harness 不能替代该证据。
- **不新增门**：本阶段不新增数值 SLA，也不把约 24/s 自动解释为“25fps 达标”；是否满足当前产品门须结合正式入口观察、播放完整性、声音与 A/V sync 一并复审。**本节不表示当前 HEAD 已关闭物理性能门**。
- **严格边界仍未覆盖**：present interval、音频设备端物理延迟、正式进程内部 loading/drop/rebuffer/underrun、DPI/RHI backend 与外部光学 present 仍 `NOT-MEASURED`，保留为后续研究/下一动作，不被本代理替代或删除。

#### 2026-09-29 正式短采执行（本收尾轮，HEAD `723028d`）

本收尾轮用**正式工具** `tools/perf/preview_pixel_proxy/sample.py` 对正式 `movix` 实例执行了 3 轮短采，补齐了 2026-09-29 收口节遗留的正式短采项。被测代码态、环境、fixture 与每轮结果如下；这是 agent 可观察的程序化证据，不是用户目视/听觉确认。

- **代码态**：`integration/preview-engine` @ `723028d`（工作树另含一个属其他任务的 `_timeline_render_projection.py` 磁性拖拽预演改动，不在 Preview 执行路径，未纳入本证据）。`native/` 自 `0c016d8` 未变，运行 `.pyd` SHA-256 `725574444f32d5f3853728df58e0d8da2fc3157f8757c794a583ba01c8f502bc`；PyAV 17.1.0；`check_native_env.py` 退出 0。
- **环境**：本机 Windows console（会话 1，`SESSIONNAME=Console`，非 SSH），主显示器 1920×1080 逻辑 / DPI 192（200%）。
- **fixture**：任务本地副本 `tests/.tmp/preview-windows-closeout/projects/long_playback.movix.json` + `media/preview_1080p25_long_gop.mp4`（SHA-256 `e38a223be255be9661f4ff5b443013e29521f7513da2f88fb4d023b58d5076a2`，25fps，36s）；窗口 `2400×1640@(720,212)`。
- **区域**：Preview 屏幕矩形 `(1516,504,2956,798)`（窗口 `(720,212)` + 窗口相对 `(796,292,2236,586)`），Media 对照 `(760,470,1400,860)`。从全分辨率截图核验：fixture 视频像素 100% 落在 Preview 矩形内。
- **方法**：`sample.py` 静止约 3s → 一次真实 Play 点击（指针停放）→ 连续播放 22s；`analyze.py` 统计相邻采样签名变化。

| 轮次 | 采样区域 | 目标/实际 Hz | Preview 变化 / 22s | 变化率 | interval p50 / p95 / max | 静止 Preview | Media 对照 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| run1 | Preview+对照 | 200 / 71.4 | 390 | 17.7 /s | 49.0 / 106.8 / 294.1 ms | 0 | 0 |
| run2 | Preview+对照 | 200 / 76.7 | 445 | 20.2 /s | 48.6 / 81.6 / 192.9 ms | 0 | 0 |
| run3 | 仅 Preview | 200 / 153.8 | 469 | 21.3 /s | 43.4 / 80.7 / 225.1 ms | 0 | 未采 |

- **可支持的结论**：正式入口播放期间 Preview 固定矩形产生**持续、区域特异**的后合成可见像素变化。采样期间 run1/run2/run3 的 change_events 分别为 390/445/469（17.7–21.3 次/秒，p50 43–49ms），静止 Preview 全程 0 变化，run1/run2 的 Media 对照全程 0 变化（run3 只采 Preview、未采对照），`errors` 为空、`sample_failures` 为 0。采样期间 run1/run2/run3 分别获得 150、150、151 个 distinct 像素签名；该数量与视频帧数**不是同一指标**，不能用于判断应用内部帧计数、视频帧数或逐帧投递。正式证据仅支持播放期间固定 Preview 区域发生持续、区域特异的可见像素变化。
- **不能证明**：这不是 present interval、Preview FPS、DWM cadence 或光学 scanout；相邻签名相同不代表未提交帧。
- **与 `4e0d9f7` 可行性试采的差异**：试采为 23.3–24.2/s（p50 37.9–43.2ms），本轮正式短采均值偏低且右尾更长，但中位 interval 接近（43–49ms）。该代理对内容与运行条件敏感，**证据不足以归因于产品丢帧**；约 24/s 也从来不是 25fps 达标 SLA。记录为观察项，供统一集成复审评估，不据此新增门或阻塞。
- **任务完成 vs 统一集成资格**：本任务只完成 Preview 本地采集收尾；Diagnostics 全量失败与完整 Media 验收不在本任务范围，但**不因此预先免除统一集成门**。父线保持“集成未完成，不得合并或发布”，直到最终集成复审通过。
- **artifact**：原始 `pixel_raw*.json` 与 `pixel_report*.json`、窗口截图保留在 git-ignored `tests/.tmp/preview-windows-closeout/`；蒸馏证据 `tests/tools/preview_present_attribution/preview_pixel_proxy_formal_2026-09-29.json`。本轮启动的 movix 实例均已 `WM_CLOSE` 关闭，无残留进程/trace 会话。受保护文件 `movix-debug.log`、`test/测试用/test02.movix` 未改动，未使用 `--debug`。

#### 仍未覆盖与最小后续动作

- 音频设备端物理延迟、DPI/RHI backend、外部光学 present 仍 `NOT-MEASURED`；sound/A-V sync 沿用 2026-09-25/28 主观确认。
- 正式进程内部 `loading/drop/rebuffer/underrun` 计数未取：正式入口自身诊断经 `--debug` 固定写受保护 `movix-debug.log`。如需正式入口自身诊断，须在不修改生产代码、不写受保护文件的前提下提供独立诊断消费路径（属新增能力，需授权）。
- Preview 呈现 cadence 仍缺物理证据：DXGI PresentMon 在本次配置下只捕获到 Timeline `QQuickView` 表面（见返修节），未取得可归属 Preview 的呈现事件；Preview 的 `QLabel.setPixmap` 经 Qt Windows 平台插件用 GDI `BitBlt` 提交，不产生 DXGI `Present()`。返修的清洁播放段只给出 Timeline 表面 cadence（p50≈38ms），不是 Preview 视频呈现。当前无 Accepted 数值 SLA，`PPC-REQ-145` 的“节目 cadence”对 Preview 仍未量化；但本阶段接受的像素代理**最小方案已经完成并在正式 `movix` 入口采样**（工具 `tools/perf/preview_pixel_proxy/`，见上节“2026-09-29 收口”与“正式短采执行”），此前所需的“最小可行方案”因此已履行，不再列为未完成项。**（2026-09-29 实测收窄）** 非提权 ETW 已验证到 movix 窗口 GDI 表面的窗口级 cadence（`DirtyRectUpdate` p50≈19ms，工具 `tools/perf/etw_composition_attribution/`），但**无法分离 Preview 子区域**（98% 脏区为整窗）、也缺 `hLogicalSurface`↔`surfaceLuid` 桥接，因此仍不是 Preview 呈现 cadence。**（2026-09-29 像素代理试采）** Preview 屏幕矩形的像素采样代理已验证可观察区域级可见更新（~24/s，25fps 素材）并与 Media 面板对照区区分；它是有界采样代理、非 present interval，其测量含义已由本阶段产品雏形接受为最小 Preview 物理播放证据（见上节“2026-09-29 收口”），正式工具短采已于 2026-09-29 在正式入口执行（见上节“正式短采执行”）；**本轮 agent 没有独立目视画面或听取声音**，功能视听证据基于路径、native 二进制、设备与环境不变条件**复用** 2026-09-28 用户正式入口确认，本轮 video-only fixture **不新增声音/A-V sync 断言**，因此**不重新要求重复视听验收**。严格 Preview present/surface interval 仍按 [ADR-0011 `Stage qualification`](../../docs/adr/0011-independent-contribution-program-preview-engine.md#stage-qualification-of-the-physical-gate-2026-09-29) 延期，该严格门当前如何处置由统一集成复审决定。**Preview 最小物理播放证据子门已履行；首个里程碑整体在 2026-09-29 当时仍未关闭，除非最终集成复审明确接受其阶段状态；严格 present 门未关闭；父线当时仍为“integration incomplete; do not merge or release”，直到最终门通过。**（2026-11-05 最终集成复审已接受该阶段状态并关闭首个里程碑；严格 present 仍按 ADR-0011 延期。） 该像素代理不得称为 present interval、Preview FPS、DWM cadence 或光学 scanout。
- ADR-0011 物理门条款与 §27.4 保持有效，本轮**不**修改、不弱化；不把“已有测量方法”当作“性能达标”。

### 后续范围（不属于首个里程碑关闭条件）

以下保持 `OUT-OF-SCOPE`，不计入当前里程碑关闭条件，也不在本次 Windows 验收范围内，**也不是**当前合入 `main` 的前置（当前停止线是物理性能门与最终集成复审）：Qt `QAudioSink` 设备 owner 迁移与 transport 迁移、多视频/Transition/Effect compositor、GPU/硬解/零拷贝、proxy/pre-render，以及完整 Preview/Audio/Export Product 与发布门。这些需要独立 Accepted Program/Product 契约。
