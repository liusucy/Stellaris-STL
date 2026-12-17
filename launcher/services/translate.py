"""Language detection and online translation with a local cache.

The launcher deliberately keeps translation optional and dependency-free:
the source language is detected locally, then text fragments are
translated through a public provider.  Every result is cached on disk, so
re-opening the same text can reuse completed translations.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .http import HttpClient, HttpError

MYMEMORY_URL = "https://api.mymemory.translated.net/get"
GOOGLE_URL = "https://translate.googleapis.com/translate_a/single"

# Keep this list in sync with the settings combo box.
LANGUAGES: dict[str, str] = {
    "zh-CN": "简体中文",
    "zh-TW": "繁體中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "ru": "Русский",
    "pt": "Português",
    "it": "Italiano",
    "pl": "Polski",
    "tr": "Türkçe",
}

PROVIDERS: dict[str, str] = {
    "mymemory": "MyMemory（免费，推荐）",
    "google": "Google Translate（可能需要代理）",
    "libretranslate": "LibreTranslate / 自建服务",
}

TARGET_ALIASES = {
    "zh": "zh-CN",
    "zh-cn": "zh-CN",
    "zh-hans": "zh-CN",
    "zh-tw": "zh-TW",
    "zh-hant": "zh-TW",
    "ja-jp": "ja",
    "ko-kr": "ko",
    "en-us": "en",
    "en-gb": "en",
    "pt-br": "pt",
}


class TranslateError(RuntimeError):
    pass


@dataclass
class Translation:
    text: str
    source: str = ""
    target: str = ""
    provider: str = ""
    cached: bool = False
    skipped: bool = False
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


# --------------------------------------------------------------------------- language


# Traditional-only characters.  A few hits are enough to distinguish a
# Traditional Chinese paragraph from a Simplified one; mixed text still keeps
# the Simplified default.
_TRADITIONAL = set(
    "這個們與為國學說時會來後裡麼沒還開關東車長門問間見覺"
    "讓給對從無書寫點電語讀聽買賣歲萬億廣臺灣"
)
_STOPWORDS: dict[str, set[str]] = {
    "en": {
        "the", "and", "of", "to", "in", "is", "for", "with", "this", "that",
        "you", "are", "from", "your", "will", "was", "have", "not", "can",
        "all", "but", "they", "their", "has", "been", "more", "when", "what",
        "a", "an", "as", "at", "by", "or", "on", "no", "so", "we", "it",
        "its", "our", "one", "two", "new", "into", "over", "after", "before",
        "these", "those", "than", "then", "there", "who", "why", "how",
    },
    "fr": {
        "le", "la", "les", "des", "une", "un", "et", "est", "pour", "dans",
        "avec", "vous", "nous", "sur", "pas", "que", "qui", "au", "aux",
        "ce", "cette", "sont", "plus", "mais", "comme", "leur", "ses",
    },
    "de": {
        "der", "die", "das", "und", "ist", "nicht", "mit", "für", "ein",
        "eine", "auf", "von", "zu", "den", "dem", "des", "sich", "auch",
        "werden", "wird", "sind", "aber", "bei", "aus", "als", "noch",
    },
    "es": {
        "el", "la", "los", "las", "de", "que", "y", "en", "un", "una",
        "para", "con", "por", "del", "se", "no", "es", "son", "como",
        "más", "pero", "sus", "este", "esta", "entre", "desde", "hasta",
    },
    "pt": {
        "o", "a", "os", "as", "de", "que", "e", "em", "um", "uma", "para",
        "com", "por", "do", "da", "não", "é", "são", "como", "mais", "mas",
        "seu", "sua", "dos", "das", "ao", "pelo", "pela",
    },
    "it": {
        "il", "la", "i", "le", "di", "che", "e", "in", "un", "una", "per",
        "con", "da", "del", "non", "è", "sono", "come", "più", "ma", "suo",
        "sua", "dei", "delle", "nel", "alla",
    },
    "nl": {
        "de", "het", "een", "en", "van", "in", "is", "dat", "op", "te",
        "voor", "met", "niet", "zijn", "wordt", "door", "maar", "ook",
        "aan", "bij", "uit", "als", "meer",
    },
    "pl": {
        "i", "w", "z", "na", "do", "się", "nie", "jest", "że", "to",
        "dla", "od", "po", "oraz", "jest", "są", "jak", "ale", "przez",
        "przy", "tym", "tego", "który",
    },
    "tr": {
        "ve", "bir", "bu", "da", "de", "için", "ile", "olarak", "çok",
        "daha", "gibi", "olan", "var", "yok", "ama", "fakat", "her",
        "sonra", "kadar", "göre",
    },
}

_SCRIPT_RE = {
    "kana": re.compile(r"[\u3040-\u30ff]"),
    "hangul": re.compile(r"[\uac00-\ud7af]"),
    "han": re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]"),
    "cyrillic": re.compile(r"[\u0400-\u04ff]"),
    "greek": re.compile(r"[\u0370-\u03ff]"),
    "arabic": re.compile(r"[\u0600-\u06ff]"),
    "hebrew": re.compile(r"[\u0590-\u05ff]"),
    "thai": re.compile(r"[\u0e00-\u0e7f]"),
    "devanagari": re.compile(r"[\u0900-\u097f]"),
    "latin": re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ]"),
}


def _plain(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def _target(target: str | None) -> str:
    value = (target or "zh-CN").strip()
    return TARGET_ALIASES.get(value.lower(), value)


def _same_language(left: str, right: str) -> bool:
    left, right = _target(left), _target(right)
    if left == right:
        return True
    # Treat Simplified/Traditional as related but not identical: translating
    # between them is useful, so only exact codes are skipped.
    return False


def detect_language(text: str) -> str:
    """Best-effort local language detection for short metadata strings.

    This is intentionally conservative: it detects scripts confidently and
    falls back to English for Latin text without enough signal.  Translation
    providers still receive the detected code and can return their own error
    if a snippet is too short.
    """
    sample = _plain(text)
    if len(sample) < 2:
        return ""

    counts = {
        name: len(pattern.findall(sample))
        for name, pattern in _SCRIPT_RE.items()
    }
    if counts["kana"] >= 2:
        return "ja"
    if counts["hangul"] >= 2:
        return "ko"
    if counts["han"] >= 2:
        traditional = sum(1 for ch in sample if ch in _TRADITIONAL)
        return "zh-TW" if traditional >= max(2, counts["han"] * 0.05) else "zh-CN"
    if counts["cyrillic"] >= 2:
        # Ukrainian/Bulgarian-specific letters are a useful cheap hint.
        if re.search(r"[ІіЇїЄєҐґ]", sample):
            return "uk"
        return "ru"
    if counts["greek"] >= 2:
        return "el"
    if counts["arabic"] >= 2:
        return "ar"
    if counts["hebrew"] >= 2:
        return "he"
    if counts["thai"] >= 2:
        return "th"
    if counts["devanagari"] >= 2:
        return "hi"

    words = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]+", sample.lower())
    if not words:
        return ""
    best = ("", 0.0, 0)
    for code, stops in _STOPWORDS.items():
        if not stops:
            continue
        hits = sum(1 for word in words if word in stops)
        score = hits / max(1, len(words))
        if score > best[1]:
            best = (code, score, hits)
    if best[1] >= 0.08:
        # A single Latin stopword is too little evidence for a short title:
        # "A Stellaris Story" contains both English and Spanish "a".  Require
        # two hits unless accents already make the language visible.
        accented = bool(re.search(r"[À-ÖØ-öø-ÿ]", sample))
        if best[0] != "en" and best[2] < 2 and not accented:
            return "en"
        return best[0]
    # Most Stellaris metadata is authored in English.  A single word like
    # "Utopia" is still safer sent as English than as an arbitrary language.
    return "en"


# --------------------------------------------------------------------------- cache


class TranslationCache:
    """Thread-safe JSON cache keyed by provider/source/target/text."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.items: dict[str, dict] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        items = raw.get("items", {}) if isinstance(raw, dict) else {}
        if isinstance(items, dict):
            self.items = {
                str(key): value for key, value in items.items() if isinstance(value, dict)
            }

    @staticmethod
    def key(provider: str, source: str, target: str, text: str) -> str:
        raw = f"{provider}\n{source}\n{target}\n{text}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> dict | None:
        with self._lock:
            item = self.items.get(key)
            return dict(item) if item else None

    def put(self, key: str, value: dict) -> None:
        with self._lock:
            self.items[key] = {
                **value,
                "at": time.time(),
            }
            # Avoid an unbounded cache while keeping recent entries.
            if len(self.items) > 6000:
                ordered = sorted(
                    self.items.items(),
                    key=lambda pair: float(pair[1].get("at", 0)),
                    reverse=True,
                )[:5000]
                self.items = dict(ordered)
            self._save_locked()

    def _save_locked(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {"version": 1, "items": self.items}
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(self.path)
        except OSError:
            pass

    def stats(self) -> int:
        with self._lock:
            return len(self.items)

    def clear(self) -> int:
        with self._lock:
            count = len(self.items)
            self.items = {}
            self._save_locked()
        return count


# --------------------------------------------------------------------------- translator


def _chunks(text: str, limit: int = 450) -> list[str]:
    """Split a paragraph into provider-safe chunks at sentence boundaries."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    pieces = re.split(r"(?<=[.!?。！？；;])\s+", text)
    chunks: list[str] = []
    buf = ""
    for piece in pieces:
        if len(piece) > limit:
            if buf:
                chunks.append(buf.strip())
                buf = ""
            for start in range(0, len(piece), limit):
                chunks.append(piece[start : start + limit].strip())
            continue
        if buf and len(buf) + 1 + len(piece) > limit:
            chunks.append(buf.strip())
            buf = piece
        else:
            buf = f"{buf} {piece}".strip()
    if buf:
        chunks.append(buf.strip())
    return [chunk for chunk in chunks if chunk]


def _paragraphs(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"\n\s*\n", text.strip()) if part.strip()]


class Translator:
    """Translate short strings through a public provider, with disk caching."""

    def __init__(
        self,
        cache_path: Path,
        *,
        http: HttpClient | None = None,
        proxy: str = "",
        provider: str = "mymemory",
        target: str = "zh-CN",
        endpoint: str = "",
        api_key: str = "",
    ):
        self.http = http or HttpClient(Path(cache_path).parent / "http", proxy=proxy)
        self.cache = TranslationCache(cache_path)
        self.provider = provider if provider in PROVIDERS else "mymemory"
        self.target = _target(target)
        self.endpoint = endpoint.strip()
        self.api_key = api_key.strip()

    # ------------------------------------------------------------------ public
    @property
    def provider_label(self) -> str:
        return PROVIDERS.get(self.provider, self.provider)

    @property
    def target_label(self) -> str:
        return LANGUAGES.get(self.target, self.target)

    def needs_translation(self, text: str, target: str | None = None) -> bool:
        target = _target(target or self.target)
        value = _plain(text)
        if len(value) < 2:
            return False
        source = detect_language(value)
        return bool(source) and not _same_language(source, target)

    def translate(
        self,
        text: str,
        *,
        target: str | None = None,
        source: str = "auto",
        use_cache: bool = True,
        cancelled=None,
    ) -> Translation:
        original = _plain(text)
        target = _target(target or self.target)
        if not original or len(original) < 2:
            return Translation("", target=target, skipped=True)

        detected = source if source and source != "auto" else detect_language(original)
        if not detected:
            detected = "en"
        if _same_language(detected, target):
            return Translation(
                original,
                source=detected,
                target=target,
                provider=self.provider,
                skipped=True,
            )

        translated_parts: list[str] = []
        used_cache = True
        try:
            for paragraph in _paragraphs(original):
                pieces = []
                limit = 450
                if self.provider == "mymemory":
                    # Limit UTF-8 byte length even for multibyte languages.
                    limit //= max(len(ch.encode("utf-8")) for ch in paragraph)
                for chunk in _chunks(paragraph, limit):
                    if cancelled and cancelled():
                        return Translation(original, target=target, skipped=True)
                    key = TranslationCache.key(self.provider, detected, target, chunk)
                    cached = self.cache.get(key) if use_cache else None
                    if cached and cached.get("text"):
                        pieces.append(str(cached["text"]))
                        continue
                    used_cache = False
                    translated = self._request(chunk, detected, target)
                    pieces.append(translated)
                    self.cache.put(
                        key,
                        {
                            "text": translated,
                            "source": detected,
                            "target": target,
                            "provider": self.provider,
                        },
                    )
                    # Be polite to the free endpoint; UI work happens in a
                    # worker thread, so this never blocks the event loop.
                    time.sleep(0.12)
                translated_parts.append(" ".join(pieces).strip())
        except (HttpError, TranslateError, ValueError, OSError) as exc:
            return Translation(
                original,
                source=detected,
                target=target,
                provider=self.provider,
                cached=False,
                error=str(exc),
            )

        translated_text = "\n\n".join(part for part in translated_parts if part).strip()
        if not translated_text:
            return Translation(
                original,
                source=detected,
                target=target,
                provider=self.provider,
                error="翻译服务没有返回内容。",
            )
        return Translation(
            translated_text,
            source=detected,
            target=target,
            provider=self.provider,
            cached=used_cache,
        )

    def translate_fields(
        self,
        values: dict[str, str],
        *,
        target: str | None = None,
    ) -> dict[str, Translation]:
        """Translate fields concurrently so a 30-item batch stays responsive."""
        jobs = [(field, value) for field, value in values.items() if value and value.strip()]
        if not jobs:
            return {}
        results: dict[str, Translation] = {}
        workers = min(6, len(jobs))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="translate") as pool:
            futures = [
                (field, pool.submit(self.translate, value, target=target))
                for field, value in jobs
            ]
            for field, future in futures:
                try:
                    results[field] = future.result()
                except Exception as exc:  # noqa: BLE001
                    results[field] = Translation(
                        "", source="", target=_target(target or self.target), error=str(exc)
                    )
        return results

    def test(self, target: str | None = None) -> tuple[bool, str]:
        result = self.translate(
            "Hello, galaxy. Welcome aboard.",
            target=target,
            source="en",
            use_cache=False,
        )
        if result.error:
            return False, result.error
        return True, f"{self.provider_label} · {result.text}"

    def clear_cache(self) -> int:
        return self.cache.clear()

    # ----------------------------------------------------------------- provider
    def _request(self, text: str, source: str, target: str) -> str:
        if self.provider == "google":
            return self._google(text, source, target)
        if self.provider == "libretranslate":
            return self._libretranslate(text, source, target)
        return self._mymemory(text, source, target)

    def _mymemory(self, text: str, source: str, target: str) -> str:
        try:
            response = self.http.get_json(
                MYMEMORY_URL,
                params={"q": text, "langpair": f"{source}|{target}"},
                ttl=86400 * 7,
            )
        except HttpError as exc:
            raise TranslateError(f"MyMemory 请求失败：{exc}") from exc
        data = response.data if isinstance(response.data, dict) else {}
        if data.get("quotaFinished"):
            raise TranslateError("MyMemory 免费额度已用完，请明天再试或切换提供方。")
        payload = data.get("responseData") if isinstance(data.get("responseData"), dict) else {}
        translated = html.unescape(str(payload.get("translatedText") or "")).strip()
        status = int(data.get("responseStatus") or 0)
        detail = str(data.get("responseDetails") or "").strip()
        if status not in (0, 200) or not translated:
            raise TranslateError(detail or f"MyMemory 返回错误（{status or '未知'}）。")
        if "INVALID SOURCE LANGUAGE" in translated.upper():
            raise TranslateError("翻译服务无法识别源语言。")
        if "QUERY LENGTH LIMIT" in translated.upper():
            raise TranslateError("该段文本超过翻译服务的长度限制。")
        return translated

    def _google(self, text: str, source: str, target: str) -> str:
        try:
            response = self.http.get_json(
                GOOGLE_URL,
                params={
                    "client": "gtx",
                    "sl": source or "auto",
                    "tl": target,
                    "dt": "t",
                    "q": text,
                },
                ttl=86400 * 7,
            )
        except HttpError as exc:
            raise TranslateError(f"Google Translate 请求失败：{exc}") from exc
        data = response.data
        try:
            parts = data[0] if isinstance(data, list) else []
            translated = "".join(
                str(part[0]) for part in parts if isinstance(part, list) and part
            ).strip()
        except (IndexError, TypeError) as exc:
            raise TranslateError("Google Translate 返回格式异常。") from exc
        if not translated:
            raise TranslateError("Google Translate 没有返回内容。")
        return html.unescape(translated)

    def _libretranslate(self, text: str, source: str, target: str) -> str:
        endpoint = self.endpoint or "https://libretranslate.com/translate"
        if not endpoint.rstrip("/").endswith("/translate"):
            endpoint = endpoint.rstrip("/") + "/translate"
        code = {"zh-CN": "zh", "zh-TW": "zt"}
        fields = {
            "q": text,
            "source": "auto" if source == "auto" else code.get(source, source),
            "target": code.get(target, target),
            "format": "text",
        }
        if self.api_key:
            fields["api_key"] = self.api_key
        try:
            response = self.http.post_json(endpoint, fields)
        except HttpError as exc:
            raise TranslateError(f"LibreTranslate 请求失败：{exc}") from exc
        data = response.data if isinstance(response.data, dict) else {}
        translated = str(data.get("translatedText") or "").strip()
        if not translated:
            raise TranslateError(str(data.get("error") or "LibreTranslate 没有返回内容。"))
        return html.unescape(translated)
