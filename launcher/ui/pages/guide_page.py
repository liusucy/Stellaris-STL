"""Guide search page backed by the Stellaris Wiki API."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ...constants import STELLARIS_WIKI_URL
from ...services.guide import (
    GUIDE_TOPICS,
    GuideResult,
    external_search_links,
)
from ..theme import COLORS
from ..reading import TranslationBar, render_text
from ..widgets import (
    Badge,
    Card,
    EmptyState,
    FlowLayout,
    HLine,
    ScrollPage,
    clear_layout,
    ghost_button,
    line_edit,
    make_label,
    page_header,
    pixmap,
    primary_button,
)


class GuideResultCard(Card):
    def __init__(self, result: GuideResult, on_click, parent: QWidget | None = None):
        super().__init__(parent, soft=True, padding=11)
        self.set_clickable(True)
        self.clicked.connect(lambda: on_click(result))
        self.title = make_label("", name="SmallStrong", wrap=True)
        self.snippet = make_label("", name="Hint", wrap=True)
        for label in (self.title, self.snippet):
            label.setTextFormat(Qt.TextFormat.PlainText)
            self.body.addWidget(label)
        self.display(result.title, result.snippet)
        parts = ["Stellaris Wiki"]
        if result.wordcount:
            parts.append(f"{result.wordcount:,} 词")
        self.body.addWidget(make_label("  ·  ".join(parts), name="Tiny"))

    def display(self, title, snippet):
        self.title.setText(title)
        value = (snippet or "点击在启动器内阅读这篇攻略。").strip()
        self.snippet.setText(value[:170].rstrip() + "…" if len(value) > 170 else value)


class GuidePage(ScrollPage):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent, margins=(30, 20, 30, 28))
        self.app = app
        self.results: list[GuideResult] = []
        self._current_page = None
        self._search_seq = 0
        self._read_seq = 0
        self._searching = False
        self._build()

    def _build(self) -> None:
        open_wiki = ghost_button("打开 Wiki", "external")
        open_wiki.clicked.connect(lambda: self.app.open_url(STELLARIS_WIKI_URL))
        self.add_layout(
            page_header(
                "攻略查询",
                "搜索 Stellaris Wiki 的机制、开局与流派攻略；可在启动器内阅读，也可以交给 AI 解读。",
                [open_wiki],
            )
        )

        search_card = Card(padding=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(pixmap("search", 18, COLORS["muted"]))
        row.addWidget(mark)
        self.query_edit = line_edit(
            "输入关键词，例如 新手开局、舰船设计、Empire size…"
        )
        self.query_edit.returnPressed.connect(self.search)
        row.addWidget(self.query_edit, 1)
        self.search_button = primary_button("查询", "arrow-right")
        self.search_button.clicked.connect(lambda: self.search())
        row.addWidget(self.search_button)
        search_card.body.addLayout(row)

        external_row = QHBoxLayout()
        external_row.setSpacing(6)
        external_row.addWidget(make_label("站外搜索：", name="Tiny"))
        self._external_labels: list[tuple[str, QPushButton]] = []
        for label, url in external_search_links(""):
            del url
            button = QPushButton(label)
            button.setObjectName("Link")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, name=label: self._open_external(name))
            external_row.addWidget(button)
            self._external_labels.append((label, button))
        external_row.addStretch(1)
        search_card.body.addLayout(external_row)
        search_card.body.addWidget(
            make_label(
                "官方 Wiki 以英文条目为主；中文关键词没有结果时，可尝试英文术语（如 Beginner's guide）。",
                name="Tiny",
                wrap=True,
            )
        )
        self.add(search_card)

        columns = QHBoxLayout()
        columns.setSpacing(14)

        left = Card(padding=14)
        left.body.addWidget(make_label("热门攻略", name="SectionTitle"))
        topics = QWidget()
        flow = FlowLayout(topics, margin=0, h_spacing=7, v_spacing=7)
        for topic in GUIDE_TOPICS:
            chip = QPushButton(topic["title"])
            chip.setObjectName("Chip")
            chip.setToolTip(topic["description"])
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(
                lambda checked=False, query=topic["query"]: self.search(query)
            )
            flow.addWidget(chip)
        left.body.addWidget(topics)

        result_head = QHBoxLayout()
        result_head.setSpacing(8)
        result_head.addWidget(make_label("搜索结果", name="SectionTitle"))
        result_head.addStretch(1)
        self.count_label = make_label("", name="Hint")
        result_head.addWidget(self.count_label)
        left.body.addLayout(result_head)
        self.result_translation = TranslationBar(self.app, "翻译结果")
        left.body.addWidget(self.result_translation)
        self.result_box = QVBoxLayout()
        self.result_box.setSpacing(8)
        left.body.addLayout(self.result_box)
        self.result_hint = make_label(
            "选择上方主题，或输入关键词开始查询。", name="Hint", wrap=True
        )
        self.result_box.addWidget(self.result_hint)
        left.body.addStretch(1)
        columns.addWidget(left, 2)

        reader = Card(padding=0)
        head = QHBoxLayout()
        head.setContentsMargins(16, 12, 12, 10)
        head.setSpacing(6)
        self.page_title = make_label("攻略阅读器", name="SectionTitle", wrap=True)
        head.addWidget(self.page_title, 1)
        self.cached_badge = Badge("", "muted")
        self.cached_badge.hide()
        head.addWidget(self.cached_badge)
        self.open_button = ghost_button("打开原页", "external")
        self.open_button.clicked.connect(self._open_current)
        head.addWidget(self.open_button)
        self.ai_button = ghost_button("让 AI 解读", "spark")
        self.ai_button.clicked.connect(self._ask_ai)
        self.ai_button.setEnabled(False)
        head.addWidget(self.ai_button)
        reader.body.addLayout(head)
        self.page_title.setTextFormat(Qt.TextFormat.PlainText)
        self.translation = TranslationBar(self.app, "翻译全文", inset=16)
        reader.body.addWidget(self.translation)
        reader.body.addWidget(HLine())
        self.meta_label = make_label("", name="Hint")
        self.meta_label.setContentsMargins(16, 0, 16, 0)
        self.meta_label.setWordWrap(True)
        reader.body.addWidget(self.meta_label)
        self.reader = QTextBrowser()
        self.reader.setOpenExternalLinks(True)
        self.reader.document().setDefaultStyleSheet("a { color: #58d7f2; }")
        self.reader.setMinimumHeight(420)
        reader.body.addWidget(self.reader, 1)
        self.empty = EmptyState(
            "book",
            "选择一篇攻略",
            "从左侧搜索结果或热门主题开始；\n阅读后可以让 AI 结合原文回答问题。",
        )
        self.empty.setContentsMargins(16, 10, 16, 24)
        reader.body.addWidget(self.empty, 1)
        self.reader.hide()
        columns.addWidget(reader, 3)
        self.add_layout(columns, 1)

    # ------------------------------------------------------------------ search
    def refresh(self) -> None:
        self.translation.refresh()
        self.result_translation.refresh()

    def search(self, query: str | None = None) -> None:
        if query is not None:
            self.query_edit.setText(query)
        query = (self.query_edit.text() or "").strip()
        if not query:
            self.app.toast("请输入攻略关键词", "gold")
            return
        if self._searching:
            return
        self.result_translation.clear()
        self._searching = True
        self._search_seq += 1
        seq = self._search_seq
        self.search_button.setEnabled(False)
        self.count_label.setText("")
        clear_layout(self.result_box)
        self.result_hint = make_label(f"正在查询「{query}」…", name="Hint", wrap=True)
        self.result_box.addWidget(self.result_hint)

        def done(results) -> None:
            if seq != self._search_seq:
                return
            self._searching = False
            self.search_button.setEnabled(True)
            self._render_results(results, query)

        def failed(exc) -> None:
            if seq != self._search_seq:
                return
            self._searching = False
            self.search_button.setEnabled(True)
            self.count_label.setText("0 条")
            clear_layout(self.result_box)
            self.result_hint = make_label(
                f"查询失败：{exc}", name="Hint", tone="red", wrap=True
            )
            self.result_box.addWidget(self.result_hint)
            self.app.toast(str(exc), "red")

        self.app.run_task(
            lambda q=query: self.app.guide.search(q),
            done,
            failed,
            f"搜索攻略「{query[:14]}」…",
        )

    def _render_results(self, results: list[GuideResult], query: str) -> None:
        self.result_translation.clear()
        self.results = list(results or [])
        self.count_label.setText(f"{len(self.results)} 条")
        clear_layout(self.result_box)
        if not self.results:
            self.result_hint = make_label(
                f"没有找到与「{query}」相关的 Wiki 条目。\n"
                "官方 Wiki 以英文条目为主，可以尝试英文关键词，或使用上方站外搜索。",
                name="Hint",
                wrap=True,
            )
            self.result_box.addWidget(self.result_hint)
            return
        cards, values = [], {}
        for i, result in enumerate(self.results):
            card = GuideResultCard(result, self._read)
            cards.append(card)
            self.result_box.addWidget(card)
            values[f"title{i}"] = result.title
            values[f"snippet{i}"] = result.snippet or ""

        def display(items):
            for i, card in enumerate(cards):
                card.display(items[f"title{i}"], items[f"snippet{i}"])

        self.result_translation.set_content(values, display)

    def _open_external(self, label: str) -> None:
        query = (self.query_edit.text() or "").strip()
        for name, url in external_search_links(query):
            if name == label:
                self.app.open_url(url)
                return

    # ------------------------------------------------------------------ reader
    def _read(self, result: GuideResult) -> None:
        self.translation.clear()
        self._current_page = None
        self.open_button.setEnabled(False)
        self._read_seq += 1
        seq = self._read_seq
        self.page_title.setText("正在读取…")
        self.meta_label.setText(result.title)
        self.empty.hide()
        self.cached_badge.hide()
        self.reader.setHtml(
            f'<div style="color:{COLORS["muted"]}; padding:18px">'
            f"正在读取 {html.escape(result.title)} …</div>"
        )
        self.reader.show()
        self.ai_button.setEnabled(False)

        def done(page) -> None:
            if seq != self._read_seq:
                return
            self._show_page(page)

        def failed(exc) -> None:
            if seq != self._read_seq:
                return
            self.open_button.setEnabled(True)
            self._failed_url = result.url
            self.page_title.setText("读取失败")
            self.meta_label.setText(str(exc))
            self.reader.setHtml(
                f'<div style="color:{COLORS["muted"]}; padding:8px">'
                "无法读取这篇攻略。请检查网络、代理，或点击“打开原页”在浏览器中查看。</div>"
            )
            self.reader.show()
            self.ai_button.setEnabled(False)

        self.app.run_task(
            lambda u=result.url: self.app.guide.fetch(u),
            done,
            failed,
            "读取攻略…",
        )

    def _show_page(self, page) -> None:
        self.open_button.setEnabled(True)
        self._current_page = page
        title = page.title or page.url
        if title.endswith(" - Stellaris Wiki"):
            title = title[: -len(" - Stellaris Wiki")]
        self.page_title.setText(title)
        bits = [page.site or "Stellaris Wiki"]
        if page.word_count:
            bits.append(f"{page.word_count:,} 词")
        if page.cached:
            bits.append("离线缓存")
        self.meta_label.setText("  ·  ".join(bits))
        self.cached_badge.setText("缓存")
        self.cached_badge.set_tone("gold" if page.cached else "muted")
        self.cached_badge.setVisible(page.cached)
        source = {"title": title if page.title else "", "text": page.text or ""}

        def display(values):
            self.page_title.setText(values["title"] or page.url)
            render_text(self.reader, values["text"] or "（这篇攻略没有可提取的正文）", source["text"])

        display(source)
        self.translation.set_content(source, display, article=True)
        self.empty.hide()
        self.reader.show()
        self.ai_button.setEnabled(True)
        self.reader.verticalScrollBar().setValue(0)

    def _open_current(self) -> None:
        if self._current_page is not None:
            self.app.open_url(self._current_page.url)
        elif getattr(self, "_failed_url", ""):
            self.app.open_url(self._failed_url)

    def _ask_ai(self) -> None:
        page = self._current_page
        if page is None:
            self.app.toast("请先从搜索结果中打开一篇攻略", "gold")
            return
        self.app.ask_ai_about(page)
