# Project JSON v0.19

状态：**current 唯一持久格式**。writer 只写 `movix.project.v0.19`，reader 只接受该 schema；
v0.18 及更早文档被结构化拒绝（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`）。
历史形状见 [v0.18](PROJECT_JSON_V0_18.md)，不再被读取
（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。

v0.19 = v0.18 + 每个 Asset 的 `validation`（媒体证据等级）。**除下述增量外，字段、顺序、闭合
规则与语义与 [v0.18](PROJECT_JSON_V0_18.md) 完全一致**：本文只描述增量。语义 owner：
[Media Probe / Import §9](../media/MEDIA_PROBE_IMPORT_V0_1.md#9-临时素材与后台完整校验2026-11-04-交付)。

## 1. 增量：Asset 的 `validation`

`assets[]` 新增**必填**闭合映射 `validation`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `state` | string | `full_scan_pending` \| `full_scan_ready` \| `full_scan_failed` |
| `declared_frame_rate` | object \| null | 容器/header 声明的帧率（`numerator` + `denominator` 正整数），**不是** cadence 证明 |
| `failure` | string \| null | 仅 `full_scan_failed` 的闭合失败 token |

`failure` 的闭合集合：

```text
location_unsupported
media_file_missing
media_access_denied
media_not_file
media_open_failed
media_probe_failed
media_dependency_missing
observation_changed
cadence_evidence_incomplete
binding_mismatch
validation_incompatible_with_edits
```

## 2. 语义与不变式

- `state = full_scan_ready` 时 `failure` 必须为 `null` 且 `declared_frame_rate` 必须为 `null`：
  已验证的 Asset 的 cadence 由它的 Stream 事实表达，文档不保留第二份声明。
- `state = full_scan_failed` 必须有 `failure`；`full_scan_pending` 不得有 `failure`。
- `full_scan_pending` / `full_scan_failed` 的每个 `VideoStream` 必须保持
  `frame_rate_mode: "unknown"` 且 `frame_rate: null`：header 推断绝不写成已证明 cadence
  （Core 以 `INVALID_ASSET` / `provisional_cadence_claim` 拒绝）。
- `declared_frame_rate` 只供放置时的 conform 决策使用，不参与帧映射、Preview 或 Export。
- `validation` 是持久语义事实（保存比较、内容摘要与统一 history 可见），但不计入封面帧的
  节目内容摘要：它改变消费者能做什么，不改变解码出的画面。
- 不存在兼容 reader、双 writer、migration 或 fallback：v0.18 文档整体拒绝。
- 运行期 observation/decoder token 不持久化：物理 revision 绑定是
  `expected_media_baseline`，证据接受权由当次 consumer 的 scope/revision 决定。

## 3. 验收

`tests/core/test_media_validation.py`（值/失败 token/默认、provisional cadence 拒绝、
v0.19 往返与拒绝矩阵）、`tests/editing/test_asset_media_validation_edit.py`
（单事务、Undo/Redo、no-op、身份保留）、`tests/app/test_media_validation.py`
（真实 PyAV 快速索引 → 后台完整校验 → 事务提交、失败与 stale 语义），
`tests/preflight/test_media_validation_gate.py` 与
`tests/ui/test_qt_media_validation_semantic.py`（Preview/Export 门禁与真实 Workspace 闭环）。
