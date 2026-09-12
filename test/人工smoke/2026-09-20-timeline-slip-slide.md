# 2026-09-20 P1 Slip / Slide Trim 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`OPEN-043` 方案 B 的后续 P1 slip/slide 增量、`TE-SC-025`、
`TE-REQ-050`、`TE-REQ-051`、`TE-REQ-057A`（slip）、`TE-REQ-057B`（slide）、
`TE-REQ-060`、`TE-REQ-061`–`TE-REQ-065`，以及 `TL-011`。

## 交互约定

- **Slip**：按住 `Ctrl` 抓住 Clip 卡片 body（不落在边缘 handle）水平拖动。
- **Slide**：按住 `Ctrl+Shift` 抓住 Clip 卡片 body 水平拖动。
- 不按修饰键的 body 拖动仍是 move；`Ctrl` 单击 body 仍是多选切换；`Ctrl`
  抓住边缘/seam 仍是 ripple/roll；`Alt` 仍是当前 gesture 的 Snap 临时反转。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标和键盘。
2. 在仓库根目录确认版本和工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备测试工程（可复制到 `tests/.tmp/` 下，不要覆盖原始 fixture）：
   - **三连工程**：V1 上三个首尾相接的 Video Clip，每个 source 两侧都有余量。
   - **受限 source 工程**：中间 Clip 的 source 已贴近起点或 Stream 末尾。
   - **gap/EOS 工程**：目标 Clip 左侧有 gap，或目标是序列最左/最右 Clip。
   - **linked A/V 工程**：V1 + 隐藏 Audio companion 的三组相邻 linked pair
     （各一张 composite card），另有一条 `sync_locked=True` 的普通轨道与内容。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### S01 Slip 移动 source 窗口（三连工程）

步骤：按住 `Ctrl` 抓住中间 Clip 的 body 向右拖约 1 秒并释放；再向左拖约
1 秒并释放。

预期：Clip 的节目位置、时长、左右相邻与下游内容都不变；source in/out 按同一
精确增量移动；卡片视觉上被高亮但几何位置不移动；每次释放只增加一个 history
entry；无 float 漂移。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S02 Slip source handle 边界（受限 source 工程）

步骤：把 source 已贴近起点/末尾的 Clip 向对应方向持续拖动并越界。

预期：transient 反馈在可证明的 source 边界硬停，不跟随 pointer 越界；越界
release 不提交非法 source；Project、history、revision、dirty 不变。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S03 Slide 双向补偿（三连工程）

步骤：按住 `Ctrl+Shift` 抓住中间 Clip 的 body 向右拖约 1 秒并释放；再向左
拖约 1 秒并释放。

预期：中间 Clip 的节目位置与时长按精确 Timeline 增量移动，source mapping
不变；左侧相邻 Clip 的 end 与右侧相邻 Clip 的 start 在共享切点同步调整，
外侧边界固定；节目总时长与内容 EOS 不变；每次释放只增加一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S04 Slide gap / 序列起点 / EOS 拒绝

步骤：对左侧有 gap 的 Clip、序列最左 Clip、以及最右（EOS）Clip 分别执行
`Ctrl+Shift` body 拖动。

预期：缺少所需相邻 Clip 时整个操作被结构化拒绝或手势不成立，不产生 mutation、
history entry 或半调整状态；Project、history、revision、dirty、selection 不变；
给出可理解的反馈，不伪造 slide。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S05 Slide 最小时长与相邻 source handle 边界

步骤：让左侧相邻 Clip 的 source 已贴近末尾，或右侧相邻 Clip 只剩一帧，再向
对应方向执行 slide。

预期：拖到最近合法边界硬停；越界 release 不提交；右侧相邻不得短于一帧；
左侧相邻 source 越界时整体拒绝且零副作用。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S06 linked A/V 原子性（linked A/V 工程）

步骤：对中间 linked pair 的 composite card 分别执行 slip 与 slide。

预期：slip 时 Video 与隐藏 Audio companion 的 source 窗口共同移动同一增量，
保持音画相对同步与共同节目范围，节目位置不变；slide 时两个成员共同移动，
同一 Track 的左右相邻 pair 的两个成员一并调整共享切点，link 与共同 range
保持；每次只增加一个 history entry，不出现半 mutation。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S07 sync lock 不参与位移

步骤：让一条 `sync_locked=True` 轨道在目标 Clip 下游有内容；分别执行 slip 与
slide，观察该轨道。

预期：slip 与 slide 都不产生下游时间位移，`sync_locked` 轨道内容保持不动；
不存在伪造的 ripple 行为；结果与关闭 `sync lock` 时一致。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S08 locked 轨道与相邻成员

步骤：锁定 primary Clip 所在轨道后执行 slip/slide；再锁定包含相邻 Clip 或
linked companion 的轨道后重复。

预期：整个操作被结构化拒绝，Project、history、revision、dirty 与 selection
全部不变，并显示可理解的锁定原因；解锁后重试成功。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S09 Snap 与 modifier（slide）

步骤：分别开启与关闭 Snap，用 `Ctrl+Shift` slide 靠近 playhead、Clip edge、
Sequence start、内容 EOS、可见 sequence point marker；再在 gesture 中按住
`Alt` 临时反转 Snap。

预期：反馈显示目标 type/time 与当前被移动边缘；提交时间与反馈一致；关闭或
`Alt` 反转后无隐式吸附；`Alt` 只影响当前 gesture，release 后恢复保存状态；
slip 不吸附。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S10 Escape / 切标签 / 关闭标签 / 单击

步骤：开始 slip 或 slide，未释放前按 `Esc`；另起手势后在未释放前切换标签；
再在未释放前关闭标签；另外单独 `Ctrl` 单击/`Ctrl+Shift` 单击一个 Clip body。

预期：拖动被取消时 Project、history、revision、dirty 与 selection 保持操作前
状态，无残留 transient overlay、无 traceback；单击不产生 slip/slide intent，
selection 仍按既有规则切换；旧标签结果不投影到新标签。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S11 单 history、Undo/Redo、Save/Reopen

步骤：执行一次 slip 与一次 slide，各自 `Ctrl+Z`/`Ctrl+Y`；Save 后关闭并重新
打开工程。

预期：每次操作只增加一个 history entry；Undo/Redo 完整恢复 source 与相邻
边界；保存重开后结果、link 与 source 映射一致；dirty 语义与既有规则一致。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S12 selection、playhead、viewport、Program refresh

步骤：观察 slip/slide 前后的 selection、playhead、zoom 与滚动位置，并检查
Program Monitor 是否刷新到 fresh 内容。

预期：selection 按既有规则保留；playhead 不自动移动；zoom 不变，仅做最小横向
滚动；Program 显示 fresh 结果；均不进入 history。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S13 既有能力回归

步骤：在本次改动后依次执行一次基础双向 trim、`Ctrl` ripple、`Ctrl` seam
roll、body move、多选 `Ctrl+单击` 后 move、Split、Delete，并各 Undo/Redo。

预期：既有行为与快捷键不受影响；`Ctrl+body` 单击仍是多选切换；基础 trim 不
暗中变成 slip/slide；各操作仍是单一 history entry；无新增 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### S14 视觉与控制台

步骤：检查窗口尺寸、轨道、composite card、drag overlay 与 pointer 反馈的
实际样子，并观察控制台输出。

预期：slip/slide 的 transient 反馈与基础 trim/move 可区分且在各 DPI 下清晰；
拖动期无闪烁/错位；控制台无 traceback、无 Qt 警告洪泛。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 结束后

1. 关闭工程后确认无遗留 claim/lock 问题与后台任务。
2. 汇总失败项与复现步骤，按当前阶段 bugfix 处理。
3. 若本次未在本地物理 Windows console 执行，整体保持 `DEFERRED`，不得以
   SSH/offscreen 结果替代。
