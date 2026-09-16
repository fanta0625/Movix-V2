# 2026-09-14 Media Panel → Timeline 拖放落卡真实鼠标修复人工验收

状态：自动复现、根因、拖放修复与非法落点结构化反馈收口均已完成并自动验证；物理鼠标可见窗口验收按 [AGENTS.md](../../AGENTS.md) SSH 规则标记 `DEFERRED`，待用户在自己桌面执行。

本清单验证 [Timeline Requirements `TE-REQ-021A`、`TE-REQ-046`–`TE-REQ-052A`、`TE-SC-031`](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) 与 [Media Requirements §12 `MA-SC-026`/`MA-SC-026A`](../../docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) 的 direct-manipulation Add 用户结果：在正式 `movix` 窗口中，用真实鼠标从 Media Panel 按住素材，跨越 Widgets/Qt Quick 边界拖到可见 Timeline 轨道与时间，松手后异步取得 fresh 媒体证据、经唯一 Router/ProjectSession 一次原子提交，并支持 Undo/Redo 与 Save/Reopen。

## 执行环境

- 仓库：`E:\projects\Movix-V2`，branch `main`。
- 用户已明确当前为 SSH 环境（`SSH_CONNECTION` 存在）。`SendInput` 返回 0（`GetLastError=5`），无可见桌面/物理鼠标注入通道。按 [AGENTS.md](../../AGENTS.md)“SSH 环境下的 UI 验证延期”，物理鼠标可见窗口验收标记 `DEFERRED`；代理不尝试模拟物理桌面验收，也不以 offscreen 结果冒充正式窗口证据。
- 代理在本机真实 `windows` QPA 上用真实 Win32 `WM_*` 鼠标消息在正式 `WorkspaceWindow` 上复现并修复了缺陷（见“自动复现证据”）。

## 根因

`Worker`：Media Panel 的 Asset 列表在按下左键后只在自己收到 move/release 时更新 Timeline placement。真实窗口里，持键指针越过 Media Panel 进入 Timeline 的 `QQuickView + createWindowContainer()` 原生子窗口后，后续 move/release 由该嵌入式原生窗口接收；Timeline 适配器虽然已经 event-filter 了该窗口，却只在没有 Media drag context 时处理指针，于是：

- Timeline 不更新 ghost（`placementVisual` 为空）；
- 松手后不产生 `media_drop_requested`，不进入既有异步 fresh admission；
- 既有 offscreen 语义测试把 move/release 直接 `sendEvent` 到 Media list viewport，绕过了这条边界，因此误报通过。

## 修复

`src/movix/ui/qt/_timeline_quick_adapter.py`（唯一 Timeline placement 视图 owner，仍是既有 pointer bridge）：

- 新增 `update_media_drag_window()` / `release_media_drag_window()`：当 Media drag 已 armed 时，用本叶从嵌入式原生窗口收到的真实 pointer 事件解析同一 immutable placement；move 更新 ghost，release 经既有 `media_drop_requested` 交回 app/Timeline placement owner。
- 既有 `_resolve_media_drop_placement()` 重构为“global → quick-window → `_resolve_media_drop_placement_at_window()`”，两条来源解析结果一致。
- 新增 `_commit_media_drag()`：一次 release 只提交一次；context 取消后重复 release/迟到事件零副作用。
- `eventFilter` 在 Media drag 期间优先消费 move/release（并屏蔽同期的 Timeline 指针手势启动）；`Leave` 清除 ghost 但保持 armed；`WindowDeactivate` 取消 capture/overlay/pending；`Escape` 取消。
- 新增 `media_drag_finished` 私有信号。

`src/movix/ui/qt/product_shell.py`：连接 `media_drag_finished` 以在任意来源结束拖动后恢复窗口级 Escape 快捷键；连接 `media_drop_rejected` 把非法落点交给既有 `TargetPatchBlocker` 反馈面。

未新增第二个 drag owner、Router、媒体观察 owner、兼容字段或测试后门；Project JSON schema 不变；仅在既有 `TargetPatchBlockerCode` 增加 `target_collision` 一个 public enum 成员并同步 Qt i18n catalogue。

## 自动复现证据（真实 Win32 消息，`QT_QPA_PLATFORM=windows`）

在正式 `WorkspaceWindow`（1920×1080，`windows` QPA）中，用 `PostMessageW` 发送真实鼠标消息：

1. 顶栏 HWND `WM_LBUTTONDOWN` + 越过 drag threshold 的 `WM_MOUSEMOVE` → Media list armed。
2. 指针越界后把 `WM_MOUSEMOVE` / `WM_LBUTTONUP` 发给嵌入式 `QQuickView` 子窗口 HWND。
   - 修复前：`media_drag_active=True` 但 `placementVisual={}`，`v1 items=0`，`history=0`。
   - 修复后：`placementVisual` 有效（目标轨与时间正确），松手后 `v1 items=1`、`history=1`。
3. 对照：把 move/release 发给顶层 HWND（隐式 grab 路径）修复前后均正常，证明修复不破坏正常路径且不产生双提交。

对应永久自动回归：`tests/ui/test_qt_media_panel_drop_semantic.py::test_drop_through_embedded_quick_window_boundary`（移除适配器修复该用例会失败），以及 `test_cross_native_window_drag_leave_and_escape_are_zero_side_effect`、`test_cross_native_window_release_outside_timeline_places_nothing`。

## 非法落点结构化反馈（本轮收口）

核对 [Workspace Lifecycle §28.10](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) “失败与取消……并提供既有结构化 blocker 与恢复动作”与 `TE-REQ-051`/`TE-SC-022`：修复前 collision/locked/不兼容落点在 release 后只有红色 hover ghost，不给具体原因与恢复动作，**违反契约**。本轮在既有反馈 owner 内修复：

- `movix.app.target_patch.TargetPatchBlockerCode` 新增 `target_collision`（含稳定 `message`/`recovery`）。
- Timeline adapter 的 hover legality 直接返回既有 `TargetPatchBlockerCode`；release 非法落点经新私有 `media_drop_rejected` 交由同一 `TargetPatchBlocker` owner，由 Source Monitor patch hint + status bar 显示 message + recovery，与 app 解析出的 blocker 完全同路。
- 新增针对性语义测试：`test_rejected_drop_reports_structured_blocker_and_recovery`（collision 走嵌入式原生窗口 release、locked 走 Media list release）、`test_drop_on_incompatible_lane_reports_blocker`；移除该 fix 两者均失败。

## 用户物理鼠标验收步骤（DEFERRED）

以下步骤待用户在本地 Windows 物理 console 以正式 `movix` 入口执行；SSH 下不执行。

1. 在本地 Windows 桌面打开 console，仓库根目录运行：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   movix --debug 2>&1 | Tee-Object -FilePath .\movix-debug.log
   ```

2. 新建或打开工程；通过正式 `Import Media...` 导入本地 MP4（记录实际文件路径：__________________________________）。
3. 准备兼容 Video Track（不足时用正式轨头 Add Video Track）。
4. 在 Media Panel 左键按住素材行，持续拖到 Timeline 的 V1 轨道约 2.0 秒处，保持不松手。
5. 观察拖动期间 ghost 显示目标轨、规范化时间与合法色调；不出现真实 Clip、Undo 计数不增加。
6. 松手，检查生成 1 张 composite linked A/V 卡片，起始时间为 2.0 秒，V1/A1 各 1 Clip 且时间一致并存在 link；ghost 的轨与时间与落卡一致。
7. 播放检查画面与原声正确。
8. 重复拖到已占用区域：ghost 变红，松手零副作用（无新 Clip、history 不增加）。
9. 用轨头锁定 V1 后再拖：拒绝且零副作用。
10. 再次拖动，拖出 Timeline 或按 Esc：ghost 消失、无落卡、无 pending。
11. Undo/Redo 成对恢复，各 1 个 history entry。
12. Save（Ctrl+S）、关闭标签、重新 `movix PATH_TO_PROJECT` 打开：位置、V1/A1 成员与 link 完整保留。
13. 检查 `movix-debug.log` 无 traceback 或未处理异常。
14. 在 100% 与 150% DPI、横向滚动与 Zoom 后重复第 4–6 步，确认落点无漂移。

## 代理已执行并记录的自动证据

| 检查 | 结果 |
| --- | --- |
| `tests/ui/test_qt_media_panel_drop_semantic.py`（offscreen，含 3 项跨原生窗口用例 + 2 项非法落点反馈用例） | 19 passed |
| 同上，`QT_QPA_PLATFORM=windows` | 19 passed |
| 同上，`QT_SCALE_FACTOR=1.5` | 19 passed |
| 非法落点反馈相关（`tests/app/test_media_drop_plan.py`、`test_target_patch.py`、`test_source_monitor_panel.py`、`test_qt_translation.py`、`test_qt_source_patch_track_target_semantic.py`） | 全部通过 |
| 相关 UI 回归（media panel、timeline adapter、snap/trim/split/blade/ripple/slip/unlink/mute、cross-track move、marker、source append/insert/overwrite、patch/track target、render projection、view model、media import review） | 全部通过 |
| `tests/app` / `tests/editing` / `tests/core` | 1034 / 212 / 667 passed |
| `python -m compileall -q src tests`、`git diff --check` | 通过 |

已知与本修复无关的既有失败/环境崩溃（在干净 `HEAD` 提取副本上同样出现）：`tests/ui/test_program_monitor_refresh.py` 与 `tests/ui/test_qt_semantic_ui.py` 原生崩溃；`tests/ui/test_qt_workspace_commands.py::test_product_preview_slider_seek_uses_latest_release_and_exact_current_tab` 断言失败。均属 preview/theme 范围，不由本任务引入。

## 累计记录

| 日期 | 执行者 | 用例 | 结果 | 备注 |
| --- | --- | --- | --- | --- |
| 2026-09-14 | agent | 真实 Win32 消息复现 + 跨原生窗口拖放修复 + offscreen/windows/150% DPI 自动回归 | 自动 PASS | 已验证范围见下 |
| 2026-09-14 | agent | 非法落点 release 结构化 blocker + recovery 反馈（collision/locked/incompatible） | 自动 PASS | 既有反馈 owner 内收口 |
|  | 用户 | 物理鼠标 1–14（见上节） | □ 通过 □ 失败 ☑ DEFERRED | SSH 环境，按 AGENTS.md 延期 |

## 已验证 / 待物理验收范围

已验证（自动，offscreen + 真实 `windows` QPA + 真实 Win32 鼠标消息）：跨 Widgets/Qt Quick 边界拖放落卡、非零时间、缩放/滚动、Video-only/Audio-only/linked A/V、多流与显式 range、collision/locked/缺伴随目标/不兼容、ghost 与落点一致、一次 history、Undo/Redo/Save/Reopen、异步 pending/取消/迟到隔离、跨标签拒绝，以及非法落点结构化原因与恢复提示。

待物理验收（`DEFERRED`）：正式 `movix --debug` 可见窗口中的真实鼠标手感、ghost 视觉、DPI/缩放真实观感、Program 画面与原声、真实 Import 后用户自备媒体完整路径、窗口焦点/菜单/native dialog 行为。

## 2026-09-14 增补：有界拖放诊断（真实失败仍未复现，根因未确定）

状态：诊断已通过既有 Diagnostics owner 接入并自动验证；**真实鼠标失败在本机仍未复现，因此不宣布已修复**。物理鼠标可见窗口复验继续 `DEFERRED`，但代理已具备本机真实交互桌面（见下）。

诊断契约：[Local Diagnostics Runtime §43](../../docs/app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md)。`movix --debug` 会在既有 runtime/observer/redactor/writer 下，把一次 Media Panel → Timeline 拖放写成固定的少量阶段行（不逐帧记录 move）：

```text
press → threshold(armed/rejected) → 首次 valid/blocked placement
      → release(released/blocked/outside)
      → admission(pending → accepted/failed)
      → dispatch(committed/failed)，或任一阶段的一次 cancel(reason)
```

每行含统一 `gesture=drop-NNNNNN` correlation、`asset`、`track`、精确 `at=<value>/<timescale>`、`window=<W>x<H>`、`scale=<dpr×100>`，以及结构化 `reason`（collision/locked/不兼容/缺伴随目标/stale/取消原因）。无 ghost、红 ghost、松手无落卡可分别从 `reason` 与阶段行区分。

## 本轮真实输入证据边界（必须分开记录）

### A. 正式 `movix` 进程证据（真实 OS 鼠标输入）

代理在本机真实交互桌面（Windows Console 会话；`SendInput` 可用；物理分辨率 3840×2160、系统缩放 200%、单显示器）用真实 `WM_LBUTTONDOWN/MOUSEMOVE/LBUTTONUP` 驱动正式 `movix --debug <project>`：

| 场景 | 结果 |
| --- | --- |
| 从缩略图按住拖到 V1 合法时间并松手 | ghost 出现、落卡成功、标题 dirty |
| 从 200%/真实 DPI 下的正式窗口拖动 | `--debug` 日志输出完整 7 行阶段序列（press/threshold/placement/release/admission pending/accepted/committed） |

注：本轮真实鼠标输入**未能复现**用户报告的失败；正式 GUI 手感/DPI/焦点验收仍须用户在其物理 console 完成。

### B. 测试组合与临时探针证据（不得冒充正式 GUI）

精确产品组合 harness（`_FatalDiagnosticsApplication` + translation + theme + diagnostics + layout preferences）与临时探针（`tests/.tmp/media-drag-real-mouse/`）在本机真实桌面用真实 `SendInput` 覆盖：

- 起拖区域：缩略图 / 名称 / meta / 状态 / 状态图标 / 卡片空白 / 间隙 / 底部 padding —— 全部 armed + ghost(valid) + 落卡 + 1 history。
- 按住 2s、先单击选中、先双击激活 Source Monitor、窗口未激活、最大化、长距离跨过 Program Monitor、真实 `movix.exe` —— 全部通过。
- 真实路由实测：整段拖动 26 次 move + release 全部由卡片（顶层窗口）收到（`global_move=26, window_move=0`），`GetCapture()==0`；QQuickView 仅在合成 `PostMessageW` 探针下接收，真实输入不经过该路径。

## 用户复验步骤（正式入口，一次即定位）

1. 本地 Windows 物理 console，仓库根目录：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   movix --debug 2>&1 | Tee-Object -FilePath .\movix-debug.log
   ```

2. 新建或打开工程，用正式 `Import Media...` 导入一个真实视频；确认 Timeline 有 V1/A1 轨道。
3. 从素材网格卡片按住左键，拖到 V1 约 2.0 秒处，观察 ghost，然后松手。**只操作这一次即可**。
4. 结束 movix（正常关闭），把 `movix-debug.log` 交给代理，并在日志中查找以 `media-drop ` 开头的行。判定：

   - 只有 `media_drop_pressed`，没有 `media_drop_threshold_crossed`：未达到/未识别拖动阈值（或 press 被其它控件吞掉）。
   - 有 `media_drop_arm_rejected reason=...`：没有 armed（`no_render_envelope`/`tab_mismatch`/`identity_unavailable`）。
   - 有 `media_drop_placement_blocked reason=...`：红 ghost，非法目标（`target_collision`/`target_locked`/`drop_target_incompatible`/…）。
   - 有 `media_drop_released` 但没有 `media_drop_admission_pending`：release 后未进入 admission（dispatch 丢失）。
   - 有 `media_drop_admission_failed reason=...`：fresh admission 失败（缺伴随目标/不兼容/stale 等）。
   - 有 `media_drop_admission_pending` 但没有后续行：异步 pending 未返回（晚期结果会记 `media_drop_admission_late`，Debug-only）。
   - 有 `media_drop_dispatch_failed`：Router/ProjectSession 最终拒绝。
   - 有 `media_drop_cancelled reason=...`：被取消（`escape`/`window_deactivate`/`tab_switch`/`tab_close`/`asset_removed`/`superseded`/`renderer_revoked`/`release_outside`）。
   - 完全没有 `media-drop` 行：按 A/B 节重新确认正式入口与源码版本。

5. 记录：分辨率、Windows 缩放、窗口状态（普通/最大化）、落点轨道与时间、实际结果、日志片段。

## 临时探针保留路径与清理条件

| 路径 | 内容 | 清理条件 |
| --- | --- | --- |
| `tests/.tmp/media-drag-real-mouse/trace_drag.py`、`region_drag.py`、`product_harness.py`、`drive_movix.py`、`probe_input.py` | 真实输入复现/分区域/精确产品组合探针 | 真实失败定位并完成修复，或用户确认无需再复现 |
| `tests/.tmp/media-drag-real-mouse/*.png`、`*.log`、`work/`、`baseline/`、`os-temp/`、`pycache*/`、`pytest*/` | 截图、日志、临时工程、基线副本与临时/字节码目录 | 同上；`baseline/` 与 `work/` 可随时删除 |

以上均为 `tests/.tmp/` 下任务临时数据，不是 fixture、Contract 或可提交内容。

## 2026-09-24 增补：空 Timeline 拖入自动建轨（`TE-REQ-052A` 空 Timeline 例外）

状态：实现、聚焦自动回归与真实 `windows` QPA 自动回归已完成；物理 Windows console 可见窗口验收继续 `DEFERRED`，待用户在本机执行下方步骤。

用户目标（本轮明确产品增量）：新建空工程 → 正式 Import 导入素材 → 从 Media Panel 素材网格卡片拖到空 Timeline（`timeline.tracks` 为空）→ 显示放置预览 → 松手后自动创建所需轨道并落卡。此前 direct-manipulation Add 的“不自动建轨”限制与用户目标不符；本轮将其精确改为“空 Timeline 例外”，已有轨道场景保持原边界，不在任意空白处自动补轨。

### 唯一 owner 与实现范围

- `movix.app.target_patch.resolve_media_drop_plan(target_track_id=None)` 唯一识别空 Timeline 并分配新 Track identity/默认名与参与分量，返回携带 `new_tracks` 的 `MediaDropPlan`；显式 patch 仍决定参与分量（不忽略用户关闭的音频），多流/范围不可证明仍整体拒绝。
- `PlaceCommandPayload.new_tracks` 与 `TimelineEditCoordinator.place(new_tracks=...)` 把计划交给 editing；`movix.editing` 允许受限组合 `AddTrackEdit*`（在前）+ 单个 `PlaceClipsEdit`，在同一 `ProjectSession` transaction 中先建空轨、再放 Clip 与 `AVClipLink`，只产生一个 history entry。Undo 按反序先删内容再删新轨，Redo 恢复相同 identity/顺序/范围。
- `movix.ui.qt._timeline_quick_adapter` 在 `timeline.tracks` 为空时把真实编辑画布（时间尺以下）作为接受区域，用既有 time mapping 解析精确帧时间，ghost 标签宣告将创建的轨；时间尺、轨头、工具栏和其他面板不接受落卡；拖动期零 Project/history 写入。
- 有界拖放诊断新增 `reason=new_tracks`（placement/release 阶段）诚实表达“计划阶段尚未创建 Track”；admission 阶段才记录 app 分配的计划 Track ID，不为日志提前写 Project。
- 不新增 Project schema、持久“待建轨”标记、第二 Router、第二坐标 owner、shadow Track 或兼容 fallback。

### 自动证据

| 检查 | 结果 |
| --- | --- |
| `tests/app/test_media_drop_plan.py`（含空 Timeline 解析：A/V/Video-only/Audio-only/显式关闭音频/已有轨道拒绝/范围不可证明/patch participation/单事务 Undo-Redo） | 23 passed |
| `tests/editing/test_place_clips_edit.py`（含 `AddTrackEdit* + PlaceClipsEdit` 单事务、Undo/Redo exact identity、顺序/组合校验） | 10 passed |
| `tests/app` + `tests/editing` + `tests/test_application_entry.py` | 1409 passed, 1 skipped |
| `tests/ui/test_qt_media_panel_drop_semantic.py`（offscreen） | 30 passed |
| 同上（`QT_QPA_PLATFORM=windows`） | 30 passed |
| 公共 API 计数 oracle（`movix.app.__all__` = 196，唯一） | 通过 |
| `tests/ui`（offscreen，排除既有 `test_program_monitor_refresh.py`、`test_qt_semantic_ui.py` 原生崩溃） | 999 passed；11 项既有失败与本增量无关（见下） |

与本增量无关的既有失败（不在本轮 diff 范围，来自工作树中未提交的 Preview/Record/i18n 批次）：`tests/ui/test_qt_translation.py::test_zh_cn_media_asset_removal_strings_use_runtime_catalogue`（`.qm` 缺一条 removal 字符串）、`tests/ui/test_qt_workspace_window.py` 的 Program container/splitter/preview generation 断言、`tests/ui/test_qt_workspace_commands.py::test_product_preview_slider_seek_uses_latest_release_and_exact_current_tab`。

### 用户物理验收步骤（空 Timeline 增量，DEFERRED）

在既有步骤基础上新增/替换第 3–6 步为：

1. 本地 Windows 物理 console，仓库根目录：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   movix --debug 2>&1 | Tee-Object -FilePath .\movix-debug.log
   ```

2. 新建一个没有任何轨道的工程（欢迎页新建，不要添加轨道）；用正式 `Import Media...` 导入一个真实含视频与音频的素材。
3. 从 Media Panel 素材网格卡片按住左键，拖到空 Timeline 画布约 3.0 秒处并保持不松手。
4. 观察 ghost：应显示素材名称 + 将创建的轨道（`V1+A1`）+ 规范化时间，色调合法；不出现真实 Track/Clip，Undo 计数不增加。
5. 松手：应自动创建 `V1` 与 `A1`，在 3.0 秒处放入一张 composite linked A/V 卡片；Undo 一次撤销新轨与新内容，Redo 恢复相同轨道与内容；Save/Reopen 后仍保留。
6. 再拖一次到已占用区域之外：应复用已有 `V1/A1`，不再新建轨道；拖到时间尺上松手：不接受、零副作用。
7. 用纯音频素材（或关闭 video patch）重复第 3–5 步：只创建 `A1`；用纯视频素材重复：只创建 `V1`。
8. 检查 `movix-debug.log`：空 Timeline 合法拖放应出现 `placement ready reason=new_tracks` 与 `release released reason=new_tracks`，随后 `admission pending → accepted → dispatch committed`，不再以 `release_outside` 静默丢弃；无 traceback。

### 历审返修补正（2026-09-24）

复审发现两项阻塞，已在本轮限定范围内修正：

1. **命令入口最终校验**：`TimelineEditCoordinator.place` 接收 `new_tracks` 时重新检查当前完整 `project.timeline.tracks`（含字幕等非音视频轨）为空，否则返回 typed `invalid_request` 拒绝，Project/history/dirty/revision 不变。editing 仍保留通用的 `AddTrackEdit* + PlaceClipsEdit` 原子组合能力；产品限制只在 app 命令路径执行。
2. **ghost 与提交共享 app 有效范围投影**：`movix.app.target_patch._resolve_drop_participants` + `SourceAvailability.effective_range` 是唯一参与分量/范围规则，由 `media_drag_identity(availability=...)` 投影为 `MediaDragIdentity.effective_range`/`drop_blocker`，空画布 ghost 的宽/合法性、承诺分量与最终落卡全部消费它；Qt 不再根据“全部 confirmed streams 的共同时长”自行估算，也不再把未证明范围的空画布直接标为合法。显式 Source In/Out、关闭分量与不可证明范围均有语义测试覆盖 ghost 与落卡结果。
3. **空 Timeline 判定基于完整 tracks**：`MediaDragIdentity.timeline_empty` 由 app 从完整 `project.timeline.tracks` 计算（含字幕等非音视频轨），空画布 ghost 只在该标志为真时接受落点；仅有一条字幕轨的工程不会因过滤后的可见音视频轨集合为空而得到合法 ghost，命令入口也拒绝。新增 coordinator/Router“只有字幕轨 + new_tracks”零副作用测试与 ghost 不误报合法测试。

保持如实限制：空 Timeline 下 Source Monitor patch 开关因无候选 target 轨而禁用，“在空 Timeline 直接操作 patch 开关”尚未完整可达；解析器与 ghost 已正确尊重已有的 patch 状态。

### 累计记录（增补行）

| 日期 | 执行者 | 用例 | 结果 | 备注 |
| --- | --- | --- | --- | --- |
| 2026-09-24 | agent | 空 Timeline 拖入自动建轨：app/editing/Qt 语义回归 + 真实 `windows` QPA | 自动 PASS | 覆盖 A/V/Video-only/Audio-only、时间尺拒绝、二次拖放不误建轨、单事务 Undo/Redo/Save-Reopen、pending 新增轨道拒绝旧计划 |
| 2026-09-24 | agent | 复审阻塞返修：命令入口空 Timeline 最终校验 + app ghost/提交有效范围投影 | 自动 PASS | 新增已有轨道+new_tracks 拒绝、显式 In/Out ghost/落卡一致、不可证明范围非法 ghost；`tests/app+editing+drop+patch+entry` 1459 passed, 1 skipped |
| 2026-09-24 | agent | 限定修正：完整 tracks 判定 + 仅字幕轨边界 | 自动 PASS | 命令入口与 ghost 均按完整 `project.timeline.tracks` 判定空；新增 coordinator/Router 字幕轨+new_tracks 零副作用拒绝与 ghost 不误报合法；`tests/app+editing+drop+patch+entry` 1463 passed, 1 skipped；`QT_QPA_PLATFORM=windows` drop 文件 33 passed |
|  | 用户 | 物理鼠标空 Timeline 增量步骤 1–8（见上） | □ 通过 □ 失败 ☑ DEFERRED | 待本地 Windows 物理 console |
