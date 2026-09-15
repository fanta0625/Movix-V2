# 2026-09-15 Workspace Program Preview 与 Settings 面板边界人工验收清单

状态：延期（DEFERRED）

本清单只使用正式 Windows 物理控制台与 `movix` 入口。SSH 远程终端、offscreen QTest、
离屏截图和测试窗口只能作为自动回归证据，不能替代正式桌面验收。每次执行后填写日期、
机器、异常等记录；主要用例必须由人工直接通过正式窗口完成。

本批自动证据见 `docs/architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md` §20.2、
§20.12.2 与 §20.14.2；本清单只登记尚未执行的物理桌面项目。

## 开始前

1. 在本地 Windows console 登录桌面，连接并使用真实鼠标、键盘与滚轮/触控板。
2. 在仓库根目录确认版本和工作区状态：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备工程与素材：
   - 既有工程：`tests/fixtures/media/av_sync_preview_project.movix.json`（含真实媒体）
   - 空工程（New）与无媒体标签用于占位/错误态观察
   - 记录机器路径：__________ 版本：__________ 执行/复核者：__________

4. 启动正式入口：

   ```powershell
   movix
   movix tests/fixtures/media/av_sync_preview_project.movix.json
   movix --debug tests/fixtures/media/av_sync_preview_project.movix.json
   ```

## 验收用例

### M01 Settings 打开时 Program Preview 完整可见

步骤：

1. 用 `movix tests/fixtures/media/av_sync_preview_project.movix.json` 打开含媒体工程。
2. 确认窗口宽度较宽（逻辑像素约 1920 或更大），Program Monitor 与右侧 Settings
   （Secondary Tool Dock）同时可见。
3. 打开 Product 菜单的 Export（`movix-export-open` / 文件中 Export），再点 Dock 标题栏
   的返回控件回到 Program Settings。
4. 观察 Program 画面、下方 transport 与右侧 Settings 边界。

预期：

- Program Monitor 画面完整显示在 Program 列内，右边不会在 Settings 面板起始处被裁掉。
- Program 画面保持素材宽高比（不拉伸、不裁切）并在舞台内居中；黑边只出现在真实
  aspect fit 位置。
- Play/Pause、上一帧/下一帧、playhead 与时间读数完整可见、可点击。
- Export 打开与返回只切换同一 Dock 的内容，不产生第二 Dock、不覆盖 Program 列。
- 控制台无 traceback。

### M02 最大化、还原与窗口缩放

步骤：

1. 点击标题栏最大化按钮（或双击标题栏）把窗口最大化。
2. 观察 Program Monitor 与 Settings 边界。
3. 还原窗口，再反复拖动窗口右边缘改变宽度（跨越约 1600 与 1024 逻辑像素档）。
4. 关闭并重新打开工程，重复一次最大化/还原。

预期：

- 最大化、还原与连续缩放过程中，Program 画面始终按实际可用区域重新 fit，不出现右侧
  被 Settings 遮住或裁切的残留。
- 窄窗口时 Source/Program 使用分段切换条（“源监视器 / 节目监视器”）；宽窗口在
  Program 列能同时容纳 Source 与 Program 最小宽度时恢复并列显示。
- 最大化/还原不改变 Project、history、dirty、播放位置或正在播放意图。
- 控制台无 traceback。

### M03 Splitter、Settings/Export 切换与收起恢复

步骤：

1. 拖动 Program 列左侧的 Media 分隔条，把 Media 面板拖宽，观察 Program 画面。
2. 拖动 Program 列与 Settings 之间的分隔条，把 Settings 调宽、再调窄。
3. 打开 Export 后返回 Program Settings；再打开一次并返回。
4. 用 AI reserved shell 的收起/展开控件切换（若可用）。

预期：

- 任何拖动结果下 Program 画面与 transport 都在 Program 列内，不越过 Settings 边界。
- 当 Program 列不足以同时容纳两个监视器的最小宽度时，使用分段切换条而不是把画面裁切。
- Settings 调宽/调窄只改变 Program 列可用宽度，不改变 Project、dirty 或播放语义。
- 控制台无 traceback。

### M04 关闭重开与布局偏好恢复

步骤：

1. 调整 root/Upper splitter 到明显不同的比例，再最大化/还原一次。
2. 正常关闭 Movix 窗口。
3. 重新执行 `movix tests/fixtures/media/av_sync_preview_project.movix.json`。

预期：

- 重新打开后恢复用户上次的合法比例；若保存值在本尺寸档不合法，则回到本档默认值，
  不出现非法尺寸、零宽或越界。
- 恢复后 Program 画面与 transport 仍完整可见，无 traceback。
- 布局偏好只影响布局；Project、history、dirty 与节目时间保持不变。

### M05 无媒体、已加载视频与错误/占位状态

步骤：

1. 用 `movix` 无参数新建空工程，观察 Program Monitor。
2. 打开含媒体工程并等待首帧。
3. 制造 gap/结束后位置或错误态（例如指向缺失素材的工程）观察占位。

预期：

- 三种状态下占位/画面/错误文案可区分，Program 列与 Settings 边界始终正确。
- 已加载视频的 fit/居中不回归；gap/EOS/错误不残留上一帧覆盖边界。

### M06 物理 DPI 100% / 150% / 200%（本地条件恢复后执行）

步骤：

1. 分别在 100%、150%、200% 显示缩放下重复 M01 与 M02。
2. 若有多显示器，额外在混用 DPI 的情况下把窗口从一屏移到另一屏。

预期：

- 三档缩放下 Program 画面与 Settings 边界一致，无遮挡、无裁切、无重影。
- 混用 DPI 移动窗口后布局重新按 logical pixel 规则投影。

## 证据边界

- SSH 环境下的 PySide6/QTest/offscreen 回归只证明自动行为；最大化/全屏可见窗口、
  原生窗口层叠、物理鼠标/hover/焦点、DPI 与多显示器必须由上述物理桌面步骤确认。
- 不使用临时 harness、合成 Win32 消息或离屏截图替代正式产品证据。
- 发现问题时记录窗口尺寸、DPI、步骤与截图，并回到实现修复，不在清单内手工规避。
