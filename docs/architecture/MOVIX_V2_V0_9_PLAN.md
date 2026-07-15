# Movix v2 v0.9 真实素材导入与关联 A/V 编辑基础计划

## 文档状态

- 状态：设计已由战略总对话确认；v0.9.1、v0.9.2、v0.9.3、v0.9.4 均已完成，v0.9 已最终验收完成。全量自动测试基线为 486 passed、0 skipped，PySide6/PyAV 均实际执行；用户已确认第 14.3 节 bound/unbound 真实 Qt 窗口人工 smoke 全部通过。当前下一步是进入 v0.10“带声音 A/V 同步预览”的独立设计，尚未授权实现。
- 前置成果：v0.1 至 v0.8 和 v0.9.1 已完成；Core v0.2 已有 Stream binding/presentation offset、显式视频帧率模式/显示变换、连续音频逻辑时间、与 binding 解耦的 `AVClipLink` 及查询/创建 API；Project JSON writer 已提升为 v0.2 并支持 v0.1 单向迁移。editing 已有单 Clip 操作的会话内 undo/redo、redo 分支和保存基线；Qt 已有私有 PyAV 静音参考预览。
- 本阶段定位：为第一代 Qt 桌面产品建立真实本地媒体导入基础，把物理流确定性转换为带绑定的 Core Asset/AssetStream，并建立与 binding 解耦的同源视频/原声音频领域关系、跨 Track 原子编辑、可撤销历史和最小桌面产品接入。
- 真实来源：本文固定 v0.9 的设计与实施顺序。v0.9.1 当前公开行为以 `TIMELINE_CORE_V0_2.md`、`TIMELINE_CORE_PYTHON_API_V0_2.md`、`PROJECT_JSON_V0_2.md` 和契约测试为准；v0.9.2 媒体公开行为以 `MEDIA_PROBE_IMPORT_V0_1.md`、normalized-probe 向量、真实 fixtures 和 `tests/media` 契约测试为准；后续子阶段在完成前仍以已实现契约为边界，不能只依赖本文草案。
- 当前文档冲突处理：`docs/PROJECT_CONTEXT.md`、`docs/DOCUMENTATION_INDEX.md` 与本任务输入均把 v0.8 视为已完成；`MOVIX_V2_V0_8_PLAN.md` 开头仍有一处“最终鼠标复测等待中”的旧状态文字。按仓库真实来源层级，以当前 Context 和本任务明确意图为准，本阶段不追改已完成的 v0.8 历史计划。
- 与 v0.8 历史行为的演进：v0.8 在 Project 尚无 binding 时允许“容器内恰好一条视频流”的参考预览；v0.9 的 binding-aware 物理消费者不再把唯一流当作稳定绑定。v0.9 实施后，任何 unbound Stream 的真实媒体请求都明确返回 `media_binding_missing`，但该 Stream 及其 `AVClipLink` 在 Core 领域中仍可合法存在。此变化只写入新契约，不追改 v0.8 历史计划。
- 与产品路线的演进：v0.8 的 Qt reference-only、“完成后停止扩张 Qt”和 mobile-first 结论是历史阶段边界，已由当前 **desktop-first、not desktop-only** 路线替代。Qt 从 v0.9 起是第一代正式产品 UI，但领域真相、媒体时间、A/V link、编辑原子性和物理媒体后端仍不得进入 Qt Scene/ViewModel 私有状态。v0.8 历史计划保持原样。
- 实施进度：v0.9.1 已完成 Core/Project JSON；v0.9.2 已完成 `movix.media`、optional PyAV、真实 probe/import、严格 binding 与可再生 fixtures；v0.9.3 已完成 linked A/V Core 原子编辑、显式三 ID 与 strict merge；v0.9.4 已完成多成员 editing history、app 关联 intent/双侧 clamp、安全 bootstrap、link ViewModel/Qt intent、binding-aware `RealMediaAdapter`、display transform 和 bound/unbound desktop samples。自动验收、正式 Qt 路径启动和第 14.3 节真实窗口人工交互均已通过，v0.9 最终验收完成；Simple Plan v0.1、v0.8 历史计划和 Core runtime dependency 均未改变。

## 1. 目标、非目标与阶段闭环

### 1.1 目标

1. 使用成熟媒体库探测真实本地容器，把可用物理视频流和音频流确定性转换为合法 Core `Asset`、`VideoStream` 与 `AudioStream`；v0.9 新导入的每条真实 Stream 都必须带合法 `ContainerStreamBinding`。
2. 明确区分 Project `AssetStream.id` 与物理容器 stream index；保存和重新打开后，预览与未来导出必须通过显式绑定选择同一物理流，不能解析 ID、按类型序号猜测或回退到第一条流。
3. 用 Core 可校验的 Timeline 关系实体表达同一素材的视频 Clip 与原声音频 Clip，不依赖 metadata，也不把物理 binding 是否存在作为 `AVClipLink` 的领域合法性条件。
4. 定义关联 A/V 的 move、`trim_start`、`trim_end`、split、delete 如何跨 video/audio Track 先完整验证，再一次提交。
5. 让每次关联编辑只产生一个平台无关 `HistoryEntry`；undo/redo、参与实体局部冲突检测、cursor、redo 分支、`saved_cursor` 与 dirty 语义保持确定。
6. 把 `presentation_offset` 固定为可存在于 bound 或 unbound Stream 的纯领域时间；完整 cadence scan 只在调用方显式 opt-in 时执行，默认无法证明 CFR 就保守写 `unknown`。
7. 把 AudioClip `source_range` 固定为连续、精确的逻辑媒体区间；`sample_rate` 不构成逻辑编辑网格，关联编辑、history 与 Project JSON 都不得提前量化到物理 sample。
8. 保持 Core 是唯一工程真相；媒体库、文件路径、PyAV container/stream/frame、Qt 类型、decoder 与播放状态都留在非 Core 边界。

### 1.2 非目标

- 不在本次设计任务实现代码、测试、fixture 或依赖变更。
- v0.9 实施也不包含音频播放、A/V 播放器、波形、混音、响度、代理、导出、编码或生产渲染队列。
- 带声音的桌面 A/V 同步预览属于 v0.10；最小硬切 MP4 导出属于 v0.11；完整主路径 UX、错误恢复和发布打包属于 v0.12。v0.9 不提前吞并这些阶段。
- 不承诺 sample-exact 音频播放或导出结果；未来 resolver/renderer 必须另行定义确定性的物理 sample 选择、裁剪或重采样规则。
- 不实现转场、特效、关键帧、变速、调色、嵌套 Timeline、ripple/roll/slip/slide 或完整桌面 NLE。
- 不启动移动端、服务端、上传、账号、云工程、用户研究、招募、concierge、AI Planner、FFI/RPC 或共享原生 Core。
- 不把 PyAV、FFmpeg/decoder 对象、Qt、文件句柄、container、packet、frame 或平台媒体对象放入 `movix.core`、Project JSON 或 history。
- 不实现通用 Clip group、任意多成员链接、多机位、同步锁、detach/unlink UI 或音乐与画面的泛化关联；v0.9 只表达一条视频流与同一 Asset 中一条原声音频流的一对一关联。
- 不把媒体导入本身扩张为 Project 级可撤销资产管理。v0.9 的桌面 bootstrap 流程先创建/打开并导入/构建 Project，再创建 Timeline editing session；在已有历史的活跃 Session 中导入或删除 Asset 留给后续 Project 级 history 设计。
- 不修改 `movix.plan.v0.1`，不从相同 Asset、相同时间或 metadata 静默推断关联。
- 不修改已经完成的 v0.8 历史计划，也不因本阶段选择 PyAV 而决定未来移动端或生产服务媒体栈。

### 1.3 v0.9 实施完成后的最小可验证闭环

```text
真实本地媒体
      ↓
movix.media + optional PyAV 探测
      ↓
纯数据 MediaProbe（物理 index/type/PTS/时长/节奏/旋转）
      ↓
合法 Core Asset + 每条新导入真实 Stream 的显式 ContainerStreamBinding
      ↓
Project JSON v0.2 保存 / v0.1 迁移加载
      ↓
video Clip + original-audio Clip + AVClipLink
      ↓
关联 move / trim / split / delete
      ↓
一个原子 Core 提交 + 一个 HistoryEntry
      ↓
undo / redo / save / reopen 保持相同关系和物理流选择
```

该闭环描述真实媒体导入路径，不把 binding 提升为 link 前置条件：手工、虚拟、Simple Plan 或 v0.1 迁移产生的 unbound Stream 仍可组成合法 `AVClipLink`；只有请求真实媒体预览、导出或其他物理流消费时才因缺少 binding 失败。

Qt 作为正式桌面产品 UI，在 v0.9 只接入与本阶段直接相关的最小路径：本地媒体 bootstrap、合法 binding 驱动的真实视频流选择、缺失 binding 的 `media_binding_missing`、关联状态展示和成组编辑 intent。Qt 不播放音频，也不计算关联关系、source range、PTS offset 或多 Track 原子性。

### 1.4 与第一代桌面产品路线的关系

v0.9 是第一代正式桌面产品闭环的第一段，不独自宣称产品完成：

| 阶段 | 产品增量 | 本计划约束 |
| --- | --- | --- |
| v0.9 | 真实素材导入、稳定物理流绑定、关联 A/V Timeline 编辑与会话内 history | 本文完整设计；Qt 只做相关最小桌面接入 |
| v0.10 | 带声音的桌面 A/V 同步预览 | 消费本文的 binding、presentation time、连续音频逻辑时间和 link；另行设计 sample mapping、时钟与设备边界 |
| v0.11 | 最小硬切 MP4 导出与首个端到端产品闭环 | 消费同一 Project/Stream/link/timing；另行设计 exporter、codec/muxer、临时文件与失败原子性 |
| v0.12 | 桌面产品 UX、错误恢复和发布打包 | 完成普通创作者主路径；不得把 Qt 状态变成工程真相或扩张为专业 NLE |

desktop-first 只改变平台实施顺序和 Qt 的产品角色，不改变三项 v0.9 战略契约：`AVClipLink` 与 binding 解耦、cadence 完整扫描显式 opt-in、AudioClip `source_range` 保持连续精确逻辑时间。

## 2. 设计前盘点与必须复用的现有能力

### 2.1 搜索结论

设计前已搜索 `src`、`tests`、`docs` 与 `pyproject.toml` 中的 stream/index/binding/link/relation/probe/import/PTS/VFR/rotation/metadata/history/snapshot 等相近概念。结论如下：

| 领域 | 已有能力 | v0.9 缺口与复用结论 |
| --- | --- | --- |
| AssetStream | `VideoStream` / `AudioStream`、所属 Asset 内稳定 ID、duration、frame/sample rate、metadata | 没有物理容器绑定、共同 Asset presentation offset、VFR 分类或显示旋转；必须扩展明确类型，不能藏入 metadata |
| Clip 与 Track | `MediaClip` 单流引用、video/audio Track 类型校验、同轨不重叠 | Core API 契约明确“不提供音视频 link group”；需要新的显式关系实体，不能复用名称或 metadata 假装关联 |
| 单 Clip 编辑 | `TimelineEditor.move/trim_start/trim_end/split/delete_clip`，单操作先构造候选 Track 后提交 | 可以复用时间推导、Track 构造、错误码和规范排序；不能顺序调用两次单 Clip API模拟关联原子操作 |
| split 确定性 | 左侧保留 ID；`right_clip_id` 可显式指定；`merge_split()` 是严格原子逆操作 | 关联 split 必须沿用同一模式，但要同时固定右侧 video/audio/link 三个 ID，并增加专用的关联 merge 逆操作 |
| editing | 不可变 `ClipSnapshot`、递归冻结 metadata、参与实体局部冲突、cursor、redo、`saved_cursor` | 当前命令只覆盖一个 Clip，split 只覆盖同 Track 两个结果；需要“关系 + 两个放置快照”的多成员命令，但不保存整个 Project/Track |
| Project JSON | `movix.project.v0.1` 规范输出、宽松缺省 metadata、Core API 重建、往返测试 | v0.1 明确要求新增 Core 语义字段提升 schema；不能把 binding/link 作为 v0.1 可选字段塞入 |
| Simple Plan | 显式 Asset/Stream/Track/Item，Compiler 不探测、不猜测 | v0.1 保持原样；未来如表达关联必须提升 Plan schema 并显式引用两个 Item |
| 媒体预览 | Qt 私有 PyAV、精确 PTS seek、单调 generation、媒体错误、真实 CFR fixture | 当前只允许恰好一条物理 video stream，多视频流明确报 ambiguous；v0.9 用 binding 消除该限制，保留异步和 Qt 隔离边界 |
| 测试基础 | `make_scenario()`、`expect_core_error()`、`item_state()`、media-time vectors、可生成多视频流 fixture | 可扩展为 A/V 场景、binding/link snapshot 和新向量；没有现成音频/VFR/offset/rotation fixture |

### 2.2 现有语义中必须显式演进的一点

当前 Core v0.1 要求已知 `AudioStream.sample_rate` 时，音频 `source_range` 两端必须落在整数 sample 上。对于 30000/1001 fps Timeline 与 48 kHz 音频，合法视频帧切点并不总与物理音频 sample 边界重合；如果保留该限制，关联原声的 split/trim 会被物理量化规则提前阻断。

Core v0.2 必须显式演进为以下契约：

- AudioClip `source_range` 是由 `TimeRange` 表达的连续、精确、左闭右开的**逻辑媒体区间**，不是物理 sample index 区间。
- `AudioStream.sample_rate` 描述媒体采样率，但不定义 Core 逻辑编辑时间的合法网格；Core 不再用它拒绝 source start/end。
- 合法逻辑边界可以位于两个物理 samples 之间。`AVClipLink`、move、trim、split、history 冲突比较和 Project JSON round-trip 始终比较并保存原始精确 `Time`，不提前向前、向后或就近舍入。
- 未来 audio resolver/renderer 必须在非 Core 媒体边界定义确定性的 sample 选择、半开区间裁剪或重采样规则；具体物理量化结果不得回写 Project，也不得改变 link 的共同 Asset presentation range。
- v0.9 不承诺 sample-exact 音频播放或导出结果，因为本阶段既不实现音频 resolver/renderer，也不选择物理量化策略。

这样关联 A/V 可以共享同一个精确 Asset presentation range，不因提前量化产生累计 sync drift。既有 v0.1 合法工程仍然合法，但 v0.2 接受更多逻辑边界；这是公开行为扩展，必须进入新的 Core v0.2 契约与测试，不能静默重定义 v0.1 文档。30000/1001 与 48 kHz 场景的测试只断言逻辑 `TimeRange` 精确保留，不断言或持久化所谓“分数物理 sample”。

## 3. 模块边界、依赖方向与媒体库选择

### 3.1 推荐模块图

```text
Local Path / file URI
        ↓
movix.media.probe          optional PyAV；媒体 I/O 与物理流探测
        ↓
MediaProbe                 纯数据、精确 Time、无 PyAV 对象
        ↓
movix.media.importing ───────────────→ movix.core Project / Asset / Stream
        ↑                                      ↑
        │                                      │
movix.app ─────────→ movix.editing ────────────┘
   │
   └────────→ movix.ui.viewmodel ─→ movix.ui.qt desktop product UI
                                      │
                                      └─ optional PyAV 真实帧适配器

Simple Plan JSON ─→ movix.compiler ─→ movix.core
```

依赖规则：

- 新建顶级 `movix.media`，它可以依赖 `movix.core` 的纯值类型和 optional PyAV；Core 永远不反向依赖 media。
- 建议使用明确文件名 `probe.py`、`importing.py` 和私有 `_pyav.py`，不创建 `utils.py`、`helpers.py` 或通用“media framework”。
- `movix.media.probe` 负责打开/探测本地媒体并输出不可变纯数据；它不修改 Project。
- `movix.media.importing` 负责把已完成的 probe 映射为 Core 值并通过 `Project.add_asset()` 一次提交；它不拥有 Timeline 编辑规则。
- `movix.editing` 继续只依赖 Core 和标准库，不导入 PyAV、media、app 或 Qt。
- `movix.app` 可以组合 media import 与 editing，但 v0.9 不在活跃 Timeline history 中混入 Asset 导入命令。
- `movix.ui.qt` 是第一代正式桌面产品 UI，可以使用 optional PyAV，并消费 Core 已保存的 binding/display transform；它可以提供 v0.9 所需的最小本地导入/关联编辑入口，但不探测后写回 Project，也不实现关联、source-time 或原子规则。
- `movix.compiler` 不依赖 media；Simple Plan v0.1 仍可创建无物理 binding、无 A/V link 的合法 Core 工程。

v0.8 时只有一个桌面解码消费者，因此没有建立顶级 `movix.media`。v0.9 同时出现探测、导入、绑定校验、Qt 产品流选择以及 v0.10/v0.11 播放/导出消费者，职责已经稳定且不能被困在 Qt 中，满足新增模块边界的条件。

### 3.2 成熟库比较与推荐

| 候选 | 能力与现状 | 代价 | 结论 |
| --- | --- | --- | --- |
| PyAV / FFmpeg | 项目已用；可访问全局 stream `index`、format-specific `id`、`type`、`time_base`、`start_time`、duration、frame/sample 信息和 PTS，并可读取帧 side data | optional native wheel；VFR 证明与旋转归一化仍需明确算法；发布时仍需审计 wheel 中 FFmpeg 许可 | 推荐复用。最少新增依赖面，能让 probe 与现有桌面解码使用同一底层时间模型 |
| `ffprobe` 子进程 | FFmpeg 官方工具，JSON 输出完整，适合诊断 | 需要额外可执行文件、进程管理与版本/部署约束；项目当前没有 CLI runtime 边界 | 不选作 v0.9 Python API；保留为人工诊断工具 |
| MediaInfo / pymediainfo | 成熟的容器 metadata 探测 | 新增另一套 native runtime；与现有 PyAV 解码和未来 stream 选择仍要做字段映射 | 暂不选 |
| Qt Multimedia | 已有 Qt 依赖，适合连续播放 | 平台 backend 行为不同，不能服务无 Qt 的导入/契约测试，且会把探测边界绑到 UI | 不选作 v0.9 probe；v0.10 播放器仍须重新评估 |

设计依据：PyAV 官方文档明确区分 container 内 `Stream.index` 与 format-specific `Stream.id`，并说明 stream 时间字段使用 `time_base`；同时提醒容器未必声明静态或准确帧率。FFmpeg `AVStream` 也把 index、id、time base、start time、duration、平均帧率和 disposition 分开定义：

- <https://pyav.org/docs/stable/api/stream.html>
- <https://pyav.org/docs/stable/api/time.html>
- <https://ffmpeg.org/doxygen/trunk/structAVStream.html>
- <https://ffmpeg.org/ffprobe.html>

### 3.3 dependency 分类

v0.9.2 实施时建议增加：

```toml
[project.optional-dependencies]
media = [
    "av>=16.0,<18.0",
]
desktop-preview = [
    "PySide6>=6.8,<7.0",
    "av>=16.0,<18.0",
]
```

- PyAV 属于 optional runtime，不属于 Core runtime，也不只是 dev dependency。
- `desktop-preview` 暂时重复声明 PyAV，使既有安装命令继续独立可用；实现时应以 packaging 测试证明两个 extra 均可安装，不为了消除两行重复引入自引用或新的打包技巧。
- `desktop-preview` 是当前既有 extra 名称，不表示 Qt 继续 reference-only。v0.12 发布打包时必须重新决定正式产品如何捆绑/声明 PySide6、PyAV 与 FFmpeg；v0.9 不提前修改名称或发布策略。
- `movix.core`、`movix.compiler`、`movix.editing` 的 runtime dependencies 继续为空。
- PyAV 仍是可替换的 Python/桌面探测实现，不等于未来移动端媒体栈决策；本阶段不创建媒体栈 ADR。若以后把某一 backend 固定为跨平台生产边界、改变依赖方向或确定服务协议，再建立 ADR。

## 4. 领域模型候选比较与推荐

### 4.1 物理 stream 绑定

| 候选 | 优点 | 问题 | 结论 |
| --- | --- | --- | --- |
| 把 Core `stream_id` 当容器 index | 无新字段 | ID 是调用方稳定实体 ID，可以是任意字符串；多流、迁移、重命名与其他容器都会错误，且现有 v0.8 已明确禁止 | 禁止 |
| 在 Stream metadata 保存 index/id | JSON 改动小 | metadata 不参与 Core 校验，调用方可以遗漏或写错；违反“必要语义不能只在 metadata” | 禁止 |
| Asset 上维护 `(core_stream_id -> physical_index)` map | 集中管理 | Stream 身份与绑定分离，删除/复制/序列化容易漂移；还要重复校验 key 与 Stream 列表 | 不推荐 |
| AssetStream 上的显式、独立值对象 | 归属自然；每个 Stream 自描述；可类型校验、持久化、扩展其他 binding 类型 | 需要 Core v0.2 与 Project JSON v0.2 | **推荐** |

推荐新增平台无关 Core 值对象：

```python
@dataclass(frozen=True, slots=True)
class ContainerStreamBinding:
    container_stream_index: int       # AVStream 在整个 container 中的全局 index
    kind: StreamKind                  # 必须与所属 VideoStream/AudioStream 一致
    format_stream_id: int | None      # 容器格式提供时用于二次校验，不作为唯一 selector
```

约束：

- `container_stream_index` 必须是非负整数，bool 非法。
- `kind` 必须是 `StreamKind`，不能传等价裸字符串。
- `format_stream_id` 可以为空；非空时必须是 int，bool 非法。
- Core Stream ID 与 `container_stream_index` 是两个独立命名空间。导入器可以由物理 index 生成确定性默认 ID，但任何消费者都不得解析 ID 反推 binding。
- v0.2 先只定义 `ContainerStreamBinding`；未来远程媒体或行业格式若需要其他 binding，必须扩展封闭联合与 schema，不能在 `type` 下塞任意 dict。

### 4.2 A/V 关联

| 候选 | 优点 | 问题 | 结论 |
| --- | --- | --- | --- |
| `MediaClip.link_id` 字段 | 查询快 | 两个 Clip 重复保存同一关系，容易一边存在一边缺失；split/delete 要同步改多个字段 | 不选 |
| metadata 中的 `movix.link` | 不改模型 | 无 Core 校验，无法保证类型、同素材、时间和原子编辑 | 禁止 |
| 泛化 `ClipGroup` / 多成员 LinkGroup | 看似未来兼容 | 过早引入组类型、角色、嵌套与任意成员规则，超出原声 A/V 范围 | 不选 |
| Timeline 中的一对一 `AVClipLink` 关系实体 | 单一真相、跨 Track、显式成员角色、可独立稳定 ID 与完整校验 | Timeline/JSON/API 需要扩展 | **推荐** |

推荐模型：

```python
@dataclass(frozen=True, slots=True)
class AVClipLink:
    id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId


class Timeline:
    av_clip_links: tuple[AVClipLink, ...]

    def get_av_clip_link(self, link_id: EntityId) -> AVClipLink: ...
    def find_av_clip_link_for_clip(
        self, clip_id: EntityId
    ) -> AVClipLink | None: ...
```

`av_clip_links` 不表达层级或渲染顺序，因此规范顺序固定按 `link.id` 排序。一个 Clip 最多属于一个 `AVClipLink`。关系是 Project 工程真相，不进入 metadata、ViewModel 私有状态或 history 之外的第二份缓存。

## 5. Core AssetStream v0.2 草案与媒体时间归一化

### 5.1 新增纯领域字段

```python
class VideoFrameRateMode(str, Enum):
    CONSTANT = "constant"
    VARIABLE = "variable"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class VideoDisplayTransform:
    rotation_degrees_cw: int = 0       # 只允许 0 / 90 / 180 / 270
    mirrored_horizontally: bool = False


class VideoStream:
    id: EntityId
    duration: Time | None
    presentation_offset: Time
    frame_rate: FrameRate | None
    frame_rate_mode: VideoFrameRateMode
    display_transform: VideoDisplayTransform
    binding: ContainerStreamBinding | None
    metadata: Metadata


class AudioStream:
    id: EntityId
    duration: Time | None
    presentation_offset: Time
    sample_rate: int | None
    binding: ContainerStreamBinding | None
    metadata: Metadata
```

兼容构造规则：

- Python 构造器新增字段必须有兼容默认值：`presentation_offset=Time.zero()`、`binding=None`、identity display transform。
- 调用方未显式传 `frame_rate_mode` 时，`frame_rate` 非空推导为 `constant`，为空推导为 `unknown`；对外属性和 Project JSON v0.2 始终规范化为显式枚举。
- `constant` 必须有 `frame_rate`；`variable` 与 `unknown` 的 `frame_rate` 必须为 null。VFR 的 nominal/average rate 只留在 `MediaProbe` 诊断结果，不冒充 Core 的恒定 source frame rate。
- `presentation_offset` 必须是非负 `Time`。它是 Stream 本地 source time 0 在所属 Asset 共同 presentation-time 坐标中的位置，是与物理 binding 独立的纯领域时间；bound、unbound、虚拟或迁移 Stream 都可以合法保存非零 offset。
- `VideoDisplayTransform` 表示“先在 coded image 坐标做水平镜像，再顺时针旋转”；该顺序可以表达八种正交显示方向。v0.9 不把任意浮点 display matrix 放入 Core。
- binding 可以为空；为空不影响 Stream、MediaClip 或 `AVClipLink` 的领域合法性。binding 非空时，其自身字段必须合法，且 `kind` 必须与所属 Stream 类型一致。
- v0.9 的真实媒体导入器不能利用上述 nullable 兼容性：它为每条新导入的真实 Stream 生成合法 binding，缺失或非法 binding 使整次导入失败。
- `AudioStream.sample_rate` 非空时仍须为正整数，但不再用于检查 AudioClip `source_range` 是否对齐物理 sample。

### 5.2 共同 Asset presentation time

不同物理流可能有不同 `start_time`。如果把每条流都独立归零后直接要求 video/audio `source_range.start` 相等，会丢失原始流间 offset，未来 A/V sync 无法恢复。

probe 对每条可用流取得首个 presentation timestamp：

```text
physical_start_seconds = first_presentation_pts * stream.time_base
asset_origin           = min(all supported A/V physical_start_seconds)
presentation_offset    = physical_start_seconds - asset_origin
```

每个 Clip 的 Stream 本地时间映射到共同 Asset 时间：

```text
asset_time_start = stream.presentation_offset + clip.source_range.start
asset_time_range = [asset_time_start,
                    asset_time_start + clip.source_range.duration)
```

物理解码仍以目标 Stream 自己的首 PTS 为原点：

```text
physical_target_pts = physical_stream_start_pts
                    + local_source_time / physical_stream_time_base
```

`asset_origin` 不必持久化；关系校验只需要每条 Stream 的规范化 `presentation_offset`，不读取或要求 binding。只有真实媒体消费者被调用时，才通过 binding 选择物理流、重新读取实际 `start_time` 并验证可用性；unbound Stream 的领域时间不会因此失效。

规则：

- header `start_time` 缺失时，probe 必须扫描到首个带 PTS 的可解码 frame/sample；仍不可确定时，该流报告 `media_timing_unavailable`，不能假设 0。
- 原始 PTS 可以为负或非零；减去最早 origin 后写入 Core 的 offset 始终非负。
- Stream `duration` 表达该 Stream 本地 source-time 长度，不包含 `presentation_offset`。
- 两条流可共同关联的 Asset 范围是它们可用 presentation range 的交集。没有共同正时长区间时不能创建 `AVClipLink`。
- 媒体 backend 不得把实际 PTS 或探测值写回 Project 来“修复”已有工程；不匹配时返回媒体错误。

### 5.3 CFR、VFR 与未知帧率

PyAV 的 `average_rate`、`base_rate`、`guessed_rate` 或容器 header 只能进入 diagnostic，不能单独证明 CFR。v0.9 使用显式探测模式，避免一个默认开启的 bool 把高成本全片解码藏在普通导入中：

```python
class CadenceProbeMode(str, Enum):
    NONE = "none"
    FULL_SCAN = "full_scan"
```

`CadenceProbeMode` 属于 `movix.media` 的探测请求，不属于 `movix.core`，也不写入 Project JSON；Core 只持久化探测已经证明的 `VideoFrameRateMode` 与可选 `frame_rate`。它不回写或降级手工构造、v0.1 迁移或其他来源已合法声明的 Core frame-rate 状态。

分类规则：

1. `CadenceProbeMode.NONE` 是默认值。它不得为了 cadence 完整扫描视频；无论 header 报告何种 average/base/guessed rate，Core 一律写 `frame_rate_mode=unknown`、`frame_rate=None`，候选 rate 只进入 diagnostic。
2. 只有调用方显式请求 `FULL_SCAN`，探测器才为 cadence 解码到流结束并按 presentation order 检查 frame PTS。扫描成功、所有 frame 都有可比较的 presentation PTS、至少形成两个严格为正的有效相邻 delta、且所有有效 delta 完全相同时，才写 `constant`；`frame_rate` 是该共同 delta 的精确倒数。
3. 只有显式 `FULL_SCAN` 成功完成，并实际观察到至少两个不同的有效正 PTS delta 后，才写 `variable`、`frame_rate=None`。不能根据 header、平均值或 codec 猜 VFR。
4. 未请求完整扫描、扫描未完成、解码/PTS 证据不完整、重复或非单调 PTS 使 cadence 无法证明、有效 delta 不足时，都写 `unknown`、`frame_rate=None`；不得把“没发现变化”解释为 CFR。
5. `variable` 和 `unknown` 都沿用现有 `conform=none` 的精确 `source_time/sample_time` 与 `source_frame=None`；不得生成虚构整数帧号。

`FULL_SCAN` 是显式、高成本 opt-in，可由 v0.9.2 调用方放到工作线程；默认导入不承担全片 cadence scan。生产级进度、强制取消、后台索引和代理不属于本阶段。任何异常或调用方放弃结果都不得产生部分 Asset；完整扫描没有形成上述充分证据时仍保守返回 `unknown`。

`NONE` 只禁止为 cadence 解码完整视频，不禁止第 5.2 节为确定首个 presentation PTS 而进行的最小前向读取。该读取一旦取得 timing 证据就停止，不能据此把 cadence 从 `unknown` 升级为 `constant` 或 `variable`。

### 5.4 旋转与显示方向

- probe 优先读取 FFmpeg display matrix/side data；只有不存在 matrix 时才使用兼容的 rotate tag。
- 结果规范化为 `VideoDisplayTransform`，不得把 PyAV side-data 对象或原始矩阵放入 Core。
- matrix 与 tag 冲突时，以 display matrix 为准并产生 diagnostic；不能静默混合。
- 只接受可无损归一化到八种正交方向的变换。任意角度、shear 或无法解释的 matrix 返回 `unsupported_display_transform`；调用方必须显式排除该流或取消导入，不能当作 identity。
- coded width/height 和像素格式仍是媒体 backend/probe 信息；v0.9 不为此扩展 Core。预览和未来导出必须消费 display transform 后再决定显示宽高。

## 6. 媒体探测、导入与物理流选择 API 草案

### 6.1 非 Core 公共 API

以下名称位于 `movix.media`，返回值均为不可变、`slots=True` 的纯数据；`Path` 只作为本地 I/O 函数参数，不进入 Core 或 Project JSON：

```python
ProbedStream = ProbedVideoStream | ProbedAudioStream


@dataclass(frozen=True, slots=True)
class MediaProbe:
    cadence_probe_mode: CadenceProbeMode
    streams: tuple[ProbedStream, ...]          # 按全局 container index
    ignored_streams: tuple[IgnoredStream, ...] # subtitle/data/attached-pic/unsupported
    diagnostics: tuple[MediaDiagnostic, ...]


def probe_local_media(
    path: str | PathLike[str],
    *,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.NONE,
) -> MediaProbe: ...


def import_probed_asset(
    project: Project,
    probe: MediaProbe,
    *,
    asset_id: EntityId,
    name: str,
    uri: str,
    stream_ids: Mapping[int, EntityId] | None = None,
    metadata: Metadata | None = None,
) -> Asset: ...


def select_bound_stream(
    probe: MediaProbe,
    stream: AssetStream,
) -> ProbedStream: ...
```

契约：

- `probe_local_media()` 只读文件；失败不修改任何 Project。
- 默认 `CadenceProbeMode.NONE` 不做完整 cadence scan，VideoStream 分类保守为 `unknown`；只有显式 `FULL_SCAN` 才可依据完整 presentation PTS 证据写 `constant` 或 `variable`。`import_probed_asset()` 只复制 probe 的已证明分类，不自行升级或猜测 cadence。
- `import_probed_asset()` 要求显式 `asset_id`，使同一 probe + 同一请求得到确定输出。它先为所有 Stream 构造 Core 值并验证，再调用一次 `Project.add_asset()`；任何错误下 Project 不变。
- `import_probed_asset()` 为每条新导入的真实 Stream 写入由全局物理 index 得到的合法 `ContainerStreamBinding`；probe 缺少建立 binding 所需字段或映射非法时，不能降级为 unbound 导入。
- 默认 Core Stream ID 为 `video-stream-<container_index>` / `audio-stream-<container_index>`。显式 `stream_ids` 以全局 container index 为 key；消费者仍只能读取 binding，不能解析这个默认字符串。
- Stream 输出顺序严格按 `container_stream_index`，不按 video/audio 分组。
- subtitle、data、attachment、attached picture 与不支持的 A/V 流不会静默消失，必须出现在 `ignored_streams` 或 diagnostic 中；v0.9 不把它们转换为 Core Stream。
- 只要存在至少一条可用视频或音频流，video-only、audio-only 和无音频视频都可以导入。零可用 A/V 流返回明确媒体错误。
- 多视频、多音频全部导入；导入阶段不替用户选择“第一个”。创建关联 Clip 时必须显式提供一个 video stream ID 与一个 audio stream ID。
- 同一 URI 可被多次导入为不同 Asset；v0.9 不做内容去重、hash 资产库或自动 relink。
- `select_bound_stream()` 在纯 probe stream table 上固定第 6.2 节的 global index/kind/optional format ID 校验与 `media_binding_*` 错误；它不返回或泄露 PyAV Stream。后续真实 decoder/exporter 打开 container 后必须执行相同选择顺序。

本地 I/O path 与持久化 URI 必须分开：`probe_local_media(path)` 使用平台路径打开文件，`import_probed_asset(..., uri=...)` 原样保存调用方提供的 URI。桌面 app bootstrap 在 Project JSON 已有目录且素材位于该目录下时可写规范的相对 URI；否则写绝对 `file:` URI，不把 Windows 绝对路径当作跨平台格式语义。Core 不解析 URI，media adapter 继续在 Project 目录边界解析相对 URI；v0.9 不复制或内嵌媒体文件。

### 6.2 容器流选择算法

保存/重新打开后的媒体消费者必须按以下顺序选择物理流：

1. 读取目标 Core AssetStream 的 `ContainerStreamBinding`。
2. binding 为空时立即返回 `MediaError(code="media_binding_missing")`；不得查看容器里有几条同类型流，也不得把 Core Stream ID、数组顺序或 URI 当作替代 selector。
3. 在 **整个 container.streams** 中按 `container_stream_index` 取唯一流；不能在 `container.streams.video` 或 `.audio` 内使用类型相对序号。
4. 校验实际全局 index 与 binding 相同。
5. 校验实际 stream type 与 `binding.kind` 以及 Core Stream 类型相同。
6. `format_stream_id` 非空时要求实际 format-specific ID 相同。
7. 任一校验失败，返回具体 `media_binding_*` code，不扫描其他流、不按 codec/rate 猜测、不回退第一条同类型流。

`format_stream_id` 只是二次校验：不同格式可能缺失、重复或重新分配它，因此不能取代全局 index。保证范围是“Asset URI 仍解析到导入时同一容器内容”；同一路径被另一份具有相同 stream table 的文件替换，v0.9 不做全文件 cryptographic identity 证明，必须作为已知风险显式报告。未来 relink/content fingerprint 是独立能力。

旧 v0.1 工程迁移后 `binding=None`：

- 该 AssetStream、引用它的 MediaClip 和满足领域时间不变量的 `AVClipLink` 都继续合法；Core 不推断或要求 binding。
- 任何真实媒体预览、导出或其他需要物理流的消费者都返回 `media_binding_missing`，即使容器恰好只有一条匹配流也不回退。
- 用户必须通过未来显式 re-probe/rebind 流程取得物理消费能力；v0.9 只固定错误边界，不实现交互式 relink UI，也不把媒体探测结果写回 Project 自动“修复”。

### 6.3 媒体形态处理矩阵

| 输入形态 | 导入结果 | 关联/预览规则 |
| --- | --- | --- |
| 单视频流，无音频 | 一个 bound `VideoStream` | 可静音预览；不能创建 A/V link，不合成静音音轨 |
| 一个视频 + 一个音频 | 两个 bound Stream，保留各自 offset | 调用方显式创建 pair；便利层可提示唯一候选，但 Core 不自动 link |
| 多视频流 | 全部按全局 index 导入 | Clip 的 stream ID 决定 Core Stream，binding 决定物理流；不再 ambiguous |
| 多音轨 | 全部按全局 index 导入 | 创建 pair 必须显式选一条原声音频；default disposition 只可作为 UI 建议，不能静默选中 |
| 无音频 | 正常导入视频 | link API 返回缺失/选择错误；不视为 probe 失败 |
| audio-only | 正常导入音频 | v0.9 不提供视频预览或 A/V link；为未来音频能力保留合法 Asset |
| 未知帧率 | `mode=unknown`、`frame_rate=None` | `conform=none`、按精确 sample time/PTS；无 source frame |
| VFR | `mode=variable`、`frame_rate=None` | 不按 average rate 伪造 CFR；按 PTS 预览，未来导出复用原始流时序 |
| 非零/不同 PTS 起点 | 归一化 `presentation_offset` | link 比较共同 Asset time；backend 仍用各自物理 start PTS seek |
| 90/180/270 度或镜像 | 规范 `VideoDisplayTransform` | 预览/未来导出消费同一 transform；Scene 不处理矩阵 |
| attached picture / data / subtitle | 不转为 v0.9 Core Stream，产生 diagnostic | 不把封面当主视频，不静默丢失探测事实 |
| 无 PTS/time base 或不支持 transform | 该流不可忠实导入 | 明确错误/ignored reason；调用方可显式排除，不能猜值 |
| unbound 手工/虚拟/迁移 Stream | Core Stream、MediaClip 与满足领域不变量的 link 均合法 | 真实媒体预览/导出明确返回 `media_binding_missing`；不按唯一流回退 |

## 7. `AVClipLink` 关键不变量

合法 `AVClipLink` 必须同时满足：

1. link ID 在所属 Timeline 的 `av_clip_links` 中唯一。
2. `video_clip_id` 与 `audio_clip_id` 不同，且都引用同一 Timeline 中存在的 `MediaClip`。
3. video member 位于 video Track 并引用 `VideoStream`；audio member 位于 audio Track 并引用 `AudioStream`。
4. 两个 Clip 引用同一个 `Asset.id`。binding 不是 link 成员资格：两个 Stream 可以都 bound、都 unbound 或一侧 bound/一侧 unbound；只要各 Stream 自身字段合法，Core 不因 binding 缺失拒绝 link。
5. `presentation_offset` 是纯领域时间，即使 Stream unbound 也参与相同的共同 Asset presentation range 计算；Core 不读取容器或媒体文件来验证 link。
6. 一个 Clip 最多属于一个 link；禁止链、环、重复成员或同一 audio 被多视频共享。
7. 两个 Clip 的 `timeline_range` 必须完全相等；关联关系不表达 Timeline offset、J/L cut 或独立 duration。
8. 两个 Clip 映射到共同 Asset presentation time 后，`asset_time_range` 必须完全相等：

```text
video_stream.presentation_offset + video_clip.source_range.start
==
audio_stream.presentation_offset + audio_clip.source_range.start

video_clip.source_range.duration
== audio_clip.source_range.duration
== video_clip.timeline_range.duration
== audio_clip.timeline_range.duration
```

9. 共同 Asset range 必须落在两条 Stream 的可用 presentation range 交集内；已知 duration 时严格校验 end。
10. video conform 继续遵循现有规则；audio 是 1x 连续、精确的逻辑时间，不使用 `nearest_frame`，也不按 `sample_rate` 拒绝、舍入或改写 source 边界。
11. link 不改变 Track 覆盖或音频混音顺序，不表达声道、增益、pan、mute、ducking、物理 sample 选择或 renderer 状态。
12. `Project.validate()`、Project JSON 加载、所有 link 创建和所有关联编辑都执行上述领域校验；metadata 和 binding 是否存在均不参与 link 合法性。
13. 任何单 Clip `move/trim_start/trim_end/split/delete_clip/merge_split` 若目标属于 link，必须返回 `linked_edit_required`，不能悄悄破坏关系。调用方只能使用关联 API；v0.9 不提供 detach 逃生参数。

### 7.1 创建与查询 API 草案

```python
@dataclass(frozen=True, slots=True)
class LinkedAVClips:
    link: AVClipLink
    video: MediaClip
    audio: MediaClip


class TimelineEditor:
    def link_av_clips(
        self,
        *,
        video_clip_id: EntityId,
        audio_clip_id: EntityId,
        link_id: EntityId | None = None,
    ) -> AVClipLink: ...

    def insert_linked_av_clips(
        self,
        *,
        video_track_id: EntityId,
        audio_track_id: EntityId,
        asset_id: EntityId,
        video_stream_id: EntityId,
        audio_stream_id: EntityId,
        at: Time,
        asset_source_range: TimeRange,
        video_clip_id: EntityId | None = None,
        audio_clip_id: EntityId | None = None,
        link_id: EntityId | None = None,
        video_conform: ConformPolicy = ConformPolicy.NONE,
        video_name: str = "",
        audio_name: str = "",
        video_metadata: Metadata | None = None,
        audio_metadata: Metadata | None = None,
    ) -> LinkedAVClips: ...
```

`asset_source_range` 使用共同 Asset presentation time。Core 根据两个 Stream 的 `presentation_offset` 分别计算本地 source range；调用方不传两套可能互相矛盾的 source range，也不传物理 sample index。计算结果保持精确 `Time`，音频边界不按 `sample_rate` 量化。两个 API 同时接受 bound 与 unbound Stream，且都必须一次提交完整 Timeline。v0.9 不把创建/导入动作纳入 Timeline editing history；桌面 bootstrap 在 Session 创建前完成这些动作。

## 8. 关联编辑公共 API 与原子提交

### 8.1 API 草案

```python
@dataclass(frozen=True, slots=True)
class LinkedAVSplitIds:
    right_video_clip_id: EntityId
    right_audio_clip_id: EntityId
    right_link_id: EntityId


@dataclass(frozen=True, slots=True)
class LinkedAVSplitResult:
    left: LinkedAVClips
    right: LinkedAVClips


class TimelineEditor:
    def move_linked_av(
        self,
        link_id: EntityId,
        *,
        new_start: Time,
        target_video_track_id: EntityId | None = None,
        target_audio_track_id: EntityId | None = None,
    ) -> LinkedAVClips: ...

    def trim_linked_av_start(
        self, link_id: EntityId, new_start: Time
    ) -> LinkedAVClips: ...

    def trim_linked_av_end(
        self, link_id: EntityId, new_end: Time
    ) -> LinkedAVClips: ...

    def split_linked_av(
        self,
        link_id: EntityId,
        at: Time,
        *,
        right_ids: LinkedAVSplitIds | None = None,
    ) -> LinkedAVSplitResult: ...

    def merge_linked_av_split(
        self,
        left_link_id: EntityId,
        right_link_id: EntityId,
    ) -> LinkedAVClips: ...

    def delete_linked_av(self, link_id: EntityId) -> LinkedAVClips: ...
```

这些是专用聚合操作，不新增通用 transaction/batch API。关联成员仍可以通过任一 Clip ID 被 UI 选中，但 app/editing 必须先用 `find_av_clip_link_for_clip()` 解析为 link，再调用上述 API。

### 8.2 move

- 两个 Clip 的 Timeline start 同时变为 `new_start`，duration 与各自本地 source range 不变。
- 两个 target Track 参数分别控制 video/audio 成员；为空时保留原 Track。
- UI 拖动 video member 到另一 video Track 时，只填写 `target_video_track_id`，audio 保留原 audio Track；反之亦然。
- 两个目标 Track、两个新范围及所有同轨重叠必须先验证。任一轨道冲突时两个 Clip 和 link 均不变。

### 8.3 trim_start / trim_end

- 两个操作都接收 Timeline 绝对时间，保持非 ripple 语义。
- `trim_start` 对两个 Clip 应用相同 Timeline delta；各自本地 source start 同量变化，因此共同 Asset start 仍相等，原 end 保持不变。
- `trim_end` 保持两个 Timeline/source start 不变，以同一新 duration 更新两个 end。
- 向外扩展必须同时落在两个 Stream 的共同可用 Asset range，并同时避开两条 Track 的相邻 Clip。
- app 可像 v0.8 一样做保守 clamp，但必须计算 video/audio 两侧约束的交集；Core 仍执行最终完整校验。Scene 不读取 Stream duration 或 partner Track。
- v0.2 的连续音频 source-time 规则保证任意合法 Timeline frame cut 不因物理 sample 对齐提前失败。trim 比较和保存精确逻辑 `Time`；未来 renderer 如何选择、裁剪或重采样物理 samples 不属于该 Core 操作。

### 8.4 split 与确定性 ID

首次 split：

- `at` 必须严格位于两个相同 `timeline_range` 内部。
- 左侧 video Clip、audio Clip 与 link 分别保留原 ID。
- 右侧获得三个新 ID：`right_video_clip_id`、`right_audio_clip_id`、`right_link_id`。
- `right_ids=None` 时 Core 在提交前生成三个当前可用 ID，并随结果返回；任何一个生成/校验失败都不提交。
- editing 首次成功后永久记录三个实际 ID；redo 必须显式传入同一个 `LinkedAVSplitIds`，不能再次随机生成。
- 两条 Stream 本地 source range 都按相同精确 Timeline offset 分割；左右两组各自继续满足共同 Asset range 相等。音频左右边界原样保留逻辑 `Time`，不生成或保存物理 sample index。

严格 undo 逆操作 `merge_linked_av_split()`：

- 只接受 left/right 两个完整 `AVClipLink` 及其四个 MediaClip。
- 两组 Track、成员角色、Asset/Stream、name、metadata、conform、连续 Timeline range、各自连续 source range、共同 Asset range 和 link 兼容性必须全部匹配。
- 成功时删除右侧 link 和两个右侧 Clip，以左侧三个原 ID 恢复一组完整 pair。
- 它不是用户通用 merge，也不声称在没有 history 时证明两个 pair 来自同一次 split。

### 8.5 delete

- `delete_linked_av()` 同时删除 link、video Clip 和 audio Clip。
- 不提供“保留其中一个成员”或自动 detach；需要该能力时必须在未来单独设计 unlink 及其 history 语义。
- 删除返回完整的 pre-delete `LinkedAVClips`，供调用方构造快照；Core 仍不保存 history。

### 8.6 先验证、后一次提交

每个关联写操作按以下固定顺序工作：

1. 校验参数类型与显式 ID。
2. 定位 link、两个成员、所在 Track、Asset 与 Stream，并验证当前 link 不变量。
3. 定位/校验两个目标 Track和公共时间参数。
4. 在内存中构造两个候选 MediaClip 和候选 link 集合。
5. 构造所有受影响的候选 Track；Track 构造器完成类型、规范排序和重叠校验。
6. 构造一个完整候选 Timeline 并执行所有引用、唯一性、成员角色、共同 Asset time 与 link 校验；可选 binding 若存在仍由 Stream/Project 自身规则校验，但 binding 缺失不是 link 错误。
7. 只有全部成功后，通过 Project 的单次 Timeline replacement 提交候选 Timeline。

禁止：

- 先 `move(video)` 再 `move(audio)`。
- split 时先拆 video，再拆 audio，再补 link。
- undo delete 时逐个 insert 并在中途失败。
- 保存/替换完整 Project 快照绕过 Core API。
- 对第一个失败后的剩余成员做“尽力执行”或自动 detach。

因此任一 `CoreError` 下，`project.to_dict()` 必须与调用前完全等价。

## 9. editing history、undo/redo、冲突与保存基线

### 9.1 多成员快照

继续复用现有递归冻结 JSON 和 `ClipSnapshot`，新增“放置 + 关系”的组合，而不是保存 Python Core 对象或整个 Track：

```python
@dataclass(frozen=True, slots=True)
class PlacedClipSnapshot:
    track_id: EntityId
    clip: ClipSnapshot


@dataclass(frozen=True, slots=True)
class AVClipLinkSnapshot:
    link_id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId


@dataclass(frozen=True, slots=True)
class LinkedAVSnapshot:
    link: AVClipLinkSnapshot
    video: PlacedClipSnapshot
    audio: PlacedClipSnapshot
```

`LinkedAVSnapshot` 只包含平台无关领域值：稳定 ID、Track ID、TimeRange、Asset/Stream 引用、conform、name 和冻结 metadata。它不包含 index、相邻锚点、Project/Track 对象、PyAV/Qt、closure、callback、ViewModel 或文件路径。Track Item 规范顺序仍由 `(timeline_range.start, item.id)` 推导。

AudioClip 的 `source_range` 以原始精确 `TimeRange` 进入快照、相等比较和冲突检测；history 不保存物理 sample index，也不按 `sample_rate` 规范化边界。Stream 之后是否取得或失去 binding 不是 pair 快照差异，且不改变领域 undo/redo 的合法性。

### 9.2 命令草案

```text
MoveLinkedAVCommand(before, after)
TrimLinkedAVStartCommand(before, after)
TrimLinkedAVEndCommand(before, after)
DeleteLinkedAVCommand(deleted)
SplitLinkedAVCommand(
    split_at,
    before,
    left_after,
    right_after,
    right_ids,
)
```

- move/trim 的一次关联编辑只有一个 command、一个 entry，成功时 cursor 只增加 1。
- delete 保存删除前一个完整 pair snapshot。
- split 保存 split 前一组、split 后左/右两组以及显式 `LinkedAVSplitIds`。`right_after` 中的三个右侧 ID 必须与 `right_ids` 一致。
- 不把 history 写入 Project JSON；重新打开后 history 为空，保存基线为 0。

### 9.3 正向编辑

1. Session 以只读方式解析选中 Clip 是否属于 link；未关联时沿用现有单 Clip command，已关联时捕获完整 `before`。
2. Session 只调用一个对应的公开 Core 原子 API。
3. Core 成功后，从最新 Project 构造完整 `after`；结果与命令目标不一致属于实现缺陷，契约测试必须捕获。
4. 仅当 `before != after` 时记录一个 entry。no-op 不记录、不清 redo、不改变 dirty。
5. Core 拒绝时，不记录 entry，Project、entries、cursor 与 `saved_cursor` 全部不变。

### 9.4 undo / redo 与局部冲突

通用规则不变：先取候选 entry，不先移动 cursor；先比较参与实体，再调用一个 Core 原子操作；只有到达目标 snapshot 才推进 cursor。

| command | undo 前置条件 | redo 前置条件 | Core 回放 |
| --- | --- | --- | --- |
| move/trim | 当前完整 pair 精确等于 `after` | 当前完整 pair 精确等于 `before` | 对应 `move_linked_av` / trim API |
| delete | link/video/audio 三个 ID 均不存在，两个原 Track 存在；任一 ID 碰撞即 conflict | 当前完整 pair 等于 `deleted` | 原子恢复 pair / `delete_linked_av` |
| split | 左右两个 link 与四个 Clip 分别精确等于 `left_after/right_after` | 当前等于 `before`，三个右侧 ID 全部空闲 | `merge_linked_av_split` / 显式 `split_linked_av` |

局部冲突原则：

- 只比较 command 参与的 link、两个/四个 Clip 及其 Track ID；无关 Track/Clip 的外部变化不直接构成 `history_conflict`。
- 任一参与 Clip 被移动、裁剪、换轨、替换、删除，link 成员被改变/缺失，或预期空闲 ID 被占用，返回 `EditingError(code="history_conflict")`，不调用 Core。
- 无关 Clip 的变化仍可能让恢复结果与其重叠；此时由 Core 返回 `clip_overlap` 等 `CoreError`。Project 与 history 仍完全不变。
- 不把媒体文件离线、decoder 错误或 binding 对应文件暂不可用视为 history conflict；history 回放只依赖 Project 领域状态。
- 不把参与 Stream 的 binding 缺失视为 history conflict 或 link 非法；需要物理流的预览/导出在自己的媒体边界返回 `media_binding_missing`。

### 9.5 cursor、redo 分支、saved_cursor 与保存

继续保持：

```text
is_dirty = saved_cursor is None or cursor != saved_cursor
```

- 关联编辑 entry 与单 Clip entry 共享同一个线性 history。
- undo 后发生新的关联或单 Clip 编辑，截断 redo 分支；如果被截断分支包含保存点，`saved_cursor=None`。
- 失败的正向编辑、undo 或 redo 不截断 redo、不移动 cursor、不改变 `saved_cursor`。
- `Project.save_json()` 成功写出规范 Project JSON v0.2 后，app 才调用 `mark_saved()`；保存失败不更新基线。
- v0.1 工程在内存中迁移到 v0.2 不产生 history entry，也不自动标 dirty；只有显式保存才写回 v0.2。
- 媒体导入不属于 Timeline history。v0.9 的桌面 bootstrap/app 流程只允许在 `TimelineEditSession` 创建前完成导入和 pair 创建；bootstrap 必须先把完整候选 Project 成功保存为规范 v0.2，再以 cursor/saved baseline 0 创建 Session。保存失败或用户取消时不进入编辑 Session，并丢弃候选工程，不能把未保存导入误报为 clean。未来若允许活跃 Session 中添加/删除 Asset，必须先设计 Project 级 command 与 dirty 语义，不能直接调用 `Project.add_asset()` 后假装 cursor 已覆盖该修改。

## 10. Project JSON v0.2 与迁移策略

### 10.1 必须提升 schema

`ContainerStreamBinding`、Stream presentation offset、VFR/unknown 区分、display transform 与 `AVClipLink` 都是 Core 必须理解和校验的新语义。根据 Project JSON v0.1 第 21 节，必须新增：

```text
movix.project.v0.2
```

禁止把这些字段作为 `movix.project.v0.1` 的“可选扩展”加入，也禁止用 metadata 保持 v0.1 schema。v0.9.1 已新增 `docs/formats/PROJECT_JSON_V0_2.md`，并保留 v0.1 文档作为历史契约。

### 10.2 Stream JSON 草案

视频：

```json
{
  "kind": "video",
  "id": "video-stream-0",
  "duration": { "value": 10, "timescale": 1 },
  "presentation_offset": { "value": 0, "timescale": 1 },
  "frame_rate_mode": "variable",
  "frame_rate": null,
  "display_transform": {
    "rotation_degrees_cw": 90,
    "mirrored_horizontally": false
  },
  "binding": {
    "type": "container_stream",
    "container_stream_index": 0,
    "kind": "video",
    "format_stream_id": 1
  },
  "metadata": {}
}
```

音频：

```json
{
  "kind": "audio",
  "id": "audio-stream-1",
  "duration": { "value": 999, "timescale": 100 },
  "presentation_offset": { "value": 1, "timescale": 100 },
  "sample_rate": 48000,
  "binding": {
    "type": "container_stream",
    "container_stream_index": 1,
    "kind": "audio",
    "format_stream_id": 2
  },
  "metadata": {}
}
```

规范输出规则：

- `presentation_offset`、video `frame_rate_mode`、`display_transform` 与 `binding` 字段始终存在。
- 未绑定 Stream 写 `binding: null`；它可来自 v0.1 迁移、Simple Plan v0.1、手工或虚拟素材，并且可以参与合法 `AVClipLink`。只有真实媒体消费者请求该 Stream 时才返回 `media_binding_missing`。
- `format_stream_id` 未知写 null。
- `constant` 要求 frame_rate object；`variable/unknown` 要求 frame_rate null。
- binding JSON 的 `type` 固定为 `container_stream`；未知 type 返回 `unsupported_operation`，不能当普通 metadata 忽略。
- `sample_rate` 不改变 Time JSON 语义；AudioClip `source_range` 按原始有理数时间规范输出，不量化为 sample index 或舍入后的 Time。

### 10.3 Timeline link JSON 草案

```json
{
  "id": "timeline-main",
  "name": "Main",
  "edit_rate": { "numerator": 25, "denominator": 1 },
  "metadata": {},
  "tracks": [],
  "av_clip_links": [
    {
      "id": "av-link-001",
      "video_clip_id": "clip-video-001",
      "audio_clip_id": "clip-audio-001"
    }
  ]
}
```

- `av_clip_links` 在规范输出中始终存在，无关系时为 `[]`。
- 规范顺序按 link ID；成员通过稳定 Clip ID 引用，不保存 Track index 或数组位置。
- 加载顺序为：Asset/Stream → Timeline/Track/Clip → `AVClipLink` → main Timeline → 完整 `project.validate()`。
- link 不能在 Clip 创建前通过 metadata 临时占位；任一非法引用/时间不变量使整个 `Project.from_dict()` 失败，不返回部分 Project。

### 10.4 v0.1 加载迁移矩阵

reader 同时接受 `movix.project.v0.1` 和 v0.2，writer 只输出规范 v0.2：

| v0.1 字段 | v0.2 内存值 |
| --- | --- |
| VideoStream `frame_rate != null` | `frame_rate_mode=constant`，保留 frame_rate |
| VideoStream `frame_rate == null` | `frame_rate_mode=unknown` |
| 所有 Stream | `presentation_offset=Time.zero()`、`binding=None` |
| 所有 VideoStream | identity `VideoDisplayTransform` |
| 所有 Timeline | `av_clip_links=()` |
| 原 audio source range | 原样保留且不量化；v0.2 不再以 `sample_rate` 拒绝逻辑编辑边界 |

迁移规则：

- 不从 Stream ID、数组顺序、URI、同 Asset、相同 range 或 metadata 推断 binding/link。
- v0.1 reader 必须继续使用原有 Core 校验；迁移只填充兼容默认值，不自动修复非法项目。
- v0.1 加载后 `to_dict()`/`save_json()` 输出 v0.2；不提供 v0.1 downgrade writer。
- 应公开当前 schema 与 supported legacy schemas，测试不能继续假设只识别一个常量。
- v0.8 的 v0.1 fixture 必须继续作为合法领域工程加载；迁移后 Stream 保持 unbound，真实媒体请求明确返回 `media_binding_missing`，不再走“唯一物理流”兼容选择。

## 11. Simple Plan JSON 决策

`movix.plan.v0.1` 在 v0.9 保持完全不变：

- Compiler 不访问文件、不调用 probe、不生成物理 binding、不自动找原声音频。
- 现有 Asset/Stream 声明构造 `binding=None`、`presentation_offset=0`；video 的 frame-rate mode从现有 frame_rate 推导。
- v0.1 中独立声明的视频 Item 与音频 Item 仍然是两个独立 MediaClip，即使它们引用同一 Asset、起点和 duration；不得自动创建 `AVClipLink`。
- 编译结果可以保存为 Project JSON v0.2，但这不改变 Plan v0.1 输入字段或语义。

未来如果 Planner 必须显式表达关联，应评审 `movix.plan.v0.2`，推荐延续 Core 关系模型：

```json
{
  "timeline": {
    "items": [
      { "id": "video-item", "type": "media" },
      { "id": "audio-item", "type": "media" }
    ],
    "av_clip_links": [
      {
        "id": "av-link-001",
        "video_item_id": "video-item",
        "audio_item_id": "audio-item"
      }
    ]
  }
}
```

该未来 schema 仍须显式引用既有 AssetStream；这些 Stream 可以在领域中 unbound，link 合法性不因此改变。若后续工作流要求真实媒体消费，则必须通过独立资产目录/导入边界取得合法 binding；AI 不能输出容器 index 猜测，也不能由自然语言 metadata 补全成员。v0.9 不创建或实现该 Plan v0.2。

### 11.1 v0.10 音频预览 / A/V sync 与 v0.11 硬切导出复用边界

- v0.10 的纯领域 audio resolver 可以像 `resolve_video_at()` 一样从 Project 读取 AudioClip 的精确逻辑 source time 与 `presentation_offset`，而不要求 binding；进入真实解码/渲染边界时才读取 binding，缺失则返回 `media_binding_missing`。
- v0.10 必须另立契约，把连续逻辑半开区间确定性映射为物理 sample 的选择、边缘裁剪或重采样，并定义 A/V clock、seek、buffer、设备和错误边界；任何量化只属于一次消费结果，不得回写 Project、history 或 `AVClipLink`。v0.9 不承诺 sample-exact 播放结果。
- v0.10 A/V 播放器以 `AVClipLink` 的共同 Timeline/Asset presentation range 作为同步输入，再由桌面媒体 backend 管理时钟、缓冲和输出设备。播放状态、实际设备延迟和 decoder handle 不进入 Core。
- v0.11 硬切导出按 Clip 的 Core stream ID 找到 Stream，再要求合法 binding 并选择明确的物理 stream；unbound 时返回 `media_binding_missing`，但不反向判定 link 非法。视频 display transform、VFR/unknown 分类和各流 PTS origin 均已有稳定输入。是否 stream-copy、是否必须从关键帧前解码、codec/container 兼容与重新编码策略由 v0.11 exporter 契约决定。
- 后续能力只能消费这些字段，不能为“预览成功”或“导出方便”改写 Project source range、offset、binding 或 link；物理媒体不匹配时显式失败。

## 12. 错误语义

### 12.1 CoreError 新增建议

| code | 使用场景 |
| --- | --- |
| `invalid_stream_binding` | 非空 binding 的字段类型/index/kind/id 非法，或 binding 与所属 Stream 不匹配；binding 为空本身不是 CoreError |
| `invalid_av_link` | 成员角色、重复成员、同 Asset、Timeline range、共同 Asset presentation range、duration 或 link 兼容性不满足 |
| `linked_edit_required` | 调用单 Clip move/trim/split/delete/merge 试图修改已关联成员 |

继续复用：

- 缺失 link/Clip/Asset/Stream/Track：`entity_not_found`。
- link ID 或 split 新 ID 冲突：`duplicate_id`。
- video/audio Track 或 Stream 类型错误：`track_type_mismatch`。
- 时间参数/正时长/严格内部 split：`invalid_time` / `invalid_time_range`。
- Track 冲突：`clip_overlap`。
- 已知 Stream duration 越界：`source_out_of_bounds`。
- 视频 frame/edit rate：`frame_misaligned` / `conform_required` / `unsupported_conform`。
- 未支持的 binding type、任意显示矩阵或未来关系类型：在 Core JSON 解析层使用 `unsupported_operation`；媒体 probe 自身使用媒体错误。

`invalid_av_link` 不得因为成员 unbound 而触发；`media_binding_missing` 只属于真实预览、导出或其他物理媒体消费者的 `MediaError`。Core 创建、校验、编辑、保存和加载 link 都不访问媒体文件。

错误 `details` 应包含 `link_id`、`video_clip_id`、`audio_clip_id`、必要的 stream/track ID 与冲突成员；调用方只判断 code/path/details，不解析英文 message。

### 12.2 非 Core 媒体错误

媒体文件、依赖与物理容器问题继续不扩张 `ErrorCode`。`movix.media` 建议公开不可变 `MediaError` 与稳定 string code：

```text
media_dependency_missing
media_file_missing
media_not_file
media_access_denied
unsupported_media_scheme
relative_media_uri_without_project
media_open_failed
media_probe_failed
media_has_no_supported_streams
media_timing_unavailable
unsupported_display_transform
media_stream_selection_required
media_binding_missing
media_binding_index_missing
media_binding_kind_mismatch
media_binding_id_mismatch
media_decode_failed
```

- probe/import error 不修改 Project/history/dirty。
- binding mismatch 不回退其他流，不改写 Project binding。
- unbound Stream 的物理消费统一返回 `media_binding_missing`，即使容器只有一条匹配流；该错误不删除或使 `AVClipLink` 失效。
- 无音频不是导入错误；只有请求创建关联 pair 而未显式选择合法 audio 时才是 selection/Core 错误。
- app 结果可以承载 `CoreError | EditingError | MediaError`，但不能把 media code 伪装成 Core code。

## 13. 测试向量、契约测试与真实媒体 fixtures

### 13.1 语言无关向量

建议建立两组 JSON 向量；它们是可观察契约 fixture，不是服务 wire protocol：

```text
tests/vectors/media_import/v0_1/*.json
tests/vectors/linked_av_editing/v0_1/*.json
```

`media_import` 向量输入是规范化纯数据 probe，不要求其他语言运行 PyAV：

```json
{
  "vector_schema": "movix.media_import.vector.v0.1",
  "probe": {
    "cadence_probe_mode": "none",
    "streams": []
  },
  "request": {
    "asset_id": "asset-1",
    "name": "Camera",
    "uri": "media/camera.mp4"
  },
  "expected_asset": {}
}
```

必须覆盖：全局 index 与类型相对 index 不同、多视频/多音频、format ID null、不同 start PTS 的 offset、默认 `CadenceProbeMode.NONE` 得到 unknown、显式 `FULL_SCAN` 得到已证明的 CFR/VFR、header average/base/guessed rate 只进入 diagnostic、rotation/mirror、ignored stream、确定 Stream ID、每条新导入真实 Stream 都有 binding、非法 mapping 和原子失败。

`linked_av_editing` 向量包含完整 Project JSON v0.2、一个 operation 和预期 Project/error：

```json
{
  "vector_schema": "movix.linked_av_editing.vector.v0.1",
  "project": {},
  "operation": {
    "type": "split_linked_av",
    "link_id": "link-left",
    "at": { "value": 1, "timescale": 1 },
    "right_ids": {
      "video_clip_id": "video-right",
      "audio_clip_id": "audio-right",
      "link_id": "link-right"
    }
  },
  "expected": { "project": {} }
}
```

必须覆盖：bound、unbound 与一侧 bound/一侧 unbound Stream 均可创建合法 link；move 同/跨 Track、双向 trim、split/merge/delete、所有失败原子性、PTS offset range 等价、30000/1001 Timeline 与 48 kHz 音频的逻辑边界精确保留、显式 split IDs、单 Clip API 拒绝 linked member、Project v0.1 migration 与规范 v0.2 round-trip。该 30000/1001 + 48 kHz 向量只断言精确 `TimeRange` 及 round-trip，不计算、断言或持久化“分数物理 sample”。

history cursor/saved_cursor 是 editing session 语义，不写进 Core operation vector；可另在 Python 契约测试中固定。未来跨实现 editing 协议确定时，再提升独立 history vector，不把 Python dataclass 序列化冒充协议。

### 13.2 Core 与 Project JSON 测试

| 层级 | 必须覆盖 |
| --- | --- |
| binding 值对象 | index/kind/format ID、bool 拒绝、类型匹配、深度不可变、公开导出 |
| Stream | presentation offset 与 binding 独立、frame-rate mode 组合、display transform、VFR/unknown、兼容默认值、连续音频逻辑 source time；`sample_rate` 不拒绝未落在物理 sample 边界的精确 Time |
| link 模型 | ID/成员唯一、角色/Track/Stream、same Asset、bound/unbound/mixed 均合法、Timeline range、共同 Asset range、offset 与交集；binding 缺失不触发 `invalid_av_link` |
| Core edit | 每种关联操作成功结果、两个 Track 重叠、source 边界、错误优先级、一次提交与失败前后 `to_dict()` 等价 |
| split/merge | 左侧三 ID 保留、右侧三 ID 显式、重复/非法 ID、连续性、修改任一参与成员/关系后严格拒绝 |
| single edit | linked member 的 move/trim/split/delete/merge 返回 `linked_edit_required` 且 Project 不变；unlinked 行为回归不变 |
| JSON | v0.2 规范字段/顺序/paths；v0.1 一向迁移；bound/unbound link v0.2 round-trip；unknown binding type/真正非法 link失败；精确 audio Time 不量化；history/media对象不持久化 |

现有 `make_scenario()` 可以扩展可选 bound streams；建议新增领域明确的 `make_linked_av_scenario()`，不要把所有测试塞入一个万能 helper。

### 13.3 editing / app / Qt 产品接入测试

- 选中 video 或 audio member 都解析到同一 link；unlinked Clip 继续使用单 Clip command。
- 每种关联编辑只记录一个 entry、cursor 增加 1；no-op 不记录。
- move/trim/delete/split 的 undo/redo，多次 split redo 始终复用三个右侧 ID。
- 参与 link/Clip 缺失、替换、换轨、改 range、改 metadata、ID 碰撞时 `history_conflict`；无关 Clip 改动不直接阻断。
- 无关 Clip 导致 Core overlap时透传 CoreError，Project、entries、cursor、`saved_cursor` 不变。
- undo 后新 edit 截断 redo并正确处理保存点；save 失败不 mark，成功保存 v0.2 才 mark。
- app 关联 trim clamp 取两条 Track 和两个 Stream 可扩展范围的交集；Core 仍最终校验。
- 每次 edit/undo/redo/rejection 都从当前 Project 重建 ViewModel 和重新解析 preview；陈旧媒体 frame/error 过滤规则不变。
- 同一组关联编辑/history 用例分别在 bound 与 unbound Stream 上运行并得到相同领域结果；unbound 不产生 Core/editing 错误。
- 对 unbound link 发起真实媒体 preview request 时，领域解析仍成功，媒体 adapter 明确返回 `media_binding_missing`，Project/history/dirty 不变；不得回退容器唯一流。
- 桌面 bootstrap 的 create/import/link/save/session 顺序固定；只有规范 v0.2 保存成功才创建 baseline 为 0 的 Session。probe/import/link/save 任一步失败或用户取消时不暴露活动 Session、不覆盖既有工程，也不把未保存候选 Project 误报为 clean。
- 打开既有 v0.1/v0.2 工程与创建新工程走明确分支；v0.9 不允许在已活跃 Session 中导入/删除 Asset，Qt 不提供绕过入口。

### 13.4 真实媒体 fixtures

在现有 `tests/fixtures/media` 下扩展可再生成、低分辨率、短时长、无第三方版权内容的 fixture；每个二进制都附生成脚本、参数、许可与 SHA-256：

1. `av_cfr_offset.mp4`：30000/1001 fps 视频 + 48 kHz 音频，音视频首 PTS 有已知非零差，视频帧号和音频 tone pattern 可诊断；默认 probe 断言 unknown，显式 `FULL_SCAN` 才断言 constant，关联切点只断言逻辑 Time 精确。
2. `av_multistream.mp4`：至少两条视频和两条音频，每条有不同可观察标记，证明全局 index binding，不播放音频也可通过 packet/stream 特征断言选择。
3. `video_only.mp4`：证明无音频导入合法。
4. `video_vfr.mp4`：至少三种明确 PTS delta；默认 probe 仍为 unknown，显式 `FULL_SCAN` 实际观察到不同有效 delta 后才为 variable。
5. `video_rotated.mp4`：90 度 display matrix；如 PyAV 生成能力不足，可提交由同一脚本调用已安装库生成的最小 fixture，但不能依赖开发机外部私有素材。

fixture 测试不要求跨 codec 逐像素或逐 sample 完全相同；应断言 stream table、binding、cadence mode 与证据、精确逻辑时间、可辨识帧/音轨标记、display transform 与错误 code。音频测试不得把逻辑边界换算成持久化 sample index。依赖不可用时可明确 skip，但阶段完成不能以关键媒体测试全部 skip 代替验收。

## 14. Qt 第一代桌面产品的 v0.9 最小接入边界

### 14.1 允许承担

- Qt 可以作为正式产品 UI 提供 v0.9 所需的最小本地 bootstrap：创建测试包络内的候选工程、选择本地媒体、调用 app/media 导入流程、创建关联 pair、成功保存规范 v0.2 后再建立 `TimelineEditSession`；也可以打开既有已保存工程。它不是完整资产管理器，导入/保存失败或取消不得留下活动 Session 或部分 Project，也不得把未保存候选状态显示为 clean。
- `PreviewRequest` 增加纯数据 `binding` 和 `display_transform`；app 从当前 Project/visible video stream 构造，Qt 不查询 Project。
- 真实 adapter 按 binding 的全局 container index 选择流，并校验 kind/format ID；`binding=None` 明确返回 `media_binding_missing`，即使容器只有一条视频流也不保留 legacy fallback。
- adapter 在 Qt 私有图像边界应用 `VideoDisplayTransform`，展示旋转后的桌面预览帧。
- ViewModel 可以投影 `av_link_id`、partner Clip ID 与是否 linked，用于小型 link badge/共同选中反馈；它不缓存或校验关系。
- Scene/TimelineView 继续只发纯数据 Clip intent。选中任一成员的 move/trim/delete 由 app/editing 自动扩展到 pair。
- 可增加一个最小“在当前 playhead split 选中 Clip”的纯 intent入口；playhead 已由 v0.8 建立，Qt 只提交 `clip_id + Time`，不查询 link 或分配右侧 ID。
- 上述代码属于正式桌面产品路径，可以在后续 v0.10–v0.12 继续演进；本阶段的验收范围仍只覆盖真实素材、binding、关联编辑和静音视频预览。

v0.9.4 落地的 app bootstrap 公共入口为：

```python
from movix.app import (
    DesktopBootstrapResult,
    LinkedAVBootstrapRequest,
    bootstrap_linked_av_project,
    open_project_for_editing,
)
```

`LinkedAVBootstrapRequest` 显式包含 Project/media path、共同 Asset source range、video/audio 全局 container index、edit rate、稳定 Project/Asset/Timeline/Track/Clip/link ID 与 `overwrite_existing`；普通产品路径的 `cadence_probe_mode` 默认是 `NONE`。`bootstrap_linked_av_project(None)` 表示文件选择取消且不做 I/O；非空请求先完成整个候选 Project，再写同目录临时文件并原子 replace，成功后返回含 clean `TimelineEditCoordinator` 的 `DesktopBootstrapResult`。既有目标默认拒绝，只有显式 `overwrite_existing=True` 才允许成功结果替换；失败仍保留旧文件。`open_project_for_editing()` 只加载 v0.1/v0.2 并创建 clean Session，不自动保存内存迁移结果。

### 14.2 禁止承担

- 不在 QGraphicsItem/Scene 搜索 partner、比较 Asset/source range、计算 PTS offset、选择物理 audio stream 或顺序修改两个 Item。
- 不把 link ID 存为 Scene 的第二份工程真相；Scene 刷新后完全由最新 ViewModel 重建。
- 不播放/解码音频，不画波形，不做 A/V clock、lip-sync、混音或声道 UI；这些属于 v0.10。
- 不导出或编码；最小 MP4 导出属于 v0.11。
- 不加入通用 group selection、锁链按钮、detach、J/L cut、同步锁、媒体管理器或完整资产管理工作流。最小文件选择/bootstrap 不得扩张为 v0.12 产品 UX。
- 不因多流选择而在 Qt 写回“修复后的”binding；媒体错误只显示诊断。
- 不因 Qt 已成为正式产品 UI 就把 QGraphicsItem、ViewModel、decoder、播放器状态或窗口恢复状态写入 Project/history。

### 14.3 v0.9.4 桌面产品阶段 smoke

建议命令：

```powershell
python examples\timeline_viewer.py tests\fixtures\media\linked_av_project.movix.json
```

人工检查：

- 本地 Project 可以通过 v0.9 bootstrap 创建/打开并导入测试素材，无 traceback；link badge/两成员关系显示稳定。
- 多视频容器中显示绑定的目标流，不是第一条物理视频流；旋转方向正确。
- 拖动任一成员时 video/audio 两个 Clip 同步移动；任一 Track 冲突时两者都不动。
- 向内/向外 trim 任一成员，两边共同边界一致；共同 source/Track 边界 clamp 后不整组回弹。
- Delete 删除两成员；Ctrl+Z/Ctrl+Shift+Z 原子恢复/重删。
- 在 playhead split 后得到左右两组 link；undo/redo 多次后右侧三个 ID 和显示顺序稳定。
- 保存、关闭、重新打开后 link、ranges、binding 和预览物理流不变。
- 打开一个 unbound 但领域合法的 linked Project 时，link badge、关联编辑、undo/redo 与保存仍工作；发起真实预览时显示 `media_binding_missing`，Project/history 不改变，也不显示猜测选择的唯一流。
- 暂时移走媒体或换成 binding 不匹配容器时显示明确错误，Project/history 不改变。
- 静态文字、网格、选中态和预览 generation 防陈旧行为不回归。

offscreen 测试仍不能代替正式桌面 UI 的真实窗口 smoke。实施交付必须报告 PySide6/PyAV 是否可用、Qt/媒体测试是否 skip，并逐项提醒用户手动检查。该 smoke 只验收 v0.9 产品增量，不把无音频或无导出误报为完整桌面产品完成。

最终验收结果：全量自动测试基线为 486 passed、0 skipped，PySide6/PyAV 均实际执行；用户已按本节清单确认 bound/unbound 真实 Qt 窗口人工 smoke 全部通过。v0.9.4 与 v0.9 据此最终验收完成。

## 15. v0.9.x 实施拆分

### v0.9.1 领域契约、物理流绑定与 Project JSON 演进（已完成）

目标：

- 建立 Core v0.2 契约：binding、presentation offset、frame-rate mode、display transform、连续音频 source time、`AVClipLink` 与查询/创建 API。
- 明确 `AVClipLink` 不要求 binding，`presentation_offset` 可存在于 unbound Stream；bound/unbound/mixed link 都有契约测试。
- 明确 AudioClip `source_range` 是连续精确逻辑时间，`sample_rate` 不再拒绝编辑边界，Core 比较与 JSON 不做物理量化，并为后续 history 保留同一语义。
- 实现 Project JSON v0.2 规范输出、v0.1 一向迁移和 v0.2 round-trip。
- 建立 link/binding/Core JSON 契约测试与基础语言无关向量结构。

非目标：PyAV probe、真实文件、关联 move/trim/split/delete、editing/app/Qt。

文档交付：

```text
docs/core/TIMELINE_CORE_V0_2.md
docs/core/TIMELINE_CORE_PYTHON_API_V0_2.md
docs/formats/PROJECT_JSON_V0_2.md
docs/architecture/MOVIX_V2_V0_9_PLAN.md 状态
docs/PROJECT_CONTEXT.md
docs/DOCUMENTATION_INDEX.md
```

验收门：全部既有 v0.1 项目和 Simple Plan 测试语义不回归；v0.1 Project 可加载并规范输出 v0.2；没有新 runtime dependency；bound/unbound link 均合法且 round-trip；真正非法 link 或非空非法 binding 加载原子失败；30000/1001 + 48 kHz 逻辑边界精确保留。

完成结果：上述 Core v0.2 类型、link 查询/创建、单 Clip linked-member 保护、Project JSON v0.2 writer/v0.1 reader、Python 契约测试和 `tests/vectors/core_v0_2/v0_1` 跨语言向量均已落地；v0.9.2 可以直接消费这些纯领域值，不得回写或重新解释其语义。

### v0.9.2 媒体探测与真实 Asset 导入（已完成）

目标：

- 新建 `movix.media`，复用 optional PyAV 输出纯 `MediaProbe` 并原子导入 Asset。
- 实现全局 index/kind/format ID binding、PTS offset、显式 `CadenceProbeMode` 与正交 display transform 归一化；默认不完整扫描并返回 unknown，只有显式 `FULL_SCAN` 才按实际 PTS 证据声明 constant/variable。
- 提交可再生成真实媒体 fixtures、probe/import 单元/集成测试与 dependency extra。
- 保证每条新导入真实 Stream 都有合法 binding；物理消费者请求 unbound Stream 时返回 `media_binding_missing`，不影响其领域 link。

非目标：Timeline 关联编辑、history、音频播放、Qt 交互或导出。

验收门：单视频、A/V、多流、无音频、offset、rotation 均有明确结果；CFR/VFR fixture 默认均为 unknown，显式完整扫描才得到已证明分类；新导入 Stream 全部 bound；unbound link 领域合法而真实媒体请求明确失败；探测/导入失败不改变 Project；`movix.core` 不导入 PyAV；关键真实媒体测试不能全 skip。

完成结果：`movix.media` 已公开 `CadenceProbeMode`、不可变 `MediaProbe`/stream/diagnostic/error、`probe_local_media()`、`import_probed_asset()` 与 `select_bound_stream()`；`[media]` optional runtime 使用 `av>=16,<18`，并在 PyAV 17.1.0 上通过真实 CFR/VFR/offset/rotation/multistream fixtures。默认探测只读取首 timing/display 证据并保守输出 unknown，FULL_SCAN 才按完整 PTS 分类；导入一次 `add_asset()` 且全部 Stream bound；unbound 选择稳定返回 `media_binding_missing`。契约见 `docs/media/MEDIA_PROBE_IMPORT_V0_1.md`。

### v0.9.3 Core 关联 A/V 原子编辑（已完成）

目标：

- 实现 `move_linked_av`、双向 trim、split/strict merge、delete 与 single-Clip 防破坏错误。
- 所有操作构造一个候选 Timeline 后一次提交。
- 完成 Core/unit/vector 测试，固定 bound/unbound 一致语义、共同 Asset time、连续音频逻辑边界、跨 Track overlap、显式三 ID 与失败原子性。

非目标：editing history、app intent、Qt、媒体解码、音频播放。

验收门：bound/unbound/mixed link 得到相同领域编辑结果；30000/1001 + 48 kHz 边界在 move/trim/split 后保持精确逻辑 Time；每种错误前后规范 Project JSON 完全等价；split/merge 多次往返 ID 和 ranges 稳定；unlinked 单 Clip 回归不变。

完成结果：`TimelineEditor` 已公开 linked move、双向 trim、split、strict merge 和 delete；`LinkedAVSplitIds` 固定右侧 video/audio/link 三 ID，`LinkedAVSplitResult` 返回左右完整 pair。每个成功操作构造完整候选 Track/link/Timeline 后只调用一次 replacement，所有失败保持规范 Project JSON 不变；single-Clip API 继续返回 `linked_edit_required`。Core/unit 与 `movix.linked_av_editing.vector.v0.1` 向量已覆盖 bound/unbound/mixed、跨 Track overlap、source bounds、presentation offset、VFR、严格 merge、显式/自动 ID 和 `30000/1001 + 48 kHz` 精确逻辑 Time；未引入物理 sample 量化或媒体依赖。

### v0.9.4 editing/app undo/redo 与最小桌面产品接入验收（已完成并最终验收）

目标：

- 实现 `LinkedAVSnapshot` 与五类 command、局部冲突、cursor/redo/保存基线。
- app 由任一成员 Clip intent 解析 link，做关联 trim clamp、ViewModel/preview 刷新。
- Qt 正式产品 UI 提供测试包络内的最小本地 create/open/import bootstrap，在 Session 创建前调用 media/app 完成真实 Asset 与 pair 构建并成功保存规范 v0.2 基线；不建立 Asset import history，不把未保存导入误报为 clean。
- Qt adapter 按 binding 选择多视频物理流并应用 transform；unbound link 继续可编辑，但真实预览返回 `media_binding_missing`；Scene 只发 intent，完成最小 link 反馈与桌面产品阶段 smoke。

非目标：Asset import history、完整工程/资产管理 UX、音频播放与波形（v0.10）、导出（v0.11）、发布打包（v0.12）、detach 或专业桌面 NLE 扩张。

验收门：Core/editing/app/Qt/真实媒体全量自动测试通过；最小本地 bootstrap 能原子导入测试素材、建立 pair、成功保存后才创建 clean Session，任一步失败/取消都不创建活动 Session；bound/unbound history 语义一致，unbound 真实预览明确返回 `media_binding_missing`；报告 PySide6/PyAV skip；真实窗口逐项 smoke 通过后才把 v0.9 标记完成。v0.9 完成只代表桌面产品的导入/关联编辑基础完成，不代表 A/V 预览、MP4 导出或第一代产品闭环完成。

完成结果：`movix.editing` 已公开 `LinkedAVSnapshot`/placed/link snapshots 与五类 linked command；任一成员的 move/双向 trim/delete/split 只记录一个 entry，局部冲突、保存基线、无关变化和固定 split 三 ID 均有契约测试。`movix.app.bootstrap` 在 Session 前以默认 `CadenceProbeMode.NONE` 完成 probe/import/显式流选择/pair 构建，并用目标目录临时文件加原子 replace 首次保存；取消、写入失败、replace 失败和选择失败不暴露 Session、不覆盖旧工程。PreviewRequest 已携带 binding/transform，Qt adapter 严格选择全局物理流并应用显示变换；Scene 只消费 ViewModel link 投影并发送纯 intent。bound/unbound v0.2 sample Projects 已提交。全量自动测试基线为 486 passed、0 skipped，PySide6/PyAV 均实际执行；正式 Qt 入口已成功完成真实 bootstrap 并启动两个 sample，用户已确认 bound/unbound 真实 Qt 窗口人工 smoke 全部通过。v0.9.4 与 v0.9 最终验收完成；当前下一步是进入 v0.10 带声音 A/V 同步预览的独立设计，尚未授权实现。

## 16. 每个子任务可复制提示词

### 16.1 v0.9.1 提示词

```text
请为 Movix v2 实现 v0.9.1“领域契约、物理流绑定与 Project JSON 演进”。

目标：严格按 docs/architecture/MOVIX_V2_V0_9_PLAN.md 第 4、5、7、10、12 节，建立 Core v0.2 的 ContainerStreamBinding、presentation_offset、VideoFrameRateMode、VideoDisplayTransform、AVClipLink 与查询/创建 API；把音频 source_range 改为连续精确的逻辑媒体时间；实现 Project JSON v0.2 规范输出和 v0.1 一向迁移。

非目标：不做 PyAV/真实文件探测，不增加 runtime dependency，不做关联 move/trim/split/delete，不做 editing/app/Qt、音频播放、导出、AI、移动端、服务端、上传、云工程或 FFI/RPC；不修改已完成的 v0.8 历史计划；不修改 Simple Plan v0.1 语义。

当前阶段与前置成果：v0.1-v0.8 已完成，v0.9 只有设计；只有战略总对话已明确确认 desktop-first 路线和本文三项契约修订、且 PROJECT_CONTEXT 不再标记“待确认”时才可启动本提示词。先读 docs/PROJECT_CONTEXT.md、产品文档、可移植性策略、MOVIX_V2_V0_9_PLAN.md、两份现有 Core v0.1 契约、PROJECT_JSON_V0_1.md、SIMPLE_PLAN_JSON_V0_1.md，以及 models.py、_project_json.py、editor.py、相关 tests。开始前用 rg 搜索 binding/link/stream/time/metadata/API，复用现有校验、导出和测试 helper。

模块边界与不变量：Core 只保存纯领域值，不包含 PyAV/container/Path/Qt；即使 Qt 已是正式桌面产品 UI，也不得为桌面便利改变平台无关契约。Core stream ID 绝不等于或解析为物理 index；AVClipLink 是 Timeline 关系实体且不使用 metadata，其合法性只验证 same Asset、成员角色、相同 Timeline range 和相同共同 Asset presentation range，不要求 binding；presentation_offset 是可存在于 unbound Stream 的纯领域时间；非空 binding 仍须自身合法。CadenceProbeMode 只属于未来 movix.media，Core 只保存显式 VideoFrameRateMode，不扫描或猜 frame rate。AudioClip source_range 保持连续精确逻辑 Time，sample_rate 不得拒绝边界，link/edit/JSON 不做物理 sample 舍入；旧 v0.1 JSON 不推断 binding/link；所有失败 Project 原子不变。

预期交付：实现与 movix.core.__init__ 公开导出；新增 Core v0.2 领域/API 契约和 PROJECT_JSON_V0_2.md；v0.1 migration/v0.2 round-trip/Core 契约测试，覆盖 bound/unbound/mixed link 与 30000/1001 + 48 kHz 逻辑 Time 精确保留且不断言物理 sample；更新 v0.9 状态、PROJECT_CONTEXT 与 DOCUMENTATION_INDEX。允许开始实现代码和测试。

验收：安装声明的 dev dependency 后运行全量 python -m pytest 和 git diff --check；报告公开行为、迁移结果、测试数与风险。无需 Qt smoke。不要提交 Git，除非用户明确要求。完成后把结论、未决问题和阶段状态回流战略总对话。
```

### 16.2 v0.9.2 提示词

```text
请为 Movix v2 实现 v0.9.2“媒体探测与真实 Asset 导入”。

目标：在 v0.9.1 已完成的前提下，严格按 v0.9 计划第 3、5、6、12、13 节新建 movix.media，为第一代桌面产品提供独立于 Qt 的本地媒体导入边界；复用 PyAV 把本地媒体探测为纯 MediaProbe，按全局 container index 为每条新导入真实 Stream 建立合法 binding，归一化 PTS presentation_offset、显式 CadenceProbeMode 和正交 display transform，再通过 Core API 原子导入 Asset。提交可再生成的真实 A/V、多流、无音频、VFR、offset、rotation fixtures。

非目标：不做关联编辑/history/app/Qt 交互，不播放音频、不画波形、不导出/编码，不做服务端、上传、云工程、代理/资产库/relink/content dedup，不把 PyAV/Path/container 对象放进 Core，不修改 Simple Plan v0.1 或 v0.8 历史计划。

当前阶段与前置成果：先确认 v0.9.1 的 Core v0.2、Project JSON v0.2 与测试全部通过。优先读 docs/PROJECT_CONTEXT.md、MOVIX_V2_V0_9_PLAN.md、新 Core/JSON v0.2 契约、pyproject.toml、现有 ui/qt/real_media.py 和 media fixture 生成脚本。先搜索现有 URI、PyAV、PTS、frame_rate、rotation 和错误能力。

依赖边界：先再次核对 PyAV 官方 API 与当前锁定版本；说明成熟候选、选择理由、optional runtime 分类和 Core 污染边界。新增 media extra，保留当前 desktop-preview 独立安装；该 extra 名称不代表 Qt 仍 reference-only，正式捆绑留给 v0.12。probe 返回不可变纯数据且只读文件，不能依赖 Qt 或桌面 Scene；import 先构造全部 Stream 再一次 add_asset；多个 A/V 流全部保留且不自动选第一条。CadenceProbeMode.NONE 为默认且不得完整扫描，必须输出 unknown/frame_rate=None；只有调用方显式 FULL_SCAN 且实际完整 PTS 证据充分时才输出 constant，实际观察到不同有效 delta 时才输出 variable；average/base/guessed rate 只进 diagnostic。新导入真实 Stream 不得降级为 unbound；物理消费者遇到既有 unbound Stream 返回 media_binding_missing，但 Core link 仍合法。probe/import 不按 sample_rate 量化音频逻辑时间；任何失败 Project 不变。

预期交付：movix.media 公共 API/导出，包括 CadenceProbeMode 与 MediaError；依赖声明；probe/import tests，覆盖默认 unknown、显式完整扫描、所有新导入 Stream bound，以及 unbound link 领域合法但真实媒体请求 media_binding_missing；语言无关 normalized-probe vectors；小型 CC0 fixture、生成说明和 SHA-256；阶段文档状态更新。允许实现代码、测试、fixture 和已论证 optional dependency。

验收：运行 media 定向测试和全量 python -m pytest；关键真实媒体测试不能全部 skip；运行 git diff --check。报告 PyAV 版本、fixtures、测试数、未覆盖 codec/平台风险。无需 Qt 手动 smoke。不要提交 Git，除非用户明确要求。完成后回流战略总对话。
```

### 16.3 v0.9.3 提示词

```text
请为 Movix v2 实现 v0.9.3“Core 关联 A/V 原子编辑”。

目标：在 v0.9.1/0.9.2 完成后，严格按 v0.9 计划第 7、8、12、13 节实现 linked A/V move、trim_start、trim_end、split、strict merge 和 delete；关联成员跨 video/audio Track 先完整验证，再用一个候选 Timeline 一次提交；single-Clip API 对 linked member 返回 linked_edit_required。

非目标：不做 editing history/app/Qt，不做媒体 probe 变更、音频播放、波形、导出、移动端、服务端、detach/unlink、通用 ClipGroup、通用 transaction/batch、ripple 或完整 NLE。

当前阶段与前置成果：先读 docs/PROJECT_CONTEXT.md、MOVIX_V2_V0_9_PLAN.md、新 Core v0.2 领域/API与 Project JSON v0.2 契约、editor.py/models.py、现有 split/merge/delete 契约测试和 tests/core/support.py。开始前用 rg 搜索相近 API/helper，复用 Track 构造、范围推导、错误和 ID 校验，不重复实现第二套时间模型。

模块边界与不变量：Core 是工程真相，当前 Qt 正式桌面 UI 和未来移动 UI 都只能消费同一 API；两成员 same Asset、角色、完全相同 Timeline range 与共同 Asset presentation range 必须一直成立，binding 可以两侧存在、缺失或混合且不影响 link/edit 合法性；presentation_offset 即使 unbound 也照常参与比较。Core linked edit 把 constant/variable/unknown 当既有 Stream 领域状态，不触发 cadence scan，也不从 average rate 推断。move/trim/split/delete 不能顺序调用两个单 Clip 公共操作；AudioClip source_range、split 边界和 Core 操作结果保持精确逻辑 Time，不根据 sample_rate 舍入；split 左侧保留 video/audio/link 三 ID，右侧三 ID 可显式传入；strict merge 不是通用 merge；任一错误前后 Project.to_dict() 完全等价。

预期交付：公开结果/ID/API与 __init__ 导出；Core v0.2 契约同步；Core/unit/语言无关 linked_av_editing vectors；成功、错误优先级、跨 Track overlap、offset、VFR、bound/unbound/mixed link、30000/1001 + 48 kHz 精确逻辑 Time、三 ID、原子失败和 unlinked 回归测试。30000/1001 + 48 kHz 测试不得断言“分数物理 sample”。允许实现代码和测试。

验收：运行 Core/vector 定向测试与全量 python -m pytest，再运行 git diff --check；报告公开行为、测试数和未覆盖风险。无需 Qt smoke。不要提交 Git，除非用户明确要求。完成后回流战略总对话。
```

### 16.4 v0.9.4 提示词

```text
请为 Movix v2 实现 v0.9.4“关联 A/V editing/app undo/redo 与最小桌面产品接入验收”。

目标：在 v0.9.1-v0.9.3 完成后，严格按 v0.9 计划第 9、13、14 节实现 LinkedAVSnapshot、move/双向 trim/delete/split commands、局部冲突、cursor/redo/saved_cursor；app 让选中任一成员的纯数据 intent 作用于同一 link并做双 Track/双 Stream trim clamp；Qt 作为第一代正式桌面产品 UI，增加测试包络内的本地 create/open/import bootstrap，在 Session 创建前完成 Asset/pair 构建并成功保存规范 v0.2 基线；真实 adapter 按 binding 选择多视频物理流并应用 display transform，unbound 时返回 media_binding_missing 但仍允许领域关联编辑，完成最小 link 反馈和真实 smoke。

非目标：不把 Asset import 纳入活跃 Timeline history，不做完整工程/资产管理 UX；不播放音频、不画波形、不做 A/V clock/混音（留给 v0.10），不导出（留给 v0.11），不做发布打包（留给 v0.12）；不做 detach、通用 group selection、专业桌面 NLE、移动端、服务端、上传或云工程；Scene 不查询 Project、link、source range、binding 或 partner Track，也不分配 split ID。

当前阶段与前置成果：先确认前三个子版本全量测试通过。阅读 docs/PROJECT_CONTEXT.md、产品文档、可移植性策略、MOVIX_V2_V0_9_PLAN.md、v0.7/v0.8 计划、新 Core/JSON 契约，以及 editing/session.py、commands.py、_snapshots.py、app、ViewModel、Qt Scene/real_media 和现有测试。先搜索现有 project open/save、snapshot/history、preview generation、trim clamp、intent 和本地 URI 能力。

不变量：Qt 已是正式产品 UI，但 QGraphicsItem、ViewModel、decoder、播放器状态和窗口状态仍不是工程真相；最小 bootstrap 默认使用 CadenceProbeMode.NONE，不得把全片扫描藏在普通导入中，只有显式产品入口才可请求 FULL_SCAN。bootstrap 在 Session 前构造候选 Project，只有保存成功才创建 cursor/saved baseline 0 的 clean Session，失败/取消丢弃候选且不覆盖既有工程。一个关联用户动作只产生一个 HistoryEntry；回放前只比较参与 link/Clip/Track，外部无关 Clip 不直接冲突；binding 缺失不构成 link/history conflict，bound 与 unbound pair 得到相同领域编辑结果；Core 拒绝和 history_conflict 都不得改变 Project、entries、cursor、saved_cursor；音频 source range 在 snapshot/undo/redo/save 中保持精确逻辑 Time，不持久化物理 sample 量化；split redo 永远复用三个右侧 ID；保存成功后才 mark_saved；每次成功或拒绝都从最新 Project 重建 ViewModel 并刷新 preview；Qt 只发 clip_id + Time/target Track intent，媒体 adapter 不按唯一流回退。

预期交付：editing/app/ViewModel/Qt 最小正式产品路径与公开导出；本地 create/open/import/save-baseline bootstrap；binding-aware 真实 adapter；自动测试，覆盖原子导入、save/cancel/failure 与 clean baseline、unbound link 领域合法且真实媒体请求明确失败；bound 与 unbound linked v0.2 desktop sample Project fixture；阶段/Context/索引状态更新。允许实现代码、测试和最小 Qt 桌面产品接入，不增加音频输出依赖。

验收：运行 editing/app/Qt/真实媒体定向测试和全量 python -m pytest，报告 PySide6/PyAV 是否缺失及所有 skip；运行 git diff --check；必须通过正式 Qt 路径完成本地 bootstrap，并用 python examples\timeline_viewer.py tests\fixtures\media\linked_av_project.movix.json 做 bound 工程真实窗口 smoke，逐项检查绑定流、旋转、move/trim/delete/split、undo/redo、保存重开、媒体离线与 traceback；再用 unbound linked desktop sample Project 检查 link/edit/history 仍合法且真实预览明确显示 media_binding_missing、不回退唯一流。任一 smoke 未通过不得标记 v0.9 完成。交付必须明确 v0.10 A/V 音频预览、v0.11 MP4 导出和 v0.12 产品化仍未完成，不得把 v0.9 误报为完整桌面产品闭环。不要提交 Git，除非用户明确要求。完成后把结论、未决问题和阶段状态回流战略总对话。
```

## 17. 文档同步与 ADR 边界

本次设计只修改：

```text
docs/product/MOVIX_V2_PRODUCT.md
docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md
docs/architecture/MOVIX_V2_V0_9_PLAN.md
docs/PROJECT_CONTEXT.md
docs/DOCUMENTATION_INDEX.md
```

本次必须修改产品文档和可移植性策略，因为 mobile-first、Qt reference-only、停止扩张 Qt 与优先移动/服务适配顺序已被 desktop-first 第一代正式产品路线替代。Core 工程真相、平台无关契约、非专业 NLE、未来移动可迁移边界和 v0.9 三项战略契约保持不变。不修改 v0.8 历史计划，只在当前文档中显式标注其旧路线结论已被替代。

实施时必须同步：

- Core v0.2 领域语义 → 新 `docs/core/TIMELINE_CORE_V0_2.md`。
- Python API → 新 `docs/core/TIMELINE_CORE_PYTHON_API_V0_2.md`。
- 保存/迁移 → 新 `docs/formats/PROJECT_JSON_V0_2.md`。
- 当前阶段状态 → 本计划、`PROJECT_CONTEXT.md` 与索引。
- Simple Plan v0.1 保持原文；只有未来真正设计 Plan v0.2 才新建格式文档。
- v0.10/v0.11/v0.12 只有进入各自设计任务时才补充具体契约或阶段计划；本文的路线表不授权提前实现音频播放、exporter 或发布打包。

本阶段的 `movix.media` 边界和 Project/Core 新契约由本计划与后续契约文档固定。Qt 成为第一代产品 UI 是产品顺序调整，仍沿用现有依赖边界；PyAV 仍是 optional、可替换实现，没有形成不可逆跨平台媒体栈决定，因此当前不单建 ADR。若以后固定生产 backend、移动共享 Core、服务协议、relink identity 或改变 Core/media 依赖方向，再建立 ADR。

## 18. 风险、明确边界与缓解

| 风险 | 影响 | 缓解/边界 |
| --- | --- | --- |
| 同一路径文件被替换但 stream table 恰好相同 | index/kind/id 校验仍可能选择另一内容 | v0.9 明确保证同一容器内容；不静默扫描替代流；未来另设 content fingerprint/relink |
| 默认不扫描 cadence 导致多数导入视频 frame rate 为 unknown | 无法提供整数 source frame，调用方可能想信任 header 猜测 | `CadenceProbeMode.NONE` 明确保守；average/base/guessed rate 只进 diagnostic；需要证明时由调用方显式请求 `FULL_SCAN` |
| 显式完整 cadence scan 成本高或中途失败 | opt-in 导入延迟，且仍可能无法分类 | 只在调用方明确请求时于工作线程执行；证据不足仍写 unknown，不猜 CFR/VFR；生产级进度/取消后续设计 |
| PyAV/FFmpeg 对 rotation side data 暴露随版本变化 | 部分平台无法忠实归一化 | 锁定 optional 版本范围、真实 fixture、matrix/tag 冲突诊断；无法表示时显式失败 |
| 连续音频逻辑边界可能位于两个物理 samples 之间，而 v0.9 尚无 audio resolver | sample 选择、边缘裁剪与重采样结果尚未固定 | Project/history/link 只保留精确逻辑半开时间；v0.9 不承诺 sample-exact 播放/导出；后续 resolver/renderer 必须另定确定规则且不回写量化值 |
| 多音轨“原声”选择有业务歧义 | 自动选错语言/声道 | 全部导入，link 创建要求显式 stream ID；disposition/title 只作为 UI 建议 |
| 实现者把 link 合法性重新耦合到 binding | 虚拟/手工/v0.1 迁移工程无法表达领域 A/V 关系 | bound/unbound/mixed Core 契约测试；`invalid_av_link` 不含 binding presence；物理消费者单独返回 `media_binding_missing` |
| legacy v0.1 没有 binding | 领域 link 可合法，但预览/导出无法确定物理流 | 即使唯一物理流也明确 `media_binding_missing`；不猜测、不回退；未来显式 re-probe/rebind，领域编辑与保存不受影响 |
| 多 Track 原子操作被实现为顺序调用 | 留下半完成 Project | 专用 Core aggregate API、候选 Timeline 单次 replacement、失败前后规范 JSON 对比测试 |
| history 保存完整 Project/Track | 无关变化导致冲突、耦合 Python 对象 | 只保存 relation + participating placed Clip snapshots；Core 负责最后结构校验 |
| Qt 成为正式产品 UI 后吸收领域规则 | Scene/ViewModel 成为第二份工程真相，未来移动无法复用 | Qt 可以扩展产品 UX，但只投影 link、发 intent；所有 source/partner/binding/atomic 规则放在 Core/app/media，并以契约测试固定 |
| Asset import 不在 Timeline history | 未保存导入被误报为 clean，或活跃 Session dirty 失真 | v0.9 bootstrap 在 Session 前构造并成功保存完整基线；失败/取消丢弃候选且不创建 Session；未来先设计 Project-level history 再开放活跃 Session 资产变更 |
| v0.9 被误报为完整桌面产品 | 用户期待带声音预览和 MP4 导出，但本阶段没有 | 状态、UI 和交付明确 v0.9 只完成导入/关联编辑基础；v0.10、v0.11、v0.12 分别承担 A/V 预览、导出和产品化 |
| 正式桌面分发仍依赖 optional PySide6/PyAV/FFmpeg | 开发环境通过但用户安装不可用 | v0.9 保留当前 optional 测试边界；v0.12 必须设计捆绑、许可审计、安装、升级和平台 smoke，不在 v0.9 临时决定 |

## 19. 阶段验收总表

v0.9 只有同时满足以下条件才可标记完成：

1. 真实本地单流/多流/offset/rotation 媒体可被 optional PyAV 探测为纯数据并原子导入合法 Asset，且每条新导入真实 Stream 都有合法 binding。
2. cadence 默认模式不完整扫描且规范输出 unknown/`frame_rate=None`；只有显式 `FULL_SCAN` 与充分 presentation PTS 证据才写 constant，实际不同有效 delta 才写 variable，header rate 只进 diagnostic。
3. Core Stream ID 与物理 binding 明确分离；保存/重开/多流预览始终按全局 index + kind + optional format ID 选择，缺失返回 `media_binding_missing`，任何失败都不回退。
4. Project JSON v0.2 契约、v0.1 一向迁移和规范 round-trip 有测试证据；旧工程不推断 binding/link。
5. `AVClipLink` 的角色、same Asset、Timeline range 和共同 Asset presentation range 全部由 Core 校验；binding presence 明确不参与合法性，bound/unbound/mixed 均有正向测试。
6. AudioClip `source_range` 是连续精确逻辑时间；`sample_rate` 不拒绝边界，30000/1001 + 48 kHz 的 link/edit/history/JSON 往返不量化，也不声称 sample-exact 物理结果。
7. 关联 move/双向 trim/split/delete 每次只进行一个 Core 提交；所有失败 Project 原子不变。
8. split 左侧三 ID 保留、右侧三 ID 可显式重放；strict merge 能原子 undo，不能泛化为任意 merge。
9. editing 每次关联操作一个 entry；局部冲突、cursor、redo、`saved_cursor`、dirty 和保存失败语义全部有证据。
10. Simple Plan v0.1 语义未变；compiler 不探测、不猜 binding/link。
11. Core/compiler/editing 不依赖 PyAV/Qt；media/UI 对象不进入 Project/history。
12. Qt 作为正式桌面产品 UI 具备 v0.9 测试包络内的本地 create/open/import bootstrap、binding-aware 静音视频预览和关联编辑入口；QGraphicsItem、ViewModel、decoder 与窗口状态不成为工程真相。
13. 文档和产品状态明确 v0.10 才做带声音 A/V 同步预览、v0.11 才做最小 MP4 导出、v0.12 才做完整主路径 UX/错误恢复/发布打包；v0.9 完成不冒充第一代产品闭环完成。
14. 全量自动测试通过，关键媒体/Qt 测试没有被全部 skip；真实 Qt 桌面产品阶段 smoke 按第 14.3 节通过。

阶段验收表中 1–14 项均已满足：全量自动测试基线为 486 passed、0 skipped，PySide6/PyAV 均实际执行；正式 Qt 路径启动通过，用户已确认第 14.3 节 bound/unbound 真实窗口人工交互全部通过。v0.9.4 与 v0.9 最终验收完成。该结论只代表真实素材导入与关联 A/V 编辑基础完成，不代表带声音预览、MP4 导出或第一代桌面产品闭环完成。
