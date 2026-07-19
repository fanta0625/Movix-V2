# Movix App Document Lifecycle v0.1 契约

## 1. 文档状态与范围

- 契约版本：`movix.document_lifecycle.v0.1`。
- 设计阶段：Movix v2 v0.12.2 实现前设计评审。
- 状态：本契约已于2026-07-17经用户审阅通过，新工程`FrameRate(30, 1)`政策已确认；2026-07-18 Batch A已完成Project snapshot与storage基础，Batch B1已完成DocumentSession基础、New/Open与完整dirty，Batch B2a已完成SAVING状态、持久mutation前置门禁与canonical Save，Batch B2b已完成Save As publication；2026-07-19 Batch C1已完成同步Close Project基础与dirty decision gate，Batch C2a已完成Close Project的active export gate、session-bound child coordinator生命周期、严格关闭顺序与pending continuation，Batch C2b已完成纯app Application Exit、active export非阻塞WAIT/CANCEL continuation与不可逆`CLOSED`提交，Batch C2c1已完成共享New/Open switch pending、双重export gate与publication/activation安全边界，Batch C2c2已完成真实`ExportCoordinator`/`AVPreviewCoordinator` switch集成与对抗性硬化。完整C2c已完成；command-state、Qt产品壳和`QMainWindow.closeEvent`仍未实现。
- 公共入口：`movix.app`；storage实际类型见第7.1节，Batch B1/B2a/B2b/C1/C2a/C2b/C2c1实际生命周期类型和方法见第4、8.2至8.6、9节，C2c2没有新增公开类型或方法。后续批次不得用当前类型边界提前声称command-state、Qt产品壳或recovery能力已经存在。
- 前置契约：Project JSON v0.2、editing history、A/V preview coordination、export coordination。

本文固定第一代单工程桌面产品的活动文档会话、完整 dirty baseline、New/Open/Save/Save As/Close/Exit、原子工程 publication、command-state 和新工程 edit rate 产品政策。它是 app 层长期行为契约，不替代 Project JSON、Core editing、preview 或 export 契约。

本文只设计 v0.12 生命周期真正需要的边界，不建立通用 application framework、多文档框架、后台保存队列或插件式 command bus。

### 1.1 当前实现基线与缺口

本评审以 2026-07-17 的实际代码和契约测试为准：

- `EditHistory.is_dirty`与`TimelineEditSession.is_dirty`继续只比较history cursor和local saved cursor；DocumentSession已用完整Project snapshot建立document baseline，Timeline undo/redo通过唯一editing session回调刷新；B2a以可选`persistent_mutation_guard`在SAVING期间先于Core/history拒绝edit/undo/redo，并为非history Project mutation公开纯app前置guard；
- `TimelineEditCoordinator.save_project()`当前直接调用`Project.save_json()`后`mark_saved()`，不能作为产品级原子Save；
- desktop bootstrap已复用app公开Project storage adapter，不再持有第二套局部原子保存helper；该adapter已覆盖完整round-trip、verified sibling temp、replace/no-clobber和结构化错误，但bootstrap仍不等于New/Open/Save As、source kind、dirty或session stale隔离；
- desktop bootstrap open已复用Project storage adapter读取，v0.1仍只在内存迁移为v0.2且不自动改写源文件；Batch B1已实现DocumentSession Open与legacy source kind，B2a对clean legacy普通Save返回`document_clean`，只对dirty legacy返回`document_save_as_required`且不执行I/O，Batch B2b已实现实际Save As publication；
- `ExportCoordinator`在start时冻结immutable plan，运行期间Project edit/undo/redo/save不改该plan；close会请求协作取消并同步等待worker，第三方调用没有强杀保证；
- Project JSON v0.2已经稳定持久化`Timeline.edit_rate`，因此本设计不需要schema变更。

这些条目描述当前实现；DocumentSession当前覆盖基础状态、完整dirty、canonical Save、Save As publication、带active export gate和child coordinator continuation的同步Close Project、Application Exit的非阻塞WAIT/CANCEL gate与`CLOSED`最终提交，以及共享New/Open OPENING switch continuation。C2c2已用Event门控真实`ExportCoordinator`和确定性失败端口驱动的真实`AVPreviewCoordinator`验证该switch边界，没有修改公开实现；当前实现仍不代表command-state、Qt产品壳、窗口`closeEvent`或recovery行为已经存在。

## 2. 目标与非目标

目标：

- app 层只有一个活动 DocumentSession；
- Project、path、source kind、dirty baseline 和 child coordinator 生命周期有唯一所有者；
- dirty 覆盖 history 与非 history Project mutation；
- New/Open/Save/Save As/Close/Exit 具有失败原子性和明确门禁；
- menu、toolbar、shortcut 和 status bar 消费同一 command-state；
- Qt、worker 或旧 session 的 stale 结果不能覆盖当前状态；
- Windows/Linux 的文件 publication 差异不进入 Core 或 Qt 业务判断；
- 新工程 edit rate 是明确产品政策，并与 Timeline、Preview 和 Export CFR 一致。

非目标：

- 修改 Project JSON schema 或把 lifecycle state 写入 Project；
- 保存 history、selection、playhead、canvas、theme、window geometry、recent paths、preview 或 export job；
- autosave、crash recovery、stale temp 全局扫描或 recovery candidate 管理；
- import、Add to Timeline、relink 或 thumbnail 的具体实现；
- 多工程 tab、多窗口 Project、后台持久化 job queue 或跨进程锁；
- source monitor、专业 frame-rate 设置页或运行中改变 Timeline edit rate；
- installer、正式 provider、发布 runtime 或分发审批。

## 3. 模块与依赖边界

```text
Qt QAction / dialog / shortcut / close event
        ↓ pure command + path/confirmation + interaction context
movix.app DocumentSession
        ├── Core Project（持久工程真相）
        ├── TimelineEditSession（平台无关 history）
        ├── AVPreviewCoordinator（瞬时 transport）
        ├── ExportCoordinator（瞬时 immutable job）
        └── ProjectStoragePort（load / verified atomic publication）
                    ↓
          standard-library platform adapter
```

边界固定为：

- `movix.core` 不依赖 editing、app、ui、media、export 或平台文件 API；
- `movix.editing` 只依赖 Core 与标准库，只保存平台无关 history entry；
- `movix.app` 拥有 document lifecycle、纯状态 DTO、dirty snapshot、命令协调和 child coordinator 引用，不导入 PySide6 或 PyAV；
- `movix.ui.qt` 拥有 `QFileDialog`、modal Widget、QAction、focus observation 和视觉投影，只提交纯 intent，不调用 `Project.save_json()`/`load_json()`；
- Project storage adapter 可以使用 `Path`、临时文件、flush/fsync、rename/replace/hard-link 等平台能力，但不持有 Qt/PyAV 对象；
- Preview/export backend 继续按各自契约持有 decoder/device/container/encoder；这些对象不进入 DocumentState、Project、history 或 storage DTO；
- provider 由 composition root 显式选择，不因 DocumentSession 切换平台或失败而 fallback。

## 4. DocumentSession 概念模型

Batch B1的公开Python名称已固定为`DocumentSession`、`DocumentState`、`DocumentStatus`、`DocumentSourceKind`、`DocumentError`、`DocumentSessionError`、`DocumentSessionErrorCode`、`NewProjectRequest`、`OpenProjectRequest`与`SaveAsProjectRequest`，均从`movix.app`显式导出。New/Open请求以`discard_dirty: bool = False`明确表达Discard授权；dirty且未授权时在operation identity与`OPENING`之前返回`document_dirty_confirmation_required`，不改变任何状态或error。Batch B2a在同一`DocumentSession`上公开无payload的`save_project()`与`guard_persistent_mutation()`，并实际执行`DocumentStatus.SAVING`；新增稳定code为`document_saving`、`document_clean`与`document_save_as_required`。Batch B2b新增`save_project_as(request: SaveAsProjectRequest) -> DocumentState`，`SaveAsProjectRequest`为不可变`target: Path`+`replace_existing: bool`，CANONICAL/LEGACY/RECOVERED无论clean/dirty均允许，成功后切换path/source/schema/baseline、调用`mark_saved()`、session_id不变、project_revision不递增、state_revision正常递增。Batch C1新增公开不可变`CloseProjectRequest(discard_dirty: bool = False)`与`DocumentSession.close_project(request) -> DocumentState`，实际执行`READY -> CLOSING -> NO_DOCUMENT`。Batch C2a新增app-owned结构化`DocumentExportLifecyclePort`（`has_active_job`、`close()`）、`DocumentPreviewLifecyclePort`（`close()`）、`attach_child_coordinators()`与`continue_close_project()`；稳定code新增`export_active`与`document_child_close_pending`。Batch C2b把export port扩展为`cancel()`，新增公开`ExitExportAction.WAIT/CANCEL`、不可变`ExitApplicationRequest(discard_dirty=False, active_export_action=None)`、`exit_application()`与`continue_exit_application()`；稳定code新增`document_export_exit_confirmation_required`，并实际执行`NO_DOCUMENT -> CLOSED`与`READY -> CLOSING -> CLOSED`。Batch C2c1在已从`movix.app`显式导出的`DocumentSession`上新增公开`continue_document_switch() -> DocumentState`；不新增公开switch enum、请求类型或错误码，复用`export_active`、`document_child_close_pending`与`document_operation_stale`。`CLOSED`是不可逆DocumentSession最终状态；`DocumentSourceKind.RECOVERED`仍只建立类型边界，不代表recovery流程已实现。

### 4.1 DocumentStatus

状态固定为：

```text
NO_DOCUMENT -> OPENING -> READY | NO_DOCUMENT
READY       -> OPENING -> READY  （成功换成新 session；失败保留旧 session）
READY       -> SAVING  -> READY
READY       -> CLOSING -> NO_DOCUMENT | CLOSED
NO_DOCUMENT -> CLOSED
```

语义：

| 状态 | active document | 允许的行为 |
| --- | --- | --- |
| `NO_DOCUMENT` | 无 | New、Open、theme、Help、Exit |
| `OPENING` | 可以仍保留旧 active document | 候选准备或旧child关闭pending；持久 mutation 与第二次切换禁用 |
| `READY` | 恰好一个 | 按 command-state 编辑、保存、预览和导出 |
| `SAVING` | 恰好一个 | Project mutation 禁用；既有 preview/export 可继续 |
| `CLOSING` | 旧 active document 在 child worker 关闭前仍保留 | 拒绝新 intent；等待协作关闭 |
| `CLOSED` | 无 | application 已关闭；所有 intent 拒绝 |

失败不创建一个会丢失 active truth 的永久 `ERROR` 文档状态：

- New/Open在候选准备或正常storage失败时回到开始前的`NO_DOCUMENT`或`READY`，旧active Project不变，并设置结构化`last_error`；候选已完整准备而旧child尚未关闭时保持`OPENING`与旧active投影；
- Save/Save As 失败回到同一 active session 的 `READY`，path、baseline、history 和 dirty 不变；
- dirty close 中 Save 失败回到 `READY` 且保持 dirty，不关闭窗口；
- child worker 尚未协作退出时保持 `CLOSING`，不得谎报 closed；
- 下一次成功操作或用户显式清除通知可以清理 `last_error`，但错误本身不成为工程真相。

### 4.2 DocumentSourceKind

活动文档来源固定为：

| kind | 判定 | Save 行为 | 初始 dirty |
| --- | --- | --- | --- |
| `CANONICAL` | observed schema 为 `movix.project.v0.2` 且产品路径最终扩展名按Unicode casefold后为`.movix`；或New/Save As成功 | Save 原子替换 active path | false |
| `LEGACY` | observed schema 为 v0.1，或路径不是产品 `.movix`（包括 `.movix.json`），即使内存已是 v0.2 | clean普通Save返回`document_clean`；dirty普通Save路由到Save As；不就地改写源文件 | false |
| `RECOVERED` | 用户从独立 recovery snapshot 激活；v0.12.4 才实现 | clean普通Save返回`document_clean`；dirty普通Save路由到Save As | true |

扩展名只决定产品 lifecycle，不决定 schema 合法性。扩展名判定在Windows/Linux共同使用casefold规则，不依赖宿主文件系统是否大小写敏感；Save As规范输出小写`.movix`。Open必须读取JSON内的`schema`；合法v0.2放在`.movix.json`中仍可打开，但按`LEGACY`处理，dirty普通Save强制路由Save As，clean普通Save则返回`document_clean`。`.movix`中的v0.1仍是`LEGACY`。其他扩展名只有通过显式All Files选择且内容schema受支持时才可打开，打开后同样是`LEGACY`。

### 4.3 活动状态与内部所有权

DocumentSession 内部拥有：

- active Core `Project`；
- active main Timeline ID；v0.12 单工程 UI 只打开 `main_timeline_id`，缺失时产品 Open 失败，但不改变 Project JSON 格式合法性；
- active canonical path 或 legacy/recovery source path；
- observed input schema 与 `DocumentSourceKind`；
- `session_id`、`state_revision`、当前 `operation_id`；
- current persistent snapshot 与 saved baseline；
- Timeline editing session/history；
- preview/export coordinator 的 app 级生命周期引用；
- 结构化 `last_error`、pending close continuation与独立pending document switch；
- 当前纯 selection/canvas 等 session state 的协调引用，但它们不参与 dirty。

公开 `DocumentState` DTO 至少投影：

```text
status
state_revision
session_id | None
operation_id | None
project_id / timeline_id | None
display_name
path | None
source_kind | None
observed_schema | None
project_revision
is_dirty
last_error | None
```

`DocumentState` 不包含 Project 实体、history entry、decoder/device/backend、QWidget/QObject、future/thread、文件 handle 或完整 JSON payload。Qt 只消费该 DTO 与专用 ViewModel，不从 Project 反向推断 lifecycle。

## 5. Session identity、revision 与 stale 隔离

三种 identity 不得混用：

- `session_id`：每次 New/Open/Recover为候选私下生成、只在**成功激活**时进入公开状态的新opaque identity；Core Project ID、文件路径或Timeline ID不能替代它；
- `operation_id`：每次 New/Open/Save/Save As/Close 的唯一 identity；
- `state_revision`：Document/command projection 的单调 revision，每次可观察状态、dirty、history、focus/selection/modal/drag、preview/export gate 或 checked state 改变时递增。

worker/result acceptance 固定为：

1. Save/Close 结果必须同时匹配当前 `session_id + operation_id`；
2. New/Open在候选准备期间生成合法唯一的私有candidate `session_id`和唯一`TimelineEditSession`，但激活前公开状态仍只投影旧`session_id`并匹配当前`operation_id`；
3. mismatch、已取消、已替代或 CLOSED 后结果全部丢弃，不更新 active Project、path、baseline、dirty、error 或 command-state；
4. stale temp 只允许由创建它的 operation 做 best-effort 清理；不得按宽泛 glob 删除其他 operation/进程的文件；
5. command 执行也携带调用方观察到的 `session_id/state_revision`，执行前由 app 再校验。

命令门禁使同一时刻最多一个 document I/O operation；identity 检查仍是防御性契约，不能因为“正常 UI 不会发生”而省略。

## 6. 完整 dirty baseline

### 6.1 持久 Project snapshot

dirty 的唯一真相是**当前持久 Project 语义**与**最近成功 publication 对应的保存基线**是否相等，不是 Qt boolean，也不等于 history cursor。

平台无关 snapshot 算法固定为：

1. 调用 `Project.validate()`；
2. 取得 `Project.to_dict()` 的规范 v0.2 值；
3. 以 UTF-8 JSON 生成 normalized bytes：object key 递归排序、数组保持 Project writer 的领域顺序、`ensure_ascii=False`、禁止 NaN/Infinity、无无意义空白；
4. 保存 normalized bytes，并计算 SHA-256 作为快速比较/诊断 signature；
5. signature 相同仍以 normalized bytes 精确比较，不能只凭 hash 把理论碰撞判为 clean。

该 normalized bytes 只服务 app dirty/baseline，不是第二套 Project JSON schema，也不要求磁盘文件使用紧凑格式。磁盘 writer 继续输出 Project JSON v0.2 的 UTF-8、2 空格缩进格式。

DocumentSession 缓存：

```text
current_snapshot
saved_baseline: snapshot | None
project_revision: non-negative monotonic integer
```

每次被 app 接受且真正改变持久 Project 的操作后重建 `current_snapshot` 并递增 `project_revision`；拒绝、no-op、selection、playback 或 export event 不递增。实现不得让 Qt 在每次 paint 中重新序列化 Project。

dirty 固定为：

```text
is_dirty = saved_baseline is None
           or current_snapshot.normalized_bytes
              != saved_baseline.normalized_bytes
```

### 6.2 editing saved cursor 的地位

`EditHistory.saved_cursor` 继续用于 Timeline history 内的局部优化、redo branch invalidation 与既有测试，但不再是完整 document dirty truth：

- 只有 Timeline edit 发生且没有其他 Project mutation 时，cursor 回到保存点通常与完整 snapshot clean 一致；
- import/relink 可以改变 Project 而不创建 history entry，此时 `cursor == saved_cursor` 但 DocumentSession 仍必须 dirty；
- Save/Save As 成功后可以调用 editing `mark_saved()` 作为优化，同时以 publication snapshot 更新完整 baseline；
- history cursor 与 baseline 不一致时，以完整 snapshot 为准；
- undo/redo 后必须刷新 snapshot，不能只复制 `TimelineEditSession.is_dirty`；
- 新 edit 删除包含旧 save cursor 的 redo branch时，history 的 `saved_cursor=None` 仍有效，但 DocumentSession 仍以 snapshot 判断最终 dirty。

Batch B1为共享所有权增加了向后兼容的实际组装边界：`TimelineEditSession`可选接收`persistent_change_callback`并公开只读`project/timeline_id`，`TimelineEditCoordinator`可选注入既有`editing_session`并公开同一实例。Batch B2a再增加可选`persistent_mutation_guard`，在move、trim start/end、delete、split、undo和redo读取或改变Core/history前返回`EditingError`；DocumentSession注入该guard并把持久变化回调绑定到完整snapshot刷新。既有未注入调用方仍按原行为自行创建局部history。

### 6.3 必须覆盖的行为

| 行为 | baseline / dirty 结果 |
| --- | --- |
| New 首次 publication 成功 | baseline=新 Project snapshot，clean，history 空 |
| 打开 canonical | baseline=加载后 v0.2 Project snapshot，clean |
| 打开 legacy | baseline=迁移后内存 v0.2 snapshot，clean；clean Save返回`document_clean`，dirty Save强制路由Save As |
| Timeline edit / Add to Timeline | current 改变，dirty；Add 是一次 history entry |
| undo 回到完整 baseline | clean，即使此前 dirty |
| redo 离开 baseline | dirty |
| import Asset | current 改变、project revision递增、dirty；默认不要求 history entry |
| relink | current 改变、dirty；v0.12.4 单独固定原子 API，不 silent rebind |
| recovery 激活 | baseline=None，history 空，dirty |
| Save / Save As 成功 | baseline=本次实际 published snapshot，clean |
| Save / Save As 失败或 publication 前取消 | baseline/path/source kind不变，dirty不被清除 |
| Save 后继续编辑 | 新 current 与baseline不同，dirty |
| active export期间编辑/undo/redo/save | dirty按当前Project与baseline计算；已启动ExportPlan不变 |
| theme/playhead/selection/canvas/window/preview/export progress | snapshot不变，不造成dirty |

打开文件的原始空白、object key 顺序或 legacy/v0.2 表达差异不直接造成 dirty；dirty 比较的是加载/迁移后的持久 Project 语义。offline 物理文件 observation 本身不改变 Project，也不造成 dirty；成功 relink 修改 URI/binding 后才 dirty。

## 7. ProjectStoragePort 与原子 publication

### 7.1 端口职责

app 需要一个可 fake 的 Project storage 边界，概念能力为：

```text
load_candidate(path, operation_id) -> LoadedProjectCandidate
publish(snapshot, target, replace_existing, operation_id) -> PublicationReceipt
```

`LoadedProjectCandidate` 至少包含完整合法 Project、observed schema、resolved path 和 main Timeline ID。`PublicationReceipt` 至少包含 target、published snapshot signature、replace intent、publication method 和如实声明的 durability level。

Batch A的公开Python映射已经固定为`ProjectSnapshot`/`create_project_snapshot()`、`ProjectLoadRequest`、`ProjectPublishRequest`、`LoadedProjectCandidate`、`ProjectPublicationReceipt`、`ProjectStorageError`、`ProjectStoragePort`、`FakeProjectStorage`和`StandardLibraryProjectStorage`，均由`movix.app`显式导出。Batch B1/B2a/B2b的DocumentSession消费该边界实现New/Open/canonical Save/Save As；没有修改snapshot/storage算法或提前实现Close。

Batch B1的New在调用storage前先规范化并冻结publication target，验证main Timeline与候选session identity，构造唯一`TimelineEditSession`并准备完整activation；规范target直接进入`ProjectPublishRequest`。publication返回后的receipt acceptance只比较类型、operation identity、snapshot SHA-256、replace intent和预先冻结的绝对target，不再调用`resolve()`、`exists()`、`stat()`或`samefile()`；成功后只提交预先准备的内存状态。候选session identity在publication失败时不进入公开`DocumentState`。

Batch B2a的Save先用真实Project snapshot接收可能尚未刷新的持久变化并与saved baseline比较；所有source kind在clean时均返回`document_clean`且不生成operation identity或执行I/O，dirty后才按source kind路由。dirty LEGACY/RECOVERED返回`document_save_as_required`，只有dirty CANONICAL生成operation identity并进入SAVING，再重新构造并冻结请求snapshot、session identity、规范target、`replace_existing=True`和成功后的active baseline。publication返回后复用同一纯receipt字段校验，再纯值核对当前session/operation/active identity；成功提交只执行history `mark_saved()`、baseline/current snapshot替换和READY状态更新。正常storage failure（publication未完成）不推进baseline/history，原工程文件与目标既有文件byte-for-byte不变；若storage已完成publication却返回伪造/mismatched receipt，app只结构化拒绝并保持原active session的path/source/schema/baseline/history/dirty，但不尝试回滚外部已发布的target——这是storage端口违约边界，不等于正常failure的文件不变保证。

Batch B2b的Save As在`_require_save_candidate()`通过后先用真实Project snapshot接收尚未刷新的持久变化，然后进入SAVING并冻结请求snapshot、session identity与规范化绝对target。`SaveAsProjectRequest`在DTO构造时即完成纯文件名/扩展名规范化（`project`→`project.movix`、`project.MOVIX`→`project.movix`、`project.json`→`project.movix`、`project.movix.json`→`project.movix`，其他后缀替换为`.movix`），相对路径在构造时直接拒绝；DTO构造不执行任何文件系统I/O，父目录`resolve(strict=False)`仍在`save_project_as()`的publication preparation阶段执行以便映射结构化路径错误。`replace_existing`必须显式传入，false为竞态安全no-clobber，true才允许replace。CANONICAL/LEGACY/RECOVERED无论clean/dirty均进入同一publication路径。publication返回后复用B2a的纯receipt校验（operation_id、SHA-256、replace intent、target identity）和session/operation/active identity纯值核对；成功提交切换active path为新target、source kind为CANONICAL、observed schema为v0.2、baseline为冻结snapshot，调用history `mark_saved()`，session_id不变，project_revision不因Save As本身递增，state_revision正常递增。正常storage failure（publication未完成）保持原path/source/schema/baseline/history/dirty，原工程文件与目标既有文件byte-for-byte不变；若storage已完成publication却返回伪造/mismatched receipt或测试注入stale session，app只结构化拒绝并保持原active session，但不尝试回滚外部已发布的target。

Qt 不实现或调用该端口；Core 也不依赖它。现有 `Project.save_json()/load_json()` 可以作为序列化/解析能力被 adapter 复用，但当前直接覆盖式 `TimelineEditCoordinator.save_project()` 不能作为产品 Save。

### 7.2 保存前冻结与验证

Save/Save As 进入 `SAVING` 后禁止所有持久 Project mutation，并冻结本次 Project snapshot。publication 固定顺序：

1. `Project.validate()`；
2. 生成规范 v0.2 pretty JSON bytes 与第6节 normalized snapshot；
3. 在内存重新解析 pretty JSON，构造完整 Project、`validate()`，并确认 normalized snapshot完全相等；
4. 在目标同目录 exclusive 创建 sibling temp；
5. 完整写入、flush、按平台能力 `fsync` 文件并关闭 handle；
6. 从 temp 重新完整读取、迁移/验证并确认 snapshot相等；
7. 在 publication 边界再次执行 replace/no-clobber intent；
8. 通过平台 adapter 原子 publish；
9. publication helper 返回后不再对目标执行可能把已提交成功反报为失败的 I/O；
10. app 只在匹配当前 session/operation 的成功 receipt 后更新 path/source kind/baseline并回到 `READY`。

同目录 sibling temp 用于保持同一文件系统。命名空间固定包含明确产品标记和 operation identity，例如：

```text
.<target-name>.movix-save-<operation-id>-<random>.tmp
```

v0.12.2 只清理当前 operation 明确创建的 temp。跨启动 stale temp 扫描、recovery index 和用户可见恢复属于 v0.12.4。

### 7.3 replace、no-clobber 与 durability

- 普通 Save 对 active canonical path 使用 `replace_existing=True`；
- New/Save As 默认 `replace_existing=False`；目标已存在时 Qt 先显示明确覆盖确认，确认后 app 才收到 `replace_existing=True`；
- Qt 的 `exists()` 检查只服务交互，不替代 adapter 在 publication 时的竞态安全判断；
- replace 使用平台可证明的同文件系统 atomic replace；
- no-clobber 在 Windows/Linux 分别使用能保证“目标出现即失败”且 publication 原子的 adapter 策略；不能用 `exists()` 后普通 replace；
- 文件系统无法提供所请求原子语义时返回结构化 `document_atomic_publish_unsupported`，不能降级为直接覆盖；
- Windows/Linux rename/replace、hard-link、sharing violation、case sensitivity、symlink 和 directory fsync 差异只存在于 storage adapter 与测试；
- receipt 必须区分 file-data synced、directory-entry synced 或平台未声明的 durability。atomic publication 不等于所有平台断电后必然持久，UI/文档不得扩大承诺。

失败或取消时 best-effort 删除本 operation temp；清理失败只进入 diagnostics，不得覆盖主要错误，也不得删除旧工程或其他 temp。

## 8. New、Open、Save、Save As、Close 与 Exit

### 8.1 共同切换门禁

New/Open/Close/Exit 在执行切换前固定检查：

1. 没有第二个 document operation；
2. 没有 active Timeline drag 或 blocking modal；
3. 没有 saving/import commit；
4. 没有 active export job；New/Open/Close Project 返回 `export_active`，Exit/窗口关闭则让用户选择返回编辑、等待，或协作取消并等到 terminal；
5. active dirty document 已走 Save/Discard/Cancel。

Export 运行期间仍允许编辑、undo/redo和Save；只禁止 Project/session 切换。Preview 在保存期间可以继续。Save期间新的Project mutation、New/Open/Close与新Export start禁用；已有Export继续其冻结plan。

dirty gate 的 Discard 是“允许在**成功切换/关闭 commit时**放弃内存变化”，不是立即销毁旧 session。New/Open 候选随后失败时，旧 active Project仍保持可用；Save分支已经成功保存产生的baseline更新则保留。

Batch C1落实了第二个document operation/SAVING gate、真实Project snapshot接受与dirty gate。Batch C2a在同一Close入口中把结构化export child的`has_active_job`查询放到snapshot之前：active时返回`export_active`，不进入CLOSING、不接受snapshot、不分配operation identity、不调用child且不执行storage I/O；进入CLOSING后在实际`export.close()`前再次查询，以覆盖初始gate后的竞态。Batch C2b的Exit入口沿用status/document operation gate，但把active export决策放在snapshot之前：active且没有`WAIT/CANCEL`时返回`document_export_exit_confirmation_required`，状态、revision、snapshot、identity、history、文件和child effect均不变；获得显式决策后才接受snapshot，dirty未授权仍先返回`document_dirty_confirmation_required`且绝不提前调用`cancel()`。drag/modal/import gate仍待后续command-state/Qt批次；DocumentSession不接受调用方可伪造的`export_active: bool`。

Batch C2c1令READY下New/Open共用精确入口顺序：status/request/operation gate → 当前session的`export.has_active_job` → 从真实Core Project生成并接受snapshot → dirty confirmation/Discard → switch operation identity与OPENING → candidate I/O。初始export active时立即返回`export_active`，不接受snapshot、不检查dirty、不生成identity、不执行load/publication或child effect；查询抛异常或返回非bool也在同一原子边界结构化拒绝。export terminal后新观察到的合法Project mutation先推进current snapshot、dirty、`project_revision`与`state_revision`，随后dirty未授权在candidate I/O前返回；这次权威观察不因后续candidate失败而回滚。New/Open不调用`cancel()`或`wait_for_terminal()`。

### 8.2 New Project

流程固定为：

```text
通过共同门禁/dirty gate
    -> Qt 已选择并确认目标 .movix path
    -> cancel: 无 app I/O、旧session不变
    -> app 以已确认edit rate构造 Project + main Timeline + V1/A1空Track
    -> 完整验证、snapshot、私有candidate session/editing准备
    -> 首次原子publication
    -> 接受publication receipt并安装OPENING pending
    -> 再次确认旧export terminal
    -> export.close() -> preview.close()
    -> 纯内存激活先前准备的candidate、空history、clean
```

目标已存在必须显式确认。规范化target若等于当前active document path，在publication前返回`document_invalid_path`且`details.reason=target_is_active_document`；当前不调用`samefile()`，hardlink/symlink别名仍是剩余风险。构造、序列化、temp写入、验证或正常publication任一步失败时不激活部分Project、不替换旧active session、不触碰旧child、不覆盖未确认目标。receipt已接受后publication与app activation成为两个提交域：若旧child随后关闭失败，已发布目标文件必须保留，app保持OPENING并继续投影旧session；continuation只续接冻结candidate和剩余child步骤，绝不重新publication或删除用户文件。

正常publication failure表示storage没有提交target，app维持旧session且沿用“目标未改变”的失败保证。若storage已经publication却返回operation ID、snapshot hash、replace intent或target不匹配的receipt，则属于storage端口违约：app在任何旧child close或candidate activation前拒绝receipt并保持旧READY session，但不能删除、回滚或假定外部target不存在。operation identity mismatch按stale result拒绝，其余receipt字段mismatch按publish阶段verify拒绝；两者都不得被描述成普通publication failure。

### 8.3 Open Project

流程固定为：

1. 通过共同门禁/dirty gate；
2. Qt 返回用户明确选择的 path；dialog cancel无app operation；
3. storage读取UTF-8 JSON并记录observed schema；
4. `Project.from_dict()`完成v0.1→v0.2内存迁移和完整Core校验；
5. 产品层要求非空`main_timeline_id`并能取得该Timeline；
6. 计算current/baseline snapshot；不访问媒体文件，不因offline拒绝合法Project；
7. 私下生成唯一candidate session identity与唯一空history editing session，并安装OPENING pending；activation前公开状态仍投影旧session；
8. 再次确认冻结export terminal，按`export.close() -> preview.close()`关闭旧child；
9. 纯内存原子替换active session，新session history为空、position=0、selection=None、canvas=None、dirty=false；
10. 根据schema+扩展名设置CANONICAL或LEGACY。

JSON损坏、unsupported schema、缺main Timeline或其他校验/准备失败只更新结构化error；旧active Project、path、history、preview/export和dirty不变。OPENING pending冻结已解析candidate；源文件随后变化不触发重新load、重新parse或重新validation。offline media在激活后由media observation投影警告，不触发binding fallback。

### 8.4 Save

- Batch B2a实际公开入口为`DocumentSession.save_project() -> DocumentState`；无外部payload，不增加空request DTO；
- 先从active真实Project生成完整snapshot并接收尚未刷新的持久变化，再与saved baseline比较；clean时不论source kind均返回`document_clean`，不生成operation identity、不进入SAVING且不执行I/O；
- dirty后才判断source kind：LEGACY/RECOVERED返回`document_save_as_required`，由后续Qt打开Save As流程且不就地写源path；只有CANONICAL进入本节publication；
- READY→SAVING时冻结snapshot并锁定Project mutation；
- active export可以继续，仍使用启动时plan；
- publication成功且receipt identity匹配后更新baseline，调用history `mark_saved()`作优化，回READY/clean；
- 失败回READY，保持path/source kind/baseline/history/current Project和dirty；
- v0.12.2不提供保存中途用户取消。OS/window close可登记pending close，等待Save terminal；Save失败时不得关闭。

### 8.5 Save As

Batch B2b已实现`DocumentSession.save_project_as(request: SaveAsProjectRequest) -> DocumentState`，公开不可变请求类型`SaveAsProjectRequest(target: Path, replace_existing: bool)`从`movix.app`显式导出。实现规则：

- CANONICAL、LEGACY、RECOVERED均可调用，无论clean或dirty；
- dialog cancel没有I/O，不改变任何状态（调用方在Qt层完成）；
- `SaveAsProjectRequest`在DTO构造时即完成纯文件名/扩展名规范化（不执行文件系统I/O），构造后`request.target`即为规范化后的绝对`.movix`路径；父目录`resolve(strict=False)`仍在`save_project_as()`的publication preparation阶段执行；
- 扩展名规范化规则：`project`→`project.movix`（追加）、`project.MOVIX`→`project.movix`（casefold后缀）、`project.json`→`project.movix`（替换后缀）、`project.movix.json`→`project.movix`（剥离`.json`并casefold）、其他后缀→`project.movix`（替换后缀）；相对路径在请求构造时直接拒绝；
- existing target覆盖只由`replace_existing: bool`表达且必须显式传入；
- 成功publication后才把active path切到新target、source kind切为CANONICAL、observed schema切为v0.2并更新baseline/clean；
- 正常storage failure（publication未完成）保持旧path/source kind/baseline/history/Project/dirty，旧文件和目标既有文件byte-for-byte不变；
- 若storage已完成publication却返回伪造/mismatched receipt或测试注入stale session，app只结构化拒绝并保持原active session的path/source/schema/baseline/history/dirty，但不尝试回滚外部已发布的target——这是storage端口违约边界，不等于正常failure的文件不变保证；
- Save As不是Project clone或多文档打开；成功后当前session继续使用新path，`session_id`不变、`state_revision`递增；Project内容未变，因此`project_revision`不递增；
- 复用B2a的SAVING状态、mutation guard、冻结请求snapshot/session/operation/target、storage failure handler和stale receipt纯值校验。

### 8.6 Close Project 与 Exit

Close/Exit共用生命周期释放顺序；`Close Project`在active export期间不可发起，Exit可以进入export gate：

```text
Close Project: active export -> export_active（不等待、不取消）
Exit: active export -> 显式WAIT或CANCEL；返回编辑不再次调用app
    -> active save/import gate
    -> dirty gate（Save / Discard / Cancel）
    -> status=CLOSING
    -> export coordinator.close()
    -> preview coordinator.close()
    -> 释放editing/session引用
    -> Close: NO_DOCUMENT
       Exit: CLOSED
```

- clean document不显示dirty对话框；
- dirty + Save：CANONICAL执行Save，LEGACY/RECOVERED执行Save As；成功后继续close，失败/cancel回READY；
- dirty + Discard：不写磁盘；v0.12.4 recovery snapshot是否清理由recovery契约决定；
- dirty + Cancel：无状态改变；
- active export取消必须等coordinator terminal/close，不能强杀；第三方调用不返回时保持CLOSING并提示等待，不能谎报closed；
- 没有active document的Exit直接关闭application级资源。

Batch C1已实现上述长期流程中**没有child coordinator注册时**的同步Close Project基础：

- 公开`CloseProjectRequest(discard_dirty: bool = False)`与`close_project()`；NO_DOCUMENT、SAVING、其他operation active、invalid Project及非法/重复operation identity均在`CLOSING`前结构化拒绝且不执行storage I/O；
- 未授权Close先从真实Project生成并接受完整snapshot，再以更新后的current snapshot比较saved baseline；尚未refresh的合法非history mutation先更新current snapshot、`is_dirty`、`project_revision`与`state_revision`，随后在operation identity/CLOSING前触发`document_dirty_confirmation_required`。已经观察到的dirty不重复更新snapshot或revision；两种情况都不消耗Close operation identity、不执行storage I/O并保持既有last_error；
- clean或显式Discard通过后生成唯一operation identity，进入CLOSING时仍保留旧active Project/path/source/schema/snapshot/baseline/editing/history，commit时一次释放这些DocumentSession所有权并进入NO_DOCUMENT；`project_revision`只在前置snapshot接受发现新Project变化时递增，Close转换本身不改变它；`state_revision`除可能的前置snapshot接受外，在CLOSING和NO_DOCUMENT各递增一次；
- dirty + Save不把保存payload或算法嵌入Close：调用方先接收dirty confirmation，CANONICAL调用既有`save_project()`，LEGACY/RECOVERED按既有`document_save_as_required`路由`save_project_as()`，保存成功变clean后再次调用Close；保存失败或Save As dialog取消时不调用第二次Close；
- dirty + Cancel是调用方不再次调用DocumentSession，完全不改变状态且不产生`document_close_cancelled`；dirty + Discard不写磁盘、不删除或改写原工程文件；
- Close commit后清空session/operation identity与所有active投影并清理既有last_error；外部仍引用旧`TimelineEditSession`时，mutation guard稳定返回`document_operation_stale`，不得改变已关闭或未来新session。

Batch C2a在C1基础上完成Close Project child lifecycle：

- `attach_child_coordinators(session_id=..., export=..., preview=...)`只允许当前READY session；至少提供一种child，同种child只允许注册一次，stale/empty/duplicate均原子结构化拒绝。注册不执行storage I/O、child close或Project mutation；成功只按gate变化递增`state_revision`，不递增`project_revision`；
- 初始Close gate顺序固定为active document/status、`export.has_active_job`、snapshot接受与dirty、operation identity、CLOSING。active export只返回`export_active`，不等待、不取消且不改变DocumentState/history/file；
- 进入CLOSING前冻结session/operation/active document、两类child引用和当前步骤；实际释放顺序严格为`export.close() -> preview.close() -> editing/document release`；child返回的具体对象被忽略，app不导入export/preview具体状态类型；
- CLOSING后再次确认export未变为active；若变为active、child查询/close抛出异常或当前步骤不能完成，返回`document_child_close_pending`并保持CLOSING，Project/path/source/schema/snapshot/baseline/history/editing继续可观察；
- `continue_close_project()`只复核冻结identity并续接剩余步骤，不重新执行dirty gate、不生成新operation identity。export成功后preview失败时不会重复export close；stale continuation不得关闭child或释放新session；
- 全部child正常返回后才提交NO_DOCUMENT并清除pending、child强引用、editing和active document；无child路径继续保持C1同步语义。

Batch C2b在C2a基础上完成纯app Application Exit：

- `ExitExportAction.WAIT`不调用`cancel()`或`wait_for_terminal()`；active时`exit_application()`/`continue_exit_application()`立即返回当前`CLOSING`投影，由后续Qt/controller在export状态变化或定时投影时再次调用continuation，不能阻塞UI线程；
- `ExitExportAction.CANCEL`只在snapshot/dirty gate通过并进入CLOSING后调用一次`cancel()`；正常返回只表示协作取消intent被接受，不表示job terminal。只要`has_active_job`仍为true，就保持CLOSING且不得调用`export.close()`、`preview.close()`或释放document；
- `cancel()`抛出异常映射为`document_child_close_pending`并保留Project/editing；continuation只重试尚未正常返回的cancel步骤。cancel已接受后不会重复发送；
- 初始观察没有active export但进入CLOSING后出现active job时，没有显式CANCEL就保守WAIT，不自动取消；调用方基于稍旧投影提供WAIT/CANCEL而job已terminal时直接继续，不把“动作已无必要”视为错误；
- export terminal后才复用`export.close() -> preview.close() -> editing/document release`；成功目的地由pending显式冻结为Close的`NO_DOCUMENT`或Exit的`CLOSED`，两个continuation不能交叉续接；
- `NO_DOCUMENT` Exit不生成session/operation/Project payload、不执行storage I/O，`state_revision`只递增一次；active document Exit不因Exit本身增加`project_revision`，成功后清除Project/path/source/schema/snapshot/baseline/editing/child/pending/session/operation引用与`last_error`；
- `CLOSED`不可逆；New/Open/Save/Save As/Close/Exit、Close/Exit/Switch三类continuation、child attach及persistent mutation/refresh intent均在I/O、identity、Project/history和child effect前结构化拒绝，旧editing session稳定返回`document_operation_stale`。

Batch C2c1在OPENING中完成共享New/Open document switch lifecycle：

- 私有pending独立于Close/Exit的pending，冻结switch purpose（New/Open）、EXPORT/PREVIEW/ACTIVATE步骤、旧active/session/operation identity、当前未关闭child引用、完整prepared candidate、candidate path，以及New已接受的publication receipt/commit标记；New与Open共用同一结构，只由publication evidence区分；
- candidate在触碰旧child前完成Core/main Timeline验证、snapshot、path/source/schema、私有唯一session identity与唯一`TimelineEditSession`准备；New还必须完成publication和receipt acceptance，Open完成load/migration/validation。candidate identity在activation commit前不进入公开`DocumentState`；
- pending安装后再次查询冻结export的`has_active_job`。若竞态变active、查询失败/非bool或child close失败，返回`document_child_close_pending`并保持OPENING与旧active投影；不cancel、不阻塞、不等待、不重新load/publish/prepare。错误details稳定包含`purpose`、`switch_step`、`child_kind`、`reason`、`publication_committed`与`candidate_path`；
- continuation公开为`continue_document_switch()`，只复核冻结identity并续接剩余步骤。export成功后立即推进PREVIEW并释放对应旧引用；preview失败不重复export close。全部child成功后才释放旧editing/document并执行纯内存activation；commit不再做path/storage/Project校验、identity factory或editing session构造；
- New publication成功而child失败时，外部文件已经属于成功提交域：目标保留、不删除、不回滚，publication恰好一次；全部child关闭后激活同一冻结candidate。Open pending期间也不重新读取源文件；
- Close、Exit与Switch continuation purpose严格隔离；任何交叉调用、stale pending/session/operation都在child effect或activation前返回`document_operation_stale`并携带`expected_purpose/actual_purpose`，不能释放或覆盖未来新session；
- 成功激活清除旧active/editing/children/pending/operation，安装candidate并进入READY；旧editing稳定stale，新history唯一且为空。New/Open仍只返回`export_active`，不共享Exit专属WAIT/CANCEL。

Batch C2c2已完成真实coordinator switch硬化：Event门控真实`ExportCoordinator`覆盖New/Open初始active gate与candidate后二次竞态；真实`AVPreviewCoordinator`覆盖audio decoder关闭失败和两个decoder成功后audio device关闭失败，continuation只重试内部剩余资源步骤；已附加child的New publication补齐四类receipt端口违约。测试线程只用有限timeout释放Event并等待worker terminal，app路径仍不调用`wait_for_terminal()`、不取消switch export。C2c2不实现command-state、QAction、`QMainWindow.closeEvent`、Qt dialog、recovery snapshot或Qt产品壳；完整C2c已经完成，但完整DocumentSession与v0.12.2仍未完成。

## 9. Child coordinator 生命周期

- 每个active `session_id`最多有一个Timeline editing session、一个正式A/V transport和一个ExportCoordinator；
- app以`DocumentExportLifecyclePort`与`DocumentPreviewLifecyclePort`结构化拥有child生命周期，不导入`movix.export`具体类型、`ExportState`、`ExportStatus`、Qt或PyAV；export port固定为`has_active_job`、`cancel()`与`close()`，其中`cancel()`正常返回不等于terminal，`has_active_job`仍是app-owned terminal gate的唯一真相；`ExportCoordinator`与现有`AVPreviewCoordinator.close()`直接满足该边界；
- lifecycle port的`close()`正常返回只表示该child已经完整关闭；抛出异常表示当前关闭步骤尚未完成。具体coordinator必须提供retry-safe close：再次调用只续接或安全重试未完成步骤，不得把partial close伪装成无异常的成功返回；app也不得用第二次no-op返回掩盖已知的partial close；
- child必须用当前READY `session_id`显式注册；stale session、无active document、非READY、empty或duplicate注册均无副作用；
- 新session不会复用旧session history、preview generation、export job/request/receipt或selection；
- Open/New候选Project在完整验证成功前不创建对用户可见的active child state；
- session切换入口发现active export时New/Open/Close均返回`export_active`；New/Open候选完成后再次确认冻结export terminal，terminal前不得调用`export.close()`、关闭preview或释放document，随后`ExportCoordinator.close()`清除Project/backend/request/future/receipt引用；只有Exit使用非阻塞WAIT/CANCEL；
- `has_active_job`查询与随后另一个对象上的document switch/`export.close()`不是跨对象原子事务；初始与candidate后的双重查询缩小但不能消除query-close竞态。composition root/后续command-state仍必须在OPENING后禁止新export start；本契约不声称通过跨对象锁消除了该剩余风险；
- preview close开始后立即封锁play/pause/seek/refresh/retry/pump等新transport操作并丢弃stale frame/error；`AVPreviewCoordinator`分别记录worker cancellation、audio decoder、video decoder与audio device关闭进度，失败重试不重复已经成功的资源步骤，只有全部步骤正常完成后才设置`PlaybackStatus.CLOSED`并让后续close幂等。DocumentSession的session identity是外层第二道隔离；
- worker或adapter启动失败可以在新document激活后成为preview/export结构化运行时错误，不得把Qt/PyAV对象塞回Project；
- document save不重建preview/export，不改变playhead或activeExportPlan；
- New/Open/Close Project遇到active export均只返回`export_active`，不等待、不取消；只有Application Exit可以在dirty gate后执行非阻塞WAIT/CANCEL continuation；
- DocumentSession close/switch不强杀线程，不绕过各child契约的协作close；child close失败时Close/Exit保持CLOSING，New/Open保持OPENING，各自continuation只续接未完成步骤且不能交叉。

## 10. Command-state 契约

### 10.1 统一数据模型

一个不可变command projection至少包含：

```text
command_id: stable string identity
enabled: bool
reason_code: stable string | None
user_text: localized display text | None
visible: bool
checked: bool | None
session_id: opaque string | None
state_revision: non-negative integer
```

规则：

- `enabled=True`时`reason_code=None`；disabled时必须有稳定reason code；
- `user_text`用于tooltip/status bar，可本地化，不是业务判断字段；
- `checked`只用于theme、Media Panel等真实二态命令；普通命令为None；
- `visible=False`用于当前产品阶段尚未实现的命令；production UI不以永久disabled占位伪装功能；
- menu、toolbar、shortcut和status bar都消费同一projection；QAction可以被menu/toolbar复用；
- Qt不得读取Widget enabled、标题中的`*`、Panel文本或Project实体来反推命令合法性。

### 10.2 稳定 identity

v0.12.2至少固定以下identity族：

```text
document.new / document.open / document.open_recent
document.close / document.save / document.save_as / application.exit
edit.undo / edit.redo / edit.split / edit.delete
view.media_panel / view.timeline_zoom_in / view.timeline_zoom_out
view.timeline_zoom_reset / view.theme_light / view.theme_dark
playback.toggle / playback.begin / playback.previous_frame
playback.next_frame / playback.retry
export.open_panel / export.start / export.cancel / export.retry
export.open_output
help.about
```

后续 `media.import/add/relink`、`preferences`、`diagnostics/open_logs` 可以预留identity，但在能力实现前`visible=False`。不得用不同中文/英文label创建不同command identity。

### 10.3 交互上下文

Qt只向app提供纯interaction observation：

```text
focus_scope = GLOBAL | TIMELINE | PREVIEW | MEDIA | TEXT_INPUT
modal_active: bool
timeline_drag_active: bool
selection summary
panel/theme checked state
```

menu/toolbar取得临时focus时保留触发前content focus scope。app结合DocumentState、history、preview/export state与该纯context生成command projection，不导入QWidget类型。

### 10.4 禁用原因与主要规则

稳定reason code至少包括：

```text
no_document
document_opening
document_saving
document_closing
document_clean
document_save_as_required
modal_active
timeline_drag_active
export_active
export_job_active
no_selection
focus_outside_scope
nothing_to_undo
nothing_to_redo
preview_error
timeline_empty
canvas_unselected
feature_unavailable
command_state_stale
```

主要生成规则：

| 条件 | 影响 |
| --- | --- |
| NO_DOCUMENT | 只启用New/Open/theme/Help/Exit |
| OPENING/CLOSING | 除必要的task-local cancel/wait投影外，document/edit命令全禁用 |
| SAVING | Project mutation、New/Open/Close、新Export禁用；preview/view/theme与既有Export task仍可用 |
| READY clean | Save禁用`document_clean`；Save As可用 |
| READY LEGACY/RECOVERED | dirty时普通Save启用但执行固定进入Save As；clean LEGACY的Save禁用`document_clean`而Save As仍可用；任何情况都不能直接覆盖源path |
| active export | edit/undo/redo/Save可用；New/Open/Close Project禁用`export_active`；Exit保持可用并进入wait/cancel gate；Start禁用`export_job_active`；Cancel按ExportState启用 |
| modal active | 全局shortcut不执行；dialog local action接管 |
| active drag | Delete/Split/Undo/Redo/zoom/Save/Save As和session switch禁用；Esc只取消未提交drag |
| TEXT_INPUT focus | Delete/Space/Home/Left/Right/Ctrl+Z等由文本控件处理；Timeline/Playback shortcut禁用 |
| 无Clip selection | Split/Delete禁用`no_selection` |
| history不可undo/redo | 对应命令禁用`nothing_to_undo/nothing_to_redo` |

### 10.5 stale projection 与执行前复核

command invocation必须携带调用方观察到的`session_id + state_revision`：

1. revision/session mismatch时app返回`command_state_stale`和最新projection，无副作用；
2. identity匹配后app仍重新检查当前document status、dirty、history、selection、focus、drag、modal、preview/export和payload；
3. QFileDialog存在检查、QAction enabled或shortcut context都不能替代app复核；
4. 失败返回结构化reason/error并刷新command snapshot，不弹无关modal；
5. 同一命令从menu、toolbar或shortcut到达app时使用完全相同的执行入口。

## 11. 新工程 edit rate 产品政策

### 11.1 方案评估

| 方案 | 评价 | 结论 |
| --- | --- | --- |
| 固定产品默认 | New可在导入前完成；普通用户无需理解帧率；Timeline/Preview/Export一致且可测 | 已确认 |
| New时让用户选择23.976/25/29.97/30等 | 在没有素材时要求普通用户作专业选择，增加首要路径负担 | v0.12拒绝 |
| 根据首个媒体推导 | New发生在Import前；多流/VFR/多素材没有唯一答案，且会让metadata静默拥有工程语义 | 拒绝 |
| 按系统地区、canvas或export preset猜测 | 不透明、不可移植，且横/竖画布与时间rate正交 | 拒绝 |

### 11.2 已确认政策

v0.12新工程固定使用：

```text
FrameRate(30, 1)
```

确认理由：

- 面向普通创作者和在线分享，30 fps是比25 fps更中性的首版桌面/社交产品默认；
- exact integer 30易理解，不把`30000/1001`的广播历史复杂度暴露给用户；
- 当前ExportPlan allowlist明确支持30/1，Preview和Core精确时间无需新增能力；
- New在Import前创建，固定政策避免first-media inference、多素材冲突和Project rate迟改；
- 任何固定rate都会对不同cadence素材做确定性重复/丢弃；选择30/1不能消除该取舍，但能把规则固定、可测试且不静默改变工程。

### 11.3 已知素材后果

在既有Core conform与Preview/Export节目选择语义下，输出Timeline仍保持时长与A/V同步，但运动cadence可能改变：

| source cadence | 30/1 Timeline/Export后果 |
| --- | --- |
| 30/1 | 一对一cadence |
| 30000/1001 | 约每33.37秒重复一次输出frame以维持exact 30 CFR |
| 25/1 | 每秒约5个输出frame由既有source frame重复 |
| 24000/1001 | 每秒约6.024个输出frame由既有source frame重复 |
| 24/1 | 每秒约6个输出frame重复 |
| 50/1 | 每秒约20个source frame不被30 CFR选择 |
| 60000/1001 | 约一半source frame不被选择 |
| 60/1 | 每两个source frame选择一个；与30/1为兼容整数倍率 |
| VFR/unknown | 继续按真实presentation PTS选择，不使用header average/base/guessed rate改写Project |

这不是自动变速；Timeline duration、source time与48 kHz audio grid保持精确。UI可以在后续提供诊断信息，但v0.12不弹专业cadence设置或自动改Project rate。

### 11.4 v0.12.3 Add to Timeline 的 Core conform 约束

新工程固定30/1后，v0.12.3 Add to Timeline必须由app根据既有Core契约显式选择video Clip的`ConformPolicy`：

- source声明已知CFR且`source_rate.is_compatible_with(timeline.edit_rate)`为false时，使用`ConformPolicy.NEAREST_FRAME`；25、24、`24000/1001`、`30000/1001`、50及`60000/1001`对30/1均属于该路径；
- source声明已知CFR且两者为兼容整数倍率时沿用`ConformPolicy.NONE`；30/30与60/30属于该路径，并继续满足source range边界对齐约束；
- VFR或unknown没有可供Core执行fixed-rate兼容检查的可靠source rate，只能使用`ConformPolicy.NONE`，Preview/Export继续按真实presentation PTS执行raw PTS zero-order hold；不得把header average/base或猜测rate写回Project；
- linked audio Clip继续使用`ConformPolicy.NONE`，不把video conform政策扩展到audio；
- Qt、媒体metadata层和export preset不得自行选择conform；v0.12.3的Add intent必须一次性提交完整合法的video/audio Clip集合，并保持单次undo语义。

这是新工程30/1政策对既有Core契约的影响回写，不修改Core或Project JSON，也不在v0.12.2实现import、Add to Timeline、cadence判断或conform选择。

### 11.5 对各层的约束

- New只由app产品政策创建`Timeline.edit_rate=30/1`；Qt不传裸数字、不看媒体metadata；
- `AVPreviewState.video_time`按30/1 floor，`position`仍是连续精确Time；
- frame-aligned move/trim/split与Timeline ruler使用同一30/1；
- Export CFR严格等于持久Timeline edit rate，不能由canvas/provider修改；
- Project JSON v0.2已经持久化Timeline `edit_rate`，无需schema变更；
- 打开已有工程保留其持久rate，不迁移到30/1；当前export allowlist外的既有rate仍由ExportPlan结构化拒绝；
- v0.12不允许创建后修改edit rate。未来若增加创建时选择或修改既有Timeline rate，必须另行设计Clip边界、history、Preview/Export与Project迁移语义。

本节的30/1是已确认产品政策，只适用于新工程；Batch B1的DocumentSession New已落实该政策，已有工程仍保留持久edit rate。bootstrap当前25/1默认未修改；Qt、import与conform实现仍须后续批次授权。

## 12. 结构化错误边界

Document lifecycle error至少区分：

```text
document_operation_active
document_operation_failed
document_saving
document_clean
document_dirty_confirmation_required
document_no_active_project
document_invalid_path
document_target_exists
document_source_not_file
document_access_denied
document_invalid_json
document_schema_unsupported
document_project_invalid
document_main_timeline_missing
document_save_as_required
document_temp_create_failed
document_write_failed
document_verify_failed
document_disk_full
document_permission_denied
document_replace_failed
document_atomic_publish_unsupported
document_operation_stale
export_active
document_export_exit_confirmation_required
document_child_close_pending
```

- Core loader的稳定`ErrorCode/path/details`应作为cause/details保留；app不解析英文message；
- platform adapter把OSError分类到稳定document code，原始异常只进diagnostics；
- user cancellation是明确的cancel result，不伪造error；
- Close Cancel由调用方不调用app表达，不新增`document_close_cancelled`；
- 任一error/cancel不得修改Project、history、baseline、dirty、旧path、旧文件或已有成功export output。

## 13. 自动测试设计

v0.12.2实现至少新增平台无关app/fake storage契约测试：

1. NO_DOCUMENT→New成功只在publication后激活，clean、空history并使用已确认的30/1；
2. New dialog取消、existing target未确认、temp写入/verify/replace失败均不创建active session、不覆盖旧文件；
3. 有旧active session时New/Open候选失败保持旧Project/path/history/dirty；
4. Open corrupt JSON、unsupported schema、invalid Project、missing main Timeline原子拒绝；
5. Open canonical clean；Open v0.1或`.movix.json` clean但source kind LEGACY；clean普通Save返回`document_clean`，dirty普通Save强制路由Save As；
6. Open含offline URI成功，不访问媒体、不fallback binding；
7. Timeline edit、undo/redo回到/离开baseline的dirty正确；redo branch丢弃不误清dirty；
8. fake import/relink Project mutation在history cursor不变时仍dirty；
9. recovery source baseline=None且dirty、history空；
10. Save成功才更新baseline/mark_saved；permission/disk/temp/verify/replace失败保持dirty和旧文件byte-for-byte；
11. Save As成功切path/kind/baseline；失败保持旧path/source/history/dirty和两个目标文件；
12. normalized snapshot忽略object key顺序/pretty空白，但任一持久字段变化导致dirty；
13. theme/playhead/selection/canvas/window/preview/export progress不改变snapshot、project_revision或dirty；
14. SAVING期间edit/undo/redo/import/relink/New/Open/Close/new Export被结构化拒绝；
15. active Export期间edit/undo/redo/Save允许且不改变started ExportPlan；New/Open/Close Project拒绝，Exit/窗口关闭进入wait/cancel gate且只在terminal后提交关闭；
16. dirty close的Save/Discard/Cancel三分支，Save失败不关闭；legacy Save分支进入Save As；
17. save/open result的session/operation mismatch被丢弃，不能覆盖新session；
18. stale command-state invocation返回`command_state_stale`，即使旧QAction显示enabled也无副作用；
19. menu/toolbar/shortcut对同command identity得到相同enabled/reason；TEXT_INPUT/modal/drag/focus规则一致；
20. Project storage Windows/Linux fake覆盖replace/no-clobber、sharing violation、atomic unsupported、cleanup失败和durability receipt；平台差异不进入Core；
21. Close按export→preview→editing顺序协作释放，stale child event不跨session；
22. 全部失败/取消保持Project canonical dict、history cursor、baseline、dirty、recovery候选和既有成功output不变量。

Batch C1新增19项DocumentSession契约测试，覆盖NO_DOCUMENT/type/identity拒绝、clean CANONICAL/LEGACY Close、真实snapshot接受与invalid/dirty gate、Discard无I/O、Save/Save As两步续接、Cancel不调用app、CLOSING中间态与全部重入拒绝、commit引用释放、revision/last_error、旧editing stale隔离及Close后新session。全量基线更新为897 passed、0 skipped；已知Windows pytest临时目录清理`PermissionError`仍只在成功总结后的atexit输出，pytest退出码保持0。

Batch C2a及partial-close返修新增19项测试，覆盖Protocol公开导出、READY/session-bound attach、empty/stale/duplicate原子拒绝、active export前置gate、clean/Discard严格顺序、dirty未授权不调用child、export/preview分别失败与只续接剩余步骤、初始gate后export转active、CLOSING mutation gate、child强引用清理、新session隔离、stale continuation、`ExportCoordinator.has_active_job`各状态，以及真实`AVPreviewCoordinator.close()`成功集成、audio decoder失败时DocumentSession保持CLOSING、video decoder/audio device失败后的剩余步骤续接、partial close transport封锁和最终幂等。当前全量基线为916 passed、0 skipped；PySide6、PyAV、Qt与真实编码相关测试实际执行，pytest退出码为0。

Batch C2b新增20项测试，覆盖公开不可变Exit DTO/enum、`NO_DOCUMENT -> CLOSED`精确revision、clean/dirty/Discard/Save两步Exit、active export确认前原子拒绝、WAIT/CANCEL非阻塞continuation、cancel一次性与失败重试、terminal前资源保留、export/preview partial close、stale action、初始gate后active竞态、Close/Exit目的地隔离、`CLOSED`全部intent原子拒绝、旧editing stale，以及使用Event gate和有限timeout的真实`ExportCoordinator`取消/terminal/continuation集成。最终全量基线见`PROJECT_CONTEXT.md`；C2a真实`AVPreviewCoordinator` partial-close回归继续保留。

Batch C2c1新增32项测试，覆盖从`movix.app`导出的`DocumentSession.continue_document_switch()`、NO_DOCUMENT既有回归、READY下New/Open初始active export原子拒绝、查询异常/非bool、未refresh snapshot与dirty gate、Discard后candidate失败、active target路径拒绝、publication/receipt与Open parse/schema/main Timeline/preparation失败、candidate后二次export竞态与查询失败、非阻塞continuation、export/preview retry、New文件保留且publication一次、Open不重新load、Close/Exit/Switch purpose隔离、stale pending/session/operation、旧editing stale、旧child引用释放和新空history。C2c1只使用确定性fake；真实`ExportCoordinator` Event gate与真实`AVPreviewCoordinator` partial-close switch回归留待C2c2。最终全量基线见`PROJECT_CONTEXT.md`。

Batch C2c2新增9项测试：真实`ExportCoordinator`对New/Open分别覆盖初始active gate和candidate完成后的active竞态，断言app不调用cancel/`wait_for_terminal()`且terminal前不close；测试线程用2秒有限timeout释放、等待并关闭coordinator，最终状态为CLOSED、worker引用和`movix-export`线程回到基线。真实`AVPreviewCoordinator`覆盖audio decoder失败与audio device失败，证明worker cancellation、已成功decoder/device步骤不重复，全部资源关闭后才激活且New target保留、publication一次。已附加child的New receipt测试覆盖operation/hash/replace/target四类mismatch，并与正常publication未提交的failure明确区分。全量基线为977 passed、0 skipped；最终环境中的PySide6、PyAV、Qt与真实编码相关测试均实际执行。

Qt offscreen测试至少覆盖QAction复用、visible/checked/reason投影、dirty标题、legacy Save As route、dirty close对话框、text focus与stale projection。涉及PySide6的skip必须准确报告。

## 14. Windows/Linux 实现后手动验收

本节不是实现授权前阻塞项；v0.12.2代码完成后至少人工检查：

- native New/Open/Save As dialog的`.movix`默认扩展名、existing target确认与Cancel；
- canonical/legacy标题与Save/Save As路由；
- dirty标题、Save成功/失败和close三分支；
- 保存期间编辑命令禁用原因、窗口close等待行为；
- active export期间可编辑/保存但不能切换Project，cancel后可关闭；
- Windows文件占用/permission错误与Linux permission/rename差异映射为稳定恢复建议；
- 1024×680、1440×900、Light/Dark、125%–200%DPI、长中英文路径和focus可读性；
- 快速New/Open/Close/Exit不出现thread destroyed、traceback、旧frame/progress覆盖或退出挂起。

Windows和至少一个Linux开发环境的真实窗口smoke仍是v0.12最终门槛，不等于正式发行支持。

## 15. v0.12.2 实现目标、非目标与停止条件

实现目标：

- 建立本文DocumentSession、storage fake/adapter、dirty baseline和command-state纯app能力；
- 让QMainWindow产品壳只投影本文状态和v0.12.1信息架构；
- 复用现有Timeline editing、A/V preview和ExportCoordinator，不改写其领域语义；
- 完成`.movix` New/Open/Save/Save As、legacy route、dirty close、Light/Dark和产品化错误呈现。

实现非目标：

- v0.12.3 import/Add/playhead/thumbnail/canvas-aware preview；
- v0.12.4 relink/recovery/stale-temp扫描/settings/diagnostics完整能力；
- Project JSON schema、Core语义、codec/provider、依赖或发布工程变更。

停止条件：

1. 实现超出已授权并完成的Batch C2c2，提前进入command-state、Qt产品壳、QAction/`QMainWindow.closeEvent`或recovery；
2. 实现需要Qt直接读写Project JSON、设置dirty boolean或计算frame/source/PTS/sample/encoding；
3. Save或Save As无法做到verified sibling temp +明确atomic publication，或失败会推进baseline/覆盖旧文件；
4. history cursor被当作完整dirty truth；
5. stale result/command能跨session改变状态；
6. child worker不能协作close却被UI报告已关闭；
7. 需要新增依赖、修改Project schema、引入installer/正式provider或提前开始v0.12.3/v0.12.4。

## 16. 当前结论

DocumentSession、完整dirty、原子保存、工程切换、command-state、identity/stale、模块边界和验收场景已经收敛并通过用户审阅。新工程固定30/1已经确认为产品政策；v0.12.3 Add to Timeline必须按第11.4节显式复用既有Core conform契约。

设计评审门槛已经满足。2026-07-18 Batch A已落实Project snapshot与storage基础，Batch B1已落实DocumentSession基础、New/Open与完整dirty，Batch B2a已落实SAVING状态、持久mutation前置门禁和canonical Save，Batch B2b已落实Save As publication；2026-07-19 Batch C1已落实`CloseProjectRequest`、真实snapshot接受与dirty gate，Batch C2a已落实session-bound preview/export child、active export前置gate、`export -> preview -> editing`严格关闭顺序与只续接剩余步骤的pending continuation，Batch C2b已落实`ExitApplicationRequest`/`ExitExportAction`、非阻塞WAIT/CANCEL、Close/Exit目的地隔离与不可逆`CLOSED`，Batch C2c1已落实共享New/Open OPENING pending、双重export gate、publication/activation双提交域与purpose/stale隔离，Batch C2c2已落实真实coordinator switch集成、资源级partial-close和receipt端口违约硬化。Save/Save As成功后仍由调用方第二次调用相应Close或Exit，Cancel/返回编辑仍不调用app。最终全量自动基线见`PROJECT_CONTEXT.md`。完整C2c已经完成；command-state、Qt产品壳、`QMainWindow.closeEvent`及其余v0.12.2行为仍须后续明确授权和实施，当前不得把完整DocumentSession或v0.12.2标记为完成。
