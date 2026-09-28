# 2026-09-13 Program Preview / Export 多音频贡献混音人工验收

状态：共享 Rust 音频 DSP 切换的本轮正式入口清单已由用户确认通过，范围见下节；其余未执行用例继续待验收。

版本与累计状态：本页确认只属于 V-audio（DSP 工作树基于 `68c8a17`，落为 `8c4d0af`）。后续 `ee4fde4`/`f9a085b`（Rust 最终帧 + 原生画布构图）与 `0c016d8`（changed media）不改变音频 owner，因此不推翻本页音频结论，但也**不自动覆盖** Canvas/PAR 与 changed media；当前里程碑的 2026-09-28 用户正式入口确认、复验项与物理指标状态见 [Preview 累计人工验收清单](2026-09-24-preview-hard-cut.md#累计人工验收清单)。下文本轮记录的 filmstrip 回归失败 `test_media_revision_change_drops_retained_images` 后来已由 `0c016d8` 修复；此处旧数字保留历史含义，不追溯改写。

## 共享 Rust 音频 DSP 切换复验

用户在 R1/R2/R3 返修回流后确认“人工测试通过了”。验证对象为基于 `68c8a178e57e2c9b0e0050e870b7aaa76ec50145` 的音频 DSP 工作树（已删除原生组合入口并修复音频权限错误分类）；agent 未独立目视或听取。

- 环境与入口：本地物理 Windows console、默认音频输出设备；`movix tests/fixtures/media/multi_audio_project.movix.json` 与 `movix tests/fixtures/media/preview_hard_cut_project.movix.json`。
- 已确认：A1+A2 连续声音、Pause/Resume、切点前后 seek/scrub、mute/solo 与单路对照、seek/EOS/静音语义；正式 Export 后回放与 Preview 主观一致；双源硬切无 stale/loading 闪烁、独立声音连续、主观 A/V sync；清单要求的控制台检查通过。
- 证据边界：只覆盖此次回流列出的操作，不把下方全部历史用例自动勾选通过；没有物理 present interval、设备延迟或资源峰值量化证据，不关闭完整 Audio/Preview/Export 产品门。
- 自动证据（复用返修交付）：Rust 75 passed；聚焦 193 passed / 5 skipped；公共导入与相关检查 575 passed；完整 pytest 4269 passed / 6 skipped / 1 failed，退出码 1。稳定失败为 `test_media_revision_change_drops_retained_images`；`test_program_preview_stays_inside_its_pane_across_dock_states[1024-680]` 在 HEAD 对照亦有波动，本轮全量通过。provider/build PCM hash 的 5 个 skip 不跳过契约 grid/count/覆盖断言。
- 集成状态：**集成未完成，不得合并或发布**。剩余 consumer/边界为最终视频帧接线及设备边界；既有 filmstrip 回归失败、offscreen 布局波动和视频打开权限分类问题继续跟踪。

以下为原始完整人工清单，未被上述有限复验覆盖的项目仍待执行。

本清单只使用正式 Windows 本地桌面与 `movix` 入口。SSH、远程桌面、offscreen
QTest、fake device 与自动 PCM 证据不能替代物理声音验收；仅能使用 SSH 时，可见窗口、
真实鼠标/焦点、native dialog 与声音标为 `DEFERRED`。每项首次执行后填写
结果；遇到异常先记录，不要反复操作直到“碰巧通过”。

覆盖锚点：`AUD-REQ-095`、`AUD-REQ-096`、`AUD-REQ-003`–`AUD-REQ-004`、
`AUD-SC-028`、`AUD-SC-029`、`AUD-SC-030`、`AUD-SC-035`、
`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`、[Audio Playback Resolution §14](../../docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md)。

## 交互约定

- 同一 Sequence 中任一节目时刻可听的全部 Audio Clip 形成有序 audio
  contributions；零项是规范静音，一项按精确 Audio Stream 执行，两项及以上由
  共享 `movix.media` mixer 在 unity 增益下求和。
- Clip mute、Track mute、Track solo 仍由 Program 唯一解释；mixer 不再筛选。
- 求和超范围时按输出采样格式饱和，不做整数回绕、不自动归一化、不加 limiter。
- Preview 与 Export 使用同一节目算法；应用级监听 volume/mute 只影响本地监听，
  不进入 Project，也不影响 Export。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标与键盘，并能听到系统声音。
2. 在仓库根目录确认版本和工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备可重建 fixture（均已在版本库中，无需临时文件）：
   - **多贡献主 fixture**：`tests/fixtures/media/multi_audio_project.movix.json`
     （A1 节目 [0,4) 使用 source [0,4)；A2 节目 [2,5) 使用 source [4.5,7.5)。
     重叠区间 [2,4) 内两条可区分：A1 在 2.0s/3.0s 有 1 kHz 短音，A2 在
     2.5s/3.5s 有 1 kHz 短音，因此可听到交错四次短音；重叠区同一时刻两项
     contributions 必须同时可听）。
   - **mute/solo 对照**：同一 fixture，A1/A2 轨头 `M`/`S`/`filtered`。
   - **多伴随对照**：`tests/fixtures/media/linked_av_project.movix.json`。
4. 正式入口（三种都必须可用，记录实际使用的入口）：

   ```powershell
   movix
   movix tests/fixtures/media/multi_audio_project.movix.json
   movix --debug tests/fixtures/media/multi_audio_project.movix.json
   ```

   记录：工程路径：__________ 版本：__________ 入口：__________
   日期/操作者：__________

## 验收用例

### A01 两条可区分音源同时可听

步骤：打开 `multi_audio_project.movix.json`，Program 定位到 2.0–4.0s，Play。

预期：能依次听到 2.0s（A1 短音）、2.5s（A2 短音）、3.0s（A1 短音）、3.5s
（A2 短音）；重叠区两项都发声；不是只听到第一条、不是两次相同音重叠成一次。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A02 求和音量（不是平均、不是静音）

步骤：把 Program 定位到 A1 与 A2 在 **同一时刻** 都有短音的位置（可临时用
Track 菜单对齐；或接受 fixture 中相邻短音），对比“只听 A1”“只听 A2”“两项同时”
的响度。

预期：两项同时明显比单项更响（约双倍幅度），不是与单项同响度（平均），也不是
静音或只剩第一项。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A03 单/多 Solo、Mute 与恢复

步骤：对 A1 点 `Solo Track`；清除后对 A2 点 `Solo Track`；再同时 solo A1+A2；
对 A1 点 `Mute Track`；最后全部恢复。

预期：单 solo 只听到该轨内容；多 solo 加法组合、不依赖点击顺序；mute 优先于
solo；去除 mute/solo 后恢复完整两项混合；每次操作一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A04 空 Track solo 与 Clip mute

步骤：`Add Audio Track` 新增空 A3 并 solo；清除后选中 A2 的一条 Audio Clip，
用 Product > Edit `Mute/Unmute Audio Clip`；再恢复。

预期：空 A3 solo 使其他轨 `filtered` 且节目为规范静音；Clip mute 只移除该
Clip 的贡献，另一轨仍可听；解除后恢复双项混合；不改变 link/range/lock。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A05 seek、gap、切点与 EOS

步骤：播放中 Seek 到重叠区中部；Seek 到重叠区之前（仅 A1）；Seek 到 A2 单独
区间 [4,5)；Play 到内容 EOS。

预期：每次 seek 后按新位置 fresh 混音，不回放旧位置声音；gap 与后段分别正确；
EOS 停止；无残留声音或旧 buffer 回放。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A06 Pause / Resume 与 scrub

步骤：重叠区 Pause，Resume；拖动/scrub Program playhead 经过重叠区；release。

预期：Pause 停声、Resume 从当前位置继续同一混合；scrub 静音；release 后恢复
既有意图；不产生 history/dirty。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A07 编辑后 fresh refresh、Undo/Redo

步骤：播放中改变 A1 mute 或移动一条 Clip 触发 fresh refresh；Undo；Redo。

预期：编辑后 Program 用 fresh mix 刷新并恢复 playing 意图；Undo/Redo 得到对应
混合结果；旧 solo filter/旧 buffer 不回流。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A08 切标签、关闭与替换 source

步骤：A/B 两个标签各打开一个含多贡献的工程；A 播放中切到 B；切回 A；关闭 A。

预期：切标签立即停声并暂停旧标签；B 无 A 的声音；切回 A 保持 paused，不沿用
B 状态；关闭后无残留声音或迟到结果复活。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A09 实际 Export 后播放并核对全部贡献

步骤：对 `multi_audio_project.movix.json` 通过正式 Export 生成 MP4；用系统
播放器或常规播放器播放成片，检查 0–5s 的声音。

预期：导出文件中 2.0/2.5/3.0/3.5s 四处短音都在；重叠区为双项求和；时长与
Program 一致；不是只导出第一条或整段静音。

结果：□通过 □失败 □未执行
证据/备注（导出路径/大小/时长）：______________________________________

### A10 监听控制不影响 Export，启动后编辑不改变冻结任务

步骤：调整应用监听 volume/mute；启动 Export；导出过程中修改 A1 mute/移动 Clip；
再复位监听。

预期：监听 volume/mute 完全不改变成片；Export 继续使用启动时冻结的 Project 与
媒体 revision；Export 后当前 Preview 使用新编辑；Export 产物不受导出中编辑影响。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A11 不支持/失败必须明确提示

步骤：制造缺失或 changed 媒体（例如把 fixture 引用的 mp4 临时改名），尝试
Program Play 与 Export；恢复媒体后重试。

预期：启动前以稳定错误明确阻塞，不产生半成品、不把失败贡献补零继续“成功”；
恢复后可正常播放/导出。失败时 console 无 traceback；不做通用 SUPPORTED 宣称。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A12 视觉、artifact 与控制台检查

步骤：检查窗口、轨道/Clip、选择、菜单可用性；检查 Export 目标是否原子发布、
无 `.tmp` 半成品；查看 console 与 `movix --debug` 日志。

预期：UI 可正常操作；Export 目标为完整文件、无伪装成功的半成品；console 无
traceback；`--debug` 日志复用既有 Diagnostics grammar、无敏感路径泄漏。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 证据范围与累计 DEFERRED 项

- 自动证据（本批已执行，SSH 下有效）：`tests/media/test_audio_mix.py` 的合成与
  真实解码求和/饱和/block 独立/失败不补零；`tests/ui/test_qt_audio_playback.py`
  的多贡献 `PCMBuffered` 求和；`tests/export/test_pyav_export_backend.py` 的真实
  Export 编码前 PCM 等于逐项解码和；`tests/media/test_independent_audio_product_fixtures.py`
  的多贡献 Preview/Export final preflight READY。
- 以上自动证据不是物理声音证据，也不关闭完整 Audio / Preview / Export 产品门。
- 当前里程碑累计清单、版本归属、确认状态与物理指标状态统一见 [Preview 累计人工验收清单](2026-09-24-preview-hard-cut.md#累计人工验收清单)；本节不重复维护。
- SSH/offscreen 不执行物理验收；本轮用户确认的有限范围见本文“共享 Rust 音频 DSP 切换复验”，其余用例仍待正式入口逐项验收。
- 仍属 `DEFERRED` 的相邻范围：Video Visible、Track/master meter、Clip/Track
  level、pan/channel-intent 编辑 UI、fade/effect/limiter/normalization、speed/
  time-stretch、完整 Audio / Preview / Export Product 与发布门。
