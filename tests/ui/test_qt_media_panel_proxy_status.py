"""Media Panel status for paused verification and runtime proxy states.

The row states are pure projections of one read-only combination: the
persistent ``MediaValidationRecord``, the process-wide background-decode pause,
Preview availability and the proxy scheduler status. They never write the
Project, history, dirty or revision.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.app.proxy_generation import ProxyWorkState, ProxyWorkStatus
from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    MediaValidationRecord,
    MediaValidationFailure,
    MediaValidationState,
    StreamKind,
    Time,
    VideoStream,
)
from movix.media import (
    AssetObservedMedia,
    AssetUnresolvedMedia,
    MediaLocationObservation,
    MediaObservationOutcome,
    MediaObservationReason,
    MediaUriKind,
)
from movix.ui.qt._workspace_media_panel import (
    _projection_for_asset,
    _status_for_asset,
)
from movix.ui.qt.media_validation_status import (
    MediaValidationStatus,
    media_validation_status,
    provisional_preview_status,
)
from tests.core.support import local_media_target
from tests.preflight.expected_media_support import expected_media_baseline


def _asset(
    asset_id: str,
    media_path: Path,
    *,
    pending: bool,
    failed: bool = False,
):
    from movix.core import Asset

    return Asset(
        id=asset_id,
        name=asset_id,
        semantic_media_target=local_media_target(media_path),
        expected_media_baseline=expected_media_baseline(),
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds(1),
                # A provisional Asset must not claim cadence: the quick index
                # keeps cadence unknown until the full scan publishes it.
                frame_rate=None if pending else FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        validation=(
            MediaValidationRecord.failed(
                MediaValidationFailure.MEDIA_PROBE_FAILED
            )
            if failed
            else MediaValidationRecord(
                state=(
                    MediaValidationState.FULL_SCAN_PENDING
                    if pending
                    else MediaValidationState.FULL_SCAN_READY
                )
            )
        ),
    )


def _observed(asset) -> AssetObservedMedia:
    target = asset.semantic_media_target
    return AssetObservedMedia(
        asset.id,
        MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        expected_media_baseline(),
    )


def _media(tmp_path: Path) -> Path:
    path = tmp_path / "pending.mov"
    path.write_bytes(b"media")
    return path


def _paused(asset) -> MediaValidationStatus:
    return media_validation_status(
        asset.validation,
        preview_available=True,
        background_decode_paused=True,
    )


def test_combination_requires_pending_preview_and_pause() -> None:
    pending = MediaValidationStatus(
        MediaValidationState.FULL_SCAN_PENDING,
        True,
        True,
        None,
    )
    assert pending.verification_paused is True
    assert pending.verification_running is False

    running = MediaValidationStatus(
        MediaValidationState.FULL_SCAN_PENDING,
        False,
        True,
        None,
    )
    assert running.verification_paused is False
    assert running.verification_running is True

    unavailable = MediaValidationStatus(
        MediaValidationState.FULL_SCAN_PENDING,
        True,
        False,
        None,
    )
    assert unavailable.verification_paused is False

    for state in (
        MediaValidationState.FULL_SCAN_READY,
        MediaValidationState.FULL_SCAN_FAILED,
    ):
        settled = MediaValidationStatus(state, True, True, None)
        assert settled.verification_paused is False
        assert settled.verification_running is False


def test_explicit_pause_is_used_instead_of_the_live_gate(
    tmp_path: Path,
) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=True)
    paused = media_validation_status(
        asset.validation,
        preview_available=True,
        background_decode_paused=True,
    )
    running = media_validation_status(
        asset.validation,
        preview_available=True,
        background_decode_paused=False,
    )
    assert paused.background_decode_paused is True
    assert running.background_decode_paused is False
    # The provisional Program Monitor derives the same combination from its
    # accepted delivery instead of re-reading Project assets.
    stage = provisional_preview_status(
        provisional=True,
        background_decode_paused=True,
    )
    assert stage.verification_paused is True


def test_pending_verification_states_its_pause(tmp_path: Path) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=True)
    observation = _observed(asset)
    token, text, tooltip = _status_for_asset(
        asset,
        observation=observation,
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=_paused(asset),
    )
    assert token == "verifying_paused"
    assert text == "Preview available \u00b7 background verification paused"
    assert tooltip == (
        "Full verification continues after playback or scrubbing stops"
    )
    token, text, _tooltip = _status_for_asset(
        asset,
        observation=observation,
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=media_validation_status(
            asset.validation,
            preview_available=True,
            background_decode_paused=False,
        ),
    )
    assert token == "verifying"
    assert text == "Verifying media"


def test_pause_does_not_hide_a_real_media_failure(tmp_path: Path) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=True)
    observation = _observed(asset)
    failed = AssetUnresolvedMedia(
        asset.id,
        observation.location,
        MediaObservationOutcome.FAILED,
        MediaObservationReason.MEDIA_OPEN_FAILED,
    )
    token, _text, _tooltip = _status_for_asset(
        asset,
        observation=failed,
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=_paused(asset),
    )
    assert token == "decode_failure"


def test_ready_record_never_projects_a_pause(tmp_path: Path) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=False)
    token, text, _tooltip = _status_for_asset(
        asset,
        observation=_observed(asset),
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=_paused(asset),
    )
    assert token == "match"
    assert text == "Match"


def test_failed_record_keeps_its_failure_while_paused(tmp_path: Path) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=True, failed=True)
    token, text, _tooltip = _status_for_asset(
        asset,
        observation=_observed(asset),
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=_paused(asset),
    )
    assert token == "media_validation_failed"
    assert text == "Media verification failed"


@pytest.mark.parametrize(
    ("state", "token", "text"),
    [
        (ProxyWorkState.QUEUED, "proxy_queued", "Proxy media queued"),
        (
            ProxyWorkState.GENERATING,
            "proxy_generating",
            "Generating proxy media",
        ),
        (ProxyWorkState.READY, "proxy_ready", "Proxy media ready"),
        (
            ProxyWorkState.FAILED,
            "proxy_failed",
            "Proxy generation failed, using original media",
        ),
    ],
)
def test_proxy_states_are_projected_for_a_verified_asset(
    tmp_path: Path,
    state: ProxyWorkState,
    token: str,
    text: str,
) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=False)
    resolved_token, resolved_text, _tooltip = _status_for_asset(
        asset,
        observation=_observed(asset),
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=media_validation_status(
            asset.validation,
            preview_available=True,
            proxy_state=state,
        ),
    )
    assert resolved_token == token
    assert resolved_text == text


def test_ready_proxy_copy_never_claims_the_current_decode_source(
    tmp_path: Path,
) -> None:
    """Scheduler READY is availability, not the resolver's per-frame choice."""

    asset = _asset("asset-1", _media(tmp_path), pending=False)
    token, text, tooltip = _status_for_asset(
        asset,
        observation=_observed(asset),
        failure=None,
        cancelled=False,
        checking=False,
        validation_status=media_validation_status(
            asset.validation,
            preview_available=True,
            proxy_state=ProxyWorkState.READY,
        ),
    )
    assert token == "proxy_ready"
    assert text == "Proxy media ready"
    assert "available for Preview" in tooltip
    assert "Export always reads the original media" in tooltip
    assert "Preview uses proxy media" not in text
    assert "Preview uses proxy media" not in tooltip


def test_a_cancelled_or_unnecessary_proxy_keeps_the_media_status(
    tmp_path: Path,
) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=False)
    for state in (ProxyWorkState.CANCELLED, ProxyWorkState.NOT_PROXIED):
        token, text, _tooltip = _status_for_asset(
            asset,
            observation=_observed(asset),
            failure=None,
            cancelled=False,
            checking=False,
            validation_status=media_validation_status(
                asset.validation,
                preview_available=True,
                proxy_state=state,
            ),
        )
        assert token == "match"
        assert text == "Match"


def test_projection_carries_the_runtime_status_without_project_writes(
    tmp_path: Path,
) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=True)
    before = asset
    projection = _projection_for_asset(
        asset,
        observation=_observed(asset),
        checking=False,
        validation_status=_paused(asset),
    )
    assert projection.status_token == "verifying_paused"
    assert projection.asset_id == asset.id
    # The Asset value itself is unchanged: status projection is read-only.
    assert asset == before


def test_scheduler_status_projects_without_becoming_a_project_fact(
    tmp_path: Path,
) -> None:
    asset = _asset("asset-1", _media(tmp_path), pending=True)
    before = asset
    projection = _projection_for_asset(
        asset,
        observation=_observed(asset),
        checking=False,
        validation_status=media_validation_status(
            asset.validation,
            preview_available=True,
            background_decode_paused=True,
            proxy_state=ProxyWorkState.GENERATING,
        ),
    )
    # A pending verification keeps its own meaning: a queued proxy never
    # replaces the evidence-level copy.
    assert projection.status_token == "verifying_paused"
    assert asset == before
