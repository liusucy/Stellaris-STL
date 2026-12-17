"""Local-only desktop regression tests with synthetic game data."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QMessageBox

from launcher.dlc import DLC
from launcher.game import GameInstall
from launcher.mods import Mod, ModError
from launcher.profile import LoadProfile, ProfileError
from launcher.ui.main_window import LauncherWindow
from launcher.ui.theme import apply_theme


class Management(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        apply_theme(cls.qt)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = patch.dict(os.environ, STELLARIS_LAUNCHER_HOME=str(root))
        env.start()
        self.addCleanup(env.stop)
        with patch.object(LauncherWindow, "_detect", return_value=None), \
             patch.object(LauncherWindow, "_load_news"), patch.object(LauncherWindow, "run_task"):
            w = self.w = LauncherWindow()
        self.addCleanup(w.close)
        w.game = GameInstall(Path("D:/Steam/steamapps/common/Stellaris"), {}, "4.6.2",
                             "", "Corona Borealis", "", "4.6.*", root, None)
        w.news_loading = False
        w.sync_text = "本地扫描完成"
        w.profile = LoadProfile(root)
        w.game.mod_dir.mkdir()
        for i, (name, version) in enumerate([
            ("星港界面优化", "4.6.*"), ("Extra Events", "4.5.*"), ("银河地图", "4.6.*"),
            ("星图汉化补丁", "4.6.*"), ("Stellar Music", ""),
        ]):
            path = w.game.mod_dir / str(i)
            path.mkdir()
            wrapper = path.with_suffix(".mod")
            wrapper.write_text('name="Test"', encoding="utf-8")
            m = Mod(name, path.name, path, wrapper, f"mod/{i}.mod",
                    "workshop" if i == 1 else "local", i < 3, remote_id=str(1000+i),
                    supported_version=version, author="Atlas", tags=["Space"], broken=i == 3,
                    deletable=i != 1)
            w.mods.append(m)
        w.profile.enabled_mods = ["mod/2.mod", "mod/0.mod", "mod/1.mod"]
        w.dlcs = [DLC(str(i), name, name, name, str(i), "expansion", "资料片",
                      f"dlc/{i}.dlc", "", None, True)
                  for i, name in enumerate(("星域 A", "星域 B", "独立内容"))]
        self.p = w.mods_page
        w._refresh_views()
        w.resize(1120, 740)
        w.show()
        self.qt.processEvents()

    def test_filtered_actions_and_order(self):
        p = self.p
        p.sort_filter.setCurrentIndex(2)
        self.assertEqual([m.mod_rel for m in p._visible[:3]], self.w.profile.enabled_mods)
        p.select_all.click()
        p.mod_search.setText("atlas sPACE 1001")
        self.assertEqual(p._targets(), [])
        p.refresh_installed()
        self.assertEqual(p._targets(), [self.w.mods[1]])
        self.assertFalse(p.bulk_delete.isEnabled())
        p.bulk_disable.click()
        self.assertEqual(LoadProfile(self.w.game.game_data_dir).enabled_mods, ["mod/2.mod", "mod/0.mod"])
        self.assertFalse(p.select_all.isChecked())

    def test_review_and_reset(self):
        self.w.home.review_stat.clicked.emit()
        self.assertEqual(self.w._current_page, "mods")
        self.assertEqual({m.remote_id for m in self.p._visible}, {"1001", "1003"})
        self.p.show_installed()
        self.assertEqual(len(self.p._visible), 5)
        self.p.select_all.click()
        self.p._rows[0].checkbox.click()
        self.assertFalse(self.p.select_all.isChecked())
        self.assertEqual(len(self.p.selected), 4)

    def test_batch_only_saves_once(self):
        w = self.w
        with patch.object(w.profile, "save", wraps=w.profile.save) as save:
            self.assertEqual(w.set_mods_enabled(w.mods, False), (3, []))
            save.assert_called_once()
        self.assertEqual(LoadProfile(w.game.game_data_dir).enabled_mods, [])

    def test_save_failure_rolls_back(self):
        w = self.w
        before = w.profile.as_dict()
        with patch.object(w.profile, "save", side_effect=ProfileError("test")):
            with self.assertRaises(ModError):
                w.set_mods_enabled(w.mods, False)
            with self.assertRaises(ProfileError):
                w.set_all_dlcs(False)
        self.assertEqual(w.profile.as_dict(), before)
        self.assertTrue(w.mods[0].enabled and w.dlcs[0].enabled)

    def test_delete_only_local_visible(self):
        p = self.p
        p.select_all.click()
        p.status_filter.setCurrentIndex(1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            p._bulk_delete()
        self.assertEqual([m.remote_id for m in self.w.mods], ["1001", "1003", "1004"])
        self.assertTrue(self.w.mods[0].path.is_dir())
        self.assertEqual(LoadProfile(self.w.game.game_data_dir).enabled_mods, ["mod/1.mod"])

    def test_dlc_filter_and_count(self):
        d = self.w.dlc_page
        d.search.setText("星域")
        self.assertFalse(d.disable_all.isEnabled())
        d.refresh()
        self.assertIn("(2)", d.disable_all.text())
        d.disable_all.click()
        self.assertEqual([m.enabled for m in self.w.dlcs], [False, False, True])
        self.assertEqual(self.w.set_all_dlcs(True), 2)
        self.assertEqual(self.w.set_all_dlcs(True), 0)

    def test_setup_without_game(self):
        self.w.game = None
        self.w.home.refresh()
        self.w.home.hero.play_button.click()
        self.assertEqual(self.w._current_page, "settings")

    def test_compact_layout_and_search(self):
        w = self.w
        for key, edit in (("mods", self.p.mod_search), ("dlc", w.dlc_page.search)):
            w.navigate(key, persist=False)
            self.qt.processEvents()
            w.focus_search()
            self.assertIs(w.focusWidget(), edit)
        grid = w.dlc_page.grid
        self.assertEqual(grid.heightForWidth(680), 202)
        self.assertEqual(grid.heightForWidth(640), 418)
        self.assertEqual(w.home.scroll.verticalScrollBar().maximum(), 0)

    def test_selection_does_not_follow_a_new_profile(self):
        self.p.select_all.click()
        self.w.profile = LoadProfile(self.w.game.game_data_dir)
        self.p.refresh_installed()
        self.assertEqual(self.p._targets(), [])

    def test_workshop_key_changes_without_restart(self):
        self.assertTrue(self.p.workshop_bar.isHidden())
        self.w.settings.steam_api_key = "demo"
        self.p.refresh()
        self.assertFalse(self.p.workshop_bar.isHidden())
        self.assertTrue(self.p.workshop_notice.isHidden())
        self.w.settings.steam_api_key = ""
        self.p.refresh()
        self.assertTrue(self.p.workshop_bar.isHidden())
        self.assertFalse(self.p.workshop_notice.isHidden())

    def test_network_check_uses_unsaved_proxy(self):
        page = self.w.settings_page
        page.proxy.setText("http://localhost:8080")
        def task(fn, done, error, *args):
            done(fn())
        with patch.object(self.w, "run_task", task), patch(
            "launcher.ui.pages.settings_page.check_network", return_value="demo"
        ) as probe:
            page.net_button.click()
            self.assertEqual(probe.call_args.args[0], "http://localhost:8080")
            self.assertEqual(page.net_status.text(), "demo")
            self.assertTrue(page.net_button.isEnabled())
            self.assertEqual(self.w.settings.proxy, "")

    @unittest.skipUnless(os.name == "nt", "Windows setup")
    def test_persist_only_after_verification(self):
        from launcher.services.ai import AIClient
        from launcher.services import ai_env
        page = self.w.settings_page
        self.w.open_ai_settings()
        page.ai_key.setText("synthetic-value")
        def task(fn, done, error, *args):
            done(fn())
        with patch.object(self.w, "run_task", task), patch.object(AIClient, "test") as verify, \
             patch.object(ai_env, "_user_value", return_value=None) as read_key, \
             patch.object(ai_env, "_set_user_value") as write_key, \
             patch.object(self.w, "_rescan"), patch.dict(os.environ):
            verify.return_value = (False, "模拟连接故障")
            page.save_env.click()
            write_key.assert_not_called()
            self.assertTrue(page.save_env.isEnabled())
            self.assertFalse(page.save())
            verify.return_value = (True, "OK")
            write_key.side_effect = lambda data: setattr(read_key, "return_value", data)
            with patch("ctypes.windll.user32.SendMessageTimeoutW"):
                page.save_env.click()
            self.assertEqual(self.w._current_page, "ai")
            self.assertTrue(self.w.ai.ready)
            self.assertEqual(self.w.ai.key_source, ai_env.APP_KEY)
            self.assertEqual(self.w.ai.api_key, "synthetic-value")
            self.assertEqual(page.ai_key.text(), "")
            self.assertNotIn("synthetic-value", self.w.store.path.read_text(encoding="utf-8"))

    def test_save_migrates_game_data_and_restores_default(self):
        with tempfile.TemporaryDirectory() as temp:
            source, target = Path(temp) / "原目录", Path(temp) / "新目录"
            source.mkdir()
            (source / "settings.txt").write_bytes(b"sample")
            page = self.w.settings_page
            self.w.game.game_data_dir = source
            self.w.game.settings["gameDataPath"] = str(source)
            def scan():
                self.w.game.game_data_dir = Path(self.w.settings.docs_path or source)
            with patch.object(page.locations, "confirm", return_value=True), \
                    patch.object(self.w, "_rescan", side_effect=scan):
                page.docs_path.setText(str(target))
                self.assertTrue(page.save())
                self.assertEqual((target / "settings.txt").read_bytes(), b"sample")
                self.assertFalse((source / "settings.txt").exists())
                page.docs_path.clear()
                self.assertTrue(page.save())
                self.assertFalse((target / "settings.txt").exists())
                self.assertEqual((source / "settings.txt").read_bytes(), b"sample")

    def test_cancel_and_failed_save_leave_game_data(self):
        from launcher import storage
        with tempfile.TemporaryDirectory() as temp:
            source, target = Path(temp) / "primary", Path(temp) / "target"
            source.mkdir()
            (source / "dlc_load.json").write_bytes(b"{}")
            page = self.w.settings_page
            self.w.game.game_data_dir = source
            page.docs_path.setText(str(target))
            page.locations.launcher.setText(str(Path(temp) / "new_launcher"))
            with patch.object(page.locations, "confirm", return_value=False):
                self.assertFalse(page.save())
            self.assertFalse((target / "dlc_load.json").exists())
            with patch.object(page.locations, "confirm", return_value=True), \
                    patch.object(self.w, "save_settings", return_value=False):
                self.assertFalse(page.save())
            self.assertEqual((source / "dlc_load.json").read_bytes(), b"{}")
            self.assertIsNone(storage.pending(page.locations.base))

    def test_appearance_presets_and_reset(self):
        page = self.w.settings_page
        panel = page.wallpaper
        for index in (1, 2, 3):
            panel.choices.setCurrentIndex(index)
            self.assertFalse(self.w.backdrop.image.isNull())
        panel.level.setValue(45)
        self.assertEqual(self.w.backdrop.brightness, 45)
        with patch.object(self.w, "_rescan"):
            self.assertTrue(page.save())
        self.assertEqual(self.w.store.load().wallpaper, "dawn")
        panel.reset()
        self.assertTrue(self.w.backdrop.image.isNull())

    def test_import_wallpaper_survives_source_removal(self):
        from launcher.ui.wallpaper import stored
        from PySide6.QtGui import QImage
        page = self.w.settings_page
        panel = page.wallpaper
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "中文 图片.png"
            img = QImage(80, 45, QImage.Format.Format_RGB32)
            img.fill(0xff225599)
            self.assertTrue(img.save(str(path)))
            panel.load_image(path)
            with patch.object(self.w, "_rescan"):
                self.assertTrue(page.save())
            self.assertTrue(path.exists())
        saved = self.w.store.load()
        self.assertEqual(saved.wallpaper, "custom")
        self.assertFalse(stored(saved.wallpaper_file).isNull())
        self.assertTrue(stored("../file.png").isNull())
        self.assertNotIn(str(path), self.w.store.path.read_text())

    def test_bad_wallpaper_does_not_replace_preview(self):
        panel = self.w.settings_page.wallpaper
        panel.choices.setCurrentIndex(2)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "invalid.jpg"
            path.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                panel.load_image(path)
        self.assertEqual(panel.choices.currentData(), "veil")

    def test_schedule_settings_and_logs(self):
        from launcher import storage
        with tempfile.TemporaryDirectory() as temp:
            page = self.w.settings_page
            self.w.game.game_data_dir = Path(temp) / "game"
            cfg, log = Path(temp) / "cfg", Path(temp) / "log"
            page.locations.config.setText(str(cfg))
            page.locations.logs.setText(str(log))
            with patch.object(page.locations, "confirm", return_value=True), \
                    patch.object(self.w, "_rescan"):
                self.assertTrue(page.save())
            plan = storage.layout(page.locations.base, planned=True)
            self.assertEqual(plan.config, cfg.resolve())
            self.assertEqual(plan.logs, log.resolve())
            self.assertNotEqual(self.w.store.path.parent, cfg)

    def test_two_settings_locations(self):
        from launcher import storage
        from launcher.paths import app_home
        with tempfile.TemporaryDirectory() as temp:
            self.w.game.game_data_dir = Path(temp) / "原游戏目录"
            self.w.game.game_data_dir.mkdir()
            game = Path(temp) / "游戏 数据"
            target = Path(temp) / "启动器 数据"
            page = self.w.settings_page
            page.docs_path.setText(str(game))
            page.locations.launcher.setText(str(target))
            with patch.object(page.locations, "confirm", return_value=True), \
                 patch.object(self.w, "_rescan"):
                self.assertTrue(page.save())
                self.assertEqual(Path(self.w.settings.docs_path), game.resolve())
                self.assertTrue(game.is_dir())
                self.assertEqual(storage.pending(app_home()), target.resolve())
                page.locations.launcher.clear()
                self.assertTrue(page.save())
                self.assertIsNone(storage.pending(app_home()))

    def test_ai_check_uses_saved_configuration(self):
        from launcher.services.ai import AIClient
        page = self.w.ai_page
        with patch.object(self.w, "run_task", lambda fn, ok, bad, label: ok(fn())), \
             patch("launcher.ui.main_window.lookup", return_value=("demo", "OPENAI_API_KEY")), \
             patch.object(AIClient, "test", return_value=(True, "OK")) as call:
            page.check_button.click()
            call.assert_called_once()
            self.assertIn("问答通过", page.check_status.text())
            self.assertIn("OPENAI_API_KEY", page.ai_hint.text())
            self.assertEqual(page._messages, [])

    def test_ai_check_without_saved_credentials(self):
        page = self.w.ai_page
        with patch("launcher.ui.main_window.lookup", return_value=("", "")), \
             patch.object(self.w, "run_task") as task:
            page.check_button.click()
            task.assert_not_called()
            self.assertIn("没有读取到", page.check_status.text())
