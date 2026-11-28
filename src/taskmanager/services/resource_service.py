"""Business logic for the Resource Hub.

Adding a resource copies the chosen file into the app's own resources folder,
under a subfolder named after the user's folder, then records where it went.
Everything the GUI needs — the folder list, the resources in a folder, the
distinct categories in use — comes from here, so the same rules would hold if
another interface were added later.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import List, Optional

from ..models import Resource
from ..storage import ResourceRepository, StorageError

# Offered in the classify menu before the user has typed any of their own.
DEFAULT_CATEGORIES = ("Lab material", "Study material", "Assignment", "Notes")

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"con", "prn", "aux", "nul", "clock$"} | {
    f"{stem}{n}" for stem in ("com", "lpt") for n in range(1, 10)}


def _safe_component(name: str, fallback: str) -> str:
    """Turn arbitrary text into one safe file/folder name component."""
    cleaned = _UNSAFE.sub("_", name).strip().strip(".")
    cleaned = cleaned[:80].strip()
    if not cleaned or cleaned.lower() in _RESERVED:
        return fallback
    return cleaned


class ResourceService:
    """Loads, stores and files away study materials."""

    def __init__(self, repository: ResourceRepository, resources_dir: Path) -> None:
        self._repo = repository
        self._dir = Path(resources_dir)
        self._folders: List[str]
        self._resources: List[Resource]
        self._folders, self._resources = repository.load()

    # --- reading ----------------------------------------------------------

    def folders(self) -> List[str]:
        """Every folder, in creation order."""
        return list(self._folders)

    def resources(self, folder: Optional[str] = None,
                  category: Optional[str] = None) -> List[Resource]:
        """Resources, newest first, optionally limited to a folder/category."""
        items = self._resources
        if folder is not None:
            items = [r for r in items if r.folder == folder]
        if category is not None:
            items = [r for r in items if r.category == category]
        return sorted(items, key=lambda r: r.created_at, reverse=True)

    def categories(self) -> List[str]:
        """The default categories plus any custom ones the user has used."""
        seen = list(DEFAULT_CATEGORIES)
        for resource in self._resources:
            if resource.category and resource.category not in seen:
                seen.append(resource.category)
        return seen

    def count(self, folder: str) -> int:
        """How many resources live in `folder`."""
        return sum(1 for r in self._resources if r.folder == folder)

    def path_for(self, resource: Resource) -> Path:
        """The absolute path to a resource's stored file."""
        return self._dir / resource.stored_name

    # --- folders ----------------------------------------------------------

    def add_folder(self, name: str) -> str:
        """Create a folder. Returns the stored name; errors if it exists."""
        name = name.strip()
        if not name:
            raise ValueError("A folder needs a name.")
        if name in self._folders:
            raise ValueError(f"A folder called “{name}” already exists.")
        self._folders.append(name)
        self._save()
        return name

    def remove_folder(self, name: str) -> None:
        """Delete a folder, every resource in it, and their files on disk."""
        for resource in [r for r in self._resources if r.folder == name]:
            self._delete_file(resource)
            self._resources.remove(resource)
        if name in self._folders:
            self._folders.remove(name)
        # Drop the now-empty directory if it is ours and empty.
        folder_dir = self._dir / _safe_component(name, "folder")
        try:
            if folder_dir.is_dir() and not any(folder_dir.iterdir()):
                folder_dir.rmdir()
        except OSError:
            pass
        self._save()

    # --- resources --------------------------------------------------------

    def add_resource(self, source: Path, name: str, folder: str,
                     category: str, note: str = "") -> Resource:
        """Copy `source` into the hub under `folder` and record it."""
        source = Path(source)
        if not source.is_file():
            raise ValueError("That file could not be found.")

        name = name.strip() or source.name
        folder = folder.strip()
        category = category.strip()
        if folder and folder not in self._folders:
            self._folders.append(folder)

        stored_name = self._copy_in(source, folder)
        resource = Resource(
            id=self._next_id(),
            name=name,
            folder=folder,
            category=category,
            stored_name=stored_name,
            original_name=source.name,
            note=note.strip(),
        )
        self._resources.append(resource)
        self._save()
        return resource

    def remove_resource(self, resource_id: int) -> Resource:
        """Delete a resource record and its stored file."""
        resource = self._require(resource_id)
        self._delete_file(resource)
        self._resources.remove(resource)
        self._save()
        return resource

    # --- internal helpers -------------------------------------------------

    def _copy_in(self, source: Path, folder: str) -> Path:
        """Copy the file into resources/<folder>/, avoiding name clashes.

        Returns the path relative to the resources root, using forward slashes
        so the stored value is stable across machines.
        """
        folder_part = _safe_component(folder, "unfiled") if folder else "unfiled"
        target_dir = self._dir / folder_part
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"Could not create the folder on disk: {exc}") from exc

        stem = _safe_component(source.stem, "file")
        suffix = _safe_component(source.suffix.lstrip("."), "")
        base = f"{stem}.{suffix}" if suffix else stem
        candidate = target_dir / base
        counter = 2
        while candidate.exists():
            candidate = target_dir / (f"{stem} ({counter}).{suffix}" if suffix
                                      else f"{stem} ({counter})")
            counter += 1

        try:
            shutil.copy2(source, candidate)
        except OSError as exc:
            raise StorageError(f"Could not copy the file in: {exc}") from exc

        return candidate.relative_to(self._dir).as_posix()

    def _delete_file(self, resource: Resource) -> None:
        try:
            self.path_for(resource).unlink(missing_ok=True)
        except OSError:
            pass  # a missing or locked file must not block removing the record

    def _save(self) -> None:
        self._repo.save(self._folders, self._resources)

    def _next_id(self) -> int:
        return max((r.id for r in self._resources), default=0) + 1

    def _require(self, resource_id: int) -> Resource:
        for resource in self._resources:
            if resource.id == resource_id:
                return resource
        raise KeyError(f"No resource with id {resource_id}.")
