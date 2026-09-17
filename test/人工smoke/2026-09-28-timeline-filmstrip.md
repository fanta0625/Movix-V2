# 人工 smoke：Timeline Video Clip filmstrip

- 状态：`DEFERRED`。自动证据已通过；正式 Windows 物理 console 可见窗口、真实鼠标/hover/焦点、DPI、RHI 与性能验收尚未执行（当前 SSH 环境）。
- 范围：`TE-REQ-079`–`TE-REQ-086`、`TE-REQ-120`–`TE-REQ-123`、`TE-SC-046`–`TE-SC-048`、`MA-SC-051`–`MA-SC-053`。
- 设计：唯一 owner 文档 [Timeline Filmstrip Sampling](../../docs/media/TIMELINE_FILMSTRIP_SAMPLING_V0_1.md)。
- 自动证据：`tests/core/test_media_time.py`（per-Clip mapping 与 timeline resolver 逐值一致、遮挡/越界/未知拒绝）、`tests/media/test_timeline_filmstrip.py`（真实 fixture 精确时刻、VFR 实际帧时刻、rotation display transform、批量与独立取样一致、跨 scope cache 单次解码、entry/byte 有界、revision 变化 `CHANGED`、cancel/close_scope 无迟到 ready）、`tests/ui/test_timeline_filmstrip_projection.py`（只规划可见 video card、滚动稳定、zoom 重采样、边界夹取、遮挡独立 mapping、`publish_filmstrip` 拒绝几何 drift）、`tests/ui/test_qt_timeline_filmstrip.py`（真实媒体 observation→filmstrip→QML leaf 出现 `ready` 样本与 provider 图片、不同 source time 像素不同、zoom 重规划淘汰 stale、不可用媒体绝不 `ready`、revoke 后迟到结果不发布）、`tests/ui/test_qt_timeline_resource_runtime.py`。

## 前置

- 本地物理 Windows console，已安装 PySide6 与 PyAV，`python -m pip install -e ".[dev]"`。
- 媒体：
  - 可辨认内容/时刻的素材（例如 `tests/fixtures/media/preview_25fps.mp4` 用于 CFR；`tests/fixtures/media/video_vfr.mp4` 用于 VFR；`tests/fixtures/media/video_rotated.mp4` 用于 display transform）。
  - 建议同时准备同源不同 source offset 的两份 Clip，以及一条被上层 Video 轨遮挡的 Clip。
- 正式入口：`movix`、`movix PATH_TO_PROJECT`、`movix --debug`。
- 参照工程：`tests/fixtures/media/linked_av_project.movix.json`（linked A/V 单卡）。

## 交互清单

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| F01 | `movix` 新建工程，导入一份可辨认素材并拖入 Timeline | 卡片、轨道与编辑命中面立即可用；影片带从无到有渐进出现，不出现整卡空白阻塞 | 卡片结构不等待影片带；无 traceback |
| F02 | 观察同一张卡面的连续画面 | 相邻 cell 为**不同时刻**的真实画面，不是重复的代表图，也不是随机/静态装饰 | 画面顺序与时间方向一致 |
| F03 | 纵向 zoom in / out，再横向滚动 | zoom 变化后样本重新按新密度出现；同一 zoom 下滚动，已出现过的取样位置不漂移；不存在错位冒充 fresh 的旧图 | 卡片时间映射与图片内容对齐 |
| F04 | 建立第二 Video 轨并把另一 Clip 覆盖在同一时间上方 | 被遮挡的 Clip 仍显示**自身素材**的画面，不是上层 Program 合成画面 | 遮挡不改变取样来源 |
| F05 | 放置一份 linked A/V 素材（或打开 `linked_av_project.movix.json`） | 仍是一张 composite 卡；影片带覆盖卡面，无双 Audio 卡、无 pair resource 状态 | LINKED 标记与单卡命中面保持 |
| F06 | 对一张卡执行 Move（source mapping 不变） | 影片带随卡移动到新位置并正确排列；普通 move 不改变取样来源 | 一次 history、Undo/Redo 后仍对齐 |
| F07 | 对一张卡执行 Trim / Slip / Split | 新范围按新映射重新接受样本；split 两侧各自显示自身 mapping，不把旧请求贴到错误一侧 | 占位诚实；编辑不等待派生图 |
| F08 | 删除一个 Clip 后 Undo / Redo | 删除对象不复活；Undo 后卡片与影片带按原映射恢复 | selection/playhead/history 不被派生工作改变 |
| F09 | 触发一次 Relink / Replace / Reselect（changed 媒体） | 受影响映射与图片按新 revision 失效并重建；新字节不静默替换旧节目 | 失败时明确占位/错误，不冒充 ready |
| F10 | 关闭 Media Panel 或切标签再切回、关闭标签再重开工程 | 切走时派生工作取消、图片驻留释放；切回/重开后按当前可见范围重新取得 fresh 画面 | 无幽灵画面、无迟到结果回跳 |
| F11 | 冷打开一个长素材工程并快速滚动/缩放 | 结构先可操作、图片渐进出现；缓存与图片驻留有界；恢复后重新取得 fresh 画面 | 无错图、无 Project 内容变化 |
| F12 | 在 Program Preview 播放或执行 Export 的同时滚动/缩放 Timeline | Timeline 派生工作有界，不阻塞结构编辑或 Save；Preview/Export 不被 filmstrip 争用改变结果 | 控制台无 traceback |
| F13 | 对工程执行 Save、关闭、重开 | Project JSON 不含 filmstrip/cache 数据；重开后按需重建，dirty/history 不受影响 | 无 schema 报错、无脏残留 |
| F14 | `movix --debug` 重复 F02/F06/F11 | 控制台无 traceback；派生工作不产生 Project mutation 日志 | 无未处理异常 |

## 预期图像与交互

- 每张 Video/linked composite 卡面整卡显示连续真实画面；画面与卡片时间对齐，被遮挡卡显示自身素材。
- `pending` 为中性细轮廓占位；`failed` 为 error 色占位；错误原因仍由该 Clip 既有 resource visual 表达，不冒充成功解码。
- 选择、拖动、trim 命中面、linked 单卡与既有编辑语义不因影片带出现而改变。

## 已知 FAIL／待复验

| # | 日期 | 现象 | 状态 | 复验步骤 |
| --- | --- | --- | --- | --- |
| F-FAIL-01 | 本轮人工 | 正式 `movix` 中真实 filmstrip 画面前方出现蓝色遮罩，影响画面辨识（per-Clip resource 状态整卡半透明条覆盖并染色真实像素） | `FAIL`／待复验：已按 §8 改为“像素不被状态层遮挡、状态改为底部紧凑 chip”，并有像素级自动回归；**必须经正式入口人工确认后才能改为 `PASS`** | 见下方复验清单 |
| F-FAIL-02 | 本轮人工 | 真实画面上看不清 selection/primary/hover/rejection 边框（卡边框被 filmstrip 盖住） | `FAIL`／待复验：边框改为画在 filmstrip 之上的透明 overlay，保留优先级；有像素级回归；**待正式入口人工确认** | B05 |
| F-FAIL-03 | 本轮人工 | 编辑（trim/slip/split/其他 Clip）后未变化 Clip 的图片丢失、退回 pending 并重新解码 | `FAIL`／待复验：identity 改用稳定文件签名 revision；plan 未变的 card carry-over 已接受像素，Project 编辑保留仍有效图片；有自动回归；**待正式入口人工确认** | B06 |
| F-FAIL-04 | 本轮人工 | 插入素材/编辑其他 Clip/选择变化时全部 card/sample delegate 重建 | `FAIL`／待复验：card 集合改为 adapter 内私有增量 `QAbstractListModel`、每张卡的样本另用增量 model，未变值保留 row/delegate identity；有 delegate 创建计数回归；**待正式入口人工确认** | B07 |
| F-FAIL-05 | 本轮人工 | 连续按住拖动水平滚动条期间全部 Clip 变色（蓝色 card 底/绿色 resource 状态盖住画面），松开滚动条后才重新出现影片带 | `FAIL`／待复验：根因是 viewport 发布无条件把整卡置为 pending（旧图被清空后下一 tick 才补回），且状态层在缺像素时扩展为整卡遮罩。已改为：viewport/工程投影发布时按样本身份逐样本 carry-over 并同步发布；刷新不再提前清空图片；resource 状态始终为底部紧凑 chip；有自动回归；**待正式入口人工确认** | B08、B09 |

| # | 步骤 | 预期可见结果 | 检查 |
| --- | --- | --- | --- |
| B01 | `movix PATH_TO_PROJECT` 打开含真实视频 Clip 的工程，滚动/缩放到 filmstrip ready | card 上直接看到自身素材的真实连续画面，无蓝色/彩色整卡遮罩；预览图不被染色 | 画面与卡片时间对齐 |
| B02 | 观察同一卡的 `V`/`A` 状态 | 状态**始终**以底部紧凑 chip 显示（仍可辨认 `V`/`A` 与状态词），图片未 ready 时也不扩展为整卡染色条；缺像素时由 card 背景作为诚实占位 | 错误/状态未被隐藏，也不遮挡画面 |
| B03 | 悬停、选中、拖动、锁定、trim/seam 命中 | 选中/hover/drag/lock 反馈与拉手仍清晰、可操作；文字可辨（filmstrip ready 时带深色 outline） | 无交互回归 |
| B04 | 对比修复前后 | 修复前可见蓝色遮罩；修复后真实画面清晰 | 记录实际结果与截图（如可用） |
| B05 | 在 ready 的 filmstrip 卡上单击选中、Ctrl 多选、hover、拖动、触发 rejection | selection/primary/hover/rejection 边框在真实画面之上清晰可见；文字与拉手可辨、可操作；linked 卡仍单卡 | 无整卡染色遮罩回归 |
| B06 | 对一张卡做左/右 trim、Slip、Split，再编辑另一张卡；观察未受影响 Clip | 未变化且映射仍有效的图片保留、不退回 pending、无明显重解码闪烁；越界样本被移除 | 视频与图片对齐、无错时刻画面 |
| B07 | 插入新素材、编辑其他 Clip、改变选择 | 未变化 card/sample 不整体重建；图片与视觉身份稳定 | 无明显整片闪烁 |
| B08 | 在含多个已加载 Clip 的工程上，按住水平滚动条滑块连续水平拖动（保持按住 2–3 秒、中途停顿观察），再同样拖动垂直滚动条 | 拖动全过程：仍在可见范围的已加载影片带持续可见，不整屏变蓝/变绿；只有新进入区域出现诚实 pending 占位；松开后不需重新加载已有点 | 按住期间多次观察，而不是只看稳定后；记录实际颜色变化与截图（如可用） |
| B09 | 滚动条拖动期间观察 `V`/`A` 状态与文字 | 状态始终是底部紧凑 chip，不跨整卡；选中/hover/文本/拉手仍可辨可操作 | 无整卡染色遮罩；状态与文字不被图片盖住 |

## 证据边界

- 本清单要求正式 `movix` 可见窗口、真实鼠标、真实 hover/焦点、真实 DPI 与真实 RHI；offscreen/QTest/SSH 结果只作自动回归，不替代本清单。
- 声音、物理播放与 Export 质量不在本清单范围；本清单只要求 Timeline 画面与结构编辑不被 filmstrip 影响。
- 执行后在本文件追加日期、窗口尺寸、DPI、实际结果与未通过项；未执行前保持 `DEFERRED`。
