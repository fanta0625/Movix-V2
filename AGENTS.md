# Repository Guidelines

## 语言与协作约定

本仓库默认使用中文沟通。除非用户明确要求英文，否则 Agent 的阶段性说明、最终总结、计划、代码解释和文档说明都应使用中文。

代码标识符、模块名、提交信息和公共 API 按项目已有英文命名风格保持不变。不要把 Python 类名、函数名、文件名翻译成中文。

## AI 协作与真实来源

AI 编程时，文档与代码各自承担不同职责，不能相互替代：

```text
产品目标、架构边界和长期决策：当前 Product / Architecture 文档或 ADR 为准。
公开行为、数据格式和不变量：Contract 文档与契约测试共同为准。
当前实际运行行为：代码与测试结果为准。
当前阶段状态和下一步：docs/PROJECT_CONTEXT.md 为准。
已完成的阶段 Plan：只解释历史，不覆盖当前契约或当前上下文。
聊天记录：不是仓库的长期真实来源。
```

当上述来源出现冲突时，Agent 必须指出冲突，不得静默选择或同时修改多个来源掩盖问题；先与用户确认应保留的意图，再同步实现、测试和文档。

涉及公开行为、格式、模块边界或长期决策的任务，实施前必须明确：

```text
目标与非目标
涉及模块和依赖边界
关键不变量与验收场景
需要更新的契约、阶段文档或 ADR
```

交付时必须说明：修改的公开行为、测试证据、未覆盖的风险以及需要用户手动验证的内容。

已有Product/PRD、Accepted Architecture与Contract足以确定实现边界时，默认直接进入实现，不为普通功能、bugfix、测试或私有局部改动额外建立设计批。只有公共API、持久化schema、长期owner、跨owner原子事务仍存在实质未决项时，才设置独立设计门。

战略审核只将以下问题判为阻塞：违反Product或Accepted Architecture/Contract、Contract内部自相矛盾、方案不可实现，或存在数据损坏/双owner/错误提交风险。命名偏好、措辞润色和非必要增强不得阻塞。设计子任务交付前必须反向检查状态矩阵完整性、DTO能否表达全部结果、外部副作用前后边界及revision推进条件；返修复审优先验证已列问题，不得借复审继续扩写无关设计。

当战略总对话确定需要拆分新的设计或实施子任务时，Agent 必须在建议拆分的同时提供一段可直接复制到新对话的子任务提示词。提示词至少包含：

```text
明确目标和非目标
当前阶段、前置成果和需要优先阅读的文档
模块边界与不得破坏的不变量
预期交付物、测试或手动验收要求
是否只做设计，或允许开始实现
```

子任务完成后，其结论、未决问题和对阶段状态的影响必须回流至战略总对话；长期事实仍以仓库文档为准。

战略总对话默认只负责：用白话说明目标与阶段差距、拆分设计或实施子任务、发布可复制提示词，以及复审子任务回流。用户开始执行该提示词时，默认表示子任务已经发布；只有用户明确要求“你直接执行”或表达同等意思时，战略总对话才亲自修改仓库。不得因为战略总对话已经接受设计、给出授权建议或写出提示词，就自行越过该执行边界。

面向用户与面向子任务采用不同表达层级：

```text
战略总对话：先用白话说明用户要得到什么、为什么现在做、做完后还缺什么。
子任务提示词：使用准确Contract术语、目标/非目标、owner、依赖、不变量、验收和停止线。
```

不能要求用户通过阅读内部Contract才能理解本轮要做什么；也不能为了白话沟通而把正式子任务边界写得含糊。

战略总对话发布下一阶段或子任务时，必须同时标明直接相关的Product/PRD文档及需求或验收场景ID，并用白话说明需求、本批能完成什么和仍不完成什么；没有直接Product/PRD锚点时须明确说明，工程批次ID不得冒充PRD编号。

## 子任务时长与拆分规则

战略总对话发布的单个设计、实施、审核或验证子任务，预计有效工作时间默认不得超过2小时。

如果任务在发布前预计超过2小时，战略总对话必须先拆分为多个边界明确、可顺序回流的子任务。每个子任务必须说明：

```text
单一主要目标与非目标
前置成果和允许修改的文件范围
不得破坏的不变量
预期交付物
聚焦测试或验证
时间预算内无法完成时的安全停止线
当前结果是否允许提交或发布
```

实际执行接近时间预算仍未完成时，子任务必须在可解释的安全检查点停止，回流真实diff、已完成内容、测试证据、剩余风险和下一拆分建议；不得通过缩减验收、保留fallback、跳过测试或扩大改动范围来赶工。

大型原子战略门允许拆成多个顺序实施子任务，共同累积为一个最终changeset。跨多个子任务、预计长期占用工作树的硬切换，默认使用专用`integration/*`分支或独立worktree保存，不再长期依赖单个未提交dirty工作树。稳定分支仍只接收完成最终集成门的结果。

专用集成分支允许在单批聚焦测试、`git diff --check`和归属审计通过后创建checkpoint commit，即使后续调用方尚未迁移、全仓测试存在已登记的预期失败。此类checkpoint必须同时满足：

```text
分支、提交说明和PROJECT_CONTEXT明确标记“集成未完成，不得合并或发布”
记录本批通过的聚焦测试、预期失败和剩余调用方
不为制造全仓绿色而增加兼容字段、双owner、双writer、fallback或第二产品路径
只显式暂存本战略门归属文件；不得使用git add -A夹带共享工作树中的其他改动
```

checkpoint commit只提供恢复、审查和协作锚点，不代表功能、Product场景或战略门完成。只有最终集成、删除扫描、全量测试、必要人工验收和战略审核全部通过后，才允许整理或squash集成分支并建议合入稳定分支。Agent仍只有在用户明确授权提交时才能创建checkpoint或最终提交。

### 稳定地基、消费者就绪与原子接线

后续功能默认采用以下顺序，不能把“先做地基”解释为长期堆积只被测试消费、尚无真实产品路径的验证性代码：

```text
1. 稳定地基：添加长期owner明确的生产类型、codec、纯算法和port
2. 消费者就绪：真实consumer准备好消费最终边界，但暂不切产品owner或持久schema
3. 原子接线：同批切owner/schema/writer及全部consumer，并删除旧路线
4. 产品闭环：接入真实入口、失败状态、恢复、保存重开和人工验收
```

稳定地基和消费者就绪阶段必须保持additive、生产可用且与当前全仓行为兼容；不得提前删除当前owner、切换持久schema或让稳定分支进入已知全仓失败。每项foundation必须说明它的最终生产consumer、下一接线门和不再需要时的删除条件；没有明确consumer的候选DTO、adapter、API、vector或test seam不得进入`src/`。测试可以从owner module验证尚未公开的生产foundation，但测试本身不能成为该foundation存在的唯一理由。

持久owner、schema或公共行为的破坏性切换只能在地基和全部consumer准备完成后开始。若最终cutover仍过大，应继续前置准备consumer，而不是先切Core owner再让其余包长期追赶。cutover开始后可以使用专用集成分支checkpoint防丢失和便于审查，但该例外不能成为常规功能开发方式；任务必须持续推进到删除旧路线、全仓绿色和产品闭环，不得以“foundation完成、后续继续迁移”作为终点，也不得在未完成cutover期间叠加无关功能开发。

当前公开API清单、API Map和阶段完成状态只登记已实现且对真实生产consumer有稳定价值的能力；独立且完整的可复用公共边界不强制等待UI入口，但不得只被测试消费。Contract可以提前锁定未来公开行为和候选名称，但必须明确标记为计划中或尚未实现，不得计入当前API或阶段完成声明。不得为了测试方便公开类型、增加test-only生产入口、保留shadow owner，或使用假adapter、双跑、fallback和兼容字段制造“已接线”外观。

验证按风险分层，避免每个小批次机械重复全仓验证：

```text
稳定地基/局部实现：受影响domain测试、Contract测试、dependency和diff扫描
consumer接线：相关跨domain集成测试与旧路线删除扫描
owner/schema/公共API cutover：完整pytest、migration/round-trip和公共导入面验证
真实产品入口：自动测试后使用正式movix入口人工smoke
```

长期行为、不变量和回归必须保留在`tests/`。纯性能探索、容量测量或优化对比应优先使用独立`benchmarks/`或`tools/perf/` harness、固定fixture和独立命令，不进入默认`pytest`，也不得为测量方便污染公共API或Project真相；只有性能结果本身属于已锁定Product验收条件时，才按对应PRD的设备、负载、cold/warm和可重复性要求形成正式证据。临时实验不得进入`src/`，结论确认后必须转为正式实现/长期回归或删除。

依赖安装、全量测试、平台测试和人工smoke可以单独拆为验证子任务；机器等待时间不应迫使实施任务牺牲正确性。共享工作树中的并行子任务仍必须遵守文件范围不重叠的要求。

所有Agent共享同一工作区。开始任务前必须检查`git status`和相关diff，区分基准、已有子任务产物与本任务允许范围；不能仅因为改动不是当前Agent产生就把它当作无关用户改动。并行任务必须使用不重叠的文件范围；无法避开时先等待相关子任务回流。不得恢复、覆盖、格式化、提交或夹带其他任务的改动，也不得把共享dirty worktree中的全部diff都声称为本任务产物。

开始新任务前，优先读取：

```text
docs/PROJECT_CONTEXT.md
```

然后只读取和当前任务相关的详细文档，不要每次通读全部 docs。

### 首次正式发布前兼容政策

首次正式发布前，所有开发期artifact默认没有向后兼容义务。schema编号、测试fixture、example和smoke文件只是当前开发工具、回归证据或本地验收材料，不构成发布承诺、外部格式保证或长期支持窗口。具体政策与唯一真实来源见[ADR-0006](docs/adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。

技术路线变化时，允许在受影响能力内执行原子破坏性替换。切换必须同批接线全部真实consumer，并删除旧owner、reader、writer、migration、fallback、兼容字段和旧测试oracle；不得为了保持稳定分支暂时可运行而增加双owner、双writer、兼容adapter、shadow字段或第二产品路线。旧Contract、Plan或历史文档中的兼容文字，除非有明确登记的外部数据/用户/集成、支持期限和退出条件，只能解释当前开发事实或待supersede决定，不能自行形成发布义务。

任何新兼容决定都必须显式supersede旧Contract的对应决定，并在所有相关真实来源中收口；不得让两个兼容政策并列。当前v0.1-v0.3 Project兼容决定已进入待supersede状态，相关Media admission工作按ADR-0006登记的暂停边界处理。

## 项目结构

Movix v2 是 Python 3.11+ 项目，使用 `src/` layout。

当前主要模块：

```text
src/movix/core/       Project、Timeline graph、时间、Project JSON与Core编辑语义
src/movix/compiler/   Simple Plan JSON -> Core Project
src/movix/editing/    平台无关编辑事务、history与session能力
src/movix/program/    平台无关Program Semantic Evaluation与共同capability requirements
src/movix/media/      媒体probe/import、binding、audio time与可选PyAV边界
src/movix/export/     Export plan、profile/capability、backend与job coordination
src/movix/app/        Document/command/preview/storage等应用协调与composition边界
src/movix/ui/         纯UI intent、ViewModel及Qt adapter/rendering
examples/             可运行演示与开发/兼容薄委托；正式composition入口为movix
tests/                按core/compiler/editing/media/export/app/ui分域的契约与回归测试
docs/                 Product、Architecture、ADR、Contract、API地图与当前上下文
```

文档已经分级：

```text
docs/DOCUMENTATION_INDEX.md     文档总索引
docs/PROJECT_CONTEXT.md         当前短上下文入口
docs/PYTHON_PACKAGE_API_MAPS.md 当前所有Python包公共导入面地图
docs/product/                   产品定位
docs/architecture/              阶段架构
docs/adr/                       长期架构决策
docs/core/                      Core 规格和 Python API
docs/editing/                   editing领域Contract
docs/formats/                   Project JSON / Simple Plan JSON
docs/media/                     媒体与音频时间Contract
docs/export/                    Export Contract
docs/app/                       app lifecycle、routing与API地图
```

## 模块边界

必须保持依赖方向清晰：

```text
movix.core          不依赖compiler、editing、program、preflight、media、export、app或ui
movix.compiler      可以依赖core
movix.editing       只依赖core和标准库
movix.program       只依赖core和标准库；不依赖preflight、media、app、export、Qt、PyAV或backend
movix.media         可以依赖core与optional PyAV；不依赖program、preflight、Qt、app或editing
movix.export        可以依赖core、program、movix.media公共API，并在preflight实现后依赖其公共纯API；只在backend边界使用optional PyAV；纯plan/profile/capability层不依赖PyAV，整个包不依赖app、editing或Qt
movix.ui / viewmodel 可以依赖core；保持纯Python且不依赖PySide6
movix.app           可以依赖core、editing、program、ui的纯Python边界及media公共API，并在preflight实现后依赖其公共纯API；不得直接依赖PyAV/PySide6
movix.ui.qt         可以依赖core、ui/viewmodel、app/media/export公共API与PySide6；只在既有adapter边界使用optional PyAV
examples            是开发/兼容调用方；正式composition root为`movix.ui.qt.application:main`，由GUI script `movix`启动
```

`REVIEW-DESIGN-PROGRAM-CONSUMER-PREFLIGHT-ADAPTERS-001C = Accepted`固定以下依赖边；`src/movix/preflight/`已实现并公开当前纯API。该Accepted边界不把未实现候选名称登记为公共API，也不授权越过其纯边界开始其他未完成cutover：

```text
movix.preflight -> core + program + media公共纯值 + 标准库
app / export -> preflight公共纯API（仅在package实现并公开后）
core / program / media -X-> preflight
preflight -X-> app / export / Qt / PyAV / 具体backend
```

当前核心原则：

```text
Core 是工程真相。
Compiler 只生成合法 Core Project。
editing只通过Core领域边界改变工程，不保存Qt/PyAV对象。
UI只是Core/app状态的视图和intent来源，不持有工程真相。
QGraphicsItem 不能成为工程数据源。
```

## 第三方库与造轮子规则

遇到成熟第三方库已经稳定解决的问题时，不要默认自研。实现前先评估现有库、项目已有依赖和模块边界。

优先评估成熟库的领域：

```text
GUI 框架和图形渲染
视频解码、编码、播放、导出
音频处理和波形分析
行业格式互操作，例如 OTIO、FCPXML
图片处理、字体、布局、序列化校验等通用基础设施
```

允许自研的领域：

```text
Movix Timeline Core 的领域模型
Project / Timeline / Track / Clip 的核心语义
AI Plan 到 Timeline 的编译规则
ViewModel 中与 Movix Timeline 强绑定的布局数据
```

新增第三方依赖前必须说明：

```text
要解决什么问题
是否已有成熟库
为什么选这个库
放入 runtime dependency、optional dependency 还是 dev dependency
是否会污染 movix.core
```

默认规则：

```text
movix.core 尽量保持无第三方运行时依赖。
movix.compiler 默认只依赖 movix.core 和标准库。
movix.ui.qt 可以依赖 PySide6。
视频、音频、行业格式等复杂能力优先评估成熟库，不在 Core 中手写。
```

重大库选择或长期架构决策后续应记录为 ADR，而不是只留在对话里。

## API 与工具函数复用规则

新增公开 API、内部 helper、utils、类型、常量、配置项或变量名前，必须先搜索项目中是否已有相同或相近能力。

优先检查：

```text
src/movix/core/
src/movix/compiler/
src/movix/editing/
src/movix/media/
src/movix/export/
src/movix/app/
src/movix/ui/
对应模块的 __init__.py
tests 中已有 helper
docs 中对应契约
```

默认搜索方式：

```powershell
rg "candidate_name|similar_name|concept_keyword" src tests docs
rg --files src tests docs
```

规则：

```text
不要因为名字不同就重复实现相同概念。
不要在多个模块里各自定义含义相同的常量。
不要新增 vague helpers，例如 utils.py、helpers.py、common.py、misc.py。
helper 应靠近使用它的模块，只有被多个模块稳定复用时才上移。
公开 API 必须通过对应包的 __init__.py 明确导出。
新增公开 API 前必须确认是否需要文档和测试。
如果复用已有 API 会导致设计不清，先说明差异，再新增更明确的类型或函数。
```

允许的明确 helper 文件名示例：

```text
_validation.py
_project_json.py
time_mapping.py
```

这些文件名必须表达具体领域职责，不能成为杂物箱。

## 公共 API 地图与数据结构契约规则

Package API Map 是包公共导入面的**当前导航**，不是计划 API 登记表、运行时 manifest 或全项目数据结构大全。只有已经实现、已经公开，并且能够从该包约定的公共入口导入的名称，才能进入对应 API 地图及当前公开数量。

全包入口见`docs/PYTHON_PACKAGE_API_MAPS.md`；`movix.app`的134项详细能力族另见`docs/app/APP_PYTHON_API_V0_1.md`。代码`__all__`始终是当前名称的最终oracle，地图只做导航。

计划中但尚未实现或尚未公开的公共候选名称，包括已经存在于 owner module 的私有 foundation，只能保留在对应 Design、Plan 或 Contract 文档中。不得因为设计已经锁定、私有 foundation 已有代码或定向测试已经通过，就提前把名称加入当前 API 地图、当前公开数量或阶段完成声明。

Package API Map 只承担以下导航职责：

```text
列出当前公共名称
标明 owner module
按能力族概括简要职责
链接详细 Contract 与契约测试入口
```

API 地图不得重复定义完整字段、枚举值、Protocol 细节、状态机、错误模型、revision 规则、continuation 语义或行为矩阵，也不得逐步演变为全项目数据结构汇总。DTO、enum、Protocol、状态模型、revision owner、错误模型、continuation 和行为矩阵由对应领域或 owner module 的详细 Contract 拥有；API 地图只指向这些真实来源。

不得创建全局且持续膨胀的 `DATA_STRUCTURES`、`MODELS` 或类似汇总文档。一组数据结构出现以下一个或多个边界时，应评估是否建立独立领域 Contract：

```text
形成独立 owner module
存在跨模块公共 Protocol
拥有独立状态、revision、错误或 continuation 模型
需要跨阶段长期复用
详细内容已经明显超出父阶段或父契约的可读范围
```

是否拆分必须结合 owner 边界、长期契约价值与父文档可读性共同判断，不设置机械的行数阈值，也不因满足单个条件就自动新建文档。新建独立 Contract 仍必须满足“文档维护规则”中的独立文档门槛，并登记到 `docs/DOCUMENTATION_INDEX.md`；小功能优先留在已有领域 Contract 或阶段文档的合适章节中。

新增、删除、重命名或改变公共 API 时，必须同步检查：

```text
owner module
package __init__.py 的显式导入
__all__
对应详细 Contract
Package API Map
公共导入 / 导出契约测试
```

只有阶段能力、完成状态或下一步实际变化时，才更新 `docs/PROJECT_CONTEXT.md`。公共 API 测试应直接验证代码公开面，例如 `__all__` 的唯一性、准确名称和公共入口导入；不得把 Markdown API 地图解析成运行时 manifest、测试 oracle 或代码真相。私有 foundation 可以从 owner module 进行定向测试，但在完整公共能力完成前仍属于内部实现，不得仅因代码可导入就登记为公共 API。

## 开发命令

pytest 是项目默认测试框架，通过开发依赖安装：

```powershell
python -m pip install -e ".[dev]"
```

默认测试命令：

```powershell
python -m pytest
```

运行示例：

```powershell
python examples\simple_plan_to_project.py
```

如果需要以 editable 模式安装：

```powershell
python -m pip install -e .
```

不要依赖系统全局安装的 pytest；测试前应通过 `python -m pip install -e ".[dev]"` 安装项目声明的开发依赖。

## 代码风格

使用 4 空格缩进、类型注解和显式导入。

现有 Core 值对象倾向于：

```python
@dataclass(frozen=True, slots=True)
```

领域校验失败使用：

```python
CoreError
ErrorCode
```

时间相关逻辑必须使用：

```python
Time
FrameRate
TimeRange
```

不要用 float 表示工程时间。

命名约定：

```text
模块 / 函数 / 变量：snake_case
类 / 枚举：PascalCase
私有 helper：前缀 _
```

公共 API 导出需要同步维护对应包的 `__init__.py`。

## 测试规则

测试默认使用 pytest 风格。

约定：

```text
测试文件：test_*.py
测试函数：test_*
测试模块按领域分组
```

新建或实质修改的测试优先使用普通测试函数、fixture、`pytest.mark.parametrize` 和 `pytest.raises`。

已有的 `unittest.TestCase` 契约测试可由 pytest 继续收集；除非修改范围已覆盖整个测试文件，不要仅为语法迁移制造无行为变化的大型 diff。

断言领域错误时优先使用：

```python
expect_core_error
```

修改以下内容时必须补充或更新测试：

```text
Core 行为
时间和帧率规则
Project JSON 保存 / 加载
Simple Plan Compiler 输出
公开 API
```

## UI 手动验证规则

产品与工程决策顺序：

```text
用户场景与验收结果
→ owner和模块边界
→ Contract/API
→ 实现

决策顺序：先产品，后技术。
```

已存在正式产品入口时，人工产品验收只能以正式入口作为完成证据。tests/、examples/、tools/和benchmarks/中的脚本只用于自动回归、artifact生成、性能测量或失败诊断；除非Product/Contract明确要求，不得提升为额外人工验收门槛，也不得替代正式入口。

涉及 UI、Qt、QGraphicsView、鼠标交互、视觉反馈、布局、选中态、拖拽或窗口行为的改动，完成自动测试后必须提醒用户进行手动 smoke test。

Agent 不应把 offscreen 测试通过等同于 UI 已完成。

### 私有 foundation 的人工验收延期

当一次 Qt/UI 改动同时满足以下全部条件时：

```text
1. 改动仅为私有 foundation，尚未接入真实产品入口；
2. 现有可运行 example 不会经过该改动路径；
3. 相关真实 PySide6 offscreen 测试和回归测试均已通过。
```

不得为此创建临时验证窗口、临时人工 harness，也不得运行不经过改动路径的形式化 smoke。人工产品验收必须明确延期至首次接入真实 `QMainWindow`、composition 或产品入口的批次；交付中必须说明尚未完成人工产品验收及遗留风险。

一旦改动接入以下任一真实产品路径，仍必须安排针对性人工测试：

```text
可见 Widget 或布局
menu、toolbar、shortcut
native dialog 产品接线
主题和视觉状态
composition root
continuation 期间窗口响应
产品 QMainWindow.closeEvent
真实产品窗口生命周期
```

UI 任务完成时，最终回复必须包含：

```text
已运行的自动测试
是否因为 PySide6 缺失而跳过 Qt 测试
建议用户运行的手动命令
需要手动检查的交互清单
```

满足上述“私有 foundation 的人工验收延期”条件时，手动命令和交互清单应改为明确说明“当前没有真实产品路径可验收，人工验收延期至首次真实入口接线”，不得虚构临时验收命令。

如果手动测试发现视觉或交互问题，不应进入下一阶段，应先作为当前阶段 bugfix 处理。

推荐正式产品 UI 手动命令：

```powershell
movix
movix PATH_TO_PROJECT
```

产品窗口、菜单、toolbar、shortcut、native dialog、主题、Window Chrome、lifecycle 及 composition 的验收必须使用正式 GUI script `movix`。`examples` 只在任务本身验证 example 兼容性时使用，不作为当前产品 UI 或正式人工验收入口。

示例检查项：

```text
窗口能打开
轨道和 Clip 正常显示
点击 / 选中状态正常
拖动反馈正常
静态文字和表格线不会消失
控制台没有 traceback
```

## 文档维护规则

文档是项目契约的一部分。

修改公开行为或格式时，必须同步更新相关文档：

```text
Core 语义 -> docs/core/
Project JSON -> docs/formats/PROJECT_JSON_V0_4.md（当前唯一格式；v0.1-v0.3仅作为历史文档回看，不指导实现）
Simple Plan -> docs/formats/SIMPLE_PLAN_JSON_V0_1.md
模块边界 -> docs/architecture/
当前阶段状态 -> docs/PROJECT_CONTEXT.md
公共Python导入面 -> docs/PYTHON_PACKAGE_API_MAPS.md及对应包地图
```

新增长文档时，必须在：

```text
docs/DOCUMENTATION_INDEX.md
```

登记。

阶段计划文档按大版本聚合维护：

```text
v0.3.1、v0.3.2、v0.3.3 等同一大阶段的子版本
默认作为章节写入同一份阶段计划文档，
例如 docs/architecture/MOVIX_V2_V0_3_PLAN.md。
```

阶段版本颗粒度规则：

```text
顶级阶段版本（例如 v0.7、v0.8）应代表产品闭环、模块边界、
长期领域语义或架构能力的明显变化；不要仅因增加一个相邻功能就升级顶级版本。

同一能力族中的渐进实现应作为子版本或子章节维护。例如：

v0.7.1 delete undo/redo
v0.7.2 split undo/redo
v0.7.3 Qt 交互与验收

默认继续写入 docs/architecture/MOVIX_V2_V0_7_PLAN.md。
```

创建新的顶级阶段文档前，必须先确认至少一项成立：

```text
引入新的模块或依赖边界
建立新的长期领域契约
形成新的用户可验证闭环
无法作为当前阶段的自然后续表达
```

若以上条件均不成立，默认作为当前阶段的子章节，不新建顶级版本文档。

已经完成并与 Git 历史对应的阶段文档不追溯合并或重新编号；
本规则只约束后续阶段。

不要仅因一个子版本功能而新建独立设计文档，例如：

```text
MOVIX_V2_V0_3_4_COORDINATOR.md
MOVIX_V2_V0_3_5_SAVE.md
```

只有下列情况才建立独立文档：

```text
跨多个阶段且长期稳定的领域契约或数据格式
独立模块的完整架构说明，内容已超出阶段计划的可读范围
ADR 或需要单独归档的被替代决策
```

新增内容前先检查已有阶段计划文档是否已有合适章节；优先补充、修订或标记其状态，而不是拆分为更多零散文件。

`README.md`只作为项目级最终入口。本阶段不随每个内部设计、foundation或迁移批次滚动同步；除非用户明确要求，等产品阶段完成或对外入口需要统一发布时再集中校准。

## Git 约定

提交信息使用简洁的 `scope: summary`：

```text
docs: organize documentation hierarchy
core: add timeline validation
compiler: support simple plan metadata
tests: cover project json round trip
examples: add simple plan demo
```

保持提交聚焦。不要把无关重构、格式化和功能改动混在同一个提交里。

当 Agent 判断一个功能阶段或用户要求的任务已经完成，并且已执行与风险相称的测试、文档更新和必要的手动验收后，必须在最终交付中主动：

```text
提醒用户可以提交 Git
概括建议提交包含的改动范围
给出一个与实际变更一致的 scope: summary 提交信息
```

Agent 不得仅因阶段完成就自行执行 git commit；只有用户明确要求提交时才执行。

## Skills 使用策略

不要一开始就创建大量 Codex skills。

当前优先级：

```text
AGENTS.md              项目级协作规则
docs/PROJECT_CONTEXT.md 当前项目短上下文
docs/DOCUMENTATION_INDEX.md 文档地图
```

只有当某类任务反复出现、流程稳定、跨对话复用价值明显时，再创建 skill。

适合以后抽成 skill 的候选：

```text
Movix Core 契约开发流程
Movix 文档维护流程
Movix UI ViewModel 开发流程
Movix release/checklist 流程
```

skill 应保持短小，只放 Agent 不容易从仓库上下文自动推断出的流程。详细项目事实仍应放在 docs，而不是塞进 skill。
