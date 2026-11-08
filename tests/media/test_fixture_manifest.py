from __future__ import annotations

from hashlib import sha256
from pathlib import Path


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def test_committed_media_fixtures_match_sha256_manifest() -> None:
    entries = []
    for line in (MEDIA_ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, filename = line.split(maxsplit=1)
        path = MEDIA_ROOT / filename
        entries.append(filename)
        assert path.is_file()
        assert sha256(path.read_bytes()).hexdigest() == digest

    assert entries == [
        "av_cfr_offset.mp4",
        "av_long_seek.mp4",
        "av_multistream.mp4",
        "av_sync_preview.mp4",
        "export_bt709_asymmetric.mp4",
        "export_bt709_asymmetric_rotated.mp4",
        "export_bt709_multistream.mp4",
        "export_bt709_vfr.mp4",
        "export_unspecified_hd_720p.mp4",
        "preview_anamorphic_2to1.mp4",
        "preview_25fps.mp4",
        "video_missing_sar.mp4",
        "video_only.mp4",
        "video_rotated.mp4",
        "video_vfr.mp4",
    ]
