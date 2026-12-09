"""Main application window uniting all GUI widgets and core business logic."""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QEvent, Qt, QThreadPool, QTimer
from PySide6.QtGui import QIcon, QImage, QKeyEvent, QKeySequence, QPixmap, QResizeEvent, QShortcut
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QScrollArea, QSizePolicy, QSplitter, QStackedWidget, QStatusBar,
    QVBoxLayout, QWidget
)

from core.config import AppConfig
from core.drive_detector import DriveInfo, format_size
from core.history import ImportHistory
from core.importer import ImporterEngine, ImportStats, ScanItem
from core.project import ProjectManager
from core.version import __version__

from .models.scan_model import ScanTableModel
from .models.filter_proxy import ScanFilterProxyModel
from .views.table_view import MediaTableView
from .views.gallery_view import MediaGalleryView
from .views.single_view import MediaSingleView
from .views.tree_view import MediaTreeView
from .views.culling_tab import CullingTabView
from .views.project_tab import ProjectTabView
from .views.transfer_tab import TransferTabView
from .widgets.header_banner import HeaderBanner
from .widgets.collapsible_box import CollapsibleBox
from .widgets.profile_bar import ProfileBarWidget
from .widgets.path_selector import PathSelectorWidget
from .widgets.pattern_editor import PatternEditorWidget
from .widgets.general_settings import GeneralSettingsWidget
from .widgets.action_bar import ActionBarWidget
from .widgets.filter_bar import FilterBarWidget
from .widgets.exif_inspector import ExifInspectorWidget
from .widgets.splash_screen import VitrinaSplashScreen, FotoDownSplashScreen
from .widgets.empty_state import EmptyStateWidget
from .widgets.card_notification import CardNotificationBanner
from .workers.scan_worker import ScanWorker
from .workers.import_worker import ImportWorker
from .workers.thumb_worker import ThumbnailTask, ThumbnailSignals
from .workers.drive_watcher import DriveWatcherThread
from .dialogs.history_dialog import HistoryDialog
from .dialogs.help_dialog import HelpDialog
from .dialogs.quick_preview_dialog import QuickPreviewDialog
from .dialogs.settings_dialog import SettingsDialog
from .styles.theme import theme_manager


class MainWindow(QMainWindow):
    def __init__(self, splash: Optional[VitrinaSplashScreen] = None):
        super().__init__()
        self.setWindowTitle(f"Vitrina v{__version__} - Foto-Importeur & EXIF-Manager")
        self.setMinimumSize(1000, 680)

        self._set_app_icon()

        if splash:
            splash.set_status("Lade Konfiguration & Historie...", 2, 5)

        # Core logic setup
        self._is_loading_config = False
        self.config = AppConfig.load()
        theme_manager.apply_theme(getattr(self.config, "theme", "dark"), config=self.config)
        w = max(1000, getattr(self.config, "window_width", 1280))
        h = max(680, getattr(self.config, "window_height", 850))
        self.resize(w, h)
        self.history = ImportHistory()
        self.engine = ImporterEngine(self.history)
        self.thread_pool = QThreadPool.globalInstance()
        self.thread_pool.setMaxThreadCount(4)

        # Worker references
        self._scan_worker: Optional[ScanWorker] = None
        self._import_worker: Optional[ImportWorker] = None
        self._drive_watcher: Optional[DriveWatcherThread] = None
        self.thumb_signals = ThumbnailSignals(self)

        if splash:
            splash.set_status("Initialisiere Datenmodelle...", 3, 5)

        # Data Models
        self.table_model = ScanTableModel()
        self.proxy_model = ScanFilterProxyModel()
        self.proxy_model.setSourceModel(self.table_model)

        if splash:
            splash.set_status("Erstelle Benutzeroberfläche...", 4, 5)

        self._was_maximized_before_fullscreen = False
        self._splash = splash
        self.project_manager = ProjectManager(self.config)

        self._setup_ui()
        if splash:
            splash.set_status("Verbinde Signale & Tastenkürzel...", 4, 5)
        self._setup_shortcuts()
        self._connect_signals()
        if splash:
            splash.set_status("Lade gespeicherte Einstellungen...", 4, 5)
        self._load_config_to_ui()
        self._init_drive_watcher()
        self._splash = None

        if getattr(self.config, "window_fullscreen", False):
            self.showFullScreen()
        elif getattr(self.config, "window_maximized", False):
            self.showMaximized()

    def _set_app_icon(self):
        from PySide6.QtWidgets import QApplication
        from .styles.icons import load_vitrina_app_icon
        icon = load_vitrina_app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
            app = QApplication.instance()
            if app and app.windowIcon().isNull():
                app.setWindowIcon(icon)

    def _setup_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Header Banner
        self.header_banner = HeaderBanner(config=self.config)
        main_layout.addWidget(self.header_banner)

        # 2. Hotplug Card Notification Banner
        self.card_notification = CardNotificationBanner()
        main_layout.addWidget(self.card_notification)

        # 3. Main Central Workflow Stack (Index 0 = Import, Index 1 = Culling)
        self.main_workflow_stack = QStackedWidget()

        # Page 0: Import Workflow
        self.import_page_widget = QWidget()
        import_page_layout = QVBoxLayout(self.import_page_widget)
        import_page_layout.setContentsMargins(0, 0, 0, 0)
        import_page_layout.setSpacing(0)

        # Main Horizontal Splitter (Sidebar left, Workspace right)
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setChildrenCollapsible(False)

        # Left Sidebar (Fixed Profile Bar at top, Scrollable Settings in middle, Fixed Action Bar at bottom)
        sidebar_container = QWidget()
        self.sidebar_container = sidebar_container
        enforce_min = bool(getattr(self.config, "enforce_sidebar_min_width", True))
        sidebar_container.setMinimumWidth(280 if enforce_min else 60)
        sidebar_container.setMaximumWidth(480)
        sidebar_layout = QVBoxLayout(sidebar_container)
        sidebar_layout.setContentsMargins(10, 8, 6, 8)
        sidebar_layout.setSpacing(6)

        # 1. Top Fixed: Profile / Preset Selection Bar
        self.profile_bar = ProfileBarWidget()
        sidebar_layout.addWidget(self.profile_bar)

        # 2. Middle Scrollable Area: Collapsible Settings Sections
        sidebar_scroll = QScrollArea()
        self.sidebar_scroll = sidebar_scroll
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sidebar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        scroll_content = QWidget()
        self.sidebar_scroll_content = scroll_content
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 4, 0)
        scroll_layout.setSpacing(8)

        # Collapsible Section 1: Paths & Storage
        self.box_paths = CollapsibleBox("1. Quell- und Zielordner", is_expanded=True)
        self.path_selector = PathSelectorWidget()
        self.box_paths.set_content_widget(self.path_selector)
        scroll_layout.addWidget(self.box_paths)

        # Collapsible Section 2: Patterns & Tags
        self.box_patterns = CollapsibleBox("2. Namens- und Ordnerstruktur-Muster", is_expanded=False)
        self.pattern_editor = PatternEditorWidget()
        self.box_patterns.set_content_widget(self.pattern_editor)
        scroll_layout.addWidget(self.box_patterns)

        # Collapsible Section 3: General Settings & Options (eigens ein-/ausklappbar)
        self.box_general = CollapsibleBox("3. Allgemeine Einstellungen & Optionen", is_expanded=False)
        self.general_settings = GeneralSettingsWidget()
        self.box_general.set_content_widget(self.general_settings)
        scroll_layout.addWidget(self.box_general)
        scroll_layout.addStretch()

        sidebar_scroll.setWidget(scroll_content)
        sidebar_scroll.viewport().installEventFilter(self)
        sidebar_layout.addWidget(sidebar_scroll, stretch=1)

        # 3. Bottom Fixed: Action Buttons, Capacity Info & Progress (always reachable!)
        self.action_bar = ActionBarWidget()
        sidebar_layout.addWidget(self.action_bar)

        self.main_splitter.addWidget(sidebar_container)

        # Right Section: Media Workspace (Filters + Views + EXIF Side Inspector)
        workspace_container = QWidget()
        workspace_layout = QVBoxLayout(workspace_container)
        workspace_layout.setContentsMargins(8, 10, 12, 8)
        workspace_layout.setSpacing(8)

        # Filter Bar (with Zoom Slider for Gallery & EXIF Inspector Toggle)
        self.filter_bar = FilterBarWidget()
        workspace_layout.addWidget(self.filter_bar, 0)

        # Workspace horizontal splitter: Left Views Stack, Right EXIF Inspector Panel
        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.workspace_splitter.setChildrenCollapsible(False)
        self.workspace_splitter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # View Stack (Empty State vs Table vs Gallery vs Destination Tree)
        self.view_stack = QStackedWidget()

        # View 0: Empty State
        self.empty_state = EmptyStateWidget()
        self.view_stack.addWidget(self.empty_state)

        # View 1: Table View
        self.table_view = MediaTableView()
        self.table_view.setModel(self.proxy_model)
        self.table_view.setup_column_widths()
        self.view_stack.addWidget(self.table_view)

        # View 2: Gallery View
        self.gallery_view = MediaGalleryView()
        self.gallery_view.setModel(self.proxy_model)
        self.view_stack.addWidget(self.gallery_view)

        # View 3: Single Item View
        self.single_view = MediaSingleView(config=self.config)
        self.view_stack.addWidget(self.single_view)

        # View 4: Target Directory Simulation Tree View
        self.target_tree_view = MediaTreeView()
        self.view_stack.addWidget(self.target_tree_view)

        self.workspace_splitter.addWidget(self.view_stack)

        # EXIF Metadata & Histogram Inspector side panel (hidden by default)
        self.exif_inspector = ExifInspectorWidget()
        self.exif_inspector.setVisible(False)
        self.workspace_splitter.addWidget(self.exif_inspector)
        self.workspace_splitter.setStretchFactor(0, 1)
        self.workspace_splitter.setStretchFactor(1, 0)

        workspace_layout.addWidget(self.workspace_splitter, 1)
        self.main_splitter.addWidget(workspace_container)

        # Splitter sizing: Left sidebar ~320-380px, Right workspace gets rest
        saved_sizes = getattr(self.config, "import_main_splitter_sizes", None)
        if saved_sizes and len(saved_sizes) == 2 and not any(s == 0 for s in saved_sizes):
            self.main_splitter.setSizes(saved_sizes)
        else:
            cur_w = max(1000, getattr(self.config, "window_width", 1280))
            sb_w = 300 if cur_w < 1180 else 360
            self.main_splitter.setSizes([sb_w, max(600, cur_w - sb_w)])
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)

        import_page_layout.addWidget(self.main_splitter)
        self.main_workflow_stack.addWidget(self.import_page_widget)

        # Page 1: Culling & Review Workflow (Tab 2)
        if getattr(self, "_splash", None):
            self._splash.set_status("Lade Sichten & Sortieren...", 4, 5)
        self.culling_tab_view = CullingTabView(self.config, project_manager=self.project_manager)
        self.main_workflow_stack.addWidget(self.culling_tab_view)

        # Page 2: Transfer & Archive Workflow (Tab 3)
        if getattr(self, "_splash", None):
            self._splash.set_status("Lade Sichern & Archivieren...", 4, 5)
        self.transfer_tab_view = TransferTabView(self.config)
        self.main_workflow_stack.addWidget(self.transfer_tab_view)

        # Page 3: Project Collection Workflow (Tab 4)
        if getattr(self, "_splash", None):
            self._splash.set_status("Lade Projekt-Ansicht...", 4, 5)
        self.project_tab_view = ProjectTabView(self.config, project_manager=self.project_manager)
        self.main_workflow_stack.addWidget(self.project_tab_view)

        main_layout.addWidget(self.main_workflow_stack, stretch=1)

        # 4. Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.lbl_status_stats = QLabel("Bereit. Wählen Sie ein Quelllaufwerk und klicken Sie auf 'Scannen'.")
        self.status_bar.addWidget(self.lbl_status_stats, 1)
        QTimer.singleShot(0, self._apply_sidebar_min_width_policies)

    def _setup_shortcuts(self):
        """Initializes global keyboard shortcuts for the main window."""
        self._fullscreen_shortcut = QShortcut(QKeySequence(Qt.Key.Key_F11), self)
        self._fullscreen_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._fullscreen_shortcut.activated.connect(self.toggle_fullscreen)

    def _connect_signals(self):
        # Header signals
        self.header_banner.drive_selected.connect(self._on_header_drive_selected)
        self.header_banner.drive_ejected.connect(self._on_drive_ejected)
        self.header_banner.tab_changed.connect(self._on_main_tab_changed)
        self.header_banner.open_history.connect(self._open_history_dialog)
        self.header_banner.open_help.connect(self._open_help_dialog)
        self.header_banner.open_settings.connect(self._open_settings_dialog)
        self.header_banner.single_view_config_changed.connect(self._on_single_view_config_changed)
        self.header_banner.toggle_fullscreen_requested.connect(self.toggle_fullscreen)

        # Notification banner signals
        self.card_notification.scan_requested.connect(self._on_card_scan_requested)

        # Empty state scan button
        self.empty_state.scan_requested.connect(self._start_scan)

        # Profile selection & management
        self.profile_bar.profile_selected.connect(self._on_profile_selected)
        self.profile_bar.profile_saved.connect(self._on_profile_saved)
        self.profile_bar.profile_created.connect(self._on_profile_created)
        self.profile_bar.profile_deleted.connect(self._on_profile_deleted)

        # Path, Pattern & General Settings changes
        self.path_selector.changed.connect(self._on_settings_changed)
        self.pattern_editor.changed.connect(self._on_settings_changed)
        self.pattern_editor.save_as_default_requested.connect(self._on_save_patterns_as_default)
        self.general_settings.changed.connect(self._on_settings_changed)
        self.general_settings.open_settings_requested.connect(lambda: self._open_settings_dialog(2))

        # Collapsible boxes persistence
        self.box_paths.toggled.connect(lambda exp: self._save_box_state("import_sidebar_paths_expanded", exp))
        self.box_patterns.toggled.connect(lambda exp: self._save_box_state("import_sidebar_patterns_expanded", exp))
        self.box_general.toggled.connect(lambda exp: self._save_box_state("import_sidebar_general_expanded", exp))

        # Actions
        self.action_bar.scan_clicked.connect(self._start_scan)
        self.action_bar.import_clicked.connect(self._start_import)
        self.action_bar.cancel_clicked.connect(self._cancel_task)

        # Filters & View modes
        self.filter_bar.view_mode_changed.connect(self._on_view_mode_changed)
        self.filter_bar.status_filter_changed.connect(self.proxy_model.set_status_filter)
        self.filter_bar.type_filter_changed.connect(self.proxy_model.set_type_filter)
        self.filter_bar.search_changed.connect(self.proxy_model.set_search_term)
        self.filter_bar.thumbnail_size_changed.connect(self._on_gallery_thumbnail_size_changed)
        self.filter_bar.toggle_exif_panel.connect(self._toggle_exif_inspector)
        self.exif_inspector.close_requested.connect(lambda: self.filter_bar.btn_toggle_exif.setChecked(False))

        # Quick Preview requests (Space or Double click)
        self.table_view.open_preview_requested.connect(self._open_quick_preview)
        self.gallery_view.open_preview_requested.connect(self._open_quick_preview)
        self.single_view.open_quick_preview_requested.connect(self._open_quick_preview)
        self.target_tree_view.open_preview_requested.connect(self._open_quick_preview)

        # Item focus / selection -> EXIF inspector
        self.table_view.clicked.connect(self._on_item_focused)
        self.gallery_view.clicked.connect(self._on_item_focused)
        self.single_view.item_focused.connect(self._on_item_focused)
        self.target_tree_view.item_selected.connect(self._on_item_focused)

        # Selection shortcuts
        self.filter_bar.select_all_clicked.connect(self.table_model.select_all)
        self.filter_bar.deselect_all_clicked.connect(self.table_model.deselect_all)
        self.filter_bar.select_new_clicked.connect(self.table_model.select_only_new)

        # Model changes update stats
        self.table_model.selection_changed.connect(self._update_stats_bar)
        self.table_view.selection_toggled.connect(self._update_stats_bar)
        self.gallery_view.selection_toggled.connect(self._update_stats_bar)
        self.single_view.selection_toggled.connect(self._on_single_view_selection_toggled)

        # Thumbnail ready signal from persistent thread-safe dispatcher
        self.thumb_signals.thumbnail_ready.connect(self._on_thumbnail_ready)

    def _init_drive_watcher(self):
        is_headless = os.environ.get("VITRINA_HEADLESS_TEST") or os.environ.get("FOTODOWN_HEADLESS_TEST")
        if self.config.auto_detect_drives and not self._drive_watcher and not is_headless:
            self._drive_watcher = DriveWatcherThread(interval_sec=2.0, parent=self)
            self._drive_watcher.drive_inserted.connect(self._on_drive_inserted)
            self._drive_watcher.drive_removed.connect(self._on_drive_removed)
            self._drive_watcher.drives_updated.connect(self.header_banner.set_drives)
            self._drive_watcher.start()

    def _on_drive_inserted(self, drive: DriveInfo):
        target_path = str(drive.dcim_path or drive.path)
        self.path_selector.edit_source.setText(target_path)
        if self.config.auto_scan_on_insert:
            self._start_scan()
        else:
            self.card_notification.show_card(drive)

    def _on_main_tab_changed(self, tab_idx: int):
        self.main_workflow_stack.setCurrentIndex(tab_idx)
        if not getattr(self, "_is_loading_config", False):
            self.config.active_tab = tab_idx
            try:
                self.config.save()
            except Exception:
                pass
        if tab_idx == 1:
            # Switching to Culling tab: if no folder loaded yet, load target_dir or last folder
            if not self.culling_tab_view.current_folder:
                target_to_load = None
                if self.config.culling_last_folder and Path(self.config.culling_last_folder).exists():
                    target_to_load = Path(self.config.culling_last_folder)
                elif self.config.culling_root_folder and Path(self.config.culling_root_folder).exists():
                    target_to_load = Path(self.config.culling_root_folder)
                elif self.config.target_dir and Path(self.config.target_dir).exists():
                    target_to_load = Path(self.config.target_dir)

                if target_to_load and target_to_load.exists():
                    self.culling_tab_view.load_folder(target_to_load)
            self.culling_tab_view.setFocus()
            self.status_bar.showMessage("Sichten & Sortieren aktiv: Tasten [1-5] Sterne, [P] Behalten, [X] Ablehnen, [J/R] RAW/JPG.", 5000)
        elif tab_idx == 2:
            self.transfer_tab_view.refresh_defaults()
            self.status_bar.showMessage("Sichern & Archivieren aktiv: Bilder zum NAS / Speicher übertragen oder archivieren.", 5000)
        elif tab_idx == 3:
            self.project_tab_view.refresh()
            self.status_bar.showMessage("Projekt-Ansicht aktiv: Markierte Bilder in temporären Ordner kopieren oder Projekt schließen.", 5000)
        else:
            self.status_bar.showMessage("Import-Arbeitsbereich aktiv.", 3000)

    def open_transfer_tab(self, source_path: Optional[Path] = None, dest_path: Optional[Path] = None):
        """Switches to Transfer tab and optionally loads source and dest folders."""
        self.header_banner.switch_tab(2)
        if source_path and source_path.exists():
            self.transfer_tab_view.pane_source.load_folder(source_path)
        if dest_path and dest_path.exists():
            self.transfer_tab_view.pane_dest.load_folder(dest_path)

    def open_culling_tab(self, folder_path: Optional[Path] = None):
        """Switches to Culling tab and loads the given folder."""
        self.header_banner.switch_tab(1)
        if folder_path and folder_path.exists():
            self.culling_tab_view.load_folder(folder_path)

    def clear_preview(self):
        """Clears all previewed items, thumbnails, EXIF details, and resets view stack to empty state."""
        self.table_model.set_items([])
        self.target_tree_view.set_items([], "")
        self.gallery_view.delegate.pixmap_cache.clear()
        self.gallery_view.viewport().update()
        self.single_view.set_items([])
        self.exif_inspector.inspect_item(None)
        self.card_notification.hide_card()
        self._update_stats_bar()
        self._update_view_selection()
        self.action_bar.lbl_status.setText("Laufwerk ausgeworfen. Keine Fotos geladen.")

    def _on_drive_ejected(self, drive_path: str = ""):
        self.clear_preview()
        current_src = self.path_selector.edit_source.text()
        if not drive_path or drive_path in current_src or current_src.startswith(drive_path):
            self.path_selector.edit_source.clear()
            self.path_selector.source_storage_bar.set_path("")
        self.status_bar.showMessage("Laufwerk sicher ausgeworfen. Vorschau geleert.", 4000)

    def _on_drive_removed(self, drive: DriveInfo):
        if self.card_notification.current_drive_path == str(drive.path):
            self.card_notification.hide_card()
        current_src = self.path_selector.edit_source.text()
        drive_path_str = str(drive.path)
        if drive_path_str in current_src or current_src.startswith(drive_path_str):
            self.clear_preview()
            self.path_selector.edit_source.clear()
            self.path_selector.source_storage_bar.set_path("")
        self.status_bar.showMessage(f"Laufwerk '{drive.letter}' wurde entfernt.", 4000)

    def _on_card_scan_requested(self, path: str):
        self.path_selector.edit_source.setText(path)
        self._start_scan()

    def _on_profile_selected(self, name: str):
        if getattr(self, "_is_loading_config", False):
            return
        if self.config.apply_profile(name):
            self._load_config_to_ui()
            self.config.save()
            self._update_stats_bar()

    def _on_profile_saved(self, name: str):
        self.path_selector.sync_to_config(self.config)
        self.pattern_editor.sync_to_config(self.config)
        self.general_settings.sync_to_config(self.config)
        self.config.save_current_as_profile(name)
        self.config.save()

    def _on_profile_created(self, name: str):
        self.path_selector.sync_to_config(self.config)
        self.pattern_editor.sync_to_config(self.config)
        self.general_settings.sync_to_config(self.config)
        self.config.save_current_as_profile(name)
        self.config.save()
        self.profile_bar.load_profiles(self.config)

    def _on_profile_deleted(self, name: str):
        if self.config.delete_profile(name):
            self.config.save()
            self._load_config_to_ui()
            self._update_stats_bar()

    def _open_quick_preview(self, target):
        items = self.table_model.get_items()
        if not items:
            return

        target_item: Optional[ScanItem] = None
        if isinstance(target, ScanItem):
            target_item = target
        elif hasattr(target, "data") and hasattr(target, "isValid"):
            if not target.isValid():
                return
            target_item = target.data(Qt.ItemDataRole.UserRole)

        start_idx = 0
        if target_item and target_item in items:
            start_idx = items.index(target_item)

        dlg = QuickPreviewDialog(items, start_index=start_idx, parent=self, config=self.config, fullscreen=True)
        dlg.selection_changed.connect(self._on_preview_selection_changed)
        dlg.exec()

    def _on_preview_selection_changed(self):
        self.table_model.layoutChanged.emit()
        self._update_stats_bar()

    def _on_header_drive_selected(self, path: str):
        self.path_selector.edit_source.setText(path)
        self.path_selector.source_storage_bar.set_path(path)

    def _load_config_to_ui(self):
        self._is_loading_config = True
        try:
            self.profile_bar.load_profiles(self.config)
            self.path_selector.load_config(self.config)
            self.pattern_editor.load_config(self.config)
            self.general_settings.load_config(self.config)
            self.pattern_editor.update_preview(self.config.type_folder_organization)

            # Sidebar collapsible boxes state
            self.box_paths.set_expanded(getattr(self.config, "import_sidebar_paths_expanded", True))
            self.box_patterns.set_expanded(getattr(self.config, "import_sidebar_patterns_expanded", False))
            self.box_general.set_expanded(getattr(self.config, "import_sidebar_general_expanded", False))

            # Splitters
            saved_main = getattr(self.config, "import_main_splitter_sizes", None)
            if saved_main and len(saved_main) == 2 and not any(s == 0 for s in saved_main):
                self.main_splitter.setSizes(saved_main)
            saved_ws = getattr(self.config, "import_workspace_splitter_sizes", None)
            if saved_ws and len(saved_ws) == 2 and not any(s == 0 for s in saved_ws):
                self.workspace_splitter.setSizes(saved_ws)

            # View mode & EXIF inspector & gallery zoom
            self.filter_bar.set_view_mode(getattr(self.config, "import_view_mode", "table"))
            saved_zoom = getattr(self.config, "import_gallery_thumb_size", 180)
            self.filter_bar.slider_zoom.setValue(saved_zoom)
            self.gallery_view.set_thumbnail_size(saved_zoom)
            show_exif = getattr(self.config, "import_show_exif_inspector", False)
            self.filter_bar.btn_toggle_exif.setChecked(show_exif)
            self.exif_inspector.setVisible(show_exif)

            # Restore active workflow tab (0: Import, 1: Culling, 2: Transfer)
            saved_tab = getattr(self.config, "active_tab", 0)
            if saved_tab in (1, 2):
                self.header_banner.switch_tab(saved_tab)
        finally:
            self._is_loading_config = False

    def _on_settings_changed(self):
        if getattr(self, "_is_loading_config", False):
            return
        self.path_selector.sync_to_config(self.config)
        self.pattern_editor.sync_to_config(self.config)
        self.general_settings.sync_to_config(self.config)
        if self.config.active_profile in self.config.profiles:
            self.config.save_current_as_profile(self.config.active_profile)
        self.pattern_editor.update_preview(self.config.type_folder_organization)
        self.config.save()
        self._update_stats_bar()

        # Keep destination tree view in sync
        if hasattr(self, "table_model") and self.table_model.get_items():
            self.target_tree_view.set_items(self.table_model.get_items(), self.config.target_dir)

        # Update drive watcher running state
        if self.config.auto_detect_drives:
            if not self._drive_watcher or not self._drive_watcher.isRunning():
                self._init_drive_watcher()
        else:
            if self._drive_watcher and self._drive_watcher.isRunning():
                self._drive_watcher.stop()
                self._drive_watcher = None

    def _on_save_patterns_as_default(self):
        """Persists the current filename and folder patterns as the user's default preset."""
        self.pattern_editor.sync_to_config(self.config)
        self.config.default_file_pattern = self.config.file_pattern
        self.config.default_folder_pattern = self.config.folder_pattern
        self.config.rename_file_pattern = self.config.file_pattern
        if "Standard" in self.config.profiles:
            self.config.profiles["Standard"]["file_pattern"] = self.config.file_pattern
            self.config.profiles["Standard"]["folder_pattern"] = self.config.folder_pattern
        self.config.save()
        if hasattr(self, "status_bar") and self.status_bar:
            self.status_bar.showMessage("Dateinamen- und Ordnerstruktur-Muster als Standard gespeichert.", 4000)

    def _update_view_selection(self):
        items = self.table_model.get_items()
        if not items:
            self.view_stack.setCurrentWidget(self.empty_state)
            return

        mode = self.filter_bar.combo_view.currentData()
        if mode == "gallery":
            self.view_stack.setCurrentWidget(self.gallery_view)
            self._queue_thumbnails_for_visible()
        elif mode == "single":
            self.view_stack.setCurrentWidget(self.single_view)
            self.single_view.set_items(items, self.exif_inspector._current_item)
            self.single_view.setFocus()
        elif mode == "tree":
            self.view_stack.setCurrentWidget(self.target_tree_view)
        else:
            self.view_stack.setCurrentWidget(self.table_view)

    def _save_box_state(self, key: str, exp: bool):
        if getattr(self, "_is_loading_config", False):
            return
        setattr(self.config, key, exp)
        try:
            self.config.save()
        except Exception:
            pass

    def _on_gallery_thumbnail_size_changed(self, size: int):
        self.gallery_view.set_thumbnail_size(size)
        if getattr(self, "_is_loading_config", False):
            return
        self.config.import_gallery_thumb_size = size
        try:
            self.config.save()
        except Exception:
            pass

    def _on_view_mode_changed(self, mode: str):
        if not getattr(self, "_is_loading_config", False):
            self.config.import_view_mode = mode
            try:
                self.config.save()
            except Exception:
                pass
        self._update_view_selection()

    def _toggle_exif_inspector(self, show: bool):
        self.exif_inspector.setVisible(show)
        if not getattr(self, "_is_loading_config", False):
            self.config.import_show_exif_inspector = show
            try:
                self.config.save()
            except Exception:
                pass
        if show and not self.exif_inspector._current_item:
            items = self.table_model.get_items()
            if items:
                self.exif_inspector.inspect_item(items[0])

    def _on_single_view_selection_toggled(self):
        self.table_model.layoutChanged.emit()
        self._update_stats_bar()

    def _on_item_focused(self, index_or_item):
        target_item: Optional[ScanItem] = None
        if isinstance(index_or_item, ScanItem):
            target_item = index_or_item
        elif hasattr(index_or_item, "data"):
            target_item = index_or_item.data(Qt.ItemDataRole.UserRole)
        if target_item:
            self.exif_inspector.inspect_item(target_item)
            if hasattr(self, "single_view") and self.single_view.get_current_item() != target_item:
                self.single_view.set_current_item(target_item)

    def _update_stats_bar(self):
        items = self.table_model.get_items()
        total = len(items)
        selected = sum(1 for it in items if it.selected)
        new_cnt = sum(1 for it in items if it.status == "Neu")
        dup_cnt = sum(1 for it in items if it.is_duplicate)
        total_bytes = sum(it.total_size for it in items if it.selected)

        # Check target capacity
        has_space, warning_msg = self.path_selector.check_capacity(total_bytes)

        # Update action bar button and message
        self.action_bar.update_selection_stats(
            selected,
            total_bytes,
            has_capacity=has_space,
            warning_msg=warning_msg,
        )

        total_str = format_size(total_bytes)
        self.lbl_status_stats.setText(
            f"Gefunden: {total} | Ausgewählt: {selected} ({total_str}) | Neu: {new_cnt} | Bereits importiert: {dup_cnt}"
        )

    def _start_scan(self):
        self._on_settings_changed()
        source_dir = Path(self.config.source_dir)
        if not self.config.source_dir or not source_dir.exists():
            QMessageBox.warning(
                self, "Ungültiger Quellordner",
                f"Der Quellordner '{self.config.source_dir}' existiert nicht."
            )
            return

        self.action_bar.set_busy(True, "Scannen")
        self.gallery_view.delegate.pixmap_cache.clear()
        self.action_bar.lbl_status.setText("Durchsuche Quellverzeichnis...")

        self._scan_worker = ScanWorker(self.engine, source_dir, self.config)
        self._scan_worker.progress.connect(self._on_worker_progress)
        self._scan_worker.scan_finished.connect(self._on_scan_finished)
        self._scan_worker.error.connect(self._on_worker_error)
        self._scan_worker.start()

    def _on_worker_progress(self, cur: int, total: int, msg: str):
        pct = (cur / total * 100) if total > 0 else 0
        self.action_bar.update_progress(pct, msg)

    def _on_scan_finished(self, items: List[ScanItem]):
        self.action_bar.set_busy(False)
        self.table_model.set_items(items)
        self.target_tree_view.set_items(items, self.config.target_dir)
        self.single_view.set_items(items, items[0] if items else None)
        self._update_stats_bar()
        self._update_view_selection()

        if items:
            self.exif_inspector.inspect_item(items[0])

        new_count = sum(1 for it in items if it.status == "Neu")
        self.action_bar.lbl_status.setText(
            f"Scan abgeschlossen: {len(items)} Einheiten gefunden ({new_count} neu)."
        )

        if self.filter_bar.combo_view.currentData() == "gallery":
            self._queue_thumbnails_for_visible()

    def _queue_thumbnails_for_visible(self):
        items = self.table_model.get_items()
        for item in items:
            path_str = str(item.source_path)
            if path_str not in self.gallery_view.delegate.pixmap_cache:
                thumb_source = item.companion_path if (item.is_pair and item.companion_path and item.companion_path.exists()) else item.source_path
                task = ThumbnailTask(
                    path=thumb_source,
                    key_path=path_str,
                    signals=self.thumb_signals,
                    max_size=(320, 320)
                )
                self.thread_pool.start(task)

    def _on_thumbnail_ready(self, path_str: str, qimage: QImage):
        if not qimage.isNull():
            pixmap = QPixmap.fromImage(qimage)
            self.gallery_view.delegate.set_pixmap(path_str, pixmap)
            self.gallery_view.viewport().update()

    def _start_import(self):
        self._on_settings_changed()
        target_dir = Path(self.config.target_dir)
        if not self.config.target_dir or not target_dir.exists():
            QMessageBox.warning(
                self, "Ungültiger Zielordner",
                f"Der Zielordner '{self.config.target_dir}' existiert nicht."
            )
            return

        selected_items = [it for it in self.table_model.get_items() if it.selected]
        if not selected_items:
            QMessageBox.information(self, "Keine Auswahl", "Es wurden keine Dateien zum Importieren ausgewählt.")
            return

        total_bytes = sum(it.total_size for it in selected_items)
        has_space, warning_msg = self.path_selector.check_capacity(total_bytes)
        if not has_space:
            QMessageBox.critical(self, "Speicherplatz unzureichend", warning_msg)
            return

        self.action_bar.set_busy(True, "Importieren")
        self._import_worker = ImportWorker(self.engine, selected_items, self.config)
        self._import_worker.progress.connect(self._on_worker_progress)
        self._import_worker.import_finished.connect(self._on_import_finished)
        self._import_worker.error.connect(self._on_worker_error)
        self._import_worker.start()

    def _on_import_finished(self, stats: ImportStats):
        self.action_bar.set_busy(False)
        mb = stats.bytes_copied / (1024 * 1024)
        msg_lines = [
            "Import abgeschlossen!\n",
            f"✓ {stats.copied_success} Einheiten kopiert ({mb:.1f} MB)"
        ]
        if stats.paired_count > 0:
            msg_lines.append(f"🔗 {stats.paired_count} RAW+JPG Paare synchronisiert")
        if stats.sidecars_copied > 0:
            msg_lines.append(f"📄 {stats.sidecars_copied} XMP-Sidecars übertragen")
        if stats.backup_success > 0:
            msg_lines.append(f"🛡️ {stats.backup_success} Einheiten auf 2. Backup gesichert")
        msg_lines.append(f"⚠️ {stats.duplicates_skipped} Duplikate übersprungen")
        if stats.failed > 0:
            msg_lines.append(f"✕ {stats.failed} Fehler")

        box = QMessageBox(self)
        box.setWindowTitle("Import abgeschlossen")
        box.setText("\n".join(msg_lines))
        btn_cull = box.addButton("👁️ Jetzt sichten & bewerten ➔", QMessageBox.ButtonRole.ActionRole)
        btn_ok = box.addButton("OK", QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(btn_cull)
        box.exec()

        self.action_bar.lbl_status.setText(f"Fertig: {stats.copied_success} Einheiten erfolgreich kopiert ({mb:.1f} MB).")
        self._start_scan()

        target_p = stats.primary_destination_folder or Path(self.config.target_dir)
        self._sync_culling_to_imported_folder(target_p)

        if box.clickedButton() == btn_cull:
            self.header_banner.switch_tab(1)

    def _sync_culling_to_imported_folder(self, folder_path: Path):
        """Sets the Culling tab (Sichten & Sortieren) to the newly imported folder."""
        if not folder_path or not folder_path.exists():
            return
        tree = getattr(self.culling_tab_view, "dir_tree", None)
        if tree is not None:
            root_path = getattr(tree, "root_path", None)
            try:
                in_tree = bool(root_path and folder_path.resolve().is_relative_to(root_path.resolve()))
            except Exception:
                in_tree = False
            if in_tree:
                tree.refresh()
            else:
                cfg_target = Path(self.config.target_dir)
                try:
                    under_target = cfg_target.exists() and folder_path.resolve().is_relative_to(cfg_target.resolve())
                except Exception:
                    under_target = False
                tree.set_root_folder(cfg_target if under_target else folder_path)
        self.culling_tab_view.load_folder(folder_path)

    def _on_worker_error(self, err_msg: str):
        self.action_bar.set_busy(False)
        QMessageBox.critical(self, "Fehler", f"Ein Fehler ist aufgetreten:\n{err_msg}")
        self.action_bar.lbl_status.setText("Vorgang mit Fehler abgebrochen.")

    def _cancel_task(self):
        if self._scan_worker and self._scan_worker.isRunning():
            self._scan_worker.cancel()
        if self._import_worker and self._import_worker.isRunning():
            self._import_worker.cancel()
        self.action_bar.set_busy(False)
        self.action_bar.lbl_status.setText("Vorgang abgebrochen.")

    def _open_history_dialog(self):
        dlg = HistoryDialog(self.history, self)
        dlg.exec()

    def _open_help_dialog(self):
        dlg = HelpDialog(self)
        dlg.exec()

    def _open_settings_dialog(self, tab_idx: int = 0):
        dlg = SettingsDialog(self.config, parent=self, initial_tab=tab_idx)
        dlg.settings_saved.connect(self._on_settings_dialog_saved)
        dlg.exec()

    def _apply_sidebar_min_width_policies(self):
        """Enforces or relaxes minimum sidebar widths across all tabs based on config."""
        enforce = bool(getattr(self.config, "enforce_sidebar_min_width", True))
        if hasattr(self, "sidebar_container") and self.sidebar_container:
            if enforce:
                action_w = self.action_bar.minimumSizeHint().width() if hasattr(self, "action_bar") else 0
                profile_w = self.profile_bar.minimumSizeHint().width() if hasattr(self, "profile_bar") else 0
                path_w = (self.path_selector.minimumSizeHint().width() + 32) if hasattr(self, "path_selector") else 0
                sb_w = (self.sidebar_scroll.verticalScrollBar().sizeHint().width() or 14) if hasattr(self, "sidebar_scroll") else 14
                min_w = max(280, action_w + 20, profile_w + 20, path_w + sb_w + 20)
                self.sidebar_container.setMinimumWidth(min_w)
                self.sidebar_container.setMaximumWidth(max(480, min_w + 120))
            else:
                self.sidebar_container.setMinimumWidth(60)
                self.sidebar_container.setMaximumWidth(480)
        if hasattr(self, "culling_tab_view") and self.culling_tab_view:
            self.culling_tab_view._sync_sidebar_min_width()
        if hasattr(self, "transfer_tab_view") and self.transfer_tab_view:
            self.transfer_tab_view.apply_min_width_policy()

    def _on_settings_dialog_saved(self):
        self.header_banner.update_from_config(self.config)
        self.general_settings.load_config(self.config)
        self.single_view.apply_config(self.config)
        self.culling_tab_view.apply_config()
        if hasattr(self, "transfer_tab_view") and self.transfer_tab_view:
            self.transfer_tab_view.apply_config()
        self._apply_sidebar_min_width_policies()
        try:
            self.config.save()
        except Exception:
            pass

    def _on_single_view_config_changed(self):
        self.single_view.apply_config(self.config)
        self.culling_tab_view.apply_config()
        if hasattr(self, "transfer_tab_view") and self.transfer_tab_view:
            self.transfer_tab_view.apply_config()
        self._apply_sidebar_min_width_policies()

    def toggle_fullscreen(self):
        """Toggles between fullscreen and normal/maximized window mode."""
        if self.isFullScreen():
            if getattr(self, "_was_maximized_before_fullscreen", False):
                self.showMaximized()
            else:
                self.showNormal()
            self.status_bar.showMessage("Vollbildmodus beendet.", 2000)
        else:
            self._was_maximized_before_fullscreen = self.isMaximized()
            self.showFullScreen()
            self.status_bar.showMessage("Vollbildmodus aktiviert (F11 zum Beenden).", 3000)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_F11:
            self.toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        if hasattr(self, "sidebar_scroll") and obj is self.sidebar_scroll.viewport():
            if event.type() == QEvent.Type.Resize and hasattr(self, "sidebar_scroll_content"):
                vp_w = self.sidebar_scroll.viewport().width()
                if vp_w > 0:
                    self.sidebar_scroll_content.setMaximumWidth(vp_w)
        return super().eventFilter(obj, event)

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        w = event.size().width()
        is_compact = w < 1280
        if hasattr(self, "header_banner") and self.header_banner:
            self.header_banner.set_compact_mode(is_compact)
        if hasattr(self, "transfer_tab_view") and self.transfer_tab_view:
            self.transfer_tab_view.set_compact_mode(is_compact)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_native_icon_applied", False):
            self._native_icon_applied = True
            self._apply_native_taskbar_icon()

    def _apply_native_taskbar_icon(self):
        """Applies native Win32 WM_SETICON handles from icon.ico so Windows taskbar shows the icon."""
        import sys
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            from .styles.icons import get_assets_dir

            assets_dir = get_assets_dir()
            ico_path = assets_dir / "vitrina.ico"
            if not ico_path.exists():
                ico_path = assets_dir / "icon.ico"
            if not ico_path.exists():
                return

            hwnd = int(self.winId())
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            LR_DEFAULTSIZE = 0x0040
            WM_SETICON = 0x0080
            GCLP_HICON = -14
            GCLP_HICONSM = -34

            user32.LoadImageW.argtypes = [
                wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                ctypes.c_int, ctypes.c_int, wintypes.UINT,
            ]
            user32.LoadImageW.restype = wintypes.HANDLE

            user32.SendMessageW.argtypes = [
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            ]
            user32.SendMessageW.restype = wintypes.LPARAM

            hicon_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 48, 48, LR_LOADFROMFILE)
            if not hicon_big:
                hicon_big = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            hicon_small = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 16, 16, LR_LOADFROMFILE)

            if hicon_big:
                user32.SendMessageW(hwnd, WM_SETICON, 1, hicon_big)
                if hasattr(user32, "SetClassLongPtrW"):
                    user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
                    user32.SetClassLongPtrW.restype = ctypes.c_void_p
                    user32.SetClassLongPtrW(hwnd, GCLP_HICON, hicon_big)
            if hicon_small:
                user32.SendMessageW(hwnd, WM_SETICON, 0, hicon_small)
                if hasattr(user32, "SetClassLongPtrW"):
                    user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
                    user32.SetClassLongPtrW.restype = ctypes.c_void_p
                    user32.SetClassLongPtrW(hwnd, GCLP_HICONSM, hicon_small)
        except Exception:
            pass

    def closeEvent(self, event):
        self._cancel_task()
        if self._drive_watcher and self._drive_watcher.isRunning():
            self._drive_watcher.stop()
            self._drive_watcher.wait(1000)

        # Persist window geometry
        self.config.window_fullscreen = self.isFullScreen()
        self.config.window_maximized = self.isMaximized()
        if not self.isMaximized() and not self.isFullScreen():
            self.config.window_width = self.width()
            self.config.window_height = self.height()

        # Persist splitters
        if hasattr(self, "main_splitter") and self.main_splitter:
            sizes = self.main_splitter.sizes()
            if len(sizes) == 2 and not any(s == 0 for s in sizes):
                self.config.import_main_splitter_sizes = sizes
        if hasattr(self, "workspace_splitter") and self.workspace_splitter:
            sizes = self.workspace_splitter.sizes()
            if len(sizes) == 2 and not any(s == 0 for s in sizes):
                self.config.import_workspace_splitter_sizes = sizes

        # Persist tabs state
        if hasattr(self, "culling_tab_view") and self.culling_tab_view:
            self.culling_tab_view.save_state()
        if hasattr(self, "transfer_tab_view") and self.transfer_tab_view:
            self.transfer_tab_view.save_state()

        self._on_settings_changed()
        try:
            self.config.save()
        except Exception:
            pass
        event.accept()
