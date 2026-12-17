"""Minimal OpenAI-compatible chat client used by the in-app strategy assistant.

Only the standard library is used, matching the rest of the launcher.  The
client deliberately keeps conversations stateless: the page owns the history
and sends at most a handful of recent turns, so the launcher never needs a
database of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from ..constants import AI_REQUEST_TIMEOUT
from .http import HttpClient, HttpError
from .ai_env import deepseek, official

AI_PROVIDERS: dict[str, dict[str, str]] = {
    "openai": {
        "label": "OpenAI",
        "endpoint": "https://api.openai.com/v1",
        "model": "gpt-5.4-mini",
    },
    "deepseek": {
        "label": "DeepSeek",
        "endpoint": "https://api.deepseek.com/v1",
        "model": "deepseek-flash",
    },
    "ollama": {
        "label": "Ollama 本地",
        "endpoint": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容",
        "endpoint": "",
        "model": "",
    },
}

MAX_HISTORY_MESSAGES = 12
MAX_CONTEXT_CHARS = 8000


class AIError(RuntimeError):
    """Raised for a missing configuration or an unusable AI response."""


@dataclass
class AIResult:
    text: str
    model: str
    usage: dict[str, Any]
    raw: dict[str, Any]


def completions_url(endpoint: str) -> str:
    base = (endpoint or "").strip().rstrip("/")
    if not base:
        return ""
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


class AIClient:
    def __init__(
        self,
        http: HttpClient,
        *,
        provider: str = "openai",
        endpoint: str = "",
        model: str = "",
        api_key: str = "",
        timeout: int = AI_REQUEST_TIMEOUT,
    ):
        self.http = http
        self.provider = provider or "custom"
        self.endpoint = (endpoint or "").strip()
        self.model = (model or "").strip()
        self.api_key = (api_key or "").strip()
        self.key_source = ""
        self.timeout = max(20, int(timeout))

    @property
    def provider_label(self) -> str:
        preset = AI_PROVIDERS.get(self.provider)
        return preset["label"] if preset else "自定义 OpenAI 兼容"

    @property
    def url(self) -> str:
        return completions_url(self.endpoint)

    @property
    def configured(self) -> bool:
        return bool(self.endpoint and self.model)

    @property
    def needs_key(self) -> bool:
        return self.provider in {"openai", "deepseek"}

    @property
    def ready(self) -> bool:
        """True when requests have every credential the chosen provider needs."""
        return self.configured and (not self.needs_key or bool(self.api_key))

    def build_system_prompt(
        self,
        *,
        game_version: str = "",
        dlcs: Iterable[Any] = (),
        context: str = "",
        context_title: str = "",
    ) -> str:
        lines = [
            "你是「STL」内置的 Stellaris 游戏攻略助手。",
            "用简体中文回答玩家关于 Stellaris 的问题。回答要具体、可执行：先给结论，再给步骤或取舍。",
            "不要编造具体版本数值或未经验证的改动；不确定时明确说明，并建议玩家以游戏内说明和官方 Wiki 为准。",
        ]
        if game_version:
            lines.append(f"玩家当前游戏版本：{game_version}。")
        names = []
        for item in dlcs:
            name = getattr(item, "name", None) or str(item)
            if name:
                names.append(name)
        if names:
            shown = "、".join(names[:12])
            suffix = "等" if len(names) > 12 else ""
            lines.append(f"已启用 DLC：{shown}{suffix}。回答时不要推荐玩家未拥有的 DLC 内容。")
        context = (context or "").strip()
        if context:
            title = (context_title or "攻略原文").strip()
            lines.append(
                f"玩家正在阅读攻略《{title}》。请优先依据下面的原文回答；"
                "原文没有覆盖的信息可以补充通用知识，但要说明那是补充说明。"
            )
            lines.append("攻略原文（节选）：\n" + context[:MAX_CONTEXT_CHARS])
        return "\n".join(lines)

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.6,
        max_tokens: int | None = 1200,
    ) -> AIResult:
        if not self.configured:
            raise AIError("尚未配置 AI 接口地址与模型，请先到「设置 → AI 问答」填写。")
        if (official(self.provider, self.endpoint) or deepseek(self.provider, self.endpoint)) and not self.api_key:
            raise AIError("缺少 API Key，请打开 AI 配置。")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        is_official = official(self.provider, self.endpoint)
        if not (is_official and self.model.startswith(("gpt-5", "o1", "o3", "o4"))):
            payload["temperature"] = max(0.0, min(2.0, float(temperature)))
        if max_tokens:
            payload["max_completion_tokens" if is_official else "max_tokens"] = int(max_tokens)
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            result = self.http.post_json(
                self.url,
                json_body=payload,
                headers=headers,
                timeout=self.timeout,
            )
        except HttpError as exc:
            if is_official or deepseek(self.provider, self.endpoint):
                problem = {
                    400: "模型或请求参数不受支持，请核对模型名。",
                    401: "API Key 无效或已撤销，请重新输入。",
                    402: "当前 API 账户余额不足，请检查计费状态。",
                    403: "API 访问被拒绝，请检查项目权限和服务可用性。",
                    404: "找不到模型，请确认当前项目有权使用该模型。",
                    429: "请求受限，请检查 API 额度、计费状态或稍后重试。",
                }.get(exc.status)
                if not problem:
                    problem = (f"服务返回 HTTP {exc.status}，请稍后重试。" if exc.status
                               else f"无法连接 {self.provider_label}，请先在设置中检测网络与代理。")
                raise AIError(problem) from None
            raise AIError(f"AI 服务请求失败：{exc}") from exc
        data = result.data
        if not isinstance(data, dict):
            raise AIError("AI 服务返回的数据格式无法识别。")
        error = data.get("error")
        if error:
            if is_official or deepseek(self.provider, self.endpoint):
                raise AIError(f"{self.provider_label} 返回错误，请核对密钥、模型和 API 额度。")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or error)
            else:
                detail = str(error)
            raise AIError(f"AI 服务返回错误：{detail[:300]}")
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise AIError("AI 服务没有返回回答内容。")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else ""
        text = self._content_text(content).strip()
        if not text:
            raise AIError("AI 返回了空回答，请稍后重试。")
        usage = data.get("usage")
        return AIResult(
            text=text,
            model=str(data.get("model") or self.model),
            usage=usage if isinstance(usage, dict) else {},
            raw=data,
        )

    @staticmethod
    def _content_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, str):
                    parts.append(part)
                elif isinstance(part, dict):
                    if part.get("type") == "text" and isinstance(part.get("text"), str):
                        parts.append(part["text"])
            return "\n".join(parts)
        return ""

    def ask(
        self,
        question: str,
        *,
        history: Iterable[dict[str, Any]] | None = None,
        context: str = "",
        context_title: str = "",
        game_version: str = "",
        dlcs: Iterable[Any] = (),
        system_prompt: str = "",
    ) -> AIResult:
        question = (question or "").strip()
        if not question:
            raise AIError("问题不能为空。")
        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": system_prompt.strip()
                or self.build_system_prompt(
                    game_version=game_version,
                    dlcs=dlcs,
                    context=context,
                    context_title=context_title,
                ),
            }
        ]
        recent = list(history or [])[-MAX_HISTORY_MESSAGES:]
        for item in recent:
            if not isinstance(item, dict) or item.get("failed"):
                continue
            role = item.get("role")
            content = str(item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": question})
        return self.chat(messages)

    def test(self) -> tuple[bool, str]:
        if not self.configured:
            return False, "请先填写接口地址与模型。"
        if self.needs_key and not self.api_key:
            return False, "请先填写 API Key。"
        try:
            result = self.chat(
                [
                    {"role": "system", "content": "你是一个连接测试助手，只回复要求的内容。"},
                    {"role": "user", "content": "只回复：连接成功"},
                ],
                temperature=0.0,
                max_tokens=64 if official(self.provider, self.endpoint) else 16,
            )
        except AIError as exc:
            return False, str(exc)
        except Exception as exc:  # defensive: never let a UI worker crash silently
            return False, "测试失败，请检查网络及服务设置。" if self.needs_key else f"测试失败：{exc}"
        return True, f"连接成功 · {result.model}"
