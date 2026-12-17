"""Local, no-secret diagnostic for the same OpenAI client as the launcher."""
from pathlib import Path
from tempfile import TemporaryDirectory

from launcher.services.ai import AIClient
from launcher.services.ai_env import deepseek, lookup, official
from launcher.services.config import ConfigStore
from launcher.services.http import HttpClient


def check():
    settings = ConfigStore().settings
    provider, url = settings.ai_provider, settings.ai_endpoint
    if not (official(provider, url) or deepseek(provider, url)):
        print("此脚本支持 OpenAI 和 DeepSeek 官方接口。其他服务请在启动器内点击「检查 AI」。")
        return False
    key, source = lookup(provider, url, settings.ai_api_key)
    if not key:
        print("当前启动器配置和 Windows 环境中未读取到密钥，未发送请求。")
        if provider == "deepseek":
            print("请在启动器的 AI 设置中填写 DeepSeek 密钥并保存设置。")
        else:
            print("请双击 setup-ai.bat，在本机填写密钥后点击「验证并写入环境」。")
        return False
    print("已读到密钥，来源为", source)
    if not all(33 <= ord(c) <= 126 for c in key) or not settings.ai_model.strip():
        print("请检查密钥格式和模型名称，未发送请求。")
        return False
    with TemporaryDirectory() as folder:
        client = AIClient(HttpClient(Path(folder), proxy=settings.proxy),
                          provider=provider, endpoint=url, model=settings.ai_model,
                          api_key=key, timeout=35)
        print("正在请求一次简短问答，可能消耗少量 API 额度。", flush=True)
        ok, message = client.test()
        print(f"{client.provider_label} 问答通过。" if ok else message.replace(key, "[已隐藏]"))
        return ok


if __name__ == "__main__":
    try:
        success = check()
    except Exception:
        print("检查未完成，请确认本机配置、目录权限和网络。")
        success = False
    raise SystemExit(0 if success else 1)
