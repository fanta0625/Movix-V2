# 2026-09-13 缺失 pixel aspect ratio 视频导入人工验收

状态：A01 已由用户提供的正式 `movix --debug` Windows 日志通过；A02–A06 未实际
执行，保留未执行。

覆盖问题：视频流缺失 `pixel_aspect_ratio`（容器/VUI 未声明 sample aspect
ratio）导致合法媒体被 `media_probe_failed` 拒绝导入。

- 触发文件：`C:\Users\xin\Videos\474992de886e1fa58fc15a3e3449f373.mp4`
- 旧失败：`media-import code=media_probe_failed reason=probe_failed stream=0` /
  `message=video stream pixel_aspect_ratio is unavailable`
- owner Contract：`docs/media/MEDIA_PROBE_IMPORT_V0_1.md` §4.5（本次新增）、
  `docs/media/EXPECTED_MEDIA_BASELINE_V0_1.md` §6.5

## 修复决定

`pixel_aspect_ratio` 不是当前支持范围的必需物理事实。probe Contract（§4、§7）
要求可可靠建立的是 presentation timing 与 display transform，并没有 PAR 缺失的
错误码，probe DTO 也把 PAR 建模为可选。持久 Core baseline 仍要求 video PAR 为
正有理数。AVFormat 与 `av_guess_sample_aspect_ratio` 在无法判定时都返回未定义
`0/1`，因此由 media observation owner 明确采用“未声明 SAR ⇒ 方像素 `1/1`”的
Movix 规范化政策，显式非 `1/1` 值逐值保留。未改动 Core、Project JSON、
preflight 或编辑事务。

## 正式入口命令

```powershell
Set-Location 'E:\projects\Movix-V2'
movix --debug 2>&1 | Tee-Object -FilePath .\movix-debug.log
```

导入：

```text
C:\Users\xin\Videos\474992de886e1fa58fc15a3e3449f373.mp4
```

## 正式 Windows 日志证据（用户提供）

`movix-debug.log`，run=`4d4e08a2b69841d19c6e2ef3918c228e`：

```text
media-import run=4d4e08a2b69841d19c6e2ef3918c228e ordinal=6 ... source=media_import category=media_import_review phase=probe lifecycle=ready late_discarded=false origin=media_import_review_dialog review=media-import-review-c1a3e867332d41d880e5598419f8aaa1 item=asset-1076623934194998b3bbebcb51040ff5 asset=- code=media_probe_succeeded reason=probe_succeeded stream=-
media-import-source file=C:\Users\xin\Videos\474992de886e1fa58fc15a3e3449f373.mp4
media-import run=4d4e08a2b69841d19c6e2ef3918c228e ordinal=7 ... source=media_import category=media_import_review phase=commit lifecycle=committed late_discarded=false origin=media_import_review_dialog review=media-import-review-c1a3e867332d41d880e5598419f8aaa1 item=asset-1076623934194998b3bbebcb51040ff5 asset=asset-1076623934194998b3bbebcb51040ff5 code=media_import_confirmed reason=import_confirmed stream=-
```

- `code=media_probe_succeeded`（phase=probe lifecycle=ready）取代了旧的
  `media_probe_failed`；
- `code=media_import_confirmed`（phase=commit lifecycle=committed）证明导入
  已在正式 Project 事务中提交；
- 日志中没有 `media-import-chain`/`media-import-frame`，即本次无 traceback；
- 同一 run 的 ordinal=11 为 `event=runtime_stopped`，会话正常结束。

同一次验收中第二个文件 `C:\Users\xin\Videos\81dd3f55cf0f1aa0c3e189f79518d288.mp4`
也以 `media_probe_succeeded` + `media_import_confirmed` 正常导入。

`movix-debug.log` 只是本机诊断产物，不暂存、不提交。

## 自动证据（本分支在修复后另行运行，作为回归对照）

真实文件经正式 Import Review 使用的同一 `_probe_path ->
probe_local_media(FULL_SCAN) -> adapt_probe_to_expected_media_baseline` 路径：

```text
status: _ReviewStatus.SUCCESS
error: None
exception: None
sig 0 StreamKind.VIDEO PAR= 1   (480x270, 25fps CFR)
sig 1 StreamKind.AUDIO PAR= None
```

回归 fixture：`tests/fixtures/media/video_missing_sar.mp4`（25fps H.264，无
VUI/容器 SAR；PyAV 报告 `None`）。自动测试断言 probe、baseline 与 Import
Review 均规范为 `1/1`。

## 人工交互清单

| 编号 | 步骤 | 预期可见结果 | 结果 |
| --- | --- | --- | --- |
| A01 | `movix --debug` 启动后经 Media Panel `Import Media` 选择上述文件并确认 | 文件进入 review 成功项并可提交；不再出现“媒体检查失败；请重试该文件”；`movix-debug.log` 出现 `code=media_probe_succeeded` 与 `media_import_confirmed`；无 traceback 且以 `runtime_stopped` 结束 | ☑通过 □失败 □未执行（依据上方正式日志） |
| A02 | 导入成功后从 Media Panel 按住该 Asset 拖到 Timeline 可见轨道并释放 | 生成对应 Clip；ghost 与最终落点一致；无第二可见卡；无 traceback | □通过 □失败 ☑未执行 |
| A03 | 在 Media Panel 双击该 Asset 打开 Source Monitor | Source Monitor 正常解码/逐帧导航；无“流媒体检查失败”类文案 | □通过 □失败 ☑未执行 |
| A04 | 损坏容器（只保留头部字节的 `.mp4`）执行 Import | 仍显示既有“容器无法打开/解码失败”类文案；`--debug` 出现原始 typed code 与
`media-import-chain`/`media-import-frame` | □通过 □失败 ☑未执行 |
| A05 | 检查窗口、控制台与日志 | 无 traceback；`%LOCALAPPDATA%\Movix\Logs\movix.log` 不含完整路径/异常；`movix-debug.log` 允许含完整路径与异常 | □通过 □失败 ☑未执行 |
| A06 | 导入失败或取消后检查工程状态 | Project/history/dirty/revision 零副作用 | □通过 □失败 ☑未执行 |

UI 文案预期：该文件修复后正常导入，不应出现“媒体检查失败；请重试该文件”。本次
未新增任何用户可见文案，也未修改既有翻译，因此不需要重建 `.qm`。

## 自动化回归（本分支运行）

```text
tests/media + tests/preflight + Import Review            356 passed
tests/core + tests/app + tests/program + tests/editing
    + tests/test_application_entry.py                  2224 passed, 1 skipped
UI（Import Review / Media Panel / Relink / Replace /
    Reselect / Source Patch / 拖放 / Append / Insert /
    Overwrite / i18n）                                   136 passed
```

`tests/ui/test_qt_workspace_commands.py::test_product_preview_slider_seek_uses_latest_release_and_exact_current_tab`
当前失败；已核实该测试在恢复“修复前 media 源文件”后仍以相同方式失败，属本次
改动之外的既有工作区失败，不代表本修复回归。

## 累计延期项

- A02–A06 尚未在正式入口执行；未执行项保持未执行，不伪造通过。
- 条件项 A04 需要构造损坏容器；若不在正式入口执行则记录为未执行，不伪造通过。
