# 2026-09-15 Timeline 基础双向 Trim 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`TE-REQ-057`、`TE-SC-008`、`TE-REQ-049`–`TE-REQ-051`、
`TE-REQ-060`，以及 `TL-001`、`TL-012`。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标和键盘。
2. 在仓库根目录确认版本和工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备两个测试工程（可复制到 `tests/.tmp/` 下，不要覆盖原始 fixture）：
   - 单 Video 工程：V1 上一个 Video Clip（source 内有余量，便于向两侧外延），
     其后另有一个邻居 Clip，用于 collision。
   - linked A/V 工程：V1 + 隐藏 Audio companion 的 linked pair（只显示一张
     composite card），再加一个 `sync_locked=True` 的普通轨道。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### T01 右边缘向内 trim

步骤：不预先选中，直接抓住单卡右边缘 handle 向左拖到 Clip 内部并释放。

预期：Clip 右边界缩短，左边界和 source start 不变；Program playhead 保持原位；
selection 按既有 trim 规则保留；只增加一个 history entry；无 ripple/roll。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T02 左边缘向内 trim

步骤：抓住单卡左边缘 handle 向右拖到 Clip 内部并释放。

预期：Clip 左边界右移；source start 与 Timeline start 同步增加，保持可解释
source mapping；右边界不变；只增加一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T03 向外延伸到 source / Sequence 边界

步骤：抓住左边缘 handle 持续向左拖过 Sequence 起点；再抓住右边缘 handle 持续
向右拖过 source 时长。

预期：单卡预览与底层 Clip 都在最近可证明合法边界硬停止（左为 Timeline 0，
右为 source 末帧）；释放提交该边界；不出现负时间、越界 source 或回弹。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T04 仅 release 越界

步骤：在边缘按下后不做中间移动，直接把 pointer 移到远离边界处释放。

预期：与多步拖动得到同一最近合法边界；不先跟随非法 pointer 再在释放时回弹。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T05 多步越界后恢复跟随

步骤：抓住边缘拖过合法边界，再把 pointer 移回合法范围，最后释放。

预期：越界时停在最近合法边界；回到合法范围后重新跟随 pointer；释放只提交最终
合法结果，且只产生一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T06 最小时长边界

步骤：抓住左/右边缘向另一个边缘拖过整段。

预期：Clip 停在 1 个 edit frame 的最小合法长度；不产生零长度 Clip，也不提交
非法结果；边界已是当前位置时不形变、不提交。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T07 同轨 collision 边界与不 ripple

步骤：在带右邻居的工程中，抓住左 Clip 的右边缘向右拖过邻居起点并释放。

预期：预览与提交都停在邻居起点；邻居 Clip 的 position/range 完全不变；没有
ripple、roll、Insert 或 Overwrite；只增加一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T08 linked A/V 原子双向 trim

步骤：对一张 linked A/V composite card 分别执行左边缘向内/向外、右边缘向内/向外
trim。

预期：始终只显示一张 card 和一套 handle；Video 与 Audio 共同节目范围始终相等，
各自保持可解释 source mapping，link 保持；释放只增加一个 history entry，不出现
第二个 Audio ghost 或命中面；不暗中拆分关联。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T09 locked Track / companion 拒绝

步骤：先锁住参与 trim 的任一 Track（linked pair 时锁住 Audio companion 轨），
再执行一次边缘 trim。

预期：整体拒绝；Project、history、revision、dirty、selection、playhead 和 viewport
均不变化；清晰说明阻塞对象；不留下半 trim 状态。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T10 Escape / 切换标签 / 关闭标签取消

步骤：分别在 trim 手势进行中按 Escape、切换到另一标签、关闭当前标签。

预期：overlay 和 pointer capture 清除；没有迟到提交；Project、history、dirty、
revision 和 selection 不发生未授权变化；切回标签不会后台恢复未完成手势。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T11 stale revision 拒绝

步骤：在 trim 手势期间由另一路径产生一次成功编辑（例如 Program Settings 变更），
再释放 pointer。

预期：整体拒绝且 Project/history/revision 不变；overlay 清除；无迟到提交。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T12 Undo / Redo

步骤：完成一次合法 trim，Undo 一次，再 Redo 一次。

预期：Undo 一次完整恢复 trim 前的 Clip 范围、source mapping、link 和 dirty；
Redo 一次完整恢复 trim 结果；每次只有一个 history entry；redo 后再次 Undo/Redo
稳定。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T13 selection / playhead / viewport / zoom

步骤：选中 Clip 后执行一次贴近视口边缘的 trim；记录 trim 前 Program playhead、
selection、横向滚动和 zoom。

预期：selection 按既有 trim 规则保留；Program playhead 不变（除既有 EOS 规范化
规则外）；Timeline 只做必要的最小横向滚动，不改变 zoom；undo/redo 后同样成立。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T14 Save / Reopen

步骤：完成一次 linked A/V trim，保存，关闭标签并重新打开该工程。

预期：保存后 dirty 清除；重开后两个成员范围、共同 source 对应和 link 与保存前
一致；再次 trim 与 Undo/Redo 正常；控制台无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T15 Program Monitor fresh refresh

步骤：完成一次合法 trim，观察 Program Monitor。

预期：成功 release 触发一次 fresh refresh；Program 使用新 Timeline；失败或取消
不触发多余刷新；无 fake frame 或占位回退。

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
