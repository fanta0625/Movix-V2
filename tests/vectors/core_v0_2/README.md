# Core v0.2 跨语言契约向量

`v0_1/*.json` 固定 v0.9.1 中可由其他实现复用的 Project migration / round-trip 可观察行为。它们不是新的 Project schema 或服务协议。

- `vector_schema` 固定为 `movix.core_v0_2.vector.v0.1`。
- 每个 case 的 `input_project` 是完整 Project JSON v0.1 或 v0.2。
- `expected_project` 是 reader 加载后由当前规范 writer 产生的完整 Project JSON v0.2。
- 执行器必须为每个 case 独立加载，不能在 case 间共享 Project。
- 比较使用 JSON 结构相等；Time 不转换为 float，音频时间不换算为 sample index。
- v0.1 migration case 固定零 offset、unbound、identity transform、显式 frame-rate mode 和空 link 集合。
- v0.2 case 固定 mixed binding、`AVClipLink` 与 `30000/1001 + 48 kHz` 的精确逻辑音频时间。

Python 参考适配器位于 `tests/core/test_core_v0_2_vectors.py`。
