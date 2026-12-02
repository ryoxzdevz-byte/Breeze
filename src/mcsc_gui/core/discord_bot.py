"""Optional per-server Discord bot for Breeze.

The bot is started with the app (including tray-only/``--background`` starts)
for every server that has an encrypted token in its app preferences. It is
DM-only: it is not invited to Discord servers and only answers private
conversations, where the ``/info`` slash command shows a live embed with
Start/Stop/Restart buttons. Only the account that DMs the bot can control the
local server while the host is on.

Only the default intents are requested: the bot must connect even when the
privileged Message Content intent is disabled in the Developer Portal. Slash
commands are therefore the only remote interface.

``discord.py`` is imported lazily: installs without it simply log a warning and
keep the rest of the app unchanged.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Callable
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
    embed.set_footer(text=_("Managed by Breeze"))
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

def looks_like_token(token: str) -> bool:
    """Cheap sanity check for a pasted bot token (Discord uses three parts)."""
    parts = (token or "").strip().split(".")
    return len(parts) == 3 and all(len(part) >= 6 for part in parts)


def _error_detail(error: BaseException) -> str:
    """A friendly, token-free explanation for a failed bot connection."""
    name = type(error).__name__
    if name == "LoginFailure":
        return _("Discord rejected the token. Copy it again from the Developer Portal.")
    if name == "PrivilegedIntentsRequired":
        return _("Enable the required intent in the Discord Developer Portal.")
    if isinstance(error, OSError):
        return _("Network error while connecting to Discord.")
    return _("Bot stopped ({error}).", error=name)


async def _make_client(server: MinecraftServer,
                       on_online: Callable[[Any], None] | None = None,
                       on_synced: Callable[[], None] | None = None,
                       on_sync_failed: Callable[[], None] | None = None) -> Any:
    """Create a DM-only client with the ``/info`` command and the control view."""
    api = discord
    # Default intents only: message content is privileged and would keep the
    # bot offline when it is not enabled in the Developer Portal.
    client = api.Client(intents=api.Intents.default())
    tree = api.app_commands.CommandTree(client)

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
        # The bot is DM-only: drop any guild it was invited to before the rename
        # or by mistake, so it never answers in a server channel.
        for guild in list(getattr(client, "guilds", [])):
            try:
                await guild.leave()
                logger.info("Left guild %s: this bot is DM-only", getattr(guild, "id", "?"))
            except Exception:  # pylint: disable=broad-exception-caught
                logger.debug("Can't leave guild %s", getattr(guild, "id", "?"), exc_info=True)
        if on_online is not None:
            try:
                on_online(client.user)
            except Exception:  # pylint: disable=broad-exception-caught
                logger.debug("Can't report the Discord bot status", exc_info=True)
        # The bot is user-installed, so only global commands are needed. Global
        # sync can be slow; retry so a transient failure doesn't leave the DM
        # without /info until the next restart.
        for attempt in range(3):
            try:
                await tree.sync()
                client._breeze_synced = True  # pylint: disable=protected-access
                if on_synced is not None:
                    on_synced()
                return
            except Exception:  # pylint: disable=broad-exception-caught
                logger.warning("Can't sync Discord commands for %s (attempt %s)",
                               server.id, attempt + 1, exc_info=True)
                if attempt < 2:
                    await asyncio.sleep(5 * (attempt + 1))
        if on_sync_failed is not None:
            on_sync_failed()

    @client.event
    async def on_guild_join(guild: Any) -> None:  # pylint: disable=unused-variable
        logger.info("Leaving guild %s: this bot is DM-only", getattr(guild, "id", "?"))
        try:
            await guild.leave()
        except Exception:  # pylint: disable=broad-exception-caught
            logger.debug("Can't leave guild %s", getattr(guild, "id", "?"), exc_info=True)

    return client


# ------------------------------------------------------------------ lifecycle

@dataclass(frozen=True)
class BotStatus:
    """What the settings page shows next to the token field."""

    state: str          # offline | connecting | online | error
    detail: str = ""
    commands: str = "unknown"   # unknown | syncing | ready | failed


@dataclass
class _BotEntry:
    fingerprint: str
    task: asyncio.Task
    client: Any = None


# Errors that a retry can't fix: the token or the app configuration is wrong.
_FATAL_ERRORS = {"LoginFailure", "PrivilegedIntentsRequired"}


class BotManager:
    """Owns one long-lived bot task per server token."""

    def __init__(self) -> None:
        self._entries: dict[str, _BotEntry] = {}
        self._status: dict[str, BotStatus] = {}
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def _event(self) -> asyncio.Event:
        loop = asyncio.get_running_loop()
        if self._loop is not loop or self._stop_event is None:
            self._loop = loop
            self._stop_event = asyncio.Event()
        return self._stop_event

    def status(self, server: MinecraftServer) -> BotStatus:
        """Current bot state for the settings page (never starts anything)."""
        if not has_token(server):
            return BotStatus("offline", _("No token saved."))
        known = self._status.get(server.id)
        if known is not None:
            return known
        # The token exists and the app is running: the startup task is about to
        # start this bot. Saying "offline" here would look like a failure.
        return BotStatus("connecting", _("Starting the bot…"))

    def _set_status(self, server_id: str, state: str, detail: str = "",
                    commands: str | None = None) -> None:
        current = self._status.get(server_id)
        if commands is None:
            commands = current.commands if current is not None else "unknown"
        self._status[server_id] = BotStatus(state, detail, commands)

    async def start(self, server: MinecraftServer) -> None:
        """Start (or restart after a token change) the bot for one server."""
        if discord is None:
            logger.warning("discord.py is not installed: the Discord bot is disabled")
            self._set_status(server.id, "error", _("discord.py is not installed."))
            return
        token = get_token(server)
        if not token:
            await self.stop(server)
            self._set_status(
                server.id, "offline",
                _("The saved token can't be decrypted.") if has_token(server)
                else _("No token saved."))
            return
        if not looks_like_token(token):
            await self.stop(server)
            self._set_status(
                server.id, "error",
                _("The token format looks wrong. Copy the bot token again."))
            return
        fingerprint = hashlib.sha256(token.encode("utf-8")).hexdigest()
        current = self._entries.get(server.id)
        if current is not None and current.fingerprint == fingerprint and not current.task.done():
            return
        if current is not None:
            await self.stop(server)

        self._set_status(server.id, "connecting", _("Connecting to Discord…"),
                         commands="syncing")

        def report_online(user: Any) -> None:
            name = getattr(user, "name", None) or getattr(user, "display_name", "") or ""
            self._set_status(server.id, "online", str(name), commands="syncing")

        def report_synced() -> None:
            current_status = self._status.get(server.id)
            name = current_status.detail if current_status is not None else ""
            self._set_status(server.id, "online", name, commands="ready")

        def report_sync_failed() -> None:
            current_status = self._status.get(server.id)
            name = current_status.detail if current_status is not None else ""
            self._set_status(server.id, "online", name, commands="failed")

        # The client is created inside the task so a bad token can't break the
        # whole startup path. Network failures are retried with a backoff.
        async def run() -> None:
            delay = 5
            while True:
                try:
                    client = await _make_client(
                        server, report_online, report_synced, report_sync_failed)
                except Exception as e:  # pylint: disable=broad-exception-caught
                    logger.warning("Can't build the Discord bot for %s", server.id,
                                   exc_info=True)
                    self._set_status(server.id, "error", _error_detail(e))
                    return
                entry = self._entries.get(server.id)
                if entry is None:  # stopped while the client was being built
                    await client.close()
                    return
                entry.client = client
                logger.info("Starting Discord bot for server %s", server.id)
                try:
                    await client.start(token)
                    self._set_status(server.id, "offline", _("Bot stopped."))
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # pylint: disable=broad-exception-caught
                    # Never log the token: Discord exceptions can contain the
                    # login payload.
                    logger.warning("Discord bot for server %s stopped: %s",
                                   server.id, type(e).__name__)
                    if type(e).__name__ in _FATAL_ERRORS:
                        self._set_status(server.id, "error", _error_detail(e))
                        return
                    self._set_status(server.id, "connecting",
                                     _("Connection lost. Retrying…"))
                finally:
                    try:
                        await client.close()
                    except Exception:  # pylint: disable=broad-exception-caught
                        pass
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

        task = asyncio.create_task(run(), name=f"crafty-discord-{server.id}")
        self._entries[server.id] = _BotEntry(fingerprint, task)

    async def stop(self, server: MinecraftServer) -> None:
        entry = self._entries.pop(server.id, None)
        self._status.pop(server.id, None)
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
