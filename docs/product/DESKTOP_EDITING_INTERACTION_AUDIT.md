# 基础剪辑交互调查与改造建议

调查日期：2026-10-24。范围：Windows 桌面、鼠标与键盘、中文优先；沿用现有主题、1200×720 最小窗口及属性面板布局。桌面观看距离按普通办公使用考虑，实际 DPI 未验证。

本文记录调查结果，并作为实施状态与属性提交规则表的入口。§2/§3 保留调查时的判断；**实际已实施范围与规则以 §7 为准**，
未列入 §7 的建议仍只是建议，不是已实现声明。本文不替代领域 Contract。当前尚未操作本机剪映，也没有完成两款软件的同任务计时或物理鼠标对比。

## 1. 证据及其边界

| 来源 | 可支持的结论 | 不支持的结论 |
| --- | --- | --- |
| [剪映专业版官网](https://www.jianying.com/web/professional) | 桌面产品入口 | 页面正文提取不足，不能据此确定最新版本交互 |
| [清华大学出版社：手机/电脑双平台剪映基础功能，第 3 章](https://www.tup.tsinghua.edu.cn/upload/books/yz/096672-01.pdf)，PDF 第 7 页 §3.2.3 | 历史专业版具有显式分割按钮；选择对象并定位时间线后执行分割 | 该材料其余大量内容是手机版，不能混用；未证明当前版本按钮位置、焦点或事务行为 |
| [剪映电脑版教程目录](https://www.022999.com/home/View/play/fid/82/aid/462.html) | 可定位画面基础、轨道分割、吸附与缩放等调查主题 | 目录不是完整视频观察证据 |
| [CapCut 官方 PC 使用指南](https://www.capcut.com/resource/how-to-use-capcut-on-pc) | 仅作另一桌面编辑器的操作参考 | 不视为剪映专业版相同版本或相同行为的证明 |
| Movix 当前源码与既有测试 | 控件、信号、命令及已有回归路径 | 不等于实机体验、耗时、DPI 或音画表现已通过 |

网页与教程版本不同。剪映当前切刀键位、单击/双击卡片语义、跨面板焦点、连续拖动撤销粒度均保持待验证，不凭搜索摘要锁定实现。

## 2. 已核实差异与操作阻力

本轮未发现需要紧急修复的数据损坏证据。下列 Warning 是操作阻力，Opportunity 是可选增强；不是新增发布阻塞。

| 级别 / 场景 | Movix 已核实行为与代码入口 | 建议与验收 |
| --- | --- | --- |
| Warning：播放头处分割 | `product_shell.py` 注册 Split / Ctrl+B；`_workspace_layout.py` 时间线工具区有撤销、重做、缩放、适配、吸附与切刀模式，没有直接 Split/Delete 按钮 | 补显式分割与删除入口，复用现有命令。切刀模式与单次分割不能混称；按钮、菜单、快捷键的相同合法输入产生相同事务。**已实施，见 §7.1** |
| Warning：功能库到添加 | `product_shell.py::_show_library_tool` 对特效/图文卡片只 reveal 并聚焦添加按钮；浏览卡片不修改工程 | 保留单击浏览，增加明确的“添加到选中片段”或图文创建动作，成功后选中新对象；不要把鼠标经过或浏览变成写入。**已实施（特效与图文），见 §7.2** |
| Warning：属性提交方式不一致 | `preview_panel.py` 的 Transform/Opacity、Crop/Blur/Sharpen 与 `_color_panel.py` 在 editingFinished 提交；`_audio_mix_panel.py`、`_graphics_panel.py`、`_caption_panel.py` 有显式 Apply | 不应笼统删除所有 Apply。先使单值编辑具有一致结束边界；多字段、字幕文本及结构变更保留完整校验与明确提交，随后逐域设计。**已实施，见 §7.3** |
| Warning：属性导航层级 | `_workspace_inspector.py` 用十类页面选择器；Timeline 选择在 `product_shell.py::_publish_timeline_selection` 附近按视频/音频/空选择定位，并保留视频相关当前页 | 已有对象驱动导航，无需重建。改造应减少查找页面成本，并显示当前操作对象；选择切换丢弃旧草稿，不因普通刷新跳页。**本轮未改** |
| Warning：播放头操作后的命令焦点 | `workspace_commands.py` 中 Split/Delete 是 Timeline 的 FOCUS_LOCAL；不能把“仍有选中 Clip”当作已有命令授权 | 调查并验证 Preview seek → Timeline 工具按钮的完整流程。显式点击时间线工具应建立正确上下文且不移动播放头；输入框内 Delete/空格/Ctrl+Z 不得被抢走。**已实施（新增的两个编辑入口），见 §7.1** |
| Opportunity：素材落轨与连续剪辑 | 已有真实 Media drop、主轨磁性、吸附、裁剪与 Undo 路径；见既有 media-drop、magnetic、snap/trim 语义测试 | 优先复用并做同任务验收。未取得差异证据前，不重写磁性算法或删除空轨政策。**本轮未改** |

源码入口均位于 `src/movix/ui/qt/`，命令注册位于 `src/movix/app/workspace_commands.py`。测试导航：`tests/ui/test_qt_workspace_library.py`、`test_qt_context_inspector.py`、`test_qt_workspace_commands.py`、`test_qt_clip_clipboard_semantic.py` 及媒体拖放、磁性相关语义测试。

## 3. 建议的第一批可交付改造

优先完成“落轨 → 选择 → 定位播放头 → 分割 → 删除 → 撤销 → 调整属性”中的高频入口，不先重画整窗。

### 3.1 时间线直接操作

- 增加单次 Split 与 Delete 按钮，和 Undo/Redo 同属编辑组；缩放/适配属于视野组；Blade 是独立模式。
- 文案与 tooltip 使用现有 QAction/i18n，继续消费统一 Router 的 enabled、reason 与 target，不另造按钮私有编辑规则。
- 明确点击工具按钮时如何进入 Timeline 命令语境：不能通过点击标尺“获取焦点”，因为它会改变播放头；也不能绕过文本输入或模态门控。
- 无选择、边界处分割、锁定、跨标签、转场冲突均保留领域拒绝；拒绝不改变 Project/history/dirty。
- 窄窗口下保证常用动作可见且有明确名称/tooltip，不通过继续增大最小窗口解决工具栏拥挤。

### 3.2 功能库区分浏览与添加

推荐“单击卡片浏览 + 明确添加按钮”，不是把单击直接变成 mutation。添加按钮作用于当前合法对象；无选择显示可操作提示。

特效添加复用已有 AddClipEffect 路径；图文创建复用已有创建路径；转场仍遵守两个片段与 handles 校验，不套用特效的单片段添加规则。添加成功定位对应属性并选中新对象，一次撤销只撤回这次添加。搜索、切分类、选卡仍零副作用。

这是对既有产品入口的扩展：实施前须同步 Desktop UI Foundation §4.1 的“卡片只定位”说明，并保留普通浏览零副作用的约束。本文未将该建议标为 Accepted。

> **实施状态（2026-10-24 后续批次）**：本节描述的浏览/添加区分已实施，最终规则与证据见 §7.2；Desktop UI Foundation §4.1 已同步更新。

### 3.3 属性编辑分阶段统一

第一批保留现有有效的 editingFinished 提交，不把逐字符输入变成逐次 history。音频电平可作为后续第一个统一对象，但须先明确电平与声道字段是否一起提交，以及无效声道草稿是否阻断单值提交。

滑块连续预览属于独立、明确的手势状态：press 捕获目标/revision，move 仅预演，release 一次提交，Escape/切标签/目标失效取消。不得用每个 valueChanged 写 Project，再合并 history 来假装一次手势；不得把现有“结束输入提交”称为已经支持“拖动实时预览”。

> **实施状态（2026-10-24 后续批次）**：第一、二批已实施，最终提交/取消规则表见 §7.3。连续滑块/拖动预演沿用既有草稿机制（构图框拖动、关键帧 lane），本轮没有新增手势预演 owner，也没有把“结束输入提交”改称“拖动实时预览”。

## 4. 不可绕过的现有边界

- [Desktop UI Foundation §4.1](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)：唯一 Inspector、浏览零 mutation、普通刷新不抢页；不恢复全局工具栏。
- [命令与键盘需求](COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md)：selection 与焦点不同，输入框编辑不得触发 Timeline 操作。
- [Effects Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)：一次明确提交一个事务；草稿绑定身份与 revision；拒绝/取消/no-op 零副作用。
- [Timeline Requirements](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)：现有主轨、磁性、锁定与精确时间语义仍适用。
- Clip-owned 特效不能仅为模仿剪映外观改成独立特效轨。那是新领域模型与持久语义，不属于本轮 UI 操作优化。

## 5. 可复用的验收脚本

使用任务自建的两个短视频、一个音频，后续加入文字；不修改用户真实工程。正式 Workspace 控件优先经 `tests/ui/support/semantic.py` 驱动。

| 流程 | 必须观察的结果 |
| --- | --- |
| 导入两素材 → 落轨 → 选中第一片段 | 选中、目标、属性一致；导入/浏览与放置的事务分别核对 |
| Preview seek 到中间 → 点击 Timeline Split | 使用精确播放头、一次事务；不是先点击标尺导致时间偏移 |
| 选中片段 → Delete → Undo → Redo | 内容/选择符合现有契约；一次操作一次历史；锁定时拒绝 |
| 切刀模式切换 → 单次分割 | 两者语义、模式指示清楚；普通 Split 不遗留切刀模式 |
| 浏览特效 → 显式添加 → 改参数 → Undo | 浏览不写工程，添加一次事务，参数编辑可独立撤销 |
| 输入数字/文字 → Delete、空格、Ctrl+Z | 输入行为保留，不误删 Clip、不意外播放或撤销工程 |
| 编辑属性期间切选中对象/切标签 | 旧草稿不写入新目标；后台完成不抢焦点或页面 |
| 最小窗口、中英文 → 上述流程 | 按钮可达、标签不挤压、菜单关闭后焦点正确 |
| 保存重开 | 工程语义保留，导航/草稿不变成 Project 字段 |

本轮没有修改生产代码，也没有运行上述验收；它们是下一实施批的检查项。自动验收不覆盖物理声音、native dialog、真实 DPI 或严格呈现性能。

> **更新（2026-10-24 后续批次）**：上段描述的是调查当时的状态。现在 §7 列出的流程已由真实 Workspace 控件自动验收覆盖，
> 其余流程（素材导入/落轨组合、保存重开导航项）仍按各自领域既有证据，不在本轮重跑。

## 6. 尚需剪映实机证据的最小集合

只在准备实现对应行为时补证，不要求用户先调查整款软件：

1. 一个特效从浏览到添加的点击路径：单击、双击、加号、拖放各自做什么。
2. 音量/模糊拖动时是否实时预览，松开后一次 Undo 的恢复范围。
3. 从播放器定位后执行分割的鼠标路径，以及文本框有焦点时快捷键的行为。

每个样本记录实际剪映版本、平台、窗口缩放、起始选择、动作与结果。未取得证据时按明确的 Movix 产品规则实施，不能宣称与剪映逐项一致。

## 7. 实施状态与属性提交规则（已实施）

本节是该批改造的**已实施**记录；与 §3 的建议措辞冲突时以本节为准。所有改动都复用既有 `QAction`、Command Router、
`app/editing` 命令与统一 history：没有第二 Project/history owner，没有新查询/目标解析路径，Project JSON 与 Core 模型未变。

### 7.1 时间线直接分割与删除

| 项目 | 实施结果 |
| --- | --- |
| 入口 | `movix-timeline-tools` 新增 `timeline-split-button`（`在播放头处分割`，`Ctrl+B` 的同名 `QAction`）与 `timeline-delete-button`（`&删除片段`，`EDIT_DELETE` 同一 `QAction`） |
| 分组 | `撤销/重做` │ `分割/删除` │ `缩小/放大/适配序列/适配选择` │ `吸附/切刀`；工具区宽度由实际按钮求和，1200×720 最小窗口无需提高下限 |
| 语境建立 | 显式点击先提交输入法/结束字段自身提交边界，再把键盘焦点移入 Timeline 并立即重投影命令状态，最后 `trigger()` 同一 `QAction`；播放头与 selection 不被这一步改写 |
| enabled 投影 | 仅忽略 `focus_outside_scope`、`text_input_active`（激活本身转移输入归属）；选择、可分割性、modal、IME、拖拽、保存、锁定与结构拒绝继续如实投影或由领域拒绝 |
| 一次事务 | 一次点击一次 `ProjectSession` 事务；成功选择遵循 `TE-REQ-051`（后续 Unicut 对齐改为仅选中右侧，见 §8）；no-op/拒绝零副作用；`Ctrl+B`、Product > Edit 与工具按钮产生同一结果 |
| 与切刀区分 | 分割按钮不可 check，不改变 `blade_enabled`；切刀仍是独立 checked 模式开关 |
| 文本与快捷键 | `<input>` 内 Delete/Space/Ctrl+Z 与 IME 组合由输入控件处理；`Ctrl+B` 在 `TEXT_INPUT` 焦点下保持 disabled（`text_input_active`） |
| 证据 | `tests/ui/test_qt_timeline_edit_tools_semantic.py`：Preview seek→工具栏分割（精确播放头、一次事务、视口不变）、删除→Undo→Redo、切刀互不干扰、边界/锁定拒绝零副作用、属性草稿先提交再分割、输入框 Delete/空格/Ctrl+Z |

### 7.2 功能库区分浏览与添加

| 项目 | 实施结果 |
| --- | --- |
| 浏览 | 切分类、搜索、筛选、单击卡片、重复刷新与再次浏览都不写 Project/history/dirty/revision；卡片选择在重新筛选后保留，仅用于展示同一条添加入口 |
| 添加入口 | `movix-library-add` 是库内显式添加按钮，对特效 Crop/Blur/Sharpen、图文 Title/Lower Third/Shape 出现；标签与所属编辑器同名。拖放是另一种显式添加意图，单击浏览仍不写入 |
| 实现路线 | 激活时调用所属编辑器既有的添加控件（`movix-effect-add-*` / `movix-graphics-add-*`），因此仍是既有的一次事务与既有目标解析；不新增编辑路线 |
| 无合法目标 | 特效无选中视频 Clip → 卡片区提示“请先在时间线上选择一个视频片段。”；图文无图文轨 → 所属面板显示“请先添加图文轨再创建对象。”；两者都零写入 |
| 创建后选择 | 图文创建成功后新对象成为 Inspector 当前选中对象；后续参数编辑与 Apply 只作用于新对象 |
| 转场 | 可拖到相邻视频 Clip 接缝；落点确定左右对象，释放进入既有 fresh admission 与精确 handles 校验，校验通过才提交；Inspector Apply 入口保留。淡入/淡出对应 Clip 起点/终点 |
| 其它卡片 | 素材导入、音频混音、字幕、调色、示波器只有定位入口，不出现空按钮 |
| 重复投递 | 同一事件循环内的重复 `add_requested`（双重 signal / 迟到回调）只提交一次；之后的独立用户激活照常接受 |
| 证据 | `tests/ui/test_qt_workspace_library_add_semantic.py`（10 项）与 `tests/ui/test_qt_workspace_library.py` 既有用例 |

拖放规则：特效拖到视频 Clip 正文，只修改落点 Clip 的效果栈，不依赖原选择，
不创建独立特效轨。文本拖到可用图文轨的时间位置，或轨道堆栈下方新轨区域；
后者把建轨与建对象合为一次事务。已有图文对象继续使用既有移动、裁剪、锁定和重叠规则。
已导入的音频与视频继续使用 Media Panel 的同一拖放路线；音频混音卡片不是音频素材。
手势采用 Qt 拖动阈值、共享浮动卡片与底部滚动计时器；合法目标显示落点轮廓，非法目标禁止投放。
Escape、离开有效区域释放、标签失效或 revision 变化不提交；一次释放最多一次编辑，Undo/Redo 与保存重开沿用原 owner。
新增转场使用 25 个序列帧、居中、黑色的现有默认值，不继承其他接缝的未提交草稿；仍可能被实际 handles 拒绝。
自动回归入口：`tests/ui/test_qt_library_drop_semantic.py`、`tests/app/test_graphics_drop_commands.py`；
截图只作为用户要求的交互参考，不构成剪映全流程调查或物理鼠标体验证据。

### 7.3 属性编辑：提交 / 取消 / 撤销规则表

| 编辑类型 | 提交边界 | 取消 / 丢弃 | 撤销粒度 | 现状 |
| --- | --- | --- | --- | --- |
| 单值数值（Transform / Opacity / Crop / Blur / Sharpen / 校色 / 关键帧值） | `editingFinished`：Enter 或失焦一次提交；同一值不产生第二次事务 | 不可解析的值只清回该字段；可解析但被领域拒绝的值（如 `scale=-1`、越界 opacity）同样只回退该字段并保留其他合法字段；两者都不写 history | 每次有效提交一个 entry | 既有行为；本轮补“同目标同 revision 重复投影不覆盖草稿”“领域拒绝回退不受草稿规则阻挡” |
| 音频 Track / Element 电平 | `editingFinished` 提交该标量一次；只提交被编辑字段，未完成的声道草稿不随之提交 | 锁轨直接回退字段值、不发命令；提交被拒绝时按接受中的 Project 恢复字段并清除手势记录；非法输入由控件自身钳制 | 每次有效电平编辑一个 entry | **本轮新增**；去重只是单次手势范围，Undo 后或拒绝后的同值重试必须能再次提交 |
| 声道映射（组合） | 显式 `Apply audio mix`；范围与锁定在提交时校验 | 切换 Track/Element 或重新投影丢弃草稿 | 一次 Apply 一个 entry | 保留 Apply，新增“源声道尚未应用”提示与 tooltip 范围说明 |
| 字幕 cue 时间范围 + 多行正文 | 显式 `Apply cue`；空正文、结束帧不晚于起始帧等给明确反馈 | 切换 cue 或对象变化丢弃草稿；Enter 只是换行 | 一次 Apply 一个 entry | 保留 Apply，新增“修改尚未应用”标记与草稿保留 |
| 图文文字/样式/背景 | 显式 `Apply`（`Apply fade` 与结构操作各自独立） | `Cancel`/`Reset` 重载所选对象丢弃草稿；Enter 在标题框只是换行 | 一次 Apply 一个 entry | 保留 Apply，新增“修改尚未应用”标记、tooltip 范围说明与草稿保留 |
| 节目设置 / 转场 / 字幕样式等需要完整校验的表单 | 各自既有显式 Apply / 确认 | 各自既有取消路径 | 一次 Apply 一个 entry | 未改 |
| 结构操作（Reset、删除、轨道与图文结构修改） | 保持自身显式语义，不与数值自动提交合并 | 既有拒绝/取消规则 | 各自既有粒度 | 未改 |
| 连续手势（构图框拖动、关键帧 lane 拖动） | press 冻结目标/revision，move 只预演，release 一次提交 | Escape/目标失效取消，零副作用 | 一次手势一个 entry | 沿用既有草稿机制，未新增 owner |

共同规则（选择与刷新）：

- 普通重复投影（同一 revision、同一对象值）不覆盖正在编辑的草稿，也不抢焦点。
- 真实对象或 revision 变化（本面板 Apply、Undo/Redo、其他表面修改、切换选中对象）丢弃旧草稿并载入新值。
- 仍只有唯一 Inspector 与既有对象驱动导航；没有并行 selection 状态、第二 draft owner 或 Project 字段。

### 7.4 未覆盖 / 后续

- 既有视野/历史工具按钮仍按当前焦点投影 enabled（§7.1 的语境建立规则只作用于新增的分割/删除入口）；统一整条工具区的规则是后续独立决定。
- 图文对象创建位置已在后续 Unicut 对齐中接入当前标签 accepted Program playhead（见 §8）；同轨重叠仍由既有领域规则拒绝。
- 属性编辑的自动证据是 offscreen 真实控件路径；物理 DPI、native dialog、物理声音与严格呈现性能仍未覆盖。
- 命令级拒绝后的字段恢复接线现状：`product_shell` 对 `EDIT_SET_CLIP_TRANSFORM` / `EDIT_SET_CLIP_OPACITY` 的非 EXECUTED 结果
  经 **Preview 面板自己的 `discard_clip_numeric_drafts()`** 委托到 Inspector 编辑器恢复字段（早期版本直接调用内部
  编辑器的方法，因 `ReferencePreviewPanel` 上没有该方法而在拒绝时抛 `AttributeError`；该接线错误已修复）。
  `tests/ui/test_property_commit_boundaries_semantic.py` 覆盖 Transform 与 Opacity 两条真实 Workspace 拒绝路径：
  在既有命令边界注入真实 Router 产生的结构化拒绝，用户输入仍走真实控件，并启用 slot 异常检测；断言字段回退、
  Project/history/dirty/revision 不变、修复后同一合法编辑可再次提交，以及成功/no-op 路径不回归。
  仍无独立构造用例的是“真实引擎在用户输入同一瞬间当场拒绝”的并发竞争窗口，其行为由同一恢复入口覆盖。
- 剪映实机证据（§6）仍未取得，本轮规则是 Movix 自有产品规则，不宣称与剪映逐项一致。

## 8. Unicut 操作对齐（2026-10-25）

用户授权先实施已确认可修改的 UI 交互。参考为本地 Unicut `b195b1e` 的
`KeyboardModal.tsx`、Timeline toolbar/selection、`Split.tsx` 与 `addItem.ts`；
本节只记录实际交付范围，不宣称整体操作已完全一致。

| 交互 | 本轮规则与 owner |
| --- | --- |
| Split / Blade 后继续编辑 | 左侧保留原 Clip identity，仅选择右侧作为 primary；命令、按钮与切刀统一消费 app 的结果选择。一次 Delete 只删除右侧，Undo/Redo 沿用统一 history。规范见 `TE-REQ-051`。 |
| 时间线编辑入口 | 补复制、粘贴、创建副本工具按钮，先完成字段自身输入边界并转交 Timeline 焦点，再触发原 QAction。复制无工程事务；Paste 仍消费显式目标轨；Duplicate 沿用紧随原对象的既有语义，不采用 Unicut 的自动新轨。 |
| 快捷键 | 原键位继续可用；增加 Ctrl+Shift+Z、Ctrl+±/Ctrl+=，Timeline 内 Delete 与 Backspace 等价。文本输入、IME、模态、锁轨、拖动及跨标签门控保留。 |
| 缩放滑块 | 使用既有 adapter 手动倍率上下限及 exact viewport proposal；滚轮/按钮/Fit 后同步 accepted 倍率，Fit 超出手动范围时滑块停在端点，提示仍显示实际倍率；缩放不改工程。 |
| Clip 框选 | 空白正文开始拖动，显示矩形，松手一次形成选择；修饰键追加，普通空白单击清空选择；Escape、失效与切标签取消。框选不 seek，不包含 Caption/Graphics/效果覆盖条的独立选择。 |
| 图文创建位置 | Inspector/功能库显式添加从当前标签 accepted Program playhead 创建；拖放仍使用落点。新建对象选择、锁轨、重叠及 history 由原 owner 处理。 |

实现验证入口为 `tests/ui/test_qt_unicut_interactions_semantic.py`，以及现有
Split/Blade、工具栏、剪贴板、功能库、Qt Quick adapter 回归。自动验收采用真实
Workspace 控件与语义 Driver；不作为物理 DPI、设备、声音或 native dialog 证据。

继续排除自动碰撞换轨、独立特效轨、拖入替换、跨工程粘贴与自动关键帧政策变化。

### 8.2 第二轮 UniCut 对齐（2026-10-26）

参考同一 Unicut 版本的 `options/Menus.tsx`、`options/components/slider-input/SliderInput.tsx`、
`Opacity.tsx`、`Position.tsx`、`text-content/TextContent.tsx`、`header/KeyboardModal.tsx`
与素材卡片入口。本节只记录本轮实际交付范围；属主、命令、history 与持久格式未变。

| 交互 | 本轮规则与 owner |
| --- | --- |
| 属性分类导航 | 唯一 `_WorkspaceInspector` 仍持有导航；`QComboBox` 页面选择器换成可键盘操作、可横向滚动的分类行（`movix-inspector-category-*`），并按当前选择只显示适用分类：无选择/多选只保留节目、转场、字幕、图文、示波器；单个视频片段显示全部；单个音频片段显示音频与通用项。选择上下文由 `set_context()` 投影，`movix-inspector-context` 一句说明无选择、多选或音频片段状态。切换分类不写工程；被功能库等外部入口请求而当前对象不适用的分类会临时出现并标记 `inspectorUnavailable`，页面保留自身空态文案，不会静默失败。 |
| 快捷键速查 | `_ShortcutReferenceDialog`（新私有模块）分组列出真实键位，行内容来自既有 `QAction.shortcuts()`（含别名）与 `TIMELINE_FOCUS_SHORTCUTS`（由 Timeline leaf 自己消费的 Delete/Backspace、Esc、Alt），不维护第二份绑定表。入口为 Product 菜单 `键盘快捷键…` 与 `F1`；Esc 或关闭按钮收起并恢复此前焦点；分组来自 `CommandId` 前缀，无第二套命令分类。不含用户自定义键位。 |
| 时间线工具栏统一焦点 | 每个工具栏入口（撤销/重做/缩放/适配/分割/删除/复制/粘贴/副本/吸附/切刀）在按下时统一经 `_prepare_timeline_tool` 完成 IME 与字段提交边界、把键盘焦点移入 Timeline 并重投命令状态，之后才由原 `QAction`（或会话开关）执行。`FOCUS_OUTSIDE_SCOPE`/`TEXT_INPUT_ACTIVE` 只影响按钮可用性投影，不改变 QAction 自身的严格门控；锁轨、模态、拖动、保存与结构拒绝继续由领域/路由器决定。 |
| 属性滑块与手势提交 | 复用私有 `_InspectorSliderField`：滑块只把候选值写进既有数值编辑器，只有该编辑器自己的 `editingFinished` 才提交，因此一个操作至多一次事务、同值不产生历史。操作类型与边界：**拖动**（press 捕获起点 → 移动只写字段 → release 提交一次）、**离散操作**（方向键/Home/End/PageUp/PageDown/滚轮：首次步进捕获起点，静置 350 ms 的连发合并为一次并在结束时提交一次）、**轨道点击**（走同一次 press/release 手势）、**Escape**（恢复操作起点值且不发命令）、**失焦**（未结束的离散操作立即提交，不留悬挂草稿）、**目标/revision 变化**（`sync_from_editor` 直接丢弃待提交状态，绝不提交给新对象）。已覆盖：Transform X/Y/Scale/Rotation、Clip Opacity（滑块以 0..1 为单位、显示为百分比）、音频 Track/Element 电平、**效果栈参数**（Crop 四边、Blur radius 0..200、Sharpen amount）与静态 Mask 的五个数值。Mask 保持既有组合草稿边界：滑块只写字段，仍由 `Set Mask` 一次提交。Transform 拖动经既有构图框 presentation-only 草稿实时预演；其余参数没有 Program 像素级实时预演（见下）。窄面板通过布局方案解决：每个参数独占 `标签 / 数值框 / 滑块` 一列行，标签不参与拉伸、数值框固定宽、滑块吸收剩余宽度，`test_qt_context_inspector.py` 的窄布局与重叠检查要求全部页面仍为零违规。 |
| 图文文字即时预览 | `_GraphicsPanel` 在既有 Apply/Cancel 草稿之上增发不落库的 `draft_previewed`；Workspace 以 120 ms 合并后包成 `MonitorGraphicsDraft` 并经 `AVPreviewCoordinator.set_monitor_draft`（2026-10-28 起为唯一入口，见 §8.5）交给 `_ProgramPreviewProjection`，只在 `.id` 完全一致时替换该对象。Apply/Cancel/切换目标/切标签/关闭标签都清除回显，未提交草稿不进入 Project、history、dirty、revision 或 Export。多行输入、中文 IME 与 Enter 换行规则未改，字幕 cue 提交规则未改。**已用真实 Program 像素验收**：`test_qt_graphics_draft_preview_pixels.py` 用真实媒体与共享 native graphics stage 打开正式 Workspace，未 Apply 的填充色改动使 accepted 帧由黑变绿，Cancel 回落，Apply 后一次事务且保持绿色；保存时磁盘文档仍是 accepted 颜色；切对象与切标签都清除回显且零事务。 |
| 画布方向键微调 | 画布 (`_PreviewCanvasLabel`) 持有焦点时方向键微调 `position_x/position_y`：1 个显示像素/次，Shift 为 10；按住连发在一次手势内只提交一次（静置 400 ms 或按键结束），Escape 恢复，对象/标签/revision 变化取消草稿，锁轨不产生手势。文本编辑与 Timeline 焦点保留各自语义；不新增自动关键帧政策，不做多对象拾取。 |
| 素材卡片快速添加 | Media 面板新增唯一显式入口 `movix-media-panel-add`（“添加到时间线”）：先走卡片已有的 Source 装载路径，再复用既有 Source→Timeline Append 命令与补丁目标轨/有序流选择/源范围规则；不自动猜轨、不建轨。目标不合法时用既有结构化 blocker 文案回填 Media 面板 `movix-media-panel-feedback`；单击浏览仍零写入；一次激活一次事务（含转场 admission 语义不变）。顺带修复 Append admission 在“无本地文件可观测”时同步 resolve 导致后续整条关联被丢弃的问题（改为下一事件轮 resolve，使拒绝可报告）。 |

验证入口：`tests/ui/test_qt_inspector_navigation_semantic.py`、
`tests/ui/test_qt_inspector_slider_semantic.py`（拖动、方向键、Home/End、PageUp/PageDown、
滚轮、轨道点击、连发合并、Escape、失焦、目标切换、效果参数、Mask 组合草稿）、
`tests/ui/test_qt_canvas_nudge_semantic.py`、`tests/ui/test_qt_graphics_draft_preview_semantic.py`、
`tests/ui/test_qt_graphics_draft_preview_pixels.py`（真实 Program 像素）、
`tests/ui/test_qt_media_card_add_semantic.py`、`tests/app/test_monitor_draft.py`，
以及既有工具栏、剪贴板、功能库、组合面板、效果栈、音频与 Source Append 回归。

仍未覆盖，且属于本轮的**部分完成**范围而非环境缺口：

- ~~画面参数实时预演与音量实时预听~~：已由 2026-10-28 的第四轮交付，见 §8.5。
- UniCut 的属性面板二级动画/变速分类（Movix 无对应能力）、多对象画布拾取、自定义键位。

自动验收不足以证明物理 DPI、hover、真实设备声音与 native dialog。

### 8.4 第三轮 UniCut 对齐：参数旁关键帧、六向对齐、动画预设与画布右键（2026-10-27）

参考同一 Unicut 版本的 `options/components/keyframe-dot/KeyFrameDot.tsx`、
`options/components/align/Align.tsx`、`options/components/animation/Animation.tsx`
与 `canvas/ContextMenus.tsx`。本节只记录本轮**实际交付**范围；不把上游注释掉或
未接线的能力写成本轮成果。

| 交互 | 本轮规则与 owner |
| --- | --- |
| 参数旁关键帧入口 | `_KeyframeDot`（私有控件）在 Position / Scale / Rotation / Opacity 行首提供当前帧状态与显式添加/删除；状态区分"未动画 / 已动画无点 / 当前帧有点 / 不可编辑"，来源是与 Inspector 关键帧面板和 Timeline lane 相同的 `ClipKeyframeProjection`。点击走既有 `EDIT_ADD_CLIP_KEYFRAME` / `EDIT_REMOVE_CLIP_KEYFRAME`，右键菜单提供上一/下一关键帧与重置动画。修改数值仍不自动建关键帧。语义见 [Effects Contract §3.7.1](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#371-参数旁关键帧入口2026-10-27-交付)。 |
| 六向画布对齐 | 位置行下方的六个紧凑入口（左/水平居中/右/上/垂直居中/下）只改 `ClipTransform.position`，几何来自共享的 `movix.ui._compositing_editor`（在该 Clip-local 时间生效的 Crop + scale + rotation + source display transform + 像素宽高比 + 节目画布）；Crop 参与与否只看 Core `ClipEffect.active_at(local_time)`，不改写效果栈；同值零历史、一次对齐一次撤销、锁轨与不可见对象明确拒绝，候选位置越界按 Core 同一上限结构化拒绝并显示原因（不抛异常、不钳制），已动画 position 沿用既有显式关键帧政策（有则更新该点、无则拒绝且不建点）。语义见 [Effects Contract §3.7.2](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#372-单对象画布六向对齐2026-10-27-交付)。 |
| 入场/出场动画预设 | `_AnimationPresetPanel` 提供 6 个预设与"时长（序列帧）"，经新命令 `EDIT_APPLY_CLIP_ANIMATION_PRESET` 展开为真实关键帧：`movix.app.clip_animation_presets` 决定参数/时间/值，`movix.editing.AddClipKeyframesEdit` 一次原子提交。目标参数已有动画时**拒绝**（需先 Reset），超长时长拒绝，时长上限取片段帧数。语义见 [Effects Contract §3.7.3](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#373-入场出场动画预设2026-10-27-交付)。 |
| 画布右键快捷操作 | 画布（`_PreviewCanvasLabel`）的 `contextMenuEvent`（鼠标右键与菜单键同路）把请求交给 Workspace，由它用既有 `QAction`（复制 / 创建副本 / 删除）与既有命令状态投影构造菜单，激活时先建立 Timeline 命令语境再触发同一 `QAction`。不改变选择、不把右键位置当作新选中对象、不列出层级/置顶置底命令（Movix 的 Track 顺序不是 Unicut 的 `element.trackIndex`）。关闭且未执行时把键盘焦点还给画布；执行后按既有工具按钮规则把命令归属交给 Timeline。 |

验证入口：`tests/ui/test_qt_unicut_parameter_entries_semantic.py`（关键帧入口状态与
增删、六向对齐几何/幂等/撤销、已动画 position 政策、预设原子展开与拒绝、
右键菜单入口与焦点回归）与既有 Inspector 布局、构图框、关键帧、属性提交、剪贴板
与 Unicut 交互回归；中文文案见 `test_qt_translation.py` 的新增上下文断言。

本轮**未交付**（与 §8.3 未决项一并保留，不宣称已完成）：

- 可视化 Crop 裁剪框、水平镜像、恒定正向变速与定格帧：分别需要新的共享几何交互入口、
  新的持久 Transform 表达（现 Core 明确拒绝负 scale）与新的持久时间映射
  （`source_range.duration == clip_range.duration` 是当前 Core 不变量），属于
  owner/schema cutover，必须先按 `OPEN-045`/`OPEN-069` 与 ADR-0006 完成契约与
  原子切换，不能以 UI 近似代替。
- ~~画面参数实时预演与音量预听~~：已在后续第四轮按 §8.3 选定方向交付，见 §8.5。

### 8.3 待产品决定的最小未决项

一个决定即可解锁上面两项未完成能力：**Program Preview 是否允许显示尚未提交的参数草稿**
（不透明度、Transform、效果参数、音量增益），即把现在只用于图文对象的 `monitor draft echo`
扩展到 Clip 参数与音频 mix。选择与代价：

- 采用：Preview 会短暂显示 Project 尚未接受的值，需要在 Effects/Audio 契约中显式登记
  "session-only monitor parameter draft"（替换 §12 的现有反向检查措辞），并保证它不进入
  Project/history/dirty/revision、Save/Reopen、Export plan 或冻结点，且目标/revision 变化、
  Cancel、失焦与切标签都必须回收。
- 不采用：保留构图框与数值联动作为唯一预演，把"实时预演"的范围永久限定在构图框，
  文档不再把它列为待办。

两种选择都不改变持久格式、命令 owner 与 history。

**已选择"采用"（2026-10-27，用户决定）**：允许 Preview 显示尚未提交的参数草稿，路线为
**session-only monitor parameter draft**，即把现在只用于图文对象的 monitor draft echo
扩展到 Clip 参数与音频 mix。该方向已由 2026-10-28 的第四轮落地（见 §8.5）：唯一 owner、
允许参数集、身份绑定、合并调度与生命周期，以及
[Effects Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) §12 中"不存在
session-only / UI-only Transform、opacity 或 blend"的反向检查措辞均已同批收口。

### 8.5 第四轮：会话级参数草稿与音量预听（2026-10-28）

按 §8.3 选定的方向落地 **session-only monitor parameter draft**，把此前只用于图文对象的
monitor draft echo 扩展到 Clip 参数与音频 mix。本节只记录实际交付范围；owner、参数集与
生命周期由 [Effects Contract §7.4](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#74-会话级-monitor-parameter-draft2026-10-28-交付)、
[Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 与
[A/V Preview §27.6](../app/AV_PREVIEW_COORDINATION_V0_1.md#276-会话级-monitor-parameter-draft2026-10-28-交付) 拥有。

| 交互 | 本轮规则与 owner |
| --- | --- |
| 唯一草稿 owner | `movix.app.monitor_draft` 提供 closed 值类型集：`MonitorVideoParameterDraft`（一个视频 Clip 的 Transform/Opacity/`MonitorEffectDraft` 参数与静态 mask）、`MonitorGraphicsDraft`（一个图形对象）、`MonitorAudioLevelDraft`（一个 Track 电平与/或一个 Audio Element 电平差值）。`MonitorEffectDraft` 只表达 `(effect_id, kind, params, mask)`，identity/kind/enabled/active_range/顺序一律取自已接受 entry，非法 params/mask 组合在构造时拒绝。每标签 `AVPreviewCoordinator.set_monitor_draft` 持有唯一 live draft，Qt 侧唯一转发入口是 `_WorkspacePreviewRuntime.set_monitor_draft`；原 `set_monitor_graphics_draft` 原子替换，无别名。 |
| 实时像素预演 | Position/Scale/Rotation/Opacity/Crop/Blur/Sharpen/Mask 的滑块与离散步进在操作期间发布候选草稿，`_ProgramPreviewProjection` 把它替换进 Program 贡献值后走同一共享 compositor，因此预览是真实像素而不是构图框近似。草稿变化按 120 ms 有界窗口合并：持续拖动时最新候选最迟在一个窗口内被消费，不会无限延后。目标/选择/切标签/revision 变化、Escape、拒绝与 Apply 一律回收；Mask 仍由 `Set Mask` 一次提交。 |
| 音量实时预听 | 音频 Track/Element 电平滑块在操作期间发布电平差值草稿，`ResolvedPreviewAudioContent.level_db` 随之变化并进入共享 decode/mix，真实 PCM 与 meter 一起变化；监听设备音量、mute/solo、声道映射与 transport 均不变。 |
| 提交与不可见状态 | 草稿不进入 Project/history/dirty/revision/Save/Reopen/Recovery/Export plan 与冻结输入；结束手势仍由字段自身（Mask 为 `Set Mask`）提交一次事务，同值零事务。 |

验证入口：`tests/app/test_monitor_draft.py`（demand 映射、closed 值集与 effect 草稿的
kind/enabled/active_range/顺序边界）、
`tests/ui/test_qt_monitor_draft_pixels.py`（真实媒体像素：拖动变帧、Escape 恢复、一次提交、
草稿期间 Save 仍是 accepted）、`tests/ui/test_qt_monitor_draft_semantic.py`（切对象/切标签/锁轨
回收与音频电平滑块生命周期）、`tests/ui/test_qt_monitor_draft_continuous.py`（连续输入下无静置
窗口时视频像素已变化、音频草稿已进入正式共享 mix 请求）、`tests/ui/test_qt_monitor_audio_draft_pcm.py`
（真实 PyAV decode + 共享 mixer 的 PCM 峰值随 -6 dB 草稿减半）。

仍属本轮外：可视化 Crop 裁剪框、水平镜像、恒定正向变速/定格帧、LUT、绿幕、封面、录音、
素材收藏/卡片预览、画布多对象变换、文字样式预设/逐字动画与 Lottie。自动验收不证明物理 DPI、
设备声音与严格 present。

### 8.1 UniCut 视觉参考

用户补充要求 UI 样式也参考 UniCut。本轮取其 Timeline `tools.module.less`
中的 40px 工具行、18px 图标，以及功能库和属性区的扁平面板、低噪声选中标记：

- Timeline 标题与工具行统一 40px，按钮命中区 28px；复制、粘贴、创建副本
  使用同组工具的完整状态样式；缩放采用细轨、圆形手柄及独立焦点反馈。
- 功能库容器连续使用 panel surface，导航以底线标记选中；分类具备一致的
  hover/selected 状态，避免系统默认配色与黑色容器缝隙。
- Inspector 分组标题区分层级，数值输入统一深色 surface、圆角、焦点和禁用态；
  复选框使用透明底，不再形成独立黑块。

这是在现有 Spectrum/Movix 主题内参考 UniCut 的布局与组件表现，仍由唯一
`tokens.json` / QSS owner 投影；未复制 UniCut 蓝色品牌、引入主题切换或改变
ADR-0005 的视觉 authority。验证沿用主题、窗口布局、功能库和图文真实控件测试；
offscreen 截图只检查 Widgets 表面，不代表嵌入式 QQuickView 的最终窗口合成或物理 DPI。
