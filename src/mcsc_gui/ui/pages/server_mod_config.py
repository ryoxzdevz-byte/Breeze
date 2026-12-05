"""Mod config: edit the settings files of the installed mods by mod name."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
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

from mcsc_gui.core import mod_configs
from mcsc_gui.core.translations import translate as _
from mcsc_gui.ui.navigator import MOD_CONFIG
from mcsc_gui.ui.pages.server_base import ServerPage
from mcsc_gui.ui.server_events import ServerEvents
from mcsc_gui.ui.tasks import run_blocking
from mcsc_gui.ui.theme.icons import icon
from mcsc_gui.ui.theme.tokens import TOKENS
from mcsc_gui.ui.widgets.card import Card
from mcsc_gui.ui.widgets.common import button, label
from mcsc_gui.ui.widgets.empty_state import EmptyState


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


class ModConfigRow(Card):
    """One mod with its editable config files and an Edit action."""

    edit_requested = Signal(str)

    def __init__(self, entry: mod_configs.ModConfigEntry,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=TOKENS.spacing.md)
        self.setObjectName("ModConfigRow")
        self.entry = entry
        self.file_names = entry.files
        s = TOKENS.spacing
        row = QHBoxLayout()
        row.setSpacing(s.md)
        icon_label = QLabel()
        icon_label.setPixmap(icon("file-cog-outline").pixmap(24, 24))
        icon_label.setFixedWidth(24)
        row.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignVCenter)

        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(entry.name, "title", wrap=True))
        hint = (_("{count} config files", count=len(entry.files))
                if len(entry.files) > 1 else _("Config file"))
        texts.addWidget(label(hint, "caption", wrap=True))
        row.addLayout(texts, 1)

        self.file_combo = QComboBox()
        self.file_combo.setObjectName("ModConfigFileCombo")
        self.file_combo.addItems(entry.files)
        self.file_combo.setMinimumWidth(220)
        self.file_combo.setVisible(len(entry.files) > 1)
        self.file_combo.setToolTip(entry.files[0])
        row.addWidget(self.file_combo, 0, Qt.AlignmentFlag.AlignVCenter)

        self.edit_button = button(_("Edit"), "edit_note", variant="primary")
        self.edit_button.clicked.connect(self._emit_edit)
        row.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout_.addLayout(row)

    def current_file(self) -> str:
        return self.file_combo.currentText() if len(self.file_names) > 1 \
            else self.file_names[0]

    def _emit_edit(self) -> None:
        self.edit_requested.emit(self.current_file())


class ServerModConfigPage(ServerPage):
    """Lists installed mods by name and opens their config files in the editor."""

    section = MOD_CONFIG

    def __init__(self, server: MinecraftServer, events: ServerEvents,
                 parent: QWidget | None = None) -> None:
        super().__init__(server, events, parent)
        s = TOKENS.spacing
        self.body.addWidget(label(
            _("Settings files published by the installed mods. They are read from "
              "the config and serverconfig folders."), "muted", wrap=True))

        toolbar = QHBoxLayout()
        toolbar.setSpacing(s.sm)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Search mods"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", TOKENS.palette.text_muted),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._render)
        toolbar.addWidget(self.search, 1)
        self.status = label("", "caption", wrap=True)
        toolbar.addWidget(self.status)
        self.body.addLayout(toolbar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("ModConfigScroll")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self._rows_layout = QVBoxLayout(content)
        self._rows_layout.setSpacing(s.sm)
        self._rows_layout.addStretch(1)
        self.scroll.setWidget(content)
        self.body.addWidget(self.scroll, 1)

        self.entries: list[mod_configs.ModConfigEntry] = []
        self.rows: list[ModConfigRow] = []
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        self.status.setText(_("Loading mod configs..."))
        run_blocking(mod_configs.discover, self.server,
                     on_success=self._show_entries, show_errors=False)

    def _show_entries(self, entries: list[mod_configs.ModConfigEntry]) -> None:
        self.entries = entries
        if entries:
            self.status.setText(_("{count} mods with config files", count=len(entries)))
        else:
            self.status.setText("")
        self._render()

    def _render(self, *_args) -> None:
        query = self.search.text().strip().casefold()
        entries = self.entries
        if query:
            entries = [entry for entry in entries
                       if query in entry.name.casefold()
                       or any(query in filename.casefold() for filename in entry.files)]
        _clear_layout(self._rows_layout)
        self.rows.clear()
        if not entries:
            self._rows_layout.addWidget(EmptyState(
                "file-cog-outline", _("No mod configs found"),
                _("Start the server once so the installed mods generate their config files.")
                if not query else _("No mod config matches this search.")))
            self._rows_layout.addStretch(1)
            return
        for entry in entries:
            row = ModConfigRow(entry)
            row.edit_requested.connect(
                lambda filename, sid=self.server.id: self.mod_config_requested.emit(sid, filename))
            self.rows.append(row)
            self._rows_layout.addWidget(row)
        self._rows_layout.addStretch(1)
