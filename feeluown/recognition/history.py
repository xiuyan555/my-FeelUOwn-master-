"""Persistence for recent song-recognition results."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import List, Optional

from feeluown.consts import DATA_DIR
from feeluown.recognition.shazam import RecognitionResult

logger = logging.getLogger(__name__)


class RecognitionHistory:
    def __init__(
        self,
        path: Optional[str] = None,
        limit: int = 20,
    ) -> None:
        self.path = Path(path) if path else Path(DATA_DIR) / "recognition_history.json"
        self.limit = limit
        self.items: List[RecognitionResult] = []
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.items = []
            return
        raw_items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(raw_items, list):
            self.items = []
            return
        results = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            try:
                result = RecognitionResult.from_dict(item)
            except Exception:  # pragma: no cover - tolerate hand-edited files
                continue
            if result.title:
                results.append(result)
        self.items = results[: self.limit]

    def add(self, result: RecognitionResult) -> RecognitionResult:
        key = self._key(result)
        self.items = [
            item for item in self.items if self._key(item) != key
        ]
        self.items.insert(0, result)
        self.items = self.items[: self.limit]
        self.save()
        return result

    @staticmethod
    def _key(result: RecognitionResult):
        return (result.shazam_id, result.title, result.artist)

    def clear(self) -> None:
        self.items = []
        self.save()

    def remove_at(self, index: int) -> bool:
        if not 0 <= index < len(self.items):
            return False
        del self.items[index]
        self.save()
        return True

    def export(self, path: str) -> int:
        """Export history items as a standalone JSON document."""
        target = Path(path)
        payload = {
            "version": 1,
            "items": [item.to_dict() for item in self.items],
        }
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return len(self.items)

    def import_file(self, path: str) -> int:
        """Merge entries from an exported JSON history file.

        Return the number of new entries added.  Existing entries and
        duplicates inside the imported file are ignored.
        """
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            raw_items = data.get("items")
        elif isinstance(data, list):
            raw_items = data
        else:
            raw_items = None
        if not isinstance(raw_items, list):
            raise ValueError("invalid recognition history file")

        existing_keys = {self._key(item) for item in self.items}
        seen_keys = set()
        additions = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            try:
                result = RecognitionResult.from_dict(item)
            except Exception:  # pragma: no cover - tolerate hand-edited files
                continue
            if not result.title:
                continue
            key = self._key(result)
            if key in existing_keys or key in seen_keys:
                continue
            seen_keys.add(key)
            additions.append(result)
        if not additions:
            return 0
        additions = additions[: self.limit]
        self.items = (additions + self.items)[: self.limit]
        self.save()
        return len(additions)

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 1,
                "items": [item.to_dict() for item in self.items],
            }
            self.path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("failed to save recognition history: %s", exc)
