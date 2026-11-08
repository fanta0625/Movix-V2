"""Read-only combination of media evidence and runtime decode facts.

Two UI surfaces describe the same Asset evidence: the Media Panel row and the
Program Monitor stage badge. The persistent evidence level belongs to Core's
``MediaValidationRecord``; everything else is a runtime observation owned
elsewhere:

* ``background_decode_paused`` comes from the process-wide
  ``movix.media.BackgroundDecodePause`` gate;
* ``preview_available`` records that Preview can present this Asset from real
  on-demand frames without waiting for the full scan;
* ``proxy_state`` is the ``movix.app.ProxyGenerationScheduler`` status;
* ``proxy_mode`` is the session-only ``auto``/``force``/``off`` policy of the
  current label for that Asset, and ``proxy_trigger`` is the policy reason that
  asked for the proxy (a diagnostic, never a claim that Preview uses one).

This module only combines those facts into one immutable value. It stores
nothing, owns no signal and never writes Project, history, dirty, revision,
recovery, Asset, Stream, baseline or Export state.
"""

from __future__ import annotations

from dataclasses import dataclass

from movix.app.proxy_generation import ProxyWorkState
from movix.core import MediaValidationRecord, MediaValidationState
from movix.media import ProxyMode
from movix.media import background_decode_is_paused


@dataclass(frozen=True, slots=True)
class MediaValidationStatus:
    """One Asset's evidence level combined with its runtime decode facts."""

    validation_state: MediaValidationState
    background_decode_paused: bool
    preview_available: bool
    proxy_state: ProxyWorkState | None = None
    proxy_mode: ProxyMode = ProxyMode.AUTO
    proxy_trigger: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.validation_state, MediaValidationState):
            raise TypeError("validation_state must be a MediaValidationState")
        for name in ("background_decode_paused", "preview_available"):
            value = getattr(self, name)
            if not isinstance(value, bool):
                raise TypeError(f"{name} must be a bool")
        if self.proxy_state is not None and not isinstance(
            self.proxy_state, ProxyWorkState
        ):
            raise TypeError("proxy_state must be a ProxyWorkState or None")
        if not isinstance(self.proxy_mode, ProxyMode):
            raise TypeError("proxy_mode must be a ProxyMode")
        if self.proxy_trigger is not None and (
            not isinstance(self.proxy_trigger, str) or not self.proxy_trigger
        ):
            raise ValueError("proxy_trigger must be a non-empty string or None")

    @property
    def is_pending(self) -> bool:
        return self.validation_state is MediaValidationState.FULL_SCAN_PENDING

    @property
    def is_ready(self) -> bool:
        return self.validation_state is MediaValidationState.FULL_SCAN_READY

    @property
    def is_failed(self) -> bool:
        return self.validation_state is MediaValidationState.FULL_SCAN_FAILED

    @property
    def verification_paused(self) -> bool:
        """True while Preview is available and verification is parked.

        Only a pending verification can be parked. A ready or failed record
        keeps its own meaning: the pause must never hide real evidence.
        """

        return (
            self.is_pending
            and self.preview_available
            and self.background_decode_paused
        )

    @property
    def verification_running(self) -> bool:
        """True while a pending verification is still making progress."""

        return (
            self.is_pending
            and self.preview_available
            and not self.background_decode_paused
        )


def media_validation_status(
    validation: MediaValidationRecord,
    *,
    preview_available: bool,
    proxy_state: ProxyWorkState | None = None,
    background_decode_paused: bool | None = None,
    proxy_mode: ProxyMode = ProxyMode.AUTO,
    proxy_trigger: str | None = None,
) -> MediaValidationStatus:
    """Combine one persistent record with the live runtime observations.

    ``background_decode_paused`` may be passed explicitly by a caller that
    already projected the interaction; ``None`` reads the process-wide gate, so
    the Media Panel never inspects decode-budget internals itself.
    """

    if not isinstance(validation, MediaValidationRecord):
        raise TypeError("validation must be a MediaValidationRecord")
    if not isinstance(preview_available, bool):
        raise TypeError("preview_available must be a bool")
    if proxy_state is not None and not isinstance(proxy_state, ProxyWorkState):
        raise TypeError("proxy_state must be a ProxyWorkState or None")
    if background_decode_paused is None:
        paused = background_decode_is_paused()
    else:
        if not isinstance(background_decode_paused, bool):
            raise TypeError(
                "background_decode_paused must be a bool or None"
            )
        paused = background_decode_paused
    return MediaValidationStatus(
        validation.state,
        paused,
        preview_available,
        proxy_state,
        proxy_mode,
        proxy_trigger,
    )


def provisional_preview_status(
    *,
    provisional: bool,
    background_decode_paused: bool,
) -> MediaValidationStatus:
    """The Program Monitor's combination for its admitted Program.

    Preview knows the evidence level from its own accepted delivery: a
    provisional delivery was admitted from quick evidence, so it stands for a
    pending record. No Project asset is re-read here.
    """

    if not isinstance(provisional, bool):
        raise TypeError("provisional must be a bool")
    if not isinstance(background_decode_paused, bool):
        raise TypeError("background_decode_paused must be a bool")
    return MediaValidationStatus(
        (
            MediaValidationState.FULL_SCAN_PENDING
            if provisional
            else MediaValidationState.FULL_SCAN_READY
        ),
        background_decode_paused,
        True,
        None,
    )


__all__ = [
    "MediaValidationStatus",
    "media_validation_status",
    "provisional_preview_status",
]
