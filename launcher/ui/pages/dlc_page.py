"""DLC management page."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from ...dlc import CATEGORY_FILTERS, DLC, summary
from ...services.translate import LANGUAGES
from ..dialogs import DlcDetailDialog
from ..theme import COLORS
from ..widgets import (
    Badge,
    Card,
    EmptyState,
    FlowLayout,
    ScrollPage,
    Switch,
    clear_layout,
    elide,
    ghost_button,
    icon_button,
    image_label,
    make_label,
    search_edit,
)


def category_tone(dlc: DLC) -> str:
    if dlc.category == "expansion":
        return "gold"
    if dlc.category == "story_pack":
        return "accent"
    if dlc.category == "species_pack":
        return "indigo"
    return "muted"


class DlcCard(Card):
    def __init__(self, page: "DlcPage", dlc: DLC):
        super().__init__(padding=10)
        self.page = page
        self.dlc = dlc
        self.setFixedSize(214, 202)
        self.set_clickable(True)
        self.body.setSpacing(4)
        self.clicked.connect(lambda: self.page.open_detail(self.dlc))

        self.body.addWidget(image_label(dlc.thumbnail, 194, 88, 8))

        title = QLabel(dlc.localized_name(page.translation_target))
        title.setObjectName("CardTitle")
        title.setStyleSheet("font-size: 13px;")
        title.setWordWrap(True)
        title.setFixedHeight(34)
        title.setToolTip(dlc.localized_name(page.translation_target))
        self.body.addWidget(title)

        english = QLabel(elide(dlc.name_en, self.font(), 188))
        if dlc.name_en == title.text():
            english.setText(f"AppID {dlc.steam_id}" if dlc.steam_id else "")
        english.setObjectName("Tiny")
        english.setToolTip(dlc.name_en)
        self.body.addWidget(english)

        bottom = QHBoxLayout()
        bottom.setSpacing(4)
        bottom.addWidget(Badge(dlc.category_label, category_tone(dlc)))
        if dlc.has_translation(page.translation_target):
            bottom.addWidget(Badge("译", "indigo"))
        bottom.addStretch(1)
        self.switch = Switch()
        self.switch.setChecked(dlc.enabled)
        self.switch.setToolTip("启用 / 停用该 DLC")
        self.switch.toggled.connect(lambda checked: self.page.toggle(self.dlc, checked, self.switch))
        bottom.addWidget(self.switch)
        info = icon_button("info", "查看详情", size=13, color=COLORS["muted_2"], button_size=24)
        info.clicked.connect(lambda: self.page.open_detail(self.dlc))
        bottom.addWidget(info)
        self.body.addLayout(bottom)


class DlcPage(ScrollPage):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent, margins=(30, 20, 30, 24))
        self.app = app
        self.category = "全部"
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(160)
        self._timer.timeout.connect(self.refresh)

        self.translate_button = ghost_button("翻译名称", "translate")
        self.translate_button.clicked.connect(self.translate_names)
        self.enable_all = ghost_button("全部启用", "check")
        self.enable_all.clicked.connect(lambda: self.set_all(True))
        self.disable_all = ghost_button("全部停用", "close")
        self.disable_all.clicked.connect(lambda: self.set_all(False))
        header = QHBoxLayout()
        self.summary_label = make_label("", name="Muted")
        header.addWidget(self.summary_label, 1)
        for button in (self.translate_button, self.enable_all, self.disable_all):
            header.addWidget(button)
        self.add_layout(header)

        toolbar = Card(soft=True, padding=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.search = search_edit("搜索名称、英文名或 AppID")
        self.search.setMinimumWidth(180)
        self.search.setToolTip("搜索 DLC (Ctrl+F)")
        self.search.textChanged.connect(self._query_changed)
        row.addWidget(self.search, 1)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for index, name in enumerate(CATEGORY_FILTERS):
            chip = QPushButton(name)
            chip.setObjectName("Chip")
            chip.setCheckable(True)
            chip.setChecked(index == 0)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, value=name: self._set_category(value))
            self._group.addButton(chip, index)
            row.addWidget(chip)
        self.disabled_only = QCheckBox("仅未启用")
        self.disabled_only.toggled.connect(lambda _: self.refresh())
        row.addWidget(self.disabled_only)
        toolbar.body.addLayout(row)
        self.add(toolbar)

        self.grid_host = QWidget()
        self.grid_host.setObjectName("GridHost")
        self.grid_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.grid = FlowLayout(self.grid_host, 0, 14, 14)
        self.grid_host.setLayout(self.grid)
        self.add(self.grid_host)

        self.empty = EmptyState(
            "dlc",
            "没有匹配的 DLC",
            "尝试更换搜索词或分类筛选。内容目录会随游戏版本自动刷新。",
        )
        self.empty.hide()
        self.add(self.empty)
        self.refresh()

    @property
    def translation_target(self) -> str:
        return self.app.settings.translate_target

    # ------------------------------------------------------------------ filter
    def _query_changed(self) -> None:
        self.enable_all.setEnabled(False)
        self.disable_all.setEnabled(False)
        self._timer.start()

    def _set_category(self, value: str) -> None:
        self.category = value
        self.refresh()

    def _matches(self, dlc: DLC, query: str) -> bool:
        if self.category != "全部" and dlc.category_group != self.category:
            return False
        if self.disabled_only.isChecked() and dlc.enabled:
            return False
        if not query:
            return True
        haystack = (
            f"{dlc.name} {dlc.name_en} {dlc.translated_name} "
            f"{dlc.steam_id} {dlc.key}"
        ).casefold()
        return query in haystack

    def refresh(self) -> None:
        self._timer.stop()
        query = self.search.text().strip().casefold()
        items = [dlc for dlc in self.app.dlcs if self._matches(dlc, query)]
        rank = {"资料片": 0, "故事包": 1, "物种包": 2, "其他": 3}
        items.sort(key=lambda d: (rank.get(d.category_group, 4), d.sort_key))
        clear_layout(self.grid)
        for dlc in items:
            self.grid.addWidget(DlcCard(self, dlc))
        self.grid_host.setVisible(bool(items))
        self.empty.setVisible(not items)
        info = summary(self.app.dlcs)
        self.summary_label.setText(
            f"显示 {len(items)} / {info['total']} 项  ·  {info['enabled']} 项已启用  ·  {info['major']} 个资料片"
        )
        self._visible = items
        filtered = bool(query or self.disabled_only.isChecked() or self.category != "全部")
        for button, enable in ((self.enable_all, True), (self.disable_all, False)):
            count = sum(1 for d in items if d.dlc_rel_path and d.enabled != enable)
            action = "启用" if enable else "停用"
            button.setText((action + "筛选项" if filtered else "全部" + action) + f" ({count})")
            button.setEnabled(count > 0)
        self.grid_host.updateGeometry()

    # ------------------------------------------------------------------ actions
    def toggle(self, dlc: DLC, enabled: bool, switch=None) -> None:
        try:
            self.app.set_dlc_enabled(dlc, enabled)
        except Exception as exc:  # noqa: BLE001
            self.app.toast(str(exc), "red")
            if switch is not None:
                switch.blockSignals(True)
                switch.setChecked(dlc.enabled)
                switch.blockSignals(False)
            return
        self.refresh()
        self.app.toast(f"{dlc.name} 已{'启用' if enabled else '停用'}")

    def set_all(self, enabled: bool) -> None:
        if self._timer.isActive() or not self._visible:
            return
        try:
            changed = self.app.set_all_dlcs(enabled, self._visible)
        except Exception as exc:  # noqa: BLE001
            self.app.toast(str(exc), "red")
            return
        self.refresh()
        self.app.toast(
            f"已{'启用' if enabled else '停用'}{changed} 个 DLC" if changed else "没有需要变更的 DLC"
        )

    def translate_names(self) -> None:
        """Translate DLC titles into the configured target language."""
        if not self.app.settings.translate_enabled:
            self.app.toast("翻译已在设置中关闭", "gold")
            return
        target = self.translation_target
        pending = [
            dlc
            for dlc in self.app.dlcs
            if not (dlc.translated_name and dlc.translation_lang == target)
            and self.app.translator.needs_translation(dlc.name, target)
        ]
        if not pending:
            self.app.toast(f"名称已是{LANGUAGES.get(target, target)}或已翻译")
            return
        if len(pending) > 60:
            pending = pending[:60]
        self.translate_button.setEnabled(False)

        def work():
            values = {str(index): dlc.name for index, dlc in enumerate(pending)}
            return self.app.translator.translate_fields(values, target=target)

        def done(results):
            changed = self._apply_names(pending, results, target)
            self.translate_button.setEnabled(True)
            self.refresh()
            self.app.toast(f"已翻译 {changed} 个 DLC 名称")

        def failed(message: str):
            self.translate_button.setEnabled(True)
            self.app.toast(f"翻译失败：{message}", "red")

        self.app.run_task(work, done, failed, f"正在翻译 {len(pending)} 个 DLC 名称…")

    def _apply_names(self, items: list[DLC], results, target: str) -> int:
        changed = 0
        for index, dlc in enumerate(items):
            result = results.get(str(index))
            if result and result.ok and not result.skipped and result.text:
                dlc.translated_name = result.text
                dlc.translation_lang = target
                self.app.remember_translation("dlc", dlc.key, target, name=result.text)
                changed += 1
        return changed

    def open_detail(self, dlc: DLC) -> None:
        target = self.translation_target
        fields: dict[str, str] = {}
        if self.app.settings.translate_enabled and self.app.settings.translate_auto_detail:
            if self._needs_field(dlc.name, target, dlc.translated_name, dlc.translation_lang):
                fields["name"] = dlc.name
            if self._needs_field(
                dlc.description, target, dlc.translated_description, dlc.translation_lang
            ):
                fields["description"] = dlc.description
            detail_text = dlc.details or dlc.description
            if self._needs_field(
                detail_text, target, dlc.translated_details, dlc.translation_lang
            ):
                fields["details"] = detail_text[:2200]
        if not fields:
            self._show_detail(dlc)
            return

        def work():
            return self.app.translator.translate_fields(fields, target=target)

        def done(results):
            self._apply_detail(dlc, results, target)
            self._show_detail(dlc)

        def failed(message: str):
            self.app.toast(f"翻译失败，显示原文：{message}", "red")
            self._show_detail(dlc)

        self.app.toast("正在翻译 DLC 详情…")
        self.app.run_task(work, done, failed, "正在翻译 DLC 详情…")

    def _needs_field(self, value: str, target: str, translated: str, lang: str) -> bool:
        if not value or not value.strip():
            return False
        if translated and lang == target:
            return False
        return self.app.translator.needs_translation(value, target)

    def _apply_detail(self, dlc: DLC, results, target: str) -> None:
        changed = False
        for field, attr in (
            ("name", "translated_name"),
            ("description", "translated_description"),
            ("details", "translated_details"),
        ):
            result = results.get(field)
            if result and result.ok and not result.skipped and result.text:
                setattr(dlc, attr, result.text)
                changed = True
        if changed:
            dlc.translation_lang = target
            self.app.remember_translation(
                "dlc",
                dlc.key,
                target,
                name=dlc.translated_name,
                description=dlc.translated_description,
                details=dlc.translated_details,
            )

    def _show_detail(self, dlc: DLC) -> None:
        dialog = DlcDetailDialog(
            self.window(),
            dlc,
            target=self.translation_target,
            on_toggle=lambda enabled: self.app.set_dlc_enabled(dlc, enabled),
            open_url=self.app.open_url,
        )
        dialog.finished.connect(self._after_detail)
        dialog.exec()

    def _after_detail(self) -> None:
        self.refresh()
