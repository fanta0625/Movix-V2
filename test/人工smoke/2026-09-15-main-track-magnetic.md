# 人工 smoke：主轨道与首版磁性剪辑

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口与真实鼠标/声音验收尚未执行。
- 范围：`TE-REQ-095`–`TE-REQ-112`、`TE-SC-033`–`TE-SC-036`、`OPEN-085`。
- 自动证据：`tests/app/test_magnetic_main_track.py`（8）、`tests/ui/test_qt_main_track_magnetic_semantic.py`（6）、非 UI 全量 `2632 passed`、受影响 UI 聚焦 run `156 passed` / `286 passed`。

## 前置

- 本地物理 Windows console，已安装 PySide6，`python -m pip install -e ".[dev]"`。
- 媒体：`tests/fixtures/media/av_sync_preview.mp4`。
- 正式入口：`movix`、`movix PATH_TO_PROJECT`、`movix --debug`。
- 建议先运行 `movix`，新建工程，Import 上述素材 2–3 次以得到多段视频。

## 交互清单

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| M01 | 空工程 Import 一段视频后从 Media Panel 拖到 Timeline 画布 | 同一事务自动创建 V1（并自动成为主轨），轨头出现 `主轨` 标识与磁性按钮（默认高亮） | 主轨标识、按钮位置不与名称/`⋮`/锁/静音控件重叠；无 traceback |
| M02 | 再拖入两段视频到 V1 不同位置 | 落点按最近主轨边界插入，后续内容整体右移；ghost 的插入位置/宽度与被推动内容与松手后一致 | ghost 与结果逐值一致；无隐藏补隙 |
| M03 | 打开 V1 轨头 `⋮` → 选择“取消主轨道”，再对另一 Video 轨选择“设为主轨道” | 标识与磁性按钮随主轨移动；Undo/Redo 正确；素材位置不变 | 无隐式重排、无 gap 补齐 |
| M04 | 点击主轨磁性按钮关闭 | 按钮变为未高亮；Delete/Trim/拖入恢复精确时间行为（Delete 留 gap） | 不产生 dirty；`Ctrl+Z` 不出现开关事务 |
| M05 | 重新开启磁性，选中主轨中间一段按 Delete | 该段删除，后续主轨内容与 `同步锁定` 轨下游内容左移；非同步锁定轨保持绝对时间 | linked 音画整体删除；一次 Undo 完全恢复 |
| M06 | 拖拽主轨中间 Clip 到另一主轨位置（换序） | 源槽位压缩、目标边界插入，主轨总时长与内容 EOS 不变；下游同步锁定轨同步位移 | ghost 与结果一致；一次 Undo 恢复 |
| M07 | 拖动主轨 Clip 右边缘向内缩短 | 下游内容按同一精确增量前移；`Ctrl`+边缘仍为显式 ripple/roll 且不叠加 | 最小帧/最小时长硬停；无双重位移 |
| M08 | 在普通副轨（如叠加 Video 轨）执行同样的拖入/Move/Delete/Trim | 行为与现状一致，不受主轨磁性影响 | 副轨无磁性整理 |
| M09 | 锁定主轨或参与位移的 `同步锁定` 轨后重试 M05–M07 | 整体结构化拒绝，状态栏给出原因，Project/history/dirty 不变 | 无半提交 |
| M10 | 选中主轨与副轨混合多选后 Delete；对主轨非连续多选 Delete | 结构化拒绝，零副作用 | 不部分删除 |
| M11 | Undo/Redo、Save、关闭标签重开 | 主轨身份持久；磁性开关恢复默认开启；内容与 Undo 一致 | Save/Reopen 后主轨标识仍在 |
| M12 | 多标签分别设置不同主轨与磁性状态，切换标签 | 各标签独立；切回保留；旧 ghost/意图不提交到另一标签 | 无跨标签污染 |
| M13 | `movix --debug` 重复 M01/M05 | Diagnostics 无 traceback；`media_drop_lifecycle` 阶段可见 | 控制台无异常 |

## 证据边界

- 本清单要求正式 `movix` 可见窗口、真实鼠标、真实 DPI 与真实焦点；offscreen/QTest/SSH 结果只作自动回归，不替代本清单。
- 声音相关（linked 音画）在本范围只要求“音画同步与原子性”的结构检查；物理声音验收仍归 Audio/Preview 范围。
- 执行后在本文件追加日期、窗口尺寸、DPI、实际结果与未通过项；未执行前保持 `DEFERRED`。
