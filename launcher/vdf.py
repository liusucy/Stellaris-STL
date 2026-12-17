"""A tiny Valve KeyValues (VDF) parser.

Handles the subset used by Steam: quoted strings, unquoted atoms, nested
braces and ``//`` comments.  Returns nested dictionaries.
"""

from __future__ import annotations

from pathlib import Path


class VDFError(ValueError):
    pass


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    i = 0
    n = len(text)
    if text.startswith("\ufeff"):
        i = 1
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            end = text.find("\n", i)
            i = n if end < 0 else end + 1
            continue
        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    mapping = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
                    if nxt in mapping:
                        buf.append(mapping[nxt])
                        i += 2
                        continue
                    buf.append(c)
                    i += 1
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append("".join(buf))
            continue
        start = i
        while i < n and text[i] not in ' \t\r\n{}"':
            i += 1
        tokens.append(text[start:i])
    return tokens


class _Parser:
    def __init__(self, tokens: list[str]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def next(self) -> str:
        if self.pos >= len(self.tokens):
            raise VDFError("unexpected end of input")
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def parse_object(self, top: bool = False) -> dict[str, object]:
        result: dict[str, object] = {}
        while self.pos < len(self.tokens):
            token = self.peek()
            if token == "}":
                if top:
                    raise VDFError("unexpected '}'")
                self.pos += 1
                return result
            key = self.next()
            if key in "{}":
                raise VDFError(f"unexpected token {key!r}")
            value_token = self.peek()
            if value_token is None:
                raise VDFError(f"missing value for {key!r}")
            if value_token == "{":
                self.pos += 1
                result[key] = self.parse_object()
            elif value_token == "}":
                raise VDFError(f"missing value for {key!r}")
            else:
                result[key] = self.next()
        if not top:
            raise VDFError("unclosed object")
        return result


def parse(text: str) -> dict[str, object]:
    parser = _Parser(_tokenize(text))
    return parser.parse_object(top=True)


def parse_file(path: Path | str) -> dict[str, object]:
    data = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse(data)


def library_paths(path: Path | str) -> list[Path]:
    """Read a libraryfolders.vdf and return all library roots."""
    try:
        data = parse_file(path)
    except (OSError, VDFError):
        return []
    root = data.get("libraryfolders", data)
    if not isinstance(root, dict):
        return []
    paths: list[Path] = []
    for key, value in root.items():
        if isinstance(value, dict):
            raw = value.get("path")
            if isinstance(raw, str):
                paths.append(Path(raw))
        elif isinstance(value, str) and str(key).isdigit():
            paths.append(Path(value))
    unique: list[Path] = []
    seen: set[str] = set()
    for item in paths:
        try:
            key = str(item.resolve()).casefold()
        except OSError:
            key = str(item).casefold()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique
