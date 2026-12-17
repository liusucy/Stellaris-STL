"""AI Q&A page: chat with an OpenAI-compatible endpoint and log answers."""

from __future__ import annotations

import html
import re

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..theme import COLORS
from ..widgets import (
    Badge,
    Card,
    HLine,
    ScrollPage,
    ghost_button,
    make_label,
    page_header,
    pixmap,
    primary_button,
)

_QUICK_QUESTIONS = (
    "新手第一局怎么开局？",
    "帝国规模太高怎么办？",
    "舰船设计有哪些要点？",
    "前期科技应该怎么选？",
)


class ChatInput(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        ):
            self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def _rich_text(text: str) -> str:
    """Turn a small, safe subset of Markdown into rich text for QTextBrowser."""

    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    blocks: list[str] = []

    def fence(match: re.Match) -> str:
        blocks.append(match.group(1).strip("\n"))
        return f"\x00{len(blocks) - 1}\x00"

    text = re.sub(r"```[A-Za-z0-9_+-]*\n?(.*?)```", fence, text, flags=re.S)
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped, flags=re.S)
    escaped = re.sub(
        r"`([^`\n]+)`",
        r'<span style="font-family:Consolas,monospace;color:#9fe7f7;">\1</span>',
        escaped,
    )
    lines: list[str] = []
    for line in escaped.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith("### "):
            lines.append("<b>" + stripped[4:] + "</b>")
        elif stripped.startswith("## "):
            lines.append("<b>" + stripped[3:] + "</b>")
        elif stripped.startswith("# "):
            lines.append("<b>" + stripped[2:] + "</b>")
        elif stripped.startswith(("- ", "* ")):
            lines.append("• " + stripped[2:])
        else:
            lines.append(line)
    rendered = "<br>".join(lines)
    for index, block in enumerate(blocks):
        pre = html.escape(block).replace("\n", "<br>")
        rendered = rendered.replace(
            f"\x00{index}\x00",
            f'<pre style="font-family:Consolas,monospace; color:#a9dfec; '
            f'margin:6px 0;">{pre}</pre>',
        )
    return rendered


class AiPage(ScrollPage):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent, margins=(30, 20, 30, 28))
        self.app = app
        self._messages: list[dict] = []
        self._context: dict | None = None
        self._sending = False
        self._build()
        self._render_chat()
        self.refresh()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.new_button = ghost_button("新对话", "plus")
        self.new_button.clicked.connect(self.new_chat)
        self.doc_button = ghost_button("训练文档", "folder")
        self.doc_button.clicked.connect(self.app.open_training_document)
        self.add_layout(
            page_header(
                "AI 问答",
                "向 AI 询问 Stellaris 攻略，或结合已选攻略原文提问。",
                [self.new_button, self.doc_button],
            )
        )

        columns = QHBoxLayout()
        columns.setSpacing(14)

        chat_card = Card(padding=0)
        head = QHBoxLayout()
        head.setContentsMargins(16, 12, 16, 10)
        head.setSpacing(8)
        head.addWidget(make_label("对话", name="SectionTitle"))
        head.addStretch(1)
        self.head_badge = Badge("", "muted")
        head.addWidget(self.head_badge)
        chat_card.body.addLayout(head)
        chat_card.body.addWidget(HLine())

        self.context_bar = QFrame()
        self.context_bar.setObjectName("ContextBar")
        ctx_layout = QHBoxLayout(self.context_bar)
        ctx_layout.setContentsMargins(12, 7, 8, 7)
        ctx_layout.setSpacing(7)
        ctx_icon = QLabel()
        ctx_icon.setPixmap(pixmap("book", 14, COLORS["accent"]))
        ctx_layout.addWidget(ctx_icon)
        self.context_label = make_label("", name="SmallStrong", wrap=True)
        ctx_layout.addWidget(self.context_label, 1)
        remove = QPushButton("移除")
        remove.setObjectName("Link")
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.clicked.connect(self.clear_context)
        ctx_layout.addWidget(remove)
        self.context_bar.hide()
        chat_card.body.addWidget(self.context_bar)

        self.chat = QTextBrowser()
        self.chat.setObjectName("ChatView")
        self.chat.setOpenExternalLinks(True)
        self.chat.setMinimumHeight(390)
        chat_card.body.addWidget(self.chat, 1)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(16, 8, 16, 6)
        input_row.setSpacing(8)
        self.input = ChatInput()
        self.input.setObjectName("ChatInput")
        self.input.setPlaceholderText("输入你的 Stellaris 问题…")
        self.input.setFixedHeight(82)
        self.input.submitted.connect(self.send)
        input_row.addWidget(self.input, 1)
        self.send_button = primary_button("发送", "arrow-right")
        self.send_button.setMinimumHeight(42)
        self.send_button.clicked.connect(self.send)
        input_row.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignBottom)
        chat_card.body.addLayout(input_row)
        hint = make_label(
            "Ctrl+Enter 发送 · Enter 换行 · AI 可能出错，请以游戏内说明与 Wiki 为准",
            name="Tiny",
        )
        hint.setContentsMargins(16, 0, 16, 10)
        chat_card.body.addWidget(hint)
        columns.addWidget(chat_card, 3)

        side = QVBoxLayout()
        side.setSpacing(12)

        status = Card(padding=14)
        status_head = QHBoxLayout()
        status_head.addWidget(make_label("当前 AI", name="SectionTitle"), 1)
        self.ai_badge = Badge("未配置", "gold")
        status_head.addWidget(self.ai_badge)
        status.body.addLayout(status_head)
        self.ai_name = make_label("", name="BodyStrong", wrap=True, selectable=True)
        status.body.addWidget(self.ai_name)
        self.ai_endpoint = make_label("", name="Tiny", wrap=True, selectable=True)
        status.body.addWidget(self.ai_endpoint)
        self.ai_hint = make_label("", name="Hint", wrap=True)
        status.body.addWidget(self.ai_hint)
        configure = ghost_button("配置 AI", "settings")
        configure.clicked.connect(self.app.open_ai_settings)
        controls = QHBoxLayout()
        controls.addWidget(configure)
        self.check_button = ghost_button("检查 AI", "refresh")
        self.check_button.setToolTip("重新读取已保存的密钥，发送简短测试问答，可能消耗少量 API 额度")
        self.check_button.clicked.connect(self.check_saved_ai)
        controls.addWidget(self.check_button)
        controls.addStretch(1)
        status.body.addLayout(controls)
        self.check_status = make_label("", name="Hint", wrap=True, selectable=True)
        self.check_status.setTextFormat(Qt.TextFormat.PlainText)
        self.check_status.hide()
        status.body.addWidget(self.check_status)
        side.addWidget(status)

        docs = Card(padding=14)
        docs_head = QHBoxLayout()
        docs_head.addWidget(make_label("训练文档", name="SectionTitle"), 1)
        self.doc_count_badge = Badge("0 条", "muted")
        docs_head.addWidget(self.doc_count_badge)
        docs.body.addLayout(docs_head)
        docs.body.addWidget(
            make_label(
                "每次成功问答都会追加到 Markdown 笔记与 JSONL 数据文件；失败或未配置时的请求不会写入。",
                name="Hint",
                wrap=True,
            )
        )
        self.doc_path_label = make_label("", name="Tiny", wrap=True, selectable=True)
        docs.body.addWidget(self.doc_path_label)
        doc_buttons = QHBoxLayout()
        doc_buttons.setSpacing(6)
        open_doc = ghost_button("打开文档", "folder")
        open_doc.clicked.connect(self.app.open_training_document)
        open_dir = ghost_button("打开目录", "folder")
        open_dir.clicked.connect(self.app.open_training_directory)
        doc_buttons.addWidget(open_doc)
        doc_buttons.addWidget(open_dir)
        doc_buttons.addStretch(1)
        docs.body.addLayout(doc_buttons)
        side.addWidget(docs)

        quick = Card(padding=14)
        quick.body.addWidget(make_label("快捷提问", name="SectionTitle"))
        for question in _QUICK_QUESTIONS:
            button = QPushButton(question)
            button.setObjectName("QuickAction")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, text=question: self.focus_question(text)
            )
            quick.body.addWidget(button)
        side.addWidget(quick)
        side.addStretch(1)
        columns.addLayout(side, 2)

        self.add_layout(columns, 1)

    # ------------------------------------------------------------------ state
    def check_saved_ai(self) -> None:
        if self._sending:
            return
        self.app.ai = ai = self.app._make_ai()
        self.refresh()
        self.check_status.show()
        if not ai.ready:
            hint = ("请填写 DeepSeek 密钥和模型名，再点击「保存设置」。"
                    if ai.provider == "deepseek" else
                    "使用 OpenAI 时，请在设置中填写密钥并点击「验证并写入环境」。")
            self.check_status.setText("没有读取到完整配置。" + hint)
            return
        self.check_button.setEnabled(False)
        self.check_status.setText("正在验证模型…")

        def finish(result):
            self.check_button.setEnabled(True)
            if ai is self.app.ai:
                ok, message = result
                self.check_status.setText(("问答通过 · " + ai.model) if ok else message)
            else:
                self.check_status.setText("配置已更新，请重新检查。")
        self.app.run_task(ai.test, finish, lambda _: finish((False, "测试未完成，请检查网络。")),
                          "验证当前 AI 配置…")

    def refresh(self) -> None:
        ai = self.app.ai
        if getattr(self, "_checked_client", None) is not ai:
            self._checked_client = ai
            self.check_status.hide()
        configured = ai.ready
        self.head_badge.setText("AI 已配置" if configured else "未配置 AI")
        self.head_badge.set_tone("green" if configured else "gold")
        self.ai_badge.setText("已配置" if configured else "未配置")
        self.ai_badge.set_tone("green" if configured else "gold")
        self.ai_name.setText(
            f"{ai.provider_label} · {ai.model}" if ai.model else ai.provider_label
        )
        self.ai_endpoint.setText(ai.url or "尚未填写接口地址。")
        if not ai.configured:
            self.ai_hint.setText("请到「设置 → AI 问答」填写接口地址与模型。")
        elif ai.needs_key and not ai.api_key:
            self.ai_hint.setText("尚未填写 API Key，远程服务通常会拒绝请求。")
        else:
            if ai.key_source and ai.key_source != "配置文件":
                self.ai_hint.setText(f"密钥来自环境变量 {ai.key_source}")
            else:
                self.ai_hint.setText("使用本机配置。" if ai.api_key else "服务未使用密钥。")
        self.send_button.setEnabled(not self._sending)
        try:
            count = self.app.qa_log.count()
        except Exception:  # noqa: BLE001
            count = 0
        self.doc_count_badge.setText(f"{count} 条")
        self.doc_count_badge.set_tone("accent" if count else "muted")
        self.doc_path_label.setText(str(self.app.qa_log.markdown_path))
        if self._context:
            self.context_label.setText(f"参考攻略：{self._context.get('title', '')}")
            self.context_bar.show()
        else:
            self.context_bar.hide()
        if not self._messages:
            self._render_chat()

    def set_context(self, title: str, text: str, url: str = "") -> None:
        self._context = {"title": title, "text": text or "", "url": url}
        self.refresh()

    def clear_context(self) -> None:
        self._context = None
        self.refresh()

    def focus_question(self, text: str = "") -> None:
        if text:
            self.input.setPlainText(text)
        self.input.setFocus()
        self.input.moveCursor(QTextCursor.MoveOperation.End)

    # ------------------------------------------------------------------ chat
    def _welcome_html(self) -> str:
        return (
            '<div style="padding:8px 4px;">'
            f'<p style="color:{COLORS["accent"]}; font-size:16px; font-weight:600;">'
            "星海攻略助手</p>"
            '<p style="color:#9fb6c8; font-size:12px; line-height:160%;">'
            "可以问我开局规划、帝国规模、舰船设计、科技路线等问题。"
            "也可以先在「攻略查询」打开一篇 Wiki 攻略，再点击「让 AI 解读」，"
            "让回答结合原文。</p>"
            f'<p style="color:{COLORS["muted_2"]}; font-size:11px;">'
            "每次成功问答都会记录到本地训练文档。</p>"
            "</div>"
        )

    def _bubble(self, message: dict) -> str:
        role = message.get("role")
        user = role == "user"
        failed = bool(message.get("failed"))
        label = "你" if user else "AI"
        accent = COLORS["accent"] if user else COLORS["indigo"]
        background = "#0c1c2b" if user else "#0a1521"
        tag = (
            f' <span style="color:{COLORS["red"]}; font-size:10px;">请求失败</span>'
            if failed
            else ""
        )
        body = _rich_text(str(message.get("content") or ""))
        return (
            f'<table width="100%" cellspacing="0" cellpadding="0" '
            f'style="margin-bottom:10px;"><tr><td bgcolor="{background}" '
            f'style="padding:10px 12px;">'
            f'<p style="margin:0 0 4px 0; color:{accent}; font-size:11px;">'
            f"<b>{label}</b>{tag}</p>"
            f'<p style="margin:0; color:#dceaf5; font-size:13px; line-height:150%;">'
            f"{body}</p></td></tr></table>"
        )

    def _render_chat(self) -> None:
        if not self._messages:
            self.chat.setHtml(self._welcome_html())
            return
        parts = [
            '<html><body style="background-color:#08111b; color:#c9dae7; '
            'font-family:\'Microsoft YaHei UI\',\'PingFang SC\',sans-serif;">'
        ]
        for message in self._messages:
            parts.append(self._bubble(message))
        parts.append("</body></html>")
        self.chat.setHtml("".join(parts))
        QTimer.singleShot(0, self._scroll_bottom)

    def _scroll_bottom(self) -> None:
        bar = self.chat.verticalScrollBar()
        bar.setValue(bar.maximum())

    def send(self) -> None:
        if self._sending:
            return
        question = self.input.toPlainText().strip()
        if not question:
            self.app.toast("请输入你想问的问题", "gold")
            return
        ai = self.app.ai
        if not ai.ready:
            self.app.toast("请先在设置中完成 AI 配置", "gold")
            self.app.open_ai_settings()
            return
        history = [
            message
            for message in self._messages
            if message.get("role") in {"user", "assistant"}
            and not message.get("failed")
        ]
        context = dict(self._context or {})
        game = self.app.game
        dlcs = [d for d in self.app.dlcs if getattr(d, "enabled", False)]
        game_version = getattr(game, "display_version", "") if game else ""
        self._messages.append({"role": "user", "content": question})
        self.input.clear()
        self._sending = True
        self.send_button.setEnabled(False)
        self._render_chat()

        def done(result) -> None:
            self._sending = False
            answer = (result.text or "").strip()
            self._messages.append(
                {"role": "assistant", "content": answer, "model": result.model}
            )
            saved = True
            if self.app.settings.ai_record_qa:
                try:
                    self.app.qa_log.append(
                        question,
                        answer,
                        reference=context.get("title") or "AI 自由问答",
                        source_url=context.get("url", ""),
                        model=result.model or ai.model,
                        provider=ai.provider_label,
                        game_version=game_version,
                        tags=["ai-qa"],
                    )
                except Exception as exc:  # noqa: BLE001
                    saved = False
                    self.app.toast(f"回答完成，但训练文档写入失败：{exc}", "red")
            self._render_chat()
            self.refresh()
            if saved and self.app.settings.ai_record_qa:
                self.app.toast("回答完成，已写入训练文档")

        def failed(exc) -> None:
            self._sending = False
            self._messages.append(
                {
                    "role": "assistant",
                    "content": str(exc),
                    "failed": True,
                }
            )
            self._render_chat()
            self.refresh()
            self.app.toast(str(exc), "red")

        self.app.run_task(
            lambda q=question, h=history, c=context: ai.ask(
                q,
                history=h,
                context=c.get("text", ""),
                context_title=c.get("title", ""),
                game_version=game_version,
                dlcs=dlcs,
            ),
            done,
            failed,
            "AI 正在思考…",
        )

    def new_chat(self) -> None:
        if self._sending:
            self.app.toast("请等待当前回答完成", "gold")
            return
        self._messages.clear()
        self._context = None
        self.input.clear()
        self._render_chat()
        self.refresh()
        self.app.toast("已开始新对话")
