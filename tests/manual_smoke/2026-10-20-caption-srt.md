# 2026-10-20 字幕编辑与 SRT 交付验收记录

范围：首次 P1 Caption Track / cue / 统一样式 / 主要轨 / SRT 导入候选 / Burn-in / SRT sidecar / 字体可靠性闭环。
用户已授权以自动测试代替其窗口观察；本记录只声明自动验收覆盖的部分，其余边界明确标为 `DEFERRED`。

## 1. 覆盖的 Product 条目

- 产品来源：[Titles / Graphics / Captions Requirements §9–§10](../../docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md)。
- 本批覆盖：`TGC-REQ-001`、`004`、`006`、`007`、`008`、`089`–`160` 中与 Caption 相关的条目。
- 场景覆盖：`TGC-SC-015`–`033`（除多语言同屏与 AI 相关项）。
- 未覆盖：`TGC-REQ-013`–`088`（Title / Lower Third / Graphic / Title Fade）、`TGC-REQ-161`–`168`（AI Caption）、`TGC-SC-001`–`014`、`034`、`035`。

## 2. 自动证据分层

| 层 | 测试入口 | 关键断言 |
| --- | --- | --- |
| Core 模型与时间 | `tests/core/test_caption_model.py` | 封闭样式参数范围、BCP-47 规范化、cue 非空/排序/同轨不重叠、帧对齐校验、SRT 毫秒↔帧政策（含半帧向上与折叠帧） |
| 持久格式 | `tests/core/test_caption_model.py`、`tests/core/test_composite_clip_codec.py` | v0.11 `caption`/`main_caption_track_id` round-trip、closed 字段拒绝、未知/非法数据拒绝、`kind: "subtitle"` 拒绝 |
| Editing 事务 | `tests/editing/test_caption_edits.py` | 11 类 operation 各一个事务、Undo/Redo、no-op 零 history、locked/stale 零副作用、split/merge 文本显式分配 |
| SRT 候选 | `tests/app/test_caption_import.py` | 编码政策（UTF-8/UTF-16/GB18030/拒绝）、序号乱序、非法时间、反序/零时长、重叠（候选内与既有 cue）、修正、取消、stale 绑定、原子提交 |
| Program 语义 | `tests/program/test_program_captions.py` | 主要轨逐帧可见性、cue 起止边界、相邻与 gap、多语言切换后仅一条可见、冻结窗口语义 |
| 共享渲染与字体 | `tests/media/test_caption_rendering.py` | 中文/英文/多行/混排布局、样式参数生效、alpha、缺字体 typed 失败、缺字形报告、`caption_display_raster_size` 栅格尺寸与 `resolve_caption_font_for_preview` 的替换/保留两类策略、fallback 受限 |
| Export Burn-in | `tests/export/test_caption_export_backend.py` | 25 帧真实 PyAV 输出：cue 内区字幕像素 > 500、cue 外/前后零残留、缺字体/缺字形 preflight 阻塞且不产出文件 |
| SRT sidecar | `tests/export/test_caption_sidecar.py` | canonical SRT 往返、仅文本与时间、无主要轨/空轨拒绝、覆盖授权、取消与失败无部分文件、与 Burn-in 独立就绪 |
| 真实 Workspace（Inspector） | `tests/ui/test_qt_caption_edit_semantic.py` | 真实 Inspector 控件：建轨/语言/主要轨、cue 新增、样式提交、Undo/Redo、Save/Reopen、同轨重叠零副作用、SRT 导入真实对话框修正与原子提交、取消零副作用 |
| 真实 Workspace（Timeline cue） | `tests/ui/test_qt_caption_timeline_semantic.py`、`tests/ui/test_timeline_caption_projection.py` | 真实 Timeline 控件：Caption Track lane 内 cue 矩形渲染、点击选中与 Inspector 列表同步、帧精确 move、双边 trim、同轨重叠拒绝零副作用、Escape 取消零副作用、锁轨拒绝、Undo/Redo、Save/Reopen 与 zoom/滚动后命中一致；纯投影测试固定几何、帧对齐、lane 高度与 stale envelope 拒绝 || 真实 Preview 像素 | `tests/ui/test_qt_preview_caption_pixels.py` | 真实 Program Monitor 输出：cue 内与无字幕对照帧的像素差、gap/前后帧与对照一致、seek 回看不残留 |
| 黑场 Program 画布帧 | `tests/app/test_preview_program_canvas_frame.py`、`tests/ui/test_qt_preview_caption_black_gap.py`、`tests/export/test_caption_export_gap_backend.py` | 无视频层但有上屏 cue 的帧解析为「零层 + caption」demand；真实 Preview 在该帧输出规范黑底 + 字幕像素（band 外严格为 0）、无 cue 的 gap 仍是 gap、离开 cue 无残留、旧 generation 帧被拒、fresh scopes 测到字幕像素并在离开 cue 后失效；真实 Export 在相同 gap 帧烧录同样字幕且 cue 结束后零残留 |
| 真实 Preview 字体可靠性 | `tests/ui/test_qt_preview_caption_font_reliability.py` | 缺字体时受限 fallback 与持久警告文本（点名请求字体/临时字体/轨道），且不写 Project/history/dirty |
| i18n | `tests/ui/test_qt_translation.py` | 新增字幕文案在 `zh_CN` catalogue 中解析、非 `zh_CN` 保持 English source |
| 公共面 | `tests/*/test_public*`、`tests/test_application_entry.py` | `__all__` 唯一性、caption 公共名称可导入 |

## 3. 本轮实际运行的命令

```powershell
$t="E:\projects\Movix-V2\tests\.tmp\<task-id>"
$env:TMP="$t\os-temp"; $env:TEMP="$t\os-temp"; $env:TMPDIR="$t\os-temp"
$env:PYTHONPYCACHEPREFIX="$t\pycache"
python -m pytest -q -p no:cacheprovider --basetemp="$t\pytest-full"
```

结果与精确数字见交付消息；任务临时数据位于 `tests/.tmp/` 下的任务目录，交付前按规则清理。

## 4. 未覆盖边界（DEFERRED）

- 正式窗口的物理呈现、混合 DPI、真实焦点/hover、native 文件对话框矩阵：offscreen 通过不等于物理窗口体验。
- 物理声音、严格 present 与性能阈值。
- Timeline cue 与 Inspector 的多选批量 move/trim、Timeline 侧 split/merge/duplicate 手势、跨轨 cue 移动与吸附、逐字动画、花字、滚动字幕、ASS/WebVTT/embedded captions、自动转写与翻译。
