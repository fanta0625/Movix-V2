# ADR-0010：Program Preview 视频解码后端迁移到本地 Rust/FFmpeg

- 状态：**Superseded / historical proposal**，由 [ADR-0011](0011-independent-contribution-program-preview-engine.md) 取代；本文未实施，不是当前依赖或生产切换授权
- 日期：2026-09-23
- 决策类型：桌面 Preview 媒体后端、native 依赖与构建/分发边界
- Product 锚点：[Preview / Monitoring Requirements](../product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) `PM-REQ-059`/`061`/`065`/`069`/`078`/`079`/`083`、[Performance / Proxy / Cache Requirements](../product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) `PPC-REQ-145`–`PPC-REQ-151`
- Architecture owner：[Portability Strategy](../architecture/MOVIX_V2_PORTABILITY_STRATEGY.md) §9.1
- 相关决定：[ADR-0001](0001-desktop-playback-backend-and-master-clock.md)（本文只部分 supersede 其视频 decode/demux 选择，音频 backend 与 master clock 不变）、[ADR-0002](0002-desktop-export-codec-provider-and-distribution.md)、[ADR-0006](0006-pre-release-breaking-cutover-compatibility-policy.md)、[ADR-0009](0009-local-rust-engine-and-ai-relay-boundary.md)
- Contract owner：[AV Preview Coordination](../app/AV_PREVIEW_COORDINATION_V0_1.md) §26

> 以下选择保留为被取代方案的评审记录。`ffmpeg-next`、PyO3、RGB24 逐帧边界与“仅替换视频 session”均不再是当前实施前置或已锁定技术路线；严格 binding、精确 PTS、取消与资源回收仍按当前 Program/Preview 契约验证。

## Context

[ADR-0009](0009-local-rust-engine-and-ai-relay-boundary.md) 已确定长期本地 Rust 引擎与 AI relay 边界，并明确：**不选择** FFmpeg 分发、硬件 decoder、GPU API 或 binding generator；桌面 PyAV backend「在独立替换 cutover 前继续服从 ADR-0001」，且媒体 backend 替换必须单独满足 ADR-0001 的重开条件并先解决 FFmpeg/provider、ABI、分发与许可证。

用户已确认方向：长期采用本地共享 Rust 核心；当前只要求 Windows 实施与验证；优先开始 Rust 首批生产迁移，不再先投入一轮 Python lookahead 架构重写；允许原子推翻被替代实现，不要求开发期兼容；Rust 不自动等于更流畅，性能结论必须来自同条件验证。

当前事实（2026-09-23，从工作树与运行环境核实）：

- Program Preview 视频物理路径的唯一生产 owner 是 `movix.media.preview_video` 的 PyAV 持久 session（`open_preview_video_session`/`PreviewVideoSession`），由 `movix.ui.qt.real_media.PyAVVideoDecoderAdapter` 的唯一 worker 线程持有。严格 binding、精确取帧、有界顺序窗口、同源 lookahead、request-serial latest-wins、generation 失效与有界 close 已在当前 Python 实现与测试中固定。
- ADR-0001 §1 把 PyAV decode/demux 固定为第一代 Qt 桌面 playback backend；其 §2–§6（音频 master clock、输出格式协商、EOS/underrun、阶段调优、依赖范围）只涉及音频路径。
- 运行环境：Windows 11 x64、Python 3.13.14（MSVC 64-bit）、PyAV 17.1.0 / FFmpeg 8.1.1；Rust toolchain 尚未安装。
- 本 ADR 不声称 ADR-0001 的任一 replacement trigger 已触发。视频 decode/demux 部分被 supersede 的原因是 ADR-0009 §2/§5 的分阶段 owner 迁移需要本地 native 媒体 owner，且用户已授权启动该迁移；音频路径继续完全服从 ADR-0001。

## Decision

### 1. 首批唯一迁移 owner 与范围

首批 Rust 生产 owner 只有一个：**Program Preview 的物理视频 source decode session**。

Rust 负责：物理容器打开、严格 stream binding、精确取帧、有界顺序窗口与同源 lookahead 的物理完成、协作取消、资源回收与分项计数。

Python 继续唯一拥有：canonical Program 贡献/source mapping/segment 语义、demand 规划（含 lookahead 目标解析）、request-serial latest-wins 接受权、generation/epoch、drop/rebuffer/EOS、音频 transport 与 master clock。

Qt 继续拥有：worker 线程 affinity、`QImage`/显示变换/呈现缓存、窗口与 surface 生命周期。

首批**不迁移**：`movix.core`/Project/Project JSON、editing/history、完整 `movix.program`、音频 decode/device、Export、AI runtime、compositor、hard cut/Transition 预热、多 active source 并行、GPU/硬解、proxy/预渲染。

### 2. 唯一生产边界

Rust 实现为一个 PyO3 扩展模块（建议 `movix._native`），只暴露跨平台 typed 值：

```text
source identity = (media path, container_stream_index, kind, format_stream_id)
request         = (exact rational source_time, generation, cancel token)
result          = (exact rational presentation_time, width, height, line_size,
                   owned RGB24 payload, session counters)
error           = (closed code, message, details)
```

边界不得暴露：PyAV 对象、`QImage`/Qt 对象、`AVFrame`/decoder handle、native texture ownership 或借用的跨语言内存、Python dataclass 布局。`movix.media` 仍是该边界在 Python 侧的公开 owner 与错误码 owner；Qt adapter 只消费纯值并与既有 `VideoDecoderPort`/`AVPreviewFrame` 接线。

### 3. FFmpeg binding、构建与版本

- Rust FFmpeg 封装 crate 选择 **`ffmpeg-next` 9.0.0**（WTFPL，2026-08-05 发布；支持 FFmpeg 3.4–8.1，含 `AVIOInterruptCB` 中断回调与 `software::scaling` 转换）。理由：所需 API（按 `index`/`id`/`codec_type` 严格选择、`time_base`/`start_time`、backward seek、顺序 decode、RGB24 转换、`pts`）均有安全封装，且能通过中断回调协作取消阻塞 I/O。
- Python binding 选择 **PyO3 0.29.x + maturin 1.15.x**（MIT/Apache-2.0），构建 `abi3-py311` 扩展。理由：成熟、可维护、Windows MSVC 明确；`allow_threads` 可在 decode 期间释放 GIL。
- FFmpeg 运行时选择 **8.1.x LGPL shared** 构建，按 manifest 锁定具体版本/来源/哈希，与当前 PyAV 的 FFmpeg 8.1.1 保持同一 minor，降低 Rust 视频与 PyAV 音频之间的解码行为漂移。
- binding 与 provider 是 Rust crate 内部选择；跨语言边界保持稳定。若未来替换为 `rsmpeg` 或另一个封装，不得改变本 ADR §2 的 Python 边界，也不得改变 Program/Preview 语义。
- 构建工具链（Windows MSVC）需 Rust `x86_64-pc-windows-msvc`、MSVC C++ 工具链、LLVM/libclang（`ffmpeg-sys-next` bindgen）与 `maturin`。这些是开发/构建依赖，不进入 `movix.core` 运行时依赖。

### 4. ABI、provider 与许可证

- 视频 decode 只需要 FFmpeg 原生 H.264/H.265 等 decoder，**不启用 `--enable-gpl`/`--enable-nonfree`**；不得把 libx264 等 GPL external library 链接进本 batch 的视频解码构建。
- 本 ADR 不改变 ADR-0002 的 Export provider 结论；其 libx264 development/reference 限制与 release candidate 分层继续有效。
- 迁移期同一进程会同时存在 PyAV 自带的 FFmpeg（音频/其它 owner）与 Rust 链接的 FFmpeg（Program Preview 视频）。两者必须各自加载、互不假设符号共享。
- 本 ADR 不是法律意见；正式分发的 GPL/LGPL、专利与 notice 义务仍由发布主体合规审查。

### 4.1 Windows 开发态加载与 ABI（实施必过门，不得延期到发布阶段）

正式 Workspace 首批运行就在 Windows 原生加载 Rust 扩展，因此以下条件必须在实施批内解决并形成可重复证据；只有安装器、wheel 打包、SBOM 与正式发布审查可以延后：

- **provider 来源与版本**：锁定一个可重复获取的 FFmpeg 8.1.x LGPL **shared** 构建（记录来源仓库/release、精确版本号与 SHA-256），写入 native crate 内 provider manifest；不得依赖“本机恰好装了什么”。
- **加载目录**：明确并验证扩展模块找到 FFmpeg DLL 的机制（extension 同目录、`os.add_dll_directory` 或受控 `PATH`），保证开发态与测试进程可重复加载；不得依赖未版本化的全局安装。
- **ABI**：Rust target（`x86_64-pc-windows-msvc`）、Python 3.13/abi3-py311、FFmpeg provider 与链接库三者 ABI 一致；记录 rustc/cargo 版本与构建命令。
- **与 PyAV 共存**：验证同一进程内 PyAV 自带 FFmpeg 与 Rust 链接 FFmpeg 同时加载后，音频路径（PyAV）与视频路径（Rust）均正常，无符号冲突、无加载失败、无 close/卸载崩溃。
- **缺失/不兼容行为**：provider 缺失、版本不匹配、DLL 缺失或架构不符时，`import movix._native` 或 Preview 启动必须以稳定 typed error 显式失败并给出原因，不得静默 fallback 到 PyAV 或禁用 Preview。

### 5. 线程、GIL、取消与失败

- Rust session 是**线程亲和**的：只能由持有它的唯一 worker 线程串行调用，不跨线程共享。
- `decode_at` 在 Rust 内通过 `Python::allow_threads` 释放 GIL 执行阻塞 decode；跨语言只传纯值。scaling context 若不满足 `Send`，由 crate 内部以受控封装保证只在同一 worker 内使用并可被 `allow_threads` 闭包携带。
- 协作取消使用可由 Python worker 翻转的原子 cancel token：Rust 在 scan 循环顶部、每次 raw decode 返回后与选择/转换前检查，并以 `AVIOInterruptCB` 中断阻塞 open/seek/read。取消是 `PreviewVideoDecodeCancelled`（非媒体失败），session 保持可用；已消费的 raw frame 保留为有界 lookahead，使 decoder 前进不丢失。
- Rust panic 必须在 binding 边界捕获并映射为 `media_decode_failed`，不得 abort 进程；`close()` 幂等，关闭后 `decode_at` 以 `media_session_closed` 拒绝。
- 取消 token 只是 decode 中断机制；**不得**成为交付接受权。交付接受权仍由 Python worker 的 request serial 独占。

### 6. 帧 buffer 所有权与复制

- Rust 持有解码与 RGB24 转换产生的 owned buffer；结果以 owned immutable payload 跨语言交付，Python/Qt 不持有借用的 Rust 内存。
- 首批保留现有可证明安全的复制路径（Rust buffer → Python owned payload → `QImage(...).copy()` 的 detached 图像）；**不声称零拷贝**。任何后续 zero-copy 优化必须先证明 `QImage` 借用 buffer 的完整生命周期，否则不得引入跨语言悬空 buffer。
- session 内最多保留 cursor 加一个 raw lookahead；worker 最多保留一个有界已完成 lookahead 帧；app accepted-frame buffer 保持既有显式上限。

### 7. 与 ADR-0001 的关系

本文**只 supersede** ADR-0001 中把第一代桌面 playback backend 的视频 decode/demux 固定为 PyAV 的部分，范围限于 Program Preview 视频物理 source session。ADR-0001 的音频 backend、`processedUSecs` master observation、输出格式协商、EOS/underrun、阶段调优默认与依赖范围结论继续有效，并继续约束 `movix.media`/`movix.ui.qt` 的音频路径。ADR-0001 的 replacement triggers 只在其音频范围内继续适用。

## Consequences

正面：

- Program Preview 的视频物理 owner 从 Python/PyAV 原子切换到本地 native session，向 ADR-0009 的共享引擎目标前进一个可独立验证的能力；
- decode 期间释放 GIL，阻塞 I/O 具备标准中断取消路径，取消/关闭语义可逐值验证；
- 跨语言边界只传纯值，Qt/PyAV/native object 不进入领域 Contract；
- 同一份语言无关 PTS/binding 向量可同时验证旧 Python 实现与 Rust 实现。

代价与风险：

- 引入 native 构建链、ABI、DLL 发现与 Windows 打包责任；开发态 provider 锁定、DLL 加载、ABI/共存与缺失行为已定为实施必过门（§4.1），仅正式打包/分发与许可证审查待独立阶段；
- 迁移期进程内存在两份 FFmpeg，需要验证无符号/加载冲突；
- `ffmpeg-next` 上游处于 maintenance mode，可能需要自行维护；binding 已封装在 crate 内，替换成本有界；
- Rust 不保证更流畅；同条件性能结论必须实测，且不得把语言选择当作性能验收。

## Alternatives considered

1. **继续 PyAV 作为长期生产 owner。** 拒绝：与 ADR-0009 的本地 Rust 引擎长期 owner 目标冲突；但 PyAV 在其未迁移 owner（音频、probe、Export、Source Monitor 等）中继续是合法实现。
2. **`rsmpeg`（MIT，活跃维护，FFmpeg 6/7/8）。** 作为主要替代：它暴露更完整的 FFmpeg API 与更直接的硬解扩展点，但需要 `rusty_ffmpeg` 环境变量与绑定生成链，且版本与 FFmpeg 精确绑定。首批以安全封装与显式中断取消为先，选择 `ffmpeg-next`；替换回 `rsmpeg` 只影响 crate 内部。
3. **`ac-ffmpeg` / `ez-ffmpeg`。** 未选：前者维护节奏较慢、目标更偏 RustDesk 场景；后者偏高层易用，精确 PTS/time_base 与严格 binding 控制不如直接封装明确。
4. **裸 `ffmpeg-sys-next` FFI 或 C ABI cdylib + ctypes。** 拒绝：手写内存/生命周期与 ABI 风险高，取消与错误映射需自行重造。
5. **Rust 独立进程 + IPC。** 拒绝：引入第二进程、序列化与生命周期 owner，违反单一 in-process session 与最小切换目标。
6. **保留 Rust 与 Python 双 decoder 并选择成功者。** 拒绝：ADR-0006/ADR-0009 禁止双跑、fallback 与第二产品路径。

## Replacement conditions

只有满足以下任一条件并经 Product/工程证据确认后，才重新评估本决定：

- `ffmpeg-next` 无法在声明的 Windows 工具链上提供所需的严格 binding/精确取帧/中断取消，或长期无可用安全修复；
- FFmpeg provider 的 ABI、许可证或分发条件使 LGPL shared 路径不可行；
- 硬解/GPU 需求要求 binding 暴露当前封装无法安全提供的 native surface，且不能通过在 crate 内替换 binding 解决；
- 出现另一共享 native runtime 以更低总成本满足同一 single-owner、本地执行、binding、打包要求。

替换任何一项都必须保持 ADR-0009 的单一 owner、原子 cutover、无 fallback 与语言无关向量要求，并显式 supersede 本 ADR 的对应部分。

## Non-goals

- 不迁移 `movix.core`、Project codec、editing/history、完整 `movix.program`、音频、Export、AI runtime、compositor 或 proxy；
- 不实现硬解/GPU、Transition/Effects、多 active source 并行或 cut 预热；
- 不预先建立未被真实生产 consumer 消费的公共 API、FFI 或平台 adapter；
- 不授权修改生产代码、测试、依赖配置或 Git 状态；本文只建立设计与边界，实施由后续独立任务授权。
