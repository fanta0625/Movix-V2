# 2026-10-18 产品后续工作：累计正式入口验收

状态：**DEFERRED，尚未取得本轮本地物理 Windows console 人工证据。**
PySide6/QTest/offscreen 自动回归只能证明其覆盖的逻辑和控件路径，不能替代本清单。
逐项执行并记录 PASS/FAIL、工程与输出路径、运行环境和控制台结果后，才能关闭对应范围。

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

## 保留的独立待验收范围

- 基础音频 level/meter/channel：代码已接线，正式 GUI/物理声音验收见下节，仍为 `DEFERRED`。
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

## 音频 Element / Track 控制与 meter（DEFERRED）

前置：本地物理 Windows console、可用音频输出设备、当前 native 扩展已构建，
依赖安装与自动回归通过。使用正式 `movix`，不以临时窗口或 offscreen 代替。
夹具为 `tests/fixtures/media/audio_mix_controls_project.movix.json`，同目录真实
`av_sync_preview.mp4` 必须存在；A1 的首张 Clip 含两个独立 Audio Element，A2 为另一贡献。

```powershell
movix tests/fixtures/media/audio_mix_controls_project.movix.json
```

1. 打开 Settings 的 Audio mix 面板，检查中文/英文静态文本、轨道与元素选择、字段、
   两侧电平条、数值与清除过载按钮；缩窄窗口、滚动设置区并检查文字/边界/布局与焦点。
2. 在 A1 的两个 Element 间切换：额外 Element 初始 -6 dB、首个源声道送两侧。
   将其中一个调低 12 dB，另一个保持原值；点击 Apply 前声音、dirty/history 不变，
   点击后产生一次可撤销修改。Track 总电平再调低 6 dB，应同时影响该轨所有 Element，
   A2 不变。核对 Undo/Redo，随后 Save As 到自选新文件并重开，值与声音保持。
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
