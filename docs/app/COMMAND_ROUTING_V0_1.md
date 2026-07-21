# Movix Command Routing v0.1 契约

## 1. 文档状态、范围与真实来源

- 契约版本：`movix.command_routing.v0.1`。
- 状态：Batch D2a已经锁定本计划Contract；Batch D2b1至D2b2d1已完成既有internal foundation、fresh runtime、shell/editing/preview/export/document routes及DOCUMENT_SWITCH/CLOSE_PROJECT continuation。D2b2d2a已完成`application.exit`普通dispatch与EXIT_APPLICATION token安装；D2b2d2b已完成EXIT_APPLICATION continuation、同token retry与CLOSED terminal消费，Router内部已无`NotImplementedError` checkpoint。下一实施检查点为D2b2d3完整Router审计与一次性公共提交；23项公共提交、`APP_PYTHON_API_V0_1.md`更新、产品私有export adapter与Qt仍未实现。
- 计划owner module：`src/movix/app/command_router.py`。
- 当前公共入口仍为82项唯一`movix.app`名称；本契约计划的23个名称在D2b2完整完成前都不是当前公共API，API地图与`movix.app.__all__`不得提前登记。
- D2b1至D2b2d1已经完成owner-module-only foundation、fresh A/B/C runtime、既有route与DOCUMENT_SWITCH/CLOSE_PROJECT continuation。D2b2d2a在同一实现上增加`application.exit`普通dispatch与EXIT_APPLICATION token安装；D2b2d2b继续复用唯一私有record/registry/used-token集合和既有gate/correlation helper，只调用fresh `DocumentSession.continue_exit_application()`。`CHILD_CLOSE_PENDING + CLOSING`与正常CLOSING均保留原token，合法CLOSED terminal通过Snapshot A terminal correlation后消费live record，并返回Snapshot C上的typed `CLOSE_APPLICATION` effect；所有协议失败均不提前消费。EXIT_APPLICATION continuation已实现，23项公共提交仍未完成。本文不能用于声称D2b2d、D2b2c、D2b2、D2、完整`DocumentSession`、Qt产品壳或v0.12.2已经完成。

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
| D2b2c至D2b2d完整router当前运行行为 | 尚未完成；D2b2d2b已完成EXIT_APPLICATION continuation、retry与CLOSED terminal消费，下一检查点为D2b2d3完整Router审计与一次性公共提交 |
| 当前阶段状态和下一步 | `docs/PROJECT_CONTEXT.md` |

D2保持纯Python，不导入Qt、PySide6或PyAV，也不让`movix.export`反向依赖`movix.app`。已经完成至D2b2d2b的范围落实内部foundation、snapshot runtime、既有shell/editing/preview/export/document routes、三类purpose的token安装与continuation生命周期；Router内部不再有`NotImplementedError` checkpoint。当前`movix.app.__all__`仍为82项唯一名称，`CommandRouter`仍只存在于owner module，23项公共提交尚未完成；后续检查点仍须遵守这些已锁定语义。

## 2. D2计划公开API与准确签名

Batch D2的owner module固定为`src/movix/app/command_router.py`。只有D2b2完整router、真实owner route和post-handler projection全部完成后，才一次性公开且只公开以下23个名称；D2b1已在owner module中建立其中22个foundation名称，D2b2a建立snapshot runtime，D2b2b1增加受限`dispatch()`，但这些名称仍不公开且未修改当前82项`movix.app.__all__`。D2b2d最终同步API地图后，计划总数为`82 + 23 = 105`个唯一名称。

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

所有上节dataclass均使用`frozen=True, slots=True`。共同校验固定为：bool字段拒绝整数；revision是非bool的非负整数；非空identity/code/owner必须是去除空白后仍非空的字符串；`Path`字段在构造时转换为`Path`并要求绝对路径；`details`只接受字符串pair并按key/value规范排序。`CommandOwnerError.owner`虽不增加独立enum，但只接受`router/document/core/editing/preview/export`六个固定值；`message`只用于诊断/呈现，行为不能解析它。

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

router不把`DocumentState`、`TimelineEditResult`、`AVPreviewState`、具体export state/receipt/request或Qt返回对象塞进`CommandResult`。这些owner DTO只供router内部判断；调用方在结果后从各自公开projection刷新UI。`DIALOG_REQUIRED`与`EFFECT_REQUIRED`携带第二次gate的Snapshot B，其中effect仍是实际执行前的latest Snapshot；合法`CommandDialogCancelledPayload`只携带Snapshot A。E执行app-shell effect并更新interaction observation后，必须再次调用`snapshot()`取得checked/visibility的新projection。

## 4. Router生命周期、fresh context与stale gate

一个应用生命周期创建一个长期`CommandRouter`和一个长期`CommandStateCoordinator`；router constructor必须接收该唯一coordinator，不能自行创建或在New/Open后重建它。router只长期保存`command_state`、`context_provider`和最小opaque continuation correlation，不保存某次`CommandRouteContext`、Project、editing、preview或export对象。

`CommandRouterContextProvider.resolve()`每次返回一个新的不可变组合视图。`CommandRouteContext`构造时严格检查`DocumentSession`、`TimelineEditCoordinator | None`、`AVPreviewCoordinator | None`、`CommandInteractionContext`类型，并以`CommandExportPort`的准确property/method形状做窄duck validation；provider本身必须提供可调用的无参数`resolve()`：

1. `document_session`是应用生命周期内同一个`DocumentSession`；router逐次读取其`state/current_project/timeline_edit_session`；
2. `timeline_editing`是当前session的`TimelineEditCoordinator`；DocumentStatus为READY且存在active document时它必须存在，并共享同一个Project、Timeline和DocumentSession唯一`TimelineEditSession`。OPENING/SAVING/CLOSING的真实partial lifecycle允许它暂缺；存在时仍必须identity一致，且其`av_preview`必须与context的`preview`是同一对象或两者都为None；
3. `preview`存在时必须绑定fresh active Project/Timeline；router只从其fresh `state`组装`PreviewCommandObservation`；
4. `export`存在时其`session_id/project_id/timeline_id`必须匹配fresh document identity，`observe()`只返回D1定义的最小`ExportCommandObservation`；非空`output_path`按port contract必须代表规范绝对输出路径；
5. `interaction`是composition从app-owned selection/focus/modal/drag/panel/theme/canvas observation组装的fresh纯值；Qt Widget/QAction不是context成员。

无active document时`timeline_editing/preview/export`必须为None。READY active document缺少或错配`timeline_editing`属于composition contract violation；OPENING/SAVING/CLOSING允许它随真实partial lifecycle暂缺，对应命令通常先被operation state禁用，若仍到达需要该owner的执行路径则返回`REJECTED + command_owner_unavailable`。active document允许preview/export在尚未组装或partial-close后为None，但对应命令不得调用缺失owner；旧session owner、任一已存在owner identity不匹配、provider返回类型错误属于composition contract violation，抛`TypeError/ValueError`，不返回伪造Snapshot、不推进command revision。其他合法暂缺owner导致某个已enabled命令无法执行时同样返回`REJECTED + command_owner_unavailable`，不调用其他owner。

`snapshot()`每次执行上述resolve与D1 `project()`。`dispatch()`的handler/dialog/effect主线固定使用两次只读gate，合法dialog cancel是明确的无副作用一次gate例外：

1. resolve并project得到fresh Snapshot A；只比较`invocation.session_id`与`A.session_id`、`invocation.command_revision`与`A.command_revision`；任一不同立即返回`COMMAND_STATE_STALE`、`router/command_state_stale`和A，无副作用；`document_revision`不同不拒绝；
2. 普通`dispatch()`携带`continuation_id`时返回`REJECTED`、`router/command_continuation_invalid`和A。否则，若payload是`CommandDialogCancelledPayload`，先验证dialog kind与CommandId的固定映射；只有映射合法才直接返回`DIALOG_CANCELLED`和A，不执行第二次gate、state gate或handler；映射不合法不在此提前拒绝，而是作为其他invocation进入下一步；
3. 对其他invocation，先检查该CommandId在A中的`visible/enabled`：hidden固定返回`REJECTED + feature_unavailable`，disabled固定返回`REJECTED`和fresh reason；只有当前visible且enabled时才验证command-specific payload shape与phase，wrong payload（包括不匹配的cancel kind）返回`router/command_payload_invalid`。因此hidden command携带任意payload、尤其任意非cancel wrong payload，都稳定为`feature_unavailable`，不会因payload差异泄漏为`command_payload_invalid`；
4. handler/dialog/effect路径再次resolve/project得到Snapshot B，并严格重复stale、visible/enabled、command-specific payload、owner-specific preflight的顺序；这期间语义变化时返回stale或fresh disabled结果。dialog/effect结果携带B；
5. handler只使用B对应context中fresh推导的target。owner方法仍执行最终事务/合法性验证，router projection不能替代Core、DocumentSession、preview或export边界；
6. handler正常返回或抛出已知结构化错误后再次resolve/project。成功、owner error和pending都返回这个post-handler最新Snapshot。

`continue_pending()`也先取得Snapshot A并执行相同stale比较，但它不是再次触发那个当前可能disabled的global command，因此绝不使用该CommandId的visible/enabled作为continuation授权。stale通过后要求`continuation_id`非空且`payload is None`：缺少token返回`router/command_continuation_invalid`，任一非None payload返回`router/command_payload_invalid`；随后只复核token存在且未完成、CommandId与pending purpose完全匹配，再调用对应的`continue_document_switch()`、`continue_close_project()`或`continue_exit_application()`。unknown、consumed或cross-purpose token返回`router/command_continuation_invalid`且无副作用。stale不消费token，成功terminal后消费；child仍pending时复用同一token。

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
| `export.open_output` | visible；只允许None | fresh `port.observe().output_path`，该值必须来自与COMPLETED state匹配的receipt并按port contract代表规范绝对输出路径 | router转换为`Path`并再次复核绝对性后返回`OPEN_OUTPUT` effect；绝不接受Qt提交path，output变化会先触发stale；相对路径是composition violation，不生成effect |
| `help.about` | visible；只允许None | 无业务owner | 返回`SHOW_ABOUT` effect；真实窗口属于E |

Panel/theme/About/Open Output是typed shell effect而不是Qt callback port；E执行effect失败只影响shell反馈，不回写Project、router或owner成功状态。所有hidden或fresh disabled命令，包括shortcut强行dispatch，都不得调用任何owner或生成业务effect。

## 7. Dialog两阶段、dirty顺序与cancel

E每次收到`DIALOG_REQUIRED`后必须先把app interaction的`modal_active`置为True并project；dialog关闭后置回False，再取得最新Snapshot并创建**新的**`CommandInvocation`。modal开/关通常都会推进`command_revision`，所以绝不复用首次invocation、旧session/command revision或伪造“当前Snapshot”。native target dialog和随后existing-target确认若是两个modal，每次关闭后都遵守同一规则；最终payload只携带用户纯输入和明确replace intent。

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
| export | session-bound `CommandExportPort` | 消费最小observation并调用start/cancel/retry | `movix.export`具体state/status/receipt/request进入app公共API |
| shell | typed `CommandShellEffect` | 计算fresh target并返回effect | router导入Qt或直接操作QWidget/QAction |

`CommandExportPort`由E阶段composition root中的私有adapter承担：它可以依赖具体`ExportCoordinator`，但`command_router.py`和其公共签名不导入具体export状态类型；adapter逐次把真实state/request/receipt映射为`ExportCommandObservation`，并把具体export错误映射为`CommandOwnerError(owner="export", ...)`。`observe()`返回的非空`output_path`必须已是规范绝对输出路径；router生成`OPEN_OUTPUT`前仍转换为`Path`并复核绝对性，违反此port contract属于composition error，不能打开相对路径。adapter的`start()`还必须在调用时从未来app-owned canvas truth读取当前preset，再调用具体coordinator；Qt选项、`ExportPresetId`或字符串preset不得穿过`ExportStartCommandPayload`。在`CanvasSessionState`尚未授权实现时，D2只能以fake/test port验证该边界，不能把Qt临时selection升级为truth。

依赖方向保持：`movix.app.command_router -> movix.core/movix.editing/movix.ui`纯intent和`movix.app`内部纯Python owner；composition adapter可以依赖`movix.export`，`movix.export`不依赖`movix.app`；Qt/PySide6/PyAV都不进入router模块。

## 10. D2b测试设计、D2/E边界与实施拆分

后续`tests/app/test_command_router.py`至少固定：

1. 23个最终计划公开名称、所有DTO frozen/slots、严格bool/identity/revision/path/字段互斥、closed payload与result组合；D2b1/D2b2a从owner module直接验证尚未公开的foundation与snapshot runtime，D2b2d才验证23项一次性加入`movix.app.__all__`及总数105；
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

D2负责invocation/result/payload校验、两次fresh stale gate、owner preflight、固定route、typed dialog/shell effect、错误映射和窄continuation correlation。E负责QAction复用、focus adapter、modal/native dialog、status tip本地化、composition root、私有export adapter、实际Panel/theme/About/Open Output/Close Application行为、QMainWindow/closeEvent与真实窗口smoke。D2纯Python不要求窗口smoke。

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
- **D2b2d3（下一实施检查点）**：执行完整Router审计并一次性提交23项计划公共名称，同步`movix.app.__all__`、API地图与公共导入契约测试。D2b2d、D2b2c、D2b2、D2、产品私有export adapter与Qt产品壳仍未完成。

拆分理由是：计划新增23个公共名称与两个窄Protocol，一次覆盖22个visible route，同时包含router kernel、四类真实owner、dialog和continuation，并需要大量跨Document/editing/preview/export集成测试。`CommandRouteContext`使用具体Document/editing/preview owner，完整dispatch又必须调用真实handler并生成post-handler Snapshot；因此当前受限`CommandRouter`只可从owner module定向导入，不能被描述为当前公共或完整router。D2b2完整完成前23个名称都不登记为当前API，也不得标记D2完成。
