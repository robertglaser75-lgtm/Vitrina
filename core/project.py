"""Temporary project management for collecting and exporting selected photos."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import re
import shutil
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from .perf_tracker import perf_tracker


def _sanitize_project_name(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]+', "_", name.strip())
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip(" ._")
    return cleaned or f"Projekt_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


@dataclass
class ActiveProject:
    """Represents an active photo collection project with a temporary folder."""

    name: str
    folder_path: Path
    marked_paths: List[Path] = field(default_factory=list)
    copied_map: Dict[str, Path] = field(default_factory=dict)

    def is_marked(self, path: Path) -> bool:
        key = str(path)
        return any(str(p) == key for p in self.marked_paths)

    def is_copied(self, path: Path) -> bool:
        dst = self.copied_map.get(str(path))
        if dst and dst.exists():
            return True
        direct = self.folder_path / path.name
        return direct.exists()


class ProjectManager:
    """Manages creating, populating, copying, and closing temporary photo projects."""

    def __init__(self, config=None):
        self.config = config
        self.project: Optional[ActiveProject] = None
        self._listeners: List[Callable[[], None]] = []
        self._restore_from_config()

    def add_listener(self, callback: Callable[[], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def _notify(self) -> None:
        self._save_to_config()
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass

    def _restore_from_config(self) -> None:
        if not self.config:
            return
        proj_dir_str = getattr(self.config, "active_project_dir", "") or ""
        proj_name = getattr(self.config, "active_project_name", "") or ""
        if not proj_dir_str:
            return
        proj_dir = Path(proj_dir_str)
        if not proj_dir.exists() or not proj_dir.is_dir():
            return
        raw_files = getattr(self.config, "active_project_files", []) or []
        marked = [Path(p) for p in raw_files if p]
        copied_map: Dict[str, Path] = {}
        for p in marked:
            candidate = proj_dir / p.name
            if candidate.exists():
                copied_map[str(p)] = candidate
        self.project = ActiveProject(
            name=proj_name or proj_dir.name,
            folder_path=proj_dir,
            marked_paths=marked,
            copied_map=copied_map,
        )

    def _save_to_config(self) -> None:
        if not self.config:
            return
        if self.project is None:
            self.config.active_project_name = ""
            self.config.active_project_dir = ""
            self.config.active_project_files = []
        else:
            self.config.active_project_name = self.project.name
            self.config.active_project_dir = str(self.project.folder_path)
            self.config.active_project_files = [str(p) for p in self.project.marked_paths]
        try:
            self.config.save()
        except Exception:
            pass

    @property
    def has_active_project(self) -> bool:
        return self.project is not None

    def is_marked(self, path: Path) -> bool:
        return self.project is not None and self.project.is_marked(path)

    def create_project(self, name: str = "", base_dir: Optional[Path] = None) -> ActiveProject:
        """Creates a new project and a temporary directory in the user's home folder."""
        root = Path(base_dir) if base_dir else Path.home()
        root.mkdir(parents=True, exist_ok=True)
        display_name = name.strip() or f"Projekt {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        safe_name = _sanitize_project_name(display_name)

        folder = root / f"Vitrina_Projekt_{safe_name}"
        counter = 1
        while folder.exists():
            folder = root / f"Vitrina_Projekt_{safe_name}_{counter}"
            counter += 1
        folder.mkdir(parents=True, exist_ok=True)

        self.project = ActiveProject(name=display_name, folder_path=folder)
        self._notify()
        return self.project

    def add_items(self, paths: Iterable[Path]) -> int:
        """Marks image paths for the active project without copying yet."""
        if self.project is None:
            return 0
        existing = {str(p) for p in self.project.marked_paths}
        added = 0
        for p in paths:
            p_obj = Path(p)
            p_str = str(p_obj)
            if p_str not in existing:
                self.project.marked_paths.append(p_obj)
                existing.add(p_str)
                added += 1
        if added:
            self._notify()
        return added

    def remove_items(self, paths: Iterable[Path], delete_copied: bool = True) -> int:
        """Removes marked image paths from the active project (and optionally deletes copies)."""
        if self.project is None:
            return 0
        remove_keys = {str(Path(p)) for p in paths}
        before = len(self.project.marked_paths)
        self.project.marked_paths = [
            p for p in self.project.marked_paths if str(p) not in remove_keys
        ]
        removed = before - len(self.project.marked_paths)
        for key in remove_keys:
            copied_dst = self.project.copied_map.pop(key, None)
            if delete_copied and copied_dst and copied_dst.exists():
                try:
                    copied_dst.unlink()
                except OSError:
                    pass
        if removed:
            self._notify()
        return removed

    def copy_to_project_folder(
        self, paths: Optional[Iterable[Path]] = None
    ) -> Tuple[int, int, List[str]]:
        """Copies marked (or specified) images into the temporary project folder."""
        if self.project is None:
            return 0, 0, ["Kein aktives Projekt vorhanden."]

        self.project.folder_path.mkdir(parents=True, exist_ok=True)
        targets = (
            [Path(p) for p in paths]
            if paths is not None
            else list(self.project.marked_paths)
        )
        with perf_tracker.track("project.copy_to_folder", item_count=len(targets)):
            copied_count = 0
            skipped_count = 0
            errors: List[str] = []

            for src in targets:
                src_key = str(src)
                if not src.exists():
                    errors.append(f"Datei nicht gefunden: {src.name}")
                    continue

                existing_dst = self.project.copied_map.get(src_key)
                if existing_dst and existing_dst.exists():
                    skipped_count += 1
                    continue

                dst = self.project.folder_path / src.name
                if dst.exists():
                    stem, ext = src.stem, src.suffix
                    counter = 1
                    while dst.exists():
                        dst = self.project.folder_path / f"{stem}_{counter}{ext}"
                        counter += 1

                try:
                    shutil.copy2(src, dst)
                    self.project.copied_map[src_key] = dst
                    copied_count += 1
                except OSError as exc:
                    errors.append(f"{src.name}: {exc}")

            if copied_count:
                self._notify()
            return copied_count, skipped_count, errors

    def close_project(self, delete_folder: bool = True) -> Tuple[bool, str]:
        """Closes the active project and optionally deletes its temporary folder."""
        if self.project is None:
            return False, "Kein aktives Projekt vorhanden."

        folder = self.project.folder_path
        name = self.project.name
        deleted = False
        if delete_folder and folder.exists():
            try:
                shutil.rmtree(folder)
                deleted = True
            except OSError as exc:
                return False, f"Temporärer Ordner konnte nicht gelöscht werden: {exc}"

        self.project = None
        self._notify()
        if deleted:
            return True, f"Projekt '{name}' geschlossen und Ordner gelöscht."
        return True, f"Projekt '{name}' geschlossen."
