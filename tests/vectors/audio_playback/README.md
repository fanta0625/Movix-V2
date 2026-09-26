# Audio Playback v0.1 跨语言测试向量

`v0_1/*.json` 固定平台无关 preview audio resolution、sample-grid、时间相位与共享 decode/resample/mix 执行的可观察行为。它们不是 PCM bitstream、服务协议、设备格式协商协议，也不是 Project JSON 新版本。

## 文档结构

- `vector_schema` 固定为 `movix.audio_playback.vector.v0.1`，不新增版本或平行体系。
- `evidence` 区分证据强度（缺省 `contract_exact`）：
  - `contract_exact`：Contract 直接要求的精确值，跨实现必须一致。
  - `provider_reference`：特定 provider/build 的参考输出；记录环境指纹与被测 fixture 的 SHA-256。每个 case 把 provider-independent 的 `expected`（规范 window/count、payload 字节数与稳定错误码）与 provider 相关的 `reference`（PCM SHA-256、phase time base、first rebased input time）分开。环境指纹只门控 `reference`；window/count、完整连续覆盖与稳定错误码在 decoder 可用时始终断言，不因环境漂移或 fixture 变化而跳过。fixture SHA-256 不匹配是明确的 provenance 失败，不是 skip。参考不引入浮点容差，也不要求跨 provider PCM 逐位一致。
- 可选 `project` 是完整 `movix.project.v0.5`；执行器必须重新加载纯 Project 数据，不能保存运行时播放器对象。
- `cases` 中每项包含稳定 `name`、`operation`、输入和 `expected`。name 在全部文档中唯一。
- Time 使用 `{ "value": int, "timescale": positive-int }`，比较前约分为最简有理数。
- TimeRange 使用 `{ "start": Time, "duration": positive-Time }`，所有区间均为左闭右开。
- `assert_read_only: true` 要求执行前后的 `Project.to_dict()` 完全相等。
- 错误只比较稳定 `code`，不比较具体 message 或 backend 诊断文本。

## `contract_exact` 操作

- `resolve_preview_audio`：投影 Program 已选的零、一或多项 audio contributions；零项为规范静音，多项由 consumer preflight 阻塞，不能私自选择一项。
- `sample_index`：计算 `Q_R(t) = ceil(t * R)`。
- `sample_window`：计算 source sample ownership、绝对 Timeline output frame range，并检查指定 output frame 的 Timeline/source/physical phase。
- `physical_time_to_timeline`：验证 `T0 + ((p - physical_first_presentation_time) - S0)`。
- `partition`：验证相邻 segment 共享 source/output 边界，并与单一连续映射保持相同 phase。
- `mix_pcm`：直接执行唯一 kernel `mix_pcm_payloads()`。输入 N 个归一化 `float32` 小端 payload（`float32_le_hex`）、`frame_count` 与 `output_spec`；预期为按 §14.3 在 float64 累加器中按贡献顺序求和、再做一次四舍五入与饱和/clamp 后的 `payload_hex` 与解码 `values`。0 项为规范静音；payload 长度不符为 `media_audio_mix_invalid`；output spec 非法为 `media_audio_output_spec_invalid`。该操作不打开媒体、不依赖 provider。

## `provider_reference` 操作

- `decode_exact_audio_stream`：用 `input` 构造一个 exact `PyAVAudioDecodeRequest`。`expected` 只含 provider-independent 的规范 `window`、`payload_bytes` 与稳定错误 `code`；`reference` 含 provider/build 相关的 `payload_sha256`、`phase_time_base`、`first_rebased_input_time`。结构断言在 decoder 可用时始终运行，允许任意合法 block 切分（只要求非空、连续、完整覆盖半开 window），不冻结 `block_count`。仅 `reference` 在环境指纹精确匹配时断言；环境漂移显式 skip 参考断言，不影响规范断言。参考不要求跨 provider PCM 逐位一致。

`sample_grid_phase.json` 中 `selected_start_matches_first_output_phase: false` 的案例是未重基 PTS 的反例：仅从首个 owned source sample 开始并裁成正确 output count，不能满足规范 `source_time(k)`。

## 生成器与冻结规则

`generate_audio_execution_candidates.py` 只能显式生成候选结果到 `--out` 目录，供人工审阅后冻结；正常 pytest 只读冻结向量，不得自动重写 golden。生成器在**任何生成或写入前**解析并校验 `--out`，拒绝冻结向量目录 `v0_1/` 及任何解析后落入其中的路径（含 `..` 与 symlink），不会覆盖真实 golden。

`--only mix_execution` 按需只构造 contract-exact mixer 候选，不导入 PyAV、不解码媒体、不要求 fixture；`--only decode_reference` 需要 PyAV。缺 PyAV 时默认只写 `mix_execution` 并明确警告跳过 `decode_reference`。生成器用独立参考实现计算 `mix_pcm` 预期，不导入生产 mixer，因此向量不是当前 owner 输出的回放。

Python 参考适配器位于 `tests/app/test_audio_playback_vectors.py`；结构/错误与 `provider_reference` 断言位于 `tests/media/test_audio_decode_reference_vectors.py`；生成器安全与按需执行回归位于 `tests/vectors/audio_playback/test_generate_audio_execution_candidates.py`。
