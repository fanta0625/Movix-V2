# Movix v2 Effects / Compositing / Keyframes 长期架构 v0.1

## 1. 状态、范围与真实来源

- 架构版本：`movix.effects-compositing.v0.1`。
- 状态：**Accepted；静态 Transform / Opacity / Normal/Multiply/Screen/Overlay 多层合成、Cross Dissolve / Fade 转场、有序 Crop/Blur/Sharpen effect stack 与静态 mask 已接线，按用户授权采用自动化产品验收，证据与边界见 §12**。owner/依赖、首批范围、静态 Transform 表示、转场加权组、effect 执行阶段、共享 compositor 与原子接线边界已收口。首次 compositing 切换引入于 v0.6，当前唯一格式为 v0.9（v0.9 增加 Clip-owned effect stack）；历史切换步骤不重新建立旧 reader。`Accepted` 不表示完整 Effects 产品或发布完成；颜色归一化统一不在本批范围。
- 直接产品来源：[Effects / Compositing / Keyframes R1h](../product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md)（`FXK-REQ-001`–`FXK-REQ-143`、`FXK-SC-001`–`FXK-SC-041`），尤其 `FXK-REQ-053A`–`FXK-REQ-053D`、`FXK-SC-011A`。
- 上位长期决定：[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)（Sequence 聚合、统一 Program 语义、graph-owned 节目对象、consumer preflight 与 realtime/offline 执行分离）、[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)（Clip 聚合根、每 Clip 至多一个视频 Element、层序 = Track 顺序 + Element 顺序）、[ADR-0009](../adr/0009-local-rust-engine-and-ai-relay-boundary.md)（本地 Rust 共享引擎长期方向）、[ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)（执行窗口、`movix.program` 唯一语义、compositor 长期归共享本地执行器）、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)（首次发布前破坏性兼容政策）。
- 相关 Accepted Architecture：[Sequence / Program 长期架构](MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md)。
- 当前模型、语义与执行来源：[Core §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Program §8/§11/§26/§27/§28](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[Project JSON v0.9](../formats/PROJECT_JSON_V0_9.md)、[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)、[AV Preview §27](../app/AV_PREVIEW_COORDINATION_V0_1.md)、[ExportPlan §13](../export/EXPORT_PLAN_V0_1.md)、[Export Backend](../export/EXPORT_BACKEND_V0_1.md)。
- 配套契约：[Effects / Compositing Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有首批持久模型、JSON 边界、editing/history、Program/Preview/Export 行为、像素阶段与结果矩阵。两文档共同约束当前实现；验收采用方式与未覆盖项见 §12。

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
3. 固定处理顺序（有序 effect stack → Clip Transform → Clip Opacity / blend compositing）的唯一解释位置，以及与之配套的唯一像素阶段顺序。
4. 首批可独立验收的完整用户闭环（编辑入口、Save/Reopen、Undo/Redo、dirty、Preview/Export 一致消费），以及原子切换与旧路线删除条件。
5. Effects 与 Color、Audio、Titles、Media、Timeline、AI 的交接边界。

### 2.2 非目标

- 公开 Python API、DTO、Protocol、enum、错误码的具体字段（由配套 Contract 与实现批次在 owner 内收口）。
- Project JSON 精确编码算法与迁移算法（由 format Contract 拥有）。本架构不提出 v0.6 reader。
- 渲染库、GPU API、shader、线程、缓存、预渲染、proxy、资源预算或效果引擎选型。
- Qt Inspector / Timeline lane 的控件布局（由 Desktop UI Foundation 与 Timeline Rendering Architecture 拥有）。
- 首批之外的 transition 类型、自定义 blend、可动画参数、mask 形状、节点式合成、Track/Sequence master effect 或插件接口。已交付 Cross Dissolve / Fade From Color / Fade To Color、Crop/Blur/Sharpen + Rectangle/Ellipse mask、Transform/Opacity 的 Clip-local keyframe 模型，以及 Normal/Multiply/Screen/Overlay 的 Clip-owned blend mode；Program/Preview/Export 共用同一求值与 Inspector/Timeline lane 编辑入口。仍不含自定义 blend、自由 mask、mask 动画与节点图。

### 2.3 不得破坏的不变量

- Core Project 是每个标签的持久工程真相；UI、Inspector、Timeline lane、Preview frame、效果 runtime、缓存与 Export job 都不是第二份真相（`FXK-REQ-001`、`FXK-REQ-004`）。
- 同一冻结 Project、媒体 revision 与节目设置在 Program Preview 与 Export 中产生相同的已支持合成语义（`FXK-REQ-129`）。
- 未交付类型、参数、mask、插值或编辑入口不得显示为可用；未知值不得猜成最相近内置类型（`FXK-REQ-007`、`FXK-REQ-008`、`FXK-REQ-056`）。
- 缺失、失败、不支持或未知效果不得被静默跳过，或把旧 frame / 无效果画面冒充成功（`FXK-REQ-131`、`FXK-REQ-132`）。
- 所有持久值精确、可解释；工程真相不以 float 表达（`FXK-REQ-006`）。
- 每个持久 mutation 进入每标签单一线性 Project history 并准确影响 dirty；取消、失败或 stale 零副作用（`FXK-REQ-117`、`FXK-REQ-122`）。
- 层外区域不因该层填黑而遮挡下层；只有全部层未覆盖处才使用节目黑背景（`FXK-REQ-053D`）。
- 完整画面逐字节等价不是承诺：可逐字节比较的是共享 compositor 的 Canvas RGB24；编码/显示阶段单独以有界容差验证（Contract §6.6）。

## 3. 已核实事实与历史快照纠正

按当前代码、Git 与 Accepted Contract 核实；**R1h §21 的“当前来源或实际行为”列是早期实施快照，不是当前事实**，本架构不引用其作为设计依据：

| 事实 | 当前状态 | 依据 |
| --- | --- | --- |
| Project 真相 | 单 Project、单 Sequence、恰好一个 Timeline graph；`ProgramSettings` 拥有 edit rate 与 Canvas；唯一 `movix.project.v0.9` 生产 reader/writer | [Core §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、[Project JSON v0.9](../formats/PROJECT_JSON_V0_9.md) |
| Clip/Element | `Clip` 聚合根持有有序 `elements`；每 Clip 至多一个视频 Element；Track 只有 `MEDIA` / `SUBTITLE`；`Clip` 无任何 compositing / transform 字段 | [ADR-0008](../adr/0008-composite-clip-element-aggregate.md)、[Core §15.11](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)、`src/movix/core/_clip.py` |
| 视频节目语义 | 每个 segment 仍是**单** top-visible `ProgramVideoSpan`；多轨重叠合法但不合成 | [Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、`src/movix/program/_element_evaluation.py::select_visible_video` |
| 执行窗口 | `ProgramExecutionWindow.video` 有序、**互不重叠**；不是同刻多层 | [Program §28.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、`src/movix/program/execution_window.py` |
| Source geometry | Core `VideoStream` 持久 `VideoDisplayTransform`（mirror + rotation），**不**持久 coded raster / source PAR；PAR 是 admission 取得的资源事实 | [Program §11.2](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、`src/movix/core/models.py`、`src/movix/app/_program_preview.py` |
| Preview 构图 | decode / display transform / canvas **fit**/center/black 由 `movix._native.NativeVideoExecutor` 承担；当前是自动 fit（`scale = min(...)`），非原尺寸/裁切 | `native/movix_native/src/executor.rs::canvas_layout`、`compose_canvas_frame` |
| Export 构图 | PyAV filtergraph `hflip`/`transpose` → `scale=bicubic` → `setsar=1` → `pad=black` → `colorspace=bt709 tv` → `format`；当前自动 fit，单源 top-visible，非方形 Canvas PAR 在 plan 层以 `export_preset_unsupported` 拒绝 | `src/movix/export/_pyav_backend.py::_FrameTransformer`、`planning.py::_canvas_preset` |
| Editing / history | 每标签 `ProjectSession` 唯一拥有 Project/history/saved baseline/dirty/revision；复合 Clip operation 已在同一 history engine 内接线 | [Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md) |
| 多标签 | 多标签 Workspace / per-tab ProjectSession 已接线 | [Workspace Lifecycle](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) |
| Python 依赖边 | `movix.media` 当前**不**导入 `movix.program`；`movix.app`/`movix.export` 是把 Program 纯值转成 media/native 请求的桥 | 根 `AGENTS.md`、`src/movix/media/`、`src/movix/app/_program_preview.py` |

仍真实存在的缺口：没有 transition / Transform / Opacity / blend / effect stack / mask / keyframe 的持久模型；Program 仍是单 top-visible；执行窗口与两端 backend 不表示同刻多层；两端构图都是自动 fit。本架构的 §6–§10 是对这些缺口的受控扩展，不改变 §2.3 的不变量。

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

- owns：物理 decode session、Core display transform、按 Clip Transform 布置每层、边取样边裁切到 Canvas、**唯一共享物理视频合成**（`movix.media` 公共纯值入口包装的同一编译实现，Preview 与 Export 同批消费）、运行时调度/latest-wins/取消/有界缓存、音频 work 调度。
- 输入：由调用方传入的**纯值**（每层 source binding/revision、精确 `source_range`、`display_transform`、`ClipTransform`、`opacity`、`blend_mode`、source pixel aspect、exact PTS，以及 `canvas_intent`）。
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
  - **Clip 固定属性**：Transform、Clip Opacity、blend mode 是 **Clip-owned** 固定值，不可添加/删除/重排，不进入 effect stack。每 Clip 至多一份，身份由 `clip.id` 唯一确定。
  - **transition**：Timeline-owned 独立对象集合，稳定 ID + 精确 cut 引用（同一 Track 上无 gap/overlap 的相邻左/右 Clip）。
  - **effect stack**：Clip-owned 有序 entry 集合；每 entry 稳定 ID、类型、参数、`enabled`；只有 crop/blur/sharpen。
  - **mask**：至多一个，owner 是关联的 blur/sharpen entry。
  - **keyframe**：属于一个 Clip 的一个可动画参数，保存 Clip-local 精确时间、值与固定插值。
- 身份稳定：rename、settings 修改、Save/Save As、视图重建、Undo/Redo 都不改变上述 ID。Clip compositing 没有独立 ID，它随宿主 Clip 身份。
- ProgramSettings 不吸收上述内容；即使 Sequence-master effect 落地，也仍是 graph-owned 对象（ADR-0004 §4）。
- 每 Clip 仍至多一个视频 Element。**多层由多条 Media Track 各自持有视频 Clip 实现**，不由单 Clip 多视频 Element 实现；若未来需要单 Clip 多视频，必须以新 ADR 显式 supersede ADR-0008 并解决层序归属。

## 6. Program 语义与多层 compositing 归属

### 6.1 语义 owner

`movix.program` 是层序、transition 进度、参数含义与固定处理顺序的**唯一**解释者。它决定每个 Program 时刻存在哪些视觉层、其 bottom-to-top 顺序（`(track index, element index)` 升序，最后一项为顶层）、每层的 Clip-local 静态参数，以及平台无关 capability requirement。Program 不做像素运算、不 decode、不读写 Project/history。

### 6.2 从 top-visible 到有序多层（原子替换义务）

[Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 已声明：一旦 Core 加入 opacity/blend/mask/transition，必须在同一 program owner 与 Contract 内扩展，不得继续用 top-visible 冒充合成。本架构落实该扩展，并固定实施义务：

- `ProgramSegment` 的单一 `video` 被**有序视频层集合**取代；同一时刻允许多层重叠。每层携带 identity、`timeline_range`、`source_range`、`conform` 与 Clip-local 静态 `ClipTransform` / `opacity` / `blend_mode`。
- segment 边界是 query 边界与所有层起止/层序变化的有序并集；相邻 segment 只在全部层的 identity、affine source mapping 连续且 `ClipTransform`/`opacity`/`blend_mode` 逐值相同时合并。
- **实现时必须由 owner 在同一批内原子替换** [Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 与 [Program §28.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)（“窗口视频互不重叠”→“区间内有序层栈”），并同批替换 DTO、语言向量与全部 consumer；不得并存 top-visible-only 与多层两条产品路线、兼容字段或 fallback（ADR-0006）。
- 单层、Normal、identity Transform、opacity = 1 的层选择与源时间仍可沿用回归 oracle；画面必须以新默认原尺寸/裁切向量验收，不等同旧自动 fit。

### 6.3 固定处理顺序

```text
有序 effect stack -> Clip Transform -> Clip Opacity / blend compositing
```

首批 stack 缺席（恒等），实际执行 Clip Transform 与 opacity/Normal 合成。默认 Transform 将源显示尺寸居中保持 1:1，大于 Canvas 时裁切；用户手动移动/等比缩放/旋转。后续批次按同一顺序插入，不改变已交付语义。数值范围、单位、锚点与规范化由配套 Contract §3 拥有。

### 6.4 capability requirement

Program 声明平台无关能力需求，consumer 各自提供 evidence：

| 输入 | 视频 requirement |
| --- | --- |
| 每个 unique exact Video source | `VIDEO_DECODE_EXACT_STREAM`（既有） |
| 每个 unique exact Video source 的 sample conform | `VIDEO_SAMPLE_CONFORM`（既有） |
| 每个 unique exact Video source 的 Core display transform | `VIDEO_DISPLAY_TRANSFORM`（既有） |
| 每个 unique exact Video source 的静态 Clip Transform（含默认 identity） | **`VIDEO_CLIP_TRANSFORM`**，逐值携带该层的 `ClipTransform`；替换旧 `VIDEO_CANVAS_FIT` |
| 任一求值 instant 存在 ≥2 个重叠视频层，或任一视频层 `opacity < 1`，或任一视频层 `blend_mode != normal` | **`VIDEO_LAYER_COMPOSITE`**（无参数；覆盖 Normal/Multiply/Screen/Overlay 的共享合成路径） |
| 任一 success | `BLACK_CANVAS_BACKGROUND`（既有） |
| full/range 相邻 segment 的层 identity/source 改变 | `VIDEO_HARD_CUT`（既有） |

- 旧 `VIDEO_CANVAS_FIT` 随本批删除：默认原尺寸/裁切与旧自动 fit 是不同节目语义，不能复用旧能力证明。
- `VIDEO_LAYER_COMPOSITE` 不能遗漏**单层移动/缩放/旋转**：单层非 identity Transform 仍至少需要 `VIDEO_CLIP_TRANSFORM`；只有 ≥2 层或 opacity<1 才额外要求 `VIDEO_LAYER_COMPOSITE`。
- consumer 缺少所需 evidence 时以既有 `CAPABILITY_UNSUPPORTED` / `CAPABILITY_UNKNOWN` 进入 `BLOCKED`；Program 语义与层集合不因单端能力改变（ADR-0004 §11、`FXK-REQ-132`）。
- 同时可执行的视频层数不是 Program 语义的一部分，也不设固定产品层数上限；consumer evidence 声明共享 compositor 的确定性执行资源预算，preflight 按冻结窗口的 canvas 显示光栅与每层源栅格/PAR 计算具体 instant 工作集，超过预算时 typed `BLOCKED`，不得静默丢弃层或降级。

## 7. 物理合成路径决策（对照 ADR-0011）

### 7.1 决定

- **语义 owner 唯一**：`movix.program` 决定层集合、层顺序、源时间与合成参数；任何执行端都不得重新选层或重算参数。
- **单一共享物理 compositor**：`movix.media` 本地边界提供一个纯值入口“规范化有序层栅格 + 参数 + canvas 几何 -> 最终 Canvas RGB24”，并只保留一份编译实现。Preview（`NativeVideoExecutor` 内部）与 Export（PyAV decode 后经 `movix.media` 公共 API）**同批消费同一实现**；Export 只保留自身 decode/encode/mux owner。
- **旧双实现选择已替换**：Preview 的 `native/movix_native/src/executor.rs` 与 Export 经 `movix.media.compose_program_canvas_layers` 共用 `compositor.rs`；Export 只保留 PyAV decode/颜色归一化/encode/mux。共享离线纯值入口已有真实生产 consumer；没有 per-backend 第二 compositor。
- **代价与退出条件**：Export 从自持 FFmpeg filtergraph 合成改为调用共享 compositor，离线每帧多一次 Python↔native 纯值边界与 RGB24 缓冲拷贝；成本由离线预算与 `movix.media` 公共入口承担并可测。首个需要组合多个合成语义（transition/effect stack/mask/keyframe）的批次前，共享 compositor 必须已承载该批次语义；若不能，按 §7.4 升级 ADR-0011，而不是恢复第二 compositor。

### 7.2 与 ADR-0011 / ADR-0004 的相容性论证

- ADR-0004 §10 允许实时/离线因能力不同得到不同显式结果，但要求共同消费同一节目语义与能力需求。共享 compositor 同时满足“同一语义 + 同一物理合成实现”，比 ADR-0004 的下限更严格。
- ADR-0011 §6 要求 Preview 与 Export 消费同一 Program execution semantics 且不得各自选择层/源时间/顺序/参数；共享 compositor 由 Program 纯值驱动，执行端不重选。
- ADR-0011 §3 的共享合成目标已对**合成**一项接线：decode 仍是 realtime native vs offline PyAV 的分工，合成使用同一编译实现。

### 7.3 真实过渡范围

| 维度 | 是否共享 | 说明 |
| --- | --- | --- |
| 层集合、层顺序、源时间、每层 Transform/opacity/blend | 共享（Program 唯一） | 两端逐值消费同一 Program 输出 |
| capability requirement 词汇与 preflight 子判定 | 共享（`movix.preflight`） | `VIDEO_CLIP_TRANSFORM`/`VIDEO_LAYER_COMPOSITE` evidence 两端各自提供 |
| display transform + PAR 几何 + Clip Transform + 取样 + 边缘 alpha + Normal 合成 + 单次舍入 | **共享（同一编译 compositor）** | `movix.media` 公共纯值入口；Preview 内部与 Export 同批调用 |
| 输入颜色归一化到 BT.709 RGB24 | 各自解码实现（本批不统一） | native swscale vs PyAV；只承诺相同归一化输入 -> 相同 Canvas RGB24。跨端颜色归一化统一与 Preview 颜色政策属 Color 工作范围（`COLR-REQ-014`/`015`/`017`/`035`/`049`），本批不实现、不迁移、不声明跨端颜色一致（见 Contract §6.6） |
| 物理 decode | 各自 | Preview 本地引擎；Export PyAV |
| 输出封装 | 各自 | Preview→QImage（RGB24）；Export→PyAV encode/mux（BT.709 limited） |

### 7.4 退出条件与当前接线

旧条件是“共享本地执行器提供可用的离线合成边界后，Export 合成必须原子切换并删除 PyAV 合成实现”。当前已实现的共享 compositor 纯值入口就是该边界：它消费纯值有序层栅格与精确样本，返回确定性的最终 Canvas RGB24。因此：

1. **接线与删除已完成**：Preview 与 Export 均消费共享 compositor，Export filtergraph 合成与旧 native 自动 fit 构图已删除；真实消费及删除回归见 `tests/export/test_shared_compositor_consumption.py`，像素行为见 `tests/media/test_program_canvas_compositor.py`。该代码结论不关闭正式 GUI 与严格物理 present 门。
2. 首个需要组合多个合成语义（transition / effect stack / mask / keyframe）的批次开始前，共享 compositor 必须扩展承载该批次语义；若不能，按 ADR-0011 显式增量处理，而不是恢复 per-backend 合成。

若实现阶段发现共享 compositor 无法在两端交付（例如 Export 无法在 decode 后构造归一化输入），必须停止该切换并升级 ADR-0011，不得静默保留两套合成。

### 7.5 跨端等价验证

- 固定 fixture 上断言：层集合、层顺序、每层 identity/source_range、`ClipTransform`、`opacity`、`blend_mode`、capability requirement 逐值相同。
- 两端以相同归一化 RGB24 层栅格与参数调用同一共享 compositor，逐字节断言 **Canvas RGB24** 相等；同时验证默认原尺寸、超界裁切、层外透出、手动等比缩放/任意角旋转的边缘 alpha 与单次舍入。
- 编码/显示阶段（RGB24→yuv420p→H.264；RGB24→QImage）以有界容差单独验证，不并入逐字节门。
- 扫描证明 backend 没有 Track/Clip 遍历、层重选或第二合成路径。

### 7.6 被拒绝的替代方案

- **永久或限时双 compositor**：拒绝。本设计拟采用共享纯值 compositor 路线；实施核实可行后不发生双 compositor。
- **强制迁移 Export 全部 decode/encode/task owner 到本地执行器**：拒绝。超出共享合成本身且非必要；Export 保留 PyAV decode/encode/mux，只把合成委托给共享 compositor。
- **在 Preview 静默只显示顶层而 Export 合成**（或反之）：拒绝。违反 `FXK-REQ-132`。
- **用精确有理数中间值 + 任意角仿射**：拒绝。sin/cos 一般非有理数；持久值精确与物理取样浮点是两层，见 Contract §6.4/§6.5。

## 8. Preview 执行

- 执行窗口从“互不重叠的视频时间序列”扩展为“按区间划分的有序层栈”：每段携带自底向上的层，每层含 identity、source_range、`ClipTransform`、opacity、blend。窗口提供“某时刻的有序层样本 tuple”，不再只返回单个 top-visible 样本。
- 本地执行器在 Core display transform 后按 Clip 静态 Transform 布置每层；只在层实际覆盖的 Canvas 区域合成，大于 Canvas 的部分裁切；全部层无覆盖才以节目黑填充。
- 执行器只消费窗口纯值，不遍历 Track/Clip、不重算层序/参数。
- native decoder 以物理 source 验证资源，以精确 source/Program 时间偏移与 playback/prewarm lane 隔离连续游标；同源错位重叠不再共用一个来回 seek 的游标。工作集回收、promotion 转交和预算由 Contract §7.2 拥有；Program、transport、音频与 Qt owner 不变。
- 一个权威 Preview 帧需求携带**该时刻全部有序层**；任一层失败使整个帧失败并指出失败层，不得降级为“只显示下层成功”。帧需求身份、每层 revision/binding、取消/latest-wins/cache 预算由 Contract §7 拥有。
- Qt 只桥接 `QImage` 与呈现区，不重做 transform/fit/compositing；Program Monitor 的越界编辑框是 session-only 的呈现与 intent，不进入节目像素。
- 未提交草稿不改变 Program；stale/generation 旧结果不覆盖新 revision；失败不产生“无效果成功”画面（`FXK-REQ-130`、`FXK-REQ-131`）。
- 严格物理 present 门按 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 仍 `Deferred`；本架构不据此宣称已验收。

## 9. Export 消费

- Export 从同一 `ProgramEvaluationSuccess` 构建离线 plan；`RenderSegment` 的视频从单一 source 扩展为有序层集合，携带与 Preview 相同的层序与参数。
- 离线 backend 按同一固定顺序（Contract §6.4）合成后再编码；不得重新选层、顺序或参数，不得删除已启用能力后继续（`FXK-REQ-132`）。
- 离线 backend 保留 PyAV decode/encode/mux owner：decode 后按归一同颜色政策转为 RGB24，调用 `movix.media` 公共共享 compositor（§7.1）得到 Canvas RGB24，再 `format`/`colorspace` 转 yuv420p BT.709 limited 编码。缺共享 compositor 或 `format`/`colorspace` evidence 时 preflight `BLOCKED`，不生成语义错误文件。
- 非方形 Canvas PAR 仍按现有 Export 契约在 plan 层以 `export_preset_unsupported` 拒绝；Preview 继续支持非方形 Canvas PAR。
- frozen job 只消费启动时冻结的 Project / 媒体 revision / 节目设置 / 合成意图；后续编辑、Undo/Redo、Save、切标签不改 active job（`FXK-REQ-135`、`FXK-REQ-136`）。
- Export 合成已使用共享 compositor（§7.4），不再是 per-backend 限时实现。

## 10. 首批交付范围、真实 consumer、原子切换与删除条件

本节 v0.6/schema 重建步骤记录首次 compositing cutover；该切换已完成，当前唯一格式由 v0.9 Contract 拥有。后续静态控件与 bugfix 不重复该历史切换或迁移用户工程。

### 10.1 首批范围（B：完整用户闭环）

**首批目标：Clip-owned 静态 Transform（position/scale/rotation）+ 静态 Opacity + Normal 多层视频合成**，须具备用户可提交、可保存重开、可撤销且 Preview/Export 一致的完整闭环：

- 默认保持原始显示尺寸居中，小素材不放大，大素材由 Canvas 裁切；用户可在 Program Monitor 的越界构图框拖动/等比缩放/（设置面板）旋转，也可在设置面板精确设置同一 Transform。框/手柄仅可越出 Canvas、不可越出应用窗口 Preview 编辑区域；监看视图缩放是 session-only。
- 层外区域没有该层的颜色/opacity，须透出下层；最终无层覆盖处是节目黑底。
- 每个含视频 Element 的 Clip 拥有持久 `ClipCompositing`（精确有理数 opacity [0,1] 默认 1、closed blend token 首批唯一值 `normal`、唯一 `ClipTransform`）。
- 存在**真实用户编辑入口**（见 Contract §9）：用户可提交一次 Transform 或 opacity 变更，经 app command → editing transaction → 统一 history 落地。
- Save/Reopen 完整恢复；Undo/Redo 精确恢复；dirty 与 saved baseline 一致。
- Preview 与 Export 共享同一合成实现；在 Canvas RGB24 阶段逐字节一致，编码/显示阶段一致性以有界容差验证。
- 每个 Project/标签独立；多标签隔离；迟到结果丢弃。

### 10.2 首批非目标

自定义 blend、自由形状 / 多 mask / 跟踪 / mask 动画、Color 校色、Titles/Graphics/Captions、音频效果或 crossfade、节点式合成、Track/Sequence master effect、插件/SDK、单 Clip 多视频 Element。

### 10.3 全部真实 consumer（同批原子接线，缺一不算完成）

| owner | 必须消费/改变 |
| --- | --- |
| `movix.core` | `ClipCompositing`/`ClipTransform` 值、校验、精确值表示、`Clip.compositing` 字段 |
| Project JSON format | 唯一 v0.6 reader/writer；旧 schema 拒绝 |
| `movix.compiler` | 由 Core 构造默认 identity/normal/1 的合法 v0.6 Clip |
| `movix.editing` | 静态 Transform 与 Opacity/Normal 编辑；同一 history engine；propagation |
| `movix.app` | Command id/payload、Router、effect executor、per-tab session、UI intent 路径、多层的 Preview demand 投影 |
| `movix.ui.qt` | Program Monitor 越界构图框与设置面板的真实编辑入口 + Preview 多层呈现 |
| `movix.program` | 有序多层 segment、执行窗口、每层 Transform/Opacity/Blend 参数、新的能力 requirement |
| `movix.media`（本地执行器 + Rust） | **唯一共享物理多层 compositor** 公共纯值入口，Preview 与 Export 同批消费；只消费纯值，不 import program |
| `movix.preflight` | `VIDEO_CLIP_TRANSFORM`/`VIDEO_LAYER_COMPOSITE` evidence 子判定（两端） |
| `movix.export` | plan 层集合；decode 后经 `movix.media` 公共 API 调用共享 compositor，保留 PyAV decode/encode/mux；preflight |
| fixtures / examples / smoke / vectors | 重建为 v0.6 与多层语义 |

### 10.4 原子切换点

以下切换点必须在一个授权批次内完成；批次内部按顺序构建，但不得在中间态留下“半 v0.5/半 v0.6”“半 top-visible/半多层”的可发布绿态：

1. **Core 地基**：`ClipCompositing`/`ClipTransform` 值对象、校验、规范化与 typed 错误；`Clip` 构造/`_rebuild`/`slip_clip`/detach/placement/compiler 的传播。此步与第 2 步同批提交，不单独发布。
2. **格式切换**：v0.6 唯一 reader/writer 上线；`ProjectStorage`/`ProjectSession`/Compiler/fixture/example/smoke 同批切换；v0.5 结构化拒绝。
3. **Program 语义切换**：有序多层 DTO、执行窗口、Preview 适配器、Export plan、语言向量同批切换；删除 top-visible-only 选择路径与 `VIDEO_CANVAS_FIT`。
4. **合成执行切换**：共享 compositor 公共入口落地；Preview 本地执行器与 Export 离线 backend 同批调用同一实现，具备 `VIDEO_CLIP_TRANSFORM`/`VIDEO_LAYER_COMPOSITE` 能力；两端按 Contract §6.6 在同一 Canvas RGB24 阶段逐字节验证，编码/显示阶段单独验证。
5. **编辑入口切换**：真实 UI 入口 + command/history 同批可用；不得先上假按钮。

### 10.5 旧路线删除条件

- v0.6 成为唯一 reader/writer 且全部 fixture/example/smoke 重建后，删除 v0.5 reader/writer 与 v0.5 fixture。
- Program 多层与全部 consumer 切换后，删除单 `video` `ProgramSegment`、top-visible-only 选择路径、自动 fit 作为节目默认构图的路径、`VIDEO_CANVAS_FIT`、ExportPlan §6 的 lower-layer 忽略语义与相关旧向量。
- 共享 compositor 切换同批删除 Export PyAV filtergraph 合成实现与 native 旧自动 fit 构图；§7.4 的共享离线边界已有生产 consumer；人工证据仍独立验收。
- 全程不得保留兼容 reader、migration、fallback、双 writer 或双产品路线（ADR-0006）。

### 10.6 需重建的正式 fixture / example / smoke 输入（实施盘点）

按当前仓库核实，v0.6 切换同批重建、**不得覆盖用户工程**：

- 正式 fixture：`tests/fixtures/media/*.movix.json` 中 9 份由 `tests/fixtures/media/generate_project_fixtures.py` 生成（含 `preview_project`、`audio_only_project`、`independent_audio_project`、`multi_audio_project`、linked/unlinked 等）；`preview_hard_cut_project`/`preview_anamorphic_project` 由 `tools/perf/preview_workspace_baseline/fixtures.py` 与对应 preview 构造器拥有，不由该 generator 生成。`linked_av_project.movix.json` 保留 additive 用户 Asset 内容。另有 `tests/manual_smoke/2026-09-07/evidence/linked-track*.movix`。
- language vectors：`tests/vectors/program_semantics/v0_1/pse_*.json`、`tests/vectors/export_plan/v0_1/basic_program.json`、`tests/vectors/preview_video/v0_1/frame_selection.json` 及其 generator。
- example：`examples/simple_plan_to_project.py`。
- smoke 文档中登记的本地工程输入（`tests/fixtures/media/*.movix.json` 派生项）。
- **受保护用户工程 `test/测试用/test02.movix` 不得覆盖、迁移、格式化或重建**；它在 v0.6 切换后按 ADR-0006 被结构化拒绝，属预期行为，由用户在正式入口自行处理。
- 本任务临时文件只放 `tests/.tmp/static-transform-compositing/`；盘点结果与重建清单由实现批次负责，本设计只登记边界，不列可提交文件白名单。

### 10.7 后续批次依赖顺序

```text
1. 首批：静态 Transform + 静态 Opacity + Normal 多层合成完整闭环（已完成）
2. transition 家族：Timeline-owned Cross Dissolve / Fade、handles/进度、编辑保护与共享 compositor 加权组（已完成）
3. effect stack + mask：Clip-owned entry 与关联 mask，按固定顺序执行（已完成）
4. keyframe：Transform / Opacity 的 Clip-local 动画与插值（Core 模型 + v0.9 codec + editing 事务 + app command/Router + Program 逐帧求值 + Preview/Export 逐帧像素 + Inspector/Timeline lane 与 i18n 已完成）
5. 其余 blend mode（已完成）：Clip-owned `normal`/`multiply`/`screen`/`overlay`、Program 逐层 token、共享 compositor 公式、真实 Inspector 控件、history/Save/Reopen 与 Preview/Export 中间帧像素；更复杂编辑入口仍逐项受控扩展
```

### 10.8 验证范围

转场家族已接线：v0.9 Timeline-owned Cross Dissolve / Fade、三种对齐与精确帧时长、
唯一 MediaObservationOwner fresh 媒体事实 + 精确 handle 极值帧 decode admission、
editing 破坏保护 / “删除转场后继续”同事务、Program 逐帧精确权重/source mapping、
Preview/Export 共享 compositor 加权组与纯色 Fade。旧只读声明余量检查保留为诊断入口，
不构成 admission。行为与证据边界见
[Effects Contract §3.5/§9.2](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#35-timeline-owned-transition)。

- **聚焦（复审后）**：Core 值校验/规范化/no-op；v0.6 完整 codec round-trip 和旧 schema 拒绝；editing/真实 UI 两入口同一事务、Undo/Redo/stale/dirty/locked；Clip 传播（split/detach/trim/placement）；Program 原尺寸/裁切/层外透明/多层序向量；Preview offscreen semantic Driver 与 Export frozen/preflight；跨端按 Contract §6.6 在同一 Canvas RGB24 阶段逐字节比较，编码/显示阶段单独容差验证。
- **全量**：`python -m pytest`（含 offscreen UI）。
- **人工（DEFERRED）**：正式 Windows `movix` 入口 GUI smoke（构图框拖动/缩放、设置面板、Undo/Redo/Save-Reopen、多层透出）；Preview 严格 present / surface interval 门（ADR-0011）仍 `Deferred`，不因本设计或 offscreen 通过而视为通过。

## 11. 风险与缓解

- **合成实现**：当前为单一共享 compositor；跨端在 Canvas RGB24 阶段逐字节比较，编码/显示阶段单独容差验证；backend 重选扫描。
- **Program/执行窗口破坏性切换**：按 ADR-0006 同批替换全部 consumer 与语言向量，删除旧路线，不保留兼容字段。
- **Export 迁移量**：当前已切换到共享 compositor，不保留 filtergraph 合成；离线每帧多一次 Python↔native 纯值边界与 RGB24 拷贝成本，由离线预算与 `movix.media` 公共入口承担。若无法交付共享入口，升级 ADR-0011 而不是默认长期化；`format`/`colorspace` 为 Export 仍需的证据，缺一即 `BLOCKED`。
- **多层 Preview 预算**：权威帧需求携带全部层，会话/缓存预算按物理 source 去重；consumer evidence 声明确定性资源预算而非固定层数上限，超过即 typed `BLOCKED`，不静默丢层。
- **Transform 精确值及像素边界**：契约已固定单位、锚点、范围、规范化、v0.6 编码、边缘 alpha、双精度累积与单次舍入，以及 Preview/Export 在同一共享 compositor 的 Canvas RGB24 阶段逐字节比较；不得引用旧自动 fit/单层逐像素等价作为 oracle。
- **Color 未实现**：本批不新增颜色参数、不改变任何颜色政策、不迁移颜色词汇；沿用既有 BT.709 输出契约与既有 missing/conflicting 颜色阻塞政策（`FXK-REQ-059`、`FXK-REQ-139`）。跨端颜色归一化统一与 Preview 颜色政策留待 Color 工作按其产品要求收口，本批不声明跨端颜色一致（见 Contract §6.6）。

## 12. 复审结论

- Core `ClipCompositing` 与 Timeline transition、当前 v0.9 closed codec、统一 editing/history、Program 有序层/逐帧转场权重、Preview/native 与 Export 共享 compositor 以及正式 UI 编辑入口已接线；旧自动 fit、top-visible-only 与 per-backend compositor 不再是当前节目路线。
- 自动证据入口：Core 的 `test_composite_clip_compositing*`、`test_timeline_transitions.py`、editing 的 `test_clip_compositing_edit.py`、`test_timeline_transition_edit.py`、Program 的 `test_composite_program_evaluation.py`、`test_program_transitions.py`、media 的 `test_program_canvas_compositor.py`、`test_transition_compositor_semantics.py`、app 的 `test_transition_admission.py`、Export 的 `test_shared_compositor_consumption.py`、`test_transition_export_backend.py` 与 Qt 的 `test_clip_compositing_editor_semantic.py`、`test_transition_edit_semantic.py`、`test_transition_conflict_semantic.py`、`test_transition_stale_semantic.py`、`test_qt_translation.py`。覆盖精确值/codec、原子拒绝、可取消后台 fresh admission/媒体 revision 身份、Undo/Redo/Save-Reopen、原尺寸裁切/透明/层序、逐帧加权转场、真实 Export backend 像素、确认摘要及真实入口接线。
- effect stack + static mask 批次：Core 新增 `ClipEffect`/`CropEffectParams`/`BlurEffectParams`/`SharpenEffectParams`/`EffectMask` 与 Clip-owned 有序 `effects`；v0.9 codec 唯一读写并在 split/detach/placement/trim/move 传播；统一 editing 新增七类 effect/mask operation；Program 层携带 enabled stack 并产生 `VIDEO_EFFECT_STACK` capability；唯一共享 compositor 在 display transform 之后、Clip Transform 之前执行 crop/blur/sharpen/mask，Preview native 与 Export PyAV 同批消费；正式 Workspace 提供真实 effect/mask 控件与 monitor-only bypass。
  自动证据：`tests/core/test_clip_effects.py`、`tests/editing/test_clip_effect_edit.py`、`tests/program/test_program_effects.py`、`tests/media/test_effect_compositor.py`、`tests/export/test_effect_export_backend.py`、`tests/ui/test_clip_effect_stack_semantic.py`（真实控件 + Save/Reopen）。
- 本轮还修复 scrub 回归测试的 decoder port 接线：`seek(..., scrub=...)` 及 `request_prepared` 是当前生产路径，迟到/失败/关闭回归必须驱动该路径。
- 非 Normal blend 批次：Core 四 token 与 codec、`SetClipBlendModeEdit`/`EDIT_SET_CLIP_BLEND_MODE` 统一 history、Program 有序层与 `VIDEO_LAYER_COMPOSITE`、共享 compositor 的 W3C 公式/背景 alpha/转场组、Preview native 与 Export PyAV 中间帧像素、真实 Workspace Blend mode 控件与锁定/多选/保存重开、中文 TS/QM。自动证据：`tests/core/test_clip_blend_mode.py`、`tests/editing/test_clip_blend_mode_edit.py`、`tests/app/test_clip_blend_mode_commands.py`、`tests/program/test_program_blend_modes.py`、`tests/media/test_program_canvas_compositor.py`、`tests/export/test_blend_export_backend.py`、`tests/ui/test_clip_blend_mode_semantic.py`、`tests/ui/test_preview_blend_pixels.py`、`tests/ui/test_qt_translation.py`；Rust `compositor::tests` 覆盖四模式、透明度、透明背景与边缘 alpha。
- 用户已授权以自动测试替代其窗口观察；首批静态范围以真实 Workspace 语义控件、Qt 组件/渲染与共享 compositor/实际 Export backend 的自动结果验收，详见[累计验收记录](../../tests/manual_smoke/2026-10-18-product-followthrough.md)。未执行的物理设备/DPI、跨端颜色、严格 present 与性能仍 **DEFERRED**；不关闭完整 Effects 产品或发布门。

## 13. 已核实的替代边界

- 不把 effect/transition/opacity/blend 放进 ProgramSettings：违反 ADR-0004 §4。
- 不用单 Clip 多视频 Element 实现多层：违反 ADR-0008 P1 = A。
- 不让 `movix.media` 依赖 `movix.program`：违反根依赖边；Program 纯值由 app/export 适配器传入执行器。
- 不用 Qt/PyAV/GPU 对象作为效果真相或跨层共享状态：违反 ADR-0004 §12。
- 不保留第二 compositor：Preview 与 Export 同批调用 `movix.media` 的同一编译实现；不做“Preview 静默 bypass 而 Export 执行”或反之（`FXK-REQ-132`、ADR-0011 §3）。
- 不在 Core 手写通用图形库、不在执行器中新增每像素任意精度有理数或解析多边形面积算法：Core 只拥有精确值、范围与规范化；物理取样、边缘 alpha 与 Normal 合成由 `movix.media` 的单一共享 compositor 承担（Contract §6.4/§6.5），其浮点权重的确定性边界由 Contract 固定。
