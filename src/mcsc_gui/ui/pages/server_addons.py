"""Server addons: browse Modrinth for compatible plugins/mods and install them."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from mcsc import MinecraftServer

from mcsc_gui.core import modrinth
from mcsc_gui.core.os_utils import open_file_explorer
from mcsc_gui.core.translations import translate as _
from mcsc_gui.ui.navigator import ADDONS
from mcsc_gui.ui.pages.server_base import ServerPage
from mcsc_gui.ui.server_events import ServerEvents
from mcsc_gui.ui.tasks import run_blocking
from mcsc_gui.ui.theme.icons import icon
from mcsc_gui.ui.theme.tokens import TOKENS
from mcsc_gui.ui.widgets.card import Card
from mcsc_gui.ui.widgets.common import button, label
from mcsc_gui.ui.widgets.empty_state import EmptyState

INSTALLED_TAB = "installed"  # pseudo-kind: installed files instead of Modrinth results


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            _clear_layout(child)
            child.deleteLater()


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


class AddonIcon(QLabel):
    """Project icon from Modrinth, with a themed fallback."""

    def __init__(self, result: modrinth.AddonResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(44, 44)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fallback = "plugin" if result.kind != "mod" else "mod"
        self.setPixmap(icon(fallback).pixmap(36, 36))
        self._manager: QNetworkAccessManager | None = None
        if result.icon_url:
            self._manager = QNetworkAccessManager(self)
            self._manager.finished.connect(self._loaded)

    def _loaded(self, reply: QNetworkReply) -> None:
        data = reply.readAll()
        reply.deleteLater()
        image = QImage.fromData(data)
        if image.isNull():
            return
        pixmap = QPixmap.fromImage(image).scaled(
            40, 40, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        self.setPixmap(pixmap)


class AddonRow(Card):
    """One search result, with its compatible versions revealed on demand."""

    install_requested = Signal(object)
    version_requested = Signal(object)

    def __init__(self, result: modrinth.AddonResult, parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=TOKENS.spacing.md)
        self.result = result
        self.install_button = button(_("Install"), "download", variant="primary")
        self.install_button.clicked.connect(lambda: self.install_requested.emit(result))
        self._versions_layout = QHBoxLayout()
        self._versions_layout.setSpacing(TOKENS.spacing.xs)

        row = QHBoxLayout()
        row.setSpacing(TOKENS.spacing.md)
        row.addWidget(AddonIcon(result), 0, Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(TOKENS.spacing.sm)
        title_row.addWidget(label(result.title, "title"), 0, Qt.AlignmentFlag.AlignVCenter)
        kind = _("MOD") if result.kind == "mod" else _("PLUGIN")
        title_row.addWidget(label(kind, "overline"), 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)
        texts.addLayout(title_row)
        texts.addWidget(label(result.description, "muted", wrap=True))
        texts.addWidget(label(_("Downloads: {count}", count=result.downloads), "caption"))
        row.addLayout(texts, 1)
        row.addWidget(self.install_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout_.addLayout(row)
        self.layout_.addLayout(self._versions_layout)
        if result.compatible_versions:
            self.set_versions(list(result.compatible_versions))

    def set_versions(self, versions: list[modrinth.AddonVersion]) -> None:
        """Show up to eight installable version buttons, like the original app."""
        _clear_layout(self._versions_layout)
        for addon in versions[:8]:
            text = f"{addon.version_number} ({addon.loader})"
            version_button = button(text, variant="ghost", tooltip=addon.file_name)
            version_button.clicked.connect(
                lambda _checked=False, item=addon: self.version_requested.emit(item))
            self._versions_layout.addWidget(version_button)


class InstalledRow(Card):
    """A plugin/mod file already in the server folder."""

    def __init__(self, addon: modrinth.InstalledAddon, kind: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=TOKENS.spacing.sm)
        row = QHBoxLayout()
        row.setSpacing(TOKENS.spacing.md)
        fallback = "mod" if kind == "mod" else "plugin"
        icon_label = QLabel()
        icon_label.setPixmap(icon(fallback).pixmap(24, 24))
        row.addWidget(icon_label)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(TOKENS.spacing.sm)
        title_row.addWidget(label(addon.file_name, "title"))
        if kind:
            title_row.addWidget(label(_("MOD") if kind == "mod" else _("PLUGIN"), "overline"))
        title_row.addStretch(1)
        texts.addLayout(title_row)
        texts.addWidget(label(_format_size(addon.size), "caption"))
        row.addLayout(texts, 1)
        self.layout_.addLayout(row)


class ServerAddonsPage(ServerPage):
    section = ADDONS

    def __init__(self, server: MinecraftServer, events: ServerEvents,
                 parent: QWidget | None = None) -> None:
        super().__init__(server, events, parent)
        s = TOKENS.spacing
        self.kinds = modrinth.available_kinds(server.config.server_type)
        self.kind = self.kinds[0] if self.kinds else ""
        self.active_tab = self.kind or INSTALLED_TAB

        self.body.addWidget(label(
            _("Browse Modrinth for addons already compatible with this server."),
            "muted", wrap=True))
        self.compatibility_label = label("", "caption")
        self.body.addWidget(self.compatibility_label)

        self.tabs: dict[str, QWidget] = {}
        tab_row = QHBoxLayout()
        tab_row.setSpacing(s.xs)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for kind in self.kinds:
            text = _("Mods") if kind == "mod" else _("Plugins")
            tab = button(text, variant="tab")
            tab.setCheckable(True)
            tab.setChecked(kind == self.active_tab)
            tab.clicked.connect(lambda _c=False, k=kind: self._on_tab_changed(k))
            group.addButton(tab)
            tab_row.addWidget(tab)
            self.tabs[kind] = tab
        installed_tab = button(_("Installed"), variant="tab")
        installed_tab.setCheckable(True)
        installed_tab.setChecked(self.active_tab == INSTALLED_TAB)
        installed_tab.clicked.connect(
            lambda _c=False: self._on_tab_changed(INSTALLED_TAB))
        group.addButton(installed_tab)
        tab_row.addWidget(installed_tab)
        self.tabs[INSTALLED_TAB] = installed_tab
        tab_row.addStretch(1)
        self.body.addLayout(tab_row)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(s.sm)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_("Search plugins and mods"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", TOKENS.palette.text_muted),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.setAccessibleName(_("Search plugins and mods"))
        self.search.returnPressed.connect(self.search_addons)
        self.search.setEnabled(self.active_tab != INSTALLED_TAB)
        toolbar.addWidget(self.search, 1)
        self.search_button = button(_("Search"), "search", variant="primary")
        self.search_button.clicked.connect(self.search_addons)
        self.search_button.setEnabled(self.active_tab != INSTALLED_TAB)
        toolbar.addWidget(self.search_button)
        self.folder_button = button(_("Open folder"), "folder")
        self.folder_button.clicked.connect(self._open_folder)
        toolbar.addWidget(self.folder_button)
        self.body.addLayout(toolbar)

        self.status = label("", "muted", wrap=True)
        self.body.addWidget(self.status)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("AddonsScroll")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea#AddonsScroll, QScrollArea#AddonsScroll > QWidget > QWidget "
            "{ background: transparent; }")
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setSpacing(s.md)
        self.results_title = label(_("RESULTS"), "overline")
        self.results_widget = QWidget()
        self.results_layout = QVBoxLayout(self.results_widget)
        self.results_layout.setSpacing(s.sm)
        self.installed_title = label(_("INSTALLED"), "overline")
        self.installed_widget = QWidget()
        self.installed_layout = QVBoxLayout(self.installed_widget)
        self.installed_layout.setSpacing(s.sm)
        self.content_layout.addWidget(self.results_title)
        self.content_layout.addWidget(self.results_widget)
        self.content_layout.addWidget(self.installed_title)
        self.content_layout.addWidget(self.installed_widget)
        self.content_layout.addStretch(1)
        self.scroll.setWidget(content)
        self.body.addWidget(self.scroll, 1)

        self._apply_tab_visibility()
        self.rows: dict[str, AddonRow] = {}
        self._show_empty_state()
        self.refresh()
        if self.kinds and self.active_tab != INSTALLED_TAB:
            self._load(popular=True)

    # ------------------------------------------------------------- searching

    def _kind_label(self) -> str:
        return _("mods") if self.kind == "mod" else _("plugins")

    def _apply_tab_visibility(self) -> None:
        installed_active = self.active_tab == INSTALLED_TAB
        self.search.setEnabled(not installed_active)
        self.search_button.setEnabled(not installed_active)
        self.search.setVisible(not installed_active)
        self.search_button.setVisible(not installed_active)
        self.results_title.setVisible(not installed_active)
        self.results_widget.setVisible(not installed_active)
        self.installed_title.setVisible(installed_active)
        self.installed_widget.setVisible(installed_active)

    def _update_compatibility_label(self) -> None:
        if self.active_tab == INSTALLED_TAB:
            self.compatibility_label.setText(_("Installed addons on this server."))
            return
        if not self.kinds:
            self.compatibility_label.setText(_(
                "This server type cannot load plugins or mods."))
            return
        self.compatibility_label.setText(_(
            "Showing only {kind} with a file for Minecraft {version} and this server type.",
            kind=self._kind_label(), version=self.server.version))

    def _on_tab_changed(self, tab: str) -> None:
        if tab == self.active_tab:
            return
        self.active_tab = tab
        if tab != INSTALLED_TAB:
            self.kind = tab
        self._apply_tab_visibility()
        self._update_compatibility_label()
        if tab == INSTALLED_TAB:
            self.status.setText("")
        else:
            self._load(popular=True)
        self._reload_installed()

    def _open_folder(self) -> None:
        if self.active_tab == INSTALLED_TAB:
            folder = self.server.server_dir
        else:
            folder = modrinth.addon_dir(self.server.config.server_type,
                                        self.server.server_dir, self.kind or None)
        open_file_explorer(folder)

    def _load(self, *, popular: bool, query: str = "") -> None:
        if not self.kinds or self.active_tab == INSTALLED_TAB:
            return
        if popular:
            self.status.setText(_("Loading the most popular {kind}...",
                                  kind=self._kind_label()))
            fn = modrinth.popular
            args = (self.server.config.server_type, self.server.version)
            kwargs: dict = {"kind": self.kind, "limit": 12}
        else:
            self.status.setText(_("Searching Modrinth..."))
            fn = modrinth.search
            args = (query, self.server.config.server_type, self.server.version)
            kwargs = {"kind": self.kind, "limit": 20}
        run_blocking(
            fn, *args,
            progress=_("Searching Modrinth..."),
            disable=[self.search, self.search_button, *self.tabs.values()],
            on_success=self._show_results,
            **kwargs,
        )

    def search_addons(self) -> None:
        query = self.search.text().strip()
        if not query:
            self._load(popular=True)  # automatic: show the popular ones
            return
        self._load(popular=False, query=query)

    def _show_empty_state(self) -> None:
        _clear_layout(self.results_layout)
        message = (_("No addons can be installed on this server type.")
                   if not self.kinds else _("Search Modrinth"))
        self.results_layout.addWidget(EmptyState(
            "puzzle-outline", message, _("Find plugins and mods for this server.")))

    def _show_results(self, results: list[modrinth.AddonResult]) -> None:
        if self.active_tab == INSTALLED_TAB:  # a search arrived after the tab changed
            return
        _clear_layout(self.results_layout)
        self.rows.clear()
        if not results:
            self.status.setText(_("No compatible {kind} found for this server.",
                                  kind=self._kind_label()))
            self._show_empty_state()
            return
        self.status.setText(_("Showing popular {kind} for Minecraft {version}",
                              kind=self._kind_label(), version=self.server.version))
        for result in results:
            row = AddonRow(result)
            row.install_requested.connect(self._fetch_versions)
            row.version_requested.connect(self._install_version)
            self.rows[result.id] = row
            self.results_layout.addWidget(row)

    def _fetch_versions(self, result: modrinth.AddonResult) -> None:
        if result.compatible_versions:
            self._show_versions(result, list(result.compatible_versions))
            return
        self.status.setText("")
        run_blocking(
            modrinth.versions, result.id, self.server.config.server_type,
            self.server.version, kind=self.kind,
            progress=_("Loading addon versions..."),
            disable=[self.search_button],
            on_success=lambda versions: self._show_versions(result, versions),
        )

    def _show_versions(self, result: modrinth.AddonResult,
                       versions: list[modrinth.AddonVersion]) -> None:
        row = self.rows.get(result.id)
        if row is None:
            return
        row.set_versions(versions)
        if not versions:
            self.status.setText(_("No compatible version found"))

    def _install_version(self, version: modrinth.AddonVersion) -> None:
        self.status.setText("")
        widgets = [self.search_button]
        for row in self.rows.values():
            widgets.extend(row.findChildren(type(row.install_button)))
        run_blocking(
            modrinth.install, self.server, version,
            progress=_("Installing {name}", name=version.name),
            success=_("Addon installed"),
            disable=widgets,
            on_success=lambda _path: self._reload_installed(),
        )

    # -------------------------------------------------------------- lifecycle

    def refresh(self) -> None:
        super().refresh()
        self._update_compatibility_label()
        self._reload_installed()

    def _reload_installed(self) -> None:
        _clear_layout(self.installed_layout)
        items: list[tuple[str, modrinth.InstalledAddon]] = []
        if self.active_tab == INSTALLED_TAB:
            # A hybrid server can hold both plugins and mods: list them all.
            for kind in self.kinds:
                items += [(kind, addon)
                          for addon in modrinth.installed(self.server, kind)]
            if not self.kinds:
                items = [("", addon)
                         for addon in modrinth.installed(self.server, None)]
        else:
            items = [(self.kind, addon)
                     for addon in modrinth.installed(self.server, self.kind)]
        if not items:
            self.installed_layout.addWidget(label(_("No addons installed."), "muted"))
            return
        for kind, addon in items:
            self.installed_layout.addWidget(InstalledRow(addon, kind))
