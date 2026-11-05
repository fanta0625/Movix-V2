# Movix v2 Color Management Contract v0.1

## 1. 状态、owner 与边界

- 契约版本：movix.color.v0.1。
- 状态：**Accepted；第一代 SDR / BT.709 基础色彩管理、单 Clip 静态基础校色、Reset / 仅监看 Bypass、三种 Program scopes 与受控创意 3D LUT 已接线**。Core 持久值、v0.10 codec、统一 history、Media 颜色事实与归一化、Program 层语义与 capability、Preview/Export 共享 compositor、正式 Workspace 控件、中文 TS/QM 与自动验收同批完成。Accepted 本身不表示完整 Color 产品或发布验收完成；HDR、广色域、input/display LUT、曲线、色轮、节点、二级校色、校色 Mask、跟踪与关键帧仍不在本代范围（创意 3D LUT 见 §12）。
- 长期 owner：
  - 持久值（Clip 校色、输入解释、Program 颜色目标）归 movix.core；
  - 原始物理颜色事实、支持集合判定、白平衡/校色 kernel、归一化事实与 scopes 测量归 movix.media；
  - 层序、处理顺序与 capability prerequisite 归 movix.program；
  - 事务/history/dirty 归 movix.editing；
  - Preview/Export consumer policy 分别归 movix.app / movix.export；
  - 唯一物理像素执行仍为 native 共享 compositor；Qt 只呈现与发出 intent。
- 直接产品锚点：docs/product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md COLR-REQ-011–COLR-REQ-098、COLR-SC-001–COLR-SC-027。
- 上位决定：ADR-0004、ADR-0008、ADR-0009、ADR-0011、ADR-0006。
- 本契约不拥有：Effects/Compositing 的层序、Transform、Opacity、blend、effect stack、mask 与 transition（见 EFFECTS_COMPOSITING_CONTRACT_V0_1）；Export 的 codec/profile/文件发布（见 EXPORT_BACKEND_V0_1）。

## 2. 真相分类

| 概念 | owner | 持久 | history/dirty | 说明 |
| --- | --- | --- | --- | --- |
| 物理颜色 observation | movix.media | 否 | 否 | primaries/transfer/matrix/range/bit depth 的 fresh 报告；绑定文件 size + modified time |
| 输入颜色解释 | movix.core（Sequence 内的 VideoColorInterpretation） | 是 | 是 | 每 Asset/Stream 至多一个；记录 token、origin、confirmed fields 与媒体 revision 指纹 |
| Program 颜色目标 | movix.core（ProgramSettings.color_intent） | 是 | 是 | 第一代只有一种合法值 |
| Clip 静态校色 | movix.core（Clip.color） | 是 | 是 | 含视频 Element 的 Clip 必有；无视频必无 |
| Bypass | per-tab session | 否 | 否 | 只影响 Program Preview demand |
| scope 结果 | per-tab runtime | 否 | 否 | 可丢弃；由当前 fresh Program 画布重新测量 |

原始 observation 不是 Project truth，也不能代替解释；解释不能由 UI/renderer/cache 反写。Project 快照、dirty、Undo/Redo、Save/Reopen 必须覆盖解释与校色。

## 3. 持久值

### 3.1 ClipColorAdjustments

    exposure_stops:     Fraction，[-5, 5]，中性 0
    contrast:           Fraction，[0, 2]，中性 1
    temperature_kelvin: Fraction，[2000, 10000]，中性 6500（D65）
    tint:               Fraction，[-100, 100]，中性 0
    saturation:         Fraction，[0, 2]，中性 1

- 全部为精确 Fraction；拒绝 float、bool、NaN/Inf 与越界。校验在 Core 构造时完成，Preview/Export 不得各自钳制。
- 值放在 Clip 上而不是 effect stack：它不是 crop/blur/sharpen entry，不可添加、删除、disable、重排或重复；不存在第二份同义参数。
- 存在规则：含至少一个视频 Element 的 Clip 必有 color（省略时规范化为中性）；无视频 Element 的 Clip 必须没有。split/residue/detach 中含视频结果复制原值，无视频结果为 None；placement/insert/overwrite/append/compiler 新 Clip 使用中性值。

### 3.2 VideoColorInterpretation

    asset_id, stream_id: EntityId
    primaries:   bt709
    transfer:    bt709
    matrix:      bt709
    range:       limited | full
    origin:      derived | confirmed
    confirmed_fields: (primaries | transfer | matrix | range)*
    source_size_bytes:      non-negative int
    source_modified_time_ns: non-negative int

- 每个 (asset_id, stream_id) 至多一个；目标必须是当前 Project 中存在的 video Stream。
- derived 解释必须没有 confirmed_fields；confirmed 解释必须至少列出用户确认的缺失字段。
- range 的 closed token 空间含 limited 与 full，但第一代支持集合只有 limited；full 事实被分类为 UNSUPPORTED，UI 不提供创建 full 解释的入口。持久模型保留该 token 只为如实表达观测与拒绝，不代表已支持。
- 解释随其 Stream 一起失效：媒体 revision 指纹或观测 token 不再匹配时状态为 stale，不能继续作为可靠结果。
- 解释属于 Sequence：换标签/换 Project 不共享；Save/Reopen 恢复；任何修改是统一 history 的一个事务。

### 3.3 ProgramColorIntent

    primaries: bt709
    transfer:  bt709
    matrix:    bt709
    output_range: limited

第一代只有这一种合法目标：Core 构造拒绝 output_range=full，其他三个 token 也只有 bt709 一个值。它随 ProgramSettings 保存重开；Preview 与 Export 读取同一值，不各自选择默认值。

## 4. 输入颜色事实与支持集合

### 4.1 观测字段

movix.media 通过 PyAV 读取绑定 video Stream 的 codec/container 值与首帧值，并逐字段分类：

| 状态 | 含义 |
| --- | --- |
| TARGET | 有一个可识别值（container 与首帧一致，或只有一侧声明） |
| UNSPECIFIED | container 与首帧都没有声明（raw 0 或 2） |
| CONFLICTING | container 与首帧都声明但值不同 |

总体状态：

- COMPLETE_SUPPORTED：四个字段均 TARGET，且全部在支持集合内；
- MISSING：没有冲突/不支持，但至少一个字段 UNSPECIFIED；
- CONFLICTING：任一字段 CONFLICTING；
- UNSUPPORTED：任一已声明字段超出第一代支持集合（含 bit depth > 8 与非 BT.709 primaries/transfer/matrix，以及 full range）；
- UNKNOWN：无法形成可用分类（当前实现把无法打开/解码的 observation 作为 typed MediaError，而不是伪造 UNKNOWN）。

第一代支持集合：8-bit、4:2:0 或 4:4:4 等可解码 8-bit YUV、primaries=bt709、transfer=bt709、matrix=bt709、range=limited。full range 与任何 HDR/广色域信号明确为 UNSUPPORTED。

### 4.2 readiness

resolve_color_readiness(facts, interpretation)：

- CONFLICTING → CONFLICT_BLOCKED；
- UNSUPPORTED → UNSUPPORTED_BLOCKED；
- UNKNOWN → UNKNOWN_BLOCKED；
- 有解释但与当前 facts/revision 不匹配 → STALE；
- 有匹配解释 → READY，decode 使用解释中的 matrix/range；
- 无解释且 COMPLETE_SUPPORTED → READY，调用方可据此派生并持久化 derived 解释；
- 无解释且 MISSING，但满足 §4.3 的默认解释条件 → READY，`assumed_fields` 记录被默认解释补齐的字段；
- 有解释且 facts 仍有 MISSING 时，只有 `origin=confirmed` 且 `confirmed_fields` 完整覆盖当前每个 missing 字段才 READY；`origin=confirmed` 未覆盖的字段同样由 §4.3 的默认解释补齐并记入 `assumed_fields`；DERIVED 解释不授权任何缺失字段；
- 其余 MISSING 情形（不满足 §4.3 条件）→ CONFIRMATION_REQUIRED。

完整受支持 metadata 不要求用户确认。

### 4.3 缺失 metadata 的受支持默认解释（2026-11-05 交付）

产品结论：普通受支持 SDR 素材导入后必须可预览、可编辑，不得因为文件未声明 primaries/
transfer/matrix 而要求用户先手动进入调色确认。为此本代把“解码归一化本来就执行的 BT.709
limited”提升为**显式、可追溯的默认解释**，而不是隐式 fallback。

- 适用条件（三条同时满足，缺一不可）：观测总体状态为 MISSING（无 conflict、无 unsupported）；
  `bit_depth == 8`；coded 栅格在任一方向上满足 ≥1280×720（横竖互换均可）。条件与 Export
  `STANDARD_H264_SDR_V2` 的 `assume_unspecified_hd_bt709_limited` 政策逐条相同。
- 不适用时保持原语义：`CONFIRMATION_REQUIRED`，用户仍可显式确认；SD 素材、10-bit/广色域/HDR、
  full range、observed conflict 一律不被静默当作普通 SDR。
- 事实与解释分离：`AssetObservedMedia.video_color[].facts` 仍如实报告 `MISSING`，默认解释只体现
  在 `ColorReadiness`（`assumed_fields`、`uses_default_assumption`、`matrix=BT709`、
  `range=LIMITED`）与 Export 的结构化 assumption 中。默认解释不写入 Project：
  `Sequence.color_interpretations` 不因素材缺失 metadata 而被自动填充，因此不产生隐含的
  history/dirty/revision 变化；用户显式确认的 `origin=confirmed` 解释优先，并覆盖默认解释。
- 可追溯性：Preview/Workspace 状态文案显示“对媒体未声明的字段采用 BT.709（有限范围）默认
  解释（字段列表）”；Export 把同一决定写入 `ExportReceipt.color_assumptions`
  （`code=assumed_bt709_limited`、`assumed_fields`、Asset/Stream 身份与栅格）。两条消费者读同一
  `movix.media` 政策，不得各自定义默认值。
- 归一化不变：§6 的 BT.709 limited 归一化本来就是 Preview/Export 唯一实现，本节只是把该事实
  变成可报告、可审计的决定。

正式 Program Preview 与 Export 共用同一 admission：消费单次 `MediaObservationOwner` batch 的 fresh color facts，逐 Video source 匹配 exact Asset/Stream、container binding（index/format id）和媒体 revision，再调用上面的 readiness。任何 `CONFIRMATION_REQUIRED`、`CONFLICT_BLOCKED`、`UNSUPPORTED_BLOCKED`、`UNKNOWN_BLOCKED`、`STALE` 或 binding mismatch 都以 typed blocked 结果拒绝，不产生 fresh Program 帧或 scopes；Export 不启动 job。profile 的 `source_color_policy`、receipt assumption 或 native/swscale 默认值都不能绕过该门；唯一例外是 §4.3 定义的唯一默认解释，它由 `movix.media` 政策产生并被两个消费者共同读取。

“Check Input Color”显式观测：COMPLETE_SUPPORTED 派生并持久化 derived 解释；MISSING 只显示确认入口，用户点击“Confirm BT.709 (limited)”才形成 `origin=confirmed`、带 `confirmed_fields` 和媒体 revision 指纹的持久解释。确认只解决 missing 字段；已有 CONFLICTING/UNSUPPORTED/UNKNOWN、旧 revision 或 binding 变化不能由确认覆盖。解释在实际消费前必须与 fresh facts 重新比对；媒体 revision 或绑定变化后，旧 Preview 帧、旧 scopes 和迟到结果失效并重新阻塞。

Source Monitor 若继续显示受限源，必须持续显示“restricted view / not a color-admitted Program output”警告并附带当前 readiness 原因；它不得冒充可靠 Program 输出，也不得启用 Program scopes 或校色。

## 5. 唯一处理顺序

对每个视频层（bottom-to-top）：

    decode
      -> source color normalization（BT.709 limited -> full-range RGB24）
      -> Clip basic grade
      -> effect stack（crop/blur/sharpen + mask）
      -> Clip Transform
      -> Opacity / blend
      -> canvas coverage / 最终一次 8-bit round_half_up
      -> Preview RGB24/QImage 或 Export BT.709 limited 编码

- 归一化与 grade 均在共享 native compositor 内、在源显示栅格上执行；Preview 与 Export 调用同一编译实现。
- grade 在 effect stack 之前：crop 的 alpha、blur/sharpen 与 mask 都读取已校色的 RGB；几何与 alpha 不受 grade 影响。
- 输出编码仍为 BT.709 limited；文件 primaries/transfer/matrix/range 必须实际写入并验证。

## 6. 解码归一化

- Preview：native 解码 session 对 swscale 显式设置 BT.709 系数与 limited source range，输出 tight RGB24（full-range 0..255）。不依赖 swscale 的分辨率启发式。
- Export：PyAV 解码后用显式 colorspace 配置（iall=bt709、irange=tv）转换到 RGB24；随后调用同一 compositor。
- 两条路径都以“同一语义”为目标；由于编码/色彩转换实现不同，允许有界的、逐通道的差异，但不得一端静默 bypass 或使用不同 matrix/range。
- 缺失事实不产生新的隐式 matrix：使用 §4.2 的已确认解释或 §4.3 的唯一默认解释；两者都不适用时 Program/Export 阻塞。

## 7. 基础校色公式

所有运算在 BT.709 线性光中完成，使用确定性 IEEE-754 double；持久参数保持精确有理数。

1. 解码值 e = code/255（full range），线性化：
   - e < 0.081：L = e / 4.5；
   - 否则：L = ((e + 0.099) / 1.099)^(1/0.45)。
2. 白平衡 channel gains：
   - 目标白点由 Kelvin 温度经 Kim et al. (2002) CCT→xy 近似（文档有效范围 1667–25000 K），再按 tint 在 CIE 1960 uv 的 v 轴偏移 tint/100 × 0.02；
   - 目标白点转换为 BT.709 线性 RGB；gains = ref(6500 K) / target，再按 BT.709 亮度归一化；
   - 6500 K / tint 0 精确得到 (1, 1, 1)；较低温度冷却画面，较高温度加暖，正 tint 偏洋红。
3. L_c = L × gain_c × 2^exposure_stops。
4. 对比度：L_c = 0.18 × (L_c / 0.18)^contrast，负值截为 0；contrast=1 为恒等。
5. 饱和度：Y = 0.2126 R + 0.7152 G + 0.0722 B；L_c = Y + (L_c − Y) × saturation。
6. 编码：L ≤ 0 → 0；L < 0.018 → 4.5 L；否则 1.099 L^0.45 − 0.099；最后 round half up 到 8-bit。
7. 中性参数不携带 kernel：compositor 走原路径，逐字节保持既有结果。任一参数非中性时整组公式按上述顺序执行一次。

不做 tone mapping、LUT、隐藏自动白平衡、肤色保护或选择性颜色。

## 8. scopes

- 三种：luma waveform、RGB parade、vectorscope。只测量当前 fresh Program canvas 的 RGB24（合成、grade 之后，任何 monitor overlay 之前）。
- 输入是 Preview 实际显示的 canvas image；UI 文本、构图框、mask 轮廓、safe area、错误文字与 scope 自身不进入测量。
- luma 使用 BT.709 非线性能量权重 0.2126/0.7152/0.0722，code value 0..255。
- waveform：列为 Program 水平位置（256 列），行为 luma code（255 顶部、0 底部）；RGB parade：R/G/B 三个 256 列面板；vectorscope：BT.709 Cb/Cr，中性点 (127.5, 127.5)，+Cr 向右、+Cb 向上。
- 返回 256×256 / 768×256 的覆盖网格（自动增益、平方根映射用于显示）与精确 256-bin luma histogram。数值断言使用 histogram 与网格 bin 位置，不使用显示强度。
- 每次请求携带 tab、generation、Program time、bypass 与画布身份；新帧/seek/切标签/关闭使旧 generation 结果失效；result 只在该 generation 仍为 current 时显示。隐藏 panel 停止调度并清空；最多一个 in-flight 任务加一个 pending 帧，generation 失效即丢弃其结果（逻辑取消），资源有界。
- Bypass 开启时 scopes 测量当前可见的 bypass 画面，并标识 Bypass view；Export 永不受影响。
- scope 失败只影响该测量：不写 Project、不改变 grade、不阻止结构编辑、不把失败显示为当前读数。

## 9. Preview / Export 一致性与冻结

- Program 是唯一语义解释者；Preview 与 Export 均消费同一 ProgramVideoLayer.color 与共享 compositor。
- Export 在启动时冻结 Project、Program intent、转场/effect/compositing 与 Clip color；启动后的修改、Reset、Bypass、Undo、Save 或切标签不改变该 job。
- 输出文件必须实际声明 BT.709 primaries/transfer/matrix 与 limited range；验证文件 header，不只断言 ExportPlan 字段。
- Preview 与 Export 任一端不能执行时明确阻塞（capability/preflight typed failure），不得单端静默跳过颜色处理。

## 10. 生命周期与错误

- 解释/校色提交：一个明确用户动作 = 一个统一 history entry；no-op 不造 entry、不推进 revision、不 dirty。
- locked、stale、取消、失败、迟到结果：Project、history cursor、dirty、revision、selection、playhead 逐值不变。
- 媒体 revision/observation 改变：旧解释 stale；受影响 Clip 的 grade、Preview、scopes 与新的 Export 不得继续使用旧解释；active Export 保持冻结。
- split/detach/move/trim/slip/ripple/roll/slide 保留正确内容；overwrite residue、copy/duplicate、delete/Undo 按 §3.1 传播。
- Bypass 不进入 Project/history/dirty/revision/Export；切 Clip、切标签、删除目标或关闭标签清理。
- 每个标签独立解释、校色、bypass、scope 与错误；迟到结果按 generation/tab 丢弃。

## 11. 关键验收

1. Core 参数、默认值、范围、closed token、codec round-trip 与结构编辑传播；
2. observation 的 complete/missing/conflicting/unsupported/revision 与 readiness；
3. 已知 vector 的归一化/白平衡/校色结果（独立 oracle）；
4. 中性参数逐字节保持、Reset/no-op、Bypass 不影响 Export；
5. Rust grade/scopes 算法与边界；
6. 三种 scopes 的黑/白/灰/RGB 原色数值与方向；
7. 统一事务、Undo/Redo、dirty、locked/stale/cancel 零副作用；
8. Program capability 与 Preview/Export 真实生产接线；
9. 真实 Preview 与真实 Export 中间帧像素，以及输出文件实际颜色 metadata；
10. 真实 Workspace 控件完成 Check/Confirm/Grade/Reset/Bypass/Save/Reopen 与 scopes 的完整流程；
11. scopes 排除 overlay、seek 后 stale 丢弃、切标签隔离与关闭/取消释放；
12. fixture generator、语言向量、公共导入面与依赖边；
13. fresh facts admission：conflict、unsupported、unknown、stale、binding mismatch 与“missing 但不在 §4.3 默认解释条件内”在 Preview 与 Export 均阻塞；Confirm 只解决 missing；Source Monitor 持续受限警告；active Export 的冻结解释不被后续修改影响。
14. §4.3 默认解释：`tests/media/test_input_color.py`（HD 门槛、横竖、10-bit、conflict/HDR 拒绝、部分确认只补剩余字段、事实仍为 MISSING、不写 Project）、`tests/preflight/test_color_admission.py`（HD missing 直接 ready；conflict/HDR 仍 blocked）、`tests/export/test_color_source_policy.py`（V1 严格 / V2 记录 assumed_fields、SD 与深色域拒绝）、`tests/export/test_pyav_export_backend.py`（真实 720p 未标记素材导出写入 `ExportReceipt.color_assumptions`，且 Project 保持无解释）。

## 12. 受控 LUT 滤镜（`COLR-UC-001`，2026-10-28 交付）

P2 首个受控增量：Clip-owned 创意 3D LUT。它不是 input LUT、不是 display LUT、不是输入解释，也不宣称 HDR 或广色域支持（`OPEN-037` 的 P0/P1 禁止 LUT 入口限定保持；本代只开放 SDR / BT.709 创意用途）。

### 12.1 持久值

    ClipCreativeLut
      lut_id:    "sha256:" + 64 位小写十六进制（被应用文件的精确字节摘要）
      name:      应用时捕获的显示标签（仅展示，从不参与解析）
      size:      声明并复验的 3D 网格边长，2..65
      intensity: 精确 Fraction，[0, 1]

- 归属：`movix.core.Clip.lut`，**至多一个**；不是 effect stack entry，不可添加、重排、重复或 disable。
- 存在规则：含视频 Element 的 Clip 可携带；无视频 Element 的 Clip 必须为 `None`。split/trim/slip/move/detach/duplicate 在有视频时原样保留，无视频时丢弃；placement/insert/overwrite/append/compiler 新 Clip 为 `None`。
- `intensity = 0` 是文档化的恒等值（见 §12.5）。

### 12.2 资源格式与解析（`movix.media`）

首批只接受受控 Adobe `.cube` **3D** 子集：

| 规则 | 闭合决定 |
| --- | --- |
| 编码 | UTF-8（可带 BOM），`#` 注释与空行忽略 |
| 类型 | 只接受 `LUT_3D_SIZE`；`LUT_1D_SIZE`、`LUT_1D_INPUT_RANGE` 或任何 shaper 形式 = `lut_unsupported_format` |
| 网格 | 2..65；越界 = `lut_unsupported_format` |
| 域 | 省略或恰为 `DOMAIN_MIN 0 0 0` / `DOMAIN_MAX 1 1 1`；其他 = `lut_unsupported_format` |
| 数据 | 恰好 `size³` 行、每行 3 个有限数值且落在 `[0, 1]`；行数/宽度/非数值/NaN/越界 = `lut_corrupt` |
| 其他关键字 | `lut_unsupported_format` |
| 体积 | 超过 8 MiB = `lut_file_too_large` |

- 插值：**三线性**，在归一化编码域（0..1 的 8-bit 值）内，`.cube` 顺序（红色索引最快）。
- 尺寸/域/行数不做猜测或重采样：不支持的 LUT 明确失败，绝不近似。
- 内容身份：`lut_id = "sha256:" + sha256(文件精确字节)`。名称、路径、mtime 都不是身份。

### 12.3 处理顺序

    decode
      -> source color normalization
      -> Clip basic grade
      -> **creative LUT（本层）**
      -> effect stack（crop/blur/sharpen + mask）
      -> Clip Transform（含镜像）
      -> Opacity / blend
      -> canvas coverage / 最终一次 8-bit round_half_up

- 与基础校色的顺序固定为“先校色、后创意 LUT”：LUT 读取已校色的归一化 8-bit 栅格；基础校色中性时该栅格就是解码归一化结果。
- LUT 只改 RGB，不改 alpha、几何或 mask 语义；因此 Crop/Mask/Blur 读取的是已应用 LUT 的像素。
- Preview 与 Export 仍走唯一共享 compositor；不存在第二套 LUT 近似。

### 12.4 强度语义

- `intensity = 1`：完全使用三线性插值结果。
- `0 < intensity < 1`：`out = in + (lut(in) - in) × intensity`，逐通道在编码域内线性混合，最后一次性 `round half up`。
- `intensity = 0`：文档化恒等，**不携带 native kernel、不读取 LUT 内容**，逐字节保持 pre-LUT 栅格（与“中性校色不携带 kernel”一致）。

### 12.5 资源 identity、库与可移植性

- 唯一库 owner：`movix.media.LutLibrary`。根目录 = 随包发布的内置预设目录 + 每用户可写目录（`MOVIX_LUT_DIR` 覆盖，默认 `<LOCALAPPDATA>/Movix/luts`）。
- 索引按内容身份（digest）建立；显示名不参与解析。相同内容的多个文件只出现一次。
- 解析结果只有三种：`RESOLVED`（内容完全匹配）、`MISSING`（该内容不在库中）、`SIZE_MISMATCH`（内容边长与记录不符）。因为引用是内容寻址的，删除、替换、改写或损坏文件都表现为“该内容不可用”，**不存在“同名文件顶替”分支**。
- 新鲜度由每次查询自己保证：浏览与解析都会对照物理文件/目录状态，索引仅在文件与目录未变化时复用；消费者 admission 不需要先显式刷新库。唯一例外是已构建 Export plan 中冻结的网格（§12.6）。
- 可移植性：项目只记录 `lut_id`/`name`/`size`/`intensity`；目标机器只要库中存在同内容 LUT（内置预设总是存在）即可解析，不依赖绝对路径。缺失时明确阻塞，不静默换用其他 LUT，也不静默无滤镜输出。
- 导入：`LutLibrary.import_file` 先校验源文件，再以内容身份原子发布到可写目录；相同内容复用，不重复复制；无效文件整条拒绝且库不变。应用不删除任何库文件，Undo/Remove 只改工程引用。

### 12.6 失败政策与 admission

- 引用存在且 `intensity > 0` 时，Preview 与 Export 都必须先解析内容：`MISSING` / `SIZE_MISMATCH` 以 typed blocked 结果拒绝（`lut_missing` / `lut_size_mismatch`），不产生 Program 帧、不启动 Export job、不回落到无滤镜画面。
- 该门与颜色 readiness 门并列，位于共享 preflight（`movix.preflight`）；证据由消费者用自己的库解析 `Program` 层引用后提交，preflight 只做纯判定。
- 证据必须精确覆盖 Program 中带 LUT 的 Clip；缺证据按 `lut_missing` 阻塞。
- Export 在 plan 构建时把解析到的网格冻结进 plan；job 启动后文件变化不影响该 job。
- 库中无法解析的文件不出现在浏览列表；导入时以 typed 错误报告具体原因。

### 12.7 事务、UI 与作用域

- 应用、替换、调强度、恢复全强度、移除各是一次显式提交 = 一个统一 history entry；同值 no-op；锁轨、stale、无视频目标整条拒绝且零副作用。
- 浏览与预览不改工程：候选 LUT 经 PM-UC-001 的 session-only monitor draft（`MonitorVideoParameterDraft.lut`）进入 Preview，不进入 Project/history/dirty/revision/Save/Recovery/Export。
- 强度手势沿用同一草稿（编辑器单一提交边界），释放时一次事务；Escape 恢复已接受值。滑块操作期间独占 Escape（窗口级 Escape 快捷键让位于字段），取消后不因防抖计时、后续释放或焦点变化而提交。
- 强度字段渲染精确 `intensity` 原文（如 `1/3`），不显示四舍五入的浮点：仅聚焦并离开字段不产生任何写入，同值提交为 no-op。
- 正式入口：功能库 Color「创意 LUT」→ Inspector「创意 LUT」页（库列表、Apply、强度、恢复全强度、移除、导入）。
- 作用域：每标签独立；切标签、关闭标签丢弃草稿；`intensity = 0` 与“无 LUT”在像素上等价，但工程状态不同。

### 12.8 本增量不包含

input LUT / display LUT / 3D LUT 以外的格式、1D 或 shaper LUT、非恒等 DOMAIN、HDR/广色域 LUT、LUT 关键帧、多 LUT 串联、LUT 缩略图渲染、Track/Sequence 级 LUT、AI 自动 LUT。

### 12.9 关键验收

1. Core 值校验、video-only 存在规则、v0.14 codec 往返与拒绝矩阵；
2. 结构编辑传播（split/trim/slip/move/detach/duplicate）与 Save/Reopen；
3. `.cube` 受控子集解析、拒绝矩阵与内容身份；
4. 库索引/去重/导入/解析三态（含同名不同内容不顶替，以及无显式刷新时的删除/替换/恢复可见性）；
5. 共享 compositor 的恒等、已知线性映射、强度 0/中值/1、grade→LUT→effect 顺序；
6. Program 层携带与 capability，共享 preflight 的 missing/size-mismatch 阻塞（Preview 与 Export）；
7. 真实 Preview 像素（独立三线性 oracle）与真实 PyAV Export 像素；
8. 真实 Workspace 浏览/预览/应用/强度/恢复/移除/Undo/Redo/Save/Reopen/锁轨与 zh_CN，含精确强度重聚焦不误写、滑块 Escape 结束操作且迟到事件不提交。
