"""Mods/plugins browse pages, large cards, icon requests and deferred uninstalls."""

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QSize, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton

from mcsc import MohistServer, ServerConfig, ServerType

from mcsc_gui.core import modrinth
from mcsc_gui.ui.pages import server_addons
from mcsc_gui.ui.pages.server_addons import (
    AddonCard,
    AddonIcon,
    ServerInstalledPage,
    ServerModsPage,
    ServerPluginsPage,
)
from mcsc_gui.ui.server_events import ServerEvents


def _direct_run_blocking(monkeypatch):
    """Run page tasks immediately, without the async bridge."""
    def fake(fn, *args, **kwargs):
        callback = kwargs.get("on_success")
        work_kwargs = {
            key: value for key, value in kwargs.items()
            if key not in {"progress", "success", "disable", "on_success", "on_error"}
        }
        result = fn(*args, **work_kwargs)
        if callback is not None:
            callback(result)
        return None

    monkeypatch.setattr(server_addons, "run_blocking", fake)


def _png_bytes() -> bytes:
    image = QImage(8, 8, QImage.Format.Format_ARGB32)
    image.fill(0xFF0078C8)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


class FakeReply(QObject):
    """Minimal QNetworkReply stand-in used by the icon test."""

    def __init__(self, payload: bytes) -> None:
        super().__init__()
        self._payload = QByteArray(payload)
        self.deleted = False

    def error(self) -> int:
        return QNetworkReply.NetworkError.NoError

    def readAll(self) -> QByteArray:
        return QByteArray(self._payload)

    def deleteLater(self) -> None:  # noqa: N802 - Qt API
        self.deleted = True


class FakeManager(QObject):
    """Records requests and finishes them on the next event-loop turn."""

    finished = Signal(object)
    instances: list["FakeManager"] = []

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.requests: list[QNetworkRequest] = []
        self.replies: list[FakeReply] = []
        self.instances.append(self)

    def get(self, request: QNetworkRequest) -> FakeReply:
        self.requests.append(request)
        reply = FakeReply(_png_bytes())
        self.replies.append(reply)
        timer = QTimer(self)  # owned by the manager: no callback after disposal
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self.finished.emit(reply))
        timer.start(0)
        return reply


def test_mods_page_shows_popular_two_column_cards_and_adds_immediately(
        qtbot, make_server, monkeypatch):
    _direct_run_blocking(monkeypatch)
    FakeManager.instances.clear()
    monkeypatch.setattr(server_addons, "QNetworkAccessManager", FakeManager)
    version = modrinth.AddonVersion(
        "v1", "Mod 1.0", "1.0", "1.21.4", "forge", "mod.jar", "https://cdn.test/mod.jar")
    first = modrinth.AddonResult(
        "first", "First mod", "A short description", downloads=42, project_type="mod",
        icon_url="https://cdn.test/icon.png", image_url="https://cdn.test/featured.png",
        kind="mod", compatible_versions=(version,))
    second = modrinth.AddonResult(
        "second", "Second mod", "Another description", downloads=12, kind="mod")

    popular_calls, search_calls, versions_calls, install_calls = [], [], [], []
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: popular_calls.append((a, kw)) or [first, second])
    monkeypatch.setattr(modrinth, "search", lambda *a, **kw: search_calls.append((a, kw)) or [first, second])
    monkeypatch.setattr(modrinth, "versions", lambda *a, **kw: versions_calls.append((a, kw)) or [version])
    monkeypatch.setattr(modrinth, "install", lambda *a, **kw: install_calls.append((a, kw)) or a[1])

    server = make_server()
    events = ServerEvents(track_registry=False)
    page = ServerModsPage(server, events)
    qtbot.addWidget(page)
    try:
        assert page.section == "mods"
        assert page.kind == "mod"
        assert not hasattr(page, "tabs")
        assert not hasattr(page, "compatibility_label")
        assert not hasattr(server_addons, "INSTALLED_TAB")
        assert page.search.placeholderText() == "Search mods"

        assert len(popular_calls) == 1
        assert popular_calls[0][0] == (ServerType.PAPER, "1.21.4")
        assert popular_calls[0][1] == {"kind": "mod", "limit": 12}
        assert list(page.rows) == ["first", "second"]
        assert isinstance(page.results_layout, QGridLayout)
        assert page.results_layout.columnCount() == 2
        assert page.results_layout.itemAtPosition(0, 0).widget() is page.rows["first"]
        assert page.results_layout.itemAtPosition(0, 1).widget() is page.rows["second"]
        assert all(isinstance(card, AddonCard) for card in page.rows.values())

        icon_label = page.rows["first"].findChild(AddonIcon)
        assert icon_label is not None
        assert icon_label.size() == QSize(96, 96)
        assert [button.text() for button in page.findChildren(QPushButton)
                if button.text() == "Add"] == ["Add", "Add"]
        texts = [item.text() for item in page.findChildren(QLabel)]
        assert "Showing popular mods" in texts
        assert not any("1.21.4" in text or "Paper" in text or "paper" in text
                       for text in texts)

        # The icon actually issued a User-Agent-tagged network request.
        manager = FakeManager.instances[0]
        assert len(manager.requests) == 1
        assert bytes(manager.requests[0].header(
            QNetworkRequest.KnownHeaders.UserAgentHeader)) == modrinth.USER_AGENT.encode()
        assert manager.requests[0].url().toString() == "https://cdn.test/featured.png"
        fallback_pixmap = icon_label.pixmap().cacheKey()
        qtbot.waitUntil(lambda: manager.replies[0].deleted)
        assert icon_label.pixmap().cacheKey() != fallback_pixmap

        page.rows["first"].add_button.click()
        assert install_calls == [((server, version), {})]
        assert versions_calls == []  # compatible_versions[0] was used directly

        page.search.setText("shader")
        page.search_button.click()
        assert search_calls[0][0] == ("shader", ServerType.PAPER, "1.21.4")
        assert search_calls[0][1] == {"kind": "mod", "limit": 20}
        assert not any("1.21.4" in item.text() for item in page.findChildren(QLabel))
    finally:
        page.dispose()
        events.close()


def test_plugins_page_add_falls_back_to_versions(qtbot, make_server, monkeypatch):
    _direct_run_blocking(monkeypatch)
    result = modrinth.AddonResult("essentials", "Essentials", "Core plugin", kind="plugin")
    version = modrinth.AddonVersion(
        "v1", "Essentials 2.21.0", "2.21.0", "1.21.4", "paper",
        "Essentials.jar", "https://cdn.test/essentials.jar")
    version_calls, install_calls = [], []
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: [result])
    monkeypatch.setattr(modrinth, "versions",
                        lambda *a, **kw: version_calls.append((a, kw)) or [version])
    monkeypatch.setattr(modrinth, "install",
                        lambda *a, **kw: install_calls.append((a, kw)) or a[1])

    server = make_server()
    events = ServerEvents(track_registry=False)
    page = ServerPluginsPage(server, events)
    qtbot.addWidget(page)
    try:
        assert page.section == "plugins"
        assert page.kind == "plugin"
        assert page.search.placeholderText() == "Search plugins"
        assert not any("2.21.0" in button.text()
                       for button in page.findChildren(QPushButton))

        page.rows["essentials"].add_button.click()
        assert version_calls == [
            (("essentials", ServerType.PAPER, "1.21.4"), {"kind": "plugin"})]
        assert install_calls == [((server, version), {})]
    finally:
        page.dispose()
        events.close()


def test_empty_browse_pages_use_kind_specific_messages(qtbot, make_server, monkeypatch):
    _direct_run_blocking(monkeypatch)
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: [])
    server = make_server()
    events = ServerEvents(track_registry=False)
    for page_class, expected in (
            (ServerModsPage, ("Search mods", "Find mods for this server.")),
            (ServerPluginsPage, ("Search plugins", "Find plugins for this server."))):
        page = page_class(server, events)
        qtbot.addWidget(page)
        try:
            texts = [item.text() for item in page.findChildren(QLabel)]
            assert all(text in texts for text in expected)
            assert not any("1.21.4" in text or "Paper" in text for text in texts)
        finally:
            page.dispose()
    events.close()


def test_installed_page_lists_both_kinds_and_queues_uninstall(qtbot, monkeypatch, tmp_path):
    path = tmp_path / "mohist"
    (path / "plugins").mkdir(parents=True)
    (path / "mods").mkdir(parents=True)
    plugin = path / "plugins" / "plugin.jar"
    mod = path / "mods" / "mod.zip"
    plugin.write_bytes(b"p" * 1024)
    mod.write_bytes(b"m" * 12)
    server = MohistServer(ServerConfig("Hybrid", "1.21.4", ServerType.MOHIST,
                                       id="hybrid", path=path))
    events = ServerEvents(track_registry=False)
    page = ServerInstalledPage(server, events)
    qtbot.addWidget(page)
    try:
        assert page.section == "installed"
        texts = [item.text() for item in page.findChildren(QLabel)]
        assert "Installed files" in texts
        assert any("plugin.jar" in text for text in texts)
        assert any("mod.zip" in text for text in texts)
        assert "PLUGIN" in texts and "MOD" in texts
        assert sum(1 for button in page.findChildren(QPushButton)
                   if button.text() == "Uninstall") == 2

        plugin_row = next(row for row in page.findChildren(server_addons.InstalledRow)
                          if row.addon.path == plugin)
        plugin_row.uninstall_button.click()
        marker = plugin.with_name(plugin.name + modrinth.PENDING_SUFFIX)
        assert marker.exists() and plugin.exists()
        assert modrinth.is_pending(plugin)
        texts = [item.text() for item in page.findChildren(QLabel)]
        assert "Queued for removal: plugin.jar" in texts
        assert "Removed when the server restarts or stops." in texts
        assert not any("plugin.jar" == text for text in texts)
        assert any("mod.zip" in text for text in texts)

        assert modrinth.flush_uninstalls(server) == [plugin]
        assert not plugin.exists() and not marker.exists()
        assert mod.exists()
    finally:
        page.dispose()
        events.close()


def test_browse_page_surfaces_installed_and_deferred_files(qtbot, make_server, monkeypatch):
    """Mods/Plugins pages show what is already installed and what is queued."""
    _direct_run_blocking(monkeypatch)
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: [])
    server = make_server()
    plugins = server.server_dir / "plugins"
    plugins.mkdir(parents=True, exist_ok=True)
    (plugins / "existing.jar").write_bytes(b"jar")
    queued = plugins / "queued.jar"
    queued.with_name(queued.name + modrinth.INSTALL_PENDING_SUFFIX).write_text("{}",
                                                                               encoding="utf-8")
    events = ServerEvents(track_registry=False)
    page = ServerPluginsPage(server, events)
    qtbot.addWidget(page)
    try:
        texts = [item.text() for item in page.findChildren(QLabel)]
        assert "Installed on this server" in texts
        assert "View all installed" in [b.text() for b in page.findChildren(QPushButton)]
        assert any("existing.jar" in text for text in texts)
        assert "Queued: queued.jar" in texts
        assert "None yet." not in texts

        # Adding while a server runs reports the deferred state, not WinError 5.
        version = modrinth.AddonVersion(
            "v1", "New 1.0", "1.0", "1.21.4", "paper", "new.jar", "https://cdn.test/new.jar")
        result = modrinth.AddonResult("new", "New", "New plugin", kind="plugin",
                                      compatible_versions=(version,))

        def fake_install(_server, _version):
            (plugins / "new.jar").with_name(
                "new.jar" + modrinth.INSTALL_PENDING_SUFFIX).write_text(
                    "{}", encoding="utf-8")
            return plugins / "new.jar"

        monkeypatch.setattr(modrinth, "install", fake_install)
        page._show_results([result])  # pylint: disable=protected-access
        page.rows["new"].add_button.click()
        assert page.status.text() == (
            "Queued: new.jar will be installed when the server stops or restarts")
        assert "Queued: new.jar" in [item.text() for item in page.findChildren(QLabel)]
    finally:
        page.dispose()
        events.close()


def test_mods_page_explains_that_a_plugin_server_cannot_load_mods(
        qtbot, make_server, monkeypatch):
    _direct_run_blocking(monkeypatch)
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: [])
    server = make_server()  # Paper: plugins only
    events = ServerEvents(track_registry=False)
    page = ServerModsPage(server, events)
    qtbot.addWidget(page)
    try:
        assert page.status.text() == (
            "This server loads plugins, not mods. Use the Plugins section.")
    finally:
        page.dispose()
        events.close()
