# Movix v2 文档入口

本文是 Movix v2 的文档地图。它的目标不是重复所有设计细节，而是告诉开发者和 AI 协作者：该读哪份文档、哪些文档是当前事实、哪些文档是历史阶段记录。

## 1. 先读什么

默认只读：

```text
docs/PROJECT_CONTEXT.md
```

只有当任务涉及某个模块时，再读取对应详细文档。

不要每次开发都通读全部 docs。长文档用于固定契约和设计边界，短上下文用于快速恢复当前项目状态。

## 2. 当前核心链路

Movix v2已完成v0.1–v0.8工程/编辑/参考预览基础，v0.9.1–v0.9.4 Core/Project JSON v0.2、媒体探测/导入、关联A/V原子编辑与正式Qt接入，v0.10.1–v0.10.4带声音预览，以及v0.11.1 ExportPlan、v0.11.2 backend和v0.11.3 coordinator/Qt入口。人工验收颜色bugfix新增profile V2并完成自动、真实导出与Windows交互验收。v0.11.3及v0.11全阶段已于2026-07-16最终完成；最终自动测试基线为705 passed、0 skipped，PySide6、PyAV、libx264、h264_mf和真实audio-device测试均实际执行：

```text
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON 保存 / 加载

Local Path -> movix.media -> immutable MediaProbe -> bound Core Asset

ExportPlan + explicit encoding profile
        -> ResolvedEncodingSpec
        -> capability accept/reject
        -> ExportCoordinator one bounded worker
        -> Qt pure state/progress
        -> verified temporary MP4
        -> atomic publication
```

当前编辑与刷新链路：

```text
UI Intent
        ↓
movix.app
        ↓
movix.editing
        ↓
Timeline Core Project
        ↓
TimelineViewModel
        ↓
Qt Scene
```

当前最小编辑、v0.10正式transport与v0.11第一代桌面导出闭环均已完成。v0.12桌面产品UI、工程生命周期与错误恢复总边界已获战略确认；v0.12.2 Batch D2b2d3已完成完整Command Router审计，23项Router API已一次性公开，`movix.app.__all__`现为105个唯一名称。`CommandRouter`可从`movix.app`导入，28条route和DOCUMENT_SWITCH、CLOSE_PROJECT、EXIT_APPLICATION三类continuation均已有最终纯Python行为，Router内部`NotImplementedError` checkpoint为0；D2b2d、完整D2b2c、D2b2与D2已完成。E1a已完成 Session Runtime Owner Handoff 的受限方案 A 契约锁定，E1b已完成其 private provider/runtime bundle、fresh READY owner handoff、一次性 preview binding seam 与纯 Python/Router 回归；E2a已完成既有TimelineScene/TimelineView的primary Clip selection/drag-active只读Qt观察信号，E2b1已完成私有Qt interaction adapter，E2b2a已完成私有QAction registry、reason中文投影与revision防陈旧规则，E2b2b已完成私有单次dispatch bridge，E2b2c1已完成私有typed dialog + reinvoke transaction foundation（fake/private port、modal与fresh redispatch），E2b2c2已完成私有native Qt typed dialog adapter（纯值映射、路径规范化、独立overwrite确认与focus恢复均经PySide6 offscreen验证），E2b2d1已完成私有Qt Router token continuation driver（单timer、唯一document token、latest snapshot identity与stale重试均经PySide6测试验证），E2b2d2b已完成私有Qt typed shell effect driver/port foundation（七类effect mapping、post-effect refresh、expected failure与close lifecycle均经39项PySide6 offscreen测试验证）。E2b2d2c1已完成native shell port、owner observation、普通close/terminal capability与teardown的契约设计；E2b2d2c2a已实现私有`window_close.py` controller foundation并完成16项PySide6 offscreen测试，用户于2026-07-22使用该foundation的临时真实Qt验证窗口通过针对性人工验收。自动测试基线保持为新增测试16 passed、Qt命令链213 passed、全量2022 passed、0 skipped、退出码0。native port、Widget/platform adapter、产品QMainWindow/closeEvent接线、composition root与feedback projection尚未实现，`movix.ui.qt.__all__`仍为20项。产品composition接线、真实窗口native dialog人工验收、完整result driver其余分支、native shell effect实际执行、disabled shortcut反馈、menu/toolbar、QMainWindow/closeEvent、composition root、Qt产品壳、完整DocumentSession、v0.12.2与v0.12仍未完成，Canvas/Export阶段归属仍未决。

当前更新（取代上一段native port尚未实现的状态）：E2b2d2c2b已实现私有`command_shell_port.py`及其PySide6 offscreen测试。native port严格委托三个owner、About、系统Open Output和既有terminal-close controller；controller的私有只读`is_bound_to(window)`使port构造时强制其与当前window为精确同一实例，错配在副作用前以`ValueError`拒绝。真实shell driver集成已验证post-effect fresh snapshot、registry和completion顺序，公共`__all__`继续为105/20且唯一；当前全量自动测试为2063 passed、0 skipped、退出码0。真实Panel/theme owner、产品`QMainWindow`/`closeEvent`接线、composition、feedback/status、teardown及产品人工验收仍未完成；本批尚无真实产品入口，按当前协作规则不创建临时人工harness，About、focus、系统Open Output、terminal及真实owner的人工验收延期至产品`QMainWindow`/composition接线批次。E、v0.12.2和v0.12仍未完成。

## 3. 文档列表

| 文档 | 状态 | 什么时候读 |
| --- | --- | --- |
| `PROJECT_CONTEXT.md` | 当前上下文入口 | 每次开始新任务前优先读 |
| `product/MOVIX_V2_PRODUCT.md` | 当前 desktop-first 产品定位与 v0.9–v0.12 路线 | 讨论第一代桌面产品、普通创作者、AI-first、最低闭环和专业 NLE 边界时读 |
| `core/TIMELINE_CORE_V0_2.md` | 当前 Core v0.2 增量领域规格 | 修改 Stream binding/presentation、视频状态、连续音频时间、A/V link 或关联原子编辑时优先读；未修改语义回看 v0.1 |
| `core/TIMELINE_CORE_PYTHON_API_V0_2.md` | 当前 Core v0.2 Python API 契约 | 修改 v0.2 Core API、关联编辑、测试或公开导入时优先读；未修改 API 回看 v0.1 |
| `core/TIMELINE_CORE_V0_1.md` | Core v0.1 基础领域规格 | 回顾基础时间、实体、单 Clip 编辑和媒体时间解析语义时读 |
| `core/TIMELINE_CORE_PYTHON_API_V0_1.md` | Core v0.1 基础 Python API 契约 | 回顾 v0.2 未修改的既有 API 时读 |
| `formats/PROJECT_JSON_V0_2.md` | 当前工程保存与 v0.1 迁移格式 | 修改 Project JSON v0.2、保存/加载或迁移逻辑时读 |
| `formats/PROJECT_JSON_V0_1.md` | Project JSON v0.1 历史格式契约 | 回顾 legacy 输入和迁移前语义时读 |
| `formats/SIMPLE_PLAN_JSON_V0_1.md` | Compiler 输入格式 | 修改 Simple Plan 或 Compiler 时读 |
| `media/MEDIA_PROBE_IMPORT_V0_1.md` | 当前本地媒体 probe/import Python 契约 | 修改 optional PyAV、MediaProbe、PTS/cadence/display、真实 Asset 导入或严格 binding 选择时读 |
| `media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md` | 当前平台无关 preview audio/sample-grid/phase 契约 | 修改 visible linked audio 解析、exact ceil、绝对 output grid、physical PTS 映射、`source_time(k)` 或语言无关 audio playback 向量时读 |
| `app/APP_PYTHON_API_V0_1.md` | 当前 `movix.app` 公共 Python 导入面与能力族地图 | 查找 app 公共名称、owner module、详细契约入口、状态/revision owner或新增公开 API 时读；行为仍以对应详细契约与测试为准 |
| `app/AV_PREVIEW_COORDINATION_V0_1.md` | 当前平台无关 A/V transport/state/ports/fakes 契约；附有明确标记的 v0.12.2 E1a composition 增量 | 修改 processed-duration master、play/pause/seek/refresh、buffer/sync、组合 EOS、错误、generation/epoch、fake、editing refresh 或 session-bound preview binding 边界时读 |
| `app/DOCUMENT_LIFECYCLE_V0_1.md` | v0.12.2 DocumentSession lifecycle、D1 command-state、30/1与E1a/E1b handoff边界；D2、E1b、E2a、私有E2b1 adapter、E2b2a QAction registry、E2b2b单次dispatch bridge、E2b2c1 typed dialog/reinvoke foundation、E2b2c2 native typed dialog adapter、E2b2d1 Router token continuation driver及E2b2d2b shell effect driver/port foundation已完成；E2b2d2c1已锁定真实owner、普通close与terminal teardown契约，E2b2d2c2a已通过私有foundation临时真实Qt窗口的针对性人工验收 | 设计或实现DocumentSession、完整dirty baseline、原子保存、New/Open/Save/Save As/Close/Exit、child lifecycle、结构化异常、command-state、session stale隔离、新工程edit rate、handoff close、Timeline interaction observation、QAction snapshot/reason投影、私有dispatch、typed dialog/reinvoke、native dialog adapter、Qt token continuation或shell effect/closeEvent边界时读；D2详细行为转读Command Routing契约 |
| `app/COMMAND_ROUTING_V0_1.md` | D2b2d3已完成完整Router审计与23项公共API提交；105项公共入口当前有效，E1a受限方案 A、E1b私有实现、E2a信号、私有E2b1 adapter、E2b2a registry、E2b2b bridge、E2b2c1 foundation、E2b2c2 native adapter、E2b2d1 continuation driver与E2b2d2b shell effect driver/port foundation已完成；E2b2d2c1已锁定native port、owner observation及terminal-close边界，E2b2d2c2a已通过私有foundation临时真实Qt窗口的针对性人工验收 | 设计、实现或审核D2公共API、payload/result、fresh gate、28条route、dialog/dirty、错误映射、continuation、truth owner、private provider handoff、E2a/E2b interaction、registry、私有Router dispatch、typed dialog/reinvoke、native dialog adapter、Qt token continuation或shell effect/terminal-close边界时读 |
| `export/EXPORT_PLAN_V0_1.md` | 当前平台无关ExportPlan v0.1契约；v0.11.1实现，v0.11.2补齐完整颜色纯值 | 修改显式preset、top-visible节目、RenderSegment、CFR/48 kHz grid、OutputColorContract、source revision纯端口或vectors时读 |
| `export/EXPORT_BACKEND_V0_1.md` | v0.11.2 backend及v0.11.3 source color profile V2契约；最终验收完成 | 修改typed profile/spec/capability、source颜色政策/三态/assumption、PTS/audio、provider、MP4验证或原子发布时读 |
| `export/EXPORT_COORDINATION_V0_1.md` | v0.11.3 job/coordinator/Qt导出入口契约；最终验收完成，C2a/C2b增量供app消费active-job与cancel lifecycle | 修改job identity、state/progress、worker、active-job查询、cancel/retry/close、fake、Qt路径/覆盖确认/错误投影或桌面导出闭环时读 |
| `architecture/MOVIX_V2_ARCHITECTURE_V0_2.md` | v0.2 历史模块架构记录 | 回顾 UI / ViewModel 初始边界时读；当前边界先读 Context |
| `architecture/MOVIX_V2_V0_3_PLAN.md` | v0.3 最小可编辑 Timeline 已完成记录 | 回顾选择、拖动移动、app 协调者、刷新 Scene、保存 Project JSON 时读 |
| `architecture/MOVIX_V2_V0_4_PLAN.md` | v0.4 最小裁剪 Timeline 已完成记录 | 回顾单 Clip 向内裁剪、协调者、Qt 手柄与保存闭环时读 |
| `architecture/MOVIX_V2_V0_5_PLAN.md` | v0.5 双向裁剪已完成记录 | 设计 Core 双向裁剪语义、复用 trim API、Qt 向外反馈与验收时读 |
| `architecture/MOVIX_V2_V0_6_PLAN.md` | v0.6 可撤销编辑基础设施已完成并验收 | 设计 editing 模块、命令历史、undo/redo、redo 分支和保存基线时读 |
| `architecture/MOVIX_V2_V0_7_PLAN.md` | v0.7 结构性编辑可撤销闭环已完成并验收 | 回顾 delete / split undo/redo、多实体原子性和平台无关历史时读 |
| `architecture/MOVIX_V2_V0_8_PLAN.md` | v0.8 全阶段已完成 | 回顾 media time resolver/语言无关向量、playhead/app、PyAV Qt 私有真实媒体预览、fixture 与阶段验收时读 |
| `architecture/MOVIX_V2_V0_9_PLAN.md` | v0.9 全阶段已完成并最终验收 | 回顾真实素材探测/导入、最小 Qt 产品接入、显式 cadence scan、物理容器流绑定、与 binding 解耦的 A/V Clip 关系、连续音频逻辑时间、Project JSON v0.2、跨 Track 原子编辑和多成员 history 时读 |
| `architecture/MOVIX_V2_V0_10_PLAN.md` | v0.10 全阶段已于 2026-07-16 最终完成 | 回顾带声音 A/V 同步预览、processed-duration master、Qt transport、错误、生命周期和完成证据时读 |
| `architecture/MOVIX_V2_V0_11_PLAN.md` | v0.11.1–v0.11.3及v0.11全阶段已于2026-07-16最终完成 | 回顾最小硬切MP4、颜色政策、原子输出、job/进度/取消、Qt入口和阶段拆分时读 |
| `architecture/MOVIX_V2_V0_12_PLAN.md` | 总边界、v0.12.1和v0.12.2实现前设计均已确认；D2、E1b、E2a、私有E2b1、E2b2a QAction registry、E2b2b dispatch bridge、E2b2c1 typed dialog/reinvoke foundation、E2b2c2 native typed dialog adapter、E2b2d1 Router token continuation driver与E2b2d2b shell effect driver/port foundation已完成；E2b2d2c1已完成native shell/terminal-close契约设计，E2b2d2c2a已通过私有foundation临时真实Qt窗口的针对性人工验收；E2b其余及后续范围待战略总对话授权 | 设计或审核`.movix`、产品主窗口、主题、素材区、playhead/缩略图、画布预览、原子保存、relink/recovery、Session Runtime Owner Handoff、Timeline interaction observation、QAction snapshot投影、私有dispatch bridge、typed dialog/reinvoke、native dialog adapter、Qt token continuation、shell effect/terminal-close或Windows/Linux开发兼容边界时读 |
| `architecture/MOVIX_V2_PORTABILITY_STRATEGY.md` | desktop-first 下的可移植性与 Qt 正式产品边界 | 讨论桌面/未来移动顺序、Qt 产品职责、Core 可移植性、媒体/导出平台边界或未来原生 Core 时读 |
| `adr/0001-desktop-playback-backend-and-master-clock.md` | 已接受；2026-07-16 终审并授权 v0.10.3 | 审核或实现第一代桌面 PyAV/QAudioSink backend、processed-duration master、格式协商、替换触发条件与真实设备验证时读 |
| `adr/0002-desktop-export-codec-provider-and-distribution.md` | Accepted；v0.11最终证据已回写；正式分发责任已从v0.12延后到未来发布阶段 | 审核桌面MP4开发/reference与release candidate provider、编码策略、PyAV/FFmpeg build、native AAC/MP4、GPL/LGPL、地区专利责任与分发证据时读 |

## 4. 文档分层

Movix v2 文档分为四层。

### 4.1 Context 层

短文档，只保存当前开发需要的最小上下文。

当前文件：

```text
docs/PROJECT_CONTEXT.md
```

要求：

- 尽量短。
- 只写当前事实和下一步。
- 过期就更新，不追加历史流水账。
- AI 协作时优先读取它。

### 4.2 Contract 层

详细契约文档，用于固定模块行为。

当前文件：

```text
docs/core/TIMELINE_CORE_V0_1.md
docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md
docs/core/TIMELINE_CORE_V0_2.md
docs/core/TIMELINE_CORE_PYTHON_API_V0_2.md
docs/formats/PROJECT_JSON_V0_1.md
docs/formats/PROJECT_JSON_V0_2.md
docs/formats/SIMPLE_PLAN_JSON_V0_1.md
docs/media/MEDIA_PROBE_IMPORT_V0_1.md
docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md
docs/app/APP_PYTHON_API_V0_1.md
docs/app/AV_PREVIEW_COORDINATION_V0_1.md
docs/app/DOCUMENT_LIFECYCLE_V0_1.md
docs/app/COMMAND_ROUTING_V0_1.md
docs/export/EXPORT_PLAN_V0_1.md
docs/export/EXPORT_BACKEND_V0_1.md
docs/export/EXPORT_COORDINATION_V0_1.md
```

要求：

- 修改实现前先看对应契约。
- 修改行为后同步更新契约。
- 不把临时想法写进契约。

### 4.3 Plan 层

阶段计划、架构草案与已完成的阶段记录。

当前文件：

```text
docs/product/MOVIX_V2_PRODUCT.md
docs/architecture/MOVIX_V2_ARCHITECTURE_V0_2.md
docs/architecture/MOVIX_V2_V0_3_PLAN.md
docs/architecture/MOVIX_V2_V0_4_PLAN.md
docs/architecture/MOVIX_V2_V0_5_PLAN.md
docs/architecture/MOVIX_V2_V0_6_PLAN.md
docs/architecture/MOVIX_V2_V0_7_PLAN.md
docs/architecture/MOVIX_V2_V0_8_PLAN.md
docs/architecture/MOVIX_V2_V0_9_PLAN.md
docs/architecture/MOVIX_V2_V0_10_PLAN.md
docs/architecture/MOVIX_V2_V0_11_PLAN.md
docs/architecture/MOVIX_V2_V0_12_PLAN.md
docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md
```

要求：

- 记录阶段方向、边界、验收与历史决策。
- 不替代具体 API 契约。
- 阶段变化时可以新增新版本文档。

### 4.4 ADR 层

聚焦、可追踪的长期架构决策记录。编号使用四位单调序号，文件名采用 `NNNN-kebab-case.md`；状态与实现授权分别明确，只有已接受且明确授权的范围才能进入实施。

当前文件：

```text
docs/adr/0001-desktop-playback-backend-and-master-clock.md
docs/adr/0002-desktop-export-codec-provider-and-distribution.md
```

要求：

- 一份 ADR 只处理一个明确决策；记录 Context、Decision、alternatives、consequences、limitations、replacement triggers 和验证义务。
- 方向或证据变化时更新状态/后续 ADR，不靠聊天记录覆盖长期事实。
- ADR 不替代公开行为契约、阶段计划或当前上下文。

## 5. 上下文爆炸控制规则

1. 每个新任务先读 `PROJECT_CONTEXT.md`。
2. 只读取和当前任务相关的详细文档。
3. 新增长文档时，必须在本文件登记。
4. 重大方向变化时，更新 `PROJECT_CONTEXT.md`，不要让它过期。
5. 已被替代的文档不要继续扩写，应标记 superseded 或移入后续 archive。
6. 具体决策如果反复出现，后续改用 ADR 记录，不塞进长规格文档。
7. README 只做项目入口，不承载全部设计细节。

## 6. 当前目录结构

当前采用一层分类：

```text
docs/
├── DOCUMENTATION_INDEX.md
├── PROJECT_CONTEXT.md
├── product/
├── architecture/
├── adr/
├── core/
├── formats/
├── media/
├── export/
└── app/
```

后续文档继续增加时，再考虑新增：

```text
docs/archive/
```

建议用途：

- `docs/archive/`：已经过期但需要保留的历史文档。
