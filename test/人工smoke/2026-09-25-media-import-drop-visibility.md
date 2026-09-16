# 2026-09-25 连续 Import 可见性、空 Timeline 自由预览与拖放落卡人工验收清单

状态：延期（DEFERRED，等待本地物理 Windows console）

本清单只使用正式 Windows 物理控制台与 `movix` 入口。SSH 远程终端、offscreen QTest、
离屏截图、合成 Win32 消息和测试窗口只能作为自动回归证据，不能替代正式桌面验收。每次执行
后填写日期、机器、DPI、媒体与异常记录。

本批自动证据与规则来源：

- Media Requirements §10.1/§10.2 与
  [Desktop UI Foundation §20.19](../architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md)
- [Timeline Requirements](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) `TE-REQ-052A`、`TE-SC-031`
- [Workspace Lifecycle §28.10](../app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)
- [Local Diagnostics Runtime §41/§43](../app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)

## 开始前

1. 在本地 Windows console 登录桌面，连接并使用真实鼠标、键盘与滚轮/触控板。
2. 确认版本与工作区状态，并记录执行者：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备两个可分辨的视频素材（建议横屏一个、竖屏/带旋转一个），或使用用户真实文件：
   `C:\Users\xin\Videos\474992de886e1fa58fc15a3e3449f373.mp4`（A）与
   `C:\Users\xin\Videos\81dd3f55cf0f1aa0c3e189f79518d288.mp4`（B）。
   不得修改原媒体；需要隔离时复制到临时目录后再导入。
4. 记录机器：__________ 版本：__________ DPI：__________ 执行/复核者：__________
5. 启动正式入口并保留 Debug 日志：

   ```powershell
   movix
   movix --debug 2>&1 | Tee-Object -FilePath .\movix-debug.log
   ```

## 验收用例

### M01 连续 Import 后每张素材卡可见

步骤：

1. 启动 `movix`，New 一个空工程。
2. 正式 Import A，等待卡片与缩略图出现。
3. 保持 Media Panel 原样，正式 Import B（同一次会话、同一窗口、不切标签）。
4. 观察 Media Panel；必要时滚动到底部。

预期：

- A、B 各自出现一张卡片，名称/缩略图或诚实占位可区分，顺序与 Project `assets` 顺序一致。
- B 卡片不需要切标签、resize 或再次 Import 才出现；不发生 A/B 合并成一张或重复卡。
- 面板较窄、单列、需要滚动时，滚动条范围覆盖 A 与 B，滚到底部能看到 B，不出现卡片重叠、
  视口外无法到达或被裁剪成一像素。
- 控制台无 traceback。

### M02 第三次与重复 Import

步骤：

1. 在同一工程再 Import C，再重复 Import A（同一路径）。
2. 观察卡片数量、选择状态与 Source Monitor 状态。

预期：

- 第三次导入的新卡片同样立即可见；重复导入同路径按既有 duplicate 规则复用或不产生重复卡，
  不出现“幽灵素材”。
- 滚动位置与已有选择不被错误重置到无效 Asset。

### M03 空 Timeline 自由跟随预览

步骤：

1. New 一个空工程（Timeline 无任何 Track），Import A。
2. 从 Media Panel 按住 A 卡片拖动，越过后跟随指针卡片阈值。
3. 指针进入 Timeline 编辑画布（时间尺下方、轨头右侧），分别把指针停在
   画布上部、中部、接近底部与接近时间尺处，并左右移动。
4. 按下 `Esc` 取消，再重新拖动。

预期：

- 进入画布后跟随卡片隐藏，改由单个 Clip 形 placement ghost 呈现，且明确显示将新建的默认轨
  （视频轨 + 音频轨时同时标注），让用户理解“将在新建默认轨道放置”。
- ghost 纵向随鼠标在画布内自由移动，不固定在画布顶部；接近画布底部时被夹取在画布内，
  不越出 Timeline，也不覆盖时间尺；左右移动仍精确反映时间。
- 时间尺、轨头/gutter、工具栏与其他面板内不出现合法 ghost；`Esc` 后 ghost 与跟随卡片立即消失，
  无残影，Project/history/dirty 不变。
- 拖动期间 `Ctrl+Z` 不产生中间 history entry。

### M04 空 Timeline 松手落卡可见

步骤：

1. 仍在空 Timeline，拖动 A 到画布内非零时间（例如时间尺 `00:00:03:00` 附近）后松手。
2. 等待提交完成，观察 Timeline 与 Program Monitor。

预期：

- 松手后实际参与分量所需轨道被创建（linked A/V 为 V1 + A1，video-only 只建 V1，
  audio-only 只建 A1），视频轨成为主轨（轨头 `MAIN` 标识）。
- 正式 Clip 卡片在真实 release 时间可见；ghost 消失，不残留、不遮挡正式卡片。
- 一次成功只产生一个 history entry；`Ctrl+Z` 同时撤销自动建轨与落卡，`Ctrl+Y` 正确恢复。
- Program playhead 保持原位，zoom 不变，仅在需要时做最小横向滚动。

### M05 已有轨道多轨目标切换与既有规则回归

步骤：

1. 在已有 V1/A1 的工程中，拖 B（或 A）悬停 V1 与 A1，再在“视频轨 + 视频轨”或
   “音频轨 + 音频轨”工程中悬停不同轨。
2. 分别测试主轨磁性开/关、锁定轨、collision 落点、linked companion 目标。

预期：

- ghost 随悬停的真实兼容轨上下移动，落点与松手结果逐值一致，不强制回第一轨。
- 主轨磁性开启时按既有边界插入并右移参与轨；关闭时精确时间放置、不位移。
- locked/collision/缺伴随/不兼容轨显示既有 blocker，松手零副作用，不改投其他轨。

### M06 取消、切标签与 stale

步骤：

1. 拖动中途按 `Esc`；再次拖动中途拖出 Timeline；再在 pending admission 期间切换标签、
   关闭标签或切回。
2. 观察 ghost、跟随卡片、Timeline 与 Project。

预期：

- 所有取消路径立即清除 ghost 与跟随卡片，无浮层拦截输入，无重复提交。
- pending 期间 revision 变化拒绝旧计划，Project/history/dirty/selection/playhead/viewport 不变。
- 迟到 delivery 不污染 observation/pending/selection。

### M07 DPI 与窗口矩阵

步骤：

在 100%、150%、200% 显示缩放，以及窄面板（单列）与宽面板（多列）下重复 M01–M05 的核心步骤。

预期：

- 卡片列数/高度、ghost 位置与夹取、滚动范围在三种 DPI 下都正确，不出现错位、裁剪、
  浮层偏移或鼠标与 ghost 垂直不一致。
- 时间尺、轨头与工具栏始终不是合法落区。

### M08 Undo/Redo 与 Save/Reopen

步骤：

1. 完成一次 Import + 空 Timeline 落卡 + 已有轨落卡。
2. `Ctrl+Z`/`Ctrl+Y`；Save 后关闭标签并重新打开工程。

预期：

- Undo/Redo 逐值恢复轨道、Clip、AVClipLink 与主轨身份。
- Reopen 后轨道、Clip、link 与主轨保持；Media Panel 卡片重新出现且可见/可滚动到。

### M09 日志与 traceback 检查

步骤：

1. 全程保留 `movix-debug.log`。
2. 逐一检查媒体导入、拖放与提交日志行。

预期：

- Import 段每次成功 review 与真实提交分别记录 `media_import_review_confirmed`（review 阶段）
  与 `media_import_committed`（Workspace 事务已提交）；被丢弃的 review 记为
  `media_import_discarded`，不出现“未提交却声称 committed”。
- 拖放段按既有 `media_drop_lifecycle` 记录 press → threshold → placement → release →
  admission → dispatch，且 committed 与实际 Timeline 可见结果一致。
- 控制台无 traceback；File/View/Copy 不泄露本机完整路径。

## 执行记录

| 用例 | 结果 | 日期 | 机器/DPI | 备注 |
| --- | --- | --- | --- | --- |
| M01 |  |  |  |  |
| M02 |  |  |  |  |
| M03 |  |  |  |  |
| M04 |  |  |  |  |
| M05 |  |  |  |  |
| M06 |  |  |  |  |
| M07 |  |  |  |  |
| M08 |  |  |  |  |
| M09 |  |  |  |  |
