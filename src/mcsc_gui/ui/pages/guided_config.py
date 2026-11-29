"""One guided configuration page for every modifiable server config file.

Values are grouped by what they do (Redstone, RCON, Render, anti-cheat...)
instead of by file or nested tree. Plugin/mod configs are never included: the
source list is pymcsc's ``CONFIG_FILES`` whitelist.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mcsc import MinecraftServer

from mcsc_gui.core.server_manager import config_file_exists
from mcsc_gui.core.translations import translate as _
from mcsc_gui.ui import config_sections as cs
from mcsc_gui.ui.config_model import BOOL, choices_for
from mcsc_gui.ui.navigator import GUIDED_CONFIG
from mcsc_gui.ui.pages.server_base import ServerPage
from mcsc_gui.ui.server_events import ServerEvents
from mcsc_gui.ui.tasks import run_blocking
from mcsc_gui.ui.theme.icons import icon
from mcsc_gui.ui.theme.tokens import TOKENS
from mcsc_gui.ui.widgets.card import Card
from mcsc_gui.ui.widgets.common import ToggleSwitch, button, label, set_prop
from mcsc_gui.ui.widgets.motd_editor import MotdEditor
from mcsc_gui.ui.widgets.overlay_dialog import MessageDialog


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            _clear_layout(child)
            child.deleteLater()


class ServerGuidedConfigPage(ServerPage):
    """Guided, section-based editor for all editable server config files."""

    section = GUIDED_CONFIG

    def __init__(self, server: MinecraftServer, events: ServerEvents,
                 parent: QWidget | None = None) -> None:
        super().__init__(server, events, parent)
        s = TOKENS.spacing
        self.body.addWidget(label(
            _("All editable server settings, grouped by what they change. Plugin and mod configs "
              "are not listed here."), "muted", wrap=True))

        toolbar = QHBoxLayout()
        toolbar.setSpacing(s.sm)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Find a setting"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        toolbar.addWidget(self.search, 1)
        self.save_button = button(_("Apply changes"), "save", variant="primary")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self.save)
        toolbar.addWidget(self.save_button)
        self.body.addLayout(toolbar)
        self.status = label("", "caption", wrap=True)
        self.body.addWidget(self.status)

        motd_card = Card(padding=s.md)
        motd_card.setObjectName("GuidedSection")
        motd_head = QHBoxLayout()
        motd_head.setSpacing(s.sm)
        motd_head.addWidget(label(_("MOTD"), "overline"), 1)
        motd_head.addWidget(label(_("Shown in the multiplayer list"), "caption"))
        motd_card.layout_.addLayout(motd_head)
        self.motd = MotdEditor()
        self.motd.changed.connect(lambda: self._set_dirty(True))
        motd_card.layout_.addWidget(self.motd)
        self.body.addWidget(motd_card)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("ConfigScroll")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.sections_layout = QVBoxLayout(content)
        self.sections_layout.setSpacing(s.md)
        self.sections_layout.addStretch(1)
        self.scroll.setWidget(content)
        self.body.addWidget(self.scroll, 1)

        self.options: list[cs.GuidedOption] = []
        self.raw: dict[str, Any] = {}
        self.controls: dict[tuple[str, tuple[str, ...]], QWidget] = {}
        self.section_cards: dict[str, Card] = {}
        self._dirty = False
        self._initial_motd = ""
        self._loaded = False
        self._load()

    # --------------------------------------------------------------- loading

    def _load(self) -> None:
        self.status.setText(_("Loading settings..."))
        run_blocking(cs.collect, self.server, on_success=self._show_options)
        run_blocking(self._read_motd, on_success=self._show_motd)

    def _read_motd(self) -> str:
        if not config_file_exists(self.server, "server.properties"):
            return "A Minecraft Server"
        try:
            return str(self.server.read_properties().get("motd", "A Minecraft Server"))
        except OSError:
            return "A Minecraft Server"

    def _show_motd(self, value: str) -> None:
        self._initial_motd = value
        self.motd.blockSignals(True)
        self.motd.set_value(value, server_dir=self.server.server_dir)
        self.motd.blockSignals(False)

    def _show_options(self, loaded: tuple[list[cs.GuidedOption], dict[str, Any]]) -> None:
        self.options, self.raw = loaded
        self.controls.clear()
        self.section_cards.clear()
        _clear_layout(self.sections_layout)
        for section_id, title, icon_name in cs.SECTIONS:
            options = [option for option in self.options if option.section == section_id]
            if not options:
                continue
            card = Card(padding=TOKENS.spacing.md)
            card.setObjectName("GuidedSection")
            card.layout_.setSpacing(TOKENS.spacing.sm)
            head = QHBoxLayout()
            head.setSpacing(TOKENS.spacing.sm)
            section_icon = QLabel()
            section_icon.setPixmap(icon(icon_name, TOKENS.palette.accent).pixmap(18, 18))
            head.addWidget(section_icon)
            head.addWidget(label(_(title), "title"))
            head.addWidget(label(_("{count} options", count=len(options)), "caption"))
            head.addStretch(1)
            card.layout_.addLayout(head)
            if section_id == "RCON":
                card.layout_.addWidget(label(
                    _("RCON lets control panels run server commands. Keep it off unless you need "
                      "it, and use a strong password."), "muted", wrap=True))
            if section_id == "REDSTONE":
                card.layout_.addWidget(label(
                    _("VANILLA makes Paper/Purpur redstone behave like vanilla. The other modes "
                      "are faster but can change circuits."), "muted", wrap=True))
            for option in options:
                card.layout_.addWidget(self._option_row(option))
            self.sections_layout.insertWidget(self.sections_layout.count() - 1, card)
            self.section_cards[section_id] = card
        self._loaded = True
        self.status.setText(_("{count} settings loaded", count=len(self.options)))
        self._filter()

    def _option_row(self, option: cs.GuidedOption) -> QWidget:
        row = QWidget()
        row.setObjectName("GuidedOptionRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(TOKENS.spacing.md)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(label(option.dotted.replace(".", " › "), "title", wrap=True))
        texts.addWidget(label(f"{option.source} · {option.kind}", "caption"))
        texts.addWidget(label(option.help_text(), "muted", wrap=True), 1)
        layout.addLayout(texts, 1)

        control: QWidget
        if option.kind == BOOL:
            control = ToggleSwitch()
            control.setChecked(bool(option.value))
        else:
            choices = self._choices(option)
            if choices:
                control = QComboBox()
                for choice in choices:
                    control.addItem(choice)
                current = str(option.value)
                index = control.findText(current, Qt.MatchFlag.MatchExactly)
                if index >= 0:
                    control.setCurrentIndex(index)
                elif current:
                    control.addItem(current)
                    control.setCurrentText(current)
            else:
                control = QLineEdit(str(option.value))
                if option.key.lower() == "rcon.password":
                    control.setEchoMode(QLineEdit.EchoMode.Password)
        control.setObjectName("GuidedControl")
        control.setToolTip(option.help_text())
        if isinstance(control, ToggleSwitch):
            control.toggled.connect(lambda: self._set_dirty(True))
        elif isinstance(control, QComboBox):
            control.currentTextChanged.connect(lambda: self._set_dirty(True))
        else:
            control.textChanged.connect(lambda: self._set_dirty(True))
        self.controls[(option.filename, option.path)] = control
        layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    @staticmethod
    def _choices(option: cs.GuidedOption) -> tuple[str, ...]:
        if option.key == "redstone-implementation":
            return cs.REDSTONE_CHOICES
        return choices_for(option.key)

    # -------------------------------------------------------------- filtering

    def _filter(self) -> None:
        query = self.search.text().strip().casefold()
        for section_id, card in self.section_cards.items():
            visible = 0
            for index in range(card.layout_.count()):
                item = card.layout_.itemAt(index)
                widget = item.widget()
                if widget is None or widget.objectName() != "GuidedOptionRow":
                    continue
                matches = not query or query in widget.findChild(QLabel).text().casefold()
                widget.setVisible(matches)
                visible += int(matches)
            card.setVisible(visible > 0)
            set_prop(card, "match-count", str(visible))

    # ----------------------------------------------------------------- saving

    def _control_value(self, control: QWidget, option: cs.GuidedOption) -> Any:
        if isinstance(control, ToggleSwitch):
            return control.isChecked()
        if isinstance(control, QComboBox):
            return control.currentText()
        text = control.text()
        if option.kind == "int":
            try:
                return int(text)
            except ValueError:
                return option.value
        if option.kind == "float":
            try:
                return float(text)
            except ValueError:
                return option.value
        if option.kind == "bool":  # plain text fallback should never happen
            return text.strip().lower() == "true"
        return text

    def _changes(self) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        for option in self.options:
            control = self.controls.get((option.filename, option.path))
            if control is None:
                continue
            value = self._control_value(control, option)
            if value == option.value:
                continue
            data = changes.setdefault(option.filename, deepcopy(self.raw.get(option.filename, {})))
            if option.filename.endswith(".properties"):
                value = cs.to_property_text(value)
            cs.set_path(data, option.path, value)
        motd = self.motd.value()
        if motd != self._initial_motd:
            data = changes.setdefault("server.properties",
                                      deepcopy(self.raw.get("server.properties", {})))
            data["motd"] = motd
        return changes

    def _write_changes(self, changes: dict[str, Any]) -> None:
        for filename, data in changes.items():
            # A server that has not generated a nested config yet still needs
            # the option the user just changed (e.g. Paper redstone).
            self.server.config_file_path(filename).parent.mkdir(
                parents=True, exist_ok=True)
            self.server.write_config(filename, data)
        self.motd.save_icon(self.server.server_dir)

    def save(self, on_saved: Callable[[], None] | None = None) -> None:
        if not self._loaded or not self._dirty:
            return
        changes = self._changes()
        if not changes:
            self._set_dirty(False)
            return

        def done(_result) -> None:
            self._dirty = False
            self.save_button.setEnabled(False)
            self.status.setText(_("Settings saved. Some options need a restart."))
            self.title_changed.emit(self.page_title())
            self._events.config_changed.emit(self.server.id)
            if callable(on_saved):
                on_saved()

        run_blocking(self._write_changes, changes, success=_("Settings saved"),
                     disable=[self.save_button], on_success=done)

    def _set_dirty(self, dirty: bool = True) -> None:
        if self._dirty == dirty:
            return
        self._dirty = dirty
        self.save_button.setEnabled(self._loaded and dirty)
        self.title_changed.emit(self.page_title() + (" •" if dirty else ""))

    # ------------------------------------------------------------- navigation

    def refresh(self) -> None:
        super().refresh()
        if not self._dirty:
            self._load()

    def can_leave(self) -> bool:
        return not self._dirty

    def confirm_leave(self, proceed: Callable[[], None]) -> None:
        dialog = MessageDialog(
            self, _("Discard changes?"),
            _("You have unsaved configuration changes. Do you want to discard them?"),
            confirm=_("Discard"), cancel=_("Keep editing"), confirm_variant="danger",
            confirm_icon="delete",
        )

        def discard() -> None:
            self._dirty = False
            proceed()

        dialog.accepted.connect(discard)
        dialog.open()
