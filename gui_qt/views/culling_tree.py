"""Directory Tree Widget for Vitrina (Tab 2: Sichten & Sortieren).

Displays an interactive folder tree starting from a configurable entry point (Einstiegspunkt).
For each directory, shows:
- Total image count
- RAW file count
- JPEG file count

Supports lazy loading for high performance, smooth Ultrawide layout integration,
and one-click folder selection for culling.
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
from typing import Dict, List, Optional, Tuple
import weakref

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal, QUrl
from PySide6.QtGui import (
    QBrush, QColor, QDesktopServices, QFont, QIcon, QKeySequence,
    QShortcut, QStandardItem, QStandardItemModel
)
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QMenu, QMessageBox, QPushButton, QSizePolicy, QTreeView, QVBoxLayout, QWidget
)

from core.config import AppConfig
from gui_qt.models.culling_model import count_folder_images, scan_folder_summary
from gui_qt.styles.icons import (
    get_collapse_panel_icon, get_columns_icon, get_folder_icon,
    get_minus_icon, get_move_icon, get_plus_icon, get_refresh_icon,
    get_rename_icon, get_sort_icon, get_trash_icon, get_icon_color
)
from gui_qt.styles.theme import theme_manager
from gui_qt.widgets.elided_label import ElidedLabel
from gui_qt.widgets.paired_header import PairedHeaderView


DUMMY_ITEM_TEXT = "..."


class CullingDirectoryTreeWidget(QWidget):
    """Hierarchical folder tree widget showing photo counts (Total, RAW, JPEG)."""
    folder_selected = Signal(Path)
    root_changed = Signal(Path)
    collapse_panel_requested = Signal()
    merge_requested = Signal(list, object)  # (source_folders: List[Path], target_folder: Optional[Path])
    folder_moved = Signal(Path, Path)  # (old_path, new_path)
    folder_renamed = Signal(Path, Path)  # (old_path, new_path)
    folder_deleted = Signal(Path)  # (deleted_path)

    _instances: "weakref.WeakSet[CullingDirectoryTreeWidget]" = weakref.WeakSet()
    MIN_COL_WIDTHS: Dict[int, int] = {
        0: 110,  # Ordner
        1: 44,   # Bilder
        2: 40,   # RAW
        3: 40,   # JPG
    }

    def __init__(
        self,
        config: AppConfig,
        parent=None,
        title: str = "VERZEICHNISSE",
        config_root_key: Optional[str] = "culling_root_folder",
        default_root: Optional[Path] = None,
        show_collapse_btn: bool = True,
        show_change_root_btn: bool = True,
    ):
        super().__init__(parent)
        self.config = config
        self.title_text = title
        self.config_root_key = config_root_key
        self.default_root = default_root
        self.show_collapse_btn = show_collapse_btn
        self.show_change_root_btn = show_change_root_btn
        self.root_path: Optional[Path] = None
        self._sort_descending: bool = getattr(self.config, "tree_sort_descending", False)
        self._programmatic_col_resize: bool = False
        self._user_resized_cols: bool = False
        CullingDirectoryTreeWidget._instances.add(self)
        self._init_ui()
        saved_widths = self._load_saved_column_widths()
        if saved_widths:
            self._user_resized_cols = True
            self._apply_saved_column_widths(saved_widths)
        self._init_default_root()
        theme_manager.theme_changed.connect(self._on_theme_changed)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(6)

        # Header Card: Title, Einstiegspunkt, and Action Buttons
        card_header = QFrame()
        self.card_header = card_header
        card_header.setObjectName("treeHeaderCard")
        h_layout = QVBoxLayout(card_header)
        h_layout.setContentsMargins(6, 6, 6, 6)
        h_layout.setSpacing(6)

        title_row = QHBoxLayout()
        title_row.setSpacing(2)
        lbl_title = ElidedLabel(self.title_text, Qt.TextElideMode.ElideRight)
        lbl_title.setObjectName("treeTitleLabel")
        title_row.addWidget(lbl_title, stretch=1)

        self.btn_columns = QPushButton()
        self.btn_columns.setObjectName("treeToolBtn")
        self.btn_columns.setIcon(get_columns_icon(get_icon_color("normal"), 13))
        self.btn_columns.setIconSize(QSize(13, 13))
        self.btn_columns.setFixedSize(24, 22)
        self.btn_columns.setToolTip("Spalten ein-/ausblenden (Bilder, RAW, JPG)")
        self.btn_columns.clicked.connect(lambda _=False: self._show_columns_menu())
        title_row.addWidget(self.btn_columns)

        self.btn_sort = QPushButton()
        self.btn_sort.setObjectName("treeToolBtn")
        self.btn_sort.setIcon(get_sort_icon(self._sort_descending, get_icon_color("normal"), 13))
        self.btn_sort.setIconSize(QSize(13, 13))
        self.btn_sort.setFixedSize(24, 22)
        self.btn_sort.setToolTip(
            "Ordner-Sortierung: Absteigend (Z–A) – Klicken für Aufsteigend"
            if self._sort_descending
            else "Ordner-Sortierung: Aufsteigend (A–Z) – Klicken für Absteigend"
        )
        self.btn_sort.clicked.connect(self._toggle_sort_order)
        title_row.addWidget(self.btn_sort)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("treeToolBtn")
        self.btn_refresh.setIcon(get_refresh_icon(get_icon_color("normal"), 13))
        self.btn_refresh.setIconSize(QSize(13, 13))
        self.btn_refresh.setFixedSize(24, 22)
        self.btn_refresh.setToolTip("Verzeichnisbaum aktualisieren")
        self.btn_refresh.clicked.connect(self.refresh)
        title_row.addWidget(self.btn_refresh)

        self.btn_new_folder = QPushButton()
        self.btn_new_folder.setObjectName("treeToolBtn")
        self.btn_new_folder.setIcon(get_plus_icon(get_icon_color("accent"), 13))
        self.btn_new_folder.setIconSize(QSize(13, 13))
        self.btn_new_folder.setFixedSize(24, 22)
        self.btn_new_folder.setToolTip("Neuen Unterordner erstellen")
        self.btn_new_folder.clicked.connect(lambda: self.create_new_folder())
        title_row.addWidget(self.btn_new_folder)

        self.btn_move_folder = QPushButton()
        self.btn_move_folder.setObjectName("treeToolBtn")
        self.btn_move_folder.setIcon(get_move_icon(get_icon_color("normal"), 13))
        self.btn_move_folder.setIconSize(QSize(13, 13))
        self.btn_move_folder.setFixedSize(24, 22)
        self.btn_move_folder.setToolTip("Ausgewählte(n) Ordner verschieben (Mehrfachauswahl mit Strg/Shift möglich)")
        self.btn_move_folder.clicked.connect(lambda: self.move_folders())
        title_row.addWidget(self.btn_move_folder)

        self.btn_rename_folder = QPushButton()
        self.btn_rename_folder.setObjectName("treeToolBtn")
        self.btn_rename_folder.setIcon(get_rename_icon(get_icon_color("normal"), 13))
        self.btn_rename_folder.setIconSize(QSize(13, 13))
        self.btn_rename_folder.setFixedSize(24, 22)
        self.btn_rename_folder.setToolTip("Ausgewählten Ordner umbenennen [F2]")
        self.btn_rename_folder.clicked.connect(lambda: self.rename_folder())
        title_row.addWidget(self.btn_rename_folder)

        self.btn_delete_folder = QPushButton()
        self.btn_delete_folder.setObjectName("treeToolBtn")
        self.btn_delete_folder.setIcon(get_trash_icon("#f87171", 13))
        self.btn_delete_folder.setIconSize(QSize(13, 13))
        self.btn_delete_folder.setFixedSize(24, 22)
        self.btn_delete_folder.setToolTip("Leere(n) ausgewählte(n) Ordner löschen [Entf]")
        self.btn_delete_folder.clicked.connect(lambda: self.delete_empty_folders())
        title_row.addWidget(self.btn_delete_folder)

        self.btn_change_root = QPushButton()
        self.btn_change_root.setObjectName("treeToolBtn")
        self.btn_change_root.setIcon(get_folder_icon(get_icon_color("accent"), 13))
        self.btn_change_root.setIconSize(QSize(13, 13))
        self.btn_change_root.setFixedSize(24, 22)
        self.btn_change_root.setToolTip("Einstiegspunkt — Neuen Hauptordner für die Navigation auswählen")
        self.btn_change_root.setVisible(self.show_change_root_btn)
        self.btn_change_root.clicked.connect(self._on_choose_root_clicked)
        title_row.addWidget(self.btn_change_root)

        self.btn_expand_all = QPushButton()
        self.btn_expand_all.setObjectName("treeToolBtn")
        self.btn_expand_all.setIcon(get_plus_icon(get_icon_color("normal"), 13))
        self.btn_expand_all.setIconSize(QSize(13, 13))
        self.btn_expand_all.setFixedSize(24, 22)
        self.btn_expand_all.setToolTip("Unterordner ausklappen")
        self.btn_expand_all.clicked.connect(self._expand_two_levels)
        title_row.addWidget(self.btn_expand_all)

        self.btn_collapse_all = QPushButton()
        self.btn_collapse_all.setObjectName("treeToolBtn")
        self.btn_collapse_all.setIcon(get_minus_icon(get_icon_color("normal"), 13))
        self.btn_collapse_all.setIconSize(QSize(13, 13))
        self.btn_collapse_all.setFixedSize(24, 22)
        self.btn_collapse_all.setToolTip("Verzeichnisbaum einklappen (Alle Ordner schließen)")
        self.btn_collapse_all.clicked.connect(self.tree_view.collapseAll if hasattr(self, 'tree_view') else lambda: None)
        title_row.addWidget(self.btn_collapse_all)

        self.btn_collapse_panel = QPushButton()
        self.btn_collapse_panel.setObjectName("treeToolBtn")
        self.btn_collapse_panel.setIcon(get_collapse_panel_icon(get_icon_color("normal"), 13))
        self.btn_collapse_panel.setIconSize(QSize(13, 13))
        self.btn_collapse_panel.setFixedSize(24, 22)
        self.btn_collapse_panel.setToolTip("Verzeichnisbaum-Leiste einklappen [V]")
        self.btn_collapse_panel.setVisible(self.show_collapse_btn)
        self.btn_collapse_panel.clicked.connect(self.collapse_panel_requested.emit)
        title_row.addWidget(self.btn_collapse_panel)

        h_layout.addLayout(title_row)

        layout.addWidget(card_header)

        # Tree View Setup
        self.model = QStandardItemModel(0, 4)
        self.model.setHorizontalHeaderLabels(["Ordner", "Bilder", "RAW", "JPG"])

        self.tree_view = QTreeView()
        self.tree_view.setObjectName("directoryTreeView")
        self.tree_view.setModel(self.model)
        self.tree_view.setAlternatingRowColors(True)
        self.tree_view.setUniformRowHeights(True)
        self.tree_view.setAnimated(True)
        self.tree_view.setSortingEnabled(False)
        self.tree_view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self._on_context_menu)
        self.tree_view.expanded.connect(self._on_node_expanded)
        self.tree_view.clicked.connect(self._on_item_clicked)
        self._shortcut_rename = QShortcut(QKeySequence(Qt.Key.Key_F2), self.tree_view)
        self._shortcut_rename.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._shortcut_rename.activated.connect(lambda: self.rename_folder())
        self._shortcut_delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.tree_view)
        self._shortcut_delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        self._shortcut_delete.activated.connect(lambda: self.delete_empty_folders())

        # Connect collapse button now that tree_view exists
        self.btn_collapse_all.clicked.connect(self.tree_view.collapseAll)

        header = self.tree_view.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(28)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tree_view.setColumnWidth(1, 48)
        self.tree_view.setColumnWidth(2, 44)
        self.tree_view.setColumnWidth(3, 44)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.sectionResized.connect(self._on_header_section_resized)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(lambda pos: self._show_columns_menu(header.mapToGlobal(pos)))
        self._apply_column_visibility()

        layout.addWidget(self.tree_view, stretch=1)

    def _init_default_root(self):
        """Resolves initial entry point from config or common photo directories."""
        chosen = None

        # 1. Primary: saved entry point from configuration
        if self.config_root_key and hasattr(self.config, self.config_root_key):
            val = getattr(self.config, self.config_root_key)
            if val:
                p = Path(val)
                if p.exists() and p.is_dir():
                    chosen = p

        # 2. Secondary: default_root fallback (e.g. NAS archive or imported target)
        if not chosen and self.default_root and self.default_root.exists() and self.default_root.is_dir():
            chosen = self.default_root

        # 3. Third priority: culling root / last folder if applicable
        if not chosen and self.config.culling_root_folder:
            p = Path(self.config.culling_root_folder)
            if p.exists() and p.is_dir():
                chosen = p

        if not chosen and self.config.culling_last_folder:
            p = Path(self.config.culling_last_folder)
            if p.exists() and p.is_dir():
                chosen = p.parent if p.parent.exists() else p

        if not chosen and self.config.target_dir:
            p = Path(self.config.target_dir)
            if p.exists() and p.is_dir():
                chosen = p

        if not chosen:
            chosen = Path.home() / "Pictures"
            if not chosen.exists():
                chosen = Path.home()

        self.set_root_folder(chosen)

    def set_root_folder(self, path: Path):
        """Sets the root directory and builds the tree hierarchy."""
        if not path or not path.exists() or not path.is_dir():
            return

        self.root_path = path
        if self.config_root_key and hasattr(self.config, self.config_root_key):
            setattr(self.config, self.config_root_key, str(path))
            try:
                self.config.save()
            except Exception:
                pass

        # Update entry point tooltip with full path
        try:
            full_path_str = str(path.resolve())
        except Exception:
            full_path_str = str(path)
        self.btn_change_root.setToolTip(f"Einstiegspunkt ändern (aktuell: {full_path_str})")

        self.refresh()
        self.root_changed.emit(path)

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_column_visibility()
        if not self._user_resized_cols:
            QTimer.singleShot(0, self._recalculate_column_widths)

    def header_icon_min_width(self) -> int:
        """Minimum width needed to display all header icon buttons without clipping."""
        buttons = [
            self.btn_columns, self.btn_sort, self.btn_refresh, self.btn_new_folder,
            self.btn_move_folder, self.btn_rename_folder, self.btn_delete_folder,
            self.btn_change_root, self.btn_expand_all, self.btn_collapse_all,
            self.btn_collapse_panel,
        ]
        visible_w = sum(b.width() or 24 for b in buttons if b.isVisible())
        return max(190, visible_w + 36)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._user_resized_cols:
            self._update_horizontal_scrollbar_policy()
        else:
            self._recalculate_column_widths()

    def _load_saved_column_widths(self) -> Optional[List[int]]:
        raw = getattr(self.config, "tree_column_widths", None)
        if isinstance(raw, list) and len(raw) == 4 and all(isinstance(w, int) and w > 0 for w in raw):
            return [max(self.MIN_COL_WIDTHS.get(c, 32), w) for c, w in enumerate(raw)]
        return None

    def _apply_saved_column_widths(self, widths: List[int]):
        self._programmatic_col_resize = True
        try:
            for col, w in enumerate(widths):
                self.tree_view.setColumnWidth(col, max(self.MIN_COL_WIDTHS.get(col, 32), int(w)))
        finally:
            self._programmatic_col_resize = False
        self._update_horizontal_scrollbar_policy()

    def _save_column_widths(self):
        widths = [max(self.MIN_COL_WIDTHS.get(c, 32), self.tree_view.columnWidth(c)) for c in range(4)]
        self.config.tree_column_widths = widths
        try:
            self.config.save()
        except Exception:
            pass

    def _on_header_section_resized(self, logical_index: int, old_size: int, new_size: int):
        if self._programmatic_col_resize or not self.isVisible():
            return
        self._user_resized_cols = True
        self._save_column_widths()
        self._update_horizontal_scrollbar_policy()

    def _update_horizontal_scrollbar_policy(self):
        available_w = self.tree_view.viewport().width()
        if available_w <= 0:
            return
        total_w = sum(
            self.tree_view.columnWidth(c)
            for c in range(4)
            if not self.tree_view.isColumnHidden(c)
        )
        self.tree_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if total_w > available_w
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

    def _apply_column_visibility(self):
        """Applies persisted column visibility flags for Bilder, RAW, and JPG."""
        self._programmatic_col_resize = True
        try:
            self.tree_view.setColumnHidden(1, not bool(getattr(self.config, "tree_show_col_bilder", True)))
            self.tree_view.setColumnHidden(2, not bool(getattr(self.config, "tree_show_col_raw", True)))
            self.tree_view.setColumnHidden(3, not bool(getattr(self.config, "tree_show_col_jpg", True)))
        finally:
            self._programmatic_col_resize = False
        saved_widths = self._load_saved_column_widths() if self._user_resized_cols else None
        if saved_widths:
            self._apply_saved_column_widths(saved_widths)
        else:
            self._recalculate_column_widths()

    def _recalculate_column_widths(self):
        """Distributes available viewport width across visible columns, switching to scroll only below minimum widths."""
        available_w = self.tree_view.viewport().width()
        if available_w <= 0:
            return

        visible_cols = [c for c in range(4) if not self.tree_view.isColumnHidden(c)]
        if not visible_cols:
            return

        self._programmatic_col_resize = True
        try:
            total_min = sum(self.MIN_COL_WIDTHS[c] for c in visible_cols)
            if available_w <= total_min:
                self.tree_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
                for col in visible_cols:
                    self.tree_view.setColumnWidth(col, self.MIN_COL_WIDTHS[col])
                return

            self.tree_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            extra = available_w - total_min
            count_cols = [c for c in visible_cols if c != 0]

            count_widths: Dict[int, int] = {}
            used_count_total = 0
            for c in count_cols:
                bonus = min(14, extra // max(1, len(count_cols) * 3))
                w = self.MIN_COL_WIDTHS[c] + bonus
                count_widths[c] = w
                used_count_total += w

            if 0 in visible_cols:
                col0_w = max(self.MIN_COL_WIDTHS[0], available_w - used_count_total)
                self.tree_view.setColumnWidth(0, col0_w)
            for c, w in count_widths.items():
                self.tree_view.setColumnWidth(c, w)
        finally:
            self._programmatic_col_resize = False

    def set_column_visibility(self, col_idx: int, visible: bool):
        """Shows or hides a count column (1=Bilder, 2=RAW, 3=JPG), syncs all trees, and saves config."""
        attr_map = {
            1: "tree_show_col_bilder",
            2: "tree_show_col_raw",
            3: "tree_show_col_jpg",
        }
        attr = attr_map.get(col_idx)
        if not attr:
            return
        setattr(self.config, attr, bool(visible))
        self.tree_view.setColumnHidden(col_idx, not visible)
        self._recalculate_column_widths()

        # Synchronize all other live directory trees sharing this config
        for inst in list(CullingDirectoryTreeWidget._instances):
            if inst is not self and inst.config is self.config:
                inst._apply_column_visibility()

        try:
            self.config.save()
        except Exception:
            pass

    def _show_columns_menu(self, global_pos=None):
        """Opens menu to toggle Bilder, RAW, and JPG columns on or off."""
        self._apply_column_visibility()
        menu = QMenu(self)
        col_defs = [
            (1, "Spalte „Bilder“ anzeigen", not self.tree_view.isColumnHidden(1)),
            (2, "Spalte „RAW“ anzeigen", not self.tree_view.isColumnHidden(2)),
            (3, "Spalte „JPG“ anzeigen", not self.tree_view.isColumnHidden(3)),
        ]
        actions = {}
        for col_idx, label, checked in col_defs:
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(checked)
            actions[act] = col_idx

        pos = (
            global_pos
            if isinstance(global_pos, QPoint)
            else self.btn_columns.mapToGlobal(self.btn_columns.rect().bottomLeft())
        )
        chosen = menu.exec(pos)
        if chosen in actions:
            self.set_column_visibility(actions[chosen], chosen.isChecked())

    def _toggle_sort_order(self):
        """Toggles ascending/descending directory sorting and rebuilds the tree."""
        self._sort_descending = not self._sort_descending
        self.config.tree_sort_descending = self._sort_descending
        try:
            self.config.save()
        except Exception:
            pass
        self.btn_sort.setIcon(get_sort_icon(self._sort_descending, "#cbd5e1", 13))
        if self._sort_descending:
            self.btn_sort.setToolTip("Ordner-Sortierung: Absteigend (Z–A) – Klicken für Aufsteigend")
        else:
            self.btn_sort.setToolTip("Ordner-Sortierung: Aufsteigend (A–Z) – Klicken für Absteigend")
        self.refresh()

    def _collect_expanded_paths(self) -> set[str]:
        """Collects normalized path strings of all currently expanded tree nodes."""
        expanded: set[str] = set()
        root = self.model.item(0, 0)
        if not root:
            return expanded

        def _walk(item: QStandardItem):
            idx = self.model.indexFromItem(item)
            if idx.isValid() and self.tree_view.isExpanded(idx):
                p_str = item.data(Qt.ItemDataRole.UserRole)
                if p_str:
                    expanded.add(p_str)
                for r in range(item.rowCount()):
                    child = item.child(r, 0)
                    if child and child.text() != DUMMY_ITEM_TEXT:
                        _walk(child)

        _walk(root)
        return expanded

    def _restore_expanded_paths(self, parent_item: QStandardItem, expanded: set[str]):
        """Re-expands previously expanded child nodes top-down after a tree rebuild."""
        if not expanded:
            return
        for r in range(parent_item.rowCount()):
            child = parent_item.child(r, 0)
            if not child or child.text() == DUMMY_ITEM_TEXT:
                continue
            p_str = child.data(Qt.ItemDataRole.UserRole)
            if p_str and p_str in expanded:
                child_idx = self.model.indexFromItem(child)
                self._on_node_expanded(child_idx)
                self.tree_view.expand(child_idx)
                self._restore_expanded_paths(child, expanded)

    def refresh(self):
        """Re-scans the directory tree from the root path while preserving expanded folders."""
        expanded_paths = self._collect_expanded_paths()
        selected_folder = self._get_selected_folder() if self.model.rowCount() > 0 else None

        self.model.removeRows(0, self.model.rowCount())
        if not self.root_path or not self.root_path.exists():
            return

        # Add root folder as the top-level node with full path
        root_rows = self._build_folder_row(self.root_path, is_root=True)
        self.model.appendRow(root_rows)
        root_item = root_rows[0]

        # Scan immediate subdirectories under root
        self._populate_children(root_item, self.root_path)

        # Expand root item by default so user sees immediate contents
        root_idx = self.model.indexFromItem(root_item)
        self.tree_view.expand(root_idx)

        # Restore previously expanded subtrees and selection
        self._restore_expanded_paths(root_item, expanded_paths)
        if selected_folder and selected_folder.exists():
            self.select_folder(selected_folder)

    def _get_item_colors(self, total: int, raw: int, jpg: int):
        """Returns theme-compliant foreground colors for folder photo counts."""
        is_light = (theme_manager.effective_theme == "light")
        if is_light:
            c_tot = "#0f172a" if total > 0 else "#94a3b8"
            c_raw = "#be185d" if raw > 0 else "#94a3b8"
            c_jpg = "#0284c7" if jpg > 0 else "#94a3b8"
        else:
            c_tot = "#f8fafc" if total > 0 else "#475569"
            c_raw = "#f472b6" if raw > 0 else "#475569"
            c_jpg = "#38bdf8" if jpg > 0 else "#475569"
        return QBrush(QColor(c_tot)), QBrush(QColor(c_raw)), QBrush(QColor(c_jpg))

    def _on_theme_changed(self, theme_name: str):
        """Refreshes button icons and item colors when the theme switches."""
        self.btn_columns.setIcon(get_columns_icon(get_icon_color("normal"), 13))
        self.btn_sort.setIcon(get_sort_icon(self._sort_descending, get_icon_color("normal"), 13))
        self.btn_refresh.setIcon(get_refresh_icon(get_icon_color("normal"), 13))
        self.btn_expand_all.setIcon(get_plus_icon(get_icon_color("normal"), 13))
        self.btn_collapse_all.setIcon(get_minus_icon(get_icon_color("normal"), 13))
        self.btn_collapse_panel.setIcon(get_collapse_panel_icon(get_icon_color("normal"), 13))
        self.btn_change_root.setIcon(get_folder_icon(get_icon_color("accent"), 13))
        self._update_model_colors(self.model.invisibleRootItem())

    def _update_model_colors(self, parent_item: QStandardItem):
        """Recursively updates foreground colors for all items in the model."""
        if not parent_item:
            return
        row_count = parent_item.rowCount()
        for r in range(row_count):
            c0 = parent_item.child(r, 0)
            c1 = parent_item.child(r, 1)
            c2 = parent_item.child(r, 2)
            c3 = parent_item.child(r, 3)
            if c0:
                c0.setIcon(get_folder_icon(get_icon_color("accent"), 14))
            if c1 and c2 and c3:
                try:
                    tot = int(c1.text())
                    raw = int(c2.text())
                    jpg = int(c3.text())
                    col_tot, col_raw, col_jpg = self._get_item_colors(tot, raw, jpg)
                    c1.setForeground(col_tot)
                    c2.setForeground(col_raw)
                    c3.setForeground(col_jpg)
                except ValueError:
                    pass
            if c0 and c0.hasChildren():
                self._update_model_colors(c0)

    def _build_folder_row(
        self,
        folder: Path,
        is_root: bool = False,
        counts: Optional[Tuple[int, int, int]] = None,
    ) -> List[QStandardItem]:
        """Creates the 4 items for a folder row: (Ordner, Bilder, RAW, JPG)."""
        if counts is None:
            total, raw, jpg = count_folder_images(folder)
        else:
            total, raw, jpg = counts

        if is_root:
            try:
                folder_name = str(folder.resolve())
            except Exception:
                folder_name = str(folder)
        else:
            folder_name = folder.name if folder.name else str(folder)
        item_name = QStandardItem(folder_name)
        item_name.setIcon(get_folder_icon(get_icon_color("accent"), 14))
        item_name.setData(str(folder.resolve()), Qt.ItemDataRole.UserRole)
        item_name.setToolTip(f"{folder.resolve()}\nBilder: {total} | RAW: {raw} | JPG: {jpg}")
        item_name.setEditable(False)

        col_tot, col_raw, col_jpg = self._get_item_colors(total, raw, jpg)

        item_total = QStandardItem(str(total) if total > 0 else "0")
        item_total.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_total.setEditable(False)
        item_total.setForeground(col_tot)
        if total > 0:
            f = item_total.font()
            f.setBold(True)
            item_total.setFont(f)

        item_raw = QStandardItem(str(raw) if raw > 0 else "0")
        item_raw.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_raw.setEditable(False)
        item_raw.setForeground(col_raw)
        if raw > 0:
            f = item_raw.font()
            f.setBold(True)
            item_raw.setFont(f)

        item_jpg = QStandardItem(str(jpg) if jpg > 0 else "0")
        item_jpg.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_jpg.setEditable(False)
        item_jpg.setForeground(col_jpg)
        if jpg > 0:
            f = item_jpg.font()
            f.setBold(True)
            item_jpg.setFont(f)

        return [item_name, item_total, item_raw, item_jpg]

    def _has_subdirectories(self, folder: Path) -> bool:
        """Quick check if folder contains any valid non-hidden subdirectories."""
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    if entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_dir():
                            return True
                    except OSError:
                        continue
        except (PermissionError, OSError):
            return False
        return False

    def _populate_children(self, parent_item: QStandardItem, folder: Path):
        """Populates immediate subdirectories using parallel single-pass scans (NAS-friendly)."""
        try:
            subdirs: List[Path] = []
            with os.scandir(folder) as it:
                for entry in it:
                    if entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            subdirs.append(Path(entry.path))
                    except OSError:
                        continue
            subdirs.sort(key=lambda p: p.name.lower(), reverse=self._sort_descending)
        except (PermissionError, OSError):
            return

        if not subdirs:
            return

        if len(subdirs) == 1:
            summaries = [scan_folder_summary(subdirs[0])]
        else:
            workers = min(6, len(subdirs))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                summaries = list(pool.map(scan_folder_summary, subdirs))

        for sub, (total, raw, jpg, has_subdir) in zip(subdirs, summaries):
            row_items = self._build_folder_row(sub, counts=(total, raw, jpg))
            parent_item.appendRow(row_items)
            child_item = row_items[0]

            # If child itself has subdirectories, attach dummy item for lazy loading
            if has_subdir:
                dummy = QStandardItem(DUMMY_ITEM_TEXT)
                dummy.setEditable(False)
                child_item.appendRow([dummy, QStandardItem(""), QStandardItem(""), QStandardItem("")])

    def _on_node_expanded(self, index):
        """Handles lazy loading when a tree node is expanded."""
        item = self.model.itemFromIndex(index)
        if not item or item.column() != 0:
            return

        # Check if first child is dummy item
        if item.rowCount() == 1:
            first_child = item.child(0, 0)
            if first_child and first_child.text() == DUMMY_ITEM_TEXT:
                item.removeRow(0)
                folder_str = item.data(Qt.ItemDataRole.UserRole)
                if folder_str:
                    self._populate_children(item, Path(folder_str))

    def _on_item_clicked(self, index):
        """Triggered when user clicks any column in a directory row."""
        # Normalize to column 0 where UserRole stores the folder path
        col0_idx = index.siblingAtColumn(0)
        item = self.model.itemFromIndex(col0_idx)
        if not item:
            return

        folder_str = item.data(Qt.ItemDataRole.UserRole)
        if folder_str:
            p = Path(folder_str)
            if p.exists() and p.is_dir():
                self.folder_selected.emit(p)

    def _on_choose_root_clicked(self):
        """Opens file dialog for user to choose a new root directory."""
        initial = str(self.root_path) if self.root_path and self.root_path.exists() else str(Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Einstiegspunkt für Verzeichnisbaum wählen",
            initial
        )
        if chosen:
            self.set_root_folder(Path(chosen))

    def _expand_two_levels(self):
        """Expands top 2 levels for convenient quick browsing."""
        root_idx = self.model.index(0, 0)
        if root_idx.isValid():
            self.tree_view.expand(root_idx)
            root_item = self.model.itemFromIndex(root_idx)
            if root_item:
                for row in range(root_item.rowCount()):
                    child_idx = self.model.index(row, 0, root_idx)
                    self._on_node_expanded(child_idx)
                    self.tree_view.expand(child_idx)

    def select_folder(self, folder: Path) -> bool:
        """Finds and highlights the specified folder in the tree if present under root_path."""
        if not folder or not folder.exists() or not self.root_path:
            return False

        try:
            folder_res = folder.resolve()
            root_res = self.root_path.resolve()
            rel = folder_res.relative_to(root_res)
        except (ValueError, Exception):
            return False

        if self.model.rowCount() == 0:
            return False

        current_item = self.model.item(0, 0)
        if not current_item:
            return False

        if rel == Path("."):
            idx = self.model.indexFromItem(current_item)
            self.tree_view.setCurrentIndex(idx)
            self.tree_view.scrollTo(idx)
            return True

        parts = rel.parts
        for part in parts:
            idx = self.model.indexFromItem(current_item)
            if current_item.rowCount() == 1 and current_item.child(0, 0) and current_item.child(0, 0).text() == DUMMY_ITEM_TEXT:
                self._on_node_expanded(idx)

            matched_child = None
            for r in range(current_item.rowCount()):
                child = current_item.child(r, 0)
                if child:
                    child_path_str = child.data(Qt.ItemDataRole.UserRole)
                    if child_path_str and Path(child_path_str).name.lower() == part.lower():
                        matched_child = child
                        break

            if not matched_child:
                return False
            current_item = matched_child

        idx = self.model.indexFromItem(current_item)
        self.tree_view.setCurrentIndex(idx)
        self.tree_view.scrollTo(idx)
        return True

    def _get_selected_folder(self) -> Optional[Path]:
        """Returns the currently selected folder path in the tree, or root_path."""
        cur_idx = self.tree_view.currentIndex()
        if cur_idx.isValid():
            item = self.model.itemFromIndex(cur_idx.siblingAtColumn(0))
            if item:
                f_str = item.data(Qt.ItemDataRole.UserRole)
                if f_str:
                    p = Path(f_str)
                    if p.exists() and p.is_dir():
                        return p
        return self.root_path if (self.root_path and self.root_path.exists()) else None

    def create_new_folder(self, parent_folder: Optional[Path] = None, folder_name: Optional[str] = None) -> Optional[Path]:
        """Creates a new subfolder under parent_folder (or current selection), refreshes, and selects it."""
        base_dir = parent_folder or self._get_selected_folder()
        if not base_dir or not base_dir.exists() or not base_dir.is_dir():
            QMessageBox.warning(self, "Neuer Ordner", "Kein gültiger übergeordneter Ordner ausgewählt.")
            return None

        if folder_name is None:
            text, ok = QInputDialog.getText(
                self,
                "Neuer Ordner",
                f"Neuen Unterordner erstellen in:\n{base_dir}\n\nOrdnername:",
            )
            if not ok:
                return None
            folder_name = text

        clean_name = folder_name.strip()
        invalid_chars = set('<>:"/\\|?*')
        if not clean_name or clean_name in {".", ".."} or any(c in invalid_chars for c in clean_name):
            QMessageBox.warning(self, "Ungültiger Name", "Bitte einen gültigen Ordnernamen ohne Sonderzeichen (/ \\ : * ? \" < > |) eingeben.")
            return None

        new_dir = base_dir / clean_name
        if new_dir.exists():
            QMessageBox.information(self, "Ordner existiert bereits", f"Der Ordner '{clean_name}' existiert bereits.")
            self.select_folder(new_dir)
            return new_dir

        try:
            new_dir.mkdir(parents=False, exist_ok=False)
        except Exception as e:
            QMessageBox.critical(self, "Fehler beim Erstellen", f"Der Ordner konnte nicht erstellt werden:\n{e}")
            return None

        self.refresh()
        self.select_folder(new_dir)
        self.folder_selected.emit(new_dir)
        return new_dir

    def _get_selected_folders(self) -> List[Path]:
        """Returns all currently selected valid folder paths in the tree."""
        folders: List[Path] = []
        sel_model = self.tree_view.selectionModel()
        if sel_model:
            for sel_idx in sel_model.selectedRows(0):
                item = self.model.itemFromIndex(sel_idx)
                if item:
                    f_str = item.data(Qt.ItemDataRole.UserRole)
                    if f_str:
                        p = Path(f_str)
                        if p.exists() and p.is_dir() and p not in folders:
                            folders.append(p)
        if not folders:
            single = self._get_selected_folder()
            if single:
                folders.append(single)
        return folders

    def move_folder(
        self,
        source_folder: Optional[Path] = None,
        target_parent: Optional[Path] = None,
    ) -> Optional[Path]:
        """Moves a single source_folder (or current selection) into target_parent."""
        sources = [source_folder] if source_folder is not None else None
        moved = self.move_folders(source_folders=sources, target_parent=target_parent)
        return moved[0] if moved else None

    def move_folders(
        self,
        source_folders: Optional[List[Path]] = None,
        target_parent: Optional[Path] = None,
    ) -> List[Path]:
        """Moves one or more selected folders into target_parent, refreshes, and selects them."""
        sources = [p for p in (source_folders if source_folders is not None else self._get_selected_folders()) if p]
        if not sources:
            QMessageBox.warning(self, "Ordner verschieben", "Keine gültigen Quellordner ausgewählt.")
            return []

        valid_sources: List[Path] = []
        for src in sources:
            if not src.exists() or not src.is_dir():
                continue
            if self.root_path and src.resolve() == self.root_path.resolve():
                QMessageBox.warning(
                    self,
                    "Ordner verschieben",
                    "Der aktuelle Einstiegspunkt kann nicht verschoben werden.",
                )
                continue
            valid_sources.append(src)

        if not valid_sources:
            return []

        if target_parent is None:
            first = valid_sources[0]
            start_dir = str(first.parent) if first.parent.exists() else str(first)
            title = (
                f"Zielordner für {len(valid_sources)} Ordner wählen"
                if len(valid_sources) > 1
                else f"Zielordner für '{first.name}' wählen"
            )
            chosen = QFileDialog.getExistingDirectory(self, title, start_dir)
            if not chosen:
                return []
            target_parent = Path(chosen)

        if not target_parent.exists() or not target_parent.is_dir():
            QMessageBox.warning(self, "Ordner verschieben", "Der Zielordner existiert nicht.")
            return []

        dst_parent_res = target_parent.resolve()
        moved_pairs: List[tuple[Path, Path]] = []
        errors: List[str] = []

        for src in valid_sources:
            src_res = src.resolve()
            if dst_parent_res == src_res or dst_parent_res.is_relative_to(src_res):
                errors.append(f"{src.name}: Kann nicht in sich selbst oder einen Unterordner verschoben werden.")
                continue
            if src.parent.resolve() == dst_parent_res:
                moved_pairs.append((src, src))
                continue
            dest = target_parent / src.name
            if dest.exists():
                errors.append(f"{src.name}: Zielordner existiert bereits.")
                continue
            try:
                shutil.move(str(src), str(dest))
                moved_pairs.append((src, dest))
            except Exception as e:
                errors.append(f"{src.name}: {e}")

        if errors:
            QMessageBox.warning(self, "Ordner verschieben", "\n".join(errors[:5]))

        actual_moved = [(s, d) for s, d in moved_pairs if s != d]
        if actual_moved:
            self.refresh()
            self.select_folder(actual_moved[-1][1])
            for old_p, new_p in actual_moved:
                self.folder_moved.emit(old_p, new_p)
            self.folder_selected.emit(actual_moved[-1][1])

        return [d for _, d in moved_pairs]

    def rename_folder(
        self,
        source_folder: Optional[Path] = None,
        new_name: Optional[str] = None,
    ) -> Optional[Path]:
        """Renames source_folder (or current selection) in place, refreshes tree, and selects it."""
        src = source_folder or self._get_selected_folder()
        if not src or not src.exists() or not src.is_dir():
            QMessageBox.warning(self, "Ordner umbenennen", "Kein gültiger Ordner ausgewählt.")
            return None

        if self.root_path and src.resolve() == self.root_path.resolve():
            QMessageBox.warning(
                self,
                "Ordner umbenennen",
                "Der aktuelle Einstiegspunkt kann nicht umbenannt werden.",
            )
            return None

        if new_name is None:
            text, ok = QInputDialog.getText(
                self,
                "Ordner umbenennen",
                f"Neuer Name für '{src.name}':",
                text=src.name,
            )
            if not ok:
                return None
            new_name = text

        clean_name = new_name.strip()
        invalid_chars = set('<>:"/\\|?*')
        if not clean_name or clean_name in {".", ".."} or any(c in invalid_chars for c in clean_name):
            QMessageBox.warning(
                self,
                "Ungültiger Name",
                "Bitte einen gültigen Ordnernamen ohne Sonderzeichen (/ \\ : * ? \" < > |) eingeben.",
            )
            return None

        if clean_name == src.name:
            return src

        dest = src.parent / clean_name
        if dest.exists():
            QMessageBox.warning(
                self,
                "Name existiert bereits",
                f"Ein Ordner oder eine Datei mit dem Namen '{clean_name}' existiert bereits.",
            )
            return None

        try:
            src.rename(dest)
        except Exception as e:
            QMessageBox.critical(self, "Fehler beim Umbenennen", f"Der Ordner konnte nicht umbenannt werden:\n{e}")
            return None

        self.refresh()
        self.select_folder(dest)
        self.folder_renamed.emit(src, dest)
        self.folder_selected.emit(dest)
        return dest

    @staticmethod
    def _is_folder_empty(folder: Path) -> bool:
        try:
            with os.scandir(folder) as it:
                return next(it, None) is None
        except OSError:
            return False

    def delete_empty_folders(
        self,
        source_folders: Optional[List[Path]] = None,
        confirm: bool = True,
    ) -> List[Path]:
        """Deletes the selected empty folder(s) after verifying they contain no files or subfolders."""
        if source_folders is not None:
            candidates = [Path(p) for p in source_folders]
        else:
            candidates = self.get_selected_folders()
            if not candidates:
                cur = self.get_current_folder()
                if cur:
                    candidates = [cur]

        if not candidates:
            QMessageBox.information(self, "Ordner löschen", "Bitte wählen Sie mindestens einen leeren Ordner aus.")
            return []

        root_res = self.root_path.resolve() if self.root_path else None
        empty_targets: List[Path] = []
        non_empty: List[Path] = []
        root_blocked = False

        for p in candidates:
            if not p.exists() or not p.is_dir():
                continue
            if root_res and p.resolve() == root_res:
                root_blocked = True
                continue
            if self._is_folder_empty(p):
                empty_targets.append(p)
            else:
                non_empty.append(p)

        if non_empty:
            names = "\n".join(f"• {p.name}" for p in non_empty[:6])
            QMessageBox.warning(
                self,
                "Ordner nicht leer",
                "Nur leere Ordner können gelöscht werden.\n"
                f"Folgende Ordner enthalten noch Dateien oder Unterordner:\n{names}",
            )
            if not empty_targets:
                return []
        elif root_blocked and not empty_targets:
            QMessageBox.warning(
                self,
                "Einstiegspunkt",
                "Der aktuell aktive Einstiegspunkt kann nicht gelöscht werden.",
            )
            return []

        if not empty_targets:
            return []

        if confirm:
            if len(empty_targets) == 1:
                prompt = f"Möchten Sie den leeren Ordner wirklich löschen?\n\n{empty_targets[0]}"
            else:
                names = "\n".join(f"• {p.name}" for p in empty_targets[:8])
                prompt = f"Möchten Sie {len(empty_targets)} leere Ordner wirklich löschen?\n\n{names}"
            ret = QMessageBox.question(
                self,
                "Leere Ordner löschen",
                prompt,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ret != QMessageBox.StandardButton.Yes:
                return []

        deleted: List[Path] = []
        errors: List[str] = []
        fallback_parent: Optional[Path] = None
        for p in empty_targets:
            try:
                parent_dir = p.parent
                p.rmdir()
                deleted.append(p)
                if fallback_parent is None and parent_dir.exists():
                    fallback_parent = parent_dir
            except OSError as exc:
                errors.append(f"{p.name}: {exc}")

        if errors:
            QMessageBox.warning(
                self,
                "Löschen teilweise fehlgeschlagen",
                "\n".join(errors[:5]),
            )

        if deleted:
            self.refresh()
            if fallback_parent:
                self.select_folder(fallback_parent)
                self.folder_selected.emit(fallback_parent)
            for p in deleted:
                self.folder_deleted.emit(p)
        return deleted

    def _on_context_menu(self, pos):
        """Right-click context menu on a folder."""
        idx = self.tree_view.indexAt(pos)
        if not idx.isValid():
            return

        col0_idx = idx.siblingAtColumn(0)
        item = self.model.itemFromIndex(col0_idx)
        if not item:
            return

        folder_str = item.data(Qt.ItemDataRole.UserRole)
        if not folder_str:
            return
        folder_p = Path(folder_str)

        menu = QMenu(self)

        selected_folders: List[Path] = []
        sel_model = self.tree_view.selectionModel()
        if sel_model:
            for sel_idx in sel_model.selectedRows(0):
                sel_item = self.model.itemFromIndex(sel_idx)
                if sel_item:
                    s_str = sel_item.data(Qt.ItemDataRole.UserRole)
                    if s_str:
                        sp = Path(s_str)
                        if sp not in selected_folders:
                            selected_folders.append(sp)

        act_open = menu.addAction("🔍 Diesen Ordner anzeigen")
        act_new_folder = menu.addAction("📁 Neuen Unterordner erstellen...")
        act_rename_folder = menu.addAction("✏️ Ordner umbenennen... [F2]")
        if len(selected_folders) > 1:
            act_move_folder = menu.addAction(f"📂 {len(selected_folders)} ausgewählte Ordner verschieben nach...")
            act_delete_empty = menu.addAction(f"🗑️ {len(selected_folders)} leere Ordner löschen... [Entf]")
        else:
            act_move_folder = menu.addAction("📂 Ordner verschieben nach...")
            act_delete_empty = menu.addAction("🗑️ Leeren Ordner löschen... [Entf]")
        act_set_root = menu.addAction("📂 Als neuen Einstiegspunkt setzen")
        menu.addSeparator()
        act_merge_selected = None
        if len(selected_folders) > 1:
            act_merge_selected = menu.addAction(f"📦 {len(selected_folders)} ausgewählte Ordner zusammenführen...")
        act_merge_subdirs = menu.addAction("📦 Unterordner hierher zusammenführen...")
        act_merge_to_parent = None
        if folder_p.parent and folder_p.parent != folder_p:
            act_merge_to_parent = menu.addAction("⬆️ In übergeordneten Ordner überführen...")
        menu.addSeparator()
        act_explorer = menu.addAction("📁 Im Datei-Manager öffnen")
        act_refresh_node = menu.addAction("🔄 Diesen Ordner neu einlesen")

        action = menu.exec(self.tree_view.viewport().mapToGlobal(pos))
        if action == act_open:
            self.folder_selected.emit(folder_p)
        elif action == act_new_folder:
            self.create_new_folder(parent_folder=folder_p)
        elif action == act_rename_folder:
            self.rename_folder(source_folder=folder_p)
        elif action == act_move_folder:
            move_targets = selected_folders if len(selected_folders) > 1 else [folder_p]
            self.move_folders(source_folders=move_targets)
        elif action == act_delete_empty:
            del_targets = selected_folders if len(selected_folders) > 1 else [folder_p]
            self.delete_empty_folders(source_folders=del_targets)
        elif action == act_set_root:
            self.set_root_folder(folder_p)
        elif act_merge_selected and action == act_merge_selected:
            common_parent = folder_p.parent if all(p.parent == folder_p.parent for p in selected_folders) else None
            self.merge_requested.emit(selected_folders, common_parent)
        elif action == act_merge_subdirs:
            subdirs = sorted(
                [p for p in folder_p.iterdir() if p.is_dir() and not p.name.startswith(".")],
                key=lambda p: p.name.lower(),
            ) if folder_p.exists() else []
            self.merge_requested.emit(subdirs, folder_p)
        elif act_merge_to_parent and action == act_merge_to_parent:
            self.merge_requested.emit([folder_p], folder_p.parent)
        elif action == act_explorer:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder_p)))
        elif action == act_refresh_node:
            total, raw, jpg = count_folder_images(folder_p)
            row = item.row()
            parent = item.parent() or self.model
            t_item = parent.child(row, 1) if hasattr(parent, 'child') else self.model.item(row, 1)
            r_item = parent.child(row, 2) if hasattr(parent, 'child') else self.model.item(row, 2)
            j_item = parent.child(row, 3) if hasattr(parent, 'child') else self.model.item(row, 3)

            col_tot, col_raw, col_jpg = self._get_item_colors(total, raw, jpg)
            if t_item:
                t_item.setText(str(total) if total > 0 else "0")
                t_item.setForeground(col_tot)
            if r_item:
                r_item.setText(str(raw) if raw > 0 else "0")
                r_item.setForeground(col_raw)
            if j_item:
                j_item.setText(str(jpg) if jpg > 0 else "0")
                j_item.setForeground(col_jpg)
