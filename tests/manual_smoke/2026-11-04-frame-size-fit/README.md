# 新片段画布适配与显式完整显示/铺满：Workspace 对照图（2026-11-04）

本目录是 `FXK-UC-005` 的**真实 Workspace 截图证据**，不是效果稿。所有图片都由同一份
`capture.py` 通过正式 `WorkspaceWindow` 产生，画面是真实窗口像素（Preview 来自真实解码帧），
没有手工绘制或后处理。

## 生成条件（两套完全一致）

| 项目 | 值 |
| --- | --- |
| 窗口 | `WorkspaceWindow.resize(1920, 1080)`，`show()` |
| 平台 | `QT_QPA_PLATFORM=offscreen`，`QT_QPA_FONTDIR=C:/Windows/Fonts`，`zh_CN` catalogue |
| fixture | `tests/fixtures/media/preview_25fps.mp4`（160×96、25 fps、50 帧） |
| 工程 | 空 Timeline、单 Media 轨、画布 1920×1080（PAR 1:1）、确认 BT.709 输入解释 |
| 手势 | 真实 Media Panel 卡片拖到时间线空白画布（`driver.drag_media_asset_to_timeline`），停在 0.48 s |
| 说明 | Timeline 区域来自同一窗口内 `quick_view.grabWindow()` 的真实像素，因为 `QWidget.grab()` 不合成 Qt Quick native child window；Preview/Inspector/状态栏仍是 `window.grab()` 像素 |

`before` = `git archive HEAD`（HEAD `24842e5`）的源码快照，在 `tests/.tmp/` 内解出后运行同一脚本；
工作树未被切换、恢复或覆盖。`after` = 当前工作树。

复现：

```bash
# after（当前工作树）
PYTHONPATH=$PWD:$PWD/src QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=C:/Windows/Fonts \
  python tests/manual_smoke/2026-11-04-frame-size-fit/capture.py \
  --out tests/.tmp/evidence-frame-size-after

# before（HEAD 源码快照，不接触工作树）
mkdir -p tests/.tmp/evidence-frame-size-baseline
git archive HEAD | tar -x -C tests/.tmp/evidence-frame-size-baseline
cp src/movix/_native.pyd src/movix/*.dll tests/.tmp/evidence-frame-size-baseline/src/movix/
cd tests/.tmp/evidence-frame-size-baseline
PYTHONPATH=$PWD/src:$PWD QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=C:/Windows/Fonts \
  python <repo>/tests/manual_smoke/2026-11-04-frame-size-fit/capture.py \
  --out <repo>/tests/.tmp/evidence-frame-size-before
```

## 图片清单与判定

| 图片 | 状态 | 应当看到 |
| --- | --- | --- |
| `before/placed.png` | 拖动前的代码（HEAD）：同一素材落到空 Timeline | 属性「缩放」= `1`（未适配）；160×96 画面缩在 1920×1080 画布中央，构图框只有画面本身大小 |
| `after/placed.png` | 拖动后的代码：同一素材落到空 Timeline | 属性「缩放」= `45/4`（11.25×）；画面等比完整显示、上下满高、左右各留约 60 px 黑边，构图框覆盖整幅可见画面；属性面板出现「完整显示」「铺满画布」 |
| `after/fill.png` | 在 `after/placed` 状态下点击「铺满画布」 | 属性「缩放」= `12`；画面横向铺满整幅画布，超出上下边界的部分被画布裁切（无黑边）；状态栏「已让片段铺满画布。」 |
| `after/fit.png` | 再点击「完整显示」 | 回到 `45/4` 与 `after/placed` 相同的完整显示构图；一次操作一次 Undo |
| `after/rotated-fill.png` | 在该 Clip 的属性「旋转」输入 `45`（真实 Inspector 字段提交）后点击「铺满画布」 | 属性「缩放」= `8838837/400000`（160×96 源在 1920×1080 画布上 45° 覆盖所需比例 ≈ 22.097，不是外接框基准的 0.905），「旋转」仍为 `45`；旋转后的画面覆盖整幅监视画布，四个画布角都是画面内容、没有背景露出 |

## 证据边界

- offscreen 只证明真实控件的值、构图几何、历史事务与 Preview 画面，不证明物理窗口/DPI、真实鼠标
  hover 手感或严格 present；这些仍按既有清单 `DEFERRED`。
- 像素级 Preview/Export 一致性由 `tests/ui/test_qt_frame_size_pixels.py` 用同一真实素材与真实 PyAV
  backend 断言（Preview 与导出帧的构图边缘、letterbox 与 fill 覆盖一致），本目录只提供人眼可读的
  Workspace 对照。
- Timeline 卡片的 filmstrip 内容依赖 offscreen 事件泵，两次运行的具体帧可能不同；判定以属性值、
  构图框几何与 Preview 画面为准。
- 「铺满画布」的覆盖判据是**画布四个角点都位于变换后的可见画面内**，不是轴对齐外接框覆盖画布：
  非直角旋转下外接框可以覆盖画布而画面并不覆盖（160×96 源 45° 时外接框基准给出 ≈ 0.905，四角全在画面外）。
  该几何由 `tests/app/test_frame_size_fit.py`（30°/45°/60°/135°、Crop、镜像、旋转+PAR）逐角断言；
  真实 Preview 与真实 PyAV Export 的四角像素一致性由 `tests/ui/test_qt_frame_size_pixels.py` 用
  `av_sync_preview.mp4`（整帧纯色、非黑）断言。上面的旋转截图运行在 `preview_25fps.mp4` 上，用于人眼确认
  “没有背景露出”，其角点颜色随素材内容变化，不作为像素判据。
