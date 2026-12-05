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
    QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QProgressDialog, QPushButton, QVBoxLayout, QWidget
)

from core.config import AppConfig
from core.project import ProjectManager
from gui_qt.styles.icons import get_check_all_icon, get_folder_icon, get_trash_icon
from gui_qt.workers.thumb_worker import ThumbnailSignals, ThumbnailTask


class ProjectTabView(QWidget):
    """Dedicated tab for managing the active temporary photo collection project."""

    def __init__(
        self,
        config: AppConfig,
        project_manager: Optional[ProjectManager] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.config = config
        self.project_manager = project_manager or ProjectManager(config)
        self._thumb_cache: Dict[str, QIcon] = {}
        self._thumb_map: Dict[str, List[int]] = {}
        self._thumb_signals = ThumbnailSignals()
        self._thumb_signals.thumbnail_ready.connect(self._on_thumbnail_ready)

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
        self.btn_new_project.setIcon(get_folder_icon("#38bdf8", 14))
        self.btn_new_project.clicked.connect(self.create_project_interactive)
        top_row.addWidget(self.btn_new_project)

        self.btn_open_folder = QPushButton("Ordner öffnen")
        self.btn_open_folder.setIcon(get_folder_icon("#cbd5e1", 14))
        self.btn_open_folder.clicked.connect(self._open_project_folder)
        top_row.addWidget(self.btn_open_folder)

        self.btn_close_project = QPushButton("Projekt schließen && löschen")
        self.btn_close_project.setIcon(get_trash_icon("#ef4444", 14))
        self.btn_close_project.clicked.connect(self.close_project_interactive)
        top_row.addWidget(self.btn_close_project)

        card_layout.addLayout(top_row)

        # Action Row
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.btn_copy_to_folder = QPushButton("Markierte Bilder in Projektordner kopieren")
        self.btn_copy_to_folder.setObjectName("primaryBtn")
        self.btn_copy_to_folder.setIcon(get_check_all_icon("#ffffff", 14))
        self.btn_copy_to_folder.clicked.connect(self.copy_all_to_folder)
        action_row.addWidget(self.btn_copy_to_folder)

        self.btn_remove_selected = QPushButton("Auswahl aus Projekt entfernen [Entf]")
        self.btn_remove_selected.setIcon(get_trash_icon("#fca5a5", 14))
        self.btn_remove_selected.clicked.connect(self.remove_selected_from_project)
        action_row.addWidget(self.btn_remove_selected)

        action_row.addStretch()
        card_layout.addLayout(action_row)

        layout.addWidget(card)

        # Marked Images Grid
        self.list_items = QListWidget(self)
        self.list_items.setObjectName("cullingGridList")
        self.list_items.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_items.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_items.setMovement(QListWidget.Movement.Static)
        self.list_items.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list_items.setIconSize(QSize(160, 120))
        self.list_items.setGridSize(QSize(192, 174))
        self.list_items.setSpacing(8)
        self.list_items.setWordWrap(True)
        self.list_items.setUniformItemSizes(True)
        self.list_items.itemSelectionChanged.connect(self._update_button_states)
        self.list_items.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.list_items, stretch=1)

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
        self.list_items.blockSignals(True)
        self.list_items.clear()
        self._thumb_map.clear()

        if proj is None:
            self.lbl_project_title.setText("Kein aktives Projekt")
            self.lbl_project_path.setText(
                "Legen Sie ein neues Projekt an oder drücken Sie [+] bei markierten Bildern in 'Sichten & Sortieren'."
            )
            self.lbl_project_stats.setText("")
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
                item.setToolTip(f"Quelle: {p}\nStatus: {status}")
                p_str = str(p)
                if p_str in self._thumb_cache:
                    item.setIcon(self._thumb_cache[p_str])
                else:
                    self._thumb_map.setdefault(p_str, []).append(idx)
                    task = ThumbnailTask(
                        path=p,
                        key_path=p_str,
                        signals=self._thumb_signals,
                        max_size=(320, 240),
                    )
                    QThreadPool.globalInstance().start(task)
                self.list_items.addItem(item)

            self.lbl_project_stats.setText(
                f"{len(proj.marked_paths)} Bild(er) markiert · {copied_cnt} im Projektordner kopiert"
            )

        self.list_items.blockSignals(False)
        self._update_button_states()

    def _on_thumbnail_ready(self, path_str: str, qimage: QImage):
        if not qimage or qimage.isNull():
            return
        pix = QPixmap.fromImage(qimage).scaled(
            160, 120,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        icon = QIcon(pix)
        self._thumb_cache[path_str] = icon
        for idx in self._thumb_map.pop(path_str, []):
            item = self.list_items.item(idx)
            if item is not None:
                item.setIcon(icon)

    def _update_button_states(self):
        proj = self.project_manager.project
        has_proj = proj is not None
        has_items = has_proj and len(proj.marked_paths) > 0
        has_sel = len(self.list_items.selectedItems()) > 0
        self.btn_open_folder.setEnabled(has_proj)
        self.btn_close_project.setEnabled(has_proj)
        self.btn_copy_to_folder.setEnabled(has_items)
        self.btn_remove_selected.setEnabled(has_sel)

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

    def _on_item_double_clicked(self, item: QListWidgetItem):
        proj = self.project_manager.project
        if proj is None or not proj.marked_paths:
            return
        idx = self.list_items.row(item)
        if 0 <= idx < len(proj.marked_paths):
            from gui_qt.dialogs.quick_preview_dialog import QuickPreviewDialog
            dlg = QuickPreviewDialog(
                items=proj.marked_paths,
                start_index=idx,
                parent=self,
                config=self.config,
                fullscreen=False,
            )
            dlg.exec()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Delete and self.list_items.selectedItems():
            self.remove_selected_from_project()
            return
        super().keyPressEvent(event)
