# Movix v2 v0.12 桌面产品 UX、错误恢复与 Windows 发布打包计划

## 1. 文档状态

- 状态：Draft，v0.12 总边界草案已建立，等待战略总对话终审确认。
- 日期：2026-07-17。
- 实施授权：未授权。本文件的建立不授权任何 Python/Qt 实现、依赖变更、受控 build、installer 或发布行为。
- 前置状态：v0.1–v0.11 均已完成；v0.11.3 与 v0.11 已于 2026-07-16 完成自动、真实导出和 Windows 交互人工验收。
- 真实来源：产品定位与长期平台边界仍以当前 Product/Architecture 文档及 ADR 为准；公开格式和行为以长期契约与契约测试为准；当前实现以代码与测试结果为准；当前阶段状态以 `docs/PROJECT_CONTEXT.md` 为准。

本计划固定 v0.12 的产品包络、非目标、模块边界、阶段拆分和完成门槛。它不替代 Project JSON、媒体、预览、导出等长期契约，也不把草案中的未来行为描述为当前已经实现。

## 2. 阶段定义

v0.12 定义为：

> **Windows 桌面产品化、工程恢复与可分发 Release Candidate**

本阶段不增加专业剪辑能力，而是把 v0.11 已有的本地媒体、关联 A/V 硬切编辑、带声音预览、Project JSON 保存和 MP4 导出能力，组织成普通创作者能够安装、理解、恢复和完成输出的桌面产品。

目标用户仍是拥有本地手机或相机素材、希望在一次短会话内得到可分享视频、但不愿学习专业 NLE 的普通创作者。

v0.12 完成后应形成以下用户可验证闭环：

```text
安装并从桌面启动 Movix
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

v0.12 仍不证明自然语言 Planner、自动素材理解或 AI 首稿质量已经满足市场需求。现有 Compiler/AI 生成的合法 Project 必须能进入同一桌面工作流，但自然语言 AI 产品入口属于后续独立设计。

## 3. 阶段目标

### 3.1 正式桌面产品外壳

v0.12 必须建立独立于 `examples/timeline_viewer.py` 的正式应用入口与 `QMainWindow` 产品壳，至少包含：

- 菜单栏；
- 最小工具栏；
- 素材区域；
- 画布感知预览区域；
- Timeline 区域；
- 状态栏；
- 为未来属性检查器预留的稳定布局位置。

第一版使用固定、可缩放布局，不建立可停靠专业工作区、多窗口工程或任意面板系统。开发示例可以继续保留，但不能作为最终用户主入口。

### 3.2 完整工程生命周期

v0.12 必须为普通用户提供：

- 新建工程；
- 打开工程；
- 最近工程；
- 保存；
- 另存为；
- dirty 工程关闭时的“保存 / 放弃 / 取消”；
- 文件损坏、schema 不支持、路径无权限和磁盘失败的结构化错误；
- crash recovery 候选检测、用户确认恢复和显式放弃；
- Windows 文件关联与双击打开。

保存成功后才推进保存基线并清除 dirty。保存、另存为或恢复失败时，当前 Project、history、dirty、旧工程文件和 recovery 候选必须保持一致，不得出现“磁盘未成功但 UI 显示已保存”。

### 3.3 本地素材产品工作流

v0.12 必须把已有 probe/import/binding 能力接入正式素材区域：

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

v0.12 必须让正式预览准确呈现已有两个导出 preset 的画布行为：

```text
保持素材比例
→ 完整 fit 到目标画布
→ 居中
→ 空白区域填黑
```

必须显式选择横屏 1920×1080 或竖屏 1080×1920，不按素材 metadata、窗口尺寸、文件名或第一条素材自动猜方向。不 crop、不 stretch。预览和导出必须消费相同的 preset identity 与画布语义；Qt 只提交 preset intent，不重新实现 scale/canvas 规则。

画布选择在 v0.12 仍是产品会话/导出选择，不写入 Project JSON。若后续希望把画布变成工程级持久属性，必须另行修改公开格式和契约，不能在本阶段静默加入。

### 3.6 错误恢复、设置和诊断

v0.12 必须提供：

- offline media 的可操作提示与 relink 入口；
- 保存失败、预览失败和导出失败的稳定错误码映射及恢复建议；
- crash recovery 快照；
- 精确识别 Movix 自己命名和拥有的 stale project/export temp；
- 最近工程、最近目录、主题和窗口状态等最小应用设置；
- 本地诊断视图或诊断包；
- 打开日志目录和复制诊断摘要的入口。

诊断至少能够说明应用/build 版本、平台、PySide6/Qt、PyAV/FFmpeg identity、profile/provider revision、capability、稳定错误码和 export receipt。默认诊断不得包含源媒体内容、完整 Project 内容、用户隐私数据或未经用户确认的完整本地路径。

### 3.7 Windows 发布候选

v0.12 正式发布目标限定为 Windows x64。必须完成：

- Movix-controlled no-GPL/no-nonfree FFmpeg/PyAV build；
- 受控 wheel/DLL/runtime artifact；
- `h264_mf hw_encoding=0` 的正式 capability 与输出矩阵验证；
- 显式 release profile/provider，运行中不得 fallback；
- 自包含应用，目标机不要求预装 Python、PySide6、PyAV 或 FFmpeg；
- Windows installer、应用图标和 `.movix` 文件关联；
- artifact hash、签名、SBOM 和 binary inventory；
- build recipe、source、patch、configure line 和 toolchain provenance；
- Qt、PySide6、PyAV、FFmpeg 及其他随包组件的 notices；
- 对应源码或其他许可证义务的交付方式；
- 安装、启动、升级、卸载、回滚和 DLL load path 验证；
- 目标 Windows 版本、系统播放器和真实媒体矩阵；
- GPL/LGPL、H.264/AAC 目标地区责任与发布审批。

ADR-0002 继续固定 development/reference `libx264` 与 release candidate `h264_mf` 的分层。若受控 build 或 `h264_mf` 无法满足共同输出契约，必须停止并回流战略总对话；不得把当前 PyPI wheel 或 libx264 隐式带入正式安装包。

## 4. 专有项目文件边界

### 4.1 `.movix` 是产品入口，不是第二套格式

v0.12 的正式项目文件扩展名定义为：

```text
*.movix
```

文件内容继续是 UTF-8 JSON，schema 继续由当前规范字段标识：

```text
movix.project.v0.2
```

因此：

```text
.movix                   产品文件扩展名与桌面文件关联
movix.project.v0.2       当前持久工程数据格式
```

改变扩展名不创建 Project JSON v0.3，也不改变 Core 语义。现有 `.movix.json` 文件应继续能够通过“打开工程”读取；正式产品默认新建和另存为 `.movix`。是否按扩展名阻止合法 JSON 输入、文件关联的 MIME/ProgID 和 legacy 展示规则，需要在工程生命周期契约中明确。

### 4.2 普通保存不使用 ZIP

v0.12 的 `.movix` 不使用 ZIP，不内嵌源媒体、缩略图、波形、代理、history、UI 状态、日志或 export receipt。源媒体继续由 Asset URI 外部引用。

推荐数据边界：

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

普通保存和另存为必须采用同目录临时文件、完整序列化与验证、flush/fsync 能力声明及原子 publication。具体平台 durability 保证必须如实记录；不能把 atomic replace 等同于所有平台上的断电持久性。

crash recovery：

- recovery 快照不覆盖用户原工程；
- 只保存平台无关 Project 数据和识别恢复候选所需的最小索引；
- 不保存 editing history、playhead、选择、decoder、export job 或 Qt 对象；
- 恢复后 Project 必须标记 dirty，并建立新的空 history 会话；
- 用户必须明确选择恢复或放弃；
- recovery 清理失败不得破坏原工程。

## 5. UI 技术与主题边界

### 5.1 第一代继续使用 Qt Widgets

v0.12 固定使用：

```text
PySide6 Qt Widgets
+ QMainWindow
+ QGraphicsView / QGraphicsScene Timeline
```

本阶段不迁移到 QML，不使用 QML 重写 Timeline，也不建立 Widgets/QML 混合主界面。原因是当前正式桌面能力、交互、测试和 Timeline 已基于 Widgets/QGraphicsView；v0.12 的主要风险是工程生命周期、恢复和分发，而不是触摸、流体动画或 UI scene graph。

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

标准 Widgets 使用统一 `QPalette`、受控 QSS 和图标资源；Timeline 自绘使用同一组语义 token。不得继续在各 Panel、Scene 或 Item 中散落互不关联的颜色常量。

v0.12 至少交付 Light 与 Dark 两个受控内置主题，主题选择保存在应用设置，不进入 Project JSON/history，不改变 dirty。System 主题可作为受控映射或后续扩展，但不允许第三方主题代码、动态 QML、皮肤脚本或布局插件。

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

缩略图缓存不是工程真相，不进入 Project JSON/history。缓存 key 至少必须区分媒体 revision、物理 stream binding、source `Time`、display transform、请求尺寸和 thumbnail implementation revision。

本阶段不做密集 filmstrip、音频波形、hover scrub、代理、全媒体后台扫描或专业缓存数据库。缩略图的两个真实消费者不足以单独证明需要通用 `movix.render`；优先建立职责明确的 thumbnail request/adapter，不提前抽象特效 render graph。

## 7. 跨平台边界

### 7.1 Windows 是 v0.12 正式支持平台

只有完成第 3.7 节发布门槛和最终真实验收后，才能声称 Windows x64 为 v0.12 支持平台。开发机可运行、PyPI wheel 可安装或某个 codec 名称可枚举都不构成正式支持。

### 7.2 Linux 只做兼容验证

v0.12 对 Linux 的承诺限定为：

- 平台无关模块不得依赖 Windows 路径、盘符、注册表或 installer 状态；
- Core、compiler、editing、app、media/export 纯契约测试进入 Linux CI；
- Qt offscreen 测试在可用环境中运行并报告 skip；
- 至少完成一次目标 Linux 开发环境的窗口启动与基础交互 smoke；
- 平台设置目录、日志目录、文件关联和 release provider 通过明确 adapter 隔离。

v0.12 不承诺 Linux installer、正式 MP4 provider、发行版矩阵、Wayland/X11、PipeWire/PulseAudio/ALSA 或法律/发布闭环，也不得在产品文案中声称正式支持 Linux。

Linux 正式发布需要独立顶级阶段和新的 provider/分发 ADR。macOS 同样不属于 v0.12。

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
    拥有 QMainWindow、QFileDialog、QSettings、QImage/QPixmap、
    平台文件关联事件和其他 Qt adapter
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
| installer/build/SBOM state | release engineering | 否 |

Qt、ViewModel、QGraphicsItem、QImage/QPixmap、QAudioSink、PyAV container/frame/filter、encoder 和 installer 对象都不能成为工程真相。

### 8.3 可能需要的新长期契约

在对应实现开始前，至少应评估并按需建立或更新：

- Project JSON v0.2 文档：说明 `.movix` 产品扩展名不改变 schema；
- app 工程生命周期契约：document state、原子保存、dirty close、recovery 与 stale temp；
- media/app relink 契约：候选验证、稳定错误、Asset/binding 原子更新；
- thumbnail request/result 契约：纯时间/binding/revision 输入与 stale 规则；
- 画布感知预览契约：复用 export preset 和 fit/center/black 行为；
- release evidence：受控 build identity、provider、SBOM 与 installer 验收记录。

任何新增 Core 公开 API 必须先确认现有替换/更新能力，固定失败原子性，并同步 `__init__.py`、契约和测试。不得由 Qt 直接替换 Asset、修改 binding 或写 Project JSON。

## 9. 明确非目标

v0.12 不做：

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
- Linux/macOS 正式发布；
- Rust/C++ Core 重写、FFI/RPC 或跨平台 UI 抽象；
- 多窗口、多工程标签、可停靠专业工作区或 UI 插件系统。

未来专业剪辑能力必须先形成产品行为、Core/Project/编辑不变量以及 Preview/Export 一致性，再接 UI；不能先用 metadata、Qt 或插件伪造效果语义。

## 10. 需要 ADR 或外部审查的内容

### 10.1 必须新增 Proposed ADR-0003

在 v0.12.1 实现前，必须建立并由战略总对话接受 Windows 桌面打包与分发 ADR，至少决定：

- 目标 Windows 版本和架构；
- private beta、直接下载、Microsoft Store 或其他分发渠道；
- Python/PySide6 冻结工具和 standalone/onefile 策略；
- MSIX、MSI、EXE 或其他 installer 形式；
- code signing、升级、卸载、回滚和 `.movix` 文件关联；
- 应用数据、缓存、recovery 和日志目录；
- native DLL load path 与受控 runtime 隔离；
- build provenance、reproducibility、artifact retention 和安全更新责任。

本计划不提前决定 installer 技术。Windows 分发 ADR 的 Accepted 也不自动授权 build 或发布实施。

### 10.2 ADR-0002 的继续适用与替换条件

若 v0.12 只是完成 ADR-0002 已定义的受控 no-GPL/no-nonfree build、`h264_mf` 验证和发布证据，应向 ADR-0002 回写实施证据，不新建同义 ADR。

以下变化必须停止并回流，必要时用新 ADR 替代或补充 ADR-0002：

- 正式分发 libx264；
- 引入 OpenH264、ffmpeg CLI、新 PyAV 范围或新 codec package；
- 改变 release provider、运行时 fallback 或硬件编码政策；
- 正式支持 Linux/macOS；
- 修改现有输出颜色、时间、A/V 或原子发布合同。

### 10.3 发布与法律审查

ADR、自动测试、SBOM 和官方网页均不能替代发布主体的法律/合规批准。必须有人类责任人正式审查：

- Qt/PySide6 Community 或 Commercial 发行选择及义务；
- PyAV 与实际随包 FFmpeg/native DLL 的许可证；
- FFmpeg LGPL/GPL/nonfree 配置与动态链接/替换/调试要求；
- 对应源码、build instructions 和 notices；
- H.264/AAC 目标地区专利与许可责任；
- installer/EULA、隐私、日志和诊断材料。

## 11. 实施拆分与授权门槛

### 11.1 v0.12.1 发布路线、受控 runtime 与高风险 spike

目标：先证明正式 Windows 发布路径可行，避免 UI 完成后才发现 provider、DLL 或 installer 路线不可发布。

前置门槛：本计划经战略确认；ADR-0003 已接受；v0.12.1 获单独实现授权。

范围：

- 受控 no-GPL/no-nonfree FFmpeg/PyAV build recipe 与 artifact；
- `h264_mf hw_encoding=0` 在受控 artifact 上的共同输出合同；
- PySide6 应用 standalone 冻结 spike；
- DLL inventory、load path、hash、初始 SBOM；
- clean Windows VM 启动、播放、真实导出和退出；
- installer 候选的最小安装/卸载 spike。

停止条件：受控 build、provider、Qt multimedia、冻结或 installer 任一项无法满足现有契约，或许可证/发布审查不接受当前路线。停止后不得回退到 development libx264 wheel。

### 11.2 v0.12.2 产品外壳、主题与工程生命周期

前置门槛：v0.12.1 的发布路线没有触发替换决策；v0.12.2 获单独授权。

范围：

- 正式 application/composition root；
- QMainWindow、菜单、工具栏、素材/预览/Timeline/状态栏布局；
- Light/Dark 语义 Theme token；
- `.movix` 新建、打开、最近、保存、另存为；
- 原子保存和 dirty close；
- 多素材导入、显式 stream 选择和加入 Timeline；
- 产品化错误呈现。

本子阶段不实现 recovery/relink，不实现最终 installer，不实现特效。

### 11.3 v0.12.3 Timeline playhead、缩略图与画布预览

前置门槛：产品 shell 和工程生命周期通过真实窗口 smoke；v0.12.3 获单独授权。

范围：

- Timeline playhead、标尺 click/drag seek；
- 连续 `position` 与帧对齐 `video_time` 边界；
- 基本 Timeline 滚动/缩放；
- 素材和 Clip 最小缩略图、缓存与 stale 规则；
- 横/竖屏画布感知预览；
- Preview/Export preset 和 fit/center/black 一致性。

### 11.4 v0.12.4 offline relink、crash recovery、设置与诊断

前置门槛：工程生命周期、播放和画布预览稳定；v0.12.4 获单独授权。

范围：

- 严格 offline relink 与原子 Asset/binding 更新；
- recovery 快照、检测、恢复、放弃与清理；
- stale project/export temp 精确识别；
- 最近路径、主题、窗口状态等最小设置；
- 本地日志、诊断视图/诊断包和隐私边界。

### 11.5 v0.12.5 正式打包与最终产品验收

前置门槛：v0.12.1–v0.12.4 已完成自动与相应人工 smoke；发布/法律材料负责人已明确；v0.12.5 获单独授权。

范围：

- 签名 Windows installer；
- 最终受控 runtime、SBOM、notices、source/build provenance；
- `.movix` 文件关联；
- 安装、升级、卸载、回滚和 clean-machine 矩阵；
- 真实音频设备、真实媒体、两个画布和系统播放器矩阵；
- 3–5 位非开发目标用户的受控可用性测试；
- 文档、版本、发布说明和阶段最终状态。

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
- export provider 显式选择、无 fallback 和 release build identity；
- rapid open/close/import/play/export/recovery 不留 worker、handle 或 temp；
- Windows package/install smoke；
- Linux 纯契约与 Qt offscreen 兼容测试。

涉及 PySide6、PyAV、真实 audio device、真实 encoder 或 installer 的测试必须报告实际执行和所有 skip，不能把 optional dependency 缺失后的 skip 当作完整验收。

### 12.2 Windows 手动验收

至少覆盖：

- 无 Python/开发环境的 clean Windows x64 机器安装和启动；
- 双击 `.movix` 打开；
- 新建工程、导入两份真实 A/V 素材、加入 Timeline 并形成 hard cut；
- move/trim/split/delete/undo/redo；
- playhead click/drag、带声音播放、gap、EOS 和 rapid seek；
- 横/竖屏画布预览与真实 MP4 导出一致；
- 保存、关闭、重开后 Project/binding/link/range 保持；
- dirty close 的保存/放弃/取消；
- 移动源媒体后的 offline 提示与严格 relink；
- 模拟异常退出后的 recovery；
- 保存失败、磁盘不足、无权限、provider 不可用和导出失败；
- Light/Dark 主题、DPI、窗口最小尺寸和文字可读性；
- 快速关闭不留线程销毁警告、traceback 或退出挂起；
- 升级、卸载和回滚路径。

### 12.3 最小真实用户可用性

3–5 位非开发目标用户应在不使用命令行、不过度依赖开发者口头指导的前提下完成：

```text
安装
→ 新建或打开工程
→ 导入素材并加入 Timeline
→ 至少一次编辑和预览
→ 保存并重新打开
→ 导出横屏或竖屏 MP4
→ 至少一次 offline relink 或 recovery 场景
```

通过标准不是功能数量，而是用户能完成主链路、理解失败、不会损坏工程，并且不需要学习专业 NLE。该小规模测试不等于 AI-first 市场价值或自然语言首稿质量验证。

## 13. v0.12 完成条件

只有同时满足以下条件，才能把 v0.12 标记为完成：

1. 本计划和所需 ADR 已战略确认，各实施子阶段均获得过单独授权；
2. 普通用户无需命令行即可完成 `.movix` 创建/打开、导入、硬切编辑、预览、保存重开和 MP4 导出；
3. Timeline playhead、最小缩略图和画布感知预览完成自动与真实窗口验收；
4. offline relink、dirty close、crash recovery 和 stale temp 具有明确、原子、可验证的恢复路径；
5. Project、history、dirty、recovery、旧工程文件和已有成功输出满足失败不破坏不变量；
6. Windows x64 受控 runtime、显式 release provider、installer、签名、SBOM、notices、provenance 和法律/发布审批齐备；
7. clean-machine 安装/升级/卸载/回滚、真实媒体、音频设备、播放器和两个画布矩阵通过；
8. 最小真实用户可用性测试完成且没有阻断主链路或数据安全的问题；
9. 全量自动测试、compileall、`git diff --check` 和所有阶段要求的真实测试通过，并准确报告 skip 与已知风险；
10. Context、索引、长期契约、ADR 和发布材料同步为最终事实。

以下事实即使成立，也不足以宣布 v0.12 完成：

- 开发机可以运行 `examples/timeline_viewer.py`；
- PyPI PyAV wheel 可以安装；
- `h264_mf` 名称可发现或只在一台开发机成功；
- 只有 Qt offscreen 测试通过；
- 生成了未签名或缺少 SBOM/notices 的 installer；
- UI 看起来完整但保存、relink、recovery 或失败原子性未验收。

## 14. 已知风险与停止条件

| 风险 | 影响 | 处理与停止条件 |
| --- | --- | --- |
| 受控 PyAV/FFmpeg build 无法稳定构建或审计 | Windows 正式发布不可行 | v0.12.1 停止并回流，不分发开发 wheel |
| `h264_mf` 跨目标 Windows/播放器不满足合同 | 无正式 H.264 provider | 触发 ADR-0002 replacement 条件，不 fallback |
| 保存仍直接覆盖目标 | 工程可能损坏或 dirty 错报 | v0.12.2 不得通过工程生命周期验收 |
| relink 被实现为静默 rebind | 工程引用的物理内容变化 | 契约拒绝，失败保持 Project 不变 |
| recovery 自动覆盖原工程 | 用户数据不可逆丢失 | 必须改为独立候选和用户确认 |
| 缩略图解码阻塞 GUI 或缓存失控 | 主界面不可用、内存增长 | 有界 worker/cache 和 stale 测试不过即停止 |
| Preview 与 Export 画布不一致 | 用户看到的不是输出结果 | 共同 preset/fit 契约不过即不得验收 |
| Widgets 主题仍散落硬编码颜色 | 后续主题无法维护 | Light/Dark 与语义 token 作为 UI 验收条件 |
| 同时正式发布 Windows/Linux | 发布/codec/设备矩阵失控 | v0.12 只正式承诺 Windows，Linux 另立阶段 |
| 借产品化引入特效/插件/QML 重写 | 阶段失焦并破坏硬切合同 | 明确移出 v0.12，需后续顶级阶段设计 |

## 15. 仍待战略终审的发布选择

以下选择不影响本计划的产品边界，但必须在 ADR-0003 或 v0.12.1 授权前确定：

- 目标 Windows 最低版本；v0.12 正式范围已经限定为 x64，arm64 不在本阶段；
- private beta、直接下载或 Microsoft Store 等首发渠道；
- MSIX、MSI、EXE installer 及其更新方式；
- code signing 服务与证书责任人；
- PySide6 Community/LGPL 或 Commercial 发行路线；
- `pyside6-deploy`/Nuitka standalone 是否作为正式冻结方案；
- Linux CI 的发行版/Python/Qt 基线；
- 诊断包默认脱敏字段和用户确认界面。

这些未决选择不得由实现任务静默决定。

## 16. 已知文档债务

当前仍有两处已识别、但本计划不静默掩盖的文档过期事实：

- `docs/architecture/MOVIX_V2_PORTABILITY_STRATEGY.md` 的 Project JSON 表格仍写 `movix.project.v0.1`；当前 Context、格式契约、代码和测试共同事实为 writer 只输出 `movix.project.v0.2`、reader 接受 v0.1/v0.2。
- 根 `README.md` 仍写 v0.2-alpha、Project JSON v0.1、150 tests 和只读 viewer；它不代表当前 v0.11 完成状态。

这些内容应在 v0.12 总设计终审或首个聚焦文档同步任务中修正；不得用其过期描述覆盖当前契约，也不得把修正文档当作 v0.12 实现完成证据。

## 17. 当前结论

v0.12 的总边界是桌面产品化、恢复与 Windows 发布，不是专业剪辑能力扩张：

1. 正式项目文件使用 `.movix`，内容继续是 Project JSON v0.2；普通保存不使用 ZIP。
2. 正式产品继续使用 Qt Widgets + QGraphicsView；不迁移 QML。
3. 建立语义 Theme token 和 Light/Dark 内置主题；不建立皮肤插件系统。
4. 补齐主窗口、素材区、画布预览、Timeline playhead、最小缩略图、状态栏与完整工程生命周期。
5. 补齐原子保存、dirty close、offline relink、crash recovery、stale temp、设置和诊断。
6. Windows x64 是正式发布目标；Linux 只做兼容验证，正式发布另立阶段。
7. 转场、特效、关键帧、通用 render graph、插件系统和 QML 均不属于 v0.12。
8. 先完成发布高风险 spike，再按产品壳、Timeline/预览、恢复、最终打包分段实施；每段都需单独授权。

下一步是由战略总对话审阅本草案和第 15 节未决发布选择。在草案获确认前，不开始 v0.12.1 或任何 UI/发布实现。
