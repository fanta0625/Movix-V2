# Movix v2 Timeline Filmstrip 取样与缓存契约 v0.1

本文是 Timeline Video Clip 连续影片带（filmstrip）当前实现的技术唯一 owner。它把
[Timeline Editing §12.1](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#121-连续影片带与渐进取样) 的
`TE-REQ-079`–`TE-REQ-086`、`TE-REQ-120`–`TE-REQ-123` 与 `TE-SC-046`–`TE-SC-048`，以及
[Media §11.5](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#115-共享媒体取样与证据复用) 的
`MA-SC-051`–`MA-SC-053` 落到可实现的取样、缓存、调度与投影边界。

Product 仍是用户结果与验收的唯一 owner；[Timeline Rendering Architecture §5.3.5](..//architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)
固定了「未来真实媒体 owner = `movix.media`」以及 Qt 只拥有 lifecycle/acceptance/单一 envelope publication 的边界。
本文不改变这两者，也不新增 Project/schema、第二 renderer、第二 resource feed 或兼容 fallback。

AI 复用边界见 [AI Editing §12.6](../product/AI_EDITING_REQUIREMENTS_V0_1.md#126-视频剪辑-agent-与检索证据) 的
`AIE-REQ-204`：本轮只为未来消费者提供可追溯的媒体身份、精确时间、样本来源与失效语义，不建立无人消费的 AI API。

## 1. 范围与非目标

本轮交付：正式 `movix` Timeline 中可见 Video Clip 的真实连续采样画面，同批完成媒体取样、异步调度、有界缓存、
Timeline 投影与正式入口接线。

非目标（延期，不得为填充画面而伪造）：

- 音频 waveform；
- 面向 AI/RAG 的镜头检测、转写、OCR、embedding 或分析数据库；
- 变速/speed mapping（`TE-REQ-080` 要求未来接入时沿用本文的「按新映射重新接受」语义，但本轮不新增变速能力）；
- 正式性能阈值、固定 SLA、线程/进程拓扑或数据库选型。

`TE-REQ-086` 指出的采样密度、DPR、内存/磁盘预算与性能阈值在本轮只落地为可实现且可替换的常规参数
（见 §4、§7），不构成 Product 承诺；正式性能验收仍属独立范围。

## 2. Owner 与依赖方向

| 关注点 | 唯一 owner | 明确不拥有 |
| --- | --- | --- |
| Clip→source presentation time 映射、conform、display transform、VFR 语义 | `movix.core`（`resolve_clip_video_sample`，与 `resolve_video_at` 共享同一 `_resolve_layer` 实现） | 解码、缓存、UI |
| 真实解码、派生样本 identity/缓存/失效领域语义、有界 work | `movix.media`（`_frame_sampling` 共享解码、`timeline_filmstrip` owner、`sample_state` 共享状态词汇） | Project、history、Router、Qt |
| 每个 work 的 ORIGINAL/PROXY 解码源裁决 | `movix.app.RuntimeDecodeSourceResolver`（经 `TimelineFilmstripDecodeSourceAdapter` 注入 `TimelineFilmstripDecodeSourcePort`） | 第二 resolver、第二 decoder 路线、Project 写入 |
| 每标签 lifecycle、acceptance gate、当前 visible plan、leaf publication | `movix.ui.qt`（`_WorkspaceTimelineResourceRuntime` + `_TimelineQuickAdapter`） | 媒体真相、Project mutation、第二 observation feed |
| 可绘制几何与 opaque sample token | `movix.ui.viewmodel._timeline_render_projection` 的 immutable envelope | 媒体 path/bytes、decoder、Project 对象、异常 |

依赖方向保持 `core ← media ← (app) ← ui.qt`；`movix.media` 不 import Qt/app/program。QML 只取得 opaque sample token、
闭集 `pending|preview|ready|failed` 状态与 card-local 几何；不取得 path、PCM、decoder、cache、callback、correlation、
Core/Project 对象或 raw exception。

`RepresentativeThumbnailState`/`RepresentativeThumbnailLifecycle` 已按同一任务重命名为共享的
`MediaSampleState`/`MediaSampleLifecycle`（`movix.media.sample_state`）：代表图与 filmstrip 是同一种「未取得/取得/失败」
样本状态，不保留第二套同义 enum。

## 3. 样本身份与键

每个样本由 `TimelineFilmstripSampleIdentity` 完整描述（不含任何 consumer scope）：

```text
asset_id, stream_id, target, binding, media_revision, revision_signature,
source_presentation_time(请求时间), presentation_offset, display_transform,
display_width_pixels, display_height_pixels, implementation_revision,
stream_facts(观测到的物理流事实，可为 None)
```

- 该 identity 是**物理 work 去重键**与**请求身份**；**派生像素的 cache 键**是
  `TimelineFilmstripCacheKey(identity, decode_source)`（见 §13.3），其中 `decode_source` 是本次 work
  解析出的原始/代理 provenance。同一 Asset/Stream/revision/时间/显示规格且**同一解码来源**的不同 Clip、
  不同「同源不同 offset」引用共享同一份派生像素；原始与代理永不共享。
- `media_revision` 是**从文件 revision 签名（size/mtime/identity/stream facts）派生的稳定值**，不是 observation batch 的
  单调计数；同一未变文件的重新 observation（例：Project 编辑后的重新接受）不得改变 token。
- `stream_facts` 是已接受 observation 的媒体侧投影（coded 栅格、PAR、presentation 起点、duration、
  cadence、display 旋转/镜像、颜色解释）；它是代理等价比对的输入，缺失时不绑定任何代理，样本走原始媒体。
- `TimelineFilmstripSampleRequest` 在 identity 之上追加 `scope`（tab/session/runtime/project revision/…）与
  `generation`；**接受权与可复用性分离**：cache 命中不等于请求仍有接受权，Qt 侧每次交付仍要校验当前 generation 与当前 plan。
- `progressive` 默认 `False`；正式 Timeline 为 `True`。渐进订阅可先收到 `PENDING/LOADING` 的
  临时 artifact，订阅仍有效；最终 `READY` 必须是 `quality=ACCURATE` 的准确 artifact。准确订阅
  不收到临时图；两者共享同一 work/最终 cache，不因消费方式建立第二媒体身份。临时图只存于在飞 work、
  当前视图与有界的「最近显示」图片缓存，绝不写入准确 LRU 或磁盘派生缓存。
- 临时图有闭合的质量等级 `TimelineFilmstripSampleQuality`：
  - `ACCURATE`：覆盖请求时刻的真实帧，是唯一可发布为 `READY` 的等级；
  - `KEYFRAME_PREVIEW`：本次请求真正解码到的同步画面（`§5`），`source_presentation_time` 记录其真实 PTS；
  - `NEIGHBOUR_PREVIEW`：像素来自**另一个**附近准确样本。此时 artifact 的 `identity` 仍是请求的准确
    目标身份，`origin_identity` 指出来源样本身份，`source_presentation_time` 是来源帧的真实 PTS。
    二者不得混淆：`ACCURATE`/`KEYFRAME_PREVIEW` 的 `origin_identity` 必须为 `None`。
- 附近复用由请求上的 `nearby_source_tolerance` 显式限额（精确 `Time`，仅渐进订阅可带）：来源必须与目标
  同属一个 source group（Asset/Stream/`media_revision`/binding/revision signature/presentation offset/
  display transform/`stream_facts`/派生尺寸/实现版本/**decode provenance** 逐值相同，第二素材、旧 revision、
  不兼容颜色解释与另一解码来源一律不合格），且 `|Δ source_presentation_time|` 不超过
  `max(目标网格步长, 来源样本所属计划的网格步长)`。因此一张临时图最多覆盖它自己计划格的宽度，绝不会把
  远处图片铺满整条胶片带，也不会把代理像素当作原始样本的临时图。
- token 由 identity 的规范 repr 的 SHA-1 前 24 位十六进制派生（`fs-…`），是 leaf 唯一可见的样本身份；token 不泄露 path。
- 缓存命中还要求 `revision_signature`（原始）或已验证派生文件的 stat 身份（代理）与实际文件一致；
  解码前后各校验一次 revision（见 §6、§13.3）。
- 内存命中、磁盘命中与解码结果共用同一 `TimelineFilmstripCacheKey`；磁盘文件名是其 `repr(cache_key)`
  的 SHA-256，临时图（`KEYFRAME_PREVIEW`/`NEIGHBOUR_PREVIEW`）永不写入磁盘缓存（见 §7）。

## 4. Clip / viewport 到取样位置与 source presentation time

### 4.1 source presentation time

对某 Video Clip 与 timeline 时间 `t`：

1. Core `resolve_clip_video_sample(project, clip_id, t)` 返回 `ResolvedVideoLayer`（`source_time`、
   `sample_time`、`source_frame`、`conform`）。该函数只解析**请求 Clip 自身**的 mapping，不被上层遮挡影响（`TE-REQ-120`），
   也不依赖 Program 合成层。
2. conform = `none` 时 `sample_time == source_time`；`nearest_frame` 时按源 `frame_rate` 取最近合法帧，并夹在已知
   源时长内。未知 cadence 不伪造 frame number（`TE-REQ-081`）。
3. 请求时间 = `presentation_offset + layer.sample_time`（Asset presentation time）；`presentation_offset`
   必须参与映射（`TE-REQ-081`）。
4. 最终准确解码按该时间定位到**实际覆盖该时刻的帧**（§5），返回实际帧时刻；图片可追溯 Asset/Stream/binding/revision/
   请求时间/实际帧时刻/生成规格（Media §11.5）。

### 4.2 取样位置与密度

- 一个样本 cell 固定为 `_FILMSTRIP_CELL_SCREEN_PX = 80` 屏幕逻辑像素；content-space 步长 =
  `80 / horizontal_scale`，对应 source 步长 `step_content_x / pixels_per_second`。
- cell 网格锚定在 **Asset presentation-time 原点**（绝对 source 时间），因此：
  - 同一 zoom 下滚动不改变既定取样位置（`TE-REQ-121`）；
  - 左侧 trim / slip / split 时仍在范围内的 cell 保持**同一 source 时间**，identity 不变，缓存像素直接复用；
  - 右侧收短只移除越界 cell，延长只补新增 cell；
  - move（source mapping 不变）时 source 时间不变、只改变 card 上的 position，像素可直接复用并按新位置排列；
  - zoom 改变 source 步长时重新采样（`TE-REQ-080`）。
  裁剪边界可能产生一个从新 `source_start` 开始的 partial cell，它是一个新取样（不承诺所有旧样本都保留）。
- 只规划与当前 visible content 窗口相交的 cell 供 leaf 绘制；**纵向不可见轨道不产生 plan**，单 card 上限
  `_FILMSTRIP_MAX_CELLS_PER_CARD = 64`。不先生成整个素材的影片带（`TE-REQ-121`）。
- 相邻视口预取（2026-11-05，2026-11-06 修订）：同一 plan 另给出可见窗口两侧各至多
  `_FILMSTRIP_PREFETCH_CELLS_PER_SIDE = 6` 个**同一 source 网格**的候选 `prefetch_cells`，限制在该 card
  自己的 source 范围内。它们不投影给 leaf、不占 runtime 的 QImage 驻留、不参与「视口是否铺满」判定，也
  从不以 `PENDING`/`ready` 出现在卡片上；只以 `PREFETCH` work 解码并进入 owner 的 LRU 缓存。
  runtime 只订阅其中**有界的方向性子集**：按相邻两次 accepted viewport 的位移与耗时估算每秒跨过的格数，
  领先侧 2–6 格、落后侧 0 格；方向静止时两侧各 2 格；缩放（网格变化）时不预取。反向滚动在下一个 plan
  即替换该子集，旧预取请求按普通 plan 差异 `mark_stale`。预取是机会性后台工作：只要当前可见集仍有未完成
  样本，runtime 就**不订阅**败取集，避免与可见需求、精修和 Preview 竞争解码容量。
- 临时图同批铺满（2026-11-06）：plan 与 reconcile 在同一轮内为仍无图片的可见格借用**同 source group**
  的最近已接受图片（包括当前 plan 的已接受格与有界「最近显示」缓存），时间距离上限见 §3；借用只改变
  runtime 的 QImage 引用与 `NEIGHBOUR_PREVIEW` 等级，不建立第二订阅、不改样本身份、不改 plan 几何。
  精确结果到达后原位替换并清除临时等级与来源。
- cell 取样时间取 cell 中心，并用 edit rate 取最近帧；再夹在 `[clip.start, clip.end - frame_duration]` 内，
  避免边界帧落到 Clip 之外。
- 样本解码尺寸 = `min(512, ceil(cell_screen_px * dpr)) x min(512, ceil(card_height * dpr))`，按**目标 cell 比例**中心裁剪后缩放到 cell
  （保持 display aspect，含 pixel aspect ratio 与 rotation/mirror）；源比 cell 更宽或更高时丢掉溢出边缘，绝不拉伸到目标比例。
  DPR 变化进入 identity，因此会重新生成。
- 被上层视频遮挡的 Clip 仍按自身 mapping 生成样本（`TE-REQ-120`）；linked A/V 仍是同一 composite card，
  filmstrip 只由 Video 成员提供，不产生第二 Audio card 或 pair resource state。

## 5. 解码与「编码关键帧 / 内容取样」分离

- 共享实现位于 `movix.media._frame_sampling.VideoSampleDecoder`：它校验文件 revision、bound stream 的
  index/format id/time base/start/duration/尺寸/pixel aspect 与 accepted observation 一致，再按
  `source_presentation_time` seek 并顺序解码到实际覆盖该时刻的帧。
- 最终准确取样的 seek 只用于**定位**；如果请求落在关键帧之间，返回的是覆盖请求时刻的帧（通常为前一帧），
  绝不把所有请求吸附到附近 I-frame 或 GOP 起始（`MA-SC-052`）。
- 不假设开放 GOP 可独立解码；始终从 seek 点顺序解码到目标帧。
- 临时图是单独标记的加载阶段，允许使用 seek 后首个可解码关键帧，不声称覆盖请求时刻。
  同一个共享 decoder 临时设置 `NONKEY`，按真实帧 PTS 记录实际时刻；结束时恢复 discard 策略并
  清空游程状态，准确阶段重新 seek。临时图不可取得时保留占位并继续准确取样，不制造成功结果；
  媒体 revision 变化仍拒绝交付。此条不放宽最终准确取样、播放、剪辑或导出精度。
- 前向连续请求默认**继续当前解码游程**而不重新 seek：当请求不早于上一次接受时刻，且按已知帧率（或已观测帧间隔均值）估算的跳过帧数不超过上一次 seek 实测解码帧数时，直接在打开的 decode 游程上继续；否则 seek。
  选帧语义与 seek 路径逐值相同（同一帧时刻、同一 RGB），因此该策略只影响解码成本，不影响样本身份、覆盖时刻或 leaf 结果。缺少帧率与帧间隔证据时保守走 seek。
- 每帧解码、缩放后、发布前都必须重验当前文件 revision（`ensure_revision_current`）；解码期间文件变化时该样本不能作为当前证据发布。
- display transform（rotation/mirror）与 pixel aspect ratio 在 RGB 转换后应用；色彩 metadata 的解释留给 Color 范围，
  本层不猜测。
- 同一个 work 内的多个请求复用同一个已打开 decoder，按 identity 顺序解码，因此
  「批量取样」与「逐个独立取样」走同一 `decode_at` 实现，选帧语义必然一致（`MA-SC-052`）。

## 6. 调度、去重、取消与迟到丢弃

- `TimelineFilmstripOwner`（Workspace 唯一，跨标签共享）持有 `ThreadPoolExecutor(max_workers=1..2)` 与
  一个 `RLock`；所有 work/cache/subscriber 状态在同一临界区内变更。
- `subscribe_batch(requests, continuation)` 把同一 stream/offset/transform 组的 miss 合并为**一个 work**，
  一个 decoder 顺序解码；cache 命中立即以 `READY` 交付（fire-and-forget，不阻塞订阅方）。一个 work 内的 identity 按 `source_presentation_time` 升序解码，使前向解码游程可以继续；交付仍逐 subscription 绑定各自 identity 与接受权，与订阅顺序无关。
- **解码源在 work 起点固定**（2026-11-08）：每个 work 在自己的 worker 上解析一次 ORIGINAL/PROXY binding（§13.3），
  之后整组 identity 都从该文件解码；代理在 work 内解码失败时不是中途切换来源，而是把该 work 的剩余 identity
  以禁用代理的新一轮运行重新入队（每 work 至多一次，绝不循环），因此不会出现同一格在同一 work 内混用两来源。
- 暖 decoder 复用：owner 保留最多 `max_idle_decoders`（默认 2，可配置为 0 关闭）个已完成 work 的已打开 decoder，按 `VideoSampleSource`（target/binding/revision signature/offset/display transform/**decode file**）索引（原始与代理因此各自独立、互不复用）。下一次同源 work 取用前在该 worker 线程重新验证当前文件 revision 并重绑当前 work 的 cancel port；验证失败或取消中的项直接关闭并新建 decoder，不使 work 失败、不继承上一 work 的取消。owner `close` 关闭全部保留的 decoder。复用不改变样本身份、缓存键或接受权，只减少容器打开与流事实校验次数。
- 暖 decoder 的生命周期属于**造成它的观察范围**（2026-11-06 起）：owner 记录每个保留 decoder 最近一次 work 的 `MediaObservationScope` 集合，`close_scope(scope)` 只为该 scope 释放，`close_tab(tab_id)` 释放该标签记录的全部保留 decoder（tab 身份永不复用，因此不会误关其他标签仍在用的 decoder）。被取消/失效的 work（`cancel_event` 已置）**不回填**暖池：否则在标签关闭后到达的收尾 work 会把 decoder 重新放回一个已无消费者的池里。理由与实测：一个 4K 暖 decoder 约占用 170 MiB（codec 线程帧池 + pending/previous 帧），只按数量设上限会让它超出造成它的标签的生命周期；证据见[优化计划 §16](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#16-4k-播放内存调查与修复2026-11-06-交付)。
- work 按 identity 去重：同一 identity 已在飞行且尚未解码时，新订阅者附着在同一 work 上；已解码则命中 cache。
  附着同时**提升该 work 的秩**：新订阅者要求更高优先级或渐进阶段时，work 改用自己的新 `(phase, priority)`
  重新入队、开启未完成的临时图阶段，并（不再是最低优先级时）退出预取语义（不再申请后台回合）。
  否则「先被预取、随后进入视口」的格子会一直排在精修之后、且永远拿不到临时图，表现为连续滚动后
  可见格长期空白。提升只改调度秩与阶段，不改订阅、identity、cache 键或取消语义。
- 渐进 work 先交付整组临时图，再释放 decoder、把同一 work 放回等待队列执行准确精修；
  在飞身份与订阅保持不变。等待中的临时图阶段优先于准确精修，同阶段仍按 P0/P1、同级 FIFO，
  不宣告抢占正在执行的解码。迟到的渐进订阅者可取得该 work 已有临时图，随后取得最终结果。
- 协作取消：`cancel`/`mark_stale`/`close_scope`/`close` 从 work 移除订阅者并**立即撤销接受权**（`_works`/`_inflight`）。
  执行槽只在 wrapper 真正退出时释放：仍在本 owner **等待 deque** 的 work 直接移除；**已经提交给 executor 的 callable 保留槽位**，
  只以 `cancel_event` 撤销接受权，让 wrapper 实际执行到 `_finish_work` 后再释放——**不用 `Future.cancel()` 提前回收槽位**
  （它只标记 future，排队对象仍要等 worker 取走）。正在执行且暂时不响应取消的 worker 同样继续占用容量。
- 提交队列容量：`max_pending_works`（默认 128）限制同时存在（运行+排队）的 work 数；超限时该组以
  `FAILED + MediaSampleState.UNSUPPORTED + failure_code=media_filmstrip_queue_full` 拒绝。owner 另维护自己的有界等待
  deque，**只向 executor 提交至多 `max_workers` 个 callable**（`submit` 仅在真正占用的槽 < `max_workers` 时发生，work 结束/
  取消时 `pump` 下一个），因此实际线程池队列不会因“提交后立即取消”或“取消正在运行的 work”而无限增长。
- 容量通知（生命周期约束）：owner 提供 `add_capacity_listener`/`remove_capacity_listener`；任一 work 结束或执行槽释放时通知注册者。
  Qt runtime 在生命周期内注册、revoke/close 注销；收到通知后重置重试预算并重规划仍有效的请求，因此**容量恢复本身即可唤醒请求**，
  不依赖用户滚动或恰好收到本 runtime 的其他交付。
- 背压恢复：Qt 侧收到 `media_filmstrip_queue_full` 或发现仍有未完成请求时，安排**有界、可撤销**的延后重试（250ms，最多 8 次/plan）；
  一次真实交付、容量通知或新 plan 会重置重试预算；即使重试窗口已耗尽，容量释放仍能恢复请求，且不会忙循环。
- 逐样本渐进：一个 work 内每解码完一个样本就立即交付，不等整批结束；取消与接受权校验仍逐样本生效。
- 共享取样 decoder 使用 PyAV `AUTO` 线程模式，codec 线程数取 `movix.media._decode_budget`
  的**单个后台 decoder 线程上限**（`max(1, min(4, cpu // 3))`）；容器/worker/暖 decoder 上限不变。
  这个上限只管“一个后台 decoder 能用多少线程”，**不是全局并发预算**——两个后台 decoder 仍会叠加。
  它只并行解码 GOP，最终准确阶段不跳帧、不改为最近关键帧、不改变实际 PTS 选帧或像素语义；代表缩略图共用
  准确边界，不消费 Timeline 专用临时图。该上限的理由是同机并发测量：6 线程的完整校验把并发首图从
  318ms 拉到 1496ms，4 线程时首图保持 259ms 而扫描只多约 28% 墙钟（见优化计划 §12.3）。
- 交互优先的全局协调（2026-11-06 修订）：真正的全局规则由 `movix.media` 的
  `InteractiveDecodeLease` / `wait_for_background_decode_turn` 拥有。可见（P0/P1）work 每次解码步骤持有一个
  交互租约；预取（P2）work 与代表缩略图在解码前先申请后台回合，有交互租约时最多等待
  `DEFAULT_BACKGROUND_TURN_WAIT_SECONDS`（0.25 s）再继续，因此长时间播放只降低后台速率而不会让完整校验
  永久停滞。物理 `FULL_SCAN` 同样每 15 帧申请一次后台回合。租约是运行期状态，不进入 Project、history、
  dirty、revision、observation 或任何 leaf 状态。租约本身也**有界**（2026-11-06 起）：每个租约带取得时间，
  超过 `MAX_INTERACTIVE_LEASE_SECONDS`（5 s）仍未释放即视为过期，`wait_for_background_decode_turn` 不再
  为它让位且 `decode_priority_snapshot()` 不再把它算作活动租约（另计 `expired_leases`）。生产帧需求的
  刷新间隔是数十毫秒，因此真实交互不受影响；这条上界只保证**任何**丢失的释放路径都不能让完整校验
  永久减速。Preview 的 Qt 桥同时只保留最新一次 authoritative 请求的租约（更早的 serial 在提交时即释放），
  因为执行器是 latest-wins、旧 serial 永远不会成为显示帧。**陈旧上界只结束后台让位与活动计数**，不取消
  也不释放请求或解码器：请求完成、迟到拒绝、身份/句柄有界淘汰与取消/关闭释放各有独立 owner；native 有界
  delivery 队列满时优先丢 frame delivery，全为终态时丢最早终态（最新 serial 的终态仍留在队列），因此这里
  是「有界 + 有上界兜底」而不是「无损保证」。同机 120 s 可见窗口 10 个 cell 的复测：空闲首图
  153.6–159.4 ms / 铺满 642.8–671.7 ms，并发真实 `FULL_SCAN` 时首图 177.6–206.1 ms / 铺满
  786.4–902.8 ms，均满足 ≤300 ms 与 ≤1 s（见优化计划 §13.2/§13.3）。
- 优先级与阶段排序（2026-11-05 修订）：`TimelineFilmstripSampleRequest.priority` 取闭合
  `TimelineFilmstripSamplePriority`：`INTERACTIVE`（P0，用户当前正在看的样本，如播放头所在 cell）、
  `VISIBLE`（P1，接受视口计划出的其余可见 cell）、`PREFETCH`（P2，相邻视口预取，见 §4.2 与 §8）。
  一个 work 的调度秩是 `(phase, priority)`：**仍欠临时图的 work（phase 0）先于任何精修 work（phase 1）**，
  同 phase 内按 P0 → P1 → P2、同级 FIFO。因此新视口的临时图不会排在旧视口的整组准确精修之后；P2 永远最后。
  同一 priority + 分组键的 miss 仍合并为一个 work（P2 另加分组后缀，绝不与可见 work 共用解码游程），
  同一 identity 仍在飞行时沿用既有 work（优先级不改变 work 身份与样本身份）。
- 逐 identity 撤销（2026-11-05 修订）：work 被执行前逐 cell 检查**仍被本 work 的订阅者需要**。滚动后即使
  还有一个重叠订阅让 work 保留，已撤销订阅的 cell 不再解码；从等待队列恢复的 work 跳过已交付 identity，
  因此部分撤销只缩短解码范围，不产生重复工作。
- 执行槽让出（2026-11-05 修订）：一个 work 每交付一个 identity 后检查等待队列中是否存在**秩更优**的 work
  （阶段优先、再按优先级）；存在时立即释放 decoder、把自己放回所属优先级队列尾部、让出执行槽，不宣告任何
  订阅被取消、不交付失败。这样 120 秒宽视口的整组准确精修不会长期占住唯一 worker，新视口的临时图与当前交互
  最多等待已在飞的那一次解码。精修中途被让出的 work 保留已交付集合与订阅，恢复后继续，`preview_complete`
  与 `decoded` 语义不变。
- 可观察诊断（2026-11-04）：`decoder_open_count`（真实打开的容器数，暖复用不计）与
  `cancelled_subscription_count`（cancel/mark_stale/close_scope/close 实际撤销的订阅数）。二者只用于
  `tools/perf/media_interaction_baseline` 这类诊断，不是产品状态，也不进入 Project。
- 前台优先：当前标签进入 pointer 手势（move/trim/blade）时，runtime 取消在飞的 filmstrip 订阅并在手势期间不再启动新 work，
  手势结束后重新规划可见 cell（已接受像素保留在屏）；这实现 `PPC-REQ-056` 的前台优先，也避免派生工作与编辑输入竞争。
- 迟到丢弃：交付携带精确 request；Qt 侧只有在 token 仍在当前 plan、且 `request` 与登记的请求逐值相等时才接受。
  旧 revision/旧时间/旧标签的 token 不在当前 plan，直接丢弃；`stale` 不是可发布的 leaf 状态。
- 接受权重建时的 freshness 对账：每次重新规划前，runtime 用**当前** Project 的 Asset baseline/binding 和已接受的 observation
  重新分类；只有仍为可消费的 Asset 才保留其 image，变化/失效的 Asset 立即丢掉旧像素。因此 Project 变更不会先清空再补回，
  但 Replace/Relink/Reselect、媒体失效或 `close_scope` 也不会让旧 revision 的图冒充当前样本。
- 原子发布：单个 settled viewport/工程投影被接受时，runtime 在同一次调用内完成对账并发布 filmstrip（不靠下一 tick 补回），
  使 leaf 不会观察到「全部 pending」的中间帧；新进入区域仍按需异步补齐。快速连续的 viewport 变化（`TE-REQ-039A` 平滑 follow pan、
  滚轮/滚动条连发）按**节流**（throttle，非 debounce）合并：每次变化标记「有待规划 viewport」，
  距上次规划已超过 48 ms 时立即规划（前沿），否则由唯一一个可取消计时器在窗口末尾规划**当时最新的**
  accepted viewport。因此连续出现间隔小于窗口的变化流也保证每窗口至少规划一次，不会因「每次变化都重置计时器」
  而永久饥饿；窗口内最多一次全量重规划。期间已接受像素保留在屏，最终 viewport 仍完整补齐，
  且过期中间 plan 不会建立订阅或覆盖最新结果。
- 失败恢复：owner 把 `MediaError.code` 映射为 `MediaSampleState`（offline/changed/binding_mismatch/unsupported/
  decode_failure）；Qt 侧把该 token 记为 `failed`，不再自动重试同一 identity（避免失败风暴）。媒体 revision 或
  mapping 变化会生成新 identity/token，从而自然重试。
- 资源竞争：work 数量由线程池与可见 plan 上限约束；不可立即停止的解码只撤销接受权，不谎称已停止（Media §11.5）。

## 7. 缓存位置、容量与图片驻留

- **内存 LRU**（`OrderedDict`）按 `TimelineFilmstripCacheKey`（identity + 解码 provenance）存
  `TimelineFilmstripSampleArtifact`（RGB bytes）。默认
  `max_cache_entries = 2048`、`max_cache_bytes = 64 MiB`；两个上限任一超限即从最旧开始淘汰，单个条目自身超字节预算时同样被淘汰
  （缓存保持有界，不因避免清空而留下超预算项）。`cache_size`/`cache_bytes` 可观察，`clear_cache()` 立即释放。
- 缓存命中仍需重新校验当前文件 revision（stat + expected baseline）；不匹配时丢弃旧像素并作为 miss 重新解码，
  绝不把旧图当成当前证据交付（`MA-SC-053`）。缓存命中**不在调用线程同步校验**：它进入一个“verify+serve”work，
  文件 I/O 只在有界后台线程执行，交付前仍逐值校验接受权；Qt 规划/滚动线程因此不做文件 I/O。
- **磁盘派生缓存（2026-11-06）**：`<app-data>/Movix/filmstrip`（`MOVIX_FILMSTRIP_CACHE_DIR` 可覆盖，
  不可用即禁用）保存准确样本的 RGB24 像素，跨重启与跨标签复用。它是**可删除、可重建的派生资源**：
  不进入 Project/history/dirty/revision，不参与恢复，删除只需重新解码。
  - 键 = `sha256(repr(TimelineFilmstripCacheKey(identity, decode_source)))`（含 Asset/Stream/binding/
    revision signature/`media_revision`/请求时间/presentation offset/display transform/派生尺寸/实现版本，
    以及 §13.3 的解码 provenance），文件内另有 magic、栅格尺寸、payload SHA-256 与**该帧真实 presentation
    time**；任何一项不符、长度不符或摘要不符都按 miss 处理并删除该文件，绝不把损坏或替换过的文件当作像素来源。
  - 原子发布：同目录 `.tmp` + `os.replace`；中断只留下可回收的临时文件（超过 1 小时清理）。
  - 有界：默认 256 MiB 总预算（`max_disk_cache_bytes`），超限时按 mtime 最旧优先淘汰；写入后立即收敛。
  - 读写与 revision 复核**只在 owner 的 worker 线程**执行（GUI 线程不接触磁盘）；任何读/写失败只按 miss 处理，
    继续走既有解码生成路径，不影响工程可用性；只缓存 `ACCURATE` 结果，临时图永不入盘。
  - 只存像素与元数据，不触发 observation、不触发 `FULL_SCAN`、不做整文件哈希或全片预解码。
- Qt 侧「最近显示」内存（2026-11-06）：runtime 另持有最近显示的已接受图片（默认 96 项 / 24 MiB Qt 像素，
  按 LRU 淘汰，切标签/失效/关闭即清空），只作为临时图借用来源；可见集的 QImage 只保留当前 plan 实际引用的
  token，provider/纹理同样只随当前 plan 存留。显示不会从 owner LRU 移除条目，因此回到已加载区域是缓存命中，
  不经重新解码。
- Qt 侧驻留：runtime 把已接受样本转成 `QImage`，通过 `_TimelineFilmstripImageProvider`（注册在唯一
  `QQuickView` engine 上）以 opaque token 暴露给 QML `Image`。每次 publication 只保留当前 leaf 实际引用的 token，
  其余从 provider 删除；`revoke`/`close`/切标签清空全部图片并取消 work。
- 预取驻留（2026-11-05）：`PREFETCH` 订阅的像素**只存在于 owner 的 LRU**，runtime 不为它保存 `QImage`、
  不为它登记 `_filmstrip_states`，也不把它算作「视口铺满」；订阅在终态交付后即从 runtime 索引移除。
  因此回到已加载区域时是 owner 缓存命中（后台 revision 复核 + 立即交付），而不是滚动时才重新解码。
- 图片、cache 与 token 都不进入 Project JSON、history、dirty、revision、selection 或 playhead（`TE-REQ-085`）。

## 8. Timeline 投影与 leaf 契约

- `_TimelineRenderProjection` 在纯 Python 中按当前 viewport 计算 `_TimelineFilmstripPlan`（每 card 的可见 `cells`：
  `timeline_time`、card-local `local_x`/`local_width`，以及 dpr-aware 样本尺寸；另有 §4.2 的 `prefetch_cells`，
  只用于相邻视口预取，不进入 leaf）。cell 取样时间取 cell 中心后**先对齐到最近 edit-rate 帧**，
  再夹进 Clip 范围，因此非整除的 source 步长不会让 Core 映射以「未对齐」拒绝该样本，样本身份始终是一个 edit-rate 帧。
- snapshot 的 leaf-safe `filmstrip_visuals` 每个 sample 只含 `token`、`state ∈ {pending,preview,ready,failed}`、card-local `local_x`/`local_width`
  与 `sample_key`。`preview`/`ready` 有 token；`pending`/`failed` token 为空。临时图 token 为准确 identity token 加
  `-preview`，准确结果使用原 token，确保 QML 图片 URL 变化后实际换图；row 的 `sample_key` 不变，delegate 不重建。
  临时图右下角显示强调色圆点，准确结果到达后消失；准确失败时移除临时图并显示失败占位。
  接受权重建时可继续显示仍有效的临时图，但必须重新订阅精修，不能因已有图片而停止工作。
  `sample_key` 是投影层样本身份（owning card + zoom step + 绝对 source 网格位置），
  scroll/move/trim/slip 下不变、zoom 下变化，并且**在同一次交付内唯一**（即使边界 cell 因 clamp 映射到同一 source 时间也不重复）。
- Clip 的 leaf 身份由 render owner 在 runtime 生命周期内稳定分配（`Clip id -> opaque key`），不随遍历序号漂移：
  前方插入/删除、轨道重排与 Undo/Redo 都不会给未变 Clip 换 key，也不会把已有 card delegate 重新绑定到另一个 Clip。
- viewport 或工程投影重新发布时**按 `sample_key` 逐样本 carry-over**：仅当旧 cell 的请求 source time 与新 cell 一致时保留其已接受的 token/state，
  并按新几何重新锚定；source time 变化（clamp 边界、slip、媒体变化）时保留同一 row 但退回 `pending`，不带旧 token 冒充当前样本。
  因此 scroll、move 与左右 trim 下仍有效的 cell 保留其已接受 token/state 与 delegate，leaf 不会先看到整卡清空、下一 tick 再补回；
  zoom、DPR 与媒体变化则诚实地变为 pending 并重新取样。
- `publish_filmstrip(...)` 通过既有 owner acceptance gate（renderer epoch/generation + 当前 envelope）发布，
  并逐值校验 visuals 覆盖当前 plan、且每个 sample 的几何与 plan 逐值一致；不一致时拒绝，不发布漂移几何。
  媒体当前不可消费时仍为该 card 的每个 cell 发布中性 `pending` 占位（不假装 ready、也不偷换几何），
  错误原因由同一 Clip 的既有 resource visual 承担。
- adapter 把 sample 转成 QML `filmstrip` 列表（`state/x/width/source`）；QML 只绘制 `Image.PreserveAspectCrop` 与
  中性/错误占位，不拥有时间映射、media identity 或 acceptance。
- 层级与透明度：filmstrip 像素画在 card 背景之上、文字/状态/拉手之下且不透明度不降低；card 的
  `video_clip`/`audio_clip` 背景只在无真实像素处作为诚实占位。**selection/primary/hover/rejection 边框画在 filmstrip 之上**
  （透明填充的边框 overlay，z 在 pixel/status 之上、grips 之下），保留既有优先级，不重新添加整卡染色遮罩。
  per-Clip resource 状态**始终**是底部紧凑状态片（小圆角 chip，不跨整张 card、不遮挡画面），仍逐 Clip 显示 `V`/`A` 与状态词；
  图片暂未完成时也不扩展为整卡染色遮罩，无真实像素时由 card 背景而非状态层承担诚实占位。
  filmstrip ready 时给整卡文字加深色 outline 保持可辨。
- 模型稳定性：adapter 用私有 `QAbstractListModel` 持有 card 的稳定 opaque identity，插入/删除/重排按
  最长公共子序列只对真正变化的行发 insert/remove（未变 row 不删除重建）；每张卡另有一个私有增量 `QAbstractListModel` 保存其 samples，
  row 身份是 `sample_key`：新增/离开的 cell 发 insert/remove，仍存在 cell 的 geometry、pending↔ready 与 media token 变化只发对应 role 的 `dataChanged`。
  QML card delegate 声明 `cardKey` role，sample delegate 声明 `sampleKey/token/state/x/width/source` role；几何、资源状态与 selection 仍为 keyed 属性。
  因此选择、playhead、filmstrip 交付、插入/删除/重排/移动其它 Clip 都不会重建或重置已有 card/sample delegate
  （也就不会重取或重解码已有像素）。Qt model 只是唯一 accepted immutable envelope 的显示投影，
  不拥有 Project、编辑、媒体或 acceptance 真相，不引入第二 writer/renderer。
- 卡片结构、selection 与编辑命中面不依赖 filmstrip 是否 ready（`TE-REQ-121`）；`_set_render_envelope` 的
  pointer-cancel 条件不比较 `filmstrip_visuals`，因此迟到图片不会打断进行中的 move/trim gesture。

## 9. 生命周期与失效矩阵

| 触发 | Project/history | filmstrip 行为 |
| --- | --- | --- |
| 冷打开 / tab 激活 | 不变 | 先显示 pending；accepted observation 后按当前 visible plan 渐进补齐；磁盘命中样本按 READY 直接恢复（不重新解码） |
| scroll / zoom | 不变 | 重新规划可见 cell；仍有效的 identity 命中 cache 并在同一次发布中 carry-over（scroll 保留重叠、zoom 重新取样），新区域渐进补齐；旧 token 从 plan 与 provider 淘汰；leaf 不出现整屏 ready→pending→ready |
| Project 编辑（任意 Clip） | 单次结构化编辑 | 重新建立接受权（subscription revoke/restart）并先做 freshness 对账，但**不无条件清空**仍有效的图片：按完整样本身份逐样本 carry-over，plan 未变的 card 直接保留已接受像素，越界/变化范围重新取样（不承诺全部旧样本保留） |
| move（source mapping 不变） | 单次结构化编辑 | source time 不变、只改 card 位置；像素直接复用并正确对齐 |
| trim（左侧/右短）/ slip / split | 单次结构化编辑 | 仍落在范围内的 cell 按真实 source mapping 保持 identity 并复用；越界/变化范围重新取样；不承诺全部旧样本保留 |
| delete / Undo / Redo | 单次结构化编辑 | 删除对象的 card 消失，其 token 不在 plan；缓存可保留但不再被引用，且不复活对象 |
| Relink / Replace / Reselect | 单次结构化编辑 | 新 revision/binding 进入 identity，旧 token 全部失效并重建；同一编辑也让 resolver 丢弃旧代理（原始 revision 变化），旧代理像素与派生文件不再被引用 |
| 代理 ready / stale / 失败 / 被删除 | 运行时（非工程编辑） | 已显示图片按原 token 保留（不闪黑），新计划解析新 binding：代理可用则用代理，否则回退原始并记录 typed reason；缓存键不同，故不会互相顶替 |
| 切标签 / 关标签 / 窗口关闭 | session/生命周期 | 先 revoke acceptance，取消 work、清空图片与「最近显示」缓存；迟到交付无接受权；已发布的准确派生文件保留（可删除、可重建） |
| 派生缓存目录被删除/损坏 | 不变 | 全部按 miss 重新解码；损坏文件在读时删除；不影响工程打开、保存或播放 |
| Preview / Export 竞争 | 不变 | 派生 work 有界，不阻塞结构编辑或 Save；线程池上限即资源边界 |

## 10. 测试策略与已登记证据

渐进加载回归：`tests/media/test_timeline_filmstrip.py` 验证整组临时图先于精修、迟到订阅、
准确缓存不接收临时图、discard 策略恢复后准确 PTS/RGB 不变，以及取消/失效/关闭抑制迟到精修。
`tests/ui/test_qt_timeline_filmstrip_semantic.py::test_visible_previews_render_while_exact_decode_is_blocked_then_replace`
通过正式 Workspace 与语义 Driver，验证准确解码阻塞时真实 QML 图片可加载，解阻后 URL 自动切换、
delegate 身份不变且 Project 语义摘要不变。此为 offscreen 自动验收，不是物理窗口或严格性能证据。
相邻视口预取另有真实 runtime 证据：`tests/ui/test_qt_timeline_filmstrip.py` 断言预取订阅与可见订阅在
runtime 索引中互斥（同一 token 只能是其中之一）、无关工程编辑不再重解**可见**样本（预取只解码其它 source 时刻），
以及预取不写入 QImage 驻留。

- 纯映射与重采样：`tests/core/test_media_time.py` 覆盖 per-Clip mapping 与 timeline resolver 逐值一致、遮挡不被合成层替换、
  未知/越界拒绝；`tests/media/test_frame_sampling.py` 用可辨认像素覆盖 cover 的目标 cell 比例裁剪（4×2→2×2 取中心两列）、
  更高源取中心行、非方形像素、rotation 90 方向与“fit 保完整画幅”。
- 媒体取样与缓存：`tests/media/test_timeline_filmstrip.py` 覆盖真实 fixture 的精确时刻、VFR 实际帧时刻、
  rotation display transform、批量与独立取样一致、跨 scope cache 复用（单次解码）、byte/entry 有界、单条目超预算淘汰、
  revision 变化报 `CHANGED`、缓存命中期间文件变化失效、解码期间 revision 变化不发布、反序混合缓存
  （未缓存+已缓存）仍按请求顺序返回且逐订阅绑定自身 identity、多 Stream 绑定正确、`close_scope`/`cancel` 无迟到 ready、
  **前向解码游程继续**（密集前向采样的 seek 次数少于样本数、同一批次的交付仍逐 subscription 绑定）、
  **继续游程与独立 decoder 逐值一致**（时刻与 RGB 相同）、**暖 decoder 跨 work 复用**（同源第二 work 不新开 decoder）、
  **work 内 identity 按源时刻升序交付**、
  **未运行即取消后可立即重新请求**、取消正在运行的 work 不释放其执行槽且不增长 executor 队列、完成通知阶段未退出时连续提交/取消仍不增长 executor 队列、提交队列容量背压可重试且超过全部重试窗口后仍由容量通知恢复、
  缓存 freshness 校验不在调用/GUI 线程执行、逐样本渐进交付（第二条受阻时第一条已交付）、
  **部分撤销后撤销的 cell 不再解码**（重叠订阅保活 work 而首样本仍交付、其余时刻从未进入 decoder）、
  **运行中的整组精修让出 worker 给新视口临时图**（解码顺序为旧视口 4 张临时图 → 在飞的一次准确解码 →
  新视口临时图 → 旧视口其余准确解码）、**`PREFETCH` work 不与可见视口共用游程且不影响其交付顺序**。
- 投影：`tests/ui/test_timeline_filmstrip_projection.py` 覆盖只规划可见 video card、滚动稳定、zoom 重采样、
  边界夹取、遮挡 Clip 独立 mapping、**纵向不可见轨道被排除**、**source-anchored 网格在左侧 trim/右短/延长下保持稳定且只增删边界 cell**、
  `publish_filmstrip` 接受匹配 plan 并拒绝 drift、**按 `sample_key` 逐样本 carry-over**（同 zoom scroll / move / 左 trim / slip
  保留仍有效的 token 与 source time，zoom 与 DPR 不变化不发布 stale ready），以及 **Clip leaf 身份稳定**：
  前方插入、删除首项、轨道重排与删除后以同一 clip id 重新插入（Undo/Redo）都不改变未变 Clip 的 key。
- 私有 model 通知形状：`tests/ui/test_qt_timeline_card_models.py` 覆盖 scroll `[A,B,C]->[B,C,D]` 只删 A/插 D、
  几何变化只发 `X` role `dataChanged`、pending->ready 只发 token/state/source role `dataChanged`、card 前方插入/删首项各一行通知、
  card 重排不 reset 且保留 LCS 行。
- 真实 consumer：`tests/ui/test_qt_timeline_filmstrip.py` 覆盖真实媒体经 observation→filmstrip→QML leaf 出现
  `ready` 样本与 provider 图片、不同时刻像素不同、zoom 重规划淘汰 stale（等待已发布 envelope 与当前 plan 一致）、
  不可用媒体绝不 `ready`、背压后无需再次滚动自动恢复、超过全部重试窗口后由容量通知恢复、freshness 校验不在 GUI 线程、
  真实像素不被状态覆盖层遮挡与 **selection 边框画在真实像素之上**（像素级）、
  **选择/其他 Clip 移动不重建 card/sample delegate**、**插入/删除 card 不重建已有 card/sample delegate**、
  **pending->ready 只更新 role 而不重建 sample delegate**、**媒体 revision 变化立即失效已接受像素**、
  以及**滚动操作期间（而不是只在稳定后）观察已加载样本仍发布 ready**。
- 连续交互（2026-11-06）：`tests/ui/test_qt_timeline_filmstrip.py` 覆盖
  **预取格转为可见格后必须真正补齐**（先记录 `PREFETCH` 订阅，滚动后这些 token 成为可见需求并在
  `preview|ready` 内完成，且每个可见 token 仍只有一个与当前请求逐值相等的订阅）、
  **缩放借用最近图片并原位替换**（同一 plan 内同步借用、`NEIGHBOUR_PREVIEW` 与 `origin` 逐 token 记录、
  精修完成后临时等级与来源清空）、以及**节流规划不饥饿**（间隔小于窗口的连续变化流中至少发生一次规划）。
  `tests/media/test_timeline_filmstrip.py` 覆盖邻居复用的质量等级/来源身份/时间距离上限/同 source group
  约束，以及磁盘缓存的命中（0 decoder 打开，字节与真实 PTS 逐值一致）、损坏文件按 miss 重抽、字节预算淘汰、
  目录删除后可重建。
- 正式 Workspace 语义驱动：`tests/ui/test_qt_timeline_filmstrip_semantic.py` 用真实素材与真实 `movix` 窗口，
  通过真实水平/垂直滚动条“按住拖动”在按住期间逐次断言连续规划的重叠 cell 的 sample delegate 与 provider 图片对象保持不变；
  真实右 trim 在把手仍按住时做同样断言；真实 Media Panel 拖入前置新素材、删除与 Undo 后
  原 Clip 的 leaf key、sample delegate 与驻留图片均不变。
- 回归：`tests/ui` 完整门、受影响 media/app/viewmodel/Qt、公共导入与依赖检查。

正式 `movix` 可见窗口、物理鼠标/hover/焦点、DPI、RHI 与性能证据按根 `AGENTS.md` 的 SSH 边界标记 `DEFERRED`；
offscreen 通过不升级为正式产品证据。

## 11. 仍未决定项

本轮没有阻塞实施的未决项。以下为显式延期并附重开条件：

- ~~磁盘缓存 / 跨重启复用~~：已由 §7 落地（内容寻址、原子发布、字节预算、worker-only I/O、
  删除/损坏即重抽）。仍未做的只有：跨进程共享写入锁与后台预热扫描；需要多进程并发证据与 Performance
  `OPEN-076` 预算接线后再评估，当前多进程同时写同一键由 `os.replace` 保证不会读到半成品。
- **AI / RAG 上下文**：需要 AI 任务授权与 scope 设计；本轮只提供 identity/时间/来源/失效语义。
- **变速 / speed mapping**：已由 [Clip 时间映射 Contract](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md) 落地。样本身份经 `ResolvedElementSample.source_time` 取得映射后的真实源时刻，恒定变速与定格不需要第二套 identity：速度改变即改变源时刻，旧样本自然失效；定格 Clip 的全部取样点解析到同一持帧。
- **正式性能阈值与 DPR 矩阵**：需要 Product 锁定设备、负载与 cold/warm 口径后形成正式证据；
  当前实现只保证有界与 dpr-aware。代理接入后的同机实测见
  [优化计划 §18.10](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#1810-timeline-代理接入后的同机复测2026-11-08)，
  它仍是诊断数据，不是物理 present/DPI/RHI 证据。
- **代理覆盖与回退边界**：代理触发仍只按源栅格（≥4K）；1080p 及以下素材没有代理，也没有代理路径可测。
  代理 ready 后只影响**新计划**的格子（滚动/缩放/视口变化）；已显示的准确原始图不会为「改用代理」而重新解码，
  这是刻意的：避免无意义的重复解码与闪烁。
- **waveform**：属 Audio 范围，使用独立 owner 边界，不复用本文件的 sample identity。

## 12. 复合 Clip / Element 下的样本身份与映射（`OPEN-087`，技术契约已收口）

本节把 [Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) 收口为 filmstrip 的 Element 级映射。状态：**已实现并接线**；第 3–9 节的 identity、缓存、调度、取消/迟到与 leaf 契约不变，映射入口与所有权粒度为 Element。

- **请求单位**：一次 filmstrip plan 以 **视频 Element** 为单位，而不是 Clip。plan item 携带 `(track_id, clip_id, element_id)` 与私有 request scope；`element_id` 是 sample 归属的最终 oracle，`clip_id` 只用于定位与诊断。
- **映射入口**：Core `resolve_clip_video_sample(project, clip_id, at)` 由 `resolve_element_video_sample(project, element_id, at)` 取代（名字以实现后 `__all__` 为准）。它对某视频 Element 与节目时间 `t` 计算：先取 Element 绝对有效范围 `[clip.start + clip_range.start, clip.start + clip_range.end)`，未命中即不产生样本；命中时 `source_time = element.source_range.start + (t - element_absolute_start)`，其余 conform/presentation_offset/帧对齐规则与第 4.1 节逐值相同。
- **取样位置**：cell 网格仍锚定 Asset presentation-time 原点、步长与密度规则不变；但裁剪边界从 `Clip.timeline_range` 改为 Element 的绝对有效范围，因此同一 Clip 内不同视频 Element 各自拥有独立的计划窗口与 partial cell。
- **identity**（勘误 2026-11-08：`element_id` 未进入 identity，Element 归属由 plan/request 携带；身份字段以 package
  `__all__` 与 §3 为准）：同一 Clip 内两个视频 Element 引用同一 Stream 且 `source_range` 相同时，样本 identity 相同，
  接受权由每个 Element 的独立 request/scope 决定。同一 Clip 内两个视频 Element 引用同一 Stream 且 `source_range` 相同时，样本 identity 因 `element_id` 不同而不同——这是刻意的：Element 是归属与迟到接受的单位，跨 Element 复用像素会让分离后的迟到结果贴到错误卡片。
- **迟到接受**：分离后旧 Clip 不再存在。任何以已消失 `(clip_id, element_id)` 组合交付的样本必须被丢弃；Element ID 在新 Clip 中继续有效且 `source_range`/`clip_range`/`stream_id`/display 规格逐值未变时可继续复用已接受像素。
- **取消项移除**：第 4.2 节末句“linked A/V 仍是同一 composite card，filmstrip 只由 Video 成员提供”失效。复合 Clip 的 filmstrip 由 `primary_element_id` 命中的视频 Element 提供；没有视频 Element 的 Clip 不产生 filmstrip plan，也不伪造视频缩略图。
- **反向检查**：plan、identity 与 leaf 中不存在 `linked`/`companion` 成员推导；`resolve_clip_video_sample` 与 timeline resolver 的逐值一致测试改为 Element 级 oracle。

## 13. 与 Preview / FULL_SCAN 的解耦（2026-11-08 交付）

Filmstrip 的取样身份、调度秩、临时图质量与磁盘缓存边界不变；本轮明确并回归它与 Preview、后台完整
校验的让位关系，避免 4K 交互时三者互相抢解码。

### 13.1 不等待规则

- Timeline 永远不等待 Preview：可见格子不进入 Preview 的请求队列，也不复用 Preview decoder。
- Timeline 永远不等待 `FULL_SCAN`：可见格子不请求完整证据，媒体准入仍按既有 provisional 规则
  （可以放置/修剪/显示缩略图，但不声明 verified）。
- 可见格子（P0/P1）在 `BackgroundDecodePause` 生效或 Preview 持有卡住的 interactive lease 时照常解码
  交付：用户正在看的内容不被后台让位规则冻结。
- 预取（P2）是后台工作：交互租约下压后有界让位，暂停期间真正停住，释放后从计划位置继续；它永远不
  抢在可见窗口之前。
- 旧视口仍然被撤销、预取格升级为可见格仍然要重新订阅并补齐，规则见 §6/§15；本轮未改变。

### 13.2 缓存边界（不变，明确记录）

- 内存缓存与身份一一对应；identity 自带 `media_revision`、`revision_signature` 与
  `implementation_revision`，因此 revision 变化或实现版本变化都不会命中旧像素。
- 临时图（`KEYFRAME_PREVIEW`/`NEIGHBOUR_PREVIEW`）携带 quality、origin identity 与真实 source PTS，
  从不写准确帧缓存、也从不以 `READY` 交付。
- 磁盘派生缓存以同一 identity 派生 key（包含 revision 与实现版本），`temp + os.replace` 原子写、
  头部摘要与尺寸校验、损坏即 miss 并删除、字节配额 + 最久未用淘汰；删除目录只损失重新解码。
- 关闭标签释放该标签的暖 decoder 与 scope 缓存；其他标签不受影响。
- 缩略图像素不进入 Project、history、dirty、revision 或 Export。

### 13.3 代理创作的 ACCURATE 样本（2026-11-08 已接入）

Timeline filmstrip 现在与 Preview 共用唯一 `movix.app.RuntimeDecodeSourceResolver`：`movix.media`
的 filmstrip owner 只接受一个 `TimelineFilmstripDecodeSourcePort`（由
`movix.app.TimelineFilmstripDecodeSourceAdapter` 实现），不新增第二个 resolver、第二个 decoder owner
或第二套解码路线。

- **每个 work 解析一次 binding，work 内固定**：`TimelineFilmstripOwner._resolve_decode_source` 在该 work
  自己的 worker 线程上、产生任何像素之前调用一次；payload checksum 等真实文件 I/O 因此永不在 GUI 线程。
  binding（`TimelineFilmstripDecodeBinding`）携带 source kind（ORIGINAL/PROXY）、`decode_source_identity`、
  原始 asset 身份（由 identity 携带）、原始 media revision、stream binding、`raster_scale`、派生尺寸、
  typed `fallback_reason`，以及代理专属的 proxy revision、`ProxySpec`、generator version 与已验证派生文件
  （`SampleDecodeFile`：路径、stat 身份、coded 栅格、PAR、presentation 起点、duration、frame rate）。
  同一 work 内不得在原始与代理之间切换。
- **代理 ACCURATE 的前提**（缺一即回退，见下）：resolver 返回 `PROXY`，即 metadata 完整、payload checksum
  正确、代理自身 probe 成功且 facts 与原始等价、PTS 单调、所需 source 时间被覆盖、generator/spec 受支持；
  发布前 decoder 再证一次派生文件 stat 身份（`ensure_revision_current`）才算「当前 binding 仍有效」。
  `ACCURATE` 的含义仍是「该 cell 请求的精确 source PTS 的真实像素」，与解码的是原始还是代理无关。
- **provenance 随结果保留**：`TimelineFilmstripSampleArtifact.decode_source` 携带
  `TimelineFilmstripDecodeBinding`，对外暴露 `decode_source_kind`、`decode_source_identity`、
  `proxy_revision`、`cache_key`，并保留 `identity`（请求样本）、`origin_identity`（仅邻近临时图）与
  `source_presentation_time`（真实 source PTS）。准确性代理图与准确性原始图互不覆盖：QT 侧只在
  「当前 token + 当前 identity + 当前 revision」全部匹配时原位替换。
- **标签代理策略（2026-11-08）**：每个 `TimelineFilmstripSampleRequest` 携带该标签、该 Asset 的
  session-only 代理模式（`movix.media.proxy_policy.ProxyMode`），它进入 work 的分组键与 in-flight 查找，
  因此 `off` 消费者的 work 永不与解码代理的 work 合并、`force`/`auto` 也不会认领原始 work；同一 identity
  在不同模式下产生不同 decode provenance 与不同缓存条目。模式切换由 `ProxyPolicyOwner` 的 listener 丢弃
  该 Asset 已缓存请求并重新规划可见窗口，已接受像素保留在屏。策略与阈值见
  [优化计划 §19](MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#19-通用代理触发策略2026-11-08-交付)。

- **缓存身份分离**：内存与磁盘的派生像素键是 `TimelineFilmstripCacheKey(identity, decode_source)`，
  因而包含 source kind、原始 media revision、proxy revision、proxy spec、generator version、stream
  binding、source presentation time、`raster_scale`、派生尺寸、实现版本与派生文件 stat 身份。原始与代理
  永不命中同一条目；代理失效/revision 变化/文件被替换后旧代理 key 自然 miss（并受字节与数量上限约束）。
  与当前工程 revision 无关的编辑不清空仍然有效的媒体图片。
- **临时图永不升级**：`KEYFRAME_PREVIEW`/`NEIGHBOUR_PREVIEW` 即使来自代理也保持临时等级，携带同一
  provenance，且邻近借用要求完全相同 source group（含 decode provenance）。临时图永不写准确缓存。
- **回退**：proxy `unavailable`/`generating`/`failed`/`stale`、metadata 损坏、checksum 不符、facts 不兼容、
  原始 revision 变化、代理文件被删除/替换、proxy decoder 打开或解码失败，一律使用 ORIGINAL 并把
  `fallback_reason` 记入 provenance（resolver 的 typed reason；解码期失败用
  `FILMSTRIP_PROXY_DECODE_FAILED_REASON = "proxy_decode_failed"`，与
  `movix.app.DecodeFallbackReason.PROXY_DECODE_FAILED` 同一 token，由测试锁定）。回退不阻塞 Timeline、
  不产生空白永久等待、不改 Project/history/dirty/revision，迟到代理结果不得覆盖当前原始帧。
- **不等待**：可见 P0 仍先于其他可见格，临时图铺满仍先于精修，预取仍让位可见窗口与 `FULL_SCAN` 暂停，
  Preview 不等待 Timeline、Timeline 不等待 Preview 与 `FULL_SCAN`；`_idle_decoders` 现在按
  「原始/代理文件 + facts」区分暖 decoder，关闭标签仍整体释放。
- **Export 不变**：Export 从不读取代理，也不经过该 port（见 `tests/export/test_export_original_source_with_proxy.py`）。

诊断：`TimelineFilmstripOwner.decode_source_statistics()` 给出 `proxy_accurate_samples`、
`original_accurate_samples`、`proxy_preview_samples`、`proxy_fallbacks`、`proxy_decode_failures`、
`memory_cache_hits`/`disk_cache_hits`/`cache_misses`/`cache_evictions`/`decoder_opens` 与缓存占用，
供性能与回归区分 ORIGINAL/PROXY 路径。

### 13.4 证据

代理接入（2026-11-08）：`tests/media/test_timeline_filmstrip_proxy.py`（原始/代理永不共享缓存条目、
准确代理样本 provenance、代理 keyframe 仍是临时图、邻近图不跨解码来源、代理不可读/被替换时回退原始且
仍交付像素、磁盘 key 隔离）、`tests/app/test_runtime_decode_source.py`（adapter 的 PROXY/原始 binding、
facts 不兼容、revision 变化、range 覆盖、无 stream facts 不绑定、token 一致性）、
`tests/ui/test_qt_timeline_filmstrip_proxy_semantic.py`（真实 Workspace：代理解码、生成中仍出图、
payload 消失后回退、代理 READY 后新视口用代理、关标签释放 work/暖 decoder，且 Project/history/dirty/
revision 不变）。

`tests/media/test_timeline_filmstrip.py`：`test_visible_filmstrip_cell_still_delivers_while_background_decode_is_paused`、
`test_prefetch_yields_while_background_decode_is_paused`、
`test_visible_filmstrip_cell_delivers_while_a_preview_lease_is_stuck`、
`test_loaded_region_returns_from_cache_without_opening_a_decoder`，以及既有临时图/预取/磁盘缓存/取消矩阵；
Qt 侧证据见 `tests/ui/test_qt_timeline_filmstrip_*` 与语义 Driver。
