"""Configuration management for Vitrina."""

from dataclasses import dataclass, field, asdict
import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

RAW_EXTENSIONS = {
    ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".ori", ".rw2",
    ".pef", ".raf", ".srw", ".3fr", ".erf", ".kdc", ".mrw", ".nrw", ".raw"
}

DEFAULT_IMAGE_EXTENSIONS = [
    ".jpg", ".jpeg", ".jp2", ".png", ".tif", ".tiff", ".heic", ".heif",
    ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".ori", ".rw2", ".pef", ".raf"
]

DEFAULT_VIDEO_EXTENSIONS = [
    ".mp4", ".mov", ".mts", ".m2ts", ".avi", ".mkv"
]

# Supported color label categories: (xmp_key, german_name, shortcut_key, hex_color, emoji)
COLOR_CATEGORIES = [
    ("Red", "Rot", "6", "#ef4444", "🔴"),
    ("Green", "Grün", "7", "#22c55e", "🟢"),
    ("Blue", "Blau", "9", "#3b82f6", "🔵"),
]

DEFAULT_COLOR_LABEL_MEANINGS: Dict[str, str] = {
    "Red": "",
    "Green": "",
    "Blue": "",
}

RATING_FILTER_OPTIONS = [
    ("Alle Bewertungen", "ALL"),
    ("★ 1+ Stern(e)", "MIN_1"),
    ("★★ 2+ Sterne", "MIN_2"),
    ("★★★ 3+ Sterne (> 2★)", "MIN_3"),
    ("★★★★ 4+ Sterne (> 3★)", "MIN_4"),
    ("Weniger als 2 Sterne (0–1★)", "LT_2"),
    ("Weniger als 3 Sterne (0–2★)", "LT_3"),
    ("Weniger als 4 Sterne (0–3★)", "LT_4"),
    ("Weniger als 5 Sterne (0–4★)", "LT_5"),
    ("Genau 1 Stern (★)", "EXACT_1"),
    ("Genau 2 Sterne (★★)", "EXACT_2"),
    ("Genau 3 Sterne (★★★)", "EXACT_3"),
    ("Genau 4 Sterne (★★★★)", "EXACT_4"),
    ("★★★★★ 5 Sterne", "EXACT_5"),
    ("Ohne Bewertung (0★)", "UNRATED"),
]


def matches_rating_mode(rating: int, rating_mode: str) -> bool:
    """Evaluates whether an integer star rating (0-5) satisfies a filter mode."""
    if not rating_mode or rating_mode == "ALL":
        return True
    if rating_mode.startswith("MIN_"):
        return rating >= int(rating_mode.split("_", 1)[1])
    if rating_mode.startswith("LT_"):
        return rating < int(rating_mode.split("_", 1)[1])
    if rating_mode.startswith("EXACT_"):
        return rating == int(rating_mode.split("_", 1)[1])
    if rating_mode == "UNRATED":
        return rating == 0
    return True


def matches_color_filter(color_label: str, color_filter: str) -> bool:
    """Evaluates whether an XMP color label satisfies a color filter key."""
    if not color_filter or color_filter == "ALL":
        return True
    if color_filter == "NONE":
        return not color_label
    if color_filter == "ANY":
        return bool(color_label)
    return color_label == color_filter

DEFAULT_PROFILES: Dict[str, dict] = {
    "Standard": {
        "type_folder_organization": "same",
        "file_pattern": "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}",
        "folder_pattern": "{YYYY}/{YYYY}-{MM}-{DD}",
        "pair_raw_jpg": True,
        "sync_xmp_sidecars": True,
        "only_new_files": True,
        "verify_checksums": True,
        "separate_video_dir": False,
        "enable_dual_backup": False,
        "enable_iptc": False,
        "iptc_creator": "",
        "iptc_copyright": "© {YYYY} {creator}. Alle Rechte vorbehalten.",
        "iptc_keywords": "",
    },
    "Urlaub & Reise": {
        "type_folder_organization": "same",
        "file_pattern": "{YYYY}-{MM}-{DD}_Urlaub_{num:04d}_{orig_name}",
        "folder_pattern": "{YYYY}/{YYYY}-{MM}_Urlaub",
        "pair_raw_jpg": True,
        "sync_xmp_sidecars": True,
        "only_new_files": True,
        "verify_checksums": True,
        "separate_video_dir": False,
        "enable_dual_backup": False,
        "enable_iptc": False,
        "iptc_creator": "",
        "iptc_copyright": "© {YYYY} {creator}. Alle Rechte vorbehalten.",
        "iptc_keywords": "Urlaub, Reise",
    },
    "Studio & Shooting": {
        "type_folder_organization": "subfolders",
        "file_pattern": "{YYYY}-{MM}-{DD}_{camera}_{orig_name}",
        "folder_pattern": "{YYYY}/{YYYY}-{MM}-{DD}_Shooting",
        "pair_raw_jpg": True,
        "sync_xmp_sidecars": True,
        "only_new_files": True,
        "verify_checksums": True,
        "separate_video_dir": False,
        "enable_dual_backup": True,
        "enable_iptc": True,
        "iptc_creator": "",
        "iptc_copyright": "© {YYYY} {creator}. Alle Rechte vorbehalten.",
        "iptc_keywords": "Shooting, Studio",
    },
    "Drohne & Actioncam": {
        "type_folder_organization": "same",
        "file_pattern": "{YYYY}-{MM}-{DD}_{orig_name}",
        "folder_pattern": "{YYYY}/{YYYY}-{MM}-{DD}",
        "pair_raw_jpg": False,
        "sync_xmp_sidecars": False,
        "only_new_files": True,
        "verify_checksums": True,
        "separate_video_dir": True,
        "enable_dual_backup": False,
        "enable_iptc": False,
        "iptc_creator": "",
        "iptc_copyright": "© {YYYY} {creator}. Alle Rechte vorbehalten.",
        "iptc_keywords": "Action, Drohne",
    },
}


@dataclass
class AppConfig:
    source_dir: str = ""
    target_dir: str = str(Path.home() / "Pictures" / "Vitrina_Imports")
    separate_video_dir: bool = False
    video_target_dir: str = str(Path.home() / "Videos" / "Vitrina_Videos")
    enable_dual_backup: bool = False
    backup_target_dir: str = ""
    verify_checksums: bool = True
    type_folder_organization: str = "same"  # "same", "subfolders" (.../JPG, .../RAW), "parent_folders" (JPG/..., RAW/...)
    file_pattern: str = "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}"
    folder_pattern: str = "{YYYY}/{YYYY}-{MM}-{DD}"
    include_videos: bool = True
    only_new_files: bool = True
    recursive_scan: bool = True
    unknown_camera_label: str = "UnknownCamera"
    custom_extensions: List[str] = field(default_factory=lambda: list(DEFAULT_IMAGE_EXTENSIONS + DEFAULT_VIDEO_EXTENSIONS))
    delete_source_after_import: bool = False
    collision_mode: str = "rename"  # 'rename' (_1, _2), 'skip', 'overwrite'
    pair_raw_jpg: bool = True
    sync_xmp_sidecars: bool = True
    auto_detect_drives: bool = True
    auto_scan_on_insert: bool = False
    active_profile: str = "Standard"
    profiles: Dict[str, dict] = field(default_factory=lambda: dict(DEFAULT_PROFILES))
    # IPTC & Copyright metadata injection
    enable_iptc: bool = False
    iptc_creator: str = ""
    iptc_copyright: str = "© {YYYY} {creator}. Alle Rechte vorbehalten."
    iptc_keywords: str = ""
    # Sichten & Culling (Phase 2 Workflow)
    culling_root_folder: str = ""
    culling_last_folder: str = ""
    culling_view_mode: str = "single"  # "single" or "grid"
    reject_action: str = "move_folder"  # "move_folder", "trash", "flag_only"
    reject_folder_name: str = "_Abgelehnt"
    darktable_path: str = r"C:\Program Files\darktable\bin\darktable.exe"
    topaz_path: str = r"C:\Program Files\Topaz Labs LLC\Topaz Photo\Topaz Photo.exe"
    # NAS & Familien-Album Workflow
    nas_archive_dir: str = ""
    family_album_dir: str = ""
    family_album_pattern: str = "0001_Unsere_Fotos/{YYYY}/{MM}"
    transfer_source_dir: str = ""
    transfer_target_dir: str = ""
    transfer_source_last_folder: str = ""
    transfer_target_last_folder: str = ""
    transfer_reconcile_method: str = "filename"  # "filename", "exif", "sha256"
    transfer_reconcile_scope: str = "all"        # "all", "filtered", or "selected"
    # Fenster & Layout-Zustände (Persistente UI-Wiederherstellung)
    theme: str = "dark"  # "dark", "light", "system"
    window_width: int = 1280
    window_height: int = 850
    window_maximized: bool = False
    window_fullscreen: bool = False
    active_tab: int = 0  # 0: Import, 1: Sichten & Sortieren, 2: Sichern & Archivieren
    # Tab 1: Import-Workflow Ansicht & Filter
    import_view_mode: str = "table"  # "table", "gallery", "single", "tree"
    import_gallery_thumb_size: int = 180
    import_show_exif_inspector: bool = False
    import_sidebar_paths_expanded: bool = True
    import_sidebar_patterns_expanded: bool = False
    import_sidebar_general_expanded: bool = False
    import_main_splitter_sizes: List[int] = field(default_factory=lambda: [420, 860])
    import_workspace_splitter_sizes: List[int] = field(default_factory=lambda: [900, 320])
    # Tab 2: Sichten & Culling Ansicht
    culling_show_filmstrip: bool = True
    culling_dock_collapsed: bool = False
    culling_dock_tab: int = 0  # 0: Verzeichnisse, 1: Filter
    culling_zoom_mode: str = "fit"  # "fit", "100"
    culling_external_scope: str = "current"  # "current" or "all"
    culling_splitter_sizes: List[int] = field(default_factory=lambda: [300, 360, 900])
    color_label_meanings: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COLOR_LABEL_MEANINGS))
    # Tab 3: Sichern & Archivieren (Transfer-Workflow)
    transfer_source_show_files: bool = True
    transfer_target_show_files: bool = True
    transfer_source_view_mode: str = "list"  # "list", "grid:80", "grid:140", "grid:200"
    transfer_target_view_mode: str = "list"
    transfer_source_sort_key: str = "name"
    transfer_target_sort_key: str = "name"
    transfer_source_sort_descending: bool = False
    transfer_target_sort_descending: bool = False
    transfer_source_tree_visible: bool = True
    transfer_target_tree_visible: bool = True
    transfer_source_pane_splitter_sizes: List[int] = field(default_factory=lambda: [240, 400])
    transfer_target_pane_splitter_sizes: List[int] = field(default_factory=lambda: [240, 400])
    transfer_main_splitter_sizes: List[int] = field(default_factory=lambda: [600, 80, 600])
    transfer_source_table_columns: List[Dict[str, Any]] = field(default_factory=list)
    transfer_target_table_columns: List[Dict[str, Any]] = field(default_factory=list)
    # Verzeichnisbäume Sortierung
    tree_sort_descending: bool = False
    # Verzeichnisbaum Spalten-Optionen
    tree_show_col_bilder: bool = True
    tree_show_col_raw: bool = True
    tree_show_col_jpg: bool = True
    tree_column_widths: List[int] = field(default_factory=list)  # [Ordner, Bilder, RAW, JPG]
    # UI Layout-Optionen
    enforce_sidebar_min_width: bool = True
    viewer_initial_zoom: str = "fit"            # "fit", "50", "75", "100", "150", "200"
    # Einzelansicht Anzeige-Optionen
    single_view_show_filename: bool = True
    single_view_show_extension: bool = True
    single_view_show_ratings: bool = True       # Sterne (1-5★), Pick/Reject, Workflow-Status
    single_view_show_path: bool = True          # Speicherort / Ordnerpfad
    single_view_show_camera_lens: bool = True   # Kamera & Objektiv
    single_view_show_exposure: bool = True      # Blende, Belichtungszeit, ISO, Brennweite
    single_view_show_date: bool = True          # Aufnahmedatum / Uhrzeit
    single_view_show_filesize: bool = True      # Dateigröße & Megapixel/Dimensionen
    # Tastatur & Weiterschalten von Bildern
    navigation_scheme: str = "arrows_ad"        # "arrows", "arrows_ad", "arrows_all", "ad_only", "page_keys", "all"
    navigation_enable_mouse_wheel: bool = False
    # Versions-Tracking & Umbenennungs-Muster
    last_known_version: str = ""
    rename_file_pattern: str = "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}"
    default_file_pattern: str = "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}"
    default_folder_pattern: str = "{YYYY}/{YYYY}-{MM}-{DD}"
    # Aktives Projekt (Temporärer Sammelordner im Home-Verzeichnis)
    active_project_name: str = ""
    active_project_dir: str = ""
    active_project_files: List[str] = field(default_factory=list)
    saved_projects: List[Dict[str, Any]] = field(default_factory=list)
    project_preview_size: int = 220
    project_view_mode: str = "grid"

    def apply_profile(self, name: str) -> bool:
        """Applies configuration settings from a profile by name."""
        if name not in self.profiles:
            return False
        p = self.profiles[name]
        self.active_profile = name
        for k, v in p.items():
            if hasattr(self, k):
                if k == "folder_pattern" and not v:
                    v = DEFAULT_PROFILES.get(name, DEFAULT_PROFILES["Standard"]).get("folder_pattern", "{YYYY}/{YYYY}-{MM}-{DD}")
                elif k == "file_pattern" and not v:
                    v = DEFAULT_PROFILES.get(name, DEFAULT_PROFILES["Standard"]).get("file_pattern", "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}")
                setattr(self, k, v)
        return True

    def save_current_as_profile(self, name: str) -> None:
        """Saves current settings under given profile name."""
        self.active_profile = name
        f_pat = self.file_pattern or DEFAULT_PROFILES.get(name, DEFAULT_PROFILES["Standard"]).get("file_pattern", "{YYYY}-{MM}-{DD}_{hh}-{mm}-{ss}_{camera}_{orig_name}")
        d_pat = self.folder_pattern or DEFAULT_PROFILES.get(name, DEFAULT_PROFILES["Standard"]).get("folder_pattern", "{YYYY}/{YYYY}-{MM}-{DD}")
        self.profiles[name] = {
            "type_folder_organization": self.type_folder_organization,
            "file_pattern": f_pat,
            "folder_pattern": d_pat,
            "pair_raw_jpg": self.pair_raw_jpg,
            "sync_xmp_sidecars": self.sync_xmp_sidecars,
            "only_new_files": self.only_new_files,
            "verify_checksums": self.verify_checksums,
            "separate_video_dir": self.separate_video_dir,
            "enable_dual_backup": self.enable_dual_backup,
            "enable_iptc": self.enable_iptc,
            "iptc_creator": self.iptc_creator,
            "iptc_copyright": self.iptc_copyright,
            "iptc_keywords": self.iptc_keywords,
        }

    def delete_profile(self, name: str) -> bool:
        """Deletes a profile if more than one exists."""
        if name in self.profiles and len(self.profiles) > 1:
            del self.profiles[name]
            if self.active_profile == name:
                self.active_profile = next(iter(self.profiles.keys()))
                self.apply_profile(self.active_profile)
            return True
        return False

    @classmethod
    def get_default_config_path(cls) -> Path:
        """Returns the default configuration file path."""
        appdata = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
        if appdata:
            config_dir = Path(appdata) / "Vitrina"
        else:
            xdg = os.getenv("XDG_CONFIG_HOME")
            if xdg:
                config_dir = Path(xdg) / "vitrina"
            else:
                config_dir = Path.home() / ".config" / "vitrina"
        config_dir.mkdir(parents=True, exist_ok=True)
        return config_dir / "config.json"

    @classmethod
    def get_candidate_config_paths(cls) -> List[Path]:
        """Returns all potential configuration file locations in priority order for version migration."""
        candidates: List[Path] = []
        # Primary standard path
        candidates.append(cls.get_default_config_path())

        # Windows Local & Roaming (Vitrina and legacy FotoDown)
        local_appdata = os.getenv("LOCALAPPDATA")
        if local_appdata:
            for folder in ["Vitrina", "FotoDown"]:
                p = Path(local_appdata) / folder / "config.json"
                if p not in candidates:
                    candidates.append(p)
        roaming_appdata = os.getenv("APPDATA")
        if roaming_appdata:
            for folder in ["Vitrina", "FotoDown"]:
                p = Path(roaming_appdata) / folder / "config.json"
                if p not in candidates:
                    candidates.append(p)

        # Linux XDG & Home (Vitrina and legacy FotoDown)
        xdg_config = os.getenv("XDG_CONFIG_HOME")
        if xdg_config:
            candidates.append(Path(xdg_config) / "vitrina" / "config.json")
            candidates.append(Path(xdg_config) / "Vitrina" / "config.json")
            candidates.append(Path(xdg_config) / "fotodown" / "config.json")
            candidates.append(Path(xdg_config) / "FotoDown" / "config.json")
        candidates.append(Path.home() / ".config" / "vitrina" / "config.json")
        candidates.append(Path.home() / ".config" / "Vitrina" / "config.json")
        candidates.append(Path.home() / ".vitrina" / "config.json")
        candidates.append(Path.home() / ".config" / "fotodown" / "config.json")
        candidates.append(Path.home() / ".config" / "FotoDown" / "config.json")
        candidates.append(Path.home() / ".fotodown" / "config.json")

        # Local directory / Portable installation
        try:
            root_dir = Path(__file__).resolve().parent.parent
            candidates.append(root_dir / "config.json")
            candidates.append(root_dir / "data" / "config.json")
            # Check parent folder for previous versions (e.g. ../Vitrina*/config.json or ../FotoDown*/config.json)
            parent_dir = root_dir.parent
            if parent_dir.exists():
                for pattern in ["Vitrina*", "FotoDown*"]:
                    for sibling in parent_dir.glob(pattern):
                        if sibling.is_dir() and sibling != root_dir:
                            cand = sibling / "config.json"
                            if cand.exists() and cand not in candidates:
                                candidates.append(cand)
        except Exception:
            pass

        return candidates

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        """Loads configuration from JSON file or migrates from existing version locations."""
        config_path = path or cls.get_default_config_path()

        # If designated path does not exist, look for any candidate from previous versions or locations
        if not config_path.exists():
            for cand in cls.get_candidate_config_paths():
                if cand.exists() and cand != config_path:
                    try:
                        config_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(cand, config_path)
                        break
                    except Exception:
                        pass

        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                cfg = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
                for p_name, p_data in DEFAULT_PROFILES.items():
                    if p_name not in cfg.profiles:
                        cfg.profiles[p_name] = dict(p_data)
                    else:
                        for k, v in p_data.items():
                            if k not in cfg.profiles[p_name] or cfg.profiles[p_name][k] is None:
                                cfg.profiles[p_name][k] = v

                default_std = DEFAULT_PROFILES["Standard"]
                for p_name, p_dict in cfg.profiles.items():
                    fallback_source = DEFAULT_PROFILES.get(p_name, default_std)
                    for k, v in fallback_source.items():
                        if k not in p_dict or p_dict[k] is None:
                            p_dict[k] = v
                    if not p_dict.get("file_pattern"):
                        p_dict["file_pattern"] = fallback_source.get("file_pattern", default_std["file_pattern"])
                    if not p_dict.get("folder_pattern"):
                        p_dict["folder_pattern"] = fallback_source.get("folder_pattern", default_std["folder_pattern"])

                if cfg.active_profile not in cfg.profiles:
                    cfg.active_profile = "Standard" if "Standard" in cfg.profiles else next(iter(cfg.profiles.keys()))

                # Preserve explicitly customized fields from data without unconditional overwrite
                for k in (
                    "file_pattern", "folder_pattern", "type_folder_organization",
                    "only_new_files", "verify_checksums", "pair_raw_jpg", "sync_xmp_sidecars",
                    "separate_video_dir", "enable_dual_backup", "enable_iptc"
                ):
                    if k in data and data[k] is not None:
                        setattr(cfg, k, data[k])

                if not cfg.file_pattern:
                    cfg.file_pattern = cfg.default_file_pattern or default_std["file_pattern"]
                if not cfg.folder_pattern:
                    cfg.folder_pattern = cfg.default_folder_pattern or default_std["folder_pattern"]

                if isinstance(cfg.custom_extensions, list) and ".jp2" not in {e.lower() for e in cfg.custom_extensions}:
                    cfg.custom_extensions.append(".jp2")

                if not isinstance(cfg.color_label_meanings, dict):
                    cfg.color_label_meanings = dict(DEFAULT_COLOR_LABEL_MEANINGS)
                else:
                    for ck in DEFAULT_COLOR_LABEL_MEANINGS:
                        cfg.color_label_meanings.setdefault(ck, "")

                # Version tracking: keep a pre-upgrade backup and update version in config file
                try:
                    from core.version import __version__
                    if getattr(cfg, "last_known_version", "") != __version__:
                        backup_path = config_path.with_name("config.backup.json")
                        if config_path.exists():
                            shutil.copy2(config_path, backup_path)
                        cfg.last_known_version = __version__
                        cfg.save(config_path)
                except Exception:
                    pass

                return cfg
            except Exception as e:
                print(f"[Warnung] Konfigurationsdatei konnte nicht geladen werden: {e}")
                backup_path = config_path.with_name("config.backup.json")
                if backup_path.exists():
                    try:
                        with open(backup_path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
                    except Exception:
                        pass
        cfg = cls()
        cfg.apply_profile(cfg.active_profile)
        try:
            cfg.save(config_path)
        except Exception:
            pass
        return cfg

    def get_color_label_display(self, color_key: str, include_shortcut: bool = False) -> str:
        """Returns localized color label text with optional user-configured meaning."""
        base_map = {k: (name, sc) for k, name, sc, _, _ in COLOR_CATEGORIES}
        fallback_names = {"Yellow": "Gelb", "Purple": "Lila"}
        if color_key in base_map:
            base, shortcut = base_map[color_key]
        else:
            base = fallback_names.get(color_key, color_key)
            shortcut = ""
        meaning = ""
        if isinstance(self.color_label_meanings, dict):
            meaning = str(self.color_label_meanings.get(color_key, "") or "").strip()
        label = f"{base} [{shortcut}]" if (include_shortcut and shortcut) else base
        return f"{label} – {meaning}" if meaning else label

    @staticmethod
    def get_color_label_emoji(color_key: str) -> str:
        """Returns the visual color indicator emoji for a given XMP color label."""
        emoji_map = {k: em for k, _, _, _, em in COLOR_CATEGORIES}
        emoji_map.update({"Yellow": "🟡", "Purple": "🟣"})
        return emoji_map.get(color_key, "")

    def save(self, path: Optional[Path] = None) -> None:
        """Saves current configuration atomically to a persistent JSON file."""
        config_path = path or self.get_default_config_path()
        config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = config_path.with_suffix(".json.tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, config_path)
