"""Program-resolved Clip fade produces the real shared-DSP PCM ramp.

This is the Preview/Export shared path without a fake mixer: the accepted
Project is edited through the unified ``SetClipAudioFadeEdit`` transaction, the
FULL Program resolves the Clip fade for the real fixture audio, and the shared
Rust mixer decodes the real media. The faded and unfaded decodes of the same
window and source are compared with the exact envelope ratio.
"""

from __future__ import annotations

from array import array
from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PyAV and the native audio module are required for real PCM",
)

from movix.app import resolve_preview_audio_at  # noqa: E402
from movix.app.preview_audio import ResolvedPreviewAudioContent  # noqa: E402
from movix.core import (  # noqa: E402
    ClipAudioFade,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
)
from movix.core._project_codec import project_from_bytes  # noqa: E402
from movix.editing import (  # noqa: E402
    ProjectEditRequest,
    SetClipAudioFadeEdit,
)
from movix.media import (  # noqa: E402
    AudioMixContribution,
    AudioMixRequest,
    AudioOutputSpec,
    AudioSampleFormat,
    decode_and_mix_audio,
)
from movix.program import (  # noqa: E402
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.ui.qt.real_media import local_media_path_from_target  # noqa: E402
from tests.app.test_track_add_remove import stage_session  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_PROJECT_NAME = "multi_audio_project.movix.json"
_CLIP_ID = "multi-audio-clip-a1"
_AT = Time.seconds(1)
_SPEC = AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32)


def _load_project():
    path = _FIXTURES / _PROJECT_NAME
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor, str(path.resolve()).replace(os.sep, "/")
    )
    return project_from_bytes(path.read_bytes(), source_context=context)


def _program(project: object) -> ProgramEvaluationSuccess:
    from movix.core import create_project_semantic_snapshot

    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "audio-fade-pcm",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _decode(content: ResolvedPreviewAudioContent, *, with_fade: bool):
    contribution = AudioMixContribution(
        media_path=local_media_path_from_target(content.media_target),
        source_range=content.source_range,
        binding=content.binding,
        physical_first_presentation_time=(
            content.physical_first_presentation_time
        ),
        source_sample_rate=content.source_sample_rate,
        track_id=content.track_id,
        fade=content.fade if with_fade else None,
    )
    mixed = decode_and_mix_audio(
        AudioMixRequest(content.timeline_range, _SPEC, (contribution,))
    )
    samples = array("f")
    samples.frombytes(mixed.payload)
    return samples


def test_program_fade_produces_the_exact_shared_dsp_ramp() -> None:
    project = _load_project()
    _, session = stage_session(project=project)
    fade = ClipAudioFade(fade_in=Time.seconds(2), fade_out=Time.seconds(1))
    result = session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            (SetClipAudioFadeEdit(_CLIP_ID, fade),),
            "Set clip audio fade",
        )
    )
    assert result.status.value == "committed"
    accepted_project = session.observe().project
    program = _program(accepted_project)
    content = resolve_preview_audio_at(program, _AT)
    assert isinstance(content, ResolvedPreviewAudioContent)
    assert content.fade is not None
    assert content.fade.fade == fade
    # The Clip starts at 0 s, so the fade-in of 2 s is half done at 1 s.
    assert content.fade.gain_at(_AT) == Fraction(1, 2)

    faded = _decode(content, with_fade=True)
    unfaded = _decode(content, with_fade=False)
    # First delivered frame: exactly the half-way fade gain.
    assert faded[0] / unfaded[0] == pytest.approx(0.5, abs=1e-3)
    # The fixture source only carries signal at whole seconds, so the second
    # non-silent point of this window is its last frame at the 2 s boundary,
    # where the 2 s head ramp has reached unity.
    last = len(faded) // 2 - 1
    assert unfaded[last * 2] != 0
    assert faded[last * 2] / unfaded[last * 2] == pytest.approx(
        (1 + last / 48_000) / 2, abs=2e-3
    )
    # Early frames follow the same ramp sample by sample.
    checked = 0
    for frame in range(0, 64):
        base = unfaded[frame * 2]
        if abs(base) <= 1e-4:
            continue
        expected = (0.5 + frame / 96_000)
        assert faded[frame * 2] / base == pytest.approx(
            expected, abs=1e-3
        )
        checked += 1
    assert checked > 0
