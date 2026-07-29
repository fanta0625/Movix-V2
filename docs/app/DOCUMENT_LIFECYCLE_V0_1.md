# Movix App Document Lifecycle v0.1 契约

> **当前行为与已接受后继目标：** 本文继续拥有现有单活动工程 `DocumentSession` 的实际公开行为与测试证据。路线 B 的多标签目标行为由已接受的 [Workspace Lifecycle / Command Delegation v0.1](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 承接；目标Contract已于2026-07-27经战略总对话复审接受，但当前代码尚未迁移，也不授权静默删除本文公共API。

## 1. 文档状态与范围

- 契约版本：`movix.document_lifecycle.v0.1`。
- 设计阶段：Movix v2 v0.12.2 实现前设计评审。
- 当前状态：D2b2d3已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称。E1b、E2a至E2b2d2c2b既有私有foundation已完成；E2b2d2c3a保留Product Shell/close seam设计，E2b2d2c3b已实现私有Widget结构、Welcome/Editor页面seam、Media/Export窄owner与一次性controller bind foundation；E2b2d2c3c1已完成私有semantic theme契约设计，E2b2d2c3c2已完成私有owner、token application及失败回滚实现，E2b2d2c3d1已实现私有Menu/Toolbar Command Surface。E2b2d2c3e1已完成最小Canvas / Export composition契约设计，E2b2d2c3e2a已实现private Canvas session foundation，E2b2d2c3e2b已实现private adapter与runtime export binding，E2b2d2c3e2c1已锁定Product Canvas / ExportPanel action adapter生命周期契约，E2b2d2c3e2c2已实现private Panel adapter及exclusive/reversible生命周期。它仍不是DocumentSession child，也未进入产品composition；唯一50 ms observation pump仍未实现，产品路径未实例化legacy `QtExportController`。当前全量自动测试为2196 passed、0 skipped；`movix.ui.qt.__all__`为20项唯一名称；当前没有真实product composition或正式产品入口，人工产品验收延期至首次真实产品入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险，E、v0.12.2与v0.12仍未完成。
- 公共入口：`movix.app`；storage实际类型见第7.1节，Batch B1/B2a/B2b/C1/C2a/C2b/C2c1实际生命周期类型和方法见第4、8.2至8.6、9节，C2c2没有新增公开类型或方法，D1b的10个command-state公开类型见第10节。Command Routing契约第2节列出的23项Router API已一次性公开，`movix.app.__all__`当前为105个唯一名称，`CommandRouter`可从`movix.app`导入。后续批次不得借公共Router提前声称产品私有export adapter、Qt产品壳、shell effect实际执行或recovery能力已经存在。
- E2b2d2c当前实现边界：c2b已实现私有native port；c3a锁定Product Shell owner、Welcome/Editor页面与close seam设计，c3b已实现私有Product Shell、两页seam、Media/Export真实窄owner和一次性bind foundation。c1/c2a的历史检查点详见各自专节；产品composition与真实result/teardown接线仍未实现。
- 前置契约：Project JSON v0.2、editing history、A/V preview coordination、export coordination。

本文固定第一代单工程桌面产品的活动文档会话、完整 dirty baseline、New/Open/Save/Save As/Close/Exit、原子工程 publication、command-state 和新工程 edit rate 产品政策。它是 app 层长期行为契约，不替代 Project JSON、Core editing、preview 或 export 契约。

本文只设计 v0.12 生命周期真正需要的边界，不建立通用 application framework、多文档框架、后台保存队列或插件式 command bus。

### 1.1 当前实现基线与缺口

本评审以 2026-07-17 的实际代码和契约测试为准：

- `EditHistory.is_dirty`与`TimelineEditSession.is_dirty`继续只比较history cursor和local saved cursor；DocumentSession已用完整Project snapshot建立document baseline，Timeline undo/redo通过唯一editing session回调刷新；B2a以可选`persistent_mutation_guard`在SAVING期间先于Core/history拒绝edit/undo/redo，并为非history Project mutation公开纯app前置guard；
- `TimelineEditCoordinator.save_project()`当前直接调用`Project.save_json()`后`mark_saved()`，不能作为产品级原子Save；
- desktop bootstrap已复用app公开Project storage adapter，不再持有第二套局部原子保存helper；该adapter已覆盖完整round-trip、verified sibling temp、replace/no-clobber和结构化错误，但bootstrap仍不等于New/Open/Save As、source kind、dirty或session stale隔离；
- desktop bootstrap open已复用Project storage adapter读取，v0.1仍只在内存迁移为v0.2且不自动改写源文件；Batch B1已实现DocumentSession Open与legacy source kind，B2a对clean legacy普通Save返回`document_clean`，只对dirty legacy返回`document_save_as_required`且不执行I/O，Batch B2b已实现实际Save As publication；
- 当前`new_project()`、`open_project()`、`save_project()`和`save_project_as()`在匹配当前operation的storage failure后先恢复既有状态，再按第12节一对一转换并抛出`DocumentSessionError`；原`ProjectStorageError`只通过`__cause__`保留，不再从四个公开入口泄漏；
- `ExportCoordinator`在start时冻结immutable plan，运行期间Project edit/undo/redo/save不改该plan；close会请求协作取消并同步等待worker，第三方调用没有强杀保证；
- Project JSON v0.2已经稳定持久化`Timeline.edit_rate`，因此本设计不需要schema变更。

这些条目描述当前实现；DocumentSession当前覆盖基础状态、完整dirty、canonical Save、Save As publication、带active export gate和child coordinator continuation的同步Close Project、Application Exit的非阻塞WAIT/CANCEL gate与`CLOSED`最终提交，以及共享New/Open OPENING switch continuation。D2b2d2a已接通Application Exit普通dispatch，D2b2d2b已接通fresh `continue_exit_application()`：active export与CLOSING复用原token，child error完整映射，CLOSED才消费live record并以Snapshot C返回typed shell effect。D2b2d3随后已完成完整Router审计和一次性公共提交；D2b2d、完整D2b2c、D2b2、D2及105项唯一公共入口均已存在，Router内部不再有`NotImplementedError` checkpoint。上述完成不表示 E1b runtime、Qt产品壳、窗口`closeEvent`或recovery行为已经存在。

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

Document lifecycle 与 command-state 使用彼此独立的 revision owner。以下 identity 不得混用：

- `session_id`：每次 New/Open/Recover为候选私下生成、只在**成功激活**时进入公开状态的新opaque identity；Core Project ID、文件路径或Timeline ID不能替代它；
- `operation_id`：每次 New/Open/Save/Save As/Close 的唯一 identity；
- `DocumentState.state_revision`：只属于`DocumentSession`实际拥有和观察到的document lifecycle projection；它不为focus、selection、modal、drag、preview、export或checked state代记revision，也不是command-state revision；
- `CommandStateCoordinator.command_revision`：只属于第10节的command语义projection；一个应用生命周期只创建一个coordinator，不能用`DocumentState.state_revision`、tuple/hash、Core ID或进程全局变量替代。

worker/result acceptance 固定为：

1. Save/Close 结果必须同时匹配当前 `session_id + operation_id`；
2. New/Open在候选准备期间生成合法唯一的私有candidate `session_id`和唯一`TimelineEditSession`，但激活前公开状态仍只投影旧`session_id`并匹配当前`operation_id`；
3. mismatch、已取消、已替代或 CLOSED 后结果全部丢弃，不更新 active Project、path、baseline、dirty、error 或 command-state；
4. stale temp 只允许由创建它的 operation 做 best-effort 清理；不得按宽泛 glob 删除其他 operation/进程的文件；
5. D2 command invocation携带调用方观察到的`CommandStateSnapshot.session_id + document_revision + command_revision`；stale门禁以`session_id + command_revision`为准，`document_revision`用于关联调用方观察到的document projection，不能因它单独变化而把语义未变的命令误判stale；
6. identity匹配后D2仍必须从当前真实owner重新做业务preflight，不能把snapshot当作执行授权或Project副本。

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

Batch C1落实了第二个document operation/SAVING gate、真实Project snapshot接受与dirty gate。Batch C2a在同一Close入口中把结构化export child的`has_active_job`查询放到snapshot之前：active时返回`export_active`，不进入CLOSING、不接受snapshot、不分配operation identity、不调用child且不执行storage I/O；进入CLOSING后在实际`export.close()`前再次查询，以覆盖初始gate后的竞态。Batch C2b的Exit入口沿用status/document operation gate，但把active export决策放在snapshot之前：active且没有`WAIT/CANCEL`时返回`document_export_exit_confirmation_required`，状态、revision、snapshot、identity、history、文件和child effect均不变；获得显式决策后才接受snapshot，dirty未授权仍先返回`document_dirty_confirmation_required`且绝不提前调用`cancel()`。drag/modal的普通dispatch fresh gate已由D1与D2b2b1落实；Close routing已由D2b2d1落实，Exit普通dispatch已由D2b2d2a落实，EXIT_APPLICATION continuation已由D2b2d2b落实；Qt接线仍待E，import仍属后续批次。DocumentSession不接受调用方可伪造的`export_active: bool`。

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

### 9.1 v0.12.2 E1a/E1b Session Runtime Owner Handoff（受限方案 A；私有实现完成）

E1a 锁定 private composition 与本节既有 child lifecycle 的交界；E1b 已实现受限的 private provider/runtime bundle、fresh READY handoff 与一次性 preview binding seam，未新增 `DocumentSession` 或 package 公共 API。DocumentSession 不持有 provider/bundle，不持有 QWidget、QObject、Qt factory 或具体 PyAV/export 类型；它仍是 attached preview/export child 的唯一实际 close authority。private provider 的当前-session bundle 只保存精确 runtime 引用与 `session_id/project_id/timeline_id` identity，不能复制或缓存本节第4.3节列出的 document truth。

READY active document 必须在 provider 任一 resolve 首次观察到没有对应 bundle 时，立即拥有一个匹配其唯一 `TimelineEditSession` 的 `TimelineEditCoordinator`。该首次观察可以来自普通 `router.snapshot()`、Snapshot A 或 Snapshot C；New/Open terminal 的 Snapshot C 只是其中一个必经场景。provider 以当前 Project、Timeline 和该 editing session 创建最小 coordinator（初始 `av_preview=None`）并按 `session_id` 缓存；同一 session 的 coordinator identity 稳定。provider 不创建或关闭真实 preview/export、Qt、PyAV、decoder、audio device、worker、timer 或 backend，也不得调用 `attach_child_coordinators()`。完整 resolve 限制与 binding seam 由 [Command Routing v0.1](COMMAND_ROUTING_V0_1.md) 第4.1节拥有。

以下时序把 runtime 引用交接与 DocumentSession terminal 明确分开：

```text
New/Open direct terminal:
DocumentSession READY
    -> Snapshot C provider 创建新 session 最小 editing owner
    -> Router 返回
    -> composition staged 创建真实 preview/export
    -> identity 预校验 -> attach child
    -> 私有 preview binding + bundle 发布
    -> 下一次正常 router.snapshot() 吸收 attach state_revision

DOCUMENT_SWITCH terminal:
OPENING 保留旧 session bundle
    -> DocumentSession 按既有 child close continuation 关闭旧 child
    -> 激活新 READY session
    -> continuation 的 Snapshot C 丢弃旧引用并创建新最小 editing owner
    -> Router 返回后才组装新 child

Close/Exit:
CLOSING 保留旧 session bundle
    -> DocumentSession 严格 export -> preview -> editing/document release
    -> NO_DOCUMENT/CLOSED
    -> provider 仅丢弃引用并返回三个 None owner
```

OPENING/SAVING/CLOSING 的 active document 仍是本节的唯一 lifecycle truth；provider 不能因 pending、Save、partial close 或 staged failure 提前释放、替换或重新创建既有 bundle。特别是同一 session 进入 SAVING 时，provider 继续返回完全相同的 `TimelineEditCoordinator`、preview 与 export 引用（包括相同的 None）；Save/Save As 不得创建、替换、绑定/解绑或丢弃 bundle，保存完成回 READY 后继续使用原 bundle。第9节既有的“document save 不重建 preview/export”不变量因此保持，不因 provider handoff 改变。只有 DocumentSession 到达新 READY 或 NO_DOCUMENT/CLOSED terminal 后才可切换/丢弃引用。attach 产生的 `state_revision` 不由 provider 手工合成或推送，只由后续 Router projection 自然读取。

真正 preview/export 的 staged 构造、identity 预校验、attach 与私有 preview binding 属于 Router 返回后的 composition 串行提交。staged 创建或 stale attach 失败时，composition 只清理尚未 attach 的本地资源，当前 bundle、Project 和 DocumentSession truth 保持不变；provider 不补做 close。binding 资格必须先预校验。若 attach 后仍出现 binding 违约，已 attach child 不得被 provider/composition 解绑、替换、重复 attach 或自行 close，而由本节既有 Close/Switch/Exit continuation 继续承担关闭与 retry；该失败必须作为 composition contract failure 显式暴露。partial-close 同样不得以替换 coordinator 或重新建 child 掩盖。

### 9.2 v0.12.2 E2b2d2c3e1：Canvas session、export child 与 runtime binding（前三批私有foundation已实现；E2b2d2c3e2c2 Panel adapter生命周期实现完成）

本节拥有Canvas session与`DocumentSession`生命周期的交界；Canvas identity、private adapter、唯一preset mapping与产品Panel路径的详细定义由[Command Routing v0.1 §4.11](COMMAND_ROUTING_V0_1.md#411-v0122-e2b2d2c3e1canvas--export-composition-boundary)拥有。E2b2d2c3e2a已在`src/movix/app/_canvas_session.py`完成第一实现批，并由`tests/app/test_canvas_session.py`覆盖；该app-owned私有`_CanvasSessionState`只持有当前`session_id`和`selected_preset: _CanvasPreset | None`，没有revision、Project副本、`DocumentState`副本、Qt对象、coordinator、profile/provider、target path、job state或receipt。

Canvas session的生命周期固定如下：

| DocumentSession事实 | Canvas session行为 |
| --- | --- |
| `NO_DOCUMENT` | 不存在；selected为None |
| fresh `READY`新session | composition以精确新`session_id`创建新的Canvas session，初值None |
| New/Open成功切换到新READY session | 不继承旧选择；旧session的后续intent必须stale拒绝 |
| 同session `SAVING -> READY` / Save / Save As | 保持同一Canvas session及选择 |
| `OPENING` / `CLOSING` | 不提前创建、迁移或替换新Canvas session；旧active session的bundle保持到既有lifecycle terminal |
| `NO_DOCUMENT`或`CLOSED` terminal | composition以精确旧session清除Canvas session，随后provider只投影False/None owner |

Router返回的READY结果只代表候选触发，不赋予Canvas写入权。composition在调用`activate_ready_session()`前必须重新读取当前`DocumentSession`，确认它仍准确为`READY`，候选与当前的`session_id/project_id/timeline_id`完全一致，且当前bundle/provider具备`None ->`该精确session runtime tuple的binding资格。stale/旧session或已进入`OPENING`、`CLOSING`、`NO_DOCUMENT`、`CLOSED`的候选不得activation，也不得替换或清除当前Canvas truth；freshness校验前失败同样不得修改它。`_CanvasSessionState.activate_ready_session()`自身不读取或反向依赖`DocumentSession`，只有完成这一freshness校验的composition可调用。

Canvas不是DocumentSession child。因此它不进入`export -> preview -> editing/document release`，不调用`attach_child_coordinators()`，也不拥有close/retry。Canvas选择不进入Project JSON、snapshot dirty、editing history或`DocumentState`；不从素材方向、窗口比例、文件名、旧export request或任何Qt控件猜默认值。`_CanvasSessionState.select()`必须对当前state缺失或session不精确匹配拒绝且无写入；只读`observe()`的缺失/不匹配供interaction provider投影为`canvas_preset_selected=False`，不把旧session泄露给新document。

runtime bundle现已从`_SessionRuntimeBundle.export: None`扩展为私有`CommandExportPort | None`引用，并由private `_bind_runtime()`落实下列边界：

1. 收到Router返回的READY候选后，composition先重新读取并验证当前精确READY identity及provider binding资格；未通过时不得activate、替换或清除Canvas truth，也不得创建或发布任何session runtime。provider自身仍不得创建backend、worker、I/O或这些资源。
2. 只有通过freshness校验后，composition才为该精确session激活或幂等确认Canvas truth；新session初值为None。该正式activation与尚未发布、可清理的preview/coordinator/adapter staged本地资源严格分离。
3. composition随后staged创建并完整预校验preview、`ExportCoordinator`和private adapter；adapter包装的coordinator和bundle export adapter必须引用同一`session_id/project_id/timeline_id`。
4. 只有staged预校验完成后才调用`DocumentSession.attach_child_coordinators(export=coordinator, preview=preview)`。attached export child必须是`ExportCoordinator`，不是adapter；adapter没有`close()`职责。
5. attach成功后，provider以一个私有、一次性tuple binding提交同一preview和同一adapter到bundle。preview/export均只允许`None ->` exact same-session对象；同对象重复binding幂等，替换、解绑或identity错配拒绝。既有`attach_child_coordinators()`的duplicate child registration仍不是幂等操作；完成tuple binding后才发布完整bundle，并由`bridge.refresh()`自然读取attach后的`state_revision`。
6. freshness校验前失败不改变Canvas truth。freshness确认并完成activation后，如staged创建、identity预校验或attach前失败，composition只清理尚未attach的preview/coordinator/adapter本地资源；Canvas session因仍属于当前READY document而保留，bundle、Project和DocumentSession不变。
7. attach后发生binding违约时，composition/provider不得自行关闭、解绑、替换、重复attach或发布半个bundle。已attached coordinator继续由DocumentSession在Close/Switch/Exit中按export、preview、release顺序关闭和重试；违约原样暴露为composition failure。
8. `SAVING`期间bundle、Canvas session、preview、coordinator和adapter对象identity均稳定；`OPENING/CLOSING`保留旧bundle；只有新READY或NO_DOCUMENT/CLOSED terminal可以切换或丢弃引用。attach造成的`state_revision`只由后续`bridge.refresh()`/正常Router projection读取，composition不合成snapshot。

E2b2d2c3e2b的自动测试已证明tuple全部校验先于写入、同对象幂等、preview-only补齐、export-only/替换/解绑/cross-identity拒绝与失败原子性；SAVING/OPENING/CLOSING保留同一对象，新READY不继承，NO_DOCUMENT/CLOSED只丢provider引用。测试中的合法staged顺序把真实`ExportCoordinator`而非adapter附加为child；stale attach和attach前binding失败不关闭staged对象，attach后binding违约也不由provider/composition关闭或重复attach，后续Close仍由DocumentSession关闭真实preview/coordinator。binding本身不修改DocumentState，attach产生的`state_revision`仍只由后续正常Router projection读取。

由此解决两类关闭权冲突：`QtExportController.close()`不能出现在Product composition，因为它会绕开DocumentSession直接关闭coordinator；private adapter也不能成为child。唯一child close owner始终是`DocumentSession`，唯一导出运行真相始终是`ExportCoordinator`。

E2b2d2c3e2c1锁定private Product ExportPanel adapter的外层Qt生命周期，E2b2d2c3e2c2现已实现该私有生命周期，但没有改变本节owner关系：adapter按exact `session_id/project_id/timeline_id`绑定当前runtime bundle中的同一private `CommandExportPort`，不是bundle新truth，也不是DocumentSession child。它只能在旧runtime仍对应同一Canvas session时投影；`SAVING/OPENING/CLOSING`期间不替换coordinator或adapter，NO_DOCUMENT/CLOSED或新READY handoff才由未来composition停止唯一observation pump并close旧UI adapter。active export不会因Panel隐藏、adapter close或pump停止而cancel、wait或close；本批测试已验证active期间close只断开Panel连接，不关闭或推进coordinator。

同一个`ExportPanel`的复用顺序固定为：旧session terminal -> 停止旧runtime唯一pump -> 幂等close旧Panel adapter并释放exclusive Panel token -> 完成新session Canvas activation/runtime资格 -> 绑定新adapter -> 首次投影新Canvas None与新coordinator state。旧adapter在close后不得再写Panel；新adapter未绑定前也不得把旧Panel控件值当作新session truth。Panel adapter的close只断开自身Qt连接和恢复legacy seam，不清除Canvas state、不释放bundle、不关闭真实coordinator；真实child仍只由DocumentSession按既有export -> preview -> editing/document release顺序关闭。

## 10. Command-state 契约

第10.1至10.9节是Batch D1a锁定后的command-state长期契约。D1b已按这些小节在`src/movix/app/command_state.py`完成Python实现；第10.10节只保留与独立[Command Routing v0.1](COMMAND_ROUTING_V0_1.md)契约的集成摘要。D2b2d3已完成完整纯Python Router、28条route、三类continuation和23项公共提交；E1b 已完成受限 private runtime provider 的纯 Python 实现，但不包含任何 E 阶段 Qt 接线、factory、adapter 或 composition root。`command_state.py`只依赖标准库、`movix.core`、`movix.editing`和`movix.app`内部纯Python状态类型；不得导入Qt、PySide6、PyAV、`ExportCoordinator`、`ExportState`或`ExportStatus`，`movix.export`也不得反向依赖`movix.app`。`command_router.py`同样保持纯Python，并通过Command Routing契约第4节的app-owned窄端口隔离具体export类型。

### 10.1 公开类型与准确签名

D1已公开且只公开以下10个名称，并已登记至`movix.app.__all__`与`APP_PYTHON_API_V0_1.md`。其中6个值DTO使用`@dataclass(frozen=True, slots=True)`；3个enum不是dataclass，`CommandStateCoordinator`是唯一有内部可变revision的对象。

```python
class CommandId(str, Enum): ...
class CommandReasonCode(str, Enum): ...
class FocusScope(str, Enum): ...

@dataclass(frozen=True, slots=True)
class SelectionSummary:
    selected_clip_id: EntityId | None = None

@dataclass(frozen=True, slots=True)
class CommandInteractionContext:
    focus_scope: FocusScope
    modal_active: bool
    timeline_drag_active: bool
    selection: SelectionSummary
    media_panel_visible: bool
    export_panel_visible: bool
    theme_light_active: bool
    canvas_preset_selected: bool

@dataclass(frozen=True, slots=True)
class PreviewCommandObservation:
    playback_status: PlaybackStatus
    requested_playing: bool
    video_time: Time

@dataclass(frozen=True, slots=True)
class ExportCommandObservation:
    active_job_id: str | None
    cancel_available: bool
    retry_job_id: str | None
    output_path: str | None

@dataclass(frozen=True, slots=True)
class CommandState:
    command_id: CommandId
    enabled: bool
    reason_code: CommandReasonCode | None
    user_text: str | None
    visible: bool
    checked: bool | None

@dataclass(frozen=True, slots=True)
class CommandStateSnapshot:
    session_id: str | None
    document_revision: int
    command_revision: int
    states: tuple[CommandState, ...]

    def state_for(self, command_id: CommandId) -> CommandState: ...

class CommandStateCoordinator:
    def __init__(
        self,
        *,
        available_commands: Iterable[CommandId],
    ) -> None: ...

    def project(
        self,
        *,
        document_state: DocumentState,
        project: Project | None,
        editing_session: TimelineEditSession | None,
        interaction: CommandInteractionContext,
        preview: PreviewCommandObservation | None,
        export: ExportCommandObservation | None,
    ) -> CommandStateSnapshot: ...
```

准确不变量：

- `FocusScope`的member/value固定为`GLOBAL="global"`、`TIMELINE="timeline"`、`PREVIEW="preview"`、`MEDIA="media"`、`TEXT_INPUT="text_input"`；
- `SelectionSummary`这个名称在D1只表示最小Clip primary identity；非空值必须是非空字符串，但是否存在及是否属于当前Timeline由app/Core复核。不得因名称较宽而加入`selected_asset_id`、linked partner或完整Media selection。若未来希望收窄名称，推荐在实现授权前另行改为`ClipSelectionObservation`，但D1a当前固定名称仍为`SelectionSummary`；
- `CommandInteractionContext`只含纯动态projection；`focus_scope`必须是`FocusScope`，其余字段必须是bool而不能接受整数代替。Panel/theme checked observation沿用app/Qt协调边界，`theme_light_active=False`唯一表示Dark，v0.12没有System/第三方theme。`canvas_preset_selected`只表达Export Start gate，不携带preset identity或export payload；它的truth owner不是Qt，具体边界见第10.3节；
- `PreviewCommandObservation`要求真实`PlaybackStatus`、bool和`Time`，并由`AVPreviewState.playback_status/requested_playing/video_time`逐字段纯映射；不得携带generation、device epoch、position、frame、buffer、worker、error message或diagnostics；
- `ExportCommandObservation`由未来composition root从同一真实`ExportCoordinator`的`has_active_job`、`state`、`receipt`和`last_request`转换。`active_job_id`只在真实active job存在时携带其identity；`retry_job_id`只在当前`retry()`合法时携带冻结`last_request.job_id`；`output_path`只来自与当前COMPLETED state匹配的成功receipt，且必须已经是规范绝对`Path`的字符串表示；adapter只验证，禁止依据cwd解析、补全、转换或修复。相对、非规范或receipt/target不匹配路径属于composition/port contract violation，且不得生成`OPEN_OUTPUT` effect；progress、error message和backend对象不进入该DTO；
- `cancel_available=True`要求`active_job_id is not None`；`retry_job_id`不得与active job并存；`output_path`不得与active/retry target并存；所有非空identity/path必须是非空字符串。当前coordinator处于CANCELLING时可以保持`active_job_id`但令`cancel_available=False`；
- `CommandState`的enum/bool字段必须是对应准确类型；`enabled=True`当且仅当`reason_code is None`，disabled必须有reason。非空`user_text`必须是字符串，但D1 coordinator固定只生成`None`，本地化赋值属于E阶段；
- hidden state固定为`visible=False, enabled=False, reason_code=FEATURE_UNAVAILABLE, checked=None, user_text=None`，不受其他输入覆盖；
- visible checkable command即使disabled也保留真实bool `checked`：`view.media_panel`映射`media_panel_visible`，`export.open_panel`映射`export_panel_visible`，Light/Dark分别映射`theme_light_active/not theme_light_active`，`playback.toggle`映射`requested_playing`（无preview时为False）；其他命令`checked=None`；
- `CommandStateSnapshot.session_id`非空时必须是非空字符串；两个revision必须是非bool的非负整数。`states`必须恰好包含28个`CommandId`各一次，并严格按第10.2节enum声明顺序排列；不按构造参数顺序、set顺序或当前可见集合裁剪。`state_for()`只接受`CommandId`并返回唯一条目；错误类型输入抛`TypeError`，snapshot缺失/重复/乱序在构造时抛`ValueError`；
- `document_revision`逐次复制本次输入`DocumentState.state_revision`；`session_id`逐次复制本次输入`DocumentState.session_id`。单条`CommandState`不得重复携带session或revision identity。

### 10.2 CommandId全集、顺序与当前可见能力

`CommandId`成员名、value和规范顺序固定如下，不能用label、本地化文本或shortcut替代identity：

| Enum member | value |
| --- | --- |
| `DOCUMENT_NEW` | `document.new` |
| `DOCUMENT_OPEN` | `document.open` |
| `DOCUMENT_OPEN_RECENT` | `document.open_recent` |
| `DOCUMENT_CLOSE` | `document.close` |
| `DOCUMENT_SAVE` | `document.save` |
| `DOCUMENT_SAVE_AS` | `document.save_as` |
| `APPLICATION_EXIT` | `application.exit` |
| `EDIT_UNDO` | `edit.undo` |
| `EDIT_REDO` | `edit.redo` |
| `EDIT_SPLIT` | `edit.split` |
| `EDIT_DELETE` | `edit.delete` |
| `VIEW_MEDIA_PANEL` | `view.media_panel` |
| `VIEW_TIMELINE_ZOOM_IN` | `view.timeline_zoom_in` |
| `VIEW_TIMELINE_ZOOM_OUT` | `view.timeline_zoom_out` |
| `VIEW_TIMELINE_ZOOM_RESET` | `view.timeline_zoom_reset` |
| `VIEW_THEME_LIGHT` | `view.theme_light` |
| `VIEW_THEME_DARK` | `view.theme_dark` |
| `PLAYBACK_TOGGLE` | `playback.toggle` |
| `PLAYBACK_BEGIN` | `playback.begin` |
| `PLAYBACK_PREVIOUS_FRAME` | `playback.previous_frame` |
| `PLAYBACK_NEXT_FRAME` | `playback.next_frame` |
| `PLAYBACK_RETRY` | `playback.retry` |
| `EXPORT_OPEN_PANEL` | `export.open_panel` |
| `EXPORT_START` | `export.start` |
| `EXPORT_CANCEL` | `export.cancel` |
| `EXPORT_RETRY` | `export.retry` |
| `EXPORT_OPEN_OUTPUT` | `export.open_output` |
| `HELP_ABOUT` | `help.about` |

`available_commands`由composition root在创建唯一`CommandStateCoordinator`时显式给出，并由constructor一次性验证类型、拒绝重复、拒绝下列6个当前未实现命令后冻结；包含任一当前未实现命令均在构造期抛`ValueError`，不得静默过滤或延迟到`project()`失败。它不属于`CommandInteractionContext`，Qt不能逐次提交或伪造。Snapshot始终投影28条；合法能力是否属于冻结集合只决定`visible`。

当前能力完成前，下列6项不得出现在composition root的`available_commands`，因此必须按hidden规则投影：

```text
document.open_recent
view.timeline_zoom_in
view.timeline_zoom_out
view.timeline_zoom_reset
playback.previous_frame
playback.next_frame
```

其余22项是当前command-state可见能力基线，D1b的baseline fixture必须把它们全部传入；E2b2a已为这22项建立私有QAction registry，E2b2d2c3d1只从其中复用当前全局菜单/Toolbar所需的同一对象；这不声称产品composition、完整shortcut反馈或真实产品入口已经实现。特定测试composition可以显式传入更小子集验证hidden规则，但产品composition不得无说明隐藏已实现能力。

不得提前增加`media.import`、`media.add`、`media.relink`、preferences或diagnostics/logs identity；未来能力上线必须先修改本契约和对应测试，不能只向enum追加字符串。

### 10.3 输入truth owner、依赖与组合校验

| 输入事实 | 唯一truth owner | D1消费方式 | 明确禁止 |
| --- | --- | --- | --- |
| document status/session/path/source/dirty/revisions | `DocumentSession` / `DocumentState` | 直接读取；snapshot复制session和document revision | Qt提交dirty、source、revision或last error推断 |
| active Project、Timeline内容、Clip/link与严格split区间 | Core `Project`/`Timeline` | 用`project_id/timeline_id`核对对象；`get_item()`与`find_av_clip_link_for_clip()`只读推导 | Qt提交Project合法性、linked partner或split bool |
| undo/redo | 当前唯一`TimelineEditSession` | 读取`can_undo/can_redo` | Qt或ViewModel提交history bool |
| focus/modal/drag/primary selection与Panel/theme checked observation | app/Qt交互协调边界；Panel/theme值由各自真实shell/theme owner提交 | 只读`CommandInteractionContext`对应字段 | QWidget/QAction/QGraphicsItem对象进入app，或driver直接改context/checked/revision |
| canvas preset selection gate | E2b2d2c3e2a已实现的private app-owned `_CanvasSessionState` | interaction provider只在Canvas session与active document session精确匹配且selected不为None时投影`CommandInteractionContext.canvas_preset_selected=True`；D1b继续只消费该bool | Qt直接提交或伪造`canvas_preset_selected`业务真相、把具体Canvas identity塞入command-state或payload |
| preview transport | `AVPreviewCoordinator` / `AVPreviewState` | composition纯映射为`PreviewCommandObservation` | Qt提交preview status、playing truth或generation |
| export job/receipt/request | `ExportCoordinator` | composition纯映射为`ExportCommandObservation` | `command_state.py`导入具体export类型；Qt提交active/retry/output truth |
| capability集合 | composition root | constructor冻结 | interaction逐帧改变或Qt伪造 |
| `command_revision` | 唯一`CommandStateCoordinator`实例 | 比较第10.8节语义key | tuple/hash、process global或DocumentState代记 |

#### 10.3.1 E2a Timeline primary selection / drag observation（已完成）

E2a只提供既有Timeline Qt层到未来composition的窄观察面，不创建或组装`CommandInteractionContext`，不调用`CommandStateCoordinator.project()`或`CommandRouter`。`TimelineScene`拥有唯一的primary Clip ID观察值，`TimelineView`只转发，不建立第二套交互状态。

1. `selected_clip_id_changed`的payload只能是`EntityId`字符串或`None`。`TimelineScene.selected_clip_id`是唯一primary Clip ID；linked partner可以共同高亮但不进入payload。仅`None -> ID`、不同`ID -> ID`或`ID -> None`发送，重复选择、重复清除、mouse move与无selection语义变化的render不发送；同步slot执行时primary property和linked visual feedback已经对应payload。
2. `drag_active_changed`的payload只能是严格`bool`。有效Clip press建立`_DragState`时从`False -> True`发送一次；release、取消selection或ViewModel重建清理该state时从`True -> False`发送一次。release先清理drag observation并发送`False`，再发送既有move/trim intent；清除同时存在的drag和selection固定先发`False`，再发selection `None`。无active drag的release/cancel、constructor初始状态、mouse move或普通render不发送冗余`False`/`True`。
3. `TimelineView`逐次转发Scene的同名纯payload，不重新查询Project、Core link、`TimelineViewModel`或`QGraphicsItem`，不计算linked partner/完整selection，也不在`set_view_model()`时附加额外连接。

E2a不观察focus/modal/Panel/theme/canvas，不实现统一selection业务模型、完整E2b Qt interaction adapter、QAction/dialog/result driver、Canvas/Export接线或Qt continuation timer。未来adapter仍只能把这些纯观察值与其他已授权truth owner组合为`CommandInteractionContext`；Qt不得据此伪造Project、Core link、history、preview或export事实。

#### 10.3.2 E2b1 Qt Command Interaction Adapter（已完成，私有）

`src/movix/ui/qt/command_interaction.py`中的`_QtCommandInteractionAdapter`是私有观察协调层，不进入任何package `__all__`，也不创建`CommandRouter`、`CommandStateCoordinator`、Project或任何child owner。它只接受一个既有`TimelineView`、当前active Project的session identity provider，以及modal、Panel可见性、theme与app-owned canvas gate的无参窄provider；`snapshot()`每次都重新读取这些provider，并新建一个纯`CommandInteractionContext`。

adapter在构造时只读取`TimelineView.timeline_scene`已有的primary `selected_clip_id`和`has_active_drag`，随后只订阅E2a的两条View信号；它不查询`QGraphicsItem`、ViewModel、Core Clip/link或Project。selection和drag各自携带观测时的session identity：provider返回`None`、切换到新session或恢复已失效旧identity时，一律只投影`SelectionSummary(None)`和`timeline_drag_active=False`，不修改Project或强制操作Scene。OPENING/SAVING/CLOSING只要provider仍返回旧active Project的同一session identity，就继续投影该session的观察值。

TimelineView本身默认是Timeline content root；私有注册入口可增加Timeline、Preview和Media root，child按最接近focus widget的已注册root归类。`QLineEdit`、`QTextEdit`、`QPlainTextEdit`、`QComboBox`、`QAbstractSpinBox`及其编辑控件永远优先为`TEXT_INPUT`。未注册普通widget为`GLOBAL`；menu、menu bar、tool bar、tool button及菜单期间的临时无focus保留此前真实content scope。私有无payload `observation_changed`只在有效selection、drag或focus scope改变时发送；同scope child切换不重复发送。`close()`幂等地断开Timeline与`QApplication.focusChanged`，没有timer、thread或命令执行路径。

modal、Panel、theme和canvas仍分别由未来真实dialog transaction、shell、theme owner和app-owned canvas provider拥有；adapter没有这些字段的setter，也不伪造canvas truth。E2b1不接入QAction/shortcut、Router dispatch/continuation、dialog、effect、composition root、真实preview/export或产品窗口。

`project()`是纯projection；除coordinator自己的revision/key缓存外不修改任何输入owner。结构校验在生成snapshot和推进revision前完成：

1. 参数类型不符抛`TypeError`；DTO内部bool、enum、identity及互斥关系不合法也在各DTO构造时抛`TypeError`或`ValueError`；
2. `NO_DOCUMENT/CLOSED`必须没有Project、editing session、preview/export observation和selected Clip；
3. `READY/SAVING/CLOSING`必须有同一active Project与editing session；`OPENING`可以没有旧active document，也可以继续携带旧active document，但`DocumentState`是否有`session_id/project_id/timeline_id`必须与两对象同时存在或同时不存在一致；
4. 有active Project时，`project.id == document_state.project_id`，`editing_session.project is project`，`editing_session.timeline_id == document_state.timeline_id`，且该Timeline必须可由Project取得；不一致抛`ValueError`，不能降级成disabled state；
5. preview/export observation可以在active document的child尚未组装、已关闭或partial close后为`None`；D1将其分别视为preview closed与没有可操作export task，但不伪造owner状态；无active document却提供它们属于组合错误；
6. `SelectionSummary.selected_clip_id=None`表示无选择；非空ID若在当前Timeline不存在是允许的stale observation，不抛组合错误，按`no_selection`投影。存在时linked partner只由Core查询推导；
7. 组合校验、Core identity查询或Project验证失败时不返回snapshot、不改变last semantic key，也不推进`command_revision`。

最小selection派生规则固定为：选中项不存在时为stale；存在且未link时command target key为`("clip", clip_id)`；存在且属于`AVClipLink`时key为`("av_link", link.id)`，点击video或audio member都得到同一执行target。Split合法性只检查当前`PreviewCommandObservation.video_time`是否满足选中Clip（linked pair两成员range相同）的`timeline_range.start < video_time < timeline_range.end`；边界点、range外、stale selection或无preview均不合法。

#### 10.3.3 E2b2a Qt Command Action Registry（已完成，私有）

`src/movix/ui/qt/command_actions.py`中的`_QtCommandActionRegistry`是产品命令专用的私有Qt投影层，不进入`movix.ui.qt.__all__`或任何app公共API。它只从`movix.app`公共入口导入`CommandId`、`CommandReasonCode`、`CommandState`与`CommandStateSnapshot`，并只为第10.2节当前可见的22个CommandId创建一个且仅一个由registry拥有的`QAction`。六个当前hidden CommandId、Import、Preferences、Diagnostics、Relink及任何未来能力都没有产品QAction；`action_for(command_id)`只接受`CommandId`，返回生命周期内同一对象或对未注册的合法ID报`KeyError`，绝不从显示文字反查identity。

registry不读取或保存Widget tree、Core、DocumentSession、editing、preview、export、interaction adapter或任何owner状态；它不导入或调用Router/Invocation、不会构造invocation、dialog、effect或continuation。QAction的`triggered`只通过私有`command_triggered`信号发送一次纯`CommandId`。checkable action在Qt自行toggle后，registry会先恢复最近成功snapshot的`checked`再发送信号；QAction的enabled/shortcut从不是Router授权，后续执行层仍必须以fresh Router gate为准。

registry创建后先保持所有action不可见且disabled，直到首次成功投影；没有平行`QShortcut`路径。`close()`幂等断开每个action的内部trigger连接并令action不可用，不创建timer、thread或后台资源。registry本身仍没有menu、toolbar、dialog、shell effect、disabled shortcut状态栏反馈或真实产品窗口，也不构成完整shortcut体验。

#### 10.3.4 E2b2b Qt 单次 dispatch bridge（已完成，私有）

`src/movix/ui/qt/command_dispatch.py`中的`_QtCommandDispatchBridge`只持有既有的长期`CommandRouter`与既有`_QtCommandActionRegistry`，不进入任何package `__all__`。每个QAction trigger先取得Router的fresh snapshot并投影registry，再以同一identity执行一次普通Router dispatch；返回的typed result保持原样，先投影其snapshot，再发送一次结果通知。它不解释或执行dialog、reinvoke/continuation或shell effect。

#### 10.3.5 E2b2c1 Typed Dialog + REINVOKE Transaction Driver Foundation（已完成，私有）

`src/movix/ui/qt/command_result_driver.py`新增私有`_QtCommandModalState`、窄`_QtCommandDialogPort`与`_QtCommandResultDriver`，不进入任何package入口。modal state只保存纯`bool active`并仅在实际变化时发出纯bool信号，不保存request、payload、QWidget或document truth，可作为E2b1 adapter的`modal_active_provider`。driver只持有既有bridge、dialog port、modal state、target-exists callback和当前transaction所需的最小用户intent：CommandId、New target/replace、Open path，以及Exit export action/job pair；它不缓存snapshot、revision、DocumentState、Project、owner、token或Qt Widget/QAction。

bridge result先经私有queued Qt信号脱离QAction/Router调用栈。driver只消费`DIALOG_REQUIRED`与无token`PENDING/REINVOKE_COMMAND`：六类typed dialog按既有DTO组装payload，target选择和overwrite确认各自独立经历`modal=True -> bridge.refresh() -> port call -> modal=False -> bridge.refresh()`；`None`或replace拒绝统一以当前dialog kind提交`CommandDialogCancelledPayload`。New/Open/Close/Exit的dirty Save或Save As成功后只用bridge创建新的普通invocation，New/Open保留target/path而清除dirty pair，Close用`None`，Exit用`None`并清除旧dirty/export pair。effect、token continuation、EXPORT_JOB和所有terminal/error result不解释、不执行，清理transaction后原样发往下游。fake/private port与PySide6 offscreen测试已验证。

E2b2c1本身不实现native `QFileDialog`/`QMessageBox` adapter或focus恢复；这两个窄边界由随后的E2b2c2完成。它也不驱动Router token continuation；该窄边界由E2b2d1完成。完整result driver其余分支、shell effects、disabled shortcut反馈、menu/toolbar、composition root和产品窗口仍未实现。

#### 10.3.6 E2b2c2 Native Qt Typed Command Dialog Adapter（已完成，私有）

`src/movix/ui/qt/command_dialogs.py`新增私有`_QtNativeCommandDialogPort`，只实现既有`_QtCommandDialogPort`的原生`QFileDialog`/`QMessageBox`调用，不进入任何package入口。它以公开`SaveAsProjectRequest`完成无I/O的`.movix`目标规范化，以局部纯规则完成`.mp4`目标规范化；三类save dialog统一设置`DontConfirmOverwrite`，不检查目标存在性，target选择与第二个overwrite确认继续由既有driver隔开。dirty和active-export选择只映射既有enum或None；每个调用只短暂保存并尽力恢复原content focus。adapter不调用bridge/result driver、不修改modal state、不创建payload/invocation、不调用Router，也不保存document、job、transaction或owner状态。PySide6 offscreen测试已覆盖原生映射、路径、独立overwrite、focus与一次真实driver集成。

#### 10.3.7 E2b2d1 Qt Router Token Continuation Driver（已完成，私有）

`src/movix/ui/qt/command_continuation.py`中的`_QtCommandContinuationDriver`位于既有typed dialog/reinvoke driver下游和未来shell effect executor上游，不进入任何package入口。它只为带非空token的`PENDING/DOCUMENT_SWITCH`、`PENDING/CLOSE_PROJECT`与`PENDING/EXIT_APPLICATION`安装一个active document token；同一command/token重复输入幂等，active期间不同token立即fail-fast。无token、`REINVOKE_COMMAND`、`EXPORT_JOB`与其他result均不启动timer并原样下游发送。

每实例只拥有一个固定50 ms的私有`QTimer`；它只作非阻塞唤醒，并且只在active token存在时运行。每个timeout先取得`router.snapshot()`并投影既有QAction registry，再以latest `session_id/document_revision/command_revision`、原始`command_id`、精确同一token和`payload=None`新建invocation，恰好调用一次`router.continue_pending()`；返回后先投影result snapshot，再发送result。driver从不复用旧result identity，也不生成token或调用具体`DocumentSession` continuation。

matching document pending继续保留token；`COMMAND_STATE_STALE`同样保留，下一tick以更新identity重试。terminal、owner error、invalid correlation和其他非可恢复result停止timer并清空token。`close()`幂等停止timer、断开上游/timeout并清空token，关闭后不再调用continuation。driver不保存Project、DocumentState、snapshot、owner、QWidget或业务真相，不处理Canvas、Export Job、REINVOKE或shell effect，也不使用阻塞等待、同步循环、thread/QThread或`wait_for_terminal()`。

#### 10.3.8 E2b2d2a/E2b2d2b Qt Typed Shell Effect Driver（私有foundation已完成）

E2b2d2a将私有`_QtCommandShellEffectDriver`固定在`_QtCommandContinuationDriver`下游；E2b2d2b已在`src/movix/ui/qt/command_shell_effects.py`实现该driver、typed Protocol和最小failure/completion纯值。完整类型、七类method signature、failure code与completion形状以[Command Routing §4.3](COMMAND_ROUTING_V0_1.md)为唯一详细来源；没有把任何私有名称加入公共API，也没有实现native port、Widget/platform adapter、QMainWindow、closeEvent、composition root或feedback projection。

未来composition root只负责创建一个长期Router、既有registry/bridge/dialog/reinvoke driver/continuation driver、一个typed shell port和一个shell driver，并按下列唯一链路连接：

```text
QAction registry -> dispatch bridge -> dialog / REINVOKE driver
    -> token continuation driver -> shell effect driver -> future feedback layer
```

它负责注入实际Widget/platform adapter，并订阅shell driver的两种下游通知；它不让Widget成为Document/Project/export/canvas truth，也不把port变成service locator。职责不可交换：

| 组件 | 只负责 | 不得负责 |
| --- | --- | --- |
| `_QtCommandShellEffectDriver` | 消费typed result、一次性switch到七个typed method、调用既有`bridge.refresh()`、发出非effect透明结果或私有completion | 读取业务owner、直接改interaction/QAction/revision、重新dispatch、continuation、重试或显示反馈 |
| `_QtCommandShellEffectPort` | 把固定参数委托给实际shell/theme/About/platform/terminal-close owner，并把明确expected failure返回为私有failure纯值 | 重新解析`CommandShellEffect`、补读Project/DocumentSession/receipt/canvas/旧action，或捕获未知异常伪装成功 |
| 实际Widget/platform adapter | Media/Export Panel可见性、semantic theme、原生About、平台打开output与窗口terminal close的真实副作用和本地生命周期 | command-state、dirty/history、Router授权或export/canvas真相 |
| composition root | 组装依赖、保持对象生命周期、连接最终feedback | 另建command bus、平行shortcut/effect executor或第二套业务truth |

`EFFECT_REQUIRED`的Snapshot B始终是执行前状态。driver对每个effect尝试（成功或expected failure）都在port返回后调用`bridge.refresh()`；该调用取得fresh Router snapshot并先更新registry，之后才以私有completion通知future feedback。非effect`CommandResult`仅透明下游，原始effect result不会下游转发，因此没有第二个executor可再次执行同一个effect。About、Open Output和Close Application也遵守同一refresh规则，即使其command observation没有变化；刷新/投影/类型协议失败原样传播，不能以B或旧snapshot代替。

Panel/theme成功必须严格按“typed method -> 真实owner提交观察值 -> interaction provider可读 -> `bridge.refresh()` -> registry应用fresh snapshot -> completion通知”提交。driver没有任何`CommandInteractionContext`、Panel/theme setter、QAction checked setter或command revision写入口。expected shell failure表示该effect未提交目标观察值，只影响未来feedback；不回滚或伪造Router、DocumentSession、Core、Project/history/dirty或export成功。未知异常、port返回类型/字段/code违约和post-effect refresh失败不是expected feedback，不应被吞掉；没有timer、自动重试或effect replay。

`CLOSE_APPLICATION`的特殊边界同样属于该私有port：Router只在DocumentSession已经`CLOSED`后给出effect，shell driver不会再次普通dispatch`application.exit`。实际terminal-close owner必须先建立绑定当前`QMainWindow`实例与当前关闭事务的一次性、不可复制capability，再请求真实窗口关闭。未来`closeEvent`只有消费该capability时才accept，并且不得进入dirty/export/Router流程；消费、窗口销毁、重复close或旧session/stale事件都使capability不可再用。没有capability的系统关闭、Alt+F4和标题栏关闭一律普通dispatch`application.exit`并`ignore`当前event；pending期间窗口保持可见。不得用global/static bool、窗口可见性或“曾经关闭过”推断授权。

本设计只允许Export Panel显隐和Router已给出规范绝对Path后的Open Output；继续禁止`export.start`产品接线、preset进入`ExportStartCommandPayload`、Qt从`QComboBox`读取export truth、`CanvasSessionState`、private `CommandExportPort` adapter及对旧`QtExportController`direct-start路径的修改。E2b2d2b已新增私有driver/port unit contract测试；实际产品窗口手动smoke仍待native adapter与composition。本批无人工可触达新路径，手动测试跳过。

#### 10.3.9 E2b2d2c1 Native Shell Port、owner observation 与窗口关闭边界（契约设计完成，未实现）

E2b2d2c1仅补足未来真实接线的私有生命周期契约；没有修改现有Python、测试、Router、DocumentSession或任何公共导出。`command_shell_port.py`未来实现既有七方法`_QtCommandShellEffectPort`的`_QtNativeCommandShellEffectPort`；它只依赖Media Panel、Export Panel、semantic theme、About、平台open-output和terminal-close的窄owner边界，不读取Project、DocumentSession、receipt、canvas或QAction。

Media owner的`set_media_panel_expanded(bool) -> bool`中，`False`固定表示折叠成窄边栏而非销毁；Export owner的`set_export_panel_visible(bool) -> bool`中，`False`固定表示Auxiliary slot关闭/宽度归零而非取消或清除同一export job。semantic theme owner独占Light/Dark应用级状态并以`activate_light()/activate_dark() -> bool`提交；theme不进入Project/history/dirty/preview/export。三者严格`True`都要求目标观察值已提交且interaction provider已可读，严格`False`都要求目标未提交；非bool违约、未知异常原样传播。Light/Dark checked仍只由fresh snapshot投影，port不得直接改QAction。

About使用当前live产品窗口为native modal parent，并复用`_QtCommandModalState`和`_QtFocusRestoration`：modal active必须在显示前设为True、所有退出以`try/finally`设回False；正常关闭成功，无parent/已关闭adapter可映射`about_unavailable`。Open Output只接收Router给出的绝对Path，以`QUrl.fromLocalFile()`/`QDesktopServices.openUrl()`提交系统；严格False为`output_open_failed`，True仅代表平台接受请求，未知异常原样传播。两者均由shell driver在port返回后统一refresh，port不直接refresh/dispatch。旧`QtExportController.open_output()`不进入未来产品路径。

`window_close.py`未来固定拥有当前QMainWindow绑定的一次性terminal-close controller与唯一普通关闭请求边界：私有`_QtApplicationExitRequestPort.request_application_exit() -> None`仅由composition的`_QtBridgeApplicationExitRequestPort`实现，后者只调用既有`_QtCommandDispatchBridge.dispatch(CommandId.APPLICATION_EXIT)`。无terminal capability的`closeEvent`必须先ignore当前event，再恰好请求该port；它不能读取dirty/export、调用DocumentSession、`QApplication.quit()`或强制销毁窗口。系统关闭、Alt+F4和标题栏关闭均按此同一Router链执行，pending期间保持窗口可见，重复请求仍是新的普通Router请求。

terminal capability只能由`CLOSE_APPLICATION` effect触发：native port为当前window/当前close事务建立不可复制、一次性capability并调用一次`window.close()`；精确匹配的`closeEvent`消费后accept且绝不再次dispatch。拒绝/返回失败、未消费、重复close、窗口销毁、adapter关闭、新窗口及old/stale事件均撤销或失效；预期不可用映射既有`terminal_close_unavailable`，未知异常原样传播。它不是global/static bool，也不以可见性推断。

Exit进入CLOSED后的视觉关闭与DocumentSession terminal必须分层：`closeEvent`不得同步销毁shell driver、bridge、registry或Router，QMainWindow不得使用`WA_DeleteOnClose`。严格顺序为`DocumentSession CLOSED -> CLOSE_APPLICATION effect -> capability -> window.close/closeEvent accept -> port return -> bridge.refresh -> registry fresh CLOSED snapshot -> effect_finished -> composition受控teardown`。composition只在completion后或事件循环退出阶段关闭shell driver、port、continuation/result driver、bridge、registry并释放窗口；这不改变第8.6、9节既有的`export -> preview -> editing/document release`与DocumentSession close authority。

后续实现的自动测试必须覆盖owner strict bool/observation、七effect、About、Open Output、普通/terminal close、capability撤销/stale、post-close refresh/completion、teardown和rapid close；真实窗口实现后再进行系统关闭、Alt+F4、标题栏、dirty/export pending、Panel/theme/About/Open Output人工验收。本批无人工可触达新路径，手动测试跳过。

#### 10.3.10 E2b2d2c2a 私有 Qt Window Close Controller Foundation（实现、自动测试与针对性真实Qt窗口验收已通过）

`window_close.py`现已实现私有`_QtApplicationExitRequestPort`、`_QtBridgeApplicationExitRequestPort`和`_QtWindowCloseController`，仍不修改任何公共导出。bridge adapter只以既有`_QtCommandDispatchBridge.dispatch(CommandId.APPLICATION_EXIT)`请求普通exit，不经QAction、shortcut、registry trigger或第二条Router/result pipeline。

controller构造时只绑定一个当前QMainWindow和该窄request port；未来产品窗口的`closeEvent`以`handle_close_event(self, event)`委托。无terminal capability时严格先`ignore()`当前真实QCloseEvent，再恰好请求一次普通exit；异常保留原样，标题栏、Alt+F4和重复系统关闭均为独立请求。controller不读dirty、active export、DocumentSession或Router token，也不直接隐藏、销毁窗口或调用`QApplication.quit()`。

`request_terminal_close() -> bool`为当前controller/current window/本次同步调用建立不可导出的object capability，然后恰好调用一次同一window的`close()`。只有同步matching event消费/撤销capability并`accept()`，且`window.close()`返回`True`才成功；matching terminal event不再普通dispatch。拒绝、未消费、重复、rapid/reentrant、其他window event、window destroyed和controller close均撤销或使capability不可用并返回`False`，供后续native port映射`terminal_close_unavailable`；未知`window.close()`异常在撤销live capability后原样传播。`close()`幂等且只解除window destroyed观察，不负责任何pipeline teardown；不设置`WA_DeleteOnClose`。

`tests/ui/test_qt_window_close.py`的16项PySide6 offscreen测试已实际覆盖上述普通/terminal QCloseEvent顺序、adapter、撤销、异常、窗口绑定、reentrant和`__all__`不变；Qt命令链为213 passed，全量为2022 passed、0 skipped、退出码0。用户已于2026-07-22在使用该私有foundation的临时真实Qt验证窗口中确认：标题栏、Alt+F4和重复普通关闭均保持窗口可见且每次增加普通exit请求；terminal按钮输出`(True, False)`、不增加普通exit请求并正常关闭窗口；控制台无traceback、线程警告或退出挂起。这不等于产品QMainWindow、产品`closeEvent`接线、native port、真实Panel/theme/About/Open Output owner、shell driver的post-close refresh/completion或composition teardown验收；它们仍未实现。不得据此声明native shell effect、E、v0.12.2或v0.12完成。

#### 10.3.11 E2b2d2c2b 私有 Native Qt Shell Effect Port（实现与自动测试完成；人工产品验收延期）

本批新增私有`command_shell_port.py`，以当前`QMainWindow`、三个窄owner、同一`_QtCommandModalState`和既有`_QtWindowCloseController`实现既有七方法`_QtCommandShellEffectPort`；没有修改driver、controller、Router、DocumentSession、公开API、产品窗口或composition。三个owner严格以`True`表示目标观察已提交并可供后续interaction读取，以`False`表示未提交，非`bool`和未知异常原样暴露。failure code、精确方法形状及About/Open Output语义以[Command Routing §4.6](COMMAND_ROUTING_V0_1.md)为准。

controller新增私有只读`is_bound_to(window)`，只比较构造时的精确window identity。port只通过该窄查询确认controller绑定的正是About parent所属window；任何不匹配均在构造时以`ValueError`拒绝，不读取controller私有字段，也不触发任一窗口关闭或owner副作用。

port只将terminal effect委托给controller，不直接关闭应用，也不在port或`closeEvent`拆除pipeline。真实shell driver与native port/controller的测试集成已验证严格顺序仍为`owner/native effect -> bridge.refresh -> registry fresh snapshot -> effect_finished -> future composition teardown`；terminal关闭测试窗口后仍可完成refresh、registry和completion，窗口没有`WA_DeleteOnClose`。port关闭幂等，且不关闭window、owner、modal state或controller。E2b2d2c3c2已单独实现semantic theme owner，但真实Panel、产品`QMainWindow`/`closeEvent`接线、feedback、composition及teardown仍未实现；本批尚无真实产品入口，按当前协作规则不创建临时人工harness，About、focus、系统Open Output、terminal及未接线产品能力的人工验收延期至产品`QMainWindow`/composition接线批次，不能据此声明E、v0.12.2或v0.12完成。

#### 10.3.12 E2b2d2c3a Product Shell owner 与 `QMainWindow` seam（契约设计完成，未实现）

E2b2d2c3a不创建产品窗口或composition；它为DocumentSession终态与未来私有产品壳之间固定一条唯一的关闭边界。产品`QMainWindow`只持有结构、Welcome/Editor页面seam和一次性private controller bind，不拥有DocumentSession、dirty、active export、Router token或任何child coordinator；Central Page Host只是composition/result projection，不能成为第二份document或job真相。无active document显示Welcome，fresh READY session/runtime才显示Editor，NO_DOCUMENT才回Welcome；失败、取消或pending保持当前页面，CLOSED直接继续terminal-close而不回Welcome。详细owner、provider和产品结构边界由[Command Routing 4.7](COMMAND_ROUTING_V0_1.md#47-v0122-e2b2d2c3aproduct-shell-owner-与-qmainwindow-seam契约设计完成未实现)拥有。

Document lifecycle仍是terminal close与child释放顺序的唯一真相。产品关闭只能保持：

```text
CLOSED -> CLOSE_APPLICATION -> closeEvent accept -> native port返回
    -> bridge.refresh -> registry -> completion -> composition teardown
```

因此`closeEvent`不得直接读dirty/export或调用DocumentSession；accept不等于可释放composition。`_QtWindowCloseController`继续只消费当前window/current transaction的一次性capability，`WA_DeleteOnClose`禁止，terminal completion之前不得关闭shell driver、port、continuation/result driver、bridge、registry或释放窗口。普通系统关闭仍每次经唯一bridge进入Router；未绑定、重复绑定和错window绑定均是composition contract violation，不得退化为本地关闭或第二条pipeline。

#### 10.3.13 E2b2d2c3b Private Product Shell、Welcome/Editor 与 Panel Owners Foundation（实现与自动测试完成；人工产品验收延期）

`product_shell.py`现在私有实现`_QtProductShellWindow`、`_QtProductMediaPanelOwner`与`_QtProductExportPanelOwner`。window只持有QMainWindow结构、Central Page Host、Welcome/Editor页面、Splitter/slot和既有controller的closeEvent委托；它不持有DocumentSession、dirty、export job、Router token、child coordinator或第二条pipeline。构造器严格接收既有`ReferencePreviewPanel`、`TimelineView`与`ExportPanel`，并在Editor中始终复用同一实例。

Welcome初始显示，两个页面方法仅切换当前`QStackedWidget`；它们不根据READY/NO_DOCUMENT/CLOSED判断或保存第二份document状态。Upper/Timeline/Preview最小尺寸固定为320/220/480 logical px；Media首次目标300（允许280–320，最小240），折叠为48 px并在本次owner生命周期内恢复折叠前合法宽度；Export首次320、slot允许280–380，隐藏为零宽并恢复本次会话隐藏前宽度，且不对同一ExportPanel施加320 px maximumWidth。两个owner在`True`返回前均已提交可读观察，window不实现这两个窄方法。

window必须先构造，再由composition用精确同一window构造既有controller并调用一次`bind_close_controller()`；错window/controller在保存前`ValueError`，重复bind为`RuntimeError`，未绑定closeEvent先ignore再`RuntimeError`，绑定后只调用一次`handle_close_event(self, event)`。本批未创建composition或teardown：terminal accept后仍遵循第10.3.12节的`CLOSED -> CLOSE_APPLICATION -> closeEvent accept -> native port返回 -> bridge.refresh -> registry -> completion -> composition teardown`。真实PySide6 offscreen测试已覆盖该私有foundation；没有真实产品入口，人工产品验收延期至首次真实QMainWindow/composition接线。

#### 10.3.14 E2b2d2c3c1/c2 Private Semantic Theme Owner 与 document/composition 交界（最小实现完成；视觉人工验收延期至首次真实产品入口接线）

semantic theme是应用级瞬时视觉/未来设置状态，不是DocumentSession child，也不是Project session state。E2b2d2c3c2已经实现私有`semantic_theme.py`：唯一严格bool truth从两份集中token表纯推导，构造期与后续切换同步提交QApplication palette、bounded QSS、Timeline和Preview，并在失败时逆序恢复。DocumentSession不得保存、创建、关闭、重置或在New/Open/Save/Close/Exit中迁移theme；完整dirty snapshot、`project_revision`、history、preview transport/position和Export job均不观察主题切换。`CommandInteractionContext.theme_light_active`仍只是由同一个私有owner零参getter产生的fresh bool projection，不能被DocumentState、QAction或缓存result反向写入。

后续composition的最小时序固定为：先按现有公共构造方式构造Product Shell及其既有`TimelineScene`/`TimelineView`/`ReferencePreviewPanel`实例；再以显式Light/Dark初始值构造唯一private semantic theme owner并完成初始token应用；随后把**同一实例**同时交给native shell port，并把其getter注入interaction adapter。owner仅经私有、非`__all__`的sink adapter或私有方法向既有Scene/Preview提交token，不要求任何公共构造器新增theme参数。Product Shell本身不保存mode，也不代理getter。foundation测试除直接以显式QApplication和固定sink构造owner外，现以同一真实owner定向注入native port与fresh interaction adapter，证明port成功返回后新bool已可读且port不直写QAction；这不构成产品composition、页面切换或设置恢复。

主题owner没有document child资源、timer、thread、worker、文件handle或信号订阅，因此最小foundation不需要新的`close()`/teardown API或第二个`closed`生命周期状态，也不得在terminal close时恢复系统palette、切换默认主题或触碰Widget结构。它在`CLOSED -> CLOSE_APPLICATION -> ... -> effect_finished`完成前保持可用；composition只在既有terminal completion之后按对象图释放其引用。该规则不改变DocumentSession既有`export -> preview -> editing/document release`顺序，也不给theme插入或重排任何child生命周期步骤。

当前没有真实product composition或正式产品入口；按本批决定不创建或要求运行临时人工harness，即使既有`TimelineScene`或`ReferencePreviewPanel`路径可由example经过。semantic theme视觉人工验收延期至首次真实产品入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险。默认主题与`QSettings`恢复仍未决，不得由本owner或DocumentSession静默决定。

#### 10.3.15 E2b2d2c3d1 Private Product Menu / Toolbar Command Surface（实现与自动测试完成；人工产品验收延期）

私有`_QtProductCommandSurface`只依赖既有registry与Product Shell的私有host seam，不读取或缓存`DocumentSession`、Project、history、preview/export状态、Panel/theme truth、snapshot、shortcut或disabled reason。Menu、Toolbar和既有shortcut因而逐对象共享registry-owned QAction；visible、enabled、checked、toolTip与statusTip继续仅由fresh `CommandStateSnapshot`投影。surface不连接`triggered`、不调用Router/bridge/owner、也不构造QActionGroup或第二套状态。

其当前File/Edit/View/Playback/Help和六项Global Toolbar矩阵以Command Routing第4.10节为准；未实现Import及6个hidden CommandId、局部Preview/Export actions均不进入该全局surface。`close()`只幂等拆除surface自己的Menu/Toolbar引用，registry仍为QAction owner且继续可投影/触发；Shell、bridge、Router、window与pipeline均不关闭。当前没有真实产品路径可验收，菜单、工具栏与快捷键人工产品验收延期至首次真实产品入口接线。

### 10.4 CommandReasonCode全集与语义

`CommandReasonCode`成员名与value固定如下，共25项；不得在D1b自行增加code：

| Enum member | value | 稳定语义 |
| --- | --- | --- |
| `NO_DOCUMENT` | `no_document` | 没有active document |
| `DOCUMENT_CLOSED` | `document_closed` | application document session已不可逆CLOSED |
| `DOCUMENT_OPENING` | `document_opening` | 当前OPENING阻止该命令 |
| `DOCUMENT_SAVING` | `document_saving` | 当前SAVING阻止该命令 |
| `DOCUMENT_CLOSING` | `document_closing` | 当前CLOSING阻止该命令 |
| `DOCUMENT_CLEAN` | `document_clean` | Save没有持久变化可提交 |
| `DOCUMENT_SAVE_AS_REQUIRED` | `document_save_as_required` | D2直接Save preflight要求转Save As；D1对dirty legacy/recovered的Save保持enabled，因此不把它用作该状态的disabled reason |
| `MODAL_ACTIVE` | `modal_active` | modal dialog接管全局command |
| `TIMELINE_DRAG_ACTIVE` | `timeline_drag_active` | 未提交Timeline drag阻止冲突命令 |
| `EXPORT_ACTIVE` | `export_active` | active export阻止document switch |
| `EXPORT_JOB_ACTIVE` | `export_job_active` | active export阻止新Start |
| `EXPORT_JOB_INACTIVE` | `export_job_inactive` | 当前没有可再次接收Cancel的active job；包括已进入不可重复Cancel的清理态 |
| `NO_SELECTION` | `no_selection` | 当前命令没有可执行Clip target；对Split同时覆盖缺失/stale selection和`video_time`不在严格内部，不能改用`feature_unavailable` |
| `FOCUS_OUTSIDE_SCOPE` | `focus_outside_scope` | 当前content focus不属于命令scope |
| `NOTHING_TO_UNDO` | `nothing_to_undo` | history不可undo |
| `NOTHING_TO_REDO` | `nothing_to_redo` | history不可redo |
| `PREVIEW_CLOSED` | `preview_closed` | preview observation缺失或status为CLOSED |
| `PREVIEW_ERROR` | `preview_error` | transport命令被preview ERROR阻止 |
| `PREVIEW_RETRY_UNAVAILABLE` | `preview_retry_unavailable` | preview当前不是可Retry的ERROR |
| `TIMELINE_EMPTY` | `timeline_empty` | 当前Timeline没有任何item |
| `CANVAS_UNSELECTED` | `canvas_unselected` | Start前尚未显式选择canvas preset |
| `EXPORT_RETRY_UNAVAILABLE` | `export_retry_unavailable` | 没有真实可Retry的last request |
| `EXPORT_OUTPUT_UNAVAILABLE` | `export_output_unavailable` | 没有当前真实成功receipt output |
| `FEATURE_UNAVAILABLE` | `feature_unavailable` | capability未实现且command hidden；不得作为普通业务状态兜底 |
| `COMMAND_STATE_STALE` | `command_state_stale` | D2 invocation的session/command revision已陈旧；D1 projection不以此禁用当前snapshot |

#### 10.4.1 E2b2a QAction禁用原因中文投影（已完成）

registry集中维护下列稳定中文文案；它只消费结构化`CommandReasonCode`，不解析Router error message、异常文本或英文message。visible disabled state若未来带有非空且去除空白后仍非空的`user_text`，该值已被视为明确本地化覆盖；空白`user_text`仍回退此表。当前D1 coordinator固定生成`user_text=None`，本批不改变它。

| `CommandReasonCode` | QAction tooltip/status tip 中文文案 |
| --- | --- |
| `NO_DOCUMENT` | 请先新建或打开工程 |
| `DOCUMENT_CLOSED` | 工程已关闭，请新建或打开工程 |
| `DOCUMENT_OPENING` | 正在打开工程，请稍候 |
| `DOCUMENT_SAVING` | 正在保存工程，请稍候 |
| `DOCUMENT_CLOSING` | 正在关闭工程，请稍候 |
| `DOCUMENT_CLEAN` | 工程没有需要保存的更改 |
| `DOCUMENT_SAVE_AS_REQUIRED` | 请使用“另存为”选择新位置 |
| `MODAL_ACTIVE` | 请先完成当前对话框 |
| `TIMELINE_DRAG_ACTIVE` | 请先完成当前拖拽 |
| `EXPORT_ACTIVE` | 请先完成或取消当前导出 |
| `EXPORT_JOB_ACTIVE` | 已有导出任务正在进行 |
| `EXPORT_JOB_INACTIVE` | 当前没有可取消的导出任务 |
| `NO_SELECTION` | 请先选择一个可编辑的片段 |
| `FOCUS_OUTSIDE_SCOPE` | 请将焦点切换到可操作区域 |
| `NOTHING_TO_UNDO` | 没有可撤销的操作 |
| `NOTHING_TO_REDO` | 没有可重做的操作 |
| `PREVIEW_CLOSED` | 请先打开工程预览 |
| `PREVIEW_ERROR` | 预览出错，请重试预览 |
| `PREVIEW_RETRY_UNAVAILABLE` | 当前预览无需重试 |
| `TIMELINE_EMPTY` | 时间轴为空，请先添加片段 |
| `CANVAS_UNSELECTED` | 请先选择导出画布 |
| `EXPORT_RETRY_UNAVAILABLE` | 当前没有可重试的导出 |
| `EXPORT_OUTPUT_UNAVAILABLE` | 当前没有可打开的导出文件 |
| `FEATURE_UNAVAILABLE` | 当前功能暂不可用 |
| `COMMAND_STATE_STALE` | 命令状态已更新，请重试 |

所有disabled action必须用同一条文案设置tooltip和status tip。重新投影为enabled时，registry会清除已设置的禁用原因；Qt对空tooltip按自身规则回退显示action text不构成保留旧原因。hidden action同时为不可见和disabled，因此也不会从其action shortcut触发。

### 10.5 确定性precedence

同一命令只产生一个reason。实现必须按以下层级短路，不能依赖dict/set遍历或调用方判断顺序：

1. **Capability**：不在冻结`available_commands`中的命令直接按hidden规则返回`feature_unavailable`；其他状态不覆盖它。
2. **Terminal**：visible command在`CLOSED`全部返回`document_closed`。
3. **Modal**：其余visible command在`modal_active=True`全部返回`modal_active`；dialog local按钮不属于这28个global command。
4. **Operation task-local正例**：在`OPENING/SAVING/CLOSING`，有旧/当前`session_id`时`export.open_panel`可用；`export.open_output`只有`output_path`存在时可用；`export.cancel`只有`cancel_available=True`时可用。正例先于operation reason；条件不成立则不构成例外并进入第5层。`export.retry`会创建新job，永不属于task-local例外。
5. **Document operation**：未获例外的命令按`OPENING -> document_opening`、`SAVING -> document_saving`、`CLOSING -> document_closing`禁用；但OPENING仍允许Light/Dark和About，SAVING仍允许Light/Dark、About、Media Panel以及按正常family规则运行的preview和已实现view命令，CLOSING没有其他allow-list。
6. **Document absence**：`NO_DOCUMENT`按第10.6节投影，其余document-bound命令返回`no_document`。
7. **Timeline drag**：在READY/SAVING allow-list内，drag对New/Open/Close/Save/Save As/Exit、全部edit命令和Timeline zoom命令返回`timeline_drag_active`。
8. **Active export switch gate**：READY下`document.new/document.open/document.close`在active job时返回`export_active`；Exit、Save、Save As和edit不受该gate影响。若drag与active export同时存在，第7层的`timeline_drag_active`胜出。
9. **Command family**：最后按第10.7节各命令的固定次序判断dirty/history/focus/selection/preview/export/canvas。

family内部的关键冲突固定为：

- playback toggle/begin按`preview_closed -> preview_error -> timeline_empty -> focus_outside_scope`判断，因此Preview ERROR与focus不匹配同时存在时使用`preview_error`；
- Split/Delete按`focus_outside_scope -> timeline_empty -> no_selection`判断；Split的严格区间不合法使用`no_selection`；
- Export Start按`export_job_active -> timeline_empty -> canvas_unselected`判断；
- operation状态下，真实task-local正例先于`document_opening/saving/closing`，负例回到operation reason，而不是返回task自身inactive/unavailable reason；READY下才使用`export_job_inactive/export_retry_unavailable/export_output_unavailable`。

### 10.6 DocumentStatus × command family矩阵

以下矩阵先应用hidden、CLOSED和modal层，再按状态解释；“family规则”指第10.7节，仍会应用drag/focus等后续条件。

| DocumentStatus | document/application | edit | view/theme/help | playback | export |
| --- | --- | --- | --- | --- | --- |
| `CLOSED` | 全部`document_closed` | 同左 | 同左 | 同左 | 同左 |
| `NO_DOCUMENT` | New、Open、Exit enabled；Open Recent仍hidden；Close/Save/Save As为`no_document` | `no_document` | Light/Dark、About enabled；Media Panel和zoom为`no_document`（zoom当前先命中hidden） | `no_document` | `no_document` |
| `OPENING` | `document_opening` | `document_opening` | Light/Dark、About enabled；其余`document_opening` | `document_opening` | 只允许第10.5节task-local正例；其余含Start/Retry为`document_opening` |
| `SAVING` | 全部含Exit为`document_saving` | `document_saving` | Light/Dark、About、Media Panel及未来已实现zoom走family规则 | toggle/begin/retry走family规则；frame step当前hidden | 只允许task-local正例；Start/Retry为`document_saving` |
| `CLOSING` | `document_closing` | `document_closing` | `document_closing` | `document_closing` | 只允许task-local正例；其余含Retry为`document_closing` |
| `READY` | family规则 | family规则 | family规则 | family规则 | family规则 |

New/Open/Close不会自动cancel export。READY active export时这三项使用`export_active`；Application Exit继续enabled并在D2进入既有WAIT/CANCEL lifecycle。operation状态的`export.cancel`也只提交真实coordinator的协作cancel，不声称terminal。

### 10.7 READY及SAVING allow-list的逐命令规则

下表与第10.5节共同使28个CommandId都有唯一结果。`enabled`表示通过所有更高precedence后无reason。

| CommandId | 最终family规则 |
| --- | --- |
| `document.new` / `document.open` | READY enabled；drag先禁用，active export随后禁用 |
| `document.open_recent` | 当前始终hidden |
| `document.close` | READY需active document；drag先禁用，active export随后禁用 |
| `document.save` | drag先禁用；`is_dirty=False`为`document_clean`；dirty时enabled。CANONICAL执行普通Save；LEGACY/RECOVERED仍enabled但D2固定路由Save As，不得覆盖source path |
| `document.save_as` | drag先禁用；READY无论clean/dirty及CANONICAL/LEGACY/RECOVERED均enabled；active export不阻止 |
| `application.exit` | drag先禁用；READY enabled，active export不禁用而进入WAIT/CANCEL gate |
| `edit.undo` | drag后依次要求focus为TIMELINE、`editing_session.can_undo=True`；否则`focus_outside_scope`或`nothing_to_undo` |
| `edit.redo` | 同Undo，最后使用`nothing_to_redo` |
| `edit.split` | drag后依次要求TIMELINE focus、Timeline非空、当前可执行Split target；最后失败为`no_selection` |
| `edit.delete` | drag后依次要求TIMELINE focus、Timeline非空、有效selected Clip/link target；最后失败为`no_selection` |
| `view.media_panel` | active editor时enabled，`checked=media_panel_visible`；SAVING仍可用 |
| `view.timeline_zoom_in/out/reset` | 当前始终hidden。未来上线前必须另行固定zoom bounds observation与reason，不能在本契约下提前visible |
| `view.theme_light/dark` | 除CLOSING/CLOSED/modal外enabled；checked互为反值，改变theme不改变Project/dirty |
| `playback.toggle` | preview缺失/CLOSED为`preview_closed`，ERROR为`preview_error`，Timeline空为`timeline_empty`，focus不在TIMELINE/PREVIEW为`focus_outside_scope`，否则enabled；checked映射`requested_playing` |
| `playback.begin` | 与toggle相同gate和顺序，但`checked=None` |
| `playback.previous_frame/next_frame` | 当前始终hidden |
| `playback.retry` | preview缺失/CLOSED为`preview_closed`；status为ERROR时enabled；其他status为`preview_retry_unavailable`；不要求content focus |
| `export.open_panel` | READY有active document即enabled，checked映射`export_panel_visible`；operation状态按task-local规则 |
| `export.start` | 依次要求无active job、Timeline非空、`canvas_preset_selected=True`；失败依次为`export_job_active/timeline_empty/canvas_unselected` |
| `export.cancel` | READY仅`cancel_available=True`时enabled，否则`export_job_inactive`；operation状态只允许正例 |
| `export.retry` | READY仅`retry_job_id is not None`时enabled，否则`export_retry_unavailable`；operation状态从不例外 |
| `export.open_output` | READY仅`output_path is not None`时enabled，否则`export_output_unavailable`；operation状态只允许正例 |
| `help.about` | 除CLOSING/CLOSED/modal外enabled |

`FocusScope`全集固定为`GLOBAL/TIMELINE/PREVIEW/MEDIA/TEXT_INPUT`。Undo/Redo/Split/Delete只接受TIMELINE；toggle/begin只接受TIMELINE或PREVIEW；其他当前visible命令不做focus gate。menu/toolbar取得临时focus时必须继续提交触发前content scope；`TEXT_INPUT`因此稳定阻止Timeline/Playback shortcut，但不阻止Ctrl+N/O/S等document命令。

Timeline empty定义为当前main Timeline没有任何item，不从duration label、Scene rect或Preview frame推断。Preview ERROR不阻止Core edit；Split继续使用状态中可观察的精确`video_time`和Core严格区间。selection stale只影响selection命令，不作为输入组合异常。

### 10.8 独立command_revision与语义key

一个应用生命周期只创建一个`CommandStateCoordinator`。constructor不分配revision；第一次**成功**`project()`返回`command_revision=0`并缓存语义key，后续只有key变化才加1。相同语义的重复projection保持原值；校验失败不推进。新document session不重建coordinator，session改变通过key推进revision。counter是实例内非负单调整数，不使用hash值、tuple本身、时间戳或进程全局变量冒充revision。

revision比较先把原始preview observation规范为一个内部、非公开的preview execution mode：

```text
preview is None或PlaybackStatus.CLOSED -> CLOSED
PlaybackStatus.ERROR                     -> ERROR
PlaybackStatus.ENDED                     -> ENDED
PAUSED/SEEKING/BUFFERING/PLAYING          -> READY
```

原始`playback_status`仍保留在`PreviewCommandObservation`并用于纯projection；该normalized mode只服务`command_revision`语义比较，不新增公开enum或字段。语义key精确由以下内容组成：

1. 28条state的`command_id/visible/enabled/reason_code/checked`规范tuple（D1的`user_text`恒为None，不单独比较）；
2. `session_id`、`project_id`、`timeline_id`、`project_revision`、active `path`和`source_kind`；
3. Core派生的规范selection execution target key：无/stale、单Clip ID或AV link ID；
4. normalized preview execution mode与`PreviewCommandObservation.requested_playing`；Split合法性只通过第1项的门禁结果进入；
5. export的`active_job_id`、`retry_job_id`和成功`output_path`。

该key明确产生以下结果：

- 任一`project_revision`变化都递增，即使28条enabled结果暂时相同，因为当前Save/Export执行目标的Project语义已变化；
- `requested_playing`变化递增，因为`playback.toggle`的checked与执行目标变化；
- normalized mode在`CLOSED/ERROR/ENDED/READY`之间变化时递增：CLOSED/ERROR改变门禁，ENDED与READY的Play/Toggle执行目标不同，ENDED会从0重新开始；
- `PAUSED/SEEKING/BUFFERING/PLAYING`之间切换时，如果`requested_playing`、最终CommandState、Split合法性和其他执行target均不变，不得仅因transport内部阶段变化而递增；
- 成功export的`output_path`变化递增；active cancel target或retry frozen request identity变化也递增；
- selection在无/stale、不同单Clip或不同AV link target之间变化递增；点击同一linked pair的另一个member不递增，因为执行target仍是同一link；
- Split合法/不合法翻转会改变`edit.split`state并递增；playhead在同一选中Clip严格合法区间内连续移动不递增；
- focus从一种scope切到另一种但所有command state不变时不递增；Panel/theme checked或任一gate/reason变化通过第1项递增。

明确忽略：

- `DocumentState.state_revision`/snapshot中的`document_revision`本身、`operation_id`、`display_name`、`observed_schema`和`last_error`；仅这些变化且命令语义不变时`command_revision`不递增，但返回Snapshot仍携带最新`document_revision`；
- raw Project DTO/canonical bytes、history cursor数值和entry内容；只比较显式`project_revision`与最终can_undo/can_redo projection；
- raw selected member ID在它规范到同一AV link target时的变化，以及Qt item/selection对象；
- preview generation、device epoch、连续`position/video_time`、visual/frame/error payload、buffer、submitted range、worker、dropped frame、diagnostics，以及normalized READY组内的原始transport phase变化；只有normalized mode、requested playing或Split最终合法性变化才进入key；`video_time`本身不直接比较；
- export progress、phase、error message/diagnostics和backend状态细节；只有门禁bool及active/retry/output执行target变化才进入key。

#### 10.8.1 E2b2a QAction snapshot application（已完成）

`_QtCommandActionRegistry.apply_snapshot(snapshot) -> bool`只接受真实`CommandStateSnapshot`。在修改任何QAction前，它必须验证完整28项规范顺序的snapshot及所有`CommandState`字段，并为当前22项先计算完整presentation；校验或计算失败时所有action保持此前状态。每个已注册action的`visible`、`enabled`和checkable action的`checked`只来自同CommandId的state，非checkable action固定不checkable；registry不参考Widget、action当前checked、Project或任何owner状态重新计算。

registry只记录最近一次**成功**应用的`command_revision`与完整action presentation，绝不自行推进、伪造或重置revision：

1. 首次或更高revision完整应用并返回`True`；
2. 更小revision不修改任一action并返回`False`；
3. 相同revision且全部action presentation一致时幂等返回`False`；`document_revision`单独变化不影响这个判断；
4. 相同revision但任一`visible`、`enabled`、`reason_code`、effective disabled text或`checked`不同，属于上游契约违约，必须在任何修改前fail-fast；
5. disabled action同时以同一条第10.4.1节文案设置tooltip/status tip；enabled action清除旧禁用原因；hidden action仍同时不可见、disabled且不能由其shortcut触发。

E2b2b在每次普通dispatch前调用这条投影路径，并在发送typed result通知前先应用`result.snapshot`；它不保存额外snapshot或业务真相。

### 10.9 D1、D2与E阶段边界

- **D1a（已完成）**：只锁定本文与阶段计划，不实现Python、不新增测试、不修改公共导出；
- **D1b（已完成）**：已在`movix.app.command_state`实现上述10个类型、纯projection、确定性precedence、组合校验和独立revision，并同步`movix.app.__all__`、API地图与纯Python契约测试；只消费`canvas_preset_selected`布尔projection，不实现`CanvasSessionState`，也不执行命令；
- **D2a（已完成）**：独立[Command Routing v0.1](COMMAND_ROUTING_V0_1.md)第2至10节已锁定准确计划API、closed payload/result、context/export窄端口、28条route、dialog两阶段与pending continuation；本批次不实现Python、不新增测试、不修改`movix.app.__all__`；
- **D2b1（已完成）**：已经在owner module内实现22个不公开的计划foundation名称、私有28条route classification、无状态dispatch/continuation gate、合法cancel映射、New Project名称规范化和结构化result kernel；没有创建或公开部分工作的`CommandRouter`，当前`movix.app.__all__`仍为82项；
- **D2b2a（已完成）**：在owner module内建立只支持构造与`snapshot()`的非公开`CommandRouter`，每次fresh resolve同一context、复核owner identity、组装最小preview/export observation并调用唯一`CommandStateCoordinator.project()`；
- **D2b2b1（已完成）**：`dispatch()`严格执行Snapshot A/B两次fresh gate；合法cancel及其他A gate拒绝只resolve一次，五条纯shell effect使用B context/B Snapshot且不调用owner。尚未授权route的内部检查点不是公共行为；
- **D2b2b2a（已完成）**：四条editing route只调用projection B中的`TimelineEditCoordinator`；Delete/Split从B重新读取selection、Core item/link和preview `video_time`，handler成功或结构化失败后第三次fresh project并返回Snapshot C；
- **D2b2b2b（已完成，D2b2b2整体完成）**：三条preview route只调用projection B中的`AVPreviewCoordinator`；toggle只按B `requested_playing`选择play/pause，begin固定seek到`Time.zero()`，retry沿用ERROR gate，成功或合法`PlaybackError`后第三次fresh project并返回Snapshot C；
- **D2b2b3（已完成，D2b2b整体完成）**：四条export route只使用projection B中的fresh session-bound `CommandExportPort`和B observation；Start dialog与Open Output effect返回B，Start/Cancel/Retry成功或export owner error后返回C，`EXPORT_JOB`不创建token；
- **D2b2c0a（已完成，仅文档）**：锁定第12节的15项storage code映射、包装字段、异常链和owner边界；没有修改Python、测试、公共导出或Router handler；
- **D2b2c0b（已完成）**：DocumentSession四个storage入口已按第12节转换匹配operation的`ProjectStorageError`，DocumentSession契约测试已迁移；没有实现Router route；
- **D2b2c1a（已完成）**：Save/Save As只使用projection B的fresh DocumentSession/DocumentState，B负责dialog与source revision复核，成功和`DocumentSessionError`后返回Snapshot C；Router不识别storage错误类型，未知异常与owner违约原样传播；
- **D2b2c1b1（已完成）**：New/Open只使用projection B的fresh DocumentSession/DocumentState；target/path与dirty/revision重请求返回B，Discard只传`discard_dirty=True`，Save/Save As成功只返回无token的`REINVOKE_COMMAND + C`，terminal成功、document owner error及OPENING pending返回C。Router已安装purpose-bound DOCUMENT_SWITCH token，私有不可变record绑定exact New/Open CommandId、初始session identity、operation与purpose，同一operation最多一个live token且实例内token不复用；
- **D2b2c1b2（已完成，D2b2c1b整体完成）**：直接复用既有私有record/registry实现`continue_pending()`、token stale/unknown/cross-purpose、retry保留与terminal消费；invocation仍携带snapshot的`document_revision`供关联/诊断，但document revision单独变化不构成stale，identity通过后只调用Snapshot A fresh context中的`continue_document_switch()`；
- **D2b2d1（已完成）**：完成Close普通dispatch、dirty Save/Save As/Discard、CLOSE_PROJECT token安装/retry/NO_DOCUMENT消费与purpose隔离；
- **D2b2d2a（已完成）**：完成application.exit普通dispatch、fresh export/dirty、Save/Save As/Discard、直接CLOSED effect、DocumentSessionError映射及EXIT_APPLICATION token安装；私有document continuation record/registry最小扩展到三类purpose。application.exit普通route checkpoint已被Exit continuation checkpoint替代；
- **D2b2d2b（已完成）**：实现`continue_exit_application()` routing、EXIT_APPLICATION同token retry、child pending错误映射与CLOSED terminal消费；Router内部`NotImplementedError` checkpoint已归零；
- **D2b2d3（已完成；D2b2d、完整D2b2c、D2b2与D2整体完成）**：完整审计确认28条route、三类document continuation、fresh gate、owner/error/pending及依赖边界；23项Router API已一次性公开，公共入口为105项唯一名称，Router内部checkpoint为0；
- **E2a（已完成）**：只在既有`TimelineScene`/`TimelineView`落实第10.3.1节的primary Clip selection与drag-active只读观察信号及Qt offscreen回归；没有创建`CommandInteractionContext` provider、Router接线、QAction、dialog、focus/modal/Panel/theme observer、Canvas/Export接线或Qt continuation timer，也没有改变任何app/Core/editing运行行为或公共导出。
- **E2b1（已完成）**：第10.3.2节的私有Qt interaction adapter已把E2a primary selection/drag、QApplication focus和外部窄provider组装为每次fresh的`CommandInteractionContext`，但没有接入Router、QAction或产品composition，也没有改变app公共API。
- **E2b2a（已完成）**：第10.3.3、10.4.1与10.8.1节的私有registry为固定22项可见CommandId创建唯一QAction，集中投影中文disabled reason、visible/enabled/checked与revision防陈旧规则，并且只发送纯`CommandId`。它未接入Router、dialog、menu、toolbar、status bar、shell effect或产品composition，也没有改变app公共API。
- **E2b2b（已完成）**：第10.3.4节的私有bridge将registry的纯`CommandId`接入一次fresh普通Router dispatch，并在结果通知前刷新result snapshot；不增加公开API，也不解释或执行任何result。
- **E2b2c1（已完成，私有foundation）**：第10.3.5节的queued driver以fake/private typed dialog port消费六类dialog和无token REINVOKE；modal与每次fresh普通redispatch语义已验证，不增加公开API，也不读取owner truth。
- **E2b2c2（已完成，私有adapter）**：第10.3.6节的native Qt adapter实现同一窄port的纯值输入、路径规范化、独立overwrite确认边界与focus恢复，不增加公开API，不检查目标存在性，也不改变driver transaction语义。
- **E2b2d1（已完成，私有driver）**：第10.3.7节的单timer driver只驱动三类带token的document continuation；每tick使用latest Router snapshot identity并恰好调用一次`continue_pending()`，stale保留token，terminal/error清理，不增加公开API，也不处理REINVOKE、EXPORT_JOB或shell effect。
- **E2b2d2b（已完成，私有foundation）**：第10.3.8节的E2b2d1下游私有typed shell effect driver/port、七类mapping、post-effect refresh、expected failure与close lifecycle foundation已实现；39项PySide6 offscreen测试只使用fake/private port。没有native port、Widget/platform adapter、QMainWindow、closeEvent、terminal-close capability、composition root或feedback projection，也不增加公共API。
- **E2b2d2c3d1（已完成）**：私有surface把既有registry QAction挂到私有Product Shell的Menu Bar/Global Toolbar，并只拆自身引用；它不接入composition、状态栏反馈或完整shortcut反馈，也没有改变app公共API。
- **E2b2d2c3e1（已完成，仅最小契约设计）**：第9.2节与Command Routing §4.11已锁定private app-owned Canvas session、横/竖语义identity、唯一adapter mapping、runtime export binding、Panel唯一产品迁移及四批实现顺序；它只提前授权这些foundation属于v0.12.2 Product composition前置，不进入v0.12.3或完整Canvas Preview。
- **E2b2d2c3e2a（已完成，首个实施批）**：`src/movix/app/_canvas_session.py`以纯Python私有state落实严格横/竖identity、READY/Save/New/Open/Close/Exit状态语义与stale隔离，`tests/app/test_canvas_session.py`覆盖其不可变snapshot、失败原子性、禁止依赖和公共API不变；它不接入DocumentSession、interaction provider、Router、export adapter、runtime bundle、Qt或产品composition。
- **E2b2d2c3e2b（已完成，第二实施批）**：`src/movix/ui/qt/_product_export.py`实现不持有Qt对象的private adapter与唯一Canvas mapping，`src/movix/app/_command_context.py`实现`CommandExportPort | None` bundle引用和原子preview/export tuple binding；真实coordinator staged attach、失败原子性与DocumentSession关闭权均由自动测试覆盖，不接入Panel、QComboBox或产品入口。
- **E2b2d2c3e2c2（已完成，第三实施批）**：`src/movix/ui/qt/product_export_panel.py`实现session-bound被动Panel adapter，`export_panel.py`提供exclusive/reversible私有seam，`_product_export.py`提供同一command adapter的一次性严格product observation；25项真实PySide6 6.11.1 offscreen测试覆盖close不取得child关闭权、active export不cancel/wait/close、Panel跨session复用与legacy恢复。该adapter没有QTimer，也没有接入真实产品入口。
- **E2b其余范围（后续单独授权）**：实现产品composition接线、唯一50 ms observation pump、真实窗口native dialog人工验收、完整result driver其余分支、shell effect实际执行、disabled shortcut反馈、QMainWindow/closeEvent、composition root与产品窗口；未来若需要上游提供`user_text`，仍须在D1契约内单独授权。Qt只能提交focus、modal、drag、最小selection与Panel/theme checked observation；Canvas控件只能发送横/竖语义selection intent，成功提交后由private app-owned Canvas session投影gate，Qt不能直接提交`canvas_preset_selected`或`ExportPresetId`。Qt也不能提交或伪造dirty、can_undo/can_redo、export active/retry/output、preview status或Project/Clip/link/Split合法性。

D2 stale时返回`command_state_stale`与最新Snapshot且无副作用。QFileDialog检查、QAction enabled、shortcut context、旧snapshot或UI label都不能替代D2 preflight；同一CommandId从menu、toolbar或shortcut进入同一路由。D2不得建立generic command bus、plugin framework、handler registry扩展协议或通用dialog状态机，E不得把QWidget/QAction变成业务真相。

### 10.10 Command Router集成摘要

D1由唯一`CommandStateCoordinator`负责纯command-state projection，不执行命令；D2负责`CommandInvocation`、长期`CommandRouter`、两次fresh gate、typed result/dialog/effect与purpose-bound continuation；E负责Qt、QAction、modal dialog、composition root和shell effect实际执行。Command Router的完整计划契约已经迁移到[Command Routing v0.1](COMMAND_ROUTING_V0_1.md)，本文不再重复D2 DTO签名、28条route或测试矩阵。

一个应用生命周期只创建一个`CommandStateCoordinator`和一个长期`CommandRouter`。stale identity固定为`session_id + command_revision`，`document_revision`只用于关联与诊断；router不缓存旧Project、editing、preview或export owner，每次都通过provider重新解析fresh context并复核真实owner，owner自身仍拥有最终事务与合法性边界。

D2b1至D2b2d2b既有完成范围保持；D2b2d3已完成最终审计、公共导入与API地图同步。当前`movix.app`公共入口为105项唯一名称，`CommandRouter`可从`movix.app`导入；D2b2d、完整D2b2c、D2b2和D2已完成。E2a/E2b1已完成Timeline primary selection/drag、focus与外部窄provider到fresh私有`CommandInteractionContext`的观察组装；E2b2a已完成只消费snapshot的私有QAction registry，E2b2b已使其QAction进入普通Router dispatch并刷新result snapshot，E2b2c1已完成私有typed dialog/reinvoke transaction foundation，E2b2c2已完成私有native Qt typed dialog adapter，E2b2d1已完成只驱动三类document token的私有单timer continuation driver；E2b2d2b已完成紧随其后的私有shell driver/port、fresh completion、expected failure与close lifecycle foundation；E2b2d2c3d1已完成私有Menu/Toolbar Command Surface。产品composition接线、真实窗口native dialog人工验收、完整result driver其余分支、native shell effect实际执行、disabled shortcut反馈、composition root、`QMainWindow.closeEvent`、完整`DocumentSession`及v0.12.2仍未完成。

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

Batch D2b2c0a锁定、D2b2c0b实现DocumentSession的统一结构化异常出口。`ProjectStoragePort`及bootstrap等直接storage调用者仍以`ProjectStorageError`为结构化失败类型，而`DocumentSession`消费并转换该异常。DocumentSession公开操作不再向调用方泄漏`ProjectStorageError`；其document lifecycle与storage业务失败统一使用`DocumentSessionError`。这不是全项目异常体系，不新增generic `BusinessException`、通用异常基类或`exception.py`/`errors.py`/`utils.py`。

既有lifecycle code继续至少包括：

```text
document_operation_active
document_operation_failed
document_saving
document_clean
document_dirty_confirmation_required
document_no_active_project
document_main_timeline_missing
document_save_as_required
document_operation_stale
export_active
document_export_exit_confirmation_required
document_child_close_pending
```

### 12.1 storage code完整映射

`DocumentSessionErrorCode`必须成为`ProjectStorageErrorCode`的完整document-level超集。映射固定为一对一，目标enum的`value`必须与来源enum的`value`完全一致；已有重合项`INVALID_PATH`、`PROJECT_INVALID`和`PERMISSION_DENIED`保持原名称和原值，不创建重复语义名称，也不增加会丢失恢复信息的generic `STORAGE_FAILURE`。

| Project storage source | DocumentSession target | 固定value |
| --- | --- | --- |
| `ProjectStorageErrorCode.INVALID_PATH` | `DocumentSessionErrorCode.INVALID_PATH` | `document_invalid_path` |
| `ProjectStorageErrorCode.TARGET_EXISTS` | `DocumentSessionErrorCode.TARGET_EXISTS` | `document_target_exists` |
| `ProjectStorageErrorCode.SOURCE_NOT_FILE` | `DocumentSessionErrorCode.SOURCE_NOT_FILE` | `document_source_not_file` |
| `ProjectStorageErrorCode.ACCESS_DENIED` | `DocumentSessionErrorCode.ACCESS_DENIED` | `document_access_denied` |
| `ProjectStorageErrorCode.INVALID_JSON` | `DocumentSessionErrorCode.INVALID_JSON` | `document_invalid_json` |
| `ProjectStorageErrorCode.SCHEMA_UNSUPPORTED` | `DocumentSessionErrorCode.SCHEMA_UNSUPPORTED` | `document_schema_unsupported` |
| `ProjectStorageErrorCode.PROJECT_INVALID` | `DocumentSessionErrorCode.PROJECT_INVALID` | `document_project_invalid` |
| `ProjectStorageErrorCode.TEMP_CREATE_FAILED` | `DocumentSessionErrorCode.TEMP_CREATE_FAILED` | `document_temp_create_failed` |
| `ProjectStorageErrorCode.WRITE_FAILED` | `DocumentSessionErrorCode.WRITE_FAILED` | `document_write_failed` |
| `ProjectStorageErrorCode.VERIFY_FAILED` | `DocumentSessionErrorCode.VERIFY_FAILED` | `document_verify_failed` |
| `ProjectStorageErrorCode.DISK_FULL` | `DocumentSessionErrorCode.DISK_FULL` | `document_disk_full` |
| `ProjectStorageErrorCode.PERMISSION_DENIED` | `DocumentSessionErrorCode.PERMISSION_DENIED` | `document_permission_denied` |
| `ProjectStorageErrorCode.SHARING_VIOLATION` | `DocumentSessionErrorCode.SHARING_VIOLATION` | `document_sharing_violation` |
| `ProjectStorageErrorCode.REPLACE_FAILED` | `DocumentSessionErrorCode.REPLACE_FAILED` | `document_replace_failed` |
| `ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED` | `DocumentSessionErrorCode.ATOMIC_PUBLISH_UNSUPPORTED` | `document_atomic_publish_unsupported` |

调用方必须依据主`code`区分目标存在、权限、磁盘满、sharing violation、格式/schema和publication恢复路径；不得解析`message`推断code，也不得把这些失败压成`OPERATION_FAILED`。

### 12.2 包装字段与异常链

当`ProjectStorageError.operation_id`匹配当前DocumentSession operation时，包装后的字段固定为：

| `DocumentSessionError`字段 | 来源 |
| --- | --- |
| `code` | 第12.1节的一对一`DocumentSessionErrorCode` |
| `message` | `storage_error.message`原值 |
| `phase` | `storage_error.phase.value` |
| `operation_id` | `storage_error.operation_id`原值 |
| `path` | `storage_error.path`原值 |
| `cause_code` | `storage_error.cause_code`原值 |
| `cause_path` | `storage_error.cause_path`原值 |
| `details` | `storage_error.details`原值 |

异常链固定为：

```python
raise document_error from storage_error
```

因此原始`ProjectStorageError`必须是包装后`DocumentSessionError.__cause__`，其`diagnostics`仍可供诊断。`diagnostics`不新增为`DocumentSessionError`公开字段，也不得复制或序列化到`details`。`DocumentState.last_error`继续使用既有`DocumentError`投影并保留相同code/message/phase/operation/path/cause/details；不得把异常对象本身放入`DocumentState`或`CommandResult`。

### 12.3 转换入口、状态原子性与独立失败路径

D2b2c0b必须在同一批次一次性统一以下四个公开入口，禁止部分迁移：

- `new_project()`；
- `open_project()`；
- `save_project()`；
- `save_project_as()`。

只改变匹配当前operation的storage异常类型，不改变既有失败原子性：

- 正常storage failure先完成既有状态恢复，再抛包装后的`DocumentSessionError`；previous `READY`/`NO_DOCUMENT`恢复、operation identity清除、`state_revision`与`last_error`规则保持不变；
- Project、Timeline、path、source kind、current/saved snapshot、history和dirty不被错误推进；publication未完成时原文件和既有target保持不变；
- storage返回错误operation identity时仍优先走既有`OPERATION_STALE`，并以原`ProjectStorageError`为cause；
- publication receipt的operation mismatch、其他receipt违约、Core错误和未知异常继续走各自既有路径。非operation receipt mismatch仍以`VERIFY_FAILED`表达，但不得借异常转换假称外部已publication的target被回滚；
- 正常storage failure不得进入unexpected `OPERATION_FAILED`路径；调用方错误和未知异常不由generic catch伪装成storage/lifecycle业务失败；
- Core loader的稳定`ErrorCode/path/details`继续作为cause/details保留，app不解析英文message；platform adapter继续把`OSError`分类为稳定storage code，原始平台异常和cleanup failure留在storage diagnostics；
- user cancellation是明确的cancel result，不伪造error；Close Cancel继续由调用方不调用app表达，不新增`document_close_cancelled`；
- 任一error/cancel不得修改Project、history、baseline、dirty、旧path、旧文件或已有成功export output。

D2b2c0b的代码范围只在`src/movix/app/document_session.py`：扩展既有`DocumentSessionErrorCode`、在`_handle_storage_failure()`附近建立私有且显式的一对一映射/包装、让四个公开入口不再执行重新抛出原storage error的裸`raise`，并保持`_document_error()`只负责`DocumentState.last_error`投影。不得修改`project_storage.py`的错误类型或端口契约，不得修改`command_router.py`、Qt、公共导出数量或新增通用异常模块。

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

Batch D2b2c0b已更新`tests/app/test_document_session.py`中四个公开入口的全部storage失败出口断言：逐项验证15个code的同名同值映射、八个包装字段、`__cause__` identity与diagnostics只留在cause，并保留New/Open/Save/Save As状态、文件、history、dirty、stale operation及receipt违约原子性场景。`tests/app/test_project_storage.py`、`tests/app/test_project_storage_adapter.py`和bootstrap直接storage调用测试继续断言`ProjectStorageError`，证明端口边界没有被上移或全局替换。**在该历史检查点**，`movix.app.__all__`仍为82项且唯一，没有新增公共名称。DocumentSession定向为212 passed；storage fake、adapter、bootstrap直接边界分别为17、12、9 passed；Command Router与command-state回归分别为496、77 passed；全量为1553 passed、0 skipped，全部退出码为0。

Batch D2b2c1a新增13个Command Router测试函数、18个Save/Save As收集用例，覆盖CANONICAL/LEGACY/RECOVERED、B dialog/revision、target/replace、A/B/C owner与projection、合法cancel、完整document error字段映射、真实FakeProjectStorage失败穿过DocumentSession、未知异常、返回违约、post-projection失败和依赖扫描；剩余内部checkpoint从六条缩为New/Open/Close/Exit四条，因此Command Router定向净增16至512 passed。DocumentSession与command-state回归仍分别为212和77 passed；全量1569 passed、0 skipped，全部退出码为0。公共导出仍为82项，`CommandRouter`仍未从`movix.app`公开。

Batch D2b2c1b1新增20个Command Router测试函数、44个New/Open收集用例，覆盖target/path、clean/no-document wrong dirty phase、dirty缺失/陈旧revision、B owner的Discard request、canonical Save、LEGACY/RECOVERED Save As、无token REINVOKE、真实terminal与storage failure、真实及直接返回OPENING的DOCUMENT_SWITCH pending、token record不可变性/UUID hex/唯一性/CommandId-session-operation-purpose绑定、同operation单live token、Router生命周期不复用，以及未知异常、返回违约和post-projection失败。内部checkpoint从New/Open/Close/Exit四条缩为Close/Exit两条，故定向净增42至554 passed；DocumentSession与command-state回归仍分别为212和77 passed，全量1611 passed、0 skipped，全部退出码为0。公共导出仍为82项，`continue_pending()`仍不存在。

Batch D2b2c1b2新增15个Command Router测试函数、29个收集用例，覆盖准确方法签名与私有边界、Snapshot A stale/结构/token precedence、document revision非stale、OPENING disabled不作continuation授权、unknown/consumed/cross-command/purpose/session/operation/terminal拒绝、真实New/Open无重复publication/load、fresh Snapshot C、连续child失败只重试剩余步骤、同token retry、完整DocumentSessionError映射、READY消费、used-token保留、未知异常、owner返回违约与post-projection失败及精确resolve次数。Command Router定向583 passed，DocumentSession与command-state回归分别为212和77 passed；全量1640 passed、0 skipped，全部退出码为0。**在该历史检查点**，公共导出仍为82项且唯一，`CommandRouter`仍仅在owner module。

Batch D2b2d2a净增46个Command Router收集用例，覆盖Exit普通dispatch、fresh job/dirty precedence、Save/Save As、WAIT/CANCEL非阻塞、CLOSED effect、CLOSING token、错误/协议边界与purpose隔离。Batch D2b2d2b再净增18个收集用例，覆盖Exit continuation的一次Snapshot A、stale/structure/correlation gate、WAIT/CANCEL无重复cancel或wait、同token child retry、完整错误字段、CLOSED effect/消费和协议失败不提前消费。Command Router定向693 passed，DocumentSession + CommandState组合289 passed，全量1750 passed、0 skipped，真实退出码均为0。**在 D2b2d2b 历史检查点**，公共导出仍为82项且唯一，`CommandRouter`仍仅在owner module；D2b2d3 随后将其一次性公开为当前105项唯一入口。Router内部`NotImplementedError` checkpoint为0。

Batch C1新增19项DocumentSession契约测试，覆盖NO_DOCUMENT/type/identity拒绝、clean CANONICAL/LEGACY Close、真实snapshot接受与invalid/dirty gate、Discard无I/O、Save/Save As两步续接、Cancel不调用app、CLOSING中间态与全部重入拒绝、commit引用释放、revision/last_error、旧editing stale隔离及Close后新session。全量基线更新为897 passed、0 skipped；已知Windows pytest临时目录清理`PermissionError`仍只在成功总结后的atexit输出，pytest退出码保持0。

Batch C2a及partial-close返修新增19项测试，覆盖Protocol公开导出、READY/session-bound attach、empty/stale/duplicate原子拒绝、active export前置gate、clean/Discard严格顺序、dirty未授权不调用child、export/preview分别失败与只续接剩余步骤、初始gate后export转active、CLOSING mutation gate、child强引用清理、新session隔离、stale continuation、`ExportCoordinator.has_active_job`各状态，以及真实`AVPreviewCoordinator.close()`成功集成、audio decoder失败时DocumentSession保持CLOSING、video decoder/audio device失败后的剩余步骤续接、partial close transport封锁和最终幂等。当前全量基线为916 passed、0 skipped；PySide6、PyAV、Qt与真实编码相关测试实际执行，pytest退出码为0。

Batch C2b新增20项测试，覆盖公开不可变Exit DTO/enum、`NO_DOCUMENT -> CLOSED`精确revision、clean/dirty/Discard/Save两步Exit、active export确认前原子拒绝、WAIT/CANCEL非阻塞continuation、cancel一次性与失败重试、terminal前资源保留、export/preview partial close、stale action、初始gate后active竞态、Close/Exit目的地隔离、`CLOSED`全部intent原子拒绝、旧editing stale，以及使用Event gate和有限timeout的真实`ExportCoordinator`取消/terminal/continuation集成。最终全量基线见`PROJECT_CONTEXT.md`；C2a真实`AVPreviewCoordinator` partial-close回归继续保留。

Batch C2c1新增32项测试，覆盖从`movix.app`导出的`DocumentSession.continue_document_switch()`、NO_DOCUMENT既有回归、READY下New/Open初始active export原子拒绝、查询异常/非bool、未refresh snapshot与dirty gate、Discard后candidate失败、active target路径拒绝、publication/receipt与Open parse/schema/main Timeline/preparation失败、candidate后二次export竞态与查询失败、非阻塞continuation、export/preview retry、New文件保留且publication一次、Open不重新load、Close/Exit/Switch purpose隔离、stale pending/session/operation、旧editing stale、旧child引用释放和新空history。C2c1只使用确定性fake；真实`ExportCoordinator` Event gate与真实`AVPreviewCoordinator` partial-close switch回归留待C2c2。最终全量基线见`PROJECT_CONTEXT.md`。

Batch C2c2新增9项测试：真实`ExportCoordinator`对New/Open分别覆盖初始active gate和candidate完成后的active竞态，断言app不调用cancel/`wait_for_terminal()`且terminal前不close；测试线程用2秒有限timeout释放、等待并关闭coordinator，最终状态为CLOSED、worker引用和`movix-export`线程回到基线。真实`AVPreviewCoordinator`覆盖audio decoder失败与audio device失败，证明worker cancellation、已成功decoder/device步骤不重复，全部资源关闭后才激活且New target保留、publication一次。已附加child的New receipt测试覆盖operation/hash/replace/target四类mismatch，并与正常publication未提交的failure明确区分。全量基线为977 passed、0 skipped；最终环境中的PySide6、PyAV、Qt与真实编码相关测试均实际执行。

Batch D1b新增77项纯Python契约测试，覆盖10个公共导入与82项唯一`__all__`、28个CommandId和25个reason、不可变DTO校验、28条规范Snapshot、22项可见能力冻结、完整DocumentStatus矩阵与reason precedence、Core selection/link/Split复核、preview/export最小observation、独立单调command revision及projection输入不变。定向测试为77 passed；DocumentSession回归为209 passed；全量基线为1054 passed、0 skipped，三者退出码均为0。全量环境中的PySide6、PyAV、Qt与真实编码相关测试均实际执行；已知Windows pytest临时目录清理`PermissionError`仍只在成功摘要后的atexit输出。

Batch D2b1a新增134项Command Router owner-module foundation DTO、enum、Protocol与构造期validation测试；Batch D2b1b新增18个测试函数、231个收集用例，覆盖28条固定classification、dispatch与continuation gate顺序、全部合法/非法cancel映射、hidden/disabled/payload precedence、七类closed payload route、New Project名称规范化、A/B重复调用、Snapshot identity、私有API边界与无owner/context/export调用。Batch D2b2a新增20个测试函数、30个收集用例，覆盖构造/provider shape、逐次fresh resolve、唯一coordinator、interaction/selection/preview/export revision、Document revision、operation partial owner、全部owner identity错配、export observation/path contract、projection失败不推进revision及无mutation。Command Router定向395 passed，command-state回归77 passed，DocumentSession回归209 passed；最终全量基线为1449 passed、0 skipped，全部退出码均为0。全量环境中的PySide6、PyAV、Qt与真实编码相关测试均实际执行。

Batch D2b2b1新增16个测试函数、30个收集用例，覆盖`dispatch()`类型检查、Snapshot A/B gate与resolve次数、stale/continuation/cancel/state/payload顺序、document revision非stale、B context/snapshot、五条纯shell effect准确字段、owner零mutation及尚未授权route内部保护。Command Router定向425 passed，command-state回归77 passed，DocumentSession回归209 passed；最终全量基线为1479 passed、0 skipped，全部退出码均为0。

Batch D2b2b2a新增14个测试函数、28个收集用例，覆盖Undo/Redo只用B coordinator、四条真实editing handler、fresh selection/Core link/Split严格区间、selected member intent、owner缺失与preflight两次resolve、Core/Editing返回和抛出错误映射、Core details稳定JSON、未知异常、返回类型违约，以及成功/结构化失败后的第三次resolve与Snapshot C。Command Router定向453 passed；最终回归与全量基线见`PROJECT_CONTEXT.md`。

Batch D2b2b2b新增11个测试函数、21个收集用例，覆盖toggle只用B owner与B `requested_playing`、真实ENDED从0重启、begin/retry、非ERROR retry gate、owner缺失、`AVPreviewState`返回契约、`PlaybackError`字段保真、未知异常、post-handler projection失败及精确resolve次数。Command Router定向474 passed，AVPreviewCoordinator回归28 passed，command-state回归77 passed，DocumentSession回归209 passed，TimelineEditCoordinator回归23 passed；最终全量基线为1528 passed、0 skipped，全部退出码均为0。

Batch D2b2b3新增14个测试函数、22个收集用例，覆盖四条真实export route、A/B/C port freshness、Start dialog/cancel、target/replace唯一参数、Cancel/Retry无参数、`PENDING/EXPORT_JOB`无token、Snapshot C、export owner error字段保真、返回值违约、未知异常、post-handler projection失败、owner缺失、state/stale gate及Open Output的B绝对路径。Command Router定向496 passed，command-state回归77 passed，DocumentSession回归209 passed，export composition回归3 passed，export包回归104 passed；最终全量基线为1550 passed、0 skipped，全部退出码均为0。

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

1. Batch D2b2c0a契约锁定、D2b2c0b四入口storage异常出口、D2b2c1a Save/Save As、D2b2c1b New/Open与DOCUMENT_SWITCH、D2b2d1 Close/CLOSE_PROJECT、D2b2d2a Exit普通dispatch、D2b2d2b EXIT_APPLICATION continuation及D2b2d3最终审计/公共提交均已完成。E2a/E2b1/E2b2a/E2b2b、E2b2c1、E2b2c2、E2b2d1、E2b2d2b与E2b2d2c3d1的私有观察、QAction投影、单次dispatch、typed dialog/reinvoke、native typed dialog、Router token continuation、shell effect driver/port和Menu/Toolbar Command Surface foundation检查点也已完成；后续不得未经授权进入产品composition接线、真实窗口dialog人工验收、完整result driver其余分支、native shell effect实际执行、disabled shortcut反馈、`QMainWindow.closeEvent`与recovery；
2. 实现需要Qt直接读写Project JSON、设置dirty boolean或计算frame/source/PTS/sample/encoding；
3. Save或Save As无法做到verified sibling temp +明确atomic publication，或失败会推进baseline/覆盖旧文件；
4. history cursor被当作完整dirty truth；
5. stale result/command能跨session改变状态；
6. child worker不能协作close却被UI报告已关闭；
7. 需要新增依赖、修改Project schema、引入installer/正式provider或提前开始v0.12.3/v0.12.4。

## 16. 目标后继与迁移关系（AUTH-PS-D1-001）

本节只记录目标后继关系，不重解释或修改本文当前运行事实。当前代码仍由一个公开`DocumentSession`拥有单active v0.2 Project、`ProjectSnapshot` baseline、storage入口和application terminal；当前测试继续以本文为准，直到独立授权的NPE-CUT一次性切换完成。

目标边界由[Workspace Lifecycle / Command Delegation §12.5](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#125-projectsession-lifecycle边界auth-ps-d1-001)拥有：Workspace管理多标签/current/path registry/reservation/New/Open/Close/Exit，每标签`movix.app.project_session.ProjectSession`唯一拥有完整目标Project、Project-wide history、Core v0.3 semantic snapshot/baseline/dirty、path/source和project/session revision。Workspace只能通过`get_project_session(*, tab_id, session_id)`取得exact owner；没有无参current getter、重定向、service locator或fallback。ProjectSession没有公开constructor，只能由Workspace operation调用owner-internal staged factory装配。

当前到目标的逐项结论如下；完整storage DTO迁移表、签名、状态与revision矩阵以该§12.5为准：

| 当前Document lifecycle能力 | 目标后继 | 删除/保留政策 |
| --- | --- | --- |
| `DocumentSession`单active owner | `Workspace + per-tab ProjectSession` | NPE-CUT直接替代后删除；不建设产品可达compatibility facade |
| `DocumentState/DocumentStatus` | `WorkspaceState/ProjectTabState + ProjectSessionState/Observation` | application与per-tab状态分开后删除旧混合DTO/enum |
| `DocumentSourceKind` | ProjectSession per-tab source kind | 保留名称和值，迁移owner |
| `DocumentError*` / `DocumentSessionError*` | ProjectSession、ProjectStorage、Workspace operation、command rejection与invariant分层 | 字段和storage code证据保留；旧generic/混合类型cutover删除 |
| current-only New/Open/Close/Exit requests | exact Workspace requests与Workspace-owned lifecycle result/continuation | New一次提供显式project/Sequence/Timeline名称与完整ProgramSettings；legacy Open经typed migration decision；continuation不携全局Workspace revision，只绑定exact operation/decision及相关owner；Close等待用户决定的PENDING携带exact decision/continuation，等待child terminal的PENDING不携带二者并只由exact operation/terminal继续；不依赖workspace_commands |
| `current_project()` / `timeline_edit_session()` | exact ProjectSession observation与stable `editing` façade | 调用方在NPE-P1准备，NPE-CUT删除旧accessor；不提供current fallback |
| app `ProjectSnapshot/create_project_snapshot()` | Core唯一v0.3 `ProjectSemanticSnapshot` | 当前v0.2产品行为保留至cutover；NPE-CUT删除，不做代理或第二算法 |
| storage load/publish candidate | target Project/Core snapshot + 显式`ProjectMigrationResult` + prepared publication plan/outcome/actual receipt | legacy不得从main/数组第一项/Timeline rate猜目标；只有prepublication拒绝或NOT_PUBLISHED保证target不变 |

Save目标语义不变的部分是verified publication、失败原子性与成功后clean；改变的是owner和完整内容范围。目标Save不是history transaction，不推进`project_revision`，只替换同一ProjectSession published state中的baseline/path/source/session projection；该state replacement必须让Save前prepared edit stale。所有source kind在clean时普通Save均为无I/O `NO_OP`且不生成operation ID。Save As由Workspace主持registry与ProjectSession path的单次prepared组合commit，两个owner不得分别提交path真相。

目标publication把prepublication plan correlation、external publication和actual receipt分开：取消/stale/plan mismatch或明确`NOT_PUBLISHED`只在可靠target改变前作为普通失败并保证文件不变；`PUBLISHED`后的actual receipt/identity/composition矛盾和`OUTCOME_UNKNOWN`进入Workspace invariant/quarantine，不能伪装成普通`RECEIPT_MISMATCH`、自动重试或声称文件已回滚。ProjectSession详细error变化必推进`session_revision`；只有tab-owned status/path/source/dirty/operation/attention投影实际改变时才推进`tab_revision`，child详细error本身不构成无条件tab推进理由。

`REVIEW-PS-D1-001`与`REVIEW-PS-D1-002`均为返修过程中的**Changes Required**裁决；完成全部返修后，`AUTH-PS-D1-001`已由`REVIEW-PS-D1-003`接受。该接受只完成设计，不授权PS-I1、NPE-P1、NPE-CUT，不改变本文公共API、v0.2 writer或现有测试。

## 17. 当前结论

DocumentSession、完整dirty、原子保存、工程切换、command-state、identity/stale、模块边界和验收场景已经收敛并通过对应批次设计锁定；Command Router计划API与行为由独立[Command Routing v0.1](COMMAND_ROUTING_V0_1.md)契约拥有。新工程固定30/1已经确认为产品政策；v0.12.3 Add to Timeline必须按第11.4节显式复用既有Core conform契约。

设计评审门槛已经满足。DocumentSession本体至C2c、D1 command-state及D2全部完成范围保持。D2b2d3已完成最终Router审计与一次性公共提交；Save/Save As成功后仍由调用方以最新identity重新调用Exit，dialog Cancel仍不调用app。D2b2d、完整D2b2c、D2b2和D2可标记完成；既有Qt command foundation、私有Menu/Toolbar Command Surface与最小Canvas / Export composition契约设计保持，E2b2d2c3e2a/e2b已完成纯Python private Canvas session、private adapter及runtime export binding。产品composition接线、真实窗口native dialog人工验收、完整result driver其余分支、native shell effect实际执行、disabled shortcut反馈、`QMainWindow.closeEvent`、ExportPanel产品迁移、完整DocumentSession及其余v0.12.2行为仍须后续明确授权和实施；E、v0.12.2和v0.12均未完成，尚未进入或完成v0.12.3。
