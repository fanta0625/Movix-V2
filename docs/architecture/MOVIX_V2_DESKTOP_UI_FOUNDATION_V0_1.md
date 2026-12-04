# Movix v2 Desktop UI Foundation v0.1

## 1. 文档状态与设计门

- `008F = VERIFIED`、`008FR1 = VERIFIED`、`008FR2 = VERIFIED`、`008G = VERIFIED`，且`008G3 = VERIFIED`（2026-08-27）：008F整屏复审、累计自动门及当时正式Windows累计GUI清单均已通过。用户确认发布清单全部通过；未登记截图、重复次数、实际DPI或逐尺寸日志。该历史登记形成时集成仍未完成，不得合并或发布。当前 C4状态见下方006D登记。

- `IMPL-QTQUICK-TIMELINE-SINGLE-RENDERER-C4 = VERIFIED`（2026-09-02，`DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`）：当前唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`；旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 均不存在。`005H` 正式 Windows GUI evidence保持`VERIFIED`；`006B`已删除 C4 专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。`006C` Normal run=`5ecb63214413409aa574ecd36682577e`、Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`，两次均为`embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期均为`initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无`typed_failure`；File/Debug 技术元数据一致、`run_id`不同，`826dab3f...`不属于最终配对。`direct3d11`与`device_state=null`只是本次技术观察，不是硬件承诺、性能 SLA或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign已撤销，不构成当前门。本`VERIFIED`只表示 Qt Quick Timeline 单 renderer 原子切换、当前约定 GUI范围、清理和生产 RHI evidence闭合；不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance或发布完成。

- Foundation 既有设计状态：Accepted
- Desktop Workspace Redesign 正式接受登记：`REVIEW-DESIGN-DESKTOP-WORKSPACE-REDESIGN-006B = Accepted`。本登记只接受第 20 节的设计边界，不表示 splitter、布局偏好、动效或 linked A/V 视觉已经实现。
- Desktop Gradient 与 AI Reserved Shell 正式接受登记：`REVIEW-DESIGN-DESKTOP-GRADIENT-AI-SHELL-007B-ACCEPT = Accepted`。正式接受 007B、007B1、007B2 的 Product/ADR/Architecture 设计边界，不授权代码、测试或实现完成声明。
- 两个主操作渐变实现正式接受登记：`REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted`。仅接受 007C 的 QSS/契约测试子集；reserved shell 与 v2 codec 的当前实现已由`007D`/`007D1`标记为`VERIFIED`，不宣称真实 AI workflow、完整 `AIE-SC-041`、完整 Windows GUI或完整 Desktop UI 完成。
- 无障碍延期正式接受登记：`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`（2026-08-24）。该登记`SUPERSEDE`本文与006B/006L中无障碍专属实现和验收的当前效力为`DEFERRED`，不改变普通命令、现有快捷键、文本/IME安全、当前标签隔离、鼠标工作流或已有Qt属性。
- linked A/V 单卡重开正式接受登记：`REVIEW-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-REOPEN-006S = Accepted`（2026-08-25）。该登记复验006R，并以第20.6、20.6a、20.6b、20.7及20.9节的单lane、单card投影替代006B/006L的双member可见路线；底层两个Clip/Track与既有原子编辑owner不变。
- linked A/V 单卡契约修复正式接受登记：`REPAIR-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-006S1 = Accepted`（2026-08-25）。该登记显式重开`TE-REQ-026`–`028`，以整卡selection、固定Video pointer primary、link-derived Audio companion及binding-independent结构投影修复006S内部冲突；详见第20.6、20.7及20.10节。
- linked A/V 参考视觉返修状态：`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`（2026-08-26；状态返修`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-STATUS-008A1 = VERIFIED`）。008A的视觉决定保持不变；008A1状态返修已验证。该登记显式`REOPEN REVIEW-DESIGN-TIMELINE-LINKED-AV-HANDLES-WAVEFORM-006L`，并把第20.6a的视觉authority收口为14 logical-px全卡高edge hit lane与居中的4 x 30 logical-px grip；006L的10 logical-px lane、2px rail与4px短帽仅保留为被`SUPERSEDE`的历史，不再是当前规则。真实filmstrip/waveform、decoder/cache与媒体owner边界不变，006MR1R的编辑语义与无障碍`DEFERRED`边界不变。
- linked A/V 参考卡视觉实现状态：`IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B = VERIFIED`。当前源码与已登记测试已证明008A的单卡、14 logical-px全卡高edge hit lane、居中4 x 30 logical-px grip及状态矩阵已接入当前诚实placeholder；`REPAIR-IMPL-TIMELINE-ADJACENT-SEAM-HANDLE-DISAMBIGUATION-008H = VERIFIED`已修复相邻Clip接缝命中并完成人工复验；当前正式`movix` GUI范围已由`008G3 = VERIFIED`覆盖。真实filmstrip/waveform、decoder/cache与无障碍继续`DEFERRED`。该实现不新增pair resource state、第二resource feed、公共API、Project/schema或媒体owner。
- 主界面参考视觉设计正式接受登记：`DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C = Accepted`；`REVIEW-DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C1 = Accepted`（2026-08-26）；`REPAIR-DESIGN-DESKTOP-WORKSPACE-VISUAL-FREEDOM-008C2 = Accepted`（2026-08-27）。参考稿映射到当前真实Project tabs、Program Monitor、Settings/Export Dock、Timeline、StatusBar与静态AI reserved shell；保留`[Movix][菜单]`Compact Menu，不恢复QMenuBar或Main global toolbar。当前 Media Panel observation/Review 已接入；Effects/Transitions、Source Monitor、AI聊天及未实现工具/状态仍不物化，Strict Relink正式GUI验收为`DEFERRED`；008C2允许在唯一Qt Theme owner内演进private semantic tokens并跨真实Workspace区域调整presentation。`008B`继续为`VERIFIED`且用户结果不变；`008D`、`008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`保持`VERIFIED`局部检查点，不写成`Accepted`或完整Desktop UI/Product完成。当前固定Dark正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。008E2收口Export标题的icon-only返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，返回Program Settings不取消active Export；Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。`008F`、`008FR1`、`008FR2`、`008G`与`008G3`均为`VERIFIED`，整屏复审、累计自动门与当前`007E`、`008B`、`008D–008F`累计正式Windows GUI门已完成；当前没有新的Desktop UI实现门。无障碍、真实媒体能力和完整Product仍未完成。
- `CLOSEOUT-DESKTOP-WORKSPACE-CHROME-VISUALS-008D2 = VERIFIED`（2026-08-26）：008D实现与Windows人工验证已完成其登记范围；四文件闭集、`63 passed、0 skipped` Chrome/theme聚焦门、Workspace/Qt Application Entry自动证据及正式`movix`固定Dark runtime的尺寸验证详见第20.12.3节。本登记不接受Product场景或完整Desktop UI；当前累计Windows GUI范围另由`008G3 = VERIFIED`关闭，不登记截图路径。
- Settings 常驻与统一 pointer hard-stop 正式接受登记：`REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`（2026-08-25）。本登记替换 1280/1024 Dock 自动隐藏规则，接受 `>=1024` logical px 的 Dock visible-by-default、Program/Dock/AI 最小边界及统一 pointer hard-stop；Workspace splitter hard-stop与Settings常驻已由`007G`实施并经`007G1`复审，二者均为`VERIFIED`；`REPAIR-IMPL-DESKTOP-AI-SPLITTER-ADJACENT-BOUNDARY-007G2 = VERIFIED`只修复当前AI splitter相邻Dock边界，007G与007G1仍为`VERIFIED`而非`Accepted`；`007H`当前同轨水平 body move hard-stop也已`VERIFIED`，006MR1R trim hard-stop保持已接受事实。`REPAIR-DESIGN-TIMELINE-BODY-MOVE-HARD-STOP-SCOPE-007H0 = Accepted`拥有007H的既有范围，详见第20.11.3a节；完整`007E` Windows GUI矩阵现由`008G3 = VERIFIED`累计人工门关闭。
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
- 本文不修改Contract、schema、公共API、README或ADR；Theme Foundation、002A与Window Chrome A-D当前状态及证据记录在本文，Application Entry/Welcome Windows D 已按其 app Contract 收口；Recent、视觉/主题和完整平台验证仍按各自门推进。完整无障碍和`CKA-SC-001`已由`006N`标记为`DEFERRED`而非当前未关闭门；Linux和正式OS矩阵不因本次Windows证据完成而关闭。

本次状态收口记录已经完成的 Theme/QSS Foundation 实现及返修，并不把整个 Desktop UI、Window Chrome、Welcome 或 Product 场景写成完成。历史直接 Product 锚点包括 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 的 `NAV-001`、`NAV-002`、`VIS-003`、`VIS-004`，以及 [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) 的 `CKA-REQ-040`、`CKA-REQ-075`、`CKA-REQ-079`、`CKA-SC-010`；其中无障碍专属实现与验收已由`006N`标记为`DEFERRED`。004D 当前状态收口的直接 Product 锚点只取该 Commands 文档的 `CKA-REQ-008` 与 `CKA-REQ-045`。native zoom、DWM、Windows Snap、精确 Logo 位置、圆角和主工具栏取舍没有独立 PRD 编号，属于 Accepted Window Chrome Architecture 决定，不伪装成 PRD 或 Product 完成。Windows 是当前 Desktop 主验收平台；Linux 兼容属于未来统一平台门，本文不宣称 Linux 支持、跨平台完成或完整 Product 状态。

Foundation 设计长期 Product 锚点：

- [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)：`NAV-001` 至 `NAV-006`
- [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)：`WP-SC-001`、`WP-SC-002`
- [`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)：`CKA-REQ-012`继续拥有当前标签fresh隔离；`CKA-REQ-015`及键盘/焦点无障碍要求为`DEFERRED`历史材料
- [`PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md`](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)：`PPC-REQ-006`、`PPC-REQ-033`

本文只引用这些 ID，不复制 Product 需求矩阵。Product 场景仍以 Product 文档、Contract、代码和测试为真实来源；本文不宣称任何 `NAV`、`WP`、`CKA` 或 `PPC` 场景完成。

## 2. 目标与固定决定

### 2.1 目标

第一代 UI 应支持专业 NLE 的反复编辑工作：用户能在一个主窗口中识别当前工程、切换多个独立标签、定位 Media、Source/Program Monitor、Timeline、Inspector、任务状态和 Export 入口。鼠标断开后的完整keyboard-only主路径已由`006N`标记为`DEFERRED`，不再是当前Foundation实现或验收门。

### 2.2 固定决定

1. 使用标准 Qt Widgets 构建原生桌面结构。
2. `SUPERSEDE` 本文原先的全局“No QML”规则，仅在受限的 Timeline 专用渲染叶子范围内替换为 Qt Quick；Workspace 壳、普通控件、Monitor、Inspector、Export、Diagnostics 及其他桌面 UI 仍使用 Qt Widgets。该例外受 [Timeline Rendering Architecture](MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 与 [ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md) 约束；009B形成时不构成正式 Timeline 产品路径或公共 QML 边界，当前 C4唯一 production route及其证据由006D登记。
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
| Qt | `QWindow` move/resize、`QPalette`、QSS、Widgets 和未来重开后的 accessibility adapter | Product/Contract 语义和 Project truth |
| Product/Contract | enabled、disabled reason、dirty、task、warning/error；键盘和辅助技术语义仅在`006N`重开后恢复为当前门 | 视觉 token 和品牌色 |
| Movix | 黑曜石 neutral、受限品牌 / 真实 AI 身份来源语义、Timeline/Monitor/Inspector domain token | 第二套全局颜色、第二 Theme owner、普通操作或状态语义 |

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

`Workspace`、每标签 `ProjectSession`、Preview/Export runtime、history、Project revision 和命令语义继续由 `movix.app` 及其 [Workspace lifecycle / command Contract](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 拥有。长期 composition 继续服从已接受的 [Workspace composition architecture](MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md)。`WorkspaceWindow`、QWidget、QAction、Timeline Qt Quick adapter、ViewModel以及历史 QGraphicsItem 只投影状态或产生 intent，不成为业务真相。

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

当前布局按用户 2026-10-22 提供的剪映参考收敛为「左侧功能库 + 中央播放器 + 右侧属性 + 下方时间线」：

```text
WorkspaceWindow
├── Window Chrome / Project tabs
├── Horizontal splitter
│   ├── Feature Library（全高）
│   │   ├── 横排素材 / 音频 / 文本 / 字幕 / 转场 / 特效 / 调色
│   │   └── 当前素材面板，或搜索 + 分类 + 自适应卡片网格
│   ├── Assistant 侧边栏（默认隐藏；助手嵌入时占最左全高列）
│   └── Vertical splitter
│       ├── Central player + 单一 Inspector/Export Dock
│       └── Timeline
└── StatusBar
```

所有尺寸档默认只显示一个中央监看画面；Source/Program 由显式切换控件切换，不再在宽窗口自动并排。
功能库默认宽度比例为 28%，已有有效的用户 splitter 偏好仍优先；窄面板横向滚动标签、隐藏分类侧栏并保留完整卡片，
不缩小字体。卡片网格按当前宽度换行并纵向滚动。

`_WorkspaceLibrary` 只拥有每标签的导航、搜索、分类与卡片选择，是 Qt presentation；卡片仅描述已经实现的能力。
素材页继续嵌入唯一的 `_WorkspaceMediaPanelRuntime`；音频页提供真实导入和混音入口，不展示不存在的在线音频目录。
点击转场、特效、字幕、文本或调色卡片属于**浏览**：只定位既有 Inspector；选卡、搜索、切分类与筛选都不写入
Project/history/dirty/revision。特效与图文卡片另有**显式添加按钮**，并支持拖放；转场拖到接缝或使用 Inspector Apply，均经原有 fresh
admission。Transform/Opacity、关键帧、效果与校色控件由 Preview 保留信号/投影所有权，但物理布局移至唯一的右侧 Inspector。
Inspector 内按节目设置、视频变换、不透明度、关键帧、特效、调色、音频、转场、字幕、图文与示波器职责分为独立属性页；视频变换与不透明度共用一页。任一时刻只展示一页，分别滚动，不再把全部编辑器串在同一表单内。功能库导航与 Timeline Clip/cue/图文选择定位对应页，也可使用属性页选择器切换。每标签只保存页面导航状态；不新增 selection、draft、command 或 history owner，普通数据刷新不抢走当前属性页。

页面选择器自 2026-10-26 起是可键盘操作、可横向滚动的分类行（`movix-inspector-category-*`），并按当前选择只显示适用分类：无选择与多选保留节目、转场、字幕、图文与示波器，单个视频片段显示全部，单个音频片段显示音频与通用项，并由 `movix-inspector-context` 用一句说明当前上下文。对象级分类不可用时若被功能库等真实入口请求，该分类会临时出现并标记 `inspectorUnavailable`，页面保留自身空态文案；这仍是同一个 Inspector 与同一份选择投影，不建立平行选择状态，切换分类也不修改工程。
切换功能标签、搜索、选择卡片不改变 Project/history/dirty/revision，不增加 Project 字段、公共 API 或第二命令路线。

浏览与添加是两种不同的用户意图，库内不把浏览变成写入：

- 库内显式添加按钮只在卡片确实对应“向单一合法目标添加一个对象”
  的能力上出现：特效 Crop/Blur/Sharpen 与 图文 Title/Lower Third/Shape。它的标签复用所属编辑器同一入口的名称
  （`Add Crop` / `Add title` 等），激活时调用该编辑器既有的添加控件，因此一次激活仍是既有的一次事务，不新增
  私有编辑路线、目标解析或第二 Project/history owner。
- 无合法目标时卡片区显示可操作反馈（特效要求当前选中一个视频 Clip，图文要求已存在图文轨），且不写入任何状态。
- 图文创建成功后新对象成为 Inspector 当前选中对象；后续参数编辑与 Apply 作用于新对象，不回落到之前的对象。
- 转场卡片支持拖到两个相邻视频片段接缝，释放后仍检查 handles 与 fresh admission；也保留 Inspector 内显式确认，
  不套用特效的单片段添加规则。素材导入、音频混音、字幕、调色与示波器等浏览型卡片同样只有定位入口，不出现
  空按钮或既有能力之外的假入口。
- 同一意图的重复投递（双重 signal、同一事件循环内的迟到回调）只提交一次；重复刷新、切分类与再次浏览不产生写入。

拖放是独立于单击浏览的显式意图：特效落在 Clip 上并归属该 Clip，不新增特效轨；文本按落点时间进入图文轨，
在新轨区域释放时建轨与创建对象是一笔编辑。Workspace 解析目标并调用既有命令/admission，功能库不成为 Project writer。
浮动卡片、拖动阈值与底部自动滚动复用媒体拖放机制；目标身份和 revision 在手势期间受保护。
规则与回归入口见 [交互审计 §7.2](../product/DESKTOP_EDITING_INTERACTION_AUDIT.md#72-功能库区分浏览与添加)。

卡片几何与拖动反馈（2026-11-02）：每张卡片是一个 16:9 画面框（112×63 逻辑像素，网格单元 120×96）
加下方名称行，尺寸与比例按逻辑像素与窗口宽度自适应，不复制参考录屏的 4K 绝对坐标；画面框内的符号
只表达该工具对本帧做了什么，不声称是用户自己的渲染缩略图，也不是会员/下载/商城入口。
拖动期间库的指针形状与提示行只镜像当前**真实**目标状态（可放置 / 不可放置），手势结束、取消或拒绝后
立即回到静息提示与默认指针；提示行不预表提交结果，也不在失败后保留上一次的承诺。
效果条与转场块的绘制、选中与窄块命中规则由 [Effects Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#时间线特效与转场覆盖条) 拥有。

本节的当前布局替代 §20 中历史批次的「左侧竖栏」和「宽窗口 Source/Program 并排」几何要求；其他 owner、splitter 偏好、
Inspector/Export 互斥、最小尺寸与安全边界保持有效。对应产品结果见 Desktop Requirements 的 NAV-003。

Timeline 工具区（`movix-timeline-tools`）在一个标题行内按四组排列，组间用分隔条区分：
`撤销/重做` → `在播放头处分割/删除片段/复制/粘贴/创建副本` → `缩小/缩放滑块/放大/适配序列/适配选择` → `吸附/切刀模式`。
复制/粘贴/副本入口复用与分割/删除相同的显式焦点转交及既有 QAction/Router；Paste 仍要求显式 Media target，不猜测目标轨。缩放滑块消费 adapter 现有手动倍率范围与 exact viewport proposal，展示 accepted 倍率，拒绝立即恢复；不建立第二缩放状态。保留原快捷键，并补 Ctrl+±（含 Ctrl+=）、Ctrl+Shift+Z 和 Timeline 内 Backspace；输入框保留自身按键语义。
编辑动作与视野动作分属不同组；`吸附`/`切刀`是会话内模式开关，`分割`/`删除`是一次性命令，两者在名称、图标、
checked 状态与 tooltip 上都不混用。工具区宽度由实际按钮与分隔条求和得出，不靠固定魔术数，也不提高窗口最小尺寸。

分割与删除入口复用自己的 `EDIT_SPLIT` / `EDIT_DELETE` `QAction`、enabled/reason 投影和唯一 Command Router，
不新增私有编辑路线：

- 显式点击这两个按钮即建立 Timeline 命令语境：激活先把键盘焦点移入 Timeline（与点击编辑画布等价），
  再以 fresh target 分派同一 `QAction`；因此用户无需先点击标尺（那会改变播放头）。播放头与 Timeline selection
  不被这一步改写。
- 这两个入口的 enabled 投影忽略“输入归属在别处”这类仅表示焦点的原因（`focus_outside_scope`、
  `text_input_active`），因为激活本身转移该归属；选择、可分割性、modal、IME、拖拽与保存中等原因继续如实投影
  为 disabled 并显示 reason，锁定轨、片段边界与转场等结构冲突仍由领域按既有规则拒绝（拒绝时零副作用，
  入口本身不假装不可达）。
- 既有视野/历史工具按钮维持原规则：仍按当前焦点投影 enabled 并显示 reason feedback。统一全部工具按钮的
  语境建立规则不在本轮范围。
- 文本或 IME 输入仍优先：输入框内的 Delete、Space、Ctrl+Z 与输入法组合不被 Timeline 命令抢走；
  从一个正在编辑的字段点击工具按钮时，该字段先按自己的提交边界处理，命令再以 fresh revision 分派。

属性编辑器的提交/取消边界按“何时生效、何时撤销”统一，规则表与逐域清单由
[基础剪辑交互调查 §7](../product/DESKTOP_EDITING_INTERACTION_AUDIT.md#7-实施状态与属性提交规则已实施) 拥有。
本节只固定交互层不变量：单值编辑在结束一次有效编辑时提交一次（Enter 与随后失焦不得重复事务）；
组合与多行编辑保留显式 Apply 并显示未提交状态；普通重复投影不覆盖正在编辑的草稿，真实对象/revision 变化
丢弃旧草稿；Reset、删除与结构修改保持自身语义，不与数值自动提交混算。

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
| Timeline | 轨道、标尺、playhead、selection、编辑 intent | Core/editor ViewModel + 私有 Qt Quick adapter/container | 当前 leaf 只消费 projection并产生 intent；历史 QGraphicsItem 不拥有 Project |
| Inspector / Export dock | 当前 selection、Program Settings、属性，或 Export 参数/进度/恢复 | 当前标签 session/runtime + Workspace global lease | Inspector 与 Export 共享唯一右侧 Secondary Tool Dock，通过 tab/工具域切换；不同时展开 |
| Status | dirty、pending、warning、error、后台任务摘要 | Workspace + per-tab runtime projection | 不抢焦点，不把后台结果冒充当前结果 |
| Export | Export 参数、进度、Cancel、Retry、结果和 Open Output | per-tab Export + Workspace global lease | 任务标记 origin tab，遵守单 active Export 边界 |

### 4.3 QSplitter 与响应规则

布局结构和稳定尺寸由 Qt layout/code 拥有，QSS 不改变 splitter topology。所有尺寸使用 logical pixels、Qt layout stretch、minimum/maximum 和 style metrics，不使用物理像素假设。

| 视口 | 规则 |
| --- | --- |
| 1280x720，100% DPI | shared titlebar/project tabs 合计保持紧凑；不保留 Main global toolbar；Media lane 可收缩到约 220 logical px；Source/Program 使用切换视图；Secondary Tool Dock 默认可见并在内部滚动；Timeline 是主要工作面，不能被 Inspector/Export 挤掉。 |
| 1920x1080，100% DPI | shared titlebar/project tabs 保持紧凑；不保留 Main global toolbar；Media lane 约 260–300 logical px；Source/Program 并排并保持独立标题和 transport；Inspector/Export 共享唯一右侧 Secondary Tool Dock，通过 tab/工具域切换；Timeline 位于中央下方，默认占中央高度 45%–55%，可由 `QSplitter` 调整。 |
| 100%–200% DPI | 所有控件尺寸按 logical pixel 与 `QStyle` metric 放大；文字不依赖固定物理像素；Tab 顺序和可见区域不因缩放而消失。 |
| 更窄或更矮窗口 | 依次折叠 Inspector、Media 辅助列和次要工具栏；不得隐藏当前工程、当前目标、Timeline 或任务错误；不得自动创建第二窗口。 |

共同规则：StatusBar 始终显示关键错误、pending 和任务摘要，不随 Dock 页面切换或用户手动折叠消失。响应判断基于 logical viewport 和 layout 约束，不依赖物理像素。当前支持的 `>=1024` logical px 桌面宽度保持 Secondary Tool Dock 可见；只有用户明确折叠才改变其 View topology，不改变 Project、Workspace、history、selection、playhead、Preview、Export 或 revision 真相。

`2026-10-02` 参考稿布局返修（应产品要求靠近剪映的工作区构图与中性灰色）。本节记录当前运行时事实；本节
的顶部结构取代 `4.1` 两份旧线框图中「Media、Source、Program 与 Secondary Dock 同处上层横向
splitter」的描述，两份 ASCII 线框保留为形成时的历史。本次改动不改 Region owner、命令 identity 或
Project/history/revision：

- 左侧全高列：`movix-media-reserved-shell` 位于外层横向 `movix-workspace-column-splitter`，
  与 `movix-workspace-root-splitter`（依旧竖直，仍然拥有 upper/timeline 比例）同高；因此 Timeline
  只占用主列宽度，左侧 Media 列到底。同一列 splitter 的第一个 pane
  （`movix-assistant-sidebar`）是助手嵌入位置，默认隐藏；隐藏时它不占宽度、不接收指针。
  上层 `movix-workspace-upper-splitter` 为两个 pane（Program / Dock）。
  `_WorkspaceLayout` 只暴露一个 `(media, program, dock)` 几何元组：`_layout_sizes()` /
  `_set_layout_sizes()` 同时写入两个 splitter，`_available_upper_width()` 返回
  media/program/dock 的合计可用宽度；助手列（存在时）与该列多出的分隔条先从可用宽度中扣除，
  因此既有 hard-stop、dock 目标尺寸、`media_ratio`/`dock_ratio`/`root_ratio` 与 preference
  round-trip 语义不变；`media` handle 为 `movix-workspace-media-handle`（column splitter
  handle 2），`assistant` handle 为 `movix-workspace-assistant-handle`（handle 1），dock handle
  仍属 upper splitter。左侧列在每个 size class 都保留，不自动隐藏。
- 左侧 Activity rail：作为唯一左侧 `movix-media-reserved-shell` 内部的一列新增
  `movix-workspace-rail`；rail 只列出当前真实存在的工作区 section（`素材` / `源监视器` /
  `节目监视器`），不物化音频、文本、特效、转场、字幕、滤镜等未实现工具，不新增命令、
  `CommandId` 或第二 owner。选中态为 session-only presentation，`源`/`节目` 复用既有
  `show_source_monitor()` / `show_program_monitor()` 切换中央 monitor，不改变 monitor 语义。
  MEDIUM/WIDE 显示图标+文字，COMPACT（<1152 logical px）收为 36px 图标列。
- 标题栏导出面：在 shared Window Chrome 右侧新增一个 `Export` 按钮，只复用既有
  `CommandId.EXPORT_OPEN_PANEL` 与同一个 `QAction`，不新建 `QAction`、不直接启动 Export、
  不消费受限品牌渐变（使用通用 `accent`）。
- 标题栏保存状态：新增仅显示真实 saved/dirty 的 `movix-window-save-status`，
  `has_project=False` 时隐藏；由于当前没有自动保存，不呈现“自动保存”字样。
- 首次布局顺序：页面 `Resize` 现在同步投影列尺寸（先前经 0ms 定时器），保证 Timeline 首次
  render 使用的是已定型的编辑画布宽度，而不是 QSplitter 的 hint 初始分布；否则默认 viewport
  会按一个即时宽度锁定约 300s 跨度。

上述四项均通过唯一 `tokens.json` + `movix.qss` 投影，不新增第二 Theme/icon/translation owner，
不改变 `_QtSemanticThemeOwner` 不变量；新增 rail 图标由唯一私有 `_workspace_icons.py` 绘制。
`tests/ui/conftest.py` 增加一个 autouse fixture，把 workspace layout preference scope 绑定到每个
测试自己的临时文件；此前未绑定该 scope 的 UI 测试会读取开发者真实的 `Movix.ini`，现在不再依赖
本机保存的 splitter ratio。

#### 4.3.0a 助手按需呈现（2026-11-17）

2026-11-17 起，长期占用 Upper splitter 最右侧的 `movix-ai-reserved-shell` 与 `36px` rail
整体退役，其 `(media, program, dock, ai)` 几何、折叠/展开动画、Export 临时收起和
`ai_ratio`/`ai_manual_collapsed`/`ai_last_visible_ratio` 偏好同批删除（布局偏好推进为 v5）。
替代物是唯一私有 `_workspace_assistant.py`，它只有一个内容实例和两种呈现，不创建第二
assistant owner、第二个 Theme、translator、通用 Dock 系统或 AI 状态 owner：

| 用户结果 | 当前实现 |
| --- | --- |
| 默认收起 | 右侧不再为 AI 预留面板或 rail。编辑区内只有一个可拖动的悬浮入口 `movix-assistant-entry`（`40×40` 圆形按钮，默认贴工作区左下）：它是 tab page 的唯一子控件入口，不是透明覆盖层，按钮矩形外的素材卡片、滚动条、Timeline、分隔条与拖放目标照常接收指针。Timeline renderer 是 `QWidget.createWindowContainer` 的 `QQuickView` 原生子窗口，普通 Qt 子控件永远绘制在其下方并会把指针交给它，因此入口自身是**原生子窗口**（`WA_NativeWindow`，仍是 page 的子控件，不新增窗口、不是 second entry）：只有同类原生窗口之间的 `raise_()` 才有意义，按下也才获得 OS 级鼠标捕获。入口在布局投影、标签激活、Timeline 原生表面新增/移除/显示后重新钳制；按钮仍只占自身 `40×40`，Timeline 矩形是硬边界，按钮可停留在完整 Media 列（包括其下半部），不会进入或被 Timeline 覆盖。位置只属当前会话，窗口缩放、Timeline 高度变化或布局切换后仍完整可见、可点击。 |
| 点击与拖动 | 使用 Qt 拖动阈值区分两种手势：未超过阈值的按下/释放是点击，用于打开或激活助手；越过阈值的拖动只移动按钮，释放不会打开助手，也不会产生第二次点击。一次按下到释放之间，入口安装**自身的有界 application 级捕获**（不做 Workspace 级状态猜测）：平台若把 move/release 交给其他表面，捕获仍把该手势完成在按钮上，并在按钮自身窗口正常收到事件时直接放行；捕获在 release、Escape、应用失活、page 隐藏、外部按下或丢失按位状态时立即移除，因此按钮不会停在 pressed/dragging。Escape 在 `ShortcutOverride` 与 `KeyPress` 两阶段都归该手势，不会顺带触发其他 Workspace 快捷键。入口保留 tooltip、status tip、可访问名称、键盘焦点与 Space/Enter 激活。 |
| 独立浮窗 | 首次点击在入口旁打开 `movix-assistant-window`（限制在工作区窗口内）：非模态、可拖动（面板头部是拖动面）、由 `movix-assistant-size-grip` 调整大小，最小 `360×420`。外层由顶层窗口自身绘制：`WA_TranslucentBackground` + 唯一 `PE_Widget` QSS 投影给出单圈 `1px` 边框与 `8px` 圆角，窗口外四角真实透明；面板 header 只在浮窗呈现时圆化自身顶角，resize row 圆化底角，因此内部 header/body/footer 不会露出矩形背景角，也没有第二道描边。body 的通用 `QScrollArea` 边框已移除。 |
| 左侧嵌入 | 同一面板实例移入 `movix-assistant-sidebar`：它是 column splitter 最左、全高的一列，位于素材/功能库左侧，不覆盖 Program Monitor、Inspector 或 Timeline；`movix-workspace-assistant-handle` 可调整宽度（会话内 `240–420`）。 |
| 返回浮窗/收起 | 嵌入状态提供 `Window` 与收起；浮窗关闭只收起助手，不关闭 Workspace，不丢弃草稿。切换呈现复用同一实例，因此草稿、滚动位置与控件状态保持。 |
| 窄窗口回退 | 嵌入需要同时容纳助手 `240` 与 Media `196`/Program `480`/Dock `360` 的 Accepted minimum（另加两个 column handle 与 Dock handle；Dock 折叠时为 `0`）。点击侧边栏时先按同一预算尝试扩大 Workspace 顶层窗口；有可用屏幕空间就自动扩宽并嵌入，不挤压主编辑控件。系统屏幕或最大化状态无法扩展时，同一面板保持浮窗且不弹出阻塞提示；空间恢复后再嵌入。`assistant_presented()` 报告真实呈现，`requested` 状态不得当作结果展示。 |
| 生命周期 | 每个工程标签拥有自己的助手面板、浮窗与其入口（`page` 的子控件/子窗口）。切换标签只隐藏非当前标签的浮窗与入口，不显示其他标签内容；关闭标签随 `page` 销毁浮窗，不留孤立窗口或回调。 |

助手内容按“阅读区 + 固定输入区”组织：聊天、分析、候选审阅与展开的数据说明位于
可滚动阅读区；输入区保留素材范围、草稿、简短发送摘要和 Send/Stop/Retry。分析画面、
粗剪、建议剪辑复用既有三个显式入口，宽浮窗横排，窄侧边栏分行；数据与授权按钮在窄栏
另行放置，不抬高侧边栏的 Accepted minimum。完整字段、endpoint、Retry 冻结范围等说明
通过“数据与授权”展开，仍可在发送前完整阅读；此展开操作本身不授权或发送数据。
有对话消息后收起开场引导与写作建议，阅读空间优先用于回复与审阅。

剪辑模式（2026-11-23）在 header 增加唯一 `movix-assistant-mode`（Chat/Edit），因此
不占用输入区高度：`360×420` 浮窗的阅读区仍保持原有下限，审阅与阶段文本在阅读区内
滚动、草稿与 Send 常驻。Edit 模式下 Send 变为“发起剪辑”，先打开同一阅读区内的
任务审阅（目标、授权、要求、实际发送文本、图像披露或“仅按元数据”说明），确认后
由 `movix.app._ai_edit_task` 的阶段线上报抽帧分析、生成候选、候选就绪、已应用、
失败、取消与 stale；候选的 Preview/Apply 仍属于既有候选面。旧分析画面/粗剪/建议剪辑
入口在剪辑任务拥有本标签候选期间禁用，避免与任务竞争同一候选。

AI 会话、授权素材上下文、视觉分析与候选执行边界分别由既有 app owner/领域 Contract
拥有，呈现层不新增执行或持久化 owner；草稿、呈现模式与嵌入宽度保持会话内状态。
当前能力以 [PROJECT_CONTEXT](../PROJECT_CONTEXT.md) 的 AI 条目及
[候选 Contract](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md) 为准。
静态文案沿用唯一 Qt i18n 路径，样式只消费既有 semantic token；布局回归见
`tests/ui/test_qt_workspace_assistant_composer_semantic.py`，呈现与生命周期回归见
`tests/ui/test_qt_workspace_assistant_semantic.py`。

### 4.3.1 内置任务布局（2026-11-01）

Product `WS-001` 已锁定“首次 P1 采用受控 Dock 与内置工作区预设，不承诺任意多窗口
topology”，并明确用户自定义范围由 P1 详细需求决定。当前实现只交付**内置**任务布局，
不建立用户自定义布局、任意 Dock、浮动窗口或第二持久化系统。

- owner：唯一 `_WorkspaceLayout` 拥有布局比例投影；唯一 application-private
  `_WorkspaceLayoutPreferences`（v5）拥有当前布局 identity 与既有 splitter 比例。
  Project、history、dirty、selection、playhead、任务与导出事实都不参与。
- 预设：`edit` 是既有默认（不写死比例，沿用 size-class 默认）、`color`、`audio`、
  `delivery`。每个预设只调整同一组 Media / Program / Dock / Timeline 面板比例并确保
  Dock 可见；不新增 Panel、不隐藏任务、不改 Program/Sequence、不清选择或播放头。
- 入口：Product Menu 的 `Workspace` 子菜单（四个可勾选内置布局 + `Restore Default
  Layout`）。没有新增快捷键。切换对当前窗口所有标签生效；新增标签沿用持久 identity 与比例。
- 持久化：唯一当前形状是 v5（`version`/`root`/`upper.dock`/`upper.media`/
  `task_layout`），它同时是唯一 reader 与 writer。已退役的 v2/v3/v4、未知版本、额外或缺失
  key、损坏 JSON 与非法 ratio 都不是 migration input：读取安全回落到尺寸档默认，不迁移、
  不回写、不清除原记录，也不阻止工程打开。未知/损坏 `task_layout` identity 同样回落 `edit`；
  写入失败沿用既有“恢复旧值并保留会话内结果”的政策。
- 用户手动拖动 splitter 后仍保留所选布局 identity，比例以用户拖动为准（不新增
  “custom”第五状态）；再次选择预设或恢复默认会重新投影该预设比例。切换布局不写
  Project、不造成 dirty、不改变任务。物理窗口 DPI 与真实鼠标拖动仍按环境边界记录。

### 4.4 控件布局、收缩与内容可达性

当前尺寸下限（2026-10-22）：按用户授权，主窗口最小为 `1200×720` logical px，
展开的属性 Dock 最小宽度为 `360`，默认宽度为 `380`。本条取代本文旧批次中的
`1024×680` 窗口与 `280` Dock 下限；旧尺寸的人工记录只描述当时验证范围。
Media `196`、Program `480`、Dock `360` 及 splitter 的 owner 和折叠规则不变；助手侧边栏
额外要求 `240`，另加两个 column handle 与 Dock handle（Dock 折叠时为 `0`），因此展开 Dock 时
嵌入需要页面宽度至少 `1300` logical px。助手是按需呈现：当前列布局无法在不挤压上述
minimum 的前提下容纳它时，助手改以浮窗呈现并在面板内给出 i18n 回退说明（见 `4.3.0a`）；
悬浮入口是浮在编辑区之上的唯一例外控件，不参与该最小宽度预算，也不得引入覆盖编辑区的
透明层。
特效属性采用分行操作、按当前效果显示参数标签、带标签的遮罩表单和纵向滚动，
不以忽略按钮最小宽度来容纳文字。中英文与放大字体的控件可达性由
`tests/ui/test_qt_context_inspector.py` 经真实 Workspace 控件验证。

所有当前 Qt 面板、工具栏和对话框遵守以下共同规则。其目标是满足
`VIS-003` 与 `PM-REQ-007` 的可用性，不改变 Region、命令、Theme、布局偏好或
Project owner；尺寸档与明确折叠行为继续由 `_WorkspaceLayout` 拥有。

- 普通控件由 Qt layout 分配独立区域；非浮层控件不得重叠或越出容器。
  顶层允许的最小尺寸必须容纳内层尺寸约束；不得同时允许父容器收缩、又给子区域
  设置不可满足的固定尺寸。画面等弹性内容先收缩，图片按最终显示控件的
  `contentsRect` 等比缩放，既有 pixmap 不得反向抬高布局最小尺寸。
- 几何预算包括布局 margin、spacing、字体、QStyle metric 和 QSS border/padding。
  稳定外部尺寸由代码/layout 拥有；QSS 不为同一控件重复指定冲突的外部尺寸。
- Preview 右侧 Dock 区域始终只有一条可见且可拖动的分隔条（`movix-workspace-upper-handle`）。
  Dock 折叠时该边界仍可拖动以重新展开同一 Dock，不引入第二边界或第二 Dock。
- 一行放不下时使用明确的分行、滚动或既有视图切换。不得靠控件重叠、静默裁切
  操作区、隐藏错误或压缩静态按钮文字使布局表面成立。响应阈值从实际控件需求
  推导，缩小与恢复不得改变 selection、source patch、transport 或工程状态。
- Monitor 的播放、逐帧、范围和放置按钮必须在画面下方直接可见，不纳入面板级
  滚动区。宽度不足时按功能分组换行；高度不足时保留实际操作区和最小预览高度，
  splitter 的收缩边界包括标题、换行文字和操作区的实际高度需求。
- 动态映射、多流选择、长提示与错误参与布局；数量或文字增长时内容仍可经滚动
  到达。ScrollArea 必须管理真实内容尺寸，键盘焦点与鼠标都能到达其中的操作。
  Source 的轨道目标与多音频选择各自使用有界单行横向列表；溢出只在该列表内
  滚动，不推动常用操作进入滚动区，也不按条目数量无限抬高 Monitor 最小高度。
- Timeline 编辑画布、媒体卡片网格继续使用其既有坐标、viewport 和滚动 owner；
  状态浮层、菜单与拖放预览允许显式覆盖。这些范围须保持有界几何、裁切与命中
  规则，不作为普通表单控件的重叠例外。

回归按真实 pane 尺寸检查 containment、非浮层的区域相交、显示图像尺寸、控件
可达性与状态不变；不能只以顶层窗口的 `1024/1280/1920` 宽度推断内部空间。
至少覆盖内容加载后连续缩小至 splitter hard-stop、恢复、Source/Program 切换、
Settings/Export 切换、多音频流和长提示。采用既有语义 Driver 产生真实控件 intent。

正式 GUI 复验：从 `movix tests/fixtures/media/linked_av_project.movix.json` 加载多流素材，
分别在 `1920x1080`、`1280x720`、`1024x680` 下拖动 Media/Dock/root 分隔条至边界并恢复；
检查筛选栏分行、Source 常用按钮始终可见、映射/多音频横向溢出与选择、Program
画面/时间码、Export
滚动与错误文字，以及 Timeline 工具按钮完整可见。检查焦点滚动、鼠标命中、
100%/125%/150%/200% DPI 与控制台 traceback。自动 offscreen 证据不关闭本清单，
正式窗口验收待用户经正式入口确认。

## 5. 视觉方向与 token 成熟度

### 5.1 方向

第一代采用黑曜石中性底色，降低长时间编辑视觉噪声；紫罗兰/紫色作为通用交互主色；受限 Movix 品牌渐变保持既有紫—品红系，但以克制、低饱和的小面积表达，不铺满 surface。高饱和色只占少量界面面积，不把所有 surface 染成紫色或深色。受限 Movix 品牌 / 真实 AI 身份来源语义不是全局 Spectrum token，也不是通用操作或状态色；007B 只为两个明确真实操作保留例外。

### 5.1a REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I Accepted

`REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I = Accepted` 正式
`REOPEN` 旧 Welcome-only gradient exception，并
`SUPERSEDE Welcome-only gradient exception WITH restricted Movix brand / real-AI identity semantic`。
完整 authority、失败/取消/降级/隐私矩阵由 [ADR-0005](../adr/0005-spectrum-visual-and-fluent-window-behavior-authority.md)
第 3.1 节拥有；本节只登记 Workspace/Theme 的消费边界。

| 区域 | 消费边界 |
| --- | --- |
| Welcome New/Open | 当前生产 consumer，继续消费既有五段品牌 ramp 与独立 2px focus cue。 |
| Shared Chrome brand slot | 已实现的当前生产 consumer 为静态、非交互的 16px Movix mark；它不是 Window Chrome 背景、胶囊、glow 或通用品牌填充，也不物化 shine、渐变背景或临时 Logo。 |
| `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` | 已实现的当前生产 consumer；真实主操作只消费受限五段渐变与固定 QSS 矩阵。 |
| `CommandId.EXPORT_START` | 已实现的当前生产 consumer；真实主操作只消费受限五段渐变与固定 QSS 矩阵。 |
| Movix AI reserved shell | 已由 2026-11-17 的助手按需呈现取代（见 `4.3.0a`）；该静态 shell、`36px` rail 与 reserved-only 路线不再存在。 |
| 未来真实 AI workflow | 仍为 FRONTIER；将来只在该助手边界内接入真实执行，不恢复 reserved-only 路线。 |
| 页面、通用 action 与专业状态区 | 除 `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START` 两个已实现的精确例外外，受限渐变不扩散到页面、其他普通 action 或专业状态；菜单、Save、其他 Export控制、transport、play、slider、tab selected、generic primary action、Monitor、Timeline、Clip、playhead、selection、linked cue、resource state 与 StatusBar 继续保持稳定 Spectrum 与各自语义。 |

真实 AI 执行仍是未物化条件槽：2026-11-17 起只允许已接受的助手入口、浮窗/侧边栏呈现、草稿与写作建议，发送保持 disabled；不得出现在线点、消息历史、typing/生成中状态、AI command、任务、provider 或网络状态，也不得出现 shortcut 或 `QAction`。该视觉决定不物化 AI workflow。渐变不能表达 focus、pending、success、warning、error、offline、changed、missing、stale、disabled 或 online；focus、错误与 resource state 保持独立 2px focus ring 和既有非颜色提示。相关装饰过渡在 reduced motion 下为 `0 ms`，不得 pulse、shine、hue rotation、循环或延迟 owner state。

007C 已实现固定 normal/hover/pressed/disabled/focus/reduced-motion QSS 矩阵：两个真实主操作只消费既有五段 brand ramp、既有 disabled semantic 与独立 focus ring，不新增 token、hex 或 generic selector。007B1 的 reserved shell 位置描述属于形成时历史；其 `36px` rail 与 reserved-only 路线已由 `4.3.0a` 取代。当前助手只消费既有 `panel`/`surface`/`divider`/`text_*`/`hover_overlay`/`pressed_overlay`/`focus_ring` token，不含 AI command、provider、网络或 Project 状态，也不创建第二 AI panel、`QAction`、`CommandId`、公共 API 或页面 stylesheet。

| 状态 | 007C 固定 QSS 结果 |
| --- | --- |
| normal | 既有五段 brand ramp 的静态正常呈现。 |
| hover | 同一五段 ramp 的既有 hover 投影，不改变 hit geometry。 |
| pressed | 同一五段 ramp 的既有 pressed 投影，不引入第二渐变或动画。 |
| disabled | 既有 disabled semantic 与诚实 disabled reason，不伪装可用。 |
| focus | 独立 `2px` focus ring；渐变不表达 focus，不改变布局。 |
| reduced-motion | 输出保持静态，装饰 transition 为 `0 ms`，不 pulse、shine、hue rotation 或循环。 |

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
| `window` | `#000000` |
| `surface` | `#202024` |
| `panel` | `#2A2A30` |
| `elevated` | `#383840` |
| `border` | `#4A4A54` |
| `divider` | `#34343C` |
| `text-primary` | `#F2F2F5` |
| `text-secondary` | `#C4C4CC` |
| `text-disabled` | `#7E7E88` |
| `accent-primary` | `#6555C6` |
| `accent-hover` | `#8879E8` |
| `accent-violet` | `#A78BFA` |
| `focus-ring` | `#A79AF2` |
| `success` | `#35C78A` |
| `warning` | `#CE9440` |
| `error` | `#FF5D73` |
| `playhead` | `#C4B5FD` |
| `timeline-background` | `#1E1E23` |
| `timeline-ruler` | `#2A2A30` |
| `timeline-grid` | `#3A3A44` |
| `thumbnail-placeholder` | `#303038` |

`2026-10-03` 视觉打磨（正文对比度、灰阶层级与强调色一致性）：把中性灰 ramp 拉开为可分辨的
四级明度（`window` 最深黑 → `surface` `#202024` → `panel` `#2A2A30` → `elevated` `#383840`），
Timeline 面板从 `panel` 分离为更深的 `timeline-background` `#1E1E23`，标尺带保持
`timeline-ruler` 面板灰 `#2A2A30`；`text-secondary` 提亮到 `#C4C4CC` 以提升面板内辅助信息
可读性，Preview diagnostics 与 Source 空状态放弃 `text-disabled` 改用 `text-secondary`；
`warning` 从高饱和亮黄降为柔和琥珀 `#CE9440`；Preview/Source 进度条滑块由白色 `text-primary`
统一为 `playhead` 紫色系，与 Timeline 播放指示同源；Media Panel 缩略图新增 `border` 描边
（选中态为 `accent`），未选中卡片在存在选中项时以不透明度降低视觉权重。`tokens.json` 仍是唯一
颜色真相，`_QtSemanticThemeOwner`、QSS placeholder、受限品牌 consumer 集合与独立 focus ring
等不变量不变；本表同步为当前运行时值。本表同时修正 `window` 先前记录的 `#1A1A1A` 漂移，与代码中
的 `#000000` 对齐。同轮把剩余的大面积纯黑 chrome 收敛为灰：Project tab 外的 page host
（新增私有 object name `movix-project-page-host`）与 `QTabWidget`/`::pane`、Monitor 分段控件、
Source stage、Workspace rail 分别改用 `panel`/`surface`；Preview/Source 进度条滑块背景改为透明
（避免全局 `QWidget` 黑底透出）并保留 `border` 灰色轨道。视频画布 letterbox 与窗口间隙仍保持
`window` 纯黑。后续同轮修正四类黑底/重叠：Source stage 帧在 resize 时重新 fit（`_video_label`
不再用 pixmap 尺寸参与布局），媒体卡片状态行、Source track target row 改为透明，`QSizeGrip`
改为透明；四类 workspace splitter handle 仍是 `window` 纯黑分隔 bar（保留 hover/pressed 的
accent 描边），未改成面板灰。

`2026-10-02` 配色返修（应产品要求参考剪映的中性灰暗色体系）：把黑曜石蓝调中性色
（`window`/`surface`/`panel`/`elevated`/`border`/`divider`/`text-*`/`timeline-*`）替换为等价的
中性灰 ramp，紫色品牌与交互色（`accent`/`accent-hover`/`accent-violet`/`focus-ring`/`brand_*`/
`selection`/`checked-overlay`/`linked-selection`/`playhead`）保持不变；`timeline_background`
与 Monitor/Timeline 面板底色统一收敛为素材面板同款灰黑色 `panel`（`#232323`），Preview 播放
视口在灰黑舞台中央呈现自适应画幅比例（默认 16:9）的纯黑方框（`#000000`），空白段（Gap）保持
干净纯黑方框且不展示文字占位符。`tokens.json` 仍是唯一颜色真相，单一 QSS 模板与
`_QtSemanticThemeOwner` 不变量不变；本表同步为当前运行时值。

`2026-10-01` 视觉返修（提交 `ui: refine purple rounded borderless editor controls`）：应产品要求
恢复紫色品牌体系，`accent`/`accent-hover`/`accent-violet`/`focus-ring`/`brand_*` 回到既定
紫—品红 ramp；只对 `selection`、`checked-overlay`、`video-clip` 等大面积填充降低饱和度，并把
`playhead` 收敛为同一紫色语义。`tokens.json` 仍是唯一颜色真相，`_QtSemanticThemeOwner`、受限
品牌 consumer 集合、五段 ramp 结构、单一 QSS 模板与独立 focus ring 等不变量保持不变；本表同步为
当前运行时值。`accent-violet` 字段名沿用既有 manifest schema。

同轮还收敛了控件形制：面板与普通/工具栏/图标按钮默认不使用可见外框，层级由背景、间距、
分隔线与选中背景表达；内部可编辑区域、弹窗/菜单、时间线 Clip 选中与拖拽、Preview 画布、状态提示
和键盘 focus 仍保留必要边界。圆角保持紧凑（内部控件 3–4px，Welcome 主行动 6px），不物化胶囊或
浮动卡片。Workspace 工具图标由唯一的私有 `_workspace_icons.py` 线性绘制，统一 18px 尺寸、
笔画重量与 2..16 光学中轴，Timeline 工具栏、Timeline 轨道头、Media Panel、Source Monitor、
Program Monitor 与左侧 rail 共用同一视觉语言；QML 轨道头不自行绘制图形，只按主题色向唯一的
`movix-timeline-icon` image provider 取同一 owner 的栅格。

`2026-10-01` 后续一轮（提交 `ui: refine workspace density and icon language`）：在不变更任何
Product/owner/语义的前提下收敛三处可见密度——Inspector（`Program Settings`）采用更紧凑的表单
行高与对齐列；Timeline 工具栏按 history/view/tool 三组插入 1px `divider` 分隔；Media Panel 的
语义状态徽标（placeholder 与 status）从 OS 彩色标准图标改为同一线性图标集的语义色版本，颜色仍由
唯一 QSS owner 通过 `mediaStatus` 属性提供，Widget 不写原始色值。这些均为私有 presentation
调整，不新增第二主题/图标/翻译 owner。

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
| Button | borderless surface/text；primary 只由 approved accent 表达；Welcome 与两个精确主操作是当前受限品牌语义 consumer | `QPushButton` + QSS selector + private focus overlay | command enabled/checked/disabled reason 来自 Product/Contract |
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

### 5.4.1 通用消息弹窗：开发接入规则

普通提示、确认和多选消息弹窗统一复用 `movix.ui.qt._message_dialog` 中的
`_MessageDialog` 与 `_DialogAction`；调用方提供已翻译的标题、正文、按钮和默认动作，
组件仅返回稳定动作 key，关闭或 Escape 返回 `None`。调用方负责映射业务取消结果、
continuation/stale 校验与命令提交；弹窗不拥有 Project、history 或 lifecycle。
组件统一深色主题、12px 圆角、模态边界、键盘焦点、标题拖动和长正文可达性。
后续同类弹窗不得另建独立样式或恢复 `QMessageBox` 路线。文件选择和带表单、
诊断或退出进度的专用对话框保留既有 owner，不将其复杂内容塞入消息组件。

该组件是 Qt 包内部复用入口，不从 `movix.ui.qt.__all__` 导出；仅由 Qt
presentation 调用，不进入 app、Core、Project JSON 或 editing history。
实现见 [`_message_dialog.py`](../../src/movix/ui/qt/_message_dialog.py)，
主题见 [`movix.qss`](../../src/movix/ui/qt/resources/theme/movix.qss)。

开发接入使用 `_MessageDialog.choose(parent, *, title, message, actions,
default, object_name="movix-message-dialog") -> str | None`：

| 参数 / 结果 | 接入规则 |
| --- | --- |
| `parent` | 所属窗口；模态边界为 `WindowModal`。 |
| `title`、`message` | 调用方使用既有 translator 翻译；正文为纯文本，可选择复制，长文仅正文滚动，按钮保持可见。 |
| `actions` | 非空的 `_DialogAction` tuple；每项 `key` 唯一且稳定，`label` 已翻译；`primary=True` 使用主题强调样式；`accept` 默认 `True`，取消动作设为 `False`。 |
| `default` | 必须匹配一个动作 key，决定初始焦点和 Enter 动作；破坏性确认默认取消，其他流程遵循各自 lifecycle 契约。 |
| `object_name` | 可选业务专属稳定名称，用于语义 Driver 定位；不另建样式。 |
| 返回值 | 点击按钮返回其 `key`，包括 `accept=False` 的取消按钮；Escape 或关闭返回 `None`。调用方必须处理两种取消路径，不以真值判断作为确认。 |

Qt 调用方接入示例（`self.tr` 使用该调用方既有翻译 context，文案须登记到 catalogue）：

```python
from movix.ui.qt._message_dialog import _DialogAction, _MessageDialog

choice = _MessageDialog.choose(
    self,
    title=self.tr("Set Main Track"),
    message=self.tr("Confirm the change?"),
    actions=(
        _DialogAction("cancel", self.tr("Cancel"), accept=False),
        _DialogAction("confirm", self.tr("Confirm"), primary=True),
    ),
    default="cancel",
    object_name="movix-set-main-track-confirmation",
)
if choice != "confirm":
    return
# 回到调用方既有 observation / stale 校验，再分发原业务命令。
```

`choose` 在结束后释放弹窗；调用方直接构造组件时负责自己的生命周期。
动作 key 不以翻译文字或按钮顺序推导；业务取消、路径覆盖、任务 choice 和
continuation 的映射仍由原调用方拥有。模态期间状态可能变化，确认后仍须经
既有 interaction publication 与目标有效性检查，不把弹窗确认当作提交授权快照。

当前生产接入点：`product_shell.py` 的主轨确认、dirty Close、任务关闭选择、
Project / Export 覆盖确认，以及 `_workspace_command_effect_executor.py` 的 About。
新增同类弹窗直接接入本组件；文件 picker、Settings 表单、Diagnostics 与 aggregate
Exit progress 继续按专用 owner 开发。

组件回归入口为 `tests/ui/test_qt_message_dialog.py`，覆盖多按钮、默认焦点、
Enter / Escape、长正文滚动和真实覆盖确认；主轨流程见
`tests/ui/test_qt_main_track_magnetic_semantic.py`，生命周期调用方见
`tests/ui/test_qt_workspace_window.py`。用既有 Qt semantic Driver 和真实输入验证，
不通过直接调用业务 handler 代替按钮 intent。正式 `movix` 的圆角、标题拖动和
DPI 复验仍按 §4.4 的人工验收边界执行，offscreen 回归不替代正式 GUI 验收。

### 5.4.2 结构化组件基础：唯一父组件与「布局即说明」（2026-12-04）

所有 Qt 面板、Inspector 页与对话框共用同一套结构组件，位于私有的
[`_ui_foundation.py`](../../src/movix/ui/qt/_ui_foundation.py)：

| 组件 | 职责 | 不拥有 |
| --- | --- | --- |
| `_UiMetrics` / `UI_METRICS` | 唯一 spacing、radius、控件高度、dialog 宽度标尺 | 主题颜色（仍由 token/QSS 拥有） |
| `_UiSurface` | 父组件：`role`（`panel`/`dock`/`inspector`/`dialog`/`page`）+ 可选 header + body + footer 三段结构 | Project、session、命令、可见文案 |
| `_UiSection` | 同一表面内的对齐分组；`title=None` 时只用间距表达层级 | 业务分组语义 |
| `_UiField` | 标签与控制同排对齐；`label_visible=False` 时标签只成为 accessible name 与 tooltip | 校验与提交边界 |
| `_UiEmptyState` | 无内容时的一句名词短语 + 至多一个解决动作 | 具体错误原因与恢复流程 |
| `_UiActionRow` | 唯一的 footer：次级动作在前，主动作最后 | 动作身份与启用条件 |
| `_UiDialog` | 唯一对话框框体：窗口标题承担标题、body 可滚动、`finish()` 生成共享 footer | accept/reject 的业务含义 |

固定规则：

1. **布局承担解释。** 组件不得自带说明句、引导段落或与窗口标题重复的标题；
   用户需要知道的事实以对齐的表单行、状态行或可见动作表达。
2. **不重复表述。** 同一文本不在标题栏、正文标题和辅助行中重复三次；
   可见标签是结构对齐元素，不是文案容器。
3. **动作用于表达下一步。** 缺少前置条件时给出禁用状态与具体原因，
   不用解释段落代替可点击的下一步。
4. 瞬时手势提示（拖放候选、拒绝原因）与错误/失败原因仍保留，因为它们
   描述当前真实状态，不属于装饰性说明。
5. 新组件接入本模块；不得为单个面板另建并行卡片/表单/对话框路线，
   也不得新建第二套间距常量。QSS 只提供 `[movixSurface=...]`、
   `[movixAction=...]` 与 `#movix-ui-*` 的视觉，不拥有结构。

助手面板的显式化设计（2026-12-04）：模式从下拉改为常显的三段选择（Chat / Edit /
Direct）并放在输入框正上方，输入框 placeholder、主动作文案、`Send:` 摘要第二行与
就绪状态都随模式变化；Analyze frames / Rough cut / Suggest edits 三个直接入口在
所有模式下常显（不可用时禁用并保留各自原因），不再按模式隐身；运行中的编辑任务
用 `Analyze › Generate › Apply` 三步条显示当前步骤，而不是用文字替换上一次状态；
审阅阶段的安全披露压到两条短句；候选面标题按真实状态取值（`not applied` /
`previewing` / `blocked` / `applied`），`Apply to timeline` 是唯一主操作，左侧是
Preview，右侧是 Reject/Regenerate/Retry；分析面的 `Confirm and analyze` 与设置面的
保存同样取主动作；双击语义（2026-12-04）：双击一律表示「把这个对象打开来编辑」。Timeline 卡片正文双击
选择该片段并把键盘焦点送进 Inspector（与媒体卡双击打开 Source 一致）；转场覆盖条上的
双击仍打开时长编辑器，因为那是更具体的子对象；两者都不产生事务。

Welcome 最近工程（2026-12-04）：原本的单列文字列表改为**图片瀑布流**。每个瓦片是
`_RecentProjectCard`（图片区 + 名称 + 省略路径），由 `_WelcomeRecentSection` 按列高
最短优先做真实 masonry 排布（列宽 200–320，列数随面板宽度 2–6）。图片取自工程自身的
持久封面帧（`Project.sequence.cover_frame` + `CoverFrameStore` 内容寻址 PNG，
`_recent_thumbnails._RecentThumbnailSource` 按文件 stat 身份缓存、失败即无图），
没有封面的工程显示中性占位区而不是另一条文字。选择支持单击/`Ctrl` 增减/`Shift` 区间、
`Select all` 全选、`Remove selected (N)` 一次移除全部所选（一次投影刷新）；右击瓦片给出
`Open` / `Show in folder` / `Remove from list`，右击未选中的瓦片先把选择指向该瓦片。
瓦片与移除都只是 application-private 偏好状态，不打开会话、不改工程。

历史记录面（2026-12-04）：`_workspace_history` 只读呈现当前标签的编辑历史。
`movix.editing` 的 `ProjectHistoryObservation` 新增 `entries`（按提交顺序的
`ProjectHistoryItemMetadata` 元组，与既有 `next_undo`/`next_redo` 同一份不可变元数据，
不携带工程内容），F1 之外的唯一构造点 `project_session._editing_observation` 填充它。
窗口动作 `History…`（Ctrl+Shift+H，Edit 菜单）打开只读列表：最新在前、每行标注
`Applied`/`Redoable`、摘要显示「已应用 N 步 · 可重做 M 步」。面板不跳转、不写工程，
因为跳转会是 session 自身 undo/redo 之外的第二条写路径；它也不导入 editing facade，
保持 UI 依赖边。

键盘与右键通道（2026-12-04）：作用域由**接收该按键的控件**决定而不是
`focusWidget()`，并在焦点簿记落后一个事件时仍然成立——否则刚获得焦点的搜索框会把
`o` 丢给"标记出点"。Space 例外：焦点在 `QAbstractButton`/`QAbstractItemView` 上时
保留其自身的激活语义，传输只接管没有别的含义的 Space。媒体面板的密度按**实测标签宽度**
决定：标签放不下就整行转图标+tooltip，绝不显示省略号；bins 工具条是次级行，任何宽度下
都只显示一个图标（`view_list`/`bin_add`/`rename`/`remove`/`bin_move`/`info`/`proxy`），
标签只出现在 tooltip 与可访问名里。

键盘与右键通道（2026-12-04）：`_workspace_shortcuts` 是窗口级键位的唯一表，
同时驱动处理器和 F1 参考，避免「显示的键」与「实际实现的键」漂移。绑定为
Space 播放/暂停（走既有 `PLAYBACK_TOGGLE` 分派）、Left/Right 逐帧、Home/End
序列首尾、M 静音当前片段（触发窗口自身的 mute 动作，保留命令门控）、C 刀片 / V
选择（调用适配器自身的模式设置）。箭头与工具字母只在 Timeline/Program 监视器拥有焦点时生效，
文本输入框始终保留自己的按键；Space 与 M 在没有文本框持焦点时也可用。
Timeline 卡片右击改为**完整剪辑上下文菜单**（Split / Copy / Paste / Duplicate /
按 Element 的 Detach 子项 / Mute（仅有音频时）/ Delete），条目复用窗口自身的
`QAction`，右击同时把落点片段设为当前选择；菜单本身零事务。同一表还绑定
`Ctrl+1..4` 把键盘焦点送到素材面板 / 时间线 / 属性面板 / 助手输入框（助手隐藏时先呈现），
`Ctrl+0` 把监视器缩放复位到 1:1；这些用 Ctrl 是因为它不会与文本输入冲突，因此在输入框里也生效。
媒体卡片右击打开该卡片的动作菜单（Add / Relink / Replace / Reselect / Recheck / Remove），
条目状态与工具栏同源；节目监视器画布上的 Ctrl+滚轮按 1.1 倍步进缩放，普通滚轮不缩放，
缩放值仍由 Inspector 的 `Monitor zoom` 字段投影。打点键按业界惯例分工：`I`/`O` 设置
Source Monitor 的素材入/出点（走适配器自身的 mark_in/mark_out），`Shift+I`/`Shift+O`
设置节目序列的记录入/出点（发预览面板自身的 record_*_requested）；四者都在“除文本输入框外”
生效。F1 行按每个绑定的作用域显示 `Anywhere` / `Anywhere except a text field` /
`Timeline or Program monitor focus`，不再统一写一句。

图标语法（2026-12-04）：`_workspace_icons` 仍是唯一字形 owner，全部 58 个字形共用
18 逻辑像素网格、1.7 描边与圆头圆角；传输类用实心三角，其余一律描边，同一语义
不得混用两种画法。本轮重画 undo/redo（U 形回转）、settings（六齿齿轮，齿止于环）、
snap（两边缘对齐到一条参考线，与 magnet 区分）、新增 transition（两块片段夹一条接缝，
功能库转场入口不再复用 replace）、color（色轮盘）、reselect（两块卡片交换）、
monitor_source/program（监视器内单片段 vs 三段连续片段）、media_library、assistant
（气泡三点）、retry、warning、duplicate；窗口标题栏改用同套窗口字形
（`window_minimize` / `window_maximize` / `window_restore` / `window_close`），
助手标题栏收起入口也换成同一 X 字形，避免字体符号与线性图标混排。

光学尺寸规则（2026-12-04）：描边字形填满 2..16 的 14 单位光学框（含 1.7 描边后墨迹约
15.7），实心字形按 0.75 比例收到约 11 单位，因为实心比描边更重；状态圆全部使用同一个
14 单位圆。`tests/.tmp` 中的一次性审计脚本按字形墨迹包围盒算出宽高与中心，本轮据此把
undo/redo、blade、play、clear_in/out、warning、import、copy/duplicate 的中心对齐到 9±0.5，
并把 relink/link_broken 的双胶囊加高到 6.8，使其与圆形家族同重。第二轮把方形家族
（import / replace / remove / mark_in / mark_out / media_audio / settings）从 12.5–12.9
抬到 13.9–14.5，check 的勾加长到 14.1、mute/solo/magnet 加高到 12–14，最终墨迹分布为：
方形描边家族 13.8–15.8、实心传输 11–12.5、窗口字形 10.8–12.3、形状本身偏窄的
pause 6.5 与 track_menu 3.8 保持原样；除 window_minimize 按系统习惯压在下沿外，
全部中心落在 9 ± 0.5。

转场页（2026-12-04）：`Length` 一行同时承载粗调滑杆、精确帧框与秒数读数
（滑杆占宽、帧框限宽 88）；`Check actual media` / `Cancel check` 并入动作区，
动作按单列全宽排布，最窄 Inspector 也不会裁切按钮标签。

Scopes 页（2026-12-04）：删除与 rail 重复的 `Scopes` 标题，状态读数与 scope
类型选择器合并为一行。

节目监视器（2026-12-04）：传输行顺序改为上一帧 / 播放暂停 / 下一帧 / 重试；
录制标记（In/Out/Clear）、范围带与精确范围读数合并为一行，不再分两条常驻横条。

节目设置（2026-12-04）：`Pixel aspect` 与 `Edit rate` 以 `分子 / 分母` 单行呈现，
6 行表单缩为 4 行，`Apply` 为唯一主操作；比例行使用透明背景，避免 QWidget 默认底色
把分隔符画成黑块。

导出面板（2026-12-04）：Purpose / Preset / Range / Captions / Target 使用唯一标签列与
值列对齐，组间以细规则线分隔；队列与最近交付改为可折叠区，标题带条数
（`Current session queue (2)`），有内容且用户未手动切换时自动展开；动作按钮
按面板宽度在 3 / 2 / 1 列之间重排（620/500 逻辑像素阈值），最窄 dock 下不出现
被裁切的按钮。

健康状态下不占高度的能力阻断行（任务运行中、缺少原生媒体模块）
只在实际受阻时出现，禁用按钮不再是无解释的死路；每条助手回答下方有折叠的
「这条请求读了什么」（读取范围、模型、目标主机、是否上传媒体），按 request id
在 UI 侧有界保留 24 条，默认收起，不占常态高度，也不进入 Project/history。

Inspector 页面的标题语法：页级 `QGroupBox` 不再重复 rail 已经说过的类目名，
子分组标题降为 11px 次级小标题；窄 Inspector 与 1.25 字体放大下仍须满足
`test_qt_context_inspector` 的无横向溢出约束。

已接入的对话路径：Media bin 命名/删除、Media 素材移除、Relink、Replace、
Stream Reselect；New Project、Diagnostics、Recovery、Exit 与 Welcome 已删除
重复标题与引导段落，改为窗口标题 + 表单/表格 + 动作行。回归入口：
`tests/ui/test_qt_media_bins_semantic.py`、`tests/ui/test_qt_media_panel_removal_semantic.py`、
`tests/ui/test_qt_media_relink.py`、`tests/ui/test_qt_media_replace.py`、
`tests/ui/test_qt_media_reselect.py`、`tests/ui/test_qt_ui_text_consistency.py`。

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

普通 `QPushButton` / `QToolButton` 继续使用稳定 Spectrum 的 default/hover/pressed/checked/selected 状态，default/hover/pressed 保持无边框；keyboard focus 使用独立 2px 外圈或 overlay，不改变控件布局尺寸。标准控件采用 desktop-cursor scale 的 approved component token；Welcome New/Open、Chrome 静态 16px mark、`CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START` 是当前受限品牌语义 consumer。除后两个已实现的精确例外外，受限渐变不扩散到页面、其他普通 action 或专业状态；Chrome mark 不是 Window Chrome 背景、胶囊、glow 或通用品牌填充。

当前实现事实仍是 color-only `tokens.json`、Python `_SemanticThemeTokens` 投影和 QSS placeholder；typed global -> alias -> component schema 尚未实现。Welcome 的蓝紫粉对角渐变及 hover/pressed 视觉、Chrome 静态 16px mark，以及 007C 的两个真实主操作渐变均已实现，且是当前受限品牌语义 consumer；007B1 的 AI reserved shell 与 007B2 的 v2 codec 当前实现已由`007D`/`007D1`标记为`VERIFIED`，但不因此宣称真实 AI workflow、Spectrum 2 runtime、完整 Product Welcome 或完整 `AIE-SC-041` 已完成。Welcome hover/pressed 的 reduced-motion 接线仍属后续实现，不能用当前行为宣称该矩阵已经交付。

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

所有状态继续满足可见性和当前标签归属；`CKA-REQ-012`的fresh projection保持。键盘可达、非颜色合规及`CKA-REQ-015`焦点验收已由`006N`标记为`DEFERRED`，表中既有focus/non-color描述只保留为未来重开材料，不构成当前实现门。普通按钮default/hover/pressed仍无边框；已有focus indicator不得被故意破坏，但其2px外圈/overlay不作为当前完成证据。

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
- 小字号文本、focus ring、disabled文本与warning/error的无障碍对比度、色盲和非颜色合规验收为`DEFERRED`；普通可读性仍可在视觉批检查。
- Tab/Shift+Tab顺序和复合区域keyboard navigation为`DEFERRED`；既有快捷键权限不得因控件隐藏或disabled而扩大。
- Titlebar focus 顺序为 Product Menu -> Minimize -> Maximize/Restore -> Close；Logo、工程标题和明确 drag surface 不可聚焦。`Alt+M` 只打开 Product Menu，`Alt+Space`/标题栏非交互区域右键只打开 System Window Menu；modal/fullscreen 下两种菜单与三类入口均被阻断，caption controls 与 move/resize 服从 modal isolation，focus restore 和 caption/product action owner 不交叉。
- 未来 native System Window Menu adapter 必须保留 modal/fullscreen guards；不得以“原生行为”为由绕过 modal、fullscreen 或 Exit continuation。
- CKA的鼠标断开主链已由`006N`标记为`DEFERRED`；本Foundation当前只固定普通结构、视觉、pointer与状态owner边界。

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

各批按单一可验证结果、owner边界和原子性组织；中间批次均不可单独宣称 UI Foundation 或 Product 完成。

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
| `IMPL-DESKTOP-QT-SPECTRUM-MOVIX-DOMAIN-001A` | Timeline/Monitor/Inspector 与受限品牌语义 current/future consumer | 领域 token、Welcome projection 和对应 Qt tests | 不创建第二 global theme；普通 action/状态区不消费受限语义 |
| `IMPL-DESKTOP-WINDOW-CHROME-SPECTRUM-FLUENT-001A` | 将 Spectrum visual tokens 接入已实现 Chrome | 仅 Qt Chrome visual integration 和 tests | Fluent/Windows 仍只拥有行为；不重做 MOVE/RESIZE |
| `VERIFY-DESKTOP-SPECTRUM2-THEME-MATRIX-001A` | `006N`后无障碍DPI/字体、High Contrast和辅助技术验证为`DEFERRED`；普通视觉主题验证须另行重收口 | 当前不启动无障碍自动测试或Windows人工矩阵 | offscreen与既有属性均不构成无障碍完成证据 |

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

Theme 的顺序实施批为最后的 `001G2G`；它必须复用已由实施复审接受的 `001G2A` 同一 private intake，验证 application/sink snapshot恢复、一次 binding、无视觉/Project副作用，并原子替换 Theme 范围 raw stdlib logging。不得新增 fallback palette/QSS、第二 Theme owner或顺便实施 typed token schema、Light/High Contrast、Spectrum component、布局、控件或 UI foundation。FDL-06 当前只完成 G2A，`001G2B`–`001G2G` 尚未开始；全部 A–G 复审前不得进入 FDL-07。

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

`SUPERSEDE` 本文第 2.2 条原有的全局“No QML”表述，`WITH` 一个仅限 Timeline 渲染叶子的 Qt Quick 例外。该替换在形成时只接受设计边界，不授权正式 Timeline 接线、`src/**` 改动或第二生产 renderer；当前 C4实施状态由006D登记。

- Qt Widgets 继续拥有桌面壳、QMainWindow、Workspace composition、普通控件、Monitor、Inspector、Export、Diagnostics、菜单、命令入口和生命周期；Qt Quick 不得扩展为第二壳、第二 Theme owner 或第二 composition root。
- Qt Quick/QML/QSG 只消费由 Qt-independent ViewModel/adapter 生成的不可变纯视觉投影。Core、Program、Project JSON、editing history、selection truth、viewport truth、command/Router、dirty、revision、continuation、媒体路径/字节和 raw exception 不进入 QML/QSG。
- 009B形成时正式 Timeline 仍是现有 Qt/QGraphics View 路线；本 Goal 当时只允许私有 spike 验证候选，不进行产品切换、不建立 QGraphics/Qt Quick 双跑或 fallback。
- 009B形成时生产 cutover 必须在未来单一原子批次中完成全部 consumer 接线、owner/schema/writer 不变量复核、旧 renderer 删除和完整测试；若候选失败，重新打开本决定，不增加 QGraphics fallback。当前 C4已完成该原子批次，旧路线已删除。
- Product 与 Product Contract 继续保持技术中立；本节不把 Qt Quick、RHI、OpenGL、Windows GPU 或任何移动/LoongArch能力写成产品承诺。

详细 owner、失败/取消/降级/隐私矩阵和替换条件见 [MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md](MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 与 [ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md)。

## 20. REVIEW-DESIGN-DESKTOP-WORKSPACE-REDESIGN-006B Accepted

`REVIEW-DESIGN-DESKTOP-WORKSPACE-REDESIGN-006B = Accepted`（2026-08-23）。本节正式接受
`DESIGN-DESKTOP-WORKSPACE-REDESIGN-006A` 的 `DECIDED` 设计包，并细化第 3.1、4、5、8、9 节；原有
Media/Source 长期 composition 不得再被解释为当前已实现界面。直接 Product 锚点为
[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 的
`NAV-003`、`SET-001`、`VIS-002`–`VIS-004`，
[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) 的
`TE-REQ-026A`、`TE-REQ-026B`、`TE-REQ-076`、`TE-REQ-082`–`TE-REQ-086` 与 `TE-SC-003`，以及
[`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](../product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)
的 `CKA-REQ-030`、`040`–`041`、`074`–`096` 与 `CKA-SC-009`–`011`。
上述Commands/Accessibility锚点自`006N = Accepted`起只作为`DEFERRED`重开材料，不再授权006B、006C3或006M的当前无障碍实现和验收。

### 20.1 复审结论、006B形成时真实树与条件化目标树

- `VERIFIED`（006B形成时）：当时 `WorkspaceWindow` 最小窗口是 `1024x680` logical pixels；每个真实 Project tab
  仍是固定 `QVBoxLayout`，依次物化 Program Monitor（`ReferencePreviewPanel`）、Timeline
  （当时的 `TimelineView`）、Program Settings 和默认隐藏、只由既有 `EXPORT_OPEN_PANEL` 显示的
  `ExportPanel`。006B形成时生产树没有 `QSplitter`、workspace layout preference、Media Panel、Source
  Monitor、AI Panel 或这些未实现能力的可见入口。
- `VERIFIED`（006B形成时）：当时唯一 Theme owner 是 application-level `_QtSemanticThemeOwner`，运行时颜色只来自
  既有 `tokens.json` 与 application QSS；006B形成时 Timeline 已投影 linked pair 几何/配对 cue，并按每个
  `MediaClip` 独立投影 resource visual。
- `VERIFIED`（006B形成时）：复审确认本设计与 [ADR-0005](../adr/0005-spectrum-visual-and-fluent-window-behavior-authority.md)、
  [ADR-0007](../adr/0007-widgets-shell-qt-quick-timeline-renderer.md)、Workspace composition、Project
  持久化和 Timeline resource owner 保持一致，未发现真实 authority 冲突，因此支持 006B Accepted 登记。
- 复审结论（006B形成时）：没有剩余设计提案需要与 Accepted 决定并列。后续仅剩分批实施、自动验证和正式 GUI smoke；当前 C4状态见第20.13节。

006B形成时真实树是：

```text
WorkspaceWindow
├── shared Window Chrome
├── page host
│   └── current Project tab: fixed QVBoxLayout
│       ├── Program Monitor / ReferencePreviewPanel
│       ├── Timeline / TimelineView（006B形成时）
│       ├── Program Settings
│       └── ExportPanel（默认隐藏，由既有 Export command 显示）
└── StatusBar
```

接受的条件化目标树是：

```text
WorkspaceWindow
├── shared Window Chrome                         （固定，不进入 splitter）
├── Project tabs                                 （固定，不进入 splitter）
├── RootVerticalSplitter
│   ├── UpperHorizontalSplitter
│   │   ├── Media slot                           （未物化条件槽）
│   │   ├── Source Monitor slot                  （未物化条件槽）
│   │   ├── Program Monitor                      （当前真实模块）
│   │   └── Secondary Tool Dock
│   │       ├── Program Settings                 （当前模块，承担已实现 Inspector 范围）
│   │       └── Export                           （当前真实模块；与前者互斥显示）
│   └── Timeline                                 （当前真实模块）
└── StatusBar                                    （固定，不进入 splitter）
```

`RootVerticalSplitter` 只调整 Upper 与 Timeline；`UpperHorizontalSplitter` 只包含当时已经拥有真实
panel、owner 和可达入口的模块。在 1920-class 且 Source 已真实交付时，Media、Source、Program 与
Secondary Dock 是同一横向 splitter 的独立可拖拽 pane；在 1280/1024-class，Source 与 Program
退化为同一 monitor cell 的切换视图，该 cell 仍可和其他已物化 pane 调整尺寸。Titlebar、Project
tabs 与 StatusBar 永远不是自由 pane。

Media、Source、AI、waveform、filmstrip 或其他派生媒体没有真实 owner/command/panel 前只能作为
未物化条件槽或 `DEFERRED` 能力存在；不得显示空白 pane、disabled toolbar、假菜单、占位 tab 或
看似可点击的入口。当前不存在的模块不得为满足线框而提前创建。Program 与 Timeline 不允许折叠；
Program Settings/Inspector 与 Export 继续共享唯一 Secondary Tool Dock，同一时刻只显示其中一个，
不得并列形成第二工作流或第二 Export owner。

### 20.2 三档 logical-pixel 布局与 overflow

下表的比例是首次启动或偏好失效后的默认值，不是 Project 数据；用户有效偏好在满足 minimum 后优先。
所有数值都是 logical pixels，100%–200% DPI 下由 Qt layout、DPR 与 `QStyle` metric 投影，不按物理
pixel 固定，不通过缩小字体换空间。

| 可用窗口 | Root 默认比例（Upper / Timeline） | Upper 规则 | minimum、collapse 与 overflow |
| --- | --- | --- | --- |
| `1920x1080` | `48% / 52%`；Timeline 保持第 4.3 节的 45%–55% 初始范围 | 已物化 Media 为 `260`–`300`；真实 Source 与 Program 并排；Secondary Dock 默认 `320`–`380` | Upper `>=220`，Timeline `>=300`；Media `>=220`、Source `>=320`、Program `>=480`、Dock `>=280`。Project tabs 使用可滚动 overflow，不压缩标题或关闭入口。 |
| `1280x720` | `44% / 56%` | 已物化 Media 最低 `220`；Source/Program 在同一 monitor cell 切换；Dock 默认可见 | Upper `>=220`，Timeline `>=300`，Program cell `>=480`，Dock `>=280`。Dock 内容内部滚动，不把 Timeline 推出可视区。 |
| `1024x680` 最小支持窗口（当前 production 最小为 `1200x720`） | `40% / 60%` | Upper 只保留 Program；Dock 默认可见并与 Program、Media 同时满足最小宽度。助手侧边栏按需呈现，不参与该最小宽度预算 | Timeline `>=300`、Upper `>=220`、Program `>=480`、Dock `>=360`、Media `>=196`；不显示全局横向滚动条。标题、当前工程、Program、Timeline、Settings/Dock、关键错误和任务状态始终可见。 |

当前支持的 `>=1200` logical px 窗口可以同时容纳 Program `480`、Dock `360` 与 Media `196` 的最小边界，
因此不因尺寸档自动隐藏 Secondary Tool Dock。空间压力由 Dock 内容内部滚动、Source/Program monitor
切换和未物化条件槽处理；不得把 Dock 的尺寸档变化写成 manual collapse。只有用户明确把 Dock 拖到
折叠边界或使用既有 private 折叠控制时才折叠，且只恢复该用户选择的 `last-visible ratio`。窗口 resize、
size class 变化和 Export 不形成或清除 manual collapse；小于当前 `1024` logical px 及手机布局策略为
`DEFERRED`。隐藏、disabled、后台或尚未物化的控件仍不得接收既有命令；专门Tab顺序验收为`DEFERRED`。

### 20.3 splitter、resize、collapse、restore 与 persistence

| 对象/事件 | 鼠标 resize | 键盘 resize（`006N`后`DEFERRED`） | collapse / restore | 可持久化内容 | 不变量 |
| --- | --- | --- | --- | --- | --- |
| Root splitter | handle 跟随 pointer 即时调整 Upper/Timeline | 历史目标：聚焦separator后方向键调整；当前不实现或验收 | 两侧均不可完全折叠；只在 minimum 范围内调整 | normalized Upper/Timeline ratio 与 last-visible ratio | 不改 Project、playhead、selection、zoom、Preview、Export 或 revision |
| Upper splitter | 每个已物化 pane 都能直接拖拽；未物化 slot 不占 handle | 历史目标：方向键调整相邻pane；当前不实现或验收 | 只允许 Media、Source 和 Secondary Dock 手动折叠；Program 不折叠 | 已物化稳定 slot 的 normalized ratios、manual collapse、last-visible ratios | 不创建或显示不存在的模块，不因 resize 切换命令 owner |
| Secondary Tool Dock | 作为 Upper 的一个 pane 调宽/调窄 | 历史目标：separator与dock内tab键盘可达；当前不实现或验收 | Program Settings/Inspector 与 Export 互斥显示；打开 Export 可恢复 dock，但不保存 Export 活动页 | 只保存 Dock ratio、manual collapse 与 last-visible ratio | Export 仍由既有 QAction/Router/effect 打开；不启动任务、不复制状态 |
| 窗口跨尺寸档 | 由 Qt splitter/layout 在 pointer 期间即时钳制 minimum；Dock 保持可见 | 系统窗口 resize 后规则相同 | Dock 不因 size class 自动隐藏；Source/Program 只按已接受 monitor 切换规则投影 | 不保存 size class、resize 结果或 active page；manual collapse 只由明确用户动作改变 | 不抢焦点，不延迟 error/close/stale/revoke/resource state |
| 取消、关闭或偏好失败 | 当前有效几何保持可用 | 历史keyboard目标不补执行未完成sequence；当前不验收 | 回到最近有效 ratio 或本档默认 | 写失败不污染旧值；读失败使用本档默认 | 不产生 Project/history/dirty/revision 或第二 Diagnostics owner |

在 `009A` 形成前，布局偏好是 application-private、带 v2 schema 的单一记录；v2-only
reader/writer 只描述当时已有 root、Dock 与 AI 的 layout record，它属于 application global
settings adapter，不属于 Project tab View State。除 schema `version` 外，当时只允许保存：稳定
slot 的 normalized ratio、用户明确的 manual collapse，以及对应 `last-visible ratio`。写入在
splitter release 或明确 collapse/restore 完成后发生；window resize、size class、Export、hover、focus、当前
Dock 页和运行中动画不写入偏好。v1 不是 migration input，也不存在第二 reader/writer。

上述 v2-only 文字是 `009A` 扩展前的历史范围；Media 扩展后的共享 record、迁移和写入 authority
由第 20.15 节唯一拥有。root、Dock 与 AI 的既有字段语义不因该扩展改变。

明确禁止持久化 raw logical/physical pixel、`QSplitter.saveState()` opaque bytes、Widget/QObject handle、
callback、path/URI、媒体 bytes、Project/Sequence/Clip identity、tab/session/runtime identity、Project JSON、
history、dirty、revision、selection、playhead、zoom、Preview 或 Export task state。偏好不得进入 Project
保存、另存、round-trip、Recovery、Undo/Redo 或 Diagnostics payload，也不得上传或通过网络同步。
v1、未知版本、损坏值、非有限或其他非法 ratio、缺失 slot 或 minimum 冲突必须直接使用当前尺寸档默认值；
不迁移、不回写、不使用 fallback，不得猜测旧 opaque state、抛出 raw exception 给用户或阻止 Editor 打开。

### 20.4 视觉 token、动效与 reduced motion

Workspace 继续消费唯一 `_QtSemanticThemeOwner` 发布的既有 semantic tokens：window/surface/panel 建立
黑曜石中性层级，blue accent 表达主交互，violet 用于品牌、linked/selection 和未来真实 AI 语义，
pink 保留 playhead/有限品牌强调。`REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I`
允许的受限品牌 / 真实 AI 身份来源语义只按第 5.1a 节和 ADR-0005 第 3.1 节消费，不扩展为
Timeline/Monitor/Clip/状态色或 AI workflow；007B1 只接受静态 reserved shell 设计，不物化 AI UI。
布局不得添加第二 Theme owner、页面级 `setStyleSheet`、局部
hex 常量、第二 global palette 或从参考 HTML 复制一套颜色系统；QSS 只拥有视觉状态，不拥有 splitter
topology、minimum、collapse、命令或业务状态。

| 反馈 | 默认时长 | reduced motion | 约束 |
| --- | --- | --- | --- |
| hover、tab indicator、低噪声 linked cue；已有focus ring不故意破坏 | `120 ms` | `0 ms` | 只允许opacity/color/border过渡，不改变hit geometry；focus验收为`DEFERRED` |
| Dock 内容切换与辅助 pane 显隐 | `140 ms` | `0 ms` | 语义页立即切换；装饰过渡不能延迟可见内容或enabled state |
| 用户触发的 splitter collapse/restore | `180 ms` | `0 ms` | resize 过程直接跟随 pointer；动画只从已确认几何到目标几何，可被新输入或关闭立即打断 |
| command、error、close、cancel、stale/revoke、resource visual、task/disabled reason | `0 ms` | `0 ms` | 关键状态在owner projection到达时立即可见；辅助技术取得为`DEFERRED`验收 |

禁止持续 pulse、循环装饰、位移/缩放造成的 layout shift、延迟 command dispatch、延迟错误/关闭，或用动画
遮盖 offline/changed/stale。reduced motion 由同一 application UI preference/system projection 控制，只将
装饰动效归零，不改变命令、状态、Project、selection、布局偏好或 Timeline 几何。

### 20.5 `REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`

本节正式接受用户于2026-08-24确认的无障碍延期，并`SUPERSEDE`本文、006B与006L中要求新的accessible
separator、Tab/focus navigation、命名 accessible action、键盘 trim、非颜色合规、High Contrast、字体/DPI
无障碍投影或 NVDA/Narrator 验收的条款。当前不新增相关 `QAction`、Qt accessibility adapter、快捷键、测试或
人工 smoke，也不以已有代码或自动测试把它们标记为完成。普通鼠标 splitter 拖拽、现有命令、文本/IME 安全、真实
pane 可见性和linked composite card的pointer hit surface不受此调整影响；不应故意破坏已有 Qt 属性。唯一重开条件是用户在
UI 范围固定后明确要求无障碍需求并重新确认验收。

`006C3`与`006M`工作树中现存的splitter accessibility/keyboard resize、Timeline keyboard focus/trim、accessible
action/text及相应测试均未被接受，不得作为完成证据；本次只登记authority，不删除或修改这些代码。`006I`渐变
语义已由`REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I = Accepted`满足。006MR/006MR1/006P1R
随后只接受pointer生命周期、原子编辑与hard-stop证据；006S又替代其两轨可见surface。历史Timeline实施顺序中的
006T单卡projection原子替换现已回流为`VERIFIED`；006C3的无障碍部分继续`DEFERRED`。

### 20.6 linked A/V 组合视觉与 per-Clip resource visual

linked A/V 始终是两个既有Clip identity、两个既有Track与一个既有link；可见composite card只从这些真相和
当前投影派生，不是第三个Clip、group、selection truth、Project/history对象、resource state owner或observation
feed。当前接受的唯一呈现是把该pair投影到Video Clip所在的一条可见lane中的一张card；Audio companion不再
作为第二张card绘制，Track是否相邻也不产生另一套视觉。

- composite card只有一个body和一对start/end handles，三者组成同一card hit surface。body、hover、selection、
  drag ghost、trim和split preview都只出现一次，并驱动既有linked原子move/trim/split/delete与hard-stop。
- 普通点击、修饰键点击、Shift范围选择与框选都把composite card作为一个可见selection target，并显示整卡
  selection。card的body/handles命中只向既有selection/intent owner提交底层Video Clip identity，使Video Clip固定为
  pointer primary；Audio Clip只由当前link解析为companion。linked状态不允许按卡内`V`/`A`视觉位置改换primary，
  不发行用户可见的Audio member selection、member toggle或partial pair selection，也不创建pair identity或pair
  selection truth。
- 只包含linked companion的Audio Track在可见投影中省略；一旦该Track含有独立或已unlink Audio Clip，就显示
  真实Audio Track及这些独立card，但linked Audio Clip仍不重复绘制。省略仅属于UI projection，不删除Track、
  Clip、lock、collision、source mapping或节目音频语义；已经实现的Audio Track非默认lock/mute/solo等状态必须
  由同一Track owner在单lane轨头或既有等价表面保持可辨，不得因省略单独lane而静默隐藏或复制控制真相。
- unlink成功后，两个现有Clip及其Track立即展开为两个独立可见card；Undo恢复link后立即重新组合。该切换继续
  由既有editing/history owner提交，不搬移Clip、不改变source mapping或节目声音；unlink后的两个Clip恢复独立
  selection target，Undo后再次只允许整卡selection。

每个 `MediaClip` 继续拥有一个且仅一个独立 resource visual。闭集主词 `pending`、`match`、`unverified`、
`changed`、`missing`、`offline`、`unsupported`、`observation_failed`，以及附加 binding 词 `unbound`、
`binding_mismatch` 的 owner、接受门、stale/drop 和隐私边界完全由
[Timeline Rendering Architecture 第 5.3 节](MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) 拥有。
composite card内部以非交互的`V`/`A`视觉区分别消费Video Clip与Audio Clip的短状态文字、图案/icon和诚实
placeholder；它们共享card hit surface但仍由各自opaque Clip visual key关联。card不复制、聚合、平均或覆盖
这些状态，也不增加pair-level resource token。完整结构link与共同Timeline/Asset presentation range决定单卡成立；
media binding不参与单卡成立。双`unbound`、单侧bound的mixed binding、`binding_mismatch`或两侧不同resource
outcome都保持一张card，并分别显示真实V/A leaf。`stale`仍只触发drop，不成为leaf token。

| Clip 可见宽度 | 组合视觉降级 |
| --- | --- |
| `>=120` | 单卡、linked标记、主标题、V/A各自短resource status与已有诚实placeholder全部可见。 |
| `64`–`119` | 保留单卡、linked标记、V/A、单行截断主标题和各自resource icon/pattern；次要文字先隐藏。 |
| `34`–`63` | 保留稳定单卡几何、左右handle、V/A与各自resource pattern；隐藏标题。 |
| `<34` | 不缩小handle或拆分卡面；只保留linked标记、V/A与各自状态pattern；完整accessible name不是当前验收门。 |

没有真实waveform、filmstrip、decoder或派生结果时只画诚实placeholder。HTML或其他外部视觉稿只具有视觉
参考价值；不得复制假缩略图、随机/静态装饰波形、raw hex、页面级style或媒体transport。也不得新增第二
observation feed，或把path、bytes、handle、raw exception、callback、correlation、Project、history、selection
truth、viewport truth、Router放入QML/render leaf。

#### 20.6a `REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`

`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-008A = Accepted`（2026-08-26；状态返修
`REPAIR-DESIGN-TIMELINE-LINKED-AV-REFERENCE-VISUALS-STATUS-008A1 = VERIFIED`）显式
`REOPEN REVIEW-DESIGN-TIMELINE-LINKED-AV-HANDLES-WAVEFORM-006L`。它保持006L的未来真实waveform owner、
诚实placeholder、logical-px稳定性和无障碍`DEFERRED`边界，并`SUPERSEDE 006L's 10 logical-px full-card-height handle lane / 2px rail / 4px short cap WITH 14 logical-px full-card-height edge hit lane / centered 4 x 30 logical-px visual grip`。006L的旧双member可见handle、分轨命中、primary/companion线型与
非相邻替代cue仍是历史记录；它们不再是当前视觉或测试oracle。当前本节是Foundation中唯一的linked A/V
handle视觉authority；底层两个Clip、Track、TimeRange、resource visual和既有原子编辑保持不变。

所有尺寸均为time-to-view映射之后的logical px；horizontal zoom不得改变视觉或命中宽度。composite card的
start/end精确edge各有一个全卡高、宽`14` logical-px的edge hit lane；命中带只负责pointer hit，不是视觉
抓手。每个lane中央绘制一个`4 x 30` logical-px短条，抓手不扩大命中带；card其余区域是唯一body。
窄卡两条lane重叠时只按距精确edge最近者决定trim；正中等距不猜测trim而按body处理，用户可放大后精确操作。

| 状态 | 单卡可见表达 | cursor |
| --- | --- | --- |
| normal | 一张稳定card、linked标记和轻量边界；两端重型视觉抓手隐藏，但14px全卡高hit lane仍可命中。 | arrow |
| card hover | card outline提升；两端同时显示居中的中性`4 x 30` grip，不显示紫色edge glow。 | arrow；move时`SizeAllCursor` |
| edge hover | 保留card hover的单卡表达，只把命中的一端grip强化为紫色glow；另一端保持中性。 | `SizeHorCursor` |
| pressed | 被按下的一端grip保持可见并轻微放大；放大只影响paint，不改变14px hit lane或卡面布局。 | `SizeHorCursor` |
| selected | 只显示单卡selection轮廓；不产生第二Audio member轮廓或第二组selection truth。抓手仍服从同一card/edge hover与pressed规则。 | body为arrow，edge为`SizeHorCursor` |
| focus | `DEFERRED`：不在当前视觉批新增keyboard focus或accessibility projection。 | n/a |
| drag / move | 只有一个card ghost，位移proposal仍包含底层两个Clip；不生成第二Audio ghost。 | `SizeAllCursor` |
| active-trim | 只有被操作的一端保持active强化并继续可见；单卡几何预览与底层两Clip proposal共同hard-stop。 | `SizeHorCursor` |

linked A/V的pointer move/trim/split/delete继续由既有Timeline owner原子决定；专门的Timeline composite
accessible object、Trim start / Trim end action、keyboard trim mode、screen-reader notification和accessible
text均为`DEFERRED`，不新增CommandId。

任一Audio companion的lock、collision、source或stale约束导致既有owner拒绝时，整张card显示一次被拒绝的
操作范围及既有typed原因/恢复反馈；不得把失败只画在未显示的Audio member上，也不得留下半selection、半mutation、
history或revision。renderer/Scene不复制这些领域校验。

当Video Clip的真实filmstrip ready时，Video filmstrip覆盖整个card面；当Audio Clip的真实waveform ready时，Audio
waveform只在卡面下缘约`1/4`以透明叠加显示，背景仍是同一影片带。两者都ready时形成完整影片带/波形叠加构图；
两者继续分别绑定Video Clip与Audio Clip的per-Clip resource visual，不创建pair resource state或第二Audio card。
任一资源未ready时，只显示对应Clip自己的诚实placeholder；`match`或`unverified`不表示waveform ready，不得画随机
或静态装饰波形，也不得借用Preview decoder的波形。
真实filmstrip、waveform、decoder与cache仍是未来媒体owner的工作，当前没有实现或生产artifact。

Scene/render leaf继续只消费已经投影的结果与opaque visual key，不取得媒体path、PCM、decoder、cache、Project
真相或raw exception；linked pair不创建pair resource state、第二resource feed或第二renderer。

#### 20.6b `REPAIR-DESIGN-TIMELINE-TRIM-BOUNDARY-HARD-STOP-006MR1 = Accepted`

本登记接受用户于 2026-08-24 确认的 pointer trim 边界硬停止体验，并细化 `TE-REQ-049`、`050`、`057`
和 `TE-SC-008`。它只修正已接入正式 Workspace 的 linked A/V pointer trim；不增加 keyboard/accessibility、
CommandId、Project/schema、公共 API、history 语义、timer/debounce、每次 move 提交或第二编辑路线。

手势开始时，App Timeline editing owner 必须绑定 exact Project edit version、composite card确定的Video primary
Clip与一个私有、不可变的trim bounds值。该值取linked pair两成员可证明约束的交集：各自source headroom、同轨前后
邻居 collision、Sequence edit-rate 帧边界和一帧最小时长。任何成员、Asset/Stream、link、Track 或 exact
version 无法证明时不发布 bounds，并取消整个手势；Qt Scene 不读取 Project、Track、Stream 或 history 来建立
第二套编辑校验。

Qt Scene 只消费该手势的私有 `Time` bounds，并通过既有 time-to-view 映射钳制 transient overlay 与 release
intent。最终有效位置只由 press 起点和 release/latest pointer 位置决定，不依赖 move 事件数量、频率、速度，
也不要求card在press前已选中。pointer越过可证明边界时，单卡几何与底层两个Clip的proposal共同停在最近合法位置；
继续越界不形变，release 只通过既有 opaque binding 提交一次边界。若边界等于当前几何，则不创建 intent、
history 或 revision。

Core/editing 继续拥有最终 source、collision、lock、原子性和 stale 校验；硬停止不是 fallback，也不把真实
校验失败变成成功。Escape、tab 切换、close、销毁、stale、lock、图结构变化或最终拒绝仍取消且不提交；pointer
capture继续在所有终止路径释放。单卡两侧`14` logical-px全卡高edge hit lane、居中`4 x 30` logical-px
grip、最近边缘仲裁、单卡hover/cursor、Delete、per-Clip V/A resource leaf与无障碍`DEFERRED`边界不变。

本局部 owner 细化不需要新 ADR。若必须把 bounds 变成公共 API/Project 状态、在 Qt 复制领域校验、引入
异步等待或每次 move mutation，立即停止并回到 Product/Architecture 门。

### 20.7 失败、隐私、延期项与后续实施顺序

| 情况 | 接受结果 |
| --- | --- |
| 偏好读取 v1/未知版本/损坏值/非法 ratio | 直接使用当前尺寸档默认；不迁移、不回写、不使用 fallback，也不猜测 opaque splitter bytes。 |
| 有效 v2 偏好写入失败 | 保留当前会话几何和上一个有效 v2 持久值；不污染 Project、history、dirty、revision 或 Diagnostics owner。 |
| resize/collapse 被 Escape、close、tab 销毁或 stale runtime 打断 | 立即停止装饰动画并拒绝迟到 callback；不补提交 preference，不复活 pane 或 tab。 |
| renderer/resource degraded | 保留底层两Clip/Track、稳定单卡几何、唯一hit surface和既有per-Clip V/A状态；不启用fallback、第二feed或假媒体。 |
| linked companion edit rejection | lock、collision、source或stale的既有typed拒绝在同一张card显示完整作用范围、原因与恢复反馈；不显示隐藏member错误，不复制校验或提交半结果。 |
| privacy | layout record 不含工程/标签/路径/媒体/任务 identity；render leaf 不含 path、bytes、raw exception、callback 或 correlation；无网络同步。 |

`DEFERRED`（006B形成时）：真实 Media Panel、Source Monitor、AI Panel、waveform、filmstrip、decoder/派生媒体、全部无障碍
实现与验收（包括 keyboard-only、accessible action、NVDA/Narrator、High Contrast、字体/DPI 无障碍投影）、尚未交付
pane 的 focus command，以及任何正式 Qt Quick Timeline cutover。条件槽在对应
Product/owner/command/Contract 与实现门完成前保持未物化。

006B形成时后续实施顺序如下；当时没有会改变下游路线的设计 `FRONTIER`。各批按单一可验证结果、owner边界和原子性组织，本 006B
不授权这些代码改动；当前 C4状态由006D登记：

| 后续批 | 单一目标与允许文件 | 自动测试 | 正式 GUI smoke |
| --- | --- | --- | --- |
| `IMPL-DESKTOP-WORKSPACE-SPLITTER-006C1` | 只建立当前真实 Program、Program Settings/Export Dock 与 Timeline 的 Root/Upper splitter；允许 `src/movix/ui/qt/product_shell.py`、`src/movix/ui/qt/_workspace_layout.py`、`tests/ui/test_qt_workspace_window.py` | topology、minimum、current command identity、无条件槽占位、diff/API/依赖扫描 | `movix`：1920/1280/1024 拖拽、Dock 互斥、Timeline 不消失、close/error 不延迟 |
| `IMPL-DESKTOP-WORKSPACE-PREFERENCE-006C2` | 只建立 application-private versioned ratio/collapse record；允许 `src/movix/ui/qt/application.py`、`src/movix/ui/qt/_workspace_layout.py`、`src/movix/ui/qt/_workspace_layout_preferences.py`、`tests/ui/test_qt_application_entry.py`、`tests/ui/test_qt_workspace_window.py` | round-trip、损坏/未知版本、auto/manual 区分、禁止 Project/QSplitter opaque bytes | `movix`：三档重启恢复、损坏偏好安全默认、Project dirty/revision 不变 |
| `IMPL-DESKTOP-WORKSPACE-VISUAL-A11Y-006C3` | 原批次尚未按`006N`正式重收口；后续只能另行接受为普通视觉/pointer批。splitter focus/accessible separator、keyboard resize/collapse和无障碍测试为`DEFERRED`。 | 当前工作树的无障碍专属代码/测试不作为完成证据；重收口前不得接受006C3实现 | 待重收口后只做普通视觉/pointer smoke；keyboard、无障碍DPI/字体和NVDA路径为`DEFERRED` |
| `IMPL-TIMELINE-LINKED-AV-HANDLES-006M` | 006M/006MR只保留已验证的pointer生命周期与hard-stop事实；其双member painting与分轨hit oracle已由006S替代，不得继续补丁式扩展。keyboard focus、keyboard trim mode、accessible action/text和相关测试为`DEFERRED`。 | 历史两轨可见结果随后由006T原子删除并替换；当前006T状态见下方`VERIFIED`登记 | 无独立GUI门；历史上并入006T单卡smoke |
| `IMPL-TIMELINE-LINKED-AV-VISUAL-006C4` | `SUPERSEDED BY IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T`（历史已完成替换）；不得按旧pair painting或非相邻cue继续实施。 | 不适用 | 不适用 |
| `IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T`（历史实施任务，`VERIFIED`） | 已原子替换两轨可见路线，并把既有typed编辑拒绝经private app result/Qt composition转发到单卡；实现文件与聚焦测试范围沿用本行原登记。 | 底层两identity/Track保持；单卡/单hit surface；整卡普通/修饰键选择；旧member/pair selection oracle已迁移；companion-only Audio Track省略；独立音频Track显示且linked audio不重复；Video pointer primary；unbound/binding_mismatch/mixed仍为单卡V/A per-Clip leaf；companion拒绝以既有typed code单卡反馈；unlink/Undo；body/handles move/trim/split/delete/hard-stop；旧路线与假媒体/raw hex扫描已登记 | 现有源码与测试证明该实现；当前正式`movix`单卡GUI范围已由`008G3 = VERIFIED`覆盖，不扩写为`Accepted`或完整Timeline Product完成；005B全资源状态矩阵与无障碍仍为`DEFERRED` |
| `VERIFY-DESKTOP-WORKSPACE-REDESIGN-006C5` | 历史006T回流后不改生产文件；只运行聚焦/相关UI、全量pytest、旧路线和范围扫描 | 全量pytest、`git diff --check`、public API/依赖/第二owner/Project persistence及双可见路线删除扫描 | 当前Workspace与006T正式GUI范围已由`008G3 = VERIFIED`覆盖；005B全资源状态矩阵、无障碍DPI/字体与其他无障碍验收仍为`DEFERRED` |

本决定不需要新 ADR：它消费而不改变 ADR-0005 的 Spectrum/Fluent authority，也不改变 ADR-0007 的
QML/leaf 边界。若后续实现必须新增 Product command/owner、Project 持久化、QML 主壳、第二 Theme owner、
Preview/Export policy、decoder、pair-level resource state，或必须合并 Clip identity、建立第二 observation feed/
renderer/fallback，立即停止并重新进入 Product/Architecture/ADR 门。该登记形成时 checkpoint 是“集成未完成，
不得合并或发布”；本 Accepted 只关闭设计复审，不关闭当时的实现、GUI、Product 或发布门。当前 C4由006D收口。

### 20.8 `REVIEW-IMPL-DESKTOP-WORKSPACE-VISIBLE-SURFACE-006O1R = Accepted`

`REVIEW-IMPL-DESKTOP-WORKSPACE-VISIBLE-SURFACE-006O1R = Accepted`（2026-08-24）。本登记接受
`IMPL-DESKTOP-WORKSPACE-VISIBLE-SURFACE-006O1` 已接入正式 Workspace 第一屏的可见面；直接 Product
锚点是 `VIS-002`、`VIS-003` 和 `WP-SC-018`。品牌渐变的唯一 authority 仍是 ADR-0005 §3.1 与
`REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I = Accepted`，本登记不扩张该语义。

- `VERIFIED`：既有 Movix Chrome brand slot 中的静态、非交互 16px mark 已实现，且是当前生产 consumer；它只通过唯一 Theme
  owner 的 QSS placeholder 消费既有五段品牌 ramp：`brand_blue`、`brand_blue_violet`、`brand_violet`、
  `brand_action_end`、`brand_magenta`。它不是 Window Chrome 背景、胶囊、glow 或通用品牌填充，也不是通用 action、Export、Timeline、Clip、
  playhead、selection 或 resource state 的样式来源；没有新增 token、raw hex 或第二 Theme owner。
- `VERIFIED`：紧凑、非交互的 Program Monitor、Secondary Tool Dock 和 Timeline 标题带已分别包裹既有真实
  Program、Dock 和 Timeline widget；标题仅为标签，不是 tab、按钮或 Command 入口。Secondary Dock 标题只会
  随既有 stack 中的真实 Program Settings 与 Export 页面切换，不物化 Media、Source、AI drawer/chat 或其他假 pane。
- `VERIFIED`：根/上层 splitter、application-private 布局偏好、既有 Router 与 QAction identity、Export
  exactly-once 和 StatusBar 位置保持不变；新增视觉 wrapper 不改变 Program、Dock 或 Timeline 的 widget identity、
  Router 或生命周期。既有 120/140ms 动效和 reduced-motion 行为不变。
- `VERIFIED`：聚焦自动验证为 167 passed、22 warnings、0 skipped；Window Chrome、Workspace、Theme 与
  Export UI 测试均由真实 PySide6 执行。用户随后以正式
  `movix "E:\Movix-NPE-Smoke-001\projects\B\B-relative.movix"` 在 1920x1080、1280x720、1024x680
  复核，Program 与 Timeline 持续可见，splitter、Dock 折叠恢复、Export 开关和 StatusBar 均通过，且无假 pane、
  卡死或控制台 traceback。

`DEFERRED`：本接受不代表完整 Desktop UI、Timeline Clip、AI、Media、Source、waveform、无障碍或发布完成。
006MR/006MR1/006P1R已收口pointer生命周期与hard-stop；其历史两轨可见结果随后被006S否定并由006T替换，
006T当前状态为`VERIFIED`。该登记形成时 integration checkpoint为“集成未完成，不得合并或发布”；完整正式
`movix`单卡GUI矩阵在当时继续`DEFERRED`，当前 C4由006D收口。

### 20.8a `REVIEW-DESIGN-DESKTOP-GRADIENT-AI-SHELL-007B-ACCEPT = Accepted`

本登记正式接受 007B、007B1、007B2 的 Product/ADR/Architecture 设计边界，直接
Product 锚点为 `AIE-REQ-198` 与 `AIE-SC-041`。它只登记设计 Accepted；007C 的当前
实现与测试状态由第 20.8b 节单独收口，007D 与完整 Desktop UI 不在本登记范围。

- `VERIFIED`：允许受限五段 brand ramp 的真实主操作 consumer 只有
  `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START`。两者必须服从
  ADR-0005 的 normal/hover/pressed/disabled/focus/reduced-motion QSS 矩阵，并只消费
  既有五段 ramp、既有 disabled semantic 与独立 focus ring；不新增 token、hex 或
  generic selector。
- `HISTORICAL / SUPERSEDED`（2026-11-17）：该登记中的 Movix AI reserved shell（Upper splitter
  最右侧、`280–320px` 展开 / `36px` rail、唯一 private 折叠控制、不含输入）已由 `4.3.0a` 的助手按需
  呈现取代；`007D`/`007D1` 只保留当时的实现身份，不再是当前 UI 规范。
- `VERIFIED`：当前不物化 AI workflow。未来真实 AI workflow 必须原位替换 reserved body，
  并删除 reserved-only 路线；这是独立 `FRONTIER`，不因本登记获得实现授权。
- `VERIFIED`（007B2/007D/007D1 形成时的历史范围）：007B2 规定 layout preference 使用 v2
  唯一 reader/writer；v2 codec 的当前实现已由`007D`/`007D1`标记为`VERIFIED`，v1 不是
  migration input；v1、未知版本、损坏值、非法 ratio、缺失 slot 或 minimum 冲突直接使用当前
  尺寸档默认值，不迁移、不回写、不使用 fallback。007D/007D1已删除或重写旧 v1 codec
  oracle，只保留当时的 v2 生产路线；不将该私有 layout codec 扩写为真实 AI workflow、公共 API、
  Project/schema 或完整 Desktop UI 完成。

该 v2-only 历史记录不再作为 Media 扩展后共享 record 的 current preference oracle；`009A1` 的
第 20.15 节只在同一 `_WorkspaceLayoutPreferences` owner 内将该 record 原子推进为 v3，并保留
root、Dock 与 AI 的既有语义。`009A1` 形成时“当前代码仍是 v2、只做设计登记”的文字只保留为
形成时历史语境；当前 v3 codec 与 Media reserved shell 的实现状态由第 20.16 节的
`REVIEW-IMPL-DESKTOP-MEDIA-RESERVED-SHELL-009B = VERIFIED` 登记。

状态矩阵沿用 ADR-0005：正常只投影静态 UI，不改 Project/history/dirty/revision；失败
沿用既有 Theme startup/sink 的 fail-closed 边界且偏好非法记录直接使用本档默认；取消
不提交偏好或业务 mutation；降级只把装饰过渡归零并保留 `36px` rail；隐私不读取、记录
或上传 AI、Project、路径、媒体、provider 或网络状态。

本设计登记发布时的下一门是 007C；其实现现已由第 20.8b 节接受。007D（reserved
shell 与 v2 codec 实现）和 007E（Windows GUI 验证）在本设计登记中均为
`DEFERRED`；当前状态以第 20.8b 节为准，AI 能力与完整 Desktop UI 不在本登记范围。

### 20.8b `REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted`

`REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted`（2026-08-25）。
本登记复审并接受 007C 的局部 QSS 实现与契约测试；直接 Product 锚点为
`AIE-REQ-198`、`AIE-SC-041`、`VIS-002` 与 `VIS-003`。

- `VERIFIED`：当前 gradient consumer 恰为 Welcome New/Open、Chrome 静态 16px mark、
  `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START`。后两个 consumer
  只由 `QPushButton#program-settings-apply` 和 `QPushButton#movix-export-start` 两组精确
  objectName selector 命中；普通 `QPushButton` / `QToolButton`、其他 Export 控制和
  selected 状态不命中 gradient selector。
- `VERIFIED`：normal、hover、pressed 与 focus 均使用静态
  `brand_blue -> brand_blue_violet -> brand_violet -> brand_action_end -> brand_magenta`
  五段 ramp。normal 预留稳定 `2px transparent` border；hover、pressed 与 focus 分别
  使用 `accent_hover`、`brand_blue_pressed` 与独立 `focus_ring`。disabled 及
  disabled:hover/pressed/checked/focus 组合态由更具体且靠后的 selector 覆盖为
  `panel` / `text_disabled`，无 gradient；没有 transition、pulse、shine、位移或循环。
- `VERIFIED`：复验为 `159 passed`、PySide6 零 skip；QSS placeholder 与 35 项 token
  完全匹配，且无新增 token、raw hex、`setStyleSheet`、第二 Theme owner或公共导出。
  代码与测试改动只位于 007C 允许的 QSS 与语义主题契约测试。
- `VERIFIED`：`007D`与`007D1`已收口 AI reserved shell 与 v2 layout preference codec 的当前
  实现；它们仍只证明私有 UI 路径，不物化真实 AI workflow、AI command、输入、发送、消息、任务、provider、网络
  或 Project 状态。
- `VERIFIED`：`VERIFY-DESKTOP-WORKSPACE-CUMULATIVE-WINDOWS-GUI-008G3`已在恢复的Windows环境中由用户
  确认正式`movix`累计清单全部通过，关闭当前完整`007E`矩阵；不登记截图、重复次数、实际DPI或逐尺寸日志。
- `FRONTIER`：真实 AI workflow 继续独立于上述 UI 路径，不因`007D`/`007D1`、007CR、007G、007G1、007H或007E1
  获得完成声明。

该段登记保留历史发布顺序：007D 后继续累计 007E，007F接受后的历史实施顺序为
`007G -> 007H -> 007E`。当前`007G`、`007G1`、`007H`、`007E1`及`008G3`均为`VERIFIED`；
007E累计人工门已关闭，但仍不表示完整 Workspace、Desktop UI、Product、可合并或可发布。

### 20.9 `REVIEW-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-REOPEN-006S = Accepted`

`REVIEW-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-REOPEN-006S = Accepted`（2026-08-25）。本登记复验006R，
直接Product锚点为`TE-REQ-021A`、`025`–`030`、`042`、`049`、`049A`、`050`、`056`–`060`、`078`、
`085`、`086`及`TE-SC-003`、`007`–`010`。

- `REOPEN TE-REQ-026A`、`REOPEN TE-REQ-026B`、`REOPEN TE-SC-003`、`REOPEN TE-SC-007`、
  `REOPEN TE-SC-008`、`REOPEN TE-SC-009`、`REOPEN TE-SC-010`。
- `SUPERSEDE two visible members / two hit regions / cross-track shared frame / direct Video-or-Audio primary /
  non-adjacent alternate cue WITH one visible composite card / one card hit surface`。
- `VERIFIED`：底层两个Clip/Track、link、per-Clip resource visual、Project/history/revision、Program音频贡献、
  既有linked原子编辑与hard-stop足以支持该投影；无需新的pair state、schema、公共API、owner或ADR。
- `VERIFIED`（006S形成时）：当时工作树仍绘制两张member card并保留分轨hit surface，因此006S只接受设计，不接受当时实现，
  也不关闭自动测试或正式GUI门。

| 状态 | 006S接受结果 |
| --- | --- |
| 正常 | Video lane显示一张card；Video Clip为primary、Audio Clip为companion；一组body/handles驱动既有原子编辑；有独立音频才显示Audio Track，linked audio不重复绘制。 |
| 失败 | 任一底层成员lock、collision、source或stale校验失败时整体拒绝；不留下半投影、半mutation或history。 |
| 取消 | Escape、tab/close/销毁或stale撤销单卡feedback并释放pointer capture；Project/history/revision不变。 |
| 降级 | 保留稳定单卡、唯一hit surface、linked标记及per-Clip V/A诚实状态；无真实媒体结果时不伪造。 |
| 隐私 | render leaf不取得path、bytes、raw exception或correlation；HTML只作视觉参考，不复制假媒体、raw hex或第二样式owner。 |

`DEFERRED`（006S形成时）：真实filmstrip/waveform/decoder/cache、keyboard/accessibility、Qt Quick cutover及完整Timeline Product
仍不在006S范围。历史下一安全动作曾是006T原子替换；该历史任务现已回流为`VERIFIED`，当前正式`movix`
单卡GUI范围已由`008G3 = VERIFIED`覆盖。

### 20.10 `REPAIR-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-006S1 = Accepted`

`REPAIR-DESIGN-TIMELINE-LINKED-AV-SINGLE-CARD-006S1 = Accepted`（2026-08-25）。本修复保持006S的单lane、
单card结果，并显式`REOPEN TE-REQ-026`、`REOPEN TE-REQ-027`、`REOPEN TE-REQ-028`：

- `SUPERSEDE direct member primary / modifier member toggle / partial pair selection / exact media binding snapshot
  rejection WITH whole composite-card selection / fixed Video Clip pointer primary / link-derived Audio companion /
  structural-link projection independent of media binding`。
- `VERIFIED`：Core合法`AVClipLink`已证明两个MediaClip、Track角色、共同Timeline/Asset presentation range；binding
  是否存在不参与link合法性，editing snapshot也不保存binding。单卡无需修改Core/editing、Project schema或公共API。
- `VERIFIED`：linked选择只通过Video Clip identity进入既有owner，Audio Clip由link派生为companion；用户只看见整卡
  selection。unlink后两个Clip恢复独立选择，Undo后重新组合；不存在pair selection truth。历史006T已删除private
  `_TimelineSelectionVisualPair`、`pair_highlight`及Audio member selection projection，整卡选择只由Video identity与link派生。
- `VERIFIED`：`unbound`、`binding_mismatch`及mixed binding继续按两个opaque Clip key投影per-Clip V/A visual；
  companion的lock、collision、source或stale拒绝由既有typed owner决定并在单卡反馈中显示。
- `VERIFIED`：当前private drag result与Qt composition已拥有拒绝返回和Scene引用；历史006T已在上述private边界保留
  既有typed cause code并转发给单卡瞬态反馈。禁止解析message、建立新公共错误API或把renderer变成校验owner。

本修复不接受当时的双可见实现，也不新增代码、测试、ADR、Contract、schema、公共API、QML、媒体派生实现或无障碍
范围。006T曾按本节重新发布，现已登记为`VERIFIED`；当时在单卡实现原子替换、自动门与正式GUI门通过前，changeset
不得提交、合并或发布。当前正式GUI范围随后已由`008G3 = VERIFIED`覆盖。

### 20.10a `IMPL-TIMELINE-LINKED-AV-SINGLE-CARD-PROJECTION-006T = VERIFIED`（历史实现状态）

本节只登记006T的`VERIFIED`当前实现事实，不把006T扩写为Architecture/Product `Accepted`，也不把它扩写为完整正式GUI完成。

- `VERIFIED`：`src/movix/ui/viewmodel/_timeline_render_projection.py` 当前由一个`_TimelineRenderCard`承载
  linked pair，卡片锚定Video lane，固定Video primary与Audio companion；两个底层Clip仍以各自opaque visual key
  提供per-Clip V/A resource visual，未ready时保持既有诚实placeholder。
- `VERIFIED`：当前selection projection把Video或Audio member输入收敛到同一张card，并只保留一个Video primary；
  `src/movix/ui/qt/timeline_scene.py`按snapshot card建立一个Scene item。现有
  `tests/ui/test_timeline_render_projection.py`与`tests/ui/test_qt_timeline_resource_runtime.py`已迁移到单卡、
  双resource visual、unlink/selection与单卡paint断言；当前`src/`与`tests/`不再包含旧
  `_TimelineSelectionVisualPair`/`pair_highlight`实现或其member selection oracle。
- `VERIFIED`：linked companion的typed拒绝在既有private result/Qt composition边界回到Video card反馈；不解析
  message，不新增公共错误API，不把Scene变成Core/editing校验owner。

| 状态 | 006T `VERIFIED`实现结果 | 不变量 |
| --- | --- | --- |
| 正常 | 单卡、单hit surface、Video primary、Audio companion与per-Clip V/A placeholder/resource visual已投影。 | 成功编辑仍由既有owner一次提交；Project/history/dirty/revision不因projection改变。 |
| 失败 | linked companion的lock、collision、source或stale拒绝保留既有typed原因，并在单卡反馈。 | 不发布半pair、半selection或半mutation。 |
| 取消 | Escape、tab/close/销毁或stale沿用既有撤销、capture释放和late-result discard。 | Project/history/dirty/revision不变。 |
| 降级 | 当前只消费per-Clip诚实placeholder；该`VERIFIED`实现未由006T伪造真实filmstrip/waveform/decoder/cache。 | 真实媒体能力与缓存继续由未来`movix.media` owner负责。 |
| 隐私 | Scene/render leaf只消费opaque key与已投影leaf值。 | 不取得媒体path、PCM、decoder、cache、Project真相或raw exception。 |

当前正式`movix`单卡GUI范围（窗口尺寸、窄卡、focus、release、视觉状态与无traceback）已由
`008G3 = VERIFIED`覆盖；本登记不补造实际DPI、逐尺寸日志、截图或重复次数。无障碍keyboard/focus/action/text与完整Product仍保持`DEFERRED`。006MR1R与007H的hard-stop、取消、
stale、一次提交、Project/history/dirty/revision边界不因本登记改变。

### 20.10b `IMPL-TIMELINE-LINKED-AV-REFERENCE-CARD-VISUALS-008B = VERIFIED`（实现与当前正式GUI范围均已验证）

当前源码与已登记测试已证明008B实现了当前诚实per-Clip placeholder上的局部视觉接线：一张linked A/V composite
card、唯一body/start/end handles、14 logical-px全卡高edge hit lane、每端居中的`4 x 30` logical-px grip，以及008A已锁定的
normal/card hover/edge hover/pressed/selected/active-trim视觉状态。窄卡最近边优先、正中等距按body、所有几何和
指示器按logical px稳定且不随zoom缩放；这些视觉决定不在008B重开。

008B不实现或伪造真实filmstrip、waveform、decoder或cache；不画随机/静态装饰波形，不借用Preview decoder，不新增
pair resource state、第二resource feed、公共API、Project/schema、媒体owner或无障碍入口。真实媒体artifact继续
`DEFERRED`；当前正式`movix`GUI范围已由`008G3 = VERIFIED`累计人工门覆盖；无障碍继续`DEFERRED`。006MR1R与007H的hard-stop、
取消、stale、一次提交、Project/history/dirty/revision边界继续不变。`008H = VERIFIED`只修复同轨两个不同Clip
共享接缝时的拉手消歧：左侧命中左Clip end、右侧命中右Clip start，中心沿用最后已证明进入侧，无证据时不猜测，
press后冻结目标；selection不参与判定。用户已完成正式入口人工复验。

### 20.11 `REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`（历史实现范围；当前 C4见20.13）

`REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`（2026-08-25）。本登记正式接受
Settings / Secondary Tool Dock 常驻与统一 pointer hard-stop 设计，并同步当前实现差距。直接 Product
锚点为 [`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 的
`WS-001`、`VIS-003`、`SET-001`，[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)
的 `TE-REQ-049`、`TE-REQ-050`、`TE-REQ-056`、`TE-REQ-057`、`TE-SC-007`、`TE-SC-008`，以及
[`AI_EDITING_REQUIREMENTS_V0_1.md`](../product/AI_EDITING_REQUIREMENTS_V0_1.md) 的 `AIE-REQ-198`、
`AIE-SC-041`（仅作布局边界核对）。本登记只接受设计 authority；不修改代码、测试、Project/schema、
公共 API、第二 layout owner、第二 Timeline 编辑路线或完整 Workspace Redesign 完成状态。

#### 20.11.1 Settings 常驻边界

正式替换为：

`SUPERSEDE Secondary Tool Dock automatic collapse at 1280/1024 WITH visible-by-default Secondary Tool Dock at every currently supported desktop width >= 1024 logical px; manual collapse only`。

- `DECIDED`：当前支持的 `1920`、`1280` 和 `1024` logical-px 档均不得因窗口尺寸档自动隐藏
  Settings 所在的 Secondary Tool Dock。Dock 仍是 Program Settings/Inspector 与 Export 的唯一共享容器；
  Export 页面切换不创建第二 Dock 或 owner。
- `DECIDED`：当前最小桌面窗口同时容纳 Program minimum `480` logical px 与 Dock minimum
  `360` logical px；Dock 内容内部滚动，Source/Program 继续使用已接受的 monitor 切换边界；
  不得以尺寸档自动隐藏 Settings。助手侧边栏只在空间允许时呈现（见 `4.3.0a`）。
- `DECIDED`：只有用户明确把 Dock pointer 拖到折叠边界，或使用既有 private 折叠控制，才设置
  `manual collapse`。window resize、size class 变化和 Export 都不是手动折叠，也不得写入或清除该偏好。
- `SUPERSEDED`（2026-11-17）：AI reserved shell 的 `36px` rail 投影已由助手按需呈现取代
  （见 `4.3.0a`）；助手不改变 Settings 常驻或 Secondary Tool Dock owner。手机和小于当前
  `1024` logical px 的布局策略为`DEFERRED`。

#### 20.11.2 统一 pointer hard-stop

正式替换为：

`SUPERSEDE bounded pointer visual overshoot followed by release-time rebound WITH continuous nearest-legal-boundary hard stop during pointer movement and an equivalent clamped release intent`。

统一规则如下：

| 情况 | Accepted 结果 |
| --- | --- |
| 连续数值 minimum/maximum 或其他合法范围 | pointer 越界时可见几何和值固定在最近合法值；pointer 返回合法范围后立即恢复跟随。 |
| pointer 继续越界 | 组件不继续改变，不出现越界视觉后再回弹。 |
| release | 只提交一次钳制后的合法 intent；若已经位于边界，release 不产生空提交、history、revision 或偏好写入。 |
| 快速/慢速/单跳/多步/release-only | 在可比较场景中使用同一 press 起点和最终 pointer 结果，得到一致的投影与提交结果。 |
| cancel、Escape、stale、close、owner 失效 | 恢复最后确认状态，释放 pointer capture，不产生回弹动画或迟到 mutation。 |
| locked、collision、不兼容轨等离散非法目标 | 保留最后可证明合法的 projection；release 不产生 mutation，不把离散非法目标伪装成连续边界。 |
| Qt 原生 slider、scrollbar、spinbox 等 | 继续消费其真实 `minimum`/`maximum`；不新增延迟纠正路线。 |
| Window resize | 继续由 Qt/OS system resize 与 `minimumSize` 拥有；不新增手写 geometry fallback 或释放后修正。 |

UI 只能消费真实 owner 给出的边界，不复制 Project、collision、source、lock 或时间领域校验。连续
边界由 owner 提供最近合法值；离散非法目标由 owner 保留最后可证明合法 projection。pointer hard-stop
是 transient visual/proposal 边界，不是每次 move 的 Project mutation，也不是 fallback 校验。

#### 20.11.3 007F/007H形成时的 owner、状态与差距（历史记录）

| 责任 | 唯一 owner / 非 owner 边界 |
| --- | --- |
| Settings / Program data | `ProgramSettings` 与每标签 `ProjectSession` / `movix.editing` 继续拥有 Project、history、dirty、revision 与 commit；Dock 不保存第二份 Settings。 |
| Dock geometry / preference | 现有 application-private `_WorkspaceLayout` 与 v2 preference adapter 继续拥有布局投影和偏好；不进入 Project JSON、history 或公共 API。 |
| Timeline pointer bounds | `007H = VERIFIED`：private app Timeline editing owner 在 press 时冻结当时同轨合法时间 bounds 并提供既有 typed intent；007H形成时的`TimelineScene`只消费 transient geometry。Core/editing仍拥有最终 collision、stale、原子性与 revision 判定。跨轨 target、track lock、source 或 link 校验不转移给 Scene，也不属于007H。 |
| Export | 既有 `Workspace`/Router/Export owner 继续拥有 Export；Export 只切换同一 Dock 的页面或可见投影，不创建第二 Dock、writer 或 history。 |

| 状态 | 结果与状态词 |
| --- | --- |
| 正常 | `VERIFIED`：Dock 在 `>=1024` logical px 可见；007H的同轨 body move hard-stop只改变 transient proposal，成功 release 才经既有 Project transaction 提交一次。 |
| 失败 | `DECIDED`：owner 无法证明当前同轨 bounds、Project/graph失效或最终校验失败时取消；Project、history、dirty、revision与最后确认几何不变。不存在的跨轨或track-lock路径不伪造为当前失败分支。 |
| 取消 | `DECIDED`：Escape、cancel、stale、close、owner失效释放 capture并恢复最后确认状态；无动画回弹。 |
| 降级 | `DECIDED`：Dock 内容可内部滚动；助手侧边栏在空间不足时改以浮窗呈现（`4.3.0a`）；小于当前支持窗口/手机策略为`DEFERRED`。当前不存在cross-track或track-lock pointer降级路线；两项能力分别保持`DEFERRED`。 |
| 隐私 | `DECIDED`：本登记不增加数据流；布局偏好不含Project、路径、媒体或任务identity，pointer transient不进入Project JSON、日志上传或网络。 |

现状必须保持可区分：

- `VERIFIED`：linked A/V trim hard-stop 已由 `REVIEW-IMPL-TIMELINE-TRIM-BOUNDARY-HARD-STOP-006MR1R = Accepted`
  接受；007F 不重新实现、不扩大其 owner，不把它写成尚未完成。
- `VERIFIED`（007H形成时）：当时`TimelineScene`仅创建`target_track_id=None`的 body move intent，当时`Track`/`Project`
  不拥有track lock字段或持久语义。因此该历史 pointer 路径只会水平留在每个成员已有轨道；它不具有跨轨
  target或track-lock enforcement路径。
- `VERIFIED`：007H已实现当前同轨水平 body move的拖动期 hard-stop，精确范围仍由第20.11.3a节唯一拥有；
  trim只做回归验证。跨兼容轨pointer targeting与track-lock pointer enforcement仍保持`DEFERRED`，直到
  真实Project owner、持久语义和正式production pointer target路径获准实施。
- `VERIFIED`：`007G`已收口 Program `480`、Dock `280`、AI `36`及 root/timeline minimum 的 Workspace
  splitter pointer hard-stop，并删除尺寸档驱动的 Dock 自动折叠；`007G1`已完成该范围复审。两个 UI 测试文件
  完整门为`165 passed、22 warnings`，007G1聚焦门为`31 passed、110 deselected`，hard-stop专项为`12/12 passed`；
  PySide6实际执行，`compileall`与`git diff --check`均通过。二者均为`VERIFIED`，不改写为`Accepted`。
- `VERIFIED`：`007E1`已完成原失败点的针对性正式入口人工复验；自动证据为聚焦`9 passed`、
  `test_qt_workspace_window.py`的`159 passed、22 warnings`、`test_qt_application_entry.py`的`24 passed`与
  `test_workspace_commands.py`的`86 passed`，PySide6实际执行且无skip，`compileall`与`git diff --check`均通过。
- `VERIFIED`：`VERIFY-DESKTOP-WORKSPACE-CUMULATIVE-WINDOWS-GUI-008G3`已由用户确认正式`movix`累计清单
  全部通过，关闭当前完整007E Windows GUI矩阵；007F、007G、007G1、007H、007E1及008G3仍不等同
  完整Workspace Redesign、完整Desktop UI或Product完成。
- `CONFLICT`：本轮未发现 Product、Accepted Architecture、ADR、Contract 与上述接受结果的真实来源冲突。
  若未来扩大007H范围而需要公共API、Project/schema、第二layout owner、第二Timeline编辑路线、手写window resize
  fallback，或加入跨轨target/track-lock enforcement，必须停止并回到战略门。跨轨target enforcement已由`IMPL-TIMELINE-CROSS-TRACK-MOVE-056 = Accepted`（第20.11.3b节）重开并接受，不再需要新的战略门；track-lock pointer enforcement仍按既有Track Lock实现边界处理。

#### 20.11.3a `REPAIR-DESIGN-TIMELINE-BODY-MOVE-HARD-STOP-SCOPE-007H0 = Accepted`

`REPAIR-DESIGN-TIMELINE-BODY-MOVE-HARD-STOP-SCOPE-007H0 = Accepted`（2026-08-25）只修正
007H的实施范围，不降低[`TE-REQ-056`](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)的长期用户结果，
也不重新打开006MR1R trim owner。

`SUPERSEDE`（2026-09-29，随 `TE-REQ-056` free drag visual 收口）：007H0 下文针对“当前水平同轨
body move 的拖动期 collision 连续区间 hard-stop”的 pointer 钳制已由当前 body Move 的 free drag
visual 取代。基础 body Move（同轨与非主轨之间）的拖动期唯一硬边界是 Timeline `0`；目标轨 collision、
locked/kind 不兼容与离散空隙在 release candidate 阶段由同一 app final-state 候选与最终
`MoveClipsEdit`/Core collision owner 判定，不再以 press 时共同合法时间区间钳制整个手势。007H0 保留的
press-time owner、私有 immutable 冻结、单次提交、cancel/stale/Escape/切标签零副作用与 linked 原子性
仍然有效；trim 与主轨磁性 Move 的 hard-stop/app-owned boundary 不受本 supersede 影响。本节下面的
`VERIFIED`/`DEFERRED` 条目与状态矩阵保留为 007H0 形成时的历史证据，不再拥有当前基础 body Move 的
拖动期 collision 边界。

`SUPERSEDE 007H coverage of current lock and incompatible-track pointer paths WITH current horizontal same-track
body-move hard-stop; cross-track targeting and track-lock pointer enforcement remain DEFERRED until their real
owners and production pointer paths exist.`

- `VERIFIED`（007H形成时）：当时`TimelineScene`的 body move release intent固定为`target_track_id=None`；当时`Track`
  和`Project`没有track lock字段或owner。因而该历史路径只可将primary Clip及其link-derived companion
  水平留在各自原有Track，不能诚实地声称已经存在跨兼容轨或lock pointer分支。
- `VERIFIED`：private app `TimelineEditCoordinator`在press时以exact edit version、primary Clip和完整
  structural link快照生成私有、不可变的 body-move bounds。每个真实成员Track以该成员前一item结束时间、
  后一item开始时间减该成员时长形成其所在合法连续区间；下界至少为`Time.zero()`。linked pair必须取两个
  成员Track区间的交集，不能只按可见Video card或任一单独Track计算。
- `VERIFIED`（007H形成时）：`TimelineScene`只消费上述bounds来钳制transient overlay和release intent；不得读取Timeline、
  计算collision、解析source或link，也不得新增target Track命中。release只提交一次钳制后的既有
  `target_track_id=None` intent；钳制结果等于press起点时不创建intent，因此不产生history、dirty或revision。
- `DEFERRED`：跨兼容轨pointer targeting与track-lock pointer enforcement不属于007H。它们继续保留
  `TE-REQ-056`的长期要求，直到Project的唯一owner、持久lock语义和正式production pointer target路径均
  获准实施；不得以UI估算、metadata、公共API、Project/schema、fallback或第二编辑路线代替这些前置条件。

| 状态 | 007H接受结果 |
| --- | --- |
| 正常 | press后同轨body move始终投影到共同合法连续区间的最近边界；pointer回到区间后恢复跟随。release仅一次提交钳制后的现有intent，linked pair保持既有原子提交。 |
| 失败 | 无法在press时证明bounds、link/member/Project在最终commit时失效，或editing拒绝时，恢复最后确认状态；Project、history、dirty和revision不变。collision不是Scene自己的错误分支。 |
| 取消 | Escape、stale、tab/close、owner失效和显式cancel都清除overlay、释放pointer capture并恢复最后确认状态；不得有迟到intent或mutation。 |
| 降级 | 没有cross-track或track-lock pointer fallback。当前同轨路径以外的用户结果保持`DEFERRED`，不显示虚假的target或lock反馈。 |
| 隐私 | bounds只含已有Clip identity、精确Time和已捕获的版本关联；不进入Project JSON、history、日志上传或网络。 |

#### 20.11.3b `IMPL-TIMELINE-CROSS-TRACK-MOVE-056 = Accepted`（跨兼容轨 Move）

`IMPL-TIMELINE-CROSS-TRACK-MOVE-056 = Accepted`（2026-09-11）正式重开并实施[`TE-REQ-056`](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)的跨兼容轨 Move；
`SUPERSEDE 007H's cross-track-target DEFERRED / must-return-to-strategy-gate condition WITH the accepted cross-track primary-only target selection below`。它不重开006MR1R trim、007H同轨hard-stop、Track Lock持久语义、Project schema或第二renderer。

- 用户结果：从真实composite card或单Clip body进行水平与垂直拖动时，pointer primary可以落到兼容的同类Track；普通跨轨 Move 中 linked companion与其余多选成员保持各自原Track，所有参与成员共享同一个精确Timeline时间增量；磁性主轨 Move 移出到已有副视频轨时，被移动 linked pair 的 Audio companion 按目标 Video 轨的真实 `AVClipLink` 配对移到其对应副音频轨（无唯一可证明配对时整体拒绝），pair保持link、source mapping、共同时间关系与原子性；隐藏Audio Track不做ordinal配对或不可见换轨；不出现第二Audio ghost或第二hit surface。
- owner边界：QML只处理几何与opaque visual key；唯一Python private render projection/adapter把可见lane的opaque key解析为真实Track ID；Core/editing继续拥有collision、lock、link、source、history、原子性与revision判定。adapter只消费app在pointer press时冻结的per-target合法时间区间，不拥有领域校验。
- 事务边界：一次release只提交一次final batch intent；Core `move_clips()`从同一个before Timeline构造唯一final Timeline并一次性校验；editing `MoveClipsEdit`表达完整选择移动，单项`MoveClipEdit`归一到同一batch primitive，不允许顺序单Clip move、私有Timeline重建、第二校验或fallback。
- 状态矩阵：正常release产生一个ProjectSession history entry并支持Undo/Redo与Program Monitor fresh refresh；连续负时间边界使用既有共同合法时间区间hard-stop；locked、collision、不兼容轨或非Track区域等离散非法目标保留最后可证明合法的projection且release不提交非法目标；无法在press证明bounds、owner失效、stale、Escape、切标签、关闭标签或前台丢失均无迟到intent或mutation，Project/history/revision/dirty/selection不变；隐私上只含opaque key、精确Time与已捕获版本关联，不新增持久化或上传。
- owner文件：`src/movix/core/editor.py`、`src/movix/editing/project_edits.py`、`src/movix/app/timeline_editing.py`、`src/movix/app/workspace_timeline_drag.py`、`src/movix/app/workspace_commands.py`、`src/movix/ui/qt/_timeline_quick_adapter.py`、`src/movix/ui/qt/product_shell.py`及对应Contract与测试。公共新增为Core `ClipMove`与editing `MoveClipsEdit`，已同步package `__all__`与API Map。
- 本登记为`Accepted`设计决定与自动实现范围，不代表完整Timeline、完整Desktop UI或Product完成；正式Windows物理console可见窗口人工验收保持`DEFERRED`。

#### 20.11.4 形成时状态与后续人工门（历史记录）

`007D`与`007D1`当前实现均为`VERIFIED`，但只收口 AI reserved shell 与 v2 layout preference codec 的私有
UI路径，不物化真实 AI workflow；真实 AI workflow 继续为`FRONTIER`。`007G`、`007G1`、`007G2`与`007H`
均为`VERIFIED`；007G与007G1不改写为`Accepted`。下表保留这些实施范围及其验证边界，不能误读为当前待实施门。

| 状态门 | 单一目标 | 允许文件 | 聚焦验收与停止线 |
| --- | --- | --- | --- |
| `007G` Settings 常驻与 Workspace splitter hard-stop（`VERIFIED`；历史实施范围） | 删除尺寸档驱动的 Dock 自动折叠；让 Settings/Dock 在 `1920/1280/1024` 保持可见；对 root/upper/AI splitter 的连续 minimum/maximum pointer 几何实施持续 hard-stop，并保留既有 AI `36px` rail、manual collapse 与 v2 preference owner。 | `src/movix/ui/qt/_workspace_layout.py`、`src/movix/ui/qt/_workspace_layout_preferences.py`、`tests/ui/test_qt_workspace_window.py`、`tests/ui/test_qt_application_entry.py` | 聚焦 splitter 快速/慢速/单跳/多步越界、回入范围、manual collapse、resize、Export、偏好 round-trip 和 Project/history/revision no-op；扫描旧自动折叠路线。若需要 window geometry fallback、第二 preference/layout owner、Project 写入或把 resize/Export 写成 manual collapse，标记`CONFLICT`并停止。 |
| `REPAIR-IMPL-DESKTOP-AI-SPLITTER-ADJACENT-BOUNDARY-007G2`（`VERIFIED`；修复范围） | 在 AI splitter 相邻 Dock 边界上保持 press 时 Program 几何不变；有可用空间时只移动相邻 Dock 边界，`1024 x 680` 无可用空间时保持原几何；manual-collapsed Dock 始终为零。 | `src/movix/ui/qt/_workspace_layout.py`、`tests/ui/test_qt_workspace_window.py` | 方向与 fast/slow/multi-step/release-only 拖动验证相邻边界、1024 rail、manual collapse、偏好无写入及 Project/history/revision/dirty no-op；正式`movix`入口人工复验通过。若改变 Program、引入第二 layout owner、偏好/Project写入、fallback或第二路线，标记`CONFLICT`并停止。 |
| `007H` Timeline body move hard-stop（`VERIFIED`；历史实施范围） | 只为007H形成时的水平、同轨 body move接入private app owner在press时冻结的共同合法时间bounds；每个成员Track的collision形成连续区间，下界至少为`0`，linked pair取两个真实成员Track的交集。Scene只消费bounds；release只一次提交钳制后的`target_track_id=None` intent；边界no-op不产生history/revision。trim只做006MR1R回归验证，不重写trim owner。 | `src/movix/app/timeline_editing.py`、`src/movix/app/workspace_timeline_drag.py`、`src/movix/ui/qt/product_shell.py`、`src/movix/ui/qt/timeline_scene.py`、`tests/app/test_workspace_commands.py`、`tests/ui/test_qt_workspace_window.py` | app测试覆盖press冻结、负时间下界、同轨collision连续区间、linked pair双成员交集、stale/owner失效和一次commit；正式Workspace Qt测试覆盖快/慢、单跳/多步/release-only等价、回到区间、边界no-op、Escape/close与overlay/capture恢复；回归006MR1R trim。扫描保持`target_track_id=None`、无track-lock字段或target Track UI。未来扩大为跨轨target/track-lock enforcement，或新增公共API、Project/schema、第二编辑路线、UI领域校验、fallback/双跑时，标记`CONFLICT`并停止。 |

`007E1 = VERIFIED`：自动证据为聚焦`9 passed`、`test_qt_workspace_window.py`为`159 passed、22 warnings`、
`test_qt_application_entry.py`为`24 passed`、`test_workspace_commands.py`为`86 passed`；PySide6实际执行且无skip，
`compileall`与`git diff --check`均通过。用户已通过007E1原失败点的针对性正式入口人工复验。

`VERIFY-DESKTOP-WORKSPACE-CUMULATIVE-WINDOWS-GUI-008G3 = VERIFIED`已使用正式`movix`入口由用户确认
发布清单全部通过，覆盖`1920/1280/1024` Dock/Settings 常驻、AI rail、manual collapse、Workspace splitter
hard-stop、Timeline body move/trim hard-stop、Export页面切换、cancel/stale/close和无traceback的当前范围。
本登记不新增截图、重复次数、实际DPI或逐尺寸日志；offscreen、unit、example或007E1仍不能单独替代该证据。

本设计不需要新 ADR：它收口既有 Product、Workspace UI Foundation、ADR-0005 的视觉/窗口 authority、
现有 private layout preference 与 Project/editing owner，不改变公开 API、Project/schema、第三方依赖或
模块依赖边。007F保持`Accepted`；`007D`、`007D1`、`007G`、`007G1`、`007H`、`007E1`与`008G3`的
`VERIFIED`关闭当前007E累计人工门，但不关闭完整Workspace、完整Desktop UI、完整Product或最终战略复审。
该登记形成时集成仍未完成，不得合并或发布；当前 C4 已由006D登记为`VERIFIED`。

### 20.12 `DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C = Accepted`

本节收口主界面只读 PNG/HTML 参考稿到当前真实 Qt Workspace 的视觉映射，已由
`REVIEW-DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C1 = Accepted`正式接受。
`REPAIR-DESIGN-DESKTOP-WORKSPACE-VISUAL-FREEDOM-008C2 = Accepted`（2026-08-27）重开视觉实施自由度，
但不重开Product、能力诚实性、owner或交互不变量。该接受不表示
代码完成、正式 GUI 完成或新的 Product 能力。直接 Product 锚点为`NAV-003`、`WS-001`、`VIS-002`与`VIS-003`，不新增或改写
Requirement、OPEN 决定、Product 场景、公共 API、Project/schema 或模块依赖。

只读参考文件为 `E:\projects\Movix-V2-ui-previews\主界面.png` 与
`E:\projects\Movix-V2-ui-previews\主界面样式图.html`。HTML 的 CSS、脚本、颜色、渐变、阴影、
圆角和动画不是运行时来源；参考稿不进入 Project、运行时状态或产品能力。

#### 20.12.1 真实组件映射

| 参考构图 | 当前真实 Qt owner / object | 008C 设计映射 |
| --- | --- | --- |
| Window Chrome 与菜单入口 | `_WindowChrome`、`_WindowTitleBar`、`WorkspaceWindow.setMenuWidget` | 可与整屏统一表面层级、标题带、图标与控件密度；保留`[Movix][菜单]`Compact Menu，不恢复`QMenuBar`或 Main global toolbar。 |
| Project / workspace tabs | `WorkspaceWindow._tabs`（`QTabWidget`） | 可调整真实 Project tabs 的层级、尺寸、分隔、排版和选中态；参考稿左侧素材浏览区不转化为 tabs 或 pane。 |
| 中央 Program 画布 | `_WorkspaceLayout.program_panel`、`ReferencePreviewPanel`、`movix-program-monitor` | 可与相邻区域共同调整真实 Program Monitor 的比例、framing、标题带、控制密度与表现组件；不增加 Source Monitor、调色或音频 monitor tabs。 |
| Settings / Export Dock | `_WorkspaceLayout.secondary_dock`、`panel_stack`、`_ProgramSettingsPanel`、`ExportPanel` | 保持同一真实 Dock，按真实内容切换`Program Settings`与`Export`标题；不创建第二 Dock、第二 stack 或参考稿资产面板。 |
| AI 区域 | 已由 `movix-assistant-entry` / `movix-assistant-sidebar` / `movix-assistant-window` 取代（见 `4.3.0a`）；`movix-ai-reserved-shell` 不再存在 | 可调整既有助手入口、浮窗与侧边栏的层级、密度与状态表达；不映射消息历史、在线状态或真实执行。 |
| Timeline | `_WorkspaceLayout.timeline_panel`、当前私有 Qt Quick adapter/container（008C形成时为`TimelineView`、`TimelineScene`） | 可把外围 surface、标题带、真实工具、标尺、轨头、网格、Clip presentation和framing作为同一编辑工作面收敛；008B 的单卡构图、grip/hit几何、placeholder诚实性与交互状态保持。 |
| StatusBar | `WorkspaceWindow` 的 `QStatusBar` 与既有状态投影 | 可调整现有 StatusBar 的层级、分隔、排版与密度；不把参考稿中的保存、GPU、AI 或其他静态文案伪造为新状态。 |

以下内容明确属于参考稿而非当前映射：HTML 的 Media/Effects/Transitions、搜索和资产卡片；
Source Monitor 及额外 monitor tabs；AI 聊天头部、在线点、快捷操作、消息、typing、输入框和
发送按钮；第二 global toolbar、未实现工具按钮和参考稿脚本交互；静态 thumbnail、waveform、
项目消息与在线状态。它们不物化为控件，也不创建同名 placeholder 或第二产品路径。

#### 20.12.2 视觉不变量与状态矩阵

- 所有参考颜色由唯一`_QtSemanticThemeOwner`投影。允许在`tokens.json`与该owner内增加、拆分或调整
  private semantic tokens并同步theme测试；不复制HTML原始色值、不在widget内写raw color、不建立页面
  stylesheet、第二palette、第二Theme owner或fallback。
- `1024 x 680`窗口、Program minimum `480`、Dock minimum `280`、AI rail `36`及既有splitter
  hard-stop是硬边界；边界以上的upper/Timeline比例、surface hierarchy、标题尺寸、控件密度、间距、
  圆角、分隔、图标和真实状态反馈可以为整屏构图调整。Qt/OS继续拥有window resize，不改变业务行为、
  command、selection、drag/trim、偏好或持久化。
- 允许增加只投影既有真实命令或状态的private presentation widget、局部控制组和视觉效果；不存在命令、
  provider或数据owner时不得创建可交互或静态假能力。视觉反馈不能阻塞操作、隐藏失败或改变commit语义。
- 008B的单卡、14 logical-px全卡高edge hit lane、居中`4 x 30` grip、hover/pressed/selected/
  active-trim状态、整卡filmstrip与下缘约1/4 waveform构图及诚实placeholder是用户结果不变量；允许调整
  private painting/style实现以融入整屏，但不得改变其几何、命中、媒体诚实性或编辑语义。
- `008D`/`008E`的`VERIFIED`只证明局部登记行为和回归，不证明整屏视觉完成。视觉验收以相同fixture、
  尺寸和缩放下的全窗口before/after图、整屏层级/密度/对齐审查及最终正式GUI证据为准；局部selector或
  像素断言不能单独关闭视觉质量。

| 状态 | 视觉投影 | 业务与数据不变量 |
| --- | --- | --- |
| 正常 | 现有 theme owner 把 semantic tokens 投影到真实 Workspace surfaces；只显示真实 tabs、Program、Dock、Timeline、StatusBar 与静态 AI shell。 | 不改变 Project、history、dirty、revision、selection、command 或任务真相。 |
| 失败 | 沿用现有 theme/widget 的错误或不可用表达；不通过页面级 fallback、第二 palette 或参考稿静态数据掩盖失败。 | 不新增错误 API、状态 owner、日志数据或恢复路径。 |
| 取消 | 本设计没有新的异步或编辑操作；既有窗口、Dock、Timeline 与008B取消/close/capture语义原样保留。 | 不产生新的 mutation、history、revision 或偏好写入。 |
| 降级 | 次要真实内容按现有滚动/rail边界降级，AI 只保持静态 reserved shell；不存在的 Media、Source、聊天和工具不以占位形式出现。 | 不伪造媒体、网络、AI provider、在线状态或第二 renderer。 |
| 隐私 | PNG/HTML 只在设计资料中读取，不进入运行时；AI shell 不读取聊天、路径、网络或 Project 数据。 | 不新增持久化、上传、外部调用、Project/schema 或公开数据边界。 |

#### 20.12.3 已完成顺序实施包（历史记录）

后续任务不设固定时长上限，以单一可验证结果、owner边界、原子性和安全检查点控制范围；008D实现与Windows验证
现为`VERIFIED`；`008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`均为`VERIFIED`。
当前固定Dark正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。
008E2收口Export标题的icon-only返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，返回Program Settings
不取消active Export；Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。
008C2正式`SUPERSEDE`把008D、008E、008F解释为三个区域各自视觉完成以及008F只能修改Timeline外围的路线；
008D/008E保留为局部实现检查点；`008F`、`008FR1`、`008FR2`现为`VERIFIED`，整屏复审和实现验证已完成；
`008G`累计自动门现为`VERIFIED`。以下内容只记录已完成实施边界，不是并行切换
owner、schema 或产品路径的授权。

1. **008D：Theme/QSS、共享 Chrome、Project tabs 与 StatusBar 视觉**（`VERIFIED`；实现与Windows验证）
   - 单一目标：在现有 `_QtSemanticThemeOwner`、`_WindowChrome` 与 `WorkspaceWindow` 边界内完成
     共享 surface、1px 分隔、紧凑标题、Project tabs 与 StatusBar 的视觉投影。
   - 实际实现与针对性测试的四文件闭集为
     `src/movix/ui/qt/product_shell.py`、`src/movix/ui/qt/resources/theme/movix.qss`、
     `tests/ui/test_qt_semantic_theme.py`、`tests/ui/test_qt_window_chrome.py`；不改
     `tokens.json` schema、QAction/menu语义、QMenuBar/global toolbar、布局最小值、API或Project。
   - 自动证据为 Chrome/theme `63 passed、0 skipped`；当前 Workspace 门为
     `170 passed、22条既有warning、0 skipped`，Qt Application Entry 门为`25 passed`，
     `compileall`与`git diff --check`通过。正式`movix`入口下`1200 x 820`与`1024 x 680`均验证当前固定
     Dark runtime，每种尺寸重复两次且均`PASS`；本轮未登记截图文件，不提供截图路径。
   - 008D只登记为`VERIFIED`局部检查点，不写成`Accepted`或完整Desktop UI/Product完成；008C2允许的
     008F整屏presentation调整已完成于唯一Theme owner和真实Workspace范围内，不重写其行为证据。

2. **008E：Program Monitor、Secondary Dock 与 AI reserved shell 视觉**（`VERIFIED`；实现与自动门、当前固定Dark正式`movix`人工复验均已收口）
   - 单一目标：完成真实 Program canvas framing、`Program Settings`/`Export` 共享 Dock 与静态
     AI reserved shell 的层级、标题带、密度、间距和滚动/rail视觉。
   - 非目标与允许文件：候选范围为 `src/movix/ui/qt/_workspace_layout.py`、
     `src/movix/ui/qt/preview_panel.py`、`src/movix/ui/qt/_workspace_program_settings.py`、
     `src/movix/ui/qt/export_panel.py`、既有 `movix.qss` 与对应 Workspace/Export/theme 契约测试；
     不新增 Source/Media/Effects/Transitions、monitor tabs、聊天、消息、输入、在线状态、第二 Dock、
     新 API 或业务状态。
   - 依赖、交付与自动门：以008D既有 theme boundary 和当前 layout minimum 为前置，交付真实
     Program/Dock/AI shell 的视觉断言；运行 topology、Dock switch、Export admission、AI static-only
     与 `git diff --check` 门。出现 fake workflow、placeholder pane、第二 owner 或 minimum 改动时
     标记`CONFLICT`并停止。
   - 当前生产实现与五文件自动门已完成，既有自动门证据为`258 passed、22 warnings、0 skipped`；
     `008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`均登记为`VERIFIED`。当前固定Dark
     正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数或Light证据。
   - 008E2的Export标题返回控件为icon-only，复用既有`EXPORT_OPEN_PANEL` QAction/Router；返回Program
     Settings不取消active Export。Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。
     `008F`、`008FR1`、`008FR2`与`008G`均为`VERIFIED`，整屏复审与累计自动门已完成；当前没有新的
     Desktop UI实现门。

3. **008F/008FR1/008FR2：整屏视觉收敛（`VERIFIED`；不重写Product或业务owner）**
   - 单一目标：把当前真实Chrome、Project tabs、Program、Settings/Export Dock、AI reserved shell、
     Timeline和StatusBar作为一张完整工作界面收敛，重点完成Timeline编辑工作面，并以全窗口before/after
     图证明层级、比例、密度、排版、对齐和状态表达有实质改善。
   - 允许生产范围：`product_shell.py`、`_workspace_layout.py`、`preview_panel.py`、
     `_workspace_program_settings.py`、`export_panel.py`、`timeline_view.py`、`timeline_scene.py`的
     presentation部分、`resources/theme/tokens.json`、`movix.qss`及直接视觉测试。允许跨这些真实区域
     调整private presentation；不得修改Project/app/editing/media/export业务owner、公共API或schema。
   - 008B边界：可以修改卡片private painting/style以完成整屏融合，但必须保持单卡、整卡filmstrip、
     下缘约1/4 waveform叠加、14px hit lane、`4 x 30` grip、完整状态矩阵、move/trim/hard-stop、
     cancel/stale和一次提交结果。改变这些用户结果或编辑语义时标记`CONFLICT`并停止。
   - 视觉自由与非目标：可以演进唯一Theme owner的private semantic tokens、重排真实区域在minimum以上
     的比例、增加只消费既有命令/状态的private presenter；不得物化Media/Source/AI聊天、未实现工具、
     假媒体、第二layout/theme/renderer、raw color、fallback或Main global toolbar。
   - 交付与自动门：修改前后必须使用相同真实Workspace composition、fixture、`1200 x 820`和
     `1024 x 680`生成非空整屏图并实际审查；同时回归008B、Workspace topology、Export往返、AI rail、
     zoom/scroll、move/trim/cancel/hard-stop和theme，执行`compileall`、禁止路线扫描及`git diff --check`。
     offscreen图是SSH设计复审材料，不替代正式GUI证据。

4. **008G：累计自动门**（`VERIFIED`；2026-08-27）
   - 单一目标：聚合008D–008F及008B的自动证据，确认公共导入面、依赖边、旧路线和禁止项没有回归；
     不添加生产能力。允许文件只限相关测试文件与有证据后的阶段状态文档更新，不改生产 owner、
     API、schema 或 Product 要求。
   - 008F整屏before/after复审达到视觉方向后已进入008G；不为008D、008E或008F分别追加文档状态
     返修。自动门与交付：运行累计相关 Qt/Timeline 测试、全量 `python -m pytest`、必要的
     `python -m compileall`、Markdown 本地链接、Compact Menu/global toolbar、Media/Source/AI
     fake capability、raw color、旧路线、公共 API 与依赖扫描，另过 `git diff --check`；交付逐批证据、
     预期延期项和剩余 consumer 清单。任何未登记失败、范围外 diff、fallback、双 owner 或为追求全绿
     扩大产品范围时标记`CONFLICT`并停止。

#### 20.12.4 `VERIFY-DESKTOP-WORKSPACE-CUMULATIVE-WINDOWS-GUI-008G3 = VERIFIED`

Windows GUI恢复后，用户已通过正式入口`movix`或`movix PATH_TO_PROJECT`确认发布的累计人工清单全部
通过；offscreen、unit、example、artifact或008G自动门未被用来替代该证据。发布矩阵覆盖现有
`1920`、`1280`、`1024` logical-px档、`1024 x 680`最小窗口及既有`100%–200%`普通桌面DPI范围；
本登记不补造每次运行的实际DPI、逐尺寸日志、截图或重复次数：

- 007E既有 Workspace splitter、Settings 常驻、AI rail、manual collapse、Timeline body move/trim、
  Export、cancel/stale/close 与无 traceback。
- 008B单卡、Video/Audio resource placeholder、normal/card hover/edge hover/pressed/selected/
  active-trim、14px hit lane、`4 x 30` grip、窄卡命中与拖动/trim恢复；不把它写成新的主界面视觉实现。
- 008D共享 Chrome、Compact Menu、Project tabs、StatusBar 与表面/分隔视觉；确认没有 QMenuBar 或
  Main global toolbar。
- 008E Program canvas framing、Program Settings/Export Dock 切换与静态 AI reserved shell；确认
  没有 Media/Source/AI 聊天、消息、输入、在线状态或未实现按钮物化。
- 008F整屏层级、比例、密度、排版、真实状态与Timeline编辑工作面；确认008B卡片与命中语义没有回归。

每一项同时检查正常、失败/不可用、取消/关闭、降级与隐私边界，以及控制台无traceback。该矩阵现为
`VERIFIED`，关闭当前`007E`、`008B`及`008D–008F`正式GUI范围，但不把008C、完整Workspace、完整
Desktop UI或完整Product写成完成，也不关闭真实filmstrip/waveform/decoder/cache、跨轨target/track-lock、
无障碍、真实AI workflow、Media/Source、独立音频产品smoke、Linux或发布门；该008G3历史登记形成时集成仍不得合并或发布。当前 C4状态见本文第20.13节。

### 20.13 `DOC-QTQUICK-TIMELINE-C4-FINAL-CLOSEOUT-006D`（`VERIFIED`，2026-09-02）

`C5`、完整 Timeline/Product、完整 Diagnostics、真实 media performance 与发布继续保持 `DEFERRED`。

当前 Qt Quick Timeline C4 已完成最终文档收口。唯一 production 路线是一个 `QQuickView` 加一个 `QWidget.createWindowContainer()`；旧 Timeline QGraphics 路线、`QQuickWidget`、fallback 和第二 renderer 不存在。`005H` 正式 Windows GUI evidence保持`VERIFIED`；`006B`已删除 C4 专用 probe/campaign 接线、工具和测试，通用 `timeline_renderer_runtime_observation` 保留。

`006C` 正式 Normal与Debug evidence保持`VERIFIED`：Normal run=`5ecb63214413409aa574ecd36682577e`，Debug run=`e2c7ae7e997e4e70bf442b61eb7254c6`。两次 run 均为`embedding=qquickview_window_container`、`backend=direct3d11`、`device_state=null`，生命周期为`initialization`、`scenegraph`、`after_synchronizing`、`after_frame_end`、`release`，无`typed_failure`。File/Debug技术元数据一致、`run_id`不同；`826dab3f...`不属于最终配对。

`direct3d11`与`device_state=null`只是本次技术观察，不是硬件承诺、性能 SLA或正确性保证。R档、`OPEN-012-R`、固定阈值及30-run/三轮 campaign已撤销，不构成当前门。本`VERIFIED`只表示 Qt Quick Timeline 单 renderer 原子切换、当前约定 GUI范围、006B清理和生产 RHI evidence闭合；不扩大为 C5、完整 Timeline/Product、完整 Diagnostics、真实 media performance或发布完成。`TE-REQ-025–030、041–045、049–051、056、076–086`、`TE-SC-003、007、008、014、015、019–024`及`RDI-REQ-080–090`、`RDI-SC-043–047`的更大范围仍由各自 owner解释。

### 20.14 `REVIEW-DESIGN-DESKTOP-MEDIA-RESERVED-SHELL-009A = Accepted`

`REVIEW-DESIGN-DESKTOP-MEDIA-RESERVED-SHELL-009A = Accepted`（2026-09-04）正式接受一个始终可见的左侧
Media reserved shell，以及它与 Program Monitor 之间的相邻 splitter 边界。本登记只固定 Workspace 的布局
位置、尺寸下限和未来真实 Media Product 的唯一接入点；不实现任何 Media Product 能力、数据流或产品入口。
直接 Product 锚点为 [Desktop Editor Requirements](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) 的 `NAV-003`、
`VIS-002`、`VIS-003`，以及 [Workspace / Project Requirements](../product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)
的 `WS-001`。本登记不新增或改写 Requirement、Contract、CommandId、Project/schema、公共 API、依赖、
Timeline renderer 或 Product 场景完成状态。

#### 20.14.1 `REOPEN` 与 `SUPERSEDE` 范围

`REOPEN 20.12.1` 中“参考稿左侧素材浏览区不转化为 tabs 或 pane”，以及该节表格后的
“Media/Effects/Transitions、搜索和资产卡片不物化为控件，也不创建同名 placeholder”的 Media 限制。
`REVIEW-DESIGN-DESKTOP-MEDIA-RESERVED-SHELL-009A = Accepted` 正式 `SUPERSEDE` 上述 Media 限制，
仅将其替换为下述 reserved shell 的布局容器规则：允许一个始终可见、位于左侧的 Media reserved shell，
但它不是 Media Product pane，主体保持空且不可交互，直到未来真实 Media Product 原位接入。

为避免历史目标树形成并列布局 oracle，本接受同时 `SUPERSEDE` 第 4.2、4.3 节及第 20.1、20.2、20.3 节中
仅针对 Media 的“素材职责已物化”“未物化条件槽/不占 handle”或“Media 辅助列可折叠”解释，统一替换为
本节的 reserved shell、Media/Program 相邻 handle 和 `196` logical-px 硬下限。该替换不改变这些章节对
Source Monitor、AI、搜索、假媒体、其他未实现能力或第二产品路径的限制。

该 `SUPERSEDE` 不放宽 20.12.1 对 Source Monitor、额外 monitor tabs、搜索、资产卡片、AI 聊天、消息、输入、
在线状态、静态或假媒体、未实现按钮、第二 global toolbar 和第二产品路径的禁止。也不把参考稿或本 shell
写成完整 Media Panel、Import、Source Monitor 或任何 Media Product 场景完成证据。

#### 20.14.2 接受的布局边界与唯一 owner

Media reserved shell 是左侧唯一的 Media 容器。它可以使用静态标题 `Media`，但标题不是 tab、按钮或
Command 入口；body 为空且不可交互，不显示空素材列表、搜索框、禁用按钮、假错误/假状态、placeholder 文案、
媒体选择、加载表现、缩略图、路径或文件信息。

当前实现中，它作为既有 `_WorkspaceLayout.upper_splitter` 的首个相邻 child，Media 与 Program 之间的第一条
横向 handle 即本登记接受的 Media splitter。该边界属于既有 Workspace splitter 拓扑，不创建第二个 root、第二个
upper splitter 或第二个布局 owner；未来真实 Media Product 接线时只填充本 shell 的 body：

```text
RootVerticalSplitter
└── existing UpperHorizontalSplitter
    ├── Media reserved shell       (visible, non-collapsible, minimum 196)
    ├── Program Monitor             (minimum 480)
    ├── existing Secondary Dock    (minimum 280)
    └── existing static AI shell   (36 rail minimum)
```

所有尺寸均为 logical pixels。对当前支持的桌面尺寸（包括 `1024x680`），Media 必须始终保留至少 `196`，
Program 至少 `480`，Secondary Tool Dock 至少 `280`，AI rail 保持 `36`；既有 splitter handle/style metrics
另按 Qt layout 计算。`196` 是 Media 的硬下限，不是要求每个尺寸使用同一默认宽度；有足够空间时既有布局
档的默认比例可以继续生效。产品最小窗口以下不定义新的 Media 布局路径。

| 责任 | 唯一 owner 与接受边界 | 明确禁止 |
| --- | --- | --- |
| shell / splitter topology | 既有 `_WorkspaceLayout` 与其 `upper_splitter`；Media 是首个 child，Media/Program 是相邻边界 | 第二 layout owner、第二 Media pane、第二 splitter、Media collapse-to-zero 或由 QSS 改 topology/minimum |
| layout preference | 既有 `_WorkspaceLayoutPreferences`，通过 `_workspace_layout_preferences_for_current_application()` 绑定唯一 application-private record；Media 扩展后的 schema authority 见第 20.15 节 | 第二 preference store、Project 字段、公共 API、history、dirty、revision、`QSplitter.saveState()` opaque bytes、Media collapse 或 Media last-visible 字段 |
| Media body | 未来真实 Media Product 是唯一 consumer；当前 body 没有数据 owner、状态 owner 或交互 | 当前读取媒体、Media CommandId、选择/加载状态、Import/Replace/Relink、Search、thumbnail 或 Source Monitor |
| Timeline / shared shell | 既有 Qt Widgets shell、唯一 Qt Quick Timeline renderer、唯一 Theme owner、Compact Menu、单一 Secondary Dock、静态 AI shell、linked A/V 单卡几何与全部 Timeline 编辑语义继续有效 | 第二 renderer、第二 Theme owner、第二 Dock、AI chat/网络或 Timeline 编辑语义变化 |

`009A` 原本关于“宽度按既有 preference 规则保存但不新增 preference schema field 或 codec 迁移”的
表述已由第 20.15 节 `SUPERSEDE`；该表述不能再作为 Media persistence oracle。第 20.14 节其余
shell、minimum、transient geometry、不可折叠和 body 禁令保持有效。不能复用 Dock/AI ratio、Project
JSON、opaque splitter state 或第二 store 偷渡 Media 语义。

取消 splitter 拖动时，沿用既有 Workspace pointer 生命周期恢复拖动开始时的临时几何，不提交 Media 状态、
Project mutation、history、dirty、revision 或新的 preference。成功 release 也只提交布局偏好，不改变工程或
媒体状态。未来真实 Media Product 只填充本 shell 的 body；接线时不得新增第二 Media pane、第二 Media splitter、第二数据
owner、兼容 adapter 或第二产品路线。

#### 20.14.3 正常、失败、取消、降级与隐私矩阵

| 状态 | Accepted 结果 | Project / Media / owner 不变量 |
| --- | --- | --- |
| 正常 | 空的 Media shell、`Media` 静态标题（如使用）和 Media/Program 可调整 splitter 可见；body 不可交互 | 不读取、不展示媒体数据；不改变 Project、history、dirty、revision、selection 或 Timeline 语义 |
| 失败 | 当前没有 media provider；shell 保持空，不显示 fake error state、错误按钮或假恢复动作 | 不创建 Media 状态、CommandId、错误 owner、Project mutation、加载或第二路线 |
| 取消 | splitter 拖动取消只恢复拖动开始时的 transient geometry；pointer capture 按既有规则释放 | 不改变 Project、媒体状态、history、dirty、revision 或 preference |
| 降级 | 在 `1024x680` 仍保留 Media `196`、Program `480`、Dock `280` 与 AI rail `36`；低于产品最小窗口不定义新路径 | 不以自动隐藏、零宽、fallback 或假内容换取空间；不改变其他 Workspace/Timeline owner |
| 隐私 | shell 与布局 preference 不读取或展示媒体信息 | 不读取路径、文件、缩略图、网络、Project 媒体内容、媒体选择或加载状态；不上传任何 Media 数据 |

#### 20.14.4 Product / Architecture 一致性与后续门

- `NAV-003` 得到的是主窗口中稳定、可识别的 Media 布局位置；本登记不声称 source/program monitoring、完整
  Media Panel 或其他导航场景已经完成。
- `WS-001` 得到的是由既有 Workspace layout owner 管理的稳定可调整区域；布局偏好仍属于 application-private
  settings，不进入 Project、history 或 dirty truth。
- `VIS-002` 与 `VIS-003` 由既有 Theme owner、logical-pixel minimum 和 `1024x680` 支持尺寸约束；shell 不用
  假状态或不可用控件冒充能力，也不改变 `100%`–`200%` DPI 的既有布局原则。
- 本决定与本 Architecture 的 Qt Widgets shell、唯一 Qt Quick Timeline renderer、Compact Menu、单一 Secondary
  Dock、静态 AI shell、linked A/V 单卡几何和 Timeline 编辑 owner 一致；[Timeline Rendering Architecture](MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md)
  的 renderer、media observation、filmstrip/waveform、decoder/cache 与 privacy 边界不变。
- 不需要新 ADR：本登记复用既有 Workspace splitter、application-private preference、Theme、Qt Quick leaf
  与 ADR-0005/ADR-0007 的 owner 边界，没有新的依赖或不可逆技术路线选择。若后续出现新的持久化字段、Media
  状态、Project mutation、Import、Search、thumbnail、Source Monitor、第二 owner 或 Timeline renderer 变化，
  本登记不能授权继续实施，必须标记 `CONFLICT`/`FRONTIER` 并重新进入 Product/Architecture/ADR 门。

009A 形成时“仅为设计登记、reserved shell 代码与测试尚未完成”的文字只保留为该设计批次的历史状态，
不再作为当前实现状态 oracle。当前自动实现证据、未验证边界和正式 GUI smoke 的状态由第 20.16 节登记；
Media Product、Import、Source Monitor、完整 Media 场景、无障碍、完整 Desktop UI 和发布仍不因本 shell
实现而完成。该设计批次本身仍不改变生产代码、测试、依赖、公共 API、Project/schema、Timeline renderer
或 Git 状态。

### 20.15 `REPAIR-DESIGN-DESKTOP-MEDIA-PREFERENCE-009A1 = Accepted`

`REPAIR-DESIGN-DESKTOP-MEDIA-PREFERENCE-009A1 = Accepted`（2026-09-04）只返修 009A 的
application-private layout preference 范围，不重开已接受的 Media reserved shell 拓扑、`196` logical-px
minimum、Media/Program 相邻 splitter、空且不可交互的 body 或其负向范围。直接 Product 锚点仍为
`NAV-003`、`VIS-002`、`VIS-003` 与 `WS-001`；本轮不新增或改写 Product requirement、Contract、CommandId、
Project/schema、公共 API、依赖、媒体状态、Timeline renderer 或产品入口。

`009A1` 形成时的触发证据是严格 v2 record：`_WorkspaceLayoutPreferenceRecord` 只有 root、upper.dock
与 upper.ai 的布局值，`_WorkspaceLayoutPreferencesCodec` 只接受顶层 `root`、`upper`、`version`，且 upper
只接受 `dock` 与 `ai`；当时 `_WorkspaceLayout.upper_splitter` 也只有 Program、Dock、AI 三项。因此，009A
同时要求 Media splitter 成功后持久化、又要求“不新增 preference schema field / migration”不能成立。当前
v3 codec、Media child 和 preference 接线状态由第 20.16 节的 009B 实际证据拥有。

本登记执行：

```text
REOPEN REVIEW-DESIGN-DESKTOP-MEDIA-RESERVED-SHELL-009A preference scope
trigger: existing strict v2 record has no Media field
SUPERSEDE 009A's "persist Media width without a new field or migration"
WITH: the same application-private owner, schema v3, and one normalized
      upper.media.ratio field
```

009A 对 shell、布局位置、minimum、取消恢复、Project/history/dirty/revision 隔离及 Media body 禁令保持
`Accepted`；只有其 preference 范围由本节取代。009A1 是该共享 record 的唯一 current preference oracle，
不是第二 preference policy、第二 store 或第二 writer。

#### 20.15.1 唯一 owner 与当前 record

`HISTORICAL`（`009A1` 形成时）：本节及其下方的 v3 shape / v2 -> v3 迁移登记只保留当时身份；
`v2`/`v3`/`v4` 均已退役，不再是 migration input。当前唯一 record 形状、reader/writer 与失败
规则由 `4.3.1` 与 `4.4` 拥有（当前 v5，唯一 reader/writer；退役与未知记录安全回落默认且
不回写）。

- 唯一 owner 仍是 `_WorkspaceLayoutPreferences`，由
  `_workspace_layout_preferences_for_current_application()` 绑定当前 application-private `QSettings`
  适配器和既有 `workspace/layout_preferences` key。不得建立第二 store、Project 字段、公共 settings API、
  `QSplitter.saveState()` opaque bytes、Media data state 或兼容 adapter。
- Media 扩展后的 current record schema 是 v3。v2 只作为严格、一次性的 read/migration input；v3 是唯一
  writer output。现有 root、Dock 与 AI 字段的 owner、collapse 语义、`last-visible ratio` 语义和 Project
  隔离不变。
- Media 不可折叠，故 v3 不得增加 `media_manual_collapsed`、`media_last_visible_ratio`、Media last-visible
  宽度或其他 Media 状态字段。Media 的持久化内容只有一个相对 ratio。
- `009A1` 形成时本任务为 docs-only、源码和测试仍为 v2 的文字只保留为历史语境；当前同一私有 owner
  内的 v2 read migration、v3 writer 与 Media shell 接线状态由第 20.16 节登记。不得据此建立第二
  codec、第二 key 或第二 layout owner。

#### 20.15.2 v3 严格 shape 与 v2 -> v3 迁移

v3 record 的严格 shape 如下；数字只是合法 normalized value 的示例，key 集合必须精确匹配：

```json
{
  "root": {
    "last_visible_ratio": 0.48,
    "ratio": 0.48
  },
  "upper": {
    "ai": {
      "last_visible_ratio": 0.16,
      "manual_collapsed": false,
      "ratio": 0.16
    },
    "dock": {
      "last_visible_ratio": 0.30,
      "manual_collapsed": false,
      "ratio": 0.30
    },
    "media": {
      "ratio": 0.20
    }
  },
  "version": 3
}
```

- 顶层只允许 `root`、`upper`、`version`；`root` 只允许 `ratio` 与 `last_visible_ratio`；`upper` 只允许
  `ai`、`dock`、`media`。`ai` 与 `dock` 保留 v2 的三个字段；`media` 只允许 `ratio`。
- 每个 ratio 使用现有 strict normalization：不是 bool，必须是有限 numeric，严格位于 `(0, 1)`，并按现有
  codec 规则 round 到 6 位；round 后仍必须位于 `(0, 1)`。v3 不接受额外 key、缺失 key、absolute pixel、
  collapse flag、last-visible field、opaque state 或任何媒体字段。
- `upper.media.ratio` 只表达 Media 在 Upper splitter pane 尺寸总和中的相对份额。实现和测试按
  `media_pane_size / sum(upper_splitter.sizes())` 计算；`QSplitter` handle/style metrics 不进入 ratio，也不
  进入 record。它不是绝对宽度、窗口宽度、Project/Tab identity 或 Media 内容摘要。

迁移和降级规则固定为：

| 输入 | 结果 | 写入边界 |
| --- | --- | --- |
| 严格有效 v2 | 保留 root ratio/last-visible、Dock ratio/manual/last-visible、AI ratio/manual/last-visible；逻辑上升级为 v3，并注入 Media 安全默认 `0.20` | read 不 eager write；下一次获准的 preference commit 才用同一 key 写 v3，不能写回 v2 |
| 严格有效 v3 | 原样使用已 normalized 的 root/Dock/AI 值和 `upper.media.ratio` | 后续所有 writer 只写 v3，并原样带回未被本次动作改变的 Media ratio |
| v1、未知版本、损坏 JSON、额外/缺失 key、非法 ratio | 采用既有安全默认 | 不迁移、不写入、不清除原记录；不得创建 fallback store |
| v3 ratio 在当前窗口与既有 minimum/temporary constraints 下不可实现 | 当前布局采用安全默认和既有 hard-stop projection | 保留原 v3 ratio，不因当前 geometry 不可实现而覆盖或清除；窗口变宽后仍可重新采用它 |

v2 的实体记录可以在没有任何获准写入时暂时保留在既有 key 中，但它只被当作 migration input；一旦发生
任何合法的 preference write，整个 record 必须以 v3 序列化。v2 -> v3 注入的 `0.20` 是固定迁移默认，
不是由 AI、Export、resize、Project switch 或 Media body 推导的 Media 用户状态。

#### 20.15.3 默认值、geometry projection 与 minimum 优先级

Media 的安全默认 normalized ratio 固定为 `0.20`（20%）。理由是当前最小支持窗口 `1024` logical px、未来
四项 Upper child 对应的三个既有 handle 各为 `8` logical px 时，pane 可用总宽为 `1000`；默认投影约为
`200`，为 Media `196`、Program `480`、expanded Dock `280` 与 AI `36` 的共同最小组合留下 `4` logical px
余量。该值是默认比例，不是固定 Media 宽度；更大窗口按当前 pane 总宽重新投影。

恢复或拖动时，输入优先级固定为：

1. 先扣除既有 splitter handle/style metrics，ratio 只作用于剩余 pane 尺寸。
2. Media 始终可见且至少为 `196` logical px；Program 至少为 `480`；Dock 展开时至少为 `280`；AI 的
   `36` rail、既有 expanded bounds、manual collapse 和其他当前 temporary state 继续由既有 Workspace
   projection 决定。
3. 若 ratio 与这些约束冲突，使用安全默认或既有 hard-stop projection；不得为了保持 ratio 隐藏 Media、
   折叠 Media、压缩 Program、破坏 Dock manual collapse 或扩大 AI rail。
4. 约束投影只改变当前 transient geometry，不反向修改保存的 Media ratio。window resize 重新计算当前几何，
   但不覆盖用户保存值；回到可实现尺寸时继续使用该保存值。

Media/Program handle 的 press 和 move 只改变 transient geometry。只有一个实际改变并通过最终 hard-stop、
minimum 和 owner acceptance 的 Media release 才能把最终 pane 尺寸归一化为新的 `upper.media.ratio` 并通过
唯一 owner 写 v3。回到原位置的 no-op release、取消、close、stale 或 owner revoke 不更新 ratio。

#### 20.15.4 写入门与正常/失败/取消/降级/隐私矩阵

| 状态 | Media preference 结果 | Project / Workspace / privacy 不变量 |
| --- | --- | --- |
| 正常 | 成功 Media release 后只由 `_WorkspaceLayoutPreferences` 写一个 v3 record；ratio 来自最终 accepted `QSplitter.sizes()`；root/Dock/AI 的未改变值原样保留 | 不改 Project、history、dirty、revision、selection、playhead、任务或媒体内容；Media body 仍为空且不可交互 |
| 失败 | codec、QSettings sync 或 preference write 失败时沿用既有 transactional restore，保存的旧值保持；损坏/未知/非法记录采用安全默认 | 不清除旧值，不创建第二 store，不阻止 Editor 打开，不产生 Project mutation、Media state 或 raw exception UI |
| 取消 | Escape、pointer cancel、close、stale、owner revoke 或回到起点都恢复 drag-start transient geometry，不写 Media ratio | pointer capture 按既有生命周期释放；Project、history、dirty、revision 和 preference value 不变 |
| 降级 | `1024x680` 按 `196/480/280/36` minimum 与 handle metrics 做 hard-stop；Export temporary layout、window resize、不可实现 ratio 与 AI rail temporary state 只用安全 projection | 不自动隐藏或折叠 Media，不用 fallback/opaque state/假内容换空间；保存 ratio 不因 temporary geometry 被覆盖 |
| 隐私 | v3 是 layout-only record：现有 root/Dock/AI layout fields 加单一 `upper.media.ratio` | 不含媒体路径、文件、缩略图、选择、任务、网络、Project 内容、媒体状态、tab/session identity、bytes 或上传数据 |

事件写入规则进一步固定如下：

- Media press、move、no-op release、cancel、Export 临时布局、window resize 和 Project switch 不写入或清除
  `upper.media.ratio`。Project switch 只继续使用 application-private record，不建立 per-Project preference。
- AI toggle/rail state 与 Dock manual collapse 可以按各自既有 owner 规则处理自己的字段，但不得从临时 geometry
  改写、替换或清除已存在的 Media ratio；任何合法的整 record v3 write 都必须原样 carry forward 该 ratio。对尚未
  含 Media 字段的严格 v2 record，首次合法 v3 serialization 只注入固定迁移默认 `0.20`；这项 schema 注入不是
  AI/Dock action 对 Media ratio 的更新。Media 不增加 collapse 或 last-visible 状态。
- v2 migration 注入的 `0.20` 只有在一次合法 v3 record serialization 中才可落到既有 key；这不是上述临时事件的
  write-back，也不是 AI、Export、resize 或 invalid preference 更新 Media 的例外路径。
- 无效 preference、minimum 冲突或窗口 resize 都不得为了“修正”数据而清除、回写或改写保存值。QSettings 写入
 失败仍只恢复同一 key 的旧 serialized value。

#### 20.15.5 保留的 009A 禁令与后续实现门

009A 的 Media body 继续为空、无数据 owner、无状态 owner、不可交互；不显示 Import、Search、cards、Source
Monitor、加载/选择状态、thumbnail、路径、文件、网络、假错误、假状态、placeholder 文案或任何未实现按钮。
静态标题 `Media`（如使用）不是 tab、button 或 Command 入口。该 preference repair 不创建 Media CommandId、
Media data state、Project field、public API、第二 Media pane、第二 splitter、第二 renderer、第二 Theme owner
或第二产品路线。

009A1 形成时要求后续 reserved shell 实现必须用现有 private codec/Workspace test owners 验证：严格 v2 decode
与字段保留、v3 exact shape round-trip、v1/unknown/corrupt/extra-field rejection、`0.20` default、
minimum/handle projection、Media changed-release 的单次 v3 write、press/move/cancel/no-op 的零 Media update，
以及 Export、resize、Project switch、AI state、Dock collapse 和 write failure 的 carry-forward/不写入结果。
上述形成时要求已由第 20.16.1–20.16.2 节的实际源码、测试和全量自动验证登记；本次 docs-only 复审不新增
测试、不修改源码。

不需要新 ADR：009A1 没有新增 owner、依赖或产品路线，只在既有 `_WorkspaceLayoutPreferences` 内原子修复一个
已发现的 schema 边界；007B2/007D 的 v2-only 文字保留为形成时的 AI/Dock 历史记录，不与本节形成第二 current
writer oracle。若后续实现需要第二 preference owner、Project/schema/public API、Media 状态、CommandId、代码外
的第二路线或测试范围越界，必须标记 `CONFLICT` 并停止回到战略门。

`009A1` 形成时“v3 codec、Media reserved shell 接线和测试仍未完成”的文字只保留为历史语境。
当前 v3 codec、reserved shell 接线及自动测试范围由第 20.16 节的
`REVIEW-IMPL-DESKTOP-MEDIA-RESERVED-SHELL-009B = VERIFIED` 收口；009B 的累计正式 GUI 矩阵已由第
20.16.4 节登记为全部 `PASS`；完整 Media Product、Import、Source Monitor、无障碍、完整 Desktop UI
和发布仍为 `DEFERRED` 或后续独立门。

### 20.16 `REVIEW-IMPL-DESKTOP-MEDIA-RESERVED-SHELL-009B = VERIFIED`

`REOPEN 20.14/20.15` 仅针对其中“v3 codec、Media reserved shell 接线和测试尚未实施”的状态陈述，
不重开 009A/009A1 已接受的 owner、负向边界、minimum、取消恢复或 schema 设计。实际源码、测试与 Git
差异是本次状态触发证据；本批只修改本 Architecture 文档和 `PROJECT_CONTEXT.md`，不修改实现、测试、
QSS/QML、Product、Contract、ADR、依赖或 API Map。

#### 20.16.1 已验证的源码与测试范围

当前实现与 20.14/20.15 一致，证据 owner 为既有 private Qt modules 和既有 UI tests：

| 范围 | 已验证结果 | 证据边界 |
| --- | --- | --- |
| preference owner/key | `_WorkspaceLayoutPreferences` 仍是唯一 application-private owner，继续使用原始 `QSettings` key `workspace/layout_preferences`；未出现第二 store、Project 字段或公共 settings API | `_workspace_layout_preferences.py` 与 QSettings identity/round-trip 测试 |
| codec/schema | 严格 v3 exact shape；严格 v2 只在内存中迁移并注入 `0.20`；非法、未知、损坏、缺失或 extra key 安全失败；写入/`sync` 失败 transactional restore 同一 key 的旧 serialized value | `_workspace_layout_preferences.py` 与 codec/migration/failure Qt tests |
| Upper topology | Media、Program、Dock、AI 四列按此顺序存在；minimum 分别为 `196/480/280/36` logical px；Media 不可折叠，Media/Program 使用相邻 splitter，空 body 不可交互 | `_workspace_layout.py` 与 1920、1280、1024x680 topology/theme Qt tests |
| Media interaction | Media drag 只在成功且实际改变的 release 写 ratio；cancel、Escape、close、resize、no-op、stale/owner stop 不写；写失败恢复旧 ratio；Export 临时布局不写 | Workspace Qt tests 的 Media drag、cancel、resize、Export 与 failure cases |
| carry-forward | Export、resize、Project switch、AI state、Dock collapse/restore 均保留 Media preference；重开/切换后从同一 application-private record 恢复 | Workspace preference restore、AI/Dock、Export 与 project/tab cases |
| invariants | 布局行为不改变 Project、history、dirty、revision、selection、playhead 或媒体内容；未新增公共 API、Project JSON 字段或 Timeline renderer 路线 | Project-state assertions、full pytest、Git diff/name audit；private modules 的 `__all__` 仍为空 |

这些证据只证明上表所列的实现闭集。`Media` 静态标题和空 shell 不是 Media Product 入口，也不产生
Import、Search、Source Monitor、媒体状态或媒体读取。

#### 20.16.2 自动验证记录

在本任务临时目录规则下，受影响的 `tests/ui/test_qt_application_entry.py`、
`tests/ui/test_qt_semantic_theme.py`、`tests/ui/test_qt_workspace_window.py` 三个 Qt 测试文件为
`230 passed、0 skipped、23 warnings`；全仓 `python -m pytest` 为 `2695 passed、1 skipped、29 warnings`。
warnings 均为既有
`av_preview_controller.py:240` 的 PySide `Failed to disconnect` `RuntimeWarning`，没有 009B failure。
`python -m compileall -q src tests examples` 通过，`git diff --check` 通过。全仓测试与 compileall 均以
`tests/.tmp/REVIEW-IMPL-DESKTOP-MEDIA-RESERVED-SHELL-009B/` 下的进程临时目录和 pycache 运行。

全量 Markdown 本地链接检查覆盖 `83` 个 Markdown 文件、`799` 个本地目标：缺失文件目标为 `0`；发现
3 个既有缺失锚点，分别位于 `docs/app/DOCUMENT_LIFECYCLE_V0_1.md` 与
`docs/architecture/MOVIX_V2_V0_12_PLAN.md`，目标指向 `docs/app/COMMAND_ROUTING_V0_1.md` 或
`docs/app/DOCUMENT_LIFECYCLE_V0_1.md`。这些文件不在本任务允许范围内；本次新增/修改的 009B 状态
没有引入缺失的本地文件目标，锚点问题作为范围外文档残余风险保留。

本次 Git 审计确认 cached diff 为空；既有 working-tree diff 仍包含 009B 实现涉及的两个 private source
module、三个 UI test/QSS 文件和本节允许的两份文档。该复审没有暂存、提交、merge、rebase、push 或覆盖
任何既有实现改动。

#### 20.16.3 明确未验证与不声称完成

- 未验证、未实现且不声称完成：Media Product、Import、Search、Source Monitor、媒体读取、媒体加载/选择
  状态、thumbnail、路径、文件、网络或其他 Media 数据能力。
- 已关闭：本节 20.16.4 登记的正式 `movix` 可见 Windows GUI 矩阵，包含三种尺寸、空 Media shell、相邻
  splitter、拖动重启恢复、Escape 取消、carry-forward、稳定性与无 traceback。
- 仍未完成且不声称完成：无障碍、完整 Desktop UI、完整 `NAV-003`/Product 场景、发布及任何完整媒体能力。
  QTest/offscreen 和自动测试不能替代本节已登记的正式可见窗口证据。
- 本状态不改变 Product、Contract、ADR、Project JSON、公共 API、Timeline renderer、依赖或 Git authority。

#### 20.16.4 累计正式 GUI 验收清单（全部 `PASS`）

正式证据只能来自本地物理 Windows console 的真实入口：运行 `movix` 或
`movix PATH_TO_PROJECT`，可使用已有 `tests/fixtures/media/linked_av_project.movix.json` 作为
`PATH_TO_PROJECT`。用户已通过正式入口直接观察并确认以下累计清单全部 `PASS`，覆盖 `1920`、`1280` 和
`1024x680` 三个窗口尺寸。最终 splitter 宽度按用户选择保存，未直接编辑 `QSettings`；本登记不补造截图、
DPR、重复次数、精确像素宽度或未提供的控制台日志。SSH、offscreen、临时窗口和 GUI harness 不构成并替代
本清单的正式证据。

| 项目 | 操作 | 预期可见结果与检查 | 状态 |
| --- | --- | --- | --- |
| 空 Media 与相邻 splitter | 打开正式入口，分别设置三种尺寸，观察 Media/Program 边界并尝试点击 shell body | Media 始终可见且至少 `196`，Program/Dock/AI 保持 `480/280/36` 下限；body 为空、无控件/状态/数据；Media/Program handle 可见且不改变拓扑 | `PASS` |
| Media 拖动与重启恢复 | 拖动 Media/Program handle 到新位置，关闭并以同一 `PATH_TO_PROJECT` 重开 | 成功改变后的 Media ratio 恢复；无第二 pane/key；控制台无 traceback | `PASS` |
| Escape 取消 | press/move Media splitter 后按 Escape，再 release/关闭 | 恢复 drag-start 几何，不写 Media ratio，不改变 Project/history/dirty/revision；pointer capture 释放 | `PASS` |
| carry-forward | 依次操作 Dock、AI、Export、resize、Project switch，再检查/重开 | Media preference 不被这些动作清除或改写；其他布局动作保留 Media ratio；无异常窗口或假 Media 状态 | `PASS` |
| 稳定性与 traceback | 三种尺寸完整走上述流程并观察控制台 | 正式窗口可见、可操作、无 traceback、无重复窗口、无卡死 | `PASS` |

#### 20.16.5 当前阶段与下一步

`REVIEW-IMPL-DESKTOP-MEDIA-RESERVED-SHELL-009B = VERIFIED` 现同时关闭本节列出的自动实现复审范围和
20.16.4 的累计正式 GUI 矩阵；009B 不再为 `DEFERRED`。当前后续仅为独立 Media Product、无障碍、完整
Desktop UI、完整 Product 场景和发布门，不因本次 GUI 证据而改变其边界。

#### 20.16.6 Formal Media Panel observation 接线

`IMPL-FORMAL-MEDIA-PANEL-OBSERVATION-001`在既有左侧Media body内接入正式但范围受限的只读观察界面，
取代20.14–20.16中仅针对009B空body的当前状态描述。布局拓扑、minimum、splitter和preference owner不变；
该接线不重开009B的历史验收。

- 每标签private runtime持有Asset选择、generation、owner subscription和冻结投影；Core Project/Asset/Stream
  仍是唯一持久真相，Qt widget不是Asset、task或结果owner。
- 空状态复用现有正式`Import Media...` QAction；列表、详情与Recheck只经过Workspace唯一
  `MediaObservationOwner`。Recheck不建立CommandId、Project writer、history transaction、baseline或接受动作。
- request/result逐值携带tab/session/runtime、Project identity/revision、Asset与source context correlation；
  Project变更、Undo/Redo、Import、Save As、关闭或runtime revoke会使旧结果失效，迟到、cancelled或stale
  delivery不进入其他标签。
- 本批只实现Media observation；Replace、Relink、Source Monitor、Add to Sequence、Asset 删除、搜索、筛选、
  排序、真实thumbnail、proxy/cache和完整恢复工作流仍未实现。物理Windows正式窗口验收另记为`DEFERRED`，
  SSH下的offscreen/QTest不替代该证据。该范围是本批次成文时的边界；后续批次已实现Strict Relink/
  Replace/Reselect、Source Monitor与代表缩略图，当前Media Panel的可见布局与交互规则由§20.19拥有。

### 20.17 `DESIGN-QT-UI-INTERNATIONALIZATION-FOUNDATION-009E = Accepted`

本节是 Movix Qt Widgets + Qt Quick i18n foundation 的唯一 current oracle。该接受登记来自用户已确认的
语言和生命周期决定；`PROJECT_CONTEXT.md` 只记录当前阶段状态，不与本节建立第二行为 oracle。

#### 20.17.1 用户结果、Product 锚点与范围

用户结果是：应用启动时按系统 locale 选择可用静态 UI 文案；系统 locale 为 `zh_CN` 时显示已加载的
Simplified Chinese catalogue，其余 locale 保留 English source text。Widgets 和 Qt Quick 在同一应用
生命周期内看到一致的翻译结果，动态工程内容保持原样。

本决定沿用本文既有 Desktop UI Product 锚点 `NAV-003`、`NAV-006`、`VIS-003`、`VIS-004`、`WP-SC-001`、
`WP-SC-002` 及其现行 Contract/测试边界，不新增或改写 Product/PRD ID；`009E` 是 foundation 设计编号，
不是 PRD 编号。设计接受本身不代表 catalogue、中文翻译、全仓历史文本迁移、完整无障碍、完整 Desktop UI 或
发布完成；`009E1`/`009E1R` 的实现与验证状态见 §20.17.8。

#### 20.17.2 唯一 owner、生命周期与资源边界

唯一 owner 是 application-private `_QtTranslationOwner`。`application.py` 创建 `QApplication` 后，必须在
任何 `WorkspaceWindow`、`QQuickView` 或 `QQmlComponent` 创建前建立并持有它，直到 application 生命周期结束。
只有该 owner 可以创建、加载、安装或释放 `QTranslator`；不得在 Workspace、Timeline adapter、QML component、
测试 helper 或其他模块中创建第二 translator owner。该 owner 不进入 package `__all__`，不成为公开 API。

| 边界 | 唯一职责 | 明确不拥有 |
| --- | --- | --- |
| `application.py` / `_QtTranslationOwner` | 启动时读取系统 locale、校验并安装完整 translator；应用退出时释放 | Workspace 布局、Project、运行时语言切换、第二 composition root |
| Qt Widgets | 静态文案使用 `tr()` 或 `QCoreApplication.translate()`；Action text、tooltip、status tip 和菜单沿同一路径 | CommandId、快捷键、可用态、Project/user data |
| Qt Quick/QML | 静态文案使用 `qsTr()` | `qsTrId()`、翻译 owner、locale 选择、业务状态 |
| `movix.ui` / ViewModel | 保持 Qt-free；私有 render projection 区分系统 fallback 文案与用户文本 | `QTranslator`、Qt 类型、统一翻译动态 model label |
| Theme/QSS | 只消费既有视觉 token，负责颜色、边框、间距、密度和呈现状态 | 文案、翻译、命令、可见性、布局拓扑 |
| 资源/打包 | `.ts` 源文件在仓库根 `i18n/`；编译 `.qm` 在 `src/movix/ui/qt/resources/translations/`，仅 `.qm` 进入 package data | `.ts` 运行时加载、Project 字段、持久化语言设置 |

009E 设计形成时曾记录源码尚未有 `QTranslator`、`qsTr()`、`qsTrId()` 或 catalogue，package data 也没有
translation 资源；这是设计阶段的历史状态，已由 `009E1`/`009E1R` 结束。当前唯一 owner 已使用
`QTranslator`、Widgets `tr()`/`QCoreApplication.translate()` 和 QML `qsTr()`，`.ts`/`.qm` 已按上表路径
提供并由 package data 纳入 `.qm`；实现阶段复用了既有 PySide6/Qt 工具链，未引入新的 runtime dependency。

#### 20.17.3 语言、fallback 与翻译边界

固定策略如下：

1. source locale 是 English `en`，source text 必须可独立作为正式 UI 文案。
2. 首批目标语言只有 Simplified Chinese `zh_CN`；启动时对 Qt system locale 的 canonical name 做精确
   `zh_CN` 判定，命中才尝试加载中文 `.qm`，其他 locale 直接使用 English source text。
3. catalogue 缺失、无法读取、无效或损坏时，owner 不安装半加载 translator，应用 fail-open 到 English
   source text；不阻止启动、不伪造错误、不把 catalogue failure 变成 Project 或媒体状态。
4. 不提供运行时切换、语言选择 UI、QSettings preference 或 Project 字段。运行时切换是 `FRONTIER`，只有
   独立门同时定义 Widgets `LanguageChange` 和 QML retranslate 生命周期后才可重新评审。
5. 用户项目名、轨道名、Clip 名、媒体名、路径和其他用户提供文本原样显示。时间码、帧率、数值、数值格式、
   错误码、CommandId、objectName、QSettings key 和测试 selector 都不翻译。
6. 私有 projection 可以提供系统 fallback，例如 Timeline、Video/Audio track fallback、Checking media、
   Media status unavailable 以及 renderer failure/degraded 辅助文案；这些必须与用户动态 label 明确区分。
   不得把所有 `modelData.label`、track name 或 clip name 统一送入翻译。

#### 20.17.4 候选路线与 ADR 判断

| 候选 | 判断 | 取舍 |
| --- | --- | --- |
| Qt `QTranslator` + Widgets `tr()`/`QCoreApplication.translate()` + QML `qsTr()` | **Accepted，推荐** | 一个 application-private owner 同时覆盖 Widgets/QML，复用 Qt TS/QM 工具链；代价是本批必须建立启动时加载、打包和 fail-open 测试 |
| QML `qsTrId()` 为主、Widgets 使用 ID catalog | `DEFERRED`/不采用 | 可支持稳定 ID，但会引入第二套 source-ID 约定并扩大当前 projection、工具和迁移边界；与本批明确禁止 `qsTrId()` 不一致 |
| gettext 或其他并行翻译系统 | `DEFERRED`/不采用 | 会产生第二 translator/toolchain owner、额外资源边界和运行时语义，不符合 Qt Widgets/QML 单一路径 |

本决定不需要 ADR：没有引入公开边界、公开 API、持久化 schema、Project/schema、runtime dependency 或
不可逆技术路线；既有 Qt application composition 仍是唯一接线点。没有需要 `REOPEN` 或 `SUPERSEDE` 的既有
i18n Accepted oracle；009E 建立唯一 current foundation，不与历史文字并列。

#### 20.17.5 正常、失败、取消、降级与隐私矩阵

| 状态 | 结果 | Project、history、revision 与外部副作用 |
| --- | --- | --- |
| 正常 | application 创建 owner；精确 `zh_CN` 且 `.qm` 有效时安装中文，否则使用 English source text；所有后续 Widgets/QML consumer 看到同一选择 | 仅 application-global translator 状态变化；不改变 Project、dirty、history、revision、selection、playhead 或媒体内容 |
| 失败 | `.qm` 缺失、无效、损坏或加载异常时丢弃该 translator 并 fail-open 到 English；不显示假错误 | 启动继续；不安装半加载 translator，不写 Project/QSettings，不产生第二 store 或错误媒体状态 |
| 取消 | 当前没有用户可取消的 locale 操作，也没有运行时切换；启动前后不存在切换事务 | 不适用的取消窗口不制造状态；application 退出按既有生命周期释放 owner |
| 降级 | 非 `zh_CN` 或无可用中文 catalogue 时使用完整 English source text；这不是产品错误 | 不隐藏 UI、不改写动态数据、不启用第二路线、不阻止 Workspace/Timeline 创建 |
| 隐私 | 只读取系统 locale 和随包提供的 translation resource；不读取或上传 Project/media 内容 | 不持久化语言偏好，不记录项目名、路径、轨道名、Clip 名或媒体名的翻译副本 |

#### 20.17.6 009E1/009E1R 已实施范围与后续债务

`009E1`/`009E1R` 已实施并复审以下 Timeline/Workspace 静态文本范围：

- `product_shell.py` 的菜单/Action text、tooltip、status tip：New、Open、Save、Save As、Close Tab、Undo、
  Redo、Split、Delete、Export、Exit、Diagnostics、Zoom Out、Zoom In、Fit Sequence、Fit Selection；保持现有
  `CommandId`、QAction identity、shortcut、router 和可用态不变。
- `_window_chrome.py` 和 `_workspace_layout.py` 的菜单辅助文案、Media、Program Settings、Back、AI、Program
  Monitor、Timeline、Export、Collapse/Expand 辅助文案；不翻译工程标题和其他动态用户数据。
- `timeline_leaf.qml` 的 Snap、renderer unavailable/degraded 和 LINKED 等静态文案；ruler/timecode、数值、
  `modelData.label`、resource token、错误码和动态 projection 数据保持其既有技术/用户数据边界。
- `_timeline_render_projection.py` 中可见的系统 fallback 文案；系统 fallback 与用户 label 必须有可审计区分，
  并保持 ViewModel Qt-free。

后续债务包括 `_welcome_page.py`、`_workspace_program_settings.py`、`preview_panel.py`、`export_panel.py`、
`_diagnostics_dialog.py`、`_workspace_exit_dialog.py` 及其他历史 Qt 文案。它们后续迁移时仍必须遵守本节，
但不因 009E 接受而宣称已迁移；Program Monitor 的真实播放失败仍必须保持诚实。

#### 20.17.7 历史实施任务提示（009E1 / 009E1R）

以下代码块是 `009E` 设计接受后用于实施 `009E1`/`009E1R` 的历史任务提示词；它保留原始 allowlist、停止线
和验证要求，不是当前实施门、当前授权或新的 Accepted oracle：

```text
这是当时的实际执行阶段提示词，建议在客户端使用 `luna max` 以控制 token 消耗。

# IMPL-QT-UI-INTERNATIONALIZATION-FOUNDATION-009E1

目标：实现已 Accepted 的 `DESIGN-QT-UI-INTERNATIONALIZATION-FOUNDATION-009E` 最小 Qt Widgets + Qt Quick
i18n foundation，并迁移本任务明确列出的 Timeline/Workspace 静态文案。

前置：完整读取 AGENTS.md、docs/PROJECT_CONTEXT.md、docs/DOCUMENTATION_INDEX.md，以及
docs/architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md §20.17。复核当前 branch、HEAD、origin 关系、
git status、cached diff、009B 登记的八个既有未暂存文件和 `git diff --check`。不得恢复、格式化、暂存或夹带
既有改动。

允许修改文件（严格 allowlist）：
- src/movix/ui/qt/application.py
- src/movix/ui/qt/_translation.py（新建，唯一 private `_QtTranslationOwner`）
- src/movix/ui/qt/product_shell.py
- src/movix/ui/qt/_window_chrome.py
- src/movix/ui/qt/_workspace_layout.py
- src/movix/ui/viewmodel/_timeline_render_projection.py
- src/movix/ui/qt/resources/timeline/timeline_leaf.qml
- pyproject.toml
- i18n/movix_zh_CN.ts（新建）
- src/movix/ui/qt/resources/translations/movix_zh_CN.qm（新建生成资源）
- tests/ui/test_qt_translation.py（新建）
- tests/ui/test_qt_application_entry.py
- tests/ui/test_qt_workspace_commands.py
- tests/ui/test_qt_workspace_window.py
- tests/ui/test_qt_window_chrome.py
- tests/ui/test_qt_timeline_quick_adapter.py
- tests/ui/test_timeline_render_projection.py

禁止修改：所有其他 src/、tests/、docs/、Product、Contract、ADR、DOCUMENTATION_INDEX、tokens/QSS（除非
本 allowlist 另行列出，当前未列出）、Project/schema、公共 `__init__.py`、API Map、README、示例和任何 Git
状态。不得安装依赖、创建第二 translator/theme owner、使用 `qsTrId()`/gettext、增加公开 API、QSettings
语言 key、Project 字段、runtime language switch、第二 renderer、媒体状态、假媒体、第二 command 路线或
fallback UI。

实现不变量：
- source locale 为 English `en`；只有 Qt system locale canonical name 精确为 `zh_CN` 时加载
  `movix_zh_CN.qm`，其他 locale 保留 English source text。
- `application.py` 在任何 WorkspaceWindow、QQuickView 或 QQmlComponent 创建前建立并持有唯一
  `_QtTranslationOwner`；Widgets 只用 `tr()`/`QCoreApplication.translate()`，QML 只用 `qsTr()`。
- `.ts` 仅位于仓库根 `i18n/`，`.qm` 仅位于 `src/movix/ui/qt/resources/translations/`，只有 `.qm`
  进入 package data。catalogue 缺失、无效或损坏时不安装半加载 translator，fail-open 到 English，启动不被阻止。
- ViewModel 保持 Qt-free；系统 fallback 文案与用户项目/轨道/Clip/媒体名称分开，时间码、帧率、数值、路径、
  错误码、CommandId、objectName、QSettings key 和测试 selector 不翻译。
- QSS/Theme 只拥有视觉 token；不得通过 QSS 驱动翻译、命令、可见性或布局拓扑。现有 QAction/CommandId/
  shortcut/router identity 必须保持。

聚焦测试：
- 新 `test_qt_translation.py` 覆盖唯一 owner、application 创建顺序、en/zh_CN/其他 locale、缺失/无效/损坏
  catalogue 的 fail-open、无半加载 translator、无运行时切换入口、Widgets/QML 共享结果和动态文本不变。
- 更新 application entry、workspace command/window/chrome、Timeline Quick adapter 和纯 projection 测试，
  证明静态文案可翻译但 CommandId、shortcut、objectName、技术数值和用户数据不变。
- 运行受影响 Qt/纯 Python 测试、依赖方向与禁止项扫描、package data 检查、`git diff --check`；按仓库规则设置
  `tests/.tmp/IMPL-QT-UI-INTERNATIONALIZATION-FOUNDATION-009E1/` 临时目录。不要运行与本任务无关的全量 UI 重构。

正式 GUI 验收：自动测试后，只能使用正式 `movix` 或 `movix PATH_TO_PROJECT` 入口，在真实 Windows console
分别以系统 locale 为 `zh_CN` 和非 `zh_CN` 启动。检查菜单、Action、Workspace、Timeline 的静态文案分别显示
中文或 English source；Project/track/Clip/media 名称、路径、时间码、数值和错误码不被翻译；无语言设置 UI、无
运行时切换、无假媒体/假错误、无 traceback、无重复窗口。若没有真实双 locale 环境，GUI 项目保持 `DEFERRED`，
不得用 offscreen、临时窗口、HTML 或 GUI harness 替代。

停止线：发现 locale、owner、fallback、资源路径与 §20.17 不一致，或需要额外依赖、公开 API、持久化语言设置、
Project/schema、第二 translator/theme owner、第二 renderer、第二 command 路线、假数据或未列文件，立即标记
`CONFLICT` 并停止回流。不得通过硬编码中文/英文绕过 i18n。

交付：报告实际 diff/行号、测试和扫描证据、catalogue/package 生成结果、正式 GUI 状态、剩余历史债务和完整
Git 状态。不得暂存、提交、merge、rebase、push 或恢复既有改动。
```

#### 20.17.8 实施状态、验证与剩余范围

`REVIEW-IMPL-QT-UI-I18N-FOUNDATION-009E1 = VERIFIED`。`009E1R` 已修复 command-reason
catalogue 提取与早期 translator 生命周期。实现已经建立唯一 application-private `_QtTranslationOwner`：
`application.py` 在创建 `QApplication` 后、任何 `WorkspaceWindow`、`QQuickView` 或 `QQmlComponent` 前建立并
持有 owner，应用退出时释放。启动时只对 Qt system locale 的 canonical name 做精确 `zh_CN` 判定；命中才尝试
加载 `src/movix/ui/qt/resources/translations/movix_zh_CN.qm`，其他 locale 直接保留 English source text。

`.ts` 源文件位于 `i18n/movix_zh_CN.ts`，仅编译后的 `.qm` 位于 package data；有效 catalogue 安装到同一
application translator，缺失、无效、损坏或加载异常均丢弃 translator 并 English fail-open，不阻止启动、不安装
半加载 translator、不伪造错误。catalogue 共 80 条 `finished` message。Widgets/QML 静态文案已分别通过
`tr()`/`QCoreApplication.translate()` 与 `qsTr()` 接入；私有 fallback sentinel 已实施，用于区分可翻译的系统
fallback 与不翻译的用户动态文本。项目名、轨道名、Clip 名、媒体名、路径、时间码、帧率、数值、错误码、
`CommandId`、`objectName`、QSettings key 和测试 selector 均保持原样。

受影响测试为 `356 passed`；全量自动门为 `2707 passed、1 skipped`。既有 29 个 `av_preview` disconnect
warnings 保持为非阻塞清理噪声。实现没有第二 translator、语言 preference、运行时切换或 Project/schema/API 变化；
运行时切换仍为 `FRONTIER`，非本批历史 Qt 文案迁移仍为 `DEFERRED`。

正式 `zh_CN` GUI 验收：用户通过正式 `movix` 入口在真实 Windows 系统 locale 下直接观察，确认
`QLocale.system().name() = zh_CN`。Widgets/QML 静态中文文案、动态用户数据保持原样，以及正式入口稳定性
均由用户确认通过；该项正式 GUI 证据为 `PASS`。自动测试中的 English fallback 只证明自动 fallback 行为，
不属于正式 GUI 证据。

非 `zh_CN` 真实系统 locale 未执行，继续 `DEFERRED`；因此 009E 只关闭 `zh_CN` 正式 GUI 子门，不宣称
双 locale 正式 GUI 门完成。该延期不改变本 foundation 已 `VERIFIED` 的自动证据，也不等同完整无障碍、完整
Desktop UI、完整 Product 或发布完成。

### 20.18 `REVIEW-IMPL-QT-TIMELINE-VISUAL-CONVERGENCE-009C4 = VERIFIED`

本节登记 009C4 及 R/R2/R3/R4 的最终实现复审。R/R2/R3/R4 是同一条
Timeline visual convergence 实现链上的人工验收修复，不是第二路线，也没有
新增 owner、renderer、Project schema、公共 API 或兼容路径。本节对应
[Timeline Editing Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)
§7.2、`TE-REQ-041`–`TE-REQ-045`、`TE-SC-014`、`TE-SC-015`，并遵循
Timeline Rendering Architecture §5.6.6 的已接受边界。

#### 20.18.1 最终可见行为

- ruler 使用真实 `Time`、`FrameRate` 和 accepted viewport 生成连续、自然的
  major/minor tick；tick 只存在于 ruler，不延伸到轨道 body。
- ruler、canvas 和 track lane 使用既有 semantic token hierarchy。Track Header
  来自真实 projection，并与对应的 V/A lane 对齐。
- 普通 Clip、linked A/V composite card 和完整 playhead 层级均可见，时间映射
  与同一 accepted projection 保持一致。
- Undo、Redo、Zoom、Fit 的按钮各自复用既有同一 `QAction` 实例及路径；Snap
  继续由 adapter 私有 owner 持有。
- splitter 只改变语义视觉表现，不改变 hit geometry、preference 或 Escape
  cancel 语义。

#### 20.18.2 最终 horizon 语义与不变量

- 内容可视宽度仍为 `(W - gutter - 2 * framing) / scale`。
- presentation horizon 额外覆盖右 framing，使 ruler/lane 到达最终 viewport
  右边缘；右 framing 只扩大 presentation horizon，不扩大内容可视宽度，亦不
  改变 visible time 的真相。
- tick 按自然间隔生成到最终 presentation horizon；最后一个自然 tick 必须位于
  viewport 右边界或其外侧，QML 通过 ruler clip 裁切边界外部分；不强造一个恰好
  位于右边缘的非自然 tick。
- Move、Undo/Redo、zoom、scroll、Fit、resize，以及 scrollbar 动态转换后的
  accepted viewport 变化都会重新计算 horizon、ruler/lane 宽度和 tick。
- 该转换不改变 visible time、Fit、scroll maximum、navigation tail、节目 EOS、
  Project/history/dirty/revision 或项目 duration。

#### 20.18.3 自动证据与正式入口人工证据

修复前动态 Move 场景中 ruler/scene 右边界为 `1088`、最后 tick 为 `1024`，
存在 `64px` 缺口；修复后最后自然 tick 为 `1120`，覆盖 `1088`。accepted
viewport、root、container 和 scrollbar 状态一致，`pending proposal = false`。

已登记的自动证据为：聚焦测试 `195 passed`；全量 pytest `2783 passed,
1 skipped`；`compileall`、package-data/禁止项扫描和 `git diff --check` 通过；
cached diff 为空；canonical fixture 与 HEAD hash 一致；范围外新增路径为 `0`。

用户已通过正式入口
`movix tests/.tmp/009C4R4/linked_av_project.movix.json`，在 `1920`、`1280`、
`1024x680` 三种尺寸下完成累计人工验收，检查 initial、Move later、Move earlier、
Undo、Redo、zoom、scroll 和 Fit；各状态的 ruler/tick/lane 均无右侧空白，且无
traceback。该文件是 tracked canonical fixture 的任务临时副本；用户未直接打开或修改
tracked canonical fixture。CUA 未暴露应用不改变该结论，用户直接观察属于正式产品入口
证据，因此本范围不再标记为 `DEFERRED`。

#### 20.18.4 范围边界

本节只关闭 009C4 的 Timeline visual convergence 实现、自动证据和正式入口
人工验收，不代表完整 Desktop UI、Timeline Product、Media Product、真实
waveform/filmstrip、decoder/cache、无障碍、性能、Linux、打包或发布完成。

009B Media splitter 的独立完整人工矩阵现为 `PASS`。009E 的 `zh_CN` 正式 GUI 子门为 `PASS`；只有非
`zh_CN` 真实 Windows 系统 locale 的正式 GUI 验收仍为 `DEFERRED`，因此不宣称双 locale 门完成。上述独立
门的其他范围边界不会因本节登记而改变。

### 20.19 Media Panel 卡片网格与悬停详情（`IMPL-MEDIA-PANEL-GRID-001` = 自动回归通过，正式 GUI = `DEFERRED`）

本节是当前 Media Panel 卡片式素材展示的唯一规则来源。它把既有按标签只读 observation、唯一
`RepresentativeThumbnailOwner`、`_WorkspaceCommandRouter` 与 Media Panel → Timeline 拖放语义
放入统一网格容器，并把 Asset 详情从常驻详情区移到卡片悬停提示；不新增 Product scenario、owner、
Project schema、公共 API、持久化字段或第二条媒体/selection/drag 路线。本节整体替换此前
`IMPL-MEDIA-PANEL-MASONRY-001` 的“最短列瀑布流 + 卡片高度随素材显示宽高比变化 + 常驻详情区”规则：
旧规则不再有效，不得与新规则并列执行。直接 Product 锚点仍是
[Media Requirements](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) §10.1（Asset 摘要）、
§10.2（选择、焦点与键盘）、§11.2（代表缩略图显示转换）与 §12（Add to Timeline 交接），
以及 Desktop `MED-005` / `OPEN-008`。

#### 20.19.1 布局与几何规则

- 卡片容器是私有 `_MediaGridView`（`movix.ui.qt._media_panel_grid`），每列等宽、每行等高；列数为
  `floor((可用宽度 + 间距) / (最小卡片宽度 + 间距))`，可用宽度取视图宽度减去竖直滚动条预留宽度，
  不随滚动条临时显隐变化。窄面板退化为单列。
- 卡片按 Core `Project.assets` 顺序以行优先（从左到右、从上到下）确定地放入网格；同一输入的几何结果
  可重复，缩略图迟到、状态或摘要变化不改变顺序、不重排，也不改变任何卡片的尺寸与位置。
- 同一视图内所有卡片宽高一致。卡片高度只由当前卡片宽度、固定区域（16:9 缩略图区、最多两行名称区、
  单行摘要区、单行状态区）与字体度量决定，与素材显示宽高比、缩略图是否到达、名称长度和状态文案无关。
- 缩略图区域统一为 16:9，不随素材比例变化；实际画面以代表图 artifact 的真实显示方向（媒体 owner 已
  应用 Core `display_transform`，含 rotation 与 PAR）用 `KeepAspectRatio` 居中绘制并留边，不拉伸、
  不裁切。非 16:9 画幅因此在区域内留边，而不是改变卡片几何。代表图缺失或不适用时使用既有占位 token，
  占位不冒充成功缩略图。
- 不依赖 artifact 像素尺寸或 observation 显示宽高比推断卡片几何；两者只影响实际绘制的画面。名称区
  固定为最多两行高度，因此一行名称与两行名称的卡片高度相同。
- 每个 Asset identity 对应一个可复用卡片 widget；刷新只更新变化内容，不为每次交付重建全部卡片。在已经显示的面板中新建的卡片必须显式显示：Qt 子 widget 在已可见父级下创建后默认保持隐藏，若只靠父级首次 show 传播，后续 Import 的素材卡会一直不绘制而看似导入失败（回归见 `tests/ui/test_qt_media_panel_grid.py::test_cards_added_to_a_live_view_stay_visible_and_reachable` 与 `tests/ui/test_qt_media_import_review.py::test_consecutive_formal_imports_keep_every_asset_card_visible`）。
- resize 后保持选中 Asset identity 与焦点，并以“原首个可见卡片 + 相对视口偏移”恢复滚动锚点。

#### 20.19.2 卡片内容、悬停提示、焦点与键盘

- 卡片显示可读名称（最多两行，超出以省略号结束）、路径消歧、时长或诚实未知状态、已确认 Stream
  摘要、状态图标与状态文案（含 checking/offline/changed/unbound/binding mismatch/decode failure
  等）。缩略图、名称与必要的异常/离线状态标识留在卡片上，关键错误不只在提示中。
- 面板不再保留常驻详情区，其高度全部归还素材网格；Asset 详情的唯一呈现位置是卡片悬停提示。提示
  走既有 Qt `QWidget` tooltip 路径（平台悬停延迟、丰富文本自动换行），不新增自定义弹窗 owner。最小
  内容为完整名称、完整路径、时长、已确认 Stream、当前状态与必要恢复说明。
- 提示中的用户文本（Asset 名称、路径）必须按 HTML 转义后嵌入：名称或路径包含 `&`、`<`、`>`、
  引号等字符时按字面显示，绝不当作标记解释；长路径借助丰富文本换行，不撑出屏幕。
- 卡片与其可见子区域共享同一提示，鼠标停在缩略图、名称、摘要或状态上显示的都是当前 Asset 的提示。
  起拖、滚动、卡片移除、面板隐藏、切换/关闭标签时立即清除已显示的提示，并在拖动期间抑制提示；
  拖动期间不出现原生提示遮挡跟随指针卡片或 Timeline placement ghost。
- 完整名称、路径、状态与恢复说明同时通过无障碍名称暴露，不只依赖鼠标 hover。Relink/Replace/
  Reselect/Remove from Project/Recheck 仍是工具栏入口；提示不承载操作按钮，也不替代这些入口。
- 选择只属于当前标签，与 Timeline Clip selection、Source Monitor range 和 Program playhead 分离；
  单击不修改 Project、history、dirty 或 revision。
- 键盘在网格内移动：`Left`/`Right` 在同一行内移动一项并在行首/行尾停住，`Up`/`Down` 移动一列并在
  首/末行夹取，`Home`/`End` 首尾，`PageUp`/`PageDown` 约一屏（可见行数 × 列数），
  `Enter`/`Return` 激活；选中卡片同时以选中高亮与可见焦点环表达，不只用颜色。Media 焦点下
  `Delete`/`Backspace` 在面板内被消费，只请求正式“Remove from Project”入口并走同一确认、引用检查
  与单一 Project 事务，绝不落到 Timeline Clip 删除。

#### 20.19.3 拖放、工具栏与窄面板不变量

- 拖动状态机仍位于面板私有视图内并以 Asset identity（不是行号或索引）冻结本次拖动；
  超过既有 `startDragDistance` 才报告拖动开始，布局更新或缩略图到达不改变被拖 Asset。
- 继续交付既有 `drag_started`/`drag_moved`/`drag_released`/`drag_cancelled` intent；
  `movix.app` 仍唯一拥有放置计划、目标解析、fresh admission 与 `PlaceClipsEdit` 原子提交，
  跨 QWidget/Qt Quick 原生窗口边界的 move/release 交接不变。
- 越过 `startDragDistance` 并成功 armed 后，单个 Workspace 级私有 `_MediaDragPreview`
  （`movix.ui.qt._media_drag_preview`）显示一张跟随指针的只读预览卡片：它复用同一 Media Panel
  卡片 content 快照（既有代表缩略图 artifact、真实显示宽高比与省略名称；无 artifact 时用既有诚实
  占位），只回答“正在拖什么”。该卡片是输入穿透、永不获焦点的置顶顶层窗口（`ToolTip` 类型，避免
  `Tool`/普通 popup 抢占激活导致 `WindowDeactivate`），因而能覆盖嵌入式 `QQuickView` 原生子窗口、
  可跨普通 Widgets/Program 持续跟随，且不改变鼠标捕获、不拦截 move/release、不造成重复提交。
  它不表达合法性、目标轨、时间或时长：这些只由 Timeline placement ghost 从既有 app 投影得出，
  非法落点的既有 blocker/message/recovery 不变。进入 Timeline 编辑画布（真实轨道或空 Timeline
  画布）后，浮动卡片隐藏，改由同一 placement ghost 以正式卡面主题与视觉规则呈现：与真实 Clip
  相同的 `video_clip`/`audio_clip` 主题 token、radius、边框与省略标签，linked A/V 复用正式 composite
  卡语义（`video_clip` 主题 + `LINKED` 标签），宽度来自 app `MediaDragIdentity` 的有效时长并随当前
  缩放缩放，y/height 贴合目标轨道；非法落点用 error 主题显示禁止状态。移出画布（时间尺、轨头/
  gutter、其他面板）恢复同一冻结卡片；两者互斥，不同时显示。ghost 的 `linked`、`themeToken`
  均来自 app 参与分量与已解析落轨，不在 QML 重算领域规则。拖动期间冻结 Asset identity；release、pending、
  Esc、离开 Timeline（保持 armed）、切/关标签、Asset 移除、renderer revoke 与窗口外松手都在同一次
  `media_drag_finished`/cancel 中立即释放图片引用与临时 Qt 资源，不在鼠标旁留下残影。
- 卡片主体与缩略图区域都是合法拖动起点；卡片内没有会误触发拖动的内联按钮。
- Media Panel 工具栏分两行：第一行为 Import 与面板汇总状态，第二行为 Relink / Replace /
  Reselect / Remove from Project / Recheck。面板宽度小于阈值时第二行切换为图标按钮，宽度足够时恢复文字标签；
  任何宽度下按钮完整可见、不截断，汇总状态以省略号收尾而不是裁切字形。
- 竖直滚动条按需显示，横向滚动条始终关闭；内容宽度始终不超过视图宽度。
- 代表缩略图请求的显示规格从 `72x48` 行缩略图提升为有界的 `256x256` 请求上限（见
  [Expected Media Baseline §19.6](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)）：request identity 字段、
  owner 归属与 owner cache 条目上限不变，单条 artifact 因此变大。
- 图片持有边界由两个独立上限组成，不得合并表述：owner 的 bounded LRU 只按条目数约束（默认 128 条）；
  Media Panel 的冻结投影按 Asset identity 各保留至多一条 artifact（重绘所需，按 Asset 数量有界，
  单条 ≤ 192 KiB，卡片只共享该对象，不复制）；拟合显示图只在卡片位于可见带（视口上下各一屏）时保留，
  离屏、标签页隐藏、Asset 移除或缩略图失效都会释放，重新进入可见带时从同一 artifact 重新导出，
  不产生新的 owner 请求，也不新增第二套缓存 owner。本节不声明任何具体项目规模下的总内存数字。

#### 20.19.4 自动证据与未完成边界

已登记的自动证据为：`tests/ui/test_qt_media_panel_grid.py` 聚焦测试（列数与等宽等高卡片/行优先顺序/
不重叠/确定性、统一 16:9 缩略图区不随素材比例或 artifact 像素变化、长中英文名称两行省略且与短名称
卡片等高、单列窄面板与无横向滚动、滚动可达性、resize 锚点、选中/焦点投影、卡片复用与移除回收、
状态与缩略图迟到不改变卡片尺寸或位置、拖动期间缩略图迟到不换素材、Esc 取消、阈值以下只选择、
网格键盘导航与激活、窄面板工具栏不截断、竖屏/横屏/方形/audio-only 真实工程路径、布局不修改
Project/history、常驻详情区不存在且悬停提示包含完整名称/路径/时长/Stream/状态/恢复说明并转义
特殊字符、拖动与滚动/隐藏/移除时清除提示，以及
图片生命周期：派生显示图按可见带有界、离屏/隐藏/移除/失效释放、重新进入可见带从同一 artifact
重导且不新增 owner 请求、不保留全尺寸副本、每个 Asset 只共享一条 artifact），
以及 Media Panel、拖放、Relink/Replace/Reselect、Import、Source→Timeline、主题与 i18n
既有回归；跟随指针预览卡片另由 `tests/ui/test_qt_media_drag_preview.py` 组件级覆盖（输入穿透/不获焦/
置顶/`WA_ShowWithoutActivating`、冻结内容与诚实占位、真实显示宽高比、指针偏移与屏幕边缘夹取、
隐藏/恢复保持同一冻结快照、release 释放 artifact 与派生显示图）及 `tests/ui/test_qt_media_panel_drop_semantic.py` 真实指针覆盖
（阈值以下不显示、越过后显示并复用同一 artifact 对象、随指针移动且不遮挡指针、进入画布后让位给单一
Clip 形 ghost、离开画布恢复同一冻结卡片、release 后立即隐藏且仍只提交一次、Escape 清除、
缩略图迟到不换素材），以及区域互斥与 Clip 外观：
`test_drag_region_switches_pointer_card_and_clip_ghost` 验证外部浮动 → 进入画布显示单一 Clip 形
placement ghost（隐藏浮动卡片）→ 退出恢复同一冻结卡片 → 再次进入 → 松手一次提交；
`test_drag_region_audio_lane_linked_ghost_uses_composite_theme`、
`test_drag_region_invalid_lane_hides_pointer_card_and_keeps_blocker`（非法落点 error 禁止态 + 既有
blocker 零副作用）、`test_drag_region_empty_timeline_reuses_auto_create_ghost`（空 Timeline 自动建轨预览、
拖动期不建真实 Track、时间尺非落轨区）与 `test_drag_region_zoom_scroll_and_escape_clean_up`
（缩放/滚动后宽度与 `placementVisual.width * scaleX` 一致、Escape 双反馈清理）；
ghost 的 `themeToken`/`linked`/`trackKind` 均断言来自 app placement 投影，渲染项唯一
（`placement_ghost_count() == 1`）。离屏截图只用于布局目视检查，不作为桌面证据。

正式 Windows 物理鼠标、hover、提示延迟与换行、真实焦点、DPI 与窗口验收按
`test/人工smoke/2026-09-14-media-panel-grid.md` 标记为 `DEFERRED`。Asset 移除已按
[Media Requirements](../product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) §13.1 / `OPEN-015` 接入：
未引用 Asset 的正式入口、引用影响确认、已引用结构化拒绝与 Timeline 定位、单一 Project history 事务与
Undo/Redo，以及移除后的 Media selection / Source Monitor 清理由 `tests/app/test_media_remove_asset_product.py`、
`tests/editing/test_remove_media_asset_edit.py` 与 `tests/ui/test_qt_media_panel_removal_semantic.py` 覆盖。
本节不宣称完整 Media Product、搜索/bins/排序/批量清理/hover 播放/filmstrip/waveform/proxy、无障碍、性能或发布完成。

### 20.20 `IMPL-TIMELINE-MAIN-TRACK-MAGNETIC-UI-001`（自动回归通过，正式 GUI = `DEFERRED`）

主轨道与首版磁性剪辑的 Qt 呈现与手势接入 `TE-REQ-095`–`TE-REQ-112` / `OPEN-085`：

- 主视频轨轨头新增 `MAIN` 标识（`timelineTrackMainBadge-<visualKey>`，i18n source `MAIN`）与磁性开关按钮
  （`timelineTrackMagnetic-<visualKey>`，i18n source `Enable/Disable magnetic main track` 与两段 hover 说明）。
  按钮只在主轨显示，默认高亮，位于轨头左上区域，不与名称、`⋮` 菜单、Sync Lock / Lock 控件重叠。
- 轨头 `⋮` 菜单对 Video 轨提供 `Set as Main Track` / `Clear Main Track`（`TE-REQ-108`），分别经唯一
  `WorkspaceCommandRouter` 的 `EDIT_SET_MAIN_TRACK` 与 `SetMainVideoTrackCommandPayload` 提交；取消对无主轨为 no-op。
- 磁性开关是每标签 session-only 状态：`_TimelineQuickAdapter.set_magnetic_enabled()` → `magnetic_enabled_changed`
  → `WorkspaceCommandRouter.update_interaction(magnetic_enabled=...)`；不进入 Project/history/dirty/revision，
  切标签保留、关闭重开恢复默认开启。
- 主轨磁性开启时，Media Panel 拖入的 ghost 与提交共享同一 app 规则：适配器只调用 app 注入的
  `magnetic_boundary` 回调（`set_magnetic_snap`），落点吸附最近主轨边界且合法性跳过碰撞（内容将被推动）；
  释放后 `_resume_media_drop` 改派 `EDIT_INSERT`，由既有 `InsertClipsEdit` 原子插入并位移 `sync_locked=True` 轨。
- 主轨 body Move/换序与跨轨磁性 Move 在拖动期使用 app `magnetic_boundary` 吸附且允许进入被占用槽位（有效目标为主轨时）；移出主轨只压缩主轨下游及其 linked companion，目标轨和其它轨不因 `sync_locked` 位移。ghost 与 release candidate 都由同一 `plan_magnetic_move` final-state 计划求值（不再使用 press-time 单空隙 `magnetic_move_out_bounds` 钳制），精确时间重叠时结构化拒绝而不自动改投；释放经 app
  `plan_magnetic_move` 单事务提交；主轨 Delete 经 `plan_magnetic_delete`；主轨端部 Trim 路由到既有
  `RippleTrimClipEndEdit`/`RippleTrimClipStartEdit`。适配器不重算主轨边界或位移集合，也不把跨轨手势静默回退为普通精确 move。非主轨基础 body Move 按 `TE-REQ-056` free drag visual 连续跟随 pointer，仅 Timeline `0` 为拖动期硬边界。
- 非主轨之间、磁性关闭与普通多轨编辑保持既有行为；locked、linked、collision、stale、取消与跨标签仍原子拒绝且零副作用。
- 自动证据：`tests/ui/test_qt_main_track_magnetic_semantic.py`（真实轨头菜单/badge、磁性开关、真实 Delete、
  端部 Trim、body 换序、跨轨移入/移出、Media Panel 拖入）与 `tests/app/test_magnetic_main_track.py`；受影响 UI 回归通过。
- 正式 Windows 物理 console 验收见 [2026-09-15 主轨道与首版磁性剪辑](../../test/人工smoke/2026-09-15-main-track-magnetic.md)，
  当前标记 `DEFERRED`；不以 SSH/offscreen 结果替代。本节不宣称主音频轨、副轨磁性排列或 B-roll/字幕依附模型完成。
