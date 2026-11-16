# AI Candidate Edit Plan（顺序粗剪）契约 v0.1

## 1. 状态、owner 与范围

- 状态：**Accepted（2026-11-19 交付）**。本契约拥有 AI 顺序粗剪候选的格式、本地绑定、验证与失效不变量；用户可观察行为由 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md) 拥有，实施顺序与证据由 [AI 剪辑 Agent 开发计划](../architecture/MOVIX_V2_AI_EDITING_AGENT_DEVELOPMENT_PLAN.md) 拥有。
- 实现 owner：`movix.app._ai_candidate_plan`（私有模块，`__all__ = ()`）。生产 consumer 有三个，且只有三个：真实 Assistant 面板（生成/审阅入口）、`WorkspaceCommandRouter` 的 `EDIT_APPLY_AI_CANDIDATE`（唯一提交入口）与每标签 Program Monitor 的隔离候选预览。没有测试专用生产入口。
- 本轮范围：一条视频 Media 轨上的顺序硬切；素材自身音频沿用既有 Clip/Element 语义（`original`）或纯视频片段（`silent`）；目标 Sequence 必须**无任何内容**；一次候选一次事务、一次 Undo。
- 非目标：声音内容理解/ASR、整段视频上传、contact sheet 之外的内容理解、RAG、多 Agent、工具/脚本执行、转场、特效、变速、字幕、配乐、自动导出、候选持久化与重启恢复、多候选并行、非空时间线增量修改。
- 已授权的代表帧分析（[AI 授权代表帧分析契约](AI_VISUAL_ASSET_ANALYSIS_V0_1.md)）可以作为**只读输入**进入生成上下文；它不改变本契约的响应格式、校验或 Apply 语义。

本模块不新增第二套 Clip/Track/时间模型：候选复用 Core `Time`/`FrameRate`/`TimeRange`、`PlacementComponent` 与既有 app placement 的 frame-size 默认，落地复用 `movix.editing` 的 `AddTrackEdit`/`PlaceClipsEdit`/`SetMainMediaTrackEdit`。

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
