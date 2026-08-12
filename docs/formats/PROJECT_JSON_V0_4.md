# Project JSON v0.4 Contract

## 1. 状态与owner

- 契约版本：`movix.project_json.v0.4`。
- schema：`movix.project.v0.4`。
- 设计状态：**`REVIEW-DESIGN-V04-ONLY-MEDIA-ADMISSION-RESET-001 = Accepted`。**
- 目标owner：`movix.core`拥有字段、规范编码和唯一v0.4 reader/writer；`movix.app`只提供source/target document context并协调原子发布。
- 当前实现状态：001A已完成Core/Project JSON/Simple Plan格式片段并删除v0.1-v0.3 runtime reader/migration/schema集合与opaque兼容入口；001B–001C4已完成media/preflight/app/Qt consumer切换及未消费foundation删除；001D1已将当前Project fixture、export vector、Simple Plan example和本地技术smoke工程重建为v0.4，并删除无consumer旧migration vector；001D2完整自动门已通过（`2371 passed、1 skipped`，退出码`0`，唯一skip为`WinError 1314` symlink权限环境项）。001D4正式`movix`入口人工复验已通过，v0.4-only Media cutover = `Accepted`，当前原子changeset允许进入最终提交；完整Media Product仍未完成。

直接Product锚点：Workspace `DOC-002`–`DOC-004`、`DOC-008`、`SET-003`，Media `OPEN-050`、`OPEN-051-R`、`OPEN-053-R`及`MA-SC-042`–`MA-SC-050`。v0.4继承当前单Sequence、完整ProgramSettings与Timeline graph领域不变量，但不依赖v0.3 runtime reader、migration或测试oracle。首次发布前破坏性cutover政策唯一来源是[ADR-0006](../adr/0006-pre-release-breaking-cutover-compatibility-policy.md)。

## 2. 目标与非目标

目标：

1. 让Core semantic media target成为Project中的唯一媒体位置owner。
2. 持久保存正式Import/Replace建立的可空expected media baseline，并让无baseline明确表示unverified但可fresh消费。
3. 让Save As只按目标document context重编码locator，同时保持物理媒体目标与Project语义不变。
4. 让reader、writer、公共入口和真实consumer都只接受v0.4，不保留开发期旧格式兼容路线。

非目标：

- 保存当前observation、probe结果、Preview/Export任务、UI选择、history、dirty或revision。
- 完整内容哈希、proxy/cache identity、Import review、thumbnail或Source Monitor状态。
- 改变Simple Plan v0.1；其`assets[].uri`继续是必填locator输入。
- 提供v0.1-v0.3 reader、migration、opaque compatibility字段、schema selector或fallback。

## 3. 顶层结构

顶层字段与v0.3相同：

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

字段集合是closed的。UTF-8、两空格缩进、末尾换行、有限数字、精确时间/帧率以及Sequence/Timeline完整性规则继续沿用v0.3。当前公共入口是`Project.to_dict()`、`Project.from_dict()`、`Project.save_json()`、`Project.load_json()`及`target_project_to_v04_*`/`target_project_from_v04_*`；写入必须提供`ProjectDocumentContext`。

## 4. Asset结构

每个Asset固定包含：

```json
{
  "id": "asset-1",
  "name": "Camera",
  "uri_kind": "project_relative",
  "uri": "media/camera.mov",
  "expected_media_baseline": null,
  "metadata": {},
  "streams": []
}
```

`uri_kind`只有：

- `project_relative`：规范非空相对路径，只按Project document目录解析；禁止`..`逃逸。
- `absolute_local`：规范绝对本地`file:` URI。

`uri`只是当前文档对Core semantic target的编码，不是Project semantic owner。Core `Asset`没有`uri`字段或兼容property；consumer不得重新解析该字符串。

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

每个`physical_streams[]`按`container_stream_index`严格递增，固定包含`format_stream_id`、`kind`、`time_base`、`first_presentation_time`、`presentation_offset`、`duration`、`frame_rate_mode`、`frame_rate`、`display_transform`、`coded_width_pixels`、`coded_height_pixels`、`pixel_aspect_ratio`和`sample_rate`。video/audio条件字段、精确有理数与时间表示由[Expected Media Baseline](../media/EXPECTED_MEDIA_BASELINE_V0_1.md)固定。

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

## 8. 原子cutover与验收

后继实现必须把下列内容放入同一个最终changeset：

1. v0.4 schema、Core reader/writer、Project方法与app storage/Open成为唯一产品路径；
2. 删除v0.1-v0.3 reader/migration模块、公共`ProjectMigration*`/schema集合、Workspace legacy decision/continuation和所有调用方；
3. 删除`OpaqueLegacyMediaTarget`、`opaque_legacy`、`decode_legacy_media_locator`等只服务兼容的字段/类型/API；Simple Plan改用唯一strict local locator codec；
4. 重建全部Project、Program、media、Preview、Export fixture/vector/example/smoke为v0.4；旧oracle不得继续证明可读取旧schema；
5. 更新package `__all__`、API Map与公共导入测试；本设计批不提前修改当前API地图；
6. 删除扫描、完整pytest、v0.4 round-trip/Save As、正式`movix`人工smoke全部通过后，才可称为cutover完成。

允许保留的v0.1-v0.3内容仅限明确标注historical/superseded的文档与Git历史；生产代码、运行时分支、公共入口、fixture、example、smoke和测试oracle中不得保留可执行旧路线。不得以双reader、compatibility field、异常fallback或test-only production seam换取全仓绿色。

本设计反向检查要求：v0.4 writer输出唯一schema；baseline `None` round-trip后仍unverified且可由fresh evidence消费；observation不修改Project；Save As只重编码同一local semantic target；任一reader/admission失败都发生在Project或runtime外部副作用前。
