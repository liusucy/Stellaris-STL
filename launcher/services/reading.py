"""Translate reader text without sending links or fenced code to the provider."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .translate import Translator

URL = re.compile(r"""https?://[^\s<>"'`\])]+""", re.I)
_PROTECT = re.compile(
    r"(^[ \t]{0,3}`{3,}.*?(?:^[ \t]{0,3}`{3,}[ \t]*$|\Z)"
    r"|^[ \t]{0,3}~{3,}.*?(?:^[ \t]{0,3}~{3,}[ \t]*$|\Z)"
    r"|`[^`\n]+`|^[ \t]*(?:#{1,6}|[-+*>]|\d+\.)[ \t]+"
    r"|!?\[[^\]\n]*\]\([^\n)]*\)|<[^>\n]+>|" + URL.pattern + r"|\r?\n)",
    re.I | re.M | re.S,
)


@dataclass
class ReadingResult:
    values: dict[str, str]
    changed: bool = False
    cached: bool = True
    failure: str = ""


def translate_reading(translator: Translator, source: dict[str, str], stop, progress) -> ReadingResult:
    """Return a complete translation or keep the source. Successful chunks stay cached."""
    result = ReadingResult(dict(source))
    fields = {key: _PROTECT.split(text) for key, text in source.items()}
    jobs = [(parts, index, part) for parts in fields.values()
            for index, part in enumerate(parts) if index % 2 == 0 and part.strip()]
    for count, (parts, index, part) in enumerate(jobs, 1):
        if stop.is_set():
            return ReadingResult(source)
        text = part.strip()
        if not translator.needs_translation(text):
            continue
        progress(count, len(jobs))
        translated = translator.translate(text, cancelled=stop.is_set)
        if not translated.ok:
            quota = any(x in translated.error for x in ("额度", "429", "quota"))
            return ReadingResult(source, failure="服务限流或额度不足" if quota else "翻译失败，请检查网络或服务")
        if not translated.skipped and translated.text.strip():
            parts[index] = part.replace(text, translated.text, 1)
            result.changed = True
            result.cached &= translated.cached
    result.values = {key: "".join(parts) for key, parts in fields.items()}
    return result
