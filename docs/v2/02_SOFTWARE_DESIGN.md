# Movix V2 软件设计书

> 文档状态：Draft 1.0  
> 对应需求：`01_REQUIREMENTS_ANALYSIS.md`  
> 设计目标：单一状态源、纯领域核心、可替换基础设施、可测试 Qt 边界。

## 1. 设计原则

1. **Project 是唯一可变编辑状态**：每个窗口只有一个 `EditorSession` 和一个 Project。
2. **所有持久编辑都通过 Command**：UI、预览和后台任务不得直接修改 Project。
3. **读模型与写模型分离**：Scene、属性面板和预览消费不可变 Snapshot/ViewModel。
4. **Qt 是外层适配器**：领域和应用代码不得依赖 QObject、Signal 或 Widget。
5. **文件格式不是运行时模型**：JSON DTO 只存在于 persistence 边界。
6. **预览和导出共享组合语义**：两者消费相同 RenderPlan，而非各自遍历项目。
7. **后台工作显式建模**：任务有状态、取消、错误、进度和关闭协议。
8. **不吞异常**：错误在合适边界转换为结构化结果并记录上下文。

## 2. 总体架构

```text
┌───────────────────────────────────────────────────────────┐
│ UI / PySide6                                              │
│ MainWindow, TimelineView, PreviewView, Inspector, Dialogs │
└───────────────────────┬───────────────────────────────────┘
                        │ UI Intent / ViewModel
┌───────────────────────▼───────────────────────────────────┐
│ Presentation                                              │
│ Presenters, Qt adapters, ViewModels, UI state             │
└───────────────────────┬───────────────────────────────────┘
                        │ Use cases / Commands / Queries
┌───────────────────────▼───────────────────────────────────┐
│ Application                                               │
│ EditorSession, CommandBus, History, Playback, RenderPlan  │
│ ProjectService ports, Task orchestration                  │
└───────────────┬───────────────────────────┬───────────────┘
                │                           │ Ports
┌───────────────▼──────────────┐  ┌─────────▼────────────────┐
│ Domain                       │  │ Infrastructure            │
│ Project, Timeline, Track,    │  │ JSON repo, FFmpeg, cache, │
│ Clip, values, invariants     │  │ filesystem, Qt multimedia │
└──────────────────────────────┘  └──────────────────────────┘
```

依赖方向：外层可以依赖内层，内层不得反向依赖外层。Infrastructure 实现 Application 定义的端口。

## 3. 推荐目录结构

```text
movix/
  domain/
    entities.py
    values.py
    enums.py
    errors.py
    services/
      timeline_rules.py
      composition.py
  application/
    session.py
    commands/
    queries/
    events.py
    history.py
    playback.py
    render_plan.py
    ports/
      project_repository.py
      media_probe.py
      preview_backend.py
      export_backend.py
      task_runner.py
  presentation/
    timeline_presenter.py
    preview_presenter.py
    inspector_presenter.py
    viewmodels.py
  infrastructure/
    persistence/
      json_repository.py
      schema.py
      migrations/
    media/
      ffprobe_service.py
      thumbnail_service.py
      waveform_service.py
    preview/
    export/
    logging/
  ui/qt/
    app.py
    main_window.py
    timeline/
    preview/
    inspector/
    dialogs/
    adapters/
tests/
  unit/
  integration/
  ui/
  e2e/
docs/
  architecture/
  adr/
```

包名最终可调整，但依赖边界不得因为目录名称变化而消失。

## 4. 核心领域模型

### 4.1 聚合关系

```text
Project
├── ProjectSettings
├── AssetLibrary
│   └── Asset*
└── Timeline
    └── Track*
        ├── Clip*
        └── Transition*
```

`Project` 是一致性边界。外部代码不能获得其可变内部集合后任意修改。

### 4.2 Asset

Asset 描述源媒体，不描述它在时间轴的位置。

```python
Asset(
    id: AssetId,
    kind: AssetKind,
    uri: MediaUri,
    duration: TimeSpan,
    metadata: MediaMetadata,
    fingerprint: str | None,
)
```

### 4.3 Clip

Clip 是 Asset 在时间轴上的一次使用：

```python
Clip(
    id: ClipId,
    asset_id: AssetId | None,
    kind: ClipKind,
    timeline_range: TimeRange,
    source_range: TimeRange,
    transform: Transform,
    opacity: float,
    speed: float,
    volume: float,
    payload: TypedClipPayload,
)
```

约束：

- `timeline_range.duration > 0`
- `source_range.duration > 0`
- source range 不超出已知 Asset 时长
- `speed > 0`
- payload 类型必须与 ClipKind 匹配
- 时间单位在 Domain 内统一为整数毫秒

### 4.4 Track

Track 负责类型兼容和局部顺序，不负责像素位置。

- `VIDEO_MAIN`：主叙事轨，重叠/间隙策略由项目规则决定。
- `VIDEO_OVERLAY`：允许与其他视觉轨重叠。
- `AUDIO`：允许重叠，支持静音。
- `TEXT`、`SUBTITLE`、`STICKER`：视觉叠加轨。

锁定轨道拒绝编辑命令；隐藏和静音影响 RenderPlan，不删除数据。

### 4.5 Typed Payload

禁止使用无约束 `dict specifics` 作为稳定公共模型。使用可序列化类型：

- `VideoClipData`
- `AudioClipData`
- `ImageClipData`
- `TextClipData`
- `SubtitleClipData`
- `StickerClipData`
- `TransitionData`

扩展字段可放在受控的 `extensions: dict[str, JsonValue]`，不能替代正式字段。

## 5. EditorSession 设计

### 5.1 职责

- 持有唯一 Project。
- 执行和撤销 Command。
- 管理 revision、dirty、selection 和 playhead。
- 发布应用事件。
- 提供不可变查询结果或隔离 Snapshot。
- 协调自动保存，不直接操作 Qt。

### 5.2 不负责

- 不创建 QGraphicsItem。
- 不运行 FFmpeg 命令。
- 不显示对话框。
- 不保存 UI 几何状态。
- 不向调用者暴露可变 Project 引用。

### 5.3 API 草案

```python
class EditorSession:
    def load(self, project: Project) -> None: ...
    def execute(self, command: Command) -> CommandResult: ...
    def undo(self) -> CommandResult: ...
    def redo(self) -> CommandResult: ...
    def project_snapshot(self) -> ProjectSnapshot: ...
    def timeline_snapshot(self, viewport: Viewport) -> TimelineSnapshot: ...
    def render_plan(self, at: TimePoint) -> RenderPlan: ...
    def select(self, request: SelectionRequest) -> None: ...
    def seek(self, at: TimePoint) -> None: ...
```

UI 不得访问 `_project`，也不提供返回可变 Project 的公共 `project` 属性。

## 6. Command 和事务语义

### 6.1 CommandResult

```python
CommandResult(
    success: bool,
    code: ErrorCode | None,
    message: str,
    changed: bool,
)
```

“无变化”不应伪装成失败。比如设置相同属性可返回 `success=True, changed=False`，不进入历史、不增加 revision。

### 6.2 执行协议

```text
validate against current revision
→ apply atomically
→ push history only when changed
→ increment revision
→ mark dirty
→ publish event batch
→ schedule autosave
```

复合命令执行失败时必须撤销已应用子命令，不能停在半完成状态。

### 6.3 首批命令

- AddTrack / RemoveTrack / UpdateTrack
- AddClip / RemoveClip / MoveClip / TrimClip / SplitClip
- UpdateClipTransform / UpdateClipAudio / UpdateClipSpeed
- AddTransition / RemoveTransition / UpdateTransition
- AddSubtitleLine / RemoveSubtitleLine / UpdateSubtitleLine
- CompositeCommand

每个命令保存撤销所需的最小状态，而不是完整项目快照。

## 7. 查询、Projection 和 ViewModel

写操作使用 Command，读操作使用 Query/Projection。

### 7.1 TimelineSnapshot

```python
TimelineSnapshot(
    revision: int,
    tracks: tuple[TrackLayout, ...],
    items: tuple[TimelineItemLayout, ...],
    transitions: tuple[TransitionLayout, ...],
    selection: SelectionSnapshot,
    playhead_x: float,
)
```

它包含 Scene 所需的稳定字段，但不包含可变领域对象。

### 7.2 坐标规则

- Domain 只认识时间和轨道身份。
- Projection 认识 viewport、zoom、scroll 和像素。
- Qt Scene 使用 Scene 坐标；View 坐标必须在 Adapter 边界转换一次。
- 所有 x↔time、frame snap 和 track hit-test 集中测试。

### 7.3 属性面板

图元只保存 ClipId。选择改变后：

```text
SelectionChanged
→ InspectorPresenter.query(clip_id)
→ typed InspectorViewModel
→ Widget rendering
```

属性修改通过 `Update...Command` 返回 Session，不将完整字典从 Widget 发回。

## 8. TimelineView V2

### 8.1 职责

- 绘制轨道、Clip、转场、播放头、选择和拖拽反馈。
- 捕获鼠标、键盘和拖放意图。
- 在拖动期间维护临时 ghost 状态。
- 鼠标释放时提交一次 Command。
- 命令失败时恢复上一个 Snapshot 并显示错误。

### 8.2 禁止事项

- 不持有 Project。
- 不保存项目 JSON。
- 不拥有业务 UndoStack。
- 不根据数据嵌套形状猜测类型。
- 不在拖动过程中持续修改 Domain。

### 8.3 性能策略

- 使用 ClipId 到 QGraphicsItem 的映射做增量 diff。
- 只为可视时间范围创建昂贵缩略图节点。
- 轨道背景、刻度和 Clip 内容分层缓存。
- 缩略图和波形异步加载，返回结果携带 generation/revision，丢弃陈旧结果。

## 9. 播放与 RenderPlan

### 9.1 RenderPlan

RenderPlan 是某个 revision 和 playhead 下的不可变组合计划：

```python
RenderPlan(
    revision: int,
    playhead: TimePoint,
    visual_nodes: tuple[VisualNodeSpec, ...],
    audio_nodes: tuple[AudioNodeSpec, ...],
    transitions: tuple[TransitionSpec, ...],
)
```

Plan 负责说明“渲染什么”，Backend 负责“如何渲染”。

### 9.2 PreviewEngine

- 接收连续 RenderPlan。
- diff 新旧节点。
- 管理解码器和渲染节点生命周期。
- PlaybackClock 只产生时间，不修改 Project。
- Seek、暂停和关闭具有明确状态机。

建议状态：`STOPPED → PLAYING ↔ PAUSED → STOPPED`，导出不复用 UI 播放状态。

### 9.3 预览/导出共享边界

共享：可见性、源时间、层级、变换、音量、转场语义。  
不强制共享：Qt 实时渲染对象、FFmpeg filter 实例、缓存生命周期。

## 10. 媒体基础设施

### 10.1 MediaProbePort

```python
class MediaProbePort(Protocol):
    def probe(self, uri: MediaUri, cancel: CancelToken) -> MediaMetadata: ...
```

实现优先调用 ffprobe，并将原始 JSON 转为稳定 DTO。错误包含可诊断 stderr，但 UI 只展示安全摘要。

### 10.2 缓存

缓存目录不进入项目文件：

```text
cache/
  thumbnails/{asset_fingerprint}/...
  waveforms/{asset_fingerprint}/...
  proxies/{asset_fingerprint}/...
```

缓存键至少包含源文件指纹、生成参数和缓存格式版本。写入采用临时文件替换，失败结果不返回不存在的路径。

## 11. 持久化设计

### 11.1 文件布局建议

```text
project.movix/
  project.json
  autosave.json
  assets/          # 可选托管资源
  cache/           # 可删除，不作为工程事实
```

也可以使用单 JSON 文件；在首次实现前通过 ADR 确认目录工程还是单文件工程。

### 11.2 Schema

```json
{
  "schema_version": 1,
  "project": {},
  "assets": [],
  "timeline": {"tracks": []},
  "extensions": {}
}
```

领域对象不直接 `json.dump(asdict(...))`。使用显式 DTO Mapper，保证格式演进不受内部类名影响。

### 11.3 保存协议

```text
capture immutable snapshot
→ serialize and validate
→ write temporary file
→ flush/fsync where supported
→ atomic replace target
→ mark_saved(revision) only if current revision is compatible
```

如果保存期间又发生编辑，只能标记被保存的 revision，不能错误清除更新后的 dirty。

### 11.4 迁移

- 每个 schema 迁移是 `N → N+1` 的纯函数。
- 迁移前保留原文件备份。
- 旧 Movix 导入器位于单独 compatibility 包，不能渗入 Domain/UI。

## 12. 并发与线程模型

- UI 和 QGraphicsScene 只在 Qt 主线程访问。
- 媒体探测、缩略图、波形、代理生成和导出在 Worker 执行。
- Worker 输入使用不可变请求，输出使用 DTO，不携带 QObject。
- 每个任务包含 task_id、状态、进度、取消令牌和错误。
- 窗口关闭时先停止事件源，再取消任务，最后销毁 UI。
- revision/generation 用于拒绝过期异步结果。

不允许后台线程直接修改 EditorSession Project。

## 13. 错误处理与日志

### 13.1 错误分层

- DomainError：不变量或业务规则失败。
- ApplicationError：用例、历史、并发 revision 等错误。
- InfrastructureError：文件、FFmpeg、设备、网络错误。
- PresentationError：适配或展示失败。

### 13.2 日志

- 使用标准 logging 和结构化上下文字段。
- 日志包含 operation、project_id、clip_id、task_id、revision。
- 不记录字幕全文、用户路径之外的隐私内容或访问令牌。
- FFmpeg 默认捕获 stderr，按调试级别落盘，不直接淹没控制台。

## 14. 依赖注入与应用组装

仅在 composition root 创建具体实现：

```text
main()
→ create repository/media services/task runner
→ create EditorSession
→ create presenters
→ create Qt adapters/views
→ connect lifecycle
```

禁止使用全局 SignalBus 传递业务状态。跨模块交互通过 Session 事件、Presenter 接口或明确端口完成。

## 15. 测试设计

### 15.1 测试层级

| 层级 | 内容 | 是否需要 Qt |
|---|---|---|
| Domain unit | 值对象、不变量、Command、组合规则 | 否 |
| Application unit | Session、history、dirty、events、playback | 否 |
| Infrastructure integration | Repository、ffprobe、缓存、迁移 | 否/可选 |
| Presentation unit | Presenter 和 fake view | 否 |
| Qt integration | Adapter、Scene diff、输入事件 | 是，offscreen |
| E2E smoke | 创建项目到保存/导出 | 是 |

### 15.2 必须持续满足的不变量

- 失败 Command 不改变 Project。
- undo(execute(P)) 与 P 等价。
- save(load(P)) 在定义的规范化范围内等价。
- 相同 Project/revision/viewport 产生确定性 Snapshot。
- Preview 和 Export 对可见节点集合一致。

可使用 property-based testing 检查时间范围、命令序列和序列化往返。

## 16. 开源工程设计

- 使用 `pyproject.toml` 管理构建、依赖和工具配置。
- 核心依赖和可选功能依赖分组，例如 `dev`、`ai`、`cloud`。
- CI 至少覆盖 Windows 与一个 Unix 平台。
- PR 门禁：format、lint、type check、unit tests、license check。
- 对外扩展点在稳定前保持 internal，不提前承诺插件兼容。
- 关键设计放入 `docs/adr/`，避免只存在于 Issue 或聊天记录。

## 17. 首批 ADR

1. ADR-001：V2 使用新仓库还是当前仓库主分支。
2. ADR-002：项目采用目录格式还是单文件格式。
3. ADR-003：时间单位和帧边界策略。
4. ADR-004：主视频轨重叠与间隙规则。
5. ADR-005：实时预览后端。
6. ADR-006：导出采用 filter graph 还是逐帧合成/混合方案。
7. ADR-007：FFmpeg 二进制分发与许可证策略。

这些决策未完成前，可以做不依赖选择的领域原型，但不得把临时方案固化为公共接口。

