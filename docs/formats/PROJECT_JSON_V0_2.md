# Project JSON v0.2 规格

## 1. 文档状态

- 状态：v0.2 已实现格式契约（v0.9.1）
- 当前 schema：`movix.project.v0.2`
- legacy reader：`movix.project.v0.1`
- 对应 API：`Project.to_dict()`、`Project.from_dict()`、`Project.save_json()`、`Project.load_json()`
- 对应领域：`../core/TIMELINE_CORE_V0_2.md`
- 产品文件生命周期：`../app/DOCUMENT_LIFECYCLE_V0_1.md`

本文定义 Timeline Core v0.2 的规范持久化表示和 v0.1 单向迁移。`PROJECT_JSON_V0_1.md` 保留为历史格式契约，其既有字段语义不被重定义。

## 2. 目标与非目标

v0.2 无损保存：

- Stream presentation offset。
- 显式视频帧率状态和显示变换。
- Core Stream 到物理 container stream 的可选 binding。
- Timeline `AVClipLink`。
- 连续、精确的音频逻辑 source range。

Project JSON 仍不保存：

- PyAV/container/decoder/frame/packet 或文件句柄。
- 媒体探测过程、cadence probe mode 或诊断。
- UI、playhead、选中、缩放、窗口或播放器状态。
- editing history、undo/redo cursor、dirty 或保存基线。
- 物理 audio sample index、舍入结果或重采样决定。
- Simple Plan、AI 推理、缓存、代理、音频播放或导出状态。

## 3. Schema 与读写方向

```python
PROJECT_JSON_SCHEMA = "movix.project.v0.2"
PROJECT_JSON_LEGACY_SCHEMAS = ("movix.project.v0.1",)
PROJECT_JSON_SUPPORTED_SCHEMAS = (
    "movix.project.v0.2",
    "movix.project.v0.1",
)
```

固定方向：

```text
reader: v0.1 | v0.2 -> Core v0.2 Project
writer: Core v0.2 Project -> v0.2 only
```

不存在 v0.1 downgrade writer。加载 v0.1 不会自动改写源文件；只有调用方显式保存时才输出 v0.2。

### 3.1 `.movix` 产品扩展名

v0.12桌面产品默认使用：

```text
*.movix                  产品文件扩展名
movix.project.v0.2       文件内容schema
```

`.movix`不是第二套格式，不创建Project JSON v0.3，不使用ZIP，也不内嵌媒体、history或UI state。Core `load_json()`仍按内容schema判断，不按扩展名决定合法性。

产品app继续允许用户显式打开legacy v0.1与`.movix.json`文件；它们完整加载/迁移后在内存中是Core v0.2 Project，但两种普通Save结果必须区分：**clean legacy普通Save返回“无更改”且不执行I/O；dirty legacy普通Save返回Save As required并引导另存为小写`.movix`。两者都不得原地覆盖或迁移legacy源文件。** 产品扩展名判定在Windows/Linux共同使用casefold规则；v0.2内容若位于非`.movix`路径也按legacy产品来源处理。该澄清与当前Product、Document Lifecycle和代码一致，不新增compatibility路线，也不改变本文schema读写方向。

## 4. 顶层结构

规范输出：

```json
{
  "schema": "movix.project.v0.2",
  "id": "project-demo",
  "name": "Demo",
  "main_timeline_id": "timeline-main",
  "metadata": {},
  "assets": [],
  "timelines": []
}
```

顶层字段与 v0.1 相同。Time、FrameRate、TimeRange、metadata、Asset、Track、MediaClip 和 TextClip 的 JSON 基础形态继续继承 v0.1；本文只列出 v0.2 演进部分。

规范 writer 继续使用：

- UTF-8。
- `ensure_ascii=False`。
- 2 空格缩进。
- Time `{ "value": int, "timescale": positive-int }`，禁止 float 和 bool。
- FrameRate `{ "numerator": positive-int, "denominator": positive-int }`。

## 5. VideoStream v0.2

规范结构：

```json
{
  "kind": "video",
  "id": "video-main",
  "duration": { "value": 10, "timescale": 1 },
  "presentation_offset": { "value": 1, "timescale": 100 },
  "frame_rate_mode": "constant",
  "frame_rate": { "numerator": 30000, "denominator": 1001 },
  "display_transform": {
    "rotation_degrees_cw": 90,
    "mirrored_horizontally": false
  },
  "binding": {
    "type": "container_stream",
    "container_stream_index": 2,
    "kind": "video",
    "format_stream_id": 101
  },
  "metadata": {}
}
```

v0.2 新字段在规范输出中始终存在：

```text
presentation_offset
frame_rate_mode
display_transform
binding
```

规则：

- `presentation_offset` 必须是非负 Time。
- `frame_rate_mode` 只能是 `constant`、`variable`、`unknown`。
- `constant` 要求非空 `frame_rate`；其他 mode 要求 `frame_rate: null`。
- `display_transform` 两个字段都必须存在。
- unbound VideoStream 写 `binding: null`。
- `duration` 未知写 null，metadata 为空写 `{}`。

`variable` 示例：

```json
{
  "frame_rate_mode": "variable",
  "frame_rate": null
}
```

Project JSON 不保存 nominal、average、base 或 guessed rate，也不保存 cadence scan 请求。

## 6. AudioStream v0.2

规范结构：

```json
{
  "kind": "audio",
  "id": "audio-main",
  "duration": { "value": 10, "timescale": 1 },
  "presentation_offset": { "value": 0, "timescale": 1 },
  "sample_rate": 48000,
  "binding": null,
  "metadata": {}
}
```

规则：

- `presentation_offset` 和 `binding` 始终存在。
- sample rate 未知写 null；非空时必须是正整数。
- sample rate 不改变 Time JSON。AudioClip source range 始终保存原始精确有理时间，不换算成 sample index，不向前、向后或就近舍入。

例如 `30000/1001` 的一个 frame duration 可原样出现在 48 kHz AudioClip：

```json
{
  "start": { "value": 1001, "timescale": 30000 },
  "duration": { "value": 1001, "timescale": 30000 }
}
```

即使该 start 乘以 48000 不是整数，v0.2 仍是合法逻辑时间。

## 7. Container Stream Binding

非空 binding 的唯一 v0.2 结构：

```json
{
  "type": "container_stream",
  "container_stream_index": 2,
  "kind": "video",
  "format_stream_id": 101
}
```

字段：

| 字段 | 规则 |
| --- | --- |
| `type` | 固定 `container_stream` |
| `container_stream_index` | 容器全部流中的全局非负整数 index |
| `kind` | `video` 或 `audio`，必须与所属 Core Stream 一致 |
| `format_stream_id` | int 或 null；只作二次校验 |

Core Stream `id` 与 `container_stream_index` 是独立命名空间。reader 和未来媒体消费者不得解析 ID、使用 Stream 数组位置或按类型相对序号补 binding。

未知 `type` 返回 `unsupported_operation`。非空 binding 的字段非法或 kind 不匹配返回 `invalid_stream_binding`。reader 不忽略或降级非法非空 binding。

## 8. Video Display Transform

```json
{
  "rotation_degrees_cw": 270,
  "mirrored_horizontally": true
}
```

- rotation 只允许 0/90/180/270 整数。
- mirrored 必须是 JSON boolean。
- identity 也必须显式写为 `{ "rotation_degrees_cw": 0, "mirrored_horizontally": false }`。
- 原始 display matrix、任意角度、shear 或缩放不属于 v0.2 Project JSON。

## 9. Timeline `av_clip_links`

Timeline 规范结构演进为：

```json
{
  "id": "timeline-main",
  "name": "Main",
  "edit_rate": { "numerator": 25, "denominator": 1 },
  "metadata": {},
  "tracks": [],
  "av_clip_links": [
    {
      "id": "link-1",
      "video_clip_id": "clip-video",
      "audio_clip_id": "clip-audio"
    }
  ]
}
```

规则：

- `av_clip_links` 在 v0.2 规范输出中始终存在；无 link 写 `[]`。
- link 按 ID 排序。
- 成员使用稳定 Clip ID，不保存 Track index 或 Item 数组位置。
- link 没有 metadata 或 binding 字段。
- reader 在所有 Track/Clip 创建完成后创建 link，再执行完整 `project.validate()`。
- 缺失成员、重复成员、错误角色、不同 Asset、不同 Timeline range 或不同 Asset presentation range 都使整个加载失败。
- 两侧 Stream 可以 bound、unbound 或 mixed；binding presence 不影响 link 加载和校验。

## 10. 规范顺序

writer 使用确定顺序：

- Asset 和 Timeline 保持 Project 顺序。
- AssetStream 保持 Asset 顺序。
- Track 保持 Timeline 顺序。
- Track Item 按既有 `(timeline_range.start, item.id)` 顺序。
- `av_clip_links` 按 link ID。
- object 字段使用本文示例所示规范顺序。

调用方不应把 JSON object 字段顺序当作实体引用；稳定顺序只用于确定输出、diff 和测试。

## 11. v0.1 单向迁移

reader 识别 `schema == "movix.project.v0.1"` 后使用以下固定映射：

| v0.1 内容 | Core v0.2 内存值 |
| --- | --- |
| VideoStream `frame_rate != null` | `frame_rate_mode=constant`，保留 rate |
| VideoStream `frame_rate == null` | `frame_rate_mode=unknown` |
| 所有 Stream | `presentation_offset=Time.zero()` |
| 所有 Stream | `binding=None` |
| 所有 VideoStream | identity `VideoDisplayTransform` |
| 所有 Timeline | `av_clip_links=()` |
| audio source range | 保留原始合法 TimeRange，不量化 |

迁移明确禁止：

- 不从 Core Stream ID、数组顺序、URI、文件扩展名或 metadata 推断 binding。
- 不从同 Asset、相同 Timeline/source range 或 lookalike 字段推断 link。
- 不读取 v0.1 文档中的 v0.2 lookalike binding、offset、display transform 或 link 作为语义。
- 不访问媒体文件或自动修复引用、重叠、对齐或越界。

v0.1 输入仍须是其历史 schema 下合法的工程；例如 v0.1 已知 sample rate 的音频边界仍须满足 v0.1 sample-grid 规则。迁移后的 Core v0.2 Project 则使用连续音频逻辑时间，新编辑和 v0.2 保存不再受 sample-grid 限制。

加载成功后：

```python
project = Project.from_dict(v01_data)
assert project.to_dict()["schema"] == "movix.project.v0.2"
```

## 12. v0.2 加载与原子失败

加载顺序固定为：

1. 校验 schema 和顶层字段。
2. 解析并创建全部 Asset/Stream。
3. 创建 Timeline 和 Track。
4. 通过 Core API 插入全部 Clip。
5. 通过 Core API创建 `AVClipLink`。
6. 设置 main Timeline。
7. 执行完整 `project.validate()`。
8. 只返回完整合法 Project。

loader 不绕过 Core API、不返回部分 Project。非法 binding 或 link、未知 binding type、引用/时间/重叠错误都会抛出 `CoreError`。调用方已有的其他 Project 不受失败加载影响。

常见新增错误：

```text
invalid_stream_binding
invalid_av_link
unsupported_operation
```

错误 path 尽可能指向 JSON 字段，例如：

```text
assets[0].streams[0].binding.container_stream_index
assets[0].streams[0].display_transform.rotation_degrees_cw
timelines.timeline-main.av_clip_links.link-1
```

## 13. 完整最小示例

```json
{
  "schema": "movix.project.v0.2",
  "id": "project-linked",
  "name": "Linked A/V",
  "main_timeline_id": "timeline-main",
  "metadata": {},
  "assets": [
    {
      "id": "asset-1",
      "name": "Camera",
      "uri": "media/camera.mp4",
      "metadata": {},
      "streams": [
        {
          "kind": "video",
          "id": "video-main",
          "duration": { "value": 10, "timescale": 1 },
          "presentation_offset": { "value": 1, "timescale": 1 },
          "frame_rate_mode": "constant",
          "frame_rate": { "numerator": 25, "denominator": 1 },
          "display_transform": {
            "rotation_degrees_cw": 0,
            "mirrored_horizontally": false
          },
          "binding": {
            "type": "container_stream",
            "container_stream_index": 2,
            "kind": "video",
            "format_stream_id": null
          },
          "metadata": {}
        },
        {
          "kind": "audio",
          "id": "audio-main",
          "duration": { "value": 11, "timescale": 1 },
          "presentation_offset": { "value": 0, "timescale": 1 },
          "sample_rate": 48000,
          "binding": null,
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
              "id": "clip-video",
              "name": "",
              "asset_id": "asset-1",
              "stream_id": "video-main",
              "source_range": {
                "start": { "value": 1, "timescale": 1 },
                "duration": { "value": 2, "timescale": 1 }
              },
              "timeline_range": {
                "start": { "value": 0, "timescale": 1 },
                "duration": { "value": 2, "timescale": 1 }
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
              "id": "clip-audio",
              "name": "",
              "asset_id": "asset-1",
              "stream_id": "audio-main",
              "source_range": {
                "start": { "value": 2, "timescale": 1 },
                "duration": { "value": 2, "timescale": 1 }
              },
              "timeline_range": {
                "start": { "value": 0, "timescale": 1 },
                "duration": { "value": 2, "timescale": 1 }
              },
              "conform": "none",
              "metadata": {}
            }
          ]
        }
      ],
      "av_clip_links": [
        {
          "id": "link-1",
          "video_clip_id": "clip-video",
          "audio_clip_id": "clip-audio"
        }
      ]
    }
  ]
}
```

video 的 Asset presentation start 为 `1 + 1 = 2s`，audio 为 `0 + 2 = 2s`；Timeline range 和 duration 也相等，因此 link 合法。audio unbound 不影响该领域关系。

## 14. 验收场景

v0.2 格式测试至少固定：

1. 空 Project 和无 link Timeline 规范输出 v0.2。
2. constant/variable/unknown 三种视频状态的合法组合。
3. bound/unbound Stream、format ID null、display transform 和非零 offset 往返。
4. bound、unbound、mixed `AVClipLink` 往返。
5. v0.1 加载填充固定默认值，不推断新语义，再输出 v0.2。
6. 未知 binding type、非法非空 binding 和非法 link 失败。
7. `30000/1001 + 48 kHz` 音频逻辑 Time 原样保存和恢复。
8. 任一失败不修改调用方已有 Project，也不暴露部分加载结果。
