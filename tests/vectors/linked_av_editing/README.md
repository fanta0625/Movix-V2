# Linked A/V editing v0.1 vectors

`v0_1/*.json` 固定平台无关的 Core 关联 A/V 编辑行为，不是服务协议或
editing-history 序列化格式。

- `vector_schema` 固定为 `movix.linked_av_editing.vector.v0.1`。
- 每个 case 包含完整的 Project JSON v0.4、单个公开 Core operation，以及完整
  `expected.project` 或稳定的 `expected_error.code`。
- 成功结果按Core semantic snapshot比较；错误结果要求Project semantic snapshot与操作前完全相等。
- `right_ids` 使用语言无关字段 `video_clip_id`、`audio_clip_id`、`link_id`；Python
  适配器将其转换为 `LinkedAVSplitIds`。
- Time 始终保留整数 `value/timescale`，`30000/1001 + 48 kHz` case 不计算或保存
  物理 sample index。
- binding 只作为输入状态存在，不改变 link/edit 合法性。

Python 参考适配器位于 `tests/core/test_linked_av_editing_vectors.py`。
