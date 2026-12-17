"""Offline tests for guide search, AI chat and the training log."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from launcher.services.ai import AI_PROVIDERS, AIClient, AIError, completions_url
from launcher.services.config import Settings
from launcher.services.guide import (
    GuideClient,
    article_text,
    build_wiki_url,
    clean_snippet,
    external_search_links,
)
from launcher.services.qa_log import QALogStore


class FakeResponse:
    def __init__(self, data):
        self.data = data
        self.from_cache = False


class FakeHttp:
    def __init__(self, data=None):
        self.data = data
        self.calls = []

    def post_json(self, url, fields=None, *, json_body=None, headers=None, timeout=None):
        self.calls.append(
            {
                "url": url,
                "fields": fields,
                "json_body": json_body,
                "headers": dict(headers or {}),
                "timeout": timeout,
            }
        )
        return FakeResponse(self.data)

    def get_json(self, url, *, ttl=0, params=None):
        self.calls.append({"url": url, "params": dict(params or {}), "ttl": ttl})
        return FakeResponse(self.data)


def ai_response(text="好的，先殖民。", model="test-model"):
    return {
        "model": model,
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"total_tokens": 12},
    }


class AIClientTests(unittest.TestCase):
    def test_completions_url_variants(self):
        self.assertEqual(completions_url("https://api.example.com/v1"), "https://api.example.com/v1/chat/completions")
        self.assertEqual(completions_url("https://api.example.com/v1/"), "https://api.example.com/v1/chat/completions")
        self.assertEqual(
            completions_url("https://api.example.com/v1/chat/completions"),
            "https://api.example.com/v1/chat/completions",
        )
        self.assertEqual(completions_url(""), "")
        self.assertIn("ollama", AI_PROVIDERS)

    def test_chat_payload_headers_and_parse(self):
        http = FakeHttp(ai_response())
        client = AIClient(
            http,
            provider="deepseek",
            endpoint="https://api.deepseek.com/v1",
            model="deepseek-chat",
            api_key="secret",
        )
        result = client.chat([{"role": "user", "content": "怎么开局？"}], max_tokens=100)
        self.assertEqual(result.text, "好的，先殖民。")
        self.assertEqual(result.model, "test-model")
        call = http.calls[0]
        self.assertEqual(call["url"], "https://api.deepseek.com/v1/chat/completions")
        self.assertEqual(call["headers"]["Authorization"], "Bearer secret")
        self.assertEqual(call["json_body"]["model"], "deepseek-chat")
        self.assertEqual(call["json_body"]["max_tokens"], 100)
        self.assertFalse(call["json_body"]["stream"])

    def test_missing_configuration_and_service_error(self):
        client = AIClient(FakeHttp(), endpoint="", model="")
        self.assertFalse(client.configured)
        self.assertFalse(client.ready)
        with self.assertRaises(AIError):
            client.chat([{"role": "user", "content": "hi"}])

        keyed = AIClient(
            FakeHttp(),
            provider="deepseek",
            endpoint="https://api.deepseek.com/v1",
            model="deepseek-chat",
        )
        self.assertFalse(keyed.ready)
        keyed.api_key = "secret"
        self.assertTrue(keyed.ready)

        error_client = AIClient(
            FakeHttp({"error": {"message": "bad key"}}),
            endpoint="https://example.test/v1",
            model="m",
        )
        with self.assertRaises(AIError) as ctx:
            error_client.chat([{"role": "user", "content": "hi"}])
        self.assertIn("bad key", str(ctx.exception))

    def test_empty_answer_is_rejected(self):
        client = AIClient(
            FakeHttp({"choices": [{"message": {"content": "  "}}]}),
            endpoint="https://example.test/v1",
            model="m",
        )
        with self.assertRaises(AIError):
            client.chat([{"role": "user", "content": "hi"}])

    def test_ask_builds_context_and_history(self):
        http = FakeHttp(ai_response("建议先修恒星基地。"))
        client = AIClient(
            http,
            endpoint="https://example.test/v1",
            model="m",
        )
        self.assertIn("攻略原文", client.build_system_prompt(
            game_version="4.6.2",
            dlcs=["Utopia", "Nemesis"],
            context_title="Beginner's guide",
            context="原文内容",
        ))
        result = client.ask(
            "第一个问题",
            history=[
                {"role": "user", "content": "旧问题"},
                {"role": "assistant", "content": "旧回答"},
                {"role": "assistant", "content": "失败", "failed": True},
            ],
            context="原文内容",
            context_title="Beginner's guide",
            game_version="4.6.2",
        )
        self.assertEqual(result.text, "建议先修恒星基地。")
        messages = http.calls[0]["json_body"]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("Beginner's guide", messages[0]["content"])
        self.assertIn("4.6.2", messages[0]["content"])
        self.assertEqual(messages[1], {"role": "user", "content": "旧问题"})
        self.assertEqual(messages[2], {"role": "assistant", "content": "旧回答"})
        self.assertEqual(messages[-1], {"role": "user", "content": "第一个问题"})

    def test_chat_content_parts_and_test(self):
        data = ai_response("连接成功")
        data["choices"][0]["message"]["content"] = [
            {"type": "text", "text": "连接"},
            {"type": "text", "text": "成功"},
        ]
        http = FakeHttp(data)
        client = AIClient(
            http,
            provider="custom",
            endpoint="https://example.test/v1",
            model="m",
        )
        ok, text = client.test()
        self.assertTrue(ok)
        self.assertIn("连接成功", text)


class GuideClientTests(unittest.TestCase):
    def test_search_cleans_snippet_and_builds_url(self):
        http = FakeHttp(
            {
                "query": {
                    "search": [
                        {
                            "title": "Beginner's guide",
                            "snippet": '<span class="searchmatch">Start</span> here &amp; expand.',
                            "wordcount": 1234,
                            "pageid": 9,
                        }
                    ]
                }
            }
        )
        results = GuideClient(http).search("Beginner's guide", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "Beginner's guide")
        self.assertEqual(results[0].snippet, "Start here & expand.")
        self.assertEqual(results[0].wordcount, 1234)
        self.assertEqual(results[0].url, build_wiki_url("Beginner's guide"))
        call = http.calls[0]
        self.assertEqual(call["params"]["srsearch"], "Beginner's guide")
        self.assertEqual(call["params"]["srlimit"], 5)

    def test_search_rejects_service_error(self):
        client = GuideClient(FakeHttp({"error": {"info": "nope"}}))
        from launcher.services.guide import GuideError

        with self.assertRaises(GuideError):
            client.search("x")

    def test_snippet_cleanup_and_external_links(self):
        self.assertEqual(
            clean_snippet("Error creating thumbnail: File missing <b>Hello</b> world"),
            "Hello world",
        )
        links = external_search_links("帝国规模")
        names = [name for name, _ in links]
        self.assertIn("Steam 攻略", names)
        self.assertIn("中文 Wiki", names)
        self.assertTrue(all(url.startswith("https://") for _, url in links))

    def test_article_text_drops_wiki_furniture(self):
        fragment = (
            '<div class="mw-parser-output">'
            "<p>Stellaris is a grand strategy game.</p>"
            '<div class="navbox">Navigation box</div>'
            '<h2>Using this guide</h2><p>Read step by step.</p>'
            "</div>"
        )
        text = article_text(fragment)
        self.assertIn("grand strategy", text)
        self.assertIn("Read step by step", text)
        self.assertNotIn("Navigation box", text)

    def test_wiki_fetch_uses_parse_api(self):
        fragment = "<p>" + ("Stellaris guide text. " * 30) + "</p>"
        http = FakeHttp(
            {"parse": {"title": "Beginner's guide", "text": fragment}}
        )
        page = GuideClient(http).fetch(build_wiki_url("Beginner's guide"))
        self.assertEqual(page.title, "Beginner's guide")
        self.assertIn("Stellaris guide text", page.text)
        self.assertNotIn("Navigation box", page.text)
        self.assertEqual(http.calls[0]["params"]["action"], "parse")
        self.assertEqual(http.calls[0]["params"]["page"], "Beginner's guide")


class TrainingLogTests(unittest.TestCase):
    def test_append_creates_markdown_and_jsonl(self):
        with tempfile.TemporaryDirectory(prefix="stellaris-qa-") as tmp:
            store = QALogStore(Path(tmp) / "training")
            self.assertEqual(store.count(), 0)
            entry = store.append(
                "怎么开局？",
                "先探索，再殖民。",
                reference="Beginner's guide",
                source_url="https://example.test/wiki",
                model="deepseek-chat",
                provider="DeepSeek",
                game_version="4.6.2",
            )
            self.assertEqual(entry["index"], 1)
            self.assertTrue(entry["id"])
            self.assertEqual(store.count(), 1)
            markdown = store.markdown_path.read_text(encoding="utf-8")
            self.assertIn("怎么开局？", markdown)
            self.assertIn("先探索，再殖民。", markdown)
            self.assertIn("Beginner's guide", markdown)
            self.assertIn("deepseek-chat", markdown)
            lines = store.jsonl_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertEqual(record["question"], "怎么开局？")
            self.assertEqual(record["answer"], "先探索，再殖民。")
            self.assertEqual(record["index"], 1)

    def test_empty_entries_are_rejected_and_clear_resets(self):
        with tempfile.TemporaryDirectory(prefix="stellaris-qa-") as tmp:
            store = QALogStore(Path(tmp) / "training")
            with self.assertRaises(ValueError):
                store.append("", "answer")
            with self.assertRaises(ValueError):
                store.append("question", "  ")
            store.append("q", "a")
            self.assertEqual(len(store.entries()), 1)
            self.assertEqual(store.clear(), 1)
            self.assertEqual(store.count(), 0)
            self.assertEqual(store.entries(), [])


class SettingsAITests(unittest.TestCase):
    def test_ai_settings_round_trip(self):
        settings = Settings(
            ai_provider="ollama",
            ai_endpoint="http://127.0.0.1:11434/v1",
            ai_model="qwen2.5:7b",
            ai_record_qa=False,
        )
        restored = Settings.from_dict(settings.to_dict())
        self.assertEqual(restored.ai_provider, "ollama")
        self.assertEqual(restored.ai_endpoint, "http://127.0.0.1:11434/v1")
        self.assertFalse(restored.ai_record_qa)
        self.assertTrue(Settings().ai_record_qa)


if __name__ == "__main__":
    unittest.main()
