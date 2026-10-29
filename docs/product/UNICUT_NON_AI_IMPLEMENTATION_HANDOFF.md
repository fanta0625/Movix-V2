# UniCut 非 AI 对齐：实施交接提示词

本文件是实施交接材料，不是需求、Contract 或新的 Accepted 设计。需求真相由下面链接的领域 PRD 拥有；当前实现状态见 [PROJECT_CONTEXT](../PROJECT_CONTEXT.md)。本次覆盖 16 项用户目标，拆成 12 组串行交接；每组可单独复制，执行时须重新核验工作区与有效来源。用户本次授权的是 PRD 与提示词编写，本文不会自动启动生产代码实施或授予 Git 权限。

## 范围与证据边界

排除 AI/TTS/识别/分割/跟踪、曲线变速、reverse、云账号服务、未经核实的图表/插件/复杂模板。UniCut 仅为操作参考，SDK/在线服务调用不等于本地功能验收。颜色 LUT 保持 P2；Titles 的新能力属于首次 P1 之后的明确增量。当前契约中尚未支持的能力须在实施时解决 owner 与契约，不能用新增 PRD 覆盖运行时不变量。

## 需求覆盖与依赖

| 组 | 目标 | 需求 |
| --- | --- | --- |
| 01 | 实时参数预演与音量预听 | [PM-UC-001](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md#pm-uc-001-参数实时预演与音量预听) |
| 02 | 可视化 Crop | [FXK-UC-001](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md#fxk-uc-001-可视化-crop) |
| 03 | 音频淡入淡出 | [AUD-UC-001](AUDIO_MIXING_REQUIREMENTS_V0_1.md#aud-uc-001-音频淡入与淡出) |
| 04 | 素材收藏与直接预览 | [MA-UC-001](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#ma-uc-001-收藏与常用资源)、[MA-UC-002](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#ma-uc-002-素材卡片预览) |
| 05 | 标题样式预设与逐字动画 | [TGC-UC-001](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md#tgc-uc-001-标题与花字样式预设)、[TGC-UC-002](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md#tgc-uc-002-文字逐字动画) |
| 06 | 画布多选与批量变换 | [FXK-UC-003](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md#fxk-uc-003-画布多对象选择与批量变换) |
| 07 | 水平镜像 | [FXK-UC-002](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md#fxk-uc-002-水平镜像) |
| 08 | 恒定正向变速与定格 | [TE-UC-001](TIMELINE_EDITING_REQUIREMENTS_V0_1.md#te-uc-001-恒定正向变速)、[TE-UC-002](TIMELINE_EDITING_REQUIREMENTS_V0_1.md#te-uc-002-定格帧) |
| 09 | 直接录制旁白 | [AUD-UC-002](AUDIO_MIXING_REQUIREMENTS_V0_1.md#aud-uc-002-直接录制旁白) |
| 10 | 受控 LUT 滤镜 | [COLR-UC-001](COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md#colr-uc-001-受控-lut-滤镜库) |
| 11 | 绿幕抠像与封面管理 | [FXK-UC-004](EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md#fxk-uc-004-非-ai-绿幕抠像)、[EDL-UC-001](EXPORT_DELIVERY_REQUIREMENTS_V0_1.md#edl-uc-001-封面帧选择与管理) |
| 12 | 动态贴纸与 Lottie | [TGC-UC-003](TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md#tgc-uc-003-动态贴纸与-lottie)、[MA-UC-002](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#ma-uc-002-素材卡片预览) |

建议顺序为 01 → 02 → 03 → 04 → 05，再按上述前置推进 06–12；这里表示交接顺序，不是一次实施全部需求或变更产品阶段分级。04 的动态贴纸预览由 12 完成，不将此前局部交付计为全部完成。

## 01 实时参数预演与音量预听

```text
在 E:\projects\Movix-V2 实施“实时参数预演与音量预听”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md 的 PM-UC-001：参数实时预演与音量预听。
继续定向读取：docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md；docs/media/AUDIO_MIX_CONTROLS_V0_1.md；docs/app/AV_PREVIEW_COORDINATION_V0_1.md。

前置与路线：本组已交付并复审，当前状态由 PROJECT_CONTEXT 拥有。本节保留目标与验收供回归使用，不重复建立草稿 owner；现有实现和允许参数见 Effects §7.4、Audio/Preview 契约。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：app Preview/coordinator、Qt Inspector/滑块、共享 compositor/mix 与相关 tests。逐项列出允许的参数及精确生命周期。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
产品方向为 session-only monitor parameter draft；唯一 owner、允许参数、身份绑定和生命周期已在 Effects §7.4 及 Audio/Preview 契约落地。后续维护沿用该边界，以下为持续有效的验收要求。
- 首批覆盖 Transform、Opacity、Crop/Blur/Sharpen/Mask 的受支持参数，以及现有 Audio Element/Track 电平；像素与音频样本须经过正式 Preview 共享处理路径。不得用构图框变化冒充画面效果、用数值变化冒充声音。
- 拖动和离散操作均实时反馈；结束沿用字段或组合 Apply 边界提交一次，同值零事务。Mask 保留组合 Apply，不因预演改成逐字段提交。
- Escape/Cancel、对象或选择集合变化、revision/generation 失效、切换/关闭标签均撤销草稿接受权，迟到结果不得复活；取消后焦点及窗口快捷键恢复。
- 草稿不进入 Project/history/dirty/revision/Save/Recovery/Export 或导出冻结观察；Apply 后清草稿并呈现 accepted 结果，不产生第二 writer。
- 验收：真实 Workspace 调整产生真实像素/PCM 差异；取消恢复，Apply 一次 Undo；草稿期间 Save/Reopen、Export 仍是 accepted 参数；快速切对象、切标签与迟到结果不串用。音量预听不改变既有监听音量 owner。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 02 可视化 Crop

```text
在 E:\projects\Movix-V2 实施“可视化 Crop”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md 的 FXK-UC-001：可视化 Crop。
继续定向读取：docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md；docs/architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md。

前置与路线：01 的草稿通道已交付并复审；未就绪时先完成该前置，不能另建 UI-only 渲染路线。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：ui 共享几何、Qt 画布/Crop entry 选择、app 编辑命令及真实像素测试。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
- 明确选择一个 Clip 的一个 Crop entry 后进入画布裁剪模式；拖动边/角与精确数值编辑指向同一 entry，不能隐式新建或选择另一效果。
- 旋转、缩放、源显示方向、非方形像素及监视器缩放下命中与反向换算一致。仅当前 Clip-local 时间 active_at 的效果参与本帧结果；未生效的 Crop 保留在效果栈并明确提示。
- 拖动使用 PM-UC-001 草稿反馈真实裁剪画面，结束一次事务，Escape 恢复；锁轨、无有效目标、stale 或无效裁剪范围明确拒绝且零副作用。
- 验收：旋转/缩放/非方形像素、多个 Crop、active_range 半开边界，独立数值与真实像素对照；Undo/Redo、Save/Reopen、Preview/Export 一致。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 03 音频淡入淡出

```text
在 E:\projects\Movix-V2 实施“音频淡入淡出”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/AUDIO_MIXING_REQUIREMENTS_V0_1.md 的 AUD-UC-001：音频淡入与淡出。
继续定向读取：docs/media/AUDIO_MIX_CONTROLS_V0_1.md；docs/program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md。

前置与路线：实时预听复用 01；fade 的持久语义和共享 DSP 本身须完整实现。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：core/editing/Program、共享 Rust audio mix、app/Qt、codec 与 PCM/Export tests。先解决复合 Clip 全部音频成员适用规则。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
细化 AUD-REQ-102 简单 Clip 头尾 fades，不增加 bus、任意曲线库或 crossfade 编辑器。
- 用户显式设置头尾 Fade 时长，零表示关闭；数值与可见范围一致，超长/重叠政策在提交前清晰，不静默改写用户输入。
- 复合 Clip 的适用音频成员、淡变包络与 Element/Track 电平相乘顺序由 Audio 契约确定；不把视频 Fade 作为音频淡变。
- split/trim/变速后的范围传播明确；取消不改工程，接受一次事务，Undo/Redo 和 Save/Reopen 保持。
- 验收：固定幅度及脉冲 PCM 的首/中/末样本、静音/电平组合、结构编辑、真实 Preview/Export 样本一致。实时拖动预听依赖 PM-UC-001，不以 fake mixer 作为最终证据。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 04 素材收藏与直接预览

```text
在 E:\projects\Movix-V2 实施“素材收藏与直接预览”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md 的 MA-UC-001：收藏与常用资源。
- docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md 的 MA-UC-002：素材卡片预览。
继续定向读取：docs/media/EXPECTED_MEDIA_BASELINE_V0_1.md；docs/app/AV_PREVIEW_COORDINATION_V0_1.md；docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md。

前置与路线：先交付现有本地素材/音乐和已实现预设；动态 Lottie 卡片预览在任务 12 就绪后接线，未接线部分必须标未完成。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：现有 Media Panel/Source、资源目录或应用偏好 owner、试听调度、真实卡片测试。不得移植云收藏服务。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
- 对已支持的本地素材、音乐及真实可用预设提供收藏/取消收藏和常用入口；收藏能跨应用重启恢复，按稳定资源身份关联，不复制素材文件。
- 取消收藏不删除资源或工程引用；资源缺失明确显示不可用并允许取消收藏/恢复定位，不自动换成同名文件。
- 收藏属于用户资源组织状态，不改变当前工程内容、history 或 dirty；存储 owner 与路径/身份政策在实施前明确，不能偷偷依赖 UniCut 账号或云接口。
- 验收：添加、取消、重启、重名资源、缺失/重定位、多工程使用及失败恢复；未实现类型不提供假收藏入口。

- 音乐卡片提供显式试听、停止与进度定位；动画贴纸/动画预设的悬停预览在该类型真实实现后提供，离开停止。并不承诺所有视频素材自动悬停播放。
- 浏览不导入、不添加 Timeline、不改 Project/history/dirty；显式添加沿用现有 Source/placement 入口。
- 复用唯一 Preview 调度/监听互斥规则；不与 Program/Source 同时争抢声音。离开、切标签、关闭和资源变更撤销接受权，迟到结果不复活。
- 验收：音乐试听/定位/停止、Program 播放期间切换、快速悬停切换、离线错误与资源预算；动态卡片必须有真实渲染证据，不能用静态缩略图称为动画预览。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 05 标题样式预设与逐字动画

```text
在 E:\projects\Movix-V2 实施“标题样式预设与逐字动画”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md 的 TGC-UC-001：标题与花字样式预设。
- docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md 的 TGC-UC-002：文字逐字动画。
继续定向读取：docs/titles/TITLES_GRAPHICS_CONTRACT_V0_1.md；docs/adr/0012-caption-text-layout-and-shared-rasterizer.md。

前置与路线：样式预设可先独立交付；逐字动画须完成自己的求值/排版/持久化，不能用样式预设完成掩盖。草稿如使用则复用 01。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：Graphics domain/codec/editing、app/Qt 文字库、共享 Rust 排版/渲染及真实像素 tests。先覆盖 Title/Lower Third，不扩 Caption 动画。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
这是 TGC-REQ-041 的后续扩展，不回写首次 P1 为已支持花字库。
- 对 Title/Lower Third 提供真实可用的命名样式卡片、预览及显式应用；首批复用既有字体、字号、颜色、描边、阴影和间距，不重做文字基础能力。
- 应用只改变声明的样式字段，保留文字内容、对象身份和时间范围；一次事务、一次 Undo。浏览零事务，缺字体或不兼容对象明确提示，不生成隐藏图片替代可编辑文字。
- 内置预设资源须可合法分发并稳定复现；自定义预设保存/资源打包不是首批必需范围。
- 验收：中英文、多行与长文本，Apply/Cancel、Undo/Redo、Save/Reopen、缺字体、真实 Preview/Export。

这是 TGC-REQ-042 的后续 Titles 动画增量；首次 P1 和 Caption 的既有无逐字动画边界保持，本增量先覆盖 Title/Lower Third。
- 提供逐字出现/逐字淡入的受控预设、时长和缓动；文本始终可编辑，不以预渲染图片或多个无归属独立文字对象冒充。
- “字”的分段、空格/换行、组合字符、emoji、双向文字、总时长与已有整体 Fade 的组合规则在实施契约中明确；不按代码单元粗暴切割。
- 文本修改、trim/split、Undo/Redo、Save/Reopen 后可解释；Preview/Export 使用同一逐帧求值和排版结果。
- 验收：中文、组合音标/emoji、多行、零/超长时长拒绝或明确政策、首中末帧像素、随机 seek 与真实导出。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 06 画布多选与批量变换

```text
在 E:\projects\Movix-V2 实施“画布多选与批量变换”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md 的 FXK-UC-003：画布多对象选择与批量变换。
继续定向读取：docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md；docs/editing/PROJECT_UNIFIED_HISTORY_V0_1.md。

前置与路线：复用 01 已交付的唯一草稿通道；当前视频草稿仅支持单 Clip，本组须在同一 owner 内明确并实现多目标草稿及原子回收，不能视为已有能力。先明确共同枢轴及各成员 Transform 映射，不能另起 selection/history owner。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：既有选择投影、画布命中/框选、批量编辑事务与手势测试。首批视频 Clip，同组平移/缩放/旋转均须交付。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
- 画布支持 Shift 增减选择、空白框选；对象身份与 Timeline/Inspector 同步，不创建第二选择真相。
- 本增量先支持同一活动 Sequence 内可编辑视频 Clip 的共同平移、缩放、旋转，围绕可见共同边界操作；跨 Graphics/Caption 的混合选择须另行明确适用性，不伪造支持。
- 选择/框选本身零事务；一次组合手势一次原子事务、一次 Undo。锁定、不可编辑或已动画但无当前点的成员使整组拒绝，不静默跳过。
- 不自动创建关键帧、不创建持久 group、不改变轨道层级。批量变换使用 PM-UC-001 草稿；Escape、失效、切标签恢复全组。
- 验收：重叠对象命中、Shift、框选、不同缩放/旋转、锁轨混选、已动画成员、整组 Undo/Redo 与 Save/Reopen。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 07 水平镜像

```text
在 E:\projects\Movix-V2 实施“水平镜像”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md 的 FXK-UC-002：水平镜像。
继续定向读取：docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md；docs/media/PROGRAM_CANVAS_COMPOSITOR_V0_1.md；native/README.md。

前置与路线：无需等待变速；先核实本地 native 构建工具链并确定持久表示，不能把尚未尝试构建当作环境阻塞。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：Core/codec/Program、共享 Rust compositor、ui 几何/Inspector、Preview/Export tests。原子接线，不使用负 scale。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
- 单个视频 Clip 可显式切换水平镜像，重复切换恢复原画面；不以负 scale 绕过现 Core 范围。
- 源显示方向、Transform、Crop、Mask 与镜像顺序须在实施契约明确；构图拾取、几何和 Preview/Export 使用一致语义。
- 一个切换一个事务，锁轨/stale 拒绝；镜像可保存、撤销，并在 copy/split/trim 等结构编辑后保持可解释。
- 验收：左右不对称 fixture，源已有旋转/镜像、非方形像素与 Crop 组合的像素证据；垂直镜像不在本增量。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 08 恒定正向变速与定格

```text
在 E:\projects\Movix-V2 实施“恒定正向变速与定格”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md 的 TE-UC-001：恒定正向变速。
- docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md 的 TE-UC-002：定格帧。
继续定向读取：docs/product/AUDIO_MIXING_REQUIREMENTS_V0_1.md；docs/program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md；docs/media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md；docs/media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md；native/README.md。

前置与路线：先按 OPEN-045、OPEN-069 和 AUD-REQ-113 明确统一时间映射及定格路线；源范围/节目时长/碰撞和资源 owner 必须先闭合。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：Core/codec/editing/Program、媒体映射与 Rust time-stretch、filmstrip/waveform、Preview/Export/Qt 全消费者。不引入 reverse、曲线变速或自动换轨。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
细化 OPEN-045 的恒定慢/快子范围，不撤销原长期 reverse 目标；本增量不含 reverse、曲线变速或自动换轨。
- 输入正向恒定速度后，提交前能理解新节目时长与源范围；速度范围、精确舍入、尾部余量及碰撞政策在实施契约中闭合，非法值不得静默钳制。
- Clip、关联音频、filmstrip、waveform、Preview 与 Export 消费一致时间映射；遵守 AUD-REQ-113 默认保调，无可用处理能力时明确失败。
- 只改 timeline duration 不构成交付；成功一次事务，锁轨、碰撞、stale 或源范围不足整组拒绝；不暗移到其他轨。
- 验收：1/2×、2×、恢复 1×，音视频同步与音高证据，split/trim/slip 后映射、Undo/Redo、Save/Reopen 和真实导出。

细化 OPEN-045 freeze 子范围；可从当前有效视频画面创建用户指定时长的定格结果，且保留可解释的来源时刻。
- 实施前确定唯一正式 freeze 时间映射或受管理图片资源路线，并明确插入/替换对节目时长与原 Clip 的影响；不得用临时截图路径或 UI-only 帧缓存冒充持久结果。
- 遵守 AUD-REQ-113：定格区间关联声音明确静音，不能循环冻结前声音。精确源帧身份、颜色、显示方向与 Preview/Export 一致。
- 验收：有效帧、gap/EOS/离线拒绝，插入边界、锁轨/碰撞、一次 Undo/Redo、保存重开及导出；若生成资源，取消/失败、Undo 引用及清理生命周期必须可验证。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 09 直接录制旁白

```text
在 E:\projects\Movix-V2 实施“直接录制旁白”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/AUDIO_MIXING_REQUIREMENTS_V0_1.md 的 AUD-UC-002：直接录制旁白。
继续定向读取：docs/media/MEDIA_PROBE_IMPORT_V0_1.md；docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md；docs/media/AUDIO_MIX_CONTROLS_V0_1.md。

前置与路线：无 fade 前置；先明确设备权限/录音文件候选/发布/导入/引用保留和取消的唯一 owner。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：Qt 设备 adapter、app 录音生命周期、Media admission/文件资源、既有 placement 与录音 UI；不得跨层直接依赖 Qt。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
- 正式 UI 提供设备选择、开始/停止、试听、重录、取消和确认添加；不包括 TTS、AI 降噪或语音识别。
- 权限拒绝、设备丢失、写入失败、切/关标签与退出均有可恢复状态；无确认不得悄悄录音、导入或写 Timeline。
- 录制结果先是受管理候选；确认添加经正式 Media admission 和显式 Timeline 目标/播放头规则，一次内容事务；失败不留半个 Asset/Clip。
- 实施前明确录音文件的长期 owner、保存位置、发布与清理边界；取消只清自己的候选，Undo 不能删除仍被引用或可 Redo 的资源。
- 验收：录制/停止/试听/重录/取消/确认全流程、设备失败与迟到回调、多标签、Undo/Redo、Save/Reopen 和 Export；注入 PCM 可覆盖逻辑但不得冒充物理麦克风证据。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 10 受控 LUT 滤镜

```text
在 E:\projects\Movix-V2 实施“受控 LUT 滤镜”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md 的 COLR-UC-001：受控 LUT 滤镜库。
继续定向读取：docs/color/COLOR_MANAGEMENT_CONTRACT_V0_1.md；docs/architecture/MOVIX_V2_COLOR_MANAGEMENT_ARCHITECTURE_V0_1.md；docs/export/EXPORT_BACKEND_V0_1.md。

前置与路线：这是 P2 受控增量，先闭合格式/资源/色彩域/处理顺序；实时强度预演复用 01。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：Color 持久模型/资源、Program/共享 Rust 色彩阶段、Qt 滤镜库、Preview/Export。首批 SDR 创意 LUT，不借此宣称 HDR 或 display LUT。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
细化 COLR-REQ-112 的 P2 工作流，保持 OPEN-037 的 P0/首次 P1 禁止 LUT 入口限定；这不是 HDR/广色域支持声明。
- 用户浏览真实可用 LUT、预览、显式应用、调强度、重置/移除；首批聚焦 SDR/BT.709 创意 LUT，不混淆 input/display LUT 或输入解释。
- 在实现前闭合 LUT 格式/尺寸/插值、颜色域、与基础校色及合成的顺序、资源 identity/内容校验、保存可移植性和失败政策。
- 资源丢失/损坏/不支持明确报告并阻止错误交付，不悄悄换同名 LUT 或无滤镜输出。浏览不改工程，Apply 一次事务，强度手势沿用 PM-UC-001。
- 验收：恒等 LUT、已知颜色映射、强度 0/中值/1、缺失与损坏、Undo/Redo、Save/Reopen、真实 Preview/Export 像素和色彩 metadata。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 11 绿幕抠像与封面管理

```text
在 E:\projects\Movix-V2 实施“绿幕抠像与封面管理”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md 的 FXK-UC-004：非 AI 绿幕抠像。
- docs/product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md 的 EDL-UC-001：封面帧选择与管理。
继续定向读取：docs/effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md；docs/export/EXPORT_COORDINATION_V0_1.md；docs/app/AV_PREVIEW_COORDINATION_V0_1.md。

前置与路线：两项独立结果，串行实现、分别验收，不要求共建 foundation。绿幕实时调参复用 01；封面仅捕获 accepted 画面。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：绿幕：effect stack 和共享合成器。封面：工程/派生资源 owner、accepted 帧获取、存储与 UI。分别闭合资源及事务边界，禁止把封面加到 Timeline。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
- 提供显式色键效果：启用、背景颜色、相似度、羽化及重置/移除；背景透明后显示真实下层内容。
- 作为后续内置效果增量进入唯一 effect stack；先明确处理顺序、alpha/边缘及颜色空间政策，Preview/Export 同路。不得借 AI 分割或仅监视器遮罩实现。
- 验收：纯色背景、不应去除的前景、半透明边缘与下层色块；强度变化可撤销、保存重开一致；不支持输入明确拒绝，不静默丢效果。

- 从当前 Sequence 的有效 accepted 节目帧选择封面，预览、取消或确认；确认后可回显、替换，并在保存重开后保持可解释的来源身份和画面。
- 封面不延长节目，不修改 Timeline Clip；不承诺容器内嵌封面、平台上传或额外海报文件导出。
- 实施前明确封面属于工程的持久选择还是受管理派生资源、后续工程编辑时如何标记过期及显式刷新；不能只保存临时监视器截图路径。
- 不捕获未提交 monitor draft、loading、错误占位或错误 revision 的帧；取消无副作用，确认一次事务，Undo/Redo 正确。资源发布失败不得产生不可恢复的封面引用。
- 验收：精确选帧、取消/替换、草稿期间选择、gap/EOS/离线、stale、工程后续编辑、Save/Reopen 和 Undo/Redo。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```

## 12 动态贴纸与 Lottie

### 设计准备：受控渲染接口选型

执行状态：**已作为实施任务交付（2026-10-29）**。`TGC-UC-003`（导入/真实悬停预览/添加/参数编辑/Preview/Export/资源失效）
与 `MA-UC-002`（卡片试听/停止/位置定位/双向互斥）均已接线；证据见
[动态贴纸与卡片试听验收记录](../../tests/manual_smoke/2026-10-29-animation-stickers.md)。
当前路线、支持子集及实现边界以
[Titles / Graphics Contract §12](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)和
[选型证据](../../tests/manual_smoke/2026-10-29-lottie-renderer-selection.md)为准。
下述选型顺序保留为决策背景；接手时先核实既有证据与 diff，不重启已经完成的比较。
本节是**一个端到端实施任务**：地基、绑定、模型、消费者、UI、验证都是内部步骤，不是逐步请求授权的停止点。

候选复核已完成（同日第二轮）：`dotlottie-rs` 固定到 Git `v0.1.60`（`03cb06ac`，内置 ThorVG 1.1.3）后，
不再需要 Conan，低层 `TvgAnimation`/`TvgRenderer` 能完成受控指定帧渲染，输出与直接 `thorvg-sys` **逐字节一致**；
不采用它是由于控制边界（ThorVG `file-io` 无法关断、额外播放器/资产解析面）与 Git+子模块依赖成本，
**不是“不能用”**。结论与反例均在上述两处证据中，本条不重复。

已确定验证顺序：**第 11 节收口后，优先验证 `dotlottie-rs` 的受控渲染接口，再据结果决定采用它还是直接接 ThorVG。**
该顺序已执行完毕，保留为决策背景，不再是待执行计划。
本节记录实施准备；最终公开行为与 owner 决定仍须写入 Titles/Media 对应契约。

- 首选候选：[LottieFiles/dotlottie-rs](https://github.com/LottieFiles/dotlottie-rs)。评估其
  `Animation`/`Renderer` 等低层接口与 ThorVG CPU 后端，利用既有 Rust 原生模块接入。
  Movix Program 决定动画局部时间，库只按指定帧输出栅格；不让库的自动播放时钟、声音或交互状态机成为第二 owner。
- 比较候选：[直接接 ThorVG](https://github.com/thorvg/thorvg)。若 dotlottie-rs 的接口、依赖裁剪或构建方式
  无法满足同一验收，再验证直接接入的成本与能力；不得同时保留两套生产 renderer 或运行时 fallback。
- 锁定候选版本/commit 与构建特性后，在 Windows 原生工具链验证编译、部署、运行时依赖及许可清单。
  `.lottie` 容器、嵌入图片/字体属于待验证能力，不因上游支持就自动扩大 Movix 首版范围。
- 用固定合法/非法 fixture 验证指定帧渲染、乱序 seek、重复渲染、循环边界、速度映射、透明边缘与 alpha 约定；
  验证无窗口的 CPU 渲染输出可供卡片、Preview 与 Export 同路消费。像素期望须含独立 oracle，不能仅比较同一实现的两个调用。
- 验证表达式、脚本、网络与不需要的音频/交互功能可被禁用或在资源进入引擎前可靠拒绝；覆盖不支持特性、损坏资源、
  资源限额、取消及迟到结果。库能加载不等于 Movix 支持，不允许静默丢层。
- 输出实测选型结论、可复现构建步骤、支持/拒绝矩阵与剩余限制。未选中的实验不进入生产依赖；只有具备真实消费者的最终边界
  才进入 `src/`。方案满足既有需求后，同任务记录契约并继续实施，无须为常规技术选择重复请求确认。

音乐卡片试听仍属 `MA-UC-002`：单独明确 session-only 生命周期及与 Program/Source/旁白试听的互斥，
它不是 Lottie 栅格化验证的前置条件。两条工作在第 12 节内串行完成，不把任一未完成项计为整节交付。
全部功能以本地资源、本机渲染为目标，不新增服务器或云服务依赖。

```text
在 E:\projects\Movix-V2 实施“动态贴纸与 Lottie”，对齐 E:\projects\unicut 的相关非 AI 用户操作。

执行方式：用户要求将第 12 项作为一个任务连续完成，不再每完成一步询问“是否开始下一步”。承接已有未提交的原生实现与设计，核验归属后继续到 TGC-UC-003 与 MA-UC-002 的完整产品闭环。不要因步骤编号、耗时或上下文压缩结束任务；压缩后保留已完成结果继续工作。仅遇有效来源实质冲突、需要用户决定的产品结果、额外权限或无法排除的外部阻塞时停止受影响分支，并继续独立工作。不得为追求一次交付跳过校验或假报完成。

当前起点：读取 Titles/Graphics Contract §12、tests/manual_smoke/2026-10-29-lottie-renderer-selection.md、native/env_manifest.json 与 native/movix_native/src/lottie.rs。已有回流选择 thorvg-sys vendored ThorVG，包含受控校验与引擎串行化；先核验这些结果，不机械重做 dotlottie-rs 选型，不把单帧性能或重复测试成功外推成完整产品保证。原生原语尚无消费者不能作为本任务终点。

在本任务内按依赖连续完成：
1. 核验并复用原生原语，接 pyo3 与 movix.media 的唯一受控入口、资源身份/生命周期和结构化失败；不得复制一套 Python 校验或替代 renderer。
2. 按已记录设计完成 Core 动画资源/贴纸对象、codec、editing、Program 时间映射与资源解析；检查精确速度、循环、trim/split、锁轨、stale、Undo/Redo。schema 以执行时基线与 owner 契约为准；全部消费者就绪后同批原子切换，不以半接线 schema 为交付。
3. 接通卡片、Preview、Export 的同一路径真实渲染与资源冻结/失效，完成导入/选择/悬停/添加、Timeline/Inspector 正式控件及 zh_CN。
4. 完成 MA-UC-002 音乐卡片试听、停止与定位及 Program/Source/旁白试听互斥；沿用已确定 owner，剩余必要设计在同任务用 movix-strategy 收口，不因“需要设计”自动拆出下一任务。取消、切标签、关闭和资源变化撤销接受权，旧回调不得影响新播放。
5. 完成正式 Workspace 语义回归、真实像素与 PCM/导出证据、原生构建与测试、受影响契约及最终完整 pytest；复用未变化代码的有效证据。复审整体 diff 后一次交付逐需求结果和真实剩余限制。

停止线：第 12 项完成前不主动建议提交某个内部步骤；不留只被测试消费的原语作为最终结果。若确有阻塞，准确交付尚未闭环的状态，不把 foundation、按钮或静态缩略图计为完成。禁止 git add/commit/push；当前提示词修改不授权立刻启动实现，用户将本节作为实施任务下达时才开始。

先读取 AGENTS.md、docs/PROJECT_CONTEXT.md 和 docs/DOCUMENTATION_INDEX.md。
需求锚点：
- docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md 的 TGC-UC-003：动态贴纸与 Lottie。
- docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md 的 MA-UC-002：素材卡片预览。
继续定向读取：docs/titles/TITLES_GRAPHICS_CONTRACT_V0_1.md；docs/media/EXPECTED_MEDIA_BASELINE_V0_1.md；docs/media/PROGRAM_CANVAS_COMPOSITOR_V0_1.md；native/README.md。

前置与路线：第 11 节复审收口后才启动本节；先执行本节“设计准备：受控渲染接口选型”。优先验证 dotlottie-rs 的低层 Animation/Renderer + ThorVG CPU 后端，按指定帧离线渲染；若不满足接口、依赖裁剪或 Windows 构建要求，再比较直接接 ThorVG。记录实测证据并只选择一个生产 renderer，禁止双路线/fallback。验证通过不等于产品完成，随后明确资源支持子集与唯一对象 owner，并实施卡片、Preview、Export 全部消费者。
选型验收必须包含 Windows 构建/部署与许可、乱序 seek/循环/速度、透明 alpha、独立像素 oracle、卡片与 Preview/Export 同路输出、不支持特性拒绝、禁用脚本/网络/非必要音频与交互、资源限额及取消。候选版本固定，不预先承诺 .lottie 容器或字体/图片支持，不提前切 schema。补齐任务 04 暂缺的动态卡片预览；音乐试听独立明确 session-only owner 与统一播放互斥，不作为动画渲染验证的前置依赖。最终决定写入对应 Titles/Media 契约；本节仅为实施导航。
已有 Accepted 边界足够时直接实施；新的持久 schema、跨模块 owner、资源生命周期或共享边界先使用 repo-local movix-strategy，在同一任务解决具体设计并同步契约后继续。遇有效来源实质冲突或必须由用户选择的产品结果，只停止受影响分支并说明具体问题；不能把“尚未设计”泛称外部阻塞。

范围：资源管理、节目对象/codec/editing、Program 与共享动画渲染、Qt 素材库、Preview/Export。无云接口、任意脚本或静默丢层。
文件范围是计划；核实归属后可纳入同目标必要邻近实现、消费者、文档和测试。先核验 branch/HEAD/remote、status、cached diff 与既有 diff 归属；默认当前 main 串行，不新建分支/worktree，不覆盖其他改动。

用户结果与必须验收：
后续外部动画资源增量，不改变 TGC-REQ-038/039 的首次 P1 限定，也不声称现有静态 Graphic 已具备该能力。
- 支持受控 Lottie 资源导入/选择、卡片预览、添加、节目时间范围、位置/大小及明确的速度/循环政策；不执行资源内脚本或任意网络代码。
- 实施前评估成熟渲染库并声明支持子集、字体/外部图片依赖、缺失恢复、可移植与资源限制；不支持特性明确拒绝，不静默丢层。
- 资源身份与文件生命周期归 Media，节目对象/时间及可编辑语义归经接受的唯一 owner，Preview/Export 共享实际渲染；具体数据模型待设计，不引入双 owner。
- 验收：合法与不支持 fixture、缺资源、循环边界、速度、快速 seek、透明合成、Undo/Redo、Save/Reopen、真实 Preview/Export；离线不可用与资源限额可解释。

- 音乐卡片提供显式试听、停止与进度定位；动画贴纸/动画预设的悬停预览在该类型真实实现后提供，离开停止。并不承诺所有视频素材自动悬停播放。
- 浏览不导入、不添加 Timeline、不改 Project/history/dirty；显式添加沿用现有 Source/placement 入口。
- 复用唯一 Preview 调度/监听互斥规则；不与 Program/Source 同时争抢声音。离开、切标签、关闭和资源变更撤销接受权，迟到结果不复活。
- 验收：音乐试听/定位/停止、Program 播放期间切换、快速悬停切换、离线错误与资源预算；动态卡片必须有真实渲染证据，不能用静态缩略图称为动画预览。

统一停止线与完成标准：
- 当前任务只覆盖上述需求；不夹带 AI 或其他功能，不把按钮/占位页当完成。
- Core 是工程真相；复用 Router/ProjectSession、history、Preview 和共享渲染/DSP owner；不建第二 writer、fallback 或 UI-only 持久结果。
- 结构/owner/schema 切换按 AGENTS.md 在地基和全部消费者就绪后原子完成；若不能安全在当前 workspace 完成，说明具体隔离原因再请求授权，不擅自建分支。
- 精确时间使用 Time/FrameRate/TimeRange；静态文案走既有 i18n。持久修改一次事务，取消、拒绝、stale 零副作用；检查锁轨、多标签及迟到结果。
- 测试复用 tests/ui/support/semantic.py 真实控件 Driver；领域状态机单独验证，像素/音频需求补真实 backend 数据，不能用生产函数生成自己的唯一预期值。
- 临时数据及进程 TMP/TEMP/TMPDIR/PYTHONPYCACHEPREFIX 遵守 tests/.tmp/<task-id>/ 规则。用 python -m pytest 跑受影响 domain/Contract/集成测试；owner/schema/公开 API cutover 按根规则跑完整门，普通改动复用有效证据。
- 按需求验证 Undo/Redo、Save/Reopen、Preview/Export 一致性及失败恢复；列出正式 movix 命令、fixture 和可见步骤。offscreen 不代表物理 DPI、声音、设备或 native dialog。
- 完成 diff 复审、git diff --check；仅更新真实变化对应的 PRD/Contract/Architecture/API Map/Context，不批量同步历史数字。

授权与交付：本提示词被明确作为实施任务下达时，允许上述范围内写入；不允许 git add/commit/merge/rebase/push，也不授权外部消息或发布。交付修改文件、逐需求结果、实际运行测试、未覆盖证据、剩余前置及临时目录。保持未暂存、未提交等待复审；不能在仍有未接线消费者时声称完成。
```
