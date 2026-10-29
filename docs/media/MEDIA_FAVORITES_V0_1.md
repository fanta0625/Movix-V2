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

## 6. 素材卡片试听（MA-UC-002）：已交付（2026-10-29）

状态：**已交付**。`movix.app.media_audition`、`PlaybackTargetKind.AUDITION`、Media Panel 试听/停止/进度定位
与 Qt 适配器已接线；真实 Workspace 控件证据见 `tests/ui/test_qt_media_audition_semantic.py`。
物理音箱/DPI/性能证据仍按根规则 `DEFERRED`。

### 6.1 owner 与生命周期

- 新增 `movix.app.media_audition`（`MediaAuditionOwner`）拥有**每标签 session-only** 的单卡片试听：
  目标身份（`asset_id` + 归一化路径 + 媒体 revision）、播放位置（精确 `Time`）、
  `IDLE`/`PLAYING`/`PAUSED`/`FAILED` 状态与接受身份（`tab_id`、`session_id`、目标 revision、generation）。
- 试听**不进入** Project/history/dirty/revision/Save/Recovery/Export；关闭标签即丢弃。
- 音频设备与解码不新建第二 owner：解码复用 `movix.media` 的既有音频解码与共享 mix 内核
  （单贡献、unity 增益，不复制混音政策）；输出只经 `movix.ui.qt.audio_playback` 的既有
  `QtAudioDeviceAdapter` 边界，试听期间按需打开、停止/失败/关闭即释放，绝不与 Program/Source 同时播放。
- 长素材按内部有界解码块连续续接（首版 10 秒），解码块不是产品时长上限；播放位置取设备
  `processed_duration`，结束要求资源解码完成且设备队列排空，不以墙钟单独宣称播放完成。
  reset/write/start 与运行期设备错误都转为 typed `FAILED`，释放设备并停止 timer，异常不逃出 Qt slot。

### 6.2 互斥

- 复用唯一 `PlaybackExclusionArbiter`，把 `PlaybackTargetKind` 扩展为第三个目标 `AUDITION`
  （不新建第二个 arbiter，也不让 Media Panel 直接持有 Source/Program runtime）。
- Program 或 Source 开始播放 → 试听立即停止并释放设备；试听开始 → Program 与 Source 暂停并停音频。
- 离开卡片/悬停切换/失焦/切标签/关闭/工程 revision 变化/目标素材失效都撤销接受权：
  `session`/`generation` 不匹配的迟到解码结果与设备事件零副作用，不复活播放。
  Workspace 在切标签、关标签、退出、Media Panel 选择目标变化与工程 revision 变化处显式 stop/close 试听；
  续接块解码失败（例如素材失效）显示 typed 失败并释放设备，不保留 PLAYING。

### 6.3 入口与验收边界

- 音乐卡片：Media Panel 选中音频资产后显式试听/停止与位置滑块定位，不自动播放；浏览本身零事务。
  实现入口：`movix.ui.qt._workspace_media_panel` 的 `movix-media-panel-audition` /
  `movix-media-panel-audition-position`。
- 动画卡片悬停预览依赖动态贴纸的真实渲染就绪（[Titles / Graphics Contract §12](../titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)），
  同一时间只允许一个卡片预览，离开/失焦停止；不得用静态缩略图冒充动画预览。
- 验收要点：试听/定位/停止、Program 播放期间切换、快速悬停切换、离线素材 typed 错误、
  解码与缓存预算、真实设备输出（物理音箱证据仍属环境 `DEFERRED`）。
