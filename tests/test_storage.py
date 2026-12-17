"""Filesystem tests use synthetic files. Never launch the installed game."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

from launcher import paths, storage
from launcher.game import GameInstall, GameLaunchError
from launcher.services.config import ConfigStore, Settings


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / "default"
        self.new = self.root / "星海 启动器"
        self.game = self.root / "群星 本地"
        self.game.mkdir()
        self.base.mkdir()
        config = ConfigStore(self.base / "config.json")
        config.save(Settings(docs_path=str(self.game)))
        for key in ["cache/downloads/test.zip", "logs/launcher.log", "state.json",
                    "training/guide-qa.md", "cache/translations.json", "unrelated"]:
            p = self.base / key
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"original")
        self.install = GameInstall(self.root / "bin", {}, "4.6.2", "", "", "", "",
                                   self.game, self.root / "bin/stellaris.exe", custom_userdir=True)
        self.install.path.mkdir()
        self.install.exe.touch()

    def test_split_config_logs_round_trip(self):
        config = self.root / "配置"
        logs = self.root / "日志"
        old_logs = self.base / "logs"
        (old_logs / "launcher.log.1").write_bytes(b"prior")
        (old_logs / "unrelated.txt").touch()
        with patch.dict(os.environ, STELLARIS_LAUNCHER_HOME=str(self.base)), \
                patch.object(paths, "_session_home", None):
            plan = storage.Layout(self.base, config, logs)
            storage.plan_layout(self.base, plan)
            self.assertEqual(paths.config_path(), self.base / "config.json")
            self.assertEqual(paths.logs_dir(), old_logs)
            self.assertEqual(storage.layout(self.base, planned=True), plan)
            paths.start_storage()
            self.assertEqual(paths.config_path(), config / "config.json")
            self.assertEqual(paths.logs_dir(), logs)
            self.assertEqual((logs / "launcher.log.1").read_bytes(), b"prior")
            self.assertTrue((old_logs / "unrelated.txt").exists())
            self.assertFalse((old_logs / "launcher.log").exists())
            self.assertFalse((self.base / "config.json").exists())
            self.assertTrue((self.base / "state.json").exists())
            store = ConfigStore()
            store.settings.wallpaper = "veil"
            store.save()
            paths.start_storage()
            self.assertEqual(ConfigStore().settings.wallpaper, "veil")
            storage.plan_layout(self.base, storage.Layout.make(self.base))
            paths.start_storage()
            self.assertEqual(paths.config_path(), self.base / "config.json")
            self.assertEqual(paths.logs_dir(), old_logs)
            self.assertEqual(ConfigStore().settings.wallpaper, "veil")
            self.assertFalse((config / "config.json").exists())
            self.assertFalse((logs / "launcher.log").exists())

    def test_config_only_then_move_launcher(self):
        config = self.root / "private"
        storage.plan_layout(self.base, storage.Layout.make(self.base, str(config)))
        storage.activate(self.base)
        self.assertTrue((self.base / "logs/launcher.log").exists())
        (self.base / "wallpapers").mkdir()
        (self.base / "wallpapers/wall.jpg").write_bytes(b"wall")
        storage.plan_layout(self.base, storage.Layout.make(self.new, str(config)))
        storage.activate(self.base)
        self.assertTrue((config / "config.json").exists())
        self.assertFalse((self.new / "config.json").exists())
        self.assertEqual((self.new / "wallpapers/wall.jpg").read_bytes(), b"wall")
        self.assertTrue((self.new / "logs/launcher.log").exists())
        self.assertFalse((self.base / "logs/launcher.log").exists())

    def test_log_only_and_cancel_pending(self):
        logs = self.root / "logs"
        selected = storage.Layout.make(self.base, logs=str(logs))
        storage.plan_layout(self.base, selected)
        storage.activate(self.base)
        self.assertTrue((logs / "launcher.log").exists())
        self.assertTrue((self.base / "config.json").exists())
        storage.plan_layout(self.base, storage.Layout.make(self.new))
        storage.write_pointer(self.base, storage.cancel_pending(storage.read_pointer(self.base)))
        self.assertEqual(storage.layout(self.base), selected)
        self.assertIsNone(storage.pending(self.base))

    def test_simultaneous_migration_stops_before_conflict(self):
        choice = storage.Layout(self.new, self.root / "cfg", self.root / "logs")
        storage.plan_layout(self.base, choice)
        (choice.logs / "launcher.log").write_bytes(b"mine")
        with self.assertRaises(ValueError):
            storage.activate(self.base)
        self.assertTrue((self.base / "config.json").exists())
        self.assertTrue((self.base / "logs/launcher.log").exists())
        self.assertEqual((choice.logs / "launcher.log").read_bytes(), b"mine")
        self.assertEqual(storage.current(self.base), self.base)

    def test_split_rollback_failure(self):
        choice = storage.Layout(self.new, self.root / "cfg", self.root / "logs")
        storage.plan_layout(self.base, choice)
        with patch.object(storage, "write_pointer", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                storage.activate(self.base)
        self.assertTrue((self.base / "config.json").exists())
        self.assertTrue((self.base / "logs/launcher.log").exists())
        self.assertEqual(storage.current(self.base), self.base)

    def test_reject_unsafe_locations(self):
        for cfg, log in ((self.new, self.new), (self.new, self.new / "log"),
                         (self.base / "cache", self.new)):
            with self.assertRaises(ValueError):
                storage.plan_layout(self.base, storage.Layout(self.base, cfg, log))

    def test_app_move_verified_and_return(self):
        storage.schedule(self.base, self.new, reuse=False, move=True)
        self.assertTrue((self.base / "config.json").exists())
        self.assertEqual(storage.activate(self.base), self.new)
        self.assertEqual(storage.current(self.base), self.new)
        self.assertEqual({p.name for p in self.base.iterdir()}, {"storage.json", "unrelated"})
        self.assertEqual((self.new / "training/guide-qa.md").read_bytes(), b"original")
        (self.new / "state.json").write_bytes(b"latest")
        storage.schedule(self.base, self.base, reuse=False, move=True)
        self.assertEqual(storage.activate(self.base), self.base)
        self.assertEqual((self.base / "state.json").read_bytes(), b"latest")
        self.assertEqual((self.base / "unrelated").read_bytes(), b"original")
        self.assertFalse(any(self.new.iterdir()))

    def test_failed_switch_keeps_originals(self):
        storage.schedule(self.base, self.new, reuse=False, move=True)
        with patch.object(storage, "write_pointer", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                storage.activate(self.base)
        self.assertEqual(storage.current(self.base), self.base)
        self.assertTrue((self.base / "config.json").is_file())
        self.assertEqual((self.base / "cache/downloads/test.zip").read_bytes(), b"original")

    def test_damaged_copy_prevents_activation(self):
        storage.schedule(self.base, self.new, reuse=False, move=True)
        def broken(src, dst, size):
            dst.write(b"bad")
        with patch.object(storage.shutil, "copyfileobj", side_effect=broken):
            with self.assertRaises(ValueError):
                storage.activate(self.base)
        self.assertEqual(storage.current(self.base), self.base)
        self.assertTrue((self.base / "config.json").exists())
        self.assertEqual((self.base / "state.json").read_bytes(), b"original")

    def test_cleanup_only_unchanged_and_verified(self):
        for name in ("save games", "logs", "mod"):
            (self.game / name).mkdir()
            (self.game / name / "file").write_bytes(b"abc")
        (self.game / "unmanaged").write_bytes(b"abc")
        move = storage.stage(self.game, self.new, game=True)
        (self.game / "save games/file").write_bytes(b"new")
        dst = self.new / "mod/file"
        old = dst.stat()
        dst.write_bytes(b"bad")
        os.utime(dst, ns=(old.st_atime_ns, old.st_mtime_ns))
        (self.game / "logs/new").touch()
        move.finish()
        self.assertTrue((self.game / "unmanaged").exists())
        self.assertEqual((self.game / "save games/file").read_bytes(), b"new")
        self.assertEqual((self.game / "mod/file").read_bytes(), b"abc")
        self.assertFalse((self.game / "logs/file").exists())
        self.assertTrue((self.game / "logs/new").exists())
        self.assertEqual((self.new / "logs/file").read_bytes(), b"abc")

    def test_game_conflict_and_identical_retry(self):
        self.new.mkdir()
        src, dst = self.game / "settings.txt", self.new / "settings.txt"
        src.write_bytes(b"current")
        dst.write_bytes(b"old")
        with self.assertRaises(ValueError):
            storage.stage(self.game, self.new, game=True)
        self.assertEqual(dst.read_bytes(), b"old")
        self.assertEqual(src.read_bytes(), b"current")
        dst.write_bytes(b"current")
        storage.stage(self.game, self.new, game=True).finish()
        self.assertFalse(src.exists())
        self.assertEqual(dst.read_bytes(), b"current")

    def test_skips_linked_folder(self):
        folder = self.game / "mod"
        folder.mkdir()
        (folder / "external").touch()
        real = storage.linked
        with patch.object(storage, "linked", side_effect=lambda p: p == folder or real(p)):
            move = storage.stage(self.game, self.new, game=True)
            move.finish()
        self.assertEqual(move.skipped, 1)
        self.assertTrue((folder / "external").exists())
        self.assertFalse((self.new / "mod").exists())

    def test_locked_source_survives(self):
        original = self.game / "settings.txt"
        original.write_bytes(b"abc")
        move = storage.stage(self.game, self.new, game=True)
        with patch.object(Path, "unlink", side_effect=PermissionError):
            self.assertIn("保留", move.finish())
        self.assertTrue(original.exists())
        self.assertTrue((self.new / "settings.txt").exists())

    def test_legacy_copy_and_restart(self):
        with patch.dict(os.environ, STELLARIS_LAUNCHER_HOME=str(self.base)), \
                patch.object(paths, "_session_home", None):
            paths.start_storage()
            storage.schedule(self.base, self.new, reuse=False)
            self.assertEqual(paths.app_home(), self.base)
            self.assertEqual(storage.pending(self.base), self.new)
            paths.start_storage()
            self.assertEqual(paths.app_home(), self.new)
            self.assertEqual(ConfigStore().settings.docs_path, str(self.game))
            self.assertEqual(paths.logs_dir(), self.new / "logs")
            self.assertEqual(paths.state_path(), self.new / "state.json")
            self.assertEqual(paths.config_path(), self.new / "config.json")
            self.assertEqual(paths.cache_dir(), self.new / "cache")
            for name in ("logs/launcher.log", "state.json", "training/guide-qa.md",
                         "cache/downloads/test.zip", "cache/translations.json"):
                self.assertEqual((self.new / name).read_bytes(), b"original")
                self.assertTrue((self.base / name).is_file())
            self.assertFalse((self.new / "unrelated").exists())
            self.assertFalse((self.new / storage.POINTER).exists())
            self.assertEqual(paths.start_storage(), self.new)
            storage.schedule(self.base, self.base, reuse=True)
            self.assertEqual(paths.start_storage(), self.base)
            self.assertTrue((self.new / "config.json").is_file())

    def test_no_merge_when_filled_after_scheduling(self):
        storage.schedule(self.base, self.new, reuse=False)
        other = self.new / "keep"
        other.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            storage.activate(self.base)
        self.assertEqual(storage.current(self.base), self.base)
        self.assertEqual(other.read_bytes(), b"keep")

    def test_no_unrelated_config(self):
        self.new.mkdir()
        (self.new / "config.json").write_text("{}")
        with self.assertRaises(ValueError):
            storage.schedule(self.base, self.new, reuse=True)

    def test_cancel(self):
        storage.schedule(self.base, self.new, reuse=False)
        storage.schedule(self.base, self.base, reuse=True)
        self.assertEqual(storage.activate(self.base), self.base)
        self.assertFalse(any(self.new.iterdir()))

    def test_disconnected_storage(self):
        storage.schedule(self.base, self.new, reuse=False)
        self.new.rmdir()
        with self.assertRaises(OSError):
            storage.activate(self.base)
        self.assertEqual(storage.current(self.base), self.base)

    def test_copy_game(self):
        for key in ("save games/test.sav", "mod/中文.mod", "dlc_load.json", "settings.txt",
                    "screenshots/game.png", "user_empire_designs_v2.txt", "other/test.bin"):
            p = self.game / key
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(b"sample")
        self.assertEqual(storage.copy_selected(self.game, self.new, game=True), 0)
        self.assertTrue((self.game / "save games/test.sav").is_file())
        self.assertEqual((self.new / "save games/test.sav").read_bytes(), b"sample")
        self.assertTrue((self.new / "mod/中文.mod").is_file())
        self.assertFalse((self.new / "other").exists())
        with self.assertRaises(ValueError):
            storage.copy_selected(self.game, self.new, game=True)

    def test_invalid_paths(self):
        for path in ("relative", str(self.game.anchor)):
            with self.assertRaises(ValueError):
                storage.directory(path)
        for path in (self.base, self.base / "data", self.root):
            with self.assertRaises(ValueError):
                storage.separate(path, self.base)

    def test_direct_launch(self):
        with patch("launcher.game.subprocess.Popen") as proc:
            self.install.launch(extra=("-debug_mode",))
            args = proc.call_args.args[0]
            self.assertEqual(args.count("-userdir=" + self.game.as_posix()), 1)
            self.assertIn("-debug_mode", args)
            with self.assertRaises(GameLaunchError):
                self.install.launch(extra=("-userdir=abc",))
            self.install.custom_userdir = False
            self.assertEqual(self.install.launch_args(), ["-gdpr-compliant"])

    def test_steam_launch(self):
        with patch("launcher.game.open_url") as url:
            self.install.launch(use_steam=True)
            self.assertIn('"-userdir=' + self.game.as_posix() + '"', unquote(url.call_args.args[0]))
            self.install.custom_userdir = False
            self.install.launch(use_steam=True)
            url.assert_called_with("steam://rungameid/281990")

    def test_lost_game_dir(self):
        self.game.rmdir()
        with patch("launcher.game.subprocess.Popen") as proc:
            with self.assertRaises(GameLaunchError):
                self.install.launch()
            proc.assert_not_called()
