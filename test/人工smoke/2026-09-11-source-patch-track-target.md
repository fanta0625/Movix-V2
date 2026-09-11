# 2026-09-11 Source Patch 与 Track Target 会话闭环人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标和键盘。
2. 在仓库根目录确认版本和工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备测试工程：
   - 多流工程：`tests/fixtures/media/linked_av_project.movix.json` 及 `av_multistream.mp4`
   - 音画同步工程：`tests/fixtures/media/av_sync_preview_project.movix.json` 及 `av_sync_preview.mp4`
   - 多音频工程：`tests/fixtures/media/multi_audio_project.movix.json`
   - 仅音频工程：`tests/fixtures/media/audio_only_project.movix.json`
   - 预览双轨工程：`tests/fixtures/media/preview_project.movix.json` 及 `preview_25fps.mp4`
4. 启动正式入口：

   ```powershell
   movix tests/fixtures/media/av_sync_preview_project.movix.json
   movix --debug tests/fixtures/media/av_sync_preview_project.movix.json
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### M01 Source Patch 控件位置与状态可辨性

步骤：
1. 启动 `movix tests/fixtures/media/av_sync_preview_project.movix.json`。
2. 双击 Media Panel 中的素材激活到源监视器（Source Monitor）。
3. 观察源监视器底部的轨道目标（Track Target）行、视频源补丁（V）、音频源补丁（A）及对应目标轨道下拉列表。
4. 对比 Timeline 轨头区域的 Track Lock（锁）与 Sync Lock（同步锁）控件。

预期：
- Source patch 与 track target 控件明确位于源监视器底部控制区，不侵入 Timeline 轨头。
- V/A 补丁开关、目标轨道下拉、目标轨道按钮名称清晰，与轨头的 Lock、Sync Lock、Mute、Solo 图形/文字显著区分，不单靠颜色区分。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M02 Track Target 选择与多选取消

步骤：
1. 打开包含多条同类轨道（如 V1、V2）的工程（`preview_project.movix.json`）。
2. 在源监视器轨道目标行中单击“V1”按钮，观察按钮选中状态。
3. 再次单击“V2”按钮，观察多选状态。
4. 再次单击“V1”按钮，取消 V1 的目标选择。

预期：
- 单击可将轨道切换加入目标集合；再次单击可取消该轨道的目标状态。
- 多选状态可清晰呈现；取消后集合恢复，不影响其他轨道的选中状态。
- 操作不造成 Project dirty，不产生 history entry，Project revision 不变。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M03 Video-only / Audio-only / Linked A/V 默认补丁

步骤：
1. 打开单音视频工程（`av_sync_preview_project.movix.json`），双击素材载入源监视器。
2. 检查 V/A 补丁默认状态：均启用并分别映射到 V1 和 A1。
3. 单击“A”补丁按钮将其关闭，观察状态。
4. 打开仅音频工程（`audio_only_project.movix.json`），双击素材载入源监视器。

预期：
- 单音视频素材默认同时启用 V/A 补丁并映射到兼容轨道（Linked A/V 放置准备）。
- 用户可明确关闭任一补丁（如关闭 A），进入 Video-only 或 Audio-only 补丁状态，就绪状态正常。
- 仅音频素材默认只启用 A 补丁，V 补丁禁用。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M04 多流素材明确选择与恢复

步骤：
1. 打开多流工程（`linked_av_project.movix.json`），双击素材激活到源监视器。
2. 观察 V 与 A 补丁状态：A 补丁默认关闭，提示无法自动猜测。
3. 单击“A”补丁按钮启用它，观察结构化提示（提示多流未选择）。
4. 在“音频源流”下拉列表中选择 `audio-stream-1`。
5. 观察提示消失，A 补丁成功就绪。
6. 切换素材再切回该素材，检查选中的流 identity 是否保持。

预期：
- 多路音频不自动猜测第一流或默认流；启用补丁时显示“存在多条匹配此分量的源流 — 请在源监视器中明确选择流”结构化提示。
- 在流下拉中选择明确的 stream_id 后，阻塞提示立即清除，补丁进入就绪态。
- 重新选择素材能保持用户所选的 stream identity。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M05 Locked / Unavailable / Stale 结构化反馈与恢复

步骤：
1. 打开 `av_sync_preview_project.movix.json`，载入素材使补丁就绪。
2. 在 Timeline 轨头锁定 V1 轨道（点击 Track Lock）。
3. 观察源监视器补丁区域的提示信息。
4. 在 Timeline 轨头解锁 V1 轨道。
5. 打开无共同范围或未标记出入点的素材，观察源范围提示；在源监视器设置 In/Out 出入点，再清除出入点。

预期：
- 目标轨道锁定后，补丁区域显示“补丁目标轨道已被锁定 — 请解锁目标轨道或选择其他目标”，且补丁就绪状态受阻。
- 解锁目标轨道后，阻塞提示立即恢复，无需重新配置补丁。
- 无共同范围素材提示“已补丁分量无唯一共同源范围 — 请先在源监视器中设置明确范围”；标记出入点后提示清除并显示有效时长；清除出入点后恢复提示。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M06 多标签会话隔离

步骤：
1. 打开工程 A，激活素材，设置 V 目标为 V2，并选中轨道目标 V2。
2. 使用文件菜单或快捷键打开工程 B，激活工程 B 素材。
3. 检查工程 B 的 target/patch 状态。
4. 切回工程 A 标签页，检查工程 A 的 target/patch 状态。

预期：
- 工程 A 与工程 B 的 target/patch 会话状态严格隔离，互不干扰。
- 切回工程 A 时，此前配置的 V2 补丁映射与目标选择完整保留。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M07 关闭重开后的 Session 清理与 Project 不变性

步骤：
1. 在工程中配置非默认的 target 与 patch。
2. 保存工程（Ctrl+S）。
3. 关闭工程标签页，再次打开该工程并激活素材。
4. 检查 Project JSON 文件内容。

预期：
- 关闭标签页后，会话状态完全丢弃；重开后重新从干净的默认规则推导，不残留上次关闭前的临时映射。
- Project JSON 文本中不含任何 `track_target`、`source_patch` 或相关元数据键值；Project dirty 状态为 clean。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### M08 控制台无 Traceback 验证

步骤：
1. 使用 `movix --debug PATH_TO_PROJECT` 启动终端。
2. 执行上述 M01–M07 的所有操作，包括切换补丁、切换流、锁定解锁轨道、标记出入点和切换多标签。
3. 退出程序。

预期：
- 控制台无任何未捕获 Python exception、traceback 或 Qt fatal warning。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________
