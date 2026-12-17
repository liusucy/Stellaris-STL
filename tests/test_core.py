"""Headless tests for the non-UI core of the launcher.

Run from the project root:

    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from launcher.dlc import scan_dlcs, summary
from launcher.game import GameInstall
from launcher.mods import (
    ModError,
    delete_mod,
    install_zip,
    scan_mods,
    set_mod_enabled,
    version_status,
)
from launcher.paths import human_bytes, is_within, safe_filename
from launcher.profile import LoadProfile
from launcher.services.config import ConfigStore, Settings


class TempGameCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stellaris-test-")
        self.root = Path(self._tmp.name)
        self.game_path = self.root / "game"
        self.data_dir = self.root / "data"
        self.game_path.mkdir()
        self.data_dir.mkdir()
        (self.game_path / "dlc").mkdir()
        (self.data_dir / "mod").mkdir()
        self.game = GameInstall(
            path=self.game_path,
            settings={},
            version="4.6.2",
            raw_version="v4.6.2",
            version_name="Test Version",
            version_display="Test Version v4.6.2",
            mods_compat="4.6.*",
            game_data_dir=self.data_dir,
            exe=None,
            steam_library=None,
        )
        # Avoid scanning the host machine's real workshop during tests.
        self.game.workshop_candidates = lambda: []  # type: ignore[method-assign]
        self.profile = LoadProfile(self.data_dir)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def add_dlc(self, folder: str, content: str) -> Path:
        dlc_dir = self.game_path / "dlc" / folder
        dlc_dir.mkdir()
        path = dlc_dir / f"{folder}.dlc"
        path.write_text(content, encoding="utf-8")
        return path

    def add_local_mod(self, folder: str = "MyMod", name: str = "My Test Mod") -> Path:
        mod_dir = self.data_dir / "mod" / folder
        mod_dir.mkdir()
        (mod_dir / "common").mkdir()
        (mod_dir / "common" / "values.txt").write_text("value = 1\n", encoding="utf-8")
        (mod_dir / "descriptor.mod").write_text(
            f'name="{name}"\npath="mod/{folder}"\n'
            'supported_version="4.6.*"\nversion="1.0.0"\n',
            encoding="utf-8",
        )
        return mod_dir


class ProfileTests(TempGameCase):
    def test_dlc_toggle_and_persistence(self) -> None:
        self.add_dlc(
            "dlc001_test",
            'name="Test Expansion"\nkey="dlc001"\nsteam_id="100"\ncategory="expansion"\n',
        )
        dlcs = scan_dlcs(self.game, self.profile)
        self.assertEqual(len(dlcs), 1)
        dlc = dlcs[0]
        self.assertTrue(dlc.enabled)
        self.assertEqual(dlc.name, "Test Expansion")
        self.assertEqual(dlc.category_group, "资料片")

        self.assertTrue(self.profile.set_dlc_enabled(dlc.dlc_rel_path, False))
        self.profile.save()
        reloaded = LoadProfile(self.data_dir)
        self.assertTrue(reloaded.is_dlc_disabled(dlc.dlc_rel_path))
        self.assertFalse(scan_dlcs(self.game, reloaded)[0].enabled)
        self.assertTrue(dlc.dlc_rel_path.startswith("dlc/"))

        reloaded.set_dlc_enabled(dlc.dlc_rel_path, True)
        reloaded.save()
        self.assertFalse(LoadProfile(self.data_dir).is_dlc_disabled(dlc.dlc_rel_path))

    def test_unknown_keys_and_backup_are_preserved(self) -> None:
        path = self.data_dir / "dlc_load.json"
        path.write_text(
            json.dumps(
                {
                    "disabled_dlcs": ["dlc/old/old.dlc"],
                    "enabled_mods": ["mod/old.mod"],
                    "custom_key": {"keep": True},
                }
            ),
            encoding="utf-8",
        )
        profile = LoadProfile(self.data_dir)
        self.assertEqual(profile.extras["custom_key"], {"keep": True})
        profile.set_dlc_enabled("dlc/new/new.dlc", False)
        profile.save()
        saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["custom_key"], {"keep": True})
        self.assertIn("dlc/new/new.dlc", saved["disabled_dlcs"])
        self.assertTrue(path.with_suffix(".json.bak").is_file())

    def test_set_all_dlcs_is_idempotent(self) -> None:
        rels = ["dlc/a/a.dlc", "dlc/b/b.dlc"]
        self.assertTrue(self.profile.set_all_dlcs(rels, False))
        self.assertFalse(self.profile.set_all_dlcs(rels, False))
        self.assertEqual(len(self.profile.disabled_dlcs), 2)
        self.assertTrue(self.profile.set_all_dlcs(rels, True))
        self.assertEqual(self.profile.disabled_dlcs, [])

    def test_summary_counts(self) -> None:
        self.add_dlc("dlc001_a", 'name="A"\nkey="dlc001"\ncategory="expansion"\n')
        self.add_dlc("dlc002_b", 'name="B"\nkey="dlc002"\ncategory="story_pack"\n')
        dlcs = scan_dlcs(self.game, self.profile)
        self.profile.set_dlc_enabled(dlcs[1].dlc_rel_path, False)
        report = summary(scan_dlcs(self.game, self.profile))
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["enabled"], 1)
        self.assertEqual(report["major"], 1)


class ModTests(TempGameCase):
    def test_local_mod_enable_creates_wrapper_and_delete_cleans_up(self) -> None:
        folder = self.add_local_mod()
        mods = scan_mods(self.game, self.profile)
        self.assertEqual(len(mods), 1)
        mod = mods[0]
        self.assertEqual(mod.name, "My Test Mod")
        self.assertEqual(mod.source, "unregistered")
        self.assertFalse(mod.enabled)
        self.assertIsNone(mod.descriptor_path)

        set_mod_enabled(mod, True, self.game, self.profile)
        wrapper = self.data_dir / "mod" / "MyMod.mod"
        self.assertTrue(wrapper.is_file())
        self.assertIn("mod/MyMod.mod", LoadProfile(self.data_dir).enabled_mods)
        self.assertIn('path="mod/MyMod"', wrapper.read_text(encoding="utf-8"))
        self.assertTrue(mod.enabled)

        message = delete_mod(mod, self.game)
        self.assertIn("已删除", message)
        self.assertFalse(folder.exists())
        self.assertFalse(wrapper.exists())

    def test_workshop_mod_cannot_be_deleted(self) -> None:
        from launcher.mods import Mod

        workshop = self.root / "workshop"
        workshop.mkdir()
        mod = Mod(
            name="Workshop Mod",
            dir_name="123",
            path=workshop,
            descriptor_path=None,
            mod_rel="mod/ugc_123.mod",
            source="workshop",
            enabled=False,
            remote_id="123",
        )
        with self.assertRaises(ModError):
            delete_mod(mod, self.game)

    def test_zip_install_and_marker(self) -> None:
        archive = self.root / "mod.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(
                "CoolMod/descriptor.mod",
                'name="Cool Mod"\npath="mod/CoolMod"\n'
                'supported_version="4.6.*"\nversion="2.0"\n',
            )
            zf.writestr("CoolMod/common/a.txt", "a\n")
        mod = install_zip(archive, self.game, self.profile)
        self.assertEqual(mod.name, "Cool Mod")
        self.assertEqual(mod.source, "local")
        self.assertTrue(mod.deletable)
        self.assertTrue(mod.path.is_dir())
        self.assertTrue((mod.path / ".launcher.json").is_file())
        wrapper = self.data_dir / "mod" / "Cool Mod.mod"
        self.assertTrue(wrapper.is_file())
        marker = json.loads((mod.path / ".launcher.json").read_text(encoding="utf-8"))
        self.assertTrue(marker["managed"])
        delete_mod(mod, self.game)
        self.assertFalse(mod.path.exists())
        self.assertFalse(wrapper.exists())

    def test_zip_path_traversal_is_rejected(self) -> None:
        archive = self.root / "evil.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("../evil.txt", "x")
        with self.assertRaises(ModError):
            install_zip(archive, self.game, self.profile)
        self.assertFalse((self.root / "evil.txt").exists())

    def test_version_compatibility(self) -> None:
        self.assertEqual(version_status("4.6.*", self.game)[1], "green")
        self.assertEqual(version_status("4.6.2", self.game)[1], "green")
        self.assertEqual(version_status("4.7.*", self.game)[1], "red")
        self.assertEqual(version_status("", self.game)[1], "muted")


class UtilityTests(unittest.TestCase):
    def test_safe_filename(self) -> None:
        self.assertNotIn("/", safe_filename("a/b"))
        self.assertNotIn("..", safe_filename(".."))
        self.assertNotEqual(safe_filename("CON"), "CON")
        self.assertEqual(safe_filename("  "), "mod")

    def test_is_within(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="stellaris-path-"))
        try:
            child = root / "child"
            child.mkdir()
            self.assertTrue(is_within(child, root))
            self.assertFalse(is_within(root, child))
            self.assertFalse(is_within(root / ".." / "other", child))
        finally:
            import shutil

            shutil.rmtree(root, ignore_errors=True)

    def test_human_bytes(self) -> None:
        self.assertEqual(human_bytes(0), "0 B")
        self.assertEqual(human_bytes(1024), "1.0 KB")

    def test_settings_roundtrip(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="stellaris-config-"))
        try:
            path = root / "config.json"
            store = ConfigStore(path)
            self.assertIsInstance(store.settings, Settings)
            store.save(
                Settings(
                    github_token="token",
                    skip_launcher=False,
                    extra_args="-nolog",
                    last_page=2,
                )
            )
            loaded = ConfigStore(path).settings
            self.assertEqual(loaded.github_token, "token")
            self.assertFalse(loaded.skip_launcher)
            self.assertEqual(loaded.last_page, 2)
        finally:
            import shutil

            shutil.rmtree(root, ignore_errors=True)


class UiSmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._home = tempfile.TemporaryDirectory(prefix="stellaris-ui-")
        os.environ["STELLARIS_LAUNCHER_HOME"] = cls._home.name
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls) -> None:
        cls._home.cleanup()

    def test_window_and_pages_construct(self) -> None:
        from launcher.ui.main_window import LauncherWindow
        from launcher.ui.theme import apply_theme

        apply_theme(self.app)
        from unittest.mock import patch
        jobs = patch.object(LauncherWindow, "run_task")
        jobs.start()
        self.addCleanup(jobs.stop)
        with patch.object(LauncherWindow, "_load_news"):
            window = LauncherWindow()
        window.resize(1280, 840)
        window.show()
        self.app.processEvents()
        for page in ("home", "dlc", "mods", "guide", "ai", "discover", "settings"):
            window.navigate(page, persist=False)
            self.app.processEvents()
            self.assertEqual(window._current_page, page)
        window.close()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
