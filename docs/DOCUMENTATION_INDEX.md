# Movix v2 文档入口

本文只导航文档职责与阅读位置，不维护实现进度、测试数字、API总数或审核流水。当前能力、缺口和证据入口见[PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)，工作方式见根 `AGENTS.md`。

## 1. 默认阅读链

新任务先读 `AGENTS.md` 与Context，再从下表选择相关领域的Product、Accepted Architecture/ADR、Contract、owner代码与测试。详细文档按章节定向阅读，不默认通读全仓或历史批次。

| 问题 | 阅读位置 |
| --- | --- |
| 用户需要什么、如何验收 | §2 Product / Requirements |
| owner、依赖与长期选择 | §5 Architecture、§6 ADR |
| 公开行为、格式与不变量 | §3 对应领域Contract及契约测试 |
| 当前实际运行行为、公共导入名称 | 代码、package `__all__`和测试结果；API Map用于定位 |
| 无界面 CLI/MCP 操作、输出与退出码 | [Headless Automation](app/HEADLESS_AUTOMATION_CLI_MCP_V0_1.md) |
| 当前完成状态、待验收与下一步 | Context |
| 历史理由和迁移过程 | 对应有日期的历史章节、Plan与Git |

有效来源的实质冲突按根规则处理；旧批次状态与导航摘要不形成第二份当前契约。

## 2. Product / Requirements

| 文档 | 领域 |
| --- | --- |
| [MOVIX_V2_PRODUCT.md](product/MOVIX_V2_PRODUCT.md) | desktop-first、AI-first专业NLE定位与产品目标 |
| [DESKTOP_EDITOR_REQUIREMENTS_V0_1.md](product/DESKTOP_EDITOR_REQUIREMENTS_V0_1.md) | 桌面总需求、优先级与OPEN决定 |
| [WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md](product/WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md) | 多工程标签、Project lifecycle与隔离 |
| [MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md](product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) | Import、Asset、binding、offline/relink/replace与媒体revision |
| [TIMELINE_EDITING_REQUIREMENTS_V0_1.md](product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md) | 编辑、轨道、selection、history、linked A/V与viewport |
| [PREVIEW_MONITORING_REQUIREMENTS_V0_1.md](product/PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) | Source/Program Monitoring、transport与admission |
| [AI_EDITING_REQUIREMENTS_V0_1.md](product/AI_EDITING_REQUIREMENTS_V0_1.md) | AI intent、candidate、accept、stale与history |
| [AUDIO_MIXING_REQUIREMENTS_V0_1.md](product/AUDIO_MIXING_REQUIREMENTS_V0_1.md) | 独立音频、mixing与节目音频 |
| [COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md](product/COLOR_MANAGEMENT_REQUIREMENTS_V0_1.md) | SDR/BT.709、grading与scopes |
| [EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md](product/EFFECTS_COMPOSITING_KEYFRAMES_REQUIREMENTS_V0_1.md) | transition、effect、mask、transform与keyframe |
| [TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md](product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md) | Title、Graphic、Caption、SRT与字体 |
| [EXPORT_DELIVERY_REQUIREMENTS_V0_1.md](product/EXPORT_DELIVERY_REQUIREMENTS_V0_1.md) | Delivery、preset、队列、retry与报告 |
| [PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md](product/PERFORMANCE_PROXY_CACHE_REQUIREMENTS_V0_1.md) | 性能观察、proxy/cache与analysis |
| [COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md](product/COMMANDS_KEYBOARD_ACCESSIBILITY_REQUIREMENTS_V0_1.md) | 命令、快捷键、焦点、键盘与辅助技术 |
| [DESKTOP_EDITING_INTERACTION_AUDIT.md](product/DESKTOP_EDITING_INTERACTION_AUDIT.md) | 基础剪辑交互调查与实施规则：§7/§8 记录已有改造；§9 为 FilmCraft 创建到导出全流程、UI 样式/交互对齐调查、待实施计划、验收与一次性完整任务提示词，不代表已实现或 Accepted |
| [RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md](product/RECOVERY_DIAGNOSTICS_REQUIREMENTS_V0_1.md) | Recovery、Debug、Diagnostics与隐私 |
| [INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md](product/INTERCHANGE_EXTENSIBILITY_REQUIREMENTS_V0_1.md) | 未来P2可评审稿，非正式基线 |

Product定义用户目标与可观察验收，不定义Python对象图；实现状态不在本表滚动登记。

非 AI 对齐需求位于各领域 PRD 的“UniCut 非 AI 对齐需求增量”章节；
[实施交接提示词](product/UNICUT_NON_AI_IMPLEMENTATION_HANDOFF.md)提供逐需求导航、依赖和可复制任务，不是新的产品或架构 authority。

## 3. Contract与当前API导航

### 3.1 Package API Map

| 文档 | 用途 |
| --- | --- |
| [PYTHON_PACKAGE_API_MAPS.md](PYTHON_PACKAGE_API_MAPS.md) | Python包公共名称、owner module、能力族与Contract/测试入口 |
| [APP_PYTHON_API_V0_1.md](app/APP_PYTHON_API_V0_1.md) | `movix.app`公共能力的细分导航 |

API Map只导航当前已公开名称；字段、错误、状态机与格式由Contract拥有。公共导入测试直接验证代码，不解析Markdown作为oracle。

### 3.2 Core与格式

| 文档 | 什么时候读 |
| --- | --- |
| [TIMELINE_CORE_V0_2.md](core/TIMELINE_CORE_V0_2.md) | Stream、link、连续音频时间、display与关联原子语义 |
| [TIMELINE_CORE_V0_1.md](core/TIMELINE_CORE_V0_1.md) | 未被后续版本替代的基础graph、Track、Clip与时间语义 |
| [TIMELINE_CORE_PYTHON_API_V0_1.md](core/TIMELINE_CORE_PYTHON_API_V0_1.md) | 未被后续版本替代的基础Python API说明 |
| [TIMELINE_CORE_PYTHON_API_V0_2.md](core/TIMELINE_CORE_PYTHON_API_V0_2.md) | Historical / Superseded：旧Timeline API；§12保留独立音频/unlink语义，当前导出以代码为准 |
| [SEQUENCE_PROGRAM_MODEL_V0_1.md](core/SEQUENCE_PROGRAM_MODEL_V0_1.md) | 单Sequence/单graph、ProgramSettings与Core Project模型 |
| [CLIP_TIME_MAPPING_CONTRACT_V0_1.md](core/CLIP_TIME_MAPPING_CONTRACT_V0_1.md) | Clip 恒定正向变速与定格帧的唯一时间映射：持久值、Core 不变量、编辑事务、Program/Preview/Export/采样一致性与音频保调政策 |
| [PROJECT_JSON_V0_4.md](formats/PROJECT_JSON_V0_4.md) | Historical / Superseded：旧 Project JSON、reader/writer 与 `av_clip_links` 模型；已被 v0.5/v0.6 取代，不再被当前 reader/writer 接受 |
| [PROJECT_JSON_V0_19.md](formats/PROJECT_JSON_V0_19.md) | 当前唯一 Project JSON：v0.19 = v0.18 + 每个 Asset 的 `validation` 媒体证据等级；旧文档被结构化拒绝 |
| [PROJECT_JSON_V0_18.md](formats/PROJECT_JSON_V0_18.md) | Historical / Superseded：v0.18 = v0.17 + 根级 `media_bins` 与 Asset 的 `media_bin_id` / `user_metadata`；由 v0.19 取代 |
| [PROJECT_JSON_V0_17.md](formats/PROJECT_JSON_V0_17.md) | Historical / Superseded：v0.17 = v0.16 + Audio Element 固定插入链（`mix.effects`）与 Sequence 拥有的 Program 限制器；由 v0.18 取代 |
| [PROJECT_JSON_V0_16.md](formats/PROJECT_JSON_V0_16.md) | 历史：v0.16 = v0.15 + Project-owned `animation_resources` 与 Graphics `animation_sticker` 对象；不再被读取 |
| [PROJECT_JSON_V0_15.md](formats/PROJECT_JSON_V0_15.md) | Historical / Superseded：v0.15 = v0.14 + Sequence-owned `cover_frame`；由 v0.16 取代 |
| [PROJECT_JSON_V0_14.md](formats/PROJECT_JSON_V0_14.md) | Historical / Superseded：v0.14 = v0.13 + Clip-owned `lut`（受控创意 3D LUT）；由 v0.15 取代 |
| [PROJECT_JSON_V0_13.md](formats/PROJECT_JSON_V0_13.md) | Historical / Superseded：v0.13 = v0.12 + Clip-owned `time_map`（恒定正向变速与定格帧）；由 v0.14 取代 |
| [PROJECT_JSON_V0_12.md](formats/PROJECT_JSON_V0_12.md) | Historical / Superseded：v0.12 = v0.11 + `tracks[].graphics`（Title/Lower Third/Graphic 对象、样式、背景与 Fade）；由 v0.13 取代 |
| [PROJECT_JSON_V0_11.md](formats/PROJECT_JSON_V0_11.md) | Historical / Superseded：v0.11 Caption Track（`kind: "caption"` + `caption` payload + `main_caption_track_id`），删除 SUBTITLE 轨/元素；由 v0.12 取代，当前 reader 结构化拒绝 |
| [PROJECT_JSON_V0_10.md](formats/PROJECT_JSON_V0_10.md) | Historical / Superseded：v0.10 颜色 schema，由 v0.11 取代，当前 reader 拒绝 |
| [PROJECT_JSON_V0_9.md](formats/PROJECT_JSON_V0_9.md) | Historical / Superseded：v0.9 compositing/effect/transition schema，由 v0.10 取代，当前 reader 拒绝 |
| [PROJECT_JSON_V0_8.md](formats/PROJECT_JSON_V0_8.md) | Historical / Superseded：v0.8 compositing/transition schema，由 v0.9 取代，当前 reader 拒绝 |
| [PROJECT_JSON_V0_7.md](formats/PROJECT_JSON_V0_7.md) | Historical / Superseded：v0.7 结构，由 v0.8 取代，当前 reader 拒绝 |
| [PROJECT_JSON_V0_6.md](formats/PROJECT_JSON_V0_6.md) | Historical / Superseded：Clip-owned compositing 增量，历史结构由 v0.8 引用 |
| [PROJECT_JSON_V0_5.md](formats/PROJECT_JSON_V0_5.md) | Historical / Superseded：复合 Clip/Element、Media/Subtitle Track、`main_media_track_id`；已被 v0.6 取代 |
| [SIMPLE_PLAN_JSON_V0_1.md](formats/SIMPLE_PLAN_JSON_V0_1.md) | Simple Plan输入、编译与locator边界 |
| [PROJECT_JSON_V0_3.md](formats/PROJECT_JSON_V0_3.md) | Historical / Superseded：v0.3格式与单graph设计来源 |
| [PROJECT_JSON_V0_2.md](formats/PROJECT_JSON_V0_2.md) | Historical：v0.2格式，不是当前reader/writer契约 |
| [PROJECT_JSON_V0_1.md](formats/PROJECT_JSON_V0_1.md) | Historical：v0.1格式，不是当前reader/writer契约 |

历史格式只在调查迁移理由时读取，不随当前功能同步API数量或实施状态。

### 3.3 Program、Editing、Media与Export

| 文档 | 什么时候读 |
| --- | --- |
| [PROGRAM_SEMANTIC_EVALUATION_V0_1.md](program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md) | 共享只读节目语义；§26为独立音频边界，前面章节含linked-only历史 |
| [PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md](program/PROGRAM_CONSUMER_PREFLIGHT_ADAPTERS_V0_1.md) | 共享preflight与Preview/Export adapter、capability和provenance |
| [PROJECT_UNIFIED_HISTORY_V0_1.md](editing/PROJECT_UNIFIED_HISTORY_V0_1.md) | `movix.editing`公开行为、transaction/history及ProjectSession commit边界 |
| [EXPECTED_MEDIA_BASELINE_V0_1.md](media/EXPECTED_MEDIA_BASELINE_V0_1.md) | expected baseline、observation/comparison、batch与Media mutation；§18起为v0.4-only reset边界 |
| [TIMELINE_FILMSTRIP_SAMPLING_V0_1.md](media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md) | Timeline Video Clip filmstrip 的取样映射、样本身份/缓存、有界调度、投影与失效语义 |
| [MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md](media/MEDIA_IMPORT_AND_FILMSTRIP_OPTIMIZATION_PLAN_V0_1.md) | 视频导入快速可用、FULL_SCAN 后台校验、Timeline filmstrip 优先级/缓存/取消优化方案与实施提示词 |
| [TIMELINE_WAVEFORM_SAMPLING_V0_1.md](media/TIMELINE_WAVEFORM_SAMPLING_V0_1.md) | Timeline 音频波形峰值取样、声道/振幅政策、artifact identity/缓存、有界调度、单边/双边 leaf 投影与失效语义 |
| [MEDIA_PROBE_IMPORT_V0_1.md](media/MEDIA_PROBE_IMPORT_V0_1.md) | probe/import、cadence、display、binding与Asset原子导入 |
| [AUDIO_PLAYBACK_RESOLUTION_V0_1.md](media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md) | sample grid、PTS、resampler phase与§13 source-independent decoder |
| [AUDIO_MIX_CONTROLS_V0_1.md](media/AUDIO_MIX_CONTROLS_V0_1.md) | Audio Element 电平/声道、Track 总电平、Clip 头尾淡入淡出、共享 DSP、消费进度 meter 与正式编辑入口 |
| [LOCAL_SPEECH_TRANSCRIPTION_V0_1.md](media/LOCAL_SPEECH_TRANSCRIPTION_V0_1.md) | 本机语音转写：固定 revision 的模型 catalogue、按需下载/逐文件校验/原子发布、离线语义、共享解码与源时间映射、cue 时间戳规则、失败词汇、数据边界、实测与默认模型依据 |
| [VOICEOVER_RECORDING_V0_1.md](media/VOICEOVER_RECORDING_V0_1.md) | 麦克风旁白录音：设备适配、候选 WAV 的 owner/位置/发布与清理、Media admission、显式时间线放置与失败语义 |
| [MEDIA_FAVORITES_V0_1.md](media/MEDIA_FAVORITES_V0_1.md) | 用户级收藏身份/持久格式/失败边界、Media Panel 星标与过滤；§6 记录未交付的卡片试听边界 |
| [MEDIA_BINS_AND_ASSET_METADATA_V0_1.md](media/MEDIA_BINS_AND_ASSET_METADATA_V0_1.md) | 受控层级素材箱的 owner/层级/顺序/命名、Asset 单一归属、浏览范围语义、删除提升政策、display name/notes/tags 覆盖、导入归属、命令与验收 |
| [PROGRAM_CANVAS_COMPOSITOR_V0_1.md](media/PROGRAM_CANVAS_COMPOSITOR_V0_1.md) | `movix.media` 唯一共享 Program Canvas compositor 公共纯值边界；像素语义由 Effects Contract §6 拥有 |
| [EXPORT_PLAN_V0_1.md](export/EXPORT_PLAN_V0_1.md) | ExportPlan、preset、segment、CFR/audio grid与source revision |
| [EXPORT_BACKEND_V0_1.md](export/EXPORT_BACKEND_V0_1.md) | profile/spec/capability、颜色、PyAV backend、MP4验证与原子发布 |
| [EXPORT_COORDINATION_V0_1.md](export/EXPORT_COORDINATION_V0_1.md) | job identity、state/progress、worker、cancel/retry/close与Qt导出协调 |
| [DELIVERY_QUEUE_AND_REPORT_V0_1.md](export/DELIVERY_QUEUE_AND_REPORT_V0_1.md) | FC-08 交付用途/preset、显式 In/Out、冻结请求、当前会话队列、多文件成片+SRT、Retry/新目标、近期摘要与完整报告 |

### 3.4 Effects / Compositing 与 Color

| 文档 | 什么时候读 |
| --- | --- |
| [EFFECTS_COMPOSITING_CONTRACT_V0_1.md](effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) | Clip Transform + Opacity/blend 多层合成、effect stack/mask、transition 与编辑/静态重置契约；当前验收状态见 Context |
| [COLOR_MANAGEMENT_CONTRACT_V0_1.md](color/COLOR_MANAGEMENT_CONTRACT_V0_1.md) | 第一代 SDR/BT.709 输入颜色事实与解释、Clip 基础校色、Reset/Bypass、三种 Program scopes、处理顺序与 Preview/Export 一致性 |
| [TITLES_GRAPHICS_CONTRACT_V0_1.md](titles/TITLES_GRAPHICS_CONTRACT_V0_1.md) | Title/Lower Third/Graphic 持久模型、Fade 政策、Program 图层、共享 Rust 图文光栅化、字体可靠性与 Burn-in 阻塞语义 |
| [CAPTION_EDITING_SRT_CONTRACT_V0_1.md](captions/CAPTION_EDITING_SRT_CONTRACT_V0_1.md) | Caption Track/cue/统一样式/主要轨、SRT 毫秒↔帧政策、导入候选、字体可靠性、共享光栅化、Burn-in 与 SRT sidecar 语义与错误码 |

### 3.5 App、Workspace与Preview

| 文档 | 什么时候读 |
| --- | --- |
| [WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md](app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) | Workspace、ProjectSession、runtime identity、path registry、生命周期、Command Router与§27 Project Format错误 |
| [AV_PREVIEW_COORDINATION_V0_1.md](app/AV_PREVIEW_COORDINATION_V0_1.md) | A/V transport、clock/device/decoder ports、buffer/sync、EOS、error与close；§24为独立音频 |
| [LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md](app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md) | Diagnostics runtime、redaction、四profile、local sinks与typed consumer；§38为consumer接受记录 |
| [AI_CANDIDATE_EDIT_PLAN_V0_1.md](ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md) | AI 候选的闭合格式：顺序粗剪（生成上下文、逐段校验与确定性放置）、非空时间线增量编辑（授权时间线上下文、七种操作、确定性展开、审阅/预览/Apply/Undo 与失效）与 Chat 编辑命令（Direct edit：闭合命令、冻结本地 selection/playhead、确定性展开与直接写入）；预览与提交同源、失效与生命周期 |
| [AI_VISUAL_ASSET_ANALYSIS_V0_1.md](ai/AI_VISUAL_ASSET_ANALYSIS_V0_1.md) | AI 授权代表帧分析：图像授权与预览披露、视觉服务路径与官方证据、基础/变化补充/局部二次分析抽样与时间映射、预算与缓存版本、本地场景变化提示、闭合分析结果与本地证据校验、局部请求生命周期与结果合并、会话失效、与 Rough cut 的只读依据关系 |
| [PROJECT_RECOVERY_V0_3.md](app/PROJECT_RECOVERY_V0_3.md) | 恢复候选 owner、来源链身份与持久链 token（`RecoverySource`）、目录/manifest 格式 v3、状态机、保护时序与期限降级、可用性驱动的保留与清理顺序、Save/Close/Discard/Exit 协作、恢复入口与删除范围证明 |
| [DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md](app/DESKTOP_APPLICATION_ENTRY_WELCOME_V0_1.md) | 正式入口、bootstrap、Welcome、Debug handoff与Qt composition；§3.4 统一 console 命令修订（CLI/MCP 同一命令） |
| [HEADLESS_AUTOMATION_CLI_MCP_V0_1.md](app/HEADLESS_AUTOMATION_CLI_MCP_V0_1.md) | 无界面 surface：唯一 `movix` 命令、CLI `--json`/退出码、本地 stdio MCP、有类型操作、批处理/另存/校验/预览/导出边界 |
| [DOCUMENT_LIFECYCLE_V0_1.md](app/DOCUMENT_LIFECYCLE_V0_1.md) | Historical / Superseded：旧单DocumentSession，不是当前session/lifecycle契约 |
| [COMMAND_ROUTING_V0_1.md](app/COMMAND_ROUTING_V0_1.md) | Historical / Superseded：旧Router，不是当前command契约 |

## 4. 数据结构与状态模型导航

数据按领域owner进入§3，不另建全局 `DATA_STRUCTURES` 或 `MODELS` 大全。Project/Timeline/Time见Core，transaction/history见Editing，session/command/continuation见Workspace，节目贡献见Program，媒体证据见Media，运行任务见Preview/Export，日志与脱敏见Diagnostics。

ViewModel与Qt投影见对应Architecture和测试，不进入Project真相。字段、枚举、revision、错误和continuation只在其owner Contract定义，本索引不复制。

## 5. Architecture与阶段Plan

| 文档 | 设计范围 |
| --- | --- |
| [MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md](architecture/MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md) | Accepted：Workspace/per-tab session、runtime与composition |
| [MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md](architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) | Accepted：Theme/layout与Workspace；§5.4.1 通用消息弹窗开发接入规则；§20.16 Media shell、§20.17 i18n、§20.18 Timeline视觉行为与验收记录、§20.19 Media Panel 卡片网格与悬停详情 |
| [MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md](architecture/MOVIX_V2_TIMELINE_RENDERING_ARCHITECTURE_V0_1.md) | Accepted：Widgets壳、Qt Quick Timeline、immutable projection、输入/viewport与资源边界 |
| [MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md](architecture/MOVIX_V2_DESKTOP_WINDOW_CHROME_V0_1.md) | Accepted：Window Chrome、Windows native state与Qt投影 |
| [MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md](architecture/MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md) | Proposal：AI剪辑Agent调查结论、候选计划/预览/接受/导出闭环与分期；不替代AI Product/Contract |
| [MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md](architecture/MOVIX_V2_DESKTOP_WELCOME_RECENT_COMPACT_MENU_V0_1.md) | Accepted：Welcome、Recent与Compact Menu设计 |
| [MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md](architecture/MOVIX_V2_SEQUENCE_PROGRAM_ARCHITECTURE.md) | Accepted：Sequence/Program、统一history、共享evaluation与§19独立音频 |
| [PREVIEW_RESPONSIVENESS_PLAN.md](app/PREVIEW_RESPONSIVENESS_PLAN.md) | Preview 拖动/播放响应专项：分项归因、优化顺序与分层验收（计划，非性能契约） |
| [MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md](architecture/MOVIX_V2_EFFECTS_COMPOSITING_ARCHITECTURE_V0_1.md) | Effects/Compositing 长期 owner、静态 Transform 首批范围、共享 compositor 与原子切换；当前验收状态见 Context |
| [MOVIX_V2_COLOR_MANAGEMENT_ARCHITECTURE_V0_1.md](architecture/MOVIX_V2_COLOR_MANAGEMENT_ARCHITECTURE_V0_1.md) | Color 长期 owner、输入事实/解释、唯一处理顺序、共享 compositor 边界、scopes 生命周期与关键取舍 |
| [MOVIX_V2_PORTABILITY_STRATEGY.md](architecture/MOVIX_V2_PORTABILITY_STRATEGY.md) | desktop-first的平台与未来移动边界 |
| [MOVIX_V2_ARCHITECTURE_V0_2.md](architecture/MOVIX_V2_ARCHITECTURE_V0_2.md) | Historical：v0.2模块架构 |
| [v0.3](architecture/MOVIX_V2_V0_3_PLAN.md)、[v0.4](architecture/MOVIX_V2_V0_4_PLAN.md)、[v0.5](architecture/MOVIX_V2_V0_5_PLAN.md)、[v0.6](architecture/MOVIX_V2_V0_6_PLAN.md)、[v0.7](architecture/MOVIX_V2_V0_7_PLAN.md)、[v0.8](architecture/MOVIX_V2_V0_8_PLAN.md)、[v0.9](architecture/MOVIX_V2_V0_9_PLAN.md)、[v0.10](architecture/MOVIX_V2_V0_10_PLAN.md)、[v0.11](architecture/MOVIX_V2_V0_11_PLAN.md) | 已完成阶段的设计、拆分与历史证据 |
| [MOVIX_V2_V0_12_PLAN.md](architecture/MOVIX_V2_V0_12_PLAN.md) | 历史阶段包络，旧单活动composition已被Workspace路线替代 |

Accepted设计不代表其中所有能力已实现；当前能力摘要只在Context维护。历史批次的文件清单不是未来实现范围。

## 6. ADR

| 文档 | 长期决定 |
| --- | --- |
| [ADR-0001](adr/0001-desktop-playback-backend-and-master-clock.md) | 桌面playback backend与master clock |
| [ADR-0002](adr/0002-desktop-export-codec-provider-and-distribution.md) | Export codec provider与分发责任 |
| [ADR-0003](adr/0003-workspace-per-tab-session-and-composition-ownership.md) | Workspace/per-tab session与composition ownership |
| [ADR-0004](adr/0004-sequence-aggregate-and-shared-program-evaluation-ownership.md) | Sequence aggregate与共享Program evaluation ownership |
| [ADR-0005](adr/0005-spectrum-visual-and-fluent-window-behavior-authority.md) | Spectrum可见UI与Fluent/Windows窗口行为职责 |
| [ADR-0006](adr/0006-pre-release-breaking-cutover-compatibility-policy.md) | 唯一首次发布前兼容政策 |
| [ADR-0007](adr/0007-widgets-shell-qt-quick-timeline-renderer.md) | Widgets壳与唯一Qt Quick Timeline embedding、RHI及替换条件 |
| [ADR-0008](adr/0008-composite-clip-element-aggregate.md) | 复合 Clip 聚合根与 Element 组成模型（取代 AVClipLink 与 V/A Track 配对） |
| [ADR-0009](adr/0009-local-rust-engine-and-ai-relay-boundary.md) | 本地Rust共享引擎、简化移动操作表面与AI relay边界 |
| [ADR-0010](adr/0010-rust-program-preview-video-decode-backend.md) | Historical / Superseded：未实施的视频物理session单点Rust切换提案 |
| [ADR-0011](adr/0011-independent-contribution-program-preview-engine.md) | Accepted：独立视频与0..N音频贡献驱动的本地Program Preview执行边界 |
| [ADR-0012](adr/0012-caption-text-layout-and-shared-rasterizer.md) | Accepted：Caption 文字排版/光栅化依赖（Rust `cosmic-text`）与 Preview/Export 共享渲染边界 |

ADR记录长期选择、重要取舍与替换条件，不保存当前进度或逐批测试结果，不自动授权实现或Git操作。

## 7. 文档维护与目录

维护规则由根 `AGENTS.md`拥有。已有领域内的普通实现无需修改本索引；只有文档新增/移除、导航位置或职责变化时才更新链接。小任务不新建设计文档，当前状态只更新Context摘要，证据保留一次并链接。历史文档不随新功能滚动更新。

### 人工测试清单

| 文档 | 用途 |
| --- | --- |
| [2026-11-13 基础手动闭环验收快照](../tests/manual_smoke/2026-11-13-manual-editing-baseline.md) | 基线 `42ef68a` 上的领域聚焦验收快照：正式入口 New→导入→落轨→编辑→Preview→Undo/Redo→Save→Reopen→真实 Export 链路、各领域批量结果、能力验收表、F1–F5 发现、未决项与环境 `DEFERRED` 清单；明确不代表全量通过 |
| [2026-10-21 Clip 复制 / 粘贴 / 副本](../tests/manual_smoke/2026-10-21-clip-copy-paste.md) | Timeline Clip Copy / Paste / Duplicate 的自动证据范围（Core/editing/Router/真实 Workspace/真实 Export/i18n）、未覆盖边界与正式入口人工验收清单 |
| [2026-10-29 Lottie 渲染选型](../tests/manual_smoke/2026-10-29-lottie-renderer-selection.md) | 动态贴纸受控渲染接口选型的实测证据：当前 Git 版 `dotlottie-rs` 的版本/构建/接口复核、与生产 `thorvg-sys` 路线的同条件逐字节比较、引擎静默忽略特性的更正、并发崩溃矩阵、受控边界（`file-io` 可关断性）与未覆盖边界 |
| [2026-11-12 Program timecode 读数与位置输入](../tests/manual_smoke/2026-11-12-source-monitor-timecode.md) | `PM-REQ-051`/`052`/`054`/`055`/`057`/`058` 的自动证据范围（唯一 timecode owner 的纯值、真实 Program Monitor 控件、真实 Workspace 语义 Driver、Source 记录时间与 source 读数边界、i18n）、媒体内嵌 timecode 与 drop-frame 的未实现边界，以及物理窗口 `DEFERRED` 复验清单 |
| [2026-10-31 Timeline Clip 交互与显示对照图](../tests/manual_smoke/2026-10-31-timeline-clip-interaction/README.md) | 特效合法/拒绝落点、转场普通/选中/拖动、复合 Clip 音量线的真实 Workspace 改造前后截图（HEAD `9e9e143` 源码快照 vs 当前工作树，同一窗口/缩放/裁切）与复现脚本；offscreen 不替代物理窗口/DPI/声音证据 |
| [2026-11-04 新片段画布适配与显式完整显示/铺满](../tests/manual_smoke/2026-11-04-frame-size-fit/README.md) | 同一真实 160×96 素材在空 Timeline 落地的真实 Workspace 对照：改造前 `scale = 1`（原尺寸居中）与改造后自动 `45/4` 完整显示、显式铺满画布 `12`、再回到完整显示，含复现脚本与证据边界 |
| [2026-11-03 统一转场块](../tests/manual_smoke/2026-11-03-transition-block/README.md) | 参考“叠化”块作为三种转场统一呈现与交互标准的真实 Workspace 证据：真实素材缩略图、默认视野与 1× 视野、选中/主体拖动/边缘拖动/拒绝原因截图，以及拖入→选中→主体移动→边缘改时长→Undo 的自动证据 |
| [2026-11-02 剪映录屏对齐对照图](../tests/manual_smoke/2026-11-02-jianying-ui-align/README.md) | 功能库卡片比例/拖动反馈、转场 seam block 几何与中心标识、窄块命中、Inspector 时长滑杆的真实 Workspace 改造前后截图（HEAD `5a73d76` 源码快照 vs 当前工作树，同一窗口/缩放/裁切/字体目录）与复现脚本 |
| [2026-11-02 Linux 目标环境闭环](../tests/manual_smoke/2026-11-02-linux-target-environment.md) | 锁定单一环境的 Linux 闭环证据：Debian 13 trixie x86_64 / WSL2 / WSLg 的构建与 provider 固定、`cargo test` 与目标环境完整 pytest 结果及逐项 skip 原因、本轮修复的平台问题、以及正式桌面/物理声音/DPI/性能/发行版矩阵的 `DEFERRED` 边界与复验步骤 |
| [2026-11-02 Video/Audio Track Add](../tests/manual_smoke/2026-11-02-track-add-audio.md) | Video/Audio Track Add 正式入口（含无轨头的空 Timeline 建轨）的自动证据范围、正式入口人工验收清单，以及物理窗口/DPI/native 菜单/声音的 `DEFERRED` 边界 |
| [2026-10-29 动态贴纸与卡片试听验收](../tests/manual_smoke/2026-10-29-animation-stickers.md) | TGC-UC-003 与 MA-UC-002 的交付证据：受控 Lottie 资源/真实帧预览/Program/Preview/Export、三态失效与卡片试听互斥；正式物理 DPI/音箱/性能仍 `DEFERRED` |
| [2026-10-23 Project Recovery](../tests/manual_smoke/2026-10-23-project-recovery.md) | 恢复保护的产品闭环自动证据（存储/调度/真实 Workspace/跨进程异常退出/i18n）、失败注入结果与未覆盖的物理环境边界 |
| [2026-10-22 Titles / Graphics 首次 P1](../tests/manual_smoke/2026-10-22-titles-graphics.md) | Title/Lower Third/Graphic 的 Core/codec/editing/Program/共享渲染/Export 自动证据范围与未覆盖边界 |
| [2026-10-18 产品后续工作人工 smoke](../tests/manual_smoke/2026-10-18-product-followthrough.md) | Transform/Opacity/Preview 复审、媒体组合筛选、导出常规覆盖与 Element/Track 音频控制及 meter 的累计正式入口验收 |
| [2026-10-20 字幕编辑与 SRT 交付](../tests/manual_smoke/2026-10-20-caption-srt.md) | Caption 自动验收范围（真实 Workspace 控件、Preview 像素、Export 真实 backend、SRT sidecar）与未覆盖的物理 GUI 边界 |
| [2026-09-07 人工 smoke](../test/人工smoke/2026-09-07.md) | SSH 工作后的本地 Windows 操作步骤、结果填写与累计延期项 |
| [2026-09-13 Program 多音频混音](../test/人工smoke/2026-09-13-program-audio-mixer.md) | Program Preview / Export 多贡献混音、mute/solo、seek/EOS 与 Export 核对的本地 Windows 物理声音验收 |
| [2026-09-13 Media Panel 拖放放置](../test/人工smoke/2026-09-13-media-panel-drop.md) | Media Panel → Timeline 直接拖放放置的正式 Windows 物理 console 验收 |
| [2026-09-14 Media Panel 拖放真实鼠标修复与有界诊断](../test/人工smoke/2026-09-14-media-panel-timeline-drag-fix.md) | 真实鼠标拖放失败的本机真实输入证据边界、`media_drop_lifecycle` 有界诊断与正式复验步骤 |
| [2026-09-13 Media Import Debug 诊断](../test/人工smoke/2026-09-13-media-import-debug-diagnostics.md) | 正式 `movix --debug` 下 Media Import/Stream Probe typed 失败与完成事件的本地 Windows 物理 console 验收 |
| [2026-09-14 Media Panel 卡片网格与悬停详情](../test/人工smoke/2026-09-14-media-panel-grid.md) | Media Panel 统一网格卡片、悬停详情提示、窄面板、选择/焦点、拖放回归与 DPI 的正式 Windows 物理 console 验收 |
| [2026-09-22 Source/Record In-Out 与三点/四点编辑](../test/人工smoke/2026-09-22-source-record-inout.md) | Program Record In/Out/Clear、三点推导、四点结构化拒绝与既有 Insert/Overwrite/拖放回归的正式 Windows 物理 console 验收 |
| [2026-09-15 主轨道与首版磁性剪辑](../test/人工smoke/2026-09-15-main-track-magnetic.md) | 主轨标识/菜单/磁性开关、磁性拖入/Move/Delete/Trim、锁轨拒绝、Undo/Redo 与 Save/Reopen 的正式 Windows 物理 console 验收 |
| [2026-09-15 Workspace Program Preview 与 Settings 面板边界](../test/人工smoke/2026-09-15-workspace-preview-panel-bounds.md) | Settings/Export 切换、最大化/还原、splitter 与布局偏好恢复下 Program Preview 不被遮挡/裁切、fit/居中与 transport 可见的正式 Windows 物理 console 验收 |
| [2026-09-25 连续 Import 可见性、空 Timeline 自由预览与拖放落卡](../test/人工smoke/2026-09-25-media-import-drop-visibility.md) | New → 连续 Import A/B → 空 Timeline 自由预览/落卡 → 多轨切换 → Undo/Redo/Save-Reopen 与 DPI 的正式 Windows 物理 console 验收 |
| [2026-09-26 删除后清空轨道与空 Timeline 主轨顺序追加](../test/人工smoke/2026-09-26-clear-tracks-sequential-append.md) | 空 Timeline 首个素材从 0 秒、后续顺序追加到主轨 EOS、显式副轨放置与“删除最后一个 Clip 后清空全部轨道/主轨身份”的正式 Windows 物理 console 验收 |
| [2026-09-28 Timeline Video Clip filmstrip](../test/人工smoke/2026-09-28-timeline-filmstrip.md) | Timeline 可见 Video/linked Clip 真实连续画面、zoom/scroll 重采样、遮挡/编辑/revision/切标签、缓存驻留与 Preview/Export 竞争的正式 Windows 物理 console 验收 |
| [2026-09-28 Timeline 编辑与视野体验修复](../test/人工smoke/2026-09-28-timeline-editing-viewport-ux.md) | 主轨左拉手恢复、内容缩短后收缩导航范围/修正播放头、默认约5分钟视野与连续播放头线的正式 Windows 物理 console 验收 |
| [2026-09-29 Timeline 音频波形](../test/人工smoke/2026-09-29-timeline-waveform.md) | linked 单边/独立 Audio 双边、静音与失败、Unlink/Undo 不重解码、zoom/scroll、trim/slip、媒体变化与切标签、filmstrip/状态/边框/拉手共存的正式 Windows 物理 console 验收 |
| [2026-09-24 Program Preview 双源硬切与独立音频连续播放](../test/人工smoke/2026-09-24-preview-hard-cut.md) | 双物理文件 V1→V2 硬切画面、无 stale/loading 闪烁、Pause/Resume、切点前后 seek/scrub、编辑/Undo/Redo、切标签/Close 与 A1+A2 连续声音/A-V sync 的正式 Windows 物理 console 验收 |

### 外部参考快照

| 文档 | 用途 |
| --- | --- |
| [Google Python Style Guide snapshot](references/google-python-style-guide/SOURCE.md) | Python前向风格基线；项目领域约束与既有API优先，不自动引入lint/formatter |
| [native/README.md](../native/README.md) | Program Preview 本地 Rust session 的构建、FFmpeg provider 来源/版本/哈希与 PyAV 共存边界 |

`docs/`按 `product/`、`architecture/`、`adr/`、`core/`、`program/`、`editing/`、`effects/`、`color/`、`formats/`、`media/`、`export/`、`app/` 与 `references/`组织。仅当历史材料妨碍导航时考虑归档，不为单个功能机械拆分文档。
