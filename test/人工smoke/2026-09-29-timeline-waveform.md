# Timeline 音频波形 正式 Windows 物理 console 人工验收（DEFERRED）

状态：**DEFERRED**。本项在本轮只完成自动验证；正式 `movix` 可见窗口、物理鼠标/hover/焦点、DPI、RHI 与声音证据
必须在本地 Windows 物理 console 上由用户执行本清单后才可逐项转 `PASS`。offscreen/SSH 通过不替代本证据。

## 前置

- 本地 Windows 物理 console（非 SSH、非 RDP、非 offscreen）。
- 已安装 `.[desktop-preview]`（PySide6 + PyAV）。
- 建议 fixture：包含 linked A/V 与独立 Audio Clip 的已保存工程；如需最小复现，可用
  `tests/fixtures/media/linked_av_project.movix.json` 或把 `av_sync_preview.mp4`（含 48kHz 音频）导入后：
  1. 拖入一个 linked A/V 素材（生成 V1 + A1 单卡）；
  2. 在 A2 独立拖入一个 Audio-only Clip；
  3. Save，得到本清单用的 `waveform-workspace.movix`。
- 正式命令：

  ```powershell
  movix
  movix PATH_TO_PROJECT
  ```

## 交互清单

| 编号 | 能力 / 步骤 | 预期可见结果 | 证据边界 |
| --- | --- | --- | --- |
| W01 | 打开含 linked A/V 的工程，等待影片带出现 | linked composite card 仍为**一张卡**，影片带为全卡背景；下部约 40% 可用高度出现**连续填充**单边峰值包络（在标准 64px 轨高下波峰高度>=20px），基线靠下、只向上展开；静音线清晰可辨，不遮挡边框/文字/拉手 | 单边外观与层级 |
| W02 | 对含明显正负不对称与负向瞬态的素材（如独立音频）观察双边 | 独立 Audio Clip 卡在可用区域内以**水平中线**绘制上下双边，`min`/`max` 不对称；负向瞬态有可见高度，未被裁掉；波形颜色与 `audio_clip` 卡背景对比清楚 | 双边外观、负向瞬态与对比 |
| W03 | 放置一段真实静音的音频 Clip | 显示**平线**（独立 Audio 为中线，linked 为下缘基线，且基线落在可见裁剪区域内、不被 1–2px 边框覆盖）；不是空白、不是随机波形 | 静音语义 |
| W04 | 对 offline / changed / 缺依赖媒体 | 显示诚实 `pending`/失败占位（基线处中性/error 虚线短标记），**不显示为静音平线、不显示为 ready**；`pending`/`failed` 与真实静音一眼可分 | 失败诚实性 |
| W05 | Product > Edit > Unlink Audio and Video，再 Undo | Unlink 后原卡展开为两张：Video 卡不再有 linked 单边，独立 Audio 卡切换为**双边**；Undo 后重新组合为单卡**单边**；声音与内容不变 | 单边↔双边切换 |
| W06 | Unlink/Undo 前后观察是否重新解码 | 切换应瞬时完成，不出现重新加载闪烁；波形数值与切换前一致 | 仅呈现方式变化不重解码 |
| W07 | 连续 `+`/`-` 缩放，并按住拖动水平/垂直滚动条 | 波形随缩放重新聚合、尖峰不消失；滚动期间不出现整卡波形闪失（全 ready→pending→ready） | zoom/scroll 稳定性 |
| W08 | 对独立 Audio Clip 右侧拉手向内 trim；对包含 `slip` 的手势（Ctrl+body） | 仍在范围内的峰值保持；越界区重新取样；节目位置/时长/声音正确；不改变 selection/playhead | trim/slip 复用 |
| W09 | Replace / Relink / Reselect 或修改磁盘文件后重开 | 旧波形失效并按新 revision 重建，绝不显示旧峰值冒充当前证据 | revision 失效 |
| W10 | 切标签、关闭标签、`movix --debug` 观察控制台 | 切标签后旧波形不复活；无 traceback | 生命周期与日志 |
| W11 | 同时存在影片带、波形、底部 V/A 状态标签、MUTE/LINKED 文字、selection/hover/rejection 边框与拉手 | 波形不遮挡 selection/hover/rejection 边框、文字与拉手；无整卡染色遮罩；card 几何与拖拽/trim 命中原样可用 | 层级与编辑几何 |
| W12 | 缩放/滚动/编辑/选择期间，核对 Project dirty 与 history | 波形生成不造成 dirty、不新增 history entry、不改变 revision | 派生状态边界 |

## 既有 filmstrip 待人工复验项

以下五项是先前已登记、仍待正式入口复验的 filmstrip 人工项，**不得**因本任务自动回归通过而自动改为 `PASS`：

- F-FAIL-01 蓝色遮罩；
- F-FAIL-02 selection 边框被画面遮挡；
- F-FAIL-03 编辑后未变化 Clip 图片丢失/重解码；
- F-FAIL-04 插入/编辑/选择时全部 card/sample delegate 重建；
- F-FAIL-05 按住拖动滚动条期间全部 Clip 变色。

复验步骤见 `test/人工smoke/2026-09-28-timeline-filmstrip.md`，可与本清单合并为一次集中正式入口验收。

## 结果记录

本轮返修（采样覆盖语义、精确边界取样、真实绘制与失败/静音区分，以及 linked 波形高度过小近乎不可见问题）新增/更新了上述 W01–W12 相关的自动回归，
但**不改变本清单的 DEFERRED 状态**：这些可见结果仍需在本地 Windows 物理 console 上由用户按本清单确认后逐项转 `PASS`。

### 本次人工 FAIL / 待复验项

- **W-FAIL-01**（对应 W01）：用户在正式 Windows 环境发现 linked A/V 卡内的音频波形只占很小的下缘区域（旧 1/4 且减 3px 后仅约 13px），实际观看近乎不可见。
  - **当前返修状态**：已在 `timeline_leaf.qml` 与快速适配器中修复，使 linked 波形使用卡片下部约 40% 可用高度，在标准 64px 轨高下波峰可用高度达到 26px（>=20px），更矮卡片安全夹取，基线仍落在卡内且真实静音线可见，自动化像素/几何回归全部通过。
  - **待复验聚焦步骤**：
    1. 启动正式 `movix`，打开含 linked A/V 素材的工程（轨高 64px）。
    2. 等待影片带与音频波形生成完毕。
    3. 观察 linked composite card 下部：确认波形清晰显著可读，占用卡片下部约 40% 高度（波峰高度明显大于之前约 13px 的细条，达到 20px 以上）。
    4. 观察卡片全背景的影片带，以及卡面文字（名称/LINKED/MUTE）、V/A 状态 chip、两端 trim 拉手和选中边框：确认波形未遮挡这些元素。
    5. 静音音频或静音段应显示清晰平直的基线，且位于卡底边框内上方。

每条记录：通过/失败、实际命令、屏幕尺寸与 DPI、`movix --debug` 控制台 traceback、失败时的最小复现步骤。
发现视觉或交互问题时先按当前阶段 bugfix 处理，并补对应自动回归。
