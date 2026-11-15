# Movix v2 第一代桌面编辑器总需求矩阵 v0.1

## 1. 文档状态与职责

- 状态：R0 产品需求基线；已于 2026-07-23 通过战略审核。
- R1a 状态：Workspace / Project 详细产品需求基线已于 2026-07-24 通过战略审核；11 项稳定决定已锁定，本文 R0 Requirement 编号、优先级和行级决策状态未被改写。
- R1b 状态：[`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)于2026-07-24形成历史审核基线；`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`已由`OPEN-051-R`/`OPEN-053-R`唯一supersede旧`OPEN-051`/`OPEN-053`。其余Media决定、R0 Requirement ID、优先级和122条总数不变；设计接受与001A格式实施均不代表Product场景完成。
- R1c 状态：[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) 已于 2026-07-24 通过战略审核，成为 Timeline / Editing 与第一代 Sequence 详细产品需求基线，九项 Timeline 产品决定保持锁定；审核不授权 Architecture、ADR、Contract、Project JSON schema、Workspace composition 或代码实现。
- R1d 状态：[`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) 已成为Preview / Source & Program Monitoring详细产品需求基线，并于2026-07-24通过战略审核，八项产品决定保持锁定；`OPEN-057`–`OPEN-060`保持稳定登记。审核通过只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON schema、Workspace composition、E2b2d2c3f1或实现。
- R1e 状态：R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定；详见[`AI_EDITING_REQUIREMENTS_V0_1.md`](AI_EDITING_REQUIREMENTS_V0_1.md)。`OPEN-001`–`OPEN-004`、`OPEN-016`、`OPEN-042`及`OPEN-061`–`OPEN-067`保持锁定。当前Requirement行级统计为`116 / 0 / 6`。审核通过只建立Product / Requirements基线，不授权AI Architecture、ADR、Contract、Project JSON/Simple Plan schema、模型/provider、网络、账号、Workspace composition、E2b2d2c3f1或代码实现。
- R1f 状态：[`AUDIO_MIXING_REQUIREMENTS_V0_1.md`](AUDIO_MIXING_REQUIREMENTS_V0_1.md) 已成为详细产品需求基线；R1f Audio / Mixing 详细产品需求基线已于 2026-07-25 通过战略审核，`OPEN-036`、`OPEN-068` 与 `OPEN-069` 三项 Audio 产品决定保持锁定。审核只建立Product / Requirements基线，不授权Audio Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、DSP、mixer graph、automation/effect owner、time-stretch库、composition或代码实现。
- R1g 状态：[`COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md`](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) 已建立 Color Management / Grading 详细产品需求；R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。`OPEN-037` 已按第一代 SDR / BT.709、missing确认、conflict阻塞、统一program color intent、Program/Export一致、首次P1单个Video Clip手动静态基础校色与Program-only三种scopes、P2 LUT/HDR/高级调色完整收敛；不可信颜色只允许Source持续警告下受限查看，可靠Program/Export均阻塞。R0 Requirement、优先级和行级状态不变。本状态不授权Color Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、色彩库/GPU、composition或实现。
- R1h 状态：[`EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md`](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) 已成为详细产品需求基线；R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。`OPEN-032`–`OPEN-034`已按首次P1三种内置视频转场及严格handles、每Clip唯一Transform与Clip Opacity、只含crop/blur/sharpen的有序effect stack、固定处理顺序、Track层级合成与四种blend mode、blur/sharpen单一静态几何mask、四类Clip-local关键帧参数、五种固定插值、Inspector/Timeline基础编辑及结构编辑/错误行为收敛；move/trim破坏transition的原子恢复路径、动画Reset范围、Effect/Mask reset与delete边界和split逐帧结果不变已明确。R0 Requirement、优先级和行级状态不变。审核通过只建立Product / Requirements基线，不授权Effects Architecture或ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、渲染库/GPU/effect engine、缓存或预渲染系统、composition、插件接口或SDK、代码实现或其他专业领域任务。
- R1i 状态：[`TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md`](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) 已成为详细产品需求基线；R1i Titles / Graphics / Captions 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-035 保持锁定。`OPEN-035`已按普通Title、一种双行Lower Third、基础静态Graphic、自身固定Fade、独立Title/Graphics Track、多语言Caption Track、SRT导入候选、统一Track样式、Burn-in/SRT sidecar、字体fallback与AI候选边界完整收敛。当前稳定决定为84项、已锁定83项、待决1项；R0 Requirement、优先级和行级状态不变。本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、缓存、Delivery封装、composition或实现。
- R1j 状态：[`EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)详细产品需求基线已于2026-07-25通过战略审核，`OPEN-010`、`OPEN-040`与`OPEN-070`–`OPEN-074`保持锁定。R0 Requirement、优先级和行级状态不变；本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、Delivery实现、代码、测试或公共API。
- R1k 状态：[`PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md`](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)已于2026-07-26通过战略审核，成为Performance / Proxy / Cache详细产品需求基线；006A已重开`OPEN-012`，仅保留M档公开基线、A基础专业规模软建议和设备无关观察语义，旧R档/数值响应/campaign门均已撤销；`OPEN-075`–`OPEN-079`保持锁定。R0 Requirement、优先级和行级状态不变；审核不授权Architecture、ADR、Contract、Project JSON/Core、benchmark、Workspace composition、E2b2d2c3f1、代码、测试或公共API。
- `REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted`：接受 `RDI-REQ-067`–`079`、`RDI-SC-031`–`042`、`DESIGN-RDI-DEBUG-EXISTING-TERMINAL-ONLY-REOPEN-001A3` 与 `REPAIR-DESIGN-RDI-DEBUG-CROSS-PLATFORM-TARGET-001A5`。`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式接受 A7 的运行中终端失效强退策略，A6 其余 Accepted 决定保持不变。这是设计登记，不是 Debug 实现或可运行声明；当前 Windows 具体终端边界已锁定，Linux 具体实现与验收仍 `DEFERRED`，Debug 运行期间确认启动终端不能继续输出时立即强制结束整个 Debug 进程；普通日志降级仍不影响 Project、Save、Recovery、Preview 或 Export。
- Commands / Keyboard / Accessibility状态：[`COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)已于2026-07-26通过战略审核，成为详细产品需求基线；普通命令、现有快捷键、文本/IME安全与当前标签隔离继续适用。`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted` 已于2026-08-24将`CMD-004`、`VIS-004`及`OPEN-011`、`OPEN-080`–`OPEN-083`中的无障碍专属实现和验收范围标记为`DEFERRED`，在再次明确授权前不再作为当前门。审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、正式OS支持矩阵、无障碍认证、Workspace composition、E2b2d2c3f1、Qt/UI、代码、测试、公共API或benchmark。
- Recovery / Diagnostics状态：[`RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md`](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md)已于2026-07-26通过战略审核，成为详细产品需求基线；`OPEN-013`复合锁定`C-B / R-B / L-B`，`OPEN-014`复合锁定`S-B / P-B`，新增`OPEN-084`并锁定方案A。R0 Requirement、优先级和行级状态不变；审核不授权Architecture、ADR、Contract、Project JSON/Core、Recovery格式、日志框架/schema/目录、Workspace composition、E2b2d2c3f1、Qt/UI、代码、测试、benchmark、诊断包、网络发送、遥测或自动崩溃上传。
- 第一代P0/P1详细产品需求状态：R1a～R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics均已形成通过战略审核的详细产品需求基线，产品需求写作阶段已经收口；需求完成不等于真实产品能力已经实现。
- Interchange / Extensibility状态：[`INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md`](INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md)已建立未来P2详细产品需求可评审稿，等待战略审核，不是正式基线。`IEX-REQ-*`、`IEX-SC-*`与12项`IEX-DEC-CAND-*`都只是评审材料，候选均未选择；`OPEN-041`继续是唯一待决稳定决定，正式进入P2规划前不再推进。
- 无障碍范围接受登记（2026-08-24）：`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`。本登记正式`REOPEN`上述条款的当前交付效力，并`SUPERSEDE`其无障碍专属实现和验收门为`DEFERRED`：`CMD-004`、`VIS-004`、`OPEN-011`、`OPEN-080`–`OPEN-083`以及详细 Commands 文档中要求keyboard-only替代、辅助技术、非颜色合规、High Contrast、字体/DPI无障碍投影或NVDA/Narrator验收的部分，在用户再次明确要求前均不是当前完成门。这不删除既有`CommandId`、菜单、普通快捷键、文本/IME安全、当前标签隔离或鼠标路径，也不授权故意破坏现有Qt属性。唯一重开条件是用户在UI范围固定后再次明确要求无障碍需求；代码、测试、平台变化或时间均不自动重开。
- 桌面 Settings 与 pointer hard-stop 设计接受登记（2026-08-25）：`REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`。本登记正式接受 Settings / Secondary Tool Dock 在当前支持的桌面窗口范围内常驻，以及所有有明确合法范围的 pointer 直接操作在拖动期间持续钳制到最近合法边界；它不新增 R0 Requirement、OPEN ID、Project/schema、公共 API 或实现完成声明。详细边界与实现差距由 Desktop UI Foundation 和 Timeline / Editing 需求文档同步拥有。
- 目标：为第一代桌面产品建立长期总需求入口，统一记录用户、端到端任务、产品优先级、决策状态和用户可观察验收。
- 非目标：不设计类、Protocol、DTO、命令 payload、QAction、timer、pump、composition 对象图或算法；不修改 Preview、Timeline、Media、app、core、export 的技术 Contract；不调整 v0.12 实施拆分；不授权任何代码实施。
- 适用用户：专业剪辑师、专业内容创作者，以及需要精确时间、可靠媒体管理、可控节目结构和专业交付能力的用户；AI 可以降低操作成本，但不限制专业手动控制深度。
- 产品边界：desktop-first、not desktop-only；Movix 是 AI-first 专业非线性视频编辑器。AI 与手动编辑都是第一等编辑方式，并共同作用于可审计、可保存、可继续编辑的 Core Project。

本文与其他长期真实来源按并行职责协作，不构成由 Product 单向覆盖 Architecture、ADR 或 Contract 的层级：

```text
Product / Requirements   决定用户需要什么
Architecture / ADR       约束长期边界、所有权和依赖方向
Contract / tests         固定公开行为、数据格式和不变量
Plan                     安排实施顺序
Code / tests             反映当前实际行为
```

本矩阵决定“用户需要什么以及如何从产品表面验收”，不决定内部如何实现。Product / Requirements 与 Architecture / ADR 发生冲突时必须显式评审应保留的意图，任何一方都不得静默覆盖另一方。当前代码存在不自动提升需求优先级，当前代码缺失也不自动降低需求优先级；当前实际行为以代码与真实测试为准，当前阶段和下一步以 `docs/PROJECT_CONTEXT.md` 为准，实施安排以当前 Plan 为准，产品需求以 Product / Requirements 为准。

## 2. 目标、边界与关键不变量

### 2.1 第一代目标

第一代桌面产品应让目标用户能够：

1. 从 Welcome 创建或打开本地工程，并在同一窗口的独立标签间切换；
2. 导入、组织、检查并可靠重连真实本地媒体；
3. 从 AI 首稿或手动 Timeline 任一路径开始，并在两种编辑方式之间反复切换；
4. 使用多轨、精确时间与第一代专业编辑工具建立可交付节目；
5. 使用 source/program monitoring、精确帧导航和完整 Preview 检查结果；
6. 对基础音频、色彩、节目格式和输出结果进行足以支撑第一代专业闭环的控制；
7. 安全保存、关闭、切换并重新打开工程，获得可重复且可解释的导出结果。

### 2.2 非目标

- 第一代不要求一次交付完整专业 NLE 的全部深度；长期已纳入能力可以按 P1/P2 逐步增强，但不得因当前未实现而永久排除。
- AI-first 不等于 AI-only，专业 NLE 也不等于只能使用传统手动流程；任何一条演示路径都不能替代另一条路径的验收。
- 不允许 AI 绕过工程语义直接生成一份不可审计的黑盒最终视频，也不允许 UI、播放器或缓存成为第二份工程真相。
- 当前不实施移动端、Web、服务端工程、账号、云工程、多端同步或协作编辑；这些范围的长期归属与交付层级由矩阵分别记录。
- 当前不承担 installer、签名、自动更新、正式 codec/runtime 分发或发行法律审批。
- 本文不新增专业领域Requirement、不安排实施顺序、不选择Interchange / Extensibility候选，也不恢复暂停中的Product Composition / Preview Runtime Lifecycle草案。

### 2.3 不得破坏的不变量

- 每个工程标签内的 AI、手动编辑、保存、预览和导出观察并修改该标签同一 Core Project；AI、UI、ViewModel、QGraphicsItem、播放器状态、缓存和导出任务都不是工程真相。
- Core Project 仍是每个标签的工程真相；标签集合不是 Core Project，也不进入 Project JSON。
- 每个标签必须拥有独立 session identity；Project、path、dirty、history、selection、playhead、Canvas、Preview、Export、AI 请求/候选、错误和异步结果不得跨标签混合。
- 恰好一个选中标签是当前前台交互上下文；只有它接收全局编辑、播放、菜单、工具栏和快捷键命令。
- 旧标签的 frame、error、thumbnail、进度或其他异步结果不得投影到当前标签。
- 多标签不自动授权跨工程拖放、复制 Timeline、共享 history 或共享 Asset identity；未经后续决定不得出现对应入口。
- 多标签不等于同时播放多个 Preview；切换标签时旧 Preview 立即停止声音、暂停并保留最近稳定位置，切回后可以继续。
- 用户可以从 AI 或手动任一路径开始，并可对已经手动修改过的工程再次发起 AI 修改；两种方式必须可双向、反复、可审计地交替。
- AI 结果必须能被用户审阅、接受、拒绝或按已授权范围局部接受，不能静默覆盖手动工作，也不能只返回不可审计的最终视频。
- 用户取消或操作失败时，不得留下半工程、错误 dirty、被误报成功的保存或部分输出。
- 打开、切换、快速操作或异步完成后，旧会话结果不得投影到新会话。
- 精确 Time、FrameRate、物理流绑定、关联 A/V、编辑原子性和 stale 隔离沿用已有长期契约；产品验收不以 Python 类型或内部对象为条件。
- `movix.core` 继续不依赖 app、ui 或 export；专业能力扩展必须先形成相应产品、Architecture 与 Contract 边界，不能由 UI 或 AI 私建语义。
- Preview、Export 活动和其他长任务期间，窗口必须保持响应，且用户能理解当前状态及可用操作。

### 2.4 `006N` authority 映射

| 既有 Product authority | `006N` 当前状态 | 当前仍保留 |
| --- | --- | --- |
| `CMD-004` | 完整keyboard-only主链、专门焦点导航与键盘等价验收为`DEFERRED` | 普通`CommandId`、现有快捷键、文本/IME安全、当前标签隔离和鼠标路径 |
| `VIS-004` | 整项无障碍实现和验收为`DEFERRED` | 已有Qt属性不故意破坏；不据此宣称无障碍完成 |
| `OPEN-011` | 关键控件辅助技术语义、真实读屏与无鼠标主链为`DEFERRED` | `REL-002`继续拥有正式OS支持矩阵 |
| `OPEN-080` | 新快捷键定制、为无障碍新增映射及对应冲突矩阵为`DEFERRED` | 已交付普通快捷键保持原identity和行为 |
| `OPEN-081`、`OPEN-082` | 固定Panel聚焦命令与Timeline键盘等价为`DEFERRED` | pointer选择、命中与既有editing原子性不变 |
| `OPEN-083` | 非颜色合规、meter/scope辅助摘要与视觉替代验收为`DEFERRED` | 普通可见状态可继续存在，但不作为无障碍完成证据 |

`006N`不创建新的运行时状态、owner、公共API、Project/schema/history/revision或持久化边界；详细要求和场景的精确子范围由[Commands / Keyboard / Accessibility基线 §2.2](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)拥有。

### 2.5 `REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`

`REVIEW-DESIGN-DESKTOP-SETTINGS-NO-AUTO-COLLAPSE-007F = Accepted`（2026-08-25）正式接受以下
Product可观察结果；直接锚点为`WS-001`、`VIS-003`和`SET-001`：

| Product锚点 | Accepted用户结果 |
| --- | --- |
| `WS-001` | 当前支持的桌面窗口宽度 `>=1024` logical px 中，Secondary Tool Dock 默认可见并继续承载 Settings/Inspector 与 Export；布局变化不改变 Project、dirty、history 或任务真相。 |
| `VIS-003` | `1920`、`1280` 与当前最小桌面窗口均保持 Settings 所在 Dock 可见；Program minimum `480`、Dock minimum `360` 与 Media minimum `196` 可以同时容纳。助手侧边栏按需呈现，只在空间允许时嵌入，否则以浮窗呈现（2026-11-17 取代原 AI reserved shell rail 规则）。 |
| `SET-001` | 只有用户明确把 Dock 拖到折叠边界或使用既有 private 折叠控制，才形成 manual collapse 并按既有 application-private 偏好边界处理；窗口 resize、尺寸档变化和 Export 不写成手动折叠。 |

本登记明确 `SUPERSEDE Secondary Tool Dock automatic collapse at 1280/1024 WITH visible-by-default
Secondary Tool Dock at every currently supported desktop width >= 1024 logical px; manual collapse only`。
Export 继续与 Program Settings 共享同一 Dock，不创建第二 Dock 或 owner；助手侧边栏不属于
Settings 常驻预算，空间不足时以浮窗呈现（2026-11-17 取代原 `36px` rail 规则）。手机或小于当前
最小桌面窗口的布局策略为`DEFERRED`。本登记只接受 Product 结果，不把 007D、007E 或完整 Workspace Redesign 写成完成。

`REPAIR-IMPL-DESKTOP-AI-SPLITTER-ADJACENT-BOUNDARY-007G2 = VERIFIED`（2026-08-26）只修复
AI splitter 在相邻 Dock 边界上的当前 pointer 结果：有空间时保持 Program 几何不变、只移动相邻
Dock 边界；`1024 x 680` 无可用展开空间时保持 press 几何；manual-collapsed Dock 保持为零。
007G 与 007G1 继续为`VERIFIED`，不改写为`Accepted`。正式`movix`入口人工复验已通过；该修复
不改变`WS-001`、`VIS-003`、`SET-001`的长期Product结果，也不新增Project、history、revision、
dirty或偏好写入。

### 2.6 `DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C = Accepted`

本登记只收口主界面 PNG/HTML 参考稿到当前真实 Qt Workspace 的可观察视觉映射，状态为
`Accepted`；正式接受登记为`REVIEW-DESIGN-DESKTOP-WORKSPACE-REFERENCE-VISUALS-008C1 = Accepted`。
`REPAIR-DESIGN-DESKTOP-WORKSPACE-VISUAL-FREEDOM-008C2 = Accepted`（2026-08-27）根据整屏视觉
仍明显未达到参考方向的新证据，重开008C的实施自由度，但不重开其Product结果、能力边界或诚实性要求。
它不是实现完成、正式 GUI 完成或新的 Product 能力。直接锚点为`NAV-003`、`WS-001`、`VIS-002`与`VIS-003`，不新增或改写 R0
Requirement、OPEN 决定、Product 场景或验收数量。

| Product锚点 | 008C保持的现有用户结果 | 参考视觉映射边界 |
| --- | --- | --- |
| `NAV-003` | 主窗口清楚呈现 Project tabs、Program monitoring 与 Timeline 的工作区关系。 | 以全部当前真实区域的整屏构图为验收对象，可以重组其视觉比例、层级、排版和表现组件；参考稿左侧 Media/Effects/Transitions 区域及 Source Monitor 不在本批物化。 |
| `WS-001` | Workspace 按任务组织，Settings/Export 继续由同一 Secondary Tool Dock 承载。 | 可以跨真实 Workspace 区域统一 surface hierarchy、标题、密度、间距、图标、分隔和视觉反馈；不创建第二 Dock、第二 layout owner 或新的工作流。 |
| `VIS-002` | Light/Dark 下文字、控件、选择、离线与警告状态可读。 | 参考稿颜色映射到唯一 Theme owner；允许在该 owner 内增加或调整 private semantic tokens，但不复制 HTML 原始色值、不使用逐控件 raw color或建立第二套主题。助手入口、浮窗与侧边栏继续使用诚实不可用状态（发送禁用并说明 AI 尚未接入）。 |
| `VIS-003` | 当前支持的最小桌面窗口及更大窗口保持主路径可用，次要内容可滚动。 | Program、Dock、Media、Timeline 与 splitter 的Accepted minimum仍是硬边界；助手侧边栏只在空间允许时嵌入；边界以上的比例、留白和视觉构图可以调整。当前累计正式GUI范围已由`008G3 = VERIFIED`覆盖。 |

`[Movix][菜单]` Compact Menu 继续是当前菜单入口；本登记不恢复`QMenuBar`或 Main global
toolbar。HTML 中的 AI 聊天、消息、输入、在线状态、快捷操作、未实现工具按钮和静态媒体内容
均为参考稿内容，不物化为控件或占位。008B 的单卡、grip、hit lane 与 placeholder 视觉已
单独登记为`VERIFIED`；其用户可见构图、几何和交互状态保持，但允许在不改变这些结果的前提下调整
private presentation code、语义颜色、排版和与整屏的视觉融合。后续实施边界由
[Desktop UI Foundation 第 20.12 节](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)
拥有。`008B`继续为`VERIFIED`；`008D`实现与Windows验证现为`VERIFIED`，不写成`Accepted`或完整
Desktop UI/Product完成。`008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`均为`VERIFIED`：
008E生产实现与自动门已完成，当前固定Dark正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、
测试重复次数或Light证据。008E2收口Export标题的icon-only返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，
返回Program Settings不取消active Export；Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。
008D/008E的局部自动和人工证据只证明其登记行为与回归，不证明整屏视觉已经收敛。

008C2正式`SUPERSEDE region-isolated visual completion / existing-token-only projection / blanket
prohibition on presentation-layer edits WITH full-frame composition-first convergence / private semantic-token
evolution under the sole Theme owner / presentation changes across existing real Workspace surfaces while Product,
owner, minimum-size and interaction invariants remain fixed`。整屏前后图和整体设计复审是视觉收敛证据；
selector、局部像素断言或测试通过不能单独证明UI设计完成。不存在真实能力的参考区域仍须省略，但剩余
真实区域必须重新构图，不得机械保留空洞或以“当前组件结构”阻止合理的视觉设计。

`008F`、`008FR1`、`008FR2`与`008G`均为`VERIFIED`；原008F整屏视觉收敛与008G累计自动门已完成，当前没有新的Desktop UI实现门。
`VERIFY-DESKTOP-WORKSPACE-CUMULATIVE-WINDOWS-GUI-008G3 = VERIFIED`已由用户确认发布的正式`movix`累计清单全部通过，
关闭`007E`、`008B`及`008D–008F`的当前实现GUI范围；本登记不补造截图、重复次数、实际DPI或逐尺寸日志。本节
不授权代码、测试、API、schema、Project 或提交。

### 2.7 `CLOSEOUT-DESKTOP-WORKSPACE-CHROME-VISUALS-008D2 = VERIFIED`

本节只登记008D的当前实现与人工验证事实，不改变Product要求，也不把008D写成`Accepted`或完整
Desktop UI完成。直接Product锚点为`NAV-003`、`WS-001`、`VIS-002`、`VIS-003`与`SET-001`。

008D实际实现与针对性测试的四文件闭集为：

- `src/movix/ui/qt/product_shell.py`
- `src/movix/ui/qt/resources/theme/movix.qss`
- `tests/ui/test_qt_semantic_theme.py`
- `tests/ui/test_qt_window_chrome.py`

Chrome/theme聚焦门为`63 passed、0 skipped`；当前Workspace门为`170 passed、22条既有warning、
0 skipped`，Qt Application Entry门为`25 passed`，`compileall`与`git diff --check`均通过。正式
正式`movix`入口下，`1200 x 820`与`1024 x 680`均验证当前固定Dark runtime，每种尺寸重复两次且均
`PASS`。本轮未登记截图文件，不提供截图路径。`VIS-001`与`VIS-002`的长期Light/Dark Product要求
保持不变；Light实现、主题选择、持久化及验证仍属于未来同一Theme owner范围，不属于008D或008E当前
完成证据。

该登记只关闭008D实现和Windows验证状态；`008D`不等同Product场景、完整Workspace或完整Desktop UI
完成。真实AI workflow、Media/Source能力与完整Product边界仍未完成；`007E`、`008B`及`008D–008F`
累计Windows GUI范围现由`008G3 = VERIFIED`关闭。`008E`、`008E1`与`REPAIR-IMPL-DESKTOP-EXPORT-DOCK-RETURN-008E2`
均为`VERIFIED`；当前固定Dark正式`movix`人工复验已由用户确认通过，本登记不新增截图路径、测试重复次数
或Light证据。008E2收口Export标题的icon-only返回控件复用既有`EXPORT_OPEN_PANEL` QAction/Router，返回
Program Settings不取消active Export；Export期间AI处于临时rail且AI toggle为disabled，返回后恢复现有可操作规则。
008C2之后，008D/008E证据只作为局部检查点；`008F`、`008FR1`、`008FR2`与`008G`均为
`VERIFIED`，整屏复审与累计自动门已完成；当前没有新的Desktop UI实现门。当前集成仍未完成，不得合并或发布。

## 3. 分类与状态词汇

### 3.1 产品优先级

| 值 | 含义 |
| --- | --- |
| P0 | 第一代 AI-first 专业 NLE 成立不可缺少；缺失时不能声称目标产品成立 |
| P1 | 第一代闭环之后优先补强的专业能力，已经纳入产品方向 |
| P2 | 较长期交付层级；是否已确定属于产品由决策状态另行表达 |
| OUT | 明确不属于 Movix 产品方向；不能仅因困难、当前未实现或第一代延期而使用 |

### 3.2 决策状态

| 值 | 含义 |
| --- | --- |
| LOCKED | 已确定属于或不属于产品范围；具体深度和参数仍可另列 OPEN 决策 |
| OPEN | Requirement 行级产品能力、参数、第一代深度或交付边界仍需用户决定；此状态独立于第 8 节 `OPEN-###` 决策 ID 的已锁定/待决登记，现有技术或计划不能代替决定 |
| DEFERRED | 已明确延期，但保留长期入口 |
| OUT | 产品边界明确排除 |

行级决策状态只表示该能力是否纳入产品范围，不表示所有交互参数已经确定。已经纳入范围的能力应标为 `LOCKED`；它的入口形态、采样密度、缩放范围等详细参数仍可保留在第 8 节 OPEN 决策清单中。逐条实现状态和版本排期不由本产品文档维护。

## 4. 总需求矩阵

### 4.1 启动、工作区与工程生命周期

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NAV-001 | 首次启动或关闭全部工程后继续使用 | 没有工程标签时显示 Welcome 并提供 New/Open；关闭最后一个标签后回到 Welcome，不创建 demo | P0 | LOCKED | 从桌面入口和关闭最后标签后都能直接新建或打开；无标签时不显示虚假工程内容 | 本矩阵 | Welcome 只投影空标签集合，不建立工程真相 |
| NAV-002 | 在 Welcome 与带标签的 Editor 间导航 | 第一个 New/Open 成功后进入带标签的 Editor；后续成功时新增或聚焦标签；取消、pending 或失败不创建空标签、不误切页面 | P0 | LOCKED | 页面和标签集合始终一致；失败时原有标签、选中标签和 Welcome 状态不变 | 本矩阵 | 同一规范路径的重复打开行为见 OPEN-018 |
| NAV-003 | 在专业编辑工作区定位任务 | 同一主窗口清晰呈现工程标签、Media、source/program monitoring、Timeline、状态和交付入口；第一代基础布局不妨碍后续专业 workspace 扩展 | P0 | LOCKED | 用户能定位当前工程、素材源、节目结果、编辑区和任务状态，关键区域不会因布局异常消失 | [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | 当前 Qt Product Shell 仅有固定轻量布局，与专业 workspace 方向存在缺口 |
| NAV-004 | 同时处理多个独立工程 | 同一窗口可同时打开多个工程标签，一个标签对应一个工程，恰好一个选中标签是当前前台上下文；每个工程仍可含多个媒体，标签间不得混合 Project、path、dirty、history、selection、playhead、Canvas、Preview、Export、错误或异步结果 | P0 | LOCKED | 同时打开 A、B 后，每次操作、画面、状态、保存目标和任务都可明确归属一个标签，切换不丢失或串用状态 | 本矩阵 | 不改变 Core/Project JSON；现有单活动会话与单页面设计存在冲突，见第 7 节 |
| NAV-005 | 切换前台工程标签 | 切换后窗口标题、Timeline、Preview、Canvas、Export、状态栏和命令可用态全部属于新选中标签，旧标签结果不得覆盖前台 | P0 | LOCKED | A、B 状态不同仍能反复切换；界面每一处均与选中标签一致，A 的声音、旧画面和异步结果不进入 B | 本矩阵 | Preview 切换和后台任务政策见 OPEN-020、OPEN-021、OPEN-022 |
| NAV-006 | 使用全局菜单、工具栏和快捷键 | 全局菜单、工具栏、快捷键及其可用态只作用于当前选中标签，不对后台标签执行编辑或播放 | P0 | LOCKED | 在 A、B 间切换后执行 Save、Undo、Play 等全局命令，只改变当前标签且状态立即重投影 | 本矩阵 | 只固定用户作用域，不选择 Router、manager 或 tab controller |
| WS-001 | 按任务组织专业工作区 | 产品长期支持保存、恢复和切换适合剪辑、音频、色彩、效果等任务的工作区或面板布局；首次 P1 采用受控 Dock 与内置工作区预设 | P1 | LOCKED | 用户可以获得稳定的专业区域组织，布局变化不改变 Project、dirty、history 或任务真相，且不承诺任意多窗口 topology | [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | 锁定结果见 OPEN-027；首批 Panel 和自定义深度仍由 P1 详细需求决定，不由当前 Product Shell 倒推 |
| DOC-001 | 创建新工程 | 在同一表单提供名称、位置、横竖画幅、常用精确帧率（23.976/24/25/29.97/30/50/59.94/60 与自定义精确有理数）和高级精确设置；字段有效时用户执行 Create 即确认；成功时创建并选中新 clean 工程标签，不替换其他标签；取消、覆盖拒绝或失败不创建空标签 | P0 | LOCKED | 新工程成功后与既有工程并存；失败时标签集合、前台标签、既有工程和目标文件不变；Save-Reopen 逐字段保留所选精确帧率与画幅 | 本矩阵 | 2026-11-01 起不再固定 30/1，也不再要求独立确认步骤；帧率与画幅只能来自用户的显式表单输入，不得由媒体、窗口或历史选择猜测 |
| DOC-002 | 打开已有工程 | 首次正式发布前只支持规范 `movix.project.v0.4` `.movix`；成功时创建或聚焦对应标签，不替换其他标签；以内容/schema 校验，不凭扩展名猜测 | P0 | LOCKED | 合法v0.4工程完整恢复；v0.1-v0.3、损坏、不支持、取消或失败均不创建空标签且既有标签不变 | 本矩阵 | v0.1-v0.3是无兼容义务的开发期格式；政策见ADR-0006；app产品Open尚待cutover |
| DOC-003 | 保存当前工程 | Save 只处理当前标签；成功后才显示已保存并清该标签 dirty，失败保留其内存工程、dirty、旧文件和可重试入口 | P0 | LOCKED | 模拟无权限/磁盘失败时不出现假成功、不改变其他标签，修复后可重试 | 本矩阵 | 必须遵守原子 publication、完整 dirty baseline 和失败不破坏边界 |
| DOC-004 | 将当前工程另存为新位置 | Save As 只处理当前标签，显式选择目标并独立确认覆盖；成功后新路径成为该标签当前路径，旧文件不变 | P0 | LOCKED | 取消或失败不切路径、不改变其他标签；成功后标题和后续 Save 指向新文件 | 本矩阵 | `.movix`规范化、覆盖确认和旧路径保护必须一致；OPEN-050已锁定混合媒体URI及Save As物理目标不变量 |
| DOC-005 | 关闭 dirty 工程标签 | Close 只关闭当前标签，并只对该标签执行 Save/Discard/Cancel；Save 失败或 Cancel 时该标签保持原编辑状态，其他标签不得被错误关闭 | P0 | LOCKED | A dirty、B clean 时关闭 A 的三种选择结果可预测；B 的内容、路径、dirty 和任务均不受影响 | 本矩阵 | 不得绕过现有单工程 DocumentSession 的 dirty 与 child lifecycle 权限；多标签组合方式未定 |
| DOC-006 | Preview 活动期间切换或关闭标签 | Preview 播放、buffering 或 seeking 不产生额外关闭确认；关闭所属标签时按现有单工程生命周期安全停止并关闭 Preview；切换标签时立即停止旧声音、暂停并保留最近稳定位置 | P0 | LOCKED | 除该标签既有 dirty 选择外无 Preview 专属确认；切到 B 后不再听见或看见 A，切回 A 可以继续；关闭后无播放或设备遗留 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 不得绕过现有 DocumentSession 的 Preview 关闭权；多标签组合方式未定，锁定结果见 OPEN-020 |
| DOC-007 | 快速重开最近工程 | 提供最近工程列表；选择有效项时按 Open 规则新增或聚焦标签，缺失项可移除且不会阻止其他操作 | P1 | LOCKED | 重启应用后不自动恢复标签集合；用户能从 Recent 打开仍存在的工程，缺失路径有恢复提示且不创建空标签 | 本矩阵 | 最近工程不是 P0 闭环条件；只保留 Recent 且 recovery 独立，见 OPEN-023 |
| DOC-008 | 拒绝开发期旧Project格式 | v0.1-v0.3输入按unsupported schema拒绝，不进入migration、Save As或第二产品路径 | P0 | LOCKED | 拒绝发生在创建标签和任何Project发布前；既有标签、文件、history与dirty不变 | 本矩阵 | 已显式supersede旧“打开legacy并迁移”决定；app产品Open尚待cutover |
| DOC-009 | 异常退出后恢复工作 | 独立显示 recovery 候选，用户显式恢复或放弃；恢复不覆盖原工程且恢复后为 dirty | P1 | LOCKED | 恢复、放弃、损坏候选和清理失败均不破坏原文件 | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | 触发、保留、生命周期已由OPEN-013锁定 |
| DOC-010 | 通过系统双击或文件关联打开 | 文件关联、单实例转发和系统安装注册不属于第一代开发闭环 | P2 | DEFERRED | 当前产品不显示虚假的“已关联”；未来发布需求另行验收 | 未来发布需求 | 依赖 installer、平台和升级策略 |
| DOC-011 | active Export 期间切换、关闭标签或退出 | 第一代全应用最多一个 active Export，精确属于发起标签且切换后继续；关闭所属标签提供等待完成后关闭、协作取消后关闭、返回编辑，不得强杀或丢失状态 | P0 | LOCKED | A 导出时切到 B，A 继续且状态仍归属 A；关闭 A 时三种动作可预测，真实 terminal 前不谎报关闭或取消完成，B 不受影响 | 本矩阵 | 现有单工程 Close 只返回 `export_active`，只有 Exit 提供 WAIT/CANCEL；不得绕过 DocumentSession 关闭权。锁定结果见 OPEN-022、OPEN-026 |
| DOC-012 | 关闭含多个工程标签的主窗口 | Exit 使用 dirty 标签汇总列表并允许逐标签 Save/Discard，整体可以 Cancel；任一标签 Save 失败时该标签保持打开，不得错误关闭其他标签 | P0 | LOCKED | A、B 均 dirty 时汇总列表分别显示两者；整体取消不丢工程，保存失败标签保持打开，完成全部处置后才退出 | 本矩阵 | 锁定结果见 OPEN-019；不得绕过现有单工程 child lifecycle 权限，多标签组合方式未定 |

NAV-003 当前布局（用户 2026-10-22 参考）：素材区域上方横排素材、音频、文本、字幕、转场、特效和调色标签；
下方切换当前功能的真实素材或搜索/分类/卡片网格，卡片随宽度换行并可纵向滚动。
中间为单播放器，右侧为既有参数 Inspector，下方为 Timeline。选择功能或浏览卡片不修改工程；
实际应用继续经过各功能现有的确认、准入和统一 history。未实现的在线素材、效果或音频库不显示为可用资源。
布局与 owner 见 [Desktop UI Foundation §4.1](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md#41-主窗口线框)。
右侧属性区按当前对象/功能显示独立页面：转场、字幕、图文、音频、视频参数、关键帧、特效、调色、示波器与节目设置分开呈现，不把所有设置堆入同一长表单。Timeline 选择与功能库入口可定位相应页面；页面切换本身不修改工程。

### 4.2 导入、识别与恢复本地媒体

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| MED-001 | 从产品入口导入媒体 | Editor 提供正式 Import 入口，选择文件后先显示检查结果，再由用户确认提交 | P0 | LOCKED | 用户无需命令行即可导入；取消或检查失败不改变工程 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | 产品必须有正式入口；OPEN-048已锁定一个确认有效集合形成一个可Undo/Redo的Project事务；内部命令identity不是验收条件 |
| MED-002 | 一次导入多个文件 | 多文件检查显示逐项成功/失败；确认提交应有明确的全批次结果，不能留下用户不知情的半导入 | P0 | LOCKED | 混合有效/无效文件时用户能移除失败项或取消，工程结果可解释 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | OPEN-047已锁定用户确认有效集合整体原子提交；技术契约仍待设计 |
| MED-003 | 重复选择同一素材 | 产品必须明确复用、拒绝或创建独立 Asset 的规则，并向用户显示结果 | P0 | LOCKED | 再次导入同一路径/同内容时不产生不可解释重复项或静默合并 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | OPEN-009保留保守同源与独立Replace；OPEN-051-R/053-R已锁定可空baseline与无baseline直接消费 |
| MED-004 | 导入多流容器 | 视频与原声音频流必须可见并由用户确认；不得静默猜第一条流或失败后回退 | P0 | LOCKED | 多视频/多音频素材可明确选择，也可明确选择无音频 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | 严格binding不变；OPEN-049/052已锁定全部支持Stream保留、确认集合与既有Asset严格原子重选 |
| MED-005 | 在素材区识别内容 | 每个素材显示可理解名称、时长、最小代表图、已确认流以及 online/offline/错误状态 | P0 | LOCKED | 不打开外部工具即可区分素材和当前可用性；失败有稳定占位 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | Media代表图采样、失效与内存cache按Media Contract；Timeline filmstrip另由Timeline详需负责 |
| MED-006 | 把已确认素材加入节目 | 用户显式把素材加入目标 Sequence/Timeline；结果进入可撤销的同一工程并保持已定义的 A/V 关系 | P0 | LOCKED | fresh完整observation、严格binding与所需能力通过后可立即加入、监看、编辑、撤销和重做；失败不留下片段或半关系 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) + [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | baseline不是首次消费前置；append/insert/overwrite等不得由UI重算 |
| MED-007 | 打开时素材离线或运行中变化 | 工程仍可安全打开并明确标识受影响素材、Clip、Preview/Export；不得静默使用错误内容 | P0 | LOCKED | 移动、删除或修改源文件后，用户能知道影响并选择Relink、Replace或安全退出 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | OPEN-009保留独立Replace；OPEN-051-R/053-R已固定有baseline变化检测与无baselinefresh消费 |
| MED-008 | 重新定位已移动素材 | Relink只恢复同一兼容媒体引用；不兼容候选被解释并拒绝，不静默rebind或替换内容 | P0 | LOCKED | 成功后Preview/Export使用新位置；失败时locator、baseline、流选择和工程保持不变 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | Relink不得接受不同内容、替代OPEN-052重选，或建立/重置内容、revision、stream预期 |
| MED-009 | 移除误导入的素材 | 首次P1允许移除未被任何Clip、Sequence或其他持久对象引用的Asset；已引用时拒绝移除并定位引用，不级联删除Clip或其他持久对象 | P1 | LOCKED | 成功是Project mutation并造成dirty；取消、失败或stale保持Project、引用、history和dirty不变；未实现前不显示虚假或可点击但永远失败的入口 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | `OPEN-015`已锁定方案A；正式 Media Panel 入口、单个未引用 Asset 的单事务 history、已引用拒绝与 Timeline 定位已交付；批量清理/级联删除仍未实现 |
| MED-010 | 组织和查找专业工程素材 | 产品支持 Media bins、文件夹或集合、搜索、筛选、排序和可见元数据；组织方式不得改变素材物理 identity | P1 | LOCKED | 在较大工程中可按稳定条件找到素材，移动或重命名组织项不会静默替换媒体内容 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | OPEN-028已锁定受控层级bins、常用搜索/排序与受控metadata；当前Project JSON无完整专业资产组织模型 |
| MED-011 | 检查和解释素材元数据 | 用户可查看并在受控边界内解释时间码、帧率、声道、色彩、代理和其他专业元数据，任何 override 都必须明确且可恢复 | P1 | LOCKED | 原始观测值与用户解释可区分；错误解释不会静默污染其他素材或物理流绑定 | [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | OPEN-028/038已锁定低风险override及cache/proxy/有限analysis；领域后果仍需对应Contract |

### 4.3 AI 首稿、确认与继续编辑

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AI-001 | 从 AI 意图开始专业编辑 | 第一代必须提供可理解、可控的意图入口；使用 AI 不要求先搭建完整 Timeline，也不移除进入专业手动编辑的能力 | P0 | LOCKED | 用户能基于工程素材表达目标并发起生成；取消不改工程，随时可以回到手动编辑 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | 自然语言、结构化引导或组合形态见 OPEN-001 |
| AI-002 | 获得首稿或计划结果 | AI 结果必须可审阅，并说明使用了哪些素材和主要结构；候选表现不得破坏现有编辑 | P0 | LOCKED | 用户能区分“候选结果”和“已应用工程”，并能继续预览和编辑被接受的结果 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | 可审阅、可编辑已纳入；候选表现和进入工程时机见 OPEN-003 |
| AI-003 | 确认、拒绝或局部接受 AI 结果 | 用户必须能接受、拒绝、局部接受或继续调整结果；未确认部分不得覆盖当前工程 | P0 | LOCKED | 每种选择都有明确影响范围；拒绝后工程不变，局部接受后未授权区域保持原样且结果可审计 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | 候选粒度、进入工程时机和局部接受模型见 OPEN-003、OPEN-042 |
| AI-004 | 在 AI 与手动编辑间反复切换 | 被接受的 AI 结果进入同一 Core Project；用户可继续专业手动编辑，并可对手动建立或已修改工程再次发起 AI 修改 | P0 | LOCKED | AI -> 手动 -> AI -> 手动可重复发生，Preview、保存、重开和 Export 始终观察同一工程 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | AI-first 不等于 AI-only；E2E-011 是第一代完成条件之一 |
| AI-005 | 撤销或重做 AI 与手动变化 | AI 生成、接受、局部接受和后续手动编辑必须具有用户可理解、可撤销、可重做的历史边界 | P0 | LOCKED | 用户能预测 Undo/Redo 影响的 AI 或手动事务，不会把未授权范围一起撤销或覆盖 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | 具体撤销单位见 OPEN-004、OPEN-042 |
| AI-006 | 理解 AI 为什么这样剪 | 首稿应提供足以支持确认和修改的简要依据或变更摘要，不要求暴露内部推理；首次P1提供约束对应、结构依据、可定位引用和降级说明 | P1 | LOCKED | 用户能定位使用/跳过的素材和主要剪辑决定；增强解释与当前Project、候选、scope及证据一致，不展示chain-of-thought | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | `OPEN-016`已锁定首次P1标准增强解释 |
| AI-007 | 理解 AI 对网络和隐私的要求 | 在发送任何素材、文本或工程数据前明确告知本地/云端边界并获得用户动作 | P0 | LOCKED | 离线、失败、取消和隐私提示行为可验证；不得静默上传 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | `OPEN-002`锁定混合执行与数据分级授权，`OPEN-067`锁定渐进式媒体上下文 |
| AI-008 | 限定 AI 修改范围 | 用户可把 AI 意图明确限定到当前工程、选择区域、片段、轨道、Sequence 或指定节目目标；未授权范围保持不变 | P0 | LOCKED | 对局部范围发起修改后，候选和最终事务都能显示影响对象，范围外工程内容规范等价 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | 具体作用域入口和组合规则见 OPEN-042，不预选内部字段或协议 |
| AI-009 | 防止过期 AI 结果覆盖新编辑 | AI 请求期间工程发生变化时，旧候选不得静默覆盖新工程；用户必须得到冲突说明并能重新生成、重新基于当前工程审阅或放弃 | P0 | LOCKED | 请求后继续手动编辑，再返回旧结果时不会丢失新编辑；任何应用动作都基于用户看见的明确基线 | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) | 保持 stale 与失败原子性；具体冲突体验见 OPEN-042 |
| AI-010 | 在多工程标签中安全使用 AI | AI 请求、候选、进度、错误和结果严格归属发起标签；切换、关闭或重开标签不会把旧 AI 结果投影到当前标签 | P0 | LOCKED | A 发起 AI 后切到 B，B 不显示或接受 A 的候选；A 关闭后的异步完成不会复活或修改 B | [AI Editing R1e](AI_EDITING_REQUIREMENTS_V0_1.md) + [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | 与 NAV-004–006、FB-004 共用标签隔离边界 |

### 4.4 Timeline、专业编辑与 Sequence 组织

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| TL-001 | 对 AI 或手动工程进行可靠专业编辑 | 第一代手动基础至少支持精确选择、move、双向 trim、split/blade、delete，并能在多轨节目中保持已定义的 A/V 关系 | P0 | LOCKED | 用户无需 AI 代办即可完成可保存、可撤销、可预览的结构编辑；拒绝时工程不变且原因明确 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 当前 editing 仅覆盖有限关联 A/V 操作；第一代工具深度见 OPEN-031 |
| TL-002 | 撤销和重做手动编辑 | Undo/Redo 顺序、分支和保存后的 dirty 结果对用户一致可预测 | P0 | LOCKED | 连续编辑、撤销、重做和另行编辑不会损坏工程 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 会话 history 不持久化为既有边界 |
| TL-003 | 知道当前选择和关联对象 | 选中任一关联成员时共同高亮且保留主要选择；删除/分割作用对象可预期 | P0 | LOCKED | 鼠标和键盘操作均能识别当前对象，不只依赖颜色 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 与焦点、无障碍和 Media 选择互斥协调 |
| TL-004 | 看见当前播放位置 | 跨轨 playhead 与 Preview 时间读数一致；gap/offline/错误下仍能理解当前位置 | P0 | LOCKED | 播放、暂停、seek、编辑刷新后各处位置没有可见分叉 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 能力已纳入；position 与帧对齐时间的用户表现仍需细化 |
| TL-005 | 从 Timeline 导航 Preview | 支持点击标尺和拖动 playhead seek；快速操作有明确反馈，旧画面不回跳 | P0 | LOCKED | 头尾、Clip 边界、gap 和连续拖动均产生可预测节目位置 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 能力已纳入；seek/scrub 细节见 OPEN-005，暂停草案不作为来源 |
| TL-006 | 查看短片与较长工程 | 支持水平滚动和面向时间轴的缩放；缩放不改变轨高、文字可读性或工程时间 | P0 | LOCKED | 缩放后点击、拖动、playhead 和 Clip 边界仍准确，达到边界有反馈 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 能力已纳入；范围、锚点和步进见 OPEN-007 |
| TL-007 | 快速识别 Clip 内容 | Video Clip 提供最小代表缩略图，trim 后不会显示陈旧入点画面 | P1 | LOCKED | offline/unbound/decode failure 有稳定占位，快速 trim 不被旧结果覆盖 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | OPEN-008已锁定稳定Media代表图与zoom/trim-sensitive Timeline filmstrip分离；量化密度仍待Timeline/Performance详需 |
| TL-008 | 使用可扩展的专业 Timeline 工具体系 | Timeline 长期容纳专业选择、修剪、同步、轨道、标记、link/unlink、group 和工具模式；未交付能力不以失效入口伪装 | P1 | LOCKED | 新增工具仍作用于同一工程和历史，现有工具不会因模式扩展而产生不一致语义；关联或分组变化可审计、可撤销 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 当前轻量 Product Shell 和有限 intent 不能代替专业工具产品设计 |
| TL-009 | 编辑多视频轨和多音频轨 | 第一代专业基础支持多个视频轨和多个音频轨，轨道顺序、目标/patch、track lock、sync lock 及可见/可听结果和编辑影响范围可理解 | P0 | LOCKED | 用户能构建并预览多轨节目；锁定或非目标轨不会被意外修改，sync lock 的影响可在执行前理解 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Audio / Mixing R1f基线](AUDIO_MIXING_REQUIREMENTS_V0_1.md) | 轨道数量、类型、目标/patch、锁定与路由深度见 OPEN-029；Audio深度见已锁定的OPEN-036、OPEN-068；当前 Core/Preview 语义有限 |
| TL-010 | 从 Source 精确插入节目 | 支持基于 source range、目标轨与 playhead/标记执行 Insert 和 Overwrite，成功结果与失败原子性可预测 | P0 | LOCKED | 相同素材范围和目标在相同工程状态下产生可重复结果；未满足前置条件时工程不变 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 第一代 source/record、轨道 patch 与覆盖语义见 OPEN-031；三点/四点增量见 TE-REQ-090–094 |
| TL-011 | 使用高级修剪和结构编辑 | 产品纳入 ripple、roll、slip、slide 等专业编辑能力，并保持精确时间、同步、历史和失败原子性 | P1 | LOCKED | 每种操作的保持项与变化项可从界面预见，Undo/Redo 能完整恢复 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 首次 P1 交付纳入的操作及约束见 OPEN-043；需扩展 Core/editing 契约 |
| TL-012 | 借助 blade、snapping 和 markers 精确工作 | 第一代提供明确的 blade/split、可开关 snapping 与可保存 marker 基础，快捷操作不牺牲帧精度 | P0 | LOCKED | 在 Clip、playhead、marker 和边界附近操作时吸附结果可解释；关闭 snapping 后不发生隐式吸附 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | marker 范围、类型、吸附目标和第一代深度见 OPEN-031 |
| TL-013 | 改变 Clip 的节目速度和时间映射 | 产品纳入恒定慢放/快放、倒放、定格以及 speed ramp/time remapping；持续时间、source 映射和关联音频政策必须明确 | P1 | LOCKED | 变速结果可预览、撤销、保存重开并重复导出；Timeline 时长、画面、音频和最终输出保持一致 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Audio / Mixing R1f基线](AUDIO_MIXING_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 工程内变速不同于 PRE-009 的监看播放速度；首次P1类型见OPEN-045，音频政策见已锁定的OPEN-069 |
| SEQ-001 | 在一个工程中组织多个节目 | 产品支持一个 Project 内存在并管理多个 Sequence，每个 Sequence 的内容、设置和当前状态可区分 | P1 | LOCKED | 用户可创建、命名、切换和保存多个 Sequence，编辑一个不会改变另一个 | [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) + [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 当前 Core/Project JSON 尚无完整多 Sequence 产品模型；首次 P1 交付深度见 OPEN-044 |
| SEQ-002 | 复用复杂节目结构 | 产品长期支持嵌套 Sequence、compound 或经产品决定的等价复杂节目组织方式 | P2 | LOCKED | 复用结构仍可追踪来源、预览、编辑、保存和导出，不退化为不可审计渲染块 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 首次 P2 采用哪种组织模型见 OPEN-044 |
| SEQ-003 | 保存专业节目设置 | New 时显式选择并保存第一代唯一 Sequence 的节目设置，唯一 Sequence 自动成为当前节目；设置在监看和导出间一致 | P0 | LOCKED | 保存重开后节目设置不丢失；Timeline、Program Monitor 与 Export 对其解释一致 | [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) + [Export / Delivery R1j锁定稿](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | v0.3 Contract已冻结ProgramSettings（edit rate +完整Canvas）、单Sequence/单graph装配及legacy迁移政策，但尚未实现；当前Canvas仍为会话态且writer仍为v0.2 |
| MC-001 | 编辑多机位节目 | 产品长期纳入素材同步、角度组织、多机位监看、角度切换、切点精修以及保存/导出一致性 | P2 | LOCKED | 同步依据和角度切换可审计；切点可继续精修，保存重开和 Export 保持角度与同步结果 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Media / Asset Management 详细需求](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | OPEN-046已锁定timecode/音频/手动offset及角度组织的Media准备；监看/切换/精修归后续Timeline/Preview详需 |

### 4.5 Preview、Source / Program Monitoring 与输出画布

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| PRE-001 | 完整检查 Timeline 节目 | Preview 是可播放、可暂停、可 seek 的 Timeline program preview，不是静态只读画面或 source monitor | P0 | LOCKED | 用户可从画布、时间轴和 transport 导航完整节目，行为一致 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 完整可 seek Preview 已纳入；具体交互见 OPEN-005，暂停草案不作为来源 |
| PRE-002 | 听见并看见同步结果 | 播放关联 A/V 时声音与画面同步，硬切、gap、结束行为可理解 | P0 | LOCKED | 真实素材播放无明显漂移，gap 和 EOS 不播放错误内容 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 必须消费同一 Timeline/source time 与物理流选择，不建立 UI 私有时间 |
| PRE-003 | 使用基本 transport | 提供 Play/Pause、回到开头、时间读数和重播；控件状态与实际播放一致 | P0 | LOCKED | 键盘与按钮操作一致；buffering/error 时不会显示错误可用态 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | transport 控件只投影同一 Preview 状态，不持有第二套播放真相 |
| PRE-004 | 逐帧精细检查剪切点 | 第一代提供上一帧/下一帧和精确帧定位；VFR、gap、节目边界和 source 边界均有确定、可解释行为 | P0 | LOCKED | 连续帧步进与 playhead、timecode 和可见画面一致，不跳过或重复伪造帧 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 能力已纳入；具体边界和用户表达见 OPEN-006、OPEN-030 |
| PRE-005 | 遇到 gap 或节目结束 | gap 显示明确空画布/状态，EOS 停在可理解位置并提供重播语义 | P0 | LOCKED | 不显示前一帧冒充 gap，不在结束后继续错误计时 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 与 Canvas 黑边不是同一状态 |
| PRE-006 | 播放失败后恢复 | 失败在 Preview 局部解释并提供 Retry 或取消等待；不修改工程或 dirty | P0 | LOCKED | 离线、binding、设备或解码错误有区分，修复后可重试 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 错误建议必须来自稳定语义，不解析英文文本 |
| PRE-007 | 快速 seek、编辑或切换工程标签 | 窗口保持响应；旧 frame/error 不得覆盖新位置、当前标签或新打开工程 | P0 | LOCKED | 连续 seek、编辑刷新、标签切换/关闭及 New/Open 后无旧画面回闪或旧错误投影 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | generation、session 和标签隔离是共同验收边界 |
| PRE-008 | 调整监听响度或临时静音 | 首次P1提供应用级Preview volume/mute，Source、Program和所有标签共享一组监听值并作为应用偏好恢复 | P1 | LOCKED | 用户能调整本地监听而不改变工程音频、track/clip level、mute/solo、mix、history、dirty或Export | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 锁定结果见OPEN-017；不自动扩张为混音或Project属性 |
| PRE-009 | 使用速度、循环或全屏辅助检查 | 首次P2为Source/Program提供受控离散监看速度和明确Loop；先交付Program Fullscreen，Source Fullscreen作为后续P2增量 | P2 | LOCKED | 速度可明确回到1×；Source按range或完整source循环，Program按`[0, EOS)`循环；辅助不修改Project、Canvas或Export | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 锁定结果见OPEN-017；监看速度不改变工程内Clip时间映射，见TL-013 |
| PRE-010 | 在 Source Monitor 检查素材 | 第一代提供独立 Source Monitor，用于选择素材流、查看 source time、设定可编辑范围并向目标 Sequence 执行受控编辑 | P0 | LOCKED | Source 与 Program 状态明确区分；选择 source range 不直接改变 Timeline，执行编辑后结果可预期 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 当前只有Program Preview；source range等见OPEN-030/031；unverified必须持续标识但fresh完整observation可消费 |
| PRE-011 | 使用专业监看辅助 | 首次P1提供Program safe areas、Source/Program zoom与Fit、可解释的100% pixel inspection、channel inspection和扩展timecode | P1 | LOCKED | 辅助显示不写入工程内容或导出结果，开关前后播放位置和Project不变 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 锁定结果见OPEN-030；scopes仍只服从OPEN-037 |
| CAN-001 | 选择并保存节目画布与输出格式 | 每个 Sequence 的画布/输出格式显式可见、可保存；第一代至少可靠覆盖已支持横/竖节目，不按媒体或窗口猜测 | P0 | LOCKED | 保存重开后设置不丢失；Program Monitor 与 Export 使用同一设置，未配置时有明确阻塞 | [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 当前 Canvas 是不写 Project 的会话态，需后续 Product/Contract 显式评审 |
| CAN-002 | 所见即所得地判断输出 | Preview 与 Export 使用同一方向和 fit/center/black 行为；不 crop、不 stretch | P0 | LOCKED | 横/竖真实导出与画布构图、比例和黑边一致 | [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | Preview 与 Export 必须共享语义 identity，不得各自猜测或复制规则 |

### 4.6 导出、取消与交付结果

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| EXP-001 | 导出可分享视频 | P0 Export使用当前Sequence已保存的节目画布与输出方向，提交前明确显示并确认但不建立独立可写画布；未配置时阻止并引导进入Sequence设置；用户另选本地`.mp4`目标后导出当前工程冻结结果 | P0 | LOCKED | 摘要显示持久节目画布与准确目标；未配置画布不能启动；成功文件可用系统播放器打开，导出期间修改Sequence不改变已冻结任务 | [Export / Delivery R1j锁定稿](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | 锁定行为服从SEQ-003、CAN-001、CAN-002与OPEN-039；当前session-only Canvas仍是实现/Contract缺口 |
| EXP-002 | 避免误覆盖文件 | 已存在目标必须单独确认；拒绝或取消不改变目标文件或工程 | P0 | LOCKED | 覆盖接受/拒绝/取消三路均可验证，无隐式覆盖 | [Export / Delivery R1j锁定稿](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | 目标选择与覆盖确认必须是两个独立用户决定 |
| EXP-003 | 理解导出进度和状态 | 在所属工程标签非模态显示准备、运行、取消中、成功、失败等可理解状态；第一代全应用最多一个 active Export，隐藏 Panel 或切换标签后继续且不伪造取消 | P0 | LOCKED | 回到所属标签并重开 Export Panel 仍看到该标签任务的准确状态，窗口和其他标签可继续操作 | [Export / Delivery R1j锁定稿](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | Panel 只投影所属标签任务，不持有或取消任务真相；锁定并发政策见 OPEN-022 |
| EXP-004 | 取消导出 | Cancel 是协作取消并清理临时输出；终态前不谎报已取消或允许冲突操作 | P0 | LOCKED | 取消后无被误报成功的目标或遗留临时文件，应用仍可继续使用 | [Export / Delivery R1j锁定稿](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | 第三方调用长期不返回是已知风险 |
| EXP-005 | 从失败中重试 | 失败任务并列显示“重试原任务”和“按当前工程新建导出”；旧冻结请求仍完整有效时还可“以此版本导出到新目标” | P0 | LOCKED | 原目标旧版本是Retry；新目标旧版本和当前工程分别建立新任务；三者版本、目标和设置差异可见且不混合 | [Export / Delivery R1j §7、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | 命名与并列动作见OPEN-010；旧版本新目标见OPEN-074 |
| EXP-006 | 找到已完成输出 | 成功后提供 Open Output；打开失败不把已成功导出改成失败 | P1 | LOCKED | 用户可一键打开文件；系统打开失败有独立提示且 receipt 保持成功 | [Export / Delivery R1j锁定稿](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | 输出打开是导出成功后的独立平台动作 |
| EXP-007 | 使用专业交付预设与控制 | 首次P1以本地审阅/分享、高质量本地母版和字幕交付等受控用途起步，提供内置preset、可复制用户preset及受控容器/视频/音频/色彩/质量/字幕参数 | P1 | LOCKED | 用户能理解并重复使用preset；不支持组合启动前拒绝；Burn-in/SRT组合可交付，但无通用命名版本工作台 | [Export / Delivery R1j §8、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | 当前仅有两个固定MP4 preset；锁定首次P1深度见OPEN-040 |
| EXP-008 | 管理多个交付任务 | 首次P1提供单active执行与当前应用会话内的可见等待队列；每项任务独立冻结、取消、重试和报告，不跨重启恢复未完成任务 | P1 | LOCKED | 多个逐次创建任务分别追踪；正常Exit明确处理队列，异常重启后未完成队列为空；近期终态摘要与队列恢复分开 | [Export / Delivery R1j §10–§11、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | OPEN-040锁定受控用途起步，OPEN-071锁定会话队列，OPEN-073锁定近期终态摘要 |

### 4.7 状态反馈、命令、可读性与响应性

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FB-001 | 随时理解应用状态 | 普通结果、Panel 局部状态、跨区域错误和必须选择的确认使用一致且不过度打扰的反馈层级 | P0 | LOCKED | 保存、播放、导出、离线等信息出现在正确位置，不只写控制台 | 本矩阵 | v0.12 计划愿望不能替代真实交互验收 |
| FB-002 | 理解错误并恢复 | 错误说明发生了什么、影响什么、可做什么；提供 Retry、Save As、Relink、返回等适当操作 | P0 | LOCKED | 相同错误在菜单、Panel、状态栏不会给出冲突建议 | 本矩阵 | 恢复建议由稳定错误语义驱动，不解析英文 message |
| FB-003 | 相信成功、失败和取消结果 | 任一保存、导入、编辑、relink 或导出只在完整成功后报告成功 | P0 | LOCKED | 故障注入下不出现半提交、错误 clean、错误路径或部分输出 | 本矩阵 | 跨领域原子性是共同验收不变量 |
| FB-004 | 快速操作后仍看到当前工程标签 | 标签切换/关闭、New/Open、异步完成和快速连续命令不把旧会话结果显示到当前标签 | P0 | LOCKED | Preview、Export、thumbnail 等压力场景只显示当前标签或明确归属后台标签的结果 | 本矩阵 | 覆盖端到端场景 E2E-008、E2E-009 |
| CMD-001 | 从菜单或工具栏执行相同动作 | 菜单、工具栏和当前标签局部按钮对同一产品动作具有一致名称、状态和结果，并只作用于选中标签 | P0 | LOCKED | 同一动作不会因入口不同而绕过确认、dirty 或错误处理，也不会改变后台标签 | 本矩阵 | 所有入口必须复用同一产品命令语义与当前标签可用性判断 |
| CMD-002 | 使用快捷键高效操作 | 文档、编辑和播放快捷键遵循当前标签及其焦点；文本输入优先，不误删 Clip、误触播放或作用于后台标签 | P0 | LOCKED | 标签切换后，Timeline、Preview、Media、文本框和 modal 中快捷键各自行为正确 | [Timeline / Editing 详细需求基线](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) + [Preview / Monitoring R1d](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | 焦点上下文不能读取或修改工程真相，且只能属于当前标签 |
| CMD-003 | 知道命令为何不可用 | disabled 控件有简洁原因；快捷键尝试不可用命令时给非模态反馈 | P1 | LOCKED | 用户无需猜测未选 Clip、未选画布、正在保存或任务冲突 | 本矩阵 | menu、toolbar、shortcut 与 status 使用同一禁用原因 |
| CMD-004 | 仅用键盘完成关键路径 | 历史keyboard-only范围保留为未来重开材料；当前不要求Welcome到Exit的完整无鼠标主链、固定Panel聚焦或Timeline键盘等价 | P0 | DEFERRED | 当前不以鼠标断开主链、专门焦点路径或完整键盘替代作为验收门；普通命令、现有快捷键、文本/IME安全和当前标签隔离继续按各自既有要求验收 | [Commands / Keyboard / Accessibility基线](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) | `006N = Accepted`只延期无障碍专属范围；不删除已有命令/快捷键，也不改变鼠标工作流 |
| VIS-001 | 选择舒适主题 | 提供受控 Light/Dark，两者不改变工程、播放位置或导出状态 | P1 | LOCKED | 切换后所有当前产品区域风格一致，重启恢复规则见 SET-001 | 本矩阵 | 视觉 token 集中管理，不能成为第二份工程或状态真相 |
| VIS-002 | 看清文字、选择和警告 | 正文、控件、选中、offline和warning在Light/Dark中保持普通视觉可读 | P0 | LOCKED | 长中英文文件名和错误状态仍可辨识，关键操作不被截断 | 本矩阵 | 非颜色合规与专门focus无障碍验收由`006N`标记为`DEFERRED` |
| VIS-003 | 在常见 DPI 和窗口尺寸下使用 | 100%–200%普通桌面DPI与1024×680最小窗口下主路径可用，次要区域可滚动 | P0 | LOCKED | logical-pixel布局不以缩小字体换空间；Preview/Timeline保留主空间，普通按钮文本不被截断 | 本矩阵 | 当前实现范围由`008G3 = VERIFIED`覆盖；无障碍字体放大与专门DPI验收由`006N`标记为`DEFERRED` |
| VIS-004 | 第一代无障碍范围 | 历史范围保留为未来重开材料；在用户再次明确授权前，不实现或验收键盘替代、辅助技术、非颜色合规、关键控件语义、关键P0路径读屏、High Contrast 或无障碍字体/DPI 投影 | P0 | DEFERRED | 当前没有 NVDA、Narrator、High Contrast、无障碍 DPI/字体或完整键盘无鼠标路径验收；重开后才重新定义验收矩阵，仍不宣称完整认证 | [Commands / Keyboard / Accessibility基线](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) | 不删除现有普通命令、快捷键、文本/IME 安全或鼠标工作流；唯一重开条件是用户明确要求无障碍 |
| PERF-001 | 感到应用启动和操作及时 | 为启动、打开、导入反馈、seek 反馈、常用编辑和关闭建立可观察的输入接受/前台完成边界 | P0 | LOCKED | 在建议规模工程上区分真实阶段和正确性，不以“感觉流畅”或单机偶然结果代替 | 本矩阵 | 观察点与报告语义见`OPEN-012`及Performance / Proxy / Cache |
| PERF-002 | 知道第一代适合多大工程 | 明确建议媒体数量、Timeline 时长、Clip 数、分辨率/帧率和存储条件，并说明超出后的行为 | P0 | LOCKED | 文档和产品提示使用同一建议规模；超限不静默损坏工程 | 本矩阵 | 建议工程规模已纳入；具体媒体数、时长和 Clip 数等见 OPEN-012 |
| PERF-003 | 长任务不拖死界面 | 媒体检查、缩略图、Preview、保存和 Export 使用有界后台工作；窗口持续响应并可安全关闭 | P0 | LOCKED | 压力场景无无界队列、永久 busy、线程销毁警告或退出挂起 | [Performance / Proxy / Cache R1k基线](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) | `OPEN-012`区分输入接受、前台完成和后台终态，`OPEN-077`锁定固定前台优先 |
| PERF-004 | 在大工程中使用 proxy、cache 与后台分析 | 产品纳入可观察、可取消、可失效的 proxy/cache/background analysis，并区分原媒体、代理和生成缓存 | P1 | LOCKED | 切换代理或缓存不会改变工程语义与最终交付来源；过期结果不覆盖新媒体或新编辑 | [Performance / Proxy / Cache R1k基线](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) | OPEN-038保持第一层范围；具体行为由`OPEN-075`–`OPEN-078`锁定 |

### 4.8 偏好、恢复边界、诊断与本地隐私

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SET-001 | 重启后保留合适的应用偏好 | 最小持久化包括主题、窗口/分隔比例、最近工程和最近目录；损坏设置回到安全默认 | P1 | LOCKED | 重启后恢复合理且仍在可见屏幕；设置损坏不阻止启动 | 本矩阵 | 不进入 Project JSON，不包含任意工作区 topology |
| SET-002 | 获得恢复保护但不被打扰 | recovery 快照触发时机、频率、保留数量、清理和磁盘不足反馈必须明确 | P1 | LOCKED | 可模拟异常退出并预测候选数量、时间和清理结果 | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | OPEN-013已锁定2分钟首份、5分钟周期、8/80/30天/2GiB与安全空间政策 |
| SET-003 | 保存后恢复真正的工程，而非临时界面 | Sequence/Timeline/媒体引用及已定义专业节目设置进入工程；playhead、选择、窗口、Preview/Export 任务和 editing history 等临时状态不伪装成工程内容 | P0 | LOCKED | 保存重开后专业工程内容和设置保持，瞬时 UI/任务按明确初始规则恢复 | [Workspace / Project 详细需求](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | 全部支持Stream与正式Import/Replace建立的可空baseline持久；observation不持久且不自建baseline |
| DIA-001 | 自助了解失败环境 | 提供本地只读诊断视图，显示应用/平台/runtime、能力、稳定错误和最近导出摘要 | P1 | LOCKED | 用户能查看并复制足以排查的信息，不需要读 traceback | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | 不把内部数据结构变成产品字段合同；OPEN-084锁定首版范围 |
| DIA-002 | 获取日志用于本地排查 | 提供 Open Log Folder 和 Copy Diagnostic Summary；操作失败有独立提示 | P1 | LOCKED | 用户显式操作后能找到日志或复制脱敏摘要 | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | 平台目录和打开动作需平台适配；首版无诊断包 |
| DIA-003 | 保护素材和本地路径隐私 | 默认诊断/日志不包含媒体内容、完整工程或未经确认的完整路径；展示采用必要最小化 | P0 | LOCKED | 检查默认摘要和日志样本，无源内容或完整 Project 泄漏 | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | OPEN-014锁定默认别名/路径最小化；AI联网还须满足AI-007 |
| DIA-004 | 管理日志占用和敏感信息 | 日志保留期、大小上限、轮转、手动清理和路径显示规则需明确 | P1 | LOCKED | 长期运行不会无限增长；用户能安全清理并理解影响 | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | OPEN-014已锁定10/200MiB、30天、20历史和路径政策 |
| PRI-001 | 知道数据是否离开设备 | 默认不静默上传媒体、工程、日志、诊断或遥测；任何未来上传必须显式告知和授权 | P0 | LOCKED | 断网不影响已声明的本地闭环；网络行为与产品说明一致 | [Recovery / Diagnostics基线](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | OPEN-084锁定无诊断包/自动上传/遥测；AI-007仍有独立逐类授权 |

`movix --debug` 的详细 Product 入口登记：`RDI-REQ-067`–`079` 与 `RDI-SC-031`–`042` 由 [Recovery / Diagnostics 详细产品需求](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) 拥有；本文只登记该详细入口，不复制其正常、失败、降级或隐私矩阵，不新增 R0 Requirement、DIA 行或 OPEN ID。`REVIEW-DESIGN-RDI-DEBUG-CROSS-PLATFORM-001A6 = Accepted` 接受 001A3 与 001A5 的设计；`REVIEW-DESIGN-RDI-DEBUG-TERMINAL-FAIL-FAST-001A8 = Accepted` 正式接受 A7 的运行中终端失效强退策略，A6 其余 Accepted 决定保持不变：未来 Windows 与 Linux 共用同一 `movix --debug [PROJECT]` 开发调试入口，终端启动时调试信息留在启动命令的终端；当前只具体定义 Windows PowerShell/Windows Terminal 的 terminal effect，Linux Debug 的具体机制、成功/失败行为和验收 `DEFERRED` 到未来 Linux 平台门。当前代码与 GUI script 尚未实现 Debug；确认启动终端不能继续输出时立即强制结束整个 Debug 进程，但这不是正常 Close/Exit，不等待 Workspace、任务或 Export，不伪造 `Workspace CLOSED`，不补写 Project、history、dirty 或 Recovery；普通日志降级仍不影响 Project、Save、Recovery、Preview 或 Export；不声明 Debug 已可运行或可发布。

### 4.9 专业效果、图文、音频、色彩与可靠性

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| FX-001 | 在镜头之间使用转场 | 产品纳入可保存、可预览、可调整、可撤销的 transitions；不得只在 UI 或导出阶段伪造 | P1 | LOCKED | 转场在 Timeline、Program Monitor、保存重开和 Export 中一致，删除或失败不破坏相邻 Clip | [Effects / Compositing / Keyframes R1h](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) | 首次P1三种类型、对齐、handles与失败已由OPEN-032锁定；当前Core/Project/Preview/Export不支持 |
| FX-002 | 应用视频效果和合成 | 产品纳入可参数化的视频效果、层级 compositing、混合/遮罩及可见效果栈；参数和顺序可审计 | P1 | LOCKED | 同一工程重开和重复导出得到一致效果；禁用、重排或失败结果可理解 | [Effects / Compositing / Keyframes R1h](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) | 首次P1每Clip唯一Transform/Opacity、三类stack entry、固定处理顺序、四种blend与静态mask已由OPEN-033锁定；需新领域和渲染契约 |
| FX-003 | 用关键帧制作随时间变化的参数 | 产品纳入精确时间上的 keyframes、插值和参数动画，AI 与手动都可在同一历史边界修改 | P1 | LOCKED | 关键帧位置和值可查看、编辑、撤销、保存并在 Preview/Export 一致复现 | [Effects / Compositing / Keyframes R1h](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) | 首次P1四类参数、五种插值、Clip-local时间与基础编辑已由OPEN-034锁定 |
| TIT-001 | 创建标题和动态图形 | 产品纳入可编辑 titles/graphics、排版、样式与节目合成；内容不是预渲染黑盒 | P1 | LOCKED | 文字与图形可选择、修改、保存、重开并准确导出，缺失字体或资源有明确反馈 | [Titles / Graphics / Captions R1i](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) | OPEN-035已锁定首次P1普通Title、一种双行Lower Third、基础静态Graphic、自身固定Fade、独立图文轨与花字/资源延期边界 |
| TIT-002 | 制作 captions 与 subtitles | 产品纳入字幕轨、时间、文本、样式及常见导入/导出边界，自动或 AI 结果仍须可审阅修改 | P1 | LOCKED | 字幕可精确对齐、批量检查、保存和交付；拒绝 AI 字幕不改变工程 | [Titles / Graphics / Captions R1i](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) | OPEN-035已锁定多语言Caption Track、SRT候选、统一样式、Burn-in/SRT sidecar、字体fallback和AI候选边界 |
| AUD-001 | 完成第一代专业音频平衡 | 第一代提供可观察的 clip/track level、mute、solo、metering 和基本声道控制，Preview 与 Export 对结果一致 | P0 | LOCKED | 用户可发现过载、静音或声道问题并完成基础平衡；保存重开和重复输出一致 | [Audio / Mixing R1f基线](AUDIO_MIXING_REQUIREMENTS_V0_1.md) | 当前只覆盖原声 A/V 与播放设备；第一代受控专业基础与stereo显式mapping见已锁定的OPEN-036、OPEN-068 |
| AUD-002 | 进行混音、自动化与音频效果 | 产品纳入 mixing、pan、bus/routing、automation 和音频效果，并保持精确时间与可撤销参数历史 | P1 | LOCKED | 自动化和效果可编辑、监听、保存并在交付中一致复现 | [Audio / Mixing R1f基线](AUDIO_MIXING_REQUIREMENTS_V0_1.md) | 首次P1五类完成目标见已锁定的OPEN-036；变速音频边界见OPEN-069，目标可拆成独立可审核增量 |
| COL-001 | 获得一致的专业色彩管理 | 第一代必须明确输入解释、工作/监看与输出色彩边界，并在未知或冲突素材上停止静默猜测 | P0 | LOCKED | 同一工程的 Program Monitor 与 Export 色彩意图一致；缺失或冲突 metadata 有明确政策和反馈 | [Color Management / Grading R1g](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) | 当前只有受限 SDR 输出政策；第一代深度已由 OPEN-037 锁定，但尚未实现 |
| COL-002 | 完成基础校色 | 产品纳入曝光、对比、白平衡、饱和度等基础校色与必要 scopes，参数可审计、可撤销 | P1 | LOCKED | 调整在 Preview、保存重开和 Export 一致；reset/disable 不损坏其他效果 | [Color Management / Grading R1g](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) | 首次P1只对单个Video Clip提供曝光、对比度、手动色温/色调、饱和度、reset与临时bypass，三种scopes只测Program；均尚未实现 |
| COL-003 | 进行长期专业调色 | 产品长期容纳二级校色、曲线、节点/层级、跟踪、专业 scopes、色彩空间变换与受控 LUT 工作流 | P2 | LOCKED | 高级调色仍作用于同一工程并可重复输出，不依赖 UI 私有状态 | [Color Management / Grading R1g](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) | LUT、HDR、广色域与高级调色分层已由 OPEN-037 锁定；不得由当前 backend 能力倒推 |
| PRO-001 | 相信专业编辑的精度和可靠性 | 所有已支持编辑、监看和交付能力必须使用明确时间、边界和来源；失败、取消、stale 与恢复不能静默改变工程 | P0 | LOCKED | 重复相同操作得到相同领域结果；故障注入后工程、历史、媒体引用和成功输出保持可解释 | 本矩阵 | 延续精确 Time/FrameRate、binding、A/V link、原子性与 stale 不变量 |
| PRO-002 | 获得可重复的节目输出 | 相同冻结工程、媒体revision与交付设置应产生语义一致结果和可追踪报告；应用保留有界近期终态摘要，完整report由用户显式保存 | P0 | LOCKED | 重复Preview/Export无来源差异；媒体或设置变化可解释；应用摘要与用户保存完整report清楚区分 | [Export / Delivery R1j §11、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) + [Performance / Proxy / Cache R1k基线](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) | 当前source revision仍有限；`OPEN-079`锁定摘要20项/30天且不重开OPEN-073 |

### 4.10 延期、跨平台与长期产品范围

| ID | 用户场景 / 目标 | 可观察产品要求 | 优先级 | 决策 | 可验收结果 | 详细需求归属 | 依赖 / 冲突 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| REL-001 | 安装、卸载和升级正式产品 | installer、签名、自动升级、回滚、SBOM、许可与发行审批延期 | P2 | DEFERRED | 第一代开发闭环不宣称可正式分发；发布时另建需求与 ADR | 未来发布需求 | 当前 wheel/provider 不代表发行批准 |
| REL-002 | 知道正式支持哪些系统 | Windows 最低版本、Linux 发行版、macOS 与正式 codec/runtime 矩阵延期决定 | P2 | DEFERRED | 当前只描述开发兼容证据，不使用“正式支持平台”措辞 | 未来发布需求 | v0.12 的 Windows/Linux smoke 不是发布认证 |
| REL-003 | 使用账号、云工程或多端同步 | 第一代本地闭环不依赖账号、云工程、上传媒体、多端同步或远程渲染；相关产品范围明确延期 | P2 | DEFERRED | 当前无登录门槛和虚假云入口；未来纳入前需独立隐私、同步和冲突需求 | 未来平台/云需求 | 若 AI 必须联网，只授权 AI 数据边界，不顺带建设云工程 |
| REL-004 | 与他人共同编辑 | 多人协作、评论、共享工程、权限和跨用户工作流延期，不作为第一代专业闭环替代条件 | P2 | DEFERRED | 当前 UI 不出现虚假协作入口；未来纳入时必须保持工程冲突和历史可审计 | 未来协作需求 | 专业 NLE 长期方向不等于本 R0 已决定协作模型 |
| REL-005 | 在移动设备继续编辑 | 移动端保留长期方向，但第一代不选择技术栈、不实现产品、不承诺复用 Qt | P2 | DEFERRED | 当前需求不为移动端预建 FFI/RPC/跨平台 UI 抽象 | 未来移动需求 | 复用平台无关契约而非桌面实现 |
| REL-006 | 逐步形成完整专业 NLE 能力 | 多轨、专业工具、工程内变速、多机位、监看、效果、图文、音频、色彩、资产、Sequence 和交付能力已经纳入长期产品方向，不因当前实现缺失而排除 | P2 | LOCKED | 每个能力族都有可追踪需求入口与诚实交付状态，未实现能力不伪装可用 | 第一代P0/P1专业领域详细需求基线已覆盖（见第9节）；真实实现仍待完成 | 第一代只锁定必要基础；P1/P2 深度和顺序须战略决策 |
| REL-007 | 使用插件或扩展能力 | 产品长期纳入受控插件、第三方效果或扩展边界，同时保护工程可移植性、确定性、安全和兼容性 | P2 | LOCKED | 缺失/禁用扩展时工程有明确降级或拒绝；插件不能成为未声明的工程真相 | [Interchange / Extensibility未来P2可评审稿](INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md)，不是正式基线 | SDK、沙箱、发现、版本和首个扩展面见 OPEN-041；当前不预建 API |
| REL-008 | 与行业工程格式互操作 | 产品长期纳入 OTIO、FCPXML、AAF、EDL 或经决定的行业格式交换；转换差异必须可报告 | P2 | LOCKED | 支持格式的导入/导出可验证保留项和损失项，不声称无法实现的无损兼容 | [Interchange / Extensibility未来P2可评审稿](INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md)，不是正式基线 | 首批格式、round-trip 目标与交付层级见 OPEN-041 |

## 5. 矩阵统计

统计以第 4 节每个 Requirement ID 为一条，不按表格单元格或验收场景重复计算。完成编辑后应由文档检查脚本或人工复核本节与矩阵一致。

| 维度 | 数量 |
| --- | ---: |
| Requirement ID 总数 | 122 |
| P0 | 77 |
| P1 | 32 |
| P2 | 13 |
| OUT | 0 |
| LOCKED | 114 |
| OPEN | 0 |
| DEFERRED | 8 |
| OUT（决策） | 0 |

第8节保留84个连续稳定产品决策ID，其中83项已锁定、1项仍待用户决定。决策登记可以细化行级`LOCKED`能力，不应与Requirement计数混淆。`CMD-004`与`VIS-004`自2026-08-24起为`DEFERRED`；`OPEN-011`与`OPEN-080`–`OPEN-083`的无障碍专属部分也不再构成当前实现或验收门。普通命令、现有快捷键、文本/IME安全、当前标签隔离和鼠标工作流仍由其他`LOCKED`要求拥有。当前没有行级`OPEN`或`OUT`：原先笼统排除的专业能力已按第一代、优先增强和长期层级重新登记；这不表示全部能力都是第一代P0。

## 6. 跨领域端到端验收场景

这些场景只固定产品结果，不规定内部对象、线程、timer 或模块实现。E2E-001 验证第一代专业手动编辑基础，E2E-007 验证 AI 结果进入同一专业可编辑工程，E2E-011 验证 AI 与手动双向反复迭代。第一代 AI-first 专业 NLE 必须同时通过三者；手动闭环不能替代 AI 路径，AI 演示也不能替代可靠的专业手动能力。

| 场景 | 用户路径 | 可观察通过条件 | 主要需求 |
| --- | --- | --- | --- |
| E2E-001 第一代专业手动编辑基础 | 创建工程 -> 导入、识别并选择多份真实素材 -> 在 Source Monitor 选取范围 -> 通过 Insert/Overwrite 建立多视频/音频轨 Timeline -> 使用 trim/blade/snapping/markers 等第一代工具 -> 基础音频与色彩检查 -> Program Monitor 精确预览 -> 保存重开 -> 导出 | 全程无需 AI 或命令行补齐；多轨、精确帧、历史、节目设置、监看和输出共享同一工程；失败保持原子且结果可重复；本场景不要求 P1 bins/组织能力，也不代表 AI-first 已完成 | NAV-001、DOC-001、DOC-002、DOC-003、MED-001、MED-002、MED-004、MED-005、MED-006、TL-001、TL-002、TL-003、TL-004、TL-005、TL-006、TL-009、TL-010、TL-012、SEQ-003、PRE-001、PRE-002、PRE-003、PRE-004、PRE-005、PRE-006、PRE-007、PRE-010、CAN-001、CAN-002、AUD-001、COL-001、EXP-001、PRO-001、PRO-002 |
| E2E-002 继续已有工程 | 打开 `.movix` -> 恢复素材、流选择、关联 A/V 和编辑结果 -> 继续编辑 -> 保存 | 工程内容完整，临时 UI/history 不伪装持久状态；新编辑可撤销 | DOC-002、DOC-008、SET-003、TL-001、TL-002、TL-003 |
| E2E-003 素材离线或变化 | 打开或编辑时发现媒体移动/变化 -> 明确提示 -> relink 成功、拒绝候选或安全退出 | 不静默回退或使用错误流；失败不修改工程；退出遵循 dirty 处理 | MED-007、MED-008、DOC-005、FB-002、FB-003 |
| E2E-004 关键任务失败 | Preview、Save 或 Export 分别制造可恢复失败 -> 查看影响 -> Retry、Save As、取消或返回 | 三类失败互不覆盖；状态、dirty、旧文件和已成功输出准确 | DOC-003、DOC-004、PRE-006、EXP-004、EXP-005、FB-001、FB-002、FB-003 |
| E2E-005 dirty 标签关闭与退出 | A、B 分别做持久修改 -> 关闭 A -> 再请求 Exit -> 在汇总列表逐标签 Save/Discard 或整体 Cancel | 关闭 A 只处理 A；Exit 汇总全部未关闭 dirty 标签；Save 失败标签保持打开，整体 Cancel 不导致其他标签被错误关闭 | DOC-005、DOC-012、CMD-001、FB-003 |
| E2E-006 活动期间仍响应 | 某标签 Preview buffering/playing 或 Export running/cancelling 时移动窗口、切换标签、编辑、保存、请求关闭或退出 | UI 不冻结；切换时旧 Preview 停声、暂停并保留位置；active Export 继续且归属发起标签，关闭时提供等待、协作取消或返回编辑，真实 terminal 前不谎报完成 | DOC-006、DOC-011、PRE-007、EXP-003、EXP-004、PERF-003 |
| E2E-007 AI 首稿进入专业工程 | 输入意图 -> 审阅并接受 AI 结果 -> 在专业 Timeline/Monitoring 中继续手动编辑 -> undo/redo -> 保存重开 -> 导出 | AI 结果进入同一 Core Project；可使用第一代专业手动能力继续编辑，历史边界可理解；无黑盒最终视频替代工程 | AI-001、AI-002、AI-003、AI-004、AI-005、AI-007、TL-001、TL-002、TL-003、TL-004、TL-005、TL-006、TL-009、TL-010、TL-012、PRE-001、PRE-002、PRE-003、PRE-004、PRE-005、PRE-006、PRE-007、PRE-010、DOC-003、EXP-001 |
| E2E-008 标签会话隔离 | 在 A 快速 seek 或启动异步操作，立即切到 B、关闭 A 或重开工程 -> 等待旧任务完成 | A 的 frame、错误、进度、缩略图或完成通知不会出现在 B；关闭标签后的结果也不会复活其界面 | NAV-004、NAV-005、NAV-006、FB-004、PRE-007、PERF-003 |
| E2E-009 多标签前台切换 | 同时打开 A、B -> 使 A dirty、B clean -> 在 A 播放或导出时切到 B -> 在 B 使用全局命令 | 两个标签状态独立；A Preview 停声并暂停在稳定位置，B 不接收 A 的 frame/error/thumbnail；A 的唯一 active Export 继续；全局命令只作用于 B | NAV-004、NAV-005、NAV-006、DOC-006、DOC-011、FB-004、PRE-007、EXP-003、EXP-004 |
| E2E-010 多标签关闭与重开 | 同时打开 A、B -> 再次打开 A 的同一路径 -> 关闭 A -> 汇总处理所有 dirty 标签并 Exit -> 重启并关闭最后标签 | 重复路径聚焦 A 且不新建可写会话；关闭 A 只处理 A；Exit 汇总且不丢失或误关工程；重启不自动恢复标签集合，只保留 Recent，关闭最后标签后回到 Welcome | NAV-001、NAV-002、DOC-002、DOC-005、DOC-012、SET-001、OPEN-018、OPEN-019、OPEN-023 |
| E2E-011 AI 与手动双向迭代 | 手动建立或修改 Timeline -> 向 AI 提出局部或全局意图 -> 审阅候选 -> 接受、拒绝或局部接受 -> 手动继续修改 -> 再次调用 AI -> Undo/Redo -> 保存重开 -> Preview -> Export | 始终是同一 Core Project；AI 与手动可交替；未确认或 stale 结果不覆盖工程；历史边界可理解；请求和结果严格归属原标签；不以黑盒最终视频代替工程 | AI-001、AI-002、AI-003、AI-004、AI-005、AI-007、AI-008、AI-009、AI-010、TL-001、TL-002、TL-003、TL-004、TL-005、TL-006、TL-009、TL-010、TL-012、DOC-003、PRE-001、PRE-002、PRE-003、PRE-004、PRE-005、PRE-006、PRE-007、PRE-010、EXP-001、FB-004、PRO-001、PRO-002 |

## 7. 当前来源冲突与产品缺口

1. **新的长期产品身份替代旧轻量定位。** 从本次 R0 起，Movix 是 AI-first 专业 NLE，不再以“普通创作者唯一首要用户”“只做少量修正”或“不扩张专业 NLE”作为当前产品边界。`MOVIX_V2_PORTABILITY_STRATEGY.md` 与 `MOVIX_V2_V0_12_PLAN.md` 仍含这些旧方向；它们可继续解释已确认历史阶段和当前实现包络，但不能静默覆盖新的 Product 决定，也不得在本任务中被改写来掩盖冲突。
2. **当前 Core 与 Project JSON 只覆盖有限 Timeline 语义。** 现有模型尚无完整多 Sequence、专业节目设置、工程内变速/time remapping、多机位、效果/关键帧、标题字幕、混音自动化、色彩、资产 bins 或扩展数据模型。Core Project 仍是唯一工程真相；专业模型必须经后续 Product、Architecture 与 Contract 设计扩展，不能由 UI metadata 或导出黑盒代替。
3. **当前 editing 只覆盖有限关联 A/V 操作。** move、trim、split、delete 与 undo/redo 是可靠技术基础，但不能等同于 insert/overwrite、ripple/roll/slip/slide、snapping、markers、track/sync lock、link/unlink/group、工程内变速、多机位、多轨目标、专业工具模式或 AI/手动统一历史已经完成。
4. **当前 Preview/Export 只覆盖硬切和有限节目语义。** 现有 Program Preview、受限画布与 MP4 导出不等于 source/program monitoring、多轨合成、工程内变速、多机位监看、效果、音频混音、色彩管理、专业交付预设或队列。完整、可 seek Preview 已纳入 P0；暂停草案曾采用只读禁用 seek 的方向，仍不是当前真实来源。
5. **多工程标签页决定与当前桌面架构存在明确冲突。** 第一代已锁定同一产品主窗口支持多个独立工程标签，但当前实现和 Qt Product Shell 仍以单活动 `DocumentSession`、New/Open 替换、单 runtime provider 和单页面结构为基础。现有 `DocumentSession` 是单工程技术基础；后续架构任务决定每标签实例、workspace owner 包装或其他组合方式，本产品需求不预先选择。
6. **AI-first 与当前流程存在双向能力缺口。** 现有 Compiler/Simple Plan 只是技术基础，既不构成第一代 AI 入口，也没有覆盖手动工程再次交给 AI、局部作用范围、局部接受、并发冲突、stale 候选和多标签隔离。在 E2E-007 与 E2E-011 通过前，不能以手动闭环或单次 AI demo 宣称 AI-first 完成。
7. **Media 与专业资产工作流不完整。** probe/binding/import 已有底层基础，正式 Media Import 的选择、Stream 确认、baseline、history/save-reopen 与失败恢复闭环已接入 Editor；bins、搜索、元数据解释、offline/relink、proxy/cache、后台分析和大工程可见状态仍无完整产品与数据模型。
8. **v0.12 计划和当前 Product Shell 仍是轻量、单活动工程包络。** v0.12 当前计划可继续安排已授权技术批次，却不能替代专业领域需求、重新决定 P0/P1/P2 或直接成为新的 composition 方案。其当前固定布局、单页面、有限工具和 v0.12 非目标均须在后续计划/架构任务中显式评审。
9. **Export/Canvas foundation 不等于专业交付完成。** v0.11 与私有 Canvas/Export foundation 有真实证据，但 Canvas 尚为会话态，真实 composition 未完成，且专业节目设置、可重复输出、预设、队列和多标签任务政策仍缺少产品与契约设计。
10. **发布与开发兼容必须分开。** Windows/Linux 开发 smoke、PyAV/PySide6 wheel 和 reference/candidate provider 不等于 installer、正式支持或分发批准；专业产品身份也不自动批准当前 runtime 分发。

仍然共同有效的边界包括 desktop-first、每个标签一个 Core Project、精确时间与物理流、失败原子性、本地工程/媒体/输出基础和发布延期。专业 NLE 与多标签的新承诺会要求多个独立 Architecture/Contract 工作，但 R0 只登记冲突，不选择模型、模块、对象图或实施顺序。暂停中的 E2b2d2c3f1 不适合作为新的 composition 方案，不得恢复、修补或标记完成。

## 8. 产品决策登记

本节连续保留`OPEN-001`–`OPEN-084`的稳定ID，不因决定完成而删除或重编号。当前共84项：已锁定83项，待用户决定1项。这里的决策状态独立于第4节Requirement行级`LOCKED / OPEN / DEFERRED / OUT`状态。

### 8.1 已锁定决策

| 决策 ID | 已锁定结果 | 影响需求 | 详细来源 |
| --- | --- | --- | --- |
| OPEN-001 | 方案C：组合式AI意图入口，自然语言与持续可见的结构化scope/约束摘要双向一致；冲突、含糊和不支持项在提交前解决，文本焦点不触发Timeline/transport/全局快捷操作 | AI-001、AI-002 | [AI Editing §3、§16.1](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-002 | 方案C：本地/云端混合执行与数据分级授权；本地完成可行步骤，云端只接收用户明确授权的最小必要数据，各数据类别授权不得互相扩张 | AI-007、PRI-001 | [AI Editing §12、§16.1](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-003 | 方案B：隔离候选以依赖闭合变化组作为Partial Accept最小可理解单位；缺少依赖时明确补齐或拒绝，不产生非法部分提交 | AI-002、AI-003 | [AI Editing §7–§8、§16.1](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-004 | 方案A：每次实际Accept动作形成一个Project历史事务；Accept All一个事务，每次成功Partial Accept一个事务，仅调整候选选择不产生历史 | AI-005 | [AI Editing §8、§10、§16.1](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-005 | 方案T-B + A-A：Program playing seek与scrub release保持原播放意图；Source seek/scrub后暂停；P0两者scrub静音，audio jog/scrub留给未来P1增量 | PRE-001、TL-004、TL-005 | [Preview / Monitoring §5、§18.1](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-006 | 方案A：Program最后节目帧Next到EOS，EOS Next可进入结束后节目帧网格；Source最后实际帧Next到source end，Previous返回最后实际帧；边界不伪造帧 | PRE-004 | [Preview / Monitoring §6、§18.2](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-007 | 方案A：连续时间密度；pointer、可见playhead、viewport center分级锚定；P0提供Fit Sequence与Fit Selection | TL-006 | [Timeline / Editing §7](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-008 | 方案B：Media使用稳定、确定、revision-aware代表图；Timeline filmstrip随可见范围、zoom和trim按source mapping重采样 | TL-007、MED-005 | [Media / Asset Management §11、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-009 | 方案A：保守可证明同源，不能证明不静默合并；第一代提供与Relink分离的显式原子Replace | MED-003、MED-007、MED-008 | [Media / Asset Management §9、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-010 | 方案A：失败任务并列显示“重试原任务”和“按当前工程新建导出”，执行前展示冻结版本与当前版本差异；原目标旧版本是Retry，当前工程建立新任务 | EXP-005 | [Export / Delivery §7、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-011 | 历史复合锁定B/A保留为重开材料。自2026-08-24起，关键控件可访问语义、关键P0路径真实读屏、键盘替代主链和 NVDA/Narrator 验收均为`DEFERRED`；既有普通命令、快捷键和文本/IME 安全不因此删除。唯一重开条件是用户明确要求无障碍需求；正式 OS 支持矩阵仍由 REL-002 拥有 | CMD-004、VIS-004 | [Commands / Keyboard / Accessibility §2.2](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| OPEN-012 | 006A：REOPEN `OPEN-012`；SUPERSEDE 旧M/R双档，仅保留M档公开基线；`OPEN-012-S`的A基础专业规模（约3标签、250 Asset、60分钟Sequence、1500 Clip、8V/16A/4 Title/4 Caption及原媒体外至少150GiB任务空间）继续为软建议；旧响应档、固定设备/数值SLA与C4 campaign门均撤销 | PERF-001、PERF-002、PERF-003 | [Performance / Proxy / Cache §15.1–§15.3](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-013 | 复合锁定C-B / R-B / L-B：首次dirty后2分钟、持续dirty每5分钟形成usable候选；重要持久修改安静30秒后可提前形成，普通成功候选至少间隔2分钟，失焦/休眠前存在未覆盖修改且距上次成功至少60秒时可尽力补拍；每工程8个、全局80个、30天、2GiB、安全空闲`max(10GiB, 5%)`；Save/Save As后只留最新已覆盖候选7天，clean Close归安全副本，Discard明确选择删除或保留7天 | DOC-009、SET-002 | [Recovery / Diagnostics §5、§7.1–§7.3](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) |
| OPEN-014 | 复合锁定S-B / P-B：日志单文件10MiB、活动加历史总量200MiB、最长30天、最多20个历史，单文件上限或新会话轮转；默认日志与Copy摘要使用会话稳定别名，媒体为扩展名加别名、输出为脱敏basename，用户目录和完整父路径隐藏，本地Details风险说明后可主动展开完整路径与已安全过滤的受限错误，凭据/token/secrets始终剔除 | DIA-003、DIA-004、PRI-001 | [Recovery / Diagnostics §6、§7.4–§7.5](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) |
| OPEN-015 | 方案A：首次P1只移除未被任何持久对象引用的Asset；已引用时拒绝并定位，不级联删除Clip | MED-009 | [Media / Asset Management §13.1、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-016 | 方案B：首次P1提供标准增强解释，包括约束对应、结构依据、可定位引用和降级说明；不展示chain-of-thought，解释与Project/候选/scope/证据一致 | AI-006 | [AI Editing §13、§15、§16.1](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-017 | PRE-008锁定D-A + S-A：首次P1交付应用级共享Preview volume/mute；PRE-009速度、Loop、Fullscreen均锁定方案A | PRE-008、PRE-009 | [Preview / Monitoring §15、§18.3](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-018 | 重复规范路径时聚焦已有标签，不创建第二个可写会话；Save As 命中另一已打开标签时拒绝并提供聚焦 | NAV-002、DOC-002 | [Workspace / Project §4.3、§4.5、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-019 | Exit 使用汇总列表并允许逐标签 Save/Discard，整体可以 Cancel；失败标签保持打开 | DOC-012 | [Workspace / Project §7.2、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-020 | 切换标签时旧 Preview 立即停止声音、暂停并保留最近稳定位置，切回后可以继续 | NAV-005、DOC-006、PRE-003、PRE-007 | [Workspace / Project §7.1、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-021 | 后台 media/thumbnail 有界继续且当前标签优先；资源压力时允许暂停或丢弃可重建结果，并诚实显示状态和恢复方式 | NAV-005、MED-005、PERF-003 | [Workspace / Project §9.1、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-022 | 第一代全应用最多一个 active Export；切换标签后继续运行并保持原标签归属，P1 队列或多任务另行设计 | NAV-005、DOC-011、EXP-003、EXP-004 | [Workspace / Project §7.1、§9.1、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-023 | 第一代重启只保留 Recent Projects，不自动恢复上次标签集合；recovery 继续作为独立机制 | NAV-001、DOC-007、SET-001 | [Workspace / Project §8、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-024 | 第一代采用软建议，不设标签硬上限；在`OPEN-012-S` A基础专业建议规模下约同时打开3个标签，超出仍可继续，产品须说明具体影响和可采取动作，不自动关闭标签或丢弃dirty工程 | NAV-004、PERF-002 | [Workspace / Project §9.1、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) + [Performance / Proxy / Cache §15.2](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-025 | 第一代不支持跨标签复制或拖放 Asset、Clip、Timeline/Sequence；标签排序拖动不受影响 | NAV-004、NAV-006、TL-001、MED-006 | [Workspace / Project §9.2、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-026 | 关闭 active Export 所属标签时提供等待完成后关闭、协作取消后关闭、返回编辑；真实 terminal 前不得谎报完成 | DOC-011、DOC-012、EXP-003、EXP-004 | [Workspace / Project §7.1、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-027 | 首次 P1 专业 Workspace 采用受控 Dock 与内置工作区预设，不承诺任意多窗口 topology | WS-001 | [Workspace / Project §10.2、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-028 | 方案B：首次P1采用受控层级bins、常用搜索/筛选/排序和受控metadata，不预建通用资产数据库 | MED-010、MED-011 | [Media / Asset Management §13.2、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-029 | 方案A：固定轨类型的专业多轨基础，支持任意轨道管理、多target、逐源patch、track lock、sync lock及基础可见/可听控制 | TL-009、AUD-001 | [Timeline / Editing §4、§13](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-030 | 方案L-B + O-B：P0响应式双Monitor；首次P1交付Program safe areas、双Monitor zoom/Fit/100% pixel、channel与扩展timecode，scopes仍服从OPEN-037 | PRE-004、PRE-010、PRE-011 | [Preview / Monitoring §3、§15、§17、§18.4](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-031 | 方案B：P0采用专业基础编辑，锁定source range消费、sync-lock Insert、多选/框选、snapping与名称/颜色sequence marker；2026-09-22增量扩入Source/Record In-Out与三点/四点编辑（TE-REQ-090–094） | TL-001、TL-010、TL-012 | [Timeline / Editing §5、§8–§9](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-032 | 首次P1提供Cross Dissolve、Fade From Color、Fade To Color；Fade默认黑色并可选其他纯色。Cross Dissolve默认切点居中且可选切点前/后，显示时长、两侧handles和最大合法时长；handles不足时阻止并提示缩短或重新trim，不自动缩短、重复、冻结、移动Clip、改变节目时长或创建audio crossfade。move/trim会破坏既有transition时普通编辑先阻止并定位受影响transition、原因及相关Clip/handle；只有用户查看删除对象与结构编辑摘要后明确选择“删除转场后继续”，才以一个原子、可撤销事务删除transition并完成编辑，取消/失败/stale时transition、Clip、history和dirty全部不变。单侧Fade不冒充两素材Cross Dissolve | FX-001 | [Effects / Compositing / Keyframes §6、§18.1](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) |
| OPEN-033 | 首次P1每个Video Clip固定只有一组Transform（position、scale、rotation）和一份Clip Opacity；只有crop、blur、sharpen是可添加、删除、disable、reset和重排的effect stack entry，固定处理顺序为“有序stack -> Transform -> Clip Opacity与blend mode compositing”，不得建立第二份同义Transform或Opacity。Track层级支持Normal、Multiply、Screen、Overlay；每个blur/sharpen最多一个静态rectangle/ellipse mask并支持position/size/feather/invert。Reset Blur/Sharpen只重置effect参数并明确保留关联Mask；Reset Mask只重置Mask参数并保留identity与形状类型；Delete Mask只移除Mask；Delete Effect才在同一事务删除关联Mask。节点/分支图、Track/Sequence master effect、完整blend库、风格化大库、自由mask、多mask运算、跟踪和mask动画延期，Color/Audio/Titles owner保持独立 | FX-002 | [Effects / Compositing / Keyframes §7–§9、§18.2](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) |
| OPEN-034 | 首次P1只有Transform.position、Transform.scale、Transform.rotation和Clip Opacity可添加Clip-local精确keyframe，支持Hold、Linear、Ease In、Ease Out、Ease In Out；Inspector提供Add/Delete/Previous/Next，Timeline提供简单lane和单点移动；move跟随、trim隐藏并可恢复，split后左右每个对应节目帧都与未split前结果相同，delete/Undo完整，copy/duplicate复制内容并使用新identity。Reset单个动画参数、Transform或Clip Opacity须确认后以原子事务恢复默认并删除对应范围keyframe。其他参数、mask、blend、enable/disable、Color、文本/枚举/资源不可动画，曲线/Bézier/速度图/手柄/批量缩放/属性选择性粘贴延期 | FX-003 | [Effects / Compositing / Keyframes §10–§12、§18.3](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) |
| OPEN-035 | 首次P1提供普通多行Title、一种灵活双行Lower Third和基础静态rectangle/ellipse/solid background；使用可叠放独立Title/Graphics Track并支持自身固定Fade In/Out，但不是Video effect或R1h keyframe。Caption使用多语言专用Track、同轨不重叠cue和一条明确主要轨；支持手工创建、SRT隔离候选修正后原子导入、列表/Timeline编辑与批量检查、Track统一样式、Burn-in和只含文本/时间的SRT sidecar。缺失字体/字形只允许持续警告fallback受限预览，可靠Burn-in阻止，明确字体替换才持久可撤销。花字库、模板、滚动字幕、外部Logo/图片、Title keyframes、多轨字幕同屏、其他字幕格式、自动转写完成条件和embedded captions延期；AI以后只能产生可审阅候选 | TIT-001、TIT-002 | [Titles / Graphics / Captions §14](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) |
| OPEN-036 | 方案B：P0采用受控专业基础，提供Clip/Track level、Clip/Track mute、加法Track multi-solo且mute优先、每条Audio Track meter与一个master/program meter且无Clip meter，基础channel control服从OPEN-068，并纳入Project mix、统一历史、dirty、保存重开、stale、多标签及Preview/Export一致性；首次P1完成目标为Clip/Track pan、简单Clip头尾fades、一层受控submix、Track level/pan automation及小型内置纠正类audio effect stack | AUD-001、AUD-002 | [Audio / Mixing §13–§15](AUDIO_MIXING_REQUIREMENTS_V0_1.md) |
| OPEN-037 | 第一代统一采用受控SDR / BT.709节目色彩目标；完整受支持metadata可形成明确解释，missing须由用户绑定准确标签、Asset/Stream、media revision与fresh observation后确认；颜色解释未就绪、conflict、unknown、unsupported或stale时，Source只允许持续明确警告下的受限查看且不得显示为颜色可靠，可靠Program Preview与Export均阻塞，不得用旧frame/cache、默认BT.709、扩展名、分辨率或观感fallback；Program Preview与Export共享同一节目色彩意图，monitor-only辅助、bypass与scopes不入Project/Export；首次P1只对单个Video Clip提供静态曝光、对比度、手动色温、手动色调、饱和度、reset与临时bypass，不含Track、Sequence master、跨Clip批量、keyframe/automation或高级调色；waveform、RGB Parade与vectorscope只测当前fresh Program节目画面，包含节目色彩意图和已交付Clip校色结果并排除monitor overlay，不提供测量目标切换；第一代和首次P1均无LUT，受控LUT、HDR、广色域、曲线、色轮、节点/图层、二级校色、遮罩、跟踪及高级调色进入P2；基于画面取样的白平衡辅助与非Program测量对象只登记为版本未定的后续增量 | COL-001、COL-002、COL-003、PRE-011 | [Color Management / Grading §14](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-038 | 方案B：首次P1采用cache管理、用户控制proxy和有限background analysis；stale不使用，Export默认要求原媒体 | MED-011、PERF-004 | [Media / Asset Management §13.3、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-039 | New 时显式选择并保存第一代唯一 Sequence 的节目设置；唯一 Sequence 自动成为当前节目，session-only Canvas 不得作为最终产品真相 | SEQ-003、CAN-001 | [Workspace / Project §4.1、§6.3、§11](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) |
| OPEN-040 | 方案A：首次P1采用受控用途起步，覆盖本地审阅/分享、高质量本地母版和字幕交付，提供内置/用户preset、受控参数、单任务详细report及可见等待队列；通用命名版本工作台和高级跨工程批次作为后续P1增量 | EXP-007、EXP-008、PRO-002 | [Export / Delivery §8、§10、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-042 | 方案B：使用专业影响面板显示scope、baseline、对象/时间变化、依赖、stale差异和历史单位，并与Timeline/Media定位联动；不暴露内部schema或把隔离候选伪装为主Timeline内容 | AI-003、AI-004、AI-005、AI-008、AI-009、AI-010 | [AI Editing §5、§7–§10、§16.1](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-043 | 方案B：首次P1交付ripple trim与roll，slip/slide作为后续P1增量 | TL-011 | [Timeline / Editing §14.1](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-044 | 方案B：P1交付可生产的多Sequence集合，P2优先支持可审计nested Sequence | SEQ-001、SEQ-002 | [Timeline / Editing §14.2](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-045 | 方案B：首次P1支持恒定慢/快、reverse、freeze，speed ramp/time remapping作为后续P1增量 | TL-013 | [Timeline / Editing §14.3](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-046 | 方案B：首次P2 Media素材准备支持timecode、音频、手动offset及角度组织；监看、切换、切点、精修和输出归Timeline/Preview | MC-001 | [Media / Asset Management §13.4、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-047 | 方案B：用户明确确认的有效集合整体原子Import；失败/排除项不进入集合，禁止partial commit | MED-002、FB-003 | [Media / Asset Management §7.5、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-048 | 方案B：Import形成独立、可撤销、可重做的Project事务；Redo恢复相同Asset identity和持久Stream结果 | MED-001、DOC-003、TL-009 | [Media / Asset Management §7.6、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-049 | 方案B：Asset保留全部受支持Stream，并持久区分用户已确认/默认使用集合 | MED-004、SET-003 | [Media / Asset Management §8、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-050 | 方案A：工程目录内媒体使用project-relative URI，目录外使用绝对本地URI；relative只按工程目录解析 | DOC-004、MED-007、SET-003 | [Media / Asset Management §9.6、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-051 | **SUPERSEDED**：旧方案把baseline与首次消费准入绑定，并与OPEN-053的Accept事务组成恢复路线 | MED-003、MED-007、MED-008、SET-003、PRO-001 | 由`OPEN-051-R`唯一替代；旧决定不得继续指导实现 |
| OPEN-052 | 方案C：既有及已引用Asset可严格原子重选Stream；只有全部引用合法时成功且绝不fallback | MED-004、MED-006、PRO-001 | [Media / Asset Management §8.4、§9.5、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-053 | **SUPERSEDED**：旧方案阻止无baseline的Add/Program Preview/Export并要求独立Accept事务 | MED-003、MED-006、MED-007、MED-008、PRE-010、SET-003、PRO-001 | 由`OPEN-053-R`唯一替代；Accept Current Media产品路线删除 |
| OPEN-051-R | 方案R：工程baseline可空；非空baseline只用于检测后续变化，`None`始终显示unverified；observation/Recheck/Relink不得建立或重置内容、revision、stream预期 | MED-003、MED-007、MED-008、SET-003、PRO-001 | **Accepted**；[Media / Asset Management §5–§6、§9、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-053-R | 方案R：无baseline不是首次消费阻塞项；fresh完整observation、严格binding及当前consumer能力满足时允许Source、Add、Program Preview和Export，仍持续标识unverified；不提供Accept Current Media命令、Panel动作或Project事务 | MED-003、MED-006、MED-007、MED-008、PRE-010、SET-003、PRO-001 | **Accepted**；[Media / Asset Management §6.5、§12、§15](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) |
| OPEN-054 | 方案C：P0每标签采用焦点无关的单一线性用户历史，P1增加可视历史面板但Undo/Redo顺序不变 | TL-002、MED-001、DOC-003、AI-005 | [Timeline / Editing §10](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-055 | 方案A：P1支持当前工程、当前Sequence内Clip copy/paste/duplicate；linked companion共同复制，paste使用合法target/playhead，结果获新identity，每次paste/duplicate原子可撤销 | TL-008 | [Timeline / Editing §14.4](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-056 | 区分节目内容结束时间与Timeline可导航范围；尾部marker保留绝对时间但不延长节目、不制造输出或阻止缩短内容 | TL-004、TL-005、TL-012、PRE-005 | [Timeline / Editing §3、§9](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-057 | 方案A：启动一个Monitor播放时，另一个立即停声并暂停在最近稳定位置；只有目标Monitor发声，各自位置/range/稳定结果继续保留 | PRE-003、PRE-007、PRE-010 | [Preview / Monitoring §3、§18.5](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-058 | 方案B：Source range按每标签、精确Asset + Stream组合保存；兼容且baseline不变的Relink保留，Replace/重选/changed/不兼容清除并提示 | PRE-010、MED-007、MED-008 | [Preview / Monitoring §7、§18.6](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-059 | 方案A：持久编辑前playing则在fresh节目准备后继续，必要时先buffering；paused保持暂停，旧结果不回流，拒绝不改变transport | PRE-007、TL-004、TL-005 | [Preview / Monitoring §11、§18.7](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-060 | 方案A：audio device失败先停声并持续显示错误；用户明确操作后才可visual-only，Retry设备与visual-only分离，不自动静音伪装成功 | PRE-002、PRE-006 | [Preview / Monitoring §12、§18.8](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) |
| OPEN-061 | 方案B：第一代采用受控节目结构action family，覆盖可编辑hard-cut多轨首稿、明确scope内Append/Insert/Overwrite、基础move/双向trim/blade/delete、marker及已交付多轨控制 | AI-002、AI-004、TL-009、TL-010、TL-012 | [AI Editing §4、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-062 | 方案A：第一代全应用最多一个active AI生成/应用任务，其他标签请求进入有界、可观察、可取消且保持原标签/Project/scope/授权归属的队列 | AI-010、PERF-003 | [AI Editing §11、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-063 | 方案A：running/candidate标签关闭时提供取消或本地放弃后关闭、返回编辑；applying等待原子终态，Exit汇总处理且不建立无标签候选 | AI-010、DOC-005、DOC-012 | [AI Editing §11、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-064 | 方案A：P0提供明确隔离的候选Preview，与Project、主Program Preview、Save、Export和Project history隔离 | AI-002、AI-003、PRE-001、EXP-001 | [AI Editing §7、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-065 | 方案A：候选只在当前应用会话和原标签内保留；关闭原标签或退出应用后丢弃，不进入Project、Project JSON、recovery或跨重启缓存 | AI-002、AI-003、AI-010 | [AI Editing §7、§11、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-066 | 方案A：P0不进行stale rebase；stale候选不能应用，只能放弃或基于当前Project重新生成，未来受控rebase须作为独立P1增量评审 | AI-009 | [AI Editing §9、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-067 | 方案C：渐进式媒体上下文；本地建立准确身份/时间的紧凑初始上下文，默认不上传完整原媒体，按需取得授权准确帧/短代理并在精确切点前重新取证 | AI-007、MED-005、PRE-010、PRI-001 | [AI Editing §12.3–§12.4、§16.2](AI_EDITING_REQUIREMENTS_V0_1.md) |
| OPEN-068 | 方案B：P0节目音频layout为stereo；known mono居中、known stereo保持L/R，用户可显式选择一个Source channel送到左右两侧、选择左/右声道或交换L/R；多声道只允许明确选取受支持channel进入stereo，禁止隐式fallback、通用matrix与自动通用downmix；channel intent持久、可撤销、不改变Media observation/binding且Preview/Export一致，unknown/conflicting/unsupported无法形成明确mapping时阻塞并解释 | AUD-001 | [Audio / Mixing §8、§15.1](AUDIO_MIXING_REQUIREMENTS_V0_1.md) |
| OPEN-069 | 方案B：首次P1正向恒定慢/快使linked audio时长匹配变速后的节目时长并默认保持原音高；reverse与freeze区间采用持久节目静音政策而非decode/device错误，Preview/Export一致；无法产生受支持结果时明确失败；reverse audio、varispeed、可选pitch policy及speed ramp/time remapping音频闭环延后 | TL-013、AUD-002 | [Audio / Mixing §13.2、§15.2](AUDIO_MIXING_REQUIREMENTS_V0_1.md) |
| OPEN-070 | 方案B：首次P1多文件逐文件原子并允许明确部分成功；每项独立完整、验证和安全发布，失败不回滚其他成功项，总任务与report逐项显示published/failed/cancelled/not attempted且不冒充完整成功 | EXP-007、EXP-008、PRO-002 | [Export / Delivery §9、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-071 | 方案A：未完成Delivery队列仅存在于当前应用会话；正常Exit明确处理queued/active任务，重启后队列为空，不恢复请求/执行或伪造中断任务卡 | EXP-008 | [Export / Delivery §10、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-072 | 方案A：首次P1支持当前Sequence的一组精确In/Out，提交前显示起止、时长和范围身份，非法/空/越界阻止；不从selection等猜测，不提供多个命名范围或批量范围导出 | EXP-001 | [Export / Delivery §6、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-073 | 方案C：应用跨重启保留有界近期终态任务摘要，完整report由用户显式保存；摘要与完整report分开，未保存详情按公开有限政策清理，默认不上传 | EXP-008、PRO-002 | [Export / Delivery §11、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-074 | 方案B：失败任务旧冻结请求仍完整有效时允许“以此版本导出到新目标”；完整preflight、确认新目标并建立新请求/任务，不冒充Retry、不读取当前工程新值 | EXP-005 | [Export / Delivery §7、§15](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) |
| OPEN-075 | 方案B：产品根据分辨率、codec复杂度、掉帧或资源压力提出非阻塞proxy建议，显示对象和预计空间；用户确认后才生成，“优先proxy”只在结果fresh、完整、有效时自动用于Preview，不静默生成、不制造任务风暴或dirty | PERF-004、MED-011 | [Performance / Proxy / Cache §9、§15.4](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-076 | 方案B：普通可重建cache默认预算为卷容量10%，下限50GiB、上限300GiB；安全空闲为50GiB与卷容量10%较大者，只自动清理普通可重建cache，proxy默认由用户管理；预算下限不预分配，安全余量不足时新增量可为零 | PERF-004 | [Performance / Proxy / Cache §10、§15.5](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-077 | 方案A：固定前台优先，顺序为Project mutation/Save publication/Cancel/Close安全状态和当前输入、当前Preview/Timeline、已确认active任务最低可观察前进、当前标签可重建派生、后台标签可重建派生；后台不得永久饥饿，不预选调度实现 | PERF-003、PERF-004 | [Performance / Proxy / Cache §8、§15.6](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-078 | 方案A：首次P1只包含已有明确消费者的Media代表图、Timeline waveform/filmstrip、当前Program scopes及AI明确请求的有界contact sheet/准确帧/短范围上下文；消费者须有已审核用途和真实入口，不建立通用scene/转写/OCR/embedding或全媒体自动分析 | PERF-004、MED-011、AI-007 | [Performance / Proxy / Cache §11、§15.7](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-079 | 方案A：近期终态摘要最多20项且最长30天，任一边界先到即清理，用户可手动清除；不删除显式保存完整report、不恢复未完成队列、不改变recovery或日志政策 | EXP-008、PRO-002 | [Performance / Proxy / Cache §10、§15.8](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) |
| OPEN-080 | 历史方案B保留；`006N`将新快捷键定制、为无障碍新增映射及对应冲突验收标记为`DEFERRED`。现有普通快捷键保持原identity和行为；profile导入/导出及多套映射继续延期 | CMD-002、CMD-004 | [Commands / Keyboard / Accessibility §2.2、§15.3](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| OPEN-081 | 历史方案B保留；固定Panel/Monitor聚焦命令、Tab/复合区域的无鼠标导航验收为`DEFERRED`。当前标签隔离和已有鼠标路径不变 | NAV-005、NAV-006、CMD-002、CMD-004 | [Commands / Keyboard / Accessibility §2.2、§15.4](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| OPEN-082 | 历史方案B保留；Timeline键盘等价、专门keyboard trim/focus及相关验收为`DEFERRED`。pointer hit、selection、link与editing原子性继续由既有owner拥有 | TL-001、TL-006、TL-009、TL-012、CMD-004 | [Commands / Keyboard / Accessibility §2.2、§15.5](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| OPEN-083 | 历史方案B保留；非颜色合规、meter/scope辅助摘要、High Contrast及视觉替代验收为`DEFERRED`。不承诺完整画布、waveform或scope非视觉探索，数值语义仍由Audio/Color后续Product/Contract拥有 | AUD-001、COL-002、VIS-002、VIS-004 | [Commands / Keyboard / Accessibility §2.2、§15.6](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) |
| OPEN-084 | 方案A：首版只提供本地只读Diagnostics、Copy Diagnostic Summary和Open Log Folder；不提供Save/Send Diagnostic Package、自动崩溃报告、自动日志上传或遥测，未来诊断包须独立评审内容、脱敏、原子本地保存、保留和分享边界 | DIA-001、DIA-002、DIA-003、PRI-001 | [Recovery / Diagnostics §6.1、§7.6](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) |

### 8.2 待用户决策

当前待决集合仅为`OPEN-041`。

| 决策 ID | 需要决定的问题 | 影响需求 |
| --- | --- | --- |
| OPEN-041 | 首批行业交换格式和插件/扩展面是什么；round-trip、降级、版本、安全与兼容目标如何分层？ | REL-007、REL-008 |

## 9. 后续详细需求文档应回答的问题

本节定义产品需求领域及文档路由，不提供任务提示词、不授权实现，也不规定文档合并方式或实施顺序。第一代P0/P1详细产品需求阶段已经收口：R1a～R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics均已形成通过战略审核的详细产品需求基线。Interchange / Extensibility仅建立未来P2可评审稿，尚未审核为正式基线；Release / Platform、Account / Cloud Project / Sync、Collaboration与Mobile继续延期，不建立详细需求。

| 领域 | 后续详细需求至少回答 |
| --- | --- |
| [Workspace / Project](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | 当前已审核详细产品需求基线；覆盖多标签、专业 workspace、Sequence/节目设置、持久与瞬时状态、dirty/recovery、跨标签操作以及每个 Project 的真相与隔离边界 |
| [Media / Asset Management](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | 详细产品需求基线已于2026-07-24通过战略审核，13项Media产品决策保持锁定；覆盖Import事务与Project Undo/Redo、Stream确认与重选、revision baseline、无baseline消费/接受、Media Panel、重复/变化、offline/Relink/Replace、URI/Save As、代表缩略图、Add交接、P1/P2资产能力及多标签任务隔离 |
| [Timeline / Editing](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | R1c详细产品需求基线已于2026-07-24通过战略审核，九项Timeline产品决定保持锁定；覆盖多轨、目标/patch、track/sync lock、专业基础编辑、zoom、统一历史、同工程复制、Sequence尾部与P1/P2分层；审核不授权实现 |
| [Preview / Source and Program Monitoring](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | R1d详细产品需求基线已于2026-07-24通过战略审核，八项产品决定保持锁定；覆盖Source/Program区分、source range、timecode、逐帧、seek/scrub、transport、overlays、多机位监看、gap/EOS/error、多标签切换及与Timeline/Export一致性 |
| [Effects / Compositing / Keyframes](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) | R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。覆盖三种首批transition与handles、每Clip唯一Transform/Opacity、crop/blur/sharpen有序stack、固定处理顺序、Track层级合成与四种blend mode、blur/sharpen静态几何mask、四类Clip-local keyframe参数、五种插值、基础Inspector/Timeline编辑、transition原子恢复、Effect/Mask reset与delete边界、split逐帧不变、错误及Preview/Export一致性；不授权实现 |
| [Titles / Graphics / Captions](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) | R1i Titles / Graphics / Captions详细产品需求基线已于2026-07-25通过战略审核，OPEN-035保持锁定；覆盖普通Title、双行Lower Third、基础Graphic、自身Fade、独立图文轨、多语言Caption Track、SRT候选、cue编辑/检查、统一样式、Burn-in/SRT sidecar、字体fallback、花字与AI边界；审核只建立Product / Requirements基线且不授权实现 |
| [Audio / Mixing](AUDIO_MIXING_REQUIREMENTS_V0_1.md) | R1f Audio / Mixing详细产品需求基线已于2026-07-25通过战略审核；覆盖Source Media/Project Mix/Preview Monitoring/Export四类边界，P0 clip/track level、mute/solo、Track/master metering、stereo显式channel mapping、统一历史、stale、多标签与Preview/Export一致性，以及P1/P2 pan、routing、automation、effects、loudness、变速、多机位和AI边界；`OPEN-036`、`OPEN-068`、`OPEN-069`三项Audio产品决定保持锁定 |
| [Color Management / Grading](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) | R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定；覆盖第一代SDR / BT.709输入解释、missing确认、不可信颜色下Source受限警告查看与可靠Program/Export阻塞、统一program color intent、history/dirty/save/stale/多标签、首次P1单Video Clip手动静态基础校色与Program-only三种scopes，以及P2 LUT/HDR/广色域/高级调色边界；不授权实现 |
| [Export / Delivery](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，OPEN-010、OPEN-040与OPEN-070～OPEN-074保持锁定；覆盖冻结本地成片、显式In/Out、目标与覆盖、状态/取消/逐项原子发布、Retry/当前工程新建/旧版本新目标、受控用途preset、Burn-in/SRT、当前会话等待队列、近期摘要/显式保存report、可重复性、错误恢复及跨领域交接；不授权实现 |
| [Interchange / Extensibility](INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md) | 未来P2详细产品需求可评审稿，等待战略审核，不是正式基线；12项候选均未选择，`OPEN-041`继续待决，正式进入P2规划前不再推进 |
| [AI Editing](AI_EDITING_REQUIREMENTS_V0_1.md) | R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定；覆盖组合式intent、受控节目结构action family、scope/baseline、依赖闭合局部接受、每次Accept一个历史事务、stale不rebase、单active任务与队列、关闭/候选会话、隔离Preview、混合授权、渐进媒体上下文、标准P1解释及专业影响面板；审核只建立Product / Requirements基线，不授权实现 |
| [Performance / Proxy / Cache](PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) | R1k详细产品需求基线已于2026-07-26通过战略审核；006A同步为M档公开基线、A基础专业规模软建议和设备无关观察/诚实报告语义，并保留proxy建议后确认、自适应cache预算、固定前台优先、有限analysis、20项/30天摘要、失效、磁盘/内存、取消和原媒体交付边界；不授权实现 |
| [Commands / Keyboard / Accessibility](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) | 已于2026-07-26通过战略审核；`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`后，普通命令入口一致性、当前标签/文本输入作用域与已交付快捷键继续适用。鼠标断开P0主路径、固定Panel聚焦、专业Timeline键盘等价、非颜色合规、辅助技术、P0 meter摘要和Windows无障碍验收为`DEFERRED`，仅保留为用户明确重开后的材料；不授权实现或正式认证 |
| [Recovery / Diagnostics](RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | 已于2026-07-26通过战略审核；覆盖2分钟首份/5分钟周期、8/80/30天/2GiB与安全空间、Save/Close/Discard生命周期、本地只读Diagnostics、10/200MiB/30天日志、路径脱敏、Details秘密剔除和首版无诊断包；不授权实现、网络、遥测或自动崩溃上传 |

## 10. 对当前阶段的影响

- 本文只建立产品需求基线，不改变任何公开行为、数据格式、模块边界或代码实现。
- 从本次 R0 起，当前长期产品定位变为 desktop-first、not desktop-only 的 AI-first 专业 NLE；v0.1–v0.11 的已完成范围和当时非目标仍是历史事实，不追溯改写，也不等于当前代码已具备完整专业能力。
- 第一代同一产品主窗口多工程标签页现为 P0 / LOCKED；每个标签仍对应独立 Core Project，标签集合不进入 Project JSON。本决定与当前单活动会话、New/Open 替换、单 runtime provider 和 Qt Product Shell 单页面设计存在冲突，但本任务不解决其架构或契约实现，也不预选 `DocumentSession` 的多标签组合方式。
- E2b2d2c3f1 Product Composition / Preview Runtime Lifecycle 设计及后续代码实施继续暂停；暂停草案不因本矩阵恢复、修补或完成。
- R1c Timeline / Editing 与第一代 Sequence 详细产品需求基线已于 2026-07-24 通过战略审核，九项 Timeline 产品决定保持锁定；Architecture、ADR、Contract、Project JSON schema、Workspace composition 与全部代码实施继续暂停。
- R1d Preview / Source & Program Monitoring详细产品需求基线已于2026-07-24通过战略审核，八项产品决定保持锁定，`OPEN-057`–`OPEN-060`保持稳定登记。审核通过只建立Product / Requirements基线；Architecture、ADR、Contract、Project JSON schema、Workspace composition、E2b2d2c3f1与全部代码实施继续暂停。
- R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定。原七项临时选择已登记为`OPEN-061`–`OPEN-067`，`AI-006`为P1 / LOCKED。审核通过只建立Product / Requirements基线，不授权AI Architecture、ADR、Contract、Project JSON/Simple Plan schema、模型/provider、网络、账号、Workspace composition、E2b2d2c3f1或代码实现。
- R1f Audio / Mixing详细产品需求基线已于2026-07-25通过战略审核，`OPEN-036`、`OPEN-068`与`OPEN-069`三项Audio产品决定保持锁定。首次P1五类能力是产品完成目标，可由后续Architecture、Contract与实现拆成独立可审核增量；五类全部真实交付前不得宣称首次P1 Audio范围完整完成。审核只建立Product / Requirements基线，不授权Audio Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、DSP、mixer graph、automation/effect owner、time-stretch库、composition或代码实现；Project mix、统一历史、多标签runtime、Preview/Export统一mix、automation/effect/speed模型和Performance数值仍是实现缺口。
- R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。当前稳定决定为84项、已锁定83项、待决1项；行级统计为`116 / 0 / 6`且不再有行级OPEN。R1g审核只建立Product / Requirements基线，不授权Color Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、色彩库/GPU、scope算法、composition或代码实现；现有有限BT.709 Export foundation不等于完整色彩管理。
- R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。当前稳定决定为84项、已锁定83项、待决1项，行级统计为`116 / 0 / 6`且不再有行级OPEN。审核通过只建立Product / Requirements基线；Effects Architecture/ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、渲染库/GPU/effect engine、缓存/预渲染系统、composition、插件接口/SDK、代码实施和其他专业领域任务继续暂停。
- R1i Titles / Graphics / Captions 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-035 保持锁定；具体行为继续按普通Title、双行Lower Third、基础Graphic、自身Fade、独立Title/Graphics Track、多语言Caption Track、SRT候选、统一样式、Burn-in/SRT sidecar、字体fallback、花字延期和AI候选完整收敛。本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、缓存、Delivery封装、composition或实现。
- R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，`OPEN-010`、`OPEN-040`与`OPEN-070`–`OPEN-074`保持锁定。`EXP-001`继续与SEQ-003、CAN-001、CAN-002及OPEN-039的持久节目画布决定对齐；当前稳定决定为84项、已锁定83项、待决1项；R0 Requirement、优先级和行级状态不变。本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、Delivery实现或代码实施。
- R1k Performance / Proxy / Cache详细产品需求基线已于2026-07-26通过战略审核；006A `REOPEN OPEN-012`并`SUPERSEDE OPEN-012-D`的旧M/R双档与旧R档响应目标，仅保留M档公开基线和`OPEN-012-S` A基础专业规模软建议；当前无固定设备档、固定p50/p95数值或正式campaign要求。`OPEN-075`–`OPEN-079`分别锁定proxy建议后确认、自适应cache预算、固定前台优先、首次P1仅既有明确消费者的确定性派生和20项/30天近期终态摘要；输入接受、真实前台完成、后台终态、viewport/frame/Project/Save/Export/stale/revoke与资源竞争正确性保持。审核不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、benchmark、代码、测试或公共API。
- Commands / Keyboard / Accessibility详细产品需求基线已于2026-07-26通过战略审核。历史`OPEN-011`复合B/A与`OPEN-080`–`OPEN-083`方案B仍作为重开材料；`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N = Accepted`已将`CMD-004`、`VIS-004`及这些决定的无障碍专属部分标记为`DEFERRED`。当前全局统计为84项稳定决定、83项已锁定、1项待决，R0行级`LOCKED / OPEN / DEFERRED = 114 / 0 / 8`。普通命令、现有快捷键、文本/IME安全、当前标签隔离和鼠标路径保持；审核不授权Architecture、ADR、Contract、Project JSON/Core、正式OS支持矩阵、无障碍认证、Workspace composition、E2b2d2c3f1、Qt/UI、benchmark、代码、测试或公共API。
- Recovery / Diagnostics详细产品需求基线已于2026-07-26通过战略审核。`OPEN-013`复合锁定`C-B / R-B / L-B`，`OPEN-014`复合锁定`S-B / P-B`，`OPEN-084`锁定方案A；R0 Requirement、优先级和行级状态不变。审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、Recovery格式、日志框架/schema/目录、Workspace composition、E2b2d2c3f1、Qt/UI、代码、测试、benchmark、诊断包、网络发送、遥测或自动崩溃上传。
- 第一代P0/P1产品需求写作阶段已经收口；R1a～R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics详细产品需求基线已审核。产品需求写清不等于相应产品能力已经实现，所有实现缺口继续按当前代码、测试、Contract与阶段状态判断。
- Interchange / Extensibility未来P2可评审稿已停放，尚不是正式基线；12项候选均未选择，`OPEN-041`仍是唯一待决稳定决定，正式进入P2规划前不再推进。
- Release / Packaging / Platform Support继续按`DOC-010`、`REL-001`、`REL-002`保持P2 / DEFERRED，不建立详细需求，不制作正式installer、自动升级、签名、SBOM或发行审批，不承诺正式Windows/Linux/macOS支持矩阵，也不实现系统文件关联或正式分发注册。Account / Cloud Project / Sync、Collaboration与Mobile继续按`REL-003`、`REL-004`、`REL-005`延期，不建立详细需求；不新增稳定OPEN ID。
- E、v0.12.2 与 v0.12 继续未完成，仍未进入 v0.12.3。
