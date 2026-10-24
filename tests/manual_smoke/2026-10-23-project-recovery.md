# 2026-10-23 Project Recovery 验收摘要

范围：本地工程恢复保护的产品闭环（编辑 → 保护 → 异常退出 → 启动发现 → 显式恢复 → 另存 → 重开），owner 与格式契约见 [Project Recovery Contract v0.2](../../docs/app/PROJECT_RECOVERY_V0_3.md)。§4 记录 2026-10-24 复审返修后新增的证据；其余章节保留 2026-10-23 首次实现的结果。

## 1. 交付的用户路径

1. 打开或新建规范 `.movix` 工程并做持久编辑 → 标签进入 dirty，状态栏显示“恢复保护：等待首个副本”。
2. 首次 dirty 后 2 分钟内（重要结构变化在安静 30 s 后、且不早于 2 分钟最小间隔）写入本地恢复候选；状态栏显示“恢复保护：已保存副本（最近 <时间>）”。
3. 进程异常退出（无 Close/Exit）后重新启动 → 应用仍从 Welcome 启动，不自动打开标签。
4. Welcome 的“恢复未保存的工作”分区列出候选工程、快照时间与状态（同名来源链以路径尾段消歧）；`Review recovery candidates…` 打开恢复管理对话框。
5. 选择候选 → Recover → 新标签为 dirty、history 为空、来源工程文件字节不变；第一次普通 Save 被结构化拒绝并要求 Save As。
6. Save As 到新路径后标签转 clean，可继续编辑、Undo/Redo、保存、关闭并重开。

## 2. 自动证据

| 层 | 测试 | 覆盖 |
| --- | --- | --- |
| 存储/格式 | `tests/app/test_project_recovery_store.py` | 原子发布 + manifest（v3，含来源 `origin` 与持久链 token）、codec 往返、缺 payload、篡改字节、invalid manifest、partial、外来目录与非 owner 文件名拒绝删除、外部删除、扫描校验预算、30 天过期释放、策略校验、manifest 不含恢复目录路径 |
| 调度/保留 | `tests/app/test_project_recovery_owner.py` | 120 s 首份、300 s 周期、高频合并、重要变化 quiet 30 s + 120 s 最小间隔、双 dirty 标签独立、Save 覆盖证明、Discard 保留、写失败 + 退避 + Retry、安全空间阻塞、每链上限与全局上限裁剪、全部清理只删自身内容、关闭后迟到结果不复活、失焦补拍 60 s 门槛、期限降级与 I/O 超时分离（延迟 worker） |
| 来源身份 / 保留政策 | `tests/app/test_project_recovery_identity.py`、`tests/app/test_project_recovery_retention.py` | 见 §4 |
| Workspace/真实控件 | `tests/ui/test_project_recovery_semantic.py` | 编辑 → 保护 → 重启发现 → 对话框审阅 → 显式 Recover → dirty 空 history 标签；原文件不变；Save 拒绝 + Save As 成功；双标签独立保护；保护失败可见且可 Retry；清理确认取消/确认两条路径；期限降级与恢复经真实状态栏/Retry 控件；同 ID 不同来源在对话框中分组显示并可单独清理 |
| 跨进程异常退出 | `tests/app/test_project_recovery_crash_restart.py` + `tests/app/_project_recovery_crash_child.py` | 真实子进程用正式 composition 与真实磁盘写入候选后 `os._exit(1)`；新进程发现并恢复；部分候选不被当作可用；外部超时与 kill/reap |
| i18n | `tests/ui/test_qt_translation.py::test_zh_cn_recovery_strings_use_runtime_catalogue` | 恢复文案经唯一 translator，zh_CN catalogue 与 English source fallback 均验证 |

本轮相关聚焦结果（同一代码态）：恢复相关四文件 `41 passed`；非 UI 全量 `3586 passed / 6 skipped`；`tests/ui` 全量 `1787 passed`（均为最终冻结代码态的运行结果）。

## 3. 失败注入与跨进程证据

- 失败注入：发布端口在 prepare 阶段抛 `ProjectStorageError(DISK_FULL)`；安全空间以注入的 `free_space` 报告 1 字节可用；迟到写入在标签注销后到达。三者都只改变恢复投影，不改变 Project/history/dirty/普通 Save，并分别投影 `DISK_FULL` 与 `SAFE_FREE_SPACE_LOW`。
- 跨进程：`protect` 子进程真实写盘后 `os._exit(1)`（返回码 1），父进程断言候选为 `usable` 且源文件大小未变；`recover` 子进程返回 `restore_status=committed`、1 个 recovered 标签、`is_dirty=true`、源文件字节不变。
- partial：父进程伪造“有 payload 无 manifest”的目录，`recover` 子进程报告 `no usable candidate` 且该目录仍在磁盘上。

## 4. 2026-10-24 复审返修证据

四项复审阻塞的返修与长期回归（契约见 [Project Recovery Contract](../../docs/app/PROJECT_RECOVERY_V0_3.md)（当时为 v0.2）§5–§7、§13）：

| 阻塞 | 回归 | 覆盖 |
| --- | --- | --- |
| 等待校验被当作 partial 删除 | `tests/app/test_project_recovery_retention.py` | 降低扫描校验预算后，完整候选即使越过 900 s partial 宽限、重复扫描清理、空间充足/不足时都不被删除；真实“有 payload 无 manifest”目录仍在宽限后清理 |
| 来源身份与清理范围混淆 | `tests/app/test_project_recovery_identity.py` | 同 ID 不同路径两组、同 ID 同路径的恢复分支与原工程并存、Save 只覆盖本链、Save As 保持单链、删除一条链不影响其他链、路径前缀不作为范围 |
| 生命周期保留政策 | `tests/app/test_project_recovery_retention.py` | 7 天从 `lifecycle_time` 起算（旧快照 + 新 Save 事件不被立即删除）、边界 `=7d` 保留 / `+1s` 释放、每链只留最新已覆盖与最新已放弃副本、未覆盖编辑不被释放、Save 失败不开启保留窗、迟到写入与关闭交错 |
| 保护期限与降级反馈 | `tests/app/test_project_recovery_owner.py`、`tests/ui/test_project_recovery_semantic.py` | 延迟 worker 下首次/周期期限立即投影“未更新 + Retry”、I/O 超时不丢弃迟到成功、排队标签各自期限、Save 后新 episode 仍有 2 分钟承诺、Project/history/dirty 不受影响；真实状态栏文案与 Retry 可见性、结果恢复后回落到“已保存副本” |

本批聚焦结果（同一代码态）：恢复相关六个文件 `69 passed`；`tests/app` 全量 `1394 passed`；`tests/ui` 相关子集（Workspace commands/window/welcome/teardown/presentation/chrome/message dialog/translation + 恢复语义）通过。

## 5. 2026-10-24 第二轮复审返修证据

三个交叉场景阻塞的返修与长期回归（契约见 [Project Recovery Contract v0.3](../../docs/app/PROJECT_RECOVERY_V0_3.md) §5–§7、§10、§13）：

| 阻塞 | 回归 | 覆盖 |
| --- | --- | --- |
| 自动清理未结合可用性与生命周期 | `tests/app/test_project_recovery_retention.py` | 同链“旧可用 + 新损坏/缺 payload/校验延迟”在低空间、链配额超限与重复扫描清理下都保留实际可恢复的 payload（`load_candidate` 断言）；已覆盖/已放弃安全副本同样选“最新已确认可用”，损坏副本不再占据保留位 |
| 来源链未隔离独立恢复分支 | `tests/app/test_project_recovery_identity.py`、`tests/ui/test_project_recovery_semantic.py` | 同一候选经正式 restore 打开两条分支：独立分组、独立编辑、Save As 只覆盖自身、Discard 保留/删除只影响自身；Save As 后重新打开原路径是独立来源；恢复对话框对同名分支给出稳定消歧行 |
| 迟到写入未归属捕获时的编辑周期 | `tests/app/test_project_recovery_owner.py` | 旧周期写入受阻 → Save → 新编辑 → 旧写入完成：旧候选按正确生命周期保存（覆盖证明），新 episode 的降级投影保留、不被顶替首份副本、2 分钟期限不被推迟；Retry、关闭、重要结构变化调度与 Project/history/dirty 不受影响 |

本批聚焦结果（同一代码态）：恢复六个测试文件 `84 passed`（含新增 5 例身份/分支与 6 例可用性保留、4 例 episode 归属）；`tests/app` 全量 `1411 passed`。

## 6. 2026-10-24 第三轮复审返修证据（Save As 窗口）

已确认缺陷：来源隔离只看已发布候选的 `source_path`。标签 Save As 后 `current_path` 已变，但新路径候选尚未发布（或正在写入）时，重开旧路径的新标签仍取得相同 `RecoverySource`，随后两标签的分组、Save 覆盖与 Discard 清理会互相影响。原 `test_reopening_the_original_path_after_save_as_is_a_different_source` 在重开前等待新路径候选形成，漏掉了这个窗口。

修复：身份冻结使用唯一 `ProjectRecoveryOwner` 已掌握的两类事实——**活动来源链**（起始文档身份 + 当前路径）与**已记录候选**；不再要求下一次快照已完成。token 仍由同一 owner 生成并写入 manifest，无第二 owner、无开标签扫描、无兼容路线（契约 §4.3、§13 决定 6 已同步修正）。

| 回归 | 覆盖 |
| --- | --- |
| `tests/app/test_project_recovery_identity.py::test_reopening_the_old_path_before_the_new_path_has_a_copy` | A 有候选 → Save As B → **不产生 B 候选** → 立即重开 A 并编辑：两活动标签来源不同，各自候选仍隔离（A 与旧候选同链，N 独立），`cleanup_source(N)` 不删 A 的候选且 payload 仍可恢复 |
| `tests/app/test_project_recovery_identity.py::test_reopening_the_old_path_while_the_new_path_copy_is_still_writing` | 同一窗口的“B 路径写入进行中但尚未发布”：延迟 worker 阻塞新路径写入时重开 A，N 在自己的首次期限冻结身份即为独立 token；释放写入后两条链仍隔离，A 的候选仍是 `before_move` 的同一链 |
| `tests/ui/test_project_recovery_semantic.py::test_closing_a_reopened_tab_before_the_new_path_copy_exists` | 经正式关闭链对重开标签执行 Discard→删除：重开标签与其候选消失，已移动标签仍在编辑、其候选为 USABLE、Save As 覆盖的旧候选为 SUPERSEDED，且两者 payload 均可 `load_candidate` |
| 既有回归（保留） | 已发布新路径候选后的重开隔离、双恢复分支独立、Save As 前后同链、文件复制/路径前缀/同 ID 不同来源 |

先红后绿：禁用活动链判定后三例全部失败（同一断言：`reopened_copy.source == before_move.source`），恢复实现后三例与既有 identity/UI 回归全部通过。

本批聚焦结果（同一代码态）：`tests/app/test_project_recovery_identity.py` + `tests/ui/test_project_recovery_semantic.py` `25 passed`；恢复六文件 + i18n 见 §7 汇总。

## 7. 未覆盖 / 保留边界

- 正式 Windows 物理窗口、DPI、真实 native 文件对话框、物理断电与真实磁盘故障：本次为 offscreen 与注入失败，属于环境相关证据，未声称覆盖。
- 30 天过期候选由自动清理释放（期限为不可越过的上限）。
- 恢复写入失败不新增 Diagnostics 事件 family；原因通过恢复 owner 的 typed 状态与界面投影表达。
- 链 token 的判定依赖“活动来源链”或“已记录候选”至少之一：若一条已移动链既无活动标签、也无任何已记录候选，则不再有证据区分同一路径的新标签，此时按同一文档身份合链（该链已无残留候选可被误删）。
- 多实例共享恢复目录时，唯一 UUID + no-clobber 发布防止互相覆盖，删除前复核 manifest；扫描与删除之间仍存在 TOCTOU 窗口，未宣称完全消除。
- 跨进程重开后来源链按“起始文档身份/已记录 token”重新推导：同一标签内 Save As 的旧/新路径同链；重启后打开新路径会成为该文件自己的链，旧路径候选仍按各自来源路径成组显示；已写入过候选的恢复分支在重启后仍按其 token 归组，新的一次 restore 是新链。
