"""Optional per-server Discord bot for Crafty.

The bot is started with the app (including tray-only/``--background`` starts)
for every server that has an encrypted token in its app preferences. It is
DM-only: it is not invited to Discord servers and only answers private
conversations, where an ``info`` command shows a live embed with
Start/Stop/Restart buttons. Only the account that DMs the bot can control the
local server while the host is on.

``discord.py`` is imported lazily: installs without it simply log a warning and
keep the rest of the app unchanged.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from dataclasses import dataclass
from typing import Any

from mcsc import MinecraftServer

from mcsc_gui.core import players, secure_store, server_manager as sm
from mcsc_gui.core.translations import translate as _

try:  # optional runtime dependency, declared in pyproject.toml
    import discord
except ImportError:  # pragma: no cover - exercised only in minimal installs
    discord = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

TOKEN_PREF = "discord_bot_token"
INFO_IMAGE_URL = ("https://raw.githubusercontent.com/ryoxzdevz-byte/crafty/"
                  "main/assets/screenshots/dashboard.png")

# Minecraft color codes -> Discord embed color int (same palette as the MOTD editor)
_MC_COLORS: dict[str, int] = {
    "0": 0x000000, "1": 0x0000AA, "2": 0x00AA00, "3": 0x00AAAA,
    "4": 0xAA0000, "5": 0xAA00AA, "6": 0xFFAA00, "7": 0xAAAAAA,
    "8": 0x555555, "9": 0x5555FF, "a": 0x55FF55, "b": 0x55FFFF,
    "c": 0xFF5555, "d": 0xFF55FF, "e": 0xFFFF55, "f": 0xFFFFFF,
}


# ------------------------------------------------------------------ token store

def get_token(server: MinecraftServer) -> str | None:
    """Return the decrypted token, or ``None`` when absent/unusable."""
    blob = sm.prefs.get(server.id, TOKEN_PREF)
    if not blob:
        return None
    try:
        return secure_store.decrypt(str(blob))
    except Exception:  # pylint: disable=broad-exception-caught
        logger.warning("Can't decrypt Discord token for server %s", server.id, exc_info=True)
        return None


def set_token(server: MinecraftServer, token: str | None) -> None:
    """Store the token encrypted, or remove it when ``token`` is empty."""
    token = (token or "").strip()
    if token:
        sm.prefs.set(server.id, TOKEN_PREF, secure_store.encrypt(token))
    else:
        sm.prefs.set(server.id, TOKEN_PREF, None)


def has_token(server: MinecraftServer) -> bool:
    return bool(sm.prefs.get(server.id, TOKEN_PREF))


# ------------------------------------------------------------------ embed data

@dataclass(frozen=True)
class InfoData:
    """Toolkit-free description of the ``info`` embed."""

    title: str
    description: str
    state: str
    players: str
    color: int


def strip_colors(value: str) -> tuple[str, int | None]:
    """Remove Minecraft color codes, returning text and the first color."""
    text = str(value or "")
    cleaned: list[str] = []
    color: int | None = None
    index = 0
    while index < len(text):
        if (text[index] in "&§" and index + 1 < len(text)
                and text[index + 1].lower() in _MC_COLORS):
            if color is None:
                color = _MC_COLORS[text[index + 1].lower()]
            index += 2
            continue
        cleaned.append(text[index])
        index += 1
    return "".join(cleaned).strip(), color


def _properties(server: MinecraftServer) -> dict[str, str]:
    try:
        values = server.read_properties()
    except (OSError, ValueError):
        return {}
    return {str(key): str(value) for key, value in (values or {}).items()}


def info_data(server: MinecraftServer) -> InfoData:
    """Build the live content shown by ``info`` and by the control buttons."""
    name, name_color = strip_colors(server.config.name)
    motd, _motd_color = strip_colors(_properties(server).get("motd", ""))
    active = server.is_active
    status = players.status(server.id)
    count = status.label() if status.known else "–"
    return InfoData(
        title=name or server.config.name,
        description=motd or _("No description set."),
        state=_("Online") if active else _("Offline"),
        players=count if active else _("Offline"),
        color=name_color if name_color is not None else (
            0x57F287 if active else 0xED4245),
    )


def build_embed(server: MinecraftServer, module: Any = None) -> Any | None:
    """Create the Discord embed, or ``None`` when discord.py isn't installed."""
    api = module or discord
    if api is None:
        return None
    data = info_data(server)
    embed = api.Embed(title=data.title, description=data.description, color=data.color)
    embed.set_image(url=INFO_IMAGE_URL)
    embed.add_field(name=_("Status"), value=data.state, inline=True)
    embed.add_field(name=_("Players"), value=data.players, inline=True)
    embed.set_footer(text=_("Managed by Crafty"))
    return embed


def build_controls(server: MinecraftServer, module: Any = None) -> Any | None:
    """View with Start/Stop and Restart buttons bound to this server."""
    api = module or discord
    if api is None:
        return None
    view = api.ui.View(timeout=None)
    toggle = api.ui.Button(
        label="Stop" if sm.can_stop(server) else "Start",
        style=api.ButtonStyle.danger if sm.can_stop(server) else api.ButtonStyle.success,
        custom_id=f"crafty:{server.id}:toggle")
    restart = api.ui.Button(
        label="Restart", style=api.ButtonStyle.secondary,
        custom_id=f"crafty:{server.id}:restart")

    async def refresh(interaction: Any) -> None:
        toggle.label = "Stop" if sm.can_stop(server) else "Start"
        toggle.style = (api.ButtonStyle.danger if toggle.label == "Stop"
                        else api.ButtonStyle.success)
        await interaction.edit(embed=build_embed(server, api), view=view)

    async def toggle_callback(interaction: Any) -> None:
        await interaction.response.defer(thinking=False)
        if sm.can_stop(server):
            await sm.stop_server(server)
        elif sm.can_start(server):
            await sm.start_server(server)
        else:
            await interaction.followup.send(
                _("The server is busy. Try again in a moment."), ephemeral=True)
            return
        await refresh(interaction)

    async def restart_callback(interaction: Any) -> None:
        await interaction.response.defer(thinking=False)
        if sm.can_restart(server):
            await sm.restart_server(server)
        elif sm.can_start(server):
            await sm.start_server(server)
        else:
            await interaction.followup.send(
                _("The server is busy. Try again in a moment."), ephemeral=True)
            return
        await refresh(interaction)

    toggle.callback = toggle_callback
    restart.callback = restart_callback
    view.add_item(toggle)
    view.add_item(restart)
    return view


# ------------------------------------------------------------------ bot client

async def _make_client(server: MinecraftServer) -> Any:
    """Create a DM-only client with a slash command, ``!info`` and the control view."""
    api = discord
    intents = api.Intents.default()
    intents.message_content = True
    client = api.Client(intents=intents)
    tree = api.app_commands.CommandTree(client)

    async def send_info(target: Any) -> None:
        await target.send(embed=build_embed(server), view=build_controls(server))

    async def info_command(interaction: Any) -> None:  # pylint: disable=unused-variable
        if interaction.guild is not None:
            await interaction.response.send_message(
                _("Use this command in a private message with the bot."), ephemeral=True)
            return
        await interaction.response.send_message(
            embed=build_embed(server), view=build_controls(server))

    # Register the command for user installs in DMs only. The decorators exist
    # since discord.py 2.5; older versions keep working without them.
    app_commands = api.app_commands
    if hasattr(app_commands, "allowed_contexts"):
        info_command = app_commands.allowed_contexts(
            guilds=False, dms=True, private_channels=True)(info_command)
    if hasattr(app_commands, "allowed_installs"):
        info_command = app_commands.allowed_installs(
            guilds=False, users=True)(info_command)
    tree.command(name="info", description=_("Show the server status and controls"))(
        info_command)

    @client.event
    async def on_ready() -> None:  # pylint: disable=unused-variable
        logger.info("Discord bot online for server %s", server.id)
        # The bot is user-installed, so only global commands are needed. Global
        # sync can take a while to appear in Discord.
        try:
            await tree.sync()
            client._crafty_synced = True  # pylint: disable=protected-access
        except Exception:  # pylint: disable=broad-exception-caught
            logger.warning("Can't sync Discord commands for %s", server.id,
                           exc_info=True)

    @client.event
    async def on_message(message: Any) -> None:  # pylint: disable=unused-variable
        if message.author == client.user or message.author.bot:
            return
        # DM-only: ignore everything posted in a server channel.
        if message.guild is not None:
            return
        if message.content.strip().lower() == "!info":
            await send_info(message.channel)

    return client


async def _run_client(server: MinecraftServer, token: str, client: Any) -> None:
    try:
        await client.start(token)
    except asyncio.CancelledError:
        raise
    except Exception as e:  # pylint: disable=broad-exception-caught
        # Never log the token: Discord exceptions can contain the login payload.
        logger.warning("Discord bot for server %s stopped: %s", server.id,
                       type(e).__name__)
    finally:
        try:
            await client.close()
        except Exception:  # pylint: disable=broad-exception-caught
            pass


# ------------------------------------------------------------------ lifecycle

@dataclass
class _BotEntry:
    fingerprint: str
    task: asyncio.Task
    client: Any


class BotManager:
    """Owns one long-lived bot task per server token."""

    def __init__(self) -> None:
        self._entries: dict[str, _BotEntry] = {}
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _event(self) -> asyncio.Event:
        loop = asyncio.get_running_loop()
        if self._loop is not loop or self._stop_event is None:
            self._loop = loop
            self._stop_event = asyncio.Event()
        return self._stop_event

    async def start(self, server: MinecraftServer) -> None:
        """Start (or restart after a token change) the bot for one server."""
        if discord is None:
            logger.warning("discord.py is not installed: the Discord bot is disabled")
            return
        token = get_token(server)
        if not token:
            await self.stop(server)
            return
        fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()
        current = self._entries.get(server.id)
        if current is not None and current.fingerprint == fingerprint and not current.task.done():
            return
        if current is not None:
            await self.stop(server)

        # The real client is created inside the task so a bad token can't break
        # the whole startup path. ``_make_client`` is awaited there too.
        async def run() -> None:
            try:
                client = await _make_client(server)
            except Exception:  # pylint: disable=broad-exception-caught
                logger.warning("Can't build the Discord bot for %s", server.id,
                               exc_info=True)
                return
            entry = self._entries.get(server.id)
            if entry is None:  # stopped while the client was being built
                await client.close()
                return
            entry.client = client
            logger.info("Starting Discord bot for server %s", server.id)
            await _run_client(server, token, client)

        task = asyncio.create_task(run(), name=f"crafty-discord-{server.id}")
        self._entries[server.id] = _BotEntry(fingerprint, task, None)

    async def stop(self, server: MinecraftServer) -> None:
        entry = self._entries.pop(server.id, None)
        if entry is None:
            return
        entry.task.cancel()
        try:
            await entry.task
        except (asyncio.CancelledError, Exception):  # pylint: disable=broad-exception-caught
            pass
        if entry.client is not None:
            try:
                await entry.client.close()
            except Exception:  # pylint: disable=broad-exception-caught
                pass

    async def reload(self, server: MinecraftServer) -> None:
        await self.stop(server)
        await self.start(server)

    async def run(self) -> None:
        """App-scoped task: keep every configured bot online until shutdown."""
        event = self._event()
        event.clear()
        for server in sm.get_servers():
            await self.start(server)
        try:
            await event.wait()
        finally:
            await self.stop_all()

    async def stop_all(self) -> None:
        event = self._stop_event
        if event is not None:
            event.set()
        for server_id in list(self._entries):
            server = sm.find_server(server_id)
            if server is not None:
                await self.stop(server)


manager = BotManager()
