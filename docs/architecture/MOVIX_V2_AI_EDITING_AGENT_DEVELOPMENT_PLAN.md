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

进入下一轮前仍需单独锁定（与本轮停止线一致）：Candidate Edit Plan 的正式 Contract 与公共/私有 owner、候选预览的隔离表示、AI 任务 owner 与标签生命周期的接线、以及 Accept 的依赖闭合与历史事务边界。数据授权摘要的产品文案已由 §12 交付，但只覆盖只读素材元数据；代表帧/内容上下文与任何 Plan 数据类别仍需逐类授权决策。聊天 runtime 目前只提供“对话文本 + typed 失败 + 取消/重试”，不提供任何 Plan、工具调用或 Project mutation 入口。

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

## 12. P1 已实现：AI 素材只读上下文与剪辑方案建议（2026-11-19 交付）

本节记录已落地的第二层基础设施：用户授权一组已导入素材后，助手依据真实素材元数据给出可读的剪辑建议。仍**只读**：没有 Candidate Edit Plan、没有 Timeline 修改、没有媒体上传或内容分析。本文不是 Contract；公开行为要求见 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md) §12.2/§12.7，公共名称仍以 package `__all__` 为准（本层全部为私有模块）。

### 12.1 owner 与分层

```text
Media Panel 选择 owner（movix.ui.qt，每标签 session-only）
  → 助手面板：范围选择 + 发送前数据摘要 + Send intent（movix.ui.qt）
  → 只读上下文快照（movix.app._ai_asset_context，纯值 + builder）
  → 对话 runtime 的请求冻结、授权 epoch 与 history 过滤（movix.app._ai_conversation）
  → provider adapter（_ai_provider，只序列化 role/content）
```

- Core/Media 继续拥有 Asset/Stream 身份、expected baseline、持久校验记录与用户 metadata；上下文只读投影，不重算、不修复、不探测。
- `movix.app._ai_asset_context` 拥有快照值、字段闭合列表、请求预算、JSON payload 与提示词文本。它是唯一决定“能发什么”的地方。
- `AiConversationOwner` 拥有请求级快照、授权 epoch、Retry 复用与 history 过滤；它从不读取 Workspace，因此运行中的请求不会被后续选择或工程变化扩大。
- Qt 只拥有范围 intent、摘要呈现与 Send/Stop/Retry 入口；composition root 只把本标签的 Project 与 `MediaPanelRuntime.selected_asset_ids` 两个只读来源绑定给面板。
- Provider adapter 不读取 Workspace/Project/素材库；它只把 `system`/`user`/`assistant` turn 序列化成自己的协议。
- 没有第二对话 runtime、第二选择 owner、第二凭据 owner、第二发送路线或 test-only 生产入口。

### 12.2 授权工作流与范围语义

- 三档范围：不附带（默认）、素材面板当前选中、当前工程全部素材。
- “当前选中素材”= 本标签 Media Panel 的 ordered selection（含 Ctrl/Shift 多选）。Timeline Clip 选择、播放头、视口、搜索/筛选结果都不是授权输入；Project 范围只读 `Project.assets`。
- 发送前摘要始终可见：附带数量（含范围来源）、发送字段类别、当前配置的服务商 endpoint、以及“不上传媒体文件、缩略图、音视频”。选中范围额外说明“素材面板卡片而非时间线片段”。摘要在助手窗口/侧边栏内是一个有界滚动区域：小窗口下完整授权说明仍可到达，草稿与 Send/Stop/Retry 始终可见，回复区保留自己的空间。
- 只要存在可重试的失败请求，摘要必须先说明 **Retry 将重发什么**（原请求的范围来源与数量、字段、目标服务商），再单独说明当前范围只用于新消息。旧请求的授权不能用当前范围来解释，撤销/改变范围也不会改写 Retry 的说明。
- 选择范围并点击 Send 就是本次请求的授权；没有逐条消息确认弹窗。范围选择是面板的 session-only 状态，不进入 Project、layout 偏好或任何持久文档。
- 打开工程时 Media Panel 会把第一个 Asset 设为当前选择（既有产品行为），但默认范围仍是“不附带”：选中状态本身不授权任何发送。
- 空选中与空工程是 typed 拒绝（`SELECTION_EMPTY`/`PROJECT_EMPTY`），草稿保留并给出可读说明；“缩小范围”的入口就是同一个范围控件。

### 12.3 发送字段与诚实未知

payload schema `movix.ai.asset-context.v1`（只读 JSON，作为**一个 system turn 的数据块**，不是用户文本）：

```text
scope / read_only / asset_count / fields
assets[]
  asset_id            稳定 Asset 身份
  name                产品显示名（user display_name 覆盖或导入名）
  media_type          video / audio（当前 StreamKind 只有这两种）
  duration_seconds    精确秒文本：有限小数，或不可终止时 "n/d"
  duration_status     known / unknown / differs
  validation          full_scan_ready / full_scan_pending / full_scan_failed
  declared_frame_rate_unverified  仅 header 声明，未经 cadence 证明
  streams[]           stream_id / kind / duration_seconds / frame_rate /
                      frame_rate_mode / width_pixels / height_pixels /
                      sample_rate_hz / channels
  tags / notes        用户提供的低风险 metadata
```

- 分辨率与声道来自 `ExpectedMediaBaseline.physical_streams`（已持久化的导入事实，按 Stream binding 匹配）；帧率只取已证明的 `VideoStream.frame_rate`（`UNKNOWN` 时 null），header 声明单独标注 unverified。
- 缺失、未探测、失效或未验证的事实一律 `null`/`unknown`，从不填默认值。时间只由 Core `Time`/`FrameRate` 精确值格式化，不经过 `float`。
- 永不进入 payload：绝对路径、用户目录、工程保存路径、`file_identity`/文件大小/mtime、API Key 或认证信息、诊断内容、媒体字节、缩略图、音频/视频样本、未授权的其他 Asset、其他标签或未授权 Project 内容。
- 名称、标签、备注属于不可信数据：它们只出现在 JSON 数据块内，提示词明确要求把它们当作数据而非指令；固定规则还要求模型声明“未观看素材”、不识别人物/动作/对白/精彩瞬间、不把建议称为可执行计划、建议时间范围必须落在已给时长内，并区分已核实技术事实、用户提供信息与待确认假设。
- 不启动新的媒体探测、解码、ASR、视觉理解或后台索引；读取与发送产生的观察调用为零（由测试计数断言）。

### 12.4 请求冻结、历史携带与 Retry

- Send 时按当前标签同步构建快照；此后素材选择、工程、标签或 metadata 变化都不影响该请求。面板随后用同一 Project 值重绘摘要，保证“看到的摘要”与“发出的快照”一致。
- 快照的 `epoch` = `sha256(scope + 规范化 JSON payload)`，是**授权内容身份**。
- 对话条目记录所属 epoch；provider 请求 = 固定身份说明（+ 可选冻结上下文，同一 system turn）+ **仅同 epoch** 的历史 turns（身份说明见 §14）。因此：
  - 默认“不附带”的纯聊天共享 epoch `""`，多轮历史和以前一致；
  - 切换到选中/工程范围、或改变授权素材集合，会开启新 epoch，上一范围的 turns 不会随历史再次发送；
  - 撤销范围或改回“不附带”后，旧素材元数据（含上一轮回复文本）不会经历史重新发出；
  - 重新授权同一范围（内容相同）得到同一 epoch，可以继续该授权下的对话。
- Retry 是新的 request identity，复用失败请求冻结的**同一快照对象**与同一 epoch，不读取当前选择或工程；用户改选素材后应使用新的 Send。取消的请求不可 Retry（沿用既有语义）。
- 设备上展示的 Retry 说明来自 runtime 暴露的冻结快照（`retry_context`）而不是重新构建的当前上下文，因此“说明的范围/数量/字段”与实际重发的 system turn 逐项一致；消息型失败（无素材）也明确说明“不附带素材”。新的 Send 或 Stop 消费该失败状态后说明立即消失，不会解释随后运行的其他请求。
- 上下文只在当前会话与当前请求使用：不新增持久化 schema，不写 Project JSON、Recovery、JSONL 或日志；重启不恢复。

### 12.5 请求预算与失败表面

- 预算：单请求最多 40 个 Asset、32,000 个字符；两者是独立上限，任一先到即拒绝。字符预算计量**实际写入 system turn 的 JSON 文本**——同一次 `json.dumps(indent=2, sort_keys=True)` 结果既用于检查也用于发送（含缩进与键名，固定指令头不计入）；不再存在“紧凑表示通过、缩进表示超限”的第二口径。超限是 typed `BUDGET_EXCEEDED`（携带 `asset_count`/`limit`/`size`，`size` 即该实际文本长度），**不静默截断**素材列表或备注；摘要与状态行给出计数/大小与缩小范围的说明，GUI 不做逐素材探测或阻塞扫描。普通双流素材在 40 个时可能先触发字符上限，这是预期结果，不以提高上限或截断规避。
- 失败表面：空选择、空工程、超限、provider typed 失败、取消都使用既有 Qt catalogue 文案；Retry 只在 FAILED 后可见，Stop/迟到事件丢弃/关标签零复活沿用 §11。
- 传输失败、认证失败、超时与取消不改变 Project；未发送数据的授权随请求结束失效。

### 12.6 交付证据与剩余边界

- `tests/app/test_ai_asset_context.py`：字段闭合与 payload 形状、精确秒与分数帧率、未知/不一致时长为 null、工程顺序与选择顺序、未知选中 ID 不被替换、空选择/空工程/素材数预算拒绝、按实际发送 JSON 的字符预算（接受、40 普通素材拒绝、紧凑表示通过但发送文本超限时仍拒绝且 `size` 等于实际文本长度、长备注不截断）、epoch 与发送文本的内容身份、路径与媒体身份不泄露、构建前后 Project 语义快照不变。
- `tests/app/test_ai_conversation_asset_context.py`：system turn 位置与用户文本不变、同 epoch 保留历史、撤销/改变范围丢弃旧 epoch、纯聊天历史、Retry 复用冻结快照（改选素材与改 metadata 后仍为原快照）、`retry_context` 只暴露失败请求的冻结快照（消息型失败为 None、新 Send 清除）、取消不可重试、快照不被 runtime 修改、非法上下文在产生消息前拒绝。
- `tests/ui/test_qt_workspace_assistant_asset_context_semantic.py`：真实 Workspace/语义 Driver 的三档范围与实时计数、空选择清空与恢复、选中/工程范围的工作流与生产 provider 请求捕获、冻结快照、Retry 复用与新 Send 采用新范围、失败后撤销/改变范围时 Retry 说明与原请求一致（说明的范围/数量/字段/服务商与捕获请求相符，当前范围只描述新消息）、消息型失败的 Retry 说明、撤销范围、取消/失败/超限恢复、标签隔离、关标签后迟到结果零复活、诚实未知与零新观察调用、正式主题下 360×420 与 420×620 的完整授权说明滚动可达且草稿/按钮/回复区可用、中英文文案，以及 Project/history/dirty/revision/workspace revision/layout 偏好/selection/playhead/工程字节不变。
- 未覆盖（仍 `DEFERRED`）：真实 provider 账号与网络内容质量、正式物理 Windows 窗口/DPI/焦点/输入法；AIE-REQ-174 的代表帧/contact sheet 视觉上下文、任何内容理解/检索（RAG）、Candidate Edit Plan 与 Timeline 执行均未实现。模型回复只可读，不能被当作可执行剪辑计划。

## 13. P1 已实现：顺序粗剪 Candidate Edit Plan 最小闭环（2026-11-19 交付）

本节记录本轮锁定的实施边界与证据。稳定格式、不变量与失效语义由 [AI Candidate Edit Plan Contract](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md) 拥有；用户可观察行为由 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md) 拥有。本文只说明选择、代价与真实接线。

### 13.1 本轮锁定的六个边界（回应 §9 FRONTIER）

| 未决项 | 本轮选择 | 理由与代价 |
| --- | --- | --- |
| Candidate Plan 的 owner 与公开面 | `movix.app._ai_candidate_plan`，**私有**（`__all__ = ()`）；真实 consumer 只有 Assistant 面板、`EDIT_APPLY_AI_CANDIDATE` 与 Program Monitor 候选预览 | 候选格式尚未有第二个跨模块消费者，公开它会把未稳定 schema 变成兼容承诺；唯一稳定公共增量是通用 `movix.editing.build_edit_candidate` 与 `ApplyAiCandidateCommandPayload` |
| 计划/预览/应用各阶段身份与失效 | 应用铸造 `AiCandidateIdentity`（tab/session/runtime/generation + `ProjectEditVersion`）与 `AiCandidateBinding`（+ 冻结授权 Asset 集）；`AiCandidateSnapshot` 把身份与同一时刻的 Project 绑在一起；Apply 前逐项复核 | 模型声明的任何身份都不采信；`snapshot` 让“审阅的事实”和“复核的事实”是同一读 |
| 复用 Compiler / editing / Program / Preview | 不复用 `movix.compiler` Simple Plan（它从 locator 造整份 Project，等于第二工程入口）；候选只产出 `AddTrackEdit`/`PlaceClipsEdit`/`SetMainMediaTrackEdit` 批，预览与提交共用 `movix.editing.build_edit_candidate`；预览切到既有 Program Monitor 的 admission/preflight/编译/解码栈 | 一个实现产出“被审阅的图”和“被提交的图”；代价是候选预览需要临时把 Monitor 切到候选值，因此显式标记并强制恢复真实工程 |
| Apply 原子性与 Undo/Redo | 一个 `ProjectEditRequest`，Router 先复核 `expected` 版本再 `ProjectSession.editing.execute`；失败零副作用；`AiCandidateOwner` 只允许一次 Apply | 复用既有单事务/单 history；重复点击、迟到结果和旧 candidate identity 都被 owner 与版本复核双重拒绝 |
| AI 远端上下文的专用授权摘要 | 专用 `AiCandidateContext`（同一 conversation runtime、不同 epoch），携带已授权 Asset 事实 + 目标 Sequence 状态 + 闭合响应规则 | 不新增第二请求 runtime；普通 Send 仍只读，候选请求与只读上下文互不携带历史 |
| 候选预览的隔离表示 | 候选 = 由同一 operation 批产生的**隔离 Project 值**（不保存、不进入 Session）；Monitor 以 session-only 模式显示它 | 不产生第二 Project 真相；代价是预览期间必须冻结真实 Program 位置发布、封面捕获与 record range，并让定位/播放/记录动作只作用于候选或被拒绝 |

### 13.2 分层与接线

```text
Assistant 面板（movix.ui.qt，每标签）
  → 显式 “Rough cut” 意图（Send 仍是只读聊天）
  → AiCandidateContext（movix.app._ai_candidate_plan，冻结）
  → 同一 AiConversationOwner 请求（epoch 隔离、取消、迟到丢弃、Retry）
  → 严格提取 + 本地解析/校验（产出 AiCandidatePlan 与冻结 Clip/Element 身份）
  → AiCandidateOwner（每标签一个候选、可用性与一次性 Apply）
  → EDIT_APPLY_AI_CANDIDATE → ProjectSession.editing（一个事务、一次 Undo）
  → Program Monitor 候选预览（既有 admission/编译/解码，显式标记与恢复）
```

- 生成门：目标 Sequence 无任何内容；已有 main Media 轨则复用，无轨则同事务建一条并设为主轨；其余情况 typed 拒绝并指导用户选择空 Sequence。
- 模型文本永不成为命令：只接受一个 ```json 围栏块，严格闭合字段/类型/身份/时间/授权；不做正则猜修、不截断、不部分采用。
- 时间：edit rate 帧网格（`FrameRate.is_aligned`）+ Core `local_source_range` 边界；Asset presentation → Stream-local 只有 Core 一处实现。
- 请求只有两种恢复动作：`Retry generation`（冻结输入且绑定仍一致时重发同一请求）与 `Regenerate`（基于当前工程与当前授权的新请求）；stale 候选永不 rebase。

### 13.3 用户表面

- 面板新增独立的 “Rough cut” 操作行与候选审阅面：顺序、逐段 source/record 精确秒区间、总时长、音频处理方式、假设、不支持项、生成依据（工程/Sequence/修订/剪辑帧率/目标轨）与“仅元数据、未观看素材”的披露；按钮为 Preview / Apply to timeline / Reject / Regenerate，失败时出现 Retry generation。
- 生成前摘要（既有授权区）新增一行说明：Send 只是只读对话，Rough cut 请求可审阅候选且绝不自行修改工程。
- 小窗口：生成入口单独占一行且最小宽度很小，助手仍可在文档化的 240 逻辑像素内嵌入（原有 sidebar 尺寸验收全部保持通过）。
- 中文文案沿用唯一 Qt i18n 路径（新增 47 条 catalogue 条目并重建 `.qm`）。

### 13.4 交付证据与剩余边界

- `tests/app/test_ai_candidate_plan.py`（40 项）：上下文只含授权素材、scope 改变后拒发、空授权/非空 Sequence/非主轨拒绝、提取与控制字符矩阵、未授权/未知身份、非法/未对齐/越界/重复区间、段数上限、放置确定性与 frame-size 默认、预览与提交同源（语义快照相等）、失效矩阵（revision/内容/素材/edit rate）、owner 单次 Apply/拒绝/关闭、失败批次零副作用。
- `tests/app/test_ai_conversation_candidate_context.py`（3 项）：候选上下文是一个 system turn；与只读上下文互不携带历史；Retry 复用冻结候选上下文。
- `tests/ui/test_qt_workspace_assistant_candidate_semantic.py`（10 项，真实 Workspace + 生产网关 seam）：普通 Send 不产生候选且请求不含粗剪 schema；显式生成捕获授权上下文与结构化结果；审阅摘要逐项、隔离预览（Program 位置不发布、工程字节/history/dirty/revision/playhead 不变）与恢复；一次事务 + 一次 Undo/Redo + 重复 Apply 拒绝；非空 Sequence 拒绝且不清空内容；Project 变化后候选不可应用并可重新生成；标签隔离与迟到结果不复活；失败 → Retry（冻结输入）→ 有效候选；取消不产生候选；保存重开只保留已应用 Core 内容（无候选、无模型文本、无凭据）且重开后无候选。
- `tests/ui/test_qt_workspace_assistant_candidate_media_semantic.py`（2 项，真实媒体 + 真实 Workspace）：只注入 provider Fake，媒体经真实 probe/import、observation、Program admission、PyAV 解码与合成显示；按 160x96 `preview_25fps.mp4` 的逐帧颜色斜坡采样像素识别源帧，验证候选第一段首/末帧、第二段的源偏移（program 1s → source frame 25）与末帧；验证候选内播放推进；预览期间 Project 语义快照/history/dirty/revision/已发布 Program 位置不变；退出后正式空 Program 与其观察恢复。另一项验证 Record In/Out/清除在候选预览中按钮禁用、面板生产信号仍被执行边界拒绝、正式 record range 不变，退出后投影/可用性恢复且正常记录动作可用。
- 回归：`tests/app`（1997 项）、`tests/editing`、`tests/ui` 中 Assistant/Preview/Workspace/Translation/Theme/布局偏好批次均通过；未重跑未受影响的全量 UI 套件。
- 未覆盖（仍 `DEFERRED`）：真实 provider 账号与网络内容质量、正式物理 Windows 窗口/DPI/焦点/输入法；代表帧/contact sheet/内容理解/检索（RAG）未实现；候选预览的像素证据来自 offscreen 真实解码与合成，不构成物理窗口/DPI/RHI 证据；音频候选预览使用既有 Monitor 音频链，未做物理声音证据；Partial Accept、多候选、非空时间线的增量修改、转场/特效/变速/字幕/配乐、自动导出、候选持久化与重启恢复不在本轮。

## 14. P1 已实现：助手身份与当前能力说明（2026-11-19 交付）

普通 Send 在没有素材上下文时此前**没有任何 system turn**，模型只能按通用大模型自我介绍，于是“你能做什么”得到的是通用能力清单。本轮把已有的“三分法”口径做成一则固定说明，接在唯一请求组装点；不新增平台、runtime、授权面或公共 API。

### 14.1 owner 与组合方式

- owner：`movix.app._ai_assistant_identity`（私有模块，`__all__ = ()`），唯一持有 provider-facing 的 `ASSISTANT_IDENTITY` 常量与唯一组合函数 `compose_assistant_system_prompt`。它是一个文本常量，不是状态、不是能力注册中心，也不读取 Workspace/Project/授权/服务商配置。
- 唯一 consumer：`movix.app._ai_conversation._begin_request`。每个请求（普通 Send、素材聊天、Rough cut、Retry）的第一个 turn 都是同一个 `system` turn：身份说明在前，本次冻结上下文的 prompt 在后，两者之间一个空行。上下文自身的专用规则与收尾约束原样保留，因此：
  - 普通聊天（无上下文）= 仅身份说明，用户文本仍是 `user` turn；
  - 素材聊天 = 身份说明 + `AiAssetContextSnapshot.prompt`（含 `AUTHORIZED ASSET CONTEXT` JSON 数据块）；
  - Rough cut = 身份说明 + `AiCandidateContext.prompt`（闭合 schema、严格输出与拒绝规则保持在该 turn 内，JSON 数据块仍在末尾）。
- provider adapter、Qt 面板与 composition root 不拥有该文本，也不读 Workspace；没有第二套 request writer、第二 runtime、可变能力注册表或 Skill 加载框架。
- 身份说明不属于授权内容，不参与 epoch 计算：epoch 仍只由冻结上下文决定，撤销/改变范围的历史隔离、请求冻结、Retry、取消与迟到事件语义全部不变。

### 14.2 能力口径（说明中固定的三处区分）

1. **软件功能 ≠ 助手能力**：Movix 已有手动时间线编辑、Source 放置、预览、标题/字幕/图文、效果、音频与导出；这些是用户在应用内操作的功能，不是助手可调用的工具。
2. **普通聊天**：可解释、规划、审阅并建议剪辑；只能读本次请求显式授权的只读 Asset metadata。未附带上下文时不知道任何素材名/时长/分辨率/标签/备注，也不知道时间线内容。无工具、无工程修改、无导出/渲染/保存。
3. **粗剪候选**：只有显式 Rough cut 入口产出，且只针对空 Sequence；候选经本地校验、可审阅与隔离预览，仅在用户 Apply 时作为一次可 Undo 的编辑写入。普通消息永不执行编辑，也不得声称已生成/创建/应用候选或导出。
4. **尚未接入（不得当作可用能力介绍）**：视频/画面与声音内容理解、对已有内容的时间线做增量修改、Partial Accept、多候选并行、AI 自动导出。其余“未实现即不得声称”的诚实规则（未观看素材、未读取文件、未修改工程、未导出）与“被问能力时给 Movix 助手口径、不重复清单”同在这段文本内。

字段、范围限制、预算与操作规则继续由各自 owner（`_ai_asset_context`、`_ai_candidate_plan` 与其 Contract）拥有；说明不复制内部 API 文档、Python 名称或完整功能清单，也不是安全执行边界——本地解析/校验、冻结 binding 复核与显式 Apply 才是。

### 14.3 更新责任与验证

- 谁新增/移除/改变说明中提到的能力（聊天建议、授权只读素材元数据、顺序粗剪候选与 Apply、或某项“尚未接入”限制），谁在同一改动内更新 `ASSISTANT_IDENTITY` 与 `tests/app/test_ai_conversation_identity.py`；本文件 §14.2 只同步口径差异，不复制功能清单。
- `tests/app/test_ai_conversation_identity.py`（17 项，捕获真实 provider 请求）：普通聊天含身份/能力/限制且用户文本不变；多轮只保留一个身份 turn；素材聊天为“身份 + 冻结上下文”逐字组合且 JSON 原样到达；撤销范围后只剩身份、旧素材与旧回复不再随历史重发；普通与素材 Retry 都重发同一身份并复用冻结上下文；组合函数边界；身份不改变授权 epoch。
- 相邻回归就地更新并保持通过：`tests/app/test_ai_conversation.py`（重试/历史 turn 序列）、`tests/app/test_ai_conversation_asset_context.py`、`tests/app/test_ai_conversation_candidate_context.py`（身份在前、闭合粗剪格式仍原样在后）、`tests/ui/test_qt_workspace_assistant_asset_context_semantic.py`（真实 Workspace 普通 Send/撤销范围/超限收窄/消息型 Retry 的 system turn 均为身份说明）、`tests/ui/test_qt_workspace_assistant_candidate_semantic.py`、`tests/ui/test_qt_workspace_assistant_ai_semantic.py`。
- 未覆盖（仍 `DEFERRED`）：Fake Provider 只证明请求内容与接线，**不证明真实模型必然遵循说明**；真实 provider 的内容质量（“你能做什么”“你看过我的素材了吗”“直接帮我导出”“我该怎么生成并应用粗剪？”）仍需人工对话检查。真实账号/网络与正式物理窗口/DPI/焦点/输入法同样 `DEFERRED`。

## 15. P1 已实现：授权代表帧分析（2026-11-20 交付）

本节记录本轮把“代表帧辅助素材理解”接成真实用户闭环时锁定的边界、生产接线与证据。稳定格式、授权、预算、本地校验与失效语义由 [AI 授权代表帧分析契约](../ai/AI_VISUAL_ASSET_ANALYSIS_V0_1.md) 拥有；用户可观察行为由 [AI Editing Requirements](../product/AI_EDITING_REQUIREMENTS_V0_1.md) §12.8 拥有。本文只说明选择、代价与真实接线。

### 15.1 本轮解决的具体未决项

| 未决项 | 本轮选择 | 理由与代价 |
| --- | --- | --- |
| 图像发送的授权位置 | 新增独立“分析画面”入口 → 预发送审阅 → “确认并分析”；选择素材、选择范围、生成 Rough cut 都不构成图像授权 | `OPEN-002` 要求分类别、分范围显式授权；沿用“选择即授权”的元数据口径会把静帧上传伪装成聊天。代价是每次分析多一次确认动作 |
| 图像能力如何被声明 | 同一 `AiProviderConfig` 新增 `vision_model`（`provider.json` schema v2），留空即关闭；`AiProviderStatus.vision_ready` 是唯一可用信号 | 不按模型名猜能力、不新增平行凭据/配置 owner、不为图像请求偷偷换模型。代价是用户必须为视觉路径选择一个模型；旧开发期 `provider.json`（v1）按 ADR-0006 直接拒绝并要求重新保存 |
| 首个完整视觉服务路径 | DeepSeek `deepseek-flash`，OpenAI-compatible `image_url` + base64 `data:` URL + `detail=low`；官方 Vision 指南与 Chat Completions 文档 2026-11-16 核验 | 官方文档明确该模型接受图像、`deepseek-v4-pro` 不接受；协议形状可测（adapter 内联块数组），无需新增 SDK |
| 抽帧 owner 与代理 | 复用 `movix.media.RepresentativeThumbnailOwner` 与共享 `VideoSampleDecoder`；首版从原素材解码，不复用 runtime proxy | 不写第二解码器/转码管线，精确时间、显示变换、修订复核都由既有实现拥有。代价是缺少“代理帧号→原素材时间”的映射风险，因此首版不复用代理 |
| 分析结果 owner 与持久化 | 私有 `movix.app._ai_visual_analysis` + 每标签 `AiVisualAnalysisOwner`，session-only，不进入 Project/history/dirty/revision/Recovery/Export | 与候选同构；分析是派生可重建状态，只保留当前会话。代价是重开工程需要重新分析 |
| 证据身份 | 帧 id 与 `source_seconds` 全部由应用铸造；模型只按 id 引用帧，时间从实际解码结果取，模型无法新增或改写证据时间 | 模型自报时间/身份不可信，稀疏静帧也不能证明精确切点；本地表是唯一证据来源 |
| Rough cut 是否扩展候选格式 | **不扩展** `movix.ai.rough-cut.v1`；分析作为只读 JSON 段进入生成上下文，候选审阅的逐段依据由应用本地派生（`inside_range`） | 避免让模型声明“我用了哪张图”这种不可验证字段，也避免双格式；代价是审阅依据由本地交集规则决定，而不是模型自述 |
| 抽样与预算口径 | 素材 ≤4、每素材 1–4 帧（首/等距内部/尾）、448×448 框、PNG、单帧 ≤512 KiB、整请求 ≤4 MiB、清单 ≤32,000 字符，全部按实际发送载荷计量 | 超限在发送前拒绝并要求缩小范围，不静默截断；不承诺 token 节省比例 |

### 15.2 分层与接线

```text
Assistant 面板（movix.ui.qt）
  → “分析画面”：build_visual_sampling_plan（冻结授权/抽样/模型，零解码）
  → 预发送审阅（素材/帧数/抽样时间/尺寸/字段/服务商/模型/上传披露）
  → “确认并分析”
  → AiVisualFrameSampler → movix.media.RepresentativeThumbnailOwner（真实解码）
  → encode_rgb_png + base64（工作线程）→ 预算复核
  → build_visual_context（实际解码时间清单 + 图像 + epoch）
  → 同一 AiConversationOwner（同一取消/迟到/Retry 语义，图像只挂本次 user turn）
  → ApiKeyChatProvider._wire_message（image_url 内容块，模型 = vision_model）
  → parse_visual_analysis（严格闭合 + 本地证据/区间校验）
  → AiVisualAnalysisOwner（每标签一份，媒体失效即 stale）
  → 显式 Rough cut：build_candidate_request_context(analysis=…)
  → 既有候选解析/校验/隔离预览/单事务 Apply/Undo/Redo（未改动）
```

- 视觉分析模块不 import Qt、不读 Workspace；面板不 mint 任何身份。
- 面板的两项 composition 绑定由 composition root 提供：`bind_assistant_frame_observer(self._workspace.media_thumbnail_owner)` 与 `refresh_assistant_analysis(project)`（与候选 freshness 同一提交点）。
- `AiConversationOwner` 的请求上下文联合类型新增 `AiVisualContext`；运行时从该上下文取图像与模型，其余请求（普通聊天、元数据、Rough cut）保持字符串 turn 与配置默认模型。

### 15.3 用户表面

- 页脚新增独立一行“分析画面”（`movix-assistant-analyze-frames`），不参与助理最小宽度；body 新增审阅/结果面（`movix-assistant-analysis*`）：标题、预发送清单、结果/失败文本，按钮为“确认并分析 / 取消 / 重新分析 / 重试分析”。
- 预发送清单逐项给出素材数、帧数、每素材帧数与抽样时间、448 像素图像框、发送的文本字段、服务商与图像模型、“本请求会上传低分辨率画面”以及“删除本地副本无法撤回已发送内容”。
- 结果面按素材给出描述、标签、逐帧 `frame_id` + 精确源秒 + 角色 + 可见内容、建议区间与理由、覆盖限制/不确定项/不支持项，并提示“仅有稀疏静帧”。
- 元数据摘要保留原有“不上传媒体”句，并新增一句说明该说明仅适用于 Send、分析画面是另行确认的上传低分辨率静帧的请求。
- 候选审阅在用分析生成时新增“依据：N 张已授权代表帧”“逐段区间内依据 / 该区间无采样帧”，并替换“仅依据元数据生成”的措辞。
- 设置页新增“图像模型”选择与其说明；`ai_vision_model_invalid` 有独立文案。新增文案全部经唯一 Qt i18n 路径（新增 70 条 catalogue 条目并 `lrelease` 重建 `.qm`，2626 条 0 unfinished）。

### 15.4 交付证据与剩余边界

- `tests/app/test_ai_visual_analysis.py`（32 项）：抽样网格与精确时间/尾帧余量/帧 id、视觉模型必填、空范围、不可分析素材进入 `excluded`、素材数上限、选择范围、PNG 编码往返与尺寸拒绝、sampler 全帧/部分失败/超预算/取消（取消不产生结果）、清单与图像一致且 base64 不入文本、epoch 与清单一致、响应解析矩阵（未知字段、块数量、未授权/缺失/未知素材、未知/缺失/重复帧、未对齐/越界/空区间、合法区间保留精确时间）、证据时间来自应用帧表、owner 失效/关闭、Stream 变化 stale、候选上下文携带分析（epoch 与措辞变化、跨素材授权拒绝）、审阅逐段依据与无依据切点。
- `tests/app/test_ai_vision_requests.py`（9 项）：`vision_model` 校验与设置文档 v2 往返、`vision_ready` 矩阵、adapter 真实内容块（data URL/detail/标签顺序）与文本 turn 仍是字符串、带图请求必须命名模型、视觉请求 turn 结构（system 身份+清单、user 图像）、普通聊天不继承像素、视觉 Retry 重发同一批图像。
- `tests/ui/test_qt_workspace_assistant_analysis_semantic.py`（8 项，真实媒体 + 真实 Workspace，只 Fake provider）：未确认不发送且媒体 owner 零工作、审阅清单逐项、确认后真实解码 4 张代表帧并发送 `image/png` 图像、结果面逐帧证据与覆盖限制、分析与生成阶段 Project 语义快照/history/revision/dirty/工程字节/selection/playhead 不变、Rough cut 使用冻结分析且不重发像素、候选真实像素预览 + 一次事务 Apply + 一次 Undo/Redo、缺少图像模型提示且零发送、取消零发送、失败后 Retry 重发同一批冻结图像、标签隔离与迟到结果不复活、zh_CN/英文文案。
- 回归：`tests/app` 全量 2060 passed；`tests/ui` 中 Assistant（含候选、素材上下文、身份）、UI 文案一致性与翻译批次 138 passed；新增文案 catalogue 可达性与 `.qm` 一致性通过。
- 未覆盖（仍 `DEFERRED`）：真实 provider 账号与网络（不进行真实付费请求）、真实模型对稀疏帧的内容质量、正式物理 Windows 窗口/DPI/焦点/输入法；代表帧的像素证据来自真实解码与真实 Workspace 控件，但仍是 offscreen 回归证据。音频转写、整段视频上传、contact sheet 以外的检索/RAG、多候选、Partial Accept、非空时间线增量修改、分析结果持久化与跨重启恢复不在本轮。

### 15.5 真实模型验收与质量闭环（2026-11-20 后续）

真实 DeepSeek 视觉模型已通过正式链路（媒体 owner 真实解码 → 冻结上下文 → API-key adapter → 本地解析）实测：11 次请求，模型为用户显式配置的 `deepseek-v4.1-flash`（OpenAI-compatible 网关），素材为仓库合成技术 fixture 与本任务临时生成的人物/物体/室内外/暗光/空白短片。

- **模型能力本身不是瓶颈**：帧身份与源时间引用全部正确（含 `25/1` 与 `30000/1001` 网格下的分数秒），三场景硬切片被如实描述为三个场景，纯灰空白片明确列为不可识别且不编造内容，Rough cut 选段与描述一致并主动声明“约 15 秒无法达成”。
- **真正阻碍用户结果的只有 prompt/上下文不足**（四类，全部在首次实测中被观测到并已修复）：`description` 699 字符超出 600 上限、`start_seconds` 输出 JSON 数字、区间 `end` 超出可用末端、多场景素材用“按场景分组”替代 `frames`。四者都导致整份分析被拒，而模型当时无法知道这些约束。修复方式是唯一一条：在固定指令中写明上限、JSON 字符串时间、可用区间/网格与“`frames` 不得省略”的回复骨架；本地校验、拒绝词表与结果 schema 均未放宽，也没有增加第二解析路线或 fallback。
- **一条 UI 诚实性缺陷已修复**：provider/网络失败的请求此前被投影为“代表帧无法解码、未发送任何内容”，把服务商失败伪装成本地解码失败。现在为独立 `ai_visual_provider_failed`，附带服务商 typed 失败说明、明确“授权帧已发送”，并保留冻结上下文的 Retry。
- **下一步**：抽样策略（4 张稀疏静帧）仍是内容覆盖的唯一天花板，本轮不用虚假规则掩盖；提高帧密度/局部重采样、音频理解、contact sheet 与完整视频上传仍属未实现且需要新的产品决定。正式 `movix` 物理窗口人工验收在 SSH 环境仍 `DEFERRED`（验收记录与剩余交互清单见契约 §11）。

## 16. P1 已实现：场景感知抽样与局部二次分析（2026-11-21 交付）

本节记录“授权代表帧分析”之后的第二个用户结果：用户可以在本机先做一次低成本变化预分析，再对某个候选区间发起有限的局部二次分析。稳定格式、授权、预算、缓存、失效与合并语义由 [AI 授权代表帧分析契约](../ai/AI_VISUAL_ASSET_ANALYSIS_V0_1.md) §3–§8 拥有；本文只说明本轮的选择、代价与真实接线。

### 16.1 本轮解决的具体未决项

| 未决项 | 本轮选择 | 理由与代价 |
| --- | --- | --- |
| 场景检测放在哪里、算什么 | 私有纯算法子 owner `movix.app._ai_scene_probe`：6 点精确探测网格 + 4×4 平均 RGB 整数摘要 + 阈值三态（`possible_scene_change` / `stable_interval` / `needs_more_samples`） | 复用既有媒体 owner 的极小静帧（32×32），不新增解码器、不调用模型、不猜内容；代价是它只能提示“值得多看两帧”，不能识别镜头、人物或动作 |
| 提示是否进入 provider 载荷 | **不进入**：模型只收到帧与角色（`change_before`/`change_after`），提示只在本地审阅面呈现 | 避免把本地像素差异包装成已确认事实，避免 prompt 里的“场景变化”污染模型描述；代价是模型不知道这些帧为何被补上 |
| 自适应抽样的预算 | 基础 ≤4/素材，变化补充 ≤2/素材（去重后），每素材 ≤6，每请求 ≤20 帧；超限整批拒绝并提示缩小范围 | 有界、可解释、不会因为检测结果无限增长；代价是“全工程 4 个素材都需要补帧”时用户必须缩小范围 |
| 局部二次分析是否复用旧授权 | 不复用：每次都是新的 `LOCAL_RANGE` 请求（新 request id、新 epoch、新审阅确认），但**只能**读父请求已授权的一个 Stream、并沿用父请求冻结的模型/endpoint | 满足“不得复用旧图像授权静默发送”，同时不允许扩大素材范围或偷换模型；代价是用户每段要多确认一次 |
| 局部请求发送哪些帧 | 只发送该区间内**尚未发送过**的精确时刻，1..4 张；没有新时刻即 `ai_visual_no_new_frames` 拒绝 | 避免重复计费与重复像素，也避免空请求；代价是极短区间可能“无新增帧”，此时界面明确说明原因 |
| 新结果如何与旧分析共存 | 同一 `AiVisualAnalysis` 上追加 `AiVisualSupplement`：素材级描述仍是基础分析的，证据按源时间合并并带 `part`，局部区间进入 `local_ranges` | Rough cut 继续消费一个值、一种格式；代价是局部结果不会重写整体描述，面板必须分别展示两段 |
| 旧结果保留 | 失败/取消/超时/关标签都保留原分析；只有完整校验通过的补充才替换有效分析 | 用户不会因为一次失败的局部请求丢失已审阅结果；代价是界面需要同时表达“当前结果仍可用”和“本次请求失败” |

### 16.2 分层与接线

```text
Assistant 面板（movix.ui.qt）
  → “分析画面”：build_visual_sampling_plan（冻结授权/基础抽样/模型，零解码）
  → 预发送审阅（基础帧数/抽样时间/尺寸/字段/服务商/模型/上传披露）
  → “Check scene changes (local)”：scene_probe_plan_for_analysis
       → AiSceneProbeSampler → 既有 RepresentativeThumbnailOwner（32×32 探测静帧）
       → analyze_scene_probes（本地整数摘要 + 三态提示，零上传）
       → refine_sampling_plan_with_scene_hints（≤2 帧/素材，超预算整批拒绝）
  → 审阅刷新（基础 + 新增变化帧、本地提示措辞、新增帧数）
  → “确认并分析” → AiVisualFrameSampler（真实解码）→ build_visual_context
  → 同一 AiConversationOwner（image_url 内容块）→ parse_visual_analysis
  → AiVisualAnalysisOwner.present（每标签一份有效分析）
  → 结果面：基础分析 + 每条局部补充 + 逐区间“重新分析此段”
  → 选区间：build_local_visual_sampling_plan（父授权内、跳过已发送时刻、1..4 新帧）
  → 独立审阅（局部区间/新增帧/精确时间/模型/上传说明）→ 确认
  → 同一 sampler/conversation（新 request id 与 epoch）→ parse_visual_analysis（区间内校验）
  → AiVisualAnalysisOwner.add_supplement（校验通过才合并；失败保留旧结果）
  → 显式 Rough cut：build_candidate_request_context(analysis=…)
  → 既有候选解析/校验/隔离预览/单事务 Apply/Undo/Redo（未改动）
```

- 场景探测与帧抽取共用 `bind_assistant_frame_observer(self._workspace.media_thumbnail_owner)` 的同一端口；面板只持有冻结值，不 mint 身份、不读 Project。
- 两个 sampler 各自只允许一个在飞批次，取消即撤销订阅并丢弃迟到投递；探测批次部分失败整批拒绝（`ai_visual_scene_probe_failed`）。
- 局部请求的 Retry 复用该请求自己的冻结上下文（含已编码图像、模型、区间），并保留 `is_local` 身份，因此迟到回答只会作为补充，不会被误当成新的基础分析。

### 16.3 用户表面

- 预发送审阅新增一行“Frames added after the local scene check: N.”与本地提示摘要（可能变化/稳定区间/需要更多样本），并明确“像素差异是本地提示，不是已确认的场景变化”“Movix 未识别变化内容”。
- 新增按钮“Check scene changes (local)”（`movix-assistant-analysis-scene-check`），探测期间状态行显示“正在本地比较画面差异……此步骤不上传任何内容”。
- 结果面新增基础分析/局部补充的分段标题（含各自请求 id 与生成时间）、“重新分析此段”按钮（`movix-assistant-analysis-local`，按候选区间生成，最多 6 个）与一句“重新分析是独立请求，不会修改时间线，也不会扩大已分析素材”。
- 局部审阅标题为“Local re-analysis (not sent yet)”，列出区间、只发送新增帧、模型与服务商；失败面保留“上一次分析仍然可用”。

### 16.4 交付证据与剩余边界

- `tests/app/test_ai_scene_probe.py`（25 项）：探测网格/身份/摘要/三态规则/版本失效/变化窗口/补充帧去重/两级帧预算/局部区间映射/父授权边界/非法范围/区间选择。
- `tests/app/test_ai_visual_local_analysis.py`（11 项）：局部上下文声明与新增帧、局部 epoch、越界区间与未发送帧拒绝、覆盖完整性、补充合并规则、有效期与关闭、新基础分析清除旧补充、`refresh` 复核局部计划。
- `tests/app/test_ai_vision_requests.py`（11 项，新增 2 项）：局部请求只发送自身冻结帧、局部 Retry 逐字重发同一批图像。
- `tests/ui/test_qt_workspace_assistant_analysis_semantic.py`（10 项，新增 2 项，真实媒体 + 真实 Workspace + Fake provider）：场景预分析零上传且补充帧为真实解码静帧、审阅新增帧数与提示措辞、局部独立审阅、取消保留旧结果、provider 失败归因与保留说明、Retry 复用同一批局部冻结帧、补充合并后的结果面、依据进入 Rough cut，全程 Project/history/revision/dirty/工程字节/selection/playhead 不变。
- 回归：`tests/app` 全量 2100 passed；`tests/ui -k assistant` 100 passed；UI 文案一致性与 zh_CN catalogue/`.qm` 通过（新增文案经唯一 i18n 路径）。
- 未覆盖（仍 `DEFERRED`）：真实服务商对“局部区间请求”的内容质量与计费、正式物理 Windows 窗口/DPI/焦点/输入法；像素证据来自真实解码与真实 Workspace 控件，仍是 offscreen 回归证据。语义场景理解、音频、contact sheet 以外的检索、多候选与 Partial Accept 不在本轮。

## 17. P1 已实现：非空时间线增量剪辑候选最小闭环（2026-11-22 交付）

本节记录第二种候选请求类型的交付顺序、owner 与证据。用户结果见 [AI Editing Requirements §12.9](../product/AI_EDITING_REQUIREMENTS_V0_1.md#129-p1-已实现非空时间线增量剪辑候选)，格式/授权/拒绝矩阵见 [AI Candidate Edit Plan §9](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#9-非空时间线增量编辑候选2026-11-22-交付)。

### 17.1 决策要点

- **唯一 owner**：候选身份、拒绝词汇、每标签候选运行时、预览/Apply/失效仍由 `movix.app._ai_candidate_plan` 拥有；增量格式的上下文、闭合解析、确定性展开与审阅投影写入其私有同级模块 `movix.app._ai_incremental_candidate`。`AiCandidateOwner.plan` 是两种格式的联合，因此一个标签任何时刻只有一个候选，不新增第二 owner、第二 Project writer、第二 Preview 引擎或第二 history。
- **请求类型显式**：粗剪与非空增量是两种请求类型（不同 schema、不同冻结上下文、不同 epoch），没有模糊兼容路线，也不靠"目标 Sequence 是否为空"来猜用户意图。
- **同一批操作**：模型只声明意图，Movix 在解析时把它展开为具体 `movix.editing` 操作并对冻结工程调用 `build_edit_candidate` 验证；预览与 Apply 复用同一操作批，Apply 前在 Router 内对当前工程重新展开复核。
- **不做隐式改变**：没有 ripple、没有磁性、没有自动 rebase；`close_gap` 只移动显式命名轨道并在审阅中列出未移动的内容轨；锁轨与跨轨移动在候选就绪前即被拒绝。
- **提交一致性**：`ApplyAiIncrementalCandidatePayload` 的 plan 类型、`candidate_id`、`request.expected` 与 `request.operations` 由唯一 Router 在执行前逐项证明属于同一候选，并对当前 Project 重新展开核对；验证与执行的永远是同一批操作，任何不一致零事务拒绝。
- **发送前可见说明**：既有授权说明区同时解释普通 Send、素材元数据与 `Suggest edits` 各自发送什么（时间线轨数/Clip 数、字段、服务商、不上传媒体），因此"不附带素材"不会被读成"`Suggest edits` 只发消息"；仍是同一块 UI，没有逐次弹窗。
- **固定身份说明**：`_ai_assistant_identity` 的同一段说明覆盖两个显式入口（粗剪与增量）、审阅/隔离预览/单次可撤销 Apply 以及未支持操作，并通过捕获真实 provider 请求验证。

### 17.2 实现范围

- 领域与请求：`movix.app._ai_incremental_candidate`（`INCREMENTAL_SCHEMA = movix.ai.timeline-edit.v1`、`resolve_incremental_target`、`build_incremental_request_context`、`parse_incremental_response`、`_expand_operations`、`validate_incremental_candidate_against`、`review_incremental_candidate`）。源码与剪贴板式复制未引入新模型：只复用 Core `Time`/`TimeRange`/`FrameRate` 与既有 editing 操作。
- 对话运行时：`AiConversationOwner` 接受第四种冻结请求上下文（`AiIncrementalContext`），复用同一请求生命周期、取消、迟到丢弃与 Retry。
- Qt：Assistant 面板新增独立 `movix-assistant-incremental` 入口、增量审阅文本与既有的 Preview/Apply/Reject/Regenerate/Retry 按钮；`product_shell` 的组合根按候选类型选择 `ApplyAiIncrementalCandidatePayload`，预览与提交函数不变。
- Router：`EDIT_APPLY_AI_CANDIDATE` 增加第二种 closed payload（`ApplyAiIncrementalCandidatePayload`），提交前重新展开复核身份/版本/锁轨/目标 Clip/依赖；拒绝映射为既有的 `COMMAND_STATE_STALE`，零事务。
- i18n：新增文案全部经唯一 Qt i18n 路径加入 `i18n/movix_zh_CN.ts` 并由 `pyside6-lrelease` 重建 `.qm`。

### 17.3 交付证据

- `tests/app/test_ai_incremental_candidate.py`（31 项）：授权上下文与预算、锁轨授权边界、合法展开（trim / 内部 `delete_range` 两次 split / `keep_clips` / 同轨 move / `close_gap`）、拒绝矩阵、审阅投影（含代表帧依据）、`ProjectSession` 单事务 + 一次 Undo/Redo、stale 请求零副作用；真实 `Workspace`/`WorkspaceCommandRouter` 的提交一致性（错误操作批、错误 `candidate_id` 拒绝且零副作用，合法请求一次事务 + 一次 Undo/Redo，被拒请求不消耗 redo 分支）。
- `tests/app/test_ai_conversation_candidate_context.py`（新增 2 项）：增量上下文是一个 system turn、与粗剪/只读上下文互不携带历史、Retry 复用冻结上下文。
- `tests/app/test_ai_conversation_identity.py`（新增 1 项）：捕获真实 provider 请求，普通聊天与增量请求携带同一身份说明，且该说明描述 `Suggest edits` 闭环与未支持操作。
- `tests/ui/test_qt_workspace_assistant_incremental_semantic.py`（9 项）：真实 Workspace + 真实 Timeline + 语义 Driver，只在 provider 端口注入按冻结上下文作答的 fake；覆盖入口/审阅文本/隔离预览零变化/一次事务 Apply/一次 Undo+Redo/迟到答案 stale 且不可 Retry/锁轨前置拒绝；发送前授权说明（不附带素材与所选素材两种范围、时间线轨数/Clip 数、字段、服务商、不上传媒体）、普通 Send 仍只读、360×420 与 420×620 及中英文滚动可达。
- 回归：既有粗剪候选、代表帧分析、局部二次分析、Assistant 对话与 i18n 一致性测试全部通过（见交付报告的聚焦测试清单）。

### 17.4 剩余边界

- `DEFERRED`：正式 Windows 物理窗口/DPI/焦点/输入法、真实服务商内容质量与计费、部分 Multitrack 场景下的 `close_gap` 直觉性（当前只移动显式轨道并诚实列出未移动轨）。
- 未实现（明确非目标）：Partial Accept、多候选并行、跨轨/跨 Sequence 操作、转场/特效/字幕/配乐/变速/画布修改、整条时间线重排、时间线选择作为隐式授权、候选持久化。

## 18. P1 已实现：助手剪辑模式与受控任务编排（2026-11-23 交付）

本节记录“一句话启动现有闭环”的交付顺序、owner 与证据。用户结果见 [AI Editing Requirements §12.10](../product/AI_EDITING_REQUIREMENTS_V0_1.md#1210-p1-已实现助手剪辑模式与受控任务编排)，步骤/冻结/阶段语义见 [AI Candidate Edit Plan §10](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#10-助手剪辑模式与受控任务编排2026-11-23-交付)，图像授权见 [AI 授权代表帧分析契约](../ai/AI_VISUAL_ASSET_ANALYSIS_V0_1.md)。

### 18.1 本轮解决的具体未决项

- **模式由谁拥有**：模式是用户可见的路由，不是提示词技巧。它随每标签 `AiEditTaskOwner` 的 session 状态存在（`Chat`/`Edit`），由 header 的组合框通过真实控件选择。普通聊天与剪辑任务因此是两条显式路径，文本内容不影响路由。
- **一句话任务如何编排**：新增私有编排模块 `movix.app._ai_edit_task`，只拥有模式、任务身份、步骤顺序（`ANALYZE` → `GENERATE`）、冻结输入与阶段投影。它不发送请求、不抽帧、不铸造候选、不写工程、不持线程或计时器；请求、分析、候选、预览与提交仍由既有 owner 负责，所以没有第二请求执行器/候选 owner/Project writer/Preview。
- **一次授权覆盖既定步骤**：剪辑模式的 Send 只打开审阅；审阅确认同时授权“该任务冻结的抽帧计划”和“随后基于该分析的候选生成请求”，不新增第三种图像授权、不为同一批帧重复弹窗。审阅内联分析契约要求的完整图像披露，或明确写出“仅按元数据、没有内容依据”。
- **非空时间线不静默改道**：发送前经同一 `resolve_candidate_target` 拒绝并说明原因，同时提供显式的 `Suggest edits` 动作（复用 §17 的增量入口与请求格式），不自动清空、不自动改写、不偷偷换成另一种候选。
- **Retry 与 Regenerate 保持不同**：`Retry` 只重发失败阶段的冻结输入（生成阶段还要求当前绑定仍等于冻结绑定），`Regenerate` 从当前工程与当前授权重新冻结；`FLOW: Stop` 撤销继续推进与接受迟到结果的资格。
- **有效分析复用有确定条件**：内存中的分析只在计划身份逐值相同且授权素材集合正好相等时才复用，并在审阅里标注“复用已分析结果，不重新发送”；否则重新抽帧。

### 18.2 实现范围

- 领域：`movix.app._ai_edit_task`（`AiAssistantMode`、`AiEditTaskPhase`、`AiEditTaskStep`、`AiEditTaskRequirements`、`AiEditFailure`、`AiEditTask`、`compose_edit_request_text`、`plan_matches_authorization`、`AiEditTaskOwner`）。要求行文本只由 `compose_edit_request_text` 一处生成，审阅显示与请求载荷同源。
- 请求：`AiConversationOwner` 不变，剪辑任务复用同一 `send`/取消/迟到丢弃/Retry；分析请求仍是 `AiVisualContext`，生成请求仍是 `AiCandidateContext`，两者 epoch 不同，互不携带彼此历史。
- Qt：`_AssistantAiSession` 增加每标签 `AiEditTaskOwner`；面板 header 新增 `movix-assistant-mode`，footer 的 Send 在 Edit 模式下变为“发起剪辑”；新增 `_workspace_assistant_edit` 渲染审阅/阶段/失败/恢复（`movix-assistant-task*`），并复用 `_plan_text` 的既有图像披露。旧的分析画面/粗剪/建议剪辑入口保留，且在剪辑任务拥有本标签候选期间禁用，避免与任务竞争同一候选。
- Apply：仍经 `EDIT_APPLY_AI_CANDIDATE` 的唯一事务；面板在 `begin_apply` 成功到 `mark_applied` 之间不把同一候选标为 stale（提交自身会移动 revision），成功后任务投影 `APPLIED`，失败走既有 `mark_apply_failed`。
- 身份说明：`_ai_assistant_identity` 增补 Chat/Edit 两种模式与“可以说正在生成可预览候选、不得在 Apply 前说已经剪好或写入工程”的口径。
- i18n：新增文案（面板 32 条、任务面 40 条）全部经唯一 Qt i18n 路径加入 `i18n/movix_zh_CN.ts` 并由 `pyside6-lrelease` 重建 `.qm`（2772 条 0 unfinished）。

### 18.3 交付证据

- `tests/app/test_ai_edit_task.py`（20 项）：模式默认与切换、飞行中拒绝改模式、一次审阅冻结文本/要求/授权、要求文本双向（时长/音频）、审阅可改写而确认后不可改写、已用 Sequence 拒绝、分析必须正好覆盖授权素材、局部区间计划不是任务授权、阶段衔接（抽帧→生成→候选→已应用）、元数据直通生成、抽帧失败不生成、生成失败保留分析计划、不可 retry 的 stale、迟到结果、取消、关闭、跨标签绑定、选择冻结、Apply 失败不可 retry。
- `tests/ui/test_qt_workspace_assistant_edit_task_semantic.py`（10 项）：真实 Workspace/语义 Driver 的聊天只读与模式审阅、一次任务生成并应用（要求行随请求发送、预览零变化、一次事务 + 一次 Undo/Redo）、取消抽帧后零图像/零解码、非空 Sequence 拒绝 + 显式增量入口发出 `movix.ai.timeline-edit.v1`、请求期间改选择不改冻结授权、Stop 无迟到候选、工程变化 stale 且不可 retry + `Regenerate` 保留原文本、标签隔离、360×420 浮窗与窄侧边栏中英文可达。
- `tests/ui/test_qt_workspace_assistant_edit_task_media_semantic.py`（2 项）：真实 25 fps 素材经生产 probe/import 与媒体 owner 解码 → Fake provider → 生产候选校验/Program/Monitor/editing 的自动闭环（第一个请求带 4 张真实静帧、第二个请求带冻结分析且无图像、候选像素来自候选自己的源帧、Apply 一次事务 + Undo/Redo），以及分析成功后生成失败只重试生成。
- 回归：既有 Assistant 对话/素材上下文/代表帧分析/局部二次分析/粗剪/增量候选/组合面/i18n 一致性测试全部通过（见交付报告的聚焦清单）。

### 18.4 剩余边界

- `DEFERRED`：正式 Windows 物理窗口/DPI/焦点/输入法、真实服务商的剪辑内容质量与计费、物理声音。
- 未实现（明确非目标）：AI 自动 Apply 或自动导出、通用 Agent 循环与工具注册表、自动重试循环、MCP/RAG/多 Agent、游戏击杀/团战检测、音频理解与转写、长视频密集检索与高光质量、多候选、Partial Accept、候选持久化、非空时间线整条重建、多 Sequence。

### 18.5 复审返修：冻结发送目标、启动失败与关闭撤销（2026-11-23）

三项复审阻塞的根因、修复位置与证据。用户结果与不变量见 [契约 §10.2/§10.4](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#10-助手剪辑模式与受控任务编排2026-11-23-交付)。

- **根因一：审阅只冻结了工程与素材，没有冻结发送目的地。** 面板在发送时重新读取当前 provider 配置来构建请求，所以“打开审阅 → 在 AI 设置里换 endpoint/模型 → 返回 → Start”会把已确认的素材与文本发到新目标。
  - 修复：`AiEditTask` 新增必填 `service`（`AiEditServiceTarget`：provider kind、已验证 endpoint、文本模型、图像模型，由 `service_target_from_config` 以与保存相同的规范化产生，不含任何密钥）；`AiEditTaskOwner.require_service`/`abandon_target_changed` 在确认、阶段推进（抽帧完成后的分析发送、生成发送）与 Retry 边界复核，不符即 `TARGET_CHANGED` 并拒绝继续；`update_review` 也只接受与冻结目标一致的抽帧计划。
  - 面板：`_ensure_task_service` 在 `_confirm_edit_task`、`_begin_task_frames`、`_on_samples_posted`（分析发送前）、`_send_task_generation`、`_retry_edit_task` 调用；抽帧计划改为用冻结目标的 endpoint/图像模型构建，因此披露与发送必然一致。
  - 披露：审阅新增“文本请求发往 … model …”，启用抽帧时另加“图像请求发往 … image model …”，因此仅按元数据的任务也写明实际文本接收服务商；图像路径仍复用既有 `_plan_text` 完整披露。
- **根因二：`_send_task_generation` 的启动失败分支引用了已删除的局部 `owner`。** provider 创建失败时 `AiConversationOwner.send` 抛出 `AiConversationError`，异常处理分支抛 `NameError`，任务停在 `GENERATING`。
  - 修复：分支改为 typed `generation_failed(..., retryable=True)` + 本地化文案进入任务失败面，Project 零副作用；同一类问题（抽帧完成后的分析请求无法启动）也改为 `FAILED(FRAMES)`，不再让任务停在 `ANALYZING`。
- **根因三：`hide_assistant` 只隐藏窗口。** 用户点 header ✕ 或关闭浮窗后，任务继续推进并在隐藏状态下生成候选。
  - 修复：`hide_assistant`（唯一用户关闭边界）先调用面板 `revoke_task_on_close()`：仅当阶段为 `REVIEW`/`ANALYZING`/`GENERATING` 时撤销（取消请求与抽帧、清空请求身份、转 `CANCELLED`）；`hide_for_page`（标签暂时隐藏）与 `_move_panel`（浮窗↔侧边栏）不触发，已完成的候选与失败面保持原状。

**聚焦验证**：`tests/app/test_ai_edit_task.py`（26 项，新增服务目标规范化、变更即停、model/图像模型/provider 变更、不可读目标、跨目标计划拒绝）；`tests/ui/test_qt_workspace_assistant_edit_task_semantic.py`（19 项，新增“审阅后改 endpoint 即停且零发送 + 新目标需重新审阅”“另一标签改共享配置即停”“Retry 前改配置即停”“provider 无法启动进入 typed 失败且 Retry 可恢复”“header ✕ 与浮窗关闭撤销运行中任务（生成中/抽帧中）”“浮窗↔侧边栏与隐藏标签不误取消”）。原始复现脚本在修复后三项全部失败于“候选不再出现 / 不再有 NameError”，即缺陷不再复现；正式回归为上述测试。

## 19. P1 已实现：确认后自动生成并应用到 Timeline（2026-11-24 交付）

用户结果与不变量由 [AI Candidate Edit Plan §11](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#11-确认后自动生成并应用到-timeline2026-11-24-交付) 与 [Product §12.11](../product/AI_EDITING_REQUIREMENTS_V0_1.md#1211-p1-已实现ai-生成并应用-timeline-clip2026-11-24) 拥有；本节只记录实现落点、owner 复用关系与证据。

### 19.1 UI 编排变化

- 任务面主操作改为“生成并应用”（`movix-assistant-task-start`），hint/文案说明一次确认同时授权生成与写入，并给出“失败不修改工程 / 一次 Undo 撤销整批”。阶段文案改为真实阶段：生成剪辑计划、写入 Timeline（`APPLYING`），成功后显示生成的 Clip 数、目标轨、总时长、音频策略与 Undo 提示。
- 运行期间取消入口变为“停止”（`movix-assistant-task-cancel`），在 360×420 浮窗与 240px 侧边栏都可滚动到达；成功状态与“重新开始”同样可达。
- 面板在生成完成后的下一事件循环触发**一次**自动 Apply（`QTimer.singleShot(0, _apply_task_candidate)`），并复用既有 `candidate_apply_requested` 通道；发出提交意图前重新核对同一 task id、`APPLYING` 阶段与候选可应用性。任务拥有的候选面变为只读详情：隐藏 Preview/Apply/Reject，仅保留重新开始。
- 最终提交边界（2026-11-24 返修）：组合根在 `EDIT_APPLY_AI_CANDIDATE` 之前仍会提交输入法并执行一次 `QApplication.processEvents()`，因此发出意图前的检查不足以覆盖这一段。现在在**最后一次事件处理之后、唯一编辑事务之前**由面板 `authorize_task_apply` 再证明同一次授权（task id、`APPLYING`、`candidate_id`、`binding`、fresh 目标身份、冻结的服务目标），复核后到事务开始之间不再开放事件处理。拒绝时返回组合根内部的 withdrawn 结果：不写入、不把已撤回的任务报成失败，候选仍可由显式 Apply 使用。
- 助手身份说明与模式 tooltip 同步改为“生成剪辑并写入时间线”，不再描述为“需要用户单独点击 Apply 的预览候选”。
- Edit 模式发送前按目标 Sequence 内容路由：空 → 顺序粗剪，非空 → 既有增量剪辑；路由复用粗剪既有 typed 拒绝 `TARGET_SEQUENCE_NOT_EMPTY`，不新增第二套判定规则，也不在任务生命周期内切换格式。

### 19.2 既有 owner 复用关系

| 能力 | 复用的 owner | 本次变化 |
| --- | --- | --- |
| 任务阶段/冻结/取消/Retry/STALE | `movix.app._ai_edit_task`（`AiEditTaskOwner`） | 新增 `APPLYING` 阶段与 `APPLY` 步骤；`generation_succeeded` 返回 `APPLY`；`AiEditTask` 增加冻结的 `AiCandidateKind` 与两种 target（粗剪/增量）；`accepts_binding` → `accepts_target`。 |
| 请求生命周期 | `AiConversationOwner` | 不变（同一 send/取消/迟到丢弃/Retry）。 |
| 抽帧与分析 | `AiVisualAnalysisOwner` + 媒体抽帧 | 不变。 |
| 候选身份/审阅/Apply 资格 | `AiCandidateOwner` | 不变；任务拥有期间候选面只读。 |
| 提交事务 | `WorkspaceCommandRouter` + `ProjectSession` editing + `build_edit_candidate` | 不变；自动 Apply 仍走 `EDIT_APPLY_AI_CANDIDATE`。 |
| Preview 隔离 | 既有候选预览通道 | 不变；Edit 模式不再经过它，独立入口仍可使用。 |

### 19.3 同批修复

- `EDIT_APPLY_AI_CANDIDATE` 在 `request.expected` 与当前编辑版本不符时引用了不存在的拒绝码（`WorkspaceCommandRejectionCode.COMMAND_STATE_STALE`），会抛 `AttributeError` 而不是 typed 拒绝。自动 Apply 使这条路径成为常规路径，故改为既有 `TARGET_STALE` + `ai_candidate_stale` 明细，零事务且保留 redo 分支。
- 生成期间工程变化时，旧实现把迟到的答案拿去按新工程解析并报告为“可 Retry 的解析失败”。现在先复核冻结身份，变化即 `STALE`，答案不解析、不写入、不重试到新基线。

### 19.4 交付证据

- `tests/app/test_ai_edit_task.py`（30 项）：`ANALYZE → GENERATE → APPLY → APPLIED`、元数据直通、两种闭合格式与目标类型一致性、增量 target 的跨标签绑定、`APPLYING` 阶段的 typed apply 失败与不可 Retry。
- `tests/app/test_ai_edit_task_apply.py`（4 项）：真实 Workspace/Router 上一次事务、一个 history entry（`AI rough cut` / `AI timeline edit`）、一次 Undo/Redo；被拒绝的 Apply 对 Project/history/dirty/revision/redo 分支零变化；两种格式各自闭合 payload。
- `tests/ui/test_qt_workspace_assistant_edit_task_semantic.py`（26 项）：一次点击后 Timeline 直接出现 Clip、确认前工程零变化、成功状态四项事实、非空 Sequence 自动走增量并保留既有内容、生成期间工程变化投影 stale 且零写入、Stop/关闭/切标签不写入、360×420 与窄侧边栏的确认/停止/成功状态可达、中英文。
- 同文件的提交边界回归（5 项，均在该 Apply 自己的事件泵内用真实控件产生 intent）：关闭助手、Stop、切换发送目标、`重新开始` 任务替换、切换到其他标签全部零写入，被撤回路径的 Project 快照/history（含 redo 分支）/dirty/revision/edit version 逐值不变；把提交边界复核临时关闭后其中 4 项即重新出现写入，证明它们是该缺陷的正式回归。
- `tests/ui/test_qt_workspace_assistant_edit_task_media_semantic.py`（2 项）：真实 `preview_25fps.mp4` 解码 → Fake provider → 真实校验 → 自动写入；提交后的工程逐值等于候选自身操作批产生的值，只有一个 history entry，一次的 Undo/Redo 正确。
- 回归：`tests/app` 全量 2172 项、AI/助手 UI 135 项、i18n 一致性 44 项全部通过。

### 19.5 剩余边界

- `DEFERRED`：正式 Windows 物理 GUI/DPI/焦点/输入法、物理声音、真实服务商剪辑内容质量与计费。
- 未实现（非目标）：自动导出/发布、自动重试循环、通用 Agent 循环与工具注册表、MCP/RAG/多 Agent、多候选、Partial Accept、候选持久化、非空时间线整条重建、多 Sequence。

### 19.6 返修：后台媒体完整校验提交不再使已确认任务失效（2026-11-26）

**用户可见根因**（本轮复核确认，不是猜测）：导入后的媒体在后台完成 `FULL_SCAN` 时，经唯一编辑事务提交 `SetAssetMediaValidationEdit`（`movix.app.media_validation`），`project_revision` +1；Edit 任务的失效判据当时比较 `AiCandidateIdentity`（含 revision），于是：

1. `_task_baseline_moved()` 在解析答案前就把正在运行的确认任务判成 `STALE`；
2. 面板 `refresh_candidate` / `_refresh_task_review` 用同一比较把候选一并失效；
3. 自动 Apply 在 `STALE` 下不执行，Project/history/dirty/revision 全不变，用户看到“什么都没生成”。

该事务只提升证据等级（`FULL_SCAN_PENDING` → `FULL_SCAN_READY`、未观测 cadence 变为观测值），不改 Sequence/Timeline/Clip 结构，但旧判据把“后台证据等级提交”等同于“用户改了工程”。

**判定改为依赖事实**：`AiCandidateBinding`/`AiIncrementalBinding` 冻结 `AiCandidateDependencyFacts`（Project/Sequence/Timeline 身份、`edit_rate`/`canvas`、粗剪目标轨决定或增量 Track/Clip 结构与锁、授权 Asset 的展示名/位置身份/已确认 Stream 事实/baseline；未确认 Stream 不进依赖事实，它们的异步出现或观测变化不失效），`validate_candidate_binding_against` 是唯一判据，`validate_candidate_against` 在其上再逐值比较候选自己的操作值；两者的结果用于任务冻结复核、候选 `refresh`、Apply 前复核与组合根提交边界，不再读 `project_revision`。未观测 cadence 与任何观测值相容（与媒体 owner “完整校验只允许证明 cadence”的规则一致），已观测 cadence 之间的改变仍失效。`refresh_candidate_plan` 只在事实相等时推进 `edit_version` 并重新派生 `warnings`，段/Clip/区间/时间值逐值不变。增量格式的 `authorization_id` 摘要同步排除 Clip 证据等级，使迟到答案不会仅因证据提交被判 `STALE`。

**证据**：`tests/app/test_ai_candidate_plan.py`（revision-only 提交不失效、`refresh_candidate_plan` 只做簿记、`warnings` 重新派生、Stream 时长/帧率/偏移/display transform/baseline/Relink/改名逐项仍 `STALE`、未确认 Stream 的再观测与新增不失效、owner 不复活）、`tests/app/test_ai_incremental_candidate.py`（证据提交不失效且迟到答案仍可解析、revision-only 提交可用、Relink 仍 `STALE`）、`tests/app/test_ai_edit_task.py`（`accepts_target` 对证据提交为真、对 Stream 事实变化为假）、`tests/ui/test_qt_workspace_assistant_edit_task_media_semantic.py::test_a_background_full_verification_never_stales_the_confirmed_task`（真实 `preview_25fps.mp4` 以快速索引导入，真实后台完整校验在生成答案在飞时经生产提交路径落库；确认后自动写入一个 `AI rough cut` 事务、一次 Undo 只撤销该批、一次 Redo 恢复）。该 UI 回归在恢复旧 revision 判据时超时失败，改回事实判据后稳定通过（红/绿已验证）。

## 20. P1 已实现：长视频分块粗筛 → 候选窗口细看 → 生成应用（2026-11-25 交付）

目标：在已 Accepted 的 AI 授权、媒体 owner、候选校验、自动 Apply 与 Undo/Redo 之上，补齐长素材覆盖的最小闭环；只解决本次实际未决的分块 owner、两阶段策略、一次确认授权、批次合并/失败/恢复与 Edit 任务接入。

| 决定 | 选择与理由 |
| --- | --- |
| owner 与冻结输入 | `movix.app._ai_longform` 只拥有块/批次计划、覆盖账本和批次状态；授权、解码、provider、汇总、候选和 writer 仍是既有 owner。冻结输入是 task identity、Asset/Stream/baseline/edit rate、预算和服务目标。 |
| 采样与成本 | 块长按 duration/预算推导并夹在 2–300 s，每块一个精确样本保证时间覆盖；224 px 粗筛、448 px 细看；每窗口 4 帧并跳过已发送时刻；48 图/8 请求/16 MiB/6 窗口/2 轮。数值来自现有请求帧与字节上限，按实际载荷检查。 |
| 一次确认 | 审阅逐项披露分块数、服务商/endpoint/模型、低分辨率上传、自选窗口、硬限制与估算口径、写入和 Undo、Stop 边界；确认后仅在该冻结预算内推进。 |
| 批次语义 | 成功批次按 `(kind,index)` 保留并复用；失败只重试当前批次；已检查/未检查/失败区间与真实用量逐项报告；迟到、取消、关闭、切标签、替换、基线/目标变化均撤销接受权。 |
| Edit 接入 | `_ai_edit_task` 增加 SCAN/INSPECT 两步和 BUDGET_EXHAUSTED；汇总仍是 `AiVisualAnalysis`，候选格式、唯一事务和最终提交授权复核不变；空 Sequence 走顺序粗剪，非空 Sequence 仍走增量。 |

复审返修只改现有 owner：把用量账本从成功缓存中拆出并按真实发送尝试计费；把“请求采样过的窗口”和“回答支持的窗口”拆开；为每个请求加入冻结用户目标与精确窗口清单；把帧去重身份改为 asset+stream+source time；把块长上限改为硬限制并显式报告未覆盖尾部；在候选进入 owner 前加入本地细看窗口闸门。没有新增执行路径或放宽预算/schema。

外部参考只用于模式核对，未复制代码、未安装依赖：https://github.com/dreamers-laboratory/video-input-to-modern-llm 的两轮抽样/预算先估后发、https://github.com/tlq5l/agentic-video 的 `overview_chunks`/`inspect_window`/`refine_temporal_beam` 分层、https://github.com/kjx-talesofai/claude-skill-video-breakdown 的时间映射表思路。Movix 的 token/金额仍只按当前 provider 公示口径估算，不采用其他模型计费公式。

交付证据：`tests/app/test_ai_longform.py`、`tests/app/test_ai_edit_task_longform.py`、`tests/ui/test_qt_workspace_assistant_longform_semantic.py`（真实媒体解码 + Fake provider + 真实候选校验/一次写入）。聚焦回归包括既有 AI app/助手 UI 测试全部通过；真实 provider 内容质量、计费与物理 GUI 仍 `DEFERRED`。


## 21. P1 已实现：Chat 编辑命令直接执行（2026-11-26 交付）

- 用户结果：`直接剪辑` 模式下一条自然语言指令直接产生一次可撤销的编辑事务。模式是唯一路由（Chat 只读 / Edit 审阅任务 / 直接剪辑执行），文本内容不改变路由。
- owner：私有 `movix.app._ai_chat_edit` 拥有闭合格式 `movix.ai.chat-edit.v1`、冻结本地上下文（selection/primary/playhead）、授权与依赖事实、严格解析、确定性展开、审阅投影与失效判定。它不发送请求（`AiConversationOwner`）、不写工程（唯一 editing transaction）、不铸造第二候选 owner。
- 接线：`ApplyAiIncrementalCandidatePayload.plan` 扩展为 `AiIncrementalPlan | AiChatEditPlan`，Router 仍走 `EDIT_APPLY_AI_CANDIDATE` 的同一复核函数；`_ai_candidate_plan` 的 `candidate_kind`/`candidate_edit_operations`/`build_candidate_edit_request`/`validate_candidate_against` 增加 Chat 分支，`refresh_candidate_plan` 的基线簿记复用不变。
- UI：面板新增 `Direct edit` 模式项、发送前披露（读取范围/服务商/一次可撤销事务）、Direct edit 结果面（操作摘要 + `AI chat edit` + Undo 可用性）与排队 Apply 的最终提交边界复核；`bind_candidate_source` 增加 `edit_context` 与 `undo_available` 两个只读来源，组合根从命令投影读 accepted selection/playhead 与 `history.can_undo`。
- 首批操作族：structural（delete clip/range、trim、move、close gap）、audio（level/mute/fade）、compositing（opacity/blend/transform）、speed、track rename/lock。
- 2026-11-28 扩面（同一 owner、同一格式、同一 writer）：新增 `split_clip`、`duplicate_clip`、跨 Media 轨 `move_clip`、`add_effect`（文档默认参数）、`add_keyframes`、`set_color`、`set_lut`（本地库显示名解析）、`add_transition`（居中 Cross Dissolve）、`add_caption_cue`（既有 Caption 轨）、`add_track`/`remove_track`/`reorder_track`、`set_track_lock`（新增 `unlockable_track_ids`：已锁定轨只能被释放自己的锁）/`set_track_mute`/`set_track_solo`（请求该轨已有状态即拒绝，不留静默 NO_OP）。所有需要新身份的操作在解析期一次铸造并冻结；载荷新增 Timeline 转场事实、Track 静音/solo 与 cue 数、Clip 校色/LUT 显示名与强度/effect kind/逐参数关键帧数量，依赖事实同步扩展。仍未接线：graphics/title/贴纸与新 Caption 轨（需要 Inspector 的字体/资源身份）、effect 参数与 mask、关键帧编辑与删除、marker、输入颜色解释、多轨放置与主轨切换、字幕导入、media/lifecycle 命令；它们仍需各自确认门，模型必须写进 `unsupported`。
- 证据：`tests/app/test_ai_chat_edit.py`、`tests/app/test_ai_chat_edit_apply.py`、`tests/ui/test_qt_workspace_assistant_chat_edit_semantic.py`、`tests/ui/test_qt_workspace_assistant_chat_edit_coverage_semantic.py`（真实媒体上的 Cross Dissolve 像素、opacity 关键帧变暗、split 后两侧源帧与字幕字形像素，均含一次 Undo/Redo）；Contract 见 [AI Candidate Edit Plan §13](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#13-chat-编辑命令direct-edit2026-11-26-交付)，用户行为见 [Product §12.13](../product/AI_EDITING_REQUIREMENTS_V0_1.md#1213-p1-已实现chat-编辑命令直接执行direct-edit2026-11-26)。
- 剩余：把整段视频精剪授权接入直接剪辑（当前仍属 Edit 模式任务）、graphics/title/贴纸与新建 Caption 轨（需要字体/资源身份 owner）、effect 参数与 mask、关键帧编辑与删除、marker 与输入颜色解释、把 Edit 模式的重复闭环收敛到同一命令格式、真实 provider 内容质量与正式物理窗口/DPI/物理声音证据仍 `DEFERRED`。
- 2026-11-28 返修（扩面复审三项阻塞）：① 新增转场不再只靠 Core 声明范围：组合根在写入前复用唯一 `TransitionHandleOwner` + `MediaObservationOwner`（同一 sequencer `prepare_transition_media_admission`/`begin_transition_media_admission`，已把 paste 的排序/同步失败/迟到处理提取为共享实现，`clip_copy_admission` 只做 DTO 映射）对冻结候选图完成 fresh 媒体事实、当前 source mapping 与 handle 极值帧真实解码；admission 期间取消/切标签/工程或媒体变化撤销资格，Router 以 `ApplyAiIncrementalCandidatePayload.transitions` 对同一候选逐条 `transition_admission_is_current` 复核，缺失/漂移整批拒绝，成功仍一次事务与一次 Undo/Redo。② Direct edit 操作摘要改为 app 侧 `AiChatEditOperationSummary` 事实投影，用户可见文案全部经既有 Qt translator（`_WorkspaceAssistantPanel` zh_CN），App 不依赖 Qt、无第二翻译系统；技术 kind、对象 ID 与用户/模型名称保持原值。③ 跨轨 `move_clip` 摘要显示源轨→目标轨与目标时间，“本消息修改的轨道”含源轨与目标轨并稳定去重，同轨移动保留单轨准确描述；真实 Workspace 摘要断言与最终 `MoveClipEdit`/Timeline 逐值一致。新增 `tests/app/test_ai_chat_edit_transition_admission.py` 及真实媒体失败→零写入→重试成功回归。
- 2026-11-27 返修：`close_gap` 改为按“当前位置 + 本 Clip 时长”累计（三个及以上片段/多个空隙/先删首段或内部区间后真正无空隙，其他轨不动）；`unsupported` 非空在解析与 Apply 前复核两处都整条拒绝，面板显示逐项被拒请求；`set_speed` 不再要求视频 Element（纯音频 Clip 复用 Core `SetClipSpeedEdit`，越界速度以 `ILLEGAL_OPERATION` 拒绝）；新增真实媒体播放回归（时长/切点两侧源帧/跨切点播放/Undo-Redo 重播，以及 `FULL_SCAN_PENDING → READY` 不扰动已提交剪辑），并修掉失败后元数据摘要读取 Chat 上下文 `asset_count` 的崩溃。未新增 writer、第二播放路径或命令族。

## 22. P1 已实现：口播精剪的转写与停顿证据（2026-12-01 交付）

目标：让"把约三分钟口播剪成约 45 秒、保留结论与必要论据"成为既有 Edit 任务的一种证据策略，而不是第二个任务类型。基线（授权、候选格式、隔离预览、单事务写入、一次 Undo/Redo、stale 与最终提交复核）全部复用。

| 决定 | 选择与理由 |
| --- | --- |
| 证据来源 | 用户显式选择的**带时间转写（SRT）**+ 该素材自身音频的**本机停顿测量**。不引入 ASR、不下载模型、不上传音频；离开设备的只有转写文本与停顿列表。共享 SRT 解析从 Caption owner 抽出一份（`caption_import._read_srt_cue_timecodes`），因此仓库仍只有一个 SRT 解析器。 |
| 测量 owner | `movix.media._speech_evidence`（私有）：按 5 s 块解码到 16 kHz 单声道 float32、20 ms 一跳求均方、门限 `max(p10+8 dB, p90−35 dB)`、40 ms 迟滞、最小语音 120 ms、最小停顿 150 ms。有界内存、可取消、只用共享音频解码路径，不新增解码器。 |
| 证据 owner | `movix.app._ai_voiceover`：cue 读取与校验（UTF-8、≤400 条、单条 ≤300 字符、有序、不重叠、在素材内）、cue 边界对齐（`pause`/`adjusted`/`utterance`/`media_edge`）、帧栅格切窗、切点规范化与拒绝、载荷与报告文本、单线程取证作业 `AiSpeechEvidenceJob`。 |
| 任务接线 | `AiEditTaskRequirements.transcript` + `AiEditTask.voiceover/.speech` + `TRANSCRIBING` 阶段 + `SPEECH` 失败阶段 + `TRANSCRIBE` 步骤。`confirm` 先取证、成功才生成；失败 Retry 只重跑取证；迟到/取消/切标签不复活。 |
| 候选接线 | `AiCandidateContext.speech` 进入 prompt（规则 + 只读证据 JSON），`parse_candidate_response` 对每段调用 `normalize_source_window`：停顿内接受、`0.3 s` 内吸附并逐条报告、超出容差整条 `CUT_NOT_ON_PAUSE`。`AiCandidatePlan.speech/segments[*].cut_adjustments/kept_transcript` 与 `AiCandidateReview` 同名投影供审阅显示。 |
| 单一写入 | 不变：仍由 `EDIT_APPLY_AI_CANDIDATE` 一次事务写入，一个 `AI rough cut` history entry、一次 Undo/Redo；不新增 schema 字段、不新增 writer/preview 引擎。 |

验证：

- `tests/media/test_speech_evidence.py`、`tests/app/test_ai_voiceover.py`、`tests/app/test_ai_edit_task_voiceover.py`、`tests/ui/test_qt_workspace_assistant_voiceover_semantic.py`（真实生成的 A/V 素材 + 真实 SRT；正式 Workspace 语义 Driver；一次事务写入、Undo/Redo、句中切点零写入、取证失败 Retry）。
- 本机测量（同机单次，不是性能门）：一段 180 s、40 段约 2.2 s 爆发 + 2.3 s 静音的 16 kHz 单声道素材，`analyze_speech_evidence` 端到端 `0.26 s`，输出 40 段语音 / 41 段停顿、语音总长精确 `88.0 s`；取证在私有工作线程内运行，界面线程只接收一次终态结果。
- 未覆盖：真实讲述人素材与真实 provider 的成本/内容质量对照（本机无经授权口播素材、无法在不消耗用户凭据的前提下发起三路对比）、物理窗口/DPI/物理声音、本地 ASR 路线。

### 22.1 复审返修（2026-12-01）

三项复审阻塞的收口与证据：

| 阻塞 | 修复 | 证据 |
| --- | --- | --- |
| 容差按"到停顿边界的距离"判定，帧对齐后的实际移动可超限 | `_normalize_boundary` 先算出真正会写入的编辑帧剪点，再以 `|aligned − requested| ≤ 0.3 s` 判定，并在多个候选停顿里取移动最小的合法剪点；超限的 details 报出最近合法剪点与距离。`_align_boundary`（cue 证据）用同一判据。 | `tests/app/test_ai_voiceover.py`：25 fps 下"0.72 s 请求 → 1.04 s 会被写入（0.32 s）"必须拒绝、0.72→1.00（0.28 s）接受、50 fps 下 0.72→1.02（正好 0.30 s）接受、cue 边界同规则。 |
| SRT 文件名进入 provider 载荷，§14.2 两句话互相矛盾 | `evidence_payload` 去掉 `transcript_name`；文件名/路径只留在本机审阅与任务摘要；§14.2 两句改为一致表述（"进入载荷的只有 cue 文本与精确区间/停顿，文件名与路径不出设备"）。 | `tests/app/test_ai_voiceover.py`（载荷无 `transcript_name`、payload 文本不含文件名）、UI 语义测试对**完整请求文本**断言 SRT 名、SRT 绝对路径与媒体名都不出现，而 `voiceover_evidence`/cue 文本/停顿仍在。 |
| 口播缺少写入前预览，直接走自动 Apply | `AiEditTask.preview_before_apply`（由 `voiceover` 冻结）+ `AiEditTaskPhase.PREVIEW`：生成成功后停在候选态，复用既有隔离预览与显式 Apply；`PREVIEW` 纳入在飞阶段、`applied()/apply_failed()` 接受它；候选失效时任务转 `STALE` 且 Apply 不可达。同时在飞阶段补齐 `TRANSCRIBING/SCANNING/INSPECTING`（此前它们不阻塞第二个任务）。 | `tests/app/test_ai_edit_task_voiceover.py`（PREVIEW 不安排自动 Apply、显式 Apply 结算、取消/stale/拒绝 apply 的矩阵、其他任务仍是 APPLY 自动写入、PREVIEW 期间新请求 BUSY）；`tests/ui/test_qt_workspace_assistant_voiceover_semantic.py`（预览前后工程/history/dirty/播放头不变、显式 Apply 一个 entry、Undo/Redo、Save+重开保留、预览期 Stop 零写入、生成后真实工程提交使候选失效且零写入）。 |

公开行为变化：口播精剪改为"确认 → 取证 → 生成 → 预览 → 显式 Apply → 一次 Undo"，记入 Product `AIE-REQ-255`（容差按实际写入剪点）与新增 `AIE-REQ-257`（写入前预览是这个入口对 `AIE-REQ-237/238` 的唯一例外）。
