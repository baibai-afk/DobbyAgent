from __future__ import annotations

import shutil
import subprocess
import uuid
from pathlib import Path

from agent.config import get_settings
from agent.media.llm_media import complete_vision


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def tesseract_available() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return True


def _frames_dir() -> Path:
    path = get_settings().resolve_workspace() / ".agent" / "media" / "frames"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _run_ffmpeg(args: list[str]) -> None:
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg not found. Install ffmpeg and ensure it is on PATH.")
    proc = subprocess.run(
        ["ffmpeg", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "ffmpeg failed").strip()
        raise RuntimeError(err[:500])


def extract_audio(video_path: Path) -> Path:
    out = _frames_dir() / f"audio-{uuid.uuid4().hex[:8]}.wav"
    _run_ffmpeg(["-y", "-i", str(video_path), "-vn", "-acodec", "pcm_s16le", str(out)])
    return out


def extract_keyframes(video_path: Path, n: int | None = None) -> list[Path]:
    settings = get_settings()
    count = n or settings.video_max_frames
    out_dir = _frames_dir() / f"vid-{uuid.uuid4().hex[:8]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = str(out_dir / "frame-%03d.jpg")
    _run_ffmpeg([
        "-y",
        "-i",
        str(video_path),
        "-vf",
        f"fps=1/{max(1, count)}",
        "-frames:v",
        str(count),
        pattern,
    ])
    frames = sorted(out_dir.glob("frame-*.jpg"))
    if not frames:
        _run_ffmpeg([
            "-y",
            "-i",
            str(video_path),
            "-vf",
            "select='eq(n\\,0)+eq(n\\,30)+eq(n\\,60)+eq(n\\,90)'",
            "-vsync",
            "vfr",
            pattern,
        ])
        frames = sorted(out_dir.glob("frame-*.jpg"))
    return frames


def transcribe_audio(path: Path) -> str:
    settings = get_settings()
    try:
        import litellm

        with path.open("rb") as handle:
            response = litellm.transcription(
                model=settings.stt_model,
                file=handle,
            )
        text = response.text if hasattr(response, "text") else response.get("text", "")
        return str(text).strip()
    except Exception as exc:
        raise RuntimeError(f"Speech transcription failed: {exc}") from exc


def ocr_image(path: Path) -> str:
    if tesseract_available():
        import pytesseract
        from PIL import Image

        text = pytesseract.image_to_string(Image.open(path))
        if text.strip():
            return text.strip()
    settings = get_settings()
    result = complete_vision(
        model=settings.effective_vision_model(),
        question="Extract all visible text from this image. Return plain text only.",
        image_paths=[path],
    )
    return result["content"].strip()


def analyze_video_frames(path: Path, question: str) -> str:
    settings = get_settings()
    frames = extract_keyframes(path)
    if not frames:
        raise RuntimeError("No frames extracted from video.")
    lines: list[str] = []
    for index, frame in enumerate(frames):
        result = complete_vision(
            model=settings.effective_vision_model(),
            question=question,
            image_paths=[frame],
        )
        lines.append(f"Frame {index + 1}: {result['content'].strip()}")
    return "\n".join(lines)
