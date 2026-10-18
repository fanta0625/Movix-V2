# Project JSON v0.6 Contract

> Historical / Superseded：唯一生产格式已切换为 [v0.7](PROJECT_JSON_V0_7.md)。
> 本页仅提供 v0.7 明确引用的未变化结构；不再拥有当前 schema 或 reader 状态。

## 1. 状态与 owner

- 契约版本：`movix.project_json.v0.6`。
- schema：`movix.project.v0.6`。
- 历史状态：v0.6 曾实现并接线；当前 reader/writer 由 v0.7 取代。每 Clip 至多一个视频 Element、任意个 Audio Element；含视频 Element 的 Clip 额外携带静态合成参数 `compositing`。
- 目标 owner：`movix.core` 拥有字段、规范编码与唯一 v0.6 reader/writer；`movix.app` 只提供 source/target document context 并协调原子发布。
- 直接取代：[Project JSON v0.5](PROJECT_JSON_V0_5.md)。未在本节改写的 v0.5 条款（顶层 closed 字段集合、`assets`、expected baseline、locator/context、Track/Clip/Element 结构、主轨、错误边界、独立音频表示）继续有效并作为本格式的一部分被引用，不复制第二份。v0.5 自身对 v0.4 §3–§7 的引用链继续有效。
- 产品锚点：[Effects / Compositing / Keyframes R1h §8](../product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) `FXK-REQ-052`–`FXK-REQ-061`、`FXK-SC-011`、`FXK-SC-011A`。
- 上位决定：[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。
- 相位规则 owner：[Effects / Compositing Contract §3–§6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)；Core 领域规则：[Sequence / Program Model §15](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)。

v0.6 是首次正式发布前的又一次破坏性 schema 切换。按 ADR-0006，不提供 v0.5/更早 reader、migration、兼容字段、schema selector 或 fallback；v0.5 及更早 `.movix` 文件在本切换后不再被产品 reader 接受，以结构化 `project_format_unsupported_schema` 拒绝。

## 2. 与 v0.5 的差异总览

| 位置 | v0.5 | v0.6 |
| --- | --- | --- |
| 顶层 `schema` | `movix.project.v0.5` | `movix.project.v0.6` |
| `items[].compositing` | 不存在 | 含视频 Element 的 Clip 必填；无视频 Element 的 Clip 出现即拒绝 |

除 `items[].compositing` 外，v0.5 的顶层 closed 字段集合、`assets`/`metadata`、`program_settings`、`markers`、`sequence.main_media_track_id`、Track/Clip/Element 结构、locator/baseline/context 与 reader 错误边界全部沿用 v0.5 §3–§9，字段名与语义不变。v0.5 对 v0.4 的引用（顶层 closed 字段集合、Asset、expected baseline、locator/context、Save As、错误边界、独立音频表示）继续有效。

## 3. Clip 与 `compositing`

`items[]` 每项仍是 v0.5 定义的 closed mapping，但字段集合扩展为：

```json
{
  "type": "clip",
  "id": "clip-a",
  "name": "Shot 01",
  "primary_element_id": "element-video",
  "timeline_range": {"start": {}, "duration": {}},
  "compositing": {},
  "elements": [],
  "metadata": {}
}
```

- `clip.compositing` 是 **Clip-owned** 静态合成意图（Transform + Opacity + blend mode），不是 effect stack entry：不可添加、删除、disable、重排或重复。
- **双向存在规则**：Clip 含 ≥1 个视频 Element ⇔ 必填 `compositing`；无视频 Element 的 Clip（纯音频 / 纯字幕）出现 `compositing` 即拒绝。两个方向都以 `ProjectFormatError` 拒绝整个 document，不做隐式默认或裁剪。
- `compositing` 由 `clip.id` 唯一确定，没有独立 ID；它随宿主 Clip 身份，不进入 `metadata`。

### 3.1 `compositing` 编码

`compositing` 是 closed mapping，字段恰为 `transform`、`opacity`、`blend_mode`：

```json
{
  "transform": {
    "position_x": {"numerator": 0, "denominator": 1},
    "position_y": {"numerator": 0, "denominator": 1},
    "scale": {"numerator": 1, "denominator": 1},
    "rotation_degrees_cw": {"numerator": 0, "denominator": 1}
  },
  "opacity": {"numerator": 1, "denominator": 1},
  "blend_mode": "normal"
}
```

- `transform` 是 closed mapping，字段恰为 `position_x`、`position_y`、`scale`、`rotation_degrees_cw`；每项都是有理数对象。锚点固定为源显示矩形中心，默认 `(0, 0, 1, 0)`。
- `opacity` 是有理数对象，默认 1。
- `blend_mode` 是 closed token，首批只接受 `"normal"`；未知/未交付值一律拒绝，不 fallback 到 `normal`。

### 3.2 有理数编码与合法范围

每条有理数以 `{"numerator": <int>, "denominator": <positive int>}` 编码：

- `denominator > 0`；`gcd(|numerator|, denominator) == 1`（规范最简分式，沿用 v0.5 PAR 的 canonical 规则）。
- `position_x`/`position_y` 的 numerator 可为负，`abs(n/d) <= CLIP_TRANSFORM_POSITION_LIMIT = 100000`（`Fraction`）。
- `scale` 的 numerator 非负，`CLIP_TRANSFORM_SCALE_MIN = 1/100 <= n/d <= CLIP_TRANSFORM_SCALE_MAX = 100`。
- `rotation_degrees_cw` 规范化为 `[0, 360)`：numerator 满足 `0 <= numerator < 360 * denominator`；`0` 保留为 `0`。该字段是用户 Transform 的连续角度，与 `VideoStream.display_transform`（Core 先执行的 mirror + 90° 步进旋转）不是同一个值，不得互相写入。
- `opacity` 满足 `0 <= n/d <= 1`。
- 不接受 float、NaN、无穷或 bool。

## 4. reader 完整验证

除 v0.5 reader 已要求的 Project/Sequence/Timeline/Asset/Stream/marker/locator/baseline 校验，以及 v0.5 §6 的 Track/Clip/Element 校验外，v0.6 reader 在发布 Project 前还必须验证：

- 每个 `items[]` 的 closed 字段集合恰为 `{type, id, name, primary_element_id, timeline_range, compositing, elements, metadata}`；
- `compositing` 与视频 Element 的双向存在规则（§3）；
- `compositing` 字段集合恰为 `{transform, opacity, blend_mode}`，`transform` 字段集合恰为四个有理数字段；
- 每条有理数是规范最简分式、类型正确、在 §3.2 范围内，`rotation_degrees_cw` 落在 `[0, 360)`，`blend_mode` 为 `"normal"`；
- 不猜、不降级、不 fallback、不隐式默认：缺失、多余、类型不符、非最简分式、越界或未知 token 任一命中即拒绝整个 document。

任一失败拒绝整个 document，不发布半 Project、不选择第一项、不修复引用。

## 5. writer 与 semantic snapshot

- writer 只输出 `movix.project.v0.6`，按 Clip `elements` 当前顺序输出，并为每个含视频 Element 的 Clip 输出恰好一份 `compositing`，不重排、不合并、不输出归一化前的重复字段或 UI/session 派生值（如 monitor zoom、编辑框像素坐标）。
- 语义快照（revision/freshness 比较用）必须在 v0.5 快照之上，额外包含每个视频 Clip 的 `compositing` 全部字段（transform 四项、opacity、blend_mode）；否则“仅改 Transform/Opacity”不被识别为 Project 内容变化。
- 规范编码仍是 UTF-8、两空格缩进、末尾换行；数字必须有限。

## 6. 受影响 fixture、vector、example 与 smoke

切换必须同批重建全部 `.movix.json` fixture、export vector、Simple Plan example 与本地技术 smoke 工程为 v0.6，并删除以 v0.5 schema 或缺失 `compositing` 为 oracle 的输入。**不得覆盖或迁移用户工程** `test/测试用/test02.movix`；它在 v0.6 下被结构化拒绝属预期。不保留双 schema 路线。

## 7. 反向检查

- writer 输出唯一 `movix.project.v0.6`，且每个含视频 Element 的 Clip 恰有一份 `compositing`，无视频 Element 的 Clip 无 `compositing`。
- 任一含 v0.5 或更早 schema 字符串的 document 在创建 ProjectSession/history 前 typed 拒绝。
- `compositing` 经 round-trip 逐值不变（含负 position、非整 scale、非零 rotation、默认值与边界值）。
- 分离/重建路径（split/detach/residues/placement/compiler）后，含视频结果的 `compositing` 逐值保留，无视频结果为 `None`，不产生孤儿字段。
