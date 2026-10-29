# 动态贴纸受控渲染选型：实测验收记录（2026-10-29）

任务锚点：[实施交接 §12](../../docs/product/UNICUT_NON_AI_IMPLEMENTATION_HANDOFF.md) 的「设计准备：受控渲染接口选型」，
产品需求 `TGC-UC-003`（[Titles / Graphics / Captions 需求](../../docs/product/TITLES_GRAPHICS_CAPTIONS_REQUIREMENTS_V0_1.md)）。
结论已写入 [Titles / Graphics Contract §12](../../docs/titles/TITLES_GRAPHICS_CONTRACT_V0_1.md)（本文只记录证据，不重复规范）。

本文覆盖范围：**只验证渲染器候选与受控接口**。产品实现（资源 owner、持久对象、卡片/Preview/Export 消费者）
已按同一 Contract 接线，功能交付证据见[动态贴纸与卡片试听验收记录](2026-10-29-animation-stickers.md)；本文仍是选型证据，不重复产品验收。

两轮证据：

| 轮次 | 内容 | 状态 |
| --- | --- | --- |
| 第一轮（同一天，先前记录） | 直接 `thorvg-sys` 可行性、帧推进/seek/alpha/尺寸、拒绝矩阵、并发崩溃 | **部分结论已被第二轮推翻**，见 §3.4 |
| 第二轮（本文主体） | `dotlottie-rs` **当前固定 Git 版本**复核与两条路线的同条件比较 | 现行依据 |

## 1. 环境

| 项 | 值 |
| --- | --- |
| 平台 | Windows x86_64，`stable-x86_64-pc-windows-msvc` |
| Rust | `cargo`/`rustc` 1.98.1（`C:\Users\xin\.cargo\bin`） |
| C++ 工具链 | VS 2019 BuildTools 14.29.30133（`vcvars64.bat`，由 `tools/native/native_env.py` 注入） |
| bindgen 依赖 | `.native-deps/llvm/bin/libclang.dll`（既有约定） |
| FFmpeg provider | 本探测未使用；`run_cargo.py` 仍按既有约定注入 |
| 任务临时目录 | `tests/.tmp/12-lottie-dotlottie-current/`（进程内 `TMP`/`TEMP`/`TMPDIR` 指向其 `os-temp/`） |

## 2. 候选与结论（第二轮复核）

| 候选 | 固定版本 | 结论 | 关键证据 |
| --- | --- | --- | --- |
| `dotlottie-rs` 当前 Git 版本 | tag `v0.1.60` = `03cb06acb4e3d0b0b755a36dbfa2bfbefed35a8a`；内置 ThorVG 子模块 `589bc4120f2097fb1b135e552c2ef39f6581612b`（1.1.3） | **可用**（受控指定帧渲染成立），但**不作为生产路线**：控制边界反而更宽 | §4（版本/构建/接口）、§3.5（同条件矩阵逐字节一致）、§5.3（`file-io` 无法关闭） |
| `thorvg-sys` 0.4.0（vendored ThorVG 1.1.2） | `0.4.0+thorvg-1.1.2` | **维持采用** | 同一矩阵逐字节一致；`file-io` 可关闭并在引擎层生效；无第二播放器/资产解析面 |
| `thorvg` 0.6.0 安全包装 | `0.6.0` | 不使用（第一轮结论仍成立） | `Picture::duplicate()` 切断 `Animation` 与画布联动 |

第一轮把 `dotlottie-rs` 记为「拒绝」，依据是 crates.io `0.1.0-alpha.1` 构建期强制 Conan 且 API 只有完整播放器。
**该依据对当前 Git 版本不成立**：`0.1.60` 的 build script 已无 Conan 依赖，直接在本仓库同一条 MSVC 工具链下
静态编译内置 ThorVG 子模块并成功构建；低层 `TvgRenderer`/`TvgAnimation` 也足以完成受控指定帧渲染。
当前结论的排除理由是*控制边界与依赖成本*，不是「无法使用」。

`dotlottie-rs` 仍未以 `0.1.60` 发布到 crates.io（`cargo info` 只解析到 `0.1.0-alpha.1`），所以任何采用都必须
是 Git 依赖或自行 vendor。

## 3. 引擎行为实测

fixture 为 64×64、`fr=30`、`op=60`：不透明白底或 50% 红底（Lottie 数组顺序在前者在上，故移动层写在 `layers[0]`）
+ 16×16 绿方块，位置 `x` 从 8 线性动画到 40。

### 3.1 帧推进、seek 与确定性（两轮一致）

```text
frame=0  green=256 min=(0,0)    p00=[0,255,0,255]
frame=15 green=256 min=(8,0)    p00=[255,0,0,255]
frame=30 green=256 min=(16,0)
frame=45 green=256 min=(24,0)
frame=59 green=256 min=(31,0)
-- 乱序 + 重复 --
59 -> min=(31,0)；3 -> min=(2,0)；59 -> min=(31,0)；3 -> min=(2,0)；3 -> min=(2,0)；0 -> min=(0,0)
-- 分数帧 --
0.0 -> (0,0)；0.5 -> (0,0)；1.0 -> (1,0)；1.5 -> (1,0)
-- 越界（钳制，不报错）--
60 -> (31,0)；61 -> (31,0)；-1 -> (0,0)
```

整帧序列的**全缓冲 FNV-1a 哈希**在两次独立进程运行中完全相同；乱序 seek、重复渲染与顺序渲染逐字节一致。
越界帧被**钳制**到端点：循环必须由项目自己的时间映射决定（Contract §12.5），不能交给库。
分数帧可用但生产不使用。

### 3.2 `set_frame` 的 `INSUFFICIENT_CONDITION` 语义（第二轮新增，影响重复渲染）

ThorVG `LottieLoader::frame()` 在 `fabsf(frameNo - no) <= 0.0009f` 时返回 false
（`deps/thorvg/src/loaders/lottie/tvgLottieLoader.cpp:391`），`Animation::frame()` 因此返回
`Result::InsufficientCondition`（`src/renderer/tvgAnimation.cpp:42-49`）。后果：

```text
首次 set_frame(0)              -> INSUFFICIENT_CONDITION（loader 当前帧本就是 0）
连续两次 set_frame(10)         -> 第二次 INSUFFICIENT_CONDITION
```

- 直接 `thorvg-sys`：C API 原样返回该码，现有 `native/movix_native/src/lottie.rs` 已按「非致命、继续 draw」处理，
  所以重复渲染同一帧在像素上正确。
- `dotlottie-rs`：`IntoResult` 把它映射为 `Err(TvgError::InsufficientCondition)`，**朴素调用方既无法渲染第 0 帧、
  也无法重复渲染同一帧**。必须自行把该错误当成功吞掉（本探测的 `Harness::frame` 就这么做）；像素仍正确
  （见 §3.5 的 `unchanged=true` 行）。

这是低层接口的**易用性差异**，不是能力缺失，但它说明「用 dotlottie-rs 就少踩坑」并不成立：仍要理解引擎语义。

### 3.3 透明与 alpha 约定（两轮一致）

`ABGR8888S`（straight alpha）输出：

```text
-- 透明背景（只有 mover）--
green=256 clear=3840 min=(16,0) p63=[0,0,0,0]

-- 半透明（base 50, mover 50）--
p00=[84,170,0,190] center=[255,0,0,127] corner=[255,0,0,127] hash=5d1a695f6d496925
```

独立解析 oracle：红底 50% 覆盖透明 → `(255,0,0,127.5→127)`；绿 50% 叠在 `a=0.5` 之上得
`A=0.75→190/191`、`R=(0.25×255)/0.75=85`、`G=(0.5×255)/0.75=170`。实测 `(84,170,0,190)` 与解析值
逐通道相差 ≤1（写回 rounding），判定为 straight-alpha source-over，无预乘污染。
缓冲为调用方提供的紧密打包 `u32` 数组（`stride` 以像素计），生命周期由调用方持有。

### 3.4 第一轮证据的更正（重要）

第一轮的 `tests/.tmp/12-lottie/probe/src/*` 中有两类 fixture 生成错误，导致三条结论不成立：

1. **feature fixture 是非法 JSON**。`feature_probe.rs` 的 `report("text-layer"/"expression"/"effect-layer"/
   "time-remap"/"track-matte", doc(&format!(... base_layer(1, false))))` 里 `base_layer(1, false)` 自带尾逗号，
   拼出的 `layers` 数组以 `,` 结尾；`perf_probe.rs` 的 512² doc 在第 14 行多一个 `}`（用 Python `json.loads`
   复现：`Expecting ',' delimiter: line 15 column 10`）。
2. 因此第一轮记的「文字/表达式/效果/时间重映射/轨道遮罩**在加载期被拒绝**（`INVALID_ARGUMENT`）」实际测的是
   **非法 JSON**，不是特性拒绝；「深嵌套预合成全部拒绝」同理。

第二轮的共享 fixture（`tests/.tmp/12-lottie-dotlottie-current/fixtures.rs`）由两个探测 crate 同时 `include!`，
每个文档先用 `json.loads` 验证过；用同一批文档重跑两条路线，结果逐字节一致（§3.5），说明差异来源是 fixture 而非引擎。

同时更正性能数字：第一轮的 `512² 0.19 ms/帧、1920² 2.46 ms/帧` 是在**未加载成功的空场景**上测的
（`render_threaded` 不检查 `tvg_picture_load_data` 返回值），量到的只是 `tvg_canvas_draw(clear=true)` 的清屏成本
（1 MiB / 14.7 MiB memset）。真实成本见 §7。

### 3.5 同条件矩阵：两条路线逐字节一致

同一批 20 个文档（45 行「文档 × 帧」输出），分别经 dotlottie-rs `0.1.60`（ThorVG 1.1.3，`tvg`+`tvg-cpu`）与
`thorvg-sys` 0.4.0（ThorVG 1.1.2，生产特性集）渲染，输出 `min_x/red/green/clear/整缓冲 FNV-1a` 后 `diff`：

```text
matrix-thorvg112-prod.log  vs  matrix-dotlottie160.log   -> 无差异（45 行全等）
```

| 文档 | 两条路线的实测行为（一致） |
| --- | --- |
| `baseline-mover` | 帧 0/15/29/30/45/59 位置 0→31 线性推进，`green=256 red=3840` |
| `time-offset-st30`（`st:30`） | 与 baseline **逐字节相同** → 引擎忽略 `st` |
| `time-stretch-sr2` / `sr0.5` | 与 baseline **逐字节相同** → 引擎忽略 `sr` |
| `time-remap-animated`（`tm` 0→2） | 与 baseline **逐字节相同** → 引擎忽略 `tm`，静默给出错误时间 |
| `track-matte-alpha`（`tt:1`） | `red=0 green=0 clear=0`（整幅蓝，遮罩未被应用）→ `tt` 被忽略，静默错画 |
| `text-layer-no-fonts`（`ty:5`） | 加载成功，文字不绘制（只剩底图）→ 静默丢内容 |
| `expression-position`（`"x":"..."`） | 加载成功，**整层丢失**（`red=3072`）→ 静默丢层 |
| `effect-layer`（`ef`） | 加载成功，按无效果正常绘制该层（`green=1024`）→ `ef` 被忽略 |
| `audio-layer`（`ty:6`） | 加载成功，不绘制 → 静默接受「带声音」的文档 |
| `image-missing-relative` / `image-existing-absolute` | 加载成功，层不绘制（无 png/jpg 解码器）→ 静默丢层 |
| `precomp-depth-2/4/6` | 加载并正确绘制内层 16×16 方块（`red=3840`）→ **深嵌套预合成可用**（第一轮「全部拒绝」是 fixture 错误） |
| `trim-paths` / `repeater` / `polystar` | 加载并生效（像素数与底图不同：2016 / 3856 / 3718） |
| `blend-mode-multiply`（`bm:3`） | 与普通 normal 绘制相同 → `bm` 被忽略，静默错画 |
| `gradient-fill`（`gf`） | 只出底图：**本 fixture 的 `gf` 参数不完整，未验证渐变是否可用** |

结论：**引擎不是控制边界的执行者**。它接受一批本项目首版不承诺的特性，并且是以「丢层 / 丢效果 / 错时间 / 错合成」
的静默方式接受。任何「引擎会替我们拒绝」的纵深防御假设都不成立，受控子集必须由 `movix.media` 的校验器拥有
（现状：`native/movix_native/src/lottie.rs` 的 `inspect` 已拒绝 `fonts`/`chars`/`ef`/`tm`/`au`/字符串 `x`/`ty:2,5,6`/`tt`/`st`/`sr`/外部资源，
见 §5.2 的缺口）。

## 4. `dotlottie-rs` 版本、依赖与接口核验

### 4.1 固定版本

```text
tag        v0.1.60  ==  03cb06acb4e3d0b0b755a36dbfa2bfbefed35a8a（也是当前默认分支 HEAD）
内置 ThorVG 子模块  589bc4120f2097fb1b135e552c2ef39f6581612b（meson version 1.1.3）
Cargo.lock         dotlottie-rs 0.1.60 source = git+https://github.com/LottieFiles/dotlottie-rs?tag=v0.1.60#03cb06ac...
```

验证依赖固定为 `git = "...", tag = "v0.1.60"`（等价于锁定上述 SHA），不使用 `main`。

### 4.2 构建：不再需要 Conan

```powershell
python tools/native/run_cargo.py build --release --manifest-path tests/.tmp/12-lottie-dotlottie-current/probe/Cargo.toml
# Finished `release` profile [optimized] target(s) in 1m 29s（首次，含 5 个 bin）
python tools/native/run_cargo.py build --release --bin dl-perf --target-dir .native-deps/target-dlfresh \
  --manifest-path tests/.tmp/12-lottie-dotlottie-current/probe/Cargo.toml
# Finished in 46.05s（干净 target dir，单 bin）
```

- build script 已无 `conan2`；ThorVG 1.1.3 由 `cc` 从仓库内子模块源码直接编译（`build.rs` 的 `mod thorvg`），
  与现有 `thorvg-sys` 用同一条 `LIBCLANG_PATH` + MSVC 约定。
- 真实构建依赖：MSVC C++ 工具链、`libclang`（bindgen 0.72）、内置 ThorVG 源码。**无需 CMake/Conan/meson。**
- 子模块由 cargo 在取 Git 依赖时一并取出（`~/.cargo/git/checkouts/dotlottie-rs-*/03cb06a/dotlottie-rs/deps/thorvg`，
  版本与上文 SHA 一致），因此 `cargo vendor` 能带上 ThorVG 源码：实测 `cargo vendor` 成功，`vendor/dotlottie-rs/deps/thorvg` 存在
  （vendoring 后 141 MiB，其中 dotlottie-rs + ThorVG 源 16 MiB）。
- `--offline` 重建实测成功（45.73s），即首次取源之后构建期不需要网络。

### 4.3 最小特性集与真实依赖图

```toml
dotlottie-rs = { git = "https://github.com/LottieFiles/dotlottie-rs", tag = "v0.1.60",
                 default-features = false, features = ["tvg", "tvg-cpu"] }
```

`default = ["dotlottie", "state-machines", "theming"]` 全部关闭，因此：

| 能力 | 是否编译进二进制 | 依据 |
| --- | --- | --- |
| `.lottie` zip 容器（`miniz_oxide`） | 否 | `dotlottie` 特性未启用 |
| 状态机 / 交互 / `OpenUrlPolicy` | 否 | `state-machines` 未启用（54 处 `cfg(feature = "audio")`、状态机模块整段 `cfg` 关闭） |
| 主题 / slot 主题 | 否 | `theming` 未启用 |
| 音频设备（`rodio`） | 否 | `audio` 未启用；`cargo tree` 无 rodio |
| 字体 / png / jpg / webp / 表达式 / 线程 | 否 | `tvg-ttf`/`tvg-png`/`tvg-jpg`/`tvg-webp`/`tvg-lottie-expressions`/`tvg-threads` 未启用 |
| GL / WebGPU 后端 | 否 | `tvg-gl`/`tvg-wg` 未启用 |

`cargo tree --edges normal` 的运行时依赖只有 `oorandom`、`rustc-hash`、`thiserror`（+ proc-macro 构建依赖）。
`minreq`/`zip`/`bindgen`/`cbindgen` 是 build-dependencies：`wgpu-native`、emscripten headers、`webgpu.h` 的下载全部
`cfg!(feature = "tvg-wg")` / wasm 分支内，本次构建没有产生 `~/.cargo/wgpu-native-cache`（实测不存在）。

注意：build script 无条件为所有非 wasm 目标定义 `THORVG_FILE_IO_SUPPORT 1`（`build.rs:380-382`），
**没有对应 feature 可以关闭**——见 §5.3。

### 4.4 库提供 vs 本项目必须启用

| 能力 | 库是否提供 | 本项目是否启用/接触 |
| --- | --- | --- |
| `Player`（自带 `tick(dt)` 驱动的播放语义、事件队列、loop/segment/tween） | 是（`tvg` 下始终编译） | **不使用**：只用 `TvgRenderer`/`TvgAnimation`；`Instant::now`/`SystemTime`/`thread::spawn` 在库源码中零出现（仅测试模块） |
| 音频层播放（`audio`） | 是（特性） | 不启用 |
| 状态机 / 交互 / URL 打开策略 | 是（特性） | 不启用 |
| 反序列化 `.lottie` 容器 | 是（特性） | 不启用 |
| `load_animation_path`（`std::fs::read_to_string`，`player.rs:1190`） | 是 | 不使用；字节仍只经 `load_data` |
| asset resolver（`install_asset_resolver` / `set_asset_resolver`） | 是 | 不安装（保持 `None`） |

因此「库带一个播放器」不等于「引入第二个播放 owner」：`Player` 的时间由调用方 `tick(dt)` 推进，本项目完全不用它。
`lottie.rs` 的 `render_frame(document, frame, size)` 形态可以直接映射到 `TvgAnimation::set_frame` +
`Renderer::{update,draw,sync}`，不需要 `Player`、时钟或音频设备。

### 4.5 最小受控调用链（实测可用）

```rust
let mut renderer = TvgRenderer::new(0);                        // tvg_engine_init(0)，进程内引用计数
renderer.set_sw_target(&mut buffer, size, size, size,
                       ColorSpace::ABGR8888S)?;                // 调用方缓冲 + 调用方尺寸
let mut animation = TvgAnimation::default();                    // tvg_animation_new
animation.load_data(&CString::new(json)?, &CString::new("lottie")?)?;   // 显式字节加载
animation.set_size(size as f32, size as f32)?;                  // 输出缩放
renderer.push(Drawable::Animation(&animation))?;                // tvg_canvas_add

// 每一帧，完全由调用方指定：
animation.set_frame(frame)?;                                    // 忽略 InsufficientCondition
renderer.update()?; renderer.draw(true)?; renderer.sync()?;      // CPU RGBA 就绪
```

- 无播放器时钟、无自动播放、无独立音频设备，库不决定节目时间。
- 输出语义与现有 `lottie.rs` 相同：紧密打包、straight alpha、CPU 可读 RGBA（§3.3）。

### 4.6 许可与分发

| 组件 | 许可 | 说明 |
| --- | --- | --- |
| `dotlottie-rs` | MIT | 与项目 `LGPL-2.1-or-later` 兼容 |
| ThorVG（子模块 1.1.3） | MIT | 静态编译进扩展，无新增运行时 DLL |
| `oorandom` / `rustc-hash` / `thiserror` | MIT / MIT/Apache-2.0 | 运行时依赖 |

分发要求与现路线相同（随包提供许可与版权声明），但源码来源从 crates.io 包变成 Git 仓库 + 子模块。

## 5. 受控边界

### 5.1 引擎层已实测的行为

见 §3.5 矩阵。要点：引擎会静默接受 `st`/`sr`/`tm`/`tt`/`ef`/`bm`/文字层/表达式/音频层/图片资源，
并以丢层、丢效果、错时间或错合成的方式继续出图；越界帧被钳制；非法 JSON 才给出 `INVALID_ARGUMENT`。

### 5.2 谁的边界（现状与缺口）

字节闸门由 `native/movix_native/src/lottie.rs` 的 `inspect` 拥有（拒绝 `fonts`/`chars`/`ef`/`tm`/`au`/字符串 `x`/
`ty:2,5,6`/`tt`/`td`/`st`/`sr`/外部或内嵌资源/未支持形状与层类型）。

**实测发现一个缺口**：`bm`（层混合模式）非 0 时引擎**静默忽略并正常绘制**，而校验器目前不检查 `bm`
（`grep '"bm"' native/movix_native/src/lottie.rs` 只出现在测试 fixture 中）。首版有两种收口方式：拒绝 `bm != 0`
（`lottie_feature_unsupported`）或明确接受「`bm` 被视为 normal」。**本任务不修改生产代码，缺口留给消费者接线批次**。

### 5.3 是否存在绕过字节闸门的自动资源加载路径

是——但**两条路线的暴露面不同**，这是本轮唯一一条明确区分二者的控制边界差异：

| | `thorvg-sys`（生产特性集） | `dotlottie-rs` 0.1.60（`tvg`+`tvg-cpu`） |
| --- | --- | --- |
| `THORVG_FILE_IO_SUPPORT` | **未定义**（`file-io` 特性未启用；生成的 `config.h` 中无该宏） | **无条件定义 1**（`build.rs:380-382`，非 wasm），无特性可关 |
| `tvg_picture_load(存在的绝对路径)` | `TVG_RESULT_NOT_SUPPORTED`（路径加载代码被编译掉） | `TVG_RESULT_INVALID_ARGUMENT`（路径加载代码存在并执行） |
| `assets[].p` 相对路径基准 | 不适用 | `rpath` 为 null 时 `dirName = "."`（`tvgLottieLoader.cpp:224`），即**相对进程工作目录** |
| 实测能否真的把外部文件画出来 | 否 | 否（本探测未能构造出成功用例；`.json` 资产只得到空画布） |

结论：**能证明的是「代码路径存在 vs 被编译掉」，不能证明可利用的外部读取图元**。既不能把 `file-io` 缺失的
保证写进 dotlottie-rs 路线，也不应对外宣称后者有可复现的文件读取漏洞。生产含义：
现路线在引擎层就没有打开文件的代码；换到 dotlottie-rs 会把这条路径重新编进扩展，唯一的防线是我们自己的校验器。

图片/字体/表达式/音频均由上面的特性集与校验器双重排除；网络引用在当前特性集下无解析器（`Player` 的
`asset_resolver` 不安装）。

## 6. 并发：一次通过不等于线程安全

相同 fixture（64×64 doc，2 层），每线程自建 canvas/缓冲，`tvg_engine_init(0)` 单线程引擎：

| 探测 | 参数 | 结果 |
| --- | --- | --- |
| `thorvg-sys` 1.1.2，engine 一次 init | 512² × 4 线程 × 40 帧，20 个独立进程 | **2 次崩溃**（空日志/`Segmentation fault`，exit 127 / 139） |
| `thorvg-sys` 1.1.2，每线程 init/term | 512² × 4 线程 × 20 帧，10 个独立进程 | **2 次崩溃**（exit 139） |
| `dotlottie-rs` 0.1.60（ThorVG 1.1.3） | 512² × 4 线程 × 40 帧，20 进程 | 0 次崩溃 |
| 同上 | 512² × 8 线程 × 40 帧，20 进程 | 0 次崩溃 |
| 同上 | 1024² × 16 线程 × 30 帧，15 进程 | 0 次崩溃 |
| 同上（每次迭代新建/销毁 harness，跨线程 init/term） | 512² × 12 线程 × 20 帧，15 进程 | 0 次崩溃 |
| 同上 churn，4 线程 | 512² × 4 线程 × 20 帧，10 进程 | 0 次崩溃 |
| `dotlottie-rs` 串行对照 | 512² × 8 × 40，5 进程 | 0 次崩溃 |

**不做线程安全结论。** 差异至少有三种可能原因（ThorVG 1.1.2→1.1.3 的修复、dotlottie-rs 对 init/term 的串行化、
两路线装载参数不同），本任务没有把三者分离，因此有效结论只有两条：

1. 现路线「多线程同时向两张画布栅格化会原生崩溃」在 1.1.2 上**可复现**（2/20、2/10），生产必须继续串行化。
2. `dotlottie-rs` 在本轮 80 次并发进程里没有崩溃，**不足以**据此放宽互斥量。ThorVG 1.1.3 的
   `993a4751 "api: serialize engine initialization and shutdown"` 只给 init/term 加了锁，并在源码里留下
   `// TODO: TaskScheduler would hinder multithreaded use of ThorVG.`——即官方仍不承诺多线程多画布使用。

互斥范围保持现状：一个进程内互斥量串行所有触及引擎的操作（生命周期、画布、加载、逐帧栅格）。
串行代价见 §7（512² 单帧 0.23 ms，远低于原生崩溃风险）。

## 7. 性能（受控探索，不是产品承诺）

release 构建，同一 fixture（64 units 文档放大到目标尺寸：满幅不透明底层 + 16×16 移动方块），200 帧 × 3 次重复，
先加载后计时，两种口径分别记录「含 RGBA 拷出」与「仅 update/draw/sync」：

| 输出尺寸 | `thorvg-sys` 1.1.2 raw | `dotlottie-rs` 1.1.3 raw | 含拷出（两条路线） |
| --- | --- | --- | --- |
| 512² | 0.231 / 0.238 ms | 0.234 / 0.252 ms | ≈1.47 ms |
| 1080² | 0.970 / 1.084 ms | 1.003 / 0.976 ms | ≈6.45 ms |
| 1920² | 3.254 / 3.486 ms | 3.174 / 3.268 ms | ≈20.6 ms |

加载（`inspect` 之外只算 `load_data + set_size + push`）≈0.08–0.10 ms，两条路线相同。

- 引擎成本随覆盖面积增长，且**大部分是 `draw(clear=true)` 的清屏**（1920² 一幅 RGBA 约 14.7 MiB）。
- 「含拷出」一列的大头是探测代码逐字节 `Vec<u8>` 转换（14.7 MiB/帧），不是引擎；真实实现应直接消费 `u32`
  缓冲或做一次批量 `copy_nonoverlapping`。
- 第一轮 `0.19 / 2.46 ms` 的数字对应空场景清屏（§3.4），不可再用作「逐帧栅格很便宜」的依据。

## 8. 构建与集成成本

| 项 | `thorvg-sys` 0.4.0 | `dotlottie-rs` 0.1.60（min 特性） |
| --- | --- | --- |
| 干净 release 构建 | 27.25s | 46.05s |
| 源码来源 | crates.io 包（自带 vendored ThorVG 1.1.2，29 MiB） | Git 仓库 + ThorVG 子模块（16 MiB 源码；clone 30 MiB） |
| 构建工具 | `cc`、bindgen | `cc`、bindgen 0.72、cbindgen、`minreq`、`zip`（下载分支在本特性集下不执行） |
| 引用方式 | crates.io 精确版本 `=0.4.0` | Git tag（crates.io 无 0.1.60）+ 子模块 SHA |
| 离线复现 | `cargo vendor` 常规 | 实测 `cargo vendor` 成功且含 ThorVG；`--offline` 重建成功 |
| 未公开接口/fork/补丁 | 不需要 | 不需要（全部为 `pub` 低层 API） |
| 运行时依赖 | 无（只静态链 ThorVG） | + `oorandom`/`rustc-hash`/`thiserror` |
| 运行时 DLL | 无 | 无 |
| `file-io` | 可关闭（已关闭） | 无法关闭 |
| 与 `lottie.rs` 接线改动 | 0（现实现） | 需替换 `inspect` 之外的渲染层：`tvg_*` C 调用 → `TvgRenderer`/`TvgAnimation`，并自行吞掉 `InsufficientCondition`；`inspect` 校验器可原样保留 |

## 9. 结论

**A. 当前固定版本能否实现受控指定帧渲染？** 能。`v0.1.60`/`03cb06ac`、`tvg`+`tvg-cpu`、无需 Conan、无需未公开接口；
`TvgAnimation::set_frame` + `Renderer::{update,draw,sync}` 即可由调用方决定帧与尺寸，输出 CPU straight-alpha RGBA，
与现路线逐字节一致。唯一接口毛刺是重复帧/第 0 帧返回 `InsufficientCondition`，需调用方按非致命处理。

**B. 是否引入第二时钟、音频 owner 或不受控资源读取？** 不需要，也不会自动引入：`Player`/时钟/音频/状态机/容器
都不在本探测的特性集内，库源码无墙钟与线程。但 `THORVG_FILE_IO_SUPPORT` **无法关闭**，会把路径加载能力编进扩展，
把「不读外部资源」完全托付给我方校验器。

**C. 相比直接 `thorvg-sys` 减少了哪些维护成本、增加了哪些限制？** 减少：ThorVG 源码获取/版本跟随、C API 生命周期与
typed 错误的样板、未来若要音频/状态机时的增量成本。增加：Git+子模块依赖（crates.io 无稳定版）、多一层薄封装仍需
自己吞 `InsufficientCondition`、多 3 个运行时 crate、构建多 19s、以及失去 `file-io` 关闭开关。

**D. 两条路线是否使用不同 ThorVG 版本，差异是否影响比较？** 是：1.1.2（`thorvg-sys`）对 1.1.3（`dotlottie-rs` 子模块
`589bc41`）。在**全部实测行为上不影响比较**：20 个文档 × 45 行输出逐字节一致，帧序列全缓冲哈希一致，性能相同。
唯一观察到的差异在并发稳定性（§6），未归因，不作为选型依据，也不改变「必须串行化」的结论。

**E. 推荐哪条路线，什么条件下重新评估？** 维持**直接 `thorvg-sys` + 自持薄封装**。排除 dotlottie-rs 的理由是控制边界
（`file-io` 不可关、多出的播放器/资产解析面）与依赖成本（Git+子模块、无 crates.io 稳定版），而不是「不能用」。
重新评估的条件：

1. `dotlottie-rs` 提供 `tvg` 下关闭 ThorVG `file-io` 的开关，或按特性拆分出只含 loader 的最小 crate；
2. 以非 alpha 版本发布到 crates.io 并接受独立的可审计版本 pin；
3. 上游把 ThorVG 升到官方明确支持多画布并发的版本，且我们能用同一 fixture 证明并发安全；
4. 本项目确需 `.lottie` 容器、音频层或状态机，且这些能力的产品 owner 已 Accepted。

## 10. 未覆盖与剩余限制

- 未验证：真实受控资源（社区 `.json` 贴纸）批量兼容性、渐变 `gf`/`gs` 的像素正确性（本 fixture 参数不完整）、
  深嵌套预合成的深度上限、GPU 后端、长时间内存驻留曲线、物理 GUI 呈现与 DPI。
- 未做：把 `file-io` 缺失写进 Contract 之外的位置、`bm` 缺口的生产修复（缺陷已登记，属消费者批次）、
  三者分离的并发归因实验。
- 性能只作受控探索，不构成产品性能承诺；正式物理 Windows GUI/DPI、严格 present 与性能门仍按根规则 `DEFERRED`。
- 代表社区文件抽查（第一轮 §3.3c）仍只有一次性证据，未入库为 fixture。

## 11. 临时产物与清理

保留（结论可复现所需）：

```text
tests/.tmp/12-lottie-dotlottie-current/fixtures.rs        # 两路线共享的受控文档矩阵
tests/.tmp/12-lottie-dotlottie-current/probe/             # dotlottie-rs 探测 crate（controlled/features/stability/threads/perf/asset）
tests/.tmp/12-lottie-dotlottie-current/thorvg-probe/      # 生产特性集 thorvg-sys 探测 crate（matrix/perf/fileio/asset）
tests/.tmp/12-lottie-dotlottie-current/dotlottie-rs/      # v0.1.60 源码 clone（含子模块，用于引用源码行号）
tests/.tmp/12-lottie-dotlottie-current/assets/            # external.json / old-perf-doc.json 等输入
tests/.tmp/12-lottie-dotlottie-current/*.log              # 各探测与并发运行输出
tests/.tmp/12-lottie/probe/                               # 第一轮探测 crate（本轮新增 dump/matrix/threads/file-io bin）
```

已清理：`vendor/`（141 MiB）与 `.native-deps/target-{dlfresh,dloffline,fileio}`（约 717 MiB 可重建缓存）。
`tests/.tmp/12-lottie/` 整体仍按第一轮说明保留到 `lottie.rs` 覆盖同一组 fixture 之后。
