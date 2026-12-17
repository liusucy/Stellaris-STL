"""MOD management: installed list, GitHub browser and Steam Workshop search."""

from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...mods import Mod, needs_review, version_status
from ...services.github import Repo
from ...services.translate import LANGUAGES
from ...services.steam import WorkshopItem
from ..dialogs import ModDetailDialog, RepoDialog
from ..icons import pixmap
from ..theme import COLORS
from ..widgets import (
    Badge,
    Card,
    EmptyState,
    IconChip,
    Switch,
    clear_layout,
    danger_button,
    elide,
    ghost_button,
    icon_button,
    image_label,
    make_label,
    primary_button,
    search_edit,
)


def source_tone(mod: Mod) -> str:
    return {"workshop": "accent", "github": "indigo", "local": "muted"}.get(mod.source, "muted")


class ModRow(Card):
    def __init__(self, page: "ModsPage", mod: Mod):
        super().__init__(padding=12)
        self.page = page
        self.mod = mod
        self.setFixedHeight(76)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.checkbox = QCheckBox()
        self.checkbox.setFixedWidth(18)
        self.checkbox.setChecked(mod.mod_rel in page.selected)
        self.checkbox.toggled.connect(lambda checked: page.select(mod, checked))
        row.addWidget(self.checkbox)
        row.addWidget(image_label(mod.picture, 48, 48, 8))

        text = QVBoxLayout()
        text.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        display_name = mod.localized_name(page.translation_target)
        name = QLabel(elide(display_name, self.font(), 330))
        name.setObjectName("CardTitle")
        name.setToolTip(display_name)
        name.setMinimumWidth(72)
        name.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        title_row.addWidget(name)
        title_row.addWidget(Badge(mod.source_label, source_tone(mod)))
        if mod.has_translation(page.translation_target):
            title_row.addWidget(Badge("译", "indigo"))
        label, tone = version_status(mod.supported_version, page.app.game) if page.app.game else ("未检测版本", "muted")
        if not mod.broken:
            title_row.addWidget(Badge(label, tone))
        if mod.broken:
            title_row.addWidget(Badge("损坏", "red"))
        title_row.addStretch(1)
        text.addLayout(title_row)
        meta_parts = ["创意工坊" if mod.source == "workshop" else mod.mod_rel]
        if mod.remote_id and mod.remote_id != mod.dir_name:
            meta_parts.append(f"ID {mod.remote_id}")
        if mod.author:
            meta_parts.append(mod.author)
        meta = QLabel("  ·  ".join(meta_parts))
        meta.setObjectName("Tiny")
        meta.setToolTip(meta.text())
        meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text.addWidget(meta)
        row.addLayout(text, 1)

        switch = Switch()
        switch.setChecked(mod.enabled)
        switch.setEnabled(not mod.broken or mod.enabled)
        switch.setToolTip(mod.reason if not switch.isEnabled() else ("停用" if mod.enabled else "启用"))
        switch.setAccessibleName(mod.name)
        switch.toggled.connect(lambda checked: page.toggle(mod, checked, switch))
        row.addWidget(switch)
        info = icon_button("info", "详情", size=13, color=COLORS["muted_2"], button_size=28)
        info.clicked.connect(lambda: page.open_detail(mod))
        row.addWidget(info)
        if mod.deletable:
            remove = icon_button("trash", "删除", size=13, color=COLORS["red"], button_size=28)
            remove.clicked.connect(lambda: page.delete_one(mod))
            row.addWidget(remove)
        self.body.addLayout(row)


class RepoResultCard(Card):
    def __init__(self, page: "ModsPage", repo: Repo):
        super().__init__(padding=14)
        self.page = page
        self.repo = repo
        row = QHBoxLayout()
        row.setSpacing(12)
        avatar = QLabel()
        avatar.setFixedSize(42, 42)
        avatar.setPixmap(pixmap("github", 20, COLORS["text_soft"]))
        avatar.setStyleSheet("background: #101d2b; border: 1px solid #1d3348; border-radius: 10px;")
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        name = QLabel(repo.full_name)
        name.setObjectName("CardTitle")
        text.addWidget(name)
        desc = QLabel(repo.description or "暂无描述")
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        desc.setMaximumHeight(32)
        text.addWidget(desc)
        meta = QHBoxLayout()
        meta.setSpacing(6)
        meta.addWidget(IconChip("star", f"{repo.stars:,}", "gold"))
        meta.addWidget(IconChip("clock", (repo.updated_at or "—")[:10], "muted"))
        if repo.language:
            meta.addWidget(IconChip("package", repo.language, "muted"))
        if repo.archived:
            meta.addWidget(Badge("已归档", "red"))
        meta.addStretch(1)
        text.addLayout(meta)
        row.addLayout(text, 1)

        actions = QVBoxLayout()
        actions.setSpacing(6)
        install = primary_button("安装", "download")
        install.setFixedWidth(82)
        install.clicked.connect(lambda: page.install_repo(repo))
        actions.addWidget(install)
        detail = ghost_button("详情", "external")
        detail.setFixedWidth(82)
        detail.clicked.connect(lambda: page.open_repo(repo))
        actions.addWidget(detail)
        row.addLayout(actions)
        self.body.addLayout(row)


class WorkshopResultCard(Card):
    def __init__(self, page: "ModsPage", item: WorkshopItem):
        super().__init__(padding=14)
        self.item = item
        row = QHBoxLayout()
        row.setSpacing(12)
        mark = QLabel()
        mark.setFixedSize(42, 42)
        mark.setPixmap(pixmap("steam", 21, COLORS["accent"]))
        mark.setStyleSheet("background: rgba(88,215,242,0.08); border: 1px solid #1b3c4a; border-radius: 10px;")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        name = QLabel(item.title)
        name.setObjectName("CardTitle")
        name.setWordWrap(True)
        text.addWidget(name)
        desc = QLabel(item.description or "暂无简介")
        desc.setObjectName("Muted")
        desc.setWordWrap(True)
        desc.setMaximumHeight(32)
        text.addWidget(desc)
        meta = QHBoxLayout()
        meta.setSpacing(6)
        meta.addWidget(IconChip("star", f"{item.subscriptions:,} 订阅", "gold"))
        meta.addWidget(IconChip("database", item.size_text, "muted"))
        if item.updated_text:
            meta.addWidget(IconChip("clock", item.updated_text, "muted"))
        meta.addStretch(1)
        text.addLayout(meta)
        row.addLayout(text, 1)
        open_button = ghost_button("在 Steam 打开", "external")
        open_button.clicked.connect(lambda: page.app.open_url(item.url))
        row.addWidget(open_button, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)


class ModsPage(QWidget):
    def __init__(self, app, parent: QWidget | None = None):
        super().__init__(parent)
        self.app = app
        self.selected: set[str] = set()
        self._visible: list[Mod] = []
        self._last_profile = None
        self._rows: list[ModRow] = []
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(140)
        self._search_timer.timeout.connect(self.refresh_installed)
        self.github_results: list[Repo] = []
        self.workshop_results: list[WorkshopItem] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 20, 30, 24)
        outer.setSpacing(12)
        zip_button = ghost_button("安装 ZIP", "download")
        zip_button.clicked.connect(self.app.install_zip_dialog)
        url_button = ghost_button("从链接安装", "link")
        url_button.clicked.connect(self.app.import_url_dialog)
        self.translate_button = ghost_button("翻译 MOD", "translate")
        self.translate_button.clicked.connect(self.translate_installed)
        tab_row = QHBoxLayout()
        tab_row.setSpacing(6)
        self._tab_group = QButtonGroup(self)
        self._tab_group.setExclusive(True)
        for index, text in enumerate(("已安装", "在线浏览", "创意工坊")):
            button = QPushButton(text)
            button.setObjectName("TabButton")
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: self.stack.setCurrentIndex(i))
            self._tab_group.addButton(button, index)
            tab_row.addWidget(button)
        tab_row.addStretch(1)
        for button in (zip_button, url_button, self.translate_button):
            tab_row.addWidget(button)
        outer.addLayout(tab_row)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_installed_tab())
        self.stack.addWidget(self._build_online_tab())
        self.stack.addWidget(self._build_workshop_tab())
        self.refresh()

    @property
    def translation_target(self) -> str:
        return self.app.settings.translate_target

    def translate_installed(self) -> None:
        """Translate installed MOD titles and short descriptions."""
        if not self.app.settings.translate_enabled:
            self.app.toast("翻译已在设置中关闭", "gold")
            return
        target = self.translation_target
        pending: list[Mod] = []
        for mod in self.app.mods:
            name_missing = not (mod.translated_name and mod.translation_lang == target)
            desc_missing = not (mod.translated_description and mod.translation_lang == target)
            if (name_missing and self.app.translator.needs_translation(mod.name, target)) or (
                desc_missing
                and mod.description
                and self.app.translator.needs_translation(mod.description[:900], target)
            ):
                pending.append(mod)
        pending = pending[:30]
        if not pending:
            self.app.toast(f"MOD 已是{LANGUAGES.get(target, target)}或已翻译")
            return
        self.translate_button.setEnabled(False)

        def work():
            values: dict[str, str] = {}
            for index, mod in enumerate(pending):
                if not (mod.translated_name and mod.translation_lang == target):
                    values[f"{index}:name"] = mod.name
                if (
                    mod.description
                    and not (mod.translated_description and mod.translation_lang == target)
                ):
                    values[f"{index}:desc"] = mod.description[:900]
            return self.app.translator.translate_fields(values, target=target)

        def done(results):
            changed = self._apply_translation(pending, results, target)
            self.translate_button.setEnabled(True)
            self.refresh_installed()
            self.app.toast(f"已翻译 {changed} 个 MOD")

        def failed(message: str):
            self.translate_button.setEnabled(True)
            self.app.toast(f"翻译失败：{message}", "red")

        self.app.run_task(work, done, failed, f"正在翻译 {len(pending)} 个 MOD…")

    def _apply_translation(self, items: list[Mod], results, target: str) -> int:
        changed = 0
        for index, mod in enumerate(items):
            item_changed = False
            name = results.get(f"{index}:name")
            if name and name.ok and not name.skipped and name.text:
                mod.translated_name = name.text
                item_changed = True
            desc = results.get(f"{index}:desc")
            if desc and desc.ok and not desc.skipped and desc.text:
                mod.translated_description = desc.text
                item_changed = True
            if item_changed:
                mod.translation_lang = target
                self.app.remember_translation(
                    "mods",
                    mod.mod_rel,
                    target,
                    name=mod.translated_name,
                    description=mod.translated_description,
                )
                changed += 1
        return changed

    @staticmethod
    def _action_button(text: str, icon_name: str, callback, *, icon_only: bool = False) -> QPushButton:
        if icon_only:
            button = icon_button(icon_name, text, color=COLORS["muted"])
        else:
            button = ghost_button(text, icon_name)
        button.clicked.connect(callback)
        return button

    # ------------------------------------------------------------------ installed
    def _build_installed_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        toolbar = Card(soft=True, padding=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.mod_search = search_edit("名称、作者、标签或工坊 ID")
        self.mod_search.setToolTip("多关键词用空格分隔 (Ctrl+F)")
        self.mod_search.textChanged.connect(self._query_changed)
        row.addWidget(self.mod_search, 1)
        self.source_filter = QComboBox()
        self.source_filter.addItems(("全部来源", "本地", "创意工坊", "GitHub", "未注册"))
        self.status_filter = QComboBox()
        self.status_filter.addItems(("全部状态", "已启用", "已停用", "待检查", "版本不符", "已损坏"))
        self.sort_filter = QComboBox()
        self.sort_filter.addItems(("启用优先", "名称排序", "加载顺序", "待检查优先"))
        self.sort_filter.setToolTip("只改变列表显示，不修改游戏加载顺序")
        for combo in (self.source_filter, self.status_filter, self.sort_filter):
            combo.setMinimumWidth(118)
            combo.currentIndexChanged.connect(self.refresh_installed)
            row.addWidget(combo)
        reset = icon_button("close", "重置搜索、筛选和排序", color=COLORS["muted"])
        reset.clicked.connect(lambda: self.show_installed(False))
        row.addWidget(reset)
        toolbar.body.addLayout(row)
        layout.addWidget(toolbar)

        actions = QHBoxLayout()
        actions.addStrut(34)
        self.select_all = QCheckBox("全选当前结果")
        self.select_all.clicked.connect(self._toggle_select_all)
        actions.addWidget(self.select_all)
        self.tab_hint = make_label("", name="Muted")
        actions.addWidget(self.tab_hint, 1)
        self.bulk_enable = ghost_button("启用", "check")
        self.bulk_disable = ghost_button("停用", "close")
        self.bulk_delete = danger_button("删除所选", "trash")
        self.bulk_enable.clicked.connect(lambda: self._bulk_toggle(True))
        self.bulk_disable.clicked.connect(lambda: self._bulk_toggle(False))
        self.bulk_delete.clicked.connect(self._bulk_delete)
        for button in (self.bulk_enable, self.bulk_disable, self.bulk_delete):
            actions.addWidget(button)
        layout.addLayout(actions)

        self.installed_scroll = QScrollArea()
        self.installed_scroll.setWidgetResizable(True)
        self.installed_scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host.setObjectName("ListHost")
        self.installed_rows = QVBoxLayout(host)
        self.installed_rows.setContentsMargins(0, 0, 4, 0)
        self.installed_rows.setSpacing(8)
        self.installed_scroll.setWidget(host)
        layout.addWidget(self.installed_scroll, 1)
        return page

    def show_installed(self, review: bool = False, *, refresh: bool = True) -> None:
        self.stack.setCurrentIndex(0)
        self._tab_group.button(0).setChecked(True)
        self.selected.clear()
        for control in (self.mod_search, self.source_filter, self.status_filter, self.sort_filter):
            control.blockSignals(True)
            if control is self.mod_search:
                control.clear()
            else:
                control.setCurrentIndex(3 if review and control is self.status_filter else 0)
            control.blockSignals(False)
        if refresh:
            self.refresh_installed()

    def _query_changed(self) -> None:
        self._search_timer.start()
        self._sync_selection()

    def _filtered_mods(self) -> list[Mod]:
        words = self.mod_search.text().casefold().split()
        source = self.source_filter.currentIndex()
        status = self.status_filter.currentIndex()
        game = self.app.game
        result = []
        for mod in self.app.mods:
            if source and mod.source != ("", "local", "workshop", "github", "unregistered")[source]:
                continue
            if (status == 1 and not mod.enabled) or (status == 2 and mod.enabled):
                continue
            if status == 3 and not needs_review(mod, game):
                continue
            if status == 4 and not (game and version_status(mod.supported_version, game)[1] == "red"):
                continue
            if status == 5 and not mod.broken:
                continue
            if words:
                text = " ".join([mod.name, mod.translated_name, mod.dir_name, mod.author,
                                 mod.remote_id, mod.mod_rel, *mod.tags]).casefold()
                if not all(word in text for word in words):
                    continue
            result.append(mod)

        def name(m):
            return m.localized_name(self.translation_target).casefold()

        order = self.sort_filter.currentIndex()
        if order == 2:
            paths = self.app.profile.enabled_mods if self.app.profile else []
            rank = {path.casefold(): n for n, path in enumerate(paths)}
            result.sort(key=lambda m: (rank.get(m.mod_rel.casefold(), len(paths)), name(m)))
        elif order == 3:
            result.sort(key=lambda m: (not needs_review(m, game), name(m)))
        elif order == 1:
            result.sort(key=name)
        else:
            result.sort(key=lambda m: (not m.enabled, name(m)))
        return result

    def refresh_installed(self) -> None:
        self._search_timer.stop()
        if self._last_profile is not self.app.profile:
            self.selected.clear()
            self._last_profile = self.app.profile
        self._visible = self._filtered_mods()
        self.selected.intersection_update(m.mod_rel for m in self._visible)
        clear_layout(self.installed_rows)
        self._rows = [ModRow(self, mod) for mod in self._visible]
        for row in self._rows:
            self.installed_rows.addWidget(row)
        if not self._visible:
            self.installed_rows.addWidget(EmptyState(
                "mods", "没有匹配的 MOD" if self.app.mods else "还没有安装 MOD",
                "请重置搜索或筛选条件。" if self.app.mods else "可从 ZIP、链接或在线浏览安装。",
            ))
        self.installed_rows.addStretch(1)
        self._sync_selection()

    def _targets(self) -> list[Mod]:
        if self._search_timer.isActive():
            return []
        return [m for m in self._visible if m.mod_rel in self.selected]

    def _sync_selection(self) -> None:
        targets = self._targets()
        n = len(targets)
        count = len(self._visible)
        self.select_all.setEnabled(bool(count) and not self._search_timer.isActive())
        self.select_all.setChecked(bool(n) and n == count)
        total = len(self.app.mods)
        active = sum(m.enabled for m in self.app.mods)
        self.tab_hint.setText(f"显示 {count} / {total}  ·  已启用 {active}" + (f"  ·  已选 {n}" if n else ""))
        removable = [m for m in targets if m.deletable and m.source != "workshop"]
        self.bulk_enable.setEnabled(any(not m.enabled and not m.broken for m in targets))
        self.bulk_disable.setEnabled(any(m.enabled for m in targets))
        self.bulk_delete.setEnabled(bool(removable))
        self.bulk_delete.setText(f"删除本地项 ({len(removable)})")
        for button in (self.bulk_enable, self.bulk_disable, self.bulk_delete):
            button.setVisible(bool(n))

    def select(self, mod: Mod, checked: bool) -> None:
        if checked:
            self.selected.add(mod.mod_rel)
        else:
            self.selected.discard(mod.mod_rel)
        self._sync_selection()

    def _toggle_select_all(self, checked: bool) -> None:
        self.selected = {m.mod_rel for m in self._visible} if checked else set()
        for row in self._rows:
            row.checkbox.blockSignals(True)
            row.checkbox.setChecked(checked)
            row.checkbox.blockSignals(False)
        self._sync_selection()

    def _bulk_toggle(self, enable: bool) -> None:
        targets = self._targets()
        if not targets:
            return
        try:
            changed, errors = self.app.set_mods_enabled(targets, enable)
        except Exception as exc:
            self.app.toast(str(exc), "red")
            return
        self.selected.clear()
        self.refresh_installed()
        self.app.toast(f"已{'启用' if enable else '停用'} {changed} 个 MOD")
        if errors:
            QMessageBox.warning(self, "部分 MOD 未更新", "\n".join(errors[:8]))

    def _bulk_delete(self) -> None:
        targets = [m for m in self._targets() if m.deletable and m.source != "workshop"]
        if not targets:
            return
        names = "\n".join(f"· {m.name}" for m in targets[:8])
        if len(targets) > 8:
            names += f"\n…以及另外 {len(targets) - 8} 个"
        answer = QMessageBox.question(
            self,
            "删除所选 MOD",
            f"将永久删除以下 MOD 的本地文件：\n\n{names}\n\n其余项目保持不变。此操作无法撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        errors = []
        removed = 0
        for mod in targets:
            try:
                self.app.delete_mod(mod)
                removed += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{mod.name}: {exc}")
        self.selected.clear()
        self.refresh_installed()
        self.app.home.refresh()
        self.app.toast(f"已删除 {removed} 个 MOD" + (f"，{len(errors)} 个失败" if errors else ""))
        if errors:
            QMessageBox.warning(self, "部分 MOD 未删除", "\n".join(errors[:8]))

    def delete_one(self, mod: Mod) -> None:
        answer = QMessageBox.question(
            self,
            "删除 MOD",
            f"确定删除「{mod.name}」？\n\n此操作会删除本地文件，无法撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            message = self.app.delete_mod(mod)
        except Exception as exc:  # noqa: BLE001
            self.refresh_installed()
            self.app.home.refresh()
            self.app.toast(str(exc), "red")
            return
        self.refresh_installed()
        self.app.home.refresh()
        self.app.toast(message)

    def toggle(self, mod: Mod, enabled: bool, switch=None) -> None:
        try:
            self.app.set_mod_enabled(mod, enabled)
        except Exception as exc:  # noqa: BLE001
            self.app.toast(str(exc), "red")
            if switch is not None:
                switch.blockSignals(True)
                switch.setChecked(mod.enabled)
                switch.blockSignals(False)
            return
        self.refresh_installed()
        self.app.toast(f"{mod.name} 已{'启用' if enabled else '停用'}")

    def open_detail(self, mod: Mod) -> None:
        target = self.translation_target
        fields: dict[str, str] = {}
        if self.app.settings.translate_enabled and self.app.settings.translate_auto_detail:
            if self._needs_field(mod.name, target, mod.translated_name, mod.translation_lang):
                fields["name"] = mod.name
            if self._needs_field(
                mod.description, target, mod.translated_description, mod.translation_lang
            ):
                fields["description"] = mod.description[:1600]
        if not fields:
            self._show_detail(mod)
            return

        def work():
            return self.app.translator.translate_fields(fields, target=target)

        def done(results):
            item_changed = False
            for field, attr in (("name", "translated_name"), ("description", "translated_description")):
                result = results.get(field)
                if result and result.ok and not result.skipped and result.text:
                    setattr(mod, attr, result.text)
                    item_changed = True
            if item_changed:
                mod.translation_lang = target
                self.app.remember_translation(
                    "mods",
                    mod.mod_rel,
                    target,
                    name=mod.translated_name,
                    description=mod.translated_description,
                )
            self._show_detail(mod)

        def failed(message: str):
            self.app.toast(f"翻译失败，显示原文：{message}", "red")
            self._show_detail(mod)

        self.app.toast("正在翻译 MOD 详情…")
        self.app.run_task(work, done, failed, "正在翻译 MOD 详情…")

    def _needs_field(self, value: str, target: str, translated: str, lang: str) -> bool:
        if not value or not value.strip():
            return False
        if translated and lang == target:
            return False
        return self.app.translator.needs_translation(value, target)

    def _show_detail(self, mod: Mod) -> None:
        dialog = ModDetailDialog(
            self.window(),
            mod,
            target=self.translation_target,
            game=self.app.game,
            on_toggle=lambda enabled: self.app.set_mod_enabled(mod, enabled),
            on_delete=lambda: self.delete_one(mod),
            open_url=self.app.open_url,
        )
        dialog.finished.connect(self._after_detail)
        dialog.exec()

    def _after_detail(self) -> None:
        self.refresh_installed()
        self.app.home.refresh()

    # ------------------------------------------------------------------ online
    def _build_online_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        bar = Card(soft=True, padding=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.github_search = search_edit("搜索 GitHub 上的 Stellaris MOD，例如 UI Overhaul、Chinese")
        self.github_search.returnPressed.connect(self.search_github)
        row.addWidget(self.github_search, 1)
        self.github_button = primary_button("搜索", "search")
        self.github_button.clicked.connect(self.search_github)
        row.addWidget(self.github_button)
        bar.body.addLayout(row)
        layout.addWidget(bar)

        self.github_status = make_label(
            "搜索公开仓库，无需 GitHub 账号。登录 Token 可提高 API 频率限制。",
            name="Hint",
        )
        layout.addWidget(self.github_status)

        self.online_scroll = QScrollArea()
        self.online_scroll.setWidgetResizable(True)
        self.online_scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host.setObjectName("ListHost")
        self.online_rows = QVBoxLayout(host)
        self.online_rows.setContentsMargins(0, 0, 4, 0)
        self.online_rows.setSpacing(8)
        self.online_scroll.setWidget(host)
        layout.addWidget(self.online_scroll, 1)
        self._render_online_empty()
        return page

    def _render_online_empty(self) -> None:
        clear_layout(self.online_rows)
        empty = EmptyState(
            "github",
            "发现社区 MOD",
            "GitHub 上有大量 Stellaris 界面、汉化、平衡与工具 MOD。输入关键词，或从下面的建议开始。",
        )
        self.online_rows.addWidget(empty)
        suggest = QHBoxLayout()
        suggest.setSpacing(6)
        suggest.addStretch(1)
        for text in ("UI Overhaul", "Chinese localization", "Stellaris mod", "Galaxy"):
            chip = QPushButton(text)
            chip.setObjectName("Chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, value=text: self._quick_search(value))
            suggest.addWidget(chip)
        suggest.addStretch(1)
        self.online_rows.addLayout(suggest)
        self.online_rows.addStretch(1)

    def _quick_search(self, text: str) -> None:
        self.github_search.setText(text)
        self.search_github()

    def search_github(self) -> None:
        query = self.github_search.text().strip()
        if not query:
            self.github_search.setFocus()
            return
        self.github_button.setEnabled(False)
        self.github_status.setText("正在搜索 GitHub…")
        self.app.run_task(
            lambda: self.app.github.search(query, per_page=12),
            self._online_done,
            self._online_error,
            busy_text="搜索 GitHub…",
        )

    def _online_done(self, result) -> None:
        repos, total = result
        self.github_results = repos
        self.github_button.setEnabled(True)
        clear_layout(self.online_rows)
        if not repos:
            self.online_rows.addWidget(
                EmptyState("github", "没有找到仓库", "换一个关键词，或尝试更宽泛的描述。")
            )
            self.online_rows.addStretch(1)
            self.github_status.setText("未找到结果")
            return
        self.github_status.setText(f"找到约 {total:,} 个仓库，显示星标最高的 {len(repos)} 个。")
        for repo in repos:
            self.online_rows.addWidget(RepoResultCard(self, repo))
        self.online_rows.addStretch(1)

    def _online_error(self, message: str, detail: str = "") -> None:
        self.github_button.setEnabled(True)
        self.github_status.setText(f"搜索失败：{message}")
        self.app.toast(message, "red")

    def open_repo(self, repo: Repo) -> None:
        def fetch():
            return self.app.github.readme(repo.full_name)

        def done(readme):
            dialog = RepoDialog(
                self.window(),
                repo,
                readme=readme,
                on_install=lambda: self.install_repo(repo),
                open_url=self.app.open_url,
            )
            dialog.exec()

        self.app.run_task(fetch, done, self._online_error, busy_text="读取 README…")

    def install_repo(self, repo: Repo) -> None:
        self.app.install_repo(repo)

    # ------------------------------------------------------------------ workshop
    def _build_workshop_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        notice = Card(soft=True, padding=16)
        notice.body.addWidget(make_label("创意工坊搜索需要 Steam Web API Key", name="SectionTitle"))
        hint = QLabel(
            "在 steamcommunity.com/dev/apikey 免费申请一个 Key，填入设置即可按关键词检索工坊。"
            "订阅仍由 Steam 客户端完成；启动器会读取已订阅内容并管理加载。"
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        notice.body.addWidget(hint)
        buttons = QHBoxLayout()
        settings = ghost_button("前往设置", "settings")
        settings.clicked.connect(lambda: self.app.navigate("settings"))
        buttons.addWidget(settings)
        browse = ghost_button("在浏览器打开工坊", "external")
        browse.clicked.connect(
            lambda: self.app.open_url("https://steamcommunity.com/workshop/browse/?appid=281990")
        )
        buttons.addWidget(browse)
        buttons.addStretch(1)
        notice.body.addLayout(buttons)
        layout.addWidget(notice)
        bar = Card(soft=True, padding=12)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.workshop_search = search_edit("搜索 Steam 创意工坊")
        self.workshop_search.returnPressed.connect(self.search_workshop)
        row.addWidget(self.workshop_search, 1)
        button = primary_button("搜索", "search")
        button.clicked.connect(self.search_workshop)
        row.addWidget(button)
        bar.body.addLayout(row)
        layout.addWidget(bar)
        self.workshop_status = make_label("按订阅数排序展示搜索结果。", name="Hint")
        layout.addWidget(self.workshop_status)

        self.workshop_notice = notice
        self.workshop_bar = bar
        self._has_key = None

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        host.setObjectName("ListHost")
        self.workshop_rows = QVBoxLayout(host)
        self.workshop_rows.setContentsMargins(0, 0, 4, 0)
        self.workshop_rows.setSpacing(8)
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)
        self.workshop_scroll = scroll
        self._update_workshop()
        return page

    def _update_workshop(self) -> None:
        enabled = bool(self.app.settings.steam_api_key.strip())
        if enabled == self._has_key:
            return
        self._has_key = enabled
        self.workshop_notice.setVisible(not enabled)
        self.workshop_bar.setVisible(enabled)
        self.workshop_status.setVisible(enabled)
        self.workshop_scroll.setVisible(enabled)
        self.workshop_status.setText("按关键词检索创意工坊")
        self.workshop_results = []
        self._render_workshop_empty()

    def _render_workshop_empty(self) -> None:
        clear_layout(self.workshop_rows)
        text = (
            "输入关键词检索工坊项目；订阅后启动器会自动识别。"
            if self.app.settings.steam_api_key
            else "填写 Steam API Key 后，这里可以检索创意工坊。"
        )
        self.workshop_rows.addWidget(EmptyState("steam", "Steam 创意工坊", text))
        self.workshop_rows.addStretch(1)

    def search_workshop(self) -> None:
        if not self.app.settings.steam_api_key:
            return
        query = self.workshop_search.text().strip()
        if not query:
            self.workshop_search.setFocus()
            return
        self.workshop_status.setText("正在检索创意工坊…")
        self.app.run_task(
            lambda: self.app.steam.workshop_search(query, per_page=16),
            self._workshop_done,
            self._workshop_error,
            busy_text="检索创意工坊…",
        )

    def _workshop_done(self, items) -> None:
        self.workshop_results = items
        clear_layout(self.workshop_rows)
        if not items:
            self.workshop_rows.addWidget(
                EmptyState("steam", "没有找到工坊项目", "尝试更短的关键词，或直接在 Steam 客户端中浏览。")
            )
            self.workshop_rows.addStretch(1)
            self.workshop_status.setText("未找到结果")
            return
        self.workshop_status.setText(f"找到 {len(items)} 个项目。订阅后由 Steam 下载，启动器只负责加载。")
        for item in items:
            self.workshop_rows.addWidget(WorkshopResultCard(self, item))
        self.workshop_rows.addStretch(1)

    def _workshop_error(self, message: str, detail: str = "") -> None:
        self.workshop_status.setText(f"检索失败：{message}")
        self.app.toast(message, "red")

    # ------------------------------------------------------------------ common
    def refresh(self) -> None:
        self._update_workshop()
        self.refresh_installed()
