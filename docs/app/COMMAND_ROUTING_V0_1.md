# Movix Command Routing v0.1 契约

> **历史/被替代边界：** 本文保留旧单 Router、单 active document 路线的设计与迁移证据。当前 Workspace Router、per-tab delegation、origin-bound continuation 及其 owner/error result authority 由已接受的 [Workspace Lifecycle / Command Delegation v0.1](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 承接；本文的旧 `CommandOwnerError` owner 闭集、错误映射和 result carrier 不再是当前运行或实施 oracle。

> **REPAIR-DESIGN-WORKSPACE-PROJECT-FORMAT-COMMAND-ERROR-005E2D = Accepted：** Accepted 设计固定 `ProjectFormatError` 经 Workspace Command Router 结果投影时唯一使用 `owner="project_format"`，保留原始 `project_format_*` code 和既有安全用户文案；不得沿用本文旧 `core`/`document` 映射，也不得改映射为 `project_storage`。v0.1–v0.3、future schema 与 malformed Project 只做 typed 拒绝，不创建标签/session/reservation，不进入 fatal bridge。

> **REPAIR-WORKSPACE-PROJECT-FORMAT-COMMAND-ERROR-005E2 = VERIFIED：** 已修复 `CommandOwnerError` 的八项闭集，现有 Project Format lifecycle mapping 可构造 `OWNER_ERROR`，并逐值保留七个 `project_format_*` code 与既有安全文案；详细决定、矩阵和实现记录见 [Workspace Lifecycle / Command Delegation v0.1](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) §27。集成未完成，不得合并或发布。

> **REPAIR-WORKSPACE-PROJECT-FORMAT-UI-PATH-PRIVACY-005E2I = VERIFIED：** Qt Product Shell 仅对 typed `owner="project_format"` 移除 `affected_path` 前缀，其他 owner 的路径上下文保持不变；七个 code 的 UI 安全文案、完整路径和 raw 异常内容回归已通过。完整 Project Format GUI 隐私 smoke与 isolated Debug `reference_error` / `model_invalid` 检查仍为 **DEFERRED**。集成未完成，不得合并或发布。

> **导出目标确认迁移（当前）：** `ExportStartCommandPayload` 已不再携带 `target/replace_existing`。确认时由 `movix.export` factory 捕获 `movix.core.LocalFileObservation`，沿唯一 Workspace Router continuation/runtime 路径进入 immutable request；已有目标 overwrite 在当前所有平台 fail-closed（`export_atomic_publish_unsupported`）。当前字段与行为由 [Workspace Lifecycle / Command Delegation v0.1](WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 及 [Export Coordination v0.1](../export/EXPORT_COORDINATION_V0_1.md) 拥有；本文下方旧 `target/replace_existing` 字段、示例和 route 描述只是历史证据，不是当前实施 oracle。

## 1. 文档状态、范围与真实来源

- 契约版本：`movix.command_routing.v0.1`。
- 当前状态：D2b2d3已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称。E1b、E2a至E2b2d2c2b既有私有foundation已完成；E2b2d2c3a保留Product Shell契约设计，E2b2d2c3b已实现私有Product Shell、Welcome/Editor页面seam、Media/Export窄owner和QMainWindow一次性controller bind foundation；E2b2d2c3c1已完成私有semantic theme契约设计，E2b2d2c3c2已完成私有owner、token application与rollback实现，E2b2d2c3d1已实现私有Menu/Toolbar Command Surface。E2b2d2c3e1已完成最小 Canvas / Export composition边界契约设计，E2b2d2c3e2a已实现纯Python private Canvas session foundation，E2b2d2c3e2b已实现private `CommandExportPort` adapter与runtime export binding，E2b2d2c3e2c1已锁定Product Canvas / ExportPanel action adapter运行时契约，E2b2d2c3e2c2已实现private product observation、exclusive/reversible Panel seam与被动`_QtProductExportPanelAdapter`。该adapter仍未进入产品composition，唯一50 ms observation pump仍未实现，产品路径也未实例化legacy `QtExportController`。当前全量自动测试为2196 passed、0 skipped；`movix.ui.qt.__all__`为20项唯一名称；当前没有真实product composition或正式产品入口，不创建或要求运行临时人工harness，人工产品验收延期至首次真实产品入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险，E、v0.12.2与v0.12仍未完成。
- 计划owner module：`src/movix/app/command_router.py`。
- 当前公共入口为105项唯一`movix.app`名称；第2节锁定的23个Command Router名称已经在D2b2d3一次性加入API地图与`movix.app.__all__`，其他private kernel仍不得登记。
- D2b1至D2b2d1完成foundation、fresh A/B/C runtime、既有route与DOCUMENT_SWITCH/CLOSE_PROJECT continuation；D2b2d2a增加`application.exit`普通dispatch与EXIT_APPLICATION token安装，D2b2d2b完成Exit continuation，D2b2d3完成最终审计与公共提交。三类continuation继续复用唯一私有record/registry/used-token集合及既有gate/correlation helper；child pending复用原token，只有READY/NO_DOCUMENT/CLOSED合法terminal消费live record，所有协议失败均不提前消费。本文可以据此声明D2b2d、完整D2b2c、D2b2与D2完成，但不能声称完整`DocumentSession`、Qt产品壳、shell effect实际执行或v0.12.2已经完成。

本文拥有Command Router的计划公开API、DTO/closed payload/result不变量、router生命周期与fresh gate、错误/pending语义、28条route、dialog/dirty/cancel、purpose-bound continuation、truth owner边界、测试矩阵及D2b1/D2b2/E拆分。DocumentSession生命周期与D1 command-state仍由[Document Lifecycle v0.1](DOCUMENT_LIFECYCLE_V0_1.md)拥有；当前公共导入面只以[Movix App Python API v0.1地图](APP_PYTHON_API_V0_1.md)和代码`movix.app.__all__`为准；阶段状态与下一步只以[PROJECT_CONTEXT](../PROJECT_CONTEXT.md)为准。

真实来源分工固定为：

| 问题 | 真实来源 |
| --- | --- |
| D2计划公开行为、数据结构与不变量 | 本Contract |
| DocumentSession与D1 command-state行为 | `DOCUMENT_LIFECYCLE_V0_1.md`及已有契约测试 |
| 当前实际公共导入面 | `movix.app.__all__`与`APP_PYTHON_API_V0_1.md` |
| D2b1 internal foundation当前运行行为 | `src/movix/app/command_router.py`已有私有foundation代码与`tests/app/test_command_router.py`契约测试 |
| D2b2a snapshot runtime当前运行行为 | `src/movix/app/command_router.py`已有owner-module-only `CommandRouter`构造、fresh resolve/identity/observation/project与`snapshot()`代码，以及`tests/app/test_command_router.py`契约测试 |
| D2b2b1 dispatch gate/纯shell effects当前运行行为 | 同一owner module已有`dispatch()`两次fresh gate及五条纯shell effect route；合法cancel和其他early rejection只执行A gate，成功effect携带B；尚未授权的visible route以内部检查点阻止owner调用 |
| D2b2b2a editing当前运行行为 | 同一owner module已有四条真实editing route、projection B owner/selection/Core link/preview time preflight、`TimelineEditResult`与Core/Editing错误映射，以及成功和结构化失败后的Snapshot C |
| D2b2b2b preview当前运行行为 | 同一owner module已有三条真实preview route、projection B owner/`requested_playing`、`AVPreviewState`返回契约、`PlaybackError`映射，以及成功和结构化ERROR后的Snapshot C；D2b2b2整体完成 |
| D2b2b3 export当前运行行为 | 同一owner module已有四条真实export route、projection B port/observation、Start dialog、三条mutation的`PENDING/EXPORT_JOB`或export owner error及Snapshot C、Open Output的B绝对路径effect；D2b2b整体完成 |
| D2b2c至D2b2d完整router当前运行行为 | D2b2d3已完成最终审计与公共提交；28条route、三类document continuation及105项公共入口已有契约测试 |
| 当前阶段状态和下一步 | `docs/PROJECT_CONTEXT.md` |

D2保持纯Python，不导入Qt、PySide6或PyAV，也不让`movix.export`反向依赖`movix.app`。D2b2d3完成后，foundation、snapshot runtime、全部shell/editing/preview/export/document routes、三类purpose的token安装与continuation生命周期均有最终行为；Router内部不再有`NotImplementedError` checkpoint。当前`movix.app.__all__`为105项唯一名称，23项Router API已一次性公开；后续E阶段仍须遵守这些已锁定语义。

## 2. D2计划公开API与准确签名

Batch D2的owner module固定为`src/movix/app/command_router.py`。D2b2完整router、真实owner route和post-handler projection全部完成后，D2b2d3已一次性公开且只公开以下23个名称；此前D2b1在owner module中建立22个foundation名称、D2b2a建立snapshot runtime、D2b2b1增加受限`dispatch()`的历史不改变。当前总数为`82 + 23 = 105`个唯一名称。

```python
class CommandResultStatus(str, Enum):
    EXECUTED = "executed"
    REJECTED = "rejected"
    COMMAND_STATE_STALE = "command_state_stale"
    DIALOG_REQUIRED = "dialog_required"
    EFFECT_REQUIRED = "effect_required"
    DIALOG_CANCELLED = "dialog_cancelled"
    PENDING = "pending"
    OWNER_ERROR = "owner_error"

class CommandDialogKind(str, Enum):
    NEW_PROJECT_TARGET = "new_project_target"
    OPEN_PROJECT_PATH = "open_project_path"
    SAVE_AS_TARGET = "save_as_target"
    DOCUMENT_DIRTY = "document_dirty"
    EXIT_EXPORT = "exit_export"
    EXPORT_TARGET = "export_target"

class CommandShellEffectKind(str, Enum):
    SET_MEDIA_PANEL_VISIBLE = "set_media_panel_visible"
    SET_EXPORT_PANEL_VISIBLE = "set_export_panel_visible"
    ACTIVATE_LIGHT_THEME = "activate_light_theme"
    ACTIVATE_DARK_THEME = "activate_dark_theme"
    SHOW_ABOUT = "show_about"
    OPEN_OUTPUT = "open_output"
    CLOSE_APPLICATION = "close_application"

class DocumentDirtyAction(str, Enum):
    SAVE = "save"
    DISCARD = "discard"

class CommandContinuationKind(str, Enum):
    REINVOKE_COMMAND = "reinvoke_command"
    DOCUMENT_SWITCH = "document_switch"
    CLOSE_PROJECT = "close_project"
    EXIT_APPLICATION = "exit_application"
    EXPORT_JOB = "export_job"

@dataclass(frozen=True, slots=True)
class NewProjectCommandPayload:
    target: Path
    replace_existing: bool
    dirty_action: DocumentDirtyAction | None = None
    dirty_project_revision: int | None = None

@dataclass(frozen=True, slots=True)
class OpenProjectCommandPayload:
    path: Path
    dirty_action: DocumentDirtyAction | None = None
    dirty_project_revision: int | None = None

@dataclass(frozen=True, slots=True)
class SaveAsCommandPayload:
    target: Path
    replace_existing: bool
    source_project_revision: int

@dataclass(frozen=True, slots=True)
class CloseProjectCommandPayload:
    dirty_action: DocumentDirtyAction
    dirty_project_revision: int

@dataclass(frozen=True, slots=True)
class ExitApplicationCommandPayload:
    dirty_action: DocumentDirtyAction | None = None
    dirty_project_revision: int | None = None
    active_export_action: ExitExportAction | None = None
    active_export_job_id: str | None = None

@dataclass(frozen=True, slots=True)
class ExportStartCommandPayload:
    target: Path
    replace_existing: bool

@dataclass(frozen=True, slots=True)
class CommandDialogCancelledPayload:
    dialog_kind: CommandDialogKind

CommandPayload: TypeAlias = (
    NewProjectCommandPayload
    | OpenProjectCommandPayload
    | SaveAsCommandPayload
    | CloseProjectCommandPayload
    | ExitApplicationCommandPayload
    | ExportStartCommandPayload
    | CommandDialogCancelledPayload
    | None
)

@dataclass(frozen=True, slots=True)
class CommandInvocation:
    command_id: CommandId
    session_id: str | None
    document_revision: int
    command_revision: int
    payload: CommandPayload = None
    continuation_id: str | None = None

@dataclass(frozen=True, slots=True)
class CommandOwnerError:
    owner: str
    code: str
    message: str
    phase: str | None = None
    details: tuple[tuple[str, str], ...] = ()

@dataclass(frozen=True, slots=True)
class CommandDialogRequest:
    dialog_kind: CommandDialogKind
    command_id: CommandId
    suggested_path: Path | None = None
    document_project_revision: int | None = None
    export_job_id: str | None = None

@dataclass(frozen=True, slots=True)
class CommandShellEffect:
    kind: CommandShellEffectKind
    target_visible: bool | None = None
    output_path: Path | None = None

@dataclass(frozen=True, slots=True)
class CommandContinuation:
    kind: CommandContinuationKind
    command_id: CommandId
    session_id: str | None
    continuation_id: str | None = None

@dataclass(frozen=True, slots=True)
class CommandResult:
    status: CommandResultStatus
    command_id: CommandId
    snapshot: CommandStateSnapshot
    error: CommandOwnerError | None = None
    dialog: CommandDialogRequest | None = None
    effect: CommandShellEffect | None = None
    continuation: CommandContinuation | None = None

class CommandExportPort(Protocol):
    @property
    def session_id(self) -> str: ...

    @property
    def project_id(self) -> str: ...

    @property
    def timeline_id(self) -> str: ...

    def observe(self) -> ExportCommandObservation: ...

    def start(
        self,
        *,
        target: Path,
        replace_existing: bool,
    ) -> CommandOwnerError | None: ...

    def cancel(self) -> CommandOwnerError | None: ...

    def retry(self) -> CommandOwnerError | None: ...

@dataclass(frozen=True, slots=True)
class CommandRouteContext:
    document_session: DocumentSession
    timeline_editing: TimelineEditCoordinator | None
    preview: AVPreviewCoordinator | None
    export: CommandExportPort | None
    interaction: CommandInteractionContext

class CommandRouterContextProvider(Protocol):
    def resolve(self) -> CommandRouteContext: ...

class CommandRouter:
    def __init__(
        self,
        *,
        command_state: CommandStateCoordinator,
        context_provider: CommandRouterContextProvider,
    ) -> None: ...

    def snapshot(self) -> CommandStateSnapshot: ...

    def dispatch(self, invocation: CommandInvocation) -> CommandResult: ...

    def continue_pending(
        self,
        invocation: CommandInvocation,
    ) -> CommandResult: ...
```

计划加入`movix.app.__all__`的准确名称为：`CommandResultStatus`、`CommandDialogKind`、`CommandShellEffectKind`、`DocumentDirtyAction`、`CommandContinuationKind`、`NewProjectCommandPayload`、`OpenProjectCommandPayload`、`SaveAsCommandPayload`、`CloseProjectCommandPayload`、`ExitApplicationCommandPayload`、`ExportStartCommandPayload`、`CommandDialogCancelledPayload`、`CommandPayload`、`CommandInvocation`、`CommandOwnerError`、`CommandDialogRequest`、`CommandShellEffect`、`CommandContinuation`、`CommandExportPort`、`CommandRouteContext`、`CommandRouterContextProvider`、`CommandRouter`和`CommandResult`。不额外公开route enum、handler表、clip/link target、export adapter、dialog状态、continuation record、error mapper或payload helper。

## 3. DTO、closed payload与result不变量

所有上节dataclass均使用`frozen=True, slots=True`。共同校验固定为：bool字段拒绝整数；revision是非bool的非负整数；非空identity/code/owner必须是去除空白后仍非空的字符串；`Path`字段在构造时转换为`Path`并要求绝对路径；`details`只接受字符串pair并按key/value规范排序。`CommandOwnerError.owner`在本历史路线中只记录旧的`router/document/core/editing/preview/export`六值；该闭集已被当前 Workspace Contract §27 的 `workspace/project_session/project_format/project_storage/editing/preview/export/shell_effect` 闭集 supersede，不得据此实施当前 Router。`message`只用于诊断/呈现，行为不能解析它。

payload的附加不变量固定为：

- `NewProjectCommandPayload.target`必须以不区分大小写的`.movix`结尾；router对规范target的basename只去除最终一个大小写不敏感的`.movix`后缀，并把剩余非空文件名作为`NewProjectRequest.project_name`。例如`My Edit.movix`派生为`My Edit`；basename仅为`.movix`或去除后为空时返回`router/command_payload_invalid`。Qt没有独立Project Name字段，也不得提交或覆盖`Project.name`；`OpenProjectCommandPayload.path`只表达用户选择的source；
- `DocumentDirtyAction`只包含`SAVE`和`DISCARD`。New/Open的`dirty_action`与`dirty_project_revision`必须同时为None或同时非None；fresh active document不存在或clean时，New/Open携带dirty pair、Close携带`CloseProjectCommandPayload`、Exit携带dirty pair都属于wrong payload；fresh dirty时缺少decision请求`DOCUMENT_DIRTY`，revision不匹配也重新请求该dialog，不能执行旧决定；
- `SaveAsCommandPayload.source_project_revision`必须来自对应`SAVE_AS_TARGET` request；不匹配时重新请求Save As，不能把旧目标授权用于新Project语义；实际`.movix`扩展名规范化仍由`SaveAsProjectRequest`/`DocumentSession`拥有；
- `CloseProjectCommandPayload`只表示一次fresh dirty choice；`ExitApplicationCommandPayload`的dirty pair与export action/job pair分别必须同时存在或同时缺失。dirty `SAVE`成功只返回`REINVOKE_COMMAND`，只有`DISCARD`会向DocumentSession传`discard_dirty=True`。`active_export_job_id`只用于确认用户选择针对哪一个fresh job，不进入stale identity；job已terminal时旧WAIT/CANCEL choice可按现有DocumentSession契约安全接受，job换成另一identity时必须重新请求；
- `ExportStartCommandPayload.target`必须以`.mp4`结尾；它只携带用户选择的target和明确replace intent，绝不携带preset、Project、ExportPlan、codec或Qt对象；
- `CommandDialogCancelledPayload`是所有dialog用户取消的唯一表示，适用于`DOCUMENT_DIRTY`、`EXIT_EXPORT`、target/path和overwrite确认，但只接受该CommandId允许请求的dialog kind；它表达用户取消，不是owner failure。不存在`DocumentDirtyAction.CANCEL`或其他等价cancel路径；`ExitExportAction.CANCEL`表示用户确认请求取消fresh active export job，不表示关闭/取消dialog。

`CommandInvocation`携带的是调用方观察过的identity，不是授权。构造时只验证closed union、字段类型、revision，并以`continuation_id is None`或非空opaque string作为普通dispatch/continuation互斥的唯一基础标志；不另设mode，也不验证CommandId对应的payload shape、dialog kind或phase。为使错误入口返回稳定结构化结果，构造器不因closed-union payload与token同时存在而提前失败：`dispatch()`收到非None `continuation_id`固定返回`router/command_continuation_invalid`；`continue_pending()`要求非空`continuation_id`且`payload is None`，缺少token返回`router/command_continuation_invalid`，携带任一payload返回`router/command_payload_invalid`。`document_revision`始终保留供关联与诊断，但stale比较只使用`session_id + command_revision`。

`CommandDialogRequest`的字段组合固定为：target/path dialog只允许可选`suggested_path`；`SAVE_AS_TARGET`还必须携带`document_project_revision`；`DOCUMENT_DIRTY`只携带`document_project_revision`；`EXIT_EXPORT`只携带`export_job_id`；其他字段必须为None。kind与CommandId的允许映射也在DTO构造时固定：New target只对应`document.new`，Open path只对应`document.open`，Save As对应`document.save/document.save_as/document.new/document.open/document.close/application.exit`，dirty对应`document.new/document.open/document.close/application.exit`，Exit Export只对应`application.exit`，Export target只对应`export.start`。`CommandShellEffect`中两个Panel effect必须且只携带`target_visible`，`OPEN_OUTPUT`必须且只携带绝对`output_path`，其余effect没有附加值。

`CommandContinuation`的kind/CommandId/token组合固定为：`DOCUMENT_SWITCH`只对应New/Open，`CLOSE_PROJECT`只对应Close，`EXIT_APPLICATION`只对应Exit，三者要求非空`continuation_id`；`REINVOKE_COMMAND`只对应New/Open/Close/Exit，`EXPORT_JOB`只对应Start/Cancel/Retry，后二者要求`continuation_id=None`。`session_id`逐次复制创建结果时Snapshot的session identity。`CommandResult.command_id`必须与dialog/effect/continuation所属命令一致。

`CommandResult`每次都携带对应gate或执行阶段的最新`CommandStateSnapshot`：dialog/effect使用Snapshot B，合法dialog cancel的一次gate例外使用Snapshot A，handler成功、owner error或pending使用post-handler Snapshot。字段组合固定为：

| status | 允许的附加字段 |
| --- | --- |
| `EXECUTED` | 全部None |
| `REJECTED` / `COMMAND_STATE_STALE` / `OWNER_ERROR` | 只携带`error` |
| `DIALOG_REQUIRED` | 只携带`dialog` |
| `EFFECT_REQUIRED` | 只携带`effect` |
| `DIALOG_CANCELLED` | 全部None |
| `PENDING` | 必须携带`continuation`，可同时携带解释child pending失败的`error` |

router不把`DocumentState`、`TimelineEditResult`、`AVPreviewState`、具体export state/receipt/request或Qt返回对象塞进`CommandResult`。这些owner DTO只供router内部判断；调用方在结果后从各自公开projection刷新UI。`DIALOG_REQUIRED`与`EFFECT_REQUIRED`携带第二次gate的Snapshot B，其中effect仍是实际执行前的latest Snapshot；合法`CommandDialogCancelledPayload`只携带Snapshot A。E2b2d2b私有shell driver绝不把这个执行前B伪装成完成后的状态；每次实际effect尝试（成功或明确的expected failure）后都通过既有bridge重新取得fresh snapshot、投影QAction registry，并以私有completion向未来feedback层通知。

## 4. Router生命周期、fresh context与stale gate

一个应用生命周期创建一个长期`CommandRouter`和一个长期`CommandStateCoordinator`；router constructor必须接收该唯一coordinator，不能自行创建或在New/Open后重建它。router只长期保存`command_state`、`context_provider`和最小opaque continuation correlation，不保存某次`CommandRouteContext`、Project、editing、preview或export对象。

`CommandRouterContextProvider.resolve()`每次返回一个新的不可变组合视图。`CommandRouteContext`构造时严格检查`DocumentSession`、`TimelineEditCoordinator | None`、`AVPreviewCoordinator | None`、`CommandInteractionContext`类型，并以`CommandExportPort`的准确property/method形状做窄duck validation；provider本身必须提供可调用的无参数`resolve()`：

1. `document_session`是应用生命周期内同一个`DocumentSession`；router逐次读取其`state/current_project/timeline_edit_session`；
2. `timeline_editing`是当前session的`TimelineEditCoordinator`；DocumentStatus为READY且存在active document时它必须存在，并共享同一个Project、Timeline和DocumentSession唯一`TimelineEditSession`。OPENING/SAVING/CLOSING的真实partial lifecycle允许它暂缺；存在时仍必须identity一致，且其`av_preview`必须与context的`preview`是同一对象或两者都为None；
3. `preview`存在时必须绑定fresh active Project/Timeline；router只从其fresh `state`组装`PreviewCommandObservation`；
4. `export`存在时其`session_id/project_id/timeline_id`必须匹配fresh document identity，`observe()`只返回D1定义的最小`ExportCommandObservation`；非空`output_path`的路径值必须已经是规范绝对`Path`的字符串表示，adapter/Router只能验证既有值，禁止依据cwd对相对/非规范值解析、补全或作语义转换；违反即为composition/port contract violation，且不得生成`OPEN_OUTPUT` effect；
5. `interaction`是composition从app-owned selection/focus/modal/drag/panel/theme/canvas observation组装的fresh纯值；Qt Widget/QAction不是context成员。

E2a已经在既有`TimelineScene`与`TimelineView`提供primary Clip selection及drag-active的纯Qt观察信号。E2b1私有`_QtCommandInteractionAdapter`现在可以把这些值、QApplication focus和六个外部窄provider组装为新的`CommandInteractionContext`，并作为`_CommandContextProvider`的`interaction_provider` callback；它不读取Project/Core、不会调用Router，也不改变fresh gate、route或`CommandInteractionContext`签名。E2b2a私有`_QtCommandActionRegistry`随后只消费由这些真相最终形成的`CommandStateSnapshot`，投影QAction并发送纯`CommandId`，registry本身不调用Router。E2b2b私有`_QtCommandDispatchBridge`把这个纯`CommandId`接入既有Router：每次trigger先取得fresh snapshot并投影registry，再以同一identity执行一次普通dispatch；它先投影返回result snapshot，再发送typed result。E2b2c1私有driver在queued Qt调用栈中只消费`DIALOG_REQUIRED`与`PENDING/REINVOKE_COMMAND`：六类dialog均以既有typed DTO重新普通dispatch，cancel只提交`CommandDialogCancelledPayload`，每次fake/private port调用前后由纯modal observation触发fresh bridge projection；非REINVOKE pending、effect和terminal/error result只原样向下游发送。它不读取DocumentSession、Project、preview或export owner，不调用`continue_pending()`或执行effect。E2b2c2私有`_QtNativeCommandDialogPort`只实现这个既有窄port：原生file/message dialog结束后返回`Path`、bool、既有enum或None，不调用bridge/result driver、不修改modal state、不创建invocation、不调用Router，也不读取任何owner truth。E2b2d1私有`_QtCommandContinuationDriver`只消费E2b2c1下游typed result，为三类带token的document pending安装唯一active token并驱动`continue_pending()`；其他result原样下游发送。modal、Panel、theme和canvas继续只由各自真实owner provider提供，其余truth仍由第9节的owner边界约束。

无active document时`timeline_editing/preview/export`必须为None。READY active document缺少或错配`timeline_editing`属于composition contract violation；OPENING/SAVING/CLOSING允许它随真实partial lifecycle暂缺，对应命令通常先被operation state禁用，若仍到达需要该owner的执行路径则返回`REJECTED + command_owner_unavailable`。active document允许preview/export在尚未组装或partial-close后为None，但对应命令不得调用缺失owner；旧session owner、任一已存在owner identity不匹配、provider返回类型错误属于composition contract violation，抛`TypeError/ValueError`，不返回伪造Snapshot、不推进command revision。其他合法暂缺owner导致某个已enabled命令无法执行时同样返回`REJECTED + command_owner_unavailable`，不调用其他owner。

### 4.1 v0.12.2 E1a/E1b：Session Runtime Owner Handoff（受限方案 A，私有实现完成）

本节由 E1a 锁定 composition 契约，E1b 已按该受限方案完成 private provider/runtime bundle、fresh READY 最小 owner 物化和一次性 private preview binding seam 的纯 Python 实现与回归。它不表示 E 整体运行时代码、Qt 产品壳、真实 preview/export factory 或任何新公开 API 已实现。它不修改 `CommandRouter`、`CommandRouterContextProvider`、`CommandRouteContext` 或 `DocumentSession` 的公共签名，也不改变 `movix.app.__all__` 的 105 个唯一名称。

**bundle 的定位。** composition 可私有地按 `DocumentSession.session_id` 保存一个当前 session runtime owner bundle。它只是一组精确 runtime 引用与外键 identity，不是第二套 document truth。bundle 最多保存当前 session 的 `session_id/project_id/timeline_id`、稳定的 `TimelineEditCoordinator`，以及后续已成功交接的同 session preview/export runtime 引用；它不额外保存 Project 副本。尤其不得缓存 `DocumentState`、path、dirty、saved/current baseline、Project JSON、`CommandStateSnapshot`、export receipt 副本或任何 Qt 对象。DocumentSession 始终是 state、Project、唯一 `TimelineEditSession`、path、dirty、baseline、operation 及 attached child 实际 close 的唯一 owner；Router 继续不缓存 Project、context 或 owner。

**受限 `resolve()`。** private provider 每次都必须返回一个新的不可变 `CommandRouteContext`；同一 session 的 bundle 可以被纯内存 memoize，但 context 本身不得复用。它只允许：

1. 读取同一 `DocumentSession` 的当前 `state/current_project/timeline_edit_session`；
2. 通过纯 Callable 或窄 Protocol 读取 `CommandInteractionContext`，并把它作为纯值放入 context；
3. 用当前 session/project/timeline/editing-session identity 校验 bundle 中已有引用；
4. 在任一 `resolve()` 首次观察到**没有对应 bundle**的 fresh READY active document 时，按 `session_id` 一次性惰性创建最小 `TimelineEditCoordinator(project, timeline_id, editing_session, av_preview=None)` 并缓存；同一 `session_id` 后续 resolve 必须返回同一 coordinator identity；
5. 仅为上述当前 bundle 做一次纯内存的创建、替换或终态丢弃，再返回新的 immutable context。

这次首次观察可以来自普通 `router.snapshot()`、普通 dispatch 的 Snapshot A，或 handler/continuation 后的 Snapshot C；它必须在本次 resolve 返回前完成，不能限定为 Snapshot C 或推迟到 Router 返回后。

这里的最小 coordinator 不创建 Qt、PySide6、PyAV、decoder、audio device、worker、timer 或 export backend；它也不隐式创建真正的 `AVPreviewCoordinator`。provider 禁止文件 I/O、Project/history/document mutation、`attach_child_coordinators()`、任何真实媒体/后台/外部资源的创建或 close，以及为补救 partial close 而再次 close。它不得查询 `QWidget`/`QAction`；interaction 只能经上述纯 Callable/窄 Protocol 提供。

**状态、首次 READY 物化与 Snapshot C 时序。** READY active document 的最小 editing owner 触发点是“任一 resolve 首次看到无对应 bundle 的 fresh READY”，而不是 Snapshot C 专属事件。New/Open direct terminal 与 DOCUMENT_SWITCH terminal 的 handler/continuation 后 Snapshot C 仍必须在 Router 返回前取得该 owner；普通 snapshot 或 Snapshot A 更早首次观察到 READY 时，同样必须立即物化。因此：

```text
New/Open direct terminal:
DocumentSession READY
    -> Snapshot C resolve 一次性创建该 session 的最小 editing owner
    -> Router 返回
    -> 后续 composition staged 创建真实 preview/export
    -> identity 预校验并 attach child
    -> 私有 preview binding 与 bundle 发布
    -> 下一次 router.snapshot() 自然吸收 attach 产生的 state_revision

DOCUMENT_SWITCH terminal:
OPENING 保留旧 session bundle
    -> DocumentSession 关闭旧 child
    -> 激活新 READY session
    -> continuation 的 Snapshot C 丢弃旧引用并创建新最小 editing owner
    -> Router 返回
    -> 后续 composition 组装新 child

Close/Exit:
CLOSING 保留旧 session bundle
    -> DocumentSession 按 export -> preview -> editing/document release 关闭
    -> NO_DOCUMENT/CLOSED terminal
    -> provider 只丢弃引用，并返回 timeline_editing/preview/export 三个 None owner
```

OPENING/SAVING/CLOSING 期间，只要 DocumentSession 仍投影同一 active document，provider 必须保留并校验该 session 的既有 bundle，不能提前释放、替换或重建它。尤其同一 session 从 READY 进入 SAVING 时，resolve 必须继续返回完全相同的 `TimelineEditCoordinator`、preview 与 export 引用（包括相同的 None）；Save/Save As 不得创建、替换、绑定/解绑或丢弃 bundle，保存回到 READY 后继续使用原 bundle。第4节既有的 partial-lifecycle owner 暂缺只适用于从未拥有有效 bundle 的合法场景，不能成为 SAVING 丢弃或重建已存在 bundle 的例外；DocumentSession 的既有“document save 不重建 preview/export”不变量保持。只有 DocumentSession 已完成到新 READY 或 NO_DOCUMENT/CLOSED terminal，才允许切换或丢弃引用；provider 自身绝不再 close 已附加 child。attach 成功带来的 `DocumentState.state_revision` 只能由后续正常的 `router.snapshot()`/`_fresh_projection()` 吸收，composition 不伪造 Snapshot、强推 revision 或让 Router 缓存它。

**后置真实 child 与一次性 preview binding seam。** 真正 preview/export 只能在 Router 返回后由 composition staged 创建；E1b 不实现 factory、具体 export adapter 或 composition root。未来创建者先验证 session/project/timeline identity，再以当前 `session_id` 调用 `DocumentSession.attach_child_coordinators()`。最小 `TimelineEditCoordinator` 的对象 identity 永不因后置 preview 组装而替换。只允许一个私有、一次性的 preview binding seam：

- 只允许 `None ->` 同一 Project/Timeline 的 `AVPreviewCoordinator`；
- 对同一对象的重复绑定幂等；禁止替换、解绑和 identity 错配；
- `bundle.preview` 与 `timeline_editing.av_preview` 必须在同一个串行 composition 提交中一起发布，并始终是同一对象或均为 None；
- 该 seam 不得进入任何 package `__all__`，不得改变现有公开构造或属性签名。

staged preview/export 创建、identity 预校验或 stale attach 失败时，只有 composition 清理尚未 attach 的本地资源；当前 bundle 不变，Project 与 DocumentSession truth 不变。binding 的资格必须在 attach 前预校验；若 attach 后仍出现 binding 违约，composition 不得解绑、替换、补 attach 或自行 close 已附加 child，也不得发布不一致 bundle，而应暴露 composition contract failure。此时已附加资源仍由 DocumentSession 的 close/continuation 负责。partial-close 期间同理：DocumentSession 保留 close authority 和 retry 语义，provider 只保留旧 bundle 直到 terminal，不创建替代 owner、不补做资源清理。

### 4.2 v0.12.2 E2b2d1：私有 Qt Router token continuation driver（已完成）

E2b2d1 在 `src/movix/ui/qt/command_continuation.py` 实现私有 `_QtCommandContinuationDriver`，不新增 `movix.ui.qt` 或 `movix.app` 公开名称。它只从既有 `_QtCommandResultDriver.result_ready` 消费已完成 dialog/reinvoke 处理的 typed result，再通过自己的 `result_ready` 向未来下游发送；它不替代完整 result driver，也不执行 shell effect。

每个 driver 实例只拥有一个固定 50 ms 的私有 `QTimer`，该间隔只负责非阻塞唤醒，不是状态、超时或生命周期真相。只有 `PENDING`、非空 token 且 kind 为 `DOCUMENT_SWITCH`、`CLOSE_PROJECT` 或 `EXIT_APPLICATION` 时才安装唯一 active document token：重复收到同一 command/token 幂等，不创建第二个 timer 或重复注册；active 未终结时收到不同 token 立即暴露协议/生命周期违约，绝不静默替换。无 token、`REINVOKE_COMMAND`、`EXPORT_JOB` 和其他 result 均不启动 timer并原样下游发送。

每个 timeout 固定执行以下一次性链路：先调用 `router.snapshot()` 并把该最新 snapshot 投影到既有 `_QtCommandActionRegistry`；再用它的 `session_id`、`document_revision`、`command_revision`，加上原始 `command_id`、精确同一个 `continuation_id` 和 `payload=None` 创建新的 `CommandInvocation`；恰好调用一次 `router.continue_pending()`；最后先把返回 result 的 snapshot 投影到 registry，再向下游发送 result。driver 不复用旧 result 的 snapshot identity，不生成、改写或猜测 token，也不直接调用任何 `DocumentSession` continuation。

matching document `PENDING` 保留同一 token并继续 timer；`COMMAND_STATE_STALE` 是可恢复调度竞态，也保留 token，下一 tick 必须重新取得 latest snapshot identity。terminal result、owner error、invalid/cross-purpose correlation及其他非可恢复 result都停止 timer并清空 active token，terminal 后不得继续调用 continuation。`close()` 幂等停止 timer、断开上游和 timeout连接并清空 token，关闭后不再执行 continuation。

driver 只保存 active `command_id` 和 token，不保存 Project、DocumentState、snapshot、owner、Qt Widget或业务真相；不处理 Canvas、Export Job、`REINVOKE_COMMAND` 或 shell effect，不使用同步循环、`processEvents()`、sleep、递归 dispatch、thread/QThread 或 `wait_for_terminal()`。未来 shell effect executor只能位于该driver下游；产品composition接线仍属后续E阶段。

### 4.3 v0.12.2 E2b2d2a/E2b2d2b：Qt Typed Shell Effect Driver（私有foundation已完成）

E2b2d2a锁定私有实现形状；E2b2d2b已在预定owner module `src/movix/ui/qt/command_shell_effects.py` 实现driver、typed Protocol、failure/completion纯值及`tests/ui/test_qt_command_shell_effects.py`的PySide6 offscreen契约测试。所有名称保持私有，不进入`movix.ui.qt.__all__`或`movix.app.__all__`。本批只使用fake/private port，不创建native port、Widget/platform adapter、QMainWindow、closeEvent、composition root或feedback projection。准确形状固定为：

```python
@dataclass(frozen=True, slots=True)
class _QtCommandShellEffectFailure:
    code: str

class _QtCommandShellEffectPort(Protocol):
    def set_media_panel_visible(
        self, target_visible: bool
    ) -> _QtCommandShellEffectFailure | None: ...
    def set_export_panel_visible(
        self, target_visible: bool
    ) -> _QtCommandShellEffectFailure | None: ...
    def activate_light_theme(self) -> _QtCommandShellEffectFailure | None: ...
    def activate_dark_theme(self) -> _QtCommandShellEffectFailure | None: ...
    def show_about(self) -> _QtCommandShellEffectFailure | None: ...
    def open_output(self, output_path: Path) -> _QtCommandShellEffectFailure | None: ...
    def close_application(self) -> _QtCommandShellEffectFailure | None: ...

@dataclass(frozen=True, slots=True)
class _QtCommandShellEffectCompletion:
    command_id: CommandId
    effect_kind: CommandShellEffectKind
    snapshot: CommandStateSnapshot
    failure: _QtCommandShellEffectFailure | None = None

class _QtCommandShellEffectDriver(QObject):
    result_ready = Signal(object)       # 仅透明转发非 EFFECT_REQUIRED 的 CommandResult
    effect_finished = Signal(object)    # 仅发送 _QtCommandShellEffectCompletion

    def close(self) -> None: ...
```

driver 构造时只接收既有`_QtCommandContinuationDriver`、既有`_QtCommandDispatchBridge`、该typed port和可选QObject parent；它消费continuation driver的`result_ready`。它不接收通用`execute(effect)`回调、callback registry、service locator或Widget tree，port也不读取Project、DocumentSession、export receipt、canvas或旧QAction状态来补全参数。driver按已有`CommandShellEffect`的closed字段组合做唯一switch，并只把严格`target_visible`或已规范的绝对`output_path`传入对应typed方法；端口和Widget调用方均不得再次解析effect字段。

七类mapping、真实owner与稳定expected-failure code固定如下。`None`只表示该typed effect已成功提交；failure表示该effect未提交，不能把成功与failure混合返回。

| effect | Router command | port方法与唯一输入 | 实际owner | 允许的expected failure code |
| --- | --- | --- | --- | --- |
| `SET_MEDIA_PANEL_VISIBLE` | `view.media_panel` | `set_media_panel_visible(target_visible: bool)` | 产品shell的Media Panel可见性owner | `media_panel_unavailable` |
| `SET_EXPORT_PANEL_VISIBLE` | `export.open_panel` | `set_export_panel_visible(target_visible: bool)` | 产品shell的Export辅助区可见性owner | `export_panel_unavailable` |
| `ACTIVATE_LIGHT_THEME` | `view.theme_light` | `activate_light_theme()` | semantic theme owner | `theme_activation_failed` |
| `ACTIVATE_DARK_THEME` | `view.theme_dark` | `activate_dark_theme()` | semantic theme owner | `theme_activation_failed` |
| `SHOW_ABOUT` | `help.about` | `show_about()` | Qt native/static About adapter | `about_unavailable` |
| `OPEN_OUTPUT` | `export.open_output` | `open_output(output_path: Path)` | platform open-output adapter | `output_open_failed` |
| `CLOSE_APPLICATION` | `application.exit` | `close_application()` | 产品窗口terminal-close port | `terminal_close_unavailable` |

`_QtCommandShellEffectFailure`只有非空稳定`code`一个字段；上表是code的唯一来源，future feedback按code和completion的`effect_kind`本地化，绝不解析异常英文message。返回错误类型、空白/未知/不属于该方法的code、错误command/effect对应关系或非严格参数均是port/driver协议违约，直接`TypeError`或`ValueError`；不得降级为failure或伪造Router error。未知程序异常同样原样传播。adapter只能把预先定义且可恢复的platform/shell拒绝转换为上述failure；不得用宽泛catch把未知异常伪装为expected failure。

pipeline顺序固定为：

```text
QAction registry -> dispatch bridge -> typed dialog / REINVOKE driver
    -> Router token continuation driver -> shell effect driver
    -> future feedback layer
```

非`EFFECT_REQUIRED`结果由shell driver原样经`result_ready`透明下游传递，不额外refresh、dispatch或continuation。`EFFECT_REQUIRED`由driver终结性消费，恰好调用一次对应typed port方法；它绝不在`result_ready`再次发送原始`CommandResult`。不含可执行`CommandShellEffect`的`_QtCommandShellEffectCompletion`只在post-effect refresh成功后从`effect_finished`发出，因此下游feedback不能把同一个effect再交给第二个executor。没有timer、自动重试、递归dispatch或`continue_pending()`；用户此后再次触发命令才可能生成一个新的Router effect。

driver的`close()`必须幂等地先断开continuation driver的上游结果连接、标记closed并拒绝后续处理；已经queued但在关闭后到达的结果不得触发port调用、refresh或任何通知。它不拥有也不关闭port、Widget、平台资源或QMainWindow；composition root必须先关闭该driver，再按自己的对象树顺序释放port adapter和窗口。这样窗口销毁不会留下可用的effect消费者或terminal-close capability。

无论typed port返回成功还是expected failure，driver都必须在该返回之后调用既有`_QtCommandDispatchBridge.refresh()`，让它取得新的`router.snapshot()`并先投影既有QAction registry；随后才发出携带该fresh snapshot的completion。因而About、Open Output和Close Application即使不改变command observation，也遵守同一fresh-refresh规则；失败也不允许回传或伪装执行前Snapshot B。若post-effect refresh、registry投影或completion结构本身失败，异常原样传播且不发送completion、更不重放effect。

Panel/theme成功的提交顺序不得改变：

```text
typed effect
    -> 真实shell/theme owner提交新观察值
    -> interaction provider已能读取新值
    -> bridge.refresh()取得fresh Router snapshot
    -> QAction registry应用该post-effect snapshot
    -> effect_finished向未来feedback层通知
```

driver不得直接修改`CommandInteractionContext`、QAction checked值、`command_revision`、Project、history、dirty、DocumentSession或export状态。port返回expected failure时也不得回滚或伪造任何Router/DocumentSession/Core/export成功；Panel/theme port只有在目标观察值已由真实owner提交时才可返回成功，failure表示它未提交目标观察值（任何局部UI清理由该owner内部完成）。

`CLOSE_APPLICATION`只可能来自Router确认`DocumentSession`已为`CLOSED`的typed result。driver不重新dispatch`application.exit`，terminal-close port必须先为**当前QMainWindow实例与当前关闭事务**建立一个私有、一次性、不可复制的“Router已批准关闭”capability，再请求真实窗口关闭；它不是全局bool、静态变量或“窗口不可见”推断。未来`QMainWindow.closeEvent`只能通过该terminal-close port消费完全匹配的capability，消费成功即`accept`且绝不再次进入dirty/export/Router链；请求失败或未被消费必须撤销capability，不能遗留给后续事件。窗口销毁、重复`close()`、新窗口或旧session的stale事件都必须使该capability失效，不能复用。

没有这个capability的系统关闭、Alt+F4或用户点击关闭按钮必须每次走普通`application.exit` dispatch链，并立即`ignore`该次close event；dirty/export dialog和document continuation pending期间窗口保持可见。该普通路径不得依据窗口可见性或本地bool绕开Router；只有上述唯一capability能使closeEvent accept。本批不实现QMainWindow、closeEvent或terminal-close port。

E2b2d2b的39项PySide6 offscreen契约测试已覆盖七类精确mapping/参数、非effect透明传递、fake owner提交到fresh snapshot/registry/completion的严格顺序、About/Open Output/Close的统一refresh、expected failure不重放、port违规与未知异常原样传播、driver关闭后的无副作用，以及私有导出不变。terminal-close capability的消费/失效仍待真实窗口实现；真正存在产品窗口后再进行Panel/theme/About/Open Output与dirty/export/pending close的手动smoke。本批没有人工可触达的新路径，手动测试跳过。

### 4.4 v0.12.2 E2b2d2c1：Native Qt Shell Effect Port、owner observation 与 terminal-close 边界（契约设计完成，未实现）

E2b2d2c1为后续真实 native shell effect 接线固定私有边界。其后E2b2d2c2a只在`src/movix/ui/qt/window_close.py`实现了私有窗口关闭 controller foundation 与16项PySide6 offscreen契约测试；没有新增公共 API，`movix.app.__all__`仍为105项、`movix.ui.qt.__all__`仍为20项。`command_shell_effects.py`中已完成的fake/private typed driver保持原样；native port、真实owner、产品QMainWindow、产品`closeEvent`接线、composition root、反馈投影及任何产品窗口仍未实现。

**文件与依赖方向。** 后续只允许以下私有形状，所有名称不得进入任何`__all__`：

```text
command_shell_effects._QtCommandShellEffectDriver
        -> command_shell_port._QtNativeCommandShellEffectPort
        -> Media / Export / semantic-theme / About / platform / close owners

window_close._QtWindowCloseController
        -> _QtApplicationExitRequestPort
        -> composition 的 _QtBridgeApplicationExitRequestPort
        -> 既有 _QtCommandDispatchBridge -> 同一 Router result pipeline
```

- `src/movix/ui/qt/command_shell_port.py`未来拥有`_QtNativeCommandShellEffectPort`和三个窄owner Protocol。它实现既有七方法`_QtCommandShellEffectPort`，只消费Router effect已给出的严格参数；不得读取或缓存Router result、Project、DocumentSession、export receipt、canvas、QAction或旧snapshot，也不得重新解析`CommandShellEffect`。
- `_QtMediaPanelOwner`唯一提交方法为`set_media_panel_expanded(expanded: bool) -> bool`；`_QtExportPanelOwner`唯一提交方法为`set_export_panel_visible(visible: bool) -> bool`；`_QtSemanticThemeOwner`只提供`activate_light() -> bool`和`activate_dark() -> bool`。这里的bool是严格结果，不是Qt setter的宽松返回值。
- 严格`True`表示目标观察值已由该真实owner提交，并已可由同一轮后续`_QtCommandInteractionAdapter` provider读取；严格`False`表示owner当前不可用且目标值未提交；非`bool`是协议违约；未知异常原样传播。native port分别把`False`映射为既有`media_panel_unavailable`、`export_panel_unavailable`或`theme_activation_failed`，不得新增failure code或宽泛捕获异常。
- `src/movix/ui/qt/window_close.py`现已私有地拥有绑定**当前**QMainWindow实例的一次性terminal-close controller/capability，以及唯一普通关闭请求窄Protocol；它不拥有DocumentSession、Router token、dirty或active-export判断。未来composition root只注入owner/port、连接既有链路并维护释放顺序，绝不建立第二条command bus、result pipeline或effect executor。

**Panel与semantic theme的真实owner。** `SET_MEDIA_PANEL_VISIBLE`中的`True`表示Media内容区展开；`False`表示折叠为窄边栏，不能销毁Panel或丢失用户内容状态，也不改变Project、selection、media library truth或dirty。`SET_EXPORT_PANEL_VISIBLE=True`表示右侧Auxiliary slot显示**同一个**Export Panel；`False`表示slot关闭且宽度归零，不能取消active export、清progress、close coordinator或丢失job，重新显示必须回到同一任务状态。产品QMainWindow只执行实际Panel布局并提供这些owner的可观察值，不能把Widget可见性升级为业务真相。

Light/Dark只有一个应用级semantic theme owner；theme是瞬时/设置状态，不进入Project JSON、history、dirty、preview或export。owner成功返回前`theme_light_active`必须已经可读，Light/Dark checked仍完全由fresh command snapshot投影，native port不得直接写QAction checked。完整token表、默认主题、QSettings persistence及具体视觉数值不在本批决定；Scene、Preview和其他Widget不得各自形成theme truth。

**About与Open Output。** `show_about()`必须把当前live产品窗口作为native modal parent，禁止创建隐藏临时窗口。它复用既有`_QtCommandModalState`作为唯一modal observation：显示前设`active=True`，所有正常关闭、取消和异常退出路径均以`try/finally`恢复`False`；每次调用同时复用`_QtFocusRestoration`，不得复制另一套focus规则。用户正常关闭About是成功；无live产品parent或已关闭adapter可返回`about_unavailable`；native调用未知异常原样传播、不解析message。最小文案仅为Movix产品名及“桌面优先的视频编辑器”说明；不建立版本服务、更新检查或网络链接。关闭后由既有shell driver统一`bridge.refresh()`，port不得直接刷新registry或dispatch。

`open_output(output_path: Path)`只消费Router effect提供的规范绝对`Path`，不得重新读取ExportCoordinator、receipt、QComboBox、Panel状态，也不得检查或修改目标文件。它精确调用`QUrl.fromLocalFile(str(output_path))`与`QDesktopServices.openUrl()`；严格`False`映射`output_open_failed`，`True`只表示平台已接受打开请求，不能声称播放器最终成功播放。不得改为打开目录、选择备用播放器、重试或吞掉未知异常。旧`QtExportController.open_output()`仍是历史/非产品路径；未来产品composition只能让Router effect路径成为产品入口。

**普通系统关闭的唯一入口。** 禁止依赖disabled QAction的`trigger()`作为系统关闭入口。唯一方案是在`window_close.py`定义私有`_QtApplicationExitRequestPort`，只含`request_application_exit() -> None`；composition以唯一的`_QtBridgeApplicationExitRequestPort`实现它，方法体只调用既有`_QtCommandDispatchBridge.dispatch(CommandId.APPLICATION_EXIT)`，其typed result继续由既有dialog/reinvoke/continuation/effect链消费。不得以匿名callback、service locator、第二个Router或第二套result pipeline替代。

未来产品QMainWindow的`closeEvent`必须以`_QtWindowCloseController.handle_close_event(self, event)`委托当前绑定window：若没有可消费的terminal capability，先对**当前**event调用`ignore()`，随后恰好请求一次上述port；它不得直接调用DocumentSession、`QApplication.quit()`、`exit()`或强制销毁窗口，也不得读取dirty或active export。系统关闭、Alt+F4与标题栏关闭均走此分支；pending期间窗口保持可见。用户再次请求系统关闭是一次新的普通Router请求，不能用“已经请求退出”的local bool绕过Router。

**terminal-close capability。** `_QtNativeCommandShellEffectPort.close_application()`只允许在收到既有`CLOSE_APPLICATION` effect时请求`_QtWindowCloseController`。controller仅在当前window live、adapter未关闭时，为该窗口和本次close事务建立一个私有、不可复制、不可复用的capability，然后对同一窗口调用一次`close()`：

```text
CLOSE_APPLICATION effect
    -> controller 建立当前 window + transaction capability
    -> window.close()
    -> matching closeEvent 消费 capability、撤销它并 accept
    -> window.close() 返回
```

capability不是global/static bool，不从窗口可见性推断，也不携带或伪造DocumentSession/Router token真相。匹配`closeEvent`只有在精确当前window、当前未消费capability存在时才可accept，且不得再dispatch、判断dirty/export或进入普通close链。无capability的event永远是普通分支。`window.close()`拒绝/返回失败、capability未被`closeEvent`消费、重复close、窗口销毁、port/controller关闭、新窗口或旧session/stale事件均必须撤销或使其失效；native port此类预期不可用结果返回`terminal_close_unavailable`，未知异常原样传播。

**关闭完成与teardown顺序。** 下列顺序是严格不变量：

```text
Router确认 DocumentSession CLOSED
    -> shell driver 收到 CLOSE_APPLICATION
    -> native port 建立一次性 capability
    -> window.close()
    -> closeEvent 消费 capability 并 accept（不拆除pipeline）
    -> window.close() 返回
    -> native port 成功返回
    -> shell driver 调用 bridge.refresh()
    -> registry 应用 fresh CLOSED snapshot
    -> effect_finished completion
    -> composition 才关闭 shell driver/port/continuation driver/result driver/bridge/registry 并释放窗口
```

`closeEvent`不得同步关闭shell driver、bridge、registry、Router或任何command pipeline；产品窗口必须至少存活到native port返回、post-effect refresh和completion结束。QMainWindow不得设置`WA_DeleteOnClose`，否则不能在refresh前删除对象。composition只在terminal completion之后或事件循环退出后的受控阶段teardown，先断开下游effect消费者再释放port和窗口；普通close请求路径与terminal capability路径不可混淆。

**后续验证边界。** 实现必须增加：三类owner严格True/False与观察提交顺序；七方法精确delegation/failure；About modal `try/finally`和focus；Open Output的Path/QUrl/openUrl结果；capability一次消费、撤销、窗口绑定/stale失效；普通`closeEvent`必经Router且terminal event不重复dispatch；close后仍完成refresh/registry/completion；严格teardown、rapid repeated close及driver/port/window关闭幂等。还必须断言无`QApplication.quit()`、`wait_for_terminal()`、第二timer或第二effect executor，且两个公共`__all__`数量不变。QMainWindow、closeEvent、Panel/theme真实Widget或产品composition一旦实现，必须在真实窗口进行Panel折叠、Export隐藏不中断任务、About focus、Open Output、dirty/export/pending系统关闭、Alt+F4和标题栏关闭的手动smoke；本设计批没有人工可触达新路径，手动测试跳过。

### 4.5 v0.12.2 E2b2d2c2a：私有 Qt Window Close Controller Foundation（实现、自动测试与针对性真实Qt窗口验收已通过）

本批只实现`src/movix/ui/qt/window_close.py`与`tests/ui/test_qt_window_close.py`，不新增公共导出、不修改既有bridge/driver/router/session或`command_shell_effects.py`。私有形状固定为：

```python
class _QtApplicationExitRequestPort(Protocol):
    def request_application_exit(self) -> None: ...

class _QtBridgeApplicationExitRequestPort:
    def request_application_exit(self) -> None:
        bridge.dispatch(CommandId.APPLICATION_EXIT)

class _QtWindowCloseController:
    def handle_close_event(self, window: QMainWindow, event: QCloseEvent) -> None: ...
    def request_terminal_close(self) -> bool: ...
    def close(self) -> None: ...
```

bridge adapter只接受既有`_QtCommandDispatchBridge`，并且`request_application_exit()`只调用一次`dispatch(CommandId.APPLICATION_EXIT)`；它不经QAction、shortcut、registry trigger或第二条pipeline。controller只绑定构造时传入的一个QMainWindow；不匹配window event会撤销live capability并ignore，不能消费当前window的授权。

没有live terminal capability的当前window event按严格顺序`event.ignore() -> request_application_exit()`执行。请求port的未知异常在event已ignored后原样传播；标题栏、Alt+F4和重复普通关闭不会被local bool去重。controller不读取dirty、active export、DocumentSession或Router token，也不直接关闭、隐藏、销毁窗口。

`request_terminal_close()`只在controller/window live、无已消费/未消费事务且无reentrant request时，创建当前controller/current window/本次同步调用私有的object capability，并恰好调用一次同一window的`close()`。只有该同步调用中的`handle_close_event(current_window, event)`先清除capability再`accept()`，并且`window.close()`返回`True`，方法才返回`True`；terminal event不得请求普通application exit。拒绝、未消费、重复/rapid/reentrant请求、controller close、window destroyed或其他window event均返回或导致`False`，供未来native port映射既有`terminal_close_unavailable`。`window.close()`未知异常先撤销尚live capability，再原样传播。

controller的`close()`幂等，只撤销live capability并断开window-destroyed观察；不关闭window，也不在`closeEvent`拆除bridge、registry、driver或任何pipeline。它不设置`WA_DeleteOnClose`，也不使用`QApplication.quit()`、`wait_for_terminal()`、QTimer、thread/QThread、global/static close flag或窗口可见性推断。16项PySide6 offscreen测试已实际覆盖adapter单次dispatch、普通/terminal真实QCloseEvent、撤销、窗口绑定、异常、reentrant与公开`__all__`不变；Qt命令链为213 passed，全量为2022 passed、0 skipped、退出码0。用户已于2026-07-22使用该私有foundation的临时真实Qt验证窗口确认：标题栏与Alt+F4均保持窗口可见并增加一次普通exit请求，重复普通关闭不去重，terminal按钮输出`(True, False)`、不增加普通exit请求且正常关闭窗口，控制台无traceback、线程警告或退出挂起。这不是产品QMainWindow、产品`closeEvent`接线、native shell port、post-effect refresh/completion或composition teardown验收；这些能力仍未实现，且不得据此声明E、v0.12.2或v0.12完成。

`snapshot()`每次执行上述resolve与D1 `project()`。`dispatch()`的handler/dialog/effect主线固定使用两次只读gate，合法dialog cancel是明确的无副作用一次gate例外：

1. resolve并project得到fresh Snapshot A；只比较`invocation.session_id`与`A.session_id`、`invocation.command_revision`与`A.command_revision`；任一不同立即返回`COMMAND_STATE_STALE`、`router/command_state_stale`和A，无副作用；`document_revision`不同不拒绝；
2. 普通`dispatch()`携带`continuation_id`时返回`REJECTED`、`router/command_continuation_invalid`和A。否则，若payload是`CommandDialogCancelledPayload`，先验证dialog kind与CommandId的固定映射；只有映射合法才直接返回`DIALOG_CANCELLED`和A，不执行第二次gate、state gate或handler；映射不合法不在此提前拒绝，而是作为其他invocation进入下一步；
3. 对其他invocation，先检查该CommandId在A中的`visible/enabled`：hidden固定返回`REJECTED + feature_unavailable`，disabled固定返回`REJECTED`和fresh reason；只有当前visible且enabled时才验证command-specific payload shape与phase，wrong payload（包括不匹配的cancel kind）返回`router/command_payload_invalid`。因此hidden command携带任意payload、尤其任意非cancel wrong payload，都稳定为`feature_unavailable`，不会因payload差异泄漏为`command_payload_invalid`；
4. handler/dialog/effect路径再次resolve/project得到Snapshot B，并严格重复stale、visible/enabled、command-specific payload、owner-specific preflight的顺序；这期间语义变化时返回stale或fresh disabled结果。dialog/effect结果携带B；
5. handler只使用B对应context中fresh推导的target。owner方法仍执行最终事务/合法性验证，router projection不能替代Core、DocumentSession、preview或export边界；
6. handler正常返回或抛出已知结构化错误后再次resolve/project。成功、owner error和pending都返回这个post-handler最新Snapshot。

`continue_pending()`也先取得Snapshot A并执行相同stale比较，但它不是再次触发那个当前可能disabled的global command，因此绝不使用该CommandId的visible/enabled作为continuation授权。stale通过后要求`continuation_id`非空且`payload is None`：缺少token返回`router/command_continuation_invalid`，任一非None payload返回`router/command_payload_invalid`；随后只复核token存在且未完成、CommandId与pending purpose完全匹配，再调用对应的`continue_document_switch()`、`continue_close_project()`或`continue_exit_application()`。unknown、consumed或cross-purpose token返回`router/command_continuation_invalid`且无副作用。stale不消费token，成功terminal后消费；child仍pending时复用同一token。

### 4.6 v0.12.2 E2b2d2c2b：私有 Native Qt Shell Effect Port（实现与自动测试完成；人工产品验收延期）

E2b2d2c2b新增私有`src/movix/ui/qt/command_shell_port.py`与`tests/ui/test_qt_command_shell_port.py`，未修改既有shell driver、window-close controller、Router、DocumentSession、公共导出或产品`QMainWindow`。`_QtNativeCommandShellEffectPort`实现既有七方法，并且只接收构造时注入的当前`QMainWindow`、三个窄owner、既有`_QtCommandModalState`、既有`_QtWindowCloseController`；`_QtMediaPanelOwner.set_media_panel_expanded(bool) -> bool`、`_QtExportPanelOwner.set_export_panel_visible(bool) -> bool`、`_QtSemanticThemeOwner.activate_light()/activate_dark() -> bool`均为唯一owner方法。所有这些名称继续保持私有，`movix.app.__all__`为105项唯一名称，`movix.ui.qt.__all__`为20项唯一名称。

controller另有私有只读`is_bound_to(window: QMainWindow) -> bool`，只比较其构造时绑定的精确同一window实例；port构造时必须取得严格`True`，否则以`ValueError`拒绝，绝不读取controller的私有window字段。该检查不改变close/capability语义、不转移window ownership，也不读取dirty、Router token、session或窗口可见性。

Media、Export、Light与Dark只作一次精确委托：严格`True`返回成功，严格`False`分别映射`media_panel_unavailable`、`export_panel_unavailable`或`theme_activation_failed`；非`bool`为协议违约，未知异常原样传播。该port不创建真实Panel、布局、semantic token、QSS、QPalette、QSettings或业务truth。`show_about()`仅以当前live `QMainWindow`为parent调用`QMessageBox.about(window, "Movix", "桌面优先的视频编辑器")`，在`try/finally`中将同一modal state设为`True -> False`，并复用既有`_QtFocusRestoration`；port关闭或窗口销毁时返回`about_unavailable`。`open_output()`只接受绝对`Path`，精确调用`QUrl.fromLocalFile(str(output_path))`和`QDesktopServices.openUrl()`，严格`False`映射`output_open_failed`，不检查、读取或修改目标文件。`close_application()`只委托已注入controller的`request_terminal_close()`，严格`False`映射`terminal_close_unavailable`；不直接调用window、应用退出或pipeline teardown。

port的`close()`幂等，关闭后七方法只对合法输入返回各自稳定expected failure且不再访问owner、About、平台打开或terminal controller；关闭port不关闭window、owner、modal state或controller。窗口销毁后About与terminal路径同样不产生native副作用。测试使用真实既有`_QtCommandShellEffectDriver`、bridge、registry、continuation driver、native port、controller、`QMainWindow`与`QCloseEvent`验证：owner先提交观察，随后fresh `bridge.refresh()`和registry投影，最后才发completion；expected failure也只刷新并完成一次，原effect不下游转发。terminal effect消费controller capability关闭测试窗口后，窗口未使用`WA_DeleteOnClose`，post-effect refresh、registry和completion仍在任何teardown之前完成。没有新增第二effect executor、timer、thread、自动重试或effect replay。

新增identity回归后，相关PySide6 offscreen测试已覆盖上述私有边界、matching/mismatched window-controller及其零副作用；此处的native port仍未接入真实Panel、产品`QMainWindow`/`closeEvent`、composition、feedback/status、teardown或产品路径。E2b2d2c3c2已单独实现semantic theme owner，并有定向回归把同一真实owner同时作为本port的theme owner和interaction adapter的getter provider，确认port成功提交后fresh interaction读取新bool且不直写QAction；这不是产品实际接线。本批尚无真实产品入口，按当前协作规则不创建临时人工harness；About、focus、系统Open Output、terminal及未接线产品能力的人工验收延期至产品`QMainWindow`/composition接线批次。这不声明E、v0.12.2或v0.12完成。

### 4.7 v0.12.2 E2b2d2c3a：Product Shell owner 与 `QMainWindow` seam（契约设计完成，未实现）

本节只锁定下一轮产品壳实现的私有职责与组装顺序。它不授权创建`QMainWindow`、Widget、layout、theme、menu/toolbar、composition root、feedback/status或任何产品入口；所有拟议名称继续私有，`movix.app.__all__`和`movix.ui.qt.__all__`保持105/20个唯一名称。

**产品窗口与窄owner。** 推荐使用独立的窄owner/controller，而不是让产品`QMainWindow`实现三个owner Protocol或成为万能service bag。产品窗口只拥有窗口结构、Widget父子关系、Central Page Host、Splitter/Panel slot与`closeEvent`委托；它不拥有或缓存Project、DocumentSession、Router token、dirty、export job、Core真相或任何第二条command bus/result pipeline/effect executor，也不直接执行New/Open/Save/Exit等业务命令。完整产品壳稳定前，产品窗口类保持私有。

三个owner各自拥有唯一的瞬时shell观察真相，并只向native port提供既有窄提交方法：

- Media owner的expanded truth为严格bool。`True`表示Media内容区展开；`False`表示同一内容区折叠为窄边栏，不销毁Panel、不丢失内容或selection状态，也不改变Project、dirty或media library真相。`media_panel_visible_provider`必须直接读取此expanded truth。
- Export owner只拥有右侧Auxiliary slot是否显示同一个`ExportPanel`。隐藏时该slot宽度归零；不得取消active job、清progress、关闭coordinator或重建Panel，重新显示仍投影同一任务。`export_panel_visible_provider`必须直接读取此owner truth。
- Semantic theme owner是应用级唯一owner。Light/Dark激活成功返回前，`theme_light_active_provider`已经能读取新真相；集中semantic token的应用边界也只在此owner，不允许Panel、Scene或Preview形成第二套theme truth。theme不进入Project、history、dirty、preview或export。本阶段只锁定owner与最小token应用边界；具体视觉数值和全面视觉迁移留给后续主题实现范围，QSettings持久化留给独立设置范围。

三个provider均不得读取缓存的Router result、`QAction.checked`或本地重复bool。每次owner成功提交后，唯一时序仍是：

```text
owner提交唯一观察真相
    -> bridge.refresh()
    -> registry应用fresh snapshot
    -> effect completion
```

owner、native port与产品窗口都不得直接修改`QAction.checked`或`command_revision`。严格`False`仍表示未提交目标观察，沿用既有expected failure；非bool和未知异常继续是协议违约或原样异常。

**窗口/controller组装seam。** 为解除controller构造时需要精确window、而window的`closeEvent`又要委托controller的循环，固定采用一次性私有bind：

```text
私有 Product QMainWindow 先构造（尚未展示，close seam未绑定）
    -> composition构造既有registry / bridge / result链和普通exit request port
    -> 用该精确window构造 _QtWindowCloseController
    -> 构造native shell port（其is_bound_to(window)检查必须为True）
    -> window以一次性私有bind seam接收该controller
    -> 之后closeEvent只委托该controller
```

未绑定时`closeEvent`必须`ignore()`并以`RuntimeError`暴露composition契约违约，不能伪造普通exit dispatch；因此window只能在bind成功后展示。重复bind必须以`RuntimeError`拒绝，错window/controller或`is_bound_to(self) is not True`必须以`ValueError`在保存引用前拒绝；已绑定controller不可替换。绑定后的`closeEvent`不读取dirty/export、不调用DocumentSession，也不自行调用Router、`QApplication.quit()`或teardown。`WA_DeleteOnClose`继续禁止；accept之后也不得立即拆除任何pipeline，严格等待terminal completion后才由composition teardown。

**产品壳结构。** 后续产品窗口只能按以下信息架构组装；本节不创建任何Widget：

```text
QMainWindow
  Menu Bar
  Global Toolbar
  optional notification strip
  Central Page Host
    Welcome Page
    Editor Page
      Vertical Splitter
        Horizontal Splitter
          Media Panel
          ReferencePreviewPanel
          Auxiliary Export slot
        TimelineView
  Status Bar
```

Central Page Host及其当前页面只是composition/result projection，不是Project、DocumentSession或Router的第二真相；产品窗口不得直接读取DocumentSession。无active document时显示Welcome，不能展示空白专业编辑区；New/Open取得fresh READY session/runtime后才显示Editor；Close Project合法终态到达NO_DOCUMENT后才回到Welcome。New/Open失败、dialog取消或continuation pending必须保留当前页面；application exit到达CLOSED后直接进入既有`CLOSE_APPLICATION`关闭链，不先切换Welcome。不得为页面切换新增`CommandShellEffect`、Router route或本地document状态。

Shell结构实现批只建立Welcome/Editor页面与上述切换seam；真正页面切换只能由后续composition/result接线驱动。Welcome在v0.12.2仅为诚实骨架，不伪造Recent、Recovery或尚未实现的业务能力。Media在v0.12.2同样只能是诚实骨架，不伪造Asset数据或Import能力；Editor复用既有`ReferencePreviewPanel`、`TimelineView`和同一个`ExportPanel`。Preview与Timeline不可关闭；Future Inspector不得创建空占位功能；`QDockWidget`、浮动、任意重排与多工作区继续禁止。

**后续实施拆分。** 这些范围不得合并为一个实现批次，依赖顺序为：

1. 私有产品Shell/QMainWindow结构、Welcome/Editor页面与切换seam，以及真实Media、Export窄owner；只建立父子关系、slot、页面seam和唯一观察真相，不接线真实composition页面切换。
2. Semantic theme owner与最小semantic token应用；依赖稳定Widget边界，但不决定视觉数值、全面迁移或设置持久化。
3. Menu/toolbar以既有`_QtCommandActionRegistry`复用同一`QAction`；不得创造第二套命令可用性或触发链。
4. 私有composition root接线完整既有result pipeline、native port、一次性close seam与terminal completion后的teardown；它是首次真实产品入口，才允许相关人工验收。
5. status/feedback projection；只消费completion与既有状态DTO，不回写owner、Router或业务真相。

CanvasSessionState以及Canvas/Export阶段归属不在本设计内；它们既不阻塞Panel显隐，也不得由产品Shell顺手决定。

### 4.8 v0.12.2 E2b2d2c3b：Private Product Shell、Welcome/Editor 与 Panel Owners Foundation（实现与自动测试完成；人工产品验收延期）

本批新增私有`src/movix/ui/qt/product_shell.py`与`tests/ui/test_qt_product_shell.py`，不修改现有controller、native port、Router、DocumentSession、`__init__.py`或任何公共导出。`_QtProductShellWindow`是唯一私有`QMainWindow`结构owner：它创建空Menu Bar、Global Toolbar和Status Bar host，并以Central Page Host承载静态Welcome与Editor页面。Welcome初始可见且只显示产品名与“新建或打开工程后进入编辑器”的诚实说明；页面seam只切换`QStackedWidget`，不读取或推断document、session、Router result或业务状态。

Editor严格复用构造器注入的同一`ReferencePreviewPanel`、`TimelineView`和`ExportPanel`实例。其垂直Splitter包含Upper Workspace和Timeline；Upper Workspace内的水平Splitter固定Media、Preview与Auxiliary Export slot。窗口默认`1440×900` logical px、最小`1024×680`，垂直初始目标约56%/44%，Upper最小320、Timeline最小220、Preview最小480，三者均不可完全折叠；不创建`QDockWidget`、菜单项、toolbar按钮、`QAction`、shortcut或状态内容。

`_QtProductMediaPanelOwner`是Media expanded observation的唯一owner：首次Editor布局目标300 px（允许280–320）、最小240；严格bool的`False`只将同一Media内容折叠成48 px非零窄栏，`True`恢复本次owner生命周期内折叠前的合法展开宽度；同一内容Widget始终保留。`_QtProductExportPanelOwner`是Export visibility observation的唯一owner：严格bool的`False`隐藏Auxiliary slot并提交零宽并保存本次会话可见宽度，`True`首次以320 px显示、后续恢复该宽度；slot允许280–380，`ExportPanel`不被320 px最大宽度锁定且始终复用。两个owner均在返回严格`True`前提交可读观察，重复目标幂等；window本身不实现两个owner Protocol方法。

窗口以`bind_close_controller()`一次性接收精确同一window的既有`_QtWindowCloseController`。错window/controller在保存引用前抛`ValueError`，重复bind抛`RuntimeError`；未绑定`closeEvent`先`ignore()`再抛`RuntimeError`，绑定后只委托一次controller。它不设置`WA_DeleteOnClose`，不读dirty/export/document，也不关闭任何pipeline；terminal capability accept后的completion与composition teardown仍留给后续批次。21项真实PySide6 offscreen测试覆盖结构、实例identity、Splitters、owner观察/复用、close异常及私有导出边界。本批没有真实产品入口，人工验收延期至首次真实QMainWindow/composition接线。

### 4.9 v0.12.2 E2b2d2c3c1/c2：Private Qt Semantic Theme Owner 与最小 Token Application（已实现；视觉人工验收延期至首次真实产品入口接线）

E2b2d2c3c1锁定本私有foundation契约，E2b2d2c3c2已在`src/movix/ui/qt/semantic_theme.py`落实。实现不增加任何公共名称或composition：私有不可变21项token、显式初始Light/Dark、完整QPalette、唯一bounded QSS与Timeline/Preview固定sink均由同一owner同步提交；任一应用步骤异常按Preview、Timeline、QSS、palette逆序恢复并保持旧truth。具体token字段、现有视觉迁移范围和DPI验收仍由[v0.12 Plan §5.2](../architecture/MOVIX_V2_V0_12_PLAN.md#52-主题而不是皮肤插件)拥有；本节拥有effect owner、provider、严格bool与失败提交顺序。

**唯一owner与依赖方向。** 后续推荐在`src/movix/ui/qt/semantic_theme.py`建立一个私有应用级owner及私有不可变纯token值；其名称、构造器和任何sink helper都不得进入`movix.ui.qt.__all__`、`movix.app.__all__`或API地图。依赖与注入固定为：

```text
QApplication + 显式初始Light/Dark + 固定Timeline/Preview视觉sink
        -> semantic theme owner
        -> private immutable semantic tokens

composition（后续）
        -> 同一owner的零参light-active getter -> _QtCommandInteractionAdapter
        -> 同一owner -> _QtNativeCommandShellEffectPort

command_shell_port.py
        -> 既有窄 _QtSemanticThemeOwner Protocol（不导入具体owner）
```

Product Shell只托管既有Widget，不拥有theme mode或token；Timeline/Preview只消费owner提交的token，不能反向创建theme truth。owner不读取或缓存Router result、`QAction`、`CommandStateSnapshot`、Project、DocumentSession、history、preview position、export state、文件名或操作系统主题；当前palette/QSS只能在事务中被捕获为回滚快照，绝不能用于推断mode、成为可读theme truth或作为下一次配色来源。`command_shell_port.py`继续只依赖既有窄Protocol。不得建立通用皮肤系统、主题注册中心、plugin/service locator、动态脚本或第二个effect executor。

**既有公共ViewModel与Qt类型兼容边界。** `ClipView.color: str`是既有公开frozen ViewModel字段，`_clip_color()`保持当前生成该字段的语义与输出；下一私有foundation不得删除、重命名、弃用、改变字段类型或重新解释该公开兼容行为。新的Qt semantic theme绘制路径只把它视为被忽略的legacy display hint，实际颜色由当前token及既有`ClipKind`、`TrackKind`、linked selection observation选择，不能再把该hint变成新的theme truth。`TimelineScene`、`TimelineView`与`ReferencePreviewPanel`同为既有公共Qt类型，theme只能通过私有sink adapter、私有方法或其他不进入`__all__`的seam提交token；不得给三个既有构造器新增theme参数或改变其现有构造方式，`examples/timeline_viewer.py`及其他既有调用方必须保持兼容。若将来要清理`ClipView.color`，必须另行作为公共ViewModel API/Contract演进任务授权。

**唯一真相与显式初始值。** foundation只支持Light与Dark；没有System、第三方主题或自动跟随。构造必须接收严格bool的显式初始Light/Dark选择，并在owner可被使用前以同一原子应用路径完成初始视觉提交；它不得猜测产品默认值。产品默认值、未来`QSettings`恢复与其读取时机仍是后续composition/settings批次的产品决策。owner唯一可读主题真相是`theme_light_active`等价的严格bool getter；新的Qt产品主题运行路径的活动token只能由该bool从两份确定性内置表纯推导，不另存第二个mode、Widget bool或当前token缓存。后续interaction adapter的`theme_light_active_provider`必须直接绑定此getter。

`activate_light()`与`activate_dark()`严格返回`bool`：目标已是当前truth时返回`True`且不重新建立palette/QSS/token对象、不调用sink、不累积QSS；成功返回前getter已读取目标值；`False`只表示owner或其固定GUI资源在写入前不可用，目标完全未提交；它不表示也不得引入owner的`closed`状态；非`bool`永远是协议违约。owner、native port和sink均不得直接写Light/Dark QAction的checked，checked仍只由post-effect fresh command snapshot投影。theme不得改变Project canonical JSON、history、dirty、preview position、export state或窗口结构。

**同步提交、失败与回滚。** 每次非幂等激活只能在GUI thread作有限同步工作，固定顺序为：

```text
确认owner/QApplication/固定sink可用与GUI thread
    -> 纯值解析完整目标token、完整QPalette和唯一完整bounded QSS
    -> 捕获当前palette/QSS及Timeline/Preview可逆视觉状态
    -> 应用QPalette -> 替换QSS -> 应用Timeline token -> 应用Preview token
    -> 所有必要sink成功后才提交唯一theme_light_active truth
```

任何sink的应用异常都必须按反向顺序恢复所有已触及的Preview、Timeline、QSS与palette，且不得提交目标truth；恢复成功后原样重新抛出该异常，不能降级为`False`、吞掉或自动重试。参与此foundation的私有sink必须能对同一GUI调用内捕获的状态作无异常恢复；不能满足该可逆条件的sink不得加入固定集合。`False`前置失败和幂等`True`都不得开始部分写入。不存在worker、QThread、QTimer、事件轮询、阻塞循环、文件I/O、网络或`QSettings`；跨GUI thread调用、token/sink协议违约及未知异常原样暴露。

`tests/ui/test_qt_semantic_theme.py`现以真实PySide6 offscreen覆盖两表闭合、实际小字号文字组合的内部4.5:1对比回归、显式初始值、幂等、严格False、跨线程/协议异常、完整palette/QSS、每一步失败逆序回滚、Scene/Preview原地更新与视频pixmap不变；同一文件还用同一真实owner定向注入native port和fresh interaction adapter，确认提交后的getter投影与不直写QAction。`test_qt_timeline_viewer.py`、`test_qt_preview.py`和`test_timeline_view_model.py`回归证明既有交互、构造兼容及`ClipView.color`/`_clip_color()`输出不变。当前没有真实product composition或正式产品入口，不创建或要求运行临时人工harness；semantic theme视觉人工验收延期至首次真实产品入口接线，Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险。这些后续接线不在本批声明完成。

### 4.10 v0.12.2 E2b2d2c3d1：Private Product Menu / Toolbar Command Surface Foundation（实现与自动测试完成；人工产品验收延期）

`src/movix/ui/qt/product_commands.py`新增私有`_QtProductCommandSurface`。它一次接收既有`_QtProductShellWindow`和既有`_QtCommandActionRegistry`；Shell仅经私有`_command_surface_hosts()`给出自身既定的Menu Bar与Global Toolbar host。surface只把`registry.action_for(CommandId)`返回的同一`QAction`引用加入QMenu/QToolBar，绝不创建平行命令QAction、`QShortcut`、`QActionGroup`、trigger callback、Router invocation或第二条dispatch链。registry继续是所有命令QAction的parent和唯一状态投影owner。

当前真实矩阵固定为：File含New、Open、Close、分隔、Save、Save As、分隔、Export MP4、分隔、Exit；Edit含Undo、Redo、分隔、Split、Delete；View含Media Panel、分隔、Theme子菜单（Light、Dark）；Playback含Play/Pause、Go to Beginning；Help含About。Global Toolbar只含New、Open、分隔、Undo、Redo、分隔、Save、分隔、Export MP4。Toolbar继续复用Shell的同一host，因此保持不可移动、不可浮动且只允许顶部区域。

总体线框中的Import尚没有`media.import` CommandId；本批明确不显示Import，也不显示Open Recent、zoom、frame-step、Preferences、Diagnostics、Open Log Folder、Relink、Properties或任何Canvas入口。`PLAYBACK_RETRY`和`EXPORT_START/CANCEL/RETRY/OPEN_OUTPUT`仍只属于局部Preview/Export surface，不进入全局菜单或Toolbar。Light/Dark不使用额外`QActionGroup`，checked继续只来自fresh registry snapshot。

`close()`幂等地移除本surface建立的顶级菜单、submenu/separator/action引用与Toolbar引用；它不关闭或重设registry，不改变registry-owned QAction parent，不关闭window、bridge、Router或任何pipeline，也不触发命令。真实PySide6 offscreen测试覆盖完整菜单/Toolbar顺序、逐对象identity/owner、snapshot属性同步、触发次数、排除入口、Toolbar限制与幂等拆除。当前没有真实product composition或正式产品入口，菜单、工具栏与快捷键人工产品验收延期至首次真实产品入口接线；本批不声明composition、E、v0.12.2或v0.12完成。

### 4.11 v0.12.2 E2b2d2c3e1：最小 Canvas / Export Composition Boundary（契约设计完成，前三批私有foundation已实现；E2b2d2c3e2c2 Panel action adapter实现完成）

本节只为正式 Product composition 锁定一条最小、单向的导出路径：

```text
Qt Canvas selection intent
    -> app-owned Canvas session truth
    -> CommandInteractionContext.canvas_preset_selected
    -> Router EXPORT_START gate
    -> private CommandExportPort adapter
    -> ExportCoordinator
```

它不授权完整 Canvas Preview、视频合成、crop/position/scale、任意分辨率、多 Canvas、Canvas Project JSON、QSettings、Timeline playhead、缩略图、runtime factory、QMainWindow入口、feedback/status或旧`QtExportController`重构。它属于 v0.12.2 Product composition 的前置最小 foundation，不代表进入或完成 v0.12.3；Canvas-aware Preview 与共同 fit/center/black 像素语义仍是 v0.12.3 范围。

**Canvas truth 与 identity。** 第一实现批在`src/movix/app/_canvas_session.py`建立私有、平台无关的`_CanvasSessionState`；该模块只依赖标准库，不进入`movix.app.__all__`或API地图。候选私有形状固定为一个严格的`_CanvasPreset(str, Enum)`，且闭合集合只有`LANDSCAPE="landscape"`和`PORTRAIT="portrait"`；一个不可变`_CanvasSessionSnapshot(session_id, selected_preset)`；以及`activate_ready_session(*, session_id)`、`select(*, session_id, preset)`、`observe(*, session_id)`与`clear_session(*, session_id)`。名称可在实现前按既有私有命名复核后微调，但不得改变这些职责、数据边界或集合。

`session_id`必须是非空字符串，`preset`必须是准确的`_CanvasPreset`而不是字符串、`ExportPresetId`、编码 profile、QComboBox itemData或任意duck type。`select()`和`clear_session()`遇到没有当前 Canvas session 或session不匹配时必须以私有stale-session错误拒绝且不修改状态；`observe()`只读，精确匹配时返回不可变snapshot，不匹配或无session时返回`None`，供interaction统一投影为`False`。新 READY session 的`activate_ready_session()`创建`selected_preset=None`的新state；同一session的重复激活只能幂等，新的READY session可以原子替换旧session state，绝不复制旧选择。当前没有消费者需要比较 Canvas 内部更新顺序，因此本最小state**不增加revision**；未来只有出现独立的Canvas observation/stale consumer时才可另行授权增加。

**E2b2d2c3e2a/E2b2d2c3e2b/E2b2d2c3e2c2 实施状态。** `src/movix/app/_canvas_session.py`已落实私有state、严格identity/preset校验、不可变snapshot与stale-session拒绝；`src/movix/ui/qt/_product_export.py`已落实不持有Qt对象的private adapter及一次性严格product observation，`src/movix/app/_command_context.py`已落实同session preview/export tuple binding；`src/movix/ui/qt/product_export_panel.py`与`ExportPanel`私有seam已落实owner-first Canvas事务、registry QAction逐对象复用、任务投影、exclusive binding、幂等close和跨session复用。它们仍未接入interaction provider、Router产品composition或真实产品入口；composition与唯一50 ms observation pump仍须单独授权。

Canvas identity只表达横/竖画布语义，与codec、container、provider、H.264/AAC profile和当前1080p实现解耦。它不保存Project或`DocumentState`副本、QWidget/QComboBox、`ExportCoordinator`、`CommandStateSnapshot`、编码profile/provider、target path、导出job状态或receipt。Canvas选择不写入Project JSON、不进入editing history、不改变`DocumentSession` dirty、不是DocumentSession child，也不进入`export -> preview -> editing/document release`关闭顺序；不得从素材方向、窗口比例、文件名或旧export request猜测默认值。

**Command-state边界。** `CommandInteractionContext`、`CommandState`、`CommandStateSnapshot`与`ExportStartCommandPayload`均保持现有公开字段和签名不变；绝不把具体Canvas identity放入其中。future interaction provider只能读取“Canvas snapshot的session与当前active document精确匹配，且`selected_preset is not None`”，否则`canvas_preset_selected=False`。因此Landscape切换到Portrait时bool保持`True`是合法且不会仅为传递preset而扩大command-state语义；command-state只拥有Export Start gate，不承担preset传输。

**唯一 Canvas 到 export 映射。** 映射只存在于后述private adapter的一个总映射表，且必须完整、显式、无fallback：

```text
Canvas LANDSCAPE -> ExportPresetId.LANDSCAPE_1080P_V0_1
Canvas PORTRAIT  -> ExportPresetId.PORTRAIT_1080P_V0_1
```

`CommandRouter`、Canvas owner、`ExportCoordinator`、QComboBox读取、`ExportStartCommandPayload`和`CommandStateCoordinator`都不得进行此映射。通常未选Canvas由Router的fresh gate以`canvas_unselected`拒绝，port不会被调用；如果同一精确Canvas session在Snapshot B后到adapter调用前变成`selected_preset=None`，adapter返回可映射的`CommandOwnerError(owner="export", code="canvas_unselected", phase="start")`且不调用coordinator。缺少Canvas snapshot、snapshot session与adapter session不一致的stale值、非`_CanvasPreset`值或不完整映射表都是composition contract violation，必须以`TypeError`/`ValueError`原样暴露，不能伪装成Router拒绝或选择一个默认preset。未知程序异常同样原样传播。

**private `CommandExportPort` adapter。** concrete adapter已放在私有Qt product-composition leaf `src/movix/ui/qt/_product_export.py`，而非`command_router.py`或`command_state.py`；它依赖app公开窄类型、private Canvas state和具体`ExportCoordinator`，但不持有QWidget、QComboBox、PyAV或Router。此位置保持`movix.app`的纯Python Router/command-state不依赖具体export类型，同时允许现有`movix.ui.qt -> movix.app/movix.export`方向；`movix.export`绝不反向依赖app。`_CommandExportAdapter(session_id, project_id, timeline_id, coordinator, canvas_state)`在构造时锁定三项精确identity，provider在binding/resolve时再次对当前DocumentSession核对。

它的唯一职责固定为：

1. 包装精确同session的`ExportCoordinator`，通过`session_id/project_id/timeline_id`满足现有`CommandExportPort`；
2. `observe()`逐次读取同一真实coordinator，不缓存或伪造state/request/receipt；active、retry和completed-output三种观察互斥。只有`PREFLIGHT/RUNNING/CANCELLING`的真实active job产生`active_job_id`，只有`ERROR/CANCELLED`且有冻结`last_request`才产生retry identity；`output_path`只在`COMPLETED`且success receipt的job/target与state精确匹配时产生，并且其路径值必须已经是规范绝对`Path`的字符串表示。adapter只验证该既有值，绝不依据cwd解析、补全、转换或修复；相对路径、非规范路径或与completed receipt/target不匹配的路径均为composition/port contract violation，原样暴露且不产生`OPEN_OUTPUT` effect；
3. `start()`仅在调用瞬间读取同一Canvas state、执行上述唯一映射，再以Router payload给出的`target/replace_existing`调用`ExportCoordinator.start()`；
4. `cancel()`与`retry()`只委托同一coordinator。retry只复用coordinator冻结的`last_request`，**不重新读取Canvas**；
5. 将已知`ExportCoordinatorError`、已知即时preflight `ExportError`及上述明确的Canvas-unselected竞态转换为`CommandOwnerError(owner="export", ...)`；返回错误的owner不为`export`、端口/状态/receipt协议违约以及未知异常均原样传播；
6. adapter绝不自行`close()` coordinator。`ExportCoordinator`本身才是`DocumentSession` attached export child；adapter仅是Router owner wrapper，不拥有document child生命周期。

`observe()`的已实现投影矩阵为：

| coordinator status | active | cancel | retry | output |
| --- | --- | --- | --- | --- |
| `IDLE/CLOSED` | None | False | None | None |
| `PREFLIGHT/RUNNING` | 当前job | True | None | None |
| `CANCELLING` | 当前job | False | None | None |
| `ERROR/CANCELLED` | None | False | 仅同一冻结request的job | None |
| `COMPLETED` | None | False | None | 仅state/receipt job与规范绝对target完全一致时的原字符串 |

adapter在每次观察中只通过coordinator公开属性进行有界前后语义状态复核，稳定性key准确为`status/job_id/target_path/error`，明确排除RUNNING期间可持续推进的`progress`；因此合法progress更新不会耗尽复核或被误判为协议失败，而job、status、target或error真正变化时仍会重新读取，持续不一致则明确拒绝。实现不读取私有锁或建立第二份export truth；active、retry与output由既有DTO和上述分支保持互斥。

错误映射必须精确且只包含以下三类：

- `ExportCoordinatorError`映射为`owner="export"`、`code=error.code.value`、`message=error.message`、`phase`为当前操作名`"start"`/`"cancel"`/`"retry"`、`details=()`；
- `start()`同步返回的即时`ExportState(status=ERROR, error=ExportError)`映射为`owner="export"`、`code=error.code`、`message=error.message`、`phase=error.phase`、`details=error.details`；`path/entity_id/diagnostics/retryable`不复制到`CommandOwnerError`，完整export truth仍只保留在coordinator；
- 调用瞬间精确Canvas snapshot存在但`selected_preset is None`映射为`owner="export"`、`code="canvas_unselected"`、`phase="start"`、`details=()`；message只作诊断呈现，不参与恢复判断。

Canvas snapshot缺失或session不匹配、非法preset/mapping、非法state/request/receipt/path形状属于composition/port contract violation，继续以`TypeError`/`ValueError`原样暴露。除此之外的非`ExportCoordinatorError`异常、未知程序异常和协议违约均不得被宽泛捕获或包装；adapter不得从英文message反推code、phase或恢复行为。

**runtime handoff与绑定。** `_SessionRuntimeBundle.export`现已扩展为同session private `CommandExportPort | None`引用，没有改为具体export state或第二套document truth。private `_bind_runtime()`只允许当前精确READY document，重新读取DocumentSession并核对session/project/timeline、active Project与TimelineEditSession；完整preview/export tuple全部通过后才提交引用。同一tuple重复binding幂等，替换、解绑、跨identity及export-only bundle均拒绝；既有preview-only bundle只允许补齐同一preview对应的export。Router返回的fresh READY结果仍只是不带写权限的候选触发：未来composition在写入任何Canvas truth前，必须重新读取当前`DocumentSession`并确认binding资格。

`_CanvasSessionState.activate_ready_session()`本身不读取或反向依赖`DocumentSession`；只有完成上述freshness校验的composition才有权调用它。尚未发布的preview/coordinator/adapter是可清理的staged本地资源，与session-bound Canvas truth的正式activation严格区分。正式composition固定按以下顺序串行提交：

```text
收到Router返回的READY候选结果
    -> 重新读取并验证当前精确READY identity及provider binding资格
    -> 为该精确session activate或幂等确认Canvas truth（新session初值None）
    -> staged创建并完整预校验preview、ExportCoordinator与adapter
    -> DocumentSession.attach_child_coordinators(export=coordinator, preview=preview)
    -> provider一次性绑定同session preview/export
    -> 发布bundle中的同sessionruntime引用
    -> bridge.refresh()自然读取attach后的state_revision
```

export binding只允许`None ->` 精确同session adapter；对同一对象重复binding幂等，禁止替换、解绑、跨session或跨Project/Timeline绑定。为避免半发布，provider必须先校验完整preview/export tuple再提交其bundle引用；SAVING期间保留完全相同对象，OPENING/CLOSING partial lifecycle保留旧bundle，只有NO_DOCUMENT/CLOSED才丢引用。`attach_child_coordinators()`对重复注册仍沿用既有拒绝规则，幂等只适用于同一对象的provider binding。

freshness确认并完成Canvas activation后，如staged创建、完整预校验或attach前失败，composition只清理尚未attach的本地preview/coordinator/adapter资源；Canvas truth因仍准确属于当前READY session而保留。attach后若出现binding违约，provider或composition不得解绑、替换、补attach或自行关闭已经attached的child，也不得发布不一致bundle；`DocumentSession`继续按既有close/switch/exit continuation关闭并重试已attached child。adapter没有独立close步骤。provider不得创建`ExportCoordinator`、backend、worker或执行I/O；这些资源只能由Router返回后的composition staged path创建。

**ExportPanel的唯一产品迁移路径。** 当前`ExportPanel + QtExportController` direct-start是既有example/非产品路径；产品composition不得实例化`QtExportController`，因为它既从QComboBox读取`ExportPresetId`又在`close()`中自行关闭coordinator，分别绕过Canvas truth/Router和DocumentSession close authority。现已由私有Product ExportPanel adapter提供对同一Panel的exclusive/reversible接管能力，但尚未进入产品composition：Canvas控件只发送`LANDSCAPE/PORTRAIT`语义selection intent，成功提交到Canvas owner后才反映为控件选择；不读取或传递现有`selected_preset_id`/itemData作为产品真相。

该adapter采用唯一的产品处理：隐藏legacy Browse按钮；保留只读target字段但仅投影真实coordinator state/receipt中的已接受target，绝不作为输入或Start gate；保留Start、Cancel、Retry、Open Output按钮但分别复用registry-owned `EXPORT_START`、`EXPORT_CANCEL`、`EXPORT_RETRY`、`EXPORT_OPEN_OUTPUT` QAction/同一dispatch链。Start以`None`进入既有Router typed `EXPORT_TARGET` dialog和overwrite transaction，开始时绝不读取QComboBox或target field；Panel只投影真实`ExportCoordinator`状态，不建立第二个callback bus。旧controller可继续服务现有example，不能进入Product composition。

**E2b2d2c3e2c1 Product Canvas / ExportPanel Action Adapter Contract。** E2b2d2c3e2c1先锁定本段私有Qt契约，E2b2d2c3e2c2现已按契约完成Python实现与测试，但不授权产品接线。owner module固定为私有`src/movix/ui/qt/product_export_panel.py`，类名为`_QtProductExportPanelAdapter`；它不进入`movix.ui.qt.__all__`。该adapter按一个document session绑定，构造时必须同时接收并核对exact `session_id/project_id/timeline_id`、同session `_CommandExportAdapter`、同一`_CanvasSessionState`、一个既有`ExportPanel`、应用生命周期内既有`_QtCommandActionRegistry`与既有`_QtCommandDispatchBridge`。具体coordinator不作为第二个可替换依赖传入；Panel observation只能通过同一个`_CommandExportAdapter`的私有只读product observation seam抵达其已经包装的同一真实coordinator，从结构上排除“Router adapter一个coordinator、Panel另一个coordinator”。

为使Panel取得target/progress/error/receipt与冻结Canvas而不复制映射，`_product_export.py`现已增加一个最小私有只读observation seam。该seam复用现有`_read_coherent_state()`、`_CANVAS_EXPORT_PRESETS`和exact adapter identity，返回一次性的不可变product observation；它不是缓存、owner DTO或公共API。观察包含同一轮稳定读取的真实`ExportState`、匹配的`ExportBackendRequest | None`、匹配的`ExportReceipt | None`、当前exact Canvas snapshot，以及从冻结request的真实`last_request.plan.preset.id`推导出的`job_canvas | None`。反向显示没有建立第二张表：只在`_CANVAS_EXPORT_PRESETS`中要求preset value恰好匹配一次；零个或多个匹配均为composition contract violation。Panel adapter不访问coordinator私有锁，也不保存跨刷新轮次的state/request/receipt副本。

**Canvas控件与owner-first选择事务。** 产品模式复用`ExportPanel`现有同一个QComboBox，但不调用或读取`selected_preset_id`、`set_selected_preset()`、`currentData()`、`itemData()`，也不构造或接收`ExportPresetId`。这是v0.12.2在v0.12.3 Preview header selector尚未授权前的唯一临时Qt Canvas入口；当前不得同时创建第二个Preview selector。未来控件位置迁移仍必须绑定同一Canvas owner并另行授权，不得让两个控件同时可写。产品模式只按封闭的三个可见row处理：placeholder、Landscape、Portrait；row到semantic intent的局部表只产生准确的`_CanvasPreset.LANDSCAPE`或`_CanvasPreset.PORTRAIT`，不是Canvas到export映射。只订阅用户`activated(int)`；由owner投影导致的index变化始终使用`QSignalBlocker`，不得反向形成intent。

一次用户选择的顺序固定为：

```text
收到用户activated(row)
    -> 读取exact session的当前Canvas snapshot
    -> 先用signal blocker恢复该权威snapshot对应row
    -> placeholder：不调用select、不清除、不fallback，事务结束
    -> Landscape/Portrait：构造准确semantic preset
    -> _CanvasSessionState.select(session_id=exact session, preset=semantic)
    -> 校验返回snapshot类型、session和preset均精确匹配
    -> 用signal blocker提交返回snapshot对应的最终控件row
    -> 恰好调用一次既有bridge.refresh()
```

新READY session第一次绑定/刷新时必须从owner的`selected_preset=None`投影placeholder，不能因QComboBox当前index、legacy itemData、上一session选择或窗口状态猜默认值。用户从Landscape/Portrait选择placeholder只恢复当前权威selection，不能形成未经授权的deselect。重复选择同一semantic值仍是owner的幂等`select()`；若Qt实际发送该`activated`事件，成功后仍执行一次fresh `bridge.refresh()`。初次`None -> selected`必须使Export Start gate和registry QAction立即吸收fresh projection；Landscape与Portrait互切即使`canvas_preset_selected`仍为True、`command_revision`因语义key不变而保持，也必须完成同一次refresh，不能伪造revision。

adapter在调用owner前只接受exact enum和exact session。stale session、非法row/type、owner返回违约或`select()`抛出的未知异常都不得触发第二次Canvas mutation、不得dispatch命令，并在传播原异常前尽力重新读取同一exact session的权威snapshot恢复控件；若已无该session，保留最近一次已提交控件状态而不把placeholder写成新truth。既有真实`_CanvasSessionState.select()`对stale/type失败保持写入前原子拒绝；若未来owner在抛异常后改变truth即违反Canvas owner契约。`select()`成功是唯一Canvas commit point；其后的`bridge.refresh()`若失败，不得用旧值回滚已经提交的Canvas truth，而应重新投影当前owner并原样传播projection failure。Canvas变化始终不进入Project、history、dirty、payload或receipt。

**四个局部按钮只复用registry QAction。** adapter绑定时必须逐一取得并保存以下同一对象identity，不能按text/objectName反查，也不能创建平行QAction、QShortcut或callback command：

| Panel按钮 | 唯一QAction |
| --- | --- |
| Start | `registry.action_for(CommandId.EXPORT_START)` |
| Cancel | `registry.action_for(CommandId.EXPORT_CANCEL)` |
| Retry | `registry.action_for(CommandId.EXPORT_RETRY)` |
| Open Output | `registry.action_for(CommandId.EXPORT_OPEN_OUTPUT)` |

产品私有Panel seam在绑定期间临时移除这四个按钮既有`clicked -> *_requested.emit` legacy relay；adapter只建立`button.clicked -> exact QAction.trigger()`。因此产品按钮不会发送legacy Panel request signal，不直接调用`bridge.dispatch()`、Router、dialog port、coordinator、系统播放器或任何payload constructor。Start触发的是无payload `EXPORT_START` QAction，继续由registry -> bridge -> Router产生`EXPORT_TARGET` typed dialog并沿既有overwrite transaction执行；Panel和adapter不得构造`ExportStartCommandPayload`。Open Output同样只触发QAction，最终仍由Router `OPEN_OUTPUT` effect与既有shell result链执行，Panel不得读取系统播放器返回值或自行打开文件。

adapter订阅四个QAction各自的`changed`，并把action的`text/icon/visible/enabled/checkable/checked/toolTip/statusTip`逐字段镜像到对应按钮；初次绑定也立即执行同一投影。尤其按钮的visible/enabled/checked/reason没有任何ExportState fallback。当前四个action均为非checkable，Panel不得因此另算checked。`ExportPanel.set_export_state()`现有active/error规则在产品模式绝不触及四个按钮；对绑定中的Panel调用legacy `set_export_state()`、`set_selected_preset()`、`set_target_path()`或`set_input_error()`必须fail-fast，防止外部legacy writer竞争。未绑定private adapter时，这些公共方法、五个既有request signal及构造行为完全按legacy保持。

**Panel任务投影与当前/冻结Canvas。** 产品私有seam只更新非命令视图：只读target、progress、status、error、recovery、completed receipt摘要和单独的“导出启动时画布”只读label；它不得改变四个按钮，也不得按active/closed禁用当前Canvas QComboBox。当前Canvas始终由exact `_CanvasSessionState`投影到QComboBox，active job期间仍可切换。job Canvas只来自同一真实coordinator冻结的`last_request.plan.preset.id`，并只经`_CANVAS_EXPORT_PRESETS`的唯一反向匹配显示：

| coordinator/request事实 | 当前Canvas显示 | 导出启动时Canvas显示 |
| --- | --- | --- |
| 新session、IDLE、尚未形成request的同步preflight ERROR | 当前Canvas owner值或placeholder | `—` |
| PREFLIGHT/RUNNING/CANCELLING | 当前Canvas owner值，可继续变化 | 当前job immutable request的Canvas |
| ERROR/CANCELLED且存在retry request | 当前Canvas owner值，可继续变化 | frozen `last_request`的Canvas |
| retry后新job | 当前Canvas owner值 | 新job复用request中同一冻结Canvas，绝不重读当前Canvas |
| COMPLETED且receipt匹配 | 当前Canvas owner值 | completed request的冻结Canvas |
| CLOSED | 只作真实owner观察；通常由session teardown随后解绑 | `—` |

target字段永久read-only，产品模式隐藏Browse。显示值只能是`ExportState.target_path`的原字符串；`None`显示为空。不得从QLineEdit反向读取，不得用receipt补写不同target，不得依据cwd补全、resolve、normpath或改变大小写。active/retry/completed observation必须分别校验state与request/receipt的job、target、project、timeline契约；COMPLETED只有exact receipt匹配时才显示“已验证输出”摘要，摘要至少只投影receipt存在性与`output_size_bytes`，不把codec/provider变成Panel选择。progress只来自`ExportState.progress`，error/recovery只来自同一`ExportState.error`及既有稳定code映射；无匹配request/receipt、非法preset或identity违约时整次Panel projection必须在写Widget前失败，不能部分更新或回退当前Canvas。

**唯一异步刷新owner。** `_QtProductExportPanelAdapter`是被动adapter：没有QTimer、thread、worker、coordinator callback、event bus或轮询生命周期。未来Product composition必须拥有每个当前runtime唯一的50 ms Qt observation pump；同一时刻应用最多一个这类export pump。它从runtime发布开始到该runtime terminal teardown持续运行，即使ExportPanel隐藏也不停止。每tick固定先调用一次Panel adapter的只读owner projection，再调用一次既有`bridge.refresh()`，后者重新从同一`_CommandExportAdapter.observe()`生成active/retry/output command observation并投影registry QAction。worker可在两次读取间推进，因此单tick允许Panel至多落后一个pump周期；这只是同一coordinator的时间投影，不是第二份truth，下一tick必须收敛。Router fresh gate仍是按钮触发时的最终授权。

命令result链在Start/Cancel/Retry普通dispatch后已经先应用result snapshot；唯一pump继续负责progress、terminal、receipt及随后active/retry/output变化，不创建`EXPORT_JOB` continuation或第二个result pipeline。Panel adapter、legacy `QtExportController`和composition不得各自再建export timer；产品路径尤其禁止实例化`QtExportController`。pump不拥有coordinator close，停止pump也不等于job terminal或child closed。

**session binding、close与Panel复用。** Panel私有seam以adapter对象identity保存唯一binding token。一个Panel未释放旧token前，任何重复绑定（包括同对象再次bind）或第二个adapter都同步抛`RuntimeError`且零连接/Widget变化；不同Panel可以各自绑定，但Product Shell既有对象图只允许当前同一个ExportPanel。构造必须在任何Panel写入/连接前完成全部session/project/timeline、Canvas snapshot、command adapter、registry、bridge与四action identity校验，保证失败原子性。

`close()`必须存在并幂等。第一次close只做：标记本adapter closed，断开它建立的Canvas activated、四个button click与四个QAction changed连接，释放exact Panel binding token，并恢复Panel原有legacy click relay、Browse可见性及基于最后`export_state`的legacy control policy。它不清空selection、target、progress/error/receipt文字，不关闭或reset Panel，不关闭registry/bridge/Canvas state/coordinator/DocumentSession/QAction，不dispatch、不取消/等待active export，也不调用`QtExportController.close()`。adapter不是DocumentSession child；active export期间关闭它只移除UI projection，job继续由DocumentSession拥有的同一coordinator运行。

close后的显式refresh/select入口同步拒绝；已经排队但来自本adapter的Qt slot在closed guard下无副作用返回。composition必须在旧session terminal后、激活/绑定新session Panel adapter前先close旧adapter；旧adapter不得在新Canvas activation后再次投影共享Panel。释放后同一Panel可以绑定新session adapter；其首次owner projection把QComboBox投影为新session初值None，并从新coordinator IDLE清除旧任务视图。也可以在没有private adapter的情况下重新实例化legacy `QtExportController`，此时Panel五个public signal、itemData direct-start、legacy timer、public方法与controller的`close()`语义恢复原状；但Product composition永远不得选择该legacy路径。

**实际实现文件与测试边界。** E2b2d2c3e2c2只新增`product_export_panel.py`与聚焦测试，在`export_panel.py`加入上述exclusive/reversible私有seam，在`_product_export.py`加入复用现有coherent read与唯一mapping的私有product observation；没有修改`command_router.py`、`command_state.py`、`document_session.py`、`movix.export`、`export_controller.py`、example或任一package `__init__.py`。

实际自动矩阵覆盖：semantic Landscape/Portrait owner-first事务、初值None、placeholder禁止clear/fallback、stale/type/未知失败原子性与控件恢复、成功后exact一次fresh bridge/QAction刷新；四按钮与registry QAction逐对象identity、无payloadStart/dialog/overwrite链、Browse隐藏/read-only target、按钮只读QAction且ExportState不得覆盖；target/progress/error/receipt精确投影、当前Canvas与frozen job Canvas分离、active期间切换不改变request、retry不重读Canvas、Open Output只走Router effect；adapter零timer、close幂等/断连/依赖对象不关闭、active job不取消、同Panel重复binding拒绝、跨session复用及旧adapter隔离；既有`QtExportController`测试保持通过，三个package `__all__`仍分别为105/20/91且唯一。E2b2d2c3e2c2聚焦真实PySide6 6.11.1 offscreen测试为25 passed、0 skipped；指定Qt/Router组合为966 passed、0 skipped；`tests/ui`为467 passed、0 skipped；全量为2196 passed、0 skipped，退出码均为0。产品composition、唯一50 ms observation pump与v0.12.3能力均未实现。

## 5. 统一结果、错误与pending语义

router内部结构化映射固定为：

| 来源 | `CommandOwnerError.owner` | code/phase来源 |
| --- | --- | --- |
| stale、disabled、wrong payload、invalid continuation、owner缺失 | `router` | `command_state_stale`、fresh reason value、`command_payload_invalid`、`command_continuation_invalid`、`command_owner_unavailable` |
| `DocumentSessionError` | `document` | `error.code.value`与`error.phase`；storage failure当前也只从该document边界到达router |
| `CoreError` | `core` | `error.code.value`与Core path/details |
| `EditingError` | `editing` | `error.code` |
| `PlaybackError` | `preview` | `error.code`，phase使用`error.kind.value` |
| `CommandExportPort` | `export` | port返回的稳定code/phase/details |

`DocumentSessionError`固定映射为`code=error.code.value`、`message=error.message`、`phase=error.phase`。`details`先保留`error.details`；`error.cause_code`或`error.cause_path`非None时，再分别以稳定字符串pair `("cause_code", error.cause_code)`和`("cause_path", error.cause_path)`加入，最终仍由`CommandOwnerError`不变量规范排序。router不接收、保存或暴露原`ProjectStorageError`对象及其diagnostics；需要底层诊断时由DocumentSession异常链的`__cause__`保留。

本文历史 mapping 不承载 Project Format。Accepted 目标中的 `ProjectFormatError` 只按 Workspace Contract §27 映射为 `CommandOwnerError(owner="project_format", code=error.code.value)`；`project_format_*` code 不得落入旧 `core`、`document` 或 `project_storage` 行，也不得新增直接 lifecycle-error carrier。当前源码已按 §27 完成闭集接线；该历史文档不再拥有该决定。

`EditingError`固定映射`code=error.code`、`message=error.message`、`phase=None`、`details=()`。`CoreError`固定映射`code=error.code.value`、`message=error.message`、`phase=error.path`（缺失时为None）和原`error.details`，不自动加入`entity_id`。因`CommandOwnerError.details`只接受字符串pair，Core details中的字符串值保持原值，其他合法JSON值使用`json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)`转换为稳定紧凑JSON；最终pair顺序仍由`CommandOwnerError`不变量规范化。router不得从message反推code、phase、entity或恢复行为。

`CommandRouter`不导入或捕获`ProjectStorageError`，不依赖也不直接调用`ProjectStoragePort`。所有document owner route只调用`DocumentSession`并只处理`DocumentSessionError`，再映射为`CommandOwnerError(owner="document", ...)`。New/Open/Save/Save As都依赖[Document Lifecycle](DOCUMENT_LIFECYCLE_V0_1.md)第12节统一后的边界；Router没有独立storage恢复分支。

DocumentSession四个storage入口已由D2b2c0b完成转换与测试迁移；`DocumentSessionError`是DocumentSession当前统一的结构化业务异常出口，也是`CommandRouter`唯一需要捕获和映射的document/storage结构化失败类型。D2b2c1a已按该边界实现Save/Save As，D2b2c1b1又实现New/Open，D2b2d1实现Close，D2b2d2a实现Exit普通dispatch，D2b2d2b实现Exit continuation，并继续固定字段映射与Snapshot C；调用方错误、非法owner返回类型、未知异常及post-handler projection失败仍原样传播。Router没有独立storage恢复分支。

不得解析英文message选择恢复流程。已知owner错误返回`OWNER_ERROR`；`DocumentSessionErrorCode.CHILD_CLOSE_PENDING`以及返回后仍处于OPENING/CLOSING的retry-safe child失败改为`PENDING`并保留映射后的error，因为公开恢复入口是continuation而不是重新调用原始owner方法。Export Start/Cancel/Retry成功提交异步job后也返回`PENDING/EXPORT_JOB`，但没有router continuation token；E只观察export state，不轮询`continue_pending()`。

Save/Save As作为dirty父命令的子步骤成功时，router不得在同一次dispatch继续New/Open/Close/Exit。它返回`PENDING/REINVOKE_COMMAND`且无token；E必须从最新Snapshot创建新的普通invocation，重新走全部gate。普通owner成功返回`EXECUTED`。Application Exit真正到达`CLOSED`后返回`EFFECT_REQUIRED/CLOSE_APPLICATION`，让E关闭窗口；router本身不操作窗口。

## 6. 28条固定route矩阵

“fresh target”均指第4节第二次gate后的owner和Core派生值。`None`表示无payload；表中“拒绝”始终返回最新Snapshot且无handler side effect。

| CommandId | visibility与允许payload | fresh target与owner handler | 成功、dialog、拒绝与pending |
| --- | --- | --- | --- |
| `document.new` | visible；`None/NewProjectCommandPayload/SaveAsCommandPayload/CommandDialogCancelledPayload` | current `DocumentSession`；由fresh规范target basename去除最终大小写不敏感`.movix`派生非空`project_name`后构造`NewProjectRequest`，dirty SAVE子步骤调用fresh Save/Save As | None先请求New target；dirty再请求Save/Discard decision，所有dialog cancel只用cancel payload；Discard才传`discard_dirty=True`；Save成功要求fresh reinvoke；switch child pending使用DOCUMENT_SWITCH token |
| `document.open` | visible；`None/OpenProjectCommandPayload/SaveAsCommandPayload/CommandDialogCancelledPayload` | current `DocumentSession.open_project()`；path只来自typed payload | None先请求Open path；dirty处理同New；Open pending/失败不得替换旧active或重读candidate |
| `document.open_recent` | hidden；任意payload都不执行 | 无handler | 始终`feature_unavailable`；不提前实现recent provider |
| `document.close` | visible；`None/CloseProjectCommandPayload/SaveAsCommandPayload/CommandDialogCancelledPayload` | current `DocumentSession.close_project()`；dirty SAVE子步骤调用Save/Save As | clean直接Close；dirty请求Save/Discard，取消只用cancel payload；Save后fresh reinvoke；child pending使用CLOSE_PROJECT token |
| `document.save` | visible；`None/SaveAsCommandPayload/CommandDialogCancelledPayload` | fresh source kind；CANONICAL调用`save_project()`，LEGACY/RECOVERED调用`save_project_as()` | canonical dirty executed；legacy/recovered先请求Save As，绝不覆盖source；clean/disabled不调用owner |
| `document.save_as` | visible；`None/SaveAsCommandPayload/CommandDialogCancelledPayload` | current `DocumentSession.save_project_as()` | None请求Save As target；source revision变化重新请求；成功executed |
| `application.exit` | visible；`None/ExitApplicationCommandPayload/SaveAsCommandPayload/CommandDialogCancelledPayload` | current `DocumentSession.exit_application()`及相应continuation | fresh active export先请求WAIT/CANCEL，dirty再请求Save/Discard，任一dialog取消只用cancel payload；Save后fresh reinvoke；CLOSING使用EXIT_APPLICATION token；CLOSED返回Close Application effect |
| `edit.undo` | visible；只允许None | current `TimelineEditCoordinator.undo()`，且其editing session必须是DocumentSession唯一session | accepted后post-project；rejected `EditingError/CoreError`结构化映射 |
| `edit.redo` | visible；只允许None | current `TimelineEditCoordinator.redo()` | 同Undo |
| `edit.split` | visible；只允许None | 从fresh selection取得当前Timeline item并由Core重新查link；时间只取fresh preview `video_time`，严格复核内部区间，再发`SplitClipIntent(selected_member_id, at)`给current coordinator | stale/missing/range边界或外部为`no_selection`且不调用owner；accepted后preview由同一coordinator刷新 |
| `edit.delete` | visible；只允许None | 从fresh selection和Core重新查link，再发`DeleteClipIntent(selected_member_id)`；Qt不提交partner/canonical target | stale/missing为`no_selection`；accepted后linked关系仍由editing/Core原子处理 |
| `view.media_panel` | visible；只允许None | fresh `interaction.media_panel_visible` | 返回`SET_MEDIA_PANEL_VISIBLE` effect，target为fresh值取反；router不改Qt布局 |
| `view.timeline_zoom_in` | hidden；任意payload都不执行 | 无handler | 始终`feature_unavailable` |
| `view.timeline_zoom_out` | hidden；任意payload都不执行 | 无handler | 始终`feature_unavailable` |
| `view.timeline_zoom_reset` | hidden；任意payload都不执行 | 无handler | 始终`feature_unavailable` |
| `view.theme_light` | visible；只允许None | 无业务owner | 返回`ACTIVATE_LIGHT_THEME` effect；不改Project/dirty |
| `view.theme_dark` | visible；只允许None | 无业务owner | 返回`ACTIVATE_DARK_THEME` effect；不改Project/dirty |
| `playback.toggle` | visible；只允许None | fresh `AVPreviewCoordinator.state.requested_playing`；True调用`pause()`，False调用`play()` | ENDED由fresh `play()`从0重启；返回ERROR state时映射preview owner error |
| `playback.begin` | visible；只允许None | fresh preview调用`seek(Time.zero())` | 保持既有Go to Beginning语义，不新增frame-step |
| `playback.previous_frame` | hidden；任意payload都不执行 | 无handler | 始终`feature_unavailable` |
| `playback.next_frame` | hidden；任意payload都不执行 | 无handler | 始终`feature_unavailable` |
| `playback.retry` | visible；只允许None | fresh preview调用`retry()` | 非ERROR由state gate拒绝；retry仍ERROR时映射fresh `PlaybackError` |
| `export.open_panel` | visible；只允许None | fresh `interaction.export_panel_visible` | 返回`SET_EXPORT_PANEL_VISIBLE` effect，关闭Panel不取消job |
| `export.start` | visible；`None/ExportStartCommandPayload/CommandDialogCancelledPayload` | fresh session-bound `CommandExportPort.start()`；port在调用瞬间从app-owned canvas truth读取preset，payload只提供target/replace | None请求Export target/replace流程；active/empty/canvas gate失败不调用port；成功提交返回`PENDING/EXPORT_JOB` |
| `export.cancel` | visible；只允许None | fresh port重新读取真实active job后`cancel()` | 只发送协作cancel；成功通常仍active/CANCELLING，返回`PENDING/EXPORT_JOB` |
| `export.retry` | visible；只允许None | fresh port重新读取真实frozen last request后`retry()` | 不接受Qt job/request；成功新job返回`PENDING/EXPORT_JOB` |
| `export.open_output` | visible；只允许None | fresh `port.observe().output_path`，该值必须来自与COMPLETED state匹配的receipt，且已经是规范绝对`Path`的字符串表示 | router只将既有路径值作为`Path`验证，不得依据cwd对相对/非规范值解析、补全、作语义转换或修复；绝不接受Qt提交path，output变化会先触发stale；相对、非规范或receipt/target不匹配路径均为composition violation，不生成effect |
| `help.about` | visible；只允许None | 无业务owner | 返回`SHOW_ABOUT` effect；真实窗口属于E |

Panel/theme/About/Open Output是typed shell effect而不是Qt callback port；E2b2d2b已实现其私有typed port、post-effect snapshot与failure foundation，但没有native Widget/platform adapter或产品接线。expected shell failure只影响未来shell反馈，不回写Project、router或owner成功状态；协议违约和未知异常不伪造为反馈。所有hidden或fresh disabled命令，包括shortcut强行dispatch，都不得调用任何owner或生成业务effect。

## 7. Dialog两阶段、dirty顺序与cancel

E每次收到`DIALOG_REQUIRED`后必须先把app interaction的`modal_active`置为True并project；dialog关闭后置回False，再取得最新Snapshot并创建**新的**`CommandInvocation`。modal开/关通常都会推进`command_revision`，所以绝不复用首次invocation、旧session/command revision或伪造“当前Snapshot”。native target dialog和随后existing-target确认若是两个modal，每次关闭后都遵守同一规则；最终payload只携带用户纯输入和明确replace intent。

E2b2c2已在私有`src/movix/ui/qt/command_dialogs.py`落实上述原生输入边界：New/Save As复用公开`SaveAsProjectRequest`进行无I/O的`.movix`文件名规范化，Export只做局部纯`.mp4`规范化；三个save dialog均禁用`QFileDialog`内置overwrite确认，目标存在检查和第二个明确确认仍只由既有driver发起。所有native method在一次调用内尽力恢复原content focus；它不检查目标存在性、不执行shell effect，也不改变Router或transaction语义。

固定流程如下：

1. **New**：首次None请求target；用户取消统一提交`CommandDialogCancelledPayload`并返回`DIALOG_CANCELLED`。target/replace payload通过fresh gate后，router从规范target派生`project_name`；无active或clean document直接New，此时携带dirty pair属于wrong payload。fresh dirty且没有decision时请求`DOCUMENT_DIRTY`，dirty revision不匹配时重新请求；Discard调用New的`discard_dirty=True`，Save只保存当前document并返回REINVOKE；LEGACY/RECOVERED的Save先请求Save As，Save As成功后仍只返回REINVOKE。重新New时保留用户target可以，但dirty decision必须清空并重新preflight。
2. **Open**：先选path，再按与New相同的dirty顺序；Open失败/取消保持current Project。Save成功后的fresh reinvoke不得复活旧command revision，也不得让Open重新使用DocumentSession已pending的candidate；只有原Open真正进入OPENING后才使用owner continuation。
3. **Save / Save As**：dirty CANONICAL Save直接执行；dirty LEGACY/RECOVERED Save请求Save As。直接Save As无论clean/dirty都先请求target/replace；`source_project_revision`不匹配时重新请求，不执行旧payload。任何target/replace cancel无副作用。
4. **Close**：clean直接Close且携带dirty payload属于wrong payload；dirty缺少decision时请求`DOCUMENT_DIRTY`，revision不匹配时重新请求，只接受Save/Discard。Discard调用`close_project(discard_dirty=True)`；Save或Save As成功只返回REINVOKE，E以fresh invocation再次Close；dialog取消统一用cancel payload，保存失败/取消都不Close。
5. **Exit**：若fresh export active，先请求`EXIT_EXPORT`，选择WAIT或CANCEL时payload同时回传该job identity；取消dialog统一用cancel payload并返回编辑。随后若dirty再请求Save/Discard；clean时携带dirty pair属于wrong payload，dirty缺少decision或revision不匹配时请求/重新请求`DOCUMENT_DIRTY`。只有所有fresh选择齐全时才构造`ExitApplicationRequest`；只有Discard向DocumentSession传`discard_dirty=True`，dirty gate通过前DocumentSession不会发送export cancel。Save/Save As成功只返回REINVOKE，并且若export仍active必须重新确认其fresh identity。WAIT/CANCEL都不调用`wait_for_terminal()`；窗口保持可见直到continuation到达CLOSED。
6. **Export Start**：先请求target；E只负责选择绝对`.mp4`路径、检查existing target并取得明确replace确认。第二阶段payload不含preset；port从app-owned current canvas truth重新读取。dialog期间active job、session、Timeline或canvas gate变化时，fresh state会stale/disabled，或port最终preflight返回结构化拒绝，不能按旧状态start。

`CommandDialogCancelledPayload`经过Snapshot A stale检查及dialog kind/CommandId映射校验后直接返回`DIALOG_CANCELLED`与A；它是`DOCUMENT_DIRTY`、`EXIT_EXPORT`、target/path和overwrite取消的唯一表示，不执行第二次gate，不调用owner，不安装continuation，也不改变Project/history/dirty/preview/export。router不保存通用dialog stack、任意步骤图或payload字典。

## 8. Pending continuation与purpose隔离

router只为已经进入DocumentSession OPENING/CLOSING的三个owner continuation安装opaque token：

- New/Open -> `DOCUMENT_SWITCH` -> `continue_document_switch()`；
- Close -> `CLOSE_PROJECT` -> `continue_close_project()`；
- Exit -> `EXIT_APPLICATION` -> `continue_exit_application()`。

token由router在确认owner已经进入pending后用标准库`uuid4().hex`生成；必须非空、实例内唯一、调用方不能指定或复用。它与exact CommandId、初始session identity和purpose绑定；New与Open虽然共享owner方法，token仍绑定各自CommandId，不能互换。一个token不能用于Close/Exit交叉，也不能用于第二个document session；同一DocumentSession operation最多存在一个live document token。`continue_pending()`每次重新取得fresh context和Snapshot，只做stale、token、CommandId和purpose复核，不把global command enabled当作授权；owner返回仍OPENING/CLOSING或`CHILD_CLOSE_PENDING`时保留同一token，成功到READY/NO_DOCUMENT/CLOSED后消费。失败、stale和cross-purpose不调用错误continuation；stale不消费合法token，允许调用方以最新identity重试。

`REINVOKE_COMMAND`和`EXPORT_JOB`是结果中的明确后续动作，不创建token：前者要求E调用普通`dispatch()`并重新走global command state，后者只要求E观察ExportCoordinator状态。这样Save后Close/Exit、New/Open switch continuation、Close continuation与Exit continuation不会共用一套通用状态机，也不会串线。

## 9. Truth owner与模块依赖边界

| 能力 | D2真实owner/依赖 | router职责 | 禁止 |
| --- | --- | --- | --- |
| document lifecycle | 长期`DocumentSession` | 构造现有typed request、映射错误、调用准确continuation | 缓存旧Project/operation或模拟dirty |
| edit/history | current `TimelineEditCoordinator` + DocumentSession唯一`TimelineEditSession` | fresh selection/Core/link/split preflight后调用现有intent入口 | Qt提交partner、link target、can_undo或split bool |
| preview | current `AVPreviewCoordinator` | fresh requested-playing决定play/pause，begin/retry调用现有入口 | Qt/PyAV状态、generation或旧requested-playing作truth |
| canvas session | private app-owned `_CanvasSessionState` | interaction provider只投影精确active session的selected/not-selected bool；adapter调用瞬间读取具体语义值 | Qt/QComboBox、`ExportPresetId`、codec/profile、Project JSON、history或dirty成为Canvas truth |
| export | session-bound private `CommandExportPort` adapter | 消费最小observation并调用start/cancel/retry | `movix.export`具体state/status/receipt/request进入app公共API，或adapter取得DocumentSession child close authority |
| session runtime owner handoff | private composition provider + 当前 session bundle | 在首次看到无对应 bundle 的 fresh READY resolve 中解析/校验最小 editing owner，后置发布已 attach runtime 引用 | 第二套 document truth、每次 resolve 重建、SAVING 时替换/解绑/丢弃、attach/close child、Qt/PyAV 或具体 export 类型进入 Router |
| shell | typed `CommandShellEffect`；E2b2d2b私有typed port/driver foundation与后续实际Widget/platform adapter | router计算fresh target并返回effect；driver只作一次typed执行、post-effect refresh与completion通知 | router导入Qt或直接操作QWidget/QAction；driver读取业务owner或让下游重执行effect |

`CommandExportPort`的私有adapter、Canvas owner、唯一mapping、错误分层、runtime绑定及Panel迁移以第4.11节为唯一详细来源。Router继续只依赖该窄Protocol并复核其absolute output path；`command_router.py`和公开签名不导入具体export状态类型，Qt选项、`ExportPresetId`或字符串preset不得穿过`ExportStartCommandPayload`。

依赖方向保持：`movix.app.command_router -> movix.core/movix.editing/movix.ui`纯intent和`movix.app`内部纯Python owner；composition adapter可以依赖`movix.export`，`movix.export`不依赖`movix.app`；Qt/PySide6/PyAV都不进入router模块。

## 10. D2b测试设计、D2/E边界与实施拆分

后续`tests/app/test_command_router.py`至少固定：

1. 23个最终公开名称、所有DTO frozen/slots、严格bool/identity/revision/path/字段互斥、closed payload与result组合；D2b1/D2b2a历史测试从owner module验证当时尚未公开的foundation与snapshot runtime，D2b2d3已验证23项一次性加入`movix.app.__all__`、公共导入identity及总数105；
2. 全部28个CommandId逐项route classification，六个hidden命令无handler/effect；
3. session stale、command revision stale，以及document revision单独变化不stale；
4. stale/disabled/hidden/wrong payload/invalid continuation/owner缺失均无handler side effect并返回规定阶段的Snapshot；hidden加任意非cancel wrong payload稳定为`feature_unavailable`，普通dispatch带token为`command_continuation_invalid`，continuation带payload为`command_payload_invalid`；
5. 两次fresh gate之间由enabled变disabled或owner identity更换时不执行旧target；
6. selection stale、linked pair两个member规范到同一Core关系、Delete/Split只用fresh selected member，Split重新检查严格start/end/range；
7. undo/redo及editing/Core结构化错误映射，handler成功后返回最新Snapshot；
8. playback toggle按fresh requested-playing选择play/pause，ENDED play从0、begin/retry及preview错误映射；
9. export start/cancel/retry/output逐次重读port，active/retry/output target变化触发stale，Open Output不接受payload path；
10. LEGACY/RECOVERED Save只进入Save As，source revision变化重新请求且不覆盖source；
11. New/Open/Close/Exit的target、dirty、export action与Save As两阶段流程；dirty decision仅SAVE/DISCARD，所有dialog cancel只用`CommandDialogCancelledPayload`且全程无副作用；clean携带dirty decision、dirty缺decision或revision不匹配分别得到wrong payload或重新请求；New的`project_name`只从target basename派生；
12. modal开/关后的旧invocation stale，第二阶段使用latest identity并重新preflight；dialog期间document/export/runtime truth变化会重新拒绝或请求；
13. Save/Save As成功后的REINVOKE不在同次dispatch执行父命令；Save失败不继续；
14. DocumentSession switch/close/exit pending token目的地隔离、unknown/consumed/cross-session拒绝、child retry保留token；
15. document switch后provider解析新editing/preview/export，旧owner永不执行；
16. DocumentSessionError、CoreError、EditingError、PlaybackError和export port error保留稳定code/phase，不解析message；storage failure只通过`DocumentSessionError`验证其`cause_code/cause_path/details`保真，router测试不得导入或捕获`ProjectStorageError`，router没有直接storage依赖；
17. Export job异步pending不创建router continuation，具体export DTO不出现在公共annotation/result；
18. import graph证明`command_router.py`无Qt/PySide6/PyAV和具体export state/status/receipt依赖。

D2负责invocation/result/payload校验、两次fresh stale gate、owner preflight、固定route、typed dialog/shell effect、错误映射和窄continuation correlation。E2b2a已经落实QAction复用、snapshot/reason投影与纯CommandId notification；E2b2b已经落实私有单次普通dispatch与result snapshot刷新；E2b2c1已落实私有typed dialog/reinvoke transaction foundation、fake/private port、modal projection与fresh普通redispatch；E2b2c2已落实私有native dialog adapter、纯值路径规范化、独立overwrite确认边界与focus恢复；E2b2d1已落实私有三类document token continuation driver、唯一timer与latest snapshot identity；E2b2d2b已落实紧随其后的私有shell driver/typed port、七类mapping、fresh completion与expected failure foundation；E2b2d2c3d1已落实私有Menu/Toolbar对同一registry QAction的挂载。E其余仍负责产品composition接线、真实窗口native dialog人工验收、完整result driver其余分支、native shell effect实际执行、disabled shortcut反馈、composition root、私有export adapter、实际Panel/theme/About/Open Output/Close Application行为、QMainWindow/closeEvent与真实窗口smoke。D2纯Python不要求窗口smoke。

D2b1已经完成；D2b2的检查点只控制实施长度，不改变最终公开行为。原D2b2b进一步拆为D2b2b1、D2b2b2、D2b2b3，其中D2b2b2又按实施长度拆为D2b2b2a与D2b2b2b；D2b2c1b再拆为D2b2c1b1的New/Open普通dispatch与token安装，以及D2b2c1b2的`continue_pending()`与token生命周期：

- **D2b1 internal router foundation（已完成）**：`command_router.py`中的22个计划enum、payload/result DTO与Protocol仍只存在于owner module；私有不可变route metadata完整覆盖28个CommandId，普通dispatch与continuation结构gate、合法cancel映射、New Project名称规范化和router result构造基础已经实现。该检查点定向测试365 passed、全量测试1419 passed且0 skipped，没有创建`CommandRouter`，也未执行真实Document/editing/preview/export mutation；当前`movix.app.__all__`仍为82项；
- **D2b2a fresh context与snapshot runtime（已完成）**：owner module内的`CommandRouter`只实现构造期依赖检查、逐次fresh `resolve()`、Document/editing/preview/export identity复核、最小preview/export observation、注入的唯一`CommandStateCoordinator.project()`与`snapshot()`；不缓存某次context或owner，不存在`dispatch()`/`continue_pending()`，仍不公开。定向测试395 passed，全量测试1449 passed、0 skipped；
- **D2b2b1 dispatch gate与纯shell effects（已完成）**：owner-module-only `CommandRouter.dispatch()`严格执行参数类型检查、Snapshot A gate、仅A通过才执行的Snapshot B gate；两次都复用同一gate顺序。当前只完整执行`view.media_panel`、`view.theme_light`、`view.theme_dark`、`export.open_panel`、`help.about`五条纯shell route，effect只描述E阶段行为并使用B context/B Snapshot，router不改变Widget、Panel、theme或interaction。其他已通过A/B的visible route在调用owner前触发明确的内部`NotImplementedError`检查点；该保护只是分批实施期间的owner-module-only安全边界，不是公共Contract、稳定reason/error code或最终行为。新增16个测试函数、30个收集用例；定向425 passed、全量1479 passed且0 skipped；
- **D2b2b2a editing routes（已完成）**：`edit.undo/redo`只调用projection B的current `TimelineEditCoordinator`；Delete/Split从B的selection重新取得active Timeline item并调用Core link查询，intent始终携带selected member ID，Split时间只取B的preview `video_time`并严格排除start/end/区间外。owner缺失与fresh target失败在B返回router rejection且不project C；handler成功、返回结构化失败或抛已知`CoreError/EditingError`后恰好第三次resolve/project并只返回Snapshot C。新增14个测试函数、28个收集用例，Command Router定向453 passed；最终全量基线见`PROJECT_CONTEXT.md`；
- **D2b2b2b preview routes（已完成，D2b2b2整体完成）**：`playback.toggle`只按projection B的`requested_playing`调用B owner的`play()`或`pause()`，`playback.begin`调用B owner的`seek(Time.zero())`，`playback.retry`调用B owner的`retry()`；合法非ERROR `AVPreviewState`返回`EXECUTED + Snapshot C`，合法ERROR/`PlaybackError`返回`OWNER_ERROR + Snapshot C`，owner缺失、返回违约、未知异常和post-projection失败保持既定边界。新增11个测试函数、21个收集用例，Command Router定向474 passed、全量1528 passed且0 skipped；
- **D2b2b3 remaining export routes（已完成，D2b2b整体完成）**：`export.start/cancel/retry`只调用projection B的fresh session-bound `CommandExportPort`；Start payload仅以关键字传`target/replace_existing`，Cancel/Retry不传job/request truth。Start的None payload先确认B port再返回`EXPORT_TARGET + Snapshot B`，Open Output只使用B observation的绝对路径并返回`OPEN_OUTPUT + Snapshot B`，两者都不生成C。三条mutation返回None时fresh project得到`PENDING/EXPORT_JOB + Snapshot C`且无token，返回`owner="export"`的`CommandOwnerError`时字段原样保留并返回`OWNER_ERROR + Snapshot C`；错误owner/类型在C前抛`TypeError`，未知异常原样传播。新增14个测试函数、22个收集用例，Command Router定向496 passed、全量1550 passed且0 skipped；
- **D2b2c0a DocumentSession storage异常出口契约（已完成，仅文档）**：发现当前DocumentSession重新抛出`ProjectStorageError`而Router契约假定已转换的真实来源冲突；已由Document Lifecycle第12节锁定15项一对一code、包装字段、异常链和owner边界，没有修改Python、测试、公共导出或Router；
- **D2b2c0b DocumentSession storage异常出口实现（已完成）**：一次性迁移New/Open/Save/Save As四入口及`tests/app/test_document_session.py`，ProjectStoragePort、adapter、fake与bootstrap直接调用测试仍使用`ProjectStorageError`；没有实现Router document route；
- **D2b2c1a Save/Save As document routes（已完成）**：两条route只使用projection B的fresh `DocumentSession`与`DocumentState`；CANONICAL Save直接调用`save_project()`，LEGACY/RECOVERED Save与直接Save As按B `project_revision`请求或复核`SAVE_AS_TARGET`，准确构造既有`SaveAsProjectRequest`且不覆盖旧source。dialog/revision重请求使用B，成功与`DocumentSessionError`映射使用C；未知异常、owner返回违约与post-projection失败原样传播。新增13个测试函数、18个Save/Save As收集用例；剩余checkpoint从六条缩为四条，故定向净增16至512 passed，全量1569 passed且0 skipped；
- **D2b2c1b1 New/Open dispatch、dirty子流程与DOCUMENT_SWITCH token安装（已完成）**：New/Open None分别请求B target/path dialog；typed payload只使用B owner，按fresh dirty revision执行Discard或canonical Save，LEGACY/RECOVERED Save先请求Save As，Save/Save As成功只返回无token的`REINVOKE_COMMAND + Snapshot C`。terminal成功返回`EXECUTED + C`；owner进入OPENING或抛`CHILD_CLOSE_PENDING`且C仍为OPENING时，安装绑定exact CommandId、初始session identity、operation与DOCUMENT_SWITCH purpose的私有不可变record，并返回`PENDING/DOCUMENT_SWITCH + C`。同一operation最多一个live token，实例内已用token不复用；本批不消费token。新增20个测试函数、44个收集用例；checkpoint由四条缩为Close/Exit两条后定向净增42至554 passed，全量1611 passed且0 skipped；
- **D2b2c1b2 continue_pending与token生命周期（已完成，D2b2c1b整体完成）**：直接复用D2b2c1b1的私有record、registry和used-token集合，实现一次fresh Snapshot A、既有continuation structure gate、exact CommandId/session/operation/purpose correlation及fresh owner调用；stale、unknown、consumed、cross-command/purpose/session/operation和非OPENING均不调用owner或消费token。`CHILD_CLOSE_PENDING`或正常OPENING复用完全相同token，READY terminal仅在owner返回、Snapshot C投影和correlation确认后删除live record，used-token仍永久保留；未知异常、返回违约和post-projection失败不提前消费。新增15个测试函数、29个收集用例；Command Router定向583 passed，全量1640 passed且0 skipped，全部退出码为0；
- **D2b2d1 Close route与CLOSE_PROJECT continuation（已完成）**：实现clean/dirty Close、canonical Save与LEGACY/RECOVERED Save As子步骤、Discard准确request、Snapshot C、DocumentSessionError映射、CLOSING pending及CLOSE_PROJECT correlation/retry/NO_DOCUMENT terminal消费。既有私有switch record最小泛化为仅覆盖DOCUMENT_SWITCH/CLOSE_PROJECT的document continuation record，并继续复用唯一registry和used-token集合；同operation冲突结构化防御、purpose隔离与全部非terminal失败不消费均有契约测试。新增46个Close收集用例后Command Router定向629 passed、全量1686 passed且0 skipped，退出码均为0；公共入口仍为82项唯一名称。
- **D2b2d2a application.exit普通dispatch（已完成）**：实现fresh active export WAIT/CANCEL job identity复核、dirty Save/Discard/Save As子流程、准确`ExitApplicationRequest`、DocumentSessionError映射、Snapshot C、直接CLOSED的typed `CLOSE_APPLICATION` effect，以及CLOSING/`CHILD_CLOSE_PENDING`的EXIT_APPLICATION token安装。既有私有record/helper/registry/used-token集合最小扩展到第三类purpose；合法Exit token当前只在Snapshot A与exact correlation后到达无副作用的内部D2b2d2a checkpoint。`application.exit`普通route checkpoint已经移除。净增46个收集用例后Command Router定向675 passed、DocumentSession + CommandState组合289 passed、全量1732 passed且0 skipped，真实退出码均为0。当前公共入口仍为82项，`CommandRouter`仍为owner-module-only。
- **D2b2d2b EXIT_APPLICATION continuation（已完成）**：`continue_pending()`在一次Snapshot A stale/structure/exact correlation gate后只调用fresh `DocumentSession.continue_exit_application()`；WAIT/CANCEL active与正常CLOSING保留同一token，`CHILD_CLOSE_PENDING`完整映射document error且保留同一token，child retry只推进剩余步骤。只有owner返回类型、Snapshot C一致性、CLOSED terminal状态和基于Snapshot A的live record correlation全部合法后才消费record，used-token永久保留，并返回`EFFECT_REQUIRED/CLOSE_APPLICATION + Snapshot C`；未知异常、post-projection、非法状态和correlation破坏均不提前消费。Router内部`NotImplementedError` checkpoint已归零。净增18个收集用例后Command Router定向693 passed、DocumentSession + CommandState组合289 passed、全量1750 passed且0 skipped，真实退出码均为0。当前公共入口仍为82项，`CommandRouter`仍为owner-module-only。
- **D2b2d3（已完成；D2b2d、完整D2b2c、D2b2与D2整体完成）**：完整审计确认28条route、A/B/C fresh gate、四类owner边界、三类document continuation、错误/pending语义、依赖边界与内部checkpoint均符合本Contract；23项Router API已一次性公开，`movix.app.__all__`更新为105个唯一名称，公共导入与owner identity契约测试同步完成。没有改变`command_router.py`运行行为；产品私有export adapter与Qt产品壳属于后续E阶段。

拆分理由是：23个公共名称与两个窄Protocol一次覆盖22个visible route，同时包含router kernel、四类真实owner、dialog和continuation，并需要大量跨Document/editing/preview/export集成测试。D2b2d3完成前`CommandRouter`只可从owner module定向导入；当前完整纯Python Router已通过公共入口提供，但Qt/composition和shell effect实际执行仍不属于D2。

### 10.1 E1b 已完成范围与纯 Python 测试矩阵

E1a 已完成受限方案 A 的契约锁定；E1b 已在该授权范围内完成以下私有实现：

- 聚焦的 private context provider/runtime bundle；
- 按 session 的最小 `TimelineEditCoordinator` 惰性物化与同 session identity 稳定；
- 任一 fresh READY resolve（普通 snapshot、Snapshot A 或 Snapshot C）所需的受限物化/memoization；
- 上述私有一次性 preview binding seam；
- 对应纯 Python 测试、既有 public API/禁止依赖回归。

E1b 没有实现 Qt、真实 preview/export factory、private `CommandExportPort` adapter、QAction/dialog/result driver、composition root、QMainWindow、`CanvasSessionState` 或 continuation timer；也没有新建 service locator、generic lifecycle framework、command bus、plugin 系统或模糊 `utils/helpers` 模块。该检查点当时保留的 Qt continuation timer 已由第4.2节E2b2d1在独立私有边界内完成；该检查点当时将 Canvas/Export 阶段归属留给后续战略决定；该问题后来由 §4.11 E2b2d2c3e1 明确采用方案 B，E2b2d2c3e2a已实现其首个纯Python Canvas state批次，adapter及其余composition实现仍未开始。

E1b 的测试至少覆盖：

1. 普通 `router.snapshot()`、Snapshot A 或直接 New/Open terminal 的 Snapshot C 首次观察到无 bundle 的 READY session 时，均在本次 resolve/Router 返回前取得最小 editing owner；同 session 多次 resolve 的 coordinator identity 稳定，但每次 context 为新的 immutable 值；
2. DOCUMENT_SWITCH 的 OPENING 保留旧 bundle，continuation terminal 才丢弃旧引用并为新 READY session 创建新 owner；旧 owner 永不作为新 session handler target；
3. OPENING/SAVING/CLOSING 均保留既有 bundle；其中 SAVING 的同一 session `TimelineEditCoordinator`、preview/export 引用完全稳定，Save/Save As 不创建、替换、绑定/解绑或丢弃 bundle，回到 READY 继续复用；partial-close 也不改变该规则，NO_DOCUMENT/CLOSED 才只丢引用并返回三个 None owner，provider 不调用 close；
4. bundle 只缓存允许的 runtime 引用/identity，不缓存 document truth 或 Snapshot；`resolve()` 不 I/O、不 mutation、不 attach、不创建/关闭 Qt、PyAV、decoder、device、worker、timer 或 export backend；
5. 后置 staged child 的失败、stale attach、binding 违约和 cleanup 边界；未 attach 资源由 composition 清理，已 attach 资源只由 DocumentSession 关闭；
6. binding seam 的 None-to-same-preview、同对象幂等、替换/解绑/identity 错配拒绝，以及 bundle/TimelineEditCoordinator preview identity 一致；
7. attach 的 `state_revision` 仅在下一次正常 Router projection 中出现，且 `movix.app.__all__` 仍为 105 个唯一名称、公共签名不变、app import graph 不新增 Qt/PySide6/PyAV/具体 `movix.export` 依赖。

E1b 实际完成了上述 private provider、bundle、最小 coordinator handoff 和 binding seam；普通 snapshot、Snapshot A、New/Open terminal Snapshot C、DOCUMENT_SWITCH、Save、partial close、Close/Exit terminal、identity mismatch 与失败原子性均由纯 Python/Router 回归覆盖。E2a另行完成Timeline primary Clip selection/drag-active只读Qt观察信号；E2b1再以私有adapter产生fresh interaction callback；E2b2a再以私有registry消费snapshot、投影QAction并发送纯CommandId；E2b2b再以私有bridge进入既有普通Router dispatch并刷新result snapshot；E2b2c1再以私有queued driver消费六类typed dialog和无token REINVOKE；E2b2c2再以私有native adapter提供真实Qt纯值输入、独立overwrite确认边界与focus恢复；E2b2d1再以私有单timer driver驱动三类document token，逐tick使用latest Router snapshot identity且不处理REINVOKE/EXPORT_JOB/shell effect，均未改变本Router Contract的运行行为。后续能力必须返回战略总对话重新拆分和授权；本检查点不声明 E、E2b其余范围、v0.12.2 或 v0.12 完成。
