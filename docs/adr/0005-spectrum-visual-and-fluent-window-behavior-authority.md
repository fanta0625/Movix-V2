# ADR-0005: Spectrum 2 Visual and Fluent Window Behavior Authority

## 状态

- 状态：**Accepted**
- 接受的设计审核：`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`
- 本 ADR 是长期 authority 规则，不代表 Desktop UI、Window Chrome 或任何 Product 场景已经实现或验收。

## 背景

Movix Desktop 需要统一 Qt Widgets 的可见 UI 方向，同时保留 Windows 窗口的拖动、缩放、系统菜单和 caption 行为。Spectrum 2 与 Fluent 的职责必须分开，否则会产生第二套 Theme、重复色值、普通组件双 owner 或把平台窗口生命周期错误地带入 Product/application 边界。

直接 Product/Contract 锚点为：

- `DESKTOP_EDITOR_REQUIREMENTS`：`NAV-003`、`CMD-004`、`VIS-001`–`VIS-004`。
- `COMMANDS_KEYBOARD_ACCESSIBILITY`：`CKA-REQ-040`、`CKA-REQ-075`、`CKA-REQ-079`–`CKA-REQ-083`、`CKA-SC-010`。

Spectrum 2 / Fluent 的选择是长期视觉架构决定，没有独立 PRD 编号；业务语义仍由 Product/Contract 拥有。

## 决策

### 1. Authority 矩阵

| Owner | 拥有 | 不拥有 |
| --- | --- | --- |
| Spectrum 2 | 唯一可见 UI 方向、普通组件的 surface/text/state/focus 外观、desktop/cursor scale 的可见组件基线 | Windows drag/resize/system menu/caption 行为、Movix 业务语义、未发布方向值的运行时真相 |
| 已发布 Spectrum 规范 | 可被核对的 published global/alias/component 语义与稳定参考 | 未发布 Spectrum 2 direction-only/reference-only 内容、Movix 私有品牌 token |
| Fluent/Windows | Window Chrome 的 drag、resize、system menu、caption 与系统窗口行为边界 | 普通组件视觉、色值、Theme、Product command、Workspace/application close lifecycle |
| Qt Widgets adapter | `QWindow`、`QPalette`、QSS、Widgets 与平台能力的实际投影和连接 | Core/Workspace/Product 真相、第二 Theme owner、Adobe/WinUI/Fluent runtime |
| Product/Contract | command、导航、可访问性、业务语义、生命周期和验收场景 | 视觉 token 的实现细节、Windows 原生窗口行为 |
| Movix | 品牌差异和批准的 domain token；Welcome 蓝紫粉渐变这一 welcome-action component exception | 第二套通用组件主题、第二套 hex 真相、平台窗口行为 |

以上 owner 不可重叠。Window Chrome 由 Fluent/Windows 拥有行为、由 Spectrum 2/Movix 拥有 surface/text/state 外观；二者不得共同拥有同一属性。

### 2. Token 与成熟度

运行时 token 的类型方向固定为：

```text
global -> alias -> component
```

未来 token schema 必须从 Spectrum global token 经过 Movix alias 再到 component token。当前运行时只允许已发布 Spectrum 规范值和 Movix approved 值进入 token manifest；`tokens.json` 是当前运行时唯一 token 输入，QSS/Python projection 不能自行补充 hex。

已发布 Spectrum 规范与 Movix approved token 属于可进入运行时的成熟度；Spectrum 2 direction-only/reference-only 值、未批准的组件例子和仅用于方向讨论的数值只留在文档或 ADR。typed token schema 本身是后续实现批次，不是当前已实现的 runtime manifest。

本决策不复制 Adobe Clean 字体、Adobe 图标或其他资源，不引入 Spectrum Web Components、React Spectrum、WinUI、Fluent runtime 或第三方 Qt theme。Figma 不是运行时或验收真相。

### 3. Scale、surface 与状态

- 默认密度是 desktop/cursor scale；不采用 mobile/touch 默认密度。
- Window Chrome resize hit zone 固定为 `6–8 logical px`，后续实现和 Windows 验证不得自行改成另一套 hit zone。
- keyboard focus indicator 是独立的 `2px` 外圈/overlay；它不改变布局，不把普通按钮边框变成 focus indicator。
- 普通 Button/ToolButton 的 default、hover、pressed 保持无边框；focus、selected、disabled、dragged 等状态分别由状态 token 和非颜色表达补足。
- 黑曜石 neutral surface 作为默认 Dark 层级；Movix 蓝、紫、粉只通过 approved alias/component token 表达 accent。negative、notice、positive 必须同时有文字、图标、形状、位置或交互结果等非颜色表达。
- Welcome 蓝紫粉渐变是 Movix welcome-action component exception，不是 Fluent 视觉，也不产生第二 Theme owner。

### 4. Theme 边界

默认主题是黑曜石 Dark，且只有一个 Movix Theme owner。未来 Light 只能作为同一 owner 的批准投影；High Contrast 跟随系统 palette/roles，不建立硬编码的第三主题或第二 High Contrast owner。当前不提供用户主题选择或主题持久化。

上述 Light、High Contrast、typed token schema、完整状态矩阵和 Spectrum 组件迁移均为未来工作，不得写成已实现，也不得进入当前运行时 manifest。

## 后果与实施边界

本 ADR 只改变文档 authority，不修改 Python、QSS、`tokens.json`、测试、依赖、schema、公共 API、Workspace、Router 或 Core。当前 Window Chrome 的 MOVE/RESIZE 仍是视觉冻结，只实现后续窗口行为；Fluent 不拥有 close lifecycle，close exactly-once 仍由现有 Product/application/Qt composition 边界表达。

后续顺序固定为：

```text
MOVE/RESIZE
-> Chrome 自动/Windows 验证
-> Spectrum token schema
-> 基础组件
-> 表单反馈
-> Movix 专业组件/Welcome
-> Chrome 视觉集成
-> 主题矩阵验证
```

每一批必须继续保持单一 Theme owner、Product/Contract 业务 owner 和 Qt adapter 边界；需要第二 owner、运行时 Adobe/WinUI/Fluent 依赖、公共 API 或业务语义变化时，必须停止并重新提交战略审核。

## 未决与非决策

以下内容不因本 ADR Accepted 而完成：

- Light、High Contrast、用户主题选择或持久化；
- typed token manifest/schema 及其 Python/QSS 实现；
- Button、Menu、Tab、Input、Dialog、ScrollArea、Toolbar、Feedback 或 Movix 专业组件迁移；
- Window Chrome 的 MOVE/RESIZE 实现、自动化测试、Windows/DPI/系统 palette 人工验证；
- Desktop UI、Window Chrome、Welcome/Recent 或 Product 场景完成声明。

## 参考

- [`MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md`](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)
- [`MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md`](../architecture/MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md)
- [`MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md`](../architecture/MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md)
- [Adobe Spectrum design tokens](https://spectrum.adobe.com/page/design-tokens/)
- [Adobe Spectrum platform scale](https://spectrum.adobe.com/page/platform-scale/)
- [Microsoft Windows title bar](https://learn.microsoft.com/en-us/windows/apps/develop/title-bar)
