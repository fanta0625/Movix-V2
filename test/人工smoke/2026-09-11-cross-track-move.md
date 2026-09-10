# 2026-09-11 Timeline 跨轨 Move 人工验收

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

3. 准备包含至少 V1、V2、V3、A1、A2 的测试工程。优先使用本任务生成的
   `.movix` fixture；不要覆盖原始工程，先复制到 `tests/.tmp/` 下。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### T01 单 Video 跨轨

步骤：在 V1 选中一个 Clip，将 Clip body 拖到 V2 的同一时间区域并释放。

预期：Clip 落在 V2；时间位置保持拖动结果；无重叠或隐式 ripple；Undo 后回到
V1，Redo 后回到 V2；每次成功操作只有一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T02 独立 Audio 跨轨

步骤：在 A1 选中独立 Audio Clip，将 body 拖到 A2 并释放。

预期：Clip 落到 A2；source mapping、时间范围和选择正确；Undo/Redo 正常。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T03 linked A/V primary-only 跨轨

步骤：拖动一张 linked A/V composite card 的 body，从 V1 拖到 V2。

预期：只有 Video primary 换到 V2；Audio companion 保持原 Audio Track；两者共享
同一精确时间增量并保持 link/source mapping；界面只显示一张 card，没有第二个
Audio ghost 或额外命中面。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T04 多选原子移动

步骤：使用真实选择操作选择 composite card 和另一个 Clip，拖动 pointer primary
到兼容目标轨。

预期：pointer primary 换轨；其他成员保持原轨；所有成员使用同一时间增量；成功
只增加一个 history entry；Project、selection、dirty 和 revision 一致更新；Undo
一次完整撤销整个批次。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T05 非法目标保持最后合法投影

分别执行以下拖动：

- 拖到 locked Track；
- 拖到 collision 位置；
- 将 Video 拖到 Audio Track，或将 Audio 拖到 Video Track；
- 拖到不存在或不可命中的区域。

预期：拖动期间停留在最后一个可证明合法的投影；释放不产生 mutation；Project、
history、revision、dirty 和 selection 保持不变，并显示可解释反馈。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T06 负时间 hard-stop

步骤：将 Clip 向左拖过 Sequence 起点，再把鼠标移回合法范围并释放。

预期：越过 0 时停在 0；回到合法范围后重新跟随；释放只提交最终合法位置，不发生
回弹或负时间。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T07 取消与生命周期

分别在拖动中执行 Escape、切换标签、关闭标签和切出窗口。

预期：overlay 和 pointer capture 清除；没有迟到提交；Project、history、dirty、
revision 和 selection 不发生未授权变化；切回标签不会后台恢复未完成拖动。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### T08 刷新与重开

步骤：完成一次合法跨轨 Move，观察 Program Monitor；保存工程，关闭并重新打开。

预期：成功 release 触发一次 fresh refresh；Program 使用新 Timeline；保存重开后
轨道归属、时间、link、selection 结果一致；控制台无 traceback。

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

完成后将本文的状态和各项结果回填；在正式验收全部通过前，
`IMPL-TIMELINE-CROSS-TRACK-MOVE-056` 仍保持自动化完成、Windows GUI `DEFERRED`。
