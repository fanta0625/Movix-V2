# Media Time Resolver 跨语言测试向量

`v0_1/*.json` 固定 `resolve_video_at()` 的语言无关可观察行为。它们不是 Project JSON 新版本、服务协议或持久化格式。

每个文件必须自包含：

- `vector_schema` 固定为 `movix.media_time.vector.v0.1`。
- `project` 是完整的 `movix.project.v0.4` Project JSON。
- `cases` 共享该工程；执行器必须为每个 case 重新加载 Project，禁止 case 间共享修改后的对象。
- `query` 包含显式 `timeline_id` 和精确 `at`。
- `expected.kind` 为 `content`、`gap`、`outside_timeline` 或 `error`。
- `content.layers` 按 bottom -> top 排列；最后一项是当前可见层。
- 输出 Time 约分为最简的 `{ "value": int, "timescale": positive-int }` 后比较。
- 错误至少比较稳定 `code`；只有向量显式声明 `path` 时才比较 path，不比较 message。

`round_trip: true` 要求查询前按固定显式document context执行一次Project JSON v0.4字典往返；`assert_read_only: true` 要求resolver前后的Core semantic snapshot完全相等。

少数错误向量带有 `corruption`。它表示：先加载一个合法 Project，再由测试适配器模拟内存状态损坏，以验证 resolver 对命中 Clip 的非法引用、错误 Stream kind 或未支持 conform 结构化失败。该字段只属于测试向量，不是 Core API 或 Project JSON 字段。

Python 参考执行适配器位于 `tests/core/test_media_time_vectors.py`。
