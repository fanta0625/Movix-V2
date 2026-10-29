# Audio Mix Controls v0.1

## 决定、范围与 owner

用户于 2026-10-18 选择：复合 Clip 中每个 Audio Element 独立拥有电平与声道意图，
Media Track 另有总电平；不建立整张 Clip 共享音频控制字段。
本契约将 Audio Requirements 的旧 Audio Clip/mix 归属映射为 Audio Element，
替代其 linked-member 表述；Product `AUD-REQ-011`–`027`、`044`–`082` 的用户结果不变。
Core 拥有持久值，editing/ProjectSession 拥有唯一事务/history，Program 决定贡献与参数，
Media 的既有 Rust/FFmpeg 路径执行 DSP，app 拥有 transport/generation，Qt 拥有设备和控件。
不新增依赖、第二 mixer、监听音量 owner、自动 downmix 或兼容 reader。

正式 Workspace 的音频设置/Track 与 master meter、Program Preview 和 Export
已接入上述唯一边界，持久格式已原子切换为 v0.8。
基础音频集成已通过最终复审、全量自动回归与用户正式入口验收，可合入开发主线；
具体证据和仍延期的扩展矩阵见[累计验收记录](../../tests/manual_smoke/2026-10-18-product-followthrough.md)。
该结论不关闭完整 Audio 产品、平台矩阵或发布门。

## 持久模型与格式

`AudioElement.mix: AudioElementMix` 含 exact `Fraction level_db` 与
`channels: tuple[int, int] | None`。`Track.audio_level_db` 也是 exact Fraction。
两层范围均为 `[-60, +24] dB`，默认 `0 dB`；mute 独立，不以最低 level 代表静音。
Subtitle Track 只能保留 unity。Element 与 Track 的 dB 相加，在 shared DSP 中转换为增益，
每贡献保持 headroom，以 float64 按规范顺序相加，只在最终输出格式转换时饱和。

`channels=None` 仅表示已知 mono/stereo 的默认解释；显式 `(left, right)` 是物理源声道
零起始索引，可相等以复制单声道，也可交换；每个索引域为 `[0, 63]`。
运行前必须对 fresh 的已绑定物理流验证布局和索引；多声道没有显式选择就阻塞，
未知/不兼容/越界不能 fallback 成前两个声道或静音。UI 自定义编号使用 1 起始，
转换为 Core/JSON 的 0 起始索引；mono 设备显式消费所选左右通道各 1/2 的和，
不将这种已定义设备映射扩展为未知多声道素材的自动 downmix。

v0.8 中 Audio Element 必须编码 closed `mix` mapping：`level_db` 使用既有 signed rational，
`channels` 为 null 或两个整数的数组。每个 Track 必须编码 `audio_level_db` signed rational。
唯一 reader/writer 同批切换，v0.6 及更早格式拒绝；没有默认字段 reader/migration/双 writer。
meter、设备音量和播放状态不进入 Project、codec、history、recovery 或冻结的 Export request。

## 编辑与失败原子性

Element mix 与 Track level 经统一 Project edit family；明确目标身份与值，locked、stale、
非法目标或范围使全部目标不变；同值 no-op 不增加 history/revision/dirty。
move/trim/slip/split 保留 Element mix；分离保留 Element 身份与 mix，派生 Media Track
继承源 Track 电平/mute/solo，保证分离前后节目等价。普通跨轨 move 只继承目标轨的电平。
Undo/Redo、Save/Reopen 与语义快照必须包含这些意图；修改后 Preview 丢弃旧 generation，
active Export 继续消费启动时冻结的参数。

Workspace 音频面板的提交边界（2026-10-24 起）：

- Track level 与 Element level 是独立标量：一次有效的 `editingFinished`（Enter 或失焦）提交一次，
  一次提交只写被编辑的那个标量；同一值不产生第二次事务，Enter 后随后的失焦边界不重复提交。
  “同一值不重复提交”只是**单次手势**的去重范围：接受值被重新投影（例如 Undo 之后）或草稿被丢弃后，
  再次输入同一个值必须重新提交。不得把它实现成持久的“已提交值”缓存，否则会出现控件显示已修改而
  Project 未修改的假象。
- 提交被拒绝时面板按接受中的 Project 恢复字段值并清除该手势记录，因此合法重试（即使是同一个值）
  不会被吞掉；任何时刻控件显示的电平都必须等于 Project 已持久化的值或一次待提交的编辑意图。
- 改一个标量时不得顺带提交其他未完成的草稿：Element level 提交时使用已持久化的声道映射与 Track 电平，
  Track level 提交时不带 Element 操作。
- 锁轨时电平编辑被拒绝并回退字段值，不产生 history/revision/dirty。
- Source channel mapping 是组合字段，仍由显式 `Apply audio mix` 提交（可与当前电平同一次事务），
  面板在存在未提交声道草稿时显示“源声道映射尚未应用”。

## 会话级监听电平草稿（2026-10-28 交付）

未提交的 Track/Element 电平允许经共享 mix 路径实时预听。唯一 owner 是
`movix.app.monitor_draft` 的 `MonitorAudioLevelDraft` 值类型与每标签
`AVPreviewCoordinator` 持有的唯一 live draft；Program 仍拥有
`element + track` 的合成增益，草稿只表达“候选 − 已接受”的精确差值。

- 一次电平滑块操作（拖动或离散步进）发布一个草稿：Track 草稿只影响该 `track_id`；
  Element 草稿必须同时携带 `clip_id`/`element_id`，且仍要求 `track_id` 匹配；
  identity 不匹配的草稿对任何贡献都不生效。
- 草稿作用于 `ResolvedPreviewAudioContent.level_db`（因此进入共享 decode/mix 路径，
  真实 PCM 与 meter 都随之变化），不改变 gain 的合成归属、mute/solo、声道映射、
  监听设备音量或 transport。
- 结束操作仍由字段自身的 `editingFinished` 或组合 `Apply audio mix` 提交一次，同值零事务；
  Escape/取消、目标或选择变化、revision 变化（本次提交/Undo/其他表面）、提交被拒绝与
  切/关标签都撤销草稿，迟到结果不得复活。
- 草稿不进入 Project、codec、history、dirty、revision、Save/Reopen、recovery、meter 缓存或
  Export plan 与冻结输入；Export 只读已接受电平。不存在第二份电平草稿或第二 mix owner。

## Clip 头尾淡入淡出（2026-10-26 交付）

`AUD-UC-001`（`AUD-REQ-102` 细化）的实现契约。只增加简单 Clip 头尾 fade，不引入 bus、
任意曲线库或 crossfade 编辑器。

- **owner 与持久值**：Core `Clip.audio_fade: ClipAudioFade | None`，
  `ClipAudioFade { fade_in: Time, fade_out: Time }`，两侧都是非负精确 `Time`；两侧同时为 0
  被拒绝，`None` 是“无淡变”的唯一表示。淡变属于 **Clip 容器**，不是 Element 字段：一个复合
  Clip 的**每个** Audio Element 都共享同一对头尾时长，不按成员各存一份。Clip 必须仍含至少一个
  Audio Element 才能持有该值（无音频的重建结果必须清除，和 compositing/effects 的存在规则一致）。
- **单位与锚点**：`fade_in` 从 Clip 可见起点度量，`fade_out` 从 Clip 可见终点向前度量；数值与
  Workspace 显示的 Clip 可见长度使用同一精确时间。视频转场的 Fade 与视频层无关，不得当作音频淡变。
- **包络政策（单一 owner：Core `audio_fade_gain` / `AudioFadeEnvelope.gain_at`）**：
  `gain_in = min(1, (t - start) / fade_in)`，`gain_out = min(1, (end - t) / fade_out)`，
  两者相乘。重叠时保留乘积而不是改写用户值；`0` 表示该侧关闭；可见范围之外增益为 0。
  增益顺序为 **fade 包络 × Element dB × Track dB**，最终仍在共享 DSP 的 float64 累加后一次性饱和。
- **提交期预算**：显式提交时要求 `fade_in + fade_out <= 可见 Clip 长度`；超长/重叠被结构化拒绝
  （`clip_audio_fade_exceeds_clip`），不静默钳制、不改写输入；UI 在提交前显示该预算与拒绝说明。
- **结构编辑传播**：move/slip/trim/ripple/roll/slide/split/residue/detach/copy/duplicate 保留已存值
  不变（与 Clip-local keyframe 的“范围外值不永久删除”一致）；trim 使总和超出可见长度时，包络按上述
  规则在可见范围内求值，延长后恢复。detach/overwrite 结果不再含 Audio Element 时清除该值，
  含音频的结果保留。
- **编辑事务**：`movix.editing.SetClipAudioFadeEdit` 走唯一 history；locked/stale/非法值零副作用，
  同值 no-op 不产生 entry/revision/dirty；Undo/Redo、Save/Reopen 与语义快照逐值恢复。
  ``SetClipAudioFadeCommandPayload``（`EDIT_SET_CLIP_AUDIO_FADE`）携带 `expected` 版本。
- **Program / Preview / Export**：Core `AudioFadeEnvelope` 由 Program 按贡献解析到
  Clip 绝对区间（`fade` 字段），进入 instant/segment/execution window；`movix.media` 只在共享 DSP
  边界把它换算成输出帧网格上的 4 个整数端点；Preview 与 Export 使用同一 `decode_and_mix_audio`
  与同一 Rust `mix_controlled_pcm` 每帧增益。
- **实时预听（PM-UC-001）**：Workspace 音频面板的 fade 滑块发布
  `MonitorAudioFadeDraft(clip_id, fade, clip_range)`；Preview 只按 `clip_id` 替换该 Clip 的包络，
  且要求草稿的 Clip 区间覆盖当前请求窗口。草稿不进入 Project/history/dirty/revision/Save/Recovery/
  Export；Escape、目标/选择/revision 变化、拒绝与切标签都回收。
- **UI 入口**：Audio mix 面板的 `Fade in` / `Fade out` 是**精确文本字段**（分数或小数，如 `1/3`、
  `0.5`），独立滑块、`Clear audio fade` 与预算反馈；`0` 秒表示关闭该侧，两侧都 0 即 `None`。
  锁轨显示原因并拒绝。
- **精确性不变量（2026-10-26 返修）**：字段显示与提交都用 accepted `Time` 的精确值，不使用会
  四舍五入的浮点控件；聚焦/失焦、Enter、修改另一侧而未提交等“无实际输入”的边界不得产生事务或
  改变 accepted 值。字段没有控件范围，不得把结构性 trim 后保留的超长值静默裁剪或改写；超预算只
  显示原因并拒绝提交。
- **滑块同步不变量**：滑块是 accepted 值的第二视图。Undo/Redo、Save/Reopen、切换 Track/Clip/
  Element、Escape 取消手势后，字段文本与滑块句柄都必须在同一次投影内回到 accepted 值；下一次
  滑块操作从该值开始并只提交一次。
- **验收**：Core 包络/存在规则/传播、codec 往返、editing 单事务/拒绝矩阵、Program 解析、
  共享 DSP 首/中/尾样本（固定幅度 WAV）、真实 fixture 的 Program→DSP 采样比、
  真实 PyAV Export backend 的 AAC 输出包络（有损按窗口/容差）、Workspace 精确字段/滑块同步/
  清除/Undo/Redo/Save-Reopen/切对象/取消与中文 catalogue。回归入口：
  `tests/ui/test_qt_audio_fade_field_semantic.py`、`tests/export/test_audio_fade_export_backend.py`。

## Clip 内音量线（2026-10-31 交付）

用户结果：直接在 Timeline 的音频区域看到并拖动某条 Audio Element 的音量线，
不需要打开音频面板，也不改变轨道高度、Clip 时长或视频几何。

- **绑定身份**：每个可播放 Audio Element 一条线，顺序与 `Clip.elements` 一致；
  复合 Clip 使用 65/35 分界的音频带，每个 Element 一个 lane。线只表达该
  Element 的 `AudioElementMix.level_db`，Track 电平仍是独立控制，两者不合并。
- **布局与命中**：线是纯推导的 presentation（lane 顶/高来自卡高与 filmstrip
  比例，与波形 lane 共享同一 filter），逻辑像素容差 ±5，卡片两端 14 像素裁剪
  lane 优先于线，因此倒角裁剪仍可触达；鼠标为 `SizeVerCursor`。
- **标度**：拖动使用与混音推子同一 taper（-60 dB → 0，+24 dB → 1，0 dB 在
  0.76）；候选值量化到两位小数，因此拖动与手输产生同样可持久的值。
- **交互**：按下即选中所属 Clip 并开始垂直拖动；拖动期间发布唯一
  `MonitorAudioLevelDraft`（session-only 预听）并在指针旁显示 dB 数值；释放经
  `SetAudioMixCommandPayload` 一次事务提交，同值零事务；Escape、revision/标签
  变化、锁定轨都取消草稿且零副作用。音量为独立标量，mute 仍由 Clip/Track mute
  表达；拖动绝不修改 `channels`、Track 电平、Clip 区间或轨道高度。
- **与转场共存**：覆盖同一卡片主体的转场块不隐藏音量线——线是更精确的内层
  目标，命中优先级高于转场块。

## Meter observation

shared mixer 从最终饱和前的真实 PCM 产生每个 Track 和 master 的 sample peak（按设备/导出协商的 mono/stereo 输出声道）；
同轨贡献先加再取绝对峰值，master 从全部轨之和取峰值，不能合并各贡献峰值伪造结果。meter tuple 以实际 Track ID 为 key，空字符串仅标记 master；
每个值按输出声道顺序携带非负、有限的线性绝对峰值。
`peak > 1` 表示 overload，UI 保持提示直到明确清除或播放 generation 更新。
meter 每块携带 exact output frame 区间及请求归属；仅接受当前 generation/device epoch，
按当前被消费的节目位置选块，不能展示 decode-ahead 的未来峰值。
缓存随音频队列有界；seek/scrub/buffering/失败/切标签清除或显示不可用，pause 明确非活动。
track mute/solo-filtered、无信号、不可用与 overload 必须可区分。

## 验证与人工边界

自动回归覆盖值/closed codec、编辑原子性与继承、round-trip/公共导入、Program 参数传播、
shared DSP 数值、通道选择、headroom/同轨相消/峰值、stale 和正式 Qt 控件路径。
完整 pytest、native 检查和格式删除扫描是 cutover 门；正式 `movix` 物理声音、设备、焦点、
窗口/DPI 与音画体验仍需针对性人工验收，offscreen 不作为其替代证据。
