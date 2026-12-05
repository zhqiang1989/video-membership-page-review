#!/usr/bin/env python3
"""Extract local recording evidence for a video platform membership page review."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


TIME_PATTERN = re.compile(r"(?:[0-9]+:){0,2}[0-9]+(?:[.,][0-9]{1,3})?")
CUE_PATTERN = re.compile(r"(\S+)\s+-->\s+(\S+)(?:\s+.*)?")


def milliseconds(value):
    if not TIME_PATTERN.fullmatch(value):
        raise ValueError(f"Invalid time {value!r}. Use seconds or HH:MM:SS.mmm.")
    parts = value.split(":")
    seconds = Decimal(parts[-1].replace(",", "."))
    if len(parts) > 1:
        minutes = int(parts[-2])
        if seconds >= 60 or (len(parts) == 3 and minutes >= 60):
            raise ValueError(f"Invalid minutes or seconds in {value!r}.")
        seconds += minutes * 60
    if len(parts) == 3:
        seconds += int(parts[0]) * 3600
    return int(seconds * 1000)


def time_label(value):
    seconds, fraction = divmod(value, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02}.{fraction:03}"


def read_cues(path):
    suffix = path.suffix.lower()
    if suffix not in {".srt", ".vtt"}:
        raise ValueError("Transcript must be a timestamped UTF-8 SRT or WebVTT file.")
    source = path.read_text(encoding="utf-8-sig").strip("\n")
    blocks = re.split(r"\n[ \t]*\n", source)
    if suffix == ".vtt":
        header = blocks.pop(0).splitlines()
        if not header or not re.fullmatch(r"WEBVTT(?:[ \t].*)?", header[0]):
            raise ValueError("WebVTT transcript is missing the WEBVTT header.")
        if any(line.strip().startswith("X-TIMESTAMP-MAP") for line in header):
            raise ValueError("Export WebVTT on the local recording timeline without X-TIMESTAMP-MAP.")
        if any("-->" in line for line in header[1:]):
            raise ValueError("WebVTT header must be followed by a blank line before the first cue.")

    cues = []
    for block in blocks:
        lines = block.splitlines()
        if not lines or not block.strip():
            continue
        if suffix == ".vtt" and re.fullmatch(r"NOTE(?:[ \t].*)?|STYLE|REGION", lines[0]):
            continue
        timing_index = 0 if "-->" in lines[0] else 1
        match = None
        if timing_index < len(lines):
            match = CUE_PATTERN.fullmatch(lines[timing_index].strip())
        if match is None:
            raise ValueError(f"Transcript cue {len(cues) + 1} is missing a valid time range.")
        start, end = map(milliseconds, match.groups())
        if start >= end:
            raise ValueError(f"Transcript cue {len(cues) + 1} has a nonpositive duration.")
        cues.append({
            "cue_number": len(cues) + 1,
            "start_ms": start,
            "end_ms": end,
            "text": "\n".join(lines[timing_index + 1:]),
        })
    if not cues:
        raise ValueError("Transcript contains no timed cues.")
    return cues


def run_media_tool(tool, *arguments):
    result = subprocess.run(
        [tool, *map(str, arguments)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        detail = result.stderr.strip() or f"exit status {result.returncode}"
        raise ValueError(f"{Path(tool).stem} failed: {detail}")
    return result.stdout


def duration_ms(value):
    if not value or value == "N/A":
        return None
    return int(Decimal(value) * 1000)


def probe(ffprobe, recording):
    data = json.loads(run_media_tool(
        ffprobe, "-v", "error", "-protocol_whitelist", "file",
        "-show_entries", "format=duration:stream=codec_type,duration:stream_disposition=attached_pic",
        "-of", "json", "-i", recording,
    ))
    streams = data.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"
                  and not stream.get("disposition", {}).get("attached_pic")), None)
    audio = any(stream.get("codec_type") == "audio" for stream in streams)
    total = duration_ms(data.get("format", {}).get("duration"))
    return video, audio, total


def require_file(path):
    resolved = path.expanduser().resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"Expected a local file: {path}")
    return resolved


def ensure_output(path, label):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"No {label} was produced. Check the recording and choose a known playable time.")


def prepare(args):
    ffmpeg, ffprobe = map(shutil.which, ("ffmpeg", "ffprobe"))
    if not ffmpeg or not ffprobe:
        raise ValueError("Install FFmpeg and make both ffmpeg and ffprobe available on PATH.")

    recording = require_file(args.video)
    transcript = require_file(args.transcript) if args.transcript else None
    cues = read_cues(transcript) if transcript else []
    times = sorted({milliseconds(time) for time in args.at})
    context = milliseconds(args.context)
    video, has_audio, total = probe(ffprobe, recording)
    if times and video is None:
        raise ValueError("Recording has no playable video stream.")
    if args.audio and not has_audio:
        raise ValueError("Recording has no audio stream. Try screenshots without --audio.")
    video_duration = duration_ms(video.get("duration")) if video else None
    limit = video_duration if video_duration is not None else total
    if times and limit is not None and times[-1] >= limit:
        raise ValueError(f"Time {time_label(times[-1])} is outside the video duration {time_label(limit)}.")

    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    input_options = ["-hide_banner", "-loglevel", "error", "-nostdin", "-n", "-protocol_whitelist", "file"]
    manifest = {
        "schema_version": 1,
        "recording": recording.name,
        "recording_duration_ms": total,
        "video_duration_ms": video_duration,
        "transcript": transcript.name if transcript else None,
        "cue_context_ms": context,
        "audio": None,
        "frames": [],
    }
    if times:
        (out / "frames").mkdir()
    for time in times:
        label = time_label(time)
        relative = f"frames/{label.replace(':', '-')}.png"
        frame = out / relative
        run_media_tool(
            ffmpeg, *input_options, "-ss", label, "-i", recording, "-map", "0:V:0",
            "-frames:v", "1", "-c:v", "png", "-threads", "1", "-update", "1", frame,
        )
        ensure_output(frame, f"frame around {label}")
        manifest["frames"].append({
            "requested_ms": time,
            "requested_time": label,
            "file": relative,
            "nearby_cues": [cue for cue in cues
                            if cue["start_ms"] <= time + context and cue["end_ms"] > time - context],
        })
    if args.audio:
        audio = out / "audio.wav"
        run_media_tool(
            ffmpeg, *input_options, "-i", recording, "-map", "0:a:0", "-vn",
            "-af", "aresample=16000:async=1:first_pts=0", "-ac", "1", "-c:a", "pcm_s16le", audio,
        )
        ensure_output(audio, "audio file")
        manifest["audio"] = audio.name

    receipt = out / "evidence.json"
    receipt.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path, help="Local screen recording")
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--transcript", type=Path, help="UTF-8 timed SRT or WebVTT on the recording timeline")
    parser.add_argument("--at", action="append", default=[], help="Frame seek time, repeat for each screenshot")
    parser.add_argument("--context", default="2", help="Seconds of transcript context on each side (default 2)")
    parser.add_argument("--audio", action="store_true", help="Extract first audio track as PCM 16 kHz mono WAV")
    args = parser.parse_args()
    if not args.at and not args.audio:
        parser.error("provide --at or --audio")
    try:
        receipt = prepare(args)
    except (ValueError, OSError, ArithmeticError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(receipt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
