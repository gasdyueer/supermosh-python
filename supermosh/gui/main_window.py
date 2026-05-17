"""Main window: assembles Files, Timeline, and Render panels."""

import os
import shutil
import tempfile

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QSplitter,
    QStatusBar,
    QWidget,
    QVBoxLayout,
)

from supermosh.logging_setup import get_logger
from supermosh.gui.files_panel import FilesPanel
from supermosh.gui.render_panel import RenderPanel
from supermosh.gui.timeline_panel import TimelinePanel
from supermosh.models import Segment, Settings, VideoInfo

_log = get_logger("gui.main_window")


class MainWindow(QMainWindow):
    """Supermosh Python main application window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Supermosh Python")
        self.setMinimumSize(900, 600)

        self._videos: dict[str, VideoInfo] = {}
        self._segments: list[Segment] = []
        self._work_dir = tempfile.mkdtemp(prefix="supermosh_")
        _log.info("Work directory: %s", self._work_dir)

        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self._files_panel = FilesPanel()
        splitter.addWidget(self._files_panel)

        self._timeline_panel = TimelinePanel()
        splitter.addWidget(self._timeline_panel)

        self._render_panel = RenderPanel()
        splitter.addWidget(self._render_panel)

        splitter.setSizes([180, 280, 140])
        layout.addWidget(splitter, stretch=1)

        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)

        menu = self.menuBar()
        file_menu = menu.addMenu("&File")
        file_menu.addAction("&Upload Videos...", self._on_upload)
        file_menu.addSeparator()
        file_menu.addAction("&Exit", self.close)

    def _connect_signals(self) -> None:
        # Files panel → main window
        self._files_panel.video_added.connect(self._on_video_added)
        self._files_panel.video_removed.connect(self._on_video_removed)
        self._files_panel.reprocess_requested.connect(self._on_reprocess)

        # Override FilesPanel's upload button to use MainWindow's handler
        self._files_panel._upload_btn.clicked.connect(self._on_upload)

        # Timeline panel → main window
        self._timeline_panel.segments_changed.connect(self._on_segments_changed)

        # Override render panel's render button
        self._render_panel._render_btn.clicked.disconnect()
        self._render_panel._render_btn.clicked.connect(self._on_render_clicked)

    # ── File management ──────────────────────────────────────────────

    def _on_upload(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Video Files",
            "",
            "Videos (*.mp4 *.avi *.mov *.mkv *.webm *.flv *.wmv *.m4v *.3gp);;All Files (*)",
        )
        if not paths:
            return
        _log.info("Uploading %d file(s): %s", len(paths), [os.path.basename(p) for p in paths])
        self._files_panel.start_preprocess(
            file_paths=paths,
            settings=self._render_panel.settings(),
            work_dir=self._work_dir,
        )

    @Slot(VideoInfo)
    def _on_video_added(self, vi: VideoInfo) -> None:
        self._videos[vi.name] = vi
        self._timeline_panel.set_videos(self._videos)
        _log.info("Video added: %s (%d frames)", vi.name, vi.frame_count)
        self._status_bar.showMessage(
            f"Processed {vi.name} ({vi.frame_count} frames, "
            f"duration: {vi.frame_count / max(vi.fps, 1):.1f}s)"
        )

    @Slot(VideoInfo)
    def _on_video_removed(self, vi: VideoInfo) -> None:
        self._videos.pop(vi.name, None)
        self._timeline_panel.set_videos(self._videos)
        _log.info("Video removed: %s", vi.name)
        self._status_bar.showMessage(f"Removed {vi.name}")

    def _on_reprocess(self) -> None:
        """Reprocess all currently loaded videos."""
        paths = [vi.file_path for vi in self._videos.values()]
        if not paths:
            return
        _log.info("Reprocessing %d video(s)", len(paths))
        self._videos.clear()
        self._timeline_panel.set_videos(self._videos)
        self._files_panel.set_videos(self._videos)
        self._files_panel.start_preprocess(
            file_paths=paths,
            settings=self._render_panel.settings(),
            work_dir=self._work_dir,
        )

    # ── Timeline ─────────────────────────────────────────────────────

    @Slot(list)
    def _on_segments_changed(self, segments: list[Segment]) -> None:
        self._segments = list(segments)

    # ── Render ───────────────────────────────────────────────────────

    def _on_render_clicked(self) -> None:
        if not self._segments:
            self._status_bar.showMessage("No segments in timeline.")
            return
        if not self._videos:
            self._status_bar.showMessage("No videos loaded.")
            return

        for seg in self._segments:
            if seg.video_name not in self._videos:
                self._status_bar.showMessage(
                    f"Segment references unknown video '{seg.video_name}'."
                )
                return

        _log.info("Starting render: %d segments, %d videos", len(self._segments), len(self._videos))
        self._render_panel.start_render(
            segments=list(self._segments),
            videos=dict(self._videos),
            work_dir=self._work_dir,
        )

    def closeEvent(self, event) -> None:
        """Clean up temp directory on close."""
        _log.info("Closing — cleaning up %s", self._work_dir)
        try:
            if os.path.isdir(self._work_dir):
                shutil.rmtree(self._work_dir, ignore_errors=True)
        except Exception:
            pass
        super().closeEvent(event)
