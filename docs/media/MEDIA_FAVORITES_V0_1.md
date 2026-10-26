# Media Favorites v0.1

## 1. owner、范围与不变量

`MA-UC-001`（收藏与常用资源）的实现契约。收藏是**用户资源组织状态**，不是工程内容：

- 持久 owner 是 `movix.app.media_favorites.MediaFavoritesOwner`；Qt composition root 只提供每用户
  应用数据路径，不拥有收藏语义。
- 收藏不进入 Project、`editing` history、dirty、revision、Save/Reopen、recovery 候选或 Export plan；
  不复制、移动或重命名素材文件；不依赖 UniCut 账号、云接口或任何在线服务。
- 本批只为**已支持的本地媒体 Asset**提供收藏入口。尚未实现的资源类型（例如动态 Lottie/动画贴纸、
  云素材）不提供假收藏入口。

## 2. 身份与路径政策

一个收藏以 Core `LocalSemanticMediaTarget.normalized_absolute_path` 字符串作为唯一
`resource_key`。该值由 Core 归一化为绝对路径，因此：

- 同名但不同位置的素材是两个不同收藏；
- 同一文件被多个工程/多个 Asset 引用时共享同一个收藏；
- owner 不自行 lower-case、resolve、匹配文件名或探测文件系统。

`MediaFavoritesOwner` 把 `resource_key` 当作不透明稳定身份，只做非空与控制字符校验。
媒体文件缺失时收藏保留；Media Panel 以自身 observation 状态显示不可用，绝不按同名文件自动替换。

## 3. 持久格式与失败边界

文件为一份小 JSON，schema 为 `movix.media_favorites.v0.1`：

```json
{
  "schema": "movix.media_favorites.v0.1",
  "favorites": [
    { "resource_key": "E:/media/a.mp4", "kind": "media" }
  ]
}
```

- 写入使用同目录临时文件 + `os.replace` 原子替换；失败时保留内存集合并把状态标为
  `media_favorites_save_failed`，界面说明本次更改仅在当前会话有效。
- 读取容忍“文件不存在”（空收藏）。损坏/未知 schema 返回
  `media_favorites_unreadable` 且清空内存集合，**不**由读取路径覆盖或删除原文件。
- 无法取得用户数据目录时 owner 以 `media_favorites_path_unavailable` 运行：收藏仅在本会话有效。
- 重复 key 由读取路径去重；`add`/`remove`/`toggle` 对已经是目标状态的操作返回“未改变”。

## 4. 媒体重定位

只有用户显式完成的 **Strict Relink**（现有 Media 入口）成功后，Workspace 才调用
`relocate(old_key, new_key)` 把收藏从旧身份移动到新身份。relocate 只在旧 key 确实是收藏时生效，
不会把缺失收藏匹配到任何同名/同大小文件。`Replace` 改变的是内容而非位置，收藏身份不变。
被拒绝的候选（baseline/绑定/scope 不匹配）关闭 review 且不提交事务，Project 与收藏都不迁移。
Workspace 回归 `tests/ui/test_media_favorites_relink_semantic.py` 在 dialog/observation 边界注入候选，
分别验证接受后收藏跟随与拒绝后零迁移。

## 5. 正式入口与呈现

Media Panel 卡片提供星标切换（`media-card-favorite`）、toolbar 的“仅收藏”过滤
（`movix-media-panel-favorites-only`）以及本地化状态反馈。面板只投影 owner 的不可变快照：
`_WorkspaceMediaPanelRuntime.set_favorites` 接收 `frozenset[str]`，浏览/过滤/收藏均零事务，
不改变 Project、选择、history、dirty 或 revision。

验收覆盖：添加/取消、重启恢复、同名不同路径、缺失素材仍可取消收藏、多工程同路径共享、
写入失败不破坏内存状态。`tests/app/test_media_favorites.py` 拥有 owner 语义，
`tests/ui/test_media_favorites_semantic.py` 拥有真实 Workspace 卡片路径。

## 6. 未交付：素材卡片试听（MA-UC-002）

音乐卡片的显式试听/停止/进度定位与动画卡片悬停预览**不在本批**：

- Source Monitor 的 `SourcePlaybackCoordinator` 当前只驱动画面，未接入音频设备/解码，
  因此不能把“打开 Source Monitor”当作可听的试听证据。
- 直接新建第二个音频设备/mixer owner 会违反唯一 Preview 调度与监听互斥规则；复用 Program
  设备需要一次明确的共享 owner 决策（哪一个 runtime 拥有设备、切标签/关闭时如何回收、
  PM-UC-001 草稿与试听如何互斥）。

该分支保持未实现，不提供假按钮；动态贴纸预览仍按交接由任务 12 在其真实渲染实现就绪后接线。
