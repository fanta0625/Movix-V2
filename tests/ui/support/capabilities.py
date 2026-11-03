"""Measured host capabilities the formal Qt Workspace depends on.

These are environment facts, not product behavior. The Program transport opens a
real audio output device for a Program that carries audio, so a test whose
premise is "the A/V Program plays, seeks or renders" cannot hold on a host with
no audio device. Such a test skips with the measured reason instead of asserting
a development machine's device set; the product still reports its own typed
``audio_output_device_missing`` failure there.
"""

from __future__ import annotations

import pytest

__all__ = ("audio_output_available", "require_audio_output_device")


def audio_output_available() -> bool:
    """Whether this host exposes at least one audio output device."""

    from PySide6.QtMultimedia import QMediaDevices

    return bool(QMediaDevices.audioOutputs())


def require_audio_output_device() -> None:
    """Skip the calling test when the host has no audio output device."""

    if not audio_output_available():
        pytest.skip("the host exposes no default audio output device")
