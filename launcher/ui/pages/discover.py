"""Discover page: read GitHub / web pages without leaving the launcher."""

from __future__ import annotations

import html
import re
from urllib.parse import urlparse

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...services.web import SITES
from ..theme import COLORS
from ..reading import TranslationBar, render_text
from ..widgets import (
    Badge,
    Card,
    EmptyState,
    HLine,
    ScrollPage,
    ghost_button,
    line_edit,
    make_label,
    page_header,
    pixmap,
    primary_button,
)

_GITHUB_RE = re.compile(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)", re.I)


def _looks_like_url(text: str) -> bool:
    return bool(re.match(r"^https?://", text.strip(), re.I)) or (
        " " not in text and "." in text and not text.startswith(".")
    )


class SiteRow(QWidget):
    def __init__(self, site, on_read, on_open, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SiteRow")
        if isinstance(site, dict):
            name, url, description = site.get("name", "网站"), site.get("url", ""), site.get("description", "")
        else:
            name, url, description = site
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 5, 0, 5)
        layout.setSpacing(8)
        chip = QLabel()
        chip.setPixmap(pixmap("globe", 16, COLORS["muted"]))
        layout.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = make_label(name, name="BodyStrong")
        texts.addWidget(title)
        desc = make_label(description, name="Hint", wrap=True)
        texts.addWidget(desc)
        layout.addLayout(texts, 1)
        read = ghost_button("读取", "")
        read.setFixedHeight(28)
        read.clicked.connect(lambda: on_read(url))
        layout.addWidget(read, 0, Qt.AlignmentFlag.AlignVCenter)
        open_btn = ghost_button("打开", "external")
        open_btn.setFixedHeight(28)
        open_btn.clicked.connect(lambda: on_open(url))
        layout.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignVCenter)


class RepoMini(Card):
    def __init__(self, repo, on_click, parent: QWidget | None = None):
        super().__init__(parent, soft=True, padding=10)
        self.set_clickable(True)
        self.clicked.connect(lambda: on_click(repo))
        top = QHBoxLayout()
        top.setSpacing(6)
        title = make_label(repo.full_name, name="SmallStrong", wrap=True)
        top.addWidget(title, 1)
        star = QLabel(f"★ {repo.stars}")
        star.setObjectName("Hint")
        top.addWidget(star)
        self.body.addLayout(top)
        desc = make_label(repo.description or "暂无简介", name="Hint", wrap=True)
        desc.setTextFormat(Qt.TextFormat.PlainText)
        self.description = desc
        self.body.addWidget(desc)
        meta = make_label(
            f"{repo.language or '未知语言'} · 更新 {repo.updated_at[:10] if repo.updated_at else '未知'}",
            name="Tiny",
        )
        self.body.addWidget(meta)


class DiscoverPage(ScrollPage):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent, margins=(30, 20, 30, 28))
        self.app = app
        self._read_seq = self._repo_seq = 0
        self._featured_loaded = False
        self._current_url = ""
        self._build()

    def _build(self) -> None:
        open_browser = ghost_button("打开浏览器", "external")
        open_browser.clicked.connect(
            lambda: self.app.open_url("https://github.com/topics/stellaris")
        )
        self.add_layout(
            page_header(
                "发现",
                "直接读取 GitHub、Steam、Wiki 与 Paradox 页面；内容以纯文本呈现，不执行网页脚本。",
                [open_browser],
            )
        )

        search_card = Card(padding=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(pixmap("search", 18, COLORS["muted"]))
        row.addWidget(icon)
        self.url_edit = line_edit("粘贴网页链接，或输入 GitHub 仓库 owner/repo…")
        self.url_edit.returnPressed.connect(self.load)
        row.addWidget(self.url_edit, 1)
        self.load_button = primary_button("读取", "arrow-right")
        self.load_button.clicked.connect(self.load)
        row.addWidget(self.load_button)
        search_card.body.addLayout(row)
        self.add(search_card)

        columns = QHBoxLayout()
        columns.setSpacing(14)

        reader = Card(padding=0)
        head = QHBoxLayout()
        head.setContentsMargins(16, 12, 12, 10)
        self.page_title = make_label("网页阅读器", name="SectionTitle", wrap=True)
        head.addWidget(self.page_title, 1)
        self.cached_badge = Badge("", "muted")
        self.cached_badge.hide()
        head.addWidget(self.cached_badge)
        self.open_button = ghost_button("打开原页", "external")
        self.open_button.clicked.connect(self._open_current)
        head.addWidget(self.open_button)
        reader.body.addLayout(head)
        self.page_title.setTextFormat(Qt.TextFormat.PlainText)
        self.translation = TranslationBar(self.app, "翻译全文", inset=16)
        reader.body.addWidget(self.translation)
        reader.body.addWidget(HLine())
        self.meta_label = make_label("", name="Hint")
        self.meta_label.setContentsMargins(16, 0, 16, 0)
        reader.body.addWidget(self.meta_label)
        self.reader = QTextBrowser()
        self.reader.setObjectName("WebReader")
        self.reader.setOpenExternalLinks(True)
        self.reader.setMinimumHeight(430)
        reader.body.addWidget(self.reader, 1)
        self.empty = EmptyState(
            "globe",
            "还没有内容",
            "在上方粘贴网页地址，或从右侧站点开始。\n例如 https://github.com/topics/stellaris",
        )
        self.empty.setContentsMargins(16, 10, 16, 24)
        reader.body.addWidget(self.empty, 1)
        self.reader.hide()
        columns.addWidget(reader, 3)

        side = QVBoxLayout()
        side.setSpacing(12)
        sites = Card(padding=14)
        sites.body.addWidget(make_label("常用站点", name="SectionTitle"))
        sites.body.addWidget(
            make_label("点击“读取”在启动器内查看，或“打开”交给浏览器。", name="Hint", wrap=True)
        )
        for site in SITES:
            sites.body.addWidget(SiteRow(site, self.read_url, self.app.open_url))
        side.addWidget(sites)

        github_card = Card(padding=14)
        gh_head = QHBoxLayout()
        gh_head.addWidget(make_label("GitHub · Stellaris", name="SectionTitle"), 1)
        refresh = ghost_button("", "refresh")
        refresh.setFixedWidth(32)
        refresh.clicked.connect(self._load_featured)
        gh_head.addWidget(refresh)
        github_card.body.addLayout(gh_head)
        gh_sub = make_label("按 Star 排序的开源项目与工具。", name="Hint", wrap=True)
        github_card.body.addWidget(gh_sub)
        self.repo_translation = TranslationBar(self.app, "翻译简介")
        github_card.body.addWidget(self.repo_translation)
        self.repo_box = QVBoxLayout()
        self.repo_box.setSpacing(6)
        github_card.body.addLayout(self.repo_box)
        self.repo_loading = make_label("正在加载…", name="Hint")
        github_card.body.addWidget(self.repo_loading)
        side.addWidget(github_card)
        side.addStretch(1)
        columns.addLayout(side, 2)
        self.add_layout(columns, 1)

    # ------------------------------------------------------------------ reader
    def read_url(self, url: str) -> None:
        url = url.strip()
        if not url:
            return
        self.url_edit.setText(url)
        self._read(url)

    def load(self) -> None:
        text = self.url_edit.text().strip()
        if not text:
            self.app.toast("请输入网页地址")
            return
        if _GITHUB_RE.match(text):
            self.app.open_github_repo_url(text)
            return
        if not _looks_like_url(text):
            if "/" in text and text.count("/") == 1:
                self.app.open_github_repo_url(f"https://github.com/{text}")
                return
            self.app.toast("请输入完整链接，例如 https://github.com/topics/stellaris", "gold")
            return
        if not text.lower().startswith(("http://", "https://")):
            text = "https://" + text
        self._read(text)

    def _read(self, url: str) -> None:
        self._read_seq += 1
        seq = self._read_seq
        self.translation.clear()
        self._current_url = url
        self.page_title.setText("正在读取…")
        self.meta_label.setText("")
        self.empty.hide()
        self.reader.setHtml(
            f'<div style="color:{COLORS["muted"]}; padding:18px">正在读取 {html.escape(url)} …</div>'
        )
        self.reader.show()
        self.cached_badge.hide()
        self.load_button.setEnabled(False)

        def done(page) -> None:
            if seq != self._read_seq:
                return
            self.load_button.setEnabled(True)
            self._show_page(page)

        def failed(exc) -> None:
            if seq != self._read_seq:
                return
            self.load_button.setEnabled(True)
            self.page_title.setText("读取失败")
            self.meta_label.setText(str(exc))
            self.reader.setHtml(
                f'<div style="color:{COLORS["muted"]}">无法读取该页面。'
                "请检查网络、代理或链接是否有效。</div>"
            )
            self.reader.show()

        self.app.run_task(
            lambda: self.app.web.fetch(url),
            done,
            failed,
            "读取网页…",
        )

    def _show_page(self, page) -> None:
        self._current_url = page.url
        self.page_title.setText(page.title or page.url)
        bits = [page.site or urlparse(page.url).netloc]
        if page.word_count:
            bits.append(f"{page.word_count:,} 词")
        if page.cached:
            bits.append("离线缓存")
        self.meta_label.setText("  ·  ".join(bits))
        self.cached_badge.setText("缓存")
        self.cached_badge.set_tone("gold" if page.cached else "muted")
        self.cached_badge.setVisible(page.cached)
        source = {"title": page.title if page.title != page.url else "", "text": page.text or ""}

        def display(values):
            self.page_title.setText(values["title"] or page.url)
            render_text(self.reader, values["text"] or "（页面没有可提取的正文）", source["text"])

        display(source)
        self.translation.set_content(source, display, article=True)
        self.empty.hide()
        self.reader.show()
        self.reader.verticalScrollBar().setValue(0)

    def _open_current(self) -> None:
        if self._current_url:
            self.app.open_url(self._current_url)

    # ------------------------------------------------------------------ github
    def refresh_translations(self):
        self.translation.refresh()
        self.repo_translation.refresh()

    def refresh(self) -> None:
        self.refresh_translations()
        if not self._featured_loaded:
            self._load_featured()

    def _load_featured(self) -> None:
        self._repo_seq += 1
        seq = self._repo_seq
        self._featured_loaded = True
        self.repo_loading.setText("正在加载 GitHub…")
        self.repo_loading.show()

        def done(result) -> None:
            if seq != self._repo_seq:
                return
            self.repo_translation.clear()
            repos, _total = result
            while self.repo_box.count():
                item = self.repo_box.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            cards, source = [], {}
            for i, repo in enumerate(repos[:4]):
                card = RepoMini(repo, self.app.open_github_repo)
                self.repo_box.addWidget(card)
                cards.append(card)
                source[str(i)] = repo.description or ""

            def display(items):
                for i, card in enumerate(cards):
                    card.description.setText(items[str(i)] or "暂无简介")

            self.repo_translation.set_content(source, display)
            self.repo_loading.setText("暂无结果" if not repos else "")
            self.repo_loading.setVisible(not repos)

        def failed(exc) -> None:
            if seq != self._repo_seq:
                return
            self.repo_loading.setText(f"GitHub 暂不可用：{exc}")
            self.repo_loading.show()

        self.app.run_task(
            lambda: self.app.github.search("stellaris", sort="stars", per_page=8),
            done,
            failed,
            "查询 GitHub…",
        )
