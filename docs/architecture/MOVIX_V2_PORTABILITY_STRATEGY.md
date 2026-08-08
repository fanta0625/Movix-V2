# Movix v2 可移植性与跨平台策略

## 1. 文档状态

- 状态：当前可移植性架构原则；第二阶段 **desktop-first、not desktop-only** 平台顺序已确认。本文中把产品限制为“普通创作者、少量修正、非专业 NLE”的能力包络已经被当前 Product Requirements 与路线 B 替代，只保留为历史阶段说明。
- 当前适用范围：第一代 Qt 桌面产品，以及未来移动端对领域契约的复用边界；服务端、上传和云工程不属于当前路线。
- 已确认原则：第一代正式产品使用 Qt UI，但 Core、Project JSON、editing、媒体时间、A/V link 与编辑原子性继续保持平台无关；未来移动端复用语义和测试，不承诺直接复用 Qt、PyAV 或当前 Python 进程形态。
- 已确认方向：Qt 是第一代 desktop-first、AI-first 专业 NLE 的正式产品 UI；专业能力可以在 Qt 中持续交付，但 Core Project、Workspace、Project Session、history、task 和领域语义仍不得由 Qt 对象拥有。路线 B 的 Workspace / per-tab composition 长期 owner 已由 `MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md` 与 ADR-0003 接受；per-tab Runtime 稳定存在，物理 QWidget 常驻只是一种可替换的实现策略。
- 未作决定：移动端 UI 技术栈、是否需要共享原生 Core、未来移动媒体后端、服务架构和跨平台 UI 方案。

本文定义 desktop-first 产品建设中必须维持的可移植边界。它不替代 Timeline Core、Project JSON、Simple Plan JSON、编辑历史、媒体导入或后续播放器/导出的具体契约。

以下旧结论已被当前顺序替代：mobile-first 产品入口、Qt reference-only、v0.8 后停止扩张 Qt，以及优先评估“移动 UI + 服务端 Python Core”。v0.8 历史计划保持原样，只解释当时阶段；当前不建设服务端、上传或云工程。

此前 desktop-first 平台顺序调整本身没有引入新的语言、跨进程协议或不可逆依赖方向，因而当时未单建 ADR。路线 B 现在引入新的长期 Workspace / per-tab owner 与 composition 边界，已由接受的 ADR-0003 单独记录；未来决定共享原生 Core、固定服务协议或改变生产媒体栈时仍须另建 ADR。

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

未来移动端只改变产品入口和平台适配，不得创建第二套工程语义。是否复用 Python、采用共享原生 Core、通过服务调用或重新实现 UI/播放器均留待未来；当前不选择技术栈。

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
| Project JSON | schema 版本、规范输出、实体引用、Track/Item 顺序、metadata、合法加载和失败行为 | writer只输出规范`movix.project.v0.2`，reader接受v0.1/v0.2；history、UI、缓存和媒体文件不进入格式。URI仍由平台解释，不能只依赖Windows绝对路径 |
| 时间语义 | `Time`、`FrameRate`、`TimeRange` 的有理数表示、半开区间、帧对齐、禁止 float | Core 与两种 JSON 契约已固定；任何远程 API 或原生实现都必须保持精确值，不能退化为浮点秒 |
| 编辑 intent | 操作类型、稳定实体 ID、Timeline 绝对 Time、可选目标 Track 和拒绝结果 | 当前 move/双向 trim/delete/split intent 是 Python 纯数据类型；跨进程 wire format 尚未设计，不能把现有 dataclass 布局当协议 |
| HistoryEntry | 命令前后领域值、稳定 ID、cursor、redo 分支、`saved_cursor` 和 dirty 语义 | 当前是内存中的 Python 参考实现，不写入 Project JSON；可移植的是回放语义，不是 Python 类或对象序列化 |
| 错误码 | `ErrorCode`、`CoreError` 的 code/path/entity/details 语义，以及 editing 的 history conflict / nothing-to-undo / nothing-to-redo | Core 错误码已公开；未来服务协议必须显式映射，调用方不能解析英文 message。editing 错误码尚未形成独立 wire contract |
| 原子性 | 成功时 Project 与 history 完整推进一次；失败时 Project、entries、cursor、`saved_cursor` 全部不变 | 已由 Core/editing 契约测试覆盖的行为必须继续作为其他实现的验收条件 |
| 测试向量 | 给定初始 Project、intent/计划和前置 history，固定期望 Project、错误码和 history 状态 | 当前证据主要是 Python 契约测试；在远程协议或第二种 Core 实现前，必须抽取语言无关 JSON fixtures，不能只翻译测试代码 |
| 媒体时间映射 | Timeline 时间命中哪个 Clip、对应 asset/stream/source time、sample time、可选 source frame、空隙、边界和 conform 行为 | v0.8 Core resolver、语言无关向量和桌面真实媒体消费验证均已完成；桌面 PyAV/QImage 不属于跨平台契约 |
| 物理流绑定 | Core Stream ID 与容器物理 stream index 分离；binding 是纯数据且可为空；真实导入必须 bound，物理消费者对 unbound 明确失败 | v0.9 设计已固定，实施后进入 Core v0.2 / Project JSON v0.2；PyAV `Stream` 对象不属于契约 |
| A/V 关系 | `AVClipLink` 的成员角色、same Asset、共同 Timeline/Asset presentation range 与关联原子编辑；link 合法性不依赖 binding | v0.9 设计已固定；未来桌面和移动 UI 都只能提交 link/Clip ID intent，不能各自推断 partner |
| 音频逻辑时间 | AudioClip `source_range` 是连续精确逻辑时间，不以 `sample_rate` 拒绝边界；物理量化不得回写 Project | v0.9 固定领域边界；v0.10 才定义确定性 sample 选择、裁剪或重采样与 A/V 时钟 |
| 最小输出边界 | 导出读取同一Project、binding、display transform、A/V timing和明确output settings；成功/失败与临时文件语义确定 | v0.11.1–v0.11.3已实现并最终验收平台无关ExportPlan、两个显式preset、CFR/48 kHz grid、source revision、typed provider/spec/capability、PyAV reference backend、验证/原子发布及Qt闭环。source revision无完整内容哈希；MP4/codec/muxer对象不进入Core；Windows candidate不决定未来移动、macOS或Linux backend |

`pixel_x_to_time()` 只解决桌面 UI 像素到 Timeline Time 的输入换算，不是媒体时间映射契约。Qt 可以正式使用它构建产品交互，但未来移动端触摸坐标仍应在平台 UI 内转换为同一领域 Time 后提交 intent。

测试向量至少应覆盖：规范 Project JSON 往返；每种编辑的成功、拒绝、undo 和 redo；稳定 split ID；错误 code/path；同轨边界和半开区间；不同 edit rate/conform 下的 Timeline 到 source 时间解析；失败后的规范 Project 结构等价且 history 游标不变。建立这些向量不要求先选择 Rust。

## 5. 桌面实现与未来移动复用边界

| 能力 | 第一代桌面实现可以拥有 | 必须保持平台无关、供未来移动复用 |
| --- | --- | --- |
| UI | Qt Widgets/Graphics View、快捷键、窗口布局、桌面文件选择器、进度与错误呈现 | intent 中的实体 ID、精确 Time、操作类型和结构化结果 |
| 工程 | 本地文件对话框、最近工程列表、窗口 title、自动恢复 UI | Project JSON schema、合法加载/保存、实体引用和工程原子性 |
| Timeline 编辑 | 鼠标、键盘、选择反馈和桌面 trim 手柄 | Core/editing API、A/V link、不变量、HistoryEntry、undo/redo 和保存基线 |
| 媒体 | PyAV/FFmpeg、Qt 图像/音频输出、线程、缓存和桌面 URI 解析 | Stream binding、presentation offset、精确 source time、显示变换、错误码和测试向量 |
| 播放 | Qt transport 控件、设备选择、桌面播放器时钟和瞬时 buffer | Timeline-to-media 请求、A/V sync 输入与确定性逻辑到物理 sample 规则 |
| 导出 | 桌面 codec/muxer、路径选择、临时文件、进度和取消 UI | 从 Project 解析硬切序列、物理流选择、A/V timing、output request 和原子成功/失败语义 |

“未来移动复用”不等于复制 Qt 或 PyAV。移动 UI、播放器、文件访问、后台生命周期和导出后端必须按目标平台实现；是否通过服务、嵌入 Python、共享原生 Core 或重写领域层均未决定。当前不为这些候选预建服务 API、FFI 或跨平台 UI 抽象。

## 6. 推荐产品实施顺序

| 阶段 | 当前目标 | 可移植边界 |
| --- | --- | --- |
| v0.9 | 真实素材导入、稳定 binding、`AVClipLink` 与关联编辑/history、Qt 最小桌面接入 | 建立 Core v0.2 / Project JSON v0.2；Qt 不实现 link、source-time 或原子规则 |
| v0.10 | 桌面带声音的 A/V 同步预览 | 先定义平台无关 audio resolution/sample mapping 与 A/V sync 输入，再由 Qt/PyAV 桌面适配 |
| v0.11 | 最小硬切 MP4 导出与首个产品闭环 | exporter 消费 Project/binding/timing；codec/muxer 保持后端私有，失败不改写 Project |
| v0.12 | 桌面产品 UI、工程生命周期与错误恢复 | Windows 是当前桌面产品与正式人工验收主门；Linux 兼容集中到未来统一平台/发布门，不承担当前 Windows 阶段或正式分发声明 |

### 6.1 当前平台顺序：Windows 主门、Linux 未来统一兼容门

Application Entry、Welcome 与 Desktop UI 当前按 Windows 优先推进。Windows 自动测试、正式 `movix` GUI script 和真实 Windows 产品窗口构成当前阶段的主验收路径；Windows Application Entry D 已关闭，不再把 Linux 真实窗口作为额外前置。

Linux offscreen、WSLg、X11/Wayland、发行版和后续分发兼容合并为一个未来统一平台兼容门。该门在任何 Linux 支持、Linux 分发或跨平台完成声明前必须独立执行并形成证据；当前不宣称 Linux 支持，也不把 Debian/WSL2 证据提升为正式发行版矩阵。

该顺序直接遵循 `PPC-REQ-007` 的正式 OS 范围与兼容证据边界，以及 `OPEN-011` 的 Windows 真实产品窗口主验收定位。Core、editing、program、media 与 `movix.app` 的纯边界继续平台无关；Windows/Qt 专属行为只能留在 `movix.ui.qt` adapter 和产品壳，不得进入领域语义或业务 owner。

每一阶段都服务第一代桌面产品，但不得为了快速完成 UI 复制领域规则。v0.9 不提前播放音频或导出；v0.10 不扩张专业混音；v0.11 不扩张特效/通用编码工作站；v0.12 不引入专业 NLE 功能面，也不提前建设正式发布工程。

完成桌面产品闭环前不启动移动端、服务端、上传、账号或云工程。未来若决定移动产品，再基于第 9 节重新评估部署方式；当前没有推荐服务端 Python Core 或共享原生 Core 的优先级。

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

## 9. 未来移动端的重新评估条件

移动端已延后，不再作为当前工程投入门槛。至少在以下事实具备后，才开启新的战略设计：

1. v0.9–v0.12 已形成可从开发环境启动、可创建/打开工程、可导入、可关联编辑、可 A/V 预览、可保存重开、可恢复并可导出 MP4 的桌面产品闭环；正式安装与分发另行决策。
2. Core v0.2、Project JSON v0.2、媒体时间、A/V link、音频逻辑时间、编辑原子性和必要语言无关测试向量已经稳定，能够作为第二平台验收基线。
3. 已明确目标专业用户为何需要移动入口，以及移动首版是否要求本地编辑、离线媒体、云 AI 或跨设备工程；不能只因为“视频常在手机拍摄”就启动实现。
4. 已定义移动端最小工作流和非目标，并评估文件访问、后台生命周期、音视频播放、导出、包体、性能和隐私约束。
5. 战略总对话明确授权移动端范围；在此之前不选择 Swift/Kotlin、Flutter、React Native、服务端方案或共享原生 Core。

### 9.1 何时评估共享原生 Core

只有移动端路线已经获批，并出现可测量的 Python 部署、双实现漂移、包体、启动时间或领域性能约束时，才评估共享原生 Core。评估必须先复用现有契约和语言无关向量完成小型 spike，比较嵌入 Python、服务调用、原生重写或其他方案；触发评估不等于选择 Rust。

媒体解码、A/V 输出和导出性能问题应先归因到对应平台媒体管线，不能因为 Qt/PyAV 不可复用就误判 Core 必须重写。只有决定共享实现或固定跨进程协议时才建立 ADR。

## 10. 当前明确不做

- 将 Python Core 改写为 Rust、C++、Kotlin、Swift 或 Dart。
- 实现 iOS、Android 或 Web 产品。
- 选择跨平台 UI 框架。
- 建设服务端、上传、账号、云工程、远程渲染或多端同步。
- 建立专业级播放器、混音台、特效合成、通用编码队列或媒体资产管理系统；v0.10/v0.11 只规划桌面最小 A/V 预览和硬切 MP4 导出。
- 实现多端同步、多人协作或跨会话 history。
- 让 PySide6 UI 在移动端运行。
- 把 history 写入 Project JSON，或把 UI/播放器临时状态变成工程数据。
- 仅以“以后可能需要”为理由新增 FFI、服务协议、抽象层或第三方依赖。
