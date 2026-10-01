# Movix v2 Effects / Compositing / Keyframes 长期架构 v0.1

## 1. 状态、范围与真实来源

- 架构版本：`movix.effects-compositing.v0.1`。
- 状态：**待复审的设计草案**。owner/依赖与临时执行器退出条件已有决定；新增原尺寸/裁切/手动 Transform 产品结果后，原“首批 B 不含 Transform”及完整画面逐字节验收不再成立。§7–§10 的相关旧陈述在下文增量覆盖处不作为实施授权；精确 Transform 表示、颜色/取样阶段和跨端向量收口后方可重新审核接受。本任务仅持久记录设计，不实施代码或 Git 操作。
- 直接产品来源：[Effects / Compositing / Keyframes R1h](../product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md)（`FXK-REQ-001`–`FXK-REQ-143`、`FXK-SC-001`–`FXK-SC-041`）与 [Desktop Requirements](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) `FX-001`–`FX-003`。
- 上位长期决定：[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)（Sequence 聚合、统一 Program 语义、graph-owned 节目对象、consumer preflight 与 realtime/offline 执行分离）、[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)（Clip 聚合根、每 Clip 至多一个视频 Element、层序 = Track 顺序 + Element 顺序）、[ADR-0009](../adr/0009-local-rust-engine-and-ai-relay-boundary.md)（本地 Rust 共享引擎长期方向）、[ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)（执行窗口、`movix.program` 唯一语义、compositor 长期归共享本地执行器）、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)（首次发布前破坏性兼容政策）。
- 相关 Accepted Architecture：[Sequence / Program 长期架构](MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)。
- 当前模型、语义与执行来源：[Core §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Program §8/§26/§27/§28](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md)、[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[AV Preview §27](../app/AV_PREVIEW_COORDINATION_V0_1.md)、[ExportPlan §13](../export/EXPORT_PLAN_V0_1.md)、[Export Backend](../export/EXPORT_BACKEND_V0_1.md)。
- 配套契约：[Effects / Compositing Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有首批持久模型、JSON 边界、editing/history、Program/Preview/Export 行为与结果矩阵。

真实来源优先级：

```text
用户可观察效果结果          -> Effects R1h Product / Requirements
owner、依赖、compositor 边界 -> 本 Architecture + ADR-0004 / 0008 / 0009 / 0011
公开行为、格式与不变量       -> 配套 Effects Contract + 各领域 Contract
当前实际运行行为             -> 代码 + 测试结果
阶段状态与下一步             -> docs/PROJECT_CONTEXT.md
```

## 2. 目标、非目标与关键不变量

### 2.1 目标

1. transition / Clip Transform / Clip Opacity / blend mode / effect stack / mask / keyframe 的持久真相与身份归属。
2. 多层视频与 compositing 的语义 owner，以及 Preview 实时、Export 离线执行的边界与唯一性。
3. 固定处理顺序（有序 effect stack → Clip Transform → Clip Opacity / blend compositing）的唯一解释位置。
4. 首批可独立验收的完整用户闭环（编辑入口、Save/Reopen、Undo/Redo、dirty、Preview/Export 一致消费），以及原子切换与旧路线删除条件。
5. Effects 与 Color、Audio、Titles、Media、Timeline、AI 的交接边界。

### 2.2 非目标

- 公开 Python API、DTO、Protocol、enum、错误码的具体字段（由配套 Contract 与实现批次在 owner 内收口）。
- Project JSON 精确编码算法与迁移算法（由 format Contract 拥有）。
- 渲染库、GPU API、shader、线程、缓存、预渲染、proxy、资源预算或效果引擎选型。
- Qt Inspector / Timeline lane 的控件布局（由 Desktop UI Foundation 与 Timeline Rendering Architecture 拥有）。
- 首批之外的 transition 类型、blend mode、可动画参数、mask 形状、节点式合成、Track/Sequence master effect 或插件接口。

### 2.3 不得破坏的不变量

- Core Project 是每个标签的持久工程真相；UI、Inspector、Timeline lane、Preview frame、效果 runtime、缓存与 Export job 都不是第二份真相（`FXK-REQ-001`、`FXK-REQ-004`）。
- 同一冻结 Project、媒体 revision 与节目设置在 Program Preview 与 Export 中产生相同的已支持合成语义（`FXK-REQ-129`）。
- 未交付类型、参数、mask、插值或编辑入口不得显示为可用；未知值不得猜成最相近内置类型（`FXK-REQ-007`、`FXK-REQ-008`、`FXK-REQ-056`）。
- 缺失、失败、不支持或未知效果不得被静默跳过，或把旧 frame / 无效果画面冒充成功（`FXK-REQ-131`、`FXK-REQ-132`）。
- 所有持久值精确、可解释；工程真相不以 float 表达（`FXK-REQ-006`）。
- 每个持久 mutation 进入每标签单一线性 Project history 并准确影响 dirty；取消、失败或 stale 零副作用（`FXK-REQ-117`、`FXK-REQ-122`）。

## 3. 已核实事实与历史快照纠正

按当前代码、Git 与 Accepted Contract 核实；**R1h §21 的“当前来源或实际行为”列是早期（v0.2 / 有限 hard-cut / 单活动 runtime）实施快照，不是当前事实**，本架构不引用其作为设计依据：

| 事实 | 当前状态 | 依据 |
| --- | --- | --- |
| Project 真相 | 单 Project、单 Sequence、恰好一个 Timeline graph；`ProgramSettings` 拥有 edit rate 与 Canvas；唯一 `movix.project.v0.5` 生产 reader/writer | [Core §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md) |
| Clip/Element | `Clip` 聚合根持有有序 `elements`；每 Clip 至多一个视频 Element；Track 只有 `MEDIA` / `SUBTITLE` | [ADR-0008](../adr/0008-composite-clip-element-aggregate.md)、[Core §15.11](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md) |
| 视频节目语义 | 每个 segment 仍是**单** top-visible `ProgramVideoSpan`；多轨重叠合法但不合成 | [Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) |
| 执行窗口 | `ProgramExecutionWindow.video` 有序、**互不重叠**；不是同刻多层 | [Program §28.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) |
| Preview 执行 | decode / display transform / canvas fit 由 `movix._native.NativeVideoExecutor` 承担；Qt 只桥接呈现 | [Program §28.4](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[AV Preview §27](../app/AV_PREVIEW_COORDINATION_V0_1.md) |
| Export 消费 | 从同一 `ProgramEvaluationSuccess` 构建 plan；离线 backend 是 PyAV filtergraph，当前 top-visible、不合成 lower layer | [ExportPlan §6/§13](../export/EXPORT_PLAN_V0_1.md)、[Export Backend](../export/EXPORT_BACKEND_V0_1.md) |
| Editing / history | 每标签 `ProjectSession` 唯一拥有 Project/history/saved baseline/dirty/revision；复合 Clip operation 已在同一 history engine 内接线 | [Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md) |
| 多标签 | 多标签 Workspace / per-tab ProjectSession 已接线 | [Workspace Lifecycle](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |
| Python 依赖边 | `movix.media` 当前**不**导入 `movix.program`；`movix.app`/`movix.export` 是把 Program 纯值转成 media/native 请求的桥 | 根 `AGENTS.md`、`src/movix/media/`、`src/movix/app/_program_preview.py` |

仍真实存在的缺口：没有 transition / Transform / Opacity / blend / effect stack / mask / keyframe 的持久模型；Program 仍是单 top-visible；执行窗口与两端 backend 不表示同刻多层。

## 4. Owner、合法依赖方向与本地执行器

### 4.1 Python package 依赖边（根 `AGENTS.md` 唯一权威）

| package | 允许依赖 | 关键禁止 |
| --- | --- | --- |
| `movix.core` | 标准库 | 不依赖任何其他 `movix` 领域包 |
| `movix.editing` | `core` + 标准库 | 不依赖 program/media/app/export/Qt/PyAV |
| `movix.program` | `core` + 标准库 | **不依赖** media/preflight/app/export/Qt/PyAV/本地引擎 |
| `movix.media` | `core` + optional PyAV + optional 本地引擎 + 标准库 | **不依赖 program**/preflight/Qt/app/editing |
| `movix.preflight` | `core` + `program` + `media` 公共纯值 + 标准库 | 不依赖 app/export/Qt/PyAV/backend |
| `movix.app` | `core`/`editing`/`program`/`media` 公共 API + `preflight` 公共纯 API + `ui` 纯 Python | 不直接依赖 PyAV/PySide6 |
| `movix.export` | `core`/`program`/`media` 公共 API + `preflight` 公共纯 API；只在 backend 边界用 optional PyAV | 不依赖 app/editing/Qt |
| `movix.ui.qt` | `core`/`ui`/`app`/`media`/`export` 公共 API + PySide6；只在既有 adapter 边界用 optional PyAV | 不成为节目真相 |

因此 compositor 的执行归属只能是 `movix.media` 的本地执行边界（或其 optional 本地引擎），**不能通过让 `movix.media` 依赖 `movix.program` 来实现**。

### 4.2 本地 Rust 执行器职责

- owns：物理 decode session、display transform、按 Clip Transform 取样并裁切到 Canvas、**物理视频合成**、运行时调度/latest-wins/取消/有界缓存、音频 work 调度。
- 输入：由调用方传入的**纯值**（source binding/revision、精确 `source_range`、`display_transform`、`canvas_intent`、每层 `opacity`/`blend_mode`、exact PTS）。
- 不 owns：Project/Timeline/Track/Clip 结构、层选择、层顺序、节目时间映射、transition 进度、Program 参数含义。
- 不接收：Qt/PyAV 自持对象作为工程真相；Project/Program 类型作为可写状态。

### 4.3 Program 纯值到执行器的唯一入口

```text
movix.program (只读语义/执行窗口纯值)
        │  （program 不 import media/app/export）
        ▼
movix.app 适配器        movix.export 适配器        （两者可依赖 program + media）
        │                        │
        ▼                        ▼
movix.media 公共纯值 / 本地执行器（decode + display transform + Clip Transform + compose）
```

- **Preview**：`movix.app` 把 `ProgramExecutionWindow`（多层纯值）转成 media/native 请求；`movix.media`/`movix._native` 执行，Qt 只呈现。
- **Export**：`movix.export` 把同一 Program 语义转成 plan 层与 offline 合成请求；backend 消费，`movix.export` 不依赖 `movix.app`。
- 禁止反向：`movix.media` 不得 import `movix.program`；`movix.program` 不得 import `movix.media`；执行器不得回读 Project/Timeline 重算层。

## 5. 持久真相与身份

- **每种持久对象只在一个 graph-owned 位置拥有唯一真相**（ADR-0004 §3、ADR-0008）：
  - **Clip 固定属性**：Transform、Clip Opacity、blend mode 是 **Clip-owned** 固定值，不可添加/删除/重排，不进入 effect stack。每 Clip 至多一份。
  - **transition**：Timeline-owned 独立对象集合，稳定 ID + 精确 cut 引用（同一 Track 上无 gap/overlap 的相邻左/右 Clip）。
  - **effect stack**：Clip-owned 有序 entry 集合；每 entry 稳定 ID、类型、参数、`enabled`；只有 crop/blur/sharpen。
  - **mask**：至多一个，owner 是关联的 blur/sharpen entry。
  - **keyframe**：属于一个 Clip 的一个可动画参数，保存 Clip-local 精确时间、值与固定插值。
- 身份稳定：rename、settings 修改、Save/Save As、视图重建、Undo/Redo 都不改变上述 ID。
- ProgramSettings 不吸收上述内容；即使 Sequence-master effect 落地，也仍是 graph-owned 对象（ADR-0004 §4）。
- 每 Clip 仍至多一个视频 Element。**多层由多条 Media Track 各自持有视频 Clip 实现**，不由单 Clip 多视频 Element 实现；若未来需要单 Clip 多视频，必须以新 ADR 显式 supersede ADR-0008 并解决层序归属。

## 6. Program 语义与多层 compositing 归属

### 6.1 语义 owner

`movix.program` 是层序、transition 进度、参数含义与固定处理顺序的**唯一**解释者。它决定每个 Program 时刻存在哪些视觉层、其 bottom-to-top 顺序（`(track index, element index)` 升序，最后一项为顶层）、每层的 Clip-local 参数，以及平台无关 capability requirement。Program 不做像素运算、不 decode、不读写 Project/history。

### 6.2 从 top-visible 到有序多层（原子替换义务）

[Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 已声明：一旦 Core 加入 opacity/blend/mask/transition，必须在同一 program owner 与 Contract 内扩展，不得继续用 top-visible 冒充合成。本架构落实该扩展，并固定实施义务：

- `ProgramSegment` 的单一 `video` 被**有序视频层集合**取代；同一时刻允许多层重叠。
- segment 边界是 query 边界与所有层起止/层序变化的有序并集；相邻 segment 只在全部层 identity 与 affine source mapping 连续时合并。
- **实现时必须由 owner 在同一批内原子替换** [Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 与 [Program §28.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)（“窗口视频互不重叠”→“区间内有序层栈”），并同批替换 DTO、语言向量与全部 consumer；不得并存 top-visible-only 与多层两条产品路线、兼容字段或 fallback（ADR-0006）。
- 单层、Normal、opacity = 1 的层选择与源时间仍可沿用回归 oracle；画面必须以新默认原尺寸/裁切向量验收，不等同旧自动 fit。

### 6.3 capability requirement

Program 声明平台无关能力需求，consumer 各自提供 evidence：

| 输入 | 视频 requirement |
| --- | --- |
| 每个 unique exact Video source | `VIDEO_DECODE_EXACT_STREAM`（既有） |
| 单层默认 Transform、Normal、opacity = 1 | 仍需可执行默认原尺寸/裁切构图；具体 closed requirement 待复审，不可直接复用旧自动 fit 能力证明 |
| 任一静态 Transform 变更或层合成 | 必须有相应 Transform/合成能力 evidence；旧候选 `VIDEO_LAYER_COMPOSITE` 只覆盖层合成，不足以证明单层 Transform 可执行 |

consumer 缺少所需 evidence 时以既有 `CAPABILITY_UNSUPPORTED` / `CAPABILITY_UNKNOWN` 进入 `BLOCKED`；新 closed requirement 名称与触发谓词待 Contract 复审确定。Program 语义与层集合不因单端能力改变（ADR-0004 §11、`FXK-REQ-132`）。

### 6.4 固定处理顺序

stack → Transform → Opacity/blend。首批须交付静态 Transform 与 Opacity/Normal；stack 缺席时为恒等。默认 Transform 将源显示尺寸居中保持 1:1，大于 Canvas 时裁切；用户手动移动/等比缩放。后续批次按同一顺序插入，不改变已交付语义。

## 7. 物理合成路径决策（对照 ADR-0011）

### 7.1 决定

- **语义 owner 唯一**：`movix.program` 决定层集合、层顺序、源时间与合成参数；两个 backend 都不得重新选层或重算参数。
- **首批物理执行**：Preview 由本地执行器（`movix._native.NativeVideoExecutor` 扩展）执行合成；Export 由离线 PyAV backend 执行合成。两端都消费同一 Program 层集合与同一 owner 定义的合成语义。
- 这是**有界的 realtime/offline executor 分工**，不是长期双 compositor：见 §7.4 退出条件。

### 7.2 与 ADR-0011 / ADR-0004 的相容性论证（不依赖“成本低”或“共享向量”）

- ADR-0004 §10 明确：Program Monitor 与 Export **可以因 realtime/offline 能力不同得到不同的显式结果**，但共同消费同一节目语义与能力需求。实时与离线本就是两个 executor。
- ADR-0011 §6 明确：Preview 与 Export 消费**同一 Program execution semantics**；“Neither may independently choose contributions, source time, layer order, transition progress, or effect parameters.” 该禁令约束的是**语义选择**，不是物理实现数量。ADR-0011 §3 的“eventual shared executor owns video composition”是**迁移目标**，不是禁止在迁移期内由两个 consumer 各自执行。
- 因此，per-backend 合成**只有**在同时满足以下全部条件时才是相容的（缺一即不相容，见 §7.4）：
  1. `movix.program` 是唯一层选择/排序/参数解释者；backend 只执行收到的层；
  2. 共同颜色/取样阶段与可比较像素边界先经 Contract 复审锁定；当前 Preview bilinear RGB24 与 Export bicubic/BT.709 limited 不支持宣称完整画面逐字节等价；
  3. 无 fallback：任一端缺复审后确定的 Transform/合成能力 evidence 时 `BLOCKED`，不得静默丢层、换算法或退回旧自动 fit；
  4. 不存在第二产品路线或第二 Program 解释；
  5. 有明确的、可判定的迁移退出条件，使重复实现不得长期存在。

  这不是“没有双 owner”的宣称：本文明确承认存在**两个物理合成实现**；本文的结论是它们作为 realtime/offline executor 与 ADR-0004 §10 / ADR-0011 §6 相容，但只允许作为**限时迁移**存在。

### 7.3 真实过渡范围

| 维度 | 是否共享 | 说明 |
| --- | --- | --- |
| 层集合、层顺序、源时间、每层 Transform/opacity/blend | 共享（Program 唯一） | 两端逐值消费同一 Program 输出 |
| capability requirement 词汇与 preflight 子判定 | 共享（`movix.preflight`） | Transform/合成 evidence 两端各自提供；closed requirement 待复审 |
| 合成公式与舍入 | 规范化输入上的计算规则（待覆盖率复审） | 完整画面逐字节等价需另行统一颜色/取样阶段 |
| 物理 decode | 各自 | Preview 本地引擎；Export PyAV |
| display transform / canvas sampling | 各自（当前事实；待复审） | 旧自动 fit 将在 Program/consumer 同批替换；新的原尺寸/裁切与颜色/取样等价边界尚未锁定 |
| 物理 compositing 实现 | 各自（本批临时） | Preview native；Export PyAV |
| 输出封装 | 各自 | Preview→QImage；Export→PyAV encode/mux |

### 7.4 退出条件（硬性）

以下条件**先到者**触发 Export 合成实现必须原子切换到共享本地执行器并删除 PyAV 合成实现：

1. 共享本地执行器提供可用的离线合成边界（deterministic frame pull + exact PTS）之后的首个 Effects 批次；或
2. 首个需要组合多个合成语义（transition / effect stack / mask / keyframe）的批次开始之前。

若在该窗口内无法完成切换，**不得**继续扩展 per-backend 合成；必须先把本决定升级为 ADR-0011 的显式增量（Supersede 或以新 ADR 记录），说明为何长期共享执行器不能承载，而不是让重复实现默认长期化。

### 7.5 跨端等价验证

- 固定 fixture 上断言：层集合、层顺序、每层 identity/source_range、`opacity`/`blend_mode`、capability requirement 逐值相同。
- 固定规范化输入上的合成计算验证层序、覆盖率与舍入；完整输出逐字节断言需先固定两端共同的颜色/缩放/取样阶段，当前不得用合成向量代替最终画面证明。
- 扫描证明 backend 没有 Track/Clip 遍历或层重选路径。

### 7.6 被拒绝的替代方案

- **永久双 compositor**：拒绝。违反 ADR-0011 §3 的长期共享执行器方向，且无退出条件。
- **首批即强制共享执行器**：技术上可行，但要求 Export 视频 pipeline 从 PyAV filtergraph 迁移到本地执行器，属独立的大范围 cutover；本批选择限时 per-backend 迁移并以 §7.4 收口。若用户要求同批共享，应按 §7.4 直接执行共享接线，而不是保留双实现。

## 8. Preview 执行

- 执行窗口从“互不重叠的视频时间序列”扩展为“按区间划分的有序层栈”：每段携带自底向上的层，每层含 identity、source_range、静态 Transform、opacity、blend。
- 本地执行器在 Core display transform 后按 Clip 静态 Transform 布置每层；只在层实际覆盖的 Canvas 区域合成，大于 Canvas 的部分裁切；全部层无覆盖才以节目黑填充。
- 执行器只消费窗口纯值，不遍历 Track/Clip、不重算层序/参数。
- Qt 只桥接 `QImage` 与呈现区，不重做 transform/fit/compositing。
- 未提交草稿不改变 Program；stale/generation 旧结果不覆盖新 revision；失败不产生“无效果成功”画面（`FXK-REQ-130`、`FXK-REQ-131`）。
- 严格物理 present 门按 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 仍 `Deferred`；本架构不据此宣称已验收。

## 9. Export 消费

- Export 从同一 `ProgramEvaluationSuccess` 构建离线 plan；`RenderSegment` 的视频从单一 source 扩展为有序层集合，携带与 Preview 相同的层序与参数。
- 离线 backend 按同一固定顺序合成后再编码；不得重新选层、顺序或参数，不得删除已启用能力后继续（`FXK-REQ-132`）。
- 离线 backend 缺少复审后确定的 Transform/合成能力 evidence 时 preflight `BLOCKED`，不生成语义错误的“成功”文件。
- frozen job 只消费启动时冻结的 Project / 媒体 revision / 节目设置 / 合成意图；后续编辑、Undo/Redo、Save、切标签不改 active job（`FXK-REQ-135`、`FXK-REQ-136`）。
- Export 合成为 §7.4 限时实现；退出条件触发时必须切换到共享执行器。

## 10. 首批交付范围、真实 consumer、原子切换与删除条件

### 10.1 首批范围（B：完整用户闭环）

**首批修订目标：Clip-owned 静态 Transform + 静态 Opacity + Normal 多层视频合成**，须具备用户可提交、可保存重开、可撤销且 Preview/Export 一致的完整闭环；下列 B 旧清单仅在本增量下解读：

- 默认保持原始显示尺寸居中，小素材不放大，大素材由 Canvas 裁切；用户可在 Program Monitor 的越界构图框拖动/等比缩放，也可在设置面板精确设置同一 Transform。框/手柄仅可越出 Canvas、不可越出应用窗口；监看视图缩放是 session-only。
- 层外区域没有该层的颜色/opacity，须透出下层；最终无层覆盖处是节目黑底。
- 精确 Transform 数值、v0.6 持久编码、edge coverage 与跨端颜色/取样验收在配套 Contract 复审收口前不得实施。

- 每个含视频 Element 的 Clip 拥有持久 `opacity`（精确有理数 [0,1]，默认 1）与 `blend_mode`（closed token，首批唯一值 `normal`）。
- 存在**真实用户编辑入口**（见 Contract §9）：用户可提交一次 opacity（及 blend）变更，经 app command → editing transaction → 统一 history 落地。
- Save/Reopen 完整恢复；Undo/Redo 精确恢复；dirty 与 saved baseline 一致。
- Preview 与 Export 一致消费同一层语义。
- 每个 Project/标签独立；多标签隔离；迟到结果丢弃。

### 10.2 首批非目标

effect stack（crop/blur/sharpen）、mask、Multiply/Screen/Overlay、transition（Cross Dissolve 与单侧 Fade）、keyframe / animation、Color 校色、Titles/Graphics/Captions、音频效果或 crossfade、节点式合成、Track/Sequence master effect、插件/SDK、单 Clip 多视频 Element。

### 10.3 全部真实 consumer（同批原子接线，缺一不算完成）

| owner | 必须消费/改变 |
| --- | --- |
| `movix.core` | Clip-owned 静态 Transform 与合成参数、校验、精确值表示 |
| Project JSON format | 唯一 v0.6 reader/writer；旧 schema 拒绝 |
| `movix.compiler` | 由 Core 构造默认 `normal`/1 的合法 v0.6 Clip |
| `movix.editing` | 静态 Transform 与 Opacity/Normal 编辑；同一 history engine |
| `movix.app` | Command id/payload、Router、effect executor、per-tab session、UI intent 路径 |
| `movix.ui.qt` | Program Monitor 越界构图框与设置面板的真实编辑入口 + Preview 呈现 |
| `movix.program` | 有序多层 segment、每层 Transform/Opacity/Blend 参数、复审后的能力 requirement |
| `movix.media`（本地执行器） | Preview 物理合成；只消费纯值，不 import program |
| `movix.preflight` | 复审后的 Transform/合成 evidence 子判定（两端） |
| `movix.export` | plan 层集合、离线 backend 合成、preflight |
| fixtures / examples / smoke / vectors | 重建为 v0.6 与多层语义 |

### 10.4 原子切换点

1. **格式切换**：v0.6 唯一 reader/writer 上线；`ProjectStorage`/`ProjectSession`/Compiler/fixture/example/smoke 同批切换；旧 schema 拒绝。
2. **Program 语义切换**：有序多层 DTO、执行窗口、Preview 适配器、Export plan、语言向量同批切换；删除 top-visible-only 选择路径。
3. **合成执行切换**：Preview 本地执行器与 Export 离线 backend 同批具备复审后的 Transform/合成能力；两端按锁定的像素阶段验证等价。
4. **编辑入口切换**：真实 UI 入口 + command/history 同批可用；不得先上假按钮。

### 10.5 旧路线删除条件

- v0.6 成为唯一 reader/writer 且全部 fixture/example/smoke 重建后，删除 v0.5 reader/writer 与 v0.5 fixture。
- Program 多层与全部 consumer 切换后，删除单 `video` `ProgramSegment`、top-visible-only 选择路径、自动 fit 作为节目默认构图的路径、ExportPlan §6 的 lower-layer 忽略语义与相关旧向量。
- §7.4 退出条件触发后，删除 Export PyAV 合成实现（若已切换到共享执行器）。
- 全程不得保留兼容 reader、migration、fallback、双 writer 或双产品路线（ADR-0006）。

### 10.6 需重建的正式 fixture / example / smoke 输入（实施盘点）

按当前仓库核实，v0.6 切换同批重建、**不得覆盖用户工程**：

- 正式 fixture：`tests/fixtures/media/*.movix.json`（10 份，含 `preview_project`、`preview_hard_cut_project`、`preview_anamorphic_project`、`audio_only_project`、`independent_audio_project`、`multi_audio_project`、linked/unlinked 等）、`tests/manual_smoke/2026-09-07/evidence/linked-track*.movix`，以及其生成脚本 `tests/fixtures/media/generate_project_fixtures.py`。
- language vectors：`tests/vectors/program_semantics/v0_1/pse_*.json`、`tests/vectors/export_plan/v0_1/basic_program.json`、`tests/vectors/preview_video/v0_1/frame_selection.json` 及其 generator。
- example：`examples/simple_plan_to_project.py`。
- smoke 文档中登记的本地工程输入（`tests/fixtures/media/*.movix.json` 派生项）。
- **受保护用户工程 `test/测试用/test02.movix` 不得覆盖或迁移**；它由用户在正式入口人工验证时自行处理。

盘点结果与重建清单由实现批次负责；本设计只登记边界，不列出可提交文件白名单。

### 10.7 后续批次依赖顺序

```text
1. 首批：静态 Transform + 静态 Opacity + Normal 多层合成完整闭环；精确值、持久格式、两端消费与像素边界必须在实施前同步收口
2. transition 家族：复用首批的层语义与合成，新增 transition 身份/handles/进度
3. effect stack + mask：Clip-owned entry 与关联 mask，按固定顺序执行
4. keyframe：为 Transform / Opacity 增加 Clip-local 动画与插值
5. 其余 blend mode 与更复杂编辑入口：逐项受控扩展
```

### 10.8 验证范围

- **聚焦（复审后）**：Core 静态 Transform/Opacity 值校验与 no-op；v0.6 完整 codec round-trip 和旧 schema 拒绝；editing/真实 UI 两入口同一事务、Undo/Redo/stale/dirty；Program 原尺寸/裁切/层外透明向量；Preview offscreen semantic Driver 与 Export frozen/preflight；跨端仅按复审锁定的像素阶段比较。
- **全量**：`python -m pytest`（含 offscreen UI）。
- **人工（DEFERRED）**：正式 Windows `movix` 入口 GUI smoke；Preview 严格 present / surface interval 门（ADR-0011）仍 `Deferred`，不因本设计或 offscreen 通过而视为通过。

## 11. 风险与缓解

- **两端合成实现分叉**：§7.4 硬退出条件；规范化输入上的合成向量，待共同像素阶段确定后再验证最终输出；backend 重选扫描。
- **Program/执行窗口破坏性切换**：按 ADR-0006 同批替换全部 consumer 与语言向量，删除旧路线，不保留兼容字段。
- **Export 迁移量**：§7.4 限定窗口；若无法在窗口内切换，升级 ADR-0011 而不是默认长期化。
- **Transform 精确值及像素边界待收口**：首批已包含静态 Transform；需定义 source PAR 后的 1:1 单位、中心锚点、位置/缩放合法范围、边界像素覆盖/滤镜、v0.6 格式与 Preview/Export 共同比较阶段，不能引用旧自动 fit/单层逐像素等价作为 oracle。
- **Color 未实现**：首批不新增颜色参数，沿用既有 BT.709 输出契约与既有 missing/conflicting 颜色阻塞政策（`FXK-REQ-059`、`FXK-REQ-139`）；不重建 Color。

## 12. 复审结论

- **待复审的边界**：ADR-0008 的多层经多 Track 表达、Program §8.3 已预期扩展、ADR-0004 §10 / ADR-0011 §6 支持 realtime/offline executor 分离、ADR-0006 支持 v0.6 破坏性切换；但 Program §11 的当前自动 fit/无裁切与新构图目标不一致，须在同一实施批替换。
- 首批已确认 Clip 归属与 schema 切换方向；本设计保留 compositor 路径（§7）及原子接线边界，原 Opacity-only 首批范围被静态 Transform 增量替换，待重新复审。
- **当前复审结论**：新增静态 Transform 与默认裁切后，旧的“无剩余待用户决定项/Accepted”不再适用；本架构及配套 Contract 进入待复审。下一门是固定精确构图与跨端规范化像素阶段，再重新审核首批范围与验收。

## 13. 已核实的替代边界

- 不把 effect/transition/opacity/blend 放进 ProgramSettings：违反 ADR-0004 §4。
- 不用单 Clip 多视频 Element 实现多层：违反 ADR-0008 P1 = A。
- 不让 `movix.media` 依赖 `movix.program`：违反根依赖边；Program 纯值由 app/export 适配器传入执行器。
- 不用 Qt/PyAV/GPU 对象作为效果真相或跨层共享状态：违反 ADR-0004 §12。
- 不永久保留双 compositor，也不做“Preview 静默 bypass 而 Export 执行”或反之（`FXK-REQ-132`、ADR-0011 §3）。
