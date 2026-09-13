# 2026-09-13 Timeline 解除音画关联 人工验收

状态：待测（DEFERRED）

本清单只使用正式 Windows 本地桌面和 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收。每项首次执行后填写结果；遇到异常先记录，
不要反复操作直到“碰巧通过”。

覆盖锚点：`TE-REQ-026`、`TE-REQ-026A`、`TE-REQ-026B`、`TE-REQ-049A`、
`TE-REQ-051`、`TE-SC-003`，以及 `docs/core/TIMELINE_CORE_PYTHON_API_V0_2.md`
§12 已接受的 unlink 后继契约。

## 交互约定

- **解除音画关联**：点击 Product（☰）> Edit > `Unlink Audio and Video`。
- 操作对象是当前 primary 所代表的**完整 linked pair**；本轮不支持多选批量
  unlink，也不存在第二个音频主选。
- 入口经唯一 `WorkspaceCommandRouter` 的 `EDIT_UNLINK` 提交；成功后只删除
  `timeline.av_clip_links` 中的 exact link，两个 Clip 全部字段逐值保留。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标、键盘和耳机/扬声器。
2. 在仓库根目录确认版本和工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备测试工程。把已有 linked A/V fixture 连同媒体复制到本任务临时目录，
   这样 Save 不会改动仓库内 fixture：

   ```powershell
   New-Item -ItemType Directory -Force -Path 'tests\.tmp\timeline-unlink\manual' | Out-Null
   Copy-Item 'tests\fixtures\media\av_sync_preview_project.movix.json' 'tests\.tmp\timeline-unlink\manual\unlink.movix'
   Copy-Item 'tests\fixtures\media\av_sync_preview.mp4' 'tests\.tmp\timeline-unlink\manual\av_sync_preview.mp4'
   ```

   该工程是 V1 + A1 上的三组相邻 linked pair（`video-a/audio-a` 等），A1 是
   只含 linked companion 的隐藏轨；媒体含有短促提示音，便于核对声音。
4. 启动正式入口：

   ```powershell
   movix tests\.tmp\timeline-unlink\manual\unlink.movix
   ```

   记录：版本：__________ 日期/操作者：__________

## 验收用例

### U01 单卡识别与入口可见

步骤：观察三组 linked pair；单击第一张 composite card；打开 Product > Edit
菜单。

预期：每组 linked pair 只显示一张 composite card；卡内有一个素材名、非颜色
linked 标记和 `V`/`A` resource 视觉；单击只选中整卡，Video Clip 为 primary；
A1 轨道不单独显示；Edit 菜单中 `Unlink Audio and Video` 可见且可用。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U02 解除后立即呈现两卡并恢复音频轨

步骤：选中第一张卡后执行 Product > Edit > `Unlink Audio and Video`；观察
Timeline 与 Track 头；再对比下方 Project 内容（无需读代码，看卡片数量）。

预期：原来的一张 composite card 立即变成两张可独立选择的普通 card（V1 上
一张 Video、A1 上一张 Audio）；companion-only Audio Track A1 立即出现；V1
与 A1 上其余 linked pair 仍然是单卡；A1 上不重复绘制其余 linked audio；
只有一个 history entry；工程变为 dirty。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U03 声音在 unlink 前后保持等值

步骤：把 playhead 放在第一组 pair 的节目范围内，播放一小段并记住声音；执行
unlink；在相同位置再次播放。

预期：unlink 前后听到的内容、音量与时间对齐完全一致；不出现静音、重复或
错位；mute/solo、source patch 与 mix 未被改变；不创建新 Asset、不提取或
复制音频。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U04 两个 Clip 可独立选择

步骤：unlink 后分别单击新出现的 Video card 与 Audio card；再空白处单击。

预期：两张卡可分别单独选中，各自显示自己的 selection 轮廓且不产生第二个
Audio 主选或 pair selection；空白单击清除 selection 但不移动 playhead。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U05 Undo / Redo 单卡切换

步骤：执行一次 unlink；按一次 Undo（或 Timeline Undo 按钮）；再按一次 Redo。

预期：Undo 恢复原 exact link identity，两张独立 card 立即重新组合为一张
composite card，audio 派生选择回到单卡；Redo 再次只删除 link 并展开为两卡；
每次各自一个 history 事务，Clip 的位置、范围、source mapping 与媒体引用
全程不变。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U06 locked companion 整体拒绝

步骤：选中第一张卡；在 V1 轨头的音频伴随控制上锁定隐藏的 A1（Track 头
Audio lock）；再次执行 `Unlink Audio and Video`。

预期：操作整体被结构化拒绝，显示可理解的锁定反馈；Project、history、
revision、dirty、selection 与 playhead 无任何变化；link 与单卡保持不变；
解锁 A1 后重试成功。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U07 非 linked 目标禁用

步骤：在 A1 上放一个独立 Audio Clip（或使用不 linked 的 Clip）；单选它；打开
Product > Edit 菜单。

预期：`Unlink Audio and Video` 处于禁用状态，显示“请先选择一个已关联音画的
片段”一类反馈；点击不产生任何 mutation 或空 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U08 Save / 关闭重开

步骤：unlink 第一组 pair；`Ctrl+S` 保存；关闭标签并重新用 `movix` 打开同一
工程。

预期：重开后仍是两张独立 card、A1 可见且不含未解除的 link 残留；其余两组
pair 仍是单卡；dirty 为 false；规范 Project JSON 只通过 `av_clip_links`
缺席表达本次 unlink。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U09 playhead、zoom、Program 与多标签

步骤：记录 unlink 前后的 playhead、zoom 与滚动位置；观察 Program Monitor；
再打开第二个标签重复一次操作。

预期：playhead 不自动移动；zoom 不变，只做最小可见性滚动；Program 刷新到
fresh 结果；两个标签的 Project/history/selection 完全隔离，互不产生 history
或 dirty。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### U10 视觉与控制台

步骤：检查窗口尺寸、轨道头、composite card / 普通 card、`V`/`A` resource
视觉与 selection 反馈在各窗口尺寸下的实际样子；观察控制台输出。

预期：卡片几何稳定、文字/表格线清晰、无重叠或错位；unlink 的视觉切换即时
且无闪烁；控制台无 traceback、无 Qt 警告洪泛、无 media error。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 结束后

1. 关闭工程后确认无遗留 claim/lock 问题与后台任务。
2. 汇总失败项与复现步骤，按当前阶段 bugfix 处理。
3. 若本次未在本地物理 Windows console 执行，整体保持 `DEFERRED`，不得以
   SSH/offscreen 结果替代；声音等值项必须来自真实播放。
