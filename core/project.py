"""Temporary project management for collecting and exporting selected photos."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import re
import shutil
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
import uuid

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
    project_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def is_marked(self, path: Path) -> bool:
        key = str(path)
        return any(str(p) == key for p in self.marked_paths)

    def is_copied(self, path: Path) -> bool:
        dst = self.copied_map.get(str(path))
        if dst and dst.exists():
            return True
        direct = self.folder_path / path.name
        return direct.exists()

    def to_record(self) -> Dict[str, Any]:
        return {
            "id": self.project_id,
            "name": self.name,
            "folder_path": str(self.folder_path),
            "marked_paths": [str(p) for p in self.marked_paths],
            "updated_at": self.updated_at,
        }


class ProjectManager:
    """Manages creating, saving, reloading, copying, and deleting photo projects."""

    def __init__(self, config=None):
        self.config = config
        self.project: Optional[ActiveProject] = None
        self._saved_projects: List[Dict[str, Any]] = []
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
        raw_saved = getattr(self.config, "saved_projects", None) or []
        self._saved_projects = [dict(rec) for rec in raw_saved if isinstance(rec, dict) and rec.get("folder_path")]

        proj_dir_str = getattr(self.config, "active_project_dir", "") or ""
        proj_name = getattr(self.config, "active_project_name", "") or ""
        if not proj_dir_str:
            return
        proj_dir = Path(proj_dir_str)
        if not proj_dir.exists() or not proj_dir.is_dir():
            return

        raw_files = getattr(self.config, "active_project_files", []) or []
        marked = [Path(p) for p in raw_files if p]
        matched_rec = next(
            (r for r in self._saved_projects if r.get("folder_path") == str(proj_dir)),
            None,
        )
        proj_id = matched_rec.get("id") if matched_rec and matched_rec.get("id") else uuid.uuid4().hex[:12]
        self.project = self._build_active_project(
            project_id=proj_id,
            name=proj_name or proj_dir.name,
            folder_path=proj_dir,
            marked_paths=marked,
        )
        self._upsert_saved_project(self.project)

    @staticmethod
    def _build_active_project(
        project_id: str,
        name: str,
        folder_path: Path,
        marked_paths: List[Path],
        updated_at: Optional[str] = None,
    ) -> ActiveProject:
        copied_map: Dict[str, Path] = {}
        for p in marked_paths:
            candidate = folder_path / p.name
            if candidate.exists():
                copied_map[str(p)] = candidate
        return ActiveProject(
            name=name,
            folder_path=folder_path,
            marked_paths=marked_paths,
            copied_map=copied_map,
            project_id=project_id,
            updated_at=updated_at or datetime.now().isoformat(timespec="seconds"),
        )

    def _upsert_saved_project(self, proj: ActiveProject) -> None:
        proj.updated_at = datetime.now().isoformat(timespec="seconds")
        rec = proj.to_record()
        for idx, existing in enumerate(self._saved_projects):
            if existing.get("id") == proj.project_id or existing.get("folder_path") == rec["folder_path"]:
                self._saved_projects[idx] = rec
                return
        self._saved_projects.append(rec)

    def _save_to_config(self) -> None:
        if self.project is not None:
            self._upsert_saved_project(self.project)
        if not self.config:
            return
        self.config.saved_projects = [dict(r) for r in self._saved_projects]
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

    def list_saved_projects(self) -> List[Dict[str, Any]]:
        """Returns all saved project records."""
        return [dict(r) for r in self._saved_projects]

    def is_marked(self, path: Path) -> bool:
        return self.project is not None and self.project.is_marked(path)

    def create_project(self, name: str = "", base_dir: Optional[Path] = None) -> ActiveProject:
        """Creates a new project and a temporary directory in the user's home folder."""
        if self.project is not None:
            self._upsert_saved_project(self.project)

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

    def save_project(self) -> bool:
        """Explicitly saves the active project to the saved projects catalog."""
        if self.project is None:
            return False
        self._notify()
        return True

    def load_project(self, project_id: str) -> Optional[ActiveProject]:
        """Loads a previously saved project by id (or folder path) and makes it active."""
        rec = next(
            (r for r in self._saved_projects if r.get("id") == project_id or r.get("folder_path") == project_id),
            None,
        )
        if rec is None:
            return None

        folder = Path(rec["folder_path"])
        folder.mkdir(parents=True, exist_ok=True)
        marked = [Path(p) for p in (rec.get("marked_paths") or []) if p]
        self.project = self._build_active_project(
            project_id=str(rec.get("id") or uuid.uuid4().hex[:12]),
            name=str(rec.get("name") or folder.name),
            folder_path=folder,
            marked_paths=marked,
            updated_at=rec.get("updated_at"),
        )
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
        self,
        paths: Optional[Iterable[Path]] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Tuple[int, int, List[str]]:
        """Copies marked (or specified) images into the temporary project folder in parallel."""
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
            copy_jobs: List[Tuple[str, Path, Path]] = []
            reserved_names: set[str] = set()
            try:
                for entry in self.project.folder_path.iterdir():
                    reserved_names.add(entry.name.lower())
            except OSError:
                pass

            for src in targets:
                src_key = str(src)
                if not src.exists():
                    errors.append(f"Datei nicht gefunden: {src.name}")
                    continue

                existing_dst = self.project.copied_map.get(src_key)
                if existing_dst and existing_dst.exists():
                    skipped_count += 1
                    continue

                dst_name = src.name
                if dst_name.lower() in reserved_names:
                    stem, ext = src.stem, src.suffix
                    counter = 1
                    while f"{stem}_{counter}{ext}".lower() in reserved_names:
                        counter += 1
                    dst_name = f"{stem}_{counter}{ext}"
                reserved_names.add(dst_name.lower())
                copy_jobs.append((src_key, src, self.project.folder_path / dst_name))

            def _copy_one(job: Tuple[str, Path, Path]) -> Tuple[str, Path, Optional[str]]:
                s_key, s_path, d_path = job
                if cancel_check and cancel_check():
                    return s_key, d_path, "Abgebrochen"
                try:
                    shutil.copy2(s_path, d_path)
                    return s_key, d_path, None
                except OSError as exc:
                    return s_key, d_path, f"{s_path.name}: {exc}"

            total_jobs = len(copy_jobs)
            if total_jobs > 0:
                workers = min(4, total_jobs)
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for done, (s_key, d_path, err) in enumerate(pool.map(_copy_one, copy_jobs), 1):
                        if err is None:
                            self.project.copied_map[s_key] = d_path
                            copied_count += 1
                        elif err != "Abgebrochen":
                            errors.append(err)
                        if progress_callback:
                            progress_callback(done, total_jobs, d_path.name)
                        if cancel_check and cancel_check():
                            break

            if copied_count:
                self._notify()
            return copied_count, skipped_count, errors

    def delete_project(
        self, project_id: Optional[str] = None, delete_folder: bool = True
    ) -> Tuple[bool, str]:
        """Deletes a saved project from the catalog and optionally removes its folder."""
        target_rec = None
        if project_id is not None:
            target_rec = next(
                (r for r in self._saved_projects if r.get("id") == project_id or r.get("folder_path") == project_id),
                None,
            )
        elif self.project is not None:
            target_rec = self.project.to_record()

        if target_rec is None:
            return False, "Kein passendes Projekt zum Löschen gefunden."

        folder = Path(target_rec["folder_path"])
        name = str(target_rec.get("name") or folder.name)
        deleted_dir = False
        if delete_folder and folder.exists():
            try:
                shutil.rmtree(folder)
                deleted_dir = True
            except OSError as exc:
                return False, f"Projektordner konnte nicht gelöscht werden: {exc}"

        rec_id = target_rec.get("id")
        rec_dir = str(folder)
        self._saved_projects = [
            r for r in self._saved_projects
            if r.get("id") != rec_id and r.get("folder_path") != rec_dir
        ]
        if self.project is not None and (
            self.project.project_id == rec_id or str(self.project.folder_path) == rec_dir
        ):
            self.project = None

        self._notify()
        if deleted_dir:
            return True, f"Projekt '{name}' und zugehöriger Ordner wurden gelöscht."
        return True, f"Projekt '{name}' wurde gelöscht."

    def close_project(self, delete_folder: bool = False) -> Tuple[bool, str]:
        """Closes the active project (keeping it saved unless delete_folder=True)."""
        if self.project is None:
            return False, "Kein aktives Projekt vorhanden."

        if delete_folder:
            return self.delete_project(self.project.project_id, delete_folder=True)

        name = self.project.name
        self._upsert_saved_project(self.project)
        self.project = None
        self._notify()
        return True, f"Projekt '{name}' gespeichert und geschlossen."
