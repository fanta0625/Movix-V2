# Linux 目标环境闭环验收（Debian 13 / WSL2 / WSLg）

日期：2026-11-02。本记录只覆盖**一个**明确目标环境，不构成 Linux 支持、发行版矩阵、跨平台完成或发布资格声明。

## 1. 锁定的目标环境

| 项目 | 实测值 |
| --- | --- |
| 发行版 | Debian GNU/Linux 13 (trixie)，`DEBIAN_VERSION_FULL=13.1` |
| 架构 | x86_64 |
| 虚拟化 | WSL2（`docker-desktop` 与 `Debian` 两个发行版同时存在，本记录只使用 `Debian`） |
| 桌面会话 | WSLg：`DISPLAY=:0`、`WAYLAND_DISPLAY=wayland-0`、`/tmp/.X11-unix/X0` |
| 交互方式 | agent 运行在 Windows 侧并经 SSH 驱动；**没有可观察的物理 Linux 桌面** |
| CPU / 内存 | 由 WSL2 提供，未形成性能证据 |
| Python | 3.13.5（发行版），虚拟环境 `tests/.tmp/linux-adapt-20261102/venv` |
| Qt | PySide6 / Qt 6.11.1（与 Windows 主门一致的运行期版本） |
| PyAV | 17.1.0，内置 FFmpeg 8.0（libavcodec 62.28.101） |
| Rust | rustc / cargo 1.99.1（`stable-x86_64-unknown-linux-gnu`） |
| C/C++ 工具链 | GCC 14.2.0、GNU Make 4.4.1、CMake、pkg-config 1.8.1 |
| libclang | 19.1.7 共享库（`/usr/lib/x86_64-linux-gnu/libclang-19.so.1`）+ clang 19 内建头 |
| glibc | 2.41 |
| native FFmpeg provider | BtbN `autobuild-2026-11-01-12-49`，`ffmpeg-n8.1.3-29-gad3b795b72-linux64-lgpl-shared-8.1.tar.xz`，libavcodec 62.28.103 / libavutil 60.26.103 / libavformat 62.12.103 |
| 音频设备 | WSLg PulseAudio `RDP Sink`；可用性不稳定（见 §6） |

第二轮 Linux 侧证据在 ext4 上的工作树镜像中执行（`/home/wangxin/movix-linux-verify`），因为 `/mnt/e`（drvfs/9p）会让 `O_TMPFILE`、硬链接与 `renameat2` 语义失真，pytest 自身的捕获临时文件也无法 `truncate`。镜像由 1112 个 tracked 文件按 pax 格式（保留纳秒 mtime）同步而成，内容与工作树一致。

## 2. 复现步骤

```bash
# 1. 干净的 ext4 checkout（Windows 侧同步镜像，或用 git 直接 clone）
# 2. 虚拟环境（Debian 的 python3 没有 ensurepip，因此用系统 pip 引导）
python3 -m venv --without-pip --system-site-packages <venv>
python3 -m pip --python <venv>/bin/python --index-url https://pypi.org/simple \
  install "pytest>=8,<9" "av>=16.0,<18.0" -e .

# 3. native 构建环境（发行版提供 Rust/GCC/libclang，provider 由脚本下载并校验）
python tools/native/prepare_native_env.py --download
python tools/native/check_native_env.py
python tools/native/build_native.py --release --bundle-runtime
python tools/native/run_cargo.py test --manifest-path native/movix_native/Cargo.toml

# 4. 自动验证（进程内 TMP/TEMP/TMPDIR 指向任务目录，pytest 指定 basetemp）
python -m pytest --basetemp=<task>/pytest tests/
```

`prepare_native_env.py` 在 Linux 上不安装系统包：它验证 Rust/GCC/libclang 并把缺失项写成明确错误；FFmpeg provider 按 tag + SHA-256 固定后下载、解包。`build_native.py --bundle-runtime` 把 provider 的 `lib/*.so*`（保留 SONAME 链）复制到 `src/movix/` 旁边，扩展自身带 `RUNPATH $ORIGIN`，因此不需要 `LD_LIBRARY_PATH`。

## 3. 构建与依赖结果

| 步骤 | 结果 |
| --- | --- |
| `check_native_env.py` | 全部 OK（rust-toolchain / cargo / ffmpeg-provider / libclang / clang-include / cargo-version / rustc-version） |
| `prepare_native_env.py --download` | provider 已存在时幂等通过；首次下载并校验 SHA-256 |
| cargo 构建（release + extension-module） | 通过，产出 `src/movix/_native.so` |
| `--bundle-runtime` | 复制 21 个 provider `.so`（含 SONAME 软链）到 `src/movix/` |
| `readelf -d src/movix/_native.so` | `RUNPATH [$ORIGIN]`，`NEEDED libavcodec.so.62`、`libswresample.so.6` 等 |
| `movix._native` 导入 | 通过（41 个公开符号），无需设置 `LD_LIBRARY_PATH` |
| `cargo test`（`run_cargo.py`） | 223 passed |
| 真实解码 / 共享音频 / compositor / 真实 Export backend | 由 `tests/media`、`tests/export` 的真实 fixture 覆盖并通过（见 §4） |

## 4. 自动验证结果

| 运行 | 结果 |
| --- | --- |
| `tests/core tests/editing tests/compiler tests/program tests/media tests/app tests/export` | 3988 passed，17 skipped |
| `tests/ui`（前 85 个文件） | 859 passed，17 skipped |
| `tests/ui`（后 84 个文件） | 1342 passed，2 skipped |
| native `cargo test` | 223 passed |

每个 skip 的原因（全部为环境能力，不是产品路径放宽）：

- `no installed font covers the test text` / `no installed caption font covers the fixture cue text` / `no installed font covers the emoji fixture`：本机未安装 CJK 与 emoji 系统字体（Debian 默认不含 `fonts-noto-cjk`），CJK/emoji 字形覆盖类断言没有可用字体。
- `no installed Latin font lacks CJK coverage` / `no installed Latin font is missing the CJK cue glyphs`：同理，缺少"仅有 Latin 覆盖"的字体组合。
- `h264_mf is a Windows release candidate`：`h264_mf` 是 Windows release candidate provider，Linux 上不存在。
- `provider/build reference captured for a different audio environment`：音频参考向量是按 Windows 主门固定 provider 采集的，Linux 的 PyAV/FFmpeg 构建不同。
- `Windows publication primitives are only available on win32`：Win32 原始发布原语的实测用例，模块级跳过。
- `the file system reuses inode and tick-quantized timestamps for an immediate delete and recreate`：ext4 在 4 ms tick 内重建同字节文件会复用 inode 与时间戳（实测），stat 身份无法区分；产品语义仍是发布前检查，不是 CAS。
- `the local diagnostics log directory provider is Windows-only`：Diagnostics 目录 provider 按契约只定义 Windows `FOLDERID_LocalAppData`，非 Windows provider 属于未来统一平台门。
- `the committed smoke fixture references machine-local media`：`linked_av_project.movix.json` 的第二条 Media 轨引用作者本机绝对路径（`C:/Users/.../Videos/*.mp4`），其 Program 无法在其它机器准入（见 §6）。

## 5. 本轮修复的真实平台问题

产品代码：

1. `native/movix_native/src/ffmpeg_log.rs`：`av_log` 回调第四参数在 x86-64 SysV 上是 `*mut __va_list_tag`（MSVC 是 `char*`）。原实现固定使用 `ffi::va_list`，在 Linux 上无法注册回调、无法转发默认回调（编译失败）。按平台选择 ABI 正确的类型。
2. `native/movix_native/build.rs`（新增）：Linux ELF 扩展加 `-Wl,-rpath,$ORIGIN`，使随扩展一起安装的 provider `.so` 可解析（Windows 由 `os.add_dll_directory` 等价承担）。
3. `tools/native/{native_env,prepare_native_env,build_native}.py` + `native/env_manifest.json`：provider/toolchain/libclang/bindgen 头目录/运行时库目录按平台解析，Linux 记录固定到 release tag + SHA-256；`--bundle-runtime` 统一 Windows DLL 与 Linux `.so` 打包；`run_cargo` 在 Linux 上把 provider `lib/` 放进 `LD_LIBRARY_PATH`。
4. `src/movix/media/lut.py`：创意 LUT 的内容缓存只用 `(size, mtime_ns)` 判新旧。Linux 文件系统按 timer tick 打时间戳（实测同 tick 内两次写入 `st_mtime_ns`/`st_ctime_ns` 完全相同），同尺寸原地替换会被当成未变化，违反"下一次查询必须看到变化"。改为：内容读取时间早于粗粒度时间窗才信任 stat 快路径，目录级索引同样处理，显式 refresh 丢弃内容缓存。
5. `src/movix/ui/qt/_audio_mix_panel.py`、`src/movix/ui/qt/_caption_panel.py`：精确数值字段与字体下拉框的最小宽度改为自身可读最小宽度。窄 Inspector（360 逻辑像素）在更宽的系统字体下会把控件压到最小宽度以下 1–2 像素（Windows 字体恰好看不出），现在由布局换行而不是裁剪。

测试可移植性（不改产品语义）：

- 新增 `tests/host_fonts.py`：按宿主已安装字体选择 Latin/覆盖字体，替代硬编码 `Segoe UI`/`Microsoft YaHei`/`Consolas`。
- 新增 `tests/ui/support/capabilities.py`：`audio_output_available()` / `require_audio_output_device()`，为需要真实音频输出设备的 A/V Program 场景提供有界、可测量的跳过。
- `tests/core/support.py`：`local_media_target()` 接受 `Path`，按路径本身推导 `MediaPathFlavor`；`project_document_context()` 复用同一宿主规则。约 40 个测试文件改用这两个既有 helper，替换硬编码 `MediaPathFlavor.WINDOWS` + 临时路径的组合（该组合在 POSIX 上必然被 `LocalSemanticMediaTarget` 拒绝）。
- 共享 helper `tests/app/test_track_add_remove.py::stage_session` 不再硬编码 `E:/projects/...`（POSIX 上不是绝对路径），改用宿主临时目录。
- `tests/export/test_export_publication_capability.py`：Win32 原语的平台门从 `pytestmark` 改为模块级 skip，否则 import 期的 `ctypes.WinDLL` 直接让收集失败。
- `tests/media/test_independent_audio_product_fixtures.py`：fixture 字节比较排除物理 mtime 字段（checkout 属性而非生成器属性），其余字节仍严格相等。
- `tests/media/test_graphics_rendering.py`：空白字素断言改为与"同一文本无动画"基线比较（跨字符串比较受宿主字距影响，不是产品语义）。
- `tests/export/test_caption_export_backend.py`、`test_graphics_export_backend.py`、`test_delivery_backend.py`、`tests/ui/test_clip_color_semantic.py`、`test_program_monitor_*`、`test_qt_timeline_blade_semantic.py`、`test_main_workflow_acceptance.py`、`test_qt_media_panel*`、`test_qt_voiceover_semantic.py` 等按上述 helper/能力门调整。

## 6. 未覆盖边界与残余风险

- **正式 `movix` 桌面闭环 `DEFERRED`**：本次通过 SSH 驱动，没有可观察的物理 Linux 桌面，因此 Welcome→新建/打开→导入→编辑→带声音播放→导出→Save/Reopen 的人工观察、窗口/菜单/拖放/焦点/关闭的真实交互、DPI/RHI/backend、严格 present 与性能采样全部未取得证据。WSLg 结论只说明 WSLg，不扩展到原生发行版。
- **物理音频 `DEFERRED`**：WSLg 的 `RDP Sink` 时有时无（同一天内先报 `pa_context_connect() failed`，后又能枚举并可打开）。可用时 A/V Program 的预览与拖动试听自动用例通过；不可用时产品按契约给出 `audio_output_device_missing`，相关用例有界跳过。物理扬声器听感、设备热切换与蓝牙/高延迟路径未覆盖。
- **CJK / emoji 字形覆盖未验证**：宿主无 `fonts-noto-cjk`，字形覆盖类断言按环境跳过；产品路径本身（缺失字形时的 typed 阻塞/受限 fallback）由 Windows 主门与 media 层其余用例覆盖。
- **`tests/fixtures/media/linked_av_project.movix.json` 是机器绑定 fixture**：其第二条 Media 轨引用作者本机绝对媒体（`C:/Users/xin/Videos/*.mp4`），Program 在其它任何机器上都会 `media_offline`。本轮只让受影响的 voiceover 用例显式跳过并记录，未改该 fixture：它同时承担"缺失媒体仍可取消收藏"等语义，替换会改变多个既有断言，应作为独立任务处理。
- **Diagnostics 在 Linux 无日志目录**：契约明确把非 Windows local-data provider 留给未来统一平台门，因此 `movix --debug` 的磁盘投影在 Linux 上仍是 typed 不可用；`test_qt_media_panel_drop_semantic.py` 的两个文件投影断言按环境跳过。
- **发布/分发未涉及**：没有 AppImage/Flatpak/deb/rpm、安装器、签名、SBOM、系统包依赖声明；ADR-0002 的 Linux 正式 export provider 仍未决策（本轮只使用开发/参考 `libx264` 路径做测试证据）。
- **矩阵未覆盖**：只测一个发行版版本、一个架构、一个桌面会话；未覆盖 X11 与 Wayland 的完整差异、真实 GPU backend、多显示器与混合 DPI。
- **第二台 Linux 主机不可用**：Tailscale 上的 `clone-debian-test`（Linux，活跃）在密码/公钥认证下不可非交互登录，因此没有把它作为目标环境；如需该主机，需要用户提供访问方式。

## 7. 正式入口复验步骤（后续本地 Linux 桌面）

在具备物理 Linux 桌面与音频输出的机器上，按顺序执行：

```bash
movix                                    # Welcome
movix tests/fixtures/media/preview_project.movix.json   # 或任意 v0.18 工程
```

1. Welcome：新建工程（名称/位置/横竖画幅/帧率）→ 进入 Workspace。
2. 导入 `tests/fixtures/media/av_sync_preview.mp4`（视频+音频）与任一音频文件，拖入 Timeline。
3. 选择/移动/trim/split/Undo/Redo；观察播放头、吸附与磁性插入。
4. 带声音播放、Pause/Resume、seek、EOS、多标签切换；确认无爆音/静音/漂移。
5. 添加一个 Cross Dissolve 或 Title/Caption，确认 Preview 呈现。
6. Save、关闭、重开工程，确认内容与 Save 前一致。
7. 导出 MP4，用 `ffprobe`/播放器确认时长、音视频同步与画面。
8. 窗口缩放/菜单/快捷键/拖放/焦点/关闭，控制台无 traceback。

对照本记录 §6 的边界逐项记录结果；未执行的项目继续标 `DEFERRED`。
