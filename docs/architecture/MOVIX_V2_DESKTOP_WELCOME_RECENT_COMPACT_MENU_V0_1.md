# Movix v2 Desktop Welcome / Recent / Compact Menu v0.1

## 1. 文档状态与设计门

- 001A Compact Menu 设计状态：**Accepted**；`REVIEW-DESIGN-DESKTOP-WELCOME-RECENT-COMPACT-MENU-001A = Accepted`。
- 本次布局返修设计状态：**Accepted**；战略审核：`REPAIR-DESIGN-DESKTOP-CHROME-COMPACT-MENU-LAYOUT-001B = Accepted`。
- `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`：`[Movix][菜单]` 已接入共享 Window Chrome，Product/System Menu 已分离，既有 Export QAction identity 保持，QMenuBar 与 Main global toolbar 已移除；`Alt+M`、`Alt+Space`、标题栏非交互区域右键、modal/fullscreen guards 与 focus restoration 测试已覆盖。定向 `148 passed`、战略复跑六个相关 UI 文件 `182 passed`、全仓 `2122 passed, 1 skipped`，PySide6/Qt `6.11.1`，唯一 skip 为 Windows `WinError 1314` symlink 权限，用户已确认 Windows 人工测试通过。
- 视觉架构审核：`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`。
- `REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I = Accepted`：正式以受限 Movix 品牌 / 真实 AI 身份来源语义替代旧 Welcome-only gradient exception；该门建立的初始生产 consumer 为 Welcome 与 Chrome 静态 16px mark，当前四项 consumer 见 007CR。
- `REVIEW-DESIGN-DESKTOP-GRADIENT-AI-SHELL-007B-ACCEPT = Accepted`：正式接受 007B、007B1、007B2 的设计边界；两个授权真实主操作 consumer 仅为 `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START`。
- `REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted`：两个真实主操作的精确 QSS 接线已接受；reserved shell、v2 codec、Windows GUI 与完整 `AIE-SC-041` 仍未完成。
- 本文保留设计边界并记录 002A 实现收口；本批不修改代码、不提交 Git，也不宣称 Product 场景完成。
- 关闭重入修复状态：**Accepted**；`REPAIR-DESKTOP-WINDOW-CLOSE-REENTRANCY-001E = Accepted`。最新证据为定向 `109 passed`、全仓 `2119 passed, 1 skipped`、PySide6/Qt `6.11.1`；唯一 skip 是 Windows `WinError 1314` symlink 权限，用户已通过 Windows 正式产品入口人工测试。
- 001A 的战略审核锚点为 `NAV-001`、`NAV-002`、`DOC-007`、`OPEN-023`、`WP-SC-001`、`WP-SC-002`、`WP-SC-014`、`CKA-SC-001`、`CKA-SC-008`；本次 001B 只复审标题栏布局与入口一致性。`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 已收口 Application Entry/Welcome 的 Windows A-D 实现门；Windows Desktop 实现已提交，Linux/跨平台和完整 Product 仍是后续限制。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4 = DECIDED`（历史记录）：`REOPEN` 001E3 对当前 28 项 `CommandId`、6 项 shell effect、File/Edit-only 菜单和 11 项 QAction 的永久上限判断；未来 root Diagnostics target 为 29/7/12，完整设计已由001E5接受，不改写本历史状态。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R = DECIDED`（历史记录）：只补齐Diagnostics完整definition、Theme/About/Diagnostics lifecycle、View/Details/Copy隐私层级、私有runtime handoff与parented `QDialog.open()` cleanup；不重做根层唯一入口或共享QAction/Router/effect executor方案，完整设计已由001E5接受。
- `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4R2 = DECIDED`（历史 Contract 单点一致性修正记录）：per-tab `CommandStateSnapshot.states`固定为21项，不改写为Accepted。
- `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`：正式接受001E4与001E4R形成的完整Diagnostics命令、菜单、隐私、handoff和Dialog生命周期设计；001E4、001E4R及001E4R2继续为历史DECIDED记录。该接受仅限设计，不代表源码实现或Product完成。
- 004D 当前状态收口的直接 Product 锚点只取 [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) 的 `CKA-REQ-008` 与 `CKA-REQ-045`。native zoom、DWM、Windows Snap、Logo 精确位置、圆角和主工具栏取舍没有独立 PRD 编号，属于 Accepted Window Chrome Architecture 决定，不伪装成 PRD 或 Product 完成。
- 001B/002A、B/C及`003B1`/`003C1`均已Accepted；`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-STATE-SNAP-004D2 = Accepted`作为004D3最终集成的一部分接受，`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-ZOOM-SNAP-004D3 = Accepted`。Windows Chrome D 与 `CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G` 当前 Windows 实现门均已关闭；Windows 是当前 Desktop 主验收平台，完整 Product场景、Desktop UI或完整Windows OS矩阵仍未完成；Linux兼容属于未来统一平台门。

直接 Product 来源：

- [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`NAV-001`、`NAV-002`、`DOC-007`、`OPEN-023`（`OPEN-023` 的直接 Product 来源）。
- [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：`WP-SC-001`、`WP-SC-002`、`WP-SC-014`。
- [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)：`CKA-REQ-001`–`CKA-REQ-007`、`CKA-REQ-015`、`CKA-REQ-027`、`CKA-SC-001`、`CKA-SC-002`、`CKA-SC-008`。

详细 owner 与当前实现来源：

- [`MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md`](MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)：Qt Widgets、唯一 `WorkspaceWindow`、theme 和 UI projection 边界。
- [`MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md`](MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md)：自绘标题栏、系统移动/缩放与 close exactly-once 生命周期。
- [`DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md`](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)：Accepted 的 application/Welcome 生命周期与 New/Open continuation。
- [`WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)：Workspace、每标签 session、path registry、revision、command projection 和 lifecycle error。

## 2. 与已接受设计的关系

`MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md` 第 2.2 节第 10 项的旧范围是“Welcome D0 只显示 New/Open，不显示 Recent/Recovery 占位”。本文已由 `REVIEW-DESIGN-DESKTOP-WELCOME-RECENT-COMPACT-MENU-001A = Accepted` 接受，并**明确替代该条关于 Welcome D0 内容的旧范围**：零标签 Welcome 改为上方 Create/Open、下方真实 Recent Projects 紧凑列表。替代仅限 Welcome 内容范围，不替代 UI Foundation 的 Qt、theme、composition 或依赖边界。

本次 001B Accepted 进一步替代三份 Desktop Architecture 文档中关于标题栏的旧布局措辞：不再使用“左侧只有菜单”“左上角可见 Window Menu”或“标题栏带 Main/global toolbar”的目标表达。002A 已按该结构和 owner 完成实现，不改变 001A 已 Accepted 的 Recent、Welcome lifecycle、Window Chrome 基础 move/resize、close exactly-once 或 command Contract。

`DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md` 的 Accepted lifecycle 仍然有效：Welcome 只消费 Workspace projection 并发送 intent；只有 Workspace 成功提交后才进入 Editor；cancel、pending、rejected、failure、stale 不创建 phantom tab。本文只扩展 Welcome 的应用级 Recent projection，不改变这些生命周期语义。

### 2.1a Spectrum 2 / Fluent authority 与当前成熟度

本设计的可见 UI 唯一方向是 Spectrum 2，实际运行时只允许已发布 Spectrum 规范与 Movix approved token manifest 的值。Spectrum 2 尚未发布、仅 direction/reference-only 的内容只保留在架构文档或 ADR，不进入当前 `tokens.json`、QSS 或其他运行时真相。Fluent/Windows 只负责 Window Chrome 的拖动、缩放、系统菜单和 caption 行为，不拥有 Welcome、Recent、Menu 或普通控件的视觉、色值、Theme 或 Product command 语义；Qt Widgets 是实际 adapter。

当前生产 consumer 是 Welcome New/Open 的蓝紫粉连续渐变、Chrome 静态 16px Movix mark、`CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START`，均由同一 Movix 品牌 token 与 `_QtSemanticThemeOwner` 负责，不构成第二套 Theme 或 Fluent 视觉来源。两个真实主操作已由 007CR 接受，服从固定 normal/hover/pressed/disabled/focus/reduced-motion QSS 矩阵且只消费既有五段 brand ramp；精确 selector 不扩散到普通按钮、其他 Export 控制或 selected 状态。007B1 接受 Upper splitter 最右侧 reserved shell 的设计：WIDE 约 `280–320px`，MEDIUM/COMPACT 为 `36px` rail，只显示静态身份、诚实不可用说明和 private 折叠控制；当前不得物化 AI command、输入、发送、消息、任务、provider、网络、Project 状态或 AI workflow。默认仍是同一 Theme owner 的黑曜石 Dark；未来 Light 是同一 owner 的批准投影，High Contrast 跟随系统 palette/roles；本设计和当前代码均未实现 Light、High Contrast、typed token schema 或组件迁移，也不提供用户主题选择或持久化。

007B2 固定 layout preference 以 v2 为唯一 reader/writer；v1 不是 migration input，v1、未知版本、损坏值和非法 ratio 直接使用当前尺寸档默认值，不迁移、不回写、不使用 fallback。007D 必须删除或重写旧 v1 codec oracle，只保留 v2 生产路线；本设计不接受当前代码或测试为完成证据。

当前代码事实必须保持可区分：

| 当前事实 | 本文结论 |
| --- | --- |
| `Workspace.open_recent()` 与 `OpenRecentProjectRequest` 已在 `movix.app.workspace` 存在 | 这是已有 open lifecycle foundation，不代表 Recent provider 或产品入口已接入 |
| `CommandId.DOCUMENT_OPEN_RECENT` 已存在 | 当前 Accepted Workspace Command Contract 将其静态标为 `FEATURE_UNAVAILABLE`；不能由 Qt provider ready 状态动态切换 |
| `WorkspaceWindow` 当前使用共享 `[Movix][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`；可见 Qt window menu、传统 `File/Edit` menu bar 和 Main global toolbar 已移除 | 这是 002A 已实现的当前事实；Product Menu 复用既有 QAction，System Window Menu 独立，目标结构不改变 Recent/Welcome lifecycle |
| Accepted Welcome 设计没有 Recent | 本文 Accepted 后替代其 Welcome 内容范围；Contract gate 和实现 cutover 仍必须按第 9 节顺序完成 |

002A 已完成旧布局 cutover；仍必须保持同一 `WorkspaceCommandRouter`、既有 `QAction` identity、shortcut、close lifecycle 和 Project/history/revision 语义。

本文不修改 Workspace Command Contract 来掩盖范围变化；状态收口同步由本批允许的索引、Foundation 和 `docs/PROJECT_CONTEXT.md` 更新完成。

### 2.1 当前 Command Contract 与 enablement 前置门

当前 Accepted Workspace Command Contract 固定：

- `DOCUMENT_OPEN_RECENT` 是静态 `FEATURE_UNAVAILABLE`，不是 provider 状态的运行时投影。
- `VERIFIED current` 代码 registry 总计 29 项，即 **23 `PRODUCT` / 6 `FEATURE_UNAVAILABLE`**；对应 7 个 shell effect、12 个 QAction，Workspace snapshot 29、per-tab snapshot 21。该计数不能因 Qt provider ready、条目数量或 settings 读取结果改变。文档后续出现的 **23/6 -> 24/5** 是 001A Open Recent 历史计划快照，不是当前代码 oracle。
- Qt Recent provider 不得向 Router 注入 runtime feature flag，不得改变 command registry availability，不得以“有条目/无条目”重写 command state。
- provider 没有条目不等于 command unavailable：在未来 Contract 接受并完成 cutover 后，没有可见 row 只意味着用户无法从 Welcome 形成 Recent intent；合法 typed `DOCUMENT_OPEN_RECENT` request 仍按新的 `PRODUCT` Contract 进入既有 Open lifecycle。

Recent 代码 cutover 的硬前置门为 `CONTRACT-DESKTOP-OPEN-RECENT-ENABLEMENT-001A`。该门必须先完成并经战略审核 Accepted：

1. 修订 [`WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md`](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。
2. 001A 历史计划曾要求将 `DOCUMENT_OPEN_RECENT` 从静态 `FEATURE_UNAVAILABLE` 改为静态 `PRODUCT`，并把当时记录的 registry 计数从 23/6 更新为 24/5；该计划与 001E4 Diagnostics command surface 是两个独立 future target。
3. 在 Contract 中固定无条目、provider 故障和正常 Open Recent 的 reason/result 语义。
4. 更新 registry、command-state 和公共行为测试。
5. 只有该 Contract 门 Accepted 后，才允许代码修改 availability/dispatch 或进行 Qt composition cutover。

在该门 Accepted 前，任何实现批次都不得通过 provider ready 状态临时开启 `DOCUMENT_OPEN_RECENT`。

## 3. 目标、非目标与关键不变量

### 3.1 目标

1. 固定 Welcome 与 Editor 共用的标题栏：`[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`；Logo 非交互，菜单按钮紧邻 Logo 右侧并使用熟悉 Menu icon。
2. 产品菜单通过左侧“菜单”按钮提供两级 `文件` / `编辑` 树；独立 System Window Menu 不成为产品菜单入口。
3. 菜单项只复用既有真实 `QAction` identity，并继续消费唯一 Command projection；不创建第二 QAction/registry。
4. 由应用级唯一 Recent owner 保存本地路径历史；Recent 不进入 Project JSON、Project history、dirty、Workspace tab truth 或 revision。
5. Welcome 采用“创建/打开在上、Recent 在下”的紧凑信息层级，不使用大缩略图、营销内容或竞品业务。
6. 任何 Recent 操作都先通过既有 Open lifecycle；成功前不创建 tab，失败不污染既有 Workspace。
7. 后续实施按单一可验证结果、owner边界和原子性组织；Window Chrome D 与 Application Entry/Welcome Windows D 当前实现门已关闭，Welcome/Recent、完整视觉/平台/Product门仍独立推进。

### 3.2 非目标

- 不实现 Python、QSS、测试、依赖、schema、Window Chrome、菜单、Recent 或 Welcome。
- 不设计 Recovery、模板、账号、会员、云空间、教程、广告、Import、AI 首页或其他业务入口。
- 不修改 Workspace、Router、Project JSON、Core、公共 API 或 `movix.app` 对 Qt 的依赖边界。
- 不创建第二个 Workspace、Router、command bus、Action registry、Recent owner 或 Project truth。
- 不自动恢复上次标签集合；Recent、Recovery、恢复上次标签集合严格分离。
- 不宣称 `NAV-001`、`NAV-002`、`DOC-007` 或任何 `WP`/`CKA` 场景完成。

### 3.3 不变量

- Core 是工程真相；Recent 是应用级路径历史，不是工程数据。
- `Workspace` 继续拥有 open、save、Save As、path identity、tab、current、revision 和 lifecycle 原子提交。
- `WorkspaceCommandRouter` 继续拥有命令 identity、target、enabled/checked/visible、disabled reason、shortcut 和 continuation gate。
- `DOCUMENT_OPEN_RECENT` availability 在 Contract gate Accepted 前后都由静态 registry 定义；provider 不注入 runtime feature flag。
- Menu、Toolbar、shortcut、Welcome button 和 Recent row 的同一动作必须落到同一个 `QAction`/`CommandId` 与同一事务语义。
- Product Menu 不包含 Minimize/Maximize/Restore 或 caption Close；`文件/关闭当前工程` 与 `文件/退出` 若存在，仍是既有产品命令，不是窗口 caption Close。System Window Menu 独立拥有 Min/Max/Restore/Close。
- New/Open/Save 继续存在于文件菜单与既有快捷键；Undo/Redo 继续存在于编辑菜单与快捷键。未来 Timeline 局部工具区可以显示同一 Project 统一 history 命令，但不得创建 Timeline 自有 history 或第二 `QAction`。
- 目标布局没有可见传统 File/Edit menu bar、没有 Main global toolbar、没有可见左上角 Window Menu；Root composition 不因保留通用 `Toolbar` 组件而重新引入 Main toolbar。
- `Alt+M` 只属于 Product Menu；`Alt+Space` 只属于 System Window Menu。两者 owner、popup、focus restore 和 modal blocking 独立。
- Windows Chrome 004D2/004D3 已Accepted：style仅补`WS_THICKFRAME`，maximize/restore统一`ShowWindow(hwnd, 3/9)`，Qt `WindowStateChange`投影可见状态，DWM为normal/restored `ROUND(2)`、maximized/fullscreen `DONOTROUND(1)`；adapter不拥有第二份状态或restore geometry。系统阴影仍为Unproven，fullscreen没有正式产品入口；Linux compositor保持未覆盖。
- Welcome New/Open 的 hover 视觉只使用单一完整尺寸 `brand_blue` 层和连续 alpha gradient 动态蒙版，以斜向柔和前缘从左向右推进，不使用二值硬切推进边或独立 feather 层；蒙版不修改按钮输入、焦点、QAction identity 或业务状态。
- 打开菜单或浏览 Recent 只改变 Qt focus/UI projection，不改变 current tab、Project、selection、history、playhead、dirty 或 project/workspace revision。
- `QSettings` 只存在于 Qt application leaf 的 Recent provider；任何 `QSettings` 对象、Qt wrapper 或 signal 不得进入 `movix.app` 公共或平台无关边界。
- Recent 写入是成功生命周期提交后的 best-effort 外部副作用；写入失败不得回滚成功 Open/Save、制造 dirty 或阻止普通 Open。

## 4. Owner 与依赖边界

### 4.1 唯一 Recent owner

提出的唯一 owner module 是私有 Qt application-boundary 模块：

```text
movix.ui.qt._recent_projects
└── 唯一 RecentProjectsStore / provider
    ├── QSettings 读取/写入
    ├── canonical path 去重、排序、上限和 display projection
    ├── remove 单项
    └── 输出 immutable Recent projection，不输出 QSettings 对象
```

`WorkspaceWindow` 在 composition 层持有一个 provider 实例，但不重新实现 Recent 规则；`_WelcomePage` 只消费 provider projection 和发送 intent。该 provider 是应用级 UI adapter owner，不进入 `movix.app.__all__`，也不登记到 Python Package API Map。

`Workspace` 继续拥有 Open Recent 的文件校验、path identity、重复路径聚焦、tab publication 和 lifecycle；`WorkspaceCommandRouter` 继续拥有 `DOCUMENT_OPEN_RECENT` 的 command identity、availability、target/revision gate 和 continuation。Recent provider 只拥有路径历史，不拥有 Open 事务。

依赖方向保持：

```text
QSettings
   ↓
movix.ui.qt._recent_projects  --纯值 Recent projection-->  WorkspaceWindow / _WelcomePage
                                                               │
                                                               └─ intent -> WorkspaceCommandRouter
                                                                              │
                                                                              └─ Workspace.open_recent()
```

`movix.app` 不导入 `QSettings`。如果未来需要平台无关测试，provider 的路径记录和 projection 规则可由标准库纯值 helper 在同一私有 owner 内测试；不得因此把 Recent history 提升成第二个 app/domain public API。

### 4.1b Titlebar 与双菜单 owner

| 能力 | 唯一 owner | 允许行为 | 明确禁止 |
| --- | --- | --- | --- |
| Movix brand slot | `movix.ui.qt` private Chrome + Movix 品牌/UI Architecture | 左侧非交互槽位；正式资产未提供前显示文字 `Movix` | Qt 默认窗口图标、临时 Logo、焦点/点击/命令语义 |
| Product Menu | `WorkspaceWindow` composition + 现有 Command projection/action registry | 在 brand slot 正右侧显示熟悉 Menu icon；accessible name/tooltip 为“菜单”；只装载既有 File/Edit `QAction` tree，包括 Export | 第二 QAction/registry、独立 callback/state、Min/Max/Restore/Close caption action |
| System Window Menu | private Window Chrome controller + Qt/Windows behavior boundary | `Alt+Space` 和标题栏非交互区域右键进入；可拥有 Min/Max/Restore/Close | File/Edit、New/Open/Save/Undo/Redo、Product Menu popup 或 Project mutation |
| Main global toolbar | 001B 目标中不存在 | 移除 root/global toolbar；New/Open/Save 与 Undo/Redo 仍由 Product Menu/快捷键进入 | 可见 Main toolbar、重复命令入口、第二 QAction |
| Timeline local tool area | Timeline UI composition；统一 history owner 仍为 Project/Workspace | 未来可投影既有 Undo/Redo action | Timeline 自有 history、第二 QAction、第二 revision owner |
| Titlebar state/focus | Window Chrome controller 投影；业务状态由 Workspace/Router 提供 | 投影工程标题、dirty、active/inactive、window state；按 modal/focus contract 恢复 | 反推 Project truth、跨标签焦点、绕过 modal |

标题栏固定为：`[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`。Logo、工程标题和明确拖动区域之外的中部空白必须由 Chrome 明确区分；只有 `drag_surface` 可启动系统移动。Welcome 与 Editor 不拥有两套标题栏结构。

### 4.2 持久化选择

方案选择：使用 Qt `QSettings` 的 UserScope/NativeFormat，存储一项版本化 JSON 字符串；不新增第三方依赖，不写入 Project JSON。建议键为 `recent_projects/v1/entries`，值为：

```json
{
  "version": 1,
  "entries": [
    {
      "canonical_path": "C:/Projects/Client A.movix",
      "display_name": "Client A",
      "last_used_at_utc": "2026-08-06T06:20:00.000Z"
    }
  ]
}
```

这是 Recent settings record，不是 Project JSON schema；字段名和版本只属于该私有 provider。使用 JSON 单值而不是 `QSettings` array API，目的是让版本、损坏检测和整体安全回空规则明确。NativeFormat 的实际平台存储位置由 Qt 决定，provider 不把设置路径暴露给 `movix.app`。

读取或写入必须在 provider owner 的 GUI/application 边界内完成，不把 `QSettings` 跨线程、跨层或作为 DTO 传递。`sync()`/写入错误只转换为 provider 的非阻塞错误 projection；不改变 Workspace 结果。

### 4.3 固定 QSettings application identity

由 `movix.ui.qt.application` 在创建 Recent store **之前**设置一次：

```text
organizationName = "Movix"
applicationName = "Movix"
```

这两个 identity 只属于 Qt application composition，不进入 Project JSON、`movix.app` 或公共 API。若已有 `QCoreApplication` identity 与上述值不同，实施必须停止并回流；不得静默覆盖嵌入宿主的 identity。后续启动、store 创建和 Welcome projection 都必须复用同一个 identity，不得由 Recent store 自行修改。

## 5. Compact Menu 设计

### 5.1 唯一入口与菜单树

标题栏固定为 `[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`。左侧 Logo 是非交互 Movix 品牌槽位；正式 Logo 资产未提供前只显示文字 `Movix`，不显示 Qt 默认窗口图标，也不制作临时 Logo。Logo 右侧紧邻一个只显示熟悉 Menu icon 的产品菜单按钮；其 accessible name 和 tooltip 均为“菜单”。它拥有一个 `QMenu` popup；不保留可见的传统 `File/Edit` menu bar，也不保留 Main global toolbar。

产品菜单树固定如下：

```text
[菜单]
├── 文件 >
│   ├── 新建
│   ├── 打开
│   ├── 保存
│   ├── 另存为
│   ├── 导出
│   ├── 关闭当前工程
│   └── 退出
└── 编辑 >
    ├── 撤销
    ├── 重做
    ├── 删除
    └── 分割
```

以上是 `VERIFIED current` 的 002A 产品菜单树。Recent 不作为 File 子菜单假入口；Recent 由 Welcome 列表投影。Export 是当前既有 File action，保留在 Product Menu；`文件 / 导出` 只打开当前前台工程的既有 Export Panel，并经当前 Router dispatch，不直接启动 Export、不建立新 owner 或第二 `QAction`。About、Theme 和未实现 View 命令不因此自动加入。Product Menu 不包含 Minimize/Maximize/Restore 或 caption Close；`文件/关闭当前工程` 与 `文件/退出` 是既有产品命令，不等于窗口 caption Close。Min/Max/Restore/Close 只属于独立 System Window Menu。

`REPAIR-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E4` 的 future target 在不重排上述 11 项 identity 的前提下，于 Product Menu 根层追加一项：

```text
[菜单]
├── 文件 >
├── 编辑 >
└── Diagnostics…
```

该 `Diagnostics…` 是唯一 registry 的第 12 项 `QAction`，不是 File/Edit 子菜单项；不复用 `HELP_ABOUT`，不创建第二 Router、第二 registry、第二 callback/state 或独立全局 shortcut。该目标保留为历史 `DECIDED` future target，完整设计已由001E5接受，仍不是当前实现或 Product 完成声明。

产品菜单按钮不是左上角 Window Menu 按钮。System Window Menu 没有可见左上角按钮，只由 `Alt+Space` 或标题栏非交互区域右键打开；它与 Product Menu 使用不同 owner、popup、focus restore 和 modal blocking。

### 5.2 QAction identity 映射

| 菜单位置 | 既有 `CommandId` | 既有 action 语义 |
| --- | --- | --- |
| 文件 / 新建 | `DOCUMENT_NEW` | `WorkspaceWindow.new_project()` |
| 文件 / 打开 | `DOCUMENT_OPEN` | `WorkspaceWindow.open_project()` |
| 文件 / 保存 | `DOCUMENT_SAVE` | 当前前台 tab 的 `save_current()` |
| 文件 / 另存为 | `DOCUMENT_SAVE_AS` | 当前前台 tab 的 `save_current_as()` |
| 文件 / 导出 | `EXPORT_OPEN_PANEL` | 通过当前 Router 打开当前前台工程的既有 Export Panel；不直接启动 Export |
| 文件 / 关闭当前工程 | `DOCUMENT_CLOSE` | 当前前台 tab 的 close lifecycle |
| 文件 / 退出 | `APPLICATION_EXIT` | `WorkspaceWindow.request_exit()` |
| 编辑 / 撤销 | `EDIT_UNDO` | 当前前台 tab 的 Project history undo |
| 编辑 / 重做 | `EDIT_REDO` | 当前前台 tab 的 Project history redo |
| 编辑 / 删除 | `EDIT_DELETE` | 当前 focus/selection 合法时的 delete |
| 编辑 / 分割 | `EDIT_SPLIT` | 当前 focus/playhead/selection 合法时的 split |
| Product Menu 根层 / Diagnostics…（future target） | `APPLICATION_SHOW_DIAGNOSTICS` | 由唯一 `WorkspaceCommandRouter` 发行 `SHOW_DIAGNOSTICS`，打开 `WorkspaceWindow` 拥有的 WindowModal Diagnostics QDialog |

实现只能把既有真实 `QAction` 放入 nested `QMenu`；不得为菜单再创建同义 `QAction`、再写 callback、再读取自己的 enabled 状态或再生成 shortcut。`visible`、`enabled`、`checked`、shortcut、tooltip/status tip 和 disabled reason 都从唯一 Command projection 回写到同一个 action，再由 Menu 展示。当前动作若未实现或不可用，必须保持真实 projection 的隐藏/disabled 结果，不得显示假入口或假可用原因。

New/Open/Save 必须继续存在于文件菜单和既有快捷键；Undo/Redo 必须继续存在于编辑菜单和既有快捷键。未来 Timeline 局部工具区可以投影同一个 `EDIT_UNDO`/`EDIT_REDO` Project history command，但不得创建第二 `QAction`、Timeline 自有 history、第二 Router 或第二 revision owner。Main global toolbar 不属于目标布局；002A 已移除其可见 root/global 入口。Save、Undo 等动作只在产品实际存在的入口之间保持同一 identity、state 和 result，不要求每个动作同时具备所有入口表面。

### 5.3 输入与焦点行为

| 输入 | 预期行为 | 不变量 |
| --- | --- | --- |
| 鼠标点击菜单按钮 | 打开 root `QMenu`，焦点进入 popup 的首个可见菜单项 | 不改变 tab、Project、selection、revision |
| 鼠标点击文件/编辑 | 展开对应 nested `QMenu`；点击 enabled QAction 执行既有 action | 不旁路 Router；disabled 项不执行 |
| 鼠标点击 popup 外 | 关闭菜单并回到打开前焦点；不执行任何动作 | 不产生 Project/Workspace mutation |
| `Alt+M` | 将焦点置于菜单入口并打开 root menu；`Alt` 单独按下不执行产品命令 | 不抢占文本/IME语境，不制造隐含动作 |
| `Alt+Space` | 只打开独立 System Window Menu；不打开 Product Menu | 只允许 Min/Max/Restore/Close 等系统窗口动作，不进入 File/Edit tree |
| 标题栏非交互区域右键 | 打开与 `Alt+Space` 相同的 System Window Menu；不开始拖动 | 不改变 Project/Workspace，不混入 Product Menu |
| 标题栏 Tab 顺序 | Logo、工程标题和 drag surface 不可聚焦；Product Menu -> 最小化 -> 最大化/还原 -> 关闭 | caption controls 只改变 window state/close lifecycle；不进入后台 tab |
| root menu 中 `Alt+F` / `Alt+E` | 选择并展开 `文件` / `编辑` 子菜单；mnemonic 只作用于当前 popup | 不给 hidden command 额外权限 |
| `Left` / `Right` | 在 root 与 nested menu 间返回/进入；同层移动到相邻可见菜单项 | 不改变 current tab |
| `Up` / `Down` | 在同一层按视觉顺序移动；跳过 separator、hidden 和 disabled item | disabled item 可读原因但不触发 |
| `Enter` / `Space` | 触发当前 enabled action 或展开当前 submenu；disabled 时不触发并保留 reason | 与鼠标、Toolbar、shortcut 同一事务 |
| `Esc` | 先关闭当前子菜单，再关闭 root menu；最终回到打开前焦点 | 不回退 Project 或 Workspace |
| `Tab` / `Shift+Tab` | 在当前 popup 的可见、可聚焦菜单入口间正向/反向循环；不进入 hidden/disabled 项；关闭 popup 后再按 Tab 才离开菜单按钮 | popup 是临时焦点范围，不把焦点交给后台 tab |
| 标题栏 Close、`Alt+F4` 或 File/Exit | 都进入已接受 Window Chrome 的同一 `closeEvent` / `request_exit()` 生命周期 | close exactly-once；不闪回 Welcome |

Product Menu 与 System Window Menu 的 modal 规则独立但结果均为阻断：Qt modal/Exit dialog 打开时，两者都不可打开；`Alt+M`、`Alt+Space` 和标题栏非交互区域右键均不得打开任一菜单。caption controls 与 move/resize 服从既有 modal isolation；不得借 Minimize/Maximize/Restore/Close 绕过 modal 或 Exit continuation。未来 native System Window Menu adapter 也必须先满足同一 guards，不能以原生行为放行。modal 结束后分别按各自既有触发点恢复焦点。打开或关闭任一菜单都不推进 Project/Workspace/history/revision。

打开 menu 可能改变 `focus_epoch` 或 application interaction projection，但不能推进 Project revision、session dirty、history、selection、playhead 或 Workspace topology revision。焦点离开当前 tab 的短暂 UI 状态不成为业务真相。

### 5.4 001E4 Diagnostics surface、弹窗与局部操作

future target 的唯一路径固定为：`Product Menu root Diagnostics… QAction -> WorkspaceCommandRouter -> EFFECT_REQUIRED + B -> application-lifetime effect executor -> WorkspaceWindow-owned parented WindowModal QDialog.open()`。Welcome 零标签和 Editor 共用同一个 QAction、Router、effect executor 和 effect ledger；不按页面创建入口副本。该 effect 不创建第二 `QMainWindow`、dock、page、event loop、application entry、Workspace、Router 或 command bus；Diagnostics路线禁止`QDialog.exec()`，不新增`QEventLoop`。

Diagnostics 不注册独立全局 shortcut。`Alt+M` 仍只打开 Product Menu；方向键在 popup 可见项间移动，`Enter`/`Space` 触发 enabled 的 `Diagnostics…`，`Esc` 按已有 nested/root 规则关闭并恢复打开前焦点。normal/restored、minimized/restore、fullscreen、Qt modal/Exit dialog 和 Workspace `EXIT_PREPARING/EXITING/CLOSED` 均沿用现有 Chrome/Router guards：fullscreen 不执行 Product Menu，modal 保持焦点在 modal，Exit 不因 Diagnostics 绕过 continuation。Diagnostics复用既有Theme/About lifecycle policy：Saving、active Export、Close preparing允许但modal优先阻断；`EXIT_PREPARING`、`EXITING`、`CLOSED`拒绝；不建立第二policy family或动态feature flag。

`WorkspaceWindow`持有唯一live dialog引用直到`finished`；创建时连接一次cleanup、记录发起焦点、先建立modal projection，再调用异步`open()`，dialog可交互前不接受绕过modal的输入。live dialog期间Diagnostics和其他Product Menu action均被阻断；`finished`或创建/open失败exactly-once清除引用与modal projection、fresh refresh并恢复发起焦点，不重放effect。

`Copy Summary`、`Open Log Folder`、上下文 `Retry` 只属于 Diagnostics 弹窗内部，不新增 global `CommandId` 或独立 `QAction`。默认View使用product-redacted projection；Details可按既有Accepted边界显示过滤后的完整本地路径和受限错误。每次Copy重新请求独立product-redacted payload，预览与最终QClipboard文本相同，Details或Debug terminal权限不流入Copy；Qt不读日志文件、Project或Widget text生成Copy内容。`Open Log Folder` 只使用 `movix.app` file sink 的实际目录；缺失、权限、系统打开失败分别显示并可 Retry，不使用 cwd、Project、temp、network 或其他 fallback。`movix.app` 拥有纯值 snapshot、redaction、实际目录和Copy payload；当前application composition在创建WorkspaceWindow前已持有唯一runtime，未来通过一次性私有constructor/install handoff注入真实capability，不新增公共Diagnostics DTO、`__all__`名称或API Map条目。实现若实际要求公共边界才停止并回流`CONFLICT`。

Diagnostics 的正常、失败、取消、降级和隐私结果都只影响 application/Qt local projection 或用户明确触发的 QClipboard/系统打开目录副作用；Project、history、dirty、revision、Recovery、Workspace tab/current 和领域错误 owner 始终不变。具体 product-redacted projection、目录失败分类和隐私禁止项由 Local Diagnostics Runtime Contract 的 001E4 小节拥有。

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-COMMAND-SURFACE-001E5 = Accepted`。本次接受001E4与001E4R形成的完整 future command/menu/privacy/handoff/Dialog设计；001E4、001E4R及001E4R2保持历史 `DECIDED`。当前代码仍为28 `CommandId`、6 shell effect、11 QAction、22 `PRODUCT`/6 `FEATURE_UNAVAILABLE`；接受登记不改变实现、Product完成状态或公共API。

## 6. Recent Projects 设计

### 6.1 记录格式、去重与显示

- 记录上限为 **10 项**；上限是应用设置，不是 Project 或 Workspace tab 硬上限。
- `canonical_path` 是规范绝对路径字符串：由已有 Workspace/path identity 规则定义的规范化结果；成功 lifecycle 写入时只接受 fresh Workspace tab/path projection 提供的 canonical path，Recent provider 不以自己的 `resolve` 结果替代 Workspace 的最终 identity。
- settings 加载后的路径只作为既有 canonical candidate 投影；Recent provider 不重新计算 path identity，Open 时仍由 Workspace 重新检查 existence、权限、regular-file、schema 和实际 identity。去重以 provider 已保存的 canonical path 字符串为 key。
- 相同 canonical path 只有一项。重复 Open、Open Recent、New 或 Save As 只更新同一项，不创建重复行；普通 Save 不更新时间。
- 排序按 `last_used_at_utc` 降序；同一时间戳按 canonical path 升序稳定排序。时间持久化为 UTC ISO-8601，Welcome 显示时转换为本地时间。
- `display_name` 取成功生命周期结果中对应 tab 的工程显示名；首次缺失时使用 `.movix` 文件 stem。显示名不成为 identity。
- “工程名”列显示 display name；“路径/父目录”列默认显示父目录 basename。若多项 display name 相同，逐步追加祖先目录直到当前列表内可区分；完整 canonical path 放入 tooltip 和 accessible description。
- “最近使用”列显示本地化相对时间（如“今天 14:20”“昨天”）或本地日期；不持久化本地化文本。该字段覆盖 Open/Open Recent、New publication 和 Save As 新路径的成功建立/使用，不代表普通 Save。
- 单项移除只删除对应 canonical path；不清除 Project、不关闭已打开 tab、不改变 Workspace revision。

### 6.2 精确写入提交点

Recent 的写入是 lifecycle 成功结果被观察到之后的 post-commit side effect。顺序固定为：

```text
Workspace/ProjectSession 成功提交
    -> WorkspaceWindow 收到 terminal result + fresh projection
    -> Recent provider upsert(canonical_path, display_name, utc_now)
    -> Welcome/Editor 刷新 projection
```

| 触发 | 写入条件 | 不写入条件 |
| --- | --- | --- |
| `DOCUMENT_OPEN` | Open 返回 `COMMITTED`，或重复路径成功聚焦既有 tab 的 `NO_OP`，且目标 path 可由 fresh tab/path projection 确认 | dialog cancel、pending、rejected、owner/storage error、stale、目标 path 不可确认 |
| `DOCUMENT_OPEN_RECENT` | Contract enablement gate 已 Accepted、静态 command 已为 `PRODUCT`，且 Open Recent 返回成功 `COMMITTED` 或重复路径 `NO_OP` | gate 未 Accepted、command 仍 `FEATURE_UNAVAILABLE`、普通 Open 失败、pending、rejected 或 stale |
| `DOCUMENT_NEW` | New publication 和 tab commit 成功，目标 path 已成为 fresh tab path | New 取消、覆盖取消、Program Settings 取消、publication failure、rejected、pending/stale |
| `DOCUMENT_SAVE_AS` | Save As 成功提交且新 target 成为 fresh tab path | 目标选择取消、覆盖取消、写入失败、rejected、pending/stale |

Save As 成功后 upsert 新路径；旧路径不因 Save As 自动删除。这样 Recent 仍是已建立的当前路径历史，旧文件若存在仍可通过普通 Open 验证。普通 `DOCUMENT_SAVE` 无论 dirty save 还是 clean no-op 都不更新时间。Close、Exit、tab switch、tab reorder、selection、undo/redo、Preview/Export 状态不写 Recent。

Recent provider 的写入失败必须：

1. 保留刚刚成功的 Workspace/Project 结果，不 rollback、不重试到阻塞主路径、不制造 dirty。
2. 显示非模态、可读的 `Recent 项目无法保存` feedback；普通 New/Open/Save As 仍可继续。
3. 保留内存中的最新 projection，下一次应用启动按实际 settings 状态安全加载；不假装已持久化。

### 6.3 读取、失效项与错误语义

- Contract enablement gate 或 provider cutover 未完成时，Welcome 完全不显示 Recent 区域：不显示“暂不可用”、disabled Recent、Coming Soon 或其他占位；New/Open 始终可用。
- Contract gate 已 Accepted 且正式 provider 已 cutover 后，应用启动时 provider 读取一次；有效 document 生成 projection。JSON malformed、版本不支持或 QSettings value 类型错误时安全回空，并提供非阻塞 `最近项目暂不可用` feedback；不影响 Project、Workspace 或普通 Open。
- 单条记录字段缺失、路径为空或 path 不是绝对 canonical candidate 时丢弃该条，保留其他有效条目；不把整份 settings 判为 Project error。
- 文件不存在、无权限、不是 regular file、格式损坏、legacy/不支持 schema 等路径，点击 Recent 时都转换为既有普通 Open lifecycle 的错误/迁移语义；不由 Recent provider 自己解析 Project JSON，不创建 phantom tab。
- 失效项仍可显示为“无法访问”状态并提供单项移除；点击该项的 Open 仍走普通 Open 失败语义。失败不阻止其他 Recent 或普通 Open。
- 单项移除成功后只从 projection 和 settings 删除该项；移除失败时保留该项，显示非模态反馈，不阻止其他行。
- Recovery candidate、Recent path history 与“恢复上次标签集合”使用不同 owner、不同存储和不同 UI 区域；任何一方不得从另一方推断或自动恢复。
- 正式 provider 的零条目状态显示“暂无最近项目”；provider settings 读取失败显示“最近项目暂不可用”；单项失效保留行并允许 Remove。
- `DOCUMENT_OPEN_RECENT` 的静态 availability 只由 Contract/registry gate 决定，不能由 provider ready、条目数量或故障 projection 动态切换。

### 6.4 Recent 调用边界

Recent row 的 Open intent 至少包含：`DOCUMENT_OPEN_RECENT`、canonical path 和当前 `workspace_revision`。它交给既有 Router；Router/Workspace 负责 current revision gate、path reservation、重复路径聚焦、Project load、legacy decision、tab publication 和 typed error。Recent provider 不接受或生成 `WorkspaceCommandTarget`，不自行比较 tab/current，也不写 path registry。

重复 canonical path 的成功结果只聚焦现有 tab，不创建第二个可写 session；Recent provider 可在 Open/Open Recent 成功聚焦后更新该路径的 `last_used_at_utc`，但不得把 focus 变化误认为 Project mutation。

## 7. 新版 Welcome 设计

### 7.1 布局与视觉层级

在黑曜石深色背景上，Welcome 使用稳定的纵向结构：

```text
+------------------------------------------------------+
| [Movix Logo][菜单] | [工程标题 / 明确拖动区域] | [最小化][最大化/还原][关闭] |
+------------------------------------------------------+
| Project tabs（Editor）或零标签 Welcome 内容           |
+------------------------------------------------------+
|                                                      |
|                 [ + 创建项目 ]                       |
|                    打开项目                          |
|                                                      |
|  最近项目                                            |
|  工程名       路径/父目录       最近打开              |
|  Project A    .../Client A       今天 14:20           |
|  Project B    .../Archive        昨天                 |
|                                                      |
+------------------------------------------------------+
```

Welcome 的 New/Open 在未 hover、未 pressed、未 focused 时采用相同的无边框蓝紫粉轻微对角渐变，由左上蓝色向右下紫粉色过渡，五段依次消费 `brand_blue`、`brand_blue_violet`、`brand_violet`、`brand_action_end`、`brand_magenta`。两者采用相同且不低于 48 logical px 的稳定高度。New 仍是默认键盘焦点和第一操作，但不再以 Create 强视觉主动作、Open 较轻 secondary action 的方式区分二者。New/Open hover 使用同一私有视觉组件，让蓝色以固定宽度、与默认渐变方向协调的渐隐斜向前缘从左向右平滑填满按钮；pressed 使用完整的更深蓝色。focus 使用独立、不改变布局的 2px 外圈/overlay，不把普通按钮边框重新定义为 focus indicator，因此启动时 New 可以仅因 focus cue 与 Open 不同。普通 QPushButton/QToolButton 使用无边框和 6px 圆角，hover 使用中性低 alpha 亮层，pressed 使用中性低 alpha 暗层，checked/selected 保留稳定语义选中颜色。所有颜色仍由唯一 `tokens.json` / QSS template 投影，不得复制 hex 到 Python。当前 hover/pressed 视觉的 reduced-motion 接线尚未实施；不得在此基础上加入 pulse、shine、hue rotation 或循环动效。本按钮动态视觉的后续人工验收不要求生成或保存截图，只回流通过或具体失败状态。

上图的标题栏在 Welcome 与 Editor 完全一致；零标签 Welcome 不因为没有 Project tab 而改变 Logo、Product Menu、drag surface 或 caption controls 的位置。右侧最小化、最大化/还原、关闭 controls 不表示可见左上角 Window Menu。

Welcome 不使用营销式高亮卡片、外发光、渐变边框或大圆角；黑曜石背景、紧凑间距和信息列表优先保留编辑工具的低噪声方向。布局只参考专业视频工具的“动作优先、历史列表其次”信息层级，不复制竞品业务、卡片、广告或大缩略图。

Recent 使用紧凑表格/列表语义而非大卡片：行高稳定、列宽有上限和最小值、长路径省略但可通过 tooltip/accessibility 取得完整值。行尾的移除按钮使用熟悉的移除图标并带完整 accessible name，不用无意义的文字胶囊。

### 7.2 Welcome projection 与焦点顺序

Contract gate Accepted 且 provider 已 cutover 后，Welcome 才消费两个 projection：

```text
WorkspaceState projection: zero tabs / current / lifecycle operation / command state
RecentProjection: loading state / entries / per-entry availability / provider feedback
```

在 gate/provider 未完成前，Welcome 只消费 Workspace projection，完全不创建或显示 Recent 区域。页面不得保存 Project、tab、path reservation、history、dirty 或 Recent settings truth。标题栏焦点顺序固定为 `Product Menu -> 最小化 -> 最大化/还原 -> 关闭`；Logo、工程标题和明确 drag surface 不可聚焦。进入 Welcome 内容后，页面焦点顺序为：

```text
创建项目 -> 打开项目 -> 最近项目列表（复合区域）
```

列表进入后由方向键在行之间导航；`Tab` 离开列表到下一个真实可见控件，`Shift+Tab` 返回上一个控件；不把每个文本列拆成独立 Tab stop。行内移除按钮按列表内部可到达顺序暴露，移除按钮获得焦点时 Enter/Space 只执行移除，不打开工程。Product Menu popup 的 Esc 返回 popup 打开前焦点，New/Open 或 Recent dialog 的取消/失败返回其发起行/按钮；未来 Diagnostics 弹窗的关闭/局部取消也回到 Product Menu 发起焦点。`Alt+M` 只打开 Product Menu；`Alt+Space` 和标题栏非交互区域右键只打开独立 System Window Menu，关闭后恢复各自触发点的合法焦点。Qt modal/Exit dialog 打开时，Product Menu 与 private/equivalent System Window Menu 均被阻断；`Alt+M`、`Alt+Space` 和标题栏非交互区域右键均无菜单动作，caption controls 与 move/resize 服从既有 modal isolation，不得用 Minimize/Maximize/Restore/Close 绕过 modal 或 Exit continuation。Welcome 不创建 Diagnostics 专属 action，继续与 Editor 共用 titlebar command surface。

### 7.3 状态矩阵

| 状态 | 页面显示 | 允许动作 | 焦点/反馈 | 必须保持 |
| --- | --- | --- | --- | --- |
| normal/restored | Welcome/Editor 共用 `[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`；Windows 11 DWM `ROUND(2)`已实现，系统阴影仍为Unproven | Product Menu、caption controls、明确 drag surface | Logo/title/drag surface 不聚焦；菜单与 caption focus 顺序稳定 | 不显示 Qt 默认图标、左上角 Window Menu、传统 File/Edit menu bar 或 Main global toolbar |
| maximized/fullscreen | maximized 显示还原并保持直角；fullscreen 隐藏全部自绘 Chrome 并保持直角，Product Menu/System Window Menu 均不可打开；`Alt+M`、`Alt+Space` 和标题栏非交互区域右键不执行菜单动作 | 只按 Window Chrome state contract 操作；fullscreen 不执行菜单动作 | fullscreen Esc 只按既有规则恢复此前 normal/maximized；modal 存在时 Esc 仍被阻断；不进入 Product Menu | 不用 `QWidget` mask/QSS clipping 伪造圆角；Project/Workspace 不变 |
| Product Menu open | root/nested `文件` / `编辑` popup，根层 future target 还显示 `Diagnostics…` | 既有 New/Open/Save/Undo/Redo 等 projected actions；Diagnostics 由同一 Router/effect executor打开 WindowModal QDialog | `Alt+M`/菜单按钮进入，方向键/Enter/Space触发，Esc/外部点击返回原焦点 | 不含 Min/Max/Restore/caption Close；不与 System Window Menu 共享 popup；Diagnostics 不注册独立 shortcut |
| System Window Menu open | 独立 Windows 行为菜单 | Minimize/Maximize/Restore/Close | `Alt+Space`/标题栏非交互右键进入，关闭后回系统触发点 | 不含 File/Edit 产品 actions，不改变 Project/Workspace |
| Qt modal/Exit dialog open | 主窗口内容、Product Menu、Diagnostics action、private/equivalent System Window Menu、`Alt+M`、`Alt+Space`、标题栏非交互区域右键、caption controls 和 move/resize 均被 modal isolation 阻断 | 只允许 modal/Exit continuation 的既有合法动作；不得执行 Diagnostics、Minimize/Maximize/Restore/Close 绕过 | focus 留在 modal；结束后按各自 owner 恢复 | 不绕过 dirty/task/Exit continuation，不把焦点交给后台 tab |
| Contract gate Accepted、正式 provider 已 cutover、零条目 | 上方创建/打开；Recent 标题下显示“暂无最近项目”诚实空状态 | New、Open | 默认 Create；Open 可直接进入 | 不显示假工程、假历史或 Recovery 占位 |
| Contract gate Accepted、正式 provider 已 cutover、有有效条目 | 紧凑 Recent rows | New、Open、每行 Open、每行 Remove | 默认 Create；列表是复合焦点区 | rows 只来自 projection，不创建 tab |
| Contract gate 或 provider 未完成 cutover | 完全不显示 Recent 区域、disabled Recent、Coming Soon 或“暂不可用”占位 | New、Open | 默认 Create | `DOCUMENT_OPEN_RECENT` 静态保持 `FEATURE_UNAVAILABLE`；New/Open 不受影响 |
| 正式 provider 已 cutover、settings load malformed/不可读 | 显示 Recent 区域并显示“最近项目暂不可用” | New、Open | Open 不被阻塞 | 安全回空，不影响 Project/Workspace |
| 正式 provider 已 cutover、零条目 | Recent 标题下显示“暂无最近项目” | New、Open | 默认 Create；Open 可直接进入 | 无 row 不等于 command unavailable |
| 单项 missing/unreadable/unsupported | 行保留，标记“无法访问”，提供 Remove | Open 仍走普通 Open；Remove | Open 失败回该行；Remove 成功移除 | 不创建 phantom tab；其他 rows 可用 |
| Recent row Open pending | 行和相关 Open 控件进入 pending projection；页面仍是 Welcome | 只保留 modal/operation 合法取消 | pending feedback；焦点留在合法 modal/发起行 | pending 不等于成功，不创建 tab |
| Recent row Open cancel | 行/列表保持原 projection | 继续 New/Open/其他 rows | 焦点回发起行，显示已取消 | 不写 Recent、不改变 tab/current |
| Recent row Open rejected/failure/stale | 行保留；显示普通 Open 错误摘要 | 其他 rows、普通 Open、Remove 仍可用 | 焦点回发起行；不把失败转为 phantom | 不替换既有页面/标签/Project |
| New/Open pending | Welcome 保持可见，动作按唯一 command projection disabled 或受 modal 限制 | modal 合法动作、取消 | 反馈显示 operation 状态 | 不显示空 tab，不把 pending 变成功 |
| New/Open cancel | Welcome 保持 | New/Open/Recent | 回原按钮或 row | 无 publication、无 Recent 写入 |
| New/Open failure/rejection/stale | Welcome 保持，既有 Recent projection不被误改 | 重试、普通 Open、Remove | 结构化错误和原焦点恢复 | 原标签集合/current/Project 不变 |
| New/Open 成功提交 | Workspace fresh projection 先出现目标 tab，再切 Editor | Editor 命令 | focus 到目标 Editor tab | 只在 commit 后离开 Welcome；允许对应 Recent 成功 upsert |
| Recent Remove pending/success/failure | pending 时行不被重复提交；success 移除；failure 行保留 | 其他操作不被阻塞 | success/failure 非模态反馈 | 不动 Project、history、dirty、Workspace revision |
| 最后 tab 成功关闭 | Workspace 真实 terminal 后回零标签 Welcome | New/Open/Recent | 默认 Create | 服从 Accepted close lifecycle；Exit 不闪回 |

上述 modal/fullscreen guards 与当前生产代码和测试已确认的阻断行为一致；002A 已覆盖这些边界，不改变其语义。

### 7.4 New/Open 与 Recent 的事务语义

- Welcome 的 Create/Open 按钮继续触发现有 `QAction`；不直接调用 `Workspace.new_project()`、`Workspace.open_project()` 或自己创建 dialog。
- Recent row 产生 `DOCUMENT_OPEN_RECENT` intent；provider 只提供路径与 Recent projection，Router/Workspace 仍是唯一 lifecycle owner。
- 只有 Workspace 返回成功 terminal result 并完成 tab projection 后，页面才从 Welcome 切到 Editor；Open 成功前不预建 QTab、ProjectSession、runtime 或 phantom tab。
- cancel、pending、failure、rejection、stale 和 late callback 均保持页面/标签集合的原始快照；late callback 不抢焦点、不复活 tab、不更新错误到别的标签。
- Welcome feedback 是非持久 projection，不写 Project JSON、不进入 history、不改变 dirty。

## 8. 验收矩阵与风险边界

战略审核应至少逐项确认：

| 验收域 | 证据要求 |
| --- | --- |
| Titlebar layout | Welcome/Editor 共用 `[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`；Logo 非交互、Menu icon 紧邻 Logo；没有可见左上角 Window Menu、传统 File/Edit menu bar 或 Main global toolbar |
| Menu | `VERIFIED current` Product Menu 只有两级 `文件` / `编辑` 树，并在根层拥有唯一 Diagnostics… action，共 12 项 QAction；没有 caption Min/Max/Restore/Close，未实现项不显示 |
| System Window Menu | 只由 `Alt+Space`/标题栏非交互区域右键进入；可包含 Min/Max/Restore/Close；与 Product Menu owner、popup、focus restore、modal blocking 分离 |
| Command consistency | 产品实际提供的 Product Menu/既有快捷键/Welcome action/未来 Timeline local tool area 入口，其 enabled、visible、checked、shortcut、reason 和 terminal result 一致；Diagnostics future target 只通过唯一 `APPLICATION_SHOW_DIAGNOSTICS`/`SHOW_DIAGNOSTICS` 路由，不复用 About、不新增局部 global command；打开任一菜单不变更 Project/Workspace truth；不创建第二 QAction/history |
| Recent owner | 只能定位一个 `movix.ui.qt._recent_projects` provider；QSettings 不穿过 Qt leaf；无第二 Router/Workspace/registry |
| Recent commit | 仅成功 Open/Open Recent/New/Save As 的 post-commit 写入点可测试；普通 Save、cancel/pending/failure/rejected/stale 无写入；写入失败不 rollback |
| Recent data | canonical 去重、10 项上限、UTC 时间、稳定排序、名称与父目录消歧、单项 Remove、损坏安全回空均有定向测试 |
| Open semantics | 有效 Recent 复用普通 Open；重复 path 聚焦已有 tab；失效项不阻止其他项；成功前无 phantom tab |
| Welcome | 空状态诚实；load failure、单项失效、remove feedback、New/Open pending/cancel/failure/stale 完整；projection-only |
| Keyboard | Product Menu `Alt+M`、System Window Menu `Alt+Space`、方向键、Enter/Space、Esc、Tab/Shift+Tab；标题栏 focus `菜单 -> 最小化 -> 最大化/还原 -> 关闭`；Welcome `创建 -> 打开 -> Recent`；列表方向键与行内 Remove 可达；同一组合无双绑定 |
| Modal/fullscreen guards | Qt modal/Exit dialog 下两种菜单、`Alt+M`、`Alt+Space`、标题栏右键、caption controls 和 move/resize 均阻断；fullscreen 隐藏全部自绘 Chrome、两种菜单不可打开、三类入口不执行菜单动作，modal 存在时 Esc 阻断；未来 native adapter 保留同一 guards |
| DWM/platform boundary | 004D2/004D3已Accepted：Windows style/state/DWM当前行为已实现，Win+Arrow/Edge Snap人工smoke已通过；系统阴影、Snap Layout maximize-hover、fullscreen正式入口、多显示器/混合DPI、High Contrast、读屏与Linux仍未覆盖或未完成 |
| Lifecycle | 自绘 Close、Alt+F4、File/Exit 仍走 Accepted Window Chrome close exactly-once；Exit 不闪回 Welcome |

未覆盖风险：QSettings NativeFormat 在不同 Qt/OS 环境的实际文件/注册表故障注入、Windows 真实窗口的标题栏 hit-test 与 Alt 行为、中文输入法/辅助技术对 mnemonic 的实际冲突、真实 Recent provider 接入后的全量 performance。它们属于后续实施和真实窗口验证，不得用本设计文档替代。

## 9. 后续实施拆分

各批按单一可验证结果、owner边界和原子性组织。所有中间批次都只能产生“集成未完成”的 changeset；除最终验证批完成外，不得宣称 Product 场景完成。

### 9.0 001B 后续四批（A-D 独立顺序批）

001B已由战略复审接受为设计。A、B/C与`003B1`/`003C1`均已Accepted；004D2作为004D3最终集成的一部分接受，004D3已Accepted。Windows Chrome D当前已实现行为门已关闭。

| 批次 | 单一主要目标与非目标 | 允许范围与关键验收 | 停止线/状态 |
| --- | --- | --- | --- |
| A. Logo/Product Menu/Main toolbar cutover | **已完成；`IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`。** 接入非交互文字 `Movix` brand slot、紧邻其右侧的 icon-only Product Menu，并移除 Qt window menu、传统 File/Edit menu bar、Main global toolbar；未改变 Recent/Welcome lifecycle、DWM、native adapter、CommandId/Router/QAction/shortcut/close。 | 只改 `movix.ui.qt` 私有 Chrome/product shell、既有 QSS/resource 和定向 UI tests；固定结构、完整 File/Edit tree、`EXPORT_OPEN_PANEL` identity、Router 打开既有 Export Panel、无第二 QAction/registry 均已验证。 | modal/fullscreen 两种菜单不可打开、`Alt+M`/`Alt+Space`/标题栏右键 guards、caption controls/move/resize 隔离和无 Min/Max/Restore/Close bypass 已覆盖；定向 `148 passed`，战略复跑六个相关 UI 文件 `182 passed`，全仓 `2122 passed, 1 skipped`，唯一 skip 为 `WinError 1314` symlink 权限，用户已确认 Windows 人工测试通过。 |
| B. Windows DWM 圆角 capability spike | **已完成并经战略复审接受。** Windows 11 build`26200`上属性`33`、值`2`可用；normal/restored圆角、maximize直角、restore恢复圆角。 | 仓库外真实Windows证据；系统阴影未证明，不扩大为Snap/fullscreen/平台证据。 | B gate已关闭。 |
| C. 获批后的 native adapter implementation | **已完成；`IMPL-DESKTOP-WINDOW-CHROME-DWM-CORNER-003C = Accepted`。** 只实现DWM ROUND；`003B1`/`003C1`外缘resize修复均Accepted。 | private adapter、标准库`ctypes`、WinIdChange/per-HWND/失败no-op；最外缘8 logical px优先，控件内部原行为不变。 | 无第三方依赖、公共API、mask/region/QSS裁切、nativeEvent、geometry/style或close变化；C gate已关闭。 |
| D. Windows 当前已实现行为门 | **已关闭；004D2/004D3均Accepted。** 非目标：宣称Linux、完整Windows平台、fullscreen产品入口、Snap Layout、主题/辅助技术或Product完成。 | style仅补`WS_THICKFRAME`；maximize/restore统一`ShowWindow(hwnd, 3/9)`；Qt投影状态；DWM按`ROUND(2)`/`DONOTROUND(1)`投影。定向`63 passed`、相关UI`201 passed`、全仓`2164 passed, 1 skipped`，正式`movix`已通过Win+Arrow/Edge Snap等物理smoke。 | 系统阴影、多显示器/混合DPI、Snap Layout maximize-hover、fullscreen正式入口、High Contrast、NVDA/Narrator、`CKA-SC-011`及Linux保持限制；不标记Product完成。 |

本节描述001B Accepted之后的历史顺序批；A-D当前已实现行为门均已关闭。native zoom、DWM和Windows Snap不构成独立PRD完成，系统阴影与完整视觉/平台/Product矩阵仍未完成；不得将未有证据的能力标记为已实现。

### 9.1 `IMPL-DESKTOP-COMPACT-MENU-001A`

- 主要目标：把自绘标题栏的单一“菜单”按钮接到现有真实 QAction，并建立两级 File/Edit popup。
- 非目标：Recent、Welcome 新布局、QSettings、Workspace/app API、第二 Router/registry、Window lifecycle 重写。
- 允许文件：现有 Qt Window Chrome/product shell 私有实现文件；对应 `tests/ui/test_qt_workspace_window.py`、`tests/ui/test_qt_workspace_commands.py` 的定向测试；必要的 Qt 资源文件。不得修改 `movix.app` 公共语义。
- 不变量：菜单树只有本文 11 个动作；动作 identity、projection、shortcut 和结果来自现有 registry；`EXPORT_OPEN_PANEL` 只打开当前前台工程的既有 Export Panel；菜单打开不改变 Workspace/Project；Close/Alt+F4 仍 exactly-once。
- 验收：鼠标、`Alt+M`/mnemonic、方向键、Enter/Space、Esc、Tab/Shift+Tab；disabled/hidden reason；产品实际存在的菜单、快捷键、Panel/局部入口结果一致；Export QAction identity 不变且触发当前 Router/既有 Export Panel；无 visible File/Edit menu bar、Main global toolbar 或 `movix-main-toolbar`。
- 停止线：需要第二 QAction registry、修改 Router/Workspace、为菜单写独立 callback/状态，或不能保持 Window Chrome close boundary时立即停止。
- 是否可提交：即使测试通过也只能作为集成未完成的工作树结果，不可提交、不可发布、不可宣称 Product 场景完成。

可复制子任务提示词：

```text
任务：IMPL-DESKTOP-COMPACT-MENU-001A。
先读 docs/PROJECT_CONTEXT.md、MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md、MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md、WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md 及现有 product_shell/action projection 测试。
只实现唯一自绘标题栏菜单按钮和 File/Edit 两级 QMenu。只复用现有 QAction/CommandId，不创建第二 registry、Router、command bus 或 callback 语义。必须保持 enabled/visible/checked/shortcut/disabled reason 来自唯一 Command projection，打开菜单不改变 Project、selection、current tab 或 revision，Exit/close 继续同一 exactly-once lifecycle。
允许修改 Qt Window Chrome/product shell 私有实现和定向 Qt 测试；不实现 Recent、Welcome 新布局、QSettings、Workspace/app API。验收鼠标、Alt/mnemonic、方向键、Enter/Space、Esc、Tab/Shift+Tab、disabled reason 及菜单/既有快捷键/未来局部工具区一致性。若需要第二 owner、改 app 边界或无法表达状态，停止并回流。测试通过后只能作为集成中间 changeset，不得宣称 Product 完成。
```

### 9.2 `CONTRACT-DESKTOP-OPEN-RECENT-ENABLEMENT-001A`

- 主要目标：修订 Workspace Command Contract 与测试期望，为 Open Recent 代码 cutover 建立 Accepted 前置门。
- 非目标：不修改代码、QSettings、Qt provider、WorkspaceWindow lifecycle、Project JSON 或 Welcome。
- 允许文件：只允许修改 `docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md` 并定义未来测试期望；不得修改生产代码或测试文件，本设计批不修改这些文件。
- 不变量：001A 历史批次当时要求保持静态 23 `PRODUCT` / 6 `FEATURE_UNAVAILABLE`；门 Accepted 前不得切换 availability；Contract 必须固定无条目、provider 故障、正常 Open Recent 的 reason/result。当前代码 oracle 仍是 28 项、22/6。
- 验收：Contract 固定未来将 `DOCUMENT_OPEN_RECENT` 静态改为 `PRODUCT`、计数为 24/5，并定义 registry/command-state/公共行为测试的未来期望；本批不修改 registry 或测试断言，且不引入 runtime provider flag。该历史 future target 不覆盖 001E4 的 29/7/12 Diagnostics target。
- 停止线：无法表达无条目与 provider 故障、需要 Qt 对象进入 `movix.app`、或出现第二 Router/registry 时停止并回流。
- 是否可提交：不可提交。只有战略审核 Accepted 后，后续 cutover 才能开始。

可复制子任务提示词：

```text
任务：CONTRACT-DESKTOP-OPEN-RECENT-ENABLEMENT-001A。
先读 docs/PROJECT_CONTEXT.md、本设计文档第2.1/4/6节和 docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md。
只允许修改 Workspace Command Contract 文档，并定义未来测试期望：当前静态 23 PRODUCT / 6 FEATURE_UNAVAILABLE；Contract Accepted 后由后续 cutover 批将其静态切换为 24/5 PRODUCT，固定无条目、provider故障、正常 OpenRecent 的 reason/result。不得修改生产代码或测试文件，不得引入 runtime provider flag、第二 Router、QSettings 进入 movix.app、Project JSON 或 Welcome 实现。未通过战略审核 Accepted 前不得进入 cutover，也不得提交。
```

### 9.3 `IMPL-DESKTOP-RECENT-STORE-001A`

- 主要目标：只实现私有 QSettings store、记录校验、排序、10 项上限、Remove 和故障 projection。
- 非目标：不修改 command registry、Router dispatch、WorkspaceWindow lifecycle、post-commit upsert、Welcome Recent 显示或 Project JSON。
- 允许文件：`src/movix/ui/qt/_recent_projects.py`、`src/movix/ui/qt/application.py` 中固定 application identity 的最小接线、Recent store 定向测试。
- 不变量：application 在创建 store 前只设置一次 `Movix`/`Movix`；已有不同 `QCoreApplication` identity 时停止；store 不向 Router 注入 flag；gate 未 Accepted 时 Welcome 不显示 Recent。
- 验收：settings record 版本/字段校验、canonical candidate 去重、10 项排序、UTC `last_used_at_utc`、父目录消歧、单项 Remove、损坏安全回空、读取/写入失败 projection；New/Open 不被阻塞。
- 停止线：触碰 command availability/dispatch、WorkspaceWindow lifecycle、Project JSON 或公共 API 时停止。
- 是否可提交：不可提交，属于集成未完成的私有 foundation。

可复制子任务提示词：

```text
任务：IMPL-DESKTOP-RECENT-STORE-001A。
先读本设计文档第4/6节及现有 Qt application composition。只实现私有 movix.ui.qt._recent_projects QSettings store 和纯值 projection；application 在创建 store 前一次性设置 organizationName/applicationName 为 Movix/Movix，若宿主已有不同 identity 必须停止。
覆盖版本/字段校验、canonical candidate 去重、10项排序、last_used_at_utc、名称/父目录消歧、Remove、损坏安全回空和非阻塞故障 projection。禁止修改 DOCUMENT_OPEN_RECENT registry/dispatch、WorkspaceWindow lifecycle、post-commit upsert、Welcome、Project JSON、movix.app 或公共API。gate 未 Accepted 时不显示 Recent。测试通过也不可提交。
```

### 9.4 `IMPL-DESKTOP-OPEN-RECENT-CUTOVER-001B`

- 主要目标：仅在 Contract gate 已 Accepted 后，将静态 registry/dispatch 和 Qt composition 切换到新的 `PRODUCT` Contract。
- 非目标：不实现 post-commit upsert、Recent 写入、Welcome 新布局、Recovery 或第二 command owner。
- 允许文件：已 Accepted Contract 允许的 `src/movix/app/workspace_commands.py`、现有 Workspace dispatch/composition 及对应 command-state/公共行为测试；不修改 Project JSON。
- 不变量：availability 是静态 `PRODUCT`，绝不读取 provider-ready runtime flag；无条目只是不产生 row intent；合法 typed request 仍进入既有 Open lifecycle；provider 故障不改变 command availability。
- 验收：24/5 registry 事实、无条目/provider故障/正常 OpenRecent 的固定 reason/result、重复路径聚焦、失败无 phantom tab、旧 Open/Save semantics 不变。
- 停止线：Contract 未 Accepted、需要动态 availability、改变 Open lifecycle 原子提交点或需要第二 Router 时停止。
- 是否可提交：不可提交，必须等待后续 post-commit、测试、Welcome 和最终验证。

可复制子任务提示词：

```text
任务：IMPL-DESKTOP-OPEN-RECENT-CUTOVER-001B。
前置条件：CONTRACT-DESKTOP-OPEN-RECENT-ENABLEMENT-001A 已经战略审核 Accepted，并且 Contract 已明确 24/5 与 reason/result。
只切换静态 command registry/dispatch 和必要 Qt composition，使 DOCUMENT_OPEN_RECENT 按 PRODUCT Contract 进入现有 Workspace.open_recent lifecycle。provider 不注入 runtime flag；无条目不是 command unavailable；不实现任何 post-commit upsert。更新定向 command-state/公共行为测试，禁止 Project JSON、第二 Router、改变 Open 原子提交点。任何前置条件不满足立即停止，不可提交。
```

### 9.5 `IMPL-DESKTOP-RECENT-POSTCOMMIT-001C`

- 主要目标：只接成功 Open/OpenRecent/New/Save As 结果后的 best-effort Recent upsert。
- 非目标：不修改 command registry/availability、Workspace open/save 原子提交点、Welcome layout、Recovery 或普通 Save 行为。
- 允许文件：现有 Qt composition/product shell 与 `_recent_projects.py` 的 post-commit adapter、对应定向测试；不修改 `movix.app` 公共边界。
- 不变量：只接受 Open 成功或重复路径聚焦、OpenRecent 成功或重复路径聚焦、New publication 成功、Save As 建立新 fresh path；普通 Save dirty/no-op、cancel、pending、failure、rejected、stale、Close、Exit、Undo/Redo、tab switch 均无 upsert。
- 验收：upsert 发生在 fresh terminal projection 后；settings 写入失败不 rollback、不制造 dirty、不阻塞 New/Open/Save As；重复 canonical path 只有一项。
- 停止线：把 Save 纳入写入、在 commit 前写入、改变 command state、调用第二 Workspace/Router 或把 Qt 对象传入 `movix.app` 时停止。
- 是否可提交：不可提交，属于集成未完成的 post-commit 批。

可复制子任务提示词：

```text
任务：IMPL-DESKTOP-RECENT-POSTCOMMIT-001C。
前置条件：Contract enablement 已 Accepted，OpenRecent cutover 已完成。只在 fresh successful terminal projection 之后接 Recent upsert：DOCUMENT_OPEN/重复聚焦、DOCUMENT_OPEN_RECENT/重复聚焦、DOCUMENT_NEW publication、DOCUMENT_SAVE_AS 新 fresh path。
普通 DOCUMENT_SAVE（dirty save 和 clean no-op）绝不更新时间；cancel/pending/failure/rejected/stale/Close/Exit/Undo/Redo/tab switch 不写。settings 写入失败必须 best-effort、非阻塞且不 rollback/制造 dirty。禁止修改 command registry、Workspace 原子提交、Project JSON、Welcome layout 或 app 公共边界。不可提交。
```

### 9.6 `TEST-DESKTOP-RECENT-PROJECTS-001D`

- 主要目标：覆盖 Contract gate、store、cutover 和 post-commit 的完整 Recent 回归矩阵。
- 非目标：不修改契约来迁就实现，不做 Welcome 视觉和 Windows 人工验收。
- 允许文件：`tests/app/`、`tests/ui/` Recent/command/lifecycle 定向测试及最小 fixture/fake。
- 不变量：测试直接验证代码与 typed result；验证 001A 历史静态 23/6 -> 24/5 gate、无条目/provider故障 reason、所有允许/禁止 upsert 分支、Project/history/dirty/revision 分离；当前代码 oracle 仍为 28 项、22/6。
- 验收：settings corruption、单项失效、排序/上限/Remove、identity mismatch stop、Open/OpenRecent duplicate focus、New、Save As、普通 Save dirty/no-op 不写、所有 pending/failure/rejected/stale 和无 phantom tab。
- 停止线：发现动态 availability、错误写入点、第二 owner、错误 typed result 或需要跳过场景时停止回流。
- 是否可提交：不可提交，测试通过也只能证明集成未完成。

可复制子任务提示词：

```text
任务：TEST-DESKTOP-RECENT-PROJECTS-001D。
先读本设计文档第2.1/6/9.2–9.5节、Workspace lifecycle/Command Contract 和现有 app/ui 测试。只补 Recent Contract gate、store、cutover、post-commit 的定向测试。
必须覆盖静态 23/6 与 Accepted 后 24/5、无条目/provider故障/正常 OpenRecent reason/result、QSettings identity mismatch stop、损坏安全回空、10项排序/去重/Remove、Open/OpenRecent/New/Save As 成功写入，普通 Save dirty/no-op 与 cancel/pending/failure/rejected/stale/Close/Exit/Undo/Redo/tab switch 不写，以及 duplicate focus/no phantom tab。不得运行时读取 provider flag、放宽断言、跳过分支或提交。
```

### 9.7 `IMPL-DESKTOP-WELCOME-HOME-001A`

- 主要目标：在 Contract gate 和正式 provider cutover 完成后，接入新版 Welcome Recent projection。
- 非目标：不让未 cutover 的 Welcome 显示 Recent，不修改 Contract/registry、Recent store、post-commit owner、Recovery 或 Project JSON。
- 允许文件：`src/movix/ui/qt/_welcome_page.py`、Qt composition 私有 Welcome 接线、QSS/resource、Welcome 定向测试。
- 不变量：未 cutover 时完全隐藏 Recent 区域；cutover 后零条目显示“暂无最近项目”、settings failure 显示“最近项目暂不可用”、单项失效保留行并允许 Remove；New/Open 始终可用。
- 验收：焦点顺序、键盘行为、真实 projection、pending/cancel/failure/stale、成功前无 phantom tab；Welcome 不拥有 Project、Recent 或 lifecycle truth。
- 停止线：未满足 Contract/cutover 前置、显示 disabled/Coming Soon/“暂不可用”占位、New/Open 被 Recent 故障阻塞或出现第二数据源时停止。
- 是否可提交：不可提交，必须等待最终验证和战略收口。

可复制子任务提示词：

```text
任务：IMPL-DESKTOP-WELCOME-HOME-001A。
前置条件：Contract enablement、Recent store、OpenRecent cutover、post-commit 和 Recent tests 已完成。实现 Welcome projection：未 cutover 时完全隐藏 Recent；正式 cutover 后零条目显示“暂无最近项目”，settings failure 显示“最近项目暂不可用”，单项失效保留行并可 Remove。
New/Open 始终可用且不被 Recent 故障阻塞；顶部 Create/Open、底部紧凑列表、焦点菜单->创建->打开->Recent、Enter/Space、方向键、Esc、Tab/Shift+Tab、pending/cancel/failure/stale 和无 phantom tab 必须成立。只消费 projection/发送 intent，不拥有 Project/Recent/lifecycle。不可提交。
```

### 9.8 `VERIFY-DESKTOP-WELCOME-HOME-WIN-001B`

- 主要目标：完成最终全量测试、Windows 真实人工验收、状态收口和战略接受证据。
- 非目标：不新增功能、不修改 Contract 来迁就失败、不保留 fallback、不补做 Recovery/模板/账号或 Linux 正式发布承诺。
- 允许文件：最终验证允许的定向测试、必要的 `docs/PROJECT_CONTEXT.md` 状态收口和本设计状态；本修订批不修改这些文件。
- 不变量：前七批 owner、静态 availability、post-commit 边界、projection、revision、Close exactly-once 和依赖边界全部成立。
- 验收：全量 pytest、`git diff --check`、链接/越界扫描、Windows 真实入口 smoke；验证未 cutover 隐藏 Recent、cutover 后三类 Recent 状态、New/Open 不阻塞、菜单键盘、失效/Remove、无 phantom tab、Close/Exit 无 traceback。
- 停止线：任一自动测试、Contract gate、QSettings identity、Recent持久化、真实窗口、DPI/焦点或 close exactly-once 失败，回到责任批次；不得宣称 Product 完成。
- 是否可提交：只有最终全量测试、Windows 人工验收、状态收口和战略接受全部完成后，才可提交；此前所有中间批均不可提交。

可复制子任务提示词：

```text
任务：VERIFY-DESKTOP-WELCOME-HOME-WIN-001B。
前置成果：Contract enablement 已 Accepted，Recent store/cutover/post-commit/tests/Welcome 已完成定向验证。只做最终全量测试、git diff --check、链接/越界扫描、Windows 真实入口 smoke 和必要状态收口。
重点证明：未 cutover Welcome 完全隐藏 Recent；cutover 后无条目/读取失败/单项失效语义正确；New/Open 不被故障阻塞；Open/OpenRecent/New/Save As 才写 Recent，普通 Save 永不写；QSettings identity 为 Movix/Movix 且宿主冲突会停止；菜单、焦点、无 phantom tab、Close/Exit exactly-once 正常。不得修改契约来迁就失败，不得保留 fallback。只有所有证据、人工验收、状态收口和战略接受完成后才可提交。
```

## 10. 未决问题

本修订不新增产品语义未决项。以下事项仍必须经过战略审核，但不允许在实现批次中自行改写：

1. `IMPL-DESKTOP-OPEN-RECENT-CUTOVER-001B` 的实现前提是 `CONTRACT-DESKTOP-OPEN-RECENT-ENABLEMENT-001A` 已 Accepted，且 Contract 完整表达 24/5、无条目、provider 故障和正常 Open Recent 的 reason/result。
2. `tokens.json` / QSS template 的后续实现是否能同时投影 Window Chrome `#DF3FF0` 与 Welcome primary action `#B32CFA`，且不把 hex 复制到 Python。

## 11. 002A/002B 交付与停止状态

- `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted` 已完成实现；本次 `CLOSEOUT-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002B` 只同步允许的状态、入口和验收文档，不修改代码、QSS、测试、ADR、Product 或 API Map。
- 不修改 Python、QSS、测试、依赖、schema、公共 API、Workspace、Router、Project JSON、Core 或 history。
- 不运行 pytest，不实现任何后续批次，不执行 git commit。
- 本文继续拥有 Welcome 视觉方向与 owner 边界：Spectrum 2 负责可见组件外观，Movix 负责品牌渐变例外，Fluent/Windows 只负责 Window Chrome 行为，Product/Contract 负责业务语义；Recent 的 provider、command availability 和 Open lifecycle 仍按本文既有前置门执行。
- 既定相关顺序中的 A-D 当前已实现行为门已经关闭；004D2/004D3已Accepted，`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 已关闭 Application Entry/Welcome Windows A-D 实现门。系统阴影仍为Unproven；Chrome视觉集成、主题矩阵、Desktop UI、Product及完整Windows OS矩阵仍未完成。Linux兼容集中到未来统一平台门，不阻塞当前Windows提交审核。
001A仍为Accepted设计基线；001B、002A、B/C、`003B1`/`003C1`记录此前Window Chrome事实，004D2/004D3记录当前Windows style/state/Snap最终集成，`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`记录当前 Application Entry/Welcome Windows A-D 收口。Win+Arrow/Edge Snap及正式`movix`入口人工smoke已通过；fullscreen正式入口、混合DPI、多显示器、High Contrast、完整 NVDA/Narrator、`CKA-SC-011`、Snap Layout maximize-hover与Linux compositor保持未覆盖或未完成，不宣称Product或平台完成。

## 12. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 Accepted

001F7 接受当前 Compact Menu 的 Diagnostics 产品面实现：Product Menu 根层拥有唯一 Diagnostics… action，位于 File/Edit 两个既有子菜单之后，不创建第二入口、不复用 About、不增加全局快捷键。该 action 与唯一 WorkspaceCommandRouter、effect executor 和 WorkspaceWindow 共享，Welcome 与 Editor 不分叉。

当前代码精确为 12 QAction、29 CommandId、7 shell effect、23 PRODUCT / 6 FEATURE_UNAVAILABLE；菜单打开、Diagnostics modal、Details、Copy preview、Open Folder 和 Retry 都只改变 Qt/application projection 或用户明确触发的剪贴板/系统打开副作用，不改变 Project、history、dirty、revision、Recovery、tab/current 或 Recent。用户 VALIDATE-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-WINDOWS-001F6 已通过正式 Windows 清单。

本登记只覆盖 RDI-REQ-036–042、050–056 及 RDI-SC-016–018、022–023 的当前子集；完整 Diagnostics Product、手动日志清理、诊断包、上传、Linux、完整 PySide6/Windows 矩阵仍未完成。001E4/001E4R/001E4R2 的 DECIDED 历史与 001E5 的设计 Accepted 保持不变。
