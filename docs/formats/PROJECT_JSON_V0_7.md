# Project JSON v0.7 Contract

> **Historical / Superseded。** 当前唯一格式为
> [Project JSON v0.8](PROJECT_JSON_V0_8.md)，v0.7 文档不再被当前 reader 接受。
> 本页只保留 v0.7 的结构历史。

## 状态与来源

唯一 schema 为 `movix.project.v0.7`，由 `movix.core` 唯一 reader/writer 拥有。
本格式直接取代 [v0.6](PROJECT_JSON_V0_6.md)；未在本页改写的文档结构、
locator/context、Asset/Stream、Sequence、Clip/Element、compositing、错误及规范编码
条款继续通过该引用有效。引用历史结构不意味着接受历史 schema：v0.6 及更早全部拒绝，
没有兼容 reader、migration 或默认字段补齐。

音频参数的 owner、范围、编辑与执行行为由
[Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 拥有。
持久格式变更遵守 [ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。

## 必需字段增量

每个 Track 的 closed 字段集合在 v0.6 基础上新增必需 `audio_level_db`。
它采用既有规范 signed rational `{numerator, denominator}`：整数分子、正整数分母，
必须约分；范围 `[-60, 24]`，默认构造值为 `0/1`。
Subtitle Track 只能为 `0/1`。reader 不补默认字段。

每个 Audio Element 的 closed 字段集合新增必需 `mix`：

```json
{
  "level_db": {"numerator": 0, "denominator": 1},
  "channels": null
}
```

`mix` 本身 closed，两个字段必需；`level_db` 编码及范围与 Track 相同。
`channels` 是 null 或恰好两个整数的数组，顺序为输出 left/right 的物理源声道
零起始索引，每个整数在 `[0, 63]`；boolean 不视为整数。
例如 `[1, 0]` 交换立体声，`[0, 0]` 将首个源声道送到两边。
Video/Subtitle Element 不接受 `mix`，mute 仍为独立字段。

物理布局合法性不是 JSON 猜测结果：已保存 baseline 可验证的越界由 Core 拒绝，
实际执行前继续使用 fresh 物理证据验证；未知/失效时结构化阻塞，不改变保存意图。
meter、设备状态、监听音量与 DSP 派生值都不序列化。

## 生产消费者与回归入口

Project storage、semantic snapshot、compiler、统一 history、Program、Preview 与冻结
Export plan 都使用这些唯一字段。split/trim/move/detach 保留参数，独立新建默认 unity。
验证入口：`tests/editing/test_audio_mix_controls.py`、
`tests/media/test_audio_mix_controls.py`、`tests/ui/test_audio_mix_controls_semantic.py`
及既有 codec/round-trip/Program/Export 回归。
