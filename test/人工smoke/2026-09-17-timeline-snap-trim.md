# 2026-09-17 Timeline Snap × Trim 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`TE-REQ-061`–`TE-REQ-065`、`TE-REQ-057`、`TE-SC-008`、`TE-SC-011`，
以及 `OPEN-031`、`TL-012`。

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
   - V1 上一个 Video Clip，source 内有余量，便于向两侧外延。
   - 同一 V1 上另有一个邻居 Clip，用于 collision。
   - 一张 linked A/V composite card。
   - 至少一个可见 Sequence point marker（可用标尺右键 Add Marker Here）。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### T01 Snap 开关不产生 Project 事务

步骤：打开工程，反复点击工具栏 Snap（磁铁）按钮开启/关闭，观察标题、状态栏和
Program Monitor。

预期：Snap 按钮 checked 状态切换；不改变 Clip/轨道/marker；标题不出现 dirty 星号；
Undo/Redo 不增加步骤；Program Monitor 不刷新。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T02 Trim end 吸附到 Case Marker

步骤：开启 Snap；在目标位置放一个 marker；抓住 Clip 右边缘 handle 向左拖到 marker
附近（约 `3–8 logical px` 内）后释放。

预期：拖动过程中出现紫色 snap guide 与反馈标签，显示目标类型（Marker）、目标时间
和“Trim end”边缘；预览几何在 marker 处对齐；释放后 Clip 右边界正好落在 marker；
只产生一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T03 Trim start 吸附到 Sequence start / playhead

步骤：开启 Snap；把 Program playhead 移到远离 `0` 的位置；抓住 Clip 左边缘 handle
向左拖到 Sequence `0` 附近后释放；再把 playhead 移到 Clip 内某点，抓左边缘拖到
playhead 附近释放。

预期：两次都出现 guide 与反馈（目标类型分别为 Sequence start 或 Playhead，取决于
当前可见优先级）；提交边界与反馈时间一致；只各产生一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T04 五类 P0 目标

步骤：分别让 Trim 边缘靠近 Program playhead、其他可见 Clip edge、Sequence start、
节目内容结束时间、可见 Sequence point marker；每次都在阈值内释放。

预期：五类目标都可解释地吸附，反馈分别显示对应目标类型与时间；没有出现不可见或
无法解释的隐藏目标；被排除的自身边缘不吸附。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T05 关闭 Snap 时无隐式吸附

步骤：关闭 Snap；重复 T02 的手势（pointer 落在 marker 附近但不精确对齐）后释放。

预期：没有 guide 或反馈；Clip 边缘跟随 pointer 到最近合法帧，不偷偷吸附到 marker。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T06 Alt 临时反转与释放恢复

步骤：Snap 关闭时，按住 `Alt` 完成一次 T02 手势后释放鼠标与 `Alt`；再开启 Snap，
按住 `Alt` 完成同样手势。

预期：第一次按住 `Alt` 时发生吸附，且工具栏 Snap 按钮仍保持未选中；释放 `Alt` 后
第二次不再吸附且按钮仍保持选中；`Alt` 不改变保存的开关，也不产生额外 history。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T07 modifier 只影响当前 gesture

步骤：Snap 开启，按住 `Alt` 拖到 marker 附近（不释放），先松开 `Alt` 再把 pointer
移到同一位置后释放。

预期：松开 `Alt` 后有效吸附状态恢复为开启，反馈/预览与最终提交一致；不产生持久
Snap 状态或历史事务。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T08 source / collision / 最小时长 / locked 边界

步骤：分别在开启 Snap 时抓边缘越过 source 末帧、右侧邻居起点、另一侧边缘（最小
时长）以及锁定任一成员（linked pair 锁 Audio companion）；每次释放。

预期：预览与提交都硬停在最近合法边界，Snap 不突破任何边界；locked 情形整体拒绝，
Project/history/revision/dirty/selection/playhead/viewport 不变；边界已是当前位置时
不形变、不提交。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T09 多步拖动与仅 release 越界

步骤：抓边缘先拖过若干目标后停在一个目标上释放；另一次不做中间 move，直接把
pointer 移到远处目标附近释放。

预期：单步、多步和仅 release 得到同一最近合法结果；越界时停在边界，回到合法范围
后重新跟随 pointer；每次只提交一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T10 linked A/V 共同吸附与一次提交

步骤：对一张 linked A/V composite card 的左右边缘分别执行吸附 trim。

预期：始终只显示一张 card 和一套 handle；Video 与 Audio 共同节目范围与 source
对应一致，link 保持；释放只增加一个 history entry；不出现第二个 Audio ghost。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T11 Snap no-op 不产生事务

步骤：开启 Snap；把边缘拖到当前已对齐的目标（或直接按下后不移动释放）。

预期：不产生形变与 history entry；Project/revision/dirty 不变；无遗留 overlay。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T12 Escape / 切标签 / 关闭标签 / renderer failure

步骤：在吸附 trim 手势进行中分别按 Escape、切换到另一标签、关闭当前标签；另在
合法时机触发一次 renderer 失败（例如调整窗口/DPI 或重载）。

预期：overlay、pointer capture、snap guide 与反馈全部清除；无迟到提交；Project、
history、dirty、revision、selection 不发生未授权变化；切回标签不会后台恢复手势。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T13 stale revision 拒绝

步骤：在吸附 trim 手势期间由另一路径产生一次成功编辑（例如 Program Settings 变更），
再释放 pointer。

预期：整体拒绝且 Project/history/revision 不变；overlay 清除；无迟到提交。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T14 selection / playhead / zoom / viewport

步骤：记录吸附 trim 前的 selection、Program playhead、横向滚动和 zoom；完成一次
trim；再 Undo/Redo 各一次。

预期：selection 按既有 trim 规则保留；Program playhead 不变（除既有 EOS 规范化）；
zoom 不变，只做最小横向滚动；Undo/Redo 后同样成立。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T15 Undo / Redo / Save / Reopen

步骤：完成一次吸附 trim，Undo、Redo；保存、关闭标签并重新打开该工程。

预期：Undo 完整恢复 trim 前范围与 source 对应，Redo 完整恢复吸附结果；保存后 dirty
清除；重开后结果、link 与 marker 与保存前一致；再次 trim 与 Undo/Redo 正常；控制台
无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T16 既有编辑回归

步骤：在开启 Snap 时依次执行 Move、Split、Delete、Append、Insert、Overwrite 与
marker Add/Move/Rename/Recolor/Delete。

预期：这些操作行为与未开启 Snap 时一致且各自只产生一个可理解事务；marker 编辑
不受 Snap 开关影响；无隐藏吸附或额外 history。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T17 Program Monitor fresh refresh

步骤：完成一次吸附 trim，观察 Program Monitor。

预期：成功 release 触发一次 fresh refresh；取消或拒绝不触发多余刷新；无 fake frame
或占位回退。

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
