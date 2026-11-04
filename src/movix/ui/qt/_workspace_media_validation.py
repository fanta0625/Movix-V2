"""Private background media verification runtime for one Workspace tab.

Owner: ``movix.ui.qt`` (thin lifecycle only). The evidence decision and the
transaction are owned by :mod:`movix.app.media_validation` and the tab's single
``ProjectSession``; this module owns the per-tab subscription lifetime, the
worker-to-Qt-thread hand-off and the duplicate-work suppression that keeps one
physical verification per unchanged Asset.

Final production consumer: ``WorkspaceWindow`` per-tab runtime composition.
Deletion condition: removed together with the provisional media pipeline if a
future accepted Contract retires the background verification stage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

try:
    from PySide6.QtCore import QObject, Signal, Slot
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the media validation runtime."
        ) from error
    raise

from movix.app.media_validation import (
    MediaValidationDecisionCode,
    MediaValidationUpdate,
    MediaValidationWork,
    build_media_validation_work,
    evaluate_media_validation_delivery,
    media_validation_retry_work,
)
from movix.core import Project
from movix.media import (
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationDelivery,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationScope,
)


@dataclass(frozen=True, slots=True)
class _Verification:
    work: MediaValidationWork
    subscription: object

    @property
    def asset_id(self) -> str:
        return self.work.asset_id


class _WorkspaceMediaValidationRuntime(QObject):
    """Subscribe the exact FULL_SCAN work for every provisional Asset."""

    _delivered = Signal(str, object, object)

    def __init__(
        self,
        *,
        observation_owner: MediaObservationOwner,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        source_context_id: str,
        source_context_revision: int,
        project_provider: Callable[[], Project | None],
        commit: Callable[[MediaValidationUpdate], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._owner = observation_owner
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._source_context_id = source_context_id
        self._source_context_revision = source_context_revision
        self._project_provider = project_provider
        self._commit = commit
        self._verifications: dict[str, _Verification] = {}
        self._closed = False
        self._revision = 0
        self._delivered.connect(self._accept_delivery)

    @property
    def pending_asset_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._verifications))

    def refresh_project(
        self,
        project: Project,
        project_revision: int,
        *,
        source_context_id: str | None = None,
        source_context_revision: int | None = None,
    ) -> None:
        """Start verification for provisional Assets, keeping live work."""

        if self._closed or project is None:
            return
        if source_context_id is not None:
            self._source_context_id = source_context_id
        if source_context_revision is not None:
            self._source_context_revision = source_context_revision
        self._revision = max(0, project_revision)
        scope = self._scope(project, self._revision)
        desired = {
            item.asset_id: item
            for item in build_media_validation_work(project, scope)
        }
        for asset_id in tuple(self._verifications):
            if asset_id in desired:
                continue
            self._cancel(self._verifications.pop(asset_id))
        for asset_id, item in desired.items():
            current = self._verifications.get(asset_id)
            if current is not None and current.work.baseline == item.baseline:
                continue
            if current is not None:
                self._cancel(current)
                self._verifications.pop(asset_id, None)
            self._subscribe(item)

    def retry(self, project: Project, asset_id: str) -> bool:
        """Restart verification for one Asset (explicit Retry)."""

        if self._closed:
            return False
        scope = self._scope(project, self._revision)
        item = media_validation_retry_work(project, asset_id, scope)
        if item is None:
            return False
        current = self._verifications.pop(asset_id, None)
        if current is not None:
            self._cancel(current)
        self._subscribe(item)
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for verification in tuple(self._verifications.values()):
            self._cancel(verification)
        self._verifications.clear()
        self._commit = lambda update: None
        self._project_provider = lambda: None

    def _scope(
        self,
        project: Project,
        project_revision: int,
    ) -> MediaObservationScope:
        return MediaObservationScope(
            tab_id=self._tab_id,
            session_id=self._session_id,
            runtime_id=self._runtime_id,
            runtime_generation=self._runtime_generation,
            project_id=project.id,
            project_revision=project_revision,
            source_context_id=self._source_context_id,
            source_context_revision=self._source_context_revision,
        )

    def _subscribe(self, work: MediaValidationWork) -> None:
        try:
            subscription = self._owner.subscribe_batch(
                MediaObservationBatchRequest((work.request,)),
                lambda delivery, asset=work.asset_id: self._delivered.emit(
                    asset,
                    work,
                    delivery,
                ),
            )
        except Exception:
            return
        self._verifications[work.asset_id] = _Verification(work, subscription)

    def _cancel(self, verification: _Verification) -> None:
        try:
            self._owner.cancel_batch(verification.subscription)  # type: ignore[arg-type]
        except Exception:
            return

    @staticmethod
    def _single_member(delivery: object) -> MediaObservationDelivery | None:
        """The one member result of this runtime's single-Asset batch."""

        if isinstance(delivery, MediaObservationBatchDelivery):
            if delivery.lifecycle is MediaObservationLifecycle.PENDING:
                return None
            if len(delivery.members) != 1:
                return None
            return delivery.members[0]
        if isinstance(delivery, MediaObservationDelivery):
            if delivery.lifecycle is MediaObservationLifecycle.PENDING:
                return None
            return delivery
        return None

    @Slot(str, object, object)
    def _accept_delivery(
        self,
        asset_id: str,
        work: object,
        delivery: object,
    ) -> None:
        if self._closed or not isinstance(work, MediaValidationWork):
            return
        member = self._single_member(delivery)
        if member is None:
            return
        verification = self._verifications.get(asset_id)
        if verification is None or verification.work != work:
            return
        self._verifications.pop(asset_id, None)
        project = self._project_provider()
        if project is None:
            return
        decision = evaluate_media_validation_delivery(
            project,
            asset_id=asset_id,
            expected_baseline=work.baseline,
            delivery=member,
        )
        if decision.code is not MediaValidationDecisionCode.APPLY:
            return
        update = decision.update
        if update is None:
            return
        self._commit(update)


__all__ = ["_WorkspaceMediaValidationRuntime"]
