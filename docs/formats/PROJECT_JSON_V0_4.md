# Project JSON v0.4 Contract

## 1. 状态与owner

**目标修订状态（2026-09-19）**：[Timeline Requirements §26](../product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md#26-复合-clip-与元素分离--open-087) 已确定嵌套 Clip/Element 的产品模型。旧 OPEN-086 的候选必填 `av_track_pairs` 从未实现，现已撤销。下文保留当前 v0.4 已实现格式；最终 Clip/Element closed schema、精确时间编码和主轨字段须在实施任务中原位替换并同批切换全部 consumer，不得把聊天中的简化 JSON 当作格式契约。兼容政策仍为 ADR-0006。

- 契约版本：`movix.project_json.v0.4`。
- schema：`movix.project.v0.4`。
- 设计状态：**`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。**
- 目标owner：`movix.core`拥有字段、规范编码和唯一v0.4 reader/writer；`movix.app`只提供source/target document context并协调原子发布。
- 当前实现状态：001A已完成Core/Project JSON/Simple Plan格式片段并删除v0.1-v0.3 runtime reader/migration/schema集合与opaque兼容入口；001B–001C4已完成media/preflight/app/Qt consumer切换及未消费foundation删除；001D1已将当前Project fixture、export vector、Simple Plan example和本地技术smoke工程重建为v0.4，并删除无consumer旧migration vector；001D2完整自动门已通过（`2371 passed、1 skipped`，退出码`0`，唯一skip为`WinError 1314` symlink权限环境项）。001D4正式`movix`入口人工复验已通过，v0.4-only Media cutover = `Accepted`，已提交为`21c54e4`；完整Media Product仍未完成。

直接Product锚点：Workspace `DOC-002`–`DOC-004`、`DOC-008`、`SET-003`，Media `OPEN-050`、`OPEN-051-R`、`OPEN-053-R`及`MA-SC-042`–`MA-SC-050`。v0.4继承当前单Sequence、完整ProgramSettings与Timeline graph领域不变量，但不依赖v0.3 runtime reader、migration或测试oracle。首次发布前破坏性cutover政策唯一来源是[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。

## 2. 目标与非目标

目标：

1. 让Core semantic media target成为Project中的唯一媒体位置owner。
2. 持久保存正式Import/Replace建立的可空expected media baseline，并让无baseline明确表示unverified但可fresh消费。
3. 让Save As只按目标document context重编码locator，同时保持物理媒体目标与Project语义不变。
4. 让reader、writer、公共入口和真实consumer都只接受v0.4，不保留开发期旧格式兼容路线；正式Media Import持久保存用户确认的Stream identity集合。

非目标：

- 保存当前observation、probe结果、Preview/Export任务、UI选择、history、dirty或revision。
- 完整内容哈希、proxy/cache identity、Import review、thumbnail或Source Monitor状态。
- 改变Simple Plan v0.1；其`assets[].uri`继续是必填locator输入。
- 提供v0.1-v0.3 reader、migration、opaque compatibility字段、schema selector或fallback。

## 3. 顶层结构

v0.4顶层字段完整、closed且自包含，不从v0.3继承runtime规则：

```json
{
  "schema": "movix.project.v0.4",
  "id": "project-demo",
  "name": "Demo",
  "metadata": {},
  "assets": [],
  "sequence": {},
  "timeline": {}
}
```

字段集合是closed的。规范编码固定为UTF-8、两空格缩进、末尾换行；数字必须有限，`Time`、`TimeRange`、`FrameRate`与pixel aspect ratio使用当前Core Contract的规范精确表示。当前公共入口是`Project.to_dict()`、`Project.from_dict()`、`Project.save_json()`、`Project.load_json()`及`target_project_to_v04_*`/`target_project_from_v04_*`；写入必须提供`ProjectDocumentContext`。

`sequence`必须是恰一项closed mapping：`id`、`name`、`timeline_id`、`program_settings`、`markers`、`main_video_track_id`。`program_settings`恰含`edit_rate`与`canvas`；`canvas`恰含正整数`width_pixels/height_pixels`及最简正有理`pixel_aspect_ratio`。`markers`是必填数组，每项是closed mapping：`id`、`time`、`name`、`color`；`time`使用当前Core规范精确时间，`color`是closed `MarkerColor` token（`default`/`red`/`amber`/`green`/`blue`/`violet`/`magenta`），`name`是非空可见字符串。marker按`(time, id)`规范排序，`id`在Sequence内唯一，`time`必须按`edit_rate`帧对齐；reader拒绝缺失、未知字段、非法color或非帧对齐时间。marker是Sequence拥有的持久内容，不进入`timeline` graph，不改变节目EOS或节目内容。`timeline`必须是恰一项closed mapping：`id`、`name`、`metadata`、`tracks`、`av_clip_links`。`tracks[]`中每项是closed mapping：`id`、`name`、`kind`、`locked`、`sync_locked`、`metadata`、`items`。`sequence.timeline_id`必须逐值等于`timeline.id`；不存在第二Sequence、第二Timeline、`main_timeline_id`、plural `timelines`或未归属graph。

`locked`与`sync_locked`是**必填JSON布尔**的持久Track控制状态，由`movix.core`唯一拥有；reader不提供缺省、兼容字段、fallback或第二reader。新建Track的Core默认值为`locked=False`、`sync_locked=True`。缺少、类型非bool或未知字段均以`ProjectFormatError`拒绝整个document。

`muted`与`soloed`是**必填JSON布尔**的持久Track Audio mix控制状态；`items[]`中每个`type="media"`项也带**必填JSON布尔**`muted`。三者由`movix.core`唯一拥有：新建Track与Clip默认为`false`；Track `muted`/`soloed`只允许`kind="audio"`，非Audio Track取`true`时reader以`ProjectFormatError`拒绝；Audio Track `items[]`中`type="media"`项的`muted`表示Clip Audio mute，非Audio Track的Media Clip取`true`时同样拒绝。它们不改变Clip/Track identity、order、item membership、source/timeline range、binding、`conform`或link，也不进入metadata。

`main_video_track_id`是**必填、可空**的JSON字符串，为Sequence唯一拥有的主视频轨身份（`TE-REQ-095`）。非`null`时必须逐值等于`timeline.tracks[]`中一条`kind="video"`的Track `id`；引用不存在或非Video时reader以`ProjectFormatError`拒绝整个document，不取第一条Video Track、不静默清除。`null`是合法状态（纯音频/未导入视频）。轨道重排、重命名、lock/mute/solo与内容编辑不改变该字段；删除主轨时必须同事务把它置为`null`。它不进入metadata、不是运行时manifest，也不改变Track order、item membership或link。

v0.4 reader在发布Project前必须完整验证：

- Project、Sequence、Timeline、Asset、Stream、Track、Clip、marker、`main_video_track_id`与link identity符合当前Core规则，所有引用命中exact实体且不得产生非法alias/duplicate；
- `sequence.markers`每项closed且字段合法，`id`在Sequence内唯一，`time`非负且按`edit_rate`帧对齐，`color`属于closed token集合；
- Stream的kind、duration、presentation offset、binding及video/audio条件字段符合当前Core值对象；binding kind必须与Stream kind一致；
- 每个Track只含与其kind兼容的item；Media Clip引用exact Asset/Stream，source range在Stream合法范围内，Timeline range合法，同Trackitem不重叠；Track的`locked`与`sync_locked`必须是JSON boolean，且不改变Track identity、order或item membership；
- `av_clip_links`中每项恰含`id/video_clip_id/audio_clip_id`，成员均存在、分别位于video/audio Track、引用同一Asset、具有相同Timeline range与相同Asset presentation range，且一个Clip至多属于一个link；
- 每个存在的link必须合法，但Video/Audio Clip不要求必须linked。未linked的Audio Clip与只有Audio Track内容的Project在格式/Core层合法；Program能否执行由当前Program/preflight Contract决定，不由reader删除或静音化；
- 任一字段、引用或完整性错误拒绝整个document，不发布半Project、不选择第一项、不修复引用、不进入fallback。

字段级Core语义以当前[Sequence / Program Model](../core/SEQUENCE_PROGRAM_MODEL_V0_1.md)及Core package行为为准；该引用只复用当前领域不变量，不把任何v0.1-v0.3格式文档恢复为runtime authority。

## 4. Asset结构

每个Asset固定包含：

```json
{
  "id": "asset-1",
  "name": "Camera",
  "uri_kind": "project_relative",
  "uri": "media/camera.mov",
  "expected_media_baseline": null,
  "confirmed_stream_ids": ["video-stream-0"],
  "metadata": {},
  "streams": []
}
```

`uri_kind`只有：

- `project_relative`：规范非空相对路径，只按Project document目录解析；禁止`..`逃逸。
- `absolute_local`：规范绝对本地`file:` URI。

`uri`只是当前文档对Core semantic target的编码，不是Project semantic owner。Core `Asset`没有`uri`字段或兼容property；consumer不得重新解析该字符串。

`confirmed_stream_ids`是严格的非空Stream identity数组，必须引用同一Asset中已持久化的Core Stream ID，不能用数组位置、kind唯一性或显示顺序替代物理identity。编码器按Asset Stream的物理顺序规范化该集合；reader拒绝重复、未知或空集合。Asset保留全部受支持Stream，集合只记录用户确认或默认使用的Stream，不改变binding或创建Timeline Clip。

v0.4不接受`opaque_legacy`或其他compatibility kind。Simple Plan的unknown/非本地locator在编译Project前typed拒绝；不得把不支持的locator保存进新Project等待consumer猜测。

## 5. Expected baseline

`expected_media_baseline`必须为`null`或以下closed mapping：

```json
{
  "signature_kind": "lightweight_file_stream.v0.1",
  "file_identity": null,
  "size_bytes": 1024,
  "modified_time_ns": 123456789,
  "physical_streams": []
}
```

每个`physical_streams[]`按`container_stream_index`严格递增，固定包含`format_stream_id`、`kind`、`time_base`、`first_presentation_time`、`presentation_offset`、`duration`、`frame_rate_mode`、`frame_rate`、`display_transform`、`coded_width_pixels`、`coded_height_pixels`、`pixel_aspect_ratio`、`sample_rate`和`channel_count`（audio必填，可显式`null`表示未知；video必须为`null`；缺字段拒绝）。video/audio条件字段、精确有理数与时间表示由[Expected Media Baseline](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)固定。

`null`始终表示unverified而不是match，但不是首次消费阻塞项。reader、observation、Recheck、Relink、Preview、Export、decode成功或Export job baseline都不得从当前文件观察自建baseline。只有正式Import的确认集合事务可以首次建立它，明确Replace可以原子替换它。

无baseline Asset的fresh完整observation只冻结在当次consumer request/evidence中，不进入JSON。严格binding与consumer能力满足时Preview/Export可以READY；Project、history、dirty和`project_revision`均不变化。

## 6. Context与Save As

Open使用source document的绝对规范路径和path flavor建立`ProjectDocumentContext`。Save/Save As使用目标document context编码同一Core semantic target：

```text
Open:     document locator + source context -> Core semantic target
Save As: Core semantic target + target context -> document locator
```

Save As不复制、移动或重新定位媒体，也不改变Project semantic snapshot、history、dirty或`project_revision`。可靠发布成功后，Workspace只更新document path/source context和saved baseline pointer；失败或取消保持原路径与语义不变。

## 7. 唯一reader与错误边界

- 产品reader只接受`schema == "movix.project.v0.4"`；v0.1-v0.3与unknown schema在创建tab、ProjectSession、history或runtime前以typed unsupported schema拒绝。
- `Project.from_dict()`、`Project.load_json()`和app storage/Open不接受migration intent、legacy decision或schema分派参数；失败不得转入Save As、fallback reader或第二产品路径。
- v0.4 reader严格校验`uri_kind`/`uri`组合，不回退旧locator grammar；仅允许`project_relative`和`absolute_local`。
- malformed、unknown field、非法baseline、unsupported uri kind、context缺失或不可表示target都以typed `ProjectFormatError`拒绝整个document，不发布半Project。

## 8. 已完成原子cutover与验收（Historical实施门）

以下记录v0.4-only cutover当时必须同批完成且现已完成的门；不是新的待实施兼容路线：

1. v0.4 schema、Core reader/writer、Project方法与app storage/Open成为唯一产品路径；
2. 删除v0.1-v0.3 reader/migration模块、公共`ProjectMigration*`/schema集合、Workspace legacy decision/continuation和所有调用方；
3. 删除`OpaqueLegacyMediaTarget`、`opaque_legacy`、`decode_legacy_media_locator`等只服务兼容的字段/类型/API；Simple Plan改用唯一strict local locator codec；
4. 重建全部Project、Program、media、Preview、Export fixture/vector/example/smoke为v0.4；旧oracle不得继续证明可读取旧schema；
5. 更新package `__all__`、API Map与公共导入测试；本设计批不提前修改当前API地图；
6. 删除扫描、完整pytest、v0.4 round-trip/Save As、正式`movix`人工smoke全部通过后，才可称为cutover完成。

允许保留的v0.1-v0.3内容仅限明确标注historical/superseded的文档与Git历史；生产代码、运行时分支、公共入口、fixture、example、smoke和测试oracle中不得保留可执行旧路线。不得以双reader、compatibility field、异常fallback或test-only production seam换取全仓绿色。

本设计反向检查要求：v0.4 writer输出唯一schema；baseline `None` round-trip后仍unverified且可由fresh evidence消费；observation不修改Project；Save As只重编码同一local semantic target；任一reader/admission失败都发生在Project或runtime外部副作用前。

## 9. Accepted独立音频表示

`PROGRAM-INDEPENDENT-AUDIO-ACCEPT-001 = Accepted`不改变v0.4 schema：

- Audio Clip始终按Track `items[]`中的普通`type="media"`项保存，并通过`asset_id/stream_id/source_range/timeline_range`引用exact Audio Stream；是否linked不增加字段。
- linked A/V只由`timeline.av_clip_links[]`中的可选关系表达。unlink的持久结果就是删除该exact link entry，两个member item及其全部字段逐值保留。
- audio-only Project与独立Audio Clip使用同一现有表示，reader不得因没有video或link而typed unsupported。
- Program audio contributions、Preview/Export execution DTO、mixer capability、physical first PTS observation、decoder request、meter、Diagnostics与runtime状态均不写入Project JSON。

因此独立音频实现不需要v0.5、migration、兼容字段或第二writer。若未来专业mix引入新的持久节目意图，必须由其Product/Core/format设计单独接受，不能把本次派生Program DTO偷写进v0.4。

## 10. Accepted持久Audio Mix控制

用户可观察行为由[Audio / Mixing Requirements](../product/AUDIO_MIXING_REQUIREMENTS_V0_1.md) `AUD-REQ-028`–`AUD-REQ-043`拥有，本节的唯一职责是v0.4表示：

- Track上新增必填布尔`muted`与`soloed`；Media Clip上新增必填布尔`muted`。
- 默认全为`false`；`kind`不是`audio`的Track及其Media Clip不得取`true`，reader以`ProjectFormatError`拒绝而非静默重写。
- Clip mute与Track mute/solo的持久意图只属于Core Project；它们不写入Program contribution、preflight evidence、Preview/Export job、meter或runtime状态。
- Track lock阻止该轨上全部持久Audio mix mutation；writer仍按当前持久值输出，锁本身不隐式静音或改变任何`muted`/`soloed`。
