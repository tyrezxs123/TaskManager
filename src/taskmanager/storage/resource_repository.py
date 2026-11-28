"""Reads and writes the Resource Hub's index to a JSON file.

The file holds two things: the list of folders the user has made (including
empty ones) and the list of resource records. Loading is defensive — each
entry is validated before it becomes a Resource, and bad entries are skipped
rather than crashing the app. Saving is atomic (see storage/jsonfile.py).

The actual files live under a separate resources directory; this only stores
the index that points at them.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Tuple

from ..models import Resource
from .jsonfile import StorageError, read_object, write_atomic

__all__ = ["StorageError", "ResourceRepository"]


class ResourceRepository:
    """Loads and saves the folder list and resource records."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.skipped = 0  # entries dropped during the last load

    def load(self) -> Tuple[List[str], List[Resource]]:
        """Return (folders, resources). Empty when the file does not exist."""
        self.skipped = 0
        data = read_object(self.path)

        folders: List[str] = []
        for name in data.get("folders", []):
            if isinstance(name, str) and name.strip() and name not in folders:
                folders.append(name.strip())

        resources: List[Resource] = []
        seen_ids = set()
        for item in data.get("resources", []):
            try:
                resource = Resource.from_dict(item)
            except (ValueError, TypeError):
                self.skipped += 1
                continue
            if resource.id in seen_ids:
                self.skipped += 1
                continue
            seen_ids.add(resource.id)
            resources.append(resource)
            # A resource's folder counts as a folder even if not listed.
            if resource.folder and resource.folder not in folders:
                folders.append(resource.folder)

        return folders, resources

    def save(self, folders: List[str], resources: List[Resource]) -> None:
        """Write the folder list and resource records to disk atomically."""
        write_atomic(self.path, {
            "folders": folders,
            "resources": [resource.to_dict() for resource in resources],
        })
