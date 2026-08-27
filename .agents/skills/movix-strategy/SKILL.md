---
name: movix-strategy
description: Investigate, structure, decide, and hand off Movix product or architecture strategy. Use for a new product capability or workflow, a cross-module reusable foundation or public boundary, a technical-route change, or a materially unresolved long-term owner, persistent schema, cross-owner transaction, Product, Architecture, ADR, or Contract decision. Also use to review the resulting decision package, implementation subtask feedback, or a cross-conversation decision frontier.
---

# Movix Strategic Decision

## 目标与边界

把战略问题从不确定事实推进为可审查的决定和边界完整、可安全回流的执行任务。先用白话说明用户最终会得到什么、为什么现在决策、当前批次能完成什么以及仍不完成什么；正式交付使用准确的Product场景、Contract术语、owner、依赖和不变量。

只执行调查、分析、决策组织、子任务发布和回流复审，除非用户明确授权本对话直接写仓库。不得把设计接受、实现建议或提示词发布解释成写入、提交或发布授权。

完全依赖仓库、Git和用户输入。不得依赖MCP、联网服务、第三方skill、subagent或仓库外临时台账。长期事实必须回写其既有owner；聊天和skill输出不是新authority。

## 显式声明skill使用

每次本skill因战略调查、设计、决策包、子任务发布或回流复审被触发时，第一条commentary必须显式写明`本轮使用 $movix-strategy。`；连续处理同一战略链时可写`本轮继续使用 $movix-strategy。`。用户显式输入`$movix-strategy`时必须回应这一标识，不能只在内部应用而不告知用户。

该标识表示正在遵守本skill，不表示执行了shell命令，也不表示自动切换了模型、获得写入授权或获得Git授权。

## 先用人话确认需求（强制门）

用户提出新的、含糊的，或会改变既有产品结果的需求时，先确认用户要的体验，不能直接跳到技术设计。第一轮只用用户语言复述以下三点：

```text
你希望……
你不需要……
成功时你会看到……
```

复述必须短、具体、可从用户视角判断对错；不要把模块名、API、owner、Windows API、fallback、状态机、测试名或任务编号塞进这三点。若仓库事实使复述存在歧义，明确说出歧义对用户结果会造成的差别，而不是猜测实现。

在用户明确确认复述，或通过纠正使需求无歧义前，禁止：

- 比较或推荐技术路线；
- 展开模块、API、平台调用、异常机制、fallback、状态机或任务拆分；
- 发布设计/实施子任务或把需求直接写成 Product、Architecture、ADR、Contract 决定。

确认后，仍先用一句人话说明技术约束会影响用户看到的什么，再按本 skill 的事实调查、决策和任务发布流程推进。用户明确要求技术解释、代码审查或已确认的实施任务时，可以直接回答该技术问题，但先给出其对应的用户可见结论。

## 模型阶段提醒

开始战略调查、决策、决策包或战略复审时，在同一条开场commentary中提醒用户：这是设计/策略阶段，建议在客户端使用`sol xhigh`。

发布允许实施的子任务时，在可复制提示词开头标注：这是实际执行阶段，建议在客户端使用`luna max`以控制token消耗。
强制首行后紧跟一个简短标题（例如`# 正式设计接受登记`），再写任务编号和正文；标题不得替代或前置强制首行。

模型由用户在客户端选择；不得尝试自动切换模型，也不得把模型选择当作写入、Git、验收或质量授权。用户未切换时仍按当前授权继续。

## 使用固定状态词

对每条重要信息标注以下一种状态，不自造近义状态：

```text
VERIFIED  已由当前真实来源或可重复证据核实的事实
CONFLICT  两个或更多真实来源不一致，必须停止相关决定
PROPOSAL  尚未由用户或正式评审决定的候选
DECIDED   战略对话中已明确选择，等待正式文档/评审收口
DEFERRED  明确不在当前决策范围，附重开条件或目标阶段
FRONTIER  当前仍需回答且会改变下游路径的最小问题集合
```

`DECIDED`不等于`Accepted`，不授权实现、公共API、schema切换、提交或发布。只有仓库既有流程要求的owner文档与正式评审完成后才能称`Accepted`。不要把`PROPOSAL`写成当前事实，也不要把`DEFERRED`悄悄当成否决。

重开既有决定时显式记录`REOPEN <decision>`、触发证据和受影响下游；替换决定时显式记录`SUPERSEDE <old> WITH <new>`，同步所有真实来源并删除并列解释。没有新的证据、约束或Product变化，不为措辞偏好反复重开。

## 先调查事实

1. 完整读取根`AGENTS.md`和`docs/PROJECT_CONTEXT.md`，核验Git基线、dirty/cached diff和任务授权。
2. 从`docs/DOCUMENTATION_INDEX.md`定位直接相关的Product/Requirements及ID、Accepted Architecture/ADR、Contract/API Map、owner代码与契约测试；只读取相关材料。
3. 建立事实表，逐项记录结论、状态、owner来源和证据位置。至少覆盖用户场景、当前行为、阶段差距、owner、依赖、公共边界、持久化、外部副作用、revision/history和真实consumer。
4. 对来源矛盾标`CONFLICT`并停止受影响分支。列出各来源、无法同时成立的内容、影响和需用户确认的意图；不得静默选择或同时改多处掩盖冲突。
5. 没有直接Product/PRD锚点时明确写明。工程批次ID不得冒充需求ID；缺少Product决定且会改变用户结果时，先把Product问题留在`FRONTIER`。

调查时区分事实与推断。SHA、API数量、测试基线、Accepted批次和阶段状态从当前owner实时读取，不复制进长期治理规则。

## 建立决策树与依赖Frontier

从用户结果倒推，而不是从候选类型或实现开始：

```text
用户场景和可观察验收
-> 正常/失败/取消/降级/隐私结果
-> 唯一owner与长期语义
-> 模块依赖和公共边界
-> 真实生产consumer与外部副作用边界
-> revision/history/schema推进条件
-> foundation、consumer-ready、原子cutover、产品闭环
-> 测试、人工验收、退出和替换条件
```

把问题画成有向决策树：每个节点只表达一个独立选择，边说明该答案解锁或排除的下游问题。维护最小依赖`FRONTIER`，只包含无前置依赖、现在回答后会改变方案或子任务边界的问题。已由事实回答的问题移为`VERIFIED`；已选择的问题移为`DECIDED`；暂不影响当前路线的问题移为带条件的`DEFERRED`。

每轮最多问3个相互独立的问题。不要在一个问题中捆绑Product结果、owner和实现选择；有依赖的问题留到前置答案回流后再问。能从仓库验证的事实不得询问用户。问题用用户可理解的语言说明选择会改变什么，不能要求用户先读内部Contract。

## 比较候选并明确推荐

对每个真正可行的候选使用同一比较维度：

```text
满足和不满足的Product场景
唯一owner与数据真相
允许和禁止的依赖
公共边界、schema与兼容影响
真实生产consumer及接线时点
正常/失败/取消/降级/隐私行为
外部副作用发生前后的停止点
history、dirty和revision推进条件
长期收益、长期成本、可逆性和退出条件
测试、迁移、人工验收及下游任务影响
```

只保留有实质差异的候选；不要把命名或措辞差异伪装为架构选项。必须给出一个明确推荐，解释它为何最符合Product和既有边界、放弃了什么、哪些下游决定随之锁定。若证据不足以推荐，把缺失证据放入`FRONTIER`，不要伪造共识。

## 完成状态矩阵

任何用户工作流、公共DTO、port、状态机或外部副作用都必须覆盖以下矩阵；不存在的状态也要说明为什么不适用：

| 状态 | 必须回答 |
| --- | --- |
| 正常 | 成功结果、唯一owner、commit点、revision/history/dirty变化、consumer可见结果 |
| 失败 | typed失败、失败发生位置、Project与外部状态是否改变、恢复动作 |
| 取消 | 谁可取消、取消窗口、before/after commit语义、资源清理、可重试性 |
| 降级 | 能否降级、用户可见差异、能力探测owner；不允许时明确typed blocked |
| 隐私 | 读取/持久化/日志/上传的数据、保留期、敏感路径或内容暴露；无新增数据流时明确说明 |

反向检查DTO能表达全部结果，failure/cancel/degraded不会挤入含糊布尔值；检查外部副作用之前和之后的原子边界，以及revision只在既定成功commit条件下推进。存在无法表达的状态时，不得完成设计评审。

## 锁定owner、consumer与原子阶段

每项决定必须写明：

```text
唯一长期owner和明确非owner
允许依赖、禁止反向依赖和第三方边界
公共API/DTO/Protocol/schema是否变化
每个foundation的真实生产consumer
外部I/O、mutation、commit、history和revision边界
foundation、consumer-ready、cutover、产品闭环各阶段
旧路线、临时foundation和过渡分支的删除/退出条件
```

foundation不得只有测试consumer。完整可复用公共边界可先于UI，但必须已有稳定生产价值和明确真实consumer。不得建议test-only公共入口、双owner、双writer、shadow、假adapter、双跑、fallback、兼容字段或第二产品路线。

技术路线变化遵守ADR-0006：首次发布前开发artifact默认无兼容义务；原子cutover同批删除旧owner、reader、writer、migration、fallback、字段和测试oracle。新兼容义务必须登记真实外部对象、期限和退出条件，并显式supersede旧决定。

## 判断是否创建ADR

只在以下三项同时成立时建议ADR：

```text
决定难以逆转或替换成本长期显著
对缺少该决策上下文的维护者而言，正确选择并不明显
至少两个真实可行方案之间存在需保存的重要取舍
```

缺任一项就写入既有Product、Architecture、Contract或阶段Plan的合适owner，不创建ADR。ADR只记录背景、选择、被拒方案、后果和替换条件；不得把字段、状态机、行为矩阵或API细节写成另一份Contract。ADR不自动授权实现。

## 形成决策包

在请求接受或发布实施前输出一个自足决策包：

```text
目标与非目标
Product/PRD锚点及ID；没有则明确说明
VERIFIED事实与证据
CONFLICT及阻塞影响
候选、长期利弊、明确推荐和放弃项
正常/失败/取消/降级/隐私矩阵
唯一owner、依赖、公共边界、真实consumer
原子阶段、退出/删除条件和ADR判断
DECIDED、DEFERRED与最小FRONTIER
下游Contract、测试、文档、迁移和人工验收影响
当前决定是否仅供评审、是否允许实施/提交/发布
```

战略审核先检查Product与Accepted边界、Contract内部一致性、可实现性、数据损坏、双owner和错误提交风险，再检查状态矩阵、DTO表达力、副作用边界和revision条件。返修复审只验证已列问题和其直接影响，不借机扩写无关设计。

## 发布边界完整的子任务

将已决定路线组织为顺序、可回流、边界完整的任务。任务不设固定时长上限，也不得仅因预计时长、token或对话长度机械拆分；只有范围包含多个可独立验收结果、文件或owner冲突、需要新增权限或外部环境，或继续执行会降低可审查性与安全性时才拆分。每个任务只设一个主要可验证结果，并给出可直接复制到新对话的提示词，至少包含：

```text
任务编号、性质、范围与安全检查点
目标与非目标
当前阶段、前置成果和优先阅读文档
直接Product/PRD文档及需求/场景ID；无锚点时明确说明
允许和禁止修改的文件范围
owner、依赖和不得破坏的不变量
预期交付物和最终生产consumer
聚焦自动测试、扫描和手动验收
无法在当前授权、owner边界或环境内完成时的安全停止线
是否只做设计、允许实现、允许checkpoint、允许提交或发布
回流所需的diff、证据、风险和未决项
```

大型原子门可累积在专用`integration/*`分支或独立worktree。只有聚焦测试、`git diff --check`和归属审计通过，且分支、提交说明和`PROJECT_CONTEXT`明确标记未完成时，才能在用户授权后建立checkpoint。checkpoint不等于Accepted或可合并。

范围包含多个可独立验收结果、跨owner冲突或需要新增授权与外部环境时才继续拆分，不因预计时长、token或对话长度缩减验收。cutover太大时先准备consumer，不先切owner/schema让调用方长期追赶。最终任务必须包含旧路线删除扫描、全量门、正式入口人工验收和战略复审。

## 复审回流

收到子任务结果后：

1. 先核验branch/HEAD/status/cached diff、真实diff归属和任务停止线。
2. 对照决策包检查目标、非目标、owner、依赖、状态矩阵、consumer、旧路线删除和验证证据。
3. 将每项结论更新为`VERIFIED`、`CONFLICT`、`DECIDED`或带条件的`DEFERRED`；实现完成不自动把战略决定改为`Accepted`。
4. 只有阶段能力、完成状态或下一步真实变化，且任务具有写入授权时，才更新`PROJECT_CONTEXT`；公开面变化同步owner、`__all__`、Contract、API Map和测试。
5. 给出接受、聚焦返修或安全停止结论。阻塞仅限真实边界、一致性、可实现性、数据、owner或提交风险。
6. 发布下一子任务时重新生成完整可复制提示词，不依赖旧聊天上下文。

## 强制Git提交与checkpoint判断

每次实施回流复审、正式`Accepted`登记完成或准备发布下一实施子任务前，都必须重新评估当前战略链累积成果是否已经形成安全Git边界。不得因为单个子任务禁止Git操作，就省略战略总对话对整体可提交性的判断。

交付必须给出且只给出以下一种Git结论：

```text
Git结论：可以正式提交
Git结论：可以建立checkpoint，等待用户授权
Git结论：暂不能提交
```

`可以正式提交`只用于当前可独立交付的范围已完成必要复审、自动验证和人工门，且没有需要与后续任务原子完成的owner/schema/writer切换、已知失败或未删除旧路线。结论同时列出建议显式暂存的文件、验证证据、范围外既有diff和建议提交信息。

`可以建立checkpoint，等待用户授权`只用于符合根`AGENTS.md`集成分支或独立worktree规则的未完成战略门；必须列出目标分支、显式暂存范围、已通过验证、剩余consumer/人工门、未完成标记和建议checkpoint提交信息。checkpoint仍不得表述为功能完成、`Accepted`、可合并或可发布。

`暂不能提交`必须说明缺失的具体门、继续提交会造成什么风险，以及在哪个回流点重新判断。设计仍为`DECIDED`、正式接受登记未完成、真实入口人工门失败、cached diff异常、范围归属不清或原子接线尚未闭合时，默认使用此结论。

上述结论只是提交资格和下一动作提醒，不是Git授权。未经用户明确要求，始终不得暂存、commit、merge、rebase或push；用户授权后仍只显式暂存已核验归属文件，不得使用`git add -A`。

## 保存跨对话Frontier快照

对话结束或切换前，默认在战略回复和可复制回流提示词中保存自足快照，不建立临时台账。只有阶段能力、完成状态或下一步真实变化，且任务具有写入授权时，才更新`PROJECT_CONTEXT`；不得仅为跨对话恢复修改阶段文档。快照包含：

```text
当前目标与Product锚点
基线branch/HEAD及相关changeset
VERIFIED事实和证据owner
DECIDED但尚未Accepted的决定
CONFLICT及所需确认
DEFERRED及重开条件
FRONTIER问题、依赖顺序和每个答案的下游影响
已发布/已回流子任务及验证状态
下一允许动作、写入/提交/发布授权和安全停止线
```

下一对话先从仓库真实来源重验快照，不把快照本身当authority。发现漂移时标`CONFLICT`或更新为新的`VERIFIED`事实，再继续决策树。
