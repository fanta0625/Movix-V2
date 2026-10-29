# Timeline Clip 交互与显示：改造前后对照图（2026-10-31）

本目录是本轮 Timeline 改造的**真实 Workspace 截图证据**，不是效果稿。
所有图片都由同一份 `capture.py` 通过正式 `WorkspaceWindow` + Qt Quick Timeline
leaf 产生，使用真实 `grabWindow()` 像素，没有手工绘制或后处理。

## 生成条件（两套完全一致）

| 项目 | 值 |
| --- | --- |
| 窗口 | `WorkspaceWindow.resize(1600, 900)`，`show()` |
| 时间线缩放 | `zoom_in_until_scale_at_least(2)`（水平 2×） |
| 平台 | `QT_QPA_PLATFORM=offscreen`，设备像素比 1 |
| 裁切 | 同一 leaf 区域，统一裁到 `1146x170`（标尺 + 第一条 Media 轨 + 上下文） |
| fixture | `tests/fixtures/media/av_sync_preview.mp4`，25 fps |
| 工程 A（特效/转场） | 一条 Media 轨，两个相邻 25 帧 Video Clip（`clip-0` 0–1 s、`clip-1` 1–2 s） |
| 工程 B（音量线） | 一条 Media 轨，一个 50 帧复合 Clip（Video + Audio Element） |
| 每个系列 | 各自新开一个窗口，避免上一手势的残留状态 |

`before` = `git archive HEAD`（HEAD `9e9e143`）的源码快照，在
`tests/.tmp/` 内解出后运行同一脚本；工作树未被切换、恢复或覆盖。
`after` = 当前工作树。

复现：

```bash
# after（当前工作树）
PYTHONPATH=$PWD:$PWD/src python tests/manual_smoke/2026-10-31-timeline-clip-interaction/capture.py \
    --out tests/.tmp/evidence-after

# before（HEAD 源码快照，不接触工作树）
mkdir -p tests/.tmp/evidence-baseline && git archive HEAD | tar -x -C tests/.tmp/evidence-baseline
cp src/movix/_native.pyd tests/.tmp/evidence-baseline/src/movix/   # 构建产物不入 git
cp src/movix/*.dll tests/.tmp/evidence-baseline/src/movix/
cd tests/.tmp/evidence-baseline
PYTHONPATH=$PWD/src:$PWD python <repo>/tests/manual_smoke/2026-10-31-timeline-clip-interaction/capture.py \
    --out <repo>/tests/.tmp/evidence-before
```

## 图片清单与判定

| 图片 | 状态 | 应当看到 |
| --- | --- | --- |
| `effect-legal-target.png` | 拖动 `Blur` 悬停在 `clip-1` 上、未释放 | 两版都高亮真正接收的 Clip；`after` 为 2 px `playhead` 描边 + 8% 淡填充 |
| `effect-refused-target.png` | 锁轨后拖动 `Sharpen` 悬停同一 Clip | `before`：完全无落点反馈（锁轨被静默跳过）；`after`：`error` 红色拒绝对角描边 |
| `transition-normal.png` | 已放置 `Cross Dissolve`，无 hover/选中 | `before`：仅底部一条洋红小覆盖条；`after`：45° 斜纹块覆盖 Clip 主体（名称带下方到卡底 12 px 自留裁剪带），块内顶部有 `Cross Dissolve` 名称 |
| `transition-selected.png` | 点击该转场 | `after`：`accent_violet` 2 px 描边且两端手柄可见；`before`：仅选中色矩形 |
| `transition-dragging.png` | 按住转场块中间拖动 | 两版都显示拖动草稿矩形；`after` 的草稿范围/斜纹与最终提交一致 |
| `composite-volume-line.png` | 复合 Clip 音频带上悬停 | `before`：没有音量线（只有波形基线）；`after`：白色音量线 + 圆形手柄（悬停态） |
| `composite-volume-dragging.png` | 按住音量线下拖半个 lane | 仅 `after`（`before` 无该能力）：线与手柄跟随候选值，指针旁显示 dB 提示 |

## 证据边界

- offscreen 只证明真实控件的布局、命中与提交结果，不证明物理窗口/DPI、真实鼠标
  hover 手感、native 库卡片拖拽光标或物理声音；这些仍按既有清单 `DEFERRED`。
- 画面中的 filmstrip/波形来自真实解码，但采样到达时机受 offscreen 事件泵影响，
  同目录两次运行的具体帧内容可能不同；对照判定以覆盖条/音量线几何与配色为准。
- 两张 `transition-*` 图底部的深色小卡片是功能库拖拽的跟随预览（两版一致），
  不属于转场覆盖条。
