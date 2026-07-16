# ExportPlan v0.1 vectors

这些 JSON 文档使用语言无关 schema `movix.export_plan.vector.v0.1` 固定
Movix v0.11.1 的 preset、节目 partition、绝对视频/音频 grid 与 frame target
可观察结果。

向量内嵌规范 `movix.project.v0.2` 输入，但 ExportPlan 本身不进入 Project JSON。
Python 适配器位于 `tests/export/test_export_plan_vectors.py`。其他语言实现应读取同一
精确 `{value, timescale}` 时间值，不转换为浮点数。
