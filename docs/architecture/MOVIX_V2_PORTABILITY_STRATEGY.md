# Movix v2 可移植性与跨平台策略

## 1. 文档状态

- 状态：当前架构原则；第二阶段 mobile-first、not mobile-only 平台方向已确认。
- 适用范围：Desktop、Mobile、未来服务端或原生 Core 实现。
- 已确认原则：复用跨平台工程语义，不承诺直接复用当前 Python 或 Qt 代码。
- 已确认方向：产品体验采用 mobile-first、not mobile-only；v0.8 桌面参考预览已完成，当前继续建设平台无关的 Timeline Core 与真实音视频剪辑能力，Qt 不扩张为完整桌面 NLE；当前 Python Core 继续作为未来服务端基础，移动客户端投入仍需单独的价值与技术门槛。
- 未作决定：移动端具体 UI 技术栈、共享原生 Core 语言、最终服务架构和媒体技术栈。

本文定义 Movix v2 如何为第二阶段产品验证保留跨平台边界。它不替代 Timeline Core、Project JSON、Simple Plan JSON 或编辑历史的具体契约；平台方向虽已确认，但移动产品价值和具体技术路线尚未得到原型验证。

当前没有形成需要立即记录 ADR 的不可逆技术决定：Python Core 作为当前领域实现和未来服务端基础已经确认，但具体移动技术、共享原生 Core 和服务协议仍未选择。只有决定引入共享原生 Core、固定跨进程服务协议或改变长期模块边界时，才需要单独 ADR。

## 2. 第二阶段平台结论

Movix 已确认以普通手机创作者为唯一首要用户，并在**产品体验上 mobile-first、not mobile-only**；当前仓库仍是 Python Core 与桌面 Qt 参考实现。

```text
手机素材 + 轻量用户意图
          ↓
   AI 生成结构化计划
          ↓
Compiler -> Core Project -> Editing / History
          ↓
  可预览首稿 + 少量领域修正
```

mobile-first 约束首要工作流、输入方式和成功指标，不要求把 Python 或 Qt 直接装进手机。桌面 Qt 不再定义产品能力上限，而作为平台无关契约和媒体预览的参考消费者。

## 3. 当前模块边界

```text
平台 UI / 服务 API
  └─ 纯领域 Intent（实体 ID、精确 Time）
       └─ movix.app
            ├─ movix.editing（HistoryEntry、cursor、保存基线）
            │    └─ movix.core.TimelineEditor
            └─ movix.ui.viewmodel（当前桌面投影）
                 └─ movix.ui.qt（桌面参考 UI）

Simple Plan JSON -> movix.compiler -> movix.core.Project
```

依赖边界继续保持：

- `movix.core` 不依赖 compiler、editing、app、UI、服务端框架或平台媒体库。
- `movix.compiler` 只依赖 core 和标准库；它生成合法 Project，不承担播放或 UI 修复。
- `movix.editing` 只依赖 core 和标准库；history 回放只能调用公开 `TimelineEditor` API。
- `movix.ui.viewmodel` 可以依赖 core，但不依赖 PySide6；其像素布局不是跨平台工程契约。
- `movix.ui.qt` 是桌面实现，可以依赖 PySide6，但 Qt 对象和输入事件不得越过 intent 边界。
- `movix.app` 负责组装 intent、editing、Core 和视图刷新；未来服务端或移动端适配器不得绕过 Core 写工程。

Core 始终是工程真相。服务端数据库、移动端界面状态、播放器状态、ViewModel 和 QGraphicsItem 都不能成为另一份工程真相。

## 4. 当前必须保留的跨平台契约

“保留”指保持语义平台无关并以契约文档和可观察测试固定，不等于当前所有内容已经有独立的语言无关序列化格式。

| 契约 | 必须固定的内容 | 当前事实与缺口 |
| --- | --- | --- |
| Project JSON | schema 版本、规范输出、实体引用、Track/Item 顺序、metadata、合法加载和失败行为 | `movix.project.v0.1` 已实现；history、UI、缓存和媒体文件不进入格式。URI 仍由平台解释，不能只依赖 Windows 绝对路径 |
| 时间语义 | `Time`、`FrameRate`、`TimeRange` 的有理数表示、半开区间、帧对齐、禁止 float | Core 与两种 JSON 契约已固定；任何远程 API 或原生实现都必须保持精确值，不能退化为浮点秒 |
| 编辑 intent | 操作类型、稳定实体 ID、Timeline 绝对 Time、可选目标 Track 和拒绝结果 | 当前 move/双向 trim/delete/split intent 是 Python 纯数据类型；跨进程 wire format 尚未设计，不能把现有 dataclass 布局当协议 |
| HistoryEntry | 命令前后领域值、稳定 ID、cursor、redo 分支、`saved_cursor` 和 dirty 语义 | 当前是内存中的 Python 参考实现，不写入 Project JSON；可移植的是回放语义，不是 Python 类或对象序列化 |
| 错误码 | `ErrorCode`、`CoreError` 的 code/path/entity/details 语义，以及 editing 的 history conflict / nothing-to-undo / nothing-to-redo | Core 错误码已公开；未来服务协议必须显式映射，调用方不能解析英文 message。editing 错误码尚未形成独立 wire contract |
| 原子性 | 成功时 Project 与 history 完整推进一次；失败时 Project、entries、cursor、`saved_cursor` 全部不变 | 已由 Core/editing 契约测试覆盖的行为必须继续作为其他实现的验收条件 |
| 测试向量 | 给定初始 Project、intent/计划和前置 history，固定期望 Project、错误码和 history 状态 | 当前证据主要是 Python 契约测试；在远程协议或第二种 Core 实现前，必须抽取语言无关 JSON fixtures，不能只翻译测试代码 |
| 媒体时间映射 | Timeline 时间命中哪个 Clip、对应 asset/stream/source time、sample time、可选 source frame、空隙、边界和 conform 行为 | v0.8 Core resolver、语言无关向量和桌面真实媒体消费验证均已完成；桌面 PyAV/QImage 不属于跨平台契约 |

`pixel_x_to_time()` 只解决桌面 UI 像素到 Timeline Time 的输入换算，不是媒体时间映射契约。未来移动端触摸坐标同样应先在平台 UI 内转换为领域 Time，再提交 intent。

测试向量至少应覆盖：规范 Project JSON 往返；每种编辑的成功、拒绝、undo 和 redo；稳定 split ID；错误 code/path；同轨边界和半开区间；不同 edit rate/conform 下的 Timeline 到 source 时间解析；失败后的规范 Project 结构等价且 history 游标不变。建立这些向量不要求先选择 Rust。

## 5. 两条移动路线比较

| 维度 | 平台原生移动 UI + 服务端 Python Core | 平台原生移动 UI + 未来共享原生 Core |
| --- | --- | --- |
| 在线 / 离线 | 默认在线；上传、AI、工程编辑和预览生成依赖服务。可缓存素材选择和已生成预览，但不是完整离线编辑 | 可在设备上执行工程加载和基础编辑；AI、云素材或高成本渲染仍可能在线。完整离线还需要本地媒体与导出管线，只有 Core 不足以实现 |
| 上传成本 | 原素材或代理必须上传；带宽、失败重试、存储和转码形成直接成本 | 基础编辑可不上传；云端 AI 若需要原素材，上传成本仍存在。可通过端侧分析或代理降低，但这属于额外媒体能力 |
| 隐私 | 素材离开设备，需要明确授权、保留期、删除机制、传输/存储保护和地区策略 | 工程编辑可留在设备，隐私边界更好；调用云端 AI 时仍需清楚区分上传了素材、特征还是文本 |
| 延迟 | Core 编辑本身轻量，但每次远程修正受网络往返影响；首稿还受上传、分析和预览生成影响 | 领域编辑响应可本地完成；媒体 seek、解码和渲染延迟取决于各平台媒体管线，不会因共享 Core 自动消失 |
| 媒体管线 | 可先集中使用一套服务端探测、代理、解码和预览管线，行为较易统一 | iOS、Android 和桌面仍需各自的平台解码/播放适配；共享的是时间解析结果，不是 AVFoundation、MediaCodec 或 Qt 播放对象 |
| 维护成本 | 最大化复用现有 Python Core/Compiler/Editing；需要维护服务 API、任务状态、上传和运维 | 需要维护 FFI/绑定、内存与错误边界、多个平台构建发布，并确保 Python 与原生实现契约一致；可能减少重复领域逻辑，但不会统一 UI 和媒体后端 |
| 产品验证速度 | 较快，适合先验证用户是否接受 AI 首稿、少量修正和在线约束 | 较慢，容易在产品需求未证明前投入语言迁移和平台基础设施 |
| 主要失败模式 | 上传放弃、隐私拒绝、弱网不可用、服务成本和远程交互迟滞 | 重写成本、双实现漂移、FFI 复杂性，以及误把媒体性能问题归因于 Core |

## 6. 推荐验证顺序

桌面 v0.8 参考预览已经完成。当前优先继续完善可跨平台复用的工程语义与媒体能力，例如真实素材流绑定、视频与原声音频的关联编辑、确定性预览输入和后续输出边界；这些能力服务于视频编辑引擎本身，不要求先启动用户研究或移动客户端。

当项目准备投入真实移动 UI 与服务适配原型时，再应用第 9 节的价值与技术门槛，并优先评估“平台原生移动 UI + 服务端 Python Core”。Qt UI 和桌面 PyAV adapter 都不迁移，当前也不为未来移动端预建 FFI、RPC 或跨平台 UI 框架。

这里的“平台原生移动 UI”只表示 UI 遵循目标移动平台的交互、生命周期和媒体能力，不选择 Swift/Kotlin、跨平台框架或具体架构。服务端路线也不自动授权建设多端同步、协作、长期云工程库或完整生产运维。

建议边界如下：

```text
Mobile UI
  ├─ 选择素材、描述目标、显示上传/处理状态
  ├─ 播放服务端生成的预览
  └─ 提交纯领域修正 intent
          ↓
Service adapter
  ├─ AI / media pipeline（独立于 Core）
  ├─ Compiler -> Core Project
  ├─ Editing / History（会话级）
  └─ 规范 Project JSON + 预览结果
```

服务 API 是未来需要单独设计的适配边界，不应把 Python dataclass、异常对象或内部集合直接暴露为协议。原型可以短命，但 Project JSON、时间、intent、错误和原子性不能用原型便利为由产生第二套语义。

## 7. 桌面 Qt 的未来角色

桌面 Qt 客户端保留，但角色从“潜在完整桌面编辑器”收敛为：

1. Core Project、editing 和媒体时间解析的参考消费者。
2. 开发者诊断 AI 计划、源时间映射和错误码的可视化工具。
3. 自动测试之外执行真实媒体、窗口和交互 smoke 的桌面载体。
4. 必要时为内部或高级用户提供受限工程检查，不承诺专业 NLE 功能面。

可跨平台复用的是它验证的契约和测试向量；Qt Scene、播放器对象、快捷键、像素布局和桌面媒体后端都需要按平台重建。

## 8. v0.8 推荐定义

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

## 9. 可观测触发条件

### 9.1 何时启动移动端工程原型

可以先做访谈、可点击原型或人工 concierge 试验；它们不等于启动移动产品工程。建议同时满足以下门槛后，再投入真实移动 UI 与服务适配原型：

1. 至少访谈 12 名符合定义的普通手机创作者，其中至少 8 名确认该短视频工作流是重复发生的问题，并愿意试用 AI 主导方案。
2. 用真实素材完成至少 8 次 concierge golden workflow；至少 4 次首稿可直接使用或只需不超过 3 次领域修正，至少 6 次能在 10 分钟主动操作时间内完成确认。
3. 至少 70% 的目标试用者在看到明确的上传内容、保留期和删除说明后仍接受在线原型；拒绝原因必须记录。
4. 试验素材中至少 80% 落在约定的 5–20 段、2–10 分钟包络内；否则先修订 golden workflow，而不是让原型暗中扩容。
5. 服务端能够为该包络稳定产出可校验 Project 和可播放预览，并能记录端到端首稿等待、上传失败、编辑往返和原子拒绝；不要求此时已有完整导出。

这些数字是启动门槛，不是市场结论。若样本显示首要用户、上传接受度或修正负担不成立，应先回到产品定位，而不是以开发移动端来“继续验证”。

### 9.2 何时评估共享原生 Core / Rust

只有出现下列至少一项持续、可归因的产品约束，并确认问题位于 Core 部署或领域逻辑而非 AI、上传、解码或渲染后，才启动技术评估：

- 在合格试用者中，至少 30% 因弱网、上传成本或素材不得离开设备而无法完成 golden workflow，并明确需要离线/端侧编辑。
- 远程领域修正的 p95 用户可见响应超过 500 ms，且在完成网络、批处理和服务端优化后仍导致至少 10% 的修正会话放弃。
- 已确定必须同时维护 iOS 与 Android 的本地领域行为，连续两个里程碑中，重复实现或跨端语义缺陷消耗超过相关能力投入的 25%。
- 经 profiling 证明 Python Core 本身而不是媒体/AI 管线成为已确认 SLO、服务器成本、包体或启动时间目标的主要阻塞，并且局部优化不能解决。
- 已确认的渠道、隐私或合规要求强制 Project 加载和基础编辑在设备内完成，服务端执行不再可行。

触发评估不等于决定 Rust 重写。评估阶段必须先定义目标指标，使用现有契约和语言无关测试向量完成小型 spike，比较 Rust 与其他可嵌入方案的 FFI、包体、性能、调试和团队维护成本。只有决定采用共享原生 Core 时再建立 ADR；若瓶颈实际在媒体解码或 AI 推理，则应处理对应管线，不迁移 Core。

## 10. 当前明确不做

- 将 Python Core 改写为 Rust、C++、Kotlin、Swift 或 Dart。
- 实现 iOS、Android 或 Web 产品。
- 选择跨平台 UI 框架。
- 建立生产级完整播放、导出、编码或媒体资产管线。
- 实现多端同步、多人协作或跨会话 history。
- 让 PySide6 UI 在移动端运行。
- 把 history 写入 Project JSON，或把 UI/播放器临时状态变成工程数据。
- 仅以“以后可能需要”为理由新增 FFI、服务协议、抽象层或第三方依赖。
