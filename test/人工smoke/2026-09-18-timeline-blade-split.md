# 2026-09-18 Timeline 菜单/快捷键 Split 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`TE-REQ-058`、`TE-REQ-049`–`TE-REQ-051`、`TE-REQ-059`–`TE-REQ-060`、
`TE-SC-009`，以及 `TL-001`、`TL-012`、`OPEN-031`。

当前产品入口：Edit 菜单的 `&Split` 动作或默认快捷键 `Ctrl+B`（唯一
`WorkspaceCommandRouter` → `SplitClipEdit` → Core `split` / `split_linked_av`）。
第一代没有独立 blade 工具模式：Split 作用于当前明确 selection 与 frame-aligned
Program playhead。**卡面 Blade 命中路径（直接在卡内某帧点击 razor、按点击位置命中该卡并分割）
尚未实现，不在本次验收范围**；`Ctrl+B` 只捕获当前前台标签且不与其它 Movix 默认
快捷键冲突，完整跨键盘布局/系统保留键的 CKA 冲突验证仍属于独立的无障碍门。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标和键盘。
2. 在仓库根目录确认版本和工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备一个测试工程（可复制到 `tests/.tmp/` 下，不要覆盖原始 fixture）：
   - V1 上一个有足够 source 余量的 Video Clip（例如时间线 `1s–5s`）。
   - V1 上另一个相邻 Clip，用于制造 gap 与 EOS。
   - 一张 linked A/V composite card（A1 上可再放一个独立 Audio Clip 让 A1 轨可见）。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### T01 普通单 Clip 在严格内部帧分割

步骤：点击选中 V1 的 Video Clip，把 Program playhead 移到 Clip 内部某个帧（例如
中间位置），打开 Edit 菜单并点击 `Split`。

预期：菜单项在播放头位于 Clip 内部且存在 selection 时可用；点击后 Clip 从播放头
所在帧一分为二；左侧保留原 Clip 的 identity、link 与 primary，右侧是新 Clip；**左侧与
新右侧两张卡面同时高亮**；只产生一个 history entry；标题出现 dirty 标记；Program
playhead 不移动。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T02 Split 使用帧对齐播放头

步骤：把 Program playhead 停在两个帧之间（用逐帧键不确定落点即可），执行 Split。

预期：提交发生在最近合法编辑帧上；左右两段仍以精确帧边界相接；不产生半帧长度。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T02A Ctrl+B 快捷键路径

步骤：聚焦 Timeline，选中 Clip，把 Program playhead 移入 Clip 内部，按一次
`Ctrl+B`；再在文本输入焦点或无 selection 时按一次 `Ctrl+B`。

预期：Timeline 焦点且存在内部播放头时，一次物理按下只提交一个事务，结果与 Edit >
Split 菜单完全一致；文本焦点、无 selection、播放头在边缘/gap/EOS 或 action 禁用时
不产生任何 mutation，也不与其它快捷键冲突。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T03 左边缘 / 右边缘拒绝

步骤：把 Program playhead 精确停在 Clip 左边缘，执行一次 Split；再停在右边缘
执行一次。

预期：Edit > Split 均为禁用（灰）；不产生零长 Clip、不新增 history entry、标题不
变 dirty、Project 结构不变。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T04 gap / EOS 拒绝

步骤：把 Program playhead 移到两段内容之间的 gap；再移到节目 EOS（最后一段内容
结束时间）。

预期：两种情况 Edit > Split 均禁用；不产生 mutation 或零长 Clip；播放头保持用户
设置的位置。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T05 无 selection 时不猜测

步骤：在 Timeline 空白处单击清除 selection，把 Program playhead 移入某个 Clip
内部，再尝试执行 Split。

预期：Split 禁用；不以 playhead 猜测对象；不清除其他领域状态。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T06 linked A/V composite card 一次分割

步骤：选中一张 linked A/V composite card（Video 为 pointer primary），把 Program
playhead 移到 card 内部，执行 Split。

预期：卡面只命中一次；底层 Video 与 Audio 共同在播放头一次分割；左右两侧各自成为
一张 composite card 并各自保持 link；原左侧 pair 保留原 identity 与 link 为 primary，
**左右两张卡面同时高亮**；右侧是新 pair；只产生一个 history entry；不出现第二个
Audio 命中面或 ghost 卡。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T07 linked pair 的 source mapping 与 range 稳定

步骤：对 linked card 执行 T06；分别点选左右两张卡，检查卡内 V/A 状态与 Program
预览画面/声音分界。

预期：左侧最末帧与右侧首帧在切点处连续；两侧 source mapping 与 Timeline range
可解释且一致；link 保持；Program 在切点前后画面与声音不跳变。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T08 locked Clip / locked Track 拒绝

步骤：分别锁定承载 Video 的轨道、承载 linked Audio companion 的轨道（A1 轨头锁
按钮），在 card 内部执行 Split。

预期：整体拒绝；Edit > Split 的 enabled 状态按既有命令状态投影，实际提交失败时
给出结构化原因；Project/history/revision/dirty/selection/playhead/viewport 全部保持
不变；不出现半张卡或半条 history。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T09 stale 拒绝

步骤：选中 Clip、把播放头移入内部；此时通过另一路径产生一次成功编辑（例如改
Program Settings、撤销/重做或另一条命令），再执行 Split。

预期：整体拒绝且 Project/history/revision 不变；不产生迟到提交或部分 mutation。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T10 Escape 无 transient capture

步骤：选中 Clip、把播放头移入内部；先按 `Esc`，再执行 Split；确认结果。

预期：Split 不持有 transient proposal/capture，`Esc` 不改变 selection、history 或
Project；随后 Split 仍只提交一次。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T11 切标签 / 关闭标签隔离

步骤：A/B 两标签各自打开工程；在 A 上完成一次 Split；切到 B 观察；再切回 A 并
关闭 A（可先 Undo 到保存基线）。

预期：B 不被 A 的 Split 污染（无额外 Clip、无 history）；切回 A 时结果仍在；
关闭 A 不产生错误、迟到提交或对 B 的影响；无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T12 selection / playhead / viewport

步骤：记录 Split 前的 selection、Program playhead、横向滚动和 zoom；执行一次 Split；
再 Undo/Redo 各一次。

预期：成功 Split 后左侧原 Clip 保持选中（primary 不变）；Program playhead 保持
原位；zoom 不变，只做必要的最小横向滚动；Undo 完整恢复单个 Clip，Redo 恢复两段。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T13 单 history / Undo / Redo / Save / Reopen

步骤：对 linked pair 执行 Split，检查 Undo/Redo；保存、关闭标签并重新打开该工程。

预期：Split 只产生一个 history entry；Undo 完整恢复原 pair 与 link，Redo 完整恢复
两侧 pair；保存后 dirty 清除；重开后左右 identity、range、source mapping 与 link 与
保存前一致；再次操作正常；控制台无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T14 既有编辑回归

步骤：在同一次会话中依次执行 Move、Trim、Delete、Append、Insert、Overwrite、
Snap 开关与吸附 trim、marker Add/Move/Rename/Recolor/Delete。

预期：这些操作行为不受 Split 影响且各自只产生一个可理解事务；Undo/Redo 顺序与
焦点一致；无额外 history 或隐藏 mutation。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T15 Program Monitor fresh refresh

步骤：完成一次成功 Split 与一次被拒绝的 Split，观察 Program Monitor。

预期：成功提交触发一次 fresh refresh；失败/拒绝不触发多余刷新；无 fake frame、
占位回退或动画冻结。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 结果汇总

通过：____ / 失败：____ / 未执行：____

失败用例与复现步骤：

________________________________________________________________________

________________________________________________________________________

控制台 traceback：□无 □有（附文件/截图：____________________________）

截图或录屏路径（如有）：

________________________________________________________________________

完成后将本文的状态和各项结果回填；在正式验收全部通过前，本能力的自动回归可
视为完成，但 Windows 物理 GUI 验收保持 `DEFERRED`。
