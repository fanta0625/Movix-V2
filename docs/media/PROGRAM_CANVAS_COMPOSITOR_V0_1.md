# Program Canvas 共享 Compositor 边界 v0.1

## 1. 状态与 owner

- 契约版本：`movix.media.format-canvas-compositor.v0.1`。
- 状态：**已实现并接线**（`movix.media` 唯一共享物理 compositor 的公共纯值入口）。
- owner：`movix.media` 拥有该公共边界与本地物理实现；像素阶段顺序、覆盖/合成公式、几何与颜色边界由 [Effects / Compositing Contract §6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有，本文不复制。消费方为 Preview（`movix.app`/native）与 Export（`movix.export`）两端。
- 依赖：本文边界只依赖 `movix.core` 公共值与 optional 本地引擎；**不 import `movix.program`/`movix.export`/Qt**，不读取 Project/Timeline 语义。

## 2. 公共入口

`movix.media` 根公开面新增：

| 名称 | owner module |
| --- | --- |
| `CanvasCompositorLayer` | `movix.media.compositing` |
| `compose_program_canvas_layers` | `movix.media.compositing` |

```python
def compose_program_canvas_layers(
    canvas: ProgramCanvas,
    layers: Sequence[CanvasCompositorLayer],
    *,
    caption: CaptionPaint | None = None,
    graphics: GraphicsPaint | None = None,
    raster_scale: Fraction = Fraction(1),
) -> bytes: ...
```

- `layers` 是 **bottom-to-top** 有序层序列；调用方负责层选择、层序与逐层参数的语义，本文边界不重选、不重排、重算。
- `CanvasCompositorLayer` 携带：tightly packed RGB24 `raster` 与尺寸、Core `VideoDisplayTransform`、`source_pixel_aspect_ratio: Fraction`、Clip-owned `ClipTransform`（含 `mirror_horizontal`）/`opacity`/`ClipBlendMode`。`ClipBlendMode` 的四个 closed token（normal/multiply/screen/overlay）全部由同一物理实现执行；输入必须是调用方已归一化的 8-bit RGB24。
- 返回 tightly packed `round(CW · CP · S) × round(CH · S)` RGB24 最终 Canvas 字节（`S = raster_scale`），无输入层时返回全黑画布。
- `raster_scale` 是**派生的预览执行参数**（`(0, 1]`，精确 `Fraction`）：它按同一精确比例缩放画布显示光栅与中心、画布像素单位的 Clip position、源栅格与“源显示像素”单位的效果参数；`scale`/`rotation`/归一化 crop·mask·key 参数/opacity/blend/转场权重不变。因此归一化构图、阶段顺序与效果强度不随档位改变，`S = 1` 时输出与不传该参数逐字节相同。Export 只使用 `S = 1`；像素阶段与几何语义由 [Effects / Compositing Contract §6.4/§7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 拥有。

## 3. 不变量与错误

- **唯一实现**：Preview 与 Export 同批调用这一入口，不存在第二 compositor；native `movix._native` 是本边界包装的物理实现，消费方不得直接 import 私有实现。
- 输入校验在构造/调用前结构化拒绝：非 `bytes` raster、非正整数尺寸、raster 长度不匹配、非正 `Fraction` PAR、非 `ClipTransform`/`ClipBlendMode`、`opacity ∉ [0,1]`、未知 blend token。物理合成失败经本地引擎转为 `MediaError` typed 结果，不返回部分帧；未知 token 在 native binding 同样 typed 拒绝，不 fallback 到 Normal。
- 层序、精确样本与颜色归一化不属于本文；跨端只在“相同归一化 RGB24 输入 + 相同参数 → 相同 Canvas RGB24”阶段承诺逐字节一致（[Effects Contract §6.6](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)）。

## 4. 测试入口

`tests/media/test_program_canvas_compositor.py`、`tests/media/test_program_canvas_preview_scale.py`（预览档位投影）、`tests/export/test_shared_compositor_consumption.py`，以及原生 `compositor`/`executor`/`session` 的档位单测。
