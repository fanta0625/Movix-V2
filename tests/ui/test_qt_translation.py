from __future__ import annotations

import importlib
import importlib.util
import inspect
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _translation_module():
    return importlib.import_module("movix.ui.qt._translation")


def _translation_cards_model(keys: list[str]):
    """Build the private card list model the Timeline leaf now consumes."""

    from movix.ui.qt._timeline_card_models import _TimelineCardsModel

    model = _TimelineCardsModel()
    model.set_keys(keys)
    return model


def _catalogue_path() -> Path:
    return _translation_module()._QtTranslationOwner._CATALOGUE_PATH


def _make_owner(
    application: object,
    locale_name: str,
    catalogue_path: Path | None = None,
):
    return _translation_module()._QtTranslationOwner(
        application=application,
        _locale_name=locale_name,
        _catalogue_path=catalogue_path,
    )


def _qml_text_values(root: object) -> list[str]:
    from PySide6.QtCore import QObject

    values = []
    for child in root.findChildren(QObject):
        text = child.property("text")
        if isinstance(text, str) and text:
            values.append(text)
    return values


def _qml_translation(root: object, source_text: str) -> str:
    from PySide6.QtQml import QQmlEngine, QQmlExpression

    context = QQmlEngine.contextForObject(root)
    expression = QQmlExpression(
        context,
        root,
        f'qsTr("{source_text}")',
    )
    result = expression.evaluate()
    value = result[0] if isinstance(result, tuple) else result
    assert not expression.hasError()
    assert isinstance(value, str)
    return value


def test_application_creates_translation_owner_before_workspace_consumers() -> None:
    application_module = importlib.import_module("movix.ui.qt.application")
    source = inspect.getsource(application_module._run_application)
    assert source.index("QApplication(") < source.index(
        "_QtTranslationOwner("
    )
    assert source.index("_QtTranslationOwner(") < source.index(
        "WorkspaceWindow("
    )


def test_non_zh_cn_locales_keep_english_source_text(qt_application: object) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert owner._translator is None
        assert QCoreApplication.translate("WorkspaceWindow", "Zoom In") == (
            "Zoom In"
        )
        assert QCoreApplication.translate("timeline_leaf", "Blade") == "Blade"
        assert (
            QCoreApplication.translate("timeline_leaf", "New video track")
            == "New video track"
        )
        assert (
            QCoreApplication.translate("timeline_leaf", "New audio track")
            == "New audio track"
        )
        assert (
            QCoreApplication.translate("timeline_leaf", "New media track")
            == "New media track"
        )
    finally:
        owner.close()


def test_export_overwrite_prompt_uses_runtime_translation_path(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "WorkspaceWindow"
    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert fallback._translator is None
        assert QCoreApplication.translate(context, "Replace Existing Export") == (
            "Replace Existing Export"
        )
        assert QCoreApplication.translate(
            context, "Replace this exact file?\n%1"
        ) == "Replace this exact file?\n%1"
        assert QCoreApplication.translate(
            context,
            "The target changed since the previous confirmation.\n"
            "Replace this exact file?\n%1",
        ) == (
            "The target changed since the previous confirmation.\n"
            "Replace this exact file?\n%1"
        )
    finally:
        fallback.close()

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert owner._translator is not None
        assert QCoreApplication.translate(
            context, "Replace Existing Export"
        ) == "替换现有导出文件"
        assert QCoreApplication.translate(
            context, "Replace this exact file?\n%1"
        ) == "要替换这个确切文件吗？\n%1"
        assert QCoreApplication.translate(
            context,
            "The target changed since the previous confirmation.\n"
            "Replace this exact file?\n%1",
        ) == (
            "目标在上次确认后已改变。\n要替换这个确切文件吗？\n%1"
        )
    finally:
        owner.close()


def test_preview_strings_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "ReferencePreviewPanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Play program") == (
            "播放节目"
        )
        assert QCoreApplication.translate(context, "Pause program") == (
            "暂停节目"
        )
        assert QCoreApplication.translate(context, "Retry preview") == (
            "重试预览"
        )
        assert QCoreApplication.translate(context, "Frame") == "画面"
        assert QCoreApplication.translate(
            context, "Seeking exact frame"
        ) == "正在定位精确画面"
        assert QCoreApplication.translate(
            context, "Temporary picture"
        ) == "临时画面"
        assert QCoreApplication.translate(context, "Outside timeline") == (
            "超出时间线"
        )
        assert QCoreApplication.translate(
            context,
            "PLAYBACK FAILURE\nThe preview playback failure is unavailable.",
        ) == "播放失败\n预览播放失败，当前无法提供详细信息。"
        assert QCoreApplication.translate(context, "Record In") == "记录入点"
        assert QCoreApplication.translate(context, "Record Out") == "记录出点"
        assert QCoreApplication.translate(context, "Clear Record") == "清除记录"
        assert QCoreApplication.translate(context, "Clear Record Range") == "清除记录范围"
        assert (
            QCoreApplication.translate(context, "No record range")
            == "未设置记录范围"
        )
        assert QCoreApplication.translate(context, "Record range") == "记录范围"
        assert (
            QCoreApplication.translate(
                context, "Record In {0}  Out {1}  Duration {2}"
            )
            == "记录入点 {0}  出点 {1}  时长 {2}"
        )
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Play program") == (
            "Play program"
        )
        assert QCoreApplication.translate(context, "Frame") == "Frame"
        assert (
            QCoreApplication.translate(context, "Seeking exact frame")
            == "Seeking exact frame"
        )
        assert (
            QCoreApplication.translate(context, "Temporary picture")
            == "Temporary picture"
        )
        assert QCoreApplication.translate(context, "Record In") == "Record In"
        assert QCoreApplication.translate(context, "Record Out") == "Record Out"
        assert (
            QCoreApplication.translate(context, "No record range")
            == "No record range"
        )
    finally:
        fallback_owner.close()


def test_blend_mode_strings_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "_ClipCompositingPanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Blend mode") == "混合模式"
        assert QCoreApplication.translate(context, "Normal") == "正常"
        assert QCoreApplication.translate(context, "Multiply") == "正片叠底"
        assert QCoreApplication.translate(context, "Screen") == "滤色"
        assert QCoreApplication.translate(context, "Overlay") == "叠加"
        assert QCoreApplication.translate(context, "Reset Blend Mode") == (
            "重置混合模式"
        )
        assert QCoreApplication.translate(
            context,
            "Restore blend mode to Normal; keep opacity and transform.",
        ) == "恢复为“正常”混合模式，保留不透明度与变换。"
        assert QCoreApplication.translate(
            context, "Track is locked. Unlock it to change blend mode."
        ) == "轨道已锁定。请解锁后再更改混合模式。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The Project changed before the blend mode could be applied. "
            "Review the current mode.",
        ) == "工程在应用混合模式前已发生变化。请查看当前模式。"
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Blend mode") == "Blend mode"
        assert QCoreApplication.translate(context, "Overlay") == "Overlay"
    finally:
        fallback_owner.close()


def test_mirror_strings_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "_ClipCompositingPanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Mirror") == "镜像"
        assert QCoreApplication.translate(context, "Horizontal mirror") == (
            "水平镜像"
        )
        assert QCoreApplication.translate(context, "Mirror status") == "镜像状态"
        assert QCoreApplication.translate(
            context,
            "Flip the picture horizontally. Position, scale and rotation are "
            "unchanged; toggling again restores the original picture.",
        ) == (
            "水平翻转画面。位置、缩放和旋转保持不变；再次切换即恢复原画面。"
        )
        assert QCoreApplication.translate(
            context, "Track is locked. Unlock it to change the mirror."
        ) == "轨道已锁定。请解锁后再更改镜像。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The mirror could not be applied. Check the track lock and the "
            "project revision.",
        ) == "无法应用镜像。请检查轨道锁定和工程修订状态。"
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Mirror") == "Mirror"
        assert QCoreApplication.translate(context, "Horizontal mirror") == (
            "Horizontal mirror"
        )
    finally:
        fallback_owner.close()


def test_creative_lut_strings_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "ClipLutPanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Creative LUT") == "创意 LUT"
        assert QCoreApplication.translate(context, "Apply LUT") == "应用 LUT"
        assert QCoreApplication.translate(context, "Remove LUT") == "移除 LUT"
        assert QCoreApplication.translate(context, "Full strength") == (
            "恢复全强度"
        )
        assert QCoreApplication.translate(context, "Intensity") == "强度"
        assert QCoreApplication.translate(
            context, "No creative LUT applied"
        ) == "未应用创意 LUT"
        assert QCoreApplication.translate(
            context,
            "The applied LUT content is not available in the library. Apply "
            "another LUT or remove it.",
        ) == "已应用的 LUT 内容不在库中。请应用其他 LUT 或将其移除。"
        assert QCoreApplication.translate(
            context, "Enter an exact intensity between 0 and 1."
        ) == "请输入 0 到 1 之间的精确强度。"
        assert QCoreApplication.translate(
            "_WorkspaceLibrary", "Creative LUT"
        ) == "创意 LUT"
        assert QCoreApplication.translate(
            "_WorkspaceLibrary",
            "Browse, preview and apply a creative 3D LUT.",
        ) == "浏览、预览并应用创意 3D LUT。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The creative LUT could not be applied. Check the Track lock, the "
            "Clip target and the project revision.",
        ) == "创意 LUT 未能应用。请检查轨道锁定、片段目标与工程修订。"
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Creative LUT") == (
            "Creative LUT"
        )
        assert QCoreApplication.translate(context, "Apply LUT") == "Apply LUT"
    finally:
        fallback_owner.close()


def test_keyframe_strings_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "_ClipKeyframePanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Add Keyframe") == "添加关键帧"
        assert QCoreApplication.translate(
            context, "Delete Keyframe"
        ) == "删除关键帧"
        assert QCoreApplication.translate(context, "Previous") == "上一个"
        assert QCoreApplication.translate(context, "Next") == "下一个"
        assert QCoreApplication.translate(context, "Hold") == "保持"
        assert QCoreApplication.translate(context, "Linear") == "线性"
        assert QCoreApplication.translate(context, "Ease In") == "缓入"
        assert QCoreApplication.translate(context, "Ease Out") == "缓出"
        assert QCoreApplication.translate(context, "Ease In Out") == "缓入缓出"
        assert QCoreApplication.translate(context, "On keyframe") == "位于关键帧"
        assert QCoreApplication.translate(context, "Static") == "静态"
        assert (
            QCoreApplication.translate(
                context,
                "This parameter is animated but the current frame has no "
                "keyframe. Add a keyframe first, or navigate to an existing one.",
            )
            == "此参数已动画，但当前帧没有关键帧。请先添加关键帧，或导航到已有的关键帧。"
        )
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Add Keyframe") == (
            "Add Keyframe"
        )
        assert QCoreApplication.translate(context, "Ease In Out") == (
            "Ease In Out"
        )
    finally:
        fallback_owner.close()


def test_source_patch_and_target_strings_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "SourceMonitorPanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(context, "Track targets") == "轨道目标"
        assert QCoreApplication.translate(context, "Video source patch") == "视频源补丁"
        assert (
            QCoreApplication.translate(context, "Video patch target track")
            == "视频补丁目标轨道"
        )
        assert QCoreApplication.translate(context, "Audio source patch") == "音频源补丁"
        assert (
            QCoreApplication.translate(context, "Audio patch target track")
            == "音频补丁目标轨道"
        )
        assert QCoreApplication.translate(context, "Video source stream") == "视频源流"
        assert QCoreApplication.translate(context, "Audio source stream") == "音频源流"
        assert QCoreApplication.translate(context, "Source patch feedback") == "源补丁反馈"
        assert QCoreApplication.translate(context, "No compatible track") == "无兼容轨道"
        assert QCoreApplication.translate(context, "Choose target...") == "选择目标轨道..."
        assert QCoreApplication.translate(context, "Select stream...") == "选择流..."
        assert (
            QCoreApplication.translate(
                context, "Several source streams match this component"
            )
            == "存在多条匹配此分量的源流"
        )
        assert (
            QCoreApplication.translate(
                context, "Choose the stream explicitly in the Source Monitor"
            )
            == "请在源监视器中明确选择流"
        )
        assert (
            QCoreApplication.translate(
                context, "The patched target track is locked"
            )
            == "补丁目标轨道已被锁定"
        )
        assert (
            QCoreApplication.translate(
                context, "Unlock the target track or choose another target"
            )
            == "请解锁目标轨道或选择其他目标"
        )
        assert (
            QCoreApplication.translate(
                context, "No unique common source range for the patched components"
            )
            == "已补丁分量无唯一共同源范围"
        )
        assert (
            QCoreApplication.translate(
                context, "Set an explicit range in the Source Monitor first"
            )
            == "请先在源监视器中设置明确范围"
        )
        assert QCoreApplication.translate(context, "Append") == "追加"
        assert (
            QCoreApplication.translate(context, "Append to Timeline")
            == "追加到时间线"
        )
        assert QCoreApplication.translate(context, "Insert") == "插入"
        assert (
            QCoreApplication.translate(context, "Insert into Timeline")
            == "插入到时间线"
        )
        assert (
            QCoreApplication.translate(
                context,
                "The record range does not align to the Sequence edit rate",
            )
            == "记录范围未与序列编辑帧率对齐"
        )
        assert (
            QCoreApplication.translate(
                context,
                "The source and record ranges have different durations",
            )
            == "源范围与记录范围时长不同"
        )
        # Source Monitor completion: media name, transport Stop, endpoint
        # clears and the media-recovery entry.
        assert (
            QCoreApplication.translate(context, "Source media name")
            == "素材名称"
        )
        assert (
            QCoreApplication.translate(context, "Untitled media")
            == "未命名素材"
        )
        assert (
            QCoreApplication.translate(
                context, "Stop and go to source start"
            )
            == "停止并回到素材起点"
        )
        assert (
            QCoreApplication.translate(context, "Clear In point")
            == "清除入点"
        )
        assert (
            QCoreApplication.translate(context, "Clear Out point")
            == "清除出点"
        )
        assert (
            QCoreApplication.translate(context, "Retry source media")
            == "重试源媒体"
        )
        assert (
            QCoreApplication.translate(
                "_WorkspaceMediaPanel",
                "Double-click or press Enter to open in the Source Monitor",
            )
            == "双击或按 Enter 在源监视器中打开"
        )
        assert (
            QCoreApplication.translate(
                "WorkspaceWindow",
                "That media no longer exists in this project.",
            )
            == "该素材已不在本工程中。"
        )
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert (
            QCoreApplication.translate(context, "Track targets")
            == "Track targets"
        )
        assert (
            QCoreApplication.translate(context, "Video source patch")
            == "Video source patch"
        )
        assert (
            QCoreApplication.translate(context, "Audio patch target track")
            == "Audio patch target track"
        )
        assert QCoreApplication.translate(context, "Insert") == "Insert"
        assert (
            QCoreApplication.translate(context, "Insert into Timeline")
            == "Insert into Timeline"
        )
        assert (
            QCoreApplication.translate(
                context,
                "The source and record ranges have different durations",
            )
            == "The source and record ranges have different durations"
        )
    finally:
        fallback_owner.close()


def test_zh_cn_installs_one_catalogue_shared_by_widgets_and_qml(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    root = None
    try:
        assert owner._translator is not None
        assert QCoreApplication.translate("WorkspaceWindow", "Zoom In") == (
            "放大"
        )
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "Non-empty track cannot be deleted",
        ) == "无法删除包含内容的轨道"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The track is locked",
        ) == "轨道已锁定"
        assert QCoreApplication.translate("_WorkspaceLayout", "Timeline") == (
            "时间线"
        )
        assert QCoreApplication.translate("timeline_leaf", "Blade") == "剃刀"
        assert (
            QCoreApplication.translate("timeline_leaf", "New video track")
            == "新建视频轨道"
        )
        assert (
            QCoreApplication.translate("timeline_leaf", "New audio track")
            == "新建音频轨道"
        )
        assert (
            QCoreApplication.translate("timeline_leaf", "New media track")
            == "新建媒体轨道"
        )

        engine = QQmlEngine()
        component = QQmlComponent(
            engine,
            QUrl.fromLocalFile(
                str(
                    Path(__file__).resolve().parents[2]
                    / "src"
                    / "movix"
                    / "ui"
                    / "qt"
                    / "resources"
                    / "timeline"
                    / "timeline_leaf.qml"
                )
            ),
        )
        assert component.errors() == []
        root = component.create()
        assert root is not None
        root.setProperty(
            "projection",
            {
                "contentWidth": 10.0,
                "contentHeight": 10.0,
                "ruler": {
                    "geometry": {
                        "x": 0.0,
                        "y": 0.0,
                        "width": 10.0,
                        "height": 10.0,
                    },
                    "label": "\x1fTimeline",
                    "themeToken": "timeline_ruler",
                    "layerZ": 0,
                },
                "tracks": [],
                "ticks": [],
                "cards": [
                    {
                        "geometry": {
                            "x": 0.0,
                            "y": 10.0,
                            "width": 10.0,
                            "height": 10.0,
                        },
                        "label": "User clip",
                        "themeToken": "video_clip",
                        "visualKey": "clip-00000000",
                        "linked": True,
                        "resourceVisuals": [
                            {
                                "visualKey": "clip-00000000",
                                "role": "V",
                                "token": "pending",
                                "themeToken": "warning",
                                "placeholderStyle": "pending",
                                "statusText": "User status",
                            },
                            {
                                "visualKey": "clip-00000000",
                                "role": "A",
                                "token": "pending",
                                "themeToken": "warning",
                                "placeholderStyle": "pending",
                                "statusText": "\x1fChecking media",
                            },
                        ],
                        "layerZ": 10,
                    }
                ],
                "playhead": {
                    "line": {
                        "x": 0.0,
                        "y": 0.0,
                        "width": 1.0,
                        "height": 10.0,
                    },
                    "handle": {
                        "x": 0.0,
                        "y": 0.0,
                        "width": 1.0,
                        "height": 10.0,
                    },
                    "label": "00:00:00:00",
                    "themeToken": "playhead",
                    "layerZ": 30,
                },
                "selection": [],
                "dragOverlay": [],
                "viewport": {
                    "width": 10.0,
                    "height": 20.0,
                    "scrollX": 0.0,
                    "scrollY": 0.0,
                    "scaleX": 1.0,
                    "dpr": 1.0,
                    "framingInsetX": 0.0,
                    "visibleScene": {
                        "x": 0.0,
                        "y": 0.0,
                        "width": 10.0,
                        "height": 20.0,
                    },
                },
            },
        )
        # Keep the model alive: the QML ``var`` property is not a Python
        # owner, exactly as the adapter owns its private card model.
        cards_model = _translation_cards_model(["clip-00000000"])
        root.setProperty("cardsModel", cards_model)
        root.setProperty(
            "cardVisuals",
            {
                "clip-00000000": {
                    "label": "User clip",
                    "themeToken": "video_clip",
                    "linked": True,
                    "muted": False,
                    "primaryRole": "video",
                    "layerZ": 10,
                }
            },
        )
        root.setProperty(
            "cardGeometry",
            {
                "clip-00000000": {
                    "x": 0.0,
                    "y": 10.0,
                    "width": 10.0,
                    "height": 10.0,
                }
            },
        )
        root.setProperty(
            "cardResources",
            {
                "clip-00000000": [
                    {
                        "visualKey": "clip-00000000",
                        "role": "V",
                        "token": "pending",
                        "themeToken": "warning",
                        "placeholderStyle": "pending",
                        "statusText": "User status",
                    },
                    {
                        "visualKey": "clip-00000000",
                        "role": "A",
                        "token": "pending",
                        "themeToken": "warning",
                        "placeholderStyle": "pending",
                        "statusText": "\x1fChecking media",
                    },
                ]
            },
        )
        root.setProperty("rendererState", "degraded")
        qt_application.processEvents()
        assert root.property("renderedResourceStatusSummary") == (
            "clip-00000000:User status|clip-00000000:正在检查媒体"
        )
        text_values = _qml_text_values(root)
        assert "时间线渲染器已降级" in text_values
        assert _qml_translation(root, "Snap") == "吸附"
        assert _qml_translation(root, "Blade") == "剃刀"
        assert _qml_translation(root, "Trim start") == "裁剪起点"
        assert _qml_translation(root, "Trim end") == "裁剪终点"
        assert _qml_translation(root, "Move start") == "移动起点"
        assert _qml_translation(root, "Move end") == "移动终点"
        assert _qml_translation(root, "LINKED") == "已关联"
        assert _qml_translation(root, "Add Video Track") == "添加视频轨道"
        assert _qml_translation(root, "Add Audio Track") == "添加音频轨道"
        assert _qml_translation(root, "Delete Track") == "删除轨道"
        assert _qml_translation(root, "Lock track") == "锁定轨道"
        assert _qml_translation(root, "Unlock track") == "解锁轨道"
        assert _qml_translation(root, "Enable track sync lock") == (
            "启用轨道同步锁定"
        )
        assert _qml_translation(root, "Disable track sync lock") == (
            "禁用轨道同步锁定"
        )

        root.setProperty("rendererState", "renderer_failed")
        qt_application.processEvents()
        assert "时间线渲染器不可用" in _qml_text_values(root)
    finally:
        if root is not None:
            root.deleteLater()
        owner.close()
        qt_application.processEvents()


def test_zh_cn_blade_tool_button_tooltip_and_accessible_name(
    qt_application: object,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    fixture = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "fixtures"
        / "media"
        / "linked_av_project.movix.json"
    )
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    window = WorkspaceWindow()
    try:
        assert window.open_project(fixture) is not None
        window.show()
        qt_application.processEvents()
        layout = window._current_runtime().workspace_layout
        assert layout.timeline_blade_button.toolTip() == "剃刀"
        assert layout.timeline_blade_button.statusTip() == "剃刀"
        assert layout.timeline_blade_button.accessibleName() == "剃刀"
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
        owner.close()

    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    fallback_window = WorkspaceWindow()
    try:
        assert fallback_window.open_project(fixture) is not None
        fallback_window.show()
        qt_application.processEvents()
        fallback_layout = fallback_window._current_runtime().workspace_layout
        assert fallback_layout.timeline_blade_button.toolTip() == "Blade"
        assert fallback_layout.timeline_blade_button.statusTip() == "Blade"
        assert fallback_layout.timeline_blade_button.accessibleName() == "Blade"
    finally:
        fallback_window.hide()
        fallback_window.deleteLater()
        qt_application.processEvents()
        fallback.close()


def test_zh_cn_placement_cause_uses_runtime_catalogue(
    qt_application: object,
) -> None:
    """A placement rejection cause has real user text in both catalogues."""

    from PySide6.QtCore import QCoreApplication

    from movix.app.workspace_commands import CommandId
    from movix.ui.qt.product_shell import (
        _PLACEMENT_CAUSE_TEXT,
        _placement_cause_text,
    )

    source_text = _PLACEMENT_CAUSE_TEXT["frame_misaligned"]
    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert _placement_cause_text(
            CommandId.EDIT_INSERT, "frame_misaligned"
        ) == source_text
        # A non-placement command keeps the owner-provided message.
        assert (
            _placement_cause_text(CommandId.EDIT_DELETE, "frame_misaligned")
            is None
        )
    finally:
        fallback.close()

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        translated = _placement_cause_text(
            CommandId.EDIT_INSERT, "frame_misaligned"
        )
        assert translated != source_text
        assert translated == QCoreApplication.translate(
            "WorkspaceWindow", source_text
        )
        assert "序列帧率" in translated
    finally:
        owner.close()


def test_zh_cn_command_reason_uses_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtGui import QAction

    from movix.app.workspace_commands import CommandReasonCode
    from movix.ui.qt.product_shell import (
        _COMMAND_REASON_USER_TEXT,
        _command_feedback_text,
    )

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    action = QAction("Zoom In")
    try:
        assert _COMMAND_REASON_USER_TEXT[CommandReasonCode.TARGET_CLEAN] == (
            "Make a project change first."
        )
        assert _command_feedback_text(
            action,
            CommandReasonCode.TARGET_CLEAN,
        ) == "Zoom In - 请先修改项目。"
        assert _command_feedback_text(
            action,
            CommandReasonCode.EXPORT_JOB_ACTIVE,
        ) == "Zoom In - 请等待当前导出完成。"
    finally:
        owner.close()


@pytest.mark.parametrize("payload", (None, b"not-a-qm-catalogue"))
def test_missing_or_invalid_catalogue_fails_open_without_installing(
    qt_application: object,
    tmp_path: Path,
    payload: bytes | None,
) -> None:
    from PySide6.QtCore import QCoreApplication

    path = tmp_path / "movix_zh_CN.qm"
    if payload is not None:
        path.write_bytes(payload)
    owner = _make_owner(qt_application, "zh_CN", path)
    try:
        assert owner._translator is None
        assert QCoreApplication.translate("WorkspaceWindow", "Zoom In") == (
            "Zoom In"
        )
    finally:
        owner.close()


def test_catalogue_constructor_failure_also_fails_open(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QCoreApplication

    module = _translation_module()

    class _FailingTranslator:
        def __init__(self, _application: object) -> None:
            raise RuntimeError("translator construction failed")

    monkeypatch.setattr(module, "QTranslator", _FailingTranslator)
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert owner._translator is None
        assert QCoreApplication.translate("WorkspaceWindow", "Zoom In") == (
            "Zoom In"
        )
    finally:
        owner.close()


def test_zh_cn_media_asset_removal_strings_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Remove from Project…"
        ) == "从项目移除…"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel",
            "Remove the selected Asset from the Project",
        ) == "从项目移除所选素材"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog", "Remove from Project"
        ) == "从项目移除"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog", "File location"
        ) == "文件位置"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog", "References"
        ) == "引用情况"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog",
            "Only the Project registration is removed. The media file on disk "
            "is not deleted, moved, or modified.",
        ) == "只移除项目中的素材登记；磁盘上的媒体文件不会被删除、移动或修改。"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog", "Show in Timeline"
        ) == "在时间线中显示"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog",
            "Removal was refused: {count} Clip(s) still reference this Asset. "
            "Remove those Clips from the Timeline first.",
        ) == "已拒绝移除：仍有 {count} 个 Clip 引用该素材。请先从时间线删除这些 Clip。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "Removed the Asset from the Project. The media file on disk was "
            "not changed.",
        ) == "已从项目移除该素材。磁盘上的媒体文件未被修改。"
    finally:
        owner.close()

    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog", "Remove from Project"
        ) == "Remove from Project"
        assert QCoreApplication.translate(
            "MediaAssetRemovalDialog", "References"
        ) == "References"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Remove from Project…"
        ) == "Remove from Project…"
    finally:
        fallback.close()




def test_transition_admission_and_confirmation_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        panel = "_TransitionInspectionPanel"
        assert QCoreApplication.translate(panel, "Add transition") == "添加转场"
        assert QCoreApplication.translate(panel, "Update transition") == "更新转场"
        assert QCoreApplication.translate(panel, "Delete transition") == "删除转场"
        assert QCoreApplication.translate(panel, "Cross Dissolve") == "交叉溶解"
        assert QCoreApplication.translate(panel, "Fade From Color") == "从颜色淡入"
        assert QCoreApplication.translate(panel, "Fade To Color") == "淡出到颜色"
        assert QCoreApplication.translate(panel, "Fade color") == "淡入淡出颜色"
        assert QCoreApplication.translate(
            panel, "The target Track is locked."
        ) == "目标轨道已锁定。"
        assert QCoreApplication.translate(
            panel, "Verifying exact handle frames…"
        ) == "正在验证精确余量取帧…"
        assert QCoreApplication.translate(
            panel,
            "Current media and exact handle frames verified. Committing one "
            "history transaction.",
        ) == "当前媒体与精确余量取帧已验证。正在提交一个历史事务。"
        assert QCoreApplication.translate(
            panel,
            "The media changed during handle verification. Retry with current "
            "media.",
        ) == "余量验证期间媒体已改变。请使用当前媒体重试。"
        assert QCoreApplication.translate(
            panel, "Handle verification was cancelled."
        ) == "余量验证已取消。"

        workspace = "WorkspaceWindow"
        assert QCoreApplication.translate(
            workspace, "Delete transition and continue?"
        ) == "删除转场并继续？"
        assert QCoreApplication.translate(
            workspace, "Delete transition and continue"
        ) == "删除转场并继续"
        assert QCoreApplication.translate(
            workspace,
            "This edit would break the following transition(s):\n%1\n\n"
            "Structural edit: %2\n"
            "Deleting the transition(s) and applying the edit happen as one "
            "undoable transaction.",
        ) == (
            "此编辑会破坏以下转场：\n%1\n\n结构编辑：%2\n"
            "删除转场并应用编辑将作为一个可撤销事务完成。"
        )
        assert QCoreApplication.translate(
            workspace, "%1 (%2 frames): %3"
        ) == "%1（%2 帧）：%3"
        assert QCoreApplication.translate(
            workspace, "Trim Clip End"
        ) == "裁剪片段终点"
    finally:
        owner.close()

    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_TransitionInspectionPanel", "Add transition"
        ) == "Add transition"
        assert QCoreApplication.translate(
            "WorkspaceWindow", "Delete transition and continue"
        ) == "Delete transition and continue"
    finally:
        fallback.close()

def test_zh_cn_recovery_strings_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    from movix.app import RecoveryCandidateState, RecoveryIssueCode
    from movix.ui.qt import _recovery_dialog

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "WorkspaceWindow", "Recover Unsaved Work…"
        ) == "恢复未保存的工作…"
        assert QCoreApplication.translate(
            "WorkspaceWindow", "Recovery protection: waiting for the first copy"
        ) == "恢复保护：等待首个副本"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "Recovery protection not updated (last success {time})",
        ) == "恢复保护未更新（最近成功 {time}）"
        assert QCoreApplication.translate(
            "_WelcomeRecoverySection", "Review recovery candidates…"
        ) == "查看全部恢复候选…"
        assert QCoreApplication.translate(
            "_RecoveryDialog", "Recover Selected"
        ) == "恢复所选"
        assert (
            _recovery_dialog._state_text(RecoveryCandidateState.USABLE)
            == "可恢复"
        )
        assert (
            _recovery_dialog._issue_text(RecoveryIssueCode.PROTECTION_STALE)
            == "恢复保护未更新"
        )
        assert (
            _recovery_dialog._issue_text(RecoveryIssueCode.DISK_FULL)
            == "磁盘空间不足"
        )
    finally:
        owner.close()


def test_close_removes_installed_catalogue_and_restores_source_text(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    assert owner._translator is not None
    assert QCoreApplication.translate("WorkspaceWindow", "Zoom In") == "放大"
    owner.close()
    assert owner._translator is None
    assert QCoreApplication.translate("WorkspaceWindow", "Zoom In") == "Zoom In"
    assert (
        QCoreApplication.translate("_NewProjectDialog", "New Project")
        == "New Project"
    )


def test_media_import_review_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "MediaImportReviewDialog", "Import Confirmed Only\u2026"
        ) == "\u4ec5\u5bfc\u5165\u5df2\u786e\u8ba4\u9879\u2026"
        assert QCoreApplication.translate(
            "MediaImportReviewDialog", "Skipped: {reason}"
        ) == "\u5df2\u8df3\u8fc7\uff1a{reason}"
        assert QCoreApplication.translate(
            "MediaImportReviewDialog", "No Stream confirmed"
        ) == "\u672a\u786e\u8ba4\u4efb\u4f55\u6d41"
        assert QCoreApplication.translate(
            "MediaImportReviewDialog", "Not confirmed"
        ) == "\u672a\u786e\u8ba4"
        # The commit summary dialog owns its own Qt context.
        assert QCoreApplication.translate(
            "_MediaImportCommitSummaryDialog", "Confirm Import"
        ) == "\u786e\u8ba4\u5bfc\u5165"
        assert QCoreApplication.translate(
            "_MediaImportCommitSummaryDialog", "Import Confirmed Only"
        ) == "\u4ec5\u5bfc\u5165\u5df2\u786e\u8ba4\u9879"
        assert QCoreApplication.translate(
            "_MediaImportCommitSummaryDialog", "Back to Review"
        ) == "\u8fd4\u56de\u590d\u67e5"
    finally:
        owner.close()


def test_export_panel_publication_strings_use_zh_catalogue_and_fallback(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    context = "ExportPanel"
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            context,
            "Export completed, but a temporary artifact could not be removed.",
        ) == "导出已完成，但临时文件未能清理。"
        assert QCoreApplication.translate(
            context, "The existing target was left unchanged."
        ) == "原目标未修改。"
        assert QCoreApplication.translate(
            context, "The target may have been modified."
        ) == "目标可能已被修改。"
        assert QCoreApplication.translate(
            context, "The temporary output was removed."
        ) == "临时输出已清理。"
        assert QCoreApplication.translate(
            context, "A temporary artifact remains."
        ) == "仍有临时文件残留。"
        assert QCoreApplication.translate(
            context, "Residual artifact: %1"
        ) == "残留文件：%1"
    finally:
        owner.close()

    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert fallback._translator is None
        assert QCoreApplication.translate(
            context, "A temporary artifact remains."
        ) == "A temporary artifact remains."
    finally:
        fallback.close()

def test_zh_cn_titles_graphics_inspector_strings_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        expected = {
            "Titles & Graphics": "标题与图形",
            "Add graphics track": "添加图文轨",
            "Add title": "添加标题",
            "Add lower third": "添加姓名条",
            "Add graphic": "添加图形",
            "No graphics object selected": "未选择图文对象",
            "Primary line": "主文字",
            "Secondary line (optional)": "副文字（可选）",
            "Line spacing": "行距",
            "Letter spacing": "字距",
            "Wrap width": "换行宽度",
            "Outline": "描边",
            "Shadow": "阴影",
            "Opacity": "透明度",
            "Fade in": "淡入",
            "Fade out": "淡出",
            "Apply fade": "应用淡入淡出",
            "Lower Third": "姓名条",
            "Graphic": "图形",
            "A lower third needs a non-empty primary line.": (
                "姓名条需要非空的主文字。"
            ),
            "Style presets": "样式预设",
            "Clean White": "净白",
            "Yellow Pop": "亮黄描边",
            "Text animation": "文字动画",
            "Per character appear": "逐字出现",
            "Per character fade": "逐字淡入",
            "Reveal": "出现方式",
            "Easing": "缓动",
            "Ease in and out": "缓入缓出",
            "Apply animation": "应用动画",
            "A text animation needs a positive duration.": "文字动画需要正数时长。",
            "Apply or cancel the unapplied edits before applying a style preset.": (
                "应用样式预设前请先应用或取消未提交的修改。"
            ),
        }
        for source, translation in expected.items():
            assert (
                QCoreApplication.translate("_GraphicsPanel", source)
                == translation
            ), source
        assert QCoreApplication.translate("_GraphicsPanel", "Not a catalogued string") == (
            "Not a catalogued string"
        )
    finally:
        owner.close()


def test_zh_cn_clip_clipboard_strings_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    from movix.app.workspace_commands import CommandReasonCode
    from movix.ui.qt.product_shell import (
        _CLIP_COMMAND_REASON_TEXT,
        _COMMAND_REASON_USER_TEXT,
        _clip_command_reason_text,
    )

    owner = _make_owner(qt_application, 'zh_CN', _catalogue_path())
    try:
        assert QCoreApplication.translate(
            'WorkspaceWindow', '&Copy Clips'
        ) == '复制片段(&C)'
        assert QCoreApplication.translate(
            'WorkspaceWindow', '&Paste Clips'
        ) == '粘贴片段(&P)'
        assert QCoreApplication.translate(
            'WorkspaceWindow', 'D&uplicate Clips'
        ) == '创建片段副本(&U)'
        assert QCoreApplication.translate(
            'WorkspaceWindow', 'Copied {count} clips ({span})'
        ) == '已复制 {count} 个片段（{span}）'
        assert (
            _clip_command_reason_text('clipboard_empty') == '请先复制时间线片段。'
        )
        assert (
            _clip_command_reason_text('clip_overlap')
            == '片段会与时间线上已有片段重叠。'
        )
        assert _clip_command_reason_text('track_locked') == '目标轨道已锁定。'
        assert (
            _clip_command_reason_text('paste_target_missing')
            == '请先指定一个目标媒体轨道。'
        )
        assert (
            _clip_command_reason_text('paste_target_ambiguous')
            == '只能选择一个目标媒体轨道。'
        )
        assert (
            _clip_command_reason_text('paste_admission_handle_failed')
            == '无法校验已复制的转场素材余量。'
        )
        assert QCoreApplication.translate(
            'WorkspaceWindow', 'Verifying copied transition media and handles…'
        ) == '正在校验已复制的转场素材与余量…'
        assert (
            _COMMAND_REASON_USER_TEXT[CommandReasonCode.CLIPBOARD_EMPTY]
            == 'Copy a Timeline clip first.'
        )
        for reason in _CLIP_COMMAND_REASON_TEXT:
            assert _clip_command_reason_text(reason) != reason
    finally:
        owner.close()

def test_unicut_parameter_entries_use_zh_catalogue_and_keep_source_fallback(
    qt_application: object,
) -> None:
    """Inline keyframe entries, alignments and presets are translated."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_KeyframeDot", "Add keyframe"
        ) == "添加关键帧"
        assert QCoreApplication.translate(
            "_KeyframeDot", "keyframe on this frame"
        ) == "当前帧有关键帧"
        assert QCoreApplication.translate(
            "_KeyframeDot", "Reset animation…"
        ) == "重置动画…"
        assert QCoreApplication.translate(
            "_ClipCompositingPanel", "Align left"
        ) == "左对齐"
        assert QCoreApplication.translate(
            "_ClipCompositingPanel", "Center vertically"
        ) == "垂直居中"
        assert QCoreApplication.translate(
            "_ClipCompositingPanel",
            "Uses the visible bounds after Crop, scale and rotation.",
        ) == "依据裁剪、缩放与旋转后的可见范围计算。"
        assert QCoreApplication.translate(
            "_AnimationPresetPanel", "Animation presets"
        ) == "动画预设"
        assert QCoreApplication.translate(
            "_AnimationPresetPanel", "Fade in"
        ) == "淡入"
        assert QCoreApplication.translate(
            "_AnimationPresetPanel", "Apply preset"
        ) == "应用预设"
        assert QCoreApplication.translate(
            "ReferencePreviewPanel",
            "Animation presets need a Clip with video content.",
        ) == "动画预设需要包含视频内容的片段。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "Select one video Clip to align it on the canvas.",
        ) == "请选择一个视频片段，再在画布上对齐。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The aligned position would be outside the supported transform range. "
            "Reduce the scale or move the object first.",
        ) == "对齐后的位置会超出支持的变换范围。请先缩小缩放比例或移动对象。"
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_AnimationPresetPanel", "Fade in"
        ) == "Fade in"
        assert QCoreApplication.translate(
            "_KeyframeDot", "Add keyframe"
        ) == "Add keyframe"
    finally:
        fallback_owner.close()


def test_unicut_crop_fade_and_favorite_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    """The Unicut-alignment additions keep the single zh_CN catalogue path."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "ReferencePreviewPanel",
            "Crop mode: drag an edge or corner on the Program Monitor, or "
            "type exact inset values. Releasing applies once; Escape cancels.",
        ) == (
            "裁剪模式：在节目监视器上拖动边或角，或输入精确裁切值。"
            "释放后提交一次；按 Esc 取消。"
        )
        assert QCoreApplication.translate(
            "_AudioMixPanel", "Clip audio fade"
        ) == "片段音频淡入淡出"
        assert QCoreApplication.translate(
            "_AudioMixPanel", "Clear audio fade"
        ) == "清除音频淡入淡出"
        assert QCoreApplication.translate(
            "_AudioMixPanel",
            "Enter a non-negative fade duration in seconds, for example "
            "0.5 or 1/3.",
        ) == "请输入非负的淡变时长（秒），例如 0.5 或 1/3。"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Show favorite assets only"
        ) == "仅显示收藏素材"
        assert QCoreApplication.translate(
            '_MediaAssetCard', 'Add to favorites'
        ) == "加入收藏"
        assert QCoreApplication.translate(
            '_MediaAssetCard', 'Remove from favorites'
        ) == "从收藏中移除"
    finally:
        owner.close()

def test_unicut_batch_transform_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    """The canvas multi-selection refusals keep the single zh_CN path."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "WorkspaceWindow", "Transformed {count} clips"
        ) == "已变换 {count} 个片段"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "A selected Clip is on a locked track. Unlock it before "
            "transforming the selection.",
        ) == "所选片段位于已锁定的轨道。请先解锁再变换选择。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "A selected Clip is animated but this frame has no keyframe. "
            "Add a keyframe there first; no keyframe is created automatically.",
        ) == (
            "所选片段带有动画，但当前帧没有关键帧。请先在该处添加关键帧；"
            "不会自动创建关键帧。"
        )
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "That gesture expresses no transform. Drag further from the "
            "boundary center.",
        ) == "该手势没有产生有效变换。请从边界中心向外拖动更远。"
    finally:
        owner.close()

    fallback_owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_AudioMixPanel", "Clip audio fade"
        ) == "Clip audio fade"
        assert QCoreApplication.translate(
            '_MediaAssetCard', 'Add to favorites'
        ) == "Add to favorites"
    finally:
        fallback_owner.close()


def test_unicut_chroma_key_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    """The explicit non-AI key keeps the single zh_CN catalogue path."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_ClipEffectsPanel", "Add Chroma Key"
        ) == "添加绿幕抠像"
        assert QCoreApplication.translate(
            "_ClipEffectsPanel", "Chroma key"
        ) == "绿幕抠像"
        assert QCoreApplication.translate(
            "_ClipEffectsPanel", "Similarity"
        ) == "相似度"
        assert QCoreApplication.translate(
            "_ClipEffectsPanel", "Key color green channel"
        ) == "键色绿色通道"
        assert QCoreApplication.translate(
            "_WorkspaceLibrary", "Chroma Key"
        ) == "绿幕抠像"
        assert QCoreApplication.translate(
            "_WorkspaceLibrary",
            "Remove a solid background color explicitly, without AI "
            "segmentation.",
        ) == "显式移除纯色背景，不依赖 AI 分割。"
    finally:
        owner.close()


def test_unicut_cover_frame_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    """Cover-frame strings keep the single zh_CN catalogue path."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "CoverFramePanel", "Cover frame"
        ) == "封面帧"
        assert QCoreApplication.translate(
            "CoverFramePanel", "Use current frame"
        ) == "使用当前帧"
        assert QCoreApplication.translate(
            "CoverFramePanel", "Confirm cover"
        ) == "确认封面"
        assert QCoreApplication.translate(
            "CoverFramePanel", "Clear cover"
        ) == "清除封面"
        assert QCoreApplication.translate(
            "CoverFramePanel", "Go to cover frame"
        ) == "跳到封面帧"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The Project changed after this cover was captured. Choose a "
            "cover again to refresh it.",
        ) == "封面捕获后工程已改变。请重新选择封面以刷新。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "No accepted Program frame is available. Wait for the picture to "
            "settle, cancel any monitor preview and try again.",
        ) == (
            "当前没有可用的接受后节目帧。请等待画面稳定、取消任何监视器预演后重试。"
        )
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The Project changed after this capture, so the cover was not "
            "applied. Capture the current Program frame again.",
        ) == "本次捕获后工程已改变，封面未应用。请重新捕获当前节目帧。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The Project changed after this capture. Confirming will be "
            "refused; capture the current Program frame again.",
        ) == "本次捕获后工程已改变，确认将被拒绝；请重新捕获当前节目帧。"
    finally:
        owner.close()


def test_zh_cn_timeline_volume_and_transition_candidate_strings(
    qt_application: object,
) -> None:
    """The new Timeline overlay/volume strings keep the one catalogue path."""

    from PySide6.QtCore import QCoreApplication

    sources = (
        (
            "timeline_leaf",
            "In",
            "入点",
        ),
        (
            "timeline_leaf",
            "Out",
            "出点",
        ),
        (
            "_AudioMixPanel",
            "The Clip volume could not be applied. Check the track lock and "
            "the project revision.",
            "无法应用片段音量。请检查轨道锁定及工程修订状态。",
        ),
    )
    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        for context, source, _translation in sources:
            assert QCoreApplication.translate(context, source) == source
    finally:
        fallback.close()

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert owner._translator is not None
        for context, source, translation in sources:
            assert QCoreApplication.translate(context, source) == translation
    finally:
        owner.close()


def test_zh_cn_new_project_and_welcome_recent_strings_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_WelcomePage", "Create a new project or open an existing one"
        ) == "创建新工程或打开已有工程"
        assert (
            QCoreApplication.translate("_WelcomePage", "New Project") == "新建工程"
        )
        assert (
            QCoreApplication.translate("_WelcomePage", "Open Project") == "打开工程"
        )
        assert QCoreApplication.translate(
            "_WelcomeRecentSection", "Recent projects"
        ) == "最近工程"
        assert QCoreApplication.translate(
            "_WelcomeRecentSection", "Remove from list"
        ) == "从列表移除"
        assert QCoreApplication.translate(
            "_NewProjectDialog", "Landscape (1920 × 1080)"
        ) == "横屏（1920 × 1080）"
        assert (
            QCoreApplication.translate("_NewProjectDialog", "Portrait (1080 × 1920)")
            == "竖屏（1080 × 1920）"
        )
        assert (
            QCoreApplication.translate("_NewProjectDialog", "Advanced exact settings")
            == "高级精确设置"
        )
        assert QCoreApplication.translate("_NewProjectDialog", "Create") == "创建"
        assert QCoreApplication.translate(
            "WorkspaceWindow", "Recent projects (%1):"
        ) == "最近工程（%1）："
        assert QCoreApplication.translate(
            "WorkspaceWindow", "%1 (missing) · %2"
        ) == "%1（缺失）· %2"
        assert (
            QCoreApplication.translate("_NewProjectDialog", "New Project")
            == "新建工程"
        )
        assert QCoreApplication.translate(
            "_NewProjectDialog",
            "The project name must be more than the .movix extension.",
        ) == "工程名称不能只有 .movix 扩展名。"
        # The shell constructs the dialog through this exact class attribute, so
        # this is the window title a user actually sees.
        from movix.ui.qt import product_shell

        dialog = product_shell._NewProjectDialog()
        assert dialog.windowTitle() == "新建工程"
        assert dialog.create_button.text() == "创建"
        assert dialog.aspect_group.title() == "画布"
        assert dialog.feedback.text() == "请输入工程名称。"
        dialog.name.setText(".movix")
        assert dialog.feedback.text() == "工程名称不能只有 .movix 扩展名。"
        dialog.name.setText("my-film")
        assert dialog.windowTitle() == "新建工程"
        dialog.deleteLater()
    finally:
        owner.close()

def test_zh_cn_delivery_panel_strings_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        context = "ExportPanel"
        assert QCoreApplication.translate(
            context, "Local review / share"
        ) == "本地审阅 / 分享"
        assert QCoreApplication.translate(
            context, "Full Sequence"
        ) == "全部 Sequence"
        assert QCoreApplication.translate(
            context, "Sequence In/Out"
        ) == "Sequence 入点/出点"
        assert QCoreApplication.translate(
            context, "Partially succeeded"
        ) == "部分成功"
        assert QCoreApplication.translate(
            context, "Add to queue"
        ) == "加入队列"
        assert QCoreApplication.translate(
            context, "Quick Export"
        ) == "快速导出"
        assert QCoreApplication.translate(
            context, "Current session queue"
        ) == "当前会话队列"
        assert QCoreApplication.translate(
            context, "Save report…"
        ) == "保存报告…"
        assert QCoreApplication.translate(
            context, "Deliver failed outputs…"
        ) == "交付失败项…"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "%1 queued delivery task(s) will be discarded when Movix "
            "exits; no output is created.",
        ).startswith("Movix 退出时")
    finally:
        owner.close()

    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert fallback._translator is None
        assert (
            QCoreApplication.translate("ExportPanel", "Partially succeeded")
            == "Partially succeeded"
        )
    finally:
        fallback.close()


def test_media_organization_and_import_feedback_use_runtime_catalogue(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QToolButton

    from movix.ui.qt._workspace_media_panel import _WorkspaceMediaPanel

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    panel = _WorkspaceMediaPanel(QAction("Import"), None)
    try:
        button = panel.findChild(QToolButton, "movix-media-panel-list-mode")
        assert button.text() == "列表视图"
        locate = panel.findChild(QToolButton, "movix-media-panel-locate-import")
        assert locate.text() == "定位本次导入素材"
        # The retry entry of the proxy menu is a real translated action, and the
        # failed row points the user at it instead of leaving them stuck.
        retry = panel.findChild(QAction, "movix-media-panel-proxy-retry")
        assert retry is not None
        assert retry.text() == "重试生成代理"
        assert retry.toolTip().startswith("代理生成失败后")
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel",
            "Retry from the proxy menu to generate it again",
        ) == "可从代理菜单重试生成"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Proxy generation was retried by the user"
        ) == "用户已重试生成代理"
        assert QCoreApplication.translate(
            "MediaImportReviewDialog",
            "Imported {added}; reused {reused}; excluded {excluded}.",
        ) == "已导入 {added} 项；复用 {reused} 项；排除 {excluded} 项。"
        assert QCoreApplication.translate(
            "MediaImportReviewDialog",
            "Checking selected media… {done}/{total} file(s) checked; "
            "{ready} ready.",
        ).startswith("正在检查所选媒体")
    finally:
        panel.close()
        panel.deleteLater()
        owner.close()


def test_zh_cn_task_layouts_failure_attention_and_export_canvas_labels(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        for source, expected in (
            ("Editing", "剪辑"),
            ("Color", "调色"),
            ("Audio", "音频"),
            ("Delivery", "交付"),
            ("Restore Default Layout", "恢复默认布局"),
            ("Workspace layout: {layout}", "工作区布局：{layout}"),
            (
                "Save failed - unsaved changes remain",
                "保存失败 - 仍有未保存的更改",
            ),
        ):
            assert QCoreApplication.translate(
                "WorkspaceWindow", source
            ) == expected
        assert QCoreApplication.translate(
            "ExportPanel",
            "Frozen task: {width}×{height} @ {numerator}/{denominator}",
        ) == "冻结任务：{width}×{height} @ {numerator}/{denominator}"
        assert QCoreApplication.translate(
            "ExportPanel", "Current project: {canvas}"
        ) == "当前工程：{canvas}"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Audition"
        ) == "试听"
    finally:
        owner.close()


def test_zh_cn_track_add_entries_use_runtime_catalogue(
    qt_application: object,
) -> None:
    """``TE-REQ-016``: both Track Add entries are real, translated commands."""

    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    fixture = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "fixtures"
        / "media"
        / "linked_av_project.movix.json"
    )
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    window = WorkspaceWindow()
    try:
        assert window.open_project(fixture) is not None
        window.show()
        qt_application.processEvents()
        actions = window._actions
        assert actions["add_video_track"].text() == "添加视频轨道"
        assert actions["add_audio_track"].text() == "添加音频轨道"
        # The entries are reachable from the Product > Edit menu and reuse the
        # one Track Add command owner instead of a second Track route.
        menu_texts = {
            str(action.text())
            for action in window._window_chrome.edit_menu.actions()
        }
        assert "添加视频轨道" in menu_texts
        assert "添加音频轨道" in menu_texts
        for key in ("add_video_track", "add_audio_track"):
            assert (
                window._action_commands[key] is CommandId.EDIT_ADD_TRACK
            )
            assert actions[key].property("movixCommandId") == (
                CommandId.EDIT_ADD_TRACK.value
            )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
        owner.close()


def test_composed_stage_badge_keeps_the_picture_nature_in_zh(
    qt_application: object,
) -> None:
    """The one badge composition translates each part from the same catalogue.

    A picture nature (temporary picture / seeking exact frame) and an orthogonal
    provisional-verification notice are published as one text by
    ``ReferencePreviewPanel._set_stage_status``; both parts come from the shared
    zh_CN catalogue and neither is invented at the call site.
    """

    from movix.ui.qt import ReferencePreviewPanel

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        panel = ReferencePreviewPanel()
        panel._set_stage_status(
            "temporary",
            "Temporary picture",
            "Verifying media",
        )
        assert panel._preview_status_label.text() == (
            "临时画面 / 正在完整校验素材"
        )
        assert (
            panel._preview_status_label.property("movixPreviewState")
            == "temporary"
        )
        panel._set_stage_status("seeking", "Seeking exact frame")
        assert panel._preview_status_label.text() == "正在定位精确画面"
        assert (
            panel._preview_status_label.property("movixPreviewState")
            == "seeking"
        )
        panel.close()
    finally:
        owner.close()


def test_direct_edit_summary_and_admission_strings_use_zh_catalogue(
    qt_application: object,
) -> None:
    """Every Direct-edit summary phrase comes from the one Qt translator."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        panel = "_WorkspaceAssistantPanel"
        assert QCoreApplication.translate(panel, "Clip {clips}") == (
            "片段 {clips}"
        )
        assert QCoreApplication.translate(
            panel, 'from Track "{source}" to Track "{target}"'
        ) == "从轨道“{source}”到轨道“{target}”"
        assert QCoreApplication.translate(
            panel, 'on Track "{track}"'
        ) == "位于轨道“{track}”"
        assert QCoreApplication.translate(
            panel, "Tracks this message may change: {tracks}"
        ) == "这条消息可修改的轨道：{tracks}"
        assert QCoreApplication.translate(panel, "start at {time} s") == (
            "起点 {time} 秒"
        )
        assert QCoreApplication.translate(
            panel,
            "cross dissolve of {frames} frames between {left} and {right}",
        ) == "{frames} 帧交叉溶解，位于 {left} 与 {right} 之间"
        assert QCoreApplication.translate(panel, 'rename to "{name}"') == (
            "重命名为“{name}”"
        )
        assert QCoreApplication.translate(
            panel, 'apply the library LUT "{name}" at intensity {value}'
        ) == "以强度 {value} 应用库 LUT“{name}”"

        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "Verifying transition media and exact handle frames…",
        ) == "正在验证转场媒体与精确余量取帧…"
        error = (
            "This edit adds a transition that current media cannot prove. "
            "Nothing was written. Check that both Clips still see their "
            "media, or shorten the transition and send the message again."
        )
        assert QCoreApplication.translate("_AssistantAiSession", error) == (
            "这次编辑新增的转场无法用当前媒体证明。没有写入任何内容。"
            "请检查两个片段是否仍能读取其媒体，或缩短转场后重新发送。"
        )
    finally:
        owner.close()

    fallback = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "Clip {clips}"
        ) == "Clip {clips}"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "Verifying transition media and exact handle frames…",
        ) == "Verifying transition media and exact handle frames…"
    finally:
        fallback.close()
