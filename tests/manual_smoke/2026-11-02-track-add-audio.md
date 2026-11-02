# Track Add（含 Audio 轨）与最近 UI 改动的验收记录（2026-11-02）

本轮交付包含两件事：为最近 UI/Timeline 改动做集成验证，并补齐 Video/Audio Track Add
的正式用户入口。本文记录自动证据范围、正式入口人工验收清单，以及当前环境仍延期的
证据边界。产品行为由 [Timeline Requirements](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)
`TE-REQ-016` 与 [Workspace Lifecycle §30](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)
的 `EDIT_ADD_TRACK` 行拥有，本文不新增契约。

## 1. 本轮实现的用户路径

- Product > Edit 新增 `Add Video Track` / `Add Audio Track` 两个条目，与 Timeline
  轨头菜单的同类条目共用唯一 `EDIT_ADD_TRACK` 命令身份。
- 轨头菜单只有在存在轨道时才可达，因此**没有任何轨道的空 Timeline** 现在有正式入口
  创建第一条轨道；这一点是本次新增的产品可达路径。
- 两个条目都创建 `MEDIA` 轨道（ADR-0008：一条 Media Track 承载完整复合 Clip 的
  Video/Audio Element）。音频条目表达“用于放置 Audio Element 的轨道”的用户意图，
  不建立第二 Track kind、第二命名规则或主音频轨身份（`TE-REQ-110` 不变）。
- 新轨道立即进入既有 Rename / Reorder / Lock / Remove、Audio Element 放置
  （`EDIT_PLACE`）、Program/Preview/Export、Undo/Redo、dirty、Save/Reopen 路径。

## 2. 已通过的自动证据

| 范围 | 证据 |
| --- | --- |
| 空 Timeline 经 Product > Edit `Add Audio Track` 建第一条轨道；默认名 `M1`、`MEDIA` kind、一次 history、dirty | `tests/ui/test_track_add_remove_semantic_ui.py::test_semantic_product_menu_audio_track_add_places_audio_end_to_end` |
| Undo/Redo 各一次撤销/恢复该轨道；轨头菜单改名生效 | 同上 |
| 锁定轨的 Media Panel 拖动放置显示 `target_locked` 幽灵并以零 history/revision 副作用拒绝 | 同上 |
| audio-only Clip 落在该轨（只含 Audio Element）；Program 求值与共享 Export plan 携带同一 audio contribution | 同上 |
| Save 写出 `tracks[].kind = media` 与 Clip；Reopen 恢复轨道、名称与 Clip，history 为空且 clean | 同上 |
| 两个新条目复用 `EDIT_ADD_TRACK`、位于 Product > Edit，并在 zh_CN 下显示“添加视频轨道 / 添加音频轨道” | `tests/ui/test_qt_translation.py::test_zh_cn_track_add_entries_use_runtime_catalogue`、`tests/ui/test_qt_window_chrome.py` |
| 既有 Track Add/Remove 语义（默认命名、stale、锁轨、非空轨删除拒绝、多标签隔离、Save/Reopen） | `tests/app/test_track_add_remove.py`、`tests/app/test_workspace_commands.py` |
| 最近 UI 改动集成回归：新片段默认完整显示、显式完整显示/铺满画布 | `tests/app/test_frame_size_fit.py`、`tests/app/test_placement_frame_size.py`、`tests/app/test_placement_frame_boundary.py`、`tests/core/test_display_geometry.py`、`tests/ui/test_qt_frame_size_fit_semantic.py`、`tests/ui/test_qt_frame_size_pixels.py` |
| 转场普通/选中/主体拖动/边缘拖动与拒绝反馈 | `tests/ui/test_transition_block_manipulation_semantic.py`、`test_transition_seam_semantic.py`、`test_transition_conflict_semantic.py`、`test_transition_stale_semantic.py`、`test_transition_edit_semantic.py` |
| Timeline 播放头、Preview 播放与视野跟随 | `tests/ui/test_qt_timeline_playhead_transport_semantic.py` |
| Preview/Export 无回归 | `tests/core`、`tests/editing`、`tests/program`、`tests/media`、`tests/export` 全量 |

## 3. 正式入口人工验收清单（本地 Windows 物理 console）

前置：本地已登录、未锁屏的 Windows 桌面；`python -m pip install -e ".[dev,desktop-preview]"`。

| # | 命令 / fixture | 交互步骤 | 预期可见结果 |
| --- | --- | --- | --- |
| 1 | `movix` → 新建工程（1920×1080，25 fps） | Product Menu（☰ 或 `Alt+M`）→ Edit → `Add Audio Track` | 空 Timeline 出现第一条轨道；未崩溃；状态栏无 traceback |
| 2 | 同上 | 轨头菜单 → `Rename Track…` 改名；再切换 Lock | 名称立即更新；锁图标进入锁定态 |
| 3 | 同上，Media 导入音频素材 | 把音频卡片拖到刚建轨道上松手 | 出现 audio-only 卡片；松开一次即提交；Undo 一次移除该卡片 |
| 4 | 同上 | `Ctrl+S` 后关闭标签再打开该 `.movix` | 轨道名称与音频 Clip 保留；标签为 clean |
| 5 | 同上 | 锁定该轨后再拖入音频 | 落点框显示拒绝（锁定原因），松手后工程/history 不变 |
| 6 | `movix tests/fixtures/media/linked_av_project.movix.json` | 拖入新视频片段，再点 Inspector 的 `完整显示` / `铺满画布` | 新片段默认完整显示且居中；两种显式操作各自一次 Undo 可回退 |
| 7 | 同上 | 相邻两个 Clip 之间添加转场，选中、拖动主体、拖动边缘 | 转场块为浅色 seam + 斜纹 + 中心图标；选中描边；主体拖动只改 offset；边缘拖动改时长；非法落点显示具体原因 |
| 8 | 同上 | 播放并让播放头越过可见画布 `75%`；手动 zoom 后再 seek | 视野平滑 pan 回约 `35%`；手动 zoom 解除跟随，seek 重新 arm |

第 1–5 项是本轮新增能力的正式入口验收；第 6–8 项是最近 UI 改动的物理窗口复核。

## 4. 当前环境边界（DEFERRED）

本轮在 SSH 会话中完成，未打开正式 `movix` 可见窗口。因此以下证据仍为 `DEFERRED`，
且不以 offscreen/QTest 结果替代：

- 物理窗口的真实鼠标/悬停、焦点、Alt+Tab 与窗口生命周期；
- native 菜单/对话框的真实弹出与 DPI 缩放；
- RHI/backend/device 与严格 present；
- 物理声音输出（音频轨的听感）；
- 性能采样与量化阈值。

自动证据覆盖范围见 §2；上述物理证据需在本地 Windows 物理 console 按 §3 清单补验。
