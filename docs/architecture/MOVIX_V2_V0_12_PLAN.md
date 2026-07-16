# Movix v2 v0.12 桌面产品 UI、工程生命周期与错误恢复计划

## 1. 文档状态

- 状态：设计已于 2026-07-17 经战略总对话确认。
- 实施授权：未授权。本计划的确认不授权任何 Python/Qt 实现、依赖变更或 Git 提交。
- 前置状态：v0.1–v0.11 均已完成；v0.11.3 与 v0.11 已于 2026-07-16 完成自动、真实导出和 Windows 交互人工验收。
- 阶段重划：v0.12 不承担正式发布、安装包、签名、升级渠道、受控发行 runtime 或发布法律审批。上述内容整体延后到用户明确决定正式发布时的独立阶段。
- 真实来源：产品与架构边界以当前 Product/Architecture 文档及 ADR 为准；公开格式和行为以长期契约与契约测试为准；当前实现以代码与测试结果为准；当前阶段状态以 `docs/PROJECT_CONTEXT.md` 为准。

本计划固定 v0.12 的产品包络、非目标、模块边界、阶段拆分和完成门槛。它不替代 Project JSON、媒体、预览或导出长期契约，也不把计划中的未来行为描述为当前已经实现。

## 2. 阶段定义

v0.12 定义为：

> **桌面产品 UI、工程生命周期与错误恢复**

本阶段不增加专业剪辑能力，也不发布产品。目标是把 v0.11 已有的本地媒体、关联 A/V 硬切编辑、带声音预览、Project JSON 保存和 MP4 导出能力，组织成一套结构完整、可恢复、可在开发环境中真实使用和验证的桌面产品体验。

v0.12 完成后应形成以下用户可验证闭环：

```text
启动 Movix 桌面应用
        ↓
新建或打开 .movix 工程
        ↓
导入一个或多个本地 A/V 素材
        ↓
素材进入关联 A/V Timeline
        ↓
move / trim / split / delete / undo / redo
        ↓
画布感知的带声音预览与 Timeline playhead
        ↓
原子保存、关闭、重新打开与 offline relink
        ↓
显式选择横屏或竖屏并导出已验证 MP4
        ↓
失败时获得可恢复错误、诊断与 crash recovery
```

本闭环不要求 installer 或目标机脱离开发环境独立运行。v0.12 也不证明自然语言 Planner、自动素材理解或 AI 首稿质量已经满足市场需求；这些能力需要后续独立产品设计。

## 3. 阶段目标

### 3.1 正式桌面产品外壳

v0.12 必须建立独立于 `examples/timeline_viewer.py` 的应用入口与 `QMainWindow` 产品壳，至少包含：

- 菜单栏；
- 最小工具栏；
- 素材区域；
- 画布感知预览区域；
- Timeline 区域；
- 状态栏；
- 为未来属性检查器预留的稳定布局位置。

第一版使用固定、可缩放布局，不建立可停靠专业工作区、多窗口工程或任意面板系统。开发示例可以保留，但产品交互和 composition root 不再长期堆叠在示例脚本中。

### 3.2 完整工程生命周期

v0.12 必须提供：

- 新建工程；
- 打开工程；
- 最近工程；
- 保存；
- 另存为；
- dirty 工程关闭时的“保存 / 放弃 / 取消”；
- 文件损坏、schema 不支持、路径无权限和磁盘失败的结构化错误；
- crash recovery 候选检测、用户确认恢复和显式放弃。

保存成功后才推进保存基线并清除 dirty。保存、另存为或恢复失败时，当前 Project、history、dirty、旧工程文件和 recovery 候选必须保持一致，不得出现“磁盘未成功但 UI 显示已保存”。

操作系统文件关联、双击启动、installer 注册和升级迁移不属于 v0.12；它们在未来正式发布阶段统一决定。

### 3.3 本地素材产品工作流

v0.12 必须把已有 probe/import/binding 能力接入素材区域：

- 导入一个或多个本地素材；
- 显示名称、时长、最小代表缩略图和 online/offline 状态；
- 多流容器必须显式选择或确认物理 video/audio stream；
- 素材能够显式加入 Timeline；
- 至少能用两个真实素材形成 hard cut 工程；
- offline 素材提供严格 relink；
- binding、kind、format identity 或其他已确认兼容条件不满足时拒绝 relink。

“文件移动后的 relink”与“用另一条流或另一份内容替换素材”是不同产品行为。v0.12 只承诺前者；不得把 relink 变成静默 rebind 或内容替换。详细兼容规则和原子 Project 更新 API 必须在实现前形成 Core/media/app 契约并由测试固定。

### 3.4 Timeline 产品交互

v0.12 继续只支持当前受限硬切编辑族：

- linked A/V move；
- linked A/V 双向 trim；
- linked A/V split；
- linked A/V delete；
- undo / redo；
- 关联选择反馈。

同时补齐普通用户需要的 Timeline 表达：

- 可视时间标尺；
- 跨轨道 playhead 指针；
- 点击标尺 seek；
- 拖动 playhead seek；
- 基本水平滚动与缩放；
- Video Clip 的最小代表缩略图；
- gap、offline 和错误状态下仍可理解的当前位置反馈。

`AVPreviewState.position` 是连续 transport 位置，用于 playhead 显示；`AVPreviewState.video_time` 是按 edit rate floor 对齐的视频时间，用于视频帧解析和 split 等帧对齐编辑。Qt 不得建立第二套播放位置或自行计算 source time。

### 3.5 画布感知预览

v0.12 必须让预览准确呈现已有两个导出 preset 的画布行为：

```text
保持素材比例
→ 完整 fit 到目标画布
→ 居中
→ 空白区域填黑
```

必须显式选择横屏 1920×1080 或竖屏 1080×1920，不按素材 metadata、窗口尺寸、文件名或第一条素材自动猜方向。不 crop、不 stretch。预览和导出必须消费相同的 preset identity 与画布语义；Qt 只提交 preset intent，不重新实现 scale/canvas 规则。

画布选择在 v0.12 仍是产品会话/导出选择，不写入 Project JSON。若后续希望把画布变成工程级持久属性，必须另行修改公开格式和契约。

### 3.6 错误恢复、设置和诊断

v0.12 必须提供：

- offline media 的可操作提示与 relink 入口；
- 保存失败、预览失败和导出失败的稳定错误码映射及恢复建议；
- crash recovery 快照；
- 精确识别 Movix 自己命名和拥有的 stale project/export temp；
- 最近工程、最近目录、主题和窗口状态等最小应用设置；
- 本地诊断视图；
- 打开日志目录和复制诊断摘要的入口。

诊断至少能够说明应用版本、平台、PySide6/Qt、PyAV/FFmpeg identity、profile/provider revision、capability、稳定错误码和 export receipt。默认诊断不得包含源媒体内容、完整 Project 内容、用户隐私数据或未经用户确认的完整本地路径。

诊断包、远程错误上报、遥测、隐私政策和面向发布的支持流程延后到正式发布阶段。

## 4. 专有项目文件边界

### 4.1 `.movix` 是产品入口，不是第二套格式

v0.12 的项目文件扩展名定义为：

```text
*.movix
```

文件内容继续是 UTF-8 JSON，schema 继续由当前规范字段标识：

```text
movix.project.v0.2
```

因此：

```text
.movix                   产品文件扩展名
movix.project.v0.2       当前持久工程数据格式
```

改变扩展名不创建 Project JSON v0.3，也不改变 Core 语义。现有 `.movix.json` 文件继续能够通过“打开工程”读取；应用默认新建和另存为 `.movix`。是否按扩展名阻止合法 JSON 输入和 legacy 展示规则，需要在工程生命周期契约中明确。

### 4.2 普通保存不使用 ZIP

v0.12 的 `.movix` 不使用 ZIP，不内嵌源媒体、缩略图、波形、代理、history、UI 状态、日志或 export receipt。源媒体继续由 Asset URI 外部引用。

```text
Project.movix
    规范 Project JSON，工程真相

应用缓存目录
    缩略图等可删除、可重建缓存

应用恢复目录
    用户可选择恢复的 Project 快照和最小恢复索引

源媒体目录
    外部 mp4 / mov / wav 等素材
```

未来“收集并打包工程”可以另行设计 `.movixpkg` portable bundle，但不属于 v0.12。不得为了未来 bundle 预建 ZIP 容器、媒体复制或包内路径协议。

### 4.3 原子保存与恢复

普通保存和另存为必须采用同目录临时文件、完整序列化与验证及原子 publication。具体平台 durability 保证必须如实记录；不能把 atomic replace 等同于所有平台上的断电持久性。

crash recovery 必须满足：

- recovery 快照不覆盖用户原工程；
- 只保存平台无关 Project 数据和识别恢复候选所需的最小索引；
- 不保存 editing history、playhead、选择、decoder、export job 或 Qt 对象；
- 恢复后 Project 标记 dirty，并建立新的空 history 会话；
- 用户明确选择恢复或放弃；
- recovery 清理失败不得破坏原工程。

## 5. UI 技术与主题边界

### 5.1 第一代继续使用 Qt Widgets

v0.12 固定使用：

```text
PySide6 Qt Widgets
+ QMainWindow
+ QGraphicsView / QGraphicsScene Timeline
```

本阶段不迁移到 QML，不使用 QML 重写 Timeline，也不建立 Widgets/QML 混合主界面。当前正式桌面能力、交互、测试和 Timeline 已基于 Widgets/QGraphicsView；v0.12 的主要风险是产品信息架构、工程生命周期和恢复，而不是触摸、流体动画或 UI scene graph。

未来若真实证据表明需要触摸产品、动画密集界面或 Widgets 无法满足的可测性能/设计目标，必须以独立技术评估决定是否迁移。主题或未来视频特效本身不是选择 QML 的理由。

### 5.2 主题而不是皮肤插件

v0.12 必须建立集中式语义 Theme token，至少覆盖：

- window / surface / elevated surface；
- border；
- primary / secondary / disabled text；
- accent / selection；
- error / warning / success；
- Timeline background / ruler / grid；
- video clip / audio clip / linked selection；
- playhead；
- thumbnail placeholder。

标准 Widgets 使用统一 `QPalette`、受控 QSS 和图标资源；Timeline 自绘使用同一组语义 token。不得在各 Panel、Scene 或 Item 中散落互不关联的颜色常量。

v0.12 交付 Light 与 Dark 两个受控内置主题。主题选择保存在应用设置，不进入 Project JSON/history，不改变 dirty。System 主题可以后续增加，但本阶段不允许第三方主题代码、动态 QML、皮肤脚本或布局插件。

主题只改变视觉 token，不改变控件结构、菜单语义、Timeline 行为、模块边界或工程数据。

## 6. 缩略图与缓存边界

v0.12 的最小缩略图只服务素材识别和 Timeline Clip 识别：

- 素材区域每个视频 Asset 至少一张代表图；
- Timeline Video Clip 至少显示一张与当前入点对应的代表图；
- 正确应用物理 stream binding、presentation offset 和 display transform；
- 异步、有界解码，不阻塞 GUI thread；
- offline、unbound 或 decode failure 显示稳定占位图；
- trim 改变入点后，旧结果不能覆盖新请求；
- stale generation/revision 结果必须丢弃。

缩略图缓存不是工程真相，不进入 Project JSON/history。缓存 key 至少区分媒体 revision、物理 stream binding、source `Time`、display transform、请求尺寸和 thumbnail implementation revision。

本阶段不做密集 filmstrip、音频波形、hover scrub、代理、全媒体后台扫描或专业缓存数据库。缩略图不单独证明需要通用 `movix.render`；优先建立职责明确的 thumbnail request/adapter，不提前抽象特效 render graph。

## 7. Windows 与 Linux 兼容边界

### 7.1 v0.12 不声明正式支持或发布平台

v0.12 不生成或验收 Windows/Linux installer，不决定最低系统版本、发行版、签名、升级渠道或正式 codec provider，也不使用“正式支持平台”作为阶段完成声明。

当前 PyPI PyAV wheel、development/reference `libx264` 和单机 `h264_mf` candidate 只用于开发与测试，不得因 v0.12 UI 完成而被描述为可正式分发。

### 7.2 实现必须保持 Windows/Linux 兼容

v0.12 的代码和开发验证必须满足：

- 平台无关模块不得依赖 Windows 盘符、注册表、Linux 发行版或 installer 状态；
- 路径使用 `Path`、URI 和明确的应用目录端口，不按当前工作目录猜测；
- Core、compiler、editing、app 及 media/export 纯契约测试在 Windows/Linux CI 运行；
- Qt offscreen 测试在 Windows/Linux 可用环境中运行并准确报告 skip；
- Windows 和至少一个 Linux 开发环境分别完成真实窗口、项目保存重开、媒体导入、预览和退出 smoke；
- 平台设置、缓存、recovery 和日志目录通过明确 adapter 隔离；
- provider 由 composition root 显式选择；不同平台不得运行中静默 fallback。

Windows 和 Linux 的正式分发仍需各自的 runtime、codec、音频设备、installer、许可证与系统矩阵设计。它们属于未来发布阶段，不由本计划提前编号。

## 8. 模块与依赖边界

### 8.1 继续保持的依赖方向

```text
movix.core
    不依赖 compiler、editing、app、ui、media、export 或平台库

movix.compiler
    只依赖 core 与标准库

movix.editing
    只依赖 core 与标准库

movix.media
    可以依赖 core 与 optional PyAV；PyAV 限于后端边界

movix.export
    可以依赖 core 与 media 的公开纯能力；PyAV 限于后端边界

movix.app
    组装 Project、editing、media/export 纯端口和产品 intent；
    不直接依赖 PyAV 或 PySide6

movix.ui.qt
    拥有 QMainWindow、QFileDialog、QSettings、QImage/QPixmap
    和其他 Qt/platform adapter
```

### 8.2 v0.12 状态所有权

| 状态 | 所有者 | 是否进入 Project JSON |
| --- | --- | --- |
| Project/Timeline/Asset/Stream/Clip/link | Core Project | 是 |
| editing history/cursor/saved baseline | editing session | 否 |
| playhead/playing/buffer/device epoch | app preview coordination | 否 |
| export job/progress/receipt | export coordination/diagnostics | 否 |
| selection/window geometry/panel sizes/theme/recent paths | Qt/app settings | 否 |
| thumbnail/preview frame/cache | media/Qt adapter cache | 否 |
| recovery candidate index | app recovery storage | 否；只引用独立 Project 快照 |

Qt、ViewModel、QGraphicsItem、QImage/QPixmap、QAudioSink、PyAV container/frame/filter 和 encoder 都不能成为工程真相。

### 8.3 需要新增或更新的长期契约

在对应实现开始前，至少应评估并按需建立或更新：

- Project JSON v0.2：说明 `.movix` 产品扩展名不改变 schema；
- app 工程生命周期：document state、原子保存、dirty close、recovery 与 stale temp；
- media/app relink：候选验证、稳定错误、Asset/binding 原子更新；
- thumbnail request/result：纯时间/binding/revision 输入与 stale 规则；
- 画布感知预览：复用 export preset 和 fit/center/black 行为。

任何新增 Core 公开 API 必须先确认现有替换/更新能力，固定失败原子性，并同步 `__init__.py`、契约和测试。不得由 Qt 直接替换 Asset、修改 binding 或写 Project JSON。

## 9. 明确非目标

v0.12 不做：

- 正式发布、installer、签名、自动升级、渠道、SBOM、发行 runtime 或发布法律审批；
- Windows 最低版本、Linux 发行版矩阵或正式 codec/provider 承诺；
- 转场、视频特效、关键帧、变速、调色、LUT、画中画或多源合成；
- 字幕烧录、复杂标题动画或通用 render graph；
- 音频波形、音量自动化、复杂混音、J/L cut 或专业音频设备面板；
- 插件系统、第三方效果 SDK、动态 provider discovery、插件商店或动态 QML；
- QML 技术栈迁移或 Widgets/QML 混合 Timeline；
- 专业媒体资产管理、文件夹/标签/评分/搜索、代理系统或密集 filmstrip；
- crop/fill、stretch、自动猜方向、任意/方形画布或自定义输出尺寸；
- 用户可编辑的 codec、bitrate、GOP、profile、pixel format 或 provider 参数；
- hardware encoder 或运行中 provider fallback；
- `.movixpkg`、ZIP 工程、内嵌媒体或“收集工程”；
- 自然语言 Planner、自动素材理解或新的 AI schema；
- 移动端、Web、服务端、上传、账号、云工程、多端同步或协作；
- Rust/C++ Core 重写、FFI/RPC 或跨平台 UI 抽象；
- 多窗口、多工程标签、可停靠专业工作区或 UI 插件系统。

未来专业剪辑能力必须先形成产品行为、Core/Project/编辑不变量以及 Preview/Export 一致性，再接 UI；不能先用 metadata、Qt 或插件伪造效果语义。

## 10. 正式发布的延后边界

v0.12 不创建打包/分发 ADR。只有用户明确决定开始正式发布时，才建立独立发布阶段并决定：

- Windows 最低版本、Linux 发行版和目标架构；
- 首发平台与分发渠道；
- MSIX/MSI/EXE、AppImage/Flatpak/deb 或其他 installer；
- 签名、升级、卸载和回滚；
- PySide6 Community/LGPL 或 Commercial 路线；
- 受控 PyAV/FFmpeg build、正式 provider 和系统播放器矩阵；
- SBOM、notices、对应源码、H.264/AAC 地区责任和发布审批。

ADR-0002 已固定的 development/reference 与正式分发边界继续有效；本次只把原先分配给 v0.12 的正式发布责任顺延，不取消任何正式分发义务，也不批准当前开发 wheel。

## 11. 实施拆分与授权门槛

### 11.1 v0.12.1 桌面产品主窗口与信息架构设计

目标：先固定产品主窗口、菜单、素材/预览/Timeline/状态栏布局，以及主链路和异常状态，再开始 UI 代码。

前置门槛：本计划已战略确认；v0.12.1 获单独的纯设计授权。

范围：

- 主窗口线框与尺寸约束；
- 菜单、工具栏、快捷键和状态栏；
- 素材、预览、Timeline 和未来属性检查器的位置与职责；
- 首次启动、空工程、正常编辑、dirty close、offline、保存失败、导出中/失败和 recovery 状态；
- 焦点、选择联动、错误反馈和普通信息/诊断信息分离；
- Windows/Linux 桌面交互差异边界。

本子阶段只做设计，不实现代码。

### 11.2 v0.12.2 产品外壳、主题与工程生命周期

前置门槛：v0.12.1 设计经战略确认；v0.12.2 获单独实现授权。

范围：

- 应用入口与 composition root；
- QMainWindow、菜单、工具栏、素材/预览/Timeline/状态栏骨架；
- Light/Dark 语义 Theme token；
- `.movix` 新建、打开、最近、保存、另存为；
- 原子保存和 dirty close；
- 产品化错误呈现。

本子阶段不实现 relink/recovery、缩略图或特效。

### 11.3 v0.12.3 素材区、Timeline playhead、缩略图与画布预览

前置门槛：产品 shell 和工程生命周期通过自动测试与真实窗口 smoke；v0.12.3 获单独授权。

范围：

- 多素材导入、显式 stream 选择和加入 Timeline；
- Timeline playhead、标尺 click/drag seek；
- 连续 `position` 与帧对齐 `video_time` 边界；
- 基本 Timeline 滚动/缩放；
- 素材和 Clip 最小缩略图、缓存与 stale 规则；
- 横/竖屏画布感知预览；
- Preview/Export preset 和 fit/center/black 一致性。

### 11.4 v0.12.4 offline relink、crash recovery、设置、诊断与跨平台验收

前置门槛：工程生命周期、播放、Timeline 与画布预览稳定；v0.12.4 获单独授权。

范围：

- 严格 offline relink 与原子 Asset/binding 更新；
- recovery 快照、检测、恢复、放弃与清理；
- stale project/export temp 精确识别；
- 最近路径、主题、窗口状态等最小设置；
- 本地日志和诊断视图；
- Windows/Linux CI、Qt offscreen 与开发环境真实窗口 smoke；
- v0.12 全阶段自动和人工验收。

各子阶段只在获得单独授权后实施。完成一个子阶段不自动授权下一个子阶段。

## 12. 自动测试与人工验收

### 12.1 自动测试

v0.12 全阶段必须保持并扩展：

- Core/Project JSON 规范往返与 legacy v0.1 reader；
- `.movix` 与 legacy `.movix.json` 打开/另存为；
- 原子保存、失败不清 dirty、旧文件 byte-for-byte 保持；
- dirty close 三分支；
- 多素材导入、明确 stream 选择与 hard cut；
- relink 成功/拒绝及失败原子性；
- recovery 创建、发现、恢复、放弃、清理与损坏候选；
- stale temp 所有权和不得模糊删除；
- playhead click/drag、seek、position/video_time 与 stale generation；
- thumbnail binding/transform/time/revision/cache key 与有界 worker；
- 横/竖屏画布预览与导出共同 preset/fit 语义；
- theme 切换不改变 Project/history/dirty；
- rapid open/close/import/play/export/recovery 不留 worker、handle 或 temp；
- Windows/Linux 纯契约与 Qt offscreen 测试。

涉及 PySide6、PyAV、真实 audio device 或真实 encoder 的测试必须报告实际执行和所有 skip，不能把 optional dependency 缺失后的 skip 当作完整验收。

### 12.2 Windows/Linux 开发环境手动验收

至少覆盖：

- 从开发环境启动应用；
- 新建工程、导入两份真实 A/V 素材、加入 Timeline 并形成 hard cut；
- move/trim/split/delete/undo/redo；
- playhead click/drag、带声音播放、gap、EOS 和 rapid seek；
- 横/竖屏画布预览与真实 MP4 导出一致；
- 保存、关闭、重开后 Project/binding/link/range 保持；
- dirty close 的保存/放弃/取消；
- 移动源媒体后的 offline 提示与严格 relink；
- 模拟异常退出后的 recovery；
- 保存失败、无权限、provider 不可用和导出失败；
- Light/Dark 主题、DPI、窗口最小尺寸和文字可读性；
- 快速关闭不留线程销毁警告、traceback 或退出挂起。

Windows 和至少一个 Linux 开发环境必须分别完成真实窗口 smoke。该证据只证明 v0.12 开发兼容，不等于正式发行支持。

## 13. v0.12 完成条件

只有同时满足以下条件，才能把 v0.12 标记为完成：

1. 本计划已战略确认，各实施子阶段均获得过单独授权；
2. 从开发环境启动后，普通用户无需命令行参数即可完成 `.movix` 创建/打开、导入、硬切编辑、预览、保存重开和 MP4 导出；
3. Timeline playhead、最小缩略图和画布感知预览完成自动与真实窗口验收；
4. offline relink、dirty close、crash recovery 和 stale temp 具有明确、原子、可验证的恢复路径；
5. Project、history、dirty、recovery、旧工程文件和已有成功输出满足失败不破坏不变量；
6. Light/Dark 主题由集中式语义 token 驱动，不改变工程状态；
7. Windows/Linux CI、Qt offscreen 及两平台开发环境真实窗口 smoke 通过并准确报告 skip；
8. 全量自动测试、compileall、`git diff --check` 和所有阶段要求的真实测试通过；
9. Context、索引和长期契约同步为最终事实。

v0.12 完成不表示：

- 已生成 installer；
- 已决定系统最低版本或分发渠道；
- 当前 PyAV/FFmpeg wheel、libx264 或 h264_mf 已批准分发；
- 已完成 SBOM、签名、发布法律审批或目标用户市场验证；
- Windows/Linux 已成为正式支持的发行平台。

## 14. 已知风险与停止条件

| 风险 | 影响 | 处理与停止条件 |
| --- | --- | --- |
| 主窗口设计未确认就并行实现多个面板 | UI 状态和职责重复 | v0.12.1 先完成信息架构，未确认不开始 shell |
| 保存仍直接覆盖目标 | 工程可能损坏或 dirty 错报 | v0.12.2 不得通过工程生命周期验收 |
| relink 被实现为静默 rebind | 工程引用的物理内容变化 | 契约拒绝，失败保持 Project 不变 |
| recovery 自动覆盖原工程 | 用户数据不可逆丢失 | 必须改为独立候选和用户确认 |
| 缩略图解码阻塞 GUI 或缓存失控 | 主界面不可用、内存增长 | 有界 worker/cache 和 stale 测试不过即停止 |
| Preview 与 Export 画布不一致 | 用户看到的不是输出结果 | 共同 preset/fit 契约不过即不得验收 |
| Widgets 主题仍散落硬编码颜色 | 后续主题无法维护 | Light/Dark 与语义 token 作为 UI 验收条件 |
| 为跨平台写两套领域语义 | Windows/Linux 行为漂移 | 平台差异只留 adapter，共用契约与测试 |
| 借产品化引入特效/插件/QML 重写 | 阶段失焦并破坏硬切合同 | 明确移出 v0.12，需后续顶级阶段设计 |
| 偷偷加入 installer/正式 provider | 规避发布审查 | 立即停止并回流到未来发布阶段设计 |

## 15. 已知文档债务

当前仍有一处独立文档债务：根 `README.md` 仍写 v0.2-alpha、Project JSON v0.1、150 tests 和只读 viewer，不代表当前 v0.11 完成状态。README 应在后续聚焦入口文档任务中更新；不得用其过期描述覆盖当前契约。

## 16. 当前结论

v0.12 的总边界是桌面产品 UI、工程生命周期和错误恢复，不是正式发布或专业剪辑能力扩张：

1. `.movix` 继续承载 Project JSON v0.2；普通保存不使用 ZIP。
2. 继续使用 Qt Widgets + QGraphicsView；不迁移 QML。
3. 建立 Light/Dark 语义主题；不建立皮肤插件系统。
4. 补齐主窗口、素材区、画布预览、Timeline playhead、最小缩略图和状态栏。
5. 补齐原子保存、dirty close、offline relink、crash recovery、stale temp、设置和诊断。
6. Windows/Linux 保持同一平台无关语义并完成开发兼容验证，但不做安装包或正式支持声明。
7. 转场、特效、关键帧、通用 render graph、插件系统和 QML 均不属于 v0.12。
8. 正式发布所需的系统版本、渠道、installer、签名、PySide6 许可和受控媒体 runtime 全部延后。
9. 下一步是 v0.12.1“桌面产品主窗口与信息架构”的纯设计；尚未授权开始。
