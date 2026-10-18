# Movix v2 Project JSON v0.9

## 1. 状态与范围

- 当前唯一 Project JSON schema：`movix.project.v0.9`；唯一 reader/writer 由 `movix.core._project_codec` 提供。
- v0.9 只增加 **Clip-owned effect stack**（Crop/Blur/Sharpen + 静态 Rectangle/Ellipse mask）并推进 schema token；其余顶层、Asset、Sequence、Timeline、Track、Element、compositing、transition 与音频结构沿用 [v0.8](PROJECT_JSON_V0_8.md) 的当前规范。
- 按 [ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)：不提供 v0.8 兼容 reader、migration、fallback、双 writer 或并存字段；v0.8 与更早 document 以 `project_format_unsupported_schema` 结构化拒绝。

## 2. Clip 字段

含视频 Element 的 `items[]` Clip 的 closed 字段集合变为：

    {type, id, name, primary_element_id, timeline_range, compositing, effects, elements, metadata}

无视频 Element 的 Clip 沿用 v0.8 的 closed 集合且不得出现 `effects`。

`effects` 是 ordered array；每个元素是 closed mapping：

    {
      "id": "effect-<stable>",
      "kind": "crop" | "blur" | "sharpen",
      "params": { ... },
      "enabled": true,
      "mask": { ... }            // optional; blur/sharpen only
    }

- `params` 按 kind 使用 closed 字段集：
  - crop: `{left, top, right, bottom}`，各为 canonical non-negative rational，`left+right < 1`、`top+bottom < 1`；
  - blur: `{radius}`，canonical rational in `[0, 200]`（source display pixels）；
  - sharpen: `{amount}`，canonical rational in `[0, 1]`。
- `mask` closed mapping：`{shape, center_x, center_y, width, height, feather, invert}`；`shape` 为 `rectangle`/`ellipse`，center 在 `[0,1]`、width/height 在 `(0,1]`、feather 在 `[0,1]`、`invert` 为 boolean。identity 由所属 effect entry 决定，没有独立 id。
- 所有数值使用 v0.8 的 canonical rational 编码（最简分式、正分母、0 编码为 0/1）；不新增第二套数值表示。
- reader：缺失 `effects` 等价于空 stack；出现未知 kind/shape、缺失/多余字段、非最简分式、越界、crop 带 mask、无视频 Clip 带 effects、重复 effect id 一律拒绝整个 document。writer：对含视频 Element 的 Clip 固定输出 `effects`（无 entry 时为空 array），按 stack 顺序输出，不输出 UI/session/bypass 派生值。

## 3. 语义与传播

- 详细的单位、范围、算法 pin、disable/bypass/reset/delete 区分与结构编辑传播规则由 [Effects Contract §3.6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#36-clip-owned-effect-stack-与静态-mask) 拥有；本文只拥有文档编码。
- `compositing` 存在规则不变：含视频 Element ⇔ 必为对象；`effects` 与之一致。Transform、Opacity、blend mode 仍是 Clip 固定字段，不是 effect entry。
- 语义快照使用同一 `timeline_document`，因此 effect 参数/顺序/enabled/mask 变化会改变 snapshot hash、dirty 与 freshness 判定。

## 4. 生成与 fixture

- `tests/fixtures/media/generate_project_fixtures.py` 生成当前 fixture；生成的文档使用 v0.9 并由 reader/writer round-trip 验证。
- `linked_av_project.movix.json` 保留其 additive 用户 Asset 内容，不因批量生成被覆盖。
- 历史 v0.1–v0.8 文档仅供回看，不指导当前实现。
