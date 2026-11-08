# 真实媒体 fixtures

本目录媒体均为程序生成的低分辨率、短时长测试图形/音调，不包含第三方素材，
以 SPDX `CC0-1.0` 许可提供。二进制只用于契约测试，不是 codec 质量样本。

## v0.8.3 参考预览

`preview_25fps.mp4` 是桌面参考预览 fixture：

- 160×96，25 fps CFR，50 帧，约 2 秒；
- MP4 容器、MPEG-4 Part 2 视频、无音频；
- 每帧包含两位帧号、变化色块和进度条；

重新生成：

```powershell
python -m pip install -e ".[desktop-preview]"
python tests\fixtures\media\generate_preview_fixture.py
```

生成脚本使用 PyAV wheel 自带的 FFmpeg 编码能力，不依赖系统 `ffmpeg` 命令。

## v0.9.2 probe/import

| 文件 | 规范参数与用途 |
| --- | --- |
| `av_cfr_offset.mp4` | MPEG-4 Part 2 视频，`30000/1001` fps；AAC mono 48 kHz；物理全局 stream index 为 video 0 / audio 1；补偿 bundled AAC priming 后音频首 PTS 精确为 `1/4s` |
| `av_multistream.mp4` | stream table 严格为 video 0 / audio 1 / video 2 / audio 3；两条视频有不同画面编号，两条音频分别为 48 kHz / 44.1 kHz 和不同方波周期 |
| `video_only.mp4` | 25 fps MPEG-4 Part 2，无音频，证明静音视频可导入 |
| `video_vfr.mp4` | nominal 30 fps time base，帧 PTS 为 `0,1,3,6,10,15`，包含五种正 delta；header average `45/4` 只作诊断 |
| `video_rotated.mp4` | 25 fps；使用 PyAV `set_display_rotation(-90)` 写入 MP4 display matrix，规范结果为顺时针 90° |
| `video_missing_sar.mp4` | 25 fps H.264，无 VUI/容器 sample aspect ratio；AVFormat 报告为未指定（PyAV `None`），observation owner 规范为显式 1:1，仍可正常导入 |

重新生成全部 v0.9.2 fixtures：

```powershell
python -m pip install -e ".[media]"
python tests\fixtures\media\generate_media_import_fixtures.py
```

当前提交由 PyAV 17.1.0 生成；其 wheel 携带的 FFmpeg library versions 为
libavutil 60.26.101、libavcodec 62.28.101、libavformat 62.12.101、
libavfilter 11.14.101、libswscale 9.5.101、libswresample 6.3.101。
不同 PyAV/FFmpeg patch 版本可能产生字节不同但语义等价的编码结果；重新生成后必须运行
probe 契约测试并显式更新 `SHA256SUMS`，不能静默接受 hash 漂移。

## v0.10.3 A/V sync playback

`av_sync_preview.mp4` 是 32 秒、160×96、25 fps CFR、48 kHz mono AAC 的
flash/tone 技术 fixture。每个整秒的首帧闪白，同时产生 40 ms、1 kHz tone burst；
其余时间静音。三个十秒区间使用不同底色，便于观察 hard cut 后是否继续显示新段。
视频 stream 与 decoded frame 显式写入 BT.709 primaries/transfer/matrix、limited
range；它是低分辨率自有技术 fixture，不依赖 V2 的 HD 未声明颜色假设。

`av_sync_preview_project.movix.json` 严格绑定全局 video index 0 / audio index 1，
包含：

- `0..10s` 第一段；
- `10..10.48s` gap；
- `10.48..20.48s` 第二段；
- `20.48s` 相邻 hard cut，第三段跳到 source `22s`；
- Timeline 在 `30s` 结束。

重新生成媒体与当前v0.10 Project：

```powershell
python -m pip install -e ".[media]"
python tests\fixtures\media\generate_av_sync_fixture.py
```

只重建Project JSON而不重新编码媒体：

```powershell
python tests\fixtures\media\generate_av_sync_fixture.py --project-only
```

当前规范媒体 hash 为
`74e55038b3a0dcc61857d6183b25aa5b79918aaf1f9d7ed5300590e2ac8c962b`；
Project JSON 不进入媒体二进制 SHA 清单，生成脚本会同时输出媒体与 Project 的 hash
供核对。

## 长 GOP 音频 seek fixture（2026-11-08）

`av_long_seek.mp4` 是 Preview 音频 seek/refill 的 demux 结构 fixture：250 秒，
MPEG-4 Part 2 视频 1 fps、96×64、单一静态画面且**只有一个关键帧位于 0 秒**，
AAC-LC mono 音频 22 050 Hz / 8 kbit/s。音频内容不是静音也不是恒定音：每整秒在
440 Hz 与 660 Hz 之间交替，并叠加 3 秒周期的幅度包络，因此各窗口可以核对真实
样本与连续拼接。

它的用途是让“无关流是否参与解封装”可测量：视频只有 0 秒一个关键帧，任何按音频
Stream 的中后段 seek 都会把视频流退回 0 秒；若该会话仍启用视频流，`av_read_frame`
会先交出 0 秒到目标位置之间的全部视频包（数量随位置增长，220 秒约 222 个），
丢弃这些流后只交出目标音频窗口的包。它是低分辨率技术 fixture，不是编码质量素材。

重新生成：

```powershell
python -m pip install -e ".[media]"
python tests\fixtures\media\generate_audio_seek_fixture.py
```

当前规范 hash 为
`24a3f92cf3f8b447dbb9039d5c96c70b5c6ed05bbf116b7cce86a6fe5670b48b`。重新生成会改变
字节（编码器版本相关）；必须重跑 seek 回归并显式更新 `SHA256SUMS`。

## v0.11.2 offline export

`export_bt709_multistream.mp4` 是 4 秒、160×96 的严格 binding 与 audio phase
输入 fixture：物理 stream table 固定为 25 fps video 0、50 fps video 1、
44.1 kHz stereo audio 2、48 kHz stereo audio 3。两路视频明确写入 SDR BT.709
primaries/transfer/matrix、limited range、square-pixel、8-bit 4:2:0 metadata；每秒
首帧闪白，两路视频底色不同。两路音频每秒包含 40 ms、660 Hz marker。

`export_bt709_vfr.mp4` 是显式 VFR PTS 输入，呈现时刻为
`0, .04, .08, .16, .20, .24, .36, .40, .48, .60, .64, .80, .92` 秒，
并携带同一 BT.709 limited metadata。它用于证明 exporter 按真实 PTS 做 CFR
zero-order hold，而不是使用平均帧率索引。

`export_unspecified_hd_720p.mp4` 是2帧、1280×720、25 fps、video-only的
8-bit 4:2:0、SAR 1:1 fixture。它有意让primaries/transfer/matrix/range保持
FFmpeg `unspecified`，用于固定`STANDARD_H264_SDR_V2`的受限
`ASSUME_UNSPECIFIED_HD_BT709_LIMITED`路径；V1必须继续拒绝它。

`export_bt709_asymmetric.mp4` 与 `export_bt709_asymmetric_rotated.mp4` 是
`FXK-UC-002` 水平镜像的对像素证据 fixture：160×96、25 fps、6 帧，画面为三段
垂直色带 + 左对齐帧号与进度条（左右不对称，才能观察水平翻转），并显式写入
BT.709 primaries/transfer/matrix、limited range。后者额外带顺时针 90° 的 MP4
display matrix，用于“源已有旋转 + Crop + 镜像”的组合顺序证据。

以上五个导出/方向 fixture 均为脚本生成的 CC0 测试图形/音调，不是编码质量素材。
重新生成：

```powershell
python -m pip install -e ".[media]"
python tests\fixtures\media\generate_export_fixtures.py
python tests\fixtures\media\generate_export_orientation_fixtures.py
```

当前由 PyAV 17.1.0 / FFmpeg 8.1.1 生成，规范 hash 分别为
`1ee350b4ed53dce233defa67802b2d6c7797d243da41dd9f4565de7c8211264a`、
`c700668b054caec9b37b3746c1f7809a8fbda28693776d7710bc0d4526c18c46`和
`efd21cc271383aca1c20aaa5193016cf52020140291574df15991758c1b0dcf9`。

## SHA-256

`SHA256SUMS` 是提交二进制的规范清单：

```text
d81369da2673ac2de02a6c7b80ed2aa14959cb1004b004b41394378758294989  av_cfr_offset.mp4
24a3f92cf3f8b447dbb9039d5c96c70b5c6ed05bbf116b7cce86a6fe5670b48b  av_long_seek.mp4
f589507023e90c94f696e073ad220e9311b5d110f87075762e6ef4e4beaa863e  av_multistream.mp4
74e55038b3a0dcc61857d6183b25aa5b79918aaf1f9d7ed5300590e2ac8c962b  av_sync_preview.mp4
35d8ef548ad6903ff4670063e7ea2568ac914b0bec45f46f985c9180e60309df  export_bt709_asymmetric.mp4
070da247ffc140fc6f28df117bad7f652ee2ef95d759d213103bfa33a725cc23  export_bt709_asymmetric_rotated.mp4
1ee350b4ed53dce233defa67802b2d6c7797d243da41dd9f4565de7c8211264a  export_bt709_multistream.mp4
c700668b054caec9b37b3746c1f7809a8fbda28693776d7710bc0d4526c18c46  export_bt709_vfr.mp4
efd21cc271383aca1c20aaa5193016cf52020140291574df15991758c1b0dcf9  export_unspecified_hd_720p.mp4
b9e170ef743fbf7fd1c6ada62ba04eaf25f6e899e3a8451b2e3f0f7ee9a00ee7  preview_25fps.mp4
6652115bdec5904a0c1071d3c759a789329c9119973f77631d529e1a9048885d  video_only.mp4
ff877d22dbadc11262dae5afffc4ec10228767a63cb9e23c961af006879042b2  video_rotated.mp4
706f16ae50856d31167e162cf7248d98aaf97c0cc019bef4d003cfee19bcd5a4  video_vfr.mp4
```

当前Project JSON都由v0.10 writer生成，使用`project_relative` locator，
`expected_media_baseline`保持`null`，并由唯一v0.10 reader直接读取。只重建这些Project而
不重新编码媒体：

```powershell
python tests\fixtures\media\generate_project_fixtures.py
```

`preview_project.movix.json`覆盖三个裁剪 Clip、`0.6s..1.0s` gap、`1.4s`
相邻 Clip 切点，以及`0.2s..0.52s`上层视频覆盖。

## v0.9.4 桌面 sample Projects

- `linked_av_project.movix.json`是bound v0.10 sample：保留`av_multistream.mp4`的四条物理流，Timeline pair明确选择全局video index 2 / audio index 3，证明Core Stream ID与物理index分离。该文件还带有本地附加用户内容（额外Asset与其Media Track），批量生成脚本只产出其base，不要用脚本覆盖它。
- `linked_av_unbound_project.movix.json`是领域合法的unbound v0.10 sample：link/edit/history可正常工作，真实预览必须返回`media_binding_missing`，不能因容器中存在视频流而回退。
- 两个 JSON 都使用相对 URI；它们不是媒体二进制，不进入 `SHA256SUMS`。正式 bound smoke 命令为：

```powershell
movix tests\fixtures\media\linked_av_project.movix.json
```

## Independent audio product smoke

以下四个 Project 复用 `av_sync_preview.mp4` 的精确音频流，不新增媒体二进制：

- `audio_only_project.movix.json` 只有一项 Audio contribution，没有 Video Clip。
- `independent_audio_project.movix.json` 以未关联的独立 Audio Clip 覆盖一个视频节目。
- `av_sync_unlinked_project.movix.json` 与 `av_sync_preview_project.movix.json` 使用相同的
  Clip 时间、source mapping 与 Stream，以独立 Media Track/Clip 表达音频。
- `multi_audio_project.movix.json` 的两条 Audio Track 在 `2..4s` 重叠，形成
  多贡献节目音频；当前 Preview 与 Export 经同一共享 DSP 混合，通过 fresh preflight
  后可执行，未知或不兼容声道仍明确阻塞。

这四个 Project JSON 不进入 `SHA256SUMS`；媒体二进制仍由 `SHA256SUMS` 拥有。
生成 Project JSON 的命令仍为：

```powershell
python tests\fixtures\media\generate_project_fixtures.py
```

`audio_mix_controls_project.movix.json` 保留正式验收保存态：两条同名 A1 轨各有一个
Audio Element，额外 Element 为 -6 dB、源声道 0 送两侧，并已分离移动到 104/25 秒；
A2 为另一贡献。用于 Element 独立控制、Track 总电平和 meter 的正式入口验收。
同一 Clip 内多个 Element 的初始组合由音频控件自动回归单独构建；当前保存态不替代
该初始组合的人工验收。详细交互与实际确认范围见
[累计验收清单](../../manual_smoke/2026-10-18-product-followthrough.md)。
