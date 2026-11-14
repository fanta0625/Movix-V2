# 2026-11-18 视频带顶部新建副轨带 验收摘要

范围：Media Panel 素材拖到视频带最上方保留投放带 → 同一事务新建一条最上方视频副轨并插入 Clip。产品条款见 [Timeline Requirements §22.5](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#225-视频带顶部新建副轨带2026-11-18)（`TE-REQ-156`/`TE-REQ-157`、`TE-SC-063`），实现边界见 [Workspace Lifecycle §28.24](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md#2824-视频带顶部新建副轨带2026-11-18)，投影与命中见 [Timeline Rendering Architecture §11.1](../../docs/architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md#111-track-视觉层级显示顺序与卡片资源布局)。

## 1. 交付的用户路径

1. 打开已有主轨的工程 → 视频带最上方始终存在一条带本地化提示的新建投放带（只有主轨时在主轨上方，已有视频副轨时在最上方视频副轨之上）。
2. 从 Media Panel 按住含视频素材拖到该带 → 该带高亮，唯一 placement ghost 出现在新轨真正会插入的槽位；素材浮动卡片让位给 ghost。
3. 释放 → 一次提交内新建一条视频副轨并插入 Clip；新轨是现有视频轨中最上方的一条，主轨身份、音频带与其他轨顺序不变，新轨磁性默认关闭。
4. 再次拖到该带 → 又建一条新的最上方副轨，不复用上一次的轨道；拖到已有轨道仍按既有落轨规则。
5. Undo 一次撤销 Clip 与新轨；Redo 恢复相同内容与顺序；Save/Reopen 保持内容、顺序与主轨身份。
6. 删除新副轨最后一个 Clip → 该空轨按既有 `TE-REQ-017` 规则在同一 history entry 内移除。

## 2. 自动证据（同一代码态）

| 层 | 测试 | 覆盖 |
| --- | --- | --- |
| 投影 / ViewModel | `tests/ui/test_timeline_track_order.py`、`tests/ui/test_timeline_view_model.py`、`tests/ui/test_timeline_render_projection.py` | 带位于视频带之上且拥有真实纵向空间（所有 lane `y` 从 `ruler + band` 开始）、带不是 Track、空 Timeline 不预留带、`newTrackZone` 只出现在投影核心键中、缩放不改变纵向几何 |
| app 计划 / 事务 | `tests/app/test_media_drop_plan.py` | `video_band_top` 只在带投放时冻结到 `MediaDropNewTrack`；真实 `TimelineEditCoordinator.place` 把新建轨放到视频带内最高 Core 索引（位于既有视频层之上，不追加到音频/字幕轨之后也无意义），一次 history entry，Undo 恢复原顺序，主轨身份不变 |
| 层序 / 画面结果 | `tests/app/test_video_band_top_layer_order.py` | 主轨 + 连续两次顶部投放三层重叠：规范 Core 层序、Timeline 显示投影、Program 层序、Preview demand 层序与 Export plan 层序逐值一致；不透明色证明最新层实际覆盖；opacity 1/2 得到精确混合色，opacity 0 逐层透出；Undo/Redo 与 Save/Reopen 后顺序与顶层颜色不变 |
| 真实 Workspace 语义拖动 | `tests/ui/test_qt_media_drop_top_track_semantic.py` | 仅主轨时带可见/可投放、ghost 与提交槽位逐值一致、提示行可见且有文案、连续两次投放各建新的最上方副轨、A/V 复合内容与同步共享区间、纯音频拒绝（`drop_target_incompatible`）与 Escape 零副作用、12 轨 + 2× 缩放 + 纵向滚动后入口可到达且 ghost 与提交位置一致、从带移到已有 lane 不建轨、Undo/Redo/Save-Reopen、删除新轨最后 Clip 后同批移除空轨、pending 期间新增轨使旧计划 stale 且零副作用 |
| 回归 | `tests/ui/test_qt_media_panel_drop_semantic.py`、`tests/ui/test_qt_main_track_magnetic_semantic.py`、`tests/ui/test_qt_timeline_empty_lifecycle_semantic.py`、`tests/app/test_timeline_selection_after_edit.py`、`tests/editing/test_delete_last_clip_clears_tracks.py` | 既有空白画布新建轨、顺序追加、磁性、空轨生命周期与删除后选择归口在同一代码态保持 |

本轮聚焦结果与全量结果见交付说明；`tests/ui` 以 `QT_QPA_PLATFORM=offscreen` 与真实 `WorkspaceWindow` + 语义 Driver 运行。

## 3. 层序修正（2026-11-18 返修）

连续两次顶部投放的显示/合成层级不一致已在本增量的同一代码态修正：新建副轨不再只“站在视频带最前”而是占有视频带内**最高 `timeline.tracks` 索引**，因此既是显示在最上方的 lane，也是最后合成的视频层；Timeline 视频带显示顺序改为该规范层序的确定性逆序投影（主 Media 轨仍按身份固定在视频带底部），Preview 与 Export 仍消费同一 Program 层序，没有新增显示顺序/z-index 字段、没有在单端翻转层列表。

新增回归 `tests/app/test_video_band_top_layer_order.py`（主轨与连续两次顶部投放的三层在相同节目时间重叠）：规范层序、Timeline 显示、Program 层序、Preview demand 层序与 Export plan 层序逐值一致；不透明可区分颜色证明最新层实际覆盖前一条副轨与主轨；最新层 opacity `1/2` 得到精确 `(128, 128, 0)`（说明只与紧邻下层混合，不跳层），opacity 0 依次透出更旧副轨与主轨；Undo/Redo 与 Save/Reopen 后显示顺序、层序与顶层颜色不变。

## 4. 人工复验步骤（可选，正式入口）

```powershell
movix
```

前置：工程至少有一条含视频内容的主轨；Media Panel 已有含视频素材。

1. 观察视频带最上方的新建带与轨头提示行（中文本地化）。
2. 从 Media Panel 拖入含视频素材到该带：确认带高亮、ghost 位于新轨槽位、无提前建轨。
3. 释放：确认新增一条视频副轨（位于所有既有视频轨之上）、Clip 横向落点等于指针精确帧时间、主轨与音频带不变、该新轨磁性按钮为关闭。
4. 重复步骤 2–3：确认新建第二条更靠上的副轨，前一条保留；把两条副轨与主轨在同一节目时间对齐、素材内容可区分时，上层副轨覆盖下层，降低其 Inspector 不透明度可按同一层级透出前一条副轨与主轨。
5. 把素材拖到已有轨道并释放：确认不新建轨。
6. 拖到该带后按 Esc、以及在带外释放：确认零变化。
7. Undo / Redo、Save、关闭重开：确认内容、轨道顺序与主轨身份一致。
8. 删除新副轨的最后一个 Clip：确认该空轨一并消失，其他轨与主轨身份不变。

## 5. 证据边界

- 已覆盖：真实 `WorkspaceWindow` 控件路径、真实媒体解码与准入、真实 Qt 渲染的 offscreen 几何与状态投影，以及同一节目时间上的重叠层像素（共享 compositor，Preview/Export 同一 Program 层序）。
- 未覆盖（`DEFERRED`）：物理 Windows 窗口的鼠标手感、hover/焦点、DPI 缩放、native drag 光标与视觉密度；真实素材的 Preview 画面与 Export 成片不在本次自动证据内（层“序”已覆盖，物理解码/编码路径未变）。offscreen 通过不等于这些体验已验证；需要时按 §4 在本地物理 console 执行并逐项确认。
- 仍未覆盖的已知关系（本增量未改）：主 Media 轨的显示位置由 `Sequence.main_media_track_id` 身份固定为视频带底部，而合成顺序仍由 Core 索引决定；若用户把主轨身份设到另一条视频轨之上（使主轨索引高于某条视频副轨），该身份锚点对这两条 lane 的显示/合成优先级仍按产品规则（`TE-REQ-014A`）优先，这是身份规则而非本增量引入的第二套顺序。
