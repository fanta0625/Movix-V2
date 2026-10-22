# 2026-10-18 产品后续工作：累计正式入口验收

状态：**基础音频已有用户正式入口确认；静态合成、媒体组合筛选与常规导出覆盖采用用户授权的自动验收，具体执行结果见末节。**
用户于 2026-10-18 明确授权“涉及真实窗口体验的验收，可以直接用自动测试代替我的观察”。
因此，可自动断言的场景不再等待逐项人工确认；保留下方人工步骤供自选复验和历史证据定位。
自动结果仍只证明实际覆盖的逻辑、控件和渲染路径，不能冒充物理声音、真实设备/DPI或严格性能证据。

## 前置与正式入口

- 使用本地 Windows 物理 console、项目既有 Python/native/Qt 环境及可用音频设备。
- 从仓库根运行 `movix` 或
  `movix tests/fixtures/media/preview_project.movix.json`。
- 复合、多层或双源场景需导入两个可读视频和一个音频文件；输入使用
  `tests/fixtures/media/` 中可用的真实媒体。不要覆盖 fixture 或现有用户工程。
- Save As 和导出只写入自建 `tests/.tmp/manual-product-followthrough/`；
  该目录是可丢弃人工产物，验收完由操作者核实路径后清理。
- 检查默认窗口、最大化/还原、窄 Media 面板和正常 DPI；有条件时补混合 DPI。

## 本轮复审涉及的 Transform / Opacity / Preview

1. 打开工程，添加两个有重叠时段的视频 Clip。小素材默认原始 display 尺寸居中，
   大素材由 Canvas 裁切；上层素材边界外应透出下层，无层覆盖处为黑色。
2. 选中上层 Clip，经 Program Monitor 的编辑框移动/缩放，再经设置面板修改
   Transform 与 Opacity。框与数值同步；改变透明度可见下层。
3. Undo/Redo 恢复画面与数值。取消手势应零提交；锁轨后修改被拒绝。
4. Save As 到上述任务目录并重开，检查 Transform、Opacity 与画面保留。
5. 播放、暂停、拖动标尺连续 scrub、释放、Esc、切标签及关闭标签；
   确认最终画面/播放头/时间码一致，没有迟到画面写入另一标签。
6. 导出该重叠段并用独立播放器观察相同合成意图。该观察不扩展为跨端颜色一致性保证。

检查：窗口、轨道/Clip、选择/拖动、静态文字与表格线均可见，控制台无 traceback。
本轮补修的是 scrub 自动测试的真实 decoder 接线，不能据此声称新增物理声音或性能证据。

## 媒体搜索、排序与组合筛选

1. 导入 video-only、audio-only 和 AV 素材；将部分素材放入 Timeline，保留未引用素材。
2. 输入名称关键字并清空，切换名称/时长/导入顺序及升降序。
3. 组合类型、可用状态、已引用/未引用筛选；Video 包含 AV，Audio only 只显示无视频的音频素材。
4. 切换到无匹配结果，观察明确的无匹配提示，不能误显示“工程无素材”。
5. 选中素材后用筛选隐藏再恢复；在两个标签间切换，搜索、排序与筛选保持各标签独立。
6. 在可丢弃输入副本上构造缺失或修改并重新检查，观察对应可用性筛选更新；
   不对正式 fixture 或用户输入做破坏性修改。
7. 缩窄面板，确认三组筛选仍可操作、卡片与拖放不被遮挡；筛选本身不改变 dirty、
   history、Project 内容或磁盘媒体。未引用 Asset 移除继续使用既有确认入口。

## 导出常规覆盖

1. 正式入口导出到任务目录中新 `.mp4`，等待成功并用独立播放器打开。
2. 再选同一路径；确认框应显示准确路径，并说明复查与替换之间其他应用的改动可能被覆盖。
3. 先取消确认，旧输出保持不变且没有新 job；再次操作并确认，成功后新输出可播放。
4. 导出进行中在提交前取消，确认面板显示取消、旧文件保留、临时文件清理情况准确。
   已完成原子替换后到达的取消不能回滚或伪报旧目标保留。
5. 失败后的 Retry 应重新取得目标观察和覆盖确认；取消零副作用。
6. 在任务自建输入副本上选择当前节目输入媒体本身为导出路径；即使确认覆盖，也应明确拒绝，输入字节不变。

自动回归负责确定性验证：提交前 stale 拒绝、验证/发布前取消、原子替换失败、
新路径 no-clobber、最后复查后的已接受竞争窗口和替换后取消。
人工清单不要求靠手速构造竞态，也不承诺 CAS、断电持久性或尚未验证平台保证。
检查任务目录中无遗漏的 `.movix-*.tmp.mp4`，或面板准确报告未清理产物；控制台无 traceback。

## 视频转场完整闭环（自动验收）

状态：**已用真实 Workspace 控件、真实媒体、native 共享 compositor 与实际 Export backend 自动验收；正式物理 Windows 窗口体验、声音、DPI、native dialog 与严格性能仍 DEFERRED。**

1. 打开含两个同轨相邻视频 Clip 的真实媒体工程，选中出点 Clip，打开 Transitions 面板。
2. 选择 Cross Dissolve、对齐与 Sequence 帧时长，点击 Add；确认只产生一个 history entry、
   一次 revision、dirty 正确，Preview 在转场中点显示混合画面。
3. 改为 Before/After 或调整时长并 Update；Undo/Redo 精确恢复。
4. 选择 Fade From Color，输入纯色（默认黑色）并 Add；在首帧观察纯色覆盖，在 fade
   结束后观察 Clip 画面。Delete 后 Undo/Redo 生效。
5. Save 后重开，transition 的 kind/alignment/duration/color/绑定完整恢复，控件显示
   Update transition；多标签各自独立。
6. 对会破坏转场的 trim/move 先取消确认，Project/history 零变化；再选择
   “Delete transition and continue”，删除与结构编辑成为一个原子事务，Undo 同时恢复。
7. handles 不足、媒体 changed/offline/binding mismatch/decode failure、取消与 stale
   均整体拒绝或丢弃，不产生部分提交；locked Track 拒绝。
8. 用真实 Export backend 导出转场区间并读取输出中间帧，验证共享 compositor 的加权
   像素结果；active Export 使用冻结输入。

自动证据：`tests/ui/test_transition_edit_semantic.py`、
`tests/ui/test_transition_conflict_semantic.py`（含确认摘要）、
`tests/ui/test_transition_stale_semantic.py`（含解码中取消、迟到结果与媒体替换）、
`tests/app/test_transition_admission.py`（可取消后台 handle 证明与媒体 revision 身份）、
`tests/ui/test_qt_translation.py`（新增中文文案）、
`tests/export/test_transition_export_backend.py`、
`tests/program/test_program_transitions.py`、
`tests/media/test_transition_compositor_semantics.py`、
`tests/core/test_timeline_transitions.py`、
`tests/editing/test_timeline_transition_edit.py`、native Rust compositor tests。

## 保留的独立待验收范围

- 基础音频 level/meter/channel：正式入口、编辑、撤销、保存重开、导出试听与关键 meter/锁轨保护已由用户确认；未执行的扩展试听与设备矩阵见下节。
- AI 真实 provider 接入：用户明确跳过。
- Filmstrip、Waveform、双源切点和既有 Timeline 交互的未关闭项目仍由原 smoke 清单拥有；
  本轮通过不能扩大到未实际执行的项目。
- 严格物理 present、正式性能、native packaging、正式分发和完整产品验收未关闭。

## 自动验证临时目录清理

本轮 `tests/.tmp/review-followthrough-20261018/` 暂保留：自动审批审查拒绝了递归清理，
返回 `blocked by policy`。目录含测试日志、pytest 临时输入/输出与 bytecode cache，
不是 fixture、Contract 或正式人工证据。首次全量运行的两个旧覆盖断言已修改，
对应 Workspace 导出路径复验通过；首次失败后残留的执行会话已中断。
后续清理条件：确认本轮验证进程已停止，操作者核实绝对路径为
`E:\projects\Movix-V2\tests\.tmp\review-followthrough-20261018\` 后仅删除该任务目录。

## 音频 Element / Track 控制与 meter（基础验收 VERIFIED，扩展矩阵 DEFERRED）

前置：本地物理 Windows console、可用音频输出设备、当前 native 扩展已构建，
依赖安装与自动回归通过。使用正式 `movix`，不以临时窗口或 offscreen 代替。
夹具为 `tests/fixtures/media/audio_mix_controls_project.movix.json`，同目录真实
`av_sync_preview.mp4` 必须存在。当前保存态包含两条同名 A1 轨，各含一个 Audio
Element；额外 Element 已分离并移动到 104/25 秒，A2 为另一贡献。

```powershell
movix tests/fixtures/media/audio_mix_controls_project.movix.json
```

2026-10-18 正式入口复验：已在 Windows Console 会话启动上述命令，窗口标题为
`Movix - Movix Multi-audio Acceptance`。用户直接确认“窗口正常，能播放并看到电平”。
随后用户明确确认「电平/声道编辑、撤销、保存重开和导出试听」测试通过，并在最终
集中验收中确认以下四组均通过：mute/solo 后声音与 meter 一致；过载提示在降低电平后
保持、点击清除后恢复；暂停、seek、切标签后不残留旧电平；锁轨后不能应用修改。
上述实际执行的工作流记为 VERIFIED，基础音频人工门已通过。
未单独执行的无效声道物理试听、监听音量与运行中导出冻结、设备/DPI 等扩展细项
仍为 DEFERRED；对应确定性逻辑由自动回归覆盖，不据此扩大人工证据或关闭发布门。

1. 点击左侧导航栏「音频混音」（Audio mix），应自动展开「节目设置」并定位到音频
   控件，轨道选择框获得焦点；面板原先折叠或正显示导出时也应可直接到达。
   检查中文/英文静态文本、轨道与元素选择、字段、
   两侧电平条、数值与清除过载按钮；缩窄窗口、滚动设置区并检查文字/边界/布局与焦点。
2. 分别选择两条 A1 上的 Element：额外 Element 为 -6 dB、首个源声道送两侧。
   将其中一个调低 12 dB，另一个保持原值；点击 Apply 前声音、dirty/history 不变，
   点击后产生一次可撤销修改。Track 总电平再调低 6 dB，应影响对应轨的 Element，
   另一条 A1 与 A2 不变。核对 Undo/Redo，随后 Save As 到自选新文件并重开，值与声音保持。
   原先同一 Clip 内两个 Element 的人工细项需使用独立初始工程，当前分离态不覆盖该细项；
   对应自动回归保留在 `tests/ui/test_audio_mix_controls_semantic.py`。
3. 播放并观察 A1/A2/master 电平条和 dBFS：只有参与且实际播放到的块显示；
   mute/solo 后相应轨显示“已静音”/“未参与独奏”，master 跟随实际混合。
   增大 Element 与 Track 电平观察饱和前过载提示；降低后提示保留，明确清除后恢复。
4. 选择左源声道送两侧、右源声道送两侧和交换左右；对能明确辨认左右的真实 stereo
   素材监听确认（该声音检查不能仅依赖 tone 夹具）。自定义编号在 UI 为 1 起始，
   保存语义为 0 起始；无对应源声道的选择明确失败，不能静默落到其他声道。
5. 暂停、seek/scrub、跳至空白、切标签再返回、播放结束：不得显示未来峰值，
   不活动/不可用状态准确，旧 generation 的峰值不得闪回。锁定轨道后不能应用修改。
6. 导出同一工程并播放结果，与 Program 的电平和声道意图一致；
   改动应用级监听音量不得改变导出。导出期间继续编辑，已开始任务保持冻结参数。

检查控制台无 traceback，左右实际声音、设备、DPI/窗口及试听结果逐项记录；
自动回归只证明确定性值、history、DSP、接受身份和真实 Qt 控件接线，
不证明物理声道、响度交付、设备延迟、严格 present、性能或发布资格。
首次正式发布前按 ADR-0006 采用唯一 v0.7 reader；本轮不会自动迁移或修改用户旧项目。

## 音频本轮自动回归证据（2026-10-18）

- native release 构建及 DLL bundle 成功；Rust 单测 125 项通过。
- 完整 `python -m pytest -q --maxfail=8` 执行结果：4681 passed、6 skipped、
  1 failed、5 warnings。唯一失败为 Workspace 退出路径的源码检查：进程加载模块后
  删除无用 import，使 `inspect.getsource` 按旧代码行号读取新文件；不是退出行为失败。
- 固定源码后，新进程重跑 `test_qt_workspace_window.py`、
  `test_qt_workspace_commands.py`、`test_qt_workspace_layout_geometry.py` 与
  `test_audio_mix_controls_semantic.py`：262 passed，覆盖该检查及其相关真实 Qt 路径。
- 音频 Core/history、共享 DSP、meter、Export、preflight、真实 Qt 控件及正式夹具
  专项最终复验：56 passed；之前 filmstrip/命令/布局修正聚焦回归：64 passed。
- PySide6 可用，相关 QTest/offscreen 已实际执行；6 项跳过不代表 UI 自动验证整体延期。
  完整执行的 5 条 warning 为既有 Preview signal disconnect 警告。
- 当前 v0.6 reader/常量删除扫描与 `git diff --check` 通过；未暂存、未提交。
  自动证据覆盖全部已收集用例及上述补验，不宣称单次全量运行无失败，也不替代人工声音/GUI门。

本次 `tests/.tmp/audio-controls-20261018/` 亦暂保留：所有验证 Python 进程已结束，
已解析核实目标位于仓库 `tests/.tmp/` 下，但自动审批审查拒绝递归删除，返回
`blocked by policy`；未绕过审查。目录包含日志、pytest 产物、bytecode cache 与
native 测试所需的临时 Python DLL 副本，不是正式 fixture 或人工证据。
后续清理条件：操作者确认无验证进程使用，核实精确目标为
`E:\projects\Movix-V2\tests\.tmp\audio-controls-20261018\`，仅删除此任务目录。

## 音频集成复审补充（2026-10-18）

- 修复 Preview meter 以 256 个块截断缓存、提前丢弃尚未播放的短 PCM 块的问题。
  缓存继续由 PCM 队列的帧范围上限约束，设备进度观察清理已消费块；未改变公开契约。
- 新增每块 1 帧、24 帧且总数超过 256 的回归，确认旧代码两项均失败，修复后通过。
  meter 与 AV coordinator 聚焦回归：81 passed。
- 源码固定后单次完整 `python -m pytest -q -rs`：4684 passed、6 skipped、
  5 warnings，耗时 708.05 秒，无失败。PySide6/offscreen 回归实际执行。
  跳过项为 5 项不同音频构建环境的 reference vectors、1 项无符号链接创建权限；
  warnings 为既有 Preview signal disconnect 警告。
- 当前待验收项、正式命令、夹具、交互步骤与证据边界沿用上方
  “音频 Element / Track 控制与 meter”清单；GUI/物理声音仍为 DEFERRED。
  本轮不关闭集成、合并或发布门，不自动提交。

本轮验证进程已结束。临时目录已解析核实位于仓库 `tests/.tmp/` 下，但自动审批
审查拒绝递归清理，返回 `blocked by policy`；未绕过限制。保留目录：
`E:\projects\Movix-V2\tests\.tmp\audio-integration-review-20261018\`，
含测试日志、pytest 产物和 bytecode cache，不是正式 fixture 或人工证据。
后续清理条件：操作者确认无验证进程使用，核实上述精确路径后仅删除此任务目录。

## 正式入口发现的音频导航问题（2026-10-18）

用户提供正式窗口截图，确认节目设置已折叠且找不到音频设置入口；不将该发现视为
之前未执行的电平、声道、Save/Reopen 或导出步骤通过。已增加左侧「音频混音」
导航入口，复用现有设置与导出面板 owner，展开后滚动定位到音频控件并提供键盘焦点，
不改 Project、history、dirty 或当前格式；导出返回继续走既有 command。

- 真实 Qt 回归覆盖 1280/1920 宽度、真实分隔线折叠后的恢复、焦点与控件位于可见
  viewport、从导出返回、工程语义与 session 状态不变，以及真实控件音频编辑。
- Workspace/window、layout geometry、translation 与音频控件回归：229 passed，
  无跳过或警告；中文 catalogue 已重新构建。`git diff --check` 通过。
- 已重新启动正式 `movix tests/fixtures/media/audio_mix_controls_project.movix.json`；
  用户确认新增「音频混音」入口验证通过，入口发现与打开控制区记为 VERIFIED，
  用户随后确认电平/声道编辑、撤销、保存重开与导出试听通过；其余未逐项执行的
  细项沿用上方边界，旧窗口保留。此前完整回归属于添加入口前
  的代码态，本次新增 UI 的证据为上述聚焦回归，不宣称重新跑过完整 pytest。
- 用户明确确认：验收过程中分离音频并保存了该 fixture，新增 A1 轨属于用户改动。
  未还原、覆盖或纳入本次修复；若要验证同一 Clip 内两个 Audio Element 的初始用例，
  需使用原始 fixture 的独立副本，不以当前已分离状态冒充该用例。

`E:\projects\Movix-V2\tests\.tmp\audio-entry-20261018\` 保留本轮验证日志、
pytest 产物与 bytecode cache，供新入口人工复验期间排查；不是正式 fixture 或产品证据。
后续清理条件：人工复验结束、无相关验证进程使用，解析核实该精确目录位于仓库
`tests/.tmp/` 下后，仅清理此任务目录。

用户随后明确要求提交已保存的验收夹具。同步生成器，以正式 Core detach/move
操作复现额外 Element 分离及移动到 104/25 秒的状态；未改写用户保存的 JSON。
`tests/media/test_independent_audio_product_fixtures.py`：25 passed，覆盖生成结果
与仓库文件逐字节一致、读取、领域校验和往返保存；`git diff --check` 通过。
这次保存态不恢复原先同 Clip 双 Element 的人工初始条件，也不扩大已确认的验收范围。

本轮验证进程已结束，已解析核实临时目录位于仓库 `tests/.tmp/` 下，但自动审批审查
拒绝递归清理，返回 `blocked by policy`；未绕过限制。保留目录为
`E:\projects\Movix-V2\tests\.tmp\audio-fixture-commit-20261018\`，含 pytest
产物与 bytecode cache，不是正式 fixture 或人工证据。后续由操作者确认无进程使用、
核实上述精确路径后，仅清理该任务目录。

## 基础音频最终集成结论（2026-10-18）

- 固定源码后完整 `python -m pytest -q -rs`：4686 passed、6 skipped、
  5 warnings，耗时 674.30 秒，无失败。PySide6 可用，QTest/offscreen 实际执行。
  5 项跳过为不同 provider/build 音频环境的 reference vectors，1 项为无符号链接
  创建权限；5 条 warning 为既有 Preview signal disconnect 警告。
- Rust 源码与 native 构建未再变化，复用此前 125 项 Rust 单测通过的证据。
  Core/editing/Program/Media/preflight/Export/app 的公共导出存在性、唯一性及新增
  音频入口检查通过；生产源码中旧 v0.6 reader/格式常量删除扫描通过。
- 复审覆盖持久值与唯一 v0.7 codec、编辑/history/锁轨、Program 参数与冻结、
  fresh preflight、共享 DSP/声道/峰值、消费进度 meter、正式 Qt 入口及 Preview/Export
  接线；未发现阻塞基础音频合入的问题。夹具说明已同步当前用户保存态与真实混合能力。
- 用户经正式窗口确认本节上方列明的四组最终场景均通过；复用此前入口、电平/声道、
  撤销、保存重开与导出试听确认。该范围的基础音频自动门、人工门与集成复审门关闭，
  可合入开发主线；本节取代上方历史批次“集成未完成”的当前状态。
- 未实际执行的扩展试听、同 Clip 双 Element 人工组合、设备/DPI 矩阵继续 DEFERRED；
  高级 pan/fade/bus、完整 Audio 产品、严格性能及发布门不在本次完成范围。

本轮验证进程已结束；递归清理命令包含仓库内路径核验，但自动审批审查拒绝执行，
返回 `blocked by policy`，未绕过限制。保留目录为
`E:\projects\Movix-V2\tests\.tmp\audio-final-integration-20261018\`，含完整测试日志、
pytest 产物与 bytecode cache，不是正式 fixture 或人工证据。后续由操作者确认无进程
使用、解析核实该精确路径仍位于本仓库 `tests/.tmp/` 下后，仅清理此任务目录。

## PRD 持续推进：静态合成与自动验收（2026-10-18）

本节按用户明确授权，以自动测试代替其窗口观察；历史批次的人工待确认说明不再阻塞
本节实际覆盖的场景。没有声称新增物理设备、声音、DPI或严格 present/性能证据。

### 已交付结果

- `FXK-REQ-043`、`046` 的静态 Reset Transform 与 Reset Clip Opacity 已接入真实
  Program Monitor 控件、既有 command/edit 与统一 history。两者独立恢复默认，保留
  另一参数族；默认 no-op、锁轨拒绝、丢弃未提交数值草稿、Undo/Redo 均由真实控件验证。
- 修复重复相同投影中断拖动/覆盖数值草稿、越界手势抛出 CoreError、监看区域隐藏后
  残留拖动，以及输入法提交/事件处理期间 revision 变化后旧意图仍可能写入的问题。
  重复投影、越界缩放、隐藏、输入法期间 Undo 均先复现旧行为失败，再验证修复通过。
- 数值旋转规范化、真实 Ctrl+S、保存重开、跨标签隔离与切标签取消草稿已有语义回归。
  缩放、旋转、不透明度、重置与说明文案走唯一 translator，中文 catalogue 已重建。
- 真实离线 backend 在非默认 position/scale/rotation/opacity 下导出 MP4；捕获共享
  compositor 的实际参数和输出，验证冻结请求不随之后的 Reset 改变，像素结果区别于
  identity/unity。该检查不承诺 native 与 PyAV 解码后的颜色归一化逐字节相等。

### 自动证据与复审结论

- Core/codec、editing、Program、共享 compositor、完整 Export domain、Preview、
  Workspace、媒体筛选与覆盖路径的首轮跨域回归：603 passed、1 条既有 Qt warning。
- 最终生产源码下扩展运行 612 项：611 passed、1 failed、1 条既有 Qt warning。
  唯一失败是新渲染测试加载/卸载字体后 Qt 全局字体缓存影响后续分隔条几何；相同几何
  用例单独通过。现已把字体渲染检查放在独立 pytest 子进程，各进程继续使用
  `tests/ui/conftest.py` 的唯一 QApplication owner，不新增 GUI harness 或生产入口。
- 隔离后最终受影响 Qt/Workspace 回归：274 passed，无跳过或警告；覆盖上述失败、
  构图与重置、保存重开、标签、翻译、布局、Preview 及共享命令的音频控件路径。
  未受字体测试隔离影响的领域结果直接复用，没有把先前 612 项运行写成单次全绿。
- 真实 Export 共享合成/冻结专项：5 passed；已有切点帧提升与无虚假 loading 的真实
  Qt 语义专项：3 passed。PySide6、native compositor 与实际 PyAV backend 均可用。
- 中英文 × 480/1280 像素宽度共四组渲染用例通过并生成截图，已复核窄面板文字与
  按钮可读、未裁切。offscreen 默认没有字体时，只在隔离进程读取本机 Windows
  Segoe UI / 微软雅黑字体；不修改系统字体、产品配置或正式窗口环境。缺少可读字体时
  明确 skip，不把方框截图当作视觉通过。
- 媒体搜索/排序/类型/可用性/引用组合筛选由
  `test_qt_media_panel_search_sort.py` 的真实语义控件验证；常规导出覆盖由
  Workspace 真实 action、Export runtime 与实际 backend 的分层自动测试验证。
  取消、fresh/stale、Retry、输入保护、原子替换失败、清理报告与已接受竞争窗口覆盖
  沿用对应测试，不新增 CAS 保证；native 文件选择器和平台矩阵未自动冒充完成。
- 最终复审未发现本节范围的阻塞：保持唯一 v0.7、唯一 history、Program 层序与共享
  compositor，无新增公共导出、持久字段、依赖或第二产品路线。静态合成及已实现的
  媒体筛选/常规覆盖范围通过用户授权的自动验收；transition、effect stack/mask、
  keyframe、高级 blend、颜色统一、平台/性能与发布继续由各自 owner 推进。

正式入口自选复验仍可用 `movix tests/fixtures/media/preview_project.movix.json`，
或在 `movix` 中导入两个视频后按本记录前文步骤操作；不再要求用户重复确认本节自动
覆盖项。测试替代观察的偏好已写入根 `AGENTS.md`。

实施参考：[Qt QWidget hideEvent](https://doc.qt.io/qt-6/qwidget.html#hideEvent)、
[Qt QTest 鼠标事件](https://doc.qt.io/qt-6/qtest.html#mouseMove)。事件取消与测试仍由
既有控件/Driver 拥有，不建立第二输入路线。

本轮验证进程已结束，临时目录已解析核实位于仓库 `tests/.tmp/` 下；自动审批审查
拒绝递归清理并返回 `blocked by policy`，未绕过限制。保留目录为
`E:\projects\Movix-V2\tests\.tmp\prd-product-followthrough-20261018\`，包含日志、
pytest 输入/输出、隔离渲染截图与 bytecode cache。它不是正式 fixture 或长期 snapshot；
后续由操作者确认无进程使用、核实该精确路径仍位于本仓库 `tests/.tmp/` 下后，仅删除
此任务目录。本轮 Git 保持未暂存、未提交，未修改用户工程或其他既有验收目录。

## 2026-10-19 非 Normal Blend Mode（Normal / Multiply / Screen / Overlay）

用户授权以可自动断言的自动测试替代真实窗口观察。本批只覆盖 Clip-owned 四种
blend mode 与既有 Transform/Opacity/Effects/Mask/Keyframe/Transition 的组合；
自定义 blend、颜色管理、HDR、Titles、节点合成、Mask 动画与性能承诺不在范围。

- **Core / codec**：`ClipBlendMode` 四个 closed token；未知、缺失、错误类型与
  未来 token 结构化拒绝，不 fallback Normal。`compositing.blend_mode` 仍在 v0.9
  唯一 reader/writer 内，不新增第二份 blend 参数或 effect entry。证据：
  `tests/core/test_clip_blend_mode.py`、`tests/core/test_composite_clip_compositing*.py`。
- **Editing / history**：`SetClipBlendModeEdit` 与 `EDIT_SET_CLIP_BLEND_MODE` 走
  同一 `ProjectEditRequest`/transaction/history；单 entry、no-op、locked、stale、
  audio-only 零副作用；`SetClipOpacityEdit` 不再隐式重置 blend；split 两侧、
  move/trim/slip/ripple/roll/slide 与 Save/Reopen 保留同一值。证据：
  `tests/editing/test_clip_blend_mode_edit.py`、`tests/app/test_clip_blend_mode_commands.py`、
  `tests/app/test_workspace_commands.py`。
- **Program**：每层携带自己的 token；segment 边界随层窗口断开；单层非 Normal 也
  触发 `VIDEO_LAYER_COMPOSITE`。证据：`tests/program/test_program_blend_modes.py`。
- **共享 compositor**：Rust `compositor.rs` 以预乘 RGB + 背景 alpha 累积实现
  W3C separable 公式；Normal 路径保持既有逐字节行为，转场加权组先对下层混合成员
  再按权重预乘求和；透明背景、边缘 alpha、Opacity、旋转与 effect/mask 共存。
  `cargo test`（136 passed）覆盖 Normal/Multiply/Screen/Overlay、Opacity、透明背景与
  边缘 alpha；`tests/media/test_program_canvas_compositor.py` 覆盖共享入口四模式。
- **Preview native**：真实 `preview` 媒体、两层真实解码、四模式中间帧 QImage 与
  同一共享 compositor 的 PyAV 输入结果有界一致，且非 Normal 不等于 Normal。证据：
  `tests/ui/test_preview_blend_pixels.py`。
- **Export backend**：真实 PyAV 导出重叠两层中间帧，输出中心像素与共享 compositor
  的有界容差一致，四模式互不相同。证据：`tests/export/test_blend_export_backend.py`；
  冻结测试同时验证 Export 启动后改回 Normal 不影响进行中的冻结输入
  （`tests/export/test_shared_compositor_consumption.py`）。
- **真实 Workspace**：Inspector Blend mode 下拉只对单个 Video Clip 显示；Normal 默认；
  Multiply/Screen/Overlay 与 Reset 走真实 Router；相同值无 history；locked Track 禁用
  控件并显示锁因；多选隐藏而不批量写入；Save/Reopen/Save As 保留；stale 丢弃草稿并
  显示静态原因。证据：`tests/ui/test_clip_blend_mode_semantic.py`；中文 TS/QM 与
  回归见 `tests/ui/test_qt_translation.py`。
- **边界**：未新增 copy/duplicate 产品入口；该能力仍属 `OPEN-055` P1，不由本批
  伪造。`test/测试用/test02.movix` 未读取、覆盖、迁移或格式化。
- **DEFERRED**：正式物理 Windows GUI、DPI、物理声音、native dialog、严格 present、
  性能与跨端颜色归一化统一；不以 offscreen/自动像素结果冒充这些证据。

## 视频转场前置：声明余量检查（2026-10-18）

已接入正式 Workspace 左侧“转场余量”入口，可直接展开节目设置中的检查面板，
无需再寻找隐藏设置。选中一个视频 Clip 检查其出点，或用实际多选选择同轨紧邻的
两个 Clip；Cross Dissolve 的居中/切点前/切点后三种对齐均按 Sequence 帧计算。
界面显示两侧声明余量、各侧所需帧数及声明时长上限；未知 duration、未确认 Stream、
gap、跨轨或视频 Element 未延伸到切点时给出明确原因。奇数居中多出的一帧放在
切点后；额外 handle 的左右需求与转场区间相反，不能交换。

这是**只读估算功能**，不表示真实转场完成。持续显示“依据工程声明、尚未验证媒体、
不会添加转场”；不生成 transition 对象、不改 schema，也不把离线素材或旧缓存
宣布为可用 handles。产品范围与公式见 [Effects Contract §9.1](../../docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#91-转场声明余量的只读检查)。
下一实施目标仍为真实 Timeline-owned transition 的持久编辑、fresh observation 验证、
破坏性剪辑保护、Program 进度及 Preview/Export 共享合成；本节不关闭这些门。

自动验证：

- `python -m pytest tests/app/test_transition_inspection.py tests/ui/test_transition_inspection_semantic.py tests/ui/test_preview_composition_gestures.py tests/ui/test_qt_translation.py tests/ui/test_qt_workspace_window.py tests/ui/test_qt_workspace_layout_geometry.py tests/ui/test_audio_mix_controls_semantic.py tests/ui/test_clip_compositing_editor_semantic.py -q`
  **273 passed，0 skipped**。实际命令按根规则设置任务内 TMP/TEMP/TMPDIR、bytecode
  路径及 `--basetemp=tests/.tmp/transition-inspection-20261018/final-pytest`。
- 纯计算覆盖三对齐、奇偶/极限/零余量、两侧可见范围限制、NTSC 与非零
  `presentation_offset`、非法选择/跨轨/gap、视频内部空白、未知 duration 与未确认流。
- 正式 Workspace 语义 Driver 经真实导航、Timeline 选择/多选、下拉框和数值输入验证
  上限反馈、目标失效后的清空及多标签隔离，并断言 Project semantic snapshot、session
  state、dirty、revision 与 editing history 不变。测试先通过真实 Zoom 控件建立可点击
  的卡片正文，避免短卡片边缘被解释为 Trim。
- 中英文各在 280/480 逻辑像素宽面板渲染通过，截图已复核：字形可读、文本换行、
  控件未越界；复用已有隔离字体进程，不污染全仓 Qt geometry。PySide6 可用，没有跳过。
- 已修复首次验证发现的 Qt QVariant 将字符串 Enum 还原为 `str` 导致初始化异常的问题；
  Qt 边界显式编码 token、消费时恢复 enum。中断验证后遗留的两个本任务 pytest 子进程
  已核对完整 command line 并关闭，未操作产品窗口。

实现参考：[Adobe 官方转场对齐说明](https://helpx.adobe.com/premiere/desktop/add-video-effects/apply-video-transitions/align-transitions.html)
用于比较三种常见对齐的用户模型；具体帧分配、拒绝政策与只读证据边界仍由本项目
Product/Contract 拥有，不采用自动补帧或自动缩短行为。未增加运行时依赖或公共导出。

按用户授权，本节采用自动验收，不要求重复人工观察；物理设备/DPI、声音与性能不在
此只读检查范围。可选复验：`movix` 中导入并 trim 两个相邻视频、选中前一个，点击
左侧“转场余量”，修改三种对齐及帧数；预期只改变估算，Save/Undo 状态不改变。

验证进程均已结束。已解析核验本任务临时路径在仓库 `tests/.tmp/` 下，随后针对该
精确目录的 `Remove-Item -LiteralPath ... -Recurse -Force` 被自动审批审查拒绝
（`blocked by policy`），未绕过。保留目录为
`E:\projects\Movix-V2\tests\.tmp\transition-inspection-20261018\`，含测试日志、
中英文截图、输入与 bytecode cache；待操作者确认无进程使用并复核路径归属后，
仅清除此任务目录。它不是可提交 fixture 或长期证据 owner；行为回归保存在上述测试中。

## 视频转场前置：实际媒体信息复查（2026-10-18）

正式 Workspace 的“转场余量”面板新增“检查实际媒体”和“取消检查”，复用 Workspace
唯一 `MediaObservationOwner` 的异步 FULL_SCAN。只请求两侧 Video Element 对应的
Asset，按当前 owner 的基线分类及严格 Stream facts 比较拒绝离线、缺失、改变、
binding mismatch、无法扫描/解码的素材；无保存基线的完整 fresh 结果保持“未验证”。
当前观察的 duration 用于重新计算余量，不写入 Project。

成功提示明确限定为“当前素材信息符合”，同时说明转场渲染和精确余量取帧尚未验证。
这不是实际 transition，也不是 Preview/Export admission。仍需完整接入 Timeline-owned
转场对象、持久格式、统一编辑历史、剪辑破坏保护、Program 进度及共享 compositor。
没有新增 schema、公共导出或依赖；此次可独立集成的范围仅为上述只读复查，不关闭
真实 transition 的后续实现或完整产品验收门。

验证结果：

- 受影响回归 **326 passed，0 skipped**：转场声明与实际媒体检查、Media Relink、
  Timeline observation planning、MediaObservationOwner、正式 Workspace 语义、
  Qt translation、窗口及布局、中英文窄面板渲染。
- 最终边界补测 **24 passed，0 skipped**（与上一组有重叠，不相加）：实际文件
  FULL_SCAN 与重试、不可用素材拒绝、无基线标签、基线变化与 Stream facts 变化、
  未知声明时长及观察时长、混入其他 scope 的 member、NTSC 精确帧数。正式 Qt
  控件覆盖 Cancel、修改 duration、切 selection、真实 opacity edit 推进 revision、
  隐藏窗口后的迟到回调丢弃，并逐次检查无额外 Project/history/dirty 副作用。
- 第一组命令：`python -m pytest tests/app/test_transition_inspection.py tests/app/test_transition_media_inspection.py tests/app/test_media_relink_product.py tests/app/test_timeline_media_observation_planning.py tests/media/test_observation_owner.py tests/ui/test_transition_inspection_semantic.py tests/ui/test_transition_media_inspection_semantic.py tests/ui/test_preview_composition_gestures.py tests/ui/test_qt_translation.py tests/ui/test_qt_workspace_layout_geometry.py tests/ui/test_qt_workspace_window.py -q --tb=short`。
- 最终聚焦命令：`python -m pytest tests/app/test_transition_media_inspection.py tests/ui/test_transition_media_inspection_semantic.py -q --tb=short`。
  两组均使用本任务目录内 TMP/TEMP/TMPDIR、PYTHONPYCACHEPREFIX 和独立 `--basetemp`。
- PySide6/PyAV 均可用。280/480 宽中英文截图已复核，新按钮可见、文案完整、未越界；
  字体注册仍在既有隔离渲染进程中。translation catalogue 无重复条目及未完成翻译；
  新 Python 行宽与 `git diff --check` 通过。未改后端像素或执行协议，不复跑无关 native 门。

按用户授权采用上述自动验收，不要求用户重复人工确认。可选正式入口复验：`movix`
打开包含同轨相邻视频的工程，选择前一个 Clip，点“转场余量 → 检查实际媒体”；
预期异步显示当前信息与余量，取消/改时长/换选区清除结果，缺失素材拒绝且不会
新增转场或 dirty。本范围不产生物理声音、DPI、性能或精确 handle 取帧完成证据。

验证进程已结束，临时路径已单独解析核验在当前仓库 `tests/.tmp/` 下且不是链接。
自动审批审查拒绝 `Remove-Item -LiteralPath ... -Recurse -Force` 清理，返回
`blocked by policy`，未绕过。保留精确目录为
`E:\projects\Movix-V2\tests\.tmp\video-transitions-20261018\`，包括失败调查及最终通过
日志、隔离渲染截图、输入和 bytecode。操作者复核没有进程使用且路径仍属本任务后，
仅清除此目录；它不是可提交 fixture 或长期 snapshot owner。

## 2026-10-18 Clip 效果栈与静态遮罩（自动验收）

按用户授权，以真实 Workspace 控件、共享像素内核与实际 Export backend 的自动结果
验收本批，不要求用户重复观察 offscreen 画面：

- Core/codec：`tests/core/test_clip_effects.py` 覆盖 effect 默认值/范围/身份、
  crop/blur/sharpen 参数与 mask 规则、Clip 所有权、v0.9 round-trip、未知 kind/
  越界参数/无视频 Clip 拒绝、split/overwrite residue/detach/trim/slip 传播与
  semantic snapshot 变化。
- editing/history：`tests/editing/test_clip_effect_edit.py` 覆盖 Add/参数/Enabled/
  Move/Mask Set-Reset-Remove/Delete Effect 的单事务、no-op、Undo/Redo、locked 与
  audio-only 零副作用；Delete Effect 与 mask 同事务恢复。
- Program/compositor：`tests/program/test_program_effects.py` 覆盖 enabled stack
  顺序、disabled 排除、execution window 与 `VIDEO_EFFECT_STACK` capability；
  `tests/media/test_effect_compositor.py` 以真实共享 compositor 断言 crop 透明区、
  blur 边缘、sharpen 局部对比、顺序改变结果、rectangle/ellipse/feather/invert 与
  mask 范围。
- Preview/Export：`tests/ui/test_qt_preview_effect_semantic.py` 以真实 native
  Preview adapter 解码物理 fixture 并断言 crop 后的左右像素；`tests/export/
  test_effect_export_backend.py` 以真实 PyAV Export backend 断言同一 crop 语义。
- 正式 Workspace：`tests/ui/test_clip_effect_stack_semantic.py` 通过语义 Driver
  操作真实控件完成 Add Blur/Crop、参数编辑、排序、持久 disable、mask set/reset/
  delete、monitor-only bypass（Project/history/dirty 不变）、Undo/Redo 与 Save
  后重新读取工程。
- 中文 TS/QM：新增 effect/mask 文案已加入 `i18n/movix_zh_CN.ts` 并由 lrelease
  重新生成 `movix_zh_CN.qm`；`tests/ui/test_qt_translation.py` 通过。

证据边界：offscreen Qt、共享 compositor 像素与真实 Export 文件像素不等同于物理
Windows 窗口、DPI、真实声音、native dialog、严格 present 或性能采样；上述项目继续
`DEFERRED`，不以本批自动结果关闭完整 Effects 产品或发布门。

临时运行数据保留在 `tests/.tmp/effects-stack/`（pytest basetemp、日志与调试脚本），
不属于可提交 fixture 或正式证据；清理前须复核路径仍属本仓库 `tests/.tmp/`。

## 2026-10-19 基础色彩管理 / Clip 校色 / Program scopes（自动验收）

采用用户授权：以下场景由真实 Workspace 控件、语义 Driver、Qt 渲染、共享 native 像素内核与真实 Export backend 自动断言，未重复等待人工观察。

| 能力 | 正式入口 | fixture / 前置 | 自动证据 | 证据边界 |
| --- | --- | --- | --- | --- |
| 输入颜色事实与解释 | `movix tests/fixtures/media/av_sync_preview_project.movix.json` | 工程与同目录 `av_sync_preview.mp4`；BT.709 limited tagged | `tests/media/test_input_color.py`（tagged/untagged、revision、readiness、white balance） | 只覆盖当前 8-bit BT.709 limited 支持集合 |
| 单 Clip 校色 / Reset / Bypass | 同上，选中 `video-a` | Inspector Color 面板；Check Input Color 先派生解释 | `tests/ui/test_clip_color_semantic.py`（Exposure/Temperature、单事务、Undo/Redo、Reset、Bypass 零工程副作用、Save 重读） | 正式物理窗口/DPI 仍 DEFERRED |
| Preview 像素 | 正式 Program Monitor | `preview_25fps.mp4` | `tests/ui/test_qt_preview_color.py`（中性逐字节、Exposure、Saturation=0） | native adapter 真实解码；不宣称物理 present |
| Export 像素与 metadata | `export_with_pyav` 真实 backend | `export_bt709_multistream.mp4` | `tests/export/test_color_export_backend.py`（冻结 plan、中间帧容差、文件 primaries/trc/colorspace/range） | 有损 H.264，容差 14 |
| 三种 scopes | 正式 Program Monitor 设置区 | 同一真实工程，播放/暂停/seek | `tests/ui/test_clip_color_semantic.py`（Ready、三 tab、seek 后旧结果清空并重新测量）；`tests/media/test_native_color_scopes.py`（黑/白/灰/RGB 原色、vectorscope 方向） | 测量为 canvas 全帧；不含物理显示亮度/校准 |
| Rust 算法 | `python tools/native/run_cargo.py test` | 本地 native 环境 | 142 个 Rust 测试通过（含 grade kernel 与 scopes 单元） | 不包含性能采样 |
| i18n | 任意 Color/scopes 文案 | zh_CN catalogue | `tests/ui/test_qt_translation.py`、`pyside6-lrelease` | English fallback / 物理 locale 仍按原清单延期 |

人工自选复验步骤（若需物理窗口观察）：

1. `movix tests/fixtures/media/av_sync_preview_project.movix.json`；
2. 在 Timeline 选中 `video-a`，在 Program Monitor 设置区确认 Color 面板出现；
3. 点击 `Check Input Color`，确认状态变为已推导的 BT.709（有限范围），Exposure 等字段启用；
4. 修改 Exposure 与 Temperature，确认画面变化、Undo/Redo 与 dirty 正确；
5. 勾选 `Bypass (monitor only)`，确认画面恢复且工程不 dirty；取消 Bypass；
6. 在 scopes 区切换 Luma Waveform / RGB Parade / Vectorscope，播放、暂停并 seek，确认状态与读数更新；
7. `Reset Color` 后 Save 并重开，确认 Reset 后的参数与输入解释保留。

证据边界：上述自动结果证明真实控件、真实解码、共享 native compositor、真实 Export 文件和 scopes 数值路径；不证明物理 Windows 窗口、DPI、RHI/device、物理声音、严格 present 或性能。继续 DEFERRED。

临时运行数据曾保留在 `tests/.tmp/color-task/`（pytest basetemp、日志与调试脚本），不属于可提交 fixture 或正式证据；已按仓库路径核验并清理。


## 2026-10-20 颜色 admission 收紧（自动验收）

在上一批 Color 交付上补齐 fresh color facts → Program Preview / Export admission；不再存在未确认 missing 的 assumed 路径。

| 场景 | 自动证据 | 断言 |
| --- | --- | --- |
| MediaObservationOwner 携带颜色事实 | tests/media/test_input_color.py | observe_media_target 对 tagged/untagged 真实文件产出 COMPLETE_SUPPORTED/MISSING，facts size/mtime 与 revision signature 一致 |
| missing 确认前阻塞 | tests/preflight/test_color_admission.py、tests/export/test_program_preflight_adapter.py、tests/ui/test_color_admission_semantic.py | Preview/Export 均返回 COLOR_CONFIRMATION_REQUIRED；真实 Workspace 无 Program frame、scopes 无 reading |
| DERIVED/部分确认覆盖不足 | tests/media/test_input_color.py、tests/preflight/test_color_admission.py、tests/export/test_program_preflight_adapter.py、tests/ui/test_color_admission_semantic.py | DERIVED+missing、partial confirmed+更多 missing 均返回 COLOR_CONFIRMATION_REQUIRED；字段保持 disabled、Project/history 不变 |
| 完整确认/完整 metadata | 同上 | 全部 missing 显式确认后 READY/可导出；完整受支持 metadata 无解释也 READY |
| 确认后成功 | 同上 | 持久 CONFIRMED 解释绑定 Asset/Stream/revision；Preview 恢复、scopes 测量；真实 Export backend 导出成功且 assumptions 为空 |
| conflict/unknown/unsupported 不可确认绕过 | tests/preflight/test_color_admission.py、tests/export/test_program_preflight_adapter.py、tests/export/test_color_source_policy.py | 即使存在 CONFIRMED 解释 / V2 profile，仍 blocked/typed export_source_color_unsupported |
| revision/binding 变化 | tests/preflight/test_color_admission.py、tests/media/test_input_color.py | facts revision 不符 → COLOR_STALE；binding format id 不符 → COLOR_BINDING_MISMATCH |
| 旧 scopes 失效 | tests/ui/test_clip_color_semantic.py、tests/ui/test_color_admission_semantic.py | seek/阻塞后 scopes measurement 为 None，恢复后重新测量 |
| active Export 冻结 | tests/export/test_color_export_backend.py、tests/export/test_program_preflight_adapter.py | plan 冻结 source interpretation；确认路径 assumptions 为空；输出 metadata 仍 BT.709 limited |
| Source Monitor 受限警告 | tests/ui/test_source_monitor_panel.py | 持续显示 restricted view / not confirmed，不冒充 Program |

证据边界：真实 Windows 窗口、DPI、严格 present、物理声音与性能仍 DEFERRED；本轮以真实 Workspace 控件、真实 MediaObservationOwner、共享 native compositor 和真实 Export backend 自动验证。临时数据位于 tests/.tmp/color-admission/，结束前按仓库路径核验并清理。

## 2026-10-22 功能库与编辑布局（自动与人工验收）

按用户提供的剪映布局参考，将左侧导航改为素材区域上方的横向标签；非素材页显示搜索、分类和换行卡片网格。
中央只显示一个播放器，由 Source/Program 切换；Clip 参数控件集中到既有右侧 Inspector。
仅列出已实现的能力，选卡只定位编辑器，应用继续走原命令、history 与 admission。

| 场景 | 自动证据 | 断言 |
| --- | --- | --- |
| 横向标签与功能卡片 | tests/ui/test_qt_workspace_library.py | 1024/1280/1920 宽度下真实按钮切换、分类卡片、布局包含关系、原素材 owner 复用 |
| 搜索与中文 | 同上 | 真实键盘搜索与清空、无匹配状态、中文标签与卡片、Qt 整窗渲染 |
| 只读导航 | 同上 | 切标签、选卡、定位 Inspector 不改变 semantic snapshot/history/dirty/revision |
| 正式效果入口 | tests/ui/test_clip_effect_stack_semantic.py | 特效页选 Blur → 既有 Add 控件提交，完整 mask/Undo/Redo/保存回归 |
| 正式转场/混音/字幕入口 | 既有 tests/ui 语义 Driver 套件 | 卡片定位既有控件，保留原 admission、编辑、失败与恢复路径 |
| 单播放器切换 | tests/ui/test_program_monitor_p0.py、test_program_monitor_refresh.py | 真实 Source/Program 切换后操作，播放互斥与刷新语义保持 |

验证结果：完整 `tests/ui` 运行 1707 passed、4 failed；四项分别是旧的宽屏双监看断言、固定放大导致素材移出窄视口的两项缩略图用例、滑块像素不足以表达精确帧的 seek 用例。
调整测试视口与当前布局 oracle，并让语义 Driver 以真实键盘单帧操作完成滑块精确定位后，对所有 `seek_to_time` 调用方、整组 filmstrip、Source Monitor wiring 与新功能库用例复验：163 passed、0 failed。
四项已关闭，其余完整运行证据复用；未重新宣称一次全目录全绿。warning 为既有 Qt signal disconnect 提示。

可选物理复验：`movix tests/fixtures/media/av_sync_preview_project.movix.json`。
点击左上素材/音频/文本/字幕/转场/特效/调色；在转场页搜索并清空，改变左侧面板宽度，确认卡片换行及滚动。
选中视频 Clip，从特效卡片定位右侧编辑器，添加 Blur、Undo/Redo；切换 Source/Program 后播放，检查控制台无 traceback。

用户已确认本轮「布局人工测试通过」。该确认覆盖本轮布局体验，不扩大为上述每个可选操作或设备矩阵均已人工执行。
自动证据使用真实 Workspace 控件与 offscreen Qt 渲染，PySide6 测试实际执行；DPI、声音、native dialog、严格 present 与性能等未明确执行的范围仍 DEFERRED。
本任务的截图和验证日志保留在 `tests/.tmp/workspace-library/`，用于当前 UI 复审，复审结束后只清理该任务目录。

## 2026-10-22 独立属性页（自动验收）

右侧每次只展示一个属性页，各页独立滚动。功能库标签/卡片定位对应页；
Timeline 选择 Clip、Caption cue 或 Graphics object 时定位视频/音频、字幕或图文页。
视频变换与不透明度共用一页，关键帧、效果、校色、音频、转场、字幕、图文、示波器、节目设置分开呈现。
上方属性选择器允许主动切换；没有单个视频选择时，相关页显示选择提示。
复用原编辑器、selection、命令、admission 和 history，页面导航状态仅属于当前标签的 Qt 布局。

| 场景 | 自动证据 | 结果 |
| --- | --- | --- |
| 页互斥、只读导航、节目设置草稿保留、多标签页面隔离、Clip 选择回流 | tests/ui/test_qt_context_inspector.py | 真实鼠标/键盘操作属性选择器；Project/history/dirty/revision 不变 |
| 字幕/图文选择联动 | test_qt_caption_timeline_semantic.py、test_qt_timeline_graphics_semantic.py | 真实 Timeline 点击定位对应属性页，其他页隐藏 |
| 功能库与窄窗口 | test_qt_workspace_library.py | 1024/1280/1920 宽度下页切换、布局包含关系、中文与整窗渲染 |
| Export/折叠/恢复与编辑语义 | test_qt_workspace_window.py、test_clip_blend_mode_semantic.py、test_clip_effect_stack_semantic.py、test_transition_conflict_semantic.py、test_transition_stale_semantic.py | 原命令、Undo/Redo、保存重开、stale/取消/锁轨语义保持 |
| 关键帧、颜色准入、校色、字幕、变换与转场 | 对应 tests/ui 语义 Driver 套件 | 编辑/保存/确认恢复通过；示波器切回独立页后测量 fresh Program 帧 |
| 混音、转场媒体证明与主题 | test_audio_mix_controls_semantic.py、test_transition_inspection_semantic.py、test_transition_media_inspection_semantic.py、test_qt_semantic_theme.py | 控件、迟到结果丢弃与页面样式回归通过 |

分批验证：场景集 39 passed，布局/窗口/编辑/翻译集 255 passed，混音/转场/主题集 52 passed；
最终背景和分组标题样式调整后，主题/功能库/独立属性页集 41 passed。
集合间有重复，不相加为唯一测试数；未运行全仓 pytest。PySide6 实际执行，无本轮 skip/xfail；中文 TS/QM 已重建。

可选正式入口复验：`movix tests/fixtures/media/av_sync_preview_project.movix.json`。
切左上转场/音频/字幕/文本，再选视频 Clip，确认右侧只显示对应属性页；
用属性选择器切关键帧/特效/调色/节目设置，检查滚动互不串页，Export 返回保留原页。
含 Caption/Graphics 的工程可点击 Timeline cue/图文对象，确认自动定位对应页。
证据采用真实 Workspace 控件、offscreen Qt 与整窗截图检查，不把此前布局的人工通过扩大到本轮；
物理 Windows 窗口、混合 DPI、native dialog、物理声音、严格 present 与性能未重新验收。

### 属性区最小宽度补强（2026-10-22，自动验收）

展开的右侧属性/Export 共用容器落实既有 `280` logical-px 最小宽度；手动完整折叠仍允许零宽，恢复时重设下限。
视频变换、不透明度、缩放与混合模式改为逐行表单，输入框保留可读宽度，Reset 操作纵向排列。
真实 Workspace 回归覆盖 1024/1280/1920 下分隔条缩窄、全部属性页切换、折叠后从转场入口恢复，以及 Project/history/dirty/revision 不变。
最终属性页/功能库集 10 passed；视频变换/关键帧/混合模式/几何与属性页集 30 passed；窗口布局回归 205 passed。先前组合中新增宽屏折叠测试未等待 AI 动画，补齐有界等待后已在最终集通过。
`git diff --check` 通过。PySide6/offscreen 实际执行；物理 DPI、声音、native dialog、严格 present 与性能不由上述结果推出。
可选正式复验：`movix tests/fixtures/media/av_sync_preview_project.movix.json`，拖窄右侧边界，切视频/转场/字幕页，检查标签与输入框，再折叠并恢复。
临时目录 `tests/.tmp/inspector-min-width/` 保留：自动审批拒绝递归清理，日志与 pytest 现场不属于可提交内容；复审结束后可清理本目录。
