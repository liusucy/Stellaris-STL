"""Persist translated DLC/MOD metadata across launcher restarts."""

from __future__ import annotations

import json
import threading
from pathlib import Path


class TranslationStore:
    """A tiny JSON store: kind -> item key -> target language -> fields."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.items: dict[str, dict[str, dict[str, dict]]] = {
            "dlc": {},
            "mods": {},
        }
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for kind in ("dlc", "mods"):
            section = raw.get(kind)
            if not isinstance(section, dict):
                continue
            clean: dict[str, dict[str, dict]] = {}
            for key, languages in section.items():
                if isinstance(languages, dict):
                    clean[str(key)] = {
                        str(lang): fields
                        for lang, fields in languages.items()
                        if isinstance(fields, dict)
                    }
            self.items[kind] = clean

    def get(self, kind: str, key: str, target: str) -> dict:
        with self._lock:
            fields = self.items.get(kind, {}).get(str(key), {}).get(target, {})
            return dict(fields) if isinstance(fields, dict) else {}

    def set(self, kind: str, key: str, target: str, **fields) -> None:
        if kind not in self.items or not key or not target:
            return
        clean = {
            name: str(value).strip()
            for name, value in fields.items()
            if name in ("name", "description", "details") and value
        }
        if not clean:
            return
        with self._lock:
            entry = self.items[kind].setdefault(str(key), {}).setdefault(target, {})
            entry.update(clean)
            self._save_locked()

    def clear(self) -> None:
        with self._lock:
            self.items = {"dlc": {}, "mods": {}}
            self._save_locked()

    def _save_locked(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(
                json.dumps(self.items, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(self.path)
        except OSError:
            pass
