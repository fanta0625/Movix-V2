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
