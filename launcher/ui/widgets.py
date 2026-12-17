"""Reusable UI atoms: cards, badges, switches, flow layout, image helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class IconChip(QWidget):
    def __init__(self, icon_name: str, text: str, tone: str = "muted", parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 9, 4)
        row.setSpacing(5)
        mark = QLabel()
        mark.setPixmap(pixmap(icon_name, 13, tone_color(tone)))
        row.addWidget(mark)
        label = QLabel(text)
        label.setStyleSheet(f"color: {tone_color(tone)}; font-size: 11px;")
        row.addWidget(label)
        self.setStyleSheet(
            f"background: {tone_bg(tone)}; border-radius: 6px;"
        )
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

from .icons import icon, pixmap
from .theme import COLORS, tone_bg, tone_color


# --------------------------------------------------------------------- helpers
def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if not item:
            continue
        widget = item.widget()
        child = item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif child is not None:
            clear_layout(child)
            child.deleteLater()


def set_margins(layout: QLayout, left: int = 0, top: int = 0, right: int = 0, bottom: int = 0) -> None:
    layout.setContentsMargins(left, top, right, bottom)


def make_label(
    text: str = "",
    *,
    name: str = "",
    tone: str = "",
    wrap: bool = False,
    selectable: bool = False,
    size: int | None = None,
) -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    if tone:
        label.setStyleSheet(f"color: {tone_color(tone)};")
    label.setWordWrap(wrap)
    label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse if selectable else Qt.TextInteractionFlag.NoTextInteraction
    )
    if size:
        font = label.font()
        font.setPixelSize(size)
        label.setFont(font)
    return label


def badge(text: str, tone: str = "muted") -> QLabel:
    return Badge(text, tone)


class Badge(QLabel):
    def __init__(self, text: str = "", tone: str = "muted", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("Badge")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self._tone = tone
        self._apply()

    def _apply(self) -> None:
        self.setProperty("tone", self._tone)
        self.setStyleSheet(
            f"background: {tone_bg(self._tone)}; color: {tone_color(self._tone)};"
        )

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self._apply()


def icon_button(
    name: str,
    tooltip: str = "",
    *,
    size: int = 18,
    color: str = COLORS["muted"],
    button_size: int = 32,
    parent: QWidget | None = None,
) -> QPushButton:
    button = QPushButton(parent)
    button.setObjectName("IconButton")
    button.setIcon(icon(name, size, color))
    button.setIconSize(QSize(size, size))
    button.setFixedSize(button_size, button_size)
    if tooltip:
        button.setToolTip(tooltip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def primary_button(text: str, icon_name: str = "", parent: QWidget | None = None) -> QPushButton:
    button = QPushButton(text, parent)
    button.setObjectName("Primary")
    if icon_name:
        button.setIcon(icon(icon_name, 16, "#041018"))
        button.setIconSize(QSize(16, 16))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def ghost_button(text: str, icon_name: str = "", parent: QWidget | None = None) -> QPushButton:
    button = QPushButton(text, parent)
    button.setObjectName("Ghost")
    if icon_name:
        button.setIcon(icon(icon_name, 15, COLORS["text_soft"]))
        button.setIconSize(QSize(15, 15))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def danger_button(text: str, icon_name: str = "trash", parent: QWidget | None = None) -> QPushButton:
    button = QPushButton(text, parent)
    button.setObjectName("Danger")
    if icon_name:
        button.setIcon(icon(icon_name, 15, COLORS["red"]))
        button.setIconSize(QSize(15, 15))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def line_edit(placeholder: str = "", *, text: str = "", parent: QWidget | None = None) -> QLineEdit:
    edit = QLineEdit(parent)
    edit.setPlaceholderText(placeholder)
    edit.setText(text)
    edit.setClearButtonEnabled(True)
    return edit


def search_edit(placeholder: str = "搜索…", parent: QWidget | None = None) -> QLineEdit:
    edit = QLineEdit(parent)
    edit.setPlaceholderText(placeholder)
    edit.addAction(icon("search", 15, COLORS["muted_2"]), QLineEdit.ActionPosition.LeadingPosition)
    edit.setClearButtonEnabled(True)
    return edit


class HLine(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Divider")
        self.setFixedHeight(1)


class Card(QFrame):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None, *, soft: bool = False, padding: int = 16):
        super().__init__(parent)
        self.setObjectName("SoftCard" if soft else "Card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(padding, padding, padding, padding)
        self._layout.setSpacing(10)
        self._clickable = False

    @property
    def body(self) -> QVBoxLayout:
        return self._layout

    def set_clickable(self, enabled: bool = True) -> None:
        self._clickable = enabled
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[override]
        if self._clickable and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class StatCard(Card):
    def __init__(
        self,
        icon_name: str,
        value: str,
        caption: str,
        *,
        tone: str = "accent",
        parent: QWidget | None = None,
    ):
        super().__init__(parent, padding=14)
        self.setMinimumHeight(92)
        row = QHBoxLayout()
        row.setSpacing(12)
        mark = QLabel()
        mark.setFixedSize(36, 36)
        mark.setPixmap(pixmap(icon_name, 18, tone_color(tone)))
        mark.setStyleSheet(
            f"background: {tone_bg(tone)}; border: 1px solid {tone_bg(tone)}; border-radius: 10px;"
        )
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.caption_label = QLabel(caption)
        self.caption_label.setObjectName("Muted")
        text_col.addWidget(self.value_label)
        text_col.addWidget(self.caption_label)
        row.addWidget(mark)
        row.addLayout(text_col, 1)
        self.body.addLayout(row)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)


class Switch(QAbstractButton):
    """A small animated toggle matching the launcher palette."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(40, 22)
        self._offset = 3.0
        self._anim = None

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return QSize(40, 22)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRect(1, 1, self.width() - 2, self.height() - 2)
        if self.isChecked():
            gradient = QLinearGradient(0, 0, self.width(), 0)
            gradient.setColorAt(0, QColor("#3fbcd8"))
            gradient.setColorAt(1, QColor("#67e0f5"))
            painter.setBrush(QBrush(gradient))
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            painter.setBrush(QColor("#172738"))
            painter.setPen(QPen(QColor("#294159"), 1))
        painter.drawRoundedRect(track, 10, 10)
        x = self.width() - 19 if self.isChecked() else 3
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#f4fdff") if self.isChecked() else QColor("#91a6b8"))
        painter.drawEllipse(QRect(x, 3, 16, 16))
        painter.end()


class ScrollPage(QWidget):
    """A page with a vertical scroll area and a stretch-terminated body."""

    def __init__(self, parent: QWidget | None = None, *, margins: tuple[int, int, int, int] = (30, 24, 30, 28)):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("ContentBody")
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(16)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll)
        self.body.addStretch(1)

    def add(self, widget: QWidget, stretch: int = 0) -> None:
        self.body.insertWidget(self.body.count() - 1, widget, stretch)

    def add_layout(self, layout: QLayout, stretch: int = 0) -> None:
        self.body.insertLayout(self.body.count() - 1, layout, stretch)

    def clear(self) -> None:
        while self.body.count() > 1:
            item = self.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                clear_layout(item.layout())


class FlowLayout(QLayout):
    """Wrap cards into as many columns as the viewport allows."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 14, v_spacing: int = 14):
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h = h_spacing
        self._v = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:  # type: ignore[override]
        self._items.append(item)

    def count(self) -> int:  # type: ignore[override]
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:  # type: ignore[override]
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # type: ignore[override]
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # type: ignore[override]
        return True

    def heightForWidth(self, width: int) -> int:  # type: ignore[override]
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # type: ignore[override]
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # type: ignore[override]
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # type: ignore[override]
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            widget = item.widget()
            if widget is None:
                continue
            hint = widget.sizeHint().expandedTo(widget.minimumSize()).boundedTo(widget.maximumSize())
            width = hint.width() if hint.width() > 0 else 240
            height = hint.height() if hint.height() > 0 else 200
            if x + width > effective.right() + 1 and line_height > 0:
                x = effective.x()
                y += line_height + self._v
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), QSize(width, height)))
            x += width + self._h
            line_height = max(line_height, height)
        return y + line_height - rect.y() + margins.bottom()


# --------------------------------------------------------------------- images
def rounded_pixmap(source: Path | str | None, width: int, height: int, radius: int = 10) -> QPixmap:
    result = QPixmap(width, height)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(0, 0, width, height, radius, radius)
    painter.setClipPath(path)
    if source:
        pix = QPixmap(str(source))
        if not pix.isNull():
            scaled = pix.scaled(
                width,
                height,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (scaled.width() - width) // 2
            y = (scaled.height() - height) // 2
            painter.drawPixmap(0, 0, scaled.copy(x, y, width, height))
    if source is None or QPixmap(str(source)).isNull():
        gradient = QLinearGradient(0, 0, width, height)
        gradient.setColorAt(0, QColor("#0e2433"))
        gradient.setColorAt(0.6, QColor("#112233"))
        gradient.setColorAt(1, QColor("#16202f"))
        painter.fillRect(0, 0, width, height, gradient)
        painter.setPen(QPen(QColor(88, 215, 242, 40), 1))
        for i in range(0, width, 28):
            painter.drawLine(i, 0, i, height)
        for j in range(0, height, 28):
            painter.drawLine(0, j, width, j)
        painter.setPen(QColor("#4b7186"))
        font = QFont("Segoe UI", max(10, height // 5))
        painter.setFont(font)
        painter.drawText(
            QRect(0, 0, width, height),
            Qt.AlignmentFlag.AlignCenter,
            "STELLARIS" if width >= 125 else "✦",
        )
    painter.setClipping(False)
    painter.end()
    return result


def image_label(source: Path | str | None, width: int, height: int, radius: int = 10) -> QLabel:
    label = QLabel()
    label.setFixedSize(width, height)
    label.setPixmap(rounded_pixmap(source, width, height, radius))
    return label


def elide(text: str, font: QFont, width: int) -> str:
    return QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, width)


# --------------------------------------------------------------------- layout
def add_heading(layout: QVBoxLayout, title: str, subtitle: str = "") -> None:
    row = QVBoxLayout()
    row.setSpacing(3)
    label = QLabel(title)
    label.setObjectName("PageTitle")
    row.addWidget(label)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        row.addWidget(sub)
    layout.addLayout(row)


def page_header(title: str, subtitle: str, actions: Iterable[QWidget] = ()) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    text_col = QVBoxLayout()
    text_col.setSpacing(4)
    title_label = QLabel(title)
    title_label.setObjectName("PageTitle")
    subtitle_label = QLabel(subtitle)
    subtitle_label.setObjectName("PageSubtitle")
    subtitle_label.setWordWrap(True)
    text_col.addWidget(title_label)
    text_col.addWidget(subtitle_label)
    row.addLayout(text_col, 1)
    for widget in actions:
        row.addWidget(widget, 0, Qt.AlignmentFlag.AlignBottom)
    return row


class EmptyState(QWidget):
    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str,
        action: QWidget | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 46, 20, 46)
        layout.setSpacing(10)
        layout.addStretch(1)
        mark = QLabel()
        mark.setPixmap(pixmap(icon_name, 34, COLORS["muted_2"]))
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(mark)
        title_label = QLabel(title)
        title_label.setObjectName("SectionTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)
        description_label = QLabel(description)
        description_label.setObjectName("Muted")
        description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        description_label.setWordWrap(True)
        layout.addWidget(description_label)
        if action:
            layout.addSpacing(6)
            layout.addWidget(action, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)


class Toast(QFrame):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setStyleSheet(
            "QFrame#Toast { background: #0f2230; border: 1px solid #2a566b; border-radius: 10px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 9, 16, 9)
        layout.setSpacing(8)
        self.icon_label = QLabel()
        layout.addWidget(self.icon_label)
        self.text_label = QLabel()
        self.text_label.setStyleSheet("color: #dff6ff; font-size: 12px;")
        layout.addWidget(self.text_label)
        self.hide()
        self._timer = None

    def show_message(self, message: str, tone: str = "accent", duration: int = 3200) -> None:
        self.text_label.setText(message)
        self.icon_label.setPixmap(pixmap("info" if tone != "red" else "warning", 15, tone_color(tone)))
        self.adjustSize()
        if self.parentWidget():
            parent_rect = self.parentWidget().rect()
            self.move(
                (parent_rect.width() - self.width()) // 2,
                parent_rect.height() - self.height() - 24,
            )
        self.show()
        self.raise_()
        if self._timer is not None:
            self._timer.stop()
        from PySide6.QtCore import QTimer

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._timer.start(duration)

    def parent_resized(self) -> None:
        if self.isVisible() and self.parentWidget():
            parent_rect = self.parentWidget().rect()
            self.move(
                (parent_rect.width() - self.width()) // 2,
                parent_rect.height() - self.height() - 24,
            )
