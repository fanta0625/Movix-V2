"""Public API for backend-independent media probing, import, and audio time."""

from .audio_time import (
    AudioOutputSpec,
    AudioSampleFormat,
    AudioSampleWindow,
    audio_sample_index_at_or_after,
    map_audio_physical_time_to_timeline,
    resolve_audio_sample_window,
)
from .binding import select_bound_stream
from .errors import MediaError, MediaErrorDetails
from .importing import import_probed_asset
from .playback_audio import (
    AudioDecodeCancelled,
    DecodedAudioSegment,
    DecodedPCMBlock,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
    select_bound_pyav_stream,
)
from .probe import (
    CadenceProbeMode,
    IgnoredStream,
    MediaDiagnostic,
    MediaProbe,
    ProbedAudioStream,
    ProbedStream,
    ProbedVideoStream,
    probe_local_media,
)

__all__ = [
    "AudioOutputSpec",
    "AudioDecodeCancelled",
    "AudioSampleFormat",
    "AudioSampleWindow",
    "CadenceProbeMode",
    "DecodedAudioSegment",
    "DecodedPCMBlock",
    "IgnoredStream",
    "MediaDiagnostic",
    "MediaError",
    "MediaErrorDetails",
    "MediaProbe",
    "ProbedAudioStream",
    "ProbedStream",
    "ProbedVideoStream",
    "PyAVAudioDecodeRequest",
    "audio_sample_index_at_or_after",
    "decode_audio_with_pyav",
    "import_probed_asset",
    "map_audio_physical_time_to_timeline",
    "probe_local_media",
    "resolve_audio_sample_window",
    "select_bound_pyav_stream",
    "select_bound_stream",
]
