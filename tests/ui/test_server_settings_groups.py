"""Grouped server.properties controls on the Settings page."""

from unittest import mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from mcsc_gui.core import server_manager as sm
from mcsc_gui.ui import config_help
from mcsc_gui.ui.pages.server_settings import ServerSettingsPage
from mcsc_gui.ui.server_events import ServerEvents
from mcsc_gui.ui.server_setting_specs import GROUPS

GROUPS_NOTE = ("These settings edit server.properties. "
               "Open Configuration for every fork file.")
RESTART_NOTE = "Changes apply at the next start."


@pytest.fixture
def events():
    events_ = ServerEvents(track_registry=False)
    yield events_
    events_.close()


@pytest.fixture
def server(make_server, events):
    server_ = make_server()
    events.attach(server_)
    return server_


def open_page(qtbot, server, events):
    page = ServerSettingsPage(server, events)
    qtbot.addWidget(page)
    page.resize(1100, 760)
    page.show()
    return page


def write_properties(server, values):
    (server.path / "server.properties").write_text(
        "".join(f"{key}={value}\n" for key, value in values.items()), encoding="utf-8")


def test_grouped_cards_are_scrollable_and_avoid_query_keys(qtbot, server, events):
    page = open_page(qtbot, server, events)
    try:
        titles = {item.text() for item in page.findChildren(QLabel)}
        for title in ("SERVER", "BACKUPS & STARTUP", "CRAFTY INTEGRATION",
                      "MOB", "TICK", "REDSTONE", "WORLD", "PLAYERS"):
            assert title in titles
            assert title in page.cards
        assert page.scroll.widgetResizable()
        assert page.scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert GROUPS_NOTE in titles
        assert RESTART_NOTE in titles
        assert not page.properties_note.isVisible()
        assert "enable-query" not in page.setting_rows
        assert "query.port" not in page.setting_rows
        assert len(page.setting_rows) == sum(len(group.specs) for group in GROUPS)
    finally:
        page.dispose()


def test_rows_show_values_from_disk(qtbot, server, events):
    write_properties(server, {
        "spawn-animals": "false",
        "spawn-monsters": "true",
        "spawn-npcs": "false",
        "entity-broadcast-range-percentage": "75",
        "max-tick-time": "120000",
        "simulation-distance": "6",
        "difficulty": "hard",
        "gamemode": "creative",
        "level-seed": "seed-42",
        "generate-structures": "false",
        "allow-nether": "false",
        "spawn-protection": "3",
        "view-distance": "7",
        "hardcore": "true",
        "enable-command-block": "true",
        "motd": "My server",
        "max-players": "12",
        "pvp": "false",
        "online-mode": "false",
        "allow-flight": "true",
        "white-list": "true",
        "enforce-whitelist": "true",
        "resource-pack": "https://example.com/pack.zip",
        "require-resource-pack": "true",
        "network-compression-threshold": "-1",
    })
    page = open_page(qtbot, server, events)
    try:
        rows = page.setting_rows
        assert rows["spawn-animals"].value() is False
        assert rows["spawn-monsters"].widget.isChecked()
        assert rows["entity-broadcast-range-percentage"].value() == 75
        assert rows["max-tick-time"].value() == 120000
        assert rows["simulation-distance"].value() == 6
        assert rows["difficulty"].value() == "hard"
        assert rows["gamemode"].widget.currentData() == "creative"
        assert rows["level-seed"].value() == "seed-42"
        assert rows["generate-structures"].value() is False
        assert rows["allow-nether"].value() is False
        assert rows["spawn-protection"].value() == 3
        assert rows["view-distance"].value() == 7
        assert rows["hardcore"].value() is True
        assert rows["enable-command-block"].value() is True
        assert rows["motd"].value() == "My server"
        assert rows["max-players"].value() == 12
        assert rows["pvp"].value() is False
        assert rows["online-mode"].value() is False
        assert rows["allow-flight"].value() is True
        assert rows["white-list"].value() is True
        assert rows["enforce-whitelist"].value() is True
        assert rows["resource-pack"].value() == "https://example.com/pack.zip"
        assert rows["require-resource-pack"].value() is True
        assert rows["network-compression-threshold"].value() == -1
        assert rows["motd"].widget.toolTip() == config_help.description(
            "server.properties", "motd")
    finally:
        page.dispose()


def test_save_writes_only_changed_key_and_keeps_sm_signature(qtbot, bridge, server, events):
    write_properties(server, {
        "spawn-monsters": "true",
        "motd": "Keep me",
        "custom.key": "untouched",
    })
    page = open_page(qtbot, server, events)
    try:
        row = page.setting_rows["spawn-monsters"]
        assert row.value() is True
        row.widget.setChecked(False)
        assert row.is_changed()
        assert page.properties_note.isVisible()

        with mock.patch.object(sm, "update_server") as update:
            page.save()
            qtbot.waitUntil(lambda: update.called, timeout=2000)
        assert update.call_args.args == (server, "Test", 2, None, None, None, None)

        data = server.read_properties()
        assert data["spawn-monsters"] == "false"
        assert data["motd"] == "Keep me"
        assert data["custom.key"] == "untouched"
        assert not row.is_changed()
        assert not page.properties_note.isVisible()
    finally:
        page.dispose()


def test_save_skips_missing_properties_file(qtbot, bridge, server, events):
    page = open_page(qtbot, server, events)
    try:
        page.setting_rows["pvp"].widget.setChecked(False)
        with mock.patch.object(sm, "update_server") as update:
            page.save()
            qtbot.waitUntil(lambda: update.called, timeout=2000)
        assert not (server.path / "server.properties").exists()
    finally:
        page.dispose()


def test_legacy_update_server_arguments_are_unchanged(qtbot, bridge, server, events):
    page = open_page(qtbot, server, events)
    try:
        page.name.widget.setText("Renamed")
        page.ram.setValue(1)
        page.auto_backup.setCurrentIndex(page.auto_backup.findData("on_stop"))
        with mock.patch.object(sm, "update_server") as update:
            page.save()
            qtbot.waitUntil(lambda: update.called, timeout=2000)
        assert update.call_args.args == (server, "Renamed", 1, "on_stop", None, None, None)
    finally:
        page.dispose()


def test_legacy_version_save_arguments_are_unchanged(qtbot, bridge, server, events):
    page = open_page(qtbot, server, events)
    try:
        with mock.patch.object(sm, "save_server_settings", new=mock.AsyncMock()) as save:
            page._apply("1.20.1")  # pylint: disable=protected-access
            qtbot.waitUntil(lambda: save.await_count == 1, timeout=2000)
        assert save.call_args.args == (server, "Test", 2, "1.20.1", None, None, None, None)
    finally:
        page.dispose()
