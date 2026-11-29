"""Guided config: one grouped page, all editable keys, real RCON/redstone saves."""

from PySide6.QtWidgets import QComboBox, QLabel

from mcsc_gui.ui import config_sections as cs
from mcsc_gui.ui.pages.guided_config import ServerGuidedConfigPage
from mcsc_gui.ui.server_events import ServerEvents


def test_classification_and_flatten_are_path_aware():
    assert cs.classify("server.properties", ("enable-rcon",)) == "RCON"
    assert cs.classify("config/paper-world-defaults.yml",
                       ("misc", "redstone-implementation")) == "REDSTONE"
    assert cs.classify("config/purpur-global.yml", ("anticheat", "enabled")) == "ANTICHEAT"
    assert list(cs.flatten({"a": {"b": 1}, "c": True})) == [(("a", "b"), 1), (("c",), True)]


def test_guided_editor_saves_every_file_and_emits_config_changed(
        qtbot, bridge, make_server):
    server = make_server()
    properties = server.server_dir / "server.properties"
    properties.write_text(
        "motd=A Minecraft Server\\n\nwhitelist=false\nenable-rcon=false\n"
        "rcon.password=old-password\nview-distance=12\nlevel-type=FLAT\n",
        encoding="utf-8")
    world_file = server.config_file_path("config/paper-world-defaults.yml")
    world_file.parent.mkdir(parents=True, exist_ok=True)
    world_file.write_text("misc:\n  redstone-implementation: ALT\n", encoding="utf-8")

    events = ServerEvents(track_registry=False)
    page = ServerGuidedConfigPage(server, events)
    qtbot.addWidget(page)
    changes = []
    events.config_changed.connect(changes.append)
    try:
        qtbot.waitUntil(lambda: page._loaded, timeout=5000)
        assert set(page.section_cards) >= {"RCON", "REDSTONE", "RENDER", "GENERAL"}
        assert any("Plugin and mod configs" in item.text()
                   for item in page.findChildren(QLabel))

        rcon = page.controls[("server.properties", ("enable-rcon",))]
        assert not rcon.isChecked()
        rcon.setChecked(True)
        redstone = page.controls[
            ("config/paper-world-defaults.yml", ("misc", "redstone-implementation"))]
        assert isinstance(redstone, QComboBox)
        redstone.setCurrentText("VANILLA")
        assert page.can_leave() is False
        page.motd.title_edit.setText("&aCrafty &creloaded")
        page.motd.description_edit.setText("Join now")
        page.save()
        qtbot.waitUntil(lambda: "Settings saved" in page.status.text(), timeout=5000)

        text = properties.read_text(encoding="utf-8")
        assert "enable-rcon=true" in text
        assert "whitelist=false" in text  # untouched keys survive
        assert "motd=&aCrafty &creloaded\\nJoin now" in text
        assert "redstone-implementation: VANILLA" in world_file.read_text(encoding="utf-8")
        assert changes == [server.id]
        assert page.can_leave() is True
    finally:
        page.dispose()
        events.close()
