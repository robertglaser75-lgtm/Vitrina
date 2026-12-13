"""Dual-Pane Transfer & Archiving View (Tab 3 of Vitrina).

Enables seamless transfer, copying, and moving of photos between
the local working station (PC/Laptop) and network storage (NAS / Family Album).

Features:
- Dual-pane layout: Left (Source) & Right (Destination).
- Identical hierarchical directory tree selection as in Culling (Tab 2) with photo counts (Total, RAW, JPG).
- Powerful filtering: File types (RAW, JPG, Videos), XMP edits, ratings, and instant text search.
- Multi-selection tools: Checkboxes, Single select, Multi-select, Select All, None, Invert.
- View modes: Detailed list view or visual thumbnail grid with adjustable sizes (Small, Medium, Large).
- Safe transfer actions: Copy / Move Selection, Copy / Move All.
- Full companion sidecar synchronization (.xmp) during copy and move operations.
"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
import hashlib
import os
from pathlib import Path
from typing import Counter as CounterType, Dict, List, Optional, Set, Tuple, Union

from PySide6.QtCore import (
    QAbstractTableModel, QEvent, QIdentityProxyModel, QModelIndex, QObject, QPoint, QRunnable,
    QSortFilterProxyModel, Qt, Signal, QSize, QStringListModel, QThreadPool, QTimer
)
from PySide6.QtGui import QActionGroup, QColor, QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QCompleter, QDialog, QDialogButtonBox, QFileDialog,
    QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListView, QMenu, QMessageBox,
    QProgressBar, QPushButton, QSizePolicy, QSplitter, QStackedWidget,
    QTableView, QVBoxLayout, QWidget
)

from core.config import AppConfig, COLOR_CATEGORIES
from core.drive_detector import format_size
from core.exif_reader import extract_metadata
from core.perf_tracker import perf_tracker
from core.xmp_sync import read_xmp_workflow_info
from gui_qt.styles.icons import (
    fit_pixmap_in_box, get_archive_icon, get_arrow_right_icon, get_camera_icon, get_check_all_icon,
    get_clear_icon, get_color_circle_icon, get_files_icon, get_filmstrip_icon, get_folder_icon,
    get_gear_icon, get_grid_icon, get_grid_large_icon, get_grid_small_icon,
    get_history_icon, get_invert_icon, get_list_icon, get_move_icon, get_no_color_circle_icon, get_no_star_icon,
    get_quick_icon, get_refresh_icon, get_rename_icon, get_search_icon, get_sort_icon,
    get_star_icon, get_swap_icon, get_tag_icon, get_tree_icon, get_uncheck_all_icon, get_video_icon
)
from gui_qt.views.culling_tree import CullingDirectoryTreeWidget
from gui_qt.widgets.paired_header import PairedHeaderView
from gui_qt.workers.thumb_worker import ThumbnailSignals, ThumbnailTask
from gui_qt.workers.transfer_worker import TransferWorker

RAW_EXTENSIONS = {".orf", ".rw2", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".pef"}
JPEG_EXTENSIONS = {".jpg", ".jpeg", ".jpe", ".jp2", ".j2k", ".jpx", ".png", ".webp", ".tif", ".tiff", ".heic"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".m4v"}
ALL_MEDIA_EXTENSIONS = RAW_EXTENSIONS | JPEG_EXTENSIONS | VIDEO_EXTENSIONS


def compute_file_sha256(file_path: Path, chunk_size: int = 2 * 1024 * 1024) -> str:
    """Computes SHA-256 hash of a file for exact bit-level matching."""
    hasher = hashlib.sha256()
    try:
        with open(file_path, "rb") as f:
            while chunk := f.read(chunk_size):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return ""


class ResponsiveComboBox(QComboBox):
    """QComboBox whose sizeHint fits full text, while minimumSizeHint allows shrinking to icon + arrow."""

    def minimumSizeHint(self) -> QSize:
        s = super().minimumSizeHint()
        icon_w = self.iconSize().width() if not self.iconSize().isEmpty() else 12
        return QSize(max(50, icon_w + 38), s.height())


class TransferColumnsDialog(QDialog):
    """Dialog for configuring visible columns and their visual order in the Transfer table view."""

    def __init__(self, columns_state: List[Dict[str, object]], default_columns: List[Tuple[int, str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Spalten & Reihenfolge anpassen")
        self.resize(340, 320)
        self._default_columns = default_columns

        layout = QVBoxLayout(self)
        lbl = QLabel("Spalten ein-/ausblenden und Reihenfolge per Buttons festlegen:")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(lbl)

        body = QHBoxLayout()
        self.list_widget = QListWidget()
        for entry in columns_state:
            item = QListWidgetItem(str(entry["label"]))
            item.setData(Qt.ItemDataRole.UserRole, entry["key"])
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if entry.get("visible", True) else Qt.CheckState.Unchecked)
            self.list_widget.addItem(item)
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)
        body.addWidget(self.list_widget, 1)

        btn_col = QVBoxLayout()
        self.btn_up = QPushButton("▲ Hoch")
        self.btn_up.clicked.connect(lambda: self._move_current(-1))
        btn_col.addWidget(self.btn_up)

        self.btn_down = QPushButton("▼ Runter")
        self.btn_down.clicked.connect(lambda: self._move_current(1))
        btn_col.addWidget(self.btn_down)

        btn_col.addStretch()

        self.btn_reset = QPushButton("Standard")
        self.btn_reset.clicked.connect(self._reset_defaults)
        btn_col.addWidget(self.btn_reset)
        body.addLayout(btn_col)
        layout.addLayout(body, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _move_current(self, delta: int):
        row = self.list_widget.currentRow()
        target = row + delta
        if row < 0 or target < 0 or target >= self.list_widget.count():
            return
        item = self.list_widget.takeItem(row)
        self.list_widget.insertItem(target, item)
        self.list_widget.setCurrentRow(target)

    def _reset_defaults(self):
        self.list_widget.clear()
        for _col_idx, key, label in self._default_columns:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list_widget.addItem(item)

    def get_columns_state(self) -> List[Dict[str, object]]:
        res = []
        any_visible = False
        for i in range(self.list_widget.count()):
            it = self.list_widget.item(i)
            vis = it.checkState() == Qt.CheckState.Checked
            if vis:
                any_visible = True
            res.append({"key": str(it.data(Qt.ItemDataRole.UserRole)), "visible": vis})
        if not any_visible and res:
            res[0]["visible"] = True
        return res


@dataclass
class TransferItem:
    """Represents a single media item in the transfer view."""
    path: Path
    name: str
    extension: str
    size: int
    mtime: float
    is_raw: bool
    is_jpeg: bool
    is_video: bool
    has_xmp: bool
    rating: int = 0
    workflow_status: str = ""
    color_label: str = ""

    @classmethod
    def from_path(
        cls,
        file_path: Path,
        stat_result: Optional[os.stat_result] = None,
        known_names: Optional[Set[str]] = None,
        read_xmp: bool = True,
    ) -> "TransferItem":
        ext = file_path.suffix.lower()
        if stat_result is not None:
            size = stat_result.st_size
            mtime = stat_result.st_mtime
        else:
            try:
                stat = file_path.stat()
                size = stat.st_size
                mtime = stat.st_mtime
            except OSError:
                size = 0
                mtime = 0.0

        is_raw = ext in RAW_EXTENSIONS
        is_jpeg = ext in JPEG_EXTENSIONS
        is_video = ext in VIDEO_EXTENSIONS

        # Sidecar and workflow status inspection
        has_xmp = False
        rating = 0
        wf_status = ""
        color_label = ""
        if known_names is not None:
            for cand_name in (f"{file_path.name}.xmp", f"{file_path.stem}.xmp"):
                key = cand_name.lower() if os.name == "nt" else cand_name
                if cand_name != file_path.name and key in known_names:
                    has_xmp = True
                    break
        else:
            xmp_candidates = [
                file_path.with_name(f"{file_path.name}.xmp"),
                file_path.with_suffix(".xmp")
            ]
            for sc in xmp_candidates:
                if sc != file_path and sc.exists():
                    has_xmp = True
                    break

        if has_xmp and read_xmp:
            try:
                info = read_xmp_workflow_info(file_path)
                rating = info.rating
                wf_status = info.workflow_status
                color_label = info.label
            except Exception:
                pass

        return cls(
            path=file_path,
            name=file_path.name,
            extension=ext,
            size=size,
            mtime=mtime,
            is_raw=is_raw,
            is_jpeg=is_jpeg,
            is_video=is_video,
            has_xmp=has_xmp,
            rating=rating,
            workflow_status=wf_status,
            color_label=color_label,
        )


class _TransferXmpSignals(QObject):
    xmp_ready = Signal(int, dict)


class _TransferXmpTask(QRunnable):
    """Reads XMP ratings and workflow statuses asynchronously in a thread pool."""

    def __init__(self, generation: int, paths: List[Path], signals: _TransferXmpSignals):
        super().__init__()
        self.generation = generation
        self.paths = paths
        self.signals = signals

    def run(self):
        updates: Dict[str, Tuple[int, str, str]] = {}

        def _read_one(p: Path) -> Tuple[str, Optional[Tuple[int, str, str]]]:
            try:
                info = read_xmp_workflow_info(p)
                return str(p), (info.rating, info.workflow_status, info.label)
            except Exception:
                return str(p), None

        workers = min(6, max(1, len(self.paths)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for key, res in pool.map(_read_one, self.paths):
                if res is not None:
                    updates[key] = res

        try:
            self.signals.xmp_ready.emit(self.generation, updates)
        except RuntimeError:
            pass


class TransferItemModel(QAbstractTableModel):
    """Lightweight table model backing both QTableView and QListView in TransferPaneWidget."""

    HEADERS = ["☐", "Dateiname", "Typ", "Größe", "Änderungsdatum", "Status / XMP"]
    ITEM_ROLE = Qt.ItemDataRole.UserRole + 1

    def __init__(self, pane: "TransferPaneWidget", parent=None):
        super().__init__(parent)
        self.pane = pane
        self.items: List[TransferItem] = []
        self._path_to_row: Dict[str, int] = {}
        self._all_checked_hdr: bool = False

    def set_items(self, items: List[TransferItem]):
        self.beginResetModel()
        self.items = list(items)
        self._path_to_row = {str(it.path): idx for idx, it in enumerate(self.items)}
        self.endResetModel()

    def set_all_checked_header(self, checked: bool):
        if self._all_checked_hdr != checked:
            self._all_checked_hdr = checked
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, 0)

    def refresh_all(self):
        if self.items:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.items) - 1, 5))

    def refresh_check_states(self):
        if self.items:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self.items) - 1, 0),
                [Qt.ItemDataRole.CheckStateRole],
            )

    def notify_thumbnail_updated(self, path_str: str):
        row = self._path_to_row.get(path_str)
        if row is not None and 0 <= row < len(self.items):
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [Qt.ItemDataRole.DecorationRole])

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else 6

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole and 0 <= section < len(self.HEADERS):
                if section == 0:
                    return "☑" if self._all_checked_hdr else "☐"
                return self.HEADERS[section]
            if role == Qt.ItemDataRole.ToolTipRole and section == 0:
                return "Alle sichtbaren Dateien auswählen / abwählen"
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if index.column() == 0:
            base |= Qt.ItemFlag.ItemIsUserCheckable
        return base

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = index.row()
        if row < 0 or row >= len(self.items):
            return None
        it = self.items[row]
        col = index.column()

        if role == Qt.ItemDataRole.UserRole:
            return str(it.path)
        if role == self.ITEM_ROLE:
            return it
        if role == Qt.ItemDataRole.CheckStateRole and col == 0:
            return Qt.CheckState.Checked if str(it.path) in self.pane._checked_paths else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return ""
            if col == 1:
                return it.name
            if col == 2:
                return "RAW" if it.is_raw else ("JPEG" if it.is_jpeg else ("Video" if it.is_video else it.extension))
            if col == 3:
                return format_size(it.size)
            if col == 4:
                return datetime.fromtimestamp(it.mtime).strftime("%d.%m.%Y %H:%M") if it.mtime else "-"
            if col == 5:
                parts = []
                if it.rating > 0:
                    parts.append("★" * it.rating)
                if it.color_label:
                    c_emoji = AppConfig.get_color_label_emoji(it.color_label)
                    c_disp = self.pane.config.get_color_label_display(it.color_label)
                    parts.append(f"{c_emoji} {c_disp}".strip())
                if it.has_xmp:
                    parts.append("[XMP/Bearb.]")
                return " ".join(parts) if parts else "SOOC"
        return None

    def setData(self, index: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if index.isValid() and index.column() == 0 and role == Qt.ItemDataRole.CheckStateRole:
            state = value if isinstance(value, Qt.CheckState) else Qt.CheckState(int(value))
            self.pane._on_source_check_toggled(index.row(), state)
            return True
        return False


class TransferFilterProxyModel(QSortFilterProxyModel):
    """Zero-allocation filter and sort proxy for TransferItemModel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._query: str = ""
        self._type_idx: int = 0
        self._status_key: str = "all"
        self._sel_ratings: Set[int] = set()
        self._sel_colors: Set[str] = set()
        self._sort_key: str = "name"

    def set_filter_params(self, query: str, type_idx: int, status_key: str, sel_ratings: Set[int], sel_colors: Set[str]):
        self._query = query
        self._type_idx = type_idx
        self._status_key = status_key
        self._sel_ratings = set(sel_ratings)
        self._sel_colors = set(sel_colors)
        self.invalidateFilter()

    def set_sort_params(self, sort_key: str, descending: bool):
        self._sort_key = sort_key
        order = Qt.SortOrder.DescendingOrder if descending else Qt.SortOrder.AscendingOrder
        self.sort(0, order)

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        src = self.sourceModel()
        if src is None:
            return True
        it: Optional[TransferItem] = src.index(source_row, 0, source_parent).data(TransferItemModel.ITEM_ROLE)
        if it is None:
            return False

        if self._query and self._query not in it.name.lower():
            return False

        t = self._type_idx
        if t == 1 and not it.is_raw:
            return False
        if t == 2 and not it.is_jpeg:
            return False
        if t == 3 and not (it.is_raw or it.is_jpeg):
            return False
        if t == 4 and not it.is_video:
            return False
        if t == 5 and not it.has_xmp:
            return False

        sk = self._status_key
        if sk == "edited" and not (it.has_xmp or it.workflow_status == "EDITED"):
            return False
        if sk == "sooc" and (it.has_xmp or it.workflow_status == "EDITED"):
            return False
        if sk.startswith("rating:"):
            if it.rating < int(sk.split(":", 1)[1]):
                return False
        elif sk.startswith("color:"):
            if it.color_label != sk.split(":", 1)[1]:
                return False

        if self._sel_ratings and it.rating not in self._sel_ratings:
            return False
        if self._sel_colors:
            match_none = ("NONE" in self._sel_colors and not it.color_label)
            if not match_none and it.color_label not in self._sel_colors:
                return False
        return True

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        l_it: Optional[TransferItem] = left.data(TransferItemModel.ITEM_ROLE)
        r_it: Optional[TransferItem] = right.data(TransferItemModel.ITEM_ROLE)
        if l_it is None or r_it is None:
            return False
        sk = self._sort_key
        if sk == "mtime":
            return (l_it.mtime, l_it.name.lower()) < (r_it.mtime, r_it.name.lower())
        if sk == "size":
            return (l_it.size, l_it.name.lower()) < (r_it.size, r_it.name.lower())
        if sk == "type":
            return (l_it.extension.lower(), l_it.name.lower()) < (r_it.extension.lower(), r_it.name.lower())
        if sk == "rating":
            return (l_it.rating, 1 if l_it.has_xmp else 0, l_it.name.lower()) < (r_it.rating, 1 if r_it.has_xmp else 0, r_it.name.lower())
        return l_it.name.lower() < r_it.name.lower()


class TransferGridProxyModel(QIdentityProxyModel):
    """Presents filtered TransferFilterProxyModel rows as checkable icon tiles for QListView."""

    def __init__(self, pane: "TransferPaneWidget", parent=None):
        super().__init__(parent)
        self.pane = pane

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable

    def data(self, proxyIndex: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not proxyIndex.isValid():
            return None
        src_idx = self.mapToSource(proxyIndex)
        it: Optional[TransferItem] = src_idx.data(TransferItemModel.ITEM_ROLE)
        if it is None:
            return None

        if role == Qt.ItemDataRole.DisplayRole:
            stars_str = ("★" * it.rating) + ("☆" * (5 - it.rating))
            c_emoji = AppConfig.get_color_label_emoji(it.color_label) if it.color_label else ""
            c_part = f" {c_emoji}" if c_emoji else ""
            return f"{it.name}\n{stars_str}{c_part} • {format_size(it.size)}"
        if role == Qt.ItemDataRole.ToolTipRole:
            stars_str = ("★" * it.rating) + ("☆" * (5 - it.rating))
            c_emoji = AppConfig.get_color_label_emoji(it.color_label) if it.color_label else ""
            c_tip = f"\nFarbe: {c_emoji} {self.pane.config.get_color_label_display(it.color_label)}" if it.color_label else ""
            return f"{it.name}\nBewertung: {stars_str} ({it.rating}/5){c_tip}\nGröße: {format_size(it.size)}"
        if role == Qt.ItemDataRole.DecorationRole:
            p_str = str(it.path)
            pix = self.pane._thumb_cache.get(p_str)
            if pix is not None:
                icon_dim = max(80, self.pane.list_grid.iconSize().width())
                return self.pane._get_boxed_icon(p_str, pix, icon_dim, self.pane._get_dpr())
            return self.pane._get_placeholder_icon()
        if role == Qt.ItemDataRole.SizeHintRole:
            return self.pane.list_grid.gridSize()
        return super().data(proxyIndex, role)

    def setData(self, proxyIndex: QModelIndex, value, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if proxyIndex.isValid() and role == Qt.ItemDataRole.CheckStateRole:
            src_idx = self.mapToSource(proxyIndex)
            src = self.sourceModel()
            if src is not None:
                return src.setData(src_idx.siblingAtColumn(0), value, role)
        return super().setData(proxyIndex, value, role)


class TransferPaneWidget(QWidget):
    """File browser pane with hierarchical directory tree, filtering, view modes, and selection tools."""

    folder_changed = Signal(str)
    selection_changed = Signal()

    THUMB_SIZES = {
        "Klein (80px)": 80,
        "Mittel (140px)": 140,
        "Groß (200px)": 200,
    }
    TABLE_COLUMNS: List[Tuple[int, str, str]] = [
        (1, "name", "Dateiname"),
        (2, "type", "Typ"),
        (3, "size", "Größe"),
        (4, "mtime", "Änderungsdatum"),
        (5, "status", "Status / XMP"),
    ]

    def __init__(self, title: str, is_source: bool, config: AppConfig, parent=None):
        super().__init__(parent)
        self.title_text = title
        self.is_source = is_source
        self.config = config
        self.current_folder: Optional[Path] = None
        self._checked_paths: Set[str] = set()
        self._last_checked_row: Optional[int] = None
        self._thumb_cache: Dict[str, QPixmap] = {}
        self._thumb_cache_req_dim: Dict[str, int] = {}
        self._boxed_icon_cache: Dict[Tuple[str, int, float], QIcon] = {}
        self._pending_thumb_paths: Set[str] = set()
        self._search_debounce_timer = QTimer(self)
        self._search_debounce_timer.setSingleShot(True)
        self._search_debounce_timer.setInterval(80)
        self._search_debounce_timer.timeout.connect(self.apply_filter)
        self._last_tree_width: int = 190
        self._last_files_width: int = 420
        self._show_files: bool = True

        self.source_model = TransferItemModel(self, self)
        self.proxy_model = TransferFilterProxyModel(self)
        self.proxy_model.setSourceModel(self.source_model)
        self.grid_proxy_model = TransferGridProxyModel(self, self)
        self.grid_proxy_model.setSourceModel(self.proxy_model)

        self._thumb_signals = ThumbnailSignals()
        self._thumb_signals.thumbnail_ready.connect(self._on_thumbnail_ready)
        self._refresh_gen: int = 0
        self._xmp_signals = _TransferXmpSignals(self)
        self._xmp_signals.xmp_ready.connect(self._on_xmp_loaded)

        self._init_ui()

    @property
    def all_items(self) -> List[TransferItem]:
        return self.source_model.items

    @all_items.setter
    def all_items(self, items: List[TransferItem]):
        self.source_model.set_items(items)

    @property
    def filtered_items(self) -> List[TransferItem]:
        rows = self.proxy_model.rowCount()
        res: List[TransferItem] = []
        for r in range(rows):
            it = self.proxy_model.index(r, 0).data(TransferItemModel.ITEM_ROLE)
            if it is not None:
                res.append(it)
        return res

    @filtered_items.setter
    def filtered_items(self, items: List[TransferItem]):
        # Kept for backwards compatibility; proxy_model computes filtered_items dynamically.
        if not self.source_model.items and items:
            self.source_model.set_items(items)

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(2, 2, 2, 2)
        main_layout.setSpacing(4)

        # Top Active Folder Header Card (Always visible above splitter so Tree & Files toggles remain accessible)
        folder_card = QFrame()
        folder_card.setObjectName("folderCard")
        f_card_layout = QHBoxLayout(folder_card)
        f_card_layout.setContentsMargins(6, 3, 6, 3)
        f_card_layout.setSpacing(4)

        self.lbl_folder_header = QLabel("<b>Kein Ordner gewählt</b>")
        self.lbl_folder_header.setVisible(False)

        self.edit_address = QLineEdit()
        self.edit_address.setObjectName("transferAddressBar")
        self.edit_address.setPlaceholderText("Ordnerpfad eingeben und Enter drücken...")
        self.edit_address.setToolTip("Aktueller Ordnerpfad (zum Öffnen Pfad eingeben und Enter drücken)")
        self.edit_address.setStyleSheet("color: #38bdf8; font-size: 11px; font-weight: 600;")
        self._address_completer_model = QStringListModel(self)
        self._address_completer = QCompleter(self._address_completer_model, self)
        self._address_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._address_completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self._address_completer.activated[str].connect(self._on_address_completer_activated)
        self.edit_address.setCompleter(self._address_completer)
        self.edit_address.textEdited.connect(self._update_address_completions)
        self.edit_address.returnPressed.connect(self._on_address_entered)
        self.edit_address.editingFinished.connect(self._on_address_editing_finished)
        f_card_layout.addWidget(self.edit_address, stretch=1)

        self.btn_toggle_tree = QPushButton("Baum")
        self.btn_toggle_tree.setObjectName("toggleNavBtn")
        self.btn_toggle_tree.setIcon(get_tree_icon("#d4d4d8", 12))
        self.btn_toggle_tree.setIconSize(QSize(12, 12))
        self.btn_toggle_tree.setToolTip("Verzeichnisbaum links ein- oder ausblenden")
        self.btn_toggle_tree.setCheckable(True)
        self.btn_toggle_tree.setChecked(True)
        self.btn_toggle_tree.clicked.connect(self._on_toggle_tree_clicked)
        f_card_layout.addWidget(self.btn_toggle_tree)

        self.btn_toggle_files = QPushButton("Dateien")
        self.btn_toggle_files.setObjectName("toggleNavBtn")
        self.btn_toggle_files.setIcon(get_files_icon("#cbd5e1", 12))
        self.btn_toggle_files.setIconSize(QSize(12, 12))
        self.btn_toggle_files.setToolTip("Anzeige der Dateien in den Ordnern ein- oder ausschalten")
        self.btn_toggle_files.setCheckable(True)
        self.btn_toggle_files.setChecked(True)
        self.btn_toggle_files.clicked.connect(self._on_toggle_files_clicked)
        f_card_layout.addWidget(self.btn_toggle_files)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_refresh_icon("#cbd5e1", 13))
        self.btn_refresh.setIconSize(QSize(13, 13))
        self.btn_refresh.setFixedSize(26, 22)
        self.btn_refresh.setToolTip("Ordnerinhalt neu laden")
        self.btn_refresh.clicked.connect(self.refresh)
        f_card_layout.addWidget(self.btn_refresh)

        self.btn_change_root = QPushButton()
        self.btn_change_root.setIcon(get_folder_icon("#38bdf8", 13))
        self.btn_change_root.setIconSize(QSize(13, 13))
        self.btn_change_root.setFixedSize(26, 22)
        self.btn_change_root.setToolTip("Einstiegspunkt wählen / ändern...")
        self.btn_change_root.clicked.connect(lambda: self.tree_widget._on_choose_root_clicked())
        f_card_layout.addWidget(self.btn_change_root)

        # Quick access menu button
        self.btn_quick = QPushButton()
        self.btn_quick.setIcon(get_quick_icon("#fbbf24", 13))
        self.btn_quick.setIconSize(QSize(13, 13))
        self.btn_quick.setToolTip("Schnellzugriff auf bekannte Ordner")
        self.btn_quick.setFixedSize(26, 22)
        self.btn_quick.clicked.connect(self._show_quick_menu)
        f_card_layout.addWidget(self.btn_quick)

        # Three-dots menu for table columns & order
        self.btn_more_menu = QPushButton("⋮")
        self.btn_more_menu.setObjectName("compactToolBtn")
        self.btn_more_menu.setFixedSize(26, 22)
        self.btn_more_menu.setStyleSheet("font-size: 14px; font-weight: bold;")
        self.btn_more_menu.setToolTip("Spalten & Reihenfolge der Listenansicht konfigurieren")
        self.btn_more_menu.clicked.connect(self._show_columns_config_menu)
        f_card_layout.addWidget(self.btn_more_menu)

        main_layout.addWidget(folder_card)

        # Horizontal Splitter: Left = Verzeichnisbaum (Tree Widget), Right = Photo / File Content
        self.pane_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.pane_splitter.setChildrenCollapsible(False)
        self.pane_splitter.setHandleWidth(6)
        self.pane_splitter.splitterMoved.connect(self._on_splitter_moved)

        # 1. Directory Tree Widget on Left side (Identical to Culling / Tab 2)
        tree_title = f"VERZEICHNISSE ({'QUELLE' if self.is_source else 'ZIEL / NAS'})"
        root_key = "transfer_source_dir" if self.is_source else "transfer_target_dir"
        default_root = None
        if not self.is_source:
            if self.config.nas_archive_dir and Path(self.config.nas_archive_dir).exists():
                default_root = Path(self.config.nas_archive_dir)
            elif self.config.family_album_dir and Path(self.config.family_album_dir).exists():
                default_root = Path(self.config.family_album_dir)
        else:
            if self.config.culling_root_folder and Path(self.config.culling_root_folder).exists():
                default_root = Path(self.config.culling_root_folder)
            elif self.config.target_dir and Path(self.config.target_dir).exists():
                default_root = Path(self.config.target_dir)

        self.tree_widget = CullingDirectoryTreeWidget(
            config=self.config,
            parent=self,
            title=tree_title,
            config_root_key=root_key,
            default_root=default_root,
            show_collapse_btn=True,
            show_change_root_btn=False,
        )
        self.tree_widget.setMinimumWidth(120)
        self.tree_widget.folder_selected.connect(self.load_folder)
        self.tree_widget.root_changed.connect(self._on_tree_root_changed)
        self.tree_widget.merge_requested.connect(self._open_merge_folders_dialog)
        self.tree_widget.root_changed.connect(self._update_entry_point_tooltip)
        self._update_entry_point_tooltip(self.tree_widget.root_path)
        self.tree_widget.collapse_panel_requested.connect(self._toggle_tree_visibility)
        self.pane_splitter.addWidget(self.tree_widget)

        # 2. Files Container: Compact 2-Row Filter/Sort/View Toolbar + View Stack
        self.files_container = QWidget()
        self.files_container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.files_container.setMinimumWidth(160)
        self.files_container.installEventFilter(self)
        content_layout = QVBoxLayout(self.files_container)
        content_layout.setContentsMargins(2, 2, 2, 2)
        content_layout.setSpacing(4)

        filter_card = QFrame()
        self.filter_card = filter_card
        filter_card.setObjectName("filterCard")
        filter_layout = QVBoxLayout(filter_card)
        filter_layout.setContentsMargins(5, 4, 5, 4)
        filter_layout.setSpacing(4)

        # Row 1: Search, Type Filter, Status Filter, Clear
        f_row1 = QHBoxLayout()
        f_row1.setSpacing(4)

        self.edit_search = QLineEdit()
        self.edit_search.setMinimumWidth(40)
        self.edit_search.setPlaceholderText("Dateiname filtern...")
        self.edit_search.textChanged.connect(lambda _: self._search_debounce_timer.start())
        self.edit_search.returnPressed.connect(self._flush_search_filter)
        f_row1.addWidget(self.edit_search, 1)

        self.combo_type = ResponsiveComboBox()
        self.combo_type.setToolTip("Dateiformat: Alle Medien")
        self.combo_type.addItem(get_files_icon(size=12), "Alle Medien")
        self.combo_type.addItem(get_filmstrip_icon("#f43f5e", 12), "Nur RAW")
        self.combo_type.addItem(get_camera_icon("#38bdf8", 12), "Nur JPG")
        self.combo_type.addItem(get_swap_icon("#a855f7", 12), "RAW + JPG")
        self.combo_type.addItem(get_video_icon("#10b981", 12), "Nur Videos")
        self.combo_type.addItem(get_tag_icon("#fbbf24", 12), "Mit XMP")
        self.combo_type.currentTextChanged.connect(lambda t: self.combo_type.setToolTip(f"Dateiformat: {t}"))
        self.combo_type.currentIndexChanged.connect(self.apply_filter)
        f_row1.addWidget(self.combo_type)

        self.combo_status = ResponsiveComboBox()
        self.combo_status.setToolTip("Bearbeitungsstatus: Alle Status")
        self.combo_status.addItem(get_check_all_icon("#94a3b8", 12), "Alle Status", "all")
        self.combo_status.addItem(get_check_all_icon("#10b981", 12), "Bearbeitet", "edited")
        self.combo_status.addItem(get_camera_icon("#38bdf8", 12), "SOOC", "sooc")
        for stars in range(1, 6):
            label = f"Bewertet ({stars}★)" if stars == 5 else f"Bewertet ({stars}★+)"
            self.combo_status.addItem(get_star_icon(True, color="#fbbf24", size=12), label, f"rating:{stars}")
        for c_key, _, _, c_hex, c_emoji in COLOR_CATEGORIES:
            self.combo_status.addItem(get_tag_icon(c_hex, 12), f"{c_emoji} {self.config.get_color_label_display(c_key)}", f"color:{c_key}")
        self.combo_status.currentTextChanged.connect(lambda t: self.combo_status.setToolTip(f"Bearbeitungsstatus: {t}"))
        self.combo_status.currentIndexChanged.connect(self.apply_filter)
        f_row1.addWidget(self.combo_status)

        btn_clear_filter = QPushButton()
        btn_clear_filter.setObjectName("compactToolBtn")
        btn_clear_filter.setIcon(get_clear_icon("#94a3b8", 12))
        btn_clear_filter.setIconSize(QSize(12, 12))
        btn_clear_filter.setToolTip("Filter zurücksetzen")
        btn_clear_filter.setFixedSize(28, 24)
        btn_clear_filter.clicked.connect(self._clear_filters)
        f_row1.addWidget(btn_clear_filter)

        filter_layout.addLayout(f_row1)

        # Row 1b: Visual Multi-Select Star & Color Circle Filters (combinable with AND)
        f_row_meta = QHBoxLayout()
        f_row_meta.setSpacing(3)

        self.rating_buttons: Dict[int, QPushButton] = {}
        for r_val in range(0, 6):
            btn = QPushButton()
            btn.setObjectName("cullingFilterToggleBtn")
            btn.setCheckable(True)
            btn.setChecked(False)
            btn.setFixedSize(24, 22)
            btn.setIconSize(QSize(14, 14))
            btn.setToolTip("Ohne Stern (0★)" if r_val == 0 else f"{r_val} Stern" if r_val == 1 else f"{r_val} Sterne")
            btn.toggled.connect(self._on_filter_toggle_changed)
            f_row_meta.addWidget(btn)
            self.rating_buttons[r_val] = btn

        f_row_meta.addSpacing(6)

        self.color_buttons: Dict[str, QPushButton] = {}
        self._color_hex_map: Dict[str, str] = {k: hx for k, _, _, hx, _ in COLOR_CATEGORIES}
        self._color_hex_map.update({"Yellow": "#eab308", "Purple": "#a855f7"})
        color_order = [("NONE", "Ohne Farblabel", "#94a3b8")] + [(k, name, hx) for k, name, _, hx, _ in COLOR_CATEGORIES] + [
            ("Yellow", "Gelb", "#eab308"),
            ("Purple", "Lila", "#a855f7"),
        ]
        for c_key, c_name, _ in color_order:
            btn = QPushButton()
            btn.setObjectName("cullingFilterToggleBtn")
            btn.setCheckable(True)
            btn.setChecked(False)
            btn.setFixedSize(24, 22)
            btn.setIconSize(QSize(14, 14))
            btn.setToolTip(c_name)
            btn.toggled.connect(self._on_filter_toggle_changed)
            f_row_meta.addWidget(btn)
            self.color_buttons[c_key] = btn

        f_row_meta.addStretch()
        self._sync_filter_toggle_icons()

        filter_layout.addLayout(f_row_meta)

        # Row 2: Compact Icon Selection Tools + Counter + Sort + View Mode Dropdown
        f_row2 = QHBoxLayout()
        f_row2.setSpacing(4)

        btn_sel_all = QPushButton()
        btn_sel_all.setObjectName("compactToolBtn")
        btn_sel_all.setIcon(get_check_all_icon("#38bdf8", 13))
        btn_sel_all.setIconSize(QSize(13, 13))
        btn_sel_all.setFixedSize(28, 24)
        btn_sel_all.setToolTip("Alle sichtbaren Dateien markieren")
        btn_sel_all.clicked.connect(self.select_all)
        f_row2.addWidget(btn_sel_all)

        btn_sel_none = QPushButton()
        btn_sel_none.setObjectName("compactToolBtn")
        btn_sel_none.setIcon(get_uncheck_all_icon("#94a3b8", 13))
        btn_sel_none.setIconSize(QSize(13, 13))
        btn_sel_none.setFixedSize(28, 24)
        btn_sel_none.setToolTip("Auswahl aufheben")
        btn_sel_none.clicked.connect(self.select_none)
        f_row2.addWidget(btn_sel_none)

        btn_sel_inv = QPushButton()
        btn_sel_inv.setObjectName("compactToolBtn")
        btn_sel_inv.setIcon(get_invert_icon("#cbd5e1", 13))
        btn_sel_inv.setIconSize(QSize(13, 13))
        btn_sel_inv.setFixedSize(28, 24)
        btn_sel_inv.setToolTip("Auswahl umkehren")
        btn_sel_inv.clicked.connect(self.invert_selection)
        f_row2.addWidget(btn_sel_inv)

        self.lbl_sel_count = QLabel("0/0 (0 B)")
        self.lbl_sel_count.setMinimumWidth(0)
        self.lbl_sel_count.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_sel_count.setToolTip("0 von 0 markiert (0 B)")
        self.lbl_sel_count.setStyleSheet("color: #94a3b8; font-size: 10px;")
        f_row2.addWidget(self.lbl_sel_count, 1)

        self.btn_rename = QPushButton()
        self.btn_rename.setObjectName("compactToolBtn")
        self.btn_rename.setIcon(get_rename_icon(size=14))
        self.btn_rename.setIconSize(QSize(14, 14))
        self.btn_rename.setFixedSize(28, 24)
        self.btn_rename.setToolTip("Umbenennen — Alle markierten Dateien nach Muster umbenennen (wie beim Import)")
        self.btn_rename.clicked.connect(self._open_rename_dialog)
        f_row2.addWidget(self.btn_rename)

        self.combo_sort = ResponsiveComboBox()
        self.combo_sort.setToolTip("Sortierung: Name")
        self.combo_sort.addItem(get_tag_icon(size=12), "Name", "name")
        self.combo_sort.addItem(get_history_icon(size=12), "Datum", "mtime")
        self.combo_sort.addItem(get_archive_icon(size=12), "Größe", "size")
        self.combo_sort.addItem(get_filmstrip_icon(size=12), "Dateityp", "type")
        self.combo_sort.addItem(get_star_icon(1, color="#fbbf24", size=12), "Bewertung", "rating")
        self.combo_sort.currentTextChanged.connect(lambda t: self.combo_sort.setToolTip(f"Sortierung: {t}"))
        self.combo_sort.currentIndexChanged.connect(self._on_sort_key_changed)
        f_row2.addWidget(self.combo_sort)

        self.btn_sort_dir = QPushButton()
        self.btn_sort_dir.setObjectName("compactToolBtn")
        self.btn_sort_dir.setIcon(get_sort_icon(False, "#cbd5e1", 13))
        self.btn_sort_dir.setIconSize(QSize(13, 13))
        self.btn_sort_dir.setFixedSize(28, 24)
        self.btn_sort_dir.setCheckable(True)
        self.btn_sort_dir.setChecked(False)
        self.btn_sort_dir.setToolTip("Sortierung: Aufsteigend (Klicken für Absteigend)")
        self.btn_sort_dir.clicked.connect(self._on_sort_dir_toggled)
        f_row2.addWidget(self.btn_sort_dir)

        # Single Configurable Display Mode Dropdown (replaces multiple view/size buttons)
        self.combo_view_mode = ResponsiveComboBox()
        self.combo_view_mode.setToolTip("Ansicht: Liste")
        self.combo_view_mode.addItem(get_list_icon("#cbd5e1", 13), "Liste", "list")
        self.combo_view_mode.addItem(get_grid_small_icon("#cbd5e1", 13), "Vorschau: Klein", "grid:80")
        self.combo_view_mode.addItem(get_grid_icon("#cbd5e1", 13), "Vorschau: Mittel", "grid:140")
        self.combo_view_mode.addItem(get_grid_large_icon("#cbd5e1", 13), "Vorschau: Groß", "grid:200")
        self.combo_view_mode.currentTextChanged.connect(lambda t: self.combo_view_mode.setToolTip(f"Ansicht: {t}"))
        self.combo_view_mode.currentIndexChanged.connect(self._on_view_mode_combo_changed)
        f_row2.addWidget(self.combo_view_mode)

        filter_layout.addLayout(f_row2)
        content_layout.addWidget(filter_card)

        # Stacked Views (List View vs Thumbnail Grid)
        self.view_stack = QStackedWidget()

        # Page 0: Detailed Table View (Model/Proxy backed)
        self.table_view = QTableView()
        self.table_view.setModel(self.proxy_model)
        self.table_view.setHorizontalHeader(PairedHeaderView(Qt.Orientation.Horizontal, self.table_view))
        self.table_view.verticalHeader().setVisible(False)
        self.table_view.setShowGrid(False)
        h_table = self.table_view.horizontalHeader()
        h_table.setSectionsClickable(True)
        h_table.setSectionsMovable(True)
        h_table.setStretchLastSection(False)
        h_table.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table_view.setColumnWidth(0, 36)
        for col_i in range(1, 6):
            h_table.setSectionResizeMode(col_i, QHeaderView.ResizeMode.Interactive)
        self.table_view.setColumnWidth(1, 180)  # Dateiname
        self.table_view.setColumnWidth(2, 65)   # Typ
        self.table_view.setColumnWidth(3, 75)   # Größe
        self.table_view.setColumnWidth(4, 130)  # Änderungsdatum
        self.table_view.setColumnWidth(5, 110)  # Status / XMP
        h_table.sectionClicked.connect(self._on_table_header_clicked)
        h_table.sectionMoved.connect(self._on_table_section_moved)
        self._apply_table_columns_config()
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table_view.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        if self.table_view.selectionModel():
            self.table_view.selectionModel().selectionChanged.connect(self._on_table_selection_changed)
        self.table_view.doubleClicked.connect(self._on_table_item_double_clicked)
        self.view_stack.addWidget(self.table_view)

        # Page 1: Thumbnail Grid (Icon Mode QListView backed by GridProxyModel)
        self.list_grid = QListView()
        self.list_grid.setModel(self.grid_proxy_model)
        self.list_grid.setViewMode(QListView.ViewMode.IconMode)
        self.list_grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.list_grid.setMovement(QListView.Movement.Static)
        self.list_grid.setUniformItemSizes(True)
        self.list_grid.setSpacing(8)
        self.list_grid.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
        if self.list_grid.selectionModel():
            self.list_grid.selectionModel().selectionChanged.connect(self._on_grid_selection_changed)
        self.list_grid.doubleClicked.connect(self._on_grid_item_double_clicked)
        self._update_grid_item_size(140)
        self.view_stack.addWidget(self.list_grid)

        content_layout.addWidget(self.view_stack, 1)

        self.lbl_bottom_status = QLabel("0 markiert von 0 Dateien (0 B)")
        self.lbl_bottom_status.setObjectName("transferPaneStatusLabel")
        self.lbl_bottom_status.setStyleSheet("color: #94a3b8; font-size: 11px; padding: 2px 6px;")
        content_layout.addWidget(self.lbl_bottom_status)

        self.pane_splitter.addWidget(self.files_container)

        # Restore show_files
        self._show_files = getattr(self.config, "transfer_source_show_files" if self.is_source else "transfer_target_show_files", True)
        self.btn_toggle_files.setChecked(self._show_files)
        if not self._show_files:
            self.files_container.setVisible(False)

        # Restore tree visibility
        tree_vis = getattr(self.config, "transfer_source_tree_visible" if self.is_source else "transfer_target_tree_visible", True)
        self.tree_widget.setVisible(tree_vis)
        self.btn_toggle_tree.setChecked(tree_vis)

        # Restore sort key
        saved_sort = getattr(self.config, "transfer_source_sort_key" if self.is_source else "transfer_target_sort_key", "name")
        idx = self.combo_sort.findData(saved_sort)
        if idx >= 0:
            self.combo_sort.blockSignals(True)
            self.combo_sort.setCurrentIndex(idx)
            self.combo_sort.blockSignals(False)

        # Restore sort direction
        saved_sort_desc = getattr(self.config, "transfer_source_sort_descending" if self.is_source else "transfer_target_sort_descending", False)
        self.btn_sort_dir.setChecked(saved_sort_desc)
        self.btn_sort_dir.setIcon(get_sort_icon(saved_sort_desc, "#ffffff" if saved_sort_desc else "#cbd5e1", 13))

        # Restore view mode
        saved_vm = getattr(self.config, "transfer_source_view_mode" if self.is_source else "transfer_target_view_mode", "list")
        vm_idx = self.combo_view_mode.findData(saved_vm)
        if vm_idx >= 0:
            self.combo_view_mode.blockSignals(True)
            self.combo_view_mode.setCurrentIndex(vm_idx)
            self.combo_view_mode.blockSignals(False)
            mode, size = self._parse_view_mode_key(saved_vm)
            if mode == "list":
                self.view_stack.setCurrentIndex(0)
            else:
                self._update_grid_item_size(size)
                self.view_stack.setCurrentIndex(1)

        # Splitter sizing: Left = ~190px tree on left side, Right = photo content gets remaining space
        saved_pane_sizes = getattr(self.config, "transfer_source_pane_splitter_sizes" if self.is_source else "transfer_target_pane_splitter_sizes", None)
        if saved_pane_sizes and len(saved_pane_sizes) == 2 and not any(s == 0 for s in saved_pane_sizes):
            self.pane_splitter.setSizes(saved_pane_sizes)
        else:
            self.pane_splitter.setSizes([190, 420])
        self.pane_splitter.setStretchFactor(0, 0)
        self.pane_splitter.setStretchFactor(1, 1)

        main_layout.addWidget(self.pane_splitter, 1)

    def _on_splitter_moved(self, pos: int, index: int):
        """Stores valid non-zero widths and keeps toggle buttons synced."""
        sizes = self.pane_splitter.sizes()
        if len(sizes) >= 2:
            if sizes[0] > 0:
                self._last_tree_width = sizes[0]
            if sizes[1] > 0:
                self._last_files_width = sizes[1]
            self.btn_toggle_tree.setChecked(sizes[0] > 0 and not self.tree_widget.isHidden())
            self.btn_toggle_files.setChecked(sizes[1] > 0 and not self.files_container.isHidden())

    def _set_tree_visible(self, visible: bool):
        """Shows or hides the directory tree and ensures non-zero splitter sizing on restore."""
        if not visible:
            sizes = self.pane_splitter.sizes()
            if sizes and sizes[0] > 0:
                self._last_tree_width = sizes[0]
            self.tree_widget.setVisible(False)
            self.btn_toggle_tree.setChecked(False)
        else:
            self.tree_widget.setVisible(True)
            self.btn_toggle_tree.setChecked(True)
            restore_w = max(180, self._last_tree_width)
            files_w = max(180, self._last_files_width) if self._show_files else 0
            total_w = max(restore_w + files_w, sum(self.pane_splitter.sizes()), self.width())
            if self._show_files:
                self.pane_splitter.setSizes([restore_w, max(180, total_w - restore_w)])
            else:
                self.pane_splitter.setSizes([total_w, 0])

        cfg_key = "transfer_source_tree_visible" if self.is_source else "transfer_target_tree_visible"
        setattr(self.config, cfg_key, bool(visible))
        try:
            self.config.save()
        except Exception:
            pass

    def _toggle_tree_visibility(self):
        """Toggles tree view visibility via collapse button in tree header."""
        sizes = self.pane_splitter.sizes()
        currently_visible = (not self.tree_widget.isHidden()) and (not sizes or sizes[0] > 0)
        self._set_tree_visible(not currently_visible)

    def _on_toggle_tree_clicked(self):
        self._set_tree_visible(self.btn_toggle_tree.isChecked())

    def _set_files_visible(self, visible: bool):
        """Shows or hides the file listing/preview area for folders."""
        self._show_files = bool(visible)
        self.btn_toggle_files.setChecked(self._show_files)
        if not self._show_files:
            sizes = self.pane_splitter.sizes()
            if len(sizes) >= 2 and sizes[1] > 0:
                self._last_files_width = sizes[1]
            self.files_container.setVisible(False)
        else:
            self.files_container.setVisible(True)
            restore_files_w = max(220, self._last_files_width)
            tree_w = max(160, self._last_tree_width) if not self.tree_widget.isHidden() else 0
            total_w = max(tree_w + restore_files_w, sum(self.pane_splitter.sizes()), self.width())
            if not self.tree_widget.isHidden():
                self.pane_splitter.setSizes([max(140, total_w - restore_files_w), restore_files_w])
            else:
                self.pane_splitter.setSizes([0, total_w])
            self.refresh(force_scan=True)

        cfg_key = "transfer_source_show_files" if self.is_source else "transfer_target_show_files"
        setattr(self.config, cfg_key, self._show_files)
        try:
            self.config.save()
        except Exception:
            pass

    def _on_toggle_files_clicked(self):
        self._set_files_visible(self.btn_toggle_files.isChecked())

    def _on_sort_dir_toggled(self):
        """Updates sort direction icon/tooltip and re-sorts current items."""
        is_desc = self.btn_sort_dir.isChecked()
        self.btn_sort_dir.setIcon(get_sort_icon(is_desc, "#ffffff" if is_desc else "#cbd5e1", 13))
        if is_desc:
            self.btn_sort_dir.setToolTip("Sortierung: Absteigend (Klicken für Aufsteigend)")
        else:
            self.btn_sort_dir.setToolTip("Sortierung: Aufsteigend (Klicken für Absteigend)")

        cfg_key = "transfer_source_sort_descending" if self.is_source else "transfer_target_sort_descending"
        setattr(self.config, cfg_key, is_desc)
        try:
            self.config.save()
        except Exception:
            pass

        self.apply_filter()

    def _on_sort_key_changed(self):
        """Persists the chosen sort key and applies sort order."""
        cfg_key = "transfer_source_sort_key" if self.is_source else "transfer_target_sort_key"
        setattr(self.config, cfg_key, self.combo_sort.currentData() or "name")
        try:
            self.config.save()
        except Exception:
            pass
        self.apply_filter()

    def _update_entry_point_tooltip(self, root_path: Optional[Path]):
        if not hasattr(self, "btn_change_root"):
            return
        if root_path:
            try:
                p_str = str(Path(root_path).resolve())
            except Exception:
                p_str = str(root_path)
            self.btn_change_root.setToolTip(f"Einstiegspunkt ändern (aktuell: {p_str})")
        else:
            self.btn_change_root.setToolTip("Einstiegspunkt wählen / ändern...")

    def _get_table_columns_cfg_key(self) -> str:
        return "transfer_source_table_columns" if self.is_source else "transfer_target_table_columns"

    def _get_current_columns_state(self) -> List[Dict[str, object]]:
        h = self.table_view.horizontalHeader()
        col_by_idx = {idx: (key, lbl) for idx, key, lbl in self.TABLE_COLUMNS}
        state: List[Dict[str, object]] = []
        for vis_i in range(1, self.table_view.model().columnCount()):
            log_i = h.logicalIndex(vis_i)
            if log_i in col_by_idx:
                key, lbl = col_by_idx[log_i]
                state.append({
                    "col": log_i,
                    "key": key,
                    "label": lbl,
                    "visible": not self.table_view.isColumnHidden(log_i),
                })
        return state

    def _apply_table_columns_config(self, state_list: Optional[List[Dict[str, object]]] = None):
        raw = state_list if state_list is not None else getattr(self.config, self._get_table_columns_cfg_key(), [])
        idx_by_key = {key: idx for idx, key, _lbl in self.TABLE_COLUMNS}
        ordered_entries: List[Tuple[int, bool]] = []
        seen = set()
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, dict):
                    k = entry.get("key")
                    if k in idx_by_key and k not in seen:
                        seen.add(k)
                        ordered_entries.append((idx_by_key[k], bool(entry.get("visible", True))))
        for col_idx, key, _lbl in self.TABLE_COLUMNS:
            if key not in seen:
                ordered_entries.append((col_idx, True))

        if not any(vis for _idx, vis in ordered_entries) and ordered_entries:
            ordered_entries[0] = (ordered_entries[0][0], True)

        h = self.table_view.horizontalHeader()
        h.blockSignals(True)
        try:
            # Ensure checkbox column 0 remains at visual index 0
            v0 = h.visualIndex(0)
            if v0 != 0:
                h.moveSection(v0, 0)
            for target_vis, (col_idx, visible) in enumerate(ordered_entries, start=1):
                cur_vis = h.visualIndex(col_idx)
                if cur_vis != target_vis:
                    h.moveSection(cur_vis, target_vis)
                self.table_view.setColumnHidden(col_idx, not visible)
        finally:
            h.blockSignals(False)

    def _save_table_columns_config(self):
        state = self._get_current_columns_state()
        serialized = [{"key": entry["key"], "visible": bool(entry["visible"])} for entry in state]
        setattr(self.config, self._get_table_columns_cfg_key(), serialized)
        try:
            self.config.save()
        except Exception:
            pass

    def _on_table_section_moved(self, logical_index: int, old_visual: int, new_visual: int):
        h = self.table_view.horizontalHeader()
        # Keep checkbox column 0 anchored at visual index 0
        if logical_index == 0 or new_visual == 0:
            h.blockSignals(True)
            try:
                v0 = h.visualIndex(0)
                if v0 != 0:
                    h.moveSection(v0, 0)
            finally:
                h.blockSignals(False)
        self._save_table_columns_config()

    def _toggle_table_column_visibility(self, col_idx: int, visible: bool):
        if not visible:
            visible_count = sum(1 for c, _k, _l in self.TABLE_COLUMNS if not self.table_view.isColumnHidden(c))
            if visible_count <= 1:
                return
        self.table_view.setColumnHidden(col_idx, not visible)
        self._save_table_columns_config()

    def _reset_table_columns(self):
        default_state = [{"key": key, "visible": True} for _idx, key, _lbl in self.TABLE_COLUMNS]
        self._apply_table_columns_config(default_state)
        self._save_table_columns_config()

    def _open_columns_dialog(self):
        dlg = TransferColumnsDialog(self._get_current_columns_state(), self.TABLE_COLUMNS, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_state = dlg.get_columns_state()
            self._apply_table_columns_config(new_state)
            self._save_table_columns_config()

    def _show_columns_config_menu(self):
        menu = QMenu(self)
        act_title = menu.addAction("Sichtbare Spalten (Listenansicht)")
        act_title.setEnabled(False)
        menu.addSeparator()

        for entry in self._get_current_columns_state():
            col_idx = int(entry["col"])
            act = menu.addAction(str(entry["label"]))
            act.setCheckable(True)
            act.setChecked(bool(entry["visible"]))
            act.triggered.connect(lambda checked, c=col_idx: self._toggle_table_column_visibility(c, checked))

        menu.addSeparator()
        act_cfg = menu.addAction("Spalten & Reihenfolge anpassen...")
        act_cfg.triggered.connect(self._open_columns_dialog)
        act_reset = menu.addAction("Standard-Spalten wiederherstellen")
        act_reset.triggered.connect(self._reset_table_columns)

        pos = self.btn_more_menu.mapToGlobal(QPoint(0, self.btn_more_menu.height()))
        menu.exec(pos)

    def _on_table_header_clicked(self, column: int):
        """Toggles select-all on column 0 or sorts by clicking columns 1..5."""
        if column == 0:
            if self.filtered_items and all(str(it.path) in self._checked_paths for it in self.filtered_items):
                self.select_none()
            else:
                self.select_all()
            return
        col_map = {1: "name", 2: "type", 3: "size", 4: "mtime", 5: "rating"}
        sort_key = col_map.get(column)
        if not sort_key:
            return
        if self.combo_sort.currentData() == sort_key:
            self.btn_sort_dir.setChecked(not self.btn_sort_dir.isChecked())
        else:
            idx = self.combo_sort.findData(sort_key)
            if idx >= 0:
                self.combo_sort.blockSignals(True)
                self.combo_sort.setCurrentIndex(idx)
                self.combo_sort.blockSignals(False)
            self.btn_sort_dir.setChecked(False)
        self._on_sort_dir_toggled()

    def _show_quick_menu(self):
        """Displays quick folder navigation shortcuts."""
        menu = QMenu(self)

        act_culling = menu.addAction("👁️ Letzter Culling-Ordner")
        act_import = menu.addAction("📥 Lokales Import-Ziel")
        menu.addSeparator()
        act_nas = menu.addAction("💾 NAS-Archiv")
        act_family = menu.addAction("👨‍👩‍👧‍👦 Familienalbum")
        menu.addSeparator()
        act_browse = menu.addAction("📁 Beliebigen Ordner öffnen...")
        act_new_folder = menu.addAction("➕ Neuen Unterordner erstellen...")

        action = menu.exec(self.btn_quick.mapToGlobal(self.btn_quick.rect().bottomLeft()))
        if action == act_culling and self.config.culling_last_folder:
            self.load_folder(Path(self.config.culling_last_folder))
        elif action == act_import and self.config.target_dir:
            self.load_folder(Path(self.config.target_dir))
        elif action == act_nas and self.config.nas_archive_dir:
            self.load_folder(Path(self.config.nas_archive_dir))
        elif action == act_family and self.config.family_album_dir:
            self.load_folder(Path(self.config.family_album_dir))
        elif action == act_browse:
            self._browse_folder()
        elif action == act_new_folder and self.current_folder:
            self._create_subfolder()

    def _browse_folder(self):
        start_dir = str(self.current_folder) if self.current_folder and self.current_folder.exists() else (
            self.config.target_dir or str(Path.home())
        )
        folder = QFileDialog.getExistingDirectory(self, f"{self.title_text}: Ordner wählen", start_dir)
        if folder:
            p = Path(folder)
            self.tree_widget.set_root_folder(p)
            self.load_folder(p)

    def _create_subfolder(self):
        """Creates a new subfolder in the current directory."""
        if not self.current_folder or not self.current_folder.exists():
            QMessageBox.warning(self, "Ordner erstellen", "Bitte wählen Sie zuerst einen existierenden Basis-Ordner aus.")
            return

        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(self, "Neuer Ordner", f"Neuer Unterordner in:\n{self.current_folder}\n\nName:")
        if ok and name.strip():
            target = self.current_folder / name.strip()
            try:
                target.mkdir(parents=True, exist_ok=True)
                self.tree_widget.refresh()
                self.load_folder(target)
            except Exception as e:
                QMessageBox.critical(self, "Fehler", f"Ordner konnte nicht erstellt werden: {e}")

    def _on_tree_root_changed(self, new_root: Path):
        key = "transfer_source_dir" if self.is_source else "transfer_target_dir"
        setattr(self.config, key, str(new_root))
        try:
            self.config.save()
        except Exception:
            pass
        if not self.current_folder or not self.current_folder.exists() or not str(self.current_folder.resolve()).startswith(str(new_root.resolve())):
            self.load_folder(new_root)

    def load_folder(self, folder: Path):
        """Scans the directory for media files and refreshes the views."""
        new_folder = Path(folder)
        if self.current_folder is None or new_folder != self.current_folder:
            self._checked_paths.clear()
        self.current_folder = new_folder
        self._last_checked_row = None
        self._pending_thumb_paths.clear()
        if self.is_source:
            self.config.transfer_source_last_folder = str(self.current_folder)
        else:
            self.config.transfer_target_last_folder = str(self.current_folder)
        try:
            self.config.save()
        except Exception:
            pass

        icon = "💻" if self.is_source else "💾"
        self.lbl_folder_header.setText(f"<b>{icon} {self.current_folder.name}</b> <span style='color: #64748b;'>({self.current_folder})</span>")
        self.lbl_folder_header.setToolTip(str(self.current_folder))
        if hasattr(self, "edit_address"):
            self.edit_address.setText(str(self.current_folder))
            self.edit_address.setToolTip(str(self.current_folder))

        # Select corresponding node in directory tree (or switch root if outside current tree)
        if not self.tree_widget.select_folder(self.current_folder):
            if (
                self.current_folder.exists()
                and self.current_folder.is_dir()
                and getattr(self.tree_widget, "root_path", None) != self.current_folder
            ):
                self.tree_widget.set_root_folder(self.current_folder)

        self.refresh()
        self.folder_changed.emit(str(self.current_folder))

    def _open_merge_folders_dialog(
        self,
        source_folders: Optional[List[Path]] = None,
        target_folder: Optional[Path] = None,
    ):
        """Opens MergeFoldersDialog for this Transfer pane's directory tree."""
        from gui_qt.dialogs.merge_folders_dialog import execute_merge_folders_dialog

        execute_merge_folders_dialog(
            parent=self,
            source_folders=source_folders,
            target_folder=target_folder,
            current_folder=self.current_folder,
            tree_widget=self.tree_widget,
            on_merged=self.load_folder,
        )

    def _update_address_completions(self, text: str):
        """Populates directory autocomplete suggestions for the typed path."""
        raw = text.strip().strip('"')
        if not raw:
            self._address_completer_model.setStringList([])
            return

        try:
            if raw.endswith(("/", "\\")):
                base_dir = Path(raw)
                prefix = ""
            else:
                p = Path(raw)
                base_dir = p.parent
                prefix = p.name.lower()

            if not base_dir.exists() or not base_dir.is_dir():
                self._address_completer_model.setStringList([])
                return

            matches: List[str] = []
            with os.scandir(base_dir) as it:
                for entry in it:
                    if entry.name.startswith("."):
                        continue
                    try:
                        if not entry.is_dir():
                            continue
                    except OSError:
                        continue
                    if not prefix or entry.name.lower().startswith(prefix):
                        matches.append(str(base_dir / entry.name))
            matches.sort(key=str.lower)
            self._address_completer_model.setStringList(matches[:60])
        except OSError:
            self._address_completer_model.setStringList([])

    @staticmethod
    def _normalize_address_path(text: str) -> Optional[Path]:
        raw = text.strip().strip('"').strip("'")
        if not raw:
            return None
        raw = os.path.expandvars(os.path.expanduser(raw))
        if os.name == "nt" and len(raw) == 2 and raw[1] == ":" and raw[0].isalpha():
            raw = f"{raw}\\"
        return Path(raw)

    def _navigate_to_address(self, text: str, warn_if_invalid: bool = False):
        target = self._normalize_address_path(text)
        if target is None:
            if self.current_folder and hasattr(self, "edit_address"):
                self.edit_address.setText(str(self.current_folder))
            return

        if target.exists() and target.is_dir():
            if self.current_folder is None or target != self.current_folder:
                self.load_folder(target)
        elif warn_if_invalid:
            QMessageBox.warning(self, "Ungültiger Pfad", f"Der Ordner existiert nicht:\n{target}")
            if self.current_folder and hasattr(self, "edit_address"):
                self.edit_address.setText(str(self.current_folder))

    def _on_address_completer_activated(self, path_str: str):
        """Navigates immediately when an autocomplete suggestion is chosen."""
        self.edit_address.setText(path_str)
        self._navigate_to_address(path_str, warn_if_invalid=False)

    def _on_address_editing_finished(self):
        """Applies a valid typed/pasted path when the address bar loses focus."""
        self._navigate_to_address(self.edit_address.text(), warn_if_invalid=False)

    def _on_address_entered(self):
        """Navigates to the folder path typed into the editable address bar."""
        self._navigate_to_address(self.edit_address.text(), warn_if_invalid=True)

    def refresh(self, force_scan: bool = False):
        """Rescans current folder and updates views (unless file display is turned off)."""
        self.all_items.clear()
        if not self.current_folder or not self.current_folder.exists():
            self.filtered_items.clear()
            self._checked_paths.clear()
            self._populate_views()
            self._update_selection_counter()
            return

        if not self._show_files and not force_scan:
            self.source_model.set_items([])
            self._update_selection_counter()
            return

        import time as _time
        t0 = _time.perf_counter()
        self._refresh_gen += 1
        cur_gen = self._refresh_gen
        media_entries: List[Tuple[Path, Optional[os.stat_result]]] = []
        known_names: Set[str] = set()
        try:
            with os.scandir(self.current_folder) as entries:
                for entry in entries:
                    if entry.is_file():
                        name_key = entry.name.lower() if os.name == "nt" else entry.name
                        known_names.add(name_key)
                        ext = os.path.splitext(entry.name)[1].lower()
                        if ext in ALL_MEDIA_EXTENSIONS:
                            try:
                                st = entry.stat(follow_symlinks=False)
                            except OSError:
                                st = None
                            media_entries.append((Path(entry.path), st))
        except Exception as e:
            QMessageBox.warning(self, "Lesefehler", f"Konnte Ordner nicht lesen: {e}")

        new_items: List[TransferItem] = []
        xmp_paths: List[Path] = []
        for p, st in media_entries:
            item = TransferItem.from_path(p, stat_result=st, known_names=known_names, read_xmp=False)
            new_items.append(item)
            if item.has_xmp:
                xmp_paths.append(p)

        self.source_model.set_items(new_items)
        self.apply_filter()
        perf_tracker.record(
            "transfer.refresh_folder",
            (_time.perf_counter() - t0) * 1000.0,
            item_count=len(self.all_items),
            side="source" if self.is_source else "target",
        )
        if xmp_paths:
            QThreadPool.globalInstance().start(_TransferXmpTask(cur_gen, xmp_paths, self._xmp_signals))

    def _on_xmp_loaded(self, generation: int, updates: Dict[str, Tuple[int, str, str]]):
        """Applies asynchronously loaded XMP ratings, color labels, and workflow statuses."""
        if generation != self._refresh_gen or not updates:
            return
        changed = False
        for it in self.all_items:
            res = updates.get(str(it.path))
            if res is not None:
                rating, wf_status, color_label = res
                if it.rating != rating or it.workflow_status != wf_status or it.color_label != color_label:
                    it.rating = rating
                    it.workflow_status = wf_status
                    it.color_label = color_label
                    changed = True
        if changed:
            self.source_model.refresh_all()
            self.apply_filter()

    def _sync_filter_toggle_icons(self):
        """Updates filled/unfilled icons for star and color circle filter buttons."""
        for r_val, btn in self.rating_buttons.items():
            checked = btn.isChecked()
            if r_val == 0:
                btn.setIcon(get_no_star_icon(filled=checked, color="#cbd5e1" if checked else "#94a3b8", size=14))
            else:
                btn.setIcon(get_star_icon(filled=checked, color="#fbbf24", size=14))
        for c_key, btn in self.color_buttons.items():
            if c_key == "NONE":
                checked = btn.isChecked()
                btn.setIcon(get_no_color_circle_icon(filled=checked, color="#cbd5e1" if checked else "#94a3b8", size=14))
            else:
                hx = self._color_hex_map.get(c_key, "#94a3b8")
                btn.setIcon(get_color_circle_icon(hx, filled=btn.isChecked(), size=14))

    def _on_filter_toggle_changed(self, _checked: bool):
        self._sync_filter_toggle_icons()
        self.apply_filter()

    def refresh_color_labels(self):
        """Updates color category filter labels and circle tooltips from config meanings."""
        for c_key, _, _, _, c_emoji in COLOR_CATEGORIES:
            disp_text = self.config.get_color_label_display(c_key)
            display = f"{c_emoji} {disp_text}"
            if hasattr(self, "combo_status"):
                idx = self.combo_status.findData(f"color:{c_key}")
                if idx >= 0:
                    self.combo_status.setItemText(idx, display)
            if hasattr(self, "color_buttons") and c_key in self.color_buttons:
                self.color_buttons[c_key].setToolTip(f"Farbkategorie: {disp_text}")

    def _sort_items(self, items: List[TransferItem]) -> List[TransferItem]:
        """Sorts filtered items according to selected sort field and direction."""
        sort_key = self.combo_sort.currentData() or "name"
        descending = self.btn_sort_dir.isChecked()

        if sort_key == "mtime":
            key_fn = lambda it: (it.mtime, it.name.lower())
        elif sort_key == "size":
            key_fn = lambda it: (it.size, it.name.lower())
        elif sort_key == "type":
            key_fn = lambda it: (it.extension.lower(), it.name.lower())
        elif sort_key == "rating":
            key_fn = lambda it: (it.rating, 1 if it.has_xmp else 0, it.name.lower())
        else:  # "name"
            key_fn = lambda it: it.name.lower()

        return sorted(items, key=key_fn, reverse=descending)

    def apply_filter(self):
        """Applies format, status, text search, star, color filters, and sort order via proxy model."""
        query = self.edit_search.text().strip().lower()
        type_idx = self.combo_type.currentIndex()
        status_key = str(self.combo_status.currentData() or "all")
        sel_ratings = {r for r, btn in self.rating_buttons.items() if btn.isChecked()} if hasattr(self, "rating_buttons") else set()
        sel_colors = {c for c, btn in self.color_buttons.items() if btn.isChecked()} if hasattr(self, "color_buttons") else set()
        sort_key = self.combo_sort.currentData() or "name"
        descending = self.btn_sort_dir.isChecked()

        self.proxy_model.set_filter_params(query, type_idx, status_key, sel_ratings, sel_colors)
        self.proxy_model.set_sort_params(sort_key, descending)
        self._update_selection_counter()
        if self.view_stack.currentIndex() == 1:
            self._request_visible_thumbnails()

    def _flush_search_filter(self):
        self._search_debounce_timer.stop()
        self.apply_filter()

    def _clear_filters(self):
        self._search_debounce_timer.stop()
        self.edit_search.blockSignals(True)
        self.edit_search.clear()
        self.edit_search.blockSignals(False)
        self.combo_type.blockSignals(True)
        self.combo_type.setCurrentIndex(0)
        self.combo_type.blockSignals(False)
        self.combo_status.blockSignals(True)
        self.combo_status.setCurrentIndex(0)
        self.combo_status.blockSignals(False)
        if hasattr(self, "rating_buttons"):
            for btn in self.rating_buttons.values():
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)
        if hasattr(self, "color_buttons"):
            for btn in self.color_buttons.values():
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)
        if hasattr(self, "rating_buttons") or hasattr(self, "color_buttons"):
            self._sync_filter_toggle_icons()
        self.apply_filter()

    @staticmethod
    def _parse_view_mode_key(key: Optional[str]) -> tuple:
        if key and key.startswith("grid:"):
            try:
                return ("grid", int(key.split(":", 1)[1]))
            except ValueError:
                return ("grid", 140)
        return ("list", 0)

    def set_view_mode(self, mode: str, thumb_size: Optional[int] = None):
        """Sets display mode ('list' or 'grid') and optional thumbnail size, syncing the dropdown."""
        if mode == "list":
            self.combo_view_mode.blockSignals(True)
            self.combo_view_mode.setCurrentIndex(0)
            self.combo_view_mode.blockSignals(False)
            self.view_stack.setCurrentIndex(0)
        else:
            target_size = thumb_size or 140
            idx = self.combo_view_mode.findData(f"grid:{target_size}")
            if idx < 0:
                idx = 2  # Default: Vorschau Mittel (140px)
            self.combo_view_mode.blockSignals(True)
            self.combo_view_mode.setCurrentIndex(idx)
            self.combo_view_mode.blockSignals(False)
            self.view_stack.setCurrentIndex(1)
            self._update_grid_item_size(target_size)
            self._request_visible_thumbnails()

    def _on_view_mode_combo_changed(self):
        """Handles selection changes in the unified display mode dropdown."""
        mode, size = self._parse_view_mode_key(self.combo_view_mode.currentData())
        if mode == "list":
            self.view_stack.setCurrentIndex(0)
        else:
            self.view_stack.setCurrentIndex(1)
            self._update_grid_item_size(size)
            self._request_visible_thumbnails()

        cfg_key = "transfer_source_view_mode" if self.is_source else "transfer_target_view_mode"
        setattr(self.config, cfg_key, self.combo_view_mode.currentData())
        try:
            self.config.save()
        except Exception:
            pass

    def save_state(self):
        """Persists splitter sizes and active folder selections for this file pane."""
        sizes = self.pane_splitter.sizes()
        if len(sizes) == 2 and not any(s == 0 for s in sizes):
            cfg_key = "transfer_source_pane_splitter_sizes" if self.is_source else "transfer_target_pane_splitter_sizes"
            setattr(self.config, cfg_key, sizes)
        if self.current_folder:
            folder_key = "transfer_source_last_folder" if self.is_source else "transfer_target_last_folder"
            setattr(self.config, folder_key, str(self.current_folder))
        root_p = getattr(self.tree_widget, "root_path", None)
        if root_p:
            root_key = "transfer_source_dir" if self.is_source else "transfer_target_dir"
            setattr(self.config, root_key, str(root_p))

    def _get_dpr(self) -> float:
        try:
            return max(1.0, float(self.devicePixelRatioF()))
        except Exception:
            return 1.0

    def _get_thumbnail_decode_dim(self, display_dim: int) -> int:
        """Returns a sharp decode resolution for thumbnails, accounting for HiDPI and view upgrades."""
        return min(512, max(400, int(round(max(80, display_dim) * self._get_dpr() * 2.0))))

    def _get_boxed_icon(self, path_str: str, pixmap: QPixmap, icon_dim: int, dpr: float) -> QIcon:
        """Returns a cached uniform-box QIcon for (path_str, icon_dim, dpr) to avoid re-scaling on filter changes."""
        key = (path_str, int(icon_dim), round(dpr, 2))
        cached = self._boxed_icon_cache.get(key)
        if cached is not None:
            return cached
        icon = fit_pixmap_in_box(pixmap, icon_dim, icon_dim, dpr=dpr)
        self._boxed_icon_cache[key] = icon
        return icon

    def _update_grid_item_size(self, thumb_size: int):
        self.list_grid.setIconSize(QSize(thumb_size, thumb_size))
        tile_sz = QSize(thumb_size + 24, thumb_size + 48)
        self.list_grid.setGridSize(tile_sz)
        if hasattr(self, "grid_proxy_model"):
            self.grid_proxy_model.layoutChanged.emit()

    def _populate_views(self):
        """Notifies model-backed views of metadata/selection changes."""
        self.source_model.refresh_all()
        if self.view_stack.currentIndex() == 1:
            self._request_visible_thumbnails()

    def _get_placeholder_icon(self) -> QIcon:
        dim = max(80, self.list_grid.iconSize().width())
        pix = QPixmap(dim, dim)
        from gui_qt.styles.theme import theme_manager
        is_light = (theme_manager.effective_theme == "light")
        pix.fill(QColor("#e2e8f0" if is_light else "#222428"))
        return QIcon(pix)

    def _request_visible_thumbnails(self):
        """Asynchronously requests thumbnails prioritizing viewport-visible items with generation cancellation."""
        _, thumb_dim = self._parse_view_mode_key(self.combo_view_mode.currentData())
        if thumb_dim <= 0:
            thumb_dim = 140
        decode_dim = self._get_thumbnail_decode_dim(thumb_dim)
        cur_gen = self._refresh_gen
        items = self.filtered_items
        if not items:
            return

        # Prioritize items currently intersecting the grid viewport
        vp_rect = self.list_grid.viewport().rect()
        top_idx = self.list_grid.indexAt(QPoint(max(0, vp_rect.left() + 8), max(0, vp_rect.top() + 8)))
        bot_idx = self.list_grid.indexAt(QPoint(max(0, vp_rect.right() - 8), max(0, vp_rect.bottom() - 8)))
        if top_idx.isValid():
            start_row = max(0, top_idx.row())
            end_row = min(len(items), (bot_idx.row() + 1) if bot_idx.isValid() else len(items))
            ordered = items[start_row:end_row] + items[:start_row] + items[end_row:]
        else:
            ordered = items

        thread_pool = QThreadPool.globalInstance()
        for it in ordered:
            path_str = str(it.path)
            already_sharp = path_str in self._thumb_cache and self._thumb_cache_req_dim.get(path_str, 0) >= decode_dim
            if not already_sharp and path_str not in self._pending_thumb_paths:
                self._pending_thumb_paths.add(path_str)
                self._thumb_cache_req_dim[path_str] = decode_dim
                task = ThumbnailTask(
                    path=it.path,
                    key_path=path_str,
                    signals=self._thumb_signals,
                    max_size=(decode_dim, decode_dim),
                    generation=cur_gen,
                    generation_provider=lambda: self._refresh_gen,
                )
                thread_pool.start(task)

    def _on_thumbnail_ready(self, path_str: str, qimage: QImage):
        """Callback when background thumbnail loader finishes an item."""
        self._pending_thumb_paths.discard(path_str)
        pixmap = QPixmap.fromImage(qimage)
        self._thumb_cache[path_str] = pixmap
        for cache_key in [k for k in self._boxed_icon_cache if k[0] == path_str]:
            del self._boxed_icon_cache[cache_key]
        self.source_model.notify_thumbnail_updated(path_str)

    def _on_source_check_toggled(self, source_row: int, state: Qt.CheckState):
        """Applies check state (with Shift-range across visible proxy rows) and notifies both views."""
        src_idx = self.source_model.index(source_row, 0)
        proxy_idx = self.proxy_model.mapFromSource(src_idx)
        proxy_row = proxy_idx.row() if proxy_idx.isValid() else -1
        if proxy_row < 0:
            return

        modifiers = QApplication.keyboardModifiers()
        is_shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if is_shift and self._last_checked_row is not None:
            start_r = min(self._last_checked_row, proxy_row)
            end_r = max(self._last_checked_row, proxy_row)
        else:
            start_r = proxy_row
            end_r = proxy_row

        for r in range(start_r, end_r + 1):
            p_str = self.proxy_model.index(r, 0).data(Qt.ItemDataRole.UserRole)
            if p_str:
                if state == Qt.CheckState.Checked:
                    self._checked_paths.add(p_str)
                else:
                    self._checked_paths.discard(p_str)

        self._last_checked_row = proxy_row
        self.source_model.refresh_check_states()
        self._update_selection_counter()

    def _update_responsive_toolbar(self):
        """Shows text on btn_rename when files_container is wide enough, else crisp icon-only."""
        if not hasattr(self, "btn_rename") or not hasattr(self, "files_container"):
            return
        w = self.files_container.width()
        compact = getattr(self, "_force_compact", False) or (0 < w < 480)
        if compact and self.btn_rename.text() != "":
            self.btn_rename.setObjectName("compactToolBtn")
            self.btn_rename.setText("")
            self.btn_rename.setFixedSize(28, 24)
            self.btn_rename.style().unpolish(self.btn_rename)
            self.btn_rename.style().polish(self.btn_rename)
        elif not compact and self.btn_rename.text() == "":
            self.btn_rename.setObjectName("btnRenameTransfer")
            self.btn_rename.setText("Umbenennen")
            self.btn_rename.setMinimumWidth(0)
            self.btn_rename.setMaximumWidth(16777215)
            self.btn_rename.setFixedHeight(24)
            self.btn_rename.style().unpolish(self.btn_rename)
            self.btn_rename.style().polish(self.btn_rename)

    def eventFilter(self, obj, event):
        if hasattr(self, "files_container") and obj is self.files_container:
            if event.type() == QEvent.Type.Resize:
                self._update_responsive_toolbar()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_responsive_toolbar()

    def set_compact_mode(self, compact: bool):
        """Adapts toolbar controls for compact laptop screens (< 1180px)."""
        self._force_compact = compact
        if compact:
            self.edit_search.setPlaceholderText("Suchen...")
        else:
            self.edit_search.setPlaceholderText("Dateiname filtern...")
        self._update_responsive_toolbar()
        self.apply_min_width_policy()

    def apply_min_width_policy(self):
        """Enforces or relaxes minimum pane/tree widths according to config.enforce_sidebar_min_width."""
        enforce = bool(getattr(self.config, "enforce_sidebar_min_width", True))
        if enforce:
            tree_min = (
                self.tree_widget.header_icon_min_width()
                if hasattr(self.tree_widget, "header_icon_min_width")
                else 180
            )
            fc_min = self.filter_card.minimumSizeHint().width() if hasattr(self, "filter_card") else 220
            files_min = max(220, fc_min + 8)
            self.tree_widget.setMinimumWidth(tree_min)
            self.files_container.setMinimumWidth(files_min)
            pane_min = (
                (tree_min if self.tree_widget.isVisible() else 0)
                + (files_min if self.files_container.isVisible() else 0)
                + 12
            )
            self.setMinimumWidth(max(240, pane_min))
        else:
            self.tree_widget.setMinimumWidth(60)
            self.files_container.setMinimumWidth(80)
            self.setMinimumWidth(120)

    def showEvent(self, event):
        super().showEvent(event)
        self.apply_min_width_policy()
        QTimer.singleShot(0, self.apply_min_width_policy)

    def _on_table_selection_changed(self):
        self.selection_changed.emit()

    def _on_grid_selection_changed(self):
        self.selection_changed.emit()

    def _on_table_item_double_clicked(self, index: QModelIndex):
        row = index.row()
        if 0 <= row < self.proxy_model.rowCount():
            self._open_fullscreen_preview(row)

    def _on_grid_item_double_clicked(self, index: QModelIndex):
        row = index.row()
        if 0 <= row < self.proxy_model.rowCount():
            self._open_fullscreen_preview(row)

    def _open_fullscreen_preview(self, start_idx: int):
        if not self.filtered_items or start_idx < 0 or start_idx >= len(self.filtered_items):
            return
        from gui_qt.dialogs.quick_preview_dialog import QuickPreviewDialog
        for it in self.filtered_items:
            it.selected = (str(it.path) in self._checked_paths)
        dlg = QuickPreviewDialog(
            items=self.filtered_items,
            start_index=start_idx,
            parent=self,
            config=self.config,
            fullscreen=True
        )
        dlg.selection_changed.connect(self._on_fullscreen_selection_changed)
        dlg.rating_changed.connect(self._populate_views)
        dlg.exec()

    def _on_fullscreen_selection_changed(self):
        for it in self.filtered_items:
            p_str = str(it.path)
            if getattr(it, "selected", False):
                self._checked_paths.add(p_str)
            else:
                self._checked_paths.discard(p_str)
        self._populate_views()
        self._update_selection_counter()
        self.selection_changed.emit()

    def _open_rename_dialog(self):
        """Opens batch rename dialog for all marked files in this pane."""
        if not self.current_folder:
            QMessageBox.information(
                self,
                "Kein Ordner gewählt",
                "Bitte wählen Sie zuerst einen Ordner im Verzeichnisbaum aus."
            )
            return

        marked_items = [it for it in self.filtered_items if str(it.path) in self._checked_paths]
        if not marked_items:
            # Check if any item is currently selected in table/grid to suggest it
            if self.view_stack.currentIndex() == 0 and self.table_view.selectionModel():
                sel = self.table_view.selectionModel().selectedRows()
                if sel:
                    r = sel[0].row()
                    if 0 <= r < len(self.filtered_items):
                        marked_items = [self.filtered_items[r]]
            elif self.view_stack.currentIndex() == 1 and self.list_grid.selectionModel():
                sel = self.list_grid.selectionModel().selectedIndexes()
                if sel:
                    r = sel[0].row()
                    if 0 <= r < len(self.filtered_items):
                        marked_items = [self.filtered_items[r]]

        if not marked_items:
            QMessageBox.information(
                self,
                "Keine Dateien markiert",
                "Bitte markieren Sie mit den Checkboxen mindestens eine Datei, die Sie umbenennen möchten."
            )
            return

        from gui_qt.dialogs.rename_dialog import BatchRenameDialog
        dlg = BatchRenameDialog(
            items=marked_items,
            folder_path=self.current_folder,
            config=self.config,
            parent=self
        )
        if dlg.exec():
            if dlg.renamed_paths:
                for it in marked_items:
                    self._checked_paths.discard(str(it.path))
                for new_p in dlg.renamed_paths:
                    self._checked_paths.add(str(new_p))
            self.refresh()

    def select_all(self):
        """Marks all currently filtered items as checked."""
        for it in self.filtered_items:
            self._checked_paths.add(str(it.path))
        self.source_model.refresh_check_states()
        self._update_selection_counter()

    def select_none(self):
        """Unchecks all items."""
        self._checked_paths.clear()
        self.source_model.refresh_check_states()
        self._update_selection_counter()

    def invert_selection(self):
        """Inverts check state of all currently filtered items."""
        for it in self.filtered_items:
            p = str(it.path)
            if p in self._checked_paths:
                self._checked_paths.discard(p)
            else:
                self._checked_paths.add(p)
        self.source_model.refresh_check_states()
        self._update_selection_counter()

    def _update_selection_counter(self):
        items = self.filtered_items
        total_cnt = len(items)
        marked_items = [it for it in items if str(it.path) in self._checked_paths]
        marked_cnt = len(marked_items)
        marked_bytes = sum(it.size for it in marked_items)

        self.lbl_sel_count.setText(f"{marked_cnt}/{total_cnt} ({format_size(marked_bytes)})")
        self.lbl_sel_count.setToolTip(f"{marked_cnt} von {total_cnt} markiert ({format_size(marked_bytes)})")
        if hasattr(self, "lbl_bottom_status"):
            self.lbl_bottom_status.setText(f"{marked_cnt} markiert von {total_cnt} Dateien ({format_size(marked_bytes)})")
        self.source_model.set_all_checked_header(total_cnt > 0 and marked_cnt == total_cnt)
        self.selection_changed.emit()

    def get_effective_selected_paths(self) -> List[Path]:
        """Returns explicitly checked items in the visible folder, or row-selected items if none checked."""
        if self._checked_paths:
            visible_checked = [it.path for it in self.filtered_items if str(it.path) in self._checked_paths]
            if visible_checked:
                return visible_checked

        # Fallback to visual selection in current view
        paths: List[Path] = []
        if self.view_stack.currentIndex() == 0 and self.table_view.selectionModel():
            for idx in self.table_view.selectionModel().selectedRows():
                p = idx.data(Qt.ItemDataRole.UserRole)
                if p and Path(p) not in paths:
                    paths.append(Path(p))
        elif self.list_grid.selectionModel():
            for idx in self.list_grid.selectionModel().selectedIndexes():
                p = idx.data(Qt.ItemDataRole.UserRole)
                if p and Path(p) not in paths:
                    paths.append(Path(p))
        return paths

    def get_all_filtered_paths(self, scan_if_hidden: bool = True) -> List[Path]:
        """Returns all paths matching the current filter (optionally scanning on demand when files view is hidden)."""
        if not self._show_files and scan_if_hidden and not self.all_items and self.current_folder and self.current_folder.exists():
            self.refresh(force_scan=True)
        return [it.path for it in self.filtered_items]


class TransferTabView(QWidget):
    """Tab 3: Dual-Pane Sichern & Archivieren workflow view."""

    def __init__(self, config: AppConfig, parent=None):
        super().__init__(parent)
        self.config = config
        self._active_worker: Optional[TransferWorker] = None
        self._init_ui()

    def _init_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(6, 6, 6, 6)
        main_layout.setSpacing(6)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(6)

        # Left Pane: Source (PC / Laptop)
        self.pane_source = TransferPaneWidget(
            title="Laptop / Lokale Bearbeitung (Quelle)",
            is_source=True,
            config=self.config
        )
        self.pane_source.setMinimumWidth(260)
        splitter.addWidget(self.pane_source)

        # Center Column: Action Controls and Progress (compact width for laptop displays)
        self.center_panel = QFrame()
        self.center_panel.setObjectName("centerActionPanel")
        self.center_panel.setFixedWidth(156)

        center_layout = QVBoxLayout(self.center_panel)
        center_layout.setContentsMargins(6, 12, 6, 12)
        center_layout.setSpacing(8)

        lbl_actions = QLabel("AKTIONEN")
        lbl_actions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_actions.setObjectName("sectionSubTitle")
        lbl_actions.setStyleSheet("font-weight: bold; font-size: 11px; letter-spacing: 1px;")
        center_layout.addWidget(lbl_actions)

        # Abgleich (Reconcile / Check missing files on right side)
        self.btn_reconcile = QPushButton("Abgleich ▾")
        self.btn_reconcile.setObjectName("btnReconcile")
        self.btn_reconcile.setIcon(get_search_icon("#fbbf24", 13))
        self.btn_reconcile.setIconSize(QSize(13, 13))
        self.btn_reconcile.setToolTip("Abgleich: Ermittelt welche Dateien links vorhanden sind, aber rechts noch fehlen, und markiert sie zum Kopieren.")

        reconcile_menu = QMenu(self.btn_reconcile)

        act_missing_jpg = reconcile_menu.addAction("Fehlende JPGs markieren")
        act_missing_jpg.setIcon(get_camera_icon("#38bdf8", 12))
        act_missing_jpg.setToolTip("Prüft welche JPGs links vorhanden sind und rechts fehlen, und markiert sie links.")
        act_missing_jpg.triggered.connect(self.reconcile_missing_jpg)

        act_missing_raw = reconcile_menu.addAction("Fehlende RAWs markieren")
        act_missing_raw.setIcon(get_filmstrip_icon("#f43f5e", 12))
        act_missing_raw.setToolTip("Prüft welche RAWs links vorhanden sind und rechts fehlen, und markiert sie links.")
        act_missing_raw.triggered.connect(self.reconcile_missing_raw)

        reconcile_menu.addSeparator()

        act_missing_both = reconcile_menu.addAction("Beides (RAW & JPG) markieren")
        act_missing_both.setIcon(get_files_icon("#fbbf24", 12))
        act_missing_both.setToolTip("Prüft alle RAW- und JPG-Dateien, die links vorhanden sind und rechts fehlen, und markiert sie links.")
        act_missing_both.triggered.connect(self.reconcile_missing_both)

        reconcile_menu.addSeparator()

        act_scope_hdr = reconcile_menu.addAction("Abgleich-Bereich")
        act_scope_hdr.setEnabled(False)

        scope_group = QActionGroup(reconcile_menu)
        scope_group.setExclusive(True)
        cur_scope = getattr(self.config, "transfer_reconcile_scope", "all")

        self.act_reconcile_scope_all = reconcile_menu.addAction("Alle Dateien im Quellordner")
        self.act_reconcile_scope_all.setCheckable(True)
        self.act_reconcile_scope_all.setChecked(cur_scope not in ("filtered", "selected"))
        self.act_reconcile_scope_all.triggered.connect(lambda: self._set_reconcile_scope("all"))
        scope_group.addAction(self.act_reconcile_scope_all)

        self.act_reconcile_scope_filtered = reconcile_menu.addAction("Nur aktueller Filter")
        self.act_reconcile_scope_filtered.setCheckable(True)
        self.act_reconcile_scope_filtered.setChecked(cur_scope == "filtered")
        self.act_reconcile_scope_filtered.triggered.connect(lambda: self._set_reconcile_scope("filtered"))
        scope_group.addAction(self.act_reconcile_scope_filtered)

        self.act_reconcile_scope_selected = reconcile_menu.addAction("Nur markierte Dateien")
        self.act_reconcile_scope_selected.setCheckable(True)
        self.act_reconcile_scope_selected.setChecked(cur_scope == "selected")
        self.act_reconcile_scope_selected.setToolTip("Prüft nur die aktuell links markierten Dateien gegen den Zielordner.")
        self.act_reconcile_scope_selected.triggered.connect(lambda: self._set_reconcile_scope("selected"))
        scope_group.addAction(self.act_reconcile_scope_selected)

        reconcile_menu.addSeparator()

        self.act_reconcile_settings = reconcile_menu.addAction("")
        self.act_reconcile_settings.setIcon(get_gear_icon(size=12))
        self.act_reconcile_settings.triggered.connect(self._open_reconcile_settings)
        self._update_reconcile_action_label()

        self.btn_reconcile.setMenu(reconcile_menu)
        self.btn_reconcile.clicked.connect(self.btn_reconcile.showMenu)
        center_layout.addWidget(self.btn_reconcile)

        self.lbl_reconcile_status = QLabel("")
        self.lbl_reconcile_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_reconcile_status.setWordWrap(True)
        self.lbl_reconcile_status.setStyleSheet("color: #94a3b8; font-size: 9px;")
        center_layout.addWidget(self.lbl_reconcile_status)

        # Separator line
        sep_rec = QFrame()
        sep_rec.setObjectName("transferSeparator")
        sep_rec.setFrameShape(QFrame.Shape.HLine)
        center_layout.addWidget(sep_rec)

        # Action: Copy Selection
        self.btn_copy_sel = QPushButton("Kopieren")
        self.btn_copy_sel.setObjectName("btnCopySel")
        self.btn_copy_sel.setIcon(get_arrow_right_icon(size=14, double=False))
        self.btn_copy_sel.setIconSize(QSize(14, 14))
        self.btn_copy_sel.setToolTip("Markierte Fotos von links nach rechts kopieren")
        self.btn_copy_sel.clicked.connect(self._transfer_selected_copy)
        center_layout.addWidget(self.btn_copy_sel)

        # Action: Move Selection
        self.btn_move_sel = QPushButton("Verschieben")
        self.btn_move_sel.setObjectName("btnMoveSel")
        self.btn_move_sel.setIcon(get_move_icon(size=14, double=False))
        self.btn_move_sel.setIconSize(QSize(14, 14))
        self.btn_move_sel.setToolTip("Markierte Fotos verschieben (Quelle wird nach Transfer gelöscht)")
        self.btn_move_sel.clicked.connect(self._transfer_selected_move)
        center_layout.addWidget(self.btn_move_sel)

        # Separator line
        sep = QFrame()
        sep.setObjectName("transferSeparator")
        sep.setFrameShape(QFrame.Shape.HLine)
        center_layout.addWidget(sep)

        # Action: Copy All
        self.btn_copy_all = QPushButton("Alle kopieren")
        self.btn_copy_all.setObjectName("btnCopyAll")
        self.btn_copy_all.setIcon(get_arrow_right_icon(size=14, double=True))
        self.btn_copy_all.setIconSize(QSize(14, 14))
        self.btn_copy_all.setToolTip("Alle gefilterten Fotos von links nach rechts kopieren")
        self.btn_copy_all.clicked.connect(self._transfer_all_copy)
        center_layout.addWidget(self.btn_copy_all)

        # Action: Move All
        self.btn_move_all = QPushButton("Alle versch.")
        self.btn_move_all.setObjectName("btnMoveAll")
        self.btn_move_all.setIcon(get_move_icon(size=14, double=True))
        self.btn_move_all.setIconSize(QSize(14, 14))
        self.btn_move_all.setToolTip("Alle gefilterten Fotos verschieben (Quelle wird nach Transfer gelöscht)")
        self.btn_move_all.clicked.connect(self._transfer_all_move)
        center_layout.addWidget(self.btn_move_all)

        # Swap sides button
        self.btn_swap = QPushButton("Tauschen")
        self.btn_swap.setObjectName("compactToolBtn")
        self.btn_swap.setIcon(get_swap_icon(size=13))
        self.btn_swap.setIconSize(QSize(13, 13))
        self.btn_swap.setToolTip("Tauscht die Ordner von Quelle und Ziel")
        self.btn_swap.clicked.connect(self._swap_folders)
        center_layout.addWidget(self.btn_swap)

        center_layout.addStretch()

        # Progress / Status Section (Visible during transfer)
        self.progress_frame = QFrame()
        self.progress_frame.setObjectName("transferProgressFrame")
        self.progress_frame.setVisible(False)
        p_layout = QVBoxLayout(self.progress_frame)
        p_layout.setContentsMargins(4, 4, 4, 4)
        p_layout.setSpacing(4)

        self.lbl_progress = QLabel("Übertrage...")
        self.lbl_progress.setWordWrap(True)
        self.lbl_progress.setStyleSheet("color: #0284c7; font-size: 10px; font-weight: bold;")
        p_layout.addWidget(self.lbl_progress)

        self.bar_progress = QProgressBar()
        self.bar_progress.setObjectName("transferProgressBar")
        self.bar_progress.setFixedHeight(12)
        self.bar_progress.setTextVisible(False)
        p_layout.addWidget(self.bar_progress)

        self.btn_cancel_transfer = QPushButton("✕ Abbrechen")
        self.btn_cancel_transfer.setStyleSheet("background-color: #ef4444; color: white; font-size: 10px; padding: 3px;")
        self.btn_cancel_transfer.clicked.connect(self._cancel_transfer)
        p_layout.addWidget(self.btn_cancel_transfer)

        center_layout.addWidget(self.progress_frame)

        splitter.addWidget(self.center_panel)

        # Right Pane: Destination (NAS / Archive)
        self.pane_dest = TransferPaneWidget(
            title="Speicher (NAS / Archiv / Album)",
            is_source=False,
            config=self.config
        )
        self.pane_dest.setMinimumWidth(260)
        splitter.addWidget(self.pane_dest)
        self.main_splitter = splitter

        # Sizing: Source ~45%, Center ~10%, Dest ~45%
        saved_main_sizes = getattr(self.config, "transfer_main_splitter_sizes", None)
        if saved_main_sizes and len(saved_main_sizes) == 3 and not any(s == 0 for s in saved_main_sizes):
            splitter.setSizes(saved_main_sizes)
        else:
            splitter.setSizes([580, 156, 580])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setStretchFactor(2, 1)

        main_layout.addWidget(splitter)

        # Listen to selection changes to update button states
        self.pane_source.selection_changed.connect(self._update_action_states)
        self.pane_dest.selection_changed.connect(self._update_action_states)
        self._update_action_states()
        self.apply_min_width_policy()

    def save_state(self):
        """Persists all subpane states and main transfer splitter sizes."""
        self.pane_source.save_state()
        self.pane_dest.save_state()
        if hasattr(self, "main_splitter") and self.main_splitter:
            sizes = self.main_splitter.sizes()
            if len(sizes) == 3 and not any(s == 0 for s in sizes):
                self.config.transfer_main_splitter_sizes = sizes

    def apply_min_width_policy(self):
        """Updates minimum width enforcement on both transfer panes."""
        self.pane_source.apply_min_width_policy()
        self.pane_dest.apply_min_width_policy()

    def set_compact_mode(self, compact: bool):
        """Switches transfer workspace between compact laptop (< 1180px) and standard desktop layout."""
        self.pane_source.set_compact_mode(compact)
        self.pane_dest.set_compact_mode(compact)
        if compact:
            self.btn_copy_sel.setText("")
            self.btn_move_sel.setText("")
            self.btn_copy_all.setText("")
            self.btn_move_all.setText("")
            self.btn_swap.setText("")
            self.center_panel.setFixedWidth(46)
        else:
            self.btn_copy_sel.setText("Kopieren")
            self.btn_move_sel.setText("Verschieben")
            self.btn_copy_all.setText("Alle kopieren")
            self.btn_move_all.setText("Alle versch.")
            self.btn_swap.setText("Tauschen")
            self.center_panel.setMinimumWidth(110)
            self.center_panel.setMaximumWidth(160)

    def refresh_defaults(self):
        """Loads default directories from configuration if not yet loaded."""
        if not self.pane_source.current_folder:
            src = None
            if getattr(self.config, "transfer_source_last_folder", "") and Path(self.config.transfer_source_last_folder).exists():
                src = Path(self.config.transfer_source_last_folder)
            elif self.config.transfer_source_dir and Path(self.config.transfer_source_dir).exists():
                src = Path(self.config.transfer_source_dir)
            elif self.config.culling_last_folder and Path(self.config.culling_last_folder).exists():
                src = Path(self.config.culling_last_folder)
            elif self.config.culling_root_folder and Path(self.config.culling_root_folder).exists():
                src = Path(self.config.culling_root_folder)
            elif self.config.target_dir and Path(self.config.target_dir).exists():
                src = Path(self.config.target_dir)
            else:
                src = Path.home() / "Pictures"

            if src and src.exists():
                self.pane_source.load_folder(src)

        if not self.pane_dest.current_folder:
            dst = None
            if getattr(self.config, "transfer_target_last_folder", "") and Path(self.config.transfer_target_last_folder).exists():
                dst = Path(self.config.transfer_target_last_folder)
            elif self.config.transfer_target_dir and Path(self.config.transfer_target_dir).exists():
                dst = Path(self.config.transfer_target_dir)
            elif self.config.nas_archive_dir and Path(self.config.nas_archive_dir).exists():
                dst = Path(self.config.nas_archive_dir)
            elif self.config.family_album_dir and Path(self.config.family_album_dir).exists():
                dst = Path(self.config.family_album_dir)

            if dst and dst.exists():
                self.pane_dest.load_folder(dst)

    def _swap_folders(self):
        """Swaps source and destination folder paths."""
        src = self.pane_source.current_folder
        dst = self.pane_dest.current_folder
        if src and dst:
            self.pane_source.load_folder(dst)
            self.pane_dest.load_folder(src)

    def _update_action_states(self):
        has_sel = len(self.pane_source.get_effective_selected_paths()) > 0
        has_filtered = (
            len(self.pane_source.get_all_filtered_paths(scan_if_hidden=False)) > 0
            or (not self.pane_source._show_files and bool(self.pane_source.current_folder and self.pane_source.current_folder.exists()))
        )
        has_dest = bool(self.pane_dest.current_folder and self.pane_dest.current_folder.exists())

        self.btn_copy_sel.setEnabled(has_sel and has_dest)
        self.btn_move_sel.setEnabled(has_sel and has_dest)
        self.btn_copy_all.setEnabled(has_filtered and has_dest)
        self.btn_move_all.setEnabled(has_filtered and has_dest)

    def _transfer_selected_copy(self):
        files = self.pane_source.get_effective_selected_paths()
        self._start_transfer(files, operation="copy")

    def _transfer_selected_move(self):
        files = self.pane_source.get_effective_selected_paths()
        if not files:
            return
        ret = QMessageBox.question(
            self,
            "Fotos verschieben",
            f"Möchten Sie {len(files)} Datei(en) wirklich nach:\n{self.pane_dest.current_folder}\n\nverschieben?\n"
            f"(Die Dateien werden nach erfolgreichem Transfer aus dem Quellordner gelöscht:\n{self.pane_source.current_folder})",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if ret == QMessageBox.StandardButton.Yes:
            self._start_transfer(files, operation="move")

    def _transfer_all_copy(self):
        files = self.pane_source.get_all_filtered_paths()
        self._start_transfer(files, operation="copy")

    def _transfer_all_move(self):
        files = self.pane_source.get_all_filtered_paths()
        if not files:
            return
        ret = QMessageBox.question(
            self,
            "Alle gefilterten Fotos verschieben",
            f"Möchten Sie ALLE {len(files)} aktuell gefilterten Datei(en) nach:\n{self.pane_dest.current_folder}\n\nverschieben?\n"
            f"(Die Quelldateien im Quellordner werden gelöscht:\n{self.pane_source.current_folder})",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if ret == QMessageBox.StandardButton.Yes:
            self._start_transfer(files, operation="move")

    def _start_transfer(self, files: List[Path], operation: str):
        if not files:
            QMessageBox.information(self, "Keine Auswahl", "Bitte wählen Sie zuerst Dateien zum Übertragen aus.")
            return

        dest = self.pane_dest.current_folder
        if not dest or not dest.exists():
            QMessageBox.warning(self, "Kein Zielordner", "Bitte wählen Sie auf der rechten Seite einen gültigen Zielordner aus.")
            return

        # Prepare UI for active transfer
        self._set_buttons_transferring(True)
        self.progress_frame.setVisible(True)
        self.bar_progress.setValue(0)
        self.bar_progress.setMaximum(len(files))
        op_text = "Kopiere" if operation == "copy" else "Verschiebe"
        self.lbl_progress.setText(f"{op_text} 0/{len(files)}...")

        self._active_worker = TransferWorker(
            files=files,
            destination_dir=dest,
            operation=operation,
            sync_sidecars=self.config.sync_xmp_sidecars
        )
        self._active_worker.progress.connect(self._on_transfer_progress)
        self._active_worker.transfer_finished.connect(self._on_transfer_finished)
        self._active_worker.error.connect(self._on_transfer_error)
        self._active_worker.start()

    def _on_transfer_progress(self, current: int, total: int, filename: str):
        self.bar_progress.setValue(current)
        self.lbl_progress.setText(f"{current}/{total}: {filename}")

    def _cancel_transfer(self):
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            self.lbl_progress.setText("Breche ab...")

    def _on_transfer_finished(self, success_cnt: int, error_cnt: int, total_bytes: int, errors: list):
        self.progress_frame.setVisible(False)
        self._set_buttons_transferring(False)

        # Refresh both panes to reflect new state
        self.pane_source.refresh()
        self.pane_dest.refresh()
        self.pane_source.tree_widget.refresh()
        self.pane_dest.tree_widget.refresh()

        if error_cnt == 0:
            QMessageBox.information(
                self,
                "Übertragung erfolgreich",
                f"{success_cnt} Datei(en) erfolgreich übertragen ({format_size(total_bytes)})."
            )
        else:
            err_sample = "\n".join(errors[:5])
            QMessageBox.warning(
                self,
                "Übertragung mit Fehlern abgeschlossen",
                f"{success_cnt} erfolgreich, {error_cnt} fehlgeschlagen.\n\nFehler:\n{err_sample}"
            )

    def _on_transfer_error(self, message: str):
        self.progress_frame.setVisible(False)
        self._set_buttons_transferring(False)
        QMessageBox.critical(self, "Übertragungsfehler", message)

    def _set_buttons_transferring(self, is_running: bool):
        self.btn_reconcile.setEnabled(not is_running)
        self.btn_copy_sel.setEnabled(not is_running)
        self.btn_move_sel.setEnabled(not is_running)
        self.btn_copy_all.setEnabled(not is_running)
        self.btn_move_all.setEnabled(not is_running)
        self.btn_swap.setEnabled(not is_running)
        if not is_running:
            self._update_action_states()

    def apply_config(self):
        """Refreshes config-dependent labels across both transfer panes."""
        self.pane_source.refresh_color_labels()
        self.pane_dest.refresh_color_labels()

    def _update_reconcile_action_label(self):
        method = getattr(self.config, "transfer_reconcile_method", "filename").lower()
        method_names = {
            "filename": "Dateiname",
            "exif": "EXIF-Aufnahmezeit",
            "sha256": "SHA-256 Prüfsumme"
        }
        name = method_names.get(method, "Dateiname")
        if hasattr(self, "act_reconcile_settings"):
            self.act_reconcile_settings.setText(f"⚙️ Methode: {name}...")
            self.act_reconcile_settings.setToolTip(f"Aktive Abgleich-Methode: {name}. Klicken zum Anpassen in den Programmeinstellungen.")
        self.btn_reconcile.setToolTip(f"Abgleich (nach {name}): Ermittelt links vorhandene, rechts fehlende Dateien und markiert sie zum Kopieren.")

    def _open_reconcile_settings(self):
        from gui_qt.dialogs.settings_dialog import SettingsDialog
        dlg = SettingsDialog(self.config, parent=self, initial_tab=2)
        if dlg.exec():
            self._update_reconcile_action_label()

    def reconcile_missing_jpg(self) -> List[Path]:
        """Checks which JPG files in source are missing in destination and marks them for transfer."""
        return self.reconcile_missing_files("jpg")

    def reconcile_missing_raw(self) -> List[Path]:
        """Checks which RAW files in source are missing in destination and marks them for transfer."""
        return self.reconcile_missing_files("raw")

    def reconcile_missing_both(self) -> List[Path]:
        """Checks which RAW and JPG files in source are missing in destination and marks them for transfer."""
        return self.reconcile_missing_files("both")

    def _set_reconcile_scope(self, scope: str):
        """Persists whether reconciliation checks all, filtered, or currently marked source items."""
        clean_scope = scope if scope in ("all", "filtered", "selected") else "all"
        self.config.transfer_reconcile_scope = clean_scope
        if hasattr(self, "act_reconcile_scope_all"):
            self.act_reconcile_scope_all.setChecked(clean_scope == "all")
        if hasattr(self, "act_reconcile_scope_filtered"):
            self.act_reconcile_scope_filtered.setChecked(clean_scope == "filtered")
        if hasattr(self, "act_reconcile_scope_selected"):
            self.act_reconcile_scope_selected.setChecked(clean_scope == "selected")
        try:
            self.config.save()
        except Exception:
            pass
        self._update_reconcile_action_label()

    def reconcile_missing_files(self, mode: str = "both", scope: Optional[str] = None) -> List[Path]:
        """
        Reconciles source (left) with destination (right).
        Uses the comparison method defined in `self.config.transfer_reconcile_method`:
          - 'filename': identical filename comparison (case-insensitive)
          - 'exif': matching EXIF date_taken (DateTimeOriginal) and media category
          - 'sha256': exact bit-level SHA-256 file content hash
        Selected missing files are marked/checked in pane_source for immediate transfer.
        Returns the list of missing file Paths.
        """
        src_folder = self.pane_source.current_folder
        if not src_folder or not src_folder.exists():
            self.lbl_reconcile_status.setText("Kein Quellordner gewählt")
            self.lbl_reconcile_status.setStyleSheet("color: #f87171; font-size: 9px;")
            return []

        dest_folder = self.pane_dest.current_folder
        if not dest_folder or not dest_folder.exists():
            self.lbl_reconcile_status.setText("Kein Zielordner gewählt")
            self.lbl_reconcile_status.setStyleSheet("color: #f87171; font-size: 9px;")
            return []

        # Ensure source folder is scanned
        if not self.pane_source.all_items:
            self.pane_source.refresh(force_scan=True)

        mode_clean = mode.lower()
        active_scope = (scope or getattr(self.config, "transfer_reconcile_scope", "all") or "all").lower()
        if active_scope == "selected":
            selected_paths = {str(p) for p in self.pane_source.get_effective_selected_paths()}
            if not selected_paths:
                self.lbl_reconcile_status.setText("Keine Dateien links markiert")
                self.lbl_reconcile_status.setStyleSheet("color: #f87171; font-size: 9px;")
                return []
            source_pool = [it for it in self.pane_source.filtered_items if str(it.path) in selected_paths]
        elif active_scope == "filtered":
            source_pool = self.pane_source.filtered_items
        else:
            source_pool = self.pane_source.all_items

        candidate_items: List[TransferItem] = []
        for it in source_pool:
            if mode_clean == "jpg" and not it.is_jpeg:
                continue
            elif mode_clean == "raw" and not it.is_raw:
                continue
            elif mode_clean in ("both", "all") and not (it.is_raw or it.is_jpeg):
                continue
            candidate_items.append(it)

        method = getattr(self.config, "transfer_reconcile_method", "filename").lower()
        if method not in ("filename", "exif", "sha256"):
            method = "filename"

        missing_items: List[TransferItem] = []

        if method == "exif":
            # 1. Parallel EXIF DateTimeOriginal matching (NAS-friendly)
            dest_exif_counts: CounterType[Tuple[str, str]] = Counter()
            dest_filenames: Set[str] = set()
            dest_media_paths: List[Path] = []
            try:
                with os.scandir(dest_folder) as entries:
                    for entry in entries:
                        if entry.is_file():
                            dest_filenames.add(entry.name.lower())
                            p = Path(entry.path)
                            if p.suffix.lower() in ALL_MEDIA_EXTENSIONS:
                                dest_media_paths.append(p)
            except Exception as err:
                self.lbl_reconcile_status.setText(f"Zielfehler: {err}")
                self.lbl_reconcile_status.setStyleSheet("color: #f87171; font-size: 9px;")
                return []

            def _safe_extract(p: Path):
                try:
                    return extract_metadata(p)
                except Exception:
                    return None

            if dest_media_paths:
                with ThreadPoolExecutor(max_workers=min(6, len(dest_media_paths))) as pool:
                    for meta in pool.map(_safe_extract, dest_media_paths):
                        if meta and meta.date_taken:
                            d_str = meta.date_taken.strftime("%Y-%m-%d %H:%M:%S")
                            type_key = "raw" if meta.is_raw else "jpg"
                            dest_exif_counts[(d_str, type_key)] += 1

            if candidate_items:
                src_paths = [it.path for it in candidate_items]
                with ThreadPoolExecutor(max_workers=min(6, len(src_paths))) as pool:
                    src_metas = list(pool.map(_safe_extract, src_paths))
                for it, meta in zip(candidate_items, src_metas):
                    if meta and meta.date_taken:
                        d_str = meta.date_taken.strftime("%Y-%m-%d %H:%M:%S")
                        type_key = "raw" if it.is_raw else "jpg"
                        k = (d_str, type_key)
                        if dest_exif_counts[k] > 0:
                            dest_exif_counts[k] -= 1
                        else:
                            missing_items.append(it)
                    else:
                        if it.name.lower() not in dest_filenames:
                            missing_items.append(it)

        elif method == "sha256":
            # 2. Exact bit-level SHA-256 matching (size pre-filter + parallel 2 MB chunk hashing)
            dest_by_size: Dict[int, List[Path]] = {}
            try:
                with os.scandir(dest_folder) as entries:
                    for entry in entries:
                        if entry.is_file():
                            try:
                                dest_by_size.setdefault(entry.stat(follow_symlinks=False).st_size, []).append(Path(entry.path))
                            except OSError:
                                pass
            except Exception as err:
                self.lbl_reconcile_status.setText(f"Zielfehler: {err}")
                self.lbl_reconcile_status.setStyleSheet("color: #f87171; font-size: 9px;")
                return []

            size_matched_items = [it for it in candidate_items if it.size in dest_by_size]
            missing_items.extend(it for it in candidate_items if it.size not in dest_by_size)

            needed_dest_paths: List[Path] = []
            seen_dest: Set[Path] = set()
            for it in size_matched_items:
                for dp in dest_by_size[it.size]:
                    if dp not in seen_dest:
                        seen_dest.add(dp)
                        needed_dest_paths.append(dp)

            dest_hash_cache: Dict[Path, str] = {}
            if needed_dest_paths:
                with ThreadPoolExecutor(max_workers=min(4, len(needed_dest_paths))) as pool:
                    for dp, h in zip(needed_dest_paths, pool.map(compute_file_sha256, needed_dest_paths)):
                        dest_hash_cache[dp] = h

            if size_matched_items:
                src_paths = [it.path for it in size_matched_items]
                with ThreadPoolExecutor(max_workers=min(4, len(src_paths))) as pool:
                    src_hashes = list(pool.map(compute_file_sha256, src_paths))
                for it, src_hash in zip(size_matched_items, src_hashes):
                    if not any(dest_hash_cache.get(dp) == src_hash for dp in dest_by_size[it.size]):
                        missing_items.append(it)

        else:
            # 3. Default: Filename equality
            dest_filenames = set()
            try:
                with os.scandir(dest_folder) as entries:
                    for entry in entries:
                        if entry.is_file():
                            dest_filenames.add(entry.name.lower())
            except Exception as err:
                self.lbl_reconcile_status.setText(f"Zielfehler: {err}")
                self.lbl_reconcile_status.setStyleSheet("color: #f87171; font-size: 9px;")
                return []

            for it in candidate_items:
                if it.name.lower() not in dest_filenames:
                    missing_items.append(it)

        # Clear existing selection and mark all missing items
        self.pane_source.select_none()
        for it in missing_items:
            self.pane_source._checked_paths.add(str(it.path))

        # Make sure files view is visible on source pane
        if not self.pane_source._show_files:
            self.pane_source.set_files_visible(True)

        # Reset conflicting type filter if active so user can see checked items
        if mode_clean == "jpg" and self.pane_source.combo_type.currentText() == "Nur RAW":
            self.pane_source.combo_type.setCurrentIndex(0)
        elif mode_clean == "raw" and self.pane_source.combo_type.currentText() == "Nur JPG":
            self.pane_source.combo_type.setCurrentIndex(0)

        self.pane_source._populate_views()
        self.pane_source._update_selection_counter()

        # Update feedback UI
        method_labels = {
            "filename": "Name",
            "exif": "EXIF-Zeit",
            "sha256": "SHA-256"
        }
        m_lbl = method_labels.get(method, "Name")
        scope_suffix_map = {
            "filtered": ", Filter",
            "selected": ", Markiert",
        }
        scope_suffix = scope_suffix_map.get(active_scope, "")
        labels = {"jpg": "JPGs", "raw": "RAWs", "both": "RAW & JPG", "all": "Dateien"}
        lbl = labels.get(mode_clean, "Dateien")
        count = len(missing_items)
        if count > 0:
            self.lbl_reconcile_status.setText(f"✓ {count} fehlende {lbl} markiert ({m_lbl}{scope_suffix})")
            self.lbl_reconcile_status.setStyleSheet("color: #4ade80; font-size: 9px; font-weight: bold;")
            self.lbl_reconcile_status.setToolTip(f"{count} {lbl} links gefunden, die im Zielordner fehlen (geprüft nach {m_lbl}{scope_suffix}). Zur Übertragung markiert.")
        else:
            self.lbl_reconcile_status.setText(f"✓ Ziel aktuell (0 {lbl} fehlen, {m_lbl}{scope_suffix})")
            self.lbl_reconcile_status.setStyleSheet("color: #38bdf8; font-size: 9px;")
            self.lbl_reconcile_status.setToolTip(f"Alle {lbl} aus dem Quellordner sind im Zielordner bereits vorhanden (geprüft nach {m_lbl}{scope_suffix}).")

        return [it.path for it in missing_items]

