# Movix v2 AI Editing 详细产品需求 v0.1

## 1. 文档状态与职责

- 状态：**R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核；`OPEN-002` 已于 2026-09-22 重开并由“混合执行”改为“远端生成、本地执行”。**
- Media Admission同步状态：fresh unverified消费与删除Accept路线的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001A不改变AI既有实现状态。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md)、[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)，以及已审核的 [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md) 与 [`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md)。
- 目标：定义用户从 AI 或手动任一路径开始后，AI 意图、授权作用范围、请求基线、候选审阅、接受/拒绝/局部接受、统一历史、stale 冲突、多标签生命周期、本地执行与 AI relay 授权、媒体上下文获取、解释、错误恢复及 P1/P2 扩展的用户可观察行为。
- 非目标：不设计 Architecture、ADR、Contract、Protocol、DTO、状态 enum、模型/provider 接口、Prompt schema、token、线程、worker、任务 owner、composition、Project JSON 字段或代码；不授权实现。
- 编号说明：本文使用 `AIE-REQ-###` 标识详细要求，使用 `AIE-SC-###` 标识产品验收场景；稳定产品决定登记为 `OPEN-001`–`OPEN-067`。这些编号不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement。

本文继承 R0 与 R1a–R1d 已审核产品底线。战略总对话已锁定 `OPEN-001`、`OPEN-002`、`OPEN-003`、`OPEN-004`、`OPEN-016`、`OPEN-042` 与新增 `OPEN-061`–`OPEN-067`；第 16 节记录权威结论及未选方案的历史取舍。R1e 审核通过只建立 Product / Requirements 基线，不授权 Architecture、Contract 或实现。

## 2. 目标、非目标、领域边界与不变量

### 2.1 第一代产品目标

第一代 AI Editing 必须让用户能够：

1. 从 Welcome 后的新工程、已有手动工程、当前 Sequence、选择范围或明确素材集合发起 AI 工作；
2. 在提交前看见意图、约束、实际作用范围、可用媒体和数据是否离开设备；
3. 在 AI 运行期间继续手动编辑，并准确理解旧基线候选为何 stale；
4. 审阅可编辑首稿或局部修改候选，区分候选与当前 Project，并了解素材使用、主要变化、未满足约束和限制；
5. 接受全部、拒绝、局部接受或修改意图重新生成，且只有成功接受才产生 Project mutation、history 和 dirty；
6. 在 AI → 手动 → AI → 手动之间反复切换，始终使用同一 Core Project、专业 Timeline、Media、Preview、Save 和 Export；
7. 在多标签、关闭、退出、取消、失败、媒体变化和网络异常中保持结果归属、隐私、原子性和真实性。

### 2.2 涉及领域和依赖边界

本文只定义跨领域的产品行为：

```text
AI Editing
    ├── intent、constraints、scope 与数据授权
    ├── request baseline、进度、取消、错误与 stale
    ├── candidate、变化摘要、候选预览与审阅
    ├── Accept All / Reject / Partial Accept / Regenerate
    └── 与 Project、Media、Timeline、History、Preview、Save、Export、Workspace 的交接
```

- Workspace 拥有工程标签、前台上下文、关闭与 Exit 用户流程；AI 只遵守标签归属和关闭结果。
- Media拥有Asset/Stream、expected baseline、observation、offline/changed/unverified、Import/Relink/Replace/重选；AI不建立baseline、不执行这些媒体事务、不fallback。
- Timeline/Editing 拥有合法节目语义、轨道、Clip、时间、lock、target/patch、linked A/V 与持久编辑事务；AI 候选必须服从这些语义。
- Preview/Monitoring 拥有 Source/Program 观察和节目位置；候选 Preview 只能是明确隔离的审阅观察，不能替代真实 Program Preview。
- Document/Project 拥有规范 Project 内容、保存基线和 dirty；AI 任务状态不进入 Project JSON。
- 本文不选择 AI runtime、provider、planner、compiler、history owner、revision owner 或多标签对象图。

### 2.3 共同权威产品不变量

- Core Project 是每个工程标签唯一工程真相；AI 请求、进度、候选、解释、预览、错误、授权会话和缓存都不是 Project 真相。
- 未接受候选、拒绝、取消、失败和 stale 不得改变 Project、history 或 dirty，也不得被 Save、Program Preview 或 Export 当成当前工程。
- 接受或局部接受只有在完整合法提交后才成为同一 Project 的持久 mutation，并按成功顺序进入 `OPEN-054` 已锁定的每标签单一线性用户历史。
- AI 不得生成不可审计渲染块替代工程，不得让 UI、模型服务、缓存或候选持有第二份工程真相。
- AI-first 不等于 AI-only；用户可从 AI 或手动任一路径开始，并反复切换。
- AI 不得绕过精确时间、物理 Stream、source range、linked A/V、track lock、sync lock、target/patch、失败原子性、媒体 revision 或历史分支规则。
- AI 只能消费用户授权且当前状态允许的 Asset、Stream、范围和 Project 内容；offline、changed、unsupported、binding mismatch不得绕过。unverified状态必须保留可见，但在fresh完整observation及本consumer全部政策满足时不单独阻塞。
- AI不得通过Recheck、Relink、Source range或解释文本自行建立expected baseline；不得按第一流、唯一同类流、扩展名、旧缓存或相同ID fallback。
- AI 请求、基线、范围、候选、进度、错误和接受权严格属于发起标签；切换标签不伪造取消，关闭后迟到结果不得应用、复活标签或改投当前标签。
- 第一代只有一个用户可见当前 Sequence；AI 不得暗中操作不可见 Timeline 或把底层多个 Timeline 冒充多个 Product Sequence。
- AI 任务、候选和授权会话不进入 Project JSON；应用重启不恢复中断任务或把它显示为成功。
- 默认不静默上传意图文本、Project、媒体、代理、缩略图、音频、日志或路径；任何离开设备的数据必须在发送前可理解、可验证并经用户动作授权。

## 3. AI 意图入口

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-001` | 用户可以从新工程的空当前 Sequence、已有手动工程、当前 Timeline/Clip/Track selection、明确 Asset/Stream 或节目目标进入 AI；入口必须显示将作用的当前标签。 |
| `AIE-REQ-002` | Welcome 本身没有 Project 真相；从 Welcome 选择 AI 时必须先成功创建或打开一个真实工程标签，再在该标签提交意图。取消 New/Open 不创建 AI 请求或空标签。 |
| `AIE-REQ-003` | 依据 `OPEN-001`，AI 采用组合式入口：自然语言与持续可见、可编辑的结构化 scope/约束摘要并存且双向一致；冲突、含糊或不支持项必须在提交前解决。 |
| `AIE-REQ-004` | 提交前必须显示可编辑的目标、约束、风格、期望长度、素材使用偏好、必须使用/禁止使用内容及禁止事项；结构化项与自然语言冲突时必须指出冲突。 |
| `AIE-REQ-005` | 当前标签、当前 Sequence、scope、授权媒体和执行/数据边界必须在 Submit 前可见；只显示“Ask AI”而不显示归属和范围不满足 P0。 |
| `AIE-REQ-006` | 空意图或仅空白文本不能提交；产品保留工程、selection、history 和 dirty，并提供可执行示例或结构化补全入口。 |
| `AIE-REQ-007` | 含糊意图必须在提交前要求用户缩小关键歧义，或明确显示产品将采用的可撤回解释；不得在不可见假设下扩大 scope。 |
| `AIE-REQ-008` | 矛盾约束必须指出具体冲突并阻止提交，或让用户明确选择保留哪项；不能静默忽略更严格限制。 |
| `AIE-REQ-009` | 对尚未交付或缺少详细产品需求的能力，产品在提交前说明不支持、可降级范围和不会执行的部分；不得把不可执行意图伪装成运行中。 |
| `AIE-REQ-010` | 取消或关闭尚未提交的意图编辑只丢弃草稿，不修改 Project、history、dirty、playhead 或媒体状态。 |
| `AIE-REQ-011` | 意图文本框、结构化字段和原生输入对话框优先消费文本编辑、Delete、Space、方向键与本地 Undo/Redo；不得触发 Timeline 或 transport 快捷键。 |
| `AIE-REQ-012` | 意图草稿属于当前标签会话；切换标签后不能出现在另一标签，关闭标签或退出时可丢弃且不触发 dirty 保存确认。 |

## 4. 第一代 P0 AI action family

### 4.1 P0 锁定能力

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-013` | 第一代至少能基于已确认、允许消费的媒体生成一个合法、可审阅、可继续编辑的硬切首稿，才能通过 `E2E-007`；只返回文本建议或黑盒视频不算首稿。 |
| `AIE-REQ-014` | 首稿必须明确选择或跳过哪些 Asset/Stream，并为每项提供可验证的使用状态；未使用不能被伪装成“不存在”。 |
| `AIE-REQ-015` | 候选中的每个媒体使用必须具有明确 Asset/Stream、source range、Clip、目标 Track 与当前 Sequence 范围；不得用文件名或自然语言代替工程引用。 |
| `AIE-REQ-016` | 依据 `OPEN-061`，第一代采用受控节目结构 action family：正确理解并保留已有多视频轨/音频轨节目结构，并可在明确 scope 内使用 R1c 已定义且实际交付的多轨、target/patch、lock、sync lock 与可听/可见语义进行受控结构构建。 |
| `AIE-REQ-017` | 第一代节目构建必须通过已交付且可审计的合法编辑语义完成，并遵守 source range、record time、target/patch、sync lock 和失败原子性；P0 覆盖明确 scope 内的 Append、Insert、Overwrite。 |
| `AIE-REQ-018` | hard cut、linked A/V 保持、基础 move、双向 trim、blade/split、delete、sequence point marker 与已交付多轨控制属于第一代受控节目结构族；一次候选可以组合多个依赖闭合结构目标，但只能使用已形成详细产品需求并实际交付的语义。 |
| `AIE-REQ-019` | AI 必须能对已有手动工程提出可完成 `E2E-011` 的局部结构修改：请求绑定明确时间范围、Clip/Track selection 或指定 Clip 集合，并可在 `OPEN-061` 的受控节目结构族内形成支持 Accept、Reject、Partial Accept 的多变化候选。 |
| `AIE-REQ-020` | 局部修改必须保留范围外规范等价内容，并准确说明范围内新增、删除、移动、trim、轨道和 marker 变化。 |
| `AIE-REQ-021` | track lock、sync lock、linked A/V、collision、精确帧边界或媒体状态阻止某项变化时，AI 必须在候选前排除非法行为或明确失败；不得绕过或解除控制。 |
| `AIE-REQ-022` | effects、transitions、titles/graphics/captions、advanced audio、color、speed/time remapping、multicam 或其他未完成详细需求/未交付能力必须诚实标为不支持或未执行。 |
| `AIE-REQ-023` | AI 不得为满足意图生成预渲染片段、合成黑盒或隐藏媒体替代尚未建立的专业工程语义。 |
| `AIE-REQ-024` | 用户可以在 AI 首稿后直接进入 Timeline、Media、Source/Program Monitoring、Save 与 Export；任何接受结果都必须是普通专业工具可继续理解的 Project。 |
| `AIE-REQ-025` | 第一代 action family 锁定为 `OPEN-061` 的受控节目结构族；未完成的 Effects、Titles、Audio、Color、变速、multicam 等能力不在该范围内，且不得仅因模型或 provider 声称支持而自动开放。 |
| `AIE-REQ-026` | 产品表面只显示当前 action family 真正可生成、审阅和原子应用的能力；实验性、未来或 provider 自称能力不形成可点击假入口。 |

### 4.2 Action family 的产品边界

第一代共同下限聚焦“可编辑节目结构”，不是“AI 能做所有 NLE 操作”。AI 可以利用已交付的专业语义提出候选，但某项领域只有在其 Product/Requirements、Architecture/Contract 和真实实现完成后才可进入 AI action family。模型能力、Prompt 表达或 Simple Plan 中存在字段都不能单独提升产品范围。

## 5. 作用范围

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-027` | “当前工程”表示只读取并影响发起标签的 Project；它不授权其他标签、Recent、recovery、外部工程或应用偏好。 |
| `AIE-REQ-028` | “当前 Sequence”表示第一代唯一用户可见当前节目；它不授权底层不可见 Timeline、未来多个 Sequence 或 Export 冻结副本。 |
| `AIE-REQ-029` | Timeline 时间范围使用当前 Sequence 精确、帧对齐的左闭右开范围；范围必须在提交前显示并可定位，不能以像素或模糊秒数表达。 |
| `AIE-REQ-030` | 一个或多个 Clip scope 必须显示明确对象、primary/linked companion 与当前轨道位置；对象删除、替换或 identity 不再等价时 scope stale，不按相同 ID 猜测。 |
| `AIE-REQ-031` | 一个或多个 Track scope 必须显示轨道名称、类型、lock/sync lock 和是否允许结构变化；AI 不得暗中加入未授权轨道。 |
| `AIE-REQ-032` | “当前 selection”只在提交瞬间解析为可见、明确的 Timeline/Media selection；之后 selection 改变不改变已提交请求的 scope。 |
| `AIE-REQ-033` | 指定 Asset/Stream scope 必须使用当前标签中已提交、已确认且允许消费的物理身份；未授权的其他 Stream 不得自动参与。 |
| `AIE-REQ-034` | “节目目标”可以描述整体长度、节奏、结构或素材角色，但仍须被收敛为可见的 Project/Sequence/范围/素材授权；不能作为无限 scope。 |
| `AIE-REQ-035` | scope 在 Submit 前显示“可读取范围”和“允许修改范围”；只读上下文不能因 AI 认为有帮助而升级为可修改授权。 |
| `AIE-REQ-036` | 请求提交后和候选就绪后都显示实际影响范围；若实际候选小于授权范围，说明未使用部分；若需要更大范围，必须回到用户重新授权。 |
| `AIE-REQ-037` | 范围外 Project 内容在候选生成、接受和局部接受后保持规范等价；selection、playhead、缓存等会话投影变化不能掩盖持久内容越界。 |
| `AIE-REQ-038` | linked A/V、track lock、sync lock、target/patch、多选和跨轨依赖必须作为实际影响范围显示；“只改一个 Clip”不得暗中修改 companion 或同步轨。 |
| `AIE-REQ-039` | scope 中对象、媒体或 Sequence 失效时不得寻找“最像”的新对象；任务或候选进入 stale/failed，并提供放弃、修改 scope 或基于当前工程重新生成。 |
| `AIE-REQ-040` | 第一代不允许通过 AI 操作不可见 Timeline、创建第二节目或切换隐藏 main 对象；P1 多 Sequence 交付前只解释当前用户可见 Sequence。 |

## 6. 请求基线与任务状态

### 6.1 用户可观察状态

| 状态 | 用户可以相信的含义 | Project / history / dirty |
| --- | --- | --- |
| submitted | 请求、所属标签、基线、scope 和数据授权已冻结并被产品接受 | 不变 |
| waiting | 请求尚未开始执行，真实原因和所属工程可见 | 不变 |
| running | 正在分析已授权上下文或执行生成；无伪造完成比例 | 不变 |
| generating candidate | 正在形成并校验候选，尚无可接受结果 | 不变 |
| cancel requested | 产品已收到取消/放弃意图，但任务未确认 terminal | 不变 |
| cancelled | 本任务确认不再产生可应用候选；迟到结果无接受权 | 不变 |
| failed | 未形成可合法审阅/应用结果；稳定错误与恢复动作可见 | 不变 |
| stale | 请求或候选不再匹配当前标签的 Project/Sequence/scope/media/授权基线 | 不变 |
| candidate ready | 有一个与显示基线一致、可审阅但未进入 Project 的候选 | 不变 |
| applying | 正在执行最后 freshness/合法性检查与唯一原子提交；重复 Accept 被阻止 | 尚未报告成功；失败必须全不变 |
| applied | 一次接受提交已完整成功，结果按 `OPEN-004` 进入 Project/history；摘要指向已应用工程 | 按真实 mutation 更新 |

上述词汇只定义产品可观察含义，不规定 enum、DTO、worker、token 或内部状态机。

### 6.2 基线、继续编辑与真实性

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-041` | 请求绑定发起标签、用户看见的 Project/当前 Sequence 基线、授权 scope、相关对象状态、媒体 expected baseline/observation 与数据授权。 |
| `AIE-REQ-042` | Submit 成功后立即显示所属工程、意图摘要、scope、执行位置/数据摘要和真实初始状态；不能只显示一个无归属 spinner。 |
| `AIE-REQ-043` | 用户可以在 AI waiting/running/generating 期间继续手动编辑当前或其他标签；AI 不得全局锁住正常编辑。 |
| `AIE-REQ-044` | 手动持久 mutation、Undo/Redo、Media mutation 或相关 Sequence/对象变化使请求基线失效时，任务可以继续计算但结果必须标记 stale，不能静默覆盖。 |
| `AIE-REQ-045` | 只读 navigation、selection、playhead、Preview、Panel 可见性或普通 Save 本身不自动使内容候选 stale；应用前仍需依据实际基线重新检查。 |
| `AIE-REQ-046` | Save As、媒体 URI 解析结果、授权或当前 Project identity 变化可能改变基线时必须重新检查；不能只凭 Project ID 判断仍可应用。 |
| `AIE-REQ-047` | `cancel requested` 不等于 `cancelled`；底层无法立刻停止时可以撤销结果接受权并显示“已放弃结果”，但不能谎称远端计算已停止。 |
| `AIE-REQ-048` | 失败、取消和 stale 不能留下任何部分 Project mutation、history entry、错误 dirty、选中候选或成功通知。 |
| `AIE-REQ-049` | “Retry same request”只在基线、scope、授权和冻结输入仍有效时重试同一请求；“Regenerate from current Project”必须创建基于当前工程的新请求，名称和摘要不得混淆。 |
| `AIE-REQ-050` | 进度只能报告真实可知阶段、排队位置或有证据的处理单位；不能为未知模型执行伪造确定百分比或倒计时。 |
| `AIE-REQ-051` | 未知异常、解析失败、非法输出或 provider 返回不完整数据必须进入 failed，不得显示 candidate ready、applied 或“接近完成”。 |
| `AIE-REQ-052` | stale 可以在运行中被提前识别，也可以在候选返回或 Apply 前识别；无论何时识别，用户都能查看原请求摘要但不能直接应用。 |
| `AIE-REQ-053` | 状态通知始终带工程标签名称；切换标签不改变原任务状态，后台完成/失败不得投影为当前标签的局部候选。 |
| `AIE-REQ-054` | 同一任务的状态只向前表达真实生命周期；取消、失败或 stale 后迟到 candidate 不得把任务重新显示为成功。 |
| `AIE-REQ-055` | applying 期间若用户请求关闭、退出或取消，产品必须先保护唯一 commit point；不能一边报告取消一边留下未知 Project 结果。 |

## 7. 候选审阅

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-056` | candidate ready 必须与当前已应用 Project 在视觉、标题和动作层级上明显区分；候选不得覆盖普通 Timeline 使用户误以为已提交。 |
| `AIE-REQ-057` | 候选摘要列出使用、跳过和因状态/授权不可用的 Asset/Stream，并可定位到 Media 项；不得生成无法验证的素材理由。 |
| `AIE-REQ-058` | 候选列出主要新增、删除、移动、trim、track、marker、节目长度与结构变化，可定位到 Clip、Track 或精确时间范围。 |
| `AIE-REQ-059` | 依据 `OPEN-042`，专业影响面板显示授权 scope、请求 baseline、对象/时间变化、依赖、stale 差异和历史单位，并可与 Timeline/Media 定位联动；它不得暴露内部 DTO/schema/模型推理或把隔离候选伪装成主 Timeline 内容。 |
| `AIE-REQ-060` | 依据 `OPEN-064`，P0 候选审阅必须同时提供足以决定接受的结构检查和明确隔离的候选 Preview。 |
| `AIE-REQ-061` | 候选 Preview 必须持续标明“候选预览”，不得被误认为当前 Program Preview；真实 Program Preview 继续观察当前 Project。 |
| `AIE-REQ-062` | Candidate Preview 的媒体、时间、Canvas 与节目解释必须遵守当前已交付 Preview/Export 语义；它不是允许隐藏渲染块或 bypass Project 的例外。 |
| `AIE-REQ-063` | Save、Save As、recovery 和 Export 只消费当前已应用 Project；未接受候选不进入保存文件、recovery snapshot 或输出。 |
| `AIE-REQ-064` | 完全非法、无法形成合法 Project 或无法解释影响范围的模型结果整体失败，不能进入 candidate ready。 |
| `AIE-REQ-065` | 模型结果含非法部分时，只有在剩余部分自身完整合法、依赖闭合且所有省略内容被明确列出时，才可作为缩减候选审阅；这不构成部分 Project commit。 |
| `AIE-REQ-066` | 依据 `OPEN-065`，候选可在当前应用会话内随标签切换保留在原标签；B 标签永远不显示或接受 A 的候选。 |
| `AIE-REQ-067` | 标签关闭后原候选立即失去接受权并丢弃；不得改投其他标签、自动应用、恢复为工程内容或进入跨重启缓存。关闭前必须诚实提示未接受候选将丢失。 |
| `AIE-REQ-068` | 候选不进入 Project、Project JSON 或 recovery；应用退出后丢弃，重启只恢复已经接受并成为 Project 持久内容的结果。 |
| `AIE-REQ-069` | 多候选比较不是 P0 共同下限；未交付前不显示空的版本卡、永久 disabled Compare 或“AI version history”。 |

## 8. 接受、拒绝与局部接受

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-070` | Accept All 只接受用户当前正在审阅、仍 fresh 的完整候选；动作前显示最终影响摘要和即将形成的历史单位。 |
| `AIE-REQ-071` | Reject 结束该候选的接受权并保留 Project、history、dirty、selection 和 playhead；拒绝不是 Undo，也不形成 Project history。 |
| `AIE-REQ-072` | 依据 `OPEN-003`，Partial Accept 的最小可理解单位是自身依赖闭合的变化组；不能让用户在无法理解的底层操作片段上打勾。 |
| `AIE-REQ-073` | 每个可局部接受单元显示受影响对象、时间、轨道、素材、linked/sync/lock关系和必要依赖；一项依赖另一项时必须在选择时说明。 |
| `AIE-REQ-074` | 用户选择缺失依赖的组合时，产品必须拒绝并解释，或明确提出包含所需依赖的组合供用户确认；不得暗中扩大选择。 |
| `AIE-REQ-075` | 局部接受不得产生非法 Project、悬空引用、断裂 linked A/V、越界 source range、未授权 scope 变化或被锁轨修改。 |
| `AIE-REQ-076` | 用户可以修改原意图、scope 或约束后 Regenerate；新请求基于当前可见 Project 和新授权，不复用旧候选的接受权。 |
| `AIE-REQ-077` | 每次 Accept All 或 Partial Accept 在应用前执行最后 freshness、媒体状态、scope、lock、依赖和完整合法性检查。 |
| `AIE-REQ-078` | 完整成功是唯一 commit point；在此之前 Project、history 和 dirty 保持候选前状态，之后结果一次成为已应用 Project。 |
| `AIE-REQ-079` | applying 中任一失败、取消请求、stale、依赖冲突或部分非法都必须整体保持该次接受前 Project、history、redo branch 和 dirty；不允许 partial commit。 |
| `AIE-REQ-080` | 接受成功后已提交内容不可重复应用；摘要转为“已应用”并指向该次 Accept 动作形成的 Project history 记录，而不是继续显示可点击 Accept。 |
| `AIE-REQ-081` | 接受成功后 Timeline、Media、Program Preview、selection 和 playhead 都从 fresh Project 重新观察；具体 UI 组合、焦点和刷新 owner 不由本文决定。 |
| `AIE-REQ-082` | 接受不得自动 Save 或 Export；成功 mutation 按当前保存基线决定 dirty，用户仍可继续编辑、Undo/Redo 或显式 Save。 |
| `AIE-REQ-083` | 依据 `OPEN-004`，每次实际成功的 Accept All 或 Partial Accept 动作各形成一个 Project 历史事务，并按成功持久提交顺序进入同一线性历史；仅调整候选选择不产生历史。每次提交后，旧剩余候选立即 stale，不能 rebase，必须按当前 Project 重新生成后审阅。 |

## 9. stale 与冲突

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-084` | AI 运行期间继续手动编辑被明确允许；相关持久内容一旦改变，旧请求/候选不得覆盖新编辑。 |
| `AIE-REQ-085` | 媒体 expected baseline、fresh observation、binding、确认 Stream、offline/changed/unverified 状态改变时，所有受影响请求和候选重新检查并在不等价时 stale。 |
| `AIE-REQ-086` | scope 内 Clip 被 trim/move/delete/split、Track 被重排/锁定、Sequence 内容或节目设置改变时，不仅比较 ID，还比较用户授权语义是否仍等价。 |
| `AIE-REQ-087` | Undo/Redo 改变请求基线时旧候选 stale；即使 Undo 恰好恢复相似画面，也必须以规范 Project、相关媒体和授权等价性重新判断。 |
| `AIE-REQ-088` | 普通 Save 不改 Project 内容时不自动 stale；Save As、URI 解析或保存后的实际内容/基线差异仍进入 freshness 检查。 |
| `AIE-REQ-089` | New/Open 在产品目标中创建或聚焦独立标签；旧任务继续属于原标签，不能把候选应用到新建/新打开工程。 |
| `AIE-REQ-090` | 标签切换不取消任务；标签关闭撤销应用权；应用退出后所有未完成/未接受结果失去恢复和应用权。 |
| `AIE-REQ-091` | 用户尝试应用 stale 候选时，产品阻止 Apply，显示基线变化摘要，并提供放弃、基于当前工程重新生成或重新审阅新候选。 |
| `AIE-REQ-092` | “Regenerate from current Project”是新请求；“Review refreshed candidate”只针对已经以当前基线重新生成和校验的新候选，不能给旧候选换标签。 |
| `AIE-REQ-093` | 依据 `OPEN-066`，P0 不允许 stale rebase；stale 候选只能放弃或基于当前 Project 重新生成，禁止静默 rebase、仅凭相同 ID/相似结构/相似画面猜等价或扩大原授权 scope。 |
| `AIE-REQ-094` | 受控 rebase 仅可作为未来独立 P1 产品增量重新评审；在该增量获批并交付前，任何旧候选都不得映射、刷新标签或直接 commit。 |
| `AIE-REQ-095` | 冲突恢复不能删除或回滚用户在 AI 请求后完成的手动编辑；需要放弃的只能是旧候选或由用户明确选择的新 Project 事务。 |

## 10. AI 与统一 Undo/Redo

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-096` | 未接受候选、生成过程、解释、失败、取消和 stale 不进入 Project 用户历史。 |
| `AIE-REQ-097` | 首稿 Accept All 成功后形成一个用户可理解的 Project 历史事务；提交前显示这一个事务的边界、名称及 Sequence/主要影响范围。 |
| `AIE-REQ-098` | 每次 Partial Accept 成功后，只有该次选择且依赖闭合的结果形成一个 Project 历史事务；提交前显示事务边界与选中变化摘要，未接受部分不进入历史。 |
| `AIE-REQ-099` | 多次 Partial Accept 或其他多次成功 Project 提交各自按实际成功持久提交顺序进入同一线性历史；只调整候选选择、失败、取消、stale 或依赖冲突不形成历史项。 |
| `AIE-REQ-100` | AI 接受后继续手动编辑时，手动事务排在 AI 事务之后；焦点切到 Media、Timeline 或 AI Panel 不改变下一项 Undo。 |
| `AIE-REQ-101` | 手动编辑后再次发起 AI，新的接受事务以当时 fresh Project 为基线并排在手动事务之后；它不是原 AI 任务的隐式续写。 |
| `AIE-REQ-102` | Undo AI 事务完整恢复该事务前 Project 内容；随后发起新的 AI 或手动 mutation 形成新分支并使旧 redo 失效，遵守 `OPEN-054`。 |
| `AIE-REQ-103` | Redo 恢复相同已接受 Project 变化而不是重新调用模型；若媒体/对象冲突使原子恢复不合法，Redo 失败且 Project/history/dirty 不变。 |
| `AIE-REQ-104` | 历史名称与摘要至少区分 AI 首稿、AI 局部接受、手动 Timeline、Import、Relink、Replace、Stream 重选等事务；不暴露内部 Prompt 或敏感数据。 |
| `AIE-REQ-105` | P1 可视历史面板可以按 AI/手动等来源显示和定位摘要，但过滤不改变单一线性 Undo/Redo 顺序，也不把未接受候选混入 Project 历史。 |

`OPEN-004` 已锁定“每次实际 Accept 动作一个事务”，`OPEN-042` 已锁定由专业影响面板在提交前展示 scope、baseline、变化、依赖与历史单位。本节不选择内部 history owner。

## 11. 多标签、关闭与退出

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-106` | A 标签运行 AI 时切到 B，A 的状态继续归属 A；B 不显示 A 候选，且可按并发政策发起自己的请求。 |
| `AIE-REQ-107` | B 的请求、scope、授权、进度、候选和错误与 A 完全隔离；相同实体 ID、同一路径媒体或相同意图文本都不产生共享接受权。 |
| `AIE-REQ-108` | 依据 `OPEN-062`，第一代全应用同一时刻最多一个 active AI 生成或应用任务；其他标签请求进入有界、可观察、可取消且严格绑定原标签/Project/scope/授权的队列。该政策不预选单例 provider、全局 coordinator 或对象图。 |
| `AIE-REQ-109` | 后台任务徽标、通知和全局任务摘要必须显示所属工程；普通成功不反复打断当前编辑，candidate ready/failed 等需处理状态提供带工程名通知。 |
| `AIE-REQ-110` | 关闭含 running、candidate ready 或 applying AI 的标签前，用户看见任务阶段、是否有未接受候选、数据是否在传输及关闭后后果。 |
| `AIE-REQ-111` | 依据 `OPEN-063`，关闭 running/candidate 标签时提供“取消或本地放弃后关闭”和“返回编辑”；Exit 汇总处理相关标签，不建立无标签候选或全局候选收件箱。迟到结果无应用权，关闭不得误清 dirty。 |
| `AIE-REQ-112` | applying 不能被当成普通可丢弃候选；标签只在该原子提交得到明确成功或失败且 Project 状态可知后完成关闭。 |
| `AIE-REQ-113` | cancellation requested、远端可能继续与本地已撤销结果接受权必须分别说明；安全关闭可以依赖“结果放弃”边界，但不能谎称远端已停止。 |
| `AIE-REQ-114` | 应用 Exit 汇总所有标签的 dirty 与 AI 任务，AI 处置不能绕过逐标签 Save/Discard/Cancel，也不能让任务错误关闭其他标签。 |
| `AIE-REQ-115` | Exit 完成后不恢复中断的 AI 任务、applying 中间状态或未接受候选；若原子 Apply 已成功，只有已提交 Project 内容可经正常 Save/recovery 路径存在。未接受候选不进入 Project/recovery或跨重启缓存。 |
| `AIE-REQ-116` | 标签关闭后释放或放弃其 AI 上下文、候选预览和授权会话；未来服务端保留/删除仍按发送前政策说明，不能改投其他标签。 |
| `AIE-REQ-117` | AI 任务错误、取消或关闭不得清除 Project dirty、自动 Discard 工程、阻塞其他标签保存或消耗其他标签唯一历史。 |

## 12. 本地引擎、AI relay 与数据授权

### 12.1 数据类别与产品政策选项

| 数据类别 | 默认共同底线 | 可授权的产品选项 | 发送前必须说明 |
| --- | --- | --- | --- |
| 意图文本 | 不静默发送 | 未来本地模型；或经AI relay逐请求/已确认偏好发送 | 原文、目的、接收模型类别、保留政策 |
| Project 结构/规范快照 | 不是媒体替代品，最小化 | 不发送；发送 scope 内最小结构；发送更广快照需单独授权 | 包含的 Sequence、Track、Clip、marker、metadata 范围 |
| Asset/Stream metadata | 只使用已授权 Asset/Stream | 本地；发送最小技术/用户元数据；敏感 metadata 可排除 | 字段类别、Asset 数、是否含文件名/路径 |
| 文件名与本地路径 | 默认不发送完整本地路径 | 脱敏显示名；逐次明确发送文件名；完整路径仅在确有必要且单独授权 | 原值或脱敏形式、必要性 |
| representative thumbnail | 默认本地 | 不发送；发送选择的缩略图；更高密度图像需新授权 | 数量、尺寸/范围、来源 Asset/Stream |
| proxy | 默认本地，不因存在自动上传 | 不发送；逐次选择特定 proxy；应用偏好允许特定类别 | 文件、范围、大小估计、是否可替代原媒体 |
| 音频片段 | 默认不发送 | 不发送；逐次选择精确范围；明确允许受控分析 | Asset/Stream、时间范围、大小估计、内容政策影响 |
| 原始媒体 | 默认不发送，最高敏感级 | 仅逐次明确选择具体文件/Stream/范围；不得用总开关静默扩大 | 文件、范围、大小、用途、保留/删除、取消限制 |
| 日志/诊断/错误摘要 | 默认仅本地且脱敏 | 用户显式 Copy/Send；逐次选择摘要或附件 | 路径脱敏、是否含意图/工程/服务错误 |

### 12.2 授权、离线与服务边界

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-118` | 依据 `OPEN-002`，第一代采用“远端生成、本地执行”：服务器只中转用户明确授权的最小必要数据与模型候选响应；Project读取/写入、计划校验/编译/应用、history、Preview和Export全部由本地引擎拥有。 |
| `AIE-REQ-119` | 第一次使用、逐次授权或应用偏好都必须保留“本次将发送什么”的可见摘要；偏好不能授权此前未列出的数据类别。 |
| `AIE-REQ-120` | 发送前摘要列出候选生成位置、数据类别、所属工程、Asset/Stream/时间范围、估算大小、接收方类别、保留/删除说明和取消限制；不得暗示远端拥有本地执行权。 |
| `AIE-REQ-121` | 用户拒绝某类数据授权时，产品说明可否仅本地完成、缩小 scope、换用文本/metadata 或返回手动编辑；不得把拒绝当作媒体错误。 |
| `AIE-REQ-122` | 授权可以撤销；撤销至少阻止未来请求和后续分段发送。对已发送数据的保留/删除按发送前说明提供可执行入口或明确外部限制。 |
| `AIE-REQ-123` | 上传期间 Cancel 先停止新的数据发送并显示 cancel requested；已发送或远端处理中数据不能谎称已撤回，迟到结果失去接受权。 |
| `AIE-REQ-124` | 离线时本地工程、手动编辑、Save、Preview、Export及已取得且仍通过当前本地校验的候选执行继续工作；没有已交付本地模型时，新AI候选生成明确显示需要网络并提供等待、修改请求或返回手动编辑。 |
| `AIE-REQ-125` | 登录/账号不是整个第一代本地工程、手动编辑、Save、Preview 或 Export 闭环前提；若远端模型或relay需要账号，只阻塞新的AI候选生成并在入口前说明。 |
| `AIE-REQ-126` | 服务不可用、限额、超时和内容政策分别显示稳定类别、影响范围与恢复动作；不得解析英文 message 决定 Retry 或授权。 |
| `AIE-REQ-127` | 数据保留、训练使用、删除窗口、地区或账号依赖无法明确说明时，不得发送该类数据；产品不能用模糊“可能改进服务”替代说明。 |
| `AIE-REQ-128` | relay、provider、本地模型或新增数据类别发生变化时不自动重用旧任务授权；新的接收方、生成路径或数据类别必须重新展示摘要并取得用户动作。 |
| `AIE-REQ-129` | AI 联网授权只覆盖当前 AI 请求所列数据；不得顺带启用云工程、协作、多端同步、远程渲染、遥测或自动日志上传。 |
| `AIE-REQ-130` | 本地缓存、候选预览和临时上传文件的清理只触及 Movix 精确拥有的派生数据，不删除用户原媒体、Project 或外部路径。 |
| `AIE-REQ-131` | 路径、媒体内容和 Project 片段在日志/诊断中遵守最小化与脱敏；用户显式查看本地路径不等于授权网络发送。 |
| `AIE-REQ-132` | relay或模型返回的计划、素材引用、命令、建议或解释均是不可信输入，不能绕过本地plan schema、scope、baseline、stale、capability、Project Asset/Stream/binding、媒体revision和事务合法性校验。 |
| `AIE-REQ-133` | 同一请求若需要分阶段扩大数据范围，必须在扩大前暂停并重新授权；不得用最初的文本授权覆盖后续媒体上传。 |
| `AIE-REQ-134` | 应用退出或标签关闭时，未开始发送的数据不再发送；已开始传输按关闭政策请求取消/放弃，并显示仍可能存在的服务端保留边界。 |
| `AIE-REQ-135` | 产品应允许用户查看本次和当前等待任务的数据授权摘要；该摘要是运行时/诊断事实，不进入 Project JSON 或 history。 |

### 12.3 AI 媒体上下文获取政策

本节依据 `OPEN-067` 锁定渐进式媒体上下文，并细化 Movix 如何从已授权媒体建立紧凑初始上下文、按需取得更精确证据。它不重复 `OPEN-002` 对本地执行、远端候选生成、数据类别发送和授权政策的决定。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-169` | `OPEN-002` 决定远端只生成候选、本地引擎完成全部工程执行及每类数据能否离开设备；`OPEN-067` 决定 Movix 如何建立紧凑初始媒体上下文并在任务需要时逐层取得更精确证据，二者不得互相替代。 |
| `AIE-REQ-170` | 原始媒体默认保留在本地；Import、Recheck、生成代表图、打开 AI 入口或提交意图都不自动授权上传完整原媒体、完整代理或更大媒体范围。 |
| `AIE-REQ-171` | P0 初始上下文必须准确标明发起 Project/tab identity、Asset identity、Stream identity、expected media baseline/current revision、时间范围、duration、流类型及已确认 binding；显示名、文件名或相似画面不能替代这些身份。 |
| `AIE-REQ-172` | 上下文中的时间点和范围必须使用对应领域的准确时间语义：媒体证据使用明确 Stream 的 source presentation time，节目定位使用当前 Sequence 的精确时间；不得以 float 秒、contact sheet 图片序号、像素位置或模型猜测代替。 |
| `AIE-REQ-173` | 只有用户已授权且Media admission当前允许消费的 Asset/Stream/范围可以进入上下文；offline、changed、unsupported、unbound、binding mismatch或decode failure仍按既有Media/Preview边界阻塞，AI不能借“分析”绕过。unverified本身不阻塞，但必须有fresh完整证据并持续标识。 |
| `AIE-REQ-174` | P0 在本地为已授权视频 Stream 生成有界初始视觉上下文，最低包括首个实际可显示帧、尾部最后一个实际可显示帧和有界时间采样的代表帧；audio-only、无可解码画面或媒体受阻时使用诚实状态，不伪造视频证据。 |
| `AIE-REQ-175` | 用户应能通过 contact sheet 或等价摘要理解初始视觉上下文包含哪些 Asset/Stream、时间点、画面数量和受阻项；若这些图像将离开设备，发送前摘要仍须服从 `OPEN-002` 和第 12.2 节授权。 |
| `AIE-REQ-176` | 首个实际可显示帧、尾部最后一个实际可显示帧和有限采样只能证明这些取样点的内容，不能被描述为“已经看完”“完整理解”或足以覆盖整个长视频；候选解释必须披露上下文覆盖限制。 |
| `AIE-REQ-177` | 编码层关键帧/I-frame 是解码与编码结构概念，不等于语义代表帧；产品不得把 I-frame 列表直接标为镜头摘要、精彩片段或内容代表证据。 |
| `AIE-REQ-178` | representative frame、R1b Media representative thumbnail、R1c Timeline filmstrip 和 R1d Source Monitor 准确帧是四个不同产品概念：它们分别服务 AI 上下文取样、Asset 稳定识别、Clip source mapping 识别和用户精确源观察，不能互相冒充。 |
| `AIE-REQ-179` | 初始上下文在本地生成并保持紧凑；其中 metadata、代表帧或其他类别只有在 `OPEN-002` 的对应类别授权摘要经用户动作确认后才能发送到云端，本地生成不等于已授权发送。 |
| `AIE-REQ-180` | 当初始上下文不足时，AI 可以在原授权 scope 内请求指定准确 source presentation time 附近的帧；产品向用户显示请求目标、必要性、精度和将取得/发送的数据。 |
| `AIE-REQ-181` | AI 也可以请求指定短时间范围的低码率代理片段或等价有界上下文；请求不是上传完整 proxy 或完整原媒体的许可，范围、预计体积和是否含音频必须分别可见。 |
| `AIE-REQ-182` | 每次初始取样或按需扩展请求都必须绑定原标签、Asset、Stream、media revision/baseline、准确时间点或范围、用途和当前授权；相同路径、相同 ID 或相似画面不足以证明结果可复用。 |
| `AIE-REQ-183` | 按需扩展若跨越已授权的数据类别、Asset、Stream、时间范围或精度，必须在取得或发送前暂停，展示新增内容摘要并取得新的用户动作；不得自动扩张原授权 scope。 |
| `AIE-REQ-184` | 即使用户允许远端模型生成候选，一次意图文本、metadata或图片授权也不授权proxy、音频、原媒体、完整路径、日志或诊断；每个新增类别继续按第12.1节独立处理，授权永不授予远端Project执行权。 |
| `AIE-REQ-185` | 用户拒绝扩大授权后，产品停止该新增数据的取得/发送，并允许 AI 使用已有上下文继续但明确能力受限、请求用户调整任务，或诚实结束任务；不得把拒绝伪装成媒体损坏或继续静默发送。 |
| `AIE-REQ-186` | 粗略代表帧、thumbnail 和 contact sheet 只支持素材理解、检索和粗略节目规划；它们不能单独证明准确 source range、帧边界、动作发生时刻或专业 edit point。 |
| `AIE-REQ-187` | AI 给出粗略切点后，在候选形成精确 edit point 前，Movix 必须在目标时间附近重新取得与当前 Stream/revision 匹配的准确媒体证据并校验；不得直接把 contact sheet 图片位置、采样序号、thumbnail 时间或 AI 猜测提交为精确切点。 |
| `AIE-REQ-188` | 精确切点最终仍服从 R1c 的 Clip source mapping、Sequence edit rate、source range、track/link/lock 与失败原子性，以及 R1d 的准确 Source frame/source presentation time 语义；AI 证据不能建立平行时间真相。 |
| `AIE-REQ-189` | media revision/baseline、binding、确认 Stream、授权类别或授权范围发生不兼容变化时，相关代表帧、contact sheet、临时代理、分析结果、扩展请求和候选都必须 stale；旧派生结果不得继续证明当前媒体。 |
| `AIE-REQ-190` | 迟到的抽帧、代理或分析结果只有在仍能证明属于原标签、Asset、Stream、media revision、时间请求和任务时才可显示；否则丢弃，不得写入新标签、新 Asset revision 或已失效任务。 |
| `AIE-REQ-191` | 代表帧、contact sheet、临时代理、分析结果和获取进度属于可重建状态，不进入 Project、Project history 或 dirty，也不能成为候选合法性的唯一不可复核来源。 |
| `AIE-REQ-192` | 清理只可删除 Movix 精确拥有且可重建的派生上下文；不得按宽泛目录、文件名或旧缓存记录删除原媒体、Project、用户 proxy 或其他外部文件。清理成功或失败都不修改 Project/history/dirty。 |
| `AIE-REQ-193` | R1b Media继续拥有Asset/Stream identity、确认binding、expected baseline/current observation、offline/changed/unverified和派生缓存失效边界；AI Editing不通过上下文分析建立baseline、重选Stream或改变revision预期。 |
| `AIE-REQ-194` | R1c Timeline 继续拥有 Clip source mapping、Sequence 精确时间与最终 edit point；AI 只提供有证据的候选时间建议，不能用视觉摘要建立新的 Timeline 时间单位。 |
| `AIE-REQ-195` | R1d Source/Program Monitoring 继续拥有用户可观察的准确帧、source presentation time、Program time 和逐帧语义；AI 上下文帧不自动成为 Source Monitor 当前帧或 Program Preview。 |
| `AIE-REQ-196` | AI Editing 只拥有“任务需要什么上下文、用户如何看见并授权、何时按需扩展、证据何时 stale、候选如何引用证据”的产品要求；本文不选择 scene detector、抽帧算法、采样间隔、embedding 模型、缓存格式、工具调用协议或 provider API。 |
| `AIE-REQ-197` | 无论候选由远端模型还是未来本地模型生成，`AIE-REQ-171`–`AIE-REQ-196` 的身份、revision、准确时间、scope、stale、派生状态和精确切点证据要求均成立；生成位置不是降低本地专业校验的例外。 |

### 12.4 P0 不要求完成的媒体上下文优化

以下能力可以在 P0 最小闭环之后增量交付，不是 `OPEN-067` 的 P0 完成条件，也不得在未交付时显示虚假成功或声称 AI 已经理解相应内容：

- 语义镜头检测、“精彩片段”识别和自适应重要性采样；
- OCR、视觉 embedding 和向量检索；
- 完整转写、说话人识别和音频事件分析；
- GPU 批处理；
- 跨工程分析缓存；
- 增量分析和高级缓存复用；
- 自动媒体上下文预算器；
- 针对不同模型/provider 的 token、价格和传输优化；
- 自动决定上传原媒体或大范围媒体。

若后续讨论 token 或成本，只能把降低上下文体积、传输量、处理成本和延迟作为产品目标，不承诺特定 provider 的精确 token 节省比例，也不以优化为由放宽授权、准确时间或 stale 要求。

### 12.5 Desktop Gradient 与 AI Reserved Shell

`REVIEW-DESIGN-DESKTOP-GRADIENT-AI-SHELL-007B-ACCEPT = Accepted` 正式接受
007B、007B1、007B2 的设计登记。本登记只增加当前 Desktop 的可观察产品边界，
不授权代码、测试、AI composition、provider、网络或 Project schema。
`REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted` 又正式接受
007C 的 gradient 子集实现；当前 consumer 为 Welcome New/Open、Chrome 静态 16px
mark、`CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START`。
2026-11-17 的助手按需呈现取代了该登记的 reserved shell 与 `36px` rail 当前规范；
007B/007B1/007B2 的登记身份保留，`AIE-REQ-198` 的当前产品行为以本表为准。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-198` | Desktop 助手按需呈现（2026-11-17 取代原右侧 AI reserved shell / `36px` rail）：默认不为助手占用编辑区空间，只在左侧素材/功能库左下角保留一个可发现的助手入口；激活后呈现属于当前 Workspace 的非模态浮窗（可拖动、可调整大小、有合理最小尺寸，顶部显示身份、切换为侧边栏与收起），并可切换为主工作区最左侧、位于素材/功能库左侧的全高侧边栏（分隔条可调整宽度并保留编辑区最小空间）。窄窗口无法在保留 Program/Inspector/Timeline 最小空间的同时容纳侧边栏时，同一助手以浮窗呈现。浮窗关闭只收起助手，不退出 Workspace、不丢弃草稿；所有呈现复用同一内容实例，草稿与可见状态保持；Workspace 关闭与标签切换不留下孤立窗口或其他标签内容。AI 执行尚未接入：允许草稿输入和只写入草稿的创作建议，不得写入 Project/history/dirty/revision。**勘误（2026-11-19）**：自 2026-11-18 的 P1 对话基础设施起，“发送保持禁用”已被取代——配置齐备时 Send 会经用户授权向所配置服务商发送对话（并在 2026-11-19 起可附带只读素材元数据，见 §12.7）；当时仍没有工具执行、自动剪辑或 Candidate Edit Plan，也不得出现 provider 执行状态以外的技能/模式/自动剪辑入口。呈现模式、侧边栏宽度与草稿只属于当前会话，不新增持久化 schema；静态文案沿用唯一 Qt i18n 路径，图标与颜色沿用既有 owner。真实 AI 编辑 workflow 将来在该助手边界内接入，不恢复 reserved shell / `36px` rail 路线。 |

### 12.6 视频剪辑 Agent 与检索证据

Movix的AI-first专业NLE路线包含视频剪辑垂直agent：围绕明确编辑目标，在授权范围内查询工程、检索素材、按需取得证据、形成并校验可编辑候选，交由用户审阅后应用。RAG是为任务补充相关上下文的能力，不等同于向量数据库，也不要求多agent。以下要求延续`OPEN-061`的受控编辑族和`OPEN-067`的渐进上下文，不改变Accept/Reject/Partial Accept、单一Project真相或既有任务生命周期。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-199` | Agent应能在已授权scope与已交付工具能力内按需补查工程和媒体证据，再形成首稿或局部修改候选；证据不足、工具不支持或任务失败时须说明未完成部分，不能用文本计划冒充已执行剪辑。正式工程只在用户接受后经既有合法编辑事务改变；未接受工作不影响Program/Save/Export。 |
| `AIE-REQ-200` | 接入素材检索时，每个命中必须能定位到明确Asset/Stream、媒体revision和source时间点/范围，展示匹配依据及覆盖限制；如关联当前Timeline，另按当前Clip mapping定位节目时间。同源多个Clip不能混为一个工程对象，相似度分数不能证明身份、准确切点或授权。 |
| `AIE-REQ-201` | 检索和上下文应按任务选择已交付证据：元数据/工程结构与有界画面用于概览，已交付的转写/语音区间用于语言内容，动作或声画关系需要时按§12.3补取连续画面、音频或短片段。完整原媒体上传不是默认前提；稀疏帧、GOP/I-frame列表或模型已接收视频均不能声称完整覆盖。粗略命中形成精确编辑候选前必须执行`AIE-REQ-186`–`AIE-REQ-188`补证与校验。 |
| `AIE-REQ-202` | 接入转写、OCR、镜头检测或embedding等派生索引时，须保留来源范围、媒体revision及分析模型/算法与生成条件的版本依据；索引可清理重建，不进入Project/history/dirty。媒体变化后旧命中不能作为当前证据；无有效命中或分析失败时诚实报告，不以相似旧结果替代。 |
| `AIE-REQ-203` | Agent上下文必须区分当前工程事实、派生媒体索引、用户偏好与本次任务状态。工程事实从当前Project取得，检索内容及媒体内的文字不产生工具权限；相似素材或缓存命中不继承另一标签/任务的接受或发送授权。长期用户记忆、跨工程检索和跨重启任务恢复须另行明确范围与生命周期，不由RAG或框架能力自动开启。 |
| `AIE-REQ-204` | AI准确取样沿用[Media §11.5](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md#115-共享媒体取样与证据复用)的身份、时间与失效规则。复用filmstrip/代表图样本前须重新证明本任务范围、清晰度与时间要求以及授权均满足；UI图片存在不等于AI已看过或允许发送。未来AI工具只能消费已有明确owner的查询/取样/校验/编辑能力，不建立平行工程、时间或媒体真相。 |

本阶段以真实filmstrip消费者推动共享取样要求落地，尚不交付AI运行时、检索入口或语义分析。后续AI首个闭环仍为`E2E-007`硬切首稿与`E2E-011`局部修改；上述条款在相应能力接入时验收，不把§12.4的转写、OCR、embedding或镜头检测升级为filmstrip或P0的前置条件。具体模型/provider、agent框架、工具协议、向量数据库、检索排序、长期记忆与磁盘缓存设计仍待对应Architecture/Contract决定；不为未交付消费者提前公开占位API。

| 场景 | 操作 | 通过条件 |
| --- | --- | --- |
| `AIE-SC-042` 检索到剪辑候选 | 在授权素材中请求包含某主题或画面的硬切首稿；检索候选范围并按需补取证据，审阅后接受 | 命中可追溯、取样覆盖可见；准确切点经补证校验；接受前Project不变，接受后一次事务形成可继续编辑结果，Undo/Redo/Save-Reopen正确；未交付分析不得冒充已运行 |
| `AIE-SC-043` 索引过期与重建 | 对已索引素材执行Replace或Stream重选，再检索；清理索引后重试 | 旧revision命中不能证明新媒体；重新准入和分析后才能消费；清理/失败不改工程，不丢用户原媒体 |
| `AIE-SC-044` 复用不继承授权 | 本地已有filmstrip图片；AI仅获metadata授权，随后请求图片或音频；用户拒绝扩大范围 | 仍按§12.2–§12.3展示新增类别和范围并取得授权；拒绝后无新增发送，既有本地filmstrip继续可用，任务说明受限结果 |
| `AIE-SC-045` 工程事实与任务记忆 | 候选生成后手动修改工程或切标签，再要求agent继续；关闭并重启 | 当前Project与scope重新校验，旧候选按既有stale规则拒绝；另一标签无接受权，重启不恢复未接受任务；聊天、索引或框架checkpoint不能覆盖当前工程 |

### 12.7 P1 已实现：只读素材上下文授权

本节记录 2026-11-19 已实现的只读素材上下文用户行为；它落在 `OPEN-067` 的渐进上下文与 `OPEN-002` 的数据授权底线内，不新增 Candidate Edit Plan、媒体上传或任何工程写入。该增量只交付元数据上下文：`AIE-REQ-174` 的代表帧视觉上下文由后续增量在 §12.8 交付，元数据授权本身不构成图像发送授权。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-205` | 助手提供三档只读素材范围：“不附带素材”（默认）、“素材面板当前选中”、“当前工程全部素材”。“当前选中”只指本标签素材面板中的选择，不包含 Timeline Clip 选择、播放头或视口推断；切换标签、切换工程或关闭标签不会把范围带过去。 |
| `AIE-REQ-206` | 发送前始终可见简洁摘要：本次附带的素材数量与范围来源、将发送的字段类别、信息将发送给当前配置的服务商、以及不发送媒体文件、缩略图、音频或视频。用户选择范围并点击 Send 即构成该次请求的授权，不要求逐条消息重复确认。小窗口下完整摘要仍必须可达（可滚动），且草稿、Send/Stop/Retry 与回复查看入口不能被挤出可用区域。 |
| `AIE-REQ-207` | Send 时把授权范围内的素材事实冻结为请求快照；请求运行期间改变素材选择、工程或标签不得扩大或替换该快照。Retry 只能复用失败请求的原授权快照；重新选择素材或使用当前工程数据属于新请求。只要存在可重试的失败请求，Retry 动作前必须说明原请求的素材范围、数量、字段与目标服务商，并与新 Send 的当前范围分开呈现；不得用当前范围摘要解释旧请求，也不得静默改为使用当前素材。上下文只用于当前会话，不进入 Project、history、dirty 或任何持久文档。 |
| `AIE-REQ-208` | 素材元数据只能随其所属授权出现在模型上下文中：撤销范围、改为“不附带素材”或改变授权素材集合后，后续请求不得通过对话历史再次发送旧素材元数据（包括由这些元数据生成的可见回复）。仅清空界面摘要不算完成该要求；同一次授权下的后续对话可以继续携带该授权内容。 |
| `AIE-REQ-209` | 大量素材必须有明确、可理解的请求预算；超限时显示附带数量或体积、说明“缩小范围”的入口并拒绝发送，不得静默截断素材列表或备注，也不得因构建上下文冻结 GUI。字符预算以实际发送的上下文文本计量（检查与发送使用同一序列化），素材数与字符数是独立上限，任一先到即拒绝；不得用另一表示的较小长度绕过。设置请求预算不构成对特定服务商 token、价格或传输量的承诺。 |
| `AIE-REQ-210` | 仅有元数据时，助手可以给出顺序、总时长、逐素材时长分配和条件性截取建议，但不得声称观看、听过或识别了素材内容，也不得把建议称为已校验或可执行的剪辑计划；建议中的时间范围必须落在已给出的真实时长内，并区分已核实技术事实、用户提供的信息与尚需确认的假设。 |

### 12.8 P1 已实现：授权代表帧分析

本节记录 2026-11-20 已实现的代表帧分析用户行为，交付 `AIE-REQ-174`（首帧/尾帧/有界采样）与 `AIE-REQ-175`（发送前图像授权摘要）的第一版可观察结果。稳定格式、预算与失效不变量由 [AI 授权代表帧分析契约](../ai/AI_VISUAL_ASSET_ANALYSIS_V0_1.md) 拥有。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-211` | 助手提供独立、明确的“分析画面”操作。选择素材、选择授权范围、打开分析审阅都不构成图像上传授权；只有审阅后显式确认才冻结授权、开始本地抽帧并发送。普通 Send 永不自动上传图像。 |
| `AIE-REQ-212` | 确认前必须可审阅：参与分析的素材数量与被排除素材及原因、代表帧数量与每素材抽样策略/抽样源时间、将发送的图像尺寸与格式、将发送的文本字段、接收服务商与图像模型，以及“本请求会上传低分辨率画面”。既有“不上传媒体”的说明只能用于元数据聊天，不得用于本请求；界面不得声称删除本地副本能撤回已发送内容。 |
| `AIE-REQ-213` | 图像模型是 AI 设置中的显式选择：当前聊天模型不支持视觉时明确提示选择支持图像输入的模型，不自动切换模型、服务商或 endpoint。只有官方文档核实的视觉路径才作为可用路径；不按模型名称推断能力，也不假定 OpenAI-compatible endpoint 一定支持图像。 |
| `AIE-REQ-214` | 代表帧由本地媒体能力解码：优先少量、低分辨率、保持宽高比，支持首帧与尾部可用帧。原素材 ID、Stream ID、精确源时间与观察身份必须可追溯；不得把代理帧号当原素材帧号，也不得改变既有 Preview/Export 的媒体来源规则。派生图像与缓存可删除、可重建，不进入工程真相。 |
| `AIE-REQ-215` | 分析结果逐素材展示：画面描述、可用于选材的标签、建议源时间范围、逐帧依据（帧标识 + 精确源时间 + 可见内容）、覆盖限制、不确定项与不支持项。代表帧只证明采样时刻；不得声称观看整段视频或听到声音，不得据稀疏静帧确认完整动作、对白或准确事件边界，评分/置信度不得当作可靠概率。 |
| `AIE-REQ-216` | 分析不改工程，也不生成候选。把分析用于 Rough cut 需要用户另行显式生成；候选审阅必须显示本次分析来源与逐段画面依据（含“该区间没有采样帧”的诚实状态），缺少有效分析时明确说明仅依据元数据。候选使用的源范围仍须通过既有帧对齐、边界与本地校验。 |
| `AIE-REQ-217` | 分析结果只保留当前会话：不进入 Project、history、dirty、revision、Recovery、布局偏好或跨重启缓存；绑定标签/会话/运行时、素材与流观察身份及抽样策略。素材或流变化后分析不可用并可显式重新分析；取消或关闭标签立即撤销接受权，迟到响应不复活结果或候选。图像、分析文本与旧回复不得通过对话历史绕过撤销授权。 |
| `AIE-REQ-218` | 请求预算以实际发送载荷计量（图像数量、编码字节与清单文本），超限在发送前明确拒绝并要求缩小范围，不静默漏素材、不截断已授权批次、不提高预算。码率、文件大小与视觉 token 不是同一概念；模型未返回 usage 时不伪造计费。 |
| `AIE-REQ-219` | 模型返回的身份、时间与描述一律不可信：只允许本次授权素材与本次实际发送的帧，证据精确源时间由应用铸造，区间必须精确、合法、帧对齐且在素材边界内；未知字段、非法类型、越界、超预算或部分覆盖（遗漏已授权素材/帧）整份拒绝，不猜修、不静默截断。素材名、备注、画面文字与模型输出不得覆盖应用指令或扩大授权。 |

### 12.9 P1 已实现：非空时间线增量剪辑候选

本节记录 2026-11-22 已实现的第一批增量剪辑用户行为，交付 `AIE-REQ-019`/`AIE-REQ-020`/`AIE-REQ-021` 的一个明确子集（其他 action family 仍不支持）。稳定格式、授权字段与拒绝矩阵由 [AI Candidate Edit Plan 契约 §9](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#9-非空时间线增量编辑候选2026-11-22-交付) 拥有。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-220` | 助手提供与粗剪并列的独立增量剪辑入口。普通 Send 仍是只读建议；只有该显式入口会携带时间线授权上下文并生成候选。空时间线使用粗剪入口，非空时间线使用增量入口，两者互不冒充。 |
| `AIE-REQ-221` | 增量请求授权当前 Project/Sequence/Timeline 身份、编辑版本、Track/Clip 结构与（用户选择时）素材元数据或已分析代表帧；播放头、视口与 UI 状态不作为剪辑依据，时间线选择不构成隐式授权。 |
| `AIE-REQ-222` | 第一批支持的操作仅限：删除指定 Clip、删除指定 Clip 的指定时间范围、裁剪 Clip 开头或结尾、保留指定 Clip 并删除未选中的候选 Clip、把 Clip 移到同一 Media 轨的明确位置、以及在命名轨道上显式闭合空隙。模型无法安全表达时返回结构化不支持，不猜测。 |
| `AIE-REQ-223` | 候选审阅逐项显示：将修改哪些 Clip、每项操作的 source/record 前后精确区间、操作前后轨道时长、是否产生或闭合空隙、音视频是否仍绑定、锁轨或不支持项、生成依据（含已授权代表帧）与不确定项；没有有效分析时明确说明未观看素材。 |
| `AIE-REQ-224` | 预览与 Apply 使用同一批本地展开操作；预览在隔离副本中进行并持续标记“候选预览”，期间不改变 Project/history/dirty/revision/selection/playhead。Apply 由唯一 Command Router 在一次事务内提交，一次 Undo 撤销整批、一次 Redo 恢复同一结果；失败零副作用。 |
| `AIE-REQ-225` | 目标 Clip 被删除/移动/分割、轨道被锁定、编辑版本变化、目标 Sequence 切换、操作产生非法重叠或依赖不闭合时，候选标为 stale 或结构化拒绝，并给出重新生成、重新审阅或返回工程的恢复动作；不自动合并冲突、不自动改目标、不偷偷删除其他内容。 |
| `AIE-REQ-227` | 增量请求发送前必须在同一授权说明区可见地说明：当前时间线的可编辑轨数与 Clip 数、实际发送的字段、服务商与 endpoint，以及普通 Send、粗剪和增量候选都不上传媒体文件/缩略图/音视频。未附带素材时不得让用户误认为显式入口也只发送消息；不使用逐次强制弹窗，普通 Send 仍只读。 |
| `AIE-REQ-226` | 第一批不支持：整条时间线重排、多轨复杂重混、跨轨/跨 Sequence 操作、转场/特效/字幕/配乐/音量/速度/画布修改、自动补素材、自由文本直接执行、Partial Accept、多候选并行与自动导出。关闭空隙只移动显式命名轨道的 Clips，其他内容轨不移动并在审阅中逐条列出。 |

### 12.10 P1 已实现：助手剪辑模式与受控任务编排

本节记录 2026-11-23 已实现的“一句话启动现有闭环”用户行为：用户不必依次点击分析画面、粗剪与预览，而是通过一个显式的剪辑模式与一次审阅启动它们。步骤顺序、冻结输入、阶段与恢复语义由 [AI Candidate Edit Plan 契约 §10](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#10-助手剪辑模式与受控任务编排2026-11-23-交付) 拥有；图像授权细节仍由 [AI 授权代表帧分析契约](../ai/AI_VISUAL_ASSET_ANALYSIS_V0_1.md) 拥有。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-228` | 助手输入区提供清楚可见的“聊天 / 剪辑”模式。聊天模式下的发送仍只读；剪辑模式下的发送不发送消息，而是先打开一个剪辑任务审阅。模式不通过关键词匹配切换，模型自由文本也不构成执行指令。 |
| `AIE-REQ-229` | 剪辑任务的审阅在同一次展示中给出：目标 Sequence 与目标轨、授权素材数量与名称、素材读取范围、目标长度、音频策略、生成依据，以及实际会发送的请求文本。信息不足时以“由助手决定”等显式默认值呈现并可修改，不连续追问无关参数，也不隐含用户未做的决定。 |
| `AIE-REQ-230` | 首版剪辑任务只编排“授权素材 → 可选画面分析 → 顺序硬切候选 → 审阅/隔离预览 → Apply”；不包含转场、字幕、配乐、变速、特效或自动导出。生成成功不等于已应用：Apply 之前工程、历史、dirty、revision 与播放头全部不变。 |
| `AIE-REQ-231` | 首版仍要求目标 Sequence 为空。非空时在发送剪辑请求之前明确阻止并说明原因，并提供显式转到已有增量剪辑入口的动作；不得自动清空、覆盖或替换时间线，也不得仅因非空就悄悄改成另一种候选。 |
| `AIE-REQ-232` | 文本/元数据与代表帧是不同授权类别：进入剪辑模式与选择素材都不授权上传图像。需要画面时复用既有审阅，说明素材、帧数与源时间、图像模型、服务商、上传内容与覆盖限制；一次确认后同一授权范围内的既定步骤连续执行，不为同一内容重复弹窗。增加素材、帧、区间或改变发送目标必须重新取得授权。 |
| `AIE-REQ-233` | 没有有效画面分析时必须显式区分“授权分析后生成”与“用户明确选择仅按元数据生成”；后者持续标注没有内容依据。不静默降级、不上传整段视频/音频/路径/诊断/凭据，也不提高既有抽样与预算上限。 |
| `AIE-REQ-234` | 界面按真实阶段区分等待授权/审阅、抽帧分析、生成候选、候选就绪、预览、已应用、失败、取消、stale 与“发送目标已改变”，不伪造百分比。分析取消或失败后不得继续生成候选；分析成功而生成失败时保留该分析；重试只重复失败阶段的冻结请求，重新开始才从当前状态重新冻结；请求无法启动时进入可恢复的 typed 失败，不停留在“生成中”。 |
| `AIE-REQ-235` | 任务始终绑定原标签会话、目标 Sequence、授权素材、用户意图、必要的工程版本与**发送目标**（服务商、endpoint、文本模型与图像模型；只保存非密事实）。请求期间改变素材选择不改变冻结输入；改变发送目标必须在确认、真正发送与重试时被识别并停止旧任务，要求重新审阅，不把已确认的素材、帧、文本或分析发送到新目标；工程版本变化遵循既有候选 stale 规则，不做自动 rebase。用户关闭助手（header ✕ 或浮窗关闭）撤销正在推进的步骤与迟到结果，仅隐藏标签或搬移呈现不撤销；切换或关闭标签后结果不串到其他标签，迟到结果不复活。 |
| `AIE-REQ-236` | 剪辑任务成功应用后仍只是普通工程内容：一次事务、一次 Undo 整批撤销、一次 Redo 恢复同一结果。助手在该状态下只能说“正在生成可预览候选”或“已应用”，不得在 Apply 之前声称已经剪好或写入工程；也不建设通用 Agent 循环、任意工具注册表或自动重试循环。 |

### 12.11 P1 已实现：AI 生成并应用 Timeline Clip（2026-11-24）

本节记录“确认后自动生成并应用到 Timeline”的用户结果：剪辑模式的确认按钮同时授权生成与写入，用户不需要先进入候选预览、再单独点击 Apply。编排与失效语义由 [AI Candidate Edit Plan 契约 §11](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#11-确认后自动生成并应用到-timeline2026-11-24-交付) 拥有；§12.10 的审阅、授权与冻结规则继续适用。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-237` | 剪辑模式的主操作是“生成并应用”。一次确认即同时授权：发送已披露的请求、运行已披露的可选代表帧分析、把本地校验通过的候选通过唯一编辑事务写入当前工程。确认说明必须逐项列出目标 Sequence、目标轨、授权素材与数量、是否上传低分辨率代表帧、目标时长、音频策略、实际发送的服务商/endpoint/文本模型/图像模型，并写明“将写入当前工程”“失败时不修改工程”“完成后一次 Undo 撤销整批”。 |
| `AIE-REQ-238` | 用户在确认后不再需要任何第二次点击（预览或 Apply）才能看到结果。成功时 Timeline 直接出现真实 Clip，并显示生成/变更的 Clip 数量、目标轨道、总时长、音频策略与“已写入 Timeline，可使用一次 Undo 撤销”。候选详情可作为可选只读信息入口保留，但不得成为写入前提。 |
| `AIE-REQ-239` | 执行期间只显示真实阶段：正在分析代表帧、正在生成剪辑计划、正在写入 Timeline。成功为一次事务、一个 history entry（`AI rough cut` 或 `AI timeline edit`）、一次 Undo 撤销整批、一次 Redo 恢复同一结果。 |
| `AIE-REQ-240` | 目标 Sequence 为空时使用顺序粗剪候选；已经包含内容时使用既有增量剪辑路径，只做受支持的结构修改，不清空、不覆盖、不自动重排整条时间线；超出支持范围时明确拒绝并给出原因，绝不静默改成另一种候选或清空用户内容。 |
| `AIE-REQ-241` | 预览与提交使用同一批确定性 editing operations，由现有 `build_edit_candidate` 与唯一编辑事务产出；不新增第二个 Project writer、第二个 Preview 引擎或第二套候选解析器，模型永不直接调用 Project/Timeline API、Shell 或任意工具。 |
| `AIE-REQ-242` | 失败保持零副作用：provider 失败、本地解析/校验失败、自动应用失败与取消都不得改变 Project、history、dirty、revision 或 redo 分支；失败显示 typed 阶段与原因。provider 与解析失败允许 Retry（同一冻结请求）或重新开始；应用失败与 stale 只能重新开始。 |
| `AIE-REQ-243` | 工程、Timeline、编辑版本、素材授权或发送目标变化时任务进入 `STALE`/`TARGET_CHANGED`：不自动 rebase，不把旧授权内容发送到新 endpoint 或模型，迟到的候选不写入。用户 Stop、关闭助手后撤销推进资格并丢弃迟到结果；助手属于各自标签，任务的结果不会写入其他标签的工程。**取消、关闭、任务替换、目标变化或标签失效只要发生在写入提交之前（包括提交自身最后一次事件处理期间），都不得写入**，且被撤回的写入不改变 Project/history/dirty/revision/redo 分支。 |


### 12.12 P1 已实现：长视频分块粗筛 → 候选窗口细看 → 生成并应用（2026-11-25）

- 用户在 Edit 模式审阅中可显式勾选“分块扫描长视频”。审阅一次说明授权素材与源时间范围、文本/图像接收服务商与 endpoint/模型、将分批上传低分辨率画面、系统可在预算内自选细看窗口、最大图片/请求/字节与估算口径、生成后写入 Timeline 且一次 Undo 可撤销，以及 Stop 不保证远端停止计算或计费。图片/请求/字节是硬限制；token/金额只作估算。
- 系统按授权时长与预算把长素材划分为有界时间块，每块至少有一个精确时间样本；连续画面也获得真实时间覆盖。粗筛只返回有界候选窗口与不确定性，不把画面变化等同于击杀、团战或精彩程度。应用再对优先窗口自动加密查看、跳过已发送帧，并把全部已验证证据与覆盖限制交给既有候选生成链路。
- 真实进度显示已检查块/总块与已用图片/预算。成功批次在同一冻结任务内复用，Retry 不重新上传成功批次，也不读取当前选择或新配置。抽帧、provider、解析、预算停止和证据不足是不同失败；覆盖账本明确列出未检查和失败区间，预算不足时报告限制而不声称看完素材。
- 粗筛/细看/生成/写入期间 Project、history、dirty、revision 与 redo 分支不变；最终写入仍为唯一命令、唯一事务、一次 Undo/Redo。迟到结果、取消、关闭助手、切标签、任务替换、工程依赖事实变化和服务目标变化都不得推进或写入；**后台媒体校验（`FULL_SCAN_PENDING` → `FULL_SCAN_READY` 等证据等级提交）不使已确认任务与候选失效**，自动 Apply 照原流程写入。空 Sequence 直接生成新片段；非空 Sequence 保持既有增量编辑语义，不清空或覆盖。不承诺发现所有精彩事件，也不为凑目标时长填充未检查区间。
- 返修补充：系统只在图片已编码且请求真正发出后计量图片、请求和字节；provider 失败、非法答案和 Retry 都消耗预算，发送前解码失败不算上传。最终片段必须落在已细看且得到支持的窗口内；越界候选在写入前被本地拒绝。模型说“没有亮点”或只支持更小窗口时，系统不重复检查、不报预算耗尽，也不会把被否定的粗筛亮点恢复为剪辑依据。


### 12.13 P1 已实现：Chat 编辑命令直接执行（Direct edit，2026-11-26）

- 助手在既有 `聊天 / 剪辑` 之外新增显式 `直接剪辑` 模式：聊天仍只读，剪辑仍是“一次审阅启动任务”，直接剪辑的 Send 就是一条自然语言编辑指令（“删掉前 3 秒”“把第二段缩短到 5 秒”“给所有对白降音量”）。模型只返回严格闭合的结构化命令，Movix 本地完成身份、权限、时间、锁轨、媒体与当前工程事实校验，校验通过后立即经唯一编辑事务写入。命令格式与 owner 见 [AI Candidate Edit Plan §13](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#13-chat-编辑命令direct-edit2026-11-26-交付)。
- 发送前持续可见的披露说明本次会读取的 Timeline 事实（轨道数、Clip 数、当前选择、播放头）、不上传媒体/缩略图/音频/其他标签、实际服务商/endpoint/文本模型，以及“最多写入一次可撤销编辑事务、拒绝或失败时不写入”。
- “当前选中”“主选片段”“播放头”只由本地冻结的选择与播放头解析；无法唯一解析时整条拒绝并给出可恢复提示，不由模型猜测，也不把自然语言直接拼成命令。关键帧时间另可用本地冻结的 `@clip_start`/`@clip_end`（该 Clip 内最后一个帧对齐瞬时），由 Movix 换算到 Clip-local 域。
- 新增对象身份（split 产生的后半段、duplicate 的副本、effect/keyframe/cue/transition/Media 轨）由 Movix 在解析时一次铸造并冻结，预览、写入前复核与提交使用同一批身份；模型只能引用已存在的 id 或闭合 token。
- 一条消息最多一个事务：成功后显示实际执行的操作摘要、history 名称（`AI chat edit`）与 Undo 可用状态；一次 Undo 撤销整批、一次 Redo 恢复同一结果。失败、取消、关闭助手、切标签、工程事实变化或迟到答复均零副作用。
- 操作摘要逐条经既有 Qt 翻译目录显示（中文摘要与英文原文回退，技术 kind、对象 ID 与用户/模型提供的名称保持原值）：跨轨移动明确显示源轨→目标轨与目标记录时间，“本消息修改的轨道”同时列出源轨与目标轨；同轨移动仍显示本轨与目标时间，摘要目标必须与最终 Timeline 结果一致。
- 新增转场不只是声明范围合法：写入前必须由既有转场 admission owner 对同一已确认 Stream、fresh 媒体事实、当前 source mapping 与所需 handle 极值帧完成真实解码证明；声明范围合法但 decode 失败、媒体 changed/offline、证明期间取消/切标签/工程或媒体变化都整条拒绝、零写入，不会出现“先写入、再由 Preview 报错”的状态。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-244` | 直接剪辑是显式模式而不是关键词：普通聊天文本永不解析为命令，命令文本也永不作为聊天回复展示为“已完成”。模式切换本身不扩大素材、时间线或上传授权。 |
| `AIE-REQ-245` | 命令必须是闭合格式（schema、请求身份、目标 Project/Sequence/Timeline 与编辑版本、有序操作、assumptions、unsupported）。未知/缺字段、类型错误、伪造身份或版本、未授权或锁定对象、越界或未对齐时间、冲突或重复操作、无法唯一解析的引用、超出支持范围一律整批拒绝，不猜修、不截断、不部分应用。 |
| `AIE-REQ-246` | 模型不得提供 `ProjectEditOperation`、任意 Python 表达式、Qt/PyAV 对象，也不得调用工具或脚本；每条命令由本地确定性展开为现有 editing operations，并先经隔离的 `build_edit_candidate` 校验，再经唯一 `WorkspaceCommandRouter`/editing transaction 提交。 |
| `AIE-REQ-247` | 可直接执行（均为既有 `movix.editing` 能力，一条消息一个事务）：Clip 删除/区间删除/头尾裁剪/切开/复制接续/同轨或跨 Media 轨移动/闭合空隙、音量/静音/淡入淡出、不透明度/混合/Transform/速度、effect 栈新增（文档默认参数）、Transform/不透明度等关键帧、基础校色与本地库创意 LUT、居中 Cross Dissolve、既有 Caption 轨的 cue、Media 轨新增/移除/重排/重命名、轨锁定/静音/solo 与以锁定轨身份释放自己的锁（不改内容；请求该轨已有状态整条拒绝）。需要字体或资源身份（Title/Lower Third/动态贴纸、新 Caption 轨）、Effect 参数与 mask、关键帧修改与删除、marker、输入颜色解释、多轨放置与主轨切换仍不在直接剪辑范围内。需继续确认的高影响与生命周期命令（素材删除/替换/重链接、Save/Save As、Export/Publish、关闭/切换/恢复工程、任何外部文件、网络、凭据或不可逆结果）不由直接剪辑执行。 |
| `AIE-REQ-248` | 精剪（整段视频分析）继续复用 Edit 模式的长视频分块粗筛 → 窗口细看 → 生成并应用闭环及其授权/预算/覆盖/失效语义；本批不把整段分析静默塞进直接剪辑，也不因此绕过任何本地命令校验或媒体权限。 |
| `AIE-REQ-249` | 后台媒体完整校验只提升证据等级或补 cadence 时，命令、候选与任务继续有效；已观测时长、presentation offset、display transform、baseline、授权素材、Timeline/Clip 结构、本消息读取的属性值或目标锁状态变化即 stale 且不 rebase。 |
| `AIE-REQ-250` | Stop、关闭助手、关闭或切换标签、任务替换与发送目标（provider/endpoint/模型）变化撤销写入资格；迟到 provider 结果既不能生成候选也不能写入任何工程。成功与失败都必须如实显示，不出现“已完成”但工程未写入的状态。 |


### 12.14 P1 已实现：口播精剪（转写与停顿证据，2026-12-01）

本节记录"把一段口播剪成保留结论与必要论据的短片"的第一版可观察结果。它是 §12.10–§12.11 剪辑任务的一种证据策略，不是第二个任务类型、第二种候选格式或第二个写入路径；稳定格式、拒绝矩阵与失效规则由 [AI Candidate Edit Plan §14](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#14-口播精剪的转写与停顿证据2026-12-01-交付) 拥有。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-251` | 剪辑任务的审阅新增一个可选的**带时间转写**输入（SRT）。用户选定文件即声明本次按"口播精剪"生成：请求要保留讲述者自己的结论及其必要论据、保持原有讲述顺序，并优先删整句而不是削句子中间。不选转写时任务仍是原有的元数据/画面分析形态，两者互不冒充；选定转写后本次任务不再抽帧上传图像（一个任务只有一种证据策略），清除转写即回到原形态。 |
| `AIE-REQ-252` | 口播精剪只读取**一条**已授权 A/V 素材：该素材必须有唯一已确认视频 Stream 和至少一条有保存 binding、样本率与时长且已确认的 Audio Stream。多素材或有歧义时该输入不出现，任务退回原有形态；不猜测"主角素材"、不合并多段讲述。 |
| `AIE-REQ-253` | 确认前审阅必须说明：所选转写文件名、它在本机读取、不上传文件本身、不运行语音识别、将发送的只有转写文本与停顿列表，以及"每个入点/出点都必须落在测得的停顿内"。转写不可读、为空、无时间码、越界或与上一条重叠时，在确认前或确认后的证据步骤给出 typed 原因，且不生成候选。 |
| `AIE-REQ-254` | 停顿证据在本机测量：确认后由既有共享音频解码路径按块解码该素材自己的音频通道，以录制自身的噪声底与峰值推导门限，输出精确源时间上的语音区间与停顿区间；测量按块推进、有界内存、可取消，不进入 Project/history/dirty/revision，不进入任何持久文档。采样精度与门限口径随结果记录，界面不得把"测得停顿"说成句子边界或语义结论。 |
| `AIE-REQ-255` | 模型回答的每个源区间都要经本地停顿证据校验：边界必须落在已测得的停顿内或素材首尾；落在语音中时先对齐到该停顿内的编辑帧，再以**最终写入的那个剪点相对原请求的实际移动量**判定容差：不超过 `0.3 s` 才接受，并把该次移动逐条列入审阅；超出容差（包括"到停顿边界够近、但对齐后移动过大"的情况）整条拒绝（`ai_candidate_cut_not_on_pause`）且零副作用。不把"猜一个更近的句子"当作修复。 |
| `AIE-REQ-257` | 口播精剪的候选必须在写入前可见：生成成功后任务停在"候选已就绪"，候选在既有隔离预览中呈现（不改 Project/history/dirty/revision，不发布本标签 Program 位置），只有用户显式 Apply 才经唯一编辑事务写入一次、一次 Undo 整批撤销。这是 `AIE-REQ-237`/`238`"确认后自动生成并应用"在口播精剪上的**唯一**例外：确认授权的是"取证 + 生成 + 呈现预览"，写入仍须用户对预览的显式动作；拒绝、Stop、关闭助手或候选 stale 都零写入。其他剪辑任务保持确认后直接写入。 |
| `AIE-REQ-256` | 候选审阅逐段给出该区间实际保留的转写文本与任何被移动的边界，并汇总转写条数、停顿数、被移动的条数与"转写时间覆盖 analyze 时长的多少"。这些事实来自本地冻结的转写与测量结果，模型 note 只是附注；预览、Apply、一次 Undo/Redo、保存重开仍走既有唯一事务，不新增 writer、预览引擎或持久字段。 |

口播精剪的写入前预览（`AIE-REQ-257`）沿用既有候选预览与 Apply 边界：预览是隔离副本上的真实解码合成，Apply 仍只走 `EDIT_APPLY_AI_CANDIDATE` 一次事务；因此本增量不新增预览引擎、第二 writer 或候选持久化，也不改变其他任务的"确认后自动应用"。

这些要求**不**引入：说话人分离、音频事件分类、整段音频上传、第二时间单位或第二候选格式。2026-12-03 起转写来源有两种：用户提供的 SRT 与本机自动转写（§12.16）；两者共用同一停顿测量、同一证据预算与同一套切点校验，本地语音识别仍不参与候选格式、写入或预览路径。

### 12.15 P1 已实现：受限证据补查 Agent（2026-12-02）

本节记录"助手在已授权范围内按需补取少量证据，再给出或修订剪辑候选"的第一版可观察结果。它是 §12.10–§12.11 剪辑任务与 §12.14 口播精剪的一种**证据获取方式**，不是第二个任务类型、第二种候选格式、第二个预览或第二个写入路径。格式、预算、拒绝矩阵与失效规则由 [AI Candidate Edit Plan §15](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#15-受限证据补查与候选修订2026-12-02-交付) 拥有。

本节同时明确 `AIE-REQ-236`/`241`/`246` 与新行为的边界：三个要求禁止的是**通用** Agent 循环、任意工具注册表、模型直接调用工程 API 或自动重试循环；本节的补查是**闭合枚举**的三类本地只读动作、有硬预算、只由用户确认过的任务驱动、绝不写入工程，因此属于同一受控范围内的证据获取，不构成第二执行路径。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-258` | 已确认的剪辑任务可以按需补取**三种**本地只读证据：请求已授权素材某个源时间范围的低分辨率代表帧（`frames`）、请求已授权 SRT 在某个时间范围内的 cue（`transcript_window`）、请求已授权素材某个范围内的本机停顿细节（`pause_detail`）。除此之外没有第四种动作：不存在任意函数名、工具注册表、脚本/Shell、`ProjectEditOperation`、文件路径或工程 API 调用入口。 |
| `AIE-REQ-259` | 补查必须有硬预算并逐项记账：每个任务最多 3 轮、每轮最多 2 个请求、全程最多 6 张代表帧、单个请求范围最多 30 秒且落在已授权区间内，文本证据与代表帧沿用该任务原有的字节、素材与时间范围上限。每个请求都记录类别、范围、原因、结果与覆盖限制；预算耗尽或证据仍不足时返回 typed incomplete 结果并列出已覆盖与缺失项，不猜一个答案。 |
| `AIE-REQ-260` | 每个补查请求在读取与发送前必须经本地确定性校验：素材、Stream、Sequence、Timeline、标签/会话与编辑版本必须匹配冻结任务；范围必须位于该素材的已授权媒体区间并（帧请求）落在编辑帧栅格；类别必须与当前任务的证据策略一致。图片是**独立类别**：口播/SRT 任务默认只补查转写与停顿，请求帧时重新披露图像并等待新的用户授权；拒绝后不读取、不发送、不降级成静默猜测。 |
| `AIE-REQ-261` | 每轮补查前显示新增数据类别、素材与时间范围、帧数与发送服务商；发送目标（provider/endpoint/文本模型/图像模型）随任务冻结，改变即结束任务而不把旧授权内容发往新目标。provider 失败、超时、取消与预算耗尽分别映射稳定失败值；迟到结果在 Stop、关闭助手、切换标签、工程事实或媒体 revision 变化后一律丢弃，不得复活任务。 |
| `AIE-REQ-262` | 一次已呈现的候选可以按**闭合原因**有限修订（句中被切、停顿过短、句首句尾缺上下文、时长偏离目标、用户指出需保留或删除的区间）：读取当前隔离候选与已有证据 → 结构化修订请求 → 只补取允许范围证据 → 重新生成候选 → 重新经既有候选校验 → 重新进入隔离预览 → 等待用户显式 Apply。修订期间不写工程、不改变正式播放头，修订次数上限为 2 次，达到上限显示可恢复失败与具体证据缺口。 |

受限补查不改变任何既有不变量：候选仍只由现有严格解析器与 `build_edit_candidate` 产出，写入仍只经 `WorkspaceCommandRouter` 与唯一 `ProjectSession` editing transaction，一次事务一次 Undo；证据与候选只存在于 session，不进入 Project/history/dirty/revision。

### 12.16 P1 已实现：本机自动转写作为口播精剪的转写来源（2026-12-03）

本节记录"用户没有 SRT 时，也能从自己选定的那条素材生成带源时间戳的转写，再用现有助手完成剪辑"的第一版可观察结果。它是 §12.14 口播精剪的**第二种转写来源**，不是第二个任务类型、第二种候选格式、第二个预览或第二个写入路径。模型的固定身份、下载/校验/发布、离线语义、源时间映射与失败词汇由 [本机自动转写 Contract](../media/LOCAL_SPEECH_TRANSCRIPTION_V0_1.md) 拥有；变化如何进入请求由 [AI Candidate Edit Plan §16](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md#16-本机自动转写作为转写来源2026-12-03-交付) 拥有。

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-263` | 口播精剪的审阅在原有"导入 SRT"之外提供第二个来源"本机自动转写"。选择它即声明本次转写由 Movix 在本机生成；两个来源互斥、同一时间只有一个有效选择，清除选择即回到纯元数据形态。两个来源产出的都是带精确源时间的转写，因此候选生成、隔离预览与显式 Apply 的路径完全相同。 |
| `AIE-REQ-264` | 本机自动转写只处理用户已确认的**单条**素材与其中一条已确认的音频流，沿用 §12.14 的单素材门：素材没有唯一已确认视频流与可用音频流时该来源不出现，也不猜"主角素材"。 |
| `AIE-REQ-265` | 首次使用必须由产品说明清楚三件事：要运行的模型及其固定身份、需要下载的大小与许可、以及模型与音频都留在本机。下载只能由用户对模型行的显式动作触发；仅仅选择这个来源不联网、不写盘。未安装模型时不能开始任务，并给出下一步（安装模型，或改用导入 SRT）。 |
| `AIE-REQ-266` | 模型版本固定、逐文件校验（字节数与 SHA-256），只有全部文件通过后模型才被发布到应用数据目录并可用；下载中断、字节损坏或文件不符都是类型化失败，绝不留下"看起来已安装"的半成品。修复方式是重新下载，期间导入 SRT 的入口始终可用。 |
| `AIE-REQ-267` | 模型就绪后转写可完全离线运行；Movix 不在转写期间解析或拉取模型来源。可选依赖缺失、模型缺失、下载失败、校验失败、解码失败与"没有识别出可用语音"分别给出稳定类别，界面不把它们合并成一句"转写失败"。 |
| `AIE-REQ-268` | 转写在后台运行并显示真实阶段（解码素材音频、加载模型、识别语音），支持 Stop；安装类失败要求用户先行动，转写类失败可在同一冻结选择上 Retry。取消、关闭助手、切换标签或工程基线失效后，迟到结果一律丢弃，不写入、不复活任务。 |
| `AIE-REQ-269` | 识别结果必须落到 Movix 自己的源时间语义上：音频经既有共享解码与已确认音频流的起始偏移取得，识别器的时间戳量化到其真实精度并被夹取进被分析的素材区间，越界、负值、重叠与空行一律不得成为 cue。没有任何可用语音时整步类型化拒绝，不产出空转写。 |
| `AIE-REQ-270` | 停顿测量、证据预算、cue 与停顿的对齐以及"每个入点/出点必须落在测得停顿内"的切点校验仍由既有口播 owner 统一处理，本机转写不新增第二套切点规则、第二份证据格式或第二个预算。 |
| `AIE-REQ-271` | 进入 AI 剪辑前，既有授权审阅必须说明本次将发送的是**本机识别出的转写文本**、其源时间区间与停顿证据，并明确音频、本地路径与文件名始终留在本机；证据载荷以闭合字段标明来源为本机转写（含模型标识与检测到的语言），并如实声明"识别文本即使时间区间正确也可能听错"。 |
| `AIE-REQ-272` | 自动转写与 SRT 共用同一候选生成、同一隔离预览与同一显式 Apply：只有 Apply 写入工程，整批一次 Undo/Redo，预览期间不改 Project、history、dirty、revision 或本标签 Program 位置。转写证据限当前会话，不进入持久文档。 |
| `AIE-REQ-273` | 取证失败（无论来自 SRT 还是本机转写）后，用户选择"导入 SRT"的入口必须仍然可达；改选或修正转写来源即回到审阅，已发生的失败不发送任何内容、不改工程。 |

本增量到"单素材桌面口播精剪闭环"为止。以下留待后续：工程内转写管理与持久化、多素材/批量转写、按词剪辑与词级时间戳、说话人分离、音频事件分析、CLI/MCP 转写入口、GPU 或自动设备选择。默认模型的最终确认依赖真人讲述素材与人工校对稿的同批对照（见 §19）。

## 13. 解释与透明度

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-136` | P0 必须提供候选审阅所需的变化摘要：素材使用/跳过、主要节目结构、影响范围、主要编辑变化、未满足约束、错误和降级。 |
| `AIE-REQ-137` | P0 摘要以可验证 Project/Media 事实为依据，可定位到相关 Asset、Stream、Clip、Track、marker 或精确时间范围。 |
| `AIE-REQ-138` | P0 不要求说明模型内部推理，也不要求或展示 chain-of-thought；产品只提供可审阅的结论、依据来源和限制。 |
| `AIE-REQ-139` | 素材“使用/跳过”原因只能引用可验证状态、用户约束或候选结构；无法证明时使用“未提供可验证原因”，不得编造情绪、质量或版权判断。 |
| `AIE-REQ-140` | AI 对未满足约束、能力缺失、授权不足、媒体不可用或降级必须直接说明，不能用积极文案掩盖。 |
| `AIE-REQ-141` | 依据 `OPEN-016`，首次 P1 提供标准增强解释：约束对应、结构依据、可定位引用和降级说明；不要求或展示模型内部 chain-of-thought，且解释必须与当前 Project、候选、scope 和已用证据一致。 |
| `AIE-REQ-142` | 解释不是应用授权、媒体接受、freshness 证明或合法性校验；用户看见合理解释也不能绕过 Apply 前检查。 |
| `AIE-REQ-143` | 解释失败不把非法候选变成合法；若候选变化无法形成最低可审阅摘要，则不得进入 candidate ready。 |

## 14. 错误、恢复和真实性

### 14.1 共同要求

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-144` | 每类错误说明所属标签、影响请求/候选/scope、Project 是否变化、候选是否仍可审阅及实际可用恢复动作。 |
| `AIE-REQ-145` | 恢复动作由稳定错误类别和当前 fresh 状态决定，不解析英文 message、provider 文案或 traceback。 |
| `AIE-REQ-146` | Retry、Regenerate from current Project、Modify Intent、Return to Manual Editing、Details 与重新授权是不同动作，不能用一个 Retry 覆盖。 |
| `AIE-REQ-147` | failed、cancel requested、cancelled、stale、candidate ready 和 applied 使用不同反馈；任何失败路径不得冒充成功。 |

### 14.2 错误矩阵

| 错误类别 | 影响范围与 Project 结果 | 候选审阅 | 主要恢复动作 |
| --- | --- | --- | --- |
| `AIE-REQ-148` 没有可用媒体 | 当前请求无法使用其所需素材；Project/history/dirty 不变 | 无候选；已有无关候选不受影响 | 正式Import/Replace/Relink、缩小意图、返回手动、Details |
| `AIE-REQ-149` scope 为空或 stale | 仅该请求/候选失效；Project 不变 | 空 scope 不生成；stale 候选只读显示基线差异且不可应用 | 重新选择、基于当前工程生成、放弃 |
| `AIE-REQ-150` intent 不支持 | 未支持部分或整个请求被拒绝；Project 不变 | 只有合法缩减结果满足 `AIE-REQ-065` 时可审阅并列出省略项 | 修改意图、使用已支持范围、手动编辑、Details |
| `AIE-REQ-151` 服务不可用/离线/限额/超时/内容政策 | 仅对应执行路径失败；Project 不变，已发送数据按授权政策处理 | 无新候选；先前 fresh 候选按其自身状态处理 | Retry same request、切换获批执行模式、修改意图、返回手动、Details |
| `AIE-REQ-152` 授权拒绝 | 未授权数据不离开设备；Project 不变 | 只有不依赖被拒数据且完整合法的缩减候选可审阅 | 缩小数据、改本地、重新授权、返回手动 |
| `AIE-REQ-153` 上传失败 | 未完成数据不得被当作完整输入；Project 不变 | 不产生基于不完整上传的成功候选 | Retry upload/request、缩小数据、取消、Details |
| `AIE-REQ-154` 模型结果非法或无法解释 | 整个结果或不满足 `AIE-REQ-065` 的结果失败；Project 不变 | 不进入 candidate ready；可查看安全错误摘要 | Regenerate、Modify Intent、Details、返回手动 |
| `AIE-REQ-155` Project 应用失败 | 本次 Accept 整体失败；Project/history/redo/dirty 保持应用前 | 原候选仅在仍 fresh 且失败可重试时保留，否则 stale/结束 | Retry Apply、Regenerate、Reject、Details |
| `AIE-REQ-156` 用户取消 | 取消范围仅为当前请求/上传/候选会话；Project 不变 | 已撤销接受权的迟到候选不可审阅为 fresh | 重新开始、修改意图、返回手动 |
| `AIE-REQ-157` 标签关闭/应用退出 | 原标签全部 AI 接受权终止；其他标签与 dirty 不变 | 候选丢弃，不进 Project/recovery/跨重启缓存且不自动应用 | 重新打开已保存 Project 后发起新请求 |
| `AIE-REQ-158` 结果迟到 | 结果被拒绝并保持原任务真实 terminal；Project 不变 | 不改投当前标签，不复活候选或成功通知 | 仍有原标签时可从当前工程重新生成，否则丢弃 |

## 15. P1/P2 分层

| 详细要求 | 产品行为 |
| --- | --- |
| `AIE-REQ-159` | 首次 P1 按 `OPEN-016` 增加标准增强解释，包括约束对应、结构依据、可定位引用和降级说明；多候选取舍与替代结构比较不因本决定自动进入首次 P1。 |
| `AIE-REQ-160` | P1 可视 AI/手动历史面板显示统一线性历史的来源、名称、影响摘要与定位，不建立第二条 AI history。 |
| `AIE-REQ-161` | P1 可以扩展更丰富的局部 scope、组合 scope 和更专业的依赖预览，但仍不得扩大原授权或静默 rebase。 |
| `AIE-REQ-162` | P1 可以提供多个候选、批量版本或受控比较，必须分别绑定基线、scope、数据授权和状态；比较不把候选写入 Project。 |
| `AIE-REQ-163` | Effects、Titles、Audio、Color 等领域只有在各自详细需求、可审计工程语义和 Preview/Export 一致性完成后，AI 才可逐领域加入相应 action。 |
| `AIE-REQ-164` | P1 多 Sequence 交付后，AI 请求必须明确当前/指定 Sequence；切换 Sequence 不把旧候选静默应用到新节目。 |
| `AIE-REQ-165` | P2 nested Sequence 必须保持可审计时间映射、循环引用限制、scope 与历史；AI 不得 flatten 成黑盒渲染来规避。 |
| `AIE-REQ-166` | P2 multicam AI 可以提出同步、角度和切点候选，但 Media 准备、Timeline切点、Program监看与历史仍由各自领域真相拥有。 |
| `AIE-REQ-167` | P2 专业自动化可覆盖批量版本、长节目结构和重复任务，但每次输出仍需可审阅、可定位、可撤销且服从数据授权。 |
| `AIE-REQ-168` | 任一 P1/P2 能力在未完成真实闭环前不得显示虚假入口、永久 disabled 菜单、伪候选或营销式“已支持”状态。 |

## 16. 锁定产品决定与历史取舍

本节的锁定结论是 R1e 权威产品行为。表中的未选方案仅保留为决策历史，不得用于实现、验收或覆盖正文要求。

### 16.1 既有稳定决定收敛

#### `OPEN-001`：AI 意图入口

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 自然语言优先 | 主入口为自由文本，必要时追问 scope/约束/授权 | 上手快；含糊、冲突与专业参数更依赖追问 |
| B 结构化引导优先 | 先选任务、scope、长度、素材与禁止项，文本补充 | 可预测且易验收；开放意图表达受限 |
| C 组合入口 | 自然语言与持续可见的结构化 scope/约束摘要并存，冲突提交前解决 | 同时支持快速表达和专业控制；产品表面与一致性验收更大 |

**方案 C 已锁定。** 自由文本与持续可见的结构化 scope/约束摘要必须双向一致；冲突、含糊或不支持项在提交前解决，文本焦点不得触发 Timeline、transport 或其他全局快捷操作。A/B 仅为历史取舍。

#### `OPEN-002`：执行位置与允许发送的数据

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 本地优先 | P0 AI 全部本地，任何云端留到后续 | 离线/隐私最清楚；能力与设备门槛受本地执行限制 |
| B 云端优先 | AI 需要网络/可选账号，按逐请求摘要发送获批数据 | 能力集中；第一代 AI 路径依赖服务、限额、保留和删除闭环 |
| C 混合、数据分级 | 本地完成可行步骤；云端只在用户授权后接收最小必要类别，媒体按精确文件/范围逐次授权 | 降低默认上传并保留能力；模式、分阶段授权与失败回退验收更复杂 |
| D 远端生成、本地执行 | relay只转发获批数据与候选响应；本地引擎重新校验并拥有Project、history、Preview与Export | 保留远端模型能力且不建立服务端工程owner；本地跨平台引擎与候选校验成为硬前提 |

**方案 D 已锁定并 supersede 方案 C。** 服务器只中转用户明确授权的最小必要数据和模型候选响应；文本、Project结构、metadata、代表帧、proxy、音频、原媒体、路径与诊断分别授权，一类授权不得扩张为另一类。候选在本地重新完成schema、scope、baseline、stale、media revision、capability与事务合法性校验，只有成功本地Accept才能修改Project/history/dirty。具体provider、SDK、账号和网络协议不由本文选择；A/B/C仅为历史取舍。

#### `OPEN-003`：候选进入工程、审阅与局部接受粒度

R0 已锁定“隔离候选 + Accept All/Reject/Partial Accept”：未接受候选不修改 Project、history 或 dirty。因此本项只比较局部接受的用户可见粒度，不再把直接应用或取消局部接受列为方案。

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 高层变化组 | 以“开场/主体/结尾”“素材段落”或“删减/重排”等少量高层结果组选择；组内依赖不可再拆 | 审阅最简；必须证明每组自身依赖闭合，用户可能为接受小变化而同时接受较大范围 |
| B 依赖闭合变化组 | 产品展示可独立成立的最小可理解变化组，选择缺失依赖时明确补齐或拒绝 | 控制力与可理解性平衡；须验收 linked A/V、track、时间与对象依赖以及组合后的原子合法性 |
| C 分层变化树 | 以意图目标 -> 结构段落 -> 依赖闭合变化组分层审阅，允许在获批层级选择 | 定位与粒度最丰富；层级选择、父子状态、跨分支依赖和影响摘要验收面最大 |

**方案 B 已锁定。** Partial Accept 的最小可理解单位必须自身依赖闭合；linked A/V、track、时间、对象身份和组合合法性必须可解释。缺少依赖时只能明确补齐或拒绝，不得形成非法部分提交；候选继续与 Project 隔离。A/C 仅为历史取舍，本文不设计变化组 schema。

#### `OPEN-004`：AI 首稿与局部接受的历史单位

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 每次 Accept 动作一个事务 | Accept All 一个首稿事务；每次 Partial Accept 一个事务 | 最符合用户提交边界，Undo可预测；大首稿内部无法逐项Undo，需靠局部接受预先选择 |
| B 每个依赖闭合变化组一个事务 | 一次 Accept 可原子应用所选组合，但成功后按提交前展示的依赖闭合组形成相邻历史单位；任一组非法则整次不提交 | 组级 Undo 更细；一次操作可能产生多个历史项，必须保证名称、顺序和整体失败原子性可理解 |
| C 先暂存选择、再一次提交 | Partial Accept 只调整候选中的待提交选择，不修改 Project；用户显式 Commit accepted selection 后，所选闭合组合形成一个事务 | 历史最短且边界明确；“已选择”与“已应用”必须明显区分，关闭、stale 或取消时暂存选择不得冒充提交 |

**方案 A 已锁定。** Accept All 形成一个历史事务，每次成功 Partial Accept 各形成一个历史事务；仅调整候选选择不产生 Project mutation 或历史项。失败、取消、stale 或依赖冲突不产生部分历史，并继续服从每标签单一线性 Project 用户历史。B/C 仅为历史取舍。

#### `OPEN-016`：AI-006 首次 P1 与解释深度

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 不进入首次 P1 | 只保留 P0 变化摘要 | 首次范围最小；专业透明度提升延后 |
| B 首次 P1 标准增强 | 增加约束对应、结构依据、可定位引用和降级说明，不暴露内部推理 | 可审计性明显提升，要求解释与 Project事实一致 |
| C 首次 P1 多方案深度解释 | B 加候选间取舍与替代结构比较 | 价值高但依赖多候选/比较能力，首次 P1 面最大 |

**方案 B 已锁定。** 首次 P1 提供标准增强解释，包括约束对应、结构依据、可定位引用和降级说明；不要求或展示 chain-of-thought，解释必须与当前 Project、候选、scope 和已用证据一致。A/C 仅为历史取舍。

#### `OPEN-042`：专业呈现 scope、baseline、冲突、局部接受与历史

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 简化卡片 | 显示意图、范围摘要和主要变化，冲突时只提供重新生成 | 易理解；复杂多轨依赖和局部接受不够透明 |
| B 专业影响面板 | 显示scope/baseline、对象/时间变化、依赖、stale差异、历史单位，并与Timeline/Media定位联动 | 满足专业控制；必须避免把内部数据结构直接暴露给用户 |
| C 直接在主Timeline叠加可编辑候选 | 候选像普通Clip一样在主Timeline编辑 | 交互直观但极易混淆工程真相与候选，需更强隔离，P0风险最高 |

**方案 B 已锁定。** 专业影响面板显示 scope、baseline、对象/时间变化、依赖、stale 差异和历史单位，并可与 Timeline/Media 定位联动；不直接暴露内部 DTO、schema 或模型推理，不把隔离候选伪装成已写入主 Timeline。A/C 仅为历史取舍。

### 16.2 新增稳定决定

#### `OPEN-061`：第一代 P0 AI action family

| 方案 | 行为 | 验收差异 |
| --- | --- | --- |
| A 双路径最小结构族 | 从已确认媒体生成 hard-cut 首稿；对已有工程只提供“缩短/删减”结构目标，使用 hard cut、linked A/V、基础 trim/delete，并允许对多个依赖闭合删减组局部接受 | 以固定窄能力同时通过 `E2E-007`/`E2E-011`；不生成 move、blade、marker、主动多轨重组或完整 Insert/Overwrite，入口必须明确限制 |
| B 受控节目结构族 | A 加明确 scope 内的 Append/Insert/Overwrite、基础 move/双向 trim/blade/delete、marker 与已交付多轨控制，可在一次候选中组合多个结构目标 | 同时通过两条 E2E，并覆盖更完整节目构建/局部修改；须扩大依赖、锁轨、target/patch 与摘要验收 |
| C 已交付结构语义全覆盖 | 对 P0 时已完成详细需求且实际交付的 Timeline/Media 结构语义建立显式产品 allowlist，除未完成 Effects/Titles/Audio/Color 等领域外均可进入候选 | 两条 E2E 覆盖最广且随交付面审计；首代入口、组合爆炸、可解释性和回归矩阵成本最高，新增语义仍须显式纳入而非自动开放 |

**方案 B 已锁定。** 第一代采用受控节目结构 action family：从已确认媒体生成可编辑 hard-cut 多轨首稿；在明确 scope 内支持 Append/Insert/Overwrite、基础 move、双向 trim、blade/split、delete、marker 和已交付多轨控制，并可在一次候选中组合多个依赖闭合结构目标。只能使用已形成产品需求且实际交付的语义；未完成 Effects、Titles、Audio、Color、变速、multicam 等不得显示虚假入口。A/C 仅为历史取舍。

#### `OPEN-062`：AI 任务并发政策

| 方案与行为 | 验收差异 |
| --- | --- |
| A 全应用一个 active 生成/应用任务，其他请求按标签排队 | 状态最可预测；B可提交但等待，队列必须可取消且归属清楚 |
| B 每标签一个 active 任务，全应用有界并行 | 多工程效率高；资源、通知、Exit与隐私并发验收更大 |
| C 同标签多任务并行 | 可比较多个版本；stale、授权和候选冲突最复杂 |

**方案 A 已锁定。** 第一代全应用同一时刻最多一个 active AI 生成/应用任务，其他标签请求进入有界、可观察、可取消且严格绑定原标签、Project、scope 和授权的队列。该产品政策不预选单例 provider、全局 coordinator 或具体对象图；后续并行能力需要独立产品和架构增量。B/C 仅为历史取舍。

#### `OPEN-063`：running/candidate 标签关闭与 Exit

| 方案与行为 | 验收差异 |
| --- | --- |
| A 关闭时可“取消/放弃后关闭”或“返回编辑”；Exit汇总处理；applying等待原子终态 | 不保留无标签任务；迟到结果丢弃，远端未停与本地放弃分开表达 |
| B running/candidate期间禁止关闭 | 状态最简单，但长任务会阻止正常工程生命周期 |
| C 关闭标签后任务继续并把候选放入全局收件箱 | 保留计算结果，但会引入无Project标签候选、隐私和重新归属模型 |

**方案 A 已锁定。** running/candidate 标签关闭时提供“取消或本地放弃后关闭”与“返回编辑”；远端取消请求不等于远端已停止，本地放弃后迟到结果没有应用权。applying 等待明确原子成功或失败终态，Exit 汇总处理相关标签，不建立无标签候选或全局候选收件箱。B/C 仅为历史取舍。

#### `OPEN-064`：候选隔离 Preview

| 方案与行为 | 验收差异 |
| --- | --- |
| A P0 提供明确隔离的候选 Preview | 可在接受前检查节目，但须与Program Preview、Save/Export完全隔离 |
| B P0 仅结构/变化审阅，接受后用Program Preview，失败可Undo | 实现面较小，但首稿节奏和画面审阅不足，接受压力转移到Undo |
| C 临时把候选覆盖到主Program/Timeline | 容易误认已应用并污染真相，不满足隔离底线 |

**方案 A 已锁定。** P0 提供明确隔离的候选 Preview，并与当前 Project、主 Program Preview、Save、Export 和 Project history 隔离。用户必须能区分“正在审阅候选”与“已经接受到 Project”；候选 Preview 不是第二份工程真相或黑盒渲染许可。本文不设计 Preview runtime、临时 Project、render graph 或 composition。B/C 仅为历史取舍。

#### `OPEN-065`：候选会话保留与丢弃

| 方案与行为 | 验收差异 |
| --- | --- |
| A 当前应用会话内随标签切换保留；标签关闭/应用退出即丢弃，不进recovery | 边界清楚，重启无隐私/版本歧义；用户关闭前需提示 |
| B 独立本地候选会话缓存可跨关闭/重启恢复审阅，但不进入Project/recovery；只在用户显式重新打开原工程并确认恢复后建立新标签内审阅资格，且重新检查授权、freshness与合法性 | 减少重算；需独立加密、过期、版本、隐私、清理和原工程识别要求，原标签接受权不得复活、不得自动应用 |

**方案 A 已锁定。** 候选只在当前应用会话和原标签内保留，可随标签切换恢复审阅；关闭原标签或退出应用后丢弃，不进入 Project、Project JSON、recovery 或跨重启缓存。关闭前提示未接受候选将丢失，迟到结果不得恢复标签、候选或接受权。B 仅为历史取舍。

#### `OPEN-066`：stale 候选受控 rebase

| 方案与行为 | 验收差异 |
| --- | --- |
| A P0 不 rebase，必须基于当前 Project 重新生成 | 最保守可预测；重算成本较高 |
| B 只对可证明独立、scope不变的变化生成明确“rebased candidate”并重新审阅 | 可保留工作；需展示保留/冲突/丢弃并证明等价 |
| C 自动把旧候选映射到同ID对象 | 快速但会覆盖新编辑或猜等价，不可采纳 |

**方案 A 已锁定。** P0 不进行 stale rebase；stale 候选不能应用，用户只能放弃或基于当前 Project 重新生成。不得按相同 ID、相似结构或相似画面猜测等价；未来受控 rebase 必须作为独立 P1 增量重新评审。B/C 仅为历史取舍。

#### `OPEN-067`：AI 媒体上下文获取政策

| 方案 | 产品行为 | 验收差异与代价 |
| --- | --- | --- |
| A 完整媒体优先 | 默认由 AI/provider 直接处理完整原媒体或完整代理，以完整文件作为主要上下文 | 可获得最宽原始上下文且交互路径直接；但完整上传/处理成本、隐私风险、长媒体延迟和 provider 依赖最高，离线与限额更容易阻塞任务 |
| B 固定一次性摘要 | Movix 本地生成一份固定摘要并一次性交给 AI，AI 不能再请求更精确帧或短范围 | 产品面较小、授权次数少；遗漏镜头、精确切点或摘要不足时只能重新制作整体摘要并重新生成，无法按任务局部补证据 |
| C 渐进式媒体上下文 | Movix 本地生成带准确媒体身份和时间信息的紧凑初始上下文；AI 只在任务确有需要时，在原授权 scope 内请求准确帧或短代理范围，跨数据类别、范围或精度时重新展示摘要并取得用户动作 | 默认原媒体留在本地并降低上下文体积、传输量、处理成本和长媒体延迟；须验收逐层授权、准确时间、revision stale、迟到结果、精确切点复核和派生数据清理 |

**方案 C 已锁定。** Movix 本地建立带准确标签、Asset、Stream、media revision、时间范围和 binding 的紧凑初始上下文；默认不上传完整原媒体。P0 使用首尾实际可显示帧、有界时间采样及可理解 contact sheet 或等价摘要，AI 可按需请求准确帧或短代理范围；扩大数据类别、Asset、Stream、范围或精度时重新展示摘要并取得用户动作。粗略代表帧不能证明精确切点，形成精确候选前必须在目标附近重新取得准确证据并校验。派生上下文可重建，不进入 Project/history/dirty，媒体变化和迟到结果服从 revision/stale 隔离。第 12.4 节能力不是 P0 完成条件；本文不选择抽帧算法、scene detector、缓存格式、工具协议或 provider API。A/B 仅为历史取舍。

## 17. R0 Requirement 追踪

| R0 Requirement | 本文覆盖 | 主要场景 |
| --- | --- | --- |
| `AI-001` | §3 | `AIE-SC-001`–`AIE-SC-003` |
| `AI-002` | §4、§7 | `AIE-SC-001`、`AIE-SC-004`、`AIE-SC-023` |
| `AI-003` | §7–8 | `AIE-SC-004`–`AIE-SC-007` |
| `AI-004` | §4、§8、§10 | `AIE-SC-008`–`AIE-SC-009`、`AIE-SC-024` |
| `AI-005` | §10、§16.1 | `AIE-SC-010`、`AIE-SC-025` |
| `AI-006` | §13、§15、§16.1 | `AIE-SC-020` |
| `AI-007` | §12、§14、§16.2 | `AIE-SC-018`–`AIE-SC-019`、`AIE-SC-031`–`AIE-SC-040` |
| `AI-008` | §5 | `AIE-SC-003`、`AIE-SC-011`、`AIE-SC-014` |
| `AI-009` | §6、§9 | `AIE-SC-012`–`AIE-SC-013` |
| `AI-010` | §11 | `AIE-SC-015`–`AIE-SC-016` |
| `TL-001`、`TL-009`、`TL-010`、`TL-012` | §4–5、§8 | `AIE-SC-001`–`AIE-SC-002`、`AIE-SC-014`、`AIE-SC-023`–`AIE-SC-024` |
| `MED-003`–`MED-008` | §2、§5–6、§9、§12.3、§14 | `AIE-SC-013`–`AIE-SC-014`、`AIE-SC-017`、`AIE-SC-031`–`AIE-SC-040` |
| `PRE-001`–`PRE-010`、`EXP-001` | §7–8、§12.3 | `AIE-SC-021`–`AIE-SC-023`、`AIE-SC-035`–`AIE-SC-036` |
| `DOC-003`、`DOC-005`、`DOC-012`、`SET-003` | §10–12 | `AIE-SC-016`、`AIE-SC-021` |
| `FB-001`–`FB-004`、`PRO-001`、`PRI-001` | §6、§9、§12–14 | `AIE-SC-012`–`AIE-SC-019` |

## 18. 产品验收场景

所有场景只描述用户路径和可观察结果，不规定类、对象图、线程、worker、provider、算法或 schema。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `AIE-SC-001` 从素材和意图生成首稿 | 新工程 -> Import并确认多份媒体 -> 输入节目目标/长度/禁用项 -> 查看scope和数据摘要 -> 生成候选 | 候选是合法可编辑hard-cut多轨节目，列出素材使用/跳过、source range、主要结构与未满足项；操作严格属于`OPEN-061`受控节目结构族，接受前Project/history/dirty不变 | `AIE-REQ-001`–`AIE-REQ-018` |
| `AIE-SC-002` 已有手动工程局部AI修改 | 手动建立Timeline -> 选时间范围/Clip/Track -> 从受控节目结构action family选择局部结构目标 | 候选只影响授权范围，显示实际结构变化与依赖；范围外规范等价；可组合Append/Insert/Overwrite、move/trim/blade/delete/marker等已交付语义，并以依赖闭合变化组支持Accept/Reject/Partial Accept | `AIE-REQ-019`–`AIE-REQ-021`、`AIE-REQ-027`–`AIE-REQ-040` |
| `AIE-SC-003` 全工程与局部scope | 分别选择当前工程、当前Sequence、时间范围、多个Clip/Track、selection、Asset/Stream和节目目标 | Submit前读取/修改scope可见；候选显示实际范围；第一代不操作不可见Timeline | `AIE-REQ-027`–`AIE-REQ-040` |
| `AIE-SC-004` Accept All | 审阅fresh首稿 -> 查看将形成的历史单位 -> Accept All -> Timeline/Program观察 | 应用前最终摘要与一个历史事务可见；Project mutation原子成功或不变；成功形成一个历史事务且dirty准确，已提交内容不可重复应用 | `AIE-REQ-070`、`AIE-REQ-077`–`AIE-REQ-082`、`AIE-REQ-097` |
| `AIE-SC-005` Reject | 审阅候选 -> Reject -> 继续手动编辑 | Project/history/dirty/selection/playhead不变；候选结束且不进入历史/Save/Export | `AIE-REQ-071`、`AIE-REQ-096` |
| `AIE-SC-006` Partial Accept | 候选含多个独立与依赖变化 -> 选择一个依赖闭合变化组 -> 查看将形成的历史事务 -> 接受 | 只提交所选闭合组合；未授权范围不变；每次成功Partial Accept形成一个历史事务且未接受部分不入历史，剩余旧候选stale并须基于当前Project重新生成 | `AIE-REQ-072`–`AIE-REQ-083`、`AIE-REQ-098`–`AIE-REQ-099` |
| `AIE-SC-007` 非法依赖组合 | 只选依赖另一个Clip/track变化的子项或会破坏linked A/V的组合 | 产品解释依赖并拒绝，或提出含依赖的新组合供确认；不暗中扩大、不产生半Project | `AIE-REQ-073`–`AIE-REQ-079` |
| `AIE-SC-008` AI接受后手动编辑 | Accept AI首稿 -> 手动trim/move/marker -> Preview/Save | 手动工具观察同一Project；事务按顺序进入统一历史，AI不持有私有工程 | `AIE-REQ-024`、`AIE-REQ-100` |
| `AIE-SC-009` 手动编辑后再次AI | 手动编辑 -> 发起局部AI -> 接受 -> 再手动编辑 -> 再AI | 每次请求绑定当时fresh基线；AI/手动可反复交替，无黑盒或跨scope覆盖 | `AIE-REQ-019`、`AIE-REQ-101` |
| `AIE-SC-010` Undo/Redo与新分支 | 按提交前显示的历史事务接受首稿/局部结果 -> 手动编辑 -> Undo/Redo -> Undo后发起新AI并接受 | Undo按“每次实际Accept动作一个事务”的统一线性历史反序；Redo不重新调用模型；新AI使旧redo失效，dirty按保存基线 | `AIE-REQ-096`–`AIE-REQ-105` |
| `AIE-SC-011` scope失效 | 请求绑定Clip/Track -> 手动删除Clip或重排/锁定Track -> 候选返回 | 不按相同ID/位置猜测；任务stale且提供重新选择、当前工程生成或放弃 | `AIE-REQ-039`、`AIE-REQ-086`、`AIE-REQ-091` |
| `AIE-SC-012` 请求期间继续手动编辑 | AI running -> 在同标签完成手动edit/Undo/Redo -> 等待旧结果 | 手动编辑不被锁；旧结果标记stale且不能应用，不丢新编辑 | `AIE-REQ-043`–`AIE-REQ-052`、`AIE-REQ-084` |
| `AIE-SC-013` stale候选 | candidate ready后再修改Project/media -> 点击Accept | Apply被阻止，显示基线差异；可放弃或基于当前工程生成；不静默rebase | `AIE-REQ-084`–`AIE-REQ-095` |
| `AIE-SC-014` media changed/offline/unverified与锁轨 | 分别以changed/offline/fresh unverified、binding mismatch、locked/sync-locked轨和linked A/V发起AI | changed/offline/binding失败按typed限制；fresh unverified不单独阻塞且保持标签；AI不fallback、不解锁，Project不变 | `AIE-REQ-021`、`AIE-REQ-033`、`AIE-REQ-085` |
| `AIE-SC-015` 多标签隔离 | A发起AI -> 切B发起或排队自己的请求 -> A/B分别返回 | 进度/候选/错误带工程名并严格隔离；B不能接受A候选；并发行为与已审核政策一致 | `AIE-REQ-106`–`AIE-REQ-109` |
| `AIE-SC-016` 关闭标签与Exit | A running、B candidate、C applying且多标签dirty -> Close/Exit | 用户看见任务与dirty汇总；迟到结果不复活；applying先到明确原子终态；AI处置不误清dirty或误关其他标签 | `AIE-REQ-110`–`AIE-REQ-117` |
| `AIE-SC-017` 取消、失败、Retry与重新生成 | running时Cancel -> 服务失败 -> Retry same request -> 手动改变工程 -> Regenerate from current | cancel requested/terminal准确；Retry与Regenerate名称、基线和结果不同；无失败冒充候选 | `AIE-REQ-047`–`AIE-REQ-054`、`AIE-REQ-144`–`AIE-REQ-158` |
| `AIE-SC-018` AI relay授权与本地执行 | 提交远端候选请求 -> 查看发送摘要 -> 允许/拒绝部分数据 -> 候选返回后Accept | 接收方与数据类别逐项可见；拒绝后可缩小或返回手动；远端结果无直接执行权，本地重新校验并只在成功Accept后提交；不顺带启用云工程 | `AIE-REQ-118`–`AIE-REQ-132` |
| `AIE-SC-019` 未授权数据不离开设备 | 只授权意图文本和最小结构 -> 请求尝试需要thumbnail/proxy/audio/original/log/path | 新类别发送前必须重新授权；拒绝后无发送，完整路径/日志不因文本授权泄漏 | `AIE-REQ-119`–`AIE-REQ-135` |
| `AIE-SC-020` P0摘要与P1解释 | 审阅P0候选 -> 对比首次P1标准增强解释 | P0始终有可定位变化摘要；首次P1增加约束对应、结构依据、可定位引用和降级说明，不暴露chain-of-thought或虚构理由 | `AIE-REQ-136`–`AIE-REQ-143`、`AIE-REQ-159` |
| `AIE-SC-021` Save/重开只恢复已接受结果 | 候选未接受时Save/关闭/重开 -> 检查 Project 与候选会话区域 -> 再接受候选后Save/重开 | 两次都只从 `.movix`/recovery 恢复已接受Project内容；关闭标签或退出后未接受候选已丢弃，不在Project/recovery/跨重启缓存且不自动应用 | `AIE-REQ-063`、`AIE-REQ-067`–`AIE-REQ-068`、`AIE-REQ-115` |
| `AIE-SC-022` Preview/Export不消费候选 | candidate ready -> 普通Program Preview与Export -> 隔离候选Preview | Program/Export继续使用当前Project；P0候选Preview持续明确标识并与Project、主Program、Save、Export和history隔离 | `AIE-REQ-060`–`AIE-REQ-063` |
| `AIE-SC-023` E2E-007 | 意图 -> 可编辑首稿候选 -> 接受 -> Timeline/Monitoring手动编辑 -> Undo/Redo -> Save重开 -> Export | AI结果进入同一合法Project；专业工具继续编辑；历史清楚，无黑盒视频 | `AI-001`–`AI-005`、`AI-007`、`AIE-REQ-013`–`AIE-REQ-026` |
| `AIE-SC-024` E2E-011 | 手动工程 -> AI局部候选 -> 接受/拒绝/局部接受 -> 手动 -> 再AI -> Undo/Redo -> Save/Preview/Export | AI与手动反复、同Project、scope明确、stale不覆盖、标签严格归属 | `AI-001`–`AI-010`、`AIE-REQ-070`–`AIE-REQ-117` |
| `AIE-SC-025` 未交付能力无虚假入口 | 检查effects/titles/advanced audio/color/speed/multicam、多候选、rebase、P1解释等未交付项 | 未交付项无可点击/永久disabled/伪候选入口，产品明确当前action family | `AIE-REQ-022`、`AIE-REQ-026`、`AIE-REQ-159`–`AIE-REQ-168` |
| `AIE-SC-026` 意图空/含糊/矛盾/不支持 | 依次提交四类意图并在文本框使用Space/Delete/Ctrl+Z | 空意图不提交；歧义/矛盾先解决；不支持诚实反馈；文本焦点不触发Timeline/transport | `AIE-REQ-006`–`AIE-REQ-011` |
| `AIE-SC-027` 候选含非法部分 | 模型结果同时包含合法硬切与未支持effect/非法track变化 | 只有独立合法且依赖闭合的缩减候选可审阅并列出省略；否则整体failed，无partial commit | `AIE-REQ-064`–`AIE-REQ-065`、`AIE-REQ-150`、`AIE-REQ-154` |
| `AIE-SC-028` Apply失败原子性 | fresh候选进入applying -> 注入Project合法性/媒体/lock失败或取消请求 | Project/history/redo/dirty保持应用前；候选按freshness保留或结束，未知异常不显示applied | `AIE-REQ-077`–`AIE-REQ-082`、`AIE-REQ-155` |
| `AIE-SC-029` Save/Save As/New/Open对基线 | running期间Save、Save As、New/Open并切标签 | 纯Save不自动stale；Save As按URI/授权影响检查；新工程/打开工程是独立标签，旧候选不改投 | `AIE-REQ-045`–`AIE-REQ-046`、`AIE-REQ-088`–`AIE-REQ-090` |
| `AIE-SC-030` 上传取消与服务保留 | 授权发送proxy/片段 -> 上传中Cancel -> 远端迟到返回 -> 撤销授权/请求删除 | 停止新发送，已发送与远端停止边界诚实；迟到结果无应用权；保留/删除按发送前说明执行 | `AIE-REQ-122`–`AIE-REQ-127`、`AIE-REQ-134` |
| `AIE-SC-031` 紧凑本地上下文完成粗略首稿 | 为已确认媒体启动AI -> 查看本地生成的identity/time摘要、首尾实际可显示帧、有界采样与contact sheet -> 仅用这些上下文生成粗略候选 | 完整原媒体未自动上传；候选披露采样覆盖限制，只声称完成粗略规划，Project/history/dirty不因派生上下文变化 | `AIE-REQ-169`–`AIE-REQ-179`、`AIE-REQ-191` |
| `AIE-SC-032` 按需取得准确点或短范围 | AI说明初始上下文不足 -> 请求指定准确时间点附近帧或短代理范围 -> 用户查看摘要并授权 | 只取得/发送原标签、Asset、Stream、revision和授权时间范围；未扩张到完整proxy、原媒体或其他数据类别，结果可定位 | `AIE-REQ-180`–`AIE-REQ-184` |
| `AIE-SC-033` 拒绝扩大数据授权 | AI请求更高精度帧、proxy或音频 -> 用户拒绝 | 新数据不取得/发送；AI只能用已有上下文并明确降级、请求调整任务或诚实结束，Project与媒体状态不变 | `AIE-REQ-183`–`AIE-REQ-185` |
| `AIE-SC-034` 媒体变化使上下文stale | 初始上下文完成后执行Replace、Stream重选或发生revision/binding变化 -> 旧候选返回 | 旧代表帧、contact sheet、临时代理、分析请求和候选全部stale；不按相同ID/路径复用，不覆盖当前媒体或Project | `AIE-REQ-182`、`AIE-REQ-189`–`AIE-REQ-190` |
| `AIE-SC-035` I-frame不冒充语义代表画面 | 使用编码I-frame分布与实际内容段落明显不一致的媒体 -> 查看初始上下文说明 | 产品不把I-frame列表标成镜头摘要、精彩片段或完整内容理解；代表帧目的、时间和采样限制可见 | `AIE-REQ-174`、`AIE-REQ-176`–`AIE-REQ-178` |
| `AIE-SC-036` 粗略切点取得准确证据 | AI依据contact sheet提出近似切点 -> 进入精确候选生成 | Movix在目标source time附近重新取得匹配当前Stream/revision的准确证据，并按R1c/R1d时间语义校验；图片序号、thumbnail时间或AI猜测不能直接提交 | `AIE-REQ-186`–`AIE-REQ-188` |
| `AIE-SC-037` 迟到派生结果隔离 | A标签请求抽帧/代理 -> 改变Asset revision、关闭A或在B打开其他工程 -> 等待旧结果 | 旧结果不写入新标签、新revision或失效任务，不复活A；仍有效结果也只归属其原请求 | `AIE-REQ-182`、`AIE-REQ-189`–`AIE-REQ-190` |
| `AIE-SC-038` 清理派生上下文 | 生成代表帧、contact sheet、临时代理和分析结果 -> 执行清理并制造部分清理失败 | 只删除Movix精确拥有的可重建派生数据；原媒体、Project、用户proxy、history和dirty不变，失败不冒充全部清理成功 | `AIE-REQ-191`–`AIE-REQ-192` |
| `AIE-SC-039` 图片授权不扩张类别 | 只授权选定代表帧 -> AI随后需要音频、原媒体、完整路径或诊断日志 | 每个新增类别都重新显示摘要并等待用户动作；未授权类别不发送，图片授权不能被解释为媒体或诊断总授权 | `AIE-REQ-175`、`AIE-REQ-179`、`AIE-REQ-181`、`AIE-REQ-183`–`AIE-REQ-184` |
| `AIE-SC-040` 高级分析未交付 | 检查语义镜头、精彩片段、OCR、embedding、转写、说话人/音频事件、跨工程缓存或自动预算等未交付能力 | 产品无虚假成功、伪入口或“已理解”声明；P0仍可用最小紧凑上下文与按需精确证据完成`OPEN-061`范围 | `AIE-REQ-176`、`AIE-REQ-196`–`AIE-REQ-197`、§12.4 |
| `AIE-SC-041` Desktop Gradient 与 AI Reserved Shell | 在 WIDE、MEDIUM、COMPACT 三档查看 Desktop 第一屏，检查 Welcome、Chrome 16px mark、两个真实主操作 consumer 和右侧 reserved shell | 当前 gradient consumer 为 Welcome New/Open、Chrome 16px mark、`CommandId.EDIT_APPLY_PROGRAM_SETTINGS` 与 `CommandId.EXPORT_START`；两个主操作的 normal/hover/pressed/disabled/focus/reduced-motion 固定矩阵只消费既有五段 brand ramp，007CR 仅接受该 gradient 子集。reserved shell、v2 codec 与 Windows 正式 GUI 证据仍为 `DEFERRED`，因此不宣称完整 `AIE-SC-041` 完成；当前不显示 AI workflow | `AIE-REQ-198` |

## 19. 当前来源冲突与产品缺口

| 冲突/缺口 | R1e 产品要求 | 当前来源或实际行为 | 本文处理 |
| --- | --- | --- | --- |
| AI-first 身份 vs 无正式 AI 产品入口 | P0可从AI或手动开始并通过两条E2E | 当前产品路径没有第一代AI入口、候选审阅或接受流程 | 显式登记；不设计composition或实现 |
| Simple Plan/Compiler vs完整AI编辑 | AI能生成首稿并修改已有专业Project | `movix.plan.v0.1`只从声明生成一个有限Project/主Timeline，不理解自然语言、自动素材选择或已有工程增量；Compiler不猜测/修复 | 只作为有限技术基础，不把格式当AI产品定义或修改它 |
| Core/Project JSON/editing vs专业NLE | 候选必须使用多轨、track/sync lock、marker、专业编辑和统一历史 | 当前Core/Project JSON/editing只覆盖有限Timeline、Asset/Stream、linked A/V与基础move/trim/split/delete；完整专业模型未完成 | 产品目标不缩小；后续领域/Contract未授权 |
| 统一Project历史 vs当前Timeline history | AI与Import/Media/Timeline mutation共享单线性历史 | 当前`TimelineEditSession`只记录有限Clip/linked A/V操作；`DocumentSession`完整snapshot dirty不等于统一history | 继承`OPEN-054`，不选择owner/transaction/API |
| 多标签 vs单活动DocumentSession/runtime provider | 每标签AI状态和接受权隔离；`OPEN-062`锁定全应用单active任务与按标签排队 | 当前`DocumentSession`、runtime/provider以单活动工程为基础 | 登记冲突；产品政策不预选单例provider、全局coordinator或对象图 |
| candidate/partial accept/stale 无Contract | 候选不改Project，依赖感知局部接受和fresh apply原子 | 当前没有候选、diff、局部接受、AI baseline/rebase Contract | 不设计schema/protocol；Architecture/Contract继续暂停 |
| AI relay授权与本地候选执行缺失 | 每类数据发送前摘要、授权、取消、保留/删除可验证；远端候选经本地完整校验和原子Accept | 当前没有AI网络、账号、上传、候选runtime、保留或删除产品闭环 | 服从已锁定`OPEN-002`产品政策，不选provider/SDK，不建立服务端Project owner |
| 渐进媒体上下文 vs当前有限派生画面/Preview基础 | `OPEN-067`锁定本地紧凑上下文按身份、revision与准确时间逐层扩展，精确切点前重新取得可验证证据 | 当前只有有限probe/代表图、Timeline filmstrip与Source/Program Preview基础；没有AI contact sheet、上下文扩展、短范围授权、精确切点补证或统一stale闭环 | 登记产品与实现差距；不选择抽帧/分析算法、缓存格式、协议、provider或实现 |
| 未完成专业领域限制action family | 只有已形成详细需求并真实交付的领域可被AI修改 | Audio、Color、Effects、Titles等详细需求/实现未完成 | P0聚焦可编辑硬切节目结构；未交付无入口 |
| v0.12历史Plan vs R1e | R1e定义AI-first专业NLE的AI产品行为 | v0.12只解释有限轻量产品阶段，无候选/局部接受/多标签AI runtime | Plan不能替代R1e，不恢复E2b2d2c3f1 |
| 口播精剪的转写来源与识别质量 | 口播/访谈类素材需要带源时间的语言证据（`AIE-REQ-201`），不得默认上传音频（§12.16） | 已交付第二条来源：可选依赖 `faster-whisper` + 固定 revision/逐文件校验的本地模型（显式触发下载、发布后离线可用），识别结果进入既有停顿/切点证据链；音频、路径与文件名始终留在本机 | 首版只覆盖中文单素材口播，识别质量仍是产品风险：同机合成语音对照中数字与语言判定正确，但专名（索引/校验）两种模型都识别错误，句子连贯性明显偏向 `small`，因此默认 `small` 为**暂定**；真人讲述素材 + 人工校对稿的同批对照、约 45 s 成片与人工 SRT 流程的对照、工程内转写管理、词级时间戳、说话人分离与多素材转写仍未完成 |
| 代码与测试证据 vs产品上限 | 当前基础只能说明实际行为 | 现有测试证明有限Compiler、Project JSON、history、DocumentSession和Preview/Export基础 | 不从实现倒推P0/P1/P2，不宣称需求已实现 |

这些冲突不得在本纯产品任务中通过修改 Architecture、ADR、Contract、Plan、Project JSON、Simple Plan、代码或测试来掩盖。13 项产品决定已经锁定，但仍须后续独立授权 Architecture、Contract 和实现。

## 20. 数量、评审状态与阶段影响

- 当前详细要求包括 `AIE-REQ-001`–`AIE-REQ-273`；§12.6 补充视频剪辑 agent、检索证据与共享取样的可观察要求，§12.14 补充口播精剪的转写与停顿证据要求，§12.15 补充受限证据补查与候选修订的可观察要求，§12.16 补充本机自动转写作为第二种转写来源（不新增任务类型或写入路径）。
- 当前验收场景包括 `AIE-SC-001`–`AIE-SC-045`；需求登记不代表AI、RAG或filmstrip实现完成。
- 本文不再包含临时决策候选；原七项临时选择已依次稳定登记为 `OPEN-061`–`OPEN-067`。
- `OPEN-001`、`OPEN-002`、`OPEN-003`、`OPEN-004`、`OPEN-016`、`OPEN-042` 与 `OPEN-061`–`OPEN-067` 共 13 项 AI 产品决定已锁定。
- `AIE-REQ-198` 与 `AIE-SC-041` 不新增 R0 Requirement，也不改变 R0 Requirement 或 OPEN 决定数量。
- 以下为历史审核记录，其数量、阶段和授权只描述形成时的范围；当前能力与下一步以[Context](../PROJECT_CONTEXT.md)为准。
- 2026-12-03 的 §12.16 只登记本机转写的可观察产品行为，不新增产品决定编号；模型/provider 的具体估值与默认模型仍以对照测量为条件，正式物理窗口/DPI 与真人素材质量证据继续 `DEFERRED`。
- `REVIEW-IMPL-DESKTOP-GRADIENT-PRIMARY-ACTIONS-007CR = Accepted` 只接受 `AIE-SC-041` 的 gradient 子集；当时198项要求与41项场景的数量保持不变，完整场景当时仍等待 reserved shell、v2 codec 与 Windows GUI 门。
- R0 当前共有 67 项稳定决策，其中 54 项已锁定、13 项待决；Requirement 行级统计为 `LOCKED / OPEN / DEFERRED = 114 / 2 / 6`。
- R0、R1a、R1b、R1c、R1d 已审核状态保持；R1e AI Editing 详细产品需求基线已于 2026-07-24 通过战略审核，13 项 AI 产品决定保持锁定。
- 本文不改变任何公开行为、数据格式、模块边界、Architecture、ADR、Contract、Project JSON、Simple Plan、Plan、Python、测试、example、`__init__.py` 或 API Map。
- 审核通过只建立 Product / Requirements 基线，不授权 AI Architecture、ADR、Contract、Project JSON/Simple Plan schema、模型/provider、网络、账号、Workspace composition、E2b2d2c3f1 或代码实现；其他专业领域详细需求和后续顺序仍由战略总对话决定，当前不授权下一领域。
- E、v0.12.2 与 v0.12 仍未完成，尚未进入 v0.12.3。
