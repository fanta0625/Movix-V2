# LoongArch64 构建与自动验证记录（Debian 13 / loong64）

日期：2026-11-03。本记录只覆盖**一个**明确目标环境上的构建与自动验证结果，不构成
Linux、LoongArch 或发行版支持声明，也不关闭任何 Product 场景、GUI 人工门或发布资格。

## 1. 目标与非目标

- 目标（A 档）：在本机 loongarch64 上跑通 `movix` 的完整构建（Python 包 + Rust
  `movix._native` + FFmpeg 8.1 provider），并执行自动测试，取得真实数字与阻塞项。
- 非目标：正式分发产物、`REL-002` OS 矩阵、物理桌面/声音/DPI/RHI/性能证据、
  把 loongarch64 提升为合入阻塞门。

## 2. 锁定的目标环境

| 项目 | 实测值 |
| --- | --- |
| 发行版 / 架构 | Debian GNU/Linux 13 (trixie)，`loongarch64`（`dpkg --print-architecture = loong64`） |
| CPU | Loongson-3C6000/D，128 物理核、16 在线核 |
| 交互方式 | SSH，无可观察物理桌面（`QT_QPA_PLATFORM=offscreen`） |
| Python | 3.13.5（发行版），venv `.venv`（`--without-pip` + `get-pip.py` 引导） |
| Qt | PySide6 6.8.2.1 / Qt 6.8.2（Debian `python3-pyside6.*` 包） |
| PyAV | 17.1.0，`manylinux_2_38_loongarch64` wheel，内置 FFmpeg 8.0（libavcodec 62.28.101） |
| Pillow | 12.3.0（`manylinux_2_38_loongarch64` wheel，export 测试依赖） |
| pkg-config 可见的 FFmpeg | 系统 7.1.5（仅用于参考；`_native` 使用自建 8.1.3） |
| Rust | rustc / cargo 1.99.1，`1.99.1-loongarch64-unknown-linux-gnu`（rustup 官方 loongarch64 宿主工具链） |
| C/C++ | GCC 14.2.0、GNU Make、pkg-config |
| libclang | 19.1.7 共享库（`/usr/lib/loongarch64-linux-gnu/libclang-19.so.19`）+ GCC 14 内建头 |
| glibc | 2.41 |
| native FFmpeg provider | ffmpeg.org `ffmpeg-8.1.3.tar.xz`（SHA-256 `7138d28c96d9d3e3af4ee3d8cad72741f8ffb40da90c1112235dea3ecd3178a3`），LGPL shared 源码构建，libavcodec 62.28.103 / libavutil 60.26.103 / libavformat 62.12.103 |

## 3. 复现步骤

```bash
# 1. 发行版侧依赖（本机因无 root 用 apt-get download + dpkg-deb -x 提取到
#    .native-deps/sysroot，并以 PYTHONPATH/LD_LIBRARY_PATH 使用；正式环境应直接
#    apt install python3-pyside6.qtwidgets/qttest/qtquick/qtqml/qtmultimedia/qtnetwork/qtopengl/qtdbus
#    libpyside6-py3-6.8 libshiboken6-py3-6.8 clang libclang-dev build-essential）
# 2. Rust 宿主工具链
curl -O https://static.rust-lang.org/rustup/dist/loongarch64-unknown-linux-gnu/rustup-init
./rustup-init -y --default-toolchain 1.99.1 --profile minimal --no-modify-path
# 3. FFmpeg 8.1.3 provider（manifest 记录为 build.mode = source）
python tools/native/prepare_native_env.py --download
python tools/native/check_native_env.py
python tools/native/build_native.py --release --bundle-runtime
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml
# 4. Python 包
python3 -m venv --without-pip .venv && .venv/bin/python get-pip.py
.venv/bin/python -m pip install setuptools wheel "pytest>=8,<9" pytest-forked
.venv/bin/python -m pip install --no-index <loongarch64 av wheel>
.venv/bin/python -m pip install -e . --no-build-isolation
# 5. 自动验证（进程内 TMP/TEMP/TMPDIR 指向 tests/.tmp/2026-11-03-loong64-build/）
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest --basetemp=tests/.tmp/<task>/pytest tests/
```

## 4. 结果

构建全部成功：`movix._native` 5.3 MB，`RUNPATH $ORIGIN`，21 个 provider `.so`
按 SONAME 链随扩展安装到 `src/movix/`；`movix --help` 正常；真实入口
`QT_QPA_PLATFORM=offscreen .venv/bin/movix linked-track.movix` 启动后持续运行、
无 traceback。

`cargo test`（native crate）：**223 passed, 0 failed**，与 x86_64 基线记录数量一致。

逐域自动结果（`-q`，basetemp 在任务目录内）：

| 域 | 结果 |
| --- | --- |
| `tests/core` | 841 passed |
| `tests/editing` | 330 passed |
| `tests/program` | 268 passed |
| `tests/compiler` | 35 passed |
| `tests/preflight` | 78 passed |
| `tests/media` | 625 passed, 10 skipped（真实 PyAV 媒体） |
| `tests/export` | 279 passed, 7 skipped（真实 PyAV Export backend、含 anamorphic PAR 像素断言） |
| `tests/tools` | 65 passed |
| `tests/test_application_entry.py` | 134 passed |
| `tests/app` | 1608 passed, 2 failed（环境：子进程未继承 `PYTHONPATH` 导致找不到 PySide6） |
| `tests/ui`（修复前，跑完 141/169 个文件即中止） | 81 个通过（720 passed）、**45 个 `SIGSEGV`**、16 个普通失败 |
| `tests/ui`（修复后，169/169 全部跑完） | **128 个通过（1295 passed）**、**2 个 `SIGSEGV`**、39 个文件共 **194 个普通失败** |

两次统计口径不同（修复前未跑完），可比的部分是 `SIGSEGV` 文件 45 → 2；通过用例从
720 增到 1295。剩余 194 个失败与 2 个残留崩溃见 §5.5。

## 5. UI 崩溃：根因与修复（已定位）

### 5.1 现象

整窗 Workspace（Timeline/Preview 为 `QQuickView` + `createWindowContainer`）
在**关闭标签**时崩溃，Python 栈固定在：

```text
product_shell.closeEvent → request_exit → _accept_exit_command_result
  → _drive_exit_state → _sync_from_workspace → QTabWidget.removeTab(index)
```

### 5.2 已排除的假设（都实测过，崩溃照旧）

- `QSG_RHI_BACKEND=software|opengl`、`QT_QUICK_BACKEND=software` 均照样崩溃。
- 平台插件与显示器无关：`QT_QPA_PLATFORM=offscreen`、`vnc:size=1280x800`、
  `minimal` 三种平台插件在同一个测试文件上**都**崩溃 —— 不是无显示器环境的假失败；
  只要仍是 Qt 6.8.2，接上 GUI 也会一样。
- 最小复现（`QQuickView` + `createWindowContainer` + `QTabWidget.removeTab`，
  含先 `close()`/`setContent`/`deleteLater` 再移除）**不**崩溃。
- 逐项跳过 `_teardown_renderer` 的 `quick_view.close()`、`setContent(QUrl(), …)`、
  `container/quick_view.deleteLater()`（三次独立源码级 bisect）崩溃均照旧。

### 5.3 根因（gdb 16.3 实测，免 root）

从 Debian 包解出 gdb 到 `.native-deps/sysroot` 后取得 C 层回溯：

```text
#0  QWindow::parent(QWindow::AncestorMode) const
#1  QWindowContainer::parentWasMoved(QWidget*)
#2…#7 (QWindowContainer 父链递归)
#8  QTabWidget::setUpLayout(bool)
#11 QStackedWidget::widgetRemoved(int)
#13 QStackedLayout::widgetRemoved(int)
#14 QStackedLayout::takeAt(int)
#15 QLayout::removeWidget(QWidget*)
#16 PySide6/QtWidgets.abi3.so        ← Python 调用 QTabWidget.removeTab
```

即 `removeTab` 触发的 reparent 走到 `QWindowContainer::parentWasMoved`，而它指向的
`QWindow` 已经是**已释放内存**（use-after-free）。

原因是所有权错配：`QWidget.createWindowContainer(view)` 在 C++ 侧把 QWindow 交给
Qt 拥有的 `QWindowContainer`，但 PySide6 6.8 **不知道**这次转移 ——
实测 `Shiboken.ownedByPython(view) is True`（此时 `view.parent()` 已非空）。因此
`_teardown_renderer` 里的 `self._quick_view = None` 丢掉最后一个 Python 引用时，
PySide 直接销毁了 QWindow，容器留下悬空指针。

判定性实验：在 `_teardown_renderer` 中把退休的 `QQuickView` 保留在一个 Python
引用里（其余代码一行不改），`test_qt_workspace_recent_projects` 从 SIGSEGV 变为
**10 passed**。

### 5.4 修复

`src/movix/ui/qt/_timeline_quick_adapter.py`：新增 `_retired_quick_views`，teardown 时
把被容器接管的 `QQuickView` 记入该列表，并连接 `container.destroyed` 到
`_release_retired_quick_view`（容器真正销毁后才释放 Python 引用）。注释里记录了
ABI 事实与实测崩溃点，避免后续被"简化"回原样。

修复后单文件验证：`test_qt_workspace_recent_projects` 10 passed、
`test_clip_blend_mode_semantic` 5 passed、`test_clip_keyframe_semantic` 6 passed、
`test_qt_timeline_trim_semantic` 15 passed（四个文件修复前均为 SIGSEGV）。

### 5.5 残留问题（未关闭）

1. `test_clip_keyframe_semantic`、`test_qt_timeline_playhead_transport_semantic`
   在全量循环中各崩溃过一次（同一文件单独连跑 11 次/1 次均通过）。其中后者的崩溃点
   在测试自身 `_dispose`，且该文件本身已有 16 个普通失败 —— 与 5.3 不是同一现象，
   需要单独定位。
2. 39 个文件共 194 个普通失败尚未分类，主要集中在
   `test_qt_media_panel_drop_semantic`(54)、`test_qt_timeline_quick_adapter`(16)、
   `test_program_monitor_refresh`(15)、`test_program_monitor_p0`(12)、
   `test_qt_timeline_clip_interaction_semantic`(11)。这些是断言失败而非崩溃，需要逐类
   区分「Qt 6.8 与 6.11 的行为差异」「本机缺音频设备/字体等环境项」「真实缺陷」。
3. 该修复在 PySide6 6.11（项目验证基线）上的回归**尚未执行** —— 本机只有 6.8.2.1；
   合入前必须在 6.11 环境跑一遍 `tests/ui`。

## 6. 明确不声明

- 不构成 Linux 或 LoongArch 支持声明；`MOVIX_V2_PORTABILITY_STRATEGY.md` §6.1
  的「Linux 统一兼容门未执行、不宣称支持」保持有效。
- 物理桌面窗口、声音、DPI/RHI、严格 present、性能采样全部 `DEFERRED`。
- 未产出分发包；`REL-002`、`ADR-0002` 的 provider/分发决定未变。

## 7. 剩余 194 个失败的分类

### 7.1 已定位并验证的一条主因：fixture 依赖作者机器的 mtime

`tests/fixtures/media/preview_project.movix.json` 保存了
`source_modified_time_ns = 1783872024429007400`，而被复制到 `tmp_path` 的
`preview_25fps.mp4`（`shutil.copy2` 只保留**当前工作树**的 mtime）在本机是
`1793674333382015422`。颜色准入因此判定 `color_stale`，Preview 进入
`PlaybackStatus.ERROR`，播放按钮禁用 —— 于是所有「播放/播放头/画面推进」类断言
连锁超时（`Timed out waiting for Preview Play control to become enabled`）。

实测：把该 fixture 的 mtime 设为 JSON 记录值后，
`test_program_monitor_refresh` 从 **15 failed → 15 passed**，
`test_program_monitor_p0` 从 **12 failed → 13 passed**；重跑 37 个失败文件有
**9 个文件转为全绿**。

这是**测试数据脆弱性**（git 不保存 mtime），与 loongarch64、Qt 版本都无关；
任何全新 clone 都会出现。

### 7.2 第二主因：PySide6 6.8 的 `QJSValue`（已修复，2026-11-03 追加）

`QQuickItem.property()` 读取 QML 对象/数组属性时，PySide6 6.8 返回
`PySide6.QtQml.QJSValue`，而 6.11 会自动转成 Python `dict`/`list`。语义驱动
（`tests/ui/support/semantic.py`，66 处 `.property(`）与少量断言因此抛
`TypeError: 'QJSValue' object is not iterable / not subscriptable`，或得到空
`{}`（`assert {} != {}`、`KeyError: 'kind'`/`'edge'`）。

按文件：`test_qt_media_panel_drop_semantic`(54)、`test_qt_timeline_quick_adapter`(19)、
`test_qt_media_panel_composite_drop_semantic`(7)、`test_qt_sequence_marker_semantic`(7
个入口 + 55 行嵌套子 pytest 连带)、`test_qt_timeline_snap_trim_semantic`(8)、
`test_qt_timeline_blade_semantic`(3)、`test_qt_timeline_mute_solo_semantic`(2) 等。

产品代码的 `.property(` 读取都是标量（字符串/布尔/数字），不受影响；只需在语义
驱动侧用 `QJSValue.toVariant()` 解包（对 6.11 无副作用，因为那时返回值本来就是
Python 对象）。

### 7.2.1 修复与实测

`tests/ui/support/semantic.py` 新增 `_qml_property(item, name, default=None)`：只对
`QJSValue` 做 `toVariant()` 解包，标量原样返回，因此在 PySide6 6.11 上是**纯透传**
（6.11 的 `property()` 本来就返回 Python 对象）。语义驱动 66 处与 4 个测试文件
（`test_qt_timeline_quick_adapter` 67 处、`test_qt_workspace_window` 15 处、
`test_qt_semantic_theme` 1 处、`test_qt_media_panel_drop_semantic` 1 处）改为经该
helper 读取；新增 `tests/ui/test_semantic_driver_qml_property.py` 固化跨版本语义
（QJSValue 解包、Python 值透传、缺省回退，3 passed）。

逐文件实测（修复前 → 修复后）：

| 文件 | 前 | 后 |
| --- | --- | --- |
| `test_qt_media_panel_drop_semantic` | 24 passed / **54 failed** | **77 passed** |
| `test_qt_timeline_quick_adapter` | 70 / **16** | **86 passed** |
| `test_qt_media_panel_composite_drop_semantic` | 3 / **7** | **10 passed** |
| `test_qt_sequence_marker_semantic` | 0 / **6** | **7 passed** |
| `test_qt_timeline_snap_trim_semantic` | 0 / **9** | **9 passed** |
| `test_qt_timeline_blade_semantic` | 14 / **3** | **17 passed** |
| `test_qt_timeline_mute_solo_semantic` | 2 / **3** | **5 passed** |
| `test_qt_timeline_hit_and_wheel_regressions` | 7 / **1** | **8 passed** |
| `test_track_add_remove_semantic_ui` | 2 / **1** | **3 passed** |
| `test_qt_placement_frame_boundary_semantic` | 0 / **1** | **1 passed** |
| `test_qt_semantic_theme` | 33 / **1** | **34 passed** |
| `test_qt_workspace_window` | 205 / **2** | 206 passed / **1 failed**（见 7.3） |

### 7.2.2 第二条 teardown 路径（同一悬垂窗口类）

全量 4 进程并发复核时抓到一次 core（`ulimit -c unlimited`，gdb 16.3 分析），
信号是 SIGSEGV，但调用链与 §5.3 不同：

```text
QWindow::parent ← QWindowContainer::parentWasMoved ← QTabWidget::setUpLayout
  ← QTabWidget::event(QEvent*)        ← 投递事件被处理（不是 removeTab）
```

即同一个悬垂 `QWindow` 也会被 **延迟布局事件** 触发。原修复依赖
`container.destroyed` 精确配对，在「重建/挂起交错 + 容器晚于teardown销毁」时仍不够。

改为**不依赖信号顺序**：teardown 时按 `shiboken6.Shiboken.isValid(view)` 清理
已失效包装器，只保留仍有效（可能被活容器引用）的窗口引用，且窗口只要被容器
接管（`container is not None or quick_view.parent() is not None`）就退休保留。
回归：`test_qt_workspace_recent_projects` / `clip_blend_mode` / `clip_keyframe` /
`timeline_trim` / `workspace_teardown` 共 **41 passed**。

### 7.2.3 「机器在并发下会出错」的排除实验（2026-11-04 追加）

本机历史上出现过并发 gcc 编译异常（本轮 FFmpeg 首次 `make -j16` 也在
`libavfilter/vf_deband.c` 上出现 GCC 14.2 的 GIMPLE dom/VRP **内部编译器错误**），
因此需要先排除「环境在并发下破坏内存」这一可能。四项独立实验（都不涉及 Movix
业务逻辑）：

| 实验 | 方法 | 结果 |
| --- | --- | --- |
| A. 编译器确定性 | 对当初 ICE 的同一文件用同一 `-O3` 命令顺序编译 6 次 + **12 个并发编译** | 0 次 ICE（原 ICE 不可复现） |
| B. 内存完整性 | 自建 C 压力程序：4 进程 × 4 线程，各持 3×16 MiB 缓冲写入并逐字校验 120 s | 约 5×10¹¹ 次校验，**0 mismatch** |
| C. 纯 Python 并发 | 4 个并发 pytest 跑 `tests/core` + `tests/editing`（纯 Python、无 Qt） | 4/4 exit 0 |
| D. 非 Movix 的 Qt 并发 | 自建 PySide6 压力程序：4 进程并发，每进程反复创建/销毁带 `QQuickView` 容器的标签页 + 应用级 Python event filter + 线程池，运行 3 分钟（每个约 8.7k 轮） | 4/4 正常退出 |

结论：这台机器在并发下**没有被测出**系统性内存破坏或编译器不稳定；C/D 说明
「Qt + 多进程」本身也不足以复现。因此 SIGBUS 更可能是 Movix 自身栈里（Python
+ PySide6 + PyAV + `_native` 组合）的潜在内存缺陷，仍需按 §8 的二分继续收敛。

### 7.2.4 SIGBUS 的单变量二分（2026-11-04 追加）

同一套压力（4 个并发 worker 跑完 `tests/ui` 全部 170 个文件，`ulimit -c unlimited`），
每次只改一个变量：

| 变体 | SIGBUS（exit 135） | core | 用时 | passed / failed / skipped |
| --- | --- | --- | --- | --- |
| 移除 `src/movix/_native.so` | **2**（`test_qt_graphics_presets_animation_semantic`、`test_qt_media_panel`） | 1 | 46 min | 803 / 454 / 191 |
| 移除 PyAV（`site-packages/av` 改名） | **0** | 0 | 36 min | 1134 / 338 / 255 |
| baseline（社区 wheel） | **1**（`test_qt_workspace_commands`） | 1 | 29 min | 1573 / 89 / 64 |
| PyAV 源码重建（对着本项目 FFmpeg 8.1.3 动态链接） | **1**（`test_qt_cross_track_move_semantic`） | 1 | 29 min | 1597 / 92 / 64 |

第四行是专门排除「社区 loongarch wheel 特有缺陷」的：从 PyPI sdist
（`av-17.1.0.tar.gz`，SHA-256 `7f1e71ff…`）用 `PKG_CONFIG_PATH` 指向本项目 provider
重编，`ldd` 确认链接到 `libavcodec.so.62.28.103`（本项目构建），崩溃**照旧发生**。
因此 PyAV 的构建来源不是原因；该实验后已恢复为记录中的 wheel 版本。

两份 core 的签名一致：`SIGBUS`，`_PyEval_EvalFrameDefault` 内，调用方是
`QCoreApplicationPrivate::sendThroughApplicationEventFilters`（Python 事件过滤器）。

非 Movix 对照实验（同一机器、同样核心数量）：

| 对照 | 结果 |
| --- | --- |
| PyAV 单独压力（4 进程 × 3 线程，解码 + `reformat`，5 min） | 0 崩溃 |
| PyAV + Qt Quick 压力（4 进程，各 3 个解码线程 + 标签页/QQuickView churn） | 0 崩溃 |
| 纯 Python 4 并发 pytest | 0 崩溃 |
| C 内存完整性压力（4×4 线程，约 5×10¹¹ 次校验） | 0 不匹配 |

当前结论：

- **`_native`（Rust/FFmpeg 8.1 执行器）可以排除**：移除后崩溃更多（2 次）。
- **PyAV 的构建来源可以排除**：社区 wheel 与本项目 FFmpeg 源码重建都会崩。
- **PyAV 的「存在」仍是相关性而非因果**：`no_pyav` 0 次 vs 其余 1–2 次，但单轮
  30–46 分钟、λ≈1–2 的泊松样本下，0 次的概率约 13%–37%，不足以定论。注意
  `no_pyav` 实际仍跑了 1134 个用例（不是"没干活"）。
- 非 Movix 对照（PyAV 单独、PyAV+Qt、纯 Python、C 内存压力）全部不崩。

因此嫌疑仍在 **Movix 自身的 Python + 媒体线程用法**（waveform/filmstrip 采样线程与
Qt 事件循环并发），但需要重复样本与更早的破坏现场才能确定。

### 7.2.5 按代码面收敛与更早现场（2026-11-04 追加）

用 12 个 media / waveform / filmstrip / preview 相关文件组成子集（4 并发，单轮约
6 分钟）做多轮压力：

| 实验 | 轮数 | 结果 |
| --- | --- | --- |
| 子集 baseline | 8 | 第 1 轮崩 1 次（`test_qt_preview_first_audio`），第 2–8 轮无崩溃；约 1 次 / 8 轮 |
| 子集 + `PYTHONMALLOC=debug` + `MALLOC_PERTURB_=90` | 4 | 0 次崩溃，debug 钩子也未报告任何越界/释放后访问 |

第一次崩溃的 faulthandler 记录把现场精确到：

```text
Fatal Python error: Bus error
Current thread … enum.py:724 __call__
  ← _window_chrome.py:727 eventFilter          (event.type() 的枚举转换)
  ← _graphics_panel.py:210 __init__
  ← product_shell.py:4497 _create_tab_runtime
  ← product_shell.py:4117 _sync_from_workspace
```

即**创建标签页内的面板时**，Qt 把一个事件派发给应用级 Python 事件过滤器，
`QEvent.type()` 的 shiboken 枚举转换处发生 BUS_ADRALN。

该轮 core 的 `si_code = -6`（SI_TKILL）需特别注意：那是 faulthandler 处理完首次
故障后 `raise()` 的**第二次**信号，不是原始故障；原始故障码只在关闭 faulthandler
的那次 core 里可见（`si_code = 2`，BUS_ADRALN）。

结论：崩溃不是某个测试域特有（media / preview / workspace / graphics 都命中过），
而是**Workspace 面板构造期间的应用级事件过滤器路径**；`PYTHONMALLOC=debug` 未捕获
说明被破坏的很可能不是 Python 堆对象，而是 Qt 侧对象/事件。仍待：
`_window_chrome.eventFilter` 收到的 `QEvent` 生命周期取证（例如在过滤器入口记录
`event.type()` 与 `watched` 的 C++ 指针有效性）。

### 7.3 仍未归因

| 类 | 文件 / 断言 | 说明 |
| --- | --- | --- |
| 超时 13 | `clip_clipboard`(5)、`workspace_editing_closure`(3)、`timeline_split`(2)、`preview_hard_cut`(1)、`source_timeline_overwrite`(1)、`ux_fixes`(1) | 仍与播放/播放头推进相关，可能是另一批 fixture 的同款 mtime 依赖或缺失音频设备（本机 `QMediaDevices.audioOutputs() == 0`，PulseAudio 不可用） |
| 时序敏感断言 | `test_qt_workspace_window::test_ai_toggle_motion_commits_once_for_each_completed_round_trip`（`assert 73 == 36`） | 断言动画刚启动时几何仍是起始宽度；Loongson 上事件循环已推进一帧。属慢平台的时序脆弱断言，与 Qt 版本无关 |
| `SIGBUS`（间歇，3+ 文件） | `test_qt_main_track_magnetic_semantic`、`test_qt_preview_scrub_coalescing_semantic`、`test_qt_semantic_ui`、`test_qt_workspace_library_add_semantic` 等 | **已取到 core**：`si_code = 2 (BUS_ADRALN)`，故障指令 `ld.d $t4, $t1, 8`，`si_addr = 0x2296809d229680a5`（非对齐且明显是垃圾地址），#0 在 `_PyEval_EvalFrameDefault` —— 即 **Python 求值循环里用了被污染/已释放的指针**，属内存破坏（use-after-free 或越界写），与 Qt teardown 那条 UAF 不是同一路径，也不是 LSX/LASX 对齐问题（故障在解释器内部，且用 `--disable-lsx --disable-lasx` 重建 provider 后仍出现）。core 与完整回溯保留在 `tests/.tmp/2026-11-03-loong64-sigbus/coredir2/core` 与 `core-analysis2.txt` |

### 7.4 结论

剩余问题里能确认与 **loongarch64 无关** 的是 8.1（fixture mtime）与 8.2（PySide6
6.8 的 `QJSValue`）；唯一对平台敏感、且可能是真实缺陷的是 8.3 的间歇性 `SIGBUS`。
这三类的修复顺序建议为：8.2（机械、可一次性消除约 2/3 失败）→ 8.1（测试数据
确定性）→ 8.3（唯一需要继续用 gdb 取证的一项）。

## 8. 下一步

1. 在 PySide6 6.11 环境回归本次 teardown 修复（本机只有 6.8.2.1，无法自证）。
2. 分类 194 个普通失败（§5.5.2），先按「Qt 版本差异 / 缺设备与字体 / 真实缺陷」三桶
   给出清单，再决定哪些属于 loongarch64 适配、哪些是跨版本通用问题。
3. 单独定位 §5.5.1 的两处残留崩溃（不是同一条 UAF 路径）。
4. 用正式 `apt install` 环境重跑 `tests/app` 两个子进程用例（当前失败只源于无 root 的
   `PYTHONPATH` 变通）。
