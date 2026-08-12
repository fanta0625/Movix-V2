# Simple Plan JSON v0.1 规格

## 1. 文档状态

- 状态：v0.1 已实现格式契约
- `REPAIR-DESIGN-SIMPLE-PLAN-MEDIA-CONTEXT-002F1` 与 `REPAIR-AND-CLOSEOUT-SIMPLE-PLAN-MEDIA-CONTEXT-002F2`：**Accepted**；其媒体locator编译边界继续有效。
- v0.4-only Media Admission reset：**`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。** `IMPL-V04-ONLY-MEDIA-CUTOVER-001A-CORE-FORMAT`已把compiler切到唯一strict local locator codec并删除opaque成功结果；输入字段保持不变。001D2完整自动门及001D4正式`movix`入口人工复验均已通过，v0.4-only Media cutover = `Accepted`，当前原子changeset允许进入最终提交。
- 目标模块：Timeline Compiler v0.1
- 输入格式：Simple Plan JSON
- 输出结果：Timeline Core `Project`

本文定义 Movix v2 第一阶段的最小剪辑计划格式。Simple Plan JSON 不是工程保存格式，也不是 AI Prompt 格式；它是 AI、脚本或测试用例交给 Timeline Compiler 的结构化输入。

对应关系：

```text
素材信息 + 用户意图
        ↓
Simple Plan JSON
        ↓
Timeline Compiler
        ↓
Timeline Core Project
        ↓
Project JSON / 后续 UI / 后续导出
```

## 2. 核心目标

Simple Plan JSON v0.1 的目标是：

> 用一个简单、确定、可校验的 JSON 结构，描述如何生成一个合法的 Movix Timeline 工程。

v0.1 只解决第一阶段最小闭环：

1. 声明 Project。
2. 声明 Asset 与 AssetStream。
3. 声明一个主 Timeline。
4. 声明 Track 顺序。
5. 声明 MediaClip 和 TextClip 的明确时间位置。
6. 编译成 Timeline Core Project。
7. 通过 Core 校验并可保存为 Project JSON。

## 3. 非目标

Simple Plan JSON v0.1 不表达：

- 自然语言 Prompt。
- AI 推理过程。
- 自动素材选择。
- 自动找精彩片段。
- 自动铺音乐或自动 ducking。
- 转场、特效、关键帧和变速。
- 字幕样式、字体、位置和动画。
- 嵌套时间线。
- ripple 编辑。
- UI 坐标、缩放、滚动位置和选中状态。
- `.movix` ZIP 容器。
- OpenTimelineIO 类型或 OTIO 导入导出。

v0.1 的 Compiler 不猜测、不修复、不自动重排。计划非法时必须失败。

## 4. 与 Project JSON 的区别

Simple Plan JSON 和 Project JSON 是两种不同格式。

Simple Plan JSON：

- 面向 AI、脚本和测试用例。
- 描述“想生成什么时间线”。
- 输入给 Timeline Compiler。
- 可以更接近人类和 AI 易写的格式。

Project JSON：

- 面向工程持久化。
- 保存 Timeline Core 的完整工程状态。
- 由 `Project.to_dict()` / `Project.save_json()` 产生。
- 用于无损恢复可编辑工程。

Simple Plan JSON 编译成功后，得到的是 Timeline Core `Project`。后续保存由 Project JSON 负责。

## 5. 顶层结构

最小结构：

```json
{
  "schema": "movix.plan.v0.1",
  "project": {},
  "assets": [],
  "timeline": {}
}
```

字段：

```text
schema     必填，固定为 "movix.plan.v0.1"
project    必填，Project 声明
assets     必填，Asset 声明列表
timeline   必填，主 Timeline 声明
metadata   可选，计划自身 metadata，不直接等同于 Project metadata
```

v0.1 只支持一个主 Timeline。多 Timeline、嵌套 Timeline 和备用版本时间线留到后续版本。

## 6. 时间与帧率表示

### 6.1 TimeValue

Plan 中所有时间字段都使用 `TimeValue`。

允许三种形式：

```json
"2.5"
```

```json
5
```

```json
{ "value": 1001, "timescale": 30000 }
```

语义：

- 字符串表示精确秒数，可以是 `"2.5"` 或 `"3/2"`。
- JSON 整数表示整数秒。
- 对象形式直接对应 Core `Time(value, timescale)`。
- 不允许 JSON 浮点数。
- 不允许负数用于实体时间范围。

非法示例：

```json
2.5
```

原因：JSON 浮点数会引入不确定精度，Compiler 必须拒绝。

### 6.2 FrameRate

帧率使用对象：

```json
{ "numerator": 25, "denominator": 1 }
```

常见示例：

```json
{ "numerator": 25, "denominator": 1 }
```

```json
{ "numerator": 30000, "denominator": 1001 }
```

规则：

- `numerator` 和 `denominator` 必须是正整数。
- `denominator` 可省略时由 Compiler 视为 `1`，但推荐显式写出。
- Compiler 必须使用 Core `FrameRate` 校验，不使用 float。

## 7. Project 声明

```json
{
  "id": "project-1",
  "name": "Demo Project",
  "metadata": {
    "movix.ai": {
      "prompt": "make a short product intro"
    }
  }
}
```

字段：

```text
id        必填，Project ID
name      必填，Project 名称
metadata  可选，写入 Project metadata
```

规则：

- `id` 必须是非空字符串。
- `name` 必须是字符串。
- metadata 必须遵循 Core metadata 命名空间规则。

## 8. Asset 声明

```json
{
  "id": "asset-camera-a",
  "name": "Camera A",
  "uri": "media/camera-a.mp4",
  "streams": [],
  "metadata": {}
}
```

字段：

```text
id        必填，Asset ID
name      必填，Asset 名称
uri       必填、非空字符串；strict local media locator输入
streams   必填，AssetStream 列表
metadata  可选，写入 Asset metadata
```

规则：

- `uri` 是 Simple Plan 的输入 locator，不直接成为 Core `Asset` 字段；compiler将其解码为 Core `SemanticMediaTarget`。
- v0.1 Simple Plan 不增加 `uri_kind` 或 `expected_media_baseline` 字段；Plan 不负责表达 Project JSON v0.4 的传输编码或媒体接受证据。
- `uri` 必须是非空字符串。缺失、非字符串或空字符串仍按 `assets[i].uri` 的 `invalid_asset` 规则拒绝。
- Compiler 和 Core 不读取媒体文件、不解析媒体内容、不建立 expected baseline。
- v0.1 不做媒体探测。
- 新建Asset的`expected_media_baseline`固定为`None`；Plan不执行media I/O或伪造Import/Replace证据。生成的Asset由Preview/Export取得fresh完整observation后立即消费，observation不回写baseline。
- 每个 Asset 至少包含一个 Stream。
- Asset ID 在 Project 内唯一。

### 8.1 媒体 locator 编译边界

本节是 `OPEN-050`、`MA-SC-042` 及 Expected Media Save As 设计的 Accepted 增补；它不改变 Simple Plan v0.1 的输入字段。当前 `compile_simple_plan` 签名包含required keyword-only参数：

```python
def compile_simple_plan(
    plan: object,
    *,
    sequence_id: str,
    sequence_name: str,
    program_settings: ProgramSettings,
    project_document_context: ProjectDocumentContext,
) -> Project:
    ...
```

`project_document_context` 的候选 Core 类型表达预期生成或保存的 Project document 的规范 absolute path 及 closed `path_flavor`。它至少包含：

```text
path_flavor    MediaPathFlavor，当前只接受 windows 或 posix
document_path  与 flavor 一致的规范 absolute Project document path
```

候选类型和函数名称已在本批 Accepted，但仍不进入当前 `__all__`、package public export 或 API Map。Compiler 只能依赖 Core 最终公开的纯 API；不得导入 Core 私有模块、私有异常或私有 codec helper。候选公开名称的完整列表和唯一命名见 Expected Media Contract §5.2.1。

编译规则固定为：

1. `uri`属于strict local locator输入；成功编译后，Project Asset只保存Core local semantic target，不保存Simple Plan原始URI作为第二份位置真相。
2. 无scheme relative locator 只相对 `project_document_context.document_path` 的 document directory 解析。
3. 不相对 Simple Plan 文件位置、进程 cwd、example 目录、当前 Workspace 或任何隐式调用方目录猜测。
4. 输入中的`../`可以解析到Project document directory外的local target。后续v0.4 writer必须将该target写成canonical `absolute_local`，不得继续写越界`project_relative`或原始`..`。
5. raw Windows/POSIX absolute path及合法`file:` URI由Core strict local locator codec得到local target；compiler不自己实现第二套path/URI parser，也不重新检查scheme、file URI、drive或path。
6. unknown scheme、不能安全解释的`file:`、drive-relative path、NUL或其他不能形成local target的locator由Core codec直接以typed `unsupported_locator`拒绝；不存在`OpaqueLegacyMediaTarget`中间成功值。
7. context 只用于纯词法解码和Project document编码边界；compiler不访问filesystem、不probe、不解析document bytes，也不建立baseline。
8. Save As 只对同一 semantic target 按新的 document context 重编码 Project document bytes，不改变 compiler 已形成的 semantic target。

### 8.2 locator/context 错误矩阵

调用方按类型和结构化字段判断错误，不解析英文 `message`，也不依赖私有 codec exception 的类型或文本：

| 输入情况 | 结果 | code / Python error | path | 结构化 `details["locator_reason"]` |
| --- | --- | --- | --- | --- |
| 未提供 `project_document_context` | 公共 API 调用错误 | `TypeError` | 无 | 无 |
| context 不是 `ProjectDocumentContext` | 公共 API 调用错误 | `TypeError` | 无 | 无 |
| context 的 flavor/path 不一致或不是规范 absolute document path | 拒绝整个 Plan | `CoreError(INVALID_ASSET)` | `assets[i].uri` | `context_invalid` |
| `assets[i].uri` 缺失、非字符串或空字符串 | 拒绝整个 Plan | `CoreError(INVALID_ASSET)` | `assets[i].uri` | `locator_invalid` |
| relative locator 无法按 context 形成 local target | 拒绝整个 Plan | `CoreError(INVALID_ASSET)` | `assets[i].uri` | `locator_invalid` |
| 合法 `../` 解析到 document directory 外 | 成功 | 无 | 无 | 无；结果为 local target，未来 writer 使用 `absolute_local` |
| raw Windows/POSIX absolute path | 成功 | 无 | 无 | 无；结果为 local target |
| 合法 `file:` URI | 成功 | 无 | 无 | 无；结果为 local target |
| unknown scheme、坏`file:`、drive-relative、NUL或其他unsupported locator | 拒绝整个Plan | `CoreError(INVALID_ASSET)` | `assets[i].uri` | `unsupported_locator` |
| Core codec/context 返回结构化错误 | 拒绝整个 Plan | `CoreError(INVALID_ASSET)` | `assets[i].uri` | `context_invalid` 或 `locator_invalid` |

`INVALID_ASSET` 的 `details` 至少包含 closed `locator_reason`；可以包含 Core `MediaLocatorCodecError` 提供的稳定 field/code details，但不得把私有异常对象、英文 message 或 opaque provenance 暴露给 compiler 调用方。context 缺失和 Python 参数类型错误是 public API misuse，不伪装成 Plan field rejection。

compiler只消费Core codec的local成功值或typed拒绝；只捕获公开`MediaLocatorCodecError`，并按其结构化field/reason映射为`context_invalid`、`locator_invalid`或`unsupported_locator`。compiler不使用字符串检查、`urlsplit`或第二个parser。

## 9. Stream 声明

### 9.1 Video Stream

```json
{
  "id": "video-0",
  "kind": "video",
  "duration": "20",
  "frame_rate": { "numerator": 25, "denominator": 1 },
  "metadata": {}
}
```

字段：

```text
id          必填，Stream ID
kind        必填，固定为 "video"
duration    可选，TimeValue，未知时可为 null 或省略
frame_rate  可选，FrameRate，未知时可为 null 或省略
metadata    可选，写入 VideoStream metadata
```

### 9.2 Audio Stream

```json
{
  "id": "audio-0",
  "kind": "audio",
  "duration": "20",
  "sample_rate": 48000,
  "metadata": {}
}
```

字段：

```text
id           必填，Stream ID
kind         必填，固定为 "audio"
duration     可选，TimeValue，未知时可为 null 或省略
sample_rate  可选，正整数，未知时可为 null 或省略
metadata     可选，写入 AudioStream metadata
```

规则：

- Stream ID 在所属 Asset 内唯一。
- `kind` 只能是 `video` 或 `audio`。
- 视频流不能声明 `sample_rate` 作为有效语义。
- 音频流不能声明 `frame_rate` 作为有效语义。
- duration 已知时必须大于 0。

## 10. Timeline 声明

```json
{
  "id": "timeline-main",
  "name": "Main",
  "edit_rate": { "numerator": 25, "denominator": 1 },
  "tracks": [],
  "items": [],
  "metadata": {}
}
```

字段：

```text
id         必填，Timeline ID
name       必填，Timeline 名称
edit_rate  必填，Timeline 编辑帧率
tracks     必填，Track 声明列表
items      必填，TimelineItem 声明列表
metadata   可选，写入 Timeline metadata
```

规则：

- Compiler 必须将该 Timeline 设置为 Project main Timeline。
- Track 顺序由 `tracks` 列表顺序决定。
- Item 可以按任意顺序声明，但编译结果由 Core 按时间排序。
- 如果多个 Item 插入顺序会影响错误暴露，Compiler 应按 Plan 中的 `items` 顺序处理。

## 11. Track 声明

```json
{
  "id": "track-v1",
  "name": "V1",
  "kind": "video",
  "metadata": {}
}
```

字段：

```text
id        必填，Track ID
name      必填，Track 名称
kind      必填，video | audio | subtitle
metadata  可选，写入 Track metadata
```

规则：

- Track ID 在 Timeline 内唯一。
- `kind` 只能是 `video`、`audio` 或 `subtitle`。
- `video` 和 `audio` Track 只能接收 MediaClip。
- `subtitle` Track 只能接收 TextClip。
- 同一 Track 内 Item 不允许重叠。

## 12. TimelineItem 声明

v0.1 只支持两种 Item：

```text
media
text
```

所有 Item 共同字段：

```text
id              必填，TimelineItem ID
type            必填，media | text
track_id        必填，目标 Track ID
timeline_start  必填，TimeValue，Timeline 绝对时间
duration        必填，TimeValue
name            可选，默认 ""
metadata        可选，写入 Clip metadata
```

规则：

- Item ID 在 Timeline 内唯一。
- `timeline_start` 和 `duration` 必须构成合法 `TimeRange`。
- v0.1 不支持 `timeline_end` 字段，避免和 duration 双重表达产生冲突。
- v0.1 不支持 `x`、`y`、`width`、`height` 等 UI 坐标。

### 12.1 Media Item

```json
{
  "id": "clip-v1-001",
  "type": "media",
  "name": "Hero shot",
  "track_id": "track-v1",
  "asset_id": "asset-camera-a",
  "stream_id": "video-0",
  "source_start": "5",
  "timeline_start": "0",
  "duration": "4",
  "conform": "none",
  "metadata": {
    "movix.ai": {
      "plan_item_id": "scene-01"
    }
  }
}
```

字段：

```text
asset_id      必填，引用 Asset
stream_id     必填，引用 AssetStream
source_start  必填，TimeValue，源素材绝对时间
conform       可选，none | nearest_frame，默认 none
```

Compiler 映射：

```text
source_range   = [source_start, source_start + duration)
timeline_range = [timeline_start, timeline_start + duration)
```

规则：

- Media Item 必须引用存在的 Asset 和 Stream。
- 目标 Track 类型必须与 Stream 类型一致。
- 视频 Item 的 Timeline 边界必须对齐 Timeline edit_rate。
- `conform=none` 时，已知视频源 frame_rate 必须与 Timeline edit_rate 兼容，且 source 边界对齐源帧。
- 视频源 frame_rate 不兼容时，必须显式使用 `conform=nearest_frame`。
- 音频 Item 必须使用 `conform=none`。
- 已知 Stream duration 时，source_range 不能越界。

### 12.2 Text Item

```json
{
  "id": "subtitle-001",
  "type": "text",
  "name": "Opening subtitle",
  "track_id": "track-s1",
  "text": "Movix v2",
  "timeline_start": "1",
  "duration": "2",
  "metadata": {}
}
```

字段：

```text
text  必填，字幕文本
```

规则：

- Text Item 只能放入 `subtitle` Track。
- `text` 必须是字符串，可以为空。
- v0.1 不定义字幕样式。

## 13. 完整示例

```json
{
  "schema": "movix.plan.v0.1",
  "project": {
    "id": "project-demo",
    "name": "Demo Project"
  },
  "assets": [
    {
      "id": "asset-camera-a",
      "name": "Camera A",
      "uri": "media/camera-a.mp4",
      "streams": [
        {
          "id": "video-0",
          "kind": "video",
          "duration": "20",
          "frame_rate": { "numerator": 25, "denominator": 1 }
        },
        {
          "id": "audio-0",
          "kind": "audio",
          "duration": "20",
          "sample_rate": 48000
        }
      ]
    }
  ],
  "timeline": {
    "id": "timeline-main",
    "name": "Main",
    "edit_rate": { "numerator": 25, "denominator": 1 },
    "tracks": [
      { "id": "track-v1", "name": "V1", "kind": "video" },
      { "id": "track-a1", "name": "A1", "kind": "audio" },
      { "id": "track-s1", "name": "S1", "kind": "subtitle" }
    ],
    "items": [
      {
        "id": "clip-v1-001",
        "type": "media",
        "name": "Hero shot",
        "track_id": "track-v1",
        "asset_id": "asset-camera-a",
        "stream_id": "video-0",
        "source_start": "5",
        "timeline_start": "0",
        "duration": "4",
        "conform": "none"
      },
      {
        "id": "clip-a1-001",
        "type": "media",
        "name": "Camera audio",
        "track_id": "track-a1",
        "asset_id": "asset-camera-a",
        "stream_id": "audio-0",
        "source_start": "5",
        "timeline_start": "0",
        "duration": "4"
      },
      {
        "id": "subtitle-001",
        "type": "text",
        "name": "Opening subtitle",
        "track_id": "track-s1",
        "text": "Movix v2",
        "timeline_start": "1",
        "duration": "2"
      }
    ]
  }
}
```

该计划编译后应得到：

```text
Project project-demo
└── Timeline timeline-main
    ├── Track track-v1 video
    │   └── MediaClip clip-v1-001 [0s, 4s)
    ├── Track track-a1 audio
    │   └── MediaClip clip-a1-001 [0s, 4s)
    └── Track track-s1 subtitle
        └── TextClip subtitle-001 [1s, 3s)
```

## 14. Compiler 行为

Timeline Compiler v0.1 应按以下顺序处理：

1. 解析并校验顶层 `schema`。
2. 解析 Project 声明，创建 `Project`。
3. 解析所有 Asset 和 Stream，添加到 Project。
4. 创建主 Timeline。
5. 按 `tracks` 列表顺序创建 Track。
6. 按 `items` 列表顺序插入 MediaClip 和 TextClip。
7. 设置 main Timeline。
8. 调用 `project.validate()`。
9. 返回 Timeline Core `Project`。

Compiler 不允许：

- 绕过 Core API 直接构造非法内部状态。
- 自动改变用户提供的 ID。
- 自动移动片段以解决重叠。
- 自动改变 duration 以解决越界。
- 自动选择缺失的 track、asset 或 stream。
- 自动把 float 时间四舍五入为合法时间。

## 15. 错误规则

Compiler 遇到非法计划时必须失败，并返回结构化错误。

建议错误来源：

- Plan 结构错误：`invalid_project`
- Asset 声明错误：`invalid_asset`
- Timeline 声明错误：`invalid_timeline`
- Track 声明错误：`invalid_track`
- Clip 声明错误：`invalid_clip`
- 时间格式错误：`invalid_time`
- 时间范围错误：`invalid_time_range`
- 重复 ID：`duplicate_id`
- 引用不存在：`entity_not_found`
- 轨道类型不匹配：`track_type_mismatch`
- 同轨重叠：`clip_overlap`
- 源范围越界：`source_out_of_bounds`
- 帧率不兼容且未声明 conform：`conform_required`
- 不支持的计划能力：`unsupported_operation`

错误应包含 path，例如：

```text
timeline.items[2].source_start
assets[0].streams[1].sample_rate
timeline.tracks[0].kind
```

调用方应根据错误 code 判断类型，不解析 message。

## 16. Metadata 规则

Plan 可以为 Project、Asset、Stream、Timeline、Track 和 Item 声明 metadata。

metadata 规则与 Timeline Core 一致：

- 只能包含 JSON 可序列化值。
- 顶层键必须使用命名空间。
- `movix.*` 为 Movix 官方保留。
- 第三方插件使用 `plugin.<plugin_id>`。
- 外部格式适配器使用 `adapter.<format_name>`。

推荐 AI 计划追踪信息：

```json
{
  "movix.ai": {
    "plan_item_id": "scene-01",
    "role": "opening"
  }
}
```

Compiler 可以原样复制合法 metadata，但不能把 Core 必须理解的基础语义只放在 metadata 中。

## 17. AI 输出建议

AI Planner 后续输出 Simple Plan JSON 时，应遵循：

- 输出明确 ID。
- 输出明确 track_id。
- 输出明确 asset_id 和 stream_id。
- 输出明确 timeline_start、source_start 和 duration。
- 使用字符串表示小数秒，不使用 JSON float。
- 不输出 UI 坐标。
- 不输出 Core v0.1 不支持的类型。

AI 可以在 metadata 中保存解释性信息，但 Compiler 不应依赖自然语言解释来补全缺失字段。

## 18. v0.1 验收场景

Timeline Compiler v0.1 完成前，至少需要固定以下测试：

1. 一个包含视频、音频和字幕的合法 Plan 可以编译为 Project。
2. 编译结果通过 `project.validate()`。
3. 编译结果可以 `save_json()` 后再 `load_json()`，并保持结构一致。
4. JSON float 时间被拒绝。
5. 缺失 schema 被拒绝。
6. 未知 schema 被拒绝。
7. 重复 Asset、Track 或 Item ID 被拒绝。
8. Item 引用不存在的 Track 被拒绝。
9. Media Item 引用不存在的 Asset 或 Stream 被拒绝。
10. Media Item 放入错误类型 Track 被拒绝。
11. Text Item 放入非 subtitle Track 被拒绝。
12. 同一 Track 内重叠 Item 被拒绝。
13. source_range 超出已知 Stream duration 被拒绝。
14. 不兼容视频帧率且 `conform=none` 被拒绝。
15. 未支持的 Item type 被拒绝。

媒体 locator 编译边界还必须覆盖：

16. `assets[0].uri = "media/camera-a.mp4"` 在 Windows/POSIX `ProjectDocumentContext` 下只相对 document directory 解析，不能相对 Plan 文件或 cwd。
17. `assets[0].uri = "../media/camera-a.mp4"` 可以得到 document directory 外的 local target；后续 v0.4 writer 必须写 `absolute_local`，不写越界 `project_relative`。
18. raw Windows/POSIX absolute path 和合法 `file:` URI 均得到 local target；解析结果不依赖 compiler 宿主平台。
19. unknown scheme、不能安全解释的`file:`、drive-relative path、NUL或其他unsupported locator均以`INVALID_ASSET`、`assets[0].uri`、`details["locator_reason"] == "unsupported_locator"`拒绝，不创建compatibility target。
20. 缺少或错误类型的 `project_document_context` 是 `TypeError`；context 值不合法则是 `INVALID_ASSET`、`assets[0].uri`、`context_invalid`。
21. Plan不含`uri_kind`或`expected_media_baseline`；新建Asset baseline固定为`None`，compiler不访问filesystem、不probe、不建立baseline；后继Preview/Export以fresh完整observation完成首次admission。
22. Save As改变target document bytes时，compiler形成的 semantic target、semantic snapshot、history、dirty和Project revision不变。

## 19. 未来扩展边界

后续版本可以扩展：

- 多 Timeline。
- 分组场景结构。
- 自动轨道创建策略。
- 素材角色和标签选择。
- 音乐铺底与 ducking 计划。
- 转场计划。
- 字幕样式。
- 模板参数。
- YAML 输入。
- OTIO 适配器。

这些能力必须通过新字段或新 schema 版本引入，不能改变 `movix.plan.v0.1` 的既有语义。

## 20. v0.1 设计决策摘要

- Plan 是 Compiler 输入，不是 Project 持久化格式。
- v0.1 只支持一个主 Timeline。
- 时间用精确值，不使用 float。
- Track 显式声明，顺序由列表决定。
- Item 显式引用 Track。
- Media Item 显式引用 AssetStream。
- duration 是唯一长度来源，不支持 timeline_end。
- Compiler 只生成 Core 当前支持的 MediaClip 和 TextClip。
- 非法计划失败，不自动修复。
- 编译结果必须通过 Timeline Core 校验。
