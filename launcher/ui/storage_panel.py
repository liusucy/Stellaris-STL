"""Settings for independent game data and launcher data directories."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QDialog, QLabel, QProgressBar, QVBoxLayout
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox

from .. import storage
from ..paths import app_home, default_home, expand_path, paradox_dir
from .widgets import Card, HLine, ghost_button, icon_button, line_edit, make_label


class MigrationDialog(QDialog):
    def reject(self):
        # Closing this modal while a file copy is running would allow a second save.
        pass


class StoragePanel(Card):
    def __init__(self, app):
        super().__init__(padding=16)
        self.app = app
        self.base = default_home()
        self.copying = False
        self.transfer = None
        self.result = storage.last_move
        self.body.addWidget(make_label("存储位置", name="SectionTitle"))
        self.game = self.field("游戏数据", "留空使用游戏默认位置")
        self.game.setText(app.settings.docs_path)
        if app.game and not app.settings.docs_path:
            self.game.setToolTip(str(app.game.game_data_dir))
        self.body.addWidget(make_label(
            "退出游戏后保存，迁移本地存档、MOD、设置、截图和日志。校验并启用后清理旧文件。",
            name="Hint", wrap=True))
        self.body.addWidget(HLine())
        self.launcher = self.field("启动器数据", "留空恢复默认位置")
        self.config = self.field("配置文件所在目录", "默认跟随启动器 · config.json")
        self.logs = self.field("启动器日志目录", "默认跟随启动器 · logs")
        self.reload()
        self.launcher.setToolTip(str(app_home()))
        self.body.addWidget(make_label(
            "配置和日志可单独存放。保存并重启后迁移，校验通过并启用后清理旧文件。",
            name="Hint", wrap=True))
        self.status = make_label("", name="SmallStrong", wrap=True)
        self.body.addWidget(self.status)
        self.update_status()

    def field(self, title, placeholder):
        head = QHBoxLayout()
        head.addWidget(make_label(title, name="FieldCaption"), 1)
        reset = ghost_button("恢复默认")
        head.addWidget(reset)
        self.body.addLayout(head)
        row = QHBoxLayout()
        edit = line_edit(placeholder)
        edit.setClearButtonEnabled(True)
        row.addWidget(edit, 1)
        reset.clicked.connect(edit.clear)
        button = icon_button("folder", f"选择{title}文件夹")
        button.clicked.connect(lambda: self.browse(edit, title))
        row.addWidget(button)
        self.body.addLayout(row)
        return edit

    def browse(self, edit, title):
        active = storage.layout(self.base)
        fallback = {self.config: active.config, self.logs: active.logs,
                    self.game: self.app.game.game_data_dir if self.app.game else paradox_dir()}
        start = edit.text() or str(fallback.get(edit, active.home))
        result = QFileDialog.getExistingDirectory(self, f"选择{title}文件夹", start)
        if result:
            edit.setText(result)
            edit.setToolTip(result)

    def reload(self):
        pending = storage.layout(self.base, planned=True)
        self.launcher.setText(str(pending.home) if pending.home != self.base else "")
        self.config.setText(pending.overrides()["config"])
        self.logs.setText(pending.overrides()["logs"])

    def update_status(self):
        pending = storage.layout(self.base, planned=True)
        changes = storage.layout(self.base).changes(pending)
        note = "\n".join(f"重启后{label} → {dest}" for label, _, dest, _ in changes)
        self.status.setText("\n".join(filter(None, (self.result, note))))
        self.status.setVisible(bool(self.status.text()))

    def paths(self, install=""):
        docs = storage.directory(self.game.text()) if self.game.text().strip() else None
        target = storage.directory(self.launcher.text()) if self.launcher.text().strip() else self.base
        root = Path(install).expanduser() if install else (self.app.game.path if self.app.game else None)
        if docs:
            storage.separate(docs, root, self.base, app_home(), target)
        if target != self.base:
            current_game = self.app.game.game_data_dir if self.app.game else None
            storage.separate(target, root, self.base, docs or paradox_dir(), current_game)
        return docs, target

    def confirm(self, message):
        return QMessageBox.question(
            self, "确认存储位置", message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def run_move(self, title, work):
        dialog = MigrationDialog(self)
        dialog.setWindowTitle("数据迁移")
        dialog.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        box = QVBoxLayout(dialog)
        box.addWidget(QLabel(title + "，请勿退出启动器。"))
        progress = QProgressBar()
        progress.setRange(0, 0)
        box.addWidget(progress)
        timer = QTimer(dialog)
        self.copying = True
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(work)
                timer.timeout.connect(lambda: dialog.accept() if future.done() else None)
                timer.start(70)
                dialog.exec()
                return future.result()
        finally:
            timer.stop()
            self.copying = False
            dialog.deleteLater()

    def prepare(self, settings):
        if self.copying:
            raise ValueError("请等待数据迁移完成。")
        self.transfer = None
        docs, target = self.paths(settings.game_path)
        settings.docs_path = str(docs) if docs else ""
        active = app_home()
        current = storage.layout(self.base)
        planned = storage.layout(self.base, planned=True)
        chosen = storage.Layout.make(target, self.config.text().strip(), self.logs.text().strip())
        change = chosen != planned
        notes = []
        game_now = self.app.game.game_data_dir if self.app.game else None
        for path in ((chosen.config, chosen.logs) if change else ()):
            storage.separate(path, docs or paradox_dir(), game_now,
                             Path(settings.game_path) if settings.game_path else None)
        if docs:
            storage.separate(docs, current.config, current.logs)
        if change:
            storage.validate_layout(self.base, current, chosen)
            for label, source, dest, _ in current.changes(chosen):
                notes.append(f"重启时迁移{label}\n从 {source}\n到 {dest}")
            if current.config != chosen.config:
                notes.append("配置可能含有服务密钥，请使用个人专用目录。")

        old = self.app.settings.docs_path
        migrate_game = False
        if settings.docs_path != old:
            game = self.app.game or self.app.redetect_game(settings.game_path)
            raw = str(game.settings.get("gameDataPath", "")) if game else ""
            default = expand_path(raw)
            if not default.is_absolute():
                default = paradox_dir()
            source = Path(old).expanduser() if old else (game.game_data_dir if game else default)
            dest = docs or default
            if source.resolve() != dest.resolve():
                storage.separate(dest, source, active, self.base, target, current.config, current.logs,
                                 chosen.config, chosen.logs, game.path if game else None)
                storage.separate(source, active, self.base, target, game.path if game else None)
                if old and not source.is_dir():
                    raise ValueError(f"原游戏目录不可用，请检查磁盘连接。{source}")
                if source.is_dir():
                    if game is None:
                        raise ValueError("请先设置有效的游戏安装目录，再迁移本地数据。")
                    migrate_game = True
                    notes.append(f"保存时迁移游戏数据\n从 {source}\n到 {dest}\n"
                                 "请先退出游戏。仅迁移本地数据，跳过链接、云存档和工坊下载。")
        if notes and not self.confirm("\n\n".join(notes) +
                "\n\n逐文件校验并启用新目录后，将删除已迁移的旧文件。确认迁移？"):
            return False
        if migrate_game:
            self.transfer = self.run_move("正在复制并校验游戏数据",
                                           lambda: storage.stage(source, dest, game=True))
        elif docs:
            storage.writable(docs)
        if change:
            storage.plan_layout(self.base, chosen)
        return True

    def finish(self, settings):
        transfer, self.transfer = self.transfer, None
        if transfer is None:
            return
        self.result = "尚未确认新游戏目录生效，原文件已保留。"
        try:
            data = json.loads(self.app.store.path.read_text(encoding="utf-8-sig"))
            if (not self.app.game or self.app.game.game_data_dir.resolve() != transfer.target
                    or not isinstance(data, dict) or data.get("docs_path") != settings.docs_path):
                return
            self.result = "游戏数据已迁移。" + self.run_move("正在复核并清理旧文件", transfer.finish)
        except (OSError, ValueError, RuntimeError):
            self.result = "未完成清理，请检查新旧目录。"
