# Audio Playback v0.1 跨语言测试向量

`v0_1/*.json` 固定平台无关 preview audio resolution、sample-grid 与时间相位的语言无关可观察行为。它们不是 PCM bitstream、服务协议、设备格式协商协议，也不是 Project JSON 新版本。

## 文档结构

- `vector_schema` 固定为 `movix.audio_playback.vector.v0.1`。
- 可选 `project` 是完整 `movix.project.v0.5`；执行器必须重新加载纯 Project 数据，不能保存运行时播放器对象。
- `cases` 中每项包含稳定 `name`、`operation`、输入和 `expected`。
- Time 使用 `{ "value": int, "timescale": positive-int }`，比较前约分为最简有理数。
- TimeRange 使用 `{ "start": Time, "duration": positive-Time }`，所有区间均为左闭右开。
- `assert_read_only: true` 要求执行前后的 `Project.to_dict()` 完全相等。
- 错误只比较稳定 `code`，不比较具体 message 或 backend 诊断文本。

## 操作

- `resolve_preview_audio`：投影Program已选的零、一或多项audio contributions；零项为规范静音，多项由consumer preflight阻塞，不能私自选择一项。
- `sample_index`：计算 `Q_R(t) = ceil(t * R)`。
- `sample_window`：计算 source sample ownership、绝对 Timeline output frame range，并检查指定 output frame 的 Timeline/source/physical phase。
- `physical_time_to_timeline`：验证 `T0 + ((p - physical_first_presentation_time) - S0)`。
- `partition`：验证相邻 segment 共享 source/output 边界，并与单一连续映射保持相同 phase。

`sample_grid_phase.json` 中 `selected_start_matches_first_output_phase: false` 的案例是未重基 PTS 的反例：仅从首个 owned source sample 开始并裁成正确 output count，不能满足规范 `source_time(k)`。

Python 参考适配器位于 `tests/app/test_audio_playback_vectors.py`。
