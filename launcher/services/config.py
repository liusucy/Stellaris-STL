"""User preferences persisted as JSON under the launcher home directory."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..paths import config_path
from .ai_env import deepseek


@dataclass
class Settings:
    github_token: str = ""
    steam_api_key: str = ""
    proxy: str = ""
    game_path: str = ""
    docs_path: str = ""
    skip_launcher: bool = True
    ask_launch_options: bool = False
    extra_args: str = ""
    last_page: int = 0
    window_geometry: str = ""
    check_on_start: bool = True
    translate_enabled: bool = True
    translate_auto_detail: bool = True
    translate_auto_reader: bool = False
    translate_target: str = "zh-CN"
    translate_provider: str = "mymemory"
    translate_endpoint: str = ""
    translate_api_key: str = ""
    ai_provider: str = "openai"
    ai_endpoint: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-5.4-mini"
    ai_api_key: str = ""
    ai_record_qa: bool = True
    wallpaper: str = "classic"
    wallpaper_file: str = ""
    wallpaper_brightness: int = 70

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        known = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in known}
        defaults = cls()
        for key, value in clean.items():
            default = getattr(defaults, key)
            if isinstance(default, bool) and not isinstance(value, bool):
                continue
            if isinstance(default, str) and not isinstance(value, str):
                continue
            if isinstance(default, int) and not isinstance(value, int):
                continue
            setattr(defaults, key, value)
        if (deepseek(defaults.ai_provider, defaults.ai_endpoint)
                and defaults.ai_model.strip() == "deepseek-v4.1-flash"):
            defaults.ai_model = "deepseek-flash"
        return defaults

    def to_dict(self) -> dict:
        return asdict(self)


class ConfigStore:
    def __init__(self, path: Path | None = None):
        self.path = path or config_path()
        self.settings = self.load()

    def load(self) -> Settings:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return Settings()
        if not isinstance(data, dict):
            return Settings()
        return Settings.from_dict(data)

    def save(self, settings: Settings | None = None) -> None:
        if settings is not None:
            self.settings = settings
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(self.settings.to_dict(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp, self.path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
