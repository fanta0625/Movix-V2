# Movix v2 Effects / Compositing Contract v0.1

## 1. 状态、owner 与授权边界

- 契约版本：`movix.effects-compositing.v0.1`。
- 状态：**Accepted；Clip-owned 静态 Transform（position/scale/rotation）+ Opacity/Normal/Multiply/Screen/Overlay 多层视频合成、Cross Dissolve / Fade From Color / Fade To Color 转场、有序 Crop/Blur/Sharpen effect stack 与静态 Rectangle/Ellipse mask，以及 Transform.position/scale/rotation 与 Clip Opacity 的 Clip-local keyframe 动画完整闭环（Core 模型/求值、唯一 v0.10 codec、editing 事务、app command/Router、Program 逐帧求值与 per-frame segment、Inspector 控件、Timeline 参数 lane、中文 TS/QM）已接线；Clip-owned 水平镜像（`FXK-UC-002`，`ClipTransform.mirror_horizontal`）自 §9.6 起同批接通 Core/codec/Program/共享 compositor/Preview/Export/Inspector，是显式几何开关而不是负 `scale`**。精确参数、closed 编码、Program/Preview/Export 行为与唯一像素阶段顺序已收口；当前唯一持久格式为 v0.10（见 §4）。`Accepted` 本身不表示完整 Effects 产品或发布验收完成；§7.4 的 session-only monitor parameter draft
（Transform/Opacity/effect 参数/静态 mask/图形对象/音频电平的未提交值实时呈现）已接线，并自 §9.5 起
包含画布多选批量 Transform 的多目标草稿；颜色归一化、输入颜色解释与 Clip 基础校色由 [Color Contract](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 拥有；本契约保留共享 compositor 的归一化后 RGB24 阶段边界（见 §6.6）。以下规则除标注“既有/历史”外均为当前规范；接线、复审及验收证据见配套架构 §12 与[累计验收记录](../../tests/manual_smoke/2026-10-18-product-followthrough.md)。
- 长期 owner：[Effects / Compositing 长期架构 §4](../architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md)。Persistent 模型归 `movix.core`；事务/history 归 `movix.editing`；节目语义归 `movix.program`；物理合成执行归 `movix.media` 本地执行边界的**唯一共享 compositor**（Preview 与 Export 同批消费同一编译入口；Export 只保留自身 decode/encode/mux owner，见 §6.4/§8）；consumer policy 归 `movix.app` / `movix.export`；像素阶段顺序由本契约拥有。不新增长期 owner 或第三方依赖。
- 直接产品锚点：[Effects R1h §8](../product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) `FXK-REQ-052`–`FXK-REQ-061`、`FXK-SC-011`、`FXK-SC-011A`，以及 `FXK-REQ-001`–`FXK-REQ-012`、`FXK-REQ-129`、`FXK-REQ-132`、`FXK-REQ-135`。
- 上位决定：[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)、[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)、[ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。
- 覆盖范围：**Clip-owned 静态 Transform + Opacity + Normal/Multiply/Screen/Overlay 多层视频合成、Cross Dissolve / Fade From Color / Fade To Color 转场、有序 Crop/Blur/Sharpen effect stack + 静态 mask，以及 Transform.position/scale/rotation 与 Clip Opacity 的 Clip-local keyframe 动画**。Track/Sequence master effect 与节点式合成仍延后。旧“Opacity-only / Transform 不在首批 / 自动 fit / transition 延后 / effect stack 与 mask 延后 / keyframe 延后 / 非 Normal blend 延后”的表述均以本版为准。

## 2. 首批目标、非目标与不变量

### 2.1 目标（用户可观察完整闭环）

1. 源经 display transform / PAR 解释后按**原始显示尺寸居中**进入 Program Canvas：小素材不放大、大素材不缩小并由 Canvas 裁切；层实际覆盖区之外透出下层；全部层未覆盖处为节目黑底。
2. 不同 Media Track 上重叠的视频 Clip，上层 Clip 降低 Clip Opacity 后按 Track 顺序透出下层。
3. 用户通过**真实编辑入口**（Program Monitor 越界构图框 + 设置面板）提交 Transform / opacity 变更；一次明确提交只产生一个可撤销 history transaction。
4. Save/Reopen 完整恢复；Undo/Redo 精确恢复；dirty 与 saved baseline 一致；多标签隔离。
5. Preview 与 Export 对同一冻结 Project 使用相同层序、构图、覆盖率与合成语义；逐字节验收仅能在 §6.6 定义的规范化像素阶段进行，完整画面等价不作承诺。
6. Cross Dissolve / Fade From Color / Fade To Color 经真实入口添加、调整、删除；fresh handles 足够才提交；Program 逐帧解释精确权重与 source mapping，Preview/Export 共享同一加权 compositor；任何破坏性编辑明确拒绝或经确认后在同一事务删除转场。

### 2.2 非目标

- 自定义 blend、Track/Sequence master effect、节点图、Color 校色、Titles、Audio 效果；自由形状 / 多 mask / 跟踪 / mask 动画与首批之外的其他 transition 类型仍延后。
- 单 Clip 多视频 Element（ADR-0008 P1 = A 仍有效）。
- Track/Sequence master effect、节点式合成、插件/SDK。
- Inspector 具体控件布局与视觉（由 Desktop UI owner 定义）；本契约只要求存在真实、绑定 command 的编辑入口。

### 2.3 不变量

- Clip Transform / Opacity / blend mode 是 **Clip-owned** 持久节目意图；切换 Monitor、窗口、Track 可见性、Export preset 不得改写（`FXK-REQ-057`）。
- `Normal` 是明确、可重复的中性/默认语义；Clip Opacity 默认 1（`FXK-REQ-054`）。
- 同一 Clip 只有一份 Transform、一份 Opacity 与一个 blend mode；不得由 effect stack 或任何近义字段提供第二份同义参数（`FXK-REQ-037`、`FXK-REQ-057`）。
- 层序由 Track 顺序（`timeline.tracks` 规范 tuple，bottom-to-top）+ Element 顺序决定；Effects 不引入第二层序 owner（`FXK-REQ-052`、ADR-0008）。
- blend mode 是 closed token，只有 `normal`/`multiply`/`screen`/`overlay` 四个合法值；未交付/未知值不得 fallback 到 Normal，也不得冒充可靠结果（`FXK-REQ-055`–`056`）。
- 层外区域不因该层填黑而遮住下层；最终无层覆盖处才用节目黑背景（`FXK-REQ-053D`）。
- 单层、Normal、opacity = 1 仍须通过当前画面回归，但新默认 1:1 / crop 与当前自动 fit 不同，不得宣称新旧全图逐像素等价。
- 所有持久值精确、可解释；不使用 float 工程真相（`FXK-REQ-006`）。

## 3. 持久模型与身份

### 3.1 `ClipTransform`（新增）

一个 **Clip-owned** 固定值对象，仅当 Clip 含视频 Element 时存在：

```text
position_x:          Fraction   # 画布中心偏移，正方形显示像素；+x 向右
position_y:          Fraction   # 画布中心偏移，正方形显示像素；+y 向下
scale:               Fraction   # 等比缩放因子，> 0；默认 1
rotation_degrees_cw: Fraction   # 顺时针角度（度）；规范化为 [0, 360)；默认 0
mirror_horizontal:   bool       # Clip-owned 水平镜像；默认 false
```

- **锚点固定为源显示矩形的中心**：变换由 `(position_x, position_y, scale, rotation_degrees_cw)` 与一个闭合布尔开关 `mirror_horizontal` 描述，不可有第二锚点或 per-edge 数值。默认 `(0, 0, 1, 0, False)` 表示源显示尺寸居中且不缩放、不旋转、不镜像。
- **`mirror_horizontal` 是显式几何开关，不是负 `scale`、不是 `scale` 的一部分，也不是可动画参数**：它表示把 display-oriented 画面围绕源显示矩形中心水平翻转，应用顺序固定在 effect stack 之后、用户 `scale`/`rotation`/`position` 之前（§6.4）。动画参数的 closed 集合（position/scale/rotation/opacity，§3.7）不因它扩大；它不进入关键帧轨道，也不写入或合并进 `VideoDisplayTransform`。
- **单位**：`position` 是相对**画布显示坐标**中心的正方形显示像素；画布显示坐标为 `(CW * CP) × CH`（`CW/CH = canvas.width_pixels/height_pixels`，`CP = canvas.pixel_aspect_ratio`），x 向右、y 向下、单位 1 = 1 个正方形显示像素。非方形 Canvas PAR 因此被显式归一为正方形象素单位，`position` 不随 Canvas PAR 或窗口/DPI/zoom 改变。源像素宽高比（source PAR）是 admission 资源事实，只影响源显示尺寸，不改变 `position` 单位。
- **旋转与源 metadata 旋转不是同一个值**：`VideoStream.display_transform`（Core 持久，mirror + 90° 步进 rotation）先执行；`ClipTransform.rotation_degrees_cw` 是用户 Transform 的连续角度，在 display transform **之后**、围绕源显示矩形中心应用。两者不得互相写入或合并为单一持久字段。
- **持久值默认是 identity，placement 默认是“完整显示”**：`ClipTransform()` 本身仍是 `scale = 1`（保持 display transform / PAR 后的原始显示尺寸、居中、超出 Canvas 由 Canvas 裁切），因此 Core 构造、读写与既有工程恢复都不会隐式缩放。**新加入时间线的视频片段**使用 placement-time 的 frame-size 默认（§3.4.1）：按已准入的源显示尺寸与当前 Sequence Canvas 计算一次等比的“完整显示”构图并作为该 Clip 的持久 Transform 写入。它不是窗口/DPI/监视器 zoom 的效果，也不能由 decoder 或 compositor 重新推导。

### 3.2 `ClipCompositing`（新增）

```text
transform:  ClipTransform
opacity:    Fraction，规范化（最简分式），0 <= opacity <= 1，默认 1
blend_mode: ClipBlendMode closed token，合法值 normal | multiply | screen | overlay
```

- 它不是 effect stack entry：不可添加、删除、disable、重排或重复（`FXK-REQ-037`）。
- 归属是 **Clip**，不是唯一视频 Element；P1 每 Clip 至多一个视频 Element，但持久 owner 固定为 Clip。未来多视频 Element 落地前须重新决定参数 owner。
- 身份：由 `clip.id` 唯一确定（compositing 无独立 ID）；Program 层身份仍为 `(track_id, clip_id, element_id)`（既有）。
- **存在规则**：Clip 含 ≥1 个视频 Element ⇔ `clip.compositing` 必为 `ClipCompositing`；无视频 Element 的 Clip（纯音频 / 纯字幕 / 空不可能）`clip.compositing` 必须为 `None`。构造、mutation、codec 都按此双向规则校验。
- audio-only / subtitle-only Clip 不持有视频 Transform 或该合成参数对象。

### 3.3 合法范围、规范化与非法 typed 结果

| 字段 | 合法范围 | 规范化 |
| --- | --- | --- |
| `position_x`、`position_y` | `abs(value) <= CLIP_TRANSFORM_POSITION_LIMIT = Fraction(100_000)` | 精确 `Fraction`（自动约分） |
| `scale` | `CLIP_TRANSFORM_SCALE_MIN = Fraction(1, 100) <= scale <= CLIP_TRANSFORM_SCALE_MAX = Fraction(100)` | 精确 `Fraction` |
| `rotation_degrees_cw` | 任意有限 `Fraction` | Core 规范化为 `value % 360`，落在 `[0, 360)`；`0` 保留为 `0` |
| `mirror_horizontal` | JSON boolean / Python `bool` | 原样保留；非布尔（含 `int`、`None`、字符串）拒绝，不做 truthiness 转换 |
| `opacity` | `0 <= opacity <= 1` | 精确 `Fraction` |
| `blend_mode` | `normal` / `multiply` / `screen` / `overlay` | closed token，默认 `normal` |

- 范围常量属于 `movix.core` 领域，不由 Canvas/窗口/DPI 推导；position limit 远大于任何可执行 Canvas（native `MAX_CANVAS_DIMENSION = 16_384`），保证不依赖 renderer 常量。scale 1%–10000% 覆盖实际构图且保持精确有理数可表示。
- 非法值在 Core 构造/mutation 前结构化拒绝，不在 consumer 端钳制（`FXK-REQ-040`）：
  - `CoreError(ErrorCode.INVALID_CLIP, path="clips.<id>.compositing.transform.<field>", details={...})`，reason token 固定为 `invalid_clip_transform`；
  - `CoreError(ErrorCode.INVALID_CLIP, path="clips.<id>.compositing.<field>", ...)`，reason token 固定为 `invalid_clip_compositing`；
  - 缺失/多余 compositing 与视频 Element 不匹配时同用 `invalid_clip_compositing`。
- 不接受 float、NaN、无穷、bool；负 scale、越界 position、越界 opacity、未知 blend token 一律拒绝。

### 3.4 结构编辑传播规则（split / copy / detach / placement）

compositing 是 Clip-owned 固定内容，不因时间编辑改变；以下为精确规则：

| 编辑 | 规则 |
| --- | --- |
| move / slip / trim / ripple / roll | compositing 值逐值不变（同一 Clip 对象或等价重建），镜像随它保留 |
| split | 左右两侧按各自是否含视频 Element 决定：含视频的一侧复制原 compositing（值相等、无新身份）；不含视频的一侧为 `None`。跨越切点的视频 Element 会留在两侧，故两侧通常都有 compositing。 |
| overwrite residues（`split_clip_residues`） | 每个 residue 按其保留的元素集合：含视频则复制原 compositing，否则 `None` |
| copy / duplicate | 含视频的复制 Clip 复制原 compositing 值；新 Clip 获得新 `clip.id`，compositing 随宿主身份 |
| detach（部分/全部） | 每个结果 Clip 按“是否含视频 Element”决定：含视频的结果复制原 compositing，不含视频的结果为 `None`。分离出的视频 Clip 复制该值，纯音频/纯字幕结果不得带 compositing |
| placement / overwrite / insert / append | 含视频的新 Clip 使用 placement-time frame-size 默认（§3.4.1）：`ClipCompositing(transform=placement_video_transform(...))`，opacity 1、normal、无 effects/动画；与插入本身同一事务。无法证明源显示尺寸时整条 placement 拒绝（`placement_source_display_size_unknown`），不以 identity 冒充适配 |
| 新建工程 | 无 Clip，不涉及 |
| compiler（Simple Plan） | 仍写显式 `ClipCompositing()`（identity）：Simple Plan 是确定性编译/交换输入，不携带准入事实，也不重新测量；Formal 入口的默认构图只由 §3.4.1 的 placement owner 产生 |
| Remove video element（经由 detach/overwrite 使结果无视频） | 结果 Clip 的 compositing 被丢弃（`None`）；不得保留孤儿字段 |
| Undo/Redo | 逐值恢复 compositing（含默认与 `None`） |

实现必须在所有重建路径（`_clip_edit._rebuild`、`slip_clip`、`_detach._single_element_clip`、`_placement`、`_timeline_editor`、`app.timeline_editing`、compiler）显式传递或按上表清除该字段；不得依赖 dataclass 默认值静默丢失。水平镜像属于 `ClipTransform` 值本身，因此上述路径复制 Transform 时一并保留；任何只重建四个数值字段的路径（批量变换、单对象对齐、Inspector 数值提交、草稿）必须显式带上当前 `mirror_horizontal`，否则即为静默丢失镜像。

### 3.4.1 放置时 frame-size 默认（“Set to Frame Size”，2026-11-04 交付）

新加入时间线的视频片段必须一次落地即具备可用构图，不得先插入再补一次缩放提交。

- **owner**：`movix.app.placement.placement_video_transform`（唯一计算者）。`resolve_placement_plan`
  （Source 的 Append/Insert/Overwrite/Place 与 Media Panel drop 共用）和
  `target_patch.resolve_media_drop_plan`（Media Panel 直拖）在**同一 placement 计划**内调用它，并把结果冻结进
  `PlacementComponent.video_transform`；Core `assemble_clip` 只原样把它写进新 Clip 的 `ClipCompositing`。
  Core `Clip` 构造、通用 decoder、compositor、reader 与 compiler 都不参与该计算。
- **计算依据**：已准入的源显示尺寸 —— `PhysicalStreamSignature.coded_width/height` + `pixel_aspect_ratio`
  + Core `VideoDisplayTransform`，经 `movix.core.physical_video_display_extent` 换算为正方形象素显示尺寸；
  优先级为**本次 placement 的 fresh media observation**（即 Preview/Export 实际消费的同一事实），
  其次为工程持久 `ExpectedMediaBaseline`。低清预览帧、缩略图栅格、监视器尺寸、窗口尺寸与 DPI 一律不参与；
  容器 width/height 的猜测、默认 square pixel 或 `scale = 1` 都不得冒充结论。
- **比例**：`fit = min(canvas_display_width / source_display_width, canvas_display_height / source_display_height)`，
  其中 `canvas_display = (width_pixels × pixel_aspect_ratio) × height_pixels`。值保持精确 `Fraction`
  （`160×96` 源与 `1920×1080` 画布精确得到 `45/4`，同比例源精确得到 `1`）。结果超出
  `CLIP_TRANSFORM_SCALE_MIN..MAX` 时以 `placement_frame_size_out_of_range` 拒绝，不钳制。
- **居中**：`position = 0`，即既有“源显示矩形中心 + 画布中心偏移”锚点本身已表示居中；不得把 position
  写成画布宽高的一半。`rotation_degrees_cw = 0`、`mirror_horizontal = false`、无 effects、无动画。
- **范围**：只影响新加入的视频片段；打开既有工程、播放、seek、窗口缩放、切标签、切换监视器 Fit/zoom
  或修改项目 Canvas 都不重算。Copy/Paste、Duplicate、split/trim/detach 与 Save/Reopen 沿用被复制/恢复的值。
- **复合 Clip**：只有视频构图改变，音频 Element、源窗口、片段时长、时间位置与轨道都不变。
- **缺失事实**：源显示尺寸无法证明时，Source 路径以 `CoreError(INVALID_ASSET, reason=placement_source_display_size_unknown)`
  走既有 blocker 反馈，Media drop 以既有 `SOURCE_NOT_READY` blocker 拒绝整次放置；不会插入 identity 构图的片段。

### 3.5 Timeline-owned transition

转场是时间线级持久对象，不复制 Clip 几何、source mapping 或媒体事实：

```text
Transition {
    id: EntityId
    kind: cross_dissolve | fade_from_color | fade_to_color
    track_id: EntityId
    left_clip_id: EntityId
    right_clip_id: EntityId | None
    duration_frames: int          # positive Sequence edit frames
    alignment: center | before_cut | after_cut
    color: RgbColor | None
}
```

- Cross Dissolve 绑定同一 Media Track 上精确相接、无 gap/overlap 的两个 Video Clip；
  `left_clip_id` 为出点 Clip，`right_clip_id` 为入点 Clip。单侧 Fade 只绑定
  `left_clip_id` 的起始（Fade From）或结束（Fade To）边界，`right_clip_id`
  必须为 `None`，`color` 必须是显式 8-bit RGB；默认构造入口使用黑色。
- Fade 的 `alignment` 固定持久为 `center`，不表示切点对齐；Cross Dissolve 使用
  `center` / `before_cut` / `after_cut`。居中时切点前 `floor(N/2)` 帧、
  切点后 `ceil(N/2)` 帧；前/后对齐分别为 `(N,0)` / `(0,N)`。
- 出点侧所需额外余量为切点后帧数，入点侧为切点前帧数。Fade 不要求 Clip 可见范围
  之外的额外余量，但必须完整落在该 Clip 可见节目范围内。
- 同一 Track 的同一精确切点最多一个 Cross Dissolve；同一 Clip 的同一侧边界最多一个
  对应 Fade。再次添加必须引导调整、替换或取消，不能叠加。
- Core `timeline_transition_issues` 是结构/声明绑定检查的唯一入口：引用、同轨相邻、
  切点处双方 Video Element、时长不超出参与 Clip、重复切点/边界、已确认 Stream 与
  声明 source handle 边界。editing 在任何候选提交前调用它；未显式移除的 broken
  transition 使整个 transaction 以 `transition_conflict` 拒绝。
- 实际媒体 admission 由 app 在写入前完成：当前 Project revision、同一已确认 Stream、
  fresh 媒体事实/当前 source mapping，以及所需 handle 极值帧的真实 decode 证明。
  任一侧余量不足或 decode 失败整体拒绝；不自动缩短、补帧、冻结、移动 Clip、
  改变切点/节目长度或创建音频 crossfade。完成 admission 后仍只形成一个统一
  history transaction。
- `Project` 的持久 JSON owner 仍只有 Core；转场随 `timeline.transitions` 进入
  semantic snapshot，因此 dirty/saved baseline/Undo/Redo/Save/Reopen 精确覆盖。
  move/trim/split/delete/detach/overwrite/placement 等路径不得静默丢弃转场；
  用户确认“删除转场后继续”时，删除与结构编辑在同一 `ProjectEditRequest` 中完成。

### 3.6 Clip-owned effect stack 与静态 mask

功能库特效卡片可拖到视频 Clip 正文：命中对象决定效果归属，不使用拖动前的选择，
不创建独立特效轨。提交仍使用 `EDIT_ADD_CLIP_EFFECT`，一次释放一次事务，
效果的预览、导出、保存重开与既有效果栈完全同源。
转场卡片可拖到相邻视频 Clip 接缝；淡入/淡出分别对应 Clip 起点/终点。
释放只启动既有转场 admission，必须通过当前媒体状态与精确 handles 校验才提交，
不得用拖放绕过 §3.5。新转场使用现有默认参数，不继承其他目标的未提交草稿。
锁轨、非法落点、取消与过期手势零编辑；回归入口为 `tests/ui/test_qt_library_drop_semantic.py`。

一个 Clip 的 effect stack 是 **Clip-owned 有序 tuple**；entry 具有稳定 identity、closed kind、参数、持久 enabled 状态，blur/sharpen 至多一个静态 mask。Transform、Opacity 与 blend mode **不是** entry（§3.1/§3.2）。

字段结构：

    Clip.effects: tuple[ClipEffect, ...]             # 空 tuple = 无效果
    ClipEffect {
        id: EntityId                                  # 稳定 identity，不由顺序或类型充当
        kind: crop | blur | sharpen | chroma_key      # closed token
        params: CropEffectParams | BlurEffectParams
              | SharpenEffectParams | ChromaKeyEffectParams
        active_range: TimeRange | None  # Clip-local 半开区间；None = 整段
        enabled: bool                                 # 持久停用；默认 true
        mask: EffectMask | None                       # 仅 blur/sharpen
    }
    CropEffectParams    { left, top, right, bottom: Fraction }   # 默认全 0
    BlurEffectParams    { radius: Fraction }                     # 默认 8
    SharpenEffectParams { amount: Fraction }                     # 默认 1/2
    ChromaKeyEffectParams {                                      # FXK-UC-004
        key_red, key_green, key_blue: Fraction   # 背景键色，默认 (0, 1, 0)
        similarity: Fraction                     # 默认 2/5
        feather: Fraction                        # 默认 1/10
    }
    EffectMask {
        shape: rectangle | ellipse                    # closed token
        center_x, center_y: Fraction                  # 默认 1/2
        width, height: Fraction                       # 默认 1/2
        feather: Fraction                             # 默认 0
        invert: bool                                  # 默认 false
    }

- **单位与坐标**：crop inset 是 source display rectangle（Core display transform 之后、Clip Transform 之前）的归一化比例；blur radius 是 source display 像素；sharpen amount 无量纲；mask 的 center/size 归一化到 source display rectangle，feather 是 mask 半尺寸的比例（0 = 硬边）。所有值均为精确 Fraction；窗口 zoom、DPI、overlay 像素和 canvas 位置都不进入单位。
- **范围**：crop 各 side 在 [0,1]，且 left+right < 1、top+bottom < 1（必须保留可见区域）；blur radius 在 [0,200]；sharpen amount 在 [0,1]；chroma key 的 `key_red`/`key_green`/`key_blue`/`similarity`/`feather` 均在 [0,1]；mask center 在 [0,1]、width/height 在 (0,1]、feather 在 [0,1]。范围常量由 Core 拥有。
- **身份**：每条 entry 的 id 是唯一持久身份；同一 Clip 内不得重复，也不得与 Clip/Element id 冲突。重排只改变 tuple 顺序，identity 不变；mask 的身份由所属 entry identity 唯一确定，没有独立 id。
- **存在规则**：含视频 Element 的 Clip 可以持有任意条 entry（可为空）；无视频 Element 的 Clip 必须为空。`mask` 只能由 blur/sharpen 持有（crop 与 chroma_key 带 mask 是结构化拒绝）；blur/sharpen 至多一个。
- **默认值与中性**：Add 使用上面的默认参数。blur radius 0、sharpen amount 0、crop 全 0 是中性参数；中性 stack 不改变既有画面。Reset 恢复本 kind 的默认值；Reset Blur/Sharpen 明确保留完整 mask（identity/类型/参数）。
- **处理顺序**：tuple index 0 先执行，其后依次；顺序变化必须改变物理像素结果。固定阶段为 effect stack → Clip Transform → Opacity/blend compositing（§6.4）。
- **算法 pin（物理语义由共享 compositor 拥有）**：crop 将区域外像素 alpha 置 0 且不改变几何；blur 是 premultiplied RGBA 的可分整数 box filter，radius 为显示像素并四舍五入；sharpen 是固定 3x3 unsharp mask，amount 为强度；chroma key 用归一化 RGB 欧氏距离 `d = sqrt(Σ(c−k)² / 3)`（键色 `k` 与像素 `c` 都在归一化 [0,1] 域）计算键 alpha：`d ≤ similarity` 时 alpha=0，`similarity+distance ≤ similarity+feather` 区间内线性升到 1，`feather = 0` 时是阶跃；得到的键 alpha **乘以**该像素已有 alpha，因此先前 crop/前一条 key 的透明不会被复活；RGB 保持原值（后续阶段仍看到被键出的源色）。mask 以归一化覆盖率把“该 effect 的结果”与“该 effect 之前的层状态”混合（矩形用 max 归一距离，椭圆用欧氏距离，feather 从 1 线性降到 0，invert 取反）。全部用确定性整数/浮点运算，最后一次 8-bit 舍入仍由 §6.5 统一完成。
- **disable / bypass / reset / delete 区分**：disable 是持久 enabled=false，保留参数、mask、identity 与顺序并进入 history/dirty；bypass 是 **session-only** 选中 entry 的 Preview 比较状态，不进入 Project/history/dirty/Export；Reset Effect 只重置该 entry 参数并保留 mask；Reset Mask 只恢复 mask 参数并保留 mask 类型/identity 和 effect；Delete Mask 只移除 mask；Delete Effect 在同一事务删除 entry 及其 mask，Undo 完整恢复两者。
- **结构编辑传播**：move/slip 原值随 Clip 保留；trim/ripple/roll 的 head 原点变化按内容重基 active_range；split 两侧都复制 stack（含 mask），但**右侧使用新的 entry identity**；copy/duplicate 把整条 stack（顺序、enabled、参数、mask）与全部 Clip-local keyframe 复制到新 Clip，效果 entry 与 keyframe 均使用独立 identity 且 local time 不重定基；overwrite residue / detach 中含视频的结果复制 stack（新 Clip 使用新 identity），无视频结果为空；placement/insert/overwrite/append/compiler 新 Clip 默认为空 stack；Delete Clip 随 Clip 删除并由 Undo 恢复。
- **非法值**：Core 构造/codec 在任何 mutation 前结构化拒绝，reason token 为 invalid_clip_effect / invalid_clip_effect_mask；不静默钳制、不猜 kind、不降级 mask。

### 3.7 Clip-local keyframe 动画

只有 **Transform.position**、**Transform.scale**、**Transform.rotation** 与 **Clip Opacity** 四个参数可动画（`FXK-REQ-073`）；crop/blur/sharpen/mask/blend mode/enable-disable/Color/文本/枚举/资源均无入口（`FXK-REQ-074`）。动画声明是 `ClipCompositing` 的可选 `animation` 字段，**不**是第二份 Transform/Opacity：

    ClipCompositing.animation: ClipAnimation | None
    ClipAnimation { position, scale, rotation, opacity: ParameterTrack | None }
    ParameterTrack { parameter: closed token, keyframes: non-empty sorted tuple }
    Keyframe {
        id: EntityId                        # 稳定身份
        time: Time                          # Clip container start 起算的精确 local 时间
        value: PositionValue | Fraction     # position 双分量；其余标量
        interpolation: hold|linear|ease_in|ease_out|ease_in_out
    }

- **局部时间原点**：`time` 是 Clip container start 起算的精确 `Time`，可为负（保留的隐藏点）；新点必须位于当前可见节目帧内并对齐 Sequence edit frame（由 app 约束、`validate_clip_media_bindings` 以 edit rate 校验）。同一 Clip、同一参数、同一 local 时间最多一个点（`FXK-REQ-075`–`FXK-REQ-077`）。
- **静态值与动画共存**：静态字段仍是 fallback。添加第一个点记录当前静态值，因此画面不跳变（`FXK-REQ-078`）；删除最后一个点把该点值写入静态字段（`FXK-REQ-092`）。无动画参数保持既有静态行为。
- **无 auto-key**：在无点的位置修改已动画参数不得静默创建点；Inspector/构图框必须明确 Add Keyframe 或定位已有点（`FXK-REQ-089`）。
- **固定插值公式**（精确有理数，单语义 owner 在 `movix.core._animation`）：设 `x in [0,1]` 为区段归一化时间，
  `HOLD -> 0`；`LINEAR -> x`；`EASE_IN -> 1-(1-x)^2`（接近下一点减速）；`EASE_OUT -> x^2`（离开当前点加速）；`EASE_IN_OUT -> 3x^2-2x^3`。Ease In 与 Ease Out 不互换；未知 token 拒绝，不 fallback（`FXK-REQ-081`–`FXK-REQ-088`）。
- **区段归属与端点**：interpolation 属于当前点到下一点的区段；首点之前保持首值，末点之后保持末值；末点 interpolation 不制造额外动画（`FXK-REQ-086`）。
- **复合值逐分量**：position 的 `x`/`y` 用同一 progress 逐分量插值；rotation 直接在存储的 `[0, 360)` 值上线性插值，**不做**最短路径/跨角度归一化。
- **求值唯一 owner**：`ClipCompositing.evaluate_transform(local_time)` / `evaluate_opacity(local_time)` 是唯一纯求值入口；Program instant 与 range、Preview、Export、Inspector 必须全部调用它，不各自近似。
- **split 逐帧等价**：split/residue 把两侧的全部点保留并按新起点重定基（必要时产生负 local time），因此对 Hold/Linear/Ease In/Ease Out/Ease In Out 的所有内部区段，左右两侧每个节目帧结果与 split 前完全一致；左右 keyframe 使用独立 identity（`FXK-REQ-108`–`FXK-REQ-111`）。
- **trim**：缩短不重写仍可见点的值/时间/interpolation，也不永久删除范围外点；合法延长后以原 identity/值/interpolation 重新可见（`FXK-REQ-105`–`FXK-REQ-107`）。move/slip 保持 Clip-local 时间。
- **编辑事务**：`AddClipKeyframeEdit`、`UpdateClipKeyframeEdit`、`MoveClipKeyframeEdit`、`SetClipKeyframeInterpolationEdit`、`RemoveClipKeyframeEdit`、`ResetClipCompositingEdit` 各形成一个统一 history 事务；no-op 不制造 entry/dirty；locked/stale/非法值零副作用。drag 只更新草稿，release 才提交一次。
- **Reset 范围**：Reset Transform 重置 position/scale/rotation 并只删这三者动画；Reset Clip Opacity 只重置 opacity 并删其动画；单参数 reset 同理（`FXK-REQ-043`）。
- **编码**：`animation` 是 v0.9 `compositing` 的可选 additive closed mapping（见 [Project JSON v0.9](PROJECT_JSON_V0_9.md)）；不含动画的既有 v0.9 文档仍读为无动画。
- **当前缺口**：本批完整闭环（Core 值/求值、v0.9 codec、editing 事务、app command/Router、Program per-frame segment 与 capability、真实 Export backend 逐帧像素、Preview native 逐帧像素、Inspector 控件、Timeline 参数 lane、中英文 i18n 与语义 Driver）已接线并有聚焦测试。正式物理 Windows GUI/DPI/声音/严格 present 仍 `DEFERRED`；自定义 blend、自由形状 mask、mask 动画、节点式合成与 curve editor 仍不在范围。

### 3.7.1 参数旁关键帧入口（2026-10-27 交付）

`_KeyframeDot` 是 3.7 动画状态的**第二种视图**，不是第二份 owner：它只消费 `build_clip_keyframe_projection_for_clip` 产出的同一个 `ClipKeyframeProjection`（与 Inspector 关键帧面板、Timeline 参数 lane 相同来源），并只发出既有 keyframe intent。

| 状态 | 呈现与可操作性 | 一次激活 | 历史 |
| --- | --- | --- | --- |
| 参数未动画 | 空心，提示"添加第一个关键帧" | `AddClipKeyframe`（值为该参数当前求值结果） | 一次事务 |
| 已动画、当前帧无点 | 半实心，提示"可在此帧添加" | 同上（显式添加，仍不是 auto-key） | 一次事务 |
| 当前帧有点 | 实心 | `RemoveClipKeyframe`（删除该点） | 一次事务 |
| 不可编辑（无视频片段、多选、锁轨） | 禁用 | 不发命令 | 无 |

- 位置（position）是**一个**animatable parameter，因此 X/Y 共用同一个入口；scale/rotation/opacity 各自一个。
- 右键菜单提供 Previous/Next（presentation-only seek，沿用既有导航）与 Reset animation…（沿用既有确认对话框）。
- 修改数值仍不创建关键帧；已动画参数在无点处改值继续按 3.7 拒绝并给出原因。

### 3.7.2 单对象画布六向对齐（2026-10-27 交付）

六个对齐动作（left / center-horizontal / right / top / center-vertical / bottom）**不新增构图算法**：它们直接调用 `movix.ui._compositing_editor` 中与构图框共享的同一条前向映射，并只改动 `ClipTransform.position`。

- **对齐依据**：对象可见边界 = `source display extent`（含 `VideoDisplayTransform` 的镜像/旋转换轴与源像素宽高比）× `ClipTransform.scale`、按 `rotation` 旋转、加 `position` 后，与在该 **当前 Clip-local 时间生效**的 Crop entry 的归一化窗口求交，再取轴对齐外接框；画布边界来自 `ProgramCanvas` 的 display extent（`width_pixels × pixel_aspect_ratio`、`height_pixels`）。几何只订阅既有 owner，**不建立第二套生效规则**：
  - Crop 是否参与由 Core `ClipEffect.active_at(local_time)` 单独决定——它已包含持久 `enabled` 与该 entry 的 Clip-local `active_range` 半开区间 `[start, end)`；因此区间之前、区间结束帧（半开端口点）以及被持久禁用的 entry 都不参与求交。
  - 该 `local_time` 是 Inspector 关键帧投影已经为同一 Clip 求出的 Clip-local 时间，对齐不另算一遍时间。
  - 未生效的 stack entry 只影响本帧几何，**不**从效果编辑面板中移除或改写；monitor-only bypass 不改变对齐几何，Blur/Sharpen/Mask 不改变可见矩形。
- **精确性与幂等**：偏移按共享显示几何计算后转成精确 `Fraction`（`limit_denominator(1e6)`），候选 Transform 不变即不提交，因此已对齐的对象不产生历史。
- **越界拒绝**：候选 `position_x`/`position_y` 在构造 `ClipTransform` **之前**按 Core 同一个 `CLIP_TRANSFORM_POSITION_LIMIT` 校验；越界返回结构化原因 `clip_alignment_position_out_of_range` 并向用户显示准确说明，既不抛异常也不静默钳制，Project/history/dirty/revision 保持不变。完全不可见时返回 `clip_alignment_not_visible`。
- **已动画参数**：对齐复用 `SetClipTransform` 的显式 keyframe 政策——当前帧有点则更新该点，已动画但无点则拒绝且不自动建点。
- **对象范围**：仅当恰好一个视频片段被选中且其 compositing projection 有效时可用；多选、无选择、无可见区域一律不可用或明确拒绝，不伪造成功。
- **范围外**：多对象分布/等距、碰撞后自动换轨不在本批；画布边缘吸附与辅助线已由 §3.7.4 单独交付，不改变本节六向对齐的语义。

### 3.7.3 入场/出场动画预设（2026-10-27 交付）

预设**展开为 3.7 的持久关键帧**，不新增平行动画执行模型、自定义贝塞尔或自动关键帧政策。owner 分工：`movix.app.clip_animation_presets` 决定"哪个参数、哪些精确 Clip-local 时间与值"，`movix.editing.AddClipKeyframesEdit` 把整批点作为**一个**事务提交（任一时刻被占用或 identity 重复则整组拒绝）。

| 预设 | 参数 | 关键帧（Clip-local） |
| --- | --- | --- |
| Fade in | opacity | `0 -> 0`，`d -> 当前静态不透明度` |
| Fade out | opacity | `D-d -> 当前静态不透明度`，`D -> 0` |
| Slide in | position | `0 -> 当前静态位置 − 画布 display 宽度`，`d -> 当前静态位置` |
| Slide out | position | `D-d -> 当前静态位置`，`D -> 当前静态位置 + 画布 display 宽度` |
| Zoom in | scale | `0 -> 当前静态 scale × 1/2`（钳制到 Core 下限），`d -> 当前静态 scale` |
| Zoom out | scale | `D-d -> 当前静态 scale`，`D -> 目标 scale` |

- `D` 是 Clip 时长，`d` 是用户选择的**整数个 Sequence 帧**；两者的差必须落在帧网格内，`d > D` 整组拒绝（不静默钳制）。
- 目标参数的动画轨迹**必须为空**才允许应用：既有关键帧一律拒绝并给出原因，用户需先执行既有 Reset animation 再重新应用。因此"替换"与"调整时长"都以 Reset + Apply 表达，不存在静默覆盖未知点。
- 一次应用一个事务、一次 Undo 恢复应用前状态；生成的点是普通关键帧，可继续用既有面板/lane/入口编辑（包括删除最后一个点、锁轨与 stale 规则）。
- 入口只在一个视频片段拥有 compositing 且轨道未锁定时出现；无选择、多选、纯音频片段或锁轨一律隐藏/禁用，不显示无法生效的按钮。
- 范围外：自定义曲线、强调/循环动画、自动关键帧。


### 3.7.4 画布边缘吸附与辅助线（2026-11-03 交付）

单个被选中的 Video Clip 在 Program Monitor 内**平移**或**拖动控制点等比缩放**时，接近输出画布四条边会自动精确对齐并显示对应辅助线。它不是新的构图算法，也不建立第二套 Transform 或第二套合成：候选复用 `movix.ui._compositing_editor` 的同一条前向映射与 `visible_bounds_display`（§3.7.2 的对齐口径），草稿仍是当前手势的 session-only 值，提交仍走既有 `SetClipTransform` 命令。

**几何口径**

- 吸附目标只有 `ProgramCanvas` 的四条边界（`0`、canvas display 宽/高，即 `width_pixels × pixel_aspect_ratio` 与 `height_pixels`）。不含画布中心线、其他 Clip 边界、网格、旋转角或轨道边界。
- 被测边界 = `visible_bounds_display`：`source display extent`（含 `VideoDisplayTransform` 换轴与源 PAR）× `ClipTransform.scale`、按 `rotation` 旋转、按 `mirror_horizontal` 镜像后，与当前 Clip-local 时刻生效的 Crop 窗口求交，再取**轴对齐外接框**。因此旋转画面的斜边不会被说成与画布边平行，只对齐其外接框；Crop、PAR、镜像与旋转全部沿用同一份 owner 数据，不逐帧扫描不透明像素，也不用原始媒体尺寸。
- 该 Clip-local 时刻由 app 投影随 `ClipCompositingEditorProjection.local_time` 发布（与关键帧 Inspector、§3.7.2 对齐同一 `program_time - clip_range.start` 约定，规则 owner 为 `movix.app.clip_compositing.clip_local_time`）；overlay 不自行推算时间。
- **时刻随已接受 Program 位置同步**：单选构图投影由选择/revision 绑定，时刻则来自唯一已接受交互位置；`_route_preview_playhead` 接受一次 Program 位置并发布渲染 envelope 时，同一路径只推进该投影的 Clip-local 时刻（`set_clip_compositing_local_time`），不重新绑定投影、不重算数值/效果/关键帧 Inspector、也不引入 timer 或第二时间 owner。因此选中 Clip 后 seek 跨过 Crop 的 `active_range` 无需重新选择或重开 Inspector，吸附即按当前可见边界计算。失败、阻塞或过期的 seek 不产生已接受位置，因而绝不发布新的有效时刻。

**平移**

- 横、纵两轴各自独立求解候选（左/右、上/下），同一拖动可同时吸附两轴。
- 每个候选的修正量是可见外接框到该画布边的有符号 display 距离，按 §3.7.2 的 `limit_denominator(1e6)` 转成精确 `Fraction` 加到 `position`；`scale`/`rotation`/`mirror_horizontal` 原样保留。
- 只改 `position`，不做自动翻译以外的动作（不改 scale、不旋转、不重排层序）。

**等比缩放**

- 沿用既有控制点约束：锚点仍是 source display 中心，只有 `scale` 一个自由度，`position` 不动。因此**至多吸附一条边**；不为同时贴合多条边而拉伸或额外平移。其余三条边按同一比例绕中心随之移动，不是保持不动。
- 在纯等比缩放中每条可见边界都按比例绕中心移动，故每条边都有闭式解；候选 `scale` 先按 Core `CLIP_TRANSFORM_SCALE_MIN/MAX` 校验，再构造 `ClipTransform`，越界候选直接不参与而非钳制。
- 多个候选并存时取修正距离最小者；修正距离统一取"被对齐的那条可见边界移动的 display 距离"，与平移同一种量纲。最终只报告并绘制真正采用的那一条边；即使某次等比缩放恰好让第二条边也落在画布边上，也不冒充第二个候选。

**阈值与滞回**

- 进入 8、退出 12 个 **Qt 逻辑像素**，owner 为 `movix.ui._compositing_editor` 的 `CANVAS_SNAP_ENTER_PIXELS` / `CANVAS_SNAP_EXIT_PIXELS`。overlay 用自身显示映射（widget 逻辑像素 / canvas display 像素，已含 monitor zoom）换算后再调用几何，因此同一手感在任意 zoom 与 DPI 下成立，工程画布像素从不作为固定阈值。
- 已吸附的边在退出距离内保持吸附，其他边须从进入距离进入。最长修正量为退出距离，不会出现远距离"吸走"。
- 有效候选按修正距离取最小；距离相等时按固定顺序（左先于右、上先于下）决定，绝不依赖滞回状态、指针路径或浮点噪声。
- 候选每帧都由**手势原点 + 完整指针位移**（缩放为指针绝对距离）重新计算，不以上一帧已吸附结果累加，因此连续往返不会粘滞或累积漂移；对已吸附候选再做一次吸附结果不变（幂等）。
- 无有效候选时保持原始指针候选，不引入 fallback 或静默修正。

**辅助线与生命周期**

- 辅助线沿被吸附的画布边绘制，向画布外延伸 12 逻辑像素（钳制在 Preview 控件内），使用既有 overlay 绘制层：深色描边 + 亮色核心，保证亮/暗画面上都可辨认。
- 辅助线只在当前有效吸附期间存在，绘制在构图框与控制点**之下**，不参与命中测试，不遮挡控制点，不写入 `_current_pixmap`，也不进入 Program 像素或 Export 结果。
- 松手、Escape/取消、切换选择、关闭/切换工程、投影重绑（revision/身份/几何变化）、控件隐藏或提交被拒绝后立即清除。
- **时刻变化与活动手势**：seek 推进 `local_time` 时，若新时刻解析出的可见窗口（参与 Crop 的交集）与手势计算时不同，该手势的候选与辅助线已不属于当前画面，按既有 stale 规则立即丢弃草稿、清除辅助线且不提交零 mutation；若窗口不变（无 Crop、区间内推进或播放推进），手势与草稿保持不变，避免播放中或无关时刻变化造成的抖动。
- 吸附与辅助线不写入 Project/history/revision/dirty，不新增持久字段、设置或 translator；一次有效手势仍只产生一次提交与一次 Undo。
- 锁轨、stale、动画参数准入与越界候选沿用既有规则：吸附只改写草稿候选，不提供绕过命令边界的路径，被拒绝时零 mutation。

**范围外**

- 只覆盖单选 Video Clip 的平移与既有控制点等比缩放。多选批量变换（§9.5）、旋转手柄、中心线/其他对象/网格吸附、碰撞自动换轨与吸附灵敏度设置不在本批。

## 4. Project JSON 编码边界

- compositing 编码引入于 [Project JSON v0.6](../formats/PROJECT_JSON_V0_6.md)，转场字段引入于 [Project JSON v0.8](../formats/PROJECT_JSON_V0_8.md)，Clip-owned effects 引入于 [Project JSON v0.9](../formats/PROJECT_JSON_V0_9.md)；完整顶层、Track/Element、timeline transitions 与音频字段由该格式 owner 拥有。
- 当前唯一 schema 为 `movix.project.v0.10`（见 [Project JSON v0.10](../formats/PROJECT_JSON_V0_10.md)）。按 [ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)：
  - 唯一 reader/writer；v0.9 与更早 `.movix` 结构化拒绝（`project_format_unsupported_schema`）。
  - **不提供**兼容 reader、migration、fallback、双 writer 或旧 schema 并存字段。
  - fixture、example、smoke 输入使用当前格式；**不得覆盖或迁移用户工程** `test/测试用/test02.movix`。
- `items[]` 的 Clip closed 字段集合为 `{type, id, name, primary_element_id, timeline_range, compositing, elements, metadata}`。
  - 含视频 Element 的 Clip 必填 `compositing`；无视频 Element 的 Clip 出现 `compositing` 即拒绝。
- `compositing` 是 closed mapping：

```json
{
  "transform": {
    "position_x": {"numerator": 0, "denominator": 1},
    "position_y": {"numerator": 0, "denominator": 1},
    "scale": {"numerator": 1, "denominator": 1},
    "rotation_degrees_cw": {"numerator": 0, "denominator": 1},
    "mirror_horizontal": false
  },
  "opacity": {"numerator": 1, "denominator": 1},
  "blend_mode": "normal"
}
```

- `effects` 与 `compositing` 一样只出现在含视频 Element 的 Clip 上；无视频 Clip 出现该字段即拒绝。字段是 closed array，元素为 closed mapping `{id, kind, params, enabled, mask?}`，`params` 按 kind 使用 closed 字段集（crop: left/top/right/bottom；blur: radius；sharpen: amount），`mask` 仅在 blur/sharpen 上出现且为 closed mapping `{shape, center_x, center_y, width, height, feather, invert}`。
- 编码规则：id 是非空字符串且同一 Clip 内唯一；kind/shape 是 closed token；所有数值沿用 §4 的 canonical 有理数编码（最简分式、分母 > 0）；reader 对未知 kind/shape、缺失/多余字段、越界、非最简分式、crop 带 mask、无视频 Clip 带 effects 一律以 `ProjectFormatError`（INVALID_FIELD/MISSING_FIELD/UNKNOWN_FIELD/MODEL_INVALID）拒绝整个 document；不猜、不降级、不隐式默认、不迁移旧 schema。
- 写入端对每个含视频 Element 的 Clip 固定输出一份 `effects`（无 entry 时为空 array）；reader 接受缺失 `effects` 为“空 stack”，使不携带效果的既有当前格式 fixture 仍可读取；这是 canonical 空集合语义，不是兼容 reader 或第二 writer。

- 编码规则：
  - 每条有理数以 `{"numerator": <int>, "denominator": <positive int>}` 编码；`position`/`rotation` 的 numerator 可为负，`scale`/`opacity` 的 numerator 非负；`denominator > 0`；`gcd(|numerator|, denominator) == 1`（规范最简分式，沿用 v0.5 PAR 的 canonical 规则）。
  - `rotation_degrees_cw` 的 numerator 必须满足 `0 <= numerator < 360 * denominator`（规范区间 `[0, 360)`）。
  - `opacity` 满足 `0 <= numerator <= denominator`。
  - `scale` 满足 `CLIP_TRANSFORM_SCALE_MIN <= n/d <= CLIP_TRANSFORM_SCALE_MAX`；`position` 满足 `|n/d| <= CLIP_TRANSFORM_POSITION_LIMIT`。
  - `blend_mode` 是 closed token，只接受 `normal`/`multiply`/`screen`/`overlay`；缺失、重复、非字符串或未知 token 拒绝。
  - `mirror_horizontal` 是 `transform` 闭合 mapping 内的布尔字段：writer 始终输出，reader 接受省略并读为 `false`（canonical 省略默认值，见 [Project JSON v0.12 §5.3](../formats/PROJECT_JSON_V0_12.md)（v0.13 只增量 `time_map`，字段形状不变））；出现时必须是 boolean，非布尔值以 `INVALID_FIELD` 拒绝，不做 truthiness 转换。
  - reader 对缺失、多余、类型不符、非最简分式、越界、未知 `blend_mode`、compositing 与视频 Element 不匹配一律以 `ProjectFormatError`（`INVALID_FIELD`/`MISSING_FIELD`/`UNKNOWN_FIELD`）拒绝整个 document；不猜、不降级、不 fallback、不隐式默认。
- 反向：writer 只输出一份 compositing；不得输出归一化前的重复字段或 UI/session 派生值（如 monitor zoom、编辑框像素坐标）。
- 语义快照（revision/freshness 比较用）必须包含每个视频 Clip 的 compositing 全部字段，否则“仅改 Transform/Opacity”不被识别为 Project 内容变化。
- 实现复用现有 `_project_document_fields` 的有理数 canonical 校验模式，新增 signed rational helper，不建第二套数值编码。

## 5. Editing、history、dirty 与 revision

- effect stack 与 mask 使用同一 history family 的独立 operation：`AddClipEffectEdit`、`SetClipEffectParamsEdit`, `SetClipEffectRangeEdit`、`SetClipEffectEnabledEdit`、`MoveClipEffectEdit`、`SetClipEffectMaskEdit`、`RemoveClipEffectMaskEdit`、`RemoveClipEffectEdit`。每条 entry 以稳定 `effect_id` 定位，不以 list index 代替；非法 kind/参数/mask/未知 effect/无视频 Clip/锁定 Track 在 candidate 构建前结构化拒绝且零副作用。
- Reset Effect / Reset Mask 由 app 提交“对应默认值”的同一参数/  mask operation；no-op（值已等于默认）返回 unchanged，不产生 entry、不推进 revision、不改变 dirty。Remove Mask 在没有 mask 时也是 no-op；Delete Effect 删除 entry 与嵌入 mask 是一个 atom operation，Undo/Redo 逐值恢复 identity、顺序、参数、enabled 与 mask。
- active monitor bypass 不是 Project mutation：它不经过 command/history，不改变 Project、revision、dirty、selection 或 Export；切换 Clip、切标签、删除目标 effect 后必须清理失效 bypass。

- `movix.editing` 提供四个 Clip mutation：`SetClipTransformEdit`（整组 position/scale/rotation，或按用户提交的完整 `ClipTransform`）、`SetClipMirrorEdit`（只写 `ClipTransform.mirror_horizontal`）、`SetClipOpacityEdit`（只写 Clip Opacity）与 `SetClipBlendModeEdit`（只写 closed blend token），复用**同一** history engine 与 `ProjectChangeSet` 家族；不新建第二 history owner（[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)）。不提供会顺带重置 blend mode 或镜像的 opacity/transform 写入路径：镜像有独立 operation，一次切换恰好一个事务；`SetClipTransformEdit` 携带完整值，因此调用方必须显式包含当前镜像。
- Monitor 拖框与设置面板修改同一 Clip 的同一持久 Transform；成功提交只产生一个 entry；拖动预演与取消不写 Project；stale 拒绝无副作用。
- Transform 命令字段使用 Core 的 `ClipTransform` 单位（正方形显示像素 / 等比 / 顺时针角度），**不得**从视图像素、窗口 zoom、DPI 或编辑框坐标推断 Project 单位。
- 当前仅含视频 Element 的 Clip 可作为目标；target 必须显式 `(tab, sequence, clip_id)`，不能以“当前 selection”代替。目标 Track `locked` 或 `sync_locked` 适用既有锁定政策，拒绝时零副作用。
- 一次明确的有效提交 = 一个可理解、可定位的 history entry + 恰好一次 revision 推进。
- **no-op**（提交值与当前值逐值相同）：不产生 history entry、不推进 revision、不改变 dirty；命令结果必须表达为 **unchanged**，不得报告为“成功修改 Project 的事务”。
- 失败、取消、非法值、stale、locked/非法目标：Project、history cursor/branch、dirty、revision、selection、playhead 逐值不变（`FXK-REQ-122`、`FXK-REQ-137`）。
- Undo/Redo 精确恢复两类参数及 revision/dirty；Undo 回保存内容时 clean，离开时 dirty（`FXK-REQ-119`）。
- Save 不截断 history；Save/Reopen 完整恢复参数，不恢复 selection/bypass/frame/cache（`FXK-REQ-120`）。
- 多标签：每标签独立 Project、history、dirty、selection 与 compositing；切标签不改旧标签内容，迟到结果按 generation/correlation 丢弃（`FXK-REQ-123`–`FXK-REQ-125`）。

## 6. Program 语义

### 6.1 有序视频层

`movix.program` 是层序、参数含义与固定处理顺序的唯一解释者；静态 Transform 随同一 Program 贡献交给两端执行器。每个 Program 时刻产生**有序视频层集合**（bottom-to-top）：

```text
ProgramVideoLayer {
    track_id, clip_id, element_id
    source: ProgramSourceKey
    timeline_range, source_range
    conform
    transform: ClipTransform          # 含 mirror_horizontal
    opacity:   Fraction
    blend_mode: normal | multiply | screen | overlay
    effects:   tuple[ClipEffect, ...]  # enabled entries, stack order
    transition_id: EntityId | None   # this layer's group, if any
    mix_weight:    Fraction          # exact weight in its group, default 1
    fade_color:    RgbColor | None   # one-sided Fade solid color
}
```

- 顺序为 `(timeline.tracks 索引升序, elements 索引升序)`；最后一项是顶层。相同 Track 重叠被 Core 拒绝。
- `ProgramSegment.video_layers: tuple[ProgramVideoLayer, ...]`；`ProgramContentKind` 的“有视频”判据改为“层集合非空”。
- segment 边界是 query 边界与所有层起止/层序变化的有序并集；相邻 segment 只在全部层的 identity、affine source mapping 连续且 `transform`/`opacity`/`blend_mode` 逐值相同时合并。
- 执行窗口 `ProgramExecutionWindow` 携带有序层集合，并提供“某 Program 时刻的有序层样本 tuple”（每项含 `program_time`/`source_time`/`sample_time`/`source_frame` 与其层参数）。窗口不再只返回单个 top-visible。
- **转场由 Program 唯一解释**：Cross Dissolve 在精确 transition range 内按帧产生两个层，二者共享 `transition_id`，权重分别为 `1 - k/N` 与 `k/N`；出点层 source mapping 继续越过其可见出点，入点层在入点之前开始，二者只使用已 admission 的 handles。单侧 Fade 只产生目标 Clip 的一个层，`mix_weight` 为该帧目标层权重，`fade_color` 为持久纯色；`fade_from_color` 从 `k=0` 的 0 到 `(N-1)/N`，`fade_to_color` 从 `1` 到 `1/N`。过渡区间按每个 Sequence edit frame 分段，权重是精确有理数，不把进度留给 Preview/Export 各自重算。
- 固定处理顺序为 **effect stack → Clip Transform → Opacity/blend**；首批 stack 缺席为恒等。

### 6.2 capability requirement

在既有 closed 词汇上新增/替换：

| kind | 参数 | 触发谓词 |
| --- | --- | --- |
| `VIDEO_CLIP_TRANSFORM`（新增，替换 `VIDEO_CANVAS_FIT`） | `source` + 逐值 `ClipTransform`（含 `mirror_horizontal`） | 每个实际选择的 unique exact Video source（**含默认 identity**），因为默认原尺寸/居中/裁切与旧自动 fit 是不同语义；同一 source 的两个 Clip 只在镜像上不同也必须是两个 requirement（Program canonical key 含该标志），不得被去重成一条 |
| `VIDEO_LAYER_COMPOSITE`（新增） | 无 | 任一求值 instant 存在 ≥2 个重叠视频层，或任一视频层 `opacity < 1`，或任一视频层 `blend_mode != normal` |
| `VIDEO_TRANSITION`（新增） | 无 | 任一 Program 区间包含 Cross Dissolve 或单侧 Fade 层；consumer 证明支持加权组与纯色 Fade |
| `VIDEO_EFFECT_STACK`（新增） | 无 | 任一实际视频层的 enabled effect stack 非空（含 crop/blur/sharpen 与静态 mask）；consumer 证明该层已按 stack 顺序执行 effect 与 mask |

- 单层、idempotent Transform 仍需 `VIDEO_CLIP_TRANSFORM`；单层移动/缩放/旋转不触发 `VIDEO_LAYER_COMPOSITE`。多层或半透明一定触发。
- 既有 `VIDEO_DECODE_EXACT_STREAM`、`VIDEO_SAMPLE_CONFORM`、`VIDEO_DISPLAY_TRANSFORM`、`BLACK_CANVAS_BACKGROUND`、`VIDEO_HARD_CUT` 保留。
- consumer 缺 `VIDEO_CLIP_TRANSFORM`/`VIDEO_LAYER_COMPOSITE`/`VIDEO_TRANSITION` evidence 时以 `CAPABILITY_UNSUPPORTED`/`CAPABILITY_UNKNOWN` 进入 `BLOCKED`；不得静默退回旧 fit、丢层、丢转场或只显示下层。
- consumer evidence **不声明固定层数上限**；它声明共享 compositor 的确定性执行资源预算（工作字节上限）。preflight 按冻结窗口的 canvas 显示光栅、每层源栅格尺寸与 PAR 计算具体 instant 的执行工作集，超过声明预算时以 typed 资源失败 `BLOCKED`，不得静默丢层或降级。Program 语义与层集合不因单端预算改变。
- 本契约与 Program Contract §11/§15/§28 由 Program owner 在同批原子替换；`ProgramCapabilityRequirement` 需要一个 `transform: ClipTransform | None` 字段（仅 `VIDEO_CLIP_TRANSFORM` 填充）。

### 6.3 Program Owner 交接（实现批必须执行）

[Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 已声明 opacity/blend 必须在同一 program owner 内扩展；[Program §11](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 的 `ProgramCanvasIntent` fit 语义与 [Program §28.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 的“窗口视频互不重叠”必须由 Program Contract owner 在原 section 内原子替换为“区间内有序层栈 + Clip Transform”，并同批替换 DTO、语言向量与全部 consumer，删除 `VIDEO_CANVAS_FIT` 与 top-visible-only 选择路径。不得并存两套节目语义、兼容字段或 fallback。

### 6.4 唯一像素阶段顺序

对每个视频层 `i`（bottom-to-top），严格按以下顺序：

```text
1. decode              在解析后的 source sample time 解码源帧（conform 见 Program §28.3）
2. source color        按既有 Color/Export 政策解释源颜色（BT.709 limited 假设/校验）
3. display transform   Core VideoDisplayTransform：先水平镜像，再顺时针旋转
4. source display extent  按 source pixel aspect 计算源显示矩形 (Dw, Dh)（见下）
4b. effect stack       在 display-oriented 源栅格 (W' x H') 上按 tuple 顺序执行 enabled crop/blur/sharpen/chroma_key；每步可用静态 mask 与 pre-step 状态混合（mask 仅 blur/sharpen）；crop 与 chroma_key 只改 alpha，blur/sharpen 只改 RGB/alpha，几何 extent 不变
5. Clip Transform      以源显示矩形中心为锚点：Clip 水平镜像（若开启）-> 等比 scale -> 顺时针 rotation -> 平移 position
6. canvas sampling     在画布显示坐标按逆变换取样，得到该像素颜色与覆盖分类
7. coverage/opacity    按该层 blend mode（normal/multiply/screen/overlay）与精确opacity对下层合成；层外不参与
8. final encode        无层覆盖处为节目黑；最终一次 8-bit 舍入；Preview->RGB24/QImage；Export->BT.709 limited 编码
```

- 源显示矩形（源 PAR 只作用一次）：设 Core display transform 后的源栅格为 `W' × H'`（`VideoDisplayTransform` 先水平镜像、再顺时针旋转 0/90/180/270，`W'/H'` 已是旋转后的栅格），源 PAR 为 `P`。此处旋转量指 Core `VideoDisplayTransform.rotation_degrees_cw`（不是用户 `ClipTransform.rotation_degrees_cw`）：
  - `VideoDisplayTransform.rotation_degrees_cw in {0,180}`：`Dw = W' · P`，`Dh = H'`；显示坐标 `s=(sx,sy) ∈ [0,Dw]×[0,Dh]` 到源栅格坐标的映射为 `r = (sx / P, sy)`。
  - `VideoDisplayTransform.rotation_degrees_cw in {90,270}`：`Dw = W'`，`Dh = H' · P`；映射为 `r = (sx, sy / P)`。
  - 即源 PAR 只作用于旋转前的原始水平轴；90/270 后该轴成为显示纵轴。整个来源只在上述映射里除一次 `P`，forward 与 inverse 不得各除一次（禁止双重 PAR）。该语义与既有 `canvas_layout` 的 90/270 交换一致。用户 `ClipTransform.rotation_degrees_cw` 只在显示坐标中旋转上述已定 PAR 的源显示矩形，不再改变 PAR 轴。
- **源像素宽高比是 admission 资源事实，不是用户可编辑的 Transform/节目参数**：source PAR 由 admission 观察为物理源事实，并作为 expected media baseline 的物理 stream 签名（`ExpectedMediaBaseline` / `pixel_aspect_ratio`，见 [`_expected_media_baseline_codec.py`](../../src/movix/core/_expected_media_baseline_codec.py) 与 [Expected Media Baseline §physical streams](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)）随 Project **持久记录**。它**不是** `ClipTransform` 字段、不改变 `position` 单位、也不由用户编辑；`position`/`scale`/`rotation` 都在该 admission PAR 确立的源显示矩形之上解释。因此“source PAR 不进入 Project”只对 Transform/节目参数成立，对 expected baseline 事实不成立，两者不得混称。缺失时的取值属于 §6.6 的政策决定：既有 Export/media 政策在缺失时按 square（`1/1`）归一化并不得在其他地方另猜比例；已声明但超出受支持 bounded anamorphic 范围时结构化拒绝。
- **画布坐标、显示网格与输出光栅**：Program canvas 持久光栅为 `CW × CH` 像素、pixel aspect `CP`（有理数）。几何一律在连续**画布显示坐标**中进行：显示宽高精确为 `(Wd, Hd) = (CW · CP, CH)`（正方形显示像素），画布显示中心为 `(Wd/2, Hd/2)`，层 `position` 也在此坐标表达；不得在别处再次乘除 `CP`。compositor 的整数输出光栅为 `Rw × Rh = round(CW · CP) × CH`（与既有 `canvas_layout` 的舍入一致）；`round` 只用于选定输出光栅大小，**不重定义几何**，因此当 `CW · CP` 非整数时输出右边缘 `Rw` 与几何右边缘 `Wd` 可相差至多 `1/2` 个显示像素：几何中心、层位置与源显示矩形始终按精确 `(Wd, Hd)` 计算，输出第 `u` 列/第 `j` 行只在其中心 `p = (u + 1/2, j + 1/2)` 处取样。Program 持久光栅列 `k` 的中心为 `((k + 1/2) · CP, j + 1/2)`，仅在 `CP = 1` 时与 `u = k` 的输出列中心重合；`CP != 1` 时二者是按同一连续显示坐标表达的两套网格，不得互相替换。
- **既有 native `scale_rgb24` 不是本契约的取样实现**：`native/movix_native/src/executor.rs::scale_rgb24` 当前使用 corner-align `(W-1)/(T-1)` 并把越界 tap 钳制到边缘像素，与 §6.5 的像素中心、透明边界定义不同；它只描述当前自动 fit 行为，**不得**作为新 compositor 的 oracle 或复用其采样核。共享 compositor 必须按 §6.5 重新实现并替换该采样。
- **参考取样坐标（规范化 oracle）**：画布显示坐标原点在画布显示矩形左上角。前向映射为 `p = canvas_center + position + R(θ) · (scale · M · (s - source_center))`，其中 `s` 是源显示坐标、`θ` 是 `ClipTransform.rotation_degrees_cw`、`R(θ)` 由 `sin θ`/`cos θ` 给出，`M(x, y) = (-x, y)` 当 `mirror_horizontal` 开启时否则为恒等（镜像关于源显示矩形中心，是其自身的逆）。逆映射为 `s = source_center + M · (1/scale) · R(-θ) · (p - canvas_center - position)`，再按上表除以一次 `P` 得到源栅格坐标 `r`。`sin`/`cos` 是任意有理数角的确定性浮点近似，**不是**精确有理数；`θ ∈ {0, 90, 180, 270}` 时几何才精确有理。持久参数精确、物理取样与覆盖分类由共享 compositor 的确定性数值实现承担，二者是两层，不得混称，也不得一边禁止浮点中间值一边使用任意角仿射。
- **执行范围与依赖**：取样（bilinear）、覆盖 alpha、四种 blend 合成与单次舍入由 `movix.media` 本地边界的**唯一共享 compositor** 实现；Preview 与 Export 物理路径调用同一编译实现（§6.6/§8），不保留第二 compositor。该 compositor 复用 native 现有 RGB24 缓冲/预算/取消框架，并可用 FFmpeg swscale 完成解码格式到归一化 RGB24 的颜色转换；不引入第三方图形库、不实现每像素任意精度有理数、不实现解析多边形面积算法。任意角旋转在物理取样时用确定性 IEEE-754 double 权重完成；不把它描述为“精确像素”，也不得在文档同时保留精确有理数与浮点两套合成 oracle。已评估 libavfilter `rotate`/`scale`/`overlay`：它可独立实现单端构图，但无法在两端提供同一编译的覆盖/单次舍入语义，且会重新引入被删除的 Export filtergraph compositor，故不作为共享 compositor 的物理实现。
- 非方形 Canvas PAR：Preview 支持任何正 `CP`，compositor 输出画布显示光栅 `round(CW · CP) × CH`；Export 现有 profile 在 plan 层以 `export_preset_unsupported` 拒绝 `CP != 1`，本契约不放宽该拒绝。
- **预览栅格分档只是派生执行参数（§7.5）**：Preview 可以一个精确比例 `S ∈ (0,1]` 渲染同一阶段顺序。`S` 同时作用于画布显示光栅、画布显示中心与画布像素单位的一切量、源解码栅格，以及“以源显示像素定义”的效果参数；`scale`、`rotation`、crop/mask/chroma-key 的归一化参数、opacity、blend、转场权重与层序不变，因此归一化构图与效果强度不随档位改变。`S = 1` 是 Export 与既有行为使用的规范栅格。

### 6.5 覆盖与合成（规范化定义）

在共享 compositor 的归一化 8-bit RGB24 画布显示光栅上，对每层 `i`（bottom-to-top）在每个输出像素中心 `p = (u + 1/2, j + 1/2)` 定义。

**源栅格坐标与像素中心**：源栅格连续坐标 `r` 以左上角为原点、单位 1 = 1 个源栅格像素，栅格像素 `(x, y)` 覆盖 `[x, x+1) × [y, y+1)`，其**中心**为 `r = (x + 1/2, y + 1/2)`。逆映射 `r_i(p)` 由 §6.4 的参考取样坐标给出（先 `s = source_center + M·(1/scale)·R(-θ)·(p - canvas_center - position)`，再由 `s` 按旋转轴除一次 `P` 得 `r`），得到的是连续边缘原点坐标，不是像素索引；**不得遗漏 `source_center` 或镜像 `M`**。

```text
o_i = on_i / od_i                           # 该层精确 opacity 分式，0 <= o_i <= 1
r_i = r_i(p)                                # 连续源栅格坐标（边缘原点，除一次 PAR）
q_i = r_i - (1/2, 1/2)                      # 像素中心索引坐标：像素中心落在整数点
x0 = floor(q_i.x); x1 = x0 + 1              # floor，可为负或 >= W'_i
y0 = floor(q_i.y); y1 = y0 + 1
fx = q_i.x - x0;  fy = q_i.y - y0           # 0 <= fx, fy < 1
tap_k = [(x0,y0),(x1,y0),(x0,y1),(x1,y1)]   # 固定四个栅格 tap 与固定累加顺序
w(x0,y0) = (1-fx)(1-fy);  w(x1,y0) = fx(1-fy)
w(x0,y1) = (1-fx)fy;      w(x1,y1) = fx·fy
αs_k = I(0 <= tap_k.x < W'_i and 0 <= tap_k.y < H'_i) · as_k
a_i  = Σ_k w_k · αs_k                        # 边缘 alpha 与源像素 alpha 合并
c_i  = (Σ_k w_k · αs_k · rgb_k) / a_i        # 仅存 a_i > 0；a_i = 0 时无贡献
α_i  = a_i · o_i                             # 有效 alpha
A_0 = (0, 0, 0)
A_i = A_{i-1} · (1 - α_i) + c_i · α_i        # double 累积，逐通道
out(p) = clamp(floor(A_n + 1/2), 0, 255)     # 逐通道、仅最终一次 round_half_up
```

- **转场加权组**：同一 `transition_id` 的层是连续的一组；组内先按精确 `mix_weight` 形成**预乘**组贡献，再整体对下层 source-over：

  ```text
  g_rgb   = Σ_i w_i · c_i · α_i      # α_i = a_i · opacity_i
  g_alpha = Σ_i w_i · α_i
  A_group = A_lower · (1 - g_alpha) + g_rgb
  ```

  单侧 Fade 的组只有一个 Clip 层，另以互补权重 `1 - w` 加入不透明纯色：
  `g_rgb += (1-w)·color`、`g_alpha += 1-w`。组权重之和必须为 1。这样透明/半透明边缘、双方 Clip Opacity 与下层画面都按预乘线性插值参与，**不得**用“下层先铺满、上层再按进度覆盖”或两层各自 opacity 的近似替代。普通非转场层等价于权重 1 的单层组。
- **透明边界，不钳制**：任一坐标 `< 0` 或 `>= W'_i`/`H'_i` 的越界 tap 按 alpha 0 处理并从 `a_i` 中排除（等价于其 `I_k = 0`），**不得**钳到边缘像素。这是与既有 `scale_rgb24` corner-align/边缘钳制的关键区别。
- **零权重 tap**：`fx = 0`（或 `fy = 0`）使 `x1`（或 `y1`）两个 tap 的权重为 0；权重为 0 的 tap 对 `a_i` 与 `c_i` 均无贡献，其越界与否不改变结果。`fx`/`fy` 严格在 `(0,1)` 时四个 tap 都参与。
- **单层恒等快速路径（2026-11-06）**：当某一层同时满足“display raster 尺寸等于输出画布、`P = 1`、
  `scale = 1`、`θ = 0`、无 Clip 镜像、无 effect（`rgba` 为空）、`Normal` 混合、`position` 恰好为 0”时，
  上式对每个画布像素给出 `q_i = (x, y)`、`fx = fy = 0`、`a_i = 1`、`c_i = rgb_i(x, y)`，因此实现可以直接
  按行段复制该层 display raster（`opacity ≠ 1` 时仍按同一 `out = clamp(floor(rgb·o + 1/2), 0, 255)` 公式）。
  这只是跳过逐像素浮点求值的等价实现，**不改变任何像素**；任一条件不满足（含半像素偏移、任意 scale、
  非 1 像素比、任意角度、source-metadata 与 Clip 镜像的区别）就必须走上面的规范公式，不得扩大该捷径的
  适用条件。回归：`native/movix_native/src/compositor.rs` 的 `identity_is_byte_exact`、
  `single_layer_identity_gate_rejects_every_non_identity_mapping`、`opacity_accepts_non_unit_numerators`。
- **轴对齐缩放的等价实现（2026-11-06）**：轴对齐（`sin = 0`、`cos = 1`）时上式可分离，实现按列预计算
  `(x0, fx, 1-fx)`、按行预计算 `fy`，只在 `coverage == 1.0` 时省去 `sum / coverage`（IEEE-754 中
  除以精确 1.0 是恒等），并让每一行只读取一次上下两条源行段。它使用与规范公式**完全相同**的权重表达式、
  累加顺序、`alpha = coverage · opacity` 与唯一一次 `clamp(floor(v + 1/2), 0, 255)`，因此是同一组像素的
  更快写法，不是另一种插值；`rgba`（effect）图层仍走原来的通用采样。轴对齐且**精确对半**的相位
  （`fx = fy = 0.5`，即二分下采样）另走一条等价内核：四个权重都恰为 `0.25`、每个乘积与每个中间和都是
  可精确表示的 0.25 倍数，因此整数四分之一和 `q = a00 + a01 + a10 + a11`（≤ 1020）再乘 `0.25` 与上式
  逐位相同（仍保留 `coverage = 1.0`、`alpha = opacity` 与唯一一次取整）；该内核只在 `fx`/`fy` **恰好**
  等于 `0.5` 时启用，其余相位走上面的轴对齐通用循环。回归：同文件的
  `axis_aligned_scale_matches_the_reference_sampler`（源码尺寸 1×1/3×2/4×4/5×3/7×5/8×6 × 画布
  1×1/3×2/7×5/16×9/17×11/31×17 × 缩放 1/2、1/3、2/3、3/7、1、5/4、17/13、2 × 六组亚像素位置 ×
  四组像素比 × 四组不透明度 × 镜像开关，共 1 万组以上逐字节对照，参考实现直接调用未改动的
  `sample_prepared`）、`axis_aligned_scale_matches_the_reference_with_effects`、
  `uniform_half_scale_is_the_exact_quarter_sum` 与
  `axis_aligned_opaque_loop_is_not_the_identity_copy`。
- **行段并行上限（2026-11-06）**：大画布合成的行段 worker 上限由固定 4 提高到
  `min(可用 CPU 数, 8)`（`MAX_ROW_WORKERS`）；小画布（输出 < 768 KiB 或行数 < 64）仍在调用线程串行执行，
  行段互不重叠、组内/层间顺序与每次调用前 join 的语义不变，因此不改变任何像素，只改变同一帧内的工作划分。
- **`a_i = 0`**：所有四个 tap 都越界（或权重为 0）时 `a_i = 0`，该层在该像素不贡献颜色或 alpha（`α_i = 0`），等价于层外；**不得**先用黑填充该像素再合成。
- **边缘 alpha 内建**：`a_i < 1` 在源显示矩形边缘（部分 tap 越界）或 effect 产生透明/部分透明源像素时出现，必须进入 `α_i`；漏掉它即为合成错误。
- **源像素 alpha**：无 effect 时每层 display raster 的 `as_k = 1`，上式退化为既有公式并保持逐字节行为；存在 effect stack 时该层栅格是直通 alpha RGBA24（0..255），`as_k = alpha_k / 255`。crop 只把区域外 alpha 置 0，blur 在 premultiplied 空间处理透明边缘，mask 把“effect 后”与“effect 前”按覆盖率混合；因此层外与 effect 透明区域都按 source-over 透出下层，不铺黑。

### 6.5.1 Blend mode 公式与 alpha 语义

设某一像素上该层已由 §6.5 上式得到直通颜色 `Cs`（0..255）、覆盖率/effect 合并后的源 alpha `as`，以及它下方已累积的直通背景色 `Cb` 与背景 alpha `ab`。`Cb` 由预乘累积值除以 `ab` 得到；`ab = 0`（节目黑背景或完全透明区域）时背景不参与混合，源颜色原样贡献。

逐通道 8-bit 归一化（0..255，沿用当前 BT.709 RGB24 输入语义，不重解释颜色空间）的可分 blend 函数：

```text
B_normal(Cb, Cs)   = Cs
B_multiply(Cb, Cs) = Cb * Cs / 255
B_screen(Cb, Cs)   = 255 - (255 - Cb) * (255 - Cs) / 255
B_overlay(Cb, Cs)  = Cb <= 127.5
                     ? 2 * Cb * Cs / 255
                     : 255 - 2 * (255 - Cb) * (255 - Cs) / 255
```

Overlay 的“底层亮度”按**每个通道的底层值**选择分支；阈值 127.5 处两支公式连续相等，因此边界没有额外约定。任意合法模式在 `ab = 0` 时退化为 `Cs`，与 Normal 一致，但实现仍必须保留该模式，不得把 token 改写成 Normal。

有效源颜色与最终 source-over：

```text
Cs' = (1 - ab) * Cs + ab * B(Cb, Cs)
as' = coverage * opacity                       # 与 §6.5 的 a_i、o_i 相同
Co  = (1 - as') * (ab * Cb) + as' * Cs'        # 预乘输出
ao  = as' + ab * (1 - as')
```

- `as'` 只由唯一 Clip-owned Opacity 与覆盖/边缘/effect alpha 决定；blend mode 不引入第二份透明度。
- 层外（coverage = 0 或 `as' = 0`）不贡献颜色或 alpha，不得先把该层铺黑再混合；全部层未覆盖处保持 `A_0 = 0` 的节目黑。
- 中间值使用确定性 IEEE-754 double，逐层 bottom-to-top 固定顺序；最终仍只做一次 `round_half_up`。
- **转场加权组**：组内每个成员先按自己的模式对同一个下层背景计算 `Cs'`，再按精确 `mix_weight` 求预乘组贡献 `g_rgb = Σ w_i · Cs'_i · as'_i`、`g_alpha = Σ w_i · as'_i`；单侧 Fade 的互补纯色仍按 `1 - w` 直接加入 `g_rgb/g_alpha`。组整体对下层 source-over：`A_group = A_lower · (1 - g_alpha) + g_rgb`，`alpha_group = ab + g_alpha · (1 - ab)`。Normal 成员的该路径必须与既有公式逐字节一致，不得引入额外近似。
- 覆盖分类只由每个 bilinear tap 是否落在该层变换后源栅格 `[0,W'_i)×[0,H'_i)` 内决定；不再使用“点完全在内/外”的二值 `k`，也不再声明边界像素由各家 filter 自行产生 alpha。边缘 alpha 内建于 `a_i(p)` 且**必须**进入 `α_i(p)`；漏掉它即为合成错误。
- 层外（`a_i=0`）不贡献颜色或 alpha，不得先把每层铺黑到 Canvas 再合成；最终无任何层覆盖的像素为 `out=0`。
- 中间累积使用确定性 IEEE-754 double（同一编译实现、同一输入与顺序逐位可重复），**不再**声明“中间一律精确有理数”。`a_i`/`c_i` 的 tap 累加按 `(x0,y0),(x1,y0),(x0,y1),(x1,y1)` 的固定顺序求和（与浮点确定性一致，不因实现任意重排）；逐层 `A_i` 按 bottom-to-top 固定顺序累积。最终只用一次 `round_half_up` 落到 8-bit；持久 `opacity`/`transform`/`rotation` 仍为精确有理数。
- 旧的“精确有理数逐通道 `A_i = A_{i-1}(1-o_i) + c_i·o_i`、无边缘 alpha、二值 `k`”draft **未被 Accepted**，本版替换为上述可实现的单一公式；不得在同一文档保留两套 oracle。
- 该公式只约束共享 compositor 的物理输出，不改变 Program 语义，也不承诺经过有损编码后的最终文件逐字节相等（见 §6.6）。

**可手算最小例子**（均在 `CP = 1`、`θ = 0`、`P = 1`、Normal、单层、`o_i = 1` 下；`out` 为最终 `round_half_up`）：

1. **同尺寸 identity 逐字节保持**：源显示栅格 `W' × H' = 4 × 3`、画布 `CW × CH = 4 × 3`、`position = (0,0)`、`scale = 1`。每个输出像素中心 `p = (u+1/2, j+1/2)` 逆映射得 `r = (u+1/2, j+1/2)`，故 `q = (u, j)`、`fx = fy = 0`，唯一非零 tap `(u,j)` 权重 1 且在界，`a_i = 1`、`c_i = rgb(u,j)`，`out = rgb(u,j)`：与原图逐字节相同。
2. **1×1 源**：`W' = H' = 1`。在源中心输出 `q = (0,0)` → `x0 = y0 = 0`，唯一在界 tap `(0,0)` 权重 1，`a_i = 1`、`c_i = rgb(0,0)`、`out = rgb(0,0)`。取 `qy = 0`（即 `fy = 0`）、`q.x = -0.25`（源中心**左侧** 0.25 像素，不是右边缘外）→ `x0 = -1`（越界）、`x1 = 0`、`fx = 0.75`，只有 `x1` 的 tap 参与，权重为 `fx = 0.75`，故 `a_i = 0.75 < 1`，颜色仍是 `rgb(0,0)`，但 `α_i = a_i < 1`（`o_i = 1`）：该侧边缘半透明、透出下层。
3. **整数位移**：源与画布同尺寸，`position = (2, 1)`（显示像素）。输出 `(u,j)` 映射 `q = (u-2, j-1)`、`fx = fy = 0`；映射落回源范围内的像素 `out = rgb(u-2, j-1)`（精确平移、逐字节保持），映射出源范围的像素 `a_i = 0`，不贡献、透出下层。
4. **半像素位移**：源与画布同尺寸、源宽 `W' = 2`、`rgb(0) = 0`（黑）、`rgb(1) = 255`（白），`position = (1/2, 0)`，取输出落在源中心行（`fy = 0`）。输出列 `u = 1`：`q.x = 1/2` → `x0 = 0`、`x1 = 1`、`fx = 1/2`，两 tap 都在界，`a_i = 1`，`c_i = (1/2)·0 + (1/2)·255 = 127.5`，`out = floor(127.5 + 0.5) = 128`。输出列 `u = 0`：`q.x = -1/2` → `x0 = -1`（越界）、`x1 = 0`、`fx = 1/2`，越界后只剩 `x1`，其权重为 `fx`（**不是** `1 - fx`；此处 `fx` 恰为 `1/2`，恰好掩盖了差别），故 `a_i = fx = 1/2`，`c_i = rgb(0) = 0`，`α_i = 1/2`。据此可逐列手算整幅位移。
5. **边缘 alpha**：`W' = 4`、取 `qy = 0`（`fy = 0`，两个 y tap 都在界）、`r.x = 3.75` → `q.x = 3.25` → `x0 = 3`、`x1 = 4`（越界）、`fx = 0.25`。`x1` 越界，只剩 `x0` 的两个在界 tap，权重各为 `(1-fx)(1-fy)` 与 `(1-fx)fy`，求和 `= 1-fx = 0.75`，故 `a_i = 0.75`；颜色 `c_i = rgb(3,...)`，有效 alpha `α_i = 0.75·o_i`；右边缘按 75% 覆盖合成，而不是钳到 `rgb(3,...)` 后整像素覆盖。

### 6.6 跨端比较阶段与近似声明

- **唯一共享归一化取样/合成阶段（真实生产消费，不是 test-only 公式）**：`movix.media` 本地边界提供一个纯值入口：`规范化有序层栅格 + 每层 display transform/ClipTransform/opacity + canvas 几何 -> 最终 Canvas RGB24`。Preview 的 native executor 与 Export 的 PyAV backend 在各自 decode 后**都调用这一个编译实现**；它同时完成 display transform、PAR 几何、enabled effect stack（含静态 mask）、Clip Transform 取样、边缘/source alpha、四种 blend 合成与单次舍入。因此“规范化输入 -> 编码前最终 Canvas RGB24”是两端可逐字节比较的真实阶段。
> 历史说明已被取代：颜色归一化、输入解释、用户确认、Program 颜色目标与 Clip 基础校色的当前规范由 [Color Contract](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 拥有。本节以下“颜色不在本批范围 / Preview 当前没有颜色策略 / 不统一解码归一化”等段落只保留共享 compositor 的像素阶段边界，不再描述当前实现。

- **输入颜色规范**：共享 compositor 输入为 8-bit **RGB24**，BT.709 primaries/transfer、全范围 0..255（归一化输入栅格）。两端必须先把各自解码源归一化到该表示再进入 compositor。
- **当前 owner 与真实边界（不得声称已实现）**：closed 策略 `REQUIRE_DECLARED_SUPPORTED_SDR` / `ASSUME_UNSPECIFIED_HD_BT709_LIMITED`、`SourceColorObservation`、`SourceColorDecision`、`validate_source_color` 目前由 `movix.export` 拥有（[`profiles.py`](../../src/movix/export/profiles.py)、[`validation.py`](../../src/movix/export/validation.py)），并作为 `EncoderProfileFamily.source_color_policy` 由 Export plan 选择与记录；**Preview 当前没有任何颜色策略**，native `VideoSourceSession::convert`（[`session.rs`](../../native/movix_native/src/session.rs)）只把解码帧经 `swscale` 转成 RGB24、不校验也不记录颜色。因此“Preview/Export 沿用两种 policy”不成立；本版不再以“Preview 沿用 Export policy”为前提。
- **颜色政策不在本批范围（撤销先前建议，不阻塞共享 compositor）**：closed 策略与 `SourceColorObservation`/`SourceColorDecision`/`validate_source_color` 目前由 `movix.export` 拥有，并作为 `EncoderProfileFamily.source_color_policy` 由 Export plan 选择与记录；**Preview 当前没有任何颜色策略**，native `VideoSourceSession::convert` 只把解码帧经 `swscale` 转成 RGB24、不校验也不记录颜色。先前建议的“把该纯值词汇迁到 `movix.media` 并让 Preview 自动采纳 `ASSUME_UNSPECIFIED_HD_BT709_LIMITED`”**从本批撤销**：缺失颜色 metadata 由用户确认并形成持久 history 是 [Color Requirements](../product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) 的独立产品要求（`COLR-REQ-014`/`015`/`017`/`035`/`049`），不属于本批交付或验收声明。
  - 本批**不迁移**该词汇、**不新增** Preview 颜色政策、**不改变** Export V1/V2 的当前选择/判定/`ExportReceipt.color_assumptions`，也不新增 Project 颜色字段。
  - 颜色归一化的跨端统一与 Preview 侧策略留待 Color 工作按其产品要求收口；本批共享 compositor 只接受调用方已归一化的 RGB24 输入，不对归一化来源作任何保证。因本批不改变任何颜色行为，颜色政策**不构成本批的用户决策阻塞**。
  - `FXK-REQ-059` 继续适用：blend/effect 不重新猜输入颜色空间或节目色彩意图。
- **两端真实解码归一化边界**：`movix.media` 不依赖 `movix.program`/`movix.export`；输入为调用方已归一化的 RGB24 层栅格。物理解码仍各自拥有（Preview native / Export PyAV），两端各自按当前行为完成 decode→RGB24；本批不新增跨端共享颜色 decision。本契约只承诺“相同归一化输入与参数 -> 相同 Canvas RGB24”，不承诺解码器差异消失，也不承诺两端解码颜色一致（见上条）。
- **验证证据（真实 decoder 路径，不得只用人工 RGB 数组）**：至少对同一物理 fixture 覆盖三类真实源——(a) 显式声明 BT.709 limited、(b) 合格 HD 但 primaries/transfer/matrix/range 缺失（可接受缺失）、(c) 明确冲突或非目标（如 full range / BT.2020 / PQ）——并让每类同时经过 native `VideoSourceSession` 与 Export PyAV 两条真实解码路径。证据必须在**编码前**、并区分两种比较：
  - **(A) 相同归一化输入 -> 共享 compositor，逐字节**：把同一份归一化 RGB24 层栅格作为 compositor 输入喂给两个真实 consumer 路径，比较各自调用共享 compositor 得到的 **Canvas RGB24**，逐字节相等。这才是“相同归一化输入与参数 -> 相同 Canvas RGB24”的可逐字节门。
  - **(B) 同物理 fixture 各自真实 decode，输入已经不同，容差比较**：native 与 PyAV 各自真实 decode 得到的归一化 RGB24 输入本身存在解码器差异时，其 Canvas RGB24 的跨端比较也必须使用**明确容差方案**并报告实测差异，**不得**在输入有差异时仍无条件要求逐字节；容差与方案属实施验证必须锁定的量，本文不发明未经验证的阈值，也不得声称已通过。
  测试自造的 RGB 数组或未经真实解码的合成帧不足以作为 oracle；冲突类必须断言 typed 拒绝、无输出、无回退。
- **本批颜色范围（不新增颜色能力，也不声称跨端颜色等价）**：本契约不新增 HDR/广色域/色彩管理参数，不新增 Project 颜色字段，也不实现 Color 的 input interpretation / 用户确认 / program color intent（属 [Color Requirements](../product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) 的独立范围）。因此本批**不统一 Preview 与 Export 的解码颜色归一化**：两端各自沿用当前行为把自己的 decode 结果转成 RGB24 后交给共享 compositor，共享 compositor 只承诺“相同归一化输入与参数 -> 相同 Canvas RGB24”。跨端颜色归一化统一与 Preview 颜色政策留待 Color 工作按其产品要求收口（`FXK-REQ-059`、`COLR-REQ-026`/`031`/`046`/`047`）；本批不得据此声明 Preview/Export 颜色一致，也不得把任何自动假设写入 Preview。
- **可比较与不可比较**：可逐字节比较的是共享 compositor 的 **Canvas RGB24 输出**；它是 8-bit 边界，不走有损编码。Export 之后的 RGB24→yuv420p/BT.709 limited 转换与 H.264 编码、Preview 之后的 QImage 呈现属于有损/显示阶段，**单独验证**（有界容差、非逐字节门），不得用编码后文件反推合成公式。
- **几何向量**：源 PAR/display transform/Clip Transform 组合后的源显示矩形位置、大小、默认 identity、超界裁切与旋转后 tap 内外分类，在该共享实现上比较；`θ ∈ {0,90,180,270}` 可断言精确有理几何，任意角断言共享实现的一致数值结果。由 libm 差异导致的跨平台最后一位不同不承诺消除。

### 6.7 黑语义不得混淆（沿用并扩展）

| 可见黑色来源 | Program 语义 | 说明 |
| --- | --- | --- |
| gap / empty / EOS | 无视频层 | 整幅 Canvas 背景，无假 frame |
| 全部层未覆盖 | 无层覆盖 | 节目黑背景，参与 `A_0 = 0` |
| 层覆盖区外的下层透出 | 有层但该层 `a_i=0` | 该层不贡献，非黑 |
| 真实黑色视频帧 | 有层且 `a_i>0` | 层颜色就是黑，不得判成 gap |
| 错误占位 | 非 Program 语义 | consumer readiness/runtime 错误 |

## 7. Preview 执行

### 7.1 多层 demand 与身份

- 权威 Preview 帧需求携带该 Program 时刻**全部有序层**：

```text
PreviewFrameRequest {
    generation, timeline_id, at, canvas
    layers: tuple[PreviewLayerRequest, ...]   # bottom-to-top
}
PreviewLayerRequest {
    track_id, clip_id, element_id
    source, media_target, binding
    source_revision: int            # per-asset media observation revision
    source_time, sample_time, source_frame
    display_transform
    source_pixel_aspect_ratio: Fraction | None
    transform: ClipTransform
    opacity: Fraction
    blend_mode: normal | multiply | screen | overlay
    effects: tuple[ClipEffect, ...]   # enabled entries, stack order
}
```

- **帧身份（完整合成帧身份）** = `(generation, timeline_id, at, canvas（含 ProgramCanvas 光栅与 PAR）, 预览栅格比例 `raster_scale`（§7.5）, 有序层序列)`。`raster_scale` 是派生执行参数而非 Program 值：它参与身份，使另一档位合成的帧不能被当作当前档位的答案。每层身份由三部分组成，逐值完整：
  - **Program 贡献身份**（该层在节目中的独立贡献，不得与物理 source 身份混用）：`(track_id, clip_id, element_id, asset_id)`；
  - **完整物理 source 身份**（与 native `SourceIdentity` 逐字段一致，仅这五项）：`(media_path, container_stream_index, format_stream_id, binding_kind, source_revision)`；
  - **精确取样与参数**：精确 sample 身份 `(source_time, sample_time, source_frame)`、`source_range`、`conform`、`display_transform`、`source_pixel_aspect_ratio`、`transform`、`opacity`、`blend_mode`。
  任一逐值变化即为新需求；旧结果不得入帧。
- **不同身份禁止误复用**：Program 贡献身份（`track_id`/`clip_id`/`element_id`/`asset_id`）任一不同即为不同层贡献，不得互相替代；物理 `SourceIdentity` 五项任一不同即为不同物理 source，不得复用 decode session；相同物理 source 是否共享连续解码游标还须满足 §7.2 的时间映射与执行 lane 条件。不同精确 sample 身份、不同 `source_pixel_aspect_ratio`、不同 `transform`/`opacity`/`blend_mode`、不同层序不得复用已合成帧。Program 贡献身份**不进入** §7.2 的 decoder session key。
- 每层独立携带自己的 `binding` 与 `source_revision`；缺失 binding/revision 的层使该帧需求结构化拒绝，不得用其他层或缓存替代。
- **decode 复用 ≠ 合成帧复用**：同一物理 `SourceIdentity` 被不同 Clip/层引用时可以复用 decode session；但只要 Clip 参数、精确 sample、PAR 或层序任一不同，就必须重新合成，不得把按旧参数生成的 Canvas 帧复用到新参数。
- 层集合与顺序逐值来自 `ProgramExecutionWindow`；Preview 适配器不重选层、不重排、不重算参数、不遍历 Track/Clip。
- **monitor bypass**：session-only 的 bypass 只能从 preview demand 中移除明确的 (clip_id, effect_id) entry，且该移除是当前层 effect tuple 的子序列；Project、window、Export plan 与持久 stack 不变。bypass 失效（entry 删除、切 Clip、切标签）后必须回收；不得把 bypass 写回 window 或 Project。

### 7.2 取消 / latest-wins / cache 预算

- 同一 generation 只有一个权威帧需求；新的帧需求 supersede 所有在途层工作，旧 serial 结果零投递。
- **部分完成不产生帧**：只有全部层结果都属于当前帧身份时才合成并交付；缺任一层不得用下层、旧帧或黑占位冒充本帧成功。
- **物理 source 验证与连续游标分离**：`SourceIdentity = (media_path, container_stream_index, format_stream_id, binding_kind, source_revision)`（与 native 逐字段一致）仍是不可放宽的物理验证身份，`asset_id` 是独立的 Program/Core 身份。一个物理 source 可拥有多个有界连续游标，不能因来自同一文件而强制所有重叠层共享一个有状态 decoder。
- **连续游标 key**：物理 `SourceIdentity` + 精确 `source_time - program_time`（归一化有理数）+ lane。权威与同段 lookahead 共用 playback lane，cut-prewarm 使用独立 lane，避免未来切点取样破坏正在播放的游标。同物理 source、相同时间映射且仅 Clip/Transform/opacity 不同仍共享游标；不同源时间偏移必须隔离。此 key 不用于完整合成帧 promotion，也不改变 Program 贡献身份。
- **生命周期与预算**：只保护最新权威需求与当前在途任务的上下文，未保护上下文按 LRU 淘汰；每次任务结束（含取消/失败）清除不属于最新权威或有效 speculative 需求的上下文。瞬时 session 数不超过 `max(MAX_SESSIONS, 最新权威与在途任务的去重上下文并集大小)`，不随播放长度或工程中非活动 Clip 数增长。精确 cut promotion 可把 prewarm 游标转交给尚不存在的 playback key，已有 playback 游标不被覆盖；未 promotion 的预热结果不改变播放 lane。
- **物理 source 身份不同即禁止复用**：`media_path`、`container_stream_index`、`format_stream_id`、`binding_kind`、`source_revision` 任一不同都不得命中共有 decode session，也不得用另一绑定/路径/revision 的已解码帧冒充。
- native executor 的 open/decode/swscale/像素复制与取消谓词不获取 Python GIL；独立 session 的 Python API 仍保留原有 callback 与 I/O 释放 GIL 行为。共享 compositor 可复用 worker-owned `f64` 累加缓冲，但每次必须清零；无 Core display transform 时借用输入 raster，不复制整图。逐层混合与最终量化均保持协作取消，像素阶段和舍入规则不变。
- **合成帧缓存以完整合成帧身份（§7.1）为键**：同一物理 source 的不同 `transform`/`opacity`/`blend`/精确 sample/PAR/层序必须各自独立合成；decode 可复用，但不得把某参数组合的 Canvas 帧复用到另一参数组合。
- **已完成帧的原子 promotion**：新权威请求建立时，完整身份逐值匹配且仍有效的已完成 speculative 帧可在同一提交锁内提升，并经既有 bridge 在 request 调用内按 frame → finished 顺序交付；worker 只接续游标与资源回收，不重复完成。`A+B → A` 等层栈切点命中时直接发布正确新帧，无人为 `LOADING` 空窗；未命中或未完成仍如实加载，不延长已结束层的旧画面，不把旧 `A+B` 合成帧当成 `A`。
- 执行预算由共享 compositor 的工作字节模型与声明预算决定，不设固定层数产品上限；具体 instant 超过预算时以 typed 资源失败 `BLOCKED`，不得静默丢层。有界 speculative（lookahead/prewarm）不计入交付，且在新权威需求到达时让出。
- **聚焦身份向量**：至少覆盖 (a) 同 `asset_id` 但 `binding_kind` 不同（如 stream selection 变化）→ 不共用 decode、各自取样；(b) 同物理 `media_path` 但 `source_revision` 变化 → 旧 session 不得复用、旧帧不得投递；(c) 同物理 `SourceIdentity`、同时间映射且仅 `ClipTransform`/`opacity` 不同 → decode 复用、合成帧必须按新参数重算（结果不得等同旧参数）；(d) 同物理 source 不同 `container_stream_index`/`format_stream_id` → 分开 session；(e) 不同 `media_path`（relink/replace）→ 不得命中共有 session。
- 同源 lookahead 仅在同段（有序层 identity 集合与参数不变）且下一 edit-frame 完整可解析时发出，按层预取；跨段不预取。cut-prewarm 仅对窗口内可解析的相邻贡献保持既有有界语义；跨 gap/EOS/缺 revision 一律 `None`。
- seek / scrub / retry / refresh / 编辑 / 切标签使 generation 失效并丢弃旧窗口，不得复用。

### 7.3 失败规则

- 任一层 decode / display transform / Clip Transform / canvas 取样 / 合成失败 → **整个帧失败**，错误携带失败层 identity 与稳定 code；不得只显示下层、显示旧帧或报告“无效果成功”（`FXK-REQ-131`）。
- **不改变音频选择或时钟**：视频层的失败/取消/默认变化不得修改 audio contribution 选择、mute/solo、program mix 或 audio clock；视频 hard cut 不重启独立音频 clock（`FXK-REQ-061`、`FXK-REQ-138`）。
- Qt 只桥接 `QImage` 与呈现区，不重做 transform/fit/compositing；帧最终画布尺寸由执行器拥有。

### 7.5 预览栅格分档与自动质量策略（2026-11-06 交付）

Program Canvas、Clip 几何与时间始终是工程真相；预览档位只改变**派生的执行栅格**。

- **closed 用户选择**：`自动 / 完整 / 1/2 / 1/4`（`PreviewQualityChoice`，owner `movix.app.preview_quality`）。比例指**宽高比例**：`1/2` 渲染 `round(CW·CP·1/2) × round(CH·1/2)`，即四分之一像素数；不是“宽度四分之一”。默认 `自动`。选择是每标签 session-only，不写 Project/history/dirty/revision/recovery，不改变工程画布与 Export 输出。
- **唯一投影规则**（同时由 native compositor、native 解码转换与共享 overlay 阶段执行；`S = 1` 时逐字节等同既有行为）：
  | 量 | 单位 | 投影 |
  | --- | --- | --- |
  | 画布显示光栅与中心 | 画布显示像素 | `× S`（单次 half-up 舍入） |
  | `ClipTransform.position` | 画布像素 | `× S` |
  | `ClipTransform.scale`、`rotation_degrees_cw`、`mirror_horizontal` | 比值/角度/开关 | 不变（比值本身已无量纲） |
  | 源解码光栅（`swscale` 输出） | 源栅格像素 | `× S`（YUV→RGB 与缩放一次完成，不先生成整幅全分辨率 RGB24） |
  | `BlurEffectParams.radius` | **源显示像素** | `× S`，保持屏幕上的模糊半径不变 |
  | `SharpenEffectParams.amount` | 无量纲（固定 3×3 核） | 不变；核的像素足迹随栅格缩小，属允许的采样差异 |
  | crop inset / mask center·size·feather / chroma key 参数 / opacity / blend / 转场权重 | 归一化/无量纲 | 不变 |
  | Title/Graphics/Caption 光栅化 | 归一化布局 + 画布显示光栅 | 在**实际交付栅格**上绘制一次（不追加第二次布局） |
  | PAR | 比值 | 不变（`S` 同时作用于其两侧，故比例保持） |
- **不变量**：任一档位都不得改变阶段顺序、层序、混合模式、效果顺序、精确 source sample/PTS、工程时间或 A/V 同步；低档位的差异只能是重采样差异。不得用“全分辨率转换 + 合成后末端缩小”冒充数据量下降，也不得把显示降采样描述为“降低了解码分辨率”；软件解码本身的每帧成本不因档位下降（明确保留）。
- **来源与身份**：`raster_scale` 进入 Preview demand/executor demand/合成帧身份（§7.1、§7.2），因此另一档位已完成或在途的结果既不能 promotion，也不能清除当前档位的在途需求；旧档位迟到帧仍可能作为**同一精确 Program 时刻**的画面保留显示（避免黑屏闪烁），但不得覆盖同一时刻已接受的新档位清晰帧，也不得冒充其他时刻的内容。
- **无视频层画布帧**：字幕/图文 gap 的 demand 由共享 compositor + 共享 caption/graphics stage 同步产出，因此它没有解码交付可等待。派生画布帧必须按当前 demand 与已接受帧的完整身份（含 `raster_scale`）重新合成：档位变化保留旧像素继续显示，同时为新档位补交一帧；迟到低档画布帧同样不得覆盖已接受的清晰帧。
- **自动策略**（owner `movix.app.preview_quality.AutoPreviewQualityController`，由 `AVPreviewCoordinator` 驱动，纯策略无 Qt）：
  - **上限（ceiling）** = 覆盖监视器物理像素（canvas rect × DPR）的最小档位；无监视器尺寸时取规范栅格 `S = 1`。上限不含任何机器相关假设。上限**升高**只代表允许到达更高档位，不代表当前机器已经能负担它。
  - **交互期证据（三路，同一条精确时钟）**：①正式请求处理耗时 = 从发出 demand 到接受该 demand 帧的时钟差；②监视器自身为同一已接受帧付出的显示耗时 = 源图 `QImage`→`QPixmap`→平滑缩放到画布物理像素（`PreviewDisplayCost`，与①首尾相接、互不重叠，相加即该帧的完整 Preview 成本）；③积压 = 显示画面落后 transport 的编辑帧数。①②任一持续超预算或③持续积压才降一档。
  - **升档资格（headroom）**：只有**当前档位**的整个样本窗口都落在 `预算 × headroom` 以内（默认 `headroom = 1/2`，30 fps 下 16.67 ms）才升一档。仅仅“没有超预算”不构成余量证据：32 ms 的 30 fps 交付占 96 % 预算，不得据此放大栅格。相邻档位的实测总成本比约 1.75–1.96 倍（交付像素减半但解码固定成本不随之减半），因此半预算是把下一步预测在预算内的最大门槛。
  - **三态判定（滞回带）**：整个窗口超预算 `≥ over_budget_samples` → 降一档；既有样本落在“超 headroom 但未超预算”之间 → 保持；整个窗口在 headroom 以内 → 升一档。中间带就是滞回，不需要第二个计时器。
  - **默认阈值与理由**：`sample_window = 12` 个请求、其中 `≥ 9` 个超预算才降档（单帧抖动不改变画质）；积压 `≥ 2` 帧且持续 `150 ms`（30 fps 下约 4.5 帧）算持续积压；任何切换后 `250 ms` 冷却、降档后额外 `750 ms` 才允许回升（防止在阈值附近反复切换）；暂停/结束交互 `250 ms` 后回到上限（“补交清晰画面”）。所有时间都来自既有 `PlaybackClockPort`，不含 wall clock。
  - **显示耗时的来源、隔离与有界性**：测量点只在 Program Monitor 渲染一幅**已接受**帧的那一次调用内（`_render_preview_image` 的源图建立与平滑缩放），是这一次调用的自身耗时，不是两个事件之间的墙钟间隔，也不包含随后的 `paintEvent`（独立事件）。报告携带该帧的**完整身份** `frame_key = (generation, clip_id, presentation_time, raster_scale)` 与 `canvas_pixels`（当前上报的画布物理像素）；`generation` 与档位相同不足以区分同一 generation 内的连续两帧，因此配对必须按 `frame_key` 逐值相等成立。配对判定在策略 owner 内完成：待配对槽记录“请求样本 + 该样本所属帧的 `frame_key`”，显示报告只有与它逐值相等才能完成该样本；旧帧、重复报告、已提交样本的报告一律被拒且**不消耗**当前待配对槽，被拒之后当前帧的合法报告仍能正确相加。generation 是硬边界：协调器只接受 `generation` 等于**当前** generation 的报告，且 generation 不连续（seek/scrub/retry/refresh）时旧待配对交付立即失效——它既不能被旧报告完成，也不会在下一次 `tick` 被当成“仅请求耗时”提交（该生成的 worker 已随生成一起取消）；已完成的历史样本不因此清空，因为它们描述的是档位与机器而不是已结束的 generation。协调器另有当前几何校验；策略侧只有一个“待配对交付”槽：迟到的显示报告无法改写已提交样本，下一次交付或 `tick` 会把未配对的交付按“仅请求耗时”提交，因此既不丢证据也不建队列。
  - **手动档位稳定**：手动档位完全绕过策略，监视器尺寸变化与耗时证据都不能覆盖它。
- **有界性**：在飞请求、已接受帧缓冲、请求时间戳队列、lease、speculative 槽位与 warp 会话均沿用既有显式上限；档位切换只清理自己档位的缓存身份，暂停/切标签/关闭/错误路径按既有 `cancel`/`close` 释放，不新增无界队列或第二调度器。
- **暂停交互与监视器几何**：暂停连续 seek/拖动是交互，自动策略必须在既有 pump 上继续评估并在交互结束后回到上限；监视器尺寸、DPR 与 monitor zoom 变化都重新上报物理像素（同值去重），因此上限跟随真实显示几何而不是只在窗口 resize 时更新。几何或上限变化会丢弃上一个几何的样本证据：更大的监视器不是更快的机器。
- **显示耗时不随档位单调下降（实测）**：同一监视器几何下，把已交付栅格放大到画布物理尺寸同样要付出平滑缩放成本，且源栅格越小、放大倍数越大。同机 1485×836 物理像素实测：`完整`（1920×1080 源）源图+缩放 p50 约 2.06 ms、`1/4`（480×270 源）约 3.39 ms。因此自动策略必须按实测总成本判定，不能假设“降档一定更轻”。
- **测试入口**：`tests/app/test_preview_quality.py`（纯策略与阈值：headroom 三态、显示耗时配对、`discard_pending_delivery` 只结束待配对交付、几何升高不绕过升档资格、有界往返）、`tests/app/test_av_preview_quality.py`（身份、迟到拒绝、暂停补交、暂停交互窗口的唤醒语义、显示耗时的完整帧身份（generation/clip/Program 时间/档位）配对、旧帧与重复报告不消耗新帧槽、未配对交付仍由 `tick` 提交、generation 不连续时旧待配对交付既不被旧报告完成也不被 `tick` 提交、几何隔离与 close）、`tests/media/test_program_canvas_preview_scale.py` 与 native `compositor`/`executor`/`session` 单测（逐项投影）、`tests/ui/test_qt_preview.py`（面板单帧显示耗时报告与身份、几何重绘不重报）、`tests/ui/test_qt_preview_quality_semantic.py`（真实 Workspace、zh_CN、暂停连续 seek 的自动降档与稳定回清晰、真实 monitor zoom 反馈与返回 Fit、真实窗口几何只抬升上限而不抬升档位、显示耗时经真实运行时到达策略、零 Project 副作用）、`tests/ui/test_qt_preview_caption_black_gap.py`（无视频层画布帧的切档与自动回升、迟到低档拒绝）。

### 7.6 物理解码源与逻辑源栅格（代理几何等价，2026-11-10 交付）

Preview 的**物理解码源**可以是已验证代理（owner `movix.app.runtime_decode_source`）。代理栅格规则是对显示尺寸做一次等比 fit、再按编码对齐向下取整，因此代理 coded raster 通常小于原始 coded raster，且**两轴比例可以略有不同**。

- **几何基准是准入的源显示栅格**（原始媒体 coded raster + Core `VideoDisplayTransform` + `source_pixel_aspect_ratio`）：显示矩形与中心、`ClipTransform.scale`/`rotation_degrees_cw`/`position` 的语义、`BlurEffectParams.radius` 的“源显示像素”单位、crop/mask/key 的归一化坐标都定义在它上面。物理解码源只决定**从哪里采样**，不得改变显示几何。
- **跑代理时的唯一补偿**：native 层携带可选的准入逻辑栅格（demand 上的 `source_logical_width_pixels` / `source_logical_height_pixels`，仅当实际解码栅格与准入栅格不同时设置）。执行器按准入栅格（乘当前 preview 的 `S`）确定显示矩形，并按**每轴各自**的 `实际栅格 / 逻辑栅格` 比例把显示坐标映射到实际栅格；不得用单一宽度比例代替（编码对齐造成的两轴差异必须保留）。
- **源显示像素量的同一比例**：`BlurEffectParams.radius` 的 `× S` 追加同一物理比例（两轴在编码对齐误差内同值，取均值）；sharpen 核足迹、crop/mask/key 的归一化参数、PAR、display transform、旋转/镜像与阶段顺序不变。
- **无补偿时逐字节不变**：原始媒体解码、或代理恰好保持准入栅格时，逻辑栅格不设置，映射比例精确为 `1`，行为与既有实现逐字节相同。
- **验收不看输出宽高**：同一 `ClipTransform` 下原始与代理必须占据**相同的画布矩形**（位置与内容边界逐轴一致，允许重采样像素差）；相同 `canvas` 输出尺寸不构成几何一致的证据。Export 始终使用原始媒体，因此该字段恒为 `None`。
- **测试入口**：native `compositor` 单测（`smaller_decode_raster_keeps_the_program_display_rectangle`、`decode_raster_ratios_are_applied_per_axis`、`logical_raster_composes_with_display_rotation_and_source_par`、`blur_radius_follows_the_physical_decode_raster`）；`tests/ui/test_qt_preview_proxy_source.py`（真实缩小代理 + 真实 executor 的合成内容边界、demand 携带准入栅格、typed provenance）。

### 7.4 会话级 monitor parameter draft（2026-10-28 交付）

Program Preview 允许显示尚未提交的参数草稿。唯一 owner 是 `movix.app.monitor_draft` 的
closed 值类型集，唯一 live 实例由每标签 `AVPreviewCoordinator` 持有；Preview 只经
`_ProgramPreviewProjection` 把该草稿应用到当前 demand，不存在第二 writer、第二条渲染路线
或第二个草稿状态。

- **允许参数（首批 closed）**：一个视频 Clip 的 Clip Transform、Clip Opacity，以及已存在于
  已接受 stack 中的 effect entry 参数与静态 mask（Crop/Blur/Sharpen + Rectangle/Ellipse）；
  Clip Transform 另有 §9.5 的多目标任务形态（一次画布批量手势的每个成员一个 Transform），
  它由同一草稿 owner 持有，并且永远是唯一 live 草稿；
  一个 Title/Lower Third/Graphic 对象值；一个 Media Track 电平与/或一个 Audio Element 电平
  （后者由 [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 拥有）。Blend mode、
  颜色校色、转场、结构编辑（增删/排序 effect、clip move/trim/split）不进入草稿。
  effect 草稿只能是 `MonitorEffectDraft`，其字段闭合为 `(effect_id, kind, params, mask)`：
  `params` 必须是 `kind` 唯一对应的参数类型（Crop→`CropEffectParams`、Blur→
  `BlurEffectParams`、Sharpen→`SharpenEffectParams`），Crop 不得携带 mask；不合法组合在**构造
  草稿时**被拒绝，不得等到 Preview demand 构造时才抛异常。
- **身份绑定（只按 identity 替换值）**：视频草稿只作用于其 `clip_id`；effect 草稿只按
  `effect_id` 在已接受 stack 中**原地**替换参数/静态 mask，identity、kind、`enabled`、
  `active_range` 与顺序一律取自已接受 entry（草稿结构上无法表达它们）：未知 `effect_id`、
  与已接受 entry 不同 `kind` 的草稿项、以及本帧不在 demand 中的 entry 都按已接受值处理，
  不新增、不删除、不启用/禁用、不换 kind、不排序；图形草稿只作用于其 `object_id`。
  不匹配的草稿对任何层不生效，不会被“重定向”到另一个对象。
- **应用位置**：草稿替换 Program contribution 值（`ProgramExecutionWindowVideoSample.video`）
  及其派生的 `PreviewLayerRequest`，因此层序、覆盖、混合、effect 阶段顺序与关键帧求值全部
  沿用既有路径；Preview 仍只消费一个权威 demand，`_frame_layers_failure` 的层/sample 一致性
  校验继续成立。Export 从不读取草稿。
- **生命周期**：一次手势（拖动或离散步进）发布一个草稿；结束仍由字段自身（Mask 为
  `Set Mask`）提交一次事务，同值零事务。Escape/取消、对象或选择集合变化、revision 变化
  （本次提交、Undo/Redo、Reset、其他表面）、locked/stale/非法拒绝与切/关标签都撤销草稿；
  迟到结果不得复活。每次草稿变化走既有 Preview refresh（同 generation/stale 路径），
  不新建 Preview 路线。
- **有界合并**：Workspace 对草稿变化做有界窗口合并——首次变化开启窗口，后续变化只替换待处理
  候选，最新候选最迟在窗口开启后一个窗口（120 ms）内消费。因此持续拖动时监视器按窗口节奏刷新，
  不会因输入不断到来而无限延后；也不做无界逐事件渲染。
- **不变量**：草稿不进入 Project、history、dirty、revision、Save/Reopen、recovery 候选、
  Export plan 或冻结输入；不产生第二份同义参数；不影响后续 Undo/Redo 语义；同值草稿不改变画面。
  构图框（presentation-only）预演与像素草稿是两个不同通道，不得用构图框变化冒充像素结果。

## 8. Export 消费

- Export 从同一 `ProgramEvaluationSuccess` 构建离线 plan；`RenderSegment.video` 扩展为 `video_layers: tuple[VideoRenderSource, ...]`，每项携带与 Preview 相同的层序、identity、source_range、`display_transform`、`transform`、`opacity`、`blend_mode`。
- 离线 backend 按 §6.4/§6.5 同一语义合成后再编码；不得重新选层、顺序或参数，不得删除已启用能力后继续（`FXK-REQ-132`）。
- 离线 backend 保留自身 decode/encode/mux owner：PyAV 在精确样本时间解码每层源，按归一同颜色政策转为共享 compositor 输入；随后调用 `movix.media` 公共共享 compositor 入口（§6.4/§6.6）得到 Canvas RGB24，再转 `yuv420p`/BT.709 limited 编码。不得重新选层、顺序或参数，不得删除已启用能力后继续（`FXK-REQ-132`）。
- 离线**不再**用 `overlay`/`color`/`colorchannelmixer`/`rotate`/`scale`/`pad`/`hflip`/`transpose` filtergraph 做合成或 display transform；这些 filter 从 required set 移除，display transform/Clip Transform/覆盖/合成由共享 compositor 承担。Export backend 仍需 `format`/`colorspace`（RGB24→yuv420p BT.709 limited），其证据进入 `ExportBackend` capability evidence；缺证据即 preflight `BLOCKED`。`movix.export` 只经 `movix.media` 公共 API 调用 compositor，不得直接 import `movix._native` 私有实现。
- 非方形 Canvas PAR 继续在 plan 层以 `export_preset_unsupported` 拒绝；不得静默改变输出 SAR。
- frozen job 只消费启动时冻结的 Project / 媒体 revision / 节目设置 / 合成意图；后续编辑、Undo/Redo、Save、切标签不改 active job（`FXK-REQ-135`、`FXK-REQ-136`）。
- 退出条件：[Architecture §7.4](../architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md) 的“共享离线合成边界先行便利”由本批的共享 compositor 兑现，因此**本批不保留第二 compositor**；Preview 与 Export 同批调用同一编译实现。若该共享入口最终无法交付，则按 §7.4 升级 ADR-0011，而不是让 per-backend 合成默认长期化。

## 9. 真实编辑入口与 command/history 路径

首批必须包含用户可提交的真实入口，禁止占位按钮或 session-only 假设置：

```text
用户操作（Program Monitor 越界构图框 / 设置面板 / Inspector）
   -> intent（WorkspaceCommandInvocation）
   -> SetClipTransformEdit / SetClipOpacityEdit / SetClipBlendModeEdit command（movix.app）
   -> Clip-owned mutation（movix.editing）
   -> 唯一 history engine / ProjectSession transaction
   -> Project revision / dirty / Preview 重新观察 / Export 新计划
```

- **Program Monitor 越界构图框**：选中单个视频 Clip 时，在 Preview 编辑区域内按 session-only monitor zoom 绘制该层的构图框与角手柄；框可越出 Canvas 显示矩形但被裁剪在 Preview 编辑区域内，不得越出应用窗口（`FXK-REQ-053B`、`FXK-REQ-053C`）。
  - 拖动框体 = 平移 `(position_x, position_y)`；拖动角手柄 = 以源显示矩形中心为锚点等比缩放 `scale`；旋转仅由设置面板数值编辑（首批无旋转手柄）。
  - 拖动过程只更新 UI 草稿并即时预览；**释放时**才发出一次 command；Escape/Cancel/stale 丢弃草稿且零副作用（`FXK-REQ-053B`）。
  - 画布外编辑空间、构图框、手柄、素材越界部分**不进入** Program 像素或 Export；monitor zoom 不改变持久 Transform。
- **设置面板**：选中 Clip 的 Transform 数值字段（position x/y、scale、rotation）、水平镜像开关与 opacity 字段，绑定当前 Project revision；提交走同一 command 族与同一持久参数。镜像是一个复选框而不是第五个数值字段：一次切换发出一个 `EDIT_SET_CLIP_MIRROR`，重复点击当前状态不产生命令，锁轨禁用并显示原因，stale 时按已接受 Project 重新投影。
  - 数值滑块（2026-10-26）：Transform 四个字段、Opacity、效果栈参数（Crop 四边、Blur radius、
    Sharpen amount）与静态 Mask 的五个数值各绑定一个滑块，滑块只把候选值写进该字段，提交仍只由字段
    自己的 `editingFinished`（Mask 为 `Set Mask`）承担。操作边界：拖动 press→preview / release→一次提交；
    方向键、Home/End、PageUp/PageDown、滚轮与轨道点击按一次操作计，连发静置 350 ms 后合并提交一次；
    Escape 恢复操作起点且零副作用；失焦提交未结束的离散操作；目标/revision 变化直接丢弃待提交状态，
    绝不提交给新对象。Transform 的拖动经 `FXK-REQ-053B` 的同一 presentation-only 草稿在构图框上即时预演；
    其余参数只做数值即时联动，**没有**像素级实时预演：§12 禁止 UI-only 的 transform/opacity/blend 值
    进入渲染路径，滑块不改变持久参数、history 或 Export。窄面板由布局承担：每个参数独占
    `标签 / 数值框 / 滑块` 一行，标签不拉伸、数值框固定宽、滑块吸收余量。
- **静态重置**（`FXK-REQ-043`、`046`）：Reset Transform 将 position x/y、scale、rotation 与水平镜像一次恢复为 identity `(0, 0, 1, 0, false)`，保留 Clip Opacity；没有单独“Reset Mirror”入口，再次切换复选框即可恢复原画面；Reset Clip Opacity 只恢复为 `1`，保留全部 Transform。两者复用已有 edit/command，各至多一个 history 事务；默认值 no-op、locked/stale 拒绝均零副作用。不改变其他 Clip、音频或 monitor zoom。当前没有动画字段，不增加删除 keyframe 或动画确认的假入口。
- 控件发现 stale（标签/Sequence/Clip/revision 变化）时丢弃草稿并按既有规则刷新，不提交。
- 相同身份、revision 与值的重复投影不清除未提交草稿；实际 revision / 目标变化、隐藏监看区域或越界拖动取消手势，后续 release 不得提交旧值或部分有效草稿。
  该条自 2026-10-24 起在 `_ClipCompositingPanel` 内按 `(目标身份, project_revision, 投影文本)` 实现：同一
  Clip/Sequence、同一 revision 与同一值不再覆盖用户正在编辑的字段；另一 Clip/Sequence 目标、真实 revision 变化
  （本面板提交、Undo/Redo、Reset 或其他表面修改）或显式丢弃才重载并丢弃旧草稿。草稿永不跨目标提交：
  切换目标后字段显示新目标的持久值，后续提交写入新目标。Reset 显式丢弃未提交草稿。
- 可解析但被 Core 范围规则拒绝的值（例如 `scale = -1` 或越界 opacity）必须回退**该字段**到持久值、
  保留其他合法字段，且 Project/history/revision 不变；该回退不受“重复投影保留草稿”规则阻挡，
  命令级拒绝同样按此恢复字段。控件不得显示 Project 未持久化的值。
- Effect stack 的库内添加入口（功能库 `Add Crop / Add Blur / Add Sharpen`）复用 `movix-effect-add-*` 既有控件与同一 `EDIT_ADD_CLIP_EFFECT`
  命令；一次激活仍是一个事务，无合法目标时不写入并提示先选择视频 Clip。
- 具体控件类型与布局由 Desktop UI owner 定义；本契约只要求入口真实、可提交、可撤销、绑定当前 revision，且不是 Effect stack 的假按钮。

> **Historical / Superseded。** §9.1 记录转场 admission 之前的只读声明余量检查。
> 当前真实入口、fresh 媒体 admission 与精确 handle 取帧证明见 §9.2；旧只读复查仍是诊断入口，但
> 不再是“不会添加转场”的专属路径。

### 9.1 转场声明余量的只读检查

正式 Workspace 左侧“转场余量”（English: Handles）入口展开节目设置中的
Cross Dissolve 估算面板。它对应 `FXK-REQ-019`–`024` 的结构/声明范围检查子集，
不是添加转场，也不是 `FXK-REQ-025`–`033` 的 fresh handles admission：

- 选中一个 Clip 检查其出点；选中两个 Clip 时只接受同轨、顺序相邻且容器精确相接的
  一对。两个视频 Element 必须分别延伸到切点/从切点开始；不跨轨、跨 gap 或越过
  内部视频空白推测配对。
- 时长输入单位为 Sequence edit frames，必须是正整数。居中时，切点前分配
  `floor(N / 2)` 帧，切点后分配 `ceil(N / 2)` 帧；切点前/后对齐分别为 `(N, 0)` / `(0, N)`。
  左素材所需额外余量是切点后帧数，右素材所需额外余量是切点前帧数。
- 声明余量只从同一个已确认 Stream 的 stream-local `source_range` 与已知 `duration`
  推导；`presentation_offset` 不增加余量。换算到 Sequence 帧向下取整，不向上补足。
  任一侧 duration 未知、Stream 未确认或边界不成立时，不给出成功/零余量的替代结论。
- 设 `P = min(左侧可见视频帧数, 右侧入点前声明余量帧数)`，
  `Q = min(右侧可见视频帧数, 左侧出点后声明余量帧数)`，则声明时长上限分别为
  居中 `min(2P + 1, 2Q)`、切点前 `P`、切点后 `Q`。上限允许为零；超过时显示
  缩短时长/重新修剪提示，不自动钳制输入、冻结/重复画面或修改 Clip。
- 声明区域持续说明“工程声明估算，尚未验证实际媒体，不会添加转场”。offline/changed/
  decode failure 不会被该估算宣布为可执行；结果不能作为 Preview/Export 或持久修改的
  admission evidence。实际媒体信息复查见下文；转场对象、精确 handle 取帧、进度与
  共享 compositor 接线仍未实现。
- 计算与控件草稿为 per-tab session-only；selection/revision 改变时重算并清除旧目标结果，
  不写 Project、JSON、history、dirty 或 revision。无新增公共导出或持久字段。

生产 consumer 为 `movix.ui.qt._transition_inspection_panel`，私有纯计算由
`movix.app._transition_inspection` 拥有；不存在 Core/Program/native 的候选 DTO 或第二执行路线。
验证入口为 `tests/app/test_transition_inspection.py` 与
`tests/ui/test_transition_inspection_semantic.py`，中英文窄面板渲染复用
`tests/ui/test_preview_composition_gestures.py` 的隔离 Qt 字体进程。

#### 实际媒体信息复查

同一面板的“检查实际媒体”只读动作由 Workspace 的唯一 `MediaObservationOwner`
执行异步 FULL_SCAN，不在 GUI 线程 probe，也不创建另一 observation owner：

- 只请求切点两侧 Video Element 的 Asset；同 Asset 去重，不因无关轨或 Audio Element
  的问题阻止此检查。请求绑定 tab/session/runtime/generation、Project revision 与
  source context，返回值必须精确覆盖原 batch/request/member scope。
- 复用现有 Timeline 媒体分类及严格 Stream facts 比较；missing/offline/changed、
  unsupported、unbound、binding mismatch、扫描/解码失败均不得显示成功。路径、
  全局 Stream index、format Stream ID、duration、cadence、presentation offset
  及 display transform 按既有 owner 规则核对，不替用户接受新的媒体基线。
- 使用当前观察的 Stream duration 重新计算两侧余量和时长上限，沿用上述精确帧规则。
  工程 duration 未知时可以展示当前完整观察得到的时长，但不反写工程。无已保存
  baseline 的 fresh 完整结果始终附“未验证”标签，不伪造基线匹配。
- 成功提示仅表示当前媒体信息符合该范围计算，并明确“尚未验证转场渲染及精确余量
  取帧”；FULL_SCAN 的完整 cadence 观察不是任意 conform/sample 的可执行性保证。
  该结果是前置诊断，仍不能作为真实转场添加、Preview 或 Export admission。
- Cancel、selection/revision、对齐/时长改变及面板隐藏立即撤销本 consumer 的结果与
  pending subscription；其他 consumer 的物理工作不受影响。迟到结果按 subscription
  和当前 source scope 丢弃。重试建立新 batch，不把已完成结果当作新的 fresh 检查。
- 正常、拒绝、取消与重试都不修改 Project、JSON、history、dirty 或 revision；不增加
  公共导出、schema、第三方依赖或第二渲染路线。

纯消费检查由 `movix.app._transition_media_inspection` 拥有，Qt 面板只管理自身订阅和
可见反馈。验证入口为 `tests/app/test_transition_media_inspection.py`、
`tests/ui/test_transition_media_inspection_semantic.py`；后者包含实际媒体扫描与真实
Workspace 控件触发的取消、stale、重试和零工程副作用断言。

### 9.2 真实转场编辑入口与 admission

正式 Workspace 设置区“Transitions”面板是唯一产品入口：

- 类型选择 Cross Dissolve / Fade From Color / Fade To Color；Cross Dissolve 提供
  Center / Before cut / After cut 与 Sequence 帧时长。Fade 提供 `#RRGGBB` 纯色输入，
  默认 `#000000`，保存为持久 `RgbColor`。选中一个 Clip 检查其出点（或 Fade 边界），
  选中两个同轨相邻 Clip 检查精确切点；现有转场加载到同一组控件并以 Update/Delete
  入口调整或删除。
- 控件只持有 per-tab 草稿；添加/更新先通过唯一 `MediaObservationOwner` 做 fresh
  媒体事实检查，再由 app-owned 可取消 `TransitionHandleOwner` 对所需 handle 极值帧
  执行真实 decode 证明。请求冻结 Project、transition、source scope、观察 revision、
  evidence identity 与文件 baseline；解码前后复核文件 revision。取消通过同一
  `PreviewVideoCancelToken` 中断 native I/O，并等待工作线程离开 decode 边界；取消/stale/
  媒体替换/解码失败均零副作用，取消后按钮恢复且可直接重试。若 cancel token 初始化
  失败，直接返回 `transition_worker_failed` 终态，不打开 decode session；运行计数
  保持零且只交付一次终态。成功后才发出一条命令。
- 命令携带显式 `Transition`、捕获的 `ProjectEditVersion` 与
  `TransitionAdmissionIdentity`；命令执行前严格比较 admission、expected 与当前
  session/revision/scope，并再次复核身份、source mapping 与文件 baseline，失败不产生
  transaction。`movix.editing` 用同一 `ProjectEditRequest`/transaction/history 提交
  恰好一次 revision。目标 Track locked、active Export 冻结和 stale 均按既有政策；
  active Export 不读取后续转场编辑。
- 确认删除转场时，对话框列出受影响 transition 的 kind/时长/Clip 摘要及结构编辑摘要；
  用户确认后删除与结构编辑在同一 transaction 与同一 history entry 完成。
- move/trim 等结构编辑在候选阶段检查所有转场。未确认时整个 transaction 以
  `transition_conflict` 拒绝并列出受影响的稳定 transition identity；用户确认
  “Delete transition and continue”后，删除与结构编辑在同一 transaction 完成，
  Undo 同时恢复两者。delete/split/detach/placement 同样不得产生孤儿引用或静默丢失。

### 9.3 真实 effect stack / mask 编辑入口

- 正式 Workspace 的 Program Monitor 设置面板提供：Add Crop/Blur/Sharpen、有序列表与选中、参数编辑、Move Up/Down、持久 Enabled、Reset Effect、Delete Effect、Bypass（明确标注只影响监看）、以及 Mask 的 shape/中心/尺寸/feather/invert 与 Set/Reset/Delete。所有 action 绑定真实 command/history 或 session-only bypass 路径，不提供假按钮或测试后门。
- 同一面板的 Blend mode 下拉只对单个含视频 Element 的 Clip 显示并列出 Normal / Multiply / Screen / Overlay 四个 token；当前值来自 `ClipCompositing.blend_mode`，默认 Normal。切换或 Reset Blend Mode 走 `EDIT_SET_CLIP_BLEND_MODE` → `SetClipBlendModeEdit` 的同一 history 路径；locked Track 禁用控件并显示锁因，多选、audio-only、删除目标或 stale 时隐藏/清空而不批量写入。失败或 stale 反馈使用静态本地化文案，不展示原始错误 token。
- Program Monitor 以虚线轮廓显示当前选中 effect 的静态 mask 边界（经同一 Clip Transform 映射，presentation-only，不进入导出像素），让遮罩范围可直接解释。
- 数值输入解析为精确 Fraction；非法/越界值在提交前拒绝并恢复当前 Project 值，不依赖 runtime 钳制。Reset Blur/Sharpen 的 UI 明确说明关联 Mask 保留；Reset Mask / Delete Mask / Delete Effect 的确认语义与 §3.6 一致。
- 切换 Clip、多选、audio-only Clip、锁定 Track、删除目标、切标签或关闭标签后，列表/字段/选中/bypass/错误必须按新的 Project 与 session 状态重建；不得跨标签复用 bypass 或草稿。
- 所有新增用户可见静态文案走既有 Qt i18n（source English、zh_CN catalogue）；技术 token（crop/blur/sharpen、矩形/椭圆本地化名称除外）和时间码不翻译。

### 9.4 可视化 Crop 画布模式（2026-10-26 交付）

`FXK-UC-001`。它不新增持久模型：该模式只是已接受 `Clip.effects` 中**一个被显式选中的 Crop entry**
的第二视图，数值仍由 Inspector 与 Canvas 共同编辑同一 entry。

- **模式归属**：Effects 列表（或 Timeline 效果覆盖条）中选中一个 Crop entry 即进入裁剪模式；
  画布不隐式新建、启用、禁用或改选其他效果。选中其他 kind / 无选择 / 切换 Clip / 关闭标签即退出，
  并清空选中态的呈现（不改 Project）。
- **几何 owner**：`movix.ui._compositing_editor` 提供 `crop_entry_window`、
  `crop_window_display_points`、`crop_handle_display_points`、
  `display_point_to_source_normalized` 与 `crop_insets_from_display_point`，与构图框共享同一条
  source display → Clip Transform → canvas display 前向映射及其精确逆映射。因此旋转、scale、
  `VideoDisplayTransform` 的镜像/旋转换轴、非方形 PAR、监视器 zoom 与 DPI 缩放下命中与反算一致；
  画布坐标只用于呈现，持久值仍是 normalized source-display `Fraction`。
- **八个手柄**：四条边中点 + 四个角；边手柄只改自己那一侧 inset，角手柄改相接的两侧。指针在源矩形外
  时钳制到可见源边界（拖动语义的边界，不是对用户输入值的静默改写）。
- **非法候选**：候选使 `left + right >= 1` 或 `top + bottom >= 1`（Core 拒绝）时，整个手势被丢弃并显示
  静态本地化说明，零 Project/history/dirty/revision 副作用；不提交部分结果。
- **生效判定**：只有 `ClipEffect.active_at(current_clip_local_time)` 接受的 entry 可拖动；`enabled=false`
  或 `active_range` 之外（半开区间：起点在、终点不在）的 Crop 仍保留在栈中，以灰色虚线轮廓和说明呈现，
  且在该帧拒绝拖动，不会静默改为编辑另一效果。Clip-local 时间来自 Inspector keyframe projection 的
  同一来源，不另算一份时间。
- **草稿与提交**：拖动通过 PM-UC-001 的唯一草稿通道发布 `MonitorEffectDraft`：预览已按裁剪后的真实像素
  合成，数值字段同步显示同一候选；释放是一次事务（`EDIT_SET_CLIP_EFFECT_PARAMS`），同值不产生 history；
  Escape、对象/选择/revision 变化、拒绝、切/关标签都恢复已接受画面。锁轨在画布与命令边界都被拒绝。
- **不变量**：Crop 模式不新增第二 writer、第二渲染路线或 UI-only 持久值；构图框变化不得冒充裁剪结果；
  未拖动时画布不改变像素；`ClipEffect.active_range` 的求解仍由 Core 拥有。
- **验收入口**：`tests/ui/test_compositing_editor_geometry.py`（前向/逆映射、旋转+PAR 往返、半开边界、
  多 Crop 交集 vs 单 entry 窗口）、`tests/ui/test_qt_visual_crop_semantic.py`（真实 Workspace 选中、
  拖动草稿、Escape、释放一次事务、未生效拒绝、Undo/Redo、Save/Reopen）、
  `tests/ui/test_qt_monitor_draft_pixels.py`（真实共享 compositor 像素）。

### 9.5 画布多选与批量变换（2026-10-28 交付）

`FXK-UC-003`。本增量只新增一个 **session-only 的画布选择视图** 与一个 **原子批量 Transform 提交**，
不新增持久模型、不新增选择 owner、不创建持久 group，也不改变轨道层级。

- **选择真相**：仍是每标签 Router interaction 的 `SelectionSummary`。`movix.app.canvas_selection` 的
  `build_canvas_selection_projection` 只投影当前 Program 时刻可命中的视频对象（按
  `timeline.tracks` 自下而上）、每个对象的 **求值后** `ClipTransform`、静态值、动画参数状态与当前选择成员；
  Timeline、Inspector 与画布消费同一份投影，画布从不回写第二份选择。
- **命中与选择（零事务）**：同一像素上重叠的对象取层序最上者（Program compositor 同一层序）；
  `Shift` 点击增减单个成员；空白点击清空；空白拖动形成框选，取可见外接框与框选矩形的**相交**集合，
  `Shift` 框选并入既有选择。选择/框选只改变 `SelectionSummary`，不产生 history entry、revision 或 dirty。
- **几何 owner**：`movix.ui._compositing_editor` 的 `CanvasObject`/`CanvasSelectionProjection`、
  `canvas_hit_test`、`canvas_marquee_selection`、`canvas_selection_bounds` 复用既有
  `visible_bounds_display`/`visible_quad_display` 前向映射，因此旋转、scale、`VideoDisplayTransform`、
  非方形 PAR、Crop 半开生效区间、监视器 zoom 与 DPI 缩放下命中与共同边界一致。
  完全被 Crop 掉或当前帧不绘制的对象不可命中。
- **共同边界与手势**：共同边界是所选视频对象可见外接框的并集，枢轴是其中心。
  - 四角手柄 → 围绕枢轴的等比缩放（factor = 指针半径比）；
  - 顶边外侧旋转手柄 → 围绕枢轴的角度增量（顺时针）；
  - 边界内部的按下 → click-vs-drag：移动超过 4 个呈现像素才开始共同平移，否则按一次选择点击处理。
  每个成员的映射：位移直接加到 `position`；缩放把成员中心绕枢轴按 factor 移动并把 `scale` 乘以 factor；
  旋转把成员中心绕枢轴转动并把 `rotation_degrees_cw` 加上角度（Core 规范化为 `[0, 360)`）。
  单对象选择仍使用 §9 的构图框（含 Crop/数值编辑），共同边界层只在 ≥两个视频对象被选中，
  或单对象选择未绑定构图框编辑器（例如视频 + 纯音频混选）时生效；单对象旋转仍只有数值入口。
- **按下仲裁（单一优先级，与绑定顺序无关）**：1) 显式 Crop 八个手柄；2) 当前选中 Clip 构图框的四个角手柄
  （与多选共同边界四角/旋转手柄）；3) 对象命中一律取**层序最上者**——因此已选下层对象的构图框或共同边界
  **不抢占**重叠上层对象的普通/Shift 点击；4) 两者都没有命中时，空白处按下开始框选。
  构图框 **body** 与共同边界内部是 click-vs-drag 区域：内部命中已选对象或空白时先进入 pending，
  移动达到阈值才升级为对应拖动（单对象 body 平移 / 多对象共同平移），未达阈值则按一次点击处理：
  空白普通点击清空选择、空白 Shift 点击保留选择、已选成员上的 Shift 点击按唯一 `SelectionSummary` 语义切换，
  成员上的普通点击把选择变为该成员。pending、点击与框选都不产生 history entry。
  显式手柄（Crop、构图框四角、共同边界四角/旋转）仍立即开始各自手势，不经过阈值判定。
- **草稿**：一次组合手势发布一个 `MonitorVideoTransformSetDraft`（每个成员一个
  `MonitorClipTransformDraft`），经既有 `parameter_draft_previewed` 通道交给唯一的
  `AVPreviewCoordinator` 草稿；`_ProgramPreviewProjection` 把它解析为同一 Clip Transform 的单目标值，
  所以它是同一草稿 owner 的**多目标形态**，不是第二草稿或第二渲染路线。Escape、选择集合变化、
  revision/时刻变化、拒绝与切/关标签都撤销整组草稿，迟到结果不复活；草稿从不进入 Project、history、
  dirty、revision、Save/Reopen、recovery 或 Export。
- **提交与拒绝（整组原子）**：释放时用一个 `SetClipsTransformCommandPayload`
  （成员 = 静态 `ClipTransform` 和/或既有 keyframe 值）发出一个 `ProjectEditRequest`，
  内部为 `SetClipTransformEdit` / `UpdateClipKeyframeEdit` 操作序列，因此一次事务、一个 history entry、
  一次 Undo。拒绝条件（整组拒绝，不静默跳过成员，零副作用）：
  - `batch_transform_track_locked`：任一成员所在 Track 锁定；
  - `batch_transform_member_not_visible`：任一被选视频对象当前时刻不绘制或没有可见区域
    （`inactive_selected_clip_ids`）；
  - `batch_transform_animated_without_keyframe`：任一成员的 position/scale/rotation 已有动画轨但当前帧没有点；
    此时不自动建点，也不改写隐藏静态值；
  - `batch_transform_position_out_of_range` / `batch_transform_scale_out_of_range`：候选值超出 Core 范围，
    在构造 `ClipTransform` **之前**拒绝，不钳制；
  - `batch_transform_degenerate_gesture`：手势半径为 0 等无法表达的情形。
  已有动画轨且当前帧有点的成员**更新该点**（identity、时间、interpolation 不变），静态值保持不动；
  非动画成员的静态值经 `SetClipTransformEdit` 写入。所选纯音频 Clip 没有 Transform，不是本手势目标；
  Graphics/Caption 对象不在这一画布选择内，不伪造跨类型批量变换。
- **不变量**：不自动创建关键帧、不创建持久 group、不改变轨道层级、不新增第二 writer；无实际变化的
  手势不产生命令，锁定/stale/拒绝零副作用；成功提交推进一次 revision 与一次 Undo。
- **入口与凭证**：`CanvasSelectionProjection` 随每个已接受 Timeline envelope 重发（选择、revision、
  Program 位置变化同步）；拒绝原因以既有 Qt i18n 文案呈现（`i18n/movix_zh_CN.ts` 与重新生成的 `.qm`）。
  验收入口：`tests/ui/test_compositing_editor_geometry.py`（命中/框选/边界）、
  `tests/app/test_batch_transform.py`（位移/缩放/旋转映射与拒绝矩阵）、
  `tests/app/test_monitor_draft.py`（多目标草稿逐成员应用）、
  `tests/ui/test_qt_canvas_multi_selection_semantic.py`（真实 Workspace 点击/Shift/框选/按下仲裁/
  单对象与批量拖动/点击阈值/Crop 与构图框手柄/整组事务/Undo/锁轨/动画成员/Escape/切标签/Save-Reopen）、`tests/ui/test_qt_batch_transform_pixels.py`（真实共享 compositor 像素）。

### 9.6 水平镜像（2026-10-26 交付）

`FXK-UC-002`。本增量在已接受的 Clip-owned Transform 上增加一个闭合几何开关，不新增
effect entry、不新增轨道、不通过负 `scale` 绕过 Core 范围。

- **持久 owner**：`ClipTransform.mirror_horizontal`（§3.1）；无独立 identity，随 Clip 身份。
  writer 始终输出、reader 接受省略为 `false`（[Project JSON v0.12 §5.3](../formats/PROJECT_JSON_V0_12.md)；v0.13 只增量 `time_map`）。
- **唯一顺序**：源 metadata `VideoDisplayTransform`（镜像→旋转）→ 源显示矩形/PAR → effect stack
  （Crop/Blur/Sharpen + 静态 mask，坐标仍在 source display 栅格）→ **Clip 水平镜像** → 用户
  scale/rotation/position → 画布取样。因此 Crop/Mask 数值始终描述 source display 栅格，镜像翻转的是
  效果结果整体；构图框、Crop 手柄、Mask 轮廓、命中测试、框选、批量变换与对齐全部走
  `movix.ui._compositing_editor` 的同一条前向/逆映射（含 `M`），不会出现“像素翻了、手柄没翻”。
- **事务与拒绝**：`SetClipMirrorEdit` 一个切换一个 history entry、一次 revision；相同值 no-op；
  锁轨、无视频 Element 的 Clip、stale 均整条拒绝且零副作用。结构编辑（move/slip/trim/ripple/roll/
  slide/split/detach/copy/duplicate/placement）按 §3.4 保留值；split/copy 两侧/副本继承镜像。
- **Reset**：面板 Reset Transform 提交完整 identity，因此同时清除镜像（identity 含 `false`）；
  关键帧/动画 Reset（`ResetClipCompositingEdit`）只重置 position/scale/rotation 数值与对应轨迹，保留镜像。
  Reset Clip Opacity/Blend 不改镜像。
- **Preview/Export**：`ProgramVideoLayer.transform` 已携带该值，Preview 的 native demand 与 Export 的
  `VideoRenderSource` 都不新增字段；两端都经唯一共享 compositor 的同一 `M` 取样。
- **范围外**：垂直镜像、镜像动画/关键帧、镜像作为独立 effect、跨 Graphics/Caption 的镜像、以及
  用镜像替代 scale 的旋转语义讨论均不在本增量。
- **验收入口**：`tests/core/test_composite_clip_compositing.py`、`tests/core/test_composite_clip_compositing_codec.py`、
  `tests/core/test_clip_animation.py`、`tests/editing/test_clip_mirror_edit.py`、
  `tests/program/test_program_video_layers.py`、`tests/media/test_program_canvas_compositor.py`、
  `tests/ui/test_compositing_editor_geometry.py`、`tests/export/test_mirror_export_backend.py`、
  `tests/ui/test_qt_clip_mirror_semantic.py`、`tests/ui/test_qt_clip_mirror_pixels.py`；
  真实左右不对称 fixture 为 `tests/fixtures/media/export_bt709_asymmetric*.mp4`（生成器
  `tests/fixtures/media/generate_export_orientation_fixtures.py`）。

### 9.7 非 AI 绿幕抠像（`FXK-UC-004`，2026-10-29 交付）

显式色键是 effect stack 的**增量 kind**，不新增层、不新增持久对象、不新增第二个 compositor。

- **持久 owner**：`ClipEffectKind.CHROMA_KEY` + `ChromaKeyEffectParams`（§3.6），entry 身份、`enabled`、
  `active_range`、顺序与 mask 规则沿用既有 entry；`mask` 只能由 blur/sharpen 持有。
  写入 [Project JSON v0.15](../formats/PROJECT_JSON_V0_15.md)（除 `sequence.cover_frame` 外形状同 v0.14）。
- **颜色域与顺序**：键色与像素都在共享 compositor 收到的**归一化 BT.709 RGB24** 域比较；
  key 在 effect stack 的 tuple 位置就地执行（Clip 基础校色与创意 LUT 之后、Clip Transform 之前），
  因此它看到的就是 §6.4 第 4 步输入。不做 input/display LUT 解释，也不引入第二套颜色归一化。
- **距离与边缘**：`d = sqrt(Σ(c−k)² / 3)`（[0,1]）；`d ≤ similarity` 时 alpha=0；
  `similarity < d < similarity+feather` 线性升到 1；`similarity ≥ 1`（或 `similarity+feather ≥ 1`）时整帧键空。
  键 alpha **乘以**像素已有 alpha，先前 crop/前一条 key 的透明不会被复活；RGB 值保持不变。
  半透明边缘因此是"部分遮盖的半透明前景"，与下层真实画面合成，不是监视器遮罩。
- **事务与拒绝**：添加/改参数/Reset/启停/删除复用既有的 `AddClipEffectEdit` /
  `SetClipEffectParamsEdit` / `SetClipEffectEnabledEdit` / `RemoveClipEffectEdit`：一次提交一个事务，
  相同值 no-op，锁轨/无视频 Element/stale 整条拒绝且零副作用。Reset 恢复上面文档化的默认键色与参数。
- **Preview / Export 同路**：`CanvasCompositorLayer.effects` 携带该 entry，Preview 的 native demand 与
  Export 的 `VideoRenderSource` 都经同一 `encode_native_effect`/原生 `apply_effects` 执行，没有第二条实现。
  工程像素显示"键空处透出真实下层内容"；Export 编码的是同一结果。
- **范围外**：AI/自动分割、spill suppression（溢色抑制）、多键色、键色遮罩/垃圾遮罩、键关键帧、
  只监视器生效的键、以及任何隐藏的"默认绿幕"自动行为。未支持输入是结构化拒绝，不静默丢效果。
- **验收入口**：`tests/core/test_clip_chroma_key.py`、`tests/editing/test_clip_chroma_key_edits.py`、
  `tests/media/test_chroma_key_compositor.py`（键色透明/前景保留/羽化单调/下层透出/栈序）、
  原生 `cargo test chroma`、`tests/ui/test_qt_chroma_key_pixels.py`（真实 Workspace + 真实共享 compositor
  像素、草稿 Intensity、Undo、保存）、`tests/export/test_chroma_key_export_backend.py`（真实 PyAV 导出）、
  `tests/ui/test_qt_translation.py`（zh_CN）。

### 9.8 显式“完整显示 / 铺满画布”（2026-11-04 交付）

自动默认只发生一次；用户随后仍需能显式重排构图。本增量在既有 Transform Inspector 增加两个显式操作：

- **入口**：`_ClipCompositingPanel` 的 `Fit to Frame`（中文 `完整显示`）与 `Fill Frame`（中文 `铺满画布`），
  objectName 为 `movix-preview-frame-size-fit` / `movix-preview-frame-size-fill`；随已有 Inspector 启用/
  锁轨状态一起禁用。它们属于 **Clip 构图**，与监视器自身的 Fit/zoom 是两个职责，后者仍只改观察方式。
- **命令路径复用**：一个操作发出一个 `ClipFitMode` intent，Workspace 用
  `build_canvas_selection_projection(selected_clip_ids=(clip_id,))` + `plan_batch_transform(…, BatchFitGesture(mode))`
  取得同一个 `BatchTransformPlan`，再经既有 `SetClipsTransformCommandPayload` → `SetClipTransformEdit` /
  `UpdateClipKeyframeEdit` 提交。**没有第二批量命令、没有第二 writer**：一次操作一个事务、一个 history entry、一次 Undo。
  目标 Clip 是 Inspector 所绑定的显式单选 Clip，绝不由选区猜测。
- **基准 = 当前可见画面**：与 §9.5 画布批量几何、§3.7.2 六向对齐使用同一条前向/逆映射
  （`visible_quad_display` / `canvas_object_bounds`），因此自动包含 `VideoDisplayTransform`、非方形 PAR、
  Crop 参与区间、镜像、scale 与 rotation。两种模式的判据不同：
  - `FIT`（完整可见）以外接框为准：`factor = min(canvas_w / bound_w, canvas_h / bound_h)`。四边形落在画布矩形内
    当且仅当它的轴对齐外接框落在画布内，因此该基准对任意旋转都成立。
  - `FILL`（覆盖画布）**不得**以外接框为准：旋转矩形即使外接框覆盖画布，画布四角仍可能落在画面外
    （例如 1920×1080 源、1920×1080 画布、`rotation = 45°` 时外接框基准给出 `scale ≈ 0.905`，四个画布角全在
    画面之外，露出背景）。因此 `FILL` 在可见四边形自身的坐标系内求解：设该四边形当前边长 `(Lx, Ly)`、单位边
    方向 `(c, s)`（`|c| = |edge_x.x| / Lx`、`|s| = |edge_x.y| / Lx`），画布显示尺寸 `(W, H)`，则
    `factor = max((W|c| + H|s|) / Lx, (W|s| + H|c|) / Ly)`。该值使**每一个画布角点**都落入变换后的可见画面，
    且对两个中心对称凸形而言居中即最优。`FILL` 允许超出画布的部分被 Canvas 裁切。
  - 两种模式都以比例网格表示结果：`FIT` 用既有的 `display_delta_to_fraction`；`FILL` 必须“覆盖”，所以比例
    在同一个 `1e-6` 有界有理数网格上**向上取整**（`_covering_ratio`；已能在该网格精确表示的轴对齐比例如
    `16/9` 仍返回精确值），避免向下取整在画布角点留下亚像素缺口。
  - 位置仍为“画布中心偏移”：缩放围绕可见画面中心，再把该中心移到画布中心，等价于
    `position' = factor × (canvas_center + position − picture_center)`；`picture_center` 是可见四边形四角均值。
    不写 `画布宽/2`，也从不把旋转改写为 0。
- **写入规则**：只写 `scale` 与 `position`；`rotation_degrees_cw`、`mirror_horizontal`、Crop、整个 effect stack、
  opacity、blend mode 与时间域都保持原值。旋转不会被重置：`FIT` 保证旋转后的可见画面完整落在画布内，
  `FILL` 保证旋转后的可见画面覆盖画布（以画布四角位于可见画面内为验收依据，不以轴对齐外接框为准）。
  裁剪不会被删除：`FIT/FILL` 都以裁剪后的可见画面为准，Crop entry 逐值不变。
- **动画**：`scale`/`position` 已有动画轨且当前帧有点时更新该点（静态值不动）；有动画轨但当前帧无点、
  锁轨、当前帧不绘制（`inactive_selected_clip_ids`）、候选越界时整组拒绝并给出既有稳定 reason
  （`batch_transform_animated_without_keyframe` / `batch_transform_track_locked` /
  `batch_transform_member_not_visible` / `batch_transform_scale_out_of_range` / `batch_transform_position_out_of_range`）。
  不自动建点、不静默删除关键帧、不钳制越界值。
- **范围**：至少覆盖单选视频片段；plan 本身接受多成员（每个成员各自 fit/fill 到画布），但当前只有单选入口。
  音频、Graphics/Caption 对象不是本操作目标。
- **验收入口**：`tests/app/test_frame_size_fit.py`（基准、旋转/Crop/镜像、动画写入与拒绝矩阵、多成员）、
  `tests/app/test_placement_frame_size.py`（placement 默认的几何矩阵、一次事务、Save/Reopen 与不重算）、
  `tests/core/test_display_geometry.py`（源/画布显示尺寸与精确比例）、
  `tests/ui/test_qt_frame_size_fit_semantic.py`（真实 Workspace：Media drop/卡片 Add/既有工程/显式 Fit+Fill/
  Canvas 修改/Copy-Paste-Duplicate/Save-Reopen）、
  `tests/ui/test_qt_frame_size_pixels.py`（真实媒体 + 共享 compositor + 真实 PyAV Export 的同一构图）。

## 10. 用户可见结果矩阵

| 情况 | Project | history / dirty | Program | 新 Export |
| --- | --- | --- | --- | --- |
| 有效提交并改变值 | 成功后改变 | 一个事务 / dirty 按 baseline | fresh 多层合成 | 使用新结果 |
| 切换/重置 Blend mode | 成功后改变该 Clip 的 closed token | 一个事务；相同值 no-op 不增 history/dirty | fresh 按新模式合成 | 使用同一 Program/共享 compositor 结果 |
| 添加/调整合法转场且 fresh handles 足够 | 成功后改变 | 一个事务 / dirty 按 baseline | fresh 逐帧加权转场 | 使用同一 Program/共享 compositor 结果 |
| 转场 handles 不足 / decode 失败 / stale | 不变（草稿不写入） | 不变 | 当前合法 Project 继续 | 当前合法 Project 继续 |
| move/trim 会破坏转场且未确认 | 不变 | 不变 | 不变 | 不变 |
| 用户确认删除转场并继续 | 删除与结构编辑同时改变 | 一个原子事务 | fresh 新结构 | 使用已提交结果 |
| 添加/调整/删除色键并改变值 | 成功后该 Clip 的 effect stack 改变 | 一个事务；相同值 no-op | fresh 按键后 alpha 合成，透出真实下层 | 使用同一 Program/共享 compositor 结果 |
| 色键提交被锁轨/stale/无视频目标拒绝 | 不变 | 不变 | 恢复已接受画面 | 不变 |
| 切换水平镜像并改变值 | 成功后该 Clip 的 `ClipTransform.mirror_horizontal` 改变 | 一个事务；相同值 no-op | fresh 按同一 `M` 合成 | 使用同一 Program/共享 compositor 结果 |
| 镜像提交被锁轨/stale/无视频目标拒绝 | 不变（没有草稿写入） | 不变 | 恢复已接受画面 | 不变 |
| no-op（提交值 = 当前值） | 不变 | 不产生 entry、不推进 revision、dirty 不变；结果为 unchanged | 不变 | 不变 |
| 非法 Transform/opacity 草稿提交被拒绝 | 不变（草稿不写入） | 不变 | 当前合法 Project 继续正常 Preview | 当前合法 Project 继续可正常 Export |
| 未支持/未知 blend 草稿提交被拒绝 | 不变（草稿不写入） | 不变 | 当前合法 Project 继续正常 Preview | 当前合法 Project 继续可正常 Export |
| 持久文件含未支持/未知 blend 或非法 Transform | document 被 typed 拒绝 | 不建立 session/history | 不进入求值 | 不进入 plan |
| 上层源 media missing/changed | 声明保留、不变 | 不变 | 受影响层/范围标错，不用旧 frame 或下层冒充成功 | preflight 阻止受影响输出 |
| stale revision / 取消 / 迟到结果 | 不变 | 不变 | 丢弃旧结果，不回退 Project | active job 不受影响 |
| 任一层 decode/composite 失败 | 不变 | 不变 | 整帧稳定错误 + 失败层 identity，无“无效果成功” | 阻止新任务 |
| active Export 后继续编辑 | 当前 Project 改变 | 正常记录 | 当前 Project fresh 结果 | active job 仍用冻结输入 |
| 单层 Normal identity Transform opacity = 1 | 不变（若本来就是） | unchanged | 按 identity 原尺寸/裁切构图（既有工程与 compiler 路径） | 同一构图语义；不以旧自动 fit 作逐像素 oracle |
| 新视频 Clip 加入时间线且源显示尺寸可证明 | 新 Clip 携带 placement-time 完整显示构图（§3.4.1） | 与插入同一事务、一次 Undo | fresh 已接受结果 | 使用同一 Program/共享 compositor 结果 |
| 新视频 Clip 的源显示尺寸无法证明 | 不插入（Source 走 blocker / Media drop 走 `source_not_ready`），不以 identity 冒充 | 不变 | 不变 | 不变 |
| 显式 `完整显示`/`铺满画布` 成功 | 只改 scale/position，其余构图与效果保留（§9.8） | 一个事务、一次 Undo、no-op 不产生 entry | fresh 已接受结果 | 使用同一结果 |
| 显式 fit/fill 被锁轨/不可见/动画无点/越界拒绝 | 不变 | 不变 | 恢复已接受结果 | 不变 |
| 打开既有工程、播放、seek、窗口缩放、切标签或修改 Canvas | 不变（不重算既有构图） | 不变 | 按文档值合成 | 按文档值导出 |
| Copy/Paste、Duplicate、split/trim/detach、Save/Reopen | 沿用被复制/恢复的 Transform 值，不重新适配 | 各自既有规则 | 按持久值合成 | 按持久值导出 |
| Add/参数/Enabled/Move effect | 成功后按 new value 改变 | 一个事务 / dirty 按 baseline | fresh 按新 stack 顺序执行 | 使用同一 Program/共享 compositor 结果 |
| Reset Effect / Reset Mask | 只恢复明确范围，mask/effect 另一侧保留 | 一个事务；no-op 不增 history/dirty | fresh 恢复默认结果 | 同一结果 |
| Delete Mask | 只移除 mask，effect/参数/enabled/顺序保留 | 一个事务 / 可能 dirty | fresh 无 mask 的 effect | 同一结果 |
| Delete Effect | entry 与 mask 同事务删除 | 一个事务 / 可能 dirty | fresh 重算 | 同一结果 |
| Bypass（monitor only） | 不变 | 不变 | 持续标识的临时比较；失效后回收 | 完全不受影响 |
| monitor parameter draft（拖动手势中） | 不变 | 不变 | 本次 refresh 按草稿值合成（§7.4） | 完全不受影响（只读已接受值） |
| 画布批量手势（多目标草稿中） | 不变 | 不变 | 本帧按每个成员候选 Transform 合成（§9.5） | 完全不受影响（只读已接受值） |
| 画布批量手势释放且整组合法 | 成功后全部成员改变 | 一个事务 / 一次 Undo，dirty 按 baseline | fresh 已接受结果 | 使用新结果 |
| 画布批量手势被拒（锁轨/不可见/动画无点/越界） | 不变 | 不变 | 恢复已接受结果 | 不变 |
| 结束手势且提交被接受 | 成功后改变 | 一个事务 / dirty 按 baseline | fresh 已接受结果 | 使用新结果 |
| 取消/目标或 revision 变化/拒绝/stale | 不变 | 不变；拒绝不产生 entry | 恢复已接受结果 | 不变 |
| 非法 effect 参数 / 错 kind / 无视频 Clip / locked | 不变（拒绝） | 不变 | 当前合法 Project 继续 | 当前合法 Project 继续 |
| document 含未知 effect kind/shape/越界参数 | document 被 typed 拒绝 | 不建立 session/history | 不进入求值 | 不进入 plan |
| locked 目标提交 | 不变 | 不变 | 不变 | 不变 |

要点：**草稿被拒绝不会使当前合法的 Project 或 Export 变为受阻**；只有 document 本身含非法/未支持持久值时，才在 reader 或 preflight 阶段阻止。**no-op 不是一次成功改变 Project 的事务**。

## 11. 关键验收

1. **Core 合法性**：`ClipTransform`/`ClipCompositing` 范围、rotation 规范化、最简表示、blend closed token、compositing 与视频 Element 双向存在规则；缺失/越界/类型错误 typed 拒绝；no-op 无变化；传播规则逐项。
2. **JSON round-trip**：当前 v0.9 参数编码/解码逐值不变（含负 position、非整 scale、非零 rotation、`None`、全部 transition 字段、effect id/kind/参数/enabled/mask 顺序）；writer 不含重复参数；v0.9 与更早 schema 结构化拒绝；compositing/transition/effects 与视频 Element、切点或边界不匹配、未知 effect kind/shape 拒绝。
3. **editing/history**：单 entry、revision、Undo/Redo、no-op unchanged、stale、locked、失败不入历史；dirty 与 saved baseline 一致。
4. **Save/Reopen**：参数完整恢复；selection/frame/cache 不伪装恢复。
5. **真实编辑入口**：构图框拖动/缩放、设置面板数值均经真实 intent→command→transaction 路径提交；释放才提交；草稿不写 Project；stale 丢弃；monitor zoom 不改 Project。
6. **Preview 消费**：多层新 revision 重新合成、无 stale 覆盖；层外透下层；全无覆盖为黑；任一层失败不降级；单层 identity 按新默认原尺寸/裁切构图，不能使用旧自动 fit hard-cut 作逐像素 oracle。
7. **Export frozen + preflight**：冻结快照；缺 `VIDEO_CLIP_TRANSFORM`/`VIDEO_LAYER_COMPOSITE`/`VIDEO_EFFECT_STACK`/`format`/`colorspace` 或共享 compositor 不可用即阻止；非法/未支持 typed 失败；草稿拒绝不影响当前合法 Export；非方形 Canvas PAR 仍拒绝。
8. **跨端一致性（真实共享阶段）**：两端以相同归一化 RGB24 层栅格与参数调用同一共享 compositor，逐字节断言 **Canvas RGB24** 相等；编码/显示误差按 §6.6 单独以有界容差验证，不得用编码后文件反推合成公式。
9. **多标签隔离**：切标签/关闭/迟到结果互不影响。
10. **转场持久闭环**：v0.8 codec round-trip、精确逐帧时长/对齐/颜色、唯一 history、dirty、Undo/Redo、Save/Reopen、多标签。
11. **转场执行闭环**：Program 逐帧精确权重/source mapping；Preview 与 Export 用同一共享 compositor 的加权组/纯色 Fade；真实 Export backend 像素与 Preview 语义一致；Preview 像素路径自动证据覆盖实际产物。
12. **转场 admission 与保护**：fresh 媒体事实与精确 handle 极值帧 decode 在可取消后台 owner 执行；请求携带 observation revision/evidence/baseline 身份，解码前后复核文件 revision；native cancel token 可中断 I/O 且工作线程释放，token 初始化失败直接 typed 终态且不打开 session；命令提交前严格比较 admission、expected 与当前 session/revision/scope 并复核同一身份；不足或变化整体拒绝；move/trim 拒绝或确认后同事务删除；locked/stale/cancel/failure/媒体替换零副作用；取消后控件恢复并可直接重试；active Export 冻结；确认摘要完整，既有中文 TS/QM 覆盖新文案。
13. **effect stack / mask 闭环**：Core 参数/范围/身份/存在规则与 JSON round-trip；editing 单事务/零副作用/Undo/Redo/dirty/no-op；move/trim/split/detach/copy 的身份与内容规则；Crop/Blur/Sharpen 的可观察像素、顺序真实改变结果、Rectangle/Ellipse/feather/invert 边界；Reset Effect/Reset Mask/Delete Mask/Delete Effect 的独立语义；bypass 不改 Project/Export；正式 Workspace 真实控件、Save/Reopen、多标签；Preview 与 Export 共享同一 effect 实现。
14. **blend mode 闭环**：四个 closed token 的 Core 构造/读取/写回与 unknown token typed 拒绝；editing 单事务、no-op、locked/stale/audio-only 零副作用；split/detach/residue/move/trim/slip/ripple/roll/slide 保留或清除；Program 有序层与 `VIDEO_LAYER_COMPOSITE` capability；Preview native 与 Export backend 的中间帧像素与共享 compositor 对齐且不是 Normal fallback；真实 Workspace 控件、锁定禁用、多选隐藏、Save/Reopen/Save As、i18n 与 Undo/Redo。
15. **放置默认与显式 frame-size 闭环**：源/画布显示尺寸的精确换算（display transform 先执行、PAR 只作用于
    显示轴、Canvas PAR 进入显示栅格）；`fit = min(...)` 与 `fill = max(...)` 的精确 `Fraction` 结果；placement
    默认在 Source 的四种 placement 与 Media Panel 两种入口得到同一构图、与插入同事务、一次 Undo/Redo；
    源显示尺寸缺失时的结构化拒绝与零副作用；rotation/Crop/镜像/动画下的显式 fit/fill 写入与拒绝矩阵
    （`FILL` 的验收判据是**画布四个角点都位于变换后的可见画面内**，含 30°/45° 等非直角旋转与 Crop 组合，
    不得只断言轴对齐外接框覆盖画布或只检查画面中央一行）；
    复制/粘贴、副本、既有工程、Canvas 修改与 Save/Reopen 不重算；真实 Workspace 控件值、画布构图框与真实
    Preview 像素；真实 PyAV Export 与 Preview 的同一构图（不是只断言 scale 数值）。
16. **水平镜像闭环**：`ClipTransform.mirror_horizontal` 的 Core 构造/布尔校验/规范化、codec 往返与省略默认值、editing 单事务/no-op/locked/stale/audio-only 零副作用、结构编辑与 split/copy 传播、Program capability 身份（同源两 Clip 仅镜像不同不得去重）、共享 compositor 的“effect stack → 镜像 → scale/rotation”顺序与 PAR/源 display 旋转组合、构图几何/命中/Crop 手柄/批量变换与数值提交保留镜像、真实 Preview 像素、真实 Export 像素、Reset 清除镜像与 Save/Reopen。

## 12. 反向检查

- Program/Preview/Export 都不再从 link 或“唯一 audio stream”推导层或贡献。
- 不存在 top-visible-only 与多层合成两条并行路线；多层切换是原子替换。
- 不存在第二份同义参数；不存在 monitor zoom / 编辑框像素进入 Project。
- monitor parameter draft 只有一份：closed 值类型集归 `movix.app.monitor_draft`，唯一 live 实例归每标签 `AVPreviewCoordinator`（§7.4）；不存在第二草稿状态、UI-only 持久结果，也不存在草稿进入 Project/history/dirty/revision/Save/Reopen/Recovery/Export 的路径；effect 草稿不会新增、删除、启用或重排 stack entry。
- 画布多选不存在第二选择真相或持久 group：选择仍只有 `SelectionSummary`，`CanvasSelectionProjection` 只是同一事实的视图；批量手势只经 `movix.app.batch_transform` 的映射产生既有 `SetClipTransformEdit`/`UpdateClipKeyframeEdit` 操作，不新增 writer、不改轨道层级、不自动建关键帧。
- `movix.media`/本地执行器不 import `movix.program`；执行器不遍历 Track/Clip。
- 不存在第二 compositor：Preview 与 Export 同批调用 `movix.media` 的同一共享 compositor；Export 只保留 decode/encode/mux。
- 不存在第二 effect 实现或第二套 mask 语义：Preview native executor 与 Export PyAV backend 都通过同一 CompositorLayer effect tuple 执行 crop/blur/sharpen；不得一端静态 skip 另一端执行。
- 不存在独立于共享 compositor 的第二套 blend 近似：Preview 与 Export 都调用同一编译实现；未知/缺失/错误类型/未来 blend token 在 Core、codec 与 native binding 结构化拒绝，不静默回退 Normal，也不只显示下层后报告成功。
- 不存在 mask 无法执行时退化为全画面效果的路径；未知/非法 mask 在 Core/codec 结构化拒绝，runtime 失败明确阻止受影响节目范围。
- monitor bypass 不存在于 Project、history、dirty、revision 或 Export；不存在用 disable 冒充 bypass 或反之。
- `src/`、API Map 不含未实现候选名称；Core effect 值、`SetClipBlendModeEdit`、`SetClipBlendModeCommandPayload`、既有 effect operation 与 `movix.media.encode_native_effect` 均由 package `__all__` 导出并有真实生产 consumer；API Map 同批更新。
- compositing 与视频 Element 的存在规则在 codec、Core 构造、editing、detach、placement 各路径一致，不产生孤儿字段。
- 旋转值不写入 `VideoStream.display_transform`，display transform 不写入 `ClipTransform`。
- 不存在用负 `scale`、源 display mirror 或 second writer 冒充水平镜像的路径；镜像只有一个持久字段 `ClipTransform.mirror_horizontal`，Preview/Export/几何/命中读取同一值，批量修饰与数值提交不静默清除它。
- 不存在第二 transition owner/writer、相邻 Clip 猜测配对、session-only 转场或 Preview/Export 各自计算进度。
- 不存在用“下层铺满 + 上层 opacity”近似 Cross Dissolve；组权重与纯色 Fade 由唯一共享 compositor 执行。

## 13. 实现接线清单与原子批次顺序（Historical initial compositing cutover）

> 本节记录首次 compositing 的原子切换顺序，已被当前 v0.8 与 transition 实现取代；
> 保留用于复审历史原子性，不作为新任务的允许文件清单或当前步骤。

以下为同一授权批次内的构建顺序；不得单独发布中间半态（半 v0.5/半 v0.6、半 top-visible/半多层、schema 已切但 consumer 未切）。Core 值对象与 `Clip` 字段、codec、全部 consumer 必须同批。

```text
A. Core 地基（与 B 同批提交）
   src/movix/core/_clip.py            ClipTransform/ClipCompositing 值、校验、Clip.compositing、_rebuild 传播
   src/movix/core/models.py / __init__.py  公共导出
   src/movix/core/_clip_edit.py       _rebuild/slip/split/residues 传播
   src/movix/core/_detach.py          含视频结果复制、无视频结果 None
   src/movix/core/_placement.py       placement 默认
   src/movix/core/_timeline_editor.py move/trim 重建路径传播
   src/movix/core/_project_snapshot.py  快照含 compositing

B. 格式切换
   src/movix/core/_clip_codec.py      compositing 编解码 + 存在规则
   src/movix/core/_project_codec.py   schema movix.project.v0.6；v0.5 拒绝
   src/movix/core/_project_document_fields.py / _project_document.py  signed rational helper
   src/movix/compiler/simple_plan.py  默认 compositing
   src/movix/app/project_storage.py / project_session.py  同批切 v0.6
   tests/fixtures、tests/vectors、examples、manual smoke 输入重建（用户工程不覆盖）

C. Editing / command
   src/movix/editing/*                SetClipTransformEdit/SetClipOpacityEdit + ProjectChangeSet
   src/movix/app/timeline_editing.py  Clip 重建传播
   src/movix/app/ 命令 id/payload、Router、effect executor、per-tab session
   src/movix/ui/qt/_workspace_command_interaction.py / _workspace_command_effect_executor.py

D. Program 语义切换
   src/movix/program/models.py        ProgramVideoLayer、Segment.video_layers、ProgramCapabilityKind
   src/movix/program/_element_evaluation.py  全层选择（替换 select_visible_video）
   src/movix/program/evaluation.py    层收集 + capability 产生规则
   src/movix/program/execution_window.py  有序层窗口与层样本 tuple
   tests/vectors/program_semantics/v0_1/*.json  多层向量

E. Preview 执行 + 共享 compositor 地基
   src/movix/media/__init__.py + _native.py   共享 compositor 公共纯值入口（真实 consumer：Preview + Export）
   native/movix_native/src/*                  单一编译 compositor：display transform + PAR 几何 + bilinear + 边缘 alpha + normal/multiply/screen/overlay 合成 + 单次舍入；NativeVideoExecutor 多层调用
   src/movix/app/_program_preview.py  多层 demand 投影
   src/movix/app/av_preview.py        帧身份/取消/latest-wins/资源预算/失败
   src/movix/ui/preview.py            PreviewFrameRequest/PreviewLayerRequest
   src/movix/ui/qt/_workspace_preview.py / preview_panel.py  呈现与构图框

F. Export
   src/movix/export/models.py / planning.py  video_layers + VideoRenderSource 参数
   src/movix/export/_pyav_backend.py         decode 后调用 movix.media 共享 compositor；保留 PyAV decode/encode/mux；移除 filtergraph 合成
   src/movix/export/preflight.py             VIDEO_CLIP_TRANSFORM/VIDEO_LAYER_COMPOSITE + format/colorspace evidence
   src/movix/preflight/*                     共享 evidence 子判定

G. UI 编辑入口
   src/movix/ui/qt/preview_panel.py 或新 inspector  构图框/手柄（session-only）+ 设置面板数值
   真实 semantic Driver 扩展

H. 删除旧路线
   v0.5 reader/writer、VIDEO_CANVAS_FIT、top-visible-only 选择、自动 fit 节目构图路径、旧向量
```

- `movix.media` 不得 import `movix.program`；`movix.export` 不得 import `movix.app` 或 `movix._native` 私有实现，只能经 `movix.media` 公共 API 调用共享 compositor；Qt 不成为节目真相。
- 不允许只有测试 consumer 的 foundation 进入 `src/`；每个新公共名称必须有真实生产 consumer 与 `__all__` 验证。
- 正式 Windows 人工 smoke 与 Preview 严格 present 门在实施批次后按 Architecture §10.8 标记 `DEFERRED`，不得据 offscreen 通过宣称完成。


## 时间线特效与转场覆盖条

用户结果：从库拖特效到视频 Clip 后，以该 Clip 上的覆盖条编辑生效区间；
从库拖转场到相邻 Clip 的剪切点后，以跨剪切点的覆盖条编辑位置和长度。
覆盖条不是新轨道或空间 EffectMask，也不移动所属 Clip。

- 长期 owner 不变：ClipEffect 属于 Clip；Transition 属于 Timeline。
  UI 只发布选中和范围手势，editing 单独写入 Project/history。
- ClipEffect.active_range 是可选 Clip-local 半开 TimeRange；None 表示整段
  Clip。显式范围必须非空且按序列帧对齐。用户移动/裁剪只能在所属 Clip 内。
  多个效果独立区间，仍按 stack 顺序求值。disabled 保留范围但不参与渲染。
  Clip 移动范围随行；head trim、split、overwrite 残片按内容原点重基，保留
  当前不可见区间以支持恢复裁剪；slip 不移动节目内的效果。
- Transition.offset_frames 为相对 alignment 的逐帧偏移；正值右移。
  pre = alignment_pre - offset_frames，post = duration_frames - pre。
  Cross Dissolve 必须始终包含原剪切点（0 <= pre <= duration），不自动改绑
  其他 Clip。句柄与当前源事实、精确采样每次提交重新准入；拒绝零副作用。
  一侧 Fade 保持边缘锚定，不允许 body move，只裁剪朝 Clip 内的一端。
- 复用既有 timed-rectangle 手势与过期相关性校验，阈值后显示草稿，release
  一次事务；Escape、切标签、revision 变化取消。点击选中相应 Inspector。
- 显示层级（2026-10-31 交付）：一张卡始终保留顶部 20 逻辑像素的名称带，
  效果条与转场块从其下方开始；转场块覆盖 Clip 主体直到卡底部 12 逻辑像素的
  自留手势带，因此 Clip 两端裁剪在任何时候都仍有可抓区域，而覆盖条不会伪装成
  独立媒体 Clip。复合 Clip（同时拥有 Video 与 Audio Element）的覆盖条止于
  65/35 分界的波形/音量带，音频带保持可交互。
- 转场块统一呈现（2026-11-03，参考录屏“叠化”块为唯一标准，三种 kind 共用）：
  浅色 seam wash（`text_primary` 约 14% 半透明，hover/选中 20%）让被覆盖画面带仍然可见，
  叠加**细密 45° 斜纹**（step 5 逻辑像素、深色条纹，亮画面上也能读），中央为**白色
  转场图标**（两个内向箭头 + 中间细竖线，带深色描边以保证亮/暗画面都可读），
  **选中时为白色圆角 2 像素描边**（hover 同样 2 像素，静息 1 像素次级描边）。
  描边是独立 item，不随 body 半透明一起变淡。块内不再重复转场名称：名称归 Inspector，
  Timeline 上的身份是图标。块覆盖 **Clip 的视频画面带**（名称带以下、复合 Clip 的
  65% 音频带以上），双片段转场跨剪切点、单侧 Fade 锚定各自合法边缘，位置与范围只由
  已接受时间事实决定。
  手柄只改变转场自身范围/时长，从不移动 Clip、改轨或改源窗口。
- 转场块标识（2026-11-02 交付）：块中心绘制一对向内箭头作为剪切点标识。
  名称在块宽 >= 44 逻辑像素时以独立深色 chip 显示，精确时长在块宽 >= 110
  且高度 >= 24 时显示在块内右上；两者都来自已接受值，几何不大于真实覆盖。
  块宽 < 30 时不降级为更宽的“够看”块，而是同一标识按更短臂长绘制；
  块宽 < 7 时只保留与真实宽度一致的窄块。`_qml_caption_cues` 只额外携带
  `durationLabel`（由 `_format_decimal_seconds_label` 从已接受 `Time` 得出），
  标识/名称/时长的显隐由绘制宽度决定，缩放不需要重新投影。
- 窄块命中（2026-11-02 交付，2026-11-03 修正边界语义）：绘制宽度小于 16 逻辑像素的
  timed rectangle 在**命中层**上以同一几何中心扩展到 16 逻辑像素，宽矩形也向两侧各外扩
  2 逻辑像素以覆盖可见的 4 像素抓手；绘制、候选范围、提交时长都不随之变宽。命中层
  只决定**可达性**：指针在绘制矩形之外时一律解析为最近一端的裁剪，因此可见边框、可见
  抓手与块外扩展区都不会变成主体移动；在绘制矩形内按两端各 8 逻辑像素的裁剪通道解析，
  且每端最宽不超过绘制宽度的三分之一，因此短块的可见中心始终是主体移动，宽矩形
  （>= 12 逻辑像素）两端仍恰为 4 逻辑像素。扩展仍以该矩形中心为界，通道外按下不命中、
  也不无限外溢。多个 timed rectangle 在低缩放下重叠时，**指针实际落在其绘制矩形内的
  那个**优先，其次取绘制中心最近的一个，迭代顺序只用于完全相等的并列。
  已证明的边界（25 fps、默认视口密度 0.0795）：1 s 转场实绘 7.95 逻辑像素，从实绘
  左/右边界（可见抓手中线）按下解析为对应端裁剪、从实绘中心按下解析为主体移动，拖动中
  有实时草稿、释放恰好一次事务、Undo 一步回退且宿主 Clip 不变；单侧 Fade 的自由边可裁剪、
  锚定边不移动、主体只选中；同一规则在短 caption cue 与短 Graphics 对象上复核；可见块
  不会被邻居的扩展通道抢走。扩展通道本身的可达性上下界另由 1 帧转场（实绘 1 逻辑像素）
  与 1 帧 caption cue 用例证明，那些用例不再被当作可见边框可拖的证据。选中本身不是编辑：
  几何、持久时长、history、dirty 与 revision 均不变。
- 从功能库拖转场时显示**候选覆盖**：候选范围由与提交完全相同的
  `_inspect_transition` 估算与提交默认时长/对齐推导，附带剪切点标记与
  In/Out + 时长反馈；锁定轨、无法估算的邻接/句柄不足显示显式拒绝态而不是
  可接受落点。媒体准入仍可能在此之后拒绝提交，候选不冒充准入证明。
  落点 Clip 的解析与候选、提交同源：共享切点（`A.end == B.start`）上两个 Clip
  都可能命中，单侧 Fade 只按**自身边缘**排名——Fade Out 按候选 `end` 距离
  （绑定出点 Clip，范围止于 `A.end`），Fade In 按候选 `start` 距离（绑定入点
  Clip，范围始于 `B.start`），因此不会因遍历顺序把 Fade Out 挂到 `B.end`；
  Cross Dissolve 保持既有切点解析（最近边缘，正中等距取出点侧）。
- 双击转场块聚焦唯一时长编辑器 `transitionInspectionDuration`，不新增第二个
  时长 owner。该帧值仍是唯一真实来源；Inspector 另有一行「Length」粗调滑杆
  与精确秒数文本（**编辑值即时同步，时间线覆盖在 Apply 提交后更新；不存在
  转场草稿/实时覆盖机制**），滑杆上限取同一次 `_inspect_transition` 估算出的可用余量，
  并与帧值双向同步（`_format_decimal_seconds_label` 同时供 Inspector 与
  Timeline 块使用，两者对同一 `Time` 显示同一文案）。超出上限的帧值仍按既有
  拒绝文案整条拒绝，不被滑杆静默钳制。
- 转场两种直接操作（2026-11-03 交付）：拖动块左右边缘改时长；拖动块主体移动合法位置。
  双片段转场的主体移动只改 `offset_frames`（受 `0 <= pre <= duration` 与相邻 Clip
  边界约束，不移动宿主 Clip）；单侧 Fade 的主体按下只选中、不 arm 手势（零事务、
  不改 `offset_frames`），其自由边仍可改时长，锚定边不可拖。拖手中显示实时草稿范围，
  释放一次事务，`Escape` 零副作用取消，一次 Undo 回退一步。
- 落点被拒绝时必须在库内给出**具体原因**（目标轨锁定／切点边缘无相邻片段／未落在
  任何视频片段上），不得只表现为“松手后什么都没发生”。
- 效果拖入只高亮指针下真实接收的 Video Clip；锁定轨以 error token 显示拒绝
  轮廓且不产生事务，离开/取消清除预览。Clip 自有特效条在真实画面之上保持
  62% 半透明并为名称加文字描边，好让缩略图仍然可读；普通/选中只在描边与
  主体亮度上区分，不改变区间。功能库的拖放反馈（指针 + 提示行）只镜像当前
  真实目标状态，手势结束、取消或拒绝后回到静息态。
- 预览与导出均由 Program 的同一时域选择结果消费，不设第二特效路线。
- 当前 Project JSON v0.13 的闭合 effect mapping 新增可选 active_range，
  transition mapping 新增可选 offset_frames（省略=0）。这两个省略值分别是
  整 Clip 与标准对齐的领域语义，不引入旧 schema reader、migration 或双 writer。

选择区间而非复制视频/独立效果轨：保持 Clip 归属、选中与删除语义，避免
跨轨合成的新 owner。若未来需求为跨多个 Clip 的全局效果，应另定义领域对象，
不能让本区间越过所属 Clip。转场以有界 offset 扩展已有 alignment，保留原
绑定及句柄代数；不以 UI 像素或 metadata 代替时间事实。
