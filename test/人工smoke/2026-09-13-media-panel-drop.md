# 2026-09-13 Media Panel → Timeline 拖放放置 正式产品闭环人工验收清单

状态：待执行（本清单由本地 Windows 物理 console 执行；offscreen QTest 与测试窗口不替代正式验收）

本清单验证 [Timeline Requirements `TE-REQ-021A`、`TE-REQ-046`–`TE-REQ-052A`、`TE-SC-031`](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Media Requirements §12 `MA-SC-026`/`MA-SC-026A`](../../docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) 与 [Workspace Lifecycle §28.10](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 的 direct-manipulation Add 用户结果：从正式 Media Panel 拖动当前工程已提交素材到可见 Timeline 轨道与时间，松手后异步取得 fresh 媒体证据、经唯一 Router/ProjectSession 一次原子提交，并支持 Undo/Redo 与 Save/Reopen。

输入全部来自仓库内可重建 fixture（`tests/fixtures/media/`）或用户自有文件；不得引用任务结束时会删除的临时工程。

## 开始前

1. 在本地 Windows console 登录桌面，连接并使用真实鼠标与键盘。
2. 在仓库根目录确认版本与工作区状态：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备可重建输入（任选其一或全部）：
   - 空序列工程：复制 `tests/fixtures/media/av_sync_preview_project.movix.json` 与 `av_sync_preview.mp4` 到同一目录，删除工程内全部 track items 与 `av_clip_links` 后另存；或
   - 多流工程：复制 `tests/fixtures/media/linked_av_project.movix.json` 与 `av_multistream.mp4` 到同一目录；或
   - 用户自有视频（对照“正式 Import”路径）。
4. 记录机器路径：__________ 版本：__________ 执行/复核者：__________

   记录 fixture 目录（本次实际复制到的位置）：__________________________________

## 验收用例

### M01 正式入口 + 空 Sequence 中 linked A/V 落卡（非零时间）

步骤：
1. 启动 `movix PATH_TO_PROJECT`（空序列工程）。
2. 若使用新建工程路径：通过正式 `Import Media...` 导入视频，等待 Media Panel 显示素材行。
3. 确认 Timeline 可见 V1 与 A1 轨道（不足时用正式轨头 Add Video/Audio Track 建立）。
4. 在 Media Panel 左键按住素材行，拖动越过 Media Panel 边界到 Timeline 的 V1 轨道约 2.0 秒处，保持不松手。
5. 观察拖动期间的 ghost。
6. 松手。

预期：
- 拖动期间 ghost 覆盖 V1 轨道，显示目标轨、规范化时间与合法色调；不出现真实 Clip/Track，Undo 计数不增加。
- 松手后出现 1 张 composite linked A/V 卡片，Video 分量为 primary。
- 卡片起始时间为 2.0 秒，V1 与 A1 上各 1 个 Clip 且时间范围一致，二者存在 link。
- ghost 的轨道与时间与最终卡片一致。
- 选中新内容，焦点交 Timeline，Program playhead 仍为 0，zoom 不变，Program Monitor 刷新。
- 恰好产生 1 个 history entry。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M02 Video-only / Audio-only

步骤：
1. 打开工程，在 Media Panel 双击素材激活到源监视器。
2. 在源监视器 patch 区域关闭 Audio patch，拖动素材到 V1 约 1.0 秒处松手。
3. 再关闭 Video patch、启用 Audio patch，拖动素材到 A1 约 3.0 秒处松手。

预期：
- 第一次只产生 Video Clip，A1 无新内容。
- 第二次只产生 Audio Clip，V1 无新内容。
- 两次各 1 个 history entry。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M03 多流素材明确选流

步骤：
1. 打开多流工程（`linked_av_project.movix.json` + `av_multistream.mp4`）。
2. 在 Media Panel 双击多流素材激活到源监视器，启用 Video 与 Audio patch。
3. 不选择具体流，直接拖动到 V1 轨道约 10.0 秒处松手。
4. 在源监视器为 Audio 明确选择一条流后重复拖动。

预期：
- 第一次不放置任何内容（`stream_ambiguous`），给出“在源监视器中明确选择流”的恢复提示，history 不增加。
- 第二次成功放置用户明确选择的分量，不按第一流或显示顺序猜测。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M04 Collision / locked / 缺伴随目标 / 不兼容轨

步骤：
1. 先成功放置一次卡片；再在同一轨道同一时间重复拖动松手。
2. 解锁后用轨头锁定该轨道（V1）后重复拖动。
3. 删除唯一的音频轨（正式轨头 Delete Track）后，把 linked A/V 素材拖到 V1。
4. 把仅含视频分量的素材拖到 A1 轨道（关闭 Video patch，或使用 video-only 素材）。

预期：
- 四种情况都不产生新 Clip、不产生半 pair、history 不增加。
- collision/locked/缺伴随目标/不兼容轨分别给出既有结构化原因与恢复动作（无伴随目标提示在 Source Monitor patch 区域明确选择目标）。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M05 缩放与滚动后的精确落点

步骤：
1. 用 Timeline 工具栏 Zoom In 数步，必要时用水平滚动条向右滚动。
2. 在 V1 约 4.0 秒处（当前可见范围）拖动松手。

预期：
- ghost 落点与最终卡片起始时间一致，且为规范化帧时间。
- 横向滚动、缩放与轨头布局都未导致时间漂移。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M06 Undo/Redo、Save/Reopen

步骤：
1. 连续拖放两次到不同位置。
2. Undo 一次、Redo 一次。
3. 保存（Ctrl+S）后关闭并重新用 `movix PATH_TO_PROJECT` 打开。

预期：
- 每次拖放恰好 1 个 history entry；Undo/Redo 成对恢复。
- 重开后卡片位置、V1/A1 成员与 link 完整保留。
- Program Monitor 与播放核对画面与原声正确。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M07 pending 响应、取消、焦点、DPI 与 traceback

步骤：
1. 在素材较大/较慢时拖放一次，观察 pending 期间窗口仍可移动、最小化与响应。
2. 再次拖动，按 Esc 取消；再拖动并拖出 Timeline 后松手。
3. 切换项目标签、关闭标签后释放拖动。
4. 在 100% 与 150% DPI 下重复 M01。

预期：
- pending 期间 GUI 不冻结、不出现无响应白屏；取消/拖出/切标签零副作用。
- 取消后旧 delivery 不污染 selection、playhead、pending 或 Project。
- 跨标签拖放被拒绝，不落到另一工程。
- 无控制台 traceback；Debug 启动（`movix --debug`）无异常。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

## 累计记录

| 日期 | 执行者 | 用例 | 结果 | 备注 |
| --- | --- | --- | --- | --- |
|  |  |  |  |  |
