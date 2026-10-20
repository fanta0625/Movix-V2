# Movix v2 Project JSON v0.10

## 1. 状态与范围

- 唯一当前 reader/writer：movix.project.v0.10。
- 取代 v0.9；v0.9 及更早 schema 被结构化拒绝（project_format_unsupported_schema），不存在兼容 reader、migration、双 writer 或 fallback（ADR-0006）。
- v0.10 = v0.9 的复合 Clip/Element、Clip compositing、transition 与 effect stack 结构，加本契约定义的颜色字段。
- 持久 owner 是 movix.core：_project_codec.py、_clip_codec.py、_project_document_fields.py。字段细节由 Color Management Contract §3 拥有。

## 2. 顶层文档

    {
      "schema": "movix.project.v0.10",
      "id": "...",
      "name": "...",
      "metadata": {...},
      "assets": [...],
      "sequence": {...},
      "timeline": {...}
    }

顶层 closed 字段集合为 {schema, id, name, metadata, assets, sequence, timeline}。不属于该集合的字段一律拒绝。v0.9 的根级 color_interpretations 从未发布，不属于 v0.10。

## 3. sequence

    {
      "id": "...",
      "name": "...",
      "timeline_id": "...",
      "program_settings": {...},
      "markers": [...],
      "main_media_track_id": null,
      "color_interpretations": [...]
    }

closed 字段集合为 {id, name, timeline_id, program_settings, markers, main_media_track_id, color_interpretations}。

program_settings 增加 closed 的 color_intent：

    "program_settings": {
      "edit_rate": {...},
      "canvas": {...},
      "color_intent": {
        "primaries": "bt709",
        "transfer": "bt709",
        "matrix": "bt709",
        "output_range": "limited"
      }
    }

- color_intent 缺失时读为规范默认值 ProgramColorIntent()（BT.709 / limited）；这是同一 schema 内的 canonical default，不是兼容 reader。writer 总是输出该字段。
- 四个 token 都是 closed enum；未知/错误类型拒绝整个 document。

color_interpretations 是数组，元素为 closed mapping：

    {
      "asset_id": "...",
      "stream_id": "...",
      "primaries": "bt709",
      "transfer": "bt709",
      "matrix": "bt709",
      "range": "limited",
      "origin": "derived",
      "confirmed_fields": ["range"],
      "source_size_bytes": 123,
      "source_modified_time_ns": 456
    }

- (asset_id, stream_id) 在文档内唯一；目标必须是已声明的 video Stream。
- origin=derived 时 confirmed_fields 必须为空；origin=confirmed 时必须非空且元素唯一。
- source_size_bytes / source_modified_time_ns 为非负整数，绑定物理媒体 revision。
- 字段缺失时读为空数组（canonical empty set）；writer 总是输出数组。

## 4. Clip color

含至少一个视频 Element 的 Clip 增加 closed 的 color mapping：

    "color": {
      "exposure_stops":     {"numerator": 0, "denominator": 1},
      "contrast":           {"numerator": 1, "denominator": 1},
      "temperature_kelvin": {"numerator": 6500, "denominator": 1},
      "tint":               {"numerator": 0, "denominator": 1},
      "saturation":         {"numerator": 1, "denominator": 1}
    }

- 所有数值使用 canonical 最简有理数编码（分母 > 0，gcd(|n|, d) = 1）；不接受 float、字符串或非最简分式。
- 合法范围：exposure_stops [-5,5]；contrast [0,2]；temperature_kelvin [2000,10000]；tint [-100,100]；saturation [0,2]。
- 缺失 color 时读为中性 ClipColorAdjustments()；writer 总是输出。
- 无视频 Element 的 Clip 出现 color 一律拒绝（MISSING/INVALID_FIELD）。
- Clip 的 closed 字段集合为 {type, id, name, primary_element_id, timeline_range, compositing, effects, color, elements, metadata}。

## 5. 拒绝规则

reader 对以下情况拒绝整个 document，不猜、不降级、不隐式迁移：

- 非 v0.10 schema；
- 顶层/sequence/program_settings/color/interpretation 的未知或缺失 closed 字段；
- 非最简或越界有理数；
- 未知 primaries/transfer/matrix/range/origin/confirmed_fields token；
- 重复 (asset_id, stream_id)，或解释指向不存在的 Asset/Stream/非 video Stream；
- 无视频 Clip 携带 color，或 video Clip 的 compositing 缺失；
- 任何 Core 构造/mutation 不变量失败。

## 6. 语义快照

semantic snapshot 使用 movix.project.v0.10，并包含 Sequence 的 color_interpretations、ProgramSettings.color_intent 与每个视频 Clip 的 color。仅修改校色或解释必须被识别为 Project 内容变化，从而正确驱动 dirty/revision 与 active Export 冻结。

## 7. 迁移与 fixture

- 按 ADR-0006，开发期 fixture、vector 与 example 同批切到 v0.10；不提供 v0.9 reader。
- 受保护用户工程 test/测试用/test02.movix 不被读取、覆盖或迁移。
- 带附加用户内容的 fixture 只允许原地补 schema/字段，不得用批量生成脚本覆盖其附加内容。
