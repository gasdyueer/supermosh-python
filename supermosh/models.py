"""Data models for Supermosh Python."""

from dataclasses import dataclass, field


@dataclass
class VideoInfo:
    """Metadata for a preprocessed video."""
    name: str              # Unique identifier (whitespace-collapsed, deduplicated)
    file_path: str         # Original input file path
    processed_path: str    # Preprocessed temporary AVI path
    raw_dir: str           # Directory holding extracted .raw frame files
    frame_count: int       # Total frame count
    iframe_indices: list[int]  # 0-based I-frame indices
    fps: float = 30.0


@dataclass
class Segment:
    """A clip segment in the timeline."""
    video_name: str        # References VideoInfo.name
    from_frame: int        # Start frame index (inclusive)
    to_frame: int          # End frame index (exclusive, slice semantics)
    repeat: int = 1        # Repeat count
    remove_iframes: bool = False  # Whether to replace I-frames with the next frame


@dataclass
class Settings:
    """Global output settings."""
    width: int = 640
    height: int = 480
    fps: int = 30
