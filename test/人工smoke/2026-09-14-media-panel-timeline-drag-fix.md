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
