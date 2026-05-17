"""Render panel: output settings, render trigger, and progress."""

import os

from PySide6.QtCore import QThread, Signal, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from supermosh.logging_setup import get_logger
from supermosh.models import Segment, Settings, VideoInfo
from supermosh.renderer import render

_log = get_logger("gui.render_panel")
class RenderWorker(QThread):
    """Background thread for ffmpeg rendering."""

    progress_text = Signal(str)
    finished_ok = Signal(str)   # output_path
    error = Signal(str)

    def __init__(
        self,
        segments: list[Segment],
        videos: dict[str, VideoInfo],
        settings: Settings,
        output_path: str,
        work_dir: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._segments = segments
        self._videos = videos
        self._settings = settings
        self._output_path = output_path
        self._work_dir = work_dir

    def run(self) -> None:
        try:
            _log.info("Render worker starting: output=%s", self._output_path)
            self.progress_text.emit("Expanding timeline...")
            path = render(
                segments=self._segments,
                videos=self._videos,
                settings=self._settings,
                output_path=self._output_path,
                work_dir=self._work_dir,
            )
            _log.info("Render worker finished: %s", path)
            self.finished_ok.emit(path)
        except Exception as exc:
            _log.exception("Render worker failed")
            self.error.emit(str(exc))


class RenderPanel(QGroupBox):
    """Panel for output settings and rendering."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Rendering", parent)
        self._settings = Settings()
        self._worker: RenderWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Resolution row
        res_row = QHBoxLayout()
        res_row.addWidget(QLabel("Width:"))
        self._width_spin = QSpinBox()
        self._width_spin.setRange(64, 7680)
        self._width_spin.setValue(self._settings.width)
        self._width_spin.valueChanged.connect(self._on_settings_changed)
        res_row.addWidget(self._width_spin)

        res_row.addWidget(QLabel("×"))

        res_row.addWidget(QLabel("Height:"))
        self._height_spin = QSpinBox()
        self._height_spin.setRange(64, 4320)
        self._height_spin.setValue(self._settings.height)
        self._height_spin.valueChanged.connect(self._on_settings_changed)
        res_row.addWidget(self._height_spin)

        res_row.addWidget(QLabel("FPS:"))
        self._fps_spin = QSpinBox()
        self._fps_spin.setRange(1, 120)
        self._fps_spin.setValue(self._settings.fps)
        self._fps_spin.valueChanged.connect(self._on_settings_changed)
        res_row.addWidget(self._fps_spin)

        res_row.addStretch()
        layout.addLayout(res_row)

        # Preset buttons
        preset_row = QHBoxLayout()
        for label, w, h in [("480p", 854, 480), ("720p", 1280, 720), ("1080p", 1920, 1080)]:
            btn = QPushButton(label)
            btn.clicked.connect(lambda checked, ww=w, hh=h: self._set_resolution(ww, hh))
            preset_row.addWidget(btn)

        flip_btn = QPushButton("Flip")
        flip_btn.clicked.connect(self._flip_resolution)
        preset_row.addWidget(flip_btn)

        preset_row.addStretch()
        layout.addLayout(preset_row)

        # Render button + open output
        action_row = QHBoxLayout()
        self._render_btn = QPushButton("Render")
        self._render_btn.clicked.connect(self._on_render)
        action_row.addWidget(self._render_btn)

        self._open_btn = QPushButton("Open output file")
        self._open_btn.setEnabled(False)
        self._open_btn.clicked.connect(self._on_open_output)
        action_row.addWidget(self._open_btn)
        action_row.addStretch()
        layout.addLayout(action_row)

        # Progress bar + label
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)  # indeterminate
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        self._status_label = QLabel("")
        layout.addWidget(self._status_label)

        self._last_output: str = ""

    def settings(self) -> Settings:
        return Settings(
            width=self._width_spin.value(),
            height=self._height_spin.value(),
            fps=self._fps_spin.value(),
        )

    def set_settings(self, s: Settings) -> None:
        self._settings = s
        self._width_spin.blockSignals(True)
        self._height_spin.blockSignals(True)
        self._fps_spin.blockSignals(True)
        self._width_spin.setValue(s.width)
        self._height_spin.setValue(s.height)
        self._fps_spin.setValue(s.fps)
        self._width_spin.blockSignals(False)
        self._height_spin.blockSignals(False)
        self._fps_spin.blockSignals(False)

    def _on_settings_changed(self) -> None:
        self._settings.width = self._width_spin.value()
        self._settings.height = self._height_spin.value()
        self._settings.fps = self._fps_spin.value()

    def _set_resolution(self, w: int, h: int) -> None:
        self._width_spin.setValue(w)
        self._height_spin.setValue(h)

    def _flip_resolution(self) -> None:
        w = self._width_spin.value()
        h = self._height_spin.value()
        self._width_spin.setValue(h)
        self._height_spin.setValue(w)

    def _on_render(self) -> None:
        """Called from MainWindow which provides segments/videos/work_dir."""
        # This is a stub — actual render is triggered by MainWindow
        pass

    def start_render(
        self,
        segments: list[Segment],
        videos: dict[str, VideoInfo],
        work_dir: str,
    ) -> None:
        """Start rendering. Called by MainWindow."""
        output_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Rendered Video",
            "",
            "MP4 Video (*.mp4);;All Files (*)",
        )
        if not output_path:
            return

        settings = self.settings()

        self._render_btn.setEnabled(False)
        self._progress.setVisible(True)
        self._status_label.setText("Rendering...")

        self._worker = RenderWorker(
            segments=segments,
            videos=videos,
            settings=settings,
            output_path=output_path,
            work_dir=work_dir,
            parent=self,
        )
        self._worker.progress_text.connect(self._status_label.setText)
        self._worker.finished_ok.connect(self._on_render_done)
        self._worker.error.connect(self._on_render_error)
        self._worker.start()

    @Slot(str)
    def _on_render_done(self, path: str) -> None:
        self._last_output = path
        self._render_btn.setEnabled(True)
        self._progress.setVisible(False)
        self._status_label.setText(f"Done: {os.path.basename(path)}")
        self._open_btn.setEnabled(True)

    @Slot(str)
    def _on_render_error(self, msg: str) -> None:
        self._render_btn.setEnabled(True)
        self._progress.setVisible(False)
        self._status_label.setText(f"Error: {msg}")

    def _on_open_output(self) -> None:
        if self._last_output and os.path.isfile(self._last_output):
            os.startfile(self._last_output)
