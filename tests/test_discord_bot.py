"""Per-server Discord token storage and the toolkit-free info embed data."""

from types import SimpleNamespace

import pytest

from mcsc_gui.core import discord_bot, secure_store
from mcsc_gui.core.server_prefs import ServerPrefs
from mcsc_gui.core import server_manager as sm


@pytest.fixture
def prefs(tmp_path, monkeypatch):
    store = ServerPrefs(tmp_path / "prefs.json")
    monkeypatch.setattr(sm, "prefs", store)
    monkeypatch.setattr(secure_store, "_default_key_path", lambda: tmp_path / ".secret.key")
    return store


def test_token_is_stored_encrypted_and_can_be_changed_or_removed(prefs):
    server = SimpleNamespace(id="discord-server")

    discord_bot.set_token(server, "first-token")
    blob = prefs.get(server.id, discord_bot.TOKEN_PREF)
    assert blob and "first-token" not in blob
    assert discord_bot.get_token(server) == "first-token"

    discord_bot.set_token(server, "second-token")
    assert discord_bot.get_token(server) == "second-token"

    discord_bot.set_token(server, "")
    assert not discord_bot.has_token(server)
    assert discord_bot.get_token(server) is None


def test_info_data_uses_colored_name_description_and_live_players(monkeypatch):
    server = SimpleNamespace(
        id="srv", is_active=True,
        config=SimpleNamespace(name="§aCrafty"),
        read_properties=lambda: {"motd": "§eHello there"},
    )
    status = SimpleNamespace(known=True, label=lambda: "3 / 20")
    monkeypatch.setattr(discord_bot.players, "status", lambda _id: status)

    data = discord_bot.info_data(server)

    assert data.title == "Crafty"
    assert data.color == 0x55FF55
    assert data.description == "Hello there"
    assert data.state == "Online"
    assert data.players == "3 / 20"


def test_info_data_marks_a_stopped_server_offline(monkeypatch):
    server = SimpleNamespace(
        id="srv", is_active=False,
        config=SimpleNamespace(name="Plain"),
        read_properties=lambda: {},
    )
    monkeypatch.setattr(discord_bot.players, "status",
                        lambda _id: SimpleNamespace(known=False, label=lambda: "–"))

    data = discord_bot.info_data(server)

    assert data.description == "No description set."
    assert data.state == "Offline"
    assert data.players == "Offline"
    assert data.color == 0xED4245


def test_build_embed_includes_image_and_fields(monkeypatch):
    class FakeEmbed:
        def __init__(self, **kwargs):
            self.values = kwargs
            self.fields = []

        def set_image(self, *, url):
            self.image_url = url

        def add_field(self, *, name, value, inline):
            self.fields.append((name, value, inline))

        def set_footer(self, *, text):
            self.footer = text

    server = SimpleNamespace(
        id="srv", is_active=True,
        config=SimpleNamespace(name="Server"),
        read_properties=lambda: {"motd": "Hi"},
    )
    monkeypatch.setattr(discord_bot.players, "status",
                        lambda _id: SimpleNamespace(known=True, label=lambda: "1 / 10"))

    embed = discord_bot.build_embed(server, SimpleNamespace(Embed=FakeEmbed))

    assert embed.values["title"] == "Server"
    assert embed.image_url == discord_bot.INFO_IMAGE_URL
    assert ("Status", "Online", True) in embed.fields
    assert ("Players", "1 / 10", True) in embed.fields
    assert embed.footer == "Managed by Crafty"
