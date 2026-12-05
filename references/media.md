# 录屏和字幕

准备 Python 3.10+、FFmpeg 和 ffprobe。让后两者在 PATH 可见。所有命令从技能目录运行。示例中的 `review-audio`、`review-frames` 和 `demo-frames` 应为空目录或尚未创建，可换成 Git 目录外的本机路径。

已有字幕时直接取帧。媒体相对时间接受秒数或 `HH:MM:SS.mmm`。工具保存逐帧 PNG 和 `evidence.json`，后者附上同时间附近的字幕。先短距离看画面实际发生了什么，再调整选帧位置。

```text
python scripts/prepare_review.py "demo/录屏口播示例.mp4" --transcript "demo/录屏口播示例.vtt" --at 3 --at 13 --at 22 --context 3 --out ../demo-frames
```

只有视频时，先用智能体现有的本地转写能力输出带时间的字幕，或先取单声道音轨。

```text
python scripts/prepare_review.py "待审录屏.mp4" --audio --out ../review-audio
```

可选的 `transcribe_local.py` 使用已安装的 `faster-whisper` 和已下载的 CTranslate2 模型目录，直接读取本地 WAV，并输出 UTF-8 VTT。依赖与模型由使用方按本机环境准备。以下命令以中文转写，省略 `--language` 时自动识别。

```text
python scripts/transcribe_local.py ../review-audio/audio.wav --model "本地模型目录" --language zh --out ../review-audio/speech.vtt
python scripts/prepare_review.py "待审录屏.mp4" --transcript ../review-audio/speech.vtt --at 00:08.5 --at 00:12 --out ../review-frames
```

原片经过截取或字幕导出采用其他起点时，先用一个明显动作核对时间轴。不能定位到动作就标明对齐缺口。受限素材仅用获准的本地处理环境。
