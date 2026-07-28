# Movix v2 项目上下文

本文是 Movix v2 的短上下文入口。开始新任务时优先读本文，再按需读取详细文档。

## 1. 项目定位

Movix v2 第一阶段已建立 AI 可编程的视频编辑引擎与可视化时间轴编辑器基础。已确认的长期原则是：让 AI 根据素材和用户意图生成可继续编辑的 Timeline 工程，而不是只生成不可审计的最终视频。

当前长期产品方向已调整并确认：Movix 是 **desktop-first、not desktop-only 的 AI-first 专业非线性视频编辑器**。专业剪辑师、专业内容创作者及需要专业控制能力的用户属于目标用户；AI 与手动编辑都是第一等方式，用户可从任一路径开始并反复切换，两者都必须作用于同一可审计 Core Project。此前“普通创作者唯一首要用户”“少量手动修正”和“不扩张为专业 NLE”的 Product 结论已被替代；现有代码与 v0.9–v0.12 仍只是有限技术/阶段基础，不代表完整专业能力已经实现。Core、Project JSON、editing、媒体时间和编辑原子性继续保持平台无关，未来移动端复用这些契约而不承诺复用 Qt。具体产品基线见 `docs/product/MOVIX_V2_PRODUCT.md` 与 `docs/product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`。产品负责人已确认路线 B；旧 Portability/v0.12 的轻量能力上限和单活动工程 composition 不再授权，Workspace / per-tab owner Architecture 与 ADR-0003 已于2026-07-27战略审核接受。

当前已经实现的基础链路：

```text
素材 + 用户意图
        ↓
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON 保存 / 加载
        ↓
Qt Timeline 编辑
```

第一代 AI-first 专业 NLE 目标闭环：

```text
创建 / 打开多个独立本地工程
        ↓
导入、组织、检查与 relink 真实媒体
        ↓
AI 首稿或手动 Timeline（任选起点）
        ↓
多轨、精确帧、Source / Program Monitoring
        ↓
AI 修改 ↔ 手动修改
        ↓
保存 / 重开 / 恢复 / 可重复交付
```

## 2. 当前状态

v0.1至v0.11均已完成。用户已于2026-07-16确认v0.10.4真实窗口、扬声器同步与操作手感人工验收通过，因此v0.10全阶段最终完成；同日又确认v0.11.3 Windows交互桌面最终人工验收全部通过，因此v0.11.3与v0.11全阶段最终完成。v0.11.3首轮人工验收发现的未声明HD颜色问题已由战略授权的`STANDARD_H264_SDR_V2`受限假设政策修复，并完成自动、真实导出与系统播放器主观验收。ADR-0002保持Accepted。

当前已具备：

- `movix.core`：Core v0.2 精确时间与工程模型；Stream binding/presentation offset、显式视频帧率模式/显示变换、与 binding 解耦的 `AVClipLink`、连续音频逻辑 source time、link 查询/创建，以及 linked A/V move/双向 trim/split/strict merge/delete 原子 API；单 Clip API 继续保护 linked member。
- Project JSON：writer 只输出规范 `movix.project.v0.2`；reader 接受 v0.1/v0.2，v0.1 单向迁移不推断 binding、offset、显示变换或 link。
- `movix.media`：独立于 Qt 的 optional PyAV 本地媒体探测；不可变纯 `MediaProbe`、显式 cadence 模式、精确 PTS offset、正交 display transform、全局 index binding、严格 bound stream 选择和一次 `add_asset()` 原子真实 Asset 导入；v0.10.1 又增加无 PyAV/Qt I/O 的 `AudioOutputSpec`、exact ceil sample ownership、绝对 Timeline output grid、`source_time(k)` 与 physical PTS phase 纯映射，v0.10.3 以公开纯 request/result DTO 和同步 worker-side 入口落实严格 PyAV decode/resample。
- `movix.export` plan：两个显式1080p横/竖屏preset、immutable `ExportPlan`/`RenderSegment`、top-visible + linked original audio、最大连续partition、edit-rate CFR absolute grid、48 kHz absolute audio grid、尾部padding、gap/video-only和结构化plan error。source revision契约提供canonical signature/comparison，忽略observation time、规范化selected stream顺序并拒绝重复/缺失；job context显式携带可选Project目录，禁止相对URI按cwd猜测。plan只冻结Project语义，不冻结媒体字节；unbound保留，不回退。v0.11.2已增量补齐类型化`OutputColorContract`，但不追溯声称v0.11.1当时已有该字段。
- `movix.export` backend：四段式`ExportPlan + EncoderProfileFamily/ProviderVariant -> ResolvedEncodingSpec -> CapabilityReport -> private PyAV backend`已实现。V1严格要求完整BT.709 limited声明；V2以三态`UNSPECIFIED/TARGET/CONFLICTING`只对8-bit 4:2:0、SAR 1:1、至少1280×720的HD source补齐真正缺失字段，冲突/高位深/非4:2:0/非方形/未标记SD继续拒绝。假设以结构化`assumed_bt709_limited`进入receipt。两个provider revision、编码参数、OutputColorContract、preset、ExportPlan与Project JSON均未改变。
- `movix.export` coordination：不可变`ExportState/ExportProgress/ExportError`、唯一job identity、单active job、单bounded worker、stale event丢弃、确定性video/audio counts、协作cancel、同一immutable request retry和同步close已实现；`FakeExportBackend`与`PyAVExportBackend`公开端口不泄漏PyAV对象。job在start时冻结Project语义，后续edit/undo/redo/save不改变正在导出的plan；close清除Project/backend/request/future/receipt引用。
- `movix.core` 媒体时间解析：纯只读 `resolve_video_at()`、content/gap/outside、bottom -> top 视频层、精确 source/sample time 与可选 source frame。
- `movix.compiler`：Simple Plan JSON 编译为合法 Core Project。
- `movix.ui`：纯 Python intent；ViewModel 投影 link/partner 状态但不校验关系；PySide6 Timeline Viewer 提供共同选中反馈和 `clip_id + Time` split intent。
- `movix.app`：任一 linked member intent 解析为同一关系，双向 trim clamp 取两条 Track 与两个 Stream 约束交集；每次成功或拒绝均重建 ViewModel 并刷新 preview generation。v0.12.2 Batch D1已建立10个公开command-state类型与唯一`CommandStateCoordinator`；Batch D2b1至D2b2b2已建立router foundation、fresh A/B/C projection、五条纯shell effect、四条editing route和三条preview route。Batch D2b2b3又完成四条export route，D2b2c1a已完成`document.save/save_as`，D2b2c1b已完成New/Open与DOCUMENT_SWITCH，D2b2d1已完成Close与CLOSE_PROJECT。D2b2d2a已完成`application.exit`普通dispatch，D2b2d2b已完成EXIT_APPLICATION continuation：只调用fresh `DocumentSession.continue_exit_application()`，CLOSING/child pending复用原token，合法CLOSED terminal消费live record并返回Snapshot C上的typed `CLOSE_APPLICATION` effect。D2b2d3已完成完整Router审计，23项Router API已一次性公开；`movix.app.__all__`现为105个唯一名称，`CommandRouter`现在可从`movix.app`导入。28条route和三类document continuation均已有最终纯Python行为，Router内部`NotImplementedError` checkpoint为0；D2b2d、完整D2b2c、D2b2与D2已完成。
- `movix.app.bootstrap`：默认 `CadenceProbeMode.NONE`，在活跃 Session 前完成真实 probe/import、显式 video/audio 全局 index 选择、pair 构建和安全首次保存；目标目录临时文件完整写入并原子 replace 成功后才创建 clean Session。取消或任一步失败不覆盖旧工程、不暴露 Session。
- `movix.app` Project persistence：v0.12.2 Batch A已建立完整规范`ProjectSnapshot`（normalized UTF-8 bytes + SHA-256且bytes参与最终比较）、纯`ProjectStoragePort`请求/候选/receipt/结构化错误、无Qt/PyAV的确定性`FakeProjectStorage`及标准库verified sibling temp adapter；bootstrap已复用该publication边界。Batch B1已新增纯Python `DocumentSession`、不可变`DocumentState`、带显式`discard_dirty` gate的New/Open、完整snapshot dirty、session/operation/revision stale隔离和单一`TimelineEditSession`注入边界。Batch B2a已实际执行`READY -> SAVING -> READY` canonical `save_project()`，冻结snapshot/session/operation/normalized target并在成功receipt后才推进baseline与history saved cursor；`TimelineEditSession`可选前置guard确保SAVING期间edit/undo/redo在Core/history变化前返回`document_saving`，未来非history mutation可调用`DocumentSession.guard_persistent_mutation()`。Batch B2b已新增`SaveAsProjectRequest`与`DocumentSession.save_project_as()`，CANONICAL/LEGACY/RECOVERED无论clean/dirty均允许Save As，成功后切换path/source/schema/baseline、调用`mark_saved()`、session_id不变、project_revision不递增、state_revision正常递增；扩展名固定规范为小写`.movix`，`replace_existing`必须显式传入，复用B2a的SAVING/mutation guard/冻结publication/stale receipt边界。Batch C1已新增`CloseProjectRequest`与同步`close_project()`，在operation identity与CLOSING前生成并接受真实Project snapshot；新观察到的持久变化先刷新current snapshot、dirty与revisions，再执行dirty confirmation gate。Batch C2a已新增app-owned `DocumentExportLifecyclePort`/`DocumentPreviewLifecyclePort`、session-bound `attach_child_coordinators()`、`continue_close_project()`和`ExportCoordinator.has_active_job`结构化适配；active export在snapshot前返回`export_active`且不等待/取消，进入CLOSING后严格按`export -> preview -> editing/document release`关闭。Batch C2b已新增`ExitExportAction`、`ExitApplicationRequest`、`exit_application()`/`continue_exit_application()`及`document_export_exit_confirmation_required`；WAIT/CANCEL均不调用`wait_for_terminal()`，active时保持CLOSING并由外部continuation轮询，cancel正常返回不等于terminal。dirty gate先于cancel side effect，terminal前不调用`export.close()`或释放document；pending显式隔离Close的NO_DOCUMENT与Exit的CLOSED目的地。`CLOSED`不可逆，清除active Project/editing/child/session/operation引用，全部document intent在I/O/identity/history/child effect前拒绝，旧editing session稳定stale。Close Project继续只返回`export_active`且永不等待/取消。Batch C2c1已新增公开`continue_document_switch()`与私有OPENING pending，让READY下New/Open共用双重export terminal查询、候选完整准备、`export.close() -> preview.close() ->`纯内存激活的切换生命周期；初始active export仍在snapshot/dirty/identity/I/O前返回`export_active`。New publication成功后若child关闭失败，目标文件保留且publication不重试，OPENING继续投影旧session；Open pending不重新读取源文件。Close/Exit/Switch continuation purpose严格隔离，成功后旧editing稳定stale并释放旧child引用。Batch C2c2未改变公开API或实现，已用Event门控的真实`ExportCoordinator`完成New/Open初始gate与candidate后二次竞态验证，并用真实`AVPreviewCoordinator`完成audio decoder/audio device partial-close switch资源级重试验证；已附加child的New receipt operation/hash/replace/target四类端口违约也已补齐。完整C2c、Batch D1与D2均已完成；Qt产品壳、完整DocumentSession和v0.12.2仍未完成。
- `movix.app` DocumentSession storage异常出口：Batch D2b2c0a由Document Lifecycle锁定15项同名同值`DocumentSessionErrorCode`映射、八个字段、`raise ... from ...`异常链与失败原子性；Batch D2b2c0b已一次性迁移New/Open/Save/Save As四入口。匹配operation的storage失败先按既有规则恢复状态，再以`DocumentSessionError`抛出，原`ProjectStorageError`及diagnostics仅保留在`__cause__`；stale、receipt违约及失败原子性保持不变。D2b2c1 Router只捕获该统一异常并固定映射`owner/code/message/phase/details + cause_code/cause_path`，不依赖`ProjectStorageError`或diagnostics；未知异常不包装。私有不可变token record绑定exact CommandId、初始session identity、operation与DOCUMENT_SWITCH/CLOSE_PROJECT/EXIT_APPLICATION purpose，同operation最多一个live token且Router生命周期内不复用已用token；child retry完全复用同一token，只有fresh READY/NO_DOCUMENT/CLOSED terminal确认后删除live record，used-token仍保留。当前公共导出为105项且唯一。
- `movix.app` 预览协调：`AVPreviewCoordinator` 已成为正式 Qt 路径唯一 transport 真相，以不可变状态/错误 DTO 和纯端口固定 play/pause/resume/seek/refresh/retry/close、generation/device epoch、audio/monotonic master、buffer/sync、组合 EOS 与 stale 过滤。其close使用明确的partial-close进度：开始关闭即封锁新transport操作，worker cancellation、audio decoder、video decoder、audio device按步骤推进，异常保留未完成步骤供retry，已成功步骤不重复，全部完成后才投影`PlaybackStatus.CLOSED`。既有 `PreviewCoordinator` 仅为兼容消费者保留；当 editing coordinator 连接 A/V coordinator 时，它只生成同一 `video_time` 的暂停投影，不再独立 play/advance。
- `movix.app` playback fakes：`FakePlaybackClock`、`FakeAudioDevice`、`FakeAudioDecoder`、`FakeVideoDecoder` 不依赖 PyAV、PySide6 或真实设备；fake device 可内部按 frame 推进，但 app 只消费 `processed_duration: Time` 与纯 sink state。`TimelineEditCoordinator` 仅在调用方显式传入同 Project/Timeline 的 A/V coordinator 时刷新新状态，默认 Qt 路径不会隐式创建第二套 transport。
- `movix.editing`：纯 Python、平台无关的单 Clip 与 linked A/V move / trim / delete / split undo/redo；关联 history 保存 link + 两个 placed Clip snapshots，一次动作一个 entry，split redo 固定三个右侧 ID，binding 不参与冲突。
- `movix.ui.qt`：bounded PyAV A/V worker、逐候选 QAudioFormat 验证、QAudioSink writable-QIODevice 输出与 processed-duration observation 已由 `QtAVPreviewController` 接入同一 `AVPreviewState`；唯一 5 ms QTimer 只调用 `pump()`。导出新增`ExportPanel/QtExportController`，只提交显式横/竖屏preset、MP4路径与确认后的replace intent，轮询纯state/progress、按code投影恢复建议，并可按用户点击用系统播放器打开completed目标；Qt不读取Project或解析source/sample/PTS/codec参数。
- `examples/timeline_viewer.py`：正式默认路径已组装`AVPreviewCoordinator`与`ExportCoordinator`；export显式固定`STANDARD_H264_SDR_V2 + LIBX264_REFERENCE_V1`和Project目录context，关闭窗口先协作关闭export worker再关闭preview。当前libx264仍仅为development/reference，不是正式分发批准。

v0.11最终自动测试基线为705 passed、0 skipped；PySide6、PyAV、Qt、真实audio-device以及libx264/h264_mf真实编码测试均实际执行。V1/V2、全部/部分缺失、逐类冲突、原子失败、结构化assumption和两个provider共同合同已有自动证据。重新标记的30秒sync Project真实导出750帧且不使用假设；无标记1280×720 fixture由两个provider真实导出；用户本机不入Git的2560×1440 `test1.mp4`完整导出315帧H.264/AAC，receipt记录四字段假设并重新打开验证。pytest退出码为0，但总结后仍输出已知Windows临时目录清理`PermissionError`。2026-07-16最终人工验收确认：`test1` V2输出无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长与结束行为正常；sync fixture的闪白/提示音、gap和hard cut正确；正式Qt横/竖屏、bound sync、multistream、video-only、unbound/offline/媒体变化、existing target覆盖确认、取消清理、快速关闭与系统播放器播放清单全部通过，unbound明确显示`media_binding_missing`，控制台无影响验收的traceback、线程销毁警告或退出挂起。

v0.12.2 Batch A至D2b2d3既有测试增量保持；**E2b2d1历史检查点**新增17项私有Qt Router token continuation driver契约测试：E2b2d1定向17 passed、既有Qt command dispatch/result driver/dialog/actions/interaction组合165 passed、Command Router + DocumentSession组合908 passed，且当时全量为1967 passed、0 skipped，四条命令真实退出码均为0。该1967是历史事实，不是当前基线。E2b2d2b随后新增39项私有shell effect测试；战略总对话独立复跑确认E2b2d2b为39 passed、Qt命令链为221 passed、Router + DocumentSession为908 passed，**E2b2d2b当时的全量自动基线为2006 passed、0 skipped、退出码0**。PySide6 6.11.1及Qt测试实际执行，没有以依赖缺失跳过；本轮未出现Windows pytest临时目录清理`PermissionError`。

## 3. 当前架构与不变量

```text
UI Intent -> movix.app -> movix.editing -> movix.core
                                  ↓
                         TimelineViewModel -> Qt Scene

Qt transport/seek Intent -> movix.app AVPreviewCoordinator
                                  ├──→ resolve_preview_audio_at()
                                  ├──→ movix.media sample/playback 纯值
                                  └──→ clock/device/audio/video 纯端口
                                               ↓
                     PyAV A/V adapters + QAudioSink + Qt panel

Local Path -> movix.media probe -> immutable MediaProbe
                                  ↓
                         atomic Core Asset import

ExportPlan + explicit profile/provider
        ↓ ExportCoordinator unique job + one bounded worker
pure state/progress ← QtExportController
        ↓ pure ResolvedEncodingSpec + capability accept/reject
private PyAV export backend
        ↓ strict source revision / exact PTS+sample grids
verified sibling temp MP4 → atomic publication
```

v0.10 已确认并由 v0.10.1 延续的 Qt/app/media 依赖方向：

```text
examples/timeline_viewer.py composition root
        ├──→ movix.app ──→ movix.media public pure/probe/import/playback API
        └──→ movix.ui.qt ──→ movix.app public coordination/state API
                     └─────→ movix.media public playback/backend API

movix.media ──→ movix.core + optional PyAV
movix.export ──→ movix.core + movix.media public pure/binding/time/PyAV backend API
movix.ui.qt ──→ PySide6（现有 video adapter 仍可使用 optional PyAV）
```

`movix.app.bootstrap` 已经通过 `movix.media` 公开 API 完成 probe/import；v0.10 延续而不是反转该方向。新音频 backend 的 PyAV/Qt 对象不得越过 media/Qt adapter 边界进入 app。

依赖规则：

```text
movix.core      不依赖 compiler、editing、app 或 UI
movix.media     可以依赖 core 与 optional PyAV；不依赖 Qt、app 或 editing
movix.export    可以依赖 core 与 movix.media 公开纯值/API；公开 plan 层不依赖 PyAV、Qt、app 或 editing
movix.compiler  可以依赖 core
movix.editing   只依赖 core 和标准库
movix.ui.viewmodel 可以依赖 core，但不依赖 PySide6
movix.ui.qt     可以依赖 core、纯 ui/viewmodel、app 公开协调/状态 API、media 公开 playback/backend API、PySide6 和现有 optional PyAV 边界
movix.app       可以依赖 core、editing、ui.viewmodel、纯 Python ui intents，以及 movix.media 公开纯值/probe/import/playback API；不得直接依赖 PyAV/PySide6
```

关键不变量：

- Core 是工程真相；ViewModel 和 QGraphicsItem 都不是数据源。
- editing history 只保存平台无关领域数据；回放只能调用 `TimelineEditor` API。
- `TimelineEditSession.is_dirty`继续只表示history cursor与local saved cursor的局部状态，编辑历史不写入Project JSON；`DocumentSession`以完整规范Project snapshot与saved baseline的bytes比较投影`DocumentState.is_dirty`。Timeline edit/undo/redo通过DocumentSession拥有的唯一editing session回调刷新snapshot；B2a增加的可选前置guard在SAVING期间先于Core/history拒绝持久mutation，非history Project mutation必须先调用纯app guard再通过显式刷新入口处理；history cursor不充当document dirty真相。
- 每次编辑、undo 或 redo 后，由 app 从 Core 重建 ViewModel 并刷新 Scene。
- app 对有实际扩展空间的过量向外 trim intent 做保守边界收敛，Core 仍执行最终合法性验证；Qt Scene 不持有 Source range 或 Project 副本。
- 每次编辑、undo 或 redo 后，app 还必须从当前 Project 重新解析 playhead；PreviewRequest 使用单调 generation，陈旧 frame/error 不得覆盖当前状态。
- Qt 不查询 Project、不计算 source/sample time；playhead、播放、加载、frame 与错误保持瞬时，不进入 Project JSON/history。
- Qt 是正式产品 UI 也不改变上述边界；QGraphicsItem、ViewModel、decoder、播放器状态、音频设备和导出进度都不得成为工程真相。
- 路线 B 的 Workspace / Composition 长期架构和 Workspace Lifecycle / Command Delegation目标Contract均已接受；后者于2026-07-27经战略总对话复审。应用级 Workspace 拥有标签集合、顺序、current tab、canonical path registry、聚合 Exit 与全局资源仲裁；每标签拥有 Project Session 语义和稳定 Project Runtime，application Workspace Router只把fresh当前标签命令委托给对应per-tab project command boundary。Contract锁定旧generation exact terminal capability的一次性释放及exact Close/Exit operation owner、operation error / command rejection / invariant三层结果、`CommandId` registry派生scope与组合gate、只在fresh observation/revalidation窗口有效的`object_key`、目标API三类可见性，以及selection/playhead先于switch属于Project Runtime。复用的是现有原子保存、dirty、线性history、stale、typed result和失败回滚语义及测试向量，不强制保留`DocumentSession`、`TimelineEditSession`或`CommandRouter`类；首版约3标签可常驻Widget，物理Qt View常驻不是长期不变量。现有app/export Contract和代码仍保持单活动工程行为，当前105项`movix.app`公共导入面未改变；目标API尚未实现，公开迁移与实现均未授权。

## 4. 当前下一步

R0已审核并提交，仍是当前总需求产品基线。R1a Workspace / Project、R1b Media / Asset Management、R1c Timeline / Editing及第一代Sequence、R1d Preview / Source & Program Monitoring与R1e AI Editing详细产品需求基线均已于2026-07-24通过战略审核。R1f Audio / Mixing详细产品需求基线已于2026-07-25通过战略审核，`OPEN-036`、`OPEN-068`与`OPEN-069`三项Audio产品决定保持锁定。其中`OPEN-036`锁定P0受控专业基础与首次P1五类完成目标，`OPEN-068`锁定stereo节目与显式基础channel mapping，`OPEN-069`锁定首次P1变速音频可懂度优先政策。该基线继续保持Source Media、Project/program mix、Preview Monitoring与Export四类边界，按首次P1完成目标与后续P1/P2分层pan、fades、submix/routing、automation、effects、loudness、变速、多机位和AI Audio。

R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。`OPEN-037`已完整收敛：第一代统一采用受控SDR / BT.709节目色彩目标，missing metadata须由用户绑定准确标签、Asset/Stream、media revision与fresh observation后确认；颜色解释未就绪、conflict、unknown、unsupported或stale时，Source只允许持续明确警告下的受限查看且不得显示为颜色可靠，可靠Program Preview与Export均阻塞，不得用旧frame/cache、默认BT.709、扩展名、分辨率或观感fallback；Program Preview与Export共享同一节目色彩意图，monitor-only辅助、bypass与scopes不进入Project或Export；首次P1只对单个Video Clip提供静态曝光、对比度、手动色温、手动色调、饱和度、reset与临时bypass，不含Track、Sequence master、跨Clip批量、keyframe/automation或高级调色；waveform、RGB Parade与vectorscope只测当前fresh Program节目画面，包含节目色彩意图和已交付Clip校色结果并排除monitor overlay，不提供测量目标切换；第一代和首次P1均无LUT，受控LUT、HDR、广色域及高级调色进入P2，基于画面取样的白平衡辅助与非Program测量对象只登记为版本未定的后续增量。

R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。首次P1锁定Cross Dissolve、Fade From/To Color及严格handles，不自动缩短/冻结/重复/改变节目长度或创建audio crossfade；move/trim破坏既有transition时先阻止，用户明确选择“删除转场后继续”才以一个原子、可撤销事务完成。每个Video Clip固定只有一组Transform和一份Clip Opacity，只有crop/blur/sharpen属于有序effect stack，固定处理顺序为“stack -> Transform -> Clip Opacity与Normal/Multiply/Screen/Overlay合成”；blur/sharpen最多一个静态rectangle/ellipse mask。Reset Blur/Sharpen只重置effect参数并保留关联Mask，Reset Mask只重置Mask参数，Delete Mask只移除Mask，Delete Effect才连同关联Mask删除。只有Transform.position/scale/rotation与Clip Opacity可使用Clip-local keyframe，并支持Hold、Linear、Ease In/Out/In Out及Inspector/Timeline基础单点编辑；动画Reset会确认后删除对应keyframe并恢复默认，split保持所有对应节目帧结果不变。节点、跟踪、mask动画、曲线编辑和第三方plugin继续延期；Titles / Graphics / Captions仍不由R1h拥有或实现。

R1i Titles / Graphics / Captions 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-035 保持锁定。OPEN-035已具体收敛：首次P1提供普通多行Title、一种灵活双行Lower Third、基础rectangle/ellipse/solid background、独立可叠放Title/Graphics Track及Title自身固定Fade In/Out；不接入Video effect或R1h keyframes，不提供花字/模板库、滚动字幕、外部Logo/图片或动态图形模板。Caption支持多语言专用Track、同轨不重叠cue、一条明确主要轨、手工创建与SRT隔离候选原子导入、列表/Timeline编辑和批量检查、Track统一样式、Burn-in与只含文本/时间的SRT sidecar；embedded captions和自动转写完成条件延期。缺失字体/字形只允许持续警告fallback受限预览，fallback不改Project，可靠Burn-in Export阻止，明确字体替换才持久、原子、可撤销；未来AI Caption只能先形成可审阅候选。

R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，OPEN-010、OPEN-040与OPEN-070～OPEN-074保持锁定。`OPEN-010`锁定失败任务并列“重试原任务”与“按当前工程新建导出”；`OPEN-040`锁定首次P1受控用途起步；`OPEN-070`锁定逐文件原子与明确partial success；`OPEN-071`锁定未完成队列仅当前应用会话；`OPEN-072`锁定当前Sequence一组显式In/Out；`OPEN-073`锁定有界近期终态摘要与用户显式保存完整report；`OPEN-074`锁定有效旧冻结请求可创建新目标任务。原目标旧版本是Retry，新目标旧版本与当前工程分别是新任务；未完成队列不跨重启，终态近期摘要独立保留。`EXP-001`继续与SEQ-003、CAN-001、CAN-002及OPEN-039对齐：P0 Export只显示、确认并冻结当前Sequence已保存节目画布，不建立第二份可写画布；当前session-only Canvas是实现/Contract缺口。R1g/OPEN-037的missing color用户确认政策保持权威，当前V2 backend受限BT.709假设只作为历史/legacy技术事实和实现差距，不能成为未来可靠Product Export通过条件。

R1k Performance / Proxy / Cache详细产品需求基线已于2026-07-26通过战略审核。`OPEN-012`复合锁定D-B / S-A / R-B：发布最低M/推荐R双档，R同时作为量化性能验收参考；建议约3个标签、250 Asset、60分钟Sequence、1500 Clip、8V/16A/4 Title/4 Caption及原媒体外至少150GiB任务空间的基础专业软规模；R档/A规模fixture采用B平衡响应完整p50/p95，M档不承担同一组p95。`OPEN-075`–`OPEN-079`分别锁定proxy建议后确认、自适应cache预算、固定前台优先、首次P1仅既有明确消费者的确定性派生，以及近期终态摘要最多20项且最长30天。第一版性能目标和兼容性验收面向主流桌面配置；LoongArch、国产操作系统及其他国产软硬件生态后续独立适配，不由此宣称Windows/Linux完整正式支持矩阵已经确定。共同Requirement继续保持原媒体Export、proxy/cache不改Project、stale隔离、本地派生默认不上传和压力下正确性不降。

Commands / Keyboard / Accessibility详细产品需求基线已于2026-07-26通过战略审核。`OPEN-011`复合锁定B/A：键盘、焦点、文本输入安全、非颜色表达和关键P0读屏路径进入第一代，Windows真实产品窗口是本领域唯一主验收平台，NVDA执行关键P0详细路径、Narrator做基础smoke，正式OS支持版本仍由`REL-002`决定。`OPEN-080`锁定P0固定默认快捷键与首次P1受控修改/冲突/恢复默认；`OPEN-081`锁定主要已交付可见Panel的固定聚焦命令；`OPEN-082`锁定专业基础Timeline键盘等价；`OPEN-083`锁定P0 Track/master meter按需关键摘要及Color scopes真实交付后的首次P1领域摘要。不承诺正式认证、多平台同等支持、完整profile交换或复杂专业空间替代。

Recovery / Diagnostics详细产品需求基线已于2026-07-26通过战略审核。`OPEN-013`复合锁定`C-B / R-B / L-B`：首次dirty后2分钟、持续dirty每5分钟形成usable候选，重要持久修改安静30秒后可提前形成，应用失焦/休眠前存在未覆盖修改且距上次成功候选至少60秒时可尽力补拍；每工程8个、全局80个、最长30天、总预算2GiB，安全空闲为`max(10GiB, recovery卷容量5%)`；Save/Save As后只留最新已覆盖候选7天，clean Close进入安全副本分组，Discard明确选择删除或保留7天。`OPEN-014`复合锁定`S-B / P-B`：日志单文件10MiB、活动加历史总量200MiB、最长30天、最多20个历史；默认日志和Copy摘要使用稳定别名，本地Details可在风险说明后展开完整路径和已过滤受限错误，凭据、token和可识别秘密始终剔除。`OPEN-084`锁定首版只有本地只读Diagnostics、Copy Diagnostic Summary和Open Log Folder，不提供诊断包、自动崩溃报告、自动上传或遥测。

第一代P0/P1详细产品需求写作阶段已经收口：R1a～R1k、Commands / Keyboard / Accessibility与Recovery / Diagnostics详细产品需求基线均已通过战略审核。需求基线完成只表示第一代产品需要什么已经写清，不表示对应产品能力已经实现。

Interchange / Extensibility已提交未来P2详细产品需求可评审稿，但尚未审核为正式基线。`IEX-REQ-*`、`IEX-SC-*`与`IEX-DEC-CAND-*`均只属于评审材料，12项候选全部未选择；`OPEN-041`继续是唯一待决稳定决定，正式进入P2规划前不再推进该领域。

产品负责人已确认当前阶段不需要正式对外发布。`DOC-010`、`REL-001`与`REL-002`继续保持P2 / DEFERRED：不建立Release / Packaging / Platform Support详细需求，不制作正式installer、自动升级、签名、SBOM或发行审批，不承诺正式Windows/Linux/macOS支持矩阵，也不实现系统文件关联或正式分发注册。Account / Cloud Project / Sync、Collaboration与Mobile分别继续按`REL-003`、`REL-004`、`REL-005`延期，不建立详细需求；这些都是既有延期状态的延续，不新增稳定OPEN ID。

当前共有84项连续稳定决定、83项已锁定、1项待决；待决集合仅`OPEN-041`。Requirement ID、优先级和122条总数不变，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 116 / 0 / 6`，不再有行级OPEN。首次P1五类Audio能力、R1g静态基础校色/Program-only三种scopes、R1h Effects范围、R1i图文字幕范围、R1j受控Delivery范围、R1k proxy/cache/有限analysis范围及Commands的首次P1受控快捷键定制/经选择辅助摘要分别是产品完成目标；全部真实交付前不得宣称相应范围完整完成。Project mix、统一历史、多标签runtime、Preview/Export统一mix/color/effects/text语义、Color/Effects/Titles/Captions持久模型、Media原始色彩报告、校色/scopes、automation/effect/speed模型、SRT候选/sidecar、字体/glyph处理、专业Delivery preset/逐项原子多文件/会话队列/显式In/Out/近期摘要与report保存、proxy/cache/limited analysis产品闭环、性能fixture/benchmark、完整命令/焦点/键盘产品路径和真实NVDA/Narrator/视觉验收，以及Recovery/Diagnostics完整产品入口均是实现缺口。当前Core/Project JSON只有早期TextClip/subtitle Track文本与时间基础，没有完整Title/Lower Third/Graphic、字体、布局、样式或Fade语义；Preview/Export仍只有有限top-visible硬切、linked original audio与受限BT.709输出，且明确不处理字幕。独立Source Monitor、正式AI产品入口及候选/局部接受/stale Contract也未实现。

产品负责人已于2026-07-27消除`OPEN-053`与`OPEN-054`在“接受当前媒体”history行为上的同级表述冲突：成功接受形成一个独立Project history事务并dirty，不创建或修改Clip、Timeline placement、Track或A/V link；Undo/Redo只恢复事务记录的expected baseline，不按当前磁盘内容重新接受。该项是一致性澄清，不新增决定、不改变上述统计，也不授权代码。

产品负责人已选择路线 B，`MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md`、ADR-0003与Workspace Lifecycle / Command Delegation目标Contract均已接受，不再继续既有v0.12单活动工程composition、旧E/E2b2d2c3f1或旧v0.12.3接线顺序。**Sequence / Program Architecture与ADR-0004已于2026-07-27经战略总对话审核接受；Architecture/ADR本身不自动授权任何实现。** 已接受方向是Sequence通过引用排他拥有exactly one Timeline graph，同一可变graph在Project内最多一个Sequence owner；trim/placement/Track、audio、text/title/caption、transition/cut及有时间或对象归属的effect/mask/keyframe属于同一graph或graph-owned对象，ProgramSettings只拥有Sequence-global根。平台无关`movix.program`统一产生节目语义和能力需求，并与Program Monitor/Export各自的realtime/offline preflight分离；能力差异不得改写节目。首个产品闭环拆为Model/History、JSON Migration、Program Semantic Evaluation、Consumer Preflight/Adapters、产品接线/验收五个独立授权和验收子批次。

子批次1的`docs/core/SEQUENCE_PROGRAM_MODEL_V0_1.md`与`docs/editing/PROJECT_UNIFIED_HISTORY_V0_1.md`已于2026-07-27经战略总对话审核接受；M1/H1私有foundation已由REVIEW-MH-003于2026-07-28通过战略审核，后续单独授权的M2私有实现也已由REVIEW-M2-001于2026-07-28通过战略审核。M2只完成explicit legacy v0.2 single-Timeline隔离materialization seam：调用方必须给出explicit target与完整ProgramSettings，它不读取或采用main，构造与legacy输入无可写别名且不依赖Project JSON的隔离Core Project，并关联M1 SequenceProgramModel及exact Project/Sequence/graph identity。M3私有settings mutation adapter已由REVIEW-M3-001于2026-07-28通过战略审核：它只在未发布candidate中绑定exact Project/Sequence/graph identity与调用方声明的before ProgramSettings，原子替换完整ProgramSettings；Canvas-only替换保持Sequence与graph identity及全部Timeline领域内容，rate替换在同一candidate同步Timeline rate兼容投影并保持既有Time/TimeRange精确值，成功前执行完整Model、Core、frame alignment与conform校验；输入candidate始终不被原地修改。M1–M3聚焦测试65 passed、`tests/core` 330 passed、`tests/editing` 67 passed、Project JSON + Compiler回归23 passed、全量2297 passed且0 skipped。AUTH-H2-001随后授权H2私有candidate transaction engine；该实现已由REVIEW-H2-001于2026-07-28通过战略审核。通过范围仅包括私有`prepare_project_execute()`、`prepare_project_undo()`、`prepare_project_redo()`、exact correlation、application order与canonical representation分离、undo逆序、Timeline link/Clip依赖顺序、ProgramSettings通过M3 adapter回放、完整隔离的`next_candidate`、`next_history`与`next_project_revision`，以及typed stale/conflict/no-op/Core failure。M1–M3/H1/H2历史聚焦为124 passed、`tests/core` 330 passed、`tests/editing` 90 passed、Project JSON + Compiler回归23 passed、全量2320 passed且0 skipped。

AUTH-H3-001范围内的私有per-tab Project Session test seam已由REVIEW-H3-002于2026-07-28通过战略审核。接受范围包括私有per-tab owner、单一原子published editing state、H2 prepare execute/undo/redo组合、锁内preliminary exact guard、锁外candidate隔离与immutable snapshot、锁内重复final guard/single-use消费/state引用替换、post-commit best-effort observer、完整snapshot/baseline/dirty、纯内存Save/Reopen模拟，以及alias与多session隔离。REVIEW-H3-001是修复前的`Changes Required`裁决，不是最终接受裁决；门禁顺序修复后，跨session、旧base、Save后旧base、已消费/取消和错误identity均在clone/snapshot前返回typed结果，锁外隔离期间base变化由第二次final guard拒绝，live prepared隔离失败保持`transaction_failed`且不消费prepare，最终由REVIEW-H3-002接受。M1–M3/H1–H3聚焦175 passed，`tests/core + tests/editing` 471 passed，Project JSON + Compiler回归23 passed，全量2371 passed且0 skipped；公共API仍保持`movix.core` 40项、`movix.editing` 21项、`movix.app` 105项且唯一。H3仍不是公共API、真实持久化或用户产品能力；它没有完成原生公共`ProjectEditSession` API、DocumentSession/Router/composition直接迁移、真实Save/Open/storage/path registry、Project JSON Migration、Workspace owner或真实revision推进、Compiler、Program Semantic Evaluation、Runtime、Monitoring、Qt或产品接线。已接受的Architecture、ADR、Contract与REVIEW-H3-002都不自动授权这些后继子批次。

`DEC-PROJECT-EDIT-001`（白话：直接建设并切换到原生Project编辑入口，不再维护旧Timeline兼容路线）已于2026-07-28生效：`AUTH-H4-001`停止且未产生代码或提交；不实现`TimelineEditSession` compatibility adapter、H3-backed双路线、legacy standalone保留或兼容history projection。新`Project` / `Sequence` / per-tab `ProjectSession` / unified history是唯一目标真相；旧实现和测试只在能直接符合该模型且不产生影子Project/history/cursor时复用。`AUTH-NPE-D1-001`已于2026-07-29在Sequence Architecture §16.3.1与Unified History §5.3、§13.2–§13.9形成设计：选择`ProjectSession`唯一owner及只能由其`editing`属性取得的`ProjectEditSession` Protocol façade，raw transaction/change与完整history entry保持私有；NPE-I1在Project JSON Migration前只能是private foundation，最终公共面、全部真实调用方和旧Timeline owner删除必须同一原子cutover。`REVIEW-NPE-D1-001`要求的旧façade terminal observation、精确legacy扫描和test-only private preparation返修已由`REVIEW-NPE-D1-002`接受。该接受不授权NPE-I1、Project JSON Migration、真实ProjectSession、调用方迁移、旧代码删除、测试、schema或Qt实现；下一战略门是是否单独授权NPE-I1 private native foundation。

v0.7 结构性编辑可撤销闭环已完成，并通过自动测试和真实 Qt smoke，见 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`。Core 的确定性 `split(..., right_clip_id=...)`、严格原子 `merge_split()`、editing/app 的 delete/split 可撤销历史，以及 Qt 的选中 Clip Delete intent 闭环均已验收。v0.9.4 已在既有 playhead 上增加纯 `clip_id + Time` 的 Ctrl+B split intent；Scene 仍不分配 ID。

v0.8 已完成“平台无关的媒体时间解析与桌面参考预览”，见 `docs/architecture/MOVIX_V2_V0_8_PLAN.md`。Core resolver、语言无关媒体时间向量、app/fake preview、Qt 私有 PyAV 真实媒体参考预览和最终裁剪回归均已有实现与验收记录。v0.8 的 reference-only、mobile-first 和“完成后停止扩张 Qt”属于历史阶段结论，已被当前 desktop-first 正式产品路线替代；不追改 v0.8 历史计划。

v0.9“真实素材导入与关联 A/V 编辑基础”已最终验收完成，并同步 desktop-first Qt 边界与三项战略契约修订。v0.9.1 已实现：

- `ContainerStreamBinding` 明确分离 Core Stream ID 与物理 container stream index；binding 可为空，非空时须自身合法并与 Stream kind 一致。
- VideoStream/AudioStream 保存可独立存在于 unbound Stream 的 `presentation_offset`；VideoStream 还保存显式 `VideoFrameRateMode` 和正交 `VideoDisplayTransform`，Core 不执行 cadence scan。
- Timeline 以 `AVClipLink` 关系实体表达同 Asset 视频/原声音频；校验角色、相同 Timeline range 与共同 Asset presentation range，不要求 binding，bound/unbound/mixed 均合法。
- `link_av_clips()` 与 `insert_linked_av_clips()` 提供查询/创建闭环；单 Clip API 对 linked member 返回 `linked_edit_required`，不会破坏关系。
- AudioClip `source_range` 已演进为连续精确逻辑时间，`sample_rate` 不再拒绝或舍入编辑边界。
- Project JSON v0.2 已成为唯一 writer 格式；legacy v0.1 reader 填充零 offset、unbound、identity transform、无 link，并保留既有合法时间。

v0.9.2 已实现：

- 新建非 Core 的 `movix.media` 探测/导入边界；`[media]` optional runtime 声明 `av>=16,<18`，PyAV 只在 probe 时延迟导入，媒体对象不进入 Core/Project JSON。
- `MediaProbe` 保留所有可用 A/V 全局 index、format ID、首 PTS、精确 normalized offset、ignored stream 和 diagnostics；默认 cadence 不完整扫描并保守输出 unknown，只有显式 `FULL_SCAN` 才按完整 PTS 证据声明 constant/variable。
- `import_probed_asset()` 为每条真实 Stream 建立合法 binding，先构造全部 Core Stream，再一次 `add_asset()`；不自动选第一条流、原声音频或创建 `AVClipLink`。
- `select_bound_stream()` 固定 unbound/index/kind/format ID 的严格选择与 `media_binding_*` 错误；不按唯一流、类型序号或 Core ID 回退。v0.9.4 Qt `RealMediaAdapter` 已按同一顺序迁移，并从纯 PreviewRequest 消费 binding/display transform。
- CC0 真实 fixtures 覆盖 `30000/1001 + 48 kHz` offset、多视频/多音频、video-only、VFR 和 90° display matrix；normalized-probe JSON 向量与 SHA-256 清单已提交。

v0.9.3 已实现：

- `move_linked_av()`、双向 linked trim、`split_linked_av()`、`merge_linked_av_split()` 和 `delete_linked_av()` 以 link 为聚合边界，跨 video/audio Track 构造完整候选 Timeline 后只 replacement 一次。
- move 可分别选择 video/audio target Track；trim、split 和 strict merge 保持共同 Timeline/Asset presentation range，binding 缺失或 mixed 不影响领域结果，VFR/unknown 状态不被重新解释。
- `LinkedAVSplitIds` 固定右侧 video/audio/link 三 ID，左侧三 ID 保留；strict merge 只接受当前可观察状态与 split 完全兼容的 pair，不是通用 merge。
- 所有关联编辑失败保持规范 Project JSON 完全不变；single-Clip API 继续返回 `linked_edit_required`，unlinked 行为不变。
- `movix.linked_av_editing.vector.v0.1` 固定 bound/unbound/mixed、offset、跨 Track、精确 `30000/1001 + 48 kHz` 逻辑 Time、严格 merge 与错误原子性；不计算或保存物理 sample index。

v0.9.4 已完成并最终验收：

- `LinkedAVSnapshot`、五类 linked command、局部冲突、cursor/redo/saved baseline 与精确音频逻辑 Time 已落地；binding 缺失不是 history conflict。
- app 任一成员 intent、双 Track/双 Stream clamp、安全 bootstrap 与 create/open 分支已落地；Asset import 不进入活跃 Timeline history。
- Qt link feedback、Ctrl+B split、严格 binding 多流选择、unbound 错误和 display transform 已落地；bound/unbound sample Projects 位于 `tests/fixtures/media/`。

v0.10“桌面带声音 A/V 同步预览”设计已战略确认；v0.10.1–v0.10.3 已完成，桌面 backend/clock 选择与单设备验证记录见已接受的 `docs/adr/0001-desktop-playback-backend-and-master-clock.md`。详细边界见该 ADR、`docs/architecture/MOVIX_V2_V0_10_PLAN.md`、`docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md` 与 `docs/app/AV_PREVIEW_COORDINATION_V0_1.md`。当前实现以精确有理 ceil 规则映射绝对 Timeline output grid，按 physical PTS 重基 PyAV resampler phase，生成连续 bounded PCM，并以 QAudioSink `processed_duration: Time` observation 接入既有纯端口；不能把 `processedUSecs()` 反推为精确已播放 PCM frame 数。48 kHz stereo Int16 优先及受限 fallback 的每个候选逐一通过 `QAudioDevice.isFormatSupported`。soft/hard sync 与 buffer 数值仍是 v0.10 工程调优默认，不进入 Project/JSON；本次单设备证据未触发调整。任何依赖范围或非调优契约变化仍必须重新战略确认。

v0.9 的完成范围仅为真实素材导入与关联 A/V 编辑基础；不代表带声音预览完成，不代表 MP4 导出完成，也不代表第一代桌面产品闭环完成。

既有实施顺序为：v0.9真实素材导入与关联A/V编辑；v0.10桌面带声音A/V同步预览；v0.11最小硬切MP4导出与首个端到端闭环；v0.12桌面产品UI、工程生命周期与错误恢复。该顺序解释已完成历史与当前 v0.12 包络，不是新的专业 NLE 长期路线。v0.11.3与v0.11已于2026-07-16最终验收完成。当前plan、backend与coordination公开行为分别见`docs/export/EXPORT_PLAN_V0_1.md`、`docs/export/EXPORT_BACKEND_V0_1.md`和`docs/export/EXPORT_COORDINATION_V0_1.md`；`ExportPlan`只冻结Project语义，不冻结源媒体字节，source revision仍无完整内容哈希。当前竖屏输出采用完整fit与black padding，不crop、不stretch；预览尚不模拟所选导出画布。

v0.12“桌面产品UI、工程生命周期与错误恢复”总边界已于2026-07-17获得战略确认，见`docs/architecture/MOVIX_V2_V0_12_PLAN.md`；Batch A至D2b2d3与D2已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称。E0/E0b只读复核确认：New/Open direct terminal 的 Snapshot C 必须在 Router 返回前取得新 READY session 的 editing owner。E1a 已完成该交接的**文档契约**；E1b 已在受限方案 A 内完成 private provider/runtime bundle、任一 fresh READY resolve 的最小 `TimelineEditCoordinator` 惰性物化、同 session identity、一次性 private preview binding seam，以及纯 Python 与 Router 集成回归。E2a已完成既有`TimelineScene`/`TimelineView`的primary Clip selection与drag-active只读Qt观察信号；E2b1已完成私有Qt interaction adapter，把这些观察、QApplication focus和外部窄provider组装为fresh `CommandInteractionContext` callback；E2b2a已完成私有QAction registry，为22个可见route集中投影reason中文、visible/enabled/checked与command_revision防陈旧规则；E2b2b已完成私有单次dispatch bridge，使QAction可以进入普通Router dispatch并在结果后刷新QAction snapshot；E2b2c1已完成私有typed dialog + `REINVOKE_COMMAND` transaction foundation，fake/private dialog port已验证六类请求、取消、overwrite确认、modal observation及fresh普通redispatch；E2b2c2已完成私有native Qt typed dialog adapter，以`QFileDialog`/`QMessageBox`实现既有窄port的纯值映射、路径规范化、独立overwrite确认边界与每次调用后的尽力focus恢复，并通过PySide6 offscreen测试；E2b2d1已完成私有Qt Router token continuation driver，以单一50 ms timer、唯一active document token和latest Router snapshot identity非阻塞驱动DOCUMENT_SWITCH/CLOSE_PROJECT/EXIT_APPLICATION。bundle 仅保存当前 session runtime 引用与外键 identity，DocumentSession 仍是唯一 document truth/attached-child close authority；真实 preview/export 仍只允许在 Router 返回后由 composition staged 创建、校验和 attach。

当前Qt命令链已完成至E2b2d2c3d1私有Product Menu/Toolbar Command Surface：D2b2d3已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称。私有`command_shell_port.py` native port已实现，严格委托三个窄owner、About、系统Open Output与既有terminal-close controller，并保留window/controller exact identity和post-effect refresh/registry/completion顺序。E2b2d2c3a保留Product Shell/Welcome/Editor/close seam设计；E2b2d2c3b已实现私有`product_shell.py`，c2已实现私有`semantic_theme.py`，d1已实现私有`product_commands.py`。E2b2d2c3e1完成最小Canvas / Export composition boundary设计后，E2b2d2c3e2a已实现纯Python private Canvas session foundation，E2b2d2c3e2b已实现不持有Qt对象的private `CommandExportPort` adapter及同session preview/export tuple binding；observation稳定性排除持续变化的progress，仅以status/job/target/error复核语义状态。E2b2d2c3e2c1锁定private Product Canvas / ExportPanel action adapter契约后，E2b2d2c3e2c2已实现一次性严格product observation、exclusive/reversible ExportPanel私有seam和被动`_QtProductExportPanelAdapter`：owner-first semantic选择、registry QAction唯一按钮状态、同一coordinator任务投影、冻结job Canvas与session-bound close/Panel复用均已有真实PySide6 offscreen证据。该adapter仍未进入产品composition；唯一50 ms observation pump未实现，产品路径未实例化legacy `QtExportController`。真实`ExportCoordinator`仍是DocumentSession attached child与唯一export truth。当前Global Toolbar只含New、Open、Undo、Redo、Save、Export；Import因没有`media.import` CommandId而明确省略。实际PySide6 6.11.1相关测试已执行，聚焦测试25 passed、指定Qt/Router组合966 passed、`tests/ui` 467 passed、全量自动测试2196 passed，均为0 skipped、退出码0；当前没有真实product composition或正式产品入口，人工产品验收延期至首次真实Product composition入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险。产品默认主题、QSettings、composition、真实result驱动页面切换、feedback/status和teardown仍未实现；E、v0.12.2和v0.12均未完成，尚未进入或完成v0.12.3。

## 5. 按任务阅读文档

- 盘点、使用或演进`movix.app`公共导入面：先读`docs/app/APP_PYTHON_API_V0_1.md`查找能力族、owner module和详细契约入口；公开名称以`movix.app.__all__`为准，行为仍以对应契约与测试为准
- 修改 Core v0.2 新语义或 API：优先读 `docs/core/TIMELINE_CORE_V0_2.md`、`docs/core/TIMELINE_CORE_PYTHON_API_V0_2.md`；基础语义再回看两份 v0.1 契约
- 修改 Project JSON：优先读 `docs/formats/PROJECT_JSON_V0_2.md`；legacy 语义再回看 `docs/formats/PROJECT_JSON_V0_1.md`
- 修改本地媒体 probe/import、cadence/display 归一化或物理 binding 选择：`docs/media/MEDIA_PROBE_IMPORT_V0_1.md`
- 修改 preview audio 节目解析、sample-grid、physical PTS 或 resampler phase 纯契约：`docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md`
- 修改平台无关 A/V transport 状态、端口、processed-duration master、buffer/sync、EOS、错误、fake 或 editing refresh：`docs/app/AV_PREVIEW_COORDINATION_V0_1.md`
- 设计或实现`.movix`活动DocumentSession、完整dirty baseline、原子保存、工程切换、command-state、新工程edit rate或最小Canvas session/runtime binding：`docs/app/DOCUMENT_LIFECYCLE_V0_1.md`；D2、E1b及既有Qt command foundation、E2b2d2c3e1契约、E2b2d2c3e2a/e2b/e2c2 Canvas state、runtime binding与Panel adapter生命周期已完成；产品composition接线仍须单独授权
- 设计、实现或审核Command Router公共API、payload/result、fresh gate、28条route、dialog/dirty、continuation、truth owner或private CommandExportPort adapter：`docs/app/COMMAND_ROUTING_V0_1.md`；D2、E1b及既有Qt command foundation、E2b2d2c3e1契约、E2b2d2c3e2a Canvas state、E2b2d2c3e2b private adapter/runtime binding与E2b2d2c3e2c2 Product Canvas / ExportPanel action adapter已完成；composition仍待单独授权
- 审核或实现第一代桌面 playback backend、QAudioSink master observation、格式协商、替换触发条件与真实设备证据：`docs/adr/0001-desktop-playback-backend-and-master-clock.md`
- 修改 Simple Plan 或 Compiler：`docs/formats/SIMPLE_PLAN_JSON_V0_1.md`
- 修改 UI、app、editing 或回顾 v0.7：优先读 `docs/architecture/MOVIX_V2_V0_7_PLAN.md`，并按需回顾 `docs/architecture/MOVIX_V2_V0_6_PLAN.md`、`docs/architecture/MOVIX_V2_ARCHITECTURE_V0_2.md`
- 设计或实现媒体时间解析、playhead、Qt 参考预览：`docs/architecture/MOVIX_V2_V0_8_PLAN.md`
- 设计或实现真实媒体探测/导入、物理流绑定、A/V Clip 关系与关联原子编辑：`docs/architecture/MOVIX_V2_V0_9_PLAN.md`
- 设计或实现带声音 A/V 同步预览、audio sample mapping、master clock、buffer/device 与 Qt/PyAV 播放：`docs/architecture/MOVIX_V2_V0_10_PLAN.md`
- 修改平台无关 ExportPlan、RenderSegment、preset、CFR/48 kHz grid、source revision observation纯端口或 vectors：`docs/export/EXPORT_PLAN_V0_1.md`
- 修改typed profile/spec/capability、PyAV offline render、颜色/PTS/audio输入、MP4验证或原子发布：`docs/export/EXPORT_BACKEND_V0_1.md`
- 修改job identity、state/progress、bounded worker、cancel/retry/close、fake或Qt导出入口：`docs/export/EXPORT_COORDINATION_V0_1.md`
- 审核第一代桌面 MP4 codec provider、编码策略、FFmpeg/PyAV build、GPL/LGPL、分发责任和替换条件：`docs/adr/0002-desktop-export-codec-provider-and-distribution.md`；已接受，v0.11最终证据已回写，正式分发责任已延后到未来发布阶段
- 回顾最小硬切MP4导出、媒体revision、codec/mux、原子文件与job生命周期：`docs/architecture/MOVIX_V2_V0_11_PLAN.md`；v0.11.1–v0.11.3与v0.11全阶段均已最终完成
- 设计或审核`.movix`产品文件、Qt产品壳、主题、素材区、Timeline playhead/缩略图、画布预览、原子保存、relink/recovery及Windows/Linux开发兼容边界：`docs/architecture/MOVIX_V2_V0_12_PLAN.md`；E1b私有handoff、E2a Timeline观察信号、E2b1私有interaction adapter、E2b2a私有QAction registry、E2b2b私有dispatch bridge、E2b2c1 typed dialog/reinvoke foundation、E2b2c2 native typed dialog adapter、E2b2d1 Router token continuation driver、E2b2d2b shell effect driver/port foundation、E2b2d2c3e1最小Canvas / Export契约及E2b2d2c3e2c2 Panel action adapter实现已完成；其余实现范围仍须战略总对话授权
- 设计或审核路线 B Workspace、per-tab Project Session/Runtime、current-tab command delegation、global task owner、可重建Qt View、现有类语义/测试向量迁移与旧v0.12 composition替代边界：先读`docs/architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md`与`docs/adr/0003-workspace-per-tab-session-and-composition-ownership.md`；两者已于2026-07-27接受。目标Workspace identity、路径registry/reservation、New/Open/Save/Close/Exit事务、command origin、global Export slot、revision/error/stale与现有API迁移转读`docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md`；该Contract已于2026-07-27经战略总对话复审接受，但尚未实现且不授权实现
- 设计或审核Sequence排他1:1 Timeline graph ownership、标准Timeline内容归属、ProgramSettings owner、Project级统一history/revision、原生Project编辑API与直接调用链迁移、Program Semantic Evaluation与consumer preflight分离、v0.2迁移边界及五子批次产品闭环：读`docs/architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md`与`docs/adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md`；两者已于2026-07-27接受并于2026-07-28由`DEC-PROJECT-EDIT-001`撤回旧Timeline compatibility路线；Architecture/ADR本身不自动授权实现。M1–M3/H1–H3私有实现已分别通过战略审核，AUTH-NPE-D1-001设计已由REVIEW-NPE-D1-002接受；下一战略门是是否单独授权NPE-I1，Project JSON Migration、调用方迁移、Program Semantic Evaluation及后续子批次仍须独立授权
- 审核子批次1目标Model：读`docs/core/SEQUENCE_PROGRAM_MODEL_V0_1.md`；该Contract已于2026-07-27接受，M1私有foundation、M2显式legacy v0.2 single-Timeline隔离materialization seam与M3私有settings mutation adapter均已通过战略审核，其中M3由REVIEW-M3-001于2026-07-28接受。M1–M3都不是公共API、持久化或产品能力
- 审核子批次1统一历史与原生Project编辑迁移：读`docs/editing/PROJECT_UNIFIED_HISTORY_V0_1.md`；该Contract已于2026-07-27接受，H1私有foundation、H2私有candidate transaction engine与H3私有per-tab Project Session test seam均已通过战略审核，其中H2由REVIEW-H2-001、H3最终由REVIEW-H3-002于2026-07-28接受；REVIEW-H3-001是修复前的`Changes Required`。`AUTH-H4-001`已撤回，不再建设compatibility adapter；AUTH-NPE-D1-001设计已补入§5.3、§13.2–§13.9并由REVIEW-NPE-D1-002接受，后继实现仍未授权
- 讨论平台边界或未来原生 Core：`docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md`
- 讨论产品方向：`docs/product/MOVIX_V2_PRODUCT.md`
- 查阅已通过战略审核的正式Import与Project Undo/Redo、Stream确认、revision baseline、无baseline消费与明确接受、Media Panel、重复/变化、offline/Relink/Replace、Stream重选、URI/Save As、代表缩略图、Add交接与P1/P2资产范围：`docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`；R1b Media / Asset Management详细产品需求基线已于2026-07-24通过战略审核，13项Media产品决策保持锁定，不授权实现
- 查阅已通过战略审核的Timeline / Editing与第一代Sequence详细产品需求基线：`docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md`；九项Timeline产品决定保持锁定，审核不授权Architecture、ADR、Contract、Project JSON schema、Workspace composition或实现
- 查阅已通过战略审核的Preview / Source & Program Monitoring详细产品需求基线：`docs/product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`；八项产品决定保持锁定，审核不授权Architecture、ADR、Contract、Project JSON schema、Workspace composition、E2b2d2c3f1或实现
- 查阅已通过战略审核的AI Editing组合式意图入口、受控节目结构action family、scope/baseline/candidate、依赖闭合局部接受、每次Accept一个历史事务、stale不rebase、单active任务与队列、关闭/候选会话、隔离Preview、混合授权、渐进式媒体上下文、标准P1解释、专业影响面板、错误与P1/P2：`docs/product/AI_EDITING_REQUIREMENTS_V0_1.md`；R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定。审核只建立Product / Requirements基线，不授权AI Architecture、ADR、Contract、Project JSON/Simple Plan schema、模型/provider、网络、账号、Workspace composition、E2b2d2c3f1或代码实现
- 查阅已于2026-07-25通过战略审核的Audio / Mixing P0基础平衡、四类音频边界、Preview/Export一致性、history/dirty/stale/多标签及P1/P2专业混音分层：`docs/product/AUDIO_MIXING_REQUIREMENTS_V0_1.md`；`OPEN-036`、`OPEN-068`与`OPEN-069`三项Audio产品决定保持锁定，审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、DSP、mixer graph、automation/effect owner、time-stretch库、composition或代码实现
- R1g Color Management / Grading 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-037 保持锁定。查阅第一代SDR / BT.709输入解释、missing确认、不可信颜色下Source受限警告查看与可靠Program/Export阻塞、统一program color intent、history/dirty/save/stale/多标签、首次P1单Video Clip手动静态基础校色与Program-only三种scopes、P2 LUT/HDR/高级调色边界：`docs/product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md`；审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、色彩库/GPU、scope算法、composition或实现
- R1h Effects / Compositing / Keyframes 详细产品需求基线已于 2026-07-25 通过战略审核，OPEN-032、OPEN-033、OPEN-034 保持锁定。查阅：`docs/product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md`；覆盖首次P1三种transition与handles、每Clip唯一Transform/Opacity、crop/blur/sharpen有序stack、固定处理顺序、Track层级合成与四种blend、blur/sharpen静态mask、四类Clip-local keyframe参数、五种插值、Inspector/Timeline基础编辑、transition原子恢复、Effect/Mask reset与delete边界、split逐帧结果不变、错误和后续内置transition兼容；审核只建立Product / Requirements基线，不授权Effects Architecture/ADR、Contract、Project JSON/Core模型、Preview/Export重构、Qt UI、渲染库/GPU/effect engine、缓存/预渲染、composition、插件接口/SDK、代码实现或其他专业领域任务
- R1i Titles / Graphics / Captions详细产品需求基线已于2026-07-25通过战略审核，OPEN-035保持锁定。查阅：`docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md`；覆盖普通Title、双行Lower Third、基础Graphic、自身Fade、独立图文轨、多语言Caption Track、SRT候选、cue编辑/验证、统一样式、Burn-in/SRT sidecar、字体fallback、花字/资源/动画延期和AI Caption边界；本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core模型、Preview/Export重构、UI、排版/字幕库、字体引擎、GPU、Delivery封装、composition或实现
- R1j Export / Delivery详细产品需求基线已于2026-07-25通过战略审核，OPEN-010、OPEN-040与OPEN-070～OPEN-074保持锁定。查阅：`docs/product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md`；覆盖持久节目画布冻结、本地成片、全Sequence/一组显式In/Out、目标/覆盖、状态/取消/逐项原子发布、Retry/当前工程新建/旧版本新目标、受控用途preset、Burn-in/SRT、当前会话等待队列、近期摘要/显式保存report、可重复性、错误恢复及跨领域交接；本次审核只建立Product / Requirements基线，不授权Architecture、ADR、Contract、Project JSON/Core、Workspace composition、E2b2d2c3f1、UI、Delivery实现或代码
- R1k Performance / Proxy / Cache详细产品需求基线已于2026-07-26通过战略审核。查阅：`docs/product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md`；覆盖M/R设备与主流桌面范围、A基础专业软规模、B平衡响应、proxy建议后确认、自适应cache预算、固定前台优先、首次P1有限analysis、20项/30天摘要、多标签、内存/磁盘/隐私与可重复验收。`OPEN-012`与`OPEN-075`–`OPEN-079`保持锁定；不授权Architecture、ADR、Contract、benchmark、Workspace composition、E2b2d2c3f1、代码、测试或公共API
- Commands / Keyboard / Accessibility详细产品需求基线已于2026-07-26通过战略审核。查阅：`docs/product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md`；覆盖命令入口一致性、当前标签/焦点/modal/文本与IME作用域、鼠标断开P0主路径、固定默认快捷键、固定主要Panel聚焦、专业基础Timeline键盘等价、非颜色表达、P0音频meter按需摘要、关键P0读屏及Windows真实窗口验收。`OPEN-011`与`OPEN-080`–`OPEN-083`保持锁定；不授权Architecture、ADR、Contract、正式OS支持矩阵、无障碍认证、Workspace composition、E2b2d2c3f1、Qt/UI、benchmark、代码、测试或公共API
- Recovery / Diagnostics详细产品需求基线已于2026-07-26通过战略审核。查阅：`docs/product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md`；覆盖Recovery触发、保留、清理、Save/Close/Discard生命周期、Welcome审阅、本地只读Diagnostics、日志轮转/清理、路径脱敏、隐私、键盘与辅助技术。`OPEN-013`、`OPEN-014`与`OPEN-084`保持锁定；不授权Architecture、ADR、Contract、Project JSON/Core、Recovery格式、日志框架/schema/目录、Workspace composition、E2b2d2c3f1、Qt/UI、benchmark、代码、测试、公共API、诊断包、网络发送、遥测或自动崩溃上传
- 查阅未来P2 Interchange / Extensibility详细产品需求可评审稿：`docs/product/INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md`；该稿等待战略审核，不是正式基线，12项`IEX-DEC-CAND-*`均未选择，`OPEN-041`仍是唯一待决稳定决定，正式进入P2规划前不再推进

完整地图见 `docs/DOCUMENTATION_INDEX.md`。

## 6. 测试命令

```powershell
python -m pytest
python -m pytest tests\media
python -m pytest tests\export
python -m pytest tests\media\test_audio_time.py tests\app\test_preview_audio.py tests\app\test_audio_playback_vectors.py
python -m pytest tests\app\test_av_preview_coordinator.py tests\app\test_av_preview_edit_refresh.py tests\app\test_playback_fakes.py
python -m pytest tests\editing
python examples\timeline_viewer.py tests\fixtures\media\preview_project.movix.json
```

UI、Qt、鼠标交互或快捷键改动完成后，自动测试之外必须执行真实 Qt 手动 smoke。

## 7. 文档维护规则

- 本文只保留当前事实、架构不变量、下一步和阅读导航；不追加阶段历史。
- 行为或格式变更时同步更新对应契约；新增长文档时登记到 `DOCUMENTATION_INDEX.md`。
- 完成阶段文档保留为历史设计记录；被替代的结论必须显式标注。
