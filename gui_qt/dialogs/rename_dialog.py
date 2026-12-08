"""Batch Rename Dialog for Vitrina (Transfer & Archiving Tab).

Allows renaming marked files on either Source or Destination side
using configurable patterns with EXIF placeholders, companion sidecar synchronization,
collision safety, and real-time preview table.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
)

from core.config import AppConfig
from core.exif_reader import MediaMetadata, extract_metadata
from core.naming import format_filename, sanitize_filename
from core.perf_tracker import perf_tracker
from gui_qt.styles.icons import get_search_icon, get_tag_icon
from gui_qt.widgets.paired_header import PairedHeaderView


@dataclass
class RenamePlanItem:
    """Represents a planned file rename operation."""
    original_path: Path
    new_filename: str
    new_path: Path
    metadata: MediaMetadata
    companions: List[Tuple[Path, Path]]  # [(old_path, new_path)]
    status_text: str


class BatchRenameDialog(QDialog):
    """Interactive modal dialog for batch renaming marked files with pattern tags and live preview."""

    renaming_finished = Signal(list)  # Emits list of newly renamed Path objects

    TAGS = [
        ("{YYYY}", "Aufnahmejahr (4-stellig, z. B. 2026)"),
        ("{MM}", "Aufnahmemonat (01-12)"),
        ("{DD}", "Aufnahmetag (01-31)"),
        ("{hh}", "Aufnahmestunde (00-23)"),
        ("{mm}", "Aufnahmeminute (00-59)"),
        ("{ss}", "Aufnahmesekunde (00-59)"),
        ("{camera}", "Kameramodell (z. B. Canon_EOS_R5)"),
        ("{orig_name}", "Bisheriger Dateiname ohne Endung"),
        ("{num:04d}", "Laufende Nummerierung (0001, 0002...)"),
        ("{ext}", "Originale Dateiendung"),
    ]

    def __init__(
        self,
        items: List[Any],
        folder_path: Path,
        config: AppConfig,
        parent: Optional[QWidget] = None
    ):
        super().__init__(parent)
        self.items = items
        self.folder_path = folder_path
        self.config = config
        self.renamed_paths: List[Path] = []
        self._metadata_cache: Dict[str, MediaMetadata] = {}
        self._preview_rows_mode: Optional[str] = None
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(450)
        self._preview_timer.timeout.connect(self._update_preview)

        self.setWindowTitle("Vitrina - Dateien umbenennen")
        self.resize(840, 620)
        self.setMinimumSize(680, 480)
        self.setMaximumWidth(1200)

        self._setup_ui()
        self._update_preview()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # 1. Header Banner
        header = QHBoxLayout()
        header.setSpacing(10)

        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_tag_icon(size=26).pixmap(26, 26))
        header.addWidget(lbl_icon)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(2)
        lbl_title = QLabel("Dateien nach Muster umbenennen")
        lbl_title.setStyleSheet("font-size: 16px; font-weight: bold; color: #38bdf8;")
        title_vbox.addWidget(lbl_title)

        count_text = f"<b>{len(self.items)}</b> Datei{'en' if len(self.items) != 1 else ''} in <i>{self.folder_path.name}</i> markiert"
        lbl_sub = QLabel(count_text)
        lbl_sub.setStyleSheet("font-size: 11px; color: #94a3b8;")
        title_vbox.addWidget(lbl_sub)
        header.addLayout(title_vbox)

        header.addStretch()
        layout.addLayout(header)

        # 2. Pattern Configuration Card
        cfg_frame = QFrame()
        cfg_frame.setObjectName("renameConfigCard")
        cfg_layout = QVBoxLayout(cfg_frame)
        cfg_layout.setContentsMargins(12, 10, 12, 10)
        cfg_layout.setSpacing(8)

        # Pattern Input & Start Index
        row_pat = QHBoxLayout()
        row_pat.setSpacing(10)

        lbl_pat = QLabel("Dateinamen-Muster:")
        lbl_pat.setStyleSheet("font-weight: 600; font-size: 12px;")
        row_pat.addWidget(lbl_pat)

        initial_pat = (
            getattr(self.config, "rename_file_pattern", "")
            or getattr(self.config, "file_pattern", "")
            or "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}"
        )
        self.edit_pattern = QLineEdit(initial_pat)
        self.edit_pattern.setPlaceholderText("{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}")
        self.edit_pattern.textChanged.connect(self._schedule_preview_update)
        self.edit_pattern.editingFinished.connect(self._update_preview)
        self.edit_pattern.returnPressed.connect(self._update_preview)
        row_pat.addWidget(self.edit_pattern, 1)

        lbl_start = QLabel("Startnummer:")
        lbl_start.setStyleSheet("font-size: 11px;")
        row_pat.addWidget(lbl_start)

        self.spin_start_num = QSpinBox()
        self.spin_start_num.setRange(1, 999999)
        self.spin_start_num.setValue(1)
        self.spin_start_num.valueChanged.connect(self._schedule_preview_update)
        row_pat.addWidget(self.spin_start_num)

        cfg_layout.addLayout(row_pat)

        # Tag Chips Bar (2 rows of clickable chips)
        lbl_chips_title = QLabel("Platzhalter anklicken zum Einfügen:")
        lbl_chips_title.setStyleSheet("color: #64748b; font-size: 10px; font-weight: 500;")
        cfg_layout.addWidget(lbl_chips_title)

        chips_grid = QGridLayout()
        chips_grid.setSpacing(4)
        chips_grid.setContentsMargins(0, 0, 0, 0)
        for i, (tag, tip) in enumerate(self.TAGS):
            btn = QPushButton(tag)
            btn.setObjectName("chipBtn")
            btn.setToolTip(tip)
            btn.clicked.connect(lambda chk=False, t=tag: self._insert_tag(t))
            chips_grid.addWidget(btn, i // 5, i % 5)

        cfg_layout.addLayout(chips_grid)

        # Options Checkboxes
        opts_row = QHBoxLayout()
        opts_row.setSpacing(16)

        self.chk_sync_companions = QCheckBox("Zugehörige Begleitdateien (.xmp, RAW/JPG) synchron umbenennen")
        self.chk_sync_companions.setChecked(True)
        self.chk_sync_companions.toggled.connect(self._update_preview)
        opts_row.addWidget(self.chk_sync_companions)

        self.chk_collision_safe = QCheckBox("Kollisionsschutz (_1, _2 bei Namenskonflikten anhängen)")
        self.chk_collision_safe.setChecked(True)
        self.chk_collision_safe.toggled.connect(self._update_preview)
        opts_row.addWidget(self.chk_collision_safe)

        opts_row.addStretch()
        cfg_layout.addLayout(opts_row)

        layout.addWidget(cfg_frame)

        # 3. Live Preview Table Header & Controls
        preview_hdr = QHBoxLayout()
        preview_hdr.setSpacing(10)

        lbl_tbl_title = QLabel("Vorschau der Umbenennung:")
        lbl_tbl_title.setStyleSheet("font-weight: 600; font-size: 12px; color: #94a3b8; margin-top: 4px;")
        preview_hdr.addWidget(lbl_tbl_title)

        preview_hdr.addStretch()

        self.chk_preview_first_only = QCheckBox("Nur erstes Bild als Beispiel in Vorschau")
        self.chk_preview_first_only.setChecked(len(self.items) > 10)
        self.chk_preview_first_only.setToolTip(
            "Zeigt bei vielen Dateien nur das erste Bild als Beispiel an. "
            "Beim Klick auf Umbenennen werden trotzdem alle markierten Dateien umbenannt."
        )
        self.chk_preview_first_only.toggled.connect(self._update_preview)
        preview_hdr.addWidget(self.chk_preview_first_only)

        self.btn_refresh_preview = QPushButton("Vorschau aktualisieren")
        self.btn_refresh_preview.setObjectName("secondaryBtn")
        self.btn_refresh_preview.clicked.connect(self._update_preview)
        preview_hdr.addWidget(self.btn_refresh_preview)

        layout.addLayout(preview_hdr)

        self.table_preview = QTableWidget()
        self.table_preview.setHorizontalHeader(PairedHeaderView(Qt.Orientation.Horizontal, self.table_preview))
        self.table_preview.setColumnCount(3)
        self.table_preview.setHorizontalHeaderLabels(["Alter Dateiname", "Neuer Dateiname", "Status"])
        h = self.table_preview.horizontalHeader()
        h.setStretchLastSection(False)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.table_preview.setColumnWidth(0, 260)
        self.table_preview.setColumnWidth(1, 320)
        self.table_preview.setColumnWidth(2, 200)
        self.table_preview.setAlternatingRowColors(True)
        self.table_preview.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table_preview, 1)

        # 4. Bottom Footer & Action Buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color: #38bdf8; font-size: 11px;")
        footer.addWidget(self.lbl_status)

        footer.addStretch()

        self.btn_cancel = QPushButton("Abbrechen")
        self.btn_cancel.setObjectName("secondaryBtn")
        self.btn_cancel.clicked.connect(self.reject)
        footer.addWidget(self.btn_cancel)

        self.btn_apply = QPushButton(f"🏷️ Jetzt {len(self.items)} Dateien umbenennen")
        self.btn_apply.setObjectName("primaryBtn")
        self.btn_apply.setStyleSheet("""
            QPushButton {
                background-color: #0284c7;
                color: white;
                font-weight: bold;
                padding: 6px 16px;
                border-radius: 4px;
                border: 1px solid #38bdf8;
            }
            QPushButton:hover {
                background-color: #0369a1;
            }
        """)
        self.btn_apply.clicked.connect(self._execute_rename)
        footer.addWidget(self.btn_apply)

        layout.addLayout(footer)

    _EXIF_PATTERN_TAGS = (
        "{YYYY}", "{YY}", "{MM}", "{M}", "{MONTH_NAME}",
        "{DD}", "{D}", "{hh}", "{mm}", "{ss}",
        "{camera}", "{make}", "{model}",
    )
    _COMPANION_EXTS = (".jpg", ".jpeg", ".cr3", ".cr2", ".nef", ".arw", ".dng")

    def _insert_tag(self, tag: str):
        self.edit_pattern.insert(tag)
        self.edit_pattern.setFocus()
        self._schedule_preview_update()

    def _schedule_preview_update(self):
        """Defers preview regeneration until pattern editing pauses."""
        self._preview_timer.start()

    @classmethod
    def _pattern_needs_exif(cls, pattern: str) -> bool:
        return any(tag in pattern for tag in cls._EXIF_PATTERN_TAGS)

    @staticmethod
    def _name_key(name: str) -> str:
        return name.lower() if os.name == "nt" else name

    def _scan_folder_names(self) -> Dict[str, str]:
        """Scans folder_path once to avoid repeated per-file stat syscalls."""
        existing: Dict[str, str] = {}
        try:
            with os.scandir(self.folder_path) as it:
                for entry in it:
                    existing[self._name_key(entry.name)] = entry.name
        except OSError:
            pass
        return existing

    def _get_metadata(self, item: Any, path: Path, need_exif: bool) -> MediaMetadata:
        """Returns cached EXIF metadata or fast stat-free metadata when EXIF is unused."""
        p_str = str(path)
        cached = self._metadata_cache.get(p_str)
        if cached is not None:
            return cached

        if need_exif:
            try:
                meta = extract_metadata(path)
                self._metadata_cache[p_str] = meta
                return meta
            except Exception:
                pass

        size = getattr(item, "size", None)
        mtime = getattr(item, "mtime", None)
        if size is None or mtime is None:
            try:
                st = path.stat()
                size = st.st_size
                mtime = st.st_mtime
            except OSError:
                size = 0
                mtime = 0.0

        return MediaMetadata(
            file_path=path,
            orig_name=path.stem,
            extension=path.suffix.lower(),
            file_size=int(size),
            date_taken=datetime.fromtimestamp(mtime) if mtime else datetime.now(),
            date_source="mtime",
        )

    def _preload_metadata_parallel(
        self,
        target_items: List[Any],
        progress_cb: Optional[Callable[[int, int], bool]] = None,
    ) -> None:
        """Extracts EXIF metadata in parallel for uncached items."""
        uncached: List[Tuple[Any, Path]] = []
        for it in target_items:
            p = it.path if hasattr(it, "path") else Path(it)
            if str(p) not in self._metadata_cache:
                uncached.append((it, p))

        if len(uncached) <= 1:
            return

        def _extract_one(entry: Tuple[Any, Path]) -> Tuple[str, MediaMetadata]:
            item, path = entry
            try:
                return str(path), extract_metadata(path)
            except Exception:
                size = getattr(item, "size", 0) or 0
                mtime = getattr(item, "mtime", 0.0) or 0.0
                return str(path), MediaMetadata(
                    file_path=path,
                    orig_name=path.stem,
                    extension=path.suffix.lower(),
                    file_size=int(size),
                    date_taken=datetime.fromtimestamp(mtime) if mtime else datetime.now(),
                    date_source="mtime",
                )

        total = len(uncached)
        workers = min(6, total)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for done, (key, meta) in enumerate(pool.map(_extract_one, uncached), 1):
                self._metadata_cache[key] = meta
                if progress_cb is not None and (done % 10 == 0 or done == total):
                    if not progress_cb(done, total):
                        break

    def _calculate_plan(
        self,
        limit: Optional[int] = None,
        progress_cb: Optional[Callable[[int, int], bool]] = None,
    ) -> List[RenamePlanItem]:
        import time as _time
        t0 = _time.perf_counter()
        pattern = self.edit_pattern.text().strip() or "{orig_name}"
        start_idx = self.spin_start_num.value()
        sync_companions = self.chk_sync_companions.isChecked()
        collision_safe = self.chk_collision_safe.isChecked()
        need_exif = self._pattern_needs_exif(pattern)
        existing_names = self._scan_folder_names()

        target_items = self.items[:limit] if limit is not None else self.items
        if need_exif and len(target_items) > 1:
            self._preload_metadata_parallel(target_items, progress_cb=progress_cb)
        total = len(target_items)
        plan: List[RenamePlanItem] = []
        claimed_keys: Set[str] = set()

        for idx, it in enumerate(target_items):
            if progress_cb is not None and idx % 20 == 0:
                if not progress_cb(idx, total):
                    break

            p = it.path if hasattr(it, "path") else Path(it)
            meta = self._get_metadata(it, p, need_exif=need_exif)

            current_num = start_idx + idx
            new_fname = format_filename(pattern, meta, index=current_num)
            clean_new_stem = Path(new_fname).stem
            ext = p.suffix

            target_new_fname = f"{clean_new_stem}{ext}"
            if collision_safe:
                col_counter = 1
                while target_new_fname != p.name:
                    key = self._name_key(target_new_fname)
                    if key not in claimed_keys and key not in existing_names:
                        break
                    target_new_fname = f"{clean_new_stem}_{col_counter}{ext}"
                    col_counter += 1

            claimed_keys.add(self._name_key(target_new_fname))
            new_path = self.folder_path / target_new_fname

            companion_pairs: List[Tuple[Path, Path]] = []
            status_text = "Keine Änderung" if p.name == target_new_fname else "Wird umbenannt"

            if sync_companions:
                new_stem = Path(target_new_fname).stem
                for sc_name, new_sc_name in (
                    (f"{p.name}.xmp", f"{target_new_fname}.xmp"),
                    (f"{p.stem}.xmp", f"{new_stem}.xmp"),
                ):
                    actual_sc = existing_names.get(self._name_key(sc_name))
                    if actual_sc and actual_sc != p.name:
                        companion_pairs.append((self.folder_path / actual_sc, self.folder_path / new_sc_name))

                ext_lower = ext.lower()
                for cand_ext in self._COMPANION_EXTS:
                    if cand_ext != ext_lower:
                        actual_paired = existing_names.get(self._name_key(f"{p.stem}{cand_ext}"))
                        if actual_paired and actual_paired != p.name:
                            companion_pairs.append((
                                self.folder_path / actual_paired,
                                self.folder_path / f"{new_stem}{cand_ext}",
                            ))

            if companion_pairs:
                ext_names = ", ".join(sorted(set(pair[0].suffix for pair in companion_pairs)))
                status_text += f" (+{len(companion_pairs)} Sidecar{'s' if len(companion_pairs) != 1 else ''}: {ext_names})"

            plan.append(RenamePlanItem(
                original_path=p,
                new_filename=target_new_fname,
                new_path=new_path,
                metadata=meta,
                companions=companion_pairs,
                status_text=status_text
            ))

        perf_tracker.record(
            "rename.calculate_plan",
            (_time.perf_counter() - t0) * 1000.0,
            item_count=len(plan),
            limit=limit,
        )
        return plan

    def _set_preview_row(
        self,
        row: int,
        old_name: str,
        new_name: str,
        status_text: str,
        new_color: str,
        status_color: str,
        set_old: bool = True,
    ):
        if set_old:
            self.table_preview.setItem(row, 0, QTableWidgetItem(old_name))
        item_new = QTableWidgetItem(new_name)
        item_status = QTableWidgetItem(status_text)
        item_new.setForeground(QBrush(QColor(new_color)))
        item_status.setForeground(QBrush(QColor(status_color)))
        self.table_preview.setItem(row, 1, item_new)
        self.table_preview.setItem(row, 2, item_status)

    def _update_preview(self):
        if self._preview_timer.isActive():
            self._preview_timer.stop()

        preview_first_only = self.chk_preview_first_only.isChecked() and len(self.items) > 1
        plan = self._calculate_plan(limit=1 if preview_first_only else None)
        mode = "first_only" if preview_first_only else "full"

        self.table_preview.blockSignals(True)
        self.table_preview.setUpdatesEnabled(False)
        try:
            if preview_first_only:
                needs_full_populate = (
                    self._preview_rows_mode != mode
                    or self.table_preview.rowCount() != len(self.items)
                )
                if needs_full_populate:
                    self.table_preview.setRowCount(len(self.items))
                    for row in range(1, len(self.items)):
                        it = self.items[row]
                        p = it.path if hasattr(it, "path") else Path(it)
                        self._set_preview_row(
                            row=row,
                            old_name=p.name,
                            new_name="— (wird beim Umbenennen berechnet)",
                            status_text="Ausstehend (Vorschau nur für 1. Datei)",
                            new_color="#64748b",
                            status_color="#64748b",
                            set_old=True,
                        )

                if plan:
                    first = plan[0]
                    unchanged = first.original_path.name == first.new_filename
                    self._set_preview_row(
                        row=0,
                        old_name=first.original_path.name,
                        new_name=first.new_filename,
                        status_text=first.status_text,
                        new_color="#94a3b8" if unchanged else "#38bdf8",
                        status_color="#64748b" if unchanged else "#4ade80",
                        set_old=needs_full_populate,
                    )
            else:
                self.table_preview.setRowCount(len(plan))
                for row, item in enumerate(plan):
                    unchanged = item.original_path.name == item.new_filename
                    self._set_preview_row(
                        row=row,
                        old_name=item.original_path.name,
                        new_name=item.new_filename,
                        status_text=item.status_text,
                        new_color="#94a3b8" if unchanged else "#38bdf8",
                        status_color="#64748b" if unchanged else "#4ade80",
                        set_old=True,
                    )
            self._preview_rows_mode = mode
        finally:
            self.table_preview.setUpdatesEnabled(True)
            self.table_preview.blockSignals(False)

        if preview_first_only:
            self.lbl_status.setText(
                f"Alle {len(self.items)} Dateien geladen — Vorschau nur für 1. Datei "
                f"(beim Umbenennen werden alle {len(self.items)} Dateien angepasst)."
            )
        else:
            changed_count = sum(1 for it in plan if it.original_path.name != it.new_filename)
            self.lbl_status.setText(f"{changed_count} von {len(plan)} Dateien ändern ihren Namen.")

    def _execute_rename(self, show_message: bool = True):
        if self._preview_timer.isActive():
            self._preview_timer.stop()

        progress: Optional[QProgressDialog] = None
        if show_message and self.isVisible() and len(self.items) > 25:
            progress = QProgressDialog(
                "Berechne Umbenennungsplan...",
                "Abbrechen",
                0,
                len(self.items) * 2,
                self,
            )
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(250)

        def _on_plan_progress(done: int, _total: int) -> bool:
            if progress is not None:
                progress.setValue(done)
                QApplication.processEvents()
                return not progress.wasCanceled()
            return True

        plan = self._calculate_plan(progress_cb=_on_plan_progress if progress is not None else None)
        if progress is not None and progress.wasCanceled():
            progress.close()
            return

        changed_items = [it for it in plan if it.original_path.name != it.new_filename or it.companions]

        if not changed_items:
            if progress is not None:
                progress.close()
            if show_message and self.isVisible():
                QMessageBox.information(
                    self,
                    "Keine Änderungen",
                    "Alle Dateien haben bereits den gewünschten Namen."
                )
            self.accept()
            return

        renamed_count = 0
        failed_count = 0
        error_msgs = []
        newly_created_paths: List[Path] = []
        base_progress = len(self.items)

        if progress is not None:
            progress.setLabelText(f"Benenne {len(changed_items)} Dateien um...")
            progress.setMaximum(base_progress + len(changed_items))

        for idx, item in enumerate(changed_items):
            if progress is not None and idx % 20 == 0:
                progress.setValue(base_progress + idx)
                QApplication.processEvents()
                if progress.wasCanceled():
                    break
            try:
                # 1. Rename main file
                if item.original_path != item.new_path and item.original_path.exists():
                    os.replace(item.original_path, item.new_path)
                    newly_created_paths.append(item.new_path)
                    renamed_count += 1
                else:
                    newly_created_paths.append(item.original_path)

                # 2. Rename companion files
                for comp_src, comp_dst in item.companions:
                    if comp_src.exists() and comp_src != comp_dst:
                        os.replace(comp_src, comp_dst)
            except Exception as e:
                failed_count += 1
                error_msgs.append(f"{item.original_path.name}: {e}")

        if progress is not None:
            progress.close()

        # Save pattern to config
        pat = self.edit_pattern.text().strip()
        if pat:
            self.config.rename_file_pattern = pat
            try:
                self.config.save()
            except Exception:
                pass

        self.renamed_paths = newly_created_paths
        self.renaming_finished.emit(newly_created_paths)

        if show_message and self.isVisible():
            if failed_count == 0:
                QMessageBox.information(
                    self,
                    "Umbenennung erfolgreich",
                    f"✓ {renamed_count} Datei{'en' if renamed_count != 1 else ''} wurde{'n' if renamed_count != 1 else ''} erfolgreich umbenannt."
                )
            else:
                QMessageBox.warning(
                    self,
                    "Teilweise umbenannt",
                    f"{renamed_count} Dateien umbenannt, {failed_count} fehlgeschlagen.\n\n" + "\n".join(error_msgs[:5])
                )

        self.accept()
