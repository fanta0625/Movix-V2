# Movix v2 Audio / Mixing 详细产品需求 v0.1

> 2026-10-18 用户决定：复合 Clip 内**每个 Audio Element 独立控制电平与源声道**，
> Media Track 另有总电平。本文旧 Audio Clip / linked-member 控制粒度由此映射取代；
> 不新增 Clip 聚合共享音频字段。P0 基础控制使用 exact dB、默认 mono/stereo 或显式源索引，
> Track/master sample-peak meters 跟随实际播放消费进度。字段与范围的唯一来源为
> [Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md)。pan、fade、bus、automation、
> effects、loudness 和完整高级声道布局仍属于后续范围。


## 1. 文档状态与职责

- 状态：**R1f Audio / Mixing 详细产品需求基线已于 2026-07-25 通过战略审核，`OPEN-036`、`OPEN-068` 与 `OPEN-069` 三项 Audio 产品决定保持锁定。2026-08-20的`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`已接受独立节目音频边界：audio-only与独立Audio Clip是合法节目内容，linked A/V的编辑关系不决定声音是否进入节目，Preview与Export消费同一有序audio contributions；零项是规范静音，一项可执行，两项及以上在mixer能力未交付时必须分别在最终preflight明确阻塞。该登记不宣称mixer、consumer、decoder或GUI已经实现。**
- Media Admission同步状态：fresh unverified消费与删除Accept路线的行级修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001A不改变Audio既有实现状态。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md)、[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)，以及已审核的 [`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md)、[`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)、[`PREVIEW_MONITORING_REQUIREMENTS_V0_1.md`](PREVIEW_MONITORING_REQUIREMENTS_V0_1.md) 与 [`AI_EDITING_REQUIREMENTS_V0_1.md`](AI_EDITING_REQUIREMENTS_V0_1.md)。
- 当前技术事实入口：当前Core Contract、[`PROJECT_JSON_V0_4.md`](../formats/PROJECT_JSON_V0_4.md)、[`PROGRAM_SEMANTIC_EVALUATION_V0_1.md`](../program/PROGRAM_SEMANTIC_EVALUATION_V0_1.md)、[`AV_PREVIEW_COORDINATION_V0_1.md`](../app/AV_PREVIEW_COORDINATION_V0_1.md)、[`EXPORT_PLAN_V0_1.md`](../export/EXPORT_PLAN_V0_1.md) 与 [`EXPORT_BACKEND_V0_1.md`](../export/EXPORT_BACKEND_V0_1.md)。v0.1-v0.3格式和旧Timeline history仅是Historical/Superseded材料。
- 目标：定义 `AUD-001` 第一代专业音频平衡与 `AUD-002` P1 mixing、pan、bus/routing、automation、音频效果的用户可观察行为，并将 `OPEN-036`、`OPEN-068` 与 `OPEN-069` 已锁定方案保持为已审核产品基线。
- 非目标：审核只建立 Product / Requirements 基线；不设计或授权 Audio Architecture、ADR、Contract、Project JSON 字段、Core 模型、类型、DTO、Protocol、enum、command、QAction、Qt Widget、mixer graph、automation/effect owner、线程、worker、buffer、timer、realtime callback、sample format、内部增益表示、DSP 算法、time-stretch 库、插件格式、codec/provider、第三方库或 composition；不修改 Preview/Export/Core/Timeline 契约，不授权代码实现。
- 编号说明：本文使用 `AUD-REQ-###` 标识 R1f 内部详细要求，使用 `AUD-SC-###` 标识产品验收场景；三项已锁定产品决定沿用或进入 R0 稳定编号 `OPEN-036`、`OPEN-068` 与 `OPEN-069`。这些编号不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement、优先级或行级状态。

本文所有“应”“必须”均表示已审核产品基线；`OPEN-036`、`OPEN-068` 与 `OPEN-069` 已锁定，未选方案只作为历史取舍保留，不是当前权威行为。当前实现的 48 kHz grid、stereo 输出、Preview audio master、top-visible + linked original audio 只用于登记差距，不自动成为长期产品政策；P0 stereo 节目意图来自 `OPEN-068` 产品决定，而不是从当前实现反推。

## 2. 目标、非目标、模块交接与关键不变量

### 2.1 第一代 P0 目标

第一代 Audio / Mixing 应让用户能够：

1. 对节目中的 Audio Clip 和 Audio Track 分别设置可理解的 level，并明确识别默认 unity、静音和过载；
2. 使用 Clip mute、Track mute、Track solo 与多个 solo 完成基础节目平衡，而不与 Source patch、track lock 或应用监听 mute 混淆；
3. 通过 Track 与 master/program meter 判断当前节目电平、无信号、静音、solo 和 overload；
4. 对已确认的 mono、stereo 与多声道 Source 获得不 fallback 的基础 channel intent，并在未知、不支持或冲突时得到明确阻塞与修复入口；
5. 在 split、trim、move、delete、linked A/V、Undo/Redo、Save、重开和跨 Track 移动后，预测哪些 mix 意图随 Clip、哪些属于 Track；
6. 让 Program Preview 与 Export 对已支持的节目 mix 语义一致，同时保持 R1d 应用级监听 volume/mute 完全独立；
7. 在多标签、媒体变化、设备失败、stale 结果与 active Export 中保持工程真相、历史、声音和结果归属准确。

### 2.2 P1/P2 长期目标

产品长期纳入 pan、clip/track fades、submix、bus/routing、send/return、automation、audio effects、loudness analysis、normalization、advanced channel layouts、变速音频、多机位音频与 AI 可审阅修改，但不把它们全部塞入第一代 P0 或首次 P1。第 13 节按 `OPEN-036` 锁定的受控专业基础给出首次 P1 完成目标与后续 P1/P2 增量。

### 2.3 本文明确不做

- 不重新选择物理 Stream，不接受媒体，不建立或改变 expected media revision baseline，不把 Relink、Replace 或 Stream 重选并入 Audio 操作。
- 不把应用监听 volume/mute、设备选择、meter、waveform、analysis cache、播放位置、buffering 或 visual-only 状态写入 Project mix。
- 不决定编码格式、delivery preset、响度交付标准、专业报告、硬件输出或正式发行能力。
- 不实现 DAW 级完整混音台、任意路由图、无限 bus、通用插件宿主或未受控的 effect automation。
- 不把当前仅支持 linked original audio 的实际路径解释为专业产品上限，也不使用无入口的 disabled 控件预告未来能力。

### 2.4 不得破坏的不变量

- Core Project 仍是每个标签的工程真相；UI、meter、decoder、audio device、mixer runtime、cache 和 active Export 都不能成为第二份 Project 真相。
- Media Stream binding 只能来自 R1b 已确认物理身份；Audio 不按第一条流、唯一同类流、显示顺序、文件扩展名、Core ID 或旧缓存 fallback。
- Project/program mix 意图与应用级 Preview Monitoring 控制严格分离；监听 volume/mute 不改变 Project、history、dirty 或 Export。
- Program Preview 与 Export 对已交付 mix、channel、automation 与 effect 语义一致；不支持时必须明确阻塞或降级，不能由任一消费者猜测。
- 工程时间、fade/automation 点位和变速映射使用项目既有精确时间语义，不以 float 秒、像素或设备 sample cursor 作为产品时间真相。
- 所有持久 Audio mutation 服从 `OPEN-054` 的每标签单一线性 Project 用户历史；失败、取消、stale 或部分非法不得产生半个 mix mutation。
- 多标签 Project mix、meter、错误、任务和迟到结果严格隔离；后台 Export 继续使用启动时冻结的标签、Project 与请求。

## 3. 四类音频概念与权威边界

### 3.1 四类概念必须分离

| 概念 | 权威领域 | 用户可以相信什么 | Audio 不得越权 |
| --- | --- | --- | --- |
| Source Media 音频真相 | R1b Media | Asset/Stream identity、物理音频 Stream、sample rate/channel layout/语言等 observation、confirmed binding、offline/changed/unverified/binding mismatch/decode failure、Relink/Replace/Stream重选结果 | 不重新 probe 后自选 Stream，不接受媒体，不建立 revision baseline，不把 channel mapping 写回物理 Stream |
| Project / Program Mix 真相 | 当前标签 Core Project 的持久节目语义；详细用户行为由 R1f 定义 | Clip/Track level、mute/solo、channel intent，以及后续 pan、routing、automation、effects 和节目输出 mix 设置可保存、撤销、重开、重复输出 | 不把 UI 控件或 runtime graph 当作 truth；持久字段和 owner 留给后续 Architecture/Contract |
| Preview Monitoring 控制 | R1d Preview / Monitoring | Source、Program 和所有标签共享的应用级监听 volume/mute 只改变当前设备监听；channel inspection只辅助检查 | 不把监听 mute 冒充 Clip/Track mute，不造成 dirty，不进入 Export，不用 device failure 改写节目 mix |
| Export / Delivery 音频结果 | Export / Delivery 消费冻结 Project 和节目 mix 意图 | 同一冻结节目与媒体 revision 产生与 Program Preview 语义一致的受支持音频结果 | 不读取瞬时监听 volume/mute；Audio 不锁定 codec/provider、delivery preset、响度标准或报告格式 |

### 3.2 详细真相要求

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-001` | Source audio Stream 的 identity、binding、首PTS、presentation offset、sample rate、channel layout、语言、duration、revision 与媒体状态只由 Media admission/preflight 提供；Audio物理解码只消费已精确选择且允许消费的Audio Stream，不因来源同时含视频或存在`AVClipLink`而打开、选择或验证关联Video Stream。 |
| `AUD-REQ-002` | Project/program mix 表示用户希望保存、重开并重复得到的节目声音意图；已交付的 Clip/Track level、mute/solo 与 channel intent 必须属于这一类。 |
| `AUD-REQ-003` | Preview Monitoring volume/mute 是全应用监听偏好，不是 Project/program mix；切换 Source、Program 或标签不改变其应用级归属。 |
| `AUD-REQ-004` | Export 只消费启动时冻结的 Project/program mix 与交付请求，不读取应用监听 volume/mute、设备响度、meter 或 visual-only 状态。 |
| `AUD-REQ-005` | Audio UI 只投影当前标签 fresh Project mix；控件缓存、选中值、拖动预览、meter 和 runtime graph 不得在 Project 不一致时反向覆盖工程。 |
| `AUD-REQ-006` | Source channel observation 与 Timeline/Program channel intent 是两个不同概念：前者描述媒体有什么，后者描述节目如何使用；更改后者不改变物理 Stream 或 confirmed binding。 |
| `AUD-REQ-007` | waveform、meter、loudness observation、设备状态和 analysis cache 是只读或可重建投影，不进入 Project、history 或 dirty；用户明确接受的 normalization 或 mix 修改则是持久 Project mutation。 |
| `AUD-REQ-008` | 未交付 pan、routing、automation、effect 或 advanced channel 能力不得由 AI、UI、Preview 或 Export 猜测、近似或以黑盒渲染代替。 |
| `AUD-REQ-009` | Project mix 的保存恢复、Undo/Redo 与 Preview/Export 一致性以规范工程内容为依据，不以当前 mixer runtime、设备能力或 history cursor 单独判断。 |
| `AUD-REQ-010` | 当前 48 kHz、Int16 优先、audio-device master、stereo 输出路径与 linked original audio 都只是实现事实；P0 stereo 节目意图只因 `OPEN-068` 成为产品要求，其他实现事实不得自动提升为长期政策。 |

## 4. Audio 产品状态与持久性分类

| 状态 / 内容 | 真相类别 | 进入 Project | history / dirty | 保存重开或生命周期 |
| --- | --- | --- | --- | --- |
| Clip level、Clip mute、Clip channel intent | Project/program mix | 是 | 每次成功用户提交进入统一历史并 dirty | 随 Clip 与 Project 恢复 |
| Track level、Track mute、Track solo | Project/program mix | 是 | 每次成功用户提交进入统一历史并 dirty | 随 Track 与 Project 恢复 |
| P1 pan、routing、automation、effect declaration/bypass | Project/program mix | 是 | 成功提交进入统一历史并 dirty | 保存重开恢复；缺失能力不能静默丢弃 |
| 应用监听 volume/mute | Preview Monitoring 偏好 | 否 | 否 | 按 R1d 作为应用偏好恢复，Source/Program/标签共享 |
| Track/master meter、peak、overload observation | runtime 只读观察 | 否 | 否 | 停止观察可清空；不得作为保存恢复条件 |
| audio device、buffering、visual-only、decoder error | runtime / 外部状态 | 否 | 否 | Retry 或生命周期重建，不改变 mix |
| active Export 的冻结 mix | job-private 冻结输入 | 否，不回写发起 Project | 后续编辑不改该 job | 只属于发起标签与 job；终态后按 Export 规则释放 |
| loudness/waveform/analysis 结果 | 可重建 observation/cache | 否 | 否 | revision/scope变化后 stale；可丢弃重建 |
| 用户确认的 normalization 结果 | Project/program mix mutation | 是 | 是 | 保存重开与 Preview/Export 一致 |

## 5. P0 Clip / Track Level

### 5.1 用户表达、默认值与反馈

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-011` | P0 同时提供 Audio Clip level 与 Audio Track level；只提供其中一层不能通过 `AUD-001`。 |
| `AUD-REQ-012` | 用户界面以明确的 **Level** 表达节目电平调整，并以相对 unity 的 dB 读数显示；不得用设备音量百分比或不具单位的 slider 冒充。 |
| `AUD-REQ-013` | 新建或首次进入节目 mix 的 Clip level 与 Track level 默认均为 `0 dB` unity；默认值不依赖 source sample rate、当前设备、窗口或导出 preset。 |
| `AUD-REQ-014` | mute 是独立的可听开关，不等于把 Level 永久写为最低值；解除 mute 后恢复原 level。 |
| `AUD-REQ-015` | Level 可调范围必须有稳定边界和明确 dB 读数；超界输入被明确规范或拒绝并反馈，不能产生隐藏值。具体上下限留给后续详细产品增量或 Contract，不由 R1f 预选。 |
| `AUD-REQ-016` | level 调整与 meter overload 是不同事实：用户可以衰减过载信号，也可以提升无过载信号；控件不得把红色 level 数字直接当作实际 overload 证据。 |
| `AUD-REQ-017` | 文本输入、键盘调整、拖动或其他入口对同一目标产生相同规范结果；一次连续手势只在明确提交点形成一个历史事务，取消则全不变。 |

### 5.2 Clip、Track 与多选归属

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-018` | Clip level 属于该 Audio Clip 的节目意图；move 到另一兼容 Audio Track 时随 Clip 保留。 |
| `AUD-REQ-019` | Track level 属于 Audio Track；Clip 跨 Track 移动不会把源 Track level 复制到目标 Track，播放结果改为该 Clip level 与目标 Track 当前 mix 意图共同作用。 |
| `AUD-REQ-020` | 对 linked A/V，从 video 或 audio 成员进入 Audio 控制时必须明确解析同一 audio member；video-only Clip 没有隐藏 Audio level。 |
| `AUD-REQ-021` | 多选 Level 修改在提交前显示实际 Audio Clip 目标集合与数量；video-only、gap、marker 或 Track 等非 Audio Clip 对象不得被静默当作音频目标。 |
| `AUD-REQ-022` | 多选提交对显示的全部 Audio Clip 目标原子执行；任一目标 locked、stale、已删除、范围非法或不支持时全部不变，不允许 partial commit。 |
| `AUD-REQ-023` | 若选择中只有一部分对象具有可调 Audio Clip，产品必须在提交前明确缩小作用域并让用户知道哪些对象不参与；不得执行后才披露静默忽略。 |
| `AUD-REQ-024` | 同一用户操作对多个 Clip 的相对调整或统一设值必须清楚区分；P0 至少提供一种可预测的统一设值方式，不能根据选中顺序猜测。 |
| `AUD-REQ-025` | audio-only、独立Audio Clip与linked video/audio中的Audio Clip使用同一Audio level入口和节目语义；来源是否有视频以及是否存在`AVClipLink`不改变其持久性、历史、节目贡献或输出解释。解除关联只改变共同编辑关系，操作前后的节目声音保持不变。 |
| `AUD-REQ-026` | Program Preview 应在成功 level 提交后观察 fresh 当前 mix；提交前的临时 audition 若提供，只是会话反馈，取消不得留下 Project/history/dirty 变化。 |
| `AUD-REQ-027` | Save/重开后 Clip/Track level 恢复到最近成功保存的 Project 内容；应用或设备默认值不得覆盖已保存值。 |

## 6. P0 Mute、Solo 与 Track Lock

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-028` | P0 提供 Clip mute、Track mute 与 Track solo；不提供 Clip solo，避免在第一代建立第二套 solo scope。 |
| `AUD-REQ-029` | Clip mute 只使该 Clip 在其节目范围内不可听，不删除 Clip、不改变 source range、binding、link、Track level 或相邻内容。 |
| `AUD-REQ-030` | Track mute 使该 Track 对节目 mix 不可听，但不删除/移动 Clip，不改变 source patch、track target、track lock 或 sync lock。 |
| `AUD-REQ-031` | Track solo 形成当前 Sequence 的可听筛选：存在任一 solo Track 时，只允许所有 solo Track 中未被 Track/Clip mute 的内容进入节目 mix。 |
| `AUD-REQ-032` | 多个 Track solo 采用加法组合；每个 solo Track 都可听，不使用“最后一个 solo 独占”或按轨道顺序猜测。 |
| `AUD-REQ-033` | mute 优先于 solo：同一 Track 同时 mute 与 solo 时保持两个持久状态可见，但该 Track 不可听，并明确显示“solo 中但被 mute”。 |
| `AUD-REQ-034` | Clip mute 在 solo Track 上仍生效；解除 Track solo 或 Track mute 不清除 Clip mute，也不改变 Clip level。 |
| `AUD-REQ-035` | 没有任何 solo Track 时，所有未 Track-mute 的 Audio Track在各自有效区间形成节目audio contributions；有 solo 时，未 solo Track显示被solo筛选而不是被写入mute。任一节目时刻的全部可听贡献都必须进入同一确定性集合，不得因track顺序、link关系或mixer尚未实现而静默丢弃任何一项。 |
| `AUD-REQ-036` | 对空 Audio Track 执行 mute/solo 仍是合法持久状态；solo 空 Track 可以使其他未 solo Track 静音，结果必须明确，不能因为当前无 Clip 而忽略操作。 |
| `AUD-REQ-037` | video-only Track/Clip、gap 与没有 Audio Track 的空 Sequence 不显示可执行 Audio mute/solo；Program 呈现规范静音而不是音频错误。 |
| `AUD-REQ-038` | Clip mute、Track mute 与 Track solo 都属于 Project/program mix，进入统一历史、造成 dirty 并随保存重开恢复；它们不是 R1d 应用监听 mute。 |
| `AUD-REQ-039` | 切换标签保持每个标签自己的持久 mute/solo，不把前台标签的状态复制到其他标签；全局应用监听 mute 继续独立共享。 |
| `AUD-REQ-040` | 继承 R1c 对 track lock 的锁定语义：track lock 阻止该轨上所有持久 Audio mix mutation，包括该轨 Clip level/mute、Track level/mute/solo、channel intent 及后续 pan/routing/automation/effect 修改。 |
| `AUD-REQ-041` | track lock 不等于 mute/solo，锁定轨仍按既有 mix 播放；解除 lock 也不改变任何 level、mute、solo 或 routing。 |
| `AUD-REQ-042` | 一次批量 mute/solo 或多轨操作只在全部参与目标可修改时形成一个历史事务；locked/stale/非法目标使整个显示作用域不变。 |
| `AUD-REQ-043` | Undo/Redo mute/solo 后 Program Preview 使用恢复后的 fresh mix；meter 与轨头状态不得继续显示旧 solo filter。 |

## 7. P0 Metering

### 7.1 层级与语义

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-044` | P0 至少提供每条 Audio Track meter 与一个 master/program meter；P0 不提供每 Clip meter，避免把可见 Clip 数量扩大为持续 runtime 观察面。 |
| `AUD-REQ-045` | Track meter 观察该 Track 在已支持 Clip/Track level、channel intent、mute/solo 之后对节目 mix 的实际贡献；master/program meter 观察最终已支持节目 mix。 |
| `AUD-REQ-046` | meter 是只读 runtime observation，不进入 Project、history、dirty、Save、recovery 或 Export request；清空、刷新或丢失 meter 不改变声音真相。多贡献mixer尚不可执行时，meter必须显示当前observation不可用或对应阻塞状态，不得选择一项贡献伪造Track/master节目读数。 |
| `AUD-REQ-047` | meter 必须至少区分正常 signal peak、overload、无信号、被 mute、被 solo 筛选和当前 observation 不可用；不得只用同一条零电平表示全部状态。 |
| `AUD-REQ-048` | overload 是节目 signal path 的观察，不是设备音量或扬声器失真推断；Track 与 master overload 的归属必须可定位。 |
| `AUD-REQ-049` | overload 指示不能因瞬时刷新丢失到用户无法发现；可以提供明确的短时保持或用户清除反馈，但具体刷新率、保持时长和 DSP 检测算法不由本文锁定。 |
| `AUD-REQ-050` | meter channel 数与标签必须匹配当前已支持的 program/channel intent；不能把 stereo meter 用无说明方式冒充未知多声道布局。 |

### 7.2 Transport、gap 与错误状态

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-051` | Program playing 且有 fresh program audio 时，meter 提供活动观察；其时间归属与 Program 当前节目位置一致，不回放旧位置峰值。 |
| `AUD-REQ-052` | Pause 后 meter 明确进入非活动状态；若保留 last peak，必须标明是 hold 而非当前仍有声音，不能继续跳动冒充播放。 |
| `AUD-REQ-053` | seeking/buffering 时 meter 显示等待或不可用，不继续旧声音的活动读数；fresh 内容开始后才恢复。 |
| `AUD-REQ-054` | P0 scrub 按 R1d 静音；scrub meter 显示静音/非活动，不把拖动经过位置的旧缓存峰值冒充实际监听。 |
| `AUD-REQ-055` | gap、video-only 区间、空 Sequence、节目 EOS 与节目结束后位置显示规范零节目电平并带对应上下文；它们不被标为 source decode failure。 |
| `AUD-REQ-056` | Track/Clip mute 或 solo 筛选导致零输出时，meter 明确显示其控制原因；真正无信号则显示无信号，不依赖用户从零条猜测。 |
| `AUD-REQ-057` | audio device failure 与 program meter 是独立状态：设备错误持续显示；meter 只在仍有 fresh program observation 时显示节目电平，否则显示不可用，绝不把设备输出音量当作节目电平。 |
| `AUD-REQ-058` | decoder/media failure 只影响可证明受影响的 Track/区间并显示错误；不能用 silence 或零 meter 隐藏 bound content 失败。 |
| `AUD-REQ-059` | meter 请求与结果至少按标签、Sequence、Project mix revision、transport position/generation、Track/master scope 和 channel intent 隔离；不匹配的迟到结果直接丢弃。 |
| `AUD-REQ-060` | meter 更新频率、ballistics、peak hold 数值、线程、callback、采样窗口和绘制方式留给后续 Architecture/Contract/Performance；产品验收只要求状态准确、响应可理解且不成为 Project truth。 |

## 8. P0 基础 Channel Control

### 8.1 Source observation 与节目 intent

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-061` | Audio 必须显示 Media 提供的 Source channel count/layout observation 及其 known/unknown/conflict/unsupported 状态，并与当前 Clip 的 program channel intent 分区呈现。 |
| `AUD-REQ-062` | P0 program output layout 锁定为 stereo 产品意图；该决定来自 `OPEN-068`，不得因为当前 Preview/Export 恰好输出 stereo 而扩张为 sample rate、内部格式或实现政策。 |
| `AUD-REQ-063` | known mono Source 默认居中，known stereo Source 保持 L/R；默认只可依据已确认 Stream 的声明 layout，不依赖显示顺序、文件扩展名或设备 channel 数。 |
| `AUD-REQ-064` | unknown、conflicting 或 unsupported layout 不得按第一声道、唯一声道、前两声道或数组顺序 fallback；Program Preview 与 Export 在用户形成受支持 intent 前明确阻塞受影响内容。 |
| `AUD-REQ-065` | P0 允许用户显式选择一个 Source channel 送到左右两侧、选择左声道、选择右声道或交换 L/R；多声道 Source 只能由用户明确选取当前受支持的 channel 进入 stereo。每项选择都是持久、可撤销的 Clip/program channel intent，进入 Project/history/dirty且不修改 Media Stream observation。 |
| `AUD-REQ-066` | audio-only 与 video+audio 使用同一 channel intent 入口和严格 binding；linked video member 只是定位 audio member的入口，不改变物理 channel identity。 |
| `AUD-REQ-067` | Program Preview 与 Export 必须消费同一已支持 channel intent；任一端缺少能力时不得分别选择不同 fallback。 |
| `AUD-REQ-068` | channel inspection 继续属于 R1d 监听辅助，只改变用户当前检查的通道，不修改 Source binding、Clip channel intent、Project mix 或 Export。 |

### 8.2 生命周期、编辑与错误

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-069` | Clip channel intent 随 Audio Clip move、同工程 P1 copy/duplicate 和合法 Track 迁移保留；Track 自身布局/路由不随 Clip 复制。 |
| `AUD-REQ-070` | split 后左右 Audio Clip 继承切点前同一静态 channel intent；后续分别修改互不影响。 |
| `AUD-REQ-071` | trim 只改变使用的 source range，不重新解释 channel intent；move/delete/Undo/Redo 按 Clip identity保留、移除或恢复。 |
| `AUD-REQ-072` | Stream 重选由 Media 完成；其严格原子提交前必须包含所有受影响 Clip channel intent 的 Audio 合法性检查。任一 intent 不再合法则整个重选拒绝，旧 Stream/Project/history/dirty 全不变；Audio 不在成功后追加修补或 fallback。 |
| `AUD-REQ-073` | Replace 后旧 channel observation、meter、waveform、loudness 与 mapping validation 全部 stale；新媒体只有在现有 intent 可证明兼容或用户明确重新配置后才可 Program/Export。 |
| `AUD-REQ-074` | offline、changed、unsupported、binding mismatch与decode failure分别沿用Media admission消费限制；fresh完整unverified不单独阻塞但保持标签。Audio不用channel control建立baseline或把错误静音。 |
| `AUD-REQ-075` | P0 不提供自动通用 downmix、任意多声道 downmix、surround/immersive output 或通用 channel matrix；不自动取前两个声道，也不按第一声道、唯一声道、显示顺序或设备 layout fallback，未交付能力无入口。 |
| `AUD-REQ-076` | sample rate observation 不决定节目 channel mapping，channel layout 也不决定 Project 时间；任何物理重采样或矩阵算法不得写回精确 Clip 时间或媒体真相。 |

## 9. Timeline 编辑、History、Save、Dirty、错误与 Stale

### 9.1 结构编辑后的 Audio intent

- Clip-owned：Clip level、Clip mute、Clip channel intent，以及交付后的 clip pan/fades/effect/automation。
- Track-owned：Track level、Track mute、Track solo，以及交付后的 Track pan、routing、effect、automation。
- Sequence/program-owned：master、bus/submix、program output layout 及后续节目 mix 设置。

Track-owned 意图不因 Clip 跨 Track 移动而复制；Clip-owned 意图随 Clip 保留。linked A/V 的结构编辑继续由 Timeline 以原子关系处理，Audio 只规定 audio member 的 mix intent 继承结果。

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-077` | linked A/V move、trim、split、delete 成功后，audio member 的 Clip-owned mix intent 与该成员同生共灭；结构操作不得重置为 unity 或解除 mute。 |
| `AUD-REQ-078` | split 左右两侧继承切点前的静态 Clip level/mute/channel intent；P1 fade/automation 在切点处的分配需保持 audible continuity并由其交付要求定义，不能简单丢弃。 |
| `AUD-REQ-079` | trim 保留 Clip-owned静态 mix intent；delete 删除该 Clip 及其 intent；Undo/Redo 完整恢复同一 identity、placement、link 与 mix intent。 |
| `AUD-REQ-080` | Audio mutation 按一次明确用户提交形成一个命名、可定位的统一历史事务；多选或多目标仍是一个原子事务，不按每个 Clip 拆成多个用户步骤。 |
| `AUD-REQ-081` | Save 不是 Audio 编辑，不截断历史；保存只推进完整 Project clean baseline。Undo/Redo 回到保存内容时 clean，离开时重新 dirty。 |
| `AUD-REQ-082` | meter、播放位置、设备状态、buffering、visual-only、应用监听 volume/mute、waveform 和 analysis observation 均不产生 Audio history 或 dirty。 |
| `AUD-REQ-083` | Audio apply/undo/redo 若发现 Project、Track、Clip、Stream、lock、media revision 或目标集合 stale，Project、history cursor/branch、dirty、selection 和 Program mix 全部保持操作前状态。 |
| `AUD-REQ-084` | 不支持值、布局冲突、route cycle、missing effect 或无法一致 Preview/Export 的配置必须在提交前拒绝；不能先写 Project 再以 runtime bypass 修补。 |
| `AUD-REQ-085` | 用户取消尚未提交的 level/mapping/routing/automation/effect 操作时，临时 audition 和 UI 草稿可丢弃，Project/history/dirty保持不变。 |
| `AUD-REQ-086` | Audio 错误必须至少区分 Media、channel intent、Project legality、track lock、effect availability/failure、Preview runtime、device 与 Export preflight；恢复动作不解析英文 message。 |
| `AUD-REQ-087` | Preview 无法应用 fresh mix 时显示受影响范围与稳定错误，不回滚已成功 Project mutation，也不继续旧 mix 冒充新结果；Retry runtime 与 Undo Project 是不同动作。 |
| `AUD-REQ-088` | 保存重开后 P0 mix 意图必须恢复；history、meter、device、监听值来源和 runtime graph 不伪装为 Project 内容。 |

## 10. 多标签、Preview / Export 与生命周期

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-089` | 每个工程标签拥有独立 Project/program mix、Audio selection、meter/error投影和任务归属；全局应用监听 volume/mute是唯一明确共享的监听状态。 |
| `AUD-REQ-090` | 切换标签按 R1a/R1d 立即停声并暂停旧 Preview，保留旧标签最近稳定位置；切换本身不修改旧标签 Project mix、history 或 dirty。 |
| `AUD-REQ-091` | 切回旧标签后使用其当前 fresh Project mix并保持 paused，只有用户明确 Play/Resume才重新发声；不得沿用另一标签的 meter、solo filter 或 channel intent。 |
| `AUD-REQ-092` | 迟到 meter、decoder、device、analysis、effect 或 mix-validation 结果若不能证明属于同一标签、Project mix revision、媒体 revision和请求语义则丢弃，不改投前台标签。 |
| `AUD-REQ-093` | Program Preview 在 level/mute/solo/channel或后续mix mutation成功后观察当前Project fresh结果；编辑前playing/paused意图继续服从R1d `OPEN-059`。 |
| `AUD-REQ-094` | Source Monitor 监听原始所选Source语义并受应用监听控制；它不读取Timeline Clip/Track mix作为Source truth，也不与Program同时发声。 |
| `AUD-REQ-095` | Program Preview 与 Export 对同一冻结 Project、媒体revision和mix意图消费同一有序audio contributions：零项是规范静音，一项按精确Audio Stream执行，两项及以上要求共同的`AUDIO_CONTRIBUTION_MIX`节目能力。实时与离线backend可以拥有不同能力证据，但任一端缺少该能力都必须由自身最终preflight阻塞，不得选择第一项、静默混音或丢弃声音；设备差异、窗口状态、监听volume和`AVClipLink`不改变节目集合。 |
| `AUD-REQ-096` | active Export 启动时冻结其标签的Project/program mix；之后level/mute/solo/Undo/Redo/Save或其他mix修改只影响当前Project与后续任务，不改变正在运行的输出。 |
| `AUD-REQ-097` | active Export的meter/progress/error只属于该job；它不成为当前Program meter，也不能反向锁住正常Audio编辑。 |
| `AUD-REQ-098` | Preview device failure不取消active Export；Export failure/completion也不表示Preview mix已失败、停止或成功。 |
| `AUD-REQ-099` | 关闭标签不增加Audio专属确认；沿用dirty与active Export权威流程。真实关闭后无声音、meter、runtime、迟到结果或Audio UI复活。 |
| `AUD-REQ-100` | Exit继续服从Workspace汇总dirty、active Export与真实terminal边界；Audio不自行等待、取消Export或决定多标签owner/composition。 |

## 11. Preview Monitoring 与 Project Mix 的显式分离

| 用户动作 / 状态 | Project/program mix | 本地监听 | history / dirty | Export |
| --- | --- | --- | --- | --- |
| Clip/Track level、mute/solo、channel intent | 改变 | 随 fresh Program mix 改变 | 是 | 后续任务使用；active job不变 |
| 应用级 volume/mute | 不变 | Source/Program/所有标签共享改变 | 否 | 不变 |
| channel inspection | 不变 | 仅当前检查投影改变 | 否 | 不变 |
| device failure / visual-only | 不变 | 停声或明确无声降级 | 否 | 不变 |
| meter overload / no signal | 不变，只读观察 | 不直接改变 | 否 | 不变 |
| Undo/Redo Audio mutation | 恢复历史内容 | Program使用fresh恢复结果 | 按统一历史 | active job不变；后续任务使用恢复内容 |

任何产品文案不得只写“Mute”而不说明是 Clip、Track 还是 Monitoring；任何设备错误不得自动写入 Track/Clip mute，任何监听 volume 值也不得显示在 Project mix 控件中。

## 12. Preview / Export 一致性底线

1. 一致性只针对已交付且受支持的节目 mix 语义，不要求当前 Preview/Export 假装支持未来能力。
2. 同一冻结 Project、相同媒体 revision 与相同节目设置在 Program Preview 和 Export 中具有相同可听内容选择、level、mute/solo、channel intent、pan/routing/automation/effect结果。
3. 实时 Preview 的瞬时 buffering、设备响度、latency 与 meter ballistics 不属于导出节目；但可听时间关系、静音边界和效果延迟政策必须一致。
4. 任一端无法执行已声明 mix 时，必须给出稳定影响范围与阻塞/恢复动作；不得 Preview 静默 bypass 而 Export执行，或反之。
5. Program是有序audio contributions的唯一节目语义owner；Preview与Export不得重新遍历Timeline、依赖`AVClipLink`或建立第二份可听选择规则。
6. 零贡献规范为静音且不要求mixer；一项贡献允许由精确Audio Stream执行；两项及以上声明`AUDIO_CONTRIBUTION_MIX`。共享DSP owner、算法、内部格式、latency与第三方依赖留给后续设计，但在其交付前两端必须明确阻塞多贡献区间。
5. Export codec、sample format、最终响度标准、报告和 delivery preset 仍由后续 Export / Delivery 产品需求拥有。

## 13. P1/P2 专业混音增量

### 13.1 首次 P1 锁定的产品完成目标

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-101` | 首次 P1 增加 Clip/Track pan；默认 center，不改变 Source channel observation，作为持久 mix mutation进入统一历史并在Preview/Export一致。适用范围服从 `OPEN-068` 的 stereo 节目与显式基础channel intent。 |
| `AUD-REQ-102` | 首次 P1 增加简单 Clip 头尾 fades；fade属于Clip、使用精确节目时间、可见可调、可撤销，split/trim后不得无说明丢失。首批不承诺crossfade编辑器或任意曲线库。 |
| `AUD-REQ-103` | 首次 P1 提供一层受控 submix：每条Audio Track明确路由到master或一个submix，每个submix再到master；禁止循环、嵌套bus与多目的地隐式复制。 |
| `AUD-REQ-104` | 首次 P1 automation 只覆盖 Track level 与 pan，并以精确Sequence时间显示可编辑点/段；Audio拥有参数的可听语义，通用keyframe编辑、插值与Effects交接须在相应详细需求/Contract完成后共同落地。 |
| `AUD-REQ-105` | 首次 P1 音频效果采用小型、明确声明的内置纠正类集合，至少覆盖一种频率平衡与一种动态控制用途；Clip/Track effect stack顺序、启用/bypass、失败影响和Preview/Export一致性可审计。本文不选择算法或库。 |
| `AUD-REQ-106` | 首次 P1 不包含 send/return、嵌套或多层bus、feedback route、任意channel matrix、effect参数automation、第三方插件、广泛效果集合、loudness analysis/normalization或DAW级mixer；这些能力无虚假入口。 |

首次 P1 的 pan、简单 Clip 头尾 fades、一层受控 submix、Track level/pan automation 与小型内置纠正类 audio effect stack 五类能力是产品完成目标，不表示必须作为一个实现任务同时开发。后续 Architecture、Contract 和实现必须允许拆成独立、可审核的小增量；在五类目标全部真实交付前，不得宣称该首次 P1 Audio 范围完整完成。本范围声明只约束阶段完成声明，不预选实现顺序、模块或共同模型。

### 13.2 后续 P1 增量

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-107` | 后续 P1 可增加 send/return、多级submix和更丰富routing，但每条route可见、可定位、无循环、保存重开一致；未交付前不显示空壳bus。 |
| `AUD-REQ-108` | 后续 P1 扩展Clip/Track/bus/effect参数automation与fade曲线；所有点位使用精确时间，移动/split/trim/变速后的归属与依赖必须在提交前可预测。 |
| `AUD-REQ-109` | effect latency必须在Program与Export中保持节目同步；无法按受支持政策处理的effect chain明确阻塞。Preview不能用提前/滞后声音冒充成功。 |
| `AUD-REQ-110` | missing effect保留持久声明并明确显示不可用；不得静默移除或永久bypass。Program可显示明确降级观察，但Export默认阻塞，直到恢复effect或用户提交可审计的bypass/remove mutation。 |
| `AUD-REQ-111` | runtime effect failure不自动修改Project；Retry、bypass、remove是不同动作。只有用户成功提交bypass/remove才进入history/dirty。 |
| `AUD-REQ-112` | 后续 P1 提供loudness analysis作为revision/scope绑定的只读结果，并提供显式、非破坏的normalization mutation；analysis本身不dirty，接受normalization后才dirty。交付响度标准与报告仍属Delivery。 |
| `AUD-REQ-113` | `OPEN-045`首次P1的正向恒定慢/快使linked audio时长匹配变速后的节目时长，默认保持原音高；reverse与freeze区间分别明确静音，且不得播放正向旧声音或冻结前声音冒充结果。上述持久节目政策在Program Preview与Export一致；无法产生受支持结果时明确失败，不fallback到错误速度、错误音高或旧声音。 |
| `AUD-REQ-114` | speed ramp/time remapping作为后续P1时，Audio需与Timeline/Effects共同定义连续mapping、automation/fade重映射和可听边界；未完成前不使用离线黑盒音频替代Project语义。 |

### 13.3 P2 与更长期能力

| 详细要求 | 产品行为 |
| --- | --- |
| `AUD-REQ-115` | advanced surround/immersive layouts、复杂downmix/upmix与硬件监听属于P2或独立后续决定；必须有明确节目layout、channel labels与交付兼容性，不从设备猜测。 |
| `AUD-REQ-116` | voice isolation、noise reduction及内容感知音频修复进入P2候选；处理强度、可逆性、媒体revision、失败/降级和隐私授权可审阅，不用AI生成不可编辑黑盒。 |
| `AUD-REQ-117` | P2 multicam音频明确区分“随画面角度”“固定主音轨”“用户选定mix”等政策，切换点、同步、历史和Export可审计；Media只提供素材准备，不替节目选择。 |
| `AUD-REQ-118` | AI 只有在对应Audio能力已形成产品/Contract并真实交付后才可提出参数候选；scope、原值/新值、依赖、stale与每次Accept历史事务可审阅，未交付能力无入口。 |

### 13.4 分层总表

| 层级 | 纳入 | 明确延后 |
| --- | --- | --- |
| P0 / `AUD-001` | Clip+Track level；Clip/Track mute；加法Track multi-solo且mute优先；Track+master meter且无Clip meter；`OPEN-068` stereo节目与显式基础channel mapping；保存/history/dirty/stale/多标签/Preview-Export一致 | pan、fades、bus、automation、effects、loudness、normalization、advanced layout、变速处理 |
| 首次 P1 完成目标 | Clip/Track pan；简单clip fades；一层受控submix；Track level/pan automation；小型内置纠正类effect stack；`OPEN-069`正向恒定慢/快可懂度政策及reverse/freeze静音边界 | Clip meter、send/return、nested/multi-level bus、feedback routing、effect automation、第三方插件、广泛效果集合、通用matrix、loudness/normalization、完整DAW mixer |
| 后续 P1 | send/return与多级routing；扩展automation/fades/effects；loudness analysis/normalization；reverse audio、varispeed、用户可选pitch policy及speed ramp/time remapping音频闭环 | immersive/hardware、内容感知修复、复杂multicam mix |
| P2 / 长期 | advanced layouts；voice isolation/noise reduction；multicam audio政策；受控扩展能力 | 未经独立产品决定的插件格式、硬件认证或Delivery标准 |

## 14. `OPEN-036` 已锁定方案与历史取舍

`OPEN-036` 已锁定方案 B“受控专业基础”。下表保留初审时的三套互斥交付包以说明取舍；方案 A 与 C 不是当前权威行为，不得与方案 B 混合解释或据此提供入口。

第 3–13 节详细要求和第 18 节场景直接表达方案 B，并以 `OPEN-068` 与 `OPEN-069` 补足channel mapping和变速音频边界。任何未来变更都必须走新的产品评审并同步修订受影响的 `AUD-REQ`、`AUD-SC`、分层总表和 R0 引用，不能静默混入历史方案。

| 方案 | 第一代 P0 | 首次 P1 | 明确延后 | 验收与代价 |
| --- | --- | --- | --- | --- |
| A 最小平衡 | Clip+Track level；Track mute/solo；Track+master meter；只支持known mono/stereo固定解释；无Clip mute、无手动channel control | pan + 简单clip fades；bus/automation/effects均后续P1 | Clip mute、multi-source basic mapping、全部routing/automation/effects | 实现面最小，但与`AUD-001`“基础声道控制”和专业Clip排错深度存在明显不足；用户常需拆轨或改媒体绕过 |
| **B 受控专业基础（已锁定）** | Clip+Track level；Clip/Track mute；加法multi-solo且mute优先；Track+master meter且无Clip meter；按`OPEN-068`提供stereo节目与显式基础mapping | Clip/Track pan + 简单clip fades + 一层受控submix + Track level/pan automation + 小型内置纠正类effect stack | Clip meter、send/return、nested/multi-level bus、feedback routing、effect automation、通用matrix、第三方插件、广泛效果集合、loudness/normalization与完整DAW mixer | P0可完成真实基础平衡和声道排错；首次P1对pan/routing/automation/effects各建立最小可审计纵向闭环，同时明确限制规模 |
| C 广泛专业首批 | 方案B加Clip meter、P0 fades、通用多声道downmix/matrix；首次P1直接交付多级bus、send/return、多参数automation、广泛effects与loudness | 广泛混音台与效果面同批 | 仅advanced immersive/插件等P2 | 首批体验最完整，但Project/History/Preview/Export/Performance/错误矩阵同时膨胀，接近DAW级范围，不符合当前控制第一代和首次P1规模的约束 |

**当前权威行为为方案 B。** P0 能对 Clip 与 Track 做基础节目平衡，区分 mute/solo、发现 Track/master overload，并用显式基础channel intent处理常见mono/stereo/dual-mono问题；首次P1则对`AUD-002`的pan、routing、automation、effects各建立受控、可保存、可撤销且Preview/Export一致的纵向切片。方案A不足以支撑R0已声明的专业基础，方案C显著越过“非DAW级完整混音台”的阶段边界。

## 15. 新增稳定决定与历史取舍

节目layout/channel mapping与变速音频政策已分别登记为稳定决定 `OPEN-068`、`OPEN-069`。下表保留初审时的互斥选项以说明取舍；只有标记“已锁定”的方案是当前权威行为。

### 15.1 `OPEN-068`：P0 节目音频布局与基础 Channel Mapping 深度

| 选项 | 产品行为 | 验收差异 / 代价 |
| --- | --- | --- |
| A 只支持mono/stereo source | P0 stereo节目；known mono居中、known stereo保持L/R；多声道/unknown全部阻塞 | 范围小，但常见dual-mono、错误左右声道与多声道素材无法在产品内修复 |
| **B stereo节目 + 显式基础mapping（已锁定）** | P0节目layout为stereo；known mono居中、known stereo保持L/R；用户可明确选择一个source channel送到两侧、选择左声道、选择右声道、交换L/R；多声道只允许用户明确选取受支持channel进入stereo，不做自动通用downmix | 覆盖常见mono/stereo/dual-mono与左右错误；所有选择持久、可撤销且无fallback；通用downmix仍延后 |
| C P0通用channel matrix | 任意source channel可按矩阵映射到可配置节目layout，并支持多声道downmix | 专业最强，但提前要求完整layout/matrix/meter/Preview/Export模型，显著扩大P0 |

**当前权威行为为方案 B。** 第一代节目结果锁定为stereo产品意图，但该决定来自产品评审而不是当前48 kHz stereo实现。channel intent是持久、可撤销的Project mix，不改变Media observation或binding；unknown、conflicting或unsupported layout无法形成受支持的明确mapping时阻塞并解释，不按前两声道或任何隐式顺序fallback。R1f不锁定sample rate、内部增益系数、downmix算法或数据结构。

### 15.2 `OPEN-069`：首次 P1 Speed、Reverse、Freeze 的音频政策

| 选项 | 恒定慢/快 | reverse | freeze | 验收差异 / 代价 |
| --- | --- | --- | --- | --- |
| A 全部非1×静音 | linked audio自动进入明确静音政策 | 静音 | 静音 | 最可控但破坏多数对白/音乐场景；用户必须另配声音，专业可用性弱 |
| **B 受控可懂度优先（已锁定）** | 正向恒定慢/快使linked audio时长匹配变速后的节目时长，默认保持原音高 | 默认明确静音；反向音频作为后续P1显式能力 | 定格区间明确静音，定格前后声音边界可解释 | 覆盖常见慢/快对白检查并限制反向/冻结复杂度；Preview/Export必须一致，不选择具体time-stretch算法 |
| C 完整可选策略 | 用户可在保留音高/varispeed/静音间选择 | 可反向播放或静音 | 可选择静音、保持或其他策略 | 灵活度高，但与automation、fade、effect latency、source mapping和错误矩阵强耦合，首次P1规模最大 |

**当前权威行为为方案 B。** 该方案与 `OPEN-045` 的“首次P1恒定慢/快、reverse、freeze”形成最小可交付音频闭环；上述静音是持久节目政策，不是decode failure或设备错误。reverse audio、varispeed、用户可选pitch policy、speed ramp/time remapping，以及与复杂automation、fade和effect latency的完整重映射明确延后。任何无法满足受支持结果的素材必须明确失败，不能fallback到错误速度、错误音高或旧声音；R1f不选择time-stretch算法、第三方库、实时/离线实现或缓存方案。

### 15.3 未单独拆分的议题

- mute/solo 持久性与加法solo、mute优先已经由 `AUD-001` 保存重开要求、Project/program mix分类和本稿方案B直接推出，纳入 `OPEN-036` 验收，不另建候选。
- Track+master meter、无Clip meter属于`OPEN-036` P0深度本身，不另建候选。
- track lock阻止持久Audio mutation继承R1c已经锁定的“禁止该轨持久编辑”，无需新稳定决定。
- clip fades不进入P0，已由`OPEN-036`锁定为首次P1完成目标，不另建决定。
- 首次P1 bus深度已由`OPEN-036`锁定为一层受控submix，不再重复拆分。
- automation与keyframe/effects的产品交接由`AUD-REQ-104/108`表达；具体共同模型必须等待Effects/Keyframes详细需求，当前不预选owner。

## 16. 跨领域产品责任矩阵

| 领域 | 向 Audio 提供 | Audio 直接拥有的产品语义 | Audio 不得越权 |
| --- | --- | --- | --- |
| Workspace / Project | 当前标签、Project、dirty/save baseline、统一历史与关闭/Exit结果 | 每标签mix隔离、Audio mutation历史、任务归属 | 决定多标签对象图、保存owner或关闭顺序 |
| Media | Asset/Stream identity、binding、sample rate/channel/language observation、revision与状态 | 基于已确认Stream形成节目channel intent并投影错误 | 选流、fallback、接受媒体、Relink/Replace、建立baseline |
| Timeline / Editing | Clip/Track/Sequence、精确时间、linked A/V、track lock、结构编辑结果 | Clip/Track mix意图归属与结构编辑后的继承；轨头投影同一mix | 创建/移动Clip、决定target/patch、私建历史或时间映射 |
| Preview / Monitoring | Source/Program transport、应用监听volume/mute、channel inspection、设备与visual-only状态 | 向Program提供当前Project最终节目mix和meter观察 | 用监听控制替代mix、把device状态写入Project |
| Export / Delivery | 冻结Project/Sequence/媒体revision、交付请求、preflight与任务生命周期 | 定义已支持mix语义和Preview/Export一致性 | 选择codec/provider、响度交付标准、报告或preset |
| AI | 已审核scope/baseline/candidate/Accept/stale/history政策 | 允许已真实交付的Audio参数成为可审阅候选 | 让AI绕过Media、lock、Project/history或未交付能力 |
| Effects / Keyframes | 后续通用参数点、插值、effect资源与兼容边界 | Audio参数的可听语义、routing位置、latency/bypass/missing/failure结果 | 在R1f预建通用keyframe/effect类型或插件格式 |
| Performance / Proxy / Cache | 建议规模、量化响应、资源预算、降级与后台任务政策 | 定义Track/master meter、mix编辑、analysis/effect链待测场景 | 锁定线程、buffer、刷新率、DSP或设备数值 |

后续 Performance 详细需求至少应量化：建议 Track/Clip/channel/effect 规模下从 mix 提交到 fresh Program 结果的响应、活动 meter 的可理解反馈延迟、长时间播放稳定性、seek/scrub 后清除旧读数的时限、复杂 routing/effect 链的可见降级，以及 loudness/analysis 的进度、取消、资源预算和 stale 丢弃。R1f 只登记这些待测场景，不写设备基线、毫秒阈值、线程数或内存预算。

## 17. R0 Requirement 与既有决定追踪

| R0 Requirement / 决定 | 本文覆盖 | 主要场景 |
| --- | --- | --- |
| `AUD-001` | §3–12、§13.4、§14 | `AUD-SC-001`–`AUD-SC-036` |
| `AUD-002` | §13–15 | `AUD-SC-037`–`AUD-SC-050` |
| `TL-009`、`OPEN-029` | §5–6、§9、§16 | `AUD-SC-004`–`AUD-SC-007`、`AUD-SC-015` |
| `TL-013`、`OPEN-045` | §13.2、§15.2 | `AUD-SC-046`–`AUD-SC-048` |
| `PRE-002`、`PRE-006`、`PRE-008`、`OPEN-017`、`OPEN-060` | §7、§10–12 | `AUD-SC-016`–`AUD-SC-021`、`AUD-SC-029` |
| `MED-004`、`MED-007`、`MED-008`、`MED-011`、`OPEN-049`、`OPEN-052`、`OPEN-053` | §3、§8 | `AUD-SC-022`–`AUD-SC-027` |
| `AI-003`–`AI-005`、`AI-007`、`AIE-REQ-163` | §13.3、§16 | `AUD-SC-050` |
| `EXP-001`、`EXP-007`、`PRO-001`、`PRO-002` | §10–13 | `AUD-SC-028`–`AUD-SC-036`、`AUD-SC-042`–`AUD-SC-049` |
| `OPEN-036` | §13–15 | 全部场景；重点`AUD-SC-001`–`AUD-SC-024`、`AUD-SC-037`–`AUD-SC-045` |
| `OPEN-068` | §8、§13.1、§15.1 | `AUD-SC-022`–`AUD-SC-024`、`AUD-SC-037` |
| `OPEN-069` | §13.2、§15.2 | `AUD-SC-046`–`AUD-SC-048` |
| `OPEN-054` | §9 | `AUD-SC-002`–`AUD-SC-008`、`AUD-SC-031`–`AUD-SC-032` |

## 18. 产品验收场景

所有场景只描述用户路径与可观察结果，不规定 Python、Qt、字段、线程、callback、DSP、测试代码或内部状态机。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `AUD-SC-001` 默认unity节目 | 新建含多个Audio Clip/Track的Sequence -> 不做Audio调整 -> Program/Export | 每个Clip/Track显示0 dB unity且未mute/solo；Program与Export结果一致；设备volume不改变节目mix | `AUD-REQ-011`–`AUD-REQ-016` |
| `AUD-SC-002` Clip level | 对一个Audio Clip输入/拖动level -> 取消 -> 再提交 -> Undo/Redo | 取消全不变；提交一次历史事务并dirty；Undo/Redo恢复相同Clip结果，Track level不变 | `AUD-REQ-017`–`AUD-REQ-018`、`AUD-REQ-026` |
| `AUD-SC-003` Track level | 同Track多个Clip -> 改Track level -> 将一个Clip移到另一Track | 原Track全部内容受其level；移动Clip保留Clip level但改受目标Track level影响，两个Track值不互相复制 | `AUD-REQ-019`、`AUD-REQ-027` |
| `AUD-SC-004` 多选Clip原子level | 多选audio-only、linked A/V、video-only对象 -> 查看目标摘要 -> 制造一个locked/stale目标 | 实际Audio Clip集合事前可见；非音频对象不静默参与；任一合法目标失败时全部level/history/dirty不变 | `AUD-REQ-020`–`AUD-REQ-024` |
| `AUD-SC-005` linked A/V split | 为linked audio设level/mute/channel intent -> 从video成员split -> 分别检查两侧 | 左右audio继承静态intent；video没有第二份值；一次结构历史事务，后续两侧可独立调整 | `AUD-REQ-070`、`AUD-REQ-077`–`AUD-REQ-080` |
| `AUD-SC-006` linked trim/move/delete | 已调mix的linked pair依次trim、跨Audio Track move、delete并Undo | trim/move不重置Clip intent；目标Track mix生效；delete移除且Undo完整恢复identity/link/mix | `AUD-REQ-018`–`AUD-REQ-019`、`AUD-REQ-077`–`AUD-REQ-079` |
| `AUD-SC-007` audio-only、独立与linked audio一致入口 | 分别选择audio-only、独立Audio Clip与linked video/audio -> 修改Clip level/mute/channel -> 解除linked pair关联 | 三者使用同一Audio语义；video-only无虚假Audio控件；linked video只定位同一audio member；解除关联前后节目声音不变 | `AUD-REQ-020`、`AUD-REQ-025`、`AUD-REQ-066` |
| `AUD-SC-008` Save与重开 | 调整Clip/Track level与mute/solo/channel -> Save -> 再编辑 -> Undo到保存点 -> 重开 | Save不截断历史；dirty按完整snapshot；重开恢复最近保存mix而不恢复meter/runtime/history | `AUD-REQ-027`、`AUD-REQ-080`–`AUD-REQ-082`、`AUD-REQ-088` |
| `AUD-SC-009` Clip mute | Clip有非unity level -> mute/unmute -> trim/移动 | mute时该范围无声且level保留；解除后恢复；操作不改source/link/Track | `AUD-REQ-028`–`AUD-REQ-029`、`AUD-REQ-034` |
| `AUD-SC-010` Track mute | Track含多个Clip -> Track mute -> 继续结构编辑 -> unmute | 全Track节目贡献静音但结构仍可见可编辑；unmute恢复原mix，不改变target/patch/lock | `AUD-REQ-030`、`AUD-REQ-038` |
| `AUD-SC-011` 单Track solo | 三条Audio Track -> solo其中一条 -> 清除solo | 只听solo且未mute内容；其他Track显示被solo筛选而非持久mute；清除恢复 | `AUD-REQ-031`、`AUD-REQ-035` |
| `AUD-SC-012` 多个solo | 依次solo两条Track并改变顺序 | 两条同时可听，结果不依赖最后点击或Track顺序；每次操作历史明确 | `AUD-REQ-032`、`AUD-REQ-042` |
| `AUD-SC-013` mute与solo冲突 | 同Track同时mute+solo，另有solo Track，且其中Clip mute | 状态均保留可见；mute优先；Clip mute继续生效，解除任一状态不清除其他状态 | `AUD-REQ-033`–`AUD-REQ-035` |
| `AUD-SC-014` gap、空Track、video-only与空Sequence | solo空Audio Track；播放gap/video-only；打开无Audio Track空Sequence | solo空Track可使其他Track按规则筛除且有解释；其他场景规范静音、无伪错误或虚假控件 | `AUD-REQ-036`–`AUD-REQ-037`、`AUD-REQ-055` |
| `AUD-SC-015` track lock与mix | 锁定Track -> 尝试Clip/Track level、mute/solo/channel与批量操作 -> 解锁 | 所有持久mix修改在Project前拒绝；锁定不改变既有声音；解锁后原mix仍在且可修改 | `AUD-REQ-040`–`AUD-REQ-042` |
| `AUD-SC-016` Track与master meter | 播放多Track节目并分别调整Clip/Track level | 每Track显示其节目贡献，master显示最终mix；没有Clip meter入口；meter不dirty | `AUD-REQ-044`–`AUD-REQ-046` |
| `AUD-SC-017` pause/seek/buffering/scrub meter | 播放中Pause -> seek -> buffering -> P0 scrub -> resume | meter不继续旧读数；hold明确标识；scrub静音；fresh播放后恢复，无history/dirty | `AUD-REQ-051`–`AUD-REQ-054` |
| `AUD-SC-018` 无信号、mute与solo meter | 分别播放真正无信号、Track mute、Clip mute、solo筛除区间 | 零电平原因可区分，不要求用户从相同空meter猜原因 | `AUD-REQ-047`、`AUD-REQ-056` |
| `AUD-SC-019` overload定位 | 制造单Track与master过载并衰减 | overload与普通peak不同且可定位；衰减后fresh结果变化；设备volume不影响overload判断 | `AUD-REQ-048`–`AUD-REQ-050` |
| `AUD-SC-020` device failure | 播放中设备失败 -> 查看meter -> Retry或进入visual-only | 先停声并持续显示设备错误；meter只显示fresh节目观察或不可用，不冒充设备音量；Project mix不变 | `AUD-REQ-057`、`AUD-REQ-082`、`AUD-REQ-098` |
| `AUD-SC-021` decoder失败与silence | bound内容decode failure，与正常gap/video-only静音对比 | 错误范围明确且不被零meter/silence隐藏；gap/video-only不误报decode failure | `AUD-REQ-055`、`AUD-REQ-058`、`AUD-REQ-086` |
| `AUD-SC-022` known mono/stereo | 导入并确认known mono与stereo Stream -> Add -> Program/Export | known mono默认居中，known stereo保持L/R；不依赖设备或顺序；两端使用同一stereo节目intent | `AUD-REQ-061`–`AUD-REQ-067`、`OPEN-068` |
| `AUD-SC-023` 左右选择/交换/dual-mono | 对stereo/多声道Source显式选择左/右、交换或一个channel送两侧 | 每项是持久可撤销intent；Media observation不变；无未选channel fallback | `AUD-REQ-065`、`OPEN-068` |
| `AUD-SC-024` 多声道/unknown/conflict | 分别使用known多声道、unknown、conflicting、unsupported layout | 只允许当前受支持且用户明确的mapping；其余Program/Export阻塞并说明，不取前两声道 | `AUD-REQ-062`–`AUD-REQ-065`、`AUD-REQ-075`、`OPEN-068` |
| `AUD-SC-025` Stream重选 | 已引用Asset严格重选音频Stream，新旧layout兼容/不兼容各一次 | 兼容时intent经原子验证保留；不兼容时Media重选全不变，无Audio事后修补或fallback | `AUD-REQ-072`、`OPEN-052` |
| `AUD-SC-026` Replace与派生结果stale | 有meter/mapping/analysis结果时Replace -> 等待旧结果 | 旧结果全部stale；新layout须重新验证；Project不被旧结果覆盖 | `AUD-REQ-073`、`AUD-REQ-092` |
| `AUD-SC-027` offline/changed/unverified/binding/decode | 分别制造五类Media状态并尝试Audio控制、Program/Export | offline/changed/binding/decode准确阻塞；fresh unverified不单独阻塞且标签持续；Audio不建立baseline、不换流、不用静音隐藏 | `AUD-REQ-074`、`AUD-REQ-086` |
| `AUD-SC-028` Preview与Export一致 | 同一Project依次形成零项、一项、两项及以上audio contributions，并包含audio-only、独立Audio Clip和解除关联前后状态 -> Program检查 -> Export | 两端消费同一有序贡献；零项规范静音，一项精确执行；解除关联不改变声音；多项在mixer能力缺失时分别于开始前明确阻塞，不选择第一项、不静默丢弃或各自fallback | `AUD-REQ-095`、§12 |
| `AUD-SC-029` 应用监听volume/mute | 调整R1d volume/mute -> 切Source/Program/标签 -> Export | 所有Monitor/标签共享监听偏好；Project mix/history/dirty与Export完全不变 | `AUD-REQ-003`–`AUD-REQ-004`、§11 |
| `AUD-SC-030` Undo/Redo后fresh mix | 播放时修改level/solo -> Undo/Redo | Program按R1d保持原transport意图并使用fresh恢复mix；旧meter/solo filter不回流 | `AUD-REQ-043`、`AUD-REQ-087`、`AUD-REQ-093` |
| `AUD-SC-031` 失败/取消原子性 | 多选mix提交中制造locked、非法layout、Project冲突，再取消未提交手势 | 每次Project/history/branch/dirty/selection/mix全不变；没有partial mutation | `AUD-REQ-083`–`AUD-REQ-085` |
| `AUD-SC-032` stale apply/undo/redo | Audio操作基线后删除Clip、换Stream或切history分支，再提交/Undo/Redo | stale被拒绝且影响范围可见；不按相同ID或位置猜测，不部分回放 | `AUD-REQ-083`、`AUD-REQ-092` |
| `AUD-SC-033` 多标签mix隔离 | A/B设不同level/mute/solo -> A播放时切B -> 切回 | A立即停声暂停；B无A声音/meter/error；各自持久mix不变，切回A仍paused | `AUD-REQ-089`–`AUD-REQ-092` |
| `AUD-SC-034` 迟到meter/device/analysis | A请求meter/analysis并切B或关闭A -> 旧成功/失败到达 | 结果不投影B、不复活A、不dirty；共享监听偏好也不改变归属判断 | `AUD-REQ-092` |
| `AUD-SC-035` active Export冻结 | A启动Export -> 修改A mix/Undo/Save -> 切B -> 完成 | job继续使用启动时冻结mix；A当前Preview与后续Export使用新mix；B无A状态 | `AUD-REQ-096`–`AUD-REQ-098` |
| `AUD-SC-036` 关闭与Exit | 有dirty mix、Preview声音和active Export时Close/Exit | 只服从既有dirty/Export流程；真实关闭前不谎报，关闭后无声音/meter/迟到复活 | `AUD-REQ-099`–`AUD-REQ-100` |
| `AUD-SC-037` P1 pan | 对Clip/Track pan、Save/Undo/Export，并检查未支持layout | 默认center、持久可撤销、Preview/Export一致；不改Source layout，不支持组合无入口 | `AUD-REQ-101` |
| `AUD-SC-038` P1 clip fades | 建立头尾fade -> trim/split/move/Undo -> Preview/Export | fade时间可见且精确；结构编辑后归属/连续性可解释；无crossfade或曲线库假入口 | `AUD-REQ-102`、`AUD-REQ-078` |
| `AUD-SC-039` P1 submix routing | 多Track分别route到master/一个submix -> 尝试cycle/nested route | 一层关系可见并持久；cycle/nested拒绝且全不变；结果两端一致 | `AUD-REQ-103` |
| `AUD-SC-040` send/return未交付 | 检查首次P1 mixer中的send/return、nested bus、feedback route | 无可点击/永久disabled空壳入口；产品明确属于后续P1 | `AUD-REQ-106`–`AUD-REQ-107` |
| `AUD-SC-041` P1 automation | 为Track level/pan建立精确时间变化 -> seek/trim/Save/Undo/Export | 点位/段可定位、持久、原子；Preview/Export一致；未交付effect automation无入口 | `AUD-REQ-104`、`AUD-REQ-108` |
| `AUD-SC-042` effect stack与bypass | 添加首批内置纠正effect -> reorder/bypass -> Save/Undo/Export | 顺序与状态可审计；每次提交一个历史事务；两端一致，不选择实现算法 | `AUD-REQ-105` |
| `AUD-SC-043` missing/failure/latency | 打开含missing effect工程、制造runtime failure与不可支持latency | 声明不丢；Program降级明确，Export默认阻塞；Retry/bypass/remove分离；不同步不冒充成功 | `AUD-REQ-109`–`AUD-REQ-111` |
| `AUD-SC-044` loudness与normalization | 运行analysis -> 修改媒体使stale -> 重跑 -> 接受normalization -> Undo | analysis不dirty且stale不使用；只有接受normalization形成Project事务；Delivery标准未被R1f越权锁定 | `AUD-REQ-112` |
| `AUD-SC-045` voice isolation/noise reduction | 检查P0/首次P1入口，再在P2候选中查看授权和影响 | P0/首次P1无假入口；未来处理可审阅、可撤销且不形成不可编辑黑盒 | `AUD-REQ-116` |
| `AUD-SC-046` 恒定慢/快音频 | 对linked A/V应用正向慢/快 -> Preview/Export/Save/Undo | linked audio时长匹配变速后的节目时长并默认保持原音高；两端一致；失败不退回错误速度、音高或当前1×旧声音 | `AUD-REQ-113`、`OPEN-069` |
| `AUD-SC-047` reverse/freeze音频 | 分别应用reverse与freeze并检查节目边界 | reverse与定格区间明确静音，定格前后边界可解释；不播放正向旧声音或冻结前声音；静音是持久节目政策而非错误fallback | `AUD-REQ-113`、`OPEN-069` |
| `AUD-SC-048` speed ramp/time remapping未交付 | 检查首次P1后续工具、AI与Export入口 | 未完成共同mapping/automation/fade政策前无假入口或黑盒预渲染替代 | `AUD-REQ-114` |
| `AUD-SC-049` P2 multicam音频 | Media准备角度 -> Program切换 -> 选择随画面/固定主音轨政策 -> Save/Export | 音频政策显式可审计；Media不拥有节目切换，Preview/Export一致；未交付前无入口 | `AUD-REQ-117` |
| `AUD-SC-050` AI修改Audio | P0检查高级Audio AI入口；对应P1能力交付后让AI提出level/pan/routing/automation/effect候选并制造stale | 未交付时无入口；交付后scope、原值/新值、依赖和历史单位可审阅；stale不应用，每次Accept原子 | `AUD-REQ-118`、`AIE-REQ-163` |

## 19. 当前来源冲突与产品缺口

| 冲突 / 缺口 | R1f 产品要求 | 当前来源或实际行为 | 本文处理 |
| --- | --- | --- | --- |
| `AUD-001` P0专业平衡 vs有限原声A/V | Clip/Track level、mute/solo、Track/master meter、基础channel control；audio-only与独立Audio Clip合法 | 当前Preview/Export主要选择top-visible video的linked original audio，只有有限静音区间与设备路径 | `PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001`已关闭linked-only Contract限制；当前resolver是实现差距，不反向缩小产品目标 |
| 持久mix vs Core/Project JSON | P0/P1 mix意图保存、重开、Undo/Redo | 当前Core AudioStream只有有限identity/duration/sample rate/offset/binding，`AVClipLink`明确不含gain/pan/mute/channel；Project JSON无mix字段 | 登记模型/格式缺口；不设计schema或owner |
| 统一Project history vs Historical Timeline history | 所有Audio mutation进入每标签单线性历史 | 当前Project级统一history owner已取代`TimelineEditSession`；后者是Historical/Superseded API | 冲突已关闭；未来Audio mutation接入现有唯一history owner，不建立第二history |
| Project mix vs应用监听 | 两类volume/mute名称、持久性和Export结果严格分离 | R1d已锁定应用级监听volume/mute，但产品表面未来容易与Track/Clip控件混淆 | 本文给出显式分类、文案与验收，不修改R1d语义 |
| 多标签产品 vs单活动runtime/provider | 每标签mix/meter/error隔离，切换立即停声 | 当前仍是单活动`DocumentSession`/runtime provider与单Preview组合 | 登记冲突；不预选每标签coordinator或composition |
| Preview/Export统一节目mix vs两条有限路径 | 两端消费同一有序audio contributions和节目时间关系 | Preview使用audio-device master/绝对grid；Export使用48 kHz stereo/AAC路径，二者当前都只覆盖有限linked original audio | 共同Program语义已Accepted；实时/离线backend能力可以不同，但多贡献能力缺失必须各自preflight阻塞，不把48 kHz/stereo/codec提升为产品政策 |
| 当前48 kHz/stereo事实 vs已锁定channel政策 | `OPEN-068`锁定stereo节目与显式基础mapping，但不锁定sample rate、内部格式或算法 | 当前Preview格式协商偏好stereo，Export固定48 kHz stereo | 登记实现与产品来源差异；禁止从当前实现扩张产品政策 |
| Effects/keyframe/automation缺口 | 首次P1最小automation/effect闭环，后续扩展 | 当前无Audio parameter/effect/keyframe/latency/missing effect统一模型 | 登记跨领域依赖；不创建类型、Contract或插件决定 |
| speed/reverse/freeze缺口 | `OPEN-069`锁定恒定慢/快保留音高意图与reverse/freeze静音政策 | 当前Core只支持1× Clip语义，Preview/Export无完整变速音频 | 登记实现缺口；不选择算法、库、实时/离线或缓存方案 |
| multicam Audio缺口 | P2节目音频跟随/固定政策可审计 | 当前只有Media素材准备产品边界，无Program切换/mix闭环 | 保留P2入口，不提前实现或由AI猜测 |
| AI Audio缺口 | 仅已交付Audio能力可进入候选/Accept | 当前R1e明确排除未完成advanced audio，且无Audio候选语义 | 继承R1e，无虚假入口，不改AI基线 |
| v0.12 Plan vs R1f | R1f定义Audio长期产品需求与分层 | v0.12只解释有限轻量硬切阶段，不含专业mix | Plan不能替代R1f，不恢复composition或授权代码 |

这些冲突必须回流战略总对话。R1f 已于 2026-07-25 通过战略审核，`OPEN-036`、`OPEN-068` 与 `OPEN-069` 保持锁定；任何后续产品变更都必须先更新本产品基线与 R0 决策登记，再单独授权 Architecture/ADR/Contract/Project JSON/Core/Preview/Export/UI/实现，不得同时修改多份既有审核需求来掩盖冲突。

## 20. 数量、评审状态与阶段影响

- 本文包含连续唯一的 `AUD-REQ-001`–`AUD-REQ-118`，共 118 项详细要求。
- 本文包含连续唯一的 `AUD-SC-001`–`AUD-SC-050`，共 50 项产品验收场景。
- `OPEN-036`、`OPEN-068` 与 `OPEN-069` 均已锁定方案B；历史未选方案不构成当前权威行为。
- R0 Requirement 仍为122项，`P0 / P1 / P2 = 77 / 32 / 13`，行级`LOCKED / OPEN / DEFERRED = 114 / 2 / 6`；稳定决定为69项、已锁定57项、待决12项。
- 本文不改变R1a–R1e已审核产品语义，不修改任何Architecture、ADR、Contract、Project JSON、Core、Timeline、Preview、Export、Qt、Python、测试、example、`__init__.py`或API Map。
- Workspace architecture、AI Architecture、composition、E2b2d2c3f1与全部代码实施继续暂停；E、v0.12.2与v0.12仍未完成，尚未进入v0.12.3。
- Project mix字段、多标签runtime、Preview/Export consumer、source-independent decoder、共享mixer DSP、automation/effect/speed模型和Performance数值仍是实现缺口；统一Project history已经建立，不得再以Historical `TimelineEditSession`描述当前事实。
- 当前阶段结束状态：**R1f Audio / Mixing 详细产品需求基线已于 2026-07-25 通过战略审核，`OPEN-036`、`OPEN-068` 与 `OPEN-069` 三项 Audio 产品决定保持锁定。**
- 独立节目音频阶段状态：**`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`；Product结果已锁定，代码与产品入口未完成。**

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### AUD-UC-001 音频淡入与淡出

细化 AUD-REQ-102 简单 Clip 头尾 fades，不增加 bus、任意曲线库或 crossfade 编辑器。
- 用户显式设置头尾 Fade 时长，零表示关闭；数值与可见范围一致，超长/重叠政策在提交前清晰，不静默改写用户输入。
- 复合 Clip 的适用音频成员、淡变包络与 Element/Track 电平相乘顺序由 Audio 契约确定；不把视频 Fade 作为音频淡变。
- split/trim/变速后的范围传播明确；取消不改工程，接受一次事务，Undo/Redo 和 Save/Reopen 保持。
- 验收：固定幅度及脉冲 PCM 的首/中/末样本、静音/电平组合、结构编辑、真实 Preview/Export 样本一致。实时拖动预听依赖 PM-UC-001，不以 fake mixer 作为最终证据。

### AUD-UC-002 直接录制旁白

- 正式 UI 提供设备选择、开始/停止、试听、重录、取消和确认添加；不包括 TTS、AI 降噪或语音识别。
- 权限拒绝、设备丢失、写入失败、切/关标签与退出均有可恢复状态；无确认不得悄悄录音、导入或写 Timeline。
- 录制结果先是受管理候选；确认添加经正式 Media admission 和显式 Timeline 目标/播放头规则，一次内容事务；失败不留半个 Asset/Clip。
- 实施前明确录音文件的长期 owner、保存位置、发布与清理边界；取消只清自己的候选，Undo 不能删除仍被引用或可 Redo 的资源。
- 验收：录制/停止/试听/重录/取消/确认全流程、设备失败与迟到回调、多标签、Undo/Redo、Save/Reopen 和 Export；注入 PCM 可覆盖逻辑但不得冒充物理麦克风证据。
