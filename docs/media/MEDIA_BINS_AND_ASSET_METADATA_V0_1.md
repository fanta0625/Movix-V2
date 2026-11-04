# 素材箱与素材元数据 Contract v0.1

状态：**current**。本文拥有 Media P1 组织与查找的持久语义：受控层级素材箱
（`OPEN-028`/`MED-010`）、Asset 单一归属、用户低风险 metadata override、删除政策，
以及它们与 Import、Relink/Replace/Stream Reselect、移除、收藏、保存重开的边界。
用户目标见 [Media Asset Management §13.2](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)，
持久字段见 [Project JSON v0.19](../formats/PROJECT_JSON_V0_19.md)（本契约的字段在 v0.19 中原样保留）。

## 1. owner 与关系模型

| 事实 | 唯一 owner |
| --- | --- |
| 素材箱身份、名称、父箱、层级与顺序 | `movix.core`（`Project.media_bins`，`MediaBin`） |
| Asset 归属（单一父箱或未分类） | `movix.core`（`Asset.media_bin_id`） |
| display name / notes / tags 覆盖 | `movix.core`（`Asset.user_metadata`，`AssetUserMetadata`） |
| 原始媒体事实 | 既有 owner：`Asset.name`、Stream/binding、`expected_media_baseline`、观察 metadata |
| 事务、history、dirty、revision | `movix.editing` / `ProjectSession`（唯一 transaction） |
| 命令入口与拒绝 | `movix.app.workspace_commands`（唯一 Router） |
| 删除影响投影 | `movix.app.media_bins`（纯计算，不持有状态） |
| 当前浏览范围、多选、展开与编辑草稿 | per-tab session-only（Qt Media Panel runtime） |

**每个 Asset 至多属于一个素材箱**（文件夹语义），未分类是 `media_bin_id = null`，
不是第二个持久实体。本文不引入多对多集合、通用标签数据库或第二套组织真相：`tags`
只是 Asset 自有的展示标签，不构成层级或成员关系。

## 2. 素材箱值

`MediaBin(id, name, parent_id)`：

- `name` 去除首尾空白后非空、≤ 100 字符、不含控制字符。
- 同级名称按 `casefold` 唯一；不同父箱可以同名。
- `parent_id` 必须指向同一 Project 的素材箱；根箱为 `null`。
- 最大嵌套层数为 `MEDIA_BIN_MAX_DEPTH = 8`（含根层）。
- 同级顺序就是 `Project.media_bins` 的元组顺序（创建/首次出现顺序）。本增量没有手动
  重排 UI；顺序随文档保存，重开保持。
- 自引用、循环、移动到自身或自身后代由 Core 结构化拒绝（`INVALID_MEDIA_BIN`），
  不产生任何半成品状态。

## 3. 浏览范围：视图而不是实体

| UI 范围 | 含义 | 是否持久 |
| --- | --- | --- |
| 全部素材 | 全部 Asset | 否（视图） |
| 未分类 | `media_bin_id is None` 的 Asset | 否（视图） |
| 某个素材箱 | 该箱及**全部后代箱**的 Asset | 箱本身持久；选中范围 session-only |

- 父箱视图包含后代内容，卡片在来源箱不同于当前箱时显示来源箱路径（`show_bin_path`）；
  卡片悬停详情始终显示完整箱路径。
- 素材箱范围与既有名称搜索、类型/可用性/引用筛选、仅收藏与稳定排序**组合**生效：
  先按范围取候选，再搜索/筛选，最后排序。搜索匹配原始名称、display name 覆盖与 tags。
- 浏览范围、多选、展开与编辑草稿都不进入 Project/history/dirty/revision；切标签各自保留，
  关标签丢弃，重开工程回到“全部素材”。

### 3.1 呈现：素材箱树、卡片与紧凑列表

Media Panel 以一棵真实树呈现受控层级：根层为“全部素材/未分类”，每个持久素材箱是
一个节点，子箱是父箱的直接子节点。节点身份是持久 `MediaBin.id`（不是显示名），因此
重命名只换文案，不改变当前浏览范围、展开状态、父子和拖放目标；空箱仍保留在树中并可
浏览与接收拖入，空范围显示既有空状态而不是隐藏箱。

- 树只暴露浏览与落点：点击、方向键、展开/折叠走 Qt 树自身键盘语义；选择节点等于切换
  session-only 浏览范围。树不写 Project，不是第二个组织 owner。
- 面板宽度不足时树的**呈现位置**可以从左侧导航列变为列表上方的一条窄带；这是响应式
  布局，不是第二套导航：节点、展开、当前范围与拖放目标仍是同一棵树。
- 卡片视图与紧凑列表视图是同一 `_MediaGridView`、同一卡片 owner、同一选择/拖放
  意图和同一媒体观察投影的两种排列：切换视图不重建卡片、不清选择、不改 Project/
  history/dirty，也不改变筛选与排序结果。视图模式为 session-only。

### 3.2 拖放整理

- 拖动源是 Media Panel 当前键盘/点击选择：卡片与紧凑列表共用同一选择集合。按下未选中
  卡片会先按普通点击语义选中它；在已有多选中的某张卡片上开始拖动则保留整批选择，
  批量移动不会因为拖动手势而丢失成员。
- 落点是树中的素材箱节点或“未分类”节点；“全部素材”节点、树外区域和 Timeline 不是
  归属落点。悬停时用既有 palette highlight 标示目标，离开即清除。
- 释放只提交一个既有 `MEDIA_MOVE_ASSETS` 事务（批量原子、同值 no-op），因此一次拖放
  对应一次 history 条目，Undo/Redo 同时恢复整批；保存重开保持新归属。
- 取消（Esc、手势被接管）、释放在树外、目标已过期（工程/标签在拖动期间变化）或跨标签
  都不提交**归属**事务，也不虚报成功；过期只在原标签内显示既有结构化提示。释放在
  Timeline 上不属于归属手势，仍走原有 placement/admission 路径。
- 整理只改 `Asset.media_bin_id`：不改 Stream、binding、baseline、Clip、Element、Timeline、
  磁盘文件或媒体观察结果，也不依赖 Timeline 媒体准入（Asset 暂时没有可用 Timeline
  拖动身份时仍可整理）。原有 Media→Timeline 拖放路径保持独立且不变。
- 拖放不改写媒体事实，因此不是 Replace/Relink/Stream 重选的替代入口；这些仍走各自
  严格入口。

## 4. 删除政策

删除素材箱**不删除任何东西**：

- 该箱的直接子箱上移到被删箱的父箱（被删箱是根箱时子箱成为根箱）。
- 该箱直接包含的 Asset 移动到同一目标（根箱时为未分类）。
- 子箱内的 Asset 保持在自己的箱里，随箱一起上移。
- 不删除磁盘文件，不删除 Asset/Stream/binding，不修改 Clip、Element、Timeline 引用、
  声音、画面或 source mapping。
- 编辑层以**一个** `MediaOrganizationChange` 同时替换箱集合与 Asset 集合；Undo/Redo
  在同一事务内恢复合法 Project，不出现引用已删箱的中间态。
- 确认前由 `movix.app.media_bins.evaluate_media_bin_deletion` 针对完整当前 Project
  投影影响（子箱数、直接成员数、目标）。命令在 dispatch 时再次评估；箱已不存在则以
  `media_bin_not_found` 拒绝且零事务。取消零副作用。

## 5. 用户 metadata override

`AssetUserMetadata(display_name, notes, tags)`：

| 字段 | 约束 | 清除后的显示 |
| --- | --- | --- |
| `display_name` | 去空白后非空、≤ 200 字符、无控制字符 | 显示 `Asset.name`（导入名称） |
| `notes` | ≤ 4000 字符，允许换行/制表，其余控制字符拒绝；纯空白视为无覆盖 | 无备注 |
| `tags` | 每项去空白后非空、≤ 64 字符、不含逗号与控制字符，≤ 32 项；按 `casefold` 去重并保留首次拼写与顺序 | 无标签 |

- `null`/空值表示“没有覆盖”，与空字符串不是同一状态：清除覆盖必然回到原始事实。
- 该入口只改这三个展示字段。它不写帧率、timecode、颜色解释、声道、物理路径、Stream、
  binding 或 expected baseline；这些仍由各自 owner 拥有。UI 只把原始事实作为只读上下文展示。
- 名称搜索、display name 与 tags 一起匹配；卡片按 display name 显示，工具提示保留原始名称上下文。

## 6. 导入归属

- Import Review 在开始时读取该标签 Media Panel 的当前浏览范围：浏览某素材箱时，新 Asset
  默认进入该箱；浏览“全部素材/未分类”时默认未分类。
- 归属随候选一起构造，`ImportMediaAssetsEdit` 仍在同一事务内一次性提交全部有效候选。
- Review 期间目标箱被删除时，Core 的箱引用不变式使整个导入事务被拒绝（零副作用），
  不会出现“导入成功但分类半完成”，也不会静默改投其它箱。
- 已存在 Asset 的复用（duplicate reuse）不改变其原有归属与 metadata。

## 7. 与其它 Media 能力的协作

- **Relink / Replace / Stream Reselect**：只改位置、流或确认集合，归属与 metadata 原值复制，
  Undo/Redo 一并恢复。
- **移除 Asset**：成员关系随 Asset 消失；Undo 恢复 Asset 时恢复同一箱与 metadata。
  删除素材箱永不级联删除 Asset。
- **收藏**：用户级、按路径身份，与工程内组织互不代表；仅收藏过滤与箱范围组合生效。
- **试听/拖放**：选中与拖放仍按稳定 Asset 身份；本功能不改变 Media→Timeline 拖放路径，
  也不新增跨工程/跨标签拖放。整理拖放（Asset → 素材箱/未分类）与 Add to Timeline 拖放
  共用同一卡片选择与指针手势，但由释放位置区分：树内只产出一个
  `MEDIA_MOVE_ASSETS`，Timeline 内仍走原有 placement/admission 路径。
- **导入反馈与定位**：Import Review 保留逐项状态与原因；确认后由 Workspace 在 Router
  真正提交成功后才在 Media Panel 显示该批结果（已导入/复用/排除数量与逐文件动作）并
  提供 `定位本次素材`。定位是纯浏览操作：清除搜索、筛选、仅收藏并把浏览范围切回
  全部素材，再选中本批身份；它与批次结果都是 session 状态，不进入 Project/history/
  dirty，不把复用当作新导入，也不在取消、失败、stale 或跨标签时报告成功。
- **Timeline**：组织与标注不产生 Timeline 变化；只在 Project 层产生一个
  `media_organization` change（箱变化）或 Asset collection change（仅 Asset 变化）。
- **封面帧**：组织与展示覆盖不计入 Program 内容摘要，因此改名/整理不会把已捕获封面标记为过期。
- **多标签隔离**：箱与 metadata 属于各自 Project；迟到结果按 tab/session/revision 接受，
  不会写入其它标签或已失效对象。

## 8. 命令与错误

唯一 Router 命令（`CommandId`）：

| 命令 | payload | 结果 |
| --- | --- | --- |
| `media.create_bin` | `MediaCreateBinCommandPayload` | 一个事务；重复同级名称拒绝 |
| `media.rename_bin` | `MediaRenameBinCommandPayload` | 一个事务；同值 no-op |
| `media.delete_bin` | `MediaDeleteBinCommandPayload` | dispatch 时重评估影响；一个事务 |
| `media.move_assets` | `MediaMoveAssetsCommandPayload` | 批量原子；同值 no-op；未知箱/资产整批拒绝 |
| `media.set_asset_metadata` | `MediaSetAssetMetadataCommandPayload` | 一个事务；同值 no-op |

Core 错误：`INVALID_MEDIA_BIN`（名称/层级/循环/深度）、`DUPLICATE_ID`、
`ENTITY_NOT_FOUND`（未知箱/Asset）、`INVALID_ASSET`（metadata 越界）。
App 拒绝码：`MediaBinDeletionReasonCode.BIN_NOT_FOUND`。

纯浏览、选择、展开、搜索、筛选、收藏与排序不增加 history，也不改变 dirty/revision。

### 8.1 模态表单的 stale 政策

创建、重命名、删除与 Asset Info 四个模态表单都会在**打开前**捕获同一 baseline：
`workspace_revision` 与精确的 tab/session/runtime/generation/project revision
（`WorkspaceCommandTarget`）。对话框内容与目标箱/Asset 的事实都来自该 baseline 对应的
Project，payload 只用表单输入与该 baseline 的身份构造。

确认后、dispatch 前，组合根重新读取当前 command snapshot 并要求它与 baseline 完全一致：

- 一致：正常提交（同值仍为 `NO_OP`，不新增 history）。
- 不一致（工程被其它编辑改变、标签/session/runtime 身份变化、工作区 revision 变化）：
  显示显式 “stale” 提示并丢弃该表单，**零事务、零 history、零 dirty 变化**；不得读取最新
  Project 再把旧输入包装成新提交。
- 取消：零事务、零副作用。

该检查与 Router 自身的 `T+P` gate 和 `ProjectEditRequest.expected` 版本不重复：Router 保证
命令在 dispatch 时刻的上下文合法，表单 baseline 保证“用户看到的事实”与“提交的事实”是同一份
Project。删除入口另有 dispatch 时对完整当前 Project 重算影响投影的独立保护。

## 9. 验收

- `tests/core/test_media_organization.py`：值/层级/名称/深度/循环、删除提升、归属、
  metadata 约束、v0.18 往返与拒绝矩阵、语义快照与封面摘要边界。
- `tests/editing/test_media_organization_edits.py`：单事务/history/Undo/Redo/no-op、
  非空箱删除原子性、批量移动、保存重开、Relink/Replace/Reselect 保留归属。
- `tests/app/test_media_bins_product.py`：Router 命令、stale 删除拒绝、导入归属与
  未知箱整批拒绝、metadata 清除与 Undo。
- `tests/ui/test_qt_media_bins_semantic.py`：真实 Media Panel 控件与语义 Driver 的
  创建/重命名/整理/搜索组合/层级来源/删除确认与取消/metadata 编辑与清除/
  多选批量/保存重开/多标签隔离/导入到当前箱/zh_CN 文案；以及模态表单的 stale 拒绝
  （metadata、rename、create、delete review 在确认前经生产编辑/Workspace 边界注入变化，
  标签身份切换），取消、同值 no-op 与 stale 后合法重试。素材箱树键盘导航、展开/
  折叠与重命名后的身份/展开/父子保持，空箱浏览与落点，拖放到箱/未分类的一次事务
  与 Undo，批量选择在拖动中保持、取消/释放在树外零事务，拖放不依赖 Timeline 媒体
  准入，紧凑列表与卡片共享选择/拖放，以及窄面板下树改为单列且仍可键盘导航与整理；
  导入提交后的批次结果/定位与重复导入复用不改变原归属，导入结果只属于导入它的标签。
- `tests/ui/test_qt_media_import_review.py`：真实检查进度文案、逐项原因、提交摘要，以及
  Workspace 只在 Router 提交成功后报告结果（stale 批次不更新面板结果或定位目标）。
