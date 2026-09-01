# Repository Guidelines

## 沟通、启动与授权

默认中文沟通，用户明确要求英文除外；代码标识符、模块名、文件名、公共API和提交信息沿用项目英文风格。

每个新任务先完整读取本文件，再读取`docs/PROJECT_CONTEXT.md`，然后按`docs/DOCUMENTATION_INDEX.md`只读取相关Product、Accepted Architecture、ADR、Contract、代码和测试。开始任何写入前必须核实：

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

来源冲突时停止，列出冲突与影响并请用户确认意图；不得静默选边、并列authority或同时改多处掩盖冲突。实施公开行为、格式、模块边界或长期决策前，明确目标/非目标、owner/依赖、关键不变量/验收及需同步的Contract、阶段文档或ADR。交付报告公开行为变化、测试、风险和人工验证。

## 战略门与任务拆分

以下工作首次实施前必须调用repo-local`$movix-strategy`完成战略门：

```text
新的产品能力或用户工作流
跨模块复用的通用foundation或公共边界
技术路线、长期owner、持久schema或跨owner原子事务变化
Product、Accepted Architecture、ADR或Contract仍有实质未决项
```

已有Product/PRD、Accepted Architecture和Contract足以锁定边界后，后续局部实现、普通bugfix、测试补齐和私有局部改动直接实施，不重复建立设计批。审核只把违反Product或Accepted Architecture/Contract、Contract自相矛盾、不可实现、数据损坏、双owner或错误提交风险视为阻塞；命名偏好、措辞润色和非必要增强不阻塞。`DECIDED`不等于`Accepted`，具体流程与状态词由该skill定义。

设计、实施、审核和验证任务不设固定时长上限。任务按单一可验证结果、owner边界和原子性组织；不得仅因预计时长、token或对话长度把一个连贯用户结果机械拆碎。只有任务包含多个可独立验收结果、文件或owner范围冲突、需要新增权限或外部环境，或继续执行会降低可审查性与安全性时才拆分。每个任务须给出单一目标/非目标、前置成果、Product/PRD及需求/场景ID、允许文件、依赖/不变量、交付物、聚焦验证、安全停止线和提交/发布授权。没有直接Product/PRD锚点时明确说明，工程批次ID不得冒充PRD编号。

当任务无法在当前授权和环境内安全完整交付，或出现上述拆分条件时，在可解释的安全检查点停止并回流真实diff、完成内容、测试证据、剩余风险和下一拆分建议。不得为赶工缩减验收、跳过测试、扩大范围或保留fallback。战略总对话发布子任务时同时提供可直接复制的新对话提示词；子任务结论、未决项和阶段影响必须回流，长期事实仍写入其owner。

## 集成、foundation与原子切换

跨多个子任务且长期占用工作树的硬切换使用`integration/*`分支或独立worktree，稳定分支只接收通过最终门的结果。即使剩余consumer未迁移、全仓有已登记预期失败，也只有单批聚焦测试、`git diff --check`和归属审计全部通过后，用户才能授权checkpoint commit。checkpoint必须同时满足：

```text
分支、提交说明和PROJECT_CONTEXT均标明“集成未完成，不得合并或发布”
记录本批通过的聚焦测试、预期失败和剩余consumer
只显式暂存本战略门归属文件
不增加兼容字段、双owner、双writer、fallback或第二产品路径制造全仓绿色
```

checkpoint只是恢复、审查和协作锚点，不代表功能、Product场景或战略门完成。只有最终接线、旧路线删除扫描、全量测试、必要人工验收和战略审核均通过，才可整理或squash并建议合入稳定分支。

后续能力按以下阶段推进：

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
movix.media    可依赖core和optional PyAV；不依赖program/preflight/Qt/app/editing
movix.preflight 只依赖core/program/media公共纯值和标准库；不依赖app/export/Qt/PyAV/backend
movix.export   可依赖core/program/media公共API/preflight公共纯API；纯plan/profile/capability不依赖PyAV，只在backend边界使用optional PyAV；不依赖app/editing/Qt
movix.ui及viewmodel 可依赖core；保持纯Python且不依赖PySide6
movix.app      可依赖core/editing/program/media公共API/preflight公共纯API/ui纯Python边界；不直接依赖PyAV/PySide6
movix.ui.qt    可依赖core/ui/app/media/export公共API与PySide6；只在既有adapter边界使用optional PyAV
movix.ui.qt.application composition root可依赖core/compiler/app/export/ui.qt，由movix启动
examples       仅是开发/兼容consumer
```

Core是工程真相；Compiler只生成合法Core Project；editing只经Core领域边界修改工程，不保存Qt/PyAV对象；UI只是Core/app状态的视图和intent来源，QGraphicsItem不得成为工程数据源。Qt/PyAV对象不得进入Core、Project JSON或editing history。工程时间必须使用`Time`、`FrameRate`和`TimeRange`，不得用float。

## 依赖选择、复用与公共API

成熟问题先评估现有依赖和第三方库，尤其是GUI/图形、视频编解码/播放/导出、音频、OTIO/FCPXML、图片、字体、布局和序列化。Movix Timeline Core模型、Project/Timeline/Track/Clip语义、AI Plan编译和强绑定Timeline的ViewModel布局可自研。

新增依赖前说明问题、成熟替代、选择理由、runtime/optional/dev归类及是否污染`movix.core`。Core尽量无第三方运行时依赖，compiler只依赖core和标准库，Qt依赖留在`movix.ui.qt`，媒体复杂能力不得在Core手写。重大库选择或长期架构决策按ADR门槛记录。

新增API、helper、类型、常量、配置或变量前，搜索`src`、`tests`、`docs`、对应`__init__.py`和测试helper。不得因名称不同重复概念或跨模块复制同义常量，不得新增`utils.py`、`helpers.py`、`common.py`或`misc.py`杂物箱。helper靠近使用者，稳定跨模块复用才上移；名称须表达领域职责。复用会使语义不清时，先说明差异再新增明确概念。

公共API必须由package `__init__.py`显式导出，代码`__all__`是最终oracle且需验证唯一性、准确名称和公共入口导入。新增、删除、重命名或改变公共API时同步检查owner module、`__init__.py`、`__all__`、详细Contract、Package API Map和公共导入/导出契约测试。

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
foundation/局部实现：受影响domain、Contract、dependency和diff扫描
consumer接线：相关跨domain集成测试与旧路线删除扫描
owner/schema/公共API cutover：完整pytest、migration/round-trip和公共导入面
真实产品入口：自动测试后用正式movix入口人工smoke
```

依赖安装、全量测试、平台测试和人工smoke可拆为独立验证子任务；等待时间不得迫使实现牺牲正确性。纯性能探索、容量测量和优化对比使用`benchmarks/`或`tools/perf/`、固定fixture和独立命令，不进入默认pytest，也不污染公共API或Project真相。只有Product锁定性能验收时，才按指定设备、负载、cold/warm和可重复性形成正式证据；临时实验最终转为实现/长期回归或删除。

## UI人工验证

决策顺序必须是用户场景与验收结果、owner与模块边界、Contract/API、实现。正式产品入口存在时，人工产品证据只能来自正式入口；tests、examples、tools和benchmarks仅用于回归、artifact、性能或诊断，不能替代产品验收。

涉及UI、Qt、QGraphicsView、鼠标、视觉反馈、布局、选中、拖拽、窗口、menu、toolbar、shortcut、native dialog、主题、composition、continuation响应或`closeEvent`时，自动测试后必须提醒用户用正式GUI script执行针对性smoke。offscreen通过不等于UI完成。推荐命令：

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

文档是契约。公开行为或格式变化须同步owner：Core语义到`docs/core/`；Project JSON到`docs/formats/PROJECT_JSON_V0_4.md`，v0.1-v0.3历史格式只供回看，不指导当前实现；Simple Plan到其格式Contract；模块边界到`docs/architecture/`；当前阶段到`docs/PROJECT_CONTEXT.md`；公共导入面到`docs/PYTHON_PACKAGE_API_MAPS.md`及包地图。仅阶段能力、完成状态或下一步真实变化时更新Context；README仅在产品阶段完成、对外入口发布或用户明确要求时更新。

新增长文档必须登记`docs/DOCUMENTATION_INDEX.md`。同一大阶段的渐进工作写入现有阶段Plan；顶级阶段只有引入新模块/依赖边、长期领域契约、用户可验证闭环，或无法自然归入当前阶段时才新建。已完成且对应Git历史的Plan不追溯重编。

不为单个子版本新建零散设计文档。跨阶段稳定数据/行为边界按独立领域Contract建档；独立模块内容超出阶段Plan可读范围时建立模块Architecture。ADR仅在三项同时满足时建档：决定难以逆转或替换成本长期显著；对缺少该决策上下文的维护者而言，正确选择并不明显；至少两个真实可行方案之间存在需保存的重要取舍。被替代决定显式归档。ADR记录选择、后果和替换条件，不得写成Contract或自动授权实现。小功能优先写入现有Contract或Plan。

## Git与交付

提交保持聚焦，信息使用简洁的`scope: summary`。任何提交都只能显式暂存本任务归属文件。任务完成且验证与风险相称后，若任务允许提交，交付中提醒用户可以提交、概括建议范围并给出建议提交信息；若任务明确禁止提交，则明确保持未暂存并等待复审，不得用通用提醒覆盖任务停止线。

交付报告修改文件、公开行为变化、验证结果、未覆盖风险、人工验证状态及下一安全动作。

## Skills策略

项目事实仍由本文件和`docs/`拥有，不塞入skill。仅把流程稳定、跨对话复用且无法从仓库自然推断的工作流做成repo-local skill。产品/架构战略调查、决策、子任务发布和回流复审使用`.agents/skills/movix-strategy/SKILL.md`；普通实现不得因skill存在而重复战略门。
