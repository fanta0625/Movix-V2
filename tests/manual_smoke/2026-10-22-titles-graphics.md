# 2026-10-22 Titles / Graphics 首次 P1 验收记录

本记录只登记本批实际执行的自动证据与其边界。正式物理 Windows GUI、DPI、native dialog、声音、严格 present 与性能**没有**被执行，也不得由本记录推出。

§1 与 §2b–§2d 是按批次追加的**历史**记录（含当时未修复的现状描述）；当前关闭结论与最终验证状态见文末 **§2e** 与 **§4**，历史段落不再回写。

## 1. 本批实际验收的用户流程（无 UI 部分）

| 步骤 | 证据 |
| --- | --- |
| 建立 Title/Graphics Track 并写入 Title / Lower Third / Graphic | `tests/core/test_graphics_model.py`、`tests/editing/test_graphics_edits.py`（`AddGraphicsTrackEdit` 一个事务、undo 恢复语义快照 sha） |
| 修改文字/样式/背景/位置与 Fade | `SetGraphicsObjectEdit` / `SetGraphicsFadeEdit`；`test_text_style_and_background_update_is_one_transaction`、`test_set_and_clear_fade_is_reversible` |
| Timeline 语义的 move / trim / split / delete / duplicate | `MoveGraphicsObjectEdit`、`TrimGraphicsObjectStartEdit`/`End`、`SplitGraphicsObjectEdit`、`DuplicateGraphicsObjectEdit`、`RemoveGraphicsObjectsEdit`；含 identity、重叠拒绝、Fade 容量拒绝、split 落入 Fade 窗口拒绝 |
| Undo / Redo / dirty / revision | `test_undo_redo_replays_graphics_transactions_exactly`、`test_add_graphics_track_is_one_reversible_transaction`（revision +1，undo 后语义快照返回基线） |
| Save / Reopen（Project JSON v0.12 round-trip） | `test_project_json_round_trip_preserves_every_graphics_field`（含语义快照 sha 相等） |
| Program 节目层：多轨叠放 / 边界 / GAP / EOS / 逐帧 Fade / 与 Caption 共存 | `tests/program/test_program_graphics.py`（6 个用例） |
| 共享渲染：中文英文多行、行距/字距、描边/阴影、rectangle/ellipse/solid、alpha、缺字体/缺字形/预览替换 | `tests/media/test_graphics_rendering.py`（11 个用例，走真实 Rust `graphics::paint_rgb24` 与 `caption::paint_text_block`） |
| Burn-in 字体阻塞 | `movix.export._pyav_backend._paint_graphics` 对 `available`/`missing_glyphs` 的 `export_graphics_font_unavailable` 拒绝（代码路径；真实 PyAV 导出用例未在本批执行） |

## 2. 明确未执行 / DEFERRED

- Workspace（Qt）Title/Graphics Inspector 与 Timeline 图文对象 UI：**未交付**。因此“创建 → Inspector 编辑 → Timeline 拖动 → Preview 查看 → Export 验证”的 GUI 闭环在本批不可走通。
- 中文 TS/QM 新增文案：**未交付**（无新增 UI 文案）。
- Preview（Qt）图文叠加与 Restricted 警告横幅：**未接线**；`movix.media` 与 Program 层已完成，Qt 侧仍是 Caption-only 叠加。
- 真实 PyAV Export 的图文像素用例：**未执行**（backend 路径已接线并含字体阻塞，尚未跑端到端像素断言）。
- 物理 Windows GUI、混合 DPI、native dialog、物理声音、严格 present 与性能：**DEFERRED**，不得视为已验收。

## 3. 复验入口

```powershell
python -m pytest -q tests/core/test_graphics_model.py tests/editing/test_graphics_edits.py tests/program/test_program_graphics.py tests/media/test_graphics_rendering.py
```

后续 UI 批次接线后，应另建正式 `movix` 人工/自动验收记录，覆盖真实控件创建、Inspector 提交/取消、Timeline move/trim/split/duplicate、locked/stale/Escape、多标签隔离与 Save/Reopen。
## 2b. 第二批（正式入口 + Preview + 真实 Export）实际执行证据

| 项目 | 证据 |
| --- | --- |
| Graphics 命令入口 | 10 个 CommandId 进入唯一 Router（`edit.add_graphics_track` … `edit.remove_graphics_objects`），registry/状态计数测试更新后全绿 |
| Inspector 面板 | `_GraphicsPanel` 挂入 Workspace 设置面板，signals → `_dispatch_graphics` → Router；`_refresh_graphics_panel` 在项目/标签刷新时重投影 |
| Project 自带 JSON 投影 | `ProgramExecutionWindow.graphics_at`、`PreviewRequest.graphics`、`QtPreviewGraphicsPaint`（受限记录）已接线 |
| 真实 Export 像素 | `tests/export/test_graphics_export_backend.py`：8 个用例通过（矩形、控制组无图文、跨轨叠放、Fade 首/中/末帧、Title+Lower Third 文本像素、缺字体阻塞 + 显式替换恢复、active job 冻结、图文覆盖黑场帧） |
| Preview 像素 | `tests/ui/test_qt_preview_graphics_pixels.py`：2 通过（对象范围外帧与控制组逐字节相同、重访帧可复现）、2 个 `xfail`（共享阶段输出尚未进入 accepted QImage —— 已知缺陷） |
| 跨层回归 | `tests/{app,core,editing,program,media,export,ui}`：4868 passed / 5 skipped / 2 xfailed |

仍未完成：Timeline 图文矩形与鼠标 move/双边 trim；Preview 像素合成缺陷；新文案 zh_CN catalogue 条目（仓库无 `.ts` 源）。

## 2c. 第三批（Preview 像素修复 / Timeline / 中文 catalogue）

| 项目 | 证据 |
| --- | --- |
| Preview 像素修复 | 根因 `real_media._build_qt_frame` 无 Caption 时丢弃共享 graphics stage 输出；修复后 `tests/ui/test_qt_preview_graphics_pixels.py` 6/6 通过（精确 50% 叠合、范围外逐字节相同、重访可复现、Fade 首/中/末帧 ramp、Caption 共存、第二个节目时间） |
| 中文 catalogue | `i18n/movix_zh_CN.ts` 新增 `_GraphicsPanel` 44 条；`lrelease` 重建 `movix_zh_CN.qm`（1192/0 unfinished）；`tests/ui/test_qt_translation.py` 新增中文断言并通过（19 passed） |
| Timeline | 已实现 `GraphicsObjectView` 投影、leaf 矩形通道（带 `kind`）、adapter 的 kind 透传与 `graphics_object_selected`、product_shell 的 move/trim 命令分发与选择同步；`tests/ui/test_qt_timeline_graphics_semantic.py` 渲染与锁定零副作用通过，**两个真实点击/拖拽用例失败（press 未启动手势）** |
| 回归 | `tests/ui` + app/export/media/program 相关：3016 passed；已修复 `test_qml_caption_cue_payload_is_leaf_safe`（新增 kind 键），并与 `test_qt_workspace_export_runtime.py` 单独复跑 48 passed |

未完成：Timeline 图文对象真实鼠标 move/双边 trim 手势。

## 2d. 第四批（Timeline 真实手势收口）

| 项目 | 证据 |
| --- | --- |
| 根因 | 播放头竖线的命中判定早于轨道对象判定，且只把 Clip 当作"对象"：任何起始时间落在播放头 ±5px 内的图文/字幕矩形都会被播放头静默吞掉，QTest 按下永远进入 ruler/seek 分支（实测 `_ruler_navigation_time` 在该点返回非 None，`_playhead_body_hit_at` 返回 True，而行点击命中为 True）。修复后竖线在指针位于任一轨道对象矩形内时让位。 |
| 语义修正 | 图文对象无源时间窗，trim 允许向内/向外伸缩，仅在会形成空区间时拒绝（`graphics_trim_outside_object`）。 |
| 真实手势证据 | `tests/ui/test_qt_timeline_graphics_semantic.py` 13/13 通过：渲染、点击选择 + Inspector 双向同步、body move（+5 帧）、左 trim（+3 帧）、右 trim（+4 帧）、每次释放 1 个 history entry、Undo/Redo、Save/Reopen、Escape 取消零副作用、locked 拒绝、重叠拒绝、Fade 容量不足拒绝、两种 accepted density 精确帧映射、Inspector Delete 一个事务。 |
| 混合回归 | caption timeline + graphics timeline + export runtime + preview（图文/字幕） + translation + projection + app + 真实 Export：1420 passed。 |
| 全量组合（历史） | `tests/{ui,app,export,media,program,editing,core}`：4885 passed, 1 failed（`tests/export/test_pyav_export_backend.py::test_v2_unspecified_hd_runs_shared_provider_output_contract[provider1]`）。该用例单独运行（2 passed）与 `tests/export` 全目录（224 passed）下均通过，失败只在上述组合顺序中出现；当时**未定位、未关闭**，其根因与关闭证据见 §2e。 |

上一轮报告的 `test_qt_workspace_export_runtime.py` 混合失败已确认根因：它是上一批 `_pyav_backend` 缺少 `if caption is not None` 守卫导致（`paint must be a CaptionPaint`），该守卫已修复；本次在 1420 项混合组合与全量组合中均通过。

## 2e. 第五批（Export 组合失败根因定位与关闭）

### 原始现象（历史记录，未回写）

`tests/{ui,app,export,media,program,editing,core}` 组合曾报告 `4885 passed, 1 failed`，唯一失败是
`tests/export/test_pyav_export_backend.py::test_v2_unspecified_hd_runs_shared_provider_output_contract[provider1]`
（`provider = H264_MF_SOFTWARE_CANDIDATE_V1`）。同一用例单独运行与 `tests/export` 全目录均通过，原现场日志未保留。

### 根因（已定位，可复现）

1. **进程级 COM 套间状态**是根因载体。`tests/ui` 中的真实 Qt Multimedia 音频用例（套间第一次变成 STA 的位置是
   `test_qt_audio_playback.py::test_pyav_audio_worker_emits_real_bounded_pcm_and_finished`）把 pytest 主线程初始化成
   单线程套间；此后该线程上 `CoInitializeEx(NULL, COINIT_MULTITHREADED)` 返回 `RPC_E_CHANGED_MODE`（`0x80010106`）。
2. FFmpeg 的 Media Foundation H.264 编码器 `h264_mf` 不能在这样的线程上打开：
   `avcodec_open2("h264_mf", {"hw_encoding": "0", "rate_control": "quality", "quality": "70"})` 返回 `EINVAL (22)`。
3. 于是 `inspect_pyav_capability` 的最小往返探测失败并报告 `field=prepared_session` / `code=context_open_failed`，
   `export_with_pyav` 按既有契约抛出 `PROVIDER_UNAVAILABLE`（含 diagnostic）。libx264（`provider0`）不经过 Media
   Foundation，因此只有 `[provider1]` 失败。
4. 套间是**进程/线程级且时机相关**：逐用例追踪显示，主线程在 `tests/export` 模块早期仍是 STA，到
   `test_existing_target_cancel_and_media_change_never_publish_partial_output`（第 525 行）之前已重新可以承载 MTA；
   同文件后面两个 `h264_mf` 用例因此通过，只有 `[provider1]` 落在 STA 窗口内。可观测的结论是"套间随 Qt 音频相关对象的
   生命周期被释放、具体释放点由 GC 时机决定"；未逐对象验证释放者。失败与套件顺序和回收时机耦合，与编码结果、像素
   和颜色解释无关。

产品路径不含该状态：`ExportCoordinator` 把每个真实 PyAV 作业提交给自己的 `ThreadPoolExecutor`
（`thread_name_prefix="movix-export"`），新建的工作线程没有预置套间，可以承载 `h264_mf` 需要的 MTA。

### 最小复现

```powershell
python -m pytest tests/ui/test_qt_audio_playback.py tests/ui/test_qt_real_media.py tests/export/test_pyav_export_backend.py -q
```

- 修复前：`1 failed, 99 passed`，失败用例与原始报告完全相同（traceback 落在 `inspect_pyav_capability` → `PROVIDER_UNAVAILABLE`）。
- 修复后：`101 passed`（原 100 项 + 新增根因回归）。
- 另有两个独立探针直接证明机制：新建线程/仅创建 `QApplication` 时 MTA 可用且 `h264_mf` 编码成功；执行一次真实
  `QAudioSink.start()` 之后同线程 MTA 被拒且 `h264_mf` 打开失败。

### 修复边界（只修测试执行边界，不改产品语义）

| 文件 | 改动 |
| --- | --- |
| `tests/export/support.py` | 新增 `run_on_export_worker_thread(work)`：在与产品相同的 `ThreadPoolExecutor` 边界执行一次后端调用，异常原样上抛 |
| `tests/export/test_pyav_export_backend.py` | 两个 `h264_mf` 用例（含 `[provider1]`）经该边界执行；断言、容差、参数与期望值一律不变 |
| `tests/export/test_pyav_export_backend.py` | 新增长期回归 `test_h264_mf_opens_on_the_export_worker_boundary_not_on_an_sta_thread`：主动把当前线程转成 STA，断言该线程上能力探测报告 `prepared_session/context_open_failed` 且 diagnostic 含 `h264_mf`，同一 STA 期间经 worker 边界导出仍满足共享输出契约，最后归还线程状态 |

未改动产品代码、导出枚举/契约、像素与颜色路径或 provider 集合；没有新增 fallback、第二 provider、重试、固定 sleep、
skip/xfail/deselect，也没有放宽任何断言或容差。

### 关闭证据

- 最小复现（含 STA 前置）：`101 passed`。
- `tests/export` 全目录：`225 passed`。
- Rust：`cargo test` `165 passed`；`src/movix/_native.pyd` 已按当前 Rust 源码重建（`--release --bundle-dlls`）。
- 原生渲染聚焦复验：`tests/media/test_graphics_rendering.py`、`tests/media/test_caption_rendering.py` `24 passed`。
- 原失败组合顺序（`tests/ui` 先行，即原始报告的执行顺序）：`4887 passed, 5 skipped, 0 failed`（928.21s，`tests/{ui,app,export,media,program,editing,core}`）。原失败项 `[provider1]` 在组合内通过；相比原始报告，通过数 +1（新增根因回归）、失败数 −1、skip 数不变。
- 完整 `python -m pytest`（冻结代码，含 offscreen UI）：`5208 passed, 6 skipped`（934.94s）。6 项 skip 均为既有的环境/可选依赖分支（组合内 5 项 + 组合外 `tests/vectors/audio_playback/test_generate_audio_execution_candidates.py` 的 "symlink creation is not permitted in this environment"），本批未新增 skip/xfail。

## 4. 当前状态（与历史区分）

- 本批唯一未定位失败（上述 `[provider1]`）已定位并关闭，关闭结论见 §2e；§2d 中同一句“未修复、未关闭”只作为历史记录保留。
- Titles / Graphics 正式用户流程（Core→codec→editing/history→Program→共享 Rust 渲染→Preview 像素→Timeline 语义手势→Export 真实 backend→中文 catalogue）的既有证据继续有效，未被本批修改影响。
- 仍为环境 `DEFERRED`、不得视为已验证：正式物理 Windows GUI、混合 DPI、native dialog、物理声音、严格 present 与性能。
