# v0.8.3 真实媒体 fixture

`preview_25fps.mp4` 是 Movix v0.8.3 桌面参考预览使用的自生成测试媒体：

- 160×96，25 fps CFR，50 帧，约 2 秒；
- MP4 容器、MPEG-4 Part 2 视频、无音频；
- 每帧包含两位帧号、变化色块和进度条；
- 不包含第三方素材，按 CC0-1.0 许可提供。

重新生成：

```powershell
python -m pip install -e ".[desktop-preview]"
python tests\fixtures\media\generate_preview_fixture.py
```

生成脚本使用 PyAV wheel 自带的 FFmpeg 编码能力，不依赖系统 `ffmpeg` 命令。提交文件的 SHA-256：

```text
b9e170ef743fbf7fd1c6ada62ba04eaf25f6e899e3a8451b2e3f0f7ee9a00ee7
```

`preview_project.movix.json` 使用相对 URI，并覆盖三个裁剪 Clip、`0.6s..1.0s` gap、`1.4s` 相邻 Clip 切点，以及 `0.2s..0.52s` 上层视频覆盖。相对 URI 只在桌面参考工具中按 Project JSON 所在目录解析，不构成 Core 或 Project JSON 的通用 URI 语义。
