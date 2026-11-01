# 统一转场块：参考样式与直接操作（2026-11-03）

本目录是本轮“参考截图中的叠化块 = 所有转场在 Timeline 上的统一呈现与交互标准”的
真实 Workspace 证据。所有图片都由同一份 `capture.py` 通过正式 `WorkspaceWindow`
（真实主题 + zh_CN catalogue + 真实 Qt Quick Timeline leaf）产生，是真实
`grabWindow()`／`grab()` 像素，没有手工绘制或后处理。

参考：`C:\Users\xin\AppData\Local\Temp\codex-clipboard-g4OpW2.png`（叠化块）与
原始录屏 `屏幕录制 2026-11-01 135759.mp4`。

## 生成条件

| 项目 | 值 |
| --- | --- |
| 窗口 | `WorkspaceWindow.resize(1600, 900)`，`show()` |
| 素材 | `tests/fixtures/media/av_sync_preview.mp4`（真实解码：`filmstrip` 与 `waveform` 采样均为 `ready`） |
| 工程 | 一条 Media 轨；两个首尾相接的 **video+audio 复合 Clip**（各 100 帧 / 4 s，25 fps） |
| 远景系列 | **默认视野**（不做任何 zoom）：水平密度 `159/2000 ≈ 0.0795`，即 1 s 转场绘制 **7.95 逻辑 px** |
| 近景系列 | 通过真实 Zoom In 工具达到 1× 密度：1 s 转场绘制约 **102 逻辑 px** |
| 命中层 | 窄块最小 `_MIN_TIMED_RECT_HIT_WIDTH = 16` 逻辑 px 居中通道，宽块两侧各外扩 `_TIMED_RECT_GRIP_REACH = 2` 逻辑 px 覆盖 4 px 可见抓手；只决定可达性，操作种类（裁剪/移动）始终按实绘矩形解析，绘制宽度不变 |
| 平台 | `QT_QPA_PLATFORM=offscreen`；`QT_QPA_FONTDIR=C:/Windows/Fonts`（该环境自身字体库为空，不设则文字为 tofu） |

复现：

```bash
PYTHONPATH=$PWD:$PWD/src QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=C:/Windows/Fonts \
  python tests/manual_smoke/2026-11-03-transition-block/capture.py \
  --out tests/manual_smoke/2026-11-03-transition-block
```

2026-11-03 命中修正后重新生成：`capture.py` 的主体/边缘按下点改为直接取**实绘矩形与
可见边框**（不再从扩展命中通道推算），7 张图与修正前**逐字节相同**——同一手势现在由
可见边框本身发起，而不是由块外隐藏入口发起。

## 图片清单

| 图片 | 内容 | 应当看到 |
| --- | --- | --- |
| `block-default-density.png` | 默认视野，三种转场各一个（叠化在切点、淡入在 clip-2 起点、淡出在 clip-1 终点） | 三块细长浅色块，细密斜纹 + 白色转场图标；宽度严格等于各自时长（1 s ≈ 8 px），未因“够看”而加宽 |
| `block-selected-default-density.png` | 点击叠化块中心 | 该块出现白色圆角 2 px 描边（选中态），其余两块无描边 |
| `block-1x.png` | 1× 密度，未选中 | 浅色半透明背景，底下画面带与斜纹同时可见；中央白色 `▷\|◁` 转场图标（带深色描边以保证在亮/暗画面上都可读） |
| `block-1x-selected.png` | 1× 密度，选中 | 白色圆角 2 px 描边 + 同一图标 |
| `block-1x-body-drag.png` | 按住块主体拖动（未松手） | 块跟随指针呈现候选范围（实时草稿），时长不变 |
| `block-1x-edge-drag.png` | 按住右边缘拖动（未松手） | 块按边缘方向变长/变短，左端不动，实时草稿 |
| `refused-drop-reason.png` | 锁定轨后拖入转场 | 功能库底部提示行为具体原因「目标轨道已锁定，解锁后才能放置。」而不是静默无反应 |

## 自动化证据（真实控件，默认视野）

`tests/ui/test_transition_block_manipulation_semantic.py`（11 例，全部在 **默认密度**
且使用 video+audio 复合 Clip，经真实功能库拖放与 `QTest` 指针输入）。所有指针目标都取自
**真实 QML 实绘矩形/抓手几何**（`caption_cue_rendered_window_rect` /
`caption_cue_grip_rendered_window_rect` 经 `QTest` 投递），不再从扩展命中通道推算：

1. `test_every_supported_transition_draws_a_selectable_block[cross_dissolve / fade_from_color / fade_to_color]`
   —— 三种类型各自：工程内恰好一个 `Transition`、投影里恰好一个 `transition` 矩形、
   `track_id` 与 `left_clip_id`/`right_clip_id` 绑定正确（叠化 = `clip-0 → clip-1`，
   Fade In = `clip-1`/`None` 且 Program 范围起于该 Clip 起点，Fade Out = `clip-0`/`None`
   且范围止于该 Clip 终点，叠化包含剪切点）、投影矩形的 `start`/`duration` 与
   `transition_program_range` 一致、叶片实绘宽度 = 精确时长 × 密度（默认密度 1 s =
   7.95 逻辑 px，窄于 16 px 命中层）、实绘矩形与投影几何一致、可见、覆盖视频画面带
   （名称带以下、复合 Clip 65% 音频带以上）；点击**实绘中心**后
   `selected_overlay_id == 该转场 id`、Inspector 切到“转场”页，选中后两端可见抓手中线与
   实绘左右边界重合，且选中不产生任何事务。
2. `test_body_drag_moves_the_seam_and_edge_drag_changes_duration` —— 先点实绘中心选中
   （选中不产生事务，两端可见抓手出现、抓手中线与实绘边界重合），再从**实绘起始抓手**
   向左拖：草稿模式 `trim_start`、提交后时长 25 → 更长、同一剪切点与两个 Clip 的
   `timeline_range` 不变、恰好推进一个 history cursor，Undo 回到 25；接着从**实绘中心**
   拖动：草稿模式始终是 `move` 且宽度不变，提交后 `offset_frames > 0`、时长仍 25、
   history 只前进一步；再从**实绘末端抓手**向右拖：草稿 `trim_end` 且宽度单调增长，
   时长变长；同一抓手回拖后变短；三次 Undo 逐级回到更长、移动后与放置前的状态，
   全程宿主 Clip 不变。
3. `test_escape_cancels_a_body_drag_without_a_transaction` —— 实绘中心拖动中出现 `move`
   草稿后 `Escape`：零事务、offset 仍为 0。
4. `test_fade_body_is_selection_only_and_its_free_edge_trims` —— 单侧 Fade 的实绘中心
   只选中、不 arm 拖动手势（无草稿、`offset_frames` 恒为 0、无 history）；**锚定边**的
   可见抓手拖动只发布同宽度的 `trim_start` 草稿，零事务、时长不变；**自由边**的可见抓手
   拖动发布 `trim_end` 草稿、一次提交，Undo 回到原时长。
5. `test_narrow_effect_bar_visible_borders_trim_and_centre_moves` —— 同一命中逻辑在
   3 帧 Clip 特效条（1× 密度实绘 12 逻辑 px）上：实绘左边界 = `trim_start`、实绘中心 =
   `move`，各自一次事务、Undo，宿主 Clip 不变。
6. `test_visible_block_is_not_stolen_by_a_neighbours_hit_lane` —— 同一剪切点上叠化与
   淡入块共存：按淡入块**实绘右边界**（位于淡入块内、叠化块外、叠化扩展通道内）
   解析到淡入块自己的 `trim_end`，叠化块不变，一次事务、Undo 复原。
7. `test_shared_cut_fade_binds_its_own_clip_and_the_preview_matches[fade_to_color / fade_from_color]`
   —— 在 `clip-0.end == clip-1.start` 的共享切点、同一按下点分别拖入：
   Fade Out 绑定 `clip-0`、Program 范围止于 `clip-0.end`；Fade In 绑定 `clip-1`、
   范围始于 `clip-1.start`；拖动中的候选（`accepted`、`edge`、`x`/`width`）与提交后的
   实绘块一致，只有该转场一个对象，各一次事务、Undo 移除且宿主 Clip 不变。
8. `test_refused_transition_drop_names_its_reason` —— 锁定轨 / 目标边缘无相邻片段 /
   未落在任何片段上，三种拒绝各自给出具体文案，且都没有任何事务。

同一命中逻辑的直接受影响回归（复用无影响既有证据）：

- `tests/ui/test_qt_caption_timeline_semantic.py::test_short_cue_visible_borders_trim_and_its_centre_moves`
  —— 2 帧 caption cue（1× 密度实绘 8 逻辑 px）：实绘左边界裁剪、实绘中心移动，
  各自带草稿、一次事务与 Undo。
- `tests/ui/test_qt_timeline_graphics_semantic.py::test_narrow_object_visible_borders_trim_and_its_centre_moves`
  —— 2 帧 Graphics 对象（实绘 8 逻辑 px）：同一结论。

以下用例只证明**扩展通道的可达性上下界**，不再用作“可见边框可拖”的证据：

- `tests/ui/test_transition_seam_semantic.py::test_one_frame_seam_is_reachable_only_inside_the_widened_hit_lane`
  —— 1 帧转场实绘 1 逻辑 px，绘制矩形外 1 px（通道内）可选中、通道外 3 px 不命中。
- `tests/ui/test_qt_caption_timeline_semantic.py::test_sub_pixel_caption_cue_uses_the_shared_minimum_hit_lane`
  —— 同一通道上下界在 1 帧 caption cue（实绘 4 逻辑 px）上复核。

相关既有证据（未受影响，复用）：`tests/ui/test_transition_seam_semantic.py`
（窄块最小命中通道、Inspector 时长滑杆与 Undo）、`tests/ui/test_transition_edit_semantic.py`
（添加/调整/删除、Preview、Save/Reopen）、`tests/ui/test_qt_caption_timeline_semantic.py`
（同一 timed-rectangle 命中通道在字幕上的回归）。

## 证据边界

- offscreen 只证明真实控件的布局、覆盖几何、命中解析、提交与 Undo；不证明物理窗口、
  DPI、真实鼠标 hover 手感或指针形状。
- 该 fixture 的画面本身就是低细节的纯色测试视频，所以缩略图上“斜纹与浅色 wash 之后
  画面仍可见”可验证，但**不构成对复杂真实素材观感的证明**。
- 默认视野下整个 8 s 节目只有约 64 逻辑 px 宽，因此 1 s 转场必然是 7.95 逻辑 px 细条；
  本轮**没有**为了好看而加宽绘制。可用性来自：可见边框/4 px 抓手本身解析为该端裁剪、
  实绘中心解析为主体移动（命中层只外扩可达范围）；默认密度证据已覆盖这三个操作，
  不再依赖“块外隐藏入口”或“放大后再拖”。
- 参考录屏里的“拖动时覆盖即时变化”只在本轮实现为**手势期间的实时草稿**；
  Inspector 的时长滑杆仍是“编辑值即时同步、Apply 后时间线更新”，不存在转场草稿 owner。
