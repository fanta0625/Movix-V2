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

## 9. FilmCraft 全流程对齐调查与开发计划（2026-10-30）

### 9.1 目标、状态与证据边界

用户要求对照本地 `E:\projects\filmcraft`，检查创建工程、导入、剪辑、
保存恢复和导出全流程，以及 UI 样式和交互；本节持久化调查和完整任务计划。
**本节为调查与待实施计划，不是 Accepted 设计、已完成声明或新的领域契约。**
实施状态：**部分实施**。2026-11-01 已完成 FC-01、FC-02 与 FC-07 的路径投影，
并补正 FC-10 的对应静态文案与 Qt i18n，随后交付 FC-03、FC-04、FC-07、FC-08、FC-09 与 FC-10 的主流程子集，并对 FC-05/FC-06
完成一致性核查（无实现缺口）；FC-10 的整仓文案/密度统一仍未完成。逐项状态、证据与
剩余条件见 §9.9。

调查时 Movix 为 `main`、HEAD `33f02ec`；这是历史定位，不是后续任务门禁。
工作树已有 animation fixture 与 audio_playback vector JSON 改动，非本轮产物，
后续必须重新核实归属，不得覆盖、格式化或夹带。

证据包括双方源码、Movix 当前 Context/Product/Contract、FilmCraft 仓库截图，
以及 Movix 既有 offscreen Timeline 截图。未启动两款软件完成同题剪辑，
未运行测试、计时、真实窗口/DPI、设备声音或导出质量比较。
FilmCraft 的 UI/命令接线只能证明入口与组织方式，不能证明全部 codec、
队列、渲染质量或性能可靠。截图也不能代表本地当前版本运行结果。

结论：优先补流程发现性、交付能力和跨面板交互一致性；沿用 Movix 的
Core、统一 history、媒体 admission、恢复及安全发布边界，不复制另一套引擎。
本轮未确认新的数据损坏或发布阻塞；下列高优先级是开发顺序建议。

### 9.2 证据导航

FilmCraft 路径相对 `E:\projects\filmcraft`；实施时重新确认文件与实际接线：

| 对象 | 本轮读取的入口 | 可支持的判断 |
| --- | --- | --- |
| 首页/导入 | `crates/ui-egui/src/panels/import_mode.rs` | Import 入口、导入来源卡片、最近工程列表及打开路径 |
| 工作区 | `crates/ui-egui/src/panels/workspaces.rs` | 命名工作区切换、保存、重置、重命名与删除入口 |
| 素材视图 | `crates/ui-egui/src/panels/project_dialogs.rs` | 元数据列、视图预设和排列配置入口 |
| 时间线 | `crates/ui-egui/src/panels/timeline.rs` | 导航、缩放与取消手势实现参考；不据此宣称手感更好 |
| 交付 | `crates/ui-egui/src/panels/export_mode.rs` | 独立导出布局、用途预设管理、范围、估算、队列和 Quick Export 接线 |
| 样式 | `crates/ui-egui/src/theme.rs`、`docs/images/filmcraft-hero.png`、`filmcraft-export.png` | 中性色面板、紧凑密度、任务分区和状态层级参考 |

Movix 入口相对仓库根目录：

| 对象 | 入口 |
| --- | --- |
| 首页/创建 | `src/movix/ui/qt/_welcome_page.py`、`product_shell.py::new_project`、`_workspace_program_settings.py` |
| Recent | `src/movix/app/workspace_commands.py` 的 `DOCUMENT_OPEN_RECENT`（调查时隐藏）、`workspace.py::open_recent` |
| 素材 | `src/movix/ui/qt/_workspace_media_import.py`、`_workspace_media_panel.py`、`_media_bin_dialogs.py` |
| 布局 | `src/movix/ui/qt/_workspace_layout.py`、`_workspace_layout_preferences.py` |
| 属性与库 | `src/movix/ui/qt/_workspace_inspector.py`、`_workspace_library.py` 及各领域面板 |
| 交付 | `src/movix/ui/qt/export_panel.py`、`_workspace_export.py`、`movix.export`；必须沿正式绑定追踪，不能把独立 Widget 的隐藏选项当成产品可见能力 |
| 样式 | `src/movix/ui/qt/resources/theme/tokens.json`、`movix.qss`、`semantic_theme.py` 与 Timeline QML |
| 像素证据 | [Timeline 改造截图与生成条件](../../tests/manual_smoke/2026-10-31-timeline-clip-interaction/README.md) |

Product 优先读取 [Workspace](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、
[Media](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、
[Timeline](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、
[Export](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md)，其余从索引定向进入。
实现不得把本节作为 schema、状态机或错误语义 owner。

### 9.3 全流程开发范围

下列 FC 编号仅用于本节追踪，不是 PRD 编号。已存在的能力先验证复用，
只补真实缺口；“检查并统一”不要求无差别重写每个面板。

| 编号/优先级 | 已核实事实或证据限制 | 目标与交付验收 |
| --- | --- | --- |
| FC-01 高：首页与最近工程 | FilmCraft 首页列最近路径；Movix Welcome 主要为 New/Open/恢复，Recent 命令隐藏 | 增加最近工程列表，显示名称、路径消歧与可获得的最近使用信息；点击走唯一 Open lifecycle，缺失/损坏可解释，不能产生空标签；最近列表与恢复候选分区。排序、保留和移除由应用偏好 owner 管理，不能写入 Project |
| FC-02 高：新建工程 | Movix 先选路径、再画布确认；Create 受额外 Confirm Canvas 门控；New 固定 30/1；设置直接暴露 PAR/帧率分子分母 | 在同一清晰表单组织名称/位置、横竖画幅、常用帧率和高级精确设置；建议 23.976、24、25、29.97、30、50、59.94、60，以精确有理数存储。字段有效且用户执行 Create 即明确确认，取消零副作用。固定 30/1、独立 Confirm Canvas 是当前契约，须先更新受影响产品/Contract/测试，不能当 bug 静默删掉；保留 exact path、覆盖确认、事务与合法图验证 |
| FC-03 中：导入反馈 | 已有探测、流选择、异常审阅和素材箱 | 正常项突出可导入及目标素材箱，异常项展开原因/可行动作；显示批量完成、失败、取消结果。UI 简化不得跳过 admission、隐式接受媒体变化或猜流；完成后能定位本次素材 |
| FC-04 中：素材整理 | 已有层级箱、搜索/筛选/收藏/排序、批量归属；拖放整理未交付 | 增加素材箱树与素材拖放归属，明确落点/拒绝反馈；支持多选整批移动、Undo/Redo/Save-Reopen；防循环/锁定或非法目标沿 owner 校验；提供紧凑列表与卡片视图，视图偏好不污染 Project，组合筛选与箱范围语义保持一致 |
| FC-05 高：剪辑发现性与手势 | Move/Trim/Split/Delete、Ripple/Roll/Slip/Slide、磁性、Source placement 已有；本文件 §7/§8 也已有入口改造 | 核查菜单/工具/快捷键语义和焦点一致；选中 Clip、转场、字幕、轨道后 Inspector 明确当前对象与范围；多选明确共同参数和混合值；不重写既有磁性算法。拖动预演、吸附、落点与实际 commit 同源，拒绝有原因，Escape 零事务恢复 |
| FC-06 高：参数编辑 | 已有实时草稿、关键帧、音量线、转场拖动、音频处理和标题预设；不同字段有不同提交规则 | 沿 §7.3 的现有提交规则核查各面板；连续拖动实时预览/预听、结束一次提交、取消恢复；单值与多字段/文本分别遵守领域提交边界，不全局删除 Apply；切对象/切标签/stale 回收旧草稿，Export 只读已接受值；统一标签/数值/滑块/重置/关键帧位置 |
| FC-07 中：保存与恢复呈现 | 已有多标签隔离与恢复保护，不是待重建能力 | 清楚显示工程路径、dirty、保存结果、恢复保护异常与可执行恢复动作；恢复和 Recent 不混同；Save/Open 失败不清 dirty、不关闭标签，不新建第二 recovery owner |
| FC-08 最高：完整交付 | Movix 有基础 MP4 冻结导出、安全覆盖、取消/重试和打开输出；专业 preset/队列/完整 report 未完成；FilmCraft 有集中交付入口 | 按 Export PRD 做本地审阅/分享、受控高质量母版与字幕用途预设、合法参数、显式 Sequence In/Out、预检、预览/摘要、估算、可见等待队列、Quick Export、近期终态摘要与完整报告保存；只承诺真实 backend 支持的组合，不做假 codec 或上传入口。详情见 §9.5 |
| FC-09 中：工作区与密度 | Movix 有 splitter 与应用级布局记忆；FilmCraft 有命名工作区 | 提供剪辑/调色/音频/交付任务布局与保存、恢复默认/已保存布局；恢复隐藏面板后焦点可达；切布局不改 Project/history/dirty，不清任务。导入/编辑/导出入口须复用同一 Workspace/任务，不另建产品路线 |
| FC-10 高：样式与文字质量 | 已有语义 token；Welcome/设置存在硬编码混合文案；现有 offscreen 截图有方框字形 | 沿现有视觉 authority 统一颜色/边框/间距/控件/字体角色，静态文案收进 Qt i18n；核查字体加载与字形覆盖，使用独立文字/字形与像素证据。截图缺陷不能直接认定正式窗口有同样故障；查明根因后修复对应路径并重拍 |

### 9.4 UI 样式和交互统一标准

- 保留 Movix 深色/紫色及现有 ADR-0005 视觉 authority；普通面板降低边框
  噪声，让视频与时间线成为中心。强调色用于焦点、选中与合法投放等状态。
  素材、音频、效果颜色保持语义区分；拒绝同时给文字/图形，不只变红。
- 复用唯一 token、QSS 和既有 Timeline 投影；不增加平行主题/translator。
  普通参数用紧凑一致的标签、数值、滑块、重置与关键帧行；高级技术项折叠。
  不机械套用营销网页字号或把所有 NLE 控件改成大按钮。
- 保持既有最小窗口约束；检查 1200×720 与 1600×900、文字扩展与滚动，
  高频操作不能被挤出且无入口恢复。命名工作区不强制引入任意浮动 Dock 重构。
- 选中即说明当前对象；拖动显示最终落点/范围和吸附依据；锁定、离线、
  不适用、无选择或 stale 显示具体原因及下一步。
- 参数预演与接受分离，鼠标/键盘遵守同一提交规则；Escape、丢失目标和
  切标签均结束手势，迟到 release 不提交。保留文本输入快捷键与模态门控。
- 导入成功定位素材，添加效果后找到属性，导出成功定位输出；打开输出失败
  单独反馈，不能反转导出成功。完成、取消、拒绝、失败均提供诚实状态。
- 本轮只覆盖所改控件的可达性、焦点与状态辨识，不自动重开 Context 中
  延期的完整无障碍项目、Light 主题或全局运行时语言切换。

### 9.5 导出交付的具体边界

Export 产品需求是范围和语义 owner；先核实已有实现，避免重复新增。
本轮对齐应形成可实际操作的交付页：

1. 启动前呈现用途预设、目标、尺寸/精确帧率、音频、字幕方式、范围与
   时长摘要；支持时给估算大小并标为估算，无法可靠估算时说明不可用。
   Quick Export 复用同一预检、冻结请求和协调器。
2. 全节目与显式 Sequence In/Out 使用领域精确区间；不能把选择、播放头、
   工作区或导航范围隐式当作输出范围。字幕 burn-in/SRT sidecar 按 PRD
   和实际 backend 能力交付，不复制 FilmCraft 的未经接受范围。
3. 用途预设有清楚名称及受控参数，修改后能识别自定义设置；实现复用预设
   保存/管理。新增 codec/provider/依赖前按仓库规则评估；无法支持的格式
   明确拒绝，不能保留可点击的假入口或静默换 codec。
4. 队列显示等待、运行、取消中与终态，支持合法的取消/移除/重试和顺序
   管理；按 PRD 区分原冻结任务重试、当前工程新任务及旧版本新目标。
   后续编辑和 preset 变化不改已冻结任务；跨标签关闭/退出继续走唯一
   Workspace 协调。队列 owner、持久化、资源生命周期有未决项时先在
   现有 Contract/Architecture 内解决，不能先造第二任务系统。
5. 近期终态摘要跨重启，完整报告由用户显式保存；记录真实输出、参数、
   输入版本和失败/清理信息。摘要不承诺跨重启恢复执行，除非有效 PRD
   明确要求；报告不是 Project truth，不清 dirty。
6. 保留新目标 no-clobber、常规覆盖确认/复查/同目录原子替换及已接受竞争
   窗口；多文件逐文件原子交付与部分结果按 PRD 报告，取消不冒充完成。
   至少用真实 backend 导出并探测/解码验证时长、画面、声音和字幕结果。

不包含云上传、平台账号、FTP、远程渲染、全格式编码器集合或复制 FilmCraft
品牌资产。FilmCraft 截图上的平台列表不能扩大 Movix 的本地交付边界。

### 9.6 同一任务的实施顺序与停止线

这是一个完整目标，可在同一任务内连续完成调查补证、具体决策、契约更新、
实现、验证、复审与交付，不因步骤标签或长度机械拆对话。

1. 重核基线与已有能力，读取本节及对应 owner；把每项标为已满足、需修改
   或具体阻塞。已满足项保留有效证据，不为“对齐”重写。
2. 首先处理会改变后续实现的具体决定：新建帧率/确认规则、Recent/布局
   偏好、Export 队列与预设 owner。边界已有答案直接用；确有新公共边界、
   持久 schema 或跨 owner 事务时使用 repo-local movix-strategy，同任务
   完成必要记录。本文不替代接受门，不授权绕过有效来源实质冲突。
3. 完成首页/新建与导出交付，再完成素材整理、选择与参数一致性，最后
   统一任务布局、视觉和字体；各步可穿插依赖准备，但不能留下假 UI。
4. 所有 owner/schema/writer 切换与真实 consumer 原子接线；不制造双 owner、
   fallback、兼容字段或测试专用生产入口。普通改动在现有 main 工作区进行。
5. 聚焦回归后完成跨域和全量门，逐项复审，原位更新实施状态和实际规则，
   交付真实 diff 与剩余环境证据。

停止线：范围外新 diff、暂存异常、受保护文件变化、明确文件归属冲突、
有效 Product/Architecture/Contract 实质冲突，或必须由用户选择的产品结果。
仅停止受影响路径，其余独立工作继续；不能因耗时长自行降为只写计划。
不自动委派 agent、创建分支/worktree、安装无关依赖、提交或 push。

### 9.7 验证、完成条件与证据清单

复用 `tests/ui/support/semantic.py` 的真实 Workspace/Timeline/Media/Preview/
Source Driver；纯 owner 测试与真实 UI 意图测试分层，不直接调用私有 handler
冒充用户操作。任务文件及 TMP/TEMP/TMPDIR、pytest basetemp、bytecode cache
全部按 AGENTS.md 放在本任务 `tests/.tmp/` 下。

| 场景 | 必须观察的结果 |
| --- | --- |
| 创建与重开 | 常用精确帧率/横竖画幅可创建，非法值/取消/覆盖取消无副作用；Save-Reopen 保留值；Recent 打开/缺失/坏文件不产生假标签 |
| 素材导入与整理 | 视频、音频、图片及失败项；当前箱归属；多选拖箱、非法层级拒绝；筛选组合；Undo/Redo/保存重开 |
| 实际剪辑 | Source In/Out 放置、多轨素材、Split/Delete/Move/Trim/吸附/磁性、转场、字幕、效果、关键帧、音量；工具/快捷键与焦点一致 |
| 草稿与隔离 | 连续预览到一次提交、Escape/锁轨/目标变化取消、切标签与迟到事件无副作用；导出不消费草稿 |
| 保存与恢复 | dirty 与路径正确；保存失败保留编辑；现有恢复回归不退化；Recent/恢复各走原 owner |
| 导出 | 各实际支持用途/范围/字幕组合；真实文件探测与解码；队列冻结后编辑不改变任务；取消、原任务 Retry、当前版本新建、目标冲突、部分失败、输出打开失败及报告保存 |
| UI | 两种窗口尺寸的真实 Qt 渲染；焦点、禁用原因、文本扩展、字形、选中/hover/拒绝；布局切换/保存/重置不改工程；中英文静态文案 |

局部实现跑受影响域/Contract/dependency；consumer 接线跑跨域集成与旧路线
删除扫描；owner/schema/公共 API 变化跑完整 pytest、round-trip 与公共导入。
检查 `__all__`/API Map 是否需要更新，执行 `git diff --check` 和最终归属审计。
不要为纯样式细节添加只复述实现的测试，也不要为测试绿色保留第二路线。

完成条件：FC-01～FC-10 均有已满足证据或实际实现与验证；核心“新建→导入→
整理→剪辑→保存重开→导出→定位结果”跨域用例通过；没有占位、假格式或
已知 consumer 缺线；必要 Contract 与真实实施状态同步。尚有必需代码或
自动测试缺口时不能声称全部完成，也不能把环境延期当作功能失败。

用户已授权可自动断言的产品场景以真实控件/Qt 渲染/真实 backend 自动验收，
不重复等待人工确认。未覆盖的物理声音、native dialog、DPI、设备和严格性能
单独列出，不虚报通过。若用户说明 SSH，正式可见窗口相关证据标 DEFERRED。

累计正式入口复验单（仅未被自动证据覆盖的部分需要补验）：

| 能力 | 正式命令/fixture/环境 | 精确步骤与预期 | 检查与证据边界 |
| --- | --- | --- | --- |
| 首页/创建/素材 | 本地 Windows console，`movix`；任务 `tests/` 内视频/音频/图片 | 新建不同帧率/画幅，导入，拖放归箱，关开工程并从 Recent 重开；路径/内容/设置一致 | native dialog 取消/覆盖、字体/DPI；控制台无 traceback |
| 剪辑/布局 | `movix PATH_TO_PROJECT`；保存的多轨验收工程 | 选中、拖动、裁剪、转场、音量、参数 Escape；切工作区、调整窗口及重置；反馈与提交一致 | 真实鼠标 hover/焦点、多显示器/DPI；声音须真实设备另验 |
| 导出交付 | 同上；真实 backend 可用 | 范围与字幕输出、入队后继续编辑、取消/重试、打开文件与目录；输出属于冻结版本 | native 路径窗口、实际播放器与声音；检查文件/report 和控制台，不由 offscreen 冒充物理证据 |

### 9.8 一次性完整任务提示词

以下可直接复制到后续实施任务。文档是上下文入口，实际 authority 顺序仍遵守
AGENTS.md；执行者需读取 §9 全文，不能只根据提示词摘要实施。

```text
请在当前 Movix-V2 工作区完成 FilmCraft 全流程对齐的完整实施任务。

先完整读取 AGENTS.md、docs/PROJECT_CONTEXT.md，再读取
docs/product/DESKTOP_EDITING_INTERACTION_AUDIT.md 的 §9 全文及 §7/§8
已有交互规则，从 docs/DOCUMENTATION_INDEX.md 定向进入受影响 Product、
Accepted Architecture 和 Contract。FilmCraft 参考仓库是 E:\projects\filmcraft，
只读使用其源码与截图；不复制品牌资产，不修改该仓库。

授权本任务修改 Movix 的相关 Product/Contract/Architecture、生产实现、
调用方、Qt i18n、测试与必要导航文档，在一个任务内完成具体决策、实现、
验证和复审。默认现有 main 工作区串行开发；不创建分支/worktree，不委派
agent，不暂存、commit、merge、rebase 或 push。不触碰未核实归属的既有改动。

完整目标是 §9 的 FC-01～FC-10：最近工程与首页；清楚的新建表单、常用
精确帧率/画幅和高级设置；导入批量反馈；素材箱树/拖放归属与紧凑列表；
剪辑入口、对象选择与 Inspector 一致性；各面板参数草稿/提交/取消一致性；
保存恢复状态清晰；完整本地交付页、用途预设/管理、显式范围、预检/摘要/
可靠估算、等待队列、Quick Export、近期终态与完整报告保存；命名任务
工作区保存/重置；沿现有主题统一密度、状态、Qt i18n 和字体质量。
已实现项先核实并复用，只补真实差距，不重复实现或回退现有交互。

固定 30/1 和 Confirm Canvas 是现有契约，改变前须同任务解决具体设计并
同步受影响真实来源与测试；新公共边界/schema/跨 owner 事务按 repo-local
movix-strategy 处理，已有 Accepted 答案直接执行。不要把调查建议直接当
Accepted；有实质来源冲突或必须用户决定的问题才精确提问，同时继续独立
工作。不要为常规实现、补文件清单或重复设计标签要求再次授权。

必须保持唯一 Core/Project/history、媒体 admission、Qt translator 与主题
owner、Workspace lifecycle、冻结任务和安全发布边界。导出严格遵守 Export
PRD：不静默换 codec，不消费未提交草稿，不把选择/播放头隐式当范围，
不改变已冻结任务；Retry 与当前工程新建分开。不做上传、远程渲染、AI、
引擎重写、Light 主题或完整无障碍重开；不以假入口/fallback/双 writer
制造完成。新增依赖先按仓库规则评估，不盲抄 FilmCraft 格式集合。

按 §9.6 的依赖顺序持续实施，不停在计划、调查或第一小批。复用语义 Driver，
覆盖 §9.7 的完整新建→导入→整理→剪辑→保存重开→真实 backend 导出→
定位结果，以及拒绝/取消/stale/跨标签/失败/重试。完成聚焦、跨域、所需
全量 pytest/round-trip/公共导入、真实 Qt 渲染、diff 与归属审计。临时
文件及测试环境严格使用 AGENTS.md 指定的任务 tests/.tmp/ 路径。

用户已授权以可自动断言的真实控件、Qt 渲染和真实 backend 结果替代其
人工观察，不重复等待确认。物理声音、native dialog、DPI、设备与严格性能
未覆盖部分如实列出；SSH 下按累计复验单 DEFERRED，不虚报也不暂停可执行
自动验证。若有真正阻塞，交付已完成 diff、证据及具体剩余条件。

结束前原位更新 §9 的实际实施状态/规则与证据入口，必要时更新 Context
的一条能力/缺口摘要。最终按 FC-01～FC-10 逐项给出完成证据、修改文件、
测试结果、未覆盖风险和下一安全动作；保持全部任务改动未暂存供复审。
只有全部必需实现与自动验证完成，才称“本次对齐完成”。
```

### 9.9 实施状态（2026-11-01）

本节记录 FC-01～FC-10 的真实状态、证据入口与剩余条件；未完成项不得按“已对齐”阅读。
本轮只改 Qt/应用偏好与相应 Contract/Product 文本，没有新 Project schema、没有第二
owner、没有为测试新增生产入口。

| 编号 | 状态 | 本轮实际交付 | 证据 | 剩余条件 |
| --- | --- | --- | --- | --- |
| FC-01 首页与最近工程 | 已交付 | 唯一 application-private `_RecentProjectsOwner`（`src/movix/ui/qt/_recent_projects.py`）拥有排序/去重/12 条上限/移除与严格 JSON codec；QSettings 适配器与 per-application 绑定，未绑定（测试/直接构造窗口）时为 null owner，不写任何磁盘状态。Welcome 新增独立 `Recent projects` 分区（名称 + 父目录消歧、缺失/不可读标记与原因 tooltip、`从列表移除`），与恢复候选分区并列。点击条目走既有 `DOCUMENT_OPEN` 唯一 lifecycle（记忆路径即 exact target，不再弹路径选择），打开失败给出结构化原因且不产生假标签。New/Open/Save As 成功才记录；记录不进入 Project/history/dirty/revision。 | `tests/ui/test_qt_workspace_recent_projects.py`（owner 排序/上限/去重/移除/编码拒绝/缺失状态/写入失败，真实 Welcome 列表的键盘激活打开、缺失条目失败解释与移除、路径状态栏） | 真实鼠标 hover/DPI 与原生目录选择仍未在物理窗口验证（`DEFERRED`）；列表尚未显示"最近使用时间"文本（排序已按时间），也不支持列表内直接打开到指定标签位置 |
| FC-02 新建工程 | 已交付 | 单一 `_NewProjectDialog`（`src/movix/ui/qt/_workspace_new_project.py`）同屏组织名称、位置（含目录选择）、横/竖/自定义画幅、常用精确帧率（23.976=24000/1001、24、25、29.97=30000/1001、30、50、59.94=60000/1001、60 与自定义精确有理数）和高级精确设置；表单有效即确认，`Create` 直接提交，不再有独立 `Confirm Canvas`，也不再固定 30/1。无效字段禁用 `Create` 并给出 typed 原因；取消、无效、覆盖拒绝均零副作用。名称校验与 exact target 共用唯一 `_project_stem()` 归一：最多去掉一个大小写不敏感的 `.movix` 后缀（`plain`、`name.with.dots`、`with.movix`、`with.MOVIX` 均有效），后缀之后为空（`.movix`/`.MOVIX`）在表单内以可翻译字段错误拒绝，`Create` 禁用且不关闭 dialog、不 dispatch、不产生文件或标签；dialog 默认标题走 Qt i18n（zh_CN 为“新建工程”）。`.movix` exact path、覆盖确认、stale token、单事务与合法图校验全部保留。旧 `_ProgramSettingsDialog` 与 `_choose_new_path` 已删除，不存在第二路由。 | `tests/ui/test_qt_workspace_commands.py`（对话框有效/无效矩阵、精确帧率、连续 dialog 隔离、单一 continuation、覆盖拒绝、取消零副作用）、`tests/ui/test_qt_workspace_welcome.py`、`tests/ui/test_qt_workspace_window.py`、`tests/ui/test_qt_timeline_playhead_transport_semantic.py`、`tests/ui/test_program_monitor_refresh.py` | Product/Contract 已同批更新：[DOC-001](../product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)、Workspace §6.3、[Workspace Lifecycle §13.2.10](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 的 2026-11-01 修订。物理窗口下的原生目录选择与 DPI 仍 `DEFERRED` |
| FC-03 导入反馈 | 已交付 | 既有探测/流选择/审阅/重复识别与 `ImportMediaAssetsEdit` 原子提交未改；新增检查期进度文案（已检查/总数/就绪数）、提交摘要与面板批次结果（已导入/复用/排除数量 + 逐文件动作，逐文件明细在 tooltip），以及 `定位本次素材`：清除搜索/筛选/仅收藏并回到全部素材后选中本批身份。结果记录由 Workspace 在 `MEDIA_IMPORT` 真正 `committed` 后写入；取消、失败、stale 与跨标签都不写结果，也不替换上一批真实结果；复用不改变原归属、不新增 history。文案走既有 Qt i18n。 | `tests/ui/test_qt_media_import_review.py`（检查进度、逐项原因、Workspace 提交结果、stale 不更新结果/定位目标）、`tests/ui/test_qt_media_bins_semantic.py::test_import_into_the_browsed_bin_is_atomic`（批次结果、定位清过滤、复用零 history 且保持原归属）、`::test_import_result_belongs_to_the_tab_that_imported`、`tests/ui/test_qt_translation.py::test_media_organization_and_import_feedback_use_runtime_catalogue` | 结果标签只显示最近一批并在该标签内保留到关标签；没有“历史导入记录/撤销定位”概念。真实 native 文件对话框与物理 DPI 仍 `DEFERRED` |
| FC-04 素材整理 | 已交付 | 素材箱浏览从下拉框改为真实 `QTreeWidget`：根层“全部素材/未分类”+ 持久箱层级，节点身份用 `MediaBin.id`，键盘导航/展开折叠/空箱稳定，重命名只换文案并保留当前范围、展开与父子关系；面板窄时同一棵树改为列表上方的单列窄带（只是响应式呈现，不是第二套导航），Asset 工具栏按实际工具栏宽度恢复文字标签。新增卡片/紧凑列表切换（同一 `_MediaGridView`、卡片、选择与拖放 owner，session-only，不重建卡片、不改 Project/history/dirty）。素材拖放归属：卡片/紧凑列表选择拖到素材箱或未分类，单选/批量都经一个既有 `MEDIA_MOVE_ASSETS` 事务（一次 Undo/Redo、保存重开保持）；拖动时保留批量选择，悬停用既有 palette highlight 且离开/结束即清除；取消、释放在树外、目标过期与跨标签不提交归属事务（过期只显示既有结构化提示；树外释放到 Timeline 仍走原拖放路径）；整理不依赖 Timeline 媒体准入，原 Media→Timeline 拖放不变。 | `tests/ui/test_qt_media_bins_semantic.py`（树的键盘导航/展开折叠/重命名身份保持/空箱浏览与落点/拖放到箱与未分类/批量一次事务与 Undo/取消与树外释放零事务/无 Timeline 身份仍可整理/紧凑列表共享选择/窄面板）/ `tests/ui/test_qt_media_panel_grid.py::test_narrow_panel_keeps_every_asset_action_inside_the_toolbar`、`tests/ui/test_qt_workspace_layout_geometry.py`（两种语言、1024×680/1280×720/1920×1080 与窗格极值无越界） | 拖放不做循环/深度校验的第二套实现（非法目标由 Core/Router 结构化拒绝，UI 只提供合法箱/未分类落点）；手动箱重排、智能/自动分类、跨工程素材库与真实鼠标多选/DPI 仍不在本增量，物理 GUI 复验 `DEFERRED` |
| FC-05 剪辑发现性与手势 | 核查通过（无新增实现） | 逐项核对“要求→正式入口→现有测试→实际缺口”后未发现需要修改的实现缺口，因此不改领域语义：①发现性与状态：Product Menu `File/Edit`、Timeline 工具按钮与 `QAction` 快捷键共用同一命令身份，`F1` 快捷键参考表由真实 `QAction.shortcuts()` 与 Timeline-focus 键位生成（含别名）；禁用时菜单/按钮 tooltip 与 statusTip 都是同一结构化原因。②焦点：`Ctrl+B`/Delete/Space/Ctrl+Z 等在 `TEXT_INPUT`/IME 下由字段自己处理，`QAction` 保持严格 focus-local 禁用；显式 Timeline 工具按钮只忽略“输入归属”类原因，点击先把字段自身提交边界与焦点移入 Timeline 再 dispatch。③选中/移动/裁切/吸附：ghost、吸附反馈（kind/edge/x/time）与释放后提交位置来自同一 app final-state 计划；拒绝（锁轨/边界/stale）零事务。④Escape/Undo/Redo：手势取消零事务、一次手势一个 history，`media_drag`/`timeline_drag` 的 Escape 仲裁成对恢复。⑤Inspector 身份：单视频 Clip → video/keyframe/effect/color 页；单音频 → audio；多选 → 明确声明“object properties need a single selection”且不展示任何单对象值（画布批量变换仍走既有 `SelectionSummary` 与一次事务，不并入 Inspector）。核查补充两条真实控件回归：菜单项与 Timeline 工具按钮在文本焦点下投影不同的可用性但同源同因，以及快捷键在文本焦点下保持 inert。 | 既有 `tests/ui/test_qt_timeline_edit_tools_semantic.py`、`test_qt_timeline_clip_interaction_semantic.py`、`test_qt_timeline_snap_trim_semantic.py`、`test_qt_timeline_trim_semantic.py`、`test_qt_timeline_split_semantic.py`、`test_qt_timeline_ripple_roll_semantic.py`、`test_qt_timeline_slip_slide_semantic.py`、`test_qt_timeline_blade_semantic.py`、`test_qt_timeline_detach_semantic.py`、`test_qt_unicut_interactions_semantic.py`、`test_qt_inspector_navigation_semantic.py`（含新增 `test_product_menu_and_timeline_tool_share_one_split_command`） | 没有“多选共同值/混合值”编辑器：产品只在画布提供批量 Transform 手势，Inspector 对多选显式说明需要单选，不显示可能误导的单对象值；若以后要新增共同/混合字段编辑，属于新公共产品行为，需先走设计决定。物理 DPI、真实鼠标 hover/拖动与 native 菜单仍 `DEFERRED` |
| FC-06 参数编辑 | 核查通过（无新增实现） | 沿 §7.3 逐行核对：Transform/Opacity/Crop/Blur/Sharpen/校色/关键帧数值、音频 Track/Element 电平、LUT 强度、速度/定格等标量都用各自 `editingFinished`（Enter 或失焦）提交一次，同值第二次不产生事务；非法/不可解析/领域拒绝只回退该字段并保留其他合法字段；组合草稿（声道映射、cue、图文、节目设置）保留显式 Apply 与“修改尚未应用”反馈；连续拖动（滑杆、构图框、音量线、关键帧 lane）press 冻结目标、move 只预演、release 一次提交，Escape/目标失效取消且迟到 release 不提交；对象或 revision 变化丢弃旧草稿，切换标签不把旧草稿写入新目标；Export 只从已提交 Project 冻结请求，导出域没有草稿概念。 | 既有 `tests/ui/test_property_commit_boundaries_semantic.py`（含新增 `test_pending_scalar_draft_never_crosses_a_tab_switch`）、`test_qt_inspector_slider_semantic.py`、`test_qt_unicut_parameter_entries_semantic.py`、`test_qt_context_inspector.py`、`test_audio_mix_controls_semantic.py`、`test_qt_monitor_audio_draft_pcm.py`、`tests/ui/test_qt_delivery_semantic.py`（冻结请求） | 单值字段在切标签后仍保留未提交文本（不后台提交、不跨目标），没有独立“单值未应用”标记——§7.3 未要求，新增标记属新 UI 行为；物理设备/DPI 与严格性能仍 `DEFERRED` |
| FC-07 保存与恢复呈现 | 已交付 | 既有 exact-path 状态栏、标题 dirty、`Saved`/`Unsaved changes`、恢复保护状态与 `Retry recovery protection` 保留；新增**每标签持久 save attention**：Save/Save As 失败时记录该标签的真实 lifecycle 原因（session-only，不进入 Project/history/dirty），标签标题加 `!` 标记并把完整原因写入 tooltip，标题栏保存状态改为 `Save failed - unsaved changes remain`（`error` token），当前标签的状态栏说明不再超时消失；状态栏只投影当前标签：切到无失败的标签不继承上一标签的失败提示，切回恢复同一原因，成功 Save/Save As 或关闭标签同时清除该标签的提示；临时消息覆盖结束后仍恢复当前标签的持久 attention，且不无条件清除无关任务通知。保存失败保持 dirty、标签与 path 不变，Save As 冲突仍拒绝且不切路径/不写目标。失败组合文案走唯一 Qt translator。 | `tests/ui/test_qt_workspace_window.py::test_save_failure_and_save_as_conflict_preserve_exact_origin_state`（持久 attention、切标签隔离与状态栏、切回恢复、临时消息后恢复）、`::test_successful_save_clears_the_per_tab_failure_attention`（成功后清除 runtime/标签/状态栏/tooltip）、`::test_closing_the_failed_tab_clears_its_status_bar_attention`（关闭标签清除）、`::test_partial_save_failure_reopens_replacement_and_never_resaves_success`、`tests/ui/test_qt_workspace_recent_projects.py::test_status_bar_shows_the_exact_current_project_path`、`tests/ui/test_qt_workspace_layout_geometry.py`、`tests/ui/test_project_recovery_semantic.py` | 恢复保护的进一步分区文案与 Save/Open 失败的额外快捷动作未新增；物理 native 对话框与 DPI 仍 `DEFERRED` |
| FC-09 工作区与密度 | 已交付（内置预设） | 唯一 `_WorkspaceLayout` 新增内置任务布局 `edit/color/audio/delivery` 与 `Restore Default Layout`：只重排既有 Media/Program/Dock/Timeline 面板比例并确保属性 Dock 可见，不新增 Panel、不隐藏任务、不改 Project/history/dirty/selection/playhead/Program/Sequence，不新建第二 layout owner。入口为 Product Menu 的 `Workspace` 子菜单（四个可勾选预设 + 恢复默认），未新增快捷键；应用级偏好 owner 升到 v5 并在同一记录中拥有 `task_layout`（v5 是唯一 reader/writer；退役 v2/v3/v4、未知版本与损坏值安全回落默认且不回写，未知 identity 回落 `edit`，写失败恢复旧值）。切换对窗口内所有标签生效，新标签沿用持久 identity 与比例；手动拖动 splitter 后仍保留所选 identity、比例以用户为准。依 Product `WS-001`，用户自定义布局/任意 Dock/多窗口属于未决 P1 范围，本轮不实现。 | `tests/ui/test_qt_workspace_layout_presets.py`（菜单结构、切换、恢复默认、Project/history/selection/playhead 不变、持久 identity 与后续标签）、`tests/ui/test_workspace_layout_preferences.py`（v5 往返、退役/未知版本拒绝且不改写、非法 identity、写失败恢复）、`tests/ui/test_qt_workspace_layout_geometry.py`（en/zh_CN、1024×680/1280×720/1920×1080 与窗格极值无越界）、`tests/ui/test_qt_workspace_window.py` 既有 splitter/布局回归 | 物理 DPI、真实鼠标拖动与多显示器仍是环境 `DEFERRED`；用户自定义/覆盖/命名保存语义等待 P1 详细需求，不在本轮 |
| FC-10 样式与文字质量 | 已交付（文案/密度/状态统一） | ① **catalogue 上下文归一**：7 个 authored 上下文名与运行期类名不一致，导致整块界面回落英文——`_MediaBinNameDialog`/`_MediaBinDeletionDialog`/`_MediaAssetInfoDialog` → 去掉前导下划线，`_ClipCompositingPanelAlignment`/`_ClipEffectsPanelTooltips`/`ReferencePreviewPanelAnimationPreset`/`WorkspaceWindowCanvasEntries` → 合并回其组件类；② 新增 252 条 zh_CN 译文并 `lrelease` 重建 `movix_zh_CN.qm`（2273 条 0 unfinished）：Welcome 恢复区、窗口标题栏 `Workspace` 菜单与保存失败标记、Media bin 三个对话框、Source Monitor `Overwrite`、Source 音频流选择、`Record range`、Clip 效果栈 kind 名、裁剪/遮罩字段可访问名、Inspector 内 Program settings 字段/按钮/校验、Exit 聚合对话框全文、Diagnostics 对话框全文、Export/Delivery 73 条失败词汇与 3 条内置预设摘要；③ **内部标识不再作为用户文案**：Program settings Apply 的 tooltip 与反馈复用既有`_COMMAND_REASON_USER_TEXT`（原 `modal_active`/`ime_composing` token）；Exit 对话框依赖行按 `WorkspaceOperationKind`/`ProjectSessionStatus` 生成译后状态、任务行kind 同样译后（原 `export: running`）；Delivery 阻断行去掉 `[code]` 前缀；Export 面板错误行只显示可读消息，code/phase 只留在 tooltip；Preview 舞台失败只显示译后原因，`ERROR [kind/code]` 仅保留在诊断文本/tooltip；Crop/Mask 可访问名改用译后字段标签（原 `Crop center_x`）；④ **密度与空状态**：恢复/诊断对话框标题改用 QSS `QLabel#movix-recovery-heading`/`#movix-diagnostics-heading`（删除两处内联 `font-size:20px`），Media Panel 无匹配结果页新增既有 token 样式的下一步提示，Media Panel 主按钮 `Add to Timeline` 统一为与命令同源的 `Append to Timeline`。未新增状态层、第二 translator、调色板或领域行为。 | `tests/ui/test_qt_ui_text_consistency.py`（catalogue `(context, source)` 可达性静态门 + Media bin/Exit/Program settings/Diagnostics 真实控件 zh_CN 断言 + 失败词汇与内置预设摘要全量译后断言 + `.qm` 与 `.ts` 一致性 + 无 catalogue 时回落原文）、`tests/ui/test_qt_translation.py`、`tests/ui/test_qt_workspace_layout_geometry.py`（新增 1200×720 最小支持尺寸）、`tests/ui/test_qt_workspace_window.py`、`tests/ui/test_qt_workspace_commands.py`（Program settings 校验文案与 modal/IME 反馈不再是 token）、`tests/ui/test_qt_delivery_semantic.py`、`tests/ui/test_qt_media_bins_semantic.py`、`tests/ui/test_qt_preview.py`、`tests/ui/test_qt_media_panel_grid.py`、`tests/ui/test_qt_semantic_theme.py` | 物理窗口的 DPI/hover/native 对话框与字体后端仍 `DEFERRED`；Light 主题与运行时语言切换不在范围；codec/能力名/日志路径/用户数据按规则不翻译。`movix.app` 观察字段`display_label`/`wait_summary`/`action_summaries` 仍为英文展示文本，但 Exit 对话框已不再渲染它们（改由枚举 + 唯一 translator 生成），后续新增 task kind 的生产者仍须经同一 translator 输出自身标签。 |
| FC-08 完整交付 | 已交付（含复审返修） | 唯一 `movix.export.delivery`（用途/preset/设置/显式 In/Out/冻结请求/按 `DeliveryTargetKind` 的目标布局）、`delivery_tasks`（应用会话 `DeliveryTaskOwner`：queued→preflight→preparing→running→cancelling→succeeded/partially succeeded/failed/cancelled/stale，逐文件结果、Retry/旧版本新目标、20 项/30 天近期摘要与手动清除）、`delivery_report`（严格版本化完整报告 + 原子保存）。`ExportPlan.program_start` 支持显式范围；`ExportCoordinator.start` 接受冻结 plan/job_id；Qt `ExportPanel` 提供用途/预设（保存/删除/恢复）、全 Sequence 或精确 In/Out、caption 策略、检查、加入队列、Quick Export、队列排序/移除/重试/报告/清除近期；成片 + SRT 逐文件原子发布与 part-success；全部新增文案走 Qt i18n（catalogue 2000 条 0 unfinished）。跨标签：队列全局唯一、origin 标签关闭即 stale、退出对话框汇总丢弃数量；整个任务（含 SRT 发布）占用唯一活动任务/slot/Close/Exit/取消，`PARTIALLY_SUCCEEDED` 只允许显式恢复失败目标（新请求、排除已发布文件） | `tests/export/test_delivery_models.py`、`test_delivery_tasks.py`、`test_delivery_report.py`、`test_delivery_backend.py`（真实 PyAV 30 帧范围 + 平移 SRT）、`tests/ui/test_qt_delivery_semantic.py`（16 项真实控件语义，含延迟 SRT 的 close/exit/cancel、字体失败但 SRT 成功、显式补交、跨标签）、`tests/ui/test_main_workflow_acceptance.py`（重开工程经真实交付面板提交并由真实 PyAV backend 完成任务/slot 释放断言）、`tests/ui/test_qt_translation.py::test_zh_cn_delivery_panel_strings_use_runtime_catalogue`；契约见 [Delivery Queue and Report](../export/DELIVERY_QUEUE_AND_REPORT_V0_1.md) | 正式物理 Windows 窗口/DPI/native 对话框与物理声音仍 `DEFERRED`；跨进程恢复队列、命名版本工作台、批量范围/多 Sequence、embedded captions 与云发布仍不在范围 |

本轮验证：`tests/ui/test_qt_workspace_commands.py`、
`tests/ui/test_qt_workspace_welcome.py`、`tests/ui/test_qt_application_entry.py`、
`tests/ui/test_qt_translation.py`、`tests/ui/test_qt_workspace_recent_projects.py`、
`tests/ui/test_qt_timeline_playhead_transport_semantic.py`、
`tests/ui/test_program_monitor_refresh.py`、`tests/ui/test_qt_workspace_layout_geometry.py`、
`tests/ui/test_qt_context_inspector.py`、`tests/ui/test_qt_window_chrome.py`、
`tests/ui/test_qt_semantic_ui.py`、`tests/ui/test_qt_semantic_theme.py`、
`tests/ui/test_property_commit_boundaries_semantic.py`、`tests/ui/test_project_recovery_semantic.py`、
`tests/ui/test_qt_media_bins_semantic.py` 与 `tests/app`（1546 项）全绿，证明状态栏路径标签
在 1024×680 / 1280×720 / 1920×1080 与 1.25 文字缩放下不越界（自实现左侧省略、文件名保留、
完整路径在 tooltip 与 `path_text`）。期间发现并修复了两个自引入缺陷：未知 QSS token
（`text_muted`，由主题校验门拒绝）以及路径标签误继承 `_LibraryDropTarget` 的
`@dataclass(frozen=True, slots=True)`。物理 DPI、原生目录选择与真实鼠标 hover 仍 `DEFERRED`；整条
`新建→导入→整理→剪辑→保存重开→导出` 已由 `tests/ui/test_main_workflow_acceptance.py`
以真实控件和真实 PyAV 后端覆盖（见本节 FC-07/FC-09/FC-10 实施），但物理窗口体验
未验收，因此**不得**宣称“本次对齐完成”。

复审返修（2026-11-01）：①`_NewProjectDialog` 的名称校验与 `project_path()` 现共用
`_project_stem()`，覆盖 `.movix`、`.MOVIX`、普通名称与带扩展名名称；后缀之外为空的
名称在表单内显示可翻译错误（`The project name must be more than the .movix
extension.`），`Create` 禁用、dialog 不结束、不 dispatch、不产生文件或标签。
②dialog 默认窗口标题“New Project”接入既有 Qt i18n，`i18n/movix_zh_CN.ts` 新增
`_NewProjectDialog`/“New Project”→“新建工程”与后缀错误两条文案，`lrelease` 重建
`movix_zh_CN.qm`（1895 条 0 unfinished）；`tests/ui/test_qt_translation.py` 断言经正式
调用方类属性创建的真实 dialog `windowTitle()=="新建工程"`，并断言无 catalogue 时回落原文。
针对性回归：`tests/ui/test_qt_workspace_commands.py`+`test_qt_workspace_recent_projects.py`
+`test_qt_workspace_welcome.py` 共 121 passed，`tests/ui/test_qt_translation.py` 31 passed。

FC-08 实施与复审（2026-11-01）：本轮在既有 Export coordinator/plan/publication 之上增加唯一交付层
（`movix.export.delivery`、`delivery_tasks`、`delivery_report`）和 Qt/Workspace composition，没有建立第二导出路线、
第二 Project writer、兼容 fallback 或测试专用生产入口。`ExportPlan` 只新增 `program_start`（全 Sequence 仍为 0）；
`ExportCoordinator.start` 只新增可选的冻结 `plan`/`job_id`。全局单 active Export、per-tab coordinator、Workspace
lease/Close/Exit 语义保持不变；`EXPORT_START` 在 slot 被占用时改为“冻结并入队”，并由 Workspace queue driver 在
slot 释放后驱动 origin runtime 执行。验证：`tests/export`（289 项）、`tests/app`（1546 项，含 `tests/app/test_workspace_commands.py` 103 项）、
`tests/ui`（2121 项，含 `tests/ui/test_qt_workspace_export_runtime.py` 31 项、
`tests/ui/test_qt_workspace_window.py` 205 项与 `tests/ui/test_qt_delivery_semantic.py` 16 项）通过；
i18n catalogue 由 `lrelease` 重建（2000 条 0 unfinished）。物理窗口/DPI/native 对话框、物理声音与严格性能证据
仍 `DEFERRED`。

FC-08 复审返修（2026-11-01）：①整个交付任务（成片 + SRT）纳入 Workspace 活动任务、全局 slot、Close/Exit 与取消
协调：SRT 发布期间任务保持 RUNNING/CANCELLING、`observe_exit_task` 仍有效、lease 直到全部目标 terminal 才释放；
`close()` 对非终态任务明确拒绝，延迟 SRT 完成/取消经 queued 回调回到 GUI 线程，不阻塞窗口。取消视频阶段不启动
SRT；取消 SRT 发布阶段等待真实结果，已真实发布的文件记录为 published，绝不虚报撤销。②视频/burn-in 与 SRT 分别
预检与执行：`DeliveryFrozenRequest.target_kinds` 显式记录目标集合；同时请求 SRT 时字体/字形不可靠只阻止视频目标并
记为 `export_caption_font_unavailable`，合法 SRT 独立发布并按逐目标事实聚合为 partially succeeded；请求级配置错误
（设置、主要轨、范围、目标冲突）仍整体阻止。③`PARTIALLY_SUCCEEDED` 提供唯一显式失败项恢复路径
（`redeliver_failed_targets`）：新 task/request 身份、只包含失败 target、排除已发布目标、重新确认目标并完整 preflight，
不自动重试、不覆盖成功项；报告与 UI（“交付失败项…”）使用同一组事实。契约见
[Delivery Queue and Report §4.2/§5.1.1](../export/DELIVERY_QUEUE_AND_REPORT_V0_1.md)。复审回归：
`tests/ui/test_qt_delivery_semantic.py` 新增延迟 SRT 发布期间的 close/exit/cancel、字体失败但 SRT 成功（真实
Workspace partial）、显式补交失败 SRT（不重跑视频）、跨标签等待整个任务、视频阶段取消不发布 SRT、迟到 sidecar 结果；
`tests/export/test_delivery_backend.py` 以真实 PyAV 视频 + 真实 SRT 失败/补交断言已发布视频字节不变；
`tests/export/test_delivery_tasks.py` 覆盖失败项 target 子集与状态门禁。复审再返修（2026-11-01）：burn-in 字体/字形
可用性改为**实时环境观察**（`evaluate_burn_in_blocker`），不再写入冻结请求；视频启动/队列启动/失败项补交时重新观察，
恢复即可执行、仍缺失只失败该视频目标；sidecar-only 补交不增加字体/媒体依赖；已发布 SRT 不重写，原任务与旧报告保留
历史失败事实。真实 Workspace 回归：`test_redelivering_the_failed_video_uses_a_fresh_font_observation`（只恢复环境观察后
补交视频成功、原 SRT 字节不变、新旧任务/报告身份与事实正确）与
`test_redelivering_the_failed_video_still_rejects_a_missing_font`（仍不可用拒绝路径）；契约同步于
[Delivery Queue and Report §4.2/§5.1.1](../export/DELIVERY_QUEUE_AND_REPORT_V0_1.md)。全量：`tests/export` 289、
`tests/app` 1546、`tests/ui` 2121、`tests/tools` 65 通过。

FC-03/FC-04 实施（2026-11-01）：导入反馈与素材整理在既有探测/审阅/重复识别、
`MEDIA_IMPORT` 原子提交、唯一 Router 与 `MEDIA_MOVE_ASSETS` 之上接线，没有新增 Project
schema、公共 API、第二 writer 或第二导入/拖放路线。Media Panel 的浏览范围从下拉框改为
真实 `QTreeWidget`（持久箱身份、展开折叠、空箱、键盘），并新增卡片/紧凑列表切换；
素材拖放只改归属并保持批量选择。复审阶段发现并修复了两个自引入问题：①箱树固定宽度在
窗格极值把 Asset 工具栏挤出父容器（`movix-media-panel-sort-direction` / `recheck`
越界），修法是按真实工具栏宽度决定筛选行与文字密度，并在窄面板把同一棵树改为列表上方
单列窄带；②导入结果文本包含逐文件明细时会让单行标签长高，改为标签只画首行、完整明细
只进 tooltip。针对性回归：`tests/ui/test_qt_media_bins_semantic.py` 25 项、
`tests/ui/test_qt_media_import_review.py`、`tests/ui/test_qt_translation.py`、
`tests/ui/test_qt_media_panel_grid.py`、`tests/ui/test_qt_workspace_layout_geometry.py`
与 `tests/ui/test_qt_semantic_theme.py` 均通过；窄布局证据覆盖 en/zh_CN 与
1024×680 / 1280×720 / 1920×1080 及窗格极值。物理鼠标多选、native 文件对话框、DPI 与
真实拖动手感仍 `DEFERRED`。

FC-05/FC-06 核查（2026-11-01）：未发现需要修改的领域缺口，因此本轮不制造实现改动，只补两条真实
控件回归并复核既有证据链。核查覆盖 Product Menu/Timeline 工具/快捷键的同源命令身份与禁用原因、
`TEXT_INPUT`/IME 下的快捷键门控、选中/拖动/裁切/吸附的预演与提交同源、Escape 零事务与一次手势一次
history、Inspector 对象身份与多选“需要单选”的显式声明、§7.3 各字段提交边界与标签隔离，以及导出只
消费已提交 Project。补充回归：`tests/ui/test_qt_inspector_navigation_semantic.py::
test_product_menu_and_timeline_tool_share_one_split_command` 与
`tests/ui/test_property_commit_boundaries_semantic.py::
test_pending_scalar_draft_never_crosses_a_tab_switch`。针对性回归：
`tests/ui/test_property_commit_boundaries_semantic.py`、`test_qt_inspector_slider_semantic.py`、
`test_qt_inspector_navigation_semantic.py`、`test_qt_context_inspector.py`、
`test_qt_timeline_edit_tools_semantic.py`、`test_qt_timeline_clip_interaction_semantic.py`、
`test_qt_timeline_snap_trim_semantic.py`、`test_qt_timeline_trim_semantic.py`、
`test_qt_timeline_split_semantic.py`、`test_qt_timeline_ripple_roll_semantic.py`、
`test_qt_timeline_slip_slide_semantic.py`、`test_qt_timeline_blade_semantic.py`、
`test_qt_timeline_detach_semantic.py` 共 171 项通过。未新增多选共同/混合值编辑器、单值“未应用”
标记或任何第二套快捷键/参数/工具 owner。物理 DPI、真实鼠标 hover/拖动与 native 菜单仍 `DEFERRED`。

FC-07/FC-09/FC-10 实施（2026-11-01）：FC-09 依 Product `WS-001` 只交付**内置**任务布局
（`edit`/`color`/`audio`/`delivery` + 恢复默认），入口为 Product Menu 的 `Workspace`
子菜单，唯一 layout/preference owner 升到 v5（唯一当前 reader/writer）并在同一记录中持久 `task_layout`；用户
自定义布局、任意 Dock 与多窗口按 Product 仍属未决 P1，本轮不实现。FC-07 在既有
exact-path/dirty/恢复保护与 Retry 之上新增每标签持久保存失败 attention（标签标记与
tooltip、标题栏保存状态、不超时的状态栏说明）；状态栏只投影当前标签的 attention：
切到正常标签不继承上一标签的失败提示，切回恢复同一原因，成功 Save/Save As 或关闭
标签同时清除，临时消息结束后仍恢复当前标签的持久说明，且不会无条件清除无关任务
通知；不建立第二份保存状态 owner。FC-10 清理了主流程已知硬编码文案（Export
`_job_canvas`、Media Panel 试听 source、保存失败组合文案、任务布局菜单）并重建
`movix_zh_CN.qm`（2021 条 0 unfinished）。主流程自动验收为
`tests/ui/test_main_workflow_acceptance.py`：真实 Workspace 控件完成新建（在正式 New
Project 表单填入名称、经真实的目录选择控件设定位置并点击 Create）→真实导入→建箱并
入箱→Media Panel 拖放至空 Timeline（同一事务建轨）→播放头分割→保存（v0.18 内容
断言）→关闭重开（归属/片段/路径一致）→在正式交付面板设置显式 Sequence In/Out 0–30
并提交目标，经既有 Router、`DeliveryTaskOwner`、Workspace export slot 与真实 PyAV
后端完成任务，验证终态、输出文件、解码 30 帧与预设尺寸，并确认 slot 与活动任务已
释放；native 路径选择只在该边界提供受控目标。该端到端用例通过。针对性
回归：`tests/ui/test_qt_workspace_layout_presets.py`、`tests/ui/test_workspace_layout_preferences.py`、
`tests/ui/test_qt_workspace_layout_geometry.py`、`tests/ui/test_qt_semantic_theme.py`、
`tests/ui/test_qt_translation.py`（34 项）、保存失败/恢复相关 `test_qt_workspace_window.py`
用例、`tests/ui/test_project_recovery_semantic.py` 通过。物理 DPI、真实鼠标拖动/多显示器、
native 对话框与物理声音仍 `DEFERRED`；FC-10 的全仓文案/密度统一未完成，不宣称整个
FilmCraft 对齐完成。

FC-10 全界面文案与状态统一（2026-11-02）：本批只改 Qt 文案、样式与呈现映射，
没有新 Project/schema、公共 API、领域 owner 或第二 translator；`movix.app` 观察字段、
事务、history/dirty/selection/playhead、精确时间与帧率均未改动。问题清单按“正式入口 →
用户可见问题 → owner → 修复方式 → 验证入口”核对后收敛为四类：①catalogue 上下文与运行期
组件类不一致（整块对话框回落英文）；②缺译文案（含 73 条 Export/Delivery 失败词汇）；
③内部标识被当作正文（`modal_active`、`export: running`、`[code]` 前缀、
`ERROR [kind/code]`、`Crop center_x`）；④密度与空状态（两处内联 20px 标题、
Media Panel 无匹配结果页缺下一步、`Add to Timeline` 与命令语义不一致）。每项修复与
证据见本节状态表 FC-10 行；`tests/ui/test_qt_ui_text_consistency.py` 是新的回归门：
它按 `(context, source)` 校验 catalogue 可达性（这正是此前的失效点）、对 Media bin/
Exit/Program settings/Diagnostics 用真实控件断言 zh_CN 文案、校验 `.qm` 与 `.ts` 一致，
并在无 catalogue 时确认回落原文。物理窗口/DPI/hover、native 对话框与字体后端证据仍按
下节规则 `DEFERRED`，不以 offscreen 结果替代。

### 9.10 FC-08 一次性完整交付任务提示词

以下提示词用于一个完整实施任务。它覆盖 FC-08 的产品闭环；不把已有 Export
基础实现误报为完成，也不把 FilmCraft 的界面照搬为第二套导出架构。

```text
请在当前 Movix-V2 工作区一次性完成 FC-08“导出完整交付”。

先完整读取 AGENTS.md、docs/PROJECT_CONTEXT.md、
docs/product/DESKTOP_EDITING_INTERACTION_AUDIT.md §9.5、§9.6、§9.7、§9.10，
再读取 docs/product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md 全文中与 P0/P1、
EDL-REQ-001～EDL-REQ-008、EDL-REQ-024～033、EDL-REQ-070～079、Retry、
多文件交付、报告和验收场景相关章节；按 docs/DOCUMENTATION_INDEX.md 定向
读取 docs/export/EXPORT_PLAN_V0_1.md、EXPORT_COORDINATION_V0_1.md、
EXPORT_BACKEND_V0_1.md、ADR-0002、Workspace/Media/Timeline/Audio/Color/
Effects/Titles 相关 owner、当前 movix.export 与 Qt Export 实现、契约测试。
只读参考 E:\projects\filmcraft 的 export_mode.rs、preset/queue/report 相关
源码和截图来比较入口组织，不复制品牌、引擎、格式集合或第二任务系统。

授权在当前 main 工作区完成本目标的具体产品/Architecture/Contract 决策、
必要文档、生产实现、真实 consumer、测试、验证和复审。默认不创建分支、
worktree 或 agent；不暂存、commit、merge、rebase 或 push。任务开始必须核对
branch、HEAD、remote、status、cached/working diff 归属；不得覆盖共享工作区
已有改动，尤其是既有 animation fixture/vector JSON 改动。

目标用户结果：用户在当前工程中选择一个可理解的本地交付用途，确认目标、
范围、字幕和受控设置，看到完整预检与摘要后可以立即导出或加入当前会话队列；
用户可继续编辑、切换标签、保存或关闭其他标签；任务始终使用提交/入队时冻结
的 Project/Sequence、媒体 revision、节目设置、节目意图、范围、交付设置和
目标集合。完成后用户能定位输出、查看近期终态或显式保存完整报告；失败、取消、
stale、目标冲突、打开输出失败和部分多文件失败都要诚实、可恢复、不能污染
Project/history/dirty。

实现前先处理唯一的 FRONTIER：队列、任务摘要和报告的长期 owner、生命周期、
跨标签归属与持久化边界。优先复用现有 Export coordinator、immutable request、
preflight、publication report、Workspace task/diagnostics 与 Export Panel。
如果这些边界已有有效 Accepted 来源，直接执行；如果需要新跨 owner 公共边界、
持久 schema、跨标签事务或不可逆路线，使用 repo-local movix-strategy 在同一任务
完成决定与 owner 文档，并同步受影响 Contract/API Map/测试。不要新增 shadow owner、
双 writer、fallback、兼容字段、测试专用生产入口或未接线的 candidate DTO。

必须完成以下用户功能：

1. 交付用途与预设
   - 提供本地审阅/分享、高质量本地母版、字幕交付等实际支持的用途预设。
   - 预设只保存可验证的交付设置，不保存 Project、Sequence、目标路径或字幕轨身份。
   - 支持选择、收藏/管理（若 owner 已定义）、自定义设置识别、删除/恢复内置预设；
     不支持的 codec、尺寸、帧率、音频、字幕组合必须在启动前拒绝，不能静默换 provider、
     codec、尺寸、丢音频或省略字幕。
   - Quick Export 必须复用同一冻结、预检、coordinator、publication 和报告路径，
     不得建立第二导出路线。

2. 范围、目标与冻结摘要
   - 默认导出 Sequence 0 到节目内容结束时间；提供明确、精确、合法的 Sequence In/Out。
   - 不能把 playhead、Timeline selection、work area、marker、viewport 或空白导航
     隐式当成导出范围。
   - 启动/入队前显示工程、Sequence、Project/媒体版本、Canvas/帧率、音频 mix、
     Color/Effects/Titles/Captions、范围、用途、目标文件集合和实际能力摘要。
   - 未提交的参数草稿不进入冻结请求；用户取消确认不创建任务、不改 history/dirty。

3. Preflight 与执行状态
   - 启动前检查媒体 availability/binding/revision、字体、色彩、能力、权限、空间、
     目标冲突、参数组合和全部 sidecar 目标；把每个阻塞显示为 typed 可行动原因。
   - 状态必须区分 draft、queued、preflight、preparing、running、cancelling、
     succeeded、partially succeeded、failed、cancelled、stale；取消在真实 terminal
     前不能冒充完成。
   - 进度、阶段、取消和资源清理走唯一 coordinator；不以 spinner 或 UI 行号伪造任务真相。

4. 当前会话队列与任务动作
   - 支持可见等待队列、排序/移除（按有效 Contract）、开始/暂停或取消（仅提供真实
     支持的动作）、逐项状态、失败项重试和清理。
   - 未完成 queued/running 任务只存在当前应用会话；重启后不得显示为继续运行或恢复执行。
   - 跨标签切换、继续编辑、Undo/Redo、Save、关闭其他标签不改变冻结任务；关闭/退出
     必须遵守 Workspace 生命周期并保留诚实任务状态。
   - 原冻结请求 Retry 使用原 Project/媒体/目标/设置；“按当前工程重新导出”建立新任务；
     旧冻结版本改新目标也建立新任务，三者不得混称。

5. 多文件交付与发布
   - 在实际支持范围内提供成片 + SRT sidecar 等多文件交付；每个文件逐项预检、临时写入、
     原子发布和结果记录。允许部分成功时明确显示已发布/失败/未尝试，不能把 partial 当完整成功。
   - 保留现有 no-clobber、确认冻结 observation、发布前复查、同目录 temporary 原子替换、
     cleanup report 和已接受的外部竞争窗口。失败/取消不能覆盖旧目标或留下被误报的半成品。
   - Open Output/Open Folder 只在成功目标存在时启用；系统打不开输出时单独报告打开失败，
     不反转导出成功。

6. 近期摘要与完整报告
   - 跨重启只保留产品规定的有界终态摘要（20 项或 30 天先到即清理，可手动清除）；
     不恢复 pending/running 任务。
   - 用户可显式保存完整 report/receipt，记录冻结输入、版本、范围、设置、能力、每个目标、
     发布结果、失败/取消/stale 原因、清理结果和输出位置。报告不是 Project truth，不清 dirty，
     摘要清理不删除用户保存的完整报告；路径和敏感内容遵守 Diagnostics/隐私边界。

UI 采用现有 Movix token/QSS/i18n 和 Workspace composition：导出页应让用户先选用途，
再确认范围和目标，随后查看摘要、预检、队列与结果；普通设置与高级设置分层，状态颜色
同时配合文字/图标。保留键盘焦点、Escape、禁用原因、文本扩展和 1200×720 最小窗口约束。
不复制 FilmCraft 的 YouTube/Vimeo/FTP/平台账号入口，不做云上传、远程渲染、工程交换、
插件 provider、全格式 codec 集合或重新设计渲染引擎。

按真实风险完成 owner/schema/Contract/实现/consumer 的原子接线；导出、Preview、媒体、
字幕、音频、色彩和效果必须继续消费同一 Core/Program 语义。任何新的公开名称由 package
__all__ 显式导出并检查 API Map；仅私有 UI 状态不得进入公共 API。

验证必须包括：
 - 现有 export/core/program/media/preflight Contract 与失败矩阵；
 - 单任务完整冻结、编辑后不变、保存/切标签/关闭其他标签隔离；
 - 全节目、合法 In/Out、空范围/反向/越界拒绝；
 - 每个用途预设及非法组合 preflight；
 - 取消、失败、stale、目标冲突、空间/权限、Open Output 失败；
 - Retry 原冻结任务、当前工程新任务、旧版本新目标三条路径；
 - 队列排序/移除/取消/逐项失败/重试及重启后摘要而非任务恢复；
 - 成片、SRT sidecar、部分成功、原子发布、cleanup report 与完整报告保存；
 - 真实 PyAV/backend 输出探测/解码，确认视频时长、帧率、音频、字幕和目标文件；
 - 真实 Workspace 控件和现有语义 Driver，不能直接调用私有 handler 冒充用户操作；
 - 中英文 i18n、焦点/键盘、最小窗口与主题 token；
 - 受影响域、跨域集成、必要全量 pytest、round-trip、公共导入、旧路线删除扫描、
   git diff --check 和最终归属审计。

测试临时文件严格使用 tests/.tmp/<task-id>/，按 AGENTS.md 设置 TMP/TEMP/TMPDIR、
--basetemp 与 PYTHONPYCACHEPREFIX；任务结束只清理自己的临时目录，若环境阻止清理则
列出精确路径和原因。物理声音、native dialog、真实 Windows DPI/窗口、严格性能与设备
证据按累计人工复验单标记 DEFERRED，不能由 offscreen 冒充；其余可自动断言结果必须完成。

结束前更新 docs/product/DESKTOP_EDITING_INTERACTION_AUDIT.md §9.9 的 FC-08 状态、
docs/PROJECT_CONTEXT.md 当前缺口/能力摘要及实际 Contract/Architecture 导航；不要声称
FC-01～FC-10 全部完成，只报告本任务真实完成范围。交付必须列出修改文件、公开行为、
测试结果、未覆盖环境证据、剩余风险和下一安全动作。保持改动未暂存、未提交，等待复审。
```


### 9.11 剩余对齐任务提示词（可独立执行）

以下三组依次推进；每组只关闭实际完成的条目。共同前置：完整读取 AGENTS.md、
PROJECT_CONTEXT 和 DOCUMENTATION_INDEX，核验 main/HEAD/远端/暂存/工作树归属。
保留既有 animation fixture/audio vector 改动，不暂存、不提交、不 push。
按现有 owner 实施，不为 UI 新增 Project schema、双 writer 或第二路产品流程。

#### 任务一：FC-03/FC-04 导入与素材组织

```text
在当前 Movix 工作区完成 FC-03/FC-04：导入逐项进度和可解释结果，提交成功后的
批次摘要与定位素材入口；素材箱树形导航、展开折叠、拖放归属，以及卡片/列表切换。
先读本审计 §9.3/§9.9、MEDIA_ASSET_MANAGEMENT_REQUIREMENTS、MEDIA_PROBE_IMPORT、
MEDIA_BINS_AND_ASSET_METADATA 契约及当前实现。Core media_bins/Asset.media_bin_id
是唯一持久真相；浏览/展开/呈现/选择是 session 状态。复用既有 Review、媒体观察 owner、
MEDIA_IMPORT、MEDIA_MOVE_ASSETS 和 history；批量移动必须一个事务可撤销。
重复导入复用不得悄悄改变既有归属；取消/stale/失败不能虚报导入完成；异步结果不能跨标签。
拖放只搬归属，不改媒体、Clip 或 Timeline；原 Timeline 拖放继续可用。
复用语义 Driver 与真实控件测试树键盘导航、层级/空箱、拖放/取消/撤销、列表选择、
导入成功/复用/部分失败与定位、保存重开、多标签、中英文和窄面板。测试数据与缓存
按 AGENTS 放 tests/.tmp/。更新受影响契约、audit §9.9 和 Context 当前能力；交付精确
修改/测试/未覆盖项。允许实施以上范围及必要邻近调用方/测试；不允许任何 Git 写操作。
```

#### 任务二：FC-05/FC-06 剪辑与参数交互一致性

```text
核查并完成本审计 FC-05/FC-06，先定位现有 Product/Contract 与正式入口，建立验收清单，
逐项用真实 Workspace 控件验证剪辑工具可发现性、快捷键/焦点、选中/拖动/裁切/吸附反馈，
以及 Inspector 数值输入、连续拖动、Enter/失焦提交、Escape 取消、Undo/Redo 一致性。
只修复已确认缺口；复用唯一 editing transaction/history 与既有参数 commit boundary；
一次手势一个事务，取消零副作用，不建立并行快捷键/工具/参数 owner。
新增静态文案走 Qt i18n，样式走现有 token/QSS。用现有语义 Driver 覆盖真实入口、
边界/失败/多标签隔离和无副作用，再跑受影响 domain/跨域回归。更新 audit 实际状态与
Context 一条摘要；物理设备/DPI/native 环境证据如实保留。允许实施及必要邻近测试与
契约勘误，不允许暂存、提交、push 或扩大到新编辑模型/时间语义。
```

#### 任务三：FC-07/FC-09/FC-10 状态、布局与样式

```text
以本审计 FC-07/09/10 和当前 UI Foundation/主题/Workspace 契约为锚点，完成工程状态与
失败反馈、命名任务布局及恢复默认、静态文案 i18n、密度与视觉层级的一致性。
先区分已经交付的 exact-path 状态与残余项。复用唯一主题 token/QSS、translator 与
layout owner；命名布局仅编排既有面板，不新增 Project 字段或影子持久化 owner。
若现有 Product 未决定命名布局的存储/覆盖/恢复语义，首次写入相关实现前使用本地
movix-strategy 解决具体未决点，其余独立项继续。不做无关大重构或全面换肤。
通过真实 Workspace 控件/Qt 渲染验证最小窗口、中英文、长路径、空/忙/失败状态、
布局切换/恢复/多标签、键盘/焦点与主题校验；不得用 offscreen 冒充物理 DPI/native。
更新有效契约和 audit §9.9、Context 实际能力；交付修改/测试/风险及剩余环境边界。
允许以上实施，不允许任何 Git 写操作；不声称 FC 全部完成，除非每项都有证据。
```
