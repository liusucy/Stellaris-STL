"""Landing dashboard: launch, version summary, news and shortcuts."""

from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ...dlc import summary as dlc_summary
from ...mods import needs_review
from ..icons import icon, pixmap
from ..theme import COLORS
from ..widgets import (
    Card,
    HLine,
    ScrollPage,
    StatCard,
    ghost_button,
    icon_button,
    make_label,
    primary_button,
)


class HeroArt(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(360, 190)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        cx, cy = width * 0.62, height * 0.54
        radius = min(height * 0.36, 70)

        # faint orbit rings behind the planet
        painter.save()
        painter.setPen(QPen(QColor(88, 215, 242, 26), 1))
        painter.translate(cx, cy)
        painter.rotate(-16)
        for extra in (18, 44, 74):
            painter.drawEllipse(QRectF(-radius - extra, -radius * 0.42 - extra * 0.2, (radius + extra) * 2, (radius * 0.42 + extra * 0.2) * 2))
        painter.restore()

        # planet body
        body = QRadialGradient(cx - radius * 0.35, cy - radius * 0.38, radius * 1.35)
        body.setColorAt(0.0, QColor("#9ad8e6"))
        body.setColorAt(0.32, QColor("#4d93a8"))
        body.setColorAt(0.68, QColor("#1b495b"))
        body.setColorAt(1.0, QColor("#071820"))
        painter.setBrush(QBrush(body))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # atmospheric highlights and cloud bands
        painter.save()
        clip = QPainterPath()
        clip.addEllipse(QPointF(cx, cy), radius, radius)
        painter.setClipPath(clip)
        painter.setBrush(QColor(190, 240, 250, 26))
        painter.drawEllipse(QRectF(cx - radius * 0.8, cy - radius * 1.15, radius * 1.6, radius * 0.55))
        painter.setBrush(QColor(6, 18, 26, 58))
        painter.drawEllipse(QRectF(cx - radius * 0.95, cy + radius * 0.18, radius * 1.9, radius * 0.48))
        painter.setPen(QPen(QColor(230, 255, 255, 24), 1))
        painter.drawArc(QRectF(cx - radius * 0.9, cy - radius * 0.2, radius * 1.8, radius * 0.8), 12 * 16, 118 * 16)
        painter.restore()

        # distant star and a tiny moon
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(226, 250, 255, 190))
        painter.drawEllipse(QPointF(cx - radius * 1.9, cy - radius * 1.05), 2.2, 2.2)
        painter.setBrush(QColor(125, 190, 210, 150))
        painter.drawEllipse(QPointF(cx + radius * 1.55, cy - radius * 0.75), 4.2, 4.2)

        # foreground ring
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-16)
        ring = QRectF(-radius * 1.62, -radius * 0.31, radius * 3.24, radius * 0.62)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(136, 225, 242, 125), 1.4))
        painter.drawArc(ring, 0, 180 * 16)
        painter.setPen(QPen(QColor(196, 238, 248, 55), 4))
        painter.drawArc(ring.adjusted(-2, -2, 2, 2), 0, 180 * 16)
        painter.restore()
        painter.end()


class HeroCard(QFrame):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("HeroCard")
        self.setMinimumHeight(236)
        self.setMaximumHeight(248)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 24, 18, 24)
        layout.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(4)

        kicker = QLabel("PARADOX INTERACTIVE  ·  GRAND STRATEGY")
        kicker.setObjectName("HeroKicker")
        left.addWidget(kicker)

        title = QLabel("STELLARIS")
        title.setObjectName("HeroTitle")
        left.addWidget(title)

        self.version_label = QLabel("正在读取游戏版本…")
        self.version_label.setObjectName("HeroVersion")
        left.addWidget(self.version_label)

        self.path_label = QLabel("")
        self.path_label.setObjectName("HeroPath")
        self.path_label.setWordWrap(False)
        left.addWidget(self.path_label)

        left.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.play_button = primary_button("启动游戏", "play")
        self.play_button.setMinimumWidth(132)
        self.play_button.setMinimumHeight(38)
        self.play_button.clicked.connect(
            lambda: self.app.start_game() if self.app.game else self.app.navigate("settings")
        )
        buttons.addWidget(self.play_button)
        options = ghost_button("启动选项")
        options.setMinimumHeight(38)
        options.clicked.connect(self.app.open_launch_options)
        buttons.addWidget(options)
        folder = ghost_button("游戏目录", "folder")
        folder.setMinimumHeight(38)
        folder.clicked.connect(lambda: self.app.open_game_folder())
        buttons.addWidget(folder)
        self.path_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.options, self.folder = options, folder
        left.addLayout(buttons)
        layout.addLayout(left, 1)
        layout.addWidget(HeroArt(), 1)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        painter.setClipPath(path)

        base = QLinearGradient(0, 0, self.width(), self.height())
        base.setColorAt(0.0, QColor("#07131f"))
        base.setColorAt(0.45, QColor("#0a2330"))
        base.setColorAt(1.0, QColor("#061018"))
        painter.fillRect(rect, base)

        glow = QRadialGradient(self.width() * 0.78, self.height() * 0.35, self.width() * 0.55)
        glow.setColorAt(0.0, QColor(64, 196, 225, 42))
        glow.setColorAt(0.55, QColor(38, 128, 160, 16))
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, glow)

        rng = random.Random(19)
        painter.setPen(Qt.PenStyle.NoPen)
        for _ in range(46):
            x = rng.random() * self.width()
            y = rng.random() * self.height() * 0.8
            size = rng.choice((0.7, 0.9, 1.1, 1.5))
            painter.setBrush(QColor(210, 245, 255, rng.randint(35, 150)))
            painter.drawEllipse(QPointF(x, y), size, size)

        painter.setPen(QPen(QColor(104, 190, 214, 14), 1))
        for x in range(0, self.width(), 34):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 34):
            painter.drawLine(0, y, self.width(), y)

        painter.setClipping(False)
        painter.setPen(QPen(QColor("#1c3448"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 16, 16)
        painter.end()

    def update_game(self, game) -> None:
        self.play_button.setText("启动游戏" if game else "设置游戏目录")
        self.play_button.setIcon(icon("play" if game else "folder", 16, "#081320"))
        self.options.setVisible(bool(game))
        self.folder.setVisible(bool(game))
        self.version_label.setText(game.display_version if game else "未检测到 Stellaris")
        path = str(game.path) if game else "选择游戏安装目录即可开始"
        self.path_label.setToolTip(path)
        self._fit_path()

    def _fit_path(self) -> None:
        label = self.path_label
        label.setText(label.fontMetrics().elidedText(
            label.toolTip(), Qt.TextElideMode.ElideMiddle, max(160, label.width())
        ))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_path()


class NoticeCard(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("NoticeCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(pixmap("spark", 16, COLORS["accent"]))
        layout.addWidget(mark)
        self.text_label = QLabel()
        self.text_label.setStyleSheet("color: #cfeefa; font-size: 12px;")
        layout.addWidget(self.text_label, 1)
        self.action = QPushButton("查看 DLC")
        self.action.setObjectName("Chip")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.action)
        self.close_button = icon_button("close", "忽略", size=12, color=COLORS["muted_2"], button_size=26)
        layout.addWidget(self.close_button)
        self.hide()


class HomePage(ScrollPage):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent, margins=(30, 20, 30, 24))
        self.app = app
        self.body.setSpacing(14)

        self.hero = HeroCard(app)
        self.add(self.hero)

        self.notice = NoticeCard()
        self.notice.action.clicked.connect(lambda: self.app.navigate("dlc"))
        self._dismissed_report = None
        self.notice.close_button.clicked.connect(self._dismiss_report)
        self.add(self.notice)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.dlc_stat = StatCard("dlc", "—", "DLC 已启用", tone="accent")
        self.mod_stat = StatCard("mods", "—", "MOD 已启用", tone="indigo")
        self.review_stat = StatCard("spark", "—", "待检查 MOD", tone="gold")
        for card, callback, tip in (
            (self.dlc_stat, lambda: self.app.navigate("dlc"), "管理 DLC"),
            (self.mod_stat, lambda: self._open_mods(False), "查看全部 MOD"),
            (self.review_stat, lambda: self._open_mods(True), "查看文件缺失或版本不匹配的 MOD"),
        ):
            card.set_clickable()
            card.setToolTip(tip)
            card.clicked.connect(callback)
            stats.addWidget(card, 1)
        self.add_layout(stats)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        self.news_card = Card()
        self.news_card.setMinimumHeight(202)
        news_head = QHBoxLayout()
        news_head.addWidget(make_label("最新动态", name="SectionTitle"), 1)
        self.news_source = make_label("STEAM NEWS", name="Tiny")
        news_head.addWidget(self.news_source)
        reload_news = icon_button("refresh", "刷新动态", button_size=26)
        reload_news.clicked.connect(lambda: self.app._load_news(refresh=True))
        self.reload_news = reload_news
        web_news = icon_button("external", "在浏览器打开 Steam 新闻", button_size=26)
        web_news.clicked.connect(lambda: self.app.open_url("https://store.steampowered.com/news/app/281990"))
        news_head.addWidget(web_news)
        news_head.addWidget(reload_news)
        self.news_card.body.addLayout(news_head)
        self.news_box = QVBoxLayout()
        self.news_box.setSpacing(3)
        self.news_card.body.addLayout(self.news_box)
        self.news_card.body.addStretch(1)
        columns.addWidget(self.news_card, 3)

        actions = Card(padding=16)
        actions.setMinimumWidth(268)
        actions.setMaximumWidth(292)
        actions.body.addWidget(make_label("快捷操作", name="SectionTitle"))
        for icon_name, text, callback in (
            ("sync", "同步 DLC 目录", self.app.sync_dlc),
            ("download", "从 ZIP 安装 MOD", self.app.install_zip_dialog),
            ("link", "从链接安装 MOD", self.app.import_url_dialog),
        ):
            button = QPushButton(text)
            button.setObjectName("QuickAction")
            button.setIcon(icon(icon_name, 15, COLORS["muted"]))
            button.setIconSize(QSize(15, 15))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(callback)
            actions.body.addWidget(button)
        actions.body.addStretch(1)
        columns.addWidget(actions, 0)
        self.add_layout(columns)

        self.refresh()

    def _open_mods(self, review: bool) -> None:
        self.app.mods_page.show_installed(review, refresh=False)
        self.app.navigate("mods")

    def refresh(self) -> None:
        game = self.app.game
        self.hero.update_game(game)
        info = dlc_summary(self.app.dlcs)
        mods = self.app.mods
        self.dlc_stat.set_value(f"{info['enabled']} / {info['total']}" if game else "—")
        self.mod_stat.set_value(f"{sum(m.enabled for m in mods)} / {len(mods)}" if game else "—")
        self.review_stat.set_value(str(sum(needs_review(m, game) for m in mods)) if game else "—")
        self._render_notice()
        self.reload_news.setEnabled(not self.app.news_loading)
        self.news_source.setText("更新中…" if self.app.news_loading else self.app.news_source)
        news_key = (self.app.news_loading, tuple((n.title, n.contents, n.url, n.date_text)
                                                for n in self.app.news_items[:3]))
        if getattr(self, "_news_key", None) != news_key:
            self._news_key = news_key
            self._render_news()

    def _dismiss_report(self) -> None:
        self._dismissed_report = self.app.report
        self.notice.hide()

    def _render_notice(self) -> None:
        report = self.app.report
        self.notice.hide()
        if not report or report is self._dismissed_report or not report.has_changes:
            return
        parts = []
        if report.version_changed:
            parts.append(f"游戏已更新至 v{report.new_version}")
        if report.added_dlcs:
            parts.append(f"新增 {len(report.added_dlcs)} 个 DLC")
        if report.removed_dlcs:
            parts.append(f"移除 {len(report.removed_dlcs)} 个 DLC")
        if not parts:
            parts.append("内容目录已同步")
        self.notice.text_label.setText(" · ".join(parts))
        self.notice.show()

    def _render_news(self) -> None:
        while self.news_box.count():
            item = self.news_box.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout():
                from ..widgets import clear_layout

                clear_layout(item.layout())
        news = self.app.news_items
        if not news:
            from ..widgets import EmptyState

            empty = EmptyState(
                "globe",
                "正在获取动态" if self.app.news_loading else "暂无动态",
                "正在请求 Steam 新闻…" if self.app.news_loading else "可点击右上角刷新，或在浏览器查看 Steam 新闻。",
            )
            self.news_box.addWidget(empty)
            return
        for index, item in enumerate(news[:3]):
            row = QHBoxLayout()
            row.setSpacing(10)
            date = QLabel(item.date_text or "—")
            date.setObjectName("NewsDate")
            date.setFixedWidth(68)
            row.addWidget(date, 0, Qt.AlignmentFlag.AlignTop)
            text_col = QVBoxLayout()
            text_col.setSpacing(1)
            title = QLabel(item.title)
            title.setObjectName("NewsTitle")
            title.setWordWrap(True)
            text_col.addWidget(title)
            summary = item.contents.strip().replace("\n", " ")
            title.setToolTip(summary[:400])
            row.addLayout(text_col, 1)
            open_button = icon_button("external", "打开", size=13, color=COLORS["muted_2"], button_size=28)
            open_button.clicked.connect(lambda _=False, url=item.url: self.app.open_url(url))
            row.addWidget(open_button, 0, Qt.AlignmentFlag.AlignTop)
            self.news_box.addLayout(row)
            if index < len(news[:3]) - 1:
                self.news_box.addWidget(HLine())
