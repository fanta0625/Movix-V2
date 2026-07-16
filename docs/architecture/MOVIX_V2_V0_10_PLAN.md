# Movix v2 v0.10 桌面带声音 A/V 同步预览计划

## 文档状态

- 状态：v0.10.1–v0.10.4 全部完成；用户已于 2026-07-16 确认真实窗口、扬声器同步与操作手感人工验收通过，v0.10 全阶段最终完成。v0.11.1 实施门槛已解除。
- 设计日期：2026-07-15。
- 前置成果：v0.1 至 v0.9 已完成；v0.10.1–v0.10.3 已完成 sample/phase、纯 coordinator/fakes 与 PyAV/QAudioSink backend。v0.10.4 已把正式 `timeline_viewer.py` composition root 切换到唯一 `AVPreviewCoordinator`、Qt A/V adapters 和 AV state panel。当前自动测试基线为 590 passed、0 skipped。
- 本阶段定位：在不改变 Core 工程真相、Project JSON 或 editing history 的前提下，为第一代 Qt 桌面产品建立可播放、可暂停、可 seek、可跨硬切/gap/相邻 Clip 边界运行的带声音 A/V 同步预览。
- 真实来源：本文固定战略总对话确认后的 v0.10 阶段契约；v0.10.1 的公开 sample/time 行为写入 `docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md` 与语言无关向量，v0.10.2 的平台无关 transport 行为写入 `docs/app/AV_PREVIEW_COORDINATION_V0_1.md`。契约和测试固定已实现公开行为，后续真实 backend/Qt 实际运行行为仍以对应代码与测试为准。
- 历史冲突处理：v0.8 历史计划开头仍保留“最终鼠标复测等待中”、mobile-first 与 Qt reference-only 旧状态，v0.9 已完成计划仍把“进入 v0.10 独立设计”记作当时下一步；当前 PROJECT_CONTEXT、产品/可移植性文档、本计划状态与本任务输入已明确 v0.8/v0.9 完成、desktop-first 路线及 v0.10 战略确认。本文沿用当前来源，不追改已完成历史计划。
- v0.10.1 范围：实现纯 Python resolution/sample-time API、测试与契约文档；未新增或调整依赖，未修改 Project JSON、Simple Plan、Qt、PyAV backend、transport、测试媒体 fixture 或产品方向。
- v0.10.2 范围：实现纯 Python app transport/state/ports/fakes、确定性调度和 editing refresh；未新增或调整依赖，未修改 Core、Project JSON、Simple Plan、Qt、PyAV backend、测试媒体 fixture 或产品方向。

本文使用的“sample”有三种不同含义，不能混用：

1. 逻辑时间：Project 中由精确 Time / TimeRange 表达的连续半开区间。
2. 物理 source sample：解码后、由物理音频流 PTS 和 sample rate 定位的 PCM sample。
3. 输出 sample：写给一次具体音频设备格式的 PCM frame；多声道中同一时刻的全部 channel samples 合称一个 output frame。

Project 和 history 只保存第 1 类时间。第 2、3 类都是一次消费结果。

## 1. 目标、非目标与用户闭环

### 1.1 目标

1. 用户打开合法的 bound linked A/V 工程后，可以从正式 Qt 路径 play、pause、seek，并听到当前可见视频所关联的原声音频。
2. 在相邻 linked Clip、硬切、Timeline gap、Clip start/end 与 Timeline EOS 处，声音、画面和 playhead 使用同一 Timeline 时间轴，不残留上一段 PCM 或上一帧。
3. 固定平台无关的逻辑 AudioClip source time 到物理 PTS/sample 以及输出 sample grid 的映射、裁剪、半开边界与舍入规则。
4. 使用音频输出消费进度作为有声音预览的 master clock；固定视频等待、丢帧、重缓冲和时钟中断处理，不通过悄悄改变 Project 或音频逻辑时间消除漂移。
5. 固定 play、pause、seek、gap、outside、EOS、error、close 与编辑后 refresh 的状态转换。
6. 将 Project 解析、媒体解码/重采样、PCM 缓冲、音频设备、Qt 呈现和线程生命周期分层；所有跨线程结果携带 generation。
7. 对 binding 缺失、媒体离线、物理流不匹配、PTS/sample 不可用、解码失败、重采样失败和音频设备失败给出稳定错误语义与恢复边界。
8. 复用现有 PyAV、PySide6、严格 binding、display transform、PreviewCoordinator generation 和真实 fixtures；不重复定义 Core Stream ID 或媒体时间。
9. 建立纯函数向量、fake clock/fake audio device、无真实设备集成测试、真实 Qt/device smoke 四层证据。
10. 为 v0.11 最小硬切 MP4 导出留下可复用的逻辑区间与 sample-grid 契约，但不在 v0.10 实现 exporter。

### 1.2 非目标

- 不实现代码、依赖、测试或 fixture；本文只做设计与阶段计划。
- v0.10 实施也不做 MP4 导出、编码、mux、stream copy、渲染队列或临时输出文件；这些属于 v0.11。
- 不做多音源混音、音乐床、任意 audio Track 叠加、gain/pan、mute/solo、automation、响度、波形、降噪、声效、crossfade 或专业音频路由。
- 不做 J/L cut、detach/unlink、变速、反向、转场、特效、字幕渲染、多画面合成或专业 NLE transport。
- 不把 audio-only Timeline 或未关联 audio Clip 提升为 v0.10 的正式产品播放包络；它们保持合法工程数据，但本阶段不定义独立音频节目选择。
- 不承诺 bit-exact PCM、专业广播级 lip-sync、跨声卡相同硬件延迟、无损重采样或所有 codec/container/device 组合。
- 不把 decoder、container、resampler、PCM buffer、QAudioSink、device ID、clock、playhead、播放状态或错误写入 Core、Project JSON 或 history。
- 不修改 Project JSON v0.2、Simple Plan JSON v0.1、Core Stream ID、binding、presentation_offset 或 AVClipLink。
- 不把音频 source_range 对齐或舍入到 sample 后写回 Project/history；不让一次设备协商结果成为工程字段。
- 不启动移动端、服务端、上传、云工程、共享原生 Core、FFI/RPC 或跨平台统一播放器框架。
- 不在 v0.10 承担 v0.12 的设备选择 UX、恢复向导、安装器、依赖打包和完整发布许可审计。

### 1.3 用户可验证闭环

~~~text
合法 bound linked A/V Project
             ↓
movix.app 解析当前可见视频与其 AVClipLink
             ↓
精确 Timeline/source 区间 + 严格 video/audio binding
             ↓
PyAV 解码视频与音频，音频重采样为一次输出格式
             ↓
QAudioSink 消费 PCM 并提供 audio master progress
             ↓
Qt 按 master clock 呈现画面、playhead、gap 与 EOS
             ↓
play / pause / seek / hard cut / edit refresh 均丢弃陈旧 generation
~~~

阶段完成的用户结果不是“能听到一声”即可。必须能在正式 bound sample 上连续播放，看到和听到可诊断的 flash/tone 标记；跨相邻 Clip 和 gap 无上一段残留；seek、pause/resume、编辑/undo/redo 后不播放旧 buffer；离线、unbound 和设备失败有明确错误且 Project/history 不变。

## 2. 现有能力盘点与必须复用的边界

### 2.1 当前已经存在

| 能力 | 当前事实 | v0.10 复用方式 |
| --- | --- | --- |
| Core 时间 | Time / TimeRange 为精确有理数，Clip 区间左闭右开，禁止 float 工程时间 | 所有计划、边界和时钟位置继续使用 Time；只在 Qt API 适配边界读取整数微秒 |
| 视频解析 | resolve_video_at() 返回 content/gap/outside、visible layer、source/sample time | 继续作为视频真相，不在 Qt/decoder 中重算可见层或 source time |
| 音频逻辑时间 | AudioClip source_range 连续精确，不受 sample_rate 网格限制 | v0.10 只在消费结果量化；原值和 link 关系保持不变 |
| A/V 关系 | AVClipLink 固定 same Asset、相同 Timeline range 与共同 Asset presentation range | 当前可见 video Clip 的 link 明确选择其原声 partner，不从 Track 邻近或 metadata 推断 |
| 物理绑定 | ContainerStreamBinding 使用全局 container index + kind + optional format ID | 视频和音频消费者都执行相同严格选择；unbound 不回退唯一流 |
| 媒体探测 | MediaProbe 保存首 PTS、presentation_offset、sample_rate、cadence 与 display transform | 真实播放重新读取物理 PTS，并对选中 pair 的 offset 差做一致性检查 |
| 预览协调 | PreviewCoordinator 拥有 playhead/play/pause/seek、generation 和编辑后 refresh | 保留 generation 防陈旧思想；A/V 状态机不把设备或 buffer 放入 Project |
| Qt 视频 | RealMediaAdapter 单工作线程、严格 binding、detached QImage、close 等待 worker | 可复用 URI、binding、QImage 与错误映射；连续播放不能继续每帧重开 container |
| fixtures | 30000/1001 + 48 kHz offset、四流、video-only、VFR、rotation | v0.10 先复用，再增加明确 flash/tone 与 cut/gap 的同步 fixture |

### 2.2 当前实现不能直接扩张为 A/V 播放器的部分

1. PreviewCoordinator.advance() 每次只前进一个 Timeline frame；它没有连续 audio clock、sample cursor、buffer 水位、device epoch 或 underrun。
2. RealMediaAdapter 对每个 PreviewRequest 独立打开 container、seek、解一帧；连续音频不能按这个模型每个 Timeline tick 重开和重采样。
3. PreviewStatus 把 frame/gap/outside 与 loading/error 混在一个状态维度中；A/V 播放需要把 transport 状态与 visual 内容状态分开。
4. 当前 QTimer 是静音参考 transport 的推进源；有声音时不能继续让 UI timer 当 master。
5. generation 可以过滤尚未呈现的 frame/error，但不能撤回已经写入声卡 ring buffer 的旧 PCM。seek/edit/close 必须显式 reset device buffer。
6. 当前 PreviewRequest 只有视频 binding/transform；没有最大连续区间、linked audio partner、输出格式、sample window 或 playback epoch。
7. 当前测试没有 fake audio device、processed-duration clock observation、underrun、PCM 边界、重采样、音频 device error 或真实 acoustic smoke。

因此 v0.10 应建立新的 A/V playback session/adapter，而不是在现有单帧 RealMediaAdapter 中追加一个 play_audio() helper。

## 3. v0.10 产品播放包络与音频选择规则

### 3.1 推荐节目选择：当前可见视频的 linked original audio

v0.10 只播放当前 visible video Clip 通过 AVClipLink 明确关联的 audio member。选择顺序固定：

1. 对 exact transport position 计算不晚于它的 video_time（向下对齐到 Timeline edit rate）；在该 video_time 调用 resolve_video_at()。position==duration 直接是 outside/EOS。
2. content 时只取 resolution.visible，不播放被上层完全覆盖的视频层。
3. 通过 Timeline.find_av_clip_link_for_clip(visible.clip_id) 查询关系。
4. 有 link 时只选择 link.audio_clip_id 指向的 AudioClip/AudioStream。
5. 无 link 时返回显式 silence reason，不扫描任意 audio Track，不按同 Asset、同 range、唯一 audio stream 或 metadata 猜 partner。
6. gap 产生 silence segment；outside/EOS 不再产生输出 sample。

| Timeline 状态 | v0.10 音频结果 |
| --- | --- |
| visible video 有合法 AVClipLink | 播放该 link 的 audio member |
| visible video 未关联或 Asset 是 video-only | 静音预览，不报错 |
| 上层 visible video 未关联、下层 video 有 link | 静音；被覆盖层的原声不播放 |
| Timeline video gap | 输出确定长度的零 PCM，使 audio master 连续穿过 gap |
| linked audio Stream unbound | media_binding_missing；不得静音降级 |
| linked audio 媒体离线/流不匹配/解码失败 | 明确错误并停止该 playback epoch；不得继续无声假装成功 |
| unlinked audio Clip 或 audio-only Timeline | 工程仍合法；v0.10 不把它作为正式节目源 |

该选择是产品预览政策，不是新的 AVClipLink 领域不变量。未来加入音乐、多轨混音或 audio-only 播放时必须另升 playback/mix 契约，不能改变既有 Project 来追认 v0.10 的选择。

### 3.2 最大连续 segment

app 每次从一个 exact transport position 生成最大连续 PreviewSegment；节目选择使用第 3.1 节的 floor-aligned video_time：

- content segment 的 end 是当前 visible video/audio linked pair 的共同 Timeline end。
- 上层 visible layer 在更早时间开始或结束时，segment 必须在该覆盖边界切断。
- gap segment 的 end 是下一个 video content start 或 Timeline duration。
- 从 pause exact position、underrun 重锚或编辑 refresh 恢复时，segment start 是该 exact position，audio source start 按 S0 + (position - 原 Clip Timeline start) 精确平移；不能退回 video_time 重播一帧音频。
- 相邻 Clip 即使引用同一 Asset/Stream，也在 Clip 边界形成两个逻辑 segment；可以复用打开的 container，但不能合并掉 hard-cut 边界。
- 每个 segment 都是左闭右开；相邻 segment 共享同一个精确边界，没有重叠或逻辑空洞。

## 4. 推荐架构与模块依赖

### 4.1 推荐模块图

~~~text
movix.core Project / resolve_video_at() / AVClipLink
                         ↓
             movix.app preview plan
     visible video + linked audio + exact segment ranges
                         ↓
           platform-neutral playback DTO/state machine
               ↙                         ↘
movix.media audio sample mapping      movix.ui.qt video adapter
pure Time→sample window               PyAV video decode → QImage
               ↓                         ↑
PyAV audio decode/resample worker        │
               ↓                         │
bounded PCM blocks + generation          │
               ↓                         │
movix.ui.qt QAudioSink adapter ── processed-duration observation
                         ↓
                Qt panel / playhead
~~~

### 4.2 movix.core

- 保持当前纯领域模型与 resolve_video_at()；不依赖 media、app、PyAV 或 Qt。
- 推荐不为 v0.10 新增 Core Project 字段或 Project JSON schema。
- AVClipLink、presentation_offset、source_range 和 binding 的现有语义不变。
- 如果实施中发现 app 无法仅用公开 Core API 生成 PreviewSegment，应先证明缺口，再新增最小纯只读 Core 查询；不能为了播放器便利把 sample/device 状态放入 Core。

### 4.3 movix.app

- 持有当前 Project、Timeline ID、transport intent、generation、playback epoch 和纯状态。
- 使用 resolve_video_at()、link 查询和 Project 公共查询生成不可变 PreviewSegment / VideoDecodeRequest / AudioDecodeRequest。
- 固定“visible linked original audio”节目选择、play/pause/seek/EOS/edit-refresh 状态机和同步政策。
- 不打开文件、不导入 PyAV/PySide6、不拥有 QAudioSink 或 QImage。
- 可以消费 movix.media 的纯 sample-window API；不能接触 PyAV frame/container/resampler。
- 可以依赖 movix.media 已公开的纯值、probe/import 与 playback API；这一方向与现有 app.bootstrap 调用 probe/import 的事实一致。

### 4.4 movix.media

- 在现有 probe/import/binding 之外增加职责明确的 audio_time.py 或 playback_audio.py；不创建 utils.py/common.py。
- 公开纯 AudioOutputSpec、AudioSampleWindow 与 exact Time→sample 计算；纯函数只依赖标准库/Core 值。
- PyAV 私有实现负责严格选择 audio stream、PTS 校验、decode、AudioResampler 和 PCM block；PyAV 对象不越过 worker/backend 边界。
- movix.media 不决定 Qt widget、QAudioSink 状态或 UI 文案。
- 同一 URI 的 video/audio worker 必须复用严格 binding 算法；不得解析 Core Stream ID。

### 4.5 movix.ui 与 movix.ui.qt

- 纯 movix.ui DTO 可以表达 transport、visual、buffer、clock kind 和结构化错误，但不包含 Qt 对象或 PCM。
- movix.ui.qt 负责 QAudioDevice/QAudioFormat 协商、QAudioSink、QIODevice 写入、Qt timer 唤醒、QImage 呈现和窗口生命周期。
- Qt adapter 把协商结果转换为不含 Qt 类型的 AudioOutputSpec，再交给 app/media 计算 sample window；app 不反向查询 QAudioDevice。
- QGraphicsItem、PreviewPanel、QAudioSink 与 worker 都不是 Project 数据源。
- Qt 只根据 app state/request 工作；不得查询 Project、寻找 partner、计算 source/sample range 或修复 binding。

### 4.6 依赖方向

~~~text
movix.ui.qt ─────→ movix.app ─────→ movix.core
     │                  │
     │                  └────→ movix.media public pure/probe/import/playback API ─────→ movix.core
     │
     └────→ movix.media PyAV backend ─────→ movix.core values
~~~

继续禁止：

- movix.core → movix.media / app / Qt
- movix.media → movix.app / Qt
- movix.app → PyAV / PySide6
- movix.editing → media / app / Qt
- Qt Scene → Project mutation 或 sample mapping

### 4.7 架构备选

| 方案 | 优点 | 问题 | 结论 |
| --- | --- | --- | --- |
| app 计划 + movix.media sample/backend + Qt device adapter | 领域选择、物理媒体和平台设备各有单一所有者，可用纯 fake 验证 | 新增明确的 playback state/port | 推荐 |
| 把 audio resolver/sample mapping 放入 Core | 所有消费者可直接调用 | 物理 sample/output format 是消费策略；visible-linked节目选择也是产品政策，会扩大Core职责 | 不选；Core只保留Project决定的精确时间与link |
| 全部放入 movix.ui.qt | 接线最快 | Qt会重算partner/source/sample并成为第二工程真相，未来v0.11也无法复用 | 禁止 |
| 单一高层QMediaPlayer session | 内建A/V和device lifecycle | 毫秒position、Qt track index、跨Asset/gap和binding不可验证 | 不选，详见第10节 |
| 音视频共用一个decode worker | container可少开一次 | video decode/QImage可能饿死audio master，backpressure难隔离 | 不推荐；只可在有性能证据后重新评估 |

## 5. 平台无关 audio time/sample resolution 契约

### 5.1 三个坐标系

对一个 linked audio segment：

~~~text
Timeline range:          [T0, T1)
AudioClip local range:   [S0, S1)
Asset presentation:      [P0, P1)

S1 - S0 == T1 - T0
P0 = audio_stream.presentation_offset + S0
P1 = P0 + (T1 - T0)
~~~

任意 t ∈ [T0, T1) 的逻辑 local source time：

~~~text
source_time(t) = S0 + (t - T0)
asset_time(t)  = audio_stream.presentation_offset + source_time(t)
~~~

同一 AVClipLink 已保证 video/audio 的 asset_time(t) 相同。v0.10 不重新推断或修正这个关系。

### 5.2 精确边界到 sample index 的唯一舍入

定义对任意非负精确 Time t 和正整数 sample rate R：

~~~text
Q_R(t) = ceil(t * R)
~~~

计算必须直接对 Time 的有理数做整数 ceil，不得先转 float、毫秒或微秒。

半开区间 [a, b) 在 sample grid R 上的规范 index range 是：

~~~text
[Q_R(a), Q_R(b))
count = Q_R(b) - Q_R(a)
~~~

含义是：选择 sample presentation time n/R 满足 a <= n/R < b 的全部 sample。它带来以下不变量：

1. 左边界绝不选取 presentation time 早于 a 的 sample。
2. end sample 不属于区间。
3. 相邻 [a,b) 与 [b,c) 使用同一个 Q_R(b)，不会重叠或累计一 sample 空洞。
4. 每个边界的消费量化误差严格小于一个 sample period。
5. 量化结果只存在于 AudioSampleWindow，不修改 a/b。

例如，一个 30000/1001 Timeline 的首帧边界是 1001/30000 秒；在 48 kHz 上：

~~~text
(1001 / 30000) * 48000 = 8008 / 5 = 1601.6
Q_48000(1001 / 30000) = 1602
~~~

所以 [0, 1001/30000) 拥有 output/source index [0,1602)，右侧 segment 从 1602 开始。Project 中的切点仍是精确 1001/30000，不会被写成 1602/48000。

### 5.3 输出 sample grid 必须锚定绝对 Timeline

一次设备协商得到 output rate Rout 后，任何 Timeline segment [T0,T1) 的输出范围固定为：

~~~text
output_start = Q_Rout(T0)
output_end   = Q_Rout(T1)
~~~

不能对每个 Clip 单独计算 round(duration * Rout) 再累计，因为逐 Clip rounding 会在长 Timeline 产生漂移。

输出 sample k 的规范 Timeline presentation time 是：

~~~text
timeline_time(k) = k / Rout
~~~

当 k 位于当前 segment 的 output range 时，其精确逻辑 source time 是：

~~~text
source_time(k) = S0 + (timeline_time(k) - T0)
~~~

第一次 play、任意 seek、pause/resume 与 gap 后仍使用同一个绝对 Timeline output grid。playback epoch 只改变设备计数的零点，不改变 sample 所属 Timeline index。

### 5.4 物理 audio frame、PTS 与 local sample time

真实 decoder 必须严格选择绑定的物理 audio stream。对一个 decoded AudioFrame：

~~~text
frame physical presentation = frame.pts * frame.time_base
sample i physical time       = frame.pts * frame.time_base + i / frame.sample_rate
local sample time            = sample i physical time - physical_first_presentation_time
~~~

- frame.pts、frame.time_base 和正 sample_rate 缺一不可；不能通过“前一帧长度累计”长期猜 PTS。
- physical_first_presentation_time 使用重新打开媒体后实际可验证的首 presentation PTS，不直接把 Core presentation_offset 当物理 PTS。
- Core declared sample_rate 非空时必须与实际物理 sample rate 相等；为空时可以使用实际正 sample rate 完成本次消费，但不得写回 Project。流内 sample rate/layout 改变在 v0.10 明确失败。
- 在连续、从 local time 0 开始的标准 PCM grid 上，选择 [S0,S1) 等价于 [Q_Rsrc(S0), Q_Rsrc(S1))。
- 对 frame PTS 有合法非零 offset 的容器，以逐 sample 的精确 local presentation time 判断归属；不能假设第一 packet 的 sample index 为零。
- 遇到缺失、倒退、重叠或不可解释的 PTS discontinuity 时显式失败；v0.10 不静默插值、重复或删除内容 sample。

seek 只用于取得解码起点，不决定最终 sample：

~~~text
physical_target_time = physical_first_presentation_time + S0
seek_pts = floor(physical_target_time / stream.time_base)
~~~

backend 必须向前 decode 并丢弃不属于规范 source range 的 sample。不能把 seek 返回的第一帧当作精确命中。

### 5.5 resampler 时间相位

整数 source sample 区间只回答哪些输入 sample 归当前 segment 所有，不能单独决定重采样相位。对 Timeline segment `[T0,T1)`、逻辑 source range `[S0,S1)`，设 `p` 为某个物理 source sample 的精确 presentation time，则该 sample 在 Timeline 上的时间必须满足：

~~~text
timeline_time = T0 + ((p - physical_first_presentation_time) - S0)
~~~

其中 `physical_first_presentation_time` 是重新打开并严格选择物理流后验证的首 presentation PTS；`p - physical_first_presentation_time` 是流内逻辑 source time。这个映射与第 5.3 节互为同一仿射关系，因此每个 output frame `k` 必须对应：

~~~text
timeline_time(k) = k / Rout
source_time(k)   = S0 + (timeline_time(k) - T0)
~~~

实现规则：

1. 送入 `AudioResampler` 的 input PTS/time_base 必须重基到上述 Timeline 映射，或者实现必须用测试证明采用了数学上等价的相位传递方法；不能让 resampler 把“第一个被选中的整数 source sample”误当作 `T0`。
2. 输出 PCM frame `k` 的时间归属由绝对 output index `k` 决定，其采样相位必须对应既有 `source_time(k)`；resampler delay、FIFO 和 flush 只能影响内部预取，不能平移这一对应关系。
3. 只按 `[Q_Rsrc(S0),Q_Rsrc(S1))` 选输入 sample，再把 resampler 输出裁成目标 frame count，不足以证明正确。该做法在非零或分数 `T0/S0`、非零首 PTS、不同 source/output rate 时可能得到正确长度但错误相位。
4. hard cut 两侧可以分别 reset resampler，但每侧都必须从自己的精确 `T0/S0/physical_first_presentation_time` 重建相位。若相邻 segment 在逻辑上连续引用同一 source，边界两侧必须与一次连续映射具有相同时间相位，不得因 reset 多出、少掉或整体平移一个 sample。
5. 本契约固定时间相位、ownership、PTS 和 frame count，不要求跨 FFmpeg/平台得到 bit-exact 插值数值。

v0.10.1 的纯向量先固定 `source_time(k)` 与相邻相位；v0.10.3 的 PyAV 集成测试再证明实际 `AudioResampler` PTS/rebase 与 marker PCM 满足同一关系。

### 5.6 presentation_offset 的重新验证

linked pair 打开后应比较：

~~~text
actual_audio_first - actual_video_first
saved_audio_presentation_offset - saved_video_presentation_offset
~~~

两者必须精确相等，或在 container time base 可表示性导致的已定义单 tick 包络内相等；推荐初版要求精确相等，fixture 不满足时先修正探测/读取契约，不扩大容差掩盖媒体替换。

不匹配返回 media_presentation_offset_mismatch。backend 不写回 Project offset，也不重新 link。

### 5.7 裁剪、codec priming 与 end padding

- Clip source range 继续左闭右开；physical sample 归属只按 presentation time 判断。
- codec 为 seek 需要的 packet preroll、AAC priming 或 resampler filter context 可以被解码，但不改变 owned source sample range。
- decoder 必须尊重可观察的 frame PTS；不能仅按 packet 顺序把 codec delay 当内容。
- end padding 只有 presentation time 落入 [S0,S1) 时才能进入内容；已超出 end 的 sample 必须丢弃。
- source range 已由 Core 验证不超过已知 Stream duration；真实媒体仍缺少所需 sample 时返回 media_audio_sample_unavailable，不用零填充伪造内容。
- 只有 gap/silence segment 可以生成零 PCM；content decode failure 不降级为静音。

### 5.8 重采样与输出长度

推荐使用 PyAV AudioResampler（底层 FFmpeg libswresample）把选中的 mono/stereo PCM 转成 AudioOutputSpec。

规则：

1. 目标 output frame 数永远是 Q_Rout(T1) - Q_Rout(T0)，不接受 resampler 自己决定 Timeline 时长。
2. source sample rate、layout、format 与设备输出不同时允许重采样/format conversion；这不等于多音源混音。
3. source rate 等于 output rate，但 S0 位于两个 source samples 之间时，仍按第 5.2、5.4、5.5 节的 sample ownership 与相位处理，不能把 Project boundary 改为最近 sample。
4. 每个 hard cut、gap、seek、edit refresh 和 generation change 都重置 resampler/FIFO 状态；上一 segment 的 filter delay 不得进入下一 segment。
5. 对当前 segment flush resampler 后，按规范 output range 裁掉多余 tail。若仍少于目标 count，content 返回 media_resample_output_short；只有 silence segment补零。
6. 不在 v0.10 做随时钟漂移变化的动态 sample-rate compensation、time stretch 或 sample drop/dup。音频是 master，视频追随音频。
7. PCM 数值、dither 和具体滤波器不作为跨平台 bit-exact 契约；时间戳、sample ownership、输出 count、边界无重叠和错误行为是契约。

### 5.9 输出格式协商

推荐 v0.10 初始协商顺序：

1. 取得默认 `QAudioDevice`；没有默认输出设备时返回 `audio_output_device_missing`。
2. 按顺序构造候选：首先是 48 kHz、stereo、`Int16` interleaved PCM；受限 fallback 只允许设备 `preferredFormat()` 中正 sample rate、1 或 2 channels，以及 backend 明确映射的 `UInt8/Int16/Int32/Float` 格式。
3. 每一个候选 `QAudioFormat` 都必须逐一调用当前设备的 `QAudioDevice.isFormatSupported(candidate)` 做精确组合验证；只有返回 true 才能转换为 `AudioOutputSpec`。即使候选来自 `preferredFormat()` 也执行同一检查。
4. `minimum/maximumSampleRate`、channel count 范围或 supported sample formats 只可用于诊断/过滤，不能把各能力范围自由组合后猜测一个设备支持的格式。
5. 所有候选均未通过精确验证时返回 `audio_output_format_unsupported`；不猜 surround downmix，也不静默改用未验证组合。
6. mono/stereo source 到 mono/stereo output 的 layout conversion 由明确 PyAV/FFmpeg layout 完成；不从裸 channel count 猜未知 layout。

协商结果只进入 AudioOutputSpec 和当前 playback session。它不写入 Project，也不要求所有机器选择相同 Rout；跨设备确定性体现在同一个 Rout 下得到相同 index range。

设备新增、移除或默认 format 改变时，当前 generation 先停止并 reset；重新协商得到新的 AudioOutputSpec 后才建立新 generation/device epoch。不能在同一 output sample stream 中途改变 rate/format。

### 5.10 v0.10.1 已确认 API

以下名称已由 v0.10.1 公共导出与 `AUDIO_PLAYBACK_RESOLUTION_V0_1.md` 固定：

~~~python
class PreviewAudioSilenceReason(str, Enum):
    VIDEO_GAP = "video_gap"
    VISIBLE_VIDEO_UNLINKED = "visible_video_unlinked"
    VIDEO_ONLY_ASSET = "video_only_asset"


@dataclass(frozen=True, slots=True)
class AudioOutputSpec:
    sample_rate: int
    channel_count: int
    sample_format: AudioSampleFormat


@dataclass(frozen=True, slots=True)
class AudioSampleWindow:
    timeline_range: TimeRange
    source_range: TimeRange
    source_sample_rate: int
    output_spec: AudioOutputSpec
    source_start_sample: int
    source_end_sample: int
    output_start_frame: int
    output_end_frame: int

    @property
    def output_frame_count(self) -> int: ...

    def timeline_time_for_output_frame(self, output_frame: int) -> Time: ...

    def source_time_for_output_frame(self, output_frame: int) -> Time: ...

    def physical_phase_time_for_output_frame(
        self,
        output_frame: int,
        *,
        physical_first_presentation_time: Time,
    ) -> Time: ...


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioContent:
    timeline_id: EntityId
    timeline_range: TimeRange
    link_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    linked_video_stream_id: EntityId
    uri: str
    source_range: TimeRange
    asset_presentation_range: TimeRange
    declared_sample_rate: int | None
    binding: ContainerStreamBinding | None
    linked_video_binding: ContainerStreamBinding | None
    presentation_offset: Time
    linked_video_presentation_offset: Time


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioSilence:
    timeline_id: EntityId
    timeline_range: TimeRange
    reason: PreviewAudioSilenceReason


PreviewAudioResolution = (
    ResolvedPreviewAudioContent
    | ResolvedPreviewAudioSilence
    | ResolvedPreviewOutsideTimeline
)


def resolve_preview_audio_at(
    project: Project,
    timeline_id: EntityId,
    at: Time,
) -> PreviewAudioResolution: ...


def resolve_audio_sample_window(
    *,
    timeline_range: TimeRange,
    source_range: TimeRange,
    source_sample_rate: int,
    output_spec: AudioOutputSpec,
) -> AudioSampleWindow: ...


def map_audio_physical_time_to_timeline(
    *,
    physical_time: Time,
    physical_first_presentation_time: Time,
    timeline_range: TimeRange,
    source_range: TimeRange,
) -> Time: ...
~~~

resolve_preview_audio_at() 的 at 是非负 exact transport position，不要求本身对齐 edit rate。实现先计算 floor-aligned video_time 供既有 resolve_video_at() 使用，再把返回 segment 的 Timeline/source start 精确裁到 at；因此 pause/resume、underrun 重锚和编辑 refresh 不会重播上一视频帧内已经听过的音频。at>=duration 返回 outside，负值返回 invalid_time。

AudioSampleWindow 的 source_start_sample/source_end_sample 只有在真实物理流已证明从 first presentation 起具有连续 sample grid 后才代表物理 sample ordinal；它们只固定输入 ownership。`source_time_for_output_frame(k)` 必须按第 5.3/5.5 节返回精确相位。PTS 不连续或无法建立该等价关系时返回媒体错误，不能拿整数 ordinal 或目标 output count 覆盖逐 sample PTS/相位。

推荐把 resolve_preview_audio_at() 放在 app preview policy 边界，而不是 Core：它选择“visible linked original audio”，属于第一代产品节目政策。resolve_audio_sample_window() 放在 movix.media 的纯模块。两者都不得返回 Project 实体引用、PyAV/Qt 对象或可变 buffer。

## 6. A/V master clock、同步容差与漂移处理

### 6.1 master clock 选择

1. 从当前位置到 EOS 的 preview plan 只要存在一个被节目选择的 linked audio content segment，就使用 AUDIO_DEVICE master；当前正处于 gap 时也先向设备输出 silence，使同一 clock 穿过 gap。
2. 整段剩余 Timeline 没有可播放 linked audio 时，使用 MONOTONIC fallback，保留现有 silent video 能力且不要求声卡。
3. 存在被选择的 linked audio，但 binding、媒体或设备失败时不得回退 MONOTONIC 静音播放；必须明确失败。
4. clock kind 在一次 generation/device playback run 开始时选择，正常跨 Clip/gap 不切换；已经使用 AUDIO_DEVICE 的连续播放即使进入末尾 gap，也用设备 silence 走到 EOS。seek/edit/retry 建立新 generation 时才重新评估。
5. clock kind 是瞬时 session 状态，不进入 Project/history。

### 6.2 平台无关 device clock port

app 只消费类似以下纯接口语义：

~~~python
class AudioDeviceClock(Protocol):
    @property
    def processed_duration(self) -> Time: ...
~~~

`processed_duration` 是一次 device epoch 内“设备已处理音频数据时长”的纯 `Time` observation，从零开始、单调不减。它不是硬件声学 presentation timestamp，也不是精确已播放 PCM frame 数。device epoch 保存精确 `epoch_timeline_anchor`，其值是该 epoch 请求开始时的 continuous Timeline position；对外观察位置为：

~~~text
observed_clock_position =
    clamp(epoch_timeline_anchor + processed_duration,
          epoch_timeline_anchor,
          timeline_duration)
~~~

Qt adapter 使用 `QAudioSink.processedUSecs()` 得到自本次 start 起的整数微秒观察，并直接构造等价的精确有理 `Time`：

~~~text
raw_processed_duration = Time(processed_us, 1_000_000)
~~~

adapter 必须拒绝负值，并把公开 observation 单调钳制在 `[last_processed_duration, submitted_duration]`。`submitted_duration` 由本 epoch 已被 sink 接受的连续 PCM 范围得到，只是 buffer 上界；一次轻微回退先钳制并记录 diagnostic，明确 reset、state discontinuity 或无法恢复的不一致才触发重新建 epoch/错误。`QAudioSink.elapsedUSecs()` 不能作为 master，因为它包含 Idle 和 Suspend 时间。

不得把整数微秒乘 sample rate 后向下取整的结果命名或暴露为“精确已播放 frame”。绝对 output sample indexes 继续只负责 PCM ownership、block 连续性、payload 长度与 buffer 上界校验，不承担 device clock 真相。pause 时保存的是 `epoch_timeline_anchor + processed_duration` 所形成、在设备 observation 精度下的精确 `Time`；它不是 sample-exact 或 acoustic-exact 时间戳，也不写回 Project/history。

fake device 可以内部以整数 frames 确定性推进，但对 app 必须通过同一端口公开 `Time(internal_processed_frames, output_rate)` 或等价纯值形式的 `processed_duration` observation。app 不得因 fake 更精确而建立只在测试中存在的 frame-count 时钟语义。

### 6.3 video 调度

- 每个可显示 video result 带精确 Timeline presentation time。
- 未来帧在其 presentation time 到达前保持等待，不因已经 decode 完成而提前切换。
- master 到达 cut/gap 边界时，visual resolution 必须先切换，不允许旧 Clip frame 因 decode 慢无限残留。
- 可用帧落后 master 超过 soft tolerance 时丢弃过期视频帧，追到最新应显示帧；音频不等待单个迟到视频帧。
- gap 显示固定黑场/占位，不能保留上一 Clip image。

v0.10 初始工程调优值：

~~~text
soft_sync_tolerance = max(one Timeline edit frame, 40 ms)
hard_resync_threshold = max(three Timeline edit frames, 100 ms)
~~~

可观察 skew 定义为 displayed_video_time - audio_clock_time：

- skew > 0：视频早。未来帧等待，正常不应超过 scheduler 唤醒粒度。
- -soft <= skew <= 0：正常的离散视频 frame hold。
- skew < -soft：丢弃过期 video results。
- 没有可用目标 frame，且偏差超过 hard threshold 并持续 100 ms 的 master observation progress：停止当前 device epoch、在最后确认的 observation position 进入 BUFFERING、重新预取并重锚；不能继续显示旧帧。

这些阈值是 v0.10 的初始工程调优值，不是声学硬件的 sample-exact 保证，也不是 Project/JSON 或永久公共格式契约。v0.10.2 的 fake-clock 测试使用当前默认；v0.10.3 可依据真实设备证据调整，并把最终阶段默认同步到 ADR 和测试。flash/tone 真实 smoke 负责验证实际效果。

### 6.4 漂移策略

- 音频是 master；不为追视频动态重采样、不 drop/duplicate audio sample、不修改 playback rate。
- wall monotonic clock 只用于 scheduler wakeup、超时和诊断，不反向修正正常 AUDIO_DEVICE position。
- QAudioSink processed-duration observation 停滞可表示设备尚未继续处理；单次回退由 adapter 单调钳制。明确重置、持续不一致或 unexpected Idle/Underrun 视为 device epoch discontinuity：冻结最后确认的 observation position、reset pending PCM、rebuffer 后建立新 epoch。
- seek/edit/close 也建立新 epoch；pause/resume 在无失效事件时保留同一 epoch。
- 每次重锚以精确 Timeline Time 和绝对 output grid 重新计算，不能从“已经播放了多少个 Clip duration”累计。

## 7. transport、gap、outside、EOS 与编辑刷新

### 7.1 建议拆分的状态维度

推荐新建 A/V 状态而不是继续扩张当前单维 PreviewStatus：

~~~python
class PlaybackStatus(str, Enum):
    PAUSED = "paused"
    SEEKING = "seeking"
    BUFFERING = "buffering"
    PLAYING = "playing"
    ENDED = "ended"
    ERROR = "error"
    CLOSED = "closed"


class VisualStatus(str, Enum):
    LOADING = "loading"
    FRAME = "frame"
    GAP = "gap"
    OUTSIDE = "outside"
    ERROR = "error"
~~~

状态至少公开：

- generation 与 device_epoch。
- exact continuous position。
- 对齐 edit_rate、供视频解析/现有 split intent 使用的 video_time。
- requested_playing（seek/edit refresh 后是否应自动恢复）。
- clock_kind、buffered_until、当前 segment/request/frame/error。
- 不公开 decoder、QAudioSink、thread、PCM 或 container。

### 7.2 open / 初始状态

- 合法 Project 打开后 position=0、PlaybackStatus.PAUSED。
- 立即解析并异步显示 0 时刻视频 frame/gap；不因为只看首帧而打开音频设备。
- 初始媒体 frame error 可显示，但不修改 Project。Play/显式 retry 会建立新 generation。

### 7.3 play

- PAUSED：设置 requested_playing=True。若使用 AUDIO_DEVICE master，先进入 BUFFERING，达到 audio preroll 且首个 visual result/gap 已确定后才 start device；若使用 MONOTONIC，可在首帧/gap 就绪后开始。
- BUFFERING/SEEKING：保持 requested_playing=True，不重复创建 worker。
- PLAYING：幂等。
- ENDED：先回到 Time.zero() 建立新 generation，再按正常 play。
- ERROR：不隐式重试。用户执行 seek/refresh/retry 后才重新打开媒体/设备。
- CLOSED：拒绝。

### 7.4 pause

- PLAYING：先读取并单调钳制最新 `processed_duration` observation，以 `epoch_timeline_anchor + processed_duration` 得到最后确认的 continuous `Time`，再 suspend device、停止 video scheduler并进入 PAUSED；不清空仍属于当前 generation 的 buffer。
- BUFFERING/SEEKING：requested_playing=False；取消不再需要的预取，但保留已完成的当前 frame。
- PAUSED：幂等。
- pause position 是设备 observation 精度下的精确 `Time`，不是声学或 PCM sample-exact 时间戳；它不强制对齐 video frame。video_time 是 floor 到当前 edit frame 的独立字段。
- resume 从 exact position 和绝对 output sample grid 继续；不得重播整个上一 Timeline frame 的音频。

### 7.5 seek

- 输入必须是 Time；负值返回 invalid_time，不 clamp 为 0。
- 继续复用既有“对齐到最近 Timeline edit frame，正好半帧取后一个”的用户 seek 规则。
- 对齐结果 >= Timeline duration 时规范为 duration，状态 ENDED/OUTSIDE；不发 media request。
- 任意有效 seek：先冻结 requested_playing，generation+1，cancel worker，QAudioSink.reset() 丢弃所有 pending PCM，清除旧 frame/error/buffer，再解析目标。
- seek 前正在 PLAYING 时，达到新 preroll 后自动恢复；seek 前 PAUSED 时只显示目标 frame/gap并保持 PAUSED。
- 旧 generation 的 video、PCM、error、worker-finished 事件全部丢弃。

### 7.6 gap

- video 显示 gap/black，不保留旧 image。
- AUDIO_DEVICE master 时为规范 output range 生成零 PCM；设备和 clock 连续，不在 gap start/end stop/restart。
- MONOTONIC fallback 时 clock 连续。
- gap end 提前预取下一 content segment；在精确半开边界切到下一 Clip。
- gap 不是 Project 实体，也不进入 history。

### 7.7 outside 与 EOS

- Core 直接查询仍可返回 outside；transport 对 position >= duration 统一为 position=duration、PlaybackStatus.ENDED、VisualStatus.OUTSIDE。
- 非空输出的最后一个合法 ownership index 是 `Q_Rout(duration)-1`，但不能从 `processedUSecs()` 反推“已播放到这个 frame”来单独宣布 EOS。
- AUDIO_DEVICE EOS 必须同时满足：计划到 `Q_Rout(duration)` 的全部 output range 已提交；app/adapter 已无待提交 PCM 或后续 decode；单调 `processed_duration` observation 已在其报告粒度内达到并钳制到本 epoch 的 submitted duration；sink state 表示已 drain/Idle（或等价完成状态）且没有 audio error。`IdleState` 在这些条件未满足时是 underrun，不是 EOS。
- 满足组合条件后，state 才精确发布 Timeline `duration`，不发布 observation 或 sample 量化造成的略大值；随后清除/停止 device、取消后续 decode、清空上一 frame，`requested_playing=False`。
- Play from ENDED 从 0 重新开始；Pause from ENDED 幂等。
- 空 Timeline 直接 ENDED，不打开设备。

### 7.8 编辑、undo/redo 与 refresh

每次 edit、undo、redo 成功或拒绝后继续从当前 Project refresh，保持 v0.9 generation 不变量：

1. 读取当前 master exact position 与此前 requested_playing。
2. 暂停 scheduler，generation+1，cancel 两类 worker。
3. AUDIO_DEVICE 时 reset device，保证旧 PCM 不能在新 Project 下继续发声。
4. 从当前 Project 重新生成 segment/request；旧 Clip/link/entity 引用一律丢弃。
5. position 超过新 Timeline duration 时进入 ENDED。
6. 原先 requested_playing=True 时，新 generation 达到 preroll 后恢复；否则保持 PAUSED。
7. 拒绝编辑虽然 Project 不变，也执行相同 refresh/generation 规则，避免调用方继续持有已被 app 声明失效的 request。

refresh 不生成 HistoryEntry，不改变 dirty。任何 media/device failure 也不改变 Project、entries、cursor 或 saved_cursor。

## 8. 解码、缓冲、线程、取消与生命周期

### 8.1 推荐线程模型

| 执行域 | 责任 | 禁止 |
| --- | --- | --- |
| Qt GUI thread | app state 驱动、QAudioSink/QIODevice、panel/QImage、短小非阻塞 pump | PyAV open/seek/decode/resample、阻塞 wait |
| audio decode worker | strict audio binding、container/decoder/resampler/FIFO、生成 bounded PCM blocks | 访问 QWidget/QAudioSink/Project mutation |
| video decode worker | strict video binding、连续预取、QImage detach、允许丢帧 | 访问 QPixmap/QWidget/Project mutation |

推荐音频和视频使用两个逻辑 worker，而不是同一 worker：音频 buffer 是 master，不能因 QImage conversion 或迟到视频帧饿死。每类最多一个当前 generation 的活跃 pipeline；不再为每个 Timeline tick 创建无限 QRunnable。

PyAV container、Stream、Frame、AudioResampler 和 AudioFifo 始终由创建它们的 worker 使用并在同一 worker finally 中关闭。跨线程只传不可变 request、detached QImage、PCM bytes、精确 Time/sample indexes、generation 和错误 DTO。

### 8.2 buffer policy

v0.10 初始工程调优值：

| 参数 | 推荐值 | 作用 |
| --- | --- | --- |
| PCM block target | 20 ms 对应的整数 output frames | 限制调度粒度；最后 block 可更短 |
| minimum preroll | 100 ms | start/resume 前降低立即 underrun |
| low watermark | 60 ms | 触发优先 refill |
| high watermark | 250 ms | 正常预取目标 |
| hard queue cap | 500 ms | 防止慢 UI/暂停导致无界内存 |
| requested QAudioSink ring | 100 ms 等价 bytes | seek latency 与稳定性的起点；启动后记录实际值 |

所有“ms”在纯层先转换为 exact Time，再按 output grid ceil；不能用 float sample count。

- audio worker 始终优先填充 low→high 水位。
- video 只预取少量未来帧，允许按 master 丢弃；不能挤占 audio queue。
- 接近 segment end 时在 high watermark 范围内预取下一个 linked Clip；gap 直接生成 silence。
- pause 期间 queue 不超过 hard cap；seek/edit/close 立即清空。
- QAudioSink 只接收当前 generation/epoch、连续 output indexes 的 PCM block。发现 index gap/overlap 是内部 playback error，不能写入 device。

这些值是当前实现起点，不进入 Project/Project JSON/history，也不是永久公共格式或跨版本 wire 契约。v0.10.2 的 fake 测试使用当前默认；v0.10.3 已完成 Windows 单设备测量并把保留理由写回 ADR，结果没有触发默认值调整。后续多设备证据仍可按相同门槛调整，不能留下不可见 magic numbers。

### 8.3 generation、epoch 与取消

- generation：Project/position/request 语义的一次完整版本；seek/edit/refresh/retry/close 递增。
- device_epoch：一次 QAudioSink start→reset/stop 的 clock 区间；同 generation 的 underrun rebuffer 可以增加 epoch。
- 每个 worker request/result 同时携带 generation；PCM block 还携带绝对 output_start_frame/output_end_frame。
- queued task 可直接取消；running decode 使用 cooperative token，在 open 后、每个 demux packet、decoded frame、resample block 和 emit 前检查。
- Python/FFmpeg 调用不能安全强杀线程。close 不使用 terminate()，也不在 worker 仍可能 emit 时销毁 QObject。
- stale result 无论成功、错误还是 finished 都不得改变当前状态。
- 对已写入 QAudioSink 的旧 PCM，generation 过滤无效；seek/edit/retry/close 必须先 reset() 才建立新 epoch。

### 8.4 close

顺序固定：

1. app 标记 CLOSED、generation+1，拒绝新 intent。
2. GUI thread 停止 scheduler，QAudioSink.reset()/stop，断开 PCM pump。
3. 取消 queued audio/video 工作并通知 running token。
4. worker 在 finally flush/丢弃 resampler、关闭 container、释放 frame/buffer。
5. 两个 worker 完成后再断开 signal 和销毁 adapter/QObject。

v0.10 不强制结束任意卡死 codec thread。实现必须在本地 fixture 上证明 close 有界且无 retained task；对恶意/损坏媒体导致第三方 decode 长时间不返回的风险单列，未来若需要硬隔离再评估 subprocess，不在本阶段预建。

### 8.5 underrun

Qt 文档说明 QAudioSink QIODevice ring buffer 空时可能进入 IdleState并由音频线程输出 silence。v0.10 不能把这段 backend silence 当作合法 Timeline progress：

- 在未满足第 7.7 节 EOS 组合条件且 requested_playing=True 时出现 unexpected Idle/Underrun，冻结最后确认的 processed-duration observation position。
- reset 当前 device epoch，丢弃 pending PCM，状态 BUFFERING。
- 从冻结的 exact position 重新计算绝对 output range并填充，再 start 新 epoch。
- 记录 audio_output_underrun diagnostic；若 backend 同时报告 Qt audio error，升级为对应 device error。
- 不把 underrun 产生的系统 silence计入 Project gap，也不通过改变音频 rate 追赶 wall clock。

## 9. 错误模型

### 9.1 错误类别

建议把当前 PreviewErrorKind 扩展或以新的 PlaybackErrorKind 表达：

~~~text
core
media
audio_device
playback
~~~

- CoreError 继续只表示 Project/领域错误。
- MediaError 表示 URI、binding、PTS、decode、resample 与物理媒体不匹配。
- audio_device 表示默认设备、format、open/write/state/fatal。
- playback 表示内部 buffer index、clock discontinuity 无法恢复、生命周期等协调错误。
- UI 判断 kind/code/details，不解析英文 message。

### 9.2 错误表

| 条件 | 推荐 code | kind | 播放状态与恢复 | Project/history |
| --- | --- | --- | --- | --- |
| selected video/audio binding=None | media_binding_missing | media | ERROR；显式 rebind 后 refresh/retry | 不变；link 仍合法 |
| global index 不存在 | media_binding_index_missing | media | ERROR；不扫描替代流 | 不变 |
| kind/format ID 不匹配 | media_binding_kind_mismatch / media_binding_id_mismatch | media | ERROR；不回退 | 不变 |
| URI scheme/相对目录不可解析 | unsupported_media_scheme / relative_media_uri_without_project | media | ERROR | 不变 |
| 文件缺失/非文件/权限 | media_file_missing / media_not_file / media_access_denied | media | ERROR；文件恢复后 retry | 不变 |
| container 打不开 | media_open_failed | media | ERROR | 不变 |
| 首 PTS/time base/sample rate 缺失 | media_timing_unavailable / media_audio_timing_unavailable | media | ERROR | 不变 |
| declared sample rate 与物理流不一致 | media_audio_sample_rate_mismatch | media | ERROR；不改 Project | 不变 |
| 非单调/缺失 audio PTS | media_audio_pts_discontinuity | media | ERROR；不累计猜测 | 不变 |
| saved/actual A/V offset 差不一致 | media_presentation_offset_mismatch | media | ERROR；不修正 offset | 不变 |
| 不支持 source channel layout/format | media_audio_layout_unsupported / media_audio_format_unsupported | media | ERROR | 不变 |
| decode/seek/sample 不可用 | media_seek_failed / media_decode_failed / media_audio_sample_unavailable | media | ERROR | 不变 |
| resampler 失败/输出不足 | media_resample_failed / media_resample_output_short | media | ERROR；不静音填充 content | 不变 |
| 无默认音频输出设备 | audio_output_device_missing | audio_device | linked audio 时 ERROR；silent-only 不开设备 | 不变 |
| 输出格式不支持 | audio_output_format_unsupported | audio_device | ERROR；可换设备后 retry | 不变 |
| QAudioSink open/write/I/O/fatal | audio_output_open_failed / audio_output_io_failed / audio_output_fatal | audio_device | reset/stop 后 ERROR | 不变 |
| unexpected underrun | audio_output_underrun | audio_device diagnostic | 先 BUFFERING/rebuffer；不可恢复才 ERROR | 不变 |
| PCM absolute indexes gap/overlap | playback_buffer_discontinuity | playback | ERROR；实现 bug/坏结果 | 不变 |
| processed-duration observation 非法、持续不一致或无法安全重建 epoch | playback_clock_invalid | playback | 小幅回退先单调钳制；无法恢复时 ERROR | 不变 |
| close worker 未按测试门槛退出 | playback_shutdown_timeout | playback | 保持对象存活直到安全释放；不得强杀 | 不变 |

### 9.3 失败原则

1. linked audio 的物理失败绝不被伪装成“video-only”或 gap。
2. unlinked visible video 的静音是显式正常结果，不是 media error。
3. binding mismatch 不扫描其他 stream，不解析 Core Stream ID，不修改 Project。
4. 失败后停止/清空声音，不能让上一 generation 继续发声。
5. stale generation error 被丢弃，不能覆盖新 seek/edit 状态。
6. playback failure 不产生 HistoryEntry、不改变 dirty、不删除 link/Clip/Asset。

## 10. 成熟库比较与推荐

评估依据使用 2026-07-15 可访问的官方资料：

- Qt QAudioSink：<https://doc.qt.io/qt-6/qaudiosink.html>
- Qt for Python QAudioSink：<https://doc.qt.io/qtforpython-6/PySide6/QtMultimedia/QAudioSink.html>
- Qt QMediaPlayer：<https://doc.qt.io/qt-6/qmediaplayer.html>
- PyAV audio frame/FIFO/resampler：<https://pyav.org/docs/stable/api/audio.html>
- PyAV time/PTS：<https://pyav.org/docs/stable/api/time.html>
- PyAV package/release：<https://pypi.org/project/av/>
- python-sounddevice：<https://python-sounddevice.readthedocs.io/>
- PortAudio stream time：<https://portaudio.com/docs/v19-doxydocs/utility_functions.html>
- miniaudio：<https://miniaud.io/docs/manual/index.html>

| 方案 | 优点 | 与 Movix 契约的冲突/代价 | 结论 |
| --- | --- | --- | --- |
| PyAV decode/resample + QAudioSink PCM output | 复用现有 PyAV/PySide6；可严格选全局 stream、读取 PTS、使用 AudioResampler；QAudioSink 提供 raw PCM、buffer、state、processedUSecs 与 Qt 生命周期 | 需要自建状态机、buffer、worker 和 sync；processedUSecs 不是硬件声学时间戳 | 推荐。最符合现有 binding/Time/generation，又不新增 Python package |
| QMediaPlayer + QAudioOutput/QVideoSink | Qt 自带连续 A/V、buffer 与 device 集成，代码表面最少 | position/seek 是毫秒；activeAudioTrack 是 Qt track list index且默认第一条，不能直接证明等于保存的全局 binding；跨多个 Timeline Clip/gap 需频繁换 source；内部 clock/decoder 难以用语言无关 fake 固定 | 不选为 v0.10 播放真相；可保留作未来 spike/对照 |
| PyAV + python-sounddevice/PortAudio | callback、stream time、latency 信息更直接；RawOutputStream 可不用 NumPy | 新增另一套 native/runtime、device/event-loop 和打包边界；Qt 产品已有音频 API，双设备栈增加 v0.12 发布风险 | 备选。只有 QAudioSink clock/latency 经 spike 不能满足门槛时再评估 |
| PyAV + miniaudio | 低层 callback、buffer/latency 控制成熟，跨平台 | 新 native binding与生命周期；当前无项目依赖/Qt 集成，收益尚未证明 | 不选；作为第二备选 |
| PyAV 单独承担全部 | 已有 FFmpeg decode/resample | PyAV 不提供桌面音频设备输出 | 不完整 |

### 10.1 为什么不用 QMediaPlayer 直接播放原文件

Qt 官方把 QMediaPlayer 定义为高层 media file player；position 以媒体起点后的整数毫秒表达，track selection 使用 QMediaPlayer 自己的 audioTracks/videoTracks index。Movix 已固定：

- Core Stream ID 不等于物理 index。
- binding 使用 container 全局 index/kind/format ID。
- Timeline 可在一个 session 中跨多个 Asset/Clip/gap。
- source time 是精确有理数，30000/1001 cut 不能先降为毫秒。

把这些规则适配到 QMediaPlayer 会让 Qt track/order、内部 seek 和 clock 成为不可观察的第二套媒体真相。它适合普通单文件播放，但不适合作为本阶段契约实现。

### 10.2 为什么选择 QAudioSink 的 QIODevice/push 模式

QAudioSink QIODevice 模式在当前 PySide6>=6.8 范围可用，并通过 bufferSize/bytesFree/state/processedUSecs 暴露所需边界。Qt 6.11 才新增的 callback API 不应在 v0.10 偷偷提升当前最低版本或引入 soft-realtime Python callback 风险。

实现应在 GUI thread 以短小非阻塞 pump 写入内部 QIODevice；decode/resample 留在 worker。未来如果真实测试证明 QIODevice 模式无法达标，再以独立 spike 比较 Qt callback 或 PortAudio，不能在第一实现同时维护多后端。

### 10.3 dependency 分类

推荐方案不需要新增 package：

~~~toml
media = [
    "av>=16.0,<18.0",
]
desktop-preview = [
    "PySide6>=6.8,<7.0",
    "av>=16.0,<18.0",
]
~~~

- PyAV 和 PySide6 已是 optional runtime。
- v0.10 只开始使用 PySide6.QtMultimedia.QAudioSink，不把它变成 Core runtime。
- 本设计不修改 pyproject.toml；实施前仍应验证 PySide6 6.8 与当前 6.11 环境的 API 交集。
- 2026-07-15 PyPI 已存在 PyAV 18，但仓库明确声明 av>=16,<18，当前 fixture/测试基线是 17.1.0；本计划不授权升级。v0.10.3 已按实际安装的 17.1.0 API/行为验证，任何版本范围变化单独回战略总对话。
- v0.12 再决定正式产品 bundle、FFmpeg/Qt 许可审计、安装器和平台 matrix。

### 10.4 ADR

`docs/adr/0001-desktop-playback-backend-and-master-clock.md` 已在 v0.10.3 真实后端实施前建立，并于 2026-07-16 通过战略总对话终审、状态改为“已接受”；v0.10.3 实现已获明确授权。ADR 记录：

1. desktop playback backend 选择 PyAV decode/resample + QAudioSink output。
2. audio-device `processed_duration: Time` observation 为有声 session master，QTimer 只作 scheduler wakeup；不得表述为精确 played-frame clock。
3. QMediaPlayer、PortAudio/sounddevice 和 miniaudio 的不选理由。
4. backend 是第一代桌面产品选择，不是未来移动媒体栈决定。
5. `processedUSecs()` 的 observation 限制、EOS 组合判据，以及何种证据会触发替换（例如 QAudioSink clock 无法达到同步门槛）。
6. soft/hard sync、preroll、水位与 ring buffer 的阶段默认及其真实设备证据；这些值允许调优，不进入 Project/JSON 或永久公共格式。

理由是 v0.10 将第一次固定正式桌面产品的长期媒体播放 backend 与 clock 所有权，已超过普通可撤销 helper 选择。ADR 终审与 v0.10.3 授权门槛现已满足；任何依赖范围、版本范围或非调优契约变化仍必须重新回流战略总对话确认。

## 11. 关键公共状态/API（v0.10.2 已确认）

本节原为设计草案。v0.10.2 已由 `movix.app` 公共导出下列纯值、端口和 coordinator；完整可观察契约与 legacy `PreviewCoordinator` 迁移职责见 `docs/app/AV_PREVIEW_COORDINATION_V0_1.md`。本文保留阶段级摘要，具体字段以后者和契约测试为准。

### 11.1 request/result

~~~python
@dataclass(frozen=True, slots=True)
class AudioDecodeRequest:
    generation: int
    device_epoch: int
    request_id: int
    timeline_id: EntityId
    timeline_range: TimeRange
    link_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    linked_video_stream_id: EntityId
    uri: str
    source_range: TimeRange
    presentation_offset: Time
    linked_video_presentation_offset: Time
    declared_sample_rate: int | None
    binding: ContainerStreamBinding | None
    linked_video_binding: ContainerStreamBinding | None
    output_spec: AudioOutputSpec


@dataclass(frozen=True, slots=True)
class PCMBlock:
    generation: int
    device_epoch: int
    output_start_frame: int
    output_end_frame: int
    payload: bytes


class AudioDeviceRunState(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    IDLE = "idle"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class AudioDeviceObservation:
    device_epoch: int
    processed_duration: Time
    state: AudioDeviceRunState
    discontinuity: bool = False


@dataclass(frozen=True, slots=True)
class PCMBuffered:
    generation: int
    device_epoch: int
    request_id: int
    timeline_range: TimeRange
    blocks: tuple[PCMBlock, ...]


@dataclass(frozen=True, slots=True)
class AVPreviewState:
    generation: int
    device_epoch: int
    position: Time
    video_time: Time
    requested_playing: bool
    playback_status: PlaybackStatus
    visual_status: VisualStatus
    clock_kind: PlaybackClockKind
    buffered_until: Time | None
    submitted_until: Time | None
    segment: PreviewAudioResolution | None
    video_request: PreviewRequest | None
    audio_request: AudioDecodeRequest | None
    frame: AVPreviewFrame | None
    error: PlaybackError | None
    device_state: AudioDeviceRunState
    pending_audio_work: bool
    all_output_submitted: bool
~~~

PCMBlock 是 backend 私有或受控接口，不进入 movix.ui 公共展示 DTO。payload 长度必须与 output frame count、channel count 和 sample format 精确匹配。

### 11.2 coordinator

~~~python
class AVPreviewCoordinator:
    @property
    def state(self) -> AVPreviewState: ...

    def play(self) -> AVPreviewState: ...
    def pause(self) -> AVPreviewState: ...
    def seek(self, at: Time) -> AVPreviewState: ...
    def refresh(self) -> AVPreviewState: ...
    def retry(self) -> AVPreviewState: ...
    def pump(self) -> AVPreviewState: ...
    def accept_video_frame(self, frame: AVPreviewFrame) -> AVPreviewState: ...
    def accept_pcm_buffered(self, result: PCMBuffered) -> AVPreviewState: ...
    def accept_audio_device_observation(
        self,
        observation: AudioDeviceObservation,
    ) -> AVPreviewState: ...
    def accept_error(self, error: PlaybackError) -> AVPreviewState: ...
    def accept_worker_finished(
        self,
        event: PlaybackWorkerFinished,
    ) -> AVPreviewState: ...
    def close(self) -> AVPreviewState: ...
~~~

实际实现可以将 device/worker callbacks 放在 adapter/controller，但必须保持：

- app state 只接收纯值；Qt state/error enum 必须先映射为平台无关 `AudioDeviceObservation`。
- Qt 不直接 mutate coordinator internals。
- generation/epoch 检查在状态入口和 Qt adapter 两层都有。
- 现有 TimelineEditCoordinator 继续是编辑/Project 组装入口；新预览状态在每次 edit result 中刷新。

v0.10.2 同时公开 `PlaybackClockPort`、`AudioDevicePort`、`AudioDecoderPort`、`VideoDecoderPort`，以及 `FakePlaybackClock`、`FakeAudioDevice`、`FakeAudioDecoder`、`FakeVideoDecoder`。端口对象由 coordinator runtime 持有，不进入 state、Project 或 history。现有 `PreviewCoordinator` 仅保留 v0.9 Qt 静音单帧兼容职责；正式 A/V transport 真相只有 `AVPreviewCoordinator`，v0.10.4 切换 composition root 后停止 Qt 对 legacy transport 的驱动。

## 12. 测试策略、fixture 与矩阵

### 12.1 语言无关向量

v0.10.1 已新增：

~~~text
tests/vectors/audio_playback/v0_1/*.json
tests/vectors/audio_playback/README.md
~~~

vector_schema 建议为 movix.audio_playback.vector.v0.1。向量不是 PCM bitstream、服务 wire protocol 或 Project schema；输入是完整 Project JSON v0.2、query/output rates，输出是 preview audio resolution、sample windows 或稳定 error。

必须覆盖：

1. 单 linked pair start、内部、最后 sample、end。
2. 30000/1001 edit frame + 48 kHz 的 ceil=1602 边界。
3. 多个相邻不共整 sample 的切点仍满足 partition/no drift。
4. source 44.1 kHz → output 48 kHz，以及 source 48 kHz → output 44.1 kHz 的 exact output count 和每个 output `k` 对应的 `source_time(k)`。
5. 非零且分数的 `T0`、`S0`、`physical_first_presentation_time` 与 video/audio `presentation_offset`，验证 `timeline_time = T0 + ((p - physical_first_presentation_time) - S0)`。
6. 相邻 segment 的 output/source index end 等于下一段 start；连续 source case 即使两侧 reset resampler，也保持与单段映射相同的时间相位。
7. 仅选 source sample 区间并裁成正确 output count、但未按 Timeline 重基 PTS 的反例必须失败向量预期。
8. top visible linked、top visible unlinked、lower covered linked 的节目选择。
9. gap、video-only、outside/EOS。
10. bound、unbound 和 mixed link 的领域解析相同；真实 audio request 的 unbound 明确失败。
11. v0.1 migration/unbound 不回退。
12. sample 量化结果调用前后 Project.to_dict() 等价。
13. 负时间、非法 rate、duration mismatch、错误角色与缺失实体。

### 12.2 fake clock / fake audio device / fake decoder

v0.10.2 已提供不依赖 PySide6、PyAV 或真实声卡的纯测试替身：

~~~python
FakePlaybackClock
FakeAudioDevice
FakeAudioDecoder
FakeVideoDecoder
~~~

FakeAudioDevice 至少能：

- 协商一个 AudioOutputSpec。
- 接受连续 PCMBlock并记录 absolute indexes。
- 可以内部精确推进 processed frames，但只通过同一 `processed_duration: Time` observation 端口通知 app。
- suspend/resume/reset/stop。
- 注入 open/write/fatal/underrun、raw observation 回退和 sink state 转换；验证公开 observation 单调钳制。
- 证明 reset 后旧 epoch PCM 永不播放。
- 证明 pause 保存 observation 精度下的 exact `Time`，但 app 不把它解释为 sample/acoustic exact。
- 证明 EOS 同时依赖全部 PCM 已提交、无内部 pending、processed observation 和 sink drain state，任一单独条件都不能提前 ENDED。

FakeDecoder 至少能：

- 按 generation 延迟、乱序或失败回传。
- 产生 marker PCM/video。
- 模拟 cut 前后、gap、EOS、offset、source/output rate 不同。
- 响应 cooperative cancellation并报告 retained tasks。

上述 fake 与 coordinator 定向覆盖已落地；fake device 的内部 frame 只用于确定性推进，经 `processed_duration: Time` observation 进入 app，不形成公开 played-frame clock。

### 12.3 自动测试矩阵

| 层级 | 必须覆盖 |
| --- | --- |
| pure audio mapping | exact ceil、半开区间、PTS/sample local time、absolute output grid、resampler Timeline PTS/rebase、`source_time(k)`、相邻相位、output count、只读性 |
| app plan | visible linked audio 选择、top layer、gap/outside、segment end、binding 不参与领域合法性 |
| state machine | open/play/pause/resume/seek/end/retry/close、playing intent 保留、edit/undo/redo/rejection refresh |
| fake device | preroll、水位、连续 indexes、frame-internal→duration observation、单调钳制、pause observation precision、组合 EOS、underrun rebuffer、device errors、reset 清旧 PCM |
| sync scheduler | future frame hold、late drop、当前 soft/hard 调优默认、hard rebuffer、audio 不变速、monotonic silent fallback；默认值允许 v0.10.3 凭证据更新 |
| cancellation | rapid seek/edit/close、stale frame/PCM/error/finished、generation+epoch、无 retained worker |
| PyAV audio integration | strict audio binding、first PTS、sample rate/layout、decode、AudioResampler input PTS 重基/等价相位、不同 rates、hard cut reset、offline/error |
| Qt offscreen | 每个 QAudioFormat 候选逐一 `isFormatSupported`、QAudioSink processed-duration adapter、不反推 frame count、sink state/EOS、panel 状态、timer 只唤醒不推进真相 |
| real media | flash/tone marker、multi-stream binding、offset、adjacent cuts、gap、EOS、video-only |

截至 v0.10.3，表中 pure audio mapping、app plan、state machine、fake device、sync scheduler、cancellation、PyAV audio integration 和 Qt/QAudioSink 技术路径均已有自动或真实设备证据；正式 Qt 产品路径与用户可听确认仍属于 v0.10.4。

### 12.4 fixtures

优先复用：

- av_cfr_offset.mp4：30000/1001 video + 48 kHz mono audio + 已知首 PTS offset。
- av_multistream.mp4：全局 video 0/audio 1/video 2/audio 3 和不同音调。
- video_only.mp4：silent fallback。
- linked_av_project.movix.json / linked_av_unbound_project.movix.json。

建议 v0.10.3 再增加一个短小、可再生成的 av_sync_preview.mp4 与 Project：

- 48 kHz mono/stereo PCM source 经当前 fixture codec 写入。
- 每 500 ms 一个短 click/tone，同时视频出现高对比 flash 和编号。
- Project 至少包含两个相邻 linked Clip、一次从不同 source_range 的 hard cut、一个 gap、EOS。
- 生成脚本、CC0-1.0、SHA-256 与物理 stream table 进入现有 fixture README/manifest。
- 自动测试不依赖声学采集做逐 sample 比较；PyAV 解码后的 marker sample/PTS 可自动验证，真实听感由人工 smoke。

### 12.5 真实 Qt/device smoke

实施完成后建议命令：

~~~powershell
python examples\timeline_viewer.py tests\fixtures\media\linked_av_project.movix.json
python examples\timeline_viewer.py tests\fixtures\media\av_sync_preview_project.movix.json
python examples\timeline_viewer.py tests\fixtures\media\linked_av_unbound_project.movix.json
python examples\timeline_viewer.py tests\fixtures\media\preview_project.movix.json
~~~

其中 `preview_project.movix.json` 是无 `AVClipLink` 的 video-only 工程，用于确认不打开音频设备的 monotonic silent fallback。offline 检查可在关闭 Viewer 后临时重命名对应 MP4，再重开工程；完成后恢复原文件名。设备失败检查仅使用系统安全的输出设备禁用/断开操作，不修改 Project。

人工检查清单：

1. 窗口打开、默认音频设备打开，控制台无 traceback。
2. Play 有声音，Pause 后声音和 playhead 同时停止，Resume 不重播整帧或跳过明显内容。
3. seek 前后不听到旧位置残留，画面与 tone/flash 切到目标。
4. 相邻 Clip 边界只切一次，无上一 Clip 延迟残留。
5. gap 立即黑场/静音，gap 后 A/V 同时恢复。
6. Timeline EOS 停止，无循环、尾音或旧画面。
7. 连续播放至少 30 秒的诊断工程时，flash/tone 不出现可观察累计漂移。
8. 快速 50 次 seek/play/pause 后仍有声音、无 worker/thread 增长或退出挂起。
9. move/trim/split/delete/undo/redo 后 buffer 刷新，播放最新 Project。
10. 临时移走媒体时显示明确错误；恢复后 retry 可用，Project/history/dirty 不变。
11. unbound linked sample 显示 media_binding_missing，不回退唯一流或静音假装成功。
12. 禁用/移除默认输出设备时显示 audio device error，不崩溃、不继续 silent linked playback。
13. video-only 工程继续用 monotonic silent preview，不因无声卡而误报 linked audio failure。
14. 关闭窗口后音频立即停止，无 traceback、QObject/thread 警告或进程挂起。

offscreen、fake device 或“QAudioSink start 成功”都不能替代真实扬声器/耳机 smoke。

验收结果（2026-07-16）：用户确认本节要求的真实窗口、可听同步与交互人工测试通过。该确认关闭 v0.10 产品路径门槛，但不扩张为多设备矩阵、Bluetooth 支持或 sample-exact 声学时间戳保证。

### 12.6 v0.10 完成门槛

只有同时满足以下条件才能标记 v0.10 完成：

1. 确认后的 sample/time 契约已有独立文档、语言无关向量和纯测试。
2. 30000/1001 + 48 kHz 逻辑边界保持原 Time，消费 index 确定且不累计漂移。
3. app/fake clock/fake device 通过同一 processed-duration observation 覆盖完整状态机、pause、组合 EOS、sync、underrun、取消和编辑 refresh。
4. PyAV audio decode/resample 的 Timeline 相位、严格 audio binding 与 offset 校验有真实 fixture 证据。
5. QAudioSink 每个候选格式经 `isFormatSupported` 精确验证，真实设备路径实际执行；不能用全部 skip 代替阶段完成。
6. 全量 python -m pytest 通过，并明确报告 PySide6/PyAV/Qt/audio device 的 skip。
7. rapid seek/close 生命周期测试无 retained task、旧 PCM、线程销毁警告或挂起。
8. bound/unbound/video-only 真实 Qt smoke 逐项通过。
9. 用户确认 audible A/V sync、cut、gap、pause/resume 与 seek 手感；未确认前不关闭阶段。
10. Project JSON/history/Core 无 decoder、buffer、device、clock 或 sample quantization。
11. 文档状态、PROJECT_CONTEXT 和索引同步；v0.11/export 与 v0.12/productization 仍明确未完成。

完成结论（2026-07-16）：以上门槛全部满足，v0.10 最终完成。v0.11 MP4 导出与 v0.12 产品化仍未完成。

## 13. 风险与缓解

| 风险 | 影响 | 缓解/边界 |
| --- | --- | --- |
| QAudioSink.processedUSecs 只表示 backend processed data，不是实际声学 presentation timestamp | 显示器/声卡固定 latency 造成听感偏差 | audio master + flash/tone真实 smoke；记录实际 buffer；若超过门槛，以 ADR 触发 PortAudio/其他 backend spike |
| PySide6 6.8–6.11 API/后端差异 | 开发机通过、最低版本或其他平台失败 | 只用 QIODevice 模式的共同 API；v0.10.3 在最低/当前版本做定向验证，不偷用 6.11 callback |
| AAC priming/end padding/PTS 暴露差异 | cut 头尾多/少 sample | PTS 为真相，owned half-open range，真实 offset fixture；缺少 timing 明确失败 |
| fractional logical boundary 无物理同点 sample | 实现者各自 floor/round | 唯一 Q_R=ceil 契约与 30000/1001 向量；Project 不量化 |
| 按 Clip duration 单独 round | 长工程累计 drift | output index 锚定绝对 Timeline |
| source ownership/count 正确但 resampler 相位错误 | 非零/分数 T0、S0、首 PTS 或 rate conversion 后 tone/flash 整体偏移 | input PTS 按 Timeline 仿射映射重基或证明等价；检查每个 output k 的 source_time(k) 与相邻 segment 相位向量 |
| resampler delay跨 cut 泄漏 | 上一 Clip 尾音进入下一 Clip/gap | 每个 hard boundary reset/flush/crop；PCM marker测试 |
| video decode阻塞音频 | underrun或音画卡顿 | 独立 audio/video worker、音频优先水位、video允许丢帧 |
| 旧 PCM 已写入设备无法 generation-filter | seek/edit后听到旧音 | 新 generation 前强制 QAudioSink.reset |
| Qt ring buffer underrun时输出后台 silence | clock继续但 Timeline并非 gap | unexpected Idle冻结位置、reset/rebuffer，不计 backend silence |
| 设备切换/拔出 | clock discontinuity与错误 | device epoch、结构化 error、显式 retry；完整设备 UX留v0.12 |
| 多声道/未知 layout | 错误 downmix | v0.10只承诺mono/stereo与明确layout，其他显式失败 |
| source PTS discontinuity | sample累计猜测导致sync漂移 | 明确 media_audio_pts_discontinuity，不伪造连续性 |
| worker卡在第三方codec | close等待或退出挂起 | local-only、cooperative checkpoints、fixture生命周期门槛；需要硬隔离时另评估subprocess |
| v0.10 sample mapping与v0.11 exporter分叉 | preview与输出切点不同 | v0.11复用同一纯 sample-window向量；codec/muxer仍独立 |
| 听到声音被误报为产品闭环 | 仍无MP4导出/发布 | 文档和验收明确v0.11/v0.12未完成 |

## 14. v0.10.x 实施拆分

### v0.10.1 平台无关音频解析与 sample-grid/phase 契约

状态：已完成。实现结果：

- `movix.app.resolve_preview_audio_at()` 已固定 visible linked original audio、精确 transport trim、最大连续 segment、gap/video-only/unlinked silence 与 outside。
- `movix.media` 已公开 `AudioOutputSpec`、`AudioSampleWindow`、精确 ceil、绝对 output grid、`source_time(k)` 与 physical PTS→Timeline phase 映射。
- `docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md` 和 `movix.audio_playback.vector.v0.1` 已落地；直接/向量定向测试 39 passed，全量基线 525 passed、0 skipped。
- Project JSON、Simple Plan、依赖、PyAV/Qt/backend、fixture 均未修改；该子版本完成后已进入并完成 v0.10.2。

目标：

- 落实已经战略确认的第3、5、9、17节。
- 实现纯 preview audio resolution / sample-window API。
- 固定 physical PTS→Timeline 的 resampler 相位映射、`source_time(k)` 与相邻 segment 相位连续性。
- 建立 audio_playback v0.1 契约文档和语言无关向量。
- 不接 app transport、PyAV decode、Qt或设备。

验收门：

- exact ceil、absolute Timeline grid、PTS/local sample、非零/分数 T0/S0/首 PTS/presentation offset、不同 source/output rate、相邻 partition/phase、30000/1001+48k、top visible linked选择、gap/outside和只读性全部有证据。
- 不修改Project JSON；Core无第三方依赖；全量测试与git diff --check通过。

### v0.10.2 App A/V 状态机、fake clock/device 与同步调度

状态：已完成。实现结果：

- `movix.app.AVPreviewCoordinator`、不可变状态/请求/结果/错误 DTO 与四个纯端口已公开；`processed_duration: Time` 是有声 run 的唯一设备 observation，绝对 output indexes 只校验 PCM ownership/连续性。
- `FakePlaybackClock`、`FakeAudioDevice`、`FakeAudioDecoder`、`FakeVideoDecoder` 已覆盖 preroll、水位/cap、gap silence、future hold、late drop、hard rebuffer、组合 EOS、underrun、clock clamp/discontinuity、错误、stale result 与 close。
- `TimelineEditCoordinator` 可显式接入同 Project/Timeline 的 A/V coordinator；edit、undo、redo 和 rejected edit 均先 reset/cancel 再刷新 generation，legacy `preview_state` 只作兼容投影。
- `docs/app/AV_PREVIEW_COORDINATION_V0_1.md` 已固定迁移职责和公开行为；v0.9 正式 Qt 静音单帧路径保持不变，本子版本未修改 Qt 或接入真实 backend。
- v0.10.2 新增 36 项测试；当时 App/preview 定向回归 69 passed、全量基线 561 passed、0 skipped。Project JSON、Simple Plan、Core、依赖、PyAV/Qt、真实 fixture 均未修改；其后的 `ADR-0001` 终审与 v0.10.3 实施现均已完成。

目标：

- 在v0.10.1上实现AVPreviewCoordinator纯状态。
- 固定play/pause/seek/gap/组合 EOS/edit refresh、generation/device epoch、processed-duration observation、buffer水位和sync政策。
- 用fake clock/audio device/decoder覆盖，无PyAV/真实Qt依赖。

验收门：

- 全状态转换、duration observation 单调钳制、pause 精度、组合 EOS、future hold、late drop、hard rebuffer、underrun、旧PCM reset、stale generation和close生命周期有确定测试。
- movix.app不导入PyAV/PySide6；不改依赖。

### v0.10.3 PyAV连续音频后端与Qt QAudioSink adapter

状态：已完成。实现结果：

- `movix.media` 公开 immutable `PyAVAudioDecodeRequest`、`DecodedPCMBlock`、`DecodedAudioSegment`、协作取消标记与同步 worker-side decode 入口；PyAV 对象不越过 media 边界。
- backend 按 container global index、kind 与可选 format ID 严格选流，按物理 first PTS 和保存的 A/V presentation offset 校验素材，以 Timeline phase 重基每个 `AudioResampler` input PTS，并裁到唯一 absolute output grid。
- `movix.ui.qt` 提供单 worker `PyAVAudioDecoderAdapter`、逐候选精确验证的格式协商和 writable-QIODevice `QtAudioDeviceAdapter`；只向 app 暴露 `processed_duration: Time` 与纯 sink state。
- `PyAVVideoDecoderAdapter` 把既有严格单帧 decode 组装成 bounded one-worker port，实际 Qt image 留在 Qt 私有 DTO，仅向 app 转发 Timeline presentation 纯 frame；replacement/generation/cancel/close 过滤不形成第二套 transport。
- generation/device epoch、bounded PCM、absolute index 连续性、reset/cancel/close、stale result/error/finished 与结构化 media/device failure 均在 adapter 边界落实；v0.9 静音单帧正式 Qt 路径未修改。
- 新增可再生成的 32 秒 flash/tone MP4、30 秒 bound Project、README 与 SHA-256；新增 20 项 PyAV/Qt 测试，全量基线 581 passed、0 skipped。
- Windows 11、PySide6/Qt 6.11.1、PyAV 17.1.0、`USB2.0 Device` 技术 smoke 为 30.240 秒：两条真实 PyAV pipeline 解码 738 个视频帧并识别全部 30 个 flash marker；首选 48 kHz stereo Int16 支持，请求/实际 buffer 均 19,200 bytes，调度侧最大 skew 40 ms，underrun/hard rebuffer/warning/traceback 均为 0，rapid seek/close 后 retained audio/video task 均为 0。详细版本与限制见 ADR-0001 validation record。
- 未新增或升级依赖，未改 Core、Project JSON、Simple Plan、history 或正式 Qt transport。现有 tuning 默认保留；单设备结果不构成多设备或声学呈现保证。

目标：

- 依据已接受且已获实现授权的 `ADR-0001`，实现严格audio binding、PTS/sample裁剪与相位重基、AudioResampler、bounded PCM worker和QAudioSink QIODevice输出。
- 把现有单帧视频adapter演进为连续、可丢帧的video pipeline或与新session安全组装。
- 增加同步fixture与无真实设备/真实设备集成证据。
- 逐候选调用 `QAudioDevice.isFormatSupported`；依据真实设备证据验证或调整 sync/buffer 初始工程值，并同步 ADR 与测试默认。

验收门：

- PyAV真实fixture覆盖offset、多流、分数相位、44.1/48k、相邻 phase、hard cut、gap、offline、decode/resample错误。
- QAudioSink current/minimum API、逐候选 format support 与 processed-duration observation 验证，rapid seek/close无旧PCM/retained worker。
- 推荐方案不新增package；任何版本下限或依赖变化必须返回战略总对话确认。

### v0.10.4 正式Qt transport接入与阶段验收

状态：已完成并通过用户人工验收；v0.10 全阶段最终完成。实现结果：

- 正式 Viewer 默认 composition root 只创建一个 `AVPreviewCoordinator`，由 `MonotonicPlaybackClock`、按节目需要创建的 QAudioSink/audio decoder 和 bounded video decoder 组装；video-only 工程不打开音频设备。
- `QtAVPreviewController` 拥有唯一 5 ms wakeup timer，只调用 `pump()`；play/pause/resume/seek/retry、PCM/frame/error/finished 回传和 close 均进入同一 coordinator。
- `ReferencePreviewPanel` 直接消费 `AVPreviewState`，展示 playback/visual/clock/device、结构化 media/audio_device/playback error 和 Retry；Qt image 必须匹配完整当前 `PreviewRequest` 与已接受 `AVPreviewFrame`。
- 正式 Ctrl+B 只把 app 已解析、帧对齐的 `AVPreviewState.video_time` 作为纯 split intent `Time`；连续 master observation `position` 不直接进入 Core split，Qt 不实现第二套对齐算法。ERROR 状态禁用 Play/Pause、仅启用 Retry，seek 继续作为既有恢复入口。
- `TimelineEditCoordinator` 连接 A/V coordinator 后，每次成功/拒绝 edit、undo、redo 都刷新 generation/device epoch 并保留 requested-playing；legacy `PreviewState` 只作同一 video time 的暂停兼容投影，不独立 play/advance。
- 正式 close 先停止 controller timer，再由 coordinator reset/stop device、cancel/close workers 并等待安全结束。正式入口已移除 v0.9 `playback_timer` 与 `RealMediaAdapter` transport 接线。
- 新增 9 项测试；bound sync、unbound、video-only 正式入口均完成 offscreen 创建/关闭，real QAudioSink controller 覆盖 play/pause/seek/rejected-edit reset；Ctrl+B 的连续 position/frame-aligned video_time 回归与 ERROR 控件状态已固定。全量 590 passed、0 skipped，无 retained worker、traceback 或 QObject/QThread 销毁警告。
- 未新增依赖，未修改 Core、Project JSON、Simple Plan 或 history 契约。

人工验收：用户已于 2026-07-16 确认第 12.5 节真实窗口/扬声器 smoke 通过，阶段门槛关闭。自动/offscreen 结果与该用户确认共同构成验收证据。

目标：

- 正式timeline_viewer路径接入带声音play/pause/seek、状态与错误。
- 编辑/undo/redo后按当前Project刷新并按playing intent恢复。
- 完成bound/unbound/video-only、device failure与audible sync真实smoke。

验收门：

- 全量自动测试通过，报告所有skip。
- 用户完成第12.5节人工检查并确认。
- 计划、契约、PROJECT_CONTEXT、索引和ADR状态同步后才能关闭v0.10。
- 明确v0.11导出、v0.12发布仍未完成。

## 15. 每个子版本可复制提示词

### 15.1 v0.10.1 提示词（已执行，保留为范围记录）

~~~text
请为 Movix v2 实现 v0.10.1“平台无关音频解析与 sample-grid/phase 契约”。

目标：落实 docs/architecture/MOVIX_V2_V0_10_PLAN.md 已战略确认的第 3、5、9、17 节，实现纯 preview audio resolution 与 exact Time→physical/output sample window；固定 visible linked original audio、半开区间、Q_R(t)=ceil(t*R)、绝对 Timeline output grid、PTS/local sample、gap/outside 和只读语义；固定 timeline_time = T0 + ((p - physical_first_presentation_time) - S0)，让每个 output frame k 对应既有 source_time(k)，并建立独立 audio playback v0.1 契约与语言无关 JSON 向量。

非目标：不做 app transport/fake device、PyAV decode/resample、Qt、QAudioSink、真实声卡、导出、混音、波形、音量、J/L cut、移动端；不修改 Project JSON/Simple Plan；不新增第三方依赖。

当前阶段与前置成果（执行时）：v0.9 已最终验收；v0.10 设计已战略确认，当时等待 v0.10.1 实施。优先读 docs/PROJECT_CONTEXT.md、docs/architecture/MOVIX_V2_V0_10_PLAN.md、v0.9/v0.8计划、TIMELINE_CORE_V0_2.md、MEDIA_PROBE_IMPORT_V0_1.md、现有 core media_time、app/ui preview和相关tests/vectors。开始前用rg搜索audio/sample/resolution/window/preview等相近API，复用Time/TimeRange、link查询、严格binding和测试helper，不创建utils.py。

模块边界与不变量：Core保持无媒体/UI第三方运行时依赖；节目选择属于app preview policy，sample-window纯计算属于movix.media；Core Stream ID不得当物理index；unbound领域合法但物理消费明确失败；audio source_range保持原始精确Time，sample量化只进入消费结果；source sample ownership/output count不能代替resampler时间相位，AudioResampler input PTS必须按Timeline映射重基或证明等价；所有API纯只读，不保存PyAV/Qt/decoder/device/buffer/clock。

预期交付：确认后的公共纯值/API与__init__导出；新docs/media音频播放契约；tests/vectors/audio_playback/v0_1与Python适配器；单元/向量测试覆盖30000/1001+48k的ceil=1602、非零/分数T0和S0、非零/分数physical first PTS与presentation offset、相邻partition与phase continuity、44.1/48k双向rate conversion、source_time(k)、未重基PTS的反例、top visible linked、gap/outside、bound/unbound和Project只读；更新v0.10状态、PROJECT_CONTEXT与索引。允许实现代码、测试和契约文档。

验收：运行定向测试、全量python -m pytest和git diff --check；报告公开行为、测试数、风险。无需Qt或真实设备smoke。不提交Git，除非用户明确要求。完成后把结论、未决问题和阶段状态回流战略总对话。
~~~

### 15.2 v0.10.2 提示词（已执行，保留为范围记录）

~~~text
请为 Movix v2 实现 v0.10.2“App A/V状态机、fake clock/device与同步调度”。

目标：在v0.10.1完成后，严格按v0.10计划第6–8、11–12、17节建立纯AVPreviewCoordinator/状态DTO；固定play、pause、resume、seek、gap、outside、组合EOS、retry、close、edit/undo/redo/rejection refresh；实现generation+device_epoch、requested_playing、processed_duration: Time observation master/monotonic fallback、buffer水位、future video hold、late drop和hard rebuffer；用FakePlaybackClock、FakeAudioDevice、FakeAudioDecoder、FakeVideoDecoder确定性验收。

非目标：不接PyAV、QAudioSink、真实媒体或真实Qt设备；不新增依赖；不做导出、混音、音量/波形、J/L cut、专业transport、移动端；不修改Project JSON/Core领域数据。

开始前阅读：docs/PROJECT_CONTEXT.md、MOVIX_V2_V0_10_PLAN.md、已新增audio playback契约与向量、v0.8/v0.9计划，以及当前app/preview.py、ui/preview.py、TimelineEditCoordinator和相关测试。先搜索现有generation、refresh、fake adapter、timer和error能力，避免第二套相同helper。

模块边界与不变量：movix.app可以依赖movix.media公开纯值/playback API，但不导入PyAV/PySide6；Qt不进入本子版本；fake device可以内部精确推进frames，但对app只公开与真实adapter相同的processed_duration: Time observation和纯sink state；不得把它反推或命名为精确已播放frame数；audio observation是有声session master，silent-only才用monotonic；seek/edit新generation前必须表达reset旧PCM；音频不变速追视频；stale frame/PCM/error/finished不得覆盖当前状态；Project/history/dirty始终不变。

预期交付：纯状态/API、fake ports与测试；TimelineEditCoordinator编辑结果刷新新preview state；测试覆盖完整状态、preroll/watermark、duration observation单调钳制、pause在设备observation精度下的exact Time、seek playing intent、gap silence、全部PCM已提交+无pending+processed observation+sink drain state的组合EOS、当前soft/hard工程默认、underrun、device error、rapid seek/close、generation/epoch和无retained work；阈值/buffer默认不进入Project/JSON或永久公共格式；更新契约/阶段状态。允许实现代码与测试。

验收：运行app/preview定向测试、全量python -m pytest和git diff --check；无需PyAV/Qt真实smoke。报告状态变化、测试数、未覆盖风险。不提交Git，除非用户明确要求。完成后回流战略总对话。
~~~

### 15.3 v0.10.3 提示词

~~~text
请为 Movix v2 实现 v0.10.3“PyAV连续音频后端与Qt QAudioSink adapter”。

目标：v0.10.1/0.10.2 已完成，`ADR-0001` 已由战略总对话终审接受并明确授权 v0.10.3；严格按v0.10计划第5、6、8–10、12、17节实现：PyAV严格选择linked audio物理流，按PTS和半开source sample range解码/裁剪；将AudioResampler input PTS重基到Timeline映射或用测试证明等价，确保output frame k对应source_time(k)；生成绝对output indexes的bounded PCMBlock；用PySide6.QtMultimedia.QAudioSink QIODevice模式输出并只报告processed_duration: Time observation及纯sink state，不反推精确played-frame count；建立独立audio/video worker、取消、underrun、reset和close生命周期；新增flash/tone同步fixture。

非目标：不扩张完整Qt产品交互（留v0.10.4），不做导出/编码输出、混音、多声道专业downmix、音量/波形、J/L cut、移动端；不把PyAV/Qt对象放入app/Core/Project/history；不新增sounddevice/miniaudio等第二backend。推荐方案不新增package或修改版本下限，若实际需要必须停下回战略总对话。

开始前阅读：PROJECT_CONTEXT、MOVIX_V2_V0_10_PLAN、AUDIO_PLAYBACK_RESOLUTION_V0_1、AV_PREVIEW_COORDINATION_V0_1、已接受的ADR-0001、MEDIA_PROBE_IMPORT_V0_1、v0.8/v0.9计划、当前real_media.py/fake_media.py/preview_panel.py、pyproject与media fixtures/tests。ADR 状态与实现授权已经确认；核验当前PyAV与PySide6 6.8–当前版本官方API；用rg搜索URI、binding、stream selection、QThreadPool、generation和lifecycle helper，复用而不复制。

不变量：audio/video都按全局index+kind+optional format ID严格选择，unbound不回退；实际A/V首PTS差须验证saved offset；source_range不量化回写；Q_R(t)=ceil(t*R)和绝对Timeline grid是唯一sample ownership/count，不能代替resampler相位；hard cut/gap/seek/edit重置resampler和旧device PCM但各segment重建精确相位；48k stereo Int16优先及受限fallback的每个QAudioFormat候选都必须逐一通过当前QAudioDevice.isFormatSupported，不能从能力范围猜组合；worker只返回detached QImage/PCM bytes/纯值；GUI thread不decode；close不强杀running thread。

预期交付：私有PyAV audio pipeline、QAudioSink processed-duration adapter、必要的连续video pipeline组装、结构化media/device errors、可再生av_sync_preview fixture/README/SHA、PyAV/Qt集成与生命周期测试、ADR/契约/阶段状态更新；用真实设备证据验证sync/buffer初始工程值，如调整则同步ADR、实现和测试默认，但不写入Project/JSON或永久公共格式。允许实现代码、测试、fixture和已确认ADR；未经授权不改依赖。

验收：定向PyAV/Qt测试实际执行且关键项不skip；覆盖分数T0/S0/首PTS/presentation offset、相邻segment phase、44.1/48k、每候选isFormatSupported、processedUSecs observation与sink state、hard cut/gap/组合EOS、offline、decode/resample/device错误、rapid reset/close；运行全量python -m pytest和git diff --check；报告PyAV/PySide6/FFmpeg版本、skip、buffer实际值、调优证据和风险。此子版本需要真实设备技术smoke，但正式产品交互验收留v0.10.4。不提交Git，除非用户明确要求。完成后回流战略总对话。
~~~

### 15.4 v0.10.4 提示词

~~~text
请为 Movix v2 实现并最终验收v0.10.4“正式Qt transport接入与阶段验收”。

目标：在v0.10.1–v0.10.3完成后，把确认的AVPreviewCoordinator、PyAV音视频pipeline和QAudioSink adapter接入正式examples/timeline_viewer.py/Qt panel；用户可在bound linked A/V工程play、pause、seek，跨hard cut、相邻Clip、gap与EOS保持带声音同步；编辑/undo/redo/rejection后清旧buffer并按requested_playing刷新；完整呈现media/audio_device/playback错误；完成v0.10全阶段自动与真实设备验收。

非目标：不做MP4导出（v0.11）、发布打包/完整设备UX（v0.12）、波形/音量/混音/J/L cut/专业transport、移动端；不新增依赖或修改Project JSON；不把Qt/QGraphicsItem/device/clock/buffer变成工程真相。

开始前阅读：PROJECT_CONTEXT、MOVIX_V2_V0_10_PLAN、audio playback契约/ADR、v0.9计划、当前timeline_viewer/preview_panel/TimelineView/TimelineEditCoordinator及全部相关测试。先确认前三个子版本全量测试通过并复核现有纯intent、generation、shutdown接线。

不变量：Qt只发纯Time transport intent并消费state/request；播放位置来自audio processed-duration observation，QTimer只唤醒，pause位置不是声学sample-exact时间戳；silent-only才用monotonic；linked media/device失败不得静音降级；gap清图并输出规范silence；seek/edit先reset旧PCM；任何失败Project/history/dirty不变；close先停设备再安全等待worker。

预期交付：正式Qt transport/状态/错误接线、自动/offscreen/真实设备测试与示例、必要文档状态更新；不得扩大产品功能面。允许实现代码和测试，不新增依赖。

验收：运行定向测试和全量python -m pytest，明确PySide6/PyAV/Qt/audio-device所有skip；运行git diff --check；按v0.10计划第12.5节分别对bound sync fixture、bound multistream、unbound和video-only工程做真实窗口/扬声器smoke，逐项报告play/pause/seek、cut、gap、EOS、编辑刷新、offline、device failure、rapid seek/close与traceback。用户未确认audible sync和手感前不得标记v0.10完成。完成后更新计划/契约/PROJECT_CONTEXT/索引/ADR状态，明确v0.11导出和v0.12发布仍未完成。不提交Git，除非用户明确要求；结论和未决问题必须回流战略总对话。
~~~

## 16. 文档同步与版本边界

战略确认阶段修改：

~~~text
docs/architecture/MOVIX_V2_V0_10_PLAN.md
docs/PROJECT_CONTEXT.md
docs/DOCUMENTATION_INDEX.md
~~~

战略确认阶段未修改产品文档和可移植性策略，因为两者已经固定 v0.10 路线与平台边界，且确认未改变产品方向。

v0.10.1 实施已同步：

- 新增 `docs/media/AUDIO_PLAYBACK_RESOLUTION_V0_1.md`，固定 sample/time/playback resolution 可观察契约。
- 新增 `tests/vectors/audio_playback/v0_1/` 及 Python 参考适配器；进度已写回本文、PROJECT_CONTEXT 和索引。
- Project JSON v0.2、Simple Plan v0.1、产品方向、依赖、probe 公开行为和既有媒体 fixture 均未修改。

v0.10.2 实施已同步：

- 新增 `docs/app/AV_PREVIEW_COORDINATION_V0_1.md`，固定平台无关 A/V state/ports、processed-duration master、buffer/sync、EOS、错误、stale 与 lifecycle 契约。
- `TimelineEditCoordinator` 的显式 A/V refresh 与 legacy 兼容职责已写回本文、PROJECT_CONTEXT 和索引。
- Core、Project JSON v0.2、Simple Plan v0.1、依赖、Qt/PyAV backend、产品方向和媒体 fixture 均未修改。

后续实施要求：

- `docs/adr/0001-desktop-playback-backend-and-master-clock.md` 已写入 backend/clock、processed-duration observation 限制、阶段调优默认、替换触发条件与 v0.10.3 验证义务，并已同步索引。ADR 已终审接受，v0.10.3 实现已获授权；任何依赖范围、版本范围或非调优契约变化仍须重新确认。
- 如果新增纯Core公共查询，才同步TIMELINE_CORE领域/API契约；推荐方案当前不要求。
- MEDIA_PROBE_IMPORT_V0_1只在现有公开probe/binding行为变化时修改；播放契约另文维护，不把probe文档变成播放器杂物箱。

v0.10.1–v0.10.4属于同一A/V预览能力族，全部写入本计划，不为每个子版本新建独立阶段计划。

## 17. 战略总对话已确认的契约选择

战略总对话已确认以下 1–10 项及本节总体方向。它们是 v0.10.1–v0.10.4 的实施输入；若后续证据要求改变非调优契约，必须回流战略总对话并同步本文/ADR，不能在子任务中静默偏离：

1. 节目选择：只播放当前visible video的AVClipLink原声；unlinked/video-only显式静音，lower covered link、unlinked audio与audio-only不播放。
2. sample/phase：所有非负Time使用Q_R(t)=ceil(t*R)；segment输出锚定绝对Timeline，不能逐Clip round duration。物理sample时间p使用`timeline_time = T0 + ((p - physical_first_presentation_time) - S0)`；AudioResampler input PTS必须据此重基或证明等价，output frame k必须对应`source_time(k)`，仅选source区间并裁目标count不充分。
3. 物理内容失败：已选择linked audio的unbound/offline/decode/device failure必须ERROR，不允许静音或唯一流回退。
4. master/sync：有linked audio使用audio-device `processed_duration: Time` observation为master，silent-only使用monotonic；不得把`processedUSecs()`反推结果称为精确played frame count。绝对output indexes只负责PCM ownership/连续性/buffer校验。soft=max(1帧,40ms)、hard=max(3帧,100ms)及hard条件持续100ms都是v0.10初始工程调优值，只hold/drop video，不动态变速audio。
5. transport：pause保留设备observation精度下的exact continuous `Time`，不是声学sample-exact时间戳；seek仍对齐最近edit frame；seek/edit/refresh reset旧PCM，若此前playing则preroll后自动恢复；EOS必须结合已提交范围、无pending、processed observation与sink drain state，最终规范到duration。
6. 输出格式：优先48k stereo Int16，失败后接受受限device preferred mono/stereo格式；每个候选都必须逐一通过当前`QAudioDevice.isFormatSupported`精确验证，不从能力范围猜组合；v0.10不承诺surround。
7. backend：PyAV decode/resample + QAudioSink QIODevice；QMediaPlayer不作真相，sounddevice/miniaudio只作触发式备选。
8. ADR：桌面playback backend/master clock 已写入并正式接受 `ADR-0001`，v0.10.3 已完成且验证记录已回写。任何依赖范围、版本范围或非调优契约变化仍需单独战略确认。
9. buffer默认：20ms block、100ms preroll、60/250ms水位、500ms上限、请求100ms sink ring均为v0.10初始工程调优值，不进入Project/JSON或永久公共格式；v0.10.3可凭真实设备证据调整，并同步ADR、实现与测试默认。
10. 阶段拆分：按v0.10.1契约、v0.10.2纯状态/fakes、v0.10.3真实backend、v0.10.4正式Qt验收四步实施。

v0.10.2 已按上述选择落实 1、3–5、9 的纯 app 消费侧：run 级 audio/monotonic master 选择、processed-duration observation、reset/generation/epoch、runtime tuning、组合 EOS 与错误不降级均有确定测试。第 7–8 项的 backend/clock 已由正式接受的 `ADR-0001` 固定并授权实施；第 2 项的真实 resampler 证明、第 6 项的真实设备格式验证与真实调优证据由 v0.10.3 完成。ADR 没有改变这些战略契约。

## 18. 阶段验收总表

v0.10只有同时满足以下项目才完成：

1. 第17节战略确认已完成；`ADR-0001` 已终审接受并明确授权v0.10.3真实backend实施。
2. 平台无关audio resolution/sample-grid契约和向量落地。（v0.10.1 已完成）
3. 逻辑Time、physical PTS/sample和output sample三层没有混用或回写，resampler Timeline phase由向量和真实backend共同证明。
4. adjacent cut、gap、outside、组合EOS的半开边界、sample count与相邻phase确定。
5. audio processed-duration observation master、soft/hard sync与drift策略由fake-clock测试覆盖；真实 QAudioSink 单设备证据已回写 ADR，调优值按当前ADR/测试默认一致。
6. play/pause/seek/edit refresh清旧frame和旧PCM，stale generation不可见/不可听。（纯 app/fake 部分已由 v0.10.2 完成）
7. strict video/audio binding、offset、offline与decode错误不回退。
8. PyAV和QAudioSink只在media/Qt边界；Core/editing/app无第三方污染。
9. buffer、worker、取消和close无无界增长或已知fixture挂起；真实 worker 的 rapid reset/close 后 retained task 为 0。
10. 自动测试全绿，关键PyAV/Qt/audio-device测试未全部skip。
11. bound multistream/sync、unbound和video-only真实Qt smoke通过并由用户确认。
12. Project JSON/history未新增播放状态，sample量化未写回。（v0.10.1/v0.10.2 持续满足）
13. v0.11最小MP4导出与v0.12产品化仍明确未完成。

总表结论（2026-07-16）：13 项均已满足；v0.10 全阶段最终完成。下一阶段为 v0.11.1 平台无关 ExportPlan 实施。
