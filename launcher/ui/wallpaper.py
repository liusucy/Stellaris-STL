"""Local wallpapers. All presets are drawn in Qt, with no network dependencies."""
from __future__ import annotations

import hashlib
import math
import random
import re
from functools import lru_cache

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImageReader, QLinearGradient, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QSlider, QWidget
from ..paths import app_home
from ..storage import linked
from .widgets import Card, ghost_button, make_label

PRESETS = {
    "orbit": ("苍蓝轨道", "#051023", "#177dac", "#77f6ff", "#466bde"),
    "veil": ("紫罗兰星云", "#120a26", "#6549dc", "#ffbaef", "#bb407d"),
    "dawn": ("琥珀日出", "#160d1b", "#c65a3d", "#ffe3a3", "#4e67ba"),
}
LIMIT = 24 * 1024 * 1024


def tint(color, alpha):
    c = QColor(color)
    c.setAlpha(int(alpha))
    return c


@lru_cache(maxsize=3)
def preset(name):
    _, dark, mid, light, edge = PRESETS[name]
    rng = random.Random(name)
    img = QPixmap(1920, 1080)
    img.fill(QColor(dark))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)

    def glow(x, y, radius, color, alpha):
        g = QRadialGradient(x, y, radius)
        g.setColorAt(0, tint(color, alpha))
        g.setColorAt(1, tint(color, 0))
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), radius, radius)

    glow(440, 860, 1050, edge, 138)
    glow(1520, 220, 1080, mid, 200)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    for i in range(700):
        x = rng.uniform(-180, 2100)
        y = 950 - x * .45 + math.sin(x / 270) * 95 + rng.gauss(0, 110)
        glow(x, y, rng.uniform(40, 235), rng.choice([edge, mid, light]), rng.randint(2, 14))
    for i in range(3200):
        x, y = rng.uniform(0, 1920), rng.uniform(0, 1080)
        r = rng.random() ** 5 * 1.35 + .35
        p.setBrush(tint(rng.choice([light, "#ffffff", "#a8d5ff"]), rng.randint(60, 220)))
        p.drawEllipse(QPointF(x, y), r, r)
        if i % 108 == 0:
            glow(x, y, 10, light, 95)
            p.fillRect(QRectF(x - 6, y - .45, 12, .9), tint(light, 155))
            p.fillRect(QRectF(x - .45, y - 6, .9, 12), tint(light, 155))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    x, y, radius = {"orbit": (1550, 445, 322), "veil": (490, 380, 202),
                    "dawn": (1110, 1810, 1350)}[name]
    glow(x, y, radius * 1.25, light, 210)
    p.save()
    p.translate(x, y)
    p.rotate(-19 if name != "dawn" else 7)
    if name != "dawn":
        for i in range(6):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tint(light, 100 - i * 12), 1.25))
            a, b = radius * (1.42 + .11 * i), radius * (.36 + .04 * i)
            p.drawEllipse(QPointF(), a, b)
    g = QRadialGradient(0, 0, radius)
    g.setColorAt(0, QColor(dark))
    g.setColorAt(.8, QColor(dark))
    g.setColorAt(.975, QColor(mid))
    g.setColorAt(1, QColor(light))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(), radius, radius)
    shade = QLinearGradient(0, -radius, 0, radius)
    shade.setColorAt(0, tint(dark, 0))
    shade.setColorAt(.58, tint(dark, 235))
    shade.setColorAt(1, tint(dark, 255))
    p.setBrush(shade)
    p.drawEllipse(QPointF(), radius, radius)
    glow(0, -radius, 110, light, 220)
    if name == "orbit":
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i in range(6):
            a, b = radius * (1.42 + .11 * i), radius * (.36 + .04 * i)
            p.setPen(QPen(tint(light, 115 - 13 * i), 2))
            p.drawArc(QRectF(-a, -b, a * 2, b * 2), 180 * 16, 180 * 16)
    p.restore()
    p.end()
    return img


def decode(data):
    if not data or len(data) > LIMIT:
        raise ValueError("图片为空或超过 24 MB。")
    buf = QBuffer()
    buf.setData(QByteArray(data))
    buf.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buf)
    reader.setAutoTransform(True)
    kind = bytes(reader.format())
    size = reader.size()
    if kind not in (b"png", b"jpeg", b"webp") or (reader.supportsAnimation() and reader.imageCount() != 1):
        raise ValueError("请选择静态 PNG、JPG 或 WebP 图片。")
    if size.isEmpty() or size.width() * size.height() > 40_000_000:
        raise ValueError("图片尺寸无效或超过 4000 万像素。")
    if max(size.width(), size.height()) > 2880:
        reader.setScaledSize(size.scaled(QSize(2880, 2880), Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError("读取图片失败，请更换图片。")
    return QPixmap.fromImage(image), kind.decode()


def read_image(path):
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    image, kind = decode(data)
    return data, image, hashlib.sha256(data).hexdigest() + "." + kind


def stored(name):
    root = app_home() / "wallpapers"
    if not re.fullmatch(r"[a-f0-9]{64}\.(jpeg|png|webp)", name) or linked(root) or linked(root / name):
        return QPixmap()
    try:
        _, image, actual = read_image(root / name)
        return image if actual == name else QPixmap()
    except (OSError, ValueError):
        return QPixmap()


class Backdrop(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = QPixmap()
        self.brightness = 70
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def display(self, image, brightness):
        self.image = image
        self.brightness = max(15, min(100, brightness))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#060b13"))
        if not self.image.isNull():
            w, h = self.image.width(), self.image.height()
            ratio = min(w / max(self.width(), 1), h / max(self.height(), 1))
            cw, ch = self.width() * ratio, self.height() * ratio
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(QRectF(self.rect()), self.image, QRectF((w-cw)/2, (h-ch)/2, cw, ch))
            p.fillRect(self.rect(), tint("#040a14", (100-self.brightness) * 2.55))
        p.end()


class WallpaperPanel(Card):
    def __init__(self, app):
        super().__init__(padding=16)
        self.app = app
        settings = app.settings
        self.filename = settings.wallpaper_file
        self.custom = stored(self.filename)
        self.pending = None
        head = QHBoxLayout()
        head.addWidget(make_label("启动器背景", name="SectionTitle"), 1)
        reset = ghost_button("恢复默认")
        reset.clicked.connect(self.reset)
        head.addWidget(reset)
        self.body.addLayout(head)
        self.preview = Backdrop()
        self.preview.setFixedHeight(104)
        self.body.addWidget(self.preview)
        row = QHBoxLayout()
        self.choices = QComboBox()
        self.choices.addItem("经典深色", "classic")
        for name, colors in PRESETS.items():
            self.choices.addItem(colors[0], name)
        self.choices.addItem("我的图片", "custom")
        self.choices.setCurrentIndex(max(0, self.choices.findData(settings.wallpaper)))
        row.addWidget(self.choices, 1)
        upload = ghost_button("导入图片", "folder")
        upload.clicked.connect(self.browse)
        row.addWidget(upload)
        self.body.addLayout(row)
        levels = QHBoxLayout()
        self.level = QSlider(Qt.Orientation.Horizontal)
        self.level.setRange(15, 100)
        self.level.setValue(settings.wallpaper_brightness)
        self.value = make_label("", name="FieldCaption")
        levels.addWidget(self.value)
        levels.addWidget(self.level, 1)
        self.body.addLayout(levels)
        self.hint = make_label("", name="Hint", wrap=True)
        self.body.addWidget(self.hint)
        self.choices.currentIndexChanged.connect(self.refresh)
        self.level.valueChanged.connect(self.refresh)
        self.refresh()

    def reset(self):
        self.choices.setCurrentIndex(0)
        self.level.setValue(70)

    def browse(self):
        from pathlib import Path
        file, _ = QFileDialog.getOpenFileName(self, "选择启动器背景", "",
                                              "图片 (*.png *.jpg *.jpeg *.webp)")
        if file:
            try:
                self.load_image(Path(file))
            except (OSError, ValueError) as exc:
                self.app.toast(str(exc), "red")

    def load_image(self, path):
        self.pending, self.custom, self.filename = read_image(path)
        self.choices.setCurrentIndex(self.choices.findData("custom"))
        self.refresh()

    def refresh(self):
        name = self.choices.currentData()
        image = preset(name) if name in PRESETS else self.custom if name == "custom" else QPixmap()
        level = self.level.value()
        self.value.setText(f"亮度 {level}%")
        self.level.setEnabled(not image.isNull())
        self.preview.display(image, level)
        self.app.backdrop.display(image, level)
        self.hint.setText("请重新导入图片，或选择预设。" if name == "custom" and image.isNull()
                          else "实时预览 · 保存设置后生效。图片仅保存在本机。")

    def prepare(self, settings):
        settings.wallpaper = self.choices.currentData()
        settings.wallpaper_brightness = self.level.value()
        if settings.wallpaper == "custom" and self.custom.isNull():
            raise ValueError("请先导入背景图或选择预设。")
        if self.pending is not None and settings.wallpaper == "custom":
            root = app_home() / "wallpapers"
            if linked(root):
                raise ValueError("背景目录不能使用链接。")
            root.mkdir(exist_ok=True)
            dst = root / self.filename
            if not dst.exists():
                with dst.open("xb") as f:
                    f.write(self.pending)
            if stored(self.filename).isNull():
                raise ValueError("保存背景图片后校验失败。")
            self.pending = None
        settings.wallpaper_file = self.filename if self.pending is None else self.app.settings.wallpaper_file
