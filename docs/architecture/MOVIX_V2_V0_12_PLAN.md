# Movix v2 v0.12 桌面产品 UI、工程生命周期与错误恢复计划

## 1. 文档状态

- 状态：设计已于 2026-07-17 经战略总对话确认。
- 当前实施状态：D2b2d3已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称。E1b、E2a至E2b2d2c2b私有foundation已完成，c2b native port已实现；E2b2d2c3a保留独立Panel/theme owner、Welcome/Editor页面seam、私有Product Shell/QMainWindow一次性bind、唯一interaction observation与terminal completion后teardown的设计，E2b2d2c3b已落实其中的私有Shell结构、两页seam、Media/Export窄owner和close bind foundation，E2b2d2c3c1已完成私有semantic theme契约设计，E2b2d2c3c2已完成私有owner与最小token application实现，E2b2d2c3d1已实现私有Menu/Toolbar Command Surface，E2b2d2c3e1已完成最小Canvas / Export composition boundary契约设计，E2b2d2c3e2a已实现private Canvas session foundation，E2b2d2c3e2b已实现private `CommandExportPort` adapter与runtime export binding，E2b2d2c3e2c1已锁定Product Canvas / ExportPanel action adapter契约，E2b2d2c3e2c2已实现private product observation、ExportPanel seam和被动action adapter。该adapter尚未进入产品composition，唯一50 ms observation pump尚未实现，产品路径未实例化legacy `QtExportController`。当前全量自动测试为2196 passed、0 skipped；`movix.ui.qt.__all__`为20项唯一名称；当前没有真实product composition或正式产品入口，人工产品验收延期至首次真实产品入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险，E、v0.12.2与v0.12仍未完成。
- 前置状态：v0.1–v0.11 均已完成；v0.11.3 与 v0.11 已于 2026-07-16 完成自动、真实导出和 Windows 交互人工验收。
- 阶段重划：v0.12 不承担正式发布、安装包、签名、升级渠道、受控发行 runtime 或发布法律审批。上述内容整体延后到用户明确决定正式发布时的独立阶段。
- 真实来源：产品与架构边界以当前 Product/Architecture 文档及 ADR 为准；公开格式和行为以长期契约与契约测试为准；当前实现以代码与测试结果为准；当前阶段状态以 `docs/PROJECT_CONTEXT.md` 为准。
- 路线 B 后继状态：产品负责人已确认不继续完成本文的单活动工程 composition，也不把当前 ProductShell、current-only runtime provider 或 session-only Canvas 提升为产品能力上限。本文继续作为 v0.12 历史计划和现有 foundation 来源；Workspace / per-tab owner 与 composition 后继边界已由 `MOVIX_V2_WORKSPACE_COMPOSITION_ARCHITECTURE.md` 和 ADR-0003 于2026-07-27战略审核接受。后继设计复用已验证语义和测试向量，不强制保留现有类，也不授权 Contract 或实现；旧 E、E2b2d2c3f1 和旧 v0.12.3 composition 顺序不再继续。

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

v0.12 只交付两个受控内置视觉模式：Light与Dark。E2b2d2c3c1已经锁定私有semantic theme owner和最小token application契约，E2b2d2c3c2已实现该最小foundation；它不等于产品默认主题、设置恢复或完整产品接线完成。foundation不支持System、第三方主题、皮肤脚本、动态QML、主题注册中心、service locator或布局插件。产品默认主题及未来应用设置恢复仍由后续composition/settings产品决策显式提供，不能从操作系统、当前palette、QAction、文件名或媒体推断。

#### 5.2.1 闭合集合与值的地位

后续`semantic_theme.py`只允许为**新的Qt产品主题运行路径**建立两份集中、确定性、同字段的内置纯值表。私有不可变token值的闭合集合固定为：

| 能力族 | token字段 |
| --- | --- |
| 通用surface | `window`、`surface`、`elevated_surface`、`border` |
| 文字 | `text_primary`、`text_secondary`、`text_disabled`、`text_on_accent` |
| 强调与状态 | `accent`、`selection`、`error`、`warning`、`success` |
| Timeline | `timeline_background`、`timeline_ruler`、`timeline_grid` |
| Clip与选择 | `video_clip`、`audio_clip`、`linked_selection` |
| 未来既有产品能力的预留视觉 | `playhead`、`thumbnail_placeholder` |

Light/Dark缺任一字段、字段不一致、为新的主题路径在表外新增散落十六进制常量或按Widget临时拼颜色均为协议违约。具体`#RRGGBB`数值不是Project格式、公共API或长期产品契约；长期契约只固定字段、语义映射和“两张集中内置表”。新的主题路径中的QPalette、QSS和Scene绘制只能从激活表的token取色，不能在Product Shell、TimelineScene、Preview、Panel、Item或QAction另存颜色真相。既有公开`ClipView.color`及其`_clip_color()`生成值为公共兼容数据，保持原样但不驱动新的Qt产品主题；它不构成第二份theme truth，也不要求从整个代码库删除该十六进制值。

#### 5.2.2 应用范围与现有硬编码迁移

主题owner在一次成功切换中把同一套token应用到固定sink：

1. **标准Qt Widgets：** 统一替换`QApplication`的完整`QPalette`。`Window/Base/AlternateBase/Button`分别消费`window/surface/elevated_surface/surface`，文字角色消费对应primary/disabled与`text_on_accent`，`Highlight`/link消费`selection`/`accent`，边框和中间明暗角色只从`border`推导。`ExportPanel`、Product Shell、Welcome与普通控件优先继承此palette，不建立自己的theme bool或颜色表。
2. **bounded QSS：** 只允许owner以一次完整替换、不可追加的应用级QSS处理palette无法表达的既有预览占位外框。其固定selector仅覆盖`ReferencePreviewPanel`的命名placeholder label，颜色消费`thumbnail_placeholder`、`text_primary`与`border`；当前`font-size`、weight、padding和border宽度可保留为两主题相同的非token布局常量。Widget不得自行`setStyleSheet()`叠加颜色；重复激活不重新拼接或累积QSS。
3. **Timeline自绘：** `TimelineScene`必须消费同一token值，原地更新网格和Clip item绘制而不重建ViewModel、Scene、geometry、selection、drag或edit intent。下一foundation迁移的是**当前Qt实际绘制所消费的颜色来源**，包括现有`_BACKGROUND`、ruler/track/grid/border/text常量、clip border、selected trim handle，以及当前由`ClipView.color`进入Qt绘制的video/audio/text颜色。Scene在新的主题路径中以既有`ClipKind`、`TrackKind`和linked selection observation选择`accent`、`video_clip`、`audio_clip`、`linked_selection`、`border`与`text_on_accent`；不再把`ClipView.color`或`_clip_border_color()`作为Qt颜色输入。`ClipView.color: str`与其既有`_clip_color()`输出必须保持公开兼容；在新的Qt semantic theme路径中它是被忽略的legacy display hint，本批不删除、弃用或改变它。若未来需要清理该字段，必须作为单独的公共ViewModel API/Contract演进任务重新授权。token提交只能走私有sink adapter、私有方法或其他不进入`__all__`的seam；不得改变`TimelineScene(...)`、`TimelineView(...)`或`ReferencePreviewPanel(...)`构造签名、要求现有调用方新增theme参数，或破坏`examples/timeline_viewer.py`的构造兼容性。
4. **Preview：** `ReferencePreviewPanel`的现有`#111827/#f8fafc/#334155`占位QSS全部迁移到上述bounded QSS；无frame/loading/gap/error的外框和占位消费同一token。实际`QImage/QPixmap`视频帧只继续fit/center显示，主题不得重着色、调色、重新解码或改变其像素。

目前没有playhead或缩略图真实绘制，故本foundation只定义`playhead`与`thumbnail_placeholder`，不伪造Widget或临时视觉。它们首次接入时必须直接消费该表，不能再引入颜色常量。这不是把Dark模式问题延期：所有当前实际有颜色的Timeline和Preview占位视觉均在下一最小实现范围；`TimelineView`和`ExportPanel`没有额外硬编码颜色要保留。

主题只改变视觉token，不改变控件结构、菜单语义、Timeline编辑行为、Core、Project JSON、history、dirty、preview position、export state、窗口尺寸或DPR计算。token是逻辑颜色，不按物理DPR建立变体；Scene仍使用Qt logical coordinate，主题不得把scene坐标乘device pixel ratio。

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
| editing history/cursor/local saved cursor | editing session | 否 |
| document path/source kind/full saved baseline/dirty/session identity | app DocumentSession | 否 |
| playhead/playing/buffer/device epoch | app preview coordination | 否 |
| export job/progress/receipt | export coordination/diagnostics | 否 |
| selection/window geometry/panel sizes/theme/recent paths | Qt/app settings | 否 |
| thumbnail/preview frame/cache | media/Qt adapter cache | 否 |
| recovery candidate index | app recovery storage | 否；只引用独立 Project 快照 |

Qt、ViewModel、QGraphicsItem、QImage/QPixmap、QAudioSink、PyAV container/frame/filter 和 encoder 都不能成为工程真相。

### 8.3 需要新增或更新的长期契约

在对应实现开始前，至少应评估并按需建立或更新：

- Project JSON v0.2：说明 `.movix` 产品扩展名不改变 schema；
- app 工程生命周期：document state、完整 dirty baseline、原子保存、command-state、dirty close、identity/stale 与 child coordinator 生命周期；当前设计见 `../app/DOCUMENT_LIFECYCLE_V0_1.md`；
- app Command Router：公共API、fresh gate、route、dialog/dirty、continuation与truth owner边界；D2a锁定的契约见`../app/COMMAND_ROUTING_V0_1.md`，D2b2d3已完成最终审计与23项公共提交；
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

#### 11.1.1 推荐方案与设计状态

v0.12.1 采用一套固定推荐方案，不保留并列候选；该方案已于 2026-07-17 经用户审阅接受：

> 使用单工程、单主窗口、固定上下分区和固定右侧辅助区。素材在左，画布预览在上部中央，Timeline 横跨底部；导出使用右侧辅助区，未来属性检查器复用同一稳定位置但当前不显示。所有业务操作通过统一 command/intent 路由进入 app，不由 Widget、Scene 或 `QGraphicsItem` 直接修改工程。

本设计面向普通创作者，不提供多工作区、任意 Dock、多工程标签、自由面板编排或专业 NLE 工具模式。v0.12.1 完成后可以进入 v0.12.2 **设计评审**，但不自动授权 v0.12.2 实现。

设计中的名称是产品语义名称；最终可本地化标签可以使用中文。顶级菜单的规范 identity 仍记为 `File / Edit / View / Playback / Help`，不能因翻译产生两套命令。

#### 11.1.2 当前代码基线与产品化差距

截至 v0.12.1 设计开始时，仓库真实代码状态是：

- `examples/timeline_viewer.py` 是唯一完整 Qt composition root；它创建普通 `QWidget`，按 Preview、Export、Timeline 纵向堆叠并设置 `1100 × 850`，不是 `QMainWindow` 产品壳；
- 当前没有产品应用入口、菜单栏、工具栏、素材 Panel、主状态栏、启动页、最近工程、设置或诊断视图；
- `TimelineView/TimelineScene` 已支持 linked selection、move、双向 trim、Delete 和 `Ctrl+B` split intent，但没有跨轨道 playhead、标尺 seek、缩略图或产品级缩放控制；
- `ReferencePreviewPanel + QtAVPreviewController` 已消费唯一 `AVPreviewState`，具备 play/pause/seek/retry、buffering/EOS/error 和带声音预览，但当前只做素材比例 fit，不模拟所选导出画布；
- `ExportPanel + QtExportController` 已具备显式横/竖 preset、目标路径、覆盖确认、进度、取消、重试、完成后打开和结构化错误投影；它当前永久占用示例纵向布局，产品壳应改放到按需展开的右侧辅助区；
- `TimelineEditCoordinator.save_project()` 仍直接调用 `Project.save_json()` 覆盖目标；bootstrap 只有首次创建路径使用 sibling temp + replace。v0.12.2 不能复用前者声称原子保存已完成；
- Scene、Preview 中仍存在局部硬编码颜色，当前没有集中 Light/Dark semantic token；
- 当前公开 UI intent 只有 move/trim/delete/split。新建/打开/导入/加入 Timeline/另存为/关闭/relink/recovery/canvas selection 仍缺少统一 app intent 或 document session；
- 当前 `TimelineViewModel` 只投影 Track、Clip、tick 和几何数据；素材列表、playhead、thumbnail、document state、selection、notification、canvas 和 diagnostics DTO 尚不存在。

因此 v0.12.1 只固定目标形态和所需前置，不把计划描述成当前能力。

#### 11.1.3 主窗口信息架构

产品窗口固定为：

```text
QMainWindow
├── Menu Bar
├── Global Toolbar
├── optional global notification strip
├── Central Widget
│   └── Vertical Splitter
│       ├── Upper Workspace
│       │   └── Horizontal Splitter
│       │       ├── Media Panel
│       │       ├── Canvas Preview Panel
│       │       └── Auxiliary Panel Slot
│       │           ├── Export Task Panel（v0.12 已有真实用途）
│       │           └── Future Inspector（只保留位置，当前不显示）
│       └── Timeline Panel
└── Status Bar
```

不使用 `QDockWidget`，不允许拖出、浮动、重排或保存任意 Dock topology。右侧辅助区一次只显示一个产品定义的 Panel；v0.12 只使用 Export，未来 Inspector 必须等属性语义形成长期契约后才能进入该位置。

正常编辑线框：

```text
┌ Movix — Project.movix* ──────────────────────────────────────────────┐
│ File  Edit  View  Playback  Help                                     │
├───────────────────────────────────────────────────────────────────────┤
│ New  Open  Import │ Undo Redo │ Save │ Export                        │
├─────────────────────── optional notification strip ──────────────────┤
│┌ Media ───────────┐│┌ Canvas Preview ─────────────┐│┌ Export ───────┐│
││ Import media     │││ [横屏] [竖屏]               │││ preset/path   ││
││ ✓ shot-01.mp4    │││                            │││ progress      ││
││ ! shot-02.mp4    │││       fit / center         │││ Cancel/Retry  ││
││                  │││       black padding        │││               ││
││ Add to Timeline  │││  Play/Pause  00:03 / 00:12 │││               ││
│└──────────────────┘│└────────────────────────────┘│└───────────────┘│
├══════════════════════ vertical splitter ══════════════════════════════┤
│ Timeline   [−] [100%] [+]                                             │
│ 00:00       00:05       00:10                                         │
│ V1   [clip A────────][clip B────────]                                  │
│ A1   [clip A────────][clip B────────]                                  │
│                         │ playhead                                     │
└───────────────────────────────────────────────────────────────────────┤
│ Ready / last action              00:03.120   100%   Landscape         │
└───────────────────────────────────────────────────────────────────────┘
```

Export Panel 关闭时，Preview 占据其空间；关闭 Panel 只隐藏任务视图，不取消 active export。状态栏持续显示任务摘要，`File > Export MP4` 或工具栏 Export 重新打开同一任务。

空工程线框：

```text
┌ Movix — Empty Project.movix ─────────────────────────────────────────┐
│ File  Edit  View  Playback  Help                                     │
├───────────────────────────────────────────────────────────────────────┤
│ New  Open  Import │ Undo(disabled) Redo(disabled) │ Save × │ Export ×│
├───────────────────────────────────────────────────────────────────────┤
│┌ Media ───────────┐│┌ Canvas Preview ───────────────────────────────┐│
││ No media yet     │││ Timeline is empty                            ││
││ [Import media]   │││ Choose a canvas after adding media           ││
│└──────────────────┘│└───────────────────────────────────────────────┘│
├═══════════════════════════════════════════════════════════════════════┤
│ Timeline                                                              │
│  Import media, confirm streams, then use “Add to Timeline”.           │
└───────────────────────────────────────────────────────────────────────┤
│ Empty project · saved                                                  │
└───────────────────────────────────────────────────────────────────────┘
```

异常/恢复线框：

```text
┌ Movix ───────────────────────────────────────────────────────────────┐
│ File  Edit  View  Playback  Help                                     │
├───────────────────────────────────────────────────────────────────────┤
│                         Welcome to Movix                              │
│                  [New Project]  [Open Project]                        │
│                                                                       │
│  ┌ Recovery candidate ─────────────────────────────────────────────┐  │
│  │ Project A · newer than last successful save                    │  │
│  │ Original file will not be overwritten automatically.           │  │
│  │ [Recover as dirty document] [Discard candidate] [Details]      │  │
│  └─────────────────────────────────────────────────────────────────┘  │
│                                                                       │
│  Recent Projects                                                      │
│  Project B.movix                                                       │
└───────────────────────────────────────────────────────────────────────┤
│ Recovery available · no project opened                                │
└───────────────────────────────────────────────────────────────────────┘
```

首次启动且没有工程时只显示 Welcome/Recent/Recovery 页面，不创建 demo Project，不显示空白专业工作区，也不要求命令行参数。打开或新建成功后才切换到 Editor 页面；失败时原页面或原 active Project 保持不变。

#### 11.1.4 窗口尺寸、比例、Splitter 与折叠

所有尺寸使用 Qt logical pixel，不以物理像素或固定 DPI 计算：

| 项目 | 推荐值与规则 |
| --- | --- |
| 首次默认窗口 | `1440 × 900` logical px；先限制在当前可用屏幕区域内再显示 |
| 产品最小窗口 | `1024 × 680` logical px；系统字体增大导致内容不足时 Panel 内滚动，不裁掉主操作 |
| 上部工作区 / Timeline | 初始 `56% / 44%`；上部最小约 320，Timeline 最小约 220，均不能拖到 0 |
| Media Panel | 初始约上部宽度的 24%，推荐 280–320；最小 240；不因内容名称自动变宽 |
| Preview | 吃掉其余弹性空间；推荐最小 480；画面只按共同 canvas contract fit |
| Auxiliary Panel | 关闭时宽度为 0；打开 Export 时初始 320，允许约 280–380；不浮动 |
| Splitter restore | 保存在应用设置；启动时按当前屏幕和最小值 clamp；损坏/过期设置回到默认比例 |

折叠规则固定为：

- Media Panel 可由自身 header 和 `View > Media Panel` 显式折叠为窄边栏；窗口缩小时不静默改变用户折叠偏好；
- Auxiliary Panel 可关闭；active export 仍继续，状态栏提供重新打开入口；
- Preview 和 Timeline 是产品主链路，不提供关闭、浮动或完全折叠；
- Timeline header 自带局部 zoom controls；它们不进入全局 Toolbar，也不通过 `QGraphicsView` 任意二维缩放改变轨道高度；
- 保存的窗口位置若落在已移除显示器之外，恢复到当前主屏可见区域；最大化状态可以保存，但不保存全屏或任意 Dock 信息；
- 右侧未来 Inspector 只保留插入边界，不显示空 Panel、不提供 disabled “Properties” 命令，也不伪造属性模型。

#### 11.1.5 主要区域职责、非职责与阶段真实性

| 区域 | 职责 | 明确非职责 | 成为真实产品 UI 的阶段 |
| --- | --- | --- | --- |
| Welcome | New/Open/Recent、recovery candidate 摘要 | 不创建 demo、不展示工程真相 | shell 在 v0.12.2；recovery card 在 v0.12.4 |
| Menu/Toolbar | 统一 QAction/command 入口、enabled/reason 投影 | 不直接写 Project 或各自维护状态 | v0.12.2；后续命令随能力上线才显示 |
| Media Panel | Asset 列表、名称/时长/缩略图/online 状态、stream 确认、Add to Timeline、Relink 入口 | 不做文件夹/标签/搜索/代理，不成为 Asset 数据源，不提供删除资产 | 骨架 v0.12.2；真实导入/thumbnail/Add 在 v0.12.3；Relink 在 v0.12.4 |
| Preview | 单一 Timeline program preview、canvas preset、transport、时间读数、局部错误/重试 | 不是 source monitor；素材选择不切换 source preview；不计算 source time、PTS、sample 或 fit 参数 | 复用 A/V preview 于 v0.12.2；canvas-aware 在 v0.12.3 |
| Timeline | 标尺、playhead、Track/Clip、关联选择和受限硬切编辑、水平滚动/缩放 | 不持有 Project，不提供效果/转场/波形/关键帧/任意工具模式 | 既有编辑嵌入 v0.12.2；playhead/thumbnail/zoom 完成于 v0.12.3 |
| Auxiliary Export | Canvas selection intent、Router target transaction、真实coordinator的progress/cancel/retry/open output投影与结构化恢复建议 | 不构造 ExportPlan、不持有 codec/provider/Canvas/export job 真相、不形成队列，也不走legacy direct-start | E2b2d2c3e1完成最小边界设计，E2b2d2c3e2a/e2b完成Canvas state、private adapter与runtime binding；后续独立批次完成Panel产品迁移与composition |
| Status Bar | 短期普通反馈、document/task 摘要、position/zoom/canvas | 不显示长 traceback，不代替可操作错误 Panel | v0.12.2 |
| Future Inspector | 未来呈现 selection 对应的已契约属性 | v0.12 不显示、不编辑任何属性、不建立插件接口 | 仅设计保留位置，无实现阶段 |
| Diagnostics | 本地只读诊断、复制摘要、打开日志目录 | 不默认包含完整路径/Project/媒体内容，不远程上报 | v0.12.4 独立 modeless window |

v0.12.2 是内部子阶段，不是假装完成的产品版本。尚未实现的 Import、canvas、relink、recovery、diagnostics 命令在对应能力上线前不进入最终菜单或工具栏；开发构建若需要展示 Panel 骨架，必须明确标记“尚未接入”，不得以无原因 disabled action 冒充可用功能。

#### 11.1.6 菜单、工具栏与命令矩阵

最小菜单固定为：

```text
File
    New Project
    Open Project…
    Open Recent >
    Close Project
    ─────────────
    Save
    Save As…
    ─────────────
    Import Media…
    Export MP4…
    ─────────────
    Exit

Edit
    Undo
    Redo
    ─────────────
    Split Clip at Playhead
    Delete Selected Clip
    ─────────────
    Preferences…                 # v0.12.4 才显示

View
    Media Panel
    ─────────────
    Timeline Zoom In
    Timeline Zoom Out
    Timeline Zoom Reset
    ─────────────
    Theme > Light / Dark

Playback
    Play / Pause
    Go to Beginning
    Previous Frame
    Next Frame

Help
    Diagnostics…                 # v0.12.4 才显示
    Open Log Folder              # v0.12.4 才显示
    ─────────────
    About Movix
```

不加入 Cut/Copy/Paste、Select All、Effect、Transition、Workspace、Window、Render Queue、Codec Settings 或 Properties 菜单；当前没有对应产品语义。

Global Toolbar 只放 `New / Open / Import | Undo / Redo | Save | Export`。所有按钮复用同一 QAction 和 command router，不创建第二套 callback。Play/Pause 属于 Preview，Add/Relink 属于 Media，zoom 属于 Timeline header。

下表中的 `...Intent`、`...ViewModel` 和 document/session 名称只是用于说明责任与纯数据边界的概念标签，不预先规定 v0.12.2–v0.12.4 的 Python 类名或文件结构。实现前仍须先搜索现有公开 API，并在对应契约中决定最终名称。

下表中 `P/H/D/U/J` 分别表示持久 Project、editing history、dirty、瞬时 UI/session、export job：

| 命令 | 菜单 / Toolbar | 快捷键 | 启用条件与禁用原因呈现 | 纯 intent / app 能力 | 影响 |
| --- | --- | --- | --- | --- | --- |
| New Project | File / 是 | `Ctrl+N` | 无 modal、无 save/import、无 active export；否则 status tip 说明正在完成的任务 | **缺口** `NewProjectIntent` + document lifecycle | 新建并首次原子保存成功后切换 P；clean |
| Open Project | File / 是 | `Ctrl+O` | 同上；dirty 先走三分支 | **缺口** `OpenProjectIntent` | 切换 active P；不修改源文件 |
| Open Recent | File / 否 | 无 | 有 recent path；缺失项点击后给可恢复通知并允许移除 | 同 Open + recent settings | U |
| Close Project | File / 否 | `Ctrl+W` | 有 active Project；active export返回`export_active`，不等待/取消 | Batch C2a已有纯app Close gate、child顺序与continuation；Qt intent仍缺 | 释放 session；dirty 走三分支 |
| Save | File / 是 | `Ctrl+S` | active 且 dirty；legacy source 强制转 Save As；saving 时禁用 | **缺口** 原子 `SaveProjectIntent` | 不改 P/H；成功推进保存基线并清 D |
| Save As | File / 否 | `Ctrl+Shift+S` | active 且未 saving/export close | **缺口** `SaveProjectAsIntent` | 成功更换 path、清 D；旧文件不变 |
| Import Media | File / 是 | `Ctrl+I` | active、未 saving；probe/commit active 时禁用并显示“正在导入” | **缺口** batch probe/import intent | confirm 后 P+D；默认不进 H |
| Add to Timeline | Media local / 否 | 无 | 单一 Asset、有已确认 stream、无 active drag/save | **缺口** `AddAssetToTimelineIntent` | 一次原子 P+H+D，linked pair append |
| Relink Media | Media local / 否 | 无 | offline Asset 且 v0.12.4 validator 可用 | **缺口** strict relink intent | 成功 P+D；失败全不变 |
| Export MP4 | File / 是 | `Ctrl+E` | active、Timeline 非空、Canvas session已显式选择、无 active job | E2b2d2c3e1已锁定Canvas intent -> app truth -> Router -> private adapter -> coordinator，E2b2d2c3e2a/e2b已实现Canvas state、adapter与runtime binding；产品接线仍缺 | 新 J；不改 P/H/D |
| Exit | File / 否 | 系统 `Alt+F4`；Linux 可显示 `Ctrl+Q` | 无 blocking modal；dirty/export 走统一 close gate | Batch C2b已有纯app `exit_application()`/continuation；Qt dialog与window intent仍缺 | 不改工程；协作close worker，terminal后提交CLOSED |
| Undo | Edit / 是 | `Ctrl+Z` | Timeline focus、`can_undo`、无 drag/save；文本控件优先自己的 undo | 已有 `TimelineEditCoordinator.undo()` | P+H+D；刷新 preview |
| Redo | Edit / 是 | `Ctrl+Shift+Z`；Windows 接受 `Ctrl+Y` alias | 同 Undo，需 `can_redo` | 已有 `redo()` | P+H+D；刷新 preview |
| Split | Edit / 否 | `Ctrl+B` | Timeline focus、有效 Clip selection、无 drag、`video_time` 在 Clip 内 | 已有 `SplitClipIntent` | P+H+D |
| Delete Clip | Edit / 否 | `Delete` | Timeline focus、有效 Clip selection、无 drag | 已有 `DeleteClipIntent` | P+H+D；不删除 Asset |
| Media Panel | View / 否 | 无 | active Editor | Qt shell layout intent | U/settings only |
| Zoom In/Out/Reset | View / Timeline local | `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | Timeline focus或菜单调用；达到边界时说明 | **需调整** timeline scale intent/ViewModel rebuild | U/settings only |
| Theme Light/Dark | View / 否 | 无 | 总是可用，无 active theme transition | **缺口** theme settings intent | U/settings；不改 D |
| Play/Pause | Playback / Preview local | `Space` | Preview/Timeline focus、非文本输入、非 ERROR/CLOSED；ERROR 提示 Retry | 已有 `play()/pause()` | U only |
| Go to Beginning | Playback / 否 | `Home` | Preview/Timeline focus、有 active Project | 已有 `seek(Time.zero())` | U only |
| Previous/Next Frame | Playback / 否 | `Left` / `Right` | Preview/Timeline focus、无 drag；app 按 edit rate clamp | **缺口** frame-step intent | U only |
| Retry Preview | Preview local / 否 | 无 | `PlaybackStatus.ERROR` | 已有 `retry()` | U only |
| Cancel/Retry Export | Export local / 否 | 无 | 按 `ExportState` | 已有 `cancel()/retry()` | J only |
| Preferences | Edit / 否 | 无 | v0.12.4 settings 可用 | **缺口** settings intent | settings only |
| Diagnostics / Logs | Help / 否 | 无 | v0.12.4 diagnostics 可用 | **缺口** diagnostics DTO/platform port | U only |
| About | Help / 否 | 无 | 总是可用 | Qt static app metadata | U only |

被禁用 QAction 的 tooltip/status tip 必须说明原因。用户通过快捷键尝试当前不可用的编辑命令时，command router 在状态栏短暂显示同一原因；不能静默吞掉，也不能弹出错误对话框。

#### 11.1.7 产品主链路与失败路径

| 步骤 | 主入口与用户反馈 | 失败或取消路径 |
| --- | --- | --- |
| 1. 首次启动 | Welcome 显示 New、Open、空 recent；有 recovery 时显示醒目卡片 | settings 损坏回默认，不阻止启动；诊断记录稳定 code |
| 2. 新建工程 | `File > New` 或 Welcome；直接打开 native Save dialog，默认 `.movix`；app 使用 v0.12.2 设计评审明确决定的 edit rate 创建空 Timeline并原子首次保存，成功后进入 clean 空工程 | edit rate 未决时不得由 Qt 顺手选择或开始实现；cancel 保持原页面/原 Project；目标存在先确认；序列化/权限/磁盘失败不激活新 Project、不覆盖旧文件 |
| 3. 打开工程 | `File > Open`/Recent；filter 优先 `.movix` 与 legacy `.movix.json`，最终以 schema 校验，不仅凭扩展名 | corrupt/unsupported 使用 modal 错误摘要；当前 Project 不变；可打开 Diagnostics/返回 |
| 4. legacy 输入 | v0.1 或 `.movix.json` 只读加载并在标题/状态栏标记 legacy source | clean普通Save为无副作用`document_clean`；dirty普通Save转为Save As，默认 sibling `.movix`；不自动覆盖/迁移 legacy 源 |
| 5. 导入一个或多个媒体 | Media `Import` 或 `Ctrl+I`；native multi-file dialog后进入 modal import review，后台 probe，逐文件显示结果 | probe cancel 时 Project 不变；错误留在对应行，可移除失败文件后继续；confirm 前不提交 |
| 6. 显式确认 stream | 选中 Asset 后在 Media Panel 选择 video 和 original audio global stream；唯一 stream 可预选但仍需用户按 Confirm；允许明确 “No audio” | 未确认或 kind/index/ID 不合法时 Add disabled并给原因；不猜第一条或替代流 |
| 7. 加入 Timeline | `Add to Timeline`；app 以所选 stream 的完整共同合法 presentation range，在 Timeline 末尾 append，一次创建 linked A/V；新增 pair 被选中并聚焦 Timeline | app 无法确定合法范围或 Track/Stream 不兼容时结构化拒绝；Project/history/dirty 全不变 |
| 8. move/trim/split/delete | Timeline pointer + `Delete/Ctrl+B`，Undo/Redo 菜单/toolbar | 拒绝显示非模态局部提示；保留 selection，刷新同一 preview generation，不产生 history entry |
| 9. playhead | 点击 ruler 或拖动跨轨 playhead；Preview time readout同步同一 `AVPreviewState.position` | 非法 seek 由 app 结构化拒绝；stale frame/error 不改变当前位置 |
| 10. 带声音预览 | Preview Play/Pause 或 Timeline/Preview focus下 Space；buffering spinner和状态文字在 Preview | media/binding/device失败留在 Preview overlay并提供 Retry；不修改 Project/history/dirty，不 silent fallback |
| 11. 横/竖画布 | Project session 激活时初值为 None；用户在 Preview header显式选横屏或竖屏，随后 Preview按共同 fit/center/black语义显示 | 未选时 Preview显示单一明确 CTA，Export disabled；不按素材或窗口猜测 |
| 12. 保存/另存为 | Save 状态在状态栏；成功后标题去 `*`；Save As 成功后新路径成为 active path | saving 时锁定 Project mutation；失败显示全局非模态 error strip，保持 dirty、旧路径和旧文件 |
| 13. 关闭 dirty 工程 | window close、New、Open、Close Project 共用 modal `Save / Discard / Cancel` | Save失败时对话框不关闭工程；Discard明确放弃当前内存变化和该session拥有的recovery快照，但不删除原工程文件；Cancel回到编辑 |
| 14. 重新打开 | Recent/Open 重新建立 session、空 history、position 0、无 selection、canvas None | offline 不使合法 Project load失败；进入可编辑 offline 状态；schema/corrupt 则原子拒绝 |
| 15. 导出 MP4 | Export 打开右侧 Panel；显示当前 canvas、选路径、覆盖确认、start snapshot、progress、cancel/retry/open output | offline/binding/provider/save path/output错误按 code给恢复建议；失败/取消不发布目标、不改 P/H/D；旧成功输出保留 |
| 16. offline/relink | Media badge、Clip hatch、Preview overlay共同标识；Media `Relink` 选择候选后 app严格校验 | mismatch 不替换 URI/binding；失败状态保持；成功后 dirty并 refresh preview/thumbnail |
| 17. recovery candidate | Welcome card或打开同源工程前的选择；Recover 创建独立 active Project、空 history、dirty，标题加“Recovered” | 不自动覆盖 original；损坏候选可查看/放弃但不阻止打开原文件；清理失败不破坏候选或原文件 |

Open dialog 允许用户通过 `All files` 选择其他扩展名，但 loader 只接受受支持 schema；Save As 未输入扩展名时追加 `.movix`，输入其他扩展名时要求确认并规范为 `.movix`。扩展名不是绕过 schema 的安全边界。

#### 11.1.8 界面状态、恢复与真实所有者

| 状态 | 用户看到什么 / 主操作位置 | Modal、编辑与关闭 | 恢复 | 真实状态所有者 |
| --- | --- | --- | --- | --- |
| 首次启动无工程 | Welcome New/Open/Recent | 非 modal；无编辑；可关闭 | 新建或打开 | Qt shell + recent settings；无 Project |
| 空工程 | 空 Media/Preview/Timeline CTA | 可保存/关闭；Export disabled | Import | Core Project + document session |
| 已导入、Timeline 为空 | Asset list可选，Add CTA；Preview仍是 empty Timeline | 可编辑 Asset session selection；可关闭走 dirty | Confirm streams + Add | Core Asset；selection/app document session |
| 正常编辑 | canvas frame、playhead、Clip、enabled commands | 非 modal | 正常操作 | Core + editing + preview各自拥有真相 |
| clean | 标题无 `*`，status “Saved” | Close不询问；active export例外 | 无 | document saved baseline |
| dirty | 标题 ProjectName`*`，Save enabled | Close/New/Open触发三分支 | Save/Discard/Cancel | app document session；不能只依赖 Qt title |
| Paused | 稳定 frame/gap、Play enabled | 可编辑/seek/close | Play | `AVPreviewCoordinator` |
| Buffering/Seeking | Preview局部 spinner和“Buffering…”；Pause可撤销 playing intent | 不阻止工程编辑/保存；close协作取消 | 等待、Pause或错误后Retry | `AVPreviewCoordinator` + adapters |
| Playing | Pause按钮、连续position/playhead | 编辑允许；edit后按契约 refresh/buffer | Pause/seek/EOS | `AVPreviewCoordinator` |
| EOS | duration位置、Replay语义的Play | 不阻止 | Play从0重启或seek | `AVPreviewCoordinator` `ENDED` |
| media offline / binding缺失 | Asset offline badge、Clip warning hatch、Preview error overlay | 不阻止 Core edit/save/close；Export可打开但preflight失败 | Relink或重新导入；binding不fallback | Core URI/binding + media observation/error DTO |
| saving | 状态栏 indeterminate task、Save disabled | 暂停 Project mutation/New/Open；Preview可用；关闭等待terminal | 成功clean；失败dirty | app document lifecycle worker/state |
| save failed | global error strip，含 Retry/Save As/Details | 非 modal；继续编辑；dirty close仍阻止退出 | 修路径/空间后Retry或Save As | app structured save error |
| export preflight/running | 右侧 progress；Panel关后状态栏task capsule | 非 modal，允许edit/undo/redo/save；禁止New/Open/Close Project；app close需等待或取消 | Cancel；失败后Retry或新Start | `ExportCoordinator` immutable job |
| export cancelling | progress改为“Cancelling and cleaning…” | 禁止再次Start/Retry及project switch；关闭等待worker | terminal cancelled/error | `ExportCoordinator` |
| export success | success notification + Open Output | 不阻止编辑/关闭 | 新Start可导出当前版本 | coordinator receipt；不进 Project |
| export failed/cancelled | Panel结构化code与建议、Retry | 不阻止编辑；Retry使用冻结request并明确标注 | Retry旧snapshot或Start当前Project | `ExportCoordinator` |
| recovery candidate | Welcome card或同源open选择 | 普通启动非 modal；打开同源时 modal choice；不阻止退出 | Recover/Discard/Open saved | app recovery storage/index |
| Project corrupt/schema unsupported | modal摘要，current Project保持 | 阻止本次open，不阻止原工程编辑/关闭 | 选其他文件、Diagnostics | Core loader error + document lifecycle |
| 当前操作不可用 | disabled action reason或快捷键后的status message | 不 modal，不改变状态 | 满足条件后自动enable | command state projection |
| diagnostics available | Help打开独立modeless只读窗口 | 不抢占主编辑；复制/打开日志为显式动作 | 关闭窗口即可 | diagnostics DTO + platform adapter |

Playback failure 与 export failure 互不覆盖；状态栏只显示优先级最高的短摘要，详细信息仍在所属 Panel。任何 adapter error 都不能被 Qt 转换为 Project mutation。

#### 11.1.9 焦点、选择、快捷键与联动

选择规则固定为：

1. v0.12 只有一个 UI selection session，状态为 `none | asset(asset_id) | timeline_clips(primary_clip_id, linked_partner_id?)`；它是纯 runtime state，不进入 Project/history/JSON。
2. 点击 Media Asset 清除 Timeline Clip selection；点击 Timeline Clip 清除当前 Asset selection。未来 Inspector 只消费该 selection，不拥有它。
3. linked A/V 任一成员被点击时，selection 投影同一 pair；primary ID保留用户点击成员，Delete/Split等 intent仍交给 app解析关系。
4. Asset selection 只改变 Media Panel 详情/stream选择/Add enabled state，不把 Preview切为 source monitor，不移动 playhead。
5. Clip selection不自动seek，不改变 canvas preset。Preview始终显示 Timeline playhead处的节目。
6. Add成功后选择新 pair并把键盘焦点交给 Timeline；Delete成功后清 selection；move/trim/split/rejected edit在 ID仍有效时保留selection。
7. Project open/new/recovery 后 selection清空；playhead由 preview coordinator初始化为0；canvas preset初始化为None。

焦点与快捷键规则固定为：

- `Delete`、`Ctrl+B`、Undo/Redo仅在 Timeline 或其非文本 child 拥有focus时执行 Timeline命令；Media focus下 Delete不删除Asset；
- `Space/Home/Left/Right`只在 Preview canvas或Timeline focus下成为transport命令；Asset list、菜单、toolbar button、dialog不劫持；
- `QLineEdit/QTextEdit/QPlainTextEdit/QComboBox`及可编辑spin/filename字段拥有focus时，文本编辑的 Space、Delete、Left/Right、Home、Ctrl+Z/Redo优先，Timeline command router暂停；
- 文档级 `Ctrl+N/O/S/Shift+S/I/E`可在主窗口普通文本控件focus下执行，但任何 modal dialog打开时由dialog接管；
- active drag期间 Delete/Split/Undo/Redo/zoom和project switch禁用；`Esc`只取消当前未提交drag/对话选择，不产生Project intent；
- native file dialog或modal关闭后恢复触发前focus；Import成功聚焦新Asset，Add成功聚焦Timeline，Open非空工程聚焦Timeline，空工程聚焦Import CTA；
- command router只发送纯ID、`Time`、path intent或enum；不得从focus widget读取Project实体或计算source time。

playhead 的唯一真实状态是 `AVPreviewState.position`；frame-aligned split使用 `video_time`。Timeline Scene、Preview time label和status bar都是同一state投影，不能互相回写float坐标。pointer x先由纯time-mapping边界转换为`Time`，再发送seek intent。

canvas/export preset 的唯一 session owner应位于app层纯状态，初值为None。v0.12.3最终信息架构仍由Preview header承载Canvas选择，Export Panel只显示同一值；但该Preview header控件尚未授权或实现。E2b2d2c3e2c1因此为v0.12.2最小产品路径临时复用现有`ExportPanel`同一个QComboBox作为唯一Qt Canvas selector，且只发送semantic intent；当前阶段不得同时再建Preview selector。未来迁移控件位置必须单独授权并继续复用同一app owner，不能形成两个可写selector或第二份truth。start时Export job复制preset到immutable request。运行中修改session canvas不改变已有job，Panel必须分别显示当前Canvas与“导出启动时的画布”。该session state不进入Project/history/dirty/settings。

#### 11.1.10 信息、警告、错误、诊断与长任务

反馈层级固定为：

| 层级 | 使用场景 | 不应使用 |
| --- | --- | --- |
| Status Bar | 保存成功、selection/command unavailable、当前position/zoom/canvas、后台任务短摘要 | 长错误、多个action、traceback |
| Panel 内提示/overlay | empty state、offline Asset、preview buffering/error、export progress/error、stream未确认 | 跨Project破坏性选择 |
| 全局非模态 notification strip | save failed、recent missing、recovery cleanup failed等跨Panel且可继续编辑的问题；最多显示一个，后续排队 | dirty close、覆盖确认、schema open失败 |
| 非模态短通知 | import完成、export成功、output opened；自动消失但可在status回看最后结果 | 用户必须作选择的失败 |
| Modal dialog | native open/save、import stream review、target overwrite、dirty close、同源recovery选择、corrupt/unsupported open | playback普通错误、edit rejected、buffering、export progress |
| Diagnostics window | 稳定code、版本/provider/capability/receipt、脱敏路径、复制摘要、打开日志 | 自动上传、默认暴露完整路径/Project/媒体 |

长任务规则：

- Import probe：modal review内有逐文件progress和Cancel；confirm前无Project mutation；commit必须作为app原子批次，任一失败保持批次前Project；
- Save：短任务也公开`saving`状态；期间锁定所有持久Project mutation，成功后才推进baseline；Cancel不是首版需求，关闭等待当前原子save返回；
- Preview：buffering只占Preview局部；Pause撤销requested-playing并协作取消无用worker，不弹全局progress；
- Export：非模态、单job；关闭Panel不Cancel；用户关闭应用时若job active，modal只给“继续等待/返回编辑”和“取消导出并关闭”。选择Cancel后主窗口保持可见但禁止project switch，直到coordinator terminal并完成close；
- 不提供“强制杀线程”按钮。第三方调用若长期不返回，必须记录为已知停止条件，不能谎报已取消或已关闭；
- 任一失败/取消不得改变Project/history/dirty、旧工程文件、recovery candidate、已有成功output或原子publication语义。

#### 11.1.11 UI 区域到数据、状态与依赖的映射

| UI 区域 | 显示数据 | 状态所有者 | 发出的 intent | 依赖 ViewModel/DTO | 不得直接访问 |
| --- | --- | --- | --- | --- | --- |
| Welcome | recent/recovery摘要 | settings/recovery app state | New/Open/Recover/Discard | `WelcomeViewModel`（缺口） | Core内部、recovery文件内容、PyAV |
| Menu/Toolbar | command label/enabled/reason | app command state | command ID +纯payload | `CommandState`（缺口） | 直接 Project mutation、Widget callback真相 |
| Media Panel | Asset摘要、streams、online、thumbnail | Core Project + media observation + selection session | Import/SelectAsset/ConfirmStreams/Add/Relink | `MediaLibraryViewModel`、`StreamChoiceDTO`、thumbnail DTO（缺口） | PyAV stream/container、QGraphicsItem、直接binding写入 |
| Preview | canvas frame、transport、position/error | app preview + canvas session | Play/Pause/Seek/Retry/SelectCanvas | 已有 `AVPreviewState`/frame；缺 canvas DTO | Project查询、source/sample/PTS、export scale计算 |
| Timeline | Track/Clip/ticks/playhead/thumbnail/selection | Core投影 + editing + preview + selection | move/trim/split/delete/seek/zoom/select | 已有 `TimelineViewModel`；缺 playhead/thumbnail/selection投影 | Core副本、decoder、float工程时间 |
| Export Panel | preset snapshot、path、progress/error/receipt | canvas session + ExportCoordinator | Start/Cancel/Retry/OpenOutput | 已有 `ExportState/Progress/Error`；需共享canvas projection | Project、ExportPlan构造、codec/provider选择、PyAV |
| Status Bar | document/task/position/zoom摘要 | document/preview/export/notification projection | open task Panel/clear notice | `StatusBarViewModel`（缺口） | 日志解析、错误message语义判断 |
| Dialogs | 当前transaction纯输入/错误摘要 | document/import/recovery command state | Confirm/Cancel +纯值 | typed request/result DTO（缺口） | 部分Project、临时Qt对象进入app |
| Diagnostics | 脱敏runtime与receipt | diagnostics aggregator | Copy/OpenLogFolder | `DiagnosticsSummary`（缺口） | 完整Project、媒体内容、默认完整本地路径 |
| Future Inspector | 未实现 | 未来app selection/property契约 | v0.12无intent | v0.12无DTO | metadata伪效果、直接Core/Qt对象编辑 |

#### 11.1.12 Windows/Linux 与高 DPI 约束

- Windows/Linux 使用同一信息架构、command ID、状态机、错误码和测试；差异只在native file dialog、标准按钮顺序、系统关闭快捷键、打开文件/日志目录和应用数据目录adapter；
- 使用 `QDialogButtonBox` standard roles，让 Windows/Linux 按平台排列按钮；不能用视觉左右位置表达“Save/Discard/Cancel”语义；
- Windows路径、Linux path/case/symlink差异不得进入Core或UI分支；所有path由app/platform port归一化，UI只显示脱敏basename或用户明确请求的完整路径；
- `.movix`文件关联、双击启动、单实例转发不属于v0.12；Open dialog是共同入口；
- 不依赖hover作为唯一操作入口；warning/offline/selection除颜色外还必须有图标、文字或线型；键盘focus indicator在Light/Dark均清晰；
- 使用system font与`QFontMetrics`，不固定文字像素高度；长文件名elide并在tooltip显示，按钮不得因125%/150%/200% scale截断主动作；
- icon使用vector或DPR-aware resource；Qt logical size与device pixel ratio分离，不手工把scene坐标乘DPR；thumbnail request/cache key需区分logical target和effective DPR/revision；
- 100%–200% DPI和系统字体放大时，Preview/Timeline保持主空间，Media/Export内容可滚动；不缩小字体来满足最小窗口；
- 首次实现至少以Light/Dark、1024×680、1440×900、125%/150%/200%DPI、长中英文文件名和键盘导航做offscreen检查；最终仍需Windows和Linux真实窗口smoke。

#### 11.1.13 实现前必须补齐的 app/契约前置

本设计暴露以下真实缺口；这里只记录推荐边界，不在v0.12.1实现：

1. **DocumentSession**：app成为active Project、path、canonical/legacy source、save state、dirty、close gate和worker lifecycle的唯一owner。dirty必须覆盖import/relink等非history Project mutation，不能继续只由Timeline history cursor代表全部document dirty。
2. **原子保存契约**：New/Save/Save As需共同typed request/result/error、sibling temp ownership、serialize+validate+atomic publish、旧文件保护和baseline推进规则。当前直接`Project.save_json(path)`不可作为产品Save。
3. **Batch import transaction**：Qt只提交paths和用户确认的stream indices；app/media完成probe结果投影与全批次原子commit。取消/任一commit失败不得留下部分Assets。
4. **AddAssetToTimelineIntent**：固定Asset/stream IDs、append at Timeline end、完整共同合法presentation range、Track选择、linked/unlinked创建、ID allocation、一次history entry与失败原子性；Qt不计算range或分配ID。
5. **统一SelectionState**：从当前Scene私有selected ID提升为纯session coordination，以支持Media/Timeline互斥选择和未来Inspector；仍不进入Project。
6. **TimelinePlayhead/Zoom ViewModel**：`position`与`video_time`分别投影；pointer映射使用`Time/FrameRate`；zoom重建纯layout而不是任意二维scene scale。
7. **CanvasSessionState**：复用`ExportPresetId`和共同fit/center/black纯语义，Preview与Export共享一个session owner；Qt不复制画布算法。
8. **MediaLibrary/Thumbnail DTO**：Asset/stream/online/thumbnail request/result纯值、bounded worker/cache、generation/revision stale过滤；QImage/QPixmap留在Qt adapter。
9. **Relink/Recovery/Diagnostics契约**：分别在v0.12.4实现前固定严格候选验证、独立snapshot/index、redaction和platform directory ports。
10. **命令可用性模型**：统一`enabled + reason_code + user_text`，让menu、toolbar、shortcut和status bar不产生四套判断。
11. **新工程 edit rate 产品政策**：在 v0.12.2 设计评审中明确固定产品默认值或普通用户可理解的选择流程，并说明其对 Preview/Export CFR 的共同约束；该决定属于 app/产品契约，不得由 Qt 控件、当前媒体或导出 preset 自动猜测。

上述1、2、10、11是v0.12.2实现前置；3–8主要是v0.12.3前置；9是v0.12.4前置。任何实现若要求Qt直接读取/替换Project、计算source/sample/PTS/binding/encoding，必须停止并先补契约。

#### 11.1.14 v0.12.2 可直接采用的验收清单

v0.12.2评审和实现应逐项验收：

1. 实现前的纯设计评审已经明确新工程 edit rate、`DocumentSession`、完整 dirty baseline、原子保存和 command-state 契约；Qt 不拥有这些决定；
2. 存在独立产品application/composition root和`QMainWindow`；`examples/timeline_viewer.py`不再承担产品壳职责；
3. Welcome与Editor是明确页面；无工程时不创建demo，New/Open失败不替换当前页面/Project；
4. Menu、Toolbar、Status Bar与命令identity符合11.1.6；同一QAction被menu/toolbar复用；未实现的后续命令不伪装可用；
5. 默认1440×900、最小1024×680、56/44 vertical split、Media/Preview/Auxiliary边界符合设计；restore会clamp off-screen/非法sizes；
6. Preview和Timeline不能被关闭/拖出；Media仅显式折叠；Export Panel按需占用固定右侧辅助区，关闭Panel不取消job；
7. 当前Timeline move/trim/split/delete/undo/redo和A/V Preview接入产品壳，拒绝/ERROR不再只写stderr；
8. Export继续显式preset/provider、单job、覆盖确认、progress/cancel/retry/open-output；编辑中的新变化不改变active job snapshot；
9. `DocumentSession`统一new/open/recent/save/save-as/close/dirty；`.movix`默认，legacy打开不自动改写，clean普通Save为无副作用`document_clean`，dirty普通Save转Save As；
10. New/Save/Save As使用原子保存；成功才推进baseline，失败保持Project/history/dirty/path/旧文件；
11. dirty Close/New/Open/Exit共用Save/Discard/Cancel；Save失败不关闭；active export时New/Open/Close统一返回`export_active`且不等待、不取消，只有Exit提供返回编辑或非阻塞WAIT/CANCEL gate；
12. Text input focus下Delete/Space/Left/Right/Home/Ctrl+Z不触发Timeline/Playback；Timeline focus和disabled reason有自动测试；
13. Light/Dark来自集中semantic tokens；切换不改变Project canonical JSON、history cursor、dirty、preview position或export state；现有Scene/Preview硬编码色不继续扩散；
14. 普通信息、Panel error、global non-modal strip、modal和Diagnostics边界按11.1.10实现；结构化code驱动恢复建议，不解析英文message；
15. 所有platform adapter、worker和timer在关闭后释放；rapid open/close/save/play/export不出现thread destroyed、traceback或退出挂起；
16. Windows/Linux Qt offscreen测试准确报告skip；真实窗口人工检查窗口最小尺寸、splitter、菜单、focus、Light/Dark和高DPI；
17. v0.12.2只实现其授权范围，不提前实现relink/recovery/thumbnail/canvas算法，不引入installer、依赖升级或正式provider。

自动测试不能代替真实视觉确认。v0.12.2完成时仍须按仓库UI规则提供Windows手动命令和清单；Linux真实smoke属于v0.12最终门槛，但shell阶段应尽早执行一次。

#### 11.1.15 已确认决策、未决问题、后置人工验收与停止条件

用户已于 2026-07-17 明确接受：

- 当前首版信息架构、默认布局与比例；真实窗口 smoke 只可微调比例，不得改变信息架构；
- New Project 先选择 `.movix` 路径，以原子创建和恢复语义优先；
- legacy 工程clean普通Save返回`document_clean`，dirty普通Save强制转Save As，不静默覆盖或迁移原文件；
- v0.12 不建设 source monitor，Asset selection 不改变 Timeline program preview；
- Add to Timeline 使用用户确认 stream 的完整共同合法 range、append 到 Timeline 末尾，并作为一次可 undo 的 linked pair history 动作；
- canvas 每个 Project session 初值为 None，必须显式选择且不进入 Project JSON；
- 本节其余菜单、状态、焦点、反馈和任务边界可作为后续设计评审基线。

唯一尚未确定的 v0.12.2 产品决策是**新工程 edit rate**。`25/1` 只是当前示例/bootstrap 默认，不是已确认的产品默认。v0.12.2 设计评审必须明确固定默认值或选择流程，并同步 Preview/Export CFR 约束；Qt 实现不得顺手选定。

以下内容依赖真实 Widget 和主题实现，只能在 v0.12.2 实现后人工验收，不是授权实现前的条件：

- Light/Dark 视觉层级、实际文字长度、图标辨识、warning/offline/selection 的非颜色表达和 125%–200% DPI；
- Welcome、空工程、dirty close、save failed 等 v0.12.2 已实现状态的真实窗口操作手感；recovery/offline 的完整手感分别留到其实现子阶段。

已知风险：

- 当前editing dirty只覆盖history cursor，无法覆盖import/relink等Project mutation；DocumentSession契约未形成前不得实现产品lifecycle；
- 当前没有batch import/Add history能力；若实现只能partial import或由Qt分配ID/时间，v0.12.3必须停止；
- Preview与Export共享canvas语义尚无长期DTO；两边各写一套fit算法时停止验收；
- 当前`QGraphicsView.scale()`是二维view transform，不等于产品级horizontal Timeline zoom；若导致轨高/文字/点击映射随缩放失真，必须改为纯layout scale；
- 当前export close协作等待第三方调用，没有强杀保证；真实窗口若出现长期退出挂起，不得以“已请求取消”通过验收；
- Linux native dialog、字体和音频/Qt行为尚无本阶段真实窗口证据，Windows视觉通过不能代替Linux；
- 两份 export 契约中过期的正式 build/installer/SBOM 阶段归属已在 v0.12.2 设计评审中同步到“用户决定正式发布时的独立阶段”；这不批准当前 wheel、`libx264` 或 `h264_mf` 正式分发，也不改变既有 export 行为契约。

停止条件：

1. 用户未另行明确授权v0.12.2代码实现时，不开始Qt shell实现；
2. v0.12.2 若无法先固定上述契约，不以 Qt 临时字段绕过；
3. 任何失败/取消会破坏Project/history/dirty/旧文件/recovery/成功output时立即停止；
4. 需要QDock任意布局、多工程tab、source monitor、专业frame-rate/codec面板才能继续时，回流产品边界而非扩张；
5. 需要修改Project JSON保存playhead/selection/canvas/theme/window/recent/export状态时，必须另行长期契约评审；
6. 需要新依赖、QML、插件/效果伪接口、正式provider或installer时，超出v0.12.1授权并停止。

#### 11.1.16 v0.12.1 结论

本节已经固定主窗口、默认布局、尺寸/缩放/折叠、区域职责、菜单/Toolbar/快捷键、主链路、状态/恢复、焦点/选择、反馈层级、长任务、状态所有权、跨平台/DPI和v0.12.2验收条件。

v0.12.1 已完成并经用户审阅接受，满足进入 v0.12.2 纯设计评审的条件。Light/Dark、DPI 和真实窗口手感属于实现后的人工验收，不阻塞设计授权；后续Batch A至D2b2d3已按各自受限范围获得单独授权并实施。D2已完成；v0.12.2其余实现仍须继续按批次授权。

### 11.2 v0.12.2 产品外壳、主题与工程生命周期

当前状态：实现前设计已于2026-07-17经用户审阅通过，Document lifecycle与command-state见`../app/DOCUMENT_LIFECYCLE_V0_1.md`，Command Router契约见`../app/COMMAND_ROUTING_V0_1.md`；新工程固定`30/1`已确认。Batch A至D2b2d3既有范围保持，D2及23项Router公共提交已完成；E1a 已完成 Session Runtime Owner Handoff 的受限方案 A 契约锁定，E1b已完成受限 private provider/runtime bundle、fresh READY handoff、一次性 preview binding seam 与纯 Python/Router 回归；E2a已完成既有TimelineScene/TimelineView的primary Clip selection与drag-active只读观察信号，E2b1已完成私有Qt interaction adapter，E2b2a已完成私有QAction registry、reason中文投影和revision防陈旧规则，E2b2b已完成私有单次dispatch bridge，E2b2c1已完成fake/private typed dialog、modal与fresh reinvoke transaction foundation，E2b2c2已完成native Qt typed dialog、路径规范化、独立overwrite确认边界与focus恢复，E2b2d1已完成私有单timer Router token continuation driver，E2b2d2b已完成私有shell effect driver/port foundation及39项PySide6 offscreen测试，E2b2d2c3c1已完成私有semantic theme契约设计，E2b2d2c3c2已完成private owner、palette/QSS/Timeline/Preview token接线与rollback实现，E2b2d2c3d1已完成私有Menu/Toolbar Command Surface。E2b其余产品composition接线、完整result driver其余分支、native shell effects、disabled shortcut反馈、QMainWindow/closeEvent、composition root、完整DocumentSession和v0.12.2仍未完成；当前没有真实product composition或正式产品入口，不创建或要求运行临时人工harness，菜单、工具栏与快捷键人工产品验收延期至首次真实产品入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险，后续必须返回战略总对话重新拆分和授权。

#### 11.2.1 实现前设计评审结论

DocumentSession 推荐边界固定为：

- app 同时最多拥有一个 active document；状态为 `NO_DOCUMENT / OPENING / READY / SAVING / CLOSING / CLOSED`；
- New/Open 候选完整构造、迁移、校验成功前保留旧 active session；失败回原稳定状态并只更新结构化 error；
- 每次成功激活使用新的 opaque `session_id`，document I/O 使用唯一 `operation_id`；`DocumentState.state_revision`只属于DocumentSession实际拥有的lifecycle projection，stale worker结果按既有session/operation规则丢弃；command projection另由单一`CommandStateCoordinator`拥有独立单调`command_revision`；
- active Project、main Timeline ID、path、source kind、完整saved baseline、dirty和child coordinator生命周期由DocumentSession拥有；Qt只消费纯state/ViewModel；
- canonical `.movix`、legacy v0.1/`.movix.json`和recovered来源显式区分；所有clean source普通Save均返回`document_clean`，dirty legacy/recovered普通Save强制路由Save As；
- `ProjectStoragePort`及直接storage/bootstrap调用边界继续使用`ProjectStorageError`；DocumentSession四个storage入口最终只向调用方抛映射后的`DocumentSessionError`，完整15项同名同值映射、字段保真与`raise ... from ...`异常链由app契约第12节拥有，不建立generic业务异常基类；
- editing history只保存Timeline领域命令；preview/export分别保持既有唯一状态真相，不进入Project或DocumentState payload。

完整dirty固定为：

```text
current = Project.validate()
          -> Project.to_dict()
          -> recursively key-sorted normalized UTF-8 JSON bytes

is_dirty = saved_baseline is None
           or current.normalized_bytes != saved_baseline.normalized_bytes
```

- normalized snapshot另带SHA-256作快速比较和诊断，但相同hash仍比较bytes；
- `EditHistory.saved_cursor`只作局部优化，不是document truth；
- Timeline edit/undo/redo、import、Add和relink后都重建snapshot；
- canonical/legacy打开后clean，recovery激活后baseline为空且dirty；
- Save/Save As只有verified atomic publication成功后才更新baseline；失败/取消不清dirty；
- theme、playhead、selection、canvas、window、preview与export state不改变Project snapshot。

原子保存与工程切换固定为：

1. Project完整validate并生成pretty writer bytes与normalized snapshot；
2. 内存round-trip重新构造/验证并比较snapshot；
3. 在目标同目录exclusive创建带operation identity的sibling temp；
4. 完整write/flush/file fsync/close；
5. 从temp重新读取、验证并比较snapshot；
6. 以明确replace/no-clobber intent调用平台publication adapter；
7. helper返回后不做会把已提交成功反报为失败的目标I/O；
8. app只接受匹配session/operation的receipt，再更新path/source/baseline。

New首次publication成功后才激活clean Project；Open先完整读取schema、迁移、校验和main Timeline，再替换active session，offline不阻止打开。Save As失败保持旧path/source/Project/history/baseline/dirty；dirty Close/Exit固定为Save/Discard/Cancel。Batch C1完成Close snapshot/dirty gate；Batch C2a令Close Project在active export时只返回`export_active`，不等待、不取消，并在进入CLOSING后严格执行`export -> preview -> editing/document release`。child `close()`只有正常返回才表示完整关闭，抛出异常时保持CLOSING；具体coordinator必须支持retry-safe continuation，`AVPreviewCoordinator`在partial close期间封锁新transport操作、记录剩余资源步骤且只在全部完成后投影CLOSED。Batch C2b令Exit在snapshot前要求active export的显式WAIT/CANCEL；dirty gate通过前不调用cancel。WAIT不cancel，CANCEL正常返回只表示intent被接受，两者都不调用`wait_for_terminal()`，而是在`has_active_job`为true时立即返回CLOSING，供未来Qt/controller再次调用`continue_exit_application()`；terminal前不得`export.close()`或释放document。pending显式冻结Close的NO_DOCUMENT或Exit的CLOSED目的地，两个continuation不能交叉。`CLOSED`不可逆，全部document intent在I/O/identity/history/child effect前拒绝。Batch C2c1令New/Open在initial export active时于snapshot/dirty/identity/I/O前返回`export_active`；terminal后接受真实snapshot与dirty gate，完整准备candidate，并在pending安装后再次查询export。竞态active时保持OPENING、非阻塞返回`document_child_close_pending`，不cancel、不wait、不关闭child；terminal后严格执行`export.close() -> preview.close() ->`纯内存activation。New publication已接受但child失败时保留目标且不重复publish；Open continuation不重新load。Close/Exit/Switch continuation purpose彼此隔离。Batch C2c2进一步用Event门控真实`ExportCoordinator`验证New/Open初始gate和candidate后二次竞态，用真实`AVPreviewCoordinator`验证decoder/device partial-close只续接剩余资源，并补齐已附加child时四类receipt端口违约；测试线程使用有限timeout收尾，app仍不调用`wait_for_terminal()`。`has_active_job`查询与随后跨对象close不是原子事务，双重查询只缩小竞态窗口，后续command-state/composition root仍必须在OPENING后禁止新export start。Save/Save As成功后由调用方第二次调用相应Close/Exit，Cancel或返回编辑不调用app。atomic publication不扩大为全平台断电持久性，Windows/Linux差异只留storage adapter。

Batch D1a已把command-state锁定为批量不可变projection，D1b已按该契约完成Python实现：单条`CommandState`只携带稳定`command_id`、`enabled`、结构化`reason_code`、D1固定为None的`user_text`、`visible`和可选`checked`；批量`CommandStateSnapshot`集中携带`session_id + document_revision + command_revision`及28条规范有序唯一state。`document_revision`逐次复制`DocumentState.state_revision`，独立`command_revision`由一个应用生命周期内唯一coordinator按门禁、结果或执行target语义key单调推进；Project revision、normalized preview execution mode、requested playing、Split合法性及export active/retry/output target变化进入key，document last error、normalized READY组内transport phase、preview generation/buffer和export progress等不进入。menu/toolbar/shortcut/status bar后续共用同一snapshot；Qt只提交获准的纯focus/modal/drag/minimal selection与Panel/theme checked observation。E2b2d2c3e1已锁定Canvas控件只发送横/竖语义intent，未来private app-owned Canvas session精确匹配active document时才投影既有bool gate；D1b继续只消费该bool，不新增Canvas identity、revision或payload字段。D2执行前再核对session/command revision和全部真实owner；旧projection返回`command_state_stale`且无副作用。后续未实现功能在production UI隐藏，不用永久disabled占位。准确API、reason precedence、状态矩阵与D1/D2/E边界见app契约第10节；D1全阶段已经完成。

新工程 edit rate 已确认固定为`FrameRate(30, 1)`：

- 不在New时要求普通用户理解23.976/25/29.97/30；
- 不根据首个媒体、metadata、系统地区、canvas或export preset猜测；
- 已有工程保留Project JSON中的edit rate；
- 新工程的Timeline frame grid、`video_time`和Export CFR共同使用30/1；
- v0.12.3 Add to Timeline对已知CFR必须复用Core兼容性规则：25、24、`24000/1001`、`30000/1001`、50和`60000/1001`等与30/1不兼容的rate显式使用`ConformPolicy.NEAREST_FRAME`，60/30等兼容整数倍率沿用`NONE`；
- VFR/unknown使用`NONE`并继续按raw PTS zero-order hold；该影响回写不授权v0.12.2实现import或conform；
- v0.12不允许创建后修改edit rate。

取舍、逐cadence后果和既有Core conform影响见app契约第11节。Batch B1只在DocumentSession New中落实30/1；bootstrap的`25/1`默认保持不变，Qt产品壳、import或conform仍未实现。

#### 11.2.2 经授权后的实现范围

前置门槛中，v0.12.1设计审阅、app长期契约审阅和新工程edit rate产品决定均已满足；Batch A至D2b2d3既有实现保持，D2、E1b、E2a、E2b1、E2b2a、E2b2b、E2b2c1、E2b2c2、E2b2d1与E2b2d2b已完成。E1a 的受限方案 A 已落实为 E1b private runtime handoff；E2b1只落实私有Qt interaction observation adapter，E2b2a只落实私有QAction registry/reason投影，E2b2b只落实私有单次dispatch与result snapshot刷新，E2b2c1只落实fake/private typed dialog、modal与无token reinvoke transaction foundation，E2b2c2只落实native Qt typed dialog纯值映射、路径规范化、独立overwrite确认边界与focus恢复，E2b2d1只落实三类document token的私有单timer continuation driver，E2b2d2b只落实fake/private typed shell effect driver/port foundation与39项offscreen测试；它们都不是完整result driver、composition root或产品窗口。E2b2d2c1只完成其后续native shell/owner/terminal-close契约设计，不构成Python实现授权。Qt产品壳和本节其余范围仍须继续按批次明确授权，v0.12.2整体仍未完成。

范围：

- 应用入口与 composition root；
- QMainWindow、菜单、工具栏、素材/预览/Timeline/状态栏骨架；
- Light/Dark 语义 Theme token；
- `.movix` 新建、打开、最近、保存、另存为；
- 原子保存和 dirty close；
- 产品化错误呈现。

本子阶段不实现 relink/recovery、缩略图或特效。

实现还必须满足app契约第13节自动场景和第15节停止条件。Light/Dark、DPI、窗口比例和真实操作手感只在代码完成后人工验收，不是实现授权前的设计阻塞项。

#### 11.2.3 Batch D2 command router拆分

Batch D2a已经通过文档锁定router边界，准确签名、不变量、28条route、result/error、两阶段dialog、pending continuation和测试矩阵以独立[Command Routing v0.1](../app/COMMAND_ROUTING_V0_1.md)契约为准。D2b2d3完成最终审计后，23项Router API已一次性公开并登记到API地图，`movix.app.__all__`由82项更新为105个唯一名称。

D2b1已经完成；D2b2的检查点只控制实施长度、不改变最终行为，原D2b2b进一步拆为D2b2b1、D2b2b2、D2b2b3，D2b2b2再拆为D2b2b2a与D2b2b2b：

1. **D2b1 internal router foundation（已完成）**：`command_router.py`已经实现22个owner-module-only计划enum、payload/result DTO与Protocol，以及私有不可变28条route classification、无状态dispatch/continuation gate、合法cancel映射、New Project名称规范化和结构化result kernel；定向365 passed、全量1419 passed且0 skipped。未执行真实Document/editing/preview/export mutation，未创建`CommandRouter`，未修改82项`movix.app.__all__`或API地图；
2. **D2b2a fresh context与snapshot runtime（已完成）**：owner module内建立只支持构造与`snapshot()`的非公开`CommandRouter`，每次fresh resolve、复核owner identity、组装最小preview/export observation并调用注入的唯一`CommandStateCoordinator.project()`；定向395 passed、全量1449 passed且0 skipped；
3. **D2b2b1 dispatch gate与纯shell effects（已完成）**：实现参数类型检查、Snapshot A/B两次fresh gate和`view.media_panel`、`view.theme_light`、`view.theme_dark`、`export.open_panel`、`help.about`五条纯shell effect；合法cancel及其他early gate只resolve一次，成功effect使用B context/B Snapshot且恰好resolve两次；尚未授权route在owner调用前由内部检查点保护，该保护不是公共行为。新增16个测试函数、30个收集用例；定向425 passed、全量1479 passed且0 skipped；
4. **D2b2b2a editing routes（已完成）**：四条route调用projection B的真实`TimelineEditCoordinator`，Delete/Split重新读取B selection、Core item/link和preview `video_time`；handler成功或Core/Editing结构化失败后第三次fresh project得到Snapshot C。新增14个测试函数、28个收集用例，定向453 passed；最终全量基线见`PROJECT_CONTEXT.md`；
5. **D2b2b2b preview routes（已完成，D2b2b2整体完成）**：三条route只调用projection B的`AVPreviewCoordinator`；toggle以B `requested_playing`选择play/pause，begin调用`seek(Time.zero())`，retry沿用ERROR gate，成功和合法`PlaybackError`后均fresh project得到Snapshot C。新增11个测试函数、21个收集用例，定向474 passed、全量1528 passed且0 skipped；
6. **D2b2b3 remaining export routes（已完成，D2b2b整体完成）**：四条route只使用projection B的fresh session-bound `CommandExportPort`及B observation；Start dialog/Open Output effect返回B且不生成C，Start/Cancel/Retry成功提交返回无token的`PENDING/EXPORT_JOB + Snapshot C`，export owner error字段原样保留并返回C，port返回违约与未知异常不伪造结果。新增14个测试函数、22个收集用例，定向496 passed、全量1550 passed且0 skipped；
7. **D2b2c0a DocumentSession storage异常出口契约（已完成，仅文档）**：确认当前四入口恢复状态后重新抛出`ProjectStorageError`，与Router假定的`DocumentSessionError`边界冲突；已在Document Lifecycle第12节锁定完整15项映射、包装字段、异常链、状态原子性和owner边界，没有修改Python、测试、公共导出或Router；
8. **D2b2c0b DocumentSession storage异常出口实现（已完成）**：扩展`DocumentSessionErrorCode`并一次性迁移New/Open/Save/Save As四入口，更新`tests/app/test_document_session.py`；project storage、adapter、fake及bootstrap直接调用测试继续使用`ProjectStorageError`，82项公共导出不变；
9. **D2b2c1a Save/Save As document routes（已完成）**：两条route只使用projection B的fresh DocumentSession/DocumentState；dialog与revision重请求返回B，成功和`DocumentSessionError -> document owner error`返回C，未知异常、owner返回违约与post-projection失败原样传播。新增13个测试函数、18个Save/Save As收集用例；checkpoint由六条缩为四条后定向净增16至512 passed，全量1569 passed且0 skipped；
10. **D2b2c1b1 New/Open dispatch、dirty子流程与DOCUMENT_SWITCH token安装（已完成）**：New/Open None请求B target/path dialog，typed payload只使用B owner；fresh dirty按revision执行Discard、canonical Save或LEGACY/RECOVERED Save As，保存成功返回无token的`REINVOKE_COMMAND + C`且不在同次继续父命令。terminal成功返回`EXECUTED + C`；真实OPENING或`CHILD_CLOSE_PENDING + C OPENING`安装绑定exact CommandId、初始session、operation与purpose的私有不可变token record。同operation最多一个live token，Router生命周期内不复用已用token。新增20个测试函数、44个收集用例；checkpoint由四条缩为Close/Exit两条后定向净增42至554 passed，全量1611 passed且0 skipped；
11. **D2b2c1b2 continue_pending与token生命周期（已完成，D2b2c1b整体完成）**：直接复用D2b2c1b1的私有record、registry与used-token集合，实现`continue_pending()`、fresh `continue_document_switch()`调用、unknown/stale/cross-purpose拒绝、retry保留同一token及READY terminal消费/清理；没有重建另一套registry。新增15个测试函数、29个收集用例；Command Router定向583 passed，全量1640 passed且0 skipped；
12. **D2b2d1 Close route与CLOSE_PROJECT continuation（已完成）**：实现clean/dirty Close、Save/Save As/Discard、Snapshot C、DocumentSessionError映射、CLOSING pending与CLOSE_PROJECT correlation/retry/NO_DOCUMENT消费；私有record只做DOCUMENT_SWITCH/CLOSE_PROJECT最小泛化并复用唯一registry/used-token集合。新增46个Close收集用例后定向629 passed、全量1686 passed且0 skipped，公共入口保持82项；
13. **D2b2d2a application.exit普通dispatch（已完成）**：实现fresh active export job identity复核、dirty Save/Discard/Save As、准确`ExitApplicationRequest`、Snapshot C、直接CLOSED `CLOSE_APPLICATION` effect，以及CLOSING/child pending的EXIT_APPLICATION token安装。既有私有record/helper/registry最小扩展到三类purpose；合法Exit token只到无副作用内部continuation checkpoint。application.exit普通route checkpoint已移除，公共入口保持82项。净增46个Router收集用例后定向675 passed、DocumentSession + CommandState组合289 passed、全量1732 passed且0 skipped，真实退出码均为0。
14. **D2b2d2b EXIT_APPLICATION continuation（已完成）**：复用既有document continuation record/registry/used-token与Snapshot A gate/correlation helper，只调用fresh `continue_exit_application()`。active export、正常CLOSING和`CHILD_CLOSE_PENDING`均复用原token；CLOSED在owner返回类型、Snapshot C一致性、terminal状态与Snapshot A correlation全部合法后才消费live record并返回typed `CLOSE_APPLICATION` effect。非法状态、correlation破坏、未知异常和post-projection失败均不提前消费；内部checkpoint已移除。净增18个Router收集用例后定向693 passed、DocumentSession + CommandState组合289 passed、全量1750 passed且0 skipped，真实退出码均为0。
15. **D2b2d3（已完成；D2b2d、完整D2b2c、D2b2与D2整体完成）**：完整审计确认28条route、三类document continuation、fresh A/B/C gate、owner/error/pending和依赖边界均符合Contract，Router内部checkpoint为0；23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称，公共导入/identity、API地图与状态文档均已同步。没有修改Router运行行为。

拆分不是功能扩张。`CommandRouteContext`持有具体Document/editing/preview owner，完整dispatch要求真实handler与post-handler Snapshot；D2b2d3完成后`CommandRouter`已成为纯Python公共执行入口。D2不实现Qt或CanvasSessionState；产品composition、私有export adapter、QAction/dialog/Panel/theme/About/Open Output/Close Application实际行为和真实窗口验收仍属于E。

#### 11.2.4 E阶段：Session Runtime Owner Handoff（E0/E0b复核；E1a/E1b完成）

E0/E0b完成只读复核：New/Open 直接 terminal 会在 Router 返回前形成 Snapshot C；更一般地，private context provider 任一 resolve 首次观察到没有对应 bundle 的 fresh READY session 时都必须立即提供最小 `TimelineEditCoordinator`，该观察可来自普通 snapshot、Snapshot A 或 Snapshot C。E1a 已将下列**受限方案 A**写入 app 长期契约；E1b 已完成其 private Python 实现与回归，不新增运行时公开 API，也不表示 E、v0.12.2 或 v0.12 已完成。

- private provider 在任一 resolve 首次观察到没有对应 bundle 的 fresh READY document 时，按 `DocumentSession.session_id` 一次性惰性创建并缓存最小 `TimelineEditCoordinator`；同一 session identity 稳定；
- provider bundle 只是当前 session 的精确 runtime 引用/外键 identity 集合，不是 DocumentSession 之外的 document truth；
- resolve 只读 DocumentSession 的 fresh state/Project/editing session 与纯 interaction，校验 identity、进行一次纯内存 memoization 并返回新的 immutable `CommandRouteContext`；
- resolve 不触发 Qt/PyAV、decoder/device/worker/timer/export backend、文件 I/O、Project/history/document mutation、child attach 或任何资源 close；
- 真实 preview/export 只在 Router 返回后由 composition staged 创建、identity 预校验和 attach；一次性私有 preview binding 只允许 None 到同 Project/Timeline preview，同一对象幂等，禁止替换/解绑/identity 错配；
- OPENING/SAVING/CLOSING 保留既有 bundle，DocumentSession 仍是 attached child close authority；同一 session SAVING 时 coordinator、preview/export 引用完全稳定，Save/Save As 不得创建、替换、绑定/解绑或丢弃 bundle，回 READY 后继续复用；NO_DOCUMENT/CLOSED 后 provider 才只丢引用并返回三个 None owner；attach revision 只由下一次自然 Router snapshot 吸收。

E1b 已完成 private context provider/runtime bundle、任一 fresh READY resolve（普通 snapshot、Snapshot A 或 Snapshot C）的受限惰性物化、同 session coordinator identity、私有一次性 preview binding seam、纯 Python 测试以及 public API/禁止依赖回归。E1b 没有实现 Qt、真实 preview/export factory、private `CommandExportPort` adapter、QAction/dialog/result driver、composition root、QMainWindow、CanvasSessionState 或 continuation timer。

E1b 自动测试已验证普通 `router.snapshot()` 首次 READY 物化、Snapshot A/直接 terminal Snapshot C、DOCUMENT_SWITCH terminal、Close/Exit terminal 的 bundle时序与owner identity；同session memoization、新session替换、SAVING中coordinator/preview/export identity稳定、保存回READY复用与partial-close保留；staged failure、stale attach、binding违约与清理边界；以及`movix.app.__all__`仍为105项唯一、公共签名不变、app不新增Qt/PySide6/PyAV/具体export依赖。该检查点当时保留的Qt continuation timer已由E2b2d1在第11.2.11节独立完成；E2b2d2c3e1随后完成最小Canvas / Export composition boundary设计，E2b2d2c3e2a/e2b已按第11.2.13g完成Canvas state与private adapter/runtime binding两个foundation批次，Panel迁移和composition仍须返回战略总对话重新拆分和授权。

#### 11.2.5 E2a：Timeline Interaction Observation Signals（已完成）

E2a只在既有`TimelineScene`与`TimelineView`增加后续Qt interaction adapter可订阅的只读观察信号，不建立`CommandInteractionContext` provider，不接入`CommandRouter`或`QAction`。

- `TimelineScene.selected_clip_id_changed`与`TimelineView.selected_clip_id_changed`只发送primary Clip的`EntityId`字符串或`None`；`TimelineScene.selected_clip_id`仍是唯一primary truth。linked A/V pair可以共同高亮，但点击另一成员即使高亮集合不变也必须发送新的primary ID，且不发送partner或完整selection；
- `TimelineScene.drag_active_changed`与`TimelineView.drag_active_changed`只发送严格`bool`。有效Clip press建立拖拽时发送`True`；release、取消selection或ViewModel重建清理拖拽时发送`False`；release必须先完成`False`观察，再发送既有move/trim intent；
- 两类信号只在对应状态实际变化时发送。selection观察前primary property和linked visual feedback已经提交；清除同时存在的drag/selection时固定先发drag `False`，再发selection `None`；
- `TimelineView`仅一次性逐次转发Scene的纯payload，不重新查询Project、Core link、ViewModel或`QGraphicsItem`，也不保存第二套selection/drag状态。

E2a没有实现focus/modal/Panel/theme观察、统一selection业务模型、完整E2b Qt interaction adapter、QAction/dialog/result driver、产品窗口、Canvas/Export接线或Qt continuation timer。该检查点当时保留的continuation timer已由E2b2d1在第11.2.11节独立完成；后续E2b2d2c3e1只锁定最小Canvas / Export composition boundary，不追溯改变E2a实现范围，E、v0.12.2和v0.12仍未完成。

#### 11.2.6 E2b1：Qt Command Interaction Adapter（已完成，私有实现）

E2b1在`src/movix/ui/qt/command_interaction.py`实现私有`_QtCommandInteractionAdapter`，不新增`movix.ui.qt`或`movix.app`公开名称。它订阅E2a的`TimelineView.selected_clip_id_changed`和`drag_active_changed`，并观察`QApplication.focusChanged`；构造时吸收已有primary selection/drag，之后只保存primary ID、严格bool drag和各自session correlation，不读取Project、Timeline、DocumentState、history、preview/export、ViewModel或`QGraphicsItem`。

每次`adapter.snapshot()`都重新读取当前active Project session ID、modal、media/export Panel、theme和app-owned canvas provider，并新建纯`CommandInteractionContext`。active session不匹配、None或已经失效的旧identity不会重新暴露旧selection/drag；OPENING/SAVING/CLOSING只要仍保留同一active session即可继续投影。Timeline root默认注册，Preview/Media/额外Timeline root按最接近focus widget分类；文本输入优先，menu/toolbar与菜单期间临时无focus保留此前content scope。无payload私有`observation_changed`仅在selection、drag或有效focus scope改变时发送；`close()`幂等断开Timeline和QApplication信号。

E2b1不接入`CommandRouter`、QAction/shortcut、dialog、shell effect、composition root、CanvasSessionState、真实preview/export或产品窗口，也没有timer、thread、PyAV或Core依赖。自动回归覆盖fresh DTO/provider、session stale隔离、focus/root/text/chrome分类、close、私有API数量与`_CommandContextProvider` callback集成；真实产品窗口的完整focus/command链仍未验证。

#### 11.2.7 E2b2a：QAction Registry、reason本地化与snapshot投影（已完成，私有实现）

E2b2a在`src/movix/ui/qt/command_actions.py`实现私有`_QtCommandActionRegistry`，不新增`movix.ui.qt`或`movix.app`公开名称。每个registry生命周期只创建下表22个最终Router route的一个`QAction`；`action_for(CommandId)`是唯一确定查找，menu、toolbar及未来shortcut wiring必须复用返回的同一对象。QAction由registry拥有（registry可有明确QObject parent）；本批不创建菜单、工具栏、`QMainWindow`或任何平行`QShortcut`。

| CommandId | QAction text | shortcut |
| --- | --- | --- |
| `document.new` | 新建工程… | Ctrl+N |
| `document.open` | 打开工程… | Ctrl+O |
| `document.close` | 关闭工程 | Ctrl+W |
| `document.save` | 保存 | Ctrl+S |
| `document.save_as` | 另存为… | Ctrl+Shift+S |
| `application.exit` | 退出 | 无；不注册 Alt+F4 |
| `edit.undo` | 撤销 | Ctrl+Z |
| `edit.redo` | 重做 | Ctrl+Shift+Z；Ctrl+Y alias |
| `edit.split` | 在播放头处分割 | Ctrl+B |
| `edit.delete` | 删除所选片段 | Delete |
| `view.media_panel` | 素材面板 | 无 |
| `view.theme_light` | 浅色 | 无 |
| `view.theme_dark` | 深色 | 无 |
| `playback.toggle` | 播放/暂停 | Space |
| `playback.begin` | 回到开头 | Home |
| `playback.retry` | 重试预览 | 无 |
| `export.open_panel` | 导出 MP4… | Ctrl+E |
| `export.start` | 开始导出 | 无 |
| `export.cancel` | 取消导出 | 无 |
| `export.retry` | 重试导出 | 无 |
| `export.open_output` | 打开输出文件 | 无 |
| `help.about` | 关于 Movix | 无 |

`document.open_recent`、三个`view.timeline_zoom_*`和两个`playback.*_frame`当前没有产品QAction；Import、Preferences、Diagnostics、Relink及所有未来能力也没有disabled占位。只有Media Panel、Light、Dark、Play/Pause和Export Panel为checkable，且checked只来自`CommandStateSnapshot`。registry在修改任何action前验证完整snapshot并计算presentation；它按`command_revision`拒绝旧投影、同revision幂等、同revision不同投影fail-fast。完整reason中文表、空白`user_text`回退、tooltip/status tip一致性和Qt空tooltip回退说明见Document Lifecycle §10.4.1，详细revision规则见§10.8.1。

action触发时只发送一次纯`CommandId`，不构造invocation、不调用Router/owner、不打开dialog或执行effect；checkable action会在发信号前恢复最近snapshot的checked。registry关闭时幂等断开内部trigger连接。定向offscreen测试覆盖22/6集合、identity、label/shortcut、reuse、checked恢复、reason、hidden shortcut、revision、失败原子性、lifecycle、私有API数量和禁止依赖；PySide6实际执行。disabled shortcut尝试后的状态栏反馈、完整result driver、menu/toolbar和完整产品shortcut体验仍未实现。

#### 11.2.8 E2b2b：私有 QAction → CommandRouter 单次 dispatch bridge（已完成，私有实现）

E2b2b在`src/movix/ui/qt/command_dispatch.py`实现私有`_QtCommandDispatchBridge`，不新增`movix.ui.qt`或`movix.app`公开名称。它复用既有长期Router与既有QAction registry：QAction触发后进入一次普通Router dispatch，并在返回后刷新result snapshot。

#### 11.2.9 E2b2c1：Typed Dialog + REINVOKE Transaction Driver Foundation（已完成，私有实现）

E2b2c1在`src/movix/ui/qt/command_result_driver.py`实现私有`_QtCommandModalState`、窄typed dialog port与`_QtCommandResultDriver`，不新增`movix.ui.qt`或`movix.app`公开名称。driver通过queued Qt连接消费bridge的typed result：六类`DIALOG_REQUIRED`准确路由至含义明确的fake/private port方法，target与replace确认是两个独立modal；每次port调用均按`modal=True -> fresh bridge.refresh() -> call -> modal=False -> fresh bridge.refresh()`运行。target/path、dirty action、Save As source revision和Exit export job pair只按当前request组装既有Router DTO；所有dialog取消提交`CommandDialogCancelledPayload`。

New/Open/Close/Exit的dirty Save或Save As成功产生无token`REINVOKE_COMMAND`时，driver只经bridge创建新的普通invocation：New/Open保留已确认target/path但清除dirty pair，Close使用`None`，Exit使用`None`并清除旧dirty/export pair。effect、DOCUMENT_SWITCH/CLOSE_PROJECT/EXIT_APPLICATION、EXPORT_JOB及所有terminal/error result不解释、不执行，清理transaction后原样下游转发。transaction不保存snapshot、revision、document/Core/owner/token/QWidget；fake/private paths与PySide6 offscreen已验证。

本检查点不实现native `QFileDialog`/`QMessageBox` adapter、focus恢复、完整result driver、Router token continuation driver、shell effects、disabled shortcut反馈、menu/toolbar、composition root或产品窗口；E、v0.12.2和v0.12仍未完成。

#### 11.2.10 E2b2c2：Native Qt Typed Command Dialog Adapter（已完成，私有实现）

E2b2c2在`src/movix/ui/qt/command_dialogs.py`实现私有`_QtNativeCommandDialogPort`，不新增`movix.ui.qt`或`movix.app`公开名称。它用`QFileDialog`实现New/Open/Save As/Export纯路径选择，用`QMessageBox`实现两类overwrite、dirty Save/Discard/Cancel和active-export WAIT/CANCEL/返回编辑；Project目标复用公开`SaveAsProjectRequest`的无I/O`.movix`规范化，Export目标只做局部纯`.mp4`规范化。三个save dialog均关闭内置overwrite确认，第二个明确确认继续由driver在目标存在时发起；adapter本身不检查目标存在性、不创建payload/invocation、不调用bridge/Router、不保存transaction或owner truth。每个调用结束后只在原widget仍有效、可见、enabled且允许focus时尽力恢复focus。PySide6 offscreen测试已覆盖native mapping、路径、独立overwrite、focus和一次真实`_QtCommandResultDriver`集成。

本检查点不实现产品composition接线、真实窗口native dialog人工验收、完整result driver、Router token continuation driver、shell effects、disabled shortcut反馈、menu/toolbar、QMainWindow/closeEvent、composition root或产品窗口；E、v0.12.2和v0.12仍未完成。

#### 11.2.11 E2b2d1：Qt Router Token Continuation Driver（已完成，私有实现）

E2b2d1在`src/movix/ui/qt/command_continuation.py`实现私有`_QtCommandContinuationDriver`，不新增`movix.ui.qt`或`movix.app`公开名称。它位于既有typed dialog/reinvoke driver下游，只为带非空token的`DOCUMENT_SWITCH`、`CLOSE_PROJECT`和`EXIT_APPLICATION` pending安装唯一active document token；同token重复输入幂等，不同token并发fail-fast。无token、REINVOKE、EXPORT_JOB与其他result均不启动timer。

每实例只拥有一个50 ms `QTimer`，仅作非阻塞唤醒。每tick先取latest `router.snapshot()`并投影QAction registry，再以其三项identity、原command/token及`payload=None`构造新invocation，恰好调用一次`continue_pending()`；返回后先投影result snapshot再向下游发送。matching pending与`COMMAND_STATE_STALE`保留token，后者下一tick使用更新identity；terminal、owner error、invalid correlation与其他非可恢复result停止timer并清空token。`close()`幂等断开上游与timeout，关闭后不再continuation。

driver不保存Project、DocumentState、snapshot、owner、QWidget或业务真相，不调用具体DocumentSession continuation，不处理Canvas、Export Job、REINVOKE或shell effect，不使用同步循环、阻塞等待、thread/QThread或`wait_for_terminal()`。新增17项定向Qt契约测试后，E2b2d1定向17 passed、既有Qt command链回归165 passed、Command Router + DocumentSession组合908 passed、全量1967 passed且0 skipped，真实退出码均为0；`movix.app.__all__`仍为105项唯一名称，`movix.ui.qt.__all__`仍为20项唯一名称。本检查点不实现产品composition接线、完整result driver其余分支、shell effect executor、menu/toolbar、QMainWindow/closeEvent或产品窗口；E、v0.12.2和v0.12仍未完成。

#### 11.2.12 E2b2d2a/E2b2d2b：Qt Typed Shell Effect Driver（私有foundation已完成）

E2b2d2a在既有Command Routing与Document Lifecycle契约中锁定私有`_QtCommandShellEffectDriver`、`_QtCommandShellEffectPort`和最小failure/completion纯值；E2b2d2b已创建`command_shell_effects.py`与39项PySide6 offscreen Python契约测试。它只使用fake/private port，不创建native Panel/theme/About/Open Output/terminal-close adapter、QMainWindow、closeEvent、composition root或feedback projection。所有私有名称均不进入`movix.app.__all__`（保持105）或`movix.ui.qt.__all__`（保持20）。

driver固定接在E2b2d1下游，透明转发非effect result；七类`EFFECT_REQUIRED`只允许其一次性调用对应typed method，并在port成功或expected failure后以既有`bridge.refresh()`取得post-effect fresh snapshot、投影registry，再向future feedback发私有completion。原始effect result不再下游转发，禁止第二个executor、timer、自动重试或重新dispatch。Panel/theme按真实owner先提交观察值、interaction provider可读、fresh snapshot、registry、completion的顺序运行；About/Open Output/Close也遵守统一refresh。expected failure仅进入future shell feedback，协议违约和未知异常原样传播。

`CLOSE_APPLICATION`只在Router已确认DocumentSession `CLOSED`后执行。future terminal-close port必须为当前窗口/关闭事务建立一次性不可复用授权，`closeEvent`只消费该授权并accept；系统关闭、Alt+F4和标题栏关闭仍普通dispatch`application.exit`并ignore event，pending期间保持窗口可见。授权不得使用global/static bool或窗口可见性推断，窗口销毁、重复close与stale旧session均不可复用。详细API、七类owner mapping、failure code与Canvas/Export排除项以`docs/app/COMMAND_ROUTING_V0_1.md`第4.3节为准，lifecycle/composition边界以`docs/app/DOCUMENT_LIFECYCLE_V0_1.md`第10.3.8节为准。

本批只完成私有driver/port foundation，不声明E、v0.12.2或v0.12完成；真实Widget/platform效果、反馈投影、terminal-close capability与真实窗口smoke都属于后续明确授权的实现批次。本批无人工可触达的新路径，手动测试跳过。

#### 11.2.13 E2b2d2c1：Native Qt Shell Effect Port、owner observation 与 terminal-close 边界（契约设计完成）

本检查点只完成五份既有文档中的契约收敛，不开始Python、测试、native port、Panel/theme Widget、QMainWindow、`closeEvent`或composition。`movix.app.__all__`保持105项唯一名称，`movix.ui.qt.__all__`保持20项唯一名称；E2b2d2b的fake/private shell driver foundation保持不变。本检查点本身不覆盖Canvas/Export；其最小正式composition边界后来由E2b2d2c3e1单独锁定。

后续私有实现固定分为`command_shell_port.py`和`window_close.py`：前者的`_QtNativeCommandShellEffectPort`实现既有七方法并只委托Media Panel expanded owner、Export Auxiliary-slot owner、唯一semantic theme owner、当前产品窗口的About、平台Open Output和terminal-close controller；后者只拥有当前QMainWindow绑定的一次性capability及普通关闭请求窄Protocol。Panel/theme owner的严格True要求提交后的观察已可被interaction provider读取，严格False不提交并分别映射现有failure code；Panel不销毁/取消状态，theme不进入Project/history/dirty/preview/export。About复用`_QtCommandModalState`与`_QtFocusRestoration`，Open Output只消费Router绝对Path并使用`QUrl.fromLocalFile()`/`QDesktopServices.openUrl()`。

普通系统关闭不用disabled QAction：无capability的`closeEvent`先ignore，再经唯一私有`_QtApplicationExitRequestPort -> _QtBridgeApplicationExitRequestPort -> _QtCommandDispatchBridge.dispatch(CommandId.APPLICATION_EXIT)`进入既有Router/dialog/reinvoke/continuation/effect链。Alt+F4、标题栏和重复系统关闭均如此；不读dirty/export、不直接调用DocumentSession或`QApplication.quit()`。`CLOSE_APPLICATION`才建立当前window/current transaction的一次性、不可复制capability，matching event消费后accept且不再dispatch；拒绝、未消费、关闭、销毁、new window和stale事件全部失效，预期失败只用`terminal_close_unavailable`。

关闭顺序固定为：Router确认`DocumentSession.CLOSED`后才产生effect；native port建立capability并`window.close()`；`closeEvent`消费/accept但不teardown；port返回后shell driver仍完成`bridge.refresh()`、registry fresh CLOSED snapshot和`effect_finished`；composition此后才受控关闭driver/port/bridge/registry并释放window，且禁止`WA_DeleteOnClose`。后续实现必须补齐owner/七effect/About/OpenOutput/capability/normal-close/teardown/rapid-close的自动测试；QMainWindow或真实Widget接线后必须做真实窗口smoke。本批无人工可触达新路径，手动测试跳过。

#### 11.2.13a E2b2d2c2a：私有 Qt Window Close Controller Foundation（实现、自动测试与针对性真实Qt窗口验收已通过）

本批只新增私有`window_close.py`与16项PySide6 offscreen测试，不改`command_shell_effects.py`、native port、owner、Router、DocumentSession、公共`__all__`或任何产品QMainWindow。`_QtApplicationExitRequestPort`只暴露`request_application_exit() -> None`，其唯一bridge adapter只委托既有`_QtCommandDispatchBridge.dispatch(CommandId.APPLICATION_EXIT)`；不经disabled QAction、shortcut或registry trigger。

`_QtWindowCloseController`构造时绑定一个QMainWindow，供未来`closeEvent`以`handle_close_event(self, event)`委托。无capability的真实QCloseEvent严格先ignore、再恰好请求普通application exit，每次系统关闭均独立；request未知异常原样传播且event已ignored。terminal入口`request_terminal_close() -> bool`只在单次同步事务中创建当前controller/current window私有capability并调用一次同一window的`close()`；matching event先消费/撤销再accept且不普通dispatch。只在`close()`返回True且该capability被matching event消费时返回True；拒绝、未消费、重复、rapid/reentrant、other-window、destroyed或controller close均不可用，未知close异常撤销live capability后原样传播。controller不读业务真相、不拆pipeline、不设置`WA_DeleteOnClose`，也不使用`QApplication.quit()`、timer/thread或窗口可见性推断。

本批自动测试基线保持为：新增测试16 passed、Qt命令链213 passed、全量2022 passed、0 skipped、退出码0。用户已于2026-07-22使用该私有foundation的临时真实Qt验证窗口完成针对性人工验收：标题栏和Alt+F4均保持窗口可见并增加普通exit请求，重复普通关闭不去重，terminal按钮输出`(True, False)`且不增加普通exit请求并正常关闭窗口，控制台无traceback、线程警告或退出挂起。本批不声明native shell effects、`_QtNativeCommandShellEffectPort`、真实Panel/theme/About/Open Output owner、产品QMainWindow/closeEvent接线、post-effect refresh/completion、composition teardown、E、v0.12.2或v0.12完成；这些能力仍未实现。

#### 11.2.13b E2b2d2c2b：私有 Native Qt Shell Effect Port（实现与自动测试完成；人工产品验收延期）

本批新增私有`command_shell_port.py`与39项PySide6 offscreen测试，不改既有shell driver、window-close controller、Router、DocumentSession、产品`QMainWindow`、`closeEvent`、composition或任何公共`__all__`；`movix.app.__all__`继续为105项唯一名称，`movix.ui.qt.__all__`继续为20项唯一名称。`_QtNativeCommandShellEffectPort`实现七个既有typed effect方法，仅委托Media/Export/semantic-theme窄owner、native About、平台Open Output和既有terminal-close controller。owner严格True/False、协议违约及unknown异常边界、About的modal/focus、绝对Path到`QUrl.fromLocalFile()`/`QDesktopServices.openUrl()`映射、port close和expected failure均已自动覆盖。

controller新增私有只读`is_bound_to(window)`，只比较构造时绑定的精确同一`QMainWindow`。native port构造时通过该窄查询强制window/controller identity一致；任何错配均以`ValueError`在副作用前拒绝，不直接读取controller私有字段，也不改变既有close/capability行为。

测试用集成使用真实既有shell driver、bridge、registry、continuation driver、native port、controller、`QMainWindow`和`QCloseEvent`确认owner先提交观察，随后读取fresh snapshot并投影registry，最后发送completion；expected failure不重放effect且只完成一次。terminal effect消费controller capability关闭测试窗口后，仍在无`WA_DeleteOnClose`、无teardown的条件下完成post-effect refresh/registry/completion。没有第二effect executor、timer、thread、自动重试或普通exit重派发。

本批仍未实现真实Panel、产品`QMainWindow`或`closeEvent`接线、composition、feedback/status、pipeline teardown、`export.start`、Canvas或任何产品runtime factory。E2b2d2c3c2随后单独实现semantic theme owner与最小token应用；定向测试已把同一真实owner注入native port与interaction adapter以验证提交后的fresh getter，但没有进行任何产品native port/interaction/composition接线。本批尚无真实产品入口，按当前协作规则不创建临时人工harness；About、focus、系统Open Output、terminal及未接线产品能力的人工验收延期至产品`QMainWindow`/composition接线批次。不能声明E、v0.12.2或v0.12完成。

#### 11.2.13c E2b2d2c3a：Product Shell Owner 与 `QMainWindow` Seam（契约设计完成，未实现）

本设计以独立窄Media/Export/theme owner配合私有产品`QMainWindow`，不让window实现三个owner Protocol或承担业务真相。window只负责既定Menu Bar、Global Toolbar、optional notification strip、Central Page Host、Welcome/Editor、Vertical/Horizontal Splitter、Media/Preview/Auxiliary Export slot、Timeline与Status Bar的结构和`closeEvent`委托；它不直接执行业务命令、不拥有Project/DocumentSession/dirty/export job/Router token，也不得另建command bus、result pipeline或effect executor。无active document显示Welcome，fresh READY session/runtime才显示Editor，NO_DOCUMENT才回Welcome；New/Open失败、dialog取消或pending保持当前页面，CLOSED直接继续关闭链。页面仅为composition/result projection，Shell批只建立页面与切换seam，不接线真实切换，也不伪造Recent、Recovery或其他未实现能力。

```text
QMainWindow
  Central Page Host
    Welcome Page
    Editor Page
      Media
      Preview
      Auxiliary Export slot
      Timeline
```

Media的唯一expanded truth在`True`时展开、`False`时折叠为窄边栏且保留内容；Export的唯一visible truth只显示/隐藏同一个`ExportPanel`，隐藏宽度归零且不影响active job或progress；应用级semantic theme owner在成功返回前提交可读的Light/Dark truth，并集中拥有最小token应用。三个interaction provider只读取这些owner，不读缓存result、QAction或重复本地bool。Panel/theme effect的固定顺序是owner提交 -> `bridge.refresh()` -> registry fresh snapshot -> completion。

产品窗口先私有构造，composition再以同一实例构造bridge exit port、`_QtWindowCloseController`与native shell port，最后通过一次性不可替换private bind seam将controller交给window；未绑定close event ignore并抛`RuntimeError`，重复bind抛`RuntimeError`，错window/controller抛`ValueError`。后续`closeEvent`只委托controller，且严格保持`CLOSED -> CLOSE_APPLICATION -> accept -> native port返回 -> refresh -> registry -> completion -> teardown`；不设置`WA_DeleteOnClose`，不在accept后立即释放composition。

实施必须分为五个授权批次：Shell结构、Welcome/Editor页面与切换seam以及真实Panel owners；semantic theme owner与最小token应用；复用既有QAction registry的menu/toolbar；composition root、完整result pipeline接线、真实页面切换与terminal teardown；status/feedback projection。前四项中第1项是第2/3项的结构前置，第4项依赖前三项，第5项最后接入；不得合并授权。Media与Welcome在v0.12.2仍是诚实骨架，Editor复用`ReferencePreviewPanel`、`TimelineView`和同一个`ExportPanel`，Preview/Timeline不可关闭，Future Inspector不占位，`QDockWidget`/浮动/任意重排/多工作区继续禁止。E2b2d2c3e1已锁定Canvas/Export最小boundary，但不阻塞既有Panel显隐，也不等于Canvas Preview实现。

#### 11.2.13d E2b2d2c3b：Private Product Shell、Welcome/Editor 与 Panel Owners Foundation（实现与自动测试完成；人工产品验收延期）

本批已新增私有`product_shell.py`。`_QtProductShellWindow`以PySide6 Qt Widgets构造空Menu Bar、Global Toolbar、Central Page Host和Status Bar host；Global Toolbar固定为不可移动、不可浮动且只允许Top area。Central Host初始显示诚实Welcome，静态说明仅指向未来的新建/打开后编辑。Editor以垂直Splitter组织Upper Workspace与既有`TimelineView`，Upper Workspace以水平Splitter组织Media骨架、同一`ReferencePreviewPanel`与Auxiliary Export slot；不创建`QDockWidget`、QAction、菜单项、toolbar按钮、shortcut或status/feedback内容。默认和最小窗口尺寸为`1440×900`与`1024×680` logical px，垂直初始比例目标约56%/44%，Upper/Timeline/Preview最小尺寸为320/220/480，Preview与Timeline不可完全折叠。

`_QtProductMediaPanelOwner`和`_QtProductExportPanelOwner`分别是唯一的strict-bool shell observation owner。Media首次目标300 px（允许280–320、最小240），折叠为48 px非零栏且在本次owner生命周期内恢复折叠前合法宽度并复用同一内容；Export初始隐藏、slot宽度为零，首次显示320 px、允许280–380，并在隐藏/再显示间恢复本次会话的合法可见宽度。slot而非`ExportPanel`约束该范围，Panel不被320 px最大宽度锁定；隐藏不会清进度、取消job或关闭任何coordinator。页面seam只切换`QStackedWidget`，不读取或推断DocumentSession/Project/Router状态，也不改写两类owner truth。

window的`bind_close_controller()`只能接收由精确同一window构造的既有`_QtWindowCloseController`：wrong binding在保存前`ValueError`，重复bind为`RuntimeError`，未绑定closeEvent先ignore再`RuntimeError`，绑定后只委托controller；window不设置`WA_DeleteOnClose`，不读dirty/export，不自行dispatch、quit、exit或teardown。此foundation没有composition、真实result pipeline、自动页面状态、semantic theme、menu/toolbar、feedback/status或terminal teardown，也不改变Canvas/Export归属。真实PySide6 offscreen测试覆盖布局、实例复用、owners、close seam及私有导出边界；当前没有真实产品入口，人工验收延期至首次真实QMainWindow/composition接线。

#### 11.2.13e E2b2d2c3c1/c2：Private Qt Semantic Theme Owner 与最小 Token Application（最小实现与自动测试完成；视觉人工验收延期至首次真实产品入口接线）

E2b2d2c3c1完成设计，E2b2d2c3c2已新增私有`semantic_theme.py`、`tests/ui/test_qt_semantic_theme.py`并迁移`TimelineScene`和`ReferencePreviewPanel`的现有颜色消费。owner显式接收初始Light/Dark bool，在构造成功前同步应用该模式；不定义产品默认值，不读取`QSettings`、System theme、palette或任何文件。它只有一个可读`theme_light_active` truth，当前token由该truth纯推导；同一getter预留给interaction adapter，同一owner预留给native shell port，Light/Dark QAction checked继续只读fresh command snapshot。

非幂等切换先纯值构造完整token/palette/bounded QSS，再快照并依次应用应用级palette、一次完整替换的QSS、Timeline和Preview；所有sink成功后才提交truth。目标已激活时严格`True`且零写入；owner或固定GUI resource在写入前不可用时严格`False`且零写入，不新增`closed`状态；sink异常必须反向恢复全部已触及视觉并原样传播，绝不留下truth已切换而Timeline/Preview保留旧色的状态。没有worker、QThread、QTimer、事件轮询、重试、文件I/O、网络或QSettings，所有工作在GUI thread同步结束。

已完成的自动矩阵包括：

1. 显式初始Light与Dark、两表字段完全相同，以及实际小字号的`text_on_accent`/clip、accent、selection与`text_primary`/surface、placeholder组合均有内部4.5:1对比回归；Light/Dark切换和重复激活零额外palette/QSS/sink写入；
2. owner成功返回前fresh provider读取新truth；定向集以同一真实owner注入native port与fresh interaction adapter，确认port成功后读取新bool且不直写QAction。既有shell driver测试继续覆盖post-effect refresh、registry与completion顺序；
3. 完整QPalette和bounded QSS替换不累积，Timeline与Preview在同一提交中切换，实际视频帧像素保持不变；
4. 任一固定sink应用失败均恢复旧palette/QSS/Timeline/Preview与旧truth；owner或固定GUI resource在写入前不可用时严格False，非bool与未知异常原样失败；
5. Project canonical JSON、history cursor、DocumentSession dirty、preview position和export state完全不变；不导入PyAV、Core mutation、worker/timer、QSettings或插件依赖；
6. `ClipView.color: str`及`_clip_color()`保持既有公开兼容输出，`TimelineScene(...)`、`TimelineView(...)`和`ReferencePreviewPanel(...)`保持既有构造兼容；私有导出边界仍为`movix.app.__all__` 105项唯一、`movix.ui.qt.__all__` 20项唯一，且设计候选不进入API地图。

本批已改变`TimelineScene`和`ReferencePreviewPanel`的可见绘制路径；真实PySide6 6.11.1 offscreen测试和全量自动测试2105 passed、0 skipped、退出码0均已实际执行。当前没有真实product composition或正式产品入口，不创建或要求运行临时人工harness；semantic theme视觉人工验收延期至首次真实产品入口接线。上述4.5:1仅为当前实际小字号组合的内部回归阈值，不构成全面无障碍认证；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险。

#### 11.2.13f E2b2d2c3d1：Private Product Menu / Toolbar Command Surface Foundation（实现与自动测试完成；人工产品验收延期）

本批新增私有`src/movix/ui/qt/product_commands.py`及`tests/ui/test_qt_product_commands.py`，并只在`product_shell.py`新增私有Menu Bar/Global Toolbar host seam。`_QtProductCommandSurface`一次接收同一私有Shell与同一`_QtCommandActionRegistry`，只把`action_for(CommandId)`返回的既有QAction加入菜单和既有Global Toolbar；没有平行QAction、QShortcut、QActionGroup、状态缓存、trigger callback、Router调用或第二条dispatch链。QAction继续由registry parent拥有，visible/enabled/checked/toolTip/statusTip/shortcut继续只由fresh snapshot决定。

当前菜单为File（New、Open、Close、分隔、Save、Save As、分隔、Export MP4、分隔、Exit）、Edit（Undo、Redo、分隔、Split、Delete）、View（Media Panel、分隔、Theme > Light/Dark）、Playback（Play/Pause、Go to Beginning）与Help（About）；Global Toolbar为New、Open、分隔、Undo、Redo、分隔、Save、分隔、Export MP4。它继续使用Shell的同一不可移动、不可浮动、仅顶部区域Toolbar host。总体线框中的Import在本批明确省略：当前没有`media.import` CommandId，不得伪造入口；Open Recent、zoom、frame-step、Preferences、Diagnostics、Open Log Folder、Relink、Properties、未来Canvas，以及局部Preview Retry/Export Start/Cancel/Retry/Open Output也不进入该全局surface。

surface的`close()`幂等移除自己建立的菜单、submenu/separator/action引用和Toolbar引用，但不关闭registry、window、bridge、Router或任何pipeline，不重新parent或删除registry QAction，也不触发命令。真实PySide6 offscreen测试覆盖五个顶级菜单、完整顺序、action identity/owner、snapshot同步、单次触发、排除入口、toolbar限制、幂等close、Shell回归与两个公共`__all__`数量。当前没有真实产品路径可验收，菜单、工具栏与快捷键人工验收延期至首次真实产品入口接线；本批不声明composition、E、v0.12.2或v0.12完成。

#### 11.2.13g E2b2d2c3e1：最小 Canvas / Export Composition Boundary（契约设计完成，前三批私有foundation已实现；E2b2d2c3e2c2 Panel action adapter实现完成）

战略总对话采用方案B，但本检查点只提前授权v0.12.2 Product composition所需的最小Canvas foundation，不授权完整v0.12.3。唯一正式方向固定为：

```text
Qt横/竖Canvas selection intent
    -> app-owned Canvas session truth
    -> Router Export Start gate
    -> private CommandExportPort adapter
    -> ExportCoordinator
```

Canvas identity只有semantic `LANDSCAPE`和`PORTRAIT`，不是`ExportPresetId`、MP4字符串、codec/profile、QComboBox itemData或任意编码参数。它只绑定active document的`session_id`和`selected_preset | None`，fresh READY新session为None、New/Open不继承、Save/Save As保持、NO_DOCUMENT/CLOSED清除；不入Project JSON/history/dirty/child close顺序，也不从媒体、窗口、文件名或旧request猜默认值。没有现有Canvas revision consumer，第一批不得为形式增加revision。

Router返回的READY只是一项候选触发。composition必须先重新读取当前`DocumentSession`，验证它仍准确为`READY`、候选的`session_id/project_id/timeline_id`完全一致，并验证provider binding资格；只有随后才可为该精确session activation或幂等确认Canvas truth（新session初值None），再staged创建并完整预校验preview/coordinator/adapter、attach `DocumentSession` children、provider原子绑定preview/export、发布完整bundle并`bridge.refresh()`。freshness校验失败时不得调用`activate_ready_session()`，不得替换或清除当前Canvas truth；stale/旧session或`OPENING/CLOSING/NO_DOCUMENT/CLOSED`候选同样如此。Canvas activation后，后续staged/attach前失败只清理尚未attach的本地资源，Canvas truth可保留，因为它仍属于当前READY session；attach后binding违约仍只由`DocumentSession`关闭已attached child。Canvas owner自身不读取`DocumentSession`，只能由完成该校验的composition调用。详细owner、strict type、stale拒绝、Router gate、唯一mapping、adapter错误分层、runtime attach/binding和Panel迁移以[Command Routing §4.11](../app/COMMAND_ROUTING_V0_1.md#411-v0122-e2b2d2c3e1canvas--export-composition-boundary)与[Document Lifecycle §9.2](../app/DOCUMENT_LIFECYCLE_V0_1.md#92-v0122-e2b2d2c3e1canvas-sessionexport-child--runtime-binding)为准。

本检查点解决并只解决以下冲突：

- `movix.app`的Router/command-state继续不导入具体export类型；concrete adapter放在私有Qt product-composition leaf，可以依赖app narrow Protocol和`ExportCoordinator`，`movix.export`不反向依赖app。
- Canvas semantic identity与`ExportPresetId`严格分离；唯一`LANDSCAPE -> LANDSCAPE_1080P_V0_1`、`PORTRAIT -> PORTRAIT_1080P_V0_1`映射只在adapter。
- 22项可见能力已有`EXPORT_START`，但当前没有Canvas owner；因此当前实现仍只能用fake bool，真实产品不得接入legacy QComboBox direct-start。
- legacy `QtExportController`读取Panel并在close时自行关闭coordinator，和Router target transaction/DocumentSession child close authority冲突；它只保留给现有example，不进入Product composition。
- 当前`_SessionRuntimeBundle.export`固定None；未来仅扩展为同session private adapter引用，仍由`ExportCoordinator`作为DocumentSession export child。attach后binding失败的关闭权保持在DocumentSession，composition/provider不得自行close attached child。

后续实现必须分为四个彼此独立的批次，不能合并：

1. **纯Python private Canvas session foundation（E2b2d2c3e2a，已完成）**：`src/movix/app/_canvas_session.py`只实现app-owned state、严格横/竖identity、READY/Save/New/Open/Close/Exit生命周期和stale隔离；`tests/app/test_canvas_session.py`覆盖其契约；无Qt、export、Project JSON、history或公开API。
2. **private `CommandExportPort` adapter与runtime export binding（E2b2d2c3e2b，已完成）**：`src/movix/ui/qt/_product_export.py`实现唯一mapping、同一真实coordinator observation/error mapping及无close的adapter；`src/movix/app/_command_context.py`实现bundle `CommandExportPort | None`与一次性preview/export tuple binding；真实coordinator staged attach和DocumentSession关闭权已有自动测试；无Panel、QComboBox或产品入口。
3. **Qt Canvas selection / ExportPanel product action adapter（E2b2d2c3e2c1契约已锁定，E2b2d2c3e2c2已实现）**：复用同一QComboBox但只按row提交准确semantic intent，不读itemData/`ExportPresetId`；owner-first成功后才提交控件并调用既有`bridge.refresh()`。隐藏legacy Browse，target字段只读投影；四个局部按钮逐对象复用registry QAction，Start只走无payload Router/dialog/overwrite transaction，Open Output只走Router effect。Panel adapter被动且无timer；后续composition拥有唯一50 ms export observation pump，串行刷新同一coordinator的Panel projection与command-state/QAction。当前Canvas可在job运行中变化，单独的job Canvas只从immutable request经既有唯一mapping反向显示，retry不重读当前Canvas。adapter按session绑定、exclusive占用Panel、幂等close只断连且不关闭任何owner；Panel可在旧adapter关闭后安全复用。详细事务、stale、private seam、文件边界和测试矩阵以Command Routing第4.11节为准。
4. **Product composition root、真实runtime factory、页面切换和teardown**：组装实际Canvas/preview/export runtime、existing result chain、页面状态与DocumentSession terminal teardown；这是首次真实产品入口，才安排对应真实窗口人工验收。

E2b2d2c3e1仅更新契约、未修改Python或测试的历史事实保持。E2b2d2c3e2a完成第一个独立实施批；E2b2d2c3e2b完成第二批及审核内并发观察bugfix；E2b2d2c3e2c2现已完成第三批，只修改私有Qt leaf、ExportPanel私有seam与聚焦测试，不修改任何`__init__.py`、公共API、Router、DocumentSession、`QtExportController`或`movix.export`实现。第三批聚焦测试为25 passed、指定Qt/Router组合为966 passed、`tests/ui`为467 passed、全量为2196 passed，均为0 skipped、退出码0；PySide6 6.11.1相关测试实际执行。第四批Product composition、唯一50 ms observation pump与产品`QMainWindow`入口仍未实现，legacy `QtExportController`没有进入产品路径。E、v0.12.2和v0.12仍未完成，尚未进入或完成v0.12.3。本批没有可人工触达的新路径，手动测试延期至首次真实Product composition入口接线。

### 11.3 v0.12.3 素材区、Timeline playhead、缩略图与画布预览

前置门槛：产品 shell 和工程生命周期通过自动测试与真实窗口 smoke；E2b2d2c3e1的四个v0.12.2 Product composition批次均已另行授权、实现并验收；v0.12.3 获单独授权。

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

当前仍有一处独立文档债务：根 `README.md` 仍写 v0.2-alpha、Project JSON v0.1、150 tests 和只读 viewer，不代表当前 v0.11 完成状态。两份export契约的旧v0.12发布责任已在v0.12.2实现前设计评审中聚焦同步为未来独立发布阶段；不得用历史阶段分配覆盖当前产品与架构边界。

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
9. 当前实施事实：D2b2d3已完成，23项Router API已一次性公开，`movix.app.__all__`为105个唯一名称；E2b2d2c2b私有native port与E2b2d2c3b私有Product Shell/Panel owners/close bind foundation均已实现；E2b2d2c3c1完成契约设计，E2b2d2c3c2已实现私有semantic theme owner与最小token application，E2b2d2c3d1已实现私有Menu/Toolbar Command Surface，E2b2d2c3e1已完成最小Canvas / Export composition boundary设计，E2b2d2c3e2a/e2b/e2c2已完成私有Canvas state、private `CommandExportPort` adapter、runtime export binding、private product observation与ExportPanel action adapter。产品composition、唯一50 ms observation pump、真实result驱动页面切换、产品默认主题/QSettings、feedback/status和teardown仍须逐批明确授权；全量自动测试为2196 passed、0 skipped，`movix.ui.qt.__all__`为20项唯一名称；当前没有真实product composition或正式产品入口，人工产品验收延期至首次真实产品入口接线；Light/Dark可读性、不同DPI和真实产品布局仍是未人工确认风险。E、v0.12.2与v0.12未完成，尚未进入或完成v0.12.3。
