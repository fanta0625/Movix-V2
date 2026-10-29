"""Loudness analysis and explicit normalization proposals for one tab.

Owner: ``movix.app``. This module owns the *session* side of the Audio loudness
workflow:

* which Element window is being analysed and which tab/session/revision it
  belongs to,
* the single in-flight measurement and its cancellation,
* whether a delivered measurement is still acceptable (identity, revision,
  range, level) or has gone stale,
* the explicit normalization proposal derived from one measurement, and

and nothing else. The measurement itself belongs to ``movix.media`` (which runs
the shared Preview/Export mixer and the one native BS.1770 meter), the persistent
result of accepting a proposal is an ordinary ``SetAudioMix`` Project mutation,
and the transport/generation belongs to the Workspace.

Design rules enforced here:

* analysis results are read-only observations: they never enter the Project,
  history, dirty state, revision, Save, recovery or the frozen Export request;
* a delivered result is accepted only while it still matches the exact tab,
  session, revision, Clip/Element identity and window that was requested, so a
  late or mismatched measurement can never be applied to another Element;
* the normalization basis is the **Element's own** persistent level, never the
  Program-composed ``element + track`` gain: the latter is what the measurement
  must apply, so using it as the write basis would count the Track level twice;
* accepting normalization writes **one** persistent intent — the Element level —
  and refuses instead of clamping when the required gain leaves
  ``[-60, +24] dB``; it never silently clips and never enables the Program
  limiter on the user's behalf;
* any Project revision change makes the observation stale: a measurement or
  offer derived from an older revision can never be accepted, and an in-flight
  request is withdrawn so a late delivery cannot become valid again.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction

from movix.core import (
    AUDIO_LEVEL_MAX_DB,
    AUDIO_LEVEL_MIN_DB,
    AudioElement,
    EntityId,
    Project,
    Time,
    TimeRange,
)
from movix.media import (
    AudioLoudnessJob,
    AudioLoudnessMeasurement,
    local_media_path,
)
from movix.program import (
    ProgramExecutionWindow,
    ProgramExecutionWindowAudio,
)

#: The one supported optimization target unit: integrated LUFS.
NORMALIZATION_TARGET_MIN_LUFS = Fraction(-40)
NORMALIZATION_TARGET_MAX_LUFS = Fraction(-5)
NORMALIZATION_TARGET_DEFAULT_LUFS = Fraction(-16)


class AudioAnalysisStatusKind(str, Enum):
    IDLE = "idle"
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class AudioAnalysisRejection:
    """Why one Element window cannot be analysed."""

    code: str
    message: str


@dataclass(frozen=True, slots=True)
class AudioAnalysisTarget:
    """The exact Element window one analysis belongs to.

    ``level_db`` is the Program-composed ``element + track`` gain the measured PCM
    actually received; ``element_level_db`` is the Element's own persistent level
    and therefore the only value a normalization may write. Keeping both prevents
    a Track level from being applied twice.
    """

    clip_id: EntityId
    element_id: EntityId
    timeline_range: TimeRange
    level_db: Fraction
    element_level_db: Fraction


@dataclass(frozen=True, slots=True)
class AudioNormalizationProposal:
    """One explicit normalization offer computed from a ready measurement.

    ``can_accept`` is false when the Element level would have to leave its
    persistent range. The proposal never clamps and never falls back to a
    different target, so the user always sees the exact gain that would be
    needed and why it was refused.
    """

    target_lufs: Fraction
    measured_lufs: float
    required_gain_db: Fraction
    resulting_level_db: Fraction
    predicted_sample_peak_db: float
    predicted_true_peak_db: float
    can_accept: bool
    reason: str | None = None

    @property
    def exceeds_level_range(self) -> bool:
        return (
            self.resulting_level_db < AUDIO_LEVEL_MIN_DB
            or self.resulting_level_db > AUDIO_LEVEL_MAX_DB
        )


@dataclass(frozen=True, slots=True)
class AudioAnalysisState:
    """Read-only projection of the analysis owner for one tab."""

    status: AudioAnalysisStatusKind = AudioAnalysisStatusKind.IDLE
    target: AudioAnalysisTarget | None = None
    measurement: AudioLoudnessMeasurement | None = None
    proposal: AudioNormalizationProposal | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    revision: int | None = None

    @property
    def is_pending(self) -> bool:
        return self.status is AudioAnalysisStatusKind.PENDING


def plan_element_loudness_job(
    project: Project,
    window: ProgramExecutionWindow,
    *,
    clip_id: EntityId,
    element_id: EntityId,
) -> AudioLoudnessJob | AudioAnalysisRejection:
    """Build the measurement job of one Audio Element from a Program window.

    The job covers the Element's **own** program range with its own insert chain
    and the Program-composed ``element + track`` gain. Media facts come from the
    same compiled window Preview and Export consume, so the analysis never probes
    or selects a stream on its own.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(window, ProgramExecutionWindow):
        raise TypeError("window must be a ProgramExecutionWindow")
    target = _element_program_range(project, clip_id, element_id)
    if isinstance(target, AudioAnalysisRejection):
        return target
    element_range, element_level_db = target
    spans = _element_spans(window, clip_id, element_id, element_range)
    if isinstance(spans, AudioAnalysisRejection):
        return spans
    first = spans[0]
    if first.binding is None:
        return AudioAnalysisRejection(
            "audio_analysis_binding_missing",
            "The analysed audio stream has no confirmed physical binding",
        )
    if first.sample_rate is None:
        return AudioAnalysisRejection(
            "audio_analysis_sample_rate_missing",
            "The analysed audio stream has no approved sample rate",
        )
    if any(
        span.binding != first.binding
        or span.sample_rate != first.sample_rate
        or span.media_target != first.media_target
        or span.effects != first.effects
        or span.fade != first.fade
        or span.channels != first.channels
        or span.speed != first.speed
        or span.level_db != first.level_db
        for span in spans
    ):
        return AudioAnalysisRejection(
            "audio_analysis_scope_split",
            "The analysed Element window does not share one source and chain",
        )
    return AudioLoudnessJob(
        media_path=local_media_path(first.media_target),
        binding=first.binding,
        physical_first_presentation_time=first.presentation_offset,
        source_sample_rate=first.sample_rate,
        source_range=TimeRange(
            first.source_range.start,
            Time.seconds(
                element_range.duration.to_fraction() * first.speed
            ),
        ),
        timeline_range=element_range,
        level_db=first.level_db,
        element_level_db=element_level_db,
        channels=first.channels,
        fade=first.fade,
        effects=first.effects,
        speed=first.speed,
        clip_id=clip_id,
        element_id=element_id,
    )


def _element_program_range(
    project: Project,
    clip_id: EntityId,
    element_id: EntityId,
) -> tuple[TimeRange, Fraction] | AudioAnalysisRejection:
    timeline = project.timeline
    for track in timeline.tracks:
        for clip in track.items:
            if clip.id != clip_id:
                continue
            for element in clip.elements:
                if element.id != element_id:
                    continue
                if not isinstance(element, AudioElement):
                    return AudioAnalysisRejection(
                        "audio_analysis_target_not_audio",
                        "Loudness analysis requires an Audio Element",
                    )
                if element.muted:
                    return AudioAnalysisRejection(
                        "audio_analysis_target_muted",
                        "A muted Audio Element has no audible window to measure",
                    )
                start = clip.timeline_range.start + element.clip_range.start
                return (
                    TimeRange(start, element.clip_range.duration),
                    element.mix.level_db,
                )
    return AudioAnalysisRejection(
        "audio_analysis_target_missing",
        "The Audio Element is not part of the current Project",
    )


def _element_spans(
    window: ProgramExecutionWindow,
    clip_id: EntityId,
    element_id: EntityId,
    element_range: TimeRange,
) -> tuple[ProgramExecutionWindowAudio, ...] | AudioAnalysisRejection:
    spans = tuple(
        contribution
        for segment in window.audio
        for contribution in segment.contributions
        if contribution.clip_id == clip_id
        and contribution.element_id == element_id
    )
    if not spans:
        return AudioAnalysisRejection(
            "audio_analysis_target_not_audible",
            "The Audio Element contributes nothing to the current Program",
        )
    covered = Time.zero()
    for span in spans:
        covered += Time.seconds(
            span.source_range.duration.to_fraction() / span.speed
        )
    if covered != element_range.duration:
        return AudioAnalysisRejection(
            "audio_analysis_scope_split",
            "The Audio Element window is not one continuous Program range",
        )
    return spans


def proposal_for_measurement(
    measurement: AudioLoudnessMeasurement,
    *,
    level_db: Fraction,
    target_lufs: Fraction,
) -> AudioNormalizationProposal:
    """Compute the explicit normalization offer of one measurement.

    The gain is applied as one deterministic Element-level change *after* the
    insert chain, so the loudness delta is exactly the level delta: no dynamic
    processing is engaged behind the user's back and no measurement has to be
    repeated to predict the result. Peaks are predicted with the same offset.
    """

    if not isinstance(measurement, AudioLoudnessMeasurement):
        raise TypeError("measurement must be an AudioLoudnessMeasurement")
    if not (
        NORMALIZATION_TARGET_MIN_LUFS
        <= target_lufs
        <= NORMALIZATION_TARGET_MAX_LUFS
    ):
        raise ValueError(
            "normalization target must stay within the supported LUFS range"
        )
    if not measurement.has_loudness:
        return AudioNormalizationProposal(
            target_lufs=target_lufs,
            measured_lufs=float("-inf"),
            required_gain_db=Fraction(0),
            resulting_level_db=level_db,
            predicted_sample_peak_db=measurement.sample_peak_db,
            predicted_true_peak_db=measurement.true_peak_db,
            can_accept=False,
            reason="audio_normalization_no_loudness",
        )
    gain = Fraction(target_lufs) - Fraction(measurement.integrated_lufs)
    resulting = level_db + gain
    predicted_sample = measurement.sample_peak_db + float(gain)
    predicted_true = measurement.true_peak_db + float(gain)
    reason = None
    if resulting < AUDIO_LEVEL_MIN_DB or resulting > AUDIO_LEVEL_MAX_DB:
        reason = "audio_normalization_level_out_of_range"
    return AudioNormalizationProposal(
        target_lufs=target_lufs,
        measured_lufs=float(measurement.integrated_lufs),
        required_gain_db=gain,
        resulting_level_db=resulting,
        predicted_sample_peak_db=predicted_sample,
        predicted_true_peak_db=predicted_true,
        can_accept=reason is None,
        reason=reason,
    )


class AudioAnalysisOwner:
    """One tab's loudness analysis session (session-only, never persistent)."""

    def __init__(self, *, tab_id: EntityId, session_id: EntityId) -> None:
        if not isinstance(tab_id, str) or not tab_id:
            raise ValueError("tab_id must be a non-empty string")
        if not isinstance(session_id, str) or not session_id:
            raise ValueError("session_id must be a non-empty string")
        self._tab_id = tab_id
        self._session_id = session_id
        self._state = AudioAnalysisState()
        self._revision: int | None = None
        self._request_id = 0
        self._closed = False

    @property
    def tab_id(self) -> EntityId:
        return self._tab_id

    @property
    def session_id(self) -> EntityId:
        return self._session_id

    @property
    def state(self) -> AudioAnalysisState:
        return self._state

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def request_id(self) -> int:
        return self._request_id

    @property
    def revision(self) -> int | None:
        """The Project revision this owner's current observation belongs to."""

        return self._state.revision

    def begin(
        self,
        job: AudioLoudnessJob,
        *,
        revision: int,
    ) -> int:
        """Start one analysis and return its request identity.

        A new request supersedes any in-flight one: its identity is what a late
        delivery has to match, so a superseded worker can never overwrite the
        current result.
        """

        self._require_open()
        if not isinstance(job, AudioLoudnessJob):
            raise TypeError("job must be an AudioLoudnessJob")
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise TypeError("revision must be an integer")
        self._request_id += 1
        self._revision = revision
        self._state = AudioAnalysisState(
            status=AudioAnalysisStatusKind.PENDING,
            target=AudioAnalysisTarget(
                clip_id=job.clip_id,
                element_id=job.element_id,
                timeline_range=job.timeline_range,
                level_db=job.level_db,
                element_level_db=(
                    job.level_db
                    if job.element_level_db is None
                    else job.element_level_db
                ),
            ),
            revision=revision,
        )
        return self._request_id

    def accepts(self, request_id: int, job: AudioLoudnessJob | None = None) -> bool:
        """Whether a delivery for ``request_id`` may still be accepted."""

        if self._closed or request_id != self._request_id:
            return False
        if self._state.status is not AudioAnalysisStatusKind.PENDING:
            return False
        target = self._state.target
        if target is None:
            return False
        if job is not None and (
            job.clip_id != target.clip_id
            or job.element_id != target.element_id
            or job.timeline_range != target.timeline_range
            or job.level_db != target.level_db
            or (
                job.element_level_db is not None
                and job.element_level_db != target.element_level_db
            )
        ):
            return False
        return True

    def deliver(
        self,
        request_id: int,
        measurement: AudioLoudnessMeasurement,
    ) -> AudioAnalysisState:
        """Accept one measurement, or ignore it when it is stale."""

        if not isinstance(measurement, AudioLoudnessMeasurement):
            raise TypeError("measurement must be an AudioLoudnessMeasurement")
        if not self.accepts(request_id):
            return self._state
        target = self._state.target
        if target is None:  # pragma: no cover - defensive
            return self._state
        self._state = AudioAnalysisState(
            status=AudioAnalysisStatusKind.READY,
            target=target,
            measurement=measurement,
            revision=self._state.revision,
        )
        return self._state

    def fail(
        self,
        request_id: int,
        *,
        code: str,
        message: str,
    ) -> AudioAnalysisState:
        """Record one typed analysis failure, ignoring stale deliveries."""

        if not self.accepts(request_id):
            return self._state
        target = self._state.target
        self._state = AudioAnalysisState(
            status=AudioAnalysisStatusKind.FAILED,
            target=target,
            failure_code=code,
            failure_message=message,
            revision=self._state.revision,
        )
        return self._state

    def reject(self, rejection: AudioAnalysisRejection) -> AudioAnalysisState:
        """Project a planning rejection without starting any work."""

        self._require_open()
        if not isinstance(rejection, AudioAnalysisRejection):
            raise TypeError("rejection must be an AudioAnalysisRejection")
        self._request_id += 1
        self._state = AudioAnalysisState(
            status=AudioAnalysisStatusKind.UNAVAILABLE,
            failure_code=rejection.code,
            failure_message=rejection.message,
            revision=self._state.revision,
        )
        return self._state

    def propose(self, target_lufs: Fraction) -> AudioAnalysisState:
        """Compute the explicit normalization offer of the ready measurement."""

        self._require_open()
        measurement = self._state.measurement
        target = self._state.target
        if (
            self._state.status is not AudioAnalysisStatusKind.READY
            or measurement is None
            or target is None
        ):
            raise ValueError("normalization requires a ready measurement")
        proposal = proposal_for_measurement(
            measurement,
            # The Element's own level is the only writable basis; the measured
            # PCM already contains the Track gain.
            level_db=target.element_level_db,
            target_lufs=target_lufs,
        )
        self._state = replace(self._state, proposal=proposal)
        return self._state

    def clear_proposal(self) -> AudioAnalysisState:
        """Drop the current offer without touching the measurement."""

        if self._state.proposal is not None:
            self._state = replace(self._state, proposal=None)
        return self._state

    def apply_revision(self, revision: int) -> AudioAnalysisState:
        """Withdraw every observation a different Project revision supersedes.

        Any Project mutation may change the audible Element — element level,
        insert chain, Clip fade, trim, speed, Track level, or an Undo/Redo that
        returns to an older state — so a measurement or offer taken at another
        revision is never kept. The in-flight request identity is advanced too,
        which makes a pending late delivery useless instead of letting it turn
        the projection back into a valid result.
        """

        self._require_open()
        if isinstance(revision, bool) or not isinstance(revision, int):
            raise TypeError("revision must be an integer")
        if self._state.revision == revision and self._revision == revision:
            return self._state
        self._revision = revision
        self._request_id += 1
        self._state = AudioAnalysisState(revision=revision)
        return self._state

    def is_current(self, revision: int) -> bool:
        """Whether the current observation still belongs to ``revision``."""

        return (
            not self._closed
            and self._state.revision is not None
            and self._state.revision == revision
        )

    def cancel(self) -> AudioAnalysisState:
        """Withdraw the current request; a late delivery is then ignored."""

        if self._closed:
            return self._state
        self._request_id += 1
        self._state = AudioAnalysisState(revision=self._state.revision)
        return self._state

    def close(self) -> None:
        self._closed = True
        self._request_id += 1
        self._state = AudioAnalysisState()

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("Audio analysis owner is closed")


def analysis_cancellation(
    owner: AudioAnalysisOwner,
    request_id: int,
) -> Callable[[], bool]:
    """Return the cancellation probe a worker should poll."""

    def cancelled() -> bool:
        return owner.is_closed or not owner.accepts(request_id)

    return cancelled


__all__ = [
    "NORMALIZATION_TARGET_DEFAULT_LUFS",
    "NORMALIZATION_TARGET_MAX_LUFS",
    "NORMALIZATION_TARGET_MIN_LUFS",
    "AudioAnalysisOwner",
    "AudioAnalysisRejection",
    "AudioAnalysisState",
    "AudioAnalysisStatusKind",
    "AudioAnalysisTarget",
    "AudioNormalizationProposal",
    "analysis_cancellation",
    "plan_element_loudness_job",
    "proposal_for_measurement",
]
