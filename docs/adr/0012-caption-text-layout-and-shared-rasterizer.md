# ADR-0012：Caption 文字排版与共享光栅化边界

- 状态：Accepted
- 日期：2026-10-20
- 影响范围：`movix.core` caption 值对象与持久形状、`movix.program` 字幕层、`movix.media.caption_rendering`、Rust `movix_native` caption stage、`movix.export` burn-in、`movix.ui.qt` Preview 呈现
- 相关来源：[Captions Requirements](../product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) `TGC-REQ-043`–`TGC-REQ-062`、`TGC-REQ-127`–`TGC-REQ-136`；[Caption Contract](../captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md)；[ADR-0009](0009-local-rust-engine-and-ai-relay-boundary.md)

## 1. 问题

字幕需要 Unicode 多行排版（中文、拉丁、日文、韩文与混排）、字体发现、字形覆盖检查和高质量抗锯齿光栅化，并且 Preview 与 Export 必须对同一冻结工程产生同一布局与同一像素。产品同时禁止 Qt 成为节目文字像素的唯一 owner，也禁止两端各做一套排版/光栅化算法，并且不得手写通用字体排版引擎。

## 2. 备选方案

| 方案 | 说明 | 主要代价 |
| --- | --- | --- |
| A. 用 Qt（`QTextLayout` / `QPainterPath`）排版与绘制，Export 复用同一 Qt 路径离屏渲染 | 零新依赖，Widgets 原生 | Qt 成为节目像素 owner；Export 必须依赖 Qt；与既有共享 Rust compositor 分叉；headless 导出受 GUI 栈牵制 |
| B. 用 Rust `cosmic-text`（`swash` 后端）实现唯一条字幕 stage，Python 只传纯值，Preview/Export 都调用同一入口 | 单一实现、与既有共享 compositor 同一层、无 Qt 依赖、可控字体观察 | 引入一个 Rust crate 依赖；需要自建字形覆盖查询与排版盒映射 |
| C. Python 侧用 `fontTools`/`freetype-py`（或 Pillow）自建排版 | 纯 Python，无 Rust 依赖 | 需要自写换行/shaping，性能与正确性风险高；与共享 compositor 边界重复 |

## 3. 决定

采用 **方案 B**：

1. `native/movix_native` 增加 `caption` stage，依赖 `cosmic-text =0.19`（`std` + `swash`，`default-features = false`）。它拥有字体发现、UAX#14 换行、shaping、字形光栅化与描边/阴影/背景合成。
2. `movix.media.caption_rendering` 是唯一 Python 入口（`CaptionPaint` / `paint_caption_on_canvas` / `observe_caption_font` / `caption_missing_glyphs` / `caption_font_families`）；它只传精确的有理数分子/分母与 8 位 RGBA，不传 float、不传 Qt 或字体 handle。
3. Preview 与 Export 都通过该入口在既有 Program Canvas RGB24 上叠加同一字幕层：Export 在 `_pyav_backend` 合成后调用，Preview 在把同一 compositor 输出转换为 `QImage` 之前调用。Qt 只显示结果，不参与文字布局。
4. 字幕固定叠加在视频层合成之上，与 Clip Transform/Opacity/blend/effects/color 及 Timeline transition 正交；颜色沿用 Color Contract 的 SDR/BT.709 Program 意图。

## 4. 后果

- 单一实现使 `TGC-REQ-008`（Preview/Export 同一语义）可被像素证据验证，而不是靠约定。
- 字体可用性、字体族列表与字形覆盖成为可观察的纯值结果，`TGC-REQ-054`–`TGC-REQ-061` 的 fallback 与阻塞判断无需解析错误文本。
- `native/` 的构建面扩大到字体系统：Windows 上需要系统字体目录可读；无字体环境必须返回 typed 失败（`caption_*`），不得静默改用内嵌字体。
- 缺少交叉平台字体验证（Linux/macOS 字体目录、RTL、彩色 Emoji）。这些按 Product 明确延期，不因本 ADR 自动成立。
- 若未来需要 GPU 文字或逐字动画，替换点是 `caption::paint_rgb24` 与 `paint_caption_on_canvas` 这一对边界，而不是 UI 层。

## 5. 替换条件

出现下列任一情况时重新评估本决定，并要求原子替换而非双跑：

1. 需要逐字动画、可变字体轴或 GPU 文字光栅化等 cosmic-text 不适合的能力；
2. 需要跨平台确定性字体渲染（同一字体文件在 Windows/Linux 产出可比较像素）；
3. cosmic-text 上游停止维护或不再满足许可要求。
