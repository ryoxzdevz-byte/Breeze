"""Browse/install compatible mods and plugins, and manage deferred removals."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QUrl, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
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
from mcsc_gui.ui.navigator import INSTALLED, MODS, PLUGINS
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
            widget.setParent(None)  # disappear from the page tree immediately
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
    """Large project image from Modrinth, with a themed fallback."""

    SIZE = 96

    def __init__(self, result: modrinth.AddonResult,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AddonIcon")
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fallback = "mod" if result.kind == "mod" else "plugin"
        self.setPixmap(icon(fallback).pixmap(self.SIZE, self.SIZE))
        self._manager: QNetworkAccessManager | None = None
        self._reply: QNetworkReply | None = None

        request_url = QUrl()
        for candidate in (result.image_url, result.icon_url):
            if candidate:
                request_url = QUrl(candidate)
                if request_url.isValid():
                    break
        else:
            return  # no usable image: keep the themed fallback
        request = QNetworkRequest(request_url)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader,
                          QByteArray(modrinth.USER_AGENT))
        self._manager = QNetworkAccessManager(self)
        self._manager.finished.connect(self._loaded)
        self._reply = self._manager.get(request)  # keep the reply alive until finished

    def _loaded(self, reply: QNetworkReply | None) -> None:
        if reply is None or reply is not self._reply:
            return
        self._reply = None
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                return
            image = QImage.fromData(reply.readAll())
            if image.isNull():
                return
            self.setPixmap(QPixmap.fromImage(image).scaled(
                self.SIZE, self.SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        except (RuntimeError, AttributeError, TypeError):
            # The reply/page may have been destroyed while the request was in flight.
            return
        finally:
            try:
                reply.deleteLater()
            except (RuntimeError, AttributeError):
                pass


class AddonCard(Card):
    """One large vertical result card: image, title, description and Add."""

    add_requested = Signal(object)

    def __init__(self, result: modrinth.AddonResult,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=TOKENS.spacing.lg)
        self.setObjectName("AddonCard")
        self.setMinimumWidth(240)
        self.setMinimumHeight(260)
        self.result = result
        self.layout_.setSpacing(TOKENS.spacing.sm)
        self.layout_.addWidget(AddonIcon(result), 0, Qt.AlignmentFlag.AlignHCenter)
        self.layout_.addWidget(label(result.title, "title", wrap=True))
        self.layout_.addWidget(label(result.description, "muted", wrap=True), 1)
        self.add_button = button(_("Add"), "add", variant="primary")
        self.add_button.clicked.connect(lambda: self.add_requested.emit(result))
        self.layout_.addWidget(self.add_button)


class InstalledRow(Card):
    """A plugin/mod file already in one of the server folders."""

    uninstall_requested = Signal(object)

    def __init__(self, addon: modrinth.InstalledAddon, kind: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent, padding=TOKENS.spacing.sm)
        self.setObjectName("InstalledRow")
        self.addon = addon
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
        self.uninstall_button = button(_("Uninstall"), "delete", variant="danger")
        self.uninstall_button.clicked.connect(
            lambda: self.uninstall_requested.emit(addon))
        row.addWidget(self.uninstall_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.layout_.addLayout(row)


class ServerBrowseAddonsPage(ServerPage):
    """Shared Modrinth browser for one fixed addon kind (``mod`` or ``plugin``)."""

    kind = ""

    def __init__(self, server: MinecraftServer, events: ServerEvents,
                 parent: QWidget | None = None) -> None:
        super().__init__(server, events, parent)
        s = TOKENS.spacing
        placeholder = _("Search mods") if self.kind == "mod" else _("Search plugins")
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setAccessibleName(placeholder)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", TOKENS.palette.text_muted),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.returnPressed.connect(self.search_addons)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(s.sm)
        toolbar.addWidget(self.search, 1)
        self.search_button = button(_("Search"), "search", variant="primary")
        self.search_button.clicked.connect(self.search_addons)
        toolbar.addWidget(self.search_button)
        self.folder_button = button(_("Open folder"), "folder")
        self.folder_button.clicked.connect(self._open_folder)
        toolbar.addWidget(self.folder_button)
        self.body.addLayout(toolbar)

        self.status = label("", "muted", wrap=True)
        self.body.addWidget(self.status)

        # Show what is already on the server without forcing a trip to the
        # Installed section. The same files are managed on both pages.
        installed_head = QHBoxLayout()
        installed_head.setSpacing(s.sm)
        installed_head.addWidget(label(_("Installed on this server"), "overline"), 1)
        self.manage_button = button(_("View all installed"), "arrow-right")
        self.manage_button.clicked.connect(lambda: self.go_to(INSTALLED))
        installed_head.addWidget(self.manage_button)
        self.body.addLayout(installed_head)
        self.installed_scroll = QScrollArea()
        self.installed_scroll.setObjectName("AddonsScroll")
        self.installed_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.installed_scroll.setWidgetResizable(True)
        self.installed_scroll.setMaximumHeight(150)
        self.installed_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        installed_content = QWidget()
        self.installed_layout = QVBoxLayout(installed_content)
        self.installed_layout.setSpacing(s.xs)
        self.installed_scroll.setWidget(installed_content)
        self.body.addWidget(self.installed_scroll)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("AddonsScroll")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea#AddonsScroll, QScrollArea#AddonsScroll > QWidget > QWidget "
            "{ background: transparent; }")
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(s.md)
        self.results_title = label(_("RESULTS"), "overline")
        self.results_widget = QWidget()
        self.results_layout = QGridLayout(self.results_widget)
        self.results_layout.setSpacing(s.md)
        self.results_layout.setColumnStretch(0, 1)
        self.results_layout.setColumnStretch(1, 1)
        content_layout.addWidget(self.results_title)
        content_layout.addWidget(self.results_widget, 1)
        content_layout.addStretch(1)
        self.scroll.setWidget(content)
        self.body.addWidget(self.scroll, 1)

        self.rows: dict[str, AddonCard] = {}
        self._reload_installed()
        self._show_empty_state()
        self._load(popular=True)

    # ------------------------------------------------------------- searching

    def _kind_label(self) -> str:
        return _("mods") if self.kind == "mod" else _("plugins")

    def refresh(self) -> None:
        super().refresh()
        self._reload_installed()

    def _reload_installed(self) -> None:
        """Discover files already in this server's mods/plugins folder."""
        _clear_layout(self.installed_layout)
        try:
            items = modrinth.installed(self.server, self.kind)
            pending = modrinth.pending_installs(self.server)
        except OSError:
            items, pending = [], []
        if not items and not pending:
            self.installed_layout.addWidget(label(_("None yet."), "muted"))
            return
        for addon in items:
            row = InstalledRow(addon, self.kind)
            row.uninstall_requested.connect(self._uninstall)
            self.installed_layout.addWidget(row)
        for target in pending:
            if modrinth.addon_dir(
                    self.server.config.server_type, self.server.server_dir,
                    self.kind) not in target.parents:
                continue
            self.installed_layout.addWidget(
                label(_("Queued: {name}", name=target.name), "caption"))
        self.installed_layout.addStretch(1)

    def _uninstall(self, addon: modrinth.InstalledAddon) -> None:
        """Hide an installed row now; the jar is removed at the next restart."""
        modrinth.queue_uninstall(self.server, addon)
        self.status.setText(_("Queued for removal: {name}", name=addon.file_name))
        self._reload_installed()

    def _open_folder(self) -> None:
        open_file_explorer(modrinth.addon_dir(
            self.server.config.server_type, self.server.server_dir, self.kind))

    def _load(self, *, popular: bool, query: str = "") -> None:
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
            disable=[self.search, self.search_button],
            on_success=self._show_results,
            **kwargs,
        )

    def search_addons(self) -> None:
        query = self.search.text().strip()
        if not query:
            self._load(popular=True)
            return
        self._load(popular=False, query=query)

    def _show_empty_state(self) -> None:
        _clear_layout(self.results_layout)
        title = _("Search mods") if self.kind == "mod" else _("Search plugins")
        body = (_("Find mods for this server.") if self.kind == "mod"
                else _("Find plugins for this server."))
        self.results_layout.addWidget(
            EmptyState("puzzle-outline", title, body), 0, 0, 1, 2)

    def _show_results(self, results: list[modrinth.AddonResult]) -> None:
        _clear_layout(self.results_layout)
        self.rows.clear()
        if not results:
            if (self.kind == "mod"
                    and not modrinth.supports_mods(self.server.config.server_type)):
                self.status.setText(_(
                    "This server loads plugins, not mods. Use the Plugins section."))
            else:
                self.status.setText(_("No compatible {kind} found for this server.",
                                      kind=self._kind_label()))
            self._show_empty_state()
            return
        self.status.setText(_("Showing popular {kind}", kind=self._kind_label()))
        for index, result in enumerate(results):
            card = AddonCard(result)
            card.add_requested.connect(self._add)
            self.rows[result.id] = card
            self.results_layout.addWidget(card, index // 2, index % 2)

    # ------------------------------------------------------------- installing

    def _add(self, result: modrinth.AddonResult) -> None:
        """Install straight away: no version or loader choice is shown to the user."""
        if result.compatible_versions:
            self._install_version(result.compatible_versions[0])
            return
        self.status.setText("")
        widgets = [self.search, self.search_button,
                   *(card.add_button for card in self.rows.values())]
        run_blocking(
            modrinth.versions, result.id, self.server.config.server_type,
            self.server.version, kind=self.kind,
            progress=_("Loading versions..."),
            disable=widgets,
            on_success=self._install_first,
        )

    def _install_first(self, versions: list[modrinth.AddonVersion]) -> None:
        if not versions:
            self.status.setText(_("No compatible version found"))
            return
        self._install_version(versions[0])

    def _install_version(self, version: modrinth.AddonVersion) -> None:
        self.status.setText("")
        widgets = [self.search, self.search_button,
                   *(card.add_button for card in self.rows.values())]
        run_blocking(
            modrinth.install, self.server, version,
            progress=_("Installing {name}", name=version.name),
            disable=widgets,
            on_success=self._on_installed,
        )

    def _on_installed(self, path) -> None:
        if modrinth.is_install_pending(path):
            self.status.setText(_(
                "Queued: {name} will be installed when the server stops or restarts",
                name=Path(path).name))
        else:
            self.status.setText(_("Added to the server"))
        self._reload_installed()


class ServerModsPage(ServerBrowseAddonsPage):
    """Modrinth mods only."""

    section = MODS
    kind = "mod"


class ServerPluginsPage(ServerBrowseAddonsPage):
    """Modrinth plugins only."""

    section = PLUGINS
    kind = "plugin"


class ServerInstalledPage(ServerPage):
    """Installed files from both ``plugins/`` and ``mods/``, with deferred removal."""

    section = INSTALLED

    def __init__(self, server: MinecraftServer, events: ServerEvents,
                 parent: QWidget | None = None) -> None:
        super().__init__(server, events, parent)
        s = TOKENS.spacing
        self.body.addWidget(label(_("Installed files"), "title"))
        toolbar = QHBoxLayout()
        toolbar.setSpacing(s.sm)
        self.folder_button = button(_("Open folder"), "folder")
        self.folder_button.clicked.connect(self._open_folder)
        toolbar.addWidget(self.folder_button)
        toolbar.addStretch(1)
        self.body.addLayout(toolbar)

        self.queue_name = label("", "warning", wrap=True)
        self.queue_hint = label("", "caption", wrap=True)
        self.body.addWidget(self.queue_name)
        self.body.addWidget(self.queue_hint)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("AddonsScroll")
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea#AddonsScroll, QScrollArea#AddonsScroll > QWidget > QWidget "
            "{ background: transparent; }")
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setSpacing(s.md)
        self.rows_widget = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setSpacing(s.sm)
        content_layout.addWidget(self.rows_widget)
        content_layout.addStretch(1)
        self.scroll.setWidget(content)
        self.body.addWidget(self.scroll, 1)

        self.refresh()

    def _open_folder(self) -> None:
        open_file_explorer(self.server.server_dir)

    def refresh(self) -> None:
        super().refresh()
        self._reload_installed()

    def _reload_installed(self) -> None:
        _clear_layout(self.rows_layout)
        items: list[tuple[str, modrinth.InstalledAddon]] = []
        # A hybrid (or misconfigured) server can hold both kinds: list them all.
        for kind in ("plugin", "mod"):
            items.extend((kind, addon)
                         for addon in modrinth.installed(self.server, kind))
        if not items:
            self.rows_layout.addWidget(label(_("No files installed."), "muted"))
            return
        for kind, addon in items:
            row = InstalledRow(addon, kind)
            row.uninstall_requested.connect(self._uninstall)
            self.rows_layout.addWidget(row)
        self.rows_layout.addStretch(1)

    def _uninstall(self, addon: modrinth.InstalledAddon) -> None:
        modrinth.queue_uninstall(self.server, addon)
        self.queue_name.setText(_("Queued for removal: {name}", name=addon.file_name))
        self.queue_hint.setText(_("Removed when the server restarts or stops."))
        self.refresh()  # installed() skips marked files, so the row goes away now
