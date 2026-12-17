"""Readable web-page extraction for the Discover page."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from html.parser import HTMLParser

from ..constants import TTL_WEB_PAGE
from .http import FetchResult, HttpClient, HttpError

SKIP_TAGS = {"script", "style", "noscript", "svg", "canvas", "nav", "footer", "aside", "form"}
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "li", "blockquote", "pre", "td", "div", "section"}


@dataclass
class Page:
    url: str
    title: str
    description: str
    text: str
    site: str
    cached: bool = False

    @property
    def word_count(self) -> int:
        return len(self.text.split())


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.description = ""
        self.blocks: list[str] = []
        self._buffer: list[str] = []
        self._in_title = False
        self._skip_depth = 0
        self._skip_tag = ""
        self._in_body = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "meta":
            attrs_dict = {k.lower(): (v or "") for k, v in attrs}
            name = (attrs_dict.get("name") or attrs_dict.get("property") or "").lower()
            if name in ("description", "og:description") and not self.description:
                self.description = attrs_dict.get("content", "")
            return
        if tag == "title":
            self._in_title = True
            return
        if tag == "body":
            self._in_body = True
            return
        if self._skip_depth:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        if tag in SKIP_TAGS:
            self._skip_tag = tag
            self._skip_depth = 1
            return
        if tag in BLOCK_TAGS:
            self._flush()
        if tag == "br":
            self._buffer.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
            return
        if self._skip_depth and tag == self._skip_tag:
            self._skip_depth -= 1
            if self._skip_depth == 0:
                self._skip_tag = ""
            return
        if tag in BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
            return
        if self._skip_depth or not self._in_body:
            return
        if data.strip():
            self._buffer.append(data)

    def _flush(self) -> None:
        if not self._buffer:
            return
        text = re.sub(r"[ \t\r\f\v]+", " ", "".join(self._buffer)).strip()
        text = re.sub(r"\n{2,}", "\n", text)
        if len(text) >= 2:
            self.blocks.append(text)
        self._buffer = []

    def close(self) -> None:
        self._flush()
        super().close()


def _host(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        return (parsed.hostname or "").removeprefix("www.")
    except ValueError:
        return ""


class WebReader:
    def __init__(self, http: HttpClient):
        self.http = http

    def fetch(self, url: str) -> Page:
        url = url.strip()
        if not re.match(r"^https?://", url, re.I):
            url = "https://" + url
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise HttpError("请输入有效的 http(s) 网页地址。")
        result: FetchResult = self.http.get_text(
            url,
            ttl=TTL_WEB_PAGE,
            headers={"Accept": "text/html,application/xhtml+xml,text/plain;q=0.8,*/*;q=0.5"},
        )
        text = result.text
        if "<html" not in text[:5000].lower() and "<!doctype" not in text[:200].lower():
            # Plain text/Markdown/JSON: keep as-is.
            body = re.sub(r"\n{3,}", "\n\n", text).strip()
            return Page(
                url=result.url,
                title=parsed.hostname or url,
                description="",
                text=body[:100000],
                site=_host(result.url),
                cached=result.from_cache,
            )
        parser = _Extractor()
        try:
            parser.feed(text)
            parser.close()
        except Exception:
            pass
        title = " ".join(parser.title.split()).strip() or (_host(url) or url)
        description = " ".join(parser.description.split()).strip()
        body = "\n\n".join(parser.blocks).strip()
        # Drop repeated navigation-ish lines that survived extraction.
        lines: list[str] = []
        seen: set[str] = set()
        for line in body.splitlines():
            key = line.strip().casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            lines.append(line.strip())
        return Page(
            url=result.url,
            title=title[:180],
            description=description[:500],
            text="\n\n".join(lines)[:100000],
            site=_host(result.url),
            cached=result.from_cache,
        )


SITES = [
    ("Steam 创意工坊", "https://steamcommunity.com/app/281990/workshop/", "浏览、订阅玩家 MOD"),
    ("Paradox 官方 MOD", "https://mods.paradoxplaza.com/games/stellaris", "官方 MOD 平台"),
    ("Stellaris Wiki", "https://stellaris.paradoxwikis.com/Stellaris_Wiki", "版本、机制与攻略"),
    ("GitHub Stellaris", "https://github.com/topics/stellaris-mod", "开源 MOD 与工具"),
    ("Reddit", "https://www.reddit.com/r/Stellaris/", "社区讨论与推荐"),
    ("Nexus Mods", "https://www.nexusmods.com/stellaris", "综合 MOD 站"),
]
