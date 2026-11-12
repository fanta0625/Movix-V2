# Movix v2 Preview / Source & Program Monitoring 详细产品需求 v0.1

## 1. 文档状态与职责

- 状态：**R1d Preview / Source & Program Monitoring 详细产品需求基线已于2026-07-24通过战略审核，八项产品决定保持锁定。**
- Media Admission reset状态：`OPEN-051-R`/`OPEN-053-R`及`PM-REQ-073`–`PM-REQ-083`相关修订已由`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`锁定；001C3已完成Preview与Export的唯一Workspace `MediaObservationOwner` batch-only consumer接线，此后轻量Media Panel与独立Recheck已删除，完整Media Panel尚未实现。001D1 artifact重建、001D2完整自动门与001D4正式`movix`入口人工复验均已通过；完整Preview / Monitoring Product场景仍未完成。
- 独立节目音频状态：**`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`。** Preview目标消费Program给出的audio contributions；link只改变Timeline共同编辑和组合显示，unlink不改变节目贡献或可听结果。当前实现已切换为可选video与有序audio contributions，并由最终preflight处理零项规范静音、单项执行和多项mixer缺失阻塞；完整Preview / Monitoring Product、真实mixer及其他未交付能力仍未完成。
- 累计验证状态：**`VERIFY-PROGRAM-INDEPENDENT-AUDIO-WINDOWS-PRODUCT-SMOKE-001S = VERIFIED`（2026-08-28）。**用户确认通过正式`movix PATH_TO_PROJECT`入口完成audio-only、独立Audio、linked/unlinked、zero-contribution静音、多Audio Preview/Export启动前阻塞及恢复，以及Timeline、Project Format、Workspace、Export、Diagnostics入口矩阵。本登记只确认当前实现范围，不新增Product要求，也不把完整Preview / Monitoring、mixer或未来Source/Media能力写成完成。
- 上位产品基线：[`MOVIX_V2_PRODUCT.md`](MOVIX_V2_PRODUCT.md)、[`DESKTOP_EDITOR_REQUIREMENTS_V0_1.md`](DESKTOP_EDITOR_REQUIREMENTS_V0_1.md)、已审核的 [`WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md`](WORKSPACE_PROJECT_REQUIREMENTS_V0_1.md)、[`MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md`](MEDIA_ASSET_MANAGEMENT_REQUIREMENTS_V0_1.md) 与 [`TIMELINE_EDITING_REQUIREMENTS_V0_1.md`](TIMELINE_EDITING_REQUIREMENTS_V0_1.md)。
- 目标：完整定义第一代 Source Monitor、Program Monitor、transport、seek/scrub、逐帧、source range、timecode、A/V、gap/EOS、编辑刷新、错误恢复、多标签生命周期、Program Canvas/Export 一致性及 P1/P2 专业监看边界。
- 长期职责：本文经战略审核后成为 Preview / Monitoring 的完整总产品需求；后续只建立 Architecture、ADR、Contract、实施 Plan 或对本文作必要增量修订，不再另建重复的完整 Preview 总需求。
- 非目标：不设计类、DTO、Protocol、CommandId、QAction、controller、timer、pump、worker、decoder、线程、缓存、音频设备、调度算法、composition root、公共 API 或 Project JSON 字段；不修改 Core/Sequence 映射、Architecture、ADR、Contract、Plan、代码或测试；不授权实现。
- 编号说明：本文使用 `PM-REQ-###` 标识详细要求，使用 `PM-SC-###` 标识详细验收场景。它们不是新的 R0 Requirement，不改变 R0 的 122 条 Requirement、优先级或行级状态。

本文锁定`OPEN-005`、`OPEN-006`、`OPEN-017`、`OPEN-030`，并将四项R1d决定稳定登记为`OPEN-057`–`OPEN-060`；同时继承`OPEN-020`、`OPEN-029`、`OPEN-031`、`OPEN-039`、`OPEN-056`。旧`OPEN-053`消费限制已由Accepted reset以`OPEN-053-R` supersede；旧全局稳定/锁定数量只解释此前基线，本次不追溯重新计数。战略审核通过只建立Product / Requirements基线，不自动完成Architecture、ADR、Contract、Project JSON schema、Workspace composition或实现。

## 2. 目标、非目标与关键不变量

### 2.1 第一代目标

第一代 Preview / Monitoring 应让用户能够：

1. 在当前标签同时理解素材源与最终节目，且不会混淆 Source position、Program playhead 或 source range；
2. 独立播放、暂停、继续、seek、scrub 和逐帧检查 Source 与 Program；
3. 通过 Program Monitor、Timeline、标尺、playhead 与 timecode 一致地导航同一当前 Sequence；
4. 在 VFR、gap、节目 EOS、节目结束后导航、source 边界、audio-only、video-only 和空 Sequence 中得到确定反馈；
5. 检查 A/V 同步、硬切、静音区间、buffering、错误与 Retry，不把播放器状态写入工程；
6. 在编辑、Relink、Replace、Stream 重选、多标签切换、关闭和 New/Open 后只看到当前有效结果；
7. 使用与 Export 相同的持久 Sequence Canvas 和 Clip 构图判断节目画面；当前生产的自动 fit 行为将在 Effects 构图切换时按 `PM-REQ-093` 替换；
8. 在 P1/P2 获得明确分层的监听、overlay、缩放、速度、循环、全屏及多机位入口，未交付能力不伪装可用。

### 2.2 非目标

- 不恢复、修补或完成 E2b2d2c3f1，不把 `QtAVPreviewController`、`AVPreviewCoordinator` 或当前 Qt Panel 直接提升为未来产品组合方案。
- 不选择 master clock、PCM、watermark、latency、drift、buffer、decode、设备、线程、队列或 stale generation 的内部 owner 与算法。
- 不设计 Sequence In/Out、work area 或 Export range；R1c 已锁定的 P0 只消费 Source range 与 Program record time。Source/Record 三点、四点编辑由 2026-09-22 增量锁定，见 `PM-REQ-109`–`PM-REQ-111` 与 `TE-REQ-090`–`TE-REQ-094`；速度/变速不用于解决四点时长不等。
- 不决定第一代完整键盘/无障碍范围、性能数值、工程混音、色彩管理或 scopes 算法；分别留给 `OPEN-011`、`OPEN-012`、`OPEN-036`、`OPEN-037`。
- 不把 Preview 音量、监看速度、loop、fullscreen、overlay 或 Source range 写入 Project、history 或 dirty。
- 不实现 Preview、Timeline、Media、Audio、Color、Export 或 Workspace。

### 2.3 不得破坏的不变量

- 第一代每个工程标签只有一个用户可见当前 Sequence；Timeline、Program Monitor 与 Export 解释同一节目。
- Sequence edit rate 当前固定为 `30/1`。Program 的帧位置、基础 timecode 与 Timeline frame boundary 使用该 edit rate；Source 的视频帧使用所选 Stream 的实际 presentation 顺序。
- Program playhead 是每标签会话状态；Preview position、timecode 与 Timeline 导航不得形成互相竞争的真相。
- 节目内容结束时间与 Timeline 可导航范围分离。尾部 marker/playhead 不延长节目或 Export；节目 EOS、gap 和节目结束后位置不得保留上一帧冒充当前内容。
- Source Monitor 观察 Asset/Stream 的 source presentation time；Program Monitor 观察当前 Sequence 的节目时间。二者的位置、range、状态与错误互不覆盖。
- Source range 是会话级监看选择，不修改 Project、Timeline、history 或 dirty；向 Timeline 提交时严格服从 R1c 已锁定的 `OPEN-031`。
- unverified Media必须持续明确标识；fresh完整observation、严格binding及当前consumer能力满足时允许Source、Add、Program Preview和Export。设置Source range、Recheck或Preview成功都不建立baseline。
- Preview、selection、focus、transport、volume、overlay、zoom、缓存、frame、error 和 task 都不是工程真相。
- 每个工程标签的 Source/Program position、稳定画面、transport intent、错误和异步结果严格隔离。切换标签时旧 Preview 立即停声、暂停并保留最近稳定位置。
- Preview 与 Export 使用相同持久 Sequence Canvas 与 Clip Transform 解释节目画面；当前自动 fit/不 crop 是尚未切换的生产行为，Effects 构图交付后按 §14 的原尺寸/裁切规则取代，不由窗口或 preset 猜 Canvas。
- 旧 frame、error、finished、Retry 或 decode 结果不能覆盖新 seek、新编辑、新媒体 revision、新标签或已关闭标签。

## 3. Source Monitor 与 Program Monitor 产品模型

### 3.1 共同状态维度

Monitor 的用户可观察状态由正交维度组成，不以一个模糊的“播放状态”吞掉全部事实：

| 维度 | Source Monitor | Program Monitor |
| --- | --- | --- |
| 观察对象 | 当前标签明确选择的 Asset 与已确认 Stream | 当前标签的当前 Sequence |
| 时间真相 | source presentation time | Sequence program time / Program playhead |
| 范围 | 可选 Source In/Out；未设置时明确“无范围” | 可选 Record In/Out（节目位置 range，会话级）；未设置时明确“无范围”。work area 与 Export range 仍不建立 |
| transport | Source 自己的 play intent 与稳定位置 | Program 自己的 play intent，与 Timeline playhead一致 |
| visual | frame、audio-only、边界、offline/unverified/changed/binding/decode错误 | composited frame、gap、EOS、节目结束后、audio-only节目、offline/错误 |
| audio | 所选 Source 音频 Stream 的监听 | 当前 Sequence 最终节目声音 |
| Canvas | 素材 display transform/aspect 的源观察 | 持久 Sequence Canvas/节目设置 |
| 持久性 | position/range/transport均不进Project | position/transport均不进Project；Canvas本身是持久Sequence真相 |

`buffering`、`seeking`、`playing`、`paused`、`ended`、`error` 是可理解的 transport 阶段；`frame`、`gap/empty`、`audio-only`、`outside/end`、`error placeholder` 是画面结果。二者必须分别表达，例如“Program buffering + 最近稳定位置 + gap”不能简化成“黑屏”。

### 3.2 详细要求

- `PM-REQ-001`：Source Monitor 只观察当前标签明确选择的 Asset 与其已确认 Stream；没有明确 Asset 时显示可解释空状态，不从 Timeline selection 猜测。用户明确激活 Asset 时，若存在多个已确认视频 Stream，默认选择其已确认 VideoStream 集合中的第一个；音频-only 或无法确定合法对象时按有效契约提供明确选择或空状态，不得扩展为任意物理流推断。
- `PM-REQ-002`：Source position 使用精确 source presentation time，并与 Program playhead、Timeline time、Clip local time 和媒体内嵌 timecode metadata 明确区分。
- `PM-REQ-003`：Source Monitor 拥有独立的 Play、Pause、Resume、Toggle、Go to Source Start、seek/scrub、Previous/Next Frame、timecode 与 Source In/Out；也可以处于明确“未设置范围”状态。任一 Source transport/range动作都不创建Clip、不移动Program playhead。
- `PM-REQ-004`：Source Monitor 必须区分 online/offline、match/changed/unverified、unbound/binding mismatch 与 decode failure；unverified 始终有持续、非仅颜色的标识。面板持续显示当前 Asset 的可识别名称、当前源位置与总时长；失败状态（缺失、不可解码、无已确认可观察分量）必须有明确占位与可见的 Retry，Retry 只重新观察/重新取帧同一 Asset，不进入永久 Loading，也不修改 Project。
- `PM-REQ-005`：Program Monitor 只观察当前标签当前 Sequence、多轨合成后的最终节目画面和声音、Program playhead 及节目状态；不读取 Source position/range 作为节目真相。
- `PM-REQ-006`：Program Monitor 使用持久 Sequence Canvas 与节目设置；设置缺失或无法解释时明确阻塞，不按当前窗口、素材方向或 Export Panel 临时选择猜测。
- `PM-REQ-007`：宽窗口中Source与Program并列；窄窗口使用清楚命名的Source/Program响应式切换，不把控件压缩到不可用。切换视图后两个Monitor各自的选择、位置、range、transport、错误和稳定结果继续保留。
- `PM-REQ-008`：两个 Monitor 可以同时保留各自选择、稳定位置、range、画面与错误；一个 Monitor 的 seek、range 或 Retry 不重置另一个 Monitor。
- `PM-REQ-009`：启动Source或Program播放时，另一个Monitor立即停声并暂停在最近稳定位置；只有目标Monitor可以发声。两个Monitor仍独立保留各自位置、range、稳定画面和错误，行为服从已锁定的`OPEN-057`。
- `PM-REQ-009A`：视图从 Source 切回 Program 不是 transport 动作（`PM-REQ-007`），但它必须恢复 Program 被 Source 播放中断前的播放意图：Program 位置不变，原本在播放的 Program 继续播放，并由 `OPEN-057` 使 Source 立即暂停，不会有两个 Monitor 同时发声。成功的 Source→Timeline 交接把视图交回 Program/Timeline 供核对结果，不自动开始播放。
- `PM-REQ-010`：transport 命令必须有明确 Monitor 目标。Monitor 内按钮天然指向自身；全局快捷键只在当前标签中由有效 Monitor 焦点或显式目标解释，文本输入/modal 优先，目标不明时拒绝并说明，不默认控制 Program。

## 4. Program transport 与一致导航

- `PM-REQ-011`：P0 Program transport 提供 Play、Pause、Resume、Play/Pause Toggle、Go to Start、Replay from EOS、精确时间读数与时间输入。
- `PM-REQ-012`：Play 从 paused position 开始；Pause 冻结最近稳定、可解释位置；Resume 继续同一播放意图。重复 Play/Pause/Resume 幂等，不创建第二份 transport 真相。
- `PM-REQ-013`：Play/Pause Toggle 依据当前 Program 的 fresh transport intent，而不是按钮文字、焦点历史或旧状态推断；buffering/seeking 中也必须得到可预测结果。
- `PM-REQ-014`：Go to Start 是到精确 Sequence time `0` 的 Program seek，不修改 Project。空 Sequence 中仍停在 `0` 且显示 empty/EOS，不伪造首帧。
- `PM-REQ-015`：Program 在 EOS 执行 Play 或 Replay 时从 `0` 建立新的播放意图；Replay 与 Retry 是不同动作，错误态不会因 Play 隐式 Retry。
- `PM-REQ-016`：Program playhead、Timeline 标尺/拖动、Monitor transport、timecode 输入都表达对同一当前 Sequence 的导航意图；接受后各处投影同一规范位置。
- `PM-REQ-017`：paused seek、playing seek、continuous scrub、编辑刷新、Retry 与 Replay 是不同用户行为，必须使用不同状态与反馈，不以一个 slider callback 代替全部语义。
- `PM-REQ-018`：buffering 保留最近稳定位置和允许保留的稳定画面，但明确说明尚未开始/继续播放；不得推进 timecode 冒充已经播放。
- `PM-REQ-019`：seeking 显示目标位置与等待状态；旧位置画面若暂时保留，必须明确是“最近稳定画面”而非目标已到达。
- `PM-REQ-020`：ended 表示节目 transport 已到节目 EOS；error 表示本次观察/播放失败。二者不能因同为无画面而合并。
- `PM-REQ-021`：Program transport 只改变 Preview 会话状态，不创建 history、不改变 dirty、不延长节目或 Export。
- `PM-REQ-022`：不可用 transport 有稳定原因；重复点击、按键连发或多个产品入口最终只提交一个 fresh Program intent，不使声音、playhead 或按钮状态分叉。

## 5. Seek 与 Scrub（`OPEN-005`）

- `PM-REQ-023`：Program 与 Source 都提供完整可 seek Preview；不得恢复“只读 slider”“暂停时禁用 seek”或只允许回到开头的旧草案。
- `PM-REQ-024`：paused discrete seek 在目标合法时更新位置并保持可理解的暂停观察；目标 frame/gap/end 尚未返回时显示 seeking，不用旧结果冒充。
- `PM-REQ-025`：Program playing discrete seek 建立新目标并保持播放意图，目标准备完成后继续播放；Source discrete seek 建立新目标后保持暂停。两种结果在操作前后均可预测。
- `PM-REQ-026`：continuous scrub 暂时取代普通transport的位置推进，拖动期间以最新用户位置为准。Program release后恢复进入scrub前的播放意图；Source release后保持暂停。
- `PM-REQ-027`：P0 Source与Program scrub均静音并暂停正常transport声音。P1是否提供audio jog/scrub留给未来独立增量决定；未交付前不显示虚假入口。
- `PM-REQ-028`：scrub 期间只需要显示最新可用目标画面、gap/end/错误；允许跳过中间请求，不得排队回放用户已越过的位置。
- `PM-REQ-028A`：连续 scrub 可以先用最近已解码缓存帧或关键帧作为临时画面，优先使用精确缓存。临时画面必须携带真实来源时间、来源身份与质量等级，且不得被标为 exact；它只能来自同一物理来源、同一媒体 revision、同一代理身份与同一预览档位，禁止借用另一构图或另一贡献栈的旧合成图。精确解码成本可接受时仍走精确路径。
- `PM-REQ-028B`：scrub release 立即安排最终目标的精确请求并恢复进入 scrub 前的播放意图；暂停、逐帧与 release 的最终画面必须精确，精确补交失败必须如实失败，旧临时画面、旧 generation 或旧档位不得覆盖新的精确结果。
- `PM-REQ-028C`：paused seek、构图不变的编辑刷新与 scrub release 在目标的精确帧尚未返回时可以保留最近一次已显示的合法画面（或刚交付的临时画面），但保留的合法性判据是**完整像素依赖**：同一 Sequence/Canvas、同一有序层栈（贡献身份、物理来源/binding/revision、display transform、Transform、opacity、blend，以及调色、效果栈、创作 LUT、转场权重与 Fade 颜色）以及其上叠加的Title/Graphics 与主字幕 cue 全部相同，只允许精确 sample 不同；栅格档位不是构图。任何构图编辑（调色、效果、LUT、转场、字幕/图文、Transform/blend、素材替换/relink、代理失效）都必须清除旧画面，不得以旧构图冒充当前目标。**同一 Program 时间、同一素材与构图但任一视频层的精确源取样改变**（slip、变速、time-map 等只改源映射的编辑）同样属于不兼容：旧帧不是该目标自己的画面，必须清除并走既有 Loading，不得因为 Program 时间相同就认作当前精确结果。判据复用既有 demand 的取样身份，不新增状态或缓存；跨 Program 时间的 seek 仍按上述构图判据保留并显示定位提示。界面必须可读出并区分三种状态：目标精确帧、临时画面（真实来源时间、`exact=false`）、同一构图的另一节目时刻的最近稳定画面；临时画面永不满足精确 demand，精确帧到达后必须替换并清除“(临时/定位中)”提示。provisional 校验提示是正交信息，不得替换画面性质，校验结束也不得把“临时/定位中”退化为通用 Loading。gap、EOS、错误与关标签仍按既有契约清除。保留画面不得被当成定位更快，也不得改变精确 seek 的解码成本。
- `PM-REQ-029`：快速连续 seek/scrub 采用 latest-wins。旧 frame、gap、error、finished 或 source result 不回跳、不闪回、不覆盖最新位置。
- `PM-REQ-030`：seek 失败时保留最近稳定位置与画面归属，显示失败目标、稳定原因、Retry/返回路径；不得把失败目标写成已到达，也不得修改工程。
- `PM-REQ-031`：Program seek 到 gap 显示 gap；到节目 EOS 显示 ended/EOS；到 EOS 后合法 Timeline 导航位置显示节目结束后/gap。Source seek 到 source end/out-of-range 使用独立 Source 边界状态。
- `PM-REQ-032`：Source与Program共享精确输入、latest-wins、P0静音scrub、stale隔离、失败原子反馈与不修改Project的底线；Program恢复原播放意图，Source保持暂停，差异必须清楚标识。

## 6. Program / Source 逐帧导航（`OPEN-006`）

- `PM-REQ-033`：P0 同时提供 Program Previous Frame/Next Frame 与 Source Previous Frame/Next Frame；能力不能被删除或用普通毫秒 seek 冒充。
- `PM-REQ-034`：Program frame step 以当前 Sequence `30/1` edit rate 的相邻合法节目帧位置为基准，并同步更新 Program playhead、timecode 与 Timeline frame boundary。
- `PM-REQ-035`：Program 在 gap 中仍逐个节目帧位置前进/后退并显示 gap，不跳到下一可见 Clip，也不重复上一帧画面。
- `PM-REQ-036`：Program最后节目帧Next到显式EOS；Timeline可导航范围延伸到EOS后时，EOS Next进入下一个节目帧网格位置并显示节目结束后/gap，Previous从该位置返回相邻节目网格。边界不是伪造视频帧，尾部marker不延长节目。
- `PM-REQ-037`：Program 在节目结束后尾部 marker/playhead 区域按节目帧网格导航，显示“节目结束后/gap”与当前位置；不得显示最后节目帧。
- `PM-REQ-038`：Program 在 offline/error 或没有可见视频但有音频时仍可按节目帧移动 playhead；画面显示对应占位/音频节目状态，不能伪造视频帧。
- `PM-REQ-039`：Source frame step 以所选视频 Stream 的实际 presentation frame/PTS 顺序选择严格前一/后一可显示帧；VFR 不编号成伪 CFR frame，也不使用 Program edit rate 生成不存在的源帧。
- `PM-REQ-040`：Source 没有视频 Stream或为 audio-only 时，Previous/Next Frame 明确不可用并说明原因；不得按音频 sample、固定毫秒或 Program frame 伪造源帧。
- `PM-REQ-041`：Source start/end、presentation offset、display transform 与实际选中帧必须可解释；最后实际presentation frame Next到独立source end状态，Previous从source end返回最后实际帧。逻辑source position与可选内嵌timecode metadata分别显示，不互相替代。

## 7. Source range 与受控 Timeline 交接

- `PM-REQ-042`：Source Monitor 提供 Set In、Set Out、Clear In、Clear Out 与 Clear Range，并持续显示 In、Out、范围时长和当前 position 与范围的关系；无范围时明确显示未设置。Clear In 只把 In 重置到当前 source start，Clear Out 只把 Out 重置到当前 source end（无已知 end 时保留原值），两者都保留另一端与当前位置，只有 Clear Range 回到明确无范围。
- `PM-REQ-043`：Source range 使用精确 source presentation time；不得以 slider 像素、显示帧序号、媒体内嵌 timecode 字符串或 float 秒保存会话选择。
- `PM-REQ-044`：有效 range 必须非空且满足 `In < Out`。设置导致相等或反序时拒绝该端点变化并保留原范围，说明可用修正；不自动交换用户意图。
- `PM-REQ-045`：In/Out 必须在当前已确认参与分量的可解释 source presentation 边界内；Set In/Out 越界时拒绝该端点修改、保留原 range 并明确反馈，不能静默裁剪成另一段素材。
- `PM-REQ-046`：Source position 与 range 独立。seek/step 可以位于 range 内外；设置/清除 range 不自动 seek，除非用户执行明确“转到 In/Out”导航动作。
- `PM-REQ-047`：Source range 不修改 Project、Timeline、history 或 dirty。向 Timeline 发起 Add/Append/Insert/Overwrite 时，明确 range 按 `OPEN-031` 严格消费；无 range 时只允许 R1c 已锁定的唯一共同完整范围政策。
- `PM-REQ-048`：unverified Source可以在持续标识下设置range；该范围不建立baseline。fresh完整observation、严格binding及当前consumer能力满足时，Add、Program Preview与Export不得仅因baseline为空而阻塞。
- `PM-REQ-049`：Source range是每标签、按精确Asset + Stream组合保存的会话状态；切回相同组合时恢复，不同组合拥有独立range。兼容且expected media baseline不变的Relink保留range；Replace、Stream重选、changed或无法证明兼容时清除并明确提示。range不进入Project/history/dirty，关闭标签或应用后可以丢失，unverified range不建立baseline。
- `PM-REQ-050`：受控 Add/Insert/Overwrite 交接必须显示所用 Asset、Stream、range、当前 Program record time 与 target/patch 摘要；Monitor 不计算 placement、track collision、A/V link 或历史事务。
- `PM-REQ-109`：Program Monitor 提供 Set Record In、Set Record Out 与 Clear Record，使用当前 Program playhead 的精确 Sequence time，并持续显示 Record In、Record Out、范围时长与“未设置”状态。Record range 与 Source In/Out 完全独立：设置任一范围不自动 seek、不改变另一范围、也不移动对方 playhead。
- `PM-REQ-110`：Record range 是每标签会话状态，不进入 Project、history 或 dirty。设置导致相等或反序、非帧对齐或早于 Sequence start 时拒绝该端点变化并保留原范围；Clear 回到无范围且不 seek；切换标签保留各自范围，关闭标签或应用后可以丢失。
- `PM-REQ-111`：Record range 只作为受控编辑交接的 Program 位置输入（三点/四点，见 `TE-REQ-090`–`TE-REQ-094`）；Program playhead、marker、Timeline EOS、viewport 或拖放落点不得冒充缺失 Record 点。四点时长不等时 Monitor 只传达结构化拒绝，不代为变速或改写用户范围。

## 8. Timecode 与位置输入

- `PM-REQ-051`：Program P0 读数以 Sequence time 和 `30/1` edit rate 表达基础 `HH:MM:SS:FF` 或等价专业格式；frame 字段范围与 edit rate一致。
- `PM-REQ-052`：Source P0 主读数是精确 source presentation time。若媒体包含 timecode metadata，可作为标明来源的附加读数展示，但不能替代逻辑 Source position 或用来绕过 presentation offset。
- `PM-REQ-053`：Program 与 Source 各自拥有独立、清楚标注的位置读数/输入；焦点、缓存、标签切换或另一个 Monitor 更新不得覆盖其文本和语义。
- `PM-REQ-054`：合法 Program timecode 输入执行 Program seek，不是 Project mutation；合法的节目 EOS 后非负帧位置可以扩展 Timeline 导航范围，但不扩展节目或 Export。
- `PM-REQ-055`：Program 负值规范到 `0` 并反馈；非法文本、非法 frame 字段、不可精确表达或无法按明确规则规范的输入拒绝且原位置不变。
- `PM-REQ-056`：Source transport/timecode seek 越界时规范到最近的 source start/end，并明确显示原目标越界与实际到达边界；source end 与 Program EOS 使用不同文案和状态。此规则不适用于 Set In/Out，后者服从 `PM-REQ-045` 的拒绝政策。
- `PM-REQ-057`：位置输入在提交前保留用户文本编辑语境；未提交文本、选择和光标不触发 transport，也不被全局播放/逐帧快捷键抢占。
- `PM-REQ-058`：当前 `30/1` 显示不得把未来不同 Sequence edit rate、drop-frame 或媒体 timecode 模式永久编码成“总是30fps”；未来格式扩展必须能保持同一逻辑位置。

## 9. A/V 播放、同步与静音区间

- `PM-REQ-059`：Program 的画面、节目声音、playhead 与 timecode观察当前 Sequence 同一节目时间和已定义 Stream/binding；不得各自推进独立时钟真相。
- `PM-REQ-060`：Source 的画面、声音、position 与 timecode观察同一 Asset/Stream 源时间；选择另一个 Stream 是明确 Source 事务，不在播放失败时 fallback。
- `PM-REQ-061`：硬切时画面与声音按同一节目切点改变；旧 Clip 的画面/声音不能跨过切点保留，边界 buffering 也不得播放错误一侧内容。
- `PM-REQ-062`：Program只有在当前节目时刻为真正video-only或零audio contribution时才提供规范静音；audio-only、独立Audio Clip以及linked/unlinked Audio Clip均由同一Program contributions决定节目声音，link状态不得改变贡献选择。audio-only Source/Program显示明确音频状态和位置，不制造黑色视频帧错误；gap显示空节目并按节目政策静音。
- `PM-REQ-063`：Program 尾部无可听内容但仍在节目内容时间域时使用明确静音区间；到节目 EOS 后停止节目播放。静音不是掩盖 unbound、decode、device 或 changed错误的 fallback。
- `PM-REQ-064`：buffering 可以保留最近稳定位置和不会冒充新内容的稳定画面；不得继续旧声音、错误推进 playhead，或把尚未到达的目标显示为当前。
- `PM-REQ-064A`：视频性能不足但仍在持续产出时，允许实际显示帧率低于节目帧率：master clock 按正常速度推进、声音连续，不冻结位置、不重建音频 epoch、不回播已被越过的节目时刻。尚未到达的目标不得超过硬同步预算被当作当前精确帧显示；短暂落后且仍在预算内的画面保留其真实节目时间并作为追赶画面呈现，其身份不得改写为当前时刻的精确帧。
- `PM-REQ-064B`：视频持续无有效进展时先进入可解释的无画面/加载状态并继续时间推进；超过恢复窗口才允许进入既有 buffering/音频 epoch 边界。真实音频欠载、设备失败与媒体错误仍按原路径显式失败，不因视频降级被隐藏；仍须区分“视频落后”与“视频无进展”。
- `PM-REQ-064C`：会话级质量档位、有界未来帧窗口与临时 scrub 画面属于 Preview 容量策略，不改变节目时间、贡献选择、Export 输出或 Project/history/dirty/revision。
- `PM-REQ-065`：Pause 后保存最近稳定、可解释位置；Resume 从该位置继续，不无提示退到上一个视频帧或 source start。
- `PM-REQ-066`：A/V drift、buffer、latency、seek反馈与realtime观察服从Performance `PPC-REQ-145`–`PPC-REQ-151`；R1d不写固定数值，也不复制音频master、queue或设备算法。任何流畅性结论必须携带实际设备、fixture、质量与竞争条件。

## 10. gap、节目 EOS 与 Source 边界

- `PM-REQ-067`：节目 EOS 等于当前 Sequence 节目内容结束时间；Timeline 导航上界、尾部 marker/playhead、窗口宽度或 Preview 缓存不改变它。
- `PM-REQ-068`：Program gap 与节目结束后都清除当前内容画面并使用可区分状态；因 aspect fit 产生的黑边不是 gap，整幅黑色节目帧也不能被误判为 gap。
- `PM-REQ-069`：seek到EOS、scrub跨EOS、从EOS Replay和EOS frame-step严格使用第5、6节已锁定规则；任何路径都不在EOS后继续错误计时或保留最后帧。
- `PM-REQ-070`：空 Sequence 的节目开始和 EOS 都是 `0`；Program 显示 empty/EOS，Play/Replay 不循环制造工作或画面，仍允许合法 Timeline 导航到尾部 marker。
- `PM-REQ-071`：只有视频、只有音频或最后一段为 gap 的节目都以节目内容结束时间为 EOS；最后一段 gap 不显示更早内容，audio-only 不伪造视频帧。
- `PM-REQ-072`：Source start/end 由所选 Stream 的实际 presentation 边界决定；Source ended 不触发 Program Replay，也不移动 Program playhead。

## 11. 编辑刷新与 Preview 版本一致性

- `PM-REQ-073`：Timeline edit 成功或拒绝后，Program Monitor 都重新观察同一当前 Sequence 的 fresh 结果；拒绝不表示可以继续显示基于旧请求的错误完成结果。
- `PM-REQ-074`：编辑刷新优先保持当前精确 Program playhead；若新节目使该位置落在 gap、EOS 或节目结束后，保持合法位置并显示对应状态，不钳制到最后画面。
- `PM-REQ-075`：持久编辑成功前为playing时，在fresh节目结果准备完成后继续播放；如需准备，先显示buffering再继续原播放意图。编辑前为paused时继续保持paused，编辑不能暗中启动播放；编辑拒绝不触发错误transport转换。
- `PM-REQ-076`：删除当前可见 Clip、trim 越过 playhead 或改变节目内容结束时间后，当前位置按新 Sequence 重新解析；marker 仍不改变 EOS。
- `PM-REQ-077`：Preview refresh 不创建 history、不修改 dirty。编辑本身的 Project/history结果由 Timeline 拥有，Preview 失败不能回滚或伪造编辑成功。
- `PM-REQ-078`：旧 frame、gap、error、finished、buffer、Retry结果不得覆盖新编辑版本；本文只锁定可观察 stale 隔离，不选择 generation/revision owner 或调用顺序。

## 12. Media 状态、错误与 Retry

| 错误类别 | Source Monitor | Program Monitor | 可用恢复方向 |
| --- | --- | --- | --- |
| offline | 显示引用位置不可用，阻塞对应消费 | 受影响节目区间阻塞/占位，不使用旧缓存 | Relink、Details、返回编辑 |
| changed | 不用新字节冒充旧Source；可查看影响 | 阻止受影响Program消费 | 恢复原文件、独立Replace、Details |
| unverified | fresh完整observation下允许持续标识的Source验证 | strict binding与能力满足时允许Program Preview | Recheck、Details；不提供Accept动作 |
| binding mismatch | 文件可访问但严格Stream身份不匹配 | 受影响区间阻塞 | Relink或严格原子Stream重选，按原因区分 |
| decode failure | binding可用但当前数据无法解码 | 对应区间/流失败 | Retry、Recheck、Details |
| device failure | Source/Program监听输出不可用 | 先停止有声播放并持续显示错误；用户明确操作后可进入持续标识的visual-only | Retry设备、选择/修复设备、明确进入visual-only |
| unknown | 显示未知稳定类别与影响 | 不猜恢复建议 | Details、Retry或返回 |

- `PM-REQ-079`：offline、changed、unverified、binding mismatch、decode failure与device failure必须区分，不能用“Media Error”或解析英文message决定恢复动作。device failure先停止有声播放并持续显示错误；只有用户执行明确操作后才进入visual-only，且Retry audio device与进入visual-only是不同动作。
- `PM-REQ-080`：Retry只重试同一Monitor、同一对象、同一位置/播放意图下可重试的失败；它不等于Replay、Recheck、Relink、Replace或Stream重选，也不建立baseline。
- `PM-REQ-081`：Retry 成功后显示 fresh 位置/状态；失败保留稳定位置与新错误；用户取消/离开等待时不伪造成功或修改工程。
- `PM-REQ-082`：Relink成功、Replace或Stream重选后，相关Source/Program结果全部失效并按fresh媒体状态重新观察。只有兼容且expected media baseline不变的Relink保留既有range；Replace、Stream重选、changed或无法证明兼容时清除range并提示。
- `PM-REQ-083`：Preview 错误、Retry、Details、等待和取消均不修改 Project、history 或 dirty；只有独立 Media/Timeline事务可以造成持久变化。

## 13. 多标签、New/Open、关闭与生命周期

- `PM-REQ-084`：只有前台标签可以发出产品 transport、seek、scrub、frame-step、range 或 Retry 命令；后台标签只保留状态并拒绝前台输入。
- `PM-REQ-085`：切换标签时旧标签立即停声、暂停并保留最近稳定 Source/Program位置；切回后保持暂停，用户显式 Play/Resume 才继续，不自动恢复声音。
- `PM-REQ-086`：A 在 playing/seeking/buffering/Retry 时切到 B，A 的 frame/error/finished/timecode不得进入 B；B 的 Monitor 使用自己的对象、位置、Canvas与错误。
- `PM-REQ-087`：关闭标签不增加 Preview 专属确认；除已有 dirty/active Export流程外，Preview协作关闭。关闭后无声音、设备、迟到结果或 UI 复活。
- `PM-REQ-088`：New/Open 成功创建或聚焦标签后，Monitor 只观察目标标签；重复路径按 `OPEN-018` 聚焦已有标签，不能创建第二份 Preview/工程真相。
- `PM-REQ-089`：关闭最后标签回 Welcome，应用 Exit 直到标签与资源真实关闭才完成；Preview 活动不阻塞普通标签切换，也不自行决定 DocumentSession、多标签 owner 或 coordinator 集合。
- `PM-REQ-090`：active Export 与 Preview状态互不伪造终态。Preview failure/close不取消Export，Export running/completed也不表示Preview已停止或成功。

## 14. Canvas、Program 构图与 Export 一致性

- `PM-REQ-091`：Program Monitor 使用当前 Sequence 持久 Canvas/节目设置；保存重开后恢复，并与 Timeline/Export指向同一节目。
- `PM-REQ-092`：Source Monitor 展示素材自身 display transform、pixel/display aspect 与 source framing；不把素材塞入 Program Canvas或假装已进入节目。
- `PM-REQ-093`：Effects 构图切换后，Program Monitor 与 Export 均按素材原始显示尺寸居中（含 source display transform 与 pixel aspect），默认不放大也不缩小；超出 Canvas 的部分在最终画面裁切，未覆盖处按下层内容或节目黑背景显示。两端共享持久 Clip Transform 结果；本条不描述当前尚未切换的自动 fit 生产行为。
- `PM-REQ-094`：Canvas 内无内容/gap状态、媒体错误占位、真实黑色视频像素、素材未覆盖但透出下层的区域，以及所有层均未覆盖的节目黑背景必须可区分；不能把层外区域预填黑并参与上层合成。
- `PM-REQ-095`：窗口 resize、DPI、Monitor zoom、100% pixel inspection 或 fullscreen只改变观察方式，不改变 Project Canvas、Clip Transform、节目内容、dirty或Export；选中 Clip 的编辑框/手柄允许越出 Canvas，但只在应用窗口的 Preview 编辑区域交互，画布外内容与编辑辅助不导出。
- `PM-REQ-096`：safe area、zoom、pixel grid、channel inspection、timecode与错误overlay仅为监看辅助，不进入Export，除非未来独立的节目图形需求明确把某内容变成持久节目元素。
- `PM-REQ-097`：当前 session-only Canvas foundation 与 P0 持久 Sequence Canvas 要求存在显式缺口。R1d只登记差距，不设计字段、schema、owner或迁移。
- `PM-REQ-098`：当前 Preview/Export相同的有限硬切策略不能冒充未来多轨合成、效果、变速、混音与色彩完成；每项能力交付后仍须在Program/Export一致性场景中重新验收。Preview过载时不得静默跳过已交付transition/effect或采用与Export不同的节目解释，只能使用明确的质量、proxy、预渲染、drop或buffering政策。

## 15. P1/P2 专业监看辅助

### 15.1 P1

首次P1交付应用级Preview volume/mute、Program safe areas、Source/Program monitor zoom与Fit、可解释的100% pixel inspection、channel inspection和扩展timecode；未列入的辅助不显示虚假入口。

- `PM-REQ-099`：首次P1提供可用的Preview volume/mute，并采用Source、Program和所有标签共享的一组应用级监听总线；安全默认响度且默认未静音，作为应用偏好恢复。它只影响本地监听输出，不改变Project音量、clip/track level、mute/solo、mix、history、dirty或Export。
- `PM-REQ-100`：首次P1 Program safe areas可以明确开关并标识所用参考框，只叠加在Program观察，不改变Canvas或Export；首次P1不向Source添加safe areas。
- `PM-REQ-101`：首次P1 Source/Program monitor zoom支持Fit与放大查看，并在像素映射可解释时提供100% pixel inspection；DPI缩放与Canvas分辨率不得混淆。
- `PM-REQ-102`：首次P1 channel inspection只改变监听/显示检查通道，不修改Stream binding、音频路由、轨道可听控制、节目色彩或Export。
- `PM-REQ-103`：首次P1扩展timecode可以增加源内嵌timecode、frame count或其他已定义读数，必须标明时间域，不能覆盖Program/Source主位置。
- `PM-REQ-104`：color scopes 的计算、色彩空间与专业工具归 Color详细需求；Preview只承载经`OPEN-037`决定的投影、布局与当前Monitor对象，不自建第二份色彩解释。

### 15.2 P2

- `PM-REQ-105`：首次P2为Source与Program提供受控离散监看速度并能明确恢复`1×`；首次P2先交付Program Fullscreen，Source Fullscreen作为同能力族后续P2增量。监看速度不改变Clip speed/time mapping，Fullscreen不改变Canvas、Project或Export；尚未交付的Source Fullscreen不显示虚假入口。
- `PM-REQ-106`：首次P2 Loop的范围来源明确可见：Source有range时循环该range，无range时循环完整source；Program循环完整节目`[0, EOS)`。尾部marker、selection或其他状态不得暗中成为循环范围；Loop不修改Project、Canvas或Export。
- `PM-REQ-107`：P2 multicam Monitor消费R1b准备的素材组及Timeline/Program多机位语义，显示角度、同步和切换结果；Media不拥有切点，Preview不私建不可审计节目。
- `PM-REQ-108`：external video output、HDR monitoring与硬件I/O仅登记为后续候选；未形成独立产品决定、Color/Delivery/Architecture边界前不承诺、不显示虚假入口。

## 16. 跨模块产品责任矩阵

| 领域 | 直接拥有 | 向 Preview / Monitoring 提供 | Preview / Monitoring 不得越权 |
| --- | --- | --- | --- |
| Workspace | 标签、前台上下文、布局、应用偏好与切换 | 当前标签、焦点、Panel可见性、标签生命周期结果 | 决定多标签对象图或把布局写入Project |
| Media | Asset/Stream、binding、revision、offline/changed/unverified、Relink/Replace/重选 | 当前可消费Source、display transform、物理状态 | 建立baseline、fallback Stream、修改locator |
| Timeline | 当前Sequence、Program playhead、节目结束时间、导航范围、edit rate、编辑事务 | Program节目位置、编辑刷新、record time与source range消费结果 | 创建Clip、计算placement、改变EOS/marker |
| Source Monitor | Asset/Stream源观察、source position、Source In/Out与源transport | 明确source selection与range交接 | 修改Program playhead、Timeline或Project |
| Program Monitor | 当前Sequence最终节目观察、Program transport、节目timecode与Canvas投影 | seek/step intent和可观察状态 | 读取Source range作为节目真相或修改Sequence |
| Audio | clip/track level、mute/solo、routing、meter、mix及工程音频 | 最终节目声音与源监听语义 | 用Preview volume替代mix或改变Export |
| Color | 输入/工作/监看/输出色彩解释、校色与scopes语义 | 可显示的转换结果及经决定scope | 猜色彩、拥有scope算法或把overlay导出 |
| Export | 冻结当前Sequence/Canvas/媒体revision并产生交付 | 与Program一致的节目与构图结果 | 用running/completed状态覆盖Preview，或读取Preview会话状态作输出真相 |
| AI | 对授权工程范围提出候选/事务 | 可请求定位Source/Program与审阅结果 | 直接驱动未确认编辑、绕过stale/媒体限制 |
| Document lifecycle | Save/New/Open/Close/Exit及attached child关闭authority | 可观察的标签/session终态与关闭结果 | 自行决定DocumentSession、多标签owner或关闭顺序 |

## 17. `OPEN-030` 已锁定 P0 Monitoring 底线

P0必须交付：

1. 独立 Source 与 Program 语义以及不会互相覆盖的稳定位置；
2. Source range、Program playhead、基础精确 timecode；
3. Program与Source上一帧/下一帧；
4. Play/Pause/Resume/Toggle/Go to Start/Replay、seek/scrub/Retry的完整P0 transport；
5. Source到受控 Add/Append/Insert/Overwrite交接，服从`OPEN-031`；三点/四点按 2026-09-22 增量消费明确 source/record range，不由 Monitor 自行计算 placement；
6. gap、EOS、source end、offline/unverified/changed/binding/decode/device状态；
7. 编辑、快速seek、媒体变化、多标签与关闭后的stale隔离；
8. Program Canvas与Export一致，Source显示素材自身transform；
9. 未交付P1/P2能力无虚假入口。

## 18. 已锁定产品决定与取舍记录

本节八项锁定结果是R1d权威产品行为。未选方案只保留为取舍记录，不能作为条件式实现或重新解释正文。

### 18.1 `OPEN-005`：T-B + A-A

已锁定：Program playing discrete seek后保持播放意图，Program scrub release恢复进入scrub前的播放意图；Source discrete seek和scrub release后均保持暂停。P0 Source与Program scrub均静音；P1 audio jog/scrub留给未来独立增量决定。所有seek/scrub执行latest-wins、目标反馈、gap/EOS/source end、失败稳定位置和stale隔离。

未选取T-A，因为Source精确检查可能意外继续播放；未选取T-C，因为Program连续导航会被不必要地打断。未选取P0有声scrub，因为它会扩大第一代音频反馈、边界与错误验收范围。

### 18.2 `OPEN-006`：方案A

已锁定显式边界落点：Program最后节目帧Next到EOS；Timeline可导航范围延伸到EOS后时，EOS Next进入下一个节目帧网格位置并显示节目结束后/gap，Previous返回相邻节目网格。Source最后实际presentation frame Next到独立source end，Previous返回最后实际帧。边界不是视频帧，尾部marker不延长节目。

未选取边界钳制，因为它不能直接检查EOS后导航区域或source end落点；未选取边界循环，因为它会与Replay和Loop混淆。

### 18.3 `OPEN-017`：监听与辅助

PRE-008锁定D-A + S-A：首次P1交付可用Preview volume/mute；Source、Program和所有标签共享一组应用级监听总线，以安全默认响度、默认未静音作为应用偏好恢复。它只影响本地监听输出，不修改工程音频、track/clip level、mute/solo、mix、history、dirty或Export。

PRE-009的三项能力分别锁定方案A：Source与Program均提供受控离散监看速度并能明确恢复`1×`；Source有range时循环该range、无range时循环完整source，Program循环完整节目`[0, EOS)`；首次P2先交付Program Fullscreen，Source Fullscreen作为后续P2增量。尾部marker、selection或其他状态不成为隐式Loop范围，速度、Loop和Fullscreen不修改Project、Canvas或Export。

取舍记录：未采用每Monitor或每标签监听值，避免Monitor/标签切换时响度跳变和状态膨胀；Source Fullscreen不与Program同批交付，以控制首次P2范围。

### 18.4 `OPEN-030`：L-B + O-B

P0锁定响应式双Monitor：宽窗口Source与Program并列，窄窗口使用明确Source/Program切换；两个Monitor的选择、位置、range、transport、错误和稳定结果继续保留，切换不混淆焦点、快捷键或transport目标。Program Monitor 的 record In/Out 由 2026-09-22 增量提供（session-only，`PM-REQ-109`–`PM-REQ-111`）。

首次P1锁定标准专业深度：Program safe areas，Source/Program monitor zoom与Fit，可解释时提供100% pixel inspection，并提供channel inspection和扩展timecode。Color scopes仍只服从`OPEN-037`，不因`OPEN-030`进入首次P1。

取舍记录：未采用固定双Monitor，以避免窄窗口挤压Timeline和控件；未采用单可见Monitor，以保留宽窗口源/节目对照；未采用最小或扩展辅助档，以覆盖常用专业检查同时避免把Source参考框和更多组合投影提前纳入首次P1。

### 18.5 `OPEN-057`：Monitor互斥播放与监听独占

锁定方案A：启动Source或Program播放时，另一个Monitor立即停声并暂停在最近稳定位置，只有目标Monitor可以发声。两个Monitor仍独立保留各自位置、range、稳定画面和错误。跨标签只有前台标签可以发出命令；切换标签立即停声并暂停旧标签Preview。

未选取双transport或完全独立播放，避免同时运动、双声混合及焦点/设备归属含糊。

### 18.6 `OPEN-058`：Source range会话保留

锁定方案B：Source range是每标签、按精确Asset + Stream组合保存的会话状态；切回相同组合时恢复，不同组合拥有独立range。兼容且expected media baseline不变的Relink保留range；Replace、Stream重选、changed或无法证明兼容时清除并明确提示。range不进入Project、history或dirty，关闭标签或应用后可以丢失；unverified range不建立baseline。

未选取单一当前range，因为反复比较素材会频繁丢失范围；未选取仅按Asset缓存，因为不同Stream时间边界可能不兼容。

### 18.7 `OPEN-059`：播放中持久编辑后的transport

锁定方案A：持久编辑成功前为playing时，在fresh节目结果准备完成后继续播放；需要准备时先进入buffering，再继续原播放意图。编辑前为paused时保持paused，编辑不能暗中启动播放。旧frame/error/finished/buffer不得回流；缩短EOS、删除当前内容或改变playhead所在内容后，按新节目准确显示gap、EOS或节目结束后。编辑拒绝不伪装成功，也不触发错误transport转换。

未选取任一编辑后暂停或按编辑类型区分，避免连续检查被频繁中断或产生难以预测的编辑分类。

### 18.8 `OPEN-060`：音频设备失败后的visual-only

锁定方案A：音频设备失败时先停止有声播放并持续显示device failure；只有用户执行明确操作后才允许进入visual-only。Retry audio device与进入visual-only是不同动作；visual-only期间错误和无声降级持续可见，不得自动静音后隐藏错误或伪装完整播放成功。

未选取阻止整个Monitor，因为音频设备故障不应完全阻断明确授权的画面检查；未选取自动静音降级，因为它容易被误解为完整播放成功。

## 19. R0 Requirement 与既有决策追踪

| R0 Requirement / 决策 | 本文覆盖 | 主要场景 |
| --- | --- | --- |
| `PRE-001` | §4–5 | `PM-SC-001`–`PM-SC-006` |
| `PRE-002` | §9–10 | `PM-SC-017`–`PM-SC-021` |
| `PRE-003` | §4 | `PM-SC-001`–`PM-SC-003` |
| `PRE-004` | §6 | `PM-SC-007`–`PM-SC-010` |
| `PRE-005` | §10 | `PM-SC-022`–`PM-SC-026` |
| `PRE-006` | §12 | `PM-SC-027`–`PM-SC-033` |
| `PRE-007` | §5、§11、§13 | `PM-SC-006`、`PM-SC-034`–`PM-SC-039` |
| `PRE-008` | §15、§18.3 | `PM-SC-045` |
| `PRE-009` | §15、§18.3 | `PM-SC-046`–`PM-SC-048` |
| `PRE-010` | §3、§7–8 | `PM-SC-011`–`PM-SC-016` |
| `PRE-011` | §15、§18.4 | `PM-SC-045`、`PM-SC-049` |
| `CAN-001`、`CAN-002`、`SEQ-003` | §14 | `PM-SC-040`–`PM-SC-042` |
| `TL-004`、`TL-005`、`TL-010`、`TL-013` | §4–8、§11、§16 | `PM-SC-004`–`PM-SC-016`、`PM-SC-034` |
| `MED-006`–`MED-008` | §7、§12 | `PM-SC-013`、`PM-SC-027`–`PM-SC-032` |
| `AUD-001`、`COL-001`–`COL-003` | §9、§15–16 | `PM-SC-017`–`PM-SC-021`、`PM-SC-045`、`PM-SC-049` |
| `DOC-006`、`NAV-004`–`NAV-006` | §13 | `PM-SC-036`–`PM-SC-039` |
| `OPEN-020` | §13 | `PM-SC-036`–`PM-SC-037` |
| `OPEN-029`、`OPEN-031` | §7、§16–17 | `PM-SC-013`、`PM-SC-016` |
| `OPEN-039`、`OPEN-056` | §10、§14 | `PM-SC-022`–`PM-SC-026`、`PM-SC-040`–`PM-SC-042` |
| `OPEN-053` | §3、§7、§12 | `PM-SC-030`–`PM-SC-031` |
| `OPEN-005`、`OPEN-006` | §5–6、§18.1–§18.2 | `PM-SC-004`–`PM-SC-010` |
| `OPEN-017`、`OPEN-030` | §3、§15、§17、§18.3–§18.4 | `PM-SC-036`、`PM-SC-045`–`PM-SC-048` |
| `OPEN-057`–`OPEN-060` | §3、§7、§11–12、§18.5–§18.8 | `PM-SC-014`–`PM-SC-015`、`PM-SC-032`、`PM-SC-034`、`PM-SC-037` |

## 20. 产品验收场景

所有场景只固定用户路径与可观察结果，不规定类、字段、timer、线程、decoder、设备或实现对象图。

| 场景 ID | 用户路径 | 可观察通过条件 | 主要追踪 |
| --- | --- | --- | --- |
| `PM-SC-001` Program Play/Pause/Resume | Program paused -> Play -> buffering/playing -> Pause -> Resume | 状态与声音一致；Pause稳定位置不退帧；Resume延续同一意图；Project/history/dirty不变 | `PM-REQ-011`–`PM-REQ-013` |
| `PM-SC-002` Toggle与重复输入 | 按钮/快捷键快速重复Toggle、Play、Pause | 只产生一个fresh transport结果，无双声、双playhead或按钮分叉；目标为当前标签Program | `PM-REQ-012`–`PM-REQ-013`、`PM-REQ-022` |
| `PM-SC-003` Go to Start与Replay | 中段Go to Start -> EOS Play/Replay -> error态Play | Go to Start到0；EOS从0重播；error态Play不冒充Retry | `PM-REQ-014`–`PM-REQ-015` |
| `PM-SC-004` Paused seek | Program暂停 -> 输入时间/点击标尺/拖slider到Clip、gap、EOS后位置 | 各入口规范为同一Program位置；保持暂停；gap/EOS后状态明确，旧画面不冒充 | `PM-REQ-016`–`PM-REQ-017`、`PM-REQ-024`、`PM-REQ-031` |
| `PM-SC-005` Playing seek | Program播放 -> 离散seek到另一Clip/gap；Source播放 -> 离散seek | Program目标fresh后继续播放；Source目标fresh后保持暂停；旧声音/画面停止，latest-wins且无回跳 | `PM-REQ-025`、`OPEN-005` |
| `PM-SC-006` Continuous scrub与rapid stale | Program/Source分别按住拖动跨多个Clip/gap/EOS或source end并快速往返 -> release | P0全程静音且只显示最新可用目标；Program恢复进入scrub前意图，Source保持暂停；迟到frame/error不回跳 | `PM-REQ-026`–`PM-REQ-030`、`OPEN-005` |
| `PM-SC-007` Program frame step | 在内容、硬切两侧、gap逐次Previous/Next | 每步是相邻30/1节目帧位置；playhead/timecode/Timeline一致；gap不伪造画面 | `PM-REQ-033`–`PM-REQ-035` |
| `PM-SC-008` Program EOS frame step | 最后节目帧 -> Next -> EOS -> Next/Previous | Next先到显式EOS，再在可导航范围内到下一节目帧网格的结束后/gap；Previous回相邻网格，边界不伪造帧且marker不延长节目 | `PM-REQ-036`–`PM-REQ-037`、`OPEN-006` |
| `PM-SC-009` Source VFR frame step | 选择VFR视频 -> 连续Previous/Next直到source end再Previous | 按实际presentation顺序，无伪CFR frame number；最后实际帧Next到独立source end，Previous返回最后实际帧 | `PM-REQ-039`、`PM-REQ-041`、`OPEN-006` |
| `PM-SC-010` 无视频逐帧 | audio-only Source和audio-only Program分别Previous/Next | Source帧按钮明确不可用；Program playhead仍按节目帧移动并显示audio-only状态 | `PM-REQ-038`、`PM-REQ-040` |
| `PM-SC-011` Source In/Out/Clear | 在Source不同position设置In、Out -> 清除 | range精确可见、非空；position独立；Clear回无范围且不seek、不dirty | `PM-REQ-042`–`PM-REQ-047` |
| `PM-SC-012` Source越界seek与非法range | Source timecode seek到start前/end后；再对合法range设置相等、反序或越界端点 | seek规范到最近start/end并反馈；非法端点修改拒绝且保留原range，不自动交换或静默裁剪 | `PM-REQ-044`–`PM-REQ-045`、`PM-REQ-056` |
| `PM-SC-013` unverified range | unverified Source查看 -> 设置range -> 尝试Add/Program/Export | Source持续标识；range可见但不建立baseline；fresh完整observation、严格binding和能力满足时三类消费继续 | `PM-REQ-048`、`OPEN-053-R` |
| `PM-SC-014` Asset/Stream/range切换 | 在A/stream1设range -> 切A/stream2、B、标签 -> 切回 | 每标签按精确Asset + Stream组合独立保存；切回相同组合恢复，不同组合不继承旧range | `PM-REQ-049`、`OPEN-058` |
| `PM-SC-015` Relink/Replace/重选后的range | 已设range -> 分别成功兼容Relink、Replace、Stream重选、changed | 仅兼容且baseline不变的Relink保留；其余清除并提示，旧range不套新媒体，旧frame全部stale | `PM-REQ-049`、`PM-REQ-082`、`OPEN-058` |
| `PM-SC-016` Source到Timeline交接 | 明确Asset/Stream/range -> 查看record time/patch/target -> Add/Insert/Overwrite | 摘要准确；Timeline按`OPEN-031`提交；Monitor不计算placement/link；失败无Project/history副作用 | `PM-REQ-047`、`PM-REQ-050` |
| `PM-SC-017` A/V硬切 | 播放包含相邻linked A/V硬切节目 | 画面与声音在同一节目切点改变，无旧侧残留或错侧buffer | `PM-REQ-059`–`PM-REQ-061` |
| `PM-SC-018` video-only | Source/Program播放video-only | 画面正常、明确规范静音，无伪音频错误或fallback | `PM-REQ-062`–`PM-REQ-063` |
| `PM-SC-019` audio-only | Source/Program播放audio-only | 声音/位置正常，画面显示audio-only而非decode黑屏错误，不伪造帧 | `PM-REQ-062` |
| `PM-SC-020` gap、零贡献与unlink | 播放穿过gap、零audio contribution或真正video-only区间 -> 将linked pair解除关联但保留Audio Clip -> 重播同一范围 | 零贡献或真正video-only才是规范静音；unlink只改变Timeline共同编辑和组合显示，Audio Clip仍存在时Program contributions与可听结果逐值不变；Preview不得查询link重新选择节目音频；gap清内容，timecode按节目推进并在EOS停止，且规范静音不掩盖错误 | `PM-REQ-062`–`PM-REQ-064` |
| `PM-SC-021` Buffering与Pause | 播放进入buffering -> Pause -> Resume | 最近稳定位置/允许画面可保留且标明；无旧声音、假推进或退帧 | `PM-REQ-018`–`PM-REQ-019`、`PM-REQ-064`–`PM-REQ-065` |
| `PM-SC-022` Program gap | seek/step/play到轨道无内容区间 | 显示gap/empty并静音，不保留前一帧；与fit黑边可区分 | `PM-REQ-067`–`PM-REQ-069` |
| `PM-SC-023` EOS与节目结束后marker | 播放到EOS -> seek到EOS后marker -> Replay | EOS等于内容结束；结束后显示明确gap；marker不扩展节目/Export；Replay从0 | `PM-REQ-067`–`PM-REQ-069` |
| `PM-SC-024` 空Sequence | 新空Sequence -> Play/Replay/step/seek到尾部marker | `0`为EOS且无伪帧/循环工作；合法导航可达marker但节目时长仍0 | `PM-REQ-070` |
| `PM-SC-025` 最后一段为gap | 节目内容末尾前为实际gap -> 播放到EOS | gap期间不显示更早内容，EOS准确停止；尾部gap语义不由缓存决定 | `PM-REQ-071` |
| `PM-SC-026` Source end vs Program EOS | Source到末尾，同时Program在不同位置 | 两个ended/boundary状态独立；Source结束不Replay Program或移动playhead | `PM-REQ-072` |
| `PM-SC-027` Offline | Source/Program当前媒体offline -> 查看影响 -> Relink成功/失败 | 状态阻塞范围准确；不使用旧缓存；成功fresh重观察，失败位置/Project不变 | `PM-REQ-079`、`PM-REQ-082` |
| `PM-SC-028` Binding mismatch | online文件的global index/kind/ID不匹配 | 与offline/decode区分；不fallback；提供Relink或严格重选的正确路径 | `PM-REQ-079` |
| `PM-SC-029` Decode failure | binding可用但frame/audio解码失败 -> Retry成功/失败 | 错误类别准确；成功fresh，失败保留稳定位置与新错误，不dirty | `PM-REQ-079`–`PM-REQ-083` |
| `PM-SC-030` Changed | 文件revision变化 -> Source/Program消费 | 新字节不冒充旧内容；Source说明changed，Program阻塞；引导恢复/Replace | `PM-REQ-079`、`PM-REQ-082` |
| `PM-SC-031` Unverified | 打开无baseline v0.4工程 -> fresh完整观察 -> Program/Export | Source持续标识unverified；strict binding和能力满足时Program/Export允许；Project/history/dirty/revision不变，未知状态不显示match | `PM-REQ-079`、`OPEN-053-R` |
| `PM-SC-032` Device failure | 播放时监听设备失败 -> 查看状态 -> 分别执行Retry audio device或明确进入visual-only | 立即停声并持续显示device failure；两个动作清楚分离；visual-only持续标明无声降级，不自动静音或伪装完整成功 | `PM-REQ-079`–`PM-REQ-081`、`OPEN-060` |
| `PM-SC-033` Retry取消与stale | error后Retry -> seek/切Asset/切标签/取消等待 -> 旧成功或失败返回 | 旧结果全部拒绝；当前稳定位置、对象和标签不被覆盖；Retry不变成Replay | `PM-REQ-080`–`PM-REQ-083` |
| `PM-SC-034` Timeline编辑刷新 | 播放/暂停在Clip内 -> delete、trim越过playhead、缩短EOS、编辑拒绝 | playing在fresh结果准备后继续，必要时先buffering；paused保持暂停；按新节目解析gap/EOS/结束后，旧结果不覆盖，拒绝不改变transport | `PM-REQ-073`–`PM-REQ-078`、`OPEN-059` |
| `PM-SC-035` Marker不影响刷新EOS | 在EOS后marker -> 编辑缩短节目 -> refresh/seek marker | marker绝对时间保留，Program显示结束后；节目/Export不延长 | `PM-REQ-074`、`PM-REQ-076` |
| `PM-SC-036` Source/Program焦点 | 两Monitor保留不同位置 -> 分别点击transport/使用全局快捷键/文本输入 | 局部按钮只控制自身；快捷键按明确焦点；文本优先；目标不明拒绝，无状态互覆 | `PM-REQ-007`–`PM-REQ-010` |
| `PM-SC-037` Source transport与Monitor播放交接 | Source独立Play/Pause/Resume/seek -> Source播放时执行Program Play；反向重复 | 目标Monitor播放且独占声音；另一Monitor立即停声、暂停在最近稳定位置并保留位置/range/画面/错误 | `PM-REQ-003`、`PM-REQ-008`–`PM-REQ-009`、`OPEN-057` |
| `PM-SC-038` A/B标签切换 | A playing/seeking/buffering -> 切B -> 切回A | A立即停声暂停并保留稳定位置；B无A frame/error；切回A仍暂停待显式继续 | `PM-REQ-084`–`PM-REQ-086`、`OPEN-020` |
| `PM-SC-039` 关闭/New/Open/Exit | A播放 -> Close A；New/Open B；重复Open；关闭最后标签/Exit | 无Preview专属确认；关闭无声音/迟到复活；重复路径聚焦；Welcome/Exit只在真实生命周期结果后出现 | `PM-REQ-087`–`PM-REQ-090` |
| `PM-SC-040` Program Canvas与Export | 同一横/竖Sequence在Program观察并Export，含小素材与大于Canvas的素材 | 默认原尺寸居中，小素材不放大、大素材被Canvas裁切；修改Clip Transform后Preview与Export同构图；resize只改变观察尺度 | `PM-REQ-091`、`PM-REQ-093`–`PM-REQ-095` |
| `PM-SC-041` Source display transform | 选择旋转/镜像/非方形显示素材 -> Source检查 -> 加入Program | Source按素材transform/aspect显示；不冒充Program Canvas；Program按Sequence构图 | `PM-REQ-092` |
| `PM-SC-042` black/empty区分 | 素材未覆盖区域透出下层、无层覆盖黑背景、真实黑帧、gap、offline占位分别观察 | 状态可区分且timecode/错误准确；不得将上层区域外的黑色当作不透明视频像素 | `PM-REQ-094` |
| `PM-SC-043` Canvas持久缺口 | New选择节目设置 -> Save重开 -> Program/Export | 产品验收要求持久一致；当前session-only foundation不能用于通过此场景 | `PM-REQ-091`、`PM-REQ-097` |
| `PM-SC-044` Preview与active Export | A启动Export后继续Preview/编辑/切标签 -> Preview失败/关闭 | Export状态保持真实且归属A；Preview不伪造Export终态，反向亦然 | `PM-REQ-090` |
| `PM-SC-045` P1 volume/mute与监看辅助 | 调整应用级volume/mute并切Source/Program/标签；使用Program safe areas、双Monitor zoom/Fit/100%、channel和扩展timecode | 所有标签和Monitor共享监听值并按应用偏好恢复；辅助对象/时间域清楚；不改Project/mix/Export或烧入输出 | `PM-REQ-099`–`PM-REQ-104`、`OPEN-017`、`OPEN-030` |
| `PM-SC-046` P2监看速度 | 分别以受控非1×检查Source/Program -> 明确回1× -> 保存/Export | 两个Monitor的位置和声音反馈可理解；Clip speed/time mapping、dirty和Export不变 | `PM-REQ-105`、`OPEN-017` |
| `PM-SC-047` P2 Loop | Source有range、Source无range、Program完整节目分别Loop并跨边界 | 依次使用明确range、完整source、`[0, EOS)`；marker/selection不成为范围；停止Loop不改工程 | `PM-REQ-106`、`OPEN-017` |
| `PM-SC-048` P2 Fullscreen | Program进入退出Fullscreen并改变DPI/窗口；检查Source入口 | Program能力可用且不改变Canvas/position/zoom/Project/Export；Source在后续P2增量交付前无虚假入口 | `PM-REQ-105`、`OPEN-017` |
| `PM-SC-049` Scopes/Color边界 | 打开经Color决定的scope并切Source/Program/色彩状态 | scope对象与色彩解释准确；Preview只承载投影，不猜Color或写Project | `PM-REQ-104`、`OPEN-037` |
| `PM-SC-050` P2 multicam边界 | Media准备角度 -> Program多角度监看/切换 -> 保存/Export | 角度同步与切点可审计；Media只准备，Program/Timeline拥有节目结果；未交付前无入口 | `PM-REQ-107` |
| `PM-SC-051` 无虚假入口 | 检查尚未独立决定或尚未进入对应增量的audio jog/scrub、Source safe areas、Color scope、Source Fullscreen、multicam、HDR/hardware output | 未交付项不显示可点击或永久disabled入口；产品说明不声称已支持。Record In/Out 已进入 2026-09-22 增量，不属于本清单 | `PM-REQ-027`、`PM-REQ-100`、`PM-REQ-104`–`PM-REQ-105`、`PM-REQ-107`–`PM-REQ-108` |
| `PM-SC-052` Program Record In/Out 与三点四点交接 | Program 在 gap/边界设 Record In（三点）→ 设 Record In/Out 制造等时长与不等时长（四点）→ 分别在 Source 设 In/Out 后执行 Insert/Overwrite → 清除范围、非法顺序、切标签 | Record 与 Source 范围独立可见、session-only、不 dirty；三点按精确源时长推导缺失点并拒绝越界/非帧对齐；四点时长不等结构化拒绝且不改写用户范围、不变速；无 Record 点时使用 Program playhead；成功后一次 history、selection/playhead/viewport 与 Program refresh 与既有 Insert/Overwrite 一致 | `PM-REQ-042`–`PM-REQ-050`、`PM-REQ-109`–`PM-REQ-111`、`TE-REQ-090`–`TE-REQ-094` |

## 21. 当前来源冲突与产品缺口

| 冲突/缺口 | R1d 产品要求 | 当前来源或实际行为 | 本文处理 |
| --- | --- | --- | --- |
| 完整P0 Preview vs旧只读/暂停seek草案 | Source/Program均完整seek/scrub；Program保持播放意图，Source检查后暂停，P0 scrub静音 | 历史草案曾禁用或弱化seek；当前Qt slider行为也不是完整产品决定 | 明确判定冲突；不得用旧草案覆盖P0 |
| 独立Source缺失 | P0同时拥有独立Source与Program语义、range、timecode、frame step | 当前正式路径只有Program Preview，没有独立Source Monitor | 登记真实缺口；不设计实现 |
| 有限技术基础 vs专业Monitoring | transport/generation/A/V/stale可复用为当前证据，但不等于完整Monitoring | 当前`AVPreviewCoordinator`、Qt Panel/Controller主要覆盖Program硬切、有限slider和错误 | 不把现有对象提升为未来composition |
| 多标签产品 vs单活动runtime/provider | 每标签独立Source/Program状态，前台命令与迟到结果隔离 | 当前单活动DocumentSession/runtime provider只解析一组preview | 登记冲突；不决定对象集合或owner |
| 持久Canvas vs session-only Canvas | Sequence Canvas保存重开且Program/Export一致 | 当前private Canvas foundation是session-only且不进入Project | 登记缺口；不修改schema |
| 完整节目语义 vs有限硬切 | 未来多轨、变速、效果、混音、色彩在Program/Export一致 | 当前Preview/Export支持有限top-visible video与Program提供的有序audio contributions；零贡献为规范静音，单项可执行，多项在mixer能力缺失时启动前阻塞 | 登记阶段差距，不虚假宣称 |
| EOS后导航 vs当前duration钳制 | Timeline可导航范围可超过节目EOS，Program显示结束后/gap | 当前Qt slider以Timeline duration设上界，当前协调器seek规范到duration/ENDED | 登记与R1c `OPEN-056`的可能差距；不修改Contract/代码 |
| 产品Requirements vs v0.12历史Plan | R1d是完整Preview产品需求来源 | v0.12 Plan只解释有限历史包络，真实composition未完成 | Plan不能替代R1d，不恢复E2b2d2c3f1 |

## 22. 数量、评审状态与阶段影响

- 本文包含连续唯一的 `PM-REQ-001`–`PM-REQ-108`，共 108 项详细要求。
- 本文包含连续唯一的 `PM-SC-001`–`PM-SC-051`，共 51 项产品验收场景。
- `OPEN-005`、`OPEN-006`、`OPEN-017`、`OPEN-030`与`OPEN-057`–`OPEN-060`八项Preview / Monitoring产品决定均已锁定。
- 当前稳定决策为60项，其中41项已锁定、19项待决；不存在R1d临时候选名称。
- R0、R1a、R1b、R1c已审核；R1d Preview / Source & Program Monitoring详细产品需求基线已于2026-07-24通过战略审核，八项产品决定保持锁定。本文不改变R0 Requirement ID、优先级或122条总数；行级统计保持`LOCKED / OPEN / DEFERRED = 113 / 3 / 6`。
- 本文不改变任何公开行为、数据格式、模块边界、Architecture、ADR、Contract、Project JSON schema、Plan、Python、测试、example、`__init__.py` 或 API Map。
- Architecture、Contract、composition、E2b2d2c3f1 与全部实现继续暂停；E、v0.12.2 与 v0.12 仍未完成，尚未进入 v0.12.3。

## UniCut 非 AI 对齐需求增量

本节为用户明确纳入的后续产品目标，尚非实现或 Architecture/Contract 接受声明。既有阶段范围保持；实施顺序不等于 P0/P1/P2 重新分级。编号用于本领域需求追踪，既有需求的细化在条目中显式引用。实现前须解决具体 owner/持久化/共享消费边界，不能以此绕过当前有效契约，也不能因需要设计就把需求记为完成。

### PM-UC-003 预览分辨率分档与自动质量

用户可见结果：Program Monitor 提供 `自动 / 完整 / 1/2 / 1/4` 四项预览质量，默认 `自动`；比例是**画面宽高比例**，不是像素数比例。`自动` 结合监视器实际显示像素与 DPR 选择初始档位，在播放与连续 seek/拖动中依据真实的请求耗时与积压降档，暂停且交互稳定后自动补交清晰画面；手动档位稳定生效，不被自动策略暗中覆盖。监视器工具区显示当前档位反馈。
- 预览质量只改变监视与交互成本：不改 Project、history、dirty、revision、Recovery、Export 输出，也不降低工程画布或导出尺寸。
- 构图与效果强度不随档位改变：归一化几何、crop/mask/key/opacity/blend/转场与按源显示像素定义的模糊半径保持同一视觉语义；低档位允许重采样差异，不得错位、拉伸或改变阶段/效果顺序。
- 准确选帧、PTS、工程时间与音视频同步不因档位改变；旧档位迟到结果不得冒充当前档位或暂停后的清晰帧。
- 档位、耗时证据与临时缓冲是有界的运行期资源，暂停、切标签与关闭即释放；不得出现黑屏闪烁。
- 验收：真实 Workspace 的默认自动与手动档位选择、自动降档/回升/防抖、连续 seek 的迟到拒绝、暂停补交、切标签与重复开关无资源积累、零工程副作用，以及 Export 不受档位影响。PTS/时间与效果语义由 [Effects Contract §7.5](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md) 与 [A/V Preview §4.4](../app/AV_PREVIEW_COORDINATION_V0_1.md) 拥有，本条目只声明用户结果。

### PM-UC-001 参数实时预演与音量预听

产品方向为 session-only monitor parameter draft。草稿的唯一 owner、允许参数集、身份绑定与生命周期由 Effects/Audio/Preview 契约拥有（当前规范见 [Effects Contract §7.4](../effects/EFFECTS_COMPOSITING_CONTRACT_V0_1.md)、[Audio Mix Controls](../media/AUDIO_MIX_CONTROLS_V0_1.md) 与 [A/V Preview §27.6](../app/AV_PREVIEW_COORDINATION_V0_1.md)）；实现状态由 [PROJECT_CONTEXT](../PROJECT_CONTEXT.md) 拥有。
- 首批覆盖 Transform、Opacity、Crop/Blur/Sharpen/Mask 的受支持参数，以及现有 Audio Element/Track 电平；像素与音频样本须经过正式 Preview 共享处理路径。不得用构图框变化冒充画面效果、用数值变化冒充声音。
- 拖动和离散操作均实时反馈；结束沿用字段或组合 Apply 边界提交一次，同值零事务。Mask 保留组合 Apply，不因预演改成逐字段提交。
- Escape/Cancel、对象或选择集合变化、revision/generation 失效、切换/关闭标签均撤销草稿接受权，迟到结果不得复活；取消后焦点及窗口快捷键恢复。
- 草稿不进入 Project/history/dirty/revision/Save/Recovery/Export 或导出冻结观察；Apply 后清草稿并呈现 accepted 结果，不产生第二 writer。
- 验收：真实 Workspace 调整产生真实像素/PCM 差异；取消恢复，Apply 一次 Undo；草稿期间 Save/Reopen、Export 仍是 accepted 参数；快速切对象、切标签与迟到结果不串用。音量预听不改变既有监听音量 owner。
