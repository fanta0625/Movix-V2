# 剪映录屏对齐：功能库、特效反馈、切点转场与 Inspector 联动（2026-11-02）

本目录是本轮 UI/交互对齐的**真实 Workspace 截图证据**。所有图片都由同一份
`capture.py` 通过正式 `WorkspaceWindow`、真实主题/中文 catalogue 和真实 Qt Quick
Timeline leaf 产生，使用真实 `grab()`/`grabWindow()` 像素，没有手工绘制或后处理。

参考来源：用户提供的剪映操作录屏（240.98 s，3840×2088，30 fps）。录屏的实际
动作索引与逐项对齐结论见本轮交付说明；本文只记录图片的生成条件与判定。

## 生成条件（before/after 完全一致）

| 项目 | 值 |
| --- | --- |
| 窗口 | `WorkspaceWindow.resize(1600, 900)`，`show()` |
| 时间线缩放 | `zoom_in_until_scale_at_least(2)`（真实 Zoom In 工具，水平 2×） |
| 主题 / 语言 | 真实 `_QtSemanticThemeOwner`（Dark）+ `_QtTranslationOwner(locale=zh_CN)` |
| 平台 | `QT_QPA_PLATFORM=offscreen`，设备像素比 1 |
| 环境变量 | `QT_QPA_FONTDIR=C:/Windows/Fonts`（离屏 Qt 自己的字体库为空，不设则该环境的文字全是 tofu，无法判断可读性） |
| 时间线裁切 | 同一 leaf 区域，统一裁到 `1146x170`（标尺 + 第一条 Media 轨 + 上下文） |
| fixture | `tests/fixtures/media/av_sync_preview.mp4`，25 fps |
| 工程 | 一条 Media 轨，两个相邻 50 帧 Video Clip（`clip-0` 0–2 s、`clip-1` 2–4 s） |
| 每个系列 | 各自新开一个窗口，避免上一手势残留 |

`before` = `git archive HEAD`（HEAD `5a73d76`）源码快照，在 `tests/.tmp/` 内解出后
运行同一脚本；工作树未被切换、恢复或覆盖。`after` = 当前工作树。

复现（两套命令只差 `PYTHONPATH`）：

```bash
# after（当前工作树）
PYTHONPATH=$PWD:$PWD/src QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=C:/Windows/Fonts \
  python tests/manual_smoke/2026-11-02-jianying-ui-align/capture.py \
  --out tests/manual_smoke/2026-11-02-jianying-ui-align/after

# before（HEAD 源码快照，不接触工作树）
mkdir -p tests/.tmp/baseline && git archive HEAD | tar -x -C tests/.tmp/baseline
cp src/movix/_native.pyd src/movix/*.dll tests/.tmp/baseline/src/movix/
cd tests/.tmp/baseline
PYTHONPATH=$PWD/src:$PWD QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=C:/Windows/Fonts \
  python <repo>/tests/manual_smoke/2026-11-02-jianying-ui-align/capture.py \
  --out <repo>/tests/manual_smoke/2026-11-02-jianying-ui-align/before
```

## 图片清单与判定

| 图片 | 状态 | before | after |
| --- | --- | --- | --- |
| `library-effects.png` | 功能库「特效」分类 | 卡片 100×70（1.43:1），图形是两个叠放的圆角块，与真实工具无关 | 卡片 112×63（16:9 画面框 + 名称行），每个工具一个可读的画面内符号 |
| `library-transitions.png` | 功能库「转场」分类 | 同上 | 交叉淡化显示左右融合带，淡入/淡出显示单侧纯色 |
| `timeline-clip-selected.png` | 单选 `clip-0` | 白色 2 px 主选中描边 | 不变（既有选中反馈已对齐，未改） |
| `timeline-effect-applied.png` | 拖入 `Blur` 后 | 名称带下方一条接近不透明的 `brand_blue` 条 | 同一条覆盖条改为 62% 透明并给名称加描边，缩略图仍可见 |
| `timeline-effect-selected.png` | 点击该特效条 | `accent_violet` 2 px 描边（与 added 态几乎无差别） | 同上，选中态更明显（主体更亮 + 描边） |
| `timeline-cut-normal.png` | 已放置 1 s 交叉淡化，无 hover/选中 | 深色 scrim（`timeline_background` 50%）+ 斜纹，块内顶部挤压的转场名 | 浅色 seam wash + 斜纹，块内左上名称 chip、中心 `›‹` 切点标识 |
| `timeline-cut-selected.png` | 选中该转场 | 选中色矩形，描边随 body 一起被 50% 透明压暗 | 独立的全强度 `accent_violet` 2 px 描边 + 两端手柄 + 顶部右侧精确时长 `1s` |
| `timeline-cut-short-selected.png` | 同一转场改成 3 帧（0.12 s；本图在 2× 缩放下属**宽块**路径，实绘约 24 px）并选中 | 只有一块几乎不可辨的灰白块，名称挤压成乱码，没有可命中的中心标识 | 保持真实宽度的窄块 + 缩小版切点标识 |
| `inspector-transition.png` | 转场 Inspector | 只有「时长（帧）」数字框 | 增加「时长」行：滑杆（上限=真实可用余量）+ 精确秒数 `1s`，与帧值同源 |
| `library-after-cancelled-drag.png` | 锁轨拖入后取消 | 提示行仍是静态说明，指针状态依赖上一次手势 | 提示行回到静息文案，指针不再停留在 copy/forbidden |

## `10` 逻辑 px 最小命中通道的实测（本轮返修，2026-11-02）

> 历史记录：本节数值属于 2026-11-02 的 10 逻辑 px 命中层。当前语义（16 px 最小通道、宽块两侧各外扩 2 px 覆盖可见抓手、按实绘矩形解析裁剪/移动）见 [2026-11-03 统一转场块](../2026-11-03-transition-block/README.md) 与 [Effects Contract](../../../docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)。以下用例只证明扩展通道的可达性上下界，不证明可见边框的裁剪语义。

上面那张 3 帧截图在 2× 缩放下实绘约 24 px，属于宽块路径，**不能**用来说明“块外仍命中”。
最小命中通道由以下两个手势测试单独证明（数值为该次运行的真实投影/实绘值）：

| 用例 | 缩放 | 投影宽 | 实绘宽 | grow | 通道区间 | 通道内、矩形外的点击 x | 通道外点击 x | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 帧转场（`tests/ui/test_transition_seam_semantic.py`） | 默认密度 0.0795 | 0.318 px | 1.0 px | 4.841 | [170.741, 180.741]，矩形左边界 175.582 | 174（矩形左边界外 1.582 px） | 167 | 通道内选中该转场（`selected_overlay_id` = 该转场 id，Inspector 转“转场”页）；通道外不解析，`selected_overlay_id` 被清空 |
| 1 帧字幕 cue（`tests/ui/test_qt_caption_timeline_semantic.py`） | 1× | 4.0 px | 4.0 px | 3.0 | [357, 367]，矩形左边界 360 | 359（矩形左边界外 1.0 px） | 354 | 通道内选中 `cue-narrow`；通道外不选中 |

两个用例同时断言：选中不是编辑——绘制几何、持久时长、`history`、`dirty` 与 `revision` 均与手势前
一致；并把命中常量临时改为 `1` 做过反向验证（同一点击不再命中），证明测试确实进入该分支。
同一命中循环也服务 Graphics 对象与 Clip 特效条（无 kind 条件），它们的 kind 专属分派未改，
由既有 `test_qt_timeline_graphics_semantic.py` / `test_clip_effect_stack_semantic.py` 覆盖。

## 时长滑杆的证据边界

Inspector 的「Length」滑杆只改**编辑值**：帧值、秒数文本、合法上限三者即时同步，时间线覆盖
（块宽）在 **Apply 提交后**才更新。参考录屏里的“拖动时覆盖即时变化”**没有**实现，本轮也
没有引入转场草稿/实时覆盖机制。

## 证据边界

- offscreen 只证明真实控件的布局、覆盖几何、选中态与本轮投影值；不证明物理窗口、
  真实 DPI、hover 手感、系统指针形状或物理声音。
- 该环境里 QML filmstrip 采样一直是 `pending`（`filmstrip_visuals` 全部 pending），
  所以 Clip 主体显示的是卡片底色占位而不是真实画面帧；before/after 同样如此，
  覆盖条与转场块的几何/配色对照不受影响。
- 属性页 `特效参数` 的截图没有列入：本 fixture 的 Asset 没有
  `expected_media_baseline`，`build_clip_compositing_projection` 按既有规则返回
  `None`（不猜缺失的源尺寸），因此该页正确地显示空状态。特效参数与 Inspector
  同源联动由 `tests/ui/test_clip_effect_stack_semantic.py` 与
  `tests/ui/test_qt_workspace_library_add_semantic.py` 覆盖，不用截图冒充。
- 转场右键菜单、剪映的「应用全部」批量转场、会员/下载/商城体系不在 Movix 能力范围，
  未实现也未截图。
- 浅色转场块与中心标识只证明几何/配色/命中与参考方向一致；**真实缩略图上叠放的遮挡与可读性
  仍未被这批占位底色的截图证明**（见上一条 filmstrip 采样限制）。
