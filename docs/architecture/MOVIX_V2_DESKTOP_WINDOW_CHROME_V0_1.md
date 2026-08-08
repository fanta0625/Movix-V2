# Movix v2 Desktop Window Chrome v0.1

## 1. 文档状态、范围与来源

- 基础 Window Chrome 设计状态：**Accepted**；`REVIEW-DESIGN-DESKTOP-CUSTOM-WINDOW-CHROME-001A = Accepted`。
- 本次布局返修设计状态：**Accepted**；战略审核：`REPAIR-DESIGN-DESKTOP-CHROME-COMPACT-MENU-LAYOUT-001B = Accepted`。
- `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`：文字 `Movix` brand slot、紧邻其右侧的 Product Menu、独立 System Window Menu、既有 Export QAction identity、无可见 QMenuBar/Main global toolbar 已接入；`Alt+M`、`Alt+Space`、标题栏非交互区域右键、modal/fullscreen guards 与 focus restoration 测试已覆盖。定向 `148 passed`、战略复跑六个相关 UI 文件 `182 passed`、全仓 `2122 passed, 1 skipped`，PySide6/Qt `6.11.1`，唯一 skip 为 Windows `WinError 1314` symlink 权限，用户已确认 Windows 人工测试通过。
- 视觉与行为 authority 收口：`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`。
- Windows Chrome D 当前已实现行为门：**Closed**。`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-STATE-SNAP-004D2 = Accepted`，作为 004D3 最终集成的一部分接受；`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-ZOOM-SNAP-004D3 = Accepted`。
- 004D2/004D3 当前 owner 为 Window Chrome 私有接线、`movix.ui.qt._windows_window_style`、`movix.ui.qt._windows_window_state` 与既有 `movix.ui.qt._windows_dwm_corner`。Windows HWND 在 `WinIdChange` 后只补入 `WS_THICKFRAME`，保留 `WS_POPUP`、`WS_SYSMENU`、min/max box，不加入 `WS_CAPTION`；style 写入或 frame refresh 失败时尝试回滚原 style，且没有 geometry fallback。
- Windows 自有 maximize/restore 入口统一经 `_windows_window_state` 调用 `ShowWindow(hwnd, 3/9)`；caption、drag surface 双击、System Window Menu 与 fullscreen 恢复共用该私有边界。非 Windows 或 offscreen 平台保留 Qt `showMaximized()`/`showNormal()` 路径。native adapter 只发送命令，不拥有第二份窗口状态或 restore geometry；Qt `WindowStateChange` 继续拥有可见状态投影。
- DWM 投影为 normal/restored -> `DWMWCP_ROUND (2)`，maximized/fullscreen -> `DWMWCP_DONOTROUND (1)`。Win+Arrow 由 Windows 拥有，Movix 不注册或模拟系统快捷键；minimum size 保持 `1024×680`。
- 004D3 capability probe：maximize 后 `IsZoomed=True`、`GetWindowPlacement.showCmd=3`、DWM=`1`、caption=`Restore`；restore 后 `IsZoomed=False`、`GetWindowPlacement.showCmd=1`、DWM=`2`、caption=`Maximize`；前后 HWND 不变，restore rect 保持。
- 004D3 最终证据：定向 `63 passed`、相关 UI `201 passed`、全仓 `2164 passed, 1 skipped`；唯一 skip 为既有 `WinError 1314` symlink 权限，PySide6/Qt 未跳过。`compileall`、`git diff --check`、空白与禁止项扫描通过。用户已通过正式 `movix` 完成 caption、双击、System Window Menu、Win+Left/Right/Up/Down、Edge Snap、四边四角 resize、modal、菜单、Close 及无原生 frame/layout 异常的物理人工 smoke。
- 关闭重入修复状态：**Accepted**；`REPAIR-DESKTOP-WINDOW-CLOSE-REENTRANCY-001E = Accepted`。最新证据为定向 `109 passed`、全仓 `2119 passed, 1 skipped`、PySide6/Qt `6.11.1`；唯一 skip 是 Windows `WinError 1314` symlink 权限，用户已通过 Windows 正式产品入口人工测试。
- Windows DWM capability spike（B批）已完成并经战略复审接受：目标 Windows 11 build `26200` 上 `DWMWA_WINDOW_CORNER_PREFERENCE = 33` 与 `DWMWCP_ROUND = 2` 可用；normal/restored 圆角可见，maximize 保持直角，restore 自动恢复圆角；系统阴影未得到证明。
- `IMPL-DESKTOP-WINDOW-CHROME-DWM-CORNER-003C = Accepted`：生产 private owner 为 `movix.ui.qt._windows_dwm_corner`，仅在 `win32` 且 Windows build `>= 22000` 时于真实 `WinIdChange` 后调用 `DwmSetWindowAttribute(HWND, 33, &2, 4)`；同一 HWND exactly-once，新 HWND 可重新应用，native 失败安全 no-op。
- `REPAIR-DESKTOP-WINDOW-CHROME-BRAND-RESIZE-HIT-ZONE-003B1 = Accepted` 与 `REPAIR-DESKTOP-WINDOW-CHROME-CAPTION-PERIMETER-RESIZE-003C1 = Accepted`：normal/restored 最外缘 `8 logical px` 优先于 child widget 交互身份，Logo、Product Menu 与 caption controls 覆盖的窗口外缘均可 resize，控件内部仍执行原有按钮行为。
- C实施证据为 Window Chrome/adapter 定向 `35 passed`、相关 UI 回归 `173 passed`、全仓 `2136 passed, 1 skipped`；C1修复证据为 Window Chrome `25 passed`、相关 UI 回归 `175 passed`、全仓 `2138 passed, 1 skipped`。唯一 skip 均为既有 Windows symlink 权限 `WinError 1314`；PySide6/Qt 测试实际运行，`compileall`、`git diff --check` 与禁止项扫描通过。用户已通过全新正式 `movix` 进程确认自动圆角、maximize/restore、新进程圆角、Logo/caption外缘 resize、按钮内部点击、菜单及一次点击关闭。
- Windows Chrome D 当前已实现行为门关闭，只代表上述 Accepted Architecture 范围内的 Windows 行为已经实现并通过当前设备证据；不代表 Desktop UI、Product、完整 Windows 平台、Linux 或 `CKA-SC-011` 完成。
- 系统阴影仍为 Unproven；多显示器/混合 DPI 受当前单显示器硬件限制；Snap Layout maximize-hover 不因 Win+Arrow 通过而自动完成；fullscreen 没有当前正式产品入口，不伪造完整人工证据；High Contrast、NVDA/Narrator 完整 Product 场景、Chrome 视觉集成和主题矩阵仍未完成。
- `DESIGN-DESKTOP-CUSTOM-WINDOW-CHROME-001A` 是既有工程设计任务标识，不是 Product ID；本次 001B 只返修 Compact Menu/titlebar layout，不重开已 Accepted 的基础 move/resize、状态和生命周期行为。
- 本文规定 Movix 唯一主窗口的自绘标题栏、窗口边框、窗口状态投影、系统交互边界和后续验收；本次状态收口只记录既有实现与证据，不修改 Python、QSS、测试、依赖、schema 或公共 API。
- 本文的长期 authority 固定为：Spectrum 2/Movix 拥有 Chrome 的 surface/text/state 外观；Fluent/Windows 拥有 drag/resize/caption/system-menu/window-state 行为；Qt 是实际 adapter；Product/Workspace 继续拥有 close lifecycle、dirty、task 和 Exit 语义。
- 固定产品/UI Architecture 决定：主窗口采用自绘 Window Chrome，且 Welcome 与 Editor 共用同一标题栏结构：`[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`。Logo 是左侧非交互 Movix 品牌槽位；正式 Logo 资产未提供前只显示文字 `Movix`，不制作临时 Logo，不显示 Qt 默认窗口图标。产品菜单按钮紧挨 Logo 右侧，只显示熟悉的 Menu 图标，accessible name 和 tooltip 均为“菜单”。标题栏仍使用黑曜石中性底色，品牌色只消费 Spectrum 2/Movix approved token；不加入登录、会员、教程、广告等业务；普通 native dialog 继续由 Qt/OS 提供。
- 产品菜单与 System Window Menu 是两个独立 owner：产品菜单只承载既有 `文件` / `编辑` 树；`Alt+M` 只打开产品菜单。`Alt+Space` 以及标题栏非交互区域右键只打开独立 Windows 行为菜单，可包含 Minimize/Maximize/Restore/Close，但不得混入产品菜单。

直接 Product 锚点：

- [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`NAV-001`、`NAV-002`、`DOC-005`、`DOC-012`、`CMD-004`、`VIS-003`、`VIS-004`。
- [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：直接相关的 `WP-SC-002`、`WP-SC-008`、`WP-SC-009`、`WP-SC-011`，覆盖多标签、dirty Close、aggregate Exit 和 active task 生命周期。
- [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)：`CKA-REQ-015`、`CKA-REQ-079`–`CKA-REQ-083`、`CKA-REQ-091`–`CKA-REQ-095`、`CKA-SC-001`、`CKA-SC-010`。
- [`PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md`](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)：`PPC-REQ-006`。

本次 004D 状态收口的直接 Product 锚点只取 [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) 的 `CKA-REQ-008` 与 `CKA-REQ-045`，用于约束 modal 隔离和同一上下文快捷键不冲突。native zoom、DWM、Windows Snap、精确 Logo 位置、最外缘 `8 logical px` 优先级和主工具栏取舍没有独立 PRD 编号，属于 Accepted Window Chrome Architecture 决定；本文不把它们伪装成 Product 完成。

这些需求决定的是窗口中的可达性、可读性、状态保真和工作区尺度，不直接决定标题栏视觉或实现 API。本文不宣称上述 Product 场景已经完成。

Qt 官方依据：

- [Qt 6.8 `QWindow::startSystemMove()` / `startSystemResize()`](https://doc.qt.io/qt-6.8/qwindow.html)：系统支持时启动窗口管理器的交互移动/缩放；Qt 明确建议用它替代 `setPosition`，Wayland 上尤其如此。
- [Qt 6.8 `Qt::FramelessWindowHint`](https://doc.qt.io/qt-6/qt.html)：产生无边框窗口。
- [Qt 6.11 `QWindow`](https://doc.qt.io/qt-6/qwindow.html)：窗口状态、`showNormal`/`showMaximized`/`showMinimized`/`showFullScreen`、`screenChanged` 与系统移动/缩放 API。
- [Qt 6.9 `Qt::ExpandedClientAreaHint` 与 `safeAreaMargins`](https://doc.qt.io/qt-6/qt.html)：两者均为 Qt 6.9 新增；不能作为当前最低 PySide6 6.8 的基础契约。
- [Qt Widgets restoring geometry](https://doc.qt.io/qt-6/restoring-geometry.html)：`QWidget::saveGeometry()` / `restoreGeometry()` 可保存窗口几何与最大化/全屏状态；本设计不把几何写入 Project 或 Workspace。

## 2. 目标与非目标

### 2.1 目标

1. 在唯一 `WorkspaceWindow(QMainWindow)` 内提供自绘标题栏和边框，并保持标准 Qt Widgets、现有 theme owner 与 Workspace composition。
2. 将标题、当前工程名、dirty、活动/非活动、normal/maximized/minimized/fullscreen 等窗口状态投影到标题栏，不产生第二份业务状态。
3. 使用 OS/窗口管理器负责交互移动与缩放；不通过持续 `setGeometry` 手写拖动或 resize。
4. 使自绘按钮、Alt+F4、File/Exit、系统关闭请求共用既有 `WorkspaceWindow.closeEvent` 与 `request_exit()` 生命周期。
5. 明确 Windows 平台能力的证据边界，并为 Linux X11/Wayland 保留 Qt 通用路径但不提前宣称正式支持。
6. 在 100%/150%/200% DPI、1024×680、High Contrast、键盘和基础屏幕阅读器路径下保持可见、可聚焦、可理解的 Chrome 控件。
7. 固定 Welcome 与 Editor 共用的标题栏顺序：左侧非交互 Movix 品牌槽位、紧邻其右侧的产品菜单按钮、中部工程标题与明确拖动区域、右侧 caption controls。
8. 将产品菜单与 System Window Menu 分离：产品菜单复用既有 `QAction`/Command projection；System Window Menu 只拥有 Windows caption 行为。
9. 移除目标布局中的可见 Qt window menu、传统 File/Edit menu bar 和 Main global toolbar；保留文件/编辑菜单与既有快捷键作为产品命令入口。

### 2.2 非目标

- 不改变 `Workspace`、`ProjectSession`、history、command、dirty、task、Exit Contract、Project JSON 或任何 app/core/editing 语义。
- 不创建第二个 `QMainWindow`、Router、command bus、Workspace 或 theme owner；不向 `movix.app`/`movix.core`/`movix.editing` 传递 Qt 对象。
- 不自绘普通 `QDialog`、`QMessageBox`、`QFileDialog` 或其他 modal；它们继续拥有各自的 native/Qt dialog chrome。
- 不设计窗口布局中的 Media、Monitor、Timeline、Inspector、Export 业务区域；这些仍由 Accepted UI Foundation 和各领域 owner 负责。
- 不提供跨平台等价的正式支持声明，不实现 macOS chrome，不引入第三方 frameless 库或 `pywin32` 等新依赖。
- 不把 Windows Snap Layout 飞出菜单、DWM 阴影/圆角或任意 Linux compositor 特性写成仅凭自动测试即可完成的保证。
- 002A 已实现并收口 Logo/Product Menu/Main toolbar cutover；DWM capability spike、生产圆角 adapter、两次 resize 修复与004D2/004D3最终集成也已 Accepted。Windows Chrome D当前已实现行为门已关闭；系统阴影与完整视觉/平台/Product矩阵仍未证明或完成。
- 不把产品菜单中的 `文件/关闭当前工程` 或 `文件/退出` 与 caption Close 混为一谈；前者仍是既有产品命令，后者只属于 System Window Menu/右侧 Close control。

## 3. 与 Accepted UI Foundation 的冲突

[`MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md`](MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) 当前状态为 Accepted。其第 2.2 条第 1 项要求使用标准 Qt Widgets 构建“原生桌面结构”；在本次状态收口前，原第 9 节曾规定 Windows/Linux 的 window chrome 由 Qt/OS 提供。第 3 节的唯一 `WorkspaceWindow(QMainWindow)`、theme owner、Qt leaf 和业务 owner 边界与本文一致。

本文的自绘 Window Chrome 与上述“由 Qt/OS 提供原生 window chrome”条款存在明确冲突，不能通过措辞解释为兼容。该设计现已由 `REVIEW-DESIGN-DESKTOP-CUSTOM-WINDOW-CHROME-001A = Accepted` 接受；本次状态收口正式替换 Foundation 中关于 window chrome 的旧条款，并同步其后续批次与验收边界。该接受只授权按本文分批实施，不改变 Foundation 的其他 Accepted 决定，也不代表代码或平台验收完成。

该冲突不扩展到以下仍然有效的 Accepted 决定：Qt Widgets、唯一 `WorkspaceWindow`、唯一 `_QtSemanticThemeOwner`、token/QSS 单一颜色真相、logical-pixel 布局、状态不只靠颜色、`movix.ui.qt` 叶子边界和“不改变 Project/Workspace/history/revision”的原则。基础行为实现已在上述当前证据下收口，但不改变这些视觉集成与产品验收边界。

001B 只修订标题栏的可见结构、产品菜单/System Window Menu 分离和主工具栏去除目标；002A 已按该边界完成实现。它不重开 001A 已 Accepted 的基础移动、缩放、窗口状态和 close lifecycle。当前实现已移除可见 Qt window menu、传统 File/Edit menu bar 和 Main global toolbar，并保持既有命令、Router、QAction identity、shortcut、Project/history/revision 与 close lifecycle。

## 4. 方案选择

### 4.1 选择：Qt 通用路径为基础，Windows native adapter 分阶段门控

选择方案三的分阶段形态，具体是：基础 v0.1 先完成 Qt 通用路径，Windows 私有 native adapter 只有在独立 spike 和战略复审批准后才进入实现；当前该 B/C gate 已满足并完成生产接线：

```text
WorkspaceWindow(QMainWindow)
└── private _WindowChromeController / _WindowChromeWidget
    ├── shared titlebar（Welcome 与 Editor 共用）
    │   ├── [Movix Logo][菜单] [工程标题/明确拖动区域]
    │   └── [最小化][最大化/还原][关闭]
    ├── Qt Widgets 自绘 titlebar、controls、border hit zones
    ├── QWindow.startSystemMove()
    ├── QWindow.startSystemResize(Qt::Edges)
    ├── independent Product Menu（既有 File/Edit QAction tree，包括 Export）
    ├── independent System Window Menu（Alt+Space / non-interactive titlebar right-click）
    └── private Windows adapters（004D3 最终集成已 Accepted）
        ├── _windows_window_style：WinIdChange 后仅补 WS_THICKFRAME
        ├── _windows_window_state：ShowWindow(hwnd, 3/9) 命令边界
        └── _windows_dwm_corner：ROUND(2) / DONOTROUND(1) 状态投影
```

这里的“Windows 私有 native adapter”不是新的公共 Python API，也不是第三方运行时依赖。当前已实现 owner 为 `movix.ui.qt._windows_window_style`、`movix.ui.qt._windows_window_state` 与 `movix.ui.qt._windows_dwm_corner`，只通过 Qt native window boundary 和 Python 标准库 `ctypes` 适配 Windows。若未来扩展需要新增 `pywin32`、其他 Win32 package 或把 Win32 类型泄漏到 app/core，仍必须触发停止线并回流决策。

基础 v0.1 的共同路径仍由 Qt 完成：`FramelessWindowHint`、`startSystemMove()`、`startSystemResize()`、等价 Alt+Space/system menu、四种状态投影和 close lifecycle。标题栏的明确空白拖动区域在 press 时调用 `windowHandle().startSystemMove()`；四边/四角 hit zone 在 press 时调用 `windowHandle().startSystemResize(edges)`。返回 `False` 时不进入手写 geometry fallback。Windows edge Snap 与 Win+Arrow 由 Windows window manager 拥有，Movix 不注册或模拟对应系统快捷键；Windows 自有 maximize/restore 命令则在 004D3 后统一经私有 `ShowWindow(hwnd, 3/9)` 边界，非 Windows/offscreen 继续使用 Qt 状态调用。

基础 Qt 路径中的 `Alt+Space/system menu` 只表示独立的 System Window Menu 等价入口；它不复用 Product Menu popup，也不把 Minimize/Maximize/Restore/Close 注入 `文件` / `编辑` 树。标题栏非交互区域右键必须进入同一 System Window Menu；Product Menu 只由 `Alt+M` 或左侧菜单按钮进入。

条件增强包括 Windows 11 maximize-hover Snap Layout flyout、DWM 圆角、DWM 阴影和 native non-client hit-test。当前 DWM 圆角、Windows style 补强和 native maximize/restore 命令边界已完成战略批准、生产接线与正式入口人工确认；系统阴影仍未证明，Snap Layout flyout 与 native non-client hit-test 未实现。adapter 只发送 style/state/DWM 平台命令，不拥有第二份状态、restore geometry、关闭、High Contrast 颜色或 dirty 语义；Qt `WindowStateChange` 与唯一 theme owner 继续投影可见状态和颜色。

### 4.2 版本决策

当前最低依赖继续为 `PySide6>=6.8,<7.0`，本任务不修改 `pyproject.toml`。

不选择 Qt 6.9+ `ExpandedClientAreaHint` 混合方案作为基线，原因是：

1. `ExpandedClientAreaHint` 和 `safeAreaMargins` 是 Qt 6.9 新增，不能由最低 6.8 的公共路径稳定使用。
2. 该方案表达的是把 client area 扩展到可能与系统 titlebar UI 冲突的区域，适合与系统标题栏协作；它不是本文完全替代系统 chrome、提供自绘按钮和统一跨平台 hit-test 的最低共同契约。
3. 未来若最低版本升至 6.9，仍只能作为 capability-gated 优化，并须重新验证 safe area、Windows DWM、modal、DPI 和平台矩阵；不能在本批预留未实现的 API。

不选择纯方案一作为最终 Windows 设计，是因为它能覆盖系统移动/缩放和 edge snap，却不能单独证明自绘 maximize button 的 Snap Layout flyout、原生 system menu、DWM round corner/shadow 与 High Contrast 行为。Qt 通用路径仍是核心，但 Windows 目标需要窄 adapter 和真实平台证据，所以最终记录为方案三。

## 5. Owner、边界与依赖图

### 5.0 Spectrum/Fluent/Qt authority

Window Chrome 不建立第二套 Theme 或业务状态。Fluent 在本文只表示 Windows Window Chrome 的行为边界，不引入 WinUI、Fluent runtime、Fluent color token 或 Fluent common controls。

| 能力 | 唯一 authority | Qt 实际边界 |
| --- | --- | --- |
| Chrome surface、text、brand、hover、pressed、focus、disabled、active/inactive 外观 | Spectrum 2 + Movix approved token | `QPalette`、QSS、private visual projection |
| drag surface、system move、resize、caption controls、system menu、window state、Snap/DWM capability | Fluent/Windows behavior boundary | `QWindow` API 与必要 private Qt/platform adapter |
| close、dirty、active task、Exit continuation、terminal close | Product/Workspace Contract | 现有 `WorkspaceWindow.closeEvent()` / `request_exit()` |

普通 Button、ActionButton、ToolButton、Menu、Tab、Input、Dialog、ScrollArea、Toolbar、Status/Feedback 均不由 Fluent 拥有视觉；普通 native dialog 的系统 chrome 继续由 Qt/OS 提供，内部内容遵守 Spectrum/Movix 视觉规则。

### 5.1 Owner

| 能力 | 唯一 owner | Window Chrome 可做 | 明确禁止 |
| --- | --- | --- | --- |
| Workspace、Project、history、dirty、task、revision | 现有 `movix.app.Workspace` / `ProjectSession` | 读取 fresh projection | 保存副本、推断 dirty、推进 revision |
| New/Open/Close/Exit 语义 | 现有 `WorkspaceCommandRouter` 与 lifecycle owner | 发出既有 Qt intent | 新建 Router/command bus、绕过 dialog/continuation |
| 主窗口壳与页面 | 现有 `WorkspaceWindow` | 接入唯一 private Chrome controller | 第二 `QMainWindow`、第二 Workspace |
| Window Chrome | 新增 `movix.ui.qt` 私有组件/controller | shared titlebar、brand slot、caption controls、border、hit-test、window-state projection | Project/Workspace/task truth、theme ownership、第二可见 Window Menu |
| Movix brand slot | Movix 品牌/UI Architecture + Spectrum/Movix token | 非交互品牌槽位；正式资产缺失时显示文字 `Movix` | Qt 默认窗口图标、临时 Logo、焦点/点击/命令语义 |
| Product Menu | `WorkspaceWindow` composition + 现有 Command projection/action registry | 紧邻 brand slot 放置 Menu icon；复用包括 `EXPORT_OPEN_PANEL` 在内的既有 `QAction`/`CommandId` 和 File/Edit tree | 第二 QAction、第二 action registry、独立 callback/state、caption commands |
| System Window Menu | Window Chrome private controller + Qt/Windows behavior boundary | 响应 `Alt+Space` 和标题栏非交互区域右键；拥有 Min/Max/Restore/Close | File/Edit 产品动作、Project/Workspace command truth、Product Menu popup |
| Main global toolbar | 001B 目标中无 owner、从 root composition 移除 | 允许未来 Timeline 局部工具区投影既有命令 | root/global New/Open/Save/Undo/Redo、第二 QAction、第二 history |
| Timeline local tool area | Timeline UI composition；命令 owner 仍为 Workspace/Project history | 未来可显示 Undo/Redo 的既有统一 history 命令 | Timeline 自有 history、第二 `QAction`、独立 revision/undo stack |
| 颜色与 QSS | 现有 `_QtSemanticThemeOwner` | 消费同一 token projection | 第二 theme owner、标题栏内联 hex |
| Windows platform adapter | `movix.ui.qt` 私有实现 | 仅补 `WS_THICKFRAME`、发送 `ShowWindow(hwnd, 3/9)`、投影 DWM `ROUND(2)`/`DONOTROUND(1)` | 第二份状态、restore geometry、`WS_CAPTION`、`WM_NCHITTEST`、public API、app dependency、第三方 Win32 package |
| 普通 dialog | 现有 Qt/OS dialog | 只提供 parent/owner window | 自绘 dialog chrome 或接管 dialog lifecycle |

### 5.2 依赖图

```text
movix.ui.qt.application
    └── WorkspaceWindow(QMainWindow)
        ├── existing WorkspaceCommandRouter / QAction / lifecycle callbacks
        ├── existing _QtSemanticThemeOwner
        └── private WindowChromeController
            ├── private WindowChromeWidget
            ├── QWindow move/resize/state APIs
            └── optional WindowsNativeAdapter

movix.core / movix.editing / movix.app  -X-> WindowChrome / PySide6 objects
WindowChrome -X-> Project mutation / history / command truth / task owner
```

Controller 的最小输入是现有 `WorkspaceWindow` 已经观察到的 fresh state projection：当前标题、dirty/attention 文本、enabled/disabled、窗口状态和 active/inactive。实现可以由 `WorkspaceWindow._sync_from_workspace()` 在现有同步点调用私有 `set_projection(...)`，不新增 app 公共 DTO/API；标题栏不直接从 QTabWidget 数量反推业务真相。

### 5.3 视觉结构

```text
+------------------------------------------------------------------+
| [Movix Logo][菜单] | [工程标题 / 明确拖动区域] | [最小化][最大化/还原][关闭] |
+------------------------------------------------------------------+
| Project tabs / Welcome or Editor                                  |
+------------------------------------------------------------------+
```

- 标题栏建议 40 logical px 高度，按钮使用稳定的方形 logical-pixel geometry；实际 metric 必须由 Qt style 和 1024×680 实机验证校准。上图左到右顺序不可交换。
- 左侧 brand slot 是非交互 `Movix` 品牌文字/正式资产槽位，不显示 Qt 默认窗口图标；产品菜单按钮紧挨其右侧，只显示熟悉的 Menu icon，accessible name 与 tooltip 均为“菜单”。
- 标题栏中部同时投影当前工程标题/dirty 与明确的空白 `drag_surface`；标题 label、brand slot、Product Menu、caption controls 和 resize zone 都不是 drag surface。
- 只有中心明确标记的空白 `drag_surface` 可启动 move；不把标题 label、按钮间隙、Project tabs、Main global toolbar（目标中已移除）或任意 child widget 的事件冒泡当作拖动授权。
- 目标布局不显示可见 Qt window menu，不显示传统 File/Edit menu bar，不显示 Main global toolbar。Product Menu 的 File/Edit tree 是唯一产品菜单入口；System Window Menu 是独立行为入口。
- 渐变只用于小面积品牌标识或主动作，不铺满标题栏；关闭按钮默认中性，hover/pressed 明确显示危险状态。
- active/inactive 必须同时通过对比度、边框/状态标识和可读文本区分，不能只改变颜色。

## 6. Hit-test 与输入规则

### 6.1 移动

1. `drag_surface` 只接受 primary-button press；若窗口是 normal/restored 且没有 modal 捕获输入，调用 `windowHandle().startSystemMove()`。
2. brand slot、Product Menu、caption controls、文本输入、Project tab、Timeline 局部工具区、Timeline、任意可交互 child widget 优先消费自己的事件，不传播为 drag；目标中不存在 Main global toolbar。
3. 双击 `drag_surface` 与 caption、System Window Menu、fullscreen 恢复共用同一最大化/还原请求边界；Windows 自有路径发送 `ShowWindow(hwnd, 3/9)`，非 Windows/offscreen 使用 Qt 状态调用。双击控件不改变窗口状态。
4. `startSystemMove()` 返回 false 时不修改 geometry；这属于平台 capability failure，不能用持续鼠标跟随补救。

### 6.2 Resize

- normal/restored 状态下，窗口外缘四边和四角提供固定 `6–8 logical px` hit zones；角点优先于相邻边，使用 `Qt.TopEdge`、`BottomEdge`、`LeftEdge`、`RightEdge` 组合调用 `startSystemResize(edges)`。
- 最外缘 `8 logical px` 的 resize 判定优先于 child widget 的交互身份；Logo、Product Menu、caption buttons 或其他控件覆盖外缘时仍进入对应 edge/corner resize，控件内部非外缘区域继续由控件自身消费且不触发 move/resize。
- maximized、minimized、fullscreen 和 native modal 阻塞期间不保留 resize cursor 或 resize start；restore 后重新计算。
- `setMinimumSize` / layout minimum 保持至少 `1024×680` logical px；adapter 不绕过 Qt/window-manager 的最小尺寸限制。
- 屏幕、DPI、font metric 或窗口状态变化时，按当前 widget logical geometry 重新计算 hit zones；不缓存物理像素值。
- 不实现 `mouseMove -> setGeometry`，不从 `frameGeometry` 推导业务状态，不在 `QGraphicsItem` 中做窗口 hit-test。

### 6.3 Windows adapter 的职责判定

| Windows 能力 | 是否需要 adapter | 设计结论与证据边界 |
| --- | --- | --- |
| 拖动时 edge snap / 基础贴靠 | 否（Qt 通用 API） | `startSystemMove()` 官方说明包含窗口管理器 snap/tiling/边缘动画；由 Windows 实机确认，不自称所有 OS build 一致。 |
| 四边/四角系统 resize | 否（Qt 通用 API） | `startSystemResize(edges)` 是首选；失败只报告 capability，不手写 geometry。 |
| Windows 11 Snap Layout maximize-hover flyout | 条件增强 | Frameless 自绘按钮不会因为 `QWindow` 状态 API 自动获得 Shell flyout；由 native spike 验证可行性，未批准/未实现时记录为未覆盖，不阻塞基础 Qt Chrome。 |
| Alt+Space 与标题栏非交互区域右键的 System Window Menu | 否（基础 Qt 路径） | 使用独立于 Product Menu 的私有 `QMenu`/系统等价入口；Minimize/Close 保持既有路径，Maximize/Restore 与 caption、双击、fullscreen 恢复共用私有请求边界。Windows 调用 `ShowWindow(hwnd, 3/9)`，非 Windows/offscreen 调用 Qt；不得放入 File/Edit action tree。 |
| DWM 阴影 | 条件增强，未证明 | B spike 与 C 实施没有证明系统阴影；保持未完成，不手写持续阴影层，也不把圆角证据扩大为阴影证据。 |
| DWM 圆角 | 已实现并 Accepted | 私有 `movix.ui.qt._windows_dwm_corner` 在受支持 Windows 的状态变化后投影：normal/restored=`ROUND(2)`，maximized/fullscreen=`DONOTROUND(1)`。004D3 capability probe 与正式 `movix` 人工证据已确认 maximize/restore；系统阴影仍未证明。 |
| HWND style 补强 | 已实现并 Accepted | `WinIdChange` 后由 `_windows_window_style` 只补 `WS_THICKFRAME`，保留 `WS_POPUP`、`WS_SYSMENU`、min/max box，不加入 `WS_CAPTION`；写入或 frame refresh 失败尝试回滚，且不进入 geometry fallback。 |
| native maximize/restore | 已实现并 Accepted | `_windows_window_state` 只验证 HWND 并发送 `ShowWindow(hwnd, 3/9)`；不持有第二份状态、restore geometry 或成功后的可见投影。 |
| WM_NCHITTEST/非客户区观察 | 未实现 | 当前不存在 `WM_NCHITTEST` 或 `nativeEvent`；Qt `startSystemMove`/`startSystemResize` 与 Windows style/state adapter 已覆盖当前 Accepted 行为，不重复接管非客户区。 |

Windows adapter 的实现停止线是：需要第三方 Win32 package、修改 `Workspace`/`closeEvent` Contract、引入第二个窗口 owner，或无法在 native callback 异常时保持主窗口可关闭，则停止而不保留 fallback。

### 6.4 Linux 策略与证据等级

| 平台 | 策略 | 证据等级 |
| --- | --- | --- |
| Linux/X11 | 仍使用 Frameless + Qt `startSystemMove`/`startSystemResize`；不使用 Xlib/WM 私有依赖。System Window Menu、shadow、corner 和 Snap 由 WM 能力决定，失败不手写 geometry。 | Qt 官方 API 级别；corner/阴影及不同 WM 的真实行为未覆盖，不能宣称正式支持。 |
| Linux/Wayland | 只依赖 compositor 支持的 `startSystemMove`/`startSystemResize`；不调用 `setPosition` 伪造移动，不实现私有 Wayland protocol。Qt 官方明确指出 Wayland 上 `setPosition` 可能不支持，而 system move 是应用影响位置的路径。 | Qt 官方跨平台语义；Linux compositor 的圆角/阴影与系统菜单状态保持未覆盖。 |
| Linux native system menu | v0.1 不承诺与 Windows OS menu 等价；可用 Qt 私有 `QMenu` 作为产品层等价动作，但不写正式 Linux system-menu 兼容声明。 | 未形成正式平台验收证据。 |

Linux X11/Wayland、WSLg 与发行版兼容不拆成当前多个尾项；在 Windows 阶段之后统一进入未来 `IMPL/VERIFY-DESKTOP-LINUX-COMPAT-FUTURE` 平台门。在该门执行前，不能把 Qt offscreen、WSLg、Xvfb 或任意单一发行版结果写成 Linux 正式支持；该门不阻塞当前 Windows Chrome 或 Application Entry D。

## 7. Window state、视觉状态与可访问性

### 7.1 状态投影规则

窗口可见状态只来自 Qt `windowState()`/`windowStates()`、`isActiveWindow()` 与现有 fresh Workspace projection。Windows native adapter 只发送命令，Qt `WindowStateChange` 继续拥有 caption、resize zone 与 DWM preference 的可见状态投影；Window Chrome 不把状态写回 Workspace，也不保存第二份 restore geometry。`WindowActive` 是 Qt 状态观察值，不作为 `setWindowState` 输入。

fullscreen 状态固定为：隐藏全部自绘 Chrome。用户按 Esc 时只退出 fullscreen，并恢复进入 fullscreen 前保存的 normal 或 maximized 状态；该 Esc 路径不调用 Router、不发起 Exit、不关闭 Project。若 native dialog 或 Exit dialog 正在 modal，Chrome 不抢占 Esc，Esc 由 modal/既有 dialog Contract 处理。

标题栏控件使用标准 Qt button semantics：最小化 accessible name `Minimize window`、最大化/还原按状态为 `Maximize window`/`Restore window`、关闭为 `Close window`；左侧 Product Menu 是 icon-only button，accessible name 和 tooltip 固定为“菜单”，不得称为 `Window menu`。Logo/brand slot、工程标题和明确 drag surface 均非交互、不可获得 button focus。所有交互控件有稳定 focus policy、keyboard activation 和 visible focus ring。角色沿用 Qt 标准 button/menu role；不可用状态必须暴露 disabled，不仅变灰。System Window Menu 没有可见左上角按钮，只由 `Alt+Space` 或标题栏非交互区域右键触发。

### 7.2 视觉状态

| 控件/状态 | default | hover | pressed | focus | disabled/inactive |
| --- | --- | --- | --- | --- | --- |
| Movix brand slot | 黑曜石 surface、文字 `Movix` 或正式 Logo 资产 | 无交互 hover | n/a | 不可聚焦 | inactive 仍可识别，不显示 Qt 默认窗口图标 |
| Product Menu | 黑曜石 surface、熟悉 Menu icon | 明确 surface lift | accent press | 非颜色 focus ring | muted 但文字可读；不含 caption commands |
| System Window Menu | Qt/Windows system surface 或独立等价 menu | 由系统行为决定 | 由系统行为决定 | 由系统/Qt menu semantics 提供 | 只含 Min/Max/Restore/Close 等 window behavior |
| Min/Max/Restore | Spectrum neutral button appearance | surface lift | 明确 pressed | 独立 2 px 外圈/overlay，不改变布局 | disabled/不可用原因可读 |
| Close | Spectrum neutral button appearance | error-tinted hover | error pressed | 独立 2 px 外圈/overlay，不改变布局 | inactive 仍可辨识，pending 时由 lifecycle 状态保护 |
| Project title | current title + dirty 文本投影 | 无拖动语义 | n/a | label 不抢夺输入焦点 | inactive 不隐藏 dirty/attention |
| Empty drag surface | 黑曜石 surface | cursor/轻微边界反馈 | move starts only after system call | 不作为键盘命令控件 | modal/disabled 时不启动 move |

状态不能只靠蓝/紫/洋红或红色表达；dirty、pending、failure、inactive、focus 至少还要有文本、图标、位置或 accessible state 之一。普通 Chrome button 的 default/hover/pressed 保持无边框；focus 使用独立 2 px 外圈/overlay。标题栏不加入大面积品牌渐变。

### 7.3 键盘与辅助技术

- `Alt+M` 是 Product Menu 的唯一产品级标题栏组合键：它将焦点置于菜单按钮并打开 File/Edit root menu；Product Menu 关闭后恢复打开前的合法焦点。`Alt+M` 不得绑定第二个产品命令，菜单显示的组合键必须与实际行为一致。
- `Alt+Space` 是 System Window Menu 的唯一系统窗口组合键；标题栏非交互区域右键打开同一独立窗口行为菜单。它可以包含 Minimize/Maximize/Restore/Close，但不得包含 New/Open/Save/Undo/Redo 或其他 File/Edit 产品 action；Product Menu 不处理 `Alt+Space`。
- Product Menu 和 System Window Menu 由不同 owner、popup/state 和 focus-return 路径管理。Product Menu 恢复产品菜单按钮或原始内容焦点；System Window Menu 恢复系统菜单触发前的标题栏/窗口焦点，不恢复或改变 Project/Workspace focus truth。两者均不把焦点交给后台 tab。
- Qt modal/Exit dialog 打开时，Product Menu 与 private/equivalent System Window Menu 均被 modal boundary 阻断；`Alt+M`、`Alt+Space` 和标题栏非交互区域右键均不得打开任一菜单。caption controls 与 `startSystemMove()`/`startSystemResize()` 继续服从既有 modal 隔离；不得借 Minimize/Maximize/Restore/Close 绕过 modal 或 Exit continuation；modal 结束后焦点按既有 dialog/Exit restore contract 恢复。
- 未来 native System Window Menu adapter 即使使用 Windows 原生入口，也必须先执行同一 modal/fullscreen guards；不得以“原生行为”为由绕过 modal、fullscreen 或 Exit continuation。
- `Esc` 只关闭当前 Product Menu/System Window Menu 或可取消 modal，不能取消正在进行的 Workspace Exit，除非现有 dialog Contract 明确允许。
- Alt+F4、系统 close request 和自绘 Close 均经过 `closeEvent`；其中自绘 Close 先调用 `WorkspaceWindow.close()`。关闭按钮本身不是 `QApplication.quit()`。
- File/Exit 可继续直接调用既有 `request_exit()`。
- 标题栏按钮按稳定 Tab 顺序可达；焦点进入 dialog 时由 Qt modal 规则限制在 dialog，dialog 结束后沿现有 `_restore_exit_focus()` 或合法 fallback 恢复，不跳到后台 tab。
- High Contrast 下保留系统可见边框、文字和 focus indicator；QSS 不以固定颜色覆盖系统对比度语义。屏幕阅读器必须读出按钮名称、角色、enabled/disabled、当前 Maximize/Restore 状态和窗口标题/dirty 投影。
- 关闭 pending、Save failure、Exit Cancel 和 task wait 的文字必须仍由现有 status/dialog/lifecycle projection 提供；Chrome 不另建 notification truth。

### 7.4 High Contrast owner

Window Chrome 不创建第二 Theme owner 或第二 High Contrast owner。颜色继续来自唯一 `_QtSemanticThemeOwner` 的 QPalette/QSS token projection；Windows adapter 最多报告平台 capability/state，不拥有颜色、palette、QSS 或 High Contrast 判断。如果现有全局 QSS 在 Windows High Contrast 下无法保持可读，实施批必须停止并回流 theme owner/全局 QSS 问题，不得在 Chrome 内硬编码第二套颜色或建立局部 fallback。

## 8. 完整行为矩阵

### 8.1 窗口状态与鼠标事件

| 场景 | Chrome 行为 | 业务/生命周期不变量 | 验收 |
| --- | --- | --- | --- |
| normal | 显示完整 titlebar、四边四角 resize zone、move surface；受支持 Windows 投影 DWM `ROUND(2)`；系统阴影未证明 | 不改变 Workspace | 004D3 自动证据与正式 `movix` 人工 smoke 已通过 |
| restored | 与 normal 相同，保留 window-manager 还原几何并投影 DWM `ROUND(2)`；不保存第二份 restore geometry | 不恢复/重建 Project | capability probe 已确认 HWND 不变、restore rect 保持；正式 `movix` 已通过 |
| maximized | 显示 restore button；隐藏 resize cursor/zone；DWM `DONOTROUND(1)`；titlebar 不覆盖错误 client 区 | Windows 命令经 `ShowWindow(hwnd, 3)`，Qt `WindowStateChange` 投影结果；不推进 Workspace revision | capability probe、自动状态测试与 Windows smoke 已通过 |
| minimized | titlebar 不接收交互，任务栏/系统恢复窗口 | 不触发 Exit、不丢 projection | Windows smoke |
| fullscreen | 隐藏全部自绘 Chrome；DWM `DONOTROUND(1)`；Product Menu/System Window Menu 均不可打开；`Alt+M`、`Alt+Space` 和标题栏非交互区域右键不执行菜单动作；Esc 恢复路径共用同一最大化/还原请求边界，若 modal 存在则仍被阻断 | 不调用 Router，不发起 Exit，不关闭 Project | 自动 guard 已覆盖；当前没有正式产品入口，不伪造完整人工证据 |
| active | 完整对比度、focus ring 和按钮状态 | 当前工程/dirty 不变 | Windows + High Contrast |
| inactive | 降低非必要视觉强调但保留文字、dirty、focus/attention 线索 | 不暂停/切换 Workspace tab | Windows 两窗口 smoke |
| drag titlebar | 仅 explicit empty drag surface 调用 `startSystemMove()` | 不调用 Router，不改变 tab/current | Windows Edge Snap 人工 smoke 已通过 |
| double-click drag surface | normal/restored -> maximize；maximized -> restore；Windows 共用 `ShowWindow(hwnd, 3/9)` 边界 | 仅窗口 state 变化；adapter 不保存状态或 geometry | 自动与 Windows smoke 已通过 |
| double-click button/menu/title label/tab | 由控件自身消费，不 maximize | 不触发 move/resize | Qt event test |
| top/bottom/left/right resize | normal/restored 最外缘 `8 logical px` 优先于 child 交互身份并调 `startSystemResize` 对应单边 | 由 OS 应用 `1024×680` minimum size；控件内部仍执行原命令；不手写 geometry | 自动与正式 `movix` 人工证据已通过 |
| four corners resize | normal/restored 最外缘角点优先并调组合 edges | 不保留错误 zone 于 maximized/fullscreen；不旁路按钮点击 | 自动与正式 `movix` 人工证据已通过 |
| normal/restored corner failure | 不使用 `QWidget` mask、QSS clipping 或持续 geometry fallback；保留可用的 Qt move/resize/close | capability failure 不推进 Project/Workspace/revision | native spike + real Windows evidence |

### 8.2 控件、系统命令与生命周期

| 场景 | Chrome 行为 | 结果要求 |
| --- | --- | --- |
| Minimize button | 调用 `showMinimized()`；不经 Workspace Router | 状态投影为 minimized，任务继续，窗口未关闭 |
| Maximize button | Windows normal/restored 经私有边界发送 `ShowWindow(hwnd, 3)`；非 Windows/offscreen 调 `showMaximized()` | Qt `WindowStateChange` 投影状态，按钮 accessible name 更新为 Restore |
| Restore | Windows 经同一边界发送 `ShowWindow(hwnd, 9)`；非 Windows/offscreen 调 `showNormal()` | 由 Qt/window manager 恢复几何；adapter 不拥有 restore geometry；不是 Project/Workspace restore |
| Close button | 只调用 `WorkspaceWindow.close()`，由 `QCloseEvent`/`closeEvent` 进入统一路径 | 关闭请求经过 `event.ignore()` 和 `request_exit()`；不直接 quit/destroy/deleteLater |
| File/Exit | 现有 QAction -> `request_exit()` | 与 Close button 结果相同，但入口路径不同 |
| Alt+F4 / system close | QCloseEvent -> `event.ignore()` -> `request_exit()` | 与 File/Close 相同 |
| Product Menu button / `Alt+M` | 打开独立 Product Menu；只展示包括 `EXPORT_OPEN_PANEL` 在内的既有 File/Edit tree | 复用既有 `QAction`/Command projection；不含 caption commands；关闭恢复合法焦点 |
| Product Menu 文件 / 导出 | 触发现有 `EXPORT_OPEN_PANEL` QAction | 经当前 Router 打开当前前台工程的既有 Export Panel；不直接启动 Export、不建立新 owner 或第二 QAction |
| System Window Menu / `Alt+Space` | 打开独立 System Window Menu | Min/Max/Restore/Close actions 回到现有 window callbacks；不进入 Product Menu |
| titlebar non-interactive right-click | 打开同一 System Window Menu；不开始 drag | 不改变 Project/Workspace；不混入 File/Edit actions |
| Main global toolbar | 目标布局中不存在可见 root/global toolbar | New/Open/Save 只由 File menu/既有 shortcuts；Undo/Redo 只由 Edit menu/既有 shortcuts，未来局部 Timeline tool area 仍复用同一 action/history owner；不要求每个动作拥有每种入口表面 |
| Timeline local tool area | 未来可投影 Undo/Redo 等既有命令 | 不创建第二 `QAction`、Timeline history 或 revision owner |
| Esc，chrome menu 打开 | 关闭 chrome menu 并恢复焦点 | 不退出窗口，不调用 Router |
| Esc，fullscreen | 退出 fullscreen，恢复此前 normal/maximized 状态；若 modal/Exit dialog 存在则由 modal/既有 dialog Contract 阻断 | 不调用 Router、不发起 Exit、不关闭 Project |
| Esc，Exit dialog/modal 打开 | 遵守既有 dialog Contract | 不绕过 dirty/task/aggregate Exit |
| keyboard focus | Tab/Shift+Tab 经过菜单/窗口按钮并可返回内容 | 不夺取文本输入或后台 tab focus |
| native dialog/modal期间 | Product Menu、private/equivalent System Window Menu、`Alt+M`、`Alt+Space`、标题栏非交互区域右键、caption controls 和 move/resize 均受 Qt modal isolation 阻断；Chrome 不抢占 Esc；dialog 仍 native/Qt | 不自绘 dialog，不重复 close/Exit，不得用 Minimize/Maximize/Restore/Close 绕过 modal 或 Exit continuation |

目标布局没有 Main global toolbar。Product Menu 只复用包括 Export 在内的实际既有 File/Edit `QAction`；Save、Undo 等动作只在产品实际存在的菜单、快捷键、Panel 或局部入口之间保持同一 identity、state 和 result，不要求每个动作同时拥有所有表面。

上述 modal/fullscreen guards 与当前生产代码和测试已确认的阻断行为一致；001B 只同步 Architecture，不授权通过实现改写这些边界。

### 8.3 平台、尺寸与辅助技术

| 场景 | 预期行为 | 证据要求 |
| --- | --- | --- |
| Windows Snap edge/贴靠 | move 经 `startSystemMove()`；Win+Arrow 由 Windows 拥有，Movix 不注册或模拟系统快捷键 | 正式 `movix` 已通过 Win+Left/Right/Up/Down 与 Edge Snap 人工 smoke |
| Windows Snap Layout flyout | maximize-hover 与 Win+Arrow 是不同能力，不因后者通过而宣称完成 | 未覆盖 |
| Windows 11 DWM corner/shadow | normal/restored=`ROUND(2)`，maximized/fullscreen=`DONOTROUND(1)`；系统阴影仍为 Unproven | 004D3 自动/probe 与正式 `movix` 已证明 maximize/restore；fullscreen 无正式入口，不能扩大证据 |
| QWidget mask/QSS clipping | 永不使用；不得以裁切伪造圆角 | 静态扫描 + Windows Snap/shadow/resize/DPI/High Contrast evidence |
| 多显示器移动 | move 由 WM 管理；屏幕/DPI变化重新算 logical hit zones，标题/按钮不重叠 | 当前单显示器硬件未覆盖多显示器/混合 DPI |
| 100% DPI | 40 logical px建议值与 6–8 logical px resize zone 不裁切 | Windows screenshot |
| 150% DPI | 不使用缓存 physical px；按钮文字/focus ring稳定 | Windows screenshot + input |
| 200% DPI | title、dirty、按钮和 focus 可读；内容可按布局滚动 | Windows screenshot + input |
| 1024×680 | Chrome固定尺寸不挤压关键 Content；次要区域按 Foundation 折叠/滚动 | Windows screenshot + CKA smoke |
| High Contrast | 系统对比度和非颜色状态优先；按钮/文字/focus不消失 | Windows High Contrast screenshot |
| NVDA/Narrator | 读出窗口标题、产品菜单“菜单”、Min/Max/Restore/Close、disabled与状态变化，并保持 Product/System Menu owner 可理解 | NVDA详细 + Narrator基础 smoke |
| inactive + High Contrast | 仍能识别 active window、dirty、focus和关闭危险状态 | Windows screenshot + reader |

### 8.4 Exit 分支矩阵

| 场景 | Chrome/窗口动作 | Workspace 结果 |
| --- | --- | --- |
| clean Exit admission | 自绘 Close 先 `WorkspaceWindow.close()` 再经 `QCloseEvent`；File/Exit 可直接进入既有 Router | Workspace 提交 `CLOSED` 后才进入 terminal effect |
| dirty tab | 标题保留 dirty；Exit dialog 由现有 owner 显示 | Save/Discard/Cancel 逐标签；Cancel 保持窗口可见 |
| active task | 标题/status 保留 task projection；不隐藏等待状态 | Wait/Cancel Task/Return to Editing 按现有 Contract |
| Exit pending | Chrome 可见但不可重复创建第二 transaction；按钮重复请求只 focus/drive 现有 flow | 未 terminal 前窗口不关闭 |
| Exit Cancel | 恢复原 focus/active title projection | Workspace 保持 ACTIVE，工程和dirty不变 |
| Exit failure / Save failure | 保持窗口、标题、dirty和失败说明；不调用 `self.close()` | 失败标签保持打开，其他标签不错误关闭 |
| Exit success | effect exactly-once consumed 后由现有 `_complete_terminal_close_effect()` 请求 `self.close()` | 不闪回 Welcome；真实窗口关闭后 event loop 才退出 |
| duplicate/late close effect | controller/consumer 幂等，忽略重复 native signal | 不二次 close、不二次 release、不复活 tab |

## 9. CloseEvent 与 Exit 序列

必须保持以下精确顺序。自绘 Close 只能请求窗口关闭，不能直接调用 Router。
File/Exit 可以继续调用既有 `request_exit()`：

```text
自绘 Close -> WorkspaceWindow.close()
                    │
                    v
             QCloseEvent / closeEvent()
                    │
             event.ignore() -> request_exit()
                    │
File -> Exit QAction ─┼─> WorkspaceCommandRouter dispatch
Alt+F4 / system close -> QCloseEvent / closeEvent()
                                  │
                                  v
                 WorkspaceCommandRouter dispatch
                                  │
                 admission / dirty / active-task / aggregate dialog
                    │ Cancel/reject/failure      │ accepted
                    v                            v
              window remains visible       Workspace -> CLOSED
                                                   │
                                      terminal close effect exactly-once
                                                   │
                              _complete_terminal_close_effect waits idle
                                                   │
                                      existing terminal self.close()
                                                   │
                         QCloseEvent sees CLOSED + no active driver
                                                   │
                                             event.accept()
                                                   │
                             real window closes -> event loop returns
```

具体不变量：

1. 自绘 Close 的唯一动作是调用 `WorkspaceWindow.close()`；不得触发 Router、`QApplication.quit()`、`destroy()` 或 `deleteLater()`，也不直接清理 Workspace、Project、tab 或 runtime。
2. 自绘 Close 产生的 `QCloseEvent` 必须由 `closeEvent` 先 `event.ignore()` 再调用 `request_exit()`；Alt+F4 和系统 close request 也必须经过同一 `closeEvent` 路径。File/Exit 可以继续从 QAction 直接调用既有 `request_exit()`。
3. 只有现有 effect executor 消费 terminal close effect 后，且 exit/lifecycle driver idle，才允许一次 existing terminal `self.close()`；其产生的第二个 `closeEvent` 才进入 CLOSED branch 并 `event.accept()`。
4. `Workspace CLOSED`、terminal effect、global Export lease release、window real close 和 event-loop return 的 exactly-once/顺序不由 Window Chrome 重新实现。
5. Exit pending/cancel/failure 中，Chrome 可以投影 disabled/pending/错误状态，但不得自行把窗口隐藏、切 Welcome、关闭 tab 或改变 title truth。

## 10. DPI、窗口状态、对话框与系统行为

- 所有布局、按钮、hit zone、minimum size 使用 Qt logical coordinates；不得用 `devicePixelRatio` 手工把 logical px 乘成 geometry，也不得缓存跨 screen 的物理 hit zone。
- `screenChanged`、DPI/font metric、`windowStateChanged`、resize/show 后重新计算 titlebar geometry、button rect、corner/edge zones 和 accessibility state。
- fullscreen 进入时保存此前的 normal/maximized 状态并隐藏全部自绘 Chrome；fullscreen 中 Esc 只退出 fullscreen 并恢复该状态。Chrome 不抢占 native dialog 或 Exit dialog 的 Esc。
- normal/restored geometry 可以使用 Qt `saveGeometry`/`restoreGeometry` 级别的窗口设置，但不进入 Project JSON、Workspace observation、history、dirty 或 revision；保存位置/策略属于后续独立产品设置决定。
- maximized 时不把 client content 塞进系统不可见区域；若未来采用 Qt 6.9 `ExpandedClientAreaHint`，必须另开版本决策并使用 `safeAreaMargins`，本设计 v0.1 不依赖它。
- Windows HWND 在 `WinIdChange` 后由私有 style adapter 只补入 `WS_THICKFRAME`，保留 `WS_POPUP`、`WS_SYSMENU`、min/max box，不加入 `WS_CAPTION`；写入或 frame refresh 失败尝试回滚原 style，且没有 geometry fallback。
- Windows caption、drag surface 双击、System Window Menu 与 fullscreen 恢复共用私有 `_windows_window_state`：maximize/restore 只发送 `ShowWindow(hwnd, 3/9)`。该 adapter 不拥有第二份状态或 restore geometry；Qt `WindowStateChange` 继续投影 caption、resize zone 和 DWM preference。非 Windows/offscreen 保留 Qt `showMaximized()`/`showNormal()` 路径。
- DWM 当前投影是 normal/restored=`DWMWCP_ROUND (2)`、maximized/fullscreen=`DWMWCP_DONOTROUND (1)`。系统阴影仍为 Unproven，任何状态都不得用 `QWidget` mask、QSS clipping 或伪造阴影层替代 DWM。
- 当前不存在 `WM_NCHITTEST`、`nativeEvent`、`WS_CAPTION`、`SetWindowPlacement`、手写 geometry 或第三方依赖；minimum size 保持 `1024×680`。
- Linux compositor 的圆角、阴影和非客户区行为保持未覆盖；Qt offscreen、Xvfb 或单一 compositor 结果不得提升为 Linux 支持声明。
- native dialog 以 `WorkspaceWindow` 为 transient parent/owner（按现有代码路径），其 modal loop、焦点和 native chrome 不被主窗口 controller 接管。主窗口标题栏不能让 modal 背景继续可操作。
- 系统菜单中的 Min/Max/Restore/Close 必须与自绘按钮使用同一私有 callbacks；Windows adapter 不得绕过 lifecycle；Linux fallback QMenu 也必须同样回调。
- 关闭按钮的危险 hover/pressed 仅改变视觉反馈；真正的 dirty/task protection 仍由 Router/lifecycle 负责。

## 11. 自动测试、Windows smoke 与截图矩阵

本设计批不运行 pytest。实现批次至少补齐以下证据：

### 11.1 自动测试

| 测试族 | 必须证明 |
| --- | --- |
| owner/import | Chrome 组件是 `movix.ui.qt` 私有实现；无新增 `__all__`/公共 API、无 app/core/editing Qt import、无第二 Theme/High Contrast owner；brand slot、Product Menu 和 System Window Menu owner 分离 |
| projection | Movix、current project、dirty、active/inactive、normal/maximized/minimized/fullscreen 的投影来自 fresh callback；Project/Workspace 状态不被 widget 反推 |
| hit-test | 明确空白才 move；brand slot、Product Menu、caption controls、inputs、tabs、Timeline local tool area 不 move；Main global toolbar 不存在；normal/restored 最外缘 `8 logical px` 优先于 child 交互身份、角点优先，控件内部保持原行为；maximized/fullscreen/modal 无 resize zone |
| system calls | move/resize 只调用 `startSystemMove`/`startSystemResize`；不出现持续 `setGeometry`/鼠标跟随 fallback |
| controls | button click 分别调用 minimize/maximize/restore；Product Menu accessible name/tooltip 为“菜单”且只复用既有 QAction；System Window Menu 只由 Alt+Space/标题栏非交互右键进入；自绘 Close 只调用 `WorkspaceWindow.close()`；accessible name、tooltip、focus、role/state 存在；hover/pressed/focus/disabled/inactive 属性可检查 |
| close lifecycle | 自绘 Close -> `WorkspaceWindow.close()` -> `QCloseEvent/closeEvent` -> `event.ignore()` -> `request_exit()`；Alt+F4/system close 同一路径，File/Exit可直接调用既有 Router；`QApplication.quit` 不出现；CLOSED/effect/existing terminal `self.close()`/accept 顺序与 exactly-once 保持；Cancel/failure/pending 不隐藏、不关闭 |
| modal/fullscreen guards | Qt modal/Exit dialog 期间 Product Menu 与 private/equivalent System Window Menu、`Alt+M`、`Alt+Space`、标题栏非交互区域右键、caption controls 和 move/resize 全部被阻断；fullscreen 隐藏全部自绘 Chrome、两种菜单均不可打开且上述入口不执行菜单动作；modal 存在时 Esc 也被阻断；dialog关闭后 focus 恢复；Chrome 不创建第二 modal owner |
| DPI/size | logical geometry在 100/150/200%模拟比例、screenChanged和1024×680下稳定；文字不裁切；窗口 minimum size保持 |
| High Contrast owner | 颜色只来自唯一 Theme owner/QPalette/QSS token projection；adapter 不拥有颜色；全局 QSS 不可读时实施停止回流 |
| base Windows capability | `FramelessWindowHint`、system move/resize、独立 System Window Menu、四种 window state 和 close lifecycle 保持现有自动证据；正式 `movix` 已通过 Win+Arrow/Edge Snap、caption、双击、menu、resize、modal 与 Close smoke |
| native style/state | 验证只补 `WS_THICKFRAME`并保留既有 style bits、失败回滚；所有 Windows maximize/restore 入口统一发送 `ShowWindow(hwnd, 3/9)`，adapter 不拥有状态/geometry；非 Windows/offscreen 保留 Qt 路径 |
| DWM capability | 验证 normal/restored=`ROUND(2)`、maximized/fullscreen=`DONOTROUND(1)`，由 Qt `WindowStateChange` 驱动投影；系统阴影与 fullscreen 正式产品证据仍未完成 |
| prohibited surface | 扫描确认不存在 `WM_NCHITTEST`、`nativeEvent`、`WS_CAPTION`、`SetWindowPlacement`、手写 geometry、第三方依赖或系统快捷键模拟 |

### 11.2 Windows 人工 smoke

正式人工验收只使用真实产品 `movix` GUI script；`examples\\timeline_viewer.py` 不构成正式 Window Chrome 验收入口。004D3 当前物理人工 smoke 已通过：caption maximize/restore、drag surface 双击、System Window Menu、Win+Left/Right/Up/Down、Edge Snap、四边四角 resize、modal 隔离、产品菜单、Close，以及没有原生 frame/layout 异常。

该 smoke 没有覆盖并不得推导以下结论：

1. 系统阴影仍为 Unproven；Snap Layout maximize-hover 不因 Win+Arrow 通过而完成。
2. 当前设备为单显示器，未覆盖多显示器与混合 DPI。
3. fullscreen 没有当前正式产品入口，未伪造完整人工证据。
4. High Contrast、NVDA/Narrator 的完整 Product 场景与 `CKA-SC-011` 未完成。
5. Linux compositor、Chrome 视觉集成、主题矩阵、Desktop UI 与 Product 状态均未完成。

### 11.3 截图矩阵

后续视觉/主题/完整平台门仍应保留以下截图/记录；该矩阵不是 004D 当前行为门的完成声明，截图也不替代 lifecycle/读屏验收：

| 维度 | 用例 |
| --- | --- |
| logical viewport | 1024×680、1280×720、1920×1080、2560×1440 |
| DPI | 100%、150%、200%；至少一组跨显示器 DPI |
| state | normal/restored、maximized、inactive、Exit pending、Exit failure、High Contrast |
| content | Welcome、单工程 clean、单工程 dirty、多个 Project tabs、active task |
| interaction | default、hover、pressed、keyboard focus、disabled、close danger hover |
| accessibility | 高对比度、字体放大、NVDA/Narrator 读屏记录，含1024×680关键路径 |

## 12. 分批实施计划

每批有效工作时间不超过 2 小时；A/B/C 与 Windows Chrome D 当前已实现行为门均已关闭。本文仍不宣称正式支持完整 Windows/Linux，也不收口后续视觉、主题或 Product 验收。

### 12.1 001B 后续四批（历史拆分与当前状态）

001B 已由战略复审接受为设计。A 由 `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted` 完成；B capability spike 已完成并经战略复审接受；C 由 `IMPL-DESKTOP-WINDOW-CHROME-DWM-CORNER-003C = Accepted` 完成，并包含 `003B1`/`003C1` 两次 Accepted resize 修复。随后 `REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-STATE-SNAP-004D2 = Accepted` 作为 004D3 最终集成的一部分接受，`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-ZOOM-SNAP-004D3 = Accepted`；Windows Chrome D 当前已实现行为门已关闭。

| 批次 | 单一主要目标与非目标 | 前置/允许范围 | 聚焦验收与停止线 | 状态/提交边界 |
| --- | --- | --- | --- | --- |
| A. Logo/Product Menu/Main toolbar cutover | **已完成；`IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`。** 接入非交互文字 `Movix` brand slot、紧邻其右侧的 Product Menu，并移除可见 Qt window menu、传统 File/Edit menu bar 和 Main global toolbar。未改变 DWM、native adapter、CommandId/Router/QAction identity、shortcut、close lifecycle、Project/history/revision。 | 只允许 `movix.ui.qt` 私有 Chrome/product-shell composition、既有 QSS/resource 和定向 UI tests；正式 Logo 缺失时只用文字 `Movix`，不得生成临时 Logo。 | 结构顺序、Product Menu accessible name/tooltip、File/Edit tree、`EXPORT_OPEN_PANEL` identity、Router 打开既有 Export Panel、`movix-main-toolbar` 删除、System Window Menu 独立，以及 modal/fullscreen、`Alt+M`/`Alt+Space`/标题栏右键 guards、caption controls/move/resize 隔离和无 Min/Max/Restore/Close bypass 均已覆盖。 | 定向 `148 passed`；战略复跑六个相关 UI 文件 `182 passed`；全仓 `2122 passed, 1 skipped`。唯一 skip 为 Windows `WinError 1314` symlink 权限；用户已确认 Windows 人工测试通过。 |
| B. Windows DWM 圆角 capability spike | **已完成并经战略复审接受。** 在 Windows 11 build `26200` 证明 `DWMWA_WINDOW_CORNER_PREFERENCE = 33`、`DWMWCP_ROUND = 2`；normal/restored圆角、maximize直角、restore恢复圆角。系统阴影未证明。 | 仓库外真实 Windows harness 与真实 Movix HWND；未修改生产依赖或业务 owner。 | 精确能力只收口 DWM ROUND；不把圆角证据扩大为阴影、Snap Layout、fullscreen或平台完成。 | B gate 已关闭；历史 spike 不形成生产 owner。 |
| C. 获批后的 native adapter implementation | **已完成；`IMPL-DESKTOP-WINDOW-CHROME-DWM-CORNER-003C = Accepted`。** 私有 owner `movix.ui.qt._windows_dwm_corner` 只实现 DWM ROUND。`003B1` 与 `003C1` 两次 resize 修复均 Accepted。 | `win32` 且 build `>= 22000`；标准库 `ctypes`；`WinIdChange` 后 `DwmSetWindowAttribute(HWND, 33, &2, 4)`；同一 HWND exactly-once、新 HWND重应用、失败 no-op。 | 无 pywin32、公共 API、mask、region、QSS裁切、nativeEvent、geometry/style或close lifecycle变化；最外缘8 logical px优先，控件内部原行为不变。 | C/C1自动与正式`movix`人工证据已通过；C gate 已关闭。 |
| D. Windows 当前已实现行为门 | **已关闭；004D2/004D3 均 Accepted。** 004D2 style/state/Snap 修复作为 004D3 最终集成的一部分接受。非目标：宣称 Linux、完整 Windows 平台、Snap Layout、fullscreen 产品入口、主题/辅助技术或 Product 完成。 | private style/state/DWM adapter、Window Chrome 私有接线与相关 UI tests；不改 Product/Contract/API。Windows style 只补 `WS_THICKFRAME`；maximize/restore 统一 `ShowWindow(hwnd, 3/9)`；Qt 投影状态；DWM 按 `ROUND(2)`/`DONOTROUND(1)` 投影。 | 定向 `63 passed`、相关 UI `201 passed`、全仓 `2164 passed, 1 skipped`；唯一 skip 为 `WinError 1314`，PySide6/Qt 未跳过。capability probe 与正式 `movix` 物理 smoke 已通过；系统阴影、多显示器/混合 DPI、Snap Layout maximize-hover、fullscreen 正式入口、High Contrast、NVDA/Narrator、`CKA-SC-011` 和 Linux 保持限制。 |

上述 A-D 历史拆分的当前已实现行为门均已关闭。该结论只覆盖 Accepted Window Chrome Architecture 的当前实现，不把人工 smoke 替代契约或自动证据，也不把 native zoom、DWM 或 Snap 冒充 Product 完成。

| 批次 | 单一主要目标 | 前置/允许范围 | 聚焦验收 | 安全停止线 |
| --- | --- | --- | --- | --- |
| `IMPL-DESKTOP-WINDOW-CHROME-FRAME-001A` | **基础 frame 实现已完成并纳入本次收口**。`FramelessWindowHint`、自绘 titlebar 结构、caption buttons、window-state/fullscreen 与 Close/Exit 统一路径 | 只改 `movix.ui.qt` 私有 Chrome、唯一 `WorkspaceWindow` Qt composition、必要 QSS/资源和定向 UI tests；不得加入未经证明的 native adapter | normal/maximized/minimized/fullscreen、fullscreen Esc、按钮投影与 accessible state；自绘 Close 只经 `WorkspaceWindow.close()`/`closeEvent` 汇合既有 lifecycle | 需要改 Workspace/Router/close Contract、第二 QMainWindow、第三方/Win32 package、PySide6 6.9+、直接 quit/destroy/deleteLater 或 geometry fallback 即停止 |
| `IMPL-DESKTOP-WINDOW-CHROME-MOVE-RESIZE-001B` | **基础行为实现已完成并纳入本次收口**。explicit drag surface、`startSystemMove/startSystemResize`、四边四角 hit zones、双击 maximize/restore、DPI/screen变化与 cursor | 仍只改 `movix.ui.qt` 私有 Chrome、唯一 `WorkspaceWindow` Qt composition 和定向 UI tests；不得预先加入条件 native adapter | 自动证据覆盖空白标题区域拖动、四边四角 `6–8 logical px` resize、logical-pixel 重算与交互控件排除；edge Snap、Win+Arrow 和完整平台矩阵以正式入口/平台证据分层记录 | Qt system move/resize 不可用、必须持续 `setGeometry`、需要 native capture/private protocol 或改变 close/Workspace owner 即停止 |
| `TEST-DESKTOP-WINDOW-CHROME-WIN-001B` | **定向自动证据已完成：155 passed；全仓基线 1976 passed、0 skipped** | 只改 `tests/ui` 与必要私有测试 seam；本次不重跑 pytest | close exactly-once、pending/cancel/failure/success、focus/modal、fullscreen Esc、100/150/200%、1024×680、accessible state 已由当前证据覆盖 | 自动测试无法证明 close 顺序或引入 Qt native crash 时停止并回流，不通过删验收项赶工 |
| `VERIFY-DESKTOP-WINDOW-CHROME-WIN-001C` | **正式 `movix` 入口 Windows 基础人工测试已完成声明；基础行为通过当前证据收口** | 只记录正式入口证据；不使用 `examples\\timeline_viewer.py` 作为验收入口 | 基础窗口状态、move/resize、菜单、Close/Exit 与生命周期已纳入当前证据；混合 DPI、多显示器、High Contrast、NVDA/Narrator、Snap Layout/DWM 完整矩阵及 Linux 仍未覆盖 | 条件增强或未覆盖矩阵只记录为限制，不把 fallback 或缺失证据冒充完成 |
| `SPIKE-DESKTOP-WINDOW-CHROME-WIN-NATIVE-001A` | **历史计划项；其 DWM ROUND 子集已由 B capability spike 完成并接受。** Snap Layout、真实 native system menu、阴影与 `WM_NCHITTEST` 不因该结论完成 | 历史边界保留；当前生产实现事实以上述 004D2/004D3 状态为准 | 已证明属性33/值2与圆角状态；其余能力仍留给独立验证/决策 | 历史提示不再是当前下一门 |
| `IMPL-DESKTOP-WINDOW-CHROME-WIN-NATIVE-001B` | **历史计划项；其当时范围不覆盖后续 004D2/004D3。** | 当前生产 owner 已包括 `_windows_window_style`、`_windows_window_state`、`_windows_dwm_corner` 及 Window Chrome 私有接线 | 当前实现为 style 补强、native maximize/restore 命令与 DWM 投影；不包含 native menu、Snap Layout或`WM_NCHITTEST` | 历史提示不覆盖当前 Accepted 状态 |
| `IMPL/VERIFY-DESKTOP-LINUX-COMPAT-FUTURE` | Windows 阶段之后统一验证 Linux 兼容边界（未来平台门） | 仅 `movix.ui.qt` private Chrome/入口验证记录；不引入 X11/Wayland 私有依赖，不修改当前 Windows owner | Debian/WSL2/WSLg、X11/Wayland、发行版 move/resize/state/system-menu 矩阵、限制与证据等级；当前已登记的 `136 passed、2 failed、0 skipped` 仅为未来门的输入，两个失败是 Program Settings 跨字体布局，不是 Application Entry Linux 语义失败 | 需要私有 protocol、正式 Linux 支持/分发声明或改变 Core/app 边界时停止，回流平台决策 |

## 13. 停止线和残余风险

### 13.1 必须停止并回流

- 必须修改 `Workspace`、`WorkspaceCommandRouter`、`closeEvent` Contract、Exit state machine、terminal effect 或 global lease owner 才能实现。
- 必须创建第二 `QMainWindow`、第二 Workspace/Router/command bus/theme owner，或向 app/core/editing 传入 Qt/Win32 对象。
- 必须把最低 PySide6 提升到 6.9，或引入第三方 frameless/Win32 依赖。
- Qt system move/resize 不可用而唯一可行方案是持续 `setGeometry`、未定义 native capture 或平台私有 protocol。
- 无法证明 Workspace `CLOSED`、terminal effect、窗口真实关闭和 event-loop return 的 exactly-once 顺序。
- native adapter 异常会阻断自绘 Close、Alt+F4 或既有 Exit；或普通 native dialog 必须改成自绘。
- 真实 High Contrast/读屏/最小窗口下关键按钮、dirty、focus 或 Exit 状态不可达/不可读。

### 13.2 残余风险

1. Frameless Windows 自绘 maximize button 与 Windows 11 Snap Layout flyout 的兼容性不是 Qt 6.8 公共 API 保证，必须通过目标 Windows build 实测决定是否纳入正式验收。
2. Windows DWM ROUND 圆角与 maximize/restore 已通过当前设备证据；系统阴影、High Contrast、远程桌面和不同主题策略仍可能改变边框视觉，不能由 004D 当前行为门推导完成。
3. X11 WM 和 Wayland compositor 对 system move/resize、shadow、system menu 的支持不同；在没有正式平台矩阵前不能写“Linux 支持”。
4. 现有共享工作树是 dirty 集成态；实现批次必须重新核对当前 `product_shell.py`、theme owner 和 close tests，不能假定本文设计时的代码快照永远不变。

## 14. 未决事项（最多三项）

1. 系统阴影仍为 Unproven；Snap Layout maximize-hover 不因已通过的 Win+Arrow/Edge Snap 自动完成；fullscreen 没有当前正式产品入口，不能伪造完整人工证据。
2. 当前设备为单显示器，多显示器/混合 DPI 仍未覆盖；High Contrast、NVDA/Narrator 的完整 Product 场景与 `CKA-SC-011` 仍未完成。
3. Linux目标WM/compositor的正式支持矩阵仍未定义，X11/Wayland圆角、阴影与system-menu保持未覆盖；Chrome视觉集成、主题矩阵、Desktop UI和Product也未因本门关闭而完成。

## 15. 历史子任务提示词

本节保存设计阶段发布过的**历史子任务提示词**，只用于解释当时的门禁和范围，不代表当前阶段状态，也不得覆盖第1、12、14、16节的现行结论。提示中的“等待”“前置”“下一阶段”均是历史原文；当前 004D2/004D3 已 Accepted，Windows Chrome D 当前已实现行为门已关闭。

### `SPIKE-DESKTOP-WINDOW-CHROME-WIN-NATIVE-001A`

> 目标：只验证 Windows 11 Snap Layout maximize-hover flyout、真实 OS system menu、DWM 圆角/阴影和 `WM_NCHITTEST` 的可行性与最小 native contract。非目标：不修改生产代码、QSS、测试、依赖、索引状态或 `PROJECT_CONTEXT.md`，不实现 adapter，不改变基础 Qt Chrome 设计。
>
> 前置阅读：本文第 4、6.3、8、11、12、13、14 节；Qt 6.8 `QWindow` 官方文档；当前 Windows 目标 OS/build 信息。直接 Product 锚点仍为 `CMD-004`、`VIS-003`、`VIS-004`、`CKA-REQ-079`–`083`、`CKA-REQ-091`–`095`、`CKA-SC-010`。
>
> 边界：允许使用仓库外临时 harness；harness 不得成为生产入口、不得引入仓库依赖、不得修改共享工作树。分别记录基础 Qt 路径和条件 native 能力，不把 native spike 结果写成已实现能力；High Contrast 颜色仍归唯一 Theme owner。
>
> 交付：按 OS build 记录 Snap Layout、system menu、DWM、`WM_NCHITTEST` 的可行/不可行结论、截图/录像和最小批准建议。有效时间最多 2 小时；若需要修改 close/Workspace、第三方依赖或无法隔离 native 失败，立即停止并回流。

### `IMPL-DESKTOP-WINDOW-CHROME-FRAME-001A`

> 目标：在已接受的 `MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md` 边界内，为唯一 `WorkspaceWindow(QMainWindow)` 接入自绘 Window Chrome frame。范围固定为 `FramelessWindowHint`、titlebar 结构、Min/Max/Restore/Close、window-state/fullscreen 和 Close/Exit 统一路径。非目标：不修改 Workspace/Router/close Contract、app/core/editing、schema、公共 API、最低 PySide6、普通 dialog、move/resize 交互或引入第三方/Win32 package。
>
> 前置阅读：`docs/PROJECT_CONTEXT.md`、`docs/architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md`、本文、`docs/app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md`、`docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md`、当前 `application.py`、`product_shell.py`、close/Exit 测试。直接 Product 锚点：`NAV-001`、`NAV-002`、`DOC-005`、`DOC-012`、`CMD-004`、`VIS-003`、`VIS-004`、`CKA-REQ-015`、`CKA-REQ-079`–`083`、`CKA-REQ-091`–`095`、`CKA-SC-001`、`CKA-SC-010`、`PPC-REQ-006`。
>
> 不变量：`WorkspaceWindow` 是唯一 QMainWindow；Chrome 只拥有视觉和 window-state projection；自绘 Close 只调用 `WorkspaceWindow.close()`，经 `QCloseEvent`/`closeEvent` 的 `event.ignore()` 后进入既有 `request_exit()`；Alt+F4/system close 同一路径，File/Exit 可直接调用既有 Router；fullscreen 隐藏全部 Chrome，Esc 只恢复此前 normal/maximized；不得 `QApplication.quit()`、直接销毁或 `deleteLater()`；CLOSED、terminal effect、existing terminal `self.close()`、accept 和 event-loop return 顺序 exactly-once。
>
>
> 交付：私有 Qt Chrome、现有 composition 接线、必要 QSS/资源、定向自动测试。基础 frame 批必须完成 `FramelessWindowHint`、titlebar 结构、Min/Max/Restore/Close、normal/max/min/fullscreen、fullscreen Esc、accessible names/roles/focus/tooltip 与 Close/Exit 生命周期；不得加入 move/resize 批内容或未经 spike 批准的 native adapter。允许开始实现。单批有效工作时间最多 2 小时；遇到停止线立即停在可解释检查点并回流。

### `IMPL-DESKTOP-WINDOW-CHROME-MOVE-RESIZE-001B`

> 目标：在 FRAME-001A 候选完成后，为唯一 `WorkspaceWindow(QMainWindow)` 接入 explicit drag surface、`QWindow.startSystemMove()`、`QWindow.startSystemResize()`、固定 `6–8 logical px` 四边四角 hit zones、双击 maximize/restore、DPI/screen变化与 cursor 反馈。非目标：不修改 Workspace/Router/close Contract、app/core/editing、schema、公共 API、最低 PySide6、普通 dialog 或引入第三方/Win32 package/native adapter。
>
> 前置阅读：本文第 4、6、7、8、9、10、12、13 节、`docs/PROJECT_CONTEXT.md`、Foundation、Application Entry、Workspace lifecycle/command Contract、当前 `application.py`、`product_shell.py` 和 FRAME-001A 真实 diff/测试结果。直接 Product 锚点沿用 FRAME-001A，不新增或重编号 Product ID。
>
> 不变量：只有明确空白标题区域可拖动；菜单、按钮、输入控件、Project tabs 和其他交互控件不触发拖动；最大化时不保留错误 resize zone；`6–8 logical px` 命中区域按 logical pixels 在屏幕/DPI变化后重算；不使用持续 `setGeometry`；fullscreen 隐藏全部 Chrome，Esc 不进入 Router/Exit；Close/Exit exactly-once 语义不变。
>
> 交付：私有 Qt Chrome 的移动/缩放交互、edge Snap、Win+Arrow、双击、固定 `6–8 logical px` 四边四角、100/150/200% DPI、多显示器和 cursor 状态的定向自动测试。不得加入未经 spike 批准的 native adapter。允许开始实现。单批有效工作时间最多 2 小时；Qt system move/resize 不可用或必须引入 native/private protocol 时立即停止并回流。

### `TEST-DESKTOP-WINDOW-CHROME-WIN-001B`

> 目标：验证已接入的 Windows Window Chrome 不破坏 close 生命周期、window state、DPI、焦点和基础辅助功能。非目标：不新增视觉功能、不改变 Product/Contract、不开始 Linux 或 Snap Layout 结论。
>
> 前置阅读：本文第 8–11 节、`DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md` close 顺序、`WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md` Exit Contract、当前实现和已有 Qt tests。直接 Product 锚点：`DOC-005`、`DOC-012`、`CMD-004`、`VIS-003`、`VIS-004`、`CKA-SC-001`、`CKA-SC-010`、`PPC-REQ-006`。
>
> 不变量：所有 Close 入口同一 Router/lifecycle；pending/cancel/failure 窗口可见；terminal close effect exactly-once；Chrome 不复制 Project/dirty/task；测试不能把 offscreen 当真实 Windows 证据。
>
> 交付：pytest/Qt 定向测试、命令/owner/依赖扫描和测试结果。覆盖 normal/max/min/fullscreen、active/inactive、modal、Alt+Space/Alt+F4/Esc、100/150/200%、1024×680、accessible state；必须逐项证明 modal/fullscreen 下两种菜单不可打开、`Alt+M`/`Alt+Space`/标题栏右键无菜单动作、caption controls/move/resize 服从隔离且无 Min/Max/Restore/Close bypass。允许开始实现测试；最多 2 小时；若生命周期证据不足，安全停止并回流真实失败与建议拆分。

### `VERIFY-DESKTOP-WINDOW-CHROME-WIN-001C`

> 目标：在真实 Windows 产品窗口中验证 Snap/贴靠、system menu、DPI、多显示器、High Contrast、NVDA/Narrator 和 Close/Exit 行为。非目标：不修改生产代码、不把未证明能力写成支持、不开始 Linux。
>
> 前置阅读：本文第 6.3、8、11、13 节及 `COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md` 的 `CKA-REQ-091`–`095`、`CKA-SC-001`、`CKA-SC-010`、`CKA-SC-011`。必须使用当前真实 `WorkspaceWindow`/application 入口，不创建临时第二窗口 harness。
>
> 不变量：Snap Layout flyout、DWM shadow/corner、system menu 要区分 Qt 官方保证、Windows 实测和未覆盖；modal/fullscreen 下 Product/System Window Menu、`Alt+M`/`Alt+Space`/标题栏右键以及 caption controls/move/resize 必须保持阻断；Close 的 dirty/task/aggregate Exit 与成功/失败/cancel 完全不变；记录 OS build、DPI、显示器、主题、字体、键盘/IME、读屏版本。
>
> 交付：截图/录像/MANIFEST、逐场景结果、已知限制和最多 3 项未决问题。允许只做验证；最多 2 小时；缺少真实 Windows 环境时回流风险，不用 offscreen 结果替代。

### `IMPL-DESKTOP-WINDOW-CHROME-WIN-NATIVE-001B`

> 目标：仅在 `SPIKE-DESKTOP-WINDOW-CHROME-WIN-NATIVE-001A` 完成且战略复审批准后，实现批准范围内的最小 `movix.ui.qt` private Windows adapter。非目标：不扩大 spike 批准范围、不引入第三方/pywin32 依赖、不创建第二 Theme/High Contrast owner、不改变 Workspace/Router/close Contract。
>
> 前置阅读：本文第 6.3、7.4、9、11、12、13、14 节、spike 的真实记录和现有 `product_shell.py`/close tests。基础 Qt Chrome 必须已经独立完成并可工作；adapter 失败必须不影响 `WorkspaceWindow.close()`、`closeEvent`、既有 `request_exit()` 或 existing terminal `self.close()`。
>
> 交付：只实现战略批准的 native menu、Snap Layout、DWM 或 `WM_NCHITTEST` 子集及定向测试；native System Window Menu adapter 必须保留 modal/fullscreen guards，不得以原生入口绕过菜单、caption、move/resize 或 Exit continuation 隔离；平台 capability/state 只报告，不拥有颜色。High Contrast 下若全局 QSS 不可读，停止回流，不添加 Chrome 颜色 fallback。最多 2 小时；超出批准边界或破坏基础路径时安全停止。

### `IMPL/VERIFY-DESKTOP-WINDOW-CHROME-LINUX`

> 目标：仅在 Windows 方案接受后，验证 Frameless + Qt system move/resize 在目标 Linux X11/Wayland 环境的能力边界。非目标：不宣称正式 Linux 支持、不引入 X11/Wayland 私有依赖、不修改 app/core/editing/Contract。
>
> 前置阅读：本文第 6.4、8、10、13 节、Qt 6.8 `QWindow` 官方文档、`MOVIX_V2_PORTABILITY_STRATEGY.md` 和当前 application/product shell。直接 Product 锚点只作为共同语义追踪，不扩大 `REL-002` 正式 OS 矩阵。
>
> 不变量：不调用 setPosition 伪造 Wayland 移动，不手写 geometry，不改变 close exactly-once；X11/Wayland 证据按 compositor/WM 分开记录；Chrome 仍是 `movix.ui.qt` 私有 owner。
>
> 交付：每个环境的 move/resize/state/system-menu 限制、自动测试/真实截图和支持声明建议。允许实现/验证但仅限私有 Qt boundary；最多 2 小时；需要私有 protocol 或正式支持承诺时立即停止回流。

## 16. 本次 authority 收口

`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted` 后，Window Chrome 的长期边界如下：

- Spectrum 2/Movix 只拥有 surface、text、brand、hover、pressed、focus、disabled、active/inactive 的视觉投影。
- Fluent/Windows 只拥有 drag/resize、caption controls、system menu、window state 和平台 capability 行为；Qt 负责调用实际 API。
- Product/Workspace 继续拥有 close、dirty、active task、Exit continuation 和 terminal close。
- 基础 MOVE/RESIZE、两次外缘resize修复以及 004D2/004D3 的 Windows style/state/DWM 最终集成均已实现并 Accepted；Windows Chrome D 当前已实现行为门已关闭。Light、High Contrast、typed token schema、Chrome visual migration、其他条件native增强和Windows/Linux正式平台完整验收仍未完成。
- 002A 已实现并验证布局补充：左侧文字 `[Movix][菜单]`，中部 `[工程标题/明确拖动区域]`，右侧 `[最小化][最大化/还原][关闭]`；品牌槽位非交互，Menu icon 的 accessible name/tooltip 为“菜单”，无可见左上角 Window Menu、传统 File/Edit menu bar 或 Main global toolbar。Product Menu 与 System Window Menu 的 owner、Alt+M/Alt+Space、焦点恢复和 modal 阻断彼此独立；Export QAction identity 保持不变。
- Windows HWND 只补 `WS_THICKFRAME`；caption、双击、System Window Menu 与 fullscreen 恢复共用 `ShowWindow(hwnd, 3/9)` 边界；Qt `WindowStateChange` 继续拥有可见状态投影；DWM 为 normal/restored `ROUND(2)`、maximized/fullscreen `DONOTROUND(1)`。native adapter 不拥有第二份状态或 restore geometry。
- 正式 `movix` 已通过 Win+Arrow/Edge Snap 与当前物理人工 smoke，但系统阴影、Snap Layout maximize-hover、fullscreen正式产品入口、多显示器/混合DPI、High Contrast、NVDA/Narrator、`CKA-SC-011` 与 Linux compositor保持未覆盖或未完成。

既定顺序中的 A/B/C 与 Windows Chrome D 当前已实现行为门均已关闭；这不是 Application Entry 自身的独立最终 D 状态，也不是 Desktop UI、Product 或完整平台状态。本文仍不提交 Git。

001A 的基础 Window Chrome 设计和 `REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted` 仍然有效；`CLOSEOUT-DESKTOP-WINDOW-CHROME-001D`、002A、B/C、`003B1`/`003C1`解释此前基础、Compact Menu、DWM ROUND与外缘resize历史，004D2/004D3 是当前 Windows style/state/Snap 最终集成 owner。该状态不代表系统阴影、Chrome视觉集成、主题矩阵、Desktop UI、Product或Windows/Linux完整平台验收完成。
