"""FC-10 UI text consistency: catalogue reachability and real widget copy.

The catalogue is only a source of translations; a widget sees Chinese text only
when the source string is registered under the exact Qt context the widget
passes to ``tr``. These tests therefore check the (context, source) pairs the
product can actually request, and then confirm the result on real widgets
instead of asserting that a translation entry merely exists somewhere.
"""

from __future__ import annotations

import ast
import importlib.util
from fractions import Fraction
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_QT_SOURCE_ROOT = _REPO_ROOT / "src" / "movix" / "ui" / "qt"
_CATALOGUE_SOURCE = _REPO_ROOT / "i18n" / "movix_zh_CN.ts"


def _translation_module():
    return importlib.import_module("movix.ui.qt._translation")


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


def _catalogue_pairs() -> dict[str, set[str]]:
    """Every (context, source) pair the zh_CN catalogue can resolve."""

    tree = ElementTree.parse(_CATALOGUE_SOURCE)
    pairs: dict[str, set[str]] = {}
    for context in tree.getroot().findall("context"):
        name = context.findtext("name") or ""
        bucket = pairs.setdefault(name, set())
        for message in context.findall("message"):
            bucket.add(message.findtext("source") or "")
    return pairs


def _helper_contexts(tree: ast.Module) -> dict[str, str]:
    """Map a module-level translate helper to the Qt context it passes."""

    found: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Call):
                continue
            func = inner.func
            name = getattr(func, "attr", None) or getattr(func, "id", "")
            if name != "translate" or len(inner.args) < 2:
                continue
            context = inner.args[0]
            if isinstance(context, ast.Constant) and isinstance(
                context.value, str
            ):
                found[node.name] = context.value
                break
    return found


def _translate_literals(path: Path) -> list[tuple[str, str]]:
    """Every literal (context, source) pair one module can request."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    helpers = _helper_contexts(tree)
    entries: list[tuple[str, str]] = []
    classes: list[str] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
            for child in ast.iter_child_nodes(node):
                visit(child)
            classes.pop()
            return
        if isinstance(node, ast.Call):
            context: str | None = None
            index = 0
            func = node.func
            if isinstance(func, ast.Attribute):
                if func.attr == "tr" and isinstance(func.value, ast.Name):
                    target = func.value.id
                    if target == "self":
                        context = classes[-1] if classes else None
                    elif target[:1].isupper():
                        context = target
                elif func.attr == "translate" and len(node.args) >= 2:
                    value = node.args[0]
                    if isinstance(value, ast.Constant) and isinstance(
                        value.value, str
                    ):
                        context = value.value
                        index = 1
            elif isinstance(func, ast.Name):
                if func.id == "QT_TRANSLATE_NOOP" and len(node.args) >= 2:
                    value = node.args[0]
                    if isinstance(value, ast.Constant) and isinstance(
                        value.value, str
                    ):
                        context = value.value
                        index = 1
                elif func.id in {"tr", "qsTr"}:
                    context = classes[-1] if classes else None
                elif func.id in helpers:
                    context = helpers[func.id]
            if context is not None and len(node.args) > index:
                literal = node.args[index]
                if isinstance(literal, ast.Constant) and isinstance(
                    literal.value, str
                ):
                    entries.append((context, literal.value))
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return entries


def test_every_widget_translate_literal_resolves_in_its_runtime_context() -> None:
    """A source string only translates under the context the widget passes."""

    known = _catalogue_pairs()
    seen: set[tuple[str, str]] = set()
    unresolved: list[str] = []
    for path in sorted(_QT_SOURCE_ROOT.rglob("*.py")):
        for context, source in _translate_literals(path):
            seen.add((context, source))
            if source in known.get(context, set()):
                continue
            unresolved.append(
                f"{path.relative_to(_REPO_ROOT)} requests {source!r} in "
                f"context {context!r}"
            )
    assert unresolved == []
    # The scan itself must keep observing strings the product shows.
    assert ("WorkspaceWindow", "Split at &Playhead") in seen
    assert ("ExportPanel", "Save report…") in seen
    assert ("_WorkspaceExitDialog", "Continue Exit") in seen
    assert ("_DiagnosticsDialog", "Open Log Folder") in seen
    assert ("_ProgramSettingsPanel", "Width (px)") in seen


def test_export_failure_vocabulary_is_translated(qt_application: object) -> None:
    """Delivery and Export failures reach the panel through one vocabulary."""

    from movix.export.delivery import BUILTIN_DELIVERY_PRESETS
    from movix.ui.qt import _workspace_export

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        sources = set()
        for table in (
            _workspace_export._EXPORT_STABLE_MESSAGES,
            _workspace_export._EXPORT_BACKEND_STABLE_MESSAGES,
            _workspace_export._DELIVERY_STABLE_MESSAGES,
        ):
            sources.update(table.values())
        sources.add(_workspace_export._EXPORT_ADMISSION_FALLBACK_MESSAGE)
        sources.add("Delivery blocked: choose a delivery target file first.")
        sources.update(preset.summary for preset in BUILTIN_DELIVERY_PRESETS)
        untranslated = [
            source
            for source in sorted(sources)
            if _workspace_export._translate(source) == source
        ]
        assert untranslated == []
    finally:
        owner.close()


def test_media_bin_dialogs_show_runtime_chinese_copy(qt_application: object) -> None:
    from PySide6.QtCore import QCoreApplication

    from movix.ui.qt._media_bin_dialogs import MediaBinNameDialog

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        dialog = MediaBinNameDialog(title="New bin", heading="Name it")
        try:
            assert dialog._name_edit.accessibleName() == "素材箱名称"
            assert dialog._cancel.text() == "取消"
            assert dialog._accept_button.text() == "保存"
            dialog.show_error(
                dialog.tr("Enter a name for the media bin.")
            )
            assert dialog._error.text() == "请输入素材箱名称。"
        finally:
            dialog.close()
            dialog.deleteLater()
        assert QCoreApplication.translate(
            "MediaAssetInfoDialog", "Clear Overrides"
        ) == "清除覆盖"
        assert QCoreApplication.translate(
            "MediaBinDeletionDialog", "Move Contents Up and Delete"
        ) == "上移内容并删除"
    finally:
        owner.close()


def test_exit_dialog_shows_runtime_chinese_copy(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.app import (
        ExitAggregateDecision,
        ExitTabDecision,
        ExitTabObservation,
    )
    from movix.ui.qt._workspace_exit_dialog import _WorkspaceExitDialog

    decision = ExitAggregateDecision(
        "decision-exit",
        "operation-exit",
        "workspace-exit",
        (
            ExitTabObservation(
                "tab-a",
                "session-a",
                1,
                2,
                "runtime-a",
                3,
                4,
                "A",
                (tmp_path / "a.movix").resolve(),
                True,
                "a" * 64,
                False,
                (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
                None,
                (),
            ),
        ),
    )
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        dialog = _WorkspaceExitDialog(decision)
        try:
            assert dialog.windowTitle() == "退出 Movix"
            assert dialog._continue_button.text() == "继续退出"
            assert dialog._return_button.text() == "返回编辑"
            header = dialog.summary_tree.headerItem()
            assert header.text(0) == "工程"
            assert header.text(1) == "状态 / 影响"
            assert header.text(2) == "路径"
            assert header.text(3) == "操作"
            item = dialog.summary_tree.topLevelItem(0)
            assert item.text(1) == "有未保存更改"
            combo = dialog._tab_actions["tab-a"]
            assert combo.itemText(0) == "保存"
            assert combo.itemText(1) == "放弃更改"
        finally:
            dialog.close()
            dialog.deleteLater()
    finally:
        owner.close()


def test_program_settings_panel_shows_runtime_chinese_copy(
    qt_application: object,
) -> None:
    from PySide6.QtWidgets import QFormLayout

    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt._workspace_program_settings import _ProgramSettingsPanel

    settings = ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(1920, 1080, Fraction(1, 1)),
    )
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        panel = _ProgramSettingsPanel(
            settings,
            1,
            apply_callback=lambda owned: None,
            reset_callback=lambda owned: None,
        )
        try:
            assert panel.apply_button.text() == "应用"
            assert panel.reset_button.text() == "重置"
            form = panel.fields.layout()
            labels = [
                form.itemAt(row, QFormLayout.ItemRole.LabelRole).widget().text()
                for row in range(form.rowCount())
            ]
            assert labels == [
                "宽度（像素）",
                "高度（像素）",
                "像素宽高比分子",
                "像素宽高比分母",
                "帧率分子",
                "帧率分母",
            ]
            panel.fields.width.setText("abc")
            with pytest.raises(ValueError) as caught:
                panel.fields.parse()
            assert str(caught.value) == "宽度：请输入大于零的整数。"
        finally:
            panel.close()
            panel.deleteLater()
    finally:
        owner.close()


def test_diagnostics_dialog_shows_runtime_chinese_copy(
    qt_application: object,
) -> None:
    from movix.ui.qt._diagnostics_dialog import _DiagnosticsDialog

    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        dialog = _DiagnosticsDialog(None, None)
        try:
            assert dialog.windowTitle() == "诊断"
            assert dialog._copy_button.text() == "复制摘要"
            assert dialog._open_folder_button.text() == "打开日志文件夹"
            assert dialog._details_button.text() == "详情"
            assert dialog._retry_button.text() == "重试"
            assert not dialog._retry_button.isHidden()
            assert "诊断快照不可用" in dialog._status_label.text()
            assert dialog._status_label.property("movixFailure") is True
        finally:
            dialog.close()
            dialog.deleteLater()
    finally:
        owner.close()


def test_translation_fallback_keeps_the_english_source(
    qt_application: object,
) -> None:
    """Without the zh_CN catalogue every surface falls back to its source."""

    from PySide6.QtCore import QCoreApplication

    owner = _make_owner(qt_application, "en_US", _catalogue_path())
    try:
        assert QCoreApplication.translate(
            "_WorkspaceExitDialog", "Continue Exit"
        ) == "Continue Exit"
        assert QCoreApplication.translate(
            "_DiagnosticsDialog", "Open Log Folder"
        ) == "Open Log Folder"
        assert QCoreApplication.translate(
            "_ProgramSettingsPanel", "Apply"
        ) == "Apply"
    finally:
        owner.close()


def test_compiled_catalogue_matches_the_translation_source(
    qt_application: object,
) -> None:
    """The shipped .qm must be rebuilt from the current .ts, not left stale."""

    from PySide6.QtCore import QCoreApplication

    tree = ElementTree.parse(_CATALOGUE_SOURCE)
    expected: dict[tuple[str, str], str] = {}
    for context in tree.getroot().findall("context"):
        name = context.findtext("name") or ""
        for message in context.findall("message"):
            source = message.findtext("source") or ""
            translation = message.findtext("translation")
            if translation:
                expected[(name, source)] = translation
    owner = _make_owner(qt_application, "zh_CN", _catalogue_path())
    try:
        stale = [
            f"{context} :: {source!r}"
            for (context, source), translation in expected.items()
            if QCoreApplication.translate(context, source) != translation
        ]
    finally:
        owner.close()
    assert stale == []
