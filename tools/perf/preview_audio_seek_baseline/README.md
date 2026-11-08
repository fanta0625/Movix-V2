# Preview audio seek baseline

Opt-in measurement of the production Preview/Export audio window decode on one
real media file. It calls the same adapter the Preview worker calls
(`movix.media.decode_audio_with_pyav` over `movix._native.NativeAudioMixer`) and
records, for several positions:

- wall time of one decode window (`cold`: the first window of a fresh mixer, so
  the container open is included; `warm`: the next window of the same mixer, the
  continuous-playback refill case);
- the native demux counters (`NativeAudioMixer.demux_stats`): packets and
  `AVPacket.size` payload bytes the demuxer handed back for the bound Stream and
  for every other stream of the same container;
- the PCM SHA-256, so a before/after comparison can prove the samples did not
  change.

The counters are **demux** counters, not physical disk I/O, and there is no
per-stage timing split. Use it to attribute seek/refill cost, not as a strict
device performance gate.

```powershell
python tools/perf/preview_audio_seek_baseline/main.py `
  --media "C:/Users/xin/Videos/屏幕录制 2026-11-01 135759.mp4" `
  --audio-stream-index 1 --audio-format-stream-id 2 --source-sample-rate 48000 `
  --positions 0 30 120 220 --repeats 3 `
  --label after --output tests/.tmp/audio-seek/main-after.json
```

The default media, stream and rate match the 3840x2088 / 240.98 s screen
recording used for the 2026-11-08 audio-seek fix; every value can be overridden.

Interpreting a run:

- `foreign_*` above zero means the decode session demuxed streams it never
  decodes. On a container whose video stream has no keyframe near the target this
  grows with the position and is the read amplification described in
  `docs/app/PREVIEW_RESPONSIVENESS_PLAN.md`.
- `cold` includes one container open (about 95-105 ms for a 1 GB source);
  `warm` is the refill cost that matters during playback.
- Real-world absolute values depend on whether the media file is already in the
  OS page cache; record whether the run was the first touch.

Offscreen/automatic evidence only: it does not measure physical present, physical
sound or device jitter.
