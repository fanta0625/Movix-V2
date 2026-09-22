# 人工 smoke：删除后清空轨道与空 Timeline 主轨顺序追加

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口、真实鼠标/DPI/焦点验收尚未执行（当前 SSH 环境）。
- 范围：`TE-REQ-017`、`TE-REQ-113`、`TE-REQ-114`、`TE-SC-040`–`TE-SC-042`。
- 自动证据：`tests/editing/test_delete_last_clip_clears_tracks.py`（10：linked A/V、独立 Video/Audio、TextClip、空锁定轨清空、仍有内容时保留、locked 删除拒绝零副作用、Undo/Redo、Save/Reopen、缺失 Clip 拒绝）、`tests/app/test_magnetic_main_track.py`（`main_track_content_end`、`media_drop_time` 空 Timeline=0、顺序追加忽略横向位置、非顺序最近边界、磁性关闭精确、磁性 Delete 全清一次事务、副轨目标不使用主轨 EOS）、`tests/ui/test_qt_media_panel_drop_semantic.py`（空 Timeline 首个 Video/linked A/V 与 video-only/audio-only 从 0 秒开始、第二次不误建轨、连续顺序追加 ghost/提交一致、Undo 只撤最后一次、`ensure_time_range_visible` 修正后提交前后 viewport 不回跳、顺序追加上下文不覆盖悬停副轨）、`tests/ui/test_qt_main_track_magnetic_semantic.py`（真实 Delete 删到最后一个 Clip 后轨道清零、主轨身份消失、Undo 恢复、Redo 再清）。

## 本轮用户正式入口人工确认（复合 Clip 集成，2026-09-29）

用户在本地物理 Windows console 通过正式 `movix` 入口确认：删除主轨最后一个 Clip 后，同一事务清空全部已空轨道并清主轨身份，一次 Undo 精确恢复（v0.5 复合 Clip 模型）。只覆盖该条目，不代表顺序追加、多标签或完整产品验收通过；其余项继续 `DEFERRED`。

## 前置

- 本地物理 Windows console，已安装 PySide6，`python -m pip install -e ".[dev]"`。
- 媒体：两份带音视频的素材（例如 `tests/fixtures/media/av_sync_preview.mp4` 导入两次或两个不同文件）。
- 正式入口：`movix`、`movix PATH_TO_PROJECT`、`movix --debug`。
- 建议保留一个既有真实轨道工程（例如 `tests/fixtures/media/linked_av_project.movix.json`）用于对照“已有真实轨道”路径。

## 交互清单

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| S01 | `movix` 新建空工程 | Timeline 无任何轨道，可正常操作 | 无 traceback |
| S02 | 从正式 Media Panel Import 两份带音视频素材 | Media Panel 出现两张可拖卡片 | 卡片可见、可滚动 |
| S03 | 把首个素材从任意横向位置拖入空 Timeline 并松手 | 首个 Video 从精确 `0` 秒开始（不是指针处），同一事务自动创建 V1，linked 时同时创建 A1；V1 成为主轨 | ghost 与结果一致；一次 history；Undo 一次撤销新轨与新内容 |
| S04 | 把第二个素材从不同横向位置（包括落在首个 Clip 内部）拖入主轨并松手 | 第二个素材紧接主轨当前内容 EOS，不产生 gap；ghost 的横向位置与最终落点一致；不重复建轨 | 拖动横向位置变化不改变追加时间 |
| S05 | 再拖入第三个素材 | 继续顺序追加到新的主轨内容 EOS | 无重叠、无 gap、无新轨 |
| S06 | 通过轨头菜单显式创建第二 Video 轨与第二 Audio 轨，把兼容素材拖到指定副轨 | 副轨按悬停目标轨落卡；companion/兼容/locked/collision 规则保持 | 普通拖放不自动创建任何副轨，无伪入口 |
| S07 | 在副轨之间上下切换悬停后松手，再回到主轨拖放 | 副轨目标与 ghost 逐值一致；回到主轨仍顺序追加 | 一次原子提交、一次 history |
| S08 | 删除部分 Clip（仍有其他 Clip） | 仍有内容的轨道保留；无关空轨不被隐式清理 | 不产生半事务 |
| S09 | 删除 `main_video_track_id` 指向轨上的 Clip，直到 Project 不再包含任何 Clip | 最后一次删除后所有空 Video/Audio（及字幕等专用）轨道一次清除，轨头 `主轨` 标识消失 | 恰一次 history；无残留空轨 |
| S10 | Undo 一次 | 原 Clip、AVClipLink、Track 集合/顺序与 `main_video_track_id` 全部恢复 | 内容与删除前逐值一致 |
| S11 | Redo 一次 | 再次删除 Clip 并清空所有轨道 | 与 S09 结果一致 |
| S12 | Save、关闭标签、重开工程 | 清空结果或恢复结果（按最后一次操作）与 Project JSON 一致 | 无脏残留、无 schema 报错 |
| S13 | 对已有真实轨道的对照工程执行主轨磁性拖入/Delete/Trim/Move | 仍按既有 `TE-REQ-102`/`TE-REQ-104`/`TE-REQ-105` 规则，不因本增量改变 | 最近边界插入、磁性 Delete 压缩、跨轨 Move 与 ghost 一致 |
| S14 | 拖动期间按 Esc、拖出画布、切标签、或拖动期间用其他命令改变 revision 后松手 | ghost 立即清除且零副作用；旧意图不提交到另一标签 | 无幽灵卡、无迟到 mutation |
| S15 | `movix --debug` 重复 S03/S04/S09 | Diagnostics 无 traceback；`media-drop` 阶段行与结构化原因一致 | 控制台无异常 |

## 本次增量：viewport 保持与副轨目标

自动证据：`tests/ui/test_qt_media_panel_drop_semantic.py`（`test_second_sequential_append_preserves_the_horizontal_viewport`、`test_sequential_append_context_does_not_override_a_secondary_track`）、`tests/app/test_magnetic_main_track.py`（`test_media_drop_time_secondary_target_ignores_sequential_append`、`test_media_drop_time_main_target_uses_sequential_end`）。

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| V01 | 完成 S03/S04，先把 Timeline 横向滚动到第一个 Clip 内部（或先 zoom in），再从 Media Panel 拖第二个素材到主轨并松手 | 提交后横向滚动条不回到最左侧；viewport 保持原位置或只做展示新 Clip 所需的最小滚动；zoom 不变 | 新 Clip 可见；无“跳回 0 秒” |
| V02 | 通过轨头菜单显式创建第二 Video 轨（主轨仍存在），把兼容素材从 Media Panel 拖到该副轨区域 | 出现贴合该副轨 y/height/kind 的真实 Clip ghost；ghost 横向时间是指针精确时间，不是主轨内容 EOS | ghost 只在悬停副轨上；主轨上没有错误 ghost |
| V03 | 在 V02 基础上松手 | 正式 Clip 落到悬停副轨的精确时间；主轨内容不变；只产生一次 history | Undo/Redo 后副轨 identity 与时间保持 |
| V04 | 在副轨与主轨之间上下切换悬停后分别松手 | 副轨目标与 ghost 逐值一致；回到主轨时仍按主轨顺序追加（EOS） | 一次原子提交、一次 history |
| V05 | 用带音视频的素材在副轨拖放（companion 唯一时） | 出现 linked 合成 ghost；companion 落到唯一兼容轨；不在主轨 EOS 强制落点 | companion 不唯一/locked/collision 时显示既有 blocker 且松手零副作用 |
| V06 | 在 V01/V02 前分别 zoom in/out、横向与纵向滚动、改变窗口尺寸/DPI 后重复拖放 | ghost 与提交落点仍与副轨一致；viewport 不跳左 | 无固定坐标错位 |
| V07 | 对 V03/V04 执行 Undo、Redo、Save、关闭标签、重开工程 | 副轨 Clip、link 与时间逐值保持；viewport 不出现新的跳转 | 无 schema 报错、无脏残留 |
| V08 | `movix --debug` 重复 V01–V04 | `media-drop` 阶段行完整；viewport 变化来自合法 viewport proposal | 控制台无 traceback |

## 证据边界

- 本清单要求正式 `movix` 可见窗口、真实鼠标、真实 DPI 与真实焦点；offscreen/QTest/SSH 结果只作自动回归，不替代本清单。
- 副轨说明：当前正式 Track Add 只提供 Video/Audio 两类入口，字幕轨没有正式 Track Add 入口；若工程已含字幕轨，清空逻辑仍会清除它。本清单不要求新增字幕轨入口。
- 声音相关（linked 音画）在本范围只要求“音画同步与原子性”的结构检查；物理声音验收仍归 Audio/Preview 范围。
- 执行后在本文件追加日期、窗口尺寸、DPI、实际结果与未通过项；未执行前保持 `DEFERRED`。
