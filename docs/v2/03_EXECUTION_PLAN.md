# Movix V2 执行计划

> 文档状态：Draft 1.0  
> 本计划描述推荐顺序、交付物和验收门禁；当前仅生成计划，不执行 V2 开发。

## 1. 执行策略

采用“干净内核 + 纵向切片”策略：

- 旧 Movix 冻结为参考实现，不继续叠加桥接层。
- V2 从可运行的最小工程开始。
- 每个阶段必须形成用户可验证的闭环，而不是只创建抽象类。
- 每个阶段通过门禁后再进入下一阶段。
- 预览、导出、AI 和云能力不提前污染时间轴核心。

## 2. 仓库策略

### 推荐方案

1. 给旧项目创建最终标签，例如 `legacy-final`。
2. 新建独立 V2 仓库，初期保持私有。
3. 从旧仓库迁移经过审计的 Domain/Application 代码和测试。
4. 不复制旧 Widget、旧资源包、用户数据、缓存和未经确认授权的素材。
5. 保留旧仓库只读，用于对照功能和制作迁移样例。

如果决定继续使用当前仓库，应建立 orphan/new-history 分支或明确 `legacy/` 边界，避免 V2 同时导入旧 `src.widgets`。

## 3. 阶段总览

| 阶段 | 目标 | 核心交付物 | 退出条件 |
|---|---|---|---|
| M0 | 冻结范围和技术决策 | 需求、设计、ADR、仓库骨架 | 范围和关键规则明确 |
| M1 | 建立工程质量基线 | pyproject、CI、日志、测试框架 | 空应用可构建、测试、启动 |
| M2 | 稳定领域内核 | Project/Asset/Timeline/Command | 纯 Python 不变量测试通过 |
| M3 | 项目持久化闭环 | V2 schema、Repository、迁移框架 | create/save/load 往返通过 |
| M4 | 时间轴只读 V2 | TimelineView、Projection、Viewport | 真实项目可稳定显示 |
| M5 | 时间轴编辑闭环 | Add/Move/Trim/Split/Delete/Undo | 单一 Session 完成完整编辑 |
| M6 | 基础预览 | PlaybackClock、RenderPlan、Backend | 视频/图片/音频可预览 |
| M7 | 属性与叠加内容 | Inspector、文本、字幕、贴纸 | 类型化编辑闭环完成 |
| M8 | 基础导出 | ExportPlan、FFmpeg backend | 可取消并成功导出样例项目 |
| M9 | 兼容与恢复 | 旧项目导入、autosave recovery | 迁移不覆盖原项目 |
| M10 | 开源准备 | 文档、许可证、打包、贡献流程 | 候选版本可公开发布 |

## 4. M0：产品与架构冻结

### 工作项

- 审阅三份 V2 文档并确认 MVP 范围。
- 建立功能清单：保留、延期、删除、重新设计。
- 完成首批 ADR：仓库、工程格式、时间精度、主轨规则、预览后端、导出策略、FFmpeg 分发。
- 从旧项目选取匿名、可再分发的小型测试媒体。
- 审计旧仓库是否包含密钥、用户数据、大文件和无授权资源。

### 验收

- 所有 P0 需求都有唯一 ID。
- “主轨是否允许间隙/重叠”等核心规则没有口头歧义。
- 明确哪些旧代码允许迁移，哪些只允许参考。
- 没有开始复制旧 Widget。

## 5. M1：工程骨架与质量基线

### 工作项

- 创建 `pyproject.toml`，固定受支持 Python 版本。
- 建立 `movix` 包、测试目录和最小 Qt 入口。
- 配置 Ruff、类型检查、pytest、coverage。
- 建立 Windows/Linux CI；Qt 测试使用 offscreen。
- 提供统一日志、配置和应用版本信息。
- 增加 pre-commit（可选但推荐）。

### 验收

- 新环境按照 README 可以安装并启动空窗口。
- CI 执行 lint、type check 和 tests。
- Domain 测试不安装/导入 Qt 也可以运行。
- 依赖清单没有隐式使用系统全局 Python 包。

## 6. M2：领域内核

### 工作项

- 审计并迁移现有 `values/entities/enums/services`。
- 引入 Asset 与 Clip 分离模型。
- 用 Typed Payload 替换 `specifics: dict`。
- 封装 Project 可变集合，禁止外部直接 append/remove。
- 完成基本命令和事务型 CompositeCommand。
- 明确 `success/changed/failure` 语义。
- 建立随机命令序列和序列化属性测试。

### 首批 Command

- Add/Remove/Update Track
- Add/Remove/Move/Trim/Split Clip
- Update Transform/Speed/Volume
- Composite

### 验收

- 所有命令覆盖成功、失败、undo、redo。
- 失败命令不改变任何可观察状态。
- Composite 子命令失败会回滚。
- 无 PySide6/FFmpeg/文件系统依赖。
- 领域 API 中没有旧 `item_info_data` 字段或常量。

## 7. M3：EditorSession 与持久化

### 工作项

- 实现唯一 Project 所有权的 EditorSession。
- 实现 revision、dirty、selection、playhead 和统一 history。
- 定义应用事件与订阅生命周期。
- 定义 ProjectRepository Protocol。
- 建立 V2 DTO/schema、校验器和迁移框架。
- 实现原子保存、自动保存、防抖和恢复文件。
- 处理“保存进行中又产生新 revision”的竞态。

### 验收场景

```text
create project
→ execute commands
→ dirty=True
→ save revision N
→ dirty=False only when current revision == N
→ close
→ reopen
→ normalized project equality
```

- 损坏文件返回结构化错误。
- 自动保存失败不会清除 dirty。
- UI 无法获取可变 Project 引用。

## 8. M4：只读时间轴 V2

### 工作项

- 实现 TimelineProjection 和不可变 TimelineSnapshot。
- 实现 viewport、zoom、scroll、track origin 和时间刻度。
- 新建 TimelineView/Scene，不迁移旧 Scene。
- 根据 ClipId 做 Scene item diff。
- 实现轨道标题、锁定/静音/隐藏展示。
- 实现选择显示、播放头和可视区域虚拟化基础。
- 异步加载缩略图和波形占位。

### 验收

- 打开包含不同轨道的项目后显示正确。
- 缩放/滚动不改变 Project。
- Scene 中每个业务图元只持有 ID/ViewModel。
- 10,000 Clip 基准有记录且不存在明显 O(n²) 热路径。
- TimelineView 不导入 persistence 实现。

## 9. M5：时间轴编辑闭环

按以下顺序逐个形成纵向切片，不并行铺开：

### M5.1 Move

```text
mouse press → ghost drag → mouse release
→ Presenter.move
→ Session.execute(MoveClip)
→ revision event
→ Projection
→ Scene diff
→ autosave
```

验收：同轨、跨轨、锁定、非法类型、负时间、主轨冲突、undo/redo、重启保持。

### M5.2 Add/Remove

- 从媒体库拖入轨道。
- 删除选择项。
- Undo 恢复原轨道和顺序。

### M5.3 Trim/Split

- 左右边缘裁剪。
- 播放头处分割。
- 源时间连续性和速度换算正确。

### M5.4 多选与复合操作

- 多选移动、删除。
- 一个用户动作对应一个历史节点。

### 阶段总验收

- 所有时间轴修改只经过 Session。
- 只有一个 Undo/Redo 历史。
- Scene 不保存项目文件。
- 没有 `item_info_data` 兼容投影。
- 手工测试清单与自动测试全部通过。

## 10. M6：基础播放与预览

### 原型门禁

在全面实现前，用最小原型比较 Qt Multimedia 与选定替代方案：

- 首帧时间
- Seek 延迟
- 多视频节点行为
- 音画同步
- Windows/Linux 可用性
- 关闭和资源释放稳定性

通过 ADR 固化选择。

### 工作项

- 实现 PlaybackClock 状态机。
- 完成 RenderPlan 和 diff。
- 实现视频、图片和音频节点。
- 实现基础 transform、opacity、volume、speed。
- 异步错误和资源生命周期处理。
- 建立确定性 fake backend 测试。

### 验收

- 播放、暂停、停止、Seek、逐帧正常。
- Clip 进入/离开播放范围时节点正确创建/销毁。
- 修改 Project 后旧 revision 的后台结果被丢弃。
- 关闭项目后无存活播放器线程访问已销毁 QObject。

## 11. M7：属性面板、文本、字幕和贴纸

### 工作项

- 建立 typed InspectorViewModel。
- 属性控件只发送细粒度 Intent。
- 实现视频变换、速度、音量等 Update Command。
- 实现 TextClipData、SubtitleClipData、StickerClipData。
- 实现字幕批量同步的原子命令。
- 实现 SRT 导入/导出。
- 定义字体发现、缺失字体和 fallback 策略。

### 验收

- 点击字幕不会进入视频属性逻辑。
- 字幕内容和样式保存/重载等价。
- 属性失败不会导致 UI 和 Session 分叉。
- 预览和后续导出使用同一文本布局参数。

## 12. M8：基础导出

### 工作项

- 定义 ExportRequest、ExportPlan、Progress 和 CancelToken。
- 选定 FFmpeg filter graph 或帧合成策略并记录 ADR。
- 导出使用 ProjectSnapshot，不读取 Widget。
- 实现临时输出、成功替换和取消清理。
- 捕获 FFmpeg stderr，限制控制台噪声。
- 建立短媒体 golden/sample 测试。

### 验收

- 导出不阻塞 UI。
- 取消后没有伪成功文件。
- FFmpeg 非零退出码必定成为失败状态。
- 基础视频、图片、音频、文本的时间范围与预览一致。
- 导出过程不修改 EditorSession Project。

## 13. M9：旧项目迁移与恢复

### 工作项

- 编写旧格式只读解析器。
- 将旧嵌套字典映射为 V2 DTO，再进入 Domain 校验。
- 输出迁移报告：修复项、跳过项、缺失资源、未知字段。
- 建立脱敏旧工程 fixture。
- 实现 autosave/recovery UI。

### 验收

- 导入操作不覆盖旧项目。
- 无效时间、缺字段和字幕特殊结构有明确处理。
- 导入后保存为原生 V2，再次加载不依赖兼容模块。
- compatibility 包不被正常 V2 编辑路径导入。

## 14. M10：开源与发布准备

### 工作项

- 确认 LICENSE 和依赖许可证报告。
- 清理历史中的密钥、大文件和无授权资源。
- 完成 README、安装、架构、贡献、行为准则、安全政策。
- 增加 Issue/PR 模板和开发路线图。
- 建立可重复的 Windows 打包流程和校验值。
- 明确 FFmpeg 获取方式及其许可证说明。
- 执行可访问性、国际化和崩溃日志基础检查。

### 验收

- 全新机器可以按文档完成安装或使用发布包。
- CI 和发布流程不依赖开发者本机路径。
- 示例媒体具备明确许可。
- 首批 `good first issue` 不涉及核心状态所有权。

## 15. 测试门禁

每个 PR 至少满足：

- 新行为有测试。
- Domain/Application 测试无 Qt 依赖。
- 不新增裸 `except Exception: pass`。
- 不新增 Widget → JSON 直接写入。
- 不新增第二个可变 Project 所有者。
- 不新增完整项目字典 Signal。
- 格式化、静态检查、类型检查和单元测试通过。

里程碑合并前额外满足：

- 手工验收清单完成。
- 性能基线未出现未解释退化。
- 文档与代码接口一致。
- 已知限制进入 Issue/roadmap，不隐藏在注释中。

## 16. 提交与分支规范

- 主分支始终可测试、可启动。
- 功能分支围绕单个纵向切片，不以“创建所有接口”作为一个大提交。
- 重构提交和行为变更尽量分开。
- 每个里程碑创建 tag。
- 大型设计改变先提交 ADR，再提交实现。
- 不把生成缓存、用户工程、媒体缩略图或本地 FFmpeg 日志提交到仓库。

## 17. 风险控制

| 风险 | 早期信号 | 应对 |
|---|---|---|
| 再次出现双状态 | View/Presenter 保存 Project 或 dict | 依赖测试和代码评审门禁 |
| 过度设计 | 大量接口没有可运行调用者 | 每阶段要求纵向闭环 |
| 预览后端不可控 | Seek/关闭频繁崩溃 | M6 前做隔离原型和 ADR |
| 导出与预览分叉 | 两套可见性和时间算法 | 强制共享 RenderPlan 语义测试 |
| 项目格式僵化 | 领域类直接 JSON 序列化 | DTO + schema migration |
| 开源授权问题 | 仓库含来源不明资源 | M0 审计，M10 自动检查 |
| 性能后置 | 数千 Clip 才暴露 O(n²) | M4 建立基准并持续运行 |

## 18. 暂停与回退条件

出现以下情况时暂停新增功能，先修复架构：

- 同一窗口出现第二个长期存活的可变 Project。
- 任意功能绕过 Session 直接修改领域集合。
- Preview 或 Export 开始读取 Qt Widget 作为数据源。
- Undo 需要完整项目深拷贝才能工作。
- 保存失败仍清除 dirty。
- 后台线程直接访问或修改 Qt Scene。

## 19. 推荐的第一个开发迭代

只完成以下内容：

1. 新仓库骨架、pyproject 和 CI。
2. 迁移并精简 TimePoint、TimeSpan、Project、Timeline、Track、Asset、Clip。
3. 实现 AddClip、MoveClip、RemoveClip 和 History。
4. 实现内存 Repository 和 JSON Repository 最小版本。
5. 创建命令行或无复杂 UI 的验收程序：创建项目、添加 Clip、移动、撤销、保存、重载。

该迭代不实现复杂 Qt 时间轴。先证明唯一状态源和持久化闭环，再进入 TimelineView。

## 20. 完成定义

V2 首个可开源版本只有在以下条件同时满足时才算完成：

- P0 需求全部验收。
- Project 是唯一可变编辑状态。
- 时间轴、预览、导出均不读取 Widget 内部数据。
- 所有已发布编辑操作可撤销并可持久化。
- 项目格式有版本、迁移和损坏处理。
- 自动化测试、打包、安装和贡献文档可由第三方复现。
- 仓库通过许可证和敏感信息审计。

