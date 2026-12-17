"""Shared controls for translation, switching back to source and cancelling reads."""
from __future__ import annotations

import html
from threading import Event

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..services.reading import URL, translate_reading
from .widgets import ghost_button, make_label


def render_text(reader, text: str, source: str, *, plain=False):
    """Keep relative scroll position and only activate links present in the source."""
    scroll = reader.verticalScrollBar()
    fraction = scroll.value() / max(scroll.maximum(), 1)
    if plain:
        reader.setPlainText(text)
    else:
        links = set(URL.findall(source))
        out = []
        start = 0
        for match in URL.finditer(text):
            out.append(html.escape(text[start:match.start()]))
            link = html.escape(match.group())
            out.append(f'<a href="{link}">{link}</a>' if match.group() in links else link)
            start = match.end()
        out.append(html.escape(text[start:]))
        body = "".join(out).replace("\n", "<br>")
        reader.setHtml(f'<div style="line-height:1.65;font-size:13px">{body}</div>')
    scroll.setValue(round(fraction * scroll.maximum()))


class TranslationBar(QWidget):
    progress = Signal(object, int, int)

    def __init__(self, app, action, *, inset=0):
        super().__init__()
        self.app = app
        self.action = action
        self.original = {}
        self.result = None
        self.showing = False
        self.stop = None
        self.render = None
        self.signature = None
        row = QHBoxLayout(self)
        row.setContentsMargins(inset, 0, inset, 0)
        self.button = ghost_button(action, "translate")
        self.button.clicked.connect(self.toggle)
        row.addWidget(self.button)
        self.status = make_label("", name="Hint", wrap=True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.status, 1)
        self.progress.connect(self._progress)
        self.hide()

    def _signature(self):
        tr = self.app.translator
        return (tr.provider, tr.endpoint, tr.target, self.app.settings.translate_enabled)

    def clear(self):
        self.cancel()
        self.original = {}
        self.render = self.result = None
        self.showing = False
        self.hide()

    def set_content(self, values, render, *, article=False):
        self.clear()
        self.original = dict(values)
        self.render = render
        self.signature = self._signature()
        self._ready()
        if (article and self.app.settings.translate_auto_reader
                and self.app.settings.translate_enabled and any(values.values())):
            self.toggle()

    def refresh(self):
        if self.original and self.signature != self._signature():
            self.cancel()
            if self.showing:
                self.render(self.original)
            self.result = None
            self.showing = False
            self.signature = self._signature()
            self._ready()

    def _ready(self):
        self.setVisible(bool(any(self.original.values()) and self.app.settings.translate_enabled))
        self.button.setText(self.action)
        tr = self.app.translator
        self.status.setText(tr.target_label)
        self.button.setToolTip(f"将文字发送到 {tr.provider_label}，翻译为{tr.target_label}。译文缓存在本机。")

    def cancel(self):
        if self.stop is not None:
            self.stop.set()
            self.stop = None

    def _progress(self, event, current, total):
        if self.stop is event:
            self.status.setText(f"翻译中 {current}/{total}")

    def toggle(self):
        self.refresh()
        if not self.original or not self.app.settings.translate_enabled:
            return
        if self.stop is not None:
            self.cancel()
            self._ready()
            self.status.setText("已取消")
            return
        if self.result:
            self._switch()
            return
        event = self.stop = Event()
        self.button.setText("取消翻译")
        self.status.setText("翻译中…")
        source, translator = self.original, self.app.translator

        def work():
            return translate_reading(translator, source, event,
                                     lambda i, n: self.progress.emit(event, i, n))

        def done(result):
            if self.stop is not event or self.app._closing:
                return
            self.stop = None
            if self.signature != self._signature():
                self.refresh()
                return
            self._ready()
            if result is None or result.failure:
                self.button.setText("重试翻译")
                self.status.setText(result.failure if result else "翻译失败，已保留原文")
            elif not result.changed:
                self.status.setText("无需翻译")
            else:
                self.result = result
                self._switch()

        self.app.run_task(work, done, lambda _: done(None), f"正在{self.action}…")

    def _switch(self):
        self.showing = not self.showing
        self.render(self.result.values if self.showing else self.original)
        self.button.setText("查看原文" if self.showing else "查看译文")
        label = self.app.translator.target_label
        if self.result.cached:
            label += " · 缓存"
        self.status.setText(label if self.showing else "原文")
