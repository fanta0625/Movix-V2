# Repository Guidelines

## 沟通、启动与授权

默认中文沟通，用户明确要求英文除外；代码标识符、模块名、文件名和公共API沿用项目英文风格。提交信息的标题和正文使用中文，技术标识保留原文。

每个新任务先完整读取本文件，再读取`docs/PROJECT_CONTEXT.md`，然后按`docs/DOCUMENTATION_INDEX.md`定向读取相关章节、代码和测试，不通读无关领域或历史批次。同一任务内已读且未变化的材料不重复加载。首次写入前核实以下基线；后续只检查变化，Git操作前重新核验：

```text
当前branch、HEAD及与目标remote的关系
git status、cached diff和相关working-tree diff
现有改动的来源、归属和允许文件范围
任务目标、非目标、验证、停止线及是否允许写入/提交/发布
```

共享工作区中，先核实既有diff归属；已核实的范围外既有diff不阻塞。仅相对任务基线新增的范围外diff、暂存异常或受保护文件新变化触发停止。不得恢复、覆盖、格式化、暂存、提交或夹带其他任务改动；并行文件范围不得重叠，冲突时等待。

按请求类型行动：回答、解释、审核和诊断默认只读；实施请求才授权在明确范围内写入。战略总对话默认只说明阶段差距、拆分并发布子任务、复审回流；只有用户明确要求直接执行时才修改仓库。写入授权不等于Git授权；只有用户明确要求时才能暂存、commit、merge、rebase、删除分支或push。禁止`git add -A`夹带共享改动，禁止未经明确要求使用破坏性Git命令。

## 真实来源与冲突

```text
产品目标和可观察验收：当前Product / Requirements
owner、依赖和长期边界：Accepted Architecture / ADR
公开行为、格式和不变量：Contract与契约测试
当前运行行为：代码与测试结果
当前阶段、完成状态和下一步：docs/PROJECT_CONTEXT.md
当前公共导入名称：package __all__
已完成阶段的历史理由：Plan与Git历史
聊天记录：不是长期真实来源
```

API Map只导航当前公共面，不是运行时manifest或计划API oracle。动态API数量、SHA、测试数量、阶段完成状态和具体Accepted批次只从各自owner读取，不写入本文件。

当前有效的Product、Accepted Architecture或Contract在用户结果、owner、格式或不变量上实质冲突时，停止受影响分支并请用户确认；其余独立工作可继续。历史数量、旧批次状态、索引摘要或已明确superseded的文字不建立并列authority：按当前owner与Git证据识别，在任务相关且有写入授权时直接勘误或改为链接，不为机械漂移另开设计门。无法确认是否仅为漂移时不得猜测。公开行为或长期边界变化仍须先明确目标、owner、关键验收及受影响Contract。

## 任务分流与完成方式

默认在当前对话完成一个可验证结果的实施、聚焦验证、diff复审和交付，按实际风险选择流程：

| 情况 | 工作方式 |
| --- | --- |
| bugfix、测试补齐、私有重构、既定要求内的UI调整；已有Product与Accepted边界足以指导的功能或consumer接线 | 直接实施，不重复调用战略skill、创建设计批或登记Accepted |
| 既有owner内新增或改变公开行为/API，用户结果与架构已明确 | 同批更新受影响Contract、实现与测试；导出名称或owner映射变化时更新API Map，不因公开名称新增自动升级为战略门 |
| 新用户工作流的产品结果仍未定；新的跨模块通用foundation/公共边界；技术路线、长期owner、持久schema、跨owner原子事务变化，或有效来源有实质未决项 | 首次实施前用repo-local`$movix-strategy`解决具体未决项；已Accepted的后续实现不重走设计 |

普通任务开工说明目标、相关范围和验证即可；直接引用已有Product/Contract锚点，不生成完整战略决策包、无关状态矩阵或独立任务编号。工程治理/测试设施无直接Product锚点时如实说明，工程编号不得冒充PRD编号。用户已授权实施且设计边界明确时，不再索要同范围的重复确认；Git授权仍单独处理。

文件清单是任务计划，不是长期Contract。核验diff归属后，同一已授权目标和owner内必要的邻近实现、调用方或测试文件可说明原因并纳入当轮范围，不为补漏另开`REOPEN`/接受登记。用户显式文件白名单、受保护文件、并行任务归属、owner/API/schema或外部副作用边界仍是停止线。历史任务的文件清单和禁止项只约束当时任务，不自动延伸到后续任务；有效Product/Architecture/Contract的不变量继续适用。

只在多个独立结果、owner/文件冲突、新权限、外部环境或审查安全需要时拆分；不因时长、token、对话长度或“设计/接受/实施/复审/文档收口”标签机械拆成新对话。无法继续时交付已完成diff、证据和具体剩余条件。确需跨对话交接时才提供自足提示词，包含目标/非目标、前置与锚点、范围/停止线、owner/不变量、验证和Git授权。

审核阻塞限于产品或有效契约违背、不可实现、数据损坏、双owner、验证缺口及错误提交风险。建议必须区分阻塞与可选改进；返修复审只覆盖已列问题及其直接影响。同一代码态的有效证据可复用，只补新diff影响的验证，不为换任务编号重跑全量门。战略总对话复审判定阻塞不通过时，在同条回流中直接附可转发的返修提示词，不等用户再次索取；提示词只针对已确认的阻塞及直接影响，写明目标、证据/锚点、范围与停止线、聚焦验证、回流要求及写入/Git授权。无法在当前工作区安全返修时，明确交接前置条件；待补的独立人工验收不伪装成代码缺陷。

## 集成、foundation与原子切换

用户当前采用串行开发：默认直接在现有 workspace 的 `main` 分支修改，不自行新建
workspace、worktree 或功能/集成分支。需要隔离开发时，先说明具体原因并取得用户
明确授权；下述隔离分支流程仅在用户选择该方式后适用。此约定不改变提交、合并或
push 仍须明确 Git 授权的规则，也不放宽模型、格式和 consumer 必须原子接线的要求。

跨多个子任务且长期占用工作树的硬切换使用`integration/*`分支或独立worktree，稳定分支只接收通过最终门的结果。即使剩余consumer未迁移、全仓有已登记预期失败，也只有单批聚焦测试、`git diff --check`和归属审计全部通过后，用户才能授权checkpoint commit。checkpoint必须同时满足：

```text
分支、提交说明和PROJECT_CONTEXT均标明“集成未完成，不得合并或发布”
记录本批通过的聚焦测试、预期失败和剩余consumer
只显式暂存本战略门归属文件
不增加兼容字段、双owner、双writer、fallback或第二产品路径制造全仓绿色
```

checkpoint只是恢复、审查和协作锚点，不代表功能、Product场景或战略门完成。只有最终接线、旧路线删除扫描、全量测试、必要人工验收和战略审核均通过，才可整理或squash并建议合入稳定分支。

跨owner或路线切换按以下阶段安排依赖；这是就绪顺序，不要求每个阶段单独开任务或登记文档。可在一个授权任务内完整完成：

```text
1. 稳定地基：添加长期owner明确的生产类型、codec、纯算法和port
2. 消费者就绪：真实consumer准备消费最终边界，暂不切产品owner或持久schema
3. 原子接线：同批切owner/schema/writer及全部consumer，并删除旧路线
4. 产品闭环：接真实入口、失败状态、恢复、保存重开和人工验收
```

foundation和consumer-ready必须additive、生产可用且与稳定分支兼容，不得提前切owner/schema或制造已知全仓失败。每项foundation必须写明最终生产consumer、下一接线门和删除条件；没有明确consumer的候选DTO、adapter、API、vector或test seam不得进入`src/`。测试可从owner module验证私有foundation，但不能成为其唯一consumer。

独立、完整、可复用且有真实生产consumer的公共边界可先于UI公开。未实现候选或只有测试消费的能力不得进入当前API Map、公共数量或阶段完成声明；不得为测试增加公共入口。禁止shadow owner、双owner、双writer、兼容adapter、假adapter、双跑、fallback、兼容字段或第二产品路线伪造接线。

破坏性cutover只能在地基和全部consumer就绪后开始；同批切换全部consumer和owner/schema/writer并删除旧路线。期间不得叠加无关功能，也不得以foundation完成为终点。

## 首次正式发布前兼容政策

[ADR-0006](docs/adr/0006-pre-release-breaking-cutover-compatibility-policy.md)是唯一兼容政策来源。首次正式发布前，开发期schema编号、fixture、example和smoke默认没有向后兼容义务，不构成发布承诺、外部格式保证或支持窗口。

技术路线变化允许在受影响能力内原子破坏性替换，必须同批删除旧owner、reader、writer、migration、fallback、兼容字段和旧测试oracle。不得为稳定分支临时可运行而保留双路线。只有登记真实外部数据、用户或集成、支持期限和退出条件后才能建立新兼容义务；新决定必须显式supersede所有相关旧Contract并在真实来源收口，不得让两个兼容政策并列。

## 项目结构与依赖

Movix v2使用Python 3.11+和`src/` layout。必须保持以下完整依赖边：

```text
movix.core     不依赖compiler/editing/program/preflight/media/export/app/ui
movix.compiler 只依赖core和标准库
movix.editing  只依赖core和标准库
movix.program  只依赖core和标准库；不依赖preflight/media/app/export/Qt/PyAV/backend
movix.media    可依赖core和optional PyAV/faster-whisper（本机语音识别，惰性导入）；不依赖program/preflight/Qt/app/editing
movix.preflight 只依赖core/program/media公共纯值和标准库；不依赖app/export/Qt/PyAV/backend
movix.export   可依赖core/program/media公共API/preflight公共纯API；纯plan/profile/capability不依赖PyAV，只在backend边界使用optional PyAV；不依赖app/editing/Qt
movix.ui及viewmodel 可依赖core；保持纯Python且不依赖PySide6
movix.app      可依赖core/editing/program/media公共API/preflight公共纯API/ui纯Python边界；不直接依赖PyAV/PySide6
movix.cli      无界面composition leaf，可依赖core/editing/program/media/preflight/export/app公共API与标准库；不依赖PySide6/ui.qt，不拥有第二工程格式、编辑规则、writer或渲染路径；只由movix.application_entry在无界面argv下延迟导入
movix.ui.qt    可依赖core/ui/app/media/export公共API与PySide6；只在既有adapter边界使用optional PyAV
movix.ui.qt.application composition root可依赖core/compiler/app/export/ui.qt，由movix启动
examples       仅是开发/兼容consumer
```

Core是工程真相；Compiler只生成合法Core Project；editing只经Core领域边界修改工程，不保存Qt/PyAV对象；UI只是Core/app状态的视图和intent来源，QGraphicsItem不得成为工程数据源。Qt/PyAV对象不得进入Core、Project JSON或editing history。工程时间必须使用`Time`、`FrameRate`和`TimeRange`，不得用float。

## 依赖选择、复用与公共API

成熟问题先评估现有依赖和第三方库，尤其是GUI/图形、视频编解码/播放/导出、音频、OTIO/FCPXML、图片、字体、布局和序列化。Movix Timeline Core模型、Project/Timeline/Track/Clip语义、AI Plan编译和强绑定Timeline的ViewModel布局可自研。

新增依赖前说明问题、成熟替代、选择理由、runtime/optional/dev归类及是否污染`movix.core`。Core尽量无第三方运行时依赖，compiler只依赖core和标准库，Qt依赖留在`movix.ui.qt`，媒体复杂能力不得在Core手写。重大库选择或长期架构决策按ADR门槛记录。

新增领域概念、公共API或可复用helper前，搜索相关owner、调用方、测试helper和Contract；局部变量与仅有局部用途的helper不触发全仓文档搜索。不得因名称不同重复概念或跨模块复制同义常量，不得新增`utils.py`、`helpers.py`、`common.py`或`misc.py`杂物箱。helper靠近使用者，稳定跨模块复用才上移；名称须表达领域职责。复用会使语义不清时，先说明差异再新增明确概念。

公共API必须由package `__init__.py`显式导出，代码`__all__`是最终oracle且需验证唯一性、准确名称和公共入口导入。公开行为变化同步受影响Contract与契约测试；名称、导出或owner映射变化另检查`__init__.py`、`__all__`和Package API Map。检查不等于每份文件都必须产生diff。

Package API Map只列当前已实现且公开的名称、owner、能力族和Contract/测试入口；不得复制字段、enum、Protocol、状态机、错误、revision、continuation或行为矩阵，也不得作为计划API、runtime manifest或测试oracle。候选名称和私有foundation只留在Design/Plan/Contract并标明未实现，不计入当前公开数量或阶段完成。DTO、enum、Protocol、状态、revision、错误与行为矩阵由领域Contract或owner module拥有。

不得建立全局持续膨胀的`DATA_STRUCTURES`或`MODELS`大全。形成独立owner、跨模块Protocol、独立状态/revision/error/continuation、跨阶段长期复用，或细节明显损害父文档可读性时，结合长期契约价值评估独立领域Contract；满足单项不自动拆文档。

## 实现与测试

使用4空格缩进、类型注解和显式导入。Core值对象优先`@dataclass(frozen=True, slots=True)`；领域校验使用`CoreError`和`ErrorCode`。模块/函数/变量用snake_case，类/enum用PascalCase，私有helper加`_`。

### 外部 Python 风格基线

新增或实质修改的 Python 代码默认遵守本地锁定的[Google Python Style Guide 快照](docs/references/google-python-style-guide/SOURCE.md)。优先级依次为当前Product、Accepted Architecture、ADR、Contract、本文和既有公共API/owner边界，随后才是该外部风格基线；发生冲突时不得以风格规则改变领域语义、依赖方向或公开行为。

该规则只前向适用，不因风格批量重排或拆分历史文件。Google 指南的80字符行宽、命名、import、注释、类型和函数聚焦规则适用于新增或实质修改的代码；不建立单文件行数上限，是否创建邻近私有模块仍取决于独立owner、生命周期、依赖方向或生产consumer。`pylint`、formatter或CI强制门必须作为独立任务配置，引用本快照本身不自动新增依赖或验证步骤。

pytest通过`python -m pip install -e ".[dev]"`安装，以`python -m pytest`运行；不得依赖全局pytest。测试使用`test_*`并按领域分组；新改测试优先函数、fixture、`pytest.mark.parametrize`和`pytest.raises`。已有`unittest.TestCase`除非整文件纳入改动，不做纯语法迁移。领域错误优先`expect_core_error`。

### 测试生成文件与临时目录

由测试、smoke或验证任务新增且需长期保留的测试代码、fixture、vector、golden与snapshot必须位于`tests/`下的对应领域目录，不得散落到系统盘、用户目录、仓库外路径或其他临时位置。任务生成的可丢弃文件统一写入`tests/.tmp/<task-id>/`；该目录只用于任务临时数据，不是fixture、Contract、正式证据或可提交内容的owner。

运行自动测试或验证命令时，在进程范围内把`TMP`、`TEMP`和`TMPDIR`指向本任务的`tests/.tmp/<task-id>/os-temp/`，pytest使用`--basetemp=tests/.tmp/<task-id>/pytest/`，需要生成Python bytecode时使用`PYTHONPYCACHEPREFIX=tests/.tmp/<task-id>/pycache/`。不得为此持久修改用户或系统环境变量。只有被测行为本身就是平台临时目录语义时才可例外使用系统临时目录；任务回流必须说明例外、实际路径和清理结果。

任务结束前只可清理自己创建的`tests/.tmp/<task-id>/`，并须先解析和核验目标仍位于当前仓库的`tests/.tmp/`下；需要保留失败现场时，回流必须列出精确路径、保留原因和后续清理条件。长期资源必须经过审查后移入`tests/`的正式领域目录，不能把临时目录直接转为fixture。

本规则不迁移或改写既有owner固定的正式performance artifact、`tools/perf/`的manifest/generator/validator及其Contract指定fixture、Export目标同目录临时发布文件、Diagnostics日志、产品用户数据或第三方工具自身cache。正式`movix`入口人工验收不得通过重定向系统临时目录或产品路径来改变真实运行条件；人工smoke所需的任务自建输入和辅助文件仍必须来自`tests/`或本任务`tests/.tmp/`目录。

修改Core行为、时间/帧率、Project JSON读写、Simple Plan输出或公共API必须更新测试。长期行为、不变量和回归留在`tests/`。验证按风险分层：

```text
纯文档/治理：相关链接、规则一致性与diff检查；修改skill时运行其格式验证
foundation/局部实现：受影响domain、Contract、dependency和diff扫描
consumer接线：相关跨domain集成测试与旧路线删除扫描
owner/schema/公共API cutover：完整pytest、migration/round-trip和公共导入面
真实产品入口：自动测试后用正式movix入口人工smoke
```

依赖安装、全量测试、平台测试和人工smoke可拆为独立验证子任务；等待时间不得迫使实现牺牲正确性。纯性能探索、容量测量和优化对比使用`benchmarks/`或`tools/perf/`、固定fixture和独立命令，不进入默认pytest，也不污染公共API或Project真相。只有Product锁定性能验收时，才按指定设备、负载、cold/warm和可重复性形成正式证据；临时实验最终转为实现/长期回归或删除。

### Qt UI 语义测试复用

产品级Qt UI测试优先复用`tests/ui/support/semantic.py`中的语义Driver。当前入口包括`WorkspaceDriver`、`TimelineDriver`、`MediaPanelDriver`、`PreviewDriver`和`SourceMonitorDriver`；新功能先选择已有owner对应的Driver，只在真实控件或用户工作流新增语义动作、状态查询或有界等待时扩展它。不为单个测试复制Driver或另建并行UI驱动路线。

语义Driver通过稳定`objectName`、可访问名称或owner投影定位真实控件，使用PySide6 `QTest`产生鼠标、键盘、焦点、滑块和拖拽intent，并以有界条件等待观察最终状态。不得用固定屏幕坐标、固定`sleep`、直接修改Project/session、直接调用私有intent handler、直接设置控件值或新增生产测试后门代替真实控件路径。为建立可控失败或异步边界，测试可在现有生产port/controller边界注入fake或延迟，但用户intent和可观察结果仍须经正式Qt路径驱动和断言。

测试按层次保持职责：领域owner/状态机用纯Python或领域单测；独立Widget/QML行为可用聚焦的PySide6/QTest组件测试；正式Workspace用户工作流使用语义Driver。`tests/ui/conftest.py`拥有offscreen `QApplication`与测试间Qt清理边界；测试不另建全局application owner。SSH下的QTest/offscreen通过只是自动回归证据，涉及正式窗口、DPI、hover/真实焦点、native dialog、RHI/backend/device、声音和物理鼠标体验的范围继续按下节人工验证规则处理。

## UI人工验证

决策顺序必须是用户场景与验收结果、owner与模块边界、Contract/API、实现。正式产品入口存在时，人工产品证据只能来自正式入口；tests、examples、tools和benchmarks仅用于回归、artifact、性能或诊断，不能替代产品验收。

涉及UI、Qt、QGraphicsView、鼠标、视觉反馈、布局、选中、拖拽、窗口、menu、toolbar、shortcut、native dialog、主题、composition、continuation响应或`closeEvent`时，默认在自动测试后提醒用户用正式GUI script执行针对性smoke。offscreen通过不等于物理窗口体验已验证。

用户已明确授权：后续真实窗口体验验收可以用自动测试代替其观察。对可自动断言的产品场景，优先通过真实 Workspace 控件、语义 Driver、Qt 渲染及实际 backend 结果完成验收，不再重复等待人工确认；交付与证据标明采用自动验收及其覆盖范围。该授权优先于本文及历史文档中的强制人工观察要求，但不得将 offscreen、fake port 或像素内核结果虚报为物理声音、真实设备/DPI、native dialog 或严格性能证据；未覆盖项继续明确保留。

需要人工复验或用户希望查看时，推荐命令：

```powershell
movix
movix PATH_TO_PROJECT
```

交付必须说明已运行自动测试、PySide6是否缺失/跳过、手动命令和交互清单；检查窗口、轨道/Clip、选择/拖动、静态文字/表格线及控制台traceback。发现视觉或交互问题先作为当前阶段bugfix处理。

### SSH环境下的UI验证延期

当用户明确说明当前为SSH环境时，继续功能实现以及所有可在该环境中可靠执行的自动验证，包括纯Python、Contract、ViewModel、adapter和环境支持的PySide6/QTest/offscreen回归。不得把SSH环境笼统解释为暂停全部UI自动测试；可执行的自动回归仍须按改动风险运行并如实报告。

正式`movix`可见窗口人工验收，以及依赖本地物理Windows console的鼠标/hover/焦点、Alt+Tab、native dialog、窗口生命周期、DPI、RHI/backend/device和正式性能采样，统一标记为`DEFERRED`。不得使用PowerShell UI Automation、RDP、临时GUI harness、tests/examples窗口或offscreen结果替代正式产品证据；Computer Use只是一种可选操作辅助，不是验收authority。

SSH下缺少正式桌面证据不阻塞owner边界独立、自动验证充分的功能开发，但不得据此关闭Product场景、阶段、RHI、性能、发布或完整GUI门。若任务的唯一可验证结果就是正式桌面观察，则在安全检查点停止并标记`DEFERRED`，不得把环境缺口报告为产品缺陷或实现失败。

每个涉及延期GUI证据的交付和子任务回流都必须维护累计人工验收清单，至少包含任务/能力、正式`movix`命令、fixture、前置环境、精确交互步骤、预期可见结果、控制台或artifact检查和证据边界。用户明确说明本地Windows物理console可用后，优先把兼容项目合并为一次正式入口集中验收；用户经正式入口直接观察并逐项确认的结果可作为对应范围的人工证据，但不得扩大到未执行项目。

仅当Qt/UI改动是未接真实入口的私有foundation、现有example不经过该路径，且真实PySide6 offscreen与回归均通过时，禁止为它创建临时窗口或人工harness；明确写明当前无真实产品路径可验收，人工验收延期到首次真实`QMainWindow`、composition或产品入口接线。

## 文档维护

文档按职责维护，不要求每次代码改动都有文档diff：

| 真实变化 | 更新位置 |
| --- | --- |
| 修复实现使之符合既有契约、私有实现或既定要求内的视觉调整 | 通常无文档变化；交付中说明测试与必要人工验证 |
| 用户要求或验收结果改变 | 对应Product条目 |
| 公开语义、格式或不变量改变 | 对应领域Contract；Core到`docs/core/`，Project JSON到`docs/formats/PROJECT_JSON_V0_4.md`，Simple Plan到其Contract |
| 长期owner、依赖或路线改变 | 对应Architecture，满足ADR门槛时才新增ADR |
| 公共名称、owner或导航目标改变 | 对应API Map或文档索引；仅行为改变不滚动同步导航 |
| 阶段能力、完成状态、当前阻塞或下一步改变 | 原位更新Context的一条摘要并链接证据 |

Context只保留当前能力、有效约束、待验收项和下一步，不追加审核流水、任务提示词、历史分支状态或历次测试数字。索引只导航；详细证据记录一次，其余位置链接。API/命令/测试总数由代码与验证输出获得，不在多份文档手工同步；已有历史数字按历史证据理解，不为后续功能回写。Contract的当前规范与有日期历史分开，历史中的“当前/下一步/允许文件”不能充当新任务门禁。缺失或冲突的实际行为条款仍必须处理，不得以精简为名删除。

v0.1-v0.3历史格式只供回看，不指导当前实现。README仅在产品阶段完成、对外入口发布或用户明确要求时更新。普通任务不额外创建“文档收口”批次；验收记录、相关Contract更新和实施交付可在同一轮完成。

新增长文档必须登记`docs/DOCUMENTATION_INDEX.md`。同一大阶段的渐进工作写入现有阶段Plan；顶级阶段只有引入新模块/依赖边、长期领域契约、用户可验证闭环，或无法自然归入当前阶段时才新建。已完成且对应Git历史的Plan不追溯重编。

不为单个子版本新建零散设计文档。跨阶段稳定数据/行为边界按独立领域Contract建档；独立模块内容超出阶段Plan可读范围时建立模块Architecture。ADR仅在三项同时满足时建档：决定难以逆转或替换成本长期显著；对缺少该决策上下文的维护者而言，正确选择并不明显；至少两个真实可行方案之间存在需保存的重要取舍。被替代决定显式归档。ADR记录选择、后果和替换条件，不得写成Contract或自动授权实现。小功能优先写入现有Contract或Plan。

## Git与交付

提交保持聚焦，信息使用简洁的`范围: 中文摘要`，范围名称与正文也使用中文，技术标识保留原文。任何提交都只能显式暂存本任务归属文件。任务完成且验证与风险相称后，若任务允许提交，交付中提醒用户可以提交、概括建议范围并给出建议提交信息；若任务明确禁止提交，则明确保持未暂存并等待复审，不得用通用提醒覆盖任务停止线。

交付报告修改文件、公开行为变化、验证结果、未覆盖风险、人工验证状态及下一安全动作。

## Skills策略

项目事实仍由本文件和`docs/`拥有，不塞入skill。仅把流程稳定、跨对话复用且无法从仓库自然推断的工作流做成repo-local skill。产品/架构战略调查、决策、子任务发布和回流复审使用`.agents/skills/movix-strategy/SKILL.md`；普通实现不得因skill存在而重复战略门。

## Qt UI 国际化前向规则

- 新增或修改的用户可见静态 Qt UI 文本必须使用既有 Qt i18n 路径。
- 技术标识、时间码、数值格式和用户提供数据不翻译。
- QSS 不拥有文案或翻译；Widgets/QML 不得建立第二 translator owner。
