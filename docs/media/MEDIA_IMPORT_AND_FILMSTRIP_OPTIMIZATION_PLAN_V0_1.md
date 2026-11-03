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

- provisional `QUICK_READY`/后台 `FULL_SCAN` 状态与 Project 临时事实升级事务；
- 首次导入消除重复扫描；
- observation 结果复用的逐路径策略（§7 第 3 项）；
- 按可见宽度动态样本数、P3 邻近卡片预取与显式优先级队列（当前只有“只规划可见 cell + 源序解码”）；
- 正式 4K Windows GUI 计时、物理窗口/DPI 与严格性能证据仍为 `DEFERRED`；本节的毫秒数来自
  真实解码但非正式性能门。
