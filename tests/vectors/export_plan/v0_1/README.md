# ExportPlan v0.1 vectors

这些 JSON 文档使用语言无关 schema `movix.export_plan.vector.v0.1` 固定
当前 preset、Program partition、绝对视频/音频 grid、ordered audio
contributions 与 frame target 可观察结果。零贡献写空数组，一项逐值保留；
向量不重新选择音频，而是消费 Clip 的 Element。

向量内嵌由当前writer生成的规范`movix.project.v0.6`输入，并由唯一v0.6 reader
直接读取；ExportPlan本身不进入Project JSON。Python适配器位于
`tests/export/test_export_plan_vectors.py`，Project重建入口位于
`tests/vectors/export_plan/generate_basic_program_project.py`。其他语言实现应读取同一
精确`{value, timescale}`时间值，不转换为浮点数。

v0.11.2 在同一 schema 中补入固定、无歧义的 `output_color_contract` expected
value；它是战略确认后的纯契约增量，不追溯声称 v0.11.1 当时已经实现颜色 DTO。
