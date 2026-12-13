"""Culling and Review View (Tab 2 of Vitrina).

Features:
- Responsive full-screen / zoomable image canvas with 100% detail check.
- High-speed keyboard navigation and culling (<kbd>◀</kbd>/<kbd>▶</kbd>, <kbd>A</kbd>/<kbd>D</kbd>).
- Star rating (<kbd>1</kbd>-<kbd>5</kbd>, <kbd>0</kbd>), Color labels, Pick (<kbd>P</kbd>), Reject (<kbd>X</kbd>).
- RAW+JPEG synchronized display with <kbd>J</kbd>/<kbd>R</kbd> instant preview toggle.
- Synchronized XMP sidecar rating updates.
- One-click launch in Darktable (RAW only) and Topaz Photo (JPEG only).
- Configurable rejection execution (move to _Abgelehnt/ or trash).
"""

from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from PIL import Image

from PySide6.QtCore import Qt, Signal, QSize, QTimer, QEasingCurve, QPropertyAnimation, QThreadPool
from PySide6.QtGui import (
    QColor, QFont, QIcon, QImage, QKeyEvent, QKeySequence, QPainter,
    QPainterPath, QPen, QPixmap, QShortcut, QWheelEvent
)
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFileDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
    QInputDialog, QLabel, QListWidget, QListWidgetItem, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QVBoxLayout, QWidget
)

from core.config import AppConfig, COLOR_CATEGORIES
from core.drive_detector import format_size
from core.external_tools import launch_darktable, launch_topaz_photo
from core.project import ProjectManager
from core.thumbnail import generate_thumbnail, load_preview_image
from core.xmp_sync import sync_pair_xmp
from gui_qt.key_navigation import (
    DEFAULT_NAVIGATION_SCHEME, NavShortcutGroup, get_nav_hint, get_nav_labels, is_nav_next, is_nav_prev
)
from gui_qt.models.culling_model import CullingItem, execute_reject_action, merge_folders_images, scan_culling_folder
from gui_qt.styles.icons import (
    fit_pixmap_in_box, get_add_to_project_icon, get_camera_icon, get_check_all_icon, get_clear_icon,
    get_collapse_panel_icon, get_darktable_icon, get_expand_panel_icon,
    get_filmstrip_icon, get_filter_icon, get_folder_icon, get_grid_icon,
    get_refresh_icon, get_tag_icon, get_topaz_icon, get_trash_icon,
    get_zoom_fit_icon, get_zoom_icon
)
from gui_qt.views.culling_filter import CullingFilterCriteria
from gui_qt.views.culling_left_dock import CullingLeftNavigationDock
from gui_qt.views.culling_tree import CullingDirectoryTreeWidget
from gui_qt.widgets.collapsible_box import CollapsibleBox
from gui_qt.workers.culling_worker import CullingScanWorker
from gui_qt.workers.thumb_worker import PreviewSignals, PreviewTask, ThumbnailSignals, ThumbnailTask


class CullingCanvasWidget(QScrollArea):
    """Viewport widget rendering the active photo with smooth scaling, 100% toggle, and pan."""
    toggle_zoom_requested = Signal()
    open_fullscreen_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("cullingCanvas")
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_image = QLabel()
        self.lbl_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_image.setStyleSheet("background: transparent;")
        self.setWidget(self.lbl_image)

        self._pixmap: Optional[QPixmap] = None
        self._zoom_mode: str = "fit"  # "fit" or "actual"
        self.show_placeholder()

    def set_pixmap(self, pixmap: Optional[QPixmap], keep_zoom: bool = False):
        if pixmap is not None:
            self.hide_loading()
        self._pixmap = pixmap
        if not keep_zoom:
            self._zoom_mode = "fit"
        self.update_display()

    def show_placeholder(
        self,
        icon: str = "🖼️",
        title: str = "Kein Foto ausgewählt",
        subtitle: str = "Wählen Sie links einen Ordner oder ein Foto aus"
    ):
        """Displays a clean, styled placeholder banner on the canvas."""
        self._pixmap = None
        self.hide_loading()
        self.lbl_image.setPixmap(QPixmap())
        self.lbl_image.setText(
            f"<div style='text-align: center; padding: 24px;'>"
            f"<div style='font-size: 38px; line-height: 1.2; margin-bottom: 10px;'>{icon}</div>"
            f"<div style='color: #94a3b8; font-size: 14px; font-weight: 600;'>{title}</div>"
            f"<div style='color: #475569; font-size: 11px; margin-top: 5px;'>{subtitle}</div>"
            f"</div>"
        )
        self.lbl_image.setStyleSheet("background: transparent;")
        self.lbl_image.adjustSize()

    def show_loading(self, text: str = "Lade Fotos..."):
        self._pixmap = None
        self.lbl_image.setPixmap(QPixmap())
        self.lbl_image.setText(text)
        self.lbl_image.setStyleSheet("color: #38bdf8; font-size: 16px; font-weight: 600;")
        if not hasattr(self, "_canvas_loading_anim"):
            self._canvas_loading_effect = QGraphicsOpacityEffect(self.lbl_image)
            self.lbl_image.setGraphicsEffect(self._canvas_loading_effect)
            self._canvas_loading_anim = QPropertyAnimation(self._canvas_loading_effect, b"opacity")
            self._canvas_loading_anim.setDuration(1400)
            self._canvas_loading_anim.setStartValue(1.0)
            self._canvas_loading_anim.setKeyValueAt(0.5, 0.2)
            self._canvas_loading_anim.setEndValue(1.0)
            self._canvas_loading_anim.setEasingCurve(QEasingCurve.Type.InOutSine)
            self._canvas_loading_anim.setLoopCount(-1)
        self._canvas_loading_effect.setOpacity(1.0)
        self._canvas_loading_anim.start()

    def hide_loading(self):
        if hasattr(self, "_canvas_loading_anim") and self._canvas_loading_anim.state() == QPropertyAnimation.State.Running:
            self._canvas_loading_anim.stop()
        if hasattr(self, "_canvas_loading_effect"):
            self._canvas_loading_effect.setOpacity(1.0)

    def toggle_zoom(self):
        self._zoom_mode = "actual" if self._zoom_mode == "fit" else "fit"
        self.update_display()
        return self._zoom_mode

    def update_display(self):
        if not self._pixmap or self._pixmap.isNull():
            self.show_placeholder()
            return

        self.lbl_image.setText("")
        if self._zoom_mode == "actual":
            self.lbl_image.setPixmap(self._pixmap)
            self.lbl_image.adjustSize()
        else:
            vp_size = self.viewport().size()
            dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
            target_w = max(10, int(vp_size.width() * dpr))
            target_h = max(10, int(vp_size.height() * dpr))
            scaled = self._pixmap.scaled(
                target_w, target_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            scaled.setDevicePixelRatio(dpr)
            self.lbl_image.setPixmap(scaled)
            self.lbl_image.resize(vp_size)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._zoom_mode == "fit":
            self.update_display()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_fullscreen_requested.emit()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        p = self.parent()
        scheme = DEFAULT_NAVIGATION_SCHEME
        if p and hasattr(p, "config") and p.config:
            scheme = getattr(p.config, "navigation_scheme", DEFAULT_NAVIGATION_SCHEME)
        if is_nav_prev(event.key(), scheme) or is_nav_next(event.key(), scheme):
            if p and hasattr(p, "keyPressEvent"):
                p.keyPressEvent(event)
                return
        super().keyPressEvent(event)

    def wheelEvent(self, event: QWheelEvent):
        p = self.parent()
        cfg = getattr(p, "config", None) if p else None
        if cfg and getattr(cfg, "navigation_enable_mouse_wheel", False) and self._zoom_mode == "fit":
            delta = event.angleDelta().y()
            if delta > 0 and hasattr(p, "_prev_item"):
                p._prev_item()
                event.accept()
                return
            elif delta < 0 and hasattr(p, "_next_item"):
                p._next_item()
                event.accept()
                return
        super().wheelEvent(event)


class FilmstripBar(QScrollArea):
    """Horizontal filmstrip showing card thumbnails, star ratings, and rejection status."""
    item_clicked = Signal(int)
    item_double_clicked = Signal(int)
    selection_changed = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("cullingFilmstrip")
        self.setFixedHeight(120)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.container = QWidget()
        self.layout_strip = QHBoxLayout(self.container)
        self.layout_strip.setContentsMargins(8, 6, 8, 6)
        self.layout_strip.setSpacing(6)
        self.setWidget(self.container)

        self._item_cards: List[QFrame] = []
        self._thumb_cache: Dict[str, QPixmap] = {}
        self._thumb_label_map: Dict[str, List[QLabel]] = {}
        self._pending_thumb_tasks: Set[str] = set()
        self._thumb_signals = ThumbnailSignals()
        self._thumb_signals.thumbnail_ready.connect(self._on_thumbnail_ready)
        self.current_idx: int = -1
        self.selected_indices: Set[int] = set()
        self._anchor_idx: int = -1
        self._scroll_token: int = 0

    def _on_thumbnail_ready(self, path_str: str, qimage: QImage):
        self._pending_thumb_tasks.discard(path_str)
        if qimage and not qimage.isNull():
            dpr = self.devicePixelRatioF() if hasattr(self, "devicePixelRatioF") else 1.0
            target_w = max(10, int(84 * dpr))
            target_h = max(10, int(56 * dpr))
            pix = QPixmap.fromImage(qimage).scaled(
                target_w, target_h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            pix.setDevicePixelRatio(dpr)
            self._thumb_cache[path_str] = pix
            for lbl in self._thumb_label_map.pop(path_str, []):
                try:
                    lbl.setPixmap(pix)
                except RuntimeError:
                    pass

    def _restore_scroll_for_active(self, token: int, prev_scroll: int):
        if token != self._scroll_token:
            return
        if not (0 <= self.current_idx < len(self._item_cards)):
            return
        self.layout_strip.activate()
        self.container.adjustSize()
        hbar = self.horizontalScrollBar()
        if self.current_idx > 0:
            hbar.setValue(min(prev_scroll, hbar.maximum()))
        self.ensureWidgetVisible(self._item_cards[self.current_idx], 100, 0)

    def set_items(self, items: List[CullingItem], current_idx: int = 0):
        prev_scroll = self.horizontalScrollBar().value()
        self._scroll_token += 1
        token = self._scroll_token

        # Clear existing
        while self.layout_strip.count():
            w = self.layout_strip.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._item_cards.clear()
        self._thumb_label_map.clear()

        for idx, it in enumerate(items):
            card = self._create_card(it, idx)
            self.layout_strip.addWidget(card)
            self._item_cards.append(card)

        self.layout_strip.addStretch()
        self.layout_strip.activate()
        self.container.adjustSize()
        self.set_current_index(current_idx)
        QTimer.singleShot(0, lambda t=token, s=prev_scroll: self._restore_scroll_for_active(t, s))

    def _refresh_card_styles(self):
        for i, card in enumerate(self._item_cards):
            is_active = (i == self.current_idx)
            is_selected = (i in self.selected_indices)
            card.setProperty("active", is_active)
            card.setProperty("selected", is_selected)
            card.style().unpolish(card)
            card.style().polish(card)
            card.update()

    def set_current_index(self, idx: int, preserve_selection: bool = False):
        self.current_idx = idx
        if not preserve_selection:
            self.selected_indices = {idx} if 0 <= idx < len(self._item_cards) else set()
            self._anchor_idx = idx if 0 <= idx < len(self._item_cards) else -1
        self._refresh_card_styles()

        # Ensure active card is visible in scroll area
        if 0 <= idx < len(self._item_cards):
            card = self._item_cards[idx]
            self.ensureWidgetVisible(card, 100, 0)

    def set_selection(self, indices: Set[int], current_idx: Optional[int] = None):
        valid = {i for i in indices if 0 <= i < len(self._item_cards)}
        self.selected_indices = valid
        if current_idx is not None and 0 <= current_idx < len(self._item_cards):
            self.current_idx = current_idx
        elif valid and self.current_idx not in valid:
            self.current_idx = min(valid)
        self._refresh_card_styles()

    def select_all(self):
        self.selected_indices = set(range(len(self._item_cards)))
        if self._item_cards and self.current_idx < 0:
            self.current_idx = 0
        self._refresh_card_styles()
        self.selection_changed.emit(sorted(self.selected_indices))

    def _on_card_pressed(self, event, idx: int):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ShiftModifier and self._anchor_idx >= 0:
            lo, hi = min(self._anchor_idx, idx), max(self._anchor_idx, idx)
            rng = set(range(lo, hi + 1))
            if mods & Qt.KeyboardModifier.ControlModifier:
                self.selected_indices |= rng
            else:
                self.selected_indices = rng
            self.current_idx = idx
        elif mods & Qt.KeyboardModifier.ControlModifier:
            if idx in self.selected_indices:
                if len(self.selected_indices) > 1:
                    self.selected_indices.discard(idx)
                    if self.current_idx == idx:
                        self.current_idx = max(self.selected_indices)
            else:
                self.selected_indices.add(idx)
                self.current_idx = idx
            self._anchor_idx = idx
        else:
            self.selected_indices = {idx}
            self._anchor_idx = idx
            self.current_idx = idx

        self._refresh_card_styles()
        self.selection_changed.emit(sorted(self.selected_indices))
        self.item_clicked.emit(self.current_idx)

    @staticmethod
    def _format_card_info(item: CullingItem) -> Tuple[str, str]:
        """Returns (text, stylesheet) for a filmstrip card's info label."""
        stars = "★" * item.rating if item.rating > 0 else ""
        rej_tag = " [X]" if item.is_rejected else ""
        c_sym = AppConfig.get_color_label_emoji(item.color_label) if item.color_label else ""
        c_disp = f" {c_sym}" if c_sym else ""
        _, _, wf_sym = item.workflow_status_info
        wf_display = f" {wf_sym}" if wf_sym != "⚪" else ""
        text = f"{stars}{rej_tag}{c_disp}{wf_display}".strip()
        if item.is_rejected:
            style = "color: #ef4444; font-size: 10px; font-weight: bold;"
        elif item.rating > 0:
            style = "color: #fbbf24; font-size: 11px; font-weight: bold;"
        else:
            style = "color: #64748b; font-size: 10px;"
        return text, style

    def update_card(self, idx: int, item: CullingItem):
        if 0 <= idx < len(self._item_cards):
            card = self._item_cards[idx]
            lbl_info: QLabel = card.findChild(QLabel, "lbl_card_info")
            if lbl_info:
                text, style = self._format_card_info(item)
                lbl_info.setText(text)
                lbl_info.setStyleSheet(style)

    def _create_card(self, it: CullingItem, idx: int) -> QFrame:
        card = QFrame()
        card.setObjectName("filmstripCard")
        card.setFixedSize(92, 104)
        card.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        lbl_thumb = QLabel()
        lbl_thumb.setFixedSize(84, 56)
        lbl_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_thumb.setStyleSheet("background-color: #141518; border-radius: 4px;")
        layout.addWidget(lbl_thumb)

        # Load or generate thumbnail asynchronously in thread pool
        p_str = str(it.current_display_path)
        if p_str in self._thumb_cache:
            lbl_thumb.setPixmap(self._thumb_cache[p_str])
        else:
            self._thumb_label_map.setdefault(p_str, []).append(lbl_thumb)
            if p_str not in self._pending_thumb_tasks:
                self._pending_thumb_tasks.add(p_str)
                task = ThumbnailTask(
                    path=it.current_display_path,
                    key_path=p_str,
                    signals=self._thumb_signals,
                    max_size=(168, 112)
                )
                QThreadPool.globalInstance().start(task)

        lbl_name = QLabel(it.primary_path.stem[:12])
        lbl_name.setStyleSheet("font-size: 9px; color: #cbd5e1; font-weight: 500;")
        lbl_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_name)

        info_text, info_style = self._format_card_info(it)
        lbl_info = QLabel(info_text)
        lbl_info.setObjectName("lbl_card_info")
        lbl_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_info.setStyleSheet(info_style)
        layout.addWidget(lbl_info)

        card.mousePressEvent = lambda e, i=idx: self._on_card_pressed(e, i)
        card.mouseDoubleClickEvent = lambda e, i=idx: self.item_double_clicked.emit(i) if e.button() == Qt.MouseButton.LeftButton else None
        return card


class CullingTabView(QWidget):
    """Main view of Tab 2: Sichten & Sortieren."""
    navigate_to_import_requested = Signal()

    def __init__(self, config: AppConfig, project_manager: Optional[ProjectManager] = None, parent=None):
        super().__init__(parent)
        self.config = config
        self.project_manager = project_manager or ProjectManager(config)
        self.items: List[CullingItem] = []
        self.filtered_items: List[CullingItem] = []
        self._current_filter: Optional[CullingFilterCriteria] = None
        self.current_idx: int = -1
        self.selected_indices: Set[int] = set()
        self._grid_thumb_map: Dict[str, List[int]] = {}
        self._grid_thumb_signals = ThumbnailSignals()
        self._grid_thumb_signals.thumbnail_ready.connect(self._on_grid_thumbnail_ready)
        self.current_folder: Optional[Path] = None
        self._scan_worker: Optional[CullingScanWorker] = None

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # High-speed LRU preview cache & lookahead preloading
        self._preview_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._max_preview_cache_size: int = 24
        self._preview_signals = PreviewSignals()
        self._preview_signals.preview_ready.connect(self._on_preview_ready)
        self._prefetched_paths: Set[str] = set()

        self._setup_ui()

    def _setup_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(0)

        # Ultrawide Splitter: Left Sidebar for Controls, Right Workspace for Maximum Height Canvas
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setOpaqueResize(True)
        self.splitter.setHandleWidth(7)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)

        # -------------------------------------------------------------
        # PANE 1: LEFT NAVIGATION DOCK (Verzeichnisse & Filter)
        # -------------------------------------------------------------
        self.left_dock = CullingLeftNavigationDock(self.config, self)
        self.left_dock.folder_selected.connect(self._on_tree_folder_selected)
        self.left_dock.filter_changed.connect(self._on_filter_changed)
        self.left_dock.tree_view.root_changed.connect(self._on_tree_root_changed)
        self.left_dock.tree_view.merge_requested.connect(self._open_merge_folders_dialog)
        self.splitter.addWidget(self.left_dock)
        self.dir_tree = self.left_dock.tree_view

        # -------------------------------------------------------------
        # PANE 2: CONTROLS SIDEBAR (Ratings, Editors, Stats)
        # -------------------------------------------------------------
        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar_scroll = self.sidebar_scroll

        self.sidebar_content = QWidget()
        sidebar_content = self.sidebar_content
        sidebar_layout = QVBoxLayout(sidebar_content)
        sidebar_layout.setContentsMargins(4, 4, 6, 4)
        sidebar_layout.setSpacing(6)

        # 1. Compact Current Folder Bar
        card_folder = QFrame()
        card_folder.setObjectName("cullingSidebarCard")
        layout_folder = QVBoxLayout(card_folder)
        layout_folder.setContentsMargins(6, 6, 6, 6)
        layout_folder.setSpacing(4)

        folder_head = QHBoxLayout()
        lbl_sec_folder = QLabel("AKTUELLER ORDNER")
        lbl_sec_folder.setObjectName("sectionSubTitle")
        lbl_sec_folder.setStyleSheet("font-size: 10px; font-weight: bold;")
        folder_head.addWidget(lbl_sec_folder, stretch=1)

        self.btn_merge_folders = QPushButton()
        self.btn_merge_folders.setObjectName("compactToolBtn")
        self.btn_merge_folders.setIcon(get_folder_icon(size=13))
        self.btn_merge_folders.setIconSize(QSize(13, 13))
        self.btn_merge_folders.setFixedSize(24, 22)
        self.btn_merge_folders.setToolTip("Bilder aus mehreren Ordnern zusammenführen (z. B. Tage → Monat)")
        self.btn_merge_folders.clicked.connect(lambda: self._open_merge_folders_dialog())
        folder_head.addWidget(self.btn_merge_folders)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("compactToolBtn")
        self.btn_refresh.setIcon(get_refresh_icon(size=13))
        self.btn_refresh.setIconSize(QSize(13, 13))
        self.btn_refresh.setFixedSize(24, 22)
        self.btn_refresh.setToolTip("Ordner neu scannen")
        self.btn_refresh.clicked.connect(self.refresh_current_folder)
        folder_head.addWidget(self.btn_refresh)
        layout_folder.addLayout(folder_head)

        self.lbl_folder_path = QLabel("Kein Ordner ausgewählt")
        self.lbl_folder_path.setStyleSheet("color: #0284c7; font-size: 11px; font-weight: 500;")
        self.lbl_folder_path.setWordWrap(True)
        self.lbl_folder_path.setMinimumWidth(0)
        self.lbl_folder_path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout_folder.addWidget(self.lbl_folder_path)

        # Scanning Progress Frame
        self.progress_frame = QFrame()
        self.progress_frame.setObjectName("cullingScanFrame")
        prog_layout = QVBoxLayout(self.progress_frame)
        prog_layout.setContentsMargins(6, 4, 6, 4)
        prog_layout.setSpacing(4)

        prog_head = QHBoxLayout()
        self.lbl_scan_status = QLabel("Lese Fotos ein...")
        self.lbl_scan_status.setStyleSheet("color: #0284c7; font-weight: 600; font-size: 10px;")
        self.lbl_scan_status.setWordWrap(True)
        self.lbl_scan_status.setMinimumWidth(0)
        self.lbl_scan_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        prog_head.addWidget(self.lbl_scan_status, stretch=1)

        self.btn_cancel_scan = QPushButton("✕")
        self.btn_cancel_scan.setFixedSize(20, 20)
        self.btn_cancel_scan.setToolTip("Scan abbrechen")
        self.btn_cancel_scan.setStyleSheet("background-color: #dc2626; color: white; border: none; border-radius: 3px; font-size: 10px; font-weight: bold;")
        self.btn_cancel_scan.clicked.connect(self._cancel_scan)
        prog_head.addWidget(self.btn_cancel_scan)
        prog_layout.addLayout(prog_head)

        self.scan_progress_bar = QProgressBar()
        self.scan_progress_bar.setObjectName("cullingScanProgress")
        self.scan_progress_bar.setFixedHeight(8)
        self.scan_progress_bar.setRange(0, 100)
        self.scan_progress_bar.setValue(0)
        self.scan_progress_bar.setTextVisible(False)
        prog_layout.addWidget(self.scan_progress_bar)
        self.progress_frame.setVisible(False)
        layout_folder.addWidget(self.progress_frame)

        self.btn_choose_folder = self.dir_tree.btn_change_root
        self.box_folder = card_folder
        sidebar_layout.addWidget(card_folder)

        # 2. Card: Active Photo & Navigation
        card_photo = QFrame()
        card_photo.setObjectName("cullingSidebarCard")
        layout_photo = QVBoxLayout(card_photo)
        layout_photo.setContentsMargins(6, 6, 6, 6)
        layout_photo.setSpacing(6)

        lbl_sec_photo = QLabel("AKTIVES FOTO")
        lbl_sec_photo.setObjectName("sectionSubTitle")
        lbl_sec_photo.setStyleSheet("font-size: 11px; font-weight: bold;")
        layout_photo.addWidget(lbl_sec_photo)

        self.lbl_active_name = QLabel("Kein Foto ausgewählt")
        self.lbl_active_name.setStyleSheet("color: #64748b; font-size: 11px; font-weight: 500;")
        self.lbl_active_name.setWordWrap(True)
        layout_photo.addWidget(self.lbl_active_name)

        self.lbl_active_path = QLabel("")
        self.lbl_active_path.setStyleSheet("color: #64748b; font-size: 10px;")
        self.lbl_active_path.setWordWrap(True)
        self.lbl_active_path.setVisible(False)
        layout_photo.addWidget(self.lbl_active_path)

        # Badges row
        badges_layout = QHBoxLayout()
        badges_layout.setSpacing(6)
        self.lbl_pair_badge = QLabel("")
        self.lbl_pair_badge.setStyleSheet("background-color: #0284c7; color: white; border-radius: 4px; padding: 2px 6px; font-size: 10px; font-weight: bold;")
        self.lbl_pair_badge.setVisible(False)
        badges_layout.addWidget(self.lbl_pair_badge)

        self.btn_toggle_raw_jpg = QPushButton("Ansicht: Auto")
        self.btn_toggle_raw_jpg.setObjectName("cullingToggleRawJpg")
        self.btn_toggle_raw_jpg.setToolTip("Zwischen JPEG und RAW Ansicht umschalten (Taste J oder R)")
        self.btn_toggle_raw_jpg.clicked.connect(self._toggle_raw_jpg_view)
        self.btn_toggle_raw_jpg.setVisible(False)
        badges_layout.addWidget(self.btn_toggle_raw_jpg)
        badges_layout.addStretch()
        layout_photo.addLayout(badges_layout)

        # Navigation row
        nav_layout = QHBoxLayout()
        nav_layout.setSpacing(4)
        _scheme = self.config.navigation_scheme if self.config else DEFAULT_NAVIGATION_SCHEME
        _prev_lbl, _next_lbl = get_nav_labels(_scheme)
        _hint = get_nav_hint(_scheme)
        self.btn_prev = QPushButton(_prev_lbl)
        self.btn_prev.setObjectName("cullingNavBtn")
        self.btn_prev.setToolTip(f"Vorheriges Foto ({_hint})")
        self.btn_prev.clicked.connect(self._prev_item)
        nav_layout.addWidget(self.btn_prev)

        self.btn_next = QPushButton(_next_lbl)
        self.btn_next.setObjectName("cullingNavBtn")
        self.btn_next.setToolTip(f"Nächstes Foto ({_hint})")
        self.btn_next.clicked.connect(self._next_item)
        nav_layout.addWidget(self.btn_next)
        layout_photo.addLayout(nav_layout)

        # Zoom Button
        self.btn_zoom = QPushButton("100% Schärfelupe [F]")
        self.btn_zoom.setObjectName("cullingZoomBtn")
        self.btn_zoom.setIcon(get_zoom_icon())
        self.btn_zoom.clicked.connect(self._toggle_canvas_zoom)
        layout_photo.addWidget(self.btn_zoom)

        sidebar_layout.addWidget(card_photo)

        # 3. Card: Rating & Culling
        card_rating = QFrame()
        card_rating.setObjectName("cullingSidebarCard")
        layout_rating = QVBoxLayout(card_rating)
        layout_rating.setContentsMargins(6, 6, 6, 6)
        layout_rating.setSpacing(6)

        lbl_sec_rating = QLabel("BEWERTUNG & CULLING")
        lbl_sec_rating.setObjectName("sectionSubTitle")
        lbl_sec_rating.setStyleSheet("font-size: 11px; font-weight: bold;")
        layout_rating.addWidget(lbl_sec_rating)

        # Stars row
        stars_layout = QHBoxLayout()
        stars_layout.setSpacing(4)
        self.star_buttons = []
        for s in range(1, 6):
            btn = QPushButton(f"{s}★")
            btn.setObjectName("cullingStarBtn")
            btn.setFixedHeight(26)
            btn.setToolTip(f"Mit {s} Stern(en) bewerten (Taste {s})")
            btn.clicked.connect(lambda _, val=s: self.set_current_rating(val))
            stars_layout.addWidget(btn)
            self.star_buttons.append(btn)

        self.btn_star_zero = QPushButton("0")
        self.btn_star_zero.setObjectName("cullingZeroBtn")
        self.btn_star_zero.setFixedSize(26, 26)
        self.btn_star_zero.setToolTip("Bewertung entfernen (Taste 0)")
        self.btn_star_zero.clicked.connect(lambda: self.set_current_rating(0))
        stars_layout.addWidget(self.btn_star_zero)
        layout_rating.addLayout(stars_layout)

        # Pick & Reject row
        pick_rej_layout = QHBoxLayout()
        pick_rej_layout.setSpacing(6)
        self.btn_pick = QPushButton("Behalten [P]")
        self.btn_pick.setObjectName("cullingPickBtn")
        self.btn_pick.setIcon(get_check_all_icon("#4ade80", 13))
        self.btn_pick.setIconSize(QSize(13, 13))
        self.btn_pick.clicked.connect(self._toggle_pick)
        pick_rej_layout.addWidget(self.btn_pick)

        self.btn_reject = QPushButton("Ablehnen [X]")
        self.btn_reject.setObjectName("cullingRejectBtn")
        self.btn_reject.setIcon(get_clear_icon("#f87171", 13))
        self.btn_reject.setIconSize(QSize(13, 13))
        self.btn_reject.clicked.connect(self._toggle_reject)
        pick_rej_layout.addWidget(self.btn_reject)
        layout_rating.addLayout(pick_rej_layout)

        # Color Categories row (6 = Rot, 7 = Grün, 9 = Blau)
        color_layout = QHBoxLayout()
        color_layout.setSpacing(4)
        self.color_buttons: Dict[str, QPushButton] = {}
        for c_key, c_name, c_shortcut, _, c_emoji in COLOR_CATEGORIES:
            btn = QPushButton(f"{c_emoji} {c_name} [{c_shortcut}]")
            btn.setObjectName("cullingColorBtn")
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda _, k=c_key: self.toggle_color_label(k))
            color_layout.addWidget(btn, stretch=1)
            self.color_buttons[c_key] = btn

        self.btn_color_clear = QPushButton("✕")
        self.btn_color_clear.setObjectName("cullingZeroBtn")
        self.btn_color_clear.setFixedSize(26, 26)
        self.btn_color_clear.setToolTip("Farbkategorie entfernen")
        self.btn_color_clear.clicked.connect(lambda: self.set_color_label(""))
        color_layout.addWidget(self.btn_color_clear)
        layout_rating.addLayout(color_layout)
        self.refresh_color_labels()

        sidebar_layout.addWidget(card_rating)

        # 3b. Card: Workflow & Editing Status
        card_wf = QFrame()
        card_wf.setObjectName("cullingSidebarCard")
        layout_wf = QVBoxLayout(card_wf)
        layout_wf.setContentsMargins(6, 6, 6, 6)
        layout_wf.setSpacing(6)

        wf_head = QHBoxLayout()
        lbl_sec_wf = QLabel("WORKFLOW-STAND")
        lbl_sec_wf.setObjectName("sectionSubTitle")
        lbl_sec_wf.setStyleSheet("font-size: 11px; font-weight: bold;")
        wf_head.addWidget(lbl_sec_wf, stretch=1)

        self.lbl_wf_badge = QLabel("Ungeprüft")
        self.lbl_wf_badge.setObjectName("cullingWfBadge")
        wf_head.addWidget(self.lbl_wf_badge)
        layout_wf.addLayout(wf_head)

        wf_btn_layout = QHBoxLayout()
        wf_btn_layout.setSpacing(4)

        self.btn_wf_sooc = QPushButton("SOOC [Q]")
        self.btn_wf_sooc.setObjectName("cullingWfBtn")
        self.btn_wf_sooc.setIcon(get_camera_icon("#38bdf8", 12))
        self.btn_wf_sooc.setIconSize(QSize(12, 12))
        self.btn_wf_sooc.setToolTip("Qualität passt direkt aus Kamera (Taste Q)")
        self.btn_wf_sooc.clicked.connect(lambda: self.set_workflow_status("SOOC_OK"))
        wf_btn_layout.addWidget(self.btn_wf_sooc)

        self.btn_wf_to_edit = QPushButton("Bearb. [B]")
        self.btn_wf_to_edit.setObjectName("cullingWfBtn")
        self.btn_wf_to_edit.setIcon(get_tag_icon("#fbbf24", 12))
        self.btn_wf_to_edit.setIconSize(QSize(12, 12))
        self.btn_wf_to_edit.setToolTip("Soll noch nachbearbeitet werden (Taste B)")
        self.btn_wf_to_edit.clicked.connect(lambda: self.set_workflow_status("TO_EDIT"))
        wf_btn_layout.addWidget(self.btn_wf_to_edit)

        self.btn_wf_done = QPushButton("Fertig [E]")
        self.btn_wf_done.setObjectName("cullingWfBtn")
        self.btn_wf_done.setIcon(get_check_all_icon("#4ade80", 12))
        self.btn_wf_done.setIconSize(QSize(12, 12))
        self.btn_wf_done.setToolTip("Bearbeitung abgeschlossen / Exportiert (Taste E)")
        self.btn_wf_done.clicked.connect(lambda: self.set_workflow_status("EDITED"))
        wf_btn_layout.addWidget(self.btn_wf_done)

        layout_wf.addLayout(wf_btn_layout)
        sidebar_layout.addWidget(card_wf)

        # 4. Card: External Editors & Reject Processing
        card_external = QFrame()
        card_external.setObjectName("cullingSidebarCard")
        layout_ext = QVBoxLayout(card_external)
        layout_ext.setContentsMargins(6, 6, 6, 6)
        layout_ext.setSpacing(6)

        lbl_sec_ext = QLabel("EXTERNE EDITOREN")
        lbl_sec_ext.setObjectName("sectionSubTitle")
        lbl_sec_ext.setStyleSheet("font-size: 11px; font-weight: bold;")
        layout_ext.addWidget(lbl_sec_ext)

        self.lbl_ext_selected = QLabel("Ausgewählt: –")
        self.lbl_ext_selected.setStyleSheet("color: #a1a1aa; font-size: 11px; font-weight: 600;")
        self.lbl_ext_selected.setToolTip("Anzahl der aktuell ausgewählten Bilder, die beim Klick auf Darktable/Topaz übergeben werden")
        layout_ext.addWidget(self.lbl_ext_selected)

        self.btn_darktable = QPushButton("Darktable (RAW) [Strg+D]")
        self.btn_darktable.setObjectName("cullingDarktableBtn")
        self.btn_darktable.setIcon(get_darktable_icon("#f472b6", 13))
        self.btn_darktable.setIconSize(QSize(13, 13))
        self.btn_darktable.setToolTip("In Darktable öffnen (RAW) [Strg+D]: Übergibt markierte RAW-Fotos an Darktable")
        self.btn_darktable.clicked.connect(self._launch_darktable)
        layout_ext.addWidget(self.btn_darktable)

        self.btn_topaz = QPushButton("Topaz Photo (JPEG) [Strg+T]")
        self.btn_topaz.setObjectName("cullingTopazBtn")
        self.btn_topaz.setIcon(get_topaz_icon("#38bdf8", 13))
        self.btn_topaz.setIconSize(QSize(13, 13))
        self.btn_topaz.setToolTip("In Topaz Photo öffnen (JPEG) [Strg+T]: Übergibt markierte JPEGs an Topaz Photo AI")
        self.btn_topaz.clicked.connect(self._launch_topaz)
        layout_ext.addWidget(self.btn_topaz)

        self.btn_add_to_project = QPushButton("+ Projekt [+]")
        self.btn_add_to_project.setObjectName("cullingToggleFilmstripBtn")
        self.btn_add_to_project.setIcon(get_add_to_project_icon("#38bdf8", 13))
        self.btn_add_to_project.setIconSize(QSize(13, 13))
        self.btn_add_to_project.setToolTip("Aktuelles Bild oder Mehrfachauswahl für das aktive Projekt markieren [+]")
        self.btn_add_to_project.clicked.connect(self.add_selected_to_project)
        layout_ext.addWidget(self.btn_add_to_project)

        self.btn_apply_reject = QPushButton("Aussortierte verarbeiten")
        self.btn_apply_reject.setObjectName("cullingApplyRejectBtn")
        self.btn_apply_reject.setIcon(get_trash_icon("#f87171", 13))
        self.btn_apply_reject.setIconSize(QSize(13, 13))
        self.btn_apply_reject.setToolTip("Aussortierte verarbeiten: Führt die konfigurierte Aktion für alle mit [X] abgelehnten Fotos aus")
        self.btn_apply_reject.clicked.connect(self._apply_reject_action)
        layout_ext.addWidget(self.btn_apply_reject)

        sidebar_layout.addWidget(card_external)

        # 5. Card: Compact Statistics Summary
        card_stats = QFrame()
        card_stats.setObjectName("cullingSidebarCard")
        layout_stats = QVBoxLayout(card_stats)
        layout_stats.setContentsMargins(6, 5, 6, 5)
        layout_stats.setSpacing(2)

        self.lbl_stats = QLabel("Kein Ordner geöffnet")
        self.lbl_stats.setStyleSheet("color: #64748b; font-size: 11px;")
        self.lbl_stats.setWordWrap(True)
        layout_stats.addWidget(self.lbl_stats)

        sidebar_layout.addWidget(card_stats)
        sidebar_layout.addStretch()

        sidebar_scroll.setWidget(sidebar_content)
        self.splitter.addWidget(sidebar_scroll)

        # -------------------------------------------------------------
        # RIGHT WORKSPACE: Maximal Height Canvas & Optional Filmstrip
        # -------------------------------------------------------------
        workspace_container = QWidget()
        workspace_container.setMinimumWidth(240)
        workspace_layout = QVBoxLayout(workspace_container)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(2)

        # Minimal Top Toolbar on the image canvas (Filmstrip Toggle & Photo Details)
        top_strip = QFrame()
        top_strip.setObjectName("cullingCanvasTopStrip")
        top_strip.setMinimumWidth(0)
        top_strip.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        strip_layout = QHBoxLayout(top_strip)
        strip_layout.setContentsMargins(4, 2, 4, 2)
        strip_layout.setSpacing(8)

        self.lbl_canvas_name = QLabel("Kein Foto ausgewählt")
        self.lbl_canvas_name.setStyleSheet("color: #64748b; font-weight: 500; font-size: 11px;")
        self.lbl_canvas_name.setMinimumWidth(0)
        strip_layout.addWidget(self.lbl_canvas_name)

        self.lbl_canvas_path = QLabel("")
        self.lbl_canvas_path.setObjectName("cullingCanvasPathBadge")
        self.lbl_canvas_path.setMinimumWidth(0)
        self.lbl_canvas_path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_canvas_path.setVisible(False)
        strip_layout.addWidget(self.lbl_canvas_path)

        self.lbl_canvas_rating = QLabel("")
        self.lbl_canvas_rating.setStyleSheet("color: #d97706; font-size: 11px; font-weight: bold;")
        self.lbl_canvas_rating.setVisible(False)
        strip_layout.addWidget(self.lbl_canvas_rating)

        self.lbl_canvas_meta = QLabel("")
        self.lbl_canvas_meta.setStyleSheet("color: #64748b; font-size: 11px;")
        self.lbl_canvas_meta.setMinimumWidth(0)
        self.lbl_canvas_meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_canvas_meta.setVisible(False)
        strip_layout.addWidget(self.lbl_canvas_meta)

        self.lbl_selection_badge = QLabel("")
        self.lbl_selection_badge.setStyleSheet(
            "background-color: #2c2f35; color: #e4e4e7; border: 1px solid #484c55; "
            "border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 600;"
        )
        self.lbl_selection_badge.setVisible(False)
        strip_layout.addWidget(self.lbl_selection_badge)

        strip_layout.addStretch()

        self.btn_toggle_grid = QPushButton("Raster [G]")
        self.btn_toggle_grid.setObjectName("cullingToggleFilmstripBtn")
        self.btn_toggle_grid.setIcon(get_grid_icon(size=14))
        self.btn_toggle_grid.setIconSize(QSize(14, 14))
        self.btn_toggle_grid.setToolTip("Zwischen Einzelbild- und Rasteransicht mit Mehrfachauswahl wechseln [G]")
        self.btn_toggle_grid.clicked.connect(self._toggle_grid_view)
        strip_layout.addWidget(self.btn_toggle_grid)

        self.btn_toggle_filter = QPushButton("Filter")
        self.btn_toggle_filter.setObjectName("cullingToggleFilmstripBtn")
        self.btn_toggle_filter.setIcon(get_filter_icon(size=14))
        self.btn_toggle_filter.setIconSize(QSize(14, 14))
        self.btn_toggle_filter.setToolTip("Bilder-Filter im linken Dock öffnen")
        self.btn_toggle_filter.clicked.connect(lambda: self.left_dock.show_tab(1))
        strip_layout.addWidget(self.btn_toggle_filter)

        is_strip_vis = getattr(self.config, "culling_show_filmstrip", True)
        self.btn_toggle_filmstrip = QPushButton("Filmstreifen ausblenden [T]" if is_strip_vis else "Filmstreifen einblenden [T]")
        self.btn_toggle_filmstrip.setObjectName("cullingToggleFilmstripBtn")
        self.btn_toggle_filmstrip.setIcon(get_filmstrip_icon(size=14))
        self.btn_toggle_filmstrip.setIconSize(QSize(14, 14))
        self.btn_toggle_filmstrip.clicked.connect(self._toggle_filmstrip)
        strip_layout.addWidget(self.btn_toggle_filmstrip)

        workspace_layout.addWidget(top_strip)

        # Workspace Stack: Single Canvas (0) & Multi-select Thumbnail Grid (1)
        self.workspace_stack = QStackedWidget(self)

        self.canvas = CullingCanvasWidget(self)
        self.canvas.toggle_zoom_requested.connect(self._update_zoom_btn_text)
        self.canvas.open_fullscreen_requested.connect(self._open_fullscreen_preview)
        self.workspace_stack.addWidget(self.canvas)

        self.grid_list = QListWidget(self)
        self.grid_list.setObjectName("cullingGridList")
        self.grid_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.grid_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.grid_list.setMovement(QListWidget.Movement.Static)
        self.grid_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.grid_list.setIconSize(QSize(160, 120))
        self.grid_list.setGridSize(QSize(184, 168))
        self.grid_list.setSpacing(8)
        self.grid_list.setWordWrap(True)
        self.grid_list.setUniformItemSizes(True)
        self.grid_list.itemSelectionChanged.connect(self._on_grid_selection_changed)
        self.grid_list.itemDoubleClicked.connect(self._on_grid_item_double_clicked)
        self.workspace_stack.addWidget(self.grid_list)

        workspace_layout.addWidget(self.workspace_stack, stretch=1)
        if getattr(self.config, "culling_view_mode", "single") == "grid":
            self.workspace_stack.setCurrentIndex(1)
            self.btn_toggle_grid.setText("Einzelbild [G]")

        # Filmstrip Bar: Docked at bottom (can be collapsed with T)
        self.filmstrip = FilmstripBar(self)
        self.filmstrip.setVisible(is_strip_vis)
        self.filmstrip.item_clicked.connect(self._on_filmstrip_item_clicked)
        self.filmstrip.selection_changed.connect(self._on_filmstrip_selection_changed)
        self.filmstrip.item_double_clicked.connect(self._open_fullscreen_preview_at_index)
        workspace_layout.addWidget(self.filmstrip)

        self.splitter.addWidget(workspace_container)

        self._sync_sidebar_min_width()

        # Splitter sizing: Directory tree ~280px, Controls >= min width, Right canvas gets rest
        if getattr(self.config, "culling_splitter_sizes", None) and len(self.config.culling_splitter_sizes) == 3:
            sizes = list(self.config.culling_splitter_sizes)
            sizes[1] = max(sizes[1], self.sidebar_scroll.minimumWidth())
            self.splitter.setSizes(sizes)
        else:
            self.splitter.setSizes([280, max(320, self.sidebar_scroll.minimumWidth()), 1800])
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setStretchFactor(2, 1)
        self._initial_splitter_applied: bool = False

        main_layout.addWidget(self.splitter)
        self._set_photo_actions_enabled(False)
        self._setup_nav_shortcuts()

    def _setup_nav_shortcuts(self):
        """Registers window-level shortcuts for the active navigation scheme."""
        self._nav_shortcuts = NavShortcutGroup(
            self,
            on_prev=self._prev_item,
            on_next=self._next_item,
            get_scheme=lambda: self.config.navigation_scheme if self.config else DEFAULT_NAVIGATION_SCHEME,
            can_handle=self._can_handle_nav_shortcut,
        )
        self._select_all_shortcut = QShortcut(QKeySequence.StandardKey.SelectAll, self)
        self._select_all_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._select_all_shortcut.activated.connect(self._on_select_all_shortcut)
        self._project_add_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Plus), self)
        self._project_add_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._project_add_shortcut.activated.connect(self._on_project_add_shortcut)

    def _can_handle_nav_shortcut(self) -> bool:
        from PySide6.QtWidgets import (
            QAbstractSpinBox, QApplication, QLineEdit, QPlainTextEdit, QTextEdit, QTreeView
        )
        if not self.isVisible() or not self.filtered_items:
            return False
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QTreeView)):
            return False
        if isinstance(fw, QComboBox) and fw.view() and fw.view().isVisible():
            return False
        return True

    def _on_shortcut_prev(self):
        if self._can_handle_nav_shortcut():
            self._prev_item()

    def _on_shortcut_next(self):
        if self._can_handle_nav_shortcut():
            self._next_item()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_sidebar_min_width()
        if not self._initial_splitter_applied:
            QTimer.singleShot(0, self._apply_initial_splitter_sizes)
        else:
            QTimer.singleShot(0, self._sync_sidebar_min_width)

    def _apply_initial_splitter_sizes(self):
        """Applies saved or default splitter sizes once the widget has real geometry."""
        self._sync_sidebar_min_width()
        if self._initial_splitter_applied or not hasattr(self, "splitter") or self.splitter.width() < 300:
            return
        self._initial_splitter_applied = True
        total_w = self.splitter.width()
        mid_min = self.sidebar_scroll.minimumWidth()
        if getattr(self.config, "culling_splitter_sizes", None) and len(self.config.culling_splitter_sizes) == 3:
            sizes = list(self.config.culling_splitter_sizes)
            sizes[0] = max(self.left_dock.minimumWidth(), sizes[0])
            sizes[1] = max(mid_min, sizes[1])
            sizes[2] = max(200, total_w - sizes[0] - sizes[1])
            self.splitter.setSizes(sizes)
        else:
            left_w = 280
            mid_w = max(320, mid_min)
            right_w = max(200, total_w - left_w - mid_w)
            self.splitter.setSizes([left_w, mid_w, right_w])

    def _sync_sidebar_min_width(self):
        """Enforces or relaxes minimum sidebar widths according to config.enforce_sidebar_min_width."""
        if hasattr(self, "left_dock") and self.left_dock:
            self.left_dock.apply_min_width_policy()
        if not hasattr(self, "sidebar_scroll") or not hasattr(self, "sidebar_content"):
            return
        enforce = bool(getattr(self.config, "enforce_sidebar_min_width", True))
        content_min_w = self.sidebar_content.minimumSizeHint().width()
        sb_w = self.sidebar_scroll.verticalScrollBar().sizeHint().width() or 12
        enforced_min_w = max(250, content_min_w + sb_w + 4)
        if enforce:
            self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.sidebar_scroll.horizontalScrollBar().setValue(0)
            self.sidebar_scroll.setMinimumWidth(enforced_min_w)
            self.sidebar_scroll.setMaximumWidth(16777215)
            if hasattr(self, "splitter") and self.splitter:
                sizes = self.splitter.sizes()
                if len(sizes) == 3 and sizes[1] > 0 and sizes[1] < enforced_min_w:
                    diff = enforced_min_w - sizes[1]
                    sizes[1] = enforced_min_w
                    sizes[2] = max(120, sizes[2] - diff)
                    self.splitter.setSizes(sizes)
        else:
            self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            self.sidebar_scroll.setMinimumWidth(60)
            self.sidebar_scroll.setMaximumWidth(16777215)

    def _on_splitter_moved(self, pos: int, index: int):
        """Remembers the user-chosen left dock width across collapse/expand cycles."""
        if hasattr(self, "left_dock") and self.left_dock and not self.left_dock.is_collapsed:
            sizes = self.splitter.sizes()
            if sizes and sizes[0] >= 48:
                self.left_dock.expanded_width = sizes[0]

    def _set_photo_actions_enabled(self, enabled: bool):
        """Enables or disables photo-specific controls (culling, zoom, rating, workflow, editors)."""
        has_items = enabled and bool(self.filtered_items and 0 <= self.current_idx < len(self.filtered_items))
        self.btn_prev.setEnabled(has_items and self.current_idx > 0)
        self.btn_next.setEnabled(has_items and self.current_idx < len(self.filtered_items) - 1)
        self.btn_zoom.setEnabled(has_items)
        for btn in self.star_buttons:
            btn.setEnabled(has_items)
        if hasattr(self, "btn_star_zero"):
            self.btn_star_zero.setEnabled(has_items)
        self.btn_pick.setEnabled(has_items)
        self.btn_reject.setEnabled(has_items)
        self.btn_wf_sooc.setEnabled(has_items)
        self.btn_wf_to_edit.setEnabled(has_items)
        self.btn_wf_done.setEnabled(has_items)
        if hasattr(self, "btn_darktable"):
            self.btn_darktable.setEnabled(has_items)
        if hasattr(self, "btn_topaz"):
            self.btn_topaz.setEnabled(has_items)
        if hasattr(self, "btn_apply_reject"):
            self.btn_apply_reject.setEnabled(has_items)

    def _on_tree_root_changed(self, new_root: Path):
        self.config.culling_root_folder = str(new_root)
        try:
            self.config.save()
        except Exception:
            pass
        if not self.current_folder or not self.current_folder.exists() or not str(self.current_folder.resolve()).startswith(str(new_root.resolve())):
            self.load_folder(new_root)

    def load_folder(self, folder: Path):
        """Loads and scans photos from folder into the Culling workflow with progress display."""
        if not folder or not folder.exists() or not folder.is_dir():
            return

        self._cancel_scan()

        self.current_folder = folder
        self.lbl_folder_path.setText(str(folder))
        self.config.culling_last_folder = str(folder)
        self.config.save()
        if hasattr(self, "left_dock") and self.left_dock:
            self.left_dock.select_folder(folder)
        elif hasattr(self, "dir_tree") and self.dir_tree:
            self.dir_tree.select_folder(folder)

        # Display progress frame and disable folder buttons while scanning
        self._stop_bar_blinking()
        self.btn_choose_folder.setEnabled(False)
        self.btn_refresh.setEnabled(False)
        self.scan_progress_bar.setValue(0)
        self.lbl_scan_status.setText("Lese Fotos ein...")
        self.progress_frame.setVisible(True)
        self.lbl_stats.setText("Lese Ordner ein...")
        self.lbl_active_name.setText("Fotos werden eingelesen...")
        self.lbl_active_name.setStyleSheet("color: #38bdf8; font-size: 11px; font-weight: 500;")
        self.lbl_active_path.setVisible(False)
        self.btn_toggle_raw_jpg.setVisible(False)
        self._set_photo_actions_enabled(False)
        self.canvas.show_placeholder("📁", "Fotos werden eingelesen...", "Verzeichnis wird durchsucht und Metadaten werden eingelesen")

        self._scan_worker = CullingScanWorker(folder, family_album_dir=self.config.family_album_dir, parent=self)
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.scan_finished.connect(self._on_scan_finished)
        self._scan_worker.error.connect(self._on_scan_error)
        self._scan_worker.start()

    def _start_bar_blinking(self):
        """Starts a pulsing/blinking animation on the progress bar while photos & preview load."""
        if not hasattr(self, "_bar_blink_anim"):
            self._bar_opacity_effect = QGraphicsOpacityEffect(self.scan_progress_bar)
            self.scan_progress_bar.setGraphicsEffect(self._bar_opacity_effect)
            self._bar_blink_anim = QPropertyAnimation(self._bar_opacity_effect, b"opacity")
            self._bar_blink_anim.setDuration(700)
            self._bar_blink_anim.setStartValue(1.0)
            self._bar_blink_anim.setKeyValueAt(0.5, 0.25)
            self._bar_blink_anim.setEndValue(1.0)
            self._bar_blink_anim.setEasingCurve(QEasingCurve.Type.InOutSine)
            self._bar_blink_anim.setLoopCount(-1)
        self._bar_opacity_effect.setOpacity(1.0)
        self._bar_blink_anim.start()

    def _stop_bar_blinking(self):
        """Stops the progress bar blinking animation and restores full opacity."""
        if hasattr(self, "_bar_blink_anim") and self._bar_blink_anim.state() == QPropertyAnimation.State.Running:
            self._bar_blink_anim.stop()
        if hasattr(self, "_bar_opacity_effect"):
            self._bar_opacity_effect.setOpacity(1.0)

    def _on_scan_progress(self, cur: int, total: int, filename: str):
        pct = int(cur / total * 100) if total > 0 else 0
        self.scan_progress_bar.setValue(pct)
        self.lbl_scan_status.setText(f"Lese Fotos ein: {cur} von {total} ({pct}%) • {filename}")
        self.lbl_stats.setText(f"Lese Fotos ein: {cur}/{total} ({pct}%)")

    def _on_scan_finished(self, items: List[CullingItem]):
        self.items = items
        self._preview_cache.clear()
        self._prefetched_paths.clear()
        self.scan_progress_bar.setValue(100)
        self.lbl_scan_status.setText(f"Lese Fotos ein: {len(items)} Fotos gefunden – lade Vorschau...")
        self.lbl_stats.setText(f"{len(items)} Fotos gefunden – lade Vorschau...")
        self.canvas.show_placeholder("⏳", "Vorschau wird vorbereitet...", "Ansicht und erstes Foto werden geladen")
        self._start_bar_blinking()
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()

        self.left_dock.update_folder_items(items)
        self._apply_filter(keep_current=False)

        self._stop_bar_blinking()
        self.progress_frame.setVisible(False)
        self.btn_choose_folder.setEnabled(True)
        self.btn_refresh.setEnabled(True)

    def _on_filter_changed(self, criteria: CullingFilterCriteria):
        self._current_filter = criteria
        self._apply_filter(keep_current=True)

    @staticmethod
    def _resolve_next_filtered_index(
        prev_filtered: List[CullingItem],
        prev_idx: int,
        new_filtered: List[CullingItem],
    ) -> int:
        if not new_filtered:
            return -1
        if not (0 <= prev_idx < len(prev_filtered)):
            return 0
        current_item = prev_filtered[prev_idx]
        if current_item in new_filtered:
            return new_filtered.index(current_item)
        new_index_by_id = {id(it): idx for idx, it in enumerate(new_filtered)}
        for candidate in prev_filtered[prev_idx + 1:]:
            if id(candidate) in new_index_by_id:
                return new_index_by_id[id(candidate)]
        for candidate in reversed(prev_filtered[:prev_idx]):
            if id(candidate) in new_index_by_id:
                return new_index_by_id[id(candidate)]
        return 0

    def _apply_filter(self, keep_current: bool = True):
        prev_filtered = self.filtered_items
        prev_idx = self.current_idx

        if self._current_filter and self._current_filter.is_active():
            self.filtered_items = [it for it in self.items if self._current_filter.matches(it)]
        else:
            self.filtered_items = list(self.items)

        self.left_dock.update_match_stats(len(self.filtered_items), len(self.items))
        if hasattr(self, "btn_toggle_filter"):
            if self._current_filter and self._current_filter.is_active():
                self.btn_toggle_filter.setText(f"Filter ({len(self.filtered_items)}/{len(self.items)})")
            else:
                self.btn_toggle_filter.setText("Filter")
        self._update_stats_label()

        if self.filtered_items:
            new_idx = (
                self._resolve_next_filtered_index(prev_filtered, prev_idx, self.filtered_items)
                if keep_current
                else 0
            )
            self.selected_indices = {new_idx}
            self.filmstrip.set_items(self.filtered_items, new_idx)
            self._populate_grid_list()
            self.set_current_index(new_idx)
        else:
            self.current_idx = -1
            self.selected_indices.clear()
            self.filmstrip.set_items([], -1)
            self._populate_grid_list()
            self._update_selection_badge()
            self.canvas.show_placeholder("🔍", "Keine Fotos entsprechen dem Filter", "Passen Sie die Filterkriterien im linken Dock an")
            self.lbl_active_name.setText("Keine Fotos entsprechen dem Filter")
            self.lbl_active_name.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 500;")
            self.lbl_active_path.setVisible(False)
            self.lbl_pair_badge.setVisible(False)
            self.btn_toggle_raw_jpg.setVisible(False)
            self.lbl_canvas_name.setText("Keine Fotos entsprechen dem Filter")
            self.lbl_canvas_name.setStyleSheet("color: #64748b; font-weight: 500; font-size: 11px;")
            self.lbl_canvas_path.setVisible(False)
            self.lbl_canvas_rating.setVisible(False)
            self.lbl_canvas_meta.setVisible(False)
            self._set_photo_actions_enabled(False)

    def _on_scan_error(self, err_msg: str):
        self._stop_bar_blinking()
        self.progress_frame.setVisible(False)
        self.btn_choose_folder.setEnabled(True)
        self.btn_refresh.setEnabled(True)
        self.canvas.show_placeholder("⚠️", "Fehler beim Einlesen", err_msg)
        QMessageBox.critical(self, "Fehler beim Einlesen", f"Fehler beim Scannen des Ordners:\n{err_msg}")
        self.lbl_active_name.setText("Fehler beim Laden")
        self.lbl_stats.setText("Fehler beim Laden")

    def _cancel_scan(self):
        self._stop_bar_blinking()
        if self._scan_worker and self._scan_worker.isRunning():
            self._scan_worker.cancel()
            self._scan_worker.wait(1000)
        self.progress_frame.setVisible(False)
        self.btn_choose_folder.setEnabled(True)
        self.btn_refresh.setEnabled(True)

    def refresh_current_folder(self):
        if self.current_folder:
            self.load_folder(self.current_folder)

    def _open_merge_folders_dialog(
        self,
        source_folders: Optional[List[Path]] = None,
        target_folder: Optional[Path] = None,
    ):
        """Opens the MergeFoldersDialog to consolidate images from multiple folders into one."""
        from gui_qt.dialogs.merge_folders_dialog import execute_merge_folders_dialog

        execute_merge_folders_dialog(
            parent=self,
            source_folders=source_folders,
            target_folder=target_folder,
            current_folder=self.current_folder,
            tree_widget=getattr(self, "dir_tree", None),
            on_merged=self.load_folder,
        )

    def _on_tree_folder_selected(self, folder: Path):
        if self.current_folder and self.current_folder.resolve() == folder.resolve():
            return
        self.load_folder(folder)

    def _toggle_dir_tree(self):
        if hasattr(self, "left_dock") and self.left_dock:
            self.left_dock.toggle_collapse()

    def _on_choose_folder_clicked(self):
        start_dir = str(self.current_folder) if self.current_folder else self.config.target_dir
        folder = QFileDialog.getExistingDirectory(self, "Ordner zum Sichten wählen", start_dir)
        if folder:
            self.load_folder(Path(folder))

    def set_current_index(self, idx: int, preserve_selection: bool = False):
        if not self.filtered_items or not (0 <= idx < len(self.filtered_items)):
            self.current_idx = -1
            self.selected_indices.clear()
            self.canvas.set_pixmap(None)
            self._update_selection_badge()
            return
        self.current_idx = idx
        if not preserve_selection:
            self.selected_indices = {idx}
        self.filmstrip.set_current_index(idx, preserve_selection=preserve_selection)
        self._sync_grid_selection_from_state()
        self._update_selection_badge()
        self._render_current_item()

    def _toggle_grid_view(self):
        is_grid = (self.workspace_stack.currentIndex() == 1)
        new_is_grid = not is_grid
        self.workspace_stack.setCurrentIndex(1 if new_is_grid else 0)
        self.btn_toggle_grid.setText("Einzelbild [G]" if new_is_grid else "Raster [G]")
        if self.config:
            self.config.culling_view_mode = "grid" if new_is_grid else "single"
            try:
                self.config.save()
            except Exception:
                pass

    def _on_select_all_shortcut(self):
        if self._can_handle_nav_shortcut():
            self.select_all_items()

    def _on_project_add_shortcut(self):
        if self._can_handle_nav_shortcut():
            self.add_selected_to_project()

    def add_selected_to_project(self):
        """Marks the current or selected photos for the active project."""
        selected = self._selected_items()
        if not selected:
            return

        if not self.project_manager.has_active_project:
            name, ok = QInputDialog.getText(
                self,
                "Neues Projekt anlegen",
                "Es ist noch kein Projekt aktiv.\nProjektname (erstellt einen temporären Ordner im Benutzerverzeichnis):",
            )
            if not ok:
                return
            self.project_manager.create_project(name)

        paths = [it.jpeg_path or it.primary_path for it in selected]
        added = self.project_manager.add_items(paths)
        proj = self.project_manager.project
        if proj is not None:
            for idx in self._selected_indices_sorted():
                self._update_grid_item(idx, self.filtered_items[idx])
            self._update_selection_badge()
            win = self.window()
            if hasattr(win, "statusBar") and win.statusBar():
                win.statusBar().showMessage(
                    f"Projekt '{proj.name}': {added} Bild(er) neu markiert (gesamt: {len(proj.marked_paths)}).",
                    4000,
                )

    def select_all_items(self):
        """Selects all currently filtered items in both grid and filmstrip."""
        if not self.filtered_items:
            return
        self.selected_indices = set(range(len(self.filtered_items)))
        if self.current_idx < 0:
            self.current_idx = 0
        self.filmstrip.set_selection(self.selected_indices, self.current_idx)
        self._sync_grid_selection_from_state()
        self._update_selection_badge()

    def _update_selection_badge(self):
        cnt = len(self._selected_indices_sorted())
        if hasattr(self, "lbl_ext_selected"):
            if cnt > 0:
                self.lbl_ext_selected.setText(f"Ausgewählt: {cnt} Bild{'er' if cnt != 1 else ''}")
            else:
                self.lbl_ext_selected.setText("Ausgewählt: –")
        if not hasattr(self, "lbl_selection_badge"):
            return
        if cnt > 1:
            self.lbl_selection_badge.setText(f"{cnt} ausgewählt")
            self.lbl_selection_badge.setVisible(True)
        else:
            self.lbl_selection_badge.setVisible(False)

    @staticmethod
    def _format_grid_item_text(it: CullingItem) -> str:
        stars = "★" * it.rating if it.rating > 0 else ""
        rej = " [X]" if it.is_rejected else ""
        c_sym = AppConfig.get_color_label_emoji(it.color_label) if it.color_label else ""
        c_disp = f" {c_sym}" if c_sym else ""
        _, _, wf_sym = it.workflow_status_info
        wf = f" {wf_sym}" if wf_sym != "⚪" else ""
        meta = f"{stars}{rej}{c_disp}{wf}".strip()
        return f"{it.primary_path.name}\n{meta}" if meta else it.primary_path.name

    def _populate_grid_list(self):
        if not hasattr(self, "grid_list"):
            return
        self.grid_list.blockSignals(True)
        self.grid_list.clear()
        self._grid_thumb_map.clear()

        for idx, it in enumerate(self.filtered_items):
            l_item = QListWidgetItem(self._format_grid_item_text(it))
            l_item.setData(Qt.ItemDataRole.UserRole, idx)
            p_str = str(it.current_display_path)
            if p_str in self.filmstrip._thumb_cache:
                l_item.setIcon(fit_pixmap_in_box(self.filmstrip._thumb_cache[p_str], 160, 120))
            else:
                l_item.setIcon(fit_pixmap_in_box(QPixmap(), 160, 120))
                self._grid_thumb_map.setdefault(p_str, []).append(idx)
                if p_str not in self.filmstrip._pending_thumb_tasks:
                    task = ThumbnailTask(
                        path=it.current_display_path,
                        key_path=p_str,
                        signals=self._grid_thumb_signals,
                        max_size=(320, 240),
                    )
                    QThreadPool.globalInstance().start(task)
            self.grid_list.addItem(l_item)

        self.grid_list.blockSignals(False)
        self._sync_grid_selection_from_state()

    def _on_grid_thumbnail_ready(self, path_str: str, qimage: QImage):
        if not qimage or qimage.isNull() or not hasattr(self, "grid_list"):
            return
        icon = fit_pixmap_in_box(QPixmap.fromImage(qimage), 160, 120)
        for idx in self._grid_thumb_map.pop(path_str, []):
            l_item = self.grid_list.item(idx)
            if l_item is not None:
                l_item.setIcon(icon)

    def _update_grid_item(self, idx: int, item: CullingItem):
        if hasattr(self, "grid_list") and 0 <= idx < self.grid_list.count():
            l_item = self.grid_list.item(idx)
            if l_item is not None:
                l_item.setText(self._format_grid_item_text(item))

    def _sync_grid_selection_from_state(self):
        if not hasattr(self, "grid_list"):
            return
        self.grid_list.blockSignals(True)
        for i in range(self.grid_list.count()):
            l_item = self.grid_list.item(i)
            if l_item is not None:
                l_item.setSelected(i in self.selected_indices)
        if 0 <= self.current_idx < self.grid_list.count():
            self.grid_list.setCurrentRow(self.current_idx)
        self.grid_list.blockSignals(False)

    def _on_grid_selection_changed(self):
        sel_rows = {self.grid_list.row(it) for it in self.grid_list.selectedItems()}
        if not sel_rows:
            return
        self.selected_indices = sel_rows
        cur_row = self.grid_list.currentRow()
        if cur_row in sel_rows:
            self.current_idx = cur_row
        else:
            self.current_idx = min(sel_rows)
        self.filmstrip.set_selection(self.selected_indices, self.current_idx)
        self._update_selection_badge()
        self._render_current_item()

    def _on_grid_item_double_clicked(self, l_item: QListWidgetItem):
        idx = self.grid_list.row(l_item)
        if 0 <= idx < len(self.filtered_items):
            self.set_current_index(idx)
            if self.workspace_stack.currentIndex() == 1:
                self._toggle_grid_view()

    def _selected_indices_sorted(self) -> List[int]:
        valid = sorted(i for i in self.selected_indices if 0 <= i < len(self.filtered_items))
        if not valid and 0 <= self.current_idx < len(self.filtered_items):
            return [self.current_idx]
        return valid

    def _selected_items(self) -> List[CullingItem]:
        return [self.filtered_items[i] for i in self._selected_indices_sorted()]

    def apply_config(self):
        """Applies updated configuration options, navigation keys, and re-renders active photo."""
        scheme = self.config.navigation_scheme if self.config else DEFAULT_NAVIGATION_SCHEME
        prev_lbl, next_lbl = get_nav_labels(scheme)
        hint = get_nav_hint(scheme)
        self.btn_prev.setText(prev_lbl)
        self.btn_next.setText(next_lbl)
        self.btn_prev.setToolTip(f"Vorheriges Foto ({hint})")
        self.btn_next.setToolTip(f"Nächstes Foto ({hint})")
        if hasattr(self, "_nav_shortcuts"):
            self._nav_shortcuts.sync()
        self.refresh_color_labels()
        self._render_current_item()

    def _render_current_item(self):
        if not self.filtered_items or not (0 <= self.current_idx < len(self.filtered_items)):
            self._set_photo_actions_enabled(False)
            return

        self._set_photo_actions_enabled(True)
        it = self.filtered_items[self.current_idx]

        # Display preferences from AppConfig
        cfg = self.config
        show_name = cfg.single_view_show_filename if cfg else True
        show_ext = cfg.single_view_show_extension if cfg else True
        show_ratings = cfg.single_view_show_ratings if cfg else True
        show_path = cfg.single_view_show_path if cfg else True
        show_cam = cfg.single_view_show_camera_lens if cfg else True
        show_exp = cfg.single_view_show_exposure if cfg else True

        if show_name and show_ext:
            disp_name = it.primary_path.name
        elif show_name:
            disp_name = it.primary_path.stem
        elif show_ext:
            disp_name = it.primary_path.suffix.upper()
        else:
            disp_name = ""

        filter_tag = " [Filter aktiv]" if (self._current_filter and self._current_filter.is_active()) else ""
        cnt_str = f"({self.current_idx + 1} von {len(self.filtered_items)})"
        self.lbl_active_name.setText(f"{disp_name} {cnt_str}{filter_tag}" if disp_name else f"{cnt_str}{filter_tag}")
        self.lbl_active_name.setStyleSheet("font-weight: bold; font-size: 12px; color: #f8fafc;")

        parent_dir = str(it.primary_path.parent)
        self.lbl_active_path.setText(f"📁 {parent_dir}")
        self.lbl_active_path.setVisible(show_path)

        # Canvas top strip updates
        self.lbl_canvas_name.setText(disp_name)
        self.lbl_canvas_name.setStyleSheet("color: #38bdf8; font-weight: 600; font-size: 12px;")
        self.lbl_canvas_name.setVisible(bool(disp_name))

        self.lbl_canvas_path.setText(f"📁 {parent_dir}")
        self.lbl_canvas_path.setToolTip(f"Speicherort:\n{it.primary_path}")
        self.lbl_canvas_path.setVisible(show_path)

        r_str = "★" * it.rating if it.rating > 0 else "0★"
        rej_str = " [X]" if it.is_rejected else ""
        color_str = ""
        if it.color_label:
            c_emoji = AppConfig.get_color_label_emoji(it.color_label)
            c_disp = self.config.get_color_label_display(it.color_label) if self.config else it.color_label
            color_str = f" {c_emoji} {c_disp}"
        _, _, wf_sym = it.workflow_status_info
        wf_display = f" {wf_sym}" if wf_sym != "⚪" else ""
        self.lbl_canvas_rating.setText(f"{r_str}{rej_str}{color_str}{wf_display}".strip())
        self.lbl_canvas_rating.setVisible(show_ratings)

        cam_lens = []
        if it.metadata:
            cam = it.metadata.camera_name or it.metadata.camera_model
            lens = it.metadata.lens_model
            exp = it.metadata.formatted_exposure
            if show_cam and cam:
                cam_lens.append(f"📷 {cam}")
            if show_cam and lens:
                cam_lens.append(lens)
            if show_exp and exp:
                cam_lens.append(exp)
        self.lbl_canvas_meta.setText(" • ".join(cam_lens))
        self.lbl_canvas_meta.setVisible(bool(cam_lens))

        if it.is_pair:
            self.lbl_pair_badge.setText(f"RAW+JPG ({it.active_view_mode})")
            self.lbl_pair_badge.setVisible(True)
            self.btn_toggle_raw_jpg.setVisible(True)
            self.btn_toggle_raw_jpg.setText(f"Ansicht: {it.active_view_mode}")
        else:
            self.lbl_pair_badge.setVisible(False)
            self.btn_toggle_raw_jpg.setVisible(False)

        # Highlight current rating buttons (theme adaptive)
        from gui_qt.styles.theme import theme_manager
        is_light = (theme_manager.effective_theme == "light")
        inactive_bg = "#ffffff" if is_light else "#1e293b"
        inactive_border = "#cbd5e1" if is_light else "#334155"
        inactive_color = "#d97706" if is_light else "#fbbf24"
        inactive_text = "#475569" if is_light else "#94a3b8"

        for s_idx, btn in enumerate(self.star_buttons, 1):
            if s_idx <= it.rating:
                btn.setStyleSheet("background-color: #d97706; color: white; border: 1px solid #f59e0b; border-radius: 4px; font-weight: bold;")
            else:
                btn.setStyleSheet(f"background-color: {inactive_bg}; color: {inactive_color}; border: 1px solid {inactive_border}; border-radius: 4px; font-weight: bold;")

        color_hex_map = {k: hx for k, _, _, hx, _ in COLOR_CATEGORIES}
        for c_key, btn in self.color_buttons.items():
            if it.color_label == c_key:
                hx = color_hex_map.get(c_key, "#38bdf8")
                btn.setStyleSheet(f"background-color: {hx}; color: white; border: 1px solid {hx}; border-radius: 4px; font-weight: bold; font-size: 11px;")
            else:
                btn.setStyleSheet(f"background-color: {inactive_bg}; color: {inactive_text}; border: 1px solid {inactive_border}; border-radius: 4px; font-size: 11px;")

        # Workflow Status Badge & Buttons
        status_label, status_color, status_symbol = it.workflow_status_info
        if it.family_album_exported:
            self.lbl_wf_badge.setText(f"{status_symbol} Album-Export")
            self.lbl_wf_badge.setStyleSheet("background-color: #065f46; color: #a7f3d0; border-radius: 4px; padding: 2px 6px; font-size: 10px; font-weight: bold;")
            self.lbl_wf_badge.setToolTip(f"Exportiert im Familienalbum:\n{it.family_album_path}")
        elif it.has_darktable_edit:
            self.lbl_wf_badge.setText(f"{status_symbol} {status_label} (Darktable)")
            self.lbl_wf_badge.setStyleSheet(f"background-color: {status_color}; color: white; border-radius: 4px; padding: 2px 6px; font-size: 10px; font-weight: bold;")
            self.lbl_wf_badge.setToolTip("In Darktable bearbeitet (Darktable-History in XMP erkannt)")
        else:
            self.lbl_wf_badge.setText(f"{status_symbol} {status_label}")
            self.lbl_wf_badge.setStyleSheet(f"background-color: {status_color}; color: white; border-radius: 4px; padding: 2px 6px; font-size: 10px; font-weight: bold;")
            self.lbl_wf_badge.setToolTip(f"Workflow-Status: {status_label}")

        wf = it.workflow_status
        self.btn_wf_sooc.setStyleSheet(
            "background-color: #0284c7; color: white; border: 1px solid #0369a1; border-radius: 4px; padding: 5px; font-weight: bold; font-size: 11px;"
            if wf == "SOOC_OK" else
            f"background-color: {inactive_bg}; color: {inactive_text}; border: 1px solid {inactive_border}; border-radius: 4px; padding: 5px; font-size: 11px;"
        )
        self.btn_wf_to_edit.setStyleSheet(
            "background-color: #d97706; color: white; border: 1px solid #f59e0b; border-radius: 4px; padding: 5px; font-weight: bold; font-size: 11px;"
            if wf == "TO_EDIT" else
            f"background-color: {inactive_bg}; color: {inactive_text}; border: 1px solid {inactive_border}; border-radius: 4px; padding: 5px; font-size: 11px;"
        )
        self.btn_wf_done.setStyleSheet(
            "background-color: #059669; color: white; border: 1px solid #10b981; border-radius: 4px; padding: 5px; font-weight: bold; font-size: 11px;"
            if wf == "EDITED" else
            f"background-color: {inactive_bg}; color: {inactive_text}; border: 1px solid {inactive_border}; border-radius: 4px; padding: 5px; font-size: 11px;"
        )

        # Pick / Reject buttons state
        if it.is_rejected:
            self.btn_reject.setStyleSheet("background-color: #dc2626; color: white; border: 1px solid #ef4444; border-radius: 4px; font-weight: bold;")
        else:
            rej_bg = "#fef2f2" if is_light else "#7f1d1d"
            rej_color = "#b91c1c" if is_light else "#fca5a5"
            rej_border = "#fca5a5" if is_light else "#b91c1c"
            self.btn_reject.setStyleSheet(f"background-color: {rej_bg}; color: {rej_color}; border: 1px solid {rej_border}; border-radius: 4px; font-weight: 600;")

        # Load Preview Image (LRU memory cache, low-res instant placeholder, lookahead prefetching)
        disp_path = it.current_display_path
        disp_key = str(disp_path)

        if disp_key in self._preview_cache:
            pix = self._preview_cache[disp_key]
            self._preview_cache.move_to_end(disp_key)
            self.canvas.set_pixmap(pix, keep_zoom=False)
        else:
            # Show filmstrip thumbnail immediately as low-res placeholder so canvas is never blank
            if hasattr(self, "filmstrip") and disp_key in self.filmstrip._thumb_cache:
                low_res = self.filmstrip._thumb_cache[disp_key]
                self.canvas.set_pixmap(low_res, keep_zoom=False)
            if disp_key not in self._prefetched_paths:
                self._prefetched_paths.add(disp_key)
                task = PreviewTask(
                    path=disp_path,
                    key_path=disp_key,
                    signals=self._preview_signals,
                    max_dim=3840,
                )
                QThreadPool.globalInstance().start(task)

        # Trigger background lookahead prefetching for adjacent images
        self._prefetch_adjacent_previews(self.current_idx)

    def _add_to_preview_cache(self, key: str, pix: QPixmap):
        self._preview_cache[key] = pix
        self._preview_cache.move_to_end(key)
        while len(self._preview_cache) > self._max_preview_cache_size:
            self._preview_cache.popitem(last=False)

    def _prefetch_adjacent_previews(self, current_idx: int):
        if not self.filtered_items:
            return
        # Prefetch next 2 items and previous 1 item
        for offset in (1, -1, 2):
            idx = current_idx + offset
            if 0 <= idx < len(self.filtered_items):
                target_it = self.filtered_items[idx]
                p_str = str(target_it.current_display_path)
                if p_str not in self._preview_cache and p_str not in self._prefetched_paths:
                    self._prefetched_paths.add(p_str)
                    task = PreviewTask(
                        path=target_it.current_display_path,
                        key_path=p_str,
                        signals=self._preview_signals,
                        max_dim=3840
                    )
                    QThreadPool.globalInstance().start(task)

    def _on_preview_ready(self, path_str: str, qimage: QImage):
        self._prefetched_paths.discard(path_str)
        if qimage and not qimage.isNull():
            pix = QPixmap.fromImage(qimage)
            self._add_to_preview_cache(path_str, pix)
            if 0 <= self.current_idx < len(self.filtered_items):
                cur_p = str(self.filtered_items[self.current_idx].current_display_path)
                if cur_p == path_str:
                    self.canvas.set_pixmap(pix, keep_zoom=(self.canvas._zoom_mode == "actual"))

    def _reapply_filter_if_needed(self):
        """Re-evaluates the active filter when mutable item metadata changes."""
        if self._current_filter and self._current_filter.is_active():
            self._apply_filter(keep_current=True)

    def _apply_to_selected(self, mutator):
        indices = self._selected_indices_sorted()
        if not indices:
            return
        for idx in indices:
            it = self.filtered_items[idx]
            mutator(it)
            sync_pair_xmp(
                it.primary_path,
                it.companion_path,
                rating=it.rating,
                label=it.color_label,
                is_rejected=it.is_rejected,
                workflow_status=it.workflow_status,
            )
            self.filmstrip.update_card(idx, it)
            self._update_grid_item(idx, it)
        self._render_current_item()
        self._update_stats_label()
        self._reapply_filter_if_needed()

    def set_current_rating(self, stars: int):
        def _mutate(it: CullingItem):
            it.rating = stars
            if stars > 0:
                it.is_rejected = False
        self._apply_to_selected(_mutate)

    def set_color_label(self, color_key: str):
        """Sets the XMP color category (e.g. 'Red', 'Green', 'Blue', or '') on selected items."""
        def _mutate(it: CullingItem):
            it.color_label = color_key
        self._apply_to_selected(_mutate)

    def toggle_color_label(self, color_key: str):
        """Toggles a color category on selected items (clears it if all selected already match)."""
        selected = self._selected_items()
        if not selected:
            return
        all_match = all(it.color_label == color_key for it in selected)
        self.set_color_label("" if all_match else color_key)

    def refresh_color_labels(self):
        """Updates color category button labels/tooltips and filter options from config meanings."""
        for c_key, c_name, c_shortcut, _, c_emoji in COLOR_CATEGORIES:
            btn = self.color_buttons.get(c_key) if hasattr(self, "color_buttons") else None
            if btn is not None:
                meaning = ""
                if self.config and isinstance(self.config.color_label_meanings, dict):
                    meaning = str(self.config.color_label_meanings.get(c_key, "") or "").strip()
                short_txt = meaning if meaning else c_name
                if len(short_txt) > 12:
                    short_txt = short_txt[:11] + "…"
                btn.setText(f"{c_emoji} {short_txt} [{c_shortcut}]")
                full_disp = self.config.get_color_label_display(c_key) if self.config else c_name
                btn.setToolTip(f"Farbkategorie: {full_disp} (Taste {c_shortcut}, erneutes Drücken hebt auf)")
        if hasattr(self, "left_dock") and getattr(self.left_dock, "filter_view", None) is not None:
            self.left_dock.filter_view.refresh_color_labels(self.config)

    def _toggle_pick(self):
        def _mutate(it: CullingItem):
            it.is_picked = not it.is_picked
            if it.is_picked:
                it.is_rejected = False
                if it.rating == 0:
                    it.rating = 3
        self._apply_to_selected(_mutate)

    def _toggle_reject(self):
        def _mutate(it: CullingItem):
            it.is_rejected = not it.is_rejected
            if it.is_rejected:
                it.is_picked = False
                it.rating = 0
        self._apply_to_selected(_mutate)

    def set_workflow_status(self, status: str):
        def _mutate(it: CullingItem):
            it.workflow_status = "UNCHECKED" if it.workflow_status == status else status
        self._apply_to_selected(_mutate)

    def _toggle_raw_jpg_view(self):
        if not self.filtered_items or not (0 <= self.current_idx < len(self.filtered_items)):
            return
        it = self.filtered_items[self.current_idx]
        if not it.is_pair:
            return

        order = ["AUTO", "RAW", "JPG"]
        next_mode = order[(order.index(it.active_view_mode) + 1) % len(order)]
        it.active_view_mode = next_mode
        self._render_current_item()

    def _toggle_canvas_zoom(self):
        mode = self.canvas.toggle_zoom()
        if mode == "actual":
            self.btn_zoom.setText("Einpassen [F]")
            self.btn_zoom.setIcon(get_zoom_fit_icon())
        else:
            self.btn_zoom.setText("100% Zoom [F]")
            self.btn_zoom.setIcon(get_zoom_icon())

    def _update_zoom_btn_text(self):
        mode = self.canvas._zoom_mode
        if mode == "actual":
            self.btn_zoom.setText("Einpassen [F]")
            self.btn_zoom.setIcon(get_zoom_fit_icon())
        else:
            self.btn_zoom.setText("100% Zoom [F]")
            self.btn_zoom.setIcon(get_zoom_icon())

    def _open_fullscreen_preview(self):
        self._open_fullscreen_preview_at_index(self.current_idx)

    def _open_fullscreen_preview_at_index(self, index: int):
        if not self.filtered_items or index < 0 or index >= len(self.filtered_items):
            return
        from gui_qt.dialogs.quick_preview_dialog import QuickPreviewDialog
        self.current_idx = index
        self.filmstrip.set_current_index(index)
        self._render_current_item()
        dlg = QuickPreviewDialog(
            items=self.filtered_items,
            start_index=index,
            parent=self,
            config=self.config,
            fullscreen=True
        )
        dlg.selection_changed.connect(self._on_fullscreen_selection_changed)
        dlg.rating_changed.connect(lambda: self._on_fullscreen_rating_changed(dlg.current_idx))
        dlg.exec()
        # Sync index when returning
        if 0 <= dlg.current_idx < len(self.filtered_items):
            self.current_idx = dlg.current_idx
            self.filmstrip.set_current_index(self.current_idx)
            self._render_current_item()

    def _on_fullscreen_selection_changed(self):
        if 0 <= self.current_idx < len(self.filtered_items):
            self.filmstrip.update_card(self.current_idx, self.filtered_items[self.current_idx])

    def _on_fullscreen_rating_changed(self, idx: int):
        if 0 <= idx < len(self.filtered_items):
            self.filmstrip.update_card(idx, self.filtered_items[idx])
            self._update_stats_label()
            if idx == self.current_idx:
                self._render_current_item()

    def _prev_item(self):
        if self.filtered_items and self.current_idx > 0:
            self.set_current_index(self.current_idx - 1)

    def _next_item(self):
        if self.filtered_items and self.current_idx < len(self.filtered_items) - 1:
            self.set_current_index(self.current_idx + 1)

    def _on_filmstrip_item_clicked(self, idx: int):
        self.set_current_index(idx, preserve_selection=True)

    def _on_filmstrip_selection_changed(self, indices: List[int]):
        self.selected_indices = set(indices)
        self._sync_grid_selection_from_state()
        self._update_selection_badge()

    def _collect_external_targets(self, scope: Optional[str] = None) -> List[CullingItem]:
        """Collects the currently selected items for external editors."""
        if scope and scope.lower() == "all":
            return [it for it in self.items if not it.is_rejected]
        selected = self._selected_items()
        if selected:
            return selected
        if 0 <= self.current_idx < len(self.items):
            return [self.items[self.current_idx]]
        return []

    def _launch_external_editor(self, editor: str, scope: Optional[str] = None):
        """Launches Darktable (RAW) or Topaz Photo (JPEG) for the chosen scope."""
        if not self.items and not self.filtered_items:
            QMessageBox.information(self, "Keine Fotos", "Es sind keine Fotos zum Übergeben geladen.")
            return

        targets = self._collect_external_targets(scope=scope)
        is_darktable = (editor == "darktable")
        files = [
            (it.raw_path if is_darktable else it.jpeg_path)
            for it in targets
            if (it.raw_path if is_darktable else it.jpeg_path) is not None
        ]

        if not files:
            kind_lbl = "RAW" if is_darktable else "JPEG"
            QMessageBox.warning(self, f"Keine {kind_lbl}-Dateien", f"In der aktuellen Auswahl wurden keine {kind_lbl}-Dateien gefunden.")
            return

        if is_darktable:
            ok, msg = launch_darktable(files, self.config.darktable_path)
            title = "Darktable"
        else:
            ok, msg = launch_topaz_photo(files, self.config.topaz_path)
            title = "Topaz Photo"

        if ok:
            QMessageBox.information(self, f"{title} gestartet", msg)
        else:
            QMessageBox.critical(self, f"Fehler beim Starten von {title}", msg)

    def _launch_darktable(self):
        """Passes RAW files to Darktable according to the selected external editor scope."""
        self._launch_external_editor("darktable")

    def _launch_topaz(self):
        """Passes JPEG files to Topaz Photo according to the selected external editor scope."""
        self._launch_external_editor("topaz")

    def _apply_reject_action(self):
        """Executes the configured reject action."""
        rejected_count = sum(1 for it in self.items if it.is_rejected)
        if rejected_count == 0:
            QMessageBox.information(self, "Keine Ablehnungen", "Es sind aktuell keine Fotos als abgelehnt [X] markiert.")
            return

        action = self.config.reject_action
        folder_name = self.config.reject_folder_name
        action_desc = f"in den Unterordner '{folder_name}/' verschieben" if action == "move_folder" else "löschen"

        ret = QMessageBox.question(
            self,
            "Aussortierte Fotos verarbeiten",
            f"Möchten Sie {rejected_count} abgelehnte Foto-Einheiten wirklich {action_desc}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if ret == QMessageBox.StandardButton.Yes:
            cnt, msg = execute_reject_action(self.items, action=action, folder_name=folder_name)
            QMessageBox.information(self, "Verarbeitung abgeschlossen", msg)
            self.refresh_current_folder()

    def _update_stats_label(self):
        total = len(self.items)
        filtered_cnt = len(self.filtered_items)
        rated = sum(1 for it in self.items if it.rating > 0)
        rejected = sum(1 for it in self.items if it.is_rejected)
        picked = sum(1 for it in self.items if it.is_picked or it.rating >= 3)
        sooc_cnt = sum(1 for it in self.items if it.workflow_status == "SOOC_OK")
        to_edit_cnt = sum(1 for it in self.items if it.workflow_status == "TO_EDIT")
        edited_cnt = sum(1 for it in self.items if it.workflow_status == "EDITED")

        wf_stat = f"📸 SOOC: {sooc_cnt} | 🎨 Bearb.: {to_edit_cnt} | ✔ Fertig: {edited_cnt}"
        if self._current_filter and self._current_filter.is_active():
            self.lbl_stats.setText(f"Filter: {filtered_cnt} von {total} Fotos | {wf_stat} | ★★★+: {picked} | [X]: {rejected}")
        else:
            self.lbl_stats.setText(f"Gesamt: {total} Fotos | {wf_stat} | ★★★+: {picked} | [X]: {rejected}")

    def _toggle_filmstrip(self):
        is_vis = not self.filmstrip.isVisible()
        self.filmstrip.setVisible(is_vis)
        self.btn_toggle_filmstrip.setText("Filmstreifen ausblenden [T]" if is_vis else "Filmstreifen einblenden [T]")
        self.btn_toggle_filmstrip.setIcon(get_filmstrip_icon("#38bdf8" if is_vis else "#94a3b8", 14))
        self.config.culling_show_filmstrip = is_vis
        try:
            self.config.save()
        except Exception:
            pass

    def save_state(self):
        """Persists current UI splitter, view mode, and folder selections."""
        if hasattr(self, "splitter") and self.splitter:
            sizes = self.splitter.sizes()
            if len(sizes) == 3 and not any(s == 0 for s in sizes):
                self.config.culling_splitter_sizes = sizes
        if self.current_folder:
            self.config.culling_last_folder = str(self.current_folder)
        if hasattr(self, "left_dock") and self.left_dock and getattr(self.left_dock, "tree_widget", None):
            root_p = getattr(self.left_dock.tree_widget, "root_path", None)
            if root_p:
                self.config.culling_root_folder = str(root_p)
        if hasattr(self, "workspace_stack"):
            self.config.culling_view_mode = "grid" if self.workspace_stack.currentIndex() == 1 else "single"

    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        # Modifiers
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_D:
                self._launch_darktable()
                return
            elif key == Qt.Key.Key_T:
                self._launch_topaz()
                return

        # Navigation
        scheme = self.config.navigation_scheme if self.config else DEFAULT_NAVIGATION_SCHEME
        if is_nav_prev(key, scheme):
            self._prev_item()
            return
        elif is_nav_next(key, scheme):
            self._next_item()
            return
        # Rating 0-5
        elif key in (Qt.Key.Key_0, Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4, Qt.Key.Key_5):
            val = key - Qt.Key.Key_0
            self.set_current_rating(val)
            return
        # Color categories (6 = Rot, 7 = Grün, 9 = Blau)
        elif key == Qt.Key.Key_6:
            self.toggle_color_label("Red")
            return
        elif key == Qt.Key.Key_7:
            self.toggle_color_label("Green")
            return
        elif key == Qt.Key.Key_9:
            self.toggle_color_label("Blue")
            return
        # Workflow Status
        elif key == Qt.Key.Key_Q:
            self.set_workflow_status("SOOC_OK")
            return
        elif key == Qt.Key.Key_B:
            self.set_workflow_status("TO_EDIT")
            return
        elif key == Qt.Key.Key_E:
            self.set_workflow_status("EDITED")
            return
        # Pick & Reject
        elif key == Qt.Key.Key_P:
            self._toggle_pick()
            return
        elif key == Qt.Key.Key_X:
            self._toggle_reject()
            return
        # Raw / Jpg toggle
        elif key in (Qt.Key.Key_J, Qt.Key.Key_R):
            self._toggle_raw_jpg_view()
            return
        # Zoom toggle
        elif key == Qt.Key.Key_F:
            self._toggle_canvas_zoom()
            return
        # Directory tree toggle
        elif key == Qt.Key.Key_V:
            self._toggle_dir_tree()
            return
        # Filmstrip toggle
        elif key == Qt.Key.Key_T:
            self._toggle_filmstrip()
            return
        # Grid view toggle
        elif key == Qt.Key.Key_G:
            self._toggle_grid_view()
            return
        # Mark for active project
        elif key == Qt.Key.Key_Plus:
            self.add_selected_to_project()
            return

        super().keyPressEvent(event)

