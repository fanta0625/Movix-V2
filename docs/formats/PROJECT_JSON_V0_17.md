# Project JSON v0.17

状态：**current 唯一持久格式**。writer 只写 `movix.project.v0.17`，reader 只接受该 schema；
v0.16 及更早文档被结构化拒绝（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`）。
历史形状见 [v0.16](PROJECT_JSON_V0_16.md)，不再被读取
（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。

v0.17 = v0.16 + Audio Element 的固定插入链（`mix.effects`）+ Sequence 拥有的 Program 限制器
（`sequence.program_settings.audio_limiter`）。**除下述增量外，字段、顺序、闭合规则与语义与
[v0.16](PROJECT_JSON_V0_16.md) 完全一致**：本文只描述增量。语义 owner：
[Audio Mix Controls §基础音频处理](../media/AUDIO_MIX_CONTROLS_V0_1.md#基础音频处理eq压缩器program-限制器与响度归一化2026-11-01-交付)。

## 1. 增量：Audio Element 的 `mix.effects`

`timeline.tracks[].items[].elements[]`（`kind = "audio"`）的 `mix` 映射新增**可选**
字段 `effects`。字段缺省表示“无插入链”，与 `null` 不同：`null` 不是合法文档值，
要么省略该键，要么给出非空映射。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `effects.equalizer` | object \| 省略 | 固定三带参数均衡；两阶段都省略会被拒绝 |
| `effects.compressor` | object \| 省略 | 前馈压缩器 |

`effects` 是闭合映射，只允许 `equalizer`、`compressor`；两条阶段顺序由规范固定为
**equalizer → compressor**，文档不保存顺序 token、阶段列表或插件身份。

`equalizer`（闭合，全部必填）：

| 字段 | 类型 | 范围 / 说明 |
| --- | --- | --- |
| `enabled` | boolean | 持久旁通；`false` 时参数保留但为文档化恒等 |
| `low_shelf` / `peaking` / `high_shelf` | object | 每带 `frequency_hz`、`gain_db`、`q` |

每带（闭合，全部必填，值为 reduced signed rational）：

| 字段 | 范围 |
| --- | --- |
| `frequency_hz` | `[20, 20000]` |
| `gain_db` | `[-24, 24]` |
| `q` | `[1/10, 18]` |

`compressor`（闭合，全部必填）：

| 字段 | 类型 | 范围 |
| --- | --- | --- |
| `enabled` | boolean | 持久旁通 |
| `threshold_db` | rational | `[-60, 0]` |
| `ratio` | rational | `[1, 20]` |
| `attack_ms` | rational | `[1/10, 200]` |
| `release_ms` | rational | `[5, 2000]` |
| `knee_db` | rational | `[0, 24]` |
| `makeup_db` | rational | `[-24, 24]` |

所有值都是精确 `Fraction`，编码为既有 canonical signed rational
`{numerator, denominator}`；not-reduced、分母非正或越界一律结构化拒绝。

## 2. 增量：`sequence.program_settings.audio_limiter`

Program 输出级（Sequence 拥有）的限制器。字段为**必填**，缺省按默认值
（`enabled = false`）解析，以保持既有纯 `ProgramSettings` 构造路径可用。

| 字段 | 类型 | 范围 / 说明 |
| --- | --- | --- |
| `enabled` | boolean | `false` 是文档化的“节目未处理” |
| `ceiling_db` | rational | `[-12, 0]`，dBFS 采样峰值天花板 |
| `release_ms` | rational | `[5, 1000]` |

## 3. 语义与不变式

- 电平、源声道映射、fade、Track 电平、mute/solo、变速与录音字段形状不变。
- `mix.effects` 与 `channel`/`level_db` 同属 Element 的持久 mix 意图，因此既有结构编辑
  （move/trim/slip/split/duplicate/detach）与 `copy_clip` 自动沿用整份 `mix`。
- 插入链与限制器都是 Project 真相：Preview、Export、响度分析读同一值；不允许任一端
  静默旁通。分析结果、meter、归一化提案不是 Project 内容。
- 文档不保存分析结果、目标 LUFS、meter、设备或 DSP 内部状态。
- 不存在兼容 reader、双 writer、migration 或 fallback：v0.16 文档整体拒绝。

## 4. 验收

`tests/core/test_audio_effects_values.py`（值/范围/往返/拒绝矩阵）、
`tests/media/test_independent_audio_product_fixtures.py`（fixture 稳定性）、
`tests/program/test_program_semantic_vectors.py`（Program 语义向量已按新增字段重生成）、
`tests/editing/test_audio_effects_edits.py`（事务、no-op、Save/Reopen）。
