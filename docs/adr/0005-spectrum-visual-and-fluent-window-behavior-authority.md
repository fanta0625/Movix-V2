# ADR-0005: Spectrum 2 Visual and Fluent Window Behavior Authority

## 状态

- 状态：**Accepted**
- 接受的设计审核：`REVIEW-DESIGN-DESKTOP-SPECTRUM2-FLUENT-ADAPTATION-001A = Accepted`
- 渐变 authority 重开审核：`REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I = Accepted`
- Desktop Gradient 与 AI Reserved Shell 接受审核：`REVIEW-DESIGN-DESKTOP-GRADIENT-AI-SHELL-007B-ACCEPT = Accepted`；正式接受 007B、007B1、007B2 的设计边界，不代表实现完成。
- 两个主操作渐变实现审核：`REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted`；只接受 007C gradient 子集，不代表完整 `AIE-SC-041` 或 Windows GUI 验收完成。
- 本 ADR 是长期 authority 规则，不代表 Desktop UI、Window Chrome 或任何 Product 场景已经实现或验收。

## 背景

Movix Desktop 需要统一 Qt Widgets 的可见 UI 方向，同时保留 Windows 窗口的拖动、缩放、系统菜单和 caption 行为。Spectrum 2 与 Fluent 的职责必须分开，否则会产生第二套 Theme、重复色值、普通组件双 owner 或把平台窗口生命周期错误地带入 Product/application 边界。

直接 Product/Contract 锚点为：

- `DESKTOP_EDITOR_REQUIREMENTS`：`NAV-003`、`CMD-004`、`VIS-001`–`VIS-004`。
- `COMMANDS_KEYBOARD_ACCESSIBILITY`：`CKA-REQ-040`、`CKA-REQ-075`、`CKA-REQ-079`–`CKA-REQ-083`、`CKA-SC-010`。
- `AI_EDITING_REQUIREMENTS`：`AIE-REQ-198`、`AIE-SC-041`，用于 007B/007CR 的 reserved shell、受限 gradient consumer 与未物化边界。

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
| Movix | 品牌差异、批准的 domain token，以及受限的品牌 / 真实 AI 身份来源语义 | 第二套通用组件主题、第二套 hex 真相、平台窗口行为、AI 产品语义 |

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
- 黑曜石 neutral surface 作为默认 Dark 层级；Movix 紫色/紫罗兰/品红只通过 approved alias/component token 表达 accent。`2026-10-01` 视觉返修后通用 accent 与受限五段 brand ramp 继续保持既有紫—品红系，仅降低大面积填充的饱和度并删除装饰性紫色渐变；authority、consumer 与固定矩阵不变，当前运行时 token 值见 Desktop UI Foundation §5.2。negative、notice、positive 必须同时有文字、图标、形状、位置或交互结果等非颜色表达。
- 受限的 Movix 品牌 / 真实 AI 身份来源语义及 007B 明确授权的两个真实操作 consumer 由第 3.1 节拥有；它不是 Fluent 视觉，不产生第二 Theme owner，也不能扩展为通用操作或状态语义。

### 3.1 受限 Movix 品牌 / 真实 AI 身份来源 / 授权真实操作语义

`REVIEW-DESIGN-DESKTOP-SPECTRUM-GRADIENT-REOPEN-006I = Accepted` 正式
`REOPEN` 本 ADR 的 Welcome-only gradient exception，并
`SUPERSEDE Welcome-only gradient exception WITH restricted Movix brand / real-AI identity semantic`。
`REVIEW-DESIGN-DESKTOP-GRADIENT-AI-SHELL-007B-ACCEPT = Accepted` 又正式接受
007B、007B1、007B2 的当前 consumer、reserved shell 与布局偏好边界；本 ADR
继续拥有长期视觉 authority，新建 ADR 会制造并列 authority，因此不新建 ADR。

该语义继续由唯一 `_QtSemanticThemeOwner` 通过既有 `tokens.json` 和 QSS
placeholder 投影。它不新增 runtime token、页面 stylesheet、局部 hex、公共 API、
Project 持久化或 AI command。当前生产 consumer 恰为 Welcome New/Open、Chrome
静态 16px mark、`CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与
`CommandId.EXPORT_START`；007CR 只接受后两者的受限 QSS 接线。

| 区域 | 允许范围 | 当前边界 |
| --- | --- | --- |
| Welcome New/Open | 现有五段品牌渐变与独立 focus cue | 当前生产 consumer；不改变 QAction、输入或业务状态。 |
| Shared Chrome brand slot | 静态、非交互的 Movix mark/wordmark；当前为 16px mark | 当前生产 consumer；不使用 glow、shine、渐变背景胶囊或临时 Logo。 |
| `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` | 真实主操作的受限五段渐变 | 当前生产 consumer；只使用既有 ramp 和固定 QSS 矩阵，不创建 generic primary selector。 |
| `CommandId.EXPORT_START` | 真实主操作的受限五段渐变 | 当前生产 consumer；只使用既有 ramp 和固定 QSS 矩阵，不创建 generic primary selector。 |
| Movix AI reserved shell | 已由 2026-11-17 的助手按需呈现取代 | `AIE-REQ-198` 拥有当前用户结果（入口、浮窗、侧边栏、收起、草稿与禁用发送）；reserved shell 与 `36px` rail 路线已删除。 |
| 未来真实 AI workflow | 在既有助手边界内接入真实执行 | 仍是 FRONTIER；完成真实 Product/owner/command/Contract/实现后才呈现执行状态，不恢复 reserved-only 路线。 |
| AI 对话式执行 | 不允许物化 | 不显示消息历史、在线点、typing/生成中状态、provider 状态、AI command、任务、shortcut 或 `QAction`；草稿与写作建议只写草稿。 |
| 通用控件 | 不允许 | 除 `CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START` 两个精确例外外，其他菜单、Save、Export控制、transport、play、slider、tab selected 及 generic primary action 不使用渐变。 |
| 专业状态区 | 不允许 | Monitor canvas、Timeline surface/grid、Clip、playhead、selection、linked cue、drag/trim、resource state 和 StatusBar 不使用该语义。 |

007C 接线已按以下固定 QSS 矩阵实现；矩阵只消费既有五段 brand ramp 与既有
semantic disabled/focus 投影，不新增 token、hex 或 generic selector：

| 状态 | 固定结果 |
| --- | --- |
| normal | 真实主操作使用既有五段 brand ramp；静态，无 glow/shine。 |
| hover | 仍使用同一五段 ramp，仅允许既有 hover 投影；不改变 hit geometry。 |
| pressed | 仍使用同一五段 ramp 的既有 pressed 投影；不引入第二渐变或动画。 |
| disabled | 使用既有 disabled semantic 表达并保留诚实 disabled reason；不把渐变伪装成可用。 |
| focus | 保持独立 `2px` focus ring；渐变不表达 focus，也不改变布局。 |
| reduced-motion | 保持相同静态结果，所有装饰 transition 为 `0 ms`；不 pulse、shine、hue rotation 或循环。 |

`REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted` 已复审上述
矩阵：normal 预留稳定 `2px transparent` border；hover、pressed 与 focus 保持同一
五段渐变并分别使用 `accent_hover`、`brand_blue_pressed` 与独立 `focus_ring`；disabled
及 disabled 组合态以更具体且靠后的精确 selector 覆盖为 `panel` / `text_disabled`，
不保留 gradient。selector 只命中两个既有 objectName，不扩散到普通按钮、其他 Export
控制或 selected 状态。

007B1 的 reserved shell 位于 Upper splitter 最右侧：WIDE 展开约 `280–320px`，
MEDIUM/COMPACT 保留 `36px` rail。shell 本体非交互，唯一允许的 UI 控制是 private
折叠控制；只显示静态身份和诚实不可用说明，不含 AI command、输入、发送、消息、任务、provider、网络或 Project
状态。它不是第二 AI panel，也不创建第二 `QAction`、`CommandId`、公共 API 或页面
stylesheet。

007B2 固定 layout preference 的原子规则：v2 是唯一 reader/writer，v1 不是
migration input；v1、未知版本、损坏值和非法 ratio 记录直接使用当前尺寸档默认值，
不迁移、不回写、不使用 fallback。007D 实施门必须删除或重写旧 v1 codec oracle，
只保留 v2 生产 reader/writer；本接受不宣称当前代码或测试已完成该 cutover。

该语义绝不表示 focus、pending、success、warning、error、offline、changed、missing、
stale、disabled 或 online。focus 始终使用独立 `2px` focus ring；错误和 resource
state 继续由各自 token 与文字、图标、图案、位置或可恢复动作表达，并在 owner projection
到达后 `0 ms` 可见。

| 状态 | 结果 |
| --- | --- |
| 正常 | 基础呈现静态且小面积，表达品牌、真实 AI 来源或 007B 明确授权的真实操作；不改变 Project、history、dirty 或 revision。 |
| 失败 | token/QSS 无效沿用既有 Theme startup/sink failure，恢复 snapshot 并 fail-closed；没有页面 fallback。 |
| 取消 | 装饰过渡立即停止，不写偏好、不恢复迟到 callback，也没有 commit。 |
| 降级 | reduced motion 下相关装饰过渡为 `0 ms`；未来 High Contrast 只能由同一 owner 压平为系统 solid role，当前尚未实现。 |
| 隐私 | 不读取、持久化、记录或上传 AI intent、Project、路径、媒体或用户状态。 |

007B 的布局/视觉设计矩阵不增加外部 I/O、Project/history/dirty/revision 或新的
持久 schema：正常只投影既有 UI；失败沿用既有 Theme startup/sink 的 fail-closed
边界，偏好非法记录直接使用本档默认；取消不提交偏好或业务 mutation；降级只在
reduced motion 下归零装饰过渡并保留 `36px` rail；隐私不读取、记录或上传 AI、
Project、路径、媒体、provider 或网络状态。

禁止 pulse、shine、hue rotation、循环动画或用渐变遮盖关键状态。现有 Welcome
hover/pressed 视觉保持当前事实；其后续 reduced-motion 接线必须服从本节，不能被解释为
新动画或第二视觉 owner。

### 4. Theme 边界

默认主题是黑曜石 Dark，且只有一个 Movix Theme owner。未来 Light 只能作为同一 owner 的批准投影；High Contrast 跟随系统 palette/roles，不建立硬编码的第三主题或第二 High Contrast owner。当前不提供用户主题选择或主题持久化。

上述 Light、High Contrast、typed token schema、完整状态矩阵和 Spectrum 组件迁移均为未来工作，不得写成已实现，也不得进入当前运行时 manifest。

## 后果与实施边界

007B 的设计登记只改变文档 authority；007CR 仅修改既有 QSS 与契约测试，不修改 Python、`tokens.json`、依赖、schema、公共 API、Workspace、Router 或 Core。当前 Window Chrome 的 MOVE/RESIZE 仍是视觉冻结，只实现后续窗口行为；Fluent 不拥有 close lifecycle，close exactly-once 仍由现有 Product/application/Qt composition 边界表达。

`007C` 已由 007CR 接受；唯一下一实施门是 `007D`（reserved shell 与 v2 layout
preference codec）。`007E` Windows GUI 验证继续 `DEFERRED`，且不得以 007CR 自动
测试替代视觉证据。真实 AI workflow 的原位替换仍是独立 `FRONTIER`，不因 reserved
shell 的设计接受而获得实现授权。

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
