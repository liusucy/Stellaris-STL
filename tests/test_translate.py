"""Offline tests for language detection, caching and translation metadata."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from launcher.dlc import DLC
from launcher.mods import Mod
from launcher.services.config import Settings
from launcher.services.translate import (
    Translation,
    TranslationCache,
    Translator,
    detect_language,
)
from launcher.services.translation_store import TranslationStore


class FakeResponse:
    def __init__(self, data):
        self.data = data


class FakeHttp:
    def __init__(self):
        self.calls = []

    def get_json(self, url, params=None, ttl=0):
        self.calls.append((url, dict(params or {})))
        return FakeResponse(
            {
                "responseData": {"translatedText": "银河系浩瀚无垠。"},
                "responseStatus": 200,
            }
        )


class LanguageTests(unittest.TestCase):
    def test_detects_common_scripts(self):
        self.assertEqual(detect_language("The galaxy is vast and full of wonders."), "en")
        self.assertEqual(detect_language("A Stellaris Story"), "en")
        self.assertEqual(detect_language("银河系浩瀚无垠"), "zh-CN")
        self.assertEqual(detect_language("這個世界很廣闊"), "zh-TW")
        self.assertEqual(detect_language("銀河は広いです"), "ja")
        self.assertEqual(detect_language("은하수는 넓다"), "ko")
        self.assertEqual(detect_language("Галактика огромна"), "ru")

    def test_short_text_is_not_translated(self):
        translator = Translator(
            Path(tempfile.mkdtemp(prefix="stellaris-translate-")) / "cache.json",
            http=FakeHttp(),
        )
        self.assertFalse(translator.needs_translation("A", "zh-CN"))
        self.assertFalse(translator.needs_translation("乌托邦", "zh-CN"))
        self.assertTrue(translator.needs_translation("Utopia", "zh-CN"))


class CacheTests(unittest.TestCase):
    def test_disk_round_trip(self):
        with tempfile.TemporaryDirectory(prefix="stellaris-cache-") as tmp:
            path = Path(tmp) / "cache.json"
            cache = TranslationCache(path)
            key = TranslationCache.key("mymemory", "en", "zh-CN", "hello")
            cache.put(key, {"text": "你好", "source": "en", "target": "zh-CN"})
            again = TranslationCache(path)
            self.assertEqual(again.get(key)["text"], "你好")
            self.assertEqual(again.stats(), 1)


class StoreTests(unittest.TestCase):
    def test_metadata_translation_survives_reload(self):
        with tempfile.TemporaryDirectory(prefix="stellaris-store-") as tmp:
            path = Path(tmp) / "metadata-translations.json"
            store = TranslationStore(path)
            store.set("dlc", "utopia", "zh-CN", name="乌托邦", description="更好的银河。")
            again = TranslationStore(path)
            fields = again.get("dlc", "utopia", "zh-CN")
            self.assertEqual(fields["name"], "乌托邦")
            self.assertEqual(fields["description"], "更好的银河。")
            self.assertEqual(again.get("dlc", "utopia", "ja"), {})
            again.clear()
            self.assertEqual(again.get("dlc", "utopia", "zh-CN"), {})


class TranslatorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="stellaris-translator-")
        self.cache_path = Path(self._tmp.name) / "cache.json"
        self.http = FakeHttp()
        self.translator = Translator(
            self.cache_path,
            http=self.http,
            provider="mymemory",
            target="zh-CN",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_translate_and_reuse_cache(self):
        result = self.translator.translate("The galaxy is vast.")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.text, "银河系浩瀚无垠。")
        self.assertFalse(result.cached)
        self.assertEqual(len(self.http.calls), 1)
        self.assertEqual(self.http.calls[0][1]["langpair"], "en|zh-CN")

        cached = self.translator.translate("The galaxy is vast.")
        self.assertTrue(cached.cached)
        self.assertEqual(len(self.http.calls), 1)

    def test_translate_fields_and_test_endpoint(self):
        results = self.translator.translate_fields(
            {
                "name": "The galaxy is vast.",
                "description": "Build a better empire.",
                "details": "A new frontier awaits.",
                "empty": "",
            },
            target="zh-CN",
        )
        self.assertEqual(set(results), {"name", "description", "details"})
        self.assertTrue(all(result.ok for result in results.values()))
        self.assertNotIn("empty", results)
        ok, text = self.translator.test()
        self.assertTrue(ok)
        self.assertIn("银河系", text)

    def test_same_language_is_skipped(self):
        result = self.translator.translate("银河系浩瀚无垠", target="zh-CN")
        self.assertTrue(result.skipped)
        self.assertEqual(len(self.http.calls), 0)


class MetadataTests(unittest.TestCase):
    def test_dlc_and_mod_localized_fallbacks(self):
        dlc = DLC(
            key="utopia",
            dir_name="dlc001",
            name="Utopia",
            name_en="Utopia",
            steam_id="",
            category="expansion",
            category_label="资料片",
            dlc_rel_path="dlc/dlc001",
            zip_rel_path="",
            thumbnail=None,
            enabled=True,
            description="Build a better galaxy.",
            details="More text.",
        )
        self.assertEqual(dlc.localized_name("zh-CN"), "Utopia")
        dlc.translated_name = "乌托邦"
        dlc.translated_description = "建设更好的银河。"
        dlc.translation_lang = "zh-CN"
        self.assertEqual(dlc.localized_name("zh-CN"), "乌托邦")
        self.assertEqual(dlc.localized_description("zh-CN"), "建设更好的银河。")
        self.assertEqual(dlc.localized_name("ja"), "Utopia")
        self.assertTrue(dlc.has_translation("zh-CN"))
        self.assertFalse(dlc.has_translation("ja"))

        mod = Mod(
            name="UI Overhaul",
            dir_name="ui",
            path=None,
            descriptor_path=None,
            mod_rel="mod/ui",
            source="local",
            enabled=False,
            description="A cleaner interface.",
        )
        mod.translated_name = "界面重制"
        mod.translation_lang = "zh-CN"
        self.assertEqual(mod.localized_name("zh-CN"), "界面重制")
        self.assertEqual(mod.localized_description("zh-CN"), "A cleaner interface.")

    def test_settings_keep_translation_preferences(self):
        settings = Settings(
            translate_target="ja",
            translate_provider="libretranslate",
            translate_endpoint="http://127.0.0.1:5000",
        )
        restored = Settings.from_dict(settings.to_dict())
        self.assertEqual(restored.translate_target, "ja")
        self.assertEqual(restored.translate_provider, "libretranslate")
        self.assertTrue(restored.translate_enabled)

    def test_translation_ok_flag(self):
        self.assertTrue(Translation("ok").ok)
        self.assertFalse(Translation("x", error="boom").ok)


if __name__ == "__main__":
    unittest.main()
