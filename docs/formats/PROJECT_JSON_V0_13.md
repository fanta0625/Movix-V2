# Project JSON v0.13

状态：**Historical / Superseded**。v0.13 由 [v0.14](PROJECT_JSON_V0_14.md) 取代（+ Clip-owned `lut`）；当前 writer 只写 `movix.project.v0.14`，reader 拒绝 v0.13 及更早文档（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`，[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。本文只作历史回看。

v0.13 = v0.12 + Clip-owned `time_map`。**除下述增量外，字段、顺序、闭合规则与语义与 [v0.12](PROJECT_JSON_V0_12.md) 完全一致**：本文只描述增量，其余字段的字段级表格仍以 v0.12 的章节为准（形状未变，只有 schema token 变化），语义由对应 Contract 拥有。语义 owner：[Clip 时间映射 Contract](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md)。

## 1. 增量：`timeline.tracks[].items[].time_map`

`type: "clip"` 文档新增一个**可选**字段 `time_map`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `time_map` | object，**省略**表示 1x | Clip 的唯一时间映射 |

- **省略该字段**即 identity（1x）。v0.12 文档的语义因此不改变，但 schema token 仍整体替换：reader 不接受 `movix.project.v0.12`。
- 元素时长：`elements[].source_range` 是**保留源窗口**，`elements[].clip_range` 是**播放节目窗口**；identity 下二者相等，`constant_speed` 下要求 `clip_range.duration × speed ≤ source_range.duration`，未播放的尾部小于一个被映射编辑帧（详见 [Contract §3.1](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md#31-core-不变量)）。
- `constant_speed` 的 `speed` 必须是已约分的正 `{numerator, denominator}`，落在 `[1/10, 16]`；`1/1` 不被写出（Core 规范化为省略）。
- `freeze` 不携带源时刻：持帧是 Video Element 的 `source_range.start`，其 `source_range.duration` 必须恰为一个源帧。
- 任何其他 `kind`、额外字段、非约分或越界 `speed`、以及违反 [Contract §3.1](../core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md#31-core-不变量) 的元素时长关系都是结构化格式错误。

```json
{
  "type": "clip",
  "id": "clip-a",
  "name": "Shot 01",
  "primary_element_id": "element-v",
  "timeline_range": {"start": {"value": 100, "timescale": 25}, "duration": {"value": 25, "timescale": 25}},
  "metadata": {},
  "elements": [
    {
      "kind": "video",
      "id": "element-v",
      "asset_id": "asset-1",
      "stream_id": "stream-v",
      "clip_range": {"start": {"value": 0, "timescale": 1}, "duration": {"value": 25, "timescale": 25}},
      "source_range": {"start": {"value": 50, "timescale": 25}, "duration": {"value": 50, "timescale": 25}},
      "conform": "none"
    }
  ],
  "compositing": {"transform": {"position_x": {"numerator": 0, "denominator": 1}, "position_y": {"numerator": 0, "denominator": 1}, "scale": {"numerator": 1, "denominator": 1}, "rotation_degrees_cw": {"numerator": 0, "denominator": 1}, "mirror_horizontal": false}, "opacity": {"numerator": 1, "denominator": 1}, "blend_mode": "normal", "animation": null},
  "effects": [],
  "color": {"exposure_stops": {"numerator": 0, "denominator": 1}, "contrast": {"numerator": 1, "denominator": 1}, "temperature_kelvin": {"numerator": 0, "denominator": 1}, "tint": {"numerator": 0, "denominator": 1}, "saturation": {"numerator": 1, "denominator": 1}},
  "time_map": {"kind": "constant_speed", "speed": {"numerator": 2, "denominator": 1}}
}
```

定格 Clip：

```json
{
  "kind": "clip",
  "id": "clip-freeze",
  "name": "Shot 01",
  "primary_element_id": "element-freeze",
  "timeline_range": {"start": {"value": 125, "timescale": 25}, "duration": {"value": 50, "timescale": 25}},
  "metadata": {},
  "elements": [
    {
      "kind": "video",
      "id": "element-freeze",
      "asset_id": "asset-1",
      "stream_id": "stream-v",
      "clip_range": {"start": {"value": 0, "timescale": 1}, "duration": {"value": 50, "timescale": 25}},
      "source_range": {"start": {"value": 75, "timescale": 25}, "duration": {"value": 1, "timescale": 25}},
      "conform": "none"
    }
  ],
  "compositing": {"transform": {"position_x": {"numerator": 0, "denominator": 1}, "position_y": {"numerator": 0, "denominator": 1}, "scale": {"numerator": 1, "denominator": 1}, "rotation_degrees_cw": {"numerator": 0, "denominator": 1}, "mirror_horizontal": false}, "opacity": {"numerator": 1, "denominator": 1}, "blend_mode": "normal", "animation": null},
  "effects": [],
  "color": {"exposure_stops": {"numerator": 0, "denominator": 1}, "contrast": {"numerator": 1, "denominator": 1}, "temperature_kelvin": {"numerator": 0, "denominator": 1}, "tint": {"numerator": 0, "denominator": 1}, "saturation": {"numerator": 1, "denominator": 1}},
  "time_map": {"kind": "freeze"}
}
```

## 2. 语义快照

`movix.core._project_snapshot` 的 schema token 同步为 `movix.project.v0.13`；`time_map` 随 Timeline 文档进入语义快照，因此变速/定格改变语义 revision。

## 3. 迁移

不存在迁移、兼容 reader 或双写。ADR-0006 允许在首次正式发布前做原子破坏性替换，旧文档被结构化拒绝。
