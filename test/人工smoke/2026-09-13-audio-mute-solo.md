# 2026-09-13 Audio Clip Mute / Track Mute / Track Solo 人工验收

状态：待测（DEFERRED：当前 SSH 环境无本地物理 Windows console）

本清单只使用正式 Windows 本地桌面与 `movix` 入口。SSH、远程桌面、offscreen
QTest 和测试窗口不能替代本次验收；当前环境把可见窗口、真实鼠标/焦点、native
dialog 与声音统一标为 `DEFERRED`。每项首次执行后填写结果；遇到异常先记录，不
要反复操作直到“碰巧通过”。

覆盖锚点：`AUD-REQ-028`–`AUD-REQ-043`、`AUD-REQ-095`、`AUD-REQ-043`、
`AUD-SC-007`–`AUD-SC-015`、`AUD-SC-028`、`TL-009`、`OPEN-029`、
`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`。

## 本轮用户正式入口人工确认（复合 Clip 集成，2026-09-29）

用户在本地物理 Windows console 通过正式 `movix` 入口确认：MEDIA 轨头“⋮”菜单的 Track Mute/Solo 切换与持久化在 v0.5 复合 Clip 工程上正确，菜单文案随状态更新。本项只覆盖相标题级 Mute/Solo 菜单与持久化，不包含多音频听音、Clip mute、mixer 或完整音频验收；其余项继续 `DEFERRED`。

## 交互约定

- 每个 Audio Track 头的“⋮”轨道菜单新增 `Mute Track`/`Unmute Track` 与
  `Solo Track`/`Unsolo Track`；linked A/V 视频轨头的伴随音频在同一菜单中按真实
  伴随成员给出 `Mute audio track (name)`/`Solo audio track (name)`。菜单行文字
  反映当前持久状态。
- 轨头出现 `M`（持久 mute）、`S`（持久 solo）与 `filtered`（被其他轨 solo
  派生筛除）指示；`filtered` 不写回该轨的 `muted`。
- Product > Edit 菜单新增 `&Mute/Unmute Audio Clip`：对当前选择解析出精确的
  Audio Clip 目标（linked video 卡解析到同一 pair 的 audio member），一次提交
  统一值；卡面出现 `MUTED` 指示。
- 以上全部是持久 Project/program mix：进入 history、dirty 与保存重开；与
  Preview Monitoring 的应用监听 mute 无关。
- 多贡献仍缺 mixer：任一时刻有两项及以上 audio contributions 时 Preview 与
  Export 在最终 preflight 明确阻塞，不会选择第一项或伪造混音。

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
   - **独立多音频轨**：`tests/fixtures/media/multi_audio_project.movix.json`
     （A1/A2 两条独立 Audio Track）。
   - **linked 多伴随**：`tests/fixtures/media/linked_av_project.movix.json`
     （同一视频轨上多个 linked pair，多个伴随音频）。
   - **独立音频 + 视频**：`tests/fixtures/media/independent_audio_project.movix.json`。
4. 启动正式入口：

   ```powershell
   movix tests/fixtures/media/multi_audio_project.movix.json
   ```

   记录：工程路径：__________ 版本：__________ 日期/操作者：__________

## 验收用例

### A01 Track mute 持久化与可听结果

步骤：在 A1 轨头菜单点击 `Mute Track`，检查 A1 轨头 `M` 指示；播放含 A1/A2
的区间；再点击 `Unmute Track`。

预期：A1 的 `M` 指示出现；该轨节目贡献不可听，A2 不受影响；Track 结构、source
patch、track target、lock 与 sync lock 不变；解 mute 后恢复原 mix；每次成功
切换只增加一个 history entry 并 dirty。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A02 Track solo 与派生筛除

步骤：在 A2 轨头菜单点击 `Solo Track`；观察 A1 轨头 `filtered` 指示；播放；
再点击 `Unsolo Track`。

预期：只听到 A2 中未被 mute 的内容；A1 显示 `filtered` 而不是持久 mute；
清除 solo 后 A1/A2 恢复；不改变任何 `muted` 值。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A03 多个 solo 的加法组合

步骤：依次对 A1、A2 点击 `Solo Track`；打乱点击顺序重试。

预期：两条轨道同时可听；结果不依赖最后点击或 Track 顺序；每次操作各一个
history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A04 mute 优先于 solo，且解除任一状态不重置其他

步骤：让 A1 同时 `Mute` 与 `Solo`，另有一条 solo Track；先解除 A1 mute，再解除
A1 solo。

预期：A1 同时显示 `M` 与 `S` 但不可听；两个持久状态都保留；解除 mute 后 A1 因
仍 solo 而可听；解除 solo 不改变 `muted`；不把派生筛除写回其他 Track。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A05 空 Audio Track solo

步骤：用轨道菜单 `Add Audio Track` 新增一条空 A3；对 A3 点击 `Solo Track`。

预期：A3 无内容但 `S` 指示出现；其他所有 Audio Track 显示 `filtered` 且节目为
规范静音；清除 A3 solo 后恢复。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A06 Clip mute（独立 Audio 与 linked 卡面）

步骤：选中一条独立 Audio Clip，使用 Product > Edit 的
`Mute/Unmute Audio Clip`；再选中一张 linked composite card，使用同一动作。

预期：只有该 Audio Clip（linked 时精确是其 audio member）出现 `MUTED` 且不可
听；video 成员、link、source/timeline range、相邻内容与其他 mix 意图不变；再
执行同一动作解除；每次一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A07 多伴随音频成员精确定位

步骤：打开 `linked_av_project.movix.json`；在视频轨头菜单分别对第一条与第二条
伴随音频点击 `Mute audio track (...)`。

预期：只有被选中的那条伴随音频的 `muted` 变为 true；未选中的伴随音频与
companion-only 轨道不变；不默认操作第一条伴随轨；video-only Clip 没有虚假
Audio 控件。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A08 Track lock 拒绝与解锁恢复

步骤：锁定 A1；尝试 A1 的 mute、solo 与 A1 Clip mute；解锁后重试。

预期：锁定时所有持久 Audio mix 修改在 Project 之前被结构化拒绝（状态栏可见
原因），Project/history/dirty/revision 与 selection 不变；锁定本身不静音；解锁
后原 mix 仍在且可修改。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A09 Undo/Redo、Save/Reopen 与多标签隔离

步骤：设置 A1 mute 与 A2 solo，Undo 一次、Redo 一次；Save 后重开；打开两个
标签设不同 mix 并来回切换。

预期：Undo/Redo 恢复精确持久状态并刷新 Program；重开恢复最近保存 mix；每个
标签保留自己的 mute/solo，不把前台标签状态复制到其他标签；应用监听 mute 不
受影响。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A10 结构编辑后状态保持

步骤：对已 mute 的 Audio Clip 执行 split、trim 与跨 Audio Track move；观察
结果卡面与轨头。

预期：split 两侧继承静态 Clip mute；trim/move 不重置 Clip mute；Track solo
不因 Clip 结构编辑改变；每次结构操作仍各一个 history entry。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A11 多贡献能力边界（不得写成“已听到混音”）

步骤：让同一时刻有两条及以上可听 Audio contributions（例如 A1/A2 都不 mute、
不 solo）；点击 Program Play；再执行 Export。

预期：Preview 与 Export 在启动前以稳定错误明确阻塞多贡献区间，**不会**选择
第一条、顺序播放、静默丢弃或伪造混合声音；把范围降为一项后两端可执行，降为
零项得到规范静音；不产生 decode failure 假错误。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A12 视觉与控制台检查

步骤：检查窗口标题、轨道头/卡面文字与表格线、选择高亮、菜单可操作性；查看
console 是否有 traceback 或未处理异常。

预期：`M`/`S`/`filtered`/`MUTED` 指示清晰且不遮挡轨道名；无 traceback；无
第二个 translator、无第二可见卡或重复 Audio 命中面。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

## 累计延期项

- 本清单全部用例在 SSH/offscreen 下不执行；等待用户明确本地物理 Windows
  console 可用后，集中执行并逐项填写。
- `A11` 的人工预期是“明确阻塞”，不是“已听到混合声音”；mixer 真实执行仍属
  `FRONTIER-MIXER-DSP-OWNER-001`，不在本批。
- Video Visible、Clip solo、level/pan/meter/channel mapping、应用监听 volume/
  mute 重设计与打包发布不属于本清单。
