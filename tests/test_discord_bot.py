"""Per-server Discord token storage, bot lifecycle and the info embed data."""

import asyncio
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


def test_token_shape_and_status_for_an_unconfigured_server(prefs):
    assert discord_bot.looks_like_token(
        "MTIzNDU2Nzg5MDEyMzQ1Njc4.GaBcDe.abcdefghijklmnopqrstuvwxyz")
    assert not discord_bot.looks_like_token("not-a-token")
    assert not discord_bot.looks_like_token("two.parts")
    assert not discord_bot.looks_like_token("")

    server = SimpleNamespace(id="no-token")
    assert discord_bot.manager.status(server).state == "offline"
    discord_bot.set_token(server, "MTIzNDU2Nzg5MDEyMzQ1Njc4.GaBcDe.abcdefghijklmnopqrstuvwxyz")
    # A saved token means the startup task is about to connect: showing
    # "offline" here would look like the bot had already failed.
    assert discord_bot.manager.status(server).state == "connecting"


def test_friendly_error_does_not_include_the_token():
    class LoginFailure(Exception):
        pass

    detail = discord_bot._error_detail(LoginFailure("secret-token-value"))

    assert "secret-token-value" not in detail
    assert "token" in detail.lower()


def test_client_only_uses_default_intents_and_dm_only_slash_command(monkeypatch):
    """The bot must connect without the privileged Message Content intent."""

    class FakeIntents:
        def __init__(self):
            self.message_content = False

        @classmethod
        def default(cls):
            return cls()

    class FakeClient:
        def __init__(self, *, intents):
            self.intents = intents
            self.events = {}
            self.user = SimpleNamespace(name="BreezeBot")

        def event(self, callback):
            self.events[callback.__name__] = callback
            return callback

    trees = []

    class FakeTree:
        def __init__(self, client):
            self.client = client
            self.commands = {}
            self.synced = False
            trees.append(self)

        def command(self, *, name, description):
            def decorator(callback):
                self.commands[name] = callback
                return callback

            return decorator

        async def sync(self):
            self.synced = True

    def allowed_contexts(**values):
        def decorator(callback):
            callback.allowed_contexts = values
            return callback

        return decorator

    def allowed_installs(**values):
        def decorator(callback):
            callback.allowed_installs = values
            return callback

        return decorator

    fake_discord = SimpleNamespace(
        Intents=FakeIntents,
        Client=FakeClient,
        app_commands=SimpleNamespace(
            CommandTree=FakeTree,
            allowed_contexts=allowed_contexts,
            allowed_installs=allowed_installs,
        ),
    )
    monkeypatch.setattr(discord_bot, "discord", fake_discord)

    reported = []
    client = asyncio.run(discord_bot._make_client(
        SimpleNamespace(id="srv"), reported.append))

    assert client.intents.message_content is False
    assert len(trees) == 1
    tree = trees[0]
    command = tree.commands["info"]
    assert command.allowed_contexts == {
        "guilds": False, "dms": True, "private_channels": True}
    assert command.allowed_installs == {"guilds": False, "users": True}

    asyncio.run(client.events["on_ready"]())

    assert tree.synced
    assert client._breeze_synced is True  # pylint: disable=protected-access
    assert [user.name for user in reported] == ["BreezeBot"]


def test_info_data_uses_colored_name_description_and_live_players(monkeypatch):
    server = SimpleNamespace(
        id="srv", is_active=True,
        config=SimpleNamespace(name="§aBreeze"),
        read_properties=lambda: {"motd": "§eHello there"},
    )
    status = SimpleNamespace(known=True, label=lambda: "3 / 20")
    monkeypatch.setattr(discord_bot.players, "status", lambda _id: status)

    data = discord_bot.info_data(server)

    assert data.title == "Breeze"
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
    assert embed.footer == "Managed by Breeze"
