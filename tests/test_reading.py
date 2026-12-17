"""Offline reader, result-list and GitHub translation regressions."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from launcher.services.github import Repo
from launcher.services.guide import GuideResult
from launcher.services.translate import TranslateError
from launcher.services.web import Page
from launcher.ui.dialogs import RepoDialog
from launcher.ui.main_window import LauncherWindow


def sample(title="Exploration"):
    return Page("https://example.org/story", title, "", "Survey distant stars.", "Wiki")


class ReadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.dict(os.environ, STELLARIS_LAUNCHER_HOME=temp.name))
        with patch.object(LauncherWindow, "_detect", return_value=None), \
                patch.object(LauncherWindow, "_load_news"), patch.object(LauncherWindow, "run_task"):
            self.w = LauncherWindow()
        self.addCleanup(self.w.close)
        self.g, self.d = self.w.guide_page, self.w.discover_page
        self.w.run_task = lambda fn, done, fail, message: done(fn())
        self.enterContext(patch("launcher.services.translate.time.sleep"))
        self.request = self.enterContext(patch.object(self.w.translator, "_request",
            side_effect=lambda text, source, target: "译 " + text))

    def test_guide_switch_and_ai_use_original(self):
        page = sample()
        self.g._show_page(page)
        bar = self.g.translation
        bar.button.click()
        self.assertEqual(self.g.reader.toPlainText(), "译 " + page.text)
        self.assertEqual(self.g.page_title.text(), "译 Exploration")
        with patch.object(self.w, "ask_ai_about") as ask:
            self.g._ask_ai()
            ask.assert_called_once_with(page)
        bar.button.click()
        self.assertEqual(self.g.reader.toPlainText(), page.text)
        bar.button.click()
        self.assertEqual(self.request.call_count, 2)

    def test_search_cards_keep_original_links(self):
        item = GuideResult("Exploration", "https://example.org", "Survey the galaxy.")
        with patch.object(self.g, "_read") as read:
            self.g._render_results([item], "stars")
            self.g.result_translation.toggle()
            card = self.g.result_box.itemAt(0).widget()
            self.assertEqual(card.title.text(), "译 Exploration")
            self.assertTrue(card.snippet.text().startswith("译 "))
            card.clicked.emit()
            read.assert_called_once_with(item)
            self.assertEqual(self.g.results[0].title, "Exploration")
            self.g.result_translation.toggle()
            self.assertEqual(card.snippet.text(), item.snippet)

    def test_github_preserves_name_and_code(self):
        repo = Repo("demo/stars", "Star map")
        with patch.object(self.w.github, "search", return_value=([repo], 1)):
            self.d._load_featured()
        self.d.repo_translation.toggle()
        card = self.d.repo_box.itemAt(0).widget()
        self.assertEqual(card.description.text(), "译 Star map")
        self.assertEqual(repo.description, "Star map")
        content = "## Star map\nRun `map.py` now.\n```py\nprint('private')\n```\n[site](https://example.org)"
        dialog = RepoDialog(self.w, repo, readme=content, on_install=lambda: None, open_url=lambda url: None)
        dialog.translation.toggle()
        self.assertIn("译 Star map", dialog.reader.toPlainText())
        self.assertIn("`map.py`", dialog.reader.toPlainText())
        self.assertNotIn("private", str(self.request.call_args_list))
        self.assertNotIn("example.org", str(self.request.call_args_list))
        dialog.translation.toggle()
        self.assertEqual(dialog.reader.toPlainText(), content)
        dialog.reject()

    def test_discover_links_cache_and_original(self):
        page = sample()
        url = "https://example.org/?a=one&b=two"
        page.text += "\n\n" + url
        self.d._show_page(page)
        self.d.translation.toggle()
        self.assertIn(url, self.d.reader.toPlainText())
        self.assertNotIn("example.org", str(self.request.call_args_list))
        self.assertIn("a=one&amp;b=two", self.d.reader.toHtml())
        self.d._show_page(page)
        self.d.translation.toggle()
        self.assertIn("缓存", self.d.translation.status.text())
        self.assertEqual(self.request.call_count, 2)
        with patch.object(self.w, "open_url") as launch:
            self.d._open_current()
            launch.assert_called_once_with(page.url)

    def test_auto_opt_in_and_language_changes(self):
        self.d._show_page(sample())
        self.request.assert_not_called()
        self.w.settings.translate_auto_reader = True
        self.d._show_page(sample())
        self.assertTrue(self.d.translation.showing)
        self.w.translator.target = "ja"
        self.d.refresh_translations()
        self.assertEqual(self.d.reader.toPlainText(), sample().text)
        self.assertFalse(self.d.translation.showing)
        self.d.translation.toggle()
        self.assertEqual(self.request.call_args.args[-1], "ja")
        self.w.settings.translate_enabled = False
        self.d.refresh_translations()
        self.assertTrue(self.d.translation.isHidden())
        self.assertEqual(self.d.reader.toPlainText(), sample().text)
        self.g._show_page(sample())
        self.assertTrue(self.g.translation.isHidden())

    def test_no_same_language_request(self):
        self.g._show_page(Page("https://example.org", "星海", "", "探索银河。", "Wiki"))
        self.g.translation.toggle()
        self.request.assert_not_called()
        self.assertEqual(self.g.translation.status.text(), "无需翻译")

    def test_stale_translation_and_cancel(self):
        tasks = []
        self.w.run_task = lambda fn, done, fail, message: tasks.append((fn, done))
        self.d._show_page(sample())
        self.d.translation.toggle()
        work, done = tasks.pop()
        ready = work()
        self.d._show_page(sample("Technology"))
        done(ready)
        self.assertEqual(self.d.page_title.text(), "Technology")
        self.d.translation.toggle()
        work, done = tasks.pop()
        self.d.translation.toggle()
        done(work())
        self.assertEqual(self.d.translation.status.text(), "已取消")
        self.assertFalse(self.d.translation.showing)

    def test_late_read_cannot_replace_new_article(self):
        callbacks = []
        self.w.run_task = lambda fn, done, fail, message: callbacks.append(done)
        self.d._read("https://first.example")
        self.d._read("https://second.example")
        callbacks[1](sample("Second"))
        callbacks[0](sample("First"))
        self.assertEqual(self.d.page_title.text(), "Second")

    def test_failure_preserves_original_and_allows_retry(self):
        self.g._show_page(sample())
        self.request.side_effect = TranslateError("额度耗尽")
        self.g.translation.toggle()
        self.assertIn("额度", self.g.translation.status.text())
        self.assertEqual(self.g.reader.toPlainText(), sample().text)
        self.request.side_effect = lambda *args: "探索"
        self.g.translation.toggle()
        self.assertEqual(self.g.reader.toPlainText(), "探索")

    def test_byte_limit_for_long_paragraphs(self):
        self.w.translator.target = "en"
        self.w.translator.translate("探索银河系" * 201)
        self.assertGreater(self.request.call_count, 1)
        for call in self.request.call_args_list:
            self.assertLessEqual(len(call.args[0].encode("utf8")), 450)

    def test_auto_option_is_persisted(self):
        settings = self.w.settings_page
        self.assertFalse(settings.translate_auto_reader.isChecked())
        settings.translate_auto_reader.setChecked(True)
        with patch.object(self.w, "_rescan"):
            self.assertTrue(settings.save())
        self.assertTrue(self.w.store.load().translate_auto_reader)
