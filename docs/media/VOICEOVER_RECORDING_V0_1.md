# 直接录制旁白 v0.1（`AUD-UC-002`）

## 1. 范围与 owner

本契约固定「用麦克风录制旁白、试听、重录、取消，并把确认的录音作为普通媒体加入
Timeline」的公共行为。它细化
[AUD-UC-002](product/AUDIO_MIXING_REQUIREMENTS_V0_1.md#aud-uc-002-直接录制旁白)，
不改变任何既有 Audio 产品语义。

本增量**不包含**：TTS、AI 降噪/人声分离、语音识别、录音时的监听路由/回环消除、
多轨同时录制、录音自动化或跨工程录音库。

owner 划分（唯一，无第二 writer）：

| 职责 | owner |
| --- | --- |
| 录音状态机、候选 WAV 写入、候选与目录清理、admission 前的 probe/baseline、add-intent 的 placement 计划 | `movix.app.voiceover`（`VoiceoverRecorder` 等） |
| 设备枚举、打开/关闭输入设备、PCM 推送与设备失败上报；候选试听的输出设备 | `movix.ui.qt.recording_capture`（`QtVoiceoverCapturePort`、`QtVoiceoverAudition`） |
| 录音面板控件与用户手势 | `movix.ui.qt._voiceover_panel`（`_VoiceoverPanel`） |
| Media admission 的最终事实（`Asset`/`expected_media_baseline`/`confirmed_stream_ids`）与唯一事务 | 既有 `movix.core`/`movix.editing`/`ProjectSession`，经唯一 `WorkspaceCommandRouter` |
| 最终音视频渲染与导出 | 既有 Program/Preview/Export 路径（录音结果就是普通 Audio Element） |

依赖方向：app 只依赖 core 与 media 公共纯值/入口，不依赖 Qt、PyAV 或任何 widget；
Qt 适配器只被 composition root 使用；面板不写 Project。

## 2. 正式入口与用户结果

- 入口：功能库 `Audio` 分区的「录制旁白」卡片 → Inspector 独立 `record`（旁白）
  属性页。该属性页与选择状态无关，始终可达（不需要先选中 Clip）。
- 面板提供：设备选择与刷新、开始录音、停止、试听（含停止试听）、丢弃（取消/重录）、
  显式时间线目标选择（既有 Media 轨或「新建音频轨」）、添加到时间线。
- 录音不自动开始：只有用户点击「开始录音」才占用设备；停止后无论候选是否可用，
  都不会自动导入或写 Timeline。
- 试听只播放当前未确认候选，不改变 Project；试听与录音互斥（开始录音/丢弃/切换标签
  都停止试听）。

## 3. 候选文件的长期 owner、位置与发布

- 目录：Qt composition root 从 `QStandardPaths.AppDataLocation` 派生
  `<app-data>/recordings`，作为构造参数交给 app owner。路径不可用时录音入口保持
  可用但以 `voiceover_capture_unavailable` 明确失败，不写到其他位置。
- 录音中直接写入该目录下的 `voiceover-<本地时间戳>-<8 hex>.wav`（16-bit PCM，采样率
  与声道数取设备接受的格式，单声道/立体声原样保留）。WAV 头在 `stop` 时补齐，因此
  **只有 `stop`/设备失败收尾后的文件才是可读候选**。
- 候选是 session 状态，按 `VoiceoverOwner(tab_id, session_id)` 归属：
  不进入 Project、history、dirty、revision、recovery 或 Export plan。
- 确认添加成功后，文件成为普通媒体文件，由用户文件系统长期拥有：Movix 之后不会因为
  Undo、删除 Clip 或移除 Asset 而删除它。admission 成功只调用 `consume`（忘记 session
  引用，不删文件）。
- 清理边界（只清自己的未确认候选）：
  - 「丢弃」删除当前标签自己的录音中文件与已完成候选；
  - 关闭标签删除该标签候选并取消其未完成的 admission；
  - 应用退出停止录音并删除全部未确认候选；
  - 被 `consume` 的候选（已提交为媒体）与任何其他标签的候选都不受影响。

## 4. 录音生命周期与失败语义

`VoiceoverRecorder` 暴露 `begin`/`append_pcm(capture_id, pcm)`/
`report_failure(capture_id, code, message)`/`stop`/`discard`/`consume`/`observe`/
`devices`/`active_capture_id`/`close`。全局只允许一个进行中的 capture（麦克风是独占
设备），因此「另一个标签已在录音」是结构化拒绝而不是排队。

观察投影按标签返回 `IDLE / RECORDING / READY / FAILED` 与 `elapsed`、`candidate`、
`error_code`、`truncated`、`capture_id`。`elapsed` 与候选时长都是
`Time(frames, sample_rate)` 的精确值。

### 4.1 capture 身份（唯一 owner）

- recorder 是 capture 身份的唯一铸造者：每次 `begin` 生成一个单调递增的正整数
  `capture_id`，随同一 observation 返回，并通过 `VoiceoverCapturePort.open(
  device_key, capture_id)` 交给设备适配器。身份只存在于内存/session，不进入 Project、
  候选文件或持久格式。
- 适配器必须把该身份附在**每一次**投递上：PCM 走 `append_pcm(capture_id, pcm)`，设备
  失败走 `report_failure(capture_id, ...)`。Workspace 接线只做透传
  （`QtVoiceoverCapturePort.pcm_available(int, bytes)` /
  `capture_failed(int, str, str)`），不解析、不改写、不缓存身份。
- recorder 只在 `capture_id` 与当前活动 capture 相同时写入/收尾；不匹配的投递返回
  `False`（PCM）或 `None`（失败）且**零副作用**。因此 A 停止后开始 B（同标签重录、跨
  标签新录音、丢弃或 close 之后）收到 A 的迟到 PCM/失败时，B 的内容、时长、候选与错误
  状态都不变，也不会被 A 的失败终止。
- 任何结束路径（`stop`、写入失败 abort、`discard`、`close`）都以幂等 `port.close()`
  停止设备投递；适配器在 close 后不再 emit，且已投递但尚未消费的投递仍受身份校验。
- 设备事件（如 `stateChanged`）在**连接时**绑定该次 capture 的 `(source, capture_id)`，
  处理时只核验这对原始身份，绝不读取"当前"身份重新标记。设备事件可能在 close 之后
  才从 Qt 队列送达，因此断开连接/销毁对象只是清理，不是取消已排队事件的保证；失效
  事件直接丢弃，既不会以新身份上报，也不会终止新录音。定时轮询同样以读取时捕获的
  `(source, capture_id)` 发布，并在发布前再次核验。

| 场景 | 结果 |
| --- | --- |
| 打开设备失败/格式不支持 | `voiceover_capture_unavailable` / `voiceover_format_unsupported`，无文件、无候选，可重试 |
| 设备在录音中丢失 | 已录部分做为 `truncated` 候选保留（`error_code=voiceover_device_lost`），仍可试听/添加/丢弃；零帧则只报失败 |
| 写入失败 | `voiceover_write_failed`，关闭写入器并删除半成品，无候选 |
| 停止时零帧 | `voiceover_empty_recording`，文件删除，无候选 |
| 重录 | 新录音成功停止后才替换并删除上一候选；开始失败不销毁上一候选 |
| 迟到 PCM | 身份不匹配（已停止/重录/丢弃/关闭/换标签）时丢弃（返回 `False`），绝不写入下一次录音 |
| 迟到设备失败 | 只在 `capture_id` 匹配时生效；已收尾或被取代的 capture 不再改变状态，也不能终止新录音 |
| 关闭标签/退出 | 停止 capture、删除未确认候选；迟到 admission 结果零副作用 |

16-bit PCM 是本契约选择的记录格式（WAV 直接可读、无需转换层）；设备无法接受
16-bit PCM 时明确失败，不做静默格式转换。

## 5. Admission 与唯一内容事务

确认添加时：

1. 面板在点击瞬间冻结 `VoiceoverCommitRequest`：candidate、播放头 `Time`、
   显式目标轨（`None` 表示新建 Media 轨）、Asset/Clip 显示名、用户看到的
   `project_revision`。
2. Workspace 校验标签身份、当前标签、`project_revision` 与 candidate 路径后，在工作线程
   执行 `admit_voiceover_audio`：重新 stat/probe 候选文件（`FULL_SCAN`）、拒绝非 audio-only
   或非单一音频流、由同一份 fresh probe 生成 `ExpectedMediaBaseline`，在隔离的 Project
   副本上 `import_probed_asset` 得到一个 `Asset`（`confirmed_stream_ids` 为该音频流）。
   此步**不修改** live Project。
3. 结果回到 GUI 线程后再次校验 revision/editing version/candidate 路径；stale、切标签、
   关标签或身份不符只显示 `voiceover_project_changed` 并保留候选，零副作用。
4. 通过后 `plan_voiceover_placement` 生成 placement：插入点是 accepted 播放头
   **按 `ProgramSettings.edit_rate` 向下取整到整帧**；源窗口是整段录音按同一网格向下取整
   （不足一帧则 `voiceover_recording_too_short`）；目标轨显式，绝不暗移到其他轨。
5. 唯一一次 `EDIT_PLACE` 命令（`PlaceCommandPayload.assets` 携带该 Asset）在同一
   `ProjectEditRequest` 内按序执行 `ImportMediaAssetsEdit` → 可选 `AddTrackEdit`（空
   Timeline 同时设为主轨）→ `PlaceClipsEdit`。碰撞、锁轨、缺失目标或 reconciliation
   失败时**整组拒绝**：不留半个 Asset、半个 Clip、空轨或 history entry。

成功后可 Undo/Redo 一次撤销/恢复 Asset + Track + Clip；Save/Reopen 由既有 v0.13 codec
往返，录音结果与普通导入媒体等价（Preview/Export 走同一 Program 与共享 DSP 路径）。

## 6. 试听

- 候选 PCM 由 app owner 自己的 `VoiceoverAudioReader` 从候选 WAV 顺序读取（唯一 reader，
  不新增媒体解码路线）；Qt `QtVoiceoverAudition` 只负责在默认输出设备上以候选自身的
  采样率/声道写 `QAudioSink`。reader 关闭后 `read` 返回空、`frames_remaining` 为 0，使
  任何收尾路径都不会因已释放的句柄抛错。
- 可用空间只向 `QAudioSink.bytesFree()` 查询；`start()` 返回的 `QIODevice` 没有该接口，
  不参与缓冲判定。写入使用该 `QIODevice.write()` 的真实返回值：部分写入只消费被接受的
  字节并把剩余 PCM 留在待写缓冲，`0` 表示当前队列满（保留全部内容等下一次轮询），
  负值才是失败。未写出的 PCM 永不丢弃、不重读、不重排。
- 排空判据：reader 读尽、待写缓冲为空、且 `sink.bytesFree() >= sink.bufferSize()`
  （以 sink 实际缓冲为准；请求值可能被平台调整）。满足后 `stop()` 再发布 `finished`。
- 输出设备缺失、格式不支持、sink 创建失败或 `start()` 失败时 `voiceover_audio_unavailable`
  明确失败，不静默无声，并在失败前释放已交给适配器的 reader（以及已创建的 sink）。
- 停止/失败/结束都关闭 reader、停止并销毁 sink；停止/开始录制/丢弃/切标签都停止试听。

## 7. 文案与 i18n

面板与相关提示的用户可见文案走既有 Qt translator（source English + `zh_CN`
catalogue），包含录音、试听、丢弃、添加、目标轨、时长与全部 typed 失败的说明。
技术标识、时间码与用户录音文件名不翻译。

## 8. 验证与证据边界

自动证据：

- `tests/app/test_voiceover_recording.py`：候选逐样本 PCM/时长/目录、跨块半帧、
  capture 身份隔离（A 停止后开始 B 的迟到 PCM/失败、同标签重录、跨标签、discard/close
  之后）、每个结束路径都关闭设备端口、设备丢失/零帧/写入失败、重录与失败重试、
  按标签隔离的 discard/consume/close、
  admission（baseline、缺失/被替换文件）、播放头与源窗口的整帧取整、单事务提交
  （empty Timeline 建轨 + 主轨身份）、Undo/Redo、Save/Reopen、重叠与锁轨的整组拒绝。
- `tests/ui/test_qt_voiceover_semantic.py`：真实 Workspace 控件与语义 Driver（含
  `QtVoiceoverCapturePort` -> recorder 接线的身份校验）的
  设备选择、开始/停止、状态与按钮投影、试听开始与结束、重录/丢弃、设备失败与设备丢失、
  切换标签保留候选、关闭标签删除候选、stale 请求拒绝、重叠拒绝、新建轨提交、
  真实播放头位置、Undo/Redo、zh_CN 文案。
- `tests/ui/test_qt_voiceover_capture.py`：真实 Qt 接口形状下的覆盖——`QBuffer` 作为
  capture 源、身份随 `pcm_available`/`capture_failed` 回传、close 后不再投递；从另一
  线程排队 A 的 `stateChanged`、在处理前关闭 A 并开启 B，断言事件不被重标为 B 且
  接到 recorder 后 B 仍保持录音并能继续写入自己的音频；试听使用
  只具备 `QAudioSink` 真实方法（含 `bytesFree`）的替身与真实 `QIODevice` 子类，
  验证全量写入、部分写入、零写入（队列满）不丢 PCM、`write` 失败与三种启动失败的
  reader/sink 回收，并断言 `QIODevice` 上不存在 `bytesFree`。
- `tests/export/test_voiceover_export_backend.py`：真实 PyAV backend 导出确认后的录音
  （Program → 共享 DSP → AAC），解码回读证明放置点之前为静音、录音区间有信号，
  时长等于前导静音加录音长度，且候选文件在导出后仍存在。
- `tests/ui/support/semantic.py` 的 `VoiceoverDriver` 是录音工作流的唯一语义入口。

未覆盖（必须保留为环境证据）：物理麦克风采集与真实驱动行为、真实扬声器试听、物理
DPI/窗口/hover、系统级麦克风权限弹窗（Windows 平台权限由 Qt/OS 处理，产品不另建
权限 UI）。注入 PCM 与 fake port 只证明逻辑与接线，不冒充物理设备证据。
