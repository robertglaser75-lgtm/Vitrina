"""Filter tab and criteria engine for Tab 2: Sichten & Sortieren.

Allows filtering displayed photos by:
- RAW or JPEG file types (RAW, JPEG, RAW+JPEG pairs, standalone RAW/JPEG)
- Rating (Stars 1-5, unrated)
- Status / Tags (Picked [P], Rejected [X], Not Rejected)
- Color Labels
- Camera Make / Model (dynamically populated from current folder)
- Extended EXIF attributes (Lens, ISO, search query)
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget
)

from core.config import AppConfig, COLOR_CATEGORIES, matches_color_filter, matches_rating_mode
from gui_qt.models.culling_model import CullingItem
from gui_qt.styles.icons import (
    get_collapse_panel_icon, get_color_circle_icon, get_edit_status_icon,
    get_filter_icon, get_no_color_circle_icon, get_no_star_icon, get_refresh_icon, get_search_icon, get_star_icon
)


@dataclass
class CullingFilterCriteria:
    file_type: str = "ALL"         # "ALL", "RAW_ANY", "JPEG_ANY", "PAIR_ONLY", "RAW_ONLY", "JPEG_ONLY"
    rating_mode: str = "ALL"       # "ALL", "MIN_1".."MIN_4", "EXACT_1".."EXACT_5", "UNRATED"
    status: str = "ALL"            # "ALL", "PICKED", "REJECTED", "NOT_REJECTED", "UNMARKED"
    color_label: str = "ALL"       # "ALL", "ANY", "Red", "Yellow", "Green", "Blue", "Purple", "NONE"
    workflow_status: str = "ALL"   # "ALL", "UNCHECKED", "SOOC_OK", "TO_EDIT", "IN_PROGRESS", "EDITED"
    edit_export: str = "ALL"       # "ALL", "DARKTABLE_YES", "DARKTABLE_NO", "FAMILY_YES", "FAMILY_NO"
    camera: str = "ALL"            # "ALL" or specific camera string
    lens: str = "ALL"              # "ALL" or specific lens string
    capture_date: str = "ALL"      # "ALL" or "YYYY-MM-DD"
    iso_range: str = "ALL"         # "ALL", "LOW", "MID", "HIGH", "VERY_HIGH"
    focal_range: str = "ALL"       # "ALL", "WIDE", "STANDARD", "TELE", "SUPER_TELE"
    aperture_range: str = "ALL"    # "ALL", "WIDE_OPEN", "MEDIUM", "STOPPED_DOWN"
    gps_filter: str = "ALL"        # "ALL", "WITH_GPS", "WITHOUT_GPS"
    search_text: str = ""          # Case-insensitive substring query
    selected_ratings: Optional[Set[int]] = None      # Multi-select {0..5}; None/empty = all
    selected_colors: Optional[Set[str]] = None       # Multi-select {'Red', 'Green', ...}; None/empty = all
    selected_edit_states: Optional[Set[str]] = None  # {'unedited', 'edited'}; both/None = all

    def is_active(self) -> bool:
        """Returns True if any non-default filter is currently active."""
        return (
            self.file_type != "ALL"
            or self.rating_mode != "ALL"
            or self.status != "ALL"
            or self.color_label != "ALL"
            or self.workflow_status != "ALL"
            or self.edit_export != "ALL"
            or self.camera != "ALL"
            or self.lens != "ALL"
            or self.capture_date != "ALL"
            or self.iso_range != "ALL"
            or self.focal_range != "ALL"
            or self.aperture_range != "ALL"
            or self.gps_filter != "ALL"
            or bool(self.search_text.strip())
            or bool(self.selected_ratings)
            or bool(self.selected_colors)
            or (self.selected_edit_states is not None and self.selected_edit_states != {"unedited", "edited"})
        )

    def matches(self, item: CullingItem) -> bool:
        """Evaluates whether an item fulfills all configured filter criteria."""
        # 1. File Type (RAW oder JPEG)
        has_raw = item.raw_path is not None
        has_jpeg = item.jpeg_path is not None

        if self.file_type == "RAW_ANY":
            if not has_raw:
                return False
        elif self.file_type == "JPEG_ANY":
            if not has_jpeg:
                return False
        elif self.file_type == "PAIR_ONLY":
            if not (has_raw and has_jpeg):
                return False
        elif self.file_type == "RAW_ONLY":
            if not (has_raw and not has_jpeg):
                return False
        elif self.file_type == "JPEG_ONLY":
            if not (has_jpeg and not has_raw):
                return False

        # 2. Rating (supports both multi-select toggle set and legacy rating_mode)
        if self.selected_ratings:
            if item.rating not in self.selected_ratings:
                return False
        if not matches_rating_mode(item.rating, self.rating_mode):
            return False

        # 3. Status (Picked / Rejected / Unmarked)
        if self.status == "PICKED" and not item.is_picked:
            return False
        elif self.status == "REJECTED" and not item.is_rejected:
            return False
        elif self.status == "NOT_REJECTED" and item.is_rejected:
            return False
        elif self.status == "UNMARKED" and (item.is_picked or item.is_rejected):
            return False

        # 4. Color Label (supports both multi-select circle set incl. 'NONE' and legacy color_label)
        if self.selected_colors:
            match_none = ("NONE" in self.selected_colors and not item.color_label)
            if not match_none and item.color_label not in self.selected_colors:
                return False
        if not matches_color_filter(item.color_label, self.color_label):
            return False

        # 5. Edited / Unedited Toggle Status + Legacy Workflow Status
        if self.selected_edit_states is not None and self.selected_edit_states != {"unedited", "edited"}:
            is_edited = (item.workflow_status == "EDITED" or item.has_darktable_edit)
            if is_edited and "edited" not in self.selected_edit_states:
                return False
            if not is_edited and "unedited" not in self.selected_edit_states:
                return False
        if self.workflow_status != "ALL":
            if item.workflow_status != self.workflow_status:
                return False

        # 5b. Darktable & Familienalbum Export
        if self.edit_export == "DARKTABLE_YES" and not item.has_darktable_edit:
            return False
        elif self.edit_export == "DARKTABLE_NO" and item.has_darktable_edit:
            return False
        elif self.edit_export == "FAMILY_YES" and not item.family_album_exported:
            return False
        elif self.edit_export == "FAMILY_NO" and item.family_album_exported:
            return False

        # 6. Camera & Lens
        if self.camera != "ALL":
            cam = item.metadata.camera_name if item.metadata else ""
            if cam != self.camera:
                return False

        if self.lens != "ALL":
            lens = item.metadata.lens_model if item.metadata else ""
            if lens != self.lens:
                return False

        # 6b. Capture Date
        if self.capture_date != "ALL":
            date_str = (
                item.metadata.date_taken.strftime("%Y-%m-%d")
                if (item.metadata and item.metadata.date_taken)
                else ""
            )
            if date_str != self.capture_date:
                return False

        # 7. ISO Range (Extended EXIF)
        if self.iso_range != "ALL":
            iso = item.metadata.iso if item.metadata else None
            if iso is None:
                return False
            if self.iso_range == "LOW" and iso > 400:
                return False
            elif self.iso_range == "MID" and not (400 < iso <= 1600):
                return False
            elif self.iso_range == "HIGH" and not (1600 < iso <= 6400):
                return False
            elif self.iso_range == "VERY_HIGH" and iso <= 6400:
                return False

        # 7b. Focal Length Range
        if self.focal_range != "ALL":
            fl = item.metadata.focal_length if item.metadata else None
            if fl is None:
                return False
            if self.focal_range == "WIDE" and fl >= 35:
                return False
            elif self.focal_range == "STANDARD" and not (35 <= fl <= 70):
                return False
            elif self.focal_range == "TELE" and not (70 < fl <= 200):
                return False
            elif self.focal_range == "SUPER_TELE" and fl <= 200:
                return False

        # 7c. Aperture Range
        if self.aperture_range != "ALL":
            fn = item.metadata.f_number if item.metadata else None
            if fn is None:
                return False
            if self.aperture_range == "WIDE_OPEN" and fn > 2.8:
                return False
            elif self.aperture_range == "MEDIUM" and not (2.8 < fn <= 5.6):
                return False
            elif self.aperture_range == "STOPPED_DOWN" and fn <= 5.6:
                return False

        # 7d. GPS Data
        if self.gps_filter != "ALL":
            has_gps = bool(
                item.metadata
                and item.metadata.gps_lat is not None
                and item.metadata.gps_lon is not None
            )
            if self.gps_filter == "WITH_GPS" and not has_gps:
                return False
            elif self.gps_filter == "WITHOUT_GPS" and has_gps:
                return False

        # 8. Text Search
        if self.search_text.strip():
            query = self.search_text.strip().lower()
            name = item.primary_path.name.lower()
            comp_name = item.companion_path.name.lower() if item.companion_path else ""
            cam = item.metadata.camera_name.lower() if item.metadata else ""
            lens = item.metadata.lens_model.lower() if item.metadata else ""
            if (
                query not in name
                and query not in comp_name
                and query not in cam
                and query not in lens
            ):
                return False

        return True


class CullingFilterWidget(QWidget):
    """Filter configuration panel with instant reactive filtering."""
    filter_changed = Signal(object)  # CullingFilterCriteria
    collapse_panel_requested = Signal()

    def __init__(self, parent=None, config: Optional[AppConfig] = None):
        super().__init__(parent)
        self._config = config
        self._block_signals: bool = False
        self._init_ui()
        self.refresh_color_labels(self._config)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # -------------------------------------------------------------
        # Header bar with Collapse button & Reset button
        # -------------------------------------------------------------
        head_frame = QFrame()
        head_frame.setObjectName("filterHeadFrame")
        head_layout = QHBoxLayout(head_frame)
        head_layout.setContentsMargins(8, 6, 8, 6)
        head_layout.setSpacing(6)

        lbl_icon = QLabel()
        lbl_icon.setPixmap(get_filter_icon(None, 16).pixmap(16, 16))
        head_layout.addWidget(lbl_icon)

        lbl_title = QLabel("BILDER-FILTER")
        lbl_title.setObjectName("filterHeaderTitle")
        head_layout.addWidget(lbl_title, stretch=1)

        self.btn_reset = QPushButton("✕ Zurücksetzen")
        self.btn_reset.setObjectName("btnFilterReset")
        self.btn_reset.setToolTip("Alle aktiven Filter aufheben")
        self.btn_reset.clicked.connect(self.reset_filters)
        head_layout.addWidget(self.btn_reset)

        self.btn_collapse = QPushButton()
        self.btn_collapse.setObjectName("btnStripNav")
        self.btn_collapse.setIcon(get_collapse_panel_icon(None, 14))
        self.btn_collapse.setIconSize(QSize(14, 14))
        self.btn_collapse.setFixedSize(24, 24)
        self.btn_collapse.setToolTip("Seitenleiste nach links einklappen [V]")
        self.btn_collapse.clicked.connect(self.collapse_panel_requested.emit)
        head_layout.addWidget(self.btn_collapse)

        layout.addWidget(head_frame)

        # -------------------------------------------------------------
        # Scrollable Filter Controls
        # -------------------------------------------------------------
        scroll = QScrollArea()
        scroll.setObjectName("filterScrollArea")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(6, 8, 6, 8)
        content_layout.setSpacing(10)

        label_head_style = "font-size: 10px; font-weight: bold; color: #94a3b8; text-transform: uppercase;"

        # -------------------------------------------------------------
        # 1. DATEITYP (RAW oder JPEG)
        # -------------------------------------------------------------
        card_type = QFrame()
        card_type.setObjectName("filterSectionCard")
        lt_type = QVBoxLayout(card_type)
        lt_type.setContentsMargins(6, 6, 6, 6)
        lt_type.setSpacing(4)

        lbl_type = QLabel("Dateityp (RAW / JPEG)")
        lbl_type.setStyleSheet(label_head_style)
        lt_type.addWidget(lbl_type)

        self.cmb_file_type = QComboBox()
        self.cmb_file_type.addItem("Alle Formate", "ALL")
        self.cmb_file_type.addItem("Nur RAW (inkl. RAW+JPG)", "RAW_ANY")
        self.cmb_file_type.addItem("Nur JPEG (inkl. RAW+JPG)", "JPEG_ANY")
        self.cmb_file_type.addItem("Nur RAW+JPEG Paare", "PAIR_ONLY")
        self.cmb_file_type.addItem("Reine RAWs (ohne JPEG)", "RAW_ONLY")
        self.cmb_file_type.addItem("Reine JPEGs (ohne RAW)", "JPEG_ONLY")
        self.cmb_file_type.currentIndexChanged.connect(self._emit_change)
        lt_type.addWidget(self.cmb_file_type)

        content_layout.addWidget(card_type)

        # -------------------------------------------------------------
        # 2. TAG / BEWERTUNG & STATUS
        # -------------------------------------------------------------
        card_tags = QFrame()
        card_tags.setObjectName("filterSectionCard")
        lt_tags = QVBoxLayout(card_tags)
        lt_tags.setContentsMargins(6, 6, 6, 6)
        lt_tags.setSpacing(6)

        lbl_tags = QLabel("Bewertung & Status / Tags")
        lbl_tags.setStyleSheet(label_head_style)
        lt_tags.addWidget(lbl_tags)

        # Interactive Star Toggle Row: [0★ crossed] [1★] [2★] [3★] [4★] [5★]
        stars_row = QHBoxLayout()
        stars_row.setSpacing(3)
        self.rating_buttons: Dict[int, QPushButton] = {}
        for r_val in range(0, 6):
            btn = QPushButton()
            btn.setObjectName("cullingFilterToggleBtn")
            btn.setCheckable(True)
            btn.setChecked(False)
            btn.setFixedSize(28, 26)
            btn.setIconSize(QSize(16, 16))
            btn.setToolTip("Ohne Stern (0★)" if r_val == 0 else f"{r_val} Stern" if r_val == 1 else f"{r_val} Sterne")
            btn.toggled.connect(lambda checked, rv=r_val: self._on_rating_btn_toggled(rv, checked))
            stars_row.addWidget(btn)
            self.rating_buttons[r_val] = btn
        stars_row.addStretch()
        lt_tags.addLayout(stars_row)
        self._sync_rating_icons()

        # Interactive Color Circle Toggle Row (unfilled rings -> filled circles on click)
        colors_row = QHBoxLayout()
        colors_row.setSpacing(4)
        self.color_buttons: Dict[str, QPushButton] = {}
        self._color_hex_map: Dict[str, str] = {k: hx for k, _, _, hx, _ in COLOR_CATEGORIES}
        self._color_hex_map.update({"Yellow": "#eab308", "Purple": "#a855f7"})
        color_order = [("NONE", "Ohne Farblabel", "#94a3b8")] + [(k, name, hx) for k, name, _, hx, _ in COLOR_CATEGORIES] + [
            ("Yellow", "Gelb", "#eab308"),
            ("Purple", "Lila", "#a855f7"),
        ]
        for c_key, c_name, c_hex in color_order:
            btn = QPushButton()
            btn.setObjectName("cullingFilterToggleBtn")
            btn.setCheckable(True)
            btn.setChecked(False)
            btn.setFixedSize(28, 26)
            btn.setIconSize(QSize(16, 16))
            btn.setToolTip(c_name)
            btn.toggled.connect(lambda checked, ck=c_key: self._on_color_btn_toggled(ck, checked))
            colors_row.addWidget(btn)
            self.color_buttons[c_key] = btn
        colors_row.addStretch()
        lt_tags.addLayout(colors_row)
        self._sync_color_icons()

        # Status ComboBox (Picked, Rejected, Unmarked)
        self.cmb_status = QComboBox()
        self.cmb_status.addItem("Alle Status", "ALL")
        self.cmb_status.addItem("✔ Nur Behalten [P]", "PICKED")
        self.cmb_status.addItem("✖ Nur Abgelehnt [X]", "REJECTED")
        self.cmb_status.addItem("Nicht abgelehnt (P & Normal)", "NOT_REJECTED")
        self.cmb_status.addItem("Ohne Status (weder P noch X)", "UNMARKED")
        self.cmb_status.currentIndexChanged.connect(self._emit_change)
        lt_tags.addWidget(self.cmb_status)

        content_layout.addWidget(card_tags)

        # -------------------------------------------------------------
        # 3. BEARBEITET-STATUS (Unbearbeitet / Bearbeitet – Standard: beide aktiv)
        # -------------------------------------------------------------
        card_wf = QFrame()
        card_wf.setObjectName("filterSectionCard")
        lt_wf = QVBoxLayout(card_wf)
        lt_wf.setContentsMargins(6, 6, 6, 6)
        lt_wf.setSpacing(6)

        lbl_wf = QLabel("Bearbeitet-Status")
        lbl_wf.setStyleSheet(label_head_style)
        lt_wf.addWidget(lbl_wf)

        edit_row = QHBoxLayout()
        edit_row.setSpacing(6)

        self.btn_edit_unedited = QPushButton("Unbearbeitet")
        self.btn_edit_unedited.setObjectName("cullingFilterToggleBtn")
        self.btn_edit_unedited.setCheckable(True)
        self.btn_edit_unedited.setChecked(True)
        self.btn_edit_unedited.setIconSize(QSize(15, 15))
        self.btn_edit_unedited.setToolTip("Unbearbeitete Fotos (SOOC) ein-/ausblenden")
        self.btn_edit_unedited.toggled.connect(self._on_edit_btn_toggled)
        edit_row.addWidget(self.btn_edit_unedited, 1)

        self.btn_edit_edited = QPushButton("Bearbeitet")
        self.btn_edit_edited.setObjectName("cullingFilterToggleBtn")
        self.btn_edit_edited.setCheckable(True)
        self.btn_edit_edited.setChecked(True)
        self.btn_edit_edited.setIconSize(QSize(15, 15))
        self.btn_edit_edited.setToolTip("Bearbeitete Fotos (Darktable / Fertig) ein-/ausblenden")
        self.btn_edit_edited.toggled.connect(self._on_edit_btn_toggled)
        edit_row.addWidget(self.btn_edit_edited, 1)

        lt_wf.addLayout(edit_row)
        self._sync_edit_icons()

        content_layout.addWidget(card_wf)

        # -------------------------------------------------------------
        # 4. KAMERA & AUFNAHMEDATUM
        # -------------------------------------------------------------
        card_cam = QFrame()
        card_cam.setObjectName("filterSectionCard")
        lt_cam = QVBoxLayout(card_cam)
        lt_cam.setContentsMargins(6, 6, 6, 6)
        lt_cam.setSpacing(4)

        lbl_cam = QLabel("Kamera & Aufnahmetag")
        lbl_cam.setStyleSheet(label_head_style)
        lt_cam.addWidget(lbl_cam)

        self.cmb_camera = QComboBox()
        self.cmb_camera.addItem("Alle Kameras", "ALL")
        self.cmb_camera.currentIndexChanged.connect(self._emit_change)
        lt_cam.addWidget(self.cmb_camera)

        self.cmb_date = QComboBox()
        self.cmb_date.addItem("Alle Aufnahmetage", "ALL")
        self.cmb_date.currentIndexChanged.connect(self._emit_change)
        lt_cam.addWidget(self.cmb_date)

        content_layout.addWidget(card_cam)

        # -------------------------------------------------------------
        # 5. ERWEITERTE EXIF-FILTER (Objektiv, ISO, Brennweite, Blende, GPS, Suche)
        # -------------------------------------------------------------
        card_exif = QFrame()
        card_exif.setObjectName("filterSectionCard")
        lt_exif = QVBoxLayout(card_exif)
        lt_exif.setContentsMargins(6, 6, 6, 6)
        lt_exif.setSpacing(6)

        lbl_exif = QLabel("Erweiterte EXIF & Suche")
        lbl_exif.setStyleSheet(label_head_style)
        lt_exif.addWidget(lbl_exif)

        # Search field
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Dateiname / Kamera / Objektiv...")
        self.txt_search.addAction(get_search_icon("#94a3b8", 12), QLineEdit.ActionPosition.LeadingPosition)
        self.txt_search.textChanged.connect(self._emit_change)
        lt_exif.addWidget(self.txt_search)

        # Lens ComboBox
        self.cmb_lens = QComboBox()
        self.cmb_lens.addItem("Alle Objektive", "ALL")
        self.cmb_lens.currentIndexChanged.connect(self._emit_change)
        lt_exif.addWidget(self.cmb_lens)

        # ISO Range ComboBox
        self.cmb_iso = QComboBox()
        self.cmb_iso.addItem("Alle ISO-Werte", "ALL")
        self.cmb_iso.addItem("ISO ≤ 400 (Niedrig)", "LOW")
        self.cmb_iso.addItem("ISO 400 - 1600 (Mittel)", "MID")
        self.cmb_iso.addItem("ISO 1600 - 6400 (Hoch)", "HIGH")
        self.cmb_iso.addItem("ISO > 6400 (Sehr hoch)", "VERY_HIGH")
        self.cmb_iso.currentIndexChanged.connect(self._emit_change)
        lt_exif.addWidget(self.cmb_iso)

        # Focal Length Range ComboBox
        self.cmb_focal = QComboBox()
        self.cmb_focal.addItem("Alle Brennweiten", "ALL")
        self.cmb_focal.addItem("Weitwinkel (< 35 mm)", "WIDE")
        self.cmb_focal.addItem("Standard (35 - 70 mm)", "STANDARD")
        self.cmb_focal.addItem("Tele (70 - 200 mm)", "TELE")
        self.cmb_focal.addItem("Super-Tele (> 200 mm)", "SUPER_TELE")
        self.cmb_focal.currentIndexChanged.connect(self._emit_change)
        lt_exif.addWidget(self.cmb_focal)

        # Aperture Range ComboBox
        self.cmb_aperture = QComboBox()
        self.cmb_aperture.addItem("Alle Blenden", "ALL")
        self.cmb_aperture.addItem("Offenblende (≤ f/2.8)", "WIDE_OPEN")
        self.cmb_aperture.addItem("Mittlere Blende (f/2.8 - f/5.6)", "MEDIUM")
        self.cmb_aperture.addItem("Abgeblendet (> f/5.6)", "STOPPED_DOWN")
        self.cmb_aperture.currentIndexChanged.connect(self._emit_change)
        lt_exif.addWidget(self.cmb_aperture)

        # GPS Filter ComboBox
        self.cmb_gps = QComboBox()
        self.cmb_gps.addItem("Alle GPS-Stände", "ALL")
        self.cmb_gps.addItem("Mit GPS-Standort", "WITH_GPS")
        self.cmb_gps.addItem("Ohne GPS-Standort", "WITHOUT_GPS")
        self.cmb_gps.currentIndexChanged.connect(self._emit_change)
        lt_exif.addWidget(self.cmb_gps)

        content_layout.addWidget(card_exif)

        # -------------------------------------------------------------
        # 5. ERGEBNIS-STATUS
        # -------------------------------------------------------------
        card_stats = QFrame()
        card_stats.setObjectName("filterStatsCard")
        lt_stats = QVBoxLayout(card_stats)
        lt_stats.setContentsMargins(6, 6, 6, 6)
        lt_stats.setSpacing(2)

        self.lbl_filter_stats = QLabel("Filter: Inaktiv")
        self.lbl_filter_stats.setStyleSheet("font-size: 11px; font-weight: bold; color: #38bdf8;")
        lt_stats.addWidget(self.lbl_filter_stats)

        self.lbl_filter_sub = QLabel("Zeige alle Bilder")
        self.lbl_filter_sub.setStyleSheet("font-size: 10px; color: #94a3b8;")
        lt_stats.addWidget(self.lbl_filter_sub)

        content_layout.addWidget(card_stats)
        content_layout.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll)

    def _sync_rating_icons(self):
        for r_val, btn in self.rating_buttons.items():
            checked = btn.isChecked()
            if r_val == 0:
                btn.setIcon(get_no_star_icon(filled=checked, color="#cbd5e1" if checked else "#94a3b8", size=16))
            else:
                btn.setIcon(get_star_icon(filled=checked, color="#fbbf24", size=16))

    def _sync_color_icons(self):
        for c_key, btn in self.color_buttons.items():
            if c_key == "NONE":
                checked = btn.isChecked()
                btn.setIcon(get_no_color_circle_icon(filled=checked, color="#cbd5e1" if checked else "#94a3b8", size=16))
            else:
                hx = self._color_hex_map.get(c_key, "#94a3b8")
                btn.setIcon(get_color_circle_icon(hx, filled=btn.isChecked(), size=16))

    def _sync_edit_icons(self):
        self.btn_edit_unedited.setIcon(get_edit_status_icon(False, selected=self.btn_edit_unedited.isChecked(), size=15))
        self.btn_edit_edited.setIcon(get_edit_status_icon(True, selected=self.btn_edit_edited.isChecked(), size=15))

    def _on_rating_btn_toggled(self, _r_val: int, _checked: bool):
        self._sync_rating_icons()
        self._emit_change()

    def _on_color_btn_toggled(self, _c_key: str, _checked: bool):
        self._sync_color_icons()
        self._emit_change()

    def _on_edit_btn_toggled(self, _checked: bool):
        self._sync_edit_icons()
        self._emit_change()

    def refresh_color_labels(self, config: Optional[AppConfig] = None):
        """Updates Red/Green/Blue color circle tooltips with configured meanings."""
        if config is not None:
            self._config = config
        cfg = self._config
        for key, name, _, _, _ in COLOR_CATEGORIES:
            btn = self.color_buttons.get(key) if hasattr(self, "color_buttons") else None
            if btn is not None:
                display = cfg.get_color_label_display(key) if cfg else name
                btn.setToolTip(f"Farbkategorie: {display}")

    def _emit_change(self):
        if self._block_signals:
            return
        crit = self.get_criteria()
        self._update_status_display(crit)
        self.filter_changed.emit(crit)

    def _update_status_display(self, crit: CullingFilterCriteria):
        if crit.is_active():
            self.lbl_filter_stats.setText("● Filter aktiv")
            self.lbl_filter_stats.setStyleSheet("font-size: 11px; font-weight: bold; color: #38bdf8;")
            self.btn_reset.setEnabled(True)
        else:
            self.lbl_filter_stats.setText("Filter: Inaktiv")
            self.lbl_filter_stats.setStyleSheet("font-size: 11px; font-weight: bold; color: #64748b;")
            self.btn_reset.setEnabled(False)

    def get_criteria(self) -> CullingFilterCriteria:
        """Returns the current filter criteria object."""
        sel_ratings = {r for r, btn in self.rating_buttons.items() if btn.isChecked()}
        sel_colors = {c for c, btn in self.color_buttons.items() if btn.isChecked()}
        sel_edit = set()
        if self.btn_edit_unedited.isChecked():
            sel_edit.add("unedited")
        if self.btn_edit_edited.isChecked():
            sel_edit.add("edited")

        return CullingFilterCriteria(
            file_type=self.cmb_file_type.currentData() or "ALL",
            status=self.cmb_status.currentData() or "ALL",
            camera=self.cmb_camera.currentData() or "ALL",
            lens=self.cmb_lens.currentData() or "ALL",
            capture_date=self.cmb_date.currentData() or "ALL",
            iso_range=self.cmb_iso.currentData() or "ALL",
            focal_range=self.cmb_focal.currentData() or "ALL",
            aperture_range=self.cmb_aperture.currentData() or "ALL",
            gps_filter=self.cmb_gps.currentData() or "ALL",
            search_text=self.txt_search.text(),
            selected_ratings=sel_ratings if sel_ratings else None,
            selected_colors=sel_colors if sel_colors else None,
            selected_edit_states=sel_edit,
        )

    def reset_filters(self):
        """Resets all filters to neutral / show all."""
        self._block_signals = True
        self.cmb_file_type.setCurrentIndex(0)
        for btn in self.rating_buttons.values():
            btn.setChecked(False)
        for btn in self.color_buttons.values():
            btn.setChecked(False)
        self.btn_edit_unedited.setChecked(True)
        self.btn_edit_edited.setChecked(True)
        self._sync_rating_icons()
        self._sync_color_icons()
        self._sync_edit_icons()
        self.cmb_status.setCurrentIndex(0)
        self.cmb_camera.setCurrentIndex(0)
        self.cmb_lens.setCurrentIndex(0)
        self.cmb_date.setCurrentIndex(0)
        self.cmb_iso.setCurrentIndex(0)
        self.cmb_focal.setCurrentIndex(0)
        self.cmb_aperture.setCurrentIndex(0)
        self.cmb_gps.setCurrentIndex(0)
        self.txt_search.clear()
        self._block_signals = False

        self._emit_change()

    def update_folder_items(self, items: List[CullingItem]):
        """Populates dynamic dropdowns (Cameras, Lenses, Capture Dates) from folder items."""
        prev_camera = self.cmb_camera.currentData() or "ALL"
        prev_lens = self.cmb_lens.currentData() or "ALL"
        prev_date = self.cmb_date.currentData() or "ALL"

        camera_counts: Dict[str, int] = {}
        lens_counts: Dict[str, int] = {}
        date_counts: Dict[str, int] = {}

        for it in items:
            if it.metadata:
                cam = it.metadata.camera_name.strip()
                if cam:
                    camera_counts[cam] = camera_counts.get(cam, 0) + 1
                lens = it.metadata.lens_model.strip()
                if lens:
                    lens_counts[lens] = lens_counts.get(lens, 0) + 1
                if it.metadata.date_taken:
                    d_str = it.metadata.date_taken.strftime("%Y-%m-%d")
                    date_counts[d_str] = date_counts.get(d_str, 0) + 1

        self._block_signals = True

        # Update Camera ComboBox
        self.cmb_camera.clear()
        self.cmb_camera.addItem(f"Alle Kameras ({len(items)})", "ALL")
        target_cam_idx = 0
        for idx, (cam_name, cnt) in enumerate(sorted(camera_counts.items()), 1):
            self.cmb_camera.addItem(f"{cam_name} ({cnt})", cam_name)
            if cam_name == prev_camera:
                target_cam_idx = idx
        self.cmb_camera.setCurrentIndex(target_cam_idx)

        # Update Lens ComboBox
        self.cmb_lens.clear()
        self.cmb_lens.addItem("Alle Objektive", "ALL")
        target_lens_idx = 0
        for idx, (lens_name, cnt) in enumerate(sorted(lens_counts.items()), 1):
            self.cmb_lens.addItem(f"{lens_name} ({cnt})", lens_name)
            if lens_name == prev_lens:
                target_lens_idx = idx
        self.cmb_lens.setCurrentIndex(target_lens_idx)

        # Update Capture Date ComboBox
        self.cmb_date.clear()
        self.cmb_date.addItem("Alle Aufnahmetage", "ALL")
        target_date_idx = 0
        for idx, (d_str, cnt) in enumerate(sorted(date_counts.items()), 1):
            self.cmb_date.addItem(f"{d_str} ({cnt})", d_str)
            if d_str == prev_date:
                target_date_idx = idx
        self.cmb_date.setCurrentIndex(target_date_idx)

        self._block_signals = False

    def update_match_stats(self, matched_count: int, total_count: int):
        """Updates the match counter in the bottom statistics card."""
        hidden = total_count - matched_count
        if hidden > 0:
            self.lbl_filter_sub.setText(f"Zeige {matched_count} von {total_count} Fotos ({hidden} ausgeblendet)")
        else:
            self.lbl_filter_sub.setText(f"Zeige alle {total_count} Fotos")
