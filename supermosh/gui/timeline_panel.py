"""Timeline panel: segment table editor."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from supermosh.models import Segment, VideoInfo


class TimelinePanel(QGroupBox):
    """Table editor for datamosh timeline segments."""

    segments_changed = Signal(list)  # list[Segment]

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Timeline", parent)
        self._segments: list[Segment] = []
        self._videos: dict[str, VideoInfo] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # Add segment button row
        btn_row = QHBoxLayout()
        self._add_btn = QPushButton("Add Segment")
        self._add_btn.clicked.connect(self._on_add_segment)
        btn_row.addWidget(self._add_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # Table
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["#", "Video", "From", "To", "Repeat", ""])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        layout.addWidget(self._table, stretch=1)

        # Remove I-frames checkbox
        self._remove_iframes_cb = QCheckBox("Remove I-frames within each segment")
        self._remove_iframes_cb.toggled.connect(self._on_remove_iframes_toggled)
        layout.addWidget(self._remove_iframes_cb)

    def set_videos(self, videos: dict[str, VideoInfo]) -> None:
        self._videos = videos
        self._rebuild_table()

    def segments(self) -> list[Segment]:
        return list(self._segments)

    def set_segments(self, segments: list[Segment]) -> None:
        self._segments = list(segments)
        self._rebuild_table()

    def _on_add_segment(self) -> None:
        if not self._videos:
            return
        first_name = next(iter(self._videos))
        vi = self._videos[first_name]
        seg = Segment(
            video_name=first_name,
            from_frame=0,
            to_frame=min(vi.frame_count, 30),
            repeat=1,
            remove_iframes=self._remove_iframes_cb.isChecked(),
        )
        self._segments.append(seg)
        self._rebuild_table()
        self.segments_changed.emit(list(self._segments))

    def _on_remove_iframes_toggled(self, checked: bool) -> None:
        for seg in self._segments:
            seg.remove_iframes = checked
        self.segments_changed.emit(list(self._segments))

    def _rebuild_table(self) -> None:
        self._table.setRowCount(0)
        video_names = list(self._videos.keys())

        for row, seg in enumerate(self._segments):
            self._table.insertRow(row)

            # Column 0: row number
            idx_item = QTableWidgetItem(str(row))
            idx_item.setFlags(idx_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self._table.setItem(row, 0, idx_item)

            # Column 1: Video combo box
            combo = QComboBox()
            combo.addItems(video_names)
            if seg.video_name in video_names:
                combo.setCurrentText(seg.video_name)
            combo.currentTextChanged.connect(lambda text, r=row: self._on_video_changed(r, text))
            self._table.setCellWidget(row, 1, combo)

            # Column 2: From
            from_spin = QSpinBox()
            from_spin.setRange(0, 99999)
            from_spin.setValue(seg.from_frame)
            from_spin.valueChanged.connect(lambda val, r=row: self._on_from_changed(r, val))
            self._table.setCellWidget(row, 2, from_spin)

            # Column 3: To
            to_spin = QSpinBox()
            to_spin.setRange(1, 99999)
            to_spin.setValue(seg.to_frame)
            to_spin.valueChanged.connect(lambda val, r=row: self._on_to_changed(r, val))
            self._table.setCellWidget(row, 3, to_spin)

            # Column 4: Repeat
            rpt_spin = QSpinBox()
            rpt_spin.setRange(1, 999)
            rpt_spin.setValue(seg.repeat)
            rpt_spin.valueChanged.connect(lambda val, r=row: self._on_repeat_changed(r, val))
            self._table.setCellWidget(row, 4, rpt_spin)

            # Column 5: Up / Down / Delete buttons
            btn_widget = QWidget()
            btn_layout = QHBoxLayout(btn_widget)
            btn_layout.setContentsMargins(2, 2, 2, 2)
            btn_layout.setSpacing(2)

            up_btn = QPushButton("▲")
            up_btn.setFixedSize(28, 24)
            up_btn.setToolTip("Move up")
            up_btn.clicked.connect(lambda checked, r=row: self._on_move_up(r))
            btn_layout.addWidget(up_btn)

            down_btn = QPushButton("▼")
            down_btn.setFixedSize(28, 24)
            down_btn.setToolTip("Move down")
            down_btn.clicked.connect(lambda checked, r=row: self._on_move_down(r))
            btn_layout.addWidget(down_btn)

            del_btn = QPushButton("✕")
            del_btn.setFixedSize(28, 24)
            del_btn.setToolTip("Remove segment")
            del_btn.clicked.connect(lambda checked, r=row: self._on_delete(r))
            btn_layout.addWidget(del_btn)

            self._table.setCellWidget(row, 5, btn_widget)

    def _on_video_changed(self, row: int, text: str) -> None:
        if 0 <= row < len(self._segments):
            self._segments[row].video_name = text
            # Clamp to/from to the new video's frame count.
            vi = self._videos.get(text)
            if vi:
                if self._segments[row].to_frame > vi.frame_count:
                    self._segments[row].to_frame = vi.frame_count
                if self._segments[row].from_frame >= self._segments[row].to_frame:
                    self._segments[row].from_frame = max(0, self._segments[row].to_frame - 1)
            self._rebuild_table()
            self.segments_changed.emit(list(self._segments))

    def _on_from_changed(self, row: int, val: int) -> None:
        if 0 <= row < len(self._segments):
            self._segments[row].from_frame = val
            if val >= self._segments[row].to_frame:
                self._segments[row].to_frame = val + 1
                self._rebuild_table()
            self.segments_changed.emit(list(self._segments))

    def _on_to_changed(self, row: int, val: int) -> None:
        if 0 <= row < len(self._segments):
            self._segments[row].to_frame = val
            if val <= self._segments[row].from_frame:
                self._segments[row].from_frame = val - 1
                self._rebuild_table()
            self.segments_changed.emit(list(self._segments))

    def _on_repeat_changed(self, row: int, val: int) -> None:
        if 0 <= row < len(self._segments):
            self._segments[row].repeat = val
            self.segments_changed.emit(list(self._segments))

    def _on_move_up(self, row: int) -> None:
        if row <= 0:
            return
        self._segments[row], self._segments[row - 1] = self._segments[row - 1], self._segments[row]
        self._rebuild_table()
        self.segments_changed.emit(list(self._segments))

    def _on_move_down(self, row: int) -> None:
        if row >= len(self._segments) - 1:
            return
        self._segments[row], self._segments[row + 1] = self._segments[row + 1], self._segments[row]
        self._rebuild_table()
        self.segments_changed.emit(list(self._segments))

    def _on_delete(self, row: int) -> None:
        if 0 <= row < len(self._segments):
            del self._segments[row]
            self._rebuild_table()
            self.segments_changed.emit(list(self._segments))
