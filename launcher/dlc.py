"""DLC discovery, metadata enrichment and the bundled store catalogue."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .game import GameInstall
from .paths import resource_path
from .profile import LoadProfile

# Official (or widely used) Simplified-Chinese names for DLC whose Steam page
# does not expose a Chinese name.  Online Steam metadata wins when present.
CURATED_ZH: dict[str, str] = {
    "447680": "统治象征",
    "447683": "蛛形类肖像包",
    "447681": "Paradox 账号注册奖励",
    "498870": "植物类物种包",
    "462720": "虚空生物肖像包",
    "518910": "利维坦故事包",
    "554350": "地平线信号",
    "553280": "乌托邦",
    "633310": "周年纪念肖像",
    "642750": "合成黎明故事包",
    "716670": "天启",
    "756010": "人形类物种包",
    "844810": "遥远群星故事包",
    "944290": "巨型企业",
    "1045980": "远古遗物故事包",
    "1140000": "岩石类物种包",
    "1140001": "联邦",
    "1341520": "死灵类物种包",
    "1522090": "复仇女神",
    "1749080": "水生类物种包",
    "1889490": "霸主",
    "2115770": "毒物类物种包",
    "2277860": "第一次接触故事包",
    "2380030": "银河典范",
    "2534090": "星界位面",
    "2840100": "机械时代",
    "2863060": "宇宙风暴",
    "2863080": "博物天枢",
    "2863180": "瑞克方块肖像",
    "3417840": "生物起源",
    "3417850": "帷幕之影",
    "3283220": "炼狱物种包",
    "3417860": "观星者肖像",
    "4241420": "游牧者",
    "4241440": "意志",
    "4241410": "蒸汽维普拉肖像",
}

CATEGORY_LABELS = {
    "expansion": "资料片",
    "story_pack": "故事包",
    "species_pack": "物种包",
    "content_pack": "内容包",
    "music_pack": "音乐包",
    "soundtrack": "音乐包",
    "portrait_pack": "肖像包",
}

CATEGORY_FILTERS = ("全部", "资料片", "故事包", "物种包", "其他")


@dataclass
class DLC:
    key: str
    dir_name: str
    name: str
    name_en: str
    steam_id: str
    category: str
    category_label: str
    dlc_rel_path: str
    zip_rel_path: str
    thumbnail: Path | None
    enabled: bool
    show: bool = False
    affects_gameplay: bool = True
    description: str = ""
    details: str = ""
    header_image: str = ""
    release_date: str = ""
    store_url: str = ""
    recommendations: list[str] = field(default_factory=list)
    translated_name: str = ""
    translated_description: str = ""
    translated_details: str = ""
    translation_lang: str = ""

    def localized_name(self, target: str = "") -> str:
        if self.translated_name and (not target or self.translation_lang == target):
            return self.translated_name
        return self.name

    def localized_description(self, target: str = "") -> str:
        if self.translated_description and (not target or self.translation_lang == target):
            return self.translated_description
        return self.description

    def localized_details(self, target: str = "") -> str:
        if self.translated_details and (not target or self.translation_lang == target):
            return self.translated_details
        return self.details

    def has_translation(self, target: str = "") -> bool:
        return bool(
            (self.translated_name or self.translated_description or self.translated_details)
            and (not target or self.translation_lang == target)
        )

    @property
    def sort_key(self) -> tuple[int, str]:
        match = re.search(r"(\d+)", self.key)
        return (int(match.group(1)) if match else 999, self.dir_name)

    @property
    def category_group(self) -> str:
        if self.category in ("expansion",):
            return "资料片"
        if self.category == "story_pack":
            return "故事包"
        if self.category == "species_pack":
            return "物种包"
        return "其他"

    @property
    def is_major(self) -> bool:
        return self.category == "expansion"


def _parse_simple_dlc(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value.startswith('"') and '"' in value[1:]:
            value = value[1 : value.find('"', 1)]
        else:
            value = value.split("#", 1)[0].strip()
        values[key.strip()] = value
    return values


def parse_dlc_info(path: Path) -> dict[str, dict]:
    """Parse ``dlc_metadata/dlc_info.txt`` for show/gameplay/recommendations."""
    result: dict[str, dict] = {}
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return result
    for match in re.finditer(r"(?m)^\s*(dlc\d+)\s*=\s*\{", text):
        key = match.group(1)
        start = match.end() - 1
        depth = 0
        i = start
        in_string = False
        while i < len(text):
            ch = text[i]
            if ch == '"' and (i == 0 or text[i - 1] != "\\"):
                in_string = not in_string
            elif not in_string:
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
            i += 1
        block = text[start + 1 : i]

        def grab(name: str, default: str = "") -> str:
            m = re.search(rf"\b{name}\s*=\s*\"?([^\"\n#]*)\"?", block)
            return m.group(1).strip() if m else default

        recs: list[str] = []
        rec_match = re.search(r"recommendations\s*=\s*\{([^}]*)\}", block)
        if rec_match:
            recs = re.findall(r"dlc\d+", rec_match.group(1))
        result[key] = {
            "name": grab("name"),
            "steam_id": grab("steam_id"),
            "show": grab("show", "no").lower() == "yes",
            "affects_gameplay": grab("affects_gameplay", "yes").lower() == "yes",
            "recommendations": recs,
        }
    return result


class DlcCatalog:
    """Bundled catalogue + per-user cache refreshed from the Steam store."""

    def __init__(self, cache_path: Path | None = None):
        self.bundled_path = resource_path("assets", "dlc_catalog.json")
        self.cache_path = cache_path
        self.items: dict[str, dict] = {}
        self.cache_updated_at: float = 0.0
        self._load()

    def _load(self) -> None:
        bundled: dict = {}
        try:
            raw = json.loads(self.bundled_path.read_text(encoding="utf-8"))
            bundled = raw.get("items", {}) if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            bundled = {}
        cached: dict = {}
        if self.cache_path and self.cache_path.is_file():
            try:
                raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
                cached = raw.get("items", {}) if isinstance(raw, dict) else {}
                self.cache_updated_at = float(raw.get("updated_at", 0) or 0)
            except (OSError, ValueError):
                cached = {}
        self.items = {str(k): dict(v) for k, v in bundled.items() if isinstance(v, dict)}
        for key, value in cached.items():
            if isinstance(value, dict):
                self.items.setdefault(str(key), {}).update(value)

    def get(self, steam_id: str) -> dict:
        return self.items.get(str(steam_id), {})

    def known(self) -> Iterable[str]:
        return self.items.keys()

    def update(self, new_items: dict[str, dict]) -> None:
        for key, value in new_items.items():
            if isinstance(value, dict):
                self.items.setdefault(str(key), {}).update(value)
        self.cache_updated_at = __import__("time").time()

    def save_cache(self) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"updated_at": self.cache_updated_at, "items": self.items}
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.cache_path)
        except OSError:
            pass

    def display_name(self, steam_id: str, english: str) -> str:
        item = self.get(steam_id)
        name = str(item.get("name_zh") or item.get("name") or "").strip()
        name = re.sub(r"^Stellaris\s*[:：-]\s*", "", name, flags=re.I).strip()
        if name and _has_cjk(name):
            return name
        curated = CURATED_ZH.get(str(steam_id))
        if curated:
            return curated
        return english


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def scan_dlcs(
    game: GameInstall,
    profile: LoadProfile,
    catalog: DlcCatalog | None = None,
) -> list[DLC]:
    catalog = catalog or DlcCatalog()
    info = parse_dlc_info(game.path / "dlc_metadata" / "dlc_info.txt")
    detected: list[DLC] = []
    root = game.dlc_dir
    if not root.is_dir():
        return detected
    for folder in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not folder.is_dir():
            continue
        dlc_files = sorted(folder.glob("*.dlc"))
        if not dlc_files:
            continue
        dlc_file = dlc_files[0]
        try:
            values = _parse_simple_dlc(dlc_file.read_text(encoding="utf-8-sig", errors="replace"))
        except OSError:
            continue
        key = str(values.get("key") or "").strip()
        if not key:
            match = re.match(r"dlc(\d+)", folder.name)
            key = f"dlc{match.group(1)}" if match else folder.name
        steam_id = str(values.get("steam_id", "")).strip()
        local_name = str(values.get("name", "")).strip() or folder.name
        meta = info.get(key, {})
        category = str(values.get("category", "")).strip().lower() or "content_pack"
        meta_show = bool(meta.get("show", False))
        store = catalog.get(steam_id)
        name_zh = catalog.display_name(steam_id, local_name)
        rel = dlc_file.relative_to(game.path).as_posix()
        zip_path = str(values.get("archive", "")).strip()
        if not zip_path:
            zips = list(folder.glob("*.zip"))
            zip_path = zips[0].relative_to(game.path).as_posix() if zips else ""
        thumb = folder / "thumbnail.png"
        detected.append(
            DLC(
                key=key,
                dir_name=folder.name,
                name=name_zh,
                name_en=local_name,
                steam_id=steam_id,
                category=category,
                category_label=CATEGORY_LABELS.get(category, "内容"),
                dlc_rel_path=rel,
                zip_rel_path=zip_path,
                thumbnail=thumb if thumb.is_file() else None,
                enabled=not profile.is_dlc_disabled(rel),
                show=meta_show,
                affects_gameplay=bool(meta.get("affects_gameplay", category != "content_pack")),
                description=str(store.get("short_description") or "").strip(),
                details=str(store.get("details") or store.get("short_description") or "").strip(),
                header_image=str(store.get("header_image") or "").strip(),
                release_date=str(store.get("release_date") or "").strip(),
                store_url=(
                    f"https://store.steampowered.com/app/{steam_id}/" if steam_id else ""
                ),
                recommendations=list(meta.get("recommendations", []) or []),
            )
        )
    detected.sort(key=lambda d: d.sort_key)
    return detected


def summary(dlcs: list[DLC]) -> dict[str, int]:
    enabled = sum(1 for d in dlcs if d.enabled)
    return {
        "total": len(dlcs),
        "enabled": enabled,
        "disabled": len(dlcs) - enabled,
        "major": sum(1 for d in dlcs if d.is_major),
    }
