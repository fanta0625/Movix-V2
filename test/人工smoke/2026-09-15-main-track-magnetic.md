# 人工 smoke：主轨道与首版磁性剪辑

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口与真实鼠标/声音验收尚未执行。
- 范围：`TE-REQ-095`–`TE-REQ-112`、`TE-SC-033`–`TE-SC-039`、`OPEN-085`。
- 自动证据：`tests/app/test_magnetic_main_track.py`、`tests/app/test_magnetic_cross_track_move.py`（主轨移出只压缩主轨后续及其 linked companion、目标/无关轨保持绝对时间、linked pair 移出时 Audio companion 按目标 Video 轨真实 `AVClipLink` 配对移到对应副音频轨、无唯一配对/对应轨锁定或碰撞整体拒绝、压缩后合法区间）、`tests/ui/test_qt_main_track_magnetic_semantic.py`（跨轨移出/移入、ghost 与提交一致、linked、无关锁轨不阻止移出、磁性关闭、Escape、stale 零副作用）、`tests/app`/`tests/core`/`tests/editing` 非 UI 全量、普通跨轨 Move 与 Media Panel 拖放 UI 回归通过。

## 本轮用户正式入口人工确认（复合 Clip 集成，2026-09-29）

用户在本地物理 Windows console 通过正式 `movix` / `movix PATH_TO_PROJECT` 入口直接观察并逐项确认以下主轨能力（v0.5 复合 Clip 模型）。这些结果只覆盖下列条目，不构成完整主轨、磁性、DPI/RHI、声音或产品验收通过。

| # | 用户确认的能力 | 对应用例 | 结果 |
| --- | --- | --- | --- |
| C-MT-01 | MEDIA 轨头设为/取消主轨，`主轨` 徽标随主轨身份正确移动 | M03 | PASS（用户确认） |
| C-MT-02 | 主轨磁性删除压缩下游与 `同步锁定` 轨，一次 Undo 恢复 | M05 | PASS（用户确认） |
| C-MT-03 | 删除最后一个 Clip 后清空全部空轨与主轨身份，一次 Undo 恢复 | M05 | PASS（用户确认） |
| C-MT-04 | 同轨拖到自身右边界为 no-op，不新增 history、不产生额外 dirty | M06 | PASS（用户确认） |
| C-MT-05 | MEDIA 轨头 Mute/Solo 菜单与持久化 | M04/M05 | PASS（用户确认） |
| C-MT-06 | 本次操作范围内窗口、轨道/Clip 显示与控制台无 traceback | M13 | PASS（用户确认） |

未覆盖边界继续 `DEFERRED`：多音频听音、除上述之外的其他拖放、DPI/多显示器、RHI/backend、窗口生命周期、native dialog 与完整产品验收均未在本轮确认。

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
| M14 | 主轨 `A/B/C`、普通副 Video 轨 V2、`同步锁定` 音频/字幕轨 → 把主轨 Clip 拖到 V2 的精确时间并松手（分别以 V2 `同步锁定` 开/关重试） | 只有主轨下游 Clip 左移，及其 linked companion 随对应主轨 Clip 左移；被拖 Clip 精确落在 V2 指针帧；V2、无关音频/字幕轨内容均保持绝对时间，`sync_locked` 开关不改变本次 Move；ghost 连续跟随指针精确时间，release 用同一 final-state 磁性计划与 Core collision owner 判定，精确时间重叠时结构化拒绝 | 一次 Undo 恢复全部；无无关轨位移；碰撞时整体拒绝且不改投最近空隙 |
| M15 | 把 V2 上的一段 Clip 拖入主轨的 Clip 前半/后半、共享边界与 gap 附近 | 按最近主轨边界插入；仅主轨起点不早于边界的后续 Clip 及其 linked companion 右移插入跨度；源副轨和其它轨无关内容保持原位 | ghost 插入位置/宽度与结果逐值一致；关闭磁性后精确放置、不位移 |
| M16 | 对 linked pair（Video 在主轨、Audio 在 `同步锁定` 音频轨）分别移出与移入主轨；移出目标为有真实 linked 配对的副视频轨（含目标对应音频轨锁定/被占用/无唯一配对的情形） | pair 不拆散、两成员共享同一精确时间；移出时 Audio companion 由原音频轨移到与目标 Video 轨真实配对的副音频轨，主轨下游 linked pair 同步位移；对应音频轨无唯一配对或 locked/collision 时整体拒绝；移入时 companion 保持原轨；无关音频内容不移动 | 卡面仍为单卡；一次 Undo 恢复；拒绝时零副作用 |
| M17 | 把主轨 Clip 移出到一个 `同步锁定=True` 的副 Video 轨（其下游已有内容） | 目标轨已有内容保持精确时间；被移动 Clip 按精确指针时间落地且不被二次位移；ghost 与 release candidate 使用同一 `plan_magnetic_move` final-state 计划；若精确落点碰撞则整体结构化拒绝 | 无无关轨位移、无半提交、不自动改投最近空隙 |
| M18 | 锁定源轨/目标轨/参与位移的 `同步锁定` 轨后重试 M14–M17；再对主轨与非主轨混合多选、主轨非连续多选执行 | 整体结构化拒绝，状态栏给出原因；Project/history/dirty/selection/playhead 不变 | 不部分提交 |
| M19 | 跨轨磁性拖动中按 Esc、拖出画布、切标签、或拖动期间用其他命令改变 revision 后松手 | ghost 立即清除且零副作用；旧意图不提交到另一标签 | 无幽灵卡、无迟到 mutation；一次冲突编辑仍只产生它自己的 history entry |
| M20 | V2/V3/V4 均有 Clip；按住 V2 上一个 Clip 的 body 拖到 V3（V3 与落点碰撞或 locked/不兼容），再拖到 V4 松手 | primary 卡片按住时横向与纵向连续跟随鼠标，经过 V3 时视觉真实经过而不跳到 V4；V3 显示拒绝反馈但卡片不跳回 V2；在合法 V4 松手才提交；在 V3 松手则整体拒绝回到原位、零副作用、不改投 V4 | overlay 连续经过每条轨道；hover/rejection 可见；release 结果与 hovered lane 一致；一次 history |
| M21 | V2 仅有一个 Clip（V3/V4 为空或 V4 无 Clip）：把 V2 Clip 拖到空 V3 松手 | 移动成功且 V2 在同一事务内消失；目标 V3 与原本为空且未参与的轨道保留；Undo 一次恢复 V2 的精确位置/顺序/主轨身份，Redo 再次移动与清理 | 一次 history；Save/Reopen 后轨道集合与身份保持；linked pair/多选时非 primary 成员保持原轨 |
| M22 | 一条普通 Video 轨上有 `[A][B][C]`（B 夹在中间），按住 B body 先向右连续跨过 C，再松手在 C 之后的真实空白；重复一次并松手在 A 或 C 的占用范围内；再在目标轨有 `[X 3–5][Y 8–10]` 时从另一轨把 Clip 拖进（先经过 X，再到 Y 之后的空白）；最后把 Clip 先移到合法轨再移到标尺/轨头/窗口外后松手，并重复一次“离开合法轨再重新进入合法轨后松手” | overlay X/Y 在整个手势持续跟随鼠标，跨过 C（或 X）时不夹回原空隙边界；占用范围显示 `clip_overlap`、release 整体拒绝并回原位、零副作用、不自动落到 A/C/X/Y 前后；远端空白处 release 落到精确帧时间；标尺/轨头/滚动条/窗口外不是落点，这些位置松手不产生 Move 且零副作用，重新进入合法轨后可正常提交 | overlay 与最终精确 `Time` 一致；不发生单一空隙钳制；无非落点回退提交；一次 history；linked/多选/source-track cleanup 回归保持 |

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
| 2026-09-18 | 副轨 B、C，把前面的 B 拖到主轨后，留在副轨的 C 自动位移 | M15/M23 | 旧结论已由用户确认的新规则 supersede：跨轨移入只推动主轨下游及其 linked companion，V2 的 C 不随 sync-lock 右移。当前规则见 Timeline Requirements §21.4/§24；待正式入口复验 |
| 2026-09-18 | 主轨上的 B 出现红色边框，此后无法继续拖动（正式 Windows 入口） | M23 | 根因两条：`movix.app.workspace_timeline_drag._magnetic_move_operation` 用内部 `ProjectEditResult`/`ProjectEditingError.from_details` 构造公共结果，磁性拒绝分支抛 `AttributeError`、identity reorder 的 `NO_OP` 分支抛 `TypeError`；该异常经 formal fatal-diagnostics bridge 直接终止进程（`movix-debug.log` 中 `fatal ... exception=TypeError`），表现为红框后无法继续交互。已修复为公共 `ProjectEditResult(status, observation=...)` + `ProjectEditingError(code, message, details=..., cause_code=magnetic reason)`，identity reorder 改由 planner 提交 identity `MoveClipsEdit`、由 editing owner 返回真实 `NO_OP`；同一手势结束时残留的拒绝反馈会在下一次按下/Esc 取消时清除。自动回归通过，待 Windows 复验 |

## M23 聚焦复验：副轨双 Clip 跨轨移入主轨（待执行）

前置：本地物理 Windows console、`movix` 或 `movix --debug`、一个有主轨的工程；主轨已有至少一个 Clip；一条副 Video 轨 V2 上按时间放两个 Clip B（前）、C（后）。

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| M23a | 保持 V2 `同步锁定` 默认开启，把 B body 拖入主轨合法落点并松手 | B 按最近主轨边界插入；仅主轨下游及其 linked companion 右移；V2 仍有 C，故保留；C 保持原精确绝对时间 | 记录 B/C 操作前后时间；C 无任何位移，副轨不消失 |
| M23b | 关闭 V2 `同步锁定`，重复 M23a | C 保持精确绝对时间；主轨仍按磁性插入 | 记录实际 `sync_locked`；C 无任何位移 |
| M23c | 紧接着再次按住主轨上的 B 并拖动、松手；再在同一手势经过 Audio 轨或造成磁性拒绝后松手 | B 立即恢复可拖动；非法落点显示红色拒绝反馈与结构化原因；松手后零副作用 | 控制台无 traceback；应用不终止 |
| M23d | 红框出现后，先按一次 B（新手势）再按 Esc；随后做一次合法拖动 | 新手势开始时旧红框立即清除；Esc 后无残留；后续合法拖动正常提交并只产生一次 history | 无永久阻塞手势；`Ctrl+Z` 逐次恢复精确位置 |
| M23e | 在一次磁性 identity reorder（拖到当前边界）松手 | 无 history、无 dirty、无 revision 变化，应用不终止 | 状态栏不出现异常文案 |
| M23f | Undo/Redo、Save/Reopen | 两次成功手势各对应一个 history entry；逐次 Undo/Redo 恢复精确位置、linked 关系与必要轨道结构 | 无半事务 |

## M24 聚焦复验：三个 Clip 的副轨拖出建轨（待执行）

入口：本地 Windows 物理 console 执行 `movix PATH_TO_PROJECT`；fixture 为用户报告问题的工程，或通过正式 Media Import 建立主轨和含三个 Clip 的副轨。保留磁性开启、副轨同步锁定开启，并记录三个 Clip 的原始时间；无须修改素材文件。

1. 分别将副轨头/中/尾 Clip 拖到完整轨道集合下方空白；应看到“新建视频轨道”与实际插入位置预览，松手新增副轨，原副轨另外两个 Clip 的时间不变。每次 Undo 一次恢复、Redo 一次重建。
2. 把一个 Clip 从副轨拖入主轨；仅主轨下游及其 linked companion 让位，副轨其余两个 Clip 不动。将副轨同步锁定关闭后重复，结果相同。
3. 用 linked A/V、独立 Audio 重复建轨：linked composite 同时创建并使用所需 Video/Audio 新轨，两成员共享精确时间且仍只显示一张卡；独立 Audio 只建 Audio 轨。重点建立主轨上连续的 linked Clip 1/Clip 2，把 Clip 1 在原横向位置垂直拖入新建区：Clip 1 完整 pair 应成功进入新轨组，Clip 2 的 Video/Audio 一起压缩到主轨起点，不因隐藏 Audio collision 拒绝。锁定源/companion 时整体拒绝，不留下新轨。
4. 按住后在已有轨、新建区之间切换；新建区按 Esc，或移到标尺/轨头/窗口外松手，工程和 history 不变。滚动到轨道栈底部仍能到达新建区，成功后新轨可见，zoom/横向位置/playhead 不跳变。
5. Save/Reopen 后检查新轨 identity/顺序、主轨身份、Clip 时间和 linked 关系。检查窗口、选择/拖动、静态提示文字/轨道线及控制台无 traceback。

证据边界：本轮自动 Qt/offscreen、history 与保存 round-trip 是回归证据，以上物理鼠标、DPI 与正式窗口观察仍待执行；不据此关闭完整 Timeline GUI 门。

### M23/M24 本轮自动验证证据

- app/editing、跨轨 Move、磁性、Quick adapter、Snap/Trim、Slip/Slide、Media Panel drop 与 i18n 联合回归：1628 passed、1 skipped；PySide6 实际运行，未因缺失 Qt 跳过 UI。
- 最后纵向滚动接线后，exact binding、Workspace Router/Window、跨轨/磁性/Quick adapter 回归：411 passed、1 deselected；唯一 deselected 为下面已经在 HEAD 复现的 `test_timeline_viewport_effect_uses_exact_origin_after_current_switch`。
- 最后 history 规范化复审后，editing 与新轨 Move/跨轨磁性回归 260 passed。
- 临时现场保留：`tests/.tmp/timeline-move-new-track/`（测试日志、pytest 数据、bytecode 与隔离 HEAD 源码）。已核验该路径属于本仓库 `tests/.tmp/` 且不是 reparse point；自动审批对递归清理返回 `blocked by policy`，故未清理。验证进程已结束，本地允许清理后仅删除这个任务目录，不将其提交或转作正式 fixture。
- 初次全量：4196 passed、1 skipped、17 failed、1 error；其中 adapter 新建带适用范围已收窄到有新轨候选的 Move，相关模块后续通过。其余 16 项在隔离的 `64642432f9d9ef928bf60fa71282b09cdde88889` HEAD 源码下逐项复现：Sequence marker 2 项、Blade 5 项、基础 Trim 6 项、Workspace commands 2 项和 Workspace viewport 1 项。主要为既有坐标/缩放断言，未扩大本任务修改这些流程；不声明全仓绿色。
- 新增覆盖三 Clip 副轨头/中/尾分别移出、Video/Audio/linked、新建提示、exact 时间、源轨清理与主轨身份、Undo/Redo、保存重开、新建区切换/取消、locked/companion collision、无目标的新轨组合拒绝、铺满窗口后的纵向滚动、失效 binding 拒绝。M23/M24 正式物理窗口人工观察仍待执行。

## 复合 Clip 收口最小人工验收（2026-09-30，待用户执行）

状态：`DEFERRED`。以下条目是 v0.5 复合 Clip（`Timeline → Track → Clip → Element`）编辑链在当前代码态下**仍缺**的正式 Windows 物理 console 证据。已由用户确认的主轨标识、磁性删除/下游位移、清空轨道、Mute/Solo 持久化、拖动体验与 Undo/Redo 等条目保持有效（见上文 `C-MT-01`–`C-MT-06` 与 `2026-09-26-clear-tracks-sequential-append.md`），**不要求重做**。完整 `python -m pytest`（含 offscreen UI）已通过，但 offscreen 结果不替代本清单。

前置与素材：

- 本地 Windows 物理 console，已安装 `.[desktop-preview]`（PySide6）；物理声音与音频设备单独登记为延期，不属于本清单。
- 建议素材：`tests/fixtures/media/av_multistream.mp4`（2 Video + 2 Audio，便于逐流 In/Out）；工程帧率保持默认 `30/1`。
- 参考已保存工程：`test/测试用/test02.movix`（schema v0.5，一条 MEDIA 轨 `M1`，一个 Clip，video + audio 两个 Element，二者 `clip_range`/`source_range` duration 均为 `12/30` 秒，video `conform=nearest_frame`）。
- 正式命令：`movix`、`movix PATH_TO_PROJECT`、`movix --debug`。请尽量在一次会话内完成全部条目，减少重复操作。

| # | 动作 | 预期可见结果 | 证据边界 |
| --- | --- | --- | --- |
| C-CC-01 | 加载素材，在正式 Source patch 区切换“当前查看”的音频流 | 查看流与参与放置集合相互独立：切换查看流不改变已勾选的参与集合 | 交互与状态独立 |
| C-CC-02 | 为不同音频流设置各自的 In/Out，再拖入/Append 到 Timeline | 只出现**一张卡**（多 Element），卡内按稳定顺序显示多个 Audio Element 的多 lane waveform；不产生第二条音频轨或第二张卡 | 单卡与多音频 lane |
| C-CC-03 | 在单卡上 Trim 左右边缘；在卡内执行 Split/Blade | 两侧结果仍是各自的多 Element Clip，精确时间与 source 映射一致，不出现空 Clip 或零长 Element | Trim/Split 与范围正确 |
| C-CC-04 | 右键单卡 → 分离指定的一个 Audio Element（部分 Detach） | 原卡保留原 Clip ID、原公共范围与剩余元素；被拆元素在源轨正下方新兼容轨成为新 Clip；两卡可独立移动/Trim/删除 | 部分 Detach 与新轨 |
| C-CC-05 | 对 C-CC-02/C-CC-03/C-CC-04 逐步 Undo、Redo | 每次 Undo 精确恢复（含新轨），Redo 复现相同 identity 与范围；一次操作只产生一个 history entry | 单事务与 identity |
| C-CC-06 | 编辑/分离后放大观察影片带与各 lane waveform | filmstrip 与每个 Element 的 waveform 仍对应各自源区间，不出现旧图像/峰值贴到新位置或 lane 错位 | 视觉不错贴 |
| C-CC-07 | Save（含 Save As）→ 关闭标签/工程 → 重开同一 `.movix` | 单卡/多 Element、Track/Clip/Element ID、范围、primary 与 dirty 状态正确；无 schema 报错 | Save/Reopen 持久化 |
| C-CC-08 | 以 `movix --debug` 重复 C-CC-02 与 C-CC-04 | Diagnostics 结构化事件完整，控制台无 traceback | 正式入口与日志 |

已登记延期（不在本清单，也不作为 Timeline 编辑链未完成的同义条件）：

- Preview“音频输出设备不可用”与物理声音验收：用户明确暂不排查，单独延期。
- 真实 DPI/多显示器、RHI/backend/device、native dialog、窗口生命周期与完整 Preview/Export 等价：按既有边界延期。

精确有理数时长（例如 `12/30` 秒）由自动测试与保存工程逐值核验；本清单只要求交互与显示正确，不要求用户肉眼对不足半秒素材数帧。

## M25 聚焦复验：逐轨磁性开关 session-only 与 Save/Close/Reopen（待执行）

状态：`DEFERRED`。本轮自动证据为 `tests/ui/test_qt_main_track_magnetic_semantic.py::test_semantic_magnetic_toggle_resets_on_save_close_reopen`（真实 Workspace 语义 Driver：打开多 MEDIA Track 工程、真实轨头按钮关闭副轨磁性、断言 Project/history/dirty/revision 不变、Save 后真实关闭标签并重开同一 `.movix`、断言该副轨磁性恢复默认开启且其余工程内容一致）。offscreen/QTest 结果只作自动回归，不替代本清单。

前置：本地物理 Windows console、正式 `movix PATH_TO_PROJECT`；工程含主 MEDIA 轨 `V1` 与至少一条副 MEDIA 轨 `V2`（可含音频/字幕轨）。

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| M25a | 打开含多个 MEDIA Track 的工程，点击副轨 `V2` 轨头的磁铁按钮关闭其磁性 | `V2` 磁铁按钮变为未高亮；主轨 `V1` 与其他 MEDIA 轨按钮保持各自状态不受影响 | 按钮位置不与其他轨头控件重叠 |
| M25b | 观察窗口标题/状态栏与 `Ctrl+Z` | 不产生 dirty（无未保存标记）、不产生 history entry、revision 不变；Project 内容不变 | 撤销栈不出现开关事务 |
| M25c | Save（或 Save As）→ 用真实标签关闭按钮关闭该标签 → 重新打开同一 `.movix` | 重新打开后 `V2` 磁铁按钮恢复默认高亮（开启）；主轨标识、轨道集合/顺序、Clip/Element 时间与内容与保存前一致 | 无 schema 报错；控制台无 traceback |
| M25d | `movix --debug` 重复 M25a–M25c | Diagnostics 无 traceback；开关状态不进入 Project/schema/history | 正式入口无异常 |

证据边界：本条目只验证逐轨磁性开关的 session-only 与 Save/Close/Reopen 行为；物理鼠标、DPI/RHI/backend/device、native dialog、窗口生命周期与完整产品验收仍按既有边界延期。


## Clip Move / Media Drop 统一自由拖动与落点框（2026-10-04，待人工复验）

状态：`DEFERRED`，本次未取得正式物理 Windows GUI 证据，不扩大既有 PASS 范围。
自动回归入口：`tests/ui/test_qt_main_track_magnetic_semantic.py`、
`tests/ui/test_qt_cross_track_move_semantic.py`、
`tests/ui/test_qt_media_panel_drop_semantic.py`、
`tests/ui/test_qt_timeline_hit_and_wheel_regressions.py`。

前置：本地 Windows 物理 console、可用 PySide6/RHI；从正式命令
`movix tests/fixtures/media/linked_av_project.movix.json` 打开工程。
fixture 中已存在本地素材时保留用户数据；无需素材可解码即可检查 Clip 几何。
以下检查同时覆盖累计待验的同轨/跨轨磁性、磁性关闭碰撞、取消与新轨移动范围：

1. 磁性开启，在 Clip 主体按住拖动，缓慢左右上下移动、穿过相邻 Clip 及跨轨。
   手持卡片连续跟随指针；另一个透明高亮方框停在合法最终槽位，目标轨内容让位；
   同轨重排时方框反映源区间压缩后的最终位置。松手后 Clip 与方框一致。
2. Undo 后重复拖动并按 Esc：工程原布局恢复，方框、手持卡片及让位反馈全部清除。
3. 关闭目标轨磁性，在空隙放置，开启 Snap 后靠近边缘再拖离：手持卡片保持连续，
   方框按精确帧时间/Snap 变化。拖入碰撞或锁定轨时无合法框、有拒绝反馈；
   松手零工程副作用。再移回合法区应恢复方框。
4. Clip 左缘拖至 0 秒后，鼠标仍在真实画布内继续向左：手持卡片和合法框均停在
   0，松手落在 0。再拖至轨道集合下方新建带：手持卡片连续移动，框停在实际新轨位置。松手新建一次轨道并移动；一次 Undo 完整恢复。
5. 多选连续 Clip 后同轨/跨轨拖动，每个被操作 Clip 有最终落点框；
   切标签/关闭或取消后不残留。检查窗口裁剪、缩放/滚动后的框对齐、静态文字与表格线。

6. 从 Media Panel 按住素材进入已有轨道，在 Clip 中部缓慢左右上下移动：
   素材卡片连续跟手，独立方框按磁性边界/顺序追加显示；松手后新增 Clip 对齐方框，
   一次 Undo 恢复。重复并按 Esc，卡片、框和让位反馈全部清除。
7. 新建空工程并导入素材，拖到画布非零时间：卡片跟手，框位于 0 秒/首轨顶部；
   松手建立首轨并从 0 秒落卡。已有轨时拖入新建带，卡片跟手，框标实际新增槽位。
8. 素材拖入锁轨或关闭磁性后的碰撞区：显示拒绝卡片，无合法落点框；松手零副作用。
   拖出画布、再进入、滚动/缩放后核对卡片和框坐标及释放/取消清理。

检查控制台无 traceback、释放不跳到不同于方框的位置。offscreen/QTest 只作自动回归，
不替代物理鼠标、hover/焦点、DPI、正式窗口/RHI 或完整 Timeline 产品验收。


### 累计待验收：共享磁性拖动补充（2026-10-04，DEFERRED）

正式入口 `movix` 或 `movix tests/fixtures/media/linked_av_project.movix.json`；要求本地 Windows 物理 console 与真实可见 Qt 窗口。使用已加载或手动指定主轨的工程，准备主/副 MEDIA 轨均开启磁性且 `A gap B`，另一轨可有 sync-locked Clip 横跨落点。

1. 从 Media Panel 拖 C 到主轨与副轨的 gap，观察手持卡片自由移动、落点框及真实尾部让位；释放应为 `A C B`，另一轨保持原时间，Undo 一次完整恢复。
2. 从 Timeline 另一磁性轨拖 C 到相同落点，应产生相同目标排列，源轨移走位置闭合；关闭源轨磁性后重复，源轨保留空隙。
3. 将素材/Clip 卡片向左拖过 0，卡片停在 0，落点框不为负，释放后落位 0；在新建轨道区域重复素材拖入。
4. 关闭目标磁性，重叠处应拒绝；锁定轨应拒绝；Esc/离开/取消无历史或 dirty 变化。观察滚动、缩放、框线、动画与控制台 traceback。

上述为待执行人工步骤；offscreen 自动回归不替代正式 GUI 证据。不保存任务 fixture 的人工更改。
