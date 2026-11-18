# Media Import 与 Timeline Filmstrip 优化计划 v0.1

状态：**本轮代理接入与交互优化已交付，整体计划仍为 PARTIAL（2026-11-08 更新）**：
§9–§11 的导入、临时图铺满与调度优化已交付；
§12 交付交互优先调度、相邻视口预取与后台解码线程上限（并已勘误其 318 ms/铺满与“播放边界”结论）；
§13 消除证据确认的合成器与跨语言冗余拷贝、落实全局交互优先协调，并用正式 Preview 路径复测 4K 30 fps；
§14 收口 1920×1080 工程播放（轴对齐缩放与精确对半内核，compose 12.0 → 5.8–6.2 ms，30 s×6 进程达标）；
§18 已交付交互期间后台暂停、最新 seek 优先、代理运行时 owner、Preview 与 Timeline 的代理解码源接入，
以及唯一 Rust `VideoExecutor` 内的主 Preview GOP 帧缓存。Timeline 原始/代理缓存隔离、代理失效回退与
接入后的 4K 分组同机复测见 §18.10；后台校验暂停与代理就绪文案已按实际运行时状态投影。
仍未完成的是跨语言共享缓冲协议、原生侧约 8–10 ms 未细分开销与合成器 SIMD；
物理窗口/DPI/RHI、严格 present 与正式性能门仍为 DEFERRED，同机诊断不代表剪映性能等效。
本文是开发计划，不改变 `MEDIA_PROBE_IMPORT_V0_1.md`、`TIMELINE_FILMSTRIP_SAMPLING_V0_1.md`
与 `EXPECTED_MEDIA_BASELINE_V0_1.md` 的已写定契约；已交付项已同步回各自 owner 文档。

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

**Superseded（2026-11-07）**：本表是 §10 设计批当时的门禁选择，其中 Export/Burn-in/delivery 的
“PENDING 阻塞、READY 需要重扫”已由 §17 取代：导出只做 quick index 准入，并在渲染期按真实 PTS
验证实际消费区间；`FULL_SCAN_FAILED` 按 failure token 分流。Preview、转场 handle 与编辑门禁的
语义不变，详见 [Media Probe / Import §9.7a](MEDIA_PROBE_IMPORT_V0_1.md#97a-导出证据规则2026-11-07-交付)。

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

结论：这些数字只覆盖本表的 6 s 可见窗口，不能推断 120 s 等宽视口的影片带性能。
Preview 已改为按需 PTS 播放，Export 改为 quick 准入 + 渲染期消费区间验证（§17）；输入颜色确认等独立门禁仍生效。
用户宽视口的慢加载复现与渐进首屏方案见 §11.5。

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

### 11.5 宽视口首次加载：临时关键帧铺满后自动精修（2026-11-04）

用户明确选择「接受附近关键帧临时缩略图，优先快速铺满，随后自动替换为准确图片」。
本条替代先前首屏必须直接得到准确图片的限制；最终准确证据与播放/编辑/导出精度不变。
Product `MA-SC-052`、`TE-REQ-121` 与 [Filmstrip Contract §3/§5/§6/§8](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)
同步定义以下单一路线，不增加 Project 字段或 decoder owner：

- 正式 Timeline 请求 `progressive=True`。同一 work 先按 keyframe-only 策略交付标记为临时的图片，
  保留请求时刻与实际关键帧 PTS；临时图不进入准确 LRU，不作为 `READY` 证据。
- 整组临时图交付后，同一 work 重新排队精修；等待中的临时图阶段优先，同阶段内按 P0/P1。
  每阶段结束释放 decoder，复用仍经原有暖池与 revision 重验；准确阶段恢复原策略并重新 seek。
- QML 临时图显示强调色小圆点。精修图片使用不同 URL 原位替换，圆点消失、delegate 不重建；
  精修失败诚实显示失败占位。离开视口/失效/关闭立即撤销接受权，迟到结果不复活。
- 临时图在工程刷新后仍有效时可继续展示，但必须重新订阅精修，不能因已有图片停在临时状态。

同机同素材、10 个 cell 中心 `6,18,…,114 s` 的解码层诊断：原准确路径约 **15 s**；
关键帧临时图路径约 **0.65 s**（单格约 51–56 ms）。线程数增加仍需约 11 s，不能解决首屏；
D3D11 实验也仍约 7 s，未纳入生产实现。

生产 owner 两阶段路径（含缩放、P0/P1 与交付，新建 owner/空 owner cache，OS 文件缓存未清空）
另测三次：首图 **222.94 / 207.45 / 240.71 ms**，可见集铺满 **920.13 / 906.10 / 950.63 ms**，
准确精修完成 **17.24 / 17.74 / 18.81 s**；每次只打开一个 decoder。
再以同文件真实 `FULL_SCAN` 并发测一次：首图 **256.35 ms**、可见集铺满 **1171.47 ms**、
准确精修 **23.19 s**，仍只打开一个 filmstrip decoder；精修结束时 FULL_SCAN 仍在运行。
这些诊断数字不含 Qt 窗口显示耗时，不能宣称 FilmCraft 性能等效。
正式 owner 级测量工具新增 `timeline_progressive_filmstrip`，分别记录首图、可见集铺满与准确完成，
建议按 `--visible-seconds 120 --filmstrip-samples 10` 复测；真实 QML 两阶段自动验收见 Filmstrip Contract §10。
物理窗口/DPI/严格计时与 §11.3 同机 FilmCraft 对照继续未完成。

## 12. 连续滚动、拖动与播放的交互优先调度（2026-11-05 交付）

状态：**DELIVERED（实现 + 确定性回归 + 同机真实素材测量）**；§11 的“铺满 1.17 s”只证明宽视口
**首屏**时间，不能代表连续滚动、缩放、拖动与播放流畅。本节记录用户指出的真实调度缺陷、修复与
仍未达到的目标。规范文本由 [Filmstrip §4.2/§6/§7](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) 与
[Color Contract §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 拥有。

### 12.1 已复现并修复的调度缺陷

| 缺陷 | 根因 | 修复 |
| --- | --- | --- |
| 一个 work 连续处理整组 identity，滚动后仍占用唯一 worker | work 只有 `cancel_event` 与整组 identity，中途无让出点 | 每交付一个 identity 后比较等待队列的**秩** `(phase, priority)`；存在更优 work 时释放 decoder、把自身放回队列尾部并让出执行槽，不交付失败、不取消订阅 |
| 滚动后只要还有一个重叠订阅，整个旧 work 继续运行 | 只有 `work.subscribers` 为空才 `cancel_event` | 逐 identity 检查“是否仍被本 work 的订阅者需要”；已撤销的 cell 不进 decoder，work 只解码仍可见部分 |
| 已取消格子仍可能继续解码 | 同上，取消只撤接受权 | 同上；恢复的 work 跳过 `work.decoded` 中已交付 identity，不重复工作 |
| 新视口临时图排在旧视口精修与无效解码之后 | 队列只按 P0/P1 排序，运行中的整组精修不被打断 | 秩的首分量是**阶段**：仍欠临时图的 work 先于任何精修 work；配合上面的让出点，新视口首图最多等一次已在飞的解码 |

确定性回归（`tests/media/test_timeline_filmstrip.py`）：
`test_revoked_cells_stop_decoding_after_an_overlapping_subscription_remains`、
`test_running_refinement_yields_to_a_new_viewports_preview`（断言解码顺序为旧视口 4 张临时图 → 在飞的一次
准确解码 → 新视口临时图 → 旧视口其余准确解码）、`test_prefetch_work_never_precedes_the_visible_viewport`。
三者在旧实现上失败、在新实现上通过。

### 12.2 相邻视口预取

`_TimelineRenderProjection` 的每个 filmstrip plan 现在给出可见窗口两侧各至多 6 个**同一 source 网格**的
`prefetch_cells`；Qt runtime 用 `PREFETCH`（P2）订阅解码，不投影给 leaf、不保存 `QImage`、不计入“铺满”，
视口变化即 `mark_stale`。像素只进入 owner 的 LRU，因此回到已加载区域是缓存命中（后台 revision 复核 +
立即交付），而不是重新解码。预取绝不与可见视口共用解码游程（分组键带 `prefetch` 后缀）。

### 12.3 后台线程上限与并发实测（2026-11-05 记录，2026-11-06 勘误）

`movix.media._decode_budget` 当时只提供 `max(1, min(4, cpu//3))` 的**单个后台 decoder 的 codec 线程上限**，
由物理 `FULL_SCAN`（`_pyav._probe_video`）与 Timeline/缩略图取样 decoder（`_frame_sampling.VideoSampleDecoder`）
各自应用。它**不是全局并发预算**：两个后台 decoder 仍然叠加，Preview 的 native session 也不受它约束。
真正的全局协调规则见 §13.3。

同机、同素材（`屏幕录制 2026-11-01 135759.mp4`，4K 30 fps，1.02 GB）、120 s 可见窗口 10 个 cell、
一次性冷进程内的三次对照（`tests/.tmp/perf-fix-20261105/measure_concurrent*.py`，工具临时脚本，未提交）：

| 场景 | 首图 | 可见集铺满 | 准确精修完成 | FULL_SCAN 墙钟 |
| --- | --- | --- | --- | --- |
| 空闲（无后台扫描） | 318 ms | 1283 ms | 20.7 s | — |
| 扫描 6 线程（改动前的上限） | 1496 ms | 3420 ms | 41.9 s | 66.9 s |
| 扫描 4 线程（选定上限） | 259 ms | 1354 ms | — | 59.8 s |
| 扫描 1 线程 | 517 ms | 2645 ms | 114 s | 159 s |

结论：干扰主要来自**解码线程竞争**而非磁盘；把单个后台 decoder 限制到 4 线程让并发首图回到 259 ms，
代价是完整校验约 +28% 墙钟；1 线程虽然首图更慢但把扫描拖到 159 s，不采用。

勘误：本表空闲行的 **首图 318 ms 当时并未达到 §6 的 ≤300 ms 目标**，本节与 §12 标题的“已交付”只表示
调度/预取实现完成，不表示宽视口首屏指标达成；可见集铺满 1283/1354 ms 同样没有达到 ≤1 s。两项指标在
§13.2 用同一素材复测（首图 153.6–159.4 ms、铺满 642.8–671.7 ms 空闲；786.4–902.8 ms 并发扫描）后
才达成，且仍受下文证据边界约束。

### 12.4 Preview 播放吞吐实测（含被否决的路线，2026-11-06 勘误）

当时的 `preview_playback` 阶段测量的是 `open_preview_video_session`——它只服务转场准入，**不是正式
Preview 播放路径**。正式 Workspace Preview 由 Rust `NativeVideoExecutor` 解码、共享 compositor 合成后
再交给 Qt；因此下表数字**低估**了真实 Preview 成本，不能作为 Preview 吞吐结论：

| 当时测量的边界 | 每帧 p50 | 折算 | 30 fps 预算 33.3 ms |
| --- | --- | --- | --- |
| 4K 3840×2088 30 fps（`open_preview_video_session`，非播放路径） | 50.2 ms（三次中位） / 59.5 ms（改动前） | 20 fps | 不满足 |
| 1280×720 25 fps（同一非播放路径） | 3.9 ms | 257 fps | 满足 |

该阶段已改为测量正式路径（`NativeVideoExecutor` + `movix.ui.qt.real_media._build_qt_frame` + 监视器缩放
绘制），并输出 executor 的分段计数器；真实播放数据与结论见 §13.1。

已交付的解码层改动仍然有效：native 解码 session 在 `avcodec_open2` 之前显式设置 bounded codec threading
（`thread_count = clamp(cores, 1, 8)`、`FF_THREAD_FRAME | FF_THREAD_SLICE`），并复用 RGB24 输出帧。

被否决的路线（有测量支撑，不要重复试验）：

- **硬件解码**：本机 PyAV `d3d11va` 对同一 4K 素材为 **41.3 ms/帧**，而同一 FFmpeg 软件解码为
  **24.1 ms/帧**（NV12 回读 + 转换开销大于解码收益）。因此本轮不引入第二个 backend、不增加硬件能力选择
  shadow owner；仅当目标素材是软件解码难以实时的 codec（如 10-bit HEVC/AV1）时才值得重开。
- **降低 Preview 分辨率**：本轮不采用【当时判断】。该产品画质决策随后由用户明确授权并交付，见
  [响应性计划 §预览分辨率分档与自动质量](../app/PREVIEW_RESPONSIVENESS_PLAN.md)：不是“解码后全局降采样”，
  而是**派生执行栅格**——`swscale` 直接输出该比例（YUV→RGB 与缩放一次完成）、画布显示光栅/中心与
  Clip `position`（画布像素）同比例投影、`blur radius`（源显示像素）同比例投影，因此 zoom/crop 后的
  归一化细节与效果强度不变；档位与自动策略见 [Effects Contract §7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。

### 12.5 未达标与下一步条件（2026-11-06 更新）

本节原结论已由 §13 取代：4K 30 fps 连续播放的剩余开销在 §13.1 逐段测量后被确认主要在原生合成器的
逐像素路径与跨语言 24 MB 拷贝，两步消除后本机 4K 画布 1:1 播放达到 **37.7 fps（p50 26.5 ms，p95
29.2–30.7 ms）**；并发完整校验下 Timeline 可见集铺满 **786.4–902.8 ms**，两项目标达成。仍未达成的
是 1080p 画布下的 4K 源重采样播放（p95 36.0 ms）与 §13.4 列出的剩余条件。

## 13. 播放数据传递与交互优先并发（2026-11-06 交付）

状态：**DELIVERED（实现 + 聚焦回归 + 同机真实素材测量）**。录制素材同 §12：
`C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`，3840×2088、30 fps、1.02 GB、H.264。
规范文本由 [Filmstrip §6](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) 与
[色彩契约 §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 拥有。

### 13.1 正式 Preview 逐段测量与冗余拷贝消除

测量对象是唯一正式路径：`NativeVideoExecutor`（decode → YUV→RGB24 → 共享 compositor）→
`movix.ui.qt.real_media._build_qt_frame`（payload 交接 + QImage）→ 监视器缩放绘制。
工具为 `tools/perf/media_interaction_baseline` 的 `preview_playback` 阶段（已改为驱动该路径），
分段数字取自 executor 的诊断计数器 `stage_decode/io/convert/pack/compose`。

冷/热定义：cold = 新进程 + 新建 executor 的第一帧（含容器打开与首次 seek，p50 214–228 ms）；
warm = 同进程其后 89 帧。3 个独立冷进程 × 90 帧，4K 画布 1:1，监视器视口 1280×720，`QGuiApplication`
offscreen，PyAV 17.1.0 / Python 3.13.14：

| 场景 | total p50 | total p95 | 折算 | 结论 |
| --- | --- | --- | --- | --- |
| 4K 画布 1:1，空闲（3 次） | 26.45 / 26.56 / 26.44 ms | 29.20 / 30.12 / 30.69 ms | 37.7–37.8 fps | 达成 33.3 ms 预算 |
| 4K 画布 1:1，并发 `FULL_SCAN`（3 次） | 27.60 / 27.03 / 26.77 ms | 30.58 / 29.32 / 29.74 ms | 36.2–37.4 fps | 达成，扫描不影响播放 |
| 4K 画布 1:1，33.3 ms 节拍 120 帧 | 27.17 ms（+扫描 27.46） | 29.87（+扫描 29.62） | 36.8 fps | 每帧都在 33.3 ms 内完成：节拍余量 p50 5.35 ms、p95 7.66 ms，除冷启动首帧（216–228 ms）外无迟到帧 |
| 1080p 画布，4K 源 1/2 缩放，空闲 | 29.87 ms | 36.00 ms | 33.5 fps | p95 未达 33.3 ms |
| 1080p 画布，同上，并发扫描 | 31.97 ms | 35.93 ms | 31.3 fps | p95 未达 33.3 ms |

4K 画布 1:1 的 warm 分段（每帧，executor 三次中位）：container I/O 0.13 ms、YUV→RGB24 3.42–3.45 ms、
RGB24 打包拷贝 3.42–3.51 ms、共享 compositor 2.37–2.49 ms、原生侧合计 18.0–18.3 ms；Qt 桥接
（payload 交接 + QImage 构建）4.25–4.30 ms；监视器缩放绘制 3.75–4.03 ms。原生侧约 8.8 ms 落在
`avcodec_send_packet`/队列等待上（帧线程化解码的等待发生在这里，不是 `avcodec_receive_frame`），
本轮的计数器不细分该边界。

改动前同一 harness（4K 画布 1:1）测得：原生侧 71.6 ms，其中 compositor **51.8 ms**；Qt 桥接 19.7 ms
（含一次多余的 payload 读取）+ 监视器绘制 4.4 ms。证据确认的冗余与消除：

| 冗余 | 证据 | 处理 |
| --- | --- | --- |
| 单层满画布 1:1 也走逐像素 f64 双线性路径 | compositor 51.8 ms/帧；同一采样在 scale=1、position=0、PAR=1、无旋转/镜像/crop 时每个画布像素中心精确落在自身像素、四个权重为 (1,0,0,0) | `compose_single_layer` 增加 `identity_single_layer` 快速路径：满足全部恒等条件时按行段 `copy_from_slice`，opacity≠1 时沿用同一 `clamp_round_half_up(source*opacity)` 公式。2.37–2.49 ms/帧 |
| `prepare_layer` 无条件 `layer.raster.clone()` + `mapped_payload.to_vec()`（每帧两次 24 MB 克隆） | 两处都在未启用 display transform/grade/LUT/effects 时仍是**整帧拷贝** | `PreparedLayer.payload: Cow<'_, [u8]>`：未变换时借用解码栅格，只有真正改变像素的阶段才拥有新缓冲 |
| Qt 侧 `bytes(delivery.payload)` 与 `QImage(...).copy()`：每帧两份 24 MB | 4K payload 的 Rust `bytes` getter 8.5–21.8 ms（随分配状态波动，且 `QImage.copy()` 另加 3.8 ms） | 新增 `NativeVideoDelivery.payload_array`：`PyByteArray::new` **仍把 Rust payload 复制一次**（4K 实测 3.9 ms），`QImage` 直接包装该 bytearray 并删除 `.copy()`。消除的是**随后的 QImage 拷贝**，不是 Rust→Python 的那一次复制 |

缓冲区生命周期/线程安全不变式：`payload_array` 由 `PyByteArray::new` 从 Rust `Delivery.payload` 复制
生成，**这一次 Rust→Python 复制仍然存在**（Rust 侧缓冲随后释放），因此每次交付得到的是独立的 Python
bytearray，既不与上一帧共享，也不会被后续交付覆写。`QImage` 只持有该缓冲的裸指针、不拥有所有权；
`QtAVPreviewFrame` 同时保存 `image` 与该 bytearray（`raster` 字段），所以缓冲寿命恰好覆盖所有仍可能读取
这张图像的地方（面板只保留最新一帧并立即转成 `QPixmap`）。Qt 桥接是唯一读取者且从不写入，bytearray 的
Python 可变性因此不构成产品语义。接受权仍由 generation/serial/`_qt_av_frame_matches_state` 决定，
迟到结果照旧丢弃。

### 13.2 Timeline 宽视口首屏与铺满（无扫描 / 并发扫描）

`tools/perf/media_interaction_baseline`（`--visible-seconds 120 --filmstrip-samples 10`，cell 中心
6/18/…/114 s，缩略图 96×54，新建 owner + 空 owner cache，OS 文件缓存未清空，每场景 3 次冷进程）：

| 场景 | 首图 | 可见集铺满 | 准确精修完成 | decoder opens |
| --- | --- | --- | --- | --- |
| 空闲 | 153.6 / 156.2 / 159.4 ms | 642.8 / 649.3 / 671.7 ms | 11.52 / 11.73 / 11.77 s | 1 |
| 并发真实 `FULL_SCAN` | 177.6 / 205.2 / 206.1 ms | 786.4 / 851.8 / 902.8 ms | 12.90 / 12.91 / 13.41 s | 1 |

两次都满足 ≤300 ms 首图与 ≤1 s 铺满；并发扫描相对空闲只增加约 24 % 铺满时间与约 11 % 精修时间。
临时图→准确图、逐 identity 撤销、执行槽让出、暖 decoder 与 LRU 复用语义未变。

### 13.3 交互优先的总并发协调（真正的全局规则）

§12.3 的每个 decoder 线程上限**不是**全局预算。本轮在同一既有 owner
（`movix.media._decode_budget`，现在是 `movix.media` 的公开协调面）中落实唯一的交互优先规则：

- `InteractiveDecodeLease`（`interactive_decode_priority(reason)`）表示“有一个交互解码正在进行”；
  它只是运行期状态，不进入 Project/history/dirty/revision/observation，也不写任何文档字段。
- `wait_for_background_decode_turn(max_wait=0.25 s)`：任何后台解码步骤在开始前调用；有交互租约时等
  到租约释放或上界到期再继续。上界保证长时间播放只降低后台速率、不会让完整校验永久停滞。
- 交互侧：正式 Preview 在 Qt 解码桥上按每个在飞 authoritative 请求持有一个租约（frame/error/
  finished/cancel/close 都会释放）；Timeline 可见（P0/P1）与预取（P2）work 每次解码步骤持租约，
  其中 P2 预取先申请后台回合再持租约。
- 2026-11-06 修正（4K 播放内存调查发现，详见 §16）：上述释放路径在“提交被最新的 latest-wins 请求
  取代、其 delivery 又被有界队列丢弃”时会漏掉一次释放，泄漏的租约让**每个**后台步骤都让位 0.25 s，
  同一文件的完整校验因此在暂停后仍要爬行约 2 分钟。同批修三处：执行器有界队列优先丢弃 frame
  delivery（全为终态时丢最早终态，最新 serial 的终态保留）；Qt 桥在提交新请求时释放更早 serial 的租约、
  并在提交/交付/取消时清除已过期句柄；每个租约带 5 s 有界陈旧窗口，过期后不再让位且从活动计数中移除
  （`expired_leases` 单列）。陈旧上界只结束后台让位，不替代请求完成、迟到拒绝与取消/关闭释放，
  细节见 §16.3/§16.9。
- 后台侧：物理 `FULL_SCAN`（`_pyav._probe_video`，每 15 帧一个门）、代表缩略图与 Timeline 预取都
  经过该门。Per-decoder 线程上限仍然保留，但它只约束“一个后台 decoder 能用多少线程”。
- 诊断：`decode_priority_snapshot()` 返回活动租约数、累计申请数、后台让位次数与累计让位秒数；
  仅用于测量，不是产品状态。

确定性回归：`tests/media/test_decode_budget.py`（租约/让位/上界/幂等/上下文释放）、
`tests/media/test_decode_priority_coordination.py`（可见 work 持租约、预取与 `FULL_SCAN` 让位、
真实扫描线程在租约期间不推进）、`tests/ui/test_qt_media_priority_semantic.py`（真实 Workspace
播放期间存在租约、暂停与关闭标签后归零、滚动离开再返回从 owner 缓存恢复）。

### 13.4 未达标与剩余瓶颈（测量确认）

- ~~1080p 画布下的 4K 源重采样播放未达成~~：§14 已用有像素级等价证明的轴对齐缩放路径收口
  （compose 12.0 → 5.8–6.2 ms，warm p99 ≤ 30.1 ms，超预算 ≤ 0.11 %）。
- **跨语言 24 MB 边界仍是每帧固定成本**（3.9–4.3 ms 拷贝 + 分配）：要进一步降低只能改成共享缓冲
  所有权协议（谁拥有、何时可覆写、迟到消费者如何处理），属跨语言契约变更，需单独决定。
- **约 8.8 ms 原生侧未细分开销**位于 `avcodec_send_packet`/队列等待，当前计数器不区分它与 seek；
  若要让 10-bit HEVC/AV1 或更高帧率素材也实时，需先补这一层的分段测量。
- 代理媒体与硬件解码维持 §12.4 的否决结论：本素材软件解码可实时，不引入第二产品路径。
- 依旧未覆盖：物理窗口/DPI/RHI/严格 present、物理声音、FilmCraft 同机对照、磁盘级缩略图缓存
  （按用户判断后置，不解决首屏铺满与播放吞吐）。
- 预览栅格分档（`完整 / 1/2 / 1/4 / 自动`）交付后的档位对照测量由
  `tools/perf/preview_quality_baseline/main.py` 产出，证据与结论记录在
  [响应性计划](../app/PREVIEW_RESPONSIVENESS_PLAN.md)，不在本节重复维护数字。

## 14. 1080p 工程播放收口：轴对齐缩放与精确对半内核（2026-11-06 交付）

状态：**DELIVERED（实现 + 像素等价回归 + 同机 6×30 s 真实素材测量）**。素材同 §13：
`C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`，3840×2088、30 fps、1.02 GB、H.264；
工程画布 **1920×1080**，Clip `scale = 1/2`（等比缩放填入 1080p 画布，即用户常用设置）。
规范文本由 [Effects / Compositing Contract §6.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有。

### 14.1 现有依赖评估（先说结论：不能复用）

共享 compositor 的取样由 Contract 固定：每画布像素中心逆映射到连续源栅格坐标、四个固定 tap、
透明边界不钳制、coverage 归一化、`alpha = coverage · opacity`、仅最后一次性 `round_half_up`。
项目唯一可用的缩放依赖是 FFmpeg/libswscale（经 `ffmpeg-next`, 现有 decode 颜色转换已在用）。
同机、同一 3840×2088 合成栅格、同一 1920×1080 目标逐字节比较：

| 实现 | 与 Contract 取样的差异 | 同条件耗时（含 Python 入口开销） |
| --- | --- | --- |
| libswscale（PyAV `VideoFrame.reformat`，bilinear） | **6 183 264 / 6 220 800 字节不同（99.4%），max |Δ| = 223** | 25.1 ms |
| 共享 compositor（本契约实现） | 参考实现本身 | 15.9 ms |

即 libswscale 既不是同一组像素（边缘钳制、定点系数、内部 YUV 往返），也不更快，因此本轮**不引入**
第二套缩放实现，也没有新增依赖。证据脚本：`tests/.tmp/perf-close-20261105/evaluate_scaling_dependency.py`。

### 14.2 实现（三处，均不改变像素）

| 改动 | 等价性论证 | 效果（3840×2088 → 1920×1080） |
| --- | --- | --- |
| 轴对齐可分离循环：逐列预计算 `(x0, fx, 1-fx)`、逐行预计算 `fy`，每行只读取一次上下两条源行段；`coverage` 恰为 `1.0` 时省去 `sum / coverage`（IEEE-754 中除以精确 1.0 是恒等） | 权重表达式、累加顺序、`alpha = coverage · opacity`、唯一一次 `clamp(floor(v + 1/2))` 与规范公式逐字相同；除法只在除数为精确 1.0 时省去 | 12.0 → 10.0 ms |
| 行段 worker 上限由固定 4 提高到 `min(可用 CPU 数, 8)`（`MAX_ROW_WORKERS`）；输出 < 768 KiB 或行数 < 64 仍在调用线程串行 | 行段互不重叠、组内/层间顺序不变、每次调用返回前 join 全部 worker，因此只改变同一帧内的工作划分 | 10.0 → 6.9–7.4 ms（实测 1/4/8 worker = 21.1/6.9/6.1 ms） |
| 精确对半相位内核：`fx = fy = 0.5`（二分下采样）时四个权重都恰为 `0.25`，改用整数四分之一和 `q = a00 + a01 + a10 + a11`（≤ 1020）再 `× 0.25` | 0.25 是精确二进制小数，`0.25·v` 与任意中间和都是 ≤ 1020 的 0.25 倍数、在 f64 中精确可表示，因此与规范求和逐位相同；`coverage = ((0.25+0.25)+0.25)+0.25 = 1.0` 精确成立，取整与 opacity 处理不变 | 6.9–7.4 → **5.8–6.2 ms** |

通用路径（任意角度、任意 `scale`/`PAR`、亚像素相位、Clip 镜像、effect 生成的 RGBA、边缘不钳制、
转场组、混合模式）一律保留原实现；二分内核只在 `fx`/`fy` **恰好**为 `0.5` 时启用。
合计 compositor 单帧成本 **12.0 → 5.8–6.2 ms（约 2×）**，帧像素逐字节不变。

### 14.3 像素等价回归

`native/movix_native/src/compositor.rs` 新增（参考实现直接调用未改动的通用取样 `sample_prepared`）：

- `axis_aligned_scale_matches_the_reference_sampler`：源尺寸 1×1/3×2/4×4/5×3/7×5/8×6 × 画布
  1×1/3×2/7×5/16×9/17×11/31×17 × 缩放 1/2、1/3、2/3、3/7、1、5/4、17/13、2 × 六组亚像素位置
  （含负值与越界放置）× 四组源像素比 × 四组不透明度 × Clip 镜像开关，共 **1 万组以上**逐字节对照
  （其中 > 2000 组走新的不透明轴对齐循环，其余覆盖边缘/越界 tap 与零权重规则）；
- `axis_aligned_scale_matches_the_reference_with_effects`：effect 生成的 RGBA 直通 alpha 路径；
- `uniform_half_scale_is_the_exact_quarter_sum`：2×2 → 1×1 的二分相位必须输出精确四分之一和
  （`(10+40+70+100)/4 = 55` 等），亚像素偏移后回到通用路径且仍与参考实现一致；
- `axis_aligned_opaque_loop_is_not_the_identity_copy` 与
  `single_layer_identity_gate_rejects_every_non_identity_mapping`：快速路径退出条件。

对照样例（证明测试有效）：把 `coverage == 1.0` 的判据故意改成 `coverage != 0.0` 后，
`axis_aligned_scale_matches_the_reference_sampler` 立即失败
（`source 3x2, canvas 3x2, scale 5/4, position -1/4, aspect 2/1, opacity 1/1, mirror true`）。
`cargo test` **230 passed**。

### 14.4 同机测量（1920×1080 工程，3 个独立进程 × 30 s）

协议：每个进程新建 executor，按 30 fps 节拍（33.3333 ms）连续 900 帧（30 s）；cold = 该进程第一帧
（含容器打开与首次 seek），warm = 其后 899 帧；`QGuiApplication` offscreen，监视器视口 1280×720；
`compose` 取自 executor 的分段计数器。绝对路径见文末证据边界。

| 场景 | cold 首帧 | warm p50 | warm p95 | warm p99 | 超预算帧 | 超预算比例 | 最长连续超预算 | 折算 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 空闲 #1 | 223.0 ms | 26.67 ms | 29.12 ms | 30.05 ms | 0 / 899 | 0 % | 0 | 37.5 fps |
| 空闲 #2 | 220.0 ms | 26.59 ms | 28.92 ms | 29.71 ms | 0 / 899 | 0 % | 0 | 37.6 fps |
| 空闲 #3 | 221.1 ms | 26.53 ms | 28.55 ms | 29.43 ms | 0 / 899 | 0 % | 0 | 37.7 fps |
| 并发真实 `FULL_SCAN` #1 | 222.6 ms | 26.59 ms | 28.56 ms | 29.58 ms | 0 / 899 | 0 % | 0 | 37.6 fps |
| 并发真实 `FULL_SCAN` #2 | 224.3 ms | 26.84 ms | 28.83 ms | 29.75 ms | 0 / 899 | 0 % | 0 | 37.3 fps |
| 并发真实 `FULL_SCAN` #3 | 220.9 ms | 26.63 ms | 28.68 ms | 29.39 ms | 1 / 899 | 0.11 % | 1 | 37.5 fps |

同批 4K 画布 1:1 回归（30 s）：cold 221.6 ms，warm p50 28.76 / p95 31.51 / p99 32.40 ms，
超预算 0/899，compose 2.50 ms，34.8 fps。1080p 每帧分段：compose **5.82–6.22 ms**（改动前 11.99–12.06）。

### 14.5 Timeline 指标未被影响（同批复测）

| 场景 | 首图 | 可见集铺满 | 准确精修完成 | decoder opens |
| --- | --- | --- | --- | --- |
| 空闲（3 次） | 158.1 ms（150.8–163.4） | 661.2 ms（653.7–684.8） | 11.59–11.85 s | 1 |
| 并发真实 `FULL_SCAN`（3 次） | 216.5 ms（183.4–219.2） | 878.5 ms（809.9–878.6） | 12.85–13.00 s | 1 |

两项仍在目标内（≤300 ms / ≤1 s），临时图→准确图、逐格撤销、让出与缓存复用语义未变。

### 14.6 重复性与剩余边界

- 本机尾部对**机器状态敏感**：同一构建在先前一轮（后台仍有 `cargo build`/pytest 残留时）实测到
  1080p p95 32.2–33.9 ms、超预算 0.1–7 %。本轮表格是在机器安静、同一构建、连续 6 个 30 s 进程下取得的
  结果；另有一次"零合成"探针（compose 0.28 ms）给出 p95 26.66 / p99 28.15 / 超预算 0.7 %，说明剩余
  尾部来自解码管线与系统调度抖动，而不是合成器。
- 因此结论是：**在 1920×1080 工程、本机安静状态下，正式 Preview 路径的 30 fps 预算已满足**
  （warm p99 ≤ 30.05 ms、超预算 ≤ 0.11 %、无连续掉帧），但这不是对任意后台负载的硬保证。
- 仍未改变：跨语言 24 MB 边界仍有一次 Rust→Python 复制（§13.1）、原生侧约 8–10 ms 落在
  `avcodec_send_packet`/队列等待且未再细分、合成器仍是标量 f64（本轮未做 SIMD；若未来需要在更弱
  机器或更高帧率上留余量，这是下一个可测的杠杆）。
- 不引入代理媒体、硬件解码、GPU 路线或第二解码 owner；磁盘缩略图缓存仍按用户判断后置。
- 物理窗口 present/DPI/RHI、物理声音、FilmCraft 同机对照仍为 `DEFERRED`；本文所有毫秒数来自
  offscreen `QGuiApplication` + 真实解码/合成路径，不是物理呈现验收。

## 15. Timeline 缩略图连续交互（2026-11-06 交付）

状态：**DELIVERED（缺陷定位 + 实现 + 确定性回归 + 同机真实素材测量）**。规范文本由
[Filmstrip §3/§4.2/§6/§7/§9](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) 拥有；本节只保留实测瓶颈、
优化前后对照、剩余边界与证据来源。

### 15.1 真实瓶颈（测量确认，不是首屏解码耗时）

同机素材与前几节相同（`屏幕录制 2026-11-01 135759.mp4`，3840×2088、30 fps、1.02 GB），正式
`_TimelineRenderProjectionOwner` + `_TimelineQuickAdapter`（真 QML leaf，offscreen）+ 真实
`_WorkspaceTimelineResourceRuntime` + 真实 `TimelineFilmstripOwner`；视口 900×360、80 px cell、
`horizontal_scale = 1/25`（可见约 41 s，10 格，每格约 4 s）。测量脚本是本任务临时文件
`tests/.tmp/timeline-continuous-20261106/measure_continuous.py`（不入库、非契约证据）。

用户反馈「单次视口 1 s 内铺满但连续滚动仍卡」的真实原因是**四个调度/复用缺陷**，首屏解码成本
只在冷启动时占主导：

| 缺陷 | 证据（优化前） | 影响 |
| --- | --- | --- |
| 预取格转为可见格后交付被永久拒绝 | `scroll_forward` 可见格覆盖率从 1.0 单调降到 0.1；可见请求已换成 `VISIBLE/progressive`，但 owner 上的订阅仍是 `PREFETCH/非渐进`，`request != delivery.request` 使每次交付被丢弃，token 又因「已有订阅」不再重订阅 | 连续滚动越滚越空，且空掉的格子在该次可见期间**永不恢复** |
| 「合并」实为 debounce | 30 次输入只发生 5 次 plan；每次变化都用新 token 重排 48 ms 计时器，间隔接近窗口的变化流使 plan 永不执行 | 新区域从不规划，滚动期间空白 |
| 无临时图，缩放清空整条 | `zoom_in/zoom_out` 覆盖率 0.0（整屏 pending 直到准确解码完成）；每次缩放都换网格，`sample_key` 全变，carry-over 全部失效 | 缩放期间一片空白，缩放体验远差于滚动 |
| 预取无方向/无闸门，且可占住可见格 | 预取对称 ±6 格，非渐进 work 在可见格附着后仍保持后台秩（`wait_for_background_decode_turn` 0.25 s 等待） | 反向滚动仍在解码无用侧；可见格排在后台秩之后 |
| 无磁盘缓存 | 重开或返回已加载区域必须重新解码；冷 10 格准确完成 3.9–4.2 s | 跨会话/跨标签重复成本 |

### 15.2 实现（同批修既有机制，不新增调度器）

1. **订阅请求对账**：`_reconcile_filmstrip` 对「当前仍有该 token 的订阅，但订阅携带的 request 与
   期望 request 不同」的 token 先 `mark_stale` 再重订阅；owner 在把订阅者附着到在飞 work 时
   `_promote_work_locked` 提升该 work 的 `(phase, priority)`：新订阅者要求渐进阶段时开启未完成
   的临时图阶段，不再是最低优先级时退出预取语义（不再等待后台回合）。这与既有逐格撤销、让出、
   迟到拒绝语义叠加，不新增 work 身份或 cache 键。
2. **视口规划改为节流（leading + trailing）**：距上次规划 ≥48 ms 的变化立即规划（避免缩放换网格
   时画出「整屏 pending」的中间帧），窗口内的后续变化只更新「待规划」，由唯一一个可取消计时器在
   窗口末尾规划**当时最新**的 accepted viewport。窗口内最多一次全量重规划，且连续变化流不会饥饿。
3. **同 source group 的临时图复用**：请求携带 `nearby_source_tolerance`（该计划的精确 source 步长）。
   - runtime 在 plan/reconcile 同一轮内**同步**为仍无图片的可见格借用最近已接受图片（当前 plan 的
     已接受格 + 有界「最近显示」缓存，默认 96 项 / 24 MiB Qt 像素），记录 `NEIGHBOUR_PREVIEW`
     等级与 `origin` token；准确结果到达后原位替换并清除等级/来源；临时图绝不覆盖已 exact 的格子。
   - owner 在自己的 preview 阶段也做同一复用（供非 Qt 消费者与排队期间使用），并为借用的格子跳过
     关键帧解码，把解码容量留给真正缺图的格子。
   - 距离上限是 `max(目标网格步长, 来源样本所属计划的网格步长)`：一张图最多覆盖它自己计划格的宽度，
     因此缩放时旧网格的图可以临时铺满更细的网格，但绝不会把一张远处图片无限铺满整条胶片带。
     不同素材、旧 `media_revision`、不兼容 display/颜色解释或不同派生尺寸一律不合格。
4. **方向性、被闸门约束的预取**：runtime 按相邻两次 accepted viewport 的位移与耗时估算每秒跨过的
   格数，只订阅领先侧 2–6 格、落后侧 0 格（静止时两侧各 2 格，缩放时不预取）；反向滚动在下一个
   plan 即替换该子集。**只要可见集仍有未完成样本，就不订阅预取**，因此预取永不与可见需求、精修或
   Preview 争抢解码容量。
5. **有界磁盘派生缓存**：`<app-data>/Movix/filmstrip`，键 = `sha256(repr(identity))`，文件含 magic、
   栅格尺寸、payload SHA-256 与真实 PTS；原子 `os.replace` 发布；默认 256 MiB 预算 + mtime 淘汰；
   读/写/revision 复核只在 owner worker 线程；损坏/缺失/超预算一律按 miss 重抽；只缓存 `ACCURATE`，
   临时图永不入盘。产品入口 `movix.ui.qt.application` 注入该目录，普通 `Workspace()`（测试/工具）
   默认关闭，测试可显式传 `_timeline_filmstrip_cache_directory`。
6. **GUI 线程成本**：`_filmstrip_identity` 按 `(projection, generation, accepted media)` 记忆化，
   交付触发的重规划不再对每格重跑 Core 映射；owner LRU 与 runtime「最近显示」都有显式字节/条目预算，
   可见集 QImage 与 provider 纹理只随当前 plan 存留。

### 15.3 优化前后对照（同一输入序列）

序列：冷填充 → 前向滚动 30 次（每次 1 格 ≈ 50 ms 节拍）→ 反向滚动 30 次 → 连续放大 16 次 →
连续缩小 16 次 → 返回已加载区域。指标：**用户可见覆盖率**（leaf 上 `preview|ready` 的可见格比例，
与真实绘制同源）、输入到铺满/精确完成的时间、plan 次数、输入延迟、decoder 打开次数。

| 阶段 | 指标 | 优化前 | 优化后（空闲） | 优化后（并发真实 `FULL_SCAN`） |
| --- | --- | --- | --- | --- |
| 冷填充（10 格） | 首图 | 10.1 ms | 15.5 ms | 18.8 ms |
| | 全部准确 | 3.92 s | 4.56 s | 4.38 s |
| 前向滚动 | 平均覆盖率 | **0.153** | **1.000** | **1.000** |
| | 覆盖率 < 50 % 的采样比例 | 83 % | 0 % | 0 % |
| | 最后一次输入到铺满 | 541 ms | **0 ms**（plan 内同步借用） | 0 ms |
| | 最后一次输入到全部准确 | 13.56 s | 14.70 s | 14.41 s |
| | 每 30 次输入的计划次数 | 5 | 33 | 33 |
| 反向滚动 | 平均覆盖率 | 0.155 | 1.000 | 1.000 |
| 连续放大 | 平均覆盖率 | **0.000** | **0.798** | 0.800 |
| | 最后一次输入到铺满 | 414 ms | 132 ms | 159 ms |
| 连续缩小 | 平均覆盖率 | 0.000 | 1.000 | 1.000 |
| 返回已加载区域 | 覆盖率 / 额外 decoder | 1.000 / 0 | 1.000 / 0 | 1.000 / 0 |
| 输入延迟 | 中位 / p95（滚动） | 4.9 / 21.4 ms | 11.3 / 27.1 ms | 12.2 / 33.3 ms |
| 整个序列 | decoder 打开次数 | 1 | 9 | 17 |

读法（不夸大）：

- 覆盖率提升来自「订阅对账 + 节流 + 同步借用」，不是把一张远处图片铺满：借用的来源必须同 source
  group 且距离不超过它自己计划格的宽度，`origin` 与等级逐 token 记录，准确结果到达后原位替换。
- 滚动期间每次输入的主线程成本上升（中位 4.9 → 11.3 ms，p95 21.4 → 27.1 ms），原因是**优化前
  几乎不规划**（5/33），省下的规划成本正好是滚动期一片空白的原因；现在每个 48 ms 窗口最多一次
  全量规划（摊销约 5.5 ms/次，其中 QML envelope 应用约 3 ms）。屏幕上的空白比例从 83 % 降到 0 %，
  这是本轮用主线程预算换来的用户可见结果。
- `decoder 打开次数` 从 1 增加到 9–17 是**撤销语义**的结果：被 revoke 的 work 在帧选择中途取消时
  关闭 decoder（避免继承不完整的解码游程，保持 `§5` 的准确选帧不变量），下一个 work 重新打开容器。
  它不改变白名单内的并发（仍只有一个 worker、一个在飞 decoder），也不是持续增长的泄漏：
  序列结束后 `active_works=0`、`waiting_works=0`、owner LRU 460 KB / 30 项。
- 并发真实 `FULL_SCAN`（38.6 s 墙钟）对覆盖率与首图没有可见影响，滚动铺满仍是 0 ms。

### 15.4 磁盘缓存证据（同机、同目录、新进程）

先用同一序列填充缓存（30 项 / 463 800 B），再用**新进程、空内存 LRU** 重跑同一序列：

| 指标 | 空磁盘缓存 | 磁盘命中 |
| --- | --- | --- |
| 冷填充 10 格全部准确 | 4.56 s / 1 次 decoder 打开 | **0.112 s / 0 次 decoder 打开** |
| 冷填充首图 | 15.5 ms | 11.8 ms（含文件读取与 revision 复核） |
| 前向滚动后全部准确 | 14.70 s | **0.096 s** |
| 磁盘命中 / 写入 / 失败 | — | 30 / 0 / 0 |
| 目录占用 | — | 30 项 / 463 800 B |

即缓存命中场景不重新解码、不触发 observation、不触发 `FULL_SCAN`；删除或损坏目录只回落为一次
重新解码（见 Filmstrip §9 失效矩阵与 `tests/media/test_timeline_filmstrip.py`）。

### 15.5 确定性回归（新增）

- `tests/ui/test_qt_timeline_filmstrip.py`：
  `test_scrolling_into_a_prefetched_cell_fills_it`（预取格转可见后必须真正补齐，且每个可见 token
  仍只有一个与当前请求逐值相等的订阅）、`test_zoom_borrows_neighbour_pictures_then_replaces_them`
  （缩放借用最近图片 → 等级/来源逐 token 记录 → 精修原位替换）、
  `test_viewport_plan_throttle_is_not_a_debounce`（间隔小于窗口的连续变化流中至少规划一次）。
- `tests/ui/test_qt_timeline_resource_runtime.py::test_viewport_plan_coalesces_to_one_settled_replan`
  更新为节流语义：前沿立即规划、窗口内不重复、窗口末尾按最新视口规划一次、revoke 使待规划失效。
- `tests/media/test_timeline_filmstrip.py`：邻居复用的质量等级/来源身份/时间距离上限/同 source group
  约束；磁盘缓存命中（0 decoder 打开、字节与真实 PTS 逐值一致）、损坏文件按 miss 重抽、字节预算
  淘汰、目录删除后可重建。

### 15.6 未完成项与证据边界

- 本轮所有数字来自 offscreen `QGuiApplication` + 真实解码/投影/QML 模型与纹理路径，**不是**物理窗口
  present、DPI、RHI、真实鼠标手感或严格性能证据；正式 `movix` 可见窗口人工复验仍 `DEFERRED`。
- 连续缩放的覆盖率（0.80）仍低于滚动（1.00）：新网格比「最近显示」缓存更细时，边缘格必须等一次
  关键帧解码；这是 `§3` 距离上限的直接后果，不通过放大容忍距离或复用链条来伪造。
- 精修尾部（10 格 4K 准确解码约 14 s）仍由长 GOP seek 决定，本轮只保证它不再阻塞交互、有进展、
  有完成边界；把准确精修改为后台批处理或降低准确采样密度属于新的质量决策，未在本轮改变。
- 关闭仍然会关闭在飞 work 与暖 decoder；磁盘缓存的**跨进程写锁/预热扫描**未做（`os.replace` 已保证
  不会读到半成品，最坏情况是同一键被重复写入一次）。
- 磁盘缓存在普通 `Workspace()`（测试、工具、`examples`）默认关闭，只有正式入口注入用户目录，
  因此测试不会把派生图片写进用户目录。

## 16. 4K 播放内存调查与修复（2026-11-06 交付）

状态：**DELIVERED（复现 + 指标口径 + 账本 + 四处修复 + 确定性回归 + 前后同口径测量）**。
用户报告的「正式 Movix 播放同一 4K 素材约占 5 GB、剪映不到 2 GB」在本机以同一素材复现，并在同一
测量工具与同一指标下收口到约 1.0 GB 峰值。规范文本由
[Probe §4.4](MEDIA_PROBE_IMPORT_V0_1.md#44-display-transform)、
[Filmstrip §6](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)与 `movix.media._decode_budget` 拥有；本节保留
瓶颈、账本、前后对照与证据边界。

### 16.1 现象、负载与指标口径

- 素材：`屏幕录制 2026-11-01 135759.mp4`，3840×2088、yuv420p、30 fps、7228 帧、241 s、1.02 GB。
- 负载：正式 `WorkspaceWindow`（offscreen），窗口 1920×1080，工程画布 1920×1080（源 `scale = 0.5`），
  单 Media 轨单 Clip，`FULL_SCAN_PENDING` 工程由产品自己跑后台完整校验；播放、暂停、Preview 播放头
  seek、Timeline 缩放/水平滚动、标签关闭、重复开关全部走真实控件（`WorkspaceDriver`/
  `PreviewDriver`/`TimelineDriver`）。
- 测量工具：`tools/perf/preview_memory_ledger/`（本轮新增，仅诊断、不被 `src/` 引用、不进默认 pytest）。
  每个阶段同时报告三个**不可相加**的 Windows 指标：
  - Working Set（`psutil.memory_info().rss`）；
  - Private Working Set（`memory_full_info().uss`，`QueryWorkingSetEx` 私有常驻页）；
  - Private Bytes / commit（`memory_info().private`，`PrivateUsage`）。
  另采样线程数、子进程、`--gpu` 时单列 PDH `GPU Process Memory`（专用/共享），并拒绝把 GPU 内存并入
  进程内存。阶段曲线统计峰值、steady（末 5 个采样均值）与线性斜率（MB/min）。
- 复现结论：**用户观察到的 ~5 GB 真实存在，不是度量口径错误**；优化前同口径峰值为
  5.64–8.67 GB（Private Working Set），并随「播放 + 后台校验」叠加继续上涨。

### 16.2 根因（四处，均为测量确认）

| # | 根因 | 证据 | 性质 |
| --- | --- | --- | --- |
| 1 | `_pyav._probe_video` 逐帧通过 **`Frame.side_data` 属性**读取 FFmpeg `DISPLAYMATRIX`：该属性把 `SideDataContainer` 缓存到 frame 上，容器又持有该 frame，形成只能由循环 GC 回收的引用环 | 单文件 `FULL_SCAN` 组件峰值 4K 源 **+5586 MB**；同期 live PyAV `VideoFrame` 约 400 个 × 12 MiB；50 帧序列读取后存活 51 个 frame；GC 不运行即不回落 | 真正的泄漏（无界驻留，随扫描时长增长） |
| 2 | 交互解码租约在「提交被最新请求取代、其 delivery 又被执行器有界队列（`MAX_DELIVERIES = 8`）丢弃」时漏释放；泄漏租约让**每个**后台解码步骤让位 0.25 s | 播放 ~30 s 后 `interactive_leases` 累计到 10；暂停后仍为 6；同一文件 `FULL_SCAN` 从 29 s 变成 143 s，暂停后还要再等 123 s | 真正的泄漏（后台校验永久减速，解码器长驻） |
| 3 | 暖 filmstrip decoder 只按**数量**（默认 2）设上限，不按字节、也不跟随标签生命周期；4K 单个暖 decoder 约 170 MB | 关闭标签后 `idle_decoders` 仍为 1–2；关闭后 steady 3408 MB（优化前）；重复开关逐轮叠加 | 有界但过大的缓存 + 生命周期错误 |
| 4 | `MediaError` 是 frozen dataclass 异常，拒绝 `__traceback__`；任何在 `with`（contextlib 重抛）中的媒体失败会被替换成 `FrozenInstanceError` | `with cm(): raise _media_error(...)` → `FrozenInstanceError` | 失败路径契约缺陷（会让 typed 错误丢失编码与原因） |

不可归因/不算缺陷的部分：FFmpeg 线程帧与参考帧池、`swscale` 上下文、Qt 光栅后备存储与 allocator
保留不回落——它们是有界工作集或 OS 驻留，不因关闭标签立即归还，**不作为泄漏证据**。

### 16.3 修复（四处，均为既有 owner 内的最小改动）

1. **`_pyav` display matrix 仍逐帧读取，只换访问路径**：直接把 PyAV 的视图类构造出来
   （`av.sidedata.sidedata.SideDataContainer(frame)`），绕开 `Frame.side_data` 在 frame 上的缓存，
   视图与 frame 因此随循环迭代按引用计数释放。逐帧原始 matrix 证据、逐帧冲突拒绝、不支持变换拒绝
   （translation/shear/perspective/非正交）与「后续帧才出现 matrix」语义全部保留，**不通过修改
   Contract 放宽检测**；没有周期性 `gc.collect`，也没有关闭后台校验。实测：4K/241 s 完整校验峰值
   5586 MB → **167 MB**（仅 decoder 工作集），50 帧序列读取后存活 frame 从 51 降到 2，扫描墙钟
   22.5 s → 21.2 s。回归按帧覆盖「后续才出现 matrix / 同 rotation 换 matrix / 镜像变化 / 后续
   translation·shear」并额外做存活 frame 计数（不使用 RSS 阈值）。
2. **租约守恒**三处同批：
   - `native/movix_native/src/executor.rs`：有界 delivery 队列满时**优先丢弃 frame delivery**；当队列
     全是终态时丢**最早**终态，因此最新 serial 的终态仍在队列。这是有界而非无损：被淘汰的旧终态对应
     的桥接句柄由下面两条上界兜底（旧 serial 在提交期即被 supersede 释放，残留句柄随陈旧上界清除）。
     另修 `cancel(generation)`：先释放句柄再判断 executor 是否存在，取消语义不再依赖 executor 已创建；
   - `movix.ui.qt.real_media`：提交新 authoritative 请求时释放更早 serial 的租约（执行器 latest-wins，
     旧 serial 永不成为显示帧）；请求身份与租约同界淘汰；新增 `_prune_expired_leases()` 在提交、
     交付与取消时清除已过期句柄；
   - `movix.media._decode_budget`：每个租约带取得时间，超过 `MAX_INTERACTIVE_LEASE_SECONDS`（5 s）
     未释放即过期——**只结束后台让位与活动计数**（`expired_leases` 单列），不取消请求、不释放解码器；
     资源侧闭环由「提交期 supersede + 身份/句柄有界淘汰 + 取消/关闭释放」提供。生产帧需求刷新间隔为
     数十毫秒，因此真实交互不受影响；本轮真实播放中出现过 2 次过期（稳定不增长），说明该兜底确有使用。
3. **暖 decoder 跟随观察范围**：owner 记录每个保留 decoder 最近的 `MediaObservationScope` 集合，
   新增 `close_tab(tab_id)`（以及既有 `close_scope`）在标签关闭时释放；被取消/失效的 work 不再回填
   暖池。Workspace 的 Timeline 资源运行时在 `close()` 调用 `close_tab`。
4. **`MediaError` 保留异常协议**：域字段仍 frozen，但允许解释器写 `__traceback__`/`__cause__`/
   `__context__`/`__suppress_context__`/`__notes__`，typed 媒体失败不再被 `FrozenInstanceError` 替换。

native 侧改动通过 `python tools/native/build_native.py --release --bundle-runtime` 重建，`cargo test`
（`executor` 79 passed，含「满队列优先丢 frame」与「全终态时最新 serial 终态保留」两个新用例）通过；`_native.pyd` 是 git-ignored 本地产物。

### 16.4 优化前后对照（同工具、同命令、同指标）

命令（两侧完全相同，最终代码态重测）：
`python tools/perf/preview_memory_ledger/main.py --media <4K 素材> --canvas 1920x1080 --play-seconds 10 --steady-windows 1 --seek-rounds 1 --idle-seconds 4 --cycles 1 --scan-timeout 90 --no-components`。
单位 MB，`PWS` = Private Working Set；括号内为 steady。

| 阶段 | 优化前 peak (steady) | 优化后 peak (steady) | peak 变化 |
| --- | --- | --- | --- |
| 1 空工程 | 129.9 (129.0) | 129.9 (128.9) | 0.0 |
| 2 已导入未播放 | 3729.0 (3358.3) | 821.6 (817.1) | **−2907（−78 %）** |
| 3 `FULL_SCAN` 运行中播放 | 3858.3 (3805.2) | 986.5 (923.1) | **−2872（−74 %）** |
| 4 连续播放 | 5654.6 (5636.4) | 1115.6 (927.7) | **−4539（−80 %）** |
| 5 seek + 滚动 + 缩放 | 5688.3 (5597.0) | 966.9 (728.5) | **−4721（−83 %）** |
| 6 暂停后有界观察 | 5620.4 (5613.8) | 780.3 (737.3) | **−4840（−86 %）** |
| 7 关闭标签 | 5627.3 (2032.0) | 740.2 (190.8) | **−4887 / steady −1841** |
| 8 同进程重开播放关闭（第 1 轮） | 7586.1 (2501.8) | 604.7 (199.9) | **−6981（−92 %）** |
| 进程峰值 PWS / PB | 7586.1 / 7637.5 | 1115.6 / 1175.2 | −6471 / −6462 |

优化后 3 轮重开（最终代码态，`--play-seconds 20 --idle-seconds 6 --cycles 3 --gpu`）：

| 阶段 | peak PWS | steady PWS | peak PB |
| --- | --- | --- | --- |
| 空工程基线 | 98.6 | 97.7 | 113.7 |
| 4 连续播放 | 1159.4 | 765.7 | 1221.0 |
| 7 关闭标签 | 634.4 | 141.8 | 685.1 |
| 8 第 1 / 2 / 3 轮 | 563.2 / 555.7 / 560.6 | 152.0 / 154.1 / 163.2 | 613.8 / 616.0 / 635.4 |
| 进程峰值 | PWS 1159.4 / PB 1221.0 / WS 1230.1，线程 74 | | |

逐轮 steady 152.0→154.1→163.2 MB（4 分钟内 +11 MB，与前一轮同样落在单轮噪声内）说明**不逐轮累积该
标签资源**；关闭后 `idle_decoders` 为 0、`interactive_leases` 为 0、`pyav_frames` 为 0–1。基线绝对值
在两次运行间有约 ±30 MB 差异（PWS 受 OS trim/页复用影响），因此逐轮差值而非绝对基线才是结论依据。
同一素材改用 3840×2088 画布（最终代码态）时峰值为 PWS 1228.4 / PB 1293.3、关闭标签后 steady 157.5、
重开一轮后 185.9——画布尺寸只改变合成帧的瞬时字节，不改变结论。

进程退出复用观察（`--gpu` 那轮）：worker 结束时线程 16、PWS 225.0；父进程观察 `process_alive=False`、
`child_residue=[]`（唯一子进程是 `typeperf` GPU 计数查询，随父进程结束）。退出后 OS 回收**不算**
生命周期证据，生命周期证据是关闭标签与逐轮重开数据。

### 16.5 内存账本（优化后，4K 源 / 1080p 画布）

各层用同一 `WS/PWS/PB` 口径、各自在独立子进程中测量（`--no-components` 关闭时可跳过），**分项不相加**：

| 层 | owner | 实测（进程 delta） | 说明 |
| --- | --- | --- | --- |
| Python + Qt 空工程基线 | — | 130.0 PWS / 116.0 PB | 应用与 Qt 静态成本 |
| 一个生产 Preview 解码会话（4K 源，60 帧） | `movix._native` `VideoSourceSession` + `NativeVideoExecutor` | peak 353.7 / steady 349.0 PWS | 含 8 线程 codec 线程帧/参考帧池、复用 RGB24 输出帧、cursor/lookahead 与 `last_result`；**未改变**（有效工作集） |
| 一次后台 `FULL_SCAN` 解码（4 线程，逐帧读 matrix） | `movix.media._pyav` | 优化前 5586.3 → **优化后 166.6** PWS | 流式消费、逐帧 matrix 证据；修复后只剩 decoder 工作集 |
| 一个暖 filmstrip decoder（4K） | `TimelineFilmstripOwner` | 172.7 PWS | 只随 Timeline 采样存在，标签关闭即释放 |
| filmstrip 像素 LRU | 同上 | ≤64 MiB 预算，实测 0.2 MB（≤16 项） | 预算与条目双限 |
| 已接受 Preview 帧 + 有界 delivery/投机帧 | Qt 桥 + 执行器 | 1–3 帧 × 6.2 MB（1080p 画布）/ 24 MB（4K 画布） | `MAX_DELIVERIES = 8`、投机槽 ≤2 |
| Qt 光栅/pixmap、QML、allocator 保留 | Qt | 60–120 MB（差额） | 无法从 Python 对象账本精确归因 |

合计与实测一致：130 + 353（Preview 会话）+ 167（扫描）+ 173（暖 decoder）+ 约 60 ≈ 883 MB，与
扫描期 steady 923–940 MB 的量级吻合；旧记录的「6 分钟稳态 846 MB」已撤回（那是暂停态读数，见
§16.6 更正）。未归因部分仍显式保留为 Qt/allocator 差额，不用 tracemalloc 冒充 native 分解。

### 16.6 内存稳定性校准（2026-11-06 更正：暂停态旧证据与有效播放窗口）

状态：**旧「6 分钟连续播放平台期」结论撤回**。原记录
`tests/.tmp/preview-memory-ledger/artifacts/after-steady-3x120s` 不能作为播放期内存证据：

- 命令用了 `--play-seconds 120`，而该工程 Clip 只有 60 s；
- 前一个阶段（`3_full_scan_playing`）已把播放推进到 EOS：transport 为 `ended`、position 60 s；
- 旧的 `_steady_playback_phase` 只调用一次 `play()` 后就等待三个窗口，从未检查 transport；三个窗口
  结束时都是 `requested_playing=false`、`playback_status=paused`、position `160171/5000000 s ≈
  0.032 s`。

因此旧表里的 steady 846.0/845.7/845.7 MB 只是**暂停态**读数，既不构成「连续播放」，也不构成
「平台期」；§16.5 的「6 分钟稳态 846 MB」与 `docs/PROJECT_CONTEXT.md` 的同一结论一并撤回。旧 JSON
保留为暂停态证据。另一个测量缺陷同批修正：Preview 的播放/暂停是同一个 toggle 按钮，旧 `play()`/
`pause()` 不检查当前 intent，会在已暂停时发出暂停、在播放中发出播放，后续窗口可能停在错误状态。

修正后的工具行为：

1. 通过真实控件 pause → seek 到确定位置 → 等待该位置被接受的帧 → click Play；只有
   `requested_playing`、位置推进和**新的已接受帧**同时成立才开始采样。
2. 窗口期间每 10 ms 采样 transport、position、frame、status 与 error；意外暂停、错误、EOS、
   > 5 s 无位置/帧进展、推进低于 0.25× wall、少于 2 帧均使窗口无效并让本次运行失败，不再输出
   「平台期」。
3. 窗口长度必须能放进 Clip（`window + 2 s ≤ Clip`），否则直接报配置错误。
4. 一次 pass 是真正不间断的播放；只有「剩余工程时间 < 窗口长度 + 2 s」时才 pause → seek 0 →
   等待首帧 → play，重播边界单列（重播前位置、剩余时间、耗时）。报告只称 **repeated playback**，
   不冒充一次不间断的 6 分钟播放。

更正后实测（同机、4K 源、1920×1080 画布，12 个窗口 × 20 s，
`--interval 0.5 --no-components --seek-rounds 1 --cycles 0`，报告
`tests/.tmp/preview-memory-ledger/artifacts/steady-repeated-4min.json`）：

| 窗口 | peak PWS | steady PWS | PB 斜率 | 推进 | 有效帧 | 暂停 | 重播耗时 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 898.4 | 877.1 | +195.3 MB/min | 11.40 s | 36 | 0.0 s | 0.000 s |
| 2 | 943.0 | 854.3 | −178.6 | 12.75 s | 48 | 0.0 s | 0.000 s |
| 3 | 893.7 | 844.8 | +11.3 | 13.64 s | 66 | 0.0 s | 0.000 s |
| 4 | 887.5 | 858.6 | +54.1 | 12.97 s | 57 | 0.0 s | 1.365 s |
| 5 | 887.4 | 840.5 | −1.6 | 14.48 s | 84 | 0.0 s | 0.000 s |
| 6 | 894.9 | 819.2 | +18.0 | 12.82 s | 58 | 0.0 s | 0.000 s |
| 7 | 892.3 | 855.4 | +23.7 | 13.68 s | 69 | 0.0 s | 0.812 s |
| 8 | 897.6 | 848.2 | −10.0 | 12.99 s | 74 | 0.0 s | 0.000 s |
| 9 | 895.3 | 862.0 | −44.7 | 13.85 s | 61 | 0.0 s | 0.000 s |
| 10 | 893.5 | 813.2 | −175.4 | 11.43 s | 57 | 0.0 s | 0.880 s |
| 11 | 879.5 | 859.9 | +46.5 | 13.63 s | 77 | 0.0 s | 0.000 s |
| 12 | 879.8 | 829.5 | −36.0 | 12.46 s | 67 | 0.0 s | 0.000 s |

合计：240.1 s wall、程序推进 156.1 s（0.65× wall，见下）、754 个有效帧、窗口内暂停 0 s、3 次显式
重播共 3.057 s、启动 1.691 s。逐窗口 owner 计数保持有界：live PyAV 帧 4–5、已接受帧 0–2、
Preview 会话累计 2→5（并发仍受 `MAX_SESSIONS=2` 限制）、预取槽 1、接受缓冲 0–1、filmstrip 缓存
0.2 MB/16 项、暖 decoder 2、活动租约 0–1、filmstrip 队列 0。

读法：

- 这 12 个窗口都通过了修正后的有效性门：窗口内播放意图始终为 playing（状态只在 `playing` 与短暂
  `buffering` 之间切换）、位置推进、持续有新接受帧、无错误/EOS/暂停，窗口内暂停时间为 0。它们可以称作**重复播放**证据：3 次显式
  重播分别发生在进度 38.9 s、40.9 s、41.1 s 处（剩余 21.1/19.1/18.9 s，均小于窗口 + 2 s 余量），
  重播耗时 1.365/0.812/0.880 s 单列，不计入播放窗口。
- 240 s 窗口内没有单调增长：steady PWS 813.2–877.1 MB，首窗 877.1、末窗 829.5；整个阶段
  （含重播）PWS 斜率 −2.6 MB/min。单个 20 s 窗口的 PB 斜率在 ±195 MB/min 的 allocator 噪声内，
  不足以单独证明「平台期」；能成立的结论是**本段重复播放没有出现随窗口累积的增长**，owner 计数
  也保持有界。
- 旧的 846 MB「6 分钟平台期」不再成立；本轮**不**声称 6 分钟或小时级平台期。一次更长的 6 分钟复测
  在本机外部高负载（非 Movix 进程约 6 核持续占用）下出现过 5.1 s 真实无进展窗口，工具按预期将其
  判为无效并中止，因此没有把该次运行当作证据（日志保留在
  `tests/.tmp/preview-memory-ledger/artifacts/steady-attempt-6min-invalid.log`）。
- 同一外部负载使本次播放只推进到 0.65× wall（4K 解码被 CPU 抢占、出现 rebuffer）。报告如实记录
  该速率与实际帧交付，不把它当成 realtime；内存证据仍来自真实解码/合成/投影路径，但不是 1.0× 播放
  负载，也不外推为物理窗口/GPU 证据。
- seek 次数无关的旧观察仍然有效（同一轮 `--seek-rounds 2` 后 owner 计数不变），但不再与「6 分钟
  连续播放」绑定；`sessions_opened` 仍只是累计计数器，并发受 `MAX_SESSIONS=2` 限制。

### 16.7 持续播放、重复开关与性能代价（同机、同命令两侧对比）

内存修复是否付了性能代价用既有 `tools/perf/media_interaction_baseline`（同一命令、同一素材、两侧各一次）复核：

| 指标 | 优化前（HEAD） | 优化后（最终代码态） |
| --- | --- | --- |
| `full_verification` 单次墙钟（逐帧读 matrix） | 23.25 s | **21.54 s** |
| filmstrip P0 单格冷启 | 156.7 ms | 157.5 ms |
| filmstrip 可见集冷启 | 696.9 ms | 747.0 ms |
| 滚动取消并补齐 | 1264.5 ms | 1239.6 ms |
| filmstrip 暖复用 | 5.47 ms | 5.59 ms |
| 渐进首图 / 铺满 / 全部准确 | 147.1 / 638.1 / 1513.2 ms | 152.3 / 667.5 / 1496.3 ms |
| 暖 decoder 打开次数（滚动序列） | 1 | 1 |
| Preview 帧 p50 / 持续 fps（4K 源 1:1，viewport 1280×720） | 24.7 ms / 40.5 | 27.7 ms / 36.1 |

读法：filmstrip 各项差异均在单轮噪声内（两侧各 1 次，暖 decoder 打开次数未增加），完整校验反而更快
（不再保留 5.6 GB 已解码帧，逐帧 matrix 读取的总成本在一个 4K 完整校验里可忽略）。Preview 的 p50/fps 差异出现在本轮**未改动**的合成/传帧路径上，属单轮
噪声量级（§14 已记录同机 6 进程 p50 26.5–26.8 的分布），不作为性能结论。

租约修复的直接效果（同机，20 s 播放后暂停再等 `FULL_SCAN_READY`）：

| 观测 | 只做租约上界 | 本轮最终 |
| --- | --- | --- |
| 暂停后 `interactive_leases` | 6 | **0** |
| 从打开到 `FULL_SCAN_READY` | 143.4 s | **35.6 s** |
| 暂停后到 `FULL_SCAN_READY` | 122.9 s | **15.0 s** |

### 16.8 确定性回归（新增，均为可断言而非 RSS 阈值）

- `tests/media/test_pyav_display_matrix_bounded.py`：**逐帧 matrix 语义**——后续帧才出现 matrix（仍成为
  权威）、rotation 相同但 matrix 变化、镜像变化、后续 translation/shear 不支持 matrix、首帧即不支持
  时保留 typed 拒绝、全扫描一致 matrix 被接受、无 matrix 流不被误读；以及**有界读取**——真实 PyAV frame
  的视图不写回 frame 缓存（`gc.get_referents` 无 `SideDataContainer`）、真实逐帧读取得到同一 90° 变换、
  50 帧序列读取后存活 frame ≤ 8（旧属性路径实测 51，本用例会失败）。
- `tests/media/test_decode_priority_coordination.py`：未释放的租约在 5 s 上界后**只**停止让位与活动计数
  （`expired_leases` 递增），不改写请求本身。
- `tests/ui/test_qt_preview_decode_lease_bound.py`：租约映射与请求映射同界；被淘汰请求的 delivery 仍
  释放租约；新请求提交时释放更早 serial 的租约；**超过陈旧上界的在飞请求仍被正常接受**（帧信号照常
  发出、句柄随后释放）；过期句柄在下次活动时被清除；`cancel` 释放全部句柄且迟到帧不会复活它。
- `tests/media/test_timeline_filmstrip.py`：`close_scope`/`close_tab` 只释放对应标签的暖 decoder、
  被取消的 work 不回填暖池。
- `tests/media/test_probe_models.py`：`MediaError` 在 `with` 内抛出后仍是 typed `MediaError`。
- `tests/tools/test_preview_memory_ledger_playback.py`：测量工具的纯证据边界——暂停启动、窗口内意外
  暂停、提前 EOS、错误、位置/帧长期无进展、推进不足、少于两帧、窗口跨过 Clip 均被判无效；
  `plan_playback` 拒绝超出 Clip 的窗口，`needs_replay` 只在剩余工程时间不足时请求显式重播。
- native：`cargo test --lib executor` 新增两例——「满队列优先丢弃 frame delivery」与「全终态时丢最早
  终态、最新 serial 的终态仍在队列」（有界而非无损，闭环由桥接侧 supersede/上界/取消兜底）。

### 16.9 未完成项与证据边界

- 全部数字来自 offscreen `WorkspaceWindow` + 真实解码/合成/投影路径：**不是**物理窗口 present、
  DPI、RHI、真实 GPU 占用或物理声音证据。`--gpu` 在本机未查到该 PID 的 PDH `GPU Process Memory`
  实例，因此 GPU 专用/共享内存仍记为**未测量**（offscreen 光栅路径不消费 GPU），正式 D3D/CUDA
  后端另论。
- 剪映对照未做：没有同一进程范围、同一指标、同一负载的剪映测量，因此「2 GB」只能作为参考量级，
  不是已接受门槛。本轮以同负载约 0.85–1.2 GB 峰值收口，不声称与剪映等价。
- **陈旧上界不是资源释放**：`MAX_INTERACTIVE_LEASE_SECONDS` 只结束「后台让位」与活动租约计数；请求
  完成、迟到拒绝、身份/句柄有界淘汰、取消与关闭释放各自有自己的 owner 与用例。真实播放中出现过
  2 次过期（计数稳定、不增长），说明 native 有界队列在极端拥塞下确实会淘汰旧终态，兜底路径因此有
  实际使用记录。
- Preview 单会话的有效工作集（约 353 MB，含 8 线程 codec 池）本轮**未压缩**：4K 源在 8 线程下才
  达到可用吞吐（§12.4 记录 4K30 native decode 约 20 fps），降低线程数会直接牺牲播放帧率。继续压缩
  它需要共享缓冲/零拷贝或降分辨率代理媒体，属独立路线（ADR-0009 方向），本轮不改。
- 更正后的播放证据是 §16.6 的 **12 个有效窗口 × 20 s 重复播放**（240 s wall、3 次显式重播、
  推进 156 s），只覆盖「同一素材、无用户交互、本机外部高负载」；旧「6 分钟连续播放平台期」已撤回。
  更长时间的会话（小时级）、1.0× 实时负载下的 6 分钟复测、反复切换工程/素材组合、以及物理窗口下的
  GPU 驻留仍未测量，不能由本轮数据外推。
- 观察到一个与本轮无关的既有瞬态：完整校验提交后 Preview 会短暂进入 `media_observation_pending`
  并自行恢复（工具已改为等待控件可用，而不是点击禁用控件）；本轮未改该路径，也未把它算作内存缺陷。
- 未归因差额（Qt 光栅/pixmap/QML/allocator 保留 60–120 MB）保持显式：不用周期性 `gc.collect`、
  Working Set 强裁剪或关闭后台功能掩盖。关闭标签后 Private Bytes 不立刻回到基线属正常驻留，
  判定依据是活动对象（`pyav_frames`/`accepted_frames`/`idle_decoders`/租约）与后续复用，而非 RSS 回落。
- 测量工具与命令：`tools/perf/preview_memory_ledger/`（README 内有阶段定义、指标口径、逐窗口稳定性
  与前后对照命令），报告落在 `tests/.tmp/preview-memory-ledger/`，属可丢弃任务数据；不进入默认 pytest。

## 17. 导出准入不再前置 FULL_SCAN（2026-11-07 交付）

本节记录“导出不为准入把整段源素材完整解码一遍”的选择、实现与证据。语义 owner 是
[Media Probe / Import §9.7a](MEDIA_PROBE_IMPORT_V0_1.md#97a-导出证据规则2026-11-07-交付)（证据等级与消费者矩阵）、
[Export Coordination §4.1](../export/EXPORT_COORDINATION_V0_1.md)（准入与冻结）与
[Export Backend §6.1](../export/EXPORT_BACKEND_V0_1.md)（消费区间验证）。

### 17.1 测量定位的浪费

同机 4K 基线（§10.4/§11.2）显示 `FULL_SCAN` 约 50 s、quick index 约 0.31 s。导出 Check/Start 之前的
准入批次对非 READY Asset 请求 `CadenceProbeMode.FULL_SCAN`，因此用户每按一次 Check 或 Start，都要先把
整段素材解码一遍才能获得“准入资格”，而这批 cadence 事实导出根本不用：唯一 backend 一直按“首
presentation time + 精确 source time”用真实 PTS 取帧，plan 里的 `frame_rate`/`frame_rate_mode` 对
provisional 源本来就是 `None`/`unknown`。

### 17.2 选择（唯一规则）

- 新增闭合策略 `ProvisionalMediaPolicy.CONSUMED_RANGE_PTS`，只允许 `ConsumerKind.EXPORT` 声明；
  `ON_DEMAND_PTS` 仍只属于 Preview，精确转场 handle 仍用 `REQUIRE_FULL_SCAN`。
- 导出观察批次固定 `CadenceProbeMode.NONE`（provisional 与 READY 都是），只取 quick index；READY 的
  Asset 不再为准入重扫整段。
- `compare_media_revision_signatures` 只在观察侧没有 cadence 证据时跳过 cadence 字段比较，其余物理
  事实仍逐值比较；`_validate_source_facts` 对同一情形不再报 `source_declaration_*`。
- `FULL_SCAN_FAILED` 按持久 token 分流：不可读/不可打开/无依赖/binding 不符与无法分类 → 阻塞；
  只缺全片 cadence 证据（`observation_changed`、`cadence_evidence_incomplete`、
  `validation_incompatible_with_edits`）→ 放行，并保留持久失败与 Retry 投影。
- 未证明 cadence 的源在 plan 保留精确 source time 且 `source_frame=None`；已证明 cadence 的源保持
  nearest-frame 贴合。两条共用同一 backend 与同一 preflight，没有第二路线、fallback 或兼容字段。
- 消费区间内生新的 typed 失败：`export_source_eof_early`（需求超出可证明源结尾）与
  `export_source_attribute_changed`（区间内帧几何/像素格式/颜色信号变化）。可证明结尾只认严格正的
  帧时长与已批准声明 duration；PyAV 未提供帧时的默认 `duration=0` 与缺失同义，绝不当作零长度区间。

### 17.3 未取消的部分

- 导入后的后台自动完整校验（`movix.app.media_validation` + `FULL_SCAN` work）不变；本批只取消它对
  Export 准入的前置性质。
- 转场创建/粘贴的 handle admission 门禁不变；Preview 的 `ON_DEMAND_PTS` 与 `Verifying media` 不变。
- 音频仍是 bounded window 解码（窗口 ±preroll），未使用区间不会被完整解码；不足量返回既有的
  `media_resample_output_short`。

### 17.4 证据

`tests/export/test_pending_media_export.py`（真实 PyAV：quick 观察 → 导出准入 → 真实成片像素；
VFR 合法保持；截断素材的 `export_source_eof_early` + 无目标/无 temp；未使用区间损坏不阻止可消费区间；
provisional A/V；区间内属性变化；Core 仍拒绝 provisional 变速）、
`tests/preflight/test_media_validation_gate.py`（策略配对与 failure token 分流矩阵）、
`tests/media/test_expected_media_observation.py`（quick 观察不构成 cadence 变化）、
`tests/ui/test_qt_workspace_export_runtime.py`（导出运行时不请求 FULL_SCAN、Retry、FAILED 分流）、
`tests/ui/test_qt_export_pending_media_semantic.py`（正式 Workspace 面板 Check/Start/完成，后台
`FULL_SCAN` 被拒绝时导出仍成功）。

未覆盖：本次未测量正式 4K 素材的 Check→Start 实际节省时间（只以 quick 0.31 s vs FULL_SCAN 50 s 的既有
基线说明量级），物理窗口/DPI/严格性能证据仍 `DEFERRED`；区间内损坏覆盖几何/像素格式/颜色信号与
解码失败，单帧级像素级损坏的启发式检测不在范围。

## 18. 4K Preview / Seek / Timeline 缩略图交互优化（2026-11-08 交付）

目标是把 4K 长 GOP 素材的交互拉回剪辑软件的观感：导入后立即可以放入 Timeline、Preview 不等待
`FULL_SCAN`、拖动只处理最新目标、交互期间后台扫描让位、Timeline 先出临时图再原位精修、回到已加载
区域直接命中缓存、代理与各项缓存都不改 Project/history/dirty/revision/Export。

### 18.1 交互期间暂停后台解码（唯一暂停闸门）

`movix.media._decode_budget` 新增进程级、可嵌套、可释放的 `BackgroundDecodePause`
（`background_decode_pause(reason)`，`BackgroundDecodePause.nested()`/`release()`，诊断
`background_decode_is_paused()`、`background_decode_pause_depth()`、`decode_priority_snapshot()` 中的
`background_pauses`/`pauses_acquired`/`pause_deferrals`）。它与既有 `InteractiveDecodeLease` 是两个
不同机制：租约只把后台解码压后一个有界窗口（0.25 s），暂停则在交互期间完全不让后台推进下一次物理
解码。

- 暂停期间 `FULL_SCAN` 停在当前帧的闸门处不再解码；Timeline 预取（P2）与 Media Panel 代表缩略图同样
  让位；可见 Timeline 格子与 Program Preview 本身 `respect_pause=False`，用户正在看的内容永不被暂停
  卡住。
- 闸门从不关闭、取消或回绕 decoder，也不取消任何观察任务；释放后同一 decoder 从原位置继续。
- 闸门等待始终同时检查调用方的 `cancel_event`，正在取消的 worker 不会阻塞在闸门上（`_probe_video`
  每帧检查暂停状态，并在等待返回后立即 `_check_cancelled`）。
- 暂停是可嵌套的引用计数：多标签同时交互时，只有最后一个释放才恢复后台工作。
- Preview 的一侧由 `_WorkspacePreviewRuntime` 持有两个 token（scrub、playback），在 scrub
  start/update/release、播放状态观察、失焦暂停、`close` 与 teardown 处同步；关闭标签必然释放。
- Media Panel 显式 `Recheck` 仍是唯一重验入口；`FULL_SCAN` 仍保留给精确转场 handle 等声明完整证据的
  消费者，只是不再阻塞普通 Preview。

### 18.2 最新 seek 优先（沿用既有合并，窗口收口到 50 ms）

既有 `_WorkspacePreviewRuntime` 的 scrub 合并已满足「只保留最新 target、旧请求按 generation/serial
丢弃、释放提交精确最终 target、不新增第二个 decoder owner」，本轮不重写：合并窗口从 32 ms 收口到
`_SCRUB_COALESCE_FLUSH_MS = 50`（要求区间 50–80 ms），并补齐方向反复变化与窗口边界的回归。
释放路径仍是「未提交的最终 target 立即精确提交」，尚无固定 `sleep`。

### 18.3 按源媒体的 GOP 帧缓存

`movix.media.preview_video` 新增 `PreviewFrameCache`（公共类型 `PreviewFrameCacheKey`、
`PreviewFrameCacheStats`、`DEFAULT_PREVIEW_FRAME_CACHE_BYTES`、`DEFAULT_PREVIEW_FRAMES_PER_SOURCE`、
`PREVIEW_DECODER_IMPLEMENTATION_VERSION`）：

- 键包含 source identity、media revision、stream binding、presentation PTS、raster scale 与 decoder
  implementation version；任一不同即为不同画面，没有「近似命中」。
- 每次命中都重新校验 revision；`declare_source` 的 revision 变化立即丢弃该源全部帧。
- 旧 generation 的解码结果不得覆盖当前 demand（`store` 拒绝更旧 generation 并计数），命中发放的是
  该精确 PTS 的原始帧，不改变精确 PTS 语义。
- 单源上限 `DEFAULT_PREVIEW_FRAMES_PER_SOURCE = 64`，全局字节预算
  `DEFAULT_PREVIEW_FRAME_CACHE_BYTES = 256 MiB`，超限按全局 LRU 淘汰；关闭标签/owner 即释放。
- 生产 consumer：`movix.app._transition_admission.TransitionHandleOwner` 的可取消 handle 校验复用同一
  缓存（绑定 `TransitionMediaRevision` 的 signature+baseline），重复确认转场不再重复长 GOP 解码。
- 主 Program Preview 的逐层解码仍由唯一 Rust `NativeVideoExecutor` 拥有；本缓存不新建第二 Preview
  路线，命中/未命中计数可从 `PreviewFrameCache.stats()` 读取。2026-11-08 补充：主 Program Preview 的
  GOP 帧缓存已归 Rust executor（`GopFrameCache`，键含 source identity、decode source kind、media
  revision、stream binding、exact source sample time、raster scale、decoder implementation version 与
  颜色策略；单源 64 帧 / 全局 256 MiB / LRU / executor 关闭即清空），Python 缓存只保留精确转场 handle
  这一 consumer，不构成第二解码路线。

### 18.4 代理媒体（运行时 owner + Preview 解码源接入，2026-11-08 更新）

`movix.media.proxy` 是唯一运行时代理 owner（`ProxyMediaOwner`/`ProxySpec`/`ProxyBinding`/
`ProxyRecord`/`ProxyState`/`ProxyGenerationPlan`/`ProxyMediaFacts`/`ProxyMetadata`/
`ProxyEquivalence`/`generate_proxy_media`/`publish_proxy_metadata`/`read_proxy_metadata`）：

- 触发不再是单一像素门槛（原 `PROXY_TRIGGER_MIN_PIXELS = 3840×2160` 已删除；真实的 3840×2088 录屏
  因此被漏判）：是否生成由 `movix.media.proxy_policy` 的可解释预判与会话策略决定，生成什么规格由
  `plan_proxy_spec` 的**有界输出框**（默认 1280×720，保持显示比例/PAR/旋转、不放大小素材）决定；
  首版 H.264、GOP ≤ 15、`PROXY_GENERATOR_VERSION = 2` 变更即失效。当前三态模式、预判、真实播放
  反馈与关闭语义见 [§19](#19-通用代理触发策略2026-11-08-交付)。
- 生成顺序固定：临时 payload → close/flush → **重新 probe 代理文件（完整 cadence）** → 临时 metadata →
  校验 metadata 与 probe 结果并与原始事实等价 → `os.replace` payload → `os.replace` metadata →
  调用方才置 READY。任一失败删除临时文件、抛 typed `ProxyGenerationError` 并保留原始媒体路径。
- metadata 记录原始 identity/revision、generator version、spec、presentation 起点与映射位移、duration、
  cadence mode、declared frame rate、frame count、display transform、PAR、primaries/transfer/matrix/range、
  coded raster、proxy raster、文件 size、metadata checksum 与 payload checksum。
- 等价性：coded raster、bitrate、codec、GOP 结构与一个编辑帧以内的尾部 frame count 可以不同；
  presentation 起点（可 rebase 到资产原点）、duration、PTS 单调性、time base、display transform、PAR、
  颜色解释与可消费时间范围必须一致（`compare_proxy_facts`）。
- 绑定原始 media revision + spec + generator version；原始变化 `invalidate()` 立即删除该源代理。
- 目录有显式字节配额（默认 8 GiB）与 LRU 淘汰；删除目录只损失重新生成。
- `src/movix/media/proxy.py` 没有任何 Project 依赖：代理路径、状态与参数不进入
  Project/history/dirty/revision/recovery。

**本轮新增：预览真正改用代理。** 唯一运行时裁决者是 `movix.app.RuntimeDecodeSourceResolver`
（typed `RuntimeDecodeBinding`、`DecodeSourceKind`、`DecodeSourceDecision`、
`DecodeFallbackReason`），它只读 Project、fresh observation 与 proxy owner，输出 ORIGINAL 或 PROXY。
代理只有同时满足 revision 匹配、metadata 完整、payload checksum 正确、代理 probe 成功且事实等价、
所需时间范围覆盖、generator/spec 受支持时才成为解码源；否则返回 ORIGINAL 并带 typed fallback 原因
（不阻塞 Preview、不写 Project、不伪装成 READY）。Preview demand 经
`encode_native_video_layer`/`encode_native_video_demand` 携带 `decode_source_kind` 进入 native
`SourceIdentity`，因此代理/原始在 session 复用、speculative promotion 与帧缓存中永久隔离。

生成由 `movix.app.ProxyGenerationScheduler` 调度（单飞、默认 1 并行、可取消、随标签关闭回收，
状态投影 `queued`/`generating`/`ready`/`failed`/`stale`/`cancelled`/`not_proxied`）。生成期间 Preview 与
Timeline 继续用原始媒体；完成后 `epoch` 变化触发同一 demand 重新提交并平滑切到代理，不闪黑。

**Timeline filmstrip 的代理接入已于 2026-11-08 补齐**（见 §18.10 与
[Filmstrip §13.3](TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)）：filmstrip owner 通过
`TimelineFilmstripDecodeSourcePort`/`TimelineFilmstripDecodeSourceAdapter` 消费同一个 resolver，
每个 work 在 worker 线程解析一次 binding 并在 work 内固定；派生像素键为
`TimelineFilmstripCacheKey(identity, decode_source)`，原始与代理永不共享缓存条目；代理不可用/生成中/失败/
过期/事实不兼容/文件被删或替换/解码失败一律回退原始并记录 typed reason。

### 18.5 Timeline 与 Preview / FULL_SCAN 解耦

Filmstrip owner 已有可见窗口优先、预取让位、临时图（`KEYFRAME_PREVIEW`/`NEIGHBOUR_PREVIEW` 携带
origin identity 与真实 PTS，identity 自带 revision 与 `implementation_revision`）、准确图原位替换与
有界磁盘缓存（revision+generator key、原子写、摘要校验、字节配额、LRU）。本轮补强的是**交互让位
规则**与回归：P2 预取在暂停期间真正停住（并在释放后继续），可见格子即使有暂停或卡住的 Preview 租约
也照常交付，已加载区域重新订阅零 decoder 打开。

### 18.6 硬件解码与软件回退（结论：继续软件）

`movix.media.preview_capability` 新增 `PreviewSourceDecodeFacts`/`PreviewDecodeMeasurement`/
`PreviewDecodeCapability`/`select_preview_decode_backend`/`probe_preview_decode_capability`/
`preview_decode_diagnostics`：唯一 Preview decoder owner 的能力选择结果是可诊断的 typed 事实，不新建
第二解码路径，也不会因为硬解初始化失败而阻塞 Preview（失败一律回退同一 owner 的软件能力）。

- 策略：仅有实测证据的平台（Windows）才可能选硬解；codec 不在 h264/hevc/av1、10-bit 或 HDR、
  未测量、或实测加速比低于 `MIN_HARDWARE_SPEEDUP = 1.10` 全部保持软件。
- 同机 4K H.264 实测（本轮 `tools/perf/preview_4k_interaction`，含 Preview 必需的 RGB24 读回）：
  软件中位 5.75 ms/帧，`d3d11va` 中位 5.95 ms/帧（speedup 0.966），因此保持软件；更早的真实摄像机
  4K 素材基线同样是硬解 41 ms 对软件 24 ms。逐帧 GPU→CPU 回读使「加速」反而更慢，故不引入硬解后端。
- `probe_preview_decode_capability` 只做诊断（枚举 PyAV/FFmpeg 可见的 hw devices），不打开 decoder；
  Export 仍走原有完整质量路径，与本档位无关。

### 18.7 同机 4K 实测（12 s 4K30 长 GOP 合成素材，Windows）

| 指标 | 值 |
| --- | --- |
| 快速索引导入（`CadenceProbeMode.NONE`） | 203 ms（之后可立即放入 Timeline，不等待 FULL_SCAN） |
| 首次 Preview 首帧 | 79 ms |
| 顺序 Preview 解码 | 中位 34.3 ms / p95 37.0 ms（含 RGB24 转换） |
| 冷 scrub 精确 seek（长 GOP） | 中位 225 ms / p95 266 ms |
| 回到已解码区域（GOP cache 命中） | 中位 0.02 ms；本轮 24 次采样命中率 0.833（预算 256 MiB 只装下 10 张全分辨率 4K 帧，逐源 64 帧上限先被字节预算约束） |
| 交互暂停期间的 FULL_SCAN | 1 s 内未完成、`pause_deferrals=1`，释放后继续并于 2.04 s 完成 |
| Timeline 首图 / 10 格铺满 | 154 ms / 1103 ms |
| 代理生成（12 s 4K→720p，GOP 15） | 4.24 s；生成后同一目标首帧 20 ms、顺序 0.86 ms/帧 |
| Preview 进程峰值工作集（30 帧解码循环） | 703 MB |
| 软解 vs 硬解 | 5.75 ms vs 5.95 ms（含读回，speedup 0.966）；保持软件 |

测量脚本：`tools/perf/preview_4k_interaction/main.py`，结果写入 `tests/.tmp/<task-id>/report.json`，
不进入默认 pytest，也不是物理 present/DPI/RHI 证据。

### 18.8 验证

`tests/media/test_background_decode_pause.py`（停住/恢复/嵌套引用计数/取消不阻塞/取消不释放他人 token/
FULL_SCAN 不推进/取消不被闸门挂住）、`tests/media/test_preview_frame_cache.py`（命中/键差异/revision
失效/旧 generation 不覆盖/字节与单源上限/关闭释放/真实 native 命中零 decoder/同 GOP 一次打开/跨 GOP
精确 PTS）、`tests/media/test_proxy_media.py`（触发/revision 与 spec 绑定/typed 状态/元数据与截断检测/
invalidate 隔离/配额 LRU/真实编码与取消）、`tests/media/test_preview_decode_capability.py`（选择矩阵与
诊断）、`tests/media/test_timeline_filmstrip.py`（可见格不被暂停/预取让位/卡住租约下仍交付/零 decoder
回访）、`tests/ui/test_qt_preview_background_pause_semantic.py`（播放与 scrub 持暂停、双标签引用计数、
关标签必然释放、Project/history/dirty/revision 不变）、
`tests/ui/test_qt_preview_scrub_coalescing_semantic.py`（窗口 50–80 ms、方向反复变化只提交最新目标）。

Timeline 代理接入（2026-11-08 补测）：`tests/media/test_timeline_filmstrip_proxy.py`（原始/代理缓存隔离、
provenance、代理临时图仍是临时图、邻近图不跨来源、不可读/被替换代理回退原始仍交付、磁盘 key 隔离、
两条路径的已加载区域回访零 decoder）、`tests/ui/test_qt_timeline_filmstrip_proxy_semantic.py`（真实 Workspace
的代理解码、生成中仍出图、payload 消失回退、代理 ready 后新视口用代理、关标签释放 work/暖 decoder，
Project/history/dirty/revision 不变）；adapter 侧的 PROXY/回退/revision/range 矩阵见
`tests/app/test_runtime_decode_source.py`。

代理接入与本轮扩写（2026-11-08）：`tests/media/test_proxy_media.py`（facts、metadata 原子发布与损坏检测、
等价性拒绝、截断、配额、真实编码与取消、facts 不兼容时零发布）、
`tests/app/test_runtime_decode_source.py`（代理选择与每类 fallback、revision 变化即 STALE、epoch 语义、
无 Project/Qt 依赖）、`tests/app/test_proxy_generation.py`（排队/生成中/READY/失败/取消/stale、单飞、
并行上限、resolver 联动）、`tests/ui/test_qt_preview_proxy_source.py`（layer 解编码源、代理不可用时回退、
GOP cache 命中逐字节一致、source kind/revision/raster scale 隔离、关闭释放）、
`tests/ui/test_qt_media_panel_proxy_status.py`（暂停与四个代理状态文案）、
`tests/export/test_export_original_source_with_proxy.py`（Export 始终原始路径、代理模块零引用）；
原生 `cargo test` 249 passed（含 8 个 GOP cache 用例）。

### 18.9 未完成

- 代理覆盖：触发仍只按源栅格（≥4K）；1080p 及以下素材没有代理路径。540p 回退档仍只有显式入口，
  没有自动降档策略。
- 已显示的准确原始缩略图不会因为代理 ready 而重新解码（只有新计划/新格子使用代理）；若 Product 需要
  「已显示格子也切换代理」，必须为此单独定义重订阅与不闪黑规则。
- 物理窗口/DPI/RHI、严格 present、真实设备与性能门仍 `DEFERRED`。
- 跨语言共享缓冲协议、原生侧约 8–10 ms 未细分开销与合成器 SIMD 仍未开始。
- Timeline 代理路径的正式性能门（目标设备、冷/暖口径、DPR 矩阵）未锁定；§18.10 只是同机诊断。

### 18.10 Timeline 代理接入后的同机复测（2026-11-08）

本轮重新生成了任务临时素材（12 s 3840×2160 / 30 fps / H.264 / keyint 250，`tests/.tmp/timeline-proxy-closeout/fixture/`，
不是 fixture、不进默认 pytest），用 `tools/perf/preview_4k_interaction` 对**接入后的真实 filmstrip owner**
分组测量：可见窗口 10 格、cell 96×54、`progressive=True`。

| 行 | 首图 ms | 铺满 ms | 准确精修 ms | decoder opens | 内存/磁盘命中 | provenance |
| --- | --- | --- | --- | --- | --- | --- |
| ORIGINAL cold（无磁盘缓存） | 175.6 | 1369.6 | 2122.2 | 1 | 0 / 0 | original |
| ORIGINAL cache miss（重复冷跑） | 180.7 | 1342.9 | 2112.7 | 1 | 0 / 0 | original |
| ORIGINAL cache hit（同窗口回访） | 8.8 | 59.9 | 59.9 | 0 | 0 / 10 | original |
| PROXY cold（代理 ready，无磁盘缓存） | 105.2 | 754.3 | 1038.9 | 1 | 0 / 0 | proxy |
| PROXY cache miss（重复冷跑） | 96.3 | 744.7 | 1028.2 | 1 | 0 / 0 | proxy |
| PROXY cache hit（同窗口回访） | 12.9 | 65.2 | 65.2 | 0 | 0 / 10 | proxy |
| 代理生成中（GENERATING） | 186.1 | 1360.1 | 2130.8 | 1 | 0 / 0 | original（`proxy_generating`） |
| 代理失效后回退（payload 已删） | 180.7 | 1360.4 | 2085.2 | 1 | 0 / 0 | original（`proxy_unavailable`） |
| PROXY 冷跑与真实 `FULL_SCAN` 并发 | 97.5 | 777.3 | 1106.6 | 1 | 0 / 0 | proxy |
| 代理下返回已加载区域（首次，新区间） | 102.2 | 757.9 | 1071.6 | 1 | 0 / 0 | proxy |
| 代理下返回已加载区域（第二次，同区间） | 18.4 | 62.6 | 62.6 | 0 | 0 / 10 | proxy |

同一次运行的其它口径：

| 指标 | 值 |
| --- | --- |
| 代理生成（12 s 4K→720p，GOP 15，真实 `generate_proxy_media`） | 5935.6 ms，8.56 MB |
| 冷准确 seek（Preview 长 GOP，24 次） | 中位 243.0 ms / p95 296.2 ms |
| 已解码区域 Preview 回访 | 中位 0.03 ms，命中率 0.833 |
| Preview 顺序解码（30 帧） | 中位 28.17 ms / p95 32.81 ms，首帧 80.2 ms |
| 交互暂停期间 `FULL_SCAN` | 1 s 内未完成、`pause_deferrals=1`，释放后 2.34 s 完成 |
| 本次进程峰值工作集 | 704.3 MB |

结论与边界：

- 代理路径把 Timeline 10 格铺满从 ~1.34 s 降到 ~0.75 s、准确精修从 ~2.12 s 降到 ~1.04 s（同机同素材同窗口），
  首图从 ~176 ms 降到 ~105 ms；命中缓存后两条路径都只花 60–65 ms。
- 代理 `GENERATING`、`STALE`/payload 消失时都是**原始路径的同一量级**（1360/2085–2131 ms），没有出现空白等待：
  回退是同一秒级路径，只是少了代理的加速。
- 并发的真实 `FULL_SCAN` 不与代理 filmstrip 争到把铺满翻倍（777 vs 754 ms）。
- Preview 的播放/scrub/paused 口径与上一轮一致（顺序中位 28.17 ms、冷 seek 243 ms、暂停期间 `FULL_SCAN`
  不推进）；Timeline 的以上行均为 paused（无人持有播放租约）。**没有**测量「播放中 Timeline 铺满」的独立行：
  该场景下 Timeline 可见格仍不进入 Preview 队列，但本轮未单独采样，因此不作为结论。
- 这些数字是同一台机器、单次运行的诊断数据：不是物理 present/DPI/RHI、不是目标设备性能门，也不代表 1080p 素材
  （无代理路径）的表现。

#### 18.10.1 本轮复核的 UI 失败归因（2026-11-08）

`tests/ui/test_qt_workspace_export_runtime.py::test_retry_of_provisional_media_is_admitted_by_the_quick_index`
（上一轮报告的全量失败项）本轮复核结果：

| 条件 | 结果 |
| --- | --- |
| 当前工作区单独运行 5 次 + 再 6 次 | 6/6 通过；5 次批次中有 1 次失败，未捕获堆栈，后续 14 次（含 8 个 CPU 满载进程并发）未复现 |
| 当前工作区整文件（35 项） | 35 passed |
| 当前工作区全量 `tests/ui`（2289 项，改动前基线） | 该测试通过；另有 3 项既有负载敏感失败（`test_qt_frame_size_pixels::test_rotated_fill…`、两项 `test_qt_hang_watchdog`） |
| 当前工作区全量 `tests`（最终代码态） | 6881 passed / 6 skipped，0 failed（含该测试与上述 4 项） |
| `git archive HEAD` 最小基线副本，同测试单独运行 | 无 native provider 时 5/5 失败（`capability_unsupported`）；补上 native 后失败于 `Active delivery must reach terminal before runtime teardown`，另一次同条件 3/3 通过 |
| `tests/ui/test_qt_timeline_filmstrip_semantic.py::test_visible_previews_render_while_exact_decode_is_blocked_then_replace` 单独运行 | 当前工作区 3/3 失败、HEAD 副本 3/3 失败，断言同为 `assert entered.is_set()`（提交测试在同一 work 的最后一个临时图交付后立即断言精修已开始，属既有竞态）；全量运行下通过 |

结论：该失败**不是本轮引入**——HEAD 副本在该测试上本身就不稳定/失败，而当前工作区在单跑、整文件、全量三种
负载下均通过（除一次未捕获堆栈、不可复现的瞬态）。剩余的两个既有负载敏感项（hang watchdog 子进程计时与
旋转铺满的 Preview/Export 像素差）与本轮代码无关，本轮未修复，保留为既有缺口。

## 19. 通用代理触发策略（2026-11-08 交付）

目标：把“总像素达到标准 UHD 才生成代理”的单一门槛替换为可解释、按标签闭合的通用策略，并接进真实
Workspace 产品路径。已实测的真实问题素材是 3840×2088（8 017 920 px）屏幕录制，小于旧的 8 294 400 px
门槛，因此长期没有代理；标准 3840×2160 合成 fixture 无法覆盖这个缺陷。Product 结果见
[性能 / 代理 Product `PPC-REQ-080`](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)
（`OPEN-075` 于 2026-11-08 重新锁定为每 Asset 三态自动策略）。

### 19.1 闭合的用户选择（session-only）

| 模式 | 语义 |
| --- | --- |
| `auto`（默认） | 导入预判可触发；未被预判触发的素材，真实播放性能反馈仍可触发；同源同 revision 只生成一次；已有有效代理可直接复用。 |
| `force` | 不受分辨率/风险预判门槛限制：源可读且可编码时排队；已有有效代理直接使用；不承诺任何不可支持媒体都能转码（例如 1×1 无法满足 4:2:0 对齐时给 typed reason）。 |
| `off` | 该消费者不再申请也不解码代理：后续 Preview/Timeline demand 使用原始媒体，撤销它自己的生成兴趣（不误取消其他标签仍需要的共享任务），不删除缓存文件；在途旧代理结果不得覆盖新的原始来源 demand。 |

选择按“每个标签、每个 Asset”保存为 session-only 状态（`movix.app.proxy_policy.ProxyPolicyOwner`）：
不写 Project JSON、history、dirty、revision、Recovery，切换标签保留本标签选择，关闭标签释放，重开默认
`auto`。Entry 有显式上限（256），关闭标签即删除该 scope 的条目。它与既有“完整/1/2/1/4/自动” Preview
栅格质量是两个不同消费者选择：代理决定**解码哪个文件**，质量档决定预览栅格大小。

### 19.2 导入预判（纯策略，`movix.media.proxy_policy`）

输入来自快速观察与既有能力事实：coded 尺寸/像素数、容器声明帧率（hint，`frame_rate_proven` 明确是否已证明
cadence）、PAR/旋转、codec、bit depth、色度采样、色彩 transfer，以及可选的能力事实（硬解是否可用、是否有
**实测**加速比）。输出 `ProxyTriggerDecision`：`generate`、`reasons`（稳定 token）、`unknowns`、
`policy_version`、`pixels`、`pixels_per_second`、`spatial_load`、`throughput_load`。不做 FULL_SCAN，也不做
导入同步 benchmark。

三种负载共同决定，分辨率只是其中一个输入：

| 输入 | 参考量 | 首版阈值（集中在 `ProxyTriggerPolicy`） |
| --- | --- | --- |
| 空间负载 | 像素数 / `3840×2160` | `9/10` 直接触发（3840×2088 为 0.967，2880×1620 为 0.35 不触发）；`2/5` 为 medium（约 1440p 以上），单独不触发 |
| 时间负载 | 像素率 / `3840×2160@30` | `3/4`（约 186 Mpx/s）直接触发：1440p60 = 0.89、1080p120 = 1.0、4K30 = 1.0；`1/2`（1080p60）只用于确认 medium 空间负载或未知帧率 |
| 解码复杂度 | codec / bit depth / 色度 / HDR transfer | 高风险 codec（hevc/av1/vp9/vp8）、>8-bit、非 4:2:0、HDR transfer 直接算风险（小尺寸 10-bit HEVC 也覆盖）；已知但未分类 codec 与未知 codec 在 medium 空间负载以上算风险 |
| 能力 | 实测硬解加速比 | 只有 `≥ 11/10` 的**实测**收益才移除格式风险（与 `MIN_HARDWARE_SPEEDUP` 一致）；平台“声称支持”只作为未知项，不假定流畅 |

未知 codec/bit depth/色度/帧率/能力都进入 `unknowns`：它们不会被报告成“必然轻量”（低负载但事实未知时
reason 是 `unknown_decode_facts`/`unknown_frame_rate`）。`force` 返回 `user_force`，`off` 返回 `user_off`。
这些阈值是本仓首版工程界，不是行业标准；替换条件是真实反馈或实测能力出现系统性误判。

### 19.3 真实播放性能反馈（`movix.app.proxy_feedback`）

只在 `auto` 且实际使用 ORIGINAL 时观察，复用唯一 `AVPreviewCoordinator` 已经测量的“发出 demand → 接受该
demand 的帧”耗时与唯一时钟：没有第二个轮询 timer，也不在 UI 线程跑 benchmark。样本来自被接受的帧本身
（`AVPreviewFrame.decode_sources`，由唯一 resolver/executor 决定），代理路径样本永不作为再生成依据，
STALE/取消/旧 generation 的帧在进入该 owner 前就被拒绝。

| 规则 | 首版值 | 理由 |
| --- | --- | --- |
| 连续播放窗口 | 12 个交付，至少 10 个有效，其中至少 8 个超帧预算 | 约 0.4 s @30 fps：单帧抖动不触发，持续吃力在半秒内识别 |
| seek/scrub 判定 | 6 个样本，至少 5 个有效，其中至少 4 个 ≥ 3× 帧预算 | 帧预算不能判定随机 seek；三帧以上的定位是可见停顿 |
| 冷启动/分类 | 每个 discontinuity 后的第一个连续交付丢弃；source 的第一个样本丢弃 | 新 decoder run、首个 GOP、cache miss 不代表稳态 |
| 冷却与锁存 | 同一 owner 时钟 2 s 冷却；触发后锁存到 revision 变化或显式 reset | 防止任务风暴；revision 变化即视为新媒体 |
| 归因边界 | 只有单视频层、且该层实际解码 ORIGINAL 的 demand 才上报 | 多层合成/效果/GUI 绘制混在一起时保留诊断、不编造 decoder 耗时；测得值是“issue→accepted frame”的下界 |
| 有界性 | per-session 最多 16 个 source，LRU 淘汰；标签关闭清理 | 长会话不累积状态 |

触发后经同一个 `ProxyGenerationScheduler` 排队、去重、取消与配额控制，请求带 `trigger` token
（`sustained_over_budget` / `slow_seek`）供 Media Panel 与诊断显示。

### 19.4 输出规格（`movix.media.proxy.plan_proxy_spec`）

- 规格即 `ProxySpec.output_bounds`（默认 1280×720），不是固定 720 高度：按**显示尺寸**（coded 尺寸经 Core
  display rotation 后）等比缩进框内，横屏 3840×2088→1280×696、竖屏 1080×1920→404×720、旋转 90° 的
  1920×1080→720×404、超宽 5120×1440→1280×360；
- 已小于框内的源按原尺寸编码（不放大小素材），只做 4:2:0 对齐取偶（641×481→640×480）；
- 无法得到对齐栅格（如 1×1）给 typed `proxy_source_raster_invalid` / `proxy_output_raster_too_small`；
- 保持 PAR、display transform、PTS/时间映射、颜色解释与等价验证不变；生成器把原媒体的颜色解释写到代理
  码流（bt709/limited 词汇与 `_pyav` 观察到的一致）；8-bit 4:2:0 代理无法在缺少描述时单独声明 limited，
  因此 `compare_proxy_facts` 只对“原媒体显式 limited + 代理未标注”这一格做**格式蕴含**归一
  （`normalized=("color_range",)`），primaries/transfer/matrix 仍逐值严格相等。

### 19.5 生命周期、共享与失败恢复

- `ProxyGenerationScheduler` 由“每 Asset”改为“每 binding（原媒体 revision + spec）”单飞：多标签请求同一
  binding 只产生一次编码（`shared_requests` 诊断），每个标签持有自己的 interest；
- `release(scope, asset)`（OFF/删除模式）只移除该标签 interest：仍有其他 interest 时任务继续、该 Asset 的
  共享状态也不会被这个离开的标签报告成 cancelled；最后一个 interest 消失才取消；`cancel_scope`（关标签）
  同样只撤自己的 interest；
- 代理 READY 只表示“已验证可用”，不等于“当前正在使用”；实际来源由 resolver 的 typed 决策给出；
- READY 记录按派生文件身份复用（2026-11-09）：`ProxyMediaOwner` 为每条 READY 记录保存 payload 与 metadata
  的 `(size, mtime_ns)` 身份，身份未变时不再逐 demand 重读/重解析 metadata，任一变化仍回落到完整读取 +
  metadata checksum + payload checksum + facts/range 校验；`ProxyBinding.key` 与
  `ProxyMetadata.proxy_revision` 在构造时派生一次，`RuntimeDecodeSourceResolver` 记忆化
  “(路径拼写, revision, spec) → binding”与“路径拼写的规范化”。Program Preview 每帧一次的解析因此从
  约 3.1 ms 降到约 0.2 ms，验证项与 fallback 原因集合不变（[AV Preview §30](../app/AV_PREVIEW_COORDINATION_V0_1.md#30-accepted后继视频-demand-提交边界与代理解析去重2026-11-09-交付)）；
- 失败保留原始媒体路径并给 typed 失败（例如 `proxy_generation_not_equivalent`、`proxy_generation_encode_failed`），
  不自动无限重试；revision 变化即失效（`invalidate_original`）。

### 19.6 产品入口（真实 Qt）

Media Panel 素材工具栏新增“代理：自动/生成/关闭”按钮（`movix-media-panel-proxy-mode`，三个动作
`…-auto` / `…-force` / `…-off`），作用于当前选择（多选逐 Asset 记录），并把当前选择投影回菜单与行状态；
行状态新增 `proxy_off` 与按 reason 的 tooltip（“空间负载高”“像素吞吐高”“解码格式风险”“原始解码持续超
出帧预算”“原始媒体定位持续偏慢”…），READY 文案仍明确“可用”而非“正在使用”。新增静态文案走既有
`_WorkspaceMediaPanel` i18n 上下文并重建 `movix_zh_CN.qm`。模式切换通过 `ProxyPolicyOwner` 的 listener
让本标签 Preview 重新解析同一 demand（不新建 timer），Timeline filmstrip 请求按该标签模式重建 work。

### 19.7 证据

自动/确定性：

- `tests/media/test_proxy_policy.py`：3840×2088、标准 UHD、竖屏、超宽、1440p60/1080p120/1080p60、
  小尺寸 HEVC/AV1/4:2:2/HDR、轻量源、未知帧率/codec/能力、FORCE/OFF、实测硬解收益；
- `tests/media/test_proxy_media.py`：有界输出框（横/竖/旋转/超宽/不放大/奇数对齐/typed 拒绝）、spec 身份、
  metadata 原子发布与等价性、配额与取消、真实编码；
- `tests/app/test_proxy_feedback.py`：持续超预算触发、单帧抖动不触发、seek 与播放分开、冷启动丢弃、
  revision/重置/冷却/锁存、有界；
- `tests/app/test_proxy_policy_owner.py`：默认 auto、每标签每 Asset、预判请求、force 覆盖、off 撤销且不删
  缓存、跨标签共享不被误取消、反馈补判、revision 变化、typed rejection；
- `tests/app/test_proxy_generation.py`：显式 spec 执行、共享单飞、release 语义、状态与监听；
- `tests/app/test_runtime_decode_source.py`：mode-aware 绑定、`proxy_disabled` typed fallback、spec plan；
- 真实 Workspace 语义：`tests/ui/test_qt_proxy_policy_semantic.py`（默认 auto；真实 QAction 切 force/off；
  3840×2088 fixture 自动生成并 READY；被接受的 Preview 帧 `decode_sources` 为 PROXY；OFF 回原始且缓存
  文件保留；关闭标签重置 auto；两标签共享一次编码且一标签 OFF 不取消；Project/history/dirty/revision 不变）、
  `tests/ui/test_qt_proxy_policy_real_media.py`（真实 3840×2088 用户素材的完整传输闭环，见下表）、
  `tests/ui/test_qt_preview_proxy_source.py`、`tests/ui/test_qt_timeline_filmstrip_proxy_semantic.py`、
  `tests/ui/test_qt_media_panel_proxy_status.py`、`tests/export/test_export_original_source_with_proxy.py`
  （Export 始终原始）。

真实问题素材（`C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`，3840×2088 / 30 fps / H.264 /
8-bit 4:2:0，1.02 GB，240.9 s，7 228 帧；同机 Windows，`tools/perf/proxy_policy_validation`）：

| 证据 | 结果 |
| --- | --- |
| 预判（快速观察） | `auto` → `generate=True`，reason `spatial_load`，policy v1，pixels 8 017 920，spatial_load 0.967，throughput_load 0.967（30 fps hint）；unknowns `frame_rate_cadence`、`decode_capability` |
| 生成任务 | 确实开始；真实 `ProxyGenerationScheduler` 于 109.2 s 完成，输出 1280×696 / 38.68 MB，`PROXY_GENERATOR_VERSION=2`，metadata checksum 与 payload checksum 通过 |
| 验证与来源 | `RuntimeDecodeSourceResolver` 对该原媒体/revision 返回 `proxy`（`proxy_raster=(1280,696)`，校验 1 次，fallback 0）；Media Panel 行状态 READY |
| Program Preview（唯一 Rust `NativeVideoExecutor`，1920×1080 画布） | 原始：首帧 160.43 ms，顺序中位 28.18 ms（p95 30.85），冷 seek 中位 40.54 ms；代理：首帧 19.32 ms，顺序中位 5.72 ms，冷 seek 中位 6.82 ms |
| Timeline filmstrip（生产 owner，8 格 96×54 progressive） | 原始首图 160.1 ms / 铺满 558.7 ms / 准确精修 1159.8 ms（provenance `original`）；代理 54.0 / 194.3 / 296.7 ms（provenance `proxy`）；`off` 161.5 / 572.3 / 1804.1 ms（provenance `original`，fallback `proxy_disabled`） |
| 复用与暖缓存 | 再次运行：`generation_started=false`，直接复用 READY 代理；顺序/seek 仍为代理量级 |
| 峰值工作集 | 未取得（`GetProcessMemoryInfo` 在该环境返回不可用），不填报数字 |
| 外部负载/冷热 | 本轮为同机单次诊断；代理路径为 warm OS cache 下的第二次读取，原始路径为首次读取；不是物理 present/DPI/RHI，也不是目标设备性能门 |

#### 19.7.1 真实素材的正式 Workspace 传输闭环（2026-11-08 返修复审）

`tests/ui/test_qt_proxy_policy_real_media.py` 打开真实 3840×2088 素材的真实 `WorkspaceWindow`（offscreen），
复用 `tools/perf/proxy_policy_validation` 已生成并验证的代理（`scheduler.diagnostics()["started"]==0`，
未重复编码），并通过真实 Media Panel 控件与 Preview transport 断言**被接受帧**的来源：

| 项 | 结果 |
| --- | --- |
| AUTO 决策 | `mode=auto`、`generate=True`、reason `spatial_load`、policy v1；`requested_reason=spatial_load` |
| 连续播放 | 墙钟 2.263 s 内 Program 从 0.100 s 推进到 2.212 s（推进 2.112 s）；**64** 个被接受帧，全部 `proxy`；223 次 state 采样；`buffering_entries=0`、`errors=[]` |
| 分散 seek（0.8 / 1.5 / 0.4 / 1.8 / 0.3 s） | 每个最终接受帧都落在目标时刻（±1 帧），来源全部 `proxy`；从滑块 intent 到接受帧 81.6–89.9 ms（含语义 Driver 开销，不是纯解码耗时） |
| OFF | 真实“代理：关闭”动作后，同一 demand 重新解析，接受帧来源 `original` |
| 切回 AUTO | 新的 demand 再次由已验证代理解码，接受帧来源 `proxy` |
| 工程不变量 | `Project` 语义快照、history、revision、dirty 全程不变 |

这是 offscreen + 真实 native/backend 的证据：证明来源切换、位置推进、帧持续交付与工程不变量，**不是**物理
present、DPI、RHI、声音或目标设备性能门。

#### 19.7.2 全量剩余失败归因（2026-11-08 返修复审）

上一轮全量剩余 9 failed / 11 errors 的逐项结论。两类方法：受控负载对照（同机、同 native/DLL、同 env、
同 nodeid 组合、N 个 CPU burner 与相同重复次数）在**当前工作树**与 `git archive HEAD` 基线副本之间比较；
同一测试两份代码都失败即记为既有失败机制。

| nodeid | 断言/机制 | 对照结果 | 归因 |
| --- | --- | --- | --- |
| `test_qt_preview_caption_black_gap` 3 failed + 5 errors、`test_qt_preview_graphics_pixels` 6 errors | 等待 “accepted Program frame” 20 s 超时 | HEAD 基线（补同 native/DLL）同样 3f/5e 与 1f/6e | 既有环境失败 |
| `test_qt_monitor_draft_continuous::test_continuous_audio_level_drag_feeds_the_shared_mix` | 墙钟阈值 `gap_at_evidence < 0.096 s` 实测 0.102 s | 负载 6 时基线 1/8 失败、当前 0/8 | 既有负载敏感阈值 |
| `test_qt_timeline_filmstrip::test_scrollbar_steps_never_blank_ready_samples_mid_operation` | 滚动后立即要求仍有 ready token（`assert ready_now`） | 负载 10 时基线 2/5、当前（微型优化后）1/5 | 既有 plan/预览竞态 |
| `test_qt_timeline_filmstrip_semantic::test_visible_previews_render_while_exact_decode_is_blocked_then_replace` | `assert entered.is_set()`（预览先于精确解码开始） | 负载 10 时基线 3/10、当前 3/10 | 既有竞态（本轮曾因每 plan 重复查询策略出现边际加剧，已改为每 plan 解析一次+面板投影 no-op，速率与基线一致） |
| `test_qt_timeline_playhead_transport_semantic::test_program_playback_pans_viewport_when_playhead_crosses_75_percent` | follow 落点应 `< 0.55`，负载下停在 0.7297 | 负载 8 时基线 4/4 失败、当前 0/4 | 既有负载敏感 |
| `test_qt_timeline_quick_adapter::test_windows_formal_entry_reaches_visible_window_and_closes` | 子进程 15 s 超时 | 12 burner 下 show+close 墙钟：当前 12.8–13.5 s、基线 12.6–13.3 s（无负载时两者 ~5 s） | 既有超时余量不足，非本轮变慢 |
| `test_project_recovery_owner::test_cleanup_all_only_deletes_owned_recovery_content` | `cleanup_all()` 返回 `deleted_count=0`、`entries=()` | 负载 12 时当前 0/6、基线 0/6 均未复现；该路径为 `RecoveryStore.scan()`/`cleanup_all`，本 diff 无调用边 | **未归因**（保留为未解释的单次失败） |

**未归因**项不写成“已排除本轮回归”：唯一失败出现在 1.5 h 全量运行中，之后 12 次受控负载运行与基线均未复现，
且失败机制（`_store.scan()` 空结果）与本轮新增的 scheduler interest、listener、反馈 observer、Qt 刷新与
关闭清理没有代码路径关联。

### 19.8 未完成与证据边界

- 真实素材生成耗时（109 s / 240 s 素材）是当前 1 并行、默认 x264 veryfast 的结果；没有新增多档代理、
  自适应码率、SIMD 或 GPU 路线；
- 硬解仍为软件（既有结论）；策略只把“实测收益”当作降低风险的唯一能力事实，平台声称支持不改变判定；
- 多 Stream 素材的按 Stream 代理粒度、批量/任务中心视图、缓存清理 UI 仍是 Product 的后续要求
  （`PPC-REQ-071`–`PPC-REQ-079`），本轮只交付每 Asset 的策略、生成、验证、来源切换与共享/关闭语义；
- 物理窗口/DPI/RHI、严格 present、真实声音与目标设备性能门仍 `DEFERRED`；
- 代理文件格式未扩展：仍为 H.264 8-bit 4:2:0 MP4、短 GOP。

### 19.9 代理失败重试与回退 provenance（2026-11-16 交付）

- **用户结果**：代理生成失败不再只是一个徽标。该素材被选中时，Media Panel 的代理菜单里有
  `Retry proxy generation`，失败行 tooltip 指向该入口；重试成功的代理仍经既有 resolver 逐项
  验证后才被 Preview/Timeline 使用，失败仍静默回退原始媒体（`Export` 始终原始媒体）。
- **Owner 不变**：动作只调既有 `ProxyPolicyOwner.request_for(..., reason=USER_RETRY)`；
  `movix.app.ProxyGenerationScheduler` 仍是唯一队列，`ProxyMediaOwner` 仍是唯一制品/配额/
  验证 owner，`RuntimeDecodeSourceResolver` 仍是唯一来源裁决者。新增的
  `ProxyTriggerReason.USER_RETRY`（`user_retry`）只是既有闭合 reason 集里一个 typed 诊断
  token，不改变导入预判、播放反馈、触发阈值、输出规格、验证强度或质量档位。
- **可达性**：入口只在“当前选择存在 typed `failed` 且该标签该 Asset 的模式不是 `off`”时可点；
  `auto` 与 `force` 都可以重试，`off` 明确不提供隐藏重试（只解码原始媒体）。retry 不写
  Project/history/dirty/revision/Recovery/Export，也不删除既有代理制品。
- **回退 provenance**：回退原始媒体的 typed `decision`/`fallback_reason`/物理来源身份已投影到
  Preview 诊断读出（见 [A/V Preview §39](../../app/AV_PREVIEW_COORDINATION_V0_1.md#39-accepted后继代理失败重试回退-provenance-与重复-ready-的有界身份2026-11-16-交付)），
  因此“代理生成中/失败/不可用而回退”与“本来就没有代理”在诊断上可区分。
- **证据**：`tests/app/test_proxy_policy_owner.py`（失败终态 + typed `user_retry` + `off` 拒绝）、
  `tests/ui/test_qt_proxy_policy_semantic.py::test_a_failed_proxy_is_retried_from_the_media_panel`
  （真实 Workspace：失败 → 行状态/诊断 provenance → 真实菜单动作 → 第二次 encode → READY →
  预览换源，全程 Project 逐值不变）、`tests/ui/test_qt_translation.py`（中文文案）。
- **负向对照**：跳过 scheduler 失败终态发布后，行永久停在 `Generating proxy media`（120 s 超时）；
  移除 READY listener 后重试用例无法换源；其余对照见 A/V Preview §39.4。
- **边界**：真实耗时仍是单机单次结果；多 Stream 按 Stream 代理、批量任务中心、缓存清理 UI、
  代理格式扩展、物理窗口/DPI/RHI 与严格性能门不变（`DEFERRED`）。

## 20. 重开与导出真实工程对照（2026-11-13 交付）

本节是用户真实工程上的测量、实现与前后对照。工程 `C:\Users\xin\Videos\测试.movix`（v0.19，
22 KB，三个 Asset；主轨 1 个 Clip = 7227 帧 @30/1，源为 4K 3840×2088 30 fps 240.93 s、1.02 GB；
另一条 audio-only Clip），画布 1920×1080，Clip `scale = 1/2`。环境：Windows、Python 3.13.14、
PyAV 17.1.0、同一台机器；自动测量在 offscreen Qt 上完成，因此只作为自动回归证据，不冒充物理
窗口/DPI/present 证据。

### 20.1 工具

- `tools/perf/workspace_open_baseline/main.py`：驱动真实 `WorkspaceWindow` + 真实
  `Workspace.open_project`，在一次单调时钟上记录 `open_returned`、Media Panel 卡片首帧、
  Timeline filmstrip 首张/全部可见格、waveform 完成、Preview 首个被接受帧；同时统计
  `av.open` 次数/耗时（按 Movix 调用点归因）、`movix.media` probe 次数（按 cadence 模式）、
  waveform chunk 解码次数/耗时，并可对主线程采样归因。`cold` = 新进程首次打开，`warm` = 同进程
  用真实关闭按钮关掉标签后重开。
- `tools/perf/export_throughput_baseline/main.py`：用真实 Workspace reader 打开工程，用真实
  delivery 规划链（`build_export_plan` + `resolve_encoding_spec`，产品 profile family
  `STANDARD_H264_SDR_V2` + provider `LIBX264_REFERENCE_V1`）导出整段或指定区间，报告
  resolve/preflight/render/flush/verify/publish 各阶段墙钟、吞吐与输出验证事实。

两个工具都在 `tests/.tmp/` 下写一次性数据，不被 `src/` 引用、无阈值、不进默认 pytest。

### 20.2 重开：已证实的阻塞链

同一工程、同一窗口、同一平台插件，各 2 次，中位数（秒）：

| 观测点 | HEAD `c125f06`（cold） | 本批（cold，缓存空） | 本批（cold，缓存已填充） |
| --- | --- | --- | --- |
| 工程文件读取返回（codec + 标签提交） | 1.004 | 0.822 | 0.710 |
| Media Panel 卡片首帧 | 27.350 | 25.605 | **1.274** |
| Preview 首个被接受帧 | 27.196 | 25.412 | **1.274** |
| Timeline filmstrip 首张 / 全部可见格 | 28.720 / 29.660 | 27.093 / 28.173 | **3.098 / 4.097** |
| Timeline waveform 完成 | 47.221 | 34.951 | **11.184** |

同进程关闭后重开（保留进程内缓存，不保留任何本次新增状态）：

| 观测点 | HEAD（warm） | 本批（warm） |
| --- | --- | --- |
| Preview 首个被接受帧 | 1.594 | 1.209 |
| filmstrip 全部可见格 | 1.678 | 1.291 |
| waveform 完成 | 20.567 | **10.540** |

已证实的根因（不是假设）：

1. **新进程重开时整文件完整校验阻塞全部首帧。** 卡片首帧、filmstrip、Preview 三者几乎同时出现，
   因为 `MediaObservationOwner` 在一次物理 work 上给出的证据是 Media Panel 卡片、Timeline 资源与
   Preview 三方共同的准入证据。工具计数显示该窗口内只有 3 次 `probe_with_pyav`（全是 `full_scan`，
   即 4K 素材的整文件校验），HEAD 两次分别为 27.96 s / 26.14 s，本批缓存为空时 25.17 s / 25.36 s
   （设计上不变）；同一窗口内所有 `av.open` 都发生在 probe 内部（8 次、合计约 0.5 s）。主线程采样
   在该窗口 96.6% 的样本没有 Movix Python 帧（主线程在 Qt 事件循环里等 worker，而不是执行 Movix
   Python 工作），故等待来自后台整文件校验，而不是 GUI 同步重活。缓存填充后同一场景的 probe 次数
   变为 0。
2. **同进程重开不受影响（1.4–1.6 s）**，因为 §10.1 的内存 LRU 命中只做一次 stat 复核。
   用户报告的“约 20 秒”对应新进程路径。
3. **waveform 是独立的第二个长尾。** 644 个可见 waveform 单元格（177 个 chunk，每 chunk
   65536 samples）在 HEAD 上要 20–47 s；工具计数显示 129 次 chunk 解码本身就用掉 18.9–19.9 s
   （约 150 ms/chunk）。逐 chunk 复查发现：`WaveformPeakDecoder.decode_chunk` 每次都用
   `seek(backward=True, any_frame=False)` 重新定位容器，随后读一帧窗口。单独测量该文件：seek 本身
   0.08 ms，但 seek 之后的读取-解码为 234.6 ms/chunk（`any_frame=True` 时同一位置只需 7.9 ms），
   而顺序解完整条 241 s 音轨只要 0.72 s。

### 20.3 重开：实现（两处，均在既有 owner 内）

1. **跨进程 persisted observation cache**（`movix.media._observation_disk_cache` +
   `MediaObservationOwner(disk_cache_directory=...)`）：只持久化内存层已有的 backend-free
   `AssetObservedMedia`，键是物理 `MediaObservationWorkKey`；命中前重新 stat 并按既有 revision
   模型比对 `file_identity`/`size_bytes`/`modified_time_ns`，任一不同即删除记录并重扫；记录自带
   格式 token、键与载荷 SHA-256；512 项 / 16 MiB 上限、最旧淘汰、`temp + replace` 原子发布；
   `force_refresh` 永不读它；未注入目录时完全关闭。语义细节见
   [Media Probe / Import §10.7](../../media/MEDIA_PROBE_IMPORT_V0_1.md#107-跨进程-persisted-observation-cache2026-11-13-交付)。
2. **waveform 前向解码游标**：同一 work 内连续的 chunk 请求共用一个解复用游标，前向相邻（间隔
   ≤4 s 样本）时不再 seek，而是继续读同一容器；跨过窗口末尾的那一帧作为单帧 look-ahead 交给下一次
   请求，避免丢样本；向后跳或远跳仍精确 seek；任何异常/取消都作废游标（下一次重新 seek）。
   样本、PTS、覆盖掩码与 bucket 归约完全不变（`tests/media/test_timeline_waveform.py` 77 项通过）。
   效果：同样 129 次 chunk 解码由 18.9–19.9 s 降到 9.2–9.8 s（约 150 → 74 ms/chunk，2.0×），
   waveform 完成时间由 20.6 s 降到 10.5 s（同进程）与 47.2 s 降到 11.2 s（新进程缓存已填充）。

### 20.4 重开：剩余瓶颈

- **变更后的第一次打开仍是 25 s（已由交互准入规则取代，2026-11-19）**：本节测量时
  `FULL_SCAN_READY` 素材按
  [§10.3](../../media/MEDIA_PROBE_IMPORT_V0_1.md#103-preview-门禁决策provisionalmediapolicy) 的
  Preview 证据要求必须重跑一次整文件 cadence 校验（7227 帧 4K 解码约 25 s，已接近该文件纯解码
  吞吐）。该消费者证据声明已完成：[§10.8](../../media/MEDIA_PROBE_IMPORT_V0_1.md#108-交互准入不为已验证素材重扫2026-11-19-交付)
  的交互准入只做 quick index，本节上表的 25 s/27 s 现在是“历史代码态”的证据，不再是当前首帧成本；
  本节其余测量（缓存命中、waveform、导出）不受影响。
- **waveform 剩余成本是 Python 逐样本归一化**：修复后 129 次 decode 约 9.3 s，profiling 显示其中
  `_normalize`/`_frame_channel_values` 的逐样本 genexpr 约 35 ms/chunk、`decode_chunk` 的逐样本
  写入约 26 ms/chunk，即约 85% 是纯 Python 样本循环，而非容器读取。继续优化需要原生峰值内核或
  批量归一化，未在本批实施。
- filmstrip 在缓存命中路径上仍需 3–4 s 完成 20 个可见格（4K 源按键帧取样），与 Preview 首帧
  （1.3 s）已解耦。

### 20.5 导出：已证实的成本

默认参数与用户截图一致：1920×1080、30/1 fps、整个 Sequence（0–7227）、H.264/AAC MP4、libx264
CRF 20 preset `fast`、GOP 60、yuv420p、BT.709 limited、faststart。阶段墙钟（同机，秒）：

| 阶段 | HEAD `c125f06`（整段 7227 帧） | 本批（整段 7227 帧） |
| --- | --- | --- |
| preflight | 0.257 | 0.349 |
| render | 743.581 | **433.164** |
| flush | 0.298 | 0.309 |
| verify（整输出再解码核验） | 7.314 | 5.657 |
| publish（fsync + 原子发布） | 0.204 | 0.153 |
| 合计 | 751.658（9.62 fps） | **439.636（16.44 fps）** |

也就是说渲染是**匀速的逐帧成本**，没有集中在准备或收尾（flush 0.3 s、verify 7 s、publish 0.2 s）。
逐帧/profile 归因（HEAD，90 帧 cProfile；1 GB 素材 + 一条 audio-only 素材）：

- `PyAVSourceRevisionObserver.observe` 每个音频块对**每个**音频贡献各重开一次容器：3 s 素材上 63 次
  `_revalidate_target`、合计 4.38 s，占 90 帧总耗时 8.75 s 的 50%；单次约 45–70 ms（1 GB MP4
  打开 + 逐 stream header 观察）。音频块默认 100 ms，因此每秒节目要付约 10 次 × 2 个贡献。
- 其余逐帧成本：4K H.264 解码约 13 ms、源 `colorspace`→RGB24 约 2.4 ms、紧致 RGB24 拷贝 3.6 ms、
  原生 layer 边界拷贝 3.6 ms、共享 compositor（4K→1080p 重采样 + 合成）10.7 ms、画布
  RGB24→yuv420 约 2.4 ms、libx264 1080p 编码 5.0 ms、音频混合/编码约 2.5 ms。

### 20.6 导出：实现与前后对照

实现（[Export Backend §6.2](../export/EXPORT_BACKEND_V0_1.md#62-render-期的-source-revision-复核节奏2026-11-13-交付)）：
把 §6 的渲染期复核拆成两种成本不同的复核，共用同一个**消费检查点**——每个真正消费该物理源的输出
video frame（逐帧，与是否复用既有解码 session 无关）与每个 audio block，一个检查点内同一物理源只复核
一次：

- 每个检查点做一次轻量事实复核（canonical path + stat，比对 identity/size/mtime）；
- 距该源上一次容器级 observation 已达 `2.0 s` 的第一个检查点做一次整文件 stream observation；
  该间隔是检查点上的复核间隔，不是阻塞操作的墙钟期限；
- `PUBLISH` 前无条件重跑全部容器级复核。

失败语义不变：changed 仍 `media_changed_during_export`、仍不发布成品、不留 temp。检测边界与 §6 的
revision 模型一致（不是内容哈希）：stat 事实变化在下一检查点发现，容器 stream 事实变化在下一容器级
检查点发现且必定早于发布，**同 size/mtime/identity 且 stream 事实不变的原地内容改写不可检测**——
这是拆分前就存在的漏检边界。

对照（同机、同工程、同参数；整段每侧 1–2 次，20 s 区间 4 轮交错 + 1 轮反序）：

| 观测 | HEAD | 本批 | 收益 |
| --- | --- | --- | --- |
| 整段 7227 帧总耗时 | 751.658 s | 439.636 s（session-only 节奏）/ 371.361 s（逐帧复核实现） | **1.71× / 2.02×** |
| 整段吞吐 | 9.62 fps | 16.44 / 19.46 fps | **1.71× / 2.02×** |
| 整段 render 阶段 | 743.581 s | 433.164 / 366.153 s | 1.72× / 2.03× |
| 整段 verify 阶段 | 7.314 s | 5.657 / 4.560 s | 1.29× / 1.60× |
| 输出字节数 / SHA-256 | 64,878,547 | 64,878,547（两次都与用户既有产物相同） | 逐字节相同 |

本批两次整段测量相差 18%，来自同机负载（同一侧 20 s 区间的波动也达到 1.3×），因此交付把下界
1.71× 作为可复现收益，2.02× 只当作本机最好一次。

20 s 区间逐对样本（秒；同一对是背靠背测量，因此对内的比值比跨轮中位更能代表收益）：

| 对 | HEAD | 本批 | 对内比值 |
| --- | --- | --- | --- |
| 1（先 HEAD 后本批） | 75.708 | 55.218 | 1.37× |
| 2（先 HEAD 后本批） | 78.244 | 53.984 | 1.45× |
| 3（先 HEAD 后本批） | 66.682 | 39.176 | 1.70× |
| 4（反序：先本批后 HEAD） | 58.663 | 39.704 | 1.48× |

对内比值中位 1.47（1.37–1.70）。单轮波动来自同机负载（同一侧最慢/最快相差约 1.3×），因此这里保留
全部样本而不是只报最好一轮；整段收益是同一代码态下两侧各一次的结果，不能当成严格性能门。

**逐帧轻量复核的成本（2026-11-13 返修补充测量）**：`observe_file_facts`（canonical path 解析 +
stat）在本机真实工程的三个源上中位 **0.31–0.34 ms**（p95 ≤ 0.47 ms），即整段 7227 帧约
**2.5 s**（约 0.6%）。把“仅 session 创建时复核”与“逐帧复核”两种实现各准备一份源码，做 3 对
背靠背的 20 s 区间测量（600 帧）：session-only 39.473 / 37.799 / 37.564 s，逐帧
38.254 / 38.964 / 39.208 s，对内差值 −1.22 / +1.17 / +1.64 s——被同机负载噪声主导（0.34 ms × 600
帧 = 0.20 s），没有可测的额外开销。逐帧检查点因此不改变本节的吞吐结论。

**输出语义未变的最强证据**：本批整段导出的 SHA-256 与 HEAD 整段导出、以及用户此前用正式入口产出的
`C:\Users\xin\Videos\测试导出.mp4` 完全相同（`a981499f…ba5ad409`，64,878,547 字节）。独立解码核验：
7227 帧、1920×1080、PTS 严格递增（首 0，末 3699712）、音频 240.917 s、容器时长 240.9 s。

### 20.7 导出：剩余瓶颈与未实施路线

- 共享 compositor 的 4K→1080p 重采样 + 合成 10.7 ms/帧是最大单项；它同时是 Preview/Export
  像素一致性的 owner，本批未改。
- 4K 解码约 13 ms/帧（软件解码，硬解仍是既有结论）。
- 两处 RGB24 拷贝合计约 7 ms/帧：`_tight_rgb24_plane` 的 `bytes(plane)` 与原生
  `NativeCompositorLayer(raster: Vec<u8>)` 边界拷贝。消除后者需要改原生边界持有借用缓冲
  （PyO3 buffer + 生命周期），会影响 Preview/Export 共享路径，未在本批实施。
- 解码与合成/编码的流水线并行（overlap）可能再提升约 1.3×，但需要保证逐帧顺序、session 游标与
  音频交错语义，未在本批实施。
- 硬解/硬编、降低分辨率/帧率、低清代理、删除验证或原子发布都不在路线内。

### 20.8 未覆盖

- 所有测量都是同机单次/少量样本的自动证据，不是严格性能门；物理窗口、DPI、RHI、严格 present、
  物理声音与目标设备性能仍 `DEFERRED`。
- waveform 的原生峰值内核、persisted 观察缓存的清理 UI、跨进程缓存共享指标（命中率统计）未交付。
