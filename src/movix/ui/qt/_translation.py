"""Private application-owned Qt translation lifecycle."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale, QTranslator


class _QtTranslationOwner:
    """Load the one startup-selected Qt catalogue for the application."""

    _TARGET_LOCALE = "zh_CN"
    _CATALOGUE_PATH = (
        Path(__file__).resolve().parent
        / "resources"
        / "translations"
        / "movix_zh_CN.qm"
    )

    __slots__ = ("_application", "_translator")

    def __init__(
        self,
        *,
        application: QCoreApplication,
        _locale_name: str | None = None,
        _catalogue_path: Path | None = None,
    ) -> None:
        self._application = application
        self._translator: QTranslator | None = None
        locale_name = (
            QLocale.system().name()
            if _locale_name is None
            else _locale_name
        )
        if locale_name != self._TARGET_LOCALE:
            return

        path = (
            self._CATALOGUE_PATH
            if _catalogue_path is None
            else _catalogue_path
        )
        self._try_install(path)

    def _try_install(self, catalogue_path: Path) -> None:
        translator: QTranslator | None = None
        try:
            translator = QTranslator(self._application)
            if not catalogue_path.is_file():
                self._dispose_translator(translator)
                return
            if not translator.load(str(catalogue_path)) or translator.isEmpty():
                self._dispose_translator(translator)
                return
            if not self._application.installTranslator(translator):
                self._dispose_translator(translator)
                return
        except Exception:
            if translator is not None:
                self._dispose_translator(translator)
            return
        self._translator = translator

    @staticmethod
    def _dispose_translator(translator: QTranslator) -> None:
        try:
            translator.deleteLater()
        except Exception:
            return

    def close(self) -> None:
        """Remove the installed catalogue during application shutdown."""

        translator = self._translator
        if translator is None:
            return
        self._translator = None
        try:
            try:
                self._application.removeTranslator(translator)
            except Exception:
                pass
        finally:
            self._dispose_translator(translator)
