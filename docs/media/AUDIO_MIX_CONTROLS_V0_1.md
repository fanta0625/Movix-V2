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
