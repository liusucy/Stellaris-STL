"""Modal dialogs used by the launcher."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..mods import Mod, version_status
from ..services.github import Repo
from .icons import icon, pixmap
from .theme import COLORS, tone_bg, tone_color
from .reading import TranslationBar, render_text
from .widgets import (
    Badge,
    HLine,
    IconChip,
    danger_button,
    ghost_button,
    icon_button,
    image_label,
    make_label,
    primary_button,
    rounded_pixmap,
)


class DialogHeader(QFrame):
    close_clicked = Signal()

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DialogHeader")
        self.setFixedHeight(48)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 10, 0)
        label = QLabel(title)
        label.setObjectName("DialogTitle")
        layout.addWidget(label, 1)
        close = icon_button("close", "关闭", size=14, color=COLORS["muted"], button_size=28)
        close.clicked.connect(self.close_clicked)
        layout.addWidget(close)
        self._drag: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.window().pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        self._drag = None
        super().mouseReleaseEvent(event)


class BaseDialog(QDialog):
    def __init__(self, parent: QWidget | None, title: str, width: int = 560):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        self.setObjectName("DialogRoot")
        self.setMinimumWidth(width)
        self.setStyleSheet(
            "QDialog#DialogRoot { background: #0a121d; border: 1px solid #24405a; "
            "border-radius: 12px; }"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.header = DialogHeader(title)
        self.header.close_clicked.connect(self.reject)
        outer.addWidget(self.header)
        body_host = QWidget()
        self.body = QVBoxLayout(body_host)
        self.body.setContentsMargins(22, 18, 22, 18)
        self.body.setSpacing(14)
        outer.addWidget(body_host, 1)
        self.footer = QHBoxLayout()
        self.footer.setContentsMargins(22, 0, 22, 18)
        self.footer.setSpacing(8)
        self.footer.addStretch(1)
        outer.addLayout(self.footer)

    def showEvent(self, event) -> None:  # type: ignore[override]
        super().showEvent(event)
        if self.parentWidget():
            parent = self.parentWidget().window()
            geo = parent.frameGeometry()
            self.move(geo.center() - self.rect().center())


class DlcDetailDialog(BaseDialog):
    def __init__(
        self,
        parent: QWidget,
        dlc,
        *,
        target: str = "",
        on_toggle: Callable[[bool], None],
        open_url: Callable[[str], None],
    ):
        title_text = dlc.localized_name(target)
        super().__init__(parent, f"DLC · {title_text}", 660)
        self.dlc = dlc
        self.on_toggle = on_toggle
        self.open_url = open_url
        self.setMaximumHeight(720)

        image = image_label(dlc.thumbnail, 616, 196, 10)
        self.body.addWidget(image)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title = QLabel(title_text)
        title.setObjectName("DialogHeading")
        title.setWordWrap(True)
        title_row.addWidget(title, 1)
        title_row.addWidget(Badge(dlc.category_label, "accent"), 0, Qt.AlignmentFlag.AlignTop)
        if dlc.has_translation(target):
            title_row.addWidget(Badge("已翻译", "indigo"), 0, Qt.AlignmentFlag.AlignTop)
        state = Badge("已启用" if dlc.enabled else "已停用", "green" if dlc.enabled else "muted")
        title_row.addWidget(state, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(title_row)

        english = QLabel(dlc.name_en)
        english.setObjectName("Muted")
        self.body.addWidget(english)

        desc = QLabel(dlc.localized_description(target) or "暂无商店简介。")
        desc.setObjectName("BodyText")
        desc.setWordWrap(True)
        self.body.addWidget(desc)

        details_text = dlc.localized_details(target) or dlc.localized_description(target)
        details_text = details_text or "暂无更多介绍。"
        if len(details_text) > 1600:
            details_text = details_text[:1600].rstrip() + "…"
        details = QLabel(details_text)
        details.setObjectName("Muted")
        details.setWordWrap(True)
        details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMaximumHeight(132)
        holder = QWidget()
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 8, 0)
        holder_layout.addWidget(details)
        holder_layout.addStretch(1)
        scroll.setWidget(holder)
        self.body.addWidget(scroll)

        meta = QHBoxLayout()
        meta.setSpacing(18)
        for caption, value in (
            ("发行日期", dlc.release_date or "未知"),
            ("Steam AppID", dlc.steam_id or "—"),
            ("文件夹", dlc.dir_name),
        ):
            col = QVBoxLayout()
            col.setSpacing(1)
            cap = QLabel(caption)
            cap.setObjectName("FieldCaption")
            val = QLabel(value)
            val.setObjectName("FieldValue")
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            col.addWidget(cap)
            col.addWidget(val)
            meta.addLayout(col)
        self.body.addLayout(meta)

        self.state_badge = state
        self.toggle_button = primary_button("停用 DLC" if dlc.enabled else "启用 DLC")
        self.toggle_button.clicked.connect(self._toggle)
        self.footer.insertWidget(0, self.toggle_button)
        close = ghost_button("关闭")
        close.clicked.connect(self.reject)
        self.footer.addWidget(close)
        if dlc.store_url:
            steam = ghost_button("Steam 商店", "external")
            steam.clicked.connect(lambda: self.open_url(dlc.store_url))
            self.footer.addWidget(steam)

    def _toggle(self) -> None:
        enabled = not self.dlc.enabled
        try:
            self.on_toggle(enabled)
        except Exception as exc:  # noqa: BLE001
            self.state_badge.setText(str(exc))
            return
        self.dlc.enabled = enabled
        self.state_badge.setText("已启用" if enabled else "已停用")
        self.state_badge.set_tone("green" if enabled else "muted")
        self.toggle_button.setText("停用 DLC" if enabled else "启用 DLC")


class RepoDialog(BaseDialog):
    def __init__(
        self,
        parent: QWidget,
        repo: Repo,
        *,
        readme: str,
        on_install: Callable[[], None],
        open_url: Callable[[str], None],
    ):
        super().__init__(parent, repo.full_name, 680)
        self.setMaximumHeight(680)
        self.on_install = on_install
        self.open_url = open_url

        top = QHBoxLayout()
        top.setSpacing(12)
        avatar = QLabel()
        avatar.setFixedSize(54, 54)
        avatar.setPixmap(rounded_pixmap(repo.owner_avatar, 54, 54, 12))
        avatar.setStyleSheet("border-radius: 12px;")
        top.addWidget(avatar)
        text = QVBoxLayout()
        text.setSpacing(2)
        name = QLabel(repo.full_name)
        name.setObjectName("DialogHeading")
        text.addWidget(name)
        desc = QLabel(repo.description or "暂无描述")
        desc.setTextFormat(Qt.TextFormat.PlainText)
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        text.addWidget(desc)
        top.addLayout(text, 1)
        self.body.addLayout(top)

        stats = QHBoxLayout()
        for icon_name, value in (
            ("star", f"{repo.stars:,}"),
            ("mods", f"{repo.forks:,}"),
            ("clock", (repo.updated_at or "—")[:10]),
            ("package", repo.language or "—"),
        ):
            stats.addWidget(IconChip(icon_name, value, "muted"))
        stats.addStretch(1)
        self.body.addLayout(stats)

        self.body.addWidget(HLine())
        reader = QTextBrowser()
        reader.setOpenExternalLinks(False)
        reader.setObjectName("Readme")
        content = readme.strip() or "这个仓库没有 README，或内容暂时无法读取。"
        if len(content) > 40000:
            content = content[:40000] + "\n\n…（内容已截断）"
        reader.setPlainText(content)
        self.reader = reader
        self.translation = TranslationBar(parent, "翻译说明")
        self.body.addWidget(self.translation)
        self.body.addWidget(reader, 1)
        source = {"description": repo.description or "",
                  "text": content if readme.strip() and not readme.startswith("README 读取失败") else ""}

        def display(values):
            desc.setText(values["description"] or "暂无描述")
            render_text(reader, values["text"] or content, content, plain=True)

        self.finished.connect(lambda _: self.translation.clear())
        self.translation.set_content(source, display, article=True)

        install = primary_button("安装到 MOD 目录", "download")
        install.clicked.connect(self._install)
        self.footer.insertWidget(0, install)
        site = ghost_button("打开 GitHub", "external")
        site.clicked.connect(lambda: self.open_url(repo.html_url))
        self.footer.addWidget(site)
        close = ghost_button("关闭")
        close.clicked.connect(self.reject)
        self.footer.addWidget(close)

    def _install(self) -> None:
        self.accept()
        self.on_install()


class LaunchOptionsDialog(BaseDialog):
    def __init__(self, parent: QWidget, *, skip_launcher: bool, extra_args: str):
        super().__init__(parent, "启动选项", 500)
        intro = QLabel("选择本次启动方式。设置会保存，下次仍按此方式启动。")
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        self.body.addWidget(intro)

        self.skip_box = QCheckBox("跳过 Paradox 启动器，直接启动游戏")
        self.skip_box.setChecked(skip_launcher)
        self.body.addWidget(self.skip_box)

        caption = QLabel("额外启动参数")
        caption.setObjectName("FieldCaption")
        self.body.addWidget(caption)
        self.args_edit = QLineEdit(extra_args)
        self.args_edit.setPlaceholderText("例如：-windowed -nolog")
        self.body.addWidget(self.args_edit)

        hint = QLabel("留空表示使用游戏默认参数。参数使用空格分隔。")
        hint.setObjectName("Hint")
        self.body.addWidget(hint)

        start = primary_button("启动游戏", "play")
        start.clicked.connect(self.accept)
        self.footer.insertWidget(0, start)
        cancel = ghost_button("取消")
        cancel.clicked.connect(self.reject)
        self.footer.addWidget(cancel)

    def values(self) -> tuple[bool, str]:
        return self.skip_box.isChecked(), self.args_edit.text().strip()


class UrlDialog(BaseDialog):
    def __init__(self, parent: QWidget, *, title: str = "从链接安装"):
        super().__init__(parent, title, 560)
        intro = QLabel("支持 GitHub 仓库地址，或可直接下载的 .zip MOD 压缩包链接。")
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        self.body.addWidget(intro)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("https://github.com/owner/repo 或 https://…/mod.zip")
        self.body.addWidget(self.edit)
        hint = QLabel("启动器会安全解压到用户 MOD 目录，不会执行压缩包内的程序。")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.body.addWidget(hint)
        self.ok = primary_button("下载并安装", "download")
        self.ok.clicked.connect(self._accept)
        self.footer.insertWidget(0, self.ok)
        cancel = ghost_button("取消")
        cancel.clicked.connect(self.reject)
        self.footer.addWidget(cancel)

    def _accept(self) -> None:
        if not self.edit.text().strip():
            self.edit.setFocus()
            return
        self.accept()

    def url(self) -> str:
        return self.edit.text().strip()


class ModDetailDialog(BaseDialog):
    def __init__(
        self,
        parent: QWidget,
        mod: Mod,
        *,
        target: str = "",
        game,
        on_toggle: Callable[[bool], None],
        on_delete: Callable[[], None],
        open_url: Callable[[str], None],
    ):
        title_text = mod.localized_name(target)
        super().__init__(parent, f"MOD · {title_text}", 600)
        self.mod = mod
        self.on_toggle = on_toggle
        self.on_delete = on_delete
        self.open_url = open_url

        top = QHBoxLayout()
        pic = image_label(mod.picture, 132, 132, 10)
        top.addWidget(pic)
        info = QVBoxLayout()
        info.setSpacing(5)
        title = QLabel(title_text)
        title.setObjectName("DialogHeading")
        title.setWordWrap(True)
        info.addWidget(title)
        if mod.translated_name and mod.translation_lang == target:
            original = QLabel(mod.name)
            original.setObjectName("Muted")
            original.setWordWrap(True)
            info.addWidget(original)
        badges = QHBoxLayout()
        badges.setSpacing(5)
        badges.addWidget(Badge(mod.source_label, "indigo" if mod.source == "github" else "muted"))
        label, tone = version_status(mod.supported_version, game)
        badges.addWidget(Badge(label, tone))
        if mod.has_translation(target):
            badges.addWidget(Badge("已翻译", "indigo"))
        badges.addWidget(Badge("已启用" if mod.enabled else "已停用", "green" if mod.enabled else "muted"))
        badges.addStretch(1)
        info.addLayout(badges)
        meta = QLabel(f"目录：{mod.dir_name}\n版本：{mod.version or '未标注'}")
        meta.setObjectName("Muted")
        meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(meta)
        top.addLayout(info, 1)
        self.body.addLayout(top)
        self.body.addWidget(HLine())
        desc = QLabel(mod.localized_description(target) or "这个 MOD 没有提供描述。")
        desc.setObjectName("BodyText")
        desc.setWordWrap(True)
        desc.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.addWidget(desc)
        if mod.reason:
            reason = QLabel(mod.reason)
            reason.setObjectName("HintWarn")
            reason.setWordWrap(True)
            self.body.addWidget(reason)

        self.toggle_button = primary_button("停用 MOD" if mod.enabled else "启用 MOD")
        self.toggle_button.clicked.connect(self._toggle)
        self.footer.insertWidget(0, self.toggle_button)
        if mod.deletable:
            delete = danger_button("删除", "trash")
            delete.clicked.connect(self._delete)
            self.footer.addWidget(delete)
        if mod.install_url:
            site = ghost_button("来源页面", "external")
            site.clicked.connect(lambda: self.open_url(mod.install_url))
            self.footer.addWidget(site)
        close = ghost_button("关闭")
        close.clicked.connect(self.reject)
        self.footer.addWidget(close)

    def _toggle(self) -> None:
        enabled = not self.mod.enabled
        try:
            self.on_toggle(enabled)
        except Exception as exc:  # noqa: BLE001
            self.toggle_button.setText(str(exc))
            return
        self.mod.enabled = enabled
        self.toggle_button.setText("停用 MOD" if enabled else "启用 MOD")

    def _delete(self) -> None:
        self.accept()
        self.on_delete()
