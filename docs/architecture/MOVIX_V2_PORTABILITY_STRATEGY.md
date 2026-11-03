# Movix v2 可移植性与跨平台策略

## 1. 文档状态

- 状态：当前可移植性架构原则；第二阶段 **desktop-first、not desktop-only** 平台顺序与长期本地 Rust 引擎方向已经确认。本文中把产品限制为“普通创作者、少量修正、非专业 NLE”的能力包络已经被当前 Product Requirements 与路线 B 替代，只保留为历史阶段说明。
- 当前适用范围：第一代 Qt 桌面产品、未来移动端的简化操作表面、共享本地引擎与平台媒体适配边界；服务器只作为经授权的 AI relay，不承担工程执行、Preview、Export、上传工程或云工程。
- 已确认原则：第一代正式产品使用 Qt UI；当前 Python Core/editing/program 仍是唯一生产 owner，直到按 ADR-0009 原子迁移。长期由共享本地 Rust 引擎唯一拥有 Project codec/validation、editing/history、AI计划校验/编译/应用与Program语义；未来移动端复用该引擎，不承诺直接复用 Qt、PyAV 或当前 Python 进程形态。
- 已确认方向：Qt 是第一代 desktop-first、AI-first 专业 NLE 的正式产品 UI；专业能力可以在 Qt 中持续交付，但 Core Project、Workspace、Project Session、history、task 和领域语义仍不得由 Qt 对象拥有。路线 B 的 Workspace / per-tab composition 长期 owner 已由 `MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md` 与 ADR-0003 接受；per-tab Runtime 稳定存在，物理 QWidget 常驻只是一种可替换的实现策略。
- 未作决定：移动端 UI 技术栈、首版直接操作能力、跨平台长期 binding 方案、crate 切分、未来移动媒体后端、Windows Preview 解码封装/GPU surface 路线和跨平台 UI 方案。共享本地 Rust 引擎与 AI relay 边界不再属于未决项；[ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 已接受 Program 独立贡献执行边界，但不预选 FFmpeg Rust 封装或 GPU provider。

本文定义 desktop-first 产品建设中必须维持的可移植边界。它不替代 Timeline Core、Project JSON、Simple Plan JSON、编辑历史、媒体导入或后续播放器/导出的具体契约。

以下旧结论已被当前顺序替代：mobile-first 产品入口、Qt reference-only、v0.8 后停止扩张 Qt，以及优先评估“移动 UI + 服务端 Python Core”。v0.8 历史计划保持原样，只解释当时阶段；当前不建设服务端、上传或云工程。

此前 desktop-first 平台顺序调整本身没有引入新的语言、跨进程协议或不可逆依赖方向，因而当时未单建 ADR。路线 B 的长期 Workspace / per-tab owner 与 composition 边界由 ADR-0003 记录；共享本地Rust引擎与AI relay边界由[ADR-0009](../adr/0009-local-rust-engine-and-ai-relay-boundary.md)记录。生产媒体栈若替换ADR-0001当前桌面backend，仍须以真实证据单独重开对应决定。

第 6 节仍包含 v0.9–v0.12 当时的轻量产品包络和实施顺序。凡其中“不扩张专业 NLE”或“v0.12 不引入专业 NLE 功能面”的文字与当前 Product Requirements 冲突，均只解释历史阶段，不再约束当前产品能力和路线 B composition；其可移植性约束、依赖方向和 Qt 不能成为工程真相的部分继续有效。

## 2. 第二阶段平台结论

Movix 已确认以专业剪辑师、专业内容创作者及需要精确、可靠、可控专业闭环的用户为正式产品用户，并采用 **desktop-first、not desktop-only**。当前仓库的 Python Core/editing/app 与 Qt UI 将继续演进为第一代本地 AI-first 专业非线性视频编辑产品。

```text
创建 / 打开本地工程
          ↓
导入真实本地媒体 -> 稳定 A/V Stream binding
          ↓
Core Project -> 关联 A/V Timeline -> Editing / History
          ↓
Qt 桌面 Source/Program Monitoring + 专业手动编辑
          ↓
保存 / 重新打开 -> 受控专业 Delivery / MP4 输出
```

AI-first 专业 NLE 定位不改变共同工程真相：AI、Compiler、脚本或用户操作产生的结果都必须落入同一合法 Project；Qt 必须同时提供可恢复的 AI 入口和足够精确、可控的专业手动编辑入口。当前优先本地媒体、本地工程和本地输出，不以移动端、上传接受度或服务端能力作为桌面投入门槛。

未来移动端只改变产品入口、直接操作深度和平台适配，不得创建第二套工程语义。移动端可以少展示Timeline工具，但必须保留同一完整专业Project及未暴露参数。长期通过共享本地Rust引擎执行工程与Program语义；UI、播放器、文件访问、音频和GPU适配仍按平台实现。

AI provider只经relay接收用户授权的数据并返回候选。候选是不可信输入，必须由本地引擎重新校验并通过本地原子事务应用；relay不拥有Project、history、Preview、Export或远程渲染。

## 3. 当前模块边界

```text
movix.ui.qt（第一代桌面产品 UI）
  ├─ 窗口、布局、选择、快捷键、进度和瞬时播放器状态
  └─ 纯领域 Intent（实体 ID、精确 Time）
       └─ movix.app
            ├─ movix.editing（HistoryEntry、cursor、保存基线）
            │    └─ movix.core.TimelineEditor
            └─ movix.ui.viewmodel（纯数据桌面投影）

本地路径 ─→ movix.media（v0.9，optional PyAV）─→ movix.core Asset/Stream
播放器请求 ─→ 桌面媒体适配器（v0.10）─→ 瞬时 A/V 输出
导出请求 ─→ 导出边界（v0.11）─→ 本地 MP4

Simple Plan JSON -> movix.compiler -> movix.core.Project
```

长期迁移完成后的owner方向为：

```text
Qt desktop UI / mobile UI
          |
    typed local binding
          |
Rust local engine (sole migrated production owner)
Project codec + validation + editing/history
AI plan validation/compile/apply + Program/render plan
          |
platform Preview / Export / media adapters

AI provider <-> relay <-> authorized request/candidate
                         (never Project owner)
```

依赖边界继续保持：

- `movix.core` 不依赖 compiler、editing、app、UI、服务端框架或平台媒体库。
- `movix.compiler` 只依赖 core 和标准库；它生成合法 Project，不承担播放或 UI 修复。
- `movix.editing` 只依赖 core 和标准库；history 回放只能调用公开 `TimelineEditor` API。
- `movix.ui.viewmodel` 可以依赖 core，但不依赖 PySide6；其像素布局不是跨平台工程契约。
- `movix.ui.qt` 是第一代正式桌面 UI，可以依赖 PySide6 和明确的桌面媒体适配器，但 Qt 对象、输入事件、播放器状态和 decoder handle 不得越过其平台边界。
- `movix.media` 可以依赖 core 的纯值类型与 optional 媒体库；Core 不反向依赖 media，PyAV/container/frame 不进入 Project。
- `movix.app` 负责组装 intent、editing、Core 和视图刷新；当前 Qt 以及未来任何移动适配器都不得绕过 Core 写工程。
- v0.11导出边界及第一代桌面闭环已于2026-07-16最终验收完成，见`MOVIX_V2_V0_11_PLAN.md`；exporter消费Core/media契约，而codec、muxer、进度和临时文件不能进入Core。ADR-0002的development/reference `libx264`与Windows `h264_mf` software release candidate显式分层已落地，当前candidate仍只有单机非分发证据；macOS/Linux正式provider后续单独决策。2026-07-17战略重划后，正式build、installer、SBOM、许可证和法律审批不再属于v0.12，统一延后到用户明确决定发布时的独立阶段。

Core 始终是工程真相。Qt 窗口、ViewModel、QGraphicsItem、播放器状态、decoder、音频设备、导出进度以及未来移动界面状态都不能成为另一份工程真相。

## 4. 当前必须保留的跨平台契约

“保留”指保持语义平台无关并以契约文档和可观察测试固定，不等于当前所有内容已经有独立的语言无关序列化格式。

| 契约 | 必须固定的内容 | 当前事实与缺口 |
| --- | --- | --- |
| Project JSON | schema版本、规范输出、实体引用、Track/Clip/Element顺序、metadata、合法加载和失败行为 | 当前唯一writer/reader只接受规范`movix.project.v0.5`复合Clip/Element模型；history、UI、缓存和媒体文件不进入格式。URI仍由平台解释，不能只依赖Windows绝对路径 |
| 时间语义 | `Time`、`FrameRate`、`TimeRange` 的有理数表示、半开区间、帧对齐、禁止 float | Core 与两种 JSON 契约已固定；任何远程 API 或原生实现都必须保持精确值，不能退化为浮点秒 |
| 编辑 intent | 操作类型、稳定实体 ID、Timeline 绝对 Time、可选目标 Track 和拒绝结果 | 当前 move/双向 trim/delete/split intent 是 Python 纯数据类型；跨进程 wire format 尚未设计，不能把现有 dataclass 布局当协议 |
| HistoryEntry | 命令前后领域值、稳定 ID、cursor、redo 分支、`saved_cursor` 和 dirty 语义 | 当前是内存中的 Python 参考实现，不写入 Project JSON；可移植的是回放语义，不是 Python 类或对象序列化 |
| 错误码 | `ErrorCode`、`CoreError` 的 code/path/entity/details 语义，以及 editing 的 history conflict / nothing-to-undo / nothing-to-redo | Core 错误码已公开；未来服务协议必须显式映射，调用方不能解析英文 message。editing 错误码尚未形成独立 wire contract |
| 原子性 | 成功时 Project 与 history 完整推进一次；失败时 Project、entries、cursor、`saved_cursor` 全部不变 | 已由 Core/editing 契约测试覆盖的行为必须继续作为其他实现的验收条件 |
| 测试向量 | 给定初始 Project、intent/计划和前置 history，固定期望 Project、错误码和 history 状态 | 当前证据主要是 Python 契约测试；在远程协议或第二种 Core 实现前，必须抽取语言无关 JSON fixtures，不能只翻译测试代码 |
| 媒体时间映射 | Timeline 时间命中哪个 Clip、对应 asset/stream/source time、sample time、可选 source frame、空隙、边界和 conform 行为 | v0.8 Core resolver、语言无关向量和桌面真实媒体消费验证均已完成；桌面 PyAV/QImage 不属于跨平台契约 |
| 物理流绑定 | Core Stream ID 与容器物理stream index分离；binding是纯数据且可为空；真实导入必须bound，物理消费者对unbound明确失败 | 当前binding已进入唯一Core/Project JSON v0.5模型；PyAV或平台decoder的Stream对象不属于契约 |
| Clip/Element组成 | 单一Clip聚合有序Video/Audio/Subtitle Element、Track兼容性、Detach与主Media轨身份；不存在`AVClipLink`或第二内容模型 | 当前v0.5与ADR-0008已固定；未来桌面和移动UI只能提交稳定Clip/Element ID intent，不能重建旧双Clip/link语义 |
| 音频逻辑时间 | AudioClip `source_range` 是连续精确逻辑时间，不以 `sample_rate` 拒绝边界；物理量化不得回写 Project | v0.9 固定领域边界；v0.10 才定义确定性 sample 选择、裁剪或重采样与 A/V 时钟 |
| 最小输出边界 | 导出读取同一Project、binding、display transform、A/V timing和明确output settings；成功/失败与临时文件语义确定 | v0.11.1–v0.11.3已实现并最终验收平台无关ExportPlan、两个显式preset、CFR/48 kHz grid、source revision、typed provider/spec/capability、PyAV reference backend、验证/原子发布及Qt闭环。source revision无完整内容哈希；MP4/codec/muxer对象不进入Core；Windows candidate不决定未来移动、macOS或Linux backend |

`pixel_x_to_time()` 只解决桌面 UI 像素到 Timeline Time 的输入换算，不是媒体时间映射契约。Qt 可以正式使用它构建产品交互，但未来移动端触摸坐标仍应在平台 UI 内转换为同一领域 Time 后提交 intent。

测试向量至少应覆盖：规范 Project JSON 往返；每种编辑的成功、拒绝、undo 和 redo；稳定 split ID；错误 code/path；同轨边界和半开区间；不同 edit rate/conform 下的 Timeline 到 source 时间解析；失败后的规范 Project 结构等价且 history 游标不变。建立这些向量不要求先选择 Rust。

## 5. 桌面实现与未来移动复用边界

| 能力 | 第一代桌面实现可以拥有 | 必须保持平台无关、供未来移动复用 |
| --- | --- | --- |
| UI | Qt Widgets/Graphics View、快捷键、窗口布局、桌面文件选择器、进度与错误呈现 | intent 中的实体 ID、精确 Time、操作类型和结构化结果 |
| 工程 | 本地文件对话框、最近工程列表、窗口 title、自动恢复 UI | Project JSON schema、合法加载/保存、实体引用和工程原子性 |
| Timeline 编辑 | 鼠标、键盘、选择反馈、桌面trim手柄、逐轨磁性和完整桌面Timeline投影 | Clip/Element不变量、editing事务、HistoryEntry、undo/redo、dirty/revision和保存基线 |
| 媒体 | PyAV/FFmpeg、Qt 图像/音频输出、线程、缓存和桌面 URI 解析 | Stream binding、presentation offset、精确 source time、显示变换、错误码和测试向量 |
| 播放 | Qt transport 控件、设备选择、桌面播放器时钟和瞬时 buffer | Timeline-to-media 请求、A/V sync 输入与确定性逻辑到物理 sample 规则 |
| 导出 | 桌面 codec/muxer、路径选择、临时文件、进度和取消 UI | 从 Project 解析硬切序列、物理流选择、A/V timing、output request 和原子成功/失败语义 |

“未来移动复用”不等于复制Qt或PyAV。移动UI、播放器、文件访问、后台生命周期和平台媒体后端按目标平台实现；Project/edit/history/AI plan apply/Program则在迁移完成后由同一Rust本地引擎拥有。当前不预建未选择的UI抽象、binding API或平台媒体接口；任何新增边界都必须有真实生产consumer。

## 6. 推荐产品实施顺序

| 阶段 | 当前目标 | 可移植边界 |
| --- | --- | --- |
| v0.9（Historical） | 当时的真实素材导入、稳定binding、`AVClipLink`与关联编辑/history、Qt最小桌面接入 | 当时建立Core/Project JSON v0.2；其`AVClipLink`与格式已经被ADR-0008和v0.5原子取代，不指导当前实现 |
| v0.10 | 桌面带声音的 A/V 同步预览 | 先定义平台无关 audio resolution/sample mapping 与 A/V sync 输入，再由 Qt/PyAV 桌面适配 |
| v0.11 | 最小硬切 MP4 导出与首个产品闭环 | exporter 消费 Project/binding/timing；codec/muxer 保持后端私有，失败不改写 Project |
| v0.12 | 桌面产品 UI、工程生命周期与错误恢复 | Windows 是当前桌面产品与正式人工验收主门；Linux 兼容集中到未来统一平台/发布门，不承担当前 Windows 阶段或正式分发声明 |

### 6.1 当前平台顺序：Windows 主门、Linux 未来统一兼容门

Application Entry、Welcome 与 Desktop UI 当前按 Windows 优先推进。Windows 自动测试、正式 `movix` GUI script 和真实 Windows 产品窗口构成当前阶段的主验收路径；Windows Application Entry D 已关闭，不再把 Linux 真实窗口作为额外前置。

Linux offscreen、WSLg、X11/Wayland、发行版和后续分发兼容合并为一个未来统一平台兼容门。该门在任何 Linux 支持、Linux 分发或跨平台完成声明前必须独立执行并形成证据；当前不宣称 Linux 支持，也不把 Debian/WSL2 证据提升为正式发行版矩阵。

第一个 Linux 目标环境闭环已于 2026-11-02 执行：Debian GNU/Linux 13 (trixie) x86_64 / WSL2 / WSLg，单一发行版版本、单一架构、单一桌面会话。该轮完成 native 构建（provider 按 tag + SHA-256 固定）、Python 安装、`cargo test` 223 passed、目标环境完整 pytest（非 UI 3988 passed / UI 2201 passed）与真实 PyAV 媒体/Export backend 验证；结论与边界见 [Linux 目标环境闭环验收](../tests/manual_smoke/2026-11-02-linux-target-environment.md)。该轮**没有**执行正式 `movix` 物理桌面闭环、物理声音、DPI/RHI backend、严格 present 与性能采样，这些仍为 `DEFERRED`；WSLg 结论只说明 WSLg，不扩展到原生发行版。

该顺序直接遵循 `PPC-REQ-007` 的正式 OS 范围与兼容证据边界，以及 `OPEN-011` 的 Windows 真实产品窗口主验收定位。Core、editing、program、media 与 `movix.app` 的纯边界继续平台无关；Windows/Qt 专属行为只能留在 `movix.ui.qt` adapter 和产品壳，不得进入领域语义或业务 owner。

每一阶段都服务第一代桌面产品，但不得为了快速完成 UI 复制领域规则。v0.9 不提前播放音频或导出；v0.10 不扩张专业混音；v0.11 不扩张特效/通用编码工作站；v0.12 不引入专业 NLE 功能面，也不提前建设正式发布工程。

当前继续优先完成桌面传统Timeline与Preview闭环；移动产品UI、账号、云工程和多端同步尚未启动。共享本地Rust引擎是长期迁移方向，不把尚未交付的移动UI作为当前桌面修复的前置，也不建设服务端Python Core或远程工程执行。

## 7. 桌面 Qt 的正式产品角色

桌面 Qt 是第一代正式产品 UI，可以持续承担：

1. 创建/打开本地工程、导入本地媒体和呈现明确错误。
2. 展示 Core Project，并按已审核 Product Requirements 递进提供专业 Timeline 编辑、undo/redo 和保存入口。
3. 在 v0.10 提供 A/V transport 与同步预览，在 v0.11 提供最小 MP4 导出入口，在 v0.12 完成产品 UI、工程生命周期与错误恢复。
4. 承担自动测试之外的真实窗口、媒体、音频设备、保存重开和导出 smoke。
5. 在不污染工程语义的前提下提供 AI 结果解释、诊断和专业工作流所需的信息。

Qt 可以拥有正式产品所需的布局、对话框、选择态、拖动反馈、播放器控件、进度和平台错误呈现，但不能：

- 让 QGraphicsItem、ViewModel 或窗口模型成为 Project 数据源。
- 在 Scene 内寻找 A/V partner、推断 binding、计算 source/sample time 或顺序修改多 Track。
- 把 decoder、播放器时钟、音频设备、帧缓存、导出任务或 UI 恢复状态写入 Project JSON/history。
- 因桌面输入便利而改变半开区间、精确 Time、错误码、undo/redo 或失败原子性。
- 让 Qt 先于对应 Product、Architecture 与 Contract 私自定义专业领域语义；专业能力可以递进交付，但不能由视图层倒推能力边界。

未来移动端可复用的是 Qt 所消费的契约和测试向量，不是 Qt Scene、播放器对象、快捷键、像素布局或桌面媒体后端。

## 8. v0.8 推荐定义

本节保留 v0.8 的历史定义，用于解释当时已经完成的范围和跨平台成果。其“桌面参考预览”表述不追溯改写，但其中 Qt reference-only 与阶段完成后停止扩张的路线结论已由第 1、2、6、7 节的 desktop-first 正式产品路线替代。

v0.8 已正式定义为：

> **平台无关的媒体时间解析与桌面参考预览**

它不是“给 Qt 加一个播放器按钮”，而是先建立所有预览消费者共同需要的 Timeline-to-media 边界，再用桌面 Qt 证明该边界能够驱动参考预览。

### 8.1 目标

- 定义播放头的 Timeline 绝对 `Time`，解析该时间命中的 Clip、AssetStream 与 source time；明确空隙、Clip 半开边界和 Track 选择规则。
- 固定 `source_range` / `timeline_range`、edit rate 与 conform 对逻辑 source time、实际 sample time 和可选整数 source frame 的确定映射；未知 frame rate 的 `conform=none` 仍可按 sample time 解析。
- 将“领域时间解析”与“平台解码、时钟、缓冲、音视频同步和画面呈现”分开。
- 形成语言无关媒体时间测试向量，使桌面、服务端和未来移动实现得到相同期望结果。
- 以桌面 Qt 建立参考预览和诊断闭环，验证真实媒体 URI 解析、seek、Clip 边界和错误反馈。

### 8.2 非目标

- 生产级完整播放器、无缝多轨合成、特效、转场、调色或专业音频混音。
- 完整导出、编码队列、代理管理或跨平台统一媒体后端。
- iOS/Android UI、触摸交互或移动端媒体实现。
- Rust/Core 重写、跨平台 UI 框架选择、多端同步或协作。
- 把 Qt 播放器状态写入 Project JSON、HistoryEntry 或 Core。

### 8.3 移动端复用边界

移动端可复用：Project JSON、精确时间、Clip 命中、source/sample time、可选 source frame、conform 规则、错误语义、播放/seek intent 以及同一组测试向量。

移动端不可复用：Qt 事件循环、桌面播放时钟、QGraphicsItem、解码器实例、纹理/音频输出对象和桌面缓存策略。iOS/Android 媒体管线只消费平台无关解析结果，并自行实现平台播放生命周期。

具体领域 API、边界与验收记录见 `MOVIX_V2_V0_8_PLAN.md`。v0.8.1 Core resolver、v0.8.2 App/fake preview 与 v0.8.3 Qt 私有 PyAV 真实媒体预览均已完成。PyAV 是可撤销的桌面 optional runtime，不是未来移动媒体技术栈决定。

## 9. 已接受的移动与本地引擎方向

移动端仍晚于当前桌面传统Timeline与Preview工作，但产品和长期owner不再未决：

1. 移动端是简化操作表面，不是简化Project；未显示的专业内容必须无损保留。
2. 服务器只作AI relay；除新候选生成外，本地工程、手动编辑、候选校验/应用、Preview、Save和需要交付的Export不依赖服务端执行。
3. 当前`movix.project.v0.5`复合Clip/Element、精确时间、统一history、Program语义和必要语言无关向量是Rust迁移基线。
4. Rust是迁移完成后的共享本地生产owner；Python在对应owner原子切换前仍是唯一生产实现，禁止双writer、双Program或fallback。
5. 移动首版具体控件、触摸Timeline深度、本地Export范围、文件访问、后台生命周期、包体、热压力和发布矩阵仍须在移动实施前形成可执行Product与平台验证。
6. 当前Rust实现、binding、打包、性能与发布证据只建立Windows x64门；跨平台接口约束不等于Linux、macOS、Android或iOS已经编译、验证、支持或可发布。没有真实平台consumer前不创建对应binding或媒体adapter。

### 9.1 Rust迁移启动条件

每个owner迁移前必须具备：当前行为Contract与语言无关向量、真实生产consumer、目标binding与构建/发布路径、受影响consumer完整清单、原子切换和旧实现删除条件。没有consumer的crate、候选DTO、FFI或仅供测试使用的production入口不得进入`src/`或发布包。

媒体解码、A/V输出和导出性能仍须归因到对应平台管线。Rust不是性能证明；桌面PyAV backend的替换必须满足ADR-0001的重开条件，并先解决FFmpeg/provider、ABI、分发、许可证和可复现性能证据。领域owner迁移和媒体backend替换可以共享长期方向，但不得被伪装成同一个无需验证的动作。

当前 Preview 迁移方向由 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 拥有：Program 唯一解释可选画面与独立有序 0..N 音频贡献，按有界时间范围产生不可变执行窗口；本地 Rust 执行能力按真实 Workspace consumer 分 owner 迁移，不建立绑定 A/V Clip 播放器 Timeline。窗口、队列、active source、缓存与效果邻域有界，但贡献不被隐式配对或删减。第一批可只迁移视频执行，现有 Program、共享音频 mixer、Qt 设备与 transport 各在原子替换前保持唯一 owner；[ADR-0010](../adr/0010-rust-program-preview-video-decode-backend.md) 的固定 PyO3/RGB24 视频 session 接口已被取代。跨平台接口不等于其它平台已验证；Windows provider、GPU/Qt surface 与真实播放表现仍须单独证明。

## 10. 当前明确不做

- 在没有语言无关向量、真实consumer和原子删除条件时直接改写或双跑Python owner。
- 立即实现iOS、Android或Web产品，或提前选择跨平台UI框架。
- 建设服务端Project执行、云工程、远程Preview/Export/渲染或服务端history。
- 把AI relay候选当作已执行结果，或允许其绕过本地schema/scope/baseline/stale/media revision/capability校验。
- 在没有性能与provider证据时仅凭“Rust更快”替换ADR-0001桌面媒体backend。
- 实现多端同步、多人协作或跨会话history。
- 要求PySide6 UI在移动端运行，或预先排除任一尚未评估的移动UI技术。
- 把history写入Project JSON，或把UI/播放器临时状态变成工程数据。
- 仅以“以后可能需要”为理由新增无人消费的FFI、crate、服务协议、抽象层或第三方依赖。
