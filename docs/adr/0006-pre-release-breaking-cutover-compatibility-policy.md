# ADR-0006：首次正式发布前的破坏性 cutover 与兼容政策

- 状态：**Accepted**
- 日期：2026-08-11
- 决策类型：开发治理与架构真实来源规则
- Product锚点：无直接Product需求ID；本ADR不新增或重新设计Product场景
- 直接影响范围：Expected Media当前路线，以及`OPEN-050`、`OPEN-051`、`OPEN-053`和`MA-SC-042`–`MA-SC-050`的后续Admission设计

本ADR是Movix首次正式发布前兼容政策的唯一真实来源。它只规定开发期artifact、schema演进、破坏性cutover和兼容例外的治理边界；不替代Product对用户行为的要求，不把当前代码能力提升为Product完成，也不授权本ADR之外的实现或发布。

## Context

Movix当前仍处于首次正式发布前的开发阶段。v0.1–v0.3 Project schema、测试fixture、example、smoke文件以及各阶段的migration文字在开发中承担过不同职责，但这些名称和文件本身不能证明存在真实外部数据、真实用户、外部集成或发行支持期。若不设统一政策，开发期迁移入口很容易被误读为长期产品兼容承诺，并迫使新owner长期保留旧reader、writer、fallback或兼容字段。

当前Expected Media已经影响后续Media admission边界，但本批不重新设计`OPEN-050`、`OPEN-051`、`OPEN-053`或`MA-SC-042`–`MA-SC-050`。这些场景的公开产品语义仍由对应Product/Contract拥有；本ADR只规定在它们重新设计和接线时如何处理旧路线。

## Decision

### 1. 首次正式发布前的默认规则

在首次正式发布前，开发期artifact默认没有向后兼容义务。以下内容不构成发布承诺、外部格式保证或长期支持窗口：

| 开发期artifact | 本身表达的含义 | 不表达的含义 |
| --- | --- | --- |
| schema编号或schema文件 | 某一开发阶段的格式形状和测试输入 | 版本升级后的读取保证、降级writer或发行支持期 |
| 测试fixture、vector和test oracle | 当前契约/实现的回归证据 | 外部用户数据、公开样本格式或永久不变的断言 |
| example与兼容薄委托 | 开发、演示或调用方迁移材料 | 稳定SDK、公开CLI输入保证或长期调用方承诺 |
| smoke文件和人工验收脚本 | 当前机器/当前产品入口的验证证据 | 发布平台矩阵、发行验收或未来版本支持范围 |

“legacy”或“migration”文字也只描述开发阶段的历史输入或当前过渡事实，除非通过第3节的兼容登记明确建立例外。能够打开文件、fixture仍能解析或example仍能运行，都不能单独推出兼容义务。

### 2. 允许原子破坏性替换

技术路线改变时，允许在受影响能力内原子执行破坏性替换。一次可合并的cutover必须满足：

1. 新owner、reader、writer、schema和真实consumer已准备好最终边界，并在同一切换范围内接线；
2. 旧owner、reader、writer、migration、fallback、兼容字段、compatibility adapter、shadow state和旧测试oracle在同一变更中删除或重写；
3. 所有调用方、fixture、example和smoke同时切到唯一新路线，不能按schema、异常、feature flag、调用方类型或环境选择新旧路线；
4. cutover后的稳定分支只有一条产品路径；不能用双writer、双reader、双owner、fallback或第二产品路径换取暂时绿色；
5. 删除扫描、受影响测试、Contract/索引/Context同步和必要人工验收完成后，才可称为产品闭环或发布准备完成。

“原子”指公开owner和真实调用方的语义切换范围原子，不要求把无关领域捆入同一changeset。若切换过大，应继续准备最终consumer并在专用集成分支保存明确不得合并或发布的checkpoint；checkpoint不构成兼容承诺，也不允许保留旧路线作为长期fallback。

### 3. 兼容义务的唯一例外

只有在以下信息被明确登记到对应的当前Contract/ADR，并由唯一owner接受后，才能要求兼容：

- 真实外部数据的来源、格式范围、数据owner和可验证样本；
- 真实用户或外部集成的身份、使用入口和受影响能力；
- 支持期限、起始版本、支持的读取/写入方向以及不支持的范围；
- 退出条件、迁移/弃用责任人、迁移失败处理和删除旧路线的时间点；
- 可重复的验收证据，以及支持终止后删除reader、writer、migration、fallback、兼容字段和旧oracle的条件。

仅有内部schema编号、仓库内fixture、example、smoke、历史Plan或“以前能打开”不能完成该登记。未登记的旧路线默认按第1节处理。

### 4. Supersede规则与当前状态

本ADR显式supersede以下文档中把首次正式发布前的v0.1–v0.3 Project输入、reader/migration、schema编号或开发artifact表述为无期限兼容义务的部分：`docs/formats/PROJECT_JSON_V0_1.md`、`docs/formats/PROJECT_JSON_V0_2.md`、`docs/formats/PROJECT_JSON_V0_3.md`、`docs/formats/PROJECT_JSON_V0_4.md`的legacy migration政策段、`docs/media/EXPECTED_MEDIA_BASELINE_V0_1.md`的legacy/v0.3到v0.4 cutover段，以及`docs/app/`和`docs/program/`中只描述迁移前旧路线的相应Contract段。这里supersede的是兼容政策解释，不是抹除格式语义、当前开发行为或历史证据。

上述旧文档仍可保留格式历史、当前开发行为和迁移背景，但不再拥有兼容政策；它们不得与本ADR并列作为第二个真实来源。任何继续保留的兼容入口都必须符合第3节，或明确标注为待supersede的开发过渡。Product/Requirements中的用户行为要求不由本ADR静默修改；其中与本政策存在疑义的“支持legacy”文字见本批扫描报告，必须由后续Product/Contract决策显式收口。

当前v0.1–v0.3 Project兼容决定进入**待supersede**状态：它们不是首次正式发布的支持承诺，也不授权继续扩大旧reader/migration范围。v0.4-only media admission重新设计完成并通过对应审核前，以下工作暂停：

- `R1A-R2`；
- `R1B`；
- `R2B2`；
- `R2B3`。

暂停只表示停止沿用旧兼容/Admission假设，不表示相关Product场景完成、失败或被本ADR重新定义。恢复时必须先以v0.4-only media admission为唯一新输入，显式supersede受影响旧Contract，再按第2节原子接线并删除旧路线。

### 4.1 v0.4-only reset后续状态（2026-08-11）

`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。该设计固定：`movix.project.v0.4`成为唯一产品Project格式；删除v0.1-v0.3 runtime reader/migration、Accept Current Media与opaque/legacy路线；fresh完整unverified observation允许首次消费；expected baseline只用于检测后续变化，并只由正式Import首次建立、显式Replace替换，Relink不重置。

该设计已显式supersede旧Product的`OPEN-051`/`OPEN-053`结论、旧Expected Media acceptance事务、旧Preflight `MEDIA_UNVERIFIED`/`ACCEPT_MEDIA`恢复政策、Project v0.1-v0.3 runtime migration政策，以及app/Preview/Export中依赖这些路线的当前Contract结论。ADR-0006本身不被supersede，继续是唯一兼容政策来源；当前大型集成changeset已完成全部consumer迁移和最终人工门，v0.4-only Media cutover = Accepted，当前原子changeset允许进入最终提交，但仍保持未合并、未发布状态。

## Consequences

- 开发可以按最终owner重做schema、fixture、example和smoke，不需要为内部历史名称支付长期兼容成本。
- 旧路线的保留理由必须从“仓库里已有”升级为可审计的外部数据/用户/集成登记，并带有支持期限和退出条件。
- 历史Contract可以继续帮助理解迁移过程，但其兼容措辞需要在后续领域更新中被显式标记为historical、superseded或待supersede；本批不批量改写无关历史文档。
- v0.4-only media admission是恢复`R1A-R2`、`R1B`、`R2B2`、`R2B3`的前置设计门；本ADR不代替这些任务的Product、Contract、测试或人工验收。
- 即使reset设计通过，实施仍必须作为一个原子changeset切换schema/owner/writer及全部consumer并删除旧路线；设计文档不能把未实现API或Product场景登记为当前完成。

## Non-goals

- 不修改生产代码、测试、依赖、fixture、example、smoke文件或Git历史；
- 不重新设计`OPEN-050`、`OPEN-051`、`OPEN-053`或`MA-SC-042`–`MA-SC-050`；
- 不把v0.4实现、现有legacy reader或Expected Media当前代码状态宣称为正式发布完成；
- 不为任何特定外部格式、用户群或集成建立兼容例外；这必须另行登记并由对应owner接受；
- 不批量改写历史Contract、Product或阶段Plan中的legacy/migration文字。

## Verification obligations

后续每次schema、owner或公共行为cutover至少要证明：受影响旧owner/reader/writer/migration/fallback/兼容字段/旧oracle已删除；新路线没有按异常或环境回退；相关Contract、API Map、`PROJECT_CONTEXT.md`和索引只保留一个当前政策；登记的兼容例外包含真实对象、支持期限和退出条件；发布前扫描不把fixture、example或smoke误列为支持矩阵。

本ADR的当前文档校验只包括Markdown链接、兼容政策冲突扫描和`git diff --check`。不运行pytest，不暂存，不提交。

## Replacement triggers

只有首次正式发布后，或出现已登记的真实外部数据/用户/集成并需要明确支持窗口时，才需要另行建立发布后兼容ADR。新ADR必须明确supersede本ADR的适用范围，写出支持版本、退出条件、迁移owner和删除旧路线的验收证据；在新ADR接受前，本ADR仍是唯一兼容政策来源。
