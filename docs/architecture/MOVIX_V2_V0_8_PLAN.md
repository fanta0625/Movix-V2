# Movix v2 v0.8 平台无关媒体时间解析与桌面参考预览计划

## 文档状态

- 状态：v0.8.1 Core 媒体时间解析、v0.8.2 App 协调/无媒体 Qt 预览壳与 v0.8.3 真实媒体桌面参考预览均已实施并通过自动测试；最终裁剪回归等待用户真实鼠标复测，通过后关闭 v0.8 并进入 AI/concierge 首稿价值战略门。
- 前置成果：v0.1 至 v0.7 已完成；Project JSON、精确时间、基础编辑、平台无关 undo/redo 与 Qt Timeline 参考编辑闭环均已验收。
- 已确认战略：Movix 是 mobile-first、not mobile-only；普通手机创作者是第二阶段唯一首要用户；Python Core 继续作为领域参考实现和未来服务端基础；Qt 只用于契约验证、诊断、真实媒体预览与 AI 首稿验证。
- 本阶段定位：建立 Timeline Time 到视频 Clip、AssetStream、source time、gap 与边界结果的确定性领域契约，并以桌面 Qt 证明平台消费者可以驱动真实媒体参考预览。
- 真实来源：本计划已固定 v0.8 的实施边界；实际公共行为仍须在实现时同步写入 Core 领域规格、Python API 契约与契约测试。本计划不替代长期契约。

## 1. 目标、非目标与用户可验证闭环

### 1.1 目标

1. 用精确 `Time` 将 Timeline 绝对时间解析为确定的视频内容、隐式 gap 或 Timeline 外部结果。
2. 命中视频时，确定 Track、Clip、Asset、AssetStream、逻辑 source time、conform 后实际请求的 sample time，以及可确定时的整数源帧号。
3. 复用既有半开区间、Track 顺序、视频覆盖、`source_range`、`timeline_range`、`FrameRate` 与 `ConformPolicy`，不建立第二套时间语义。
4. 将领域解析与媒体文件访问、解码、播放时钟、缓冲和画面呈现隔离。
5. 抽取语言无关 JSON 测试向量，使未来 Python 服务端、移动客户端或其他语言实现可以验证同一结果。
6. 建立最小 Qt 桌面参考预览，验证 Project JSON 中多个真实视频 Clip、gap、裁剪边界和多视频 Track 覆盖。
7. 保持 Core 是工程真相；预览失败、seek 或播放状态不得修改 Project 或 history。

### 1.2 非目标

- 不实现生产级完整播放器、导出、编码、代理或渲染管线。
- 不实现音频播放、音频混合、字幕渲染、特效、转场、调色、透明度或多层画面合成。
- 不实现专业播放控制、J/K/L、循环区间、逐帧审片、多窗口、监看设备或完整媒体管理。
- 不启动 iOS、Android、Rust、共享原生 Core 或跨平台 UI 框架选型。
- 不创建预防性 FFI、RPC、服务协议或通用媒体后端抽象。
- 不修改 Simple Plan JSON v0.1，不设计 AI Prompt、自动选材或推理协议。
- 不新增 Gap、Playhead、PreviewState 或解码器对象到 Project JSON。
- 不让 Qt、QGraphicsItem、播放器对象、媒体缓存或像素坐标成为工程真相。
- 不把桌面 Qt 扩张为完整 NLE；桌面验证完成后进入 AI/concierge 首稿价值战略门，不自动授权移动端工程。

### 1.3 用户可验证闭环

```text
包含真实视频 URI 的合法 Project JSON
                 ↓
      Qt 桌面参考工具加载 Project
                 ↓
   用户 play / pause / seek 到 Timeline Time
                 ↓
 Core 解析 content / gap / outside_timeline
                 ↓
 Qt 私有媒体适配器显示正确源视频帧或 gap 占位
                 ↓
跨 Clip、裁剪边界和多 Track 覆盖仍与 Timeline 一致
```

阶段完成的用户可观察结果：用户能在桌面参考工具中加载一份由现有 Compiler 或代码生成的 AI 首稿等价 Project，静音预览多个视频 Clip，seek 到已知位置，观察 gap 与切点正确，并确认编辑、undo 或 redo 后预览读取的是最新 Project。它验证“AI 首稿可以被可靠预览”，不承诺产品级观看体验或最终成片导出。

## 2. v0.8 实施前的已有能力与缺口

### 2.1 必须复用的现有能力

- `Time`：精确有理数；拒绝 float。
- `FrameRate`：精确帧率、帧时长与对齐检查。
- `TimeRange.contains()`：左闭右开 `[start, end)` 命中。
- `Project.get_timeline()`、`Project.get_asset()`、`Asset.get_stream()`：稳定 ID 查询与 `entity_not_found`。
- `Track.items`：按 `(timeline_range.start, item.id)` 确定排序，同 Track 不重叠。
- `MediaClip.timeline_range` / `source_range`：当前为 1x 等时长映射。
- `ConformPolicy.NONE` / `NEAREST_FRAME`：既有无变速和最近帧语义。
- 视频 Track 顺序：列表中位置靠后的 Track 覆盖靠前 Track。
- 既有 `ErrorCode`：`invalid_time`、`entity_not_found`、`frame_misaligned`、`unsupported_conform`、`unsupported_operation` 等。
- `tests/core/support.py` 中的 `make_scenario()`、`expect_core_error()` 和 `item_state()` 测试基础。

### 2.2 v0.8 实施前不存在的能力

- 没有 media time resolver、playhead、preview 或 playback 公共 API。
- 没有区分 content、gap 与 Timeline 外部的公共结果类型。
- 没有把逻辑 source time 转换为 conform 后 sample time 和可选源帧号的可调用实现。
- 没有语言无关媒体时间 JSON 测试向量。
- 没有媒体探测、解码、seek、播放时钟或 Qt 视频表面。
- 现有 `pixel_x_to_time()` 只负责 UI 像素到 Timeline 帧的输入换算，不是媒体时间解析，不能代替本阶段契约。

因此需要新增明确的只读结果类型和查询 API；现有 `Timeline.get_item()`、`TimeRange.contains()` 或 ViewModel 都只能完成局部查询，无法表达 Project 级 AssetStream 解析、多 Track 命中、gap、边界和 conform 后 sample time。

## 3. 推荐架构与依赖方向

### 3.1 推荐方案

将平台无关解析放入 `movix.core`，建议内部文件名为 `media_time.py`，并通过 `movix.core.__init__` 明确导出公共结果类型与函数。

```text
Project / Timeline / Track / MediaClip / AssetStream
                      ↓
       movix.core media-time resolver
       （纯只读、精确时间、无媒体 I/O）
                      ↓
          movix.app preview coordinator
       （持有 Project、接收 Timeline Time）
                      ↓
      平台无关 Resolution / PreviewRequest
                      ↓
       movix.ui.qt reference preview controller
                      ↓
        Qt 私有 media adapter / decoder
```

依赖规则：

- `movix.core` 解析器只依赖 Core 现有值对象和模型；不得依赖 app、ui、Qt、文件系统、解码库或服务端框架。
- `movix.app` 可以依赖 Core 解析结果并持有当前 Project；它不解码媒体，也不把播放状态写入 history。
- `movix.ui.viewmodel` 不承担 source time 解析；时间轴像素布局与媒体解析保持独立。
- `movix.ui.qt` 只提交 `Time`、消费不可变解析结果或预览请求，并维护瞬时 playhead、play/pause、加载和错误显示状态。
- Qt 私有媒体适配器可以依赖后续评估的成熟媒体库，但该依赖不得进入 `movix.core`、`movix.editing` 或 `movix.compiler`。
- 未来服务端可直接复用 Python Core 解析器；未来移动实现复用契约和测试向量，不复用 Qt 或桌面媒体代码。

### 3.2 为什么属于 Core

解析结果完全由 Project、Track 顺序、Clip 范围、AssetStream 和 conform 决定，且现有 Core 规格已经定义这些语义。若把它放到 app、Qt 或媒体后端，不同消费者会重复实现半开区间、覆盖和最近帧规则，形成多份工程语义。

Core 在 v0.8 仍不读取媒体文件、不创建播放器、不保证解码成功；它只回答“在这个 Timeline Time，领域上应请求什么”。这与 Core 的工程真相职责一致，不等于把播放管线放进 Core。

### 3.3 备选方案与不选原因

| 方案 | 优点 | 问题 | 结论 |
| --- | --- | --- | --- |
| 新建顶级 `movix.media` 领域模块 | 表面上保持 Core 的“无播放”形象 | 解析仍依赖并重述 Core 的 Track、Clip、conform 语义；在只有一个消费者前新增边界 | 暂不选；出现多个稳定媒体能力后再评估 |
| 放入 `movix.app` | 接近当前 Project 组装点 | 服务端、测试和未来原生实现会把领域规则误当应用协调逻辑；Core 契约不完整 | 不选 |
| 直接在 Qt / decoder 中计算 | 实现最快 | Qt 成为 source time 语义来源，无法复用、难以契约测试 | 禁止 |
| 只返回最上层可见 Clip | API 最小 | 丢失同时命中的 Track 信息，不利于诊断和未来契约验证 | 不推荐；返回全部命中层并显式指出可见层 |

## 4. 拟新增公共结果类型与 API

以下名称和签名已经确认，实施时须在两份 Core 契约文档中固定。它们是纯值结果，不进入 Project JSON。

```python
@dataclass(frozen=True, slots=True)
class ResolvedVideoLayer:
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy


@dataclass(frozen=True, slots=True)
class ResolvedVideoContent:
    timeline_id: EntityId
    timeline_time: Time
    layers: tuple[ResolvedVideoLayer, ...]  # bottom -> top，非空

    @property
    def visible(self) -> ResolvedVideoLayer: ...  # layers[-1]


@dataclass(frozen=True, slots=True)
class ResolvedVideoGap:
    timeline_id: EntityId
    timeline_time: Time


@dataclass(frozen=True, slots=True)
class ResolvedVideoOutsideTimeline:
    timeline_id: EntityId
    timeline_time: Time
    timeline_duration: Time


VideoTimeResolution = (
    ResolvedVideoContent
    | ResolvedVideoGap
    | ResolvedVideoOutsideTimeline
)


def resolve_video_at(
    project: Project,
    timeline_id: EntityId,
    at: Time,
) -> VideoTimeResolution: ...
```

设计约束：

- API 必须显式接收 `timeline_id`，不得隐式回退到 main Timeline。
- 结果只保存 ID、`Time`、可选整数帧号和枚举，不保存 Core 实体引用、Qt 对象、decoder handle、纹理、像素或 callback。
- `layers` 保持 Timeline 中 video Track 的原顺序；不保存可漂移的 `track_index`。
- `visible` 只表达当前 v0.1 的“后轨完全覆盖前轨”，不执行合成。
- 结果类型必须由 `movix.core` 公共入口导出；调用方不依赖内部文件路径。
- 不新增 resolver class、缓存、事件总线或可变 session；单次纯函数已足够。

## 5. 确定性媒体时间解析契约

### 5.1 查询校验与 Timeline 边界

解析顺序固定为：

1. `project` 必须是 `Project`，`timeline_id` 使用既有 ID 校验和 `get_timeline()` 查询。
2. `at` 必须是 `Time` 且 `at >= Time.zero()`；负时间或错误类型返回 `invalid_time`。
3. Timeline 的有效范围是 `[Time.zero(), timeline.duration)`。Project 没有独立的全局播放时长。
4. 空 Timeline 在 `at == 0` 返回 `ResolvedVideoOutsideTimeline`。
5. `at == timeline.duration` 或更晚返回 `ResolvedVideoOutsideTimeline`，不返回 gap，也不自动钳制到最后一帧。
6. 只有位于 Timeline 有效范围内的查询才要求对齐 `timeline.edit_rate`；未对齐返回既有 `frame_misaligned`，resolver 不负责四舍五入。

UI 可以在输入边界把触摸或像素位置显式换算到最近 Timeline 帧，但 resolver 只接受换算后的精确 `Time`。这防止桌面和移动端各自采用隐式舍入。

### 5.2 单 Track 命中与边界

- 只扫描 `TrackKind.VIDEO`；audio 和 subtitle Track 在 v0.8 中不参与结果。
- 同一 video Track 由于既有不重叠不变量，任一 `at` 最多命中一个 Clip。
- 命中必须调用等价于 `clip.timeline_range.contains(at)` 的左闭右开判断。
- `at == clip.timeline_range.start` 命中该 Clip。
- `at == clip.timeline_range.end` 不命中该 Clip。
- 同 Track 两个 Clip 首尾相接时，边界时刻只命中右侧 Clip。
- Track 本身没有起止时间或 Gap 实体；未命中只是该 Track 在该时刻为空。
- 如果 `at` 位于 Timeline 有效范围内且所有 video Track 都未命中，返回 `ResolvedVideoGap`。

### 5.3 Timeline Time 到逻辑 source time

对每个命中的 MediaClip：

```text
clip_offset = at - clip.timeline_range.start
source_time = clip.source_range.start + clip_offset
```

由于 `at` 使用半开区间：

```text
0 <= clip_offset < clip.timeline_range.duration
source_range.start <= source_time < source_range.end
```

该公式直接覆盖：

- 插入后的 Clip。
- move 后的 Clip：move 只改变 `timeline_range.start`，不改变 `source_range`。
- trim_start 后的 Clip：两个 start 同步变化，新的 Clip 起点仍映射到新的 `source_range.start`。
- trim_end 后的 Clip：start 不变，end 同步变化。
- split 后的左右 Clip：分割边界右侧 Clip 的 source start 与 Timeline start 同时更新，映射连续。

resolver 不读取编辑历史，也不关心 Clip 是由 AI、Compiler、用户编辑还是 Project JSON 加载得到。

### 5.4 conform、sample time 与源帧选择

`source_time` 是由 Clip 范围得到的逻辑媒体时间，始终存在；`sample_time` 是 conform 后交给媒体后端的实际请求时间，也始终存在；`source_frame` 只有在 Core 能根据已知 source frame rate 确定整数帧号时存在。

`conform=none`：

- `sample_time == source_time`，无论 `VideoStream.frame_rate` 是否已知。
- source frame rate 已知时，复用既有 Core 校验，`source_time` 必须对齐源帧；`source_frame = source_time_seconds * source_frame_rate`，结果是整数。
- source frame rate 未知时，`source_frame=None`，解析仍成功。媒体后端按 `sample_time` 和真实媒体 PTS 定位；它不能改变 Core 给出的逻辑 `source_time`，也不能反推或写回虚构 frame rate。

`conform=nearest_frame`：

1. 继续要求 source frame rate 已知；否则复用既有 `unsupported_conform`，因为当前 Core 本身不允许未知帧率使用 `nearest_frame`。
2. 先计算未量化的逻辑 `source_time`。
3. 将其乘以 source frame rate，选择距离最近的非负整数 `source_frame`。
4. 距离完全相同时选择较早帧，即较小帧号。
5. `sample_time = Time.frames(source_frame, source_frame_rate)`。
6. Stream duration 已知时，候选 `sample_time` 必须满足 `sample_time < stream.duration`；只在实际帧范围内选择最近候选，不请求 duration 位置或更后的帧。
7. 选中的 `sample_time` 允许位于 Clip 的 `source_range` 外不足半个源帧，这是最近帧采样的显式结果，但不得位于已知 Stream 范围外。

第 7 条补全了现有 `nearest_frame` 文档未明确的边界行为，已经确认并须以测试向量固定，不能由具体 decoder 决定。

任何未来新增的 conform 值在 resolver 未实现前返回 `unsupported_conform`。resolver 不从 metadata 推断速度、方向、转场或其他必要语义。

### 5.5 多 Track 同时命中

- resolver 收集所有命中的 video Track，按 Timeline Track 列表从前到后产生 `layers`，即 bottom -> top。
- 当前 Core 已固定“位置靠后的 video Track 覆盖靠前 Track”；因此 `layers[-1]` 是 v0.8 的唯一可见层。
- Qt 参考预览只请求并显示 `visible` 层，不解码被完全覆盖的下层。
- `layers` 仍全部返回，用于诊断、测试和未来消费者明确知道哪些层同时命中。
- resolver 不决定 alpha、blend、transform、transition、color、字幕覆盖或多路合成；当前模型没有这些语义。
- 未来一旦 Core 引入透明度、特效或合成语义，必须提升相应契约并重新评估 `visible`，不能让媒体后端自行发明规则。

### 5.6 缺失、未支持与后端错误

| 情况 | v0.8 行为 |
| --- | --- |
| Timeline 不存在 | 复用 `entity_not_found` |
| 命中 Clip 引用的 Asset / Stream 不存在 | 复用 `entity_not_found`；合法 Project 正常情况下不会出现 |
| video Track 命中非视频 Stream | `track_type_mismatch` 或完整 Project 校验失败，不静默跳过 |
| VideoStream frame_rate 未知且 `conform=none` | 解析成功；`sample_time == source_time`，`source_frame=None` |
| VideoStream frame_rate 未知且要求 `nearest_frame` | 复用既有 `unsupported_conform`；合法 Core Project 正常情况下不会出现 |
| 未支持 conform | `unsupported_conform` |
| 查询时间未对齐 edit rate | `frame_misaligned` |
| 变速、反向播放 | 当前 Core 无法表达；resolver 始终按 1x 正向映射，不读取 metadata 伪语义。未来加入模型前不支持 |
| Asset URI 文件不存在、无权限或 decoder 不支持 | Core 解析仍可成功；由 Qt 私有媒体适配器返回明确 PreviewError，不改写为 gap 或 CoreError |
| 实际媒体流与 Project 声明不一致 | 后端明确报媒体错误；不得静默切换到另一个 stream 或猜测 frame rate |

v0.8 不为文件 I/O 或 decoder 错误新增 Core `ErrorCode`。若 Qt 需要 `PreviewError`，它属于 app/Qt 参考适配层，不能写入 Project JSON，也暂不承诺为未来 RPC 协议。

## 6. 语言无关 JSON 测试向量

### 6.1 建议位置与形状

建议在实现阶段新增：

```text
tests/vectors/media_time/v0_1/*.json
tests/vectors/media_time/README.md
```

向量是跨实现契约 fixture，不是 Project JSON 新版本或服务 wire format。每个文件自包含。以下只展示结构，`project` 必须替换为完整合法的 Project JSON v0.1：

```text
{
  "vector_schema": "movix.media_time.vector.v0.1",
  "name": "adjacent_clip_boundary",
  "project": { ...完整 Project JSON v0.1... },
  "query": {
    "timeline_id": "timeline-main",
    "at": { "value": 25, "timescale": 25 }
  },
  "expected": {
    "kind": "content",
    "timeline_time": { "value": 25, "timescale": 25 },
    "layers": []
  }
}
```

`Time` 和 `FrameRate` 沿用 Project JSON 的精确对象表示；预期错误使用稳定 code、必要 path/details，不比较英文 message。Python 测试适配器加载 Project JSON、调用公共 resolver，再把结果规范化为向量结果；未来其他语言实现执行同一文件。

### 6.2 必须覆盖的向量

1. 单 Clip 的 start、内部帧、最后一个 Timeline 帧与 end。
2. 同 Track 相邻 Clip 的切点只命中右侧。
3. 首 Clip 前、Clip 间、视频结束后但 Timeline 仍由字幕延长的 gap。
4. 空 Timeline、`at == timeline.duration` 与 `at > duration` 的 outside result。
5. 负时间 `invalid_time` 与有效范围内未对齐时间 `frame_misaligned`。
6. move 后 source time 不变；双向 trim 后新边界映射；split 左右边界连续。
7. 兼容的不同 source/edit rate 下 `conform=none` 的整数帧映射。
8. `nearest_frame` 的向下、向上、正好半帧取较早帧与已知 Stream 末端候选限制。
9. nearest frame 位于 `source_range` 边缘外但仍在 Stream 内的明确结果。
10. 多 video Track 同时命中时 layers 顺序和 visible 层。
11. audio/subtitle Track 不参与视频解析。
12. 未知 source frame rate + `conform=none` 成功并返回 `sample_time == source_time`、`source_frame=None`；`nearest_frame` 缺失帧率、缺失引用、错误 stream kind 和未支持 conform 显式失败。
13. Project JSON 保存/加载前后的解析结果等价。
14. resolver 调用前后 `project.to_dict()` 完全等价，证明只读。

## 7. Qt 参考预览边界

### 7.1 Qt 只消费领域结果

建议由 `movix.app` 增加纯 Python 的预览协调边界：它持有当前 Project 和 timeline ID，接收 playhead `Time`，调用 `resolve_video_at()`，并在 content 时将 visible layer 的 asset URI、stream ID、`sample_time` 和可选 `source_frame` 组合成不可变 `PreviewRequest`。

Qt 只持有：

- 当前 playhead `Time`。
- 最近一次 `VideoTimeResolution` / `PreviewRequest`。
- play/pause、加载中、当前 frame 和错误显示等瞬时状态。
- 私有 decoder / video surface 对象。

Qt 不持有可编辑 Project 副本，不修改 Core 集合，不缓存为工程真相。任何编辑、undo 或 redo 后，app 仍从同一个 Project 读取；下一次解析自然反映最新状态。预览状态不进入 history 或 Project JSON。

### 7.2 最小范围

- 在现有桌面参考工具中显示一个视频预览区域和一条 playhead。
- 支持最小 play、pause、点击/拖动 seek；seek 必须显式对齐 Timeline edit rate。
- 静音显示当前 visible video layer 的帧。
- content 切换时切换 Asset/Stream；gap 显示固定占位或黑场；outside 停止在结束状态。
- 显示可诊断的 timeline time、clip ID、asset/stream ID、source time、sample time、可选 source frame 和错误。
- Project 编辑、undo/redo 后重新解析，不保留陈旧 Clip 引用。
- 媒体不可用时保留 Timeline 与 Project，可继续 seek 或编辑，并显示明确错误。

### 7.3 禁止扩张

- 不加入音量、音轨、波形、静音/独奏、混音或 A/V sync。
- 不加入速度、反向、转场、滤镜、字幕样式、画中画或多层合成。
- 不加入完整 transport bar、时间码编辑器、标记、入出点、循环、代理、缓存管理或导出按钮。
- 不因有 playhead 就把 split-at-playhead 接入 Qt；结构编辑入口应由后续移动修正工作流另行设计。
- 不为 Qt 便利改变 Project JSON、Track 覆盖或 source time 契约。
- 不抽取通用跨平台播放器框架；桌面媒体代码预期不会迁移到移动端。

### 7.4 v0.8.2 已实施的公共协调边界

v0.8.2 在 `movix.ui` 公开以下不可变、`slots=True` 的纯数据类型；这些类型不进入 Project JSON 或 history：

```python
class PreviewStatus(str, Enum):
    LOADING = "loading"
    FRAME = "frame"
    GAP = "gap"
    OUTSIDE = "outside"
    ERROR = "error"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class PreviewRequest:
    generation: int
    timeline_id: EntityId
    timeline_time: Time
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    uri: str
    source_time: Time
    sample_time: Time
    source_frame: int | None
```

同时公开 `PreviewFrame`、`PreviewErrorKind`、`PreviewError` 与 `PreviewState`。`PreviewState` 显式保存当前 generation、playhead、play/pause、status、最近的 Core `VideoTimeResolution`、请求、fake frame 或错误；各互斥状态不通过空字符串或 Qt 类型暗示。

`movix.app.PreviewCoordinator` 持有当前 `Project` 与显式 Timeline ID，并提供：

```python
state
edit_rate
refresh()
seek(at)
play()
pause()
advance()
accept_frame(frame)
accept_error(error)
close()
```

- 构造、seek、advance、refresh 与 close 产生单调递增 generation；generation 同时是 request ID。
- seek 在 app 边界按 Timeline edit rate 对齐到最近帧，正好半帧时取后一个 Timeline 帧；resolver 本身仍只接受已对齐时间且未被修改。
- playhead 的 Qt 用户显示使用 `MM:SS.mmm / 总时长`，不把 `Time` 的裸有理数表示误呈现为普通秒数；generation 与 source frame 只作为明确命名的诊断字段。
- playhead 到达 Timeline end/outside 后再次 Play，会从 `Time.zero()` 重新解析并开始播放；空 Timeline 仍保持 outside/paused。
- content 只使用 Core content 的 `visible` layer 和当前 Asset URI 构造请求；Qt 不查询 Project，不读取 Clip，也不计算 source/sample time。
- gap、outside 和 CoreError 分别转换为 `GAP`、`OUTSIDE` 与带 Core error code 的 `ERROR`，均不发媒体请求。
- frame/error 只有在 coordinator 仍处于同一 loading generation 时才会被接受；旧 generation、Clip ID 不匹配或 frame 后到达的错误被丢弃。
- refresh 从当前 Project 重新解析并清除旧 request/frame/error；close 递增 generation、停止播放并清空所有瞬时载荷。

既有 `TimelineEditCoordinator` 通过 `preview` 属性暴露该协调器；`TimelineEditResult.preview_state` 在每次 edit、undo、redo 成功或拒绝后由当前 Project 重新解析，避免调用方复用旧 Clip、Resolution 或 PreviewRequest。

Qt 参考实现公开 `ReferencePreviewPanel` 与 `FakeMediaAdapter`。Panel 只渲染 `PreviewState` 并发出 play/pause/以 `Time` 表达的 seek 请求；fake adapter 只消费 `PreviewRequest`，异步回传 `PreviewFrame` 或媒体类 `PreviewError`。二者不导入 app、不调用 resolver、Editor 或 editing Session。

## 8. v0.8.x 实现顺序

### v0.8.1 Core 媒体时间解析契约

状态：已完成。`movix.core` 已公开不可变 content/gap/outside 结果类型和纯只读 `resolve_video_at()`；Core 单元测试与 `tests/vectors/media_time/v0_1` 语言无关向量已固定边界、编辑映射、conform、多 Track、错误、Project JSON 往返和只读性。未实施 app、Qt、媒体 I/O 或依赖变更。

目标：

- 确认第 4、5、6 节的结果类型、API、边界、conform 与向量格式。
- 在 `movix.core` 实现纯只读 `resolve_video_at()` 并公开导出。
- 抽取语言无关 JSON 测试向量和 Python 执行适配器。
- 同步更新 Core 领域规格和 Python API 契约。

非目标：app 协调、Qt、媒体文件、decoder、playback timer 或任何新依赖。

验收：全部 Core/unit/vector 测试通过；resolver 前后 Project 等价；向量覆盖 content/gap/outside、边界、trim/split、multi-track 与 conform。

### v0.8.2 App 协调与无媒体 Qt 预览壳

状态：已完成。纯 Python PreviewCoordinator、不可变 request/state/frame/error DTO、编辑后重解析、generation 陈旧结果过滤、fake adapter、Qt 参考面板与无真实媒体示例均已实施。

目标：

- 建立纯 Python preview coordinator / request DTO，使 app 持有 Project，Qt 不持有工程真相。
- 建立 playhead、play/pause/seek、gap/outside/error 的 Qt 最小状态流。
- 使用 fake media adapter 验证 Qt 只消费解析结果和请求，不在 Qt 重算 source time。
- 明确编辑、undo/redo 后的重新解析与陈旧请求丢弃规则。

非目标：真实 decoder、新媒体依赖、音频、连续流畅播放或桌面功能扩张。

验收：app 自动测试和可在无真实媒体下运行的 Qt offscreen 测试通过；PySide6 缺失时按既有规则显式 skip；拒绝和异步陈旧结果不会修改 Project 或覆盖更新结果。真实媒体文件、decoder、媒体 fixture 与 codec 仍留给 v0.8.3。

### v0.8.3 真实媒体桌面参考预览与阶段验收

状态：实现与自动测试已完成。Qt 私有 PyAV 适配器、真实 `QImage` payload、相对 URI 解析、真实 CFR fixture、异步防陈旧、媒体错误、示例接线和自动测试均已实施；最终裁剪回归等待用户按第 9.3 节命令复测真实鼠标手势。

目标：

- 评估成熟媒体库并在 Qt 私有边界接入最小真实视频打开、seek 和帧显示；新增依赖前按仓库规则说明问题、候选、选择、依赖类型与 Core 污染边界。
- 增加小型、可再生成、无版权风险的恒定帧率静音视频 fixture，以及对应 Project JSON。
- 验证多 Clip 切换、gap、裁剪、multi-track visible 层、媒体离线和结束边界。
- 完成自动测试、真实媒体集成测试和真实 Qt 手动 smoke。

非目标：音频、导出、生产性能、完整播放器或移动端实现。

验收：全量自动测试通过；真实 fixture 可在支持环境中打开和 seek；真实 Qt smoke 通过；v0.8 文档标记完成；随后进入 AI/concierge 首稿价值战略门，不迁移 Qt UI，也不因技术完成自动启动移动工程。

#### v0.8.3 媒体库评估与选择

评估依据只使用 2026-07-12 可访问的候选官方文档、官方仓库和官方包索引：

- Qt Multimedia：[QMediaPlayer](https://doc.qt.io/qt-6/qmediaplayer.html)、[QVideoSink](https://doc.qt.io/qtforpython-6/PySide6/QtMultimedia/QVideoSink.html) 与 [backend notes](https://doc.qt.io/qt-6/qtmultimedia-index.html)。
- PyAV / FFmpeg：[PyAV seek](https://pyav.org/docs/develop/api/container.html)、[time base / PTS](https://pyav.org/docs/stable/api/time.html)、[VideoFrame conversion](https://pyav.org/docs/stable/api/video.html)、[PyAV 官方仓库](https://github.com/PyAV-Org/PyAV)、[PyPI](https://pypi.org/project/av/) 与 [FFmpeg license](https://github.com/FFmpeg/FFmpeg/blob/master/LICENSE.md)。
- OpenCV：[VideoCapture properties](https://docs.opencv.org/4.x/d4/d15/group__videoio__flags__base.html) 与 [官方 Python wheel 仓库](https://github.com/opencv/opencv-python)。

| 候选 | 精确 seek / 单帧 | Windows、安装与 codec | 异步边界与 Qt 图像 | 许可证 / 依赖分类 | 结论 |
| --- | --- | --- | --- | --- | --- |
| PySide6 Qt Multimedia | `QMediaPlayer.position` 是毫秒位置，`QVideoSink` 可异步收到逐帧 `QVideoFrame`；公开 API 不保证已知 source frame 的确定命中 | 当前 PySide6 6.11.1 可用；默认多依赖 FFmpeg backend，但 codec、硬件加速和平台行为仍有差异，部署需携带匹配 FFmpeg | 与 Qt event loop 集成最好，适合连续播放；但后端异步 seek 的旧帧与精确 CFR 测试需要额外协调 | PySide6 为 LGPLv3/GPLv3/商业许可；若单独作为后端无需新增 Python 包，但不能消除 backend/codec 风险 | 不选作 v0.8.3 解码真相；保留 Qt 用于 UI、timer 和图像呈现 |
| PyAV / FFmpeg | 公开 stream `time_base`、frame PTS；按目标 timestamp seek 到前一关键帧后逐帧 decode，可在 25fps CFR 上确定命中；`VideoFrame.reformat("rgb24")` 可直接构造 `QImage`，无需 numpy/Pillow | PyAV 要求 Python >=3.10，官方 wheel 覆盖 Windows/macOS/Linux 并携带 FFmpeg；源码构建和最终打包仍有成本，codec 能力取决于 wheel 中的 FFmpeg build | 解码在 Qt 私有单工作线程中执行；worker 只返回 detached `QImage`，`QPixmap` 只在 GUI 线程构造 | PyAV BSD-3-Clause；FFmpeg 通常 LGPL 2.1+，启用 GPL/nonfree 组件会改变分发义务，发布前必须审计实际 wheel；作为 `desktop-preview` optional runtime | 选择。它最小化精确 PTS 定位的不确定性，且可完全隔离在 `movix.ui.qt` |
| OpenCV VideoCapture | 提供 `CAP_PROP_POS_MSEC` / `CAP_PROP_POS_FRAMES`，但官方明确属性行为受硬件、驱动和 API backend 影响；返回 numpy `Mat` | Windows wheel 成熟，但包体包含与本阶段无关的计算机视觉能力；实际视频 backend 仍可能是 FFmpeg/MSMF 等 | 同步读取需自建线程；还要把 BGR numpy array 转换到 Qt | OpenCV 4.x Apache-2.0；会增加大型 optional 依赖和 numpy 图像载荷 | 不选。相比 PyAV 控制更弱、依赖面更大 |

最终依赖组为：

```toml
[project.optional-dependencies]
desktop-preview = [
    "PySide6>=6.8,<7.0",
    "av>=16.0,<18.0",
]
```

安装命令：

```powershell
python -m pip install -e ".[dev,desktop-preview]"
```

这是桌面参考预览的 optional runtime，不是 Core runtime 或 dev-only 测试替身。`movix.core`、`movix.compiler`、`movix.editing` 和 `movix.app` 均不导入 PyAV/PySide6；桌面实现未来不被移动端复用，因此没有创建顶级 `movix.media`、FFI、RPC、通用播放器协议或 ADR。

#### v0.8.3 真实媒体适配边界

- `RealMediaAdapter` 只消费既有 `PreviewRequest.sample_time/source_frame`，不读取 Project、Clip 或 resolver，也不重新计算 source/sample time。
- 相对 URI 由 `examples/timeline_viewer.py` 把 Project JSON 所在目录传给 Qt 私有 adapter；绝对本地路径保持原路径。`http`、云端等 scheme 返回 `media/unsupported_media_scheme`，该规则不进入 Core 或 Project JSON。
- 每个请求在单工作线程中独立打开 PyAV container，按 stream PTS seek/decode，转换为 detached `QImage`；`QImage` 只存在于 `QtPreviewFrame`，平台无关 `PreviewFrame/State` 仍只保存标签和 ID。
- `_DecodeTask` 禁用 QRunnable auto-delete，由 `RealMediaAdapter` 显式持有。`clear()` 只对尚未运行的任务调用 `QThreadPool.tryTake()`，成功后立即释放 adapter 引用；运行中的旧任务完成后由 generation/clip 过滤并通过 finished 清理。该方案避免 auto-delete runnable 使用 `tryTake()` 的 ABA 风险，也避免 `QThreadPool.clear()` 删除排队任务却遗留 Python 引用。
- `close()` 先取消所有排队任务，再无限等待唯一运行任务返回，最后释放剩余引用；不以超时后继续销毁 QObject 的方式遗留 worker 或延迟公开信号。
- adapter 转发结果前、Panel 显示前都会检查 generation 与 clip ID；content 切换更新当前请求，gap/error/outside/close 清除图像和待处理请求。
- 只接受恰好一个物理 video stream。零视频流明确失败；多个物理 video stream 返回 `media/ambiguous_video_stream`，不得把 Project `stream_id` 当容器 index 或静默选择第一个流。Asset 可以另有音频流，但 v0.8.3 不播放音频。
- 文件缺失、非文件、权限、格式、seek、decode、图像转换和依赖缺失均映射为明确 `PreviewErrorKind.MEDIA` code；媒体错误不修改 Project、history 或 dirty。
- 播放复用现有精确 Timeline frame timer，每个 tick 产生新 request；这是静音参考 transport，不承诺生产性能、无缝解码或 A/V sync。

## 9. 测试与验收要求

### 9.1 自动测试

| 层级 | 必须覆盖 |
| --- | --- |
| Core | 结果类型不变量、查询校验、content/gap/outside、半开边界、帧对齐、source 映射、conform、多 Track、只读性、结构化错误 |
| JSON vectors | 所有实现消费同一输入与期望；Time 规范化；错误只比较 code/path/details；Project 往返等价 |
| app | coordinator 始终读取当前 Project；content 构造请求；gap/outside 不构造媒体请求；媒体错误不改 Project/history；编辑后不复用陈旧结果 |
| Qt | play/pause/seek 状态、playhead 对齐、三种 resolution 显示、fake adapter 请求、异步陈旧 frame 丢弃、关闭时释放资源；Qt 不执行 source 映射 |
| 真实媒体集成 | fixture 打开、指定帧 seek、Clip 切换、gap 清屏、文件缺失明确报错；不过度依赖跨 decoder 像素完全一致 |

### 9.2 真实媒体 fixture

实现阶段应提交一个约 2 秒、低分辨率、25 fps、无音频的自生成测试视频：每帧包含明显的帧号或色块变化，附生成说明、许可/来源和 SHA-256。Project fixture 至少包含两个裁剪区间、一个 gap 和两个同时命中的 video Track。

已提交：

- `tests/fixtures/media/preview_25fps.mp4`：160×96、25fps CFR、50 帧、MPEG-4 Part 2、无音频，SHA-256 `b9e170ef743fbf7fd1c6ada62ba04eaf25f6e899e3a8451b2e3f0f7ee9a00ee7`。
- `tests/fixtures/media/generate_preview_fixture.py`：通过 PyAV 自生成帧号、色块和进度条，也可生成多视频流错误 fixture；不依赖系统 `ffmpeg` 命令。
- `tests/fixtures/media/preview_project.movix.json`：相对媒体 URI、三个裁剪 Clip、gap、相邻切点和上层 video Track 覆盖。
- `tests/fixtures/media/README.md`：CC0-1.0 许可、重生成命令、hash 与覆盖说明。

纯 Core 和大多数 Qt 自动测试使用 fake adapter，不依赖系统 codec。真实媒体测试只验证必要打开/seek/顺序，不用脆弱的逐像素完全相等作为唯一断言；若选定后端或 codec 不可用，必须明确 skip 原因，不能把 skip 当作阶段完成。

### 9.3 手动 smoke

v0.8.3 完成时必须提供并运行类似命令：

```powershell
python examples\timeline_viewer.py tests\fixtures\media\preview_project.movix.json
```

人工检查：

- 窗口和预览区域正常打开，控制台无 traceback。
- play/pause 与 seek 后 playhead 和诊断时间一致。
- Clip start 显示新 Clip，Clip end 不残留旧画面。
- 相邻 Clip 切换、gap 占位、Timeline end 停止正确。
- 裁剪后的首帧对应新 `source_range.start`。
- 多 video Track 同时命中时显示后置 Track。
- move/trim/delete/undo/redo 后预览读取最新 Project。
- 上层短 Clip 内缩后可恢复原边界；向外拖过素材尾时停在最后一个保守合法帧，不整次回弹。
- 媒体文件暂时移走时显示明确错误，Timeline 仍可查看和编辑。
- 静态文字、轨道网格和选中态不消失。

offscreen Qt 测试不能替代真实窗口与真实媒体 smoke。PySide6 缺失时须在交付中报告 Qt 测试 skip，并补做真实环境验收后才能标记 v0.8 完成。

2026-07-12 阶段验收结果：

- 环境为 Windows、Python 3.13.12、PySide6 6.11.1、PyAV 17.1.0；媒体依赖和 Qt 均实际可用。
- `python -m pytest tests\ui\test_qt_real_media.py tests\ui\test_qt_preview.py tests\app\test_preview_coordinator.py -q`：31 passed。
- `python -m pytest`：282 passed，0 skip；真实媒体、Qt 与 fake adapter 测试均实际执行。
- `git diff --check` 与 `python -m compileall -q src examples tests\fixtures\media\generate_preview_fixture.py` 通过。
- 真实窗口使用 `python examples\timeline_viewer.py tests\fixtures\media\preview_project.movix.json` 启动；交互 smoke 验证帧 5、上层覆盖帧 35、`1.4s` 相邻切点、play/pause/seek、gap、outside、move/undo/redo、防旧图和静态网格/文字/选中态。临时移走媒体后明确显示 `media_file_missing`，Timeline 仍可编辑；控制台无 traceback，fixture 恢复后 hash 未变。
- 提交前生命周期复核增加快速 request/clear 回归：单轮峰值 10 个任务时，clear 后只保留 1 个运行任务并在完成后回到 0；连续 5 轮不增长；close 等待运行任务并以 0 pending/0 active thread 返回。真实窗口连续 120 次 gap/content seek 后关闭，峰值 6 个任务、退出后 retained tasks 为 0，无 traceback、线程销毁警告或退出挂起。
- 最终裁剪 smoke 发现 `Upper-track crop` 过量向外拖拽会因 `source_out_of_bounds` 整次回弹；修复保持 Core 原子校验不变，由 app 协调器保守收敛到素材尾或同轨相邻边界，并增加真实 `QGraphicsView` 的内缩、精确恢复、过量外拉和 undo 回归。
- 2026-07-13 裁剪回归定向测试 66 passed；全量 `python -m pytest --basetemp .pytest-tmp` 为 288 passed、0 skip，PySide6、PyAV 与真实媒体测试均实际执行。
- 准确窗口命令已启动并正常关闭，exit code 0、stdout/stderr 为空；自动化真实 `QGraphicsView` 鼠标事件通过，但按 UI 验收规则仍等待用户确认内缩、恢复和过量外拉的实际手感。

## 10. 长期契约与文档更新

v0.8.1 已同步修改：

- `docs/core/TIMELINE_CORE_V0_1.md`：增加只读媒体时间解析、边界、multi-track 与 conform 后帧选择领域语义；把“Core 不包含预览”澄清为“Core 不读取、解码或呈现媒体”。
- `docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md`：增加公共结果类型、`resolve_video_at()`、导入路径、异常和测试清单。
- `src/movix/core/__init__.py` 与 Core 契约测试：实施时同步公共导出和行为证据。

v0.8 不修改：

- `docs/formats/PROJECT_JSON_V0_1.md`：结果、playhead 和 preview 状态不持久化，现有 Asset/Stream/Clip 字段已足够。
- `docs/formats/SIMPLE_PLAN_JSON_V0_1.md`：不改变 AI/Compiler 输入。
- history 契约：预览是只读操作，不产生 HistoryEntry 或 dirty。

v0.8.3 已更新本计划状态、`docs/PROJECT_CONTEXT.md`、`docs/DOCUMENTATION_INDEX.md` 和可移植性策略中的能力状态。PyAV 只是可撤销的 Qt 私有 optional runtime，没有形成不可逆语言、跨进程协议或长期共享媒体边界，因此不创建 ADR；若后续选择长期共享的媒体栈或改变模块边界，再单独判断。

## 11. 关键不变量

1. Core 是唯一工程真相；resolver 纯只读。
2. 所有时间继续使用 `Time` / `FrameRate` / `TimeRange`，不引入 float 秒。
3. Clip 命中继续使用左闭右开区间；边界不由 decoder 决定。
4. source time 由 `source_range.start + Timeline offset` 唯一计算。
5. gap 是解析结果，不是新的 TimelineItem 或 Project JSON 实体。
6. outside Timeline 与 gap 不混淆；end 不钳制到最后帧。
7. 多 Track 顺序复用现有 Track 列表；Qt 不重新排序。
8. 未知 frame rate + `conform=none` 仍成功返回精确 `source_time` / `sample_time` 和 `source_frame=None`；未支持 conform 或非法引用显式失败。
9. 媒体 I/O 错误不改变领域解析结果，更不能修改 Project。
10. Qt 只持有瞬时预览状态；Qt 和媒体后端不进入 Core、history 或 Project JSON。
11. 语言无关向量固定可观察语义，不序列化 Python 类布局。
12. 桌面代码服务于验证；完成后不迁移为移动 UI。

## 12. 风险与缓解

| 风险 | 影响 | 缓解 |
| --- | --- | --- |
| `nearest_frame` 边缘语义此前不完整 | 不同后端选到不同帧 | 按已确认的第 5.4 节用跨语言向量固定 |
| 容器 PTS 与声明的恒定 frame rate 不一致 | resolver 与实际 decoder 结果偏离 | v0.8 fixture 只用 CFR；不支持 VFR，不让后端猜测 |
| 未知 frame rate 的媒体无法确定整数帧号 | 调用方误把 `None` 当错误或自行猜帧率 | 保持解析成功，固定 `sample_time == source_time`、`source_frame=None`；后端只按真实 PTS 定位 |
| Qt 异步 seek 返回旧帧 | 画面与 playhead 不一致 | 请求携带单调 generation，Qt 丢弃过期结果；不写 Project |
| 媒体库选择污染 Core 或引入大依赖 | 跨平台边界受损 | 只放 Qt 私有/optional 边界，实施子任务先评估成熟库 |
| 测试视频跨 decoder 像素不同 | 集成测试脆弱 | fake adapter 固定大多数行为，真实测试只断言必要时序和宽容视觉特征 |
| 桌面功能持续扩张 | 偏离 mobile-first | 以第 7.3 节为硬边界；v0.8 后停止新增桌面功能，转入首稿价值战略门 |
| 静音参考预览被误认为产品闭环 | 提前承诺最终体验 | 文档、UI 标识和验收明确“reference preview”；音频/导出另行立项 |

## 13. 已确认决策

1. Movix 是 mobile-first、not mobile-only，普通手机创作者是第二阶段唯一首要用户。
2. Python Core 继续承担领域实现与未来服务端基础；当前不评估 Rust。
3. Qt 是契约验证、诊断、真实媒体预览与 AI 首稿验证工具，不发展成完整桌面 NLE。
4. v0.8 不实现音频、导出、特效、AI 协议、移动端或跨平台 UI。
5. Core 仍是工程真相；Qt、播放器和预览状态不进入 Project JSON 或 history。
6. resolver 属于 `movix.core`，使用纯函数，返回 content、gap、outside；content 返回 bottom -> top 的全部 video layers，最后一层为当前可见层。
7. Timeline 有效范围内查询必须对齐 edit rate；`at == duration` 返回 outside，不钳制。
8. `source_time` 与 `sample_time` 始终存在；未知 frame rate 的 `conform=none` 返回 `source_frame=None`，`nearest_frame` 仍要求已知 frame rate。
9. `nearest_frame` 平局取较早帧，可以选择 source range 边缘外不足半帧、但仍在 Stream 范围内的最近帧。
10. v0.8 完成后停止扩张桌面端并进入 AI/concierge 首稿价值战略门；达到门槛才设计最小移动客户端，未达到则先验证首稿价值。
11. 本计划按 v0.8.1、v0.8.2、v0.8.3 作为同一能力族章节维护，不为子版本另建计划文档。

## 14. 仍需战略总对话确认

v0.8.1 与 v0.8.2 已按确认边界完成，当前没有遗留的 Core resolver 或 fake-preview 战略问题。Core 归属、三类结果、全部 video layers、Timeline 帧对齐、未知 frame rate 行为和 `nearest_frame` 边缘规则已有实现、契约测试与跨语言向量证据；app/Qt 边界、generation 规则和编辑后重解析已有自动测试证据，v0.8.3 已具备前置条件。

v0.8.3 已完成媒体库、codec、依赖类型与桌面隔离决策；v0.8 没有遗留的实现型战略问题。后续不继续扩张 Qt，也不从本阶段推导移动端或生产媒体栈选择。

## 15. v0.8 完成后的复用边界

未来移动客户端或服务端可直接复用或对照实现：

- Project JSON、Time / FrameRate / TimeRange。
- `resolve_video_at()` 的输入、content/gap/outside 结果与错误语义。
- Timeline 到 source time、sample time、可选 source frame、conform 和 multi-track 顺序规则。
- 语言无关 JSON 测试向量。
- Python 服务端中的 Core resolver 与可能的纯 Python app 协调逻辑。

不会复用到移动端：

- Qt Widget、QGraphicsView/QGraphicsItem、桌面 playhead 绘制和快捷键。
- Qt event loop、timer、线程、视频表面和 decoder 对象。
- 桌面文件选择、URI 解释、缓存、错误对话框和真实媒体适配器。
- 桌面窗口布局、诊断面板和人工 smoke 脚本中的 UI 细节。

移动端以平台原生 UI 和媒体管线消费同一领域结果；若初期使用服务端 Python Core，移动端只消费服务返回的等价语义。当前不为此预建 RPC 或共享原生绑定。

## 16. 可复制的后续子任务提示词

### 16.1 v0.8.1 提示词

```text
请为 Movix v2 实现 v0.8.1“Core 媒体时间解析契约”。

目标：按已确认的 docs/architecture/MOVIX_V2_V0_8_PLAN.md 第 4–6 节实现纯只读 resolve_video_at()、公共结果类型、语言无关 JSON 测试向量，并同步 Core 领域规格和 Python API 契约。特别保持 frame_rate=None + conform=none 合法：source_time 与 sample_time 相等，source_frame=None。

非目标：不做 app/Qt、真实媒体、解码、播放、音频、导出、AI、移动端、FFI/RPC；不新增第三方依赖；不修改 Project JSON 或 Simple Plan JSON。

当前阶段与前置成果：v0.1–v0.7 已完成；先读 docs/PROJECT_CONTEXT.md、docs/architecture/MOVIX_V2_V0_8_PLAN.md、docs/core/TIMELINE_CORE_V0_1.md、docs/core/TIMELINE_CORE_PYTHON_API_V0_1.md、docs/formats/PROJECT_JSON_V0_1.md，并搜索现有 Time/FrameRate/TimeRange、错误码和 tests/core/support.py。

模块边界与不变量：实现放在 movix.core，只依赖现有 Core 和标准库；Core 是工程真相；resolver 纯只读；使用精确 Time；半开区间、Track 顺序、source 映射、显式错误和 Project 原子不变量不得破坏；公开 API 通过 movix.core.__init__ 导出。

预期交付：实现与公开导出；Core/unit/vector 测试；tests/vectors/media_time/v0_1；更新两份 Core 契约、本阶段计划状态和 PROJECT_CONTEXT。当前设计决策已确认，可按契约开始编码。

验收：运行全量 python -m pytest；报告测试数、公开行为、未覆盖风险。无需 Qt smoke。允许开始实现，不提交 Git，除非用户另行要求。
```

### 16.2 v0.8.2 提示词

```text
请为 Movix v2 实现 v0.8.2“App 协调与无媒体 Qt 预览壳”。

目标：在已完成 v0.8.1 的前提下，让 movix.app 持有 Project 并协调 resolve_video_at()，向 Qt 提供纯数据 Resolution/PreviewRequest；建立最小 playhead、play/pause/seek、gap/outside/error 状态流，并用 fake media adapter 验证 Qt 不重算 source time。

非目标：不接真实 decoder、不新增媒体依赖、不做音频/导出/特效/完整播放器/移动端；不把 playhead 或预览状态写入 Project JSON/history；不接 split-at-playhead。

开始前阅读：docs/PROJECT_CONTEXT.md、docs/architecture/MOVIX_V2_V0_8_PLAN.md、两份 Core 契约、v0.7 计划，以及当前 app/ui/qt/viewmodel 实现和测试。

模块边界与不变量：app 可依赖 core 和纯 Python UI intent/DTO，不依赖 PySide6；Qt 只消费纯数据请求并持有瞬时状态；Core 是工程真相；编辑后必须重新解析；异步旧结果不得覆盖新 playhead；不得创建 FFI/RPC 或通用 media 包。

预期交付：app 协调 API、Qt 最小预览壳、fake adapter、app/Qt 自动测试、相关阶段文档更新。允许实现代码和测试，不增加真实媒体依赖。

验收：运行全量 python -m pytest；明确 PySide6 是否缺失及 Qt 测试是否 skip。本子版本不要求真实媒体 smoke，不提交 Git，除非用户另行要求。
```

### 16.3 v0.8.3 提示词

```text
请为 Movix v2 实现 v0.8.3“真实媒体桌面参考预览与阶段验收”。

目标：在 v0.8.1/0.8.2 已完成的前提下，为 Qt 私有预览边界接入成熟媒体库，实现静音真实视频打开、seek、帧显示、Clip 切换、gap/outside 和明确媒体错误；加入可再生成的 CFR 真实媒体 fixture，并完成 v0.8 全阶段验收。

非目标：不做音频、导出、编码、特效、多层合成、专业播放控制、移动端、Rust、FFI/RPC；不扩张桌面 NLE；不修改 Simple Plan JSON。

开始前阅读：docs/PROJECT_CONTEXT.md、docs/architecture/MOVIX_V2_V0_8_PLAN.md、docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md、两份 Core 契约和当前 Qt/example/tests。先确认 v0.8.1/0.8.2 测试基线。

依赖边界：先评估已有依赖和成熟候选，说明问题、候选、选择理由、runtime/optional/dev 分类与 Core 污染边界；媒体依赖只能位于 Qt 私有或明确 optional 边界；Qt 不持有 Project 真相，resolver 语义不能在 decoder 中重写。

预期交付：最小真实媒体 adapter、Qt 参考预览、测试 fixture 及生成说明、自动/集成测试、示例手动命令、v0.8 计划/Context/索引/可移植性状态更新。允许实现代码、测试和经论证的媒体依赖。

验收：运行全量 python -m pytest；报告 Qt skip 情况；必须在真实窗口运行 timeline_viewer smoke，逐项检查 Clip 边界、gap、裁剪、多 Track、编辑刷新、离线媒体和 traceback。测试与 smoke 通过前不标记 v0.8 完成。完成后停止扩张 Qt 并进入 AI/concierge 首稿价值战略门：达到门槛才设计最小移动客户端，未达到则先验证首稿价值；技术完成本身不授权移动工程。不提交 Git，除非用户另行要求。
```
