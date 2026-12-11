"""FFmpeg and FFprobe async audio processing utilities."""

import asyncio
from pathlib import Path
import shutil


class AudioProcessingError(Exception):
    """Raised when ffmpeg/ffprobe processing fails."""


async def _run_cmd(args: list[str], timeout: int = 60) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.communicate()
        raise AudioProcessingError("Audio processing timed out")
    return proc.returncode or 0, stdout_b.decode(errors="replace"), stderr_b.decode(errors="replace")


async def get_audio_duration(file_path: str) -> float:
    """Return media duration in seconds using ffprobe."""
    code, stdout, stderr = await _run_cmd(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            file_path,
        ],
        timeout=20,
    )
    if code != 0:
        raise AudioProcessingError(f"ffprobe failed: {stderr.strip()}")
    try:
        return max(0.0, float(stdout.strip()))
    except ValueError:
        return 0.0


async def normalize_to_wav(input_path: str, output_wav: str, max_seconds: int = 90) -> str:
    """Convert any audio/video to mono 44.1 kHz normalized WAV capped at max_seconds."""
    code, _, stderr = await _run_cmd(
        [
            "ffmpeg",
            "-y",
            "-i",
            input_path,
            "-t",
            str(max_seconds),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "44100",
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-f",
            "wav",
            output_wav,
        ],
        timeout=90,
    )
    if code != 0:
        raise AudioProcessingError(f"ffmpeg normalize failed: {stderr[-300:]}")
    return output_wav


async def split_into_chunks(
    wav_path: str,
    output_dir: str,
    chunk_seconds: int = 20,
) -> list[str]:
    """Split normalized WAV into up to 3 chunks (start, middle, end) for robust fingerprinting."""
    duration = await get_audio_duration(wav_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if duration <= 0:
        return [wav_path]
    if duration <= chunk_seconds + 4:
        chunk0 = str(out_dir / "chunk_0.wav")
        shutil.copyfile(wav_path, chunk0)
        return [chunk0]

    offsets = [0.0]
    if duration > chunk_seconds * 2.2:
        offsets.append(max(0.0, (duration / 2.0) - (chunk_seconds / 2.0)))
    if duration > chunk_seconds * 1.3:
        offsets.append(max(0.0, duration - chunk_seconds))

    # Deduplicate close offsets
    unique_offsets: list[float] = []
    for off in offsets:
        if not any(abs(off - prev) < 5.0 for prev in unique_offsets):
            unique_offsets.append(off)

    chunks: list[str] = []
    for idx, start_sec in enumerate(unique_offsets):
        chunk_path = str(out_dir / f"chunk_{idx}.wav")
        code, _, _ = await _run_cmd(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{start_sec:.2f}",
                "-t",
                str(chunk_seconds),
                "-i",
                wav_path,
                "-ac",
                "1",
                "-ar",
                "44100",
                chunk_path,
            ],
            timeout=30,
        )
        if code == 0 and Path(chunk_path).exists() and Path(chunk_path).stat().st_size > 1000:
            chunks.append(chunk_path)

    return chunks or [wav_path]
