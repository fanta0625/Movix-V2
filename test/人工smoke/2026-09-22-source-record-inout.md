# 2026-09-22 Source/Record In-Out 与三点/四点编辑正式产品闭环人工验收清单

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
   - 用户自己的视频（导入后测试三点/四点编辑）
4. 启动正式入口：

   ```powershell
   movix
   movix tests/fixtures/media/av_sync_preview_project.movix.json
   movix --debug tests/fixtures/media/av_sync_preview_project.movix.json
   ```

   记录机器路径：__________ 版本：__________ 执行/复核者：__________

## 验收用例

### M01 Program Record In/Out/Clear 真实控件路径

步骤：

1. 启动 `movix tests/fixtures/media/av_sync_preview_project.movix.json`。
2. 在 Media Panel 双击音画同步素材激活到源监视器，确认 Program Monitor 已加载。
3. 用 Program Monitor 播放头 seek 到第一张卡片内部（例如 4.0 秒），点击 `Record In`。
4. 观察 Program Monitor 记录范围读数与范围条。
5. 将播放头 seek 到更靠前位置，点击 `Record Out`。
6. 再将播放头 seek 到 `Record In` 之后，点击 `Record Out`。
7. 点击 `Clear Record`。

预期：

- 第 3 步后读数显示 `Record In <时间>`，`Out` 为空，`Clear Record` 由禁用变为可用。
- 第 5 步的非法顺序（Out 早于 In）被拒绝并保留原 In，不弹错误对话框。
- 第 6 步后读数显示 In/Out/时长，范围条高亮对应区间。
- 第 7 步后回到“未设置记录范围”，Program 播放头不移动。
- 全程 Project、history、dirty 与 Project revision 不变；`movix --debug` 控制台无 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M02 Source 与 Record 范围独立

步骤：

1. 在 Source Monitor 用 `[` / `]` 设置一个短 source range。
2. 切换 Program Monitor 设置 Record In/Out。
3. 观察两个 Monitor 的范围读数与 Program 播放头。

预期：

- Source In/Out 与 Record In/Out 各自独立显示，互不覆盖。
- 设置任一范围不移动对方播放头、不自动 seek。
- Clear 任一范围只清除自身，另一方保留。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M03 三点编辑 Insert/Overwrite

步骤：

1. 打开非空序列工程。
2. Source Monitor 设 In/Out（例如 2 帧长度）。
3. Program Monitor 将播放头放到第二张卡片起始边界（gap 结束处），点击 `Record In`（三点：只有 Record In）。
4. 点击 Source Monitor 的 `Insert`。
5. 撤销后把播放头放到第一张卡片内部，`Record In`，点击 `Overwrite`。

预期：

- Insert 落点严格为 `Record In`（不是 Program Monitor 当前像素位置或 marker/EOS），落卡时长等于 source 时长，Program 播放头保持原位，Program Monitor 刷新。
- Overwrite 在 `Record In` 处替换等长节目内容，范围之后内容不位移。
- 每次成功只产生 1 个 history entry，Undo/Redo 与 Save/Reopen 一致。
- linked A/V 单卡、Video primary、焦点交 Timeline。
- 无 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M04 四点编辑等时长与不等时长

步骤：

1. Source Monitor 设 2 帧 source range。
2. Program Monitor 播放头到 gap，`Record In`；再向后逐帧两步，`Record Out`（记录范围 2 帧，与源等长）。点击 `Insert`。
3. 撤销后把 `Record Out` 改到与源时长不同（例如 5 帧），点击 `Insert` 与 `Overwrite`。
4. 观察 Source Monitor 的结构化 blocker 提示。

预期：

- 等时长四点编辑成功，落点与时长与 `Record In`/源时长一致。
- 不等时长被结构化拒绝（提示“源范围与记录范围时长不同”/`Make both ranges the same length...`），Project、history、dirty、revision、selection、playhead、viewport 全部不变；不做变速或 conform 改写用户范围。
- 失败后再次修正为等时长仍可成功。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M05 Video-only / Audio-only / 多流明确选流

步骤：

1. 用 Video-only patch 重复 M03 三点 Insert。
2. 用 Audio-only patch 重复 M03 三点 Insert。
3. 打开多流/多音频工程，显式选择 stream 后执行三点 Insert。

预期：

- Video-only/Audio-only 生成对应单 Clip；linked A/V 生成单 composite card。
- 多流未明确选择时报 `stream_ambiguous` 并引导；明确选择后成功。
- linked companion 与目标轨锁定/不兼容时整体拒绝且零副作用。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M06 pending、取消与多标签隔离

步骤：

1. 在真实素材上点击 `Insert`，pending 期间观察窗口是否仍可响应（拖动、切控件、点 Program Monitor）。
2. pending 期间按 `Escape`（或切换分栏/关闭对话框）取消。
3. 切到另一个标签并设置各自的 Record In/Out；切回。
4. 关闭标签后重开。

预期：

- pending 期间 GUI 不冻结，按钮呈 pending/禁用并显示结构化状态。
- Escape/切标签/关闭标签/换源取消当前请求，迟到 delivery 不改变 Project、selection、playhead。
- 每个标签各自保留 Record In/Out；切回相同标签恢复，关闭重开丢弃。
- 无 traceback，无半事务、半 link。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M07 回归：Append / Insert / Overwrite / 拖放

步骤：

1. 不设置任何 Record 范围，用 Program playhead 重复一次 Insert 与 Overwrite。
2. 从 Media Panel 拖一张卡片到可见轨道空白位置。

预期：

- 无 Record 范围时行为与既有版本一致（playhead 为 record time）。
- 拖放 ghost 与结果一致，合法空白区间不移动不覆盖既有内容。
- 均无 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M08 中文界面文案与英文 fallback

步骤：

1. 在系统 locale 为 `zh_CN` 的本地 Windows 上用正式 `movix PATH_TO_PROJECT` 打开工程。
2. 查看 Program Monitor 的 Record In/Out/Clear Record 按钮、范围读数（“未设置记录范围”/“记录入点…出点…时长…”）与 Source Monitor 的 blocker 文案（“记录范围未与序列编辑帧率对齐”“源范围与记录范围时长不同”）。
3. 在非 `zh_CN` 的本地环境或用 English 源文本对照，确认新增控件回退到 English 源文案（Record In/Out、No record range 等）。

预期：

- `zh_CN` 下新增静态文案显示中文，动态时间码/用户数据不翻译。
- 非 `zh_CN` 下保留 English 源文，窗口可操作且无 traceback。
- 自动 English fallback、环境变量模拟 locale 或 offscreen 结果不能替代本项真实系统 locale 证据。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

## 累计延期记录

- 本清单整体：`DEFERRED`，等待本地 Windows 物理 console 可用后按 M01–M07 执行。
- 与既有 Insert/Overwrite/拖放清单（2026-09-12/13/14 与 `2026-09-13-media-panel-drop.md`）可合并为一次集中验收。
