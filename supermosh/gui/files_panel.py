"""Files panel: upload videos, monitor preprocessing progress."""

from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from supermosh.logging_setup import get_logger
from supermosh.models import Settings, VideoInfo
from supermosh.preprocessor import preprocess

# Role for storing video name in QListWidgetItem user data.
_NAME_ROLE = Qt.ItemDataRole.UserRole

_log = get_logger("gui.files_panel")


class PreprocessWorker(QThread):
    """Background thread that runs ffmpeg preprocessing on a list of files."""

    progress = Signal(int, int)          # (current, total)
    finished_one = Signal(VideoInfo)     # emitted per completed video
    error = Signal(str)                   # error message

    def __init__(
        self,
        file_paths: list[str],
        work_dir: str,
        settings: Settings,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._file_paths = file_paths
        self._work_dir = work_dir
        self._settings = settings

    def run(self) -> None:
        total = len(self._file_paths)
        _log.info("Preprocess worker starting: %d file(s)", total)
        for i, fp in enumerate(self._file_paths):
            self.progress.emit(i, total)
            try:
                vi = preprocess(
                    file_path=fp,
                    work_dir=self._work_dir,
                    width=self._settings.width,
                    height=self._settings.height,
                    fps=self._settings.fps,
                )
                self.finished_one.emit(vi)
            except Exception as exc:
                _log.exception("Preprocess failed for %s", Path(fp).name)
                self.error.emit(f"{Path(fp).name}: {exc}")
        _log.info("Preprocess worker finished: %d files", total)
        self.progress.emit(total, total)


class FilesPanel(QGroupBox):
    """Panel for uploading and managing input video files."""

    video_added = Signal(VideoInfo)
    video_removed = Signal(VideoInfo)   # emitted when a video is removed by user
    reprocess_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Files", parent)
        self._videos: dict[str, VideoInfo] = {}
        self._worker: PreprocessWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Top row: buttons
        btn_row = QHBoxLayout()
        self._upload_btn = QPushButton("Upload Videos")
        # Button is wired by MainWindow.
        btn_row.addWidget(self._upload_btn)

        self._reprocess_btn = QPushButton("Reprocess All")
        self._reprocess_btn.clicked.connect(self.reprocess_requested.emit)
        self._reprocess_btn.setEnabled(False)
        btn_row.addWidget(self._reprocess_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Video list
        self._list = QListWidget()
        self._list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        layout.addWidget(self._list, stretch=1)

        # Delete key shortcut on the list
        QShortcut(QKeySequence.StandardKey.Delete, self._list, activated=self._on_remove_selected)
        QShortcut(QKeySequence("Backspace"), self._list, activated=self._on_remove_selected)

        # Bottom row: remove button
        bottom_row = QHBoxLayout()
        self._remove_btn = QPushButton("Remove Selected")
        self._remove_btn.clicked.connect(self._on_remove_selected)
        self._remove_btn.setEnabled(False)
        bottom_row.addWidget(self._remove_btn)
        bottom_row.addStretch()
        layout.addLayout(bottom_row)

        # Progress bar
        self._progress = QProgressBar()
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        # Update remove button state when selection changes
        self._list.itemSelectionChanged.connect(self._update_remove_btn)

    def videos(self) -> dict[str, VideoInfo]:
        return dict(self._videos)

    def set_videos(self, videos: dict[str, VideoInfo]) -> None:
        self._videos = dict(videos)
        self._refresh_list()

    def start_preprocess(
        self,
        file_paths: list[str],
        settings: Settings,
        work_dir: str,
    ) -> None:
        """Called externally (e.g. from MainWindow) to start preprocessing."""
        _log.info("start_preprocess: %d file(s), work_dir=%s", len(file_paths), work_dir)
        self._upload_btn.setEnabled(False)
        self._reprocess_btn.setEnabled(False)
        self._progress.setVisible(True)
        self._progress.setValue(0)

        self._worker = PreprocessWorker(
            file_paths=file_paths,
            work_dir=work_dir,
            settings=settings,
            parent=self,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_one.connect(self._on_video_ready)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._on_done)
        self._worker.start()

    @Slot(int, int)
    def _on_progress(self, current: int, total: int) -> None:
        self._progress.setMaximum(total)
        self._progress.setValue(current)

    @Slot(VideoInfo)
    def _on_video_ready(self, vi: VideoInfo) -> None:
        # Deduplicate name: if name exists, append suffix.
        name = vi.name
        base = name
        counter = 2
        while name in self._videos:
            name = f"{base}_{counter}"
            counter += 1
        # We must not mutate the dataclass, so create a new one if name changed.
        if name != vi.name:
            vi = VideoInfo(
                name=name,
                file_path=vi.file_path,
                processed_path=vi.processed_path,
                raw_dir=vi.raw_dir,
                frame_count=vi.frame_count,
                iframe_indices=list(vi.iframe_indices),
                fps=vi.fps,
            )
        self._videos[vi.name] = vi
        self._refresh_list()
        self.video_added.emit(vi)
        self._update_remove_btn()

    @Slot(str)
    def _on_error(self, msg: str) -> None:
        item = QListWidgetItem(f"\u26a0 {msg}")
        item.setForeground(Qt.GlobalColor.red)
        self._list.addItem(item)

    @Slot()
    def _on_done(self) -> None:
        self._upload_btn.setEnabled(True)
        self._reprocess_btn.setEnabled(bool(self._videos))
        self._progress.setVisible(False)
        self._worker = None
        self._update_remove_btn()

    # ── Remove ───────────────────────────────────────────────────────

    def _on_remove_selected(self) -> None:
        """Remove all selected videos from the list."""
        removed: list[VideoInfo] = []
        for item in self._list.selectedItems():
            name = item.data(_NAME_ROLE)
            if name and name in self._videos:
                removed.append(self._videos.pop(name))

        self._refresh_list()
        self._update_remove_btn()

        if removed:
            _log.info("Removed %d video(s): %s", len(removed), [v.name for v in removed])
        for vi in removed:
            self.video_removed.emit(vi)

    def _update_remove_btn(self) -> None:
        self._remove_btn.setEnabled(
            bool(self._videos) and bool(self._list.selectedItems())
        )

    # ── List refresh ─────────────────────────────────────────────────

    def _refresh_list(self) -> None:
        self._list.clear()
        for vi in self._videos.values():
            duration = vi.frame_count / max(vi.fps, 1)
            text = (
                f"{vi.name} \u2192 "
                f"({duration:.2f}s, {vi.frame_count} frames, "
                f"{len(vi.iframe_indices)} I-frames)"
            )
            item = QListWidgetItem(text)
            item.setData(_NAME_ROLE, vi.name)
            self._list.addItem(item)
