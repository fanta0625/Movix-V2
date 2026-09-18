# 人工 smoke：主轨道与首版磁性剪辑

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口与真实鼠标/声音验收尚未执行。
- 范围：`TE-REQ-095`–`TE-REQ-112`、`TE-SC-033`–`TE-SC-039`、`OPEN-085`。
- 自动证据：`tests/app/test_magnetic_main_track.py`（8）、`tests/app/test_magnetic_cross_track_move.py`（11，含目标轨 sync-lock 参与与压缩后合法区间）、`tests/ui/test_qt_main_track_magnetic_semantic.py`（14，含跨轨移出/移入、ghost 与提交一致、linked、锁轨拒绝、磁性关闭、Escape、stale 零副作用）、`tests/app`/`tests/core`/`tests/editing` 非 UI 全量、普通跨轨 Move 与 Media Panel 拖放 UI 回归通过。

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
| M14 | 主轨 `A/B/C`、普通副 Video 轨 V2、`同步锁定` 音频轨 → 把主轨 Clip 拖到 V2 的精确时间并松手（分别以 V2 `同步锁定` 开/关重试） | 主轨与 `同步锁定` 轨下游左移（源压缩）；被拖 Clip 精确落在 V2 指针帧；V2 `同步锁定=True` 时其已有内容按同一精确增量参与压缩一次、`同步锁定=False` 时保持绝对时间；ghost 连续跟随指针精确时间（不因目标轨单空隙硬停），release 用同一 final-state 磁性计划与 Core collision owner 判定，精确时间重叠时结构化拒绝 | 一次 Undo 恢复全部；无双重位移；碰撞时整体拒绝且不改投最近空隙 |
| M15 | 把 V2 上的一段 Clip 拖入主轨的 Clip 前半/后半、共享边界与 gap 附近 | 按最近主轨边界插入；主轨起点不早于边界的后续内容与 `同步锁定` 轨整体右移插入跨度；源轨留 gap | ghost 插入位置/宽度与结果逐值一致；关闭磁性后精确放置、不位移 |
| M16 | 对 linked pair（Video 在主轨、Audio 在 `同步锁定` 音频轨）分别移出与移入主轨 | pair 不拆散、两成员共享同一精确时间；companion 保持原轨；无关音频内容不被无条件移动 | 卡面仍为单卡；一次 Undo 恢复 |
| M17 | 把主轨 Clip 移出到一个 `同步锁定=True` 的副 Video 轨（其下游已有内容） | 目标轨已有内容按同一 `sync_locked` 规则参与压缩、只位移一次；被移动 Clip 按精确指针时间落地且不被二次位移；ghost 与 release candidate 使用同一 `plan_magnetic_move` final-state 计划；若碰撞则整体结构化拒绝 | 无双重位移、无半提交、不自动改投最近空隙 |
| M18 | 锁定源轨/目标轨/参与位移的 `同步锁定` 轨后重试 M14–M17；再对主轨与非主轨混合多选、主轨非连续多选执行 | 整体结构化拒绝，状态栏给出原因；Project/history/dirty/selection/playhead 不变 | 不部分提交 |
| M19 | 跨轨磁性拖动中按 Esc、拖出画布、切标签、或拖动期间用其他命令改变 revision 后松手 | ghost 立即清除且零副作用；旧意图不提交到另一标签 | 无幽灵卡、无迟到 mutation；一次冲突编辑仍只产生它自己的 history entry |
| M20 | V2/V3/V4 均有 Clip；按住 V2 上一个 Clip 的 body 拖到 V3（V3 与落点碰撞或 locked/不兼容），再拖到 V4 松手 | primary 卡片按住时横向与纵向连续跟随鼠标，经过 V3 时视觉真实经过而不跳到 V4；V3 显示拒绝反馈但卡片不跳回 V2；在合法 V4 松手才提交；在 V3 松手则整体拒绝回到原位、零副作用、不改投 V4 | overlay 连续经过每条轨道；hover/rejection 可见；release 结果与 hovered lane 一致；一次 history |
| M21 | V2 仅有一个 Clip（V3/V4 为空或 V4 无 Clip）：把 V2 Clip 拖到空 V3 松手 | 移动成功且 V2 在同一事务内消失；目标 V3 与原本为空且未参与的轨道保留；Undo 一次恢复 V2 的精确位置/顺序/主轨身份，Redo 再次移动与清理 | 一次 history；Save/Reopen 后轨道集合与身份保持；linked pair/多选时非 primary 成员保持原轨 |
| M22 | 一条普通 Video 轨上有 `[A][B][C]`（B 夹在中间），按住 B body 先向右连续跨过 C，再松手在 C 之后的真实空白；重复一次并松手在 A 或 C 的占用范围内；再在目标轨有 `[X 3–5][Y 8–10]` 时从另一轨把 Clip 拖进（先经过 X，再到 Y 之后的空白）；最后把 Clip 先移到合法轨再移到标尺/轨头/轨道外空白后松手，并重复一次“离开合法轨再重新进入合法轨后松手” | overlay X/Y 在整个手势持续跟随鼠标，跨过 C（或 X）时不夹回原空隙边界；占用范围显示 `clip_overlap`、release 整体拒绝并回原位、零副作用、不自动落到 A/C/X/Y 前后；远端空白处 release 落到精确帧时间；标尺/轨头/滚动条/轨道外空白/窗口外不是落点，这些位置松手不产生 Move 且零副作用，重新进入合法轨后可正常提交 | overlay 与最终精确 `Time` 一致；不发生单一空隙钳制；无非落点回退提交；一次 history；linked/多选/source-track cleanup 回归保持 |

## 证据边界

- 本清单要求正式 `movix` 可见窗口、真实鼠标、真实 DPI 与真实焦点；offscreen/QTest/SSH 结果只作自动回归，不替代本清单。
- 声音相关（linked 音画）在本范围只要求“音画同步与原子性”的结构检查；物理声音验收仍归 Audio/Preview 范围。
- 执行后在本文件追加日期、窗口尺寸、DPI、实际结果与未通过项；未执行前保持 `DEFERRED`。

## 本轮 Windows 人工 FAIL / 待复验（待修复后复验）

| 日期 | 发现 | 对应用例 | 返修状态 |
| --- | --- | --- | --- |
| 2026-09-29 | 跨轨拖动时 primary 卡片直接跃迁到下一条合法轨道，经过碰撞/非法轨道时未真实经过 | M20 | 已改为 `hovered track`/`free drag visual`/`commit candidate` 三态 + 连续 X/Y overlay，自动回归通过，待 Windows 复验 |
| 2026-09-29 | 跨轨 Move 后变空的源轨仍保留，未在本次 Move 内清理 | M21 | 已在同一 editing transaction 组合删除与 main 身份清除，自动回归通过，待 Windows 复验 |
| 2026-09-29 | 一条轨道有三个 Clip 时，拖动中间 Clip 只能在原空隙附近移动；即使跨轨，横向位置仍被原时间附近的单个空隙限制，无法跨过目标轨已有内容到另一段空白 | M22 | 根因为 app `_projected_track_gap` 单连续空隙被 Qt 用作整手势 X 钳制；已删除该单空隙钳制，改为 app-owned release candidate（目标轨+精确时间）+ free drag visual（仅 Timeline `0` 硬边界），自动回归通过，待 Windows 复验 |
| 2026-09-29 | 拖动 Clip 经过目标轨后在标尺上松手仍落到该轨并删除空源轨；命中为空时保留旧 hovered，候选又回退到源轨 | M22 | 已改为无真实编辑轨时清空 hovered/candidate、release 不生成 Move（零副作用）；`_target_track_at` 排除标尺/轨头/滚动条/轨道外空白/窗口外；owner 候选返回 None 不再当作合法；新增“合法轨→非落点松手零副作用”“重新进入合法轨后提交”语义回归，自动回归通过，待 Windows 复验 |
| 2026-09-18 | 副轨 B、C，把前面的 B 拖到主轨后，留在副轨的 C 自动位移 | M15（新增 M23） | 查明为 `movix.app.magnetic.plan_magnetic_move` 的跨轨移入最终计划：主轨按 `TE-REQ-104`/`TE-REQ-102` 在最近边界插入，参与轨（`TE-REQ-101`：源轨 + linked companion + 全部 `sync_locked=True` 轨）上起点不早于该边界的项整体右移插入跨度；Track Add/新建轨默认 `sync_locked=true`，所以 C 右移、**不是** left-fill/compaction，源轨因仍有 C 保留。这不是 bug，不得通过关闭 sync-lock 或改契约消除；需人工按 M23 分别以副轨 `同步锁定` 开/关复验 C 的精确时间 |
| 2026-09-18 | 主轨上的 B 出现红色边框，此后无法继续拖动（正式 Windows 入口） | M23 | 根因两条：`movix.app.workspace_timeline_drag._magnetic_move_operation` 用内部 `ProjectEditResult`/`ProjectEditingError.from_details` 构造公共结果，磁性拒绝分支抛 `AttributeError`、identity reorder 的 `NO_OP` 分支抛 `TypeError`；该异常经 formal fatal-diagnostics bridge 直接终止进程（`movix-debug.log` 中 `fatal ... exception=TypeError`），表现为红框后无法继续交互。已修复为公共 `ProjectEditResult(status, observation=...)` + `ProjectEditingError(code, message, details=..., cause_code=magnetic reason)`，identity reorder 改由 planner 提交 identity `MoveClipsEdit`、由 editing owner 返回真实 `NO_OP`；同一手势结束时残留的拒绝反馈会在下一次按下/Esc 取消时清除。自动回归通过，待 Windows 复验 |

## M23 聚焦复验：副轨双 Clip 跨轨移入主轨（待执行）

前置：本地物理 Windows console、`movix` 或 `movix --debug`、一个有主轨的工程；主轨已有至少一个 Clip；一条副 Video 轨 V2 上按时间放两个 Clip B（前）、C（后）。

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| M23a | 保持 V2 `同步锁定` 默认开启，把 B body 拖入主轨合法落点并松手 | B 按最近主轨边界插入；主轨下游与全部 `sync_locked=True` 轨（含 V2）下游内容右移同一插入跨度；V2 仍有 C，故 V2 保留；C 不填补 B 留下的空隙 | 记录操作前后 `B`、`C` 的精确 `timeline_range` 与 V2 `sync_locked`；C 只右移、不左移；副轨不消失 |
| M23b | 关闭 V2 `同步锁定`，重复 M23a | C 保持精确绝对时间；主轨仍按磁性插入 | 记录实际 `sync_locked`；C 无任何位移 |
| M23c | 紧接着再次按住主轨上的 B 并拖动、松手；再在同一手势经过 Audio 轨或造成磁性拒绝后松手 | B 立即恢复可拖动；非法落点显示红色拒绝反馈与结构化原因；松手后零副作用 | 控制台无 traceback；应用不终止 |
| M23d | 红框出现后，先按一次 B（新手势）再按 Esc；随后做一次合法拖动 | 新手势开始时旧红框立即清除；Esc 后无残留；后续合法拖动正常提交并只产生一次 history | 无永久阻塞手势；`Ctrl+Z` 逐次恢复精确位置 |
| M23e | 在一次磁性 identity reorder（拖到当前边界）松手 | 无 history、无 dirty、无 revision 变化，应用不终止 | 状态栏不出现异常文案 |
| M23f | Undo/Redo、Save/Reopen | 两次成功手势各对应一个 history entry；逐次 Undo/Redo 恢复精确位置、linked 关系与必要轨道结构 | 无半事务 |
