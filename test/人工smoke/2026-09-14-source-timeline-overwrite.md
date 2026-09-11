# 2026-09-14 Source → Timeline Overwrite 正式产品闭环人工验收清单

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
   - 空序列工程：可由上述工程删除全部轨道内容后另存
4. 启动正式入口：

   ```powershell
   movix tests/fixtures/media/av_sync_preview_project.movix.json
   movix --debug tests/fixtures/media/av_sync_preview_project.movix.json
   ```

   记录机器路径：__________ 版本：__________ 执行/复核者：__________

## 验收用例

### M01 空 Sequence 节目时间 0 覆盖 Linked A/V

步骤：
1. 启动 `movix` 打开空序列工程。
2. 在 Media Panel 双击导入的音画同步素材激活到源监视器。
3. 确认源监视器 patch 区域 Video (V) 和 Audio (A) 均为启用状态，目标轨分别为 V1、A1。
4. 观察“覆盖”（Overwrite）按钮（`movix-source-overwrite`）为可用状态。
5. 点击“覆盖”按钮。

预期：
- 时间线从 record time 0 开始放置一个 linked A/V pair，界面显示为一个 composite card。
- 选中新写入的卡片，Video 分量为 primary。
- 焦点移交 Timeline，Program playhead 保持在 0。
- Program Monitor 刷新并显示起始帧。
- 产生 1 个 history entry，支持 Undo。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M02 非空 Sequence 覆盖不移动范围之后的内容

步骤：
1. 启动 `movix tests/fixtures/media/av_sync_preview_project.movix.json`。
2. 确认时间线已有内容（例如 3 张 linked A/V 卡片）。
3. 记录当前时间线总时长与第二、第三张卡片的起始位置。
4. 将 Program playhead 移动到第一张卡片严格内部（例如 5.0 秒处）。
5. 在源监视器设置短 Source In/Out 范围（例如 2 帧）。
6. 点击“覆盖”（Overwrite）按钮。

预期：
- 覆盖范围与第一张卡片相交后被分割：左侧残片保留原卡片 identity，中间为本次新写入内容，右侧残片成为新的卡片。
- 第二、第三张卡片起始位置完全不变，时间线总时长保持不变。
- Program playhead 保持原位不自动跳动。
- 时间线视口只做使新内容可见的最小横向滚动，不改变 zoom。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M03 跨 Clip 边界的可预见分割与删除

步骤：
1. 打开带有多段连续卡片（无 gap）的工程。
2. 将 Program playhead 放在第一段卡片内，设置 Source Out 使覆盖范围横跨到第二段卡片内部。
3. 点击“覆盖”。
4. 另将 Program playhead 放在某段卡片内部并设置覆盖范围完全包含该段卡片。
5. 点击“覆盖”。

预期：
- 步骤 3：左残片保留原 identity；中间为新内容；被跨越的后续卡片被裁剪/分割，边界精确落在覆盖范围端点，无零长 Clip。
- 步骤 5：被完全包含的卡片被删除，其前后内容位置不变。
- 所有边界严格按 Sequence edit rate 帧对齐，结果可重复。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M04 Video-only 覆盖与 Audio-only 覆盖

步骤：
1. 打开工程并激活源监视器素材。
2. 关闭 Audio patch（仅保留 Video patch 且目标为 V1）。
3. 将 Program playhead 放在已有卡片内部，点击“覆盖”，观察时间线。
4. 关闭 Video patch，开启 Audio patch（仅保留 Audio patch 且目标为 A1）。
5. 将 Program playhead 放在已有卡片内部，点击“覆盖”，观察时间线。

预期：
- 步骤 3 仅替换 V1 上的视频内容，A1 内容不变；生成单视频卡片。
- 步骤 5 仅替换 A1 上的音频内容，V1 内容不变；生成单音频卡片。
- 未建立虚假 A/V 关联。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M05 目标轨、被覆盖成员或 linked companion 锁定拒绝

步骤：
1. 打开工程，在时间线将目标轨 V1 锁定（点击锁图标使其 locked）。
2. 观察源监视器“覆盖”按钮状态及提示信息。
3. 将 V1 解锁，覆盖一条其 linked companion（A1 上的音频 Clip）所在轨已被锁定的范围。
4. 观察尝试执行覆盖的结果。

预期：
- 当 target track 锁定时，源监视器求值判定为 blocked，提示目标轨道已锁定，“覆盖”按钮处于禁用（disabled）状态。
- 当被覆盖成员或 linked companion 所在轨锁定时，Overwrite 请求被原子拒绝，时间线、history、revision、dirty、selection、playhead 全部保持不变，控制台无未捕获 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M06 越界、未确认流、无共同范围与 stale 拒绝

步骤：
1. 打开工程，设置一个超出素材 duration 或早于 presentation offset 的显式 Source In/Out 范围。
2. 点击“覆盖”，观察结果。
3. 打开含未确认 Stream 或不存在共同范围的多流工程，尝试 patch 后覆盖。
4. 在一次覆盖提交前，通过其他合法编辑使工程 revision 前进后立即尝试覆盖。

预期：
- 非法 source range、未确认流、无共同范围或 stale revision 时整体拒绝并给出结构化提示。
- Project、history、revision、dirty、selection、playhead、viewport 全部保持提交前状态。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M07 Pending 状态、切标签（Tab Switch）与迟到 delivery 隔离

步骤：
1. 准备大文件素材使准入需要异步探测，或在多工程标签间操作。
2. 点击“覆盖”按钮，观察按钮瞬间置为 pending/disabled 状态，界面不卡死。
3. 在准入尚未完成前快速切换至另一个工程标签。
4. 观察切回后原标签状态与目标标签状态。
5. 连续快速点击两次“覆盖”，观察只提交一次。

预期：
- 切出标签时立即取消或失效当前 pending continuation。
- 迟到的 delivery 不得在切出后向后台标签静默提交 Overwrite。
- 连续请求以上一次为准，整体最多提交一次。
- 切回原标签后状态正常，不留下脏状态或冻结按钮。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M08 Undo / Redo 与 Save / Reopen 闭环

步骤：
1. 执行一次成功的 Overwrite 编辑（触发分割）。
2. 检查 dirty 状态（工程被标记为 dirty）。
3. 执行 Undo（Ctrl+Z 或工具栏撤销），检查时间线完全恢复到 Overwrite 前状态（残片合并、原 Clip range 与 link 关系恢复）。
4. 执行 Redo（Ctrl+Y 或重做），检查时间线再次恢复到 Overwrite 后状态。
5. 保存工程（Ctrl+S），关闭工程并重新打开。
6. 检查重新加载后的轨道内容、时间位置、Clip ID 与 A/V 关联与保存前完全一致。

预期：
- 一次 Overwrite 仅产生一个 history entry。
- Undo 完全恢复覆盖前状态。
- Redo 完整恢复覆盖后状态（含新右侧 link）。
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
