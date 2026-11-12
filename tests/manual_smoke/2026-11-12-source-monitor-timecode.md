# Program timecode 读数与位置输入验收记录（2026-11-12）

范围：补齐 `PM-REQ-051`/`052`/`054`/`055`/`057`/`058` 的可观察行为。owner 与路径不变
（唯一 `AVPreviewCoordinator`/`_WorkspacePreviewRuntime` Program transport、
`SourcePlaybackCoordinator`/`SourceRangeSession`、唯一 `PlaybackExclusionArbiter`、既有
`seek_requested` → `_dispatch_preview_seek` 链路）；新增的只有私有 timecode owner
`movix.ui._timecode`、Program Monitor 的位置输入控件与其反馈标签。未新增第二 transport、
第二 timecode formatter、第二 seek coordinator、第二快捷键路由、Project schema、公共 API、
依赖或兼容路线。契约见
[Workspace Lifecycle §28.23](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md)。

## 1. 审计结论（区分状态）

| 能力 | 本轮前状态 | 本轮处置 |
| --- | --- | --- |
| Program 位置读数（`PM-REQ-051`） | 已实现但格式为 `MM:SS.mmm`，不满足帧字段 | 改为 `HH:MM:SS:FF`，由当前 edit rate 驱动 |
| Program 位置输入（`PM-REQ-054`/`055`/`057`） | 确实缺失（只有 playhead slider 与拖动） | 本轮补齐，复用既有 seek intent |
| Source 主读数（`PM-REQ-052` 主句） | 已实现已接线（精确 source presentation time） | 复用，未改语义 |
| Source 媒体内嵌 timecode metadata 附加读数（`PM-REQ-052` 可选分支） | 确实缺失，且无 Accepted Contract 与观察面 | **未实现**，见 §5 |
| Source 面板 Program 记录时间格式（`PM-REQ-050` + `051`） | 已接线但用 source presentation 毫秒格式 | 改为同一 `HH:MM:SS:FF`，rate 由 Project 推送 |
| edit rate 驱动（`PM-REQ-058`） | 显示侧为毫秒，无帧常量问题；`_seek` 有 30/1 兜底 | 显示/输入全部由 `FrameRate` 驱动；兜底保留并记录 |

## 2. 实现要点

```text
ReferencePreviewPanel._playhead_label  <- _format_timecode(accepted position, edit rate)
ReferencePreviewPanel._timecode_field  -> _parse_timecode(text, edit rate) -> seek_requested
SourceMonitorPanel._record_time_label  <- _format_timecode(Program position, edit rate)
```

- **唯一 formatter/parser**：`movix.ui._timecode`。帧字段 = 当前 edit rate 的帧计数
  （`Time.frames(n, rate)` 与标签逐值往返）；秒字段 = 当前 rate 的最小整数秒栅格
  （`30`/`30/1`、`30000/1001`，`24`/`24000/1001`，`60`/`60000/1001`），即分数帧率的
  标准 non-drop 标注。输入接受 `HH:MM:SS:FF`、`MM:SS:FF`、`SS:FF`。
- **拒绝是闭集 token**：`invalid_text`、`frame_out_of_range`、`field_out_of_range`、
  `out_of_range`（格式 24 小时上界）、`not_exact`（防御性：不在当前帧网格）、
  `drop_frame_unsupported`（`;` 标注）。面板把 token 映射为既有 i18n 文案。
- **Enter 是唯一提交边界**：编辑、选择、光标移动、失焦、切标签都不 emit intent；Escape
  丢弃候选。未提交文本按标签保留（`PM-REQ-053`/`057`），因此切标签不会在后台标签里
  产生一次 seek。
- **负值**：按 `PM-REQ-055` 规范到 `0` 并显示可见反馈。
- **超 EOS**：合法标签仍走既有 Program seek；协调器的既有对齐/clamp 让位置停在 EOS，
  读数显示已接受位置，不扩展节目或 Export（`PM-REQ-054`/`069`）。
- **快捷键归属**：输入框是普通 `QLineEdit`，既有 `_focus_scope` 把焦点升为
  `FocusScope.TEXT_INPUT`，`PLAYBACK_TOGGLE` 等 `Preview` 命令在编辑期不可用并报告
  `TEXT_INPUT_ACTIVE`；空格/方向键/Ctrl+A 留给文本。
- **布局**：输入框在既有 transport 行内、固定行高，QSS 规则
  `QLineEdit#movix-preview-timecode-input` 与 `QLabel#movix-preview-timecode-feedback`
  沿用 theme token；窄面板时与读数一起进入既有 compact 折行，不抬高最小窗口尺寸。

## 3. 自动证据（本轮实际运行）

命令前缀（任务专属临时目录）：

```powershell
$env:TMP="$PWD/tests/.tmp/source-timecode-input/os-temp"
$env:TEMP=$env:TMP
$env:TMPDIR=$env:TMP
$env:PYTHONPYCACHEPREFIX="$PWD/tests/.tmp/source-timecode-input/pycache"
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest <files> --basetemp=tests/.tmp/source-timecode-input/pytest<N> -p no:cacheprovider
```

| 批次 | 文件 | 结果 |
| --- | --- | --- |
| formatter/parser 纯值 | `tests/ui/test_timecode.py` | **56 passed** |
| Program Monitor 面板 + 位置输入 | `tests/ui/test_qt_preview_timecode.py` | **15 passed** |
| 真实 Workspace 语义 | `tests/ui/test_qt_program_timecode_semantic.py` | **7 passed** |
| Source 面板 / 适配器 / wiring / 音频 / 领域 + 翻译 + 纯值 | `test_source_monitor_panel.py`、`test_source_monitor_adapter.py`、`test_source_monitor_workspace_wiring.py`、`test_source_monitor_audio_semantic.py`、`tests/app/test_source_playback.py`、`tests/app/test_source_range.py`、`test_qt_translation.py`、`test_qt_ui_text_consistency.py`、`test_timecode.py`、`test_qt_preview_timecode.py` | **245 passed** |
| Preview / transport / 命令 | `test_qt_preview.py`、`test_qt_preview_timecode.py`、`test_qt_program_timecode_semantic.py`、`test_qt_timeline_playhead_transport_semantic.py`、`test_qt_workspace_commands.py` | **160 passed**（3 条既有 `QtAVPreviewController` disconnect `RuntimeWarning`，与本轮 diff 无关） |
| 布局 / 主题 / 功能库 | `test_qt_workspace_layout_geometry.py`、`test_qt_semantic_theme.py`、`test_qt_workspace_library.py`、`test_qt_workspace_library_add_semantic.py` | **62 passed** |
| 像素回归（返修） | `test_qt_frame_size_pixels.py`、`test_qt_real_media.py` | **57 passed** |
| 完整 `tests/ui` | `python -m pytest tests/ui`（deselect 两条已登记既有失败） | **2505 passed, 1 failed, 2 deselected**（失败为既有媒体时序用例，见 §3.2） |
| 非 UI 全量 | `python -m pytest tests --ignore=tests/ui` | **4760 passed, 6 skipped** |

### 3.1 本轮修复的两处验证缺口（非产品行为放宽）

1. `tests/ui/test_qt_frame_size_pixels.py::test_rotated_fill_covers_every_canvas_corner_in_preview_and_export`
   的等待条件只看“四角非黑”，而 fixture 每整秒有一帧白光，因此可能把上一 demand 的画面
   当成已接受结果（加入位置输入后多了一次布局/呈现延迟才暴露）。现改为同时要求已接受
   画面 `request.timeline_time == _SOLID_TIME`；产品行为未变。
2. `tests/ui/test_qt_preview.py::test_reference_panel_reuses_av_frame_pixmaps_across_state_updates`
   原先断言 resize 只发生一次显示端重投影。transport 行现在可能因宽度在 compact 与单行
   之间切换，resize 会多一次投影；断言改为“resize 之后与后续状态更新相对计数”，仍严格
   证明每个已接受帧只做一次源转换、状态更新不重复重投影。

### 3.2 完整 `tests/ui` 与遗留失败

首轮完整运行（`--deselect` 两条已登记既有失败）为 `10 failed, 2494 passed`。其中 9 条由
本轮输入框的 QSS `min-height: 26px` 使控件高出 transport 行 2 像素引起（
`test_qt_workspace_layout_geometry` 8 条与功能库几何用例的级联），已通过专用 QSS 规则
（`min-height/max-height: 18px` + 固定行高）修好，两个文件复跑 62 passed。

末轮完整运行（同一 deselect）为 **`1 failed, 2505 passed, 2 deselected`（29 分 09 秒）**，
唯一失败是既有的
`tests/ui/test_qt_real_media.py::test_a_late_outcome_of_a_refreshed_demand_cannot_reach_the_owner`。
该用例只构造 `PyAVVideoDecoderAdapter` 并注入迟到 outcome，不经过本轮的读数/输入/面板代码；
把本轮 `preview_panel.py` 换回 `HEAD` 后同一环境**连续 5 次全部失败**（每次 17 s 超时），
因此归属当前 `main` 的既有媒体解码时序问题，不在本轮范围。除此之外完整 `tests/ui`
无回归，非 UI 套件（`tests` 去掉 `tests/ui`）为 `4760 passed, 6 skipped`（2 分 39 秒）。

## 4. 正式入口 smoke

```powershell
movix "test/测试用/test02.movix"
```

当前会话为 SSH 环境：正式 `movix` 可见窗口、物理鼠标/焦点/IME、DPI、native 弹层与真实
timecode 视觉体验均 `DEFERRED`（见 §5），不得用 offscreen 结果替代。自动证据使用真实
`WorkspaceWindow` + `WorkspaceDriver` + `QTest` 键鼠 intent，覆盖下述清单的可自动断言部分。

## 5. 累计人工复验清单（`DEFERRED`，需本地物理 Windows console）

前置：本地物理 console、解锁桌面；命令 `movix "test/测试用/test02.movix"`。

| # | 能力 | 精确步骤 | 预期可见结果 |
| --- | --- | --- | --- |
| 1 | Program 读数 | 打开工程，观察 transport 右侧 | 显示 `HH:MM:SS:FF / HH:MM:SS:FF`，帧字段随工程 edit rate 变化（test02 与 30/1 工程不同） |
| 2 | 播放/暂停/seek/逐帧同步 | Play → Pause → 拖动 playhead → 逐帧按钮 | 读数始终等于已接受 Program 位置；EOS 显示 `...:29`/`...:00` 与工程时长一致，无跳变或旧读数回闪 |
| 3 | 编辑期不触发跳转 | 点入输入框，输入 `00:00:1`，移动光标、选中文本、按空格/方向键 | 画面与读数不移动、不开始播放；文本、选择与光标保持用户输入 |
| 4 | 提交合法位置 | 输入 `00:00:05:12` 后按 Enter | 只跳转一次到该帧；输入框清空、无错误提示；Timeline 播放头同步 |
| 5 | 非法输入 | 输入 `00:00:00:99`（低帧率工程）后按 Enter | 位置不变、文本保留、下方显示帧字段范围提示；修正后按 Enter 正常跳转 |
| 6 | 负值 | 输入 `-00:00:01:00` 后按 Enter | 位置规范到 `00:00:00:00` 并显示“负位置会规范到节目起点”类提示 |
| 7 | 超 EOS | 输入远大于节目长度的合法标签后按 Enter | 位置停在工程 EOS，读数显示 EOS，不扩展节目 |
| 8 | drop-frame / 其他格式 | 输入 `00;00;01;00`、`not a timecode` | 明确拒绝提示，位置不变；`;` 提示丢帧时间码尚不支持 |
| 9 | Source/Program 不混淆 | 打开 Source（Media Panel 双击），观察两个读数 | Source 位置为 `MM:SS.mmm / duration` 精确呈现时间；`Record at` 为 Program 的 `HH:MM:SS:FF`；两者互不覆盖 |
| 10 | 媒体 timecode metadata | 用带内嵌 timecode 的素材打开 Source | 本轮**预期无**附加 timecode 读数（见 §6），但绝不显示伪造 timecode；逻辑 source 位置照常精确显示 |
| 11 | 切标签/返回 | 在两个标签各输入未提交文本并切换、回到 Program、关闭其中一个 | 每个标签保留自己的文本与读数；切标签不产生 seek；关闭标签后另一标签读数不受影响 |
| 12 | 焦点与 DPI | 在不同 DPI 显示器间移动窗口，检查输入框与读数 | 控件不被裁剪、不撑高 transport；输入框可聚焦、可全选、可 IME 输入 |
| 13 | 控制台 | 全程观察 stdout/stderr | 无 traceback（既有 FFmpeg `UDTA parsing failed retrying raw` 类良性提示除外） |

## 6. 未覆盖 / 剩余风险

- **媒体内嵌 timecode metadata 附加读数未实现**（`PM-REQ-052` 的可选分支）。原因：当前
  公开观察面（`MediaProbe`/`ProbedVideoStream`/`AssetObservedMedia`）不携带容器/Stream 的
  timecode tag，且没有 Accepted Contract 规定读取、失效、presentation offset 组合与呈现
  规则；补齐需要新增公开 media 观察 API（本任务明确禁止）。因此产品只显示逻辑 source
  position，不伪造 timecode。下一步若要做，需要先落一条 Accepted Contract（观察面字段、
  与 presentation offset 的关系、缺失/非法时的呈现）再实施。
- **drop-frame 标注未实现**：`;` 输入被结构化拒绝，显示侧是标准 non-drop 标注。未来若
  Product/Contract 定义 drop-frame，扩展点在 `movix.ui._timecode`（label rate + 解析规则），
  逻辑位置仍是同一个 `Time`。
- `_WorkspacePreviewRuntime._seek` 在“本标签从未配置过节目”时仍以 `FrameRate(30, 1)` 兜底
  对齐；该路径不参与读数/解析（面板在无 rate 时禁用输入），保留并记录。
- 物理窗口的焦点/hover/IME、DPI、native 弹层、真实 timecode 视觉体验与性能仍
  `DEFERRED`；offscreen 与 `QT_QPA_PLATFORM=windows` 结果都不替代上表的人工观察。
