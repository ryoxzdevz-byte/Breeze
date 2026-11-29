"""Addons page: split mods/plugins, icons, popular defaults and install buttons."""

from PySide6.QtWidgets import QLabel, QPushButton

from mcsc import MohistServer, ServerConfig, ServerType

from mcsc_gui.core import modrinth
from mcsc_gui.ui.pages import server_addons
from mcsc_gui.ui.pages.server_addons import ServerAddonsPage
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


def test_addons_page_shows_popular_plugins_and_installs_a_compatible_version(
        qtbot, make_server, monkeypatch, tmp_path):
    _direct_run_blocking(monkeypatch)
    result = modrinth.AddonResult(
        "essential", "Essentials", "Core plugin", downloads=42, project_type="mod",
        kind="plugin", icon_url="https://cdn.test/icon.png")
    version = modrinth.AddonVersion(
        "v1", "Essentials 2.21.0", "2.21.0", "1.21.4", "paper",
        "EssentialsX-2.21.0.jar", "https://cdn.test/essentials.jar", None)
    installed_addon = modrinth.InstalledAddon("EssentialsX-2.21.0.jar", 1024,
                                              tmp_path / "EssentialsX-2.21.0.jar")
    popular_calls = []
    search_calls = []

    def fake_popular(*args, **kwargs):
        popular_calls.append((args, kwargs))
        return [result]

    def fake_search(*args, **kwargs):
        search_calls.append((args, kwargs))
        return [result]

    monkeypatch.setattr(modrinth, "popular", fake_popular)
    monkeypatch.setattr(modrinth, "search", fake_search)
    monkeypatch.setattr(modrinth, "versions", lambda *a, **kw: [version])
    monkeypatch.setattr(modrinth, "install", lambda *a, **kw: installed_addon.path)
    monkeypatch.setattr(modrinth, "installed", lambda server, kind=None: [installed_addon])

    server = make_server()
    events = ServerEvents(track_registry=False)
    page = ServerAddonsPage(server, events)
    qtbot.addWidget(page)
    try:
        assert page.kind == "plugin"
        assert "PLUGINS" in [tab.text().upper() for tab in page.tabs.values()]
        assert "MOD" not in [tab.text().upper() for tab in page.tabs.values()]
        assert "Minecraft 1.21.4" in page.compatibility_label.text()
        assert "Search plugins and mods" == page.search.placeholderText()

        # No query: the most popular compatible plugins are shown automatically.
        assert len(popular_calls) == 1
        assert popular_calls[0][1]["kind"] == "plugin"
        assert list(page.rows) == ["essential"]
        assert any(installed_addon.file_name in item.text()
                   for item in page.findChildren(QLabel))
        assert page.rows["essential"].result.icon_url == "https://cdn.test/icon.png"

        page.search.setText("essentials")
        page.search_button.click()
        assert search_calls[0][0][0] == "essentials"
        assert list(page.rows) == ["essential"]

        row = page.rows["essential"]
        row.install_button.click()
        version_buttons = [b for b in row.findChildren(QPushButton)
                           if "2.21.0" in b.text()]
        assert len(version_buttons) == 1
        version_buttons[0].click()
        assert any(installed_addon.file_name in item.text()
                   for item in page.findChildren(QLabel))
    finally:
        page.dispose()
        events.close()


def test_addons_page_splits_mods_and_plugins_on_hybrid_servers(
        qtbot, monkeypatch, tmp_path):
    _direct_run_blocking(monkeypatch)
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: [])
    kinds_seen = []

    def fake_installed(_server, kind=None):
        kinds_seen.append(kind)
        return []

    monkeypatch.setattr(modrinth, "installed", fake_installed)
    path = tmp_path / "mohist"
    path.mkdir()
    server = MohistServer(ServerConfig("Hybrid", "1.21.4", ServerType.MOHIST,
                                       id="hybrid", path=path))
    events = ServerEvents(track_registry=False)
    page = ServerAddonsPage(server, events)
    qtbot.addWidget(page)
    try:
        assert {tab.text() for tab in page.tabs.values()} == {"Plugins", "Mods", "Installed"}
        assert page.kind == "plugin"
        page.tabs["mod"].click()
        assert page.kind == "mod"
        assert kinds_seen[-1] == "mod"
        assert "mods" in page.compatibility_label.text()
    finally:
        page.dispose()
        events.close()


def test_installed_tab_lists_plugins_and_mods_together(qtbot, monkeypatch, tmp_path):
    _direct_run_blocking(monkeypatch)
    monkeypatch.setattr(modrinth, "popular", lambda *a, **kw: [])
    kinds_seen = []

    def fake_installed(_server, kind=None):
        kinds_seen.append(kind)
        name = f"{kind or 'single'}.jar"
        return [modrinth.InstalledAddon(name, 512, tmp_path / name)]

    monkeypatch.setattr(modrinth, "installed", fake_installed)
    path = tmp_path / "mohist"
    path.mkdir()
    server = MohistServer(ServerConfig("Hybrid", "1.21.4", ServerType.MOHIST,
                                       id="hybrid", path=path))
    events = ServerEvents(track_registry=False)
    page = ServerAddonsPage(server, events)
    qtbot.addWidget(page)
    try:
        page.tabs[server_addons.INSTALLED_TAB].click()
        assert kinds_seen[-2:] == ["plugin", "mod"]
        assert page.active_tab == server_addons.INSTALLED_TAB
        assert page.search.isHidden()
        assert not page.search_button.isEnabled()
        assert page.results_widget.isHidden()
        assert not page.installed_widget.isHidden()
        assert "Installed addons" in page.compatibility_label.text()
        texts = [item.text() for item in page.findChildren(QLabel)]
        assert any("plugin.jar" in text for text in texts)
        assert any("mod.jar" in text for text in texts)

        page.tabs["mod"].click()
        assert not page.search.isHidden()
        assert not page.results_widget.isHidden()
        assert page.installed_widget.isHidden()
        assert kinds_seen[-1] == "mod"
    finally:
        page.dispose()
        events.close()
