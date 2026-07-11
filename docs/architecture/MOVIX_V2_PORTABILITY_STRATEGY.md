# Movix v2 可移植性策略

## 1. 文档状态

- 状态：当前架构原则
- 适用范围：Desktop、Mobile、未来服务端或原生 Core 实现
- 决策状态：不选择具体移动端技术栈，不启动 Core 移植

本文定义 Movix v2 如何为未来跨平台保留空间。它不替代 Timeline Core、Project JSON 或编辑历史的具体契约。

## 2. 核心结论

Movix v2 应复用跨平台的工程语义，而不是承诺直接复用当前 Python 或 Qt 代码。

```text
可复用：领域模型、时间语义、Project JSON、编辑意图、编辑历史契约、测试行为
需重建：桌面 Qt UI、移动端原生 UI、平台输入方式、渲染与媒体管线
```

当前 Python `movix.core` 是可执行的参考实现和契约验证载体；它不是对原生 iOS 或 Android 本地运行时的承诺。

## 3. 分层与可移植性

```text
Project JSON / Core 领域契约 / 编辑历史契约
                    ↑
         当前 Python Core 与 Editing 实现
                    ↑
      Desktop Qt UI             Future Mobile Native UI
```

### 3.1 可作为跨平台契约的内容

以下内容必须保持平台无关，并可成为未来其他实现的参考：

- `Project`、`Timeline`、`Track`、`MediaClip`、`TextClip` 的数据语义。
- `Time`、`FrameRate`、`TimeRange` 的精确时间和帧对齐规则。
- Project JSON 格式及其保存 / 加载行为。
- 编辑操作的输入与结果语义，例如 move、trim、split、delete。
- UI 到编辑层的纯数据 intent。
- undo/redo 的 HistoryEntry、cursor、redo 分支与保存基线语义。
- Core 领域错误码和原子性要求。
- 契约测试中已固定的可观察行为。

### 3.2 不承诺跨平台复用的内容

以下内容属于平台实现，未来必须按目标平台重建：

- PySide6、QGraphicsView、QGraphicsScene、QGraphicsItem。
- 鼠标命中测试、桌面快捷键、窗口标题和 Qt 绘制样式。
- 移动端触摸手势、原生控件、无障碍与响应式布局。
- 视频解码、播放器、导出和图形渲染后端。

桌面 UI 的视觉状态、像素坐标和 Qt 对象不能作为工程数据、Project JSON 或编辑历史的一部分。

## 4. 当前实现约束

为保留未来移动端或其他平台的可能性，当前实现必须继续遵守：

1. `movix.core` 不依赖 PySide6、桌面窗口、鼠标、快捷键或平台 UI。
2. `movix.editing` 已实现并保持纯 Python；不依赖 ViewModel、QGraphicsItem 或 Qt 输入事件。
3. UI 只提交时间和实体 ID 等领域数据，不提交持久化的像素坐标或 Qt 对象。
4. Project JSON 不保存 UI 布局、选择状态、拖拽临时状态或历史栈。
5. 素材引用必须避免 Windows 专有绝对路径作为可移植工程的唯一表示；格式契约应将 URI 视为平台解释的资源标识。
6. 编辑历史条目只能保存可序列化的领域数据，例如 Clip ID、Track ID、`Time`、操作前后边界和历史游标；不得保存 Python closure、Qt callback 或 UI 快照。
7. Core 的公开行为应由契约文档和测试固定，而不是仅由 Python 实现细节定义。

## 5. 移动端的两种未来路线

Movix 暂不选择路线，但后续可按产品目标决定：

| 产品目标 | 可行方向 |
| --- | --- |
| 移动端查看、轻编辑或协作入口 | 原生移动 UI 调用服务端 / 同步层中的 Movix 工程能力。 |
| 手机上的离线完整编辑器 | 在 Core 语义稳定后，以 Rust 或其他可嵌入原生平台的实现承载同一领域契约。 |

无论选择哪条路线，移动端 UI 都通过平台原生交互生成与桌面端同义的编辑请求；它不复用 Qt 鼠标或快捷键实现。

## 6. 对 undo/redo 的影响

undo/redo 是编辑基础设施的一部分，应被设计为可移植的领域历史，而不是桌面 UI 功能。

```text
Desktop Ctrl+Z / menu
        ↓
TimelineEditSession.undo()
        ↓
HistoryEntry 回放既有 Core 编辑语义
```

未来移动端可用按钮或手势触发同义的 `undo()` / `redo()`。可移植的是：

- 可撤销编辑的前后领域参数。
- 历史 cursor 与 redo 分支规则。
- `dirty = saved_cursor is None or current_cursor != saved_cursor` 的保存基线语义。

不可移植的是 Qt 快捷键、按钮样式、Scene 刷新实现和图形对象。

## 7. 当前非目标

本文不要求：

- 将 Python Core 改写为 Rust、C++、Kotlin、Swift 或 Dart。
- 在当前阶段支持 iOS、Android 或 Web UI。
- 让 PySide6 UI 在移动端运行。
- 为移动端预先设计所有屏幕、触摸手势或响应式布局。
- 将编辑历史跨 Project JSON 保存或跨会话恢复。
- 选择媒体播放、解码、渲染或导出技术栈。

## 8. 何时重新评估

满足以下条件后，再评估原生可移植 Core 的具体技术选择：

1. Project JSON、基础编辑语义和错误模型已经稳定。
2. undo/redo、split、delete 等常用编辑动作已有明确领域契约。
3. 有明确的移动端产品目标，例如离线完整编辑而非仅查看或协作。
4. 已验证 Python 实现在性能、包体积、平台集成或离线能力上不能满足目标。

届时再记录具体技术选型的 ADR，例如是否以 Rust 实现共享 Core。当前不预设结论。