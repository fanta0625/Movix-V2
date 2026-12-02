# Movix v2 Color Management Architecture v0.1

## 1. 状态与范围

- 状态：**Accepted（第一代 SDR / BT.709 基础色彩管理、Clip 静态校色、三种 Program scopes 与受控创意 3D LUT 的长期 owner 与执行边界）**。
- 覆盖：输入颜色 observation 与解释、统一 Program 颜色目标、单 Clip 静态基础校色、单 Clip 受控创意 3D LUT、仅监看 bypass、三种 Program scopes，以及 Preview/Export 的共享执行边界。
- 不覆盖：HDR、广色域、input/display LUT、曲线、色轮、节点/图层、二级校色、校色 Mask、跟踪、校色关键帧、自动白平衡、跨 Clip 匹配与性能承诺。
- 规范细节由 [Color Management Contract](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 拥有；用户目标由 [Color PRD](../product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) 拥有。

## 2. 长期 owner

| 关注点 | owner | 说明 |
| --- | --- | --- |
| 持久 Clip 校色、输入解释、Program 颜色目标 | movix.core | 精确 Fraction/token；唯一 Project truth；随 semantic snapshot 进入 dirty/revision/history |
| 物理颜色事实 observation | movix.media | PyAV 只读 observation；分类 complete/missing/conflicting/unsupported；绑定文件 revision |
| 创意 LUT 资源（解析/身份/库） | movix.media | `.cube` 受控子集解析、`sha256` 内容身份、内置+每用户库索引、`RESOLVED`/`MISSING`/`SIZE_MISMATCH` 解析；不写 Project |
| 支持集合与 readiness policy | movix.media.color | 纯函数；不写 Project，不做像素运算 |
| 白平衡/grade kernel 解析 | movix.media.color | 把精确参数解析成唯一 native kernel；Preview/Export 共用 |
| 层序、处理顺序、capability prerequisite | movix.program | ProgramVideoLayer.color / .lut；VIDEO_CLIP_COLOR_GRADE、VIDEO_CLIP_CREATIVE_LUT |
| 统一事务/history/dirty | movix.editing | SetClipColorEdit、Set/RemoveVideoColorInterpretationEdit；no-op、locked、stale 零副作用 |
| 物理归一化 + grade + scopes | native shared compositor / movix.media | 唯一编译实现；Preview 与 Export 调用同一入口 |
| consumer policy 与 UI | movix.app、movix.export、movix.ui.qt | 阻断原因、preflight、Workspace 控件与 scopes 呈现 |

不新增顶层 Python package：颜色值进入 movix.core，颜色事实/kernel/scopes 进入 movix.media，UI 面板进入 movix.ui.qt，避免“全局颜色杂物模块”或第二份媒体真相。

## 3. 数据流

    Media observation (raw tokens + revision)
        -> ColorReadiness (pure policy)
        -> persistent VideoColorInterpretation (Core, per Asset/Stream, in Sequence)
        -> ProgramColorIntent (Core, ProgramSettings)
        -> ClipColorAdjustments (Core, per video Clip)
        -> ClipCreativeLut (Core, per video Clip, content identity)
        -> LutLibrary resolution (movix.media: RESOLVED / MISSING / SIZE_MISMATCH)
        -> ProgramVideoLayer.color / .lut
        -> decode + normalization + grade + creative LUT + effects + transform + blend
        -> Canvas RGB24
        -> Preview QImage / scopes measurement / Export BT.709 limited encode

- 输入事实与用户解释分离：observation 不 dirty；解释提交才 dirty。
- Program 是唯一语义解释者；Preview/Export 不各自计算层序、不各自选择 matrix/range。
- scopes 是 Program canvas 的派生观察，不是 Project 内容。

## 4. 执行边界

- 唯一物理实现：native/movix_native/src/compositor.rs 的共享 compositor；grade 与创意 LUT 都在 effect stack 之前执行（顺序固定为 grade → LUT），编译进同一层准备阶段。Preview 通过 NativeVideoExecutor 调用同一编译代码；Export 通过 movix.media.compose_program_canvas_layers 调用。不存在第二套 grade/LUT 近似。
- 解码归一化：
  - Preview 在 native decode session 显式设置 BT.709 系数与实际输入范围；
  - Export 在 PyAV 转换阶段显式配置 colorspace；
  - 两端都以同一 matrix/range 语义为目标，编码/转换差异遵守契约中的有界容差。
- scopes：native/movix_native/src/scopes.rs 对 compositor 输出的 RGB24 做一次 O(pixels) 统计；Qt 只画 grid，不在 Python/Qt 回调用 Python 遍历整帧。
- alpha：grade 只改 RGB，不改 alpha；crop/effect 的透明区域仍按 source-over 透出下层；最终仍只有一次 8-bit round half up。
- Export 冻结：VideoRenderSource 携带冻结的 Clip color；启动后编辑不影响 job。

## 5. 生命周期与失效

- 每个标签独立解释、校色、创意 LUT、bypass、scope、错误与异步任务。
- 创意 LUT 引用是内容身份：库中缺少该内容时 Preview/Export 明确阻塞；Export 在 plan 构建时冻结解析到的网格，job 启动后文件变化不影响该 job。`intensity = 0` 是文档化恒等，不读取内容。
- 媒体 revision/observation 变化使旧解释 stale；受影响范围明确阻塞，不静默用旧解释。
- Bypass 只存在 per-tab session：切 Clip/标签、删除目标或关闭标签清理；不进入 Project/history/dirty/Export。
- scopes 请求带 tab/generation/time/画布身份；新帧、seek、切标签、关闭使旧结果失效；隐藏 panel 停止调度并清空。
- late result 按 generation/tab 丢弃；scope 失败不回写工程。

## 6. 关键取舍

1. **gamma 域 compositor + 线性光 grade**：既有 shared compositor 的 blend 公式定义在 8-bit BT.709 编码值上；grade 在层准备阶段线性化、执行、再编码一次，既保持既有 blend 逐字节语义，又让曝光/对比度/白平衡有物理意义。没有把整个 compositor 迁到线性浮点，避免改变已 Accepted 的 blend/mask/transition 结果。
2. **白平衡在 Python 解析、native 执行**：CCT→xy→RGB 与 tint 是参数级、每帧不变的纯函数，放在 movix.media.color 便于独立 oracle 测试；像素级 kernel 在 Rust，保证两端同实现。native 只接收 6 个确定性 float。
3. **中性不携带 kernel**：中性参数完全跳过 grade 路径，保证 byte-exact 既有结果。
4. **解释归属 Sequence**：解释是节目级持久意图，绑定 Project 内 Asset/Stream；放 Sequence 使它随既有 SequenceChange/history 原子提交，避免为单一功能新增第二 history change family。
5. **第一代支持集合很窄**：8-bit BT.709 输入支持 limited 和 full，输出为 limited。缺失元数据由 Preview/Export 共用 fresh facts admission，按 [Color Contract §4.3](../color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) 确认或采用默认解释。

## 7. 验证入口

- tests/core/test_clip_color.py
- tests/media/test_input_color.py
- tests/media/test_native_color_scopes.py
- tests/export/test_color_export_backend.py
- tests/ui/test_qt_preview_color.py
- tests/ui/test_clip_color_semantic.py
- tests/media/test_lut_library.py
- tests/media/test_lut_compositor.py
- tests/export/test_lut_export_backend.py
- tests/ui/test_qt_clip_lut_semantic.py
- tests/ui/test_qt_clip_lut_pixels.py
- native scopes/compositor unit tests（cargo test）

## 8. 延期与替换条件

- HDR/广色域/input-display LUT/曲线/色轮/节点/二级校色/校色 Mask/跟踪/关键帧：未交付；需要新的 Product 与 Contract，不得通过隐藏 tone mapping 或 LUT 模拟。
- 正式物理 Windows GUI、DPI、严格 present、声音与性能：按根 AGENTS 的延期规则保留，不在离屏自动测试中宣称。
- 若未来引入跨端统一线性工作空间或 GPU 执行，必须原子替换现有 compositor/grade 边界并删除旧公式，不允许双路线。
