# 2026-09-19 P1 Ripple / Roll Trim 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`OPEN-043` 方案 B（首次 P1 交付 ripple/roll）、`TE-SC-025`、
`TE-REQ-050`、`TE-REQ-051`、`TE-REQ-053`（sync-lock 位移语义）、
`TE-REQ-057`、`TE-REQ-060`、`TE-REQ-061`–`TE-REQ-065`，以及
`TL-011`。

## 交互约定

- **Ripple trim**：按住 `Ctrl` 抓住 Clip 的 start/end 边缘拖动。
- **Roll trim**：按住 `Ctrl` 抓住两个首尾相接 Clip 的共享接缝拖动。
- 不按 `Ctrl` 的边缘拖动仍是基础双向 trim；`Alt` 仍是当前 gesture 的 Snap 临时反转。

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
   - **gap 工程**：V1 上两个 Video Clip，中间留一段 gap，source 两侧有余量。
   - **相邻工程**：V1 上两个首尾相接的 Video Clip（无 gap），source 两侧有余量。
   - **linked A/V 工程**：V1 + 隐藏 Audio companion 的两组 linked pair（各自
     一张 composite card，彼此留 gap），另有一条 `sync_locked=True` 的普通轨道。
   - 每个工程至少包含一条额外轨道与内容，用于观察 sync lock 参与范围。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### R01 Ctrl + 右边缘 ripple 向内（gap 工程）

步骤：按住 `Ctrl`，抓住第一个 Clip 的右边缘向左拖约 1 秒并释放。

预期：第一个 Clip 右边界左移；其后的 Clip（含 gap 后的内容）按同一精确时间
增量整体左移；source start 不变；只增加一个 history entry；`Ctrl` 松开后恢复
普通行为。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R02 Ctrl + 左边缘 ripple 向内

步骤：按住 `Ctrl`，抓住第一个 Clip 的左边缘向右拖约 1 秒并释放。

预期：第一个 Clip 的 Timeline 起点钉在合法帧边界，source in-point 与 duration
按增量调整，其尾部与下游内容整体左移以关闭头部 gap；无 float 漂移；
只增加一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R03 Ripple 向外（source 有余量）

步骤：按住 `Ctrl`，分别把右边缘/左边缘向外拖到 source handle 允许的范围并释放。

预期：可证明的 source/轨道空间内可向外延伸，下游内容按增量右移；到达
source 或最小时长边界时 transient 几何与 proposal 在最近合法边界硬停，不
回弹；越界继续拖动不提交。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R04 Roll（相邻工程）

步骤：按住 `Ctrl`，抓住两个首尾相接 Clip 的共享接缝向右（再向左）拖动约 1 秒
并释放。

预期：左侧 Clip 的尾端与右侧 Clip 的首端同步移动，共享切点位移；两侧 source
映射按增量调整；不移动任何其他 Clip；节目总时长不变；只增加一个 history
entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R05 Roll 边界：gap / EOS / 最小时长 / source handle

步骤：在 gap 处尝试 `Ctrl` 拖动；在带相邻 Clip 的接缝处向两侧拖到最小时长与
source handle 边界。

预期：gap 或没有右侧邻居时不进入 roll（保留基础 trim 或拒绝），不伪造 roll；
最小时长与 source handle 越界时在最近合法值硬停；release 不产生非法 mutation。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R06 sync lock 参与范围

步骤：在 gap 工程中，让另一条轨道在 ripple 影响范围内有内容；先保持
`sync_locked=True` 执行 `Ctrl` ripple，再关闭该轨道 `sync lock` 重复。

预期：`sync_locked=True` 时该轨后续内容按同一增量位移；关闭后该轨保持不动；
两次结果都可预见且各为一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R07 locked 轨道与受影响成员

步骤：锁定一个在 ripple 影响范围内确有需要位移内容的 `sync_locked=True` 轨道，
执行 `Ctrl` ripple；再锁定 primary 或 linked companion 重复。

预期：整个操作被结构化拒绝，Project、history、revision、dirty 与 selection 全部
不变，并显示可理解的锁定原因；解绑后重试成功。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R08 linked A/V 原子性

步骤：在 linked A/V 工程中按住 `Ctrl` 拖动 composite card 的边缘触发 ripple，
再在相邻两组 linked pair 的共享接缝触发 roll。

预期：Video 与隐藏 Audio companion 共同参与；下游两组 pair 一并位移；
link、共同 range 与可解释 source 对应保持；一次只增加一个 history entry；
不出现半 mutation 或半 link。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R09 Snap 开启 / 关闭与 modifier

步骤：分别开启与关闭 Snap，用 `Ctrl` ripple/roll 靠近 playhead、Clip edge、
Sequence start、内容 EOS、可见 sequence point marker；再在 gesture 中按住
`Alt` 临时反转 Snap。

预期：反馈显示目标 type/time 与当前被调整边缘；提交时间与反馈一致；关闭或
`Alt` 反转后无隐式吸附；linked A/V 共同吸附并共同硬停；release 恢复 Snap 状态，
不修改保存的开关。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R10 Escape / 切标签 / 关闭标签

步骤：开始 `Ctrl` ripple 或 roll，未释放前按 `Esc`；另起手势后在未释放前切换
标签；再在未释放前关闭标签。

预期：手势被取消或按已接受规则结束；Project、history、revision、dirty 与
selection 保持操作前状态；无回弹动画、无残留 transient overlay、无 traceback；
旧标签结果不投影到新标签。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R11 单 history、Undo/Redo、Save/Reopen

步骤：执行一次 `Ctrl` ripple 与一次 `Ctrl` roll，各自 `Ctrl+Z`/`Ctrl+Y`；
Save 后关闭并重新打开工程。

预期：每次操作只增加一个 history entry；Undo/Redo 完整恢复两侧与参与轨内容；
保存重开后结果、link 与 source 映射一致；dirty 语义与既有规则一致。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R12 selection、playhead、viewport、Program refresh

步骤：观察 `Ctrl` ripple/roll 前后的 selection、playhead、zoom 与滚动位置，并
检查 Program Monitor 是否刷新到 fresh 内容。

预期：selection 按既有 trim 规则保留；playhead 不自动移动；zoom 不变，仅做
最小横向滚动；Program 显示 fresh 结果；均不进入 history。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R13 既有能力回归

步骤：在本次改动后依次执行一次基础双向 trim、body move、Split、Delete、
Append/Insert/Overwrite 与 sequence marker 新增/移动，并各 Undo/Redo。

预期：既有行为与快捷键不受影响；基础 trim 不暗中变成 ripple/roll；各操作仍是
单一 history entry；无新增 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### R14 视觉与控制台

步骤：检查窗口尺寸、轨道、composite card、edge handle 与 transient overlay 的
实际样子，并观察控制台输出。

预期：卡片、抓手与反馈在各 DPI 下清晰；拖动期无闪烁/错位；控制台无
traceback、无 Qt 警告洪泛。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 结束后

1. 关闭工程后确认无遗留 claim/lock 问题与后台任务。
2. 汇总失败项与复现步骤，按当前阶段 bugfix 处理。
3. 若本次未在本地物理 Windows console 执行，整体保持 `DEFERRED`，不得以
   SSH/offscreen 结果替代。
