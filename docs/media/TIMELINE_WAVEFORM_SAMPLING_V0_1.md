# Movix v2 Timeline Waveform 取样与缓存契约 v0.1

本文是 Timeline 音频波形（waveform）当前实现的技术唯一 owner。它把
[Timeline Editing `TE-REQ-022`、`TE-REQ-026B`、`TE-REQ-078`、`TE-REQ-085`–`TE-REQ-086`、`TE-SC-003`](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、
`§12/§12.1` 的相关资源要求，以及 [Audio Mixing `AUD-REQ-007`、`AUD-REQ-073`、`AUD-REQ-082`](../product/AUDIO_MIXING_REQUIREMENTS_V0_1.md)
落到可实现的取样、缓存、调度与投影边界；共享取样与证据复用见
[Media §11.5](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#115-共享媒体取样与证据复用)。

用户可见结果由 Product 拥有，架构边界由
[Timeline Rendering Architecture §5.3.5/§5.4a](../architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 固定：
真实解码、派生 artifact、freshness 与 cache 的唯一领域 owner 是 `movix.media`；`movix.ui.qt` 只拥有每标签
lifecycle、revoke/stale acceptance gate 与向现有单一 Timeline render envelope 的 publication。本文不新增
Project/schema、第二 renderer、第二 resource feed 或兼容 fallback。

## 1. 范围与非目标

本轮交付：正式 `movix` Workspace Timeline 对 linked A/V composite card 与独立 Audio Clip 显示来自真实媒体、
与该 Clip source presentation time 精确对应的连续峰值包络。

视觉与数据规则（用户已确认）：

- 连续填充峰值包络，不使用离散圆角柱状播放器样式。
- linked A/V 继续一张 composite card，filmstrip 保持全卡背景；波形在卡片下缘约四分之一高度透明叠加，
  基线靠近波形区域底部、只向上展开，每个时间桶取 `max(|min|, |max|)`，负向瞬态也必须可见。
- 独立 Audio Clip 在音频卡可用区域内以水平中线绘制上下双边包络，分别保留真实 `min`/`max`，不强制镜像对称。
- 两种外观消费同一份底层峰值数据：Unlink 切换为双边、Undo 恢复单边，仅呈现方式变化不触发重复媒体解码；
  不改变 source mapping、内容或声音。
- 首版使用固定振幅比例，不逐 Clip 自动归一化；真实静音显示平线，`pending`/`offline`/`failed` 不得伪装为静音或 ready。
- 颜色使用既有 Theme semantic token（`waveform`）；不新建 theme owner，不遮挡 selection/hover/rejection 边框、
  状态标签或拉手，不改变 card/hit surface/编辑几何。

非目标（延期，不得为填充画面而伪造）：

- 音量/声像编辑、自动化、fades、响度分析或 normalization；
- 新的节目混音或 channel mapping 持久语义；
- Source Monitor 独立波形页面、AI 音频分析；
- 磁盘波形缓存与跨重启复用；
- 新播放后端、Project schema 切换；
- 正式性能阈值或发布门。

## 2. Owner 与依赖方向

| 关注点 | 唯一 owner | 明确不拥有 |
| --- | --- | --- |
| 真实音频解码、峰值 artifact identity/缓存/失效、有界 work | `movix.media`（`timeline_waveform` owner，共享 `_frame_sampling` 的 revision/stream-fact 校验与 `sample_state` 词汇） | Project、history、Router、Qt |
| 每标签 lifecycle、acceptance gate、可见 plan、leaf publication | `movix.ui.qt`（`_WorkspaceTimelineResourceRuntime` + `_TimelineQuickAdapter`） | 媒体真相、Project mutation、第二 observation feed |
| 可绘制几何与 leaf-safe 峰值 | `movix.ui.viewmodel._timeline_render_projection` 的 immutable envelope | 媒体 path/PCM、decoder、cache、Project 对象、异常 |

依赖方向保持 `core ← media ← (app) ← ui.qt`；`movix.media` 不 import Qt/app/program。QML 只取得 card-local 几何与
闭集 `pending|ready|failed` 状态与归一化 `min`/`max`；不取得 path、PCM、decoder、cache、callback、correlation、
Core/Project 对象或 raw exception。真实解码复用既有 optional PyAV 边界（`movix.media._pyav`、`playback_audio.select_bound_pyav_stream`），
不新增依赖、第二播放后端、WebView 或 MLT。

## 3. 取样网格与 identity

- **base bucket**：固定的 `WAVEFORM_BASE_BUCKET_SAMPLES = 256` 个源采样；网格锚定在 Asset presentation-time 原点，
  与该 Clip 无关。base bucket 是身份与内部聚合的单位。
- **精确源采样**：artifact 存有整 chunk 的归一化源采样值（`channel_samples`）以及由同一批采样派生的
  per-base-bucket `min`/`max`（`channel_bucket_min`/`channel_bucket_max`）。consumer 请求任意合法源采样窗口，
  `envelope` 用两个采样精确的边界桶（逐采样归约）加完整内部桶的聚合极值回答，因此 Clip 边界绝不拖入其 source range
  之外的采样，也不存在“桶尺寸残余”；窗口边界落在 base bucket 内、窗口短于一个桶、桶内缺口或 EOF 都按真实采样判定。
- **coverage**：artifact 的 `coverage` 是**逐源采样**位图（1 = 该采样索引有真实解码样本），`bucket_coverage` 标记
  每个 base bucket 是否 256 个采样全部存在。二者都只由**唯一采样位置**决定：重复或重叠 PTS 帧只并集同一索引，
  绝不按写入次数累加，因此重复帧不可能伪造一个完整桶。桶内缺口、文件首尾不足、缺 PTS 帧或跨 chunk 边界
  都留下未覆盖位，绝不能用“桶内至少一个样本存在”替代完整覆盖。重叠位置的取值确定且可解释：后解码的帧覆盖
  先前的值（同信号重叠时为等值）。
- **chunk**：固定的 `WAVEFORM_CHUNK_BUCKETS = 256` 个连续 base bucket（`WAVEFORM_CHUNK_SAMPLES = 65536` 源采样）。
  chunk 是解码、缓存与请求的最小单位。
- `TimelineWaveformChunkIdentity` 完整描述一个 chunk，且不含任何 consumer scope：

  ```text
  asset_id, stream_id, target, binding, media_revision, revision_signature,
  presentation_offset, sample_rate, first_bucket, bucket_count, bucket_samples,
  implementation_revision
  ```

- 该 identity 同时是**物理 work 去重键**与**内容 cache 键**：同一 Asset/Stream/revision/采样窗口的不同 Clip、
  不同标签（含 linked Audio companion 与 unlink 后的独立 Audio Clip）共享同一份 artifact。
- `media_revision` 是从文件 revision 签名（size/mtime/identity/stream facts）派生的稳定值，不是 observation batch 的
  单调计数；同一未变文件的重新 observation（例：Project 编辑后的重新接受）不得改变 token。
- `TimelineWaveformChunkRequest` 在 identity 之上追加 `scope`（tab/session/runtime/project revision/…）与
  `generation`；**接受权与可复用性分离**：cache 命中不等于请求仍有接受权，Qt 侧每次交付仍要校验当前 generation 与当前 plan。
- token 由 identity 的规范 repr 的 SHA-1 前 24 位十六进制派生（`wf-…`），只为 Qt 侧去重与绑定，不进入 leaf。
- 缓存命中仍要求 `revision_signature` 与实际文件 stat 一致；解码前后各校验一次 revision。

## 4. 声道与振幅政策

- artifact 存**逐声道**归一化源采样值（`channel_samples`，float32）及派生的 per-bucket `min`/`max`；
  声道数只支持当前解码边界内的 mono/stereo（与 `SUPPORTED_AUDIO_CHANNEL_COUNTS` 一致），未知布局诚实拒绝。
- **合并呈现**使用 `min`/`max` 归约，绝不求和或平均：`minimum = min_channel(min)`，`maximum = max_channel(max)`。
  左右反相信号因此保留真实能量，而不是相消成假静音。
- 单边（linked）峰值 = `max(|minimum|, |maximum|)`；双边（独立 Audio Clip）= 真实 `minimum`/`maximum`。
  两种外观读取同一份 artifact，只有绘制规则不同。
- 固定振幅单位：整数格式按二补码满量程归一化（`u8/128`、`s16/32768`、`s32/2147483648`），
  float/double 按原值。超范围样本按真实值存储，显示时夹取到 `[-1, 1]`；不做逐 Clip 自动归一化。
- 真实静音是覆盖且 `min == max == 0` 的采样窗口，绘制为平线；未覆盖采样与静音严格区分，
  `TimelineWaveformChunkArtifact.envelope`/`covers` 只在请求窗口的每一个采样都真实存在时返回峰值，否则返回 `None`。
  `pending`/`failed` 使用各自的 leaf 状态，绝不以零值冒充 ready 静音。
- 本层只重建**源音频**的包络，不冒充节目混音输出、meter 或响度计。

## 5. 时间映射、边缘与缩放

- 请求时间为 Asset presentation time：Qt 侧用当前 Project 的 AudioStream sample rate 计算
  `source_presentation_time = presentation_offset + clip_source_time`；chunk 身份仍按 base-bucket/chunk 网格请求，
  Qt 侧把 cell 的精确源采样窗口 `[floor(start*rate), ceil(end*rate))` 按 chunk 转为 chunk-local 采样窗口后调用
  `artifact.envelope(local_start, local_end)`。
- 解码器按精确 PTS 把每个源采样写入其源采样索引；重复/重叠 PTS 只并集同一索引（后解码帧的值生效），
  `bucket_coverage` 由逐采样位图推导而非写入次数；带 `None` PTS 的帧被跳过并留下真实覆盖缺口，
  不使用 packet 边界吸附，不假设固定 packet 对齐。
  实际帧采样位置必须落在源采样网格上，否则结构化拒绝（`media_audio_pts_discontinuity`）。
- `envelope` 用逐采样边界归约加完整内部桶极值，对任意合法采样窗口都精确：窗口内任一采样缺失（桶内缺口、
  文件首尾不足、PTS 缺口、EOF）都返回 `None`，不会把已有子区间的峰值冒充完整请求范围，也不会包含窗口外的采样。
- 屏幕层每个可见 cell 覆盖一个 zoom 相关源窗口（`_WAVEFORM_CELL_SCREEN_PX = 3` 屏幕逻辑像素 ⇒
  `step_source = 3 / horizontal_scale / pixels_per_second` 秒），cell 的绘制宽度等于其与 Clip source range 相交的
  clamped 源窗口乘 `pixels_per_second`，边界 cell 不会按完整 step 画出 range 之外的宽度。
  归约对 zoom 单调：粗粒度聚合不会隐藏细粒度已覆盖的尖峰。
- cell 网格锚定在绝对源时间：同一 zoom 下滚动不改变既定采样窗口；左侧 trim/slip 只在边界增删 cell；
  move 不改变源窗口；zoom 改变 step，因此重新聚合但不重新解码已缓存 base bucket。
- 同 zoom 的 viewport 更新可保留有界预取范围：建立范围时两侧各至多四分之一视口，且每 lane 总计不超过既有 1024-cell 预算，优先覆盖可见区域。视口仍落在该范围内时复用 cells、已接受样本和 leaf 行；超出范围时更新边缘样本。缩放或源映射变化不得复用不匹配窗口；垂直不可见轨不规划。
- 同长度的连续平移可移动并重新赋值离开范围的 leaf 行，复用其 delegate；重叠样本的行身份与峰值必须保持。其他插入按连续范围通知，不改变真实重排语义。
- cell 聚合结果按真实依赖复用：源身份（Asset/Stream）、媒体 revision、采样网格（`sample_rate`/`presentation_offset`）、cell 的精确源窗口与 sample key，以及**覆盖该窗口的每个 chunk 的可用状态**共同构成复用键；计划对象本身（`id(cell)`）不是依赖。因此同一窗口在新计划里重建后仍可命中，滚动、播放头刷新或 move 不会重走全部可见 cell。
- 规约结果不要求计划处于完整 ready：任意一个 chunk 交付只让覆盖它的 cell 失效并重聚合，其余 cell 保留原结果对象；`pending`/`failed` 结果同样可复用，但 chunk 可用状态变化（交付、失败、移出接受集合）必然产生新 epoch，所以不会把旧 pending 结果固化为永久的 pending/failed，重试语义不变。
- 计划级短路按完整输入元组判定：plans、scope、generation、已接受媒体身份与当前 accepted/failed chunk token 集合。四者逐值未变时直接复用上次 plan 结果，不再要求整张计划已 ready。
- 复用集合只保留当前计划中的 cells，取消时清空；chunk epoch 也只保留仍被需要的 token。
- 未变化时不得重新向 leaf 发布：derived 发布若返回 owner 已接受的同一 envelope（视觉未变），不得再次应用到 leaf。
- 边界部分 cell 只覆盖其与 Clip source range 相交的部分；cell 窗口内任一采样未被真实数据覆盖时不返回 ready，
  已解码 chunk 上出现真实覆盖缺口时该 cell 诚实标记 `failed`，不会无限 pending 或伪装为 ready 静音。
- chunk 可跨越 Clip 边界与缩放边界；跨 Clip/标签复用只依赖 identity，不依赖 card/zoom 几何。

## 6. 调度、去重、取消与迟到丢弃

`TimelineWaveformOwner`（Workspace 唯一，跨标签共享）与 filmstrip owner 采用同一有界模型：

- `ThreadPoolExecutor(max_workers=1..2)` 与一个 `RLock`；work/cache/subscriber 状态在同一临界区内变更。
- `subscribe_batch(requests, continuation)` 把同一 source（target/binding/revision/offset/sample_rate）组的 miss 合并为
  一个 work，一个 decoder 顺序解码多个 chunk；cache 命中立即以 `READY` 交付（fire-and-forget）。
- work 按 identity 去重：同一 identity 在飞行且尚未解码时新订阅者附着在同一 work；已解码则命中 cache。
- 协作取消：`cancel`/`mark_stale`/`close_scope`/`close` 从 work 移除订阅者并**立即撤销接受权**。
  执行槽只在 wrapper 真正退出时释放：已在 owner 等待 deque 的 work 直接移除；已提交给 executor 的 callable 保留槽位，
  只以 `cancel_event` 撤销接受权——不用 `Future.cancel()` 提前回收槽位。
- 提交队列容量：`max_pending_works`（默认 128）限制同时存在的 work；超限时该组以
  `FAILED + MediaSampleState.UNSUPPORTED + failure_code=media_waveform_queue_full` 拒绝。owner 另维护有界等待 deque，
  只向 executor 提交至多 `max_workers` 个 callable，因此取消正在运行的 work 或“提交后立即取消”都不会让线程池队列膨胀。
- 容量通知：owner 提供 `add_capacity_listener`/`remove_capacity_listener`；work 结束或执行槽释放时通知注册者。
  Qt runtime 在生命周期内注册、close 注销；容量恢复本身即可唤醒仍有效的请求，不依赖用户滚动。
- 背压恢复：Qt 侧收到 `media_waveform_queue_full` 后安排有界、可撤销的延后重试（250ms，最多 8 次/plan）；
  一次真实交付或容量通知重置预算。
- 逐 chunk 渐进：一个 work 内每解出一个 chunk 立即交付，不等整批结束；取消与接受权校验仍逐 chunk 生效。
- 前台优先：Timeline pointer 手势（move/trim/blade）期间 runtime 取消在飞波形订阅并在手势期间不再启动新 work，
  手势结束后重新规划可见 cell（已接受峰值保留）。
- 前向解码游标（2026-11-13）：同一 work 内连续的 chunk 请求共用一个解复用位置。请求前向相邻（间隔不超过
  4 s 源样本）时不再 seek，而是继续读同一容器并按精确 PTS 取窗口；跨过窗口末尾的**一帧**作为 look-ahead
  交给下一次请求，避免丢样本；向后或远跳仍精确 seek。任何异常/取消立即作废游标。样本值、PTS 网格、
  覆盖掩码与 bucket 归约完全不变，因此 artifact 与 identity 不受影响；收益见
  [优化计划 §20](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#20-重开与导出真实工程对照2026-11-13-交付)。
- 迟到丢弃：交付携带精确 request；Qt 侧只有在 token 仍在当前 plan、且 `request` 与登记请求逐值相等时才接受。
  旧 revision/旧窗口/旧标签的 token 不在当前 plan，直接丢弃；`stale` 不是可发布的 leaf 状态。
- 原子发布：单个 settled viewport/工程投影被接受时，runtime 在同一次调用内完成对账并发布 waveform（不靠下一 tick 补回）；
  「仅呈现方式变化」（linked→unlink→Undo）不新建 chunk、不重新订阅，因此不重复解码。快速连续的 viewport 变化
  （`TE-REQ-039A` 平滑 follow pan、滚轮/滚动条连发）合并到**最后一个 settled accepted viewport** 上执行一次同样的原子对账；
  期间已接受峰值保留在屏，最终 viewport 仍完整补齐，且过期中间 plan 不会建立订阅或覆盖最新结果。

## 7. 缓存、容量与 leaf 驻留

- **内存 LRU**（`OrderedDict`）按 identity 存 `TimelineWaveformChunkArtifact`；默认 `max_cache_entries = 1024`、
  `max_cache_bytes = 32 MiB`；两个上限任一超限即从最旧开始淘汰，单条目自身超预算时同样被淘汰。
  `cache_size`/`cache_bytes` 可观察；`clear_cache()` 立即释放。chunk 存有整 chunk 的逐采样值，因此单条目字节数
  约为 `sample_count * channels * 4`（加少量 bucket/coverage 位图）；字节预算是硬上界，超限按 LRU 淘汰，
  不无界增长，也不改变 identity/跨 Clip 复用语义。
- 缓存命中仍需重新校验当前文件 revision；不匹配时丢弃 artifact 并作为 miss 重新解码，绝不把旧峰值当成当前证据交付。
  freshness 校验在 owner 的有界后台 work 中执行，不在调用/GUI 线程。
- 本轮**没有磁盘缓存**：不写用户目录、不建立持久 artifact、不跨重启复用。重开工程按需重建。
- Qt 侧驻留：runtime 把已接受 artifact 聚合为 leaf visuals；`_TimelineWaveformSamplesModel`（每张有波形的 card 一个私有增量
  `QAbstractListModel`）以稳定 `sample_key` 为行身份，pending→ready、几何或峰值变化只发对应 role `dataChanged`。
  重新发布按完整 identity 与精确 source 窗口 carry-over 仍然有效的 cell；未变化 card 不重建 model/delegate。
- artifact、cache 与 token 都不进入 Project JSON、history、dirty、revision、selection 或 playhead
  （`TE-REQ-085`、`AUD-REQ-082`）。

## 8. Timeline 投影与 leaf 契约

- `_TimelineRenderProjection` 在纯 Python 中按当前 viewport 计算每张有音频成员的 card 的 `_TimelineWaveformPlan`：
  可见 cell 的 card-local `local_x`/`local_width`、精确 `source_start`/`source_end` 与稳定 `sample_key`。
- `_TimelineWaveformSource` 只从既有 `ClipView` 源映射派生（Audio companion 或 audio primary），
  不从 Program 合成层取值。
- snapshot 的 leaf-safe `waveform_visuals` 每个 cell 只含 `state ∈ {pending,ready,failed}`、card-local `local_x`/`local_width`
  与真实归一化 `minimum`/`maximum`；`pending`/`failed` 的 `minimum == maximum == 0`。`sample_key` 是投影层身份
  （owning card + zoom step + 绝对源网格位置），scroll/move/trim/slip 不变、zoom 变化。
- 绘制规则：linked composite card 的单边包络使用卡片下部约40%可用高度（在标准64 logical-px轨高下波峰可用高度不低于20 logical px，对更矮卡片按实际高度安全夹取不越界），从 visible 裁剪区域内的下缘基线（距卡底至少 1–2px，不被 1–2px 边框
  overlay 覆盖）只向上展开，负向瞬态取 `max(|min|, |max|)`；真实静音绘制该基线上的平线。独立 Audio Clip 的双边
  包络以中线为基线，分别按真实 `minimum`/`maximum` 向上/向下展开，不强制镜像对称。波形使用 `waveform` token，
  与 `audio_clip`/`video_clip` 卡背景保持清楚对比。
- 非 ready cell 以基线处虚线短标记绘制：`pending` 用中性 `text_secondary`、`failed` 用 `error`，与 ready 的连续实线
  静音/峰值在颜色与连续性上可区分，`failed`/`pending` 都不画成平线。
- card 模式由既有 projection 派生：audio primary 且非 linked ⇒ 双边（中线上下）；linked composite ⇒ 单边（下缘约40%可用高度）。
  该判断只在 leaf 的绘制规则里使用，不进入媒体 identity。
- `publish_waveform(...)` 通过既有 owner acceptance gate（renderer epoch/generation + 当前 envelope）发布，
  并逐值校验 visuals 覆盖当前 plan 且每个 sample 的 card-local 几何与 plan 逐值一致；不一致时拒绝，不发布漂移几何。
- 媒体当前不可消费时不发布 ready：对应 cell 保持 `pending`/`failed`，错误原因由同一 Clip 的既有 resource visual 承担。
- 层级：波形画在 card 背景与 filmstrip 之上、文字/状态/拉手与 selection/hover/rejection 边框之下；
  不恢复整卡染色遮罩，不改变 hit surface、编辑几何或 pointer 语义。
- derived 发布使用 `advance_generation=False`：迟到峰值不会让进行中的 move/trim/blade 手势失效。

## 9. 生命周期与失效矩阵

| 触发 | Project/history | waveform 行为 |
| --- | --- | --- |
| 冷打开 / tab 激活 | 不变 | 先显示 pending；accepted observation 后按当前可见 plan 渐进补齐 |
| scroll / zoom | 不变 | 重新规划可见 cell；仍有效的 identity 命中 cache 并 carry-over，新区域渐进补齐 |
| move（source mapping 不变） | 单次结构化编辑 | 源窗口不变，峰值直接复用并重锚几何 |
| trim / slip / split | 单次结构化编辑 | 范围内 cell 按真实源映射复用；越界/变化范围重新聚合；不承诺全部旧 cell 保留 |
| Unlink / Undo | 单次结构化编辑 | linked→独立 Audio Clip 只切换绘制模式，chunk identity 不变，不重复解码；音频内容与声音不变 |
| Replace / Relink / Reselect / revision 变化 | 单次结构化编辑 | 新 revision/binding 进入 identity，旧 artifact 全部失效并重建 |
| delete / Undo / Redo | 单次结构化编辑 | 删除对象 card 消失；cache 可保留但不再被引用，不复活对象 |
| 切标签 / 关标签 / 窗口关闭 | session/生命周期 | 先 revoke acceptance、取消 work；迟到交付无接受权 |
| Preview / Export 竞争 | 不变 | 派生 work 有界，不阻塞结构编辑或 Save；波形不借用 Preview decoder |

## 10. Leaf 诊断与测试证据

- 私有 Qt 诊断（与 filmstrip 同一 owner 的既有模式）：`renderedWaveformModeSummary`（每 card
  `key:single|double:ready:pending:failed`）与 `renderedWaveformSampleCount`，仅供自动测试观察，不是公共 API。
- `tests/media/test_timeline_waveform.py`：用标准库写出可辨认 WAV 信号（静音、正负不对称、负向瞬态、左右反相、
  不同振幅、非零 chunk offset）逐值断言归一化 `min`/`max`；参数化覆盖 16-sample 网格不同余数、边界前后尖峰、
  全正/全负非对称数据、桶内缺口与 EOF，并与原始样本切片的 `min`/`max` 及实际覆盖逐值比较；已报告的
  sample 99 尖峰不泄露到 `[100, 200)`、仅 sample 0 存在时 `covers(1, 16)` 为 `False`、桶 0/2 有数据桶 1 缺失时
  `envelope` 返回 `None`、仅首桶覆盖却请求多桶、缺失 PTS 帧被记录为真实缺口、静音与缺失数据的严格区分；
  另用受控解码帧通过真实 `decode_chunk` 边界覆盖完全重复、部分重叠并留缺口、重叠但完整覆盖以及覆盖单调性
  （父窗口完整则任意合法子窗口完整，重复/重叠 PTS 按唯一位置并集、不伪造完整桶）；
  真实 `av_sync_preview.mp4` 走生产解码路径；覆盖 chunk offset 与独立窗口一致、
  同 identity 复用不重解码、revision 变化失效、missing 文件报 offline 而非静音、取消后无迟到 ready、
  队列背压可重试并由容量通知恢复。
- `tests/ui/test_timeline_waveform_projection.py`：只规划有音频成员的 card、cell 落在 source range 内、
  边界 cell 的 `local_width` 等于其 clamped source window 乘 `pixels_per_second`、滚动保持同一源窗口、
  zoom 改变窗口与 `sample_key`、`publish_waveform` 接受匹配几何/拒绝漂移、滚动 carry-over 仅保留窗口不变者、
  leaf 拒绝非 ready 峰值。
- `tests/ui/test_qt_timeline_waveform.py`：真实媒体经 observation→waveform→QML leaf 出现 ready 峰值、
  独立 Audio Clip 为 `double`、linked 为 `single` 且读 Audio companion、Unlink/Undo 复用峰值不重解码、
  不可用媒体绝不 ready、selection 不重建 waveform model；并用真实 QML 几何/像素断言覆盖 linked 负向瞬态单边、
  独立 Audio 非对称双边与背景对比、linked 静音基线落在可见裁剪区域内、`pending`/`failed` 与真实静音的可见区别、
  filmstrip + selection 边框共存。mode/ready 计数只作为辅助，不作为唯一绘制证据。
- `tests/ui/test_qt_timeline_waveform_semantic.py`：真实 `movix` 窗口 + 真实滚动条按住拖动期间逐次断言仍 ready、
  真实 selection 不丢峰值。
- 正式 `movix` 可见窗口、物理鼠标/hover/焦点、DPI、RHI 与声音证据按根 `AGENTS.md` 的 SSH 边界标记 `DEFERRED`；
  offscreen 通过不升级为正式产品证据。

## 11. 仍未决定项

本轮没有阻塞实施的未决项。以下为显式延期并附重开条件：

- **磁盘波形缓存 / 跨重启复用**：需要真实容量政策、失效与并发契约，以及 Performance `OPEN-076` 预算接线。
- **正式性能阈值与 DPR 矩阵**：需要 Product 锁定设备、负载与 cold/warm 口径后形成正式证据；
  当前只保证有界、dpr-aware 与不阻塞编辑。
- **多声道展示**：当前只支持 mono/stereo；更多声道布局需要在真实 consumer 与 Audio channel mapping 需求落地后重开。
- **变速 / speed mapping**：已由 [Clip 时间映射 Contract](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md) 落地。波形按 `ResolvedElementSample.source_time` 的映射源窗口取样，恒定变速下波形随节目时长拉伸/压缩；定格区间没有音频贡献，因此不产生冻结前声音的波形。
- **AI / RAG 上下文**：需要 AI 任务授权与 scope 设计；本轮只提供 identity/时间/来源/失效语义。

## 12. 复合 Clip / Element 下的样本身份与呈现（`OPEN-087`，技术契约已收口）

本节把 [Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 收口为 waveform 的 Element 级映射与卡片呈现，并拥有多音频波形布局的唯一规则。其他文档只链接本节，不复制布局规则。状态：**布局与映射已确认并实现（2026-09-29）**；第 3–9 节的取样网格、逐采样覆盖、逐声道 min/max、固定振幅、缓存、调度、取消/迟到与 leaf 契约不变。

### 12.1 卡片与布局（产品决定，2026-09-29）

一个复合 Clip 始终是 **一张 Timeline 卡、一个选择/命中/拖动实体**。

- 含 Video Element **且有 Audio Element** 的卡片：上部约 65% 为 filmstrip，底部约 35% 为固定音频区。
- 不含 Audio Element 的卡片（video-only，或 video + subtitle）：filmstrip 铺满整张卡，不保留音频区；Detach 掉全部 Audio/Subtitle Element 后立即切到全高。
- Audio-only Clip：整张卡用于波形（`layout = full`）。
- 波形使用真实归一化 `min`/`max`，**不做每 Clip 或每 lane 峰值归一化**；满幅信号在垂直方向使用几乎全部 lane 高度（仅保留 1–2px 边界），低电平仍如实显示较低，不伪装成满幅。
- 多个 Audio Element 在音频区内按 `Clip.elements` 稳定顺序分层显示独立波形（`lane_index` 为 0-based 顺序）。
- 不计算、不显示混合输出波形；不只显示第一路音频。
- 波形层使用真实 `element_id` 与各自时间映射，但**不成为独立可点击 Timeline 卡**；不新增命中面、独立拖动把手或第二选择 owner。
- Clip 边缘、Trim 手柄、名称、选择框与 mute 状态始终绘制在波形/缩略图之上。
- Track/Card 高度不随音频数量自动变化，避免 Timeline 布局跳动。
- 空间不足（音频区高度 / 路数低于 `_TIMELINE_WAVEFORM_LANE_MIN_PX`）时，leaf 显示紧凑概览（压缩但仍各自独立的 lanes）与音频路数文本（`mode = compact`）；不隐藏 lanes、不伪造混合波形、不增长卡片。
- 详细内容以后可通过展开轨高或属性界面增强；本轮不新建第二 Timeline 表面。

### 12.2 Element 级映射

- **请求单位**：一次 waveform plan 以 **卡片** 为单位，内部以 **音频 Element lane** 为单位（`_TimelineWaveformLane`）。lane 携带真实 `element_id`、`source_range`、`local_start`/`local_duration` 与私有 request scope；同一 Clip 的多个音频 Element 各自规划自己的源窗口与请求。
- **取样窗口**：Element 的绝对有效范围是 `[clip.start + clip_range.start, clip.start + clip_range.end)`；返回的采样窗口由 `element.source_range` 与请求时间映射，边缘夹取规则（第 5 节）不变。延迟、短 Element、内部 gap 由各 lane 的独立 `timeline_start`/`duration` 表达，`presentation_offset` 只应用一次。
- **identity**：`TimelineWaveformChunkIdentity` 不变（只由 Asset/Stream/media revision/采样窗口决定，Chunk 网格与 Track、Clip、Element 无关）；plan/leaf 侧新增 `element_id` 归属与含 lane 身份、zoom step、绝对源网格 index 的 `sample_key`，仅用于把已接受 artifact 绑定到正确卡片与迟到隔离。同一 Stream 的同一 chunk 在复合 Clip、多 lane 卡片与分离后的独立 Clip 之间继续共享同一 artifact（第 3 节“不同 Clip 共享同一份 artifact”的意图不变）。
- **呈现模式**：`layout = full`（audio-only 卡）→ **双边**真实 `minimum`/`maximum` 逐 lane 绘制；`layout = band`（含 Video Element 的卡）→ **单边**峰值 `max(|minimum|, |maximum|)` 逐 lane 向上绘制。同一 lane 存储的 min/max 同时服务两种画法，因此 Detach/Undo 从不重新解码。
- **leaf 契约**：`_TimelineWaveformVisual` 暴露 `layout`/`mode`/`lane_count`；每个 `_TimelineWaveformSample` 携带 `lane_index`/`lane_count`。`_with_waveform_visuals` 逐值校验全部 lane 的 geometry 与 `lane_count`，迟到或错 lane 的接受必须被拒绝。
- **mute / solo**：Element mute、Track mute/solo 只改变状态指示与 Program 贡献，不改 lane 的源映射，也不让源波形消失。
- **Subtitle**：不产生 waveform lane。

### 12.3 迟到接受与缓存

- 分离后旧 `(clip_id, element_id)` 组合的迟到结果必须丢弃；Element ID 存续且源窗口逐值未变时可复用 artifact 而不重新解码。
- 同一媒体源跨两个 Element（或跨卡片）复用同一 chunk artifact；接受仍按卡/投影 generation 与 plan/spec 隔离，迟到结果不能贴错卡。
- Move/Trim/Split/Slip/Detach、Undo/Redo、切标签与关闭工程后必须拒绝 stale 结果；Split 右侧新 Element ID 不接受左侧旧请求。

### 12.4 反向检查

- plan/leaf 中不存在 `linked`/`companion`/`single` 成员推导；`Unlink`/`Undo` 相关的“只切换绘制方式、不重新解码”测试改为 `Detach`/`Undo` 的等价 oracle。
- leaf 只消费 envelope 与 per-sample lane 元数据，不计算媒体映射、不重排序元素、不推断层序。
