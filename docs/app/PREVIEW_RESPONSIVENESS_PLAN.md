# Preview 响应性专项优化计划

## 定位与边界

状态：已实施多轨重叠的局部执行优化，用户已通过正式入口人工确认本次优化无问题；专项其他归因与量化对照仍未完成；不是 Product SLA、已接受的架构变更、性能通过证明或专利交底。用户反馈正式窗口中拖动 Timeline 播放头时 Preview 跟不上，连续播放也有可感知卡顿。两条路径分别归因、优化和复验；不因能够播放或应用层无 drop 就宣称流畅，也不因尚未完成人工测试而阻止有自动证据支撑的局部改进。Preview 阶段和发布门仍按 [项目上下文](../PROJECT_CONTEXT.md)判定。

当前可观察语义由 [Preview Product](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[Performance Product](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)（尤其 `PPC-REQ-145`–`151`）、[AV Preview Contract](AV_PREVIEW_COORDINATION_V0_1.md)和 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)拥有。此计划不另建 transport、Program、媒体身份或性能政策 owner；不改变 Project、Export、音画同步及精确 Time 语义。

## 已知事实与待验证假设

- Timeline 拖动更新经 `src/movix/ui/qt/_timeline_quick_adapter.py` 发出 scrub intent，`src/movix/ui/qt/_workspace_preview.py` 随后执行 `AVPreviewCoordinator.seek()`；新 generation 会取消旧工作并清除待处理视频和预取状态。高频 intent 可能使解码反复失效，但当前没有该用户工程的 intent/submit/cancel/accept 比率，不能将它定为唯一根因。
- Rust 视频执行器已有持久 session、有界 speculative work 和过期结果过滤；“每帧重新打开解码器”不是当前实现。最终画面仍经 RGB24 payload、Python/`QImage`、`QPixmap` 和 raster 缩放；各段当前耗时未独立量化，不能预先决定切 GPU 或硬解。
- [Preview workspace 基线](../../tools/perf/preview_workspace_baseline/README.md)保存历史 fixture、指标和 post-fix 观察；后者已消除部分应用层错误 drop/稳定帧清空，却不证明当前正式窗口的物理呈现节奏。已有 Preview 区域像素变化采样是可见更新代理，不是 Preview surface present 或完整掉帧证据。旧样本不可当作本轮前后对照。

## 多轨重叠的已实施局部修复

- 代码确认：旧执行器按物理 source 共享唯一有状态游标，同文件不同源时间片段重叠会反复 seek。native 固定 fixture 回归对照 8 个双层需求（源时间相差 1.2 秒）：单游标需 16 次 seek，分离连续时间映射后共 2 次初始 seek；逐层 PTS 与 RGB payload 相等。该结果证明消除了 seek thrashing，不代表正式窗口 FPS 或用户工程性能。
- 当前实现：物理 source 验证不变，按精确 source/Program 偏移隔离播放游标，cut-prewarm 使用独立 lane；任务完成后回收无效工作集。native worker 解码/RGB 转换不获取 GIL；共享 compositor 复用清零后的累加缓冲，无 display transform 时不复制源 raster。正式规则由 [Effects Contract §7.2](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#72-取消--latest-wins--cache-预算) 拥有。
- 本批不增加 GPU/硬解/降分辨率，不改变像素混合、完整帧身份或现有 app 背压阈值。不同文件的多层仍串行解码，CPU 合成与 Qt raster 呈现仍可能限制吞吐；不宣称专项完成。
- 人工复验：使用正式 `movix PATH_TO_PROJECT` 打开单独保存的本机重叠测试工程（标准 fixture 已恢复，不再承载本机编辑数据）；在物理 Windows console、原窗口大小与 DPI 下重复播放同源错位重叠区，检查画面持续更新、声音连续、暂停恢复/seek/退出重叠区可响应且控制台无 traceback。用户已通过正式入口人工确认本次多轨重叠播放优化无问题（该反馈未逐项声明其余 GUI 场景，不扩大验收范围）；定量前后对照未执行，用户工程分项耗时与 Preview present/FPS 均 `NOT-MEASURED`。
- 自动验证收口（代码基线 `2e4dbda`）：本机工程已逐字节备份并校验 SHA-256，相对媒体同步复制、Core 校验通过；标准 `preview_project.movix.json` 恢复为 HEAD 内容。恢复后 fixture/Program Monitor refresh 聚焦回归通过，完整 pytest 为 **4633 passed、6 skipped、5 warnings，729.11 秒**；native `cargo test` 为 **120 passed**，native 环境检查与生产 loader 导入通过。6 个跳过分别为 5 个不同音频 provider/build 的参考元数据检查、1 个环境不允许创建 symlink 的测试，不是 PySide6 缺失；5 个 warning 均为 Qt seek signal disconnect 警告，未作为错误屏蔽。此前 600 秒运行限制不足以完成全量回归，多标签疑似挂起用例独立及全量运行均通过，未复现死锁。完整自动回归通过不替代物理 GUI、性能量化或发布门。

## 层栈切点的已完成帧交付修复

- 定位：标准 `preview_project.movix.json` 的 `0.52s` 是上层结束、下层继续的 `A+B → A` 切点。真实 Workspace 语义 Driver 冻结 transport clock，先等待完整切后帧进入 native 私有槽，再跨过切点；修复前仍观察到 `LOADING → FRAME`，证明该场景不只是预热不足，而是已完成帧仍多等一次异步交付。
- 实现：Rust 提交时在同一锁内先建立新 serial 的权威身份，再提升完整逐值匹配的已完成帧；bridge 经既有信号在调用内按 frame → finished 顺序交付，worker 只接续游标和回收资源。coordinator 在调用 decoder 前登记 pending，允许同步接受正确清除 pending。未完成/不匹配仍异步加载，不延长旧层画面、不隐藏真实 loading、不改变缓存预算、Program 时间或音频时钟；规则见 [AV Preview §5](AV_PREVIEW_COORDINATION_V0_1.md#5-端口与-fake) 与 [Effects §7.2](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#72-取消--latest-wins--cache-预算)。
- 自动证据：同一真实 Qt 语义回归覆盖预热命中时所有切后发布状态均为 `FRAME`、显示精确 `0.52s` 的单层帧；故意在既有 decoder port 禁用预热时必须如实 `LOADING`，且不得残留双层旧帧。另覆盖同步完成不恢复 phantom pending、完整身份不符/取消/close 不提升与 latest-wins；Project/history/dirty/revision 不变。自动测试不证明物理无闪烁或所有冷解码切点均已预热。
- 验证收口：release native 已重建并安装，环境检查及生产 loader/PyAV 共存通过；Rust **124 passed**，最终聚焦 app/Qt **132 passed**，完整 pytest **4636 passed、6 skipped、5 warnings，626.68 秒**。PySide6 真实执行，6 个跳过仍为 5 个音频 provider/build 参考差异与 1 个 symlink 权限限制，5 个 warning 仍为既有 Qt seek signal disconnect 警告，未屏蔽。新增缓存命中同步 frame/finished 断言已在最终聚焦回归复验，diff/归属与新增文档链接检查通过；任务临时产物在交付前清理，标准 fixture 与本机测试工程未修改。
- 本轮正式 GUI **待用户复验**，不复用前批“多轨重叠播放无问题”作为这个新切点的通过证据。累计清单保留上一节已确认范围，本轮新增项：本地物理 Windows console、原窗口/DPI/默认音频设备，执行 `movix "test/测试用/preview-overlap-local-2e4dbda/preview_overlap_local.movix"`，从上层结束前约 1 秒开始播放并重复穿过退出重叠边界；上层应在边界立即消失、下层继续更新，已准备好的切点不闪“加载中”，无旧上层残影，声音连续、暂停/seek/重新播放/关闭可响应、控制台无 traceback。可另用 `movix tests/fixtures/media/preview_project.movix.json` 检查 `0.52s` 切点。无物理桌面时此项保持 `DEFERRED`；物理 present/FPS 与极端冷解码延迟仍未测量。

## Preview 合成性能优化（2026-10-22）

- 归因：只读打开用户本机 `test/测试用/test02.movix`，第一段为 480×270、16fps 素材，以约 3.85 倍静态缩放合成至 1920×1080、30fps Canvas；无关键帧、转场或有效字幕。真实 Workspace/offscreen + 真实 native/音频 backend 的 16 秒观察记录 35 次 `FRAME → LOADING`、32 次 `hard_video_rebuffer`，位置只推进约 9.98 秒。9 秒临时副本对照仅把 scale 改为 1 即不再出现这两类事件；原设置重复观察仍为 20 次/18 次。工程与素材未修改。
- 实现：共享 Rust compositor 对单层 RGB 或特效处理后的 RGBA 图层直接生成最终 Canvas，覆盖 Clip rotation 与混合模式（透明底上的单层混合仍由原公式决定），省去全画布 `f64` 累加缓冲与二次遍历；轴对齐图层预计算列坐标，内部四 tap 采用确定边界的 RGB/RGBA 取样，边缘仍复用原透明边界取样。RGBA 分支按各 tap 的真实 alpha 累积 coverage，保持裁剪透明区域、模糊边缘和遮罩。空 Canvas 直接分配规范黑底。多层与转场共用快速取样，Normal 模式不计算无用的 backdrop 除法，转场权重在像素循环外转换。保持四 tap 顺序、coverage/opacity、单次量化、颜色/display transform、资源上限；不改变公共 API、Program、Preview 状态机、同步阈值或 Export 输出规格。
- 大画布计算：compositor 内部用标准库 scoped threads 分配互不重叠的行段，每次至多 `min(可用 CPU 数, 8)` 个临时 worker（2026-11-06 由固定 4 提高，见下节），小画布仍原线程执行；组内/层间顺序不变，每次调用返回前 join 全部 worker。原 cancellation callback（可能持有 Python GIL）只由原调用线程轮询，worker 只读原子取消标记；没有新帧队列、长期线程池、第二播放调度器或外部依赖。相同行段机制覆盖单层、通用图层、转场及最终量化；线程启动/执行失败走既有 image conversion failure 边界。
- 对照：同机、同一真实源帧、相同原工程参数，12 次共享合成调用中位数从 98.72ms 降至约 26.54ms。两次各 16 秒的原工程回放均无 `hard_video_rebuffer`，位置推进 15.46/15.43 秒，`FRAME → LOADING` 分别为 1/0 次（第一轮一次约 32ms）。采样沿用现有工具的被动 owner instrumentation；由于工具仍查询旧播放按钮名，诊断进程仅把按钮查找改为当前 `movix-preview-play-pause`，实际 Play 经 `WorkspaceDriver` 触发。上述为应用级/offscreen 观察，不是物理 present、声音或全负载性能承诺。
- 特效补齐：首轮只优化 RGB，用户复验发现添加任意特效后再次频繁加载；代码确认 enabled effect 会生成 RGBA 并绕过首轮路径。扩展后，以同一真实源帧、原 scale/Canvas，Crop left=0.1、Blur radius=4、Sharpen amount=1 各 6 次热调用中位数分别由 87.66/87.58/91.59ms 降至 27.12/31.64/34.10ms，三幅完整 1080p 输出与优化前逐字节一致。三种特效各自注入只读原工程的任务临时副本，经真实 Workspace 语义 Driver 连续播放 12 秒，均无 `FRAME → LOADING`、late video drop 或 `hard_video_rebuffer`；Crop 一轮另有一次 `audio_output_underrun`，不将其隐去或宣称声音通过。原工程保存内容没有这些效果，故本次代表性参数不等于用户未保存的全部参数或特效叠加负载。
- 通用路径对照：同机同一真实素材、相同 scale 与 1080p Canvas，各 6 次热调用中位数：普通单层 23.89→11.27ms、旋转 1° 81.30→16.38ms、单层 Multiply 82.04→11.26ms、双层 Normal 138.95→48.45ms、50% Cross Dissolve 146.79→48.10ms、50% Fade 107.93→40.13ms、空 Canvas 38.52→2.07ms；七种完整输出与本批修改前逐字节一致。旋转/Multiply/双层/10秒 Fade/10秒 Cross Dissolve 各经真实 Workspace Driver 播放 12 秒，均无 `hard_video_rebuffer`；旋转一轮有一次 late drop 与 `FRAME → LOADING`，其余四类为零。双层/转场的单次合成仍超过 30fps 的 33ms 帧预算，不能据此声称所有组合达到严格实时帧率；物理 present、声音和更高分辨率/更多层的容量仍未测量。
- 回归：新增 216 组缩放/透明度/PAR/display rotation/位移逐字节对照、24 组特效/顺序叠加/feather·invert ellipse mask 对照，以及大画布旋转/混合结果、行段绝对坐标、caller-only 取消、worker failure/join 回归，并验证极端离屏坐标；完整 Rust 173 项通过。共享合成、转场/effect、真实 Export、Preview 像素与稳定帧、字幕/图文黑底、真实解码/预取/硬切/close、A/V coordinator 聚焦 Python 回归 231 项通过，无跳过。release native 已重建安装。原工程和本机媒体不转成 fixture；任务临时原始数据不作为长期契约。
- 如需物理复验：重启正式 `movix "test/测试用/test02.movix"`，从第一段中间连续播放，检查加载提示、声音连续性、Pause/Resume/seek 及控制台 traceback；本轮自动证据不覆盖物理声音、DPI 或正式 Preview present interval。

## 解码线程预算与被否决的硬件路线（2026-11-05）

- 归因：native Preview 解码 session 在 `avcodec_open2` 之前没有设置 `thread_count`/`thread_type`，
  FFmpeg 因此使用自己的单线程默认值，4K H.264 的解码+RGB24 转换在真实素材上约 57 ms/帧（≈17 fps）。
- 实现：`native/movix_native/src/session.rs` 在打开 decoder 之前显式设置
  `thread_count = clamp(cores, 1, 8)` 与 `FF_THREAD_FRAME | FF_THREAD_SLICE`，并复用同一个 RGB24
  输出帧（每次转换不再分配 24 MB）。同机同素材三次中位：**57.3 ms → 50.2 ms/帧**（≈17→20 fps）。
  该预算独立于 `movix.media._decode_budget` 的后台预算（后者服务完整校验与 filmstrip），
  因为 Preview 是交互路径。`cargo test --release` 225 项与真实 Preview session 回归通过。
- 被否决：本机 PyAV `d3d11va` 对同一 4K 素材为 **41.3 ms/帧**，同 FFmpeg 软件解码为 **24.1 ms/帧**，
  即 4K NV12 回读 + 转换的开销超过解码收益。因此本轮**不**引入硬件解码、第二 backend 或能力选择
  shadow owner；只在目标素材由软件解码确实无法实时（如 10-bit HEVC/AV1）时重开。
- 该条当时的“50.2 ms/20 fps”测的是 `open_preview_video_session`（只服务转场准入），**不是正式播放路径**；
  正式路径的真实成本与后续修复见下一节，本条的播放结论已被取代。

## 正式 Preview 帧路径测量与交互优先（2026-11-06）

- 归因：正式 Preview 由 Rust `NativeVideoExecutor` 解码与共享 compositor 合成，再经 Qt 桥接成 `QImage`
  并缩放绘制。逐段测量（同机、4K 3840×2088 30 fps 真实素材、4K 画布 1:1、视口 1280×720，3 个冷进程
  × 90 帧）显示改动前原生侧 71.6 ms/帧，其中 **compositor 51.8 ms**——单层满画布 1:1 仍走逐像素
  `f64` 双线性路径，且 `prepare_layer` 每帧做两次 24 MB 克隆；Qt 桥接另有 19.7 ms（`bytes(payload)`
  与 `QImage.copy()` 两份拷贝）。
- 实现：①`compose_single_layer` 增加可证明恒等的快速路径（画布尺寸一致、scale 1、PAR 1、无旋转、
  无 Clip 镜像、无特效/混合），按行段 `copy_from_slice`，opacity≠1 时沿用同一
  `clamp_round_half_up(source*opacity)` 公式；②`PreparedLayer.payload` 改为 `Cow<[u8]>`，未变换/
  无 grade/LUT/effects 时借用解码栅格；③native 交付新增 `bytearray` 缓冲（`PyByteArray::new` 仍复制
  一次 Rust payload，消除的是随后 `QImage` 的那次拷贝），由 `QtAVPreviewFrame.raster` 与之同寿命保活，
  `QImage` 不再 `.copy()`。
- 结果（warm，p50/p95）：4K 画布空闲 26.5/29.2–30.7 ms（37.7 fps），并发真实 `FULL_SCAN`
  26.8–27.6/29.3–30.6 ms；33.3 ms 节拍跑 120 帧时每帧都在预算内完成（节拍余量 p50 5.35 ms、
  p95 7.66 ms），只有冷启动首帧 216–228 ms 超出。分段：I/O 0.13 ms、YUV→RGB24 3.4 ms、
  RGB24 拷贝 3.4–3.5 ms、compositor 2.4 ms、原生侧合计 18.0–18.3 ms、Qt 桥接 4.3 ms、监视器绘制 4.0 ms。
- 未达成：1080p 画布把 4K 源重采样下去时 p95 35.9–36.0 ms（compositor 逐像素双线性 11.6–12.1 ms）；
  原生侧约 8.8 ms 落在 `avcodec_send_packet`/队列等待且当前计数器未细分；跨语言 24 MB 边界的 3.9–4.3 ms
  若要继续降低需要共享缓冲所有权协议。证据与完整表格见
  [优化计划 §13](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md)。
- 交互优先：`movix.media` 的 `InteractiveDecodeLease` / `wait_for_background_decode_turn` 是全局规则；
  正式 Preview 在 Qt 解码桥按在飞请求持租约，`FULL_SCAN`/filmstrip 预取/代表缩略图在解码前让位
  （0.25 s 上界，保证扫描仍推进）。它不改变 Preview 的 generation/serial 接受权、迟到丢弃或音频路径。
- 证据边界：以上为 offscreen `QGuiApplication` + 语义 Driver 诊断，不含物理 present、DPI、RHI、
  声音与系统级调度；未宣称剪映或 FilmCraft 等效。

## 1920×1080 工程播放收口（2026-11-06）

- 剩余缺口：4K 素材放进 1920×1080 工程（Clip `scale = 1/2`）时，compose 逐像素双线性占 12 ms，
  warm p95 36 ms，超过 30 fps 的 33.3 ms 预算。
- 依赖评估（先做，避免自造第二套缩放）：项目唯一缩放依赖 ffmpeg/libswscale 在同机同一栅格上与
  Contract 取样**逐字节不同**（6 183 264/6 220 800 字节，max |Δ| = 223），且同条件更慢（25.1 vs 15.9 ms），
  因此不替换、不新增依赖。
- 实现（像素逐字节不变）：①轴对齐循环逐列/逐行提升权重、每行只读一次源行段、`coverage` 恰为 1.0 时
  省去除法；②行段 worker 上限 4 → `min(CPU, 8)`（小画布仍串行、行段仍互不重叠、仍每次 join）；
  ③精确对半相位（`fx = fy = 0.5`）用整数四分之一和内核（0.25 是精确二进制小数，四数与中间和都在 f64
  中精确，等价于规范求和）。compose 12.0 → 5.8–6.2 ms。通用路径（旋转/亚像素/effect RGBA/边缘/转场/
  混合）不变。
- 回归：新增 1 万组以上差分矩阵（源尺寸/画布/非整数缩放/亚像素位置/像素比/不透明度/镜像），参考实现
  直接调用未改动的通用取样；外加 effect RGBA 路径、二分相位精确四分之一和、快速路径退出条件。
  `cargo test` 230 passed；shared compositor / preview / filmstrip / export 聚焦 Python 回归 151 passed。
- 测量（3 独立进程 × 30 s，30 fps 节拍 900 帧，4K 源→1080p 画布）：cold 220.0–224.3 ms；
  warm p50 26.53–26.84、p95 28.55–29.12、p99 29.39–30.05 ms；超预算 0–1/899（≤0.11 %），
  最长连续 1；并发真实 `FULL_SCAN` 三组同水平（p99 29.39–29.75 ms）。4K 画布 1:1 回归
  p50 28.76 / p95 31.51 / p99 32.40，超预算 0/899。同批 Timeline 首图 158 ms、铺满 661 ms（空闲）/
  216 ms、878 ms（并发扫描）保持达标。
- 仍不宣称：物理 present/DPI/RHI、物理声音与 FilmCraft 等效；尾部对机器状态敏感（后台构建时同构建
  曾测得 p95 32–34 ms），"零合成"探针的 p95 26.7 ms 说明剩余尾部来自解码管线与系统调度。

## 预览分辨率分档与自动质量（2026-11-06 交付）

- 归因（§1920×1080 工程播放收口的后续）：4K 素材进入 4K 或 1080p 工程时，每帧仍要
  付出全分辨率 YUV→RGB 转换、24 MB RGB24 复制与跨语言交接，再在画布上重采样；
  这些字节量与显示尺寸无关。监视器实际只画 canvas rect × DPR 的像素，比它更高的
  渲染栅格对用户不可见，却全程付费。
- 实现（单一投影，owner 见 [Effects §7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、
  [A/V Preview §4.4](AV_PREVIEW_COORDINATION_V0_1.md)）：一个精确 `raster_scale ∈ (0,1]`
  同时作用于 ①`swscale` 的 RGB24 输出栅格（YUV→RGB 与缩放一次完成，绝不先生成整幅
  4K RGB24）②compositor 的画布显示光栅与中心 ③Clip `position`（画布像素）
  ④`blur radius`（源显示像素）；`scale`/旋转/镜像/归一化 crop·mask·key/opacity/blend/
  转场权重与精确 sample/PTS 不变。`S = 1` 与既有行为逐字节相同（Export 永远 `S = 1`）。
- 数据实际在哪些阶段减少：源解码后的 RGB24 字节（4K → 1/2 = 6 MB/帧，1/4 = 1.5 MB/帧）、
  色彩转换输出像素、同尺寸复制、compositor 输出像素与写入量、跨语言交付字节、
  `QImage`/pixmap 与监视器缩放源尺寸。**软件解码本身不减少**（H.264 必须解出整帧），
  本条不把显示降采样描述为“降低解码分辨率”。
- 自动策略（阈值与理由见 Effects §7.5）：上限 = 覆盖监视器物理像素的最小档位
  （无监视器尺寸时取规范栅格，保持既有行为）；交互期按正式请求耗时（发出 demand →
  接受该 demand 帧）与积压（显示画面落后 transport 的编辑帧数）降档；12 个样本中
  ≥ 9 个超预算才降一档，积压 ≥ 2 帧持续 150 ms 也算持续超支，250 ms 冷却、
  降档后 750 ms 才允许回升，暂停/交互稳定 250 ms 后回到上限。全部时间来自既有
  `PlaybackClockPort`；Qt 只投影选择器与当前档位反馈，不新增定时器或第二调度器。
- 测量工具：`tools/perf/preview_quality_baseline/main.py`（不进默认 pytest）走生产
  `NativeVideoExecutor` + 真实 Qt 桥接 + 真实监视器缩放绘制，输出 JSON 与分项阶段耗时；
  同机同素材对比 `完整 / 1/2 / 1/4`、`1920×1080` 与 `3840×2088` 工程、连续播放与
  generation 递增的 seek 突发。`自动` 的档位决策本身由确定性 Clock/port 单测覆盖
  （`tests/app/test_preview_quality.py`、`tests/app/test_av_preview_quality.py`），真实
  监视器上限与档位切换由真实 Workspace 语义 Driver 覆盖
  （`tests/ui/test_qt_preview_quality_semantic.py`）。

- 测量结果（同机、同一真实素材 `C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`
  3840×2088 / 30 fps / 1.02 GB / H.264，监视器绘制栅格 1280×720，每档 90 帧 paced 30 fps，
  两次独立运行；数值为两次中的第一次，第二次见重复性）：
  | 工程画布 | 档位 | 交付栅格 | 交付字节/帧 | p50 | p95 | p99 | 持续吞吐 | 超预算 |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | 1920×1080 | 完整 | 1920×1080 | 6.22 MB | 23.75 ms | 25.49 ms | 27.15 ms | 42 fps | 1/90（冷首帧） |
  | 1920×1080 | 1/2 | 960×540 | 1.56 MB | 13.53 ms | 14.98 ms | 17.22 ms | 74 fps | 1/90 |
  | 1920×1080 | 1/4 | 480×270 | 0.39 MB | 7.24 ms | 8.44 ms | 9.14 ms | 138 fps | 1/90 |
  | 3840×2088 | 完整 | 3840×2088 | 24.05 MB | 26.54 ms | 28.53 ms | 30.53 ms | 38 fps | 1/90 |
  | 3840×2088 | 1/2 | 1920×1044 | 6.01 MB | 14.25 ms | 16.34 ms | 18.92 ms | 70 fps | 1/90 |
  | 3840×2088 | 1/4 | 960×522 | 1.50 MB | 8.08 ms | 9.03 ms | 10.17 ms | 124 fps | 1/90 |
  唯一超预算帧在每个档位都是同一张冷首帧（200–224 ms），其余帧全部在 33.3 ms 预算内。
- 分项（executor 自有计数器，每帧均值，1920×1080 画布）：`io` 0.14–0.17 ms；
  `color_conversion` 完整 3.02 ms → 1/2 8.92 ms（`swscale` 现在**同时**做 YUV→RGB 与缩放，
  输出像素更少但每个输出像素多一次重采样）→ 1/4 4.64 ms；`rgb24_copy` 3.53 → 0.37 → 0.11 ms；
  `compositor` 5.41 → 1.99 → 1.02 ms（4K 画布：2.45 → 1.63 → 1.41 ms）。因此**早期减量**发生在
  “解码后 RGB24 栅格”这一层：24 MB/帧 的全分辨率转换与复制从未发生，而不是先做完整 4K 转换再末端缩小。
  计数器不细分 `avcodec_send_packet`/队列等待（`decode` 近 0 属既有计数缺口），所以每帧总成本
  以 wall p50/p95 为准，不用分项之和冒充。软件 H.264 解码本身每帧成本不随档位下降（如实保留）。
- 连续 seek（30 次 generation 递增、非单调目标）：p50 149.3 / 141.1 / 135.1 ms（1080p 画布
  完整 / 1/2 / 1/4），4K 画布 150.9 / 140.6 / 135.9 ms；这一项由 decoder seek + 4K 解码主导，
  档位只带来约 9% 改善，**不**宣称 seek 延迟按比例下降。
- 暂停补交清晰画面：在同一 Program 时刻发出清晰档 demand 的成本，1/4 档 6.5 ms、1/2 档 17.1 ms、
  完整档 343.7 ms（1080p 画布；4K 画布 6.5 / 18.7 / 336.6 ms）。完整档的数值含一次冷 seek+全分辨率
  解码，是“补交清晰画面”的真实上限，不是稳态播放成本。
- 并发既有后台校验（同一 1.02 GB 素材在后台跑 `FULL_SCAN`，1920×1080 画布 90 帧）：
  | 档位 | p50 | p95 | 超预算比例 | 持续吞吐 |
  | --- | --- | --- | --- | --- |
  | 完整 | 38.19 ms | 44.51 ms | 83/90（92.2%） | 26 fps |
  | 1/2 | 18.72 ms | 22.68 ms | 1/90 | 53 fps |
  | 1/4 | 9.50 ms | 12.95 ms | 1/90 | 105 fps |
  这正是自动策略的目标场景：完整档在真实后台校验并发下**无法**维持 30 fps，1/2 与 1/4 仍有大量余量，
  因此“按实测耗时/积压降档”有可复现依据（策略本身的判定由确定性单测锁住）。
- 重复性：两次独立运行的 p50 差异 ≤ 0.5 ms、p95 差异 ≤ 0.4 ms（每个画布/档位组合），
  档位间差异（≥ 6 ms、≥ 2.6 倍吞吐）远大于运行噪声；测量期间无其他构建/扫描负载（除显式
  并发校验那一组）。进程 RSS：裸工具进程 57.5 MB → 峰值 149.7 MB（单会话 90 帧，不含完整
  Workspace）；每帧交付字节从 24.05 MB 降到 1.50 MB 是资源量下降的直接量。
- 复现命令：
  ```powershell
  python tools/perf/preview_quality_baseline/main.py --frames 90 --seek-frames 30
  python tools/perf/preview_quality_baseline/main.py --frames 90 --canvases 1920x1080 --concurrent-full-scan
  ```
- 证据边界：offscreen 真实 Workspace 监视器绘制栅格，不是物理 present/swap interval、DPI、RHI/GPU
  或物理声音；单层单源、软件解码、无 proxy/SIMD/第二 backend；4K 工程的“自动”档位在真实
  Workspace 上由 `tests/ui/test_qt_preview_quality_semantic.py` 的监视器像素用例覆盖，本轮未对
  1 GB 4K 素材再跑一遍完整 Workspace 自动策略长录制。

### 复审回流：三处已确认阻塞（2026-11-06 修复）

- **暂停 seek/scrub 的自动策略未被调度**：根因是 Qt 控制器只在“播放/缓冲中”或
  `quality_settle_pending` 时启动同一个 pump；自动档位初始就等于上限时没有待补交画面，
  因此暂停连续 seek 即使累计足够超预算证据也不会 tick。修复是在既有调度 owner 内新增
  `AVPreviewCoordinator.quality_pump_pending`（上限待补交 **或** 最近一次交互仍在 `settle`
  窗口内），控制器改用它决定同一个 QTimer 的启停；策略评估、降档与结束后的 settle 都仍在
  `pump()` 的同一条精确时钟上，交互窗口到期即停表，未新增第二调度器。会话初始的“无交互”
  显式表示为 `_last_interaction_at = None`，因此打开工程不会凭空产生唤醒窗口。
- **monitor zoom 未更新自动上限**：根因是 `_on_monitor_zoom_changed` 只改 canvas rect，
  没有重新发布 `monitor_display_pixels`。修复让 zoom 与既有 resize/DPR 一样走同一条
  `canvas rect × DPR` 上报，并保持同值去重；一次上报若因反馈文字重排触发嵌套测量，只
  补测一次而不是重入或无限重发。手动档位仍完全绕过上限。
- **无视频层画面切档后不重新生成**：根因是 `QtAVPreviewController._deliver_program_canvas_frame`
  只在 `LOADING` 时合成，而切档保留旧帧后协调器状态为 `FRAME`。修复按“当前 demand 与已接受帧
  的完整身份（含 `raster_scale`）+ 面板是否已在显示该帧”判定补交：同步重新合成一次、
  沿用既有 generation/stale 接受权，旧像素在新帧到达前保持显示（不闪黑），合成期间的重入
  由既有守卫抑制。面板一侧同时收紧接受规则：交付必须是协调器已接受的那一帧完整身份，
  同刻同贡献的旧档位像素只用于继续显示，因此迟到的低档画布帧不再覆盖已接受的清晰帧。
- **回归（先证明修复前失败）**：`tests/ui/test_qt_preview_quality_semantic.py` 新增暂停连续
  seek 用例（真实 playhead 拖动 + 冻结既有时钟 port + 既有 video-decoder port 的有界延后，
  断言同一 pump 在交互期启动、累计超预算后降档、释放后回到上限并停表；不手动调用 pump）
  与真实 Inspector 缩放控件用例（0.5×/2×/返回 Fit 的自动档位、实际交付尺寸、去重与手动档位
  稳定）；`tests/ui/test_qt_preview_caption_black_gap.py` 新增字幕 gap 画布帧的 1/4→完整
  切档（尺寸、身份、不闪黑、迟到低档拒绝）与自动上限回升起落；`tests/app/test_av_preview_quality.py`
  锁定 `quality_pump_pending` 的暂停窗口/手动档位语义。修复前三者分别以“timer 未启动 →
  从未降档”“上报仍为旧值”“接受帧仍为 480×270”失败。
- **顺带修正的测试竞态**：`tests/ui/test_qt_preview_bounded_lookahead.py` 原断言在播放启动后
  读取两个独立样本；当首个解码超过约 3 个编辑帧时当前 demand 落在 overlay 起点前一帧，
  按设计没有同层栈 lookahead。改为一次观察快照并等待可用 lookahead，语义不变。
- **字幕 gap 播放证据是墙钟竞态（复审第 4 项，2026-11-06 修复，无生产代码改动）**：
  `test_playback_through_the_gap_paints_the_cue` 原先从 `16/25 s` 起播放并用墙钟 pump
  观察 `qt_av_frame`。该 cue 只覆盖 `[17/25, 23/25)`（25 fps 下 240 ms），而每次 pump 的
  真实成本包含一次全档位画布合成与面板绘制；机器负载升高时相邻两次 pump 的 Program 位置
  可以相距 0.4 s 以上，于是 `17/25..23/25` 的 demand 从未被解析、派生画布帧从未生成
  （播放本就按 late-drop 跳过跟不上节拍的帧，绝不把旧帧冒充成新时刻）。证据：pump 追踪显示
  6 秒内仅 14 次 pump、落在 cue 内的请求 **0** 次；10 个满载进程下旧断言 3/3 失败，
  失败信息与复审一致（`Timed out waiting for a caption-only Program frame during playback`，
  最后一次观察 `None`）。把该用例改为确定性验证：仍由真实 Play 按钮发起、真实控制器 pump
  推进、真实共享画布/字幕 stage 合成与面板显示，只把会话时钟换成既有 `PlaybackClockPort`
  的实现并逐步推进（每步等真实 pump 消费），断言 cue 的**每一个**编辑帧都作为当前 demand
  的已接受画布帧被显示、像素带内 >500 而带外为 0、离开 cue 后回到无 cue 的 gap 且不留残帧，
  并断言同一 Program 时刻的暂停 demand 产出**逐字节相同**的像素。同一负载条件下新用例
  3/3 通过；负向对照（临时停用派生画布帧交付）时 0 帧出现，证明断言确实依赖生产路径。
  边界：该证据是真实 Workspace + 精确时钟的分帧证据，不宣称物理实时节拍。
- **迟到低档画布帧的证据边界（复审第 5 项）**：该断言不再经由解码器私有对象发送
  `qt_frame_ready`，也不再用固定 `sleep` 等待。迟到帧通过既有公开 Preview 交付入口
  （`QtAVPreviewController.accept_qt_video_frame`，真实 decoder adapter 信号所连接的同一
  slot）注入，协调器与面板仍各自执行自己的 generation/档位接受规则；交付是同步的，因此
  断言使用有界条件等待加一次事件循环排空，而不是定时器。负向对照（临时恢复返修前的宽松
  面板接受规则）下同一注入会把画面换成 1/4 档 `480×270`，证明该断言仍承重。

## 本轮测量与判断

1. 固定可重现、合法且不含本机私有数据的工程/媒体，以及正式 `movix` 的同一设备、窗口大小、DPI、显示刷新率、素材 codec/分辨率/帧率、原媒体路径、冷/热状态和后台竞争条件。优先用已有 `tests/fixtures/media/preview_project.movix.json` 与可用媒体；用户的 `test/测试用/test02.movix` 和 `movix-debug.log` 只读且不得转为 fixture。不可重现用户负载时如实报告代表性差异。
2. 分别采集暂停状态快速/慢速/反向拖动及松手、普通连续播放、硬切附近连续播放；记录输入接受、请求提交/取消/完成/接受、generation、队列等待、session seek/decode、像素转换与复制、Qt 交接、面板更新的时间线与 p50/p95、事件数。播放另报 late drop、hard rebuffer、音频 underrun 和音画同步；只在可靠归属于 Preview 的测量可用时报告物理 present interval。测量开销和缺失阶段需注明。
3. 同条件重复前后样本，原始结果在任务期间写入 `tests/.tmp/<task-id>/`，任务结束前按仓库规则清理；确需长期保留的固定工具及正式证据经审查进入 `tools/perf/` 既有 owner。不得把 offscreen、Timeline `QQuickView` 的 DXGI present 或像素变化代理写成 Preview surface present。没有可信测量时标记 `NOT-MEASURED`，不臆造固定数值 SLA。

## 优化顺序

| 阶段 | 待验证的改动方向 | 停止线及接受证据 |
| --- | --- | --- |
| A：拖动请求 | 在 Qt intent 边界研究合并尚未执行的重复/过期 scrub 目标，保持播放头输入反馈；松手时请求精确目标。先用实测取消率和交付延迟判断是否值得修改。 | 不放宽 generation、asset/binding/revision、Program 贡献匹配；不将旧帧当作新目标。自动回归覆盖快速/反向拖动、松手、seek 失败、暂停/播放切换及 close；同条件对比输入到准确画面接受。 |
| B：连续播放 | 根据分项数据定位 Rust 队列/seek/decode、Qt 交接、像素复制/缩放或事件循环占用中的主要成本，只改实测主因。 | 保持准确帧、Program 语义和 A/V sync；同时报告接受节奏、drop、buffer、音频 underrun 和资源使用，不以减少正确帧或隐藏失败换取表面流畅。 |
| C：显示架构（条件性） | 只有 B 证明 CPU raster/复制或物理呈现是主因时，评估减少复制、上传或 GPU surface 路线；涉及长期 owner/依赖/呈现边界时先走设计决策。 | 保持单一正式 Preview 路径和正确性；无证据不引入第二 renderer、兼容 fallback、候选公共 API 或 Project schema 变更。 |

每轮先记录假设与前测，再做一项聚焦修改、自动回归和同条件后测，最后记保留/撤回及原因。只有确实触及公开语义时更新对应 Contract/Product；本计划不自动授权跨 owner 切换。

## 验证与交付

- 代码验证：受影响 app、native、Qt 语义 Driver 和依赖方向测试按实际改动选择；seek/scrub 的精确 Time、generation 失效、硬切、音频持续性、关闭/切标签和非工程副作用必须保持。`git diff --check` 与工作区归属审计不可省略。
- GUI：自动证据后，正式 Windows 物理桌面用 `movix` 对同一素材做短时快速/慢速拖动、松手、连续播放和硬切观察，记录窗口/DPI、可见结果及控制台错误。若当前无正式桌面条件，标为 `DEFERRED`；不以 offscreen 或工具窗口替代，不要求用户为每个局部改动跑全部历史清单。
- 阶段出口：拖动和播放都要有独立前后对照、正确性回归及用户可见的验收状态；严格物理 Preview present 未量化时仍保留该证据缺口。专项完成不自动关闭 Preview 首个里程碑或发布门。

专利想法不写入本计划作为事实；只有出现可描述、可复现、相对已知方案具有明确差异的技术方法和对照数据时，另做现有技术检索与专业评估。

## 4K 交互收口（2026-11-08）

- 交互期间的让位从「有界租约」升级为「引用计数暂停」：`movix.media.BackgroundDecodePause` 在 scrub
  与播放期间完全停住 `FULL_SCAN`、Timeline 预取与代表缩略图；可见 Timeline 格子与 Preview 本身不受
  影响，取消中的 worker 不会被闸门挂住，关闭标签必然释放。
- 最新 seek 优先沿用既有合并（generation/serial/stale 规则不变），合并窗口收口到 50 ms。
- 新增 revision 绑定的 Preview GOP 帧缓存（`PreviewFrameCache`），回到已解码区域命中 0.02 ms 级帧，
  首个生产 consumer 是精确转场 handle 校验。
- 硬解复测仍不引入：同机 4K H.264 含读回为软件 5.75 ms vs `d3d11va` 5.95 ms；能力选择与原因改由
  `movix.media.preview_capability` 记录（`MIN_HARDWARE_SPEEDUP = 1.10`）。
- 同机 4K 交互数据（导入 203 ms、首帧 79 ms、冷 seek 225 ms、Timeline 首图 154 ms / 铺满 1103 ms、
  峰值工作集 703 MB）见 [优化计划 §18.7](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#187-同机-4k-实测12-s-4k30-长-gop-合成素材windows)，
  执行边界与 GOP cache 见 [AV Preview §28](AV_PREVIEW_COORDINATION_V0_1.md#28-4k-交互最新-seek-优先后台暂停与-gop-帧缓存2026-11-08-交付)。

## 代理媒体接入与主 Preview 帧缓存（2026-11-08）

- **代理生成中**：4K 及以上的已观察素材由 `movix.app.ProxyGenerationScheduler` 在有界后台队列里生成
  代理（单飞、默认 1 个并行、可取消、随标签关闭回收）。生成期间 Preview 与 Timeline 继续解码原始媒体；
  Media Panel 显示 `Generating proxy media`/`Proxy media queued`，不会出现「假 READY」。
- **代理切换**：完成后 `movix.media.ProxyMediaOwner` 原子发布 metadata，唯一
  `RuntimeDecodeSourceResolver` 在接下来的 demand 上返回 `PROXY`；resolver `epoch` 变化使 adapter
  重新提交同一 Program demand，旧 serial 只有在更新 demand 已提交后才被丢弃，因此切换不闪黑、旧原始帧
  不会覆盖新代理帧。代理失效（原始 revision 变化、文件被替换、checksum 不符）立即回退原始。
- **GOP cache 命中**：主 Program Preview 的逐层解码缓存现在由唯一 Rust `NativeVideoExecutor` 拥有
  （键含 source identity、decode source kind、media revision、stream binding、exact source sample time、
  raster scale、decoder implementation version、颜色策略）。命中直接返回当时解码出的字节，不发 seek；
  单源 64 帧、全局 256 MiB、关闭标签即释放，命中/未命中/淘汰/字节与 seek 次数进入诊断计数器。
  它取代了此前「主 Preview 只有暖会话 + 原位 seek」的形态，但不新增第二解码路线。
- **seek 目标**：仍只处理最新目标（合并窗口 50 ms、释放即精确提交）；新增的缓存不会改变精确 PTS
  语义：命中只可能回答**同一** demand 的同一帧，不会用邻近帧替代。
- **Timeline 也消费同一 resolver（2026-11-08 补齐）**：`movix.media` 的 filmstrip owner 只接受一个
  `TimelineFilmstripDecodeSourcePort`（实现为 `movix.app.TimelineFilmstripDecodeSourceAdapter`），每个 work
  在自己的 worker 线程解析一次绑定并在 work 内固定；派生像素键为
  `TimelineFilmstripCacheKey(identity, decode_source)`，因此 Preview 与 Timeline 不共享派生帧缓存、
  原始与代理像素不共享 filmstrip 缓存条目、也不存在第二个 resolver 或 decoder owner。Timeline 仍不进入
  Preview 请求队列，Preview 也不等待 filmstrip；代理生成中、失效、文件被删或代理解码失败都回退原始并记录
  typed reason（[Filmstrip §13.3](../media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md#133-代理创作的-accurate-样本2026-11-08-已接入)）。
- **同机分组复测（2026-11-08，12 s 4K30 长 GOP 合成素材）**：Timeline 10 格（96×54 cell、progressive）
  ORIGINAL cold 首图 175.6 ms / 铺满 1369.6 ms / 准确精修 2122.2 ms，PROXY cold 105.2 / 754.3 / 1038.9 ms；
  同窗口回访两条路径都 59.9 / 65.2 ms 且 decoder opens = 0；代理生成中与失效回退回到 ~1360 / ~2085–2131 ms
  的原始量级（无空白等待）；代理冷跑与真实 `FULL_SCAN` 并发为 777.3 ms 铺满。Preview 本身沿用上一轮口径
  （顺序中位 28.17 ms、冷 seek 中位 243.0 ms、GOP cache 命中率 0.833），进程峰值工作集 704.3 MB。
  明细与执行边界见[优化计划 §18.10](../media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md#1810-timeline-代理接入后的同机复测2026-11-08)。
- **未覆盖**：物理窗口/DPI/RHI、严格 present 与真实设备性能门仍 `DEFERRED`；"播放中 Timeline 铺满"与
  DPR 矩阵未单独采样；1080p 及以下素材无代理路径可测。

## 带音轨中后段 seek 的音频读取放大（2026-11-08 修复）

**症状与归因**：真实 Workspace（3840×2088、30 fps、240.98 s 屏幕录制 + 原音轨，代理视频、原始音频）播放中把
播放头拖到 120/220 s 后，accepted video 仍是代理帧，但反复出现 `audio_output_underrun`；220 s 处 4.038 s 墙钟
只推进约 1.1 s。此前只能证明反复缓冲，不能证明永久死锁。

**根因**（不是水位，也不是代理）：唯一 audio decode session 在解封装层保留了容器全部流。该素材的视频流 GOP
很长（关键帧稀疏），按音频流 seek 时 demuxer 把视频流退回**上一个视频关键帧（0 s）**，于是每次 250 ms 音频
refill 都先交出从 0 s 到目标位置的全部视频包（220 s 处 6617 个、约 929 MB payload）。成本随位置增长，250 ms
窗口的补给明显慢于设备消耗，于是反复 reset/rebuffer。

**修复**：session 在首次 seek/read 前把目标 Audio Stream 设为 `AVDISCARD_DEFAULT`、其余流设为
`AVDISCARD_ALL`（只作用于本 session 的 `AVFormatContext`）。语义、owner 与证据边界见
[音频契约 §17](../media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md#17-音频解码会话的-demux-流选择2026-11-08-修复)。
没有新增 decoder、scheduler、timer、兼容双跑或第二媒体 owner。

**同机正式 native 路径（真实素材，250 ms 音频窗口，3 次中位）**：

| 目标 | warm decode 前 | warm decode 后 | 非目标 packet 前→后 |
| --- | --- | --- | --- |
| 0 s | 1.36 ms | 1.14 ms | 20 → 0 |
| 30 s | 27.61 ms | 0.95 ms | 927 → 0 |
| 120 s | 99.62 ms | 1.00 ms | 3625 → 0 |
| 220 s | 191.26 ms | 1.05 ms | 6626 → 0 |

cold（含容器 open）由 99.88/127.92/239.72/292.79 ms 变为 99.20/105.80/104.61/94.94 ms，即只剩一次容器解析；第二次 3 次复测 warm 为 0.83/1.39/1.47/1.29 ms、cold 为 95–100 ms、非目标 packet 仍为 0；复测命令为 `python tools/perf/preview_audio_seek_baseline/main.py`（见该工具 README）。
真实 1 GB 文件首次冷跑曾测得 220 s cold 561 ms / warm 272 ms，说明文件 page cache 冷热会影响绝对值，正负
两轮都记录在任务证据里。四个位置解码出的 PCM SHA-256 修复前后逐字节一致。

**真实 Workspace（offscreen、真实 Qt 音频设备、鼠标拖动、拖动后 4 s 窗口）**：

| 位置 | 修复前：推进 / buffering 次数 / 首个 PCM | 修复后：推进 / buffering 次数 / 首个 PCM |
| --- | --- | --- |
| 30 s | 2.50 s / 11 / 285 ms | 3.36 s / 1 / 224 ms |
| 120 s | 1.50 s / 7 / 475 ms | 3.39 s / 1 / 201 ms |
| 220 s | 1.00 s / 5 / 675 ms（epoch 22→27） | 3.37 s / 0 / 183 ms（epoch 7→8） |

纯视频对照两轮均约 3.86–3.89 s 推进、首帧 120–139 ms，无 buffering，说明视频/代理路径未退化。

**未实施（测量决定）**：

- *连续 decoder/游标复用*：单窗口已降到约 1 ms，剩余成本是一次 seek 与容器级 demux，不再构成欠载来源；
  复用会牵动 AAC priming、重采样相位与跨窗口 DSP 状态，收益不足以承担样本正确性风险。
- *水位调整*：修复后 220 s 窗口无欠载、无额外 buffering；30 s/120 s 每轮仍可能各有一次起始 buffering
  （约 0.3–0.4 s），属设备 reset 后的首批填充，未观测到反复缓冲。水位保持 60/250/500 ms，避免用更大缓冲
  掩盖上游成本或增加 seek 恢复延迟。

**回归**：`native/movix_native/src/audio.rs` 的 demux 计数回归（修复前失败：0 s 就有 2 个非目标 packet，220 s
222 个）、`tests/media/test_playback_audio.py`（生产适配器 + `demux_stats` + 后段音调内容）、
`tests/ui/test_qt_preview_audio_seek_recovery.py`（真实 Workspace + 鼠标拖动 + 生产音频组合）。证据边界：
offscreen 且使用 `FakeAudioDevice` 时钟的自动回归不能替代物理声音与真实设备性能门；真实素材测量仍为
offscreen 自动测量。

## Audio PCM supply 离开 GUI 事件循环（2026-11-09）

**触发**：用户真实窗口复验 A/seek 修复后仍报告“seek 恢复慢、声音断续、不流畅”。纯视频同一工程
29.4–29.5 fps / p95 33.3 ms / 0 dropped，带音轨掉到 12–15 fps 并反复 underrun。

**已验证的 Qt 行为**（探针在 `tests/.tmp/audio-supply-decouple-20261109/`）：

- pull 模式 `QAudioSink` 的 `readData` 在 GUI 线程回调；GUI 阻塞 400 ms 内 0 次回调 → pull 不能解耦。
- push 模式写入端是 wait-free SPSC ring（Qt 6.11 `QIODeviceRingBufferWriter`）；独立线程写入时 GUI 被
  C++ sleep / Python 占 GIL / 事件洪泛各阻塞 1 s，`processedUSecs` 均推进 1000 ms。

**实现**：新增 `movix.app.audio_supply.PcmSupply`（线程安全、有界、epoch/generation/连续帧校验、幂等），
decode worker 直接供给，专用 writer 线程写 sink ring；删除 GUI 线程 5 ms pump。新增
`supplied_frames` 让时钟钳制采用设备供给游标（否则出现假的 `audio_clamp_ahead`）。缓冲默认保持
100 ms 作对照，另测 250/400 ms。

**真实素材（同一 4K/240.98 s + 原音轨，真实窗口，鼠标拖动，4 s 窗口）**：

| 位置 | 修复前 推进 / buffering / underrun 事件 | 修复后（100 ms 缓冲） | 250 ms | 400 ms |
| --- | --- | --- | --- | --- |
| 30 s | 2.50 s / 11 / 1 | 3.73 s / 0 / 0 | 3.73 s / 0 / 0 | 3.72 s / 0 / 0 |
| 120 s | 1.50 s / 7 / 1 | 3.57 s / 2 / 0 | 3.56 s / 1 / 0 | 3.74 s / 1 / 0 |
| 220 s | 1.00 s / 5 / 1（epoch +5） | 3.69 s / 2 / 0（epoch +3） | 3.70 s / 0 / 0 | 3.73 s / 1 / 0 |

**后续增量已定位并修复（见下节）**：分项计时（4 s，真实窗口）显示

```text
_sync_visual            23.9 ms/次
  _issue_video_request  13.7 ms/次   (58 次)
  _sync_video_lookahead 11.5 ms/次   (68 次)
adapter.observation      0.04 ms/次
coord.accept_pcm         1.4 ms/次
```

即 GUI 线程同步执行视频 demand 编码/提交在 audio master clock 下被高频触发，占满 UI turn，
属下一增量“视频 demand 提交边界”。该增量已于同日交付：见
[视频 demand 提交边界](#视频-demand-提交边界与代理解析去重2026-11-09)。

## 视频 demand 提交边界与代理解析去重（2026-11-09）

**触发**：上一节的 13.7/11.5 ms 分项。先按阶段拆开、再按结果修复，不把“换线程”当结论。

**分项（同机真实 4K/240.98 s + 原音轨，真实窗口，4K 代理 READY）**

```text
encode_native_video_demand        3.1 ms
  RuntimeDecodeSourceResolver.bind  3.0 ms
    READY metadata 重读+JSON+2×sha256  1.16 ms   ← ProxyMediaOwner.record
    ProxyBinding.key / proxy_revision  每次 Path.resolve+sha256
    note_original_revision            每次 Path.resolve
    verify（stat+checksum 身份+facts+range）0.6 ms
  PyO3 layer 构造                     0.07 ms
native submit / 租赁 / 记账            ≤0.02 ms
```

`bind` 的成本几乎全是同一身份的重复派生；绑定验证的实际强度项（payload/metadata checksum、facts 等价、
范围覆盖）只占其中一小部分，所以不能靠“移线程”掩盖。

**修复 1（代理 owner，`movix.media.proxy`）**

- `ProxyBinding.key` 与 `ProxyMetadata.proxy_revision` 在构造时派生一次（不再每次读取重新解析路径并哈希）；
- `ProxyMediaOwner` 为 READY 记录保存派生文件身份 `(size, mtime_ns)`（payload + metadata 两个文件），
  身份未变时返回已验证记录，**任一身份变化仍走完整读取 + metadata checksum + payload checksum + facts/range
  校验**，因此“文件被替换/截断/重写”仍立即 STALE；`mark_generating`/`mark_failed`/`invalidate` 丢弃身份；
- `RuntimeDecodeSourceResolver` 记忆化“一个 (路径拼写, revision, spec) 的 binding”和“一个路径拼写的规范化”，
  `bind` 由 3.1 ms 降到约 0.2 ms（15×），验证项与 fallback 原因集合逐值不变。

**修复 2（提交边界，`movix.ui.qt.real_media` + 原生 `executor.rs`）**

- GUI 线程只发布不可变 `PreviewRequest` 快照到**每 lane 至多一条**的 latest-wins 邮箱
  （authoritative / lookahead / prewarm）；bridge 线程（既有唯一 `_PreviewVideoDecodeThread`）解析 decode
  source、构造 native demand、提交给唯一 `NativeVideoExecutor`。应用顺序按 publish 序列，应用前重新核对
  “该 serial 仍是权威”，`cancel`/`close` 清空邮箱与已准备编码。
- native 新增三个最小入口：`run_next_timeout`（有界等待，交付仍由同一 condvar 立即唤醒）、`wake`
  （不改变任何 executor 状态，只结束有界等待）、`drop_lookahead`（只丢弃同源 lookahead 目标与已完成 slot）。
- 每帧只编码一次：bridge 保留 speculative demand 的已编码 native 值，仅当权威 demand 的完整身份
  （编辑帧/generation/贡献栈/媒体 revision/raster scale/全部字段）逐值相等且 resolver `epoch` 未变时复用。
  这样既去掉“同一帧编码两次”，又保留两条既有保证：已准备切点帧仍在 `submit` 调用内提升交付（不出现
  `LOADING`），lookahead 替换与 `prewarm(None)` 仍在调用内同步失效。

**受控对照（同一进程内交替三种构建状态、同一素材/代理，每块前 seek 回同一 20 s 位置，
每变体 2 个 4 s 块）**

| 变体 | GUI demand 路径 | 唯一交付帧 cadence |
| --- | --- | --- |
| 改动前（解析 + GUI 提交） | 304.7 ms/s | 22.99 fps（块 19.95/26.04） |
| 仅解析修复 | 99.3 ms/s | 27.67 fps（块 25.49/29.86） |
| 解析修复 + 提交边界 | 80.0 ms/s | 27.77 fps（块 25.80/29.73） |

场景边界：同一脚本的**冷启动**窗口（新进程头 6 s）为 11.9 → 19.0–21.5 fps；上表是交替热块，
差异来自新可见区域首次 Timeline/waveform 工作，不属于视频 demand 路径。提交边界主要降低 GUI
占用（99.3 → 80.0 ms/s），cadence 变化在噪声内。

“GUI demand 路径”是 `_issue_video_request` + `_sync_video_lookahead` + `_sync_video_cut_prewarm` 的
每窗口累计时长；各阶段包含关系见上表（`_issue_video_request` 内含同步提升与显示链）。

**仍未解决（超出本增量文件范围）**：剩余 GUI 成本不在视频 demand 路径上。逐项为每帧接受/显示的同步链
（约 1.9 ms/次，必须留在 GUI）与 Preview 状态发布触发的 Timeline/waveform 投影重建（每 turn 约 2.5 次
状态发布，`timeline_waveform` 峰值聚合与 render projection）。后者属 Timeline 渲染/投影 owner，
须单独增量；本增量不以 29–30 fps 成熟块否认这点。

**证据边界**：以上为 offscreen `QGuiApplication` + 真实 native/音频 backend 的自动测量，不是物理 present、
DPI/RHI、物理声音或严格设备性能证据；任务临时脚本在 `tests/.tmp/preview-demand-offgui-20261109/`。

## 实时追赶、有界未来窗口与 scrub 临时画面（2026-11-10 交付）

**触发**：带音轨播放的剩余不稳来自“视频落后即失败”的旧判定，而不是缺少丢帧。真实素材实测（同机
3840×2088 / 30 fps / 240.98 s + 原音轨、READY 1280×696 代理、真实 `WorkspaceWindow`、offscreen）：

| 场景（修复前） | 推进 / 墙钟 | 可见 cadence | 帧间隔 p95 / p99 | hard rebuffer | epoch |
| --- | --- | --- | --- | --- | --- |
| 0 s 起播 6 s | 5.61 / 6.01 s | 18.8 fps | 145.6 / 276.7 ms | 0（1 次起播 underrun） | 1→2 |
| 30 s 起播 6 s | 5.81 / 6.01 s | 22.0 fps | 114.6 / 143.4 ms | 0 | 1→2 |
| 120 s 起播 6 s | 5.76 / 6.01 s | 19.5 fps | 121.6 / 183.2 ms | 0 | 1→2 |
| 220 s 起播 6 s | 5.64 / 6.01 s | 21.2 fps | 112.9 / 171.8 ms | 0 | 1→2 |
| 120 s 起播 20 s | 19.66 / 20.0 s | 23.3 fps | 105.1 / 141.6 ms | **2**（0.62 / 1.01 s） | 1→2→3 |
| 0 s 纯视频 6 s | 6.00 / 6.01 s | 29.8 fps | 43.8 / 46.1 ms | 0 | — |

即：抽帧（demand 被新 demand 取代、从未产出画面）本身工作正常且 `dropped_video_frames` 全程为 0，
但每次视频短暂落后都会重建音频 epoch，冷启动时连续两次，用户看到的就是“冻结—追赶—再冻结”。

**修复**（规则由 [AV Preview §31](AV_PREVIEW_COORDINATION_V0_1.md#31-accepted后继实时追赶有界未来窗口与-scrub-临时画面2026-11-10-交付) 拥有）：

- 落后但仍在硬预算内的画面保留真实节目时间继续显示（`late_video_frames`），不再清空/冻结；
- 只有“最近一次被接受画面”超过 250 ms 才算失去进展：先 `video_stall`（清旧画面、继续时间与声音），
  再持续 1 s 才进入既有 `hard_video_rebuffer`（audio epoch 重建）边界；
- 同一来源未来帧窗口（默认 6 帧 / 250 ms，上界 8 帧）经唯一 `NativeVideoExecutor` 有界解码；
- 连续 scrub 允许同源同 revision/代理/档位的最近缓存帧或关键帧临时画面（`exact=false`），release 立即
  精确补交；
- GUI 侧同一接受位置只解析一次 tab 投影。

**修复后同条件**（offscreen 真实 Workspace，同一脚本，最终代码态）：

| 场景（修复后） | 推进 / 墙钟 | 可见 cadence | 帧间隔 p95 / p99 | hard rebuffer | epoch |
| --- | --- | --- | --- | --- | --- |
| 0 s 起播 6 s | 5.79 / 6.01 s | 21.3 fps | 94.3 / 169.4 ms | 0 | 0 |
| 30 s 起播 6 s | 5.92 / 6.01 s | 23.7 fps | 77.9 / 97.6 ms | 0 | 0 |
| 120 s 起播 6 s | 5.90 / 6.01 s | 21.8 fps | 90.9 / 145.2 ms | 0 | 0 |
| 220 s 起播 6 s | 5.87 / 6.01 s | 23.0 fps | 82.7 / 130.2 ms | 0 | 0 |
| 120 s 起播 20 s | 19.77 / 20.0 s | 25.2 fps | 76.0 / 97.3 ms | **0**（0 次 `video_stall`） | 0 |
| 0 s 纯视频 6 s | 5.98 / 6.01 s | 29.8 fps | 44.8 / 49.2 ms | 0 | — |

位置推进、帧间隔尾部与 epoch 稳定性同时改善，且修复前的两次 `hard_video_rebuffer` 消失；`late_dropped`
在两组对照中均为 0，说明改善来自“不再把落后当失败 + 有界未来窗口”，而不是靠丢帧数字。

**连续 scrub（同一真实素材，Timeline 标尺语义手势，`probe_scrub.py`）**：

- 启用临时画面后，0.2 s 步进扫描（120 → 121.4 s）的 9 次 scrub seek 中 8 次为近似 demand，其中
  多步交付 `exact=false` 的借用画面，首画面延迟 19.5–21.5 ms，release 后 45.5 ms 得到精确最终画面；
- 同一素材的远距离跳转（60→120→180→220→140→80）每步都在 20–27 ms 内直接给出**精确**画面，
  原因是 READY 代理本身很快（1280×696、GOP 较短）。因此本机代理路径上临时画面**没有可观测的
  延迟收益**，它只在长 GOP/原始媒体或更慢机器上起作用；不宣称用户工程一定因此变快。
- 拖动仍按既有 50 ms 窗口合并：临时画面在 `seek` 内同步到达时不会把每个指针样本变成新 generation
  （真实控件回归 `test_qt_preview_scrub_coalescing_semantic.py` 的 seek 计数保持上界）。
- 确定性的边界证据在 `tests/ui/test_qt_preview_scrub_approximate.py`（真实解码器：借用相邻缓存帧
  并报告 `exact=false`、release 精确补交、同一 Program 时刻精确帧胜出）与
  `tests/app/test_av_preview_coordinator.py`（精确 demand 永不接受临时画面）。

**GUI**：`transport_position` 由 190.5（修复前基线）降到 160.8–178.1 ms/s、`publish_timeline_render`
114.5 → 78.4–85.9 ms/s（去重后同一次接受位置只解析一次 tab 投影）。剩余 GUI 成本：
`timeline_set_envelope` 约 38–55 ms/s 与每次 playhead 变化的 QML envelope 发布（Timeline 投影
owner，未在本次批量重构）；`accept_audio_observation` 约 84–95 ms/s 内含 `_sync_visual` 的 demand 解析。

**证据边界**：offscreen + 真实 native/音频 backend 的自动测量，没有物理 present/DPI/RHI、物理声音或
严格设备性能门；cadence 仍受软件 H.264 解码约 19–23 fps 与 GUI 事件循环共同限制，**不宣称**已达到
30 fps 物理流畅，也没有把这批优化写成整体性能验收通过。

## Timeline/waveform 投影与状态发布的 GUI 成本（2026-11-10 交付）

上一节的残留 GUI 成本落在每帧播放头链与派生资源投影上。本轮在**不改播放语义**（时钟、水位、
丢帧阈值、代理尺寸与 `hard_video_sync` 策略全部不变）的前提下，把“同一状态被重复计算/重复发布”的部分收口。

**已核实根因（同一真实素材，120 s 起播 6 s，带音轨，独占时间归属）**

| 调用链 | 修复前 | 根因 |
| --- | --- | --- |
| 播放头 → 命令投影 | `transport_position` 151 ms/s，其中 `tab_projection`/`snapshot_for` 约 101 ms/s | 一次接受位置读 **5 次** coherent workspace（两次 `_target_for_tab` + 两次 `tab_projection` + `update_interaction` 内一次），每次都重算全部 118 个 `CommandState`（74458 次/6 s），结果全部丢弃 |
| 波形重聚合 | `_reconcile_waveform` 114 ms/s（`waveform_cell_envelope` 20232 次/6 s） | 计划级短路要求“整张计划已 ready”，任一 chunk 未到即失效；per-cell 缓存以 `id(cell)` 为键，计划对象重建即全 miss |
| Preview 面板 | `set_av_preview_state` 68 ms/s（其中按钮 44.6 ms/s） | 每次状态推送都重建 QIcon（3 次 pixmap 光栅化），而播放/暂停外观每场只变几次 |
| 派生资源发布 | 36–39 次/6 s 完全相同的 envelope 被重新应用到 leaf | `publish_waveform`/`publish_filmstrip` 视觉未变时返回 owner 当前 envelope，调用方仍无条件下发 |

**修复**

- `_WorkspaceCommandProjectionOwner.tab_target_and_projection`：一次 coherent 读同时给出该标签的精确
  command target 与其投影，播放头路径由 5 次读降为 2 次（gate + 发布各一次）；`_publish_timeline_render`
  接受调用方已读到的 target/projection，不再自行派生。
- `update_interaction` 的“先做一次完整投影读再丢弃结果”改为只刷新被更新标签的 live-tab 不变量
  （drop retired、ensure interaction、session coherence），命令矩阵仍由投影读发布。
- waveform cell 复用键改为真实依赖（源身份、媒体 revision、采样网格、精确源窗口、sample key）+
  覆盖该 cell 的每个 chunk 的可用 epoch；计划级短路键加入 accepted/failed token 集合，不再要求整张计划
  ready。任何 chunk 交付只让覆盖它的 cell 失效。
- `_apply_owner_envelope`：owner 返回“已接受的同一 envelope”时不再重新投影 leaf。
- `_workspace_icons._raster` 有界记忆化（kind/颜色/尺寸）；Preview 传输按钮外观按需重配，palette/style
  变化才整组重绘。

**同条件 before/after**（同一探针、同素材、3840×2088 → READY 1280×696 代理、同 Preview 档位、offscreen）

| 指标（120 s 起播 6 s，带音轨） | before | after |
| --- | --- | --- |
| 可见 cadence | 21.8 fps（多次 21.8–22.7） | 23.1–24.8 fps（末次 23.5） |
| 帧间隔 p50 / p95 / p99 | 37.7 / 90.9 / 145.2 ms | 35.6–37.2 / 81.0–88.9 / 119.8–158.8 ms |
| `transport_position` | 151.4 ms/s | 119.2–122.8 ms/s |
| `publish_timeline_render` | 73.0 ms/s | 37.1–39.3 ms/s |
| `target_for_tab` / `command_tab_projection` | 52.1 / 49.2 ms/s（244 次） | 2.4–2.7 / 2.6–2.9 ms/s（12 次） |
| `controller_display_state` | 74.8 ms/s（541 次） | 32.8–35.4 ms/s（625 次，帧数更多） |
| 波形重聚合 | 20456 cell/6 s | 306 cell/6 s（缓存命中 25278/25358） |
| 纯视频 120 s 起播 | 29.8 fps / p95 44.8 ms | 29.8 fps / p95 43.3 ms（未受影响） |

起播点覆盖 0/30/120/220 s：带音轨 23.1/25.1/23.1–24.8/23.2 fps；纯视频 29.8 fps 不变。
`late_dropped` 0、`audio_underrun` 0、`audio epoch` 变化 0、`hard_video_rebuffer` 0 在两组对照中一致，
Project/history/dirty/revision 全程不变。

**decoder 归属（同一探针，解码线程）**：`_next_delivery` 87% 的墙钟时间在“没有交付可读”上，
读到交付时的等待总计 0.15 ms/6 s；issue→accepted 中位 **0.33 ms**（p95 0.55，p99 23.4 ms 仅出现在
冷 seek）。也就是说本轮 cadence 不受解码吞吐限制，也不受“任务提交不足”限制：带音轨时 GUI 只发出
约 25 demand/s（`hard_video_sync` 合并内的 latest-wins 属既有策略），纯视频为 30/s。

**剩余成本（未达标）**：命令投影仍为每次接受位置 2 次 coherent 读（约 76 ms/s）；音频 observation
pump 链 `accept_audio_device_observation`→`_sync_visual`（demand 解析 + 提交）约 100 ms/s；Playhead
follow pan 的 viewport proposal 每次 3 次 coherent 读；`set_av_preview_state` 仍按约 90 次/s 推送状态。
带音轨与纯视频的差距（约 24 vs 30 fps）来自音频时钟驱动的 pump 频率与 GUI 串行链，不是解码能力。
offscreen 证据不冒充物理 present、DPI/RHI 或物理声音；GPU 呈现是否值得作为下一步见交付结论。

**提交前代码复审补修**：编码完成后重新核对关闭状态、最新 serial 与取消的 generation，
并把接受权检查和原生提交置于同一临界区；lookahead/prewarm 的清空同时使排队及正在编码的
快照失效，避免旧请求在取消后提交或已撤销的预取重新出现。新增回归先复现 6 项失败，
修复后覆盖普通提交、已准备帧提交及排队/编码中的预取撤销。音频写线程的停止事件改名，
避免覆盖 Python 3.11/3.12 `Thread._stop()`。本次复审运行的播放、字幕、波形及命令投影
组合 418 项通过，最终请求邮箱/交付/近似取帧组合 65 项通过，Rust release 测试 259 项通过。
这些是正确性回归，不新增 cadence 或物理呈现性能结论。

## 音频主时钟下的视频调度与 UI 发布（2026-11-11 交付）

**触发**：上一节收口后带音轨仍约 23–25 fps、纯视频约 30 fps。本轮先按证据归因，再只改
可归因部分；行为规则由 [AV Preview §32](AV_PREVIEW_COORDINATION_V0_1.md#32-同一节目帧的重复时钟观察去重与面板按职责发布2026-11-11-交付)拥有。

### 测量方法与可控性

- 真实素材 `C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`（3840×2088 / 30 fps / 240.98 s）+
  已 READY 的 1280×696 代理、同一 Project 画布、固定手动档位 `完整`、同一窗口尺寸；正式
  `WorkspaceWindow` + 语义 `WorkspaceDriver`，真实 native/音频 backend。
- 每个样本记录：设备原始 `processed_duration` 序列、coordinator 接受位置、每次 pump 的时刻/耗时/
  节目帧、demand 与交付、显示帧与帧间隔、GUI 各 owner 的独占耗时与调用数、1 ms 心跳（事件循环
  可服务性）与主线程 CPU share、buffering/epoch/underrun。
- 工具：`tools/perf/preview_av_cadence/`（新增，opt-in、有界、无阈值、不在 pytest 内）。
  配对前后用同一探针内的分析开关复现"改动前"路径（每 pump 强制重新解析 / 每帧强制重投影，
  仅测试侧，不进 `src/`）。

### 首要瓶颈（按证据）

1. **同一节目帧被反复解析**：音频主时钟 6 s 内唤醒约 250–570 次，但只有约 170 次真正的节目帧
   变化；`resolve_visual` 中 35 %（off 平台 86/251）返回与上一次完全相同的 demand，
   连同必然为空的 `lookahead`/`cut prewarm` 解析一起占 GUI 时间。这是可去重的重复工作。
2. **面板按整份状态重投影**：`set_av_preview_state` 每次调用都重建诊断文本、阶段徽标、按钮外观、
   画质镜像与播放头；6 s 内 623 次调用中约 380 次连位置都没有变化。
3. **调度尾部而非平均成本**决定抽帧：帧间隔只能由"位置跨越节目帧时是否存在一次唤醒"决定。
   设备读数粒度是 **10 ms**（`processed_step` p50 = 10 ms，最小非零步长 10 ms），远小于一帧
   33.3 ms，**不会**造成跳帧；跳帧发生在单次 turn 超过约两帧时（`pump_interval` p95 23–27 ms、
   p99 43–60 ms）。因此"减少重复工作"只能省 CPU，不能直接把 cadence 抬到 30 fps。

### 实施（仅第 1、2 项）

- **视觉解析身份去重**（`AVPreviewCoordinator`）：缓存键为
  `(generation, 已编译投影对象, floor(position) 的 video_time, raster_scale)`；同一键下仍执行
  显示帧选择与 hard lag/进展判定。generation/refresh waiting 清空记忆；monitor draft/bypass 与
  档位变化改变身份；`refresh_decode_source` 强制重新解析；停滞清画面清空显示帧选择记忆。
  `lookahead`/`cut prewarm` 以 `(demand, generation, 投影)` 记忆。
- **显示帧选择去重**：键为 `(demand, video_time, 交付计数)`；任何在 `_select_video_frame` 之外写
  `visual_status`/`frame` 的路径都清空记忆。
- **面板按职责发布**：画布、画面/占位文字、阶段徽标、诊断文本、时间码/播放头、按钮、画质镜像
  各自按输入变化发布；状态本身始终采纳。未降低任何部件的刷新频率，未新增定时器、第二新鲜度
  oracle 或公共 API。

### 配对结果（同机、同一进程内交替两种路径、固定 `完整` 档位，Windows QPA，6 s 窗口）

| 指标（120 s 起播，带音轨） | 改动前 legacy | 改动后 |
| --- | --- | --- |
| `resolve_visual` 每 6 s / 同身份重复 | 551 / 351 | 200 / 0.7 |
| `_sync_visual` | 139.9 ms/s | 82.6 ms/s |
| `controller_pump` | 186.1 ms/s | 122.5 ms/s |
| `set_av_preview_state` | 40.5 ms/s | 27.6 ms/s |
| 主线程 CPU share | 0.546 | 0.455 |
| 可见 cadence | 28.80 fps | 28.57 fps（噪声内） |
| 帧间隔 p95 / p99 | 48.8 / 62.3 ms | 49.2 / 92.8 ms |

20 s 稳态窗口（120 s 起播）另一组：cadence 29.35 → 29.37，`pump` 240.1 → 162.5 ms/s，
`_sync_visual` 188.5 → 117.1 ms/s，main CPU 0.614 → 0.536，被抽掉的节目帧 9 → 7
（差异在噪声内，不宣称改善）。纯视频窗口两者均为 29.88 fps，未受影响。

### 关于"23–25 fps vs 30 fps"

同一代码态、同一素材、同一档位，`QT_QPA_PLATFORM=offscreen` 得 23.1–23.5 fps、`pump_interval`
p50 ≈ 20 ms；换成 Windows 平台插件（`--native`）得 27.2–29.1 fps、`pump_interval` p50 ≈ 7.7–10.9 ms。
即：**此前记录的 23–25 fps 主要是 offscreen 软件 Qt Quick/paint 的 turn 成本**，不是音频计算或
解码能力。真实窗口下的剩余差距是 29.1 vs 29.8–29.9 fps（20 s 稳态 / 6 s 纯视频），且帧间隔 p95
47.5 ms vs 37.3 ms。

`--no-transport` / `--no-panel` 归因（offscreen，仅说明归属）：去掉 Timeline 播放头消费者
24.8 fps、去掉面板发布 28.2 fps、两者都去掉 29.2 fps（pump p50 17.3 → 5.3 ms）。因此
**offscreen 下的 cadence 上限由"面板发布 + QML playhead 投影"的 turn 成本决定**；真实插件下这两项
已不再是主因，剩余尾部与单次 turn > 2 帧的抖动、以及 latest-wins 合并在途请求有关。

### 明确未实施

- **设备时钟插值**：不实施。证据——设备读数粒度 10 ms、观测间隔 p50 9.6–10.9 ms，均远小于
  一帧 33.3 ms；`video_time_step` 直方图只有 0/1（偶发 2），跳帧与 60 ms 以上的 turn 一一对应。
  在既有 `PlaybackClockPort`/主时钟 owner 内引入锚定推算既不能减少跳帧，又会引入第二个时间来源、
  掩盖真实 underrun 的风险，因此不引入，也不改时钟语义。
- 放宽同步阈值、加大水位、降低预览质量、隐藏 loading、换 GPU/Skia/共享纹理、重写解码器或代理规格
  均未使用。

### 回归与边界

- 新增确定性回归（`tests/app/test_av_preview_coordinator.py`）：同一身份内多次时钟观察不重新解析
  （`resolve`/`lookahead`/`prewarm` 计数为 0）、跨帧只解析一次并提交最新目标、交付后不残留
  LOADING、`refresh_decode_source` 保留 demand/画面、scrub release 仍提交精确 demand。
  前两条在移除去重后失败（负向对照）。
- 既有覆盖：音频供给/epoch/stale/资源释放、gap/EOS、切点预热、scrub 临时画面、暂停补清晰帧、
  Project/history/dirty/revision 不变。
- 证据边界：Windows QPA 运行仍是应用级接受节奏，不是物理 present/swap interval、DPI/RHI、GPU、
  物理声音或严格设备性能门；offscreen 结果不得与 `--native` 结果混比。真实素材与代理缓存不是仓库
  fixture。

### 提交前复审与补修

复审发现面板示波器的去重身份只在非 FRAME 状态更新；同一 generation 中
LOADING → FRAME → LOADING 时可能漏掉第二次失效。现对所有视觉状态更新身份，
仅离开新鲜画面时执行失效；新增组件回归在修复前失败、修复后通过。
租约测试原有元组 fake 缺少生产边界已要求的 generation 属性，已改为具名请求值，
恢复其八项取消、过期与释放回归覆盖，未改变租约生产实现。

复审验证：全部 app 测试 1732 项通过；预览、租约、真实媒体、画质、字幕 gap、
预取、scrub、请求邮箱及音频恢复组合 140 项通过；探针命令行与编译检查通过。
本次未改 Rust，未新增性能采样；这些结果不扩大物理呈现或声音的证据范围。

### 仍存在的下一瓶颈

1. **单次 turn 的尾部**：`pump_interval` p99 43–60 ms（`timeline_set_envelope` 最坏一次 72 ms、
   QML playhead/follow 与 Qt paint 合计未细分）。只在这类 turn 里才发生跳帧，属 Timeline 投影/
   呈现 owner，本轮未改。
2. **latest-wins 合并**：在途 demand 与当前 demand 时间差 ≤ hard 时合并（§9），GUI 交付延迟会让
   合并跨过一帧。硬件呈现、`QML` 同步渲染与 GPU 后端仍未测量，不作为本轮结论。

## Timeline/QML 与面板发布的 GUI 长 turn 归因（2026-11-11 交付）

**触发**：上一节（音频主时钟下的视频调度与 UI 发布）收口后，同机带音轨仍 21.5–22.3 fps，
纯视频 29.3 fps；`pump_interval` p50 约 25–27 ms，92/707 次唤醒跨两帧。当时把剩余成本归给
"Timeline 投影/呈现 owner"，本轮先按证据区分 Python 投影、模型通知、follow 布局、QML 同步、
widget 绘制与呈现边界，再只改可归因部分。

### 方法与可控性

- 真实素材 `C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`（3840×2088 / 30 fps / 240.98 s）+
  已 READY 的 1280×696 代理、同一 Project 画布、固定手动档位 `完整`、同一窗口 1600×900；
  正式 `WorkspaceWindow` + 语义 `WorkspaceDriver`，真实 native/音频 backend，Windows QPA。
- 探针 `tools/perf/preview_av_cadence/`（本轮扩展）：`--turns` 记录 GUI 事件循环 turn 间隔与
  "上一事件=某部件某事件类型"的**包含式**占用归因；`--cut` 在预热后移除单个 GUI consumer；
  `--zoom-in/--zoom-out` 用真实 `Ctrl`+滚轮缩放以构造 follow 场景；`--follow` 记录 follow 平移次数、
  已接受视口提案数与播放头在可见画布内的位置；报告新增 `frame_gap_over_*`、
  `no_frame_delivery`（窗口起点→首帧、相邻帧、末帧→窗口终点与三者最大值）、
  `resources.window_start/end`（资源视觉、filmstrip/waveform 就绪度、代理档位）与
  `gui_nesting`（避免把包含式耗时相加）。纯度量抽到 `cadence_metrics.py`，由
  `tests/tools/test_preview_av_cadence_metrics.py` 确定性验证；探针仍在 pytest 之外，
  不新增生产公共 API。
- **归因读法（复审后收紧）**：`turns.turn_owner_ms_per_s` 是"某事件交付后到下一事件交付前"的
  墙钟间隔，含等待、重入、布局刷新与渲染边界；它只说明**这段时间归谁占用**，
  **不是**该处理函数自身的计算耗时（旧字段名 `event_handler_*` 正是这种误读，已改名）。
- **交付间隔读法**：`no_frame_delivery.*` 是应用级"新帧进入监看状态"的间隔，
  不是物理 present/swap interval、也不代表合成器是否显示；窗口内没有新帧时它报告整个窗口。

### 已核实根因（修复前，8–20 s 窗口）

1. **每次状态推送触发整窗重绘**：`QEvent::UpdateRequest` 落在 `WorkspaceWindow` 本身（约 16 次/s），
   随后一次 burst 内重绘约 108 个 widget（窗口内几乎每个部件各一次），`Paint` 合计 3.5–3.8 s/8 s。
   起因是 `QLabel.setText`/`setPixmap` 把内容变化报成尺寸提示变化，Qt 据此重新激活 layout 链一直到窗口。
2. **两条独立的逐帧来源**，各自都足以压住 cadence：
   - 画布舞台：每个已接受帧一次 `setPixmap` + 占位文本 `setText`（该标签实际由自身 `paintEvent` 绘制，
     `QLabel` 的 pixmap/文本存储并不是显示内容）；
   - 跟随播放头变化的**两条读出**：transport 时间码与 diagnostics 行每次状态推送都会变文本。
   单独去掉任一项都没有收益（另一项仍在触发），这也是上一轮单项 cut 看似"无效"的原因。
3. **不是**瓶颈：Timeline envelope 发布与 QML playhead 同步。`--cut envelope` 22.34 fps、
   `--cut qml` 22.09 fps、`--cut transport` 21.11 fps（同条件 20.5–23.4 fps 噪声内）；
   隐藏整个 Timeline 也仍是 20.25 fps。Python 投影本身很小：`publish_timeline_render` 52 ms/s，
   `timeline_set_envelope` 52 ms/s（均值 1.6 ms，**最坏一次 75.8 ms**，见"剩余瓶颈"）。

对照（同一代码态、8 s 窗口、`--cut` 在预热后生效）：

| 条件 | cadence | `Paint` 合计 | 每次窗口更新的重绘部件数 |
| --- | --- | --- | --- |
| 原状（HEAD） | 19.5–21.6 fps | 3.7–3.8 s | ~108 |
| 只去面板状态发布 | 28.5–28.6 fps | 1.43–1.47 s | ~16 |
| 只去画布+读出内容发布 | 19.8–22.6 fps | 3.7–3.8 s | ~108 |

### 实施

- Program Monitor 的两条跟随播放头的读出（transport 时间码、diagnostics 行）各自住进**无 layout 的
  slot**（`_ReadoutSlot`）：仍是 `QLabel`，文本/绘制/QSS padding/鼠标选中/可访问文本不变，
  尺寸提示变化止于 slot；只有"放不下的增长"（时间码跨小时多一位）转发给行，时间码永不被裁。
- 画布舞台（`_PreviewCanvasLabel`）不再把像素与占位文本交给 `QLabel` 的存储：由自身状态 + `update()`
  发布，`pixmap()`/`text()` 仍返回当前绘制内容。
- **复审补修**：读出还把"不经过 `setText` 的尺寸变化"上报给 slot —— `QEvent.FontChange`/
  `StyleChange`/`ApplicationFontChange` 会重新度量同一段文本（例如 `font-size:14pt` 加左右
  `8px` padding 后时间码需要 434 逻辑像素），此前 slot 只在文本增长时补宽，样式变化会被裁切。
  样式变化允许缩回读出自身的显式最小宽度，逐帧文本变化仍不允许改变行宽；
  新增 `test_reference_panel_readout_metrics_change_reaches_the_layout`
  （复审复现用例：修复前 `252` vs 所需 `434`，修复后 `434`）。
- 行为规则由 [AV Preview §33](AV_PREVIEW_COORDINATION_V0_1.md#33-accepted后继面板读出的按槽发布与画布内容发布边界2026-11-11-交付) 拥有。
- 未改：刷新频率、文本内容、可见文本/像素、音频主时钟、水位、丢帧与同步阈值、代理规格、
  Project/history/dirty/revision、Export、Timeline envelope 结构。

### 样本、独立负载条件与结论边界（2026-11-11 复审后重写）

上一版用 `pump_interval` 把样本筛成"健康"再报 cadence，而 `pump_interval` 正是本次优化影响的
结果，构成循环论证；同时把"事件交付之间的墙钟"写成处理函数耗时。本节按复审要求重写：
**先定义与本改动无关的负载条件，保留全部样本，不用任何探针指标做筛选**。

采样条件（提前固定）：同一素材/代理/档位/窗口/起播点、20 s 窗口、`--native`、带音轨、
`before`=HEAD 的 `preview_panel.py`、`after`=当前实现，交替 A/B 各 3 轮。
**负载条件只取独立信号**：每轮运行前后各由一个独立进程读取 OS 总 CPU
（`Win32_PerfFormattedData_PerfOS_Processor` `_Total`，与探针无关）；两次都 ≤25% 才算一次
合格样本。判定规则在运行前固定，全部 6 个样本（含不合格）如实保留：

| 轮次 | 相 | OS CPU 前/后 | cadence | 帧间隔 p95 | >66.7 ms | 内部最大无帧间隔 | `Paint` 归属 | underrun |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | before | 13 / 8 | 21.68 fps | 80.3 ms | 61 | 223.3 ms | 285.6 ms/s | 否 |
| 1 | after | 27 / 7 | 28.87 fps | 48.5 ms | 15 | 168.1 ms | 177.8 ms/s | 是 |
| 2 | before | 0 / 24 | 21.35 fps | 86.8 ms | 75 | 194.8 ms | 297.2 ms/s | 否 |
| 2 | after | 13 / 44 | 21.10 fps | 121.2 ms | 43 | 934.6 ms | 129.1 ms/s | 是 |
| 3 | before | 63 / 84 | 17.00 fps | 116.3 ms | 110 | 322.9 ms | 282.1 ms/s | 是 |
| 3 | after | 88 / 86 | 8.47 fps | 268.4 ms | 99 | 764.4 ms | 141.0 ms/s | 是 |

（"内部最大无帧间隔"在该批运行时仍取相邻帧最大值；窗口首尾两段此后才进入
`no_frame_delivery`，见下节。）

**结论（不夸大）**：

- 按提前固定的条件，只有 2 个 `before` 样本合格，**没有任何合格的 `after` 样本**，
  因此本轮**不宣称 cadence 稳定提升**。上表 `after` 中出现 28.87 fps 与 8.47 fps 两种极端，
  与 OS CPU 前后值、underrun 和 0.17–0.93 s 的单次最大无帧间隔一致，说明这些差值由外部负载决定，
  不能归因于代码。
- 可重复的是**机制指标**：3 轮交替里 `after` 的 `Paint` 归属都低于 `before`
  （177.8/129.1/141.0 vs 285.6/297.2/282.1 ms/s），且同一代码态内的 `--cut` 对照
  （上节表格：去掉面板发布后 `Paint` 3.7–3.8 s → 1.43–1.47 s、cadence 19.5–21.6 → 28.5–28.6 fps）
  复现了"面板内容发布会整窗重绘"这一根因。这些是**机制证据**，不是受控 cadence 收益。
- 上一版的"21.5–22.3 → 28.4 fps、70 → 15 次"对比没有独立负载记录，现降级为
  **未受控观察**，不再作为结论或验收依据。
- 仍可用的直接证据：两条读出改动前后像素逐字节相同（0 差异像素）；`--cut`/`turn_owner` 是
  同一 run 内的相对比较；`timeline_set_envelope` 最坏 75.8 ms 等单次长 turn 的计数。
- 复测协议（下一次补测必须照此执行）：保持上表采样条件；负载阈值与合格判定**在运行前固定**；
  交替 A/B ≥3 轮；报告全部样本与 OS CPU 前后值；只用合格样本讨论 cadence，其余只讨论机制指标。

### 剩余瓶颈（未达标，未在本轮修改）

1. **音频主时钟 pump 链**：`controller_pump` 158 ms/s（1928 次/20 s）、
   `accept_audio_device_observation` 133 ms/s、`_sync_visual` 109 ms/s、`_issue_video_request` 79 ms/s。
2. **播放头 → 命令投影 → envelope 链**：`_route_preview_playhead` 157 ms/s，其中两次
   `tab_target_and_projection` 77.5 ms/s（每次 1.35 ms，仍是每次位置变化 2 次 coherent 读）、
   `publish_timeline_render` 52 ms/s（含 `_set_render_envelope`，均值 1.6 ms）。
3. **单次长 turn**：`timeline_set_envelope` 最坏一次 **75.8 ms**（20 s 内 1 次，冷启动后首个完整
   envelope，QML 卡片/样本模型建立），与上一轮记录的 72 ms 同类；它会在那一刻丢约 2 帧。
4. **诊断 tooltip**：`setToolTip` 随每次状态推送（85/s）触发；事件循环中归属于
   `ToolTipChange` 交付后的墙钟约 100 ms/s。该数值是 turn 占用，不是 `setToolTip` 自身耗时；
   内容含当前位置，属诊断细节而非产品状态，本轮不改。
5. **未测**：QML scene graph / RHI / GPU 呈现、物理 present 与 swap interval、DPI、物理声音；
   `_PreviewCanvasLabel.paintEvent` 的实际光栅化耗时（C++ 绘制边界，仅能间接归因）。

### 回归与边界

- 新增：`tests/ui/test_qt_preview.py` 的三条回归（layout 稳定性 2 条 + 字体/QSS 尺寸传播 1 条），
  均在修复前失败；`tests/tools/test_preview_av_cadence_metrics.py` 9 项确定性验证
  交付间隔的窗口首尾、零帧、单帧、越界裁剪与单调性。
- 复用：`tests/ui/test_qt_preview.py`、`tests/ui/test_program_monitor_p0.py`、
  `tests/ui/test_qt_preview_quality_semantic.py`、`tests/ui/test_qt_preview_caption_black_gap.py`、
  `tests/ui/test_qt_preview_audio_seek_recovery.py`、`tests/ui/test_qt_preview_first_audio.py`、
  `tests/ui/test_qt_workspace_window.py`、`tests/ui/test_qt_translation.py`、
  `tests/ui/test_qt_semantic_theme.py` 与 `tests/tools` 全部通过。
- 两条读出在改动前后的像素比对逐字节相同（同字体/主题/尺寸，0 个差异像素）。
- 证据边界：应用级接受节奏与 widget 绘制成本，不是物理 present、DPI/RHI、GPU 或声音证据；
  offscreen 与 `--native` 不可混比；真实素材与代理缓存不是仓库 fixture。

## 最大化窗口的自动档位与显示端成本（2026-11-09 交付）

**触发**：主窗口从普通大小最大化后，Program Monitor 的物理像素由约 728×410 增至 1485×836，
自动档位在约 0.4 s 内由 `1/2` 升到 `完整`（交付像素量四倍），随后在两者之间往返；全程仍使用
代理，没有退回原始 4K。

### 根因与已排除项

- **根因（升档证据）**：旧 `_headroom_available` 的上界就是帧预算本身——它要求"窗口内没有
  一个样本超预算"，于是连续 12 次 32 ms 交付（30 fps 预算 33.3 ms 的 96 %）也构成"余量"。
  `AutoPreviewQualityTuning.headroom`（当时 `3/5`）存在但从未被读取，是无效配置。
- **根因（显示端缺口）**：策略只看"发出 demand → 接受该帧"。接受之后的源图 → `QPixmap` →
  平滑缩放到画布物理像素发生在面板内、在同一个 GUI turn 里，却不在任何证据里；而这段成本
  恰好随监视器变大而变大，所以最大化之后的同档位交付"看起来"和最大化之前一样便宜。
- **已排除**：未发现 resize 引起的无限循环或几何重复上报（一次最大化只产生少量几何上报、
  同值去重生效）；未发现代理回退到原始；未发现问题来自上限推导本身（上限确实随物理像素正确
  升高）。上一次调查中系统总 CPU 77–100 % 的帧率数字不能作为受控收益或瓶颈占比结论。

### 规则（owner 见 [Effects §7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[A/V Preview §34](AV_PREVIEW_COORDINATION_V0_1.md#34-自动升档的真实余量门槛与显示端成本反馈2026-11-09-交付)）

- 升档资格改为"当前档位整窗样本都 `≤ budget × headroom`"，`headroom` 默认 `1/2`
  （30 fps → 16.67 ms）；`(headroom, budget]` 成为保持带（滞回）；持续超预算仍降档。
- 同一有界窗口同时容纳"请求耗时 + 监视器显示耗时"：`PreviewDisplayCost` 携带该帧的
  `frame_key = (generation, clip_id, presentation_time, raster_scale)` 与当前 `canvas_pixels`，
  待配对槽记录"请求样本 + 所属帧 `frame_key`"，只有逐值相等才相加（详见
  [A/V Preview §34.2](AV_PREVIEW_COORDINATION_V0_1.md#342-显示端成本进入同一样本)）；
  策略内只有一个待配对槽，未配对交付在下一次交付/`tick` 时按"仅请求耗时"提交；generation 不连续
  （seek/scrub/retry/refresh）时旧待配对列交立即失效（既不接受旧报告，也不会被下一次 `tick`
  提交），已完成样本保留。
- 上限升高只抬高允许的最高档位并丢弃上一几何的证据；上限降低立即收敛当前档位；暂停稳定后
  仍按既有规则补交上限清晰帧；手动档位完全绕过策略。

### 同机窗口相位测量

素材 `C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4`（3840×2088 / 30 fps / 240.98 s）、
READY 1280×696 代理、1920×1080 工程、起播 120 s、带音轨、1600×900 普通窗口（DPR 1.5）、
正式 `WorkspaceWindow` + 语义 Driver、Windows QPA（`--native`）。相位固定为
普通 6 s → 最大化 1 s → 最大化 6 s → 恢复 1 s → 恢复后 6 s。

**独立负载条件（运行前固定）**：每轮运行前后各由一个独立进程读取
`Win32_PerfFormattedData_PerfOS_Processor._Total`，两次都 ≤ 25 % 才算合格样本。
交替 A/B（自动 / 手动 `1/4`）各 3 轮，全部 6 个样本合格（前后读数 13/1、10/17、6/3、9/5、
6/20、1/8 %）。未停止任何无关进程。

| 相位（自动） | 监视器 | 上限 | 档位 | 交付栅格 | 新帧 fps | 帧间隔 p95 / p99 | >66.7 ms | 最长无新帧 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 普通（3 轮） | 728×410 | 1/2 | 1/2 | 960×540 | 28.3 / 28.3 / 28.0 | 58.6/72.7、52.5/94.5、50.9/92.5 | 5/3/7 | 106 / 149 / 145 ms |
| 最大化（切换，1 s） | 1485×836 | 1/2→1 | 1/2→1 | 1920×1080 | 18.9 / 18.9 / 20.8 | 127.8/215.8、127.4/192.6、128.4/172.1 | 3/3/4 | 216 / 193 / 172 ms |
| 最大化后 | 1485×836 | 1 | 1 | 1920×1080 | 29.3 / 29.0 / 29.5 | 44.4/50.8、48.3/74.3、45.8/63.0 | 1/5/1 | 89 / 83 / 68 ms |
| 恢复（切换，1 s） | 728×410 | 1→1/2 | 1→1/2 | 960×540 | 23.5 / 23.6 / 26.0 | 84.7/105.9、98.8/112.4、57.6/119.5 | 3/2/1 | 106 / 112 / 120 ms |
| 恢复后 | 728×410 | 1/2 | 1/2 | 960×540 | 29.8 / 30.0 / 29.6 | 43.4/51.9、45.7/63.6、48.1/55.7 | 0/2/1 | 58 / 70 / 113 ms |

| 相位（手动 `1/4`） | 监视器 | 上限 | 档位 | 交付栅格 | 新帧 fps | 帧间隔 p95 / p99 | 最长无新帧 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 普通（3 轮） | 728×410 | 1/2 | 1/4 | 480×270 | 28.2 / 28.0 / 28.5 | 53.9/77.3、52.2/75.7、62.7/83.9 | 145 / 151 / 100 ms |
| 最大化（切换，1 s） | 1485×836 | 1 | 1/4 | 480×270 | 15.9 / 20.0 / 17.0 | 157.1/171.9、133.6/172.9、98.9/284.4 | 172 / 173 / 284 ms |
| 最大化后 | 1485×836 | 1 | 1/4 | 480×270 | 29.8 / 29.6 / 29.5 | 47.2/59.5、48.0/68.6、44.7/64.6 | 76 / 78 / 86 ms |
| 恢复（切换，1 s） | 728×410 | 1/2 | 1/4 | 480×270 | 26.9 / 25.9 / 23.8 | 77.6/88.0、85.7/100.7、78.9/117.9 | 88 / 101 / 118 ms |
| 恢复后 | 728×410 | 1/2 | 1/4 | 480×270 | 29.8 / 29.8 / 29.9 | 45.6/57.0、44.1/54.9、45.3/50.3 | 93 / 89 / 57 ms |

**显示端成本（每新帧，owner 仪器化在既有渲染调用内）**：

| 条件（第 1 轮，3 轮一致） | 源图 + 平滑缩放 p50 | `paintEvent` p50 | `_render_preview_image` ms/s |
| --- | --- | --- | --- |
| 普通 + `1/2`（960×540 → 728×410） | 0.42–0.43 ms | 0.38–0.42 ms | 23.9–25.1 |
| 最大化 + `完整`（1920×1080 → 1485×836） | 1.16–1.20 ms | 1.16–1.35 ms | 61.2–62.5 |
| 最大化 + 手动 `1/4`（480×270 → 1485×836） | 3.14–3.21 ms | 0.93–1.10 ms | 102.4–105.1 |
| 恢复后 + `1/4`（480×270 → 728×410） | 0.78–0.81 ms | 0.36–0.39 ms | 31.7–32.4 |

即：同一监视器几何下把**更小**的栅格放大到画布物理尺寸比直接显示完整栅格更贵
（1485×836 时 1/4 的缩放成本是完整的 2.6 倍），所以"降档一定更轻"不成立，策略必须读实测总成本；
把这一项排除在证据外，正是最大化后错误升档的第二半原因。

**自动档位切换的时刻与当时的证据**（`budget = 33.33 ms`、`headroom = 16.67 ms`）：

| 轮次 | 最大化时的升档 | 升档时样本 | 恢复时的降档 |
| --- | --- | --- | --- |
| 1 | `1/2 → 1` @ 0.772 s | 2.10, 1.56, 2.10, 1.73, 1.99, 1.78 ms | `1 → 1/2` @ 0.035 s |
| 2 | `1/2 → 1` @ 0.752 s | 1.76, 1.53, 1.99, 1.81, 2.29, 1.96 ms | `1 → 1/2` @ 0.037 s |
| 3 | `1/2 → 1` @ 0.717 s | 1.70, 1.61, 1.66, 1.63, 1.44, 2.14 ms | `1 → 1/2` @ 0.040 s |

三个合格样本里，最大化后的升档都由**整窗真实余量**支撑（约 2 ms 对 16.67 ms 门槛），
因此"升到完整"在这台空闲机器上是正确决定；用户报告里那种 32 ms 交付不再构成任何证据。
上限降低的方向始终立即生效（0.035–0.040 s）。

### 结论与保留缺口

- **机制正确性（成立）**：升档门槛现在读 `headroom` 且是必要条件；显示成本进入同一样本并被
  身份隔离；几何只抬升上限；上限降低立即生效；手动档位不受影响。均由确定性回归与负向对照锁定。
- **未受控/未复现**：用户报告的"交付 32 ms + 系统 CPU 77–100 %"条件未在本环境出现，因此
  **没有**满足预登记负载条件的旧/新对照 cadence 样本，不宣称用户可见流畅度或往返次数已被
  实测改善；这里的 6 个合格样本只说明当前机制在空闲机器上的决策与成本结构。
- **证据边界**：应用级接受节奏与 widget 绘制成本；不是物理 present、swap interval、DPI/RHI、
  GPU 或物理声音；`--native` 只切换 Qt 平台插件，不与 offscreen 结果混比。
- **复现命令**（任务脚本，见下节清理条件）：
  ```powershell
  python tests/.tmp/preview-quality-headroom-20261109/probe_window_phases.py --native --quality auto --tag round1-auto --start 120 --output tests/.tmp/preview-quality-headroom-20261109/reports
  python tests/.tmp/preview-quality-headroom-20261109/run_rounds.py 3
  ```

## Seek 后长时间 LOADING 的来源归因与代理接管（2026-11-12 交付）

机制、契约与完整证据由 [A/V Preview §36](AV_PREVIEW_COORDINATION_V0_1.md#36-代理就绪后接管当前-demand同刻新交付与有界身份2026-11-12-交付)
拥有，本节只记录它对本计划（响应性）的含义。

- **归因成立**：真实素材（3840×2088、30 fps、241 s、只有 0 秒一个关键帧）在代理已验证时
  每次 seek 的 loading episode 为 20–88 ms；在代理仍在生成时同一位置的首帧为 12.87 s / 22.70 s，
  且每个 demand 的 provenance 都是 `ORIGINAL_FALLBACK` + `proxy_generating`。
  因此"停在加载中"在本环境等于"该 demand 由原始媒体回答"，不是档位问题：
  强制原始路径的对照里 1/2 与 1/4 在 120/220/235 s 处同样不产出目标帧。
- **已收口的响应性缺口**：代理变为可用后，预览会重新提交逐值相同的 demand 并立即从代理回答，
  不再等原始媒体的长 GOP 补解跑完；同刻同档由最新交付取代旧交付，画面不闪黑。
- **剩余成本（不是缺陷）**：冷启动到代理可用之间（本素材实测超过 80 s）的精确 seek 仍由
  原始媒体回答，首帧成本与素材 GOP 结构成正比。是否在该窗口给出显式产品提示属于 Product 决定。
- **证据边界**：本环境桌面 1024×768（Preview 舞台 169×95 物理像素），不构成物理 present、
  DPI/RHI、GPU、声音或用户机器性能证据；用户现场的最大化显示工作量仍未复现。

## 帧所有权与内存复制审计（2026-11-13 交付）

本批只回答一个问题：正式 Preview 的帧链路里哪些阶段真的复制/分配像素、代价多大，以及
是否值得为它引入跨语言不可变缓冲所有权。审计工具是
`tests/tools/preview_frame_copy_audit/`（opt-in，不进默认 pytest），记账 owner 是
[A/V Preview §37](AV_PREVIEW_COORDINATION_V0_1.md#37-accepted后继帧所有权与内存复制账本2026-11-13-交付)。

### 复制链（同机、真实素材、每个数字都是产品代码里的直接测量）

素材 `屏幕录制 2026-11-01 135759.mp4`（3840×2088 / 30 fps / 1.02 GB / H.264，软件解码），
工程画布 1920×1080，Timeline 放 20 s；正式 `WorkspaceWindow` 组合 + 真实 Program Monitor
控件 + 语义 Driver（Play/Pause、播放头 seek、拖拽 scrub、档位下拉框），offscreen、DPR 1.0。

| 阶段 | 是否复制像素 | 每帧字节（1920×1080 档） | 每帧字节（960×540 档） | 说明 |
| --- | --- | --- | --- | --- |
| native 解码 + YUV→RGB24 + compositor | 是（Rust 内部） | 6.22 MB | 1.56 MB | 由 executor 计数器覆盖，不在本账本 |
| `NATIVE_DELIVERY`（Rust → `PyByteArray`） | 是 | 6.22 MB | 1.56 MB | 唯一的跨语言拷贝 |
| `QIMAGE_WRAP` | **否** | **0 B** | **0 B** | 逐帧记为 0 字节，并用变异探针证明同一内存 |
| `OVERLAY_RASTER` | 仅当有图形/字幕 | +6.22 MB/次 | +1.56 MB/次 | 共享 graphics/caption 阶段各返回一幅新栅格 |
| `QPIXMAP_CONVERSION` | 是 | 6.22 MB 源（平台存储为 ARGB32 8.29 MB） | 1.56 MB（2.07 MB） | `QPixmap.fromImage`，含 RGB24→ARGB32_Premultiplied |
| `DISPLAY_SCALE` | 是（重采样） | 目标画布物理像素 | 同 | 与源栅格无关，随目标面积增长 |
| `CANVAS_PAINT` | 平台内部（NOT-MEASURED 字节） | — | — | 只测时间 |

### 每帧成本（正式路径，6–7 s 连续播放，~183 帧/相位）

窗口 2560×1440（Preview 画布 1035×582 物理像素）。该组相位由已 READY 的代理回答同一
Program demand（栅格档位与原始相同，复制链逐项一致，对照见本节 proxy 两行）：

| 档位 | 交付栅格 | 复制次数/帧 | 复制字节/帧 | 复制耗时/帧 | QPixmap | 重采样 | 绘制 | 显示端合计 | 复制吞吐 | 采样节拍 p50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 完整 | 1920×1080 | 3 | 15.29 MB | 2.05 ms | 0.68 ms | 0.80 ms | 1.13 ms | 3.17 ms | 392 MB/s | 33.7 ms |
| 1/2 | 960×540 | 3 | 5.52 MB | 0.92 ms | 0.17 ms | 0.61 ms | 0.97 ms | 1.89 ms | 147 MB/s | 32.9 ms |
| 1/4 | 480×270 | 3 | 3.18 MB | 1.74 ms | 0.05 ms | 1.66 ms | 0.79 ms | 2.53 ms | 85 MB/s | 32.2 ms |

窗口对照（自动档位，完整档位时的目标面积效应）：

| 窗口 | 画布物理 rect | 自动档位 | 复制耗时/帧 | 重采样 | 绘制 | 采样节拍 p50 |
| --- | --- | --- | --- | --- | --- | --- |
| 1920×1080 | 660×371 | 1/2 | 0.67–0.80 ms | 0.42–0.47 ms | 0.47–0.62 ms | 32.3–32.7 ms |
| 2560×1440 | 1035×582 | 完整 | 2.05 ms | 0.80 ms | 1.13 ms | 33.7 ms |
| 3840×2088 | 1680×945 | 完整 | 2.64 ms | 1.38 ms | 1.64 ms | 33.7 ms |

- **结论 1（复制不是当前主要成本）**：在策略实际选择的档位上，跨语言拷贝 + `QPixmap` 转换
  合计 0.9–2.6 ms/帧，占 33.3 ms 帧预算的 3–8 %；其余约 30 ms 是解码、YUV→RGB24、合成与调度。
  `QPixmap` 转换是其中最大的一项，而它不是“跨语言缓冲”问题。
- **结论 2（最大化窗口的负担是缩放，不是复制）**：同一完整档位下，窗口从 1080p 放大到
  1680×945 画布，复制只从 2.05 ms 增到 2.64 ms（源栅格不变），而重采样 + 绘制从 1.93 ms
  增到 3.02 ms（目标像素变多）。1/4 档位最能说明这一点：复制只有 0.05–1.74 ms，但把
  480×270 放大到 1035×582 要 1.66 ms。物理 4K 最大化（7.7 M 像素目标）未测；任务内
  直接对同一套 Qt 调用做的边界测量（4K 栅格 → 3760×2045，脚本与 JSON 见
  `tests/.tmp/frame-ownership-audit/explore2.py` / `explore2.json`）为重采样 7.8 ms +
  绘制 2.6 ms + `QPixmap` 转换 4.8 ms，属 NOT-MEASURED 产品证据。
- 重复性：逐档对照一律使用手动档位；“自动”相位允许在同一窗口内降档（策略本意），
  因此其交付字节会混合两个档位。同一字节量下，机械负载不同会明显漂移 offscreen harness
  的复制耗时与节拍（本次 0.67–2.65 ms/帧），但复制次数（3 次/帧）与每帧字节量稳定。
- **结论 3（stale / cancelled 不保留大缓冲）**：过期交付在进入缓冲前就被拒绝
  （`dropped`/`generation`/`approximate_demand`），新代次、stall、close 与缓冲裁剪都会
  `released` 并把保留字节量写回 0。稳态保留量：1/2 档 2.07 MB 源 pixmap + 0.98–2.40 MB
  缩放 pixmap；完整档 8.29 MB + 2.40–6.35 MB；协调器缓冲峰值恒为 1 帧
  （1.56 MB / 6.22 MB），反复 seek 12 次仍 ≤ 8 帧上限。
- seek 后首帧：6 次离散 seek 的 p50 452 ms / p95 589 ms / max 830 ms（4K 原始素材冷 seek，
  由解码与 GOP 结构主导，复制占比可忽略）。
- READY 代理接管：同一 demand 改由代理回答后，复制链**不变**（3 次/帧、4.09 MB/帧、
  0.67 ms/帧），差异只在解码成本；代理路径的 `decode_source_kind` 逐帧可见。
- 共享/不共享：真正共享的是“`QImage` ↔ 交付缓冲”（0 字节 + 变异探针）；同一帧在多次重绘
  之间复用同一个缩放 pixmap；真正复制的仍是 Rust→Python、`QImage`→`QPixmap`、
  pixmap→画布物理像素；绘制写入平台后备存储的字节量属平台内部实现，标为 NOT-MEASURED。

### 决定：本批不实施不可变缓冲所有权（方案 A）

- 触发条件不满足：方案 A 只能消除 `NATIVE_DELIVERY` 那一次拷贝（0.13–0.58 ms 实测，
  4K 栅格档约 3.3 ms），而策略选档下它只占帧预算的 0.4–2 %；更大的 `QPixmap` 转换与
  重采样都不在它的作用域内。
- 代价与风险不对称：为 0.1–3 ms 引入 PyO3 `__getbuffer__` 所有权（Rust `Arc` 缓冲 + 只读
  buffer protocol + 跨 Qt 生命周期）会新增一段必须靠不变量证明的 unsafe 边界；审计没有
  证明当前跨语言拷贝是主要成本，因此按停止线只交付测量结论。
- 方案 B 的同尺寸/同格式复用也已排除：Qt 对同尺寸 `scaled()` 已经是 0.01–0.04 ms 的
  直通（实测），没有可省的重复分配；每帧必须重采样是因为“源栅格 ≠ 画布物理像素”，
  而按 `DEC-01` 不允许改变显示采样或几何。
- 重新开放的判据（任一成立即可另开任务）：①目标机器用 4K 物理最大化窗口，且
  `NATIVE_DELIVERY` 稳定超过帧预算的 10 %；②真实素材进入图形/字幕叠层后 `OVERLAY_RASTER`
  每帧 ≥ 2 幅整幅栅格；③解码侧优化到 < 10 ms/帧后，复制占比升到主要成本。
- 真正瓶颈与后续方向：软件 H.264 解码 + YUV→RGB24 + 合成约 30 ms/帧（完整档），
  已有 executor 计数器可细分；物理 4K 最大化时的重采样/绘制走 GPU/RHI 才可能有数量级收益，
  按本文既有规则须另开架构任务。

### 证据与命令

```powershell
python tests/tools/preview_frame_copy_audit/main.py --window 2560x1440 `
  --phases playback,half,quarter,full --report tests/.tmp/frame-ownership-audit/audit_tiers.json
python tests/tools/preview_frame_copy_audit/main.py --phases playback,proxy `
  --report tests/.tmp/frame-ownership-audit/audit_proxy.json
```

- 本次运行的原始 JSON（`audit*.json`）、审计工程 `audit_project.movix.json` 与边界探针
  `explore2.py` / `explore2.json` 留在 `tests/.tmp/frame-ownership-audit/`（不入库，
  可删除后由同一命令重建）。
- 证据边界：offscreen 组合 + 真实算子/解码；采样节拍包含 harness 自己的事件循环泵送，
  不是物理 present；DPI/RHI/GPU、物理声音与用户机器均未测。

## 撤回：Program 画面的 Qt Quick 纹理呈现原型（2026-11-14 原型，2026-11-15 撤回）

**结论：该原型未被接受，已整体撤回。** Program 画面恢复为 2026-11-13 之前已验收的 CPU
呈现路径：已接受帧 → `QImage`（零复制包裹交付缓冲）→ `QPixmap.fromImage` → 平滑重采样到
画布物理像素 → 覆盖层 `paintEvent` 合成构图框/Crop/Mask/选框/辅助线/占位。

- **撤回范围**：唯一 Qt Quick 画面表面（`QQmlComponent` + `setContent`）及其 QML 背板、
  `TEXTURE_UPLOAD` 账本阶段（恢复 `QPIXMAP_CONVERSION` 与 `DISPLAY_SCALE`）、
  `panel_picture_image` 保留量（恢复 `panel_source_pixmap`/`panel_scaled_pixmap`）、
  失败闩存码与 `picture_failure` 诊断 token、对应 i18n 文案与 `.qm`、只服务原型的
  测试与性能探针钩子（`panel_picture_publish` 等恢复为 `panel_source_pixmap`/
  `panel_scale`）。`src/` 已无 `createTextureFromImage`/`QQuickWidget` 呈现链，
  不保留 A/B 开关、fallback 或第二 renderer。
- **撤回理由（真实最大化几何、READY 代理、同素材同协议）**：GUI CPU 每接受帧
  28.3 ms（CPU 基线）→ 37.4 ms（原型），接受帧率 25.2 → 21.2–24.2 fps，即 +9.1 ms/帧、
  −2.5–4 fps 的净回归。成本不来自上传或场景图：把画面表面从树里去掉就回到基线；
  在**基线上挂一个空白 `QQuickWidget`**（无 QML、无纹理、无画面）同样复现 +6–7 ms/帧，
  且随窗口面积增长、与画布面积/栅格字节/是否换帧无关，因此是该宿主控件类自身的每帧开销。
  它能消除的 CPU 工作（`QPixmap.fromImage` 2.2 ms + 覆盖层合入 1.06 ms）小于它带来的
  宿主成本，所以没有任何档位出现收益。原型的清除/场景图释放用例在本机崩溃或失败，
  生命周期缺陷也未关闭。
- **保留的可行性结论**（本次调查仍然成立，供将来判断，不构成实现授权）：①被删除的
  GUI 线程工作在本机可呈现的几何上只有 0.4–1.4 ms/帧，量级与一次 CPU→GPU 上传相同；
  ②`createTextureFromImage` 的 53–90 µs 只是提交，真实传输在
  `beforeRendering → afterRendering` 里且不是 GPU 执行时间；③要得到正收益必须先解释并
  消除那个与画面无关的宿主成本，或改成 GPU 纹理共享（原生纹理互操作），后者本轮不做；
  ④CPU 缓冲共享（`NATIVE_DELIVERY`）与呈现宿主是两条独立层次，互不能替代。
- **重新开放判据**：①宿主成本被 native 级剖析拆清并消除；②清除/场景图释放的生命周期
  有可重复的自动证据；③在真实几何与真实 30 fps 素材上给出正收益。三者缺一不推进。

## Preview 成本归因：解码、CPU 合成、GUI 与呈现（2026-11-15 调查）

本轮只调查与测量，不实施呈现链改造。它回答“一帧节目画面的成本究竟在哪”，并据此决定
下一项优化；`§34`/`§37` 的既有验收边界、接受规则与呈现链语义都不变。所有读数都来自
产品自身代码路径（真实 `NativeVideoExecutor`、真实 Qt 桥、真实 `WorkspaceWindow`），
探针只在任务临时目录内包裹既有函数或读取既有计数器。

### 环境、素材与协议（测量前固定）

| 项 | 值 |
| --- | --- |
| 机器 | Windows，AMD64 Family 25 Model 33，6 核/12 线程，32 GB |
| 桌面 | P275MV 2560×1440 逻辑，DPR 1.5（3840×2088 物理），160 Hz |
| 本机可呈现的最大画布 | 最大化窗口 2560×1392 逻辑 → Preview 画布 **1485×836 物理**（990×557 逻辑） |
| 工程画布 | 1920×1080（探针自建 30 s 连续节目，25 fps，15 段 2 s 同源 Clip） |
| 素材 | 本轮 GUI A/B 用 `preview_25fps.mp4`（2 s、25 fps、纯视频，仓库 fixture）；worker 分项另用 3840×2088 / 30 fps / 241 s 的真实录屏 + 已验证 READY 代理 1280×696（GOP 15） |
| 档位 | 手动固定 `完整`/`1/2`/`1/4`，从不使用 `自动`（避免换档混淆） |
| 冻结协议 | 每样本独立进程；2 s 预热 + 6 s 连续测量；两树交替、样本顺序固定、全部样本保留；有效门限 = 接受 ≥ 20 帧、最长接受间隔 ≤ 600 ms、位置前进 ≥ 窗口 80 % |

`preview_25fps.mp4` 是纯视频：本轮的关键路径成本与是否带音轨无关（见下文“GUI 记账”），
因此没有单列带音轨 A/B；带音轨的 cadence 结论仍由 §29–§32 拥有。

### 一帧节目画面的实际调用链与线程

```text
GUI 线程   5 ms pump 定时器 → AVPreviewCoordinator.pump → _sync_visual → 解析 Program demand
           → 向网格/邮箱发布不可变 PreviewRequest（最新覆盖旧的），不在 GUI 线程编码原生 demand
解码线程   _PreviewVideoDecodeThread：解析解码源（代理校验/stat）→ 编码 NativeVideoDemand
           → executor.submit → 排空 run_next → real_media._build_qt_frame（RGB24→QImage，零复制包裹）
           → 信号到 GUI
Rust worker decode_task：逐层 decode(send/receive) → swscale YUV→RGB24(+tier 缩放) → RGB24 打包
           → 入 GOP 帧缓存 → 共享 compositor（effects/grade/LUT/transform/采样/blend/量化）→ 交付
GUI 线程   accept_video_frame（generation/serial/stale 判定）→ 面板发布 → CPU pixmap 转换与缩放
GUI 线程   → 覆盖层 paintEvent → 平台后备存储 blit
物理 present  NOT-MEASURED（无 PresentMon/ETW）
```

可重叠 / 串行（实测）：H.264 解码跑在解码器自己的 frame+slice 线程上，可与 worker 的
convert/pack/compose **重叠**（低档位上“暴露的”解码只有 0.1–0.3 ms，而同一文件单帧解码
CPU 约 5 ms）；convert → pack → 缓存入账 → compose 在**唯一** worker 线程上严格串行；
交付后 Python 桥在解码线程；接受、状态发布、覆盖层绘制与整窗绘制全部在 **GUI 线程**。

### 分项成本 I：worker（每交付帧 p50 ms，30 fps 节拍顺序播放，工程画布 1920×1080）

代理回答（用户 READY 之后的真实路径，源 1280×696）：

| 档位 | 交付栅格 | convert | pack | compose | GOP 缓存克隆 | 暴露的解码+排队 | worker 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 完整 | 1920×1080 | 0.25 | 0.12 | **6.07** | 0.21 | 0.34 | 7.00 |
| 1/2 | 960×540 | 0.95 | 0.02 | 2.13 | 0.05 | 0.11 | 3.28 |
| 1/4 | 480×270 | 0.47 | 0.01 | 1.41 | 0.03 | 0.06 | 2.03 |

原始媒体回答（代理尚未就绪的窗口期，源 3840×2088）：

| 档位 | 层栅格 | convert | pack | compose | GOP 缓存克隆 | 暴露的解码+排队 | worker 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 完整 | 3840×2088 | 3.58 | 4.73 | 5.46 | **7.27** | 13.3 | **34.57** |
| 1/2 | 1920×1044 | **12.05** | 0.38 | 2.23 | 0.46 | 1.5 | 16.60 |
| 1/4 | 960×522 | 4.22 | 0.07 | 0.90 | 0.20 | 0.32 | 5.84 |

口径与归因规则：

- executor 的 `stage_decode_nanos` 只覆盖 `avcodec_receive_frame`；本构建的
  frame+slice 线程把真正的解码放在 `avcodec_send_packet`，因此该计数器对本素材恒为
  0.00–0.01 ms，**不能**当作解码成本。真正的解码要么被重叠掉（低档位），要么出现在
  “暴露的解码+排队”一列。
- “GOP 缓存克隆”不是独立计数器，而是**实测差值**：同一 demand 重复提交时 `cache_hits`
  路径只做 `payload.clone()` + compose，用它与 miss 帧的差值给出克隆等价成本（完整档
  24 MB → 7.27 ms，1/2 档 6 MB → 0.46 ms，代理完整档 2.7 MB → 0.21 ms）。`store()`/`lookup()`
  都克隆整幅 payload，且不在任何 stage 计数器之内。
- `convert` 与档位的关系不是单调的：4K 源 `完整`档（不缩放）3.58 ms，`1/2` 档
  （3840→1920 双线性）12.05 ms，`1/4` 档 4.22 ms。swscale 的 1/2 下采样是这一轮
  最大的单点异常值。
- `compose` 与**输出**栅格成正比、与源栅格基本无关（1920×1080 ≈ 6–7 ms、960×540 ≈ 2.1–2.8、
  480×270 ≈ 1.0–1.8，另有约 1.2 ms 固定开销）；它是代理路径上最大的单项。

### 分项成本 II：效果、校色与叠层（同一画布，每交付帧 p50 ms）

| 场景 | 档位 | 层栅格 | compose | 相对基线增量 |
| --- | --- | --- | --- | --- |
| 单层、无效果（代理） | 完整 | 1280×696 | 6.07 | — |
| 单层 + 模糊 r=12 源像素 | 完整 | 1280×696 | 27.12 | **+21.1** |
| 两层（4K + 小 PiP） | 完整 | 3840×2088 + 320×180 | 17.55 | **+11.5** |
| 单层 + 基础校色（+0.5 EV / 对比 1.1 / 饱和 1.1） | 完整 | 1280×696 | 100.07 | **+94.0** |
| 同上校色 | 1/2 | 640×348 | 26.40 | +20.3 |
| 同上校色 | 1/4 | 320×174 | 7.32 | +1.2 |
| 4K 源 + 校色 | 1/2 | 1920×1044 | 229.19 | ∝ 层栅格像素 |
| 4K 源 + 模糊 | 1/2 | 1920×1044 | 49.79 | ∝ 层栅格像素 |

用公共 `movix.media.compose_program_canvas_layers` 做的隔离内核复核（无解码、无 Qt；
含一次产品路径不付的 `bytes()` 拷贝，绝对值偏高，增量一致）：1 层 8.41 ms、+模糊 33.91、
+校色 161.33、2 层 41.15。结论：**校色与模糊是按层栅格像素计的标量 f64 内核**
（校色约 110–170 ns/像素，每个像素最多 9 次 `powf`），两层则丢掉单层快路径进入 f64
累加器路径并额外付出整幅分配与量化成本。也就是说：只要 Clip 上有基础校色，Preview 在
完整档就是秒级、1/2 档约 4 fps——这不是解码或 GUI 问题，是**下一个真实瓶颈候选**
（`movix_native` compositor owner，不属于本计划本轮实施范围）。

### 分项成本 III：`raster_scale` 到底减少了什么

| 阶段 | 是否随档位下降 | 证据 |
| --- | --- | --- |
| 容器 I/O（`av_read_frame`） | 否 | 0.01–0.15 ms，各档一致 |
| H.264 解码 | **否，始终全分辨率解码** | `set_output_scale` 只改 swscale 输出与合成栅格；解码帧恒为 coded 栅格 |
| YUV→RGB24（swscale） | 是，但非单调 | 4K 源：完整 3.58 / 1/2 12.05 / 1/4 4.22 ms |
| RGB24 打包（`to_vec`） | 是（∝ 层栅格） | 24 MB→4.73、6 MB→0.38、1.5 MB→0.07 |
| GOP 缓存克隆 | 是（∝ 层栅格） | 7.27 → 0.46 → 0.20 |
| 效果 / 校色 / LUT | 是（∝ 层栅格像素） | 校色 100.1 → 26.4 → 7.3（代理层栅格） |
| 模糊半径 | 半径按 `preview_scale` 同比缩放，**视觉强度不变** | 契约行为，成本仍 ∝ 层栅格 |
| Transform / 采样 / blend / 量化 | 是（∝ 画布栅格） | compose 6.07 → 2.13 → 1.41 |
| 交付 → QImage 包裹 | 是（∝ 交付栅格） | 0.25 → 0.10 → 0.06 |
| GUI 图像转换 / 缩放（`QPIXMAP_CONVERSION`+`DISPLAY_SCALE`） | 是（∝ 画布物理像素） | 见分项 IV 的逐边界读数 |

### 分项成本 IV：GUI 线程与呈现（A/B，最大化窗口，画布 1485×836 物理）

树：`CPU 基线` = 已恢复的 CPU pixmap 呈现路径，`原原型` = 已撤回的 Qt Quick 纹理路径。
同一素材、同一工程、同一档位、同一几何、交替运行；下表是 2026-11-15 那一轮的读数。

| 单元 | n | 接受帧 fps | GUI CPU ms/接受帧 | GUI 单核占用 |
| --- | --- | --- | --- | --- |
| CPU 基线 完整 | 8 | 24.66–25.17 | 26.71–28.94（中位 28.30） | 0.659–0.719 |
| 原原型 完整 | 8 | **21.20–24.21** | 33.71–39.86（中位 37.43） | 0.801–0.856 |
| CPU 基线 1/2 | 2 | 25.00–25.05 | 23.65–24.58 | 0.592–0.615 |
| 原原型 1/2 | 2 | 23.55–23.83 | 35.07–35.32 | 0.832–0.836 |
| CPU 基线 1/4 | 2 | 24.79–24.99 | 27.81–29.05 | 0.695–0.720 |
| 原原型 1/4 | 2 | 24.65–25.13 | 33.32–34.84 | 0.837–0.859 |
| CPU 基线 完整（最小窗口 483×272 画布） | 2 | 25.16 | 25.77–26.01 | 0.645–0.648 |
| 原原型 完整（最小窗口） | 2 | 25.14–25.31 | 31.04–31.15 | 0.780–0.788 |

逐边界读数（最大化 / 完整档，中位）：

| 边界 | 原原型 | CPU 基线 |
| --- | --- | --- |
| 面板发布新画面 / 交给画面表面 | 0.10 | — |
| `QPixmap.fromImage` + `SmoothTransformation`（2 次调用/帧） | — | **2.20** |
| 覆盖层 `paintEvent`（含旧路径的 pixmap 合入） | 0.15 | 1.06 |
| `updatePaintNode`（`createTextureFromImage` 提交，GUI 线程） | 0.10 | — |
| `beforeRendering→afterRendering`（场景图 + 提交，GUI 线程） | 1.34–1.50 | — |
| `QQuickWidget.paintEvent` | 0.001 | — |
| 账本保留量 | 画面图像 6.22 MB | `panel_source_pixmap`+`panel_scaled_pixmap` 13.25 MB |
| 空闲（暂停）GUI CPU | 2.7 ms/s | 2.7 ms/s |

**宿主成本是净回归的来源**（隔离实验，全部同几何、同协议，`原原型` 树内）：

| 变体 | GUI CPU ms/帧 | fps |
| --- | --- | --- |
| 完全没有 Quick 画面表面（呈现边界失败一次，走既有失败语义） | 26.90–29.39 | 25.16 |
| 画面表面在首帧后隐藏（不上传、不渲染） | 33.66–36.60 | 23.85–24.83 |
| 保留表面但不再发布任何画面 | 35.18–35.48 | 23.89–24.31 |
| 只发布 1×1 画面（上传几乎为零） | 34.25 | 24.31 |
| 正常 | 33.71–39.86 | 21.20–24.21 |
| **CPU 基线 + 一个空白 `QQuickWidget` 子控件（无 QML、无纹理、无画面）** | **34.15–36.61** | **22.82–23.27** |
| CPU 基线，正常 | 26.71–28.94 | 24.66–25.17 |
| CPU 基线，不再发布任何画面 | 27.52–28.25 | 25.16 |

这张表是撤回决定的依据：把 Quick 画面表面从树里拿掉就回到基线水平；而在**基线上挂一个
什么都不画的空 `QQuickWidget`** 就能复现出同样多的成本，因此 +6–7 ms/帧不是上传准备、
格式转换、纹理创建/mipmap 或场景图回调（那些合计只有 1.3–1.6 ms，且把画面完全停掉也不
消失），而是**这个控件类本身在每一帧都要付的宿主成本**。它具体落在 Qt 的哪个调用里
**NOT-MEASURED**（`paintEvent` 只有 0.001 ms，成本在 Quick 自己的事件/后备存储路径内，
需要 native 级剖析才能再分）。可观测旁证：成本随窗口面积增长（最小窗口 +5.2 ms、
最大化窗口 +6.8 ms），与画布面积、栅格字节、是否换帧无关。

### 分项成本 V：seek 与投机合成

- 离散 seek（4K 原始媒体、单关键帧；每次新 generation）p50 **123–139 ms**，三个档位相同
  ——seek 成本由 GOP 结构与解码决定，与档位无关。
- 前向 +4 s 跳转：原始 4K 约 **0.75–0.96 s**（≈0.2 s / 跳转秒）；同一跳转在 READY 代理
  （GOP 15）上 **10.6–11.8 ms**。
- 真实 Workspace 里 `frames_composed / 接受帧` = **2.8–3.6（完整）/ 5.0–5.4（1/2）/
  5.6–5.7（1/4）**：worker 每交付一帧要合成 3–6 幅画面（有界前瞻与切点预热）。完整档
  6.8 ms × 3.5 ≈ **24 ms worker CPU / 交付帧**。它在另一线程上，因此不是当前的关键路径，
  但一旦合成或效果变贵，这条放大链会先撞预算。

### 归因结论

1. **代理就绪后的关键路径是 GUI 线程，不是解码，也不是 CPU 合成。** 最大化窗口下
   GUI 线程每帧 28.3 ms（CPU 基线），worker 每交付帧只有 7.0 ms（另有 3.5 倍投机合成，
   见分项 V）；25 fps 时 GUI 已占 0.66–0.72 核。
2. **GUI 成本里只有 1–3 ms 是画面呈现**：`QPixmap.fromImage` 2.2 + 覆盖层合入 1.06；
   而且在基线里把整段画面工作停掉后 GUI 总量不变（标签重绘本来每帧都要发生）。其余约
   25 ms 是播放驱动的**应用侧每帧记账**，它不是窗口面积的函数（最小窗口 26.2 ms、
   最大化 27.5–28.3 ms）。下一节的采样器把这 25 ms 拆开。
3. **GPU 呈现原型在真实几何上是净回归**（+9.1 ms/帧、−2.5–4 fps，成本来自宿主控件本身），
   已按上节撤回。
4. **解码只在代理未就绪的窗口期成为成本**，且那是**全栅格内存带宽**问题（4K convert 3.58 +
   pack 4.73 + 缓存克隆 7.27 + 暴露解码 13.3 = 34.6 ms/帧），不是“软解极限”。代理就绪后，
   暴露的解码+排队只有 0.1–0.34 ms/帧。
5. **校色与模糊是目前最贵的真实算子**（校色 110–170 ns/层栅格像素），属于 `movix_native`
   compositor owner，是下一项独立候选。

## GUI 每帧观察的重复 snapshot 派生（2026-11-15 交付）

### 采样器与测量扰动

cProfile 会把同一个窗口的总时长从约 28 ms/帧抬到 85 ms/帧，只能读调用关系，不能读毫秒。
本次改用**低开销统计采样**：一个后台线程按 0.75 ms 间隔用 `sys._current_frames()` 读取
GUI 线程的 Python 栈，按样本计数聚合

- **leaf**（每样本最内层 Python 帧，作为独占成本的近似），
- **inclusive**（该样本栈里出现过的每一帧）。

叶子落在探针自身（`probe:pump`）的样本就是“GUI 线程正在 Qt/C++ 事件派发里，或根本没有
Python 帧在跑”，这一桶把 Qt 内部工作与空闲合在一起，因此它**不能**再被细分，也不能被当作
Qt CPU 时间。每样本另用 `time.thread_time()` 记录 GUI 线程 CPU，用于把样本份额与 CPU 占用
对齐：本轮 GUI CPU 占墙钟 0.50–0.58，而 `probe:pump` 份额 40–57 %，即 **GUI 线程的 CPU 时间
几乎全部花在 Python 应用侧**，Qt/C++ 与绘制占很小部分。

测量扰动：同一 `reuse` 代码态交替跑 2 个“无采样器”与 2 个“有采样器”样本，得到
52.5 / 46.4 / 60.4 / 38.7 ms 每接受帧——**采样器的方向与量级完全落在本机外部负载造成的
run-to-run 噪声之内**（本机采样期间 `Win32_Processor.LoadPercentage` 63–86 %），因此不能
宣称“采样器无扰动”，只能宣称“扰动低于本机噪声”。也正因为绝对毫秒不稳定，本节的**主证据
是调用数、派生次数与 CPU 份额**（与负载无关），墙钟毫秒只作旁证。

### 一帧被接受的 Program 位置在 GUI 线程做了什么

```text
GUI 线程  QTimer(5 ms) → AVPreviewCoordinator.pump → display_state → _on_controller_state_observed
          → _deliver_transport_position  (QTimer.singleShot(0) 合并)
          → _flush_transport_position → ProductShell._accept_preview_transport_position
          → _route_preview_playhead
              ├─ CommandRouter.tab_target_and_projection → _coherent_workspace()
              │     → ProjectSession.observe()（每标签每次一个）          ← snapshot 派生
              ├─ update_interaction → _refresh_tab_interaction → _coherent_workspace()
              │     → ProjectSession.observe()                            ← snapshot 派生
              ├─ 重新 tab_target_and_projection（interaction revision 已变）
              │     → _coherent_workspace() → ProjectSession.observe()    ← snapshot 派生
              └─ _publish_timeline_render(target, projection)
                    ├─ render_owner.publish_selection(...) → QML envelope
                    ├─ _refresh_canvas_selection_editor → _project_for_tab()
                    │     → ProjectSession.observe()                      ← snapshot 派生
                    └─ _sync_clip_compositing_instant → …
```

采样（最大化窗口、手动 `完整`、`preview_25fps.mp4`、6 s 连续播放；**撤回前的代码态**，
即下面 `derive` 变体）给出的 inclusive 份额：
`_flush_transport_position` 52.5 %、`ProjectSession.observe` 48.4 %、
`_coherent_workspace`/`tab_target_and_projection` 24.7 %、`_refresh_tab_interaction` 12.3 %、
`_publish_timeline_render` 15.4 %、`_refresh_canvas_selection_editor` 11.8 %、
`_project_for_tab` 11.8 %。画面路径本身很小：覆盖层 `_paint_canvas` 0.58 %、
`_publish_display_cost` 0.84 %、`_scale_preview_pixmap` 0.31 %、`set_av_preview_state` 0.42 %。

调用数（同一代码态，`--count-calls`）：

| 单元 | 每接受帧调用 | 来源（次数/接受帧） |
| --- | --- | --- |
| `ProjectSession.observe()` | 8.85 | `_coherent_workspace` 4.6、`_refresh_tab_interaction` 2.1、`_project_for_tab` 2.1 |
| 规范 snapshot 派生 | **17.69** | `observe()` 8.85 + `ProjectSessionObservation.__post_init__` 8.85 |

也就是说：**播放时工程内容一个字节都没变，GUI 线程却每接受帧把整份工程序列化 17.7 次。**

### 一次派生的真实独占成本（纯 Python，无 Qt/解码）

同一 15 Clip / 1 Track 工程（规范字节 18 925 B）：

| 单元 | p50 | p95 |
| --- | --- | --- |
| `Project.validate()` | 0.417 ms | 1.125 ms |
| semantic document 构造 | 0.123 ms | 0.284 ms |
| `json.dumps`（sort_keys/紧凑分隔符） | 0.341 ms | 0.720 ms |
| `sha256` | 0.010 ms | 0.083 ms |
| `create_project_semantic_snapshot`（含上面全部） | **0.882 ms** | 2.630 ms |
| `Project._clone_for_edit()` | 0.0004 ms | 0.0019 ms |

因此一次 `observe()` 在撤回前是 0.88（`observe` 派生）+ 0.42（guard 的 `validate`）+
0.88（guard 再派生）= **2.18 ms**，每接受帧 8.85 次 ≈ **19 ms**，与采样份额（约 48 % ×
40–50 ms/帧）一致。

### 唯一实施增量：观察复用已发布 state 的规范 snapshot

`ProjectSession` 在发布每个 state 时已经为该 exact Project 派生过一次规范 snapshot
（`_PublishedSessionState.semantic_snapshot`，`dirty`、退出摘要与恢复捕获都消费它）。
`observe()` 与 `_observation_from_state()` 之前又对交付的 clone 重新派生一次，然后交给
`ProjectSessionObservation.__post_init__` 再派生并比较——同一份不可变的工程值被序列化了
两次。本次改为：

- `observe()` 不再内联构造，改用唯一私有构造入口 `_observation_from_state()`；
- 该入口把 `state.semantic_snapshot` 交给 observation，不再对 clone 重新派生；
- **guard 完全保留**：`__post_init__` 仍从交付的 `project` 重新派生并逐字节比较，因此
  “snapshot 描述这个 Project”这条一致性仍是**被验证**的（不是假设），并顺带把
  “published state 的 snapshot 与 project 一致”变成可检测的不变量。

依赖键与失效条件：本次没有引入缓存，只使用了 state 自身的字段。任何 publish（编辑/Undo/Redo、
Save/Save As 的 baseline 与 status 变化、Close）都会产生**新的 state 对象**并带上该次提交
派生出的 snapshot，因此没有第二份新鲜度权威、没有容量上限、没有跨标签或跨工程泄漏，
也不需要人工失效点。`Project` 的交付语义不变（每次仍是独立 clone，消费方可读不可写）。

不变量（逐值不变）：接受规则/generation/serial/stale/exact、像素与呈现路径、Project schema、
history/dirty/revision、Recovery、Export、Diagnostics、媒体绑定与代理 provenance。
本次没有新增导入、没有新增公共 API、没有新增第二 owner。

### 前后对照（同机、同协议、交替、全部样本保留）

“前”是探针在同一进程内**重放撤回前的构造**（`derive`），其余代码完全相同，因此两半的差值
只来自这一处构造。`快照 CPU 份额` 取 leaf `create_project_semantic_snapshot` 的样本占比，
它与外部负载无关；毫秒与 fps 受本机 63–86 % 外部负载影响，只作旁证。

| 样本对 | 树 | GUI CPU ms/接受帧 | 快照 CPU 份额 | 接受 fps | 接受间隔 p95 |
| --- | --- | --- | --- | --- | --- |
| 1 | derive / reuse | 53.93 / 50.09 | 34.55 % / 20.56 % | 10.3 / 11.3 | 170 / 210 ms |
| 2 | derive / reuse | 57.58 / 40.70 | 33.26 % / 20.01 % | 9.0 / 14.3 | 257 / 120 ms |
| 3 | derive / reuse | 46.88 / 43.50 | 34.26 % / 22.74 % | 10.6 / 12.4 | 205 / 128 ms |
| 4 | derive / reuse | 49.82 / 44.74 | 35.16 % / 23.06 % | 11.5 / 11.0 | 155 / 150 ms |
| 中位 | derive / reuse | 51.9 / 44.1（−15 %） | **34.3 % / 21.6 %（−12.7 pp）** | 10.5 / 11.8 | 187 / 139 ms |
| `1/2` 档对照 | derive / reuse | 49.28 / 35.74 | 33.69 % / 21.47 % | 10.8 / 13.3 | 244 / 130 ms |

- 每接受帧的规范 snapshot 派生 **17.69 → 9.39**（`--count-calls` 前后各测一次），即目标
  重复工作减半；每次 `observe()` 的墙钟 2.18 → 1.30 ms（同一探针内 48.89 → 33.89 ms/接受帧）。
- 剩余 9.39 次/帧是 observation guard 自己的验证，以及 8.85 次/帧的 `observe()` 调用本身
  （其中 4.6 次来自 `_coherent_workspace`）。两者都不在本轮改动范围内：前者是必须保留的
  校验，后者属于命令读取的 freshness 语义。
- 最长无新帧间隔（含首尾）：derive 0.276/0.423/0.278/0.267 s，
  reuse 0.284/0.364/0.214/0.234 s；尾部没有系统性回归，样本对 2 的 0.364 s 出现在该对
  最重的外部负载（86 %）下。
- **机器状态提示**：同一 `git archive HEAD` CPU 基线树在 2026-11-15 那一轮是 26.7–28.9 ms/帧、
  24.7–25.2 fps，在本轮重测是 46.9–54.0 ms/帧、10.3–11.5 fps（采样期间外部负载 63–86 %）。
  两轮绝对数字**不可横比**，只有同轮交替的差值可以读。

### 未测边界

- **NOT-MEASURED**：物理 present / swap interval / DWM、GPU 执行、物理声音；Qt/C++ 侧那部分
  GUI 时间（叶子落在 `probe:pump` 的样本把 Qt 派发与空闲合在一起）。
- 本轮 GUI A/B 使用固定 25 fps、纯视频 fixture；带音轨工程的 cadence 不在本轮（快照成本与
  音轨数量无关，但未实测），真实 30 fps 素材的 GUI 数字仍是按每帧成本外推。
- 采样器自身扰动低于本机噪声，未能给出独立上界。
- 临时证据（可重建、不入库，位于 `tests/.tmp/preview-cpu-gui-cost-20261115/`）：
  `gui_stack_sampler.py`（采样器 + 调用计数 + `derive` 重放）、`run_ab.py`（交替 A/B）、
  `snapshot_cost_split.py`（纯 Python 分项）、`withdrawn-prototype/`（撤回的
  `_preview_picture_surface.py`、`program_picture.qml` 与 `test_qt_preview_picture_surface.py`
  存档，仅供复审对照）、`reports/*.json`（全部原始样本）。清理条件：整个目录可删除；删除后
  由同一脚本按同参数重建。

## 播放头与命令投影：一次接受位置一次 coherent 读取（2026-11-16 交付）

本轮只削减 GUI 应用侧**已确认的重复工作**：同一个已接受 Program 位置在命令投影链上被
读取、派生和发布多次。不恢复 GPU 呈现原型、不做零拷贝，也不改解码器、compositor、
音频主时钟、Preview generation/stale、Project schema 与 Project 语义。

### 测量协议与扰动

沿用上一轮的低开销统计采样（0.75 ms 间隔读取 GUI 线程 Python 栈，leaf/inclusive），
外加每个边界调用的计数与独占计时。固定协议：真实 `WorkspaceWindow`、最大化窗口
（2560×1392 逻辑，DPR 1.5，Preview 画布 1485×836 物理）、手动固定档位（不用自动）、
同一工程/Program/画布/DPR、2 s 预热 + 5–6 s 连续播放、每样本独立进程、A/B 交替、
样本顺序固定、全部样本保留、记录外部 CPU 负载（3–33 %，未按结果筛选）。

两个 workload：15×2 s 同源纯视频（1920×1080 工程画布，`preview_25fps.mp4`）与
12×2 s 真实带音轨素材（`av_sync_preview.mp4`，160×96、25 fps、32 s，音频主时钟驱动）。
“前”变体是**在同一进程内重放被删除的调用序列**（探针专用，不改产品路径）；它的
`ProjectSession.observe` 计数 4.132 次/接受帧与本轮改动前的独立测量（4.13）一致，
因此重放是等工作量而不是“只是更慢”。

计数器扰动：同一 A/B 在 `--count-calls 0` 下重跑，after 24.58/24.83 ms、before
27.32/27.96 ms（中位 24.71 / 27.64），与带计数器的 23.72 / 27.58 只差 0.6–0.9 ms，
且差值方向与量级不变。采样器本身仍只作为 leaf/inclusive 份额证据，不当作毫秒。

### 一帧被接受的 Program 位置在 GUI 线程实际做了什么（修复前）

```text
_route_preview_playhead
  ├ tab_target_and_projection → _coherent_workspace       矩阵#1 + 每标签 observe
  ├ update_interaction        → _refresh_tab_interaction  再次 observe（仅比对/写入）
  └ tab_target_and_projection → _coherent_workspace       矩阵#2 + 每标签 observe（重新发布）
       └ _publish_timeline_render
            ├ publish_selection                          （envelope 构建，0.12 ms）
            ├ _refresh_canvas_selection_editor → _project_for_tab   再一次 observe
            └ _sync_clip_compositing_instant  → _project_for_tab / _playhead_for_tab
```

修复前每接受帧（最大化、完整档、n=151）：`ProjectSession.observe` **4.13 次**
（7.49 ms，其中规范 snapshot 派生 5.19 ms）、`_coherent_workspace` **2.11 次**
（6.60 ms）、命令矩阵 `_publish_tab` x `_target_state` **2.11 / 249 次**（3.59 ms）、
`_refresh_canvas_selection_editor` 1.90 ms（几乎全部是那一次多余 observe）、
`_route_preview_playhead` inclusive **11.61 ms（GUI 帧的 ~40 %）**。同一 published
state 被重复 observe 的比例为 623/624（1.00），即“工程一个字节都没变，却重复读取和
规范序列化”。

### 唯一实施增量：一次接受位置一次 coherent 读取

- **命令 owner**（`movix.app.workspace_commands`）新增私有入口
  `advance_playhead_and_projection(...) -> (target, projection, advanced) | None`：
  先用 owner 自己的 interaction 记录（`_InteractionRecord.playhead`，本来就是该投影的
  唯一播放头权威）做一次轻量 live-tab 判定，必要时按既有语义把 runtime revision 推进
  一次，然后做**一次** `_coherent_workspace()`（与其它消费者完全相同的那次读取），
  返回该位置的 target 与 projection。位置未变化时返回 `advanced=False`，不推进、不发布。
- **shell**（`movix.ui.qt`）的 `_route_preview_playhead` 先跑完既有 gate（header intent、
  modal/IME、Timeline 手势、action menu）再读取：被阻塞的帧不再为了丢弃结果而评估整张
  命令矩阵；未阻塞的帧用上面这一次读取，并把同一个 projection 交给
  `_publish_timeline_render`、`_refresh_canvas_selection_editor` 与
  `_sync_clip_compositing_instant`。画布选择与 Clip 叠加不再各自 `_project_for_tab`
  （各一次 observe）；Clip 叠加的 Clip-local 时刻直接取 envelope 的 `playhead`，
  不再经 `_playhead_for_tab`（`snapshot_for` + `tab_projection` 两次 coherent 读取）。

完整输入依赖键与失效：位置（`_InteractionRecord.playhead`，位置变化才推进
runtime revision）、tab/session/runtime/runtime_generation 身份、Project revision 与
selection（随 `_coherent_workspace` 的每次读取重新派生），以及 envelope 发布前的
renderer epoch/generation。编辑、Undo/Redo、Save/Save As、切标签、关闭都在原位置发布
新的 session state，因此下一次读取自然得到新 Project —— **没有引入缓存**：复用范围仅限
一次调用栈内的一个 `_TabProjection` 对象，没有容量、生命周期或跨 turn 保留，也没有第二份
freshness oracle。`stale`/identity 不匹配返回 `None`（零发布），异常仍按原样向上抛出
（不发布、保留 pending 位置）。

### 前后对照（同协议、交替、全部样本保留）

| 组 | 变体 | n | GUI CPU ms/接受帧 | 接受 fps | 接受间隔 p95 | 最长无新帧 | GUI 单核占用 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 纯视频 完整 | 前 | 4 | 26.70–28.66（中位 27.58） | 25.15–25.18 | 43–60 ms | ≤ 0.066 s | 0.671–0.721 |
| 纯视频 完整 | 后 | 4 | **22.87–24.27（中位 23.72）** | 24.96–25.16 | 53–55 ms | ≤ 0.096 s | **0.575–0.606** |
| 纯视频 1/2 | 前 | 2 | 25.56–25.97（25.77） | 25.16–25.17 | 41 ms | ≤ 0.057 s | 0.643–0.653 |
| 纯视频 1/2 | 后 | 2 | **21.42–21.63（21.52）** | 25.16–25.17 | 41 ms | ≤ 0.057 s | **0.539–0.544** |
| 带音轨 完整 | 前 | 3 | 24.93–26.29（25.05） | 25.16–25.20 | 59–61 ms | ≤ 0.066 s | 0.627–0.662 |
| 带音轨 完整 | 后 | 3 | **21.45–22.69（21.95）** | 25.18–25.21 | 53–55 ms | ≤ 0.062 s | **0.541–0.572** |
| 纯视频（无计数器对照） | 前 / 后 | 2 / 2 | 27.32–27.96 / 24.58–24.83 | 25.2–25.3 / 25.0–25.2 | 43–59 / 42 ms | ≤ 0.065 / 0.095 s | 0.688–0.709 / 0.615–0.625 |

- 每接受帧调用数（中位）：`ProjectSession.observe` **4.13 → 1.13**、
  `_coherent_workspace` **2.11 → 1.12**、命令矩阵 `_publish_tab` **2.11 → 1.12**
  （`_target_state` 249 → 132，即一张矩阵）、`_coherent_workspace` 内观察重复率
  1.00 → 仍为“每次读取一次”（重复的是**必须**的读取，不再有同 turn 重复）。
- 独占成本（ms/接受帧，中位）：`ProjectSession.observe` 7.49 → 2.11、
  `_coherent_workspace` 6.60 → 3.47、`_publish_tab` 2.47 → 1.30、
  `_publish_timeline_render` 2.81 → 1.04、`_refresh_canvas_selection_editor`
  1.90 → 0.14、`_route_preview_playhead` 11.61 → 4.4。
- 接受的 fps 在 25 fps 素材上本来就由时钟决定（±0.2），因此 fps 不是本轮指标；
  可读的是 GUI 单核占用 0.66–0.72 → 0.54–0.61 与每帧成本 −3.3 至 −4.0 ms。
- 带音轨组的播放推进与墙钟一致（5.0 s / 5 s 窗口、126 帧），buffering/underrun/
  audio epoch 由既有音频链路拥有，本轮未改；`Project`/history/dirty/revision 在所有
  自动用例里逐值不变。

### 仍未覆盖 / 下一瓶颈（本轮未实施）

- 采样器把 Qt/C++ 派发与空闲合并（leaf 落在 `probe:pump`），**物理 present、DWM、
  GPU 执行、物理声音均为 NOT-MEASURED**；本机 DPR/窗口几何只代表这台机器。
- 追加诊断（同一真实工程、Timeline 放大到 16 px/s 触发 75 %→35 % follow）显示**另一簇**
  重复读取比本轮更大：每接受位置 `router.snapshot()` 5.8 次、`snapshot_for()` 4.3 次，
  来源是 `_publish_qt_interaction`（132 次/3 s）、`_project_actions`（103 次）与
  `_dispatch_timeline_viewport_command` / `_accept_timeline_viewport_proposal`
  （一次 viewport 命令读 2 次 coherent：`snapshot()` + `tab_projection()`）。该场景
  45 个接受位置/3 s（15 fps）下 `observe` 达 14.7 次/位置。按窗口切分后确认其中
  `_publish_qt_interaction` / `_project_actions` 的多数调用属于打开与 zoom 的准备阶段，
  真正随每一位置重复的是 viewport proposal 接受链；该链已由下一节（2026-11-17）实施，
  命令/zoom 的一次性路径与 `_project_actions` 未改，见下一节“仍未覆盖”。
- 临时证据（可重建、不入库，`tests/.tmp/preview-gui-projection-dedup-20261116/`）：
  `probe.py`（采样器 + 边界计数 + before 重放）、`run_ab.py`（交替 A/B）、
  `observe_callers.py`（follow 场景调用来源归因）、`reports/*.json`（全部原始样本）、
  `nc/`（三组负向变异前的源码副本）。清理条件：整个目录可删除，按同参数重建。

## 播放头跟随平移的重复 coherent 读取（2026-11-17 交付）

本轮只削减 `TE-REQ-039A` follow 水平平移期间 GUI 线程**已确认的重复工作**：一次
viewport proposal 的接受链把同一步不变的命令状态读了三次并各自重算整张命令矩阵。
不改 follow 触发/回置比例、pan 步数、pan 步长、命令可用性语义、Preview
generation/stale、Project schema 与 Project 语义，不引入缓存或第二份 freshness oracle。

### 复现协议（测量前固定）

真实 `WorkspaceWindow`（offscreen、1920×1080、DPR 1.0、Timeline inner 1376×376），
`horizontal_scale = 16`（= 1600 px/s，由真实 Zoom In 工具按钮到达），2 s 预热 + 4 s
测量窗口，每样本独立进程。workload 都由仓库 fixture 生成：单样本 A/B 用 15×2 s 同源
纯视频（30 s 节目，`preview_25fps.mp4`，1920×1080 工程画布、25 fps edit rate），配对
重放用 40×2 s 同源纯视频（80 s，同一素材）与 40×2 s 真实带音轨素材
（`av_sync_preview.mp4`，160×96、25 fps、32 s 源、音频主时钟驱动）。记录工程、媒体、
窗口几何、DPR、时间密度、固定 Manual 预览档位、预热与测量窗口，全部样本保留，并记录
外部 CPU 负载（起始 2.5–34.2 %，未按结果筛选）。

指标分母区分三类事件：`routed_positions`（`_accept_preview_transport_position` 路由
的已接受 Program 位置）、`accepted_frames`（面板 `set_av_preview_frame` 接受的真实
视频帧）、`follow_animations`（新启动的 pan）与 accepted proposal（`_accept_timeline_viewport`
返回 True 的 pan 步）。GUI 成本用 `time.thread_time()` 包住测量窗口；同一协议下对
“人为加 200 次 `_coherent_workspace()`”做校准，GUI CPU 增量与单独计时的读取成本一致
（−15 % 以内），因此该时钟在 Qt 事件循环内可用于分项对照。

### 归因：一个位置在 follow 期间实际做了什么（修复前）

```text
_advance_playhead_follow（Python adapter QTimer，16 ms）
└ _emit_viewport_proposal → shell._accept_timeline_viewport
   ├ router._accept_timeline_viewport_proposal
   │  ├ snapshot()          ← coherent #1（2 × Workspace.observe + 1 × 每标签
   │  │                        ProjectSession.observe + 整张命令矩阵）
   │  ├ tab_projection()    ← coherent #2（同上，再算一次整张矩阵）
   │  └ _workspace.observe()
   └ _apply_timeline_viewport_proposal
      ├ _workspace.observe()
      ├ _target_for_tab → snapshot_for()  ← coherent #3（同上，再算一次整张矩阵）
      └ publish_viewport → _set_render_envelope → QML keyed rows
```

一次 pan 是 8 步，因此**一次 follow 平移重算 24 次整张命令矩阵**（8 × 3），而
Project、selection、playhead 与 interaction 在这 8 步内都没有变化：proposal 只移动
presentation offset。纯视频 30 s 工程（15×2 s）、4 s 窗口（84 个接受位置 / 8 次 pan / 61 个
accepted proposal）实测：每接受位置 `_coherent_workspace` **3.39 次**、
`ProjectSession.observe` **3.43 次**、`_publish_tab` 3.39 次、`_target_state`
**400 次**（= 3.39 × 118）；`_accept_timeline_viewport` inclusive **16.91 ms/位置**
（≈ 23 ms/步），其中 `router._accept_timeline_viewport_proposal` 7.99、`_apply` 8.90、
`_target_for_tab` 4.11 ms/位置。

窗口切分后确认上一节记录的另一簇调用里，`_publish_qt_interaction` 与
`_project_actions` 在测量窗口内只有 1–4 次（其余属于打开工程与 28 次 zoom 按钮的
准备阶段），因此**按每位置重复**的成本集中在上述接受链，而不是命令发布本身。

### 实施增量：一次 proposal 一次 coherent 读取 + 发布前轻量复核

- **命令 owner**（`movix.app.workspace_commands`）新增私有入口
  `_WorkspaceCommandProjectionOwner.accept_timeline_viewport_proposal(proposal, require_focus=…)`：
  一次 `_coherent_workspace()` 同时给出当前标签的 command target 与该 instant 的
  projection，并用这一份读取评估**完全相同的** current-tab / tab READY / session READY /
  focus / modal / IME / drag 门；返回 `(target, projection) | None`。
- `WorkspaceCommandRouter._accept_timeline_viewport_proposal` 改为薄委托（保留
  `require_focus` 类型校验、proposal 结构校验与 `None` 语义），只有 shell 一个 caller。
- **接受→发布的新鲜度防线**（`confirm_timeline_viewport_projection`）：命令 owner 在
  `_PublishedTabProjection` 中记录这次投影是由哪些输入派生出的（interaction 记录、
  Preview/Export observation、应用级 modal 位与已发布 revision）；shell 在真正
  `publish_viewport` 之前用同一把 owner 锁复核这些输入是否仍是当前值，并重新
  `Workspace.observe()` 比对 tab/session/runtime identity、tab/session/project/runtime
  revision、current-tab、tab READY 与 workspace ACTIVE，返回被确认的那次 observe 供
  publish 使用。任何编辑、Undo/Redo、切标签/关闭、session/runtime 替换、focus epoch 或
  selection correlation 变化、modal 变化、Preview/Export observation 更换或同一标签的
  再一次发布都会让 proposal 返回 `False` 且零发布。
- **shell**（`movix.ui.qt`）的 `_accept_timeline_viewport` 把接受返回的同一个 projection
  传给 `_apply_timeline_viewport_proposal(projection=…)`；`projection is None` 分支
  （拖动绑定 `binding.vertical_scroll_target()` 与 `_execute_timeline_viewport_effect`
  命令路径）仍用原 `_target_for_tab` 完整比对，行为不变。
- **回归**：`tests/app/test_workspace_commands.py` 的
  `test_timeline_viewport_acceptance_reads_one_coherent_instant`（每 proposal 一次
  coherent 读取）与
  `test_timeline_viewport_publish_rejects_change_after_accept`（accept 后注入
  interaction 变化、同标签再发布、真实编辑与切标签，全部拒绝且无 Project/history/dirty
  副作用）；`tests/ui/test_qt_timeline_playhead_transport_semantic.py` 的
  `test_follow_pan_step_accepts_one_coherent_instant`（真实播放中每接受 pan 步恰好一次
  coherent 读取）与
  `test_follow_pan_publishes_nothing_after_a_later_state_change`（真实 follow 步在 accept
  与 publish 之间打开 modal，envelope、viewport revision、offset 与 Project 全部不变）。
  两个新鲜度用例在把复核改成恒真时都会失败，已做负向变异验证。

修复后的调用链：

```text
_advance_playhead_follow（Python adapter QTimer，16 ms）
└ _emit_viewport_proposal → shell._accept_timeline_viewport
   ├ owner.accept_timeline_viewport_proposal
   │  └ _coherent_workspace()   ← coherent #1：target 与全部门来自这一次读取
   └ _apply_timeline_viewport_proposal(projection=…)
      ├ confirm_timeline_viewport_projection
      │  ├ 1 × 普通 Workspace.observe()（非 coherent、无 ProjectSession.observe、
      │  │  无命令矩阵）＋ tab/session/runtime 修订与 identity 比对
      │  └ 零额外 coherent 读取：已发布 projection 的输入身份仍为当前值才放行
      └ publish_viewport → _set_render_envelope → QML keyed rows
```

保留的输入依赖键与失效语义逐项不变：proposal 的
tab/session/runtime/generation、`base_viewport_revision`、`renderer_epoch`、
`render_generation`、`WorkspaceStatus`/`current_tab_id`/tab READY/session READY、
modal/IME/text-focus/drag 门、workspace ACTIVE 与 `viewport_acceptance_open`。读取
失败、identity 不匹配、stale、revoke、拖拽中、非 current-tab 仍返回 `None` 并零发布，
异常仍向上抛出。**没有缓存，也不依赖“同一同步调用栈不会变化”**：accept 只复用一次
coherent 读取的结果，publish 前仍以 owner 锁内的轻量复核确认该 projection 未被后来的
编辑、interaction 变化或新发布取代，最坏答案是“这一步不发布”，由 16 ms 后的下一步重新
accept。编辑/Undo/Redo/切标签/关闭既在下一次读取可见，也在 accept→publish 之间被拦下。

### 前后对照（同机、同协议、全部样本保留）

跨进程 A/B 的“前”变体由 `--tree tree-before/src`（`3285f0a` 的 `src` 归档）插入
`sys.path` 头部，“后”变体不插入任何树；每个样本报告都写入实际导入的
`movix.__file__`，只有它落在对应树时才计入。早先版本的 runner 对**两个**变体都传了
`--tree`，因此 `reports/tree-*.json` 与 `reports/cpu-video-*.json` 里标为 “after” 的
样本实际加载的仍是旧树（`movix_file` 全部指向 `tree-before/src`）；这些样本原样保留但
**只作为同样的旧树在两个位置上的噪声参照，不构成前后对照**，其对应的 A/C 表已作废。
下面 A/B/C 使用修正后的变体绑定与 `movix_file` 核对。

**A. 纯视频 30 s（15×2 s），归档 `src` 树前后（独立进程，3 对交替，n = 每 4 s 窗口）**

| 构建 | 组 | n | GUI CPU ms/位置 | 窗内 GUI CPU | 位置/4 s | 接受帧/4 s | 接受 fps | 帧间隔 p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 本轮终态（含发布前复核，`cpu3`） | 前 | 3 | 27.83–29.44（中位 29.09） | 2.67–2.80 s | 94–96 | 95–99 | 23.81–24.81 | 52.9–66.3 ms |
| 本轮终态（含发布前复核，`cpu3`） | 后 | 3 | **26.52–27.46（中位 26.67）** | 2.63–2.72 s | **99** | **99–100** | **24.76–25.05** | 47.2–54.1 ms |
| 复核前（`cpu2`，仅作方向参照） | 前 | 3 | 29.62–31.42（中位 30.09） | 2.83–2.92 s | 93–96 | 96–97 | 23.92–24.29 | 59.8–66.0 ms |
| 复核前（`cpu2`，仅作方向参照） | 后 | 3 | **25.22–28.75（中位 27.66）** | 2.55–2.88 s | **100–101** | **99–101** | **24.75–25.23** | **47.4–51.7 ms** |

两轮 3 对样本里 GUI CPU 区间都不重叠（终态轮 26.52–27.46 对 27.83–29.44，中位 −8.3 %），
后组每 4 s 多交付 3–5 % 位置，接受帧间隔 p95 中位由 56.8 ms 降到 48.4 ms（区间仍有
重叠，不单独宣称）；发布前复核的额外成本是一次普通 `Workspace.observe()`（单次 p50
0.009 ms），不影响该量级。

**跨进程样本的限制**：同一台机器在不同相位再取 2 对（`cpu4`：前 23.04–23.76、后
20.78–26.36 ms/位置，两组都交付 98–100 个位置）方向不稳定，说明本协议下“逐位置 GUI
CPU”在机器相位变化时不可分辨，只有同相位内的 3 对与同进程配对可比。**因此不把 A 表
当作稳定的绝对收益，收益判据是 D 的结构削减与 B 的同进程配对。**

**B. 同进程配对（把被删除的读取按旧顺序重放，奇偶窗口交替）**

| 样本 | workload | 后（ms/位置） | 重放（ms/位置） | coherent/位置 后 → 重放 | 重放读取成本 |
| --- | --- | --- | --- | --- | --- |
| `pair2-video`（6+6×4 s） | 纯视频 | **26.76–28.54** | 29.61–34.24 | 1.71–1.74 → 2.80–3.16 | 5.1–6.0 ms/位置 |
| `pair2-av`（6+6×4 s） | 带音轨 | **44.74–51.84** | 54.03–64.27 | 1.70–1.86 → 3.11–3.55 | 7.2–8.9 ms/位置 |
| `il4-video`（4+4×4 s，复现） | 纯视频 | **30.12–32.57** | 37.87–39.74 | 1.66–1.75 → 3.02–3.14 | 6.4–6.8 ms/位置 |

配对窗口消除跨进程方差，三组样本都非重叠；`il4` 的绝对水平高于 `pair2`（本次会话
机器状态不同），但同一进程内重放窗口始终更贵，方向可复现。重放只按旧顺序补回被删除的
两次 coherent 读取（acceptance 的第二次读取与 apply 的 `_target_for_tab`），因此它复现
的是被删除的工作量而不是夸大它。

**C. 带音轨 80 s，归档 `src` 树前后（独立进程，3 对交替，音频主时钟驱动；`cpu2`，复核前构建）**

| 组 | n | GUI CPU ms/位置 | 窗内 GUI CPU | 位置/4 s | 接受帧/4 s | 接受 fps | 帧间隔 p95 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 前 | 3 | 58.11–68.88（中位 66.41） | 3.31–3.45 s | 49–57 | 56–63 | 13.8–15.7 | 127–172 ms |
| 后 | 3 | **47.34–53.02（中位 49.56）** | 3.17–3.23 s | **61–67** | **66–72** | **16.5–18.0** | **107–130 ms** |

GUI CPU 区间不重叠（后组最大值 53.02 < 前组最小值 58.11），中位 −25 %；窗内 CPU 也略降
（中位 3.17 s 对 3.38 s），同时把每 4 s 的位置由 49–57 提到 61–67、接受帧由 56–63 提到
66–72。音频主时钟下被删掉的读取不再占用 GUI，节省的时间重新投回 transport
observation，所以“每位置更便宜”与“同一窗口交付更多”同时出现。帧间隔 p95 两组在此
样本量下仍有重叠（130.5 对 127.5 ms），不宣称该单项收益。外部负载按样本记录、未筛选（起始 2.5–34.2 %，其中 `av-before-2`
起始 34.2 %）。

**D. 结构计数（同一协议、带调用计数器的一对样本，纯视频）**：每接受位置
`_coherent_workspace` **3.39 → 1.83**、`ProjectSession.observe` **3.43 → 1.86**、
`_publish_tab` **3.39 → 1.83**、`_target_state` **400 → 216**；每个 accepted proposal 的
coherent 读取 **3.26 → 1.00**（旧树 `snapshot` 68 + `snapshot_for` 68 + `tab_projection`
63 → 新树 64 次 proposal 各一次）、`_accept_timeline_viewport` inclusive
**23.3 → 11.2 ms/步**、`_apply` **12.2 → 6.2 ms/步**，`_target_for_tab` 由
**61 次/4 s**（全部来自 viewport apply）降到 **0 次/4 s**（窗口内剩余 2 次来自
`_dispatch_preview_command` 与 `_prune_deleted_selection`，与本路径无关）。同一对样本里
旧树交付 84 个位置、新树 100 个（GUI CPU 2.984 s / 35.53 ms 位置 对 2.828 s /
28.28 ms 位置），说明被删掉的读取落在播放推进的关键路径上。加了发布前复核后在同一
协议复测（`counted-after2`，101 位置 / 8 次 pan / 70 个 accepted proposal）：每接受位置
`_coherent_workspace` 1.87、每 accepted proposal 仍是 **1.00** 次 coherent 读取、
`_target_state` 221/位置，`Workspace.observe` 6.59/位置（其中接受链的 0.69/位置 正是
每一次 apply 复核的**一次普通 observe**），`_accept_timeline_viewport` 8.84 ms/步、
`_apply` 5.35 ms/步 —— 复核没有把被删除的读取加回来。

结论：目标重复工作（每 accepted proposal 的 coherent 读取与整张命令矩阵）由 3 次降为
1 次，并由发布前的轻量复核取代第二次完整读取——同一个 proposal 仍是 1 次 coherent
读取 + 1 次普通 observe，且 accept 与 publish 之间的编辑、interaction、切换或再发布都会
零发布地丢弃该步。GUI 成本的可重复证据来自同进程配对（三组口径一致，重放窗口恒更贵
5–9 ms/位置）；跨进程 3 对在饱和相位下额外交付 3–6 % 位置并降低 p95，但在更快的机器
相位下不可分辨，故不宣称稳定的绝对收益。样本量每变体 n = 3、每对一次交替顺序，本报告
只给中位与区间，不宣称统计显著性；全部为 offscreen GUI 线程成本。follow 语义与
Project/history/dirty/revision/selection/zoom 在所有自动用例里逐值不变。

### 仍未覆盖 / 下一瓶颈（本轮未实施）

- 采样器把 Qt/C++ 派发与空闲合并（leaf 落在 `probe:pump`），**物理 present、DWM、
  GPU 执行、物理声音均为 NOT-MEASURED**；本机 DPR 1.0 与窗口几何只代表这台机器，
  offscreen 结果不冒充真实窗口体验。
- `publish_viewport` 每次 pan 步仍重建 projection 并通过 QML keyed rows 应用；pan
  确实改变可见时间范围（ruler、filmstrip 规划），因此不属于“发布相同状态”，本轮未改。
- 一次性的 viewport **命令**路径（`_dispatch_timeline_viewport_command` →
  `dispatch`/`_snapshot_for_origin` → effect `consume` → `_apply`）仍会在同一次点击内
  多次读取 coherent 状态（`_publish_qt_interaction` 2 次、`snapshot` 1 次、dispatch
  与 origin 2 次、effect consume 3 次、apply 1 次）；它只在用户按下 zoom/Fit 时运行，
  不是每帧路径，本轮按范围未改。`_project_actions` 每标签 `snapshot_for` 的循环同理。
- 临时证据（可重建、不入库，`tests/.tmp/preview-follow-projection-dedup-20261117/`）：
  `follow_probe.py`（单样本：采样器 + 边界计数 + 归档树 `--tree` 变体）、
  `follow_ab.py`（交替独立进程 A/B，已修正为只对 before 变体插入归档树）、
  `interleave_probe.py`（同进程配对 + 读取重放 + 时钟校准）、`read_cost.py`（单次读取
  成本与时钟校准）、`tree-before/src`（`3285f0a` 的 `src` 归档 + 构建产物）、
  `reports/*.json`（全部原始样本，含上述作废样本）。
  清理条件：整个目录可删除，按同参数重建（`tree-before` 由 `git archive` 重建）。
