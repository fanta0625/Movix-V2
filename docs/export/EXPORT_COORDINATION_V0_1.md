# Movix Export Coordination v0.1 契约

## 1. 状态与范围

- 契约版本：`movix.export_coordination.v0.1`
- 实现阶段：Movix v2 v0.11.3
- 状态：已于2026-07-16完成自动、真实导出与Windows交互桌面最终验收；v0.11.3及v0.11全阶段最终完成
- Python 公共入口：`movix.export`
- Qt 公共入口：`movix.ui.qt.ExportPanel`、`movix.ui.qt.QtExportController`
- v0.12.2 Batch C2a/C2b增量：`ExportCoordinator.has_active_job`提供受锁保护的纯只读lifecycle查询，使app可以通过结构化Protocol执行Close Project和Application Exit terminal gate；C2b的app-owned export lifecycle port再消费既有`cancel()`。`movix.export`不依赖`movix.app`，既有job/cancel/close状态机不变。

本契约固定第一代桌面导出的 job identity、状态、确定性进度、协作取消、重试、错误、单 worker 和 close 生命周期。它把 v0.11.1 的 immutable `ExportPlan` 与 v0.11.2 的同步 PyAV backend 接成正式桌面入口，但不建立多任务队列、后台持久化、跨进程恢复或新的编码参数真相。

> 2026-07-17阶段重划：本文公开job/Qt行为保持不变。正式build、wheel/DLL、installer、SBOM、许可证材料和法律/发布审批已从v0.12延后到用户决定正式发布时的独立阶段；ADR-0002的development/reference与正式分发门槛继续有效。本次同步不批准当前wheel、libx264或h264_mf正式分发，也不改变profile、provider、receipt或编码契约。

## 2. 模块与依赖边界

```text
movix.export
    ├── ExportPlan / profile / ResolvedEncodingSpec
    ├── ExportCoordinator / ExportState / ExportProgress / ExportError
    ├── ExportBackendPort / ExportCallbacks / FakeExportBackend
    └── PyAVExportBackend -> private _pyav_backend

examples/timeline_viewer.py composition root
    ├── explicit profile/provider/source context
    ├── ExportCoordinator
    └── movix.ui.qt ExportPanel + QtExportController
```

边界固定为：

- `movix.export` 可以依赖 Core 与 media 公开 API，持有 plan、job 状态与 backend port；
- `movix.app` 不导入 PyAV 或 PySide6，本子版本没有把 export 状态放入 editing session；
- `movix.ui.qt` 只消费 `ExportCoordinator` 的公开 intent/state API，不导入 Core `Project`，不构造 `ExportPlan`，不解析 source time、sample grid、PTS、codec options 或 revision；
- private PyAV container、codec、frame、packet、PCM 和 file handle 不进入 coordinator、Qt 或公开 DTO；
- Core、Project JSON、Simple Plan、editing 与 history 不依赖 `movix.export`。

## 3. 公开状态与进度

`ExportStatus` 固定为：

```text
idle -> preflight -> running -> completed
                    ↘ cancelling -> cancelled
preflight/running  -> error
任意未关闭状态     -> closed（close 会先协作取消并等待 worker）
```

不可变 `ExportState` 只保存 `job_id/status/progress/target_path/error`。不可变 `ExportProgress` 只保存确定性 counts：

```text
completed_video_frames / total_video_frames
completed_audio_frames / total_audio_frames
rendered_through: Time
```

video-only job 的 audio total 为 0。存在 audio stream 时，`rendered_through` 是已完成 video grid 时间与 audio grid 时间的较小值；不存在 audio stream 时取 video grid 时间。UI 百分比由 video 完成比例与 audio 完成比例确定性派生，不使用 wall-clock、packet bytes、目标文件大小或经验速度。

`ExportError` 是纯值，保存稳定 `code`、`phase`、message、可选 path/entity/details/diagnostics 与 `retryable`。Qt 按 code 显示恢复建议，不解析 backend 英文 message。

`ExportCoordinator.has_active_job`只读返回当前是否仍持有active job identity：`preflight/running/cancelling`为true，`idle/completed/cancelled/error/closed`为false。该属性不等待、不取消、不推进状态，也不暴露`ExportStatus`给app层；close后的查询稳定为false。

## 4. start、identity 与 snapshot

`ExportCoordinator` 构造时必须显式收到 Project/timeline、`ExportBackendPort`、`EncoderProfileFamily`、`ProviderVariant`、`SourceRevisionContext` 与 `ExecutionPolicy`。没有默认 provider，也没有运行中 fallback。正式composition root当前显式使用`STANDARD_H264_SDR_V2 + LIBX264_REFERENCE_V1`；V2只改变已授权的source color policy，不改变provider revision或编码参数，也不批准libx264成为正式分发provider。

`start()` 只接收用户 intent：`preset_id/target_path/replace_existing`。start 在调用线程执行纯 `build_export_plan()` 和纯 `resolve_encoding_spec()`，随后立即把 immutable `ExportBackendRequest` 交给单 worker。GUI 线程不执行 probe、decode、scale、resample、encode、mux、verify、fsync 或 publish。

每次 start/retry 生成唯一 `job_id`。同一 coordinator 有 active job 时再次 start 明确返回 `export_job_active` intent error。worker phase/progress/error/finished 事件只有 identity 与当前 active job 完全相等时才可改变状态；旧 job 或 close 后事件全部丢弃。

每个 job 保存 start 时生成的 immutable `ExportPlan`。之后 edit/undo/redo/save 不改变该 job 的 Timeline 语义。retry 生成新 job identity，但复用上一次失败或取消 job 的同一 immutable plan/spec/target/replace intent；若用户希望导出编辑后的新工程，必须重新 start。plan 仍不冻结源媒体字节，backend 继续执行 source revision observation/revalidation。

## 5. backend port 与 bounded worker

`ExportBackendPort` 是同步、可协作取消的端口：

```python
run(request, callbacks) -> ExportReceipt
cancel(job_id) -> None
close() -> None
```

`ExportCallbacks` 提供 `cancelled()`、`phase_changed(ExportPhase)` 与 `progress(video_count, audio_count)`。`PyAVExportBackend` 只是公开端口适配；PyAV 仍由 private backend 延迟加载和持有。

coordinator 使用 `ThreadPoolExecutor(max_workers=1)`。第一代没有第二级无界 job queue；active job 规则使同一 coordinator 同时最多一个语义 job。v0.11.2 backend 继续以单 frame、单 audio block、bounded interleave 和流式 verify 执行；coordinator 只保存当前 immutable state/request/future，不按 Timeline frame/sample 数积累 progress history。

private backend 在实际完成每个视频 encode/mux 输入和每个音频 block encode/mux 输入后报告累计 counts，并在 `RESOLVE/PREFLIGHT/RENDER/FLUSH/VERIFY/PUBLISH` 边界报告 phase。完成状态只在 verify、revision 复核、fsync 和原子 publish 全部成功并返回 receipt 后产生。

## 6. cancel、retry 与 close

cancel 是幂等、协作式 intent：状态先进入 `cancelling`；coordinator 设置 cancellation event，并调用 backend `cancel(job_id)`；PyAV backend 在既有六阶段和 render/decode/mux 边界检查；取消映射为 `export_cancelled`；未 publish 的 sibling temp 被清除，既有目标保持不变。

`cancel()`正常返回只表示协作取消intent已被接受，不表示job已经terminal；调用方仍须以`has_active_job`为terminal gate。v0.12.2 Batch C2b的Application Exit因此不会调用`wait_for_terminal()`阻塞UI线程，而是在active时保持DocumentSession `CLOSING`，由后续controller在export状态变化或定时投影时调用app continuation。`has_active_job`为true期间不得调用`ExportCoordinator.close()`或释放active document；terminal后才允许按export→preview→document顺序close。Close Project保持既有行为：active时只返回`export_active`，既不等待也不取消。

retry 只允许用于持有完整 immutable request 的 `error/cancelled` job。Project plan error、active job、completed/idle 或 close 后不隐式重建 job。

close 顺序固定为：

```text
拒绝新 start/retry
    -> 请求 active job cancel
    -> 等待 worker 协作退出
    -> backend.close()
    -> executor.shutdown(wait=True)
    -> 清除 Project/backend/request/future/receipt 引用
    -> closed
```

close 不强杀可能阻塞的第三方调用，也不启动 subprocess。正常协作路径不得留下 retained Future、`movix-export` thread、backend active job、文件 handle 或 job temp。

## 7. Qt 正式入口

`ExportPanel` 初始 preset 是未选择占位项，用户必须明确选择横屏 1920×1080 或竖屏 1080×1920。Qt 不按源画面、Timeline、窗口或文件名猜方向。

目标必须通过 `.mp4` 路径 intent 提交。若目标在开始时存在，Qt 必须先显示明确覆盖确认；用户拒绝时不创建 job，确认后才提交 `replace_existing=True`。backend 仍执行竞态安全的 atomic replace/no-clobber，Qt 的存在检查不替代文件原子性。

`QtExportController` 只读取 preset/path intent，调用 coordinator start/cancel/retry，以短 QTimer 轮询不可变 `ExportState`，投影 progress/结构化错误，completed 后按用户点击把已验证目标交给系统播放器，并在 close 时同步关闭 coordinator。worker callback 从不直接调用 QObject 或 QWidget。

## 8. 错误与恢复

v0.11.2 的 plan/backend code 原样进入 `ExportError`。Qt 至少区分：

- offline/缺少 Project directory：恢复源媒体或从已保存工程启动；
- unbound/index/kind/format mismatch：重新导入或修复明确 binding，不猜其他流；
- media changed：停止替换/修改源文件后重试；
- provider/encoder/muxer/filter：安装受支持显式构建，不 fallback；
- timestamp/frame-count/output verify：目标未发布，保留诊断；
- target/disk/permission/atomic publish：修复路径、空间或覆盖 intent；
- cancelled：可按同一 immutable plan 重试。

cancel、error 或 completed 都不调用 editing API，不移动 history cursor/saved cursor，不改变 dirty，不写 Project JSON。

## 9. 自动与人工验收

最终自动基线为705 passed、0 skipped；PySide6、PyAV、libx264与h264_mf相关测试均实际执行。覆盖fake lifecycle、active job、unique/stale identity、20,000-frame常量状态、rapid cancel/close、Project/history只读、edit/undo/redo snapshot、replace intent、Qt offscreen路径/preset/overwrite/progress/错误/重试/关闭，以及真实PyAV coordinator导出并重新打开verified MP4。

2026-07-16用户已在Windows交互桌面执行最终人工验收；所用正式入口包括：

```powershell
python examples\timeline_viewer.py tests\fixtures\media\av_sync_preview_project.movix.json
```

验收确认正式Qt横屏与竖屏、bound sync、multistream、video-only、unbound/offline/媒体变化、existing target取消覆盖与确认覆盖、取消清理、快速关闭和unbound `media_binding_missing`清单全部正常；系统播放器确认`test1` V2输出无明显灰雾、黑位压缩、偏色或异常肤色，声音、A/V同步、时长与结束行为正常，sync fixture的闪白/提示音、gap与hard cut正确；控制台无影响验收的traceback、线程销毁警告或退出挂起。竖屏输出采用完整fit与black padding，不crop、不stretch。

## 10. 剩余风险

- coordinator 不强杀第三方调用；若 PyAV/FFmpeg 长期不返回，close 也必须等待，subprocess 强取消需后续 ADR；
- ExportPlan 不冻结媒体 bytes，轻量 revision observation 仍有 v0.11.2 已记录的原地改写漏检风险；
- 当前composition使用development/reference libx264；h264_mf仍只是当前单机非分发candidate。正式build、wheel/DLL、installer、SBOM、许可证与法律/发布审批延后到用户决定正式发布时的独立阶段；
- 当前预览不模拟所选导出画布；其产品位置与显式选择行为已在v0.12.1固定，共同preset/fit语义的实现属于v0.12.3，尚未授权。
