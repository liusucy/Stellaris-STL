"""Stellaris Wiki search and page reading for the guide browser."""

from __future__ import annotations

import html
import re
import urllib.parse
from dataclasses import dataclass
from html.parser import HTMLParser

from ..constants import STELLARIS_WIKI_API, TTL_GUIDE_SEARCH, TTL_WEB_PAGE
from .http import HttpClient, HttpError
from .web import Page, WebReader

WIKI_ROOT = "https://stellaris.paradoxwikis.com/"
WIKI_HOST = "stellaris.paradoxwikis.com"


class GuideError(RuntimeError):
    """A user-facing guide search/read error."""


@dataclass
class GuideResult:
    title: str
    url: str
    snippet: str
    source: str = "Stellaris Wiki"
    wordcount: int = 0
    pageid: int = 0


GUIDE_TOPICS: tuple[dict[str, str], ...] = (
    {
        "title": "新手指南",
        "query": "Beginner's guide",
        "description": "开局设置、第一座殖民地和早期节奏",
    },
    {
        "title": "帝国规模",
        "query": "Empire size",
        "description": "规模惩罚、行政容量与扩张取舍",
    },
    {
        "title": "舰船设计",
        "query": "Ship designer",
        "description": "武器、防御、舰船角色与克制",
    },
    {
        "title": "科技研究",
        "query": "Technology",
        "description": "科技树、研究选项与科技权重",
    },
    {
        "title": "传统与飞升",
        "query": "Traditions",
        "description": "传统树、飞升天赋与长期规划",
    },
    {
        "title": "战争与宣称",
        "query": "Warfare",
        "description": "宣称、战争目标、占领与和平",
    },
)

EXTERNAL_GUIDES: tuple[tuple[str, str, str], ...] = (
    ("Steam 社区攻略", "https://steamcommunity.com/app/281990/guides/", "玩家流派与战报"),
    ("中文社区 Wiki", "https://wiki.biligame.com/stellaris/", "中文资料与版本条目"),
    ("Stellaris Wiki", WIKI_ROOT, "官方机制与数据"),
    ("Reddit Stellaris", "https://www.reddit.com/r/Stellaris/", "社区讨论与问答"),
)


def build_wiki_url(title: str) -> str:
    slug = (title or "").strip().replace(" ", "_")
    return WIKI_ROOT + urllib.parse.quote(slug, safe="()'!,:;_-")


_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


def clean_snippet(value: str) -> str:
    text = html.unescape(value or "")
    text = _TAG_RE.sub(" ", text)
    text = re.sub(
        r"Error creating thumbnail:\s*(?:File missing|File not found|Error)[^\w]*",
        " ",
        text,
        flags=re.I,
    )
    return _SPACE_RE.sub(" ", text).strip()


_SKIP_CLASSES = {
    "navbox",
    "toc",
    "mw-editsection",
    "reference",
    "noprint",
    "stellaris-outliner",
    "catlinks",
    "printfooter",
    "mw-jump-link",
    "mw-hidden-catlinks",
    "ambox",
    "metadata",
    "sistersitebox",
    "mbox",
}
_ARTICLE_BLOCKS = {
    "p",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "li",
    "blockquote",
    "pre",
    "div",
    "section",
    "tr",
}
class _ArticleExtractor(HTMLParser):
    """Plain text from MediaWiki ``action=parse`` HTML.

    The API response already excludes the site chrome; this parser also drops
    infobox-style navigation, edit links, reference markers and navboxes so a
    reader sees the article rather than wiki furniture.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._buffer: list[str] = []
        self._skip_depth = 0
        self._skip_tag = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._skip_depth:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        classes: set[str] = set()
        for key, value in attrs:
            if key.lower() == "class" and value:
                classes.update(part.lower() for part in value.split())
        if tag in {"script", "style", "noscript", "sup"} or (classes & _SKIP_CLASSES):
            self._skip_tag = tag
            self._skip_depth = 1
            return
        if tag in _ARTICLE_BLOCKS:
            self._flush()
        if tag in {"br", "hr"}:
            self._buffer.append("\n")
        if tag in {"td", "th"}:
            self._buffer.append(" ")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._skip_depth and tag == self._skip_tag:
            self._skip_depth -= 1
            if self._skip_depth == 0:
                self._skip_tag = ""
            return
        if tag in _ARTICLE_BLOCKS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if not self._skip_depth and data.strip():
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

    def text(self) -> str:
        return "\n\n".join(self.blocks).strip()


def article_text(fragment: str) -> str:
    parser = _ArticleExtractor()
    try:
        parser.feed("<html><body>" + fragment + "</body></html>")
        parser.close()
    except Exception:  # noqa: BLE001 - malformed remote HTML should not crash the app
        pass
    return parser.text()


class GuideClient:
    def __init__(self, http: HttpClient, web: WebReader | None = None):
        self.http = http
        self.web = web or WebReader(http)

    def search(self, query: str, *, limit: int = 8) -> list[GuideResult]:
        query = (query or "").strip()
        if not query:
            return []
        params = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srnamespace": 0,
            "srlimit": max(1, min(int(limit), 20)),
            "srprop": "snippet|wordcount",
            "format": "json",
            "utf8": 1,
        }
        try:
            result = self.http.get_json(
                STELLARIS_WIKI_API, ttl=TTL_GUIDE_SEARCH, params=params
            )
        except HttpError as exc:
            raise GuideError(f"Wiki 搜索失败：{exc}") from exc
        data = result.data
        if not isinstance(data, dict):
            raise GuideError("Wiki 返回了无法识别的数据。")
        error = data.get("error")
        if isinstance(error, dict):
            raise GuideError(f"Wiki 搜索失败：{error.get('info') or error.get('code')}")
        search = data.get("query", {}).get("search", [])
        if not isinstance(search, list):
            return []
        results: list[GuideResult] = []
        seen: set[str] = set()
        for item in search:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            url = build_wiki_url(title)
            if url in seen:
                continue
            seen.add(url)
            results.append(
                GuideResult(
                    title=title,
                    url=url,
                    snippet=clean_snippet(str(item.get("snippet") or "")),
                    wordcount=int(item.get("wordcount") or 0),
                    pageid=int(item.get("pageid") or 0),
                )
            )
        return results

    def fetch(self, url: str) -> Page:
        """Read a wiki page through the parse API, with a generic fallback."""
        parsed = urllib.parse.urlparse(url)
        if (parsed.hostname or "").removeprefix("www.") == WIKI_HOST:
            page = self._fetch_wiki_article(url, parsed)
            if page is not None:
                return page
        try:
            return self.web.fetch(url)
        except HttpError as exc:
            raise GuideError(f"读取攻略失败：{exc}") from exc

    def _fetch_wiki_article(self, url: str, parsed) -> Page | None:
        title = urllib.parse.unquote(parsed.path.lstrip("/")).replace("_", " ")
        if not title:
            return None
        params = {
            "action": "parse",
            "page": title,
            "prop": "text",
            "format": "json",
            "formatversion": 2,
            "disabletoc": 1,
            "redirects": 1,
        }
        try:
            result = self.http.get_json(
                STELLARIS_WIKI_API, ttl=TTL_WEB_PAGE, params=params
            )
        except HttpError:
            return None
        data = result.data
        if not isinstance(data, dict) or data.get("error"):
            return None
        payload = data.get("parse")
        if not isinstance(payload, dict):
            return None
        fragment = payload.get("text")
        if not isinstance(fragment, str):
            return None
        text = article_text(fragment)
        if len(text) < 200:
            return None
        page_title = str(payload.get("title") or title).strip()
        return Page(
            url=url,
            title=page_title,
            description="",
            text=text[:100000],
            site=WIKI_HOST,
            cached=result.from_cache,
        )


def external_search_links(query: str) -> list[tuple[str, str]]:
    query = (query or "").strip()
    quoted = urllib.parse.quote_plus(query)
    wiki_search = "https://wiki.biligame.com/stellaris/index.php?search=" + quoted
    reddit = (
        "https://www.reddit.com/r/Stellaris/search/?q="
        + quoted
        + "&restrict_sr=1&sort=relevance&t=all"
    )
    bilibili = "https://search.bilibili.com/all?keyword=" + urllib.parse.quote_plus(
        "Stellaris " + query
    )
    bing = "https://www.bing.com/search?q=" + urllib.parse.quote_plus(
        "Stellaris " + query + " 攻略"
    )
    if not query:
        return [
            ("Steam 攻略", "https://steamcommunity.com/app/281990/guides/"),
            ("中文 Wiki", "https://wiki.biligame.com/stellaris/"),
            ("Reddit", "https://www.reddit.com/r/Stellaris/"),
            ("浏览器搜索", "https://www.bing.com/search?q=Stellaris+guide"),
        ]
    return [
        ("Steam 攻略", "https://steamcommunity.com/app/281990/guides/"),
        ("中文 Wiki", wiki_search),
        ("Reddit", reddit),
        ("Bilibili", bilibili),
        ("浏览器搜索", bing),
    ]
