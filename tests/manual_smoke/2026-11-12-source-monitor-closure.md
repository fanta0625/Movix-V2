# Source Monitor 产品工作流闭环验收记录（2026-11-12）

范围：把已接线的 Source Monitor 用户流程收口为一个可验收的产品结果，并补齐三项
确实缺失/未接线的行为。owner 与路径不变（`SourcePlaybackCoordinator`、
`SourceRangeSession`、`TargetPatchSession`、唯一 `PlaybackExclusionArbiter`、唯一
`QtAudioDeviceAdapter`、既有 Append/Insert/Overwrite admission 与单事务）；未新增第二源
预览路径、第二播放 coordinator、第二音频设备 owner、Project schema、公共 API 或兼容路线。
契约与边界见 [Workspace Lifecycle §28.22](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。

## 1. 审计结论（区分状态）

| 能力 | 本轮前状态 | 本轮处置 |
| --- | --- | --- |
| 正式布局、状态投影、素材名称/时长、Play/Pause/Stop/seek/逐帧 | 已实现已接线（§28.20） | 复用，未改 |
| Mark In/Out、Clear In/Out/Range、session-only 范围 | 已实现已接线（§28.20） | 复用，未改 |
| Append/Insert/Overwrite（单事务/单 history/零副作用） | 已实现已接线（§28.6–§28.11） | 复用，未改 |
| 失败状态可见 Retry、Source/Program 互斥、切标签/换素材/关标签释放、stale 隔离 | 已实现已接线（§28.20/§28.21） | 复用，未改 |
| 返回 Program 恢复原播放意图（`PM-REQ-009A`） | 已实现已接线（§28.20） | 复用，未改 |
| 位置与范围的关系读数（`PM-REQ-042`） | 确实缺失 | 本轮补齐（面板文案，`SourceRange.contains`） |
| Program 记录时间读数（`PM-REQ-050`） | 确实缺失 | 本轮补齐（composition root 推送已接受位置） |
| 逐帧入口按 `can_step` 决定可用性 | 已实现但未接线（投影字段未被面板消费） | 本轮接线 |
| Save/Reopen 不持久 Source 会话范围 | 行为已正确，缺回归 | 本轮补回归 |

## 2. 自动证据（本轮实际运行）

命令前缀（任务专属临时目录）：

```powershell
$env:TMP="$PWD/tests/.tmp/source-monitor-closure/os-temp"
$env:TEMP=$env:TMP
$env:TMPDIR=$env:TMP
$env:PYTHONPYCACHEPREFIX="$PWD/tests/.tmp/source-monitor-closure/pycache"
python -m pytest <files> --basetemp=tests/.tmp/source-monitor-closure/pytest<N> -p no:cacheprovider
```

| 批次 | 文件 | 结果 |
| --- | --- | --- |
| app 领域 + Source UI 单元 + 工作流语义 | `tests/app/test_source_playback.py`、`tests/app/test_source_range.py`、`tests/app/test_record_range.py`、`tests/ui/test_source_monitor_adapter.py`、`tests/ui/test_source_monitor_panel.py`、`tests/ui/test_source_monitor_audio_semantic.py`、`tests/ui/test_source_monitor_workspace_wiring.py` | **144 passed** |
| Source 放置/三点四点 | `tests/ui/test_qt_source_timeline_append_semantic.py`、`test_qt_source_timeline_insert_semantic.py`、`test_qt_source_timeline_overwrite_semantic.py`、`test_qt_source_record_inout_semantic.py`、`test_qt_source_patch_track_target_semantic.py`、`test_qt_source_composite_creation_semantic.py`、`test_qt_source_audio_selection.py` | **65 passed** |
| Preview/播放头协作 | `tests/ui/test_qt_timeline_playhead_transport_semantic.py`、`tests/ui/test_qt_workspace_window.py` | **230 passed**（3 条既有 `QtAVPreviewController` disconnect RuntimeWarning，与本轮 diff 无关） |
| i18n/文案/命令 | `tests/ui/test_qt_translation.py`、`tests/ui/test_qt_ui_text_consistency.py`、`tests/ui/test_qt_media_panel.py`、`tests/ui/test_qt_workspace_commands.py`、`tests/ui/test_qt_preview.py` | **173 passed** |
| 完整 `tests/ui` | `python -m pytest tests/ui`（deselect 下列已登记既有失败） | **2428 passed, 1 deselected**（29 分 12 秒） |

### 2.1 本轮验证中发现的两条既有失败（与本轮 diff 无关）

两条失败都在把本轮运行时代码 `git stash` 后按同一命令复现，因此归属当前 `main`
既有代码态，不在本轮范围内修复：

1. `tests/ui/test_qt_main_track_magnetic_semantic.py::test_semantic_magnetic_cross_track_escape_cancel_has_no_side_effect`
   —— 跨轨拖动下按 Escape 取消后，被推开的卡片 x 坐标停在 `614.175` 而非 `700.0`，
   即磁性让位预演未被还原。
2. `tests/ui/test_qt_monitor_draft_continuous.py::test_continuous_audio_level_drag_feeds_the_shared_mix`
   —— 连续音量拖动只产生 2 个与草稿逐值匹配的共享 mix 请求（断言要求 ≥3）。

**2026-11-13 勘误（归因与处理，保留上方原始数字与本轮结论）**：第 1 条的
“让位预演未被还原”表述不准确。让位预演是 presentation-only 状态，在 Escape 处理器内
只清 Python 侧候选，QML 的 `cardMovePreview` 要到下一次投影发布才清空（
`src/movix/ui/qt/_timeline_quick_adapter.py` 的非媒体路径只有投影发布这一处清空，
`_publish_card_move_preview` 只由媒体拖放路径调用）。同机探针实测：Escape 后同步读到
`618.7`（160 ms 让位动画中途），再驱动一个事件循环 turn 即 `{}` 且 `x == 700.0` 精确还原、
Project/history/dirty 均未变，三次重复的恢复延迟为 28.0–35.7 ms；即真实缺陷是
“同步断言早于异步投影最终恢复”，而非产品不还原。该断言已改用本文件已有的有界等待
（`_wait_for_card_x`）并保留最终精确复位与零副作用断言。这不排除交互层的其它问题，
只说明本条不是“预演不还原”的产品缺陷。第 2 条经由解码端口（`AudioDecoderPort`）逐请求观测确认：
每个新填充的音频段携带的都是填充时刻的草稿增益（9/9 逐值相等），因此同样是测试采样方式
而非产品缺陷；该用现已改为在解码端口冻结按住期间的请求，对窗口内每个请求逐一断言
（无草稿请求按契约等于已接受电平，≥3 请求 / ≥3 不同草稿值 / 相邻 ID 严格递增）。“持续拖动
期间仍在更新”另改由 owner 入口 `AVPreviewCoordinator.set_monitor_draft` 的草稿接受事件
（时刻 + 增量）断言：旧 `last-change → 测试观测` 时间差门槛被删除而不是放宽，且不施加任何
墙钟时限，因此不构成产品时序或性能结论。详见
[2026-11-13 基础手动闭环验收快照](2026-11-13-manual-editing-baseline.md) §4 F3、§5.2、§5.3。

`git diff --check` 通过。

新增/扩展的针对性断言：

- `tests/ui/test_source_monitor_panel.py`
  - `test_source_monitor_panel_keeps_the_position_range_relation_visible`：范围建立后，
    位置在 `[In, Out)` 内/外分别给出对应读数；越界 seek 不改范围；Clear Range 后回到未设置
    且不再显示关系。
  - `test_source_monitor_panel_step_buttons_follow_the_frames_verdict`：非 audio-only 但
    `can_step=False` 的源禁用 Prev/Next 并给出可解释 tooltip。
  - `test_source_monitor_panel_presents_the_program_record_time`：读数随推送值更新、
    卸载素材后隐藏。
  - `test_source_monitor_panel_zh_cn_translation`：新增 4 条中文文案（关系 2 条、记录点 1 条）
    与既有断言同路径通过。
- `tests/ui/test_source_monitor_workspace_wiring.py`
  - `test_source_transfer_summary_presents_the_program_record_time`：真实 Program seek 后
    Source 面板记录时间跟随更新，Project/revision/dirty 与 Source 会话范围逐项不变。
  - `test_source_range_stays_session_only_across_save_and_reopen`：Mark In/Out 零
    dirty/revision/history；一次 Append = 一次 history = 一次事务；Save 后重开工程里
    Clip 拥有被消费的 `source_range`，而重开标签的 Source Monitor 从无范围开始。

i18n：`i18n/movix_zh_CN.ts` 的 `SourceMonitorPanel` 新增 5 条（含可访问名），
`pyside6-lrelease` 重建 `src/movix/ui/qt/resources/translations/movix_zh_CN.qm`
（2379 条，0 unfinished）；`tests/ui/test_qt_ui_text_consistency.py` 的
`(context, source)` 可达性与 `.qm`/`.ts` 一致性门通过。

## 3. 真实窗口（`QT_QPA_PLATFORM=windows`）

```powershell
$env:QT_QPA_PLATFORM="windows"
python -m pytest tests/ui/test_source_monitor_panel.py tests/ui/test_source_monitor_workspace_wiring.py
```

结果：`49 passed, 1 failed`。失败项是
`test_q1a_viewed_stream_retargets_source_edit_target` 在真实窗口下无法打开
`QComboBox` 原生弹层（`viewed audio stream selector popup did not open`），该用例在
offscreen 下通过。结论限定为“当前 SSH 会话无法驱动该原生弹层”，不推广为产品缺陷，
也不以 offscreen 结果冒充真实窗口体验。该项列入 §5 的人工复验清单。

## 4. 正式入口 smoke

1. `tools/windows_ssh_ui_regression/run.ps1`（正式 `movix.exe` + 真实桌面 UIA）：
   运行到启动阶段（`runtime.json` 记录 launcher pid，`movix.stdout.txt` /
   `movix.stderr.txt` 为空）后，UIA 未能在 `150 s` 内发现产品窗口，未生成
   `report.json`；控制器清理阶段因该进程仍占用 run-local `movix.exe` 而报
   `PermissionDenied`。已停止自己启动的进程并删除该 run 目录
   （`tests/.tmp/windows-ssh-ui-20261112T133632Z-58a558de`）。因此**没有**可得出的
   正式入口 UIA 证据。
2. 以正式入口代码路径做有界启动（同一 `movix.application_entry:main`，不使用 tests/
   examples 窗口）：

   ```powershell
   python -c "import sys; from movix.application_entry import main; sys.argv=['movix', r'tests/fixtures/media/linked_av_project.movix.json']; main()"
   ```

   结果：进程在 25 s 外部超时前持续运行（`exit=124`），stdout 为空，stderr 只有既有
   良性 FFmpeg 提示（`UDTA parsing failed retrying raw`），无 traceback。证据边界：这
   只证明正式入口接受该工程并完成启动且无异常输出；**没有**证明可见窗口内容、交互或
   干净退出（本次为外部超时终止）。

## 5. 累计人工复验清单（`DEFERRED`，需本地物理 Windows console）

前置：本地物理 console、解锁桌面、真实音箱/耳机、系统 locale 任意；命令：

```powershell
movix tests\fixtures\media\linked_av_project.movix.json
```

| # | 能力 | 精确步骤 | 预期可见结果 |
| --- | --- | --- | --- |
| 1 | 布局与投影 | Media Panel 双击一个含视频+音频的素材 | Source 面板显示素材名、时长、`00:00.x / 00:0y.x` 时间码、媒体 badge；无 `Unverified` 时不应出现伪失败 |
| 2 | 播放/暂停/停止 | 依次 Play → Pause → Stop | 播放时画面与时间码推进并有声音；Pause 冻结在最近位置；Stop 回到起点、保持暂停、无残音 |
| 3 | seek 与逐帧 | 拖动进度条、方向键逐帧、Next/Prev 到末帧 | 拖动静音、松手停在新位置；逐帧逐帧前进；末帧 Next 进入 `Source End` 且不伪造画面 |
| 4 | Mark In/Out | Mark In → 向后几帧 → Mark Out | 范围读数显示 In/Out/时长，并显示“当前位置在范围外”（恰在出点）；范围内 seek 后显示“当前位置在范围内” |
| 5 | Clear 端点 | Clear In → Clear Out → Clear Range | 只重置对应端点、另一端与位置不变；Clear Range 回到 `Range: Unset` 且不再显示位置关系 |
| 6 | 记录时间 | 在 Timeline 标尺上点击/拖动播放头 | Source 面板 `Record at` 随 Program 播放头连续更新；Source 播放/暂停不改它 |
| 7 | Append | 设 In/Out → Append | 视图回到 Program，Timeline 多一个 Clip，Undo 一次即撤回 |
| 8 | Insert / Overwrite | 设 Record In/Out 后 Insert、Overwrite | 插入在 Record In、Overwrite 的替换范围与读数一致；各一次 Undo |
| 9 | 失败与 Retry | 播放中把媒体文件改名/移走 → Retry | badge 变为离线、播放被禁用、Retry 可见；恢复文件后 Retry 回到正常态且不 dirty |
| 10 | 互斥与返回 | Program 播放中打开 Source 并 Play → 切回 Program | 同时只有一处发声；切回后 Program 恢复原播放意图、位置不变 |
| 11 | 切标签/换素材/关标签 | 两个标签各开不同素材，来回切换并关闭其中一个 | 后台标签立即停声暂停；切回保持暂停；迟到帧/声音/错误不进入当前标签；关闭后无残留声音 |
| 12 | 原生弹层与 DPI | 打开音频流选择弹层；移动窗口到不同 DPI 显示器 | 弹层可开可选项、缩放后控件不被裁剪（本轮真实窗口回归未能覆盖） |

## 6. 未覆盖 / 剩余风险

- 物理 console 的鼠标/hover/焦点、原生弹层、DPI/RHI、真实音箱体验仍 `DEFERRED`；
  offscreen 与 `QT_QPA_PLATFORM=windows` 结果都不替代上表。
- 正式入口 UIA smoke 未取得 `VERIFIED`（§4.1），需要本地 console 或可用的交互式 UIA 会话。
- 本轮未实现（既有产品缺口，非本轮引入）：Source/Program 时间码 `HH:MM:SS:FF`
  帧字段读数与位置输入（`PM-REQ-051`/`052`/`055`/`057`/`058`）、内嵌 timecode
  metadata 附加读数（`PM-REQ-052` 的可选分支）、Source 范围条在进度条上的可视化
  （当前用文字读数 + 位置关系表达）。
