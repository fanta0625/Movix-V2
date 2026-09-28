//! Shared FFmpeg error classification for the media decode owners.
//!
//! The Preview audio and video workers publish the same typed media-code closed
//! set (see `AV_PREVIEW_COORDINATION_V0_1.md` section 23.2), so a refused open
//! must map to `media_access_denied` in both owners instead of collapsing into
//! the generic `media_open_failed`.  The predicate lives once here and is
//! consumed by both decoders; it is not a second classification owner.

use ffmpeg_next as ffmpeg;

/// True when FFmpeg could not open a path because access was refused.
pub(crate) fn is_access_denied(error: &ffmpeg::Error) -> bool {
    matches!(
        error,
        ffmpeg::Error::Other { errno }
            if *errno == ffmpeg::error::EACCES || *errno == ffmpeg::error::EPERM
    )
}

/// Classify an FFmpeg open failure into the stable media-worker code.
///
/// Permission denial is a distinct member of the Preview `audio_worker` and
/// `video_worker` typed-code closed sets; every other open failure keeps the
/// generic `media_open_failed` code.
pub(crate) fn open_failure_code(error: &ffmpeg::Error) -> &'static str {
    if is_access_denied(error) {
        "media_access_denied"
    } else {
        "media_open_failed"
    }
}
