# 2026-09-23 Media Panel「从工程移除」未引用素材人工验收清单

状态：延期（DEFERRED）

本清单只使用正式 Windows 物理控制台与正式 `movix` 入口。SSH 远程终端、offscreen QTest、
离屏截图和测试窗口只能作为自动回归证据，不能替代正式桌面验收。每次执行后填写日期、
机器、异常等记录；主要用例必须由人工直接通过正式窗口完成。

本批自动证据见 `docs/architecture/MOVIX_V2_DESKTOP_UI_FOUNDATION_V0_1.md` §20.19、
`docs/product/MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md` §13.1 /
`OPEN-015`、`MA-SC-034`/`MA-SC-035`，以及
`tests/app/test_media_remove_asset_product.py`、
`tests/editing/test_remove_media_asset_edit.py`、
`tests/ui/test_qt_media_panel_removal_semantic.py`。
本清单只登记尚未执行的物理桌面项目。

## 开始前

1. 在本地 Windows console 登录桌面，连接真实鼠标、键盘与滚轮/触控板。
2. 在仓库根目录确认版本与工作区状态：

   ```powershell
   Set-Location 'E:\projects\Movix-V2'
   Get-Command movix | Select-Object Source
   git rev-parse --short HEAD
   git status --short
   ```

3. 准备工程与素材：
   - 既有工程：`tests/fixtures/media/av_sync_preview_project.movix.json`
     （含至少一条被引用的 Asset）以及 `tests/fixtures/media/linked_av_project.movix.json`。
   - 新建工程的导入素材：至少两个视频文件（例如 1920x1080 与 1280x720），
     其中一个只导入、不放入 Timeline（未引用），另一个放入 Timeline（已引用）。
   - 记录每个素材文件在验收前后的字节数与修改时间，用于确认磁盘文件未被改动。
   - 记录机器路径：__________ 版本：__________ 执行/复核者：__________

4. 启动正式入口：

   ```powershell
   movix
   movix tests/fixtures/media/av_sync_preview_project.movix.json
   movix --debug tests/fixtures/media/av_sync_preview_project.movix.json
   ```

## 验收用例

### MR01 未引用素材：确认移除并撤销

步骤：

1. 启动 `movix`，New 工程并 Import 两个视频素材。
2. 把其中一个素材从 Media Panel 拖到 Timeline 视频轨（该素材成为“已引用”），
   另一个保持只在 Media Panel。
3. 在 Media Panel 单击未引用素材卡片，单击第二行工具栏的 **Remove from Project…**。
4. 观察确认对话框内容后单击 **Remove from Project**。
5. 观察卡片、面板汇总与状态栏。

预期：

- 入口名称为明确的“从工程移除”，不是 Import review 的移除候选。
- 确认对话框显示素材名称、文件位置、引用情况，以及“只移除项目登记；磁盘文件不会被删除、
  移动或修改”的说明。
- 确认前未引用素材的 **Remove from Project** 可用；确认后该素材卡片从 Media Panel 消失，
  已引用素材与 Timeline 卡保持。
- 状态栏报告已移除且磁盘文件未改变。
- 用同一路径核对磁盘文件字节数与修改时间：完全不变。
- 控制台无 traceback。

### MR02 撤销与重做、保存与重开

步骤：

1. 在 MR01 之后立即执行 Edit > Undo（或 `Ctrl+Z`）。
2. 观察 Media Panel 与 Timeline。
3. 执行 Edit > Redo（或 `Ctrl+Y`）。
4. File > Save，关闭标签，重新打开该工程。

预期：

- Undo 后未引用素材卡片回到原位置（原集合顺序），点击详情与缩略图可正常重新加载。
- Redo 后卡片再次消失；Timeline 与已引用素材在整个过程中保持不变。
- 保存重开后，被移除的素材不再出现，已引用素材与 Clip 正常恢复。
- 关闭工程前，移除只产生一个“Remove Media Asset”事务，不出现第二个隐藏事务；保存重开只验证工程结果，不要求恢复 Undo 历史。
- 控制台无 traceback。

### MR03 已引用素材：结构化拒绝并定位

步骤：

1. 在 Media Panel 单击已放入 Timeline 的素材卡片。
2. 单击 **Remove from Project…**。
3. 观察对话框中的引用信息与按钮状态。
4. 单击 **Show in Timeline**。

预期：

- 对话框明确显示“已拒绝移除”、引用该素材的 Clip 数量与每个引用的轨道/Clip 标识/位置。
- **Remove from Project** 不可用；**Show in Timeline** 可用。
- 关闭对话框后 Timeline 选中并显示被引用的 Clip，未删除任何 Clip、link 或 Track。
- Media Panel 仍显示该素材，Project/history/dirty 未改变。
- 控制台无 traceback。

### MR04 取消与键盘焦点安全

步骤：

1. 在 Media Panel 选中一个未引用素材卡片。
2. 单击 **Remove from Project…**，在确认对话框单击 **Cancel**。
3. 再次选中该卡片，按键盘 `Delete`（再试 `Backspace`）。
4. 在确认对话框出现后按 `Esc` 取消。

预期：

- Cancel/Esc 后素材仍在，Project/history/dirty/revision 均不变。
- `Delete`/`Backspace` 只打开同一个正式确认入口，绝不删除 Timeline Clip；
  取消后 Timeline selection、playhead、viewport 与 Project 均不变。
- 面板操作不会把焦点转移为 Timeline Delete。
- 控制台无 traceback。

### MR05 移除后清理与迟到结果

步骤：

1. 双击一个未引用素材卡片，激活 Source Monitor。
2. 保持 Source Monitor 可见，单击 **Remove from Project…** 并确认。
3. 观察 Source Monitor。
4. 在缩略图仍在加载的素材上重复一次移除。

预期：

- 所选素材从工程移除后，Source Monitor 立即回到空状态，不再显示或可编辑已移除素材。
- Media Panel selection/详情不再保留幽灵素材；迟到的 observation/thumbnail 结果不会复活卡片，
  也不会把素材错误落回 Timeline。
- 控制台无 traceback。

### MR06 多标签隔离与 stale

步骤：

1. 打开两个工程标签，各自有未引用素材。
2. 在标签 A 移除其未引用素材；切换到标签 B。
3. 在标签 A 的确认对话框打开期间，用另一路径修改 A 的工程（例如 Undo 一次已提交编辑）后确认。

预期：

- 标签 B 的素材、Project、history、dirty 不受影响。
- 若确认时工程已经变化，移除被判定为 stale：A 的 Project/history/dirty 不变，并给出明确反馈，
  不向 B 提交。

## 结果记录

| 用例 | 结果（PASS/FAIL/DEFERRED） | 机器/日期 | 备注 |
| --- | --- | --- | --- |
| MR01 |  |  |  |
| MR02 |  |  |  |
| MR03 |  |  |  |
| MR04 |  |  |  |
| MR05 |  |  |  |
| MR06 |  |  |  |

> SSH 环境下物理桌面不可用，本清单保持 `DEFERRED`。offscreen/QTest 通过不关闭正式 GUI、
> DPI 或发布门。
