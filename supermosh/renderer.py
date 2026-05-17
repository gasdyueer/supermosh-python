"""Timeline-to-video renderer.

Expands timeline segments into an ordered list of raw frame files, optionally
replaces I-frames with the next frame, concatenates the raw streams, and feeds
the result into ffmpeg for final encoding.
"""

import os
import time

from supermosh.logging_setup import get_logger
from supermosh.models import Segment, Settings, VideoInfo
from supermosh.preprocessor import _find_bin, _run

_log = get_logger("renderer")

# MPEG-4 Part 2 start codes.
_VOP_START = b"\x00\x00\x01\xb6"


def _extract_seq_headers(video: VideoInfo) -> bytes:
    """Extract sequence headers (VOS, VOL) from frame 0 of a video.

    Returns bytes from the start of frame 0 up to (but not including)
    the first VOP start code. These headers must be prepended whenever
    we start playing frames from this video to give the decoder context.
    """
    path = _get_raw_path(video, 0)
    with open(path, "rb") as f:
        data = f.read()

    idx = data.find(_VOP_START)
    if idx == -1:
        # No VOP found — return everything (shouldn't happen with valid Xvid).
        _log.warning("No VOP start code in frame 0 of %s", video.name)
        return data
    return data[:idx]


def _build_frame_list(
    segments: list[Segment],
    videos: dict[str, VideoInfo],
) -> list[tuple[str, int]]:
    """Expand segments into a flat ordered list of (video_name, frame_idx)."""
    frames: list[tuple[str, int]] = []
    for seg in segments:
        vi = videos.get(seg.video_name)
        if vi is None:
            raise KeyError(f"Unknown video '{seg.video_name}' in segment")
        # Clamp to valid range.
        frm = max(0, min(seg.from_frame, vi.frame_count - 1))
        to = max(frm + 1, min(seg.to_frame, vi.frame_count))
        for _ in range(max(1, seg.repeat)):
            for idx in range(frm, to):
                frames.append((seg.video_name, idx))
    return frames


def _get_raw_path(video: VideoInfo, frame_idx: int) -> str:
    """Return the path to a raw frame file for the given frame index."""
    return os.path.join(video.raw_dir, f"f_{frame_idx:04d}.raw")


def render(
    segments: list[Segment],
    videos: dict[str, VideoInfo],
    settings: Settings,
    output_path: str,
    work_dir: str,
) -> str:
    """Render the timeline to an output MP4 file."""
    t_total = time.monotonic()

    if not segments:
        raise ValueError("Timeline has no segments to render.")
    if not videos:
        raise ValueError("No videos available for rendering.")

    ffmpeg = _find_bin("ffmpeg")
    os.makedirs(work_dir, exist_ok=True)

    # 1. Expand timeline.
    t0 = time.monotonic()
    frame_list = _build_frame_list(segments, videos)
    _log.info(
        "[1/3] Expanded %d segments → %d frames in %.2fs",
        len(segments), len(frame_list), time.monotonic() - t0,
    )

    # 2. Concatenate raw frames.
    t0 = time.monotonic()
    combined_raw = os.path.join(work_dir, "combined.raw")
    iframe_removals, header_insertions = _write_combined(
        combined_raw, segments, videos, frame_list,
    )
    combined_size = os.path.getsize(combined_raw)
    parts = []
    if iframe_removals:
        parts.append(f"{iframe_removals} I-frames replaced")
    if header_insertions:
        parts.append(f"{header_insertions} seq-headers prepended")
    detail = f" ({', '.join(parts)})" if parts else ""
    _log.info(
        "[2/3] Concatenated raw → %s (%.1f MB) in %.2fs%s",
        combined_raw,
        combined_size / (1024 * 1024),
        time.monotonic() - t0,
        detail,
    )

    # 3. Encode to MP4.
    t0 = time.monotonic()
    _log.info("[3/3] Encoding to MP4 via libx264...")
    _run([
        ffmpeg, "-y",
        "-f", "m4v",
        "-r", str(settings.fps),
        "-i", combined_raw,
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "18",
        "-an",
        output_path,
    ])
    _log.info("[3/3] Encoding done in %.1fs", time.monotonic() - t0)

    elapsed = time.monotonic() - t_total
    _log.info("Rendered %s (%d frames, %.1fs total)", output_path, len(frame_list), elapsed)

    return os.path.abspath(output_path)


def _write_combined(
    combined_raw: str,
    segments: list[Segment],
    videos: dict[str, VideoInfo],
    frame_list: list[tuple[str, int]],
) -> tuple[int, int]:
    """Write concatenated raw frame data, handling I-frame removal.

    Prepends sequence headers (VOS/VOL) at the start and whenever the
    active video changes, so the decoder has valid context.

    Returns (iframes_replaced, header_insertions).
    """
    # Build lookup: video_name → set of frame indices to replace.
    iframe_removal: dict[str, set[int]] = {}
    for seg in segments:
        if not seg.remove_iframes:
            continue
        vi = videos.get(seg.video_name)
        if vi is None:
            continue
        removal_set = iframe_removal.setdefault(seg.video_name, set())
        for idx in vi.iframe_indices:
            if seg.from_frame <= idx < seg.to_frame:
                removal_set.add(idx)

    # Cache sequence headers per video (extracted from frame 0).
    seq_headers: dict[str, bytes] = {}

    replaced_count = 0
    header_insertions = 0
    prev_video: str | None = None

    with open(combined_raw, "wb") as out:
        for video_name, idx in frame_list:
            # Prepend sequence headers when switching videos.
            if video_name != prev_video:
                if video_name not in seq_headers:
                    seq_headers[video_name] = _extract_seq_headers(videos[video_name])
                hdr = seq_headers[video_name]
                if hdr:
                    out.write(hdr)
                    header_insertions += 1
                prev_video = video_name

            # Resolve source path (with I-frame substitution if enabled).
            if idx in iframe_removal.get(video_name, set()):
                vi = videos[video_name]
                next_idx = idx + 1
                if next_idx < vi.frame_count:
                    src = _get_raw_path(vi, next_idx)
                    replaced_count += 1
                else:
                    src = _get_raw_path(vi, idx)
            else:
                vi = videos[video_name]
                src = _get_raw_path(vi, idx)

            with open(src, "rb") as f:
                out.write(f.read())

    return replaced_count, header_insertions


def preview_frame(
    video: VideoInfo,
    frame_idx: int,
    output_path: str,
) -> str:
    """Extract a single frame as PNG for preview."""
    ffmpeg = _find_bin("ffmpeg")
    _log.debug("Extracting preview frame %d from %s", frame_idx, video.name)
    _run([
        ffmpeg, "-y",
        "-i", video.processed_path,
        "-vf", f"select=eq(n\\,{frame_idx})",
        "-vframes", "1",
        "-q:v", "2",
        output_path,
    ])
    return os.path.abspath(output_path)
