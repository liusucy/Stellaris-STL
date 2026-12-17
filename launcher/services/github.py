"""GitHub repository discovery and MOD source downloads."""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..constants import GITHUB_API, GITHUB_SEARCH_URL, TTL_GITHUB_REPO, TTL_GITHUB_SEARCH
from .http import FetchResult, HttpClient, HttpError


@dataclass
class Repo:
    full_name: str
    description: str = ""
    stars: int = 0
    forks: int = 0
    language: str = ""
    updated_at: str = ""
    html_url: str = ""
    default_branch: str = "main"
    topics: list[str] = field(default_factory=list)
    license: str = ""
    archived: bool = False
    owner_avatar: str = ""

    @property
    def owner(self) -> str:
        return self.full_name.split("/", 1)[0] if "/" in self.full_name else ""

    @property
    def short_name(self) -> str:
        return self.full_name.split("/", 1)[-1]


@dataclass
class DownloadInfo:
    url: str
    kind: str
    filename: str
    tag: str = ""
    branch: str = ""


def _parse_repo(item: dict) -> Repo:
    license_info = item.get("license") or {}
    return Repo(
        full_name=str(item.get("full_name", "")),
        description=str(item.get("description") or ""),
        stars=int(item.get("stargazers_count", 0) or 0),
        forks=int(item.get("forks_count", 0) or 0),
        language=str(item.get("language") or ""),
        updated_at=str(item.get("updated_at") or ""),
        html_url=str(item.get("html_url") or ""),
        default_branch=str(item.get("default_branch") or "main"),
        topics=[str(t) for t in (item.get("topics") or [])][:8],
        license=str(license_info.get("spdx_id") or "") if isinstance(license_info, dict) else "",
        archived=bool(item.get("archived")),
        owner_avatar=str((item.get("owner") or {}).get("avatar_url") or ""),
    )


class GitHubClient:
    def __init__(self, http: HttpClient, token: str = ""):
        self.http = http
        self.token = token.strip()

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def search(self, query: str, *, sort: str = "stars", page: int = 1, per_page: int = 12) -> tuple[list[Repo], int]:
        query = query.strip()
        if not query:
            raise HttpError("请输入要搜索的 MOD 名称或关键词。")
        if re.fullmatch(r"[\w.-]+/[\w.-]+", query):
            repo = self.get_repo(query)
            return [repo], 1
        qualifier = "" if "stellaris" in query.lower() else " stellaris"
        params = {
            "q": query + qualifier,
            "sort": sort if sort in ("stars", "updated", "forks") else "stars",
            "order": "desc",
            "per_page": min(max(per_page, 1), 30),
            "page": max(page, 1),
        }
        result = self.http.get_json(
            GITHUB_SEARCH_URL, ttl=TTL_GITHUB_SEARCH, headers=self._headers(), params=params
        )
        data = result.data if isinstance(result.data, dict) else {}
        repos = [_parse_repo(item) for item in (data.get("items") or []) if isinstance(item, dict)]
        return repos, int(data.get("total_count", len(repos)) or 0)

    def get_repo(self, full_name: str) -> Repo:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", full_name):
            raise HttpError("仓库名称格式应为 owner/repo。")
        result = self.http.get_json(
            f"{GITHUB_API}/repos/{full_name}",
            ttl=TTL_GITHUB_REPO,
            headers=self._headers(),
        )
        if not isinstance(result.data, dict):
            raise HttpError("GitHub 仓库信息格式异常。")
        return _parse_repo(result.data)

    def readme(self, full_name: str, *, limit: int = 30000) -> str:
        result = self.http.get_json(
            f"{GITHUB_API}/repos/{full_name}/readme",
            ttl=TTL_GITHUB_REPO,
            headers=self._headers(),
        )
        data = result.data if isinstance(result.data, dict) else {}
        content = str(data.get("content") or "")
        if not content:
            return ""
        try:
            text = base64.b64decode(content, validate=False).decode("utf-8", errors="replace")
        except (binascii.Error, ValueError):
            return ""
        return text[:limit]

    def latest_release(self, full_name: str) -> dict | None:
        try:
            result = self.http.get_json(
                f"{GITHUB_API}/repos/{full_name}/releases/latest",
                ttl=TTL_GITHUB_REPO,
                headers=self._headers(),
            )
        except HttpError as exc:
            if exc.status == 404:
                return None
            raise
        return result.data if isinstance(result.data, dict) else None

    def download_info(self, repo: Repo) -> DownloadInfo:
        release = self.latest_release(repo.full_name)
        if release:
            for asset in release.get("assets") or []:
                name = str(asset.get("name") or "")
                url = str(asset.get("browser_download_url") or "")
                if name.lower().endswith(".zip") and url:
                    return DownloadInfo(
                        url=url,
                        kind="release",
                        filename=name,
                        tag=str(release.get("tag_name") or ""),
                        branch=repo.default_branch,
                    )
        branch = repo.default_branch or "main"
        return DownloadInfo(
            url=f"https://codeload.github.com/{repo.full_name}/zip/refs/heads/{branch}",
            kind="source",
            filename=f"{repo.short_name}-{branch}.zip",
            branch=branch,
        )

    def download(self, info: DownloadInfo, destination: Path, *, max_bytes: int = 256 * 1024 * 1024) -> Path:
        return self.http.download(
            info.url,
            destination,
            max_bytes=max_bytes,
            headers={"Accept": "application/zip, application/octet-stream, */*"},
        )


def result_warning(result: FetchResult) -> str:
    if result.stale:
        return f"网络不可用，显示的是缓存内容（{result.url}）。"
    return ""
