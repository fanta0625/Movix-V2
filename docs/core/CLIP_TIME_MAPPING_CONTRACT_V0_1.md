# Clip 时间映射 Contract v0.1（恒定正向变速与定格）

状态：**current**。本契约拥有 Clip-owned 时间映射的持久表示、Core 不变量、节目/源坐标换算、编辑事务政策、Preview/Export/采样一致性，以及定格帧的唯一路线。字段形状只在 [Project JSON v0.13](../formats/PROJECT_JSON_V0_13.md) 重复一次。

产品锚点：[Timeline Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) `TE-UC-001`/`TE-UC-002`、`OPEN-045`；[Audio Requirements](../product/AUDIO_MIXING_REQUIREMENTS_V0_1.md) `AUD-REQ-113`、`OPEN-069`。

## 1. 范围与非目标

```text
覆盖：单个 Clip 的正向恒定速度（0.1x–16x，精确有理数）与定格帧（用户指定时长）
不覆盖：reverse、speed ramp/曲线变速、varispeed、可选音高策略、自动换轨、批量多 Clip 变速
```

长期 reverse 目标不因本增量撤销；它需要独立的源映射与音频政策。

## 2. owner

| 事实 | owner |
| --- | --- |
| 时间映射值对象、范围校验、节目↔源换算 helper | `movix.core._time_map`（`ClipConstantSpeed`/`ClipFreeze`/`clip_source_offset`/`clip_program_duration`/`floor_to_edit_frames`） |
| Clip 不变量与媒体绑定校验 | `movix.core._clip`（`Clip.time_map`、`validate_clip_media_bindings`） |
| 结构编辑传播（split/trim/slip/copy/detach/move） | `movix.core._clip_edit`、`_timeline_editor`、`_detach` |
| 变速与定格事务 | `movix.editing`（`SetClipSpeedEdit`、`CreateFreezeFrameEdit`） |
| 命令与 App 身份 | `movix.app.workspace_commands`（`EDIT_SET_CLIP_SPEED`、`EDIT_CREATE_FREEZE_FRAME`、`_clip_freeze_edit_request`） |
| 节目语义 | `movix.program`（`ProgramVideoLayer.speed/hold`、`ProgramAudioSpan.speed`、`ProgramExecutionWindowVideo.source_time_at`） |
| 取样（filmstrip/waveform） | `movix.core._sampling` 经 `ResolvedElementSample`，`movix.media` 复用同一解析 |
| 音频保调变速 DSP | `native/movix_native/src/audio.rs`（单一 Rust DSP owner，Preview 与 Export 共用） |

不存在第二时间映射 owner、第二个解码器、UI-only 缓存或兼容字段。

## 3. 持久模型

```text
Clip.time_map ∈ { None, ClipConstantSpeed(speed: Fraction), ClipFreeze() }
```

- `None` 是 1x 的唯一表示。`ClipConstantSpeed(1/1)` 在 Core 规范化时降为 `None`，因此「变速到 1x」与「从未变速」是同一状态。
- `speed` 必须是精确 `Fraction`，闭区间 `[1/10, 16]`；0、负数、超出范围或非精确值以 `invalid_clip_speed` 拒绝，**不钳制**。
- `ClipFreeze()` 不携带源时刻：定格持有的源帧就是 Video Element 的 `source_range.start`，`source_range.duration` 恒为一个源帧，因此持久源身份唯一且可解释。

### 3.1 Core 不变量

| time_map | 不变量 |
| --- | --- |
| `None` | 每个 Element `source_range.duration == clip_range.duration`（整段保留窗口即播放窗口） |
| `ClipConstantSpeed(s)` | `played = clip_range.duration × s`（精确有理数）满足 `played ≤ source_range.duration`；未播放的尾部 `tail = source_range.duration − played` 满足 `0 ≤ tail < s × 一个编辑帧` |
| `ClipFreeze` | Clip 恰有一个 Video Element；其 `clip_range == [0, Clip.duration)`；`source_range.duration == 该 VideoStream 的一个源帧`；`source_range` 落在 Stream 内 |

`source_range` 是 Element **保留的源素材窗口**，`clip_range` 是它**播放的节目窗口**。变速只改节目窗口，从不改写源窗口：这正是非整除速度（例如 25 fps 下 101 帧 × 2）能够精确往返的前提。尾部余量的上界由 `validate_clip_media_bindings` 以 Sequence 编辑帧校验（`clip_source_tail_out_of_range`），纯 `Clip` 构造只校验 `played ≤ source`，因此不引入第二套时长来源。

含视频 Element 的 Clip 仍须让 `timeline_range` 起止对齐编辑帧；含视频 Element 的变速要求已知源帧率（未知源帧率以 `unsupported_operation` / `clip_speed_requires_known_source_rate` 拒绝），因为节目帧必须能解析到确定源帧。

## 4. 坐标换算（唯一实现）

```text
源位置 = element.source_range.start + clip_source_offset(time_map, program_offset)
program_offset = 节目时刻 − element 绝对节目起点
ClipFreeze：clip_source_offset 恒为 0，即整段节目时间映射到同一源帧
播放窗口 = [source_range.start, source_range.start + clip_played_source_duration(...))
保留窗口 = source_range（可含未播放尾部）
```

需要「播放到哪里」的消费者（转场手柄、取样窗口）使用 `element_played_source_range(clip, element)` 或 `clip_played_source_duration`，不得直接读 `source_range.end`；需要「保留了什么」的消费者（媒体重定位/重选流/可用余量）继续读 `source_range`。

- `filmstrip`/`waveform`/构图与几何命中都通过 `ResolvedElementSample.source_time` 取得同一个映射；缓存身份因此含真实源时间，速度变化自然失效旧样本。
- `ProgramExecutionWindowVideo.source_time_at` 是 Preview/Export 唯一的逐帧源时刻来源；`ProgramVideoLayer.speed/hold` 与 `ProgramAudioSpan.speed` 是节目语义层唯一的映射事实。转场标注层（`transition_id`/`mix_weight`/`fade_color`）仍是同一 `ProgramVideoLayer`，必须携带所属 Clip 的 `speed`/`hold`，其 `source_range.start` 由同一个 `clip_source_offset` 得出；`ProgramInstantAudio.source_time` 与 `ProgramAudioSpan` 使用同一映射（1× 时退化为 `source_range.start + (at - 绝对节目起点)`）。
- 速度 ≠ 1 或定格时，源时刻可能落在两个源帧之间，逐帧取样一律按「最近源帧（半数向上）」解析；这与 `conform=nearest_frame` 使用同一规则，不改变已持久化的 `conform` 声明。

## 5. 变速事务政策

`SetClipSpeedEdit(clip_id, speed)` / `EDIT_SET_CLIP_SPEED`：

1. 目标 Clip 显式；锁轨、stale、非法速度、定格 Clip 与未知源帧率整组拒绝且零副作用。
2. 节目时长按 `floor_to_edit_frames(保留源窗口时长 / speed)` 向下取整到整编辑帧；不足一帧以 `clip_speed_result_too_short` 拒绝。节目时长永远从**保留源窗口**推导，从不从当前节目时长推导，因此任意速度（含非整除速度）的往返都精确：25 fps 下 101 帧 → 2x（节目 50 帧、保留 101 帧）→ 1x 回到 101 帧，一帧不丢。
3. 尾部余量（不足一个被映射编辑帧的部分）留在该 Element 的**保留源窗口**内，只是不播放；回到 1x 时它重新进入节目。split 把余量随右侧残留一起保留（左侧在切点处停止），trim 保留余量（因此 trim 后仍可精确回到 1x），slip 只移动保留窗口起点。
4. 同值提交是 `NO_OP`（无 history entry、无 revision 变化）；`speed == 1` 时删除 `time_map`，回到恒等映射。
5. 节目时长增长时**不做 ripple**：若与同轨后继 Clip 重叠，Track 不变量以 `clip_overlap` 拒绝；不暗移到其他轨、不移动其他轨。
6. Cross Dissolve 的手柄需求按参与 Clip 的速度换算成源帧（`pre/post × speed`）后重新校验；不足则以 `transition_conflict` 拒绝。
7. 成功一次事务、一次 Undo；`source_range`、效果栈、校色、变形、动画与音频包络全部保留。

音频：`AUD-REQ-113` 要求关联音频时长跟随新节目时长并默认保调。Program 把同一 `speed` 传给音频贡献；共享 Rust DSP 用固定颗粒 overlap-add 保调变速（每帧按映射位置在本机采样率读取源），长度由构造精确，不改变音高、不退回旧速度或静音。无法解码的窗口返回 typed media 错误（`media_audio_*`），不静默替换。

## 6. 定格事务政策

`CreateFreezeFrameEdit` / `EDIT_CREATE_FREEZE_FRAME`：

唯一正式路线是**时间映射定格**（非受管图片资源）：定格结果是一个只含 Video Element 的 Clip，长期持有该源帧并通过 `hold` 映射整段节目时间。选择理由：Core 首版没有图片 Element 与图片导入 consumer，截图/图片路线需要新的媒体与渲染 foundation；时间映射定格让像素、颜色解释、显示方向、镜像、Crop/Mask、校色与 Export 走既有唯一路径。

1. 位置 `at` 必须是该 Clip **可见视频窗口**内的精确节目时刻；gap/EOS/离线或 `at` 不在窗口内以 `freeze_frame_outside_source` 拒绝。
2. 持帧 = `at` 经 Clip 自己的 time_map 映射后的源时刻，按最近源帧解析；若该帧不落在 Clip 源窗口或超出 Stream，整组拒绝。
3. `duration` 必须是正整数编辑帧时长；否则 `frame_misaligned` 拒绝。
4. 原 Clip 在 `at` 处分割（左侧保留原 ID），同轨后续内容整体右移 `duration`；**只有目标轨 ripple**，其他轨时间不变。
5. 结果只含视频元素：定格区间不携带、不循环冻结前的关联声音（`AUD-REQ-113` 的持久静音政策），因此 Program 在该区间没有音频贡献。
6. 一次事务、一次 Undo/Redo；新 Clip/Element 身份由 App owner 生成（`_clip_freeze_edit_request`），UI 不发明身份。
7. 定格 Clip 不接受再变速（`clip_is_freeze`）也不再接受二次定格；可分割、可 trim（时间与源帧关系保持）、可 slip（换持帧）。

## 7. 消费者一致性

| 消费者 | 契约要求 |
| --- | --- |
| Program | `ProgramVideoLayer`/`ProgramAudioSpan` 携带 `speed`；定格层 `hold=True` 且 `source_range` 为一帧；`timeline.duration × speed == source.duration`（hold 除外）；转场标注层与 `ProgramInstantAudio.source_time` 使用同一映射 |
| Preview 视频 | 每帧经 `source_time_at`；hold 恒定取持帧 |
| Preview/Export 音频 | 同一 `speed` 传给 `NativeAudioMixer`；保调变速、长度精确、按 Program 窗口网格分块 |
| Export 视频 | `VideoRenderSource.speed/hold`；`conform=none` 在速度 ≠ 1 时按最近源帧取样，解码目标帧与 Preview 一致 |
| filmstrip / waveform | 经 `ResolvedElementSample`；同一源时刻只产生一个样本身份 |
| 转场手柄 | 出发侧从 `element_played_source_range(...).end` 计算可用余量，并按 `speed` 折算成节目帧后校验；`transition_handle_samples` 的取样源时刻经 `clip_source_offset` 映射，不按 1× 偏移证明句柄 |
| Inspector 速度字段 | 接受值与失焦回投一律使用共享精确文本 owner（`movix.ui._numeric_text`）：`1/3` 显示与回解析都是 `1/3`，不做「四舍五入显示再解析」；未编辑失焦与重复确认零事务；输入候选时只在面板内立即预告节目时长/源范围（不写 Project/history/dirty/revision），非法/空白/超范围/不足一帧给出对应原因，Escape 回到接受状态 |
| 媒体重定位/重选流 | 校验**保留**源窗口落在新 Stream 内（保留即真实素材） |
| 结构编辑 | split/trim/slip/detach/move/copy/duplicate 逐个传 `time_map` 并按映射换算源窗口；漏传会因 §3.1 不变量立即报错而不是静默退化 |

## 8. 错误码

| 场景 | 错误 |
| --- | --- |
| 非法/越界速度 | `invalid_clip_speed`（`CoreError`） |
| 变速使节目时长不足一帧 | `invalid_time_range`，`reason=clip_speed_result_too_short` |
| 对定格 Clip 变速/再次定格 | `invalid_operation`，`reason=clip_is_freeze` |
| 未知源帧率 | `unsupported_operation`，`reason=clip_speed_requires_known_source_rate` / `freeze_requires_known_source_rate` |
| 定格时长非整帧 | `frame_misaligned`，`reason=freeze_duration_not_frame_aligned` |
| 定格位置无有效帧 | `invalid_time_range`/`source_out_of_bounds`，`reason=freeze_frame_outside_source` |
| 保留源窗口短于播放窗口 | `invalid_time_range`，`reason=clip_source_window_too_short` |
| 保留尾部超过一个被映射编辑帧 | `invalid_time_range`，`reason=clip_source_tail_out_of_range` |
| 变速后重叠 | `clip_overlap` |
| 音频保调变速无法产生结果 | `media_audio_*`（不 fallback） |

## 9. 未覆盖

```text
reverse、speed ramp/曲线、varispeed、可选音高策略、关键帧/automation 重映射
多 Clip 批量变速、自动换轨、变速后的转场自动补偿
受管图片资源的定格路线（需图片 Element 与导入 consumer）
```

## 10. 2026-10-28 交付证据

| 范围 | 证据入口 |
| --- | --- |
| Core 值/不变量/非整除精确往返/整帧取整+保留尾部/结构编辑传播/codec | `tests/core/test_clip_time_map.py` |
| 统一 history 单事务、no-op、锁轨/stale、Undo/Redo、Save/Reopen | `tests/editing/test_clip_speed_edit.py` |
| Program 映射、定格静音、EOS/ripple、窗口取样、播放/保留窗口区分 | `tests/program/test_program_time_map.py` |
| 真实音频 fixture 的保调变速长度/音高/相位连续 | `tests/media/test_audio_time_stretch.py` |
| Router 命令与 App 身份铸造 | `tests/app/test_clip_time_map_commands.py` |
| 正式 Workspace 控件（预告时长/源范围、Apply、1×、非法值、同值、锁轨、Undo/Redo、Save/Reopen、zh_CN） | `tests/ui/test_qt_clip_time_map_semantic.py` |
| 真实 Preview 像素（2×/0.5×/1× 映射、定格持帧） | `tests/ui/test_qt_clip_time_map_semantic.py` |
| 真实 Export 像素/PCM（进度条帧映射、A/V 同步与音高、定格持帧+静音、速度+Cross Dissolve） | `tests/export/test_time_map_export_backend.py` |
| 转场标注层、转场句柄取样与 Preview 音频的变速映射（2026-11-05 集成复审） | `tests/program/test_program_time_map.py`、`tests/app/test_transition_admission.py`、`tests/app/test_preview_audio.py`、`tests/export/test_time_map_export_backend.py` |
