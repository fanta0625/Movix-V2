# 人工 smoke：Timeline 编辑与视野体验修复

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口、真实鼠标/hover/焦点、DPI、RHI 与性能验收尚未执行（当前 SSH 环境）。
- 范围：`TE-REQ-041`–`TE-REQ-045`、`TE-REQ-105`、`OPEN-007`、Product §7.2（viewport policy revision 4）。
- 设计：唯一 owner 文档 [Timeline Editing Requirements §7.2 & §21.4](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)。
- 自动证据：`tests/ui/test_qt_timeline_ux_fixes.py`（首个与中间 Clip 左缩短后向左拉回恢复、单手势往返、linked A/V、Undo/Redo、内容缩短后收缩 high-water 与钳制越界 playhead、删除全部回到 0、默认视野约 300 秒、1 分钟素材占 1/5 宽、zoom 步进平滑不跳变、resize 保持 zoom、播放头线充满可见 body 且垂直滚动不偏移）；受影响既有回归全部通过（`test_qt_main_track_magnetic_semantic.py`、`test_qt_timeline_ripple_roll_semantic.py`、`test_qt_timeline_quick_adapter.py`、`test_qt_workspace_presentation.py`、`test_qt_timeline_filmstrip_semantic.py`、`test_qt_media_panel_grid.py` 等共 270+ 项）。

## 前置

- 本地物理 Windows console，已安装 PySide6 与 PyAV，`python -m pip install -e ".[dev]"`。
- 正式入口：`movix`、`movix PATH_TO_PROJECT`。
- 测试工程：建议准备带前置 source handle 的长短素材工程，例如含多个 Clip（总长约 10 分钟或数分钟），以及只有一条轨/零轨的工程。

## 用户发现的问题与待复验清单

| # | 问题编号 | 用户发现现象 | 当前状态 | 预期可见结果与复验步骤 |
| --- | --- | --- | --- | --- |
| U01 | UX-FAIL-01 | 主轨左拉手向右缩短后无法拉回 | `FAIL`／待复验（代码修复与自动验证已通过，待正式物理 Windows GUI 确认） | **步骤**：打开含视频素材工程，主轨磁性开启。将位于 0 秒的首个 Clip 左拉手向右拖动 1~2 秒缩短，松手提交；再次按住该左拉手向左拖动恢复。<br>**预期**：左边缘顺畅向左扩展至素材可用 source handle，Clip 变长，下游同步推回，不被卡死在 0 秒或报错；中间 Clip 同样可在向右缩短后向左拉回；同一次手势向右再向左往返亦平滑恢复。 |
| U02 | UX-FAIL-02 | 内容缩短后未收缩导航范围，且播放头停留在已删除时间之后 | `FAIL`／待复验（代码修复与自动验证已通过，待正式物理 Windows GUI 确认） | **步骤**：打开 600 秒（10 分钟）长工程（具有真实水平 overflow，水平滚动条激活），拖动滚动条至右端（如 300 秒附近），将播放头移到 580 秒处；删除尾部 20 秒 Clip，使总长缩短为 580 秒；随后测试 Undo 与 Redo；再测试非视频音频轨延伸至更长时间的场景。<br>**预期**：播放头自动平滑移动到新的节目结尾（580 秒）；水平滚动条范围立即收缩（`horizontal_max_offset` 收缩），尾部空白不再撑住滚动范围；accepted offset 自动钳制并使被修正播放头可见；当前 zoom 倍率严格保持不变；Undo 一次完整恢复 600 秒及对应滚动条范围，Redo 再次收缩；最长内容来自非视频轨（如音频到 120 秒、视频缩短到 40 秒）时，播放头在 90 秒处保持原位，绝不误钳制。 |
| U03 | UX-FAIL-03 | 默认视野过大/过窄，非约 5 分钟，缩放容易跳变 | `FAIL`／待复验（代码修复与自动验证已通过，待正式物理 Windows GUI 确认） | **步骤**：启动 `movix` 新建或打开工程，观察首次布局完成后的时间标尺与编辑画布。<br>**预期**：默认编辑画布可见时间跨度约为 300 秒（约 5 分钟）；1 分钟的素材约占画布有效宽度的 1/5；按快捷键 `+` (Zoom In) 和 `-` (Zoom Out) 按 1.2x 平稳连续步进，首次不发生跳变；resize 窗口保留当前用户缩放倍率，不强制重算为 300 秒。 |
| U04 | UX-FAIL-04 | 播放头线在轨道下方截断，或垂直滚动时断口/随内容滚走 | `FAIL`／待复验（代码修复与自动验证已通过，待正式物理 Windows GUI 确认） | **步骤**：打开工程观察播放头线从指示头到标尺底部到 body 底部的连接；添加 8 条轨道使垂直产生真实 overflow，使用鼠标拖拽垂直滚动条向下滚动观察。<br>**预期**：播放头指示头（y=0~12）正下方经标尺连接段（y=12~32）连续延伸至 body 连接线（y=32~可见画布底部），标尺与 body 交界处严丝合缝无 20px 断口；只有单轨或轨道下方有大片空白时，指针线依然贯穿可见画布；真实垂直滚动时播放头线在垂直方向固定覆盖可见画布，不随轨道滚走；水平滚动时与时间轴严格对齐；不画在轨头或滚动条上，不拦截点击交互。 |
| U05 | UX-FAIL-05 | Preview 复核期间错误返回时间 0 | `FAIL`／待复验（代码修复与自动验证已通过，待正式物理 Windows GUI 确认） | **步骤**：将播放头移动到 5 秒处，触发工程编辑或媒体刷新（进入媒体复核阻塞态）；观察监视器时间码与 observation；随后测试缩短钳制。<br>**预期**：媒体复核等待期间，播放头与预览时间码严格保持在 5 秒当前有效位置，绝不错误返回 0 秒；在新媒体 admission 未完成前绝不提前调用 coordinator.seek() 启动旧 Program 解码；若内容缩短至 4 秒，目标位置通过刷新协调路径无缝传递给新 Program，新媒体就绪后直接在 4 秒启动新解码，无 0 秒回跳。 |

## 控制台检查

- 使用 `movix` 或 `movix PATH_TO_PROJECT` 操作上述 4 项过程中，终端/控制台无任何 Python traceback 或未捕获异常。

## 证据边界

- 本清单要求正式物理 Windows console 桌面交互；当前为 SSH 环境，自动测试与离屏测试通过不替代正式桌面人工验收，标记为 `DEFERRED`，待本地物理控制台复验。

## 追加：Timeline 播放头 / Program transport 同步（`TE-REQ-035`–`TE-REQ-040`、`TE-REQ-039A`）

- 状态：`DEFERRED`。自动证据（`tests/ui/test_qt_timeline_playhead_transport_semantic.py`、`tests/ui/test_qt_timeline_quick_adapter.py` 的 follow 用例、`tests/ui/test_qt_workspace_window.py::test_preview_seek_callback_projects_accepted_video_time_to_timeline`）已通过；正式 Windows 物理 console 可见窗口、真实鼠标/hover/焦点、DPI、RHI 与性能验收尚未执行（当前 SSH 环境）。
- 建议工程：`movix tests/fixtures/media/linked_av_project.movix.json` 或含多 Clip 与 gap 的工程。

| # | 场景 | 精确交互步骤 | 预期可见结果与检查 |
| --- | --- | --- | --- |
| P01 | 标尺单击 seek | 暂停状态下在 Timeline 标尺空白处单击若干不同时间 | Program 画面、Preview 时间码、Timeline 播放头同时到达同一帧对齐时间；单击处不选中/取消 Clip；无 traceback。 |
| P02 | 拖动标尺/播放头连续 scrub | 按住标尺并从左向右连续拖动，跨过 Clip 边缘与 gap，再释放 | drag 期间画面/时间码/播放头按最新位置连续更新且静音；释放后恢复到进入 scrub 前的播放意图（原本暂停则保持暂停）；Project/history/dirty 不变。 |
| P03 | 播放推进一致 | 按播放，观察 Preview 时间码与 Timeline 播放头 | 播放头持续推进，与 Program 时间码同帧；暂停后停在最近稳定位置。 |
| P04 | 75%→35% follow | 放大到约 1x 以上，seek 到可见画布约 80% 处，按播放 | 播放头越过可见编辑画布 75% 时，水平 viewport 平滑平移，使同一播放头回到约 35%；zoom、竖直位置、播放头时间不变。 |
| P05 | 手动操作解除 follow | follow 生效后分别执行鼠标滚轮平移、拖动水平/垂直滚动条、缩放（`+`/`-`）、pinch | 立即停止本轮 follow，viewport 不再被拉回播放头；播放继续但不再自动平移，直到显式 Play/Resume/Replay 或被接受的离散 seek（例如标尺单击）。 |
| P06 | 边界与 stale | seek 到 gap、节目 EOS、EOS 后合法位置、空 Timeline；切标签后等待旧 seek；关闭标签/窗口 | 显示真实 gap/EOS 状态而非最后一帧；旧标签结果不投影到新标签；切回标签使用其最近稳定 playhead；关闭无 traceback。 |
| P07 | Esc/取消 | 在标尺拖动 scrub 期间按 Esc | 手势取消，不产生离散 seek；viewport、Project/history/dirty/revision/selection 零副作用，播放意图恢复到进入 scrub 前。 |
| P08 | 多标签隔离 | 标签 A 播放/seek 时切到标签 B | 仅当前标签的 Timeline playhead 与 follow 更新；标签 B 的 viewport/envelope 不被 A 的结果改写。 |

### 追加检查边界

- 上述均为正式物理 Windows console 桌面交互；offscreen/QTest 通过不替代真实鼠标、DPI、RHI 与窗口生命周期证据。
- 控制台不得出现任何未捕获 traceback；`movix-debug.log` 不在本任务范围。

### 返修复验补充（跟随平滑、手势补投、失败 seek）

| # | 场景 | 精确交互步骤 | 预期可见结果与检查 |
| --- | --- | --- | --- |
| P04A | 跟随平滑过渡 | 放大到约 1x 以上，seek 到可见画布约 80% 处，按播放 | 播放头越过 75% 后 viewport **连续可见地**平移（约 0.1–0.2 秒内分多步完成），不是一次性跳变；全程播放头时间、zoom、竖直位置不变；pan 完成后同一播放头落在约 35%。 |
| P03A | 手势期间暂停/EOS 后补投 | 播放中按住某个 Clip 或播放头保持拖拽，期间让播放暂停或走到节目 EOS，再松手 | 松手后 Timeline 播放头立即补投到最新已接受的 Program 位置（暂停点或 EOS），不停留在手势开始前的旧位置；Project/history/dirty 不变。 |
| P06A | 失败/阻塞 seek | 使 Preview 进入媒体缺失/阻塞态（offline/missing），尝试标尺单击或时间输入 seek | 失败目标不得写成已到达：Timeline 播放头保持最近稳定位置，Program 显示明确失败/阻塞状态；失败不重新进入 follow-ready，不自动平移 viewport。 |
| P06B | 瞬时等待窗口 | 打开工程后立即（admission 仍 pending 时）标尺 seek | 等待窗口的 seek 目标可在媒体就绪后继续生效；不把瞬时"等待媒体观察"当作失败而丢弃。 |
