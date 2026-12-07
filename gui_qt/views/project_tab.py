"""Project Collection View (Tab 4 of Vitrina).

Collects photos marked across Vitrina (e.g. via '+' in Culling),
copies them into a temporary folder in the user's home directory
for external workflows such as CEWE Fotowelt, and cleans up on close.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QSize, QThreadPool, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QKeyEvent, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget
)

from core.config import AppConfig
from core.project import ProjectManager
from core.thumbnail import load_preview_image
from gui_qt.styles.icons import (
    get_copy_to_folder_icon, get_folder_open_icon, get_fullscreen_icon,
    get_grid_icon, get_project_icon, get_trash_icon
)
from gui_qt.views.culling_tab import CullingCanvasWidget
from gui_qt.workers.thumb_worker import ThumbnailSignals, ThumbnailTask


class ProjectTabView(QWidget):
    """Dedicated tab for managing the active temporary photo collection project."""

    PREVIEW_SIZES = [
        ("Klein (140 px)", 140),
        ("Mittel (220 px)", 220),
        ("Groß (340 px)", 340),
        ("Sehr groß (480 px)", 480),
    ]

    def __init__(
        self,
        config: AppConfig,
        project_manager: Optional[ProjectManager] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.config = config
        self.project_manager = project_manager or ProjectManager(config)
        self._raw_thumb_cache: Dict[str, QPixmap] = {}
        self._thumb_map: Dict[str, List[int]] = {}
        self._thumb_signals = ThumbnailSignals()
        self._thumb_signals.thumbnail_ready.connect(self._on_thumbnail_ready)
        self._current_idx: int = -1

        self._setup_ui()
        self.project_manager.add_listener(self.refresh)
        self.refresh()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        # Top Project Header Card
        card = QFrame()
        card.setObjectName("folderCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.lbl_project_title = QLabel("Kein aktives Projekt")
        self.lbl_project_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #38bdf8;")
        info_col.addWidget(self.lbl_project_title)

        self.lbl_project_path = QLabel(
            "Erstellen Sie ein Projekt oder drücken Sie [+] bei markierten Bildern in 'Sichten & Sortieren'."
        )
        self.lbl_project_path.setStyleSheet("font-size: 11px; color: #94a3b8;")
        self.lbl_project_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info_col.addWidget(self.lbl_project_path)

        self.lbl_project_stats = QLabel("")
        self.lbl_project_stats.setStyleSheet("font-size: 11px; color: #cbd5e1; font-weight: 600;")
        info_col.addWidget(self.lbl_project_stats)

        top_row.addLayout(info_col, stretch=1)

        self.btn_new_project = QPushButton("Neues Projekt...")
        self.btn_new_project.setIcon(get_project_icon("#38bdf8", 14))
        self.btn_new_project.clicked.connect(self.create_project_interactive)
        top_row.addWidget(self.btn_new_project)

        self.btn_open_folder = QPushButton("Ordner öffnen")
        self.btn_open_folder.setIcon(get_folder_open_icon("#d4d4d8", 14))
        self.btn_open_folder.clicked.connect(self._open_project_folder)
        top_row.addWidget(self.btn_open_folder)

        self.btn_close_project = QPushButton("Projekt schließen && löschen")
        self.btn_close_project.setIcon(get_trash_icon("#ef4444", 14))
        self.btn_close_project.clicked.connect(self.close_project_interactive)
        top_row.addWidget(self.btn_close_project)

        card_layout.addLayout(top_row)

        # Action & Preview Size Row
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.btn_copy_to_folder = QPushButton("Markierte Bilder in Projektordner kopieren")
        self.btn_copy_to_folder.setObjectName("primaryBtn")
        self.btn_copy_to_folder.setIcon(get_copy_to_folder_icon("#ffffff", 14))
        self.btn_copy_to_folder.clicked.connect(self.copy_all_to_folder)
        action_row.addWidget(self.btn_copy_to_folder)

        self.btn_remove_selected = QPushButton("Auswahl aus Projekt entfernen [Entf]")
        self.btn_remove_selected.setIcon(get_trash_icon("#fca5a5", 14))
        self.btn_remove_selected.clicked.connect(self.remove_selected_from_project)
        action_row.addWidget(self.btn_remove_selected)

        action_row.addStretch()

        lbl_size = QLabel("Vorschau:")
        lbl_size.setStyleSheet("font-size: 11px; color: #94a3b8;")
        action_row.addWidget(lbl_size)

        self.combo_preview_size = QComboBox()
        for label, px in self.PREVIEW_SIZES:
            self.combo_preview_size.addItem(label, px)
        saved_px = getattr(self.config, "project_preview_size", 220)
        idx_size = self.combo_preview_size.findData(saved_px)
        self.combo_preview_size.setCurrentIndex(idx_size if idx_size >= 0 else 1)
        self.combo_preview_size.currentIndexChanged.connect(self._on_preview_size_changed)
        action_row.addWidget(self.combo_preview_size)

        self.btn_toggle_view = QPushButton("Einzelbild")
        self.btn_toggle_view.setIcon(get_grid_icon("#d4d4d8", 13))
        self.btn_toggle_view.setToolTip("Zwischen Kachelansicht und Einzelbild-Vorschau wechseln")
        self.btn_toggle_view.clicked.connect(self.toggle_view_mode)
        action_row.addWidget(self.btn_toggle_view)

        self.btn_fullscreen = QPushButton("Vollbild")
        self.btn_fullscreen.setIcon(get_fullscreen_icon("#cbd5e1", 13))
        self.btn_fullscreen.setToolTip("Ausgewähltes Bild im Vollbild öffnen (oder Doppelklick)")
        self.btn_fullscreen.clicked.connect(self.open_fullscreen_preview)
        action_row.addWidget(self.btn_fullscreen)

        card_layout.addLayout(action_row)
        layout.addWidget(card)

        # Workspace Stack: Grid (0) & Single Image View (1)
        self.view_stack = QStackedWidget(self)

        self.list_items = QListWidget(self)
        self.list_items.setObjectName("cullingGridList")
        self.list_items.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_items.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_items.setMovement(QListWidget.Movement.Static)
        self.list_items.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list_items.setSpacing(10)
        self.list_items.setWordWrap(True)
        self.list_items.setUniformItemSizes(False)
        self.list_items.itemSelectionChanged.connect(self._on_selection_changed)
        self.list_items.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.view_stack.addWidget(self.list_items)

        # Single-image container
        single_container = QWidget(self)
        single_layout = QVBoxLayout(single_container)
        single_layout.setContentsMargins(0, 0, 0, 0)
        single_layout.setSpacing(4)

        single_nav = QHBoxLayout()
        self.btn_single_prev = QPushButton("◀ Vorheriges")
        self.btn_single_prev.clicked.connect(self._single_prev)
        single_nav.addWidget(self.btn_single_prev)

        self.lbl_single_info = QLabel("")
        self.lbl_single_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_single_info.setStyleSheet("font-size: 12px; font-weight: 600; color: #cbd5e1;")
        single_nav.addWidget(self.lbl_single_info, stretch=1)

        self.btn_single_next = QPushButton("Nächstes ▶")
        self.btn_single_next.clicked.connect(self._single_next)
        single_nav.addWidget(self.btn_single_next)
        single_layout.addLayout(single_nav)

        self.single_canvas = CullingCanvasWidget(self)
        self.single_canvas.open_fullscreen_requested.connect(self.open_fullscreen_preview)
        single_layout.addWidget(self.single_canvas, stretch=1)

        self.view_stack.addWidget(single_container)
        layout.addWidget(self.view_stack, stretch=1)

        self._apply_grid_geometry()
        if getattr(self.config, "project_view_mode", "grid") == "single":
            self.set_view_mode("single")

    def _current_preview_px(self) -> int:
        px = self.combo_preview_size.currentData()
        return int(px) if px else 220

    def _tile_dimensions(self) -> tuple[int, int, int, int]:
        icon_w = self._current_preview_px()
        icon_h = max(90, int(icon_w * 0.75))
        tile_w = icon_w + 24
        tile_h = icon_h + 48
        return icon_w, icon_h, tile_w, tile_h

    def _apply_grid_geometry(self):
        icon_w, icon_h, tile_w, tile_h = self._tile_dimensions()
        self.list_items.setIconSize(QSize(icon_w, icon_h))
        self.list_items.setGridSize(QSize(tile_w, tile_h))
        for i in range(self.list_items.count()):
            item = self.list_items.item(i)
            if item is None:
                continue
            item.setSizeHint(QSize(tile_w, tile_h))
            p_str = item.data(Qt.ItemDataRole.UserRole)
            raw_pix = self._raw_thumb_cache.get(p_str)
            if raw_pix is not None:
                item.setIcon(self._scaled_icon(raw_pix, icon_w, icon_h))

    @staticmethod
    def _scaled_icon(raw_pix: QPixmap, icon_w: int, icon_h: int) -> QIcon:
        scaled = raw_pix.scaled(
            icon_w, icon_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        return QIcon(scaled)

    def _on_preview_size_changed(self):
        px = self._current_preview_px()
        if self.config:
            self.config.project_preview_size = px
            try:
                self.config.save()
            except Exception:
                pass
        if self.view_stack.currentIndex() == 1:
            self.set_view_mode("grid")
        self._apply_grid_geometry()

    def set_view_mode(self, mode: str):
        is_single = (mode == "single")
        self.view_stack.setCurrentIndex(1 if is_single else 0)
        self.btn_toggle_view.setText("Kacheln" if is_single else "Einzelbild")
        self.combo_preview_size.setEnabled(not is_single)
        if self.config:
            self.config.project_view_mode = "single" if is_single else "grid"
            try:
                self.config.save()
            except Exception:
                pass
        if is_single:
            self._render_single_view()

    def toggle_view_mode(self):
        self.set_view_mode("grid" if self.view_stack.currentIndex() == 1 else "single")

    def create_project_interactive(self) -> bool:
        """Prompts for a project name and creates a temporary folder in the user's home directory."""
        if self.project_manager.has_active_project:
            ret = QMessageBox.question(
                self,
                "Aktives Projekt ersetzen?",
                f"Es ist bereits das Projekt '{self.project_manager.project.name}' aktiv.\n"
                "Soll es geschlossen (inkl. Löschen des temporären Ordners) und ein neues Projekt angelegt werden?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ret != QMessageBox.StandardButton.Yes:
                return False
            self.project_manager.close_project(delete_folder=True)

        name, ok = QInputDialog.getText(
            self,
            "Neues Projekt anlegen",
            "Projektname (erstellt einen temporären Ordner im Benutzerverzeichnis):",
        )
        if not ok:
            return False

        self.project_manager.create_project(name)
        return True

    def refresh(self):
        proj = self.project_manager.project
        icon_w, icon_h, tile_w, tile_h = self._tile_dimensions()
        self.list_items.blockSignals(True)
        self.list_items.clear()
        self._thumb_map.clear()

        if proj is None:
            self._current_idx = -1
            self.lbl_project_title.setText("Kein aktives Projekt")
            self.lbl_project_path.setText(
                "Legen Sie ein neues Projekt an oder drücken Sie [+] bei markierten Bildern in 'Sichten & Sortieren'."
            )
            self.lbl_project_stats.setText("")
            self.single_canvas.show_placeholder("📁", "Kein aktives Projekt", "Legen Sie ein Projekt an und markieren Sie Bilder mit [+].")
        else:
            self.lbl_project_title.setText(f"Projekt: {proj.name}")
            self.lbl_project_path.setText(f"Temporärer Projektordner: {proj.folder_path}")

            copied_cnt = 0
            for idx, p in enumerate(proj.marked_paths):
                is_copied = proj.is_copied(p)
                if is_copied:
                    copied_cnt += 1
                status = "✓ Im Projektordner" if is_copied else "Nur markiert"
                item = QListWidgetItem(f"{p.name}\n{status}")
                item.setData(Qt.ItemDataRole.UserRole, str(p))
                item.setSizeHint(QSize(tile_w, tile_h))
                item.setToolTip(f"Quelle: {p}\nStatus: {status}")
                p_str = str(p)
                if p_str in self._raw_thumb_cache:
                    item.setIcon(self._scaled_icon(self._raw_thumb_cache[p_str], icon_w, icon_h))
                else:
                    self._thumb_map.setdefault(p_str, []).append(idx)
                    task = ThumbnailTask(
                        path=p,
                        key_path=p_str,
                        signals=self._thumb_signals,
                        max_size=(960, 720),
                    )
                    QThreadPool.globalInstance().start(task)
                self.list_items.addItem(item)

            if proj.marked_paths:
                if not (0 <= self._current_idx < len(proj.marked_paths)):
                    self._current_idx = 0
            else:
                self._current_idx = -1

            self.lbl_project_stats.setText(
                f"{len(proj.marked_paths)} Bild(er) markiert · {copied_cnt} im Projektordner kopiert"
            )

        self.list_items.blockSignals(False)
        self._update_button_states()
        if self.view_stack.currentIndex() == 1:
            self._render_single_view()

    def _on_thumbnail_ready(self, path_str: str, qimage: QImage):
        if not qimage or qimage.isNull():
            return
        raw_pix = QPixmap.fromImage(qimage)
        self._raw_thumb_cache[path_str] = raw_pix
        icon_w, icon_h, _tile_w, _tile_h = self._tile_dimensions()
        icon = self._scaled_icon(raw_pix, icon_w, icon_h)
        for idx in self._thumb_map.pop(path_str, []):
            item = self.list_items.item(idx)
            if item is not None:
                item.setIcon(icon)

    def _on_selection_changed(self):
        sel = self.list_items.selectedItems()
        if sel:
            self._current_idx = self.list_items.row(sel[0])
        self._update_button_states()

    def _render_single_view(self):
        proj = self.project_manager.project
        if proj is None or not proj.marked_paths or not (0 <= self._current_idx < len(proj.marked_paths)):
            self.lbl_single_info.setText("Keine Bilder im Projekt")
            self.single_canvas.show_placeholder("🖼️", "Keine Bilder im Projekt", "Markieren Sie Bilder mit [+], um sie hier groß anzuzeigen.")
            return

        p = proj.marked_paths[self._current_idx]
        status = "✓ Im Projektordner" if proj.is_copied(p) else "Nur markiert"
        self.lbl_single_info.setText(
            f"{self._current_idx + 1} / {len(proj.marked_paths)} — {p.name} ({status})"
        )
        pil_img = load_preview_image(p, max_dim=3840)
        if pil_img:
            if pil_img.mode != "RGB":
                pil_img = pil_img.convert("RGB")
            data = pil_img.tobytes("raw", "RGB")
            qimg = QImage(data, pil_img.width, pil_img.height, pil_img.width * 3, QImage.Format.Format_RGB888)
            self.single_canvas.set_pixmap(QPixmap.fromImage(qimg.copy()), keep_zoom=False)
        else:
            raw_pix = self._raw_thumb_cache.get(str(p))
            if raw_pix is not None:
                self.single_canvas.set_pixmap(raw_pix, keep_zoom=False)
            else:
                self.single_canvas.show_placeholder("⚠️", "Vorschau nicht verfügbar", str(p))

    def _single_prev(self):
        proj = self.project_manager.project
        if proj and self._current_idx > 0:
            self._current_idx -= 1
            self._render_single_view()

    def _single_next(self):
        proj = self.project_manager.project
        if proj and self._current_idx < len(proj.marked_paths) - 1:
            self._current_idx += 1
            self._render_single_view()

    def _update_button_states(self):
        proj = self.project_manager.project
        has_proj = proj is not None
        has_items = has_proj and len(proj.marked_paths) > 0
        has_sel = len(self.list_items.selectedItems()) > 0
        self.btn_open_folder.setEnabled(has_proj)
        self.btn_close_project.setEnabled(has_proj)
        self.btn_copy_to_folder.setEnabled(has_items)
        self.btn_remove_selected.setEnabled(has_sel)
        self.btn_fullscreen.setEnabled(has_items)

    def copy_all_to_folder(self):
        proj = self.project_manager.project
        if proj is None or not proj.marked_paths:
            return
        copied, skipped, errors = self.project_manager.copy_to_project_folder()
        self.refresh()
        if errors:
            QMessageBox.warning(
                self,
                "Kopieren teilweise fehlgeschlagen",
                f"{copied} kopiert, {skipped} bereits vorhanden, {len(errors)} Fehler:\n"
                + "\n".join(errors[:5]),
            )
        else:
            QMessageBox.information(
                self,
                "In Projektordner kopiert",
                f"{copied} Bild(er) wurden in den Projektordner kopiert"
                + (f" ({skipped} bereits vorhanden)." if skipped else ".")
                + f"\n\nOrdner: {proj.folder_path}",
            )

    def remove_selected_from_project(self):
        sel = self.list_items.selectedItems()
        if not sel:
            return
        paths = [Path(it.data(Qt.ItemDataRole.UserRole)) for it in sel]
        self.project_manager.remove_items(paths, delete_copied=True)

    def _open_project_folder(self):
        proj = self.project_manager.project
        if proj is None:
            return
        proj.folder_path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(proj.folder_path)))

    def close_project_interactive(self):
        proj = self.project_manager.project
        if proj is None:
            return
        ret = QMessageBox.question(
            self,
            "Projekt schließen & Temp-Ordner löschen",
            f"Möchten Sie das Projekt '{proj.name}' wirklich schließen?\n\n"
            f"Der temporäre Ordner wird dabei gelöscht:\n{proj.folder_path}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return
        ok, msg = self.project_manager.close_project(delete_folder=True)
        if ok:
            QMessageBox.information(self, "Projekt geschlossen", msg)
        else:
            QMessageBox.warning(self, "Fehler beim Schließen", msg)

    def open_fullscreen_preview(self):
        proj = self.project_manager.project
        if proj is None or not proj.marked_paths:
            return
        idx = self._current_idx if 0 <= self._current_idx < len(proj.marked_paths) else 0
        from gui_qt.dialogs.quick_preview_dialog import QuickPreviewDialog
        dlg = QuickPreviewDialog(
            items=proj.marked_paths,
            start_index=idx,
            parent=self,
            config=self.config,
            fullscreen=True,
        )
        dlg.exec()
        if 0 <= dlg.current_idx < len(proj.marked_paths):
            self._current_idx = dlg.current_idx
            if self.view_stack.currentIndex() == 1:
                self._render_single_view()

    def _on_item_double_clicked(self, item: QListWidgetItem):
        self._current_idx = self.list_items.row(item)
        self.open_fullscreen_preview()

    def keyPressEvent(self, event: QKeyEvent):
        key = event.key()
        if key == Qt.Key.Key_Delete and self.list_items.selectedItems():
            self.remove_selected_from_project()
            return
        if self.view_stack.currentIndex() == 1:
            if key == Qt.Key.Key_Left:
                self._single_prev()
                return
            if key == Qt.Key.Key_Right:
                self._single_next()
                return
        super().keyPressEvent(event)
