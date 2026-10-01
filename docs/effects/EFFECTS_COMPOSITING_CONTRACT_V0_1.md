# Movix v2 Effects / Compositing Contract v0.1

## 1. 状态、owner 与授权边界

- 契约版本：`movix.effects-compositing.v0.1`。
- 状态：**待复审的设计草案**。首批新增静态 Clip Transform（原始尺寸、裁切和手动构图），原“Opacity-only”模型与完整画面逐字节断言不再是可直接实施的 Accepted 契约。以下既有 v0.6 字段仅覆盖 opacity/blend；Transform 精确参数、格式与规范化像素阶段尚待同批收口。owner/依赖边界保留，不表示代码、UI 或 Product 场景完成。
- 长期 owner：[Effects / Compositing 长期架构 §4](../architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md)。Persistent 模型归 `movix.core`；事务/history 归 `movix.editing`；节目语义归 `movix.program`；物理合成执行归 `movix.media` 本地执行边界与 Export 离线 backend；consumer policy 归 `movix.app` / `movix.export`。
- 直接产品锚点：[Effects R1h §8](../product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) `FXK-REQ-052`–`FXK-REQ-061`、`FXK-SC-011`，以及 `FXK-REQ-001`–`FXK-REQ-012`、`FXK-REQ-129`、`FXK-REQ-132`、`FXK-REQ-135`。
- 上位决定：[ADR-0004](../adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md)、[ADR-0008](../adr/0008-composite-clip-element-aggregate.md)、[ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md)、[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。
- 覆盖范围（修订目标）：首批为 **Clip-owned 静态 Transform + Opacity + Normal 多层视频合成完整闭环**。effect stack、mask、非 Normal blend、transition、keyframe 延后。以下旧 B 条目如称 Transform 不在首批或构图仍自动 fit，均以本增量为准；尚未确定的参数/格式不作为实施依据。

## 2. 首批目标、非目标与不变量

### 2.1 目标（用户可观察完整闭环）

1. 不同 Media Track 上重叠的视频 Clip，上层 Clip 降低 Clip Opacity 后，下层按 Track 顺序透出。
2. 用户通过**真实编辑入口**提交 opacity（及 blend）变更；一次明确提交只产生一个可撤销 history transaction。
3. Save/Reopen 完整恢复；Undo/Redo 精确恢复；dirty 与 saved baseline 一致；多标签隔离。
4. Preview 与 Export 对同一冻结 Project 使用相同层序、构图、覆盖率与合成语义；逐字节验收仅能在已定义相同颜色/取样的规范化像素阶段进行，完整画面等价尚待设计复审。

### 2.2 非目标

- effect stack、mask、Multiply/Screen/Overlay、transition、keyframe / animation、Color 校色、Titles、Audio 效果。
- 单 Clip 多视频 Element（ADR-0008 P1 = A 仍有效）。
- Track/Sequence master effect、节点式合成、插件/SDK。
- Inspector 具体控件布局与视觉（由 Desktop UI owner 定义）；本契约只要求存在真实、绑定 command 的编辑入口。

### 2.3 不变量

- Clip Opacity / blend mode 是 **Clip-owned** 持久节目意图；切换 Monitor、窗口、Track 可见性、Export preset 不得改写（`FXK-REQ-057`）。
- `Normal` 是明确、可重复的中性/默认语义；Clip Opacity 默认 1（`FXK-REQ-054`）。
- 同一 Clip 只有一份 Clip Opacity 与一个 blend mode；不得由 effect stack 或 Transform 提供第二份同义参数（`FXK-REQ-037`、`FXK-REQ-057`）。
- 层序由 Track 顺序（`timeline.tracks` 规范 tuple，bottom-to-top）+ Element 顺序决定；Effects 不引入第二层序 owner（`FXK-REQ-052`、ADR-0008）。
- 未交付/未知 blend 值不得 fallback 到 Normal；不得冒充可靠结果（`FXK-REQ-056`）。
- 单层、Normal、opacity = 1 仍须通过当前画面回归，但新默认 1:1 / crop 与当前自动 fit 不同，不得宣称新旧全图逐像素等价。
- 所有持久值精确、可解释；不使用 float 工程真相（`FXK-REQ-006`）。

## 3. 持久模型与身份

### 3.1 Clip 合成参数（旧 B 字段，新增 Transform 待收口）

新增一个 **Clip-owned** 固定参数值对象（`ClipCompositing`），仅当 Clip 含视频 Element 时存在且必填：

```text
opacity:    Fraction，规范化（最简分式），0 <= opacity <= 1，默认 1
blend_mode: ClipBlendMode closed token，首批唯一合法值 normal
```

- 它不是 effect stack entry：不可添加、删除、disable、重排或重复（`FXK-REQ-037`）。
- 归属是 **Clip**，不是唯一视频 Element；P1 每 Clip 至多一个视频 Element，但持久 owner 固定为 Clip。未来多视频 Element 落地前须重新决定参数 owner。
- 身份：由 `clip.id` 唯一确定；Program 贡献身份仍为 `(track_id, clip_id, element_id)`（既有）。
- 合法值在 Core 构造/mutation 前校验；非法值结构化拒绝，不在 consumer 端钳制（`FXK-REQ-040`）。
- 当前旧 B 字段只定义合成参数；首批还需要每个视频 Clip 的唯一静态 Transform，其默认值必须表达经 source display transform/PAR 后原尺寸居中且不自动适配 Canvas。位置、缩放单位和精确范围、锚点、格式与非法值结果尚未定义，不得仅用本节的 `ClipCompositing` 作为完整首批模型。
- audio-only / subtitle-only Clip 不持有视频 Transform 或该合成参数对象。

### 3.2 后续身份骨架（仅归属，不在首批实现）

- transition：Timeline-owned 独立对象，稳定 ID + 精确 cut 引用（track_id、left_clip_id、right_clip_id）。
- effect entry：Clip-owned 有序集合，稳定 ID + 类型 + 参数 + `enabled`。
- mask：至多一个，owner 是关联 blur/sharpen entry。
- keyframe：Clip-owned，一个可动画参数，Clip-local 精确时间 + 值 + 插值。

以上名称与字段不是首批承诺，也不得在实现前进入 `src/` 或 API Map。

## 4. Project JSON 边界

- 基准格式：[Project JSON v0.5](../formats/PROJECT_JSON_V0_5.md) 的顶层 closed 字段集合、`assets`、expected baseline、locator/context、Track/Clip/Element 结构继续有效。
- 首批采用**单一新 schema** `movix.project.v0.6`（用户已确认方向）。按 [ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)：
  - 同批唯一 reader/writer；v0.5 `.movix` 结构化拒绝。
  - **不提供**兼容 reader、migration、fallback、双 writer 或 v0.5 并存字段。
  - 正式 fixture、example、smoke 输入同批重建；不得覆盖用户工程。
- v0.6 新增边界（仅 opacity/blend 编码候选；首批静态 Transform 的精确编码尚未定义，不得据此创建不完整的唯一 reader/writer）：
  - 含视频 Element 的 `items[]` Clip 增加必填 `compositing` 对象：`{ "opacity": {"numerator": n, "denominator": d}, "blend_mode": "normal" }`。
  - `opacity` 必须是最简分式且 `0 <= n <= d`、`d > 0`；`blend_mode` 是 closed token，首批只接受 `normal`。
  - reader 对缺失、多余、类型不符、非最简分式、越界 opacity、未知 `blend_mode` 一律以 `ProjectFormatError` 拒绝整个 document；不猜、不降级、不 fallback、不隐式默认。
- 反向：writer 只输出一份合成参数；不得输出归一化前的重复字段或 UI/session 派生值。

## 5. Editing、history、dirty 与 revision

- `movix.editing` 的静态 Transform/Opacity 编辑复用**同一** history engine 与 `ProjectChangeSet` 家族；不新建第二 history owner（[Unified History §18](../editing/PROJECT_UNIFIED_HISTORY_V0_1.md)）。Monitor 拖框与设置面板修改同一 Clip Transform；成功提交只产生一个 entry，拖动预演与取消不写 Project，stale 拒绝无副作用。Transform 命令字段与合法范围待复审，不得从视图像素推断 Project 单位。
- 一次明确的有效提交 = 一个可理解、可定位的 history entry + 恰好一次 revision 推进。
- **no-op**（提交值与当前值相同）：不产生 history entry、不推进 revision、不改变 dirty；命令结果必须表达为 **unchanged**，不得报告为“成功修改 Project 的事务”。
- 失败、取消、非法值、stale、locked/非法目标：Project、history cursor/branch、dirty、revision、selection、playhead 逐值不变（`FXK-REQ-122`、`FXK-REQ-137`）。
- Undo/Redo 精确恢复两类参数及 revision/dirty；Undo 回保存内容时 clean，离开时 dirty（`FXK-REQ-119`）。
- Save 不截断 history；Save/Reopen 完整恢复参数，不恢复 selection/bypass/frame/cache（`FXK-REQ-120`）。
- 多标签：每标签独立 Project、history、dirty、selection 与合成参数；切标签不改旧标签内容，迟到结果按 generation/correlation 丢弃（`FXK-REQ-123`–`FXK-REQ-125`）。

## 6. Program 语义

- `movix.program` 是层序、参数含义与固定处理顺序的唯一解释者；静态 Transform 须随同一 Program 贡献交给两端执行器。
- 每个 Program 时刻产生**有序视频层集合**（bottom-to-top）：顺序为 `(timeline.tracks 索引升序, elements 索引升序)`；最后一项是顶层。每项携带 identity、`timeline_range`、`source_range`、`conform` 与 Clip-local 静态 Transform / `opacity` / `blend_mode`。
- `ProgramSegment` 的单一 `video` 被有序视频层集合取代（实现批次在其 owner 内定名）；`ProgramContentKind` 的“有视频”判据改为“层集合非空”。
- segment 边界是 query 边界与所有层起止/层序变化的有序并集；相邻 segment 只在全部层 identity 与 affine source mapping 连续时合并。
- 固定处理顺序为 **effect stack → Transform → Opacity/blend**；首批执行静态 Transform 与最右段，stack 缺席为恒等。默认构图替换当前自动 fit。
- capability requirement：需要在复审时定义静态 Transform 和多层覆盖所需的 closed requirements 及缺失时的失败行为；旧候选 `VIDEO_LAYER_COMPOSITE` 仅覆盖多层/非中性 Opacity/Blend，不能遗漏单层移动或缩放的执行能力。每个 unique exact Video source 仍需 `VIDEO_DECODE_EXACT_STREAM`。

### 6.1 覆盖与合成（计算阶段待复审）

每层只在变换后实际覆盖的 Canvas 区域提供颜色与覆盖率。层外覆盖率为 0（包括源图像外、移出画布的部分），不得先将每层填黑至 Canvas 再合成。只在所有层都没有贡献时使用最终节目黑背景。默认 opacity = 1，不能在层内自动半透明。下面旧公式仅适用于**已规范化且每层完全覆盖目标像素**的 8-bit RGB 输入，不能定义边缘像素覆盖，也不能证明现有两条颜色/缩放管线完整画面逐字节相等；边缘规则与跨端比较阶段须复审后补足。

对按 bottom-to-top 排列的层 `L1..Ln`，每层有精确 opacity `o_i = p_i/q_i ∈ [0,1]`：

```text
A_0 = 0
A_i = A_{i-1} * (1 - o_i) + C_i * o_i      # 逐通道，精确有理数累加
out = floor(A_n + 1/2)                      # 逐通道单次四舍五入，clamp 到 [0,255]
```

- `C_i` 是该层在该像素的 8-bit 通道值；`normal` 的 blend 结果取上层值（source-over）。
- 只在最终写入 8-bit 输出时舍入一次；中间一律精确有理数，禁用 float 中间值。
- 黑背景参与为 `A_0 = 0`；无层覆盖的像素为黑。
- 该公式只约束相同规范化输入的内部合成计算；Preview bilinear RGB24 与 Export bicubic/BT.709 limited 的当前物理输出不能据此声明最终逐字节等价。

### 6.2 Program Owner 交接（实现批必须执行）

[Program §8.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 已声明 opacity/blend 必须在同一 program owner 内扩展；[Program §28.3](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) 的“窗口视频互不重叠”必须由 Program Contract owner 在原 section 内原子替换为“区间内有序层栈”，并同批替换 DTO、语言向量与全部 consumer。不得并存 top-visible-only 与多层两条产品路线、兼容字段或 fallback。

## 7. Preview 执行

- 执行窗口从“互不重叠的视频时间序列”扩展为“按区间划分的有序层栈”：每段携带自底向上的层，每层含 identity、source_range、静态 Transform、opacity、blend。
- 本地执行器在 Core display transform 后按持久静态 Transform 布置与取样素材（默认原始显示尺寸居中，大于 Canvas 裁切）；仅在素材实际覆盖区域按 §6.1 参与合成，最终无层覆盖处填黑。具体取样与边界像素规则待收口。
- 执行器只消费调用方传入的 Program 纯值；不 import `movix.program`、不遍历 Track/Clip、不重算层序/参数（见 [Architecture §4](../architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md)）。
- Qt 只桥接 `QImage` 与呈现区，不重做 transform/fit/compositing。
- 未提交草稿不改变 Program；stale/generation 旧结果不覆盖新 revision；失败不产生“无效果成功”画面（`FXK-REQ-130`、`FXK-REQ-131`）。
- 严格物理 present 门按 [ADR-0011](../adr/0011-independent-contribution-program-preview-engine.md) 仍 `Deferred`；本契约不据此宣称已验收。

## 8. Export 消费

- Export 从同一 `ProgramEvaluationSuccess` 构建离线 plan；`RenderSegment` 的视频从单一 source 扩展为有序层集合，携带与 Preview 相同的层序与参数。
- 离线 backend 对实际覆盖像素按 §6.1 的规范化合成约束执行，再编码；部分覆盖像素的取样/舍入阶段尚待复审。不得重新选层、顺序或参数，不得删除已启用能力后继续（`FXK-REQ-132`）。
- 离线 backend 缺少复审后确定的 Transform/合成能力 evidence 时 preflight `BLOCKED`，不生成语义错误的“成功”文件。
- frozen job 只消费启动时冻结的 Project / 媒体 revision / 节目设置 / 合成意图；后续编辑、Undo/Redo、Save、切标签不改 active job（`FXK-REQ-135`、`FXK-REQ-136`）。
- 首批物理合成为 [Architecture §7](../architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md) 的限时 realtime/offline executor 分工；§7.4 退出条件触发时必须切换到共享本地执行器并删除重复实现。

## 9. 真实编辑入口与 command/history 路径

首批必须包含用户可提交的真实入口，禁止占位按钮或 session-only 假设置：

```text
用户操作（Program Monitor 越界构图框 / 设置面板 / Inspector）
   -> intent（WorkspaceCommandInvocation）
   -> Clip Transform 或 Opacity command（movix.app）
   -> Clip-owned mutation（movix.editing）
   -> 唯一 history engine / ProjectSession transaction
   -> Project revision / dirty / Preview 重新观察 / Export 新计划
```

- 控件必须绑定真实 command 与当前 Project revision；未提交草稿只存在于 UI，不写 Project。
- 控件发现 stale（标签/Sequence/Clip/revision 变化）时丢弃草稿并按既有规则刷新，不提交。
- 具体控件类型与布局由 Desktop UI owner 定义；本契约只要求入口真实、可提交、可撤销且不是 Effect stack 的假按钮。

## 10. 用户可见结果矩阵

| 情况 | Project | history / dirty | Program | 新 Export |
| --- | --- | --- | --- | --- |
| 有效提交并改变值 | 成功后改变 | 一个事务 / dirty 按 baseline | fresh 多层合成 | 使用新结果 |
| no-op（提交值 = 当前值） | 不变 | 不产生 entry、不推进 revision、dirty 不变；结果为 unchanged | 不变 | 不变 |
| 非法 opacity 草稿提交被拒绝 | 不变（草稿不写入） | 不变 | **当前合法 Project 继续按原值正常 Preview** | **当前合法 Project 继续可正常 Export** |
| 未支持/未知 blend 草稿提交被拒绝 | 不变（草稿不写入） | 不变 | 当前合法 Project 继续正常 Preview | 当前合法 Project 继续可正常 Export |
| 持久文件含未支持/未知 blend（旧版本打开新工程） | document 被 typed 拒绝 | 不建立 session/history | 不进入求值 | 不进入 plan |
| 上游合成层 media missing/changed | 声明保留、不变 | 不变 | 受影响层/范围标错，不用旧 frame 或下层冒充成功 | preflight 阻止受影响输出 |
| stale revision / 取消 / 迟到结果 | 不变 | 不变 | 丢弃旧结果，不回退 Project | active job 不受影响 |
| 执行失败（decode/composite） | 不变 | 不变 | 稳定错误 + 可定位层/范围，无“无效果成功” | 阻止新任务 |
| active Export 后继续编辑 | 当前 Project 改变 | 正常记录 | 当前 Project fresh 结果 | active job 仍用冻结输入 |
| 单层 Normal opacity = 1 | 不变（若本来就是） | unchanged | 按新默认原尺寸/裁切构图 | 同一构图语义；不以旧自动 fit 作逐像素 oracle |

要点：**草稿被拒绝不会使当前合法的 Project 或 Export 变为受阻**；只有 document 本身含非法/未支持持久值时，才在 reader 或 preflight 阶段阻止。**no-op 不是一次成功改变 Project 的事务**。

## 11. 关键验收

1. **Core 合法性**：opacity 精确范围/最简表示、blend closed token、缺失/未知/类型错误 typed 拒绝；no-op 无变化。
2. **JSON round-trip**：v0.6 参数编码/解码逐值不变；writer 不含重复参数；v0.5 结构化拒绝。
3. **editing/history**：单 entry、revision、Undo/Redo、no-op unchanged、stale、失败不入历史；dirty 与 saved baseline 一致。
4. **Save/Reopen**：参数完整恢复；selection/frame/cache 不伪装恢复。
5. **真实编辑入口**：UI 控件经真实 intent→command→transaction 路径提交；草稿不写 Project；stale 丢弃。
6. **Preview 消费**：新 revision 重新合成、无 stale 覆盖；单层中性输入按新默认原尺寸/裁切构图，不能使用旧自动 fit hard-cut 作逐像素 oracle。
7. **Export frozen + preflight**：冻结快照；缺能力阻止；非法/未支持 typed 失败；草稿拒绝不影响当前合法 Export。
8. **跨端一致性**：先确定相同规范化颜色/取样阶段，验证层外无覆盖、默认原尺寸、超界裁切、手动等比缩放、层序及合成计算；完整画面逐字节验收不能仅凭旧公式宣称通过。
9. **多标签隔离**：切标签/关闭/迟到结果互不影响。

## 12. 反向检查

- Program/Preview/Export 都不再从 `AVClipLink`、link 或“唯一 audio stream”推导层或贡献。
- 不存在 top-visible-only 与多层合成两条并行路线；多层切换是原子替换。
- 不存在 session-only / UI-only 的 opacity 或 blend；不存在第二份同义参数。
- `movix.media`/本地执行器不 import `movix.program`；执行器不遍历 Track/Clip。
- 不存在永久双 compositor：per-backend 实现受 [Architecture §7.4](../architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md) 退出条件约束。
- `src/`、API Map 在实现前不含未实现候选名称；本契约不新增公共 API。
