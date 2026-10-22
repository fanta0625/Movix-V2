# Timeline Clip 复制 / 粘贴 / 副本验收记录（2026-10-21）

本记录登记 `OPEN-055` 第一代产品闭环（Copy / Paste / Duplicate）的自动证据范围、未覆盖边界与后续人工验收清单。产品结果见 [Timeline / Editing §14.4](../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)，实现契约见 [Workspace Lifecycle §30](../../docs/app/WORKSPACE_LIFECYCLE_COMMAND_DELEGATION_V0_1.md) 与 [Unified History §19](../../docs/editing/PROJECT_UNIFIED_HISTORY_V0_1.md)。

## 1. 交付语义（本轮收敛结果）

- **复制单位**：当前复合 `Clip`（Video/Audio Element 不拆散）；旧 linked companion 路线不恢复。
- **复制内容**：复制时刻的完整内容快照（不入 Project JSON、不进 history/dirty/revision、不写系统剪贴板）；来源 `session_id/project_id/sequence_id/timeline_id` 一并记录并在粘贴前复核。
- **周期**：cache 属于标签 session 状态，标签关闭或同一标签 New/Open 后丢弃。
- **Paste 映射**：anchor（复制时 primary）起点映射到播放头向下的编辑帧，并落在本标签显式的 Media Track target 上；其余成员按 Media 轨序差保持与 anchor 的相对轨道关系与精确相对时间。没有目标轨、多于一个、目标轨不合法或某个成员算不出合法目标轨时整组拒绝，不回退来源轨、不建轨、不猜测。
- **Duplicate 落点**：保持自己的独立策略——每个副本回到自己的来源轨，整组平移 anchor Clip 的 duration，副本紧随原对象；目标不合法即整组拒绝。
- **磁性/位移**：Paste 与 Duplicate 是显式时间放置，不位移、不覆盖、不裁剪既有内容；碰撞由唯一 Core Track 布局规则拒绝。
- **转场**：整组绑定的 Cross Dissolve / Fade 以新 identity 重绑定新 Clip，并改绑到副本实际落地的 Track，切点/时长/对齐/颜色逐值保持；只绑定选择外 Clip 的边界转场不复制，不产生孤儿引用。
- **转场 admission**：含转场的 Paste/Duplicate 不经 direct 路径（`transition_admission_required`），先由 app admission 复用唯一 `MediaObservationOwner`（fresh FULL_SCAN）与唯一 `TransitionHandleOwner`（可取消后台解码）证明冻结候选图，再由 Router 复核 admission identity 后单事务提交；文件变化、decode 失败、取消、stale、迟到结果一律零副作用。
- **identity**：新 Clip/Element；effect entry 与 keyframe 使用新 identity 且 local time 不重定基；Asset/Stream 引用、source mapping、conform、compositing/animation、effect stack（含 mask/enabled）、color、Audio muted/mix、name/metadata 保留。
- **失败**：collision、locked 轨、缺轨、越界、非帧对齐、stale、来源不符、无 cache 均零副作用，不产生部分副本或占位轨。

## 2. 自动证据范围

| 层 | 测试 | 覆盖 |
| --- | --- | --- |
| Core | `tests/core/test_clip_copy.py` | 完整内容与身份：Element/source mapping/conform/muted/mix、compositing 与 animation（含隐藏 keyframe）、effect stack（新 entry identity）、color、metadata；新 identity 与非法参数拒绝 |
| Editing | `tests/editing/test_paste_clips_edit.py` | 单事务、Undo/Redo identity、跨轨相对时间、collision 与 locked 零副作用、转场同事务复制、Save/Reopen round-trip |
| App / Router | `tests/app/test_clip_copy_paste.py` | Copy 无 mutation、paste 落点/选择/播放头、重复粘贴独立身份与独立 history entry、Duplicate 落点、collision/locked 拒绝零副作用、转场复制、跨标签 cache 隔离、来源 session mismatch、边界转场不复制；显式目标轨落地、多轨相对关系、目标缺失/歧义/不存在/非 Media/锁定整组拒绝、计划转场随落地轨改绑 |
| App admission（真实 Router） | `tests/app/test_clip_copy_admission.py` | 复用真实 `MediaObservationOwner`/`TransitionHandleOwner` 与唯一 `WorkspaceCommandRouter`：成功（Clips + 转场同事务、Undo/Redo 各一步）、source media 变化、decode 失败、解码中取消、取消后迟到结果、Router stale、两个转场按计划顺序 admission 后一次提交，全部断言 Project/history/revision/dirty/selection/语义快照不变；native cancel token 创建失败与 owner 同步回调失败各得到恰好一次 FAILED 终态（无 decode、无副作用） |
| 真实 Workspace | `tests/ui/test_qt_clip_clipboard_semantic.py` | 选择→Product>Edit Copy→设置显式 track target→seek→Paste→选择并渲染新副本→Undo/Redo→Save/Reopen；换目标轨后粘贴落在新轨；Ctrl+C/Ctrl+V/Ctrl+D 快捷键；文本输入焦点时 Timeline 命令禁用且原生 Ctrl+V 仍编辑文本；目标缺失/锁定/重叠拒绝；第二个标签无 cache 且拒绝粘贴；含转场 Paste 走真实 admission 后同事务提交；admission 在 GUI 线程同步失败时显示本地化原因并释放 pending，恢复后可重试成功（12 项） |
| Program / Export | `tests/export/test_clip_copy_export_backend.py` | 复制结果的 Program 层 source mapping/effects/color 与原对象一致；真实 PyAV Export 中副本区间逐帧复现原区间像素（H.264 有损容差 max 16/255、均值 < 0.01，首帧逐字节相同） |
| i18n | `tests/ui/test_qt_translation.py` | 新增 34 条中文文案（菜单/状态/粘贴目标/转场 admission）经运行期 catalogue 生效，并逐条断言 `_CLIP_COMMAND_REASON_TEXT` 不回落原文（`lrelease` 重建 `movix_zh_CN.qm`，1226/0 unfinished） |

运行命令（进程内临时目录指向 `tests/.tmp/clip-copy-paste/`）：

```powershell
python -m pytest tests/core/test_clip_copy.py tests/editing/test_paste_clips_edit.py tests/app/test_clip_copy_paste.py tests/app/test_clip_copy_admission.py tests/export/test_clip_copy_export_backend.py -q
$env:QT_QPA_PLATFORM='offscreen'; python -m pytest tests/ui/test_qt_clip_clipboard_semantic.py tests/ui/test_qt_translation.py -q
```

## 3. 未覆盖 / DEFERRED

- 正式物理 Windows GUI 的鼠标/焦点/DPI、严格 present、物理声音与性能采样仍为环境 `DEFERRED`；本记录的 Workspace 证据来自 offscreen QTest 语义 Driver。
- 拖拽复制（Alt-拖拽）、系统剪贴板交换格式、外部应用粘贴、Paste Attributes、跨工程/跨标签/跨 Sequence 复制仍按非目标与 `OPEN-025` 未实现。
- 多轨选择依赖「目标轨 + Media 轨序差」的映射；当前 UI 只提供单个 Media Track target，因此多轨组会按该规则整体平移，若某个成员算不出合法目标轨则整组拒绝。
- 范围外发现（本轮未修）：`src/movix/core/_clip_edit.py` 的 `_shift_clip` 在移动/复制时会丢失 `color`，与本任务的 `copy_clip` 路径无关，登记为后续独立缺陷处理。

## 4. 后续人工验收清单（正式 `movix` 入口）

```powershell
movix tests/fixtures/media/linked_av_project.movix.json
```

1. Timeline 选中一个 Clip，Product > Edit > Copy Clips（或 Ctrl+C），确认状态栏显示复制数量与帧范围，且 Undo 仍为不可用（无 history 变化）。
2. 在 Source Monitor 打开素材并点选一个 Media Track target（Paste 的目标轨；无 target 时 Paste 不可用并提示先设目标），再点击标尺移动播放头到合法空位，Product > Edit > Paste Clips（或 Ctrl+V），确认新副本渲染在该目标轨、被选中，且播放头不跳变。
3. 选中带转场的两个 Clip 复制后粘贴，确认状态栏先显示「正在校验已复制的转场素材与余量…」，随后整组（含转场）一次提交，Undo/Redo 各一步；若源素材在校验中被改动，确认只反馈本地化失败文案且工程不变。
4. 编辑副本（移动/裁剪/改效果或校色），确认原 Clip 未改变；Undo/Redo 各一次，确认整组副本出现/消失。
5. 选中另一个 Clip 后 Ctrl+D，确认副本紧随原对象之后；若有内容占用则反馈锁定/重叠的本地化拒绝文案且工程不变。
6. 在字幕/关键帧等文本框中聚焦后按 Ctrl+C / Ctrl+V，确认仍编辑文本、Timeline 未复制或粘贴。
7. 打开第二个工程标签，确认 Paste 不可用并提示先复制；关闭标签后原标签的复制缓存仍可用于 Paste。
8. Save 后重开工程，确认副本及其效果/keyframe/校色/音频属性完整保留。

预期可见结果：上述每一步的状态栏文案、Timeline 卡片与选择、Undo/Redo 行为、Save/Reopen 一致性；控制台无 traceback。
