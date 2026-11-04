# Media Import 与 Timeline Filmstrip 优化计划 v0.1

状态：**PARTIAL（2026-11-03 实测后更新）**：已交付与现行契约兼容的调度/解码优化（见 §9）；
provisional observation 与首次导入去重仍是未决 FRONTIER（§7）。本文是开发计划，不改变
`MEDIA_PROBE_IMPORT_V0_1.md`、`TIMELINE_FILMSTRIP_SAMPLING_V0_1.md` 与
`EXPECTED_MEDIA_BASELINE_V0_1.md` 的已写定契约；已交付项已同步回各自 owner 文档。

## 1. 用户问题

当前导入 4K H.264 等大文件时，用户会经历两段串行等待：确认导入后等待完整媒体校验，
以及拖入 Timeline 后等待首帧和 filmstrip 样本。用户期望素材先可见、首帧先出现、Timeline
先可编辑，完整校验和其余样本在后台补齐。

## 2. 已核实事实

- Movix `MediaObservationOwner` 当前强制 `CadenceProbeMode.FULL_SCAN`，视频 probe 会从头到尾解码并收集 presentation PTS。
- 当前媒体导入 Contract 要求完整 observation 后才提交正式 Asset/baseline transaction。
- Timeline filmstrip 已有 sample identity、revision、取消、缓存和背压概念，但需检查样本数量、重复 seek、decoder 生命周期、队列优先级和 FULL_SCAN 资源争用。
- FilmCraft 的导入先读容器索引，帧生成由后台 `FrameServer` 调度；当前屏幕帧优先于播放预取，播放预取优先于缩略图；请求按媒体、时间、尺寸和 revision 去重并进入有字节预算的缓存。
- FilmCraft 对 Timeline/Project 缩略图使用低优先级单帧任务、有限 worker、过期任务取消和最近缓存帧兜底，不在导入时生成整段视频的全部图片。

## 3. 推荐目标流程

```text
选择文件 -> 快速索引：容器、流表、时长、尺寸、header rate、首帧
         -> 素材卡片 QUICK_READY，可显示并允许拖入
         -> Timeline 先显示首帧或诚实占位
         -> 后台 FULL_SCAN 校验 cadence/PTS/颜色/display facts
         -> 后台补齐当前可见 filmstrip
         -> 其余样本和邻近卡片低优先级预取
```

### 3.1 导入阶段

建议引入明确的运行时状态：`QUICK_READY`、`FULL_SCAN_PENDING`、`FULL_SCAN_READY`、
`FULL_SCAN_FAILED`。`QUICK_READY` 只表示容器和最小首帧事实足以开始编辑，不得伪称为完整
observation。`FULL_SCAN` 仍必须运行并发布完整 cadence/PTS 证据；失败时保留失败状态和重试入口。

正式 Project transaction、baseline、history 和 revision 的原子边界需要在 Contract 变更中
重新接受；不得通过在现有 `READY` 状态中塞入半成品来绕过契约。

### 3.2 Filmstrip 阶段

采用按需、按可见区域采样：

```text
P0 当前拖入卡片的首帧
P1 当前可见卡片的少量样本（按像素宽度限制）
P2 用户停止手势后的可见区域补齐
P3 邻近卡片和空闲预取
```

样本数按卡片宽度决定，不按视频时长决定。例如 300 px 卡片先取 6–10 张样本。缩放、滚动、
move、trim 或 blade 产生新 plan 时，旧的低优先级 plan 必须取消或标记 stale。

### 3.3 解码与缓存

- 同一 `(media identity, stream binding, revision)` 尽量复用持久 decoder，减少重复打开容器和 H.264 GOP seek。
- 首帧、代表缩略图和 filmstrip sample 使用统一 identity，前一阶段结果可被后一阶段复用。
- 缓存 key 至少包含媒体 identity、stream binding、source time、输出尺寸、display transform 和 media revision。
- 缓存命中、队列中、执行中的同一请求不得重复提交。
- FULL_SCAN 与交互帧请求不得互相饿死；交互请求必须拥有独立的高优先级资源预算。
- 迟到结果必须经过 renderer epoch/generation、media revision 和当前 sample plan gate。

## 4. 方案比较

### 方案 A：继续同步 FULL_SCAN，只优化解码

短期改动小，但素材栏和 Timeline 仍被完整校验阻塞，无法解决主要用户问题。不推荐作为主方案，
只可作为后续降低后台校验成本的局部优化。

### 方案 B：导入快速可用，FULL_SCAN 后台运行；filmstrip 采用优先级 FrameServer

这是推荐方案。它保留完整校验的可靠性，同时把首帧、Timeline 编辑和完整证据解耦。代价是需要
更新媒体 observation/import Contract，并增加 provisional 状态、取消、失败、重试和 late/stale 语义。

### 方案 C：导入时直接转代理或低分辨率中间文件

可以改善后续解码，但会引入代理生命周期、磁盘占用、路径和媒体一致性问题。应作为独立 Proxy
需求处理，不能用来掩盖导入和 filmstrip 调度问题。

## 5. 实施顺序

1. 增加诊断指标：首帧时间、确认导入时间、Timeline 首帧时间、filmstrip 完成时间、sample 数、cache hit/miss、decoder 打开次数、取消/迟到数、FULL_SCAN worker 占用。
2. 实现首帧 P0，并确保导入确认后不等待完整 filmstrip。
3. 增加 provisional observation 状态，明确其与完整 `READY` 的关系并更新 Contract/测试。
4. 将 FULL_SCAN 移到可取消后台 worker，支持 stale、失败和重试。
5. 实现按可见宽度限量的 P1/P2/P3 filmstrip 调度。
6. 复用持久 decoder 和统一 sample cache。
7. 用真实 4K H.264、VFR、长 GOP、缺失 PTS 和损坏文件验证降级边界。

## 6. 验收指标

- 导入确认后素材卡片可见时间；
- 素材卡片可拖入 Timeline 的时间；
- Timeline 首帧可见时间；
- 当前可见 filmstrip 达到目标样本数的时间；
- FULL_SCAN 完成时间；
- sample 规划数与实际解码帧数；
- decoder/container 打开次数；
- cache hit ratio；
- 用户拖动期间 UI 帧率和旧任务取消率。

自动测试需要覆盖请求去重、优先级、取消、stale、revision 失效、缓存复用和 FULL_SCAN 失败。
正式 `movix` 入口仍需进行真实 4K 文件 Windows GUI smoke；offscreen 不能替代物理窗口和严格性能证据。

## 7. 当前 FRONTIER

真正需要设计审查的最小未决项：是否允许在 `FULL_SCAN` 尚未完成时，把 `QUICK_READY` 媒体拖入
Timeline？推荐答案：**允许**。但必须用独立 provisional 状态表达，不得映射为现有完整 `READY`，
也不得在未知 cadence 时伪造精确 frame number。

2026-11-03 实测后仍未解决的两个具体缺口：

1. **provisional observation 的持久模型**：`MediaObservationOwner` 只接受完整 `FULL_SCAN` 证据，
   `import_probed_asset()` 把 cadence/display/baseline 一次性写进 Asset，Preview/Export 的 fresh
   admission 也要求 `FULL_SCAN`。要让素材在扫描完成前可见、可拖入，需要新的持久临时事实与一条
   显式的“provisional → proven”升级事务（Project schema、baseline 字段、history/dirty/recovery、
   preflight 消费规则都要一起接受），并按 `AGENTS.md` 走战略设计门；本轮不做静默降级。
2. **首次导入的重复扫描**：Import Review 自己调 `probe_local_media(FULL_SCAN)` 以获得 stream 明细与
   baseline，提交后再由唯一 `MediaObservationOwner` 对同一物理文件重新 `FULL_SCAN`。实测 4K 12 s
   长 GOP 片段单次 `FULL_SCAN` 约 2.9–3.9 s，因此首次导入实测约 6–8 s。去掉重复需要让 Review 只从
   owner 取证据（observation 需要携带足够 stream 明细或新增观察驱动的 Asset 导入），属于
   observation/import 公共面变更，未在本轮实施。
3. **在同一工作区内复用已完成 observation**（本轮已试做并回退，2026-11-03）：给
   `MediaObservationOwner` 加一个有界 retained 集合并按“当前文件 stat 与 observation 的
   `revision_signature` 逐值相同”服务，实测同一未变 4K 文件第二次 observation 3.89 s → 15 ms，
   并且能消除“每次 Project 编辑都让 Timeline/Preview 重新全片扫描”的实际卡顿。但 `tests/ui` 全量
   门暴露出四类契约级阻碍，回退未提交：
   - Media Panel 显式 **Recheck**、Strict Relink/Replace/Reselect 与转场 Paste admission 的语义
     就是“现在重新读物理文件”，复用会让这些路径返回旧证据、且丢失可见的 “Verifying …” 阶段；
   - Program/Preview 在编辑后的重新接受（chroma key 与 frame-size 像素用例）依赖一次真实重观察完成
     状态转换，即时交付会让该路径停在旧的已接受帧（30 s 超时未更新）；
   - 现有交付/诊断时序（checking → ready）是用户可见契约的一部分，纯时限变化也会使既有语义测试失效。

   因此该优化必须先定清**逐路径 freshness 策略**（哪些路径必须强制重读、哪些允许 stat 复验复用）与
   owner 的 work key / 证据语义，再同步 Contract 原子接入；不可作为纯内部缓存静默落地。

已在本轮关闭的相邻缺口见 §9（每样本重复 seek、work 内乱序解码、冷容器重复打开）。

## 8. 后续实施提示词

```text
目标：优化 Movix 的视频导入和 Timeline filmstrip，使大文件导入后能尽快可见、可拖入和显示首帧，完整媒体校验与其余帧样本在后台完成。

先读：AGENTS.md、docs/PROJECT_CONTEXT.md、docs/media/MEDIA_PROBE_IMPORT_V0_1.md、docs/media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md、docs/media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md，以及相关导入、MediaObservationOwner、representative thumbnail、timeline_filmstrip、frame sampling 和 Qt/QML consumer 代码与测试。

目标行为：快速索引后进入 QUICK_READY；FULL_SCAN 可取消后台运行；FULL_SCAN 未完成时允许 QUICK_READY 媒体进入 Timeline，但不得伪造完整 READY 或未知 cadence 的 frame number；首帧 P0、可见样本 P1、手势结束补齐 P2、邻近卡片 P3；按卡片像素宽度限量采样；复用同 revision 的首帧/代表图/sample 和持久 decoder；FULL_SCAN 不得饿死交互帧请求；迟到、取消、stale、revision 变化都经过 acceptance gate。

非目标：不引入代理媒体、第二 decoder owner、双 writer、fallback 或兼容字段；不改变 Core Project JSON 真相；不以增加 worker 数替代调度、缓存和取消设计。

实施要求：先核验 branch、HEAD、git status 和 diff 归属；先补诊断指标；如改变 observation/import Contract，明确 provisional 状态、Project transaction、history/dirty/revision、失败/取消/stale/重试语义并同步 Contract、实现和测试；公共 API 变化同步 __init__.py、__all__、API Map 和契约测试；按 AGENTS.md 设置 tests/.tmp 临时路径；不提交、不暂存，除非用户另行授权 Git 操作。

交付：修改文件与 owner 归属、导入确认/Timeline 首帧/filmstrip/FULL_SCAN 前后耗时、cache hit/miss、decoder 重用、取消/stale 证据、自动测试、真实 movix GUI smoke 清单和仍 DEFERRED 的物理窗口/DPI/严格性能边界。若无法安全改变 Contract，交付不改变当前契约的调度优化并明确剩余 FRONTIER。
```

## 9. 2026-11-03 实测与已交付调度优化

### 9.1 实测基线（4K 3840×2160 / 30 fps / H.264 / keyint 250 / 12 s，本机 Windows）

测量脚本放在任务临时目录（`tests/.tmp/media-import-filmstrip-opt/`，不进入仓库契约证据），
使用真实 PyAV 17.1.0 解码：

```text
probe_local_media(NONE)                      约 0.46 s
probe_local_media(FULL_SCAN) / observe       约 2.9–3.9 s
filmstrip 16 样本（每样本 seek，未优化）      10.98 s   ≈ 686 ms/样本
filmstrip 8 样本（每样本 seek，未优化）        5.11 s   ≈ 639 ms/样本
```

`skip_loop_filter` 一类快速解码参数在本 fixture 上没有收益（1.7 s → 1.8 s），因此**没有**引入
解码质量降级来换取 cadence 扫描速度。

### 9.2 已交付（保持现行 Contract 语义）

1. **前向解码游程继续**（`_frame_sampling.VideoSampleDecoder`）：请求不早于上次接受时刻、且按已知
   帧率/已观测帧间隔估算的跳过帧数不超过上次 seek 实测解码帧数时，在打开的 decode 游程上继续解码，
   否则 seek。选帧仍是“覆盖请求时刻的帧”，与独立 seek 路径逐值一致（新增等价性测试）。
   实测 16 前向样本 10.98 s → 2.11 s（约 5.2×），8 样本 5.11 s → 1.87 s（约 2.7×）；反向序列
   仍是每请求 seek。
2. **work 内 identity 按源时刻升序**（`timeline_filmstrip`）：一批可见 cell 只在一个 work 内顺序解码，
   交付仍逐 subscription 绑定自身 identity/接受权。
3. **暖 decoder 有界复用**（`timeline_filmstrip`，默认 2，可配置为 0 关闭）：同源后续 work 复用已打开容器，
   取用前在 worker 线程重验 revision 并重绑当前 work 的 cancel port；滚动/延迟补样本不再重复打开容器与重验流事实。

上述三项都不改 Project JSON、baseline 比较、history/dirty/revision、sample identity/token、
缓存键、接受权或 leaf 协议；契约文本已同步到
[Timeline Filmstrip](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) §5–§7/§10。

### 9.3 已试做并回退

`MediaObservationOwner` 的 retained-observation 复用（§7 第 3 项）已实现并用真实 4K 文件测量
（3.89 s → 15 ms），但 `tests/ui` 全量回归出现 5 个失败用例（显式 Recheck、媒体 drop admission、
转场 Paste “Verifying” 阶段、chroma key 与 frame-size 像素重新接受）；以
`max_retained_observations=0` 重跑同一集合全部通过，证实失败由该复用引入。因此该能力未被
提交，需先完成 §7 的逐路径 freshness 设计。

### 9.4 未交付

- ~~provisional `QUICK_READY`/后台 `FULL_SCAN` 状态与 Project 临时事实升级事务~~（§10 已交付，
  候选状态不持久化）；
- ~~首次导入消除重复扫描~~（§10：review 只做快速索引，完整扫描由共享 owner 在后台执行一次；
  Preview/Export 的 FULL_SCAN 请求与后台校验共享同一 work key）；
- observation 结果跨编辑复用的逐路径策略（§7 第 3 项）；本轮没有引入 retained observation
  缓存：pending 期间同一 Asset 的重复订阅已在 consumer 侧按 (target, baseline) 去重，已完成结果
  的跨编辑复用仍是 FRONTIER；
- 按可见宽度动态样本数、P3 邻近卡片预取与显式优先级队列（当前只有“只规划可见 cell + 源序解码”）；
- 正式 4K Windows GUI 计时、物理窗口/DPI 与严格性能证据仍为 `DEFERRED`；本节的毫秒数来自
  真实解码但非正式性能门。

## 10. 收敛后的导入与媒体消费管线

状态：**ACCEPTED / DELIVERED（2026-11-04）**。本节把用户选择收敛为“快速导入 + 后台完整验证”，
已按 §10.7 的顺序在同一批次完成 Contract、Core 持久模型（v0.19）、导入、后台校验、Preview/Export
门禁与 Timeline 帧加载接线。规范文本由 [Media Probe / Import §9](MEDIA_PROBE_IMPORT_V0_1.md#9-临时素材与后台完整校验2026-11-04-交付)
与 [Project JSON v0.19](../formats/PROJECT_JSON_V0_19.md) 拥有；本节只保留设计选择与收敛结果。

### 10.0 未决语义的最终结论

| 计划中的未决项 | 结论 |
| --- | --- |
| 4 个持久状态 | 只持久 3 个（PENDING/READY/FAILED）。`QUICK_READY` 是导入 review 的候选观察等级，确认时同一次事务直接写 `FULL_SCAN_PENDING`，不进入文档 |
| record 绑定 quick/full observation token | **不持久化** token。物理 revision 绑定是 `expected_media_baseline`；证据接受权属当次 consumer 的 scope/revision |
| “Preview 可用受限路径或显示验证状态” | 选择**阻塞**：Pending 与 Failed 都以 typed reason（`media_validation_pending` / `media_validation_failed`）阻止 Preview，不实现受限第二解码路径 |
| “转场 handle 阻塞或安全子集” | 与 Preview/Export 同一 preflight 门禁，**全阻塞**，不做“安全子集”特例 |
| header 推断与 placement conform | 快速索引保存**未证明**的 `declared_frame_rate`（仅 header 候选，多流不一致则 None），只用于放置 conform 决策；provisional Stream 的 cadence 保持 unknown |
| 完整事实与已有 Clip 冲突 | 先在候选 Project 上验证；被 Core 拒绝时同一次更新改为 `FULL_SCAN_FAILED` + `validation_incompatible_with_edits`（Clip/Stream/baseline 逐值不变、无部分写入），UI 显示失败并提供 Retry；提交期竞争也按同一 typed 失败或显式提示处理，不静默停在 pending |
| Timeline 观察模式 | Asset 未 READY 时 Timeline 订阅 `CadenceProbeMode.NONE`，READY 后订阅 `FULL_SCAN`；provisional 卡显示 `unverified` 而非 `match` |

导入 review 的重复检测按“cadence 之外逐值相同”比较，因此快速索引不会把已完成的完整 baseline
误判为 changed。

### 10.1 阶段和 owner

```text
文件选择
  -> Quick Index        movix.media / MediaObservationOwner
  -> Provisional Asset  movix.app + ProjectSession
  -> Timeline 可编辑    movix.editing / app placement
  -> Full Verification  movix.media / MediaObservationOwner
  -> Capability Gate    movix.preflight / program / export
  -> Finalized Asset     ProjectSession transaction
```

各阶段职责固定如下：

| 阶段 | 读取/执行 | 结果 | 是否阻塞 Timeline |
| --- | --- | --- | --- |
| Quick Index | 容器索引、stream table、时长、尺寸、header rate、首帧、binding | `QUICK_READY` 或快速失败 | 否，快速失败除外 |
| Provisional Asset | 将 quick facts 作为候选媒体事实写入一次 Project transaction | `FULL_SCAN_PENDING` | 否 |
| Full Verification | 完整视频 PTS/cadence、音频可读性、颜色/display facts、尾部可解码性 | `FULL_SCAN_READY` 或 `FULL_SCAN_FAILED` | 否，除非目标操作需要完整证据 |
| Capability Gate | 按操作要求检查媒体证据等级 | allowed / blocked + typed reason | 只阻塞需要完整证据的操作 |
| Finalized Asset | 将完整 observation/baseline 绑定到当前 revision | 完整已验证 Asset | 否 |

### 10.2 持久状态和证据等级

媒体必须区分“可开始编辑”和“完整已验证”，不能把 header 推断写成已证明 cadence。建议在
Media Contract/Project JSON 中增加单一 owner 的 validation record（字段名待 Contract 定稿）：

```text
QUICK_READY
FULL_SCAN_PENDING
FULL_SCAN_READY
FULL_SCAN_FAILED
```

record 绑定 `asset identity`、物理文件 revision、stream binding、quick observation token 和
full observation token。`FULL_SCAN_PENDING` 仍允许 Clip 引用 Asset；它不允许被 Preview/Export
当作完整证据消费。

### 10.3 正常流程

1. UI 选择文件后，worker 执行 Quick Index；UI 显示可取消的“读取媒体信息”。
2. Quick Index 成功后，Media Panel 立即创建或更新 `QUICK_READY` candidate；代表首帧用 P0 请求。
3. 用户确认后，ProjectSession 以一次 transaction 提交 provisional Asset、受支持 streams、
   validation record 和 provenance；history/dirty/revision 只发生一次。
4. `MediaObservationOwner` 以当前 asset/revision/binding 启动后台 Full Verification；同一 work
   可被多个 consumer 共享，重复请求只增加 subscriber，不重复 decode。
5. Timeline 可以放置和编辑 provisional Asset；filmstrip 按 P0/P1/P2/P3 规则运行，使用 quick
   stream facts 和首帧，但未知 cadence 时只用 Time，不伪造 frame number。
6. Full Verification 成功后，在 freshness gate 通过时以一次 media validation update 发布完整 facts；
   baseline 和 confirmed stream ids 与该 observation 原子更新。
7. Full Verification 失败时保留 Asset/Clip 和已有编辑，validation 进入 `FULL_SCAN_FAILED`，
   UI 显示原因和 Retry；需要完整证据的 Preview/Export/transition admission 被 typed reason 阻塞。

### 10.4 Preview、Export 和编辑门禁

| 消费者 | `QUICK_READY` | `FULL_SCAN_PENDING` | `FULL_SCAN_READY` |
| --- | --- | --- | --- |
| Media Panel 卡片 | 可用 | 可用，显示校验中 | 可用 |
| Timeline 放置/移动/普通 trim | 可用 | 可用 | 可用 |
| Timeline 首帧/低优先级 filmstrip | 可用 | 可用 | 可用 |
| VFR 精确 frame 操作 | 阻塞 | 阻塞 | 可用 |
| 转场 handle 精确 admission | 阻塞或仅允许明确安全子集 | 阻塞 | 可用 |
| Preview | 可用受限路径或显示验证状态 | 由 capability 决定，不能伪造完整 facts | 完整路径 |
| Export / Burn-in / Final delivery | 阻塞 | 阻塞 | 可用 |

默认推荐 Preview 在 provisional 阶段允许基本画面预览，但必须在画面或状态栏标明媒体仍在
验证；如果 decoder 发现实际事实与 quick facts 冲突，必须切换到 typed failure，不静默继续输出。

### 10.5 失败、取消、stale 和重试

- Quick Index 失败：不创建 Asset、Clip、history 或 dirty。
- 用户取消 Quick Index：释放 worker，候选不落 Project。
- 用户取消 Full Verification：保留 `FULL_SCAN_PENDING` 和已有 Clip，下一次打开或显式 Retry
  可继续；不得标成 `FULL_SCAN_READY`。
- 文件 revision 在扫描期间变化：丢弃该 observation，保留旧 validation record 并进入 stale/retry，
  不覆盖当前 Asset。
- stream binding 不匹配：整次 verification 失败，不能 fallback 到第一条同类型流。
- Full Verification 失败：不删除媒体或剪辑；只更新 validation failure，并阻止依赖完整证据的操作。
- 工程关闭/标签关闭：取消该 scope 的 pending work；Save/Reopen 后按持久 revision 重新验证。

### 10.6 Save/Reopen 和兼容边界

Provisional Asset 必须能保存和重开，否则 Timeline 可编辑结果无法形成稳定产品闭环。Project JSON
需要持久保存：媒体 identity、locator、quick facts、validation state、revision signature 和
必要的 failure token；不保存 PyAV/Qt 对象、不保存临时 decoder、不把完整 observation 缩写成 header
事实。

首次正式发布前可以按 ADR-0006 对开发期 JSON 做破坏性 schema 升级；必须同批更新 codec、fixture、
Project round-trip、preflight、Preview、Export、Relink/Replace/Reselect 和所有旧测试 oracle，
不得保留双 owner、双 writer 或兼容 fallback。

### 10.7 实施门和停止线

实施顺序固定为：

1. 在 Media Contract 中定义 validation record、证据等级和 quick/full facts 的字段所有权；
2. 在 Core/codec 中定义 Project JSON 往返和 revision/failure token；
3. 在 MediaObservationOwner 中实现 Quick Index 与 Full Verification 的共享 work/cancellation；
4. 在 ProjectSession/Router 中接入 provisional Asset 的单事务提交和 finalized update；
5. 在 preflight/program/export 中接入 capability gate；
6. 在 Media Panel、Timeline 和 filmstrip 中接入状态投影、首帧优先和失败重试；
7. 最后删除导入确认对 FULL_SCAN 的同步等待，并完成旧路线删除扫描。

任何阶段如果无法同时证明 Project/history/dirty/revision、Save/Reopen、Preview/Export gate 和
stale/failure 语义，停止在该阶段，不把 provisional 数据偷偷映射为当前完整 Asset。

## 11. FilmCraft 性能对齐：实施与基线记录（2026-11-04 交付）

状态：**DELIVERED（同一批次完成设计收敛、实现与基线测量）**；公共行为已写入
[Media Probe / Import §10](MEDIA_PROBE_IMPORT_V0_1.md#10-性能对齐与-retained-observation-cache2026-11-04-交付)
与 [Timeline Filmstrip §6](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md#6-调度去重取消与迟到丢弃)，本节只保留
决策、实测数据与未覆盖项。

关键路径目标（已实现）：

```text
容器索引 + 首帧 -> 素材可用 -> Timeline 可编辑 -> Preview 可播放（按需 PTS）
                         ↘ 后台 FULL_SCAN -> 完整证据（Preview/Export 门禁分档）
```

### 11.1 已交付范围

1. 导入确认只做 `CadenceProbeMode.NONE` Quick Index；确认事务直接提交 `FULL_SCAN_PENDING`，
   不等待完整扫描、完整音频读取或整片解码。首帧由 Media Panel 代表缩略图在提交后异步请求
   （同机 4K 实测约 184 ms cold），不在 review 内同步解码。
2. `FULL_SCAN` 完全后台运行；成功 finalize、失败写 `FULL_SCAN_FAILED`，失败不自动重扫，
   Media Panel `Recheck` 是唯一的显式重试入口（`media_validation_retry_work`），它使用
   `force_refresh` 的独立物理 work，不并入较早扫描、也不复用 retained 结果。
3. `MediaObservationOwner` 提供有界 retained observation cache：只缓存 backend-free 的
   `AssetObservedMedia`，命中前在后台 worker 上按现有 revision 模型（size/mtime/identity）
   重新校验，校验失败即丢弃并重扫；缓存交付仍异步经过同一接受流程，并保留每个订阅自己的
   Asset identity 与 evidence。
4. `TimelineFilmstripOwner` 增加 P0/P1 两档调度（交互样本先于排队可见样本，运行中的解码不被
   宣告抢占）、样本按可见 cell 与卡片像素宽度限量、离开视口的样本立即撤销、同源 decoder 暖复用
   与 identity 去重；不新增第二 decoder owner。
5. Preview 门禁按证据等级分档（`ProvisionalMediaPolicy.ON_DEMAND_PTS`）：provisional 素材可由
   唯一生产解码会话按其真实 presentation time 解码后播放，界面显示「Verifying media」状态；
   输入颜色确认等既有门禁仍独立生效；Export、Delivery、Burn-in 与转场精确 handle admission
   仍要求完整证据。

### 11.2 同机基线（Movix）

工具：`tools/perf/media_interaction_baseline/measure_media_interaction.py`。素材
`C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`（1.02 GB，4K H.264，30 fps，240.9 s），
Windows / Python 3.13.14 / PyAV 17.1.0，cold 进程；quick index 取 5 次，其余按工具默认。

| 指标 | 实测 |
| --- | --- |
| 容器快速索引（素材卡片可见起点） | 310 ms 中位 / 387 ms 最慢（5 次） |
| Media Panel 卡片首帧（128×72） | 184 ms cold / 0.09 ms 暖缓存 |
| 后台完整校验 `FULL_SCAN` | 50.1 s（单次） |
| 完整 observation（owner cold） | 50.6 s |
| 重复导入/编辑后再次 observation（retained hit） | 10.5 ms 中位（3 次，0 次重扫） |
| filmstrip P0 单样本 | 161 ms cold / 5.7 ms 暖 |
| filmstrip 可见集（10 个样本，6 s 可见窗口） | 1.33 s cold / 6.2 ms 暖 |
| filmstrip 滚动 12 s 后新视口完成（旧视口立即撤销） | 2.51 s，期间取消 4 个订阅 |
| decoder 打开次数（10 可见样本 + 滚动后 4 样本） | 1 |

结论：编辑路径（导入 → 卡片 → 拖入 → 首帧 → filmstrip）已在亚秒到秒级；此前的主要体验差距是
「Preview 可播放」必须等 50 s 完整校验 —— 正是 §11.3 要求先评估的门禁，现按数据改为按需 PTS
播放（Preview 与卡片索引同量级可用，Export 仍要求完整证据）。

### 11.3 与 FilmCraft 的比较缺口（未关闭）

本轮**没有**运行 FilmCraft：它位于 `E:\projects\filmcraft`，需要先 `cargo` 构建 egui 桌面程序，
且真机比较必须在同一机器、同一素材、同一可见 source 范围与缩略图数量/尺寸下人工驱动 GUI。
本轮工具无法启动它，因此不提供任何估计值，也不宣称达到 FilmCraft 性能。重开条件：本机可运行的
FilmCraft 构建 + 同一 4K 素材 cold/warm 各 5 次记录，按交互指标中位 ≤ 1.2×、最慢 ≤ 1.5× 判定。

### 11.4 明确延期

- **P2/P3（可见区补齐、邻近卡片预取）**：渲染投影只为可见窗口计划 cell，离开视口的样本已被
  立即撤销，暖 decoder 与 retained observation 已覆盖滚动补齐与重复导入；在两档之外再建
  「补齐/预取」只会重复 P1 或为无人绘制的样本花解码预算，因此本轮不保留空档位。需要时以真实
  滚动/缩放测量为条件重开。
- **磁盘级 filmstrip 缓存与跨重启复用**：仍需容量与失效政策（Filmstrip Contract §11）。
- **代理媒体、以 header 事实充当完整 cadence、双 decoder owner、fallback**：不在路线内。
