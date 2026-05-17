"""Video preprocessing via ffmpeg/ffprobe subprocess.

Converts input videos to Xvid AVI with a maximal GOP (only the first frame is
an I-frame, all others are P-frames), then extracts raw encoded frames for
later concatenation.
"""

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from supermosh.logging_setup import get_logger
from supermosh.models import VideoInfo

_log = get_logger("preprocessor")

# Locate ffmpeg/ffprobe binaries.
# Priority: env vars, then standard install directory, then PATH.
_FFMPEG_DIR = os.environ.get(
    "FFMPEG_DIR",
    r"C:\Program Files\FFmpeg\bin",
)


def _find_bin(name: str) -> str:
    """Resolve a binary name to a full path, preferring _FFMPEG_DIR."""
    exe = f"{name}.exe" if os.name == "nt" else name
    candidate = os.path.join(_FFMPEG_DIR, exe)
    if os.path.isfile(candidate):
        _log.debug("Found %s at %s", name, candidate)
        return candidate
    # Fall back to PATH lookup via `where`/`which`.
    try:
        result = subprocess.run(
            ["where" if os.name == "nt" else "which", name],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            found = result.stdout.strip().splitlines()[0]
            _log.debug("Found %s via PATH: %s", name, found)
            return found
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    raise FileNotFoundError(
        f"{name} not found. Set FFMPEG_DIR env var or add it to PATH."
    )


def _run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Run a subprocess, log the command and result, raise on non-zero exit."""
    _log.debug("Running: %s", " ".join(cmd))
    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, **kwargs)
    elapsed = time.monotonic() - t0

    if proc.returncode != 0:
        _log.error(
            "Command failed (%.1fs, rc=%d): %s\nstderr: %s",
            elapsed, proc.returncode, " ".join(cmd),
            proc.stderr[:2000] if proc.stderr else "(none)",
        )
        raise subprocess.CalledProcessError(
            proc.returncode, cmd,
            output=proc.stdout, stderr=proc.stderr,
        )
    _log.debug("Command OK (%.1fs): %s", elapsed, " ".join(cmd))
    return proc


def _make_unique_name(file_path: str) -> str:
    """Derive a unique video name from a file path.

    Uses the stem (filename without extension), collapses whitespace.
    Caller must de-duplicate across multiple files.
    """
    return re.sub(r"\s+", " ", Path(file_path).stem).strip()


def preprocess(
    file_path: str,
    work_dir: str,
    width: int = 640,
    height: int = 480,
    fps: int = 30,
    name: str | None = None,
) -> VideoInfo:
    """Preprocess a video for datamoshing.

    Args:
        file_path: Path to the input video file.
        work_dir: Directory for temporary/intermediate files.
        width, height: Output dimensions (aspect-ratio-preserving scale + pad).
        fps: Output frame rate.
        name: Override for the video name; derived from filename if None.

    Returns:
        VideoInfo with metadata about the preprocessed video.
    """
    t_total = time.monotonic()

    ffmpeg = _find_bin("ffmpeg")
    ffprobe = _find_bin("ffprobe")

    if name is None:
        name = _make_unique_name(file_path)

    safe_name = re.sub(r"[^a-zA-Z0-9_\-]", "_", name)
    os.makedirs(work_dir, exist_ok=True)

    processed_path = os.path.join(work_dir, f"{safe_name}.avi")
    raw_dir = os.path.join(work_dir, f"{safe_name}_raw")
    os.makedirs(raw_dir, exist_ok=True)

    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
    )

    _log.info("Preprocessing %s → %s (%dx%d@%dfps)", name, safe_name, width, height, fps)

    # 1. Re-encode to Xvid AVI.
    t0 = time.monotonic()
    _log.info("  [1/3] Encoding to Xvid AVI...")
    _run([
        ffmpeg, "-y",
        "-i", file_path,
        "-vf", vf,
        "-vcodec", "libxvid",
        "-g", "99999",
        "-bf", "0",
        "-q:v", "1", "-qmin", "1", "-qmax", "1",
        "-flags", "+qpel+mv4",
        "-an",
        "-r", str(fps),
        processed_path,
    ])
    _log.info("  [1/3] Done in %.1fs", time.monotonic() - t0)

    # 2. Detect I-frames via ffprobe.
    t0 = time.monotonic()
    _log.info("  [2/3] Detecting I-frames...")
    ffprobe_out = _run([
        ffprobe, "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "frame=pict_type",
        "-of", "csv",
        processed_path,
    ]).stdout

    frame_count = 0
    iframe_indices: list[int] = []
    for line in ffprobe_out.strip().splitlines():
        line = line.strip()
        if not line:
            continue
        pict_type = line.split(",")[-1].strip()
        if pict_type == "I":
            iframe_indices.append(frame_count)
        frame_count += 1

    _log.info(
        "  [2/3] Done in %.1fs — %d frames, %d I-frames at %s",
        time.monotonic() - t0,
        frame_count,
        len(iframe_indices),
        iframe_indices[:10] if len(iframe_indices) <= 10 else f"{iframe_indices[:10]}...",
    )

    # 3. Extract raw encoded frames.
    t0 = time.monotonic()
    _log.info("  [3/3] Extracting raw frames...")
    _run([
        ffmpeg, "-y",
        "-i", processed_path,
        "-vcodec", "copy",
        "-start_number", "0",
        os.path.join(raw_dir, "f_%04d.raw"),
    ])
    _log.info("  [3/3] Done in %.1fs", time.monotonic() - t0)

    # Verify extracted frame count matches.
    raw_files = sorted(
        f for f in os.listdir(raw_dir)
        if f.endswith(".raw")
    )
    if len(raw_files) != frame_count:
        raise RuntimeError(
            f"Frame count mismatch: ffprobe reported {frame_count} frames, "
            f"but {len(raw_files)} raw files were extracted."
        )

    elapsed = time.monotonic() - t_total
    _log.info(
        "Preprocessed %s: %d frames, %.1fs total",
        name, frame_count, elapsed,
    )

    return VideoInfo(
        name=name,
        file_path=os.path.abspath(file_path),
        processed_path=os.path.abspath(processed_path),
        raw_dir=os.path.abspath(raw_dir),
        frame_count=frame_count,
        iframe_indices=iframe_indices,
        fps=float(fps),
    )
