# 人工 smoke：删除后清空轨道与空 Timeline 主轨顺序追加

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口、真实鼠标/DPI/焦点验收尚未执行（当前 SSH 环境）。
- 范围：`TE-REQ-017`、`TE-REQ-113`、`TE-REQ-114`、`TE-SC-040`–`TE-SC-042`。
- 自动证据：`tests/editing/test_delete_last_clip_clears_tracks.py`（10：linked A/V、独立 Video/Audio、TextClip、空锁定轨清空、仍有内容时保留、locked 删除拒绝零副作用、Undo/Redo、Save/Reopen、缺失 Clip 拒绝）、`tests/app/test_magnetic_main_track.py`（`main_track_content_end`、`media_drop_time` 空 Timeline=0、顺序追加忽略横向位置、非顺序最近边界、磁性关闭精确、磁性 Delete 全清一次事务）、`tests/ui/test_qt_media_panel_drop_semantic.py`（空 Timeline 首个 Video/linked A/V 与 video-only/audio-only 从 0 秒开始、第二次不误建轨、连续顺序追加 ghost/提交一致、Undo 只撤最后一次）、`tests/ui/test_qt_main_track_magnetic_semantic.py`（真实 Delete 删到最后一个 Clip 后轨道清零、主轨身份消失、Undo 恢复、Redo 再清）。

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

## 证据边界

- 本清单要求正式 `movix` 可见窗口、真实鼠标、真实 DPI 与真实焦点；offscreen/QTest/SSH 结果只作自动回归，不替代本清单。
- 副轨说明：当前正式 Track Add 只提供 Video/Audio 两类入口，字幕轨没有正式 Track Add 入口；若工程已含字幕轨，清空逻辑仍会清除它。本清单不要求新增字幕轨入口。
- 声音相关（linked 音画）在本范围只要求“音画同步与原子性”的结构检查；物理声音验收仍归 Audio/Preview 范围。
- 执行后在本文件追加日期、窗口尺寸、DPI、实际结果与未通过项；未执行前保持 `DEFERRED`。
