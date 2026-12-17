"""Read/write Stellaris' ``dlc_load.json`` profile.

The file is the game's actual load-order source of truth:

* ``disabled_dlcs`` is a *blacklist* of ``dlc/<folder>/<file>.dlc`` paths.
* ``enabled_mods`` is a *whitelist* of ``mod/<name>.mod`` paths.

This class preserves unknown keys and unrelated entries, writes atomically,
and keeps a ``.bak`` copy before the first write of each session.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from pathlib import Path


class ProfileError(RuntimeError):
    pass


def _norm(value: str) -> str:
    text = str(value).strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


class LoadProfile:
    FILENAME = "dlc_load.json"

    def __init__(self, game_data_dir: Path | str):
        self.game_data_dir = Path(game_data_dir)
        self.path = self.game_data_dir / self.FILENAME
        self.disabled_dlcs: list[str] = []
        self.enabled_mods: list[str] = []
        self.extras: dict[str, object] = {}
        self.loaded = False
        self.last_error: str | None = None
        self._backed_up = False
        self.reload()

    # ------------------------------------------------------------------ read
    def reload(self) -> None:
        self.disabled_dlcs = []
        self.enabled_mods = []
        self.extras = {}
        self.last_error = None
        if not self.path.is_file():
            self.loaded = True
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            self.loaded = False
            self.last_error = f"配置文件无法解析：{exc}"
            return
        if not isinstance(raw, dict):
            self.loaded = False
            self.last_error = "配置文件格式错误（应为 JSON 对象）"
            return
        disabled = raw.get("disabled_dlcs", [])
        enabled = raw.get("enabled_mods", [])
        self.disabled_dlcs = [_norm(x) for x in disabled] if isinstance(disabled, list) else []
        self.enabled_mods = [_norm(x) for x in enabled] if isinstance(enabled, list) else []
        self.extras = {
            k: v for k, v in raw.items() if k not in ("disabled_dlcs", "enabled_mods")
        }
        self.loaded = True

    # ----------------------------------------------------------------- checks
    def is_dlc_disabled(self, relative_dlc_path: str) -> bool:
        target = _norm(relative_dlc_path).casefold()
        return any(_norm(item).casefold() == target for item in self.disabled_dlcs)

    def is_mod_enabled(self, relative_mod_path: str) -> bool:
        target = _norm(relative_mod_path).casefold()
        return any(_norm(item).casefold() == target for item in self.enabled_mods)

    # ---------------------------------------------------------------- mutate
    def set_dlc_enabled(self, relative_dlc_path: str, enabled: bool) -> bool:
        target = _norm(relative_dlc_path)
        folded = target.casefold()
        before = list(self.disabled_dlcs)
        self.disabled_dlcs = [
            item for item in self.disabled_dlcs if _norm(item).casefold() != folded
        ]
        if not enabled:
            self.disabled_dlcs.append(target)
        return before != self.disabled_dlcs

    def set_all_dlcs(self, relative_paths: list[str], enabled: bool) -> bool:
        paths = [_norm(item) for item in relative_paths if item]
        folded = {item.casefold() for item in paths}
        before = list(self.disabled_dlcs)
        if enabled:
            self.disabled_dlcs = [
                item for item in self.disabled_dlcs if _norm(item).casefold() not in folded
            ]
        else:
            existing = {_norm(item).casefold() for item in self.disabled_dlcs}
            for item in paths:
                if item.casefold() not in existing:
                    self.disabled_dlcs.append(item)
        return before != self.disabled_dlcs

    def set_mod_enabled(self, relative_mod_path: str, enabled: bool) -> bool:
        target = _norm(relative_mod_path)
        folded = target.casefold()
        before = list(self.enabled_mods)
        self.enabled_mods = [
            item for item in self.enabled_mods if _norm(item).casefold() != folded
        ]
        if enabled:
            self.enabled_mods.append(target)
        return before != self.enabled_mods

    # ------------------------------------------------------------------ save
    def save(self) -> None:
        if not self.loaded and self.path.exists():
            # Keep the broken file so the user can recover it manually.
            backup = self.path.with_suffix(
                self.path.suffix + f".corrupt-{time.strftime('%Y%m%d-%H%M%S')}"
            )
            try:
                shutil.copy2(self.path, backup)
            except OSError:
                pass
        if not self._backed_up and self.path.is_file():
            try:
                shutil.copy2(self.path, self.path.with_suffix(self.path.suffix + ".bak"))
                self._backed_up = True
            except OSError:
                pass

        data: dict[str, object] = {
            "disabled_dlcs": list(self.disabled_dlcs),
            "enabled_mods": list(self.enabled_mods),
        }
        for key, value in self.extras.items():
            data.setdefault(key, value)

        self.game_data_dir.mkdir(parents=True, exist_ok=True)
        try:
            fd, tmp = tempfile.mkstemp(
                prefix=".dlc_load-", suffix=".tmp", dir=str(self.game_data_dir)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp, self.path)
        except OSError as exc:
            raise ProfileError(f"无法写入 dlc_load.json：{exc}") from exc
        self.loaded = True

    # ------------------------------------------------------------------ misc
    def backup_path(self) -> Path:
        return self.path.with_suffix(self.path.suffix + ".bak")

    def as_dict(self) -> dict[str, object]:
        return {
            "disabled_dlcs": list(self.disabled_dlcs),
            "enabled_mods": list(self.enabled_mods),
        }
