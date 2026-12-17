"""Small, dependency-free HTTP layer with an on-disk GET cache."""

from __future__ import annotations

import hashlib
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..constants import REQUEST_TIMEOUT, USER_AGENT


class HttpError(RuntimeError):
    def __init__(self, message: str, status: int = 0, url: str = ""):
        super().__init__(message)
        self.status = status
        self.url = url


class NetworkError(HttpError):
    pass


@dataclass
class FetchResult:
    data: Any
    text: str
    url: str
    cached: bool = False
    stale: bool = False
    status: int = 200

    @property
    def from_cache(self) -> bool:
        return self.cached or self.stale


def _cache_key(url: str, headers: dict[str, str] | None) -> str:
    raw = url + "\n" + json.dumps(headers or {}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


class HttpClient:
    def __init__(
        self,
        cache_dir: Path,
        *,
        proxy: str = "",
        timeout: int = REQUEST_TIMEOUT,
        user_agent: str = USER_AGENT,
    ):
        self.cache_dir = Path(cache_dir) / "http"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout
        self.user_agent = user_agent
        self.proxy = proxy.strip()
        self.ssl_context = ssl.create_default_context()
        self._opener = self._build_opener()

    def _build_opener(self) -> urllib.request.OpenerDirector:
        handlers: list[urllib.request.BaseHandler] = []
        if self.proxy:
            if "://" not in self.proxy:
                proxy = "http://" + self.proxy
            else:
                proxy = self.proxy
            handlers.append(
                urllib.request.ProxyHandler({"http": proxy, "https": proxy})
            )
        else:
            handlers.append(urllib.request.ProxyHandler())
        handlers.extend(
            [
                urllib.request.HTTPSHandler(context=self.ssl_context),
                urllib.request.HTTPRedirectHandler(),
            ]
        )
        return urllib.request.build_opener(*handlers)

    # ------------------------------------------------------------------ cache
    def _read_cache(
        self, key: str, ttl: int
    ) -> tuple[bool, bool, str, str, int] | None:
        meta_path = self.cache_dir / f"{key}.json"
        body_path = self.cache_dir / f"{key}.txt"
        if not meta_path.is_file() or not body_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            age = time.time() - float(meta.get("stored_at", 0))
            body = body_path.read_text(encoding="utf-8", errors="replace")
            fresh = ttl > 0 and age <= ttl
            return fresh, not fresh, body, str(meta.get("url", "")), int(
                meta.get("status", 200)
            )
        except (OSError, ValueError):
            return None

    def _write_cache(self, key: str, url: str, text: str, status: int) -> None:
        try:
            (self.cache_dir / f"{key}.txt").write_text(text, encoding="utf-8")
            meta = {
                "url": url,
                "stored_at": time.time(),
                "status": status,
                "bytes": len(text.encode("utf-8")),
            }
            (self.cache_dir / f"{key}.json").write_text(
                json.dumps(meta, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass

    # ------------------------------------------------------------------- HTTP
    def _request(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: bytes | None = None,
        timeout: int | None = None,
    ) -> tuple[str, dict[str, str], int]:
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }
        if headers:
            request_headers.update(headers)
        request = urllib.request.Request(
            url, data=data, headers=request_headers, method="POST" if data is not None else "GET"
        )
        # Never forward an authenticated POST credential across a redirect.
        if data is not None and request.has_header("Authorization"):
            auth = request.get_header("Authorization")
            request.remove_header("Authorization")
            request.add_unredirected_header("Authorization", auth)
        try:
            with self._opener.open(request, timeout=timeout or self.timeout) as response:
                raw = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
                text = raw.decode(charset, errors="replace")
                return text, dict(response.headers.items()), int(response.status)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read(500).decode("utf-8", errors="replace")
            except OSError:
                pass
            if exc.code == 403:
                message = "服务器拒绝访问（403），可能需要配置 API Token 或稍后重试。"
            elif exc.code == 404:
                message = "未找到请求的资源（404）。"
            elif exc.code == 429:
                message = "请求过于频繁（429），请稍后再试。"
            elif exc.code >= 500:
                message = f"服务器错误（{exc.code}），请稍后重试。"
            else:
                message = f"HTTP {exc.code}：{body[:160] or exc.reason}"
            raise HttpError(message, status=exc.code, url=url) from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            raise NetworkError(f"网络连接失败：{reason}", url=url) from exc
        except TimeoutError as exc:
            raise NetworkError("请求超时，请检查网络或代理设置。", url=url) from exc
        except ssl.SSLError as exc:
            raise NetworkError(f"TLS 连接失败：{exc}", url=url) from exc

    def get_text(
        self,
        url: str,
        *,
        ttl: int = 0,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        cache: bool = True,
    ) -> FetchResult:
        if params:
            query = urllib.parse.urlencode(
                {k: v for k, v in params.items() if v is not None}
            )
            url = f"{url}{'&' if '?' in url else '?'}{query}"
        key = _cache_key(url, headers)
        cached = self._read_cache(key, ttl) if cache else None
        if cached and cached[0]:
            return FetchResult(
                data=None, text=cached[2], url=cached[3] or url, cached=True, status=cached[4]
            )
        try:
            text, response_headers, status = self._request(url, headers=headers)
        except HttpError:
            if cached:
                return FetchResult(
                    data=None,
                    text=cached[2],
                    url=cached[3] or url,
                    cached=True,
                    stale=True,
                    status=cached[4],
                )
            raise
        if cache:
            self._write_cache(key, url, text, status)
        return FetchResult(data=None, text=text, url=url, status=status)

    def get_json(
        self,
        url: str,
        *,
        ttl: int = 0,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        cache: bool = True,
    ) -> FetchResult:
        result = self.get_text(url, ttl=ttl, headers=headers, params=params, cache=cache)
        try:
            result.data = json.loads(result.text)
        except ValueError as exc:
            raise HttpError("服务器返回的不是有效 JSON。", status=result.status, url=url) from exc
        return result

    def post_json(
        self,
        url: str,
        fields: dict[str, Any] | None = None,
        *,
        json_body: Any | None = None,
        headers: dict[str, str] | None = None,
        timeout: int | None = None,
    ) -> FetchResult:
        if json_body is not None:
            payload = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            request_headers = {
                "Content-Type": "application/json; charset=utf-8",
                "Accept": "application/json",
            }
        else:
            payload = urllib.parse.urlencode(fields or {}).encode("utf-8")
            request_headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            }
        if headers:
            request_headers.update(headers)
        text, _, status = self._request(
            url, headers=request_headers, data=payload, timeout=timeout
        )
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise HttpError("服务器返回的不是有效 JSON。", status=status, url=url) from exc
        return FetchResult(data=data, text=text, url=url, status=status)

    def download(
        self,
        url: str,
        destination: Path,
        *,
        max_bytes: int = 1024 * 1024 * 1024,
        progress: Callable[[int, int], None] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Path:
        request_headers = {
            "User-Agent": self.user_agent,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        }
        if headers:
            request_headers.update(headers)
        request = urllib.request.Request(url, headers=request_headers)
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        part = destination.with_suffix(destination.suffix + ".part")
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                total = int(response.headers.get("Content-Length", 0) or 0)
                if total and total > max_bytes:
                    raise HttpError("文件超过允许的大小。", status=200, url=url)
                written = 0
                with open(part, "wb") as handle:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > max_bytes:
                            raise HttpError("文件超过允许的大小。", status=200, url=url)
                        handle.write(chunk)
                        if progress:
                            progress(written, total)
            os.replace(part, destination)
            return destination
        except urllib.error.HTTPError as exc:
            try:
                part.unlink()
            except OSError:
                pass
            raise HttpError(f"下载失败：HTTP {exc.code}", status=exc.code, url=url) from exc
        except urllib.error.URLError as exc:
            try:
                part.unlink()
            except OSError:
                pass
            raise NetworkError(f"下载失败：{exc.reason}", url=url) from exc
