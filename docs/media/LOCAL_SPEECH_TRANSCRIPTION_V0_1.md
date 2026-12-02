# 本机自动转写 Contract v0.1

本文拥有「用 Movix 自带的、跑在本机的语音识别，把一条已确认口播素材转成带源时间的转写」这一能力的稳定边界：模型目录与目录内文件的来源、下载与校验、发布原子性、离线语义、音频解码与源时间映射、失败词汇、数据边界与 Review 入口。用户可观察行为由 [AI Editing Requirements §12.16](../product/AI_EDITING_REQUIREMENTS_V0_1.md#1216-p1-已实现本机自动转写作为口播精剪的转写来源2026-12-03) 拥有，候选格式与切点规则仍由 [AI Candidate Edit Plan §14/§16](../ai/AI_CANDIDATE_EDIT_PLAN_V0_1.md) 拥有。

本能力是既有口播精剪的**第二种转写来源**，不是第二种任务类型、第二种候选格式、第二个 writer 或第二个预览路径：用户提供的 SRT 与本机转写最终都变成同一个 `AiTranscriptInput`，进入同一个停顿测量、同一份证据预算和同一套切点校验。

## 1. owner 与依赖边

| 职责 | owner |
| --- | --- |
| 模型目录（catalogue 的固定身份、发布布局、安装状态、下载/校验/发布、删除后重建） | `movix.media._speech_models`（私有；`__all__ = ()`） |
| 转写推理（共享解码、源时间映射、时间戳量化/夹取/排序、recognizer 端口） | `movix.media._speech_recognizer`（私有；`__all__ = ()`） |
| 产品状态（Review 用的模型投影、安装 job、转写 job、类型化失败与可重试性） | `movix.app._ai_local_asr`（私有；`__all__ = ()`） |
| 转写来源选择、cue 与停顿对齐、证据载荷与切点校验 | `movix.app._ai_voiceover`（既有 owner，新增 `AiTranscriptSource` / `AiTranscriptInput`） |
| 任务步骤、阶段、Stop/Retry、Preview/Apply | `movix.app._ai_edit_task`（既有 owner，未新增步骤） |
| 线程与信号编组 | `movix.ui.qt._workspace_assistant_ai`（`AiSpeechTranscriptionJob`、`AiSpeechModelDownloadJob`） |

依赖边：`movix.media` 可依赖 `core` 与 **optional** `PyAV`/`faster-whisper`；`faster-whisper` 只在 `_faster_whisper_recognizer` 内部惰性导入，模块顶层不导入任何第三方包，因此没有该可选依赖的构建仍可导入并给出类型化拒绝。`movix.core`、`compiler`、`editing`、`program`、`preflight` 不感知本能力；`movix.app` 只经 `movix.media` 的私有模块使用它，不直接依赖 `faster-whisper`/`PyAV` 类型；`movix.ui.qt` 不含推理与下载逻辑。

可选依赖安装方式（唯一来源是 `pyproject.toml` 的 extra）：

```powershell
python -m pip install -e ".[asr]"      # faster-whisper>=1.2,<2.0（含 numpy/ctranslate2/tokenizers）
python -m pip install -e ".[desktop-preview,asr]"   # 桌面 UI + 本机转写
```

模型权重**不随 Movix 打包、不提交仓库**，只在用户显式触发后下载。

## 2. 模型目录

### 2.1 闭合 catalogue

`SPEECH_MODELS` 是唯一的模型清单，每项固定以下事实：`model_id`、展示名、上游仓库、**固定 revision commit**、描述、许可与许可链接、作者、来源页、是否多语言，以及每个文件的 `name`/`url`/`size_bytes`/`sha256`。

- URL 一律包含固定 revision（`…/resolve/<revision>/<file>`），因此「今天仓库里是什么」不会改变模型的字节；
- 每个文件都带精确字节数与 SHA-256，任一不符即拒绝，不会静默用另一个模型转写；
- 新增模型是**源码变更 + 新的校验和**，不是运行期从 hub 取最新；
- 运行时只承认 `faster-whisper` 能执行的 CTranslate2 转换（`model.bin` + `config.json` + `tokenizer.json` + `vocabulary.txt`），不把无法执行的 `safetensors` 原始权重当作可用模型。

当前 catalogue：

| `model_id` | 展示名 | 固定 revision | 下载大小 | 许可 |
| --- | --- | --- | --- | --- |
| `whisper-base-multilingual` | Whisper base (multilingual) | `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` | 147.9 MB | MIT（OpenAI 权重）/ Apache-2.0（CTranslate2 转换） |
| `whisper-small-multilingual`（默认） | Whisper small (multilingual) | `536b0662742c02347bc0e980a01041f333bce120` | 486.2 MB | 同上 |

### 2.2 目录布局与安装状态

```
<app-data>/Movix/models/speech/<model_id>-<revision[0:12]>/
    model.bin  config.json  tokenizer.json  vocabulary.txt
    movix-model.json          # 发布标记（manifest），只在全部文件校验通过后写入
```

`MOVIX_SPEECH_MODEL_DIR` 可覆盖根目录；否则 Windows 用 `%LOCALAPPDATA%\Movix\models\speech`，其他平台用 `~/.local/share/movix/models/speech`。目录身份包含 revision 前 12 位，重新固定 revision 不会复用旧字节。

`inspect_speech_model` 只报告三态：

| 状态 | 判定 | 用户可见结果 |
| --- | --- | --- |
| `missing` | 目录不存在 | 需要安装；本地转写不可开始 |
| `incomplete` | 目录存在但文件缺失/字节数不符/manifest 缺失或不匹配（含其他模型或 revision） | 视为未安装，可「重新下载模型」修复 |
| `ready` | 全部文件字节数精确一致且 manifest 记录的 SHA-256 集与本 catalogue 完全一致 | 可转写（仍需可选依赖存在） |

`ready` 不逐次重算 SHA-256（486 MB 每次 Review 重算得不偿失）；manifest 只可能由一次完整校验后的发布产生，因此半成品永远不能被当成可用模型。字节被外部破坏时在加载阶段以 `speech_transcription_model_unreadable` 暴露，重新安装即可修复。

### 2.3 下载、校验与发布

`install_speech_model` 的规则：

1. 已 `ready` 时直接返回目录，**不联网**；
2. 在目标同级创建 staging 目录 `.staging-<model_id>-<revision>`，逐文件 HTTPS 下载（1 MiB 读块，60 s 请求超时，`Movix/2 speech-model-download` UA），边写边算 SHA-256；
3. 单文件实收字节超过固定大小时立即 `verify_failed`；下载完成时字节数或 SHA-256 不符同样 `verify_failed`；
4. 全部文件通过后写 `movix-model.json`（`schema`/`model_id`/`revision`/`files`）；
5. 删除可能残留的未完成目标目录，再以一次 rename 把 staging 发布为目标目录；
6. 任何失败（网络、校验、写盘、取消）都删除 staging，**不留下半安装状态**。

进度以 `SpeechModelDownloadProgress`（当前文件名、文件序号、已收字节、已完成字节、总字节、`fraction`）上报，属于展示事实，不进入任何持久文档。

## 3. 转写

### 3.1 复用既有音频解码与源时间

`transcribe_speech` 只接受 `movix.media._speech_evidence.SpeechAnalysisRequest`（与停顿测量同一请求值）：媒体路径、已确认 Audio Stream 的 `ContainerStreamBinding`、该 Stream 的首个 presentation time、源采样率、要分析的源区间，以及 16 kHz 单声道 float32 输出规格。解码经唯一共享执行 `decode_audio_with_pyav` 按 30 s 块推进并累积成**一份**信号：识别器需要整段上下文，因此这是本模块唯一的内存开销点。

- 不存在第二个解码器、第二个重采样器或第二套源时间映射；
- 音频流自身的起始偏移由该请求携带（与停顿测量一致），区间落在**源 presentation time** 上；
- 识别器返回的时间戳是相对信号的秒数，因此绝对时刻 = `analyzed_range.start + grid(seconds)`，再夹取进 `analyzed_range`；一个从 2 s 开始分析的素材，第一句就在 2 s，而不是 0 s。

### 3.2 时间戳与 cue 规则

- 量化到识别器的 20 ms 栅格（`TIMESTAMP_GRID_TICKS = 50`，`Decimal` 半入），不假装毫秒级精度；
- 夹取进 `analyzed_range`；负值、超出素材末端的值都被夹到边界，永远不会产出素材外的 cue；
- 按识别顺序输出，`start < previous_end` 时前移到前一条结束处，`end <= start` 的空区间丢弃，空白文本丢弃；
- 没有任何可用行 → `speech_transcription_no_speech`（宁可拒绝，也不产出空转写）；
- 行数上限 `MAX_TRANSCRIPTION_CUES = 400`（与 SRT 读取同一预算）；源区间上限 `MAX_TRANSCRIPTION_SOURCE = 30 min`（16 kHz 单声道 float32 约 115 MB 峰值），超限在解码前拒绝；
- 识别器输出还必须满足 `AiTranscriptInput` 与 `build_speech_evidence` 的二次校验（在素材内、有序、不重叠），因此任何来源都不能把非法 cue 送进切点校验。

### 3.3 识别器与提示

生产识别器是 `faster-whisper`（CTranslate2，CPU `int8`，`num_workers=1`，`local_files_only=True`）：只从已发布目录加载，缺文件是错误而不是在线获取。参数固定为 `language=None`（自动检测）、`beam_size=5`、`vad_filter=False`、`condition_on_previous_text=True`。

`initial_prompt`（`SPEECH_TRANSCRIPTION_PROMPT = "以下是普通话的句子，请使用简体中文。"`）属于策略的一部分：Whisper 的中文输出默认是繁体（同一素材得到「說話/壓縮」），加提示后得到「说话/压缩」。实测该提示不改变自动语言检测（英文素材仍为 `en`，概率 0.999），也不改变非中文输出的措辞，因此无条件使用。

识别器是一个可注入端口（`SpeechRecognizerPort`：`pcm, sample_rate, model_directory, cancelled`）；测试与生产共用同一套解码、量化、夹取、排序与证据装配，只有推理被替换。

### 3.4 阶段与取消

`SpeechTranscriptionStage` 三阶段：`decoding_audio` → `loading_model` → `recognizing_speech`。阶段是展示事实，随一次 `emit` 上报给 UI，任务阶段仍是既有的 `TRANSCRIBING`（不新增任务阶段或第二状态机）。

取消有两层：解码按块检查 `cancelled()` 并抛 `AudioDecodeCancelled`；识别按 segment 迭代检查，模块装载/推理本身不可中断，因此取消保证「不再产出与不再上报」，不保证立刻释放推理线程。迟到结果与取消后上报一律丢弃（job 的 `job_id` + 取消标记 + 任务阶段三重校验）。

## 4. 产品状态与 Review

`local_asr_projection(model_id, root, dependency_available, catalogue)` 给出 Review 需要的全部事实：模型展示名、固定身份、下载大小、许可、三态安装状态、可选依赖是否可用、是否正在下载与已完成比例。`ready` 要求「依赖可用 + 状态 `ready` + 不是下载中」，因此 Review 只承诺一次确认的任务真能做到的事。

Review 的模型行同时给出：`<展示名> · <大小> · <许可>`、当前状态的一句话、以及唯一的用户动作（`Download model` / `Re-download model` / `Downloading…` / `Installed`）。下载只能由该动作触发；选择「本机自动转写」本身不联网、不写盘。模型未就绪时确认按钮不可用，并给出「请先安装模型」的原因。

模型目录（root）、catalogue、依赖判定与识别器都由 `AssistantSpeechBackend`（`movix.ui.qt._workspace_assistant_ai`）这一个组合根注入；生产留空即用环境事实，测试注入临时目录、微型固定模型与脚本识别器。

## 5. 失败词汇与可重试性

| code | 含义 | 可重试 |
| --- | --- | --- |
| `speech_model_unknown` | 不在 catalogue 内 | 否（需新模型来源） |
| `speech_model_store_unavailable` | 没有可用的应用数据目录 | 否 |
| `speech_model_download_failed` | 网络/读取失败 | 否（需用户再次触发下载） |
| `speech_model_verify_failed` | 字节数或 SHA-256 不符（含中断） | 否（同上） |
| `speech_model_write_failed` | 写盘或发布失败 | 否 |
| `speech_transcription_dependency_missing` | 未安装可选 `faster-whisper` | 否 |
| `speech_transcription_model_missing` | 模型未安装/未发布 | 否 |
| `speech_transcription_model_unreadable` | 已发布目录无法加载 | 否（重新安装） |
| `speech_transcription_source_too_long` | 超过 30 min 上限 | 否 |
| `speech_transcription_too_many_cues` | 超过 400 行 | 否 |
| `speech_transcription_no_speech` | 没有可用语音 | 是 |
| `speech_transcription_failed` | 识别器运行期失败 | 是 |
| `speech_transcription_pcm_shape` | 解码输出形状异常 | 是 |
| `ai_voiceover_*`（既有） | 证据装配/切点校验失败 | 按既有语义 |

安装类失败（前 8 项）与转写类失败（其余）在 `AiSpeechEvidenceFailure.retryable` 上分开：安装类失败要求用户先行动（安装依赖、下载/重新下载模型、改选导入 SRT），因此任务的 Retry 不承诺能自行成功；转写类失败可在同一冻结选择上 Retry。

## 6. 数据边界

- 转写在本机完成：解码在本机、推理在本机、文本落在本会话内存；
- **不上传**音频、代理、原媒体、文件名、本地路径或模型目录；证据载荷（`movix.ai.voiceover-evidence.v1`）只含不透明 Asset/Stream 身份、精确 cue 区间与文本、精确停顿区间、门限与策略 token、覆盖限制，以及本机转写时的 `transcript_source = {kind: "local_asr", model, detected_language, …}`；
- 本机转写不是「用户提供的文本」：证据的 `coverage_limits` 与补查窗口的说明都明确写出「在本机识别，词可能听错，即使时间区间正确」，避免把识别结果当作人类校对稿；
- 转写与证据都是 session-only：不进入 Project、history、dirty、revision、Recovery 或任何持久文档；关助手、切标签、关标签即丢弃；
- 模型目录是可重建派生数据，删除即重建；清理只触及 Movix 精确拥有的 `models/speech` 内容。

## 7. 实测（Windows CPU `int8`，2026-12-03）

样本是 Windows SAPI（Microsoft Huihui Desktop）合成的约 147 s 中文口播，含明确结论句、专名（北京/上海/成都/movix）、数字（37/124/18%/63%/4000/50/1）与要重复的论据；脚本本身作为「参考文本」。**这不是真人讲述素材，也不是人工校对稿**，因此默认模型选择是暂定值。

| 模型 | 下载 | 冷启动端到端 | 预热端到端 | 峰值 RSS | 检测语言 | 行数 |
| --- | --- | --- | --- | --- | --- | --- |
| `whisper-base-multilingual` | 147.9 MB | 8.84 s | 8.59 s | 384 MB | `zh` 1.0 | 16 |
| `whisper-small-multilingual` | 486.2 MB | 26.03 s | 25.97 s | 787 MB | `zh` 0.998 | 16 |

措辞对照（同一素材、无人工修正）：

| 事实 | base | small | 参考 |
| --- | --- | --- | --- |
| 数字 | 37 / 124 / 18% / 63% / 4000 / 50 全对 | 同上，全对 | 三十七 / 一百二十四 / 18% / 63% / 四千兆 / 五十秒 |
| 城市专名 | 「北京, 上海和**程度**」 | 「北京、上海和成都」 | 北京、上海和成都 |
| 领域专名 | 「**所引**」「**教验/教宴**」 | 「**锁隐**」「**教宴**」 | 索引 / 校验 |
| 句子结构 | 「剪辑**是**真正需要的**指示**前两秒」「**Moviex**」 | 「剪辑师真正需要的**只是**前两秒」「**Movics**」 | 剪辑师 / 只是 / movix |

结论：两者数字与语言判定都正确，专名都不可靠（不能作为剪辑依据）；`small` 的句子结构与连接词明显更接近原文，正是「保留结论与必要论据」判断所依赖的部分，代价是约 3 倍 CPU 时间与约 2 倍内存。因此默认取 `whisper-small-multilingual`，并标注为**暂定**：真人讲述 + 人工校对稿的同批对照尚未执行（见 §8）。

断网验证：在禁止 `socket.connect`/`create_connection` 与 `urllib` 的进程内用 `small` 完成一次完整转写（28.18 s，`zh` 0.998，16 条 cue，覆盖 147 s，输出为简体），证明已发布模型可离线转写且该路径不尝试联网。

FlashAttention 未启用（CPU `int8` 路径不需要）；`cpu_threads` 使用运行时默认值。以上是同机单次数据，不是性能门。

## 8. 非目标与待补证据

非目标：工程内转写管理（持久转写、多素材转写、按词时间戳/karaoke）、说话人分离、音频事件分类、CLI/MCP 转写入口、GPU/自动设备选择、模型热切换、批量预下载、跨工程模型共享策略、转写编辑 UI。

待补证据：

- 真人中文口播 + 人工校对稿的 base/small 同批对照（结论句、专名、数字、时间戳偏差），据此确认或改写默认模型；
- 同一 3 分钟真实素材上「自动转写 + 口播精剪」与「人工 SRT + 口播精剪」各自生成约 45 s 成片的对照（关键句保留、断句、实际时长、需手修剪点数、总耗时）；
- 正式物理窗口下的长素材转写体验（进度可读性、内存占用观感）与真实声音/DPI 证据。

## 9. 验证入口

| 范围 | 入口 |
| --- | --- |
| catalogue 固定性、未知模型拒绝、目录身份、三态判定、下载/校验/发布/取消/网络失败/修复未完成目录 | `tests/media/test_speech_models.py` |
| 解码复用与源时间映射、量化/夹取/排序、无语音、缺模型、超长素材、取消、阶段顺序、依赖缺失、目录不可加载、中文提示 | `tests/media/test_speech_recognizer.py` |
| 安装投影与依赖门、转写 job 的阶段与证据、证据载荷的 `local_asr` 与非路径约束、安装类/转写类失败的可重试性、取消后零上报、安装 job 的进度与失败 | `tests/app/test_ai_local_asr.py` |
| SRT 来源回归（同一证据装配、同一载荷不含路径） | `tests/app/test_ai_voiceover.py`、`tests/app/test_ai_edit_task_voiceover.py`、`tests/ui/test_qt_workspace_assistant_voiceover_semantic.py` |
| 正式 Workspace：两种来源、安装前阻断与显式下载、后台转写、发送字段、预览零写入、Apply/Undo/Redo、失败后 SRT 入口仍在与 Retry | `tests/ui/test_qt_workspace_assistant_transcribe_semantic.py` |
| 文案可达性与 `.qm` 一致性 | `tests/ui/test_qt_ui_text_consistency.py`、`tests/ui/test_qt_translation.py` |
