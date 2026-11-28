"""The Resource model — one stored study material inside the Resource Hub.

A resource is a file the user copied into the app, filed under a folder they
named and tagged with a category (Lab, Study, Assignment or anything they
type). The file itself lives under data/resources/; this record just points
at it and carries the labels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

MAX_NAME = 300
MAX_CATEGORY = 60
MAX_FOLDER = 120
MAX_NOTE = 2000


@dataclass
class Resource:
    """A material: a display name, its folder, a category and the stored file.

    `stored_name` is the file's path *relative to the resources root* (e.g.
    "CECL/lecture1.pdf"). Keeping it relative means the whole data folder can
    be moved or copied to a USB stick and every resource still resolves.
    """

    id: int
    name: str
    folder: str
    category: str
    stored_name: str
    original_name: str = ""
    note: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert the resource to a JSON-serializable dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "folder": self.folder,
            "category": self.category,
            "stored_name": self.stored_name,
            "original_name": self.original_name,
            "note": self.note,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Resource":
        """Rebuild a Resource from a dictionary loaded from disk.

        Values are validated and coerced rather than trusted, so a corrupt or
        hand-edited file yields a sensible record or a clean error.
        """
        if not isinstance(data, dict):
            raise ValueError("Resource entry is not an object.")

        resource_id = data.get("id")
        if isinstance(resource_id, bool) or not isinstance(resource_id, int):
            raise ValueError(f"Resource id must be a whole number, "
                             f"got {resource_id!r}.")

        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Resource {resource_id} has no name.")

        stored_name = data.get("stored_name")
        if not isinstance(stored_name, str) or not stored_name:
            raise ValueError(f"Resource {resource_id} has no stored file.")

        folder = data.get("folder")
        folder = folder.strip() if isinstance(folder, str) else ""

        category = data.get("category")
        category = category.strip() if isinstance(category, str) else ""

        original_name = data.get("original_name", "")
        if not isinstance(original_name, str):
            original_name = ""

        note = data.get("note", "")
        if not isinstance(note, str):
            note = ""

        created_raw = data.get("created_at")
        created_at = (datetime.fromisoformat(created_raw)
                      if isinstance(created_raw, str) and created_raw
                      else datetime.now())

        return cls(
            id=resource_id,
            name=name.strip()[:MAX_NAME],
            folder=folder[:MAX_FOLDER],
            category=category[:MAX_CATEGORY],
            stored_name=stored_name,
            original_name=original_name[:MAX_NAME],
            note=note[:MAX_NOTE],
            created_at=created_at,
        )
