# Preview 响应性专项优化计划

## 定位与边界

状态：待实施的专项工作计划；不是 Product SLA、已接受的架构变更、性能通过证明或专利交底。用户反馈正式窗口中拖动 Timeline 播放头时 Preview 跟不上，连续播放也有可感知卡顿。两条路径分别归因、优化和复验；不因能够播放或应用层无 drop 就宣称流畅，也不因尚未完成人工测试而阻止有自动证据支撑的局部改进。Preview 阶段和发布门仍按 [项目上下文](../PROJECT_CONTEXT.md)判定。

当前可观察语义由 [Preview Product](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)、[Performance Product](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md)（尤其 `PPC-REQ-145`–`151`）、[AV Preview Contract](AV_PREVIEW_COORDINATION_V0_1.md)和 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)拥有。此计划不另建 transport、Program、媒体身份或性能政策 owner；不改变 Project、Export、音画同步及精确 Time 语义。

## 已知事实与待验证假设

- Timeline 拖动更新经 `src/movix/ui/qt/_timeline_quick_adapter.py` 发出 scrub intent，`src/movix/ui/qt/_workspace_preview.py` 随后执行 `AVPreviewCoordinator.seek()`；新 generation 会取消旧工作并清除待处理视频和预取状态。高频 intent 可能使解码反复失效，但当前没有该用户工程的 intent/submit/cancel/accept 比率，不能将它定为唯一根因。
- Rust 视频执行器已有持久 session、有界 speculative work 和过期结果过滤；“每帧重新打开解码器”不是当前实现。最终画面仍经 RGB24 payload、Python/`QImage`、`QPixmap` 和 raster 缩放；各段当前耗时未独立量化，不能预先决定切 GPU 或硬解。
- [Preview workspace 基线](../../tools/perf/preview_workspace_baseline/README.md)保存历史 fixture、指标和 post-fix 观察；后者已消除部分应用层错误 drop/稳定帧清空，却不证明当前正式窗口的物理呈现节奏。已有 Preview 区域像素变化采样是可见更新代理，不是 Preview surface present 或完整掉帧证据。旧样本不可当作本轮前后对照。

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
