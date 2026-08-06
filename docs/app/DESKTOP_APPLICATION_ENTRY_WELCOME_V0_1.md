# Desktop Application Entry / Welcome v0.1

## 1. 文档状态与真实来源

- 状态：**Accepted；`REVIEW-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B = Accepted`**。
- 初始设计任务为 `DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001`；`REPAIR-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001A` 完成入口、argv、QApplication、event-loop、PPC 与跨平台边界返修；`REPAIR-DESIGN-DESKTOP-APPLICATION-ENTRY-WELCOME-001B` 完成零标签 Exit 与矩阵收口。
- Accepted 设计只授权后继独立实施任务 `IMPL-DESKTOP-APPLICATION-ENTRY-WELCOME-001A` 按本文边界实施，不授权当前批次修改 Python、Qt、打包脚本、测试或人工产品验收。
- 直接 Product 锚点：`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md` 的 `NAV-001`、`NAV-002`；`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md` 的 `WP-SC-001`、`WP-SC-002`。
- 相关约束：`CKA-REQ-015`、`PPC-REQ-007`、`PPC-REQ-033`、`PM-REQ-089`。本文只规定启动阶段和开发平台验证的可观察边界，不宣称任何性能基线、Preview 场景或 Product 场景已完成。
- 当前运行事实以 `movix.ui.qt.product_shell.WorkspaceWindow`、`Workspace`、`WorkspaceCommandRouter` 与现有 Qt 契约测试为准；本文不覆盖当前 Workspace Contract。

## 2. 目标与非目标

### 2.1 目标

本批设计第一代唯一 package-owned 桌面入口和真实 Welcome 生命周期：

1. 安装后的产品从 package-owned Qt 入口启动，而不是以 `examples/timeline_viewer.py` 作为唯一产品入口。
2. 冷启动没有标签时显示可见、可操作、可键盘访问的 Welcome，至少提供 New 和 Open。
3. 第一个 New/Open 只有在 Workspace 成功提交后才从 Welcome 进入 Editor；后续成功操作只新增或聚焦标签。
4. 取消、拒绝、pending、失败、stale 或迟到结果不创建 phantom tab、不替换已有标签、不错误切换页面。
5. 最后一个标签完成真实 terminal close 后回到 Welcome；Exit 成功进入应用终止时不得短暂闪回 Welcome。

### 2.2 非目标

本批不设计或实现 Recent、Recovery、Import、AI 首页、第二 Workspace、第二 Router、第二 command bus、第二 QMainWindow、`movix.app` 对 PySide6 的依赖、preflight、性能基线、Preview/Export cutover、安装器或跨平台分发细节。

Welcome 不创建 Project、不写 Project JSON、不拥有 publication/path reservation、不直接调用 Workspace owner 之外的 native dialog；它只投影 Workspace 状态并发出已有 command/lifecycle intent。

## 3. Owner、依赖与唯一入口决定

### 3.1 Owner 与依赖

| 能力 | 唯一 owner | 允许依赖 | 禁止事项 |
| --- | --- | --- | --- |
| 进程入口、QApplication、event loop | `movix.ui.qt.application`（拟议专用 Qt 叶子模块） | PySide6、`WorkspaceWindow` | `movix.app` 依赖 PySide6；导入时创建 QApplication/window |
| Workspace/tab/page 真相 | `movix.app.Workspace` | Core、ProjectSession、标准库 | Qt widget 反向成为真相；第二 Workspace |
| New/Open/Close/Exit 语义 | `movix.app.WorkspaceCommandRouter` 与 Workspace lifecycle owner | `movix.app` 公共 API | Welcome 自己实现事务、dialog、publication 或第二 Router |
| Qt 壳与页面投影 | 已有 `movix.ui.qt.product_shell.WorkspaceWindow` | `movix.app` 公共 API、`movix.ui`、PySide6 | 新建竞争性 QMainWindow；复制命令状态 |
| Welcome 可见组件 | `movix.ui.qt` 私有 Qt 组件（拟议 `_welcome_page.py`） | Qt 与 WorkspaceWindow 的窄回调 | 公开 API、Project 创建、直接打开第二套 native dialog |

`movix.core`、`movix.editing`、`movix.program`、`movix.media` 和 `movix.app` 不引入 PySide6。`movix.ui.qt.application` 是 composition leaf；它可以创建并持有 Qt wrapper，但不拥有 Project 或 Workspace 业务状态。

### 3.2 唯一正式产品启动方式

第一代唯一正式入口固定为 `pyproject.toml` 的 GUI script：

```toml
[project.gui-scripts]
movix = "movix.ui.qt.application:main"
```

入口 owner 和签名固定为 `movix.ui.qt.application:main(argv: Sequence[str] | None = None) -> int`。`main` 是安装入口调用的唯一正式启动管线；不另设 console script 或行为不同的 `python -m` 管线。`main` 只作为 GUI script target，不从 `movix.ui.qt` package root 导出，不进入 `__all__`、Package API Map 或当前公共数量。

`examples/timeline_viewer.py` 保留为开发/兼容薄委托，不删除；实施时最多把可选 PROJECT 参数转交同一个 `main` 或 owner-internal 的 `_run_application`，不得保留独立 QApplication、WorkspaceWindow、New/Open 或 event-loop 逻辑。本设计返修不修改 example。

### 3.3 入口异常与返回码

入口模块导入必须无副作用：不创建 QApplication、WorkspaceWindow、QTimer、native dialog 或 event loop。由于导入 `movix.ui.qt.application` 会先经过现有 `movix.ui.qt.__init__`，PySide6 缺失属于安装/运行环境错误，不在 `main` Contract 中捕获或映射。

正式参数形状固定为 `movix [PROJECT]`：

- 无 PROJECT：创建 window 后显示零标签 Welcome，不创建 demo Project 或空 tab。
- PROJECT 存在：解析为 absolute `Path`，调用现有 `WorkspaceWindow.open_project(path)`。
- PROJECT 不存在：解析为 absolute `Path`，调用现有 `WorkspaceWindow.new_project(path)`，保持当前 example 的兼容语义。
- initial New/Open 成功只在 Workspace 发布 tab 后进入 Editor；取消、pending、rejected、failed、stale 继续在 Welcome 显示结构化 feedback，不关闭应用、不创建 phantom tab、不把业务失败转为 process exit code。
- argv 解析错误在创建 QApplication 或 Window 前返回 `2`。
- `--exit-after-ms` 不属于正式 argv Contract；后继自动测试使用私有注入或 Qt fixture，不形成第二产品管线。

返回码固定为：

| 返回码 | 含义 | 副作用 |
| ---: | --- | --- |
| `0` | `application.exec()` 正常返回 | 只在 Workspace 已 `CLOSED`、terminal close effect 已 exactly-once 消费、真实窗口已关闭后返回 |
| `2` | argv/参数解析错误 | 不创建 QApplication 或 WorkspaceWindow |
| `3` | 检测到不允许由正式入口接管的既有 QApplication | 不创建 WorkspaceWindow，不嵌套 event loop；提示调用方使用测试/嵌入 seam |
| `1` | event loop 提前结束或检测到 program/invariant failure | 不补做 lifecycle、不伪造正常关闭；可传播 failure 诊断 |
| 其他异常 | 未知程序错误 | 不吞掉；允许 traceback 到调用方，不能伪装成业务 rejection |

PySide6 或 Qt 入口依赖缺失不属于 Workspace 业务结果，不承诺稳定返回码、不承诺 Windows GUI script 有可见 stderr，也不要求本批设计缺失提示窗口。正式开发环境必须安装项目声明的 `desktop-preview` optional dependency。不得重构 `movix.ui.qt.__init__`、新建第二 bootstrap package、把入口移入 `movix.app` 或增加 Windows 专属依赖检查。

## 4. QApplication、WorkspaceWindow 与 event loop 生命周期

1. 正式冷启动由 `main` 在进入 composition 前检查 `QApplication.instance()`；不存在时创建唯一 `QApplication(argv)` Python wrapper，并在整个 `application.exec()` 返回前保持强引用。
2. `main` 创建一个 `WorkspaceWindow`，由入口持有强引用直至 event loop 返回；WorkspaceWindow 的 Close/Exit 语义必须先完成 Workspace terminal close。`application.exec()` 返回后不得等待、轮询、补做 lifecycle 或猜测 terminal；只允许读取已记录的 terminal/invariant outcome 并返回 event-loop 整数结果。
3. `WorkspaceWindow` 只创建一次、`show()` 一次并进入一次 event loop。它内部创建唯一 `Workspace`（除非测试显式注入既有 Workspace）和唯一 `WorkspaceCommandRouter`。
4. `QMainWindow.closeEvent` 与 File -> Exit 必须继续进入同一个 Workspace Exit transaction；Qt window 不直接清理 Project、tab 或 task。
5. 第一代正式入口不支持在已有 QApplication 中嵌套接管窗口或调用 `exec()`；检测到已有 instance 必须返回 `3`，不创建 WorkspaceWindow、不调用 `exec`、不嵌套 QEventLoop、不接管、不 quit、不释放既有 wrapper。offscreen/embedded 测试使用 session-owned QApplication fixture，直接构造 WorkspaceWindow，不通过正式 `main`。
6. 关闭顺序固定为：Workspace 提交 `CLOSED` → terminal close effect exactly-once → WorkspaceWindow 真实关闭 → 最后窗口关闭使 event loop 退出 → `main` 返回 `application.exec()` 整数结果。`QApplication.quit()` 不得绕过 Workspace Exit；窗口隐藏、空 QTabWidget 或 Python 对象析构都不能证明 terminal。
7. Workspace 的业务 rejection、New/Open failure 或取消不能自行调用 quit，也不能改变 process return code。若 event loop 在 Workspace `CLOSED` 和 terminal effect 前意外结束，只分类为 program/invariant failure，不现场补做生命周期、不伪造正常返回。
8. `ACTIVE + tabs == ()` 的 Welcome 仍可通过 File/Exit、Exit shortcut 或 QMainWindow `closeEvent` 发起同一 Workspace Exit transaction。该路径只有两个结果域：admission 前 typed rejection 保持 ACTIVE Welcome；admission 成功直接提交 CLOSED 并进入 terminal effect 顺序。不创建 Project/tab、不切 Editor；`EXIT_PREPARING` / `EXITING` / `CLOSED` 不投影普通 Welcome。

## 5. Welcome / Editor 页面状态机

### 5.1 唯一状态投影

页面模型不是第二业务状态机，只是一次 `Workspace.observe()` 的派生投影：

| Workspace observation | 页面 | Editor tab host |
| --- | --- | --- |
| `ACTIVE` 且 `tabs == ()` 且 `current_tab_id is None` | Welcome | 隐藏或不可见；不得以空 QTabWidget 冒充 Editor |
| `ACTIVE` 且 `tabs` 非空且有唯一 current | Editor | 显示真实已发布标签并投影 current |
| New/Open staged、operation pending、tab `CLOSING` | 保持开始前页面 | 保持开始前已发布标签集合；staged 不进入 tab host |
| `EXIT_PREPARING` / `EXITING` / `CLOSED` | 不显示 Welcome | 不创建新页面；terminal effect 后关闭窗口 |

只有 Workspace 的已发布标签集合决定页面；QTabWidget 数量、current index、widget visibility 只能被同步，不能驱动 Workspace 或反推 Project。

### 5.2 页面切换规则

- 第一个 New/Open 的成功提交结果被 Workspace 接受后，`_sync_from_workspace()` 创建唯一新 tab、同步 QTabWidget，再显示 Editor 并选中该 tab。
- New/Open 的取消、`DIALOG_CANCELLED`、`PENDING`、`REJECTED`、owner error、operation error、command/continuation rejection 或 stale 均保持原页面、原 tab 集合和原 current。
- 后续成功 New/Open：已有 Editor 保持显示；新 Project 成功发布则新增并选中，重复 canonical path 则只聚焦已有 tab。
- 普通标签 close 只有 terminal remove 后才从 tab host 移除；若仍有标签，Editor 继续显示并按 Workspace current 投影。
- 最后标签只有在其 close transaction 完成 session/runtime/children terminal、ledger 消费和 path claim release 后，Workspace 才变成零标签；此时显示 Welcome。
- Exit 的整个事务和 terminal close 期间禁止 Welcome 投影；stale/迟到回调不得创建、复活或重新聚焦已关闭 tab。

## 6. Welcome 第一代最小产品内容

Welcome 第一代只显示：

- 产品名 `Movix`；
- 一句说明“创建新工程或打开已有工程”；
- 主动作 `New Project`；
- 次动作 `Open Project`；
- 非持久的、由当前操作结果驱动的轻量 feedback 区（错误/取消不作为工程状态保存）。

不显示 Recent、Recovery、Import、AI、演示 Project、虚假 editor content 或未实现能力的永久 disabled 控件。

New/Open 按钮必须调用 `WorkspaceWindow.new_project()` / `WorkspaceWindow.open_project()`；这两个入口继续使用已有 WorkspaceCommandRouter pending/continuation 路径。按钮不得调用 `Workspace.new_project()` 以外的自建路径，也不得自己实例化 `QFileDialog`、Program Settings dialog 或 publication adapter。

推荐固定交互属性：

| 控件 | accessible name | 初始/返回焦点 | Tab 顺序 |
| --- | --- | --- | --- |
| Welcome container | `Movix Welcome` | Welcome 首次出现时 New | 1 |
| New | `New Project` | 冷启动和回 Welcome 的默认焦点 | 2 |
| Open | `Open Project` | New 后按 Tab 可达 | 3 |
| feedback（若可聚焦） | `Welcome feedback` | 仅发生错误时按语义需要，不抢回主要焦点 | 4 |

实现应使用可访问的按钮文本和 `accessibleName`，支持 Enter/Space 触发，且 Tab/Shift+Tab 循环顺序稳定。菜单、工具栏和快捷键中的 New/Open 与 Welcome 按钮必须使用同一 `CommandId`、同一 enabled/reason 投影和同一 WorkspaceWindow 方法；键盘触发与按钮触发不得有不同事务语义。`CKA-REQ-015` 的完整鼠标断开路径属于后继实现测试与真实验收，本文不宣称通过。

主题颜色、字体和 spacing 只复用现有 semantic theme owner；本批不建立平行 theme、icon 或视觉 token owner。

## 7. New / Open / Close / Exit 委托边界

| 用户动作 | Qt composition 责任 | Workspace/Router 责任 | 成功提交点 |
| --- | --- | --- | --- |
| Welcome New | 收集 exact target、已有 New dialog 结果，调用 `WorkspaceWindow.new_project` | fresh gate、reservation、ProjectSession、atomic publication、tab commit | Project publication 成功且 tab 成为 published |
| Welcome Open | 收集 exact source，调用 `WorkspaceWindow.open_project` | canonical identity、schema/migration、load、tab commit 或 existing focus | load/migration 成功且 tab published，或 existing tab focus committed |
| Editor New/Open | 同上；不复制 Welcome 路径 | 同一 Router/Workspace 语义，已有 tabs 保持不变 | 同上 |
| Close tab | 转发已有 close request/decision，保持 event loop 响应 | exact target close、dirty/task decision、teardown、terminal remove | tab terminal remove |
| Exit / closeEvent | 发起同一 `request_exit()`，执行 effect 后关闭窗口 | aggregate dirty/task/lifecycle Exit、terminal capabilities、global lease release | Workspace CLOSED 且 terminal close effect consumed |

Qt 只能把纯值 payload、decision 和 continuation 原样提交给 Router；不能保存第二份 token registry、猜测 revision、重定向 origin 或用 QTabWidget 状态覆盖 Workspace snapshot。

## 8. 完整状态矩阵

矩阵固定为 8 列：输入状态、owner、允许副作用、页面/标签、焦点、event loop/退出、必须保持的不变量。每行列数必须一致；“无副作用”不排除合法 Qt 投影更新，但不改变 Workspace published tabs/current/Project/path claim。

| # | 输入状态 / 触发 | owner | 允许的副作用 | 页面 / 标签结果 | 焦点结果 | event loop / 退出 | 必须保持的不变量 |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 1 | 冷启动无 PROJECT | application + WorkspaceWindow | 创建唯一 QApplication、window、show；无 Project | Welcome，零 tab | New | 进入一次 event loop | 不创建 demo 或空 tab |
| 2 | initial PROJECT existing，Open 成功 | application -> WorkspaceWindow -> Router | exact Open、load、publish 一个 tab | Editor，目标 tab current | 目标 Editor tab | 继续 | 只在 Workspace commit 后切页 |
| 3 | initial PROJECT missing，New 成功 | application -> WorkspaceWindow -> Router | exact New、publication、publish 一个 tab | Editor，目标 tab current | 目标 Editor tab | 继续 | 不自行创建 Project 或写 JSON |
| 4 | initial PROJECT cancelled | WorkspaceWindow -> Router continuation | 消费 dialog token，释放 staged state | Welcome，零 tab | New/Open 恢复焦点 | 继续 | 不关应用、不创建 phantom tab |
| 5 | initial PROJECT rejected/failed/stale | Workspace/Router/ProjectSession | 释放未提交 candidate，结构化 feedback | Welcome，零 tab | Welcome action | 继续 | 业务失败不转 process exit code |
| 6 | Welcome New cancel | WorkspaceWindow -> Router | 消费 token、释放 reservation | Welcome，零 tab | New | 继续 | 不 publication、不切 Editor |
| 7 | Welcome New pending | Workspace/Router | 保留 exact operation/continuation、更新 feedback | Welcome，零 tab | New 或 modal 合法焦点 | 继续 | pending 不等于成功 |
| 8 | Welcome New reject/fail | Workspace/Router/ProjectSession | 释放 staged candidate | Welcome，原集合不变 | New | 继续 | 失败原子 |
| 9 | Welcome New success | Workspace commit + projection | publish 一个 tab/runtime/view | Editor，恰一个 current | Editor 首个稳定焦点 | 继续 | 仅成功后切页 |
| 10 | Welcome Open cancel | WorkspaceWindow -> Router | 消费 token，无 publication | Welcome，零 tab | Open | 继续 | 页面和集合不变 |
| 11 | Welcome Open pending | Workspace/Router | 保留 exact load continuation | Welcome，零 tab | Open 或 modal 合法焦点 | 继续 | 不建空 tab |
| 12 | Welcome Open reject/fail/stale | Workspace/Router/ProjectSession | 丢弃 staged load | Welcome，零 tab | Open | 继续 | 不创建 phantom tab |
| 13 | Welcome Open success | Workspace commit + projection | publish target tab，或提交 existing focus | Editor，目标 current | 目标 Editor tab | 继续 | 重复 path 不建第二 session |
| 14 | Editor New/Open success | Workspace/Router | 新增 publish 或 existing focus | Editor，目标 current；旧 tabs 保留 | 目标 tab | 继续 | 不替换其他 Project |
| 15 | Editor New/Open cancel/pending/fail/stale | Router/Workspace | 仅 operation/dialog/feedback | Editor，原 tabs/current | 原 modal或current合法焦点 | 继续 | 不能切 Welcome |
| 16 | 重复 canonical path | Workspace path owner | existing tab focus commit | Editor，既有 tab current | 既有目标 tab | 继续 | 不创建第二可写会话 |
| 17 | 普通标签 Close 成功 terminal | Workspace lifecycle | exact teardown、release claim、remove target | 仍有 tab 则 Editor | Workspace current或tab host | 继续 | 不影响其他 runtime |
| 18 | 最后标签 Close pending | Workspace lifecycle | wait/collaborative cancel/retry | 不显示 Welcome，tab未 terminal remove | close dialog或合法 tab焦点 | 继续 | pending 不算成功 |
| 19 | 最后标签 Close cancel/fail | Workspace lifecycle | 保留合法 owner，显示恢复反馈 | 不显示 Welcome，原标签保持 | 恢复层级焦点 | 继续 | 不丢 Project、不伪造 remove |
| 20 | 最后标签 Close 成功 terminal | Workspace + projection | remove tab、release final claim/runtime | ACTIVE 零 tab -> Welcome | New | 继续 | 真实 terminal 后才 Welcome |
| 21 | Welcome 零标签 File/shortcut/titlebar Exit 发起 | Workspace Exit + Router | 三个物理入口进入同一 admission；不创建 Project/tab | 结果前保持 Welcome，不切 Editor | New；若拒绝则保持 | 拒绝继续；成功直至 terminal | 不绕过 Router，三入口语义一致 |
| 22 | Welcome 零标签 Exit admission/revision/correlation 拒绝 | Workspace/Router rejection owner | 不创建任何中间 lifecycle state、decision、continuation 或 effect；不推进错误 owner | `ACTIVE` 零 tab，Welcome 可见可操作 | New/Open保持可用 | 不退出 event loop | 不 close window，不进入 EXIT_PREPARING/EXITING |
| 23 | Welcome 零标签 Exit admission 成功 | Workspace -> terminal effect -> Window | 原子提交 CLOSED，Router 产生 effect，effect exactly-once 消费，真实关闭 window | 不重新投影 Welcome 或 Editor | 不要求恢复 | window close使 loop退出 | 直接 terminal；不产生 decision/continuation；不重复 close/release |
| 24 | Editor Exit pending | Workspace aggregate Exit | 保存/等待/协作 cancel | Editor，不显示 Welcome | Exit dialog | 继续 | 未 terminal 不关 window |
| 25 | Editor Exit cancel/fail | Workspace aggregate Exit | return/error，失败 tab保持 | Editor，原 tabs/current | 恢复 Editor焦点 | 继续 | 不误关闭其他 tab |
| 26 | Editor Exit success | Workspace -> terminal effect -> Window | 所有 resources terminal，effect exactly-once | 不闪回 Welcome | 不要求恢复 | window close使 loop退出 | Exit exactly-once |
| 27 | menu/shortcut/titlebar Exit 一致 | QAction/closeEvent -> same Workspace Exit | 与对应 Exit 行完全相同 | 与对应 Welcome/Editor Exit结果相同 | 同一恢复规则 | 同上 | 无第二 Exit owner |
| 28 | stale/late/duplicate terminal | origin acceptance domain + Workspace lifecycle | rejection 或 exact retired terminal 单次消费 | 不复活 tab、不改 page/current | 不抢焦点 | 继续，除非已合法 terminal | identity/generation/correlation 严格匹配 |
| 29 | New/Open keyboard、button、menu | QAction/Welcome projection -> same Window method | 同一 CommandId、payload、Router continuation | 对应 New/Open 行完全相同 | 统一初始/恢复焦点 | 同上 | CKA-REQ-015；无第二命令语义 |
| 30 | QApplication.instance() 为 None | `application.main` | 创建唯一 wrapper、唯一 window、show一次 | 初始 Welcome或initial PROJECT结果 | New或initial dialog | 进入一次 exec | wrapper/window 强引用至 exec返回 |
| 31 | QApplication.instance() 已存在 | `application.main` boundary | 返回3；不创建、不接管、不quit、不释放 | 无页面副作用 | 调用方负责 | 不exec、不嵌套 loop | 既有 wrapper 归调用方 |
| 32 | event loop 正常退出 | application + WorkspaceWindow | 只读取已完成 terminal outcome | 不补投影、不新建 owner | 不恢复 | 返回 `application.exec()` 整数 | CLOSED/effect/window close 已先完成 |
| 33 | event loop 意外提前退出 | application/invariant boundary | 分类 failure；不补做 lifecycle | 不伪造 Welcome/Editor成功 | 不抢焦点 | 返回/传播 failure，不伪造0 | 不以隐藏窗口或空 QTabWidget证明 terminal |
| 34 | Welcome visible observation point | Window + page projection | window已show且首次 Welcome真实投影 | Welcome可见 | New默认焦点尚可随后确认 | event loop继续 | 不以对象创建或空 tab代替 |
| 35 | Welcome operable observation point | command projection + Welcome | fresh command state投影、New/Open可触发 | Welcome保持 | 初始焦点稳定，无阻塞 modal/pending | event loop继续 | 可操作与可见分开记录 |
| 36 | Windows/Linux共同启动语义 | same application module and Workspace owners | 仅传 absolute Path；平台差异交给既有 path owner | 同一页面矩阵 | 同一焦点/键盘语义 | 同一 loop/return语义 | 无 Win32、注册表、第二入口或第二领域语义 |

覆盖反查必须直接对应表格：initial PROJECT 四行（2–5）、Welcome New（6–9）、Welcome Open（10–13）、Editor New/Open（14–15）、重复 path（16）、普通 Close（17）、最后 Close 三行（18–20）、Welcome 零标签 Exit 两结果域及三入口发起（21–23）、Editor Exit 三分支（24–26）、Exit 三入口一致（27）、stale/late/duplicate（28）、keyboard/button/menu New/Open（29）、QApplication 两分支（30–31）、event loop 正常/提前（32–33）、PPC visible/operable（34–35）、Windows/Linux（36）均有独立行。`NAV-001`、`NAV-002`、`WP-SC-001`、`WP-SC-002`、`CKA-REQ-015`、`PPC-REQ-007`、`PPC-REQ-033`、`PM-REQ-089` 只作为追踪锚点，不因矩阵存在而宣称完成。Router replay 仍由通用 stale/late/duplicate 行覆盖：可以观察同一 terminal effect 结果，但 native effect consumer 只消费一次，不重复关闭窗口或释放资源，不复活 Welcome 或 Editor。

## 9. `main` API 与公开面纪律

`main` 的模块级签名已由本返修固定，但它不是 package-root 公共 API：

| 候选名称 | owner module | 角色 | 当前状态 |
| --- | --- | --- | --- |
| `main(argv: Sequence[str] | None = None) -> int` | `movix.ui.qt.application` | GUI script target，解析正式 `movix [PROJECT]`、创建 QApplication/window、执行 loop、返回码 | 未实现；只作为 GUI script target，不从 package root 导出 |
| `_run_application`（名称可在实施时保持 owner-internal） | `movix.ui.qt.application` | 可选私有 orchestration seam；不得成为第二入口或测试替代业务真相 | 未实现、不得进入 API Map |
| `_WelcomePage` | `movix.ui.qt._welcome_page` 或 `product_shell` 私有区域 | Welcome 的 Qt 投影组件 | 私有候选，不进入 API Map |

本文不修改任何 `__init__.py`、`__all__`、Package API Map 或公开数量。后继实现必须保持 `main` 只由 GUI script 字符串调用；不得把它加入 `movix.ui.qt` package root 或 API Map。当前项目声明的正式开发环境是安装 `desktop-preview` optional dependency；PySide6 缺失不由 `main` 返回稳定业务码。

## 10. PPC 与跨平台可观察边界

### 10.1 PPC 启动观察点

本 Contract 只固定可观察时间点，不建立阈值或性能基线：

1. `Welcome visible`：`WorkspaceWindow.show()` 已发生，且 Welcome 完成首次真实可见投影；不能用 Window 对象已创建、QApplication 存在或空 QTabWidget 存在替代。
2. `Welcome operable`：Welcome 对应的 fresh command state 已投影，New/Open 可触发，初始焦点稳定，且没有启动 modal 或 pending 阻止基本操作。
3. 后继测试分别记录 cold/warm 启动、Welcome visible 和 Welcome operable；window出现但 New/Open 不可用只能算 visible，不算 operable。
4. New/Open 确认后的准确目标反馈、Editor 可操作和后台检查开始/结束属于 PPC-REQ-034/035 的后继生命周期测量，不在本文扩张为已完成能力。

这对应 `PPC-REQ-033` 的 Welcome visible/operable 分离；`PPC-REQ-007` 只作为 Windows/Linux 开发环境共同兼容证据的产品边界，不在本设计扩张正式发行支持。本文不设 p50/p95，不宣称 `PPC-SC-006` 或正式性能基线通过。

### 10.2 Windows/Linux 共同语义与验证

Windows 和 Linux 共享同一个 `movix.ui.qt.application`、GUI script 名称 `movix`、QApplication/WorkspaceWindow 生命周期、Welcome/Editor 状态机、Workspace Router/lifecycle 语义和返回码。

入口层禁止注册表、Win32 API、Windows 专属 quit/close 路径、盘符推断、大小写/symlink/inode 处理和第二平台入口；Qt 只传递 absolute `Path`，canonical identity 继续由 Workspace owner 处理。Linux 的大小写、symlink 和文件 identity 差异进入既有 path owner 的后继测试，不在入口重写。

后继验证计划：Windows Qt offscreen 与 Linux Qt offscreen 均报告 PySide6/Qt 版本和全部 skip；最终收口还需 Windows 真实窗口 smoke，以及至少一个 Linux 开发环境真实窗口 smoke，并记录发行版、X11/Wayland、PySide6/Qt 版本。若当前没有 Linux 环境，可拆为独立验证子任务，不阻塞 A/B 私有实现，但阻塞最终 D 收口和整个 Application Entry / Welcome 战略门关闭。本文不设计 Linux 最低发行版、`.desktop`、AppImage/Flatpak/deb/rpm、installer、签名、SBOM 或正式 Linux 支持声明。

## 11. 测试与人工验收计划

### 11.1 自动测试（后继实施批次）

- 纯入口：argv 错误返回 `2` 且不创建 Qt；已有 QApplication 返回 `3`；正常 loop 返回 `application.exec()` code；window/application 强引用生命周期和 CLOSED-before-loop-exit 可观察。PySide6 缺失作为环境安装错误验证，不作为稳定 `main` 返回码。
- Qt offscreen：Welcome/Editor 投影只由 Workspace observation 驱动；零标签不显示空 editor；New/Open 按钮与 menu/toolbar/shortcut 共用同一 action/route；focus、Tab 顺序、accessible name 和 keyboard activation。
- lifecycle：initial existing Open、initial missing New、initial cancel/reject/fail/stale、Welcome New/Open 全分支、重复 path focus、普通 close、最后 close pending/cancel/fail/success、Welcome 零标签 Exit 的 admission rejection/success 两结果域、Editor Exit 全分支、stale/late/duplicate terminal；核验 tab 集合、current、page、焦点和无副作用，且空 Workspace 不出现中间 lifecycle state、decision 或 continuation。
- Windows/Linux：两端 offscreen 自动验证共同语义；Linux 缺失环境时准确记录延期，不伪造通过。
- 回归：现有 `tests/ui/test_qt_workspace_window.py` 与 `tests/ui/test_qt_workspace_commands.py` 全部保持通过；新增契约测试不得把 Markdown 当运行时 oracle。

### 11.2 真实产品人工验收（最终实施批次）

纯设计批次不运行 pytest、不做 UI smoke。最终接入真实产品入口后，Windows 真实窗口至少手动验证：

1. `movix` 启动显示 Welcome，不创建 demo，New/Open 均能点击和纯键盘触发。
2. New/Open 取消、失败、pending 时无空标签、无错误切页；成功后进入 Editor。
3. A/B/C 多标签、重复路径聚焦、普通 close、最后标签真实 close 回 Welcome。
4. Exit cancel/fail 不误关闭；Exit 成功不闪回 Welcome，窗口只终止一次。
5. 菜单、toolbar、shortcut、Welcome button 结果一致；焦点恢复、accessible name、Tab 顺序和鼠标断开路径可用。
6. 控制台无 traceback，PySide6 application wrapper 不被析构/重建，窗口在退出时无卡死。

## 12. 后继实施拆分与停止线

每批预计有效工作时间不超过两小时，按以下顺序实施：

| 批次 | 单一目标 | 允许范围 | 测试/验收 | 中间状态与停止线 |
| --- | --- | --- | --- | --- |
| A | package-owned entry 与 GUI script | `movix.ui.qt.application`、`pyproject.toml`、入口定向测试、示例薄委托 | argv/return code/QApplication/loop 强引用、CLOSED-before-loop-exit；不实现 Welcome | 不可提交为产品完成；若入口 owner、已有 QApplication 边界或 terminal 顺序不唯一，停止回流 |
| B | Welcome 私有组件与页面投影 | `product_shell.py`、私有 Welcome 文件、Qt 定向测试 | 零标签/有标签投影、按钮、焦点、accessible、无空 QTabWidget | 集成未完成，不可宣称 NAV/WP；若须第二 QMainWindow/Workspace，停止 |
| C | New/Open/Close/Exit 接线与 lifecycle 回归 | 现有 WorkspaceWindow 接线、Qt 契约测试 | 完整矩阵、stale/late、Exit 无闪烁、event-loop responsiveness | 测试未全通过不可提交；不得复制 Router/command/dialog owner |
| D | 文档/API 收口、全量验证与产品人工验收 | Contract/Context/Index；若后继另有授权才检查 API Map/`__init__`，本设计不登记 `main` | 全量测试、链接/越界扫描、Windows 及至少一个 Linux 开发环境真实窗口 smoke | 只有 D 完成、所有契约与测试通过、人工验收完成后，才可宣称 `NAV-001`、`NAV-002`、`WP-SC-001`；`WP-SC-002` 仅在多标签 New/Open 回归也通过时宣称 |

A–C 的中间 changeset 是“集成未完成、不可提交/发布”的状态；不得通过保留 fallback、双入口、跳过测试或删减矩阵赶工。任何实现发现需要修改 Accepted Architecture、ADR、Product 或其他 Contract 才能自洽，立即停止并回流战略审核。

## 13. Accepted 结论与后继实施门

Accepted 方案固定唯一入口 owner 为 `movix.ui.qt.application`，唯一正式启动方式为 GUI script `movix`，唯一窗口 owner 为 `WorkspaceWindow`，唯一业务真相为 `Workspace.observe()`，唯一 New/Open/Close/Exit 路径为现有 WorkspaceCommandRouter/lifecycle。该方案不要求 `movix.app` 依赖 PySide6，也不创建第二套产品状态。

本返修已关闭原审核指出的入口矛盾：PySide6 缺失是环境错误而非 `main` 业务返回码；已有 QApplication 唯一返回 `3`；terminal close 先于 window close、window close 先于 event-loop return；正式 argv、example 薄委托、`main` 非 package-root 公共 API、PPC visible/operable、Windows/Linux 共同语义和 Linux 延期边界均已固定。

下一全局战略门唯一为 `IMPL-DESKTOP-APPLICATION-ENTRY-WELCOME-001A`。Application Entry、Welcome、GUI script、Product 场景和真实产品人工验收仍未完成；Product 锚点不因 Accepted 设计而变为完成，preflight 实施仍暂停。后继实施必须按本文 A→B→C→D 顺序拆分并重新验证。
