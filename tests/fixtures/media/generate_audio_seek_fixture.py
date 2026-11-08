"""Generate the long single-keyframe A/V fixture used by audio-seek regressions.

The Preview audio decoder opens one container per bound Audio Stream and
demuxes only the window it is asked for.  A container whose video stream has no
keyframe near the requested position makes that difference observable: with
every stream left active, the demuxer rewinds the video stream to its last
keyframe and hands back every video packet up to the audio window, so the work
grows with the seek position.  Real screen recordings with very long GOPs show
exactly that shape.

``av_long_seek.mp4`` therefore has:

* 250 seconds, MPEG-4 Part 2 video at 1 fps, 96x64, one constant picture and a
  single keyframe at 0 (``gop_size`` spans the whole clip);
* AAC-LC mono audio at 22 050 Hz and 8 kbit/s whose content is *not* constant:
  the tone alternates every second between 440 Hz and 660 Hz under a slow
  amplitude envelope, so decoded windows can be compared for real samples.

The file is a technical fixture (about 300 KB) for demux/seek structure and
sample continuity, not a codec-quality sample.  Regenerating it changes bytes;
update ``SHA256SUMS`` and the README with the measured hash instead of silently
accepting drift.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
from hashlib import sha256
from math import sin, tau
from pathlib import Path
from struct import pack

WIDTH = 96
HEIGHT = 64
VIDEO_RATE = 1
AUDIO_RATE = 22_050
AUDIO_BIT_RATE = 8_000
DURATION_SECONDS = 250
AUDIO_FRAME_SAMPLES = 1_024
LOW_TONE_HZ = 440.0
HIGH_TONE_HZ = 660.0
ENVELOPE_SECONDS = 3.0
AMPLITUDE = 0.25
DEFAULT_OUTPUT_DIRECTORY = Path(__file__).parent
FIXTURE_NAME = "av_long_seek.mp4"


def generate_fixture(output_directory: Path) -> Path:
    try:
        import av
    except ModuleNotFoundError as error:
        raise SystemExit(
            'PyAV is required. Run: python -m pip install -e ".[media]"'
        ) from error

    output_directory.mkdir(parents=True, exist_ok=True)
    media_path = output_directory / FIXTURE_NAME
    _write_media(av, media_path)
    return media_path


def _write_media(av: object, path: Path) -> None:
    with av.open(str(path), mode="w", format="mp4") as container:
        video = container.add_stream("mpeg4", rate=VIDEO_RATE)
        video.width = WIDTH
        video.height = HEIGHT
        video.pix_fmt = "yuv420p"
        video.gop_size = DURATION_SECONDS
        video.codec_context.gop_size = DURATION_SECONDS
        video.codec_context.max_b_frames = 0
        video.time_base = Fraction(1, VIDEO_RATE)
        video.codec_context.time_base = Fraction(1, VIDEO_RATE)
        # Explicit SDR BT.709 / limited range like the other A/V fixtures, so
        # the Program sees declared source color instead of asking the user to
        # confirm it.
        video.codec_context.color_primaries = 1
        video.codec_context.color_trc = 1
        video.codec_context.colorspace = 1
        video.codec_context.color_range = 1
        video.metadata["title"] = "long-gop-static-1fps"

        audio = container.add_stream("aac", rate=AUDIO_RATE)
        audio.layout = "mono"
        audio.bit_rate = AUDIO_BIT_RATE
        audio.metadata["title"] = "alternating-tone-22050"

        picture = _picture()
        audio_index = 0
        audio_count = AUDIO_RATE * DURATION_SECONDS // AUDIO_FRAME_SAMPLES
        for video_index in range(VIDEO_RATE * DURATION_SECONDS):
            frame = av.VideoFrame.from_ndarray(picture, format="rgb24")
            frame.pts = video_index
            for packet in video.encode(frame):
                container.mux(packet)
        while audio_index < audio_count:
            first = audio_index * AUDIO_FRAME_SAMPLES
            samples = _samples(first, AUDIO_FRAME_SAMPLES)
            frame = av.AudioFrame(
                format="s16",
                layout="mono",
                samples=AUDIO_FRAME_SAMPLES,
            )
            frame.sample_rate = AUDIO_RATE
            frame.time_base = Fraction(1, AUDIO_RATE)
            frame.pts = first
            frame.planes[0].update(samples)
            for packet in audio.encode(frame):
                container.mux(packet)
            audio_index += 1
        for packet in audio.encode(None):
            container.mux(packet)


def _picture() -> object:
    import numpy

    picture = numpy.zeros((HEIGHT, WIDTH, 3), dtype="uint8")
    band = WIDTH // 3
    picture[:, :band, 0] = 200
    picture[:, band : 2 * band, 1] = 180
    picture[:, 2 * band :, 2] = 210
    return picture


def _samples(first: int, count: int) -> bytes:
    values: list[int] = []
    for offset in range(count):
        time = (first + offset) / AUDIO_RATE
        second = int(time)
        frequency = LOW_TONE_HZ if second % 2 == 0 else HIGH_TONE_HZ
        envelope = 0.15 + 0.1 * sin(tau * time / ENVELOPE_SECONDS)
        sample = envelope * sin(tau * frequency * time)
        values.append(int(max(-1.0, min(1.0, sample / AMPLITUDE)) * 30_000))
    return pack(f"<{count}h", *values)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    arguments = parser.parse_args()
    path = generate_fixture(arguments.output_directory)
    digest = sha256(path.read_bytes()).hexdigest()
    print(f"wrote {path} ({path.stat().st_size} bytes)")
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
