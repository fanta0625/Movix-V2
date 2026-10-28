"""Sequence cover-frame commands bind a candidate to its capture identity.

EDL-UC-001: a cover image is published from one accepted Program frame and must
be committed only with the identity it was captured with. A Project edit between
capture and confirmation is a structured stale-candidate rejection with a
zero-transaction outcome - the current Project digest is never re-minted onto
the older picture.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from movix.app import (
    AddTrackCommandPayload,
    CommandId,
    CommandResultStatus,
    NewWorkspaceProjectRequest,
    SetSequenceCoverFrameCommandPayload,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TrackKind,
    create_cover_content_digest,
)
from movix.app.workspace import Workspace


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _create(router: WorkspaceCommandRouter, target: Path, name: str):
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"{name}-dialog",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    return router.continue_pending(
        continuation=initial.continuation,
        payload=NewWorkspaceProjectRequest(
            name,
            f"{name} Sequence",
            f"{name} Timeline",
            target.resolve(),
            False,
            _settings(),
            initial.origin.captured_workspace_revision,
        ),
    )


def _session(workspace: Workspace, target: WorkspaceCommandTarget):
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _dispatch(router, command_id, payload, *, name: str):
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            name,
            command_id,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )


def _capture_payload(session):
    """Build the payload the Workspace would send for one accepted frame."""

    observation = session.observe()
    project = observation.project
    return SetSequenceCoverFrameCommandPayload(
        Time.zero(),
        "a" * 64,
        1_920,
        1_080,
        create_cover_content_digest(project),
        observation.editing.version.project_revision,
    )


def _edit_program(router) -> None:
    """One real product edit that changes the program content digest."""

    result = _dispatch(
        router,
        CommandId.EDIT_ADD_TRACK,
        AddTrackCommandPayload(TrackKind.MEDIA, "V1"),
        name="add-media-track",
    )
    assert result.status is CommandResultStatus.EXECUTED


def test_current_candidate_commits_the_captured_identity(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "cover.movix", "Cover")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    session = _session(workspace, target)
    payload = _capture_payload(session)
    before = session.observe()

    result = _dispatch(
        router,
        CommandId.EDIT_SET_SEQUENCE_COVER,
        payload,
        name="set-cover",
    )
    assert result.status is CommandResultStatus.EXECUTED
    after = session.observe()
    cover = after.project.sequence.cover_frame
    assert cover is not None
    assert cover.content_digest == payload.content_digest
    assert cover.image_sha256 == payload.image_sha256
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )


def test_stale_candidate_is_rejected_with_no_transaction(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "stale.movix", "Stale")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    session = _session(workspace, target)
    # Capture, then edit the program content before confirming.
    payload = _capture_payload(session)
    _edit_program(router)
    before = session.observe()

    result = _dispatch(
        router,
        CommandId.EDIT_SET_SEQUENCE_COVER,
        payload,
        name="stale-cover",
    )
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert dict(result.command_rejection.details)["reason"] == (
        "cover_candidate_stale"
    )
    after = session.observe()
    assert after.project.sequence.cover_frame is None
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count
    )
    assert after.editing.version == before.editing.version
    assert after.state.is_dirty == before.state.is_dirty


def test_a_matching_revision_with_a_stale_digest_is_rejected(
    tmp_path: Path,
) -> None:
    """The digest is part of the candidate identity, not a derived value.

    Even if a caller claims the current revision, a digest that no longer
    describes this Project must not be re-minted into a "fresh" cover.
    """

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "digest.movix", "Digest")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    session = _session(workspace, target)
    stale_digest = create_cover_content_digest(session.observe().project)
    _edit_program(router)
    observation = session.observe()
    payload = SetSequenceCoverFrameCommandPayload(
        Time.zero(),
        "b" * 64,
        1_920,
        1_080,
        stale_digest,
        observation.editing.version.project_revision,
    )
    before = observation

    result = _dispatch(
        router,
        CommandId.EDIT_SET_SEQUENCE_COVER,
        payload,
        name="stale-digest-cover",
    )
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert dict(result.command_rejection.details)["reason"] == (
        "cover_candidate_stale"
    )
    after = session.observe()
    assert after.project.sequence.cover_frame is None
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count
    )


def test_recaptured_candidate_after_the_edit_commits_once(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create(router, tmp_path / "recapture.movix", "Recapture")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    session = _session(workspace, target)
    stale = _capture_payload(session)
    _edit_program(router)
    assert _dispatch(
        router,
        CommandId.EDIT_SET_SEQUENCE_COVER,
        stale,
        name="stale-again",
    ).status is CommandResultStatus.REJECTED
    before = session.observe()

    fresh = _capture_payload(session)
    result = _dispatch(
        router,
        CommandId.EDIT_SET_SEQUENCE_COVER,
        fresh,
        name="fresh-cover",
    )
    assert result.status is CommandResultStatus.EXECUTED
    after = session.observe()
    cover = after.project.sequence.cover_frame
    assert cover is not None and cover.content_digest == fresh.content_digest
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
