# 2026-12-04 交互层人工验收记录

本记录是**一次针对性人工验收**：用户在本地 Windows 物理 console 用正式 `movix` 入口
逐项确认本轮交互改造。它不代表全量测试、阶段完成或发布门已完成。

## 1. 基线与性质

```text
branch            main
HEAD              a7a94a8 助手: 接入本机自动转写作为口播精剪的转写来源
working tree      60 项未提交改动（本轮呈现层改造，尚未 commit）
入口              正式 console script `movix`（movix.application_entry:main）
环境              本地 Windows 物理窗口、真实 DPI、真实鼠标与键盘
```

性质与边界：

- 验收对象是**呈现与交互改动**：`movix.ui.qt` 的布局、图标、键盘通道、右键菜单、
  历史面板与对话框。没有改变 Core、Project JSON、editing、media、export 的语义。
- 证据来源是用户经正式入口的直接观察与逐项确认；本文件不复制对话内容，也不把
  offscreen/QTest 结果当作物理证据。
- 下列自动回归是同批执行的聚焦证据，用于说明"改了什么、被什么守着"，不替代人工观察。

## 2. 人工逐项确认

用户按交付清单逐项执行并确认通过：

| # | 项目 | 结果 |
| --- | --- | --- |
| 1 | 标题栏四个窗口字形按钮与 F1 参考分组 | 通过 |
| 2 | 时间线工具条图标重量一致性 | 通过 |
| 3 | Space 播放/暂停、←/→ 逐帧、Home/End 序列首尾 | 通过 |
| 4 | C/V 切刀片与选择工具、M 静音当前片段 | 通过 |
| 5 | I/O 素材入出点、Shift+I/O 记录入出点 | 通过 |
| 6 | Ctrl+1..4 面板跳转（含在输入框内触发） | 通过 |
| 7 | 剪辑右键菜单全部条目与禁用态 | 通过 |
| 8 | 双击片段正文 → 选中并进入属性面板 | 通过 |
| 9 | 媒体卡片右键菜单 | 通过 |
| 10 | 画布 Ctrl+滚轮缩放与 Ctrl+0 复位 | 通过 |
| 11 | History 面板（多步编辑后查看已应用/可重做） | 通过 |
| 12 | 导出面板 420 / 560 两档宽度不裁切 | 通过 |
| 13 | 助手模式段、三步进度、逐条请求脚注 | 通过 |
| 14 | Inspector 各页标题只剩一层 | 通过 |
| 15 | 1200×720 最小窗口无横向溢出 | 通过 |

## 3. 同批自动证据

以下批次均按 AGENTS.md 重定向进程级临时目录并在结束时清理：

| 批次 | 范围 | 结果 |
| --- | --- | --- |
| 控件基础 | `test_qt_semantic_theme`、`test_qt_ui_text_consistency`、`test_qt_translation` | 通过（主题/文案/catalogue 一致性） |
| Inspector 布局 | `test_qt_context_inspector`（含 1.25 字体窄宽） | 通过 |
| 对话框 | media bins / removal / relink / replace / reselect / new project / recovery / diagnostics / exit | 通过 |
| 键盘通道 | `test_qt_transport_keys_semantic`（13 用例） | 通过 |
| 右键菜单 | `test_qt_timeline_clip_menu_semantic`（4）、`test_qt_media_card_menu_semantic`（4） | 通过 |
| 历史面板 | `test_qt_history_semantic`（4） | 通过 |
| 图标 | `test_qt_workspace_icons`、`test_qt_window_chrome` | 通过 |
| 工作区整体 | `test_qt_workspace_window`、`test_qt_workspace_commands`、`test_qt_preview`、detach / composite / transition 系列 | 通过，仅剩 2 条既有静态门失败（见 §4） |

## 4. 已知既有失败（非本轮引入）

两条静态扫描门在本轮开始前就已在 `main` 上失败，与本轮改动无关：

```text
tests/ui/test_qt_workspace_commands.py::test_qt_product_sources_do_not_retain_editing_facade_or_private_registry
  src/movix/ui/qt/product_shell.py:80 早已 `from movix.editing import AddTimelineTransitionEdit`

tests/ui/test_qt_preview.py::test_qt_preview_boundary_does_not_resolve_or_map_source_time
  _workspace_assistant.py / audio_playback.py 早已出现 source_range，不在该门白名单内
```

本轮新增的 `_workspace_history.py` 有意不导入 editing facade（按属性读取观察对象），
没有加重第一条门的范围。

## 5. 未覆盖与后续

- 真实资源管理器拖入、系统剪贴板交换仍未实现，不在本轮范围。
- 撤销历史的**跳转**（回到第 N 步）有意未做：那会成为 session 自身 undo/redo 之外的
  第二条写路径；若需要，应在 editing owner 内新增正式操作而不是在 UI 侧拼装。
- 多显示器切换、混合 DPI、远程桌面会话下的窗口行为本轮未逐项验证。
- 本轮改动尚未 commit。

## 6. 关联文档

- [Desktop UI Foundation](../docs/architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md) §5.4.2
  （结构组件、页级标题语法、图标光学尺寸、键盘与右键通道、历史面板、双击语义）
- [Project Context](../docs/PROJECT_CONTEXT.md) §2 桌面呈现行
