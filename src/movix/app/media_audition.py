"""Session-only Media Panel card audition (MA-UC-002).

Owner: ``movix.app``. One audition per tab: the target media identity, the
explicit user-requested position and the accepted generation live here and
nowhere else. Audition is **not** Project state: it never enters the Project,
history, dirty, revision, Save/Reopen, recovery candidates or the Export plan,
and closing the tab discards it.

The owner is platform independent. It does not open a file, decode audio or own
a device: the Qt composition root drives those through the shared
``movix.media`` decode/resample owner and the existing single
``QtAudioDeviceAdapter`` boundary. This module only enforces the acceptance
rules so a late decode result or device event from a superseded target can
never revive playback.

Mutual exclusion uses the one ``PlaybackExclusionArbiter``: starting an
audition pauses Program and Source, and starting either of those pauses the
audition. There is no second arbiter and no direct runtime reference.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    AudioStream,
    EntityId,
    LocalSemanticMediaTarget,
    Project,
    Time,
)

from .playback_exclusion import PlaybackNotificationPort, PlaybackTargetKind

__all__ = (
    "MediaAuditionOwner",
    "MediaAuditionRejection",
    "MediaAuditionSource",
    "plan_media_audition",
    "MediaAuditionState",
    "MediaAuditionStatus",
    "MediaAuditionTarget",
)


class MediaAuditionState(str, Enum):
    """Closed lifecycle of one card audition."""

    IDLE = "idle"
    PLAYING = "playing"
    PAUSED = "paused"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class MediaAuditionTarget:
    """One explicit card-audition target bound to its tab/session."""

    tab_id: EntityId
    session_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    media_revision: int
    duration: Time

    def __post_init__(self) -> None:
        for name in ("tab_id", "session_id", "asset_id", "stream_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty EntityId")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError("media_target must be a local media target")
        if (
            isinstance(self.media_revision, bool)
            or not isinstance(self.media_revision, int)
            or self.media_revision < 0
        ):
            raise ValueError("media_revision must be a non-negative integer")
        if not isinstance(self.duration, Time) or self.duration <= Time.zero():
            raise ValueError("duration must be a positive Time")


@dataclass(frozen=True, slots=True)
class MediaAuditionStatus:
    """Immutable projection of the one audition."""

    state: MediaAuditionState
    target: MediaAuditionTarget | None = None
    position: Time = Time.zero()
    generation: int = 0
    code: str = ""
    message: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.state, MediaAuditionState):
            raise TypeError("state must be a MediaAuditionState")
        if self.target is not None and not isinstance(
            self.target, MediaAuditionTarget
        ):
            raise TypeError("target must be a MediaAuditionTarget or None")
        if not isinstance(self.position, Time):
            raise TypeError("position must be a Time")
        if (
            isinstance(self.generation, bool)
            or not isinstance(self.generation, int)
            or self.generation < 0
        ):
            raise ValueError("generation must be a non-negative integer")

    @property
    def is_active(self) -> bool:
        return self.state in (
            MediaAuditionState.PLAYING,
            MediaAuditionState.PAUSED,
        )


class MediaAuditionOwner:
    """Own one tab's card audition acceptance and mutual exclusion."""

    def __init__(
        self,
        *,
        notifications: PlaybackNotificationPort | None = None,
    ) -> None:
        self._notifications = notifications
        self._status = MediaAuditionStatus(MediaAuditionState.IDLE)
        self._closed = False

    @property
    def status(self) -> MediaAuditionStatus:
        return self._status

    @property
    def is_closed(self) -> bool:
        return self._closed

    def begin(
        self,
        target: MediaAuditionTarget,
        *,
        position: Time = Time.zero(),
    ) -> MediaAuditionStatus:
        """Start (or restart) playback of exactly this target."""

        if self._closed:
            return self._status
        if not isinstance(target, MediaAuditionTarget):
            raise TypeError("target must be a MediaAuditionTarget")
        if not isinstance(position, Time) or position < Time.zero():
            raise ValueError("position must be a non-negative Time")
        if position >= target.duration:
            position = target.duration - Time(1, 1000)
        generation = self._status.generation + 1
        self._status = MediaAuditionStatus(
            MediaAuditionState.PLAYING,
            target,
            position,
            generation,
        )
        if self._notifications is not None:
            self._notifications.notify_playing(
                PlaybackTargetKind.AUDITION
            )
        return self._status

    def accepts(
        self,
        *,
        generation: int,
        tab_id: str,
        session_id: str,
        asset_id: str,
        media_revision: int,
    ) -> bool:
        """Whether one late decode/device result still belongs to this audition."""

        target = self._status.target
        return (
            not self._closed
            and self._status.state is MediaAuditionState.PLAYING
            and self._status.generation == generation
            and target is not None
            and target.tab_id == tab_id
            and target.session_id == session_id
            and target.asset_id == asset_id
            and target.media_revision == media_revision
        )

    def advance(self, position: Time) -> MediaAuditionStatus:
        """Publish a monotonic playback position for the active target."""

        if self._closed or self._status.state is not MediaAuditionState.PLAYING:
            return self._status
        if not isinstance(position, Time) or position < Time.zero():
            return self._status
        target = self._status.target
        if target is not None and position > target.duration:
            return self.stop()
        self._status = MediaAuditionStatus(
            self._status.state,
            self._status.target,
            position,
            self._status.generation,
        )
        return self._status

    def pause(self) -> MediaAuditionStatus:
        """Pause playback while keeping the target and position."""

        if self._closed or self._status.state is not MediaAuditionState.PLAYING:
            return self._status
        self._status = MediaAuditionStatus(
            MediaAuditionState.PAUSED,
            self._status.target,
            self._status.position,
            self._status.generation,
        )
        self._notify_paused()
        return self._status

    def stop(self) -> MediaAuditionStatus:
        """Stop and forget the target; late results are rejected."""

        if self._closed:
            return self._status
        was_active = self._status.is_active
        self._status = MediaAuditionStatus(
            MediaAuditionState.IDLE,
            generation=self._status.generation,
        )
        if was_active:
            self._notify_paused()
        return self._status

    def fail(self, code: str, message: str) -> MediaAuditionStatus:
        """Record one typed failure and stop the target."""

        if self._closed:
            return self._status
        was_active = self._status.is_active
        self._status = MediaAuditionStatus(
            MediaAuditionState.FAILED,
            self._status.target,
            self._status.position,
            self._status.generation,
            code,
            message,
        )
        if was_active:
            self._notify_paused()
        return self._status

    def close(self) -> None:
        """Discard the audition when the owning tab closes."""

        if self._closed:
            return
        was_active = self._status.is_active
        self._closed = True
        self._status = MediaAuditionStatus(MediaAuditionState.IDLE)
        if was_active:
            self._notify_paused()
        self._notifications = None

    def _notify_paused(self) -> None:
        if self._notifications is not None:
            self._notifications.notify_paused(PlaybackTargetKind.AUDITION)


@dataclass(frozen=True, slots=True)
class MediaAuditionSource:
    """One resolved audio target for a card audition."""

    target: MediaAuditionTarget
    stream: AudioStream

    def __post_init__(self) -> None:
        if not isinstance(self.target, MediaAuditionTarget):
            raise TypeError("target must be a MediaAuditionTarget")
        if not isinstance(self.stream, AudioStream):
            raise TypeError("stream must be an AudioStream")


@dataclass(frozen=True, slots=True)
class MediaAuditionRejection:
    """A typed reason the selected Asset cannot be auditioned."""

    code: str
    message: str


def plan_media_audition(
    project: Project,
    *,
    tab_id: EntityId,
    session_id: EntityId,
    asset_id: EntityId,
    media_revision: int,
) -> MediaAuditionSource | MediaAuditionRejection:
    """Resolve one selected Asset's playable audio stream.

    This is the one place the audition target is derived from Project facts, so
    the Qt adapter never reads Project Assets itself and cannot invent a second
    media truth.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    try:
        asset = project.get_asset(asset_id)
    except Exception:
        return MediaAuditionRejection(
            "media_audition_asset_missing",
            "The selected asset is not available in this Project",
        )
    for stream in asset.streams:
        if isinstance(stream, AudioStream) and stream.binding is not None:
            try:
                target = MediaAuditionTarget(
                    tab_id,
                    session_id,
                    asset.id,
                    stream.id,
                    asset.semantic_media_target,
                    media_revision,
                    stream.duration,
                )
            except Exception as error:
                return MediaAuditionRejection(
                    "media_audition_target_invalid", str(error)
                )
            return MediaAuditionSource(target=target, stream=stream)
    return MediaAuditionRejection(
        "media_audition_no_audio",
        "The selected asset has no playable audio stream",
    )
