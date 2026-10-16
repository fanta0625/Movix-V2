# Project JSON v0.5 Contract

## 1. 状态与 owner

- 契约版本：`movix.project_json.v0.5`。
- schema：`movix.project.v0.5`。
- 状态：**Historical / Superseded**。v0.5 不再是生产 reader/writer；当前唯一生产格式为 [Project JSON v0.6](PROJECT_JSON_V0_6.md)，v0.5 及更早文档被结构化拒绝。本节及以下内容只在调查迁移理由时读取。每 Clip 至多一个视频 Element、任意个 Audio Element；多视频 Element 与后续能力分层见 [Core §15.11–15.13](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)。
- 目标 owner：`movix.core` 拥有字段、规范编码与唯一 v0.5 reader/writer；`movix.app` 只提供 source/target document context 并协调原子发布。
- 直接取代：[Project JSON v0.4](PROJECT_JSON_V0_4.md) 的 `av_clip_links`、`TrackKind`、`items` 与 `main_video_track_id`。未在本节改写的 v0.4 条款（顶层 closed 字段集合、Asset、expected baseline、locator/context、Save As、错误边界、独立音频表示）继续有效并作为本格式的一部分被引用，不复制第二份。
- 产品锚点：[Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) `TE-REQ-139`–`TE-REQ-155`、`TE-SC-056`–`TE-SC-062`。
- 上位决定：[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。
- Core 领域规则：[Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)。

v0.5 是首次正式发布前的一次破坏性 schema 切换。按 ADR-0006，不提供 v0.4 reader、migration、兼容字段、schema selector 或 fallback；v0.4 `.movix` 文件在本切换后不再被产品 reader 接受。

## 2. 与 v0.4 的差异总览

| 位置 | v0.4 | v0.5 |
| --- | --- | --- |
| 顶层 `schema` | `movix.project.v0.4` | `movix.project.v0.5` |
| `sequence.main_video_track_id` | 必填可空，引用 `kind="video"` | 由必填可空 `sequence.main_media_track_id` 取代，引用 `kind="media"` |
| `timeline.av_clip_links` | 必填数组 | **删除**；字段存在即拒绝 |
| `tracks[].kind` | `video` / `audio` / `subtitle` | `media` / `subtitle` |
| `tracks[].items[]` | 每项是 `type="media"` 或 `type="text"` 的 Clip | 每项是 `type="clip"`，持有公共范围与 `elements[]` |
| `tracks[].muted`/`soloed` | 仅允许 `kind="audio"` 取 `true` | 允许 `kind="media"`；`kind="subtitle"` 取 `true` 拒绝 |
| Clip mute | `items[]` 的 `muted`（Clip 级） | 音频 Element 的 `muted`（Element 级）；Clip 本身没有 `muted` |

其余顶层字段、`assets`、`metadata`、`program_settings`、`markers`、`locked`/`sync_locked`、locator/baseline/context 与 reader 错误边界沿用 v0.4 §3–§7，字段名与语义不变。

## 3. Track 与 Clip

`timeline` 仍是恰一项 closed mapping：`id`、`name`、`metadata`、`tracks`。**不再有 `av_clip_links`**。

`tracks[]` 每项是 closed mapping：`id`、`name`、`kind`、`locked`、`sync_locked`、`muted`、`soloed`、`metadata`、`items`。

- `kind` 是 closed token，只接受 `"media"` 与 `"subtitle"`。`"video"`、`"audio"` 与未知 token 一律拒绝整个 document，不做推断迁移。
- `locked`、`sync_locked`、`muted`、`soloed` 仍是**必填 JSON 布尔**。Core 默认值为 `locked=false`、`sync_locked=true`、`muted=false`、`soloed=false`。
- `kind="subtitle"` 且 `muted` 或 `soloed` 为 `true` 时 reader 以 `ProjectFormatError` 拒绝。

`items[]` 每项是 closed mapping：

```json
{
  "type": "clip",
  "id": "clip-a",
  "name": "Shot 01",
  "primary_element_id": "element-video",
  "timeline_range": {"start": {}, "duration": {}},
  "elements": [],
  "metadata": {}
}
```

- `clip.id` 在 Timeline 内唯一。
- `clip.timeline_range` 使用当前 Core 规范精确时间编码，`start >= 0`、`duration > 0`。含至少一个视频或字幕 Element 的 Clip，其两端必须按 `edit_rate` 帧对齐；**纯音频 Clip 的 `timeline_range` 不要求帧对齐**（与 v0.4 音频行为一致）。
- `clip.elements` 是**必填非空数组**，顺序即语义顺序，writer 按 `elements` 当前顺序输出，不重新排序。
- `clip.primary_element_id` 是必填字符串，必须逐值命中本 Clip `elements[]` 中一项的 `id`。
- Clip 不再有 `asset_id`、`stream_id`、`source_range`、`conform`、`muted` 或 `text` 字段；这些全部下移到 Element。

## 4. Element

`elements[]` 每项是 closed mapping，共用一个判别字段 `kind`。

视频与音频 Element：

```json
{
  "kind": "video",
  "id": "element-video",
  "asset_id": "asset-1",
  "stream_id": "video-stream-0",
  "source_range": {"start": {}, "duration": {}},
  "clip_range": {"start": {}, "duration": {}},
  "conform": "none"
}
```

音频 Element 额外带必填布尔 `"muted"`；视频 Element 必须没有 `muted` 字段（出现即拒绝）。

字幕 Element：

```json
{
  "kind": "subtitle",
  "id": "element-subtitle",
  "text": "Hello",
  "clip_range": {"start": {}, "duration": {}}
}
```

规则：

- `kind` 是 closed token，只接受 `"video"`、`"audio"`、`"subtitle"`。不提供 `"image"` 或未知扩展值（§26.8 支持矩阵）。
- `element.id` 在本 Clip `elements[]` 内唯一，且不得与 Timeline 内任何 `clip.id` 或其它 Clip 的 Element `id` 冲突。writer 原样输出 Element ID，分离不改变它。
- `clip_range` 是相对 Clip 起点的局部有效范围，必填，`start >= 0`、`duration > 0`、`end <= clip.timeline_range.duration`。视频与字幕 Element 的 `clip_range` 绝对边界（`clip.timeline_range.start + clip_range.start/end`）必须按 `edit_rate` 帧对齐；**音频 Element 的 `clip_range` 不做任何对齐要求**，与 [Timeline Core §4](../core/TIMELINE_CORE_V0_2.md) 的连续音频逻辑时间一致。
- 媒体 Element 的 `source_range` 必填，`source_range.duration` 必须等于 `clip_range.duration`；**`source_range` 是流内坐标**（从该流自身起点算起的 0 基区间），`start >= 0` 且 `end <= stream.duration`（已知时），**不是** Asset presentation range。Asset presentation → 流内的换算由 `movix.core._source_mapping.local_source_range` 唯一拥有（`asset_range.start − presentation_offset`）；`clip_range` 是同一坐标系内的局部偏移，无需换算。`conform` 必填且属于现有关闭集合。
- 字幕 Element 有必填字符串 `text`，没有 `asset_id`/`stream_id`/`source_range`/`conform`/`muted`。缺失、多余或类型不符均拒绝。
- 同一 Clip 允许存在多个 `kind="audio"` 与多个 `kind="subtitle"` Element；**`kind="video"` 的 Element 每个 Clip 至多一个**（[Core §15.11 P1 = A](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)）。第二个 `"video"` Element 以 `ProjectFormatError` 拒绝整个 document，不做裁剪、合并或降级；若调用方只需第一个视频，必须显式构造合法文档。“全部分离多视频必然保持画面”不是首版承诺也不在支持范围。不管数量如何，`"image"` 与未知 `kind` 一律拒绝。Element 层序与音频混合语义由 [Program Semantic Evaluation §27](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 拥有，不由 reader 排序。

## 5. 主轨

`sequence.main_media_track_id` 是**必填、可空**的 JSON 字符串，为 Sequence 唯一拥有的主 Media 轨身份。

- 非 `null` 时必须逐值等于 `timeline.tracks[]` 中一条 `kind="media"` 的 Track `id`。
- 引用不存在或指向 `kind="subtitle"` 时 reader 以 `ProjectFormatError` 拒绝整个 document，不取第一条 Media Track、不静默清除。
- `null` 是合法状态（全新工程、零轨、纯字幕工程）。
- 它不进入 `metadata`，不是 runtime manifest，也不改变 Track order、item membership 或任何 Element。

## 6. reader 完整验证

除 v0.4 §3 已要求的 Project/Sequence/Timeline/Asset/Stream/marker/locator/baseline 校验外，v0.5 reader 在发布 Project 前必须完整验证：

- `timeline` 不含 `av_clip_links` 或任何未知字段；
- 每个 `tracks[].kind` 属于 `{"media","subtitle"}`，`muted`/`soloed` 对 `subtitle` 不得为 `true`；
- 每个 `items[]` 是合法 Clip：`elements` 非空、`primary_element_id` 命中、`timeline_range` 非零且帧对齐、同 Track Clip 不重叠；
- 每个 Element 的字段组合与其 `kind` 严格一致（无缺字段、无多余字段、无跨种类字段）；
- `clip_range` 落在 Clip 容器内，视频/字幕 Element 与含它们的 Clip 按 `edit_rate` 帧对齐而音频不要求对齐，媒体 Element 的 `source_range` 时长等于 `clip_range` 时长且落在 Stream 合法范围内，`conform` 合法；
- 每个 Clip 至多一个 `kind="video"` Element（其余 Element 数量不限）；
- Element ID 与 Clip ID 的全局唯一性；
- `main_media_track_id` 命中一条 Media Track。

任一失败拒绝整个 document，不发布半 Project、不选择第一项、不修复引用、不进入 fallback。

## 7. writer 与 semantic snapshot

- writer 只输出 `movix.project.v0.5`，按 Clip `elements` 当前顺序输出，不重排、不合并、不删除「冗余」Element。
- 语义快照（revision/freshness 比较用）必须包含 Track kind、Clip 的 `primary_element_id`、全部 Element 的 ID/种类/`clip_range`/`source_range`/`muted`/文本，以及 `main_media_track_id`；不得只比较 Clip 级字段。
- 规范编码仍是 UTF-8、两空格缩进、末尾换行；数字必须有限。

## 8. 受影响 fixture、vector、example 与 smoke

切换必须同批重建全部 `.movix.json` fixture、export vector、Simple Plan example 与本地技术 smoke 工程为 v0.5，并删除以旧 `av_clip_links` 或 `kind="video"`/`"audio"` 为 oracle 的 vector。用户既有测试工程不得未经核验覆盖或删除；需要迁移的以新 schema 重建并登记，不保留双 schema 路线。

## 9. 反向检查

- writer 输出唯一 `movix.project.v0.5`，且不含 `av_clip_links`、`kind="video"`、`kind="audio"`、`main_video_track_id` 或 Clip 级 `muted`。
- 任一含旧 schema 字符串的 document 在创建 ProjectSession/history 前 typed 拒绝。
- `elements` 顺序、`primary_element_id` 与 Element ID 经 round-trip 逐值不变。
- 分离后 Save/Reopen 保留 Track/Clip/Element ID、kind、顺序、primary、`clip_range`、`source_range` 与全部参数。
