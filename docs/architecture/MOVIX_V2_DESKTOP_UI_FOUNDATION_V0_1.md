# Movix v2 Desktop UI Foundation v0.1

## 1. 文档状态与设计门

- Foundation 既有设计状态：Accepted
- 本次标题栏布局返修设计状态：**Accepted**；战略审核：`REPAIR-DESIGN-DESKTOP-CHROME-COMPACT-MENU-LAYOUT-001B = Accepted`
- `IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`：`[Movix][菜单]` 已接入共享 Window Chrome，Product/System Menu 已分离，Export QAction identity 保持，QMenuBar 与 Main global toolbar 已移除；`Alt+M`、`Alt+Space`、标题栏非交互区域右键、modal/fullscreen guards 与 focus restoration 测试已覆盖。定向 `148 passed`、战略复跑六个相关 UI 文件 `182 passed`、全仓 `2122 passed, 1 skipped`，PySide6/Qt `6.11.1`，唯一 skip 为 Windows `WinError 1314` symlink 权限，用户已确认 Windows 人工测试通过。
- 审核：`REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B = Accepted`
- 上述 Foundation `001B` 是既有 Foundation 设计门；Compact Menu/layout repair 使用独立任务标识，设计已 Accepted，002A 实现已 Accepted。
- Spectrum/Fluent视觉与Window Chrome authority收口：`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`
- 长期 authority 规则见 [`ADR-0005`](../adr/0005-spectrum-visual-and-fluent-window-behavior-authority.md)。
- Theme Foundation 实现及返修审核：`REVIEW-REPAIR-IMPL-DESKTOP-QT-THEME-FOUNDATION-001A = Accepted`
- 关闭重入修复状态：**Accepted**；`REPAIR-DESKTOP-WINDOW-CLOSE-REENTRANCY-001E = Accepted`。最新证据为定向 `109 passed`、全仓 `2119 passed, 1 skipped`、PySide6/Qt `6.11.1`；唯一 skip 是 Windows `WinError 1314` symlink 权限，用户已通过 Windows 正式产品入口人工测试。
- 本文是已接受的 Desktop UI Foundation设计基础；002A、B/C、两次resize修复及 004D2/004D3 已 Accepted，Windows Chrome D 当前已实现行为门已关闭。`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 已同步关闭 Application Entry/Welcome 的 Windows A-D 实现门；这不代表任何Product场景、完整 Desktop UI 或完整平台完成，也不替代Product、Contract、代码或测试真实来源。
- Local Diagnostics 实现边界复审：`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted`；接受 C1 Frontier 1/2 与 C2 Frontier 3，C1/C2 的 `DECIDED` 文字保留为历史记录。`REVIEW-IMPL-WINDOWS-DEBUG-GUI-LAUNCHER-001D7R = Accepted` 已接受固定两跳 Debug launcher，`REVIEW-IMPL-LOCAL-DIAGNOSTICS-FOUNDATION-001E1 = Accepted` 已接受 lifecycle/fatal-only Diagnostics runtime、file/terminal sink 和唯一 Qt fatal bridge；当前受限 Diagnostics view、Copy Summary、Open Log Folder 已由 `REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 = Accepted` 收口，完整 Product 与 PySide6 版本矩阵仍未完成。
- 本文只固定第一代 Desktop UI 的长期设计边界、owner、资源边界、布局规则、状态词汇、视觉评审方式和后续批次停止线。
- 本文不修改Product、Contract、schema、公共API、README或ADR；Theme Foundation、002A与Window Chrome A-D当前状态及证据记录在本文，Application Entry/Welcome Windows D 已按其 app Contract 收口；Recent、视觉/主题和完整平台验证仍按各自门推进。完整无障碍、完整 `CKA-SC-001`、Linux和正式OS矩阵不因本次 Windows 证据完成而关闭。

本次状态收口记录已经完成的 Theme/QSS Foundation 实现及返修，并不把整个 Desktop UI、Window Chrome、Welcome 或 Product 场景写成完成。直接相关 Product 锚点为 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 的 `NAV-001`、`NAV-002`、`VIS-003`、`VIS-004`，以及 [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) 的 `CKA-REQ-040`、`CKA-REQ-075`、`CKA-REQ-079`、`CKA-SC-010`。004D 当前状态收口的直接 Product 锚点只取该 Commands 文档的 `CKA-REQ-008` 与 `CKA-REQ-045`。native zoom、DWM、Windows Snap、精确 Logo 位置、圆角和主工具栏取舍没有独立 PRD 编号，属于 Accepted Window Chrome Architecture 决定，不伪装成 PRD 或 Product 完成。Windows 是当前 Desktop 主验收平台；Linux 兼容属于未来统一平台门，本文不宣称 Linux 支持、跨平台完成或完整 Product 状态。

Foundation 设计长期 Product 锚点：

- [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`NAV-001` 至 `NAV-006`
- [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：`WP-SC-001`、`WP-SC-002`
- [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)：`CKA-REQ-012`、`CKA-REQ-015` 及键盘/焦点要求
- [`PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md`](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)：`PPC-REQ-006`、`PPC-REQ-033`

本文只引用这些 ID，不复制 Product 需求矩阵。Product 场景仍以 Product 文档、Contract、代码和测试为真实来源；本文不宣称任何 `NAV`、`WP`、`CKA` 或 `PPC` 场景完成。

## 2. 目标与固定决定

### 2.1 目标

第一代 UI 应支持专业 NLE 的反复编辑工作：用户能在一个主窗口中识别当前工程、切换多个独立标签、定位 Media、Source/Program Monitor、Timeline、Inspector、任务状态和 Export 入口，并在鼠标断开时通过键盘完成同一条主要路径。

### 2.2 固定决定

1. 使用标准 Qt Widgets 构建原生桌面结构。
2. `SUPERSEDE` 本文原先的全局“No QML”规则，仅在受限的 Timeline 专用渲染叶子范围内替换为 Qt Quick；Workspace 壳、普通控件、Monitor、Inspector、Export、Diagnostics 及其他桌面 UI 仍使用 Qt Widgets。该例外受 [Timeline Rendering Architecture](MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 与 [ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md) 约束，不构成当前正式 Timeline 产品路径或公共 QML 边界。
3. Spectrum 2 是唯一可见 UI 方向；当前运行时只采用已发布 Spectrum 规范和 Movix approved token。
4. QSS 是独立、可打包的资源，由唯一 application-level theme owner 加载。
5. 禁止页面级内联 `setStyleSheet` 和重复颜色常量。
6. 保留并演进现有私有 `_QtSemanticThemeOwner`，不得创建第二个 theme owner。
7. Core、Project、Workspace、editing history 不保存 Qt 对象、主题或 UI 状态。
8. 默认是黑曜石 Dark；未来 Light 是同一 Theme owner 的批准投影，Windows High Contrast 跟随系统 palette/roles；当前不提供用户主题选择或持久化。
9. Fluent/Windows 只拥有 Window Chrome 行为；不拥有普通组件视觉、色值、Theme、Product command 或 close lifecycle。
10. 不使用 Figma 作为设计、Product、Contract 或运行时视觉真相。
11. 布局参考专业 NLE 任务流，但不复制竞品的品牌、菜单语义或插件模型。
12. Welcome 与 Editor 共用固定标题栏：`[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`。目标 root 不显示 Qt 默认窗口图标、可见左上角 Window Menu、传统 File/Edit menu bar 或 Main global toolbar；Product Menu 和 System Window Menu 是独立入口。
13. New/Open/Save 由文件菜单与既有快捷键保留；Undo/Redo 由编辑菜单与快捷键保留。未来 Timeline 局部工具区可投影统一 Project history 命令，但不得创建第二 `QAction` 或 Timeline 自有 history。
14. Welcome D0 的 Recent 内容范围以 Compact Menu 001A/001B 文档为准；002A 已同步并实现标题栏布局，不改变 Recent/Welcome lifecycle。

### 2.3 Accepted Welcome 内容范围替代

`MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md` 的 001A 已由
`REVIEW-DESIGN-DESKTOP-WELCOME-RECENT-COMPACT-MENU-001A = Accepted` 接受；`REPAIR-DESIGN-DESKTOP-CHROME-COMPACT-MENU-LAYOUT-001B` 为 **Accepted**，`IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted` 已完成代码 cutover。
001A 正式替代本文历史范围中“仅 New/Open、无 Recent”的 Welcome 内容范围：后续门完成后，零标签 Welcome 采用上方创建/打开、下方真实 Recent Projects 紧凑列表。002A 统一并实现 shared titlebar 布局，但不改变 Recent/Welcome lifecycle。

替代仅限 Welcome 内容和本次 Accepted 设计明确的 shared titlebar layout；本文继续拥有 Qt Widgets、唯一 Theme owner、`tokens.json`/QSS template、Workspace composition、布局与依赖边界。001A 与 001B 的接受只收口设计并保留后续分批边界，不代表代码、Product 场景、Windows/Linux验收或整个桌面 UI 完成。Contract gate、Recent store/cutover/post-commit和 Welcome Home 仍必须按各自文档顺序推进；Window Chrome D 与 Application Entry/Welcome Windows D 当前实现门已关闭，完整平台、视觉/主题和Product门不受此结论替代。

### 2.4 Spectrum/Fluent authority 收口

| Authority | 拥有 | 不拥有 |
| --- | --- | --- |
| Spectrum 2 | 所有可见普通组件的视觉语言、层级、状态、排版、间距和形状方向 | Window Chrome 行为、Product 状态、Project 或业务命令 |
| 已发布 Spectrum | 当前可实施的 global/alias/component token 方法、desktop scale 和已发布组件规范 | Spectrum 2 尚未稳定的具体运行时数值 |
| Fluent/Windows | Window Chrome 的 drag/resize、caption controls、system menu、window state 和平台 capability 行为 | 普通组件视觉、颜色、Theme owner、Product command 或 close lifecycle |
| Qt | `QWindow` move/resize、`QPalette`、QSS、Widgets 和 accessibility adapter | Product/Contract 语义和 Project truth |
| Product/Contract | enabled、disabled reason、dirty、task、warning/error、键盘和辅助技术语义 | 视觉 token 和品牌色 |
| Movix | 黑曜石 neutral、蓝紫粉 Welcome gradient、Timeline/Monitor/Inspector domain token | 第二套全局颜色或第二 Theme owner |

Spectrum 2 的 direction-only/reference-only 内容只作为文档方向，不得进入当前运行时 manifest。当前代码中的 color-only Theme Foundation 仍是已实现事实；typed token schema、Light projection、High Contrast projection 和 Spectrum component migration 都是后续实现，不在本文中宣称完成。

## 3. 长期 owner 与依赖边界

### 3.1 Composition 层级

```text
movix.ui.qt.application:main(argv)
├── application-global `movix.app` Local Diagnostics lifecycle/fatal runtime（B2 与 C1/C2 设计、001E1 foundation、001F7 当前受限产品面均已 `Accepted`；完整 Product 未完成）
│   ├── single redaction boundary
│   ├── file/terminal sink registration（001E1 已实现）
│   ├── Qt fatal bridge input boundary（001E1 已实现；不拥有 Qt exception truth）
│   └── view projection handoff（001F7 当前受限 View/Details/Copy/Open Folder 已接入；完整 Product view 未完成）
└── QApplication
    ├── 唯一 _QtSemanticThemeOwner
    └── 唯一 WorkspaceWindow(QMainWindow)
        ├── shared Window Chrome
        │   ├── [Movix Logo][菜单] [工程标题/明确拖动区域]
        │   └── [最小化][最大化/还原][关闭]
        ├── Product Menu（既有 File/Edit QAction tree，包括 Export）
        ├── independent System Window Menu（Alt+Space/right-click）
        ├── project tabs / status host
        ├── Welcome page（零标签）
        └── Workspace tab host
            └── 每标签 Editor Composition
                ├── Media
                ├── Source Monitor
                ├── Program Monitor
                ├── Timeline
                ├── Inspector
                └── Export / status projections
```

`Workspace`、每标签 `ProjectSession`、Preview/Export runtime、history、Project revision 和命令语义继续由 `movix.app` 及其 [Workspace lifecycle / command Contract](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 拥有。长期 composition 继续服从已接受的 [Workspace composition architecture](MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)。`WorkspaceWindow`、QWidget、QAction、QGraphicsItem 和 ViewModel 只投影状态或产生 intent，不成为业务真相。

### 3.2 依赖方向

```text
movix.core      不依赖 ui、qt、app、editing、export 或 theme
movix.editing   只依赖 core 和标准库
movix.app       可依赖 core、editing、program、纯 ui/viewmodel 与允许的媒体公共边界
movix.ui        纯 Python，不依赖 PySide6
movix.ui.qt     依赖 app 公开协调面、纯 ui/viewmodel、PySide6 与明确平台 adapter
composition     在 application / Qt leaf 组装，不反向污染 core 或 Project
```

Theme 只存在于 `movix.ui.qt` application boundary。`movix.app` 不依赖 PySide6，Theme 不进入 Project JSON、editing history、Workspace revision 或任务 identity。

### 3.3 Local Diagnostics boundary

`movix.app` 的 application-global Local Diagnostics runtime、redaction 和 sink lifecycle 由 [`Local Diagnostics Runtime v0.1`](../app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) 拥有，前序设计状态为 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-FOUNDATION-001B2 = Accepted`；实现前边界收口 `DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C1 = DECIDED` 与 Frontier 3 返修 `REPAIR-DESIGN-LOCAL-DIAGNOSTICS-UNCAUGHT-BOUNDARY-001C2 = DECIDED` 保留形成决定时的历史状态，并由 `REVIEW-DESIGN-LOCAL-DIAGNOSTICS-IMPLEMENTATION-BOUNDARIES-001C3 = Accepted` 正式接受。直接 Product 锚点为 `RDI-REQ-036`–`056`、`067`–`079` 与 `RDI-SC-016`–`024`、`037`–`042`。它只消费既有 Core/Media/Project Storage/Preview/Export/Workspace owner 的 typed result、稳定 category 和 exact origin；不改变错误 owner，不保存 Project/history/dirty/Recovery，也不依赖 PySide6/PyAV。

Diagnostics runtime 建立后，唯一 Qt composition 在首个窗口 `show()` 前安装一次 composition-owned fatal uncaught-exception bridge，并将纯值 projection 交给 Local Diagnostics view。`001C1` 已决定 bootstrap 通过一次性 private handoff 显式传递 Debug profile 和 opaque TerminalCapability；Windows `movix.app` provider 只从 `FOLDERID_LocalAppData` 推导固定 `Movix\\Logs`，file sink 与 Open Log Folder 共享同一实际 `Path`，解析/创建/写 probe 失败进入 logging degraded 且不 fallback。`Copy Diagnostic Summary` 由 Qt view 在写入 `QClipboard` 前展示数据类别、工程/任务归属和路径深度，确认后才写入；写入前取消不写剪贴板或产生其他 runtime、文件、终端、网络或 Project side effect。`sys.excepthook` 是同一 bridge 的 Python/PySide 未捕获输入适配器，不属于 bootstrap、不创建 `AppError`；`threading.excepthook`（如使用）和 `QApplication.notify` 只能进入同一 bridge，后者只作补充入口。bridge 只接收未知未捕获异常，统一 redaction 后一次有界投递并唯一强退；递归、redaction 或 sink 失败立即安全强退，不输出 raw、不 fallback、不继续 event loop，不调用 Workspace Close/Exit。正常 event loop 结束时 exactly-once 移除 bridge 并恢复先前 hooks。Qt 不能用 Widget 文本、QGraphicsItem、dialog 或日志文件反推错误真相，也不能为每个 callback 建立 `except Exception` 包装。当前 `6.11.1` probe 已确认 QTimer 默认 callback、direct signal、queued signal 均到达同一 `sys.excepthook` 输入；`notify` 只覆盖部分 event/timer-event 路径。完整 `PySide6>=6.8,<7.0` minor 矩阵是独立 `DEFERRED` 产品完成/发布前验证门，不阻塞当前 foundation/consumer-ready 设计；未验证版本不得宣称支持。`movix.application_entry` 的 terminal connection 和运行中 fail-fast 仍属于 A6/A8 的 process effect，Local Diagnostics runtime 只注册 terminal sink，不附着、重附着或创建终端。

## 4. Workspace 信息架构与布局

### 4.1 主窗口线框

1920-class logical viewport：

```text
+-----------------------------------------------------------------------+
| [Movix Logo][菜单] | [工程标题 / 明确拖动区域] | [最小化][最大化/还原][关闭] |
+-----------------------------------------------------------------------+
| Project tabs: [A*] [B] [C]                                  overflow  |
+-----------------------------------------------------------------------+
| Media       | Source Monitor       | Program Monitor | Secondary Dock |
| 260-300 px  | transport / range   | canvas / transport | Inspector     |
|             |                     |                  | or Export tab |
+-------------+---------------------+------------------+----------------+
| Timeline: central lower work surface, default 45%-55% height          |
+-----------------------------------------------------------------------+
| Status / warning / pending summary                                      |
+-----------------------------------------------------------------------+
```

1280-class logical viewport：

```text
+-----------------------------------------------------------------------+
| [Movix Logo][菜单] | [工程标题 / 明确拖动区域] | [_][□][X]              |
+-----------------------------------------------------------------------+
| Project tabs: [A*] [B] [C]                                  overflow  |
+-----------------------------------------------------------------------+
| Media 220 px | Source Monitor / Program Monitor switch view | Dock    |
|              | one monitor visible at a time                | collapsed |
+--------------+-----------------------------------------------+----------+
| Timeline: primary work surface, never displaced by Inspector/Export   |
+-----------------------------------------------------------------------+
| Status / warning / pending summary                                      |
+-----------------------------------------------------------------------+
```

推荐的中央 Qt 结构是一个纵向 `QSplitter`：上方工作区与下方 Timeline。1920-class 上方再用横向 `QSplitter` 分为 Media、Source Monitor、Program Monitor 和唯一的 Secondary Tool Dock。Inspector 与 Export 共享该右侧 dock，通过 tab/工具域切换，第一代不同时展开。1280-class 的 Source/Program 使用切换视图，右侧 dock 默认折叠并由命令打开。Inspector 不得作为横跨 Monitor 与 Timeline 的整行。Export 隐藏/重开只改变 dock 投影，保持同一任务和 owner。

标题栏不占用一个 Main global toolbar 行。Product Menu 是标题栏左侧 Logo 右侧的唯一产品菜单入口；它复用包括 `EXPORT_OPEN_PANEL` 在内的既有 File/Edit `QAction`，其中 Export 只经当前 Router 打开当前前台工程的既有 Export Panel，不直接启动 Export、不建立新 owner 或第二 QAction。Save、Undo 等动作只在产品实际存在的菜单、快捷键、Panel 或局部入口之间保持同一 identity、state 和 result，不要求每个动作同时拥有所有入口表面。System Window Menu 只由 `Alt+Space` 或标题栏非交互区域右键触发。002A 已移除可见 Qt window menu、传统 File/Edit menu bar 和 Main global toolbar；Welcome 与 Editor 复用同一 shared Window Chrome。

品牌槽位是非交互 Movix brand slot；正式 Logo 资产未提供前只显示文字 `Movix`，不制作临时 Logo，不显示 Qt 默认窗口图标。Menu icon 紧邻 brand slot 右侧，accessible name 和 tooltip 均为“菜单”。

### 4.2 区域职责

| 区域 | 主要职责 | 长期 owner | 视觉边界 |
| --- | --- | --- | --- |
| Shared Window Chrome/titlebar | brand slot、Product Menu、工程标题/dirty、明确 drag surface、caption controls、window state projection | `movix.ui.qt` private Window Chrome；业务状态由 Workspace/Router 提供 | Spectrum 2 + Movix approved token；不显示 Qt 默认图标；不创建第二 Theme/Window owner |
| Product Menu | 包括 `EXPORT_OPEN_PANEL` 在内的既有 `文件` / `编辑` action tree、菜单键盘导航和 command projection | `WorkspaceWindow` composition + 现有 `QAction`/Command registry | Menu icon 紧邻 Logo；accessible name/tooltip 为“菜单”；不含 caption Min/Max/Restore/Close |
| System Window Menu | `Alt+Space`、标题栏非交互区域右键和 Min/Max/Restore/Close | private Window Chrome controller + Qt/Windows behavior boundary | 独立于 Product Menu；不包含 File/Edit/New/Open/Save/Undo/Redo，不改变 Project |
| Main global toolbar | 002A 已从 root composition 移除 | 无目标 owner；未来局部工具区由所属领域负责 | 不显示 root/global New/Open/Save/Undo/Redo；不得因通用 Toolbar 组件存在而恢复 |
| Project tabs | 识别、切换、排序当前工程标签 | Workspace | 当前标签、dirty、任务摘要清晰；不显示另一标签结果 |
| Media | 素材搜索、列表、导入入口和媒体状态 | per-tab Project/runtime | 列表密度优先，不做营销卡片 |
| Source Monitor | Source 观察、range 和 source transport | per-tab Preview/media runtime | 与 Program 明确区分，焦点和目标可识别 |
| Program Monitor | 当前 Project 节目观察、Canvas 和 program transport | per-tab Preview runtime | black/fit/center 等节目语义由 Preview Contract 拥有 |
| Timeline | 轨道、标尺、playhead、selection、编辑 intent | Core/editor ViewModel + Qt View | QGraphicsItem 只画 View，不拥有 Project |
| Inspector / Export dock | 当前 selection、Program Settings、属性，或 Export 参数/进度/恢复 | 当前标签 session/runtime + Workspace global lease | Inspector 与 Export 共享唯一右侧 Secondary Tool Dock，通过 tab/工具域切换；不同时展开 |
| Status | dirty、pending、warning、error、后台任务摘要 | Workspace + per-tab runtime projection | 不抢焦点，不把后台结果冒充当前结果 |
| Export | Export 参数、进度、Cancel、Retry、结果和 Open Output | per-tab Export + Workspace global lease | 任务标记 origin tab，遵守单 active Export 边界 |

### 4.3 QSplitter 与响应规则

布局结构和稳定尺寸由 Qt layout/code 拥有，QSS 不改变 splitter topology。所有尺寸使用 logical pixels、Qt layout stretch、minimum/maximum 和 style metrics，不使用物理像素假设。

| 视口 | 规则 |
| --- | --- |
| 1280x720，100% DPI | shared titlebar/project tabs 合计保持紧凑；不保留 Main global toolbar；Media lane 可收缩到约 220 logical px；Source/Program 使用切换视图；Secondary Tool Dock 默认折叠；Timeline 是主要工作面，不能被 Inspector/Export 挤掉。 |
| 1920x1080，100% DPI | shared titlebar/project tabs 保持紧凑；不保留 Main global toolbar；Media lane 约 260–300 logical px；Source/Program 并排并保持独立标题和 transport；Inspector/Export 共享唯一右侧 Secondary Tool Dock，通过 tab/工具域切换；Timeline 位于中央下方，默认占中央高度 45%–55%，可由 `QSplitter` 调整。 |
| 100%–200% DPI | 所有控件尺寸按 logical pixel 与 `QStyle` metric 放大；文字不依赖固定物理像素；Tab 顺序和可见区域不因缩放而消失。 |
| 更窄或更矮窗口 | 依次折叠 Inspector、Media 辅助列和次要工具栏；不得隐藏当前工程、当前目标、Timeline 或任务错误；不得自动创建第二窗口。 |

共同规则：StatusBar 始终显示关键错误、pending 和任务摘要，不随 dock 折叠消失。响应判断基于 logical viewport 和 layout 约束，不依赖物理像素。任何自动折叠都只改变 View topology，不改变 Project、Workspace、history、selection、playhead、Preview、Export 或 revision 真相。

## 5. 视觉方向与 token 成熟度

### 5.1 方向

第一代采用黑曜石中性底色，降低长时间编辑视觉噪声；高饱和电光蓝作为通用交互主色；紫罗兰只用于品牌、AI 和创意语义辅助。高饱和色只占少量界面面积，不把所有 surface 染成深蓝或紫色。Welcome 蓝紫粉渐变是 Movix-only component exception，不是全局 Spectrum token。

已发布 Spectrum 的 token 分层、desktop scale、组件状态和组件规范是当前稳定适配基线。Spectrum 2 的表达性品牌色、图标、动态密度/对比度、motion 和具体新数值仍属于 direction-only/reference-only，不能被写成当前运行时真相。

### 5.2 token 分类

```text
surface: window / surface / panel / elevated / overlay
text: primary / secondary / disabled / inverse
structure: border / divider / focus-ring / focus-offset / control-height / spacing / radius
action: accent-primary / accent-hover / selected / pressed / checked / hover-overlay
status: positive / notice / negative / pending
editor: timeline-grid / ruler / video-clip / audio-clip /
        linked-selection / playhead / thumbnail-placeholder
```

下列现有颜色只描述当前 Theme Foundation 的 Movix approved、color-only 运行时事实；它们不是 Spectrum 2 官方值，也不代表 typed manifest 已实现：

| token | approved runtime value |
| --- | --- |
| `window` | `#0B0D12` |
| `surface` | `#12151D` |
| `panel` | `#181C27` |
| `elevated` | `#202532` |
| `border` | `#303748` |
| `text-primary` | `#F4F6FA` |
| `text-secondary` | `#A6AFC0` |
| `accent-primary` | `#4D7CFF` |
| `accent-hover` | `#6B93FF` |
| `accent-violet` | `#8B5CF6` |
| `focus-ring` | `#60A5FA` |
| `success` | `#35C78A` |
| `warning` | `#F5B942` |
| `error` | `#FF5D73` |
| `playhead` | `#FF4F81` |

### 5.3 Qt 映射、scale 与几何基线

以下是后续 Qt adapter 的稳定映射规则，不把未来 typed schema 或 direction-only 数值伪装成当前运行时字段：

| Spectrum 层 | Movix 适配职责 | Qt projection |
| --- | --- | --- |
| global | neutral surface、text、structure、status、desktop/cursor scale 的基线 | `tokens.json` -> Python private projection -> `QPalette` / QSS placeholder |
| alias | `surface.panel`、`text.primary`、`accent.primary`、`status.positive/notice/negative` 等语义别名 | Python 校验 alias/reference 后提供给 QSS 和 domain sink |
| component | Button、Menu、Tab、Input、Dialog、ScrollArea、Toolbar、Status/Feedback 与 Movix domain token | 组件 selector、Qt role、private custom-paint projection |

黑曜石 surface 层级固定为 `window -> surface -> panel -> elevated -> overlay`；蓝色是通用 accent，紫色用于品牌/创意语义，粉色用于品牌尾色和 Welcome exception。`accent`、`negative`、`notice`、`positive` 均必须同时有文本、图标、形状、位置或可恢复动作等非颜色表达；当前颜色映射为 `accent-primary/accent-hover`、`error`、`warning`、`success`，未来 typed alias 只能由同一 Theme owner 批准。

desktop/cursor scale 是默认基线。普通控件高度、间距、圆角、divider 和 focus offset 必须使用稳定 logical-pixel token；当前可见 Welcome action 高度不低于 `48 logical px`，Window Chrome resize hit zone 固定为 `6–8 logical px`，keyboard focus 固定为独立 `2px` 外圈/overlay。普通按钮 default/hover/pressed/down 仍无边框，focus 不引起布局位移；mobile/touch 密度不作为默认值。

### 5.4 基础组件适配矩阵

| 组件 | Spectrum/Movix 可见外观 | Qt Widgets 映射 | 运行时状态边界 |
| --- | --- | --- | --- |
| Button | borderless surface/text；primary 只由 approved accent 表达；Welcome 使用 Movix 渐变例外 | `QPushButton` + QSS selector + private focus overlay | command enabled/checked/disabled reason 来自 Product/Contract |
| ActionButton | Button 的 action emphasis 变体，不创建第二 palette | `QPushButton` / `QAction` projection | action identity、shortcut 和 terminal result 来自 command owner |
| ToolButton | 紧凑 icon/text surface，default/hover/pressed 无边框 | `QToolButton` + QSS selector | tooltip、accessible name、checked 和 disabled reason 由 Qt projection 接收 |
| Menu | 紧凑 surface、清晰 selected/disabled/focus，保留键盘导航 | `QMenu` / `QAction` | menu tree、visible/enabled/checked/shortcut 只来自既有 command projection |
| Tab | neutral inactive、稳定 active/selected indicator、可读 dirty/attention | `QTabBar` / `QTabWidget` | tab identity、current、dirty 和 close intent 由 Workspace projection 提供 |
| Input | surface、text、placeholder、focus ring 和 validation feedback 分离 | `QLineEdit`、`QComboBox`、`QSpinBox` 等 | 输入值不成为 Project truth，提交和错误语义由 Product/Contract 决定 |
| Dialog | surface/text/status 与 modal boundary 清晰，不复制 Window Chrome owner | `QDialog` / Qt native dialog adapter | pending、cancel、accept/reject 和错误恢复服从现有 lifecycle |
| ScrollArea | neutral viewport、可见 scrollbar/hover thumb、稳定边界 | `QScrollArea` / `QScrollBar` | viewport 不拥有业务 selection、playhead 或 revision |
| Toolbar | 平台无关紧凑 surface，工具分组和 divider 低噪声 | `QToolBar` + `QAction` | action order、visibility、shortcut 和 state 来自 command projection |
| Status/Feedback | notice/positive/negative/pending 同时使用文本、图标和下一动作 | `QStatusBar`、inline feedback、progress/cancel 控件 | feedback 是 projection，不改变 Project/Workspace truth；恢复动作指向 Product owner |

`Toolbar` 仍是可复用的组件映射名称，不表示目标 root 中保留 Main global toolbar。002A 已移除 Main toolbar 及其 New/Open/Save/Undo/Redo root 入口；未来 Timeline 局部工具区若显示 Undo/Redo，只能投影既有 `QAction`/CommandId 和当前 Project 统一 history，不创建第二 QAction、Timeline history 或 revision owner。

### 5.5 Typography、CJK 与字体边界

- 不复制 Adobe Clean；使用系统可解析的 Qt logical family，优先系统 UI sans，中文使用可用的 CJK fallback，不能把仓库外绝对字体路径写入资源。
- Latin 与 CJK 必须共享语义字号层级；CJK 行高至少保留字体 ascent/descent 与 focus/underline 的稳定余量，不能用裁切、负 margin 或固定 glyph assumption 解决溢出。
- 字体 fallback 顺序、字号放大、按钮/菜单/表格长文本换行或省略必须在 Qt layout 中可测量；系统字体放大时不得截断 accessible name、错误原因、disabled reason 或标题栏 caption。
- 运行时不提供用户 Theme 选择或持久化；系统字体放大属于平台可访问性输入，Light/High Contrast 仍是未来验证/投影边界，不在本批实现。

## 6. 单一颜色真相与主题资源

### 6.1 选择的方案

长期目标是“**typed token manifest 为唯一视觉真相，global -> alias -> component，Python 为校验后的私有投影，QSS 为模板**”：

```text
package resource: theme/tokens.json       唯一保存已批准的 token 数据和 alias/reference
package resource: theme/movix.qss         独立 QSS 模板，使用 token placeholder
                                     ↓
唯一 _QtSemanticThemeOwner
  ├── 解析并校验 global -> alias -> component manifest
  ├── 拒绝 direction-only/reference-only 值进入运行时
  ├── 创建 _SemanticThemeTokens（字段/值投影，不再复制 hex）
  ├── 建立 QPalette role 映射
  ├── 将 placeholder 解析为 QSS 字符串
  └── 将同一 tokens 发送给 Timeline/Preview 等 private sink
```

Python 不维护第二套颜色、尺寸或字体真相，QSS 也不维护第二套颜色、尺寸或字体真相。`QPalette` 只承载 Qt 标准 role；Timeline 绘制、状态 selector 和 object-name selector 都消费同一 token projection。未来 Light 只能扩展同一 Theme owner 的 manifest projection，不增加 Theme owner、用户设置或 Product 能力。

Manifest 校验必须拒绝缺失 token、未声明的多余 token、非法值、非法 alias/reference、direction-only/reference-only runtime value、缺失 placeholder、未知 placeholder 和应用后仍未解析的 placeholder。`_SemanticThemeTokens` 只保存通过校验后的运行时投影，不硬编码第二套真相。该 manifest 是私有 package resource，不是用户设置、Project schema 或公共 API。

普通按钮 hover、pressed 和 checked 使用 manifest 中明确命名的半透明 overlay token：hover 是中性白色低 alpha 亮层，pressed 是中性黑色低 alpha 暗层，checked/selected 继续保留稳定的语义选中颜色。manifest 接受不透明六位色和 Qt 实际验证过的 `#AARRGGBB` alpha 色。alpha token 仍只来自 `tokens.json`，页面、Python 和 QSS 不复制颜色字面量。

普通 `QPushButton` / `QToolButton` 的 default/hover/pressed 保持无边框；keyboard focus 使用独立 2px 外圈或 overlay，不改变控件布局尺寸。标准控件采用 desktop-cursor scale 的 approved component token；Welcome New/Open 是不低于 48 logical px 的 Movix-only component exception，消费蓝紫粉渐变。该渐变不扩散为页面、Window Chrome 或状态色。

当前实现事实仍是 color-only `tokens.json`、Python `_SemanticThemeTokens` 投影和 QSS placeholder；typed global -> alias -> component schema 尚未实现。Welcome 当前实现保留蓝紫粉对角渐变及 hover/pressed 视觉；其长期 authority 是 Movix welcome-action component exception，不宣称 Spectrum 2 runtime 或完整 Product Welcome 已完成。

保留方案对比：

| 方案 | 取舍 | 结论 |
| --- | --- | --- |
| QSS 直接保存 hex，Python 解析 QSS | QSS 语法不是稳定 token 数据格式，解析复杂且难做 schema 校验 | 不选 |
| typed token manifest 保存 approved values，Python/QSS 共同消费 | 可校验 global/alias/component、maturity 和未来 Light projection，无第二真相 | 长期选择；尚未实现 |

### 6.2 资源位置与加载边界

当前资源位置为：

```text
src/movix/ui/qt/resources/theme/tokens.json
src/movix/ui/qt/resources/theme/movix.qss
```

当前由 `importlib.resources` 从 `movix.ui.qt` package resource 读取，不使用工作目录、用户目录或仓库绝对路径；package data 已纳入现有打包边界。QSS 不从页面、测试或外部网络读取，不允许页面 `setStyleSheet`。

### 6.3 启动应用顺序与失败分类

主题启动顺序固定为：

1. 创建 `QApplication`。
2. 读取并验证 token manifest 与 QSS resource。
3. 创建唯一 `_QtSemanticThemeOwner`。
4. 在 `WorkspaceWindow` 创建前应用 application `QPalette` 和 QSS。
5. 创建 `WorkspaceWindow`。
6. Timeline、Preview 等私有 sink 物化时注册，并立即接收当前 tokens。
7. sink 销毁时通过弱引用失效或明确注销，不保留关闭标签的 Widget。
8. show window 并进入 event loop。

Theme owner 采用“全局先应用、延迟 sink 注册”。主题应用不创建 Project、不调用 editing commit、不推进 Workspace revision、不变更 history、不重建 QMainWindow。失败分类固定为：

- `resource-unavailable` 或 `resource-invalid`：资源缺失、不可读、schema/hex/placeholder 校验失败；show 前不得以半主题状态启动，恢复 application 快照，并按既有 application entry 失败边界退出。
- `application-apply-failed`：show 前 palette/QSS 写入失败；恢复 application 快照，保留 Workspace 尚未创建的状态，并按既有入口失败边界退出。
- `sink-unavailable`：sink 尚未创建或已注销；不是失败，等待下一次注册，不保留关闭标签 Widget。
- `sink-apply-failed`：延迟 sink 应用失败；只恢复该 sink 的视觉快照并报告 UI 诊断，不回滚 Project、Workspace、history、revision 或已稳定的全局 Theme。

任何错误都不能创建第二 theme owner、静默使用页面 fallback 颜色或重建 Project/Workspace/窗口。当前不提供用户主题选择或持久化；未来 Light/High Contrast 只能由同一 owner 投影，且不在本批实现。精确返回码继续服从 [`DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md`](../app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md)，本文不新增公共错误 API。

## 7. 组件状态矩阵

| 组件 | default | hover | down/pressed | checked | selected | focus | disabled | dragged | pending | notice | negative/positive |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Button / ActionButton / ToolButton | borderless surface + primary text; Welcome uses Movix component fill | translucent overlay/fill, no border change | deeper overlay/fill, no border change | stable deeper fill | stable selected fill | independent 2px outer focus ring/overlay; no layout shift | muted text + neutral background; disabled reason remains readable | n/a；交互反馈不改变按钮尺寸 | busy indicator, action guarded | notice affordance + explanation | negative/positive affordance + recovery or next action |
| Menu | quiet surface, readable item | row overlay | active command row | checked marker | current submenu/item | keyboard focus row, no layout shift | muted item + disabled reason/tooltip | n/a | pending command feedback | explanation + next action | failure explanation + recovery |
| Project Tab | neutral label | hover surface | n/a | n/a | active tab + clear contrast | keyboard focus ring | unavailable only with reason | reorder/drag marker，不伪造 current tab | origin task marker | dirty/attention marker | failed/stale marker |
| Input | surface + placeholder/text | surface overlay | edit/commit feedback | n/a | selected text/value | independent 2px ring | readable disabled value/reason | text selection/caret feedback | validation pending | inline notice | inline error / valid positive state |
| Dialog | stable surface and title | action/row overlay | primary action down state | n/a | selected option | independent ring and modal return target | disabled action with reason | n/a | progress/cancel | notice explanation | error and recovery action |
| ScrollArea | neutral viewport and track | thumb/viewport overlay | darker thumb | n/a | current viewport target | focus ring on scrollable region | readable inactive scroll | thumb drag, stable viewport | loading placeholder | overflow/position notice | load/scroll failure details |
| Toolbar | grouped surface + divider | tool overlay | darker tool fill | checked tool mode | active tool group | keyboard focus ring | muted tool + reason | n/a | task/busy marker | notice with next action | error with recovery |
| Panel / Monitor | normal surface | target outline | n/a | n/a | active target | focus outline | readable disabled state | n/a | stable placeholder/progress | inline warning | inline error and retry/details |
| Timeline clip / track | semantic clip fill | hover outline | drag/trim feedback | tool mode only | selected border/fill | keyboard target ring | locked/muted presentation | dragged clip/track preview with source identity | pending edit/task badge | media/format warning | invalid or stale error state |
| Feedback / Status | quiet text | n/a | n/a | n/a | current scope | focusable details | n/a | n/a | progress and cancel | explanation + next action | explanation + recovery |

所有状态必须同时满足可见性、键盘可达性和当前标签归属。颜色不是唯一来源；文本、图标、非尺寸变化的字体或稳定背景、位置或状态说明必须共同表达语义，符合 `CKA-REQ-012`、`CKA-REQ-015` 的焦点和 fresh projection 要求。普通按钮 default/hover/pressed 仍无边框；focus 的 2px indicator 是独立外圈/overlay，不是普通 border 状态，也不得引起布局位移。

### 7.1 001B Desktop Chrome 状态矩阵

| 状态 | shared titlebar / Product Menu | System Window Menu | 焦点与业务不变量 |
| --- | --- | --- | --- |
| normal/restored | `[Movix Logo][菜单] [工程标题/明确拖动区域] [最小化][最大化/还原][关闭]`；受支持的 Windows 11 已应用 DWM ROUND 圆角，系统阴影未证明 | `Alt+Space`/标题栏非交互右键可打开 | Logo、工程标题和 drag surface 非交互；Product Menu -> caption controls；不改变 Project/Workspace |
| maximized/fullscreen | maximized 显示还原且直角；fullscreen 隐藏全部自绘 Chrome 且直角，Product Menu/System Window Menu 均不可打开；`Alt+M`、`Alt+Space` 和标题栏非交互区域右键不执行菜单动作 | 只服从系统/Window Chrome state contract | fullscreen Esc 只按既有规则恢复此前 normal/maximized；modal 存在时 Esc 仍被阻断；不进入 Router/Exit |
| Product Menu open | `Alt+M` 或紧邻 Logo 的 Menu icon 打开包括 `EXPORT_OPEN_PANEL` 在内的 File/Edit tree | 不打开、不共享 popup | 关闭恢复 Product Menu 触发点；不混入 Min/Max/Restore/Close |
| System Window Menu open | 不打开、不共享 popup | 只含 Min/Max/Restore/Close 等 caption actions | 关闭恢复系统触发点；不混入 File/Edit、New/Open/Save/Undo/Redo，不抢后台 tab |
| Qt modal/Exit dialog | Product Menu 与 private/equivalent System Window Menu、`Alt+M`、`Alt+Space`、标题栏非交互区域右键、caption controls 和 move/resize 均按 modal boundary 阻断 | 只允许 modal/Exit continuation 的既有合法动作；不得执行 Minimize/Maximize/Restore/Close 绕过 modal | focus 留在 modal；不绕过 dirty/task/Exit，不改变 Project/Workspace |
| current compact implementation | 002A 已移除 Qt 默认窗口菜单、传统 File/Edit menu bar 和 Main global toolbar，并接入 `[Movix][菜单]`；后续 C 批已独立接入 DWM ROUND 圆角 | Product Menu/System Window Menu、既有 QAction identity 和 shared Chrome 保持分离 | 不把圆角能力扩大宣称为系统阴影、完整 Chrome 视觉集成或 Product 完成 |

上述 modal/fullscreen guards 与当前生产代码和测试已确认的阻断行为一致；002A 已覆盖这些边界，不改变其语义。

001B 的键盘分离固定为：`Alt+M` 只属于 Product Menu，`Alt+Space` 只属于 System Window Menu；两者的 owner、popup、focus restoration 和 modal blocking 独立。Logo 没有焦点 stop，产品菜单 accessible name/tooltip 固定为“菜单”。`CKA-REQ-045` 要求同一组合不能在同一上下文绑定两个动作，故 `Alt+M`/`Alt+Space` 均不得成为第二产品 `QAction`。

## 8. Layout/code 与 QSS 职责

### Layout/code 拥有

- QMainWindow、QSplitter、Tab host、Dock/Panel topology；
- stretch、minimum/maximum、稳定控件尺寸、响应式折叠顺序；
- tab order、focus policy、keyboard navigation、accessible name/role；
- Project/Workspace 状态投影、命令 enabled/checked/visible 和 disabled reason；
- pending、warning、error 的业务判断、任务 identity 和 recovery action；
- Timeline geometry、playhead、selection 和专用 QGraphics 绘制语义。

### QSS 拥有

- surface、border、text、typography weight、spacing presentation、独立 focus ring/overlay；
- QPushButton、QTabBar、QLineEdit、QComboBox、QSlider、QProgressBar、QScrollBar 等常见 Qt 控件的视觉状态；
- object-name/class selector 的局部视觉差异；
- 不同主题 resource 的视觉替换。

QSS 不拥有 Project 状态、任务状态、命令权限、布局拓扑、业务颜色判断或跨页面副本。禁止页面级内联 `setStyleSheet`，禁止 Python/QSS 各自写同一 token 的 hex。

## 9. 平台、字体、DPI、对比度与可访问性

- 目标平台为 Windows/Linux；Qt Widgets 是共同结构，普通 native dialog 和字体 fallback 由 Qt/OS 提供；唯一 `WorkspaceWindow` 内的私有 Window Chrome 按 [Desktop Window Chrome 设计](MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md) 自绘。基础实现使用 `FramelessWindowHint` 与 Qt system move/resize；Windows 条件 native capability 和 Linux 证据边界以该文档及 001B Accepted 设计为准。
- 本条正式替代本文原先“window chrome 由 Qt/OS 提供”的决定；不改变本 Foundation 其他 Accepted 的 Qt Widgets、唯一 Theme owner、QSS/token、Workspace 布局和业务 owner 边界。Windows 是当前 Desktop 主验收平台；Linux compositor 与发行版兼容属于未来统一平台门，不阻塞当前 Application Entry D 或 Windows 阶段提交，也不产生 Linux 支持声明。
- Windows Chrome D 当前已实现行为门由 004D2/004D3 关闭：`WinIdChange` 后 style adapter 只补 `WS_THICKFRAME`；Windows caption、双击、System Window Menu 与 fullscreen 恢复统一发送 `ShowWindow(hwnd, 3/9)`；Qt `WindowStateChange` 继续拥有可见状态投影；DWM 为 normal/restored `ROUND(2)`、maximized/fullscreen `DONOTROUND(1)`。adapter 不拥有第二份状态或 restore geometry。系统阴影仍为 Unproven，fullscreen没有正式产品入口；禁止使用`QWidget` mask、QSS clipping或自绘裁切伪造，Linux compositor保持未覆盖。
- 字体族使用 Qt 可解析的逻辑 family 与 fallback，不把仓库外绝对字体路径写入资源；最终字体组合必须经真实 Windows/Linux 截图确认。
- 100%–200% DPI 使用 logical pixels；不以 offscreen 800x800 的屏幕 geometry 推断产品布局。offscreen 与 Linux WSLg/X11/Wayland 证据归入未来统一平台门，当前真实窗口主验收只取 Windows。
- 小字号文本、focus ring、disabled 文本、warning/error 状态必须做对比度测量；色盲场景不能只依赖 hue。
- Tab/Shift+Tab 按视觉与任务顺序移动；复合区域内部使用自身 navigation；隐藏/disabled 控件不获得快捷键权限。
- Titlebar focus 顺序为 Product Menu -> Minimize -> Maximize/Restore -> Close；Logo、工程标题和明确 drag surface 不可聚焦。`Alt+M` 只打开 Product Menu，`Alt+Space`/标题栏非交互区域右键只打开 System Window Menu；modal/fullscreen 下两种菜单与三类入口均被阻断，caption controls 与 move/resize 服从 modal isolation，focus restore 和 caption/product action owner 不交叉。
- 未来 native System Window Menu adapter 必须保留 modal/fullscreen guards；不得以“原生行为”为由绕过 modal、fullscreen 或 Exit continuation。
- CKA 的鼠标断开主链要求 Welcome New/Open、标签、Timeline、Source/Program、Save、Export 和错误恢复均可达；本 Foundation 只固定结构与状态边界，不宣称场景完成。

## 10. 远程 Qt 视觉评审基线

001A 预览目录：

```text
E:\projects\Movix-V2-ui-previews\DESIGN-DESKTOP-UI-FOUNDATION-001A\
```

其中的 PNG 和 `MANIFEST.md` 使用当前真实 Qt Widgets 与 dirty Application Entry/Welcome 代码生成，包含 1280x720、1920x1080 Welcome/Editor 状态。MANIFEST 记录 HEAD、dirty 文件、OS、PySide6/Qt、viewport、scale factor、offscreen 限制和逐图检查结果。正式 `PPC-REQ-006` 性能显示基线仍需额外覆盖 2560x1440。

标准 SCP 获取命令（替换 SSH 用户和主机）：

```powershell
scp -r <user>@<host>:'E:/projects/Movix-V2-ui-previews/DESIGN-DESKTOP-UI-FOUNDATION-001A' .
```

评审顺序：

1. 先检查 MANIFEST 的来源、dirty 文件和 viewport。
2. 逐图检查空白异常、裁切、重叠、焦点、文字、状态色和布局稳定性。
3. 记录 `default/hover/pressed/selected/focus/disabled/pending/warning/error` 的可见证据。
4. 在 1280x720、1920x1080 和 100%/200% DPI 至少各复查一次响应规则。
5. offscreen 只做自动视觉基线；字体缺失、native chrome、真实 DPI、窗口生命周期、辅助技术和键盘 smoke 必须在真实 Windows/Linux 产品窗口中另行验收。

SCP 截图不得替代 Product、Contract、真实窗口人工 smoke 或性能基线。`PPC-REQ-006` 和 `PPC-REQ-033` 的正式测量仍需要固定设备、重复样本与真实 Welcome 可操作计时。

## 11. Figma 边界

本项目不采用 Figma 作为长期真相，因为它不能成为 Qt Widgets 的 layout、palette、QSS、focus、DPI、字体 fallback 或 accessibility oracle，并会与真实截图产生第二套视觉事实。未来只有在 semantic token、component owner、Qt 结构和截图评审稳定后，若需要外部协作交付，才可把 Figma 作为非权威参考；它仍不得定义 Product、Contract、运行时资源或验收结果。

## 12. 实施收口与后续战略门

每批有效工作时间不超过两小时；中间批次均不可单独宣称 UI Foundation 或 Product 完成。

### 12.1 001B 后续四批（A-D 独立顺序批）

001B 已由战略复审接受为设计。A 已由`IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`完成；B/C与`003B1`/`003C1`均已Accepted；`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-STATE-SNAP-004D2 = Accepted`作为004D3最终集成的一部分接受，`REPAIR-DESKTOP-WINDOW-CHROME-NATIVE-ZOOM-SNAP-004D3 = Accepted`。Windows Chrome D 当前已实现行为门已关闭。

| 批次 | 目标与非目标 | 允许范围/验收 | 停止线与交付状态 |
| --- | --- | --- | --- |
| A. Logo/Product Menu/Main toolbar cutover | **已完成；`IMPL-DESKTOP-CHROME-COMPACT-MENU-CUTOVER-002A = Accepted`。** 固定 shared titlebar、文字 `Movix` brand slot、紧邻 Menu icon；移除 Qt window menu、传统 File/Edit menu bar 和 Main global toolbar，未改变 DWM/native adapter、命令语义、QAction identity、shortcut、history/revision/close。 | 只改 `movix.ui.qt` private Chrome/product shell、既有 resource/QSS 和定向 UI tests；Welcome/Editor 结构、完整 File/Edit tree、`EXPORT_OPEN_PANEL` identity、Router 打开既有 Export Panel、无第二 QAction 和 `movix-main-toolbar` 均已验证。 | modal/fullscreen 两种菜单不可打开、`Alt+M`/`Alt+Space`/标题栏右键 guards、caption controls/move/resize 隔离和无 Min/Max/Restore/Close bypass 已覆盖；定向 `148 passed`，战略复跑六个相关 UI 文件 `182 passed`，全仓 `2122 passed, 1 skipped`，唯一 skip 为 `WinError 1314` symlink 权限，用户已确认 Windows 人工测试通过。 |
| B. Windows DWM 圆角 capability spike | **已完成并经战略复审接受。** Windows 11 build `26200`上属性`33`、值`2`可用；normal/restored圆角、maximize直角、restore恢复圆角。 | 仓库外真实Windows证据；系统阴影未证明，不扩大为Snap/fullscreen/平台证据。 | B gate已关闭。 |
| C. 获批后的 native adapter implementation | **已完成；`IMPL-DESKTOP-WINDOW-CHROME-DWM-CORNER-003C = Accepted`。** 只实现DWM ROUND；`003B1`与`003C1`外缘resize修复均Accepted。 | private adapter、标准库`ctypes`、WinIdChange/per-HWND/失败no-op；最外缘8 logical px优先，控件内部原行为不变。 | 无第三方依赖、公共API、mask/region/QSS裁切、nativeEvent、geometry/style或close变化；C gate已关闭。 |
| D. Windows 当前已实现行为门 | **已关闭；004D2/004D3 均 Accepted。** 非目标：宣称Linux、完整Windows平台、fullscreen产品入口、Snap Layout、主题/辅助技术或Product完成。 | style仅补`WS_THICKFRAME`；maximize/restore统一`ShowWindow(hwnd, 3/9)`；Qt投影状态；DWM按`ROUND(2)`/`DONOTROUND(1)`投影；Win+Arrow由Windows拥有。定向`63 passed`、相关UI`201 passed`、全仓`2164 passed, 1 skipped`，PySide6/Qt未跳过；正式`movix`物理smoke已通过。Application Entry/Welcome Windows D 另由`CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted`收口。 | 系统阴影、多显示器/混合DPI、Snap Layout maximize-hover、fullscreen正式入口、High Contrast、NVDA/Narrator完整场景、`CKA-SC-011`和Linux仍是明确限制；不标记Product或Desktop UI完成。 |

这些批次是001B Accepted之后的历史顺序拆分；A-D当前已实现行为门均已关闭。native zoom、DWM和Windows Snap是Architecture实现事实，不是独立PRD完成；系统阴影和完整平台/视觉/Product矩阵仍未完成。

未来若增加 native System Window Menu adapter，必须保留 modal/fullscreen guards；不得以原生入口绕过菜单、caption、move/resize 或 Exit continuation 隔离。

| 批次 | 状态 / 主要目标 | 允许范围 | 聚焦验收 / 停止线 |
| --- | --- | --- | --- |
| `IMPL-DESKTOP-QT-THEME-FOUNDATION-001A` | **已完成；`REVIEW-REPAIR-IMPL-DESKTOP-QT-THEME-FOUNDATION-001A = Accepted`**。完成当前 color-only token manifest、QSS template 与唯一 `_QtSemanticThemeOwner` 的 application composition 接线及返修 | 已存在的 `src/movix/ui/qt` Theme、application composition、package resource 与相关 UI tests | 当前实现事实是唯一 color manifest；typed global -> alias -> component、maturity gate、Light/High Contrast projection 尚未实现，不得写成完成 |
| `IMPL-DESKTOP-WINDOW-CHROME-FRAME-001A` | **基础 frame 实现已完成并纳入 `CLOSEOUT-DESKTOP-WINDOW-CHROME-001D` 收口**。保留唯一 `WorkspaceWindow` 的自绘 Window Chrome frame 设计边界 | 仅按 [Desktop Window Chrome 设计](MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md) 的 frame 实施边界 | 不改 Project/Workspace/history/revision、命令 owner 或 Theme owner；不把实现写成平台正式支持 |
| `IMPL-DESKTOP-WINDOW-CHROME-MOVE-RESIZE-001B` | **基础行为实现已完成并通过当前证据**。实现 Window Chrome 移动、缩放、hit zone 与 cursor 行为 | Qt `startSystemMove/startSystemResize`、明确 drag surface、四边四角 hit zone、DPI/screen 重算和定向 UI tests | `155 passed` 定向证据；不使用手写 geometry fallback；不改变视觉 authority、Project、Workspace、close lifecycle |
| `TEST-DESKTOP-WINDOW-CHROME-WIN-001B` | **定向自动证据已完成：155 passed；全仓基线 1976 passed、0 skipped** | 相关 UI tests、compile/静态检查及正式 `movix` Windows 产品路径 | 正式入口基础人工测试已完成声明；混合 DPI、多显示器、High Contrast、NVDA/Narrator、Snap Layout/DWM 完整矩阵与 Linux 仍未覆盖 |
| `IMPL-DESKTOP-QT-SPECTRUM-TOKEN-SCHEMA-001A` | 后续实现 typed global -> alias -> component token schema | 仅 Theme resource、private projection、QSS template 和定向测试 | runtime 只接受 published/approved；direction-only/reference-only 不得进入 manifest projection |
| `IMPL-DESKTOP-QT-SPECTRUM-COMPONENTS-001A` | 基础 Button/ActionButton/ToolButton/Menu/Tab 迁移 | Qt common controls 和对应 tests | default/hover/pressed 无边框；focus 为独立 2px 外圈/overlay |
| `IMPL-DESKTOP-QT-SPECTRUM-FORMS-FEEDBACK-001A` | Input/Dialog/ScrollArea/Toolbar/Status/Feedback 迁移 | Qt common controls 和对应 tests | Product/Contract 继续拥有状态语义和错误恢复 |
| `IMPL-DESKTOP-QT-SPECTRUM-MOVIX-DOMAIN-001A` | Timeline/Monitor/Inspector 与 Welcome action exception | 领域 token、Welcome projection 和对应 Qt tests | 不创建第二 global theme；Welcome gradient 只属于 Movix component exception |
| `IMPL-DESKTOP-WINDOW-CHROME-SPECTRUM-FLUENT-001A` | 将 Spectrum visual tokens 接入已实现 Chrome | 仅 Qt Chrome visual integration 和 tests | Fluent/Windows 仍只拥有行为；不重做 MOVE/RESIZE |
| `VERIFY-DESKTOP-SPECTRUM2-THEME-MATRIX-001A` | 最终主题、DPI、High Contrast、字体和辅助技术验证 | 自动测试、Windows 真实窗口和验证记录 | offscreen 不替代真实窗口；不宣称 Product 场景完成 |

Welcome D0 的明确边界（历史范围；Welcome 内容已由上面的 Accepted 设计替代）：

- 目标：零标签时显示品牌标题、New/Open 两个主动作、清晰 focus、取消/pending/error feedback，并复用既有 QAction/Workspace lifecycle。
- 非目标：Recovery、主题切换、最终品牌视觉、Editor 区域重排、preflight、Application Entry 最终 D 批、人工 smoke 结论；Recent 内容范围以 `MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md` 的 Contract gate 和后续批次为准。
- 允许文件：`src/movix/ui/qt/_welcome_page.py`、`src/movix/ui/qt/product_shell.py`、主题 resource、`tests/ui` 对应测试；不得改 `movix.app`、Core、Project JSON、editing history、公共 API 或打包边界以外的文件。
- 验收范围：`WP-SC-001`、`WP-SC-002`、`CKA-REQ-015` 的定向自动证据和外部 Qt 截图；不宣称 Product 场景完成。

## 13. 复审收口与实施前提

战略总对话已确认并固定以下三项设计决定，`REVIEW-DESIGN-DESKTOP-UI-FOUNDATION-001B` 的原未决事项在本文中关闭；本次实现返修也已由 `REVIEW-REPAIR-IMPL-DESKTOP-QT-THEME-FOUNDATION-001A = Accepted` 接受：

1. **单一 typed token 真相**：长期 manifest 采用 `global -> alias -> component`，只允许 published/approved 值进入运行时；direction-only/reference-only 内容只留在文档或 ADR。当前 color-only Theme Foundation 已实现，但 typed schema 尚未实现。
2. **Theme 启动与延迟 sink**：`_QtSemanticThemeOwner` 采用全局先应用、延迟 sink 注册；application palette/QSS 在 `WorkspaceWindow` 创建前应用，私有 sink 物化时立即注册并接收当前 tokens，销毁时弱引用失效或明确注销。
3. **响应式 Workspace 布局**：Inspector/Export 共享唯一右侧 Secondary Tool Dock；1920-class Source/Program 并排，1280-class 使用切换视图；Timeline 默认占中央高度 45%–55%，可由 `QSplitter` 调整。

Foundation 既有设计状态为 Accepted；`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted` 已关闭视觉与 Window Chrome authority 决定；`CLOSEOUT-DESKTOP-WINDOW-CHROME-001D`、002A、B/C、`003B1`/`003C1`记录此前基础、Compact Menu、DWM ROUND与外缘resize，004D2/004D3已收口Windows style/state/Snap最终集成。该状态不代表typed token schema、Light、High Contrast、Spectrum component migration、系统阴影、整个Desktop UI、任何`NAV`/`CKA`/`WP`/`PPC`场景、Windows/Linux正式平台完整支持或完整产品验收完成。后续批仍不得创建第二theme owner、第二High Contrast owner、页面fallback颜色、第二Workspace/Router/QMainWindow或跨标签业务状态。

Theme Foundation 自动证据为 `1956 collected`、`1955 passed`、`1 skipped`；唯一 skip 是 Windows symlink 权限环境项，PySide6 测试未跳过。`compileall` 与 `git diff --check` 已通过。Windows `movix` 人工验收已通过，本轮按用户决定不保存截图。Linux、200% DPI、High Contrast、正式辅助技术及 Product 场景仍未完成。

Application Entry/Welcome Windows 收口证据为定向 UI `138 passed`、全仓 `2164 passed、1 skipped`，Python `3.13.14`、PySide6/Qt `6.11.1`，唯一 skip 为既有 `WinError 1314` symlink 权限；用户已通过正式 `movix` 完成完整 Windows 人工矩阵及 Welcome 局部 NVDA 名称/角色/焦点恢复。该证据由 `CLOSEOUT-DESKTOP-APPLICATION-ENTRY-WELCOME-WIN-001G = Accepted` 收口，只记录 `NAV-001`、`NAV-002`、`WP-SC-001`、`WP-SC-002`、`CKA-REQ-015` 和 `PPC-REQ-033` 的限定范围，不宣称完整 Product、`PPC-SC-006`、完整 `CKA-SC-001` 或正式性能基线。

Theme 启动失败中，分类资源/应用失败必须在 show 前阻止半主题窗口启动；未知异常继续传播。单个 sink 失败只恢复该 sink 并记录，不回滚 Workspace、Project、history、revision 或全局 Theme。Timeline/Preview sink 只在物化时延迟注册，使用弱引用失效或明确注销。preflight/Expected Media代码已存在，v0.4-only Media Admission reset已经Accepted，本批原子cutover与正式`movix`入口人工复验已完成；完整Media Product仍未完成。Windows Desktop 实现与当前证据已完成提交。004D3最终证据为定向`63 passed`、相关UI`201 passed`、全仓`2164 passed, 1 skipped`；唯一skip为既有`WinError 1314` symlink权限，PySide6/Qt未跳过，compileall/diff/空白/禁止项扫描通过。正式`movix`已通过caption、双击、System Menu、Win+Arrow/Edge Snap、四边四角resize、modal、菜单与Close人工smoke。系统阴影、fullscreen正式入口、混合DPI、多显示器、High Contrast、NVDA/Narrator、Snap Layout flyout、`CKA-SC-011`及Linux仍未完成或未覆盖；这些限制不否定当前行为门，也不宣称Chrome视觉集成、主题矩阵、Desktop UI或Product完成。
Theme 启动失败中，分类资源/应用失败必须在 show 前阻止半主题窗口启动；未知异常继续传播。单个 sink 失败只恢复该 sink 并记录，不回滚 Workspace、Project、history、revision 或全局 Theme。Timeline/Preview sink 只在物化时延迟注册，使用弱引用失效或明确注销。preflight/Expected Media代码已存在，v0.4-only Media Admission reset已经Accepted，本批原子cutover与正式`movix`入口人工复验已完成；完整Media Product仍未完成。Windows Desktop 实现与当前证据已完成提交。004D3最终证据为定向`63 passed`、相关UI`201 passed`、全仓`2164 passed, 1 skipped`；唯一skip为既有`WinError 1314` symlink权限，PySide6/Qt未跳过，compileall/diff/空白/禁止项扫描通过。正式`movix`已通过caption、双击、System Menu、Win+Arrow/Edge Snap、四边四角resize、modal、菜单与Close人工smoke。系统阴影、fullscreen正式入口、混合DPI、多显示器、High Contrast、NVDA/Narrator、Snap Layout flyout、`CKA-SC-011`及Linux仍未完成或未覆盖；这些限制不否定当前行为门，也不宣称Chrome视觉集成、主题矩阵、Desktop UI或Product完成。

## 14. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-001F7 Accepted

UI Foundation 当前实现状态同步为：001F7 已接受唯一 Product Menu Diagnostics… action、shared Window Chrome/WorkspaceWindow、唯一 Router/effect executor、application-owned runtime handoff 和 parented WindowModal dialog。modal projection、live reference、失败/finished cleanup 与 focus restore exactly-once；Copy preview/confirm/cancel、Details 权限、Open Folder 同路径 Retry 和 Project/history/dirty/revision/Recovery 不变量均由当前实现与测试覆盖。

该登记不改变 Qt Widgets、唯一 Theme owner、application composition、Workspace/Project owner 或公共 API。用户 VALIDATE-LOCAL-DIAGNOSTICS-PRODUCT-SURFACE-WINDOWS-001F6 已完成 Welcome/Editor 与真实 Windows 交互清单；完整 Diagnostics Product、手动日志清理、诊断包、上传、Linux、完整 PySide6/Windows 矩阵仍属后续门。

## 15. REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1（FDL-06）Accepted

`REVIEW-DESIGN-LOCAL-DIAGNOSTICS-WORKSPACE-PREVIEW-EXPORT-001G1 = Accepted`。唯一 Qt application composition 在唯一 Local Diagnostics runtime 已建立后，取得一个 application-private observer，并向现有 Workspace、Preview、Export 与 `_QtSemanticThemeOwner` 各完成一次 private binding。composition 不解释业务结果、不从 current tab、Widget 文本或可见 path 推断 origin，也不建立第二 observer mechanism、runtime、writer、redaction、root handler、QApplication、Window、Workspace 或 Router。

`WorkspaceCommandRouter` 继续是公共 API；其公共构造签名、`__all__` 与 API Map 不变。Diagnostics handoff 必须由 composition 私有完成。Workspace/Preview/Export 的 exact identity、revision、cancel/stale/closed/late 与恢复动作继续由各自 owner 签发；Qt 只把用户 intent 和 owner projection 接到原界面。正常 Preview media target/path 与 Export 用户选择 target path 保留，Theme 视觉也不改变。

Qt theme 只允许形成 `qt_theme_projection_failure`：source identity 为 application 或 private sink alias，phase 固定为 `capture/apply/restore`，lifecycle 与 typed code 由唯一 Theme owner签发。单 sink apply failure 继续只恢复该 sink snapshot；application apply failure 继续恢复 palette/QSS snapshot并阻止半主题窗口；`sink-unavailable` 不是失败。observer 不取得 Widget 文本、palette/QSS 内容或第二视觉状态，也不改变 Project/Workspace/history/revision。

普通成功、用户取消、policy disabled、stale、closed 与正常 late callback 不建立泛化 Diagnostics observation。File/View/Copy 只接收稳定 code、phase、lifecycle 与 alias correlation；Debug 才接收经验证的完整 owner identity和过滤 exception metadata。UI 错误文案只从闭集 typed code 映射，不显示 raw exception、Diagnostics text 或 Media stack。

Theme 的顺序实施批为最后的 `001G2G`，有效工作少于两小时；它必须复用已由实施复审接受的 `001G2A` 同一 private intake，验证 application/sink snapshot恢复、一次 binding、无视觉/Project副作用，并原子替换 Theme 范围 raw stdlib logging。不得新增 fallback palette/QSS、第二 Theme owner或顺便实施 typed token schema、Light/High Contrast、Spectrum component、布局、控件或 UI foundation。FDL-06 当前只完成 G2A，`001G2B`–`001G2G` 尚未开始；全部 A–G 复审前不得进入 FDL-07。

## 16. REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-PROJECTION-001G2A = Accepted`（2026-08-17）。唯一 `WorkspaceWindow` composition 复用 application-owned `LocalDiagnosticsRuntime`，取得同一 private observer 并向既有 `WorkspaceCommandRouter` 绑定一次；没有第二 observer mechanism、runtime、writer、redaction、root handler、QApplication、Window、Workspace、Router 或公共 API。`src/movix/ui/qt/application.py` 未产生差异符合既有 runtime-to-window handoff，不构成缺口。

本次只接受 Program Settings `COMMITTED` 后 projection refresh 失败的 Workspace projection；File/View/Details/Copy 的 Workspace 新增内容不含异常链、完整路径或 raw 文本，Debug 唯一 family 服从 Local Diagnostics Runtime §29 的严格闭集。Theme owner、palette/QSS、sink snapshot、视觉结果和 `qt_theme_projection_failure` 尚未接线；Preview、Export、其余 Workspace、typed token schema、Light、High Contrast、布局与控件也不在本次范围。

既有自动证据为五份聚焦测试 `272 passed`、五份生产源码 `py_compile` 与 diff/API/旧路线扫描通过；本次登记未重跑 pytest、GUI 或正式入口。该登记时的下一门是尚未开始的 `001G2B`，现行实施状态见 §17；`001G2B`–`001G2G` 全部实施、复审和旧路线删除前不得进入 FDL-07。

## 17. REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-WORKSPACE-FAILURES-001G2B = Accepted`（2026-08-18）。本次接受 Qt/Workspace 对 Local Diagnostics 的 G2B 接线，不改变 Workspace、Project、history、dirty、revision、Theme 或 Application Entry 的长期 owner。New、Open、Save、Save As、Close、Exit、continuation、teardown 与 shell effect 的失败只通过同一个 application-private runtime observer 进入 `workspace_operation_failure` 或 `workspace_caught_exception`；Qt 只提交用户 intent、owner projection 和稳定 typed 文案。

唯一 Qt composition、唯一 runtime/private observer、唯一 writer/redaction 与 Application Entry validator 路线保持；不新增第二 observer、第二 writer、root handler、fallback、public DTO/API、Project schema、QApplication、Window、Workspace、Router 或 event loop。File、View、Details、Copy 继续是安全投影，合法 Project/path/Save As/原功能文案继续由原界面保留；Debug 才显示过滤后的 exception chain、frame metadata 与冻结 owner correlation。

terminal 后的 late 异常只进入 Debug `late_discarded`，不得重试、重放、推断 current tab、复活 continuation/teardown/effect 或改写业务终态。A6/A8、terminal-loss-first、Media/fatal/G2A、Project/history/dirty/revision、single-use/quarantine 与 retry 不变；Preview、Export、Theme、完整 typed domain、完整 Diagnostics Product、正式入口 smoke、全量 pytest、Linux 和完整 PySide6 矩阵仍未接受。

证据按两轮分别登记：原聚焦门为 6 组 `68`、`59`、`453`、`98`、`42`、`43 passed` 及 8 份生产源码 `py_compile`；聚焦返修为 3 份测试 `151 passed` 及 5 份生产源码 `py_compile`。两轮均通过 `git diff --check`、范围/API/第二 observer-writer/raw 路径扫描；既有 PySide6 disconnect warning 与 Windows 临时目录清理 warning 不改变测试退出码。本次只做文档复审，不运行 pytest、GUI 或任何 `movix` 入口。private project-correlation retention 未显式回收为 FDL-07 资源/旧路线审计的非阻塞残余风险，不形成公共缓存或新产品承诺。

唯一下一门为尚未开始的 `001G2C`；本接受不发布其源码任务。

## 18. REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C Accepted

`REVIEW-IMPL-LOCAL-DIAGNOSTICS-PREVIEW-ADMISSION-001G2C = Accepted`（2026-08-18）。本次接受 Qt/Workspace Preview admission 到 Local Diagnostics 的 G2C 实施子集，不改变 Desktop UI、Preview playback、Export、Theme、Project/history/dirty/revision 或 Application Entry 的长期 owner。四 phase 的 typed/caught observation 只经同一个 application-private observer/runtime/writer/redactor；不新增第二 observer、第二路线、公共 DTO/API 或 fallback。

有效 admission 的 caught exception 为 `failed`；stale/closed/terminal late 只进入 Debug `terminal`、`late_discarded=true`，不进入 File/View/Details/Copy，不复活 decoder/controller、Preview state 或业务终态。冻结 admission snapshot 提供 correlation，刷新和双 tab 隔离；READY 前无 decoder/controller，失败、取消、stale、closed 不改 Project/history/dirty/revision。Entry grammar 只接受已登记 Preview family，允许 frame 文件名内部 ASCII 空格并拒绝 `=`、控制字符、非 ASCII、额外字段和结构注入。

既有回流证据（本轮不重跑）为六份源码 `py_compile` 通过及五份聚焦测试合计 `247 passed`。retired admission/correlation 未显式回收，登记为 FDL-07 非阻塞资源审计风险；不宣称完整 Preview、playback、Export、Theme、FDL-07、正式入口 smoke、Linux、完整 PySide6 矩阵或发布完成。唯一下一门为尚未开始的 `001G2D`。

## 19. SUPERSEDE-GLOBAL-NO-QML-FOR-TIMELINE-LEAF-001 Accepted

`SUPERSEDE` 本文第 2.2 条原有的全局“No QML”表述，`WITH` 一个仅限 Timeline 渲染叶子的 Qt Quick 例外。该替换只接受设计边界，不授权当前正式 Timeline 接线、`src/**` 改动或第二生产 renderer。

- Qt Widgets 继续拥有桌面壳、QMainWindow、Workspace composition、普通控件、Monitor、Inspector、Export、Diagnostics、菜单、命令入口和生命周期；Qt Quick 不得扩展为第二壳、第二 Theme owner 或第二 composition root。
- Qt Quick/QML/QSG 只消费由 Qt-independent ViewModel/adapter 生成的不可变纯视觉投影。Core、Program、Project JSON、editing history、selection truth、viewport truth、command/Router、dirty、revision、continuation、媒体路径/字节和 raw exception 不进入 QML/QSG。
- 当前正式 Timeline 仍是现有 Qt/QGraphics View 路线；本 Goal 只允许私有 spike 验证候选，不进行产品切换、不建立 QGraphics/Qt Quick 双跑或 fallback。
- 生产 cutover 必须在未来单一原子批次中完成全部 consumer 接线、owner/schema/writer 不变量复核、旧 renderer 删除和完整测试；若候选失败，重新打开本决定，不增加 QGraphics fallback。
- Product 与 Product Contract 继续保持技术中立；本节不把 Qt Quick、RHI、OpenGL、Windows GPU 或任何移动/LoongArch能力写成产品承诺。

详细 owner、失败/取消/降级/隐私矩阵和替换条件见 [MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md](MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 与 [ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md)。
