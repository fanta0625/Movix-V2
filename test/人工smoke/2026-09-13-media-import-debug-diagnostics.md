# 2026-09-13 Media Import / Stream Probe Debug 诊断人工验收

状态：待测（DEFERRED：当前 SSH 环境无本地物理 Windows console）

本清单只使用正式 Windows 本地桌面与 `movix --debug` 入口。SSH、远程桌面、
offscreen QTest 和测试窗口不能替代本次验收；可见窗口、真实鼠标/焦点、native
file dialog 与 tee 终端统一标为 `DEFERRED`。每项首次执行后填写结果；遇到异常
先记录，不要反复操作直到“碰巧通过”。

覆盖锚点：`RDI-REQ-074`–`RDI-REQ-079`、`RDI-SC-037`–`RDI-SC-041`、
`MA-SC-020/021`、`MA-SC-042`–`MA-SC-050`、`RECOVERY_DIAGNOSTICS` Diagnostics
Debug profile；owner Contract 见
`docs/app/LOCAL_DIAGNOSTICS_RUNTIME_V0_1.md` §41
（`REVIEW-DESIGN-AND-IMPL-LOCAL-DIAGNOSTICS-MEDIA-IMPORT-REVIEW-001G4`）。

## 交互约定

- 唯一入口是 `movix --debug`；终端输出经 `Tee-Object` 写入 `movix-debug.log`。
- Media Import Review（Media Panel 的 `Import Media`）在 `--debug` 下，每个已
  决定的结果都投递一条 `media-import` 结构化诊断；普通模式下不写终端，只按既有
  file policy 写本机日志。
- UI 的中文错误文案不变；Debug 只新增同一 outcome 的 typed code、phase、
  lifecycle、reason、stream 与 asset/source 关联。
- `--debug` 的 Debug profile 按 §42 额外输出完整开发诊断：真实媒体路径、
  完整异常类型/message、cause chain 与 traceback frame；普通 File/View/Copy
  继续脱敏，不含路径、异常 message 或 traceback。
- Debug 仍会对 secret/token/credential 做行内过滤；不得出现完整 Project/JSON、
  AI 原文、media 字节、`repr`/`args`/`notes`/locals/source line。

## 开始前

1. 在本地 Windows console 登录并解锁，使用真实鼠标与键盘。
2. 在仓库根目录确认版本与工作区：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备测试输入（放在仓库 `tests/` 或本任务 `tests/.tmp/` 下，不使用仓库外
   临时路径）：
   - 正常视频：任一可被 PyAV 解码的 `.mp4`（例如
     `tests/fixtures/media/` 下已有样例，或自备短片）。
   - 损坏文件：复制正常 `.mp4` 后只保留前 64 字节。
   - 不支持的编码：一个只含 PyAV 不识别 codec 的容器；或使用测试
     `audio-only`/无受支持流样例。
   - offline：导入后重命名源文件，再对同一工程执行 Import/Reselect 或在
     Media Panel 中 Recheck。
4. 启动正式入口并按题目方式复现：

   ```powershell
   movix --debug 2>&1 | Tee-Object -FilePath .\movix-debug.log
   ```

   记录：版本：__________ 日期/操作者：__________

## 验收用例

### A01 正常导入的成功与完成事件

步骤：`movix --debug` 启动后通过 Media Panel `Import Media` 选择一个正常视频，
完成 review 与二次确认。

预期：UI 正常提交；`movix-debug.log` 出现同一 `run` 下的
`media-import ... code=media_probe_succeeded reason=probe_succeeded`，并在确认
后出现 `code=media_import_confirmed lifecycle=committed`；`review=` 值在同一次
review 的所有事件中一致，可用于关联；不改变 Project/history/dirty/revision。

结果：□通过 □失败 □未执行
证据/备注（粘贴 `media-import` 行）：_________________________________

### A02 文件不存在 / offline

步骤：对 review 之前已删除或重命名的文件执行 Import；再对已引用但源文件被改名
的 Asset 执行 Recheck/Reselect 观察同一失败。

预期：UI 显示既有中文“找不到媒体文件”类文案；Debug 出现
`code=media_file_missing reason=file_missing phase=stat lifecycle=failed`，
并带 `stream=`、`media-import-source file=<完整路径>`、
`media-import-chain`（root 异常 message）与 `media-import-frame`；
File/View/Copy 不含完整路径与异常 message。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A03 无权限读取

步骤：用 ACL 或只读受限目录中的文件执行 Import。

预期：UI 显示既有中文“无法读取媒体文件”类文案；Debug 出现
`code=media_access_denied reason=access_denied phase=stat lifecycle=failed`。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A04 损坏文件

步骤：导入只保留头部字节的损坏 `.mp4`。

预期：UI 显示既有中文“容器无法打开/解码失败”类文案；Debug 出现
`code=media_open_failed reason=container_open_failed` 或
`code=media_decode_failed reason=decode_failed`（`phase=probe`），
并带包含 PyAV/FFmpeg 原始 error 的 `media-import-chain`（cause 节点）与
`media-import-frame` traceback；普通投影不输出这些内容。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A05 不支持的编码 / 无受支持流

步骤：导入只含不受支持 codec 的容器。

预期：UI 显示既有中文“未找到受支持的音频或视频流/显示变换不受支持”类文案；
Debug 出现 `code=media_has_no_supported_streams reason=no_supported_streams` 或
`code=unsupported_display_transform reason=display_transform_unsupported`。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A06 PyAV / 依赖缺失（条件执行）

步骤：在未安装或无法加载 `av`（PyAV）的本机环境执行 Import。

预期：UI 显示既有中文“媒体支持不可用，请安装后重试”类文案；Debug 出现
`code=media_dependency_missing reason=dependency_missing phase=probe`。若本机
PyAV 正常，本项标记“未执行（条件环境）”，不得伪造为通过；同一 code 的自动
回归见 `tests/ui/test_qt_media_import_review.py`。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A07 baseline changed

步骤：导入一次正常文件建立 baseline；改写源文件字节（size/mtime 变化）后，再次
对同一路径执行 Import。

预期：UI 显示既有中文“与现有 Asset 不同”类文案；Debug 出现
`code=media_duplicate_changed reason=duplicate_changed phase=classify`（或
`file_changed_while_checking`/`media_baseline_failed`）；`asset=` 指向被匹配的
既有 Asset；不修改 Project/history/dirty/revision。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A08 取消、重试与迟到结果

步骤：对慢速/大文件开始 probe 后立即点 Cancel；重开后对失败项点
`Retry / Recheck`；在 probe 进行中移除条目。

预期：取消产生
`code=media_probe_cancelled lifecycle=cancelled`；重试产生新的
`media-import` 事件且 `ordinal` 递增、同一 `review` 关联；移除后的迟到 worker
结果只产生 `late_discarded=true`（仅 Debug），不复活条目、不改变当前 Project、
history、selection 或 dirty。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A09 UI 文案与 code 一致

步骤：对 A02–A07 的每个失败，比较 UI 中文错误与同一条 Debug 行的 `code`。

预期：UI 文案与 `code` 指向同一失败（例如 `media_file_missing` 对应“找不到媒体
文件”），不会出现 UI 显示 A 原因而 Debug 记录 B code；UI 文案与既有翻译逐字
不变。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A10 非 --debug 模式无控制台噪声

步骤：关闭当前进程，用普通 `movix`（不带 `--debug`）重复一次失败导入。

预期：控制台不出现 `media-import` 行；UI 中文错误照常显示；本机 file log 按既有
policy 记录；无 traceback。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A11 隐私与路径

步骤：检查 `movix-debug.log` 与 `%LOCALAPPDATA%\Movix\Logs\movix.log`。

预期：普通 `%LOCALAPPDATA%\Movix\Logs\movix.log`（File profile）不含完整本机
路径、异常 message、chain 或 traceback frame；`movix-debug.log`（Debug
profile）**预期**包含完整媒体路径、异常类型/message、cause chain 与 traceback
frame，这是 §42 允许的开发诊断。两份日志都不得含 secret/token、媒体字节、
`repr`/`args`/`notes`/locals/source line 与完整 Project/JSON。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A12 视觉与控制台检查

步骤：检查 Import 对话框、Media Panel、状态栏与 console。

预期：对话框检查中/成功/失败/取消状态清晰；无第二个可见卡或重复控件；console
无 traceback、无未处理异常。

结果：□通过 □失败 □未执行
证据/备注：____________________________________________________________

### A13 原始重现实例的完整异常栈

步骤：按任务原始命令启动并导入 `C:\Users\xin\Videos\474992de886e1fa58fc15a3e3449f373.mp4`；
复制 `movix-debug.log` 中对应的整个 `media-import` 块。

预期：不再出现只有 `code=media_probe_failed reason=probe_failed` 且无细节的
行；该块包含 `media-import-source file=C:\Users\xin\Videos\474992de886e1fa58fc15a3e3449f373.mp4`、至少一个 `media-import-chain`（root 为真实异常类型，message 含 PyAV/FFmpeg 原始错误，cause chain 完整）与至少一个 `media-import-frame`（完整 `.py` 路径/函数/行号）；`stream=` 给出真实容器流索引或 `-`。若该文件实际可成功导入，则记录 `code=media_probe_succeeded` 与完成事件作为对照，并在备注中说明。

结果：□通过 □失败 □未执行
证据/备注（粘贴该块）：______________________________________________

## 累计延期项

- 本清单全部用例在 SSH/offscreen 下不执行；等待用户明确本地物理 Windows
  console 可用后集中执行并逐项填写。
- `A06` 需要无 PyAV 的本机环境；若不可得则保持“未执行（条件环境）”，不写成
  通过。
- 本节只覆盖 Media Import Review 的 Debug 诊断；完整 Media Panel/Source
  Monitor、物理声音、混合 DPI、打包发布仍不在本清单。
