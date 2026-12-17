"""Steam store metadata, news and (optional) workshop search."""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from ..constants import (
    STEAM_APPID,
    STEAM_NEWS_URL,
    STEAM_STORE_URL,
    STEAM_WORKSHOP_API,
    TTL_STEAM_NEWS,
    TTL_STEAM_STORE,
)
from .http import HttpClient, HttpError, NetworkError


@dataclass
class StoreInfo:
    steam_id: str
    name: str
    short_description: str
    details: str
    header_image: str
    release_date: str


@dataclass
class NewsItem:
    title: str
    url: str
    date: int
    contents: str
    feed: str = ""

    @property
    def date_text(self) -> str:
        try:
            return datetime.fromtimestamp(self.date).strftime("%Y-%m-%d")
        except (OSError, ValueError, OverflowError):
            return ""


@dataclass
class WorkshopItem:
    publishedfileid: str
    title: str
    description: str
    creator: str
    subscriptions: int
    file_size: int
    time_updated: int
    preview_url: str = ""

    @property
    def url(self) -> str:
        return f"https://steamcommunity.com/sharedfiles/filedetails/?id={self.publishedfileid}"

    @property
    def size_text(self) -> str:
        from ..paths import human_bytes

        return human_bytes(self.file_size) if self.file_size else "大小未知"

    @property
    def updated_text(self) -> str:
        if not self.time_updated:
            return ""
        try:
            return datetime.fromtimestamp(self.time_updated).strftime("%Y-%m-%d")
        except (OSError, ValueError, OverflowError):
            return ""


def _strip(value: str) -> str:
    text = html.unescape(value or "")
    text = re.sub(r"\[/?(?:b|i|u|url|img|h1|h2|h3|list|\*)[^\]]*\]", "", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


class SteamClient:
    def __init__(self, http: HttpClient, api_key: str = ""):
        self.http = http
        self.api_key = api_key.strip()

    def store_info(self, steam_id: str, *, language: str = "schinese") -> StoreInfo | None:
        result = self.http.get_json(
            STEAM_STORE_URL,
            ttl=TTL_STEAM_STORE,
            params={"appids": str(steam_id), "l": language, "cc": "CN"},
        )
        data = result.data if isinstance(result.data, dict) else {}
        entry = data.get(str(steam_id)) or {}
        if not isinstance(entry, dict) or not entry.get("success"):
            return None
        details = entry.get("data") or {}
        if not isinstance(details, dict):
            return None
        return StoreInfo(
            steam_id=str(steam_id),
            name=str(details.get("name") or ""),
            short_description=_strip(str(details.get("short_description") or "")),
            details=_strip(str(details.get("detailed_description") or ""))[:8000],
            header_image=str(details.get("header_image") or ""),
            release_date=str((details.get("release_date") or {}).get("date") or ""),
        )

    def refresh_catalog(
        self,
        steam_ids: Iterable[str],
        *,
        progress=None,
        delay: float = 0.25,
    ) -> dict[str, dict]:
        updated: dict[str, dict] = {}
        ids = [str(i) for i in steam_ids if str(i).strip()]
        for index, steam_id in enumerate(ids):
            if progress:
                progress(index + 1, len(ids), steam_id)
            info = self.store_info(steam_id)
            if info:
                updated[steam_id] = {
                    "steam_id": info.steam_id,
                    "name_en": info.name,
                    "short_description": info.short_description,
                    "details": info.details,
                    "header_image": info.header_image,
                    "release_date": info.release_date,
                }
            if delay:
                time.sleep(delay)
        return updated

    def news(self, count: int = 6, maxlength: int = 600) -> list[NewsItem]:
        return self.news_result(count, maxlength)[0]

    def news_result(self, count: int = 6, maxlength: int = 600, *,
                    refresh: bool = False) -> tuple[list[NewsItem], str]:
        """Retry a transient failure once. A stale response is clearly labelled."""
        options = dict(
            ttl=0 if refresh else TTL_STEAM_NEWS,
            params={
                "appid": STEAM_APPID,
                "count": max(1, min(count, 20)),
                "maxlength": max(100, maxlength),
                "format": "json",
            },
        )
        try:
            result = self.http.get_json(STEAM_NEWS_URL, **options)
        except HttpError as exc:
            if not isinstance(exc, NetworkError) and exc.status not in (502, 503, 504):
                raise
            time.sleep(0.6)
            result = self.http.get_json(STEAM_NEWS_URL, **options)
        data = result.data if isinstance(result.data, dict) else {}
        appnews = data.get("appnews") or {}
        if not isinstance(appnews, dict) or not isinstance(appnews.get("newsitems"), list):
            raise HttpError("Steam 新闻响应缺少条目")
        items: list[NewsItem] = []
        for item in appnews.get("newsitems") or []:
            if not isinstance(item, dict):
                continue
            items.append(
                NewsItem(
                    title=_strip(str(item.get("title") or "未命名公告")),
                    url=str(item.get("url") or ""),
                    date=int(item.get("date", 0) or 0),
                    contents=_strip(str(item.get("contents") or "")),
                    feed=str(item.get("feedname") or ""),
                )
            )
        source = "更新失败 · 显示缓存" if result.stale else ("本地缓存" if result.cached else "STEAM NEWS")
        return items, source

    def workshop_search(self, query: str, *, page: int = 1, per_page: int = 16) -> list[WorkshopItem]:
        if not self.api_key:
            raise HttpError(
                "Steam 创意工坊搜索需要在设置中填写 Steam Web API Key。"
                "也可以直接在浏览器打开创意工坊搜索页。"
            )
        result = self.http.get_json(
            STEAM_WORKSHOP_API,
            cache=False,  # Never persist URLs containing the Steam key.
            params={
                "key": self.api_key,
                "appid": STEAM_APPID,
                "search_text": query,
                "numperpage": max(1, min(per_page, 30)),
                "page": max(page, 1),
                "return_short_description": "true",
                "return_previews": "true",
            },
        )
        data = result.data if isinstance(result.data, dict) else {}
        response = data.get("response") or {}
        details = response.get("publishedfiledetails") or []
        return [_parse_workshop(item) for item in details if isinstance(item, dict)]

    def workshop_details(self, ids: Iterable[str]) -> list[WorkshopItem]:
        id_list = [str(i) for i in ids if str(i).isdigit()]
        if not id_list:
            return []
        fields: dict[str, object] = {"itemcount": len(id_list)}
        for index, item_id in enumerate(id_list):
            fields[f"publishedfileids[{index}]"] = item_id
        result = self.http.post_json(
            "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/",
            fields,
        )
        data = result.data if isinstance(result.data, dict) else {}
        response = data.get("response") or {}
        return [
            _parse_workshop(item)
            for item in (response.get("publishedfiledetails") or [])
            if isinstance(item, dict)
        ]


def _parse_workshop(item: dict) -> WorkshopItem:
    try:
        size = int(item.get("file_size", 0) or 0)
    except (TypeError, ValueError):
        size = 0
    try:
        updated = int(item.get("time_updated", 0) or 0)
    except (TypeError, ValueError):
        updated = 0
    try:
        subs = int(item.get("subscriptions", 0) or 0)
    except (TypeError, ValueError):
        subs = 0
    return WorkshopItem(
        publishedfileid=str(item.get("publishedfileid") or ""),
        title=_strip(str(item.get("title") or "未命名工坊项目")),
        description=_strip(str(item.get("short_description") or item.get("description") or "")),
        creator=str(item.get("creator") or ""),
        subscriptions=subs,
        file_size=size,
        time_updated=updated,
        preview_url=str(item.get("preview_url") or ""),
    )
