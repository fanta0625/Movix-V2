# 动态贴纸与卡片试听验收记录（2026-10-29）

任务锚点：[实施交接 §12](../../docs/product/UNICUT_NON_AI_IMPLEMENTATION_HANDOFF.md)（TGC-UC-003 动态贴纸与 Lottie +
MA-UC-002 素材卡片预览）。规范 owner：[Titles / Graphics Contract §12](../../docs/titles/TITLES_GRAPHICS_CONTRACT_V0_1.md#12-动态贴纸与-lottietgc-uc-003)、
[Project JSON v0.16](../../docs/formats/PROJECT_JSON_V0_16.md)、[Media Favorites §6](../../docs/media/MEDIA_FAVORITES_V0_1.md)。
本文只记录本轮实测证据与未覆盖边界，不重复规范。

## 1. 交付范围

| 需求 | 结果 |
| --- | --- |
| 受控 Lottie 导入/选择 | Media 侧探测读取一次字节、计算 SHA-256 内容身份、经 Rust 校验器拒绝超限/非法元数据/不支持特性；资源持久化在 Project `animation_resources` |
| 卡片预览 | Inspector「动态贴纸」资源列表悬停时按资源帧率出**真实栅格帧**（同一 `movix.media` 入口），离开/失焦停止；不是静态缩略图 |
| 添加与节目区间 | 按当前播放头创建 `AnimationStickerObject`；必要时与对象同事务创建 Graphics 轨；支持速度（1/8–8 精确分数）、循环、源起始帧、位置/宽度/不透明度、Fade、Apply/Reset/Delete |
| 预览/导出同路 | 每帧源帧号由 Core `animation_source_frame` 唯一映射；Preview 与 Export 都进入同一 native graphics 阶段（straight-alpha 覆盖）；Export plan 构建时冻结资源字节，缺失/替换/不支持阻塞 plan |
| 资源失效 | `RESOLVED`/`MISSING`/`CORRUPT` 三态 typed 结果；Preview 显示 typed 失败、Export 阻塞；删除仍被引用的资源被拒 |
| 脚本/网络/音频/交互 | 校验器在字节进入 ThorVG 前拒绝表达式、效果、时间重映射、轨道遮罩、混合模式、音频层、外部/内嵌资源、字体；ThorVG 编译特性不含 `file-io`/字体/图片解码 |
| 音乐卡片试听（MA-UC-002） | Media Panel 选中音频资产后显式试听/停止与位置滑块；每标签 session-only owner；`PlaybackTargetKind.AUDITION` 接入唯一 arbiter，试听与 Program/Source 双向互斥；进度来自设备 `processed_duration`，结束要求解码完成且设备排空；长素材按内部 10 秒块连续续接（非产品上限）；reset/write/start/运行期错误转 typed FAILED 并释放设备；切标签/关标签/退出/选择目标变化/revision 变化撤销接受权，迟到块失败零复活 |
| 浏览零事务 | 资源**导入/移除**各是一个 Project 事务（进入 history/dirty/revision）；悬停预览、试听与定位不写 Project/history/dirty/revision |

## 2. 原生证据

```powershell
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml
```

- 结果：**201 passed, 0 failed**。
- 覆盖：受控 Lottie 元数据精确性（`29.97` → `2997/100`）、逐帧几何、乱序 seek/重复帧逐字节一致、透明/半透明 alpha 独立解析 oracle、
  输出缩放、非法 JSON/元数据/结构限额、11+ 类不支持特性 token（本轮补齐 `blend_mode`）、拒绝后引擎仍可渲染、单帧成本记录。
- pyo3 绑定：`lottie_inspect`（返回精确元数据）与 `lottie_render_frame`（返回 straight-alpha RGBA），并在 `NativeGraphicsObject`
  增加受控 raster；ThorVG 仍是唯一渲染器，无第二路线或 fallback。

## 3. 自动测试证据

| 范围 | 入口 | 覆盖 |
| --- | --- | --- |
| Core 值/映射/codec | `tests/core/test_animation_sticker.py` | 资源元数据拒绝矩阵、播放速度闭合域、贴纸几何/Fade、`animation_source_frame` 的线性/倍速/循环/钳制/29.97、v0.16 往返、未知资源拒绝、引用删除拒绝 |
| Editing | `tests/editing/test_animation_sticker_edits.py` | 资源导入/删除单事务、Undo/Redo、贴纸对象的创建/编辑、锁轨零副作用、被引用资源不可删 |
| Media | `tests/media/test_animation_resource.py`、`tests/media/test_animation_graphics_stage.py` | 真实 fixture 探测、内容身份、三态解析、缓存随文件签名失效、越界帧拒绝、真实缩放/透明边界像素（独立几何 oracle） |
| Program | `tests/program/test_program_animation_sticker.py` | 图层携带资源、速度/循环/钳制映射到 `ProgramGraphicsLayer.animation_frame_at` |
| Export | `tests/export/test_animation_sticker_export.py` | plan 冻结资源、缺失文档阻塞 `export_animation_resource_unavailable`、真实 PyAV Export 的洋红贴纸像素与透明边界保留 |
| App | `tests/app/test_media_audition.py` | owner 状态机、代次/tab/session/asset/revision 接受矩阵、迟到结果拒绝、arbiter 双向互斥、close 清理、typed failure |
| 渲染特性 | `tests/media/test_animation_supported_features.py`、`native/movix_native/src/lottie.rs` | `gradient_fill.json`、`gradient_stroke.json`、`trim_path.json`、`repeater.json`、`polystar.json` 五个合法 fixture 先用 `inspect` 证明 JSON/参数有效，再用独立像素/几何 oracle 验证渐变端点与中点、描边宽度、左半修剪、三份重复器偏移、五角星解析多边形；畸形 stop/trim/repeater/polystar 参数 typed 拒绝 |
| Qt 试听运行时 | `tests/ui/test_qt_media_audition_runtime.py` | 设备/解码 port 替身注入的成功启动、精确 `Fraction` 进度（回归 Time/Time）、设备时钟进度、定位重开、停止释放；reset/write/start/observation/stateChanged 失败转 typed FAILED 且不抛异常；35 秒目标按 10 秒块续接；完成必须解码结束且设备排空 |
| Workspace UI | `tests/ui/test_qt_animation_sticker_semantic.py`、`tests/ui/test_qt_media_audition_semantic.py` | 真实控件导入（QFileDialog 边界替换）、资源列表真实帧悬停预览、按播放头添加、速度参数提交、Undo/Redo、不支持文档 typed 拒绝且零副作用；试听注入可成功设备/解码替身后断言真实启动、进度、定位、停止、Program/Source 互斥、切标签、关标签、选择目标变化、revision 变化与迟到块失败，成功路径断言成功且零 Project/history/dirty 副作用 |
| 译文 | `tests/ui/test_qt_translation.py` | 新增 `AnimationStickerPanel`、Media Panel 试听文案与 Workspace 拒绝反馈进入 zh_CN catalogue |

完整门（owner/schema/公共 API cutover）：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest -q
```

- 结果：**6049 passed, 6 skipped**（skip 为环境/平台既有条件）；本任务的 6 个 skip 中不掩盖新增能力，新增测试均为真实执行。
- 原生：`python tools/native/run_cargo.py test` → 207 passed（含 `gf`/`gs`、修剪路径、重复器、多边形的合法 fixture 与独立 oracle，以及非法参数拒绝）；`python tools/native/build_native.py --release` 成功安装 `movix._native`。

临时数据：`tests/.tmp/12-lottie/`（进程内 `TMP`/`TEMP`/`TMPDIR` 指向 `os-temp/`，`--basetemp` 指向 `pytest/`）。
测试 fixture：`tests/fixtures/media/animation/mover.json`、`magenta_mover.json`、`unsupported_effect.json`（合法/不支持/透明合成）。

## 4. 正式入口与人工/自动验收

```powershell
movix
```

1. 打开工程 → 选中时间线/预览 → Inspector「Titles and graphics」页 → 「动态贴纸」分区。
2. 点击「导入…」选择 `tests/fixtures/media/animation/mover.json` → 资源卡片出现。
3. 将鼠标悬停在资源卡片上 → 预览区显示随帧率推进的真实动画帧；移开即停止。
4. 点击「在播放头添加贴纸」→ Timeline/Program 出现贴纸；修改速度/循环/位置/不透明度/Fade 后 Apply。
5. Undo/Redo、Save/Reopen；删除资源在仍被引用时应被拒绝。
6. Media Panel 选中带音频的素材 → 点击「试听」→ 播放/停止与位置滑块；Program 播放时试听停止，反之亦然。

按用户授权，本轮可自动断言的产品场景以真实 Workspace 控件、Qt 渲染和实际 backend 结果验收；
**物理 DPI/窗口呈现、物理音箱输出、native dialog 与严格性能仍未覆盖（`DEFERRED`）**，不以 offscreen 结果替代。

## 4.1 复审修复证据（2026-10-29）

本轮只修复复审确认的问题及直接影响，未重新选型：

- 试听进度改为精确 `Fraction(position)/Fraction(duration)`（消除 `Time / Time` 异常）；位置取自设备
  `processed_duration`，结束要求解码完成且设备 `pending_bytes == 0`、状态 IDLE/STOPPED；内部 10 秒解码块
  连续续接，35 秒素材验证 10+10+10+5 四块；reset/write/start/observation/stateChanged 失败全部转 typed
  `FAILED`、释放设备并停止 timer，异常不逃出 Qt slot。
- 设备排队事件身份隔离：`state_changed` 连接绑定所属 device、epoch 与 generation；回调先验证当前
  `_device`、epoch、generation、PLAYING 与目标身份，不匹配直接丢弃。`disconnect` 只做清理，不冒充已排队
  事件的取消。旧设备 A 的 ERROR 在 seek/restart 启动 B 后送达不会关闭 B；stop/切标签/close 后的迟到错误不发布
  伪失败；当前设备真实错误仍 typed FAILED 并释放设备。临时恢复旧接线时该回归会失败（判别力已验证）。
- Workspace 生命周期：切标签、关标签、退出、选择目标变化、工程 revision 变化与播放中素材移除均撤销接受权；
  设备与 owner 代次回收，迟到块失败不复活播放。唯一 arbiter 未新增第二播放/设备管理 owner。
- 渲染特性：`gradient_fill.json`、`gradient_stroke.json`、`trim_path.json`、`repeater.json`、`polystar.json`
  先用 `inspect` 证明 JSON/参数有效，再用独立像素/几何 oracle 验证；畸形 stop/trim/repeater/polystar 参数
  typed 拒绝。正式 Rust 测试（207 项）全部通过；此前非法 fixture 问题只存在于选型探测 crate，生产测试未受影响。

复审运行的直接受影响回归：

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest tests/app/test_media_audition.py tests/app/test_workspace_commands.py `
  tests/ui/test_qt_media_audition_runtime.py tests/ui/test_qt_media_audition_semantic.py `
  tests/ui/test_qt_animation_sticker_semantic.py tests/ui/test_qt_translation.py `
  tests/media/test_animation_resource.py tests/media/test_animation_graphics_stage.py `
  tests/media/test_animation_supported_features.py tests/export/test_animation_sticker_export.py -q
# 177 passed
python -m pytest tests/ui/test_qt_workspace_window.py tests/ui/test_qt_media_panel.py tests/ui/test_qt_context_inspector.py -q
# 254 passed
python -m pytest tests/app tests/media -q
# 2128 passed, 5 skipped
python -m pytest tests/export tests/program tests/core tests/editing -q
# 1594 passed
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml
# 207 passed
```

文档同步：Context 移除“试听/Lottie 尚未实现”的过期描述；本记录纠正“导入不写 Project”的表述为
「导入/移除各一个事务，悬停/试听/定位零工程写入」。

## 5. 未覆盖与剩余限制

- 未验证：社区真实贴纸批量兼容性、渐变 `gf`/`gs` 像素正确性、深嵌套预合成的深度上限、GPU 后端、长时间内存驻留曲线。
- 非目标：`.lottie` zip 容器、内嵌图片/字体、文本层、表达式/脚本、效果、时间重映射、轨道遮罩、音频层、交互/状态机、HDR/广色域、贴纸参数关键帧、资源 relink。
- MA-UC-002 物理音箱输出、系统音频设备切换与性能证据仍为环境 `DEFERRED`；自动测试只证明 owner、控件、互斥与 typed 失败路径。
