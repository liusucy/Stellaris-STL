"""Settings and diagnostics page."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ...constants import APP_VERSION
from ...paths import cache_dir, config_path, logs_dir
from ...services.ai import AI_PROVIDERS, AIClient
from ...services.ai_env import APP_KEY, lookup, official, verified_environment
from ...services.http import HttpClient
from ...services.config import Settings
from ...services.diagnostics import check_network
from ...services.translate import LANGUAGES, PROVIDERS
from ..icons import pixmap
from ..theme import COLORS
from ..storage_panel import StoragePanel
from ... import storage
from ..widgets import (
    Badge,
    Card,
    HLine,
    ScrollPage,
    ghost_button,
    line_edit,
    make_label,
    page_header,
    primary_button,
)


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldCaption")
    return label


class SettingsPage(ScrollPage):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent, margins=(30, 20, 30, 28))
        self.app = app
        self._build()
        self.load_values()
        self.refresh_diagnostics()

    def _build(self) -> None:
        detect = ghost_button("自动检测", "search")
        detect.clicked.connect(self._detect)
        save = primary_button("保存设置", "check")
        save.clicked.connect(self.save)
        header = QWidget()
        header.setObjectName("SettingsHeader")
        header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        actions = page_header("设置", "存储位置和外观仅保存在本机。更改目录前请关闭游戏。", [detect, save])
        actions.setContentsMargins(30, 12, 30, 12)
        header.setLayout(actions)
        self.layout().insertWidget(0, header)

        columns = QHBoxLayout()
        columns.setSpacing(14)

        form = Card(padding=18)
        form.body.addWidget(make_label("游戏与启动", name="SectionTitle"))
        form.body.addWidget(
            make_label("指定 Stellaris 安装目录，留空时自动扫描 Steam 库。", name="Hint", wrap=True)
        )
        form.body.addSpacing(2)
        self.game_path = line_edit("例如 D:\\SteamLibrary\\steamapps\\common\\Stellaris")
        form.body.addWidget(_field_label("游戏目录"))
        game_row = QHBoxLayout()
        game_row.setSpacing(6)
        game_row.addWidget(self.game_path, 1)
        browse = ghost_button("浏览", "folder")
        browse.clicked.connect(self._browse_game)
        game_row.addWidget(browse)
        form.body.addLayout(game_row)

        form.body.addWidget(HLine())
        form.body.addWidget(make_label("启动行为", name="SectionTitle"))
        self.skip_launcher = QCheckBox("跳过 Paradox 启动器，直接启动 Stellaris")
        form.body.addWidget(self.skip_launcher)
        self.ask_options = QCheckBox("每次启动前显示启动选项")
        form.body.addWidget(self.ask_options)
        self.extra_args = line_edit("例如 -windowed -nolog")
        form.body.addWidget(_field_label("额外启动参数"))
        form.body.addWidget(self.extra_args)
        note = QLabel("使用 Steam 启动可保留成就与云存档；直接启动速度更快，两者可随时切换。")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        form.body.addWidget(note)

        form.body.addWidget(HLine())
        form.body.addWidget(make_label("网络与 API", name="SectionTitle"))
        form.body.addWidget(
            make_label(
                "启动器不依赖账号登录。Token 仅用于提高 GitHub API 限额；Steam Key 仅用于创意工坊搜索。",
                name="Hint",
                wrap=True,
            )
        )
        self.github_token = line_edit("ghp_…（可选）")
        self.github_token.setEchoMode(QLineEdit.EchoMode.Password)
        form.body.addWidget(_field_label("GitHub Token（可选）"))
        form.body.addWidget(self.github_token)
        self.steam_key = line_edit("Steam Web API Key（可选）")
        self.steam_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.body.addWidget(_field_label("Steam Web API Key（可选）"))
        form.body.addWidget(self.steam_key)
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        open_key = ghost_button("申请 Steam Key", "external")
        open_key.clicked.connect(
            lambda: self.app.open_url("https://steamcommunity.com/dev/apikey")
        )
        key_row.addWidget(open_key)
        open_github = ghost_button("GitHub Token 设置", "external")
        open_github.clicked.connect(
            lambda: self.app.open_url("https://github.com/settings/tokens")
        )
        key_row.addWidget(open_github)
        key_row.addStretch(1)
        form.body.addLayout(key_row)
        self.proxy = line_edit("例如 http://127.0.0.1:7890，留空使用系统代理")
        form.body.addWidget(_field_label("代理（可选）"))
        form.body.addWidget(self.proxy)
        self.net_button = ghost_button("检测网络", "globe")
        self.net_button.clicked.connect(self._test_network)
        self.net_button.setToolTip("使用当前代理输入，不保存设置，不发送 API 密钥或 AI 问题")
        form.body.addWidget(self.net_button)
        self.net_status = make_label("", name="Hint", selectable=True, wrap=True)
        self.net_status.setTextFormat(Qt.TextFormat.PlainText)
        self.net_status.hide()
        form.body.addWidget(self.net_status)

        form.body.addWidget(HLine())
        form.body.addWidget(make_label("翻译", name="SectionTitle"))
        form.body.addWidget(
            make_label(
                "待翻译文字会发送给所选服务，译文缓存在本机。涉及私密内容的网页请勿翻译。",
                name="Hint",
                wrap=True,
            )
        )
        self.translate_enabled = QCheckBox("启用翻译")
        form.body.addWidget(self.translate_enabled)
        self.translate_auto_detail = QCheckBox("自动翻译 DLC 和 MOD 详情")
        form.body.addWidget(self.translate_auto_detail)
        self.translate_auto_reader = QCheckBox("自动翻译攻略、网页和 GitHub README")
        form.body.addWidget(self.translate_auto_reader)
        for option in (self.translate_auto_detail, self.translate_auto_reader):
            self.translate_enabled.toggled.connect(option.setEnabled)
            option.setEnabled(self.translate_enabled.isChecked())

        self.translate_target = QComboBox()
        for code, label in LANGUAGES.items():
            self.translate_target.addItem(label, code)
        form.body.addWidget(_field_label("目标语言"))
        form.body.addWidget(self.translate_target)

        self.translate_provider = QComboBox()
        for code, label in PROVIDERS.items():
            self.translate_provider.addItem(label, code)
        self.translate_provider.currentIndexChanged.connect(self._provider_changed)
        form.body.addWidget(_field_label("翻译服务"))
        form.body.addWidget(self.translate_provider)

        self.translate_extra = QWidget()
        extra = QVBoxLayout(self.translate_extra)
        extra.setContentsMargins(0, 0, 0, 0)
        extra.setSpacing(4)
        extra.addWidget(_field_label("自定义接口 / API Key（可选）"))
        self.translate_endpoint = line_edit("LibreTranslate 地址，例如 http://127.0.0.1:5000")
        extra.addWidget(self.translate_endpoint)
        self.translate_api_key = line_edit("Google API Key（可选）")
        self.translate_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        extra.addWidget(self.translate_api_key)
        form.body.addWidget(self.translate_extra)

        translate_row = QHBoxLayout()
        translate_row.setSpacing(6)
        test = ghost_button("测试翻译", "translate")
        test.clicked.connect(self._test_translation)
        translate_row.addWidget(test)
        translate_row.addStretch(1)
        form.body.addLayout(translate_row)
        self.translate_status = make_label("", name="Tiny", wrap=True)
        form.body.addWidget(self.translate_status)

        form.body.addWidget(HLine())
        form.body.addWidget(make_label("AI 问答", name="SectionTitle"))
        form.body.addWidget(
            make_label(
                "支持 OpenAI、DeepSeek、Ollama 及任意 OpenAI 兼容接口。"
                "测试会发送一条简短请求，可能使用少量 API 额度。",
                name="Hint",
                wrap=True,
            )
        )
        self.ai_provider = QComboBox()
        for code, preset in AI_PROVIDERS.items():
            self.ai_provider.addItem(preset["label"], code)
        self.ai_provider.currentIndexChanged.connect(self._ai_provider_changed)
        form.body.addWidget(_field_label("AI 服务"))
        form.body.addWidget(self.ai_provider)

        self.ai_endpoint = line_edit("例如 https://api.openai.com/v1")
        form.body.addWidget(_field_label("接口地址"))
        form.body.addWidget(self.ai_endpoint)
        self.ai_model = line_edit("例如 gpt-5.4-mini / deepseek-flash")
        form.body.addWidget(_field_label("模型"))
        form.body.addWidget(self.ai_model)
        self.ai_key = line_edit("sk-…（Ollama 或自定义服务可留空）")
        self.ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.body.addWidget(_field_label("API Key"))
        form.body.addWidget(self.ai_key)
        self.ai_record_qa = QCheckBox("把每次提问和回答记入训练文档")
        form.body.addWidget(self.ai_record_qa)

        ai_row = QHBoxLayout()
        ai_row.setSpacing(6)
        self.test_ai = ghost_button("仅测试", "chat")
        self.test_ai.clicked.connect(lambda: self._test_ai(False))
        self.save_env = primary_button("验证并写入环境", "check")
        self.save_env.clicked.connect(lambda: self._test_ai(True))
        self.get_key = ghost_button("获取密钥", "external")
        self.get_key.clicked.connect(lambda: self.app.open_url("https://platform.openai.com/api-keys"))
        for button in (self.test_ai, self.save_env, self.get_key):
            ai_row.addWidget(button)
        ai_row.addStretch(1)
        form.body.addLayout(ai_row)
        self.key_hint = make_label("", name="Hint", wrap=True)
        form.body.addWidget(self.key_hint)
        self.ai_endpoint.textChanged.connect(self._show_key_source)
        self.ai_status = make_label("", name="Tiny", wrap=True)
        self.ai_status.setTextFormat(Qt.TextFormat.PlainText)
        form.body.addWidget(self.ai_status)
        form.body.addStretch(1)
        columns.addWidget(form, 3)

        side = QVBoxLayout()
        side.setSpacing(12)
        self.locations = StoragePanel(self.app)
        self.docs_path = self.locations.game
        side.addWidget(self.locations)
        from ..wallpaper import WallpaperPanel
        self.wallpaper = WallpaperPanel(self.app)
        side.addWidget(self.wallpaper)
        diag = Card(padding=16)
        head = QHBoxLayout()
        head.addWidget(make_label("本机状态", name="SectionTitle"), 1)
        self.version_badge = Badge("", "accent")
        head.addWidget(self.version_badge)
        diag.body.addLayout(head)
        self.diag_grid = QGridLayout()
        self.diag_grid.setHorizontalSpacing(10)
        self.diag_grid.setVerticalSpacing(7)
        diag.body.addLayout(self.diag_grid)
        diag.body.addWidget(HLine())
        diag.body.addWidget(make_label("配置文件", name="FieldCaption"))
        self.config_label = make_label("", name="Hint", selectable=True, wrap=True)
        diag.body.addWidget(self.config_label)
        diag.body.addWidget(make_label("日志目录", name="FieldCaption"))
        self.logs_label = make_label("", name="Hint", selectable=True, wrap=True)
        diag.body.addWidget(self.logs_label)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        open_config = ghost_button("配置目录", "folder")
        open_config.clicked.connect(lambda: self.app.open_path(config_path().parent))
        buttons.addWidget(open_config)
        open_logs = ghost_button("日志", "folder")
        open_logs.clicked.connect(lambda: self.app.open_path(logs_dir()))
        buttons.addWidget(open_logs)
        buttons.addStretch(1)
        diag.body.addLayout(buttons)
        side.addWidget(diag)

        help_card = Card(soft=True, padding=16)
        help_card.body.addWidget(make_label("安全说明", name="SectionTitle"))
        for text in (
            "DLC 启停只修改 dlc_load.json，并在首次写入前自动备份。",
            "MOD 安装只解压到用户 mod 目录，不执行压缩包内程序。",
            "创意工坊内容由 Steam 管理，启动器不会删除订阅文件。",
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            mark = QLabel()
            mark.setPixmap(pixmap("shield", 14, COLORS["green"]))
            row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            label = make_label(text, name="Muted", wrap=True)
            row.addWidget(label, 1)
            help_card.body.addLayout(row)
        side.addWidget(help_card)
        side.addStretch(1)
        columns.addLayout(side, 2)
        self.add_layout(columns)

    # ------------------------------------------------------------------ values
    def load_values(self) -> None:
        settings: Settings = self.app.settings
        game_path = settings.game_path
        if not game_path and self.app.game:
            game_path = str(self.app.game.path)
        self.game_path.setText(game_path)
        self.docs_path.setText(settings.docs_path)
        self.github_token.setText(settings.github_token)
        self.steam_key.setText(settings.steam_api_key)
        self.proxy.setText(settings.proxy)
        self.skip_launcher.setChecked(settings.skip_launcher)
        self.ask_options.setChecked(settings.ask_launch_options)
        self.extra_args.setText(settings.extra_args)

        self.translate_enabled.setChecked(settings.translate_enabled)
        self.translate_auto_detail.setChecked(settings.translate_auto_detail)
        self.translate_auto_reader.setChecked(settings.translate_auto_reader)
        self._select(self.translate_target, settings.translate_target)
        self._select(self.translate_provider, settings.translate_provider)
        self.translate_endpoint.setText(settings.translate_endpoint)
        self.translate_api_key.setText(settings.translate_api_key)
        self.translate_status.clear()
        self._provider_changed()

        self._select(self.ai_provider, settings.ai_provider)
        self.ai_endpoint.setText(settings.ai_endpoint)
        self.ai_model.setText(settings.ai_model)
        self.ai_key.setText(settings.ai_api_key)
        self.ai_record_qa.setChecked(settings.ai_record_qa)
        self.ai_status.clear()
        self._show_key_source()

    def _ai_provider_changed(self) -> None:
        self.ai_key.clear()
        provider = self.ai_provider.currentData() or "custom"
        preset = AI_PROVIDERS.get(provider, {})
        if preset.get("endpoint"):
            self.ai_endpoint.setText(preset["endpoint"])
        if preset.get("model"):
            self.ai_model.setText(preset["model"])

        self._show_key_source()

    def _show_key_source(self) -> None:
        provider = self.ai_provider.currentData()
        endpoint = self.ai_endpoint.text()
        supported = official(provider, endpoint)
        windows = sys.platform == "win32"
        self.save_env.setVisible(supported and windows)
        self.get_key.setVisible(supported)
        _, source = lookup(provider, endpoint)
        if supported:
            self.ai_key.setPlaceholderText(
                f"留空使用 {source}" if source else "粘贴 OpenAI API Key，仅在本机输入"
            )
            hint = (f"验证成功后写入当前用户的 {APP_KEY}。此账户的其他程序也能读取。"
                    "不会覆盖 OPENAI_API_KEY。") if windows else "支持从 OPENAI_API_KEY 读取密钥。"
        else:
            self.ai_key.setPlaceholderText("输入所选服务的密钥，Ollama 可留空")
            hint = "不读取 OpenAI 环境密钥。手动填写的密钥随设置保存在本机配置文件。"
        self.key_hint.setText(hint)

    def _test_network(self) -> None:
        proxy = self.proxy.text().strip()
        endpoint = self.ai_endpoint.text().strip()
        self.net_button.setEnabled(False)
        self.net_status.show()
        self.net_status.setText("正在检测公开接口，不使用缓存或 API 密钥…")

        def finish(text):
            self.net_button.setEnabled(True)
            if (proxy, endpoint) != (self.proxy.text().strip(), self.ai_endpoint.text().strip()):
                text = "网络参数已更改，请重新检测。"
            self.net_status.setText(text)

        self.app.run_task(lambda: check_network(proxy, endpoint), finish,
                          lambda _: finish("检测未完成，请检查代理地址或临时目录。"),
                          "正在检测网络…")

    def _test_ai(self, persist: bool = False) -> None:
        provider = self.ai_provider.currentData() or "custom"
        endpoint, model = self.ai_endpoint.text().strip(), self.ai_model.text().strip()
        proxy = self.proxy.text().strip()
        manual = self.ai_key.text().strip()
        if persist and (not official(provider, endpoint) or not manual):
            self.ai_status.setText("请选用 OpenAI 官方接口，并粘贴要验证的新密钥。")
            return
        key, _ = lookup(provider, endpoint, manual)
        if key and not all(33 <= ord(c) <= 126 for c in key):
            self.ai_status.setText("密钥格式不正确，请检查空格或换行。")
            return
        if not model or not endpoint or (provider in ("openai", "deepseek") and not key):
            self.ai_status.setText("请检查模型、接口和 API Key。")
            return
        self.ai_status.setText("正在发送测试问答，请稍候…")
        fields = (self.test_ai, self.save_env, self.ai_provider, self.ai_model,
                  self.ai_endpoint, self.ai_key, self.proxy)
        for widget in fields:
            widget.setEnabled(False)

        def work():
            http = HttpClient(cache_dir(), proxy=proxy)
            return AIClient(http, provider=provider, endpoint=endpoint, model=model,
                            api_key=key, timeout=35).test()

        def done(result):
            for widget in fields:
                widget.setEnabled(True)
            ok, text = result
            if not ok:
                self.ai_status.setText(f"未保存。{text}")
                return
            if not persist:
                hint = ("新密钥尚未保存，请点击「验证并写入环境」。"
                        if manual and official(provider, endpoint) and manual != self.app.settings.ai_api_key
                        else "本次仅测试，未更改设置。")
                self.ai_status.setText(f"测试通过 · {model}。{hint}")
                return
            if self.app._closing:
                return
            settings = replace(self.app.settings, ai_provider=provider, ai_model=model,
                               ai_endpoint=endpoint, ai_api_key="", proxy=proxy,
                               ai_record_qa=self.ai_record_qa.isChecked())
            try:
                with verified_environment(key):
                    if not self.app.save_settings(settings):
                        raise OSError("保存失败")
            except (OSError, ValueError):
                self.ai_status.setText("模型测试通过，但环境变量或设置写入失败。请检查当前用户写入权限。")
                return
            self.ai_key.clear()
            self._show_key_source()
            self.ai_status.setText(f"问答测试通过，已写入 {APP_KEY}。")
            self.app.navigate("ai")
            self.app.toast("已验证并启用 OpenAI")

        self.app.run_task(work, done, lambda _: done((False, "请检查网络或代理地址。")),
                          "正在测试 AI 服务…")

    @staticmethod
    def _select(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        combo.setCurrentIndex(index if index >= 0 else 0)

    def _provider_changed(self) -> None:
        provider = self.translate_provider.currentData()
        self.translate_extra.setVisible(provider in ("google", "libretranslate"))

    def _test_translation(self) -> None:
        if not self.save():
            return
        self.translate_status.setText("正在测试翻译服务…")

        def done(result):
            ok, text = result
            if ok:
                self.translate_status.setText(f"测试成功：{text[:90]}")
                self.app.toast("翻译服务可用")
            else:
                self.translate_status.setText(f"测试失败：{text}")
                self.app.toast(f"翻译服务不可用：{text}", "red")

        def failed(message: str):
            self.translate_status.setText(f"测试失败：{message}")
            self.app.toast(f"翻译服务不可用：{message}", "red")

        self.app.run_task(self.app.translator.test, done, failed, "正在测试翻译服务…")

    def save(self) -> bool:
        if (sys.platform == "win32" and official(self.ai_provider.currentData(), self.ai_endpoint.text())
                and self.ai_key.text().strip() and self.ai_key.text().strip() != self.app.settings.ai_api_key):
            self.app.toast("请先点击「验证并写入环境」，避免把密钥保存到配置文件。", "gold")
            self.scroll.ensureWidgetVisible(self.save_env)
            return False
        settings = Settings(
            github_token=self.github_token.text().strip(),
            steam_api_key=self.steam_key.text().strip(),
            proxy=self.proxy.text().strip(),
            game_path=self.game_path.text().strip(),
            docs_path=self.docs_path.text().strip(),
            skip_launcher=self.skip_launcher.isChecked(),
            ask_launch_options=self.ask_options.isChecked(),
            extra_args=self.extra_args.text().strip(),
            last_page=self.app.settings.last_page,
            window_geometry=self.app.settings.window_geometry,
            check_on_start=self.app.settings.check_on_start,
            translate_enabled=self.translate_enabled.isChecked(),
            translate_auto_detail=self.translate_auto_detail.isChecked(),
            translate_auto_reader=self.translate_auto_reader.isChecked(),
            translate_target=self.translate_target.currentData() or "zh-CN",
            translate_provider=self.translate_provider.currentData() or "mymemory",
            translate_endpoint=self.translate_endpoint.text().strip(),
            translate_api_key=self.translate_api_key.text().strip(),
            ai_provider=self.ai_provider.currentData() or "openai",
            ai_endpoint=self.ai_endpoint.text().strip(),
            ai_model=self.ai_model.text().strip(),
            ai_api_key=self.ai_key.text().strip(),
            ai_record_qa=self.ai_record_qa.isChecked(),
        )
        try:
            self.wallpaper.prepare(settings)
            base = self.locations.base
            old = storage.read_pointer(base)
            if not self.locations.prepare(settings):
                return False
            saved = False
            try:
                saved = self.app.save_settings(settings)
            finally:
                if not saved:
                    self.locations.transfer = None
                    if storage.read_pointer(base) != old:
                        storage.write_pointer(base, old)
            if saved:
                self.locations.finish(settings)
            self.locations.update_status()
            self.refresh_diagnostics()
            if saved:
                self.app.toast("已保存，重启后切换启动器目录" if storage.pending(base) else "已保存并重新扫描")
        except (OSError, ValueError, RuntimeError) as exc:
            self.locations.status.show()
            self.locations.status.setText(f"未保存。{exc}")
            self.scroll.ensureWidgetVisible(self.locations.status)
            self.app.toast("保存失败，请查看设置提示。", "red")
            return False
        return saved

    def _detect(self) -> None:
        game = self.app.redetect_game("")
        if game:
            self.game_path.setText(str(game.path))
            self.app.toast(f"已检测到 {game.display_version}")
        else:
            self.app.toast("未检测到 Stellaris，请手动选择安装目录", "red")

    def _browse_game(self) -> None:
        start = self.game_path.text().strip() or str(Path.home())
        path = QFileDialog.getExistingDirectory(self, "选择 Stellaris 安装目录", start)
        if path:
            self.game_path.setText(path)

    # ------------------------------------------------------------------ diagnostics
    def refresh_diagnostics(self) -> None:
        while self.diag_grid.count():
            item = self.diag_grid.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        game = self.app.game
        rows = [
            ("游戏", game.display_version if game else "未检测到"),
            ("安装目录", str(game.path) if game else "—"),
            ("数据目录", str(game.game_data_dir) if game else "—"),
            ("DLC", f"{len(self.app.dlcs)} 项" if game else "—"),
            ("MOD", f"{len(self.app.mods)} 项" if game else "—"),
            ("配置版本", "dlc_load.json 可写" if game and self.app.profile and self.app.profile.loaded else "待检查"),
        ]
        for index, (key, value) in enumerate(rows):
            self.diag_grid.addWidget(make_label(key, name="FieldCaption"), index, 0, Qt.AlignmentFlag.AlignTop)
            label = make_label(value, name="FieldValue", wrap=True, selectable=True)
            self.diag_grid.addWidget(label, index, 1)
        self.config_label.setText(str(config_path()))
        self.logs_label.setText(str(logs_dir()))
        self.version_badge.setText(f"v{APP_VERSION}")
        self.version_badge.set_tone("accent")
