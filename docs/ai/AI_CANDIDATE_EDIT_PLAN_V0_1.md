# AI Candidate Edit Plan（粗剪与非空时间线增量编辑）契约 v0.2

## 1. 状态、owner 与范围

- 状态：**Accepted**。§1–§8 为顺序粗剪（2026-11-19 交付，v0.1）；§9 为非空时间线增量编辑候选（2026-11-22 交付，v0.2）；§10 为助手剪辑模式与受控任务编排（2026-11-23 交付，v0.3）。本契约拥有两种 AI 候选格式、本地绑定、验证与失效不变量；用户可观察行为由 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md) 拥有，实施顺序与证据由 [AI 剪辑 Agent 开发计划](../architecture/MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md) 拥有。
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

`AiCandidateOwner`（每标签一个，session-only）持有最多一个候选：

```text
present(plan)            换成新的、已验证的候选
refresh(snapshot)        用给定快照重算可用性（不悄悄复活、不改写旧候选）
invalidate(code)         失败/拒绝/显式失效
begin_apply(candidate)   预留唯一一次 Apply，重复返回 APPLIED
mark_applied / mark_apply_failed
reject / clear / close
```

`validate_candidate_against(plan, snapshot)` 在 Apply 前逐项复核，任一不符即拒绝：

- tab/session/runtime/generation 与冻结 binding 一致；
- `edit_version`（含 `project_revision`）一致；
- Project/Sequence/Timeline 身份一致，`edit_rate`/`canvas` 一致；
- 目标轨决定一致（复用同一 main 轨或仍可新建同一 `track_id`）且目标仍无内容；
- 授权 Asset 仍在工程内；每段流仍已确认、区间仍合法、frame-size 默认仍逐值相同。

生命周期边界：

- 候选只属于原标签会话；切标签不迁移，其他标签不显示、不可应用；关标签即丢弃（`AiCandidateOwner.close()`），迟到响应零副作用。
- 候选不进入 Project JSON、history、dirty、revision、Recovery、Export 或跨重启缓存；保存重开只恢复已应用的 Core 工程内容。
- 工程或素材变化后候选标为不可应用（`STALE` 或具体退回码），仍可审阅但 Apply 不可用；用户只能基于当前工程重新生成，不做 rebase。
- 生成失败（非法响应/超时/网络）与"按当前工程重新生成"是不同动作：Retry 只在冻结输入仍与当前绑定一致时重发同一请求；Regenerate 用当前工程与当前授权新建请求。

## 8. 验证入口

- `tests/app/test_ai_candidate_plan.py`：上下文/预算/授权、提取与严格解析矩阵、非法时间与越界、重复区间、段数上限、放置确定性、预览与提交同源（`build_edit_candidate` 与操作批）、失效矩阵、owner 单次 Apply/拒绝/关闭、失败批次的零副作用。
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
- 冻结项：tab/session/runtime/generation、Project/Sequence/Timeline、`ProjectEditVersion`、授权 Clip/Track 集合与逐 Clip/Element 结构、相关素材与分析上下文、请求身份。`authorization_id` 是这些事实的内容摘要，因此"改变选择、编辑工程、切标签、关标签或媒体事实变化"都会使冻结值不再匹配。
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
| Project 移动（冻结上下文与当前工程不再一致） | `STALE` |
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

- 工程、edit version、锁轨、目标 Clip 结构或媒体事实变化后候选标为 stale（`STALE` 或具体退回码），仍可审阅但不可 Apply；用户只能基于当前工程**重新生成**，不做 rebase。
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
| 工程编辑版本变化 | 候选按 §7 规则 stale，任务投影 `STALE`，只可新建任务，不 rebase |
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
| 工程/编辑版本/素材授权变化 | 任务 `STALE`：迟到的答案不被解析、不被写入，也不自动 rebase 到新基线。生成期间发生的变化同样投影 `STALE`，不会退化为“可 Retry 的解析失败”。 |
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
