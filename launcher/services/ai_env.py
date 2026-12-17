"""Resolve API credentials without copying environment values into settings."""
from __future__ import annotations

import os
import sys
from contextlib import contextmanager

OPENAI_URL = "https://api.openai.com/v1"
APP_KEY = "STELLARIS_OPENAI_API_KEY"


def official(provider: str, endpoint: str) -> bool:
    return provider == "openai" and endpoint.strip().rstrip("/") in (
        OPENAI_URL, OPENAI_URL + "/chat/completions"
    )


def deepseek(provider: str, endpoint: str) -> bool:
    return provider == "deepseek" and endpoint.strip().rstrip("/") in {
        "https://api.deepseek.com" + suffix for suffix in
        ("", "/v1", "/chat/completions", "/v1/chat/completions")
    }


def _user_value(name=APP_KEY):
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env:
            return winreg.QueryValueEx(env, name)
    except FileNotFoundError:
        return None


def lookup(provider: str, endpoint: str, manual: str = "") -> tuple[str, str]:
    if manual.strip():
        return manual.strip(), "配置文件"
    if not official(provider, endpoint):
        return "", ""
    try:
        current = _user_value()
    except OSError:
        current = None
    if current and isinstance(current[0], str) and current[0].strip():
        return current[0].strip(), APP_KEY
    value = os.getenv(APP_KEY, "").strip()
    if value:
        return value, APP_KEY
    try:
        generic = _user_value("OPENAI_API_KEY")
    except OSError:
        generic = None
    if generic and isinstance(generic[0], str) and generic[0].strip():
        return generic[0].strip(), "OPENAI_API_KEY"
    value = os.getenv("OPENAI_API_KEY", "").strip()
    if value:
        return value, "OPENAI_API_KEY"
    if sys.platform == "win32":
        import winreg
        for name in (APP_KEY, "OPENAI_API_KEY"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment") as env:
                    value = winreg.QueryValueEx(env, name)[0]
                if isinstance(value, str) and value.strip():
                    return value.strip(), name
            except OSError:
                continue
    return "", ""


def _set_user_value(value):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as env:
        if value is None:
            winreg.DeleteValue(env, APP_KEY)
        else:
            winreg.SetValueEx(env, APP_KEY, 0, value[1], value[0])


@contextmanager
def verified_environment(key: str):
    """Called only after an official OpenAI test. Undo on config save failure."""
    if sys.platform != "win32":
        raise OSError("需要 Windows 用户环境。")
    import winreg
    if not key or any(not 33 <= ord(c) <= 126 for c in key):
        raise ValueError("密钥包含无效字符")
    previous = _user_value()
    target = (key, winreg.REG_SZ)
    _set_user_value(target)
    try:
        if _user_value() != target:
            raise OSError("无法验证用户环境")
        yield
    except BaseException:
        if _user_value() == target:
            _set_user_value(previous)
        raise
    os.environ[APP_KEY] = key
    # Other launchers can pick up the change on their next start.
    import ctypes
    try:
        ctypes.windll.user32.SendMessageTimeoutW(0xffff, 0x1a, 0, "Environment",
                                                  0x0002, 500, None)
    except (OSError, AttributeError):
        pass
