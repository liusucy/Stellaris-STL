"""Main application window and controller for the Stellaris launcher."""

from __future__ import annotations

import logging
import os
import shlex
import time
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QByteArray, QSize, Qt, QThreadPool, QTimer
from PySide6.QtGui import QCloseEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..constants import APP_TITLE, APP_VERSION
from ..dlc import DLC, DlcCatalog, scan_dlcs
from ..game import GameInstall, GameLaunchError, detect
from ..mods import Mod, delete_mod, install_zip, scan_mods, set_mod_enabled, update_mods
from ..paths import (
    app_home,
    cache_dir,
    open_path,
    open_url,
    resource_path,
    safe_filename,
    state_path,
)
from ..profile import LoadProfile
from ..services.ai import AIClient
from ..services.ai_env import lookup, official
from ..services.config import ConfigStore, Settings
from ..services.github import GitHubClient, Repo
from ..services.guide import GuideClient
from ..services.http import HttpClient
from ..services.qa_log import QALogStore
from ..services.steam import SteamClient
from ..services.translate import Translator
from ..services.translation_store import TranslationStore
from ..sync import StateStore, compare
from ..services.web import WebReader
from .dialogs import LaunchOptionsDialog, RepoDialog, UrlDialog
from .icons import icon, pixmap
from .pages import (
    AiPage,
    DiscoverPage,
    DlcPage,
    GuidePage,
    HomePage,
    ModsPage,
    SettingsPage,
)
from .theme import COLORS
from .widgets import Card, Toast, icon_button, make_label
from .workers import Task

logger = logging.getLogger(__name__)

PAGE_ORDER = ("home", "dlc", "mods", "guide", "ai", "discover", "settings")
PAGE_TITLES = {
    "home": "总览",
    "dlc": "DLC 内容",
    "mods": "MOD 管理",
    "guide": "攻略查询",
    "ai": "AI 问答",
    "discover": "发现",
    "settings": "设置",
}


class LauncherWindow(QMainWindow):
    """Owns application state, background work and the whole UI shell."""

    def __init__(self, store: ConfigStore | None = None):
        super().__init__()
        self.store = store or ConfigStore()
        self.settings: Settings = self.store.settings
        self._tasks: set[Task] = set()
        self._busy_texts: list[tuple[Task, str]] = []
        self._closing = False
        self._current_page = "home"

        self.http = HttpClient(cache_dir(), proxy=self.settings.proxy)
        self.github = GitHubClient(self.http, self.settings.github_token)
        self.steam = SteamClient(self.http, self.settings.steam_api_key)
        self.web = WebReader(self.http)
        self.translator = self._make_translator()
        self.guide = GuideClient(self.http, self.web)
        self.ai = self._make_ai()
        self.qa_log = QALogStore(app_home() / "training")
        self.translation_store = TranslationStore(
            cache_dir() / "metadata-translations.json"
        )
        self.catalog = DlcCatalog(cache_dir() / "dlc-catalog-cache.json")
        self.state = StateStore(state_path())

        self.game: GameInstall | None = None
        self.profile: LoadProfile | None = None
        self.dlcs: list[DLC] = []
        self.mods: list[Mod] = []
        self.report = None
        self.news_items = []
        self.news_source = "STEAM NEWS"
        self.news_loading = False
        self.sync_text = "尚未扫描"

        self._rescan(record_state=True, initial=True)
        self._build_ui()
        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.activated.connect(self.focus_search)
        self.scan_shortcut = QShortcut(QKeySequence("F5"), self)
        self.scan_shortcut.activated.connect(self.refresh_all)
        self._restore_geometry()
        self._refresh_views()
        if os.environ.get("STELLARIS_CONFIGURE_AI") == "1":
            QTimer.singleShot(0, self.open_ai_settings)
        self._load_news()

    # ------------------------------------------------------------------ state
    @property
    def docs_path(self) -> Path | None:
        if not self.settings.docs_path:
            return None
        path = Path(self.settings.docs_path).expanduser()
        return path if path.is_dir() else None

    def _apply_docs_override(self, game: GameInstall | None) -> GameInstall | None:
        docs = self.docs_path
        if game and docs:
            game.game_data_dir = docs
            game.custom_userdir = True
        elif game and self.settings.docs_path:
            return None
        return game

    def _detect(self, explicit: str | None = None) -> GameInstall | None:
        try:
            game = detect(self.settings.game_path if explicit is None else explicit)
        except Exception:  # noqa: BLE001
            logger.exception("game detection failed")
            return None
        return self._apply_docs_override(game)

    def redetect_game(self, explicit: str = "") -> GameInstall | None:
        """Used by the settings page for a one-shot probe."""
        return self._detect(explicit)

    def _rescan(self, *, record_state: bool = True, initial: bool = False) -> None:
        game = self._detect()
        self.game = game
        self.profile = LoadProfile(game.game_data_dir) if game else None
        if game:
            try:
                self.dlcs = scan_dlcs(game, self.profile, self.catalog)
            except Exception:  # noqa: BLE001
                logger.exception("DLC scan failed")
                self.dlcs = []
            try:
                self.mods = scan_mods(game, self.profile)
            except Exception:  # noqa: BLE001
                logger.exception("MOD scan failed")
                self.mods = []
            if record_state:
                try:
                    self.report = compare(game, self.dlcs, self.state)
                except Exception:  # noqa: BLE001
                    logger.exception("state comparison failed")
                    self.report = None
            self.sync_text = time.strftime("扫描于 %H:%M:%S")
        else:
            self.dlcs = []
            self.mods = []
            self.report = None
            self.sync_text = ("游戏数据目录不可用 · 请前往设置" if self.settings.docs_path and not self.docs_path
                              else "未检测到游戏 · 请前往设置")
        self._apply_stored_translations()

    def _apply_stored_translations(self) -> None:
        target = self.settings.translate_target
        if not self.settings.translate_enabled:
            for item in (*self.dlcs, *self.mods):
                item.translated_name = ""
                item.translated_description = ""
                if hasattr(item, "translated_details"):
                    item.translated_details = ""
                item.translation_lang = ""
            return
        for dlc in self.dlcs:
            fields = self.translation_store.get("dlc", dlc.key, target)
            if not fields:
                continue
            dlc.translated_name = fields.get("name", "")
            dlc.translated_description = fields.get("description", "")
            dlc.translated_details = fields.get("details", "")
            dlc.translation_lang = target
        for mod in self.mods:
            fields = self.translation_store.get("mods", mod.mod_rel, target)
            if not fields:
                continue
            mod.translated_name = fields.get("name", "")
            mod.translated_description = fields.get("description", "")
            mod.translation_lang = target

    def remember_translation(self, kind: str, key: str, target: str, **fields) -> None:
        """Called by pages after a successful translation to persist it."""
        self.translation_store.set(kind, key, target, **fields)

    def _make_translator(self) -> Translator:
        return Translator(
            cache_dir() / "translations.json",
            http=self.http,
            proxy=self.settings.proxy,
            provider=self.settings.translate_provider,
            target=self.settings.translate_target,
            endpoint=self.settings.translate_endpoint,
            api_key=self.settings.translate_api_key,
        )

    def _make_ai(self) -> AIClient:
        key, source = lookup(self.settings.ai_provider, self.settings.ai_endpoint, self.settings.ai_api_key)
        client = AIClient(
            self.http,
            provider=self.settings.ai_provider,
            endpoint=self.settings.ai_endpoint,
            model=self.settings.ai_model,
            api_key=key,
        )
        client.key_source = source
        return client

    def _rebuild_services(self) -> None:
        self.http = HttpClient(cache_dir(), proxy=self.settings.proxy)
        self.github = GitHubClient(self.http, self.settings.github_token)
        self.steam = SteamClient(self.http, self.settings.steam_api_key)
        self.web = WebReader(self.http)
        self.translator = self._make_translator()
        self.guide = GuideClient(self.http, self.web)
        self.ai = self._make_ai()

    def save_settings(self, settings: Settings) -> bool:
        old = self.settings
        try:
            self.store.save(settings)
        except OSError as exc:
            logger.exception("could not save settings")
            self.toast(f"无法保存设置：{exc}", "red")
            self.settings = old
            self.store.settings = old
            return False
        self.settings = self.store.settings
        self._rebuild_services()
        self._rescan()
        self._refresh_views()
        return True

    def _persist_session(self) -> None:
        try:
            self.settings.last_page = PAGE_ORDER.index(self._current_page)
            self.settings.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.store.save(self.settings)
        except (OSError, ValueError):
            logger.exception("could not persist window session")

    # ------------------------------------------------------------------ shell
    def _build_ui(self) -> None:
        self.setWindowTitle(f"{APP_TITLE} {APP_VERSION}")
        icon_path = resource_path("assets", "app.png")
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        else:
            self.setWindowIcon(QIcon(pixmap("spark", 34, COLORS["accent"])))
        self.setMinimumSize(1120, 740)
        self.resize(1280, 840)

        from .wallpaper import Backdrop
        root = self.backdrop = Backdrop()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_sidebar())

        right = QWidget()
        right.setObjectName("Content")
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self._build_topbar())

        self.stack = QStackedWidget()
        self.home = HomePage(self)
        self.dlc_page = DlcPage(self)
        self.mods_page = ModsPage(self)
        self.guide_page = GuidePage(self)
        self.ai_page = AiPage(self)
        self.discover_page = DiscoverPage(self)
        self.settings_page = SettingsPage(self)
        self.pages = {
            "home": self.home,
            "dlc": self.dlc_page,
            "mods": self.mods_page,
            "guide": self.guide_page,
            "ai": self.ai_page,
            "discover": self.discover_page,
            "settings": self.settings_page,
        }
        for key in PAGE_ORDER:
            self.stack.addWidget(self.pages[key])
        right_layout.addWidget(self.stack, 1)
        layout.addWidget(right, 1)

        self.toast_widget = Toast(root)
        self.toast_widget.raise_()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(218)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 20, 16, 16)
        layout.setSpacing(10)

        brand = QHBoxLayout()
        brand.setSpacing(9)
        mark = QLabel()
        mark.setPixmap(pixmap("spark", 27, COLORS["accent"]))
        mark.setFixedSize(32, 32)
        brand.addWidget(mark)
        names = QVBoxLayout()
        names.setSpacing(0)
        name = QLabel(APP_TITLE)
        name.setObjectName("AppName")
        tag = QLabel("群星启动器")
        tag.setObjectName("AppTag")
        names.addWidget(name)
        names.addWidget(tag)
        brand.addLayout(names, 1)
        layout.addLayout(brand)
        layout.addSpacing(14)

        layout.addWidget(make_label("工作台", name="Tiny"))
        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label, icon_name in (
            ("home", "总览", "home"),
            ("dlc", "DLC 内容", "dlc"),
            ("mods", "MOD 管理", "mods"),
            ("guide", "攻略查询", "book"),
            ("ai", "AI 问答", "chat"),
            ("discover", "发现", "globe"),
        ):
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setIcon(icon(icon_name, 17, COLORS["muted"]))
            button.setIconSize(QSize(17, 17))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(39)
            button.clicked.connect(lambda _checked=False, k=key: self.navigate(k))
            layout.addWidget(button)
            self.nav_buttons[key] = button

        layout.addSpacing(8)
        layout.addWidget(make_label("偏好", name="Tiny"))
        settings_button = QPushButton("设置")
        settings_button.setObjectName("NavButton")
        settings_button.setCheckable(True)
        settings_button.setIcon(icon("settings", 17, COLORS["muted"]))
        settings_button.setIconSize(QSize(17, 17))
        settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_button.setFixedHeight(39)
        settings_button.clicked.connect(lambda: self.navigate("settings"))
        layout.addWidget(settings_button)
        self.nav_buttons["settings"] = settings_button
        layout.addStretch(1)

        self.side_card = Card(soft=True, padding=11)
        self.side_card.set_clickable(True)
        self.side_card.clicked.connect(self._side_card_clicked)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.side_dot = QLabel()
        self.side_dot.setFixedSize(7, 7)
        row.addWidget(self.side_dot)
        self.side_title = QLabel("正在检测…")
        self.side_title.setObjectName("SmallStrong")
        row.addWidget(self.side_title, 1)
        self.side_card.body.addLayout(row)
        self.side_meta = make_label("", name="Tiny", wrap=True)
        self.side_card.body.addWidget(self.side_meta)
        layout.addWidget(self.side_card)

        version = make_label(f"v{APP_VERSION}  ·  本地优先", name="Tiny")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)
        return sidebar

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TitleBar")
        bar.setFixedHeight(56)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(24, 0, 20, 0)
        layout.setSpacing(8)
        self.page_title = QLabel("总览")
        self.page_title.setObjectName("SectionTitle")
        layout.addWidget(self.page_title)
        layout.addStretch(1)
        self.top_sync = make_label("", name="Hint")
        self.top_sync.setMinimumWidth(180)
        layout.addWidget(self.top_sync)
        refresh = icon_button("refresh", "重新扫描本地内容 (F5)", button_size=30)
        refresh.clicked.connect(self.refresh_all)
        layout.addWidget(refresh)
        return bar

    def _restore_geometry(self) -> None:
        if self.settings.window_geometry:
            try:
                raw = QByteArray.fromBase64(self.settings.window_geometry.encode("ascii"))
                if not self.restoreGeometry(raw):
                    self.resize(1280, 840)
            except (ValueError, UnicodeError):
                self.resize(1280, 840)
        last = self.settings.last_page
        if not 0 <= last < len(PAGE_ORDER):
            last = 0
        self.navigate(PAGE_ORDER[last], persist=False)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "toast_widget"):
            self.toast_widget.parent_resized()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.settings_page.locations.copying:
            self.toast("请等待存档复制完成再退出。", "gold")
            event.ignore()
            return
        self._closing = True
        self._persist_session()
        event.accept()

    # ------------------------------------------------------------------ navigation
    def navigate(self, key: str, *, persist: bool = True) -> None:
        if key not in self.pages:
            key = "home"
        self._current_page = key
        self.stack.setCurrentIndex(PAGE_ORDER.index(key))
        self.page_title.setText(PAGE_TITLES[key])
        for name, button in self.nav_buttons.items():
            button.setChecked(name == key)
        page = self.pages[key]
        if hasattr(page, "refresh"):
            page.refresh()
        if persist:
            self._persist_session()

    def focus_search(self) -> None:
        if self._current_page == "mods":
            page = self.mods_page
            edit = (page.mod_search, page.github_search,
                    getattr(page, "workshop_search", None))[page.stack.currentIndex()]
        elif self._current_page == "dlc":
            edit = self.dlc_page.search
        else:
            return
        if edit is not None:
            edit.setFocus()
            edit.selectAll()

    def open_ai_settings(self) -> None:
        self.navigate("settings")
        page = self.settings_page
        if (official(page.ai_provider.currentData(), page.ai_endpoint.text())
                and not page.ai_key.text() and page.ai_model.text() == "gpt-4o-mini"):
            page.ai_model.setText("gpt-5.4-mini")
        page.ai_key.setFocus()
        QTimer.singleShot(0, lambda: page.scroll.ensureWidgetVisible(page.ai_key, 0, 180))

    def _page_refresh(self, key: str) -> None:
        page = self.pages.get(key)
        if page is not None and hasattr(page, "refresh"):
            page.refresh()

    # ------------------------------------------------------------------ refresh
    def refresh_all(self) -> None:
        try:
            self._rescan()
        except Exception as exc:  # noqa: BLE001
            logger.exception("scan failed")
            self.toast(f"扫描失败：{exc}", "red")
            return
        self._refresh_views()
        self.toast("本地内容已重新扫描")

    def _refresh_views(self) -> None:
        self._update_sidebar()
        self.top_sync.setText(self.sync_text)
        if not hasattr(self, "home"):
            return
        self.home.refresh()
        self.dlc_page.refresh()
        self.mods_page.refresh()
        self.guide_page.refresh()
        self.discover_page.refresh_translations()
        self.ai_page.refresh()
        self.settings_page.refresh_diagnostics()
        self._page_refresh("discover") if self._current_page == "discover" else None

    def _update_sidebar(self) -> None:
        if not hasattr(self, "side_title"):
            return
        game = self.game
        if game:
            self.side_title.setText(game.display_version or "已检测到游戏")
            self.side_meta.setText(f"{game.path.name} · 点击打开目录")
            self.side_meta.setToolTip(str(game.path))
            self.side_dot.setStyleSheet(
                "background: #54d9a4; border-radius: 3px; border: 1px solid #54d9a4;"
            )
        else:
            self.side_title.setText("未检测到游戏")
            self.side_meta.setText("点击前往设置指定目录")
            self.side_meta.setToolTip("")
            self.side_dot.setStyleSheet(
                "background: #f4bd62; border-radius: 3px; border: 1px solid #f4bd62;"
            )

    def _side_card_clicked(self) -> None:
        if self.game:
            self.open_game_folder()
        else:
            self.navigate("settings")

    # ------------------------------------------------------------------ toast / tasks
    def toast(self, message: str, tone: str = "accent") -> None:
        if hasattr(self, "toast_widget"):
            self.toast_widget.show_message(message, tone)

    def run_task(self, fn, on_done, on_error, busy_text: str = "处理中…") -> None:
        task = Task(fn)
        self._tasks.add(task)
        self._busy_texts.append((task, busy_text))
        self._set_busy_text(busy_text)

        def cleanup() -> None:
            self._tasks.discard(task)
            self._busy_texts = [
                (item, text) for item, text in self._busy_texts if item is not task
            ]
            self._set_busy_text(self._busy_texts[-1][1] if self._busy_texts else "")

        def done(result) -> None:
            cleanup()
            try:
                on_done(result)
            except Exception:  # noqa: BLE001
                logger.exception("background completion handler failed")

        def failed(message: str, detail: str) -> None:
            cleanup()
            logger.error("background task failed: %s\n%s", message, detail)
            try:
                on_error(message)
            except Exception:  # noqa: BLE001
                logger.exception("background error handler failed")

        task.signals.finished.connect(done)
        task.signals.failed.connect(failed)
        QThreadPool.globalInstance().start(task)

    def _set_busy_text(self, busy_text: str) -> None:
        if not hasattr(self, "top_sync"):
            return
        if busy_text:
            self.top_sync.setText(f"⟳  {busy_text}")
        else:
            self.top_sync.setText(self.sync_text)

    # ------------------------------------------------------------------ launch
    def start_game(self) -> None:
        if not self.game:
            self.toast("未检测到 Stellaris，请先在设置中指定游戏目录", "red")
            self.navigate("settings")
            return
        if self.settings.ask_launch_options:
            self.open_launch_options()
            return
        self._launch(self.settings.skip_launcher, self.settings.extra_args)

    def open_launch_options(self) -> None:
        if not self.game:
            self.toast("未检测到 Stellaris", "red")
            return
        dialog = LaunchOptionsDialog(
            self,
            skip_launcher=self.settings.skip_launcher,
            extra_args=self.settings.extra_args,
        )
        if not dialog.exec():
            return
        skip, extra = dialog.values()
        self.settings.skip_launcher = skip
        self.settings.extra_args = extra
        self._persist_session()
        self._launch(skip, extra)

    def _launch(self, skip_launcher: bool, extra_args: str) -> None:
        game = self.game
        if not game:
            return
        steam = not skip_launcher or not game.executable()
        try:
            extra = tuple(shlex.split(extra_args.strip(), posix=os.name != "nt"))
            game.launch(use_steam=steam, extra=extra)
        except (GameLaunchError, OSError, ValueError) as exc:
            self.toast(f"启动失败：{exc}", "red")
            return
        self.toast("已请求 Steam 启动 Stellaris" if steam else "正在启动 Stellaris…")

    def open_game_folder(self) -> None:
        if not self.game:
            self.toast("未检测到游戏目录", "red")
            return
        self.open_path(self.game.path)

    # ------------------------------------------------------------------ paths / links
    def open_path(self, path) -> None:
        try:
            open_path(path)
        except Exception as exc:  # noqa: BLE001
            self.toast(f"无法打开：{exc}", "red")

    def open_url(self, url: str) -> None:
        if not url:
            return
        try:
            open_url(url)
        except Exception as exc:  # noqa: BLE001
            self.toast(f"无法打开链接：{exc}", "red")

    # ------------------------------------------------------------------ guide / AI
    def ask_ai_about(self, page) -> None:
        """Attach a guide page as AI context and jump to the chat."""
        self.ai_page.set_context(
            getattr(page, "title", "") or "攻略原文",
            getattr(page, "text", "") or "",
            getattr(page, "url", "") or "",
        )
        self.navigate("ai")
        self.ai_page.focus_question(
            f"请结合这篇攻略，说明《{getattr(page, 'title', '')}》的核心要点，"
            "并给出适合新手的实践建议。"
        )

    def open_training_document(self) -> None:
        try:
            self.qa_log.ensure()
        except OSError as exc:
            self.toast(f"无法创建训练文档：{exc}", "red")
            return
        self.open_path(self.qa_log.markdown_path)

    def open_training_directory(self) -> None:
        try:
            self.qa_log.ensure()
        except OSError as exc:
            self.toast(f"无法打开训练目录：{exc}", "red")
            return
        self.open_path(self.qa_log.directory)

    # ------------------------------------------------------------------ DLC
    def set_dlc_enabled(self, dlc: DLC, enabled: bool) -> None:
        if not self.game or not self.profile:
            raise RuntimeError("未检测到游戏目录")
        if not dlc.dlc_rel_path:
            raise RuntimeError("该 DLC 没有可写入的加载路径")
        self.set_all_dlcs(enabled, [dlc])

    def set_all_dlcs(self, enabled: bool, items: list[DLC] | None = None) -> int:
        if not self.game or not self.profile:
            raise RuntimeError("未检测到游戏目录")
        targets = [d for d in (self.dlcs if items is None else items)
                   if d.dlc_rel_path and d.enabled != enabled]
        if not targets:
            return 0
        before = self.profile.disabled_dlcs.copy()
        self.profile.set_all_dlcs([d.dlc_rel_path for d in targets], enabled)
        try:
            self.profile.save()
        except Exception:
            self.profile.disabled_dlcs = before
            raise
        for dlc in targets:
            dlc.enabled = enabled
        self.home.refresh()
        return len(targets)

    def sync_dlc(self) -> None:
        if not self.game:
            self.toast("未检测到游戏，请先设置游戏目录", "red")
            return
        self.top_sync.setText("⟳  正在同步 DLC 目录…")
        self.sync_text = "正在同步 DLC 目录…"
        self.dlc_page.refresh()
        QTimer.singleShot(30, self._sync_dlc_work)

    def _sync_dlc_work(self) -> None:
        self._rescan()
        self._refresh_views()
        report = self.report
        message = report.headline() if report else "DLC 目录已同步"
        self.toast(message)
        self._fetch_missing_catalog()

    def _fetch_missing_catalog(self) -> None:
        missing = [
            dlc.steam_id
            for dlc in self.dlcs
            if dlc.steam_id and not self.catalog.get(dlc.steam_id)
        ]
        if not missing:
            return

        def done(updated) -> None:
            if not updated:
                return
            self.catalog.update(updated)
            self.catalog.save_cache()
            self._rescan()
            self._refresh_views()

        self.run_task(
            lambda: self.steam.refresh_catalog(missing),
            done,
            lambda _message: None,
            busy_text="补全 DLC 信息…",
        )

    # ------------------------------------------------------------------ MODs
    def set_mod_enabled(self, mod: Mod, enabled: bool) -> None:
        if not self.game or not self.profile:
            raise RuntimeError("未检测到游戏目录")
        set_mod_enabled(mod, enabled, self.game, self.profile)
        self.home.refresh()

    def set_mods_enabled(self, mods: list[Mod], enabled: bool) -> tuple[int, list[str]]:
        if not self.game or not self.profile:
            raise RuntimeError("未检测到游戏目录")
        result = update_mods(mods, enabled, self.game, self.profile)
        self.home.refresh()
        return result

    def delete_mod(self, mod: Mod) -> str:
        if not self.game or not self.profile:
            raise RuntimeError("未检测到游戏目录")
        if not mod.deletable or mod.source == "workshop":
            raise RuntimeError("该 MOD 不允许在启动器中删除")
        # Disable first so a failed profile write never leaves a deleted, active MOD.
        if mod.enabled:
            set_mod_enabled(mod, False, self.game, self.profile)
        message = delete_mod(mod, self.game)
        self.mods.remove(mod)
        return message

    def install_zip_dialog(self) -> None:
        if not self.game:
            self.toast("未检测到游戏，请先在设置中指定目录", "red")
            self.navigate("settings")
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 MOD 压缩包",
            str(Path.home()),
            "ZIP 压缩包 (*.zip)",
        )
        if path:
            self._install_zip(Path(path))

    def _install_zip(self, archive: Path) -> None:
        game, profile = self.game, self.profile
        if not game or not profile:
            self.toast("未检测到游戏目录", "red")
            return

        def done(mod: Mod) -> None:
            self._rescan()
            self._refresh_views()
            self.navigate("mods")
            self.toast(f"{mod.name} 已安装并启用")

        self.run_task(
            lambda: install_zip(archive, game, profile),
            done,
            lambda message: self.toast(message, "red"),
            busy_text="安装 MOD…",
        )

    def import_url_dialog(self) -> None:
        if not self.game:
            self.toast("未检测到游戏，请先在设置中指定目录", "red")
            return
        dialog = UrlDialog(self, title="从链接安装 MOD")
        if not dialog.exec():
            return
        url = dialog.url().strip()
        if not url:
            return
        if "github.com/" in url:
            self.open_github_repo_url(url)
            return
        if urlparse(url).path.lower().endswith(".zip") or url.lower().split("?")[0].endswith(".zip"):
            self._install_zip_url(url)
            return
        self.toast("链接不是 GitHub 仓库或 ZIP 文件", "gold")

    def _install_zip_url(self, url: str) -> None:
        game, profile = self.game, self.profile
        if not game or not profile:
            return

        def work():
            name = safe_filename(Path(urlparse(url).path).name or "downloaded-mod", fallback="mod")
            if not name.lower().endswith(".zip"):
                name += ".zip"
            dest = cache_dir() / "downloads" / f"{int(time.time())}-{name}"
            self.http.download(url, dest)
            return install_zip(dest, game, profile, url=url)

        def done(mod: Mod) -> None:
            self._rescan()
            self._refresh_views()
            self.navigate("mods")
            self.toast(f"{mod.name} 已安装并启用")

        self.run_task(
            work,
            done,
            lambda message: self.toast(message, "red"),
            busy_text="下载并安装 MOD…",
        )

    def install_repo(self, repo: Repo) -> None:
        if not self.game or not self.profile:
            self.toast("未检测到游戏，请先设置目录", "red")
            return
        game, profile = self.game, self.profile

        def work():
            info = self.github.download_info(repo)
            filename = safe_filename(
                Path(info.filename or f"{repo.short_name}.zip").name,
                fallback=f"{repo.short_name}.zip",
            )
            if not filename.lower().endswith(".zip"):
                filename += ".zip"
            dest = cache_dir() / "downloads" / f"{int(time.time())}-{filename}"
            self.github.download(info, dest)
            return install_zip(
                dest,
                game,
                profile,
                name_hint=repo.short_name,
                url=repo.html_url,
                repo=repo.full_name,
            )

        def done(mod: Mod) -> None:
            self._rescan()
            self._refresh_views()
            self.navigate("mods")
            self.toast(f"{mod.name} 已从 GitHub 安装")

        self.run_task(
            work,
            done,
            lambda message: self.toast(message, "red"),
            busy_text=f"安装 {repo.short_name}…",
        )

    def open_github_repo_url(self, url: str) -> None:
        import re

        match = re.search(r"github\.com/([^/\s]+)/([^/?#\s]+)", url, re.I)
        if not match:
            self.toast("无法识别 GitHub 仓库地址", "red")
            return
        full_name = f"{match.group(1)}/{match.group(2).removesuffix('.git')}"
        self.top_sync.setText(f"⟳  查询 {full_name}…")

        def done(repo: Repo) -> None:
            self.open_github_repo(repo)

        self.run_task(
            lambda: self.github.get_repo(full_name),
            done,
            lambda message: self.toast(message, "red"),
            busy_text="查询 GitHub 仓库…",
        )

    def open_github_repo(self, repo: Repo) -> None:
        def done(readme) -> None:
            dialog = RepoDialog(
                self,
                repo,
                readme=readme,
                on_install=lambda: self.install_repo(repo),
                open_url=self.open_url,
            )
            dialog.exec()

        def failed(message) -> None:
            dialog = RepoDialog(
                self,
                repo,
                readme=f"README 读取失败：{message}",
                on_install=lambda: self.install_repo(repo),
                open_url=self.open_url,
            )
            dialog.exec()

        self.run_task(
            lambda: self.github.readme(repo.full_name),
            done,
            failed,
            busy_text="读取 README…",
        )

    # ------------------------------------------------------------------ news
    def _load_news(self, *, refresh: bool = False) -> None:
        if self.news_loading:
            return
        self.news_loading = True
        if hasattr(self, "home"):
            self.home.refresh()

        def done(result) -> None:
            self.news_items, self.news_source = result
            self.news_loading = False
            self.home.refresh()

        def failed(_message: str) -> None:
            self.news_loading = False
            self.news_source = "更新失败 · 保留上次结果" if self.news_items else "暂时无法连接"
            self.home.refresh()

        QTimer.singleShot(
            250,
            lambda: self.run_task(
                lambda: self.steam.news_result(4, refresh=refresh),
                done,
                failed,
                busy_text="获取 Steam 动态…",
            ),
        )
