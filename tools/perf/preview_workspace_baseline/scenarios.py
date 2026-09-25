"""Static scenario metadata for the opt-in Workspace Preview baseline.

Descriptions and expectations are inert text. The fixture wiring, transport
actions and run windows stay in ``main.py``; keeping the metadata in a
Qt-free module lets the focused tests assert exactly what each scenario
claims (for example, that ``F_multi_audio_master`` is an audio-only Program
and not a 1080p video load).
"""

from __future__ import annotations

from typing import Final


SCENARIO_METADATA: Final[dict[str, tuple[str, str]]] = {
    "A_single_long_gop": (
        "Continuous 1080p Long-GOP single-source playback",
        "one session, no seek; per-frame drop and latency",
    ),
    "B_hard_cut_source_switch": (
        "Adjacent clips backed by two physical sources",
        "two sessions; session-open cost at the 0.6s cut",
    ),
    "C_seek_scrub_pause_resume": (
        "Fast seek burst, continuous scrub, pause/resume",
        "generation discontinuity, cancel, latest-wins",
    ),
    "D_filmstrip_waveform_playback": (
        "Audio+video fixture playback with Timeline visible",
        "audio-master playback; filmstrip/waveform activity is not directly "
        "observable offscreen",
    ),
    "E_audio_only_lifecycle": (
        "Audio-only Program playback lifecycle validation",
        "audio-only attribution: no video session",
    ),
    "F_multi_audio_master": (
        "A1+A2 independent audio contributions (audio-only Program)",
        "two ordered audio contributions on the device clock",
    ),
    "G_committed_two_file_hard_cut": (
        "Committed two-file V1->V2 hard-cut fixture",
        "session switch across two distinct committed files",
    ),
}


__all__ = ["SCENARIO_METADATA"]
