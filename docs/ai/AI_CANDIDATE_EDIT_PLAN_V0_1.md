# AI Candidate Edit Plan（粗剪与非空时间线增量编辑）契约 v0.2

## 1. 状态、owner 与范围

- 状态：**Accepted**。§1–§8 为顺序粗剪（2026-11-19 交付，v0.1）；§9 为非空时间线增量编辑候选（2026-11-22 交付，v0.2）；§10 为助手剪辑模式与受控任务编排（2026-11-23 交付，v0.3）；§13 为 Chat 编辑命令（Direct edit，2026-11-26 交付）。本契约拥有两种 AI 候选格式、本地绑定、验证与失效不变量；用户可观察行为由 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md) 拥有，实施顺序与证据由 [AI 剪辑 Agent 开发计划](../architecture/MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md) 拥有。
- 实现 owner：`movix.app._ai_candidate_plan`（私有模块，`__all__ = ()`）拥有身份、拒绝词汇、每标签候选运行时、预览/提交与失效语义；增量格式的上下文、闭合解析、确定性展开与审阅投影由其私有同级模块 `movix.app._ai_incremental_candidate` 拥有，二者是同一个候选 owner，不是两个 owner。生产 consumer 有三个，且只有三个：真实 Assistant 面板（生成/审阅入口）、`WorkspaceCommandRouter` 的 `EDIT_APPLY_AI_CANDIDATE`（唯一提交入口）与每标签 Program Monitor 的隔离候选预览。没有测试专用生产入口。§10 的剪辑模式任务是同一面板内的步骤编排（owner 为私有 `movix.app._ai_edit_task`），它经同一生成上下文、同一候选 owner、同一预览与同一 Apply 通道工作，因此不新增第四个 consumer、第二 writer 或第二 owner。
- 本轮范围：一条视频 Media 轨上的顺序硬切（§1–§8）；对**已有内容**的时间线提出第一批低风险、可审计的结构操作（§9：删除 Clip、删除 Clip 内区间、裁剪头尾、保留/删除候选集、同轨移动、显式闭合空隙），一次候选一次事务、一次 Undo；以及把这两种候选与已授权代表帧分析编排成“一句话启动现有闭环”的剪辑模式任务（§10）。
- 非目标：声音内容理解/ASR、整段视频上传、contact sheet 之外的内容理解、RAG、多 Agent、工具/脚本执行、转场、特效、变速、字幕、配乐、自动导出、候选持久化与重启恢复、多候选并行；增量候选另有 §9.9 的非目标（整条重排、多轨重混、Partial Accept、跨 Sequence 等）。
- 已授权的代表帧分析（[AI 授权代表帧分析契约](AI_VISUAL_ASSET_ANALYSIS_V0_1.md)）可以作为**只读输入**进入两种候选的生成上下文；它不改变任何响应格式、校验或 Apply 语义。

本模块不新增第二套 Clip/Track/时间模型：候选复用 Core `Time`/`FrameRate`/`TimeRange`、`PlacementComponent` 与既有 app placement 的 frame-size 默认，落地复用 `movix.editing` 的既有操作（`AddTrackEdit`/`PlaceClipsEdit`/`SetMainMediaTrackEdit`，以及 §9 的 `DeleteClipEdit`/`TrimClipStartEdit`/`TrimClipEndEdit`/`SplitClipEdit`/`MoveClipEdit`/`MoveClipsEdit`）。

## 2. 生成请求上下文（离开设备的数据）

`AiCandidateContext` 是一次生成请求的唯一冻结值：

```text
binding          本地身份与授权（见 §3），不发送给服务商
scope            本次授权的读取范围（selection / project）
assets[]         已授权 Asset 的只读事实（与 §12.7 只读上下文同一字段集）
prompt           一个 system turn：固定规则 + 一个 JSON 数据块；前面的助手身份/能力说明见下文
epoch            sha256("movix.ai.rough-cut.v1\n<revision>\n<JSON>")
```

- JSON 数据块只含：`schema`、`read_only`、`target_sequence`（空标记、edit rate、画布像素、音频策略、起始时间 `0`）、`asset_count`、`fields` 与逐 Asset 事实（稳定 `asset_id`/`stream_id`、显示名、精确秒时长或 `n/d`、媒体类型、已知流事实、tags/notes、持久校验等级）。
- 永不发送：绝对路径、工程保存路径、`file_identity`/大小/mtime、凭据、诊断、媒体字节、缩略图、音视频样本、未授权 Asset、其他标签内容。
- 固定规则要求模型：声明未观看素材、不声称识别内容或精彩镜头、切点是技术方案；顺序即时间线顺序、从 0 连续无空隙、不重复来源区间、不改变速度、不插黑、不越界；时长不足时在 `assumptions` 说明而不是凑时长；不支持项写入 `unsupported`；只返回一个 ```json 代码块。
- 请求的 system turn 由对话 runtime 组装：先放固定的助手身份/能力说明（`movix.app._ai_assistant_identity`，见[开发计划 §14](../architecture/MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md#14-p1-已实现助手身份与当前能力说明2026-11-19-交付)），再接本节的固定规则与 JSON 数据块。身份说明不参与 `epoch`，也不放宽或替代本节的闭合响应格式与校验。
- 预算沿用只读上下文的两条独立上限（40 Asset / 32,000 字符，按实际发送文本计量），超限即 typed 拒绝，不截断。

生成与普通对话共用同一 `AiConversationOwner` 运行时（同一请求生命周期、取消、迟到丢弃、重试），只是携带不同冻结上下文；两者 epoch 不同，因此候选请求不会携带只读聊天的历史，撤销授权后旧素材事实也不会经历史重发。普通 Send 永不解析候选。

### 2.1 已授权的代表帧分析作为生成输入（2026-11-20 追加）

- `build_candidate_request_context(..., analysis=…)` 可以携带一份**已通过本地校验且仍可用**的 `AiVisualAnalysis`。它必须描述与本次候选完全相同的授权素材集合，否则 `UNAUTHORIZED_ASSET`；它不参与授权范围推断，也不改变 `binding`。
- 该分析的 JSON 段只含应用铸造的 `frame_id`、精确 `source_seconds`、逐帧可见内容、素材描述/标签、建议区间、覆盖限制与不确定项。它写入同一个 system turn，并把“未观看素材”口径替换为“已授权的稀疏静态代表帧”口径。
- **响应格式不扩展**：`movix.ai.rough-cut.v1` 保持闭合，模型不得声明证据身份。候选审阅的逐段依据由 `review_candidate` 本地派生（该素材实际发送过的帧、其精确源时间、是否落在该段源区间内），无采样帧落在区间内时明确显示“该切点没有画面依据”。
- 分析不是 Apply 依赖：候选的源区间仍按 §5 逐项校验；分析失效不使候选自动失效，但会让下一次生成退回元数据口径。候选与分析的 epoch 不同，因此任何一方都不会经对话历史携带另一方的授权内容。

## 3. 本地身份、授权与基线

`AiCandidateIdentity` 全部由应用铸造，模型声明一律不作数：

```text
tab_id / session_id / runtime_id / runtime_generation
edit_version = ProjectEditVersion(session, project, sequence, graph, project_revision)
```

`AiCandidateBinding` = identity + `project_id`/`sequence_id`/`graph_id` + `authorized_asset_ids`。`AiCandidateSnapshot` 把 identity 与同一时刻读到的 `Project` 绑在一起，生成、解析与 Apply 复核都用同一个快照。

`resolve_candidate_target(snapshot, scope, selected_asset_ids)` 是唯一允许生成的门：

1. scope 为 `none` → `UNSUPPORTED_MEDIA`；
2. `_target_track_decision`：Sequence 有任何 Clip/Caption cue/Graphics 对象 → `TARGET_SEQUENCE_NOT_EMPTY`；有 main Media 轨则复用；无任何轨则同事务新建一条 MEDIA 轨并设为主轨；其余（例如只有非主轨）→ `TARGET_TRACK_UNAVAILABLE`；
3. 授权集合为空 → `UNAUTHORIZED_ASSET`；没有任何已确认视频流的 Asset → `UNSUPPORTED_MEDIA`。

## 4. 模型响应格式（闭合）

```json
{
  "schema": "movix.ai.rough-cut.v1",
  "segments": [
    {
      "asset_id": "<稳定 Asset 身份>",
      "stream_id": "<该 Asset 已确认的 VideoStream>",
      "source_in_seconds": "0",
      "source_out_seconds": "3",
      "audio": "original" | "silent",
      "note": "可选，≤400 字符"
    }
  ],
  "assumptions": ["..."],
  "unsupported": ["..."]
}
```

- 文档字段闭合：未知字段 → `UNKNOWN_FIELD`；缺必需字段 → `MISSING_FIELD`；类型错误 → `FIELD_TYPE`；`schema` 不等于上值 → `SCHEMA_MISMATCH`；`segments` 为空 → `SEGMENT_EMPTY`；超过 60 段 → `SEGMENT_LIMIT`；notes 超过 20 条或超过 400 字符被拒绝（`NOTE_TOO_LONG`）。
- 自由文本（`segments[].note`、`assumptions[]`、`unsupported[]`）的 400 字符上限只有一条口径：先 `str.strip()`，再以结果长度判定。两端空白不计入也不保留；strip 后为空的 note 视为无备注、strip 后为空的列表项省略。合法文本整段保留（只去掉两端空白），永不截断、不提高上限；超限即 `NOTE_TOO_LONG` 并拒绝整条候选。
- 提取规则只有一条：整个回复中必须恰好存在一个 ```json 围栏块。零个 → `RESPONSE_MISSING`，多个 → `RESPONSE_AMBIGUOUS`，块内不是合法 JSON → `RESPONSE_UNREADABLE`。不做正则猜修、不截断、不丢弃操作、不把普通文本当命令。

## 5. 逐段本地校验与确定性放置

对每一段（失败即整条候选失败，不回退到部分计划）：

| 检查 | 失败 token |
| --- | --- |
| `asset_id` 在授权集合内 | `UNAUTHORIZED_ASSET` |
| `asset_id` 在工程内 | `UNKNOWN_ASSET` |
| `stream_id` 是该 Asset 已确认流 | `UNKNOWN_STREAM` |
| 该流是 `VideoStream` | `UNSUPPORTED_MEDIA` |
| 时间可解析为精确值（`Time.seconds`，接受十进制或 `n/d`）、非负 | `FIELD_TYPE` / `ILLEGAL_RANGE` |
| `out > in` | `ILLEGAL_RANGE` |
| 起止都落在 Sequence edit rate 帧网格上 | `RANGE_NOT_ALIGNED` |
| 起止落在该 Stream 可用区间内（`movix.core._source_mapping.local_source_range`） | `RANGE_OUT_OF_BOUNDS` |
| 同一 `(asset, stream, start, duration)` 只出现一次 | `ILLEGAL_RANGE` |
| `audio` ∈ {`original`,`silent`} | `FIELD_TYPE` |
| `note` 是字符串，strip 后 ≤400 字符（见 §4 唯一口径） | `FIELD_TYPE` / `NOTE_TOO_LONG` |
| 源显示尺寸可证明（`movix.app.placement.placement_video_transform`） | `MEDIA_DISPLAY_UNKNOWN` |

时间语义有两个唯一来源，不在此重复实现：

- **帧对齐**：Sequence `edit_rate` 网格，判定使用 Core `FrameRate.is_aligned`；窗口端点政策沿用 `movix.app._frame_time`（起点保留、时长向下取整到整帧）。
- **Asset presentation → Stream-local**：Core `local_source_range`；本模块只做边界检查，从不改写区间。

确定性放置：`record_start(0) = 0`，`record_start(i+1) = record_start(i) + duration(i)`；`total_duration = Σ duration`。Clip/Element 身份在解析时一次铸造（`ai-clip-*`/`ai-video-*`/`ai-audio-*`），预览与提交复用同一批值，`video_transform` 在同一时刻冻结（frame-size 默认）。`original` 段落的音频组件按 Asset 自身流顺序加入；`silent` 段落只有视频组件。

## 6. 编译、预览与提交（同一来源）

`candidate_edit_operations(plan) -> tuple[ProjectEditOperation, ...]` 是候选唯一的操作批：

```text
[AddTrackEdit(kind=MEDIA, name=track_name, track_id=<frozen>)]      # 仅当需要建轨
[PlaceClipsEdit(components, clip_id, name, track_id, at=record_start, primary_element_id)] × N
[SetMainMediaTrackEdit(track_id)]                                   # 仅当需要建轨
```

- **预览**：`candidate_preview_project(plan, project)` = `movix.editing.build_edit_candidate(project, operations)`，即提交同一批操作所用的同一实现。该 Project 值是隔离的副本：不保存、不进入 Session、不成为工程真相。
- **提交**：`build_candidate_edit_request(plan, expected=identity.edit_version)` 形成一个 `ProjectEditRequest`，经 `CommandId.EDIT_APPLY_AI_CANDIDATE` 与 `ApplyAiCandidateCommandPayload` 由唯一 Router 复核版本后提交给 `ProjectSession.editing`。失败 → Project/history/dirty/revision 全不变；成功 → 一条 history（`name="AI rough cut"`），一次 Undo 整份撤销、一次 Redo 恢复同一结果。
- 预览接入既有 Program Monitor：`_WorkspacePreviewRuntime.enter_candidate_preview(project)` 用同一个 admission/preflight/Program 编译/解码/合成栈显示候选值，并在舞台徽标上持续标记候选。候选预览期间 Monitor 属于候选：定位与播放/暂停只推进候选自身的 coordinator，不切换真实 Program 的播放意图；不发布本标签的 Program 位置、不允许封面捕获；Record In/Out/清除在**按钮可用性与执行边界两层**都被拒绝——按钮置灰只是诚实的 affordance，执行边界才是保证，迟到或程序化的请求同样不改变正式 record range。退出（拒绝/替换/应用/Project 变更/关标签）后强制重新 admission 真实工程并恢复正式 record range 的投影与可用性。候选不启动 Export。

## 7. 失效与生命周期

> 本节 2026-11-26 修订失效判据：**用依赖事实相等替代 `project_revision` 相等**。旧文字（“`edit_version`（含 `project_revision`）一致”“工程或素材变化后候选标为不可应用”）作为历史理解保留在 §10.4/§11.4 的引文里，不再作为当前规则。修订起因是导入后的后台媒体完整校验通过唯一编辑事务提交 `SetAssetMediaValidationEdit`，使 revision +1 而 Sequence/Timeline/Clip 结构不变，旧判据因此把证据等级提升误判成“用户改了工程”，使已确认的 Edit 任务与候选一起 `STALE`、自动 Apply 被拦下、时间线一条 Clip 都写不进（[Media Probe / Import §9–§10](../media/MEDIA_PROBE_IMPORT_V0_1.md#10-性能对齐与-retained-observation-cache2026-11-04-交付)）。

`AiCandidateOwner`（每标签一个，session-only）持有最多一个候选：

```text
present(plan)            换成新的、已验证的候选
refresh(snapshot)        用给定快照重算可用性并推进基线簿记（不悄悄复活）
invalidate(code)         失败/拒绝/显式失效
begin_apply(candidate)   预留唯一一次 Apply，重复返回 APPLIED
mark_applied / mark_apply_failed
reject / clear / close
```

失效判据只有一份：`validate_candidate_binding_against(binding, snapshot)` 比较冻结授权与当前工程的**依赖事实**（`AiCandidateDependencyFacts`），`validate_candidate_against(plan, snapshot)` 在此基础上再逐值比较候选自己的操作值。两者都不读 `project_revision`：

- tab/session/runtime/generation 身份与 Project/Sequence/Timeline 身份一致；
- `edit_rate`/`canvas` 一致；
- 目标轨决定一致（复用同一 main 轨或仍可新建同一 `track_id`）且目标仍无内容；
- 授权 Asset 仍在工程内，其**已确认 Stream**（video 与 audio）的身份、`duration`/`presentation_offset`/`frame_rate`/`display_transform` 与 `expected_media_baseline`、以及展示名（Clip 名取自它）一致；Relink/Replace/Stream Reselect 改变的位置身份与确认集合也属于事实；
- 未确认 Stream 不是依赖事实：候选只能放置已确认 Stream（`_resolve_components` 只读它们），因此未确认 Stream 的异步出现、替换或观测变化一律不使任务/候选失效；
- 每段流仍已确认、区间仍合法、frame-size 默认与冻结 component 逐值相同；
- 非空时间线增量候选另有 Track/Clip 结构与锁定/同步锁事实，并在 Apply 前重新展开为逐值相同的操作批。

**未观测 cadence 不是事实**：`FULL_SCAN_PENDING` 的 Stream 没有已否决的时长/偏移限制，因此未观测的 `frame_rate`/`frame_rate_mode`（以及 baseline 里的 cadence 字段）与任何观测值相容，这与媒体 owner 自己的规则一致（完整校验只允许证明 cadence，其余事实必须逐值相同）。已观测 cadence 之间的改变仍然是改变。

**允许的基线簿记**：当且仅当依赖事实逐值相等时，`refresh_candidate_plan` 把冻结的 `edit_version` 与捕获的事实前进到当前快照，并重新派生粗剪的 `warnings`（`media_verification_pending`）。段、Clip 身份、源区间、record 区间、音视频策略与所有时间值一律逐值不变；不做内容 rebase，不重排，也不新增第二候选、pending 状态或第二套判据。Edit 任务侧的冻结目标用同一判据复核（`binding_matches_target`/`validate_candidate_binding_against`），因此任务不会因为纯证据提交被结束，而依赖事实真正变化时仍投影 `STALE` 且零副作用。

生命周期边界：

- 候选只属于原标签会话；切标签不迁移，其他标签不显示、不可应用；关标签即丢弃（`AiCandidateOwner.close()`），迟到响应零副作用。
- 候选不进入 Project JSON、history、dirty、revision、Recovery、Export 或跨重启缓存；保存重开只恢复已应用的 Core 工程内容。
- 依赖事实变化后候选标为不可应用（`STALE` 或具体退回码），仍可审阅但 Apply 不可用；用户只能基于当前工程重新生成，不做内容 rebase。仍会失效的例子：Stream 时长/帧率（两个已观测值之间）/presentation offset/display transform/baseline 改变、授权素材被 Relink/Replace/Reselect 或移除、Timeline 结构或 Clip 区间改变、目标轨被锁或已非空、Sequence/Timeline 身份或 `edit_rate`/`canvas` 改变、任务被替换/取消/关闭。
- 生成失败（非法响应/超时/网络）与"按当前工程重新生成"是不同动作：Retry 只在冻结输入仍与当前绑定一致时重发同一请求；Regenerate 用当前工程与当前授权新建请求。

## 8. 验证入口

- `tests/app/test_ai_candidate_plan.py`：上下文/预算/授权、提取与严格解析矩阵、非法时间与越界、重复区间、段数上限、放置确定性、预览与提交同源（`build_edit_candidate` 与操作批）、失效矩阵（逐项覆盖 revision-only 提交不失效、`refresh_candidate_plan` 只推进基线簿记、Stream 时长/帧率/偏移/display transform/baseline/Relink/改名仍 `STALE`）、owner 单次 Apply/拒绝/关闭、失败批次的零副作用。
- `tests/app/test_ai_conversation_candidate_context.py`：候选上下文是一个 system turn、与只读上下文互不携带历史、Retry 复用冻结上下文。
- `tests/ui/test_qt_workspace_assistant_candidate_semantic.py`：真实 Workspace/语义 Driver 的普通 Send 只读、显式生成、审阅摘要、隔离预览（工程零变化、Program 位置不发布）、一次事务 + 一次 Undo/Redo、重复 Apply 拒绝、非空 Sequence 拒绝与指导、Project 变化后失效、标签隔离与迟到结果、失败后 Retry 恢复、取消不产生候选、保存重开只留已应用内容、zh_CN 与小窗口可达。
- `tests/ui/test_qt_workspace_assistant_candidate_media_semantic.py`：真实媒体（可解码、逐帧画面可区分）经真实 Workspace 控件生成并进入候选预览，只在 provider 边界注入 Fake。断言候选区间对应的实际解码画面（按采样像素识别源帧，验证第二段的源偏移）、候选内定位与播放推进、预览期间 Project/history/dirty/revision/已发布 Program 位置不变、退出后正式（空）Program 与观察恢复；并断言 Record In/Out/清除在按钮层禁用、在面板生产信号层仍被执行边界拒绝，退出后正式 record range 与其可用性恢复、正常记录动作可用。
- 备注边界：解析侧 `test_segment_note_is_bounded_and_kept_whole` 与 `test_plan_notes_are_bounded_and_kept_whole` 覆盖 400/401 字符、两端空白口径、空文本省略、合法文本完整保留与列表 20 条上限。

## 9. 非空时间线增量编辑候选（2026-11-22 交付）

### 9.1 请求类型、owner 与用户结果

- 增量编辑是**第二种显式候选请求类型**，不是普通聊天，也不是粗剪的放宽：Assistant 面板有两个独立入口（`Rough cut` / `Suggest edits`），只有后者会携带时间线授权上下文并解析 `movix.ai.timeline-edit.v1`。普通 Send 永不解析任何候选；两种候选各有自己的冻结上下文与 epoch，任一方都不会经对话历史携带另一方的授权内容。
- 一个标签仍只有一个候选 owner（`AiCandidateOwner`）与一种呈现状态：`plan` 是 `AiCandidatePlan | AiIncrementalPlan`，同一时刻最多一个候选，因此粗剪与增量候选不能同时被审阅或应用。预览、Apply、Undo/Redo、失效与关闭语义共用同一实现。
- 用户结果（Product 侧为 `AIE-REQ-019`/`020`/`021` 的已交付子集）：在已有时间线上提出增量要求 → 显式授权当前时间线与必要素材/Clip 元数据 → 得到严格闭合的候选操作 → Movix 本地逐项校验 → 审阅逐项影响 → 隔离预览 → Apply 一次事务写入 → 一次 Undo/Redo 整体恢复。

### 9.2 授权上下文（离开设备的数据）

`AiIncrementalContext` 是这次请求唯一的冻结值；`binding` 是本地身份（`AiIncrementalBinding` = `AiCandidateIdentity` + Project/Sequence/Timeline 身份 + 授权 Clip/Track/Asset 集合），不发送给服务商。

payload 只含以下字段（未知字段不可由模型添加）：

```text
schema = "movix.ai.timeline-edit.v1"
read_only = true
authorization_id        冻结上下文的内容身份（模型必须原样回显）
target                  project_id / sequence_id / timeline_id / editing_version /
                        edit_rate / canvas 像素
authorized              clip_ids / track_ids / asset_ids（唯一可修改集合）
track_count / clip_count
tracks[]                track_id、name、kind、locked、sync_locked、order、clip_count
clips[]                 clip_id、track_id、track_name、name、
                        record_start_seconds、record_duration_seconds、
                        has_video、has_audio、validation_state、elements[]
elements[]              element_id、kind、asset_id、stream_id、
                        source/clip 的 start/duration（精确秒文本）
assets[] / analysis     **仅当**用户显式授权了素材范围（§12.7）或附带已校验代表帧分析
```

- 永不发送：绝对路径、工程保存路径、`file_identity`/大小/mtime、凭据、诊断、媒体字节、缩略图、音视频样本、未授权 Asset、其他标签内容。
- **不发送**：当前播放头、视口、Timeline UI 状态（它们不是剪辑依据）；本版也不发送 Timeline 选择状态——模型只能用 `clip_id` 明确点名 Clip，Movix 不把"当前选中"当作隐式授权。
- 冻结项：tab/session/runtime/generation、Project/Sequence/Timeline、`ProjectEditVersion`、授权 Clip/Track 集合与逐 Clip/Element 结构、相关素材与分析上下文、请求身份。`authorization_id` 是该时间线/Clip 事实的内容摘要，因此"改变选择、编辑工程、切标签、关标签或媒体事实变化"都会使冻结值不再匹配。摘要按 §7 的依赖事实口径计算：Clip 的证据等级（`validation_state`）不在其中，因此后台媒体完整校验提交不会让迟到答案被判 `STALE`；`target.editing_version` 仍是请求冻结时的 revision，模型回显校验不变。
- 预算：≤120 个已授权 Clip，payload 文本 ≤60,000 字符；超限是 typed 拒绝（`TIMELINE_CONTEXT_LIMIT`），不截断、不静默丢弃。
- **发送前可见说明**：输入区常显素材范围、服务商与时间线发送摘要；同一面板的“数据与授权”展开完整说明（非逐次弹窗），同时说明普通 Send、素材元数据与 `Suggest edits` 各自发送什么——当前时间线的可编辑轨数与 Clip 数、发送的字段（标识、名称、类型、锁定/同步锁状态、精确 record/source 区间）、服务商 endpoint，以及这对 Send/粗剪/增量候选都不上传媒体文件、缩略图、音视频；未附带素材时明确写出 `Suggest edits` 仍发送时间线结构，"只发送消息"只属于 Send。
- 锁轨：`locked` Media 轨仍被**描述**给模型（让它知道不能改），但永不进入 `authorized.track_ids`/`clip_ids`。

### 9.3 闭合响应格式

```json
{
  "schema": "movix.ai.timeline-edit.v1",
  "authorization_id": "<冻结上下文身份>",
  "target": {
    "project_id": "...", "sequence_id": "...", "timeline_id": "...",
    "editing_version": 7
  },
  "operations": [
    {
      "id": "op-1",
      "kind": "delete_clip",
      "depends_on": [],
      "note": "可选，≤400 字符",
      "clip_id": "...", "track_id": "...",
      "record_range": {"start": "0", "duration": "2"}
    }
  ],
  "assumptions": [], "unsupported": [], "warnings": []
}
```

操作类型与**每种操作的完整字段集**（多一个字段即拒绝）：

| `kind` | 字段 |
| --- | --- |
| `delete_clip` | `clip_id`、`track_id`、`record_range` |
| `delete_range` | `clip_id`、`track_id`、`record_range`、`range`（`{start,end}`） |
| `trim_start` | `clip_id`、`track_id`、`record_range`、`new_record_start` |
| `trim_end` | `clip_id`、`track_id`、`record_range`、`new_record_end` |
| `keep_clips` | `track_id`、`candidate_clip_ids`、`keep_clip_ids` |
| `move_clip` | `clip_id`、`track_id`、`record_range`、`new_record_start` |
| `close_gap` | `track_id` |

每个操作还携带 `id`、`kind`、可选 `depends_on` 与可选 `note`。`record_range` 必须逐值回显该 Clip 冻结的 `{start,duration}`；每个时间值是精确秒文本（十进制或 `n/d`），且端点必须落在 edit rate 帧网格上。`delete_range` 的 `range` 必须严格位于该 Clip 的 record 范围内。`keep_clips` 的 `keep_clip_ids` 必须是 `candidate_clip_ids` 的非空子集，未列出的时间线内容不被删除。

提取规则与 §4 相同：整个回复必须恰好有一个 ```json 围栏块，不做猜修、不截断、不部分应用。

### 9.4 本地校验与拒绝矩阵

模型声明的 Target、revision、Clip、Track 与时间一律不采信，必须与冻结上下文逐项匹配：

| 检查 | token |
| --- | --- |
| Project 依赖事实移动（冻结上下文与当前工程不一致；证据等级提升不算） | `STALE` |
| `authorization_id` 回显不符 | `AUTHORIZATION_MISMATCH` |
| `target` 的 project/sequence/timeline 不符 | `AUTHORIZATION_MISMATCH` |
| `editing_version` 不符 | `STALE` |
| 文档字段不闭合 / 缺字段 / 类型错误 | `UNKNOWN_FIELD` / `MISSING_FIELD` / `FIELD_TYPE` |
| 未知 `kind` | `UNKNOWN_OPERATION` |
| 操作数为 0 或超过 24 | `OPERATION_EMPTY` / `OPERATION_LIMIT` |
| `clip_id` 不在工程内 / 不在授权集合 | `UNKNOWN_CLIP` / `UNAUTHORIZED_CLIP` |
| `track_id` 不存在、不拥有该 Clip、或未授权 | `TRACK_MISMATCH` |
| 目标轨被锁定 | `TARGET_TRACK_LOCKED` |
| `record_range` 与冻结值不符 | `CLIP_RANGE_MISMATCH` |
| 区间非正 / 越出 Clip / 负值 | `ILLEGAL_RANGE` |
| 端点未对齐 edit rate | `RANGE_NOT_ALIGNED` |
| 同一操作 id 重复 | `DUPLICATE_OPERATION` |
| 同一个 Clip 被两个结构操作覆盖 | `OPERATION_CONFLICT` |
| `depends_on` 指向不存在或更晚的操作 | `UNKNOWN_DEPENDENCY` / `DEPENDENCY_ORDER` |
| `close_gap` 没有依赖、或依赖不在同一 Track | `DEPENDENCY_ORDER` |
| 展开结果非法（重叠、越界、空操作） | `ILLEGAL_LAYOUT` / `ILLEGAL_OPERATION` |
| 只读聊天被当作候选、或错误格式 | `RESPONSE_MISSING` / `RESPONSE_AMBIGUOUS` / `RESPONSE_UNREADABLE` / `SCHEMA_MISMATCH` |

任一失败整条候选失败，不自动修正、不静默截断、不部分应用，也不产生 Project/history/dirty/revision 变化。

### 9.5 确定性展开（同一批操作）

`_expand_operations(project, binding, operations)` 是唯一的展开实现：按声明顺序把意图展开为具体 `movix.editing` 操作，并在需要时一次铸造并冻结新 identity（`delete_range` 两侧残片）。

| 操作 | 展开 |
| --- | --- |
| `delete_clip` | `DeleteClipEdit(clip)` |
| `trim_start` / `trim_end` | `TrimClipStartEdit` / `TrimClipEndEdit`（source 窗口由 Core 派生） |
| `delete_range`（头/尾对齐） | 退化为对应单边 trim；整段则退化为 `DeleteClipEdit` |
| `delete_range`（内部区间） | `SplitClipEdit(clip, range.start, middle_id, middle_element_ids)` → 对该中间 Clip 再 `SplitClipEdit(..., range.end, tail_id, tail_element_ids)` → `DeleteClipEdit(middle_id)` |
| `keep_clips` | 对 `candidate_clip_ids − keep_clip_ids` 逐个 `DeleteClipEdit`（按 record 顺序） |
| `move_clip` | `MoveClipEdit(clip, 同一 track, new_record_start)` |
| `close_gap` | `MoveClipsEdit`：把该轨 Clips 从 record 0 起连续排列；只在存在空隙时成立 |

- **没有 ripple、没有磁性**：所有操作都是单结构操作，Movix 不会因为同步锁或磁性规则自动改变目标位置；`move_clip` 越轨或产生重叠即 `ILLEGAL_LAYOUT`。
- **同步锁**：`close_gap` 只移动**显式命名轨道**上的 Clips，绝不移动其他轨；审阅逐条列出未被移动的内容 Media 轨（`unshifted_tracks`），因此跨轨失步是可见的显式后果而不是隐藏副作用。
- **音视频绑定**：trim/split/delete 作用于整个复合 Clip，其 video/audio Element 一起被裁剪或删除；审阅逐项声明"仍绑定在同一 Clip / 每个保留 Clip / 被一起删除"，不会出现只有音频或只有视频被悄悄丢弃。
- 展开在解析时对**冻结工程**执行一次，并对结果调用 `movix.editing.build_edit_candidate`，因此非法布局在候选就绪前即被拒绝。

### 9.6 审阅投影

`review_incremental_candidate(plan)` 是纯投影，只含已格式化的显示文本：

- 每个操作：序号、`kind`、轨道名、依赖、备注、该轨 timeline 跨度前后、空隙前后（`creates_gap`/`closes_gap`）。
- 每个受影响 Clip：record 与 source 的 before/after 精确秒区间、audio/video 绑定结论、被删除时的 `removed` 标记。
- `close_gap` 的未被移动轨列表。
- plan 级：授权 Track 名与数量、Clip 数、Asset 数、Project/Sequence/Timeline 身份、revision、edit rate、`assumptions`/`unsupported`/`warnings`，以及已授权代表帧分析的素材与帧数（没有分析时明确写出"未观看任何素材"）。
- 面板把它们投影为多行审阅文本；Qt 不做时间换算，也不重新解析候选。

### 9.7 Preview、Apply 与 Undo/Redo

- **预览**：`candidate_preview_project(plan, project=…)` = `build_edit_candidate(project, candidate_edit_operations(plan))`，与提交使用同一操作批与同一实现；候选工程是隔离副本，不写 Project/history/dirty/revision/Recovery/Save，也不发布本标签正式 Program 位置、不允许封面捕获，退出后强制重新 admission 真实工程。
- **提交**：Qt 组合根把 `ApplyAiIncrementalCandidatePayload(request, plan, candidate_id)` 交给唯一 `WorkspaceCommandRouter` 的 `EDIT_APPLY_AI_CANDIDATE`。该 payload 的 `plan` 是 `AiIncrementalPlan`（构造即拒绝其他类型），Router 在执行前按固定顺序证明**同一个候选**：`candidate_id == plan.candidate_id`、`request.expected == plan.binding.edit_version`、`request.operations == plan.edits`，再复核 `request.expected == 当前 editing version`，并对当前 Project 重新展开计划（`validate_candidate_against`）复核身份、基线、授权 Clip/Track、锁轨、目标 Clip 与依赖闭合。任一不符即 `COMMAND_STATE_STALE` 拒绝（`ai_candidate_payload_mismatch` 表示 payload 内部不一致，`ai_candidate_stale` 表示基线已移动），零事务；执行的永远是被核对过的同一批操作，不存在"验证 plan 却执行另一个 request"的路径。
- 成功只产生**一个** `ProjectEditRequest`（`name = "AI timeline edit"`）→ 一个 history entry → 一次 Undo 完整撤销、一次 Redo 恢复同一结果；重复 Apply 由 owner 的 `begin_apply` 拒绝（`APPLIED`）。
- `apply` 失败（展开/编辑拒绝）零副作用：Project/history/dirty/revision/redo 分支不变。

### 9.8 失效、取消、拒绝与恢复

- 工程依赖事实（§7）、锁轨、目标 Clip 结构或媒体事实变化后候选标为 stale（`STALE` 或具体退回码），仍可审阅但不可 Apply；用户只能基于当前工程**重新生成**，不做 rebase。只推进证据等级或 revision 的后台媒体完整校验提交不在此列：方案见 §7，`warnings` 之外的候选值保持不变。
- 生成失败分两类：provider 失败（`REQUEST_FAILED`）→ `Retry` 重发**同一冻结上下文**；本地不可解析/不合法 → 显示 typed 原因并允许 `Retry`（同一冻结请求）或 `Regenerate`（读当前工程）。冻结基线移动导致的 `STALE`、`AUTHORIZATION_MISMATCH` 与 `CLOSED` 不可 Retry。
- 取消、拒绝、关闭标签、迟到结果零复活：取消不产生候选，迟到事件按请求 id 丢弃，关标签即 `AiCandidateOwner.close()`；候选不进入 Project JSON/history/dirty/revision/Recovery/Export 或跨重启缓存。

### 9.9 非目标（本批）

整条时间线重排、多轨复杂重混、跨轨移动、转场/特效/字幕/配乐/音量/速度/画布修改、自动补素材、自由文本直接执行、Partial Accept、多候选并行、自动导出、隐式删除或覆盖用户内容、跨 Sequence 操作、时间线选择作为隐式授权、类 DOM/脚本能力。

### 9.10 验证入口

- `tests/app/test_ai_incremental_candidate.py`：真实 `Workspace`/`WorkspaceCommandRouter` 的提交一致性（合法计划搭配其他操作批、其他 `candidate_id` 均被拒绝且 Project/history/dirty/revision/redo 分支不变；合法请求一次事务 + 一次 Undo/Redo）、授权字段/预算/锁轨、合法解析与确定性展开（含内部 `delete_range` 的两次 split、`keep_clips`、同轨 move、`close_gap` 不移动其他轨）、拒绝矩阵（未知/缺字段、伪造身份、越界与未对齐、冲突/重复/依赖、重叠布局、伪造 authorization/版本、工程移动后 stale）、审阅投影、`ProjectSession` 单事务 + 一次 Undo/Redo、stale 请求零副作用、Router 复核函数。
- `tests/app/test_ai_conversation_candidate_context.py`：增量上下文是一个 system turn、与粗剪/只读上下文互不携带历史、Retry 复用冻结上下文。
- `tests/app/test_ai_conversation_identity.py`：捕获真实 provider 请求，证明普通聊天与增量请求携带同一固定身份说明，且该说明描述 `Suggest edits` 的审阅/隔离预览/单次可撤销 Apply 与未支持操作。
- `tests/ui/test_qt_workspace_assistant_incremental_semantic.py`：真实 Workspace/语义 Driver 的显式入口、审阅文本（Clip 与前后 source/record 区间、绑定、空隙、unsupported）、隔离预览零变化、一次事务 Apply、一次 Undo/Redo、迟到答案在工程变化后 stale 且不可 Retry、锁轨前置拒绝且零事务；发送前授权说明（不附带素材/所选素材两种范围下的时间线轨数与 Clip 数、字段、服务商、不上传媒体）、普通 Send 仍只读、360×420/420×620 小窗口与中英文滚动可达。

## 10. 助手剪辑模式与受控任务编排（2026-11-23 交付）

### 10.1 用户结果与模式

- 助手输入区有一个显式的 `Chat / Edit`（聊天 / 剪辑）模式切换，位于面板 header，按标签隔离、session-only，不持久化。Chat 模式就是 §1–§9 的既有行为：普通 Send 只读，候选只能来自显式入口。Edit 模式下 Send **不发送消息**，只打开一个剪辑任务审阅。
- Edit 模式是“一句话启动现有闭环”的唯一入口：审阅确认后，Movix 按固定顺序驱动已存在的生产边界（可选代表帧分析 → §2 的顺序硬切候选 → 审阅/隔离预览 → Apply）。它不在模型自由文本里找命令，也不靠关键词把普通聊天升级为剪辑；模式是用户可见的路由，文本内容不改变路由。
- 首版只编排“授权素材 → 可选画面分析 → 顺序硬切候选 → 审阅/隔离预览 → Apply”。转场、字幕、配乐、变速、特效、自动导出、非空时间线整条重建与多 Sequence 都不在范围内。目标 Sequence 非空时在发送前被阻止，并给出显式的 `Suggest edits`（§9）动作；不会静默把“做集锦”改成另一种候选，也不会自动清空、覆盖或替换现有时间线。
- 生成成功不等于已应用：Apply 之前 Project/history/dirty/revision/selection/playhead 全不变。**2026-11-24 起本节的“预览/Apply 两个独立点击”由 §11 取代**：Edit 模式的一次确认同时授权生成与写入，其余审阅、授权、冻结与失效规则继续按本节执行。

### 10.2 一次审阅、一次确认

- Edit 模式 Send 先经过与 §3 相同的 `resolve_candidate_target` 门（空目标 Sequence、可解析目标轨、已授权素材、已确认视频流），失败即 typed 拒绝并说明原因；不发送、不写入、不新建任务。
- 审阅面是同一面板内的一块内容（不是逐次弹窗），逐项显示：目标 Sequence、目标轨（复用主 Media 轨或新建一条）、授权素材数量与名称、素材读取范围、目标长度（默认“未指定 - 由助手按素材决定”，可改）、音频策略（默认保留原声，可改）、生成依据，以及**实际发送的请求文本**（用户原话 + 由审阅项派生的确定要求行；派生文本只在代码里生成一次，审阅显示与请求内容同源）。
- 生成依据只有两种，且必须显式可见：

| 依据 | 条件与可见说明 |
| --- | --- |
| A 分析代表帧后生成 | 可用图像模型且计划覆盖**正好**本次授权素材。同一审阅内联 §4 的完整图像授权说明（素材、帧数与源时间、448×448 像素框、发送文本字段、服务商、图像模型、上传低分辨率画面、覆盖限制），不为同一批帧再弹一次窗。 |
| B 仅按元数据生成 | 没有可用图像模型、部分授权素材无法分析，或用户主动取消抽帧。审阅持续标注“仅按元数据 - 不含画面，也没有内容依据”，并要求用户显式启动；不得静默降级。 |

- 选择素材、选择范围、打开 Edit 模式本身都不构成图像上传授权；只有确认同一审阅才冻结并授权该任务的既定步骤。已确认范围内的步骤连续执行（抽帧→分析→生成），不为同一内容重复询问。
- 新增素材、帧、区间或改变发送目标就是新任务：必须重新冻结、重新审阅。任务冻结 tab/session/runtime/generation、目标 Sequence 与 `ProjectEditVersion`、授权素材集合、来源选择、请求文本与要求；请求期间改变素材选择不会改变冻结输入，也不会扩大授权。
- **发送目标同样冻结**：`AiEditTask.service`（`AiEditServiceTarget`：provider kind、已验证 endpoint、文本模型、图像模型，全部经与保存相同的规范化）是审阅确认时展示的目标，也只保存非密事实——API key 仍只属于凭据 owner，不被读取、复制或比较。审阅逐项写出文本请求与（启用抽帧时的）图像请求各自的 endpoint 与模型，因此仅按元数据的任务也披露实际文本接收服务商。配置改变即改变发送目的地：在**确认**、**每个真正发送的阶段推进**（抽帧完成后的分析发送、生成发送）与 **Retry** 三处边界复核；不符时任务进入 `TARGET_CHANGED`，已确认的文本、素材、帧与分析一律不发送到新目标，用户必须重新审阅。配置无法再校验（读不出可比较的目标）时同样按 `TARGET_CHANGED` 处理，不回退到旧目标，也不静默切换服务商或模型。
- 有效分析复用有明确条件：内存中的 `AiVisualAnalysis` 只有在计划身份（含抽样帧与模型）与本任务冻结计划逐值相同、且其授权素材集合正好等于本任务授权集合时才被复用，并在审阅中标注“复用已分析结果，不重新发送”；否则重新抽帧。分析不因内存中存在就自动携带。

### 10.3 编排 owner

- 私有模块 `movix.app._ai_edit_task`（`__all__ = ()`）只拥有：模式、任务身份、步骤顺序（`ANALYZE` → `GENERATE`）、冻结输入（含发送目标）与阶段投影（`REVIEW`/`ANALYZING`/`GENERATING`/`CANDIDATE`/`APPLIED`/`FAILED`/`CANCELLED`/`STALE`/`TARGET_CHANGED`）。它不发送请求、不抽帧、不编码、不铸造候选、不写工程、不持有线程或计时器。
- 请求执行仍是 `AiConversationOwner`（同一请求生命周期、取消、迟到丢弃、Retry）；帧授权、抽样与失效仍是 `AiVisualAnalysisOwner`；候选身份、状态、审阅、预览与 Apply 资格仍是 `AiCandidateOwner`；提交仍是 `EDIT_APPLY_AI_CANDIDATE` 的唯一事务。没有第二请求执行器、第二候选 owner、第二 Project writer、第二 Preview 或通用工具注册表。
- 步骤由面板驱动并回报结果：`frames_succeeded` 只在分析通过后返回 `GENERATE`；`frames_failed`/取消之后不再生成；任何属于被替换、取消或关闭任务的结果都被 owner 拒绝（`AiEditTaskErrorCode.PHASE`/`CLOSED`），迟到答案不会推进新任务。
- Apply 预留期间（`begin_apply` 成功到 `mark_applied`）面板暂不把同一候选标为 stale：提交自身会移动 revision；真实失败仍走既有 `mark_apply_failed`，成功后任务才投影 `APPLIED`。

### 10.4 失效、失败与恢复

| 情况 | 行为 |
| --- | --- |
| 目标 Sequence 非空 | 发送前 typed 拒绝，时间线零改动，提供显式 `Suggest edits` 动作 |
| 无可用图像模型 / 部分素材不可分析 | 审阅明确标注只能按元数据生成并要求确认；不静默降级 |
| 抽帧失败或取消 | 任务 `FAILED(FRAMES)` 或 `CANCELLED`，不生成候选；`Retry` 只重抽同一冻结计划 |
| 分析成功、生成失败 | 任务 `FAILED(GENERATION)`，`AiVisualAnalysis` 保留；`Retry` 只重发冻结的生成请求（不重抽、不改范围） |
| 工程依赖事实变化（Stream 事实、授权素材、Timeline/Clip 结构、目标轨、`edit_rate`/`canvas`） | 候选按 §7 判据 stale，任务投影 `STALE`，只可新建任务，不做内容 rebase |
| 与 §7 相同的纯基线簿记（例如后台媒体完整校验提交） | 不算失效：任务与候选的 `edit_version` 前进、`warnings` 重新派生，依赖事实逐值不变，自动 Apply 照原流程写入一个事务 |
| 服务商 / endpoint / 模型改变（含另一标签修改共享配置、Retry 前改变） | 任务投影 `TARGET_CHANGED`，已确认内容不发送到新目标；只可重新审阅 |
| 请求无法启动（provider 创建失败等） | 该阶段 typed `FAILED`（`FRAMES`/`GENERATION`），保留自己的 Retry，不抛未处理异常、不留在“生成中” |
| Apply 失败 | 任务 `FAILED(APPLY)`，候选按 §7 失效规则处理，零副作用 |
| Stop / 关标签 | 撤销该任务继续推进与接受迟到结果的资格；结果不串到其他标签 |
| 用户关闭助手（header ✕ 或浮窗关闭） | 撤销正在推进的步骤（取消请求与抽帧）并结束任务，迟到答案不成为候选；**仅隐藏标签**与**浮窗↔侧边栏搬移**不是关闭，任务照常继续 |

`Retry` 与 `Regenerate` 保持不同动作：前者重发失败阶段的冻结输入（生成阶段还要求当前绑定仍等于冻结绑定），后者从当前工程与当前授权重新冻结并重新审阅。

### 10.5 非目标

AI 自动 Apply 或自动导出、通用 Agent 循环与任意工具注册表、自动重试循环、MCP/RAG/多 Agent、游戏内容检测、音频理解与转写、长视频密集检索或高光质量算法、多候选、Partial Accept、候选持久化、非空时间线整条重建、多 Sequence、把全部领域能力开放给模型调用。

### 10.6 验证入口

- `tests/app/test_ai_edit_task.py`：模式与任务路由、信息不足、授权冻结、有效分析复用边界、阶段衔接（含元数据直通生成）、抽帧失败不生成、生成失败只重试生成、不可 retry 的 stale、取消、关闭、跨标签、迟到结果、绑定冻结。
- `tests/ui/test_qt_workspace_assistant_edit_task_semantic.py`：真实 Workspace/语义 Driver 的普通聊天只读、模式切换、审阅文本与要求派生、非空 Sequence 拒绝与显式增量入口、取消抽帧后零图像发送且媒体 owner 零工作、请求期间改选择不改冻结授权、隔离预览零变化、一次事务与一次 Undo/Redo、Stop 无迟到候选、工程变化后 stale 且不可 retry、标签隔离、360×420 浮窗与窄侧边栏（中英文）可达。
- `tests/ui/test_qt_workspace_assistant_edit_task_media_semantic.py`：真实媒体解码 → Fake provider → 真实候选校验/Preview/editing 的自动闭环（一次请求完成抽帧分析与候选生成、候选像素来自候选自己的源帧），以及分析成功后生成失败只重试生成。

## 11. 确认后自动生成并应用到 Timeline（2026-11-24 交付）

### 11.1 用户结果与授权语义

- Edit 模式的主操作从“审阅 → 预览 → Apply”改为**一次“生成并应用”**。该确认同时授权三件事，且确认面逐项披露：发送已披露的请求、运行已披露的可选代表帧分析、把本地校验通过的候选通过唯一编辑事务写入当前工程。
- 确认面因此新增三条固定说明：将要生成的 Timeline Clip 会写入**当前工程**；任一步骤失败时**不修改工程**；成功后**一次 Undo 撤销整批操作**。目标 Sequence、目标轨、授权素材与数量、是否上传低分辨率代表帧、目标时长、音频策略、服务商/endpoint/文本模型/图像模型仍逐项列出（§10.2）。
- Chat 模式不变：普通 Send 只读，自然语言里出现“剪辑”“生成”等词不会启动任何执行。Edit 仍是唯一入口。
- 成功后的候选面是**只读详情**，不是第二次 Apply：它保留候选的操作/区间/依据投影，隐藏 Preview/Apply/Reject，仅保留“重新开始”。

### 11.2 步骤顺序与 owner

| 项 | 归属与行为 |
| --- | --- |
| 阶段 | `movix.app._ai_edit_task`：`REVIEW → ANALYZING? → GENERATING → APPLYING → APPLIED`（另有 `FAILED`/`CANCELLED`/`STALE`/`TARGET_CHANGED`）。`generation_succeeded` 返回 `AiEditTaskStep.APPLY`，不再停在“候选就绪”等用户动作。 |
| 目标路由 | 目标 Sequence 为空 → 既有 `resolve_candidate_target`（`movix.ai.rough-cut.v1`）；已包含内容 → 既有 `resolve_incremental_target`（`movix.ai.timeline-edit.v1`）。路由判定复用粗剪的既有 typed 拒绝 `TARGET_SEQUENCE_NOT_EMPTY`，不新增第二套规则。两种格式仍各有自己的闭合解析器，任务冻结的格式不会在执行中切换。 |
| 抽帧 | `AiVisualAnalysisOwner` + 媒体抽帧路径不变；分析失败或取消不进入生成，不写 Timeline。 |
| 生成 | `AiConversationOwner` 不变；`build_candidate_request_context` / `build_incremental_request_context` 按任务的冻结格式之一构造。 |
| 校验 | 既有严格解析与 `validate_candidate_against`；任一失败整条拒绝，不猜修、不截断、不部分应用。 |
| 写入 | 面板把同一 `plan` 交给既有 `candidate_apply_requested` 通道 → `WorkspaceCommandRouter` 的 `EDIT_APPLY_AI_CANDIDATE` → 唯一 `ProjectSession` editing transaction。没有第二 writer、第二 Preview 引擎或第二候选解析器。 |
| 预览/提交一致性 | 预览 `candidate_preview_project` 与提交 `build_candidate_edit_request` 仍共用 `candidate_edit_operations(plan)`；自动应用不改变这一点，也不额外提交第二次。 |
| 执行边界 | 自动 Apply 在生成完成的同一事件循环的下一步执行（`QTimer.singleShot(0)`），避免在流结束处理器内重入编辑事务。该延迟不构成新授权：发出提交意图前重新核对同一 task id、`APPLYING` 阶段与候选当前可应用性。 |
| 最终提交边界 | 组合根在发出 `EDIT_APPLY_AI_CANDIDATE` 前仍会提交输入法并执行一次 `QApplication.processEvents()`，这是该自动化写入唯一的可重入窗口。因此**最后一次事件处理之后、唯一编辑事务之前**再做一次授权复核（面板私有 `authorize_task_apply`，只由组合根在提交边界调用）：必须仍是同一 task id、仍处于 `APPLYING`、候选仍是同一 `candidate_id` 且可应用、计划 `binding` 仍等于任务冻结目标、fresh 目标身份仍等于任务身份、发送目标仍等于确认时冻结的服务目标。复核之后到事务开始之间不得再开放事件处理窗口。拒绝时零写入：已 `CANCELLED`/`CLOSED`/被替换的任务保持其撤回状态（不报为失败，候选本身仍可在显式入口手动 Apply），候选或基线已不适用则按既有 typed 原因投影 `STALE`/`TARGET_CHANGED`。手动 Apply（无任务驱动）不经过这条复核证明，行为不变。 |

### 11.3 history、Undo/Redo

- 成功只有**一个** `ProjectEditRequest`：粗剪为 `AI rough cut`，增量为 `AI timeline edit`；一个 history entry、一次 Undo 完整撤销整批、一次 Redo 恢复同一结果。
- 自动应用不产生“预览事务”“临时提交”或第二 history entry；重复 Apply 仍由 `AiCandidateOwner.begin_apply` 拒绝。

### 11.4 失败、取消与失效

| 情况 | 行为 |
| --- | --- |
| provider 失败 | 任务 `FAILED(GENERATION)`；`Retry` 复用同一冻结请求，不写 Timeline。 |
| 本地解析/校验失败 | 任务按 typed 原因失败，不写 Timeline；可 `Retry`（同一冻结请求）或重新开始。 |
| 自动应用失败（stale/锁定/编辑拒绝） | Project/history/dirty/revision/redo 分支零变化，显示 typed 失败；Apply 阶段不可 Retry，只能重新开始。基线已移动或授权不一致时投影 `STALE`，其余编辑拒绝投影 `FAILED(APPLY)`（`AiEditTaskOwner.apply_failed`，`retryable=False`）。 |
| 目标 Sequence 非空 | 直接走增量路径：不清空、不覆盖、不整体重排；超出支持范围时以 typed 原因拒绝并说明。 |
| 工程依赖事实/素材授权变化（按 §7 判据） | 任务 `STALE`：迟到的答案不被解析、不被写入，也不自动 rebase 到新基线。生成期间发生的变化同样投影 `STALE`，不会退化为“可 Retry 的解析失败”。只改变证据等级或 revision 的后台媒体完整校验提交不属于此类：任务与候选只推进基线簿记并继续自动 Apply。 |
| 服务目标变化 | 任务 `TARGET_CHANGED`，在确认、每个真正发送的阶段、Retry 与自动 Apply 的最终提交边界复核；旧授权内容不发往新 endpoint/模型。 |
| 用户 Stop / 关闭助手 | 取消请求与抽帧、撤销推进与接受迟到结果的资格，并丢弃待执行的自动 Apply；迟到结果不生成 Clip。取消/关闭即使发生在自动 Apply 自己的事件泵内（已在提交路径上）也由最终提交边界复核拦下，Project/history/dirty/revision/redo 分支零变化。 |
| 切换到其他标签 | 助手与任务属于该标签；自动 Apply 只在该标签仍是当前命令目标时执行（标签自身已失效即在提交前拒绝），否则不写入任何工程。迟到结果不会落到其他标签的 Project。 |
| 自动导出/发布/整段上传 | 仍禁止；模型不能调用 Project/Timeline API、Shell 或任意工具。 |

### 11.5 非目标

自动导出/自动发布、自动重试循环、通用 Agent 循环与工具注册表、MCP/RAG/多 Agent、多候选与 Partial Accept、候选持久化、非空时间线整条重建、多 Sequence、把领域能力开放给模型调用。

### 11.6 验证入口

- `tests/app/test_ai_edit_task.py`：`ANALYZE → GENERATE → APPLY → APPLIED` 顺序、元数据模式直通、两种闭合格式与目标类型的一致性、跨标签绑定、`APPLYING` 阶段的 apply 失败与不可 Retry。
- `tests/app/test_ai_edit_task_apply.py`：真实 `Workspace`/`WorkspaceCommandRouter` 上的一次事务、一个 history entry（`AI rough cut` / `AI timeline edit`）、一次 Undo/一次 Redo，以及被拒绝的 Apply 对 Project/history/dirty/revision/redo 分支的零变化。
- `tests/ui/test_qt_workspace_assistant_edit_task_semantic.py`：一次点击“生成并应用”后 Timeline 直接出现 Clip、确认前工程零变化、成功状态（Clip 数/轨道/时长/音频/Undo 提示）、非空 Sequence 走增量路径、生成期间工程变化投影 stale 且零写入、Stop/关闭助手/切标签不写入、360×420 浮窗与窄侧边栏的确认/停止/成功状态可达、中英文。
- 同一文件的最终提交边界回归（在自动 Apply 自己的事件泵内用真实控件产生 intent）：关闭助手、Stop、切换发送目标、`重新开始` 任务替换、切换到其他标签五种情况均零写入；被撤回路径的 Project 语义快照、history（含 cursor/can_undo/can_redo/next_undo/next_redo）、dirty、project revision 与 edit version 逐值不变。
- `tests/ui/test_qt_workspace_assistant_edit_task_media_semantic.py`：真实 `preview_25fps.mp4` 解码 → Fake provider → 候选校验 → 自动写入的真实闭环；断言 Timeline 出现真实 Clip、只有一个 history entry、一次 Undo/Redo 正确，且提交后的工程逐值等于候选自身操作批产生的值。

## 12. 长视频分块粗筛任务编排（2026-11-25 交付）

本节 supersede §10.5 的“长视频密集检索不在本增量”文字；该非目标只描述当时的批次范围，不再约束当前实现。新增的用户结果与授权语义由 [AI Editing Requirements §12.12](../product/AI_EDITING_REQUIREMENTS_V0_1.md) 拥有，分块/细看格式由 [AI Visual Analysis §12](AI_VISUAL_ASSET_ANALYSIS_V0_1.md#12-长视频分块粗筛与候选窗口细看2026-11-25-交付supersede-1/8-的长视频密集检索非目标) 拥有。

- Edit 模式审阅新增显式“分块扫描长视频”选项；默认仍为原有的少量代表帧路径，勾选后审阅立即显示块数、最大图片/请求/编码字节、可自行选择的窗口数与轮次上限，以及写入和一次 Undo 的后果。
- `AiEditTaskPhase` 增加 `SCANNING`/`INSPECTING`/`BUDGET_EXHAUSTED`，`AiEditTaskStep` 增加 `SCAN`/`INSPECT`，`AiEditFailureStage` 增加 `COARSE`/`DETAIL`。任务 owner 仍只命名下一步；请求、抽帧、汇总、候选和提交仍属于各自既有 owner。
- 一次确认冻结 `AiLongformPlan`。确认后先粗筛，再在预算内对应用选择的窗口自动加密查看；每一批都必须通过同一任务身份、服务目标与冻结输入复核。成功批次由 `AiLongformRun` 复用，失败批次单独 Retry；迟到、取消、关标签、切标签、服务目标变化和基线变化都使任务失效。
- 汇总成果仍是普通 `AiVisualAnalysis`，因此候选格式、严格逐段校验、隔离预览、`EDIT_APPLY_AI_CANDIDATE` 唯一事务和一次 Undo/Redo 完全不变；自动 Apply 的最终提交授权复核也不变。
- 非空 Sequence 继续走既有增量编辑语义；本增量优先交付空 Sequence 的长视频集锦闭环，不清空、重建或覆盖已有内容。

- 长视频任务的最终候选在解析成功之后、进入候选 owner 和自动 Apply 之前，再由 `validate_candidate_against_inspection` 逐段证明其源区间完整落在**已支持的细看窗口**内。越界整条拒绝，typed 原因 `ai_longform_candidate_outside_inspected_window`，UI 以既有候选 `RANGE_OUT_OF_BOUNDS` 呈现；Project/history/dirty/revision/redo 分支零变化。
- 粗筛/细看请求携带同一冻结用户目标；细看清单中的窗口身份与本地校验完全同源。实际发送尝试（含失败与 Retry）按图片/请求/字节记账；发送前解码失败不记账。预算账本与成功批次缓存分离。

实现与证据入口：`movix.app._ai_longform`、`tests/app/test_ai_longform.py`、`tests/app/test_ai_edit_task_longform.py`、`tests/ui/test_qt_workspace_assistant_longform_semantic.py` 与[开发计划 §20](../architecture/MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md#20-p1-长视频分块粗筛--候选窗口细看--生成应用2026-11-25-交付)。


## 13. Chat 编辑命令（Direct edit，2026-11-26 交付）

### 13.1 用户结果、入口与 owner

- 助手模式在既有 `Chat / Edit` 之外新增显式 `Direct edit`（直接剪辑）档：`Chat` 的 Send 仍只读，`Edit` 的 Send 仍是“一次审阅启动剪辑任务”（§10/§11），`Direct edit` 的 Send **就是**一条编辑指令——用户输入“删掉前 3 秒”“把第二段缩短到 5 秒”“给所有对白片段降音量”，Movix 生成、校验并**直接写入**一个可撤销的编辑事务，不需要第二次点击 Apply。模式仍是唯一路由：文本里出现“剪辑”“生成”不改变路由（`AIE-REQ-244`）。
- 该入口保留旧的 Edit 候选审阅路径（§9 的 `Suggest edits`、§10/§11 的任务与隔离预览）不变；它不复制第二套 Apply owner，命令格式 owner 是私有 `movix.app._ai_chat_edit`。
- Preview 仍走正式 Program Monitor：一次写入提交后由既有 `refresh`/admission 显示真实工程的节目画面；候选预览（`candidate_preview_project`）只用于写入前的本地校验，不是第二套 Preview owner。

### 13.2 冻结的本地上下文与授权

- `AiChatEditLocalContext` 冻结本标签的 accepted selection、primary Clip、playhead（`visible_range` 字段为下一批预留，本批不发送）。模型只能通过闭合引用 token `@primary` / `@selected` / `@playhead` 点名它们；解析永远在本地，token 不是“恰好一个”即整条拒绝（`ILLEGAL_OPERATION` + 可恢复说明）。
- `AiChatEditBinding` = `AiCandidateIdentity` + Project/Sequence/Timeline 身份 + 授权 Clip（未锁定 Media 轨上的 Clip）/Track + 本地上下文 + `AiCandidateDependencyFacts`。授权 Track 是所有未锁定轨（供 rename/lock/mute/solo/增删重排），另有一个只含已锁定轨的 `unlockable_track_ids`：已锁定轨唯一可执行的操作是释放它自己的锁（不改内容），其余操作仍以 `TARGET_TRACK_LOCKED`/`TRACK_MISMATCH` 拒绝。授权 Clip 只来自未锁定 Media 轨。
- 依赖事实 = 既有 `_dependency_facts` 的 Timeline token（Track 结构/锁/静音/solo、Clip 名称/record 区间/Element 结构）+ 授权 Clip 的已提交属性值（opacity/blend/transform/speed/各 Audio Element 的 muted 与 level/基础校色/创意 LUT 名称与强度/effect kind 列表/逐参数关键帧数量）+ Timeline 转场事实 + Caption 轨 cue 区间 + 这些 Clip 引用的 Asset 事实。因此：后台 `FULL_SCAN` 只提升证据等级或补 cadence 时不失效；已观测 duration/presentation offset/display transform/baseline、Relink/Replace/Reselect、Timeline/Clip 结构、目标锁状态或本消息读取的属性值变化一律 `STALE`。

### 13.3 闭合命令格式（`movix.ai.chat-edit.v1`）

- 载荷只含：schema、`read_only`、`command`（用户原话）、`target`（project/sequence/timeline/editing_version/edit_rate/canvas）、`local_context`、`authorized`（clip id、track id、`unlockable_track_ids`）、`track_count`/`clip_count`、Timeline 转场事实（kind/两端 Clip/帧数）、逐 Track 事实（kind/locked/sync_locked/muted/soloed/caption cue 数/order/clip_count）、逐 Clip 事实（record/source 精确秒、element 结构、`properties`：opacity/blend/transform/speed/audio/基础校色/创意 LUT 显示名与强度/effect kind/逐参数关键帧数量）。**不发送**路径、文件身份、大小/mtime、凭据、诊断、媒体字节、缩略图、音视频、未授权内容或其他标签。
- 预算：≤120 个授权 Clip、发送 JSON ≤60,000 字符、指令 ≤2,000 字符、≤24 个操作；超限整条拒绝（`TIMELINE_CONTEXT_LIMIT` / `ILLEGAL_OPERATION` / `OPERATION_LIMIT`），不截断。
- 响应闭合字段：`schema`、`authorization_id`、`target`、`operations`、`assumptions`、`unsupported`、`warnings`；每个操作携带 `id`/`kind`/可选 `depends_on`/`note` 与该 kind 的固定字段集，未知字段、缺字段、类型错误、schema 不符、`authorization_id`/`target` 不符一律整条拒绝。提取规则与 §4 相同（恰好一个 ```json 围栏块）。

### 13.4 已接线的操作族

| `kind` | 字段 | 展开为既有编辑操作 |
| --- | --- | --- |
| `delete_clip` | clip_id, track_id, record_range | `DeleteClipEdit` |
| `delete_range` | + range | 头/尾对齐退化为单边 trim，整段退化为 delete，内部区间为 `SplitClipEdit` ×2 + `DeleteClipEdit` |
| `trim_start` / `trim_end` | + new_record_start / new_record_end | `TrimClipStartEdit` / `TrimClipEndEdit` |
| `split_clip` | + at | `SplitClipEdit`（解析期一次铸造并冻结新 Clip/Element 身份） |
| `duplicate_clip` | clip_id, track_id, record_range | `copy_clip` + `PasteClipsEdit`（同轨紧随原 Clip 之后，身份解析期铸造；单 Clip 不携带复制转场） |
| `move_clip` | + new_record_start，可选 target_track_id | `MoveClipEdit`（本轨或跨 Media 轨；无 ripple/磁性） |
| `close_gap` | track_id | `MoveClipsEdit`（只移动显式命名轨） |
| `set_audio_level` | + level_db | 每个 Audio Element 一个 `SetAudioElementMixEdit`（保留 channels/effects） |
| `set_audio_mute` | + muted | 每个 Audio Element 一个 `SetElementMuteEdit` |
| `set_audio_fade` | + fade_in_seconds / fade_out_seconds | `SetClipAudioFadeEdit`（两侧都为 0 时清除） |
| `set_opacity` | + opacity | `SetClipOpacityEdit` |
| `set_blend_mode` | + blend_mode | `SetClipBlendModeEdit` |
| `set_transform` | + position_x/position_y/scale/rotation_degrees | `SetClipTransformEdit`（保留 mirror 与已有动画） |
| `set_speed` | + speed | `SetClipSpeedEdit` |
| `add_effect` | + effect（crop/blur/sharpen/chroma_key） | `AddClipEffectEdit` + `ClipEffect.default`（与 Inspector 的 Add 完全同一组文档默认参数） |
| `add_keyframes` | + parameter、keyframes[{time, value, 可选 interpolation}] | `AddClipKeyframesEdit`（一个参数一批，Clip-local 时间，身份解析期铸造） |
| `set_color` | + `exposure_stops`/`contrast`/`temperature_kelvin`/`tint`/`saturation` 至少一项 | `SetClipColorEdit`（未点名的四项保留已提交值；全为中性即拒绝） |
| `set_lut` | + lut_name，可选 intensity | `SetClipLutEdit`（按显示名解析本地库条目，重名/缺失整条拒绝；只发送名称与强度，不发送 `lut_id`） |
| `add_transition` | track_id, left_clip_id, right_clip_id, duration_frames | `AddTimelineTransitionEdit`（居中 Cross Dissolve，要求同轨相邻且两侧都有视频、该切点无既有转场） |
| `add_caption_cue` | track_id, text, range | `InsertCaptionCuesEdit`（只能落在既有 Caption 轨，继承该轨样式；重叠由 Core 拒绝） |
| `add_track` | track_kind（`media`），可选 name | `AddTrackEdit`（缺省名沿用 app 的唯一默认命名；Caption/Graphics 轨需要 Inspector 的字体身份，因此整条拒绝） |
| `remove_track` | track_id | `RemoveTrackEdit`（仍有 Clip/ cue 的轨由 Core 以 `ENTITY_IN_USE` 拒绝） |
| `reorder_track` | track_id, to_index | `ReorderTrackEdit`（Core index，越界/原位拒绝） |
| `rename_track` | track_id, name | `RenameTrackEdit` |
| `set_track_lock` | track_id, locked | `SetTrackLockEdit`（锁定需未锁定轨；解锁需已锁定轨，且该消息不得再改该轨内容） |
| `set_track_mute` | track_id, muted | `SetTrackMuteEdit` |
| `set_track_solo` | track_id, soloed | `SetTrackSoloEdit` |

- 无操作请求即拒绝：`set_track_lock`/`set_track_mute`/`set_track_solo` 请求该 Track 已提交的同一状态时以 `ILLEGAL_OPERATION` 拒绝，避免一次“已写入”摘要其实没有任何 history 变化。
- 冲突规则：同一 Clip 至多一个结构操作（delete/delete_range/trim/split/duplicate/move）；结构操作覆盖的 Clip 不得再带属性操作；同一 Clip 同一属性 kind 至多一次，唯一例外是 `add_effect`（不同 effect kind 可各一条）；`close_gap` 必须依赖同轨更早操作；`set_track_lock` 锁定后对其轨的后续操作在同一消息内以 `OPERATION_CONFLICT` 拒绝，解锁则恢复。
- 身份规则：`split_clip`、`duplicate_clip`、`add_effect`、`add_keyframes`、`add_caption_cue`、`add_transition`、`add_track` 需要新身份，全部在解析期一次铸造并冻结在 plan 中；预览、Apply 前复核与 Router 复核重放同一批身份，绝不重新生成。
- `close_gap` 的连续排列按**当前位置 + 本 Clip 时长**推进（不是原始绝对结束时间），因此三个及以上 Clip、多个空隙、先删除首段或先删除内部区间之后都能得到真正无空隙的布局；只移动显式命名的那条 Track。
- `set_speed` 是 Clip 时间映射，纯音频 Clip 与视频 Clip 同样合法；App 不额外要求视频 Element，也不放宽 Core 的 `[1/10, 16]`、定格和已知源帧率规则。非法速度（含越界、定格 Clip）以 `ILLEGAL_OPERATION` 整条拒绝。
- `add_transition` 的结构/声明校验沿用 Core 的 `validate_timeline_transitions`（`build_edit_candidate` 内），但 Core 的声明范围校验**不能**替代实际媒体证明：写入前组合根复用唯一 `TransitionHandleOwner` 与 `MediaObservationOwner`（同一 sequencer：`prepare_transition_media_admission` / `begin_transition_media_admission`）对**该消息将发布的确切候选图**执行 fresh 媒体事实、同一已确认 Stream 的当前 source mapping 与所需 handle 极值帧真实解码。声明范围合法但 decode 失败、媒体 changed/offline、admission 期间取消/切标签/工程或媒体变化都整条拒绝且零写入，不存在“先提交再由 Preview 报错”的路径。成功后 payload 携带逐转场的 `TransitionAdmissionIdentity`，Router 在唯一事务前重绑同一候选并复核，仍只形成一次 history entry 与一次 Undo；结构/锁轨校验仍由 Core owner 拥有。
- `set_lut`/`add_caption_cue`/`add_track(media)` 只读本地库/既有轨事实，不写文件、不新建字幕系统、不引入字体身份猜测。
- **未接线**（模型必须写入 `unsupported`）：Graphics/Title/Lower Third/动态贴纸（需要 Inspector 的字体/资源身份）、新 Caption 轨、Effect 参数与 mask、关键帧的更新/移动/删除、marker、多轨放置（Insert/Overwrite/Append/Place）、主轨/主字幕轨切换、字幕导入、输入颜色解释、素材删除/替换/重链接、Save/Save As/Export/关闭或切换工程等生命周期命令；它们继续走各自的产品确认门。
- `unsupported` **非空即整条拒绝**（`UNSUPPORTED_OPERATION`，`details` 逐项列出被拒请求）：一条消息不能“先执行能做的部分”。用户看到 typed 原因与逐项说明后可改写指令重新发送；不存在部分应用、补做或静默降级。

### 13.5 展开、校验与提交（同一批操作）

- 解析期按声明顺序对冻结工程逐项展开并 `build_edit_candidate` 验证；每个需要新身份的操作（split/duplicate/effect/keyframe/cue/transition/track）在解析时一次铸造并随 plan 冻结。展开是 `(project, operation) -> edits` 的纯函数，预览、Apply 前复核与 Router 复核都重放同一函数并要求结果逐值等于 `plan.edits`，否则 `STALE`。
- 写入仍只有一条路径：面板把同一 `plan` 交给 `candidate_apply_requested` → 组合根 `build_candidate_edit_request`（history 名称 `AI chat edit`）→ `ApplyAiIncrementalCandidatePayload`（plan 联合类型扩展，仍是同一 payload 类与同一 `CommandId.EDIT_APPLY_AI_CANDIDATE`）→ Router 先证同一候选（`candidate_id`、`request.expected`、`request.operations == plan.edits`）再对当前工程重放展开 → 唯一 `ProjectSession` editing transaction。
- 带 `add_transition` 的消息在发出上述命令**之前**先异步完成 fresh 媒体事实与 handle 极值帧证明：证明绑定冻结候选图、`ProjectEditVersion`、observation scope 与文件 baseline；其唯一交付迟到/取消/失败或证明期间工程/媒体变化时，面板投影 typed 拒绝（`TRANSITION_UNVERIFIED`/`STALE`）且零写入。成功交付携带的 identities 随 payload 进入 Router，Router 对 `build_edit_candidate` 生成的同一候选逐条 `transition_admission_is_current` 复核；缺失 identities、identity 属于另一候选或任一 source mapping/媒体 revision 漂移都整批拒绝，绝不会落到“无证据写入后由 Preview 失败”。
- 审阅摘要由 app 的 `AiChatEditOperationSummary` 逐操作事实投影（kind、对象 ID、Track 名称、源轨/目标轨、精确目标时间与参数），所有用户可见文案经既有 Qt translator（`_WorkspaceAssistantPanel`）渲染，App 层不依赖 Qt、不建立第二翻译系统；技术 kind、对象 ID 与用户/模型提供的名称保持原值。跨轨 `move_clip` 明确显示“从源轨到目标轨”及目标时间，“本消息修改的轨道”同时包含源轨与目标轨并稳定去重；同轨移动仍显示本轨与目标时间。
- Apply 前复核（`validate_chat_edit_candidate_against`，Router 亦调用）在身份/依赖事实/同参重放/布局证明之外，还会拒绝任何仍带 `unsupported` 的计划：即便有调用方绕过解析直接提交，也不会写入部分结果。
- 成功 = 一个 history entry、一次 Undo 整批撤销、一次 Redo 恢复同一结果；面板显示操作摘要、history 名称与 Undo 可用状态。任何失败/取消/关闭/切标签/超时/迟到响应/依赖事实变化都零副作用（Project/history/dirty/revision/selection/redo 分支不变）。
- Chat 编辑消息的写入授权由本次 Send 承担：面板在生成完成后排队一次 Apply（下一事件循环），并在组合根的最终提交边界（最后一次事件处理后、唯一事务前）再次证明同一 `candidate_id`、候选仍可应用且未被 Stop/关闭/替换；`STOP`/关闭助手/切标签都会丢弃该排队写入。

### 13.6 失效、取消与恢复

- `validate_candidate_against` 对 Chat plan 分派到 `validate_chat_edit_candidate_against`：身份 → 依赖事实 → 同参重放 → 布局证明。任一不符即 typed 拒绝，候选仍可审阅但不可写入，只能基于当前工程重新发送（不做 rebase）。
- 生成失败分两类：provider 失败沿用对话 runtime 的 Retry（同一冻结上下文）；本地解析/校验失败显示 typed 原因，可 Retry（同一冻结请求）或重新发送（读当前工程与当前选择）。`STALE`/`AUTHORIZATION_MISMATCH` 不可 Retry。
- 本批不实现：整段视频分析授权直接进入 Direct edit（精剪仍走 Edit 模式的长视频任务，§12/§12.10）、多候选、Partial Accept、命令持久化、跨 Sequence 操作与任何第二 writer。Graphics/Title/动态贴纸、新 Caption 轨、Effect 参数与 mask、关键帧的编辑/删除、marker 与输入颜色解释仍在 `unsupported`，因为它们需要字体/资源身份或单独的 Inspector 交互语义。

### 13.7 验证入口

- `tests/app/test_ai_chat_edit.py`：授权边界（空时间线/全锁轨/越界选择）、上下文载荷（本地上下文、属性事实、无路径）、严格解析矩阵（未知/缺字段、伪造身份/schema、未知 kind、越界/未对齐、重复/冲突/依赖、操作上限）、引用 token 解析与歧义拒绝、每类操作的确定性展开（含 split/duplicate/跨轨 move/轨道增删重排与静音 solo 锁定/effect/cross dissolve/caption cue/关键帧/校色/库 LUT）、预览与提交同源、依赖事实变化 stale、纯 revision 与后台证据提交不 stale、属性值变化 stale。
- `tests/app/test_ai_chat_edit_apply.py`：真实 `Workspace`/`WorkspaceCommandRouter` 的一次事务、一个 `AI chat edit` history entry、一次 Undo/Redo，以及基线移动与错误 `candidate_id` 的零副作用拒绝。新增转场 admission 回归覆盖：声明范围合法但 handle decode 失败、媒体 changed/offline、证明期间工程 revision 变化与迟到交付均整批拒绝且 Project/history/dirty/revision/redo 零变化；无 identities 或 identities 属于另一候选的 payload 被 Router 以 `transition_admission_required`/`transition_admission_stale` 拒绝；正常素材完成一次事务、一次 Undo/Redo。
- `tests/app/test_ai_chat_edit.py` 的审阅投影回归：跨轨 move 的 summary 目标轨与目标时间逐值等于最终 `MoveClipEdit`/Timeline 结果，轨道清单同时包含源轨与目标轨；同轨 move 保持单一准确轨道描述。
- `tests/ui/test_qt_translation.py` 覆盖新增摘要在 `_WorkspaceAssistantPanel` 上下文的 zh_CN 译文与英文原文回退，`.ts`/`.qm` 一致性由既有 catalogue 测试保证。
- `tests/ui/test_qt_workspace_assistant_chat_edit_semantic.py`：真实 Workspace/语义 Driver 的 Chat 只读、Direct edit 发送前披露、真实 Timeline 变化与一次 Undo/Redo、未授权答复零写入（工程字节不变）、Stop 后零写入、以及“可做操作 + `unsupported`”整条拒绝且 Project/history/dirty/revision/selection/redo 与工程字节均不变（该回归同时修掉了失败后元数据摘要读取 Chat 上下文 `asset_count` 的崩溃）。
- `tests/ui/test_qt_workspace_assistant_chat_edit_coverage_semantic.py`：真实 160x96 `preview_25fps.mp4` 与真实 backend 上，一条 Direct edit 分别写入居中 Cross Dissolve（切点帧不被任何单帧解释、转场外两侧仍精确命中源帧、Undo 恢复硬切、Redo 复现）、不透明度关键帧（片段尾部画面真实变暗、Undo 恢复第 49 帧原亮度）、播放头处 split（Timeline 三张卡、两次裁切后仍各自命中源帧、Undo 回到两张卡）与字幕 cue（同一视频帧的字幕带出现 ≥150 个变化像素与白色字形像素、Undo 后逐像素回到写入前、Redo 复现）；四者都断言一次 `AI chat edit` history entry。
- `tests/ui/test_qt_workspace_assistant_chat_edit_media_semantic.py`：真实 160x96 `preview_25fps.mp4`（每帧一条颜色斜坡，Monitor 像素可识别源帧）与真实媒体 backend。断言直接剪辑提交后 Program Monitor 时长正确、切点两侧 seek 命中对应源帧（0.48 s→12、1.2 s→30、1.44 s→36）、播放跨过切点继续推进、Undo 后 1.8 s 显示只存在于未裁剪片段的第 45 帧并仍可播放、Redo 后恢复 1.48 s 并可再次播放；第二个用例在 `FULL_SCAN_PENDING` 期间完成一次直接剪辑并播放 on-demand 帧，随后释放后台校验、由一次真实 Direct edit 触发扫描，`FULL_SCAN_READY` 之后断言两个 Clip 的区间、轨道名、时长与“已写入”消息都不被证据提交改变，且校验后的媒体仍能播放同一剪辑。浮窗助手会停用 Workspace 窗口而 Program transport 只在窗口激活时播放，因此播放断言前按真实用户动作折叠助手（该行为是既有产品语义，本轮未修改 preview/media owner）。

## 14. 口播精剪的转写与停顿证据（2026-12-01 交付）

### 14.1 用户结果与 owner

剪辑任务（§10/§11）的审阅新增一个可选输入：一段**带时间转写**（SRT）。选择它即声明本次任务属于口播精剪——保留讲述者的结论及其必要论据、保持讲述顺序、优先删整句；不选时任务形态完全不变。一个任务只有一种证据策略：选定转写后 `AiEditTask` 不接受同时存在的 `visual_plan`/`longform_plan`，审阅也会关掉抽帧选项，因此口播精剪不会既上传图像又上传转写。它复用同一条 `AiEditTaskOwner` 步骤链、同一个 `AiCandidateContext`/`parse_candidate_response`、同一个 `EDIT_APPLY_AI_CANDIDATE` 事务，不新增任务类型、候选格式、preview 引擎或 writer。

| 职责 | owner |
| --- | --- |
| 源时间上的语音/停顿测量（解码、门限、区间划分） | `movix.media._speech_evidence`（私有；唯一生产 consumer 是下面的 app owner） |
| 转写读取、cue 与停顿对齐、切点校验/吸附、证据载荷与报告文本 | `movix.app._ai_voiceover` |
| 任务步骤、冻结证据、阶段与 Retry | `movix.app._ai_edit_task`（`AiEditTask.voiceover` / `.speech`） |
| 候选装配、闭合解析与逐段本地校验 | `movix.app._ai_candidate_plan`（`AiCandidateContext.speech`、`AiCandidatePlan.speech`） |
| 取证线程与结果编组 | `movix.ui.qt._workspace_assistant_ai.AiSpeechEvidenceJob` |

### 14.2 本地证据（离开设备的数据）

- 转写由用户显式选择，只用 UTF-8 解码，字节上限 256 KiB、条数上限 400、单条 300 字符；进入请求载荷的只有 cue 文本、精确 cue 区间与停顿区间，文件名与本地路径都不出设备（只在本机审阅与任务摘要中显示）。
- 停顿由该素材**自己的**已确认 Audio Stream 测量：经 `decode_audio_with_pyav` 按 5 s 块解码到 16 kHz 单声道 float32，20 ms 一跳求均方，门限取 `max(p10 + 8 dB, p90 − 35 dB)`；语音段与停顿段带 40 ms 迟滞、最小语音 120 ms、最小停顿 150 ms。区间落在源 presentation time 上，精度即 20 ms 分析栅格，产出的边界随后被吸到编辑帧栅格。
- 载荷（`movix.ai.voiceover-evidence.v1`）只含：Asset/Stream 不透明身份、分析区间、精确 cue 区间与文本、精确停顿区间、门限与策略 token、覆盖限制文本。不含文件名、本地路径、像素或音频；不上传音频、代理或原媒体，也不运行任何语音识别。
- 同机单次测量（不是性能门）：180 s / 16 kHz 单声道素材端到端 `0.26 s`，40 段语音与 41 段停顿，语音总长精确 `88.0 s`；取证在私有线程内运行，界面线程只接收一次终态结果。
- 该证据是 session-only：不进入 Project、history、dirty、revision、Recovery 或任何持久文档；关闭助手、切标签或关标签即丢弃。

### 14.3 切点规则与拒绝矩阵

| 情况 | 行为 |
| --- | --- |
| 边界落在已测得停顿内（含停顿端点）或素材首尾 | 按声明使用，无调整 |
| 边界落在语音中，且对齐编辑帧后最终写入的剪点距原请求 ≤ `0.3 s` | 移入该停顿并对齐编辑帧；逐条记入 `cut_adjustments`、plan `warnings` 与审阅 |
| 边界落在语音中，但对齐后实际剪点距原请求 > `0.3 s`（含"到停顿边界够近、帧对齐后超限"） | 整条拒绝 `ai_candidate_cut_not_on_pause`（`CUT_NOT_ON_PAUSE`），details 报出最近的合法剪点与其距离，零副作用 |
| 边界落在分析区间外 | 拒绝 `ILLEGAL_RANGE`（`CUT_OUT_OF_RANGE`） |
| plan 的 Asset/视频 Stream 不是被测量那条素材 | 拒绝 `ai_candidate_voiceover_evidence_invalid` |
| 转写不可读/非 UTF-8/为空/无时间码/越界/重叠/超限 | 证据步骤 typed 失败（`ai_voiceover_*`），不生成候选；可 Retry 同一冻结选择 |
| 素材没有语音（全静音）、没有已确认音频流或有音频但无 binding/样本率 | 证据步骤 typed 失败（`NO_SPEECH`/`NO_AUDIO_STREAM`/`MEDIA_UNREADABLE`） |
| 多素材或无法唯一确定素材 | 审阅不提供转写输入，任务保持原形态（不猜主角素材） |

### 14.4 步骤、失效与撤销（含写入前预览）

- `AiEditTaskStep.TRANSCRIBE` / `AiEditTaskPhase.TRANSCRIBING` 在 `GENERATE` 之前运行：`confirm` 先返回取证步骤，取证成功才把 `AiSpeechEvidence` 冻结进任务并继续生成；失败落 `AiEditFailureStage.SPEECH`（可 Retry，重复同一冻结转写选择），不存在"先发请求再补证据"。
- 迟到的取证结果只有在 `TRANSCRIBING` 阶段且属于同一 task 与同一 take 时被接受；Stop/关闭/切标签/任务替换后一律丢弃。
- **写入前预览**：`generation_succeeded` 对 `AiEditTask.preview_before_apply` 为真的任务（由 `voiceover` 冻结，也只能由它冻结）返回 `NONE` 并把阶段置为 `PREVIEW`，不安排自动 Apply；候选在既有隔离预览中呈现（`candidate_preview_project` + `validate_candidate_against`），`Preview`/`Apply`/`Reject` 走与独立粗剪完全相同的既有入口。`PREVIEW` 属于任务的在飞阶段：它阻塞新请求与模式切换，可被 Stop、stale 或显式 Apply 结束；`applied()`/`apply_failed()` 接受 `PREVIEW`，因为对该预览的显式 Apply 就是这次确认所授权的写入。候选一旦失效（真实工程提交、授权或目标变化），任务转 `STALE` 且 Apply 不可达。
- 写入仍是一次事务、一个 history entry（`AI rough cut`）、一次 Undo/Redo；口播精剪不改变 Apply、stale、保存重开语义，也不新增持久字段。

- 口播任务的证据补查（§15）只从本节的冻结证据裁剪：`transcript_window_payload` 返回窗口内已有 cue，`pause_detail_payload` 返回窗口内已测得的语音/停顿区间——两者都不重读 SRT、不重新解码音频、不改变本节的切点规则；写入前的 `PREVIEW` 与显式 Apply 语义不变。

### 14.5 非目标

语音识别（ASR）、说话人分离、音频事件分类、词级时间戳（karaoke）、音频/代理上传、多素材讲述合并、整段重排生成、Partial Accept 与多候选。转写来源目前只有用户提供的 SRT；本地 ASR 需要单独的依赖、模型下载与首启体验决定。

### 14.6 验证入口

- `tests/media/test_speech_evidence.py`：真实生成音轨（4 段 220 Hz 爆发 + 已知静音）的解码、语音/停顿区间与边界精度、区间完整覆盖、最小停顿口径、停顿查找、静音素材不编造语音、取消、非音频 binding 拒绝。
- `tests/app/test_ai_voiceover.py`：共享 SRT 读取、cue 对齐与 basis token、帧栅格窗口、切点吸附/拒绝、转写读取拒绝矩阵（空/无时间码/越界/重叠/非 UTF-8/缺失/超限）、证据载荷不含路径与文件名、覆盖限制、静音素材与不可读媒体的 typed 拒绝。
- `tests/app/test_ai_edit_task_voiceover.py`：`confirm` 先取证、取证成功才生成、别条素材的证据被忽略、失败 Retry 复用同一选择、取消后不能推进、请求载荷包含转写与停顿且不含本地路径、pause 对齐候选原样接受、句中切点拒绝、`0.3 s` 内吸附并入审阅、未授权素材的证据拒绝。
- `tests/ui/test_qt_workspace_assistant_voiceover_semantic.py`：真实生成 A/V 素材 + 真实 SRT 的正式 Workspace 语义 Driver 闭环——审阅不发不写、确认后本地测量、请求不含图像、**完整请求中不含 SRT 文件名/路径/媒体名**、候选停在可预览态且预览前后 Project/history/dirty/播放头不变、显式 Apply 后一个 `AI rough cut` entry、一次 Undo/Redo、Save 后重开剪辑保留且落盘字节不含证据/文件名/候选身份；句中切点 typed 拒绝且零写入；预览期 Stop 零写入；生成后真实工程提交使候选失效、Apply 不可达且零写入；转写不可读时步骤失败、Retry 只重跑取证。

## 15. 受限证据补查与候选修订（2026-12-02 交付）

本节 supersede §10.5/§11.5 中"通用 Agent 循环与任意工具注册表"的非目标表述的**范围**说明：被禁止的是开放式循环、任意工具注册表、模型直接调用工程 API 与自动重试循环。本节的补查是闭合枚举的三种本地只读动作、有硬预算、只由已确认任务驱动，仍属同一受控范围，不构成第二执行路径。用户可观察行为由 [AI Editing Requirements §12.15](../product/AI_EDITING_REQUIREMENTS_V0_1.md#1215-p1-已实现受限证据补查-agent2026-12-02) 拥有。

### 15.1 owner 与用户结果

- 协议与预算 owner 是私有 `movix.app._ai_evidence_followup`（`__all__ = ()`）：三种动作的闭合枚举、严格信封解析、确定性校验、轮/请求/帧/文本/范围预算、账本、typed refusal/incomplete/stale 与修订请求。它不发送请求、不抽帧、不读转写文件、不持有线程/计时器、不写工程。
- 顺序仍是 `movix.app._ai_edit_task`：新增阶段 `EVIDENCE` 与步骤 `EVIDENCE`，以及 `evidence_requested`/`evidence_succeeded`/`evidence_failed`/`evidence_incomplete`（失败阶段 `EVIDENCE`，Retry 重发同一冻结生成请求）与 `revision_requested`/`revision_refused`。
- 本地证据仍属于既有 owner：转写窗口与停顿细节来自 `movix.app._ai_voiceover` 已读取/已测量的冻结证据（新增 `transcript_window_payload`/`pause_detail_payload`，**不重读 SRT、不重新测量音频**）；代表帧沿用 `AiVisualAnalysisOwner` 与 `build_local_visual_sampling_plan` 的本地范围抽样，不新增解码器或第二抽样路径。
- 候选格式、严格解析、`build_edit_candidate`、隔离预览、`EDIT_APPLY_AI_CANDIDATE` 唯一事务、history/Undo/Redo 与 stale 规则完全不变；模型永远只能返回"证据请求"或"候选"。

### 15.2 闭合请求格式（`movix.ai.evidence-followup.v1`）

- 模型回答仍是"恰好一个 ```json 围栏块"。只有 `schema` 等于本协议名的文档由本协议解析；其他文档（包括候选、纯文本、多个围栏块）完全交给既有候选解析器，因此本协议永远不会重新解释候选。
- 信封字段闭合为 `schema`、`requests`；每个请求字段闭合为 `kind`、`asset_id`、`stream_id`、`start_seconds`、`end_seconds`、`reason`。`kind` 只能是 `frames` / `transcript_window` / `pause_detail`；时间边界必须是精确秒文本字符串。未知字段、未知 kind、缺字段、类型错误、空轮次一律整条拒绝，不猜修、不截断。
- 请求进入 generation 上下文的**只**是一份只读证据块（`evidence_followup`，含已用轮次、逐请求的类别/范围/原因/结果或拒绝、总覆盖限制）与固定规则文本；修订进入的是 `candidate_revision` 闭合块。两者都不含路径、文件名、凭据、诊断或媒体字节。

### 15.3 预算、授权与拒绝矩阵

```text
轮数            每任务 3（MAX_EVIDENCE_ROUNDS）
每轮请求        2（MAX_EVIDENCE_REQUESTS_PER_ROUND）
代表帧          全程 6（MAX_EVIDENCE_FRAMES），单个帧请求至多 4 张（本地范围抽样器为准）
单请求范围      30 s（MAX_EVIDENCE_SPAN），且必须位于已授权媒体区间内
文本证据        12,000 字符（MAX_EVIDENCE_TEXT_CHARACTERS，按实际载荷计量）
候选修订        2 次（MAX_CANDIDATE_REVISIONS）
```

| 情况 | 行为 |
| --- | --- |
| 素材 / Stream 不在冻结授权内 | `ai_evidence_asset_not_authorized` / `ai_evidence_stream_not_authorized`，整条拒绝 |
| 范围越界、空范围或帧请求未对齐编辑帧 | `ai_evidence_range_out_of_bounds` / `ai_evidence_range_not_aligned` |
| 单请求超范围预算 | `ai_evidence_range_limit` |
| 一轮无法至少为每个帧请求读 1 帧（如剩余帧预算不足） | `ai_evidence_frame_limit`，整轮拒绝，不静默丢弃某个请求 |
| 某个帧请求实际解码帧数使全程超过 6 帧 | 该请求 `ai_evidence_frame_limit` typed refusal，本轮其他已完成结果保留 |
| 类别不在任务策略内（如无转写的素材要 cue、口播任务要图像但未授权） | `ai_evidence_category_not_authorized`；新类别在读取前显示审阅，用户拒绝后记录 typed refusal 且不发送 |
| 重复请求 | `ai_evidence_duplicate_request` |
| 轮数/请求数/文本超限 | `ai_evidence_round_limit` / `ai_evidence_request_limit` / `ai_evidence_text_limit`（预算耗尽按 typed incomplete 结束，不重试） |
| 发送目标改变 | `ai_evidence_service_target_changed`，任务结束，旧证据不发往新目标 |
| Stop / 关闭助手 / 切标签 / 工程或 media revision 变化 | 会话 invalidate/close；迟到交付零副作用，不复活任务（后台 `FULL_SCAN` 只提升证据等级不改变 media token）；同一轮中已完成的请求保留为本轮事实，未读的请求记录 typed refusal |
| 同一轮包含两个帧请求 | 逐条串行读取：每个请求各自经 `build_local_visual_sampling_plan`、同一授权/发送目标/stale/取消边界，各自得到 delivery 或 typed refusal；全部完成后才 `evidence_succeeded` 并重发生成请求 |
| 修订达到上限 | `ai_candidate_revision_limit`，保留当前可 Apply 的候选并显示证据缺口 |

### 15.4 修订语义

- 修订只从"已呈现候选 + `PREVIEW` 阶段"开始，原因取自闭合枚举（`cut_mid_sentence`/`pause_too_short`/`missing_sentence_context`/`duration_off_target`/`user_keep_or_remove`），并携带当前候选身份与其精确源区间；模型只能重发同一闭合候选格式。
- 修订不写入 Project、不推进正式播放头；预览仍由既有候选预览提供，写入仍须用户显式 Apply 并经最终提交边界复核。达到上限是 typed 失败而不是自动重试。

### 15.5 非目标

任意工具/函数注册表、开放式 Agent 循环、MCP/Skill 平台、脚本或 Shell 执行、Project/Timeline API 调用、路径或文件身份读取、整段视频/音频上传、ASR、跨任务记忆、非 ROUGH_CUT 任务的补查（增量与 Chat 编辑本批不含证据补查）、候选持久化与多候选。

### 15.6 验证入口

- `tests/app/test_ai_evidence_followup.py`：三类合法动作、未知动作/任意参数/路径/脚本/工程操作拒绝、范围与素材/Stream 越权、类别扩张需新授权、轮/请求/帧/文本/范围预算、类别拒绝、发送目标改变、轮次上限与 typed incomplete、迟到/关闭/stale 丢弃、修订结构与上限、本地窗口载荷不含文件名或路径、生成上下文携带冻结证据块（epoch 变化）；同一轮两个帧请求各自记账（不同 request_id/范围/帧数）、其中一个被拒绝时另一个结果保留、6 帧上限按真实交付精确生效、帧预算不足时整轮前置拒绝、第一条交付后 stale 的第二个结果被丢弃。
- `tests/app/test_ai_edit_task_evidence.py`：`EVIDENCE` 阶段与步骤、预算耗尽/失败阶段与 Retry、取消与 stale 不推进、跨任务证据不可注入、预览修订上限与既有 Apply 不受影响。
- `tests/ui/test_qt_workspace_assistant_edit_task_media_semantic.py`：真实 `preview_25fps.mp4` 上的一轮两个帧补查——两个请求分别经各自的本地范围抽样计划解码与分析、两次 delivery 都进入下一次生成请求且不含图片；第二个分析失败时保留第一个 delivery 与第二个 typed refusal；第二个请求执行期间的真实工程提交或 Stop 使任务 stale/cancelled、零写入且第一个结果仍记录为事实。
- `tests/ui/test_qt_workspace_assistant_evidence_semantic.py`：真实生成 A/V 素材 + 真实 SRT 的正式 Workspace 语义闭环——候选前补查一轮转写窗口与停顿细节、第二次请求只含该证据且不含图像/文件名/路径、Apply 一次事务与一次 Undo/Redo；帧请求触发新类别审阅、拒绝后不发图像且以 recorded refusal 继续、Stop 零写入；审阅期间的一次真实工程提交使任务 stale，不再读取证据且零写入；候选修订的结构化请求、播放头与工程不变、第二次允许、第三次 typed 上限。

## 16. 本机自动转写作为转写来源（2026-12-03 交付）

本节把 §14 的转写输入扩展为**两种来源**：用户提供的 SRT 与本机自动转写。它不新增任务类型、候选格式、证据 schema、预览或 writer：两种来源都在 `movix.app._ai_voiceover` 汇成同一个 `AiTranscriptInput`，其后的一切（停顿测量、证据载荷、切点规则、审阅、隔离预览、`EDIT_APPLY_AI_CANDIDATE`、stale）逐字不变。模型目录、下载/校验/发布、离线语义与失败词汇由 [本机自动转写 Contract](../media/LOCAL_SPEECH_TRANSCRIPTION_V0_1.md) 拥有；用户可观察行为由 [AI Editing Requirements §12.16](../product/AI_EDITING_REQUIREMENTS_V0_1.md#1216-p1-已实现本机自动转写作为口播精剪的转写来源2026-12-03) 拥有。

### 16.1 owner 与数据流

- `AiTranscriptSelection` 变成判别式选择：`source = srt_file` 时携带 `path`/`name`（文件名与路径只留在本机），`source = local_asr` 时只携带 `model_id`——本机转写**没有文件**，因此路径与非空文件名在该分支被结构性拒绝，后续步骤不可能读到审阅没有披露的文件；
- `AiTranscriptInput`（冻结值）持有 `source`/`label`/`cues`/`digest` 与本机转写时的 `language`/`language_probability`/`model_id`。`label` 只用于本机审阅与任务摘要（SRT 的文件名或模型的 catalogue 名），永不进入 provider 载荷；
- `build_speech_evidence(asset, transcript=…, edit_rate, cancelled)` 不再自己读文件：SRT 由 `read_transcript_input`（既有 `caption_import` 解析器 + 文件读取），本机转写由 `movix.app._ai_local_asr.transcription_input` 产出；两条路径的 cue 都在进入测量前再过一次「在素材内、有序、不重叠」校验；
- `AiSpeechEvidence.transcript` 保留来源信息，`transcript_name`/`transcript_digest` 成为只读投影，因此既有消费者（审阅、补查、载荷）不需要分支。

### 16.2 请求载荷

`movix.ai.voiceover-evidence.v1` 的字段集合不变，`transcript_source` 从一句话变成一个闭合块：

```text
srt_file  → {kind: "srt_file", writing: "human-written timed transcript"}
local_asr → {kind: "local_asr", writing: "recognized on the user's machine",
             model: <catalogue model_id>, detected_language: <str|null>,
             detected_language_probability_rounded: <float|null>}
```

`coverage_limits` 与补查的 `transcript_window` 说明按来源措辞：SRT 说明「措辞未经校验」，本机转写说明「在本机识别，词可能听错，即使时间区间正确；专名与数字须按不确定处理」。载荷仍不含音频、媒体、文件名、路径、模型目录与候选身份；字节预算仍由 `MAX_EVIDENCE_CHARACTERS` 拥有。

### 16.3 步骤、阶段与失败

- 任务步骤链不变：`confirm` 仍先返回 `TRANSCRIBE`（`TRANSCRIBING` 阶段）。本机转写的三个阶段（解码素材音频 → 加载模型 → 识别语音）作为 `AiSpeechTranscriptionStage` 走与终态相同的 `emit` 通道，由面板显示；它不是新任务阶段，也不改变 Stop/Retry/Router 语义。
- 两个 job 分担取证：`AiSpeechEvidenceJob`（SRT 文件）与 `AiSpeechTranscriptionJob`（本机模型）。两者产出同一对终态类型（`AiSpeechEvidence` / `AiSpeechEvidenceFailure`），`AiSession.start_speech` 只按 `selection.source` 选择 job。
- `AiSpeechEvidenceFailure` 新增 `retryable`：安装类失败（依赖缺失、模型缺失/不可加载、下载/校验/写盘失败）为 `False`，转写类失败（无语音、识别失败、解码失败）为 `True`。`AiEditTaskOwner.speech_failed(..., retryable=…)` 保持既有语义：不可重试的失败不提供「Retry 一定能成功」的承诺。
- 取证失败后仍可修正：`AiEditTaskOwner.update_review` 接受「`FAILED` 且失败阶段为 `SPEECH`」的相位，并把任务送回 `REVIEW`。这正是「改选另一种转写来源」的落点——没有读到、发送或写入任何东西，因此不需要新任务；其他任何失败仍保留自己的恢复面。

### 16.4 预览、Apply 与失效

`preview_before_apply` 仍只由「口播任务」冻结，因此本机转写与 SRT 一样停在 `PREVIEW` 等待显式 Apply；`EDIT_APPLY_AI_CANDIDATE` 仍是唯一写入，一次事务、一次 Undo/Redo。证据与转写仍是 session-only：取消、关闭助手、切换标签、工程或授权变化一律丢弃迟到结果，不写 Project/history/dirty/revision。

### 16.5 非目标

工程内转写管理与持久化、多素材/批量转写、词级时间戳/按词剪辑、说话人分离、音频事件分类、GPU/自动设备、CLI/MCP 转写入口、模型热切换、把识别结果写回 Caption 轨。

### 16.6 验证入口

- `tests/media/test_speech_models.py`：catalogue 固定性、三态判定、下载/校验/发布/中断/取消/网络失败、未完成目录修复、无数据目录。
- `tests/media/test_speech_recognizer.py`：解码复用（16 kHz 单声道 float32）、源区间偏移映射、20 ms 量化与夹取、重叠/空行/越界处理、无语音、缺模型、超长素材、取消、阶段顺序、依赖缺失、目录不可加载、中文简体提示。
- `tests/app/test_ai_local_asr.py`：Review 投影与依赖门、job 阶段与证据、载荷 `local_asr` 与非路径约束、安装类/转写类失败可重试性、取消零上报、安装 job 进度与失败、`AiTranscriptInput` 摘要只覆盖 cue。
- `tests/ui/test_qt_workspace_assistant_transcribe_semantic.py`：真实 A/V 素材 + 真实 Workspace 语义 Driver——两种来源与模型行（名称/大小/许可）、安装前阻断与显式下载后解锁、请求只含本机转写证据且无文件名/路径/图像、候选预览前后 Project/history 不变、Apply 一次事务与一次 Undo/Redo、失败后 SRT 入口仍在并可 Retry 成功。
- `tests/ui/test_qt_workspace_assistant_voiceover_semantic.py`：SRT 来源的既有闭环不回归（同一载荷结构、同一预览与 Apply）。
