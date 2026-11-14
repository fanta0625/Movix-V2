# 2026-11-13 基础手动闭环验收快照

本记录是**一次聚焦验证快照**：调查并核实 Movix 当前基础手动剪辑能力是否足以进入 AI 工作流
开发。它在基线 `42ef68a` 上的按领域批量执行结果与结论，**不代表全量通过**，也不代表产品、
阶段或发布门已完成。

## 1. 基线与性质

```text
branch            main（与 origin/main 同步）
HEAD              42ef68a 时间线: 收口空轨道生命周期与当前 Clip 语义
working tree      clean（无 cached diff、无未归属改动）
PySide6           6.11.1（QT_QPA_PLATFORM=offscreen）
真实媒体栈        PyAV + movix._native 可用；宿主存在默认音频输出设备
```

性质与边界：

- 只读调查 + 聚焦自动验收。除本快照与同批测试断言修正在
  §5 记录外，不改变产品行为、owner、schema 或公共 API。
- 所有 Qt 证据为 offscreen + 真实 PyAV/native 解码与真实音频输出设备；**不**等于物理窗口、
  DPI、RHI、严格 present、物理声音或性能证据。
- 除本文件记录的终端汇总与下列探针输出外**没有保留原始日志**；引用的批次结果只保留
  通过/失败计数与耗时。任何未留日志的结论都标注了证据来源（终端汇总、一次性探针、
  代码/格式探针或不适用）。
- 本文件不复制对话、任务提示词或返修提示词。

## 2. 实际命令与批次结果

每批均按 AGENTS.md 重定向进程级临时目录，并在结束时清理本任务目录：

```powershell
$env:TMP="$PWD/tests/.tmp/<task-id>/os-temp"; $env:TEMP=$env:TMP; $env:TMPDIR=$env:TMP
$env:PYTHONPYCACHEPREFIX="$PWD/tests/.tmp/<task-id>/pycache"
$env:QT_QPA_PLATFORM="offscreen"
python -m pytest <files> -p no:cacheprovider --basetemp=tests/.tmp/<task-id>/pytest -q
```

| 批次 | 范围 | 结果 |
| --- | --- | --- |
| 链路 | `tests/ui/test_main_workflow_acceptance.py`（New 表单 → 真实 probe 导入 → 建箱归属 → Media drop 落轨 → seek+Split → Save → 关标签 → Reopen → 真实 PyAV Delivery） | **1 passed**（7.44 s） |
| A | Workspace New/Open/多标签/Save/Close、Recent、Recovery（`test_qt_workspace_commands`、`test_qt_workspace_welcome`、`test_qt_workspace_teardown`、`test_project_recovery_semantic`、`test_qt_workspace_recent_projects`、`tests/app/test_workspace_commands`、4 个 recovery owner 测试、crash restart） | **327 passed**（75.3 s） |
| B | 导入 review、Relink、Media drop/removal、Source append/insert/overwrite/record、Source 装配、`tests/app` 的 media validation/import/relink | **237 passed**（229.9 s） |
| C | Timeline clip interaction/trim/snap/split/edit tools/detach/magnetic/cross-track/empty lifecycle/track add-remove/lock/mute-solo | **156 passed, 1 failed**（F2） |
| D | Preview hard cut/transport/seek/scrub/proxy/stable frame/app coordinators | **222 passed**（136.4 s） |
| E | Caption edit+timeline、Graphics semantic+presets、compositing editor、audio mix+fade、caption pixels/import | **65 passed**（55.0 s） |
| F | 完整 `tests/export` + delivery semantic + workspace export runtime | **368 passed**（74.2 s） |
| G | transition stale、export pending media、panel reconcile、quick adapter、source patch、modal regression、clip copy admission | **130 passed**（49.5 s） |
| H | magnetic 全文件 + ripple/roll、slip/slide、blade、track order、mute-solo、clipboard、composite timeline | **107 passed, 1 failed**（F2 复现） |
| I | media validation semantic、bins semantic、search/sort | **47 passed**（39.3 s） |
| J | monitor draft semantic/pixels/audio PCM | **14 passed**（16.1 s） |
| K | monitor draft continuous | **1 passed, 1 failed**（F3） |

合计约 1.68k 次执行、2 条不同失败，其余通过；本轮无 skip（音频设备存在，链路测试的
`require_audio_output_device()` 未触发跳过）。多批均出现既有
`libpyside: Failed to disconnect (QtAVPreviewController.seek …)` RuntimeWarning
（`src/movix/ui/qt/av_preview_controller.py:421`），属已登记既有噪声，不计入失败。

## 3. 能力验收表

“已验证”只表示该快照上实际执行并通过；不代表物理桌面证据。

| 范围 | 状态 | 证据入口 |
| --- | --- | --- |
| 正式入口 New/Open、多标签、Save/Save As、dirty Close、恢复保护 | **已验证** | 链路批次、批次 A；多标签隔离另见 `test_qt_cross_track_move_semantic`、`test_qt_clip_clipboard_semantic`、`test_qt_media_bins_semantic`、`test_qt_delivery_semantic` 的 tab 用例 |
| 媒体导入、后台完整校验、素材箱整理 | **已验证** | 批次 B、I；取消导入 `test_review_cancel_reports_cancelled_observation`、失败→Retry、late probe retired |
| offline / Relink 端到端 UI | **实现存在，证据不足** | owner 语义充分（`tests/app/test_media_relink_product.py` 严格拒绝矩阵、Undo/Redo、Save/Reopen、cancel + late delivery）；唯一 formal Workspace relink UI 测试使用替身审阅对话框并替换 observation，**未**复现“真实文件缺失 → 面板 offline → 真实 Relink 对话框 → 提交” |
| Source 选择与放置（Append/Insert/Overwrite、Mark In/Out、patch target） | **已验证** | 批次 B、`test_source_monitor_*`（72 passed） |
| Timeline 拖放/选择/Move/Trim/Split/Delete/轨道/磁性/A-V 分离/Undo-Redo | **已验证** | 批次 C、H；唯一失败为 F2（测试断言，已收口） |
| Program Preview 播放·暂停/seek·scrub/切点/A-V 同步/代理/失败恢复 | **已验证（物理声音延期）** | 批次 D；链路批次用真实音频设备播放与导出 |
| 基础字幕、图文、Transform/effects、音频编辑路径 | **已验证** | 批次 E、I、J |
| 连续拖动时音频预听刷新节奏 | **已验证（本条为测试侧修正）** | 按住期间由 owner 入口的草稿**接受事件**（时刻 + 增量）与解码端口的**请求事件**断言：≥3 个不同草稿在 `press_at <= t < release_at` 内被接受；窗口内每个携带草稿的请求逐一断言等于“已接受电平 + 草稿增量”，无草稿请求等于已接受电平；≥3 个请求 / ≥3 个不同草稿值 / 相邻 ID 严格递增 / 按住期间缓冲推进（release 前冻结快照）/ release 后恰好一次提交。未施加墙钟时限（契约口径见 §4 F3），故不构成时序或性能证据。见 §4 F3、§5.2、§5.3 |
| 导出：范围/preset/队列/失败·取消·重试/输出真实性 | **已验证** | 批次 F；链路批次独立用 PyAV 解码核对帧数与分辨率 |
| 保存重开一致性、锁轨/stale 拒绝、多标签隔离 | **已验证** | 链路批次逐值断言重开结果；锁轨/stale 由批次 C、G、H 覆盖 |
| AI 工作流 runtime（intent/relay/candidate/accept） | **未实现** | `src/` 内无 AI 模块；`movix.compiler.compile_simple_plan` 在 `src/` 内无生产 consumer（仅 `tests/compiler/` 消费） |
| 外部资源管理器拖入、系统剪贴板交换 | **未实现** | Workspace 无 `acceptDrops`；复制/粘贴为标签内快照 |
| 物理 GUI/DPI/RHI/严格 present/物理声音/性能、native dialog、真 locale i18n | **环境延期 `DEFERRED`** | 见 §6 |

## 3.1 用户在正式入口上的补充确认（2026-11-13，本地 Windows 桌面）

用户在本机物理桌面上用正式 `movix` 入口打开真实工程 `C:\Users\xin\Videos\测试.movix`
（1 GB 4K 30 fps 录屏 + 一条 audio-only 素材，画布 1920×1080，整段 240.9 s）并逐项确认通过：

| 编号 | 范围 | 结果 |
| --- | --- | --- |
| A | 显示与窗口（窗口/面板/时间线/预览可见，无错位） | 通过 |
| B | 系统对话框（native 打开/保存/确认） | 通过 |
| C | 声音与定位（预览出音、播放头定位） | 通过 |
| D | 编辑与取消（编辑生效，取消/Escape 零副作用） | 通过 |
| E | 麦克风（旁白录音可用） | 通过 |
| F | 保存重开与导出（保存后重开内容一致；默认参数导出可播放） | 通过 |

环境：Windows 本地桌面、显示缩放 150%、单屏、存在可用麦克风。**证据边界**：这次确认只覆盖该环境
与该组实际执行的操作，不构成其他设备/DPI/平台矩阵、严格 present、严格性能或音频测量证据；
“可用”不等于“快”——同一工程上用户报告的“关闭重开后约 20 s 才出现首帧”与“整段导出约 10 分钟”
属于性能问题，已单独测量并优化，见
[优化计划 §20](../../docs/media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#20-重开与导出真实工程对照2026-11-13-交付)。

## 4. F1–F5 发现

编号与同批调查结论一致，便于追溯。

### F1（验收卫生）Context 曾宣称“当前 `python -m pytest`（含 offscreen UI）全绿”

- 事实：该快照上有 2 条确定性失败（F2、F3），且两者已在
  [2026-11-12 源监视器收口记录](2026-11-12-source-monitor-closure.md) §2.1 登记为既有失败。
- 处理：Context 该句已改为“不重跑全量则不作全量结论”，并指向本快照。

### F2（测试断言）磁性跨轨 Escape 取消的同步断言早于异步投影最终恢复

- 触发：跨轨磁性 Move 拖动中按 Escape。
- 锚点：断言 `tests/ui/test_qt_main_track_magnetic_semantic.py`；产品侧
  `src/movix/ui/qt/_timeline_quick_adapter.py`（`_cancel_pointer_interaction` 只清 Python
  侧候选，QML `cardMovePreview` 由下一次投影发布清空；`_publish_card_move_preview` 只由
  媒体拖放路径调用）与 `src/movix/ui/qt/resources/timeline/timeline_leaf.qml`（`x` 绑定 +
  仅在 preview 非空时启用的 160 ms `Behavior`）。
- 测量：一次性探针（未保留）在 Escape 后同步读到 `618.7`（动画中途），再驱动一个事件循环
  turn 即 `x == 700.0`；三次重复的恢复延迟 **28.0 / 29.1 / 35.7 ms**，`history.entry_count`
  与 `dirty` 不变。该数字是“一个事件循环 turn”的分辨率，不能外推为真实 GUI 的精确延迟，
  也不排除交互层其它问题。
- 处理：断言改用既有 `_wait_for_card_x` 有界等待，并保留最终精确复位
  （`abs=1e-6`）与 Project/history 零副作用断言。

### F3（测试采样）连续音量拖动对共享 mix 请求的观测方式

- 现象：`test_continuous_audio_level_drag_feeds_the_shared_mix` 断言“草稿值与当前
  `state.audio_request` 逐值匹配 ≥3 次”，实测 1 次（登记时 2 次）。
- 测量（一次性探针，未保留；在既有 `AudioDecoderPort` 边界包裹转发，不改产品代码）：
  `_ensure_audio_fill` 在拖动 2.18 s 内被调用 12 次，每个新请求的音频段长 `1/4 s`，
  且**每个新请求携带的 `level_db` 都等于发起时刻的草稿增益**（`10/10`、`4/4`、`-7/-7`、
  `-14/-14`、`-20/-20`、`-26/-26`、`-33/-33`、`-39/-39`、`-46/-46` 逐值相等）；
  期间 `buffered_until` 持续前进（PCM 继续解码与缓冲）。唯一“不匹配”的请求发生在候选值
  恰好等于已接受电平时——面板按设计清除草稿（`adjustment == 0`），因此该段带 0 dB。
- 结论：**测试标定问题，不是产品缺陷**。`state.audio_request` 只在请求仍 pending 时可读，
  逐样本采样无法可靠观测请求语义。
- 处理：改为在解码端口逐请求记录，并在 release 之前**冻结**按住期间的请求与
  `buffered_until`，再基于快照断言（复核后收口版本）：
  - 窗口内**每一个**请求都单独断言，不先过滤掉不匹配的请求再统计通过数量；
    携带有效草稿的请求必须 `level_db == accepted_level_db + adjustment`；
  - 无草稿路径按实际契约处理：面板在候选值等于已接受电平时清除草稿
    （`_preview_track_level` → `_clear_level_draft`，`adjustment == 0` 从不发布），
    因此该请求必须携带已接受电平（`level_db == accepted_level_db`）；
  - 覆盖要求保留：携带草稿的请求 ≥3 次、且匹配到 ≥3 个不同草稿值；
  - 请求身份声明严格单调，逐对断言相邻 ID 严格递增；
  - 拖动期间的 PCM/缓冲推进以冻结时点读取的两端 `buffered_until` 断言（`hold > press`），
    不再在 release 之后读取。
- 实测覆盖（一次性插桩打印，已移除）：单次按住窗口内共 **10** 个请求、其中 **9** 个携带草稿
  （9 个互不相同）、**1** 个走无草稿路径（携带已接受 `0 dB`）。
- 追加收口（2026-11-13 复审后，仍在本 F3 范围）：先前用“最后一次控件变化 → 测试循环稍后读到
  状态”的时间差对比 `0.8 × 合并窗口`，该量把**测试循环的观测时刻**当成消费时刻，且 `0.8`
  倍率与扣除采样开销都是未经产品契约授权的估算。先核对有效 Contract 的结论是：
  [Effects Contract §7.4](../../docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 与
  [A/V Preview §27.6](../../docs/app/AV_PREVIEW_COORDINATION_V0_1.md)（由
  [Preview Requirements `PM-UC-001`](../../docs/product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)
  引用）要求的是**持续拖动时仍会消费草稿**（禁止无界推迟，刷新按窗口节奏），“最迟在窗口开启后
  一个窗口内消费”是**相对窗口开启**的防饥饿上界，不是“每次输入到可观测结果”的墙钟时限；
  实现常量 `_MONITOR_DRAFT_WINDOW_MS` 不能单独充当产品时限契约。因此：
  - 删除该时间差断言，不再使用任何倍率或采样开销折算，也不新增性能承诺；
  - 时序证据改为真实事件：草稿**接受事件**在 owner 入口
    `AVPreviewCoordinator.set_monitor_draft` 处记录（只记录真正替换 live draft 的调用，
    连同其发生时刻与增量值），请求事件的时刻与值仍在 `AudioDecoderPort` 入口记录；
  - 断言“按住期间共有 ≥3 个**不同**草稿被接受”，即更新发生在 `press_at ≤ t < release_at`
    区间内，不依赖停止拖动或 release；
  - 其余断言保留：逐请求增益、≥3 请求 / ≥3 不同草稿值、相邻请求 ID 严格递增、
    按住期间缓冲推进（release 前冻结两端 `buffered_until`）、release 后恰好一次提交；
  - 结束条件仍全部是有界等待（`driver.wait_for` 的显式超时与固定 60 步循环），不引入
    无限等待，也不以最后一次通过反推稳定性。
- 同一轮复现中发现该用例 setup 存在真实竞争：`runtime.preview_runtime._coordinator` 在
  `open_project` 后的同一 turn 并不保证已准入，原先的立即 `assert … is not None` 会偶发失败
  （一次采样中 4 次运行有 3 次落在该断言）。这不是产品缺陷，也不是本 F3 的草稿语义；已改为
  对“预览协调器已准入”做有界等待后再取用。

### F4（入口文档事实）当前持久格式曾被写成 v0.11

- 事实：`src/movix/core/_project_codec.py` 的 `PROJECT_JSON_SCHEMA` 为
  `movix.project.v0.19`；格式探针实测 `v0.11` 与 `v0.18` 均 `UNSUPPORTED_SCHEMA`，
  `v0.19` 才进入字段解析。
- 处理：Context §2 该行改以 v0.19 + 正确拒绝范围与链接；`DOCUMENTATION_INDEX.md` 的 v0.11
  条目恢复为单行历史条目（原先同一行内既称“已被取代”又称“当前唯一”）；同时删除 §2 中
  重复的变速/定格条目（保留一条并补齐其详细来源列）。

### F5（未接线能力）AI 计划编译地基无生产 consumer，且无外部文件拖入

- `movix.compiler.compile_simple_plan` 产出 Core `Project`，但 `src/` 内无模块导入
  `movix.compiler`（只有 `tests/compiler/` 消费）。
- Workspace 无 `acceptDrops`（仅诊断对话框显式 `setAcceptDrops(False)`），因此从资源管理器
  拖入文件导入未实现。
- 影响：均不阻塞手动闭环；但 AI 主线不得把 Simple Plan 当作已接线能力。

## 5. 本快照发现的两条失败（F2/F3）

### 5.1 F2 恢复延迟

见 §4 F2。要点：恢复发生在**下一次投影发布**，而不是 Escape 处理器内；三次重复的观测延迟为
28.0–35.7 ms，恢复后几何精确复位、历史与 dirty 不变。该测量分辨率等于一个事件循环 turn，
不能当作物理 GUI 的严格延迟，也不能据此宣称交互层无其它问题。

### 5.2 F3 归因

见 §4 F3。要点：请求级测量 9/9 携带发起时刻的草稿增益，段长 `1/4 s`，拖动 2.18 s 内 12 次
填充；失败来自逐样本采样读不到 pending 请求，而非产品丢草稿。收口后的断言对窗口内每个请求
逐一校验（含无草稿路径），覆盖数（≥3 请求、≥3 不同草稿值）与相邻 ID 严格递增、缓冲推进
均基于 release 前的冻结快照；“持续拖动期间是否仍在更新”改由 owner 入口的草稿接受事件
（时刻 + 增量值）断言，不再用测试循环的观测时刻对比时间门槛。

**归因强度**：现有证据只支持“旧断言属于测试测量失真”这一判断，**不足以证明产品在草稿更新
时序上完全没有问题**——本用例不施加任何墙钟时限，也不覆盖设备缓冲、解码延迟或物理 present。
若需排除产品时序问题，必须另按 Contract 的“窗口开启后一个窗口内消费”做可重复的非 offscreen
测量，本轮不做该承诺。

### 5.3 收口后复验

两份受影响测试在同批修正后各重复执行 3 次并最终整文件复跑：

```powershell
python -m pytest tests/ui/test_qt_main_track_magnetic_semantic.py tests/ui/test_qt_monitor_draft_continuous.py -q
```

结果：**43 passed**（约 83–92 s/次）。该复验只覆盖这两份文件，不改变 §2 的批次快照结论，
也不构成全量通过声明。

`test_continuous_audio_level_drag_feeds_the_shared_mix` 的三轮观测，必须区分“执行到新断言”
与“提前失败”的运行：

| 阶段 | 运行方式 | 结果 | 失败落在哪里 |
| --- | --- | --- | --- |
| 逐请求断言版（gap 断言仍在） | 15 次（单测 10 + 整文件 5） | **9 通过 / 6 失败** | 6 次全部落在旧的 `gap_at_evidence < 0.8 × 窗口`，**发生在逐请求断言之前**，因此那 6 次**并没有执行**逐请求/覆盖数/相邻 ID/冻结缓冲断言；剩下的 9 次执行到了并全部通过，但样本只覆盖 9 次运行 |
| 事件化改写前的一次 setup 采样 | 4 次单测 | **1 通过 / 3 失败** | 3 次落在 setup 的 `coordinator is not None` 立即断言（预览协调器尚未准入的竞争），与草稿语义无关 |
| 事件化改写 + 准入有界等待后 | 整文件 15 次 + 单测 10 次 | **15/15 与 10/10 通过** | 无失败；该结果只说明这两批运行稳定，不作为长期或全量稳定性结论 |

因此上一版记录中“15 次新增断言零失败”的写法不成立：其中 6 次根本没到达新增断言。当前可支撑
的结论是“旧 gap 断言属于测量失真 + setup 竞争已用有界等待消除”，**不是**“产品时序无问题”；
真实时序仍需按 §5.2 的非 offscreen 口径单独测量。

## 6. 未决项

- 未重跑全量：本快照只覆盖上表批次，其它领域与全量状态需当次运行决定。
- F3 的旧 `gap_at_evidence < 0.8 × 窗口` 断言已在授权范围内删除（不是放宽倍率），改为
  owner/port 事件时间的“按住期间持续接受草稿”断言；该文件在事件化改写后的两批运行
  （整文件 15 次、单测 10 次）均通过，但**不构成**长期稳定性或产品时序结论。
- 同文件 `test_continuous_opacity_drag_repaints_before_release` 仍保留同类
  “最后一次变化 → 本次 repaint 观测”的时间差门槛（`_MAX_OBSERVED_GAP_SECONDS`）。它不在
  F3 授权范围内，本轮未改动；观测样本（整文件 15 次 + 单测批次）中未出现该断言失败，
  但它与已删除的 gap 断言属同一类测量风险，需在单独授权下按同样口径复核。
- offline → 面板 → 真实 Relink 对话框 → 提交 的端到端 UI 证据仍缺（见 §3）。
- 4K 真实素材代理闭环（`tests/ui/test_qt_proxy_policy_real_media.py`）与
  `tests/ui/test_qt_real_media.py` 未在本快照批次内执行。
- 宿主音频设备只证明“可打开并运行”，不证明物理音箱输出、设备切换或低延迟体验。
- 磁盘级 filmstrip/waveform cache、多声道 (>2) waveform、媒体内嵌 timecode 等既有延期项不受
  本快照影响。

## 7. 环境延期清单（`DEFERRED`）

以下必须由正式 `movix` 物理桌面复验，不得以 offscreen/替身结果替代：

- 正式 `movix` 可见窗口、真实鼠标 hover/焦点/拖拽手感、IME、native 文件对话框。
- DPI（含混合 DPI、多显示器）、RHI/backend/device、严格 present 与帧节奏。
- 物理声音输出、设备切换/独占、真实麦克风与系统权限弹窗。
- 性能门（起播、seek、连续播放、4K/代理、内存）与 FilmCraft 同机对照。
- 真实系统 locale 非 `zh_CN` 的 i18n 人工项、Linux 发行版/打包矩阵。

正式入口补验命令与交互清单：

```powershell
movix                                   # Welcome：New / Open / 最近工程 / 恢复分区
movix test/测试用/test02.movix          # 导入→放置→Move/Trim/Split/Delete→Preview→Undo/Redo→Save→Reopen→Delivery
```

交互检查项：轨道与卡片/filmstrip 绘制、拖动 ghost 与落点框、锁轨拒绝反馈、Escape 后让位卡片
复位、播放头跟随平移、时间码读数、切标签与关闭后无迟到结果、控制台无 traceback、导出文件可解码
且帧数与分辨率符合 preset。
