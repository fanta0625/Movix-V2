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

Movix v2 已完成从 v0.1 到 v0.7 的工程与编辑闭环：

```text
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON 保存 / 加载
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

当前最小编辑能力包括移动、双向裁剪、delete、split、显式保存、undo/redo 与保存基线；Qt 的 delete 入口和 v0.7 真实 smoke 已完成。v0.8.1 Core resolver、v0.8.2 app/fake preview 与 v0.8.3 PyAV 静音真实媒体预览均已完成。当前路线已改为 desktop-first、not desktop-only，Qt 是第一代正式产品 UI；v0.9“真实素材导入与关联 A/V 编辑基础”设计及三项战略契约已经确认，尚未开始实现，下一步为 v0.9.1。

## 3. 文档列表

| 文档 | 状态 | 什么时候读 |
| --- | --- | --- |
| `PROJECT_CONTEXT.md` | 当前上下文入口 | 每次开始新任务前优先读 |
| `product/MOVIX_V2_PRODUCT.md` | 当前 desktop-first 产品定位与 v0.9–v0.12 路线 | 讨论第一代桌面产品、普通创作者、AI-first、最低闭环和专业 NLE 边界时读 |
| `core/TIMELINE_CORE_V0_1.md` | Core 领域规格 | 修改 Core 语义、编辑规则、数据不变量时读 |
| `core/TIMELINE_CORE_PYTHON_API_V0_1.md` | Core Python API 契约 | 修改 Core API、测试或公开导入时读 |
| `formats/PROJECT_JSON_V0_1.md` | 工程保存格式 | 修改 Project JSON、保存/加载逻辑时读 |
| `formats/SIMPLE_PLAN_JSON_V0_1.md` | Compiler 输入格式 | 修改 Simple Plan 或 Compiler 时读 |
| `architecture/MOVIX_V2_ARCHITECTURE_V0_2.md` | v0.2 历史模块架构记录 | 回顾 UI / ViewModel 初始边界时读；当前边界先读 Context |
| `architecture/MOVIX_V2_V0_3_PLAN.md` | v0.3 最小可编辑 Timeline 已完成记录 | 回顾选择、拖动移动、app 协调者、刷新 Scene、保存 Project JSON 时读 |
| `architecture/MOVIX_V2_V0_4_PLAN.md` | v0.4 最小裁剪 Timeline 已完成记录 | 回顾单 Clip 向内裁剪、协调者、Qt 手柄与保存闭环时读 |
| `architecture/MOVIX_V2_V0_5_PLAN.md` | v0.5 双向裁剪已完成记录 | 设计 Core 双向裁剪语义、复用 trim API、Qt 向外反馈与验收时读 |
| `architecture/MOVIX_V2_V0_6_PLAN.md` | v0.6 可撤销编辑基础设施已完成并验收 | 设计 editing 模块、命令历史、undo/redo、redo 分支和保存基线时读 |
| `architecture/MOVIX_V2_V0_7_PLAN.md` | v0.7 结构性编辑可撤销闭环已完成并验收 | 回顾 delete / split undo/redo、多实体原子性和平台无关历史时读 |
| `architecture/MOVIX_V2_V0_8_PLAN.md` | v0.8 全阶段已完成 | 回顾 media time resolver/语言无关向量、playhead/app、PyAV Qt 私有真实媒体预览、fixture 与阶段验收时读 |
| `architecture/MOVIX_V2_V0_9_PLAN.md` | v0.9 设计已确认，实施未开始；下一步为 v0.9.1 | 设计或实施真实素材探测/导入、最小 Qt 产品接入、显式 cadence scan、物理容器流绑定、与 binding 解耦的 A/V Clip 关系、连续音频逻辑时间、Project JSON v0.2、跨 Track 原子编辑和多成员 history 时读 |
| `architecture/MOVIX_V2_PORTABILITY_STRATEGY.md` | desktop-first 下的可移植性与 Qt 正式产品边界 | 讨论桌面/未来移动顺序、Qt 产品职责、Core 可移植性、媒体/导出平台边界或未来原生 Core 时读 |

## 4. 文档分层

Movix v2 文档分为三层。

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
docs/formats/PROJECT_JSON_V0_1.md
docs/formats/SIMPLE_PLAN_JSON_V0_1.md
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
docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md
```

要求：

- 记录阶段方向、边界、验收与历史决策。
- 不替代具体 API 契约。
- 阶段变化时可以新增新版本文档。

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
├── core/
└── formats/
```

后续文档继续增加时，再考虑新增：

```text
docs/adr/
docs/archive/
```

建议用途：

- `docs/adr/`：一事一议的架构决策记录。
- `docs/archive/`：已经过期但需要保留的历史文档。
