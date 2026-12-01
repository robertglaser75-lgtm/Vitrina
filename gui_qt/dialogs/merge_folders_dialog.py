"""Dialog for merging images from multiple folders into a single target folder."""

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPushButton, QVBoxLayout
)

from gui_qt.models.culling_model import _collect_merge_media_files, merge_folders_images


class MergeFoldersDialog(QDialog):
    """Lets the user pick source folders and a target folder to consolidate photos."""

    def __init__(
        self,
        source_folders: Optional[List[Path]] = None,
        target_folder: Optional[Path] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Ordner zusammenführen")
        self.resize(560, 460)
        self._sources: List[Path] = []
        self._init_ui()

        if target_folder:
            self.edit_target.setText(str(target_folder))
        if source_folders:
            self._add_sources(source_folders)
        self._update_preview()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        lbl_info = QLabel(
            "Führt Bilder (inkl. RAW, JPEG, Videos & XMP-Sidecars) aus mehreren "
            "Quellordnern sicher in einen gemeinsamen Zielordner zusammen."
        )
        lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(lbl_info)

        # Target folder row
        lbl_target = QLabel("Zielordner:")
        lbl_target.setStyleSheet("font-weight: bold;")
        layout.addWidget(lbl_target)

        target_row = QHBoxLayout()
        self.edit_target = QLineEdit()
        self.edit_target.setPlaceholderText("Zielordner auswählen (z. B. Monatsordner oder übergeordneter Ordner)...")
        self.edit_target.textChanged.connect(self._update_preview)
        target_row.addWidget(self.edit_target, stretch=1)

        self.btn_browse_target = QPushButton("Durchsuchen...")
        self.btn_browse_target.clicked.connect(self._browse_target)
        target_row.addWidget(self.btn_browse_target)

        self.btn_parent_target = QPushButton("Übergeordneter")
        self.btn_parent_target.setToolTip("Übergeordneten Ordner des ersten Quellordners als Ziel setzen")
        self.btn_parent_target.clicked.connect(self._set_parent_as_target)
        target_row.addWidget(self.btn_parent_target)
        layout.addLayout(target_row)

        # Source folders list
        lbl_sources = QLabel("Quellordner:")
        lbl_sources.setStyleSheet("font-weight: bold;")
        layout.addWidget(lbl_sources)

        self.list_sources = QListWidget()
        self.list_sources.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        layout.addWidget(self.list_sources, stretch=1)

        src_btns = QHBoxLayout()
        self.btn_add_source = QPushButton("+ Ordner hinzufügen...")
        self.btn_add_source.clicked.connect(self._browse_add_source)
        src_btns.addWidget(self.btn_add_source)

        self.btn_add_subfolders = QPushButton("Unterordner von Ziel laden")
        self.btn_add_subfolders.setToolTip("Fügt alle direkten Unterordner des Zielordners als Quellen hinzu")
        self.btn_add_subfolders.clicked.connect(self._load_target_subfolders)
        src_btns.addWidget(self.btn_add_subfolders)

        self.btn_remove_source = QPushButton("Entfernen")
        self.btn_remove_source.clicked.connect(self._remove_selected_sources)
        src_btns.addWidget(self.btn_remove_source)

        self.btn_clear_sources = QPushButton("Leeren")
        self.btn_clear_sources.clicked.connect(self._clear_sources)
        src_btns.addWidget(self.btn_clear_sources)
        layout.addLayout(src_btns)

        # Options
        self.chk_recursive = QCheckBox("Unterordner der Quellordner rekursiv einbeziehen")
        self.chk_recursive.toggled.connect(self._update_preview)
        layout.addWidget(self.chk_recursive)

        self.chk_move = QCheckBox("Dateien verschieben (deaktivieren für Kopieren)")
        self.chk_move.setChecked(True)
        layout.addWidget(self.chk_move)

        self.chk_cleanup = QCheckBox("Leere Quellordner nach dem Verschieben entfernen")
        self.chk_cleanup.setChecked(True)
        layout.addWidget(self.chk_cleanup)

        # Preview status
        self.lbl_preview = QLabel("")
        self.lbl_preview.setStyleSheet("color: #38bdf8; font-weight: 600; font-size: 11px;")
        layout.addWidget(self.lbl_preview)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_cancel = QPushButton("Abbrechen")
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_merge = QPushButton("Zusammenführen")
        self.btn_merge.setDefault(True)
        self.btn_merge.clicked.connect(self._on_accept)
        btn_row.addWidget(self.btn_merge)
        layout.addLayout(btn_row)

    def _add_sources(self, paths: List[Path]):
        existing = {p.resolve() for p in self._sources if p.exists()}
        for p in paths:
            if p and p.exists() and p.is_dir():
                res = p.resolve()
                if res not in existing:
                    existing.add(res)
                    self._sources.append(p)
                    self.list_sources.addItem(str(p))

    def _browse_target(self):
        start = self.edit_target.text().strip() or (str(self._sources[0].parent) if self._sources else "")
        d = QFileDialog.getExistingDirectory(self, "Zielordner wählen", start)
        if d:
            self.edit_target.setText(d)

    def _set_parent_as_target(self):
        if self._sources:
            self.edit_target.setText(str(self._sources[0].parent))

    def _browse_add_source(self):
        start = self.edit_target.text().strip() or (str(self._sources[0]) if self._sources else "")
        d = QFileDialog.getExistingDirectory(self, "Quellordner hinzufügen", start)
        if d:
            self._add_sources([Path(d)])
            self._update_preview()

    def _load_target_subfolders(self):
        t_str = self.edit_target.text().strip()
        if not t_str:
            return
        t_path = Path(t_str)
        if not t_path.exists() or not t_path.is_dir():
            return
        subdirs = sorted([p for p in t_path.iterdir() if p.is_dir() and not p.name.startswith(".")], key=lambda p: p.name.lower())
        self._add_sources(subdirs)
        self._update_preview()

    def _remove_selected_sources(self):
        rows = sorted({idx.row() for idx in self.list_sources.selectedIndexes()}, reverse=True)
        for r in rows:
            self.list_sources.takeItem(r)
            if 0 <= r < len(self._sources):
                self._sources.pop(r)
        self._update_preview()

    def _clear_sources(self):
        self.list_sources.clear()
        self._sources.clear()
        self._update_preview()

    def _update_preview(self):
        t_str = self.edit_target.text().strip()
        target_p = Path(t_str) if t_str else None
        if target_p and self._sources:
            files = _collect_merge_media_files(self._sources, target_p, self.chk_recursive.isChecked())
            self.lbl_preview.setText(f"{len(self._sources)} Quellordner • {len(files)} Mediendatei(en) zum Zusammenführen gefunden")
            self.btn_merge.setEnabled(len(files) > 0)
        elif self._sources:
            self.lbl_preview.setText(f"{len(self._sources)} Quellordner ausgewählt – bitte Zielordner angeben")
            self.btn_merge.setEnabled(False)
        else:
            self.lbl_preview.setText("Keine Quellordner ausgewählt")
            self.btn_merge.setEnabled(False)

    def _on_accept(self):
        t_str = self.edit_target.text().strip()
        if not t_str or not self._sources:
            QMessageBox.warning(self, "Unvollständige Auswahl", "Bitte mindestens einen Quellordner und einen Zielordner angeben.")
            return
        self.accept()

    @property
    def source_folders(self) -> List[Path]:
        return list(self._sources)

    @property
    def target_folder(self) -> Optional[Path]:
        t = self.edit_target.text().strip()
        return Path(t) if t else None

    @property
    def move_files(self) -> bool:
        return self.chk_move.isChecked()

    @property
    def include_subfolders(self) -> bool:
        return self.chk_recursive.isChecked()

    @property
    def remove_empty_sources(self) -> bool:
        return self.chk_cleanup.isChecked()


def execute_merge_folders_dialog(
    parent,
    source_folders: Optional[List[Path]] = None,
    target_folder: Optional[Path] = None,
    current_folder: Optional[Path] = None,
    tree_widget=None,
    on_merged=None,
) -> Optional[Path]:
    """Opens MergeFoldersDialog, executes the merge, refreshes tree_widget, and invokes on_merged(dest)."""
    if source_folders is None and current_folder:
        subdirs = sorted(
            [p for p in current_folder.iterdir() if p.is_dir() and not p.name.startswith(".")],
            key=lambda p: p.name.lower(),
        ) if current_folder.exists() else []
        if subdirs:
            source_folders = subdirs
            target_folder = target_folder or current_folder
        else:
            source_folders = [current_folder]
            target_folder = target_folder or current_folder.parent

    dlg = MergeFoldersDialog(
        source_folders=source_folders,
        target_folder=target_folder,
        parent=parent,
    )
    if dlg.exec() != MergeFoldersDialog.DialogCode.Accepted:
        return None

    dest = dlg.target_folder
    if not dest:
        return None

    count, renamed, errors = merge_folders_images(
        source_folders=dlg.source_folders,
        target_folder=dest,
        move_files=dlg.move_files,
        include_subfolders=dlg.include_subfolders,
        remove_empty_sources=dlg.remove_empty_sources,
    )

    verb = "verschoben" if dlg.move_files else "kopiert"
    msg = f"{count} Mediendatei(en) erfolgreich nach\n{dest}\n{verb}."
    if renamed:
        msg += f"\n\n{renamed} Datei(en) wegen Namensgleichheit automatisch umbenannt."
    if errors:
        msg += f"\n\nFehler ({len(errors)}):\n" + "\n".join(errors[:5])
        QMessageBox.warning(parent, "Ordner zusammenführen", msg)
    else:
        QMessageBox.information(parent, "Ordner zusammenführen", msg)

    if tree_widget is not None:
        tree_widget.refresh()
    if dest.exists() and on_merged is not None:
        on_merged(dest)
    return dest
