"""Uncached checks for the settings page. Never send AI prompts or credentials."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import socket
import ssl
import tempfile
import time

from .github import GitHubClient
from .http import HttpClient, HttpError
from .steam import SteamClient


def _reason(error: Exception) -> str:
    cause = error
    while cause:
        if isinstance(cause, HttpError) and cause.status:
            if cause.status == 200:
                return "响应格式异常"
            return f"HTTP {cause.status}"
        if isinstance(cause, socket.gaierror):
            return "域名解析失败"
        if isinstance(cause, TimeoutError):
            return "连接超时"
        if isinstance(cause, ssl.SSLError):
            return "证书或 TLS 错误"
        if isinstance(cause, ConnectionRefusedError):
            return "连接被拒绝"
        cause = cause.__cause__ or cause.__context__
    return "请求失败，请检查服务与代理"


def _probe(label, action):
    start = time.monotonic()
    try:
        value = action()
        result = value if isinstance(value, str) else ("通过" if value else "没有有效数据")
    except Exception as exc:
        result = _reason(exc)
    return f"{label}    {result}    {time.monotonic() - start:.1f} 秒"


def check_network(proxy: str, endpoint: str) -> str:
    # Isolate all HTTP data so an old cache can never make an offline check pass.
    with tempfile.TemporaryDirectory(prefix="stellaris-check-") as tmp:
        http = HttpClient(Path(tmp), proxy=proxy, timeout=12)
        steam = SteamClient(http)
        github = GitHubClient(http)

        def openai_reachable():
            try:
                data = http.get_json("https://api.openai.com/v1/models", cache=False).data
                return isinstance(data, dict) and isinstance(data.get("data"), list)
            except HttpError as error:
                if error.status == 401:
                    return "接口可达，未验证密钥"
                raise

        jobs = {
            "Steam 商店": lambda: bool(getattr(steam.store_info("281990"), "name", "")),
            "Steam 新闻": lambda: bool(steam.news(2)),
            "GitHub 搜索": lambda: bool(github.search("stellaris", per_page=2)[0]),
            "GitHub README": lambda: bool(github.readme("octocat/Hello-World").strip()),
        }
        if endpoint.rstrip("/") == "https://api.openai.com/v1":
            jobs["OpenAI"] = openai_reachable
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            futures = [pool.submit(_probe, label, fn) for label, fn in jobs.items()]
            rows = [future.result() for future in futures]
        rows.append("点击「仅测试」验证模型问答，或点击「验证并写入环境」启用新密钥。")
        return "\n".join(rows)
