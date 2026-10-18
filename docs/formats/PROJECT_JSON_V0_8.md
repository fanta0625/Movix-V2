# Project JSON v0.8 Contract

> **Historical / Superseded（2026-10-18）**：当前唯一格式为 [v0.9](PROJECT_JSON_V0_9.md)。本页保留 v0.8 结构、编码与历史理由；当前 reader 结构化拒绝 v0.8 document。不要据此实现新 reader、migration 或兼容字段。

## 状态与来源

唯一 schema 为 `movix.project.v0.8`，由 `movix.core` 唯一 reader/writer 拥有。
本格式直接取代 [v0.7](PROJECT_JSON_V0_7.md)；未在本页改写的文档结构、
locator/context、Asset/Stream、Sequence、Clip/Element、compositing、音频、
错误及规范编码条款继续通过该引用有效。引用历史结构不意味着接受历史 schema：
v0.7 及更早全部拒绝，没有兼容 reader、migration、默认字段补齐或双 writer。

持久格式变更遵守 [ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。
转场的语义、范围、编辑与渲染行为由
[Effects / Compositing Contract](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有。

## 必需字段增量

```text
timeline
  id, name, metadata, tracks,
  transitions: Transition[]
```

`timeline.transitions` 是必需数组；没有转场时写作 `[]`，不得省略。
数组顺序是持久声明顺序，不是第二个层序或运行时调度 owner。

每个 Transition 的 closed 字段集合：

```json
{
  "id": "transition-...",
  "kind": "cross_dissolve",
  "track_id": "track-1",
  "left_clip_id": "clip-a",
  "right_clip_id": "clip-b",
  "duration_frames": 25,
  "alignment": "center",
  "color": null
}
```

- `kind` 是 closed token：`cross_dissolve`、`fade_from_color`、`fade_to_color`。
- `duration_frames` 是正整数 Sequence edit frames；零、负数和 boolean 拒绝。
- `alignment` 是 closed token：`center`、`before_cut`、`after_cut`。
  Cross Dissolve 使用全部三种；单侧 Fade 必须写作 `center`（无切点对齐）。
- `right_clip_id` 仅 Cross Dissolve 为非 null，且必须不同于 `left_clip_id`；
  单侧 Fade 必须为 null。
- `color` 仅单侧 Fade 为非 null，编码为 closed RGB 三元组：

```json
{"red": 0, "green": 0, "blue": 0}
```

每个通道是 `0..255` 的整数；boolean 拒绝。Cross Dissolve 的 `color` 必须为 null。
reader 不补默认值、不猜测对齐或颜色，未知 kind/alignment/多余字段、引用缺失、
跨轨或非精确相接切点、重复切点/边界、超出参与 Clip 可见范围或声明 source
handle 不足都拒绝整个 document。

## 生产消费者与回归入口

v0.8 writer 同时输出 compositing 与转场；reader、semantic snapshot、统一 history、
Program、Preview 执行窗口与 Export plan 同批消费该唯一字段。ProjectSession 的
dirty/saved baseline 使用包含 transition 的 semantic snapshot。

验证入口：`tests/core/test_timeline_transitions.py`、
`tests/editing/test_timeline_transition_edit.py`、
`tests/program/test_program_transitions.py`、
`tests/media/test_transition_compositor_semantics.py`、
`tests/export/test_transition_export_backend.py`、
`tests/ui/test_transition_edit_semantic.py`、
`tests/ui/test_transition_conflict_semantic.py` 及既有 codec/round-trip 回归。
