# Movix v2 Project JSON v0.11

## 1. 状态与范围

- 唯一当前 reader/writer：`movix.project.v0.11`。
- 取代 v0.10；v0.10 及更早 schema 被结构化拒绝（`project_format_unsupported_schema`），不存在兼容 reader、migration、双 writer 或 fallback（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。
- v0.11 = v0.10 的复合 Clip/Element、Clip compositing/effect/color、Sequence 输入颜色解释与 Program 颜色目标结构，加本契约定义的 **Caption Track**：`TrackKind.CAPTION`、Track-owned `caption` payload 与 `sequence.main_caption_track_id`；同时**删除** `TrackKind.SUBTITLE`、`ElementKind.SUBTITLE`、Subtitle-only Clip 与 `TextClip`。
- 持久 owner 是 `movix.core`：`_project_codec.py`、`_timeline_codec.py`、`_caption_codec.py`、`_clip_codec.py`、`_project_document_fields.py`。字段语义由 [Caption Contract](../captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md) §2/§3/§4 拥有。

## 2. 顶层文档

```json
{
  "schema": "movix.project.v0.11",
  "id": "...",
  "name": "...",
  "metadata": {},
  "assets": [],
  "sequence": {},
  "timeline": {}
}
```

顶层 closed 字段集合为 `{schema, id, name, metadata, assets, sequence, timeline}`；不属于该集合的字段一律拒绝。

## 3. sequence

```json
{
  "id": "...",
  "name": "...",
  "timeline_id": "...",
  "program_settings": {},
  "markers": [],
  "main_media_track_id": null,
  "main_caption_track_id": null,
  "color_interpretations": []
}
```

closed 字段集合为 `{id, name, timeline_id, program_settings, markers, main_media_track_id, main_caption_track_id, color_interpretations}`。

- `main_caption_track_id` 是主要 Caption Track 的持久身份，可为 `null`（表示“不显示/不交付字幕”）。非 null 时必须指向同一 document 中 `kind: "caption"` 的 Track。
- 主要轨只由用户显式选择或清除，不由文件名、系统 locale、轨道顺序或唯一轨推导。
- `program_settings` 与 `color_interpretations` 的 v0.10 形状不变（见 [Project JSON v0.10](PROJECT_JSON_V0_10.md) §3）。

## 4. timeline / tracks

`timeline.tracks[]` 的 `kind` closed token 现在是 `"media"` 与 `"caption"`。

Caption Track（`kind: "caption"`）：

```json
{
  "id": "track-s1",
  "name": "S1",
  "kind": "caption",
  "locked": false,
  "sync_locked": true,
  "muted": false,
  "soloed": false,
  "audio_level_db": {"numerator": 0, "denominator": 1},
  "metadata": {},
  "items": [],
  "caption": {
    "language": "zh-CN",
    "style": {
      "font": {"family": "Inter", "weight": 400, "italic": false},
      "size_fraction": {"numerator": 3, "denominator": 50},
      "color": {"red": 255, "green": 255, "blue": 255, "alpha": 255},
      "alignment": "center",
      "outline": {
        "enabled": true,
        "width_fraction": {"numerator": 1, "denominator": 500},
        "color": {"red": 0, "green": 0, "blue": 0, "alpha": 255}
      },
      "shadow": {
        "enabled": false,
        "offset_x_fraction": {"numerator": 3, "denominator": 1000},
        "offset_y_fraction": {"numerator": 3, "denominator": 1000},
        "color": {"red": 0, "green": 0, "blue": 0, "alpha": 160}
      },
      "background": {
        "enabled": false,
        "color": {"red": 0, "green": 0, "blue": 0, "alpha": 160},
        "padding_fraction": {"numerator": 1, "denominator": 125}
      },
      "position": {
        "x_fraction": {"numerator": 1, "denominator": 2},
        "y_fraction": {"numerator": 9, "denominator": 10}
      },
      "max_width_fraction": {"numerator": 4, "denominator": 5}
    },
    "cues": [
      {
        "id": "cue-1",
        "text": "第一句\nsecond line",
        "timeline_range": {
          "start": {"numerator": 1, "denominator": 1},
          "duration": {"numerator": 2, "denominator": 1}
        }
      }
    ]
  }
}
```

- `tracks[]` 元素的 closed 字段集合对两种 kind 相同：`{id, name, kind, locked, sync_locked, muted, soloed, audio_level_db, metadata, caption, items}`。reader 要求全部字段存在，`caption` 可以为 `null`。
- Caption Track 的取值约束：`caption` 必须是完整 caption payload；`items` 必须为空数组；`muted`/`soloed` 必须为 `false`；`audio_level_db` 必须为 0。违反任一条拒绝整个 document（`INVALID_TRACK` / `TRACK_TYPE_MISMATCH`）。
- Media Track 的 `caption` 必须为 `null`；非 null 拒绝。
- `caption` closed 字段集合为 `{language, style, cues}`；`style` 为 `{font, size_fraction, color, alignment, outline, shadow, background, position, max_width_fraction}`；`cues` 元素为 `{id, text, timeline_range}`，三者都是 closed 集合。
- `language` 是 BCP-47 形状标记（`[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*`，≤ 35 字符），writer 输出规范化大小写拼写（主语言小写、4 字母 script 首字母大写、2 字母 region 大写）。
- 所有 `*_fraction` 使用 canonical 最简有理数编码（分母 > 0，`gcd(|n|, d) = 1`），不接受 float、字符串或非最简分式。合法范围（闭区间）：`size_fraction` [1/200, 1/5]；`outline.width_fraction` [0, 1/50]；`shadow.offset_x/y_fraction` [-1/10, 1/10]；`background.padding_fraction` [0, 1/10]；`position.x/y_fraction` [0, 1]；`max_width_fraction` [1/10, 1]。
- `alignment` closed token 为 `left` / `center` / `right`；`font.weight` 为 100..900 步长 100 的整数；颜色各通道为 0..255 整数。
- cue `text` 非空、无控制字符（`\n` 允许）、≤ 2048 字符；`timeline_range` 非空（duration > 0）且 `start`/`end` 与 `program_settings.edit_rate` 帧对齐。
- 同一 Caption Track 内 cue `id` 唯一，按 `(start, id)` 输出，任意两条不重叠。
- `primary_element_id`/`elements` 不适用于 Caption Track：字幕由 Track 拥有，不是 Clip element。

## 5. Clip 与 Element

`Clip.elements[]` 的 `kind` closed token 只剩 `"video"` 与 `"audio"`。Subtitle-only Clip、`ElementKind.SUBTITLE` 与旧 `TextClip.type` 从格式中整体删除；reader 遇到 `"subtitle"` element 或 subtitle-only Clip 一律拒绝（`INVALID_FIELD`/`INVALID_CLIP`），不做迁移或降级。

## 6. 拒绝规则

reader 对以下情况拒绝整个 document，不猜、不降级、不隐式迁移：

- 非 v0.11 schema；
- 顶层/sequence/program_settings/track/caption/style/cue 的未知或缺失 closed 字段；
- `kind` 为 `subtitle`、`audio`、`video` 或其他非 `media`/`caption` token；
- Caption Track 缺失 `caption`，或 Media Track 携带 `caption`；
- `main_caption_track_id` 指向不存在的 Track 或非 Caption Track；
- 非最简或越界的 fraction、越界颜色通道、非法 font weight；
- 非法 BCP-47 形状标记；
- cue 文本为空/超长/含控制字符、范围非正、未帧对齐、`id` 重复或同轨重叠（`CAPTION_OVERLAP`）；
- 任何 Core 构造/mutation 不变量失败。

## 7. 语义快照

semantic snapshot 使用 `movix.project.v0.11`，包含 `sequence.main_caption_track_id` 与每条 Caption Track 的 `caption`（语言、样式、全部 cue）。仅修改字幕文本、时间、样式或主要轨选择必须被识别为 Project 内容变化，从而正确驱动 dirty/revision 与 active Export 冻结。

## 8. 迁移与 fixture

- 按 ADR-0006，开发期 fixture、vector 与 example 同批切到 v0.11；不提供 v0.10 reader，也不保留双写。
- 受保护用户工程 `test/测试用/test02.movix` 不被读取、覆盖或迁移。
- 带附加用户内容的 fixture 只允许原地补 schema/字段，不得用批量生成脚本覆盖其附加内容。
- 生成器：`tests/fixtures/media/generate_project_fixtures.py` 与 `tests/vectors/**` 的同批更新是唯一 fixture 入口。
