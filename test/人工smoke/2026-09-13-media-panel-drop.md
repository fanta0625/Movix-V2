# 2026-09-13 Media Panel → Timeline 拖放放置 正式产品闭环人工验收清单

状态：待执行（本清单由本地 Windows 物理 console 执行；offscreen QTest 与测试窗口不替代正式验收）

本清单验证 [Timeline Requirements `TE-REQ-021A`、`TE-REQ-046`–`TE-REQ-052A`、`TE-SC-031`](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[Media Requirements §12 `MA-SC-026`/`MA-SC-026A`](../../docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) 与 [Workspace Lifecycle §28.10](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 的 direct-manipulation Add 用户结果：从正式 Media Panel 拖动当前工程已提交素材到可见 Timeline 轨道与时间，松手后异步取得 fresh 媒体证据、经唯一 Router/ProjectSession 一次原子提交，并支持 Undo/Redo 与 Save/Reopen。

输入全部来自仓库内可重建 fixture（`tests/fixtures/media/`）或用户自有文件；不得引用任务结束时会删除的临时工程。

## 开始前

1. 在本地 Windows console 登录桌面，连接并使用真实鼠标与键盘。
2. 在仓库根目录确认版本与工作区状态：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备可重建输入（任选其一或全部）：
   - 空序列工程：复制 `tests/fixtures/media/av_sync_preview_project.movix.json` 与 `av_sync_preview.mp4` 到同一目录，删除工程内全部 track items 与 `av_clip_links` 后另存；或
   - 多流工程：复制 `tests/fixtures/media/linked_av_project.movix.json` 与 `av_multistream.mp4` 到同一目录；或
   - 用户自有视频（对照“正式 Import”路径）。
4. 记录机器路径：__________ 版本：__________ 执行/复核者：__________

   记录 fixture 目录（本次实际复制到的位置）：__________________________________

## 验收用例

### M01 正式入口 + 空 Sequence 中 linked A/V 落卡（非零时间）

步骤：
1. 启动 `movix PATH_TO_PROJECT`（空序列工程）。
2. 若使用新建工程路径：通过正式 `Import Media...` 导入视频，等待 Media Panel 显示素材行。
3. 确认 Timeline 可见 V1 与 A1 轨道（不足时用正式轨头 Add Video/Audio Track 建立）。
4. 在 Media Panel 左键按住素材行，拖动越过 Media Panel 边界到 Timeline 的 V1 轨道约 2.0 秒处，保持不松手。
5. 观察拖动期间的 ghost。
6. 松手。

预期：
- 拖动期间 ghost 覆盖 V1 轨道，显示目标轨、规范化时间与合法色调；不出现真实 Clip/Track，Undo 计数不增加。
- 松手后出现 1 张 composite linked A/V 卡片，Video 分量为 primary。
- 卡片起始时间为 2.0 秒，V1 与 A1 上各 1 个 Clip 且时间范围一致，二者存在 link。
- ghost 的轨道与时间与最终卡片一致。
- 选中新内容，焦点交 Timeline，Program playhead 仍为 0，zoom 不变，Program Monitor 刷新。
- 恰好产生 1 个 history entry。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M02 Video-only / Audio-only

步骤：
1. 打开工程，在 Media Panel 双击素材激活到源监视器。
2. 在源监视器 patch 区域关闭 Audio patch，拖动素材到 V1 约 1.0 秒处松手。
3. 再关闭 Video patch、启用 Audio patch，拖动素材到 A1 约 3.0 秒处松手。

预期：
- 第一次只产生 Video Clip，A1 无新内容。
- 第二次只产生 Audio Clip，V1 无新内容。
- 两次各 1 个 history entry。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M03 多流素材明确选流

步骤：
1. 打开多流工程（`linked_av_project.movix.json` + `av_multistream.mp4`）。
2. 在 Media Panel 双击多流素材激活到源监视器，启用 Video 与 Audio patch。
3. 不选择具体流，直接拖动到 V1 轨道约 10.0 秒处松手。
4. 在源监视器为 Audio 明确选择一条流后重复拖动。

预期：
- 第一次不放置任何内容（`stream_ambiguous`），给出“在源监视器中明确选择流”的恢复提示，history 不增加。
- 第二次成功放置用户明确选择的分量，不按第一流或显示顺序猜测。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M04 Collision / locked / 缺伴随目标 / 不兼容轨

步骤：
1. 先成功放置一次卡片；再在同一轨道同一时间重复拖动松手。
2. 解锁后用轨头锁定该轨道（V1）后重复拖动。
3. 删除唯一的音频轨（正式轨头 Delete Track）后，把 linked A/V 素材拖到 V1。
4. 把仅含视频分量的素材拖到 A1 轨道（关闭 Video patch，或使用 video-only 素材）。

预期：
- 四种情况都不产生新 Clip、不产生半 pair、history 不增加。
- collision/locked/缺伴随目标/不兼容轨分别给出既有结构化原因与恢复动作（无伴随目标提示在 Source Monitor patch 区域明确选择目标）。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M05 缩放与滚动后的精确落点

步骤：
1. 用 Timeline 工具栏 Zoom In 数步，必要时用水平滚动条向右滚动。
2. 在 V1 约 4.0 秒处（当前可见范围）拖动松手。

预期：
- ghost 落点与最终卡片起始时间一致，且为规范化帧时间。
- 横向滚动、缩放与轨头布局都未导致时间漂移。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M06 Undo/Redo、Save/Reopen

步骤：
1. 连续拖放两次到不同位置。
2. Undo 一次、Redo 一次。
3. 保存（Ctrl+S）后关闭并重新用 `movix PATH_TO_PROJECT` 打开。

预期：
- 每次拖放恰好 1 个 history entry；Undo/Redo 成对恢复。
- 重开后卡片位置、V1/A1 成员与 link 完整保留。
- Program Monitor 与播放核对画面与原声正确。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M07 pending 响应、取消、焦点、DPI 与 traceback

步骤：
1. 在素材较大/较慢时拖放一次，观察 pending 期间窗口仍可移动、最小化与响应。
2. 再次拖动，按 Esc 取消；再拖动并拖出 Timeline 后松手。
3. 切换项目标签、关闭标签后释放拖动。
4. 在 100% 与 150% DPI 下重复 M01。

预期：
- pending 期间 GUI 不冻结、不出现无响应白屏；取消/拖出/切标签零副作用。
- 取消后旧 delivery 不污染 selection、playhead、pending 或 Project。
- 跨标签拖放被拒绝，不落到另一工程。
- 无控制台 traceback；Debug 启动（`movix --debug`）无异常。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M08 拖动预览区域切换、Clip 外观、DPI 与残影

本用例验证 [Desktop UI Foundation §20.19.3](../../docs/architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) 与 [Workspace Lifecycle §28.10](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 的拖动预览：Timeline 画布外跟随鼠标的缩略图卡片只说明“正在拖什么”；进入编辑画布后卡片隐藏，改由既有 placement ghost 以接近最终 Clip 卡面的外观说明“落在哪、持续多长、是否允许”；两者互斥，不得抢焦点或改变鼠标捕获。

步骤：
1. 打开含至少一个素材的工程，等待 Media Panel 卡片显示代表缩略图；再准备一个无可用缩略图的素材（audio-only、offline、changed 或 no-representative-stream）。
2. 在素材卡片上按住左键但保持不动（小于既有 start 距离），确认只发生选择，不出现浮层；继续拖动越过 start 距离，确认鼠标旁出现半透明小卡片（缩略图 + 省略名称），偏向指针一角且不遮挡指针。
3. 从缩略图区域与名称区域分别起拖各一次，确认两次都显示同一素材的卡片。
4. 缓慢移过普通 Widgets（Media Panel、Program Monitor、分裂条），观察卡片始终跟随。
5. 进入嵌入式 Timeline 轨道画布：确认浮动卡片立即消失，目标轨上出现一张贴近该轨道的 Clip 形 ghost（与最终 Clip 相同的轨道色/圆角/边框/省略标签；linked A/V 显示 `LINKED` 与 Video 复合卡配色）。
6. 左右移动指针跨越不同轨道与时间：ghost 贴合目标轨道，ghost 左边缘对齐落点时间，宽度体现素材有效时长并随当前缩放变化；同一时刻不得同时看到浮动卡片与 ghost。
7. 把指针移到时间尺、轨头/gutter、Media Panel 或其他面板：确认 ghost 消失、浮动卡片恢复；再移回轨道画布，ghost 重新出现（同一素材，不换名/换图）。
8. 用工具栏 Zoom In/Out 与横向滚动后重复步骤 5–7，确认 ghost 与浮动卡片都随之正确。
9. 在合法空白落点松手：确认落卡轨道、起始时间与宽度与刚才 ghost 一致，只产生一次 history；Undo/Redo 后再次核对。
10. 先在 V1 落一个 Clip，再把同一素材拖到其位置制造 collision；把一个轨道 Lock；再对不兼容轨/缺伴随目标轨道拖动：确认 ghost 显示禁止态（错误色），松手后出现既有结构化 blocker 与恢复提示，Project 不变。
11. 用零轨道工程拖到 Timeline 画布：确认 ghost 宣告将创建的轨（如 V1/A1），拖动期间不出现真实 Track/Clip，松手后同一事务建轨落卡。
12. 拖动中按 Esc、切标签、关标签、删除被拖素材，再分别做一次；再拖动一次把指针移到窗口外松手。
13. 在 100%、150%、200% DPI 与普通窗口/最大化下重复步骤 2、5、7、9，并靠近屏幕右下边缘。
14. 观察控制台（含 `movix --debug`）是否有 traceback。

预期：
- 阈值以下不显示浮层且不改变既有选择/双击行为；越过阈值并 armed 后才显示。
- 浮动卡片显示被拖 Asset 的现有代表缩略图与省略名称，无缩略图时用既有诚实占位，不触发额外 probe/decode，也不因缩略图迟到、布局变化或滚动换成其他素材。
- 画布外的浮动卡片跨 Widgets 与嵌入式 QQuickView 全程跟随，不被 Timeline 原生子窗口遮住；卡片不抢焦点（Workspace 不失去激活）、不拦截 move/release。
- 进入编辑画布后浮动卡片隐藏，只保留同一 placement ghost；ghost 的外观复用正式 Clip 卡面主题与视觉规则（轨道色、radius、边框、省略标签，linked A/V 为 `video_clip` + `LINKED` 复合卡），其轨道、时间、宽度、有效范围、参与分量与合法性全部来自既有 app placement 投影；宽度体现有效时长与当前缩放，非法落点为禁止态。
- 时间尺、轨头/gutter 与其他面板都不是可落轨区域：那里不显示 ghost，而是恢复浮动卡片。
- 松手后落卡的轨道/位置/宽度/外观与 ghost 一致，只产生一次 history；非法落点保留既有 blocker/message/recovery 且 Project/history/dirty/revision 不变；空 Timeline 拖动期间不创建真实 Track/Clip。
- 区域切换与浮层显隐不抢焦点、不影响 move/release、不闪烁、无残影、不重复提交。
- release、pending、Esc、切/关标签、Asset 移除、renderer revoke 与窗口外松手后两种预览都立即消失、无残影、无内存/图片引用残留；仅离开 Timeline 时按既有 armed 生命周期保留跟随卡片，不结束整个素材拖动。
- 无控制台 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M09 多轨纵向目标切换（Video / Audio 轨间上下移动）

本用例验证 `TE-REQ-052A`/`TE-SC-031` 的纵向落轨与 ghost/提交一致：横向位置只表示精确 Time，纵向位置表示目标轨；ghost 在所有兼容 Video/Audio 轨之间随鼠标移动。

准备：从正式入口 `movix --debug` 启动（或 `movix PATH_TO_PROJECT`），用 New 新建工程或打开一个既有工程，再经正式 Media Panel `Import` 导入 `tests/fixtures/media/av_sync_preview.mp4`；为对照准备一份只保留 Video stream 的同一 Asset（video-only）与一份只保留 Audio stream 的同一 Asset（audio-only）。另把工程 Track 改为两条 Video 轨（V1、V2）与两条 Audio 轨（A1、A2），清空全部 items 与 `av_clip_links`；再准备一个零轨道工程。记录控制台（`--debug`）输出，尤其 `media-drop` 阶段行与结构化取消/拒绝原因。

步骤：
1. 用 video-only Asset 从 Media Panel 拖入，先在 V1 中部悬停，再缓慢上移/下移到 V2，观察 ghost。
2. 在 V2 的明确时间松手，检查落卡轨道与起始时间；随后 Undo/Redo、Save/Reopen 复核。
3. 再用 linked A/V Asset 从 V1 悬停后下移到 A1，观察 companion；在 A1 松手。
4. 再用 linked A/V Asset 从 A1 悬停后上移到 V1，观察 companion；在 V1 松手。
5. 用 audio-only Asset 在 A1 与 A2 之间上下切换，观察 ghost 的轨道/y/时间标签；在 A2 的明确时间松手，确认只落在 A2，Video 轨显示不兼容禁止态。
6. 在源监视器关闭 Video patch，把带音频的 Asset 分别悬停 V1 与 A1。
7. 建立两条 Audio 轨（A1、A2）后，把 linked A/V 悬停 V1 与 A1；再建立两条 Video 轨，悬停 V1（companion 唯一时合法）与 A1（companion 不唯一）。
8. 用轨头锁定 V2，把 video-only Asset 悬停 V2 与 V1；再只保留一条 Audio 轨并锁定它，把 linked A/V 悬停 V1（companion 被锁）。
9. 在 A1 保留一个既有 linked pair，另建空 V2；把 linked A/V 悬停 V2：V2 本身为空，但 companion A1 在落点碰撞，ghost 必须显示禁止态，松手零副作用。
10. 空 Timeline 回归：打开零轨道工程，把 linked A/V 与 video-only/audio-only 分别拖到画布非零时间，观察 ghost 宣告将创建的轨；松手后确认同一事务建轨落卡，Undo 一次同时撤销新轨与新内容；已有任一轨道后的新建副轨行为改由 M10 覆盖（轨道间 gap 仍不建轨）。
11. 主轨磁性回归：把工程设为主视频轨 V1 并放置 A/B/C，磁性开启；在与主轨边界相交的 companion Audio 轨上放一个跨越吸附边界的项，在主轨边界落点悬停观察 `target_collision` 并松手确认零副作用；把该项移到边界之后（起点不早于吸附边界）重试，确认 ghost 合法且该项随插入整体右移；关闭磁性后同一落点确认按精确时间放置、不位移。
12. 对上述各次悬停按 Esc 取消；另做一次在 V2 松手，然后 Undo/Redo、Save/Reopen。

预期：
- 纵向移动时 ghost 的轨道、y/height 与色调随目标轨变化，横向时间保持不变；同一时刻只有一张 placement ghost，拖动期间不出现真实 Track/Clip、history 不增加。
- video-only 只能落在 Video 轨，Audio 轨显示 `drop_target_incompatible`；audio-only 反之，且只在悬停的 Audio 轨（A1/A2）之间切换，提交轨道与 ghost 逐值一致。
- linked A/V 在 Video 轨与 Audio 轨都可落：落在哪条轨，该轨分量即 primary，另一分量为 companion；companion 复用唯一 `TargetPatchSession` 目标规则，不按 ordinal 猜测，也不产生半个 pair。
- 关闭 Video patch 后，Video 轨显示不兼容禁止态，Audio 轨合法且 ghost 不再宣告 LINKED。
- companion 不唯一（两条 Audio 轨 / 两条 Video 轨）时该 lane 显示 `patch_target_missing`，松手零副作用，不自动改投其他轨；companion 轨被锁时同样显示 `patch_target_missing`。
- 锁定 V2 悬停显示 `target_locked`，V1 仍合法；松手到 V2 不产生任何新内容。
- 直接目标轨为空但 companion 轨在落点已有内容（含既有 linked pair 的隐藏 audio 成员）时，ghost 显示 `target_collision`，松手零副作用。
- 空 Timeline 拖动期间不创建真实 Track/Clip，ghost 宣告的轨与松手后实际创建的轨一致；已有轨道时的轨道外新建区域按 M10 处理。
- 主轨磁性开启时只豁免确实会按插入规则被推动的内容：companion 项起点不早于吸附边界时 ghost 合法且被整体右移，跨越吸附边界时 ghost 显示 `target_collision` 且松手零副作用；磁性关闭时按精确时间放置、不位移。
- 松手按当前目标轨一次原子落卡，起始时间与 ghost 一致，恰一个 history entry；Undo/Redo 与 Save/Reopen 保留目标轨与 linked pair。
- `movix --debug` 控制台的 `media-drop` 阶段行与结构化原因一致，全程不出现 traceback。

结果：□ 通过  □ 失败  □ 未执行
证据/备注：____________________________________________________________

### M10 非空 Timeline 拖入新副轨区域（`TE-REQ-115`–`TE-REQ-119`、`TE-SC-043`–`TE-SC-045`）

本用例验证“已有主轨与 Clip 时，把素材拖到轨道集合之外的空白编辑画布，看到 Clip ghost 与新建轨提示，松手原子建副轨落卡”的产品闭环。

准备：从正式入口 `movix --debug` 启动（或 `movix PATH_TO_PROJECT`）。经正式 Media Panel `Import` 导入 `tests/fixtures/media/av_sync_preview.mp4`，并让工程 Timeline 至少有一条 Video 主轨（`⋮` → “设为主轨道”）与内容（可用同一 Asset 先正常拖到主轨形成 Clip）；全部轨道都可见且画布下方有可放置的空白编辑画布。为覆盖组件组合，另准备只保留 Video stream 与只保留 Audio stream 的同一 Asset。若要覆盖显式 companion，先在 Source Monitor 双击激活 Asset、在 patch 区域选定 Audio 目标轨。记录 `--debug` 控制台的 `media-drop` 阶段行。

步骤：
1. 用 video-only Asset 按住并从 Media Panel 拖到主轨之外的空白编辑画布（横向对准 2 秒处），观察浮动卡片消失、出现 Clip 形 ghost 与“新建视频轨道”提示；`hover` 期间检查 history/轨道/Clip 均不变。
2. 在同一拖动手势中依次移回主轨、移到已有副轨、回到空白新建区、再移出编辑画布（时间尺/画布外），观察 ghost 区域与轨道/时间规则的切换；最后回到 2 秒处松手。
3. 检查新建轨的插入位置（video 轨插在最后一个 Video 轨之后）、Track 名称与默认 lock/sync-lock/mute/solo，以及松手后主轨的 identity 与内容完全不变。
4. 用 linked A/V Asset 拖到空白新建区（无显式 Audio patch 目标）松手，确认同一事务新建 Video 副轨与 Audio companion 轨并保持完整 link；再用 linked A/V 且已在 Source Monitor 显式选定 Audio 目标轨时拖到新建区，确认复用该目标轨；随后把该目标轨锁定（或在落点放一个既有 Clip 造成碰撞）重试，确认 ghost 显示 `target_locked`/`target_collision` 且松手零副作用。
5. 用 audio-only Asset 拖到空白新建区，确认只新建一条 Audio 轨、Video 轨不受影响。
6. 在已有副轨内没有 Clip 的 gap（轨道之间的装饰缝隙）悬停，确认不出现新建轨 ghost；把指针停在时间尺、轨头/gutter 与工具栏，确认均不接受落点。
7. 在 `--debug` 下重复一次第 1 步并同时滚动/缩放画布，确认新轨时间仍精确对应鼠标横向位置、成功滚动只让结果可见且不改变 zoom、不跳回左侧、不移动 playhead。
8. 对上述各次悬停按 Esc 取消；另做一次在空白新建区松手后 Undo（应一次同时撤销新轨与新 Clip、保留先前轨道）、Redo、Save/Reopen。
9. 在 100% / 150% / 200% DPI 下重复第 1 步，检查命中区域与 ghost 位置、DPI 是否正确，窗口/焦点可操作；观察控制台是否出现 traceback 或 Qt 警告。

预期：
- 进入轨道集合之外的空白编辑画布时显示 Clip 形 ghost，并明确提示“新建视频轨道”或“新建音频轨道”；ghost 标实际插入槽位，不承诺指针 y 会持久化；移回已有轨恢复贴轨预览，移出画布恢复素材浮动卡片，一次拖动只有一个落点计划。
- 新副轨使用鼠标横向对应的精确帧时间，不套用主轨 EOS、最近主轨插入边界或从零规则，不移动既有内容；主轨身份、内容与顺序追加上下文均不变。
- Video-only/No Audio 只建 Video 轨；Audio-only 只建 Audio 轨；linked A/V 无显式声明 Audio 目标时新建 companion，有显式目标时严格复用并校验（locked/碰撞整体拒绝且不改投主轨）。
- 已有轨内的 gap、时间尺、轨头/gutter、工具栏、滚动条与窗口外均不建轨。
- `hover` 不创建真实 Track/Clip、不增 history；Esc、窗口外松手、切/关标签与迟到结果零副作用；pending 期间工程变化（如新增轨）会拒绝旧计划。
- 松手一次原子提交，恰一个 history entry；Undo 一次撤走本次新内容与新轨并保留先前轨道，Redo 与 Save/Reopen 恢复 exact identity/轨道顺序/link/主轨身份。
- 成功只做足够让结果可见的滚动，保持 zoom 与 playhead、不跳回左侧。
- `movix --debug` 控制台的 `media-drop` 阶段行（含 `new_tracks` placement）与结构化原因一致，全程不出现 traceback。
- release 必须落在与 placement ghost 完全相同的精确帧时间；release 事件经跨 Widgets/Qt Quick 原生窗口 handoff 得到的不同坐标不得把新副轨 Clip 移到 ghost 未展示的 0 秒或任何其它时间。（跨原生窗口 handoff 只是待证触发假设，不是已证平台根因。）
- release 落点仍必须自己赢：若松手落在已有真实轨上，必须落在该轨而不是误建副轨；若落在不兼容轨/禁止区域/画布外，必须零副作用拒绝或取消，不得因先前显示过新建轨 ghost 就创建副轨。

结果：☑ 失败（待复验）  □ 通过  □ 未执行
证据/备注：用户正式 Windows 实测：Video-only 拖到非空 Timeline 新建副轨区域时，Clip ghost 左缘显示 2 秒，松手后实际 Clip 起点为 0 秒，违反 `TE-REQ-117`/`TE-SC-043`。此前“精确 2 秒”的人工/自动 PASS 仅覆盖 ghost 与 release 使用同一 release 坐标的实现路径，已撤回；待修复后用正式 `movix --debug` 在同一物理 Windows console 复验下方聚焦步骤。

复验聚焦步骤：
1. 非空 Timeline（已有主轨与 Clip）中，用 Video-only 素材拖到轨道外空白区域约 2 秒处，确认 ghost 左缘为 2 秒。
2. 保持不松手略作停顿或让指针发生平台级坐标变化后松手；确认实际 Clip 起点仍为 2 秒、主轨身份与内容不变、恰一个 history entry。
3. 对 linked A/V 重复步骤 1–2，确认 Video 与 Audio 成员同起 2 秒并保持 link。
4. 滚动/缩放后重复步骤 1–2，确认 release 不改变 ghost 已展示的帧时间。
5. 保持不松手将指针移到已有真实轨（如 V2/A1）后直接松手：确认落在该轨（兼容）或结构化拒绝（不兼容），绝不新建副轨。
6. 保持不松手将指针移到时间尺/画布外后直接松手：确认零副作用取消，不新建副轨。
7. 检查 `--debug` 日志：`placement` 与 `release` 两行的 `new_tracks` `at` 必须一致。

## 累计记录
| 日期 | 执行者 | 用例 | 结果 | 备注 |
| --- | --- | --- | --- | --- |
| 2026-09-16 | 用户 | M10 非空 Timeline 新建副轨：Video-only 2 秒 ghost → release | FAIL | 正式 Windows 实测，松手后实际 Clip 起点 0 秒；此前该精确时间场景 PASS 已撤回，待修复后复验 |
