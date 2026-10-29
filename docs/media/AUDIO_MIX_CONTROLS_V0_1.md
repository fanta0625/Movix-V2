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

## 基础音频处理：EQ、压缩器、Program 限制器与响度归一化（2026-11-01 交付）

`AUD-REQ-105`（频率平衡 + 动态控制）与 `AUD-REQ-112`（响度分析与显式归一化）的实现契约。
本轮只交付**一个受控、固定顺序**的处理链，不建立插件宿主、任意路由或第二套 mixer。

### 处理顺序（唯一）

```text
解码/重采样/保调变速 → 源声道映射（既有）
  → Equalizer（低架 → 峰值 → 高架）
  → Compressor
  → Clip fade 包络 × Element dB × Track dB（既有合成）
  → 全部贡献 float64 求和
  → Program Limiter（Sequence 所有，单次作用于节目和）
  → 一次最终格式转换（既有舍入/饱和）
```

Program 仍唯一拥有贡献选择、顺序与时间映射；`movix.media.decode_and_mix_audio`
是 Preview 与 Export 共用的唯一执行入口，不存在导出专用效果链。

### owner 与持久意图

| 范围 | 持久 owner | 本增量新增内容 |
| --- | --- | --- |
| Audio Element | `AudioElement.mix`（`AudioElementMix`） | `effects: AudioElementEffects \| None`（固定 EQ → Compressor；`None` 表示无插入链） |
| Track | `Track.audio_level_db` 等 | 不新增；Track 本代不承担插入处理 |
| Sequence / Program 输出 | `ProgramSettings` | `audio_limiter: AudioLimiter`（默认 `enabled=False`，即不处理） |

- `AudioElementEffects{ equalizer, compressor }` 只描述两条闭合阶段；每阶段自带
  `enabled` 作为**持久旁通**，参数保留、可审计、可撤销。`None`、`enabled=False`
  与“全 0 dB 的 EQ”都是文档化恒等，Preview/Export 不得差异化解释。
- EQ 为固定三带参数均衡 `AudioEqualizer{ low_shelf, peaking, high_shelf, enabled }`，
  每带 `AudioEqBand{ frequency_hz ∈ [20, 20000], gain_db ∈ [-24, +24], q ∈ [0.1, 18] }`
  （均为精确 `Fraction`）。上限低于所有受支持输出采样率的 Nyquist，因此任何已存值都可渲染。
- Compressor 为前馈、声道联动、峰值检测：`threshold_db ∈ [-60, 0]`、`ratio ∈ [1, 20]`、
  `attack_ms ∈ [0.1, 200]`、`release_ms ∈ [5, 2000]`、`knee_db ∈ [0, 24]`、`makeup_db ∈ [-24, +24]`。
  增益（`level_db`）在压缩器**之后**施加，用户推子与动态处理不争夺同一参数。
- Limiter：`ceiling_db ∈ [-12, 0]`（dBFS 采样峰值）、`release_ms ∈ [5, 1000]`、`enabled`。
- 全部值经 Core 构造校验；非法值在构造期拒绝，不做静默钳制。

### 唯一处理语义

- EQ 使用 RBJ biquad（Q 参数化），三带串联，逐声道状态。
- Compressor 目标为静态软膝曲线，attack/release 为 dB 域一阶指数平滑；`makeup_db` 在动态之后。
- Limiter 为**零延迟**、声道联动的采样峰值限制：每帧 `target = min(1, ceiling/peak)`，
  瞬时压低、指数恢复，并且始终 `gain ≤ target`，因此天花板是**保证**而不是最终整数饱和的副作用。
  本代**无 lookahead**，因此没有延迟补偿、没有节目时间位移；未来若引入 lookahead
  必须由 Program 声明延迟并整体补偿，不得悄悄平移声音。
- 限制器只保证采样峰值；真实峰值（inter-sample）由响度分析报告，默认 `-1 dBFS`
  天花板为其留出余量，不宣称 dBTP 保证。

### 跨块状态、seek 与延迟

有状态阶段（biquad 延迟线、压缩器检测器、限制器增益）由共享 DSP 会话
（`movix.media.create_audio_mix_session()` / Qt 预览会话 / 导出 job）持有，
按**贡献身份**（`clip_id + element_id`）与一个节目 key 存储，并记录该 key 上次处理的输出帧。
仅当下一窗口**恰好**从该帧继续时沿用状态；任何跳变（seek、scrub、切标签、EOS 重播、
并行窗口、导出重新开始）都回到文档化零状态。因此：

- 同一连续窗口拆成两个相邻请求与一次处理逐样本一致；
- 同一连续区域从同一起点开始的 Preview 与 Export 结果一致；
- seek 之后的短暂建立过程与从节目开头起播不同，这是状态型 DSP 的既定行为，不是错误；
- 归一化接受只改 Element 电平（在插入链之后），响度变化与电平变化严格相等。

### 响度分析与显式归一化

- 分析范围是**一个显式 Audio Element 自身的节目区间**（含其插入链、Clip fade 包络与
  Program 合成的 `element + track` 增益，变速时按 `speed` 精确映射源窗口），在节目交付
  网格（48 kHz stereo）上解码并测量。不测量节目总和、不套用 Program 限制器：它描述的是
  该元素在混音中的响度平衡。
- 被测量的 PCM 必须与同范围 Program 贡献一致：分析复用 `decode_and_mix_audio` 与
  `AudioMixContribution` 的同一组参数（源窗口、声道映射、fade、插入链、电平、speed），
  不构造第二条解码/效果路径。分块测量会在变速素材的分块边界重新锚定保调颗粒，
  因此与一次整窗处理的差异仅限该已文档化边界。
- 测量定义：ITU-R BS.1770-4 / EBU R128 的 K 加权、400 ms 门限块（75% 重叠）、
  绝对门限 `-70 LUFS` 与相对门限 `-10 LU`；同时报告 sample peak（dBFS）与
  4× 过采样 true peak（dBTP）。不足一个门限块或全静音 ⇒ **无** integrated loudness，
  不用极低数值冒充，也拒绝据此归一化。
- 结果是只读观察：绑定 tab/session、工程 revision、Element 身份与精确区间。
  **任何 Project revision 变化都使观察失效**——并不限于电平：EQ/压缩器/旁通、Clip fade、
  trim、speed、Track 电平以及 Undo/Redo 都可能改变可听内容。失效同时撤销进行中请求的
  身份，因此 pending 的迟到结果不能把投影重新变成可用结果；接受入口再次核对当前 revision，
  不等即拒绝且零副作用（不写 Project/history/dirty）。取消、切标签、关闭同样失效。
  分析本身不进入 Project、history、dirty、revision、Save、recovery 或导出请求。
- 接受归一化只写**一个**持久意图：该 Element 的 `level_db`（经既有
  `SetAudioMixCommandPayload` 一次事务）。目标值 `target_lufs ∈ [-40, -5]`；
  所需增益 = 目标 − 实测。**归一化基准是该 Element 自己的电平，不是 Program 合成的
  `element + track` 增益**：合成增益只用于测量 PCM，写回合成值会把 Track 电平重复计入
  （并可能越界）。因此 Track 电平在归一化前后保持不变，所需增益与电平变化严格相等。
  若结果电平超出 `[-60, +24] dB`，**拒绝**并显示所需增益与越界结果，不钳制、不静默削波、
  不自动启用限制器。
- 预测峰值随增益线性变化并显示给用户；用户自行决定是否启用限制器（显式可见意图）。
- 不把 `-14 LUFS` 等平台数值设为交付标准：交付响度标准仍由 Export / Delivery 拥有。

### 编辑原子性与 UI 边界

- `SetAudioElementEffectsEdit`（`EDIT_SET_AUDIO_EFFECTS`）只改插入链；`level_db` 与
  `channels` 来自已接受状态并原样保留。同值 no-op；locked/stale/非法目标整条拒绝且零副作用。
- `SetProgramAudioLimiterEdit`（`EDIT_SET_PROGRAM_AUDIO_LIMITER`）只改 `audio_limiter`，
  edit rate/canvas/color intent 不变；同值 no-op，Undo/Redo 与 Save/Reopen 逐值恢复。
- 面板把 EQ/压缩器/限制器作为**组合表单**（显式 Apply）提交，单次提交一个事务；
  Reset/移除用同一 payload 写入 `None` 或默认值；锁轨时控件禁用并显示原因。
- 每次 Inspector 投影都先用当前 revision 核验分析状态：一旦 Project 已变化，测量与提案
  一并撤回、`Accept normalization` 禁用，并提示重新分析；迟到的测量结果不会恢复可用状态。
- 本代不为未提交的效果参数提供实时预听：面板表单在 Apply 前不进入共享 DSP，
  Program 只播放已接受值；既有的电平/Fade 监控草稿路径保持不变。
- 响度分析/归一化是 session-only 交互；已接受的电平写入仍走唯一 history。

### 复用与依赖

- 无新增第三方依赖。BS.1770 K 加权/门限/true peak、biquad EQ、压缩器与限制器在既有
  Rust `movix._native` 边界实现（与既有 mixing/gain/fade 同处），因此 Preview 与 Export
  在线性与有损导出后都执行同一算法。
- 未采用 FFmpeg `loudnorm`/`ebur128` 滤镜：它会引入第二条解码/滤镜图，与“唯一共享
  mixer”不变量冲突；`ebur128` crate 亦无法复用既有 PCM 网格与效果链状态。

### 验收

`tests/core/test_audio_effects_values.py`、`tests/editing/test_audio_effects_edits.py`、
`tests/media/test_audio_effects_dsp.py`、`tests/media/test_audio_loudness.py`、
`tests/app/test_audio_analysis.py`、`tests/export/test_audio_effects_export_backend.py`、
`tests/ui/test_qt_audio_processing_semantic.py`，以及 Rust `audio_effects`/`audio_loudness`
单测。返修（2026-11-01）之后另覆盖：非零 Track 电平下的归一化基准与一次 Undo 回滚、
任一 revision 变化（EQ Apply、Undo/Redo、fade/trim/speed/电平）后的失效与迟到结果、
2× 与 0.5× 素材的精确时长/分块映射、以及带 fade 的分析 PCM 与同范围 Program 贡献一致
（`tests/media/test_audio_loudness.py`、`tests/ui/test_qt_audio_processing_semantic.py`）。正式物理 GUI/声音、设备、严格 present 与性能仍为 `DEFERRED`。
