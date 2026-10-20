# Movix v2 Project JSON v0.9

> **Historical / Superseded**：v0.9 已被 [v0.10](PROJECT_JSON_V0_10.md) 原子取代；当前 reader 结构化拒绝 v0.9 文档，不存在兼容 reader 或 migration。本文只保留历史结构说明。

## 1. 状态与范围（历史）

- 本历史 schema 为 `movix.project.v0.9`；当前唯一 reader/writer 见 [Project JSON v0.10](PROJECT_JSON_V0_10.md)。
- v0.9 增加 **Clip-owned effect stack**（Crop/Blur/Sharpen + 静态 Rectangle/Ellipse mask），并在同一 schema 内以 **可选** `compositing.animation` 增加 **Clip-local 关键帧动画**（Transform.position/scale/rotation 与 Clip Opacity）；`compositing.blend_mode` 的 closed token 集合在同一 schema 内扩展为 `normal`/`multiply`/`screen`/`overlay`。其余顶层、Asset、Sequence、Timeline、Track、Element、compositing、transition 与音频结构沿用 [v0.8](PROJECT_JSON_V0_8.md) 的当前规范。
- `animation` 是纯 additive、可选字段：既有不含动画的 v0.9 文档仍按“无动画”读取，因此不构成兼容 reader、migration、双 writer 或 fallback；reader 对未知字段、未知 interpolation、重复 local time、越界值仍然结构化拒绝。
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

## 3. Clip animation（关键帧）

含视频 Element 的 Clip 的 `compositing` 可选携带 closed mapping `animation`；缺失等价于无动画。四个键 `position` / `scale` / `rotation` / `opacity` 各自可选，每个是该参数的 keyframe track，并且仅当该参数有动画时出现：

    {
      "animation": {
        "position": {"keyframes": [
          {"id": "...", "time": {"value": n, "timescale": d},
           "x": {rational}, "y": {rational}, "interpolation": "..."}
        ]},
        "scale": {"keyframes": [
          {"id": "...", "time": {...}, "value": {rational}, "interpolation": "..."}
        ]}
      }
    }

- `time` 是 **Clip container start 起算的精确 `Time`**（`{value, timescale}`），可正可负；绝对值必须对齐当前 Sequence edit frame（由 `validate_clip_media_bindings` 以 edit rate 校验）。同一 track 内时间严格递增且不重复。
- `interpolation` 为 closed token：`hold` / `linear` / `ease_in` / `ease_out` / `ease_in_out`；描述该点到下一点的区段。未知 token 拒绝，不 fallback 到 `linear`。
- `x`/`y`/`value` 使用 canonical rational；取值范围与静态参数一致（position `|v| <= 100000`、scale `[1/100, 100]`、rotation `[0, 360)`、opacity `[0, 1]`）。
- 语义、插值公式与求值由 [Effects Contract §3.7](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#37-clip-local-keyframe-动画) 拥有；本文只拥有文档编码。
- 结构编辑（split/residue/detach）产生的 keyframe 使用新的稳定 identity 并按新 Clip 起点重定基；跨切点的保留点可带负 local time，保持 split 前后逐帧结果一致。

## 4. 语义与传播

- 详细的单位、范围、算法 pin、disable/bypass/reset/delete 区分与结构编辑传播规则由 [Effects Contract §3.6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md#36-clip-owned-effect-stack-与静态-mask) 拥有；本文只拥有文档编码。
- `compositing` 存在规则不变：含视频 Element ⇔ 必为对象；`effects` 与之一致。Transform、Opacity、blend mode 仍是 Clip 固定字段，不是 effect entry。`blend_mode` 是 closed token，只允许 `normal`/`multiply`/`screen`/`overlay`；缺失、非字符串、未知或未来 token 一律拒绝整个 document，不 fallback 到 Normal。
- 语义快照使用同一 `timeline_document`，因此 effect 参数/顺序/enabled/mask 变化以及 keyframe 时间/值/interpolation 变化会改变 snapshot hash、dirty 与 freshness 判定。

## 5. 生成与 fixture

- `tests/fixtures/media/generate_project_fixtures.py` 生成当前 fixture；生成的文档使用 v0.9 并由 reader/writer round-trip 验证。
- `linked_av_project.movix.json` 保留其 additive 用户 Asset 内容，不因批量生成被覆盖。
- 历史 v0.1–v0.8 文档仅供回看，不指导当前实现。
