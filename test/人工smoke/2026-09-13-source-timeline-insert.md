# 2026-09-13 Source → Timeline Insert 正式产品闭环人工验收清单

状态：延期（DEFERRED）

本清单只使用正式 Windows 物理控制台与 `movix` 入口。SSH 远程终端、offscreen QTest 和测试窗口不能替代正式验收。每次首次执行后填写日期、机器、异常等记录；主要用例必须直接由人工通过。

## 开始前

1. 在本地 Windows console 登录桌面，连接并使用真实鼠标和键盘。
2. 在仓库根目录确认版本和工作区状态：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备测试工程：
   - 音画同步工程：`tests/fixtures/media/av_sync_preview_project.movix.json` 与 `av_sync_preview.mp4`
   - 多流工程：`tests/fixtures/media/linked_av_project.movix.json` 与 `av_multistream.mp4`
   - 多音频工程：`tests/fixtures/media/multi_audio_project.movix.json`
4. 启动正式入口：

   ```powershell
   movix tests/fixtures/media/av_sync_preview_project.movix.json
   movix --debug tests/fixtures/media/av_sync_preview_project.movix.json
   ```

   记录机器路径：__________ 版本：__________ 执行/复核者：__________

## 验收用例

### M01 空 Sequence 节目时间 0 插入 Linked A/V

步骤：
1. 启动 `movix` 新建工程或清空已有视频/音频轨道的工程。
2. 在 Media Panel 双击导入的音画同步素材激活到源监视器。
3. 确认源监视器 patch 区域 Video (V) 和 Audio (A) 均为启用状态，目标轨分别为 V1、A1。
4. 观察“插入”（Insert）按钮（`movix-source-insert`）为可用状态。
5. 点击“插入”按钮。

预期：
- 时间线从 0 开始放置一个 linked A/V pair，界面显示为一个 composite card。
- 选中新插入的卡片，Video 分量为 primary。
- 焦点移交 Timeline，Program playhead 保持在 0。
- Program Monitor 刷新并显示起始帧。
- 产生 1 个 history entry，支持 Undo。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M02 非空 Sequence 在当前 Program Playhead 插入并触发 Sync Lock 多轨位移

步骤：
1. 启动 `movix tests/fixtures/media/av_sync_preview_project.movix.json`。
2. 确认时间线已有内容（例如 3 张卡片，内容时长 4.0 秒）。
3. 确保 V1、A1 为 patched 目标轨且开启 Sync Lock（`sync_locked=True`）。
4. 在时间线上新增或确认有一条非 target 轨（如 V2 或 A2）开启 Sync Lock。
5. 将 Program playhead 移动到两段 Clip 之间（如 1.0 秒处）。
6. 在源监视器设置 Source In/Out 范围（如时长 1.0 秒）。
7. 点击“插入”（Insert）按钮。

预期：
- 新内容精确插入在 Program playhead（1.0 秒）处。
- 目标轨 V1、A1 上 1.0 秒之后的内容向后平移 1.0 秒。
- 开启 Sync Lock 的非 target 轨道上 1.0 秒之后的内容同步后移 1.0 秒。
- 未开启 Sync Lock 的非 target 轨道上的内容保持不动。
- Program playhead 保持在 1.0 秒原位不自动跳动。
- 时间线视口做使新内容可见的最小横向滚动，不改变 zoom。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M03 Video-only 插入与 Audio-only 插入

步骤：
1. 打开工程并激活源监视器素材。
2. 关闭 Audio patch（仅保留 Video patch 且目标为 V1）。
3. 点击“插入”，观察时间线。
4. 关闭 Video patch，开启 Audio patch（仅保留 Audio patch 且目标为 A1）。
5. 移动 Program playhead 到新的位置，点击“插入”，观察时间线。

预期：
- 步骤 3 仅在 V1 插入单视频 Clip，A1 不增加 Clip；开启 sync lock 的轨道正常后移。
- 步骤 5 仅在 A1 插入单音频 Clip，V1 不增加 Clip；开启 sync lock 的轨道正常后移。
- 生成的卡片分别仅有单视频或单音频分量，未建立虚假 A/V 关联。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M04 目标轨锁定（Track Lock）或参与位移轨锁定拒绝

步骤：
1. 打开工程，在时间线将目标轨 V1 锁定（点击锁图标使其 locked）。
2. 观察源监视器“插入”（Insert）按钮状态及下方提示信息。
3. 将 V1 解锁，将另一条拥有待位移 Clip 的 sync locked 轨道锁定。
4. 观察源监视器“插入”按钮状态及尝试执行插入。

预期：
- 当 target track 锁定时，源监视器求值判定为 blocked，提示目标轨道已锁定，“插入”按钮处于禁用（disabled）状态。
- 若参与位移的轨道锁定时，Insert 请求被原子拒绝，时间线、history、revision、dirty 均保持不变，控制台无未捕获 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M05 同轨碰撞（Collision）拒绝且不发生未经授权的拆分

步骤：
1. 在时间线 V1 上放置一段横跨 1.0 秒到 5.0 秒的 Clip。
2. 将 Program playhead 停留在 3.0 秒（该 Clip 严格内部）。
3. 尝试在 3.0 秒执行 Insert。

预期：
- 由于 Movix 当前非目标为不实现未确认的 ripple blade/split，Insert 检测到 target 轨上的碰撞冲突，原子拒绝。
- 原 Clip 保持完整，时间线无任何部分修改，history 与 dirty 不变。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M06 媒体准入失败（Source Not Ready）拦截

步骤：
1. 在外部文件系统中将当前源素材文件重命名或移动，制造 offline 或 missing 状态。
2. 观察源监视器媒体状态徽标与提示。
3. 观察“插入”按钮状态。

预期：
- 源监视器提示媒体不可用或文件已更改。
- “插入”按钮保持禁用，点击无法触发，阻止非法 Project 提交。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M07 Pending 状态、切标签（Tab Switch）与取消隔离

步骤：
1. 准备大文件素材使准入需要异步探测，或在多工程标签间操作。
2. 点击“插入”按钮，观察按钮瞬间置为 pending/disabled 状态，界面不卡死。
3. 在准入尚未完成前快速切换至另一个工程标签。
4. 观察切回后原标签状态与目标标签状态。

预期：
- 切出标签时立即取消或失效当前 pending continuation。
- 迟到的 delivery 不得在切出后向后台标签静默提交 Insert。
- 切回原标签后状态正常，不留下脏状态或冻结按钮。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M08 Undo / Redo 与 Save / Reopen 闭环

步骤：
1. 执行一次成功的 Insert 编辑。
2. 检查右上角或窗口 dirty 状态（工程被标记为 dirty）。
3. 执行 Undo（Ctrl+Z 或工具栏撤销按钮），检查时间线完全恢复到 Insert 前状态。
4. 执行 Redo（Ctrl+Y 或重做按钮），检查时间线再次恢复到 Insert 后状态。
5. 保存工程（Ctrl+S），关闭工程并重新打开。
6. 检查重新加载后的轨道内容、时间位置、Clip ID 和 A/V 关联与保存前完全一致。

预期：
- 一次 Insert 仅产生一个 history entry。
- Undo 完全恢复插入前状态（包括移动内容的原始时间位置）。
- Redo 完整恢复插入后状态。
- Save / Reopen 数据无丢失、无偏移。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M09 控制台无 Traceback 验证

步骤：
1. 使用 `movix --debug` 打开工程。
2. 完整执行上述 M01–M08 操作。
3. 检查命令行终端输出。

预期：
- 控制台无 Python 异常 traceback，无未处理的 Qt 致命报警。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________
