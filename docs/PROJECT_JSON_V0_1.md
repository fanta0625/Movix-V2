# Project JSON v0.1 规格

## 1. 文档状态

- 状态：v0.1-alpha 文本契约
- 目标模块：Timeline Core Project Format
- schema：`movix.project.v0.1`
- 对应 API：`Project.to_dict()`、`Project.from_dict()`、`Project.save_json()`、`Project.load_json()`

本文定义 Movix v2 第一阶段的工程保存 JSON 格式。Project JSON 是 Timeline Core `Project` 的持久化表示，用于保存和重新打开可编辑工程。

Project JSON 不是 AI Plan 格式，也不是 `.movix` ZIP 容器格式。

```text
Timeline Core Project
        ↓
Project JSON v0.1
        ↓
重新加载为 Timeline Core Project
```

## 2. 核心目标

Project JSON v0.1 的目标是：

> 无损保存 Timeline Core v0.1 的 Project，并能重新加载为语义等价、可继续编辑的 Project。

v0.1 必须保存：

1. Project 基础信息。
2. Asset 与 AssetStream。
3. Timeline 与 edit_rate。
4. Track 顺序与类型。
5. MediaClip 和 TextClip。
6. source_range 与 timeline_range。
7. conform 策略。
8. main_timeline_id。
9. metadata。

## 3. 非目标

Project JSON v0.1 不包含：

- AI Prompt 或 AI 推理过程。
- Simple Plan JSON 的编译意图。
- UI 坐标、选区、滚动位置和缩放状态。
- 视频解码缓存、缩略图缓存和波形缓存。
- `.movix` ZIP 容器结构。
- 媒体文件内嵌。
- 转场、特效、关键帧、变速和嵌套时间线。
- OpenTimelineIO、FCPXML 或其他外部工程格式类型。

后续 `.movix` 可以是 ZIP 容器，内部包含 Project JSON、缓存和附加资源；但 v0.1 只定义单个 JSON 工程文件。

## 4. 与 Simple Plan JSON 的区别

Project JSON：

- 保存 Timeline Core 的完整工程状态。
- 由 `Project.to_dict()` 或 `Project.save_json()` 生成。
- 重新加载后应恢复同一个可编辑工程。
- 结构更接近 Core 模型。

Simple Plan JSON：

- 是 Timeline Compiler 的输入。
- 描述“想如何生成工程”。
- 可以更适合 AI 或脚本手写。
- 编译后才得到 Timeline Core `Project`。

两者不能互相替代。Simple Plan JSON 的 `timeline.items[]` 是待编译指令；Project JSON 的 `timelines[].tracks[].items[]` 是已经合法化的 Core 工程状态。

## 5. 顶层结构

规范输出结构：

```json
{
  "schema": "movix.project.v0.1",
  "id": "project-demo",
  "name": "Demo Project",
  "main_timeline_id": "timeline-main",
  "metadata": {},
  "assets": [],
  "timelines": []
}
```

字段：

```text
schema            必填，固定为 "movix.project.v0.1"
id                必填，Project ID
name              必填，Project 名称
main_timeline_id  必填，可为 null
metadata          必填，Project metadata；无内容时为 {}
assets            必填，Asset 数组
timelines         必填，Timeline 数组
```

加载规则：

- `schema` 缺失或不是字符串时失败。
- `schema` 不等于 `movix.project.v0.1` 时返回 `unsupported_operation`。
- `main_timeline_id` 可以为 null。
- `main_timeline_id` 非 null 时必须引用存在的 Timeline。
- `assets` 和 `timelines` 必须是数组。

## 6. Time

Project JSON 中所有 `Time` 都使用对象形式，不使用字符串或 JSON 数字：

```json
{
  "value": 5,
  "timescale": 1
}
```

语义：

```text
seconds = value / timescale
```

规则：

- `value` 必须是整数。
- `timescale` 必须是正整数。
- 不允许 JSON float。
- 不允许 bool 作为整数。
- 实体中的 TimeRange start 不得小于 0。
- duration 必须大于 0。

示例：

```json
{ "value": 5, "timescale": 1 }
```

```json
{ "value": 1001, "timescale": 30000 }
```

## 7. FrameRate

帧率使用对象形式：

```json
{
  "numerator": 25,
  "denominator": 1
}
```

规则：

- `numerator` 必须是正整数。
- `denominator` 必须是正整数。
- 不允许 JSON float。
- 不允许 bool 作为整数。
- Project JSON 规范输出始终包含 `denominator`。

示例：

```json
{ "numerator": 30000, "denominator": 1001 }
```

## 8. TimeRange

时间范围使用对象形式：

```json
{
  "start": { "value": 0, "timescale": 1 },
  "duration": { "value": 4, "timescale": 1 }
}
```

语义与 Core 一致：

```text
[start, start + duration)
```

规则：

- `start` 必须是 Time 对象。
- `duration` 必须是 Time 对象。
- `duration` 必须大于 0。
- 实体中的 `start` 不得小于 0。
- Project JSON 不保存 end，end 始终由 start + duration 计算。

## 9. Metadata

所有实体都可以包含 metadata。

规范输出中，metadata 字段始终存在；无内容时为 `{}`。

规则：

- metadata 必须是 JSON object。
- metadata 值只能包含 JSON 可序列化值。
- NaN、Infinity 和循环结构非法。
- 顶层键必须使用命名空间。
- `movix.*` 为 Movix 官方保留。
- 第三方插件使用 `plugin.<plugin_id>`。
- 外部格式适配器使用 `adapter.<format_name>`。

示例：

```json
{
  "movix.ai": {
    "plan_item_id": "scene-01"
  },
  "adapter.otio": {},
  "plugin.auto_caption": {}
}
```

Core 必须理解的基础语义不能只存放在 metadata 中。

## 10. Asset

结构：

```json
{
  "id": "asset-camera-a",
  "name": "Camera A",
  "uri": "media/camera-a.mp4",
  "metadata": {},
  "streams": []
}
```

字段：

```text
id        必填，Asset ID
name      必填，Asset 名称
uri       必填，媒体 URI
metadata  必填，Asset metadata
streams   必填，AssetStream 数组
```

规则：

- Asset ID 在 Project 内唯一。
- `name` 必须是字符串。
- `uri` 必须是非空字符串。
- `uri` 只是定位信息，Core 不读取文件。
- `streams` 至少包含一个 Stream。
- Stream ID 在所属 Asset 内唯一。

## 11. AssetStream

AssetStream 是封闭联合类型：

```text
VideoStream | AudioStream
```

### 11.1 VideoStream

结构：

```json
{
  "kind": "video",
  "id": "video-0",
  "duration": { "value": 20, "timescale": 1 },
  "frame_rate": { "numerator": 25, "denominator": 1 },
  "metadata": {}
}
```

字段：

```text
kind        必填，固定为 "video"
id          必填，Stream ID
duration    必填，Time 或 null
frame_rate  必填，FrameRate 或 null
metadata    必填，VideoStream metadata
```

规则：

- duration 为 null 表示未知。
- duration 非 null 时必须大于 0。
- frame_rate 为 null 表示未知。
- frame_rate 非 null 时必须是合法 FrameRate。

### 11.2 AudioStream

结构：

```json
{
  "kind": "audio",
  "id": "audio-0",
  "duration": { "value": 20, "timescale": 1 },
  "sample_rate": 48000,
  "metadata": {}
}
```

字段：

```text
kind         必填，固定为 "audio"
id           必填，Stream ID
duration     必填，Time 或 null
sample_rate  必填，正整数或 null
metadata     必填，AudioStream metadata
```

规则：

- duration 为 null 表示未知。
- duration 非 null 时必须大于 0。
- sample_rate 为 null 表示未知。
- sample_rate 非 null 时必须是正整数。

## 12. Timeline

结构：

```json
{
  "id": "timeline-main",
  "name": "Main",
  "edit_rate": { "numerator": 25, "denominator": 1 },
  "metadata": {},
  "tracks": []
}
```

字段：

```text
id         必填，Timeline ID
name       必填，Timeline 名称
edit_rate  必填，FrameRate
metadata   必填，Timeline metadata
tracks     必填，Track 数组
```

规则：

- Timeline ID 在 Project 内唯一。
- `edit_rate` 必须合法。
- Timeline 时长不保存，由 Clip 的最大 timeline_range.end 计算。
- 空 Timeline 合法。
- v0.1 不支持 Timeline 引用另一个 Timeline。

## 13. Track

结构：

```json
{
  "id": "track-v1",
  "name": "V1",
  "kind": "video",
  "metadata": {},
  "items": []
}
```

字段：

```text
id        必填，Track ID
name      必填，Track 名称
kind      必填，video | audio | subtitle
metadata  必填，Track metadata
items     必填，TimelineItem 数组
```

规则：

- Track ID 在所属 Timeline 内唯一。
- Track 顺序由 `tracks` 数组顺序决定。
- `kind` 只能是 `video`、`audio` 或 `subtitle`。
- video Track 和 audio Track 只能包含 MediaClip。
- subtitle Track 只能包含 TextClip。
- 同一 Track 内 Item 不允许重叠。
- 规范输出中 items 按 `(timeline_range.start, item.id)` 稳定排序。

## 14. TimelineItem

v0.1 只支持两种 Item：

```text
media
text
```

新增 Item 类型必须提升 schema 版本。

### 14.1 MediaClip

结构：

```json
{
  "type": "media",
  "id": "clip-v1-001",
  "name": "Hero shot",
  "asset_id": "asset-camera-a",
  "stream_id": "video-0",
  "source_range": {
    "start": { "value": 5, "timescale": 1 },
    "duration": { "value": 4, "timescale": 1 }
  },
  "timeline_range": {
    "start": { "value": 0, "timescale": 1 },
    "duration": { "value": 4, "timescale": 1 }
  },
  "conform": "none",
  "metadata": {}
}
```

字段：

```text
type            必填，固定为 "media"
id              必填，Clip ID
name            必填，Clip 名称
asset_id        必填，引用 Asset
stream_id       必填，引用 AssetStream
source_range    必填，TimeRange
timeline_range  必填，TimeRange
conform         必填，none | nearest_frame
metadata        必填，MediaClip metadata
```

规则：

- Clip ID 在所属 Timeline 内唯一。
- `asset_id` 必须引用存在的 Asset。
- `stream_id` 必须引用该 Asset 内存在的 Stream。
- Track 类型必须与 Stream 类型匹配。
- `source_range.duration == timeline_range.duration`。
- 已知 Stream duration 时，source_range 不能越界。
- 视频 Clip 的 timeline_range 边界必须对齐 Timeline edit_rate。
- `conform=none` 时，已知视频源 frame_rate 必须与 Timeline edit_rate 兼容，source_range 边界也必须对齐源帧。
- 不兼容视频源必须使用显式支持的 conform 策略。
- 音频 Clip 必须使用 `conform=none`。

### 14.2 TextClip

结构：

```json
{
  "type": "text",
  "id": "subtitle-001",
  "name": "Opening subtitle",
  "text": "Movix v2",
  "timeline_range": {
    "start": { "value": 1, "timescale": 1 },
    "duration": { "value": 2, "timescale": 1 }
  },
  "metadata": {}
}
```

字段：

```text
type            必填，固定为 "text"
id              必填，Clip ID
name            必填，Clip 名称
text            必填，字幕文本
timeline_range  必填，TimeRange
metadata        必填，TextClip metadata
```

规则：

- TextClip 只能位于 subtitle Track。
- `text` 必须是字符串，可以为空。
- v0.1 不保存字体、位置、动画或样式。

## 15. 完整示例

```json
{
  "schema": "movix.project.v0.1",
  "id": "project-demo",
  "name": "Demo Project",
  "main_timeline_id": "timeline-main",
  "metadata": {},
  "assets": [
    {
      "id": "asset-camera-a",
      "name": "Camera A",
      "uri": "media/camera-a.mp4",
      "metadata": {},
      "streams": [
        {
          "kind": "video",
          "id": "video-0",
          "duration": { "value": 20, "timescale": 1 },
          "frame_rate": { "numerator": 25, "denominator": 1 },
          "metadata": {}
        },
        {
          "kind": "audio",
          "id": "audio-0",
          "duration": { "value": 20, "timescale": 1 },
          "sample_rate": 48000,
          "metadata": {}
        }
      ]
    }
  ],
  "timelines": [
    {
      "id": "timeline-main",
      "name": "Main",
      "edit_rate": { "numerator": 25, "denominator": 1 },
      "metadata": {},
      "tracks": [
        {
          "id": "track-v1",
          "name": "V1",
          "kind": "video",
          "metadata": {},
          "items": [
            {
              "type": "media",
              "id": "clip-v1-001",
              "name": "Hero shot",
              "asset_id": "asset-camera-a",
              "stream_id": "video-0",
              "source_range": {
                "start": { "value": 5, "timescale": 1 },
                "duration": { "value": 4, "timescale": 1 }
              },
              "timeline_range": {
                "start": { "value": 0, "timescale": 1 },
                "duration": { "value": 4, "timescale": 1 }
              },
              "conform": "none",
              "metadata": {}
            }
          ]
        },
        {
          "id": "track-a1",
          "name": "A1",
          "kind": "audio",
          "metadata": {},
          "items": [
            {
              "type": "media",
              "id": "clip-a1-001",
              "name": "Camera audio",
              "asset_id": "asset-camera-a",
              "stream_id": "audio-0",
              "source_range": {
                "start": { "value": 5, "timescale": 1 },
                "duration": { "value": 4, "timescale": 1 }
              },
              "timeline_range": {
                "start": { "value": 0, "timescale": 1 },
                "duration": { "value": 4, "timescale": 1 }
              },
              "conform": "none",
              "metadata": {}
            }
          ]
        },
        {
          "id": "track-s1",
          "name": "S1",
          "kind": "subtitle",
          "metadata": {},
          "items": [
            {
              "type": "text",
              "id": "subtitle-001",
              "name": "Opening subtitle",
              "text": "Movix v2",
              "timeline_range": {
                "start": { "value": 1, "timescale": 1 },
                "duration": { "value": 2, "timescale": 1 }
              },
              "metadata": {}
            }
          ]
        }
      ]
    }
  ]
}
```

## 16. API 契约

Python API：

```python
from movix.core import Project, PROJECT_JSON_SCHEMA

data = project.to_dict()
restored = Project.from_dict(data)

project.save_json("project.movix.json")
loaded = Project.load_json("project.movix.json")
```

契约：

- `to_dict()` 返回 Project JSON v0.1 字典。
- `from_dict()` 从 Project JSON v0.1 构建 Project。
- `save_json(path)` 使用 UTF-8 写入 JSON 文本。
- `load_json(path)` 使用 UTF-8 读取 JSON 文本。
- 保存时 JSON 使用 2 空格缩进。
- 保存时 `ensure_ascii=False`，允许 metadata 和名称中保留 Unicode。
- 重新加载后，`loaded.to_dict()` 应与原始 `project.to_dict()` 等价。

## 17. 加载与校验

加载 Project JSON 时必须：

1. 校验顶层 schema。
2. 创建 Project。
3. 添加 Asset 和 Stream。
4. 创建 Timeline。
5. 按 Track 数组顺序创建 Track。
6. 按 Track 内 items 数组插入 Clip。
7. 设置 main_timeline_id。
8. 调用 `project.validate()`。
9. 返回合法 Project。

加载器不能：

- 绕过 Core API 构造非法状态。
- 自动修复非法 ID。
- 自动移动重叠 Clip。
- 自动调整不对齐时间。
- 自动补齐不存在的 Asset、Stream 或 Track。
- 自动忽略未知 Item 类型。

非法数据必须失败，而不是被静默修正。

## 18. 错误规则

Project JSON 解析失败时抛出 `CoreError`。

常见错误代码：

```text
invalid_project
invalid_asset
invalid_timeline
invalid_track
invalid_clip
invalid_time
invalid_time_range
invalid_metadata
duplicate_id
entity_not_found
entity_in_use
track_type_mismatch
clip_overlap
frame_misaligned
conform_required
unsupported_conform
unsupported_operation
source_out_of_bounds
```

错误应包含 path，便于 UI 或 CLI 定位问题。例如：

```text
schema
assets[0].streams[1].duration.value
timelines[0].tracks[2].items[0].timeline_range.start
main_timeline_id
```

调用方应使用 `CoreError.code` 判断错误类型，不解析 message。

## 19. 规范输出与宽松加载

`Project.to_dict()` 产生的是规范输出：

- 所有 metadata 字段都存在。
- 空 metadata 写为 `{}`。
- 未知 duration、frame_rate 或 sample_rate 写为 null。
- Time 始终为 `{ "value": int, "timescale": int }`。
- FrameRate 始终包含 numerator 和 denominator。
- Track 和 Item 顺序稳定。

`Project.from_dict()` 可以接受部分可选字段缺失，例如 metadata、未知 duration、未知 frame_rate 或未知 sample_rate。但只要数据进入 Core，最终输出会被规范化为 `to_dict()` 的结构。

## 20. v0.1 验收场景

实现完成前至少固定以下行为：

1. 空 Project 可保存和加载。
2. 包含 Asset、Timeline、Track、MediaClip 和 TextClip 的 Project 可往返。
3. `main_timeline_id` 为 null 时可往返。
4. `main_timeline_id` 指向不存在 Timeline 时失败。
5. 未知 schema 返回 `unsupported_operation`。
6. JSON float 时间字段返回 `invalid_time`。
7. 重复 Asset、Timeline、Track、Stream 或 Item ID 被拒绝。
8. MediaClip 引用不存在 Asset 或 Stream 被拒绝。
9. Track 类型与 Clip 类型不匹配被拒绝。
10. 同轨重叠 Clip 被拒绝。
11. source_range 越界被拒绝。
12. 不兼容视频帧率且未声明 conform 被拒绝。
13. metadata 非法命名空间被拒绝。
14. `save_json()` 后 `load_json()`，再 `to_dict()`，结构保持一致。

## 21. 未来扩展边界

后续版本可以新增：

- `.movix` ZIP 容器。
- 缩略图、波形和代理媒体缓存。
- 转场、特效、关键帧和变速。
- 嵌套时间线。
- OTIO 或 FCPXML 适配器 metadata。
- 工程版本迁移器。

新增 Core 语义字段必须提升 schema 版本。`movix.project.v0.1` 的既有字段语义不能被重定义。

## 22. v0.1 设计决策摘要

- Project JSON 是 Core 工程保存格式。
- Simple Plan JSON 是 Compiler 输入格式。
- `.movix` ZIP 容器不是 v0.1 的一部分。
- Time 使用对象形式，禁止 float。
- FrameRate 使用有理数对象。
- Track 顺序由数组顺序决定。
- Timeline 时长不保存，由内容计算。
- Item 只支持 MediaClip 和 TextClip。
- MediaClip 同时保存 source_range 和 timeline_range。
- 保存结果必须可重新加载并继续编辑。
- 非法工程数据必须失败，不自动修复。
