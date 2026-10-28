# Project JSON v0.14

状态：**current 唯一持久格式**。writer 只写 `movix.project.v0.14`，reader 只接受该 schema；v0.13 及更早文档被结构化拒绝（`ProjectFormatErrorCode.UNSUPPORTED_SCHEMA`）。历史形状见 [v0.13](PROJECT_JSON_V0_13.md)，不再被读取（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。

v0.14 = v0.13 + Clip-owned `lut`。**除下述增量外，字段、顺序、闭合规则与语义与 [v0.13](PROJECT_JSON_V0_13.md) 完全一致**：本文只描述增量，其余字段的字段级表格仍以 v0.13 / [v0.12](PROJECT_JSON_V0_12.md) 的章节为准（形状未变，只有 schema token 变化）。语义 owner：[Color Management Contract §12](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md#12-受控-lut-滤镜colr-uc-0012026-10-28-交付)。

## 1. 增量：`timeline.tracks[].items[].lut`

`type: "clip"` 文档新增一个**可选**字段 `lut`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `lut.lut_id` | string | 被应用 LUT 文件的精确内容身份：`"sha256:"` + 64 位小写十六进制 |
| `lut.name` | string | 应用时捕获的显示标签，1..120 字符，不含控制字符；仅展示，不参与解析 |
| `lut.size` | integer | 声明的 3D 网格边长，2..65 |
| `lut.intensity` | `{numerator, denominator}` | 精确强度，已约分，落在 `[0, 1]` |

- **省略该字段**表示该 Clip 没有创意 LUT；出现时四个字段全部必填且闭合（额外字段是格式错误）。
- 只允许出现在含视频 Element 的 Clip 上；无视频 Element 的 Clip 携带 `lut` 是格式错误。
- `lut_id` 不是路径、不是名称、不是库槽位；解析时按内容身份查找库，缺失即阻塞（见 Contract §12.5–§12.6）。
- `intensity = 0` 合法，表示文档化恒等（不读取 LUT 内容、逐字节保持 pre-LUT 栅格）。
- `name` 在写入前做 `strip()`；空标签、超长标签、控制字符、非约分/越界强度、越界边长、非法摘要都是结构化格式错误。

```json
{
  "type": "clip",
  "id": "clip-a",
  "name": "Shot 01",
  "primary_element_id": "element-v",
  "timeline_range": {"start": {"value": 100, "timescale": 25}, "duration": {"value": 50, "timescale": 25}},
  "metadata": {},
  "elements": [{"kind": "video", "...": "..."}],
  "compositing": {"...": "..."},
  "effects": [],
  "color": {"exposure_stops": {"numerator": 0, "denominator": 1}, "...": "..."},
  "lut": {
    "lut_id": "sha256:6f1c0f1c2f3a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8f90a1b2c3d4",
    "name": "Warm Film",
    "size": 17,
    "intensity": {"numerator": 3, "denominator": 5}
  }
}
```

## 2. 迁移

没有迁移器：v0.13 及更早文档整体被拒绝（[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)）。重新保存为 v0.14 后，未携带 `lut` 的 Clip 语义不变。

## 3. 验证入口

- `tests/core/test_clip_lut.py`（值校验、video-only 存在规则、往返与拒绝矩阵、结构传播）；
- `tests/editing/test_clip_lut_edit.py`（单事务、Undo/Redo、no-op、锁轨/stale、Save/Reopen）；
- `tests/fixtures/media/*.movix.json`（当前 schema 的生成式 fixture 与固定摘要）。
