# 2026-09-21 Timeline Blade 卡面命中 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`TE-REQ-058`、`TE-SC-009`、`TE-REQ-051`、`TE-REQ-060`、
`TE-REQ-061`–`TE-REQ-065`、`TL-001`、`TL-012`、`OPEN-031`。

## 交互约定

- 唯一 Timeline 工具栏新增 checkable 的 Blade（razor）按钮
  （`timeline-blade-button`，图标为竖直刀线）。它在每个标签内是
  session-only 状态，不写入 Project/history/dirty/revision。
- Blade 开启后，在 Clip 卡面内部某帧单击一次即为一次 razor：命中该卡并在该帧
  分割。再次点击按钮关闭 Blade。
- 单击落在卡边缘、gap、Sequence EOS、locked Clip 或其 linked companion、
  或指针移动超过拖动阈值时，不分割且保持最后合法状态。
- `Esc` 取消尚未释放的 razor；切换标签、失焦或 renderer 失败同样取消。
- Blade 与 Edit > `&Split` 菜单/`Ctrl+B` 使用同一 `EDIT_SPLIT`、
  `SplitClipEdit` 与 Core split owner。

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
   - **单 Clip 工程**：V1 上一个 Video Clip，source 两侧均有充足余量。
   - **相邻/ gap 工程**：V1 上两个 Video Clip，中间留 gap。
   - **linked A/V 工程**：一个 linked video+audio pair（一张 composite card）。
   - **locked 工程**：上述工程再加一条或多个可锁定的 Track。
4. 启动正式入口：

   ```powershell
   movix PATH_TO_PROJECT
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### B01 Blade 工具按钮与 session-only 语义

步骤：点击 Blade 按钮，观察按钮选中态与鼠标指针；再点击一次关闭。

预期：按钮为 checkable，选中态清晰；Timeline 指针变为 razor 指示；开关
Blade 不改变 Project、history、dirty、revision、selection 或 playhead；保存
工程 JSON 后其中没有 Blade 相关字段。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B02 单 Clip 卡面内部单击分割

步骤：开启 Blade，在单个 Video Clip 卡面内部（非边缘）某帧单击一次。

预期：卡面出现一次 razor 分割；左右两侧各自成为独立卡；分割点落在点击位置的
最近 edit frame；只增加一个 history entry；左侧保留原 identity 与 primary，
右侧新卡共同高亮；playhead、zoom、滚动位置不被强制改变；无 float 漂移。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B03 linked A/V composite card 单击一次分割

步骤：开启 Blade，在 linked pair 的唯一 composite card 内部单击一次。

预期：底层 video+audio 一次原子分割；每侧仍是一张 composite card 且保持
link；右侧生成新的 pair；两侧 selection/highlight 规则与菜单 Split 一致；
不出现第二 Audio 命中面或额外可见卡；只有一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B04 点击边缘、gap、EOS 不产生副作用

步骤：分别单击卡左/右边缘、两个 Clip 之间的 gap，以及内容 EOS 之外的位置；
每次之后观察 Project、history、selection 与可见卡。

预期：均不分割、不产生 history/revision/dirty；selection 保持点击前的最后合法
状态；不出现零长 Clip、不出现第二可见卡；无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B05 locked Clip / linked companion 不产生副作用

步骤：锁定目标 Video Track（及/或 linked companion Track）后开启 Blade，
在卡面内部单击。

预期：不分割、不产生 history/revision/dirty；selection 保持最后合法状态；
解锁后同一位置可正常分割。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B06 点击位置到 edit frame 的规范化

步骤：在明显位于两帧之间的像素位置单击；记录实际分割帧。

预期：分割点取点击位置最近的 edit frame；同一点击在相同 zoom 下结果一致；
不取 playhead，也不取卡起点/终点。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B07 Escape / 拖动取消

步骤：按下卡面后未释放前按 `Esc`；另起一次按下后水平拖动超过阈值再释放；
另起一次按下后切换标签再切回。

预期：取消时 Project、history、revision、dirty 与 selection 保持操作前状态；
无残留 razor 线、无 traceback；取消后同一标签仍可正常完成一次分割。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B08 多轨 / 多标签隔离

步骤：打开两个标签，在标签 A 开启 Blade 并分割；切到标签 B 观察状态；再切回 A。

预期：标签 B 不受影响且其 Blade 状态独立（默认关闭）；标签 A 保留已提交编辑；
切换取消任何未释放的 razor，不把 A 的 razor 投影到 B。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B09 与菜单/快捷键 Split 结果一致

步骤：对等价的两份工程，一份用 Blade 卡面单击，另一份用 Edit > `&Split` 或
`Ctrl+B` 在同一帧分割；比较结果。

预期：Timeline 形状、link 配对、左右 selection/primary 与 history 行为一致。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B10 Undo / Redo / Save / Reopen

步骤：执行一次卡面 Blade 分割，`Ctrl+Z`/`Ctrl+Y`；Save 后关闭并重新打开工程。

预期：Undo/Redo 完整恢复/重建分割与 link；单 history entry；保存重开后结果与
link 一致；dirty 语义与既有规则一致。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B11 razor 视觉与 renderer 失败

步骤：观察 Blade 开启后的指针指示与按下时的竖直 razor 线；在 razor 按下期间
触发一次 renderer 失败/重建（关闭再打开标签或让窗口 surface 重建）。

预期：razor 线只在按下的卡面高度范围内显示且随卡几何对齐；renderer 失败或
重建会取消 pending razor，不产生 history，恢复后无残留 razor。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B12 既有能力回归

步骤：在本次改动后依次执行一次基础双向 trim、`Ctrl` ripple、`Ctrl` seam
roll、`Ctrl` body slip、`Ctrl+Shift` body slide、body move、多选 `Ctrl+单击`
后 move、菜单/快捷键 Split、Delete，并各 Undo/Redo。

预期：既有行为、快捷键与工具栏其它按钮不受影响；各操作仍是单一 history
entry；无新增 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B13 视觉与控制台

步骤：检查工具栏新增按钮、窗口尺寸、轨道、composite card、razor 与 selection
高亮的实际样子，并观察控制台输出。

预期：Blade 按钮与既有工具栏按钮风格一致且在各 DPI 下清晰；卡面/卡片几何不
错位；控制台无 traceback、无 Qt 警告洪泛。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B14 press 期间 revision 改变（stale razor）

步骤：在卡面按下 razor 但不释放；在此期间用真实 Track 菜单/命令提交一次无关编辑
（例如锁定另一条伴随音轨）；然后释放。

预期：释放不产生分割；Project、history、revision、dirty、selection 与 playhead
保持无关编辑后的状态；无残留 razor/overlay、无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B15 多条伴随音轨（A1/A2）独立锁

步骤：使用一个视频轨下带 A1、A2 两条隐藏伴随音轨（各承载一组 linked pair）
的工程；只锁定 A2，然后对 A1 卡面与 A2 卡面各做一次 razor 单击。

预期：A1 卡面正常一次分割；A2 卡面因自身 Track 被锁而整体拒绝，不产生
history/revision/dirty 或 selection 变化；不因 A1 未锁而误判 A2。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### B16 razor 反馈与实际切点一致

步骤：在两帧之间的像素位置按下 razor，观察竖直 razor 线位置；释放后比较
实际分割帧。

预期：razor 线落在规范化后的最近 edit frame，而不是原始 press 像素；实际分割
点与 razor 线位置一致；同一点击在相同 zoom 下可重复。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 结束后

1. 关闭工程后确认无遗留 claim/lock 问题与后台任务。
2. 汇总失败项与复现步骤，按当前阶段 bugfix 处理。
3. 若本次未在本地物理 Windows console 执行，整体保持 `DEFERRED`，不得以
   SSH/offscreen 结果替代。

## 累计延期人工验收清单

以下条目仍等待本地物理 Windows console 正式 `movix` 入口验收，按需合并为一次
集中验收：

| 能力 | 正式入口 | fixture / 前置 | 精确交互 | 预期可见结果 | 证据边界 |
| --- | --- | --- | --- | --- | --- |
| Timeline 基础双向 Trim | `movix PATH_TO_PROJECT` | 单 Clip 与 linked A/V 工程 | 拖动卡左右边缘 | 边缘 trim、linked 共同边界 | 见 `2026-09-15-timeline-trim.md`，未执行 |
| Timeline Snap × Trim | `movix PATH_TO_PROJECT` | 含 marker/相邻 Clip 的工程 | trim 时开关 Snap / 按 `Alt` | 吸附反馈、临时反转、硬停 | 见 `2026-09-17-timeline-snap-trim.md`，未执行 |
| P1 Ripple / Roll Trim | `movix PATH_TO_PROJECT` | 多轨 + linked A/V 工程 | `Ctrl` 边缘 / `Ctrl` seam 拖动 | ripple 下游位移、roll 切点调整 | 见 `2026-09-19-ripple-roll-trim.md`，未执行 |
| P1 Slip / Slide Trim | `movix PATH_TO_PROJECT` | 三连/受限 source 工程 | `Ctrl` body / `Ctrl+Shift` body 拖动 | source 窗口移动、相邻补偿 | 见 `2026-09-20-timeline-slip-slide.md`，未执行 |
| Timeline 菜单/快捷键 Split | `movix PATH_TO_PROJECT` | 单 Clip 与 linked A/V 工程 | 选中 Clip 后在内部帧 `Ctrl+B` | 一次原子分割、左右高亮 | 见 `2026-09-18-timeline-blade-split.md`，未执行 |
| Timeline Blade 卡面命中（本次） | `movix PATH_TO_PROJECT` | 单 Clip / linked A/V / gap / locked / 多伴随 A1+A2 工程 | 开启 Blade 后卡面内部单击、边缘/gap/EOS/locked、press 期间 revision 改变后释放、`Esc`、切标签 | 卡面一次分割、stale/locked 零副作用、razor 与切点一致 | 本文件 B01–B16，未执行 |
| Sequence Point Marker | `movix PATH_TO_PROJECT` | 含 marker 的工程 | ruler 右键 Add/Rename/Recolor/Delete、拖动 | marker 选择/移动/持久化 | 见 `2026-09-16-sequence-point-marker.md`，未执行 |
| Source → Timeline Append / Insert / Overwrite | `movix PATH_TO_PROJECT` | 已确认流工程 | Source Monitor 按钮 + patch/target | 对应原子编辑与隔离 | 见 `2026-09-12/13/14-*.md`，未执行 |
| 非 `zh_CN` 真实系统 locale | `movix` / `movix tests/fixtures/media/linked_av_project.movix.json` | 真实非 `zh_CN` Windows locale | Welcome/Workspace 静态文本 | English fallback 稳定 | 见 Foundation §20.17，未执行 |
