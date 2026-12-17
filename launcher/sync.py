"""Cross-launch game/DLC state used to follow game updates."""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from .dlc import DLC
from .game import GameInstall


@dataclass
class ChangeReport:
    version_changed: bool = False
    old_version: str = ""
    new_version: str = ""
    added_dlcs: list[str] = field(default_factory=list)
    removed_dlcs: list[str] = field(default_factory=list)
    first_run: bool = False
    recorded_at: str = ""

    @property
    def has_changes(self) -> bool:
        return bool(
            self.version_changed or self.added_dlcs or self.removed_dlcs
        )

    def headline(self) -> str:
        if self.first_run:
            return "首次启动：已建立版本与 DLC 档案"
        parts: list[str] = []
        if self.version_changed:
            parts.append(f"游戏版本 {self.old_version or '未知'} → {self.new_version}")
        if self.added_dlcs:
            parts.append(f"新增 {len(self.added_dlcs)} 个 DLC")
        if self.removed_dlcs:
            parts.append(f"移除 {len(self.removed_dlcs)} 个 DLC")
        return " · ".join(parts) or "版本与 DLC 无变化"


class StateStore:
    def __init__(self, path: Path):
        self.path = path
        self.data: dict = {}
        self.load()

    def load(self) -> None:
        self.data = {}
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data = raw
        except (OSError, ValueError):
            self.data = {}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd, tmp = tempfile.mkstemp(
                prefix=".state-", suffix=".tmp", dir=str(self.path.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp, self.path)
        except OSError:
            pass


def compare(
    game: GameInstall,
    dlcs: list[DLC],
    store: StateStore,
    *,
    record: bool = True,
) -> ChangeReport:
    """Compare live install with the last recorded snapshot, optionally record it."""
    current_keys = sorted({d.key for d in dlcs})
    previous = store.data if isinstance(store.data, dict) else {}
    previous_keys = sorted(set(previous.get("dlc_keys", []) or []))
    report = ChangeReport(
        old_version=str(previous.get("game_version", "") or ""),
        new_version=game.version,
        recorded_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
    )
    if not previous:
        report.first_run = True
    else:
        report.version_changed = bool(
            report.old_version and report.new_version != report.old_version
        )
        report.added_dlcs = sorted(set(current_keys) - set(previous_keys))
        report.removed_dlcs = sorted(set(previous_keys) - set(current_keys))
    if record:
        store.data = {
            "schema": 1,
            "game_version": game.version,
            "game_name": game.version_name,
            "buildid": game.buildid,
            "dlc_keys": current_keys,
            "dlc_count": len(dlcs),
            "recorded_at": report.recorded_at,
            "path": str(game.path),
        }
        store.save()
    return report
