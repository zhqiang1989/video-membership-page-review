"""Transcribe an audio file with an already installed local faster-whisper model."""
import argparse
from pathlib import Path
import wave


def timestamp(seconds):
    milliseconds = max(0, round(seconds * 1000))
    minutes, milliseconds = divmod(milliseconds, 60_000)
    hours, minutes = divmod(minutes, 60)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--model", type=Path, required=True, help="Local CTranslate2 model directory")
    parser.add_argument("--language", help="Language code, for example zh")
    parser.add_argument("--out", type=Path, required=True, help="New UTF-8 WebVTT file")
    args = parser.parse_args()
    if not args.audio.is_file():
        parser.error("audio file does not exist")
    if not (args.model / "model.bin").is_file():
        parser.error("--model must name a local model directory containing model.bin")
    if args.out.exists() or not args.out.parent.is_dir():
        parser.error("--out must be a new file in an existing directory")
    try:
        with wave.open(str(args.audio), "rb") as source:
            if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
                parser.error("use prepare_review.py --audio for a mono 16 kHz 16-bit PCM WAV")
            pcm = source.readframes(source.getnframes())
    except (wave.Error, EOFError, OSError) as exc:
        parser.error(f"could not read PCM WAV: {exc}")
    if not pcm:
        parser.error("audio file has no PCM samples")
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError:
        parser.error("install faster-whisper in the selected Python environment")
    model = WhisperModel(str(args.model.resolve()), device="cpu", compute_type="int8",
                         local_files_only=True)
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
    segments, _ = model.transcribe(samples, language=args.language, vad_filter=True)
    cues = []
    for segment in segments:
        content = " ".join(segment.text.split())
        if content:
            content = content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            cues.append(f"{timestamp(segment.start)} --> {timestamp(segment.end)}\n{content}")
    with args.out.open("x", encoding="utf-8", newline="\n") as output:
        output.write("WEBVTT\n\n")
        output.write("\n\n".join(cues))
        if cues:
            output.write("\n")


if __name__ == "__main__":
    main()
