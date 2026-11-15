# Movix v2 AI 剪辑 Agent 开发调查与实施计划

## 1. 文档状态与用途

- 状态：**PROPOSAL / 开发调查结果**。
- 本文用于把 AI 剪辑 Agent 拆成后续可实施任务，不替代 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md)，也不自动接受新的 Architecture、Contract、Protocol、Project JSON 或公共 API。
- 现有产品要求已经锁定“候选生成、本地校验、用户接受后进入同一 Project”的结果；本文补充实现顺序、调查结论和第一批实现边界。
- 本文不授权代码修改、依赖安装、网络接入、模型/provider 接入或 Git 操作。后续实施任务仍需按本计划读取 Product、ADR 和相关 Contract，并单独获得写入授权。

直接依据：

- [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md)
- [ADR-0009：本地 Rust 引擎与 AI relay 边界](../adr/0009-local-rust-engine-and-ai-relay-boundary.md)
- [Project Context](../PROJECT_CONTEXT.md)

## 2. 调查结论

### 2.1 目标用户闭环

目标不是聊天窗口，而是一个受约束的专业视频编辑 Agent：

```text
导入一批素材
  → 用户用自然语言描述成片目标
  → AI 读取已授权的素材上下文
  → 生成可审阅的候选剪辑计划
  → 在 Movix 内快速预览
  → 用户修改、拒绝或接受
  → 接受后写入同一 Core Project
  → 用户手动导出，或明确授权 AI 调用现有 Export / Delivery
```

候选生成期间，用户仍可继续手动编辑。未接受候选、失败、取消和 stale 都不能修改 Project、history、dirty 或 revision。

### 2.2 第一批产品范围

第一批只做已确认素材上的**可编辑硬切首稿**，用于验证完整闭环：

- 根据自然语言目标选择和排序 Asset/Stream；
- 为每个素材给出精确 source range 和目标位置；
- 形成 Append、Insert、Overwrite、Move、Trim、Split、Delete 等已交付结构语义的候选；
- 生成可定位的变化摘要、素材使用/跳过清单和未满足项；
- 候选与当前 Project 隔离预览；
- Accept All、Reject、依赖闭合的 Partial Accept、Regenerate from current Project；
- 接受后进入现有 editing transaction、history、Undo/Redo、Save/Reopen、Preview 和 Export；
- AI 导出只能调用现有 Export / Delivery，不能建立第二条导出路径。

Effects、Transitions、Titles、Graphics、Color、复杂音频、变速、Multicam、自动转写、语义镜头理解和跨工程风格记忆不属于第一批，除非对应领域已经有完整 Product、Contract 和生产实现。

### 2.3 技术路线结论

当前实现阶段由 Python 完成 AI 编排、上下文整理、候选计划生成和 UI 接线；计划格式必须是语言无关的值语义，不能绑定 Python dataclass 布局。

长期执行边界服从 ADR-0009：Rust 是未来共享剪辑引擎的目标 owner，负责候选校验、编译、依赖闭合和本地应用。当前 Python 仍是生产 owner，因此不能为了提前迁移而建立 Python/Rust 双跑、fallback 或第二套 mutation 路径。

媒体解码、Program Preview、Export 和 Delivery 继续复用现有 owner。AI 不直接操作 FFmpeg、PyAV、Qt Timeline 或 Project JSON。

## 3. 外部开源项目调查

外部项目只用于借鉴工具组织和产品模式。实际复用代码前必须单独核对许可证、依赖、维护状态和数据发送政策。

| 项目 | 可借鉴内容 | 不直接复制的部分 |
| --- | --- | --- |
| [KinoCut](https://github.com/KyaniteLabs/kinocut) | 类型化工具、执行护栏、验证回执、结果可追溯 | 不让它的媒体模型或 FFmpeg 工具成为 Movix Project owner |
| [Rushcut](https://github.com/RFingAdam/rushcut) | 编辑器无关的工具契约、后端边界、统一操作名 | 不引入多后端并列 owner 或兼容 adapter |
| [OpenChatCut](https://github.com/0xsline/OpenChatCut) | Skill 组织、MCP 工作流、对话到时间线的交互 | 不复制其产品模型、渲染链或数据结构 |
| [OpenClip Agent Skills](https://github.com/OpenClip-App/agent-skills) | 任务型 Skill 的拆分方式和提示词结构 | 不把远端服务或脚本直接视为 Movix 执行层 |
| [WeftCut](https://github.com/WeftCut/WeftCut) | AI 驱动时间线的用户体验 | 不复制其桌面技术栈和工程模型 |
| [cuttingfloor](https://github.com/Mvp2o-ai/cuttingfloor) | 媒体 seek、按字幕剪辑、render 等工具命名 | 不让 headless 工具绕过 Movix editing/history |
| [mcp-video](https://github.com/rhkiswani/mcp-video) | FFmpeg/Remotion 工具封装和 CLI/MCP 组织 | 不把命令行参数当成领域 Contract |
| [edit-ai](https://github.com/deonmenezes/edit-ai) | 破坏性操作前的显式确认 | 不接受其外部项目的状态或权限模型 |

外部调查的共同结论是：可靠的 Agent 都需要结构化工具、明确确认点、可验证结果和执行回执；没有一个项目可以直接替代 Movix 的 Core、editing、Preview、Export 和历史边界。

## 4. 建议的 Agent 边界

### 4.1 责任分层

```text
AI Provider / MCP / Skill
  → 生成不可信候选计划和解释

Movix AI Relay / Orchestrator
  → 整理授权上下文、提交请求、接收候选、管理任务生命周期

Movix Plan Validator
  → 校验身份、revision、精确时间、媒体证据、轨道锁、依赖和能力范围

Existing Editing / Core
  → 生成唯一合法 mutation transaction，提交 history / dirty / revision

Existing Program / Preview / Export / Delivery
  → 预览已接受 Project，或在用户授权后执行导出
```

AI relay 可以返回意图解释、素材引用、候选操作和 provider metadata，但不能拥有 Project、history、Preview、Export 或接受事务。

### 4.2 第一批内部工具面

第一版控制在以下私有操作范围内，不立即公开成 MCP 产品 API：

```text
inspect_workspace
inspect_sequence
inspect_media
propose_edit_plan
validate_edit_plan
preview_edit_plan
accept_edit_plan
reject_edit_plan
```

这些名称是开发导航，不是当前公共 API。正式 Contract 确定前不得加入 package `__all__`、API Map 或对外兼容承诺。

### 4.3 Skill 组织

Skill 只描述用户任务和限制，不持有剪辑业务逻辑。首批可以有：

- `create_highlight_cut`：按目标时长和节奏生成硬切高光候选；
- `remove_silence`：仅在音频证据和对应编辑语义完成后启用；
- `organize_story`：根据用户指定结构重新排序候选片段；
- `make_short_version`：从已接受 Project 生成受控时长版本。

每个 Skill 都必须声明：输入范围、允许读取的数据、允许生成的 action family、不可执行项、预览方式和接受边界。

## 5. 候选计划与预览原则

### 5.1 Candidate Edit Plan 最小语义

后续 Contract 任务需要至少覆盖以下事实：

```text
request_id
tab/session identity
project identity
source revision / sequence identity
authorized read scope
authorized mutation scope
operations[]
  asset_id / stream_id
  source_range (frame aligned)
  record_range (frame aligned)
  target_track_id
  operation kind
dependency group
warnings[]
unsupported_items[]
usage summary
provider / data boundary summary
```

候选必须引用稳定 Asset/Stream/Track/Clip 身份和精确帧范围，不能只保存文件名、像素位置、秒数文本或渲染后视频路径。

### 5.2 预览策略

第一批优先复用现有 Program 语义和 Preview 能力，在候选隔离上下文中展示结果：

- 当前 Project 的 Program Preview 和 Export 继续只消费已接受 Project；
- 候选预览必须明确标记为 Candidate，不得覆盖或伪装成当前 Project；
- 候选预览不得产生 Project/history/dirty/revision；
- 接受候选后再由普通 Timeline、Program、Save 和 Export 消费真实 Project。

“候选是 immutable Project snapshot、operation overlay 还是临时编译结果”仍需下一轮 Architecture/Contract 任务选择；实现前不能自行形成第二 Project writer。

### 5.3 AI 导出

AI 导出只允许走以下路径：

```text
Candidate ready
  → 用户 Accept
  → Project transaction 成功提交
  → 用户明确选择“接受并导出”
  → 现有 Export / Delivery freeze request
  → 现有 queue / report / atomic publication
```

AI 不得从候选直接生成一个绕过 Project 的视频，也不得绕过现有导出报告、失败恢复和原子发布语义。

## 6. 素材检索与 RAG 分期

### 6.1 第一阶段：结构化索引

第一批不以向量 RAG 为前置条件。先使用现有媒体观察和可扩展的结构化索引：

```text
asset_id / stream_id
duration / frame rate / dimensions
media validation state
transcript when already available
user metadata / bin
thumbnail or representative-frame identity
audio availability
```

结构化过滤先解决“当前工程中有哪些可用素材、哪些素材满足时长/轨道/媒体状态约束”。

### 6.2 第二阶段：语义检索

只有当用户需要从大量素材中按含义寻找内容时，才增加 embedding/RAG：

- “找出所有海边和人物笑脸镜头”；
- “找出讲话清晰、没有明显抖动的片段”；
- “找适合开场的镜头”。

RAG 只负责返回候选 Asset/Stream/时间范围和证据，不能直接修改时间线。每个检索结果仍需经过当前媒体 revision、授权范围和本地 Plan Validator。

### 6.3 暂不做的记忆

第一批不保存跨工程用户风格记忆、跨项目素材缓存、自动上传完整媒体、完整 Project 到云端或远程渲染结果。

## 7. 开发分期与依赖顺序

### 阶段 A：协议和纯领域基础

- 确定 Candidate Edit Plan 的语言无关字段和 typed failure；
- 明确 request baseline、stale、取消和接受 commit point；
- 为已交付 editing 操作建立候选到合法 mutation 的映射；
- 不接 provider、网络、Qt 入口或 MCP 公共服务。

### 阶段 B：本地假 provider 闭环

- 使用确定性 fake provider 生成候选；
- 接入真实素材索引、Plan Validator 和候选状态；
- 接入候选隔离预览；
- 通过 Accept/Reject/Regenerate/Apply 证明同一 Project 和 history；
- 用语义 Driver 验证 stale、失败、取消和多标签隔离。

### 阶段 C：真实 AI relay

- 增加用户可理解的数据授权摘要；
- 接入一个 provider；
- 保持 relay 只返回不可信候选；
- 本地重新校验所有身份、revision、时间和能力；
- 网络失败、拒绝上传和迟到结果都不能修改 Project。

### 阶段 D：现有导出闭环

- Accept 后调用既有 Export / Delivery；
- 支持手动导出与“接受并导出”两条用户入口；
- 复用现有冻结、队列、报告、失败恢复和原子发布；
- 不增加 AI 专用 writer 或 exporter。

### 阶段 E：RAG 与高级能力

- 结构化检索稳定后再加入 embedding/RAG；
- 逐项增加字幕、音频、效果或其他 action family；
- 每项能力必须先完成自己的 Product/Contract/生产实现，再加入 Agent 可用范围。

## 8. 第一条建议实施需求

> **AI 粗剪首稿闭环：用户从当前标签的已确认素材中描述目标时长和风格，Movix 生成可审阅的硬切 Candidate Edit Plan，用户可预览、拒绝或接受；接受后以一个统一 editing transaction 写入时间线，并可手动导出或明确授权 AI 调用现有 Export / Delivery。**

通过条件：

1. 提交前可见当前标签、Sequence、读取范围、修改范围、数据边界和不支持项；
2. 候选逐项列出 Asset/Stream、source range、目标轨道、变化摘要和跳过原因；
3. 候选预览与当前 Project 的 Program Preview、Save、Export 隔离；
4. Accept All、Reject、依赖闭合的 Partial Accept 和 Regenerate from current 均有明确结果；
5. 接受失败时 Project、history、dirty、revision 完全不变；
6. 接受成功后可以普通编辑、Undo/Redo、Save/Reopen、Preview 和 Export；
7. AI 导出必须先完成接受事务，再调用现有 Delivery；
8. provider 返回非法、过期、越权或未支持操作时，产品显示失败或降级原因，不伪装成功。

## 9. 当前 FRONTIER 与停止线

下一轮实现前仍需单独锁定：

- Candidate Edit Plan 的正式 Contract 和公共/私有 owner；
- 候选预览采用 snapshot、overlay 还是其他隔离表示；
- AI task owner 与现有 Workspace per-tab lifecycle 的接线；
- 第一批真实 provider 与数据授权界面；
- Apply/Partial Accept 的依赖闭合和 history transaction 细节。

在这些问题锁定前，禁止：

- 直接修改 Project JSON 或 Core Project；
- 让 AI/MCP 直接调用 FFmpeg、PyAV、Qt Timeline 或 editing 私有方法；
- 建立第二条 Timeline、Preview、Export 或 Project writer；
- 以 RAG、向量库、Skill 或 MCP 工具数量冒充 Agent 产品完成；
- 将 provider 声称支持的 effects、titles、audio、color 或 speed 自动加入产品范围；
- 为了“先跑起来”保留 Python/Rust 双 owner、fallback 或双写。

## 10. 验证与交付要求

后续每个实施任务至少应覆盖：

- 领域层：计划解析、精确时间、身份/revision、依赖闭合和失败原子性；
- 跨模块：Workspace 标签归属、Media observation、editing transaction、Preview、Save/Reopen、Export；
- UI：候选与当前 Project 的区分、Accept/Reject/Partial Accept、状态、取消、stale 和数据授权；
- 安全边界：未授权数据不发送，远端候选无直接执行权；
- 人工/正式入口：真实 `movix` 中完成“导入素材 → 生成候选 → 预览 → 接受 → 导出”主路径，并检查控制台无 traceback；
- 代码与测试：聚焦回归、相关 Contract 测试、依赖扫描、旧路线删除扫描和 `git diff --check`。

完成第一条闭环后，才能评估 RAG、Skill 扩展、MCP 公共服务和更多自动化剪辑能力。

## 11. P1 已实现：Assistant 对话基础设施（2026-11-18 交付）

本节记录已经落地的第一层基础设施，用于后续 Candidate Edit Plan。它是**开发文档**，不是 Contract，也未新增公共 API、Project JSON 字段或编辑能力。当前实现只负责“对话请求与响应生命周期”；聊天消息仍然不能被当作剪辑命令。

### 11.1 分层与 owner

```text
Assistant 面板（每标签一份，movix.ui.qt）
  → 每标签一个对话 session（movix.app._ai_conversation.AiConversationOwner）
  → provider-neutral 事件边界（AiStreamEvent / AiStreamEventKind）
  → provider adapter（AiChatProvider：本轮 = API Key adapter，测试 = Fake）
```

- `movix.ui.qt._workspace_assistant` 仍是唯一 Assistant 呈现 owner，设置页复用同一面板；没有第二个 Settings 窗口、第二个 Provider owner 或第二套聊天窗口。
- `movix.app._ai_conversation` 拥有每标签消息列表、唯一活动请求、取消与重试；它是 session-only 状态，不进入 Project、history、dirty、revision、selection、playhead、media state、Recovery、Export 或 Project JSON，重启不恢复未完成请求。
- `movix.app._ai_provider` 拥有非密 provider 配置、typed 失败词汇、流式事件、API Key adapter 与 gateway；provider 原始 HTTP/JSON/SSE 结构只存在于此模块内。
- `movix.app._ai_credentials` 是唯一可以读写 API Key 明文的模块。
- `movix.app._ai_provider_fakes` 只服务测试与开发，产品 UI 不提供选择，也不作为 fallback。

### 11.2 凭据安全边界

- 平台：Windows 用户级 DPAPI（`CryptProtectData`/`CryptUnprotectData`，`CRYPTPROTECT_UI_FORBIDDEN` + 应用熵值），密文写入 `<app-data>/Movix/ai/credentials/<provider>.credential`，原子替换。
- 不含第三方运行时依赖（只用 `ctypes`/`os`），因此未新增 `keyring` 等包，也未进入 `movix.core`。
- 非密配置（provider kind、auth mode、model、endpoint）单独存放于 `<app-data>/Movix/ai/provider.json`；写入器只接受闭合字段，secret 无法被写入该文档。
- 没有可用安全后端的平台返回 typed `api_key_storage_unavailable`，绝不降级为明文文件或环境变量。
- **凭据绑定（2026-11-18 复审返修）**：每条记录在同一个 DPAPI 密文内携带一个 binding token（`credential_binding_for(config)` = provider kind + 规范化 endpoint；scheme/host 大小写与末尾斜杠归一化，model 不参与）。`load` 只在 binding 与调用方当前目标一致时返回密钥，否则抛 `api_key_binding_mismatch`；退役的 v1 记录（裸密钥、无 binding）抛 `api_key_unbound`，永不可用。因此“密钥属于另一个 endpoint”是**存储记录自身的属性**，不依赖删除补偿成功、不依赖 Send 按钮禁用，也不依赖进程内状态，重建 gateway / 其他标签 / 重启后结论相同。
- 失败是 typed 的：`api_key_storage_unavailable` / `api_key_missing` / `api_key_invalid` / `api_key_read_failed` / `api_key_write_failed` / `api_key_delete_failed` / `api_key_binding_mismatch` / `api_key_unbound`。异常消息、`repr`、日志、对话消息和事件都不包含密钥或 `Authorization` header；provider 错误正文中出现的密钥串在进入失败消息前被替换为 `[redacted]`。
- 密钥只在 `create_provider()` 调用期间从 store 取出并交给 adapter；`AiProviderStatus` 只报告“是否有密钥”，不返回内容。UI 输入框保存后立即清空，默认 `Password` echo。

### 11.3 Provider adapter 边界

```python
class AiChatProvider(Protocol):
    def stream(self, request, *, emit, is_cancelled) -> None: ...
    def probe(self, *, timeout_seconds) -> None: ...   # 连接测试
```

- 事件只有 `request_started`、`text_delta`、`status_changed`、`usage_updated`、`request_failed`、`request_cancelled`、`request_finished`；状态是稳定 token（`connecting`/`streaming`），文案由 Qt catalogue 拥有，不携带伪造百分比或剩余时间。
- `AiChatRequest` 携带 request identity、session-only conversation identity、`user`/`assistant` 消息和超时；model/endpoint/密钥属于 adapter 的配置，不进入事件。OpenCode Go 请求使用真实 `Movix/0.1` User-Agent 与 `x-opencode-session`，不冒充其他客户端。
- 本轮 API Key adapter 使用 OpenAI-compatible `POST {endpoint}/chat/completions` + SSE，`usage` 仅在 provider 返回时使用。HTTP 通过可替换的 `AiHttpTransport` 端口注入，测试用真实字节驱动解析与失败映射，不需要网络。
- Codex 模式：**接口存在，但不是本轮选用的集成面（仍然 FRONTIER）**。2026-11-18 复审核对了本机与官方资料：
  - 本机（`codex-cli 0.169.0`，`codex` 在 PATH，`~/.codex/auth.json` 存在即账号登录态）实际提供 `codex app-server`，自带 `daemon`/`proxy`/`generate-ts`/`generate-json-schema` 子命令，`--listen` 支持 `stdio://`（默认，JSONL）、`unix://`、`ws://` 与 `off`；`codex login` 提供 ChatGPT 账号登录与 `--with-api-key`/`--with-access-token` 两种凭据来源。
  - 官方资料（`learn.chatgpt.com/docs/app-server`）明确写着：`app-server` 是 **experimental、不支持 production workload**；协议是双向 JSON-RPC 2.0（线上省略 `"jsonrpc":"2.0"` 头），WebSocket transport 亦标注 experimental/unsupported；该方法面随第一方客户端（VS Code/JetBrains/Xcode/桌面应用）一起演进，没有对第三方消费者的稳定性或向后兼容承诺。
  - 因此要区分三件事：**接口存在**（已核实，可 stdio/JSONL 驱动）、**版本稳定性**（未建立：experimental，随 CLI 版本漂移，无外部 SLA）、**是否选用**（本轮不选用）。不选用的具体理由：它把 Movix 绑到 Codex 自己的进程监督与账号凭据（`~/.codex/auth.json`）上，而本层只需要一个 provider-neutral 对话适配器，已由 API Key adapter 满足；同时仓库尚未有"Codex owned credential / app-server 进程生命周期"的产品与安全决定。
  - 结论：本轮**不实现** Codex adapter，不猜测 OAuth、CLI 协议、token 刷新，也不读取或复用 Codex 的登录态文件；保留 provider-neutral seam，待单独任务决定是否以 app-server 进程边界（版本锁定 + 能力探测）或账号 provider 接入。

### 11.4 流式事件生命周期

```text
idle
  → send(): 追加 user + pending assistant（WAITING）
  → request_started            → STREAMING
  → text_delta…                → 追加增量文本
  → usage_updated              → 记录 usage（不伪造）
  → request_finished           → FINISHED（唯一 terminal）
  | request_failed             → FAILED（唯一 terminal，可 retry）
  | request_cancelled          → CANCELLED（唯一 terminal）
```

- 同一请求只能进入一个 terminal：`_terminate` 对已 terminal 的请求返回 `None`，后续 terminal 事件被丢弃。
- provider 正常返回但始终没有 terminal 事件时，runtime 按 `FAILED / ai_invalid_response` 收口，保留已接收文本并允许重试；成功必须有协议完成证据。
- adapter 抛出异常（adapter 自身缺陷）转成 `PROVIDER` typed failure，不会让异常穿透 Qt。
- 重试只在 `FAILED` 后可用；重试是**新 request identity**，复用同一条 assistant 轮次而不重复 user 消息；cancelled 的回复文本不进入后续请求上下文（history 只包含 user 轮次与 `FINISHED` 的 assistant 轮次）。
- `usage` 只在 provider 真正返回时展示/记录，缺失就是缺失。

### 11.5 取消与迟到事件策略

- `cancel()` 立即撤销结果接受权：请求标记 terminal、置取消标志、assistant 消息标 `CANCELLED`，并立即发布 `request_cancelled`；不谎称远端计算已停止。
- 取消后 provider 仍可能继续产生事件（测试里的 fake 会故意继续发）；runtime 对已 terminal 的请求丢弃全部后续事件，因此消息文本、状态和按钮不会再变化。
- 关闭标签时 `WorkspaceWindow` 在既有 per-tab 收尾里调用 `layout.shutdown_assistant()` → panel → session `close()`；随后 worker 的任何事件都不再发布，Qt 信号发射失败也被吞掉，迟到响应不能复活 UI 或写入其他标签。
- 每个标签的 panel/bridge 各自拥有会话，切标签只是切换可见面板；其他标签的 session 不变。
- 连接测试同样按代次接受：被取消、被新一次测试取代或标签已关闭的结果不会翻转当前状态。

### 11.6 设置与对话的用户表面

- 入口：Assistant 头部齿轮（`movix-assistant-ai-settings-toggle`）→ 同一面板内的设置页。服务商选项为 DeepSeek、OpenCode Go、自定义（OpenAI 兼容）；API Key 是认证方式，不再作为服务商名称或重复的单项认证下拉框。
- 选择预设会填好接口地址和默认模型，只需输入 Key 后保存；默认模型在主表单使用可编辑下拉框，支持不区分大小写的包含搜索、列表选择与自定义模型名；保存后复用既有配置的 model 字段作为后续请求默认值并跨重启保留。Endpoint 收入可展开的高级设置，自定义接口默认展开。预设属于既有 API Key transport 的 UI 默认值，不增加持久字段、provider kind 或第二 adapter；切换服务商仍需通过凭据绑定校验。
- 官方配置来源：[DeepSeek](https://api-docs.deepseek.com/)（`https://api.deepseek.com` / `deepseek-flash`）、[OpenCode Go](https://opencode.ai/docs/console/go/)（`https://opencode.ai/inference/go/openai/v1` / `glm-5.3-flash`）。内置模型目录取自上述官方文档（非实时联网查询）；DeepSeek 提供 Flash/Pro，Go 列出官方文本模型，通过其跨 API 翻译沿用 Chat Completions transport。模型可在主表单搜索、选择或手动输入。Go 主要面向编程 Agent，设置页如实显示其客户端政策限制；未取得真实 Key 联调证据，不承诺 Movix 请求会被服务端接受。
- 浮窗底部保留既有 resize grip，但其所在行使用与面板一致的背景，不再显示独立黑色底条；圆角与唯一外边框不变。
- 保存：一次保存校验非密字段并（仅在输入框有内容时）写入密钥；校验失败零写入。删除密钥是独立入口。
- 测试连接只测试**已保存**的配置；表单有未保存改动时明确提示先保存，避免测的不是正在显示的值。
- 对话：transcript 与写作建议共用同一滚动区，Send 仅在“配置完整 + 有密钥 + 无活动请求”时可用，Stop 只在请求运行中可见，Retry 只在 FAILED 后可见。
- 连接测试与流式请求都在工作线程执行，GUI 通过 queued signal 接收；所有静态文案走既有 `i18n/movix_zh_CN.ts` 与 `.qm`。

### 11.7 交付证据与剩余边界

- `tests/app/test_ai_provider.py`：配置解析/拒绝矩阵、设置文档往返、gateway 状态、真实 HTTP 字节的 SSE 解析与认证/网络/超时/非法响应映射、探活、DPAPI 往返/缺失/损坏、明文不落盘、密钥不进失败消息。
- `tests/app/test_ai_conversation.py`：事件顺序、增量合并、terminal 唯一性、取消、迟到事件丢弃、无 terminal 收口、adapter 异常、重试身份、busy/empty/closed 拒绝、history 过滤、连接测试代次。
- `tests/ui/test_qt_workspace_assistant_ai_semantic.py`：真实 Workspace 控件驱动的设置打开/返回、密钥隐藏与显示、保存/删除/测试连接、增量流式显示、Stop、失败后 Retry、标签隔离、关标签后迟到事件零副作用、无配置时 Send 禁用、中英文文案，以及 Project/history/dirty/revision/workspace revision/layout 偏好/工程字节/selection/playhead 全部不变。
- 未覆盖：真实 provider 账号与真实网络、正式 Windows 物理窗口/DPI/焦点/输入法、代理与企业网关、非 Windows 安全凭据后端（当前 typed 不可用）。

### 11.8 下一步：Candidate Edit Plan 接入点

下一层接在这里，且**不**复用聊天消息作为命令：

```text
AI conversation（已完成）
  → Candidate Edit Plan（未实现：需先锁定 Contract 与 owner）
  → Movix 本地校验 / 依赖闭合
  → 候选预览（与当前 Program Preview 隔离）
  → 用户 Accept / Partial Accept / Reject
  → 现有 editing transaction / history / dirty / revision
```

进入下一轮前仍需单独锁定（与本轮停止线一致）：Candidate Edit Plan 的正式 Contract 与公共/私有 owner、候选预览的隔离表示、AI 任务 owner 与标签生命周期的接线、数据授权摘要的产品文案、以及 Accept 的依赖闭合与历史事务边界。聊天 runtime 目前只提供“对话文本 + typed 失败 + 取消/重试”，不提供任何 Plan、工具调用或 Project mutation 入口。

### 11.9 复审返修（2026-11-18）

P1 复审确认了五个实现缺陷和一个调查结论错误，本节记录触发条件、修复与回归入口；未扩展 MCP、RAG、剪辑执行或 Project schema。

| 问题 | 触发条件 | 修复 |
| --- | --- | --- |
| 认证凭据可跟随重定向 | provider 端点返回 3xx 时，`urllib` 默认自己重建请求并保留 `Authorization`，可把 API Key 送到另一 host，甚至 `https`→`http` 降级 | 唯一 transport 使用拒绝一切的 `_NoRedirectHandler`（3xx 作为 `HTTPError` 答案返回，不再发第二个请求），并对最终响应 URL 做 origin 复核作为第二道护栏；`300–399` 统一映射为新的 typed `ai_redirect_refused`。stream 与 probe 共用同一 transport，两条路径都被覆盖，且失败前不会向新目标发送凭据 |
| 空/截断流被报告为成功 | 连接在 `[DONE]` 之前关闭、或 provider 返回空响应 | 成功必须有协议完成证据（`data: [DONE]` 或非空 `finish_reason`）；空流报 `ai_invalid_response`（"empty stream"），提前 EOF 报 `ai_invalid_response`（"ended before the completion event"）。已到达的文本保留在消息里 |
| provider 静默返回被当作完成 | adapter 没有发出 terminal 事件就返回 | 运行时按 `FAILED` + `ai_invalid_response` 收口，保留已收到文本并允许 Retry；不再合成 `FINISHED` |
| SSE `error` 未脱敏 | provider 在流内 `error.message` 里回显密钥 | 所有失败在发布前统一经过 `_sanitized`（HTTP 状态正文、SSE error、transport 缺陷三条路径），密钥替换为 `[redacted]` 并截断；`AiFailure`/事件/异常/`repr` 均不含密钥 |
| 设置保存部分成功 | 新 endpoint 已写入但新密钥保存失败 → 新 endpoint + 旧密钥仍可发送 | 产品设置页改走唯一 `AiProviderGateway.save_settings(config, api_key=…)`：先写密钥、再写文档；改 endpoint/provider 且未提供新密钥时先尝试删除旧密钥。**修正（2026-11-18 复审）**：删除补偿只是清理，不是安全保证（见 §11.10）；真正的保证是凭据记录内的 binding，任何残留密钥都不会与当前 endpoint 组合成可用 provider |
| 损坏 `provider.json` 破坏 Workspace 构造 | 文档是非 UTF-8、损坏 JSON 或不可读 | `load()` 改为按字节读取：解码/解析失败一律读作"未配置"，`gateway.config()` 再兜底任何读取异常；读取不改写、不删除原始字节。构造与设置页在损坏文档下正常工作（表单为空、Send 禁用） |
| Codex 调查错误 | 原文"没有已文档化的可嵌入本地接口"与本机事实不符 | 更正为"接口存在（`codex app-server`，JSONL/stdio 等），官方标注 experimental、无第三方稳定性承诺，本轮不选用"；理由与后续条件见 §11.3 |

回归入口：`tests/app/test_ai_provider.py`（重定向拒绝含本地 loopback 两服务断言 + stream/probe 双路径、完成证据矩阵、脱敏矩阵、`save_settings` 五种失败/成功组合、非 UTF-8/损坏/不可读文档不破坏读取且字节不变）、`tests/app/test_ai_conversation.py`（无 terminal 返回 → FAILED + 保留文本 + Retry）、`tests/ui/test_qt_workspace_assistant_ai_semantic.py`（密钥保存失败后仍只能用旧 endpoint/旧密钥发送、文档保存失败后 Send 禁用、损坏文档仍能启动且字节不变，均断言 Project/history/revision/dirty 不变）。

### 11.10 复审返修：凭据绑定（2026-11-18，P1 收敛）

**复现（上一轮实现的实际漏洞）**：`save_settings` 先写新密钥、再写配置文档；当文档写入失败且补偿删除也失败时，异常被吞掉。此时 `provider.json` 仍是旧 endpoint，密文记录已是新密钥；`status()` 只用 `present()` 判断“有记录” → `ready = True`，`create_provider()` 组合**旧 endpoint + 新密钥**并允许发送/探活。删除补偿失败是可能发生的（权限、句柄、磁盘错误），所以“补偿成功”不能作为正确性前提。

**最小持久绑定设计（本轮新增，非静默扩展）**：
- 唯一 owner 仍是 `movix.app._ai_credentials`（无第二凭据 owner、无明文备份、无 fallback）。
- 记录格式升为 `MOVIX-AI-APIKEY-2`：`DPAPI({"binding": <token>, "key": <secret>})`；binding 与密钥在同一段认证密文内，不可单独篡改。退役的 `MOVIX-AI-APIKEY-1`（裸密钥）读取时报 `api_key_unbound`，按 ADR-0006 不做迁移。
- 私有端口签名变更：`ApiKeyStore.load(provider_id, *, binding)` / `save(provider_id, api_key, *, binding)`；`present()` 仍只表示“存在记录”。
- binding token：`credential_binding_for(config)` = `<provider kind>|<normalized endpoint>`；归一化 scheme/host 大小写与末尾斜杠，保留 path/query，port 仅在显式时出现。model/认证方式变化不移动凭据目标，因此保留密钥；endpoint 或 provider kind 变化使旧记录失效。
- 受影响边界（全部为私有）：`_ai_credentials` 端口与记录格式、`_ai_provider` 的 `AiProviderGateway.status()/create_provider()/save_settings()` 语义与新增 typed `AiFailureCode.CREDENTIAL_BINDING`、Assistant 设置页的密钥状态文案（`_AssistantSettingsView`）。**未**新增公共 API、`__all__` 导出、API Map 条目、Project JSON 字段或任何 Project/editing 语义。

**修复**：
- `status()`：只有 binding 与当前 endpoint 一致才 `ready = True`；不一致时 `ready = False` 且 `problem = api_key_binding_mismatch`（`has_api_key` 仍为 True，以便用户删除该记录）。
- `create_provider()`：以当前 binding 读取密钥；不一致/未绑定直接抛 typed `CREDENTIAL_BINDING`，因此 `send`、`test_connection`/`probe`、其他标签与重建后的 gateway 都无法发送错配凭据。
- `save_settings()`：删除补偿的异常仍被吞，但不再是安全前提——残留密钥绑定的是新 endpoint，而文档仍是旧 endpoint，状态与 provider 创建都会拒绝它。改 endpoint 且未给新密钥时，旧记录同样因 binding 不匹配而不可用（删除只是清理）。
- `present()` 不再被当作可用性依据。

**回归**（`tests/app/test_ai_provider.py`、`tests/ui/test_qt_workspace_assistant_ai_semantic.py`）：完整七步（旧 endpoint+旧密钥 → 写新密钥成功 → 文档写失败 → 补偿删除失败 → `status` 不可用、`create_provider`/`test_connection` 拒绝 → 重建 gateway 仍拒绝 → 成功保存后恢复）以及真实 DPAPI 记录跨 gateway 重建、binding 归一化矩阵；UI 侧在同一状态下验证两个标签都禁用、设置页显示“属于另一个接口地址”且仍可删除，修复后发送使用新 endpoint，并断言 Project/history/revision/dirty 不变。
