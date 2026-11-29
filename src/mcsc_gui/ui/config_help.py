"""Plain-language explanations for the keys shown in the config editor.

PlayHosting-style help: every value has a tooltip, and selecting a row shows a
longer explanation under the toolbar. Keys that aren't in the table still get a
readable explanation generated from their name, so no row is ever unexplained.
"""

from __future__ import annotations

import re

from mcsc_gui.core.translations import translate as _

# Exact key paths win; plain key names are used as a friendly fallback.
KEY_HELP: dict[str, str] = {
    # server.properties
    "motd": "The message shown under the server name in the multiplayer list. Use & for colors.",
    "server-port": "The TCP port players connect to. It must match the port set in Crafty.",
    "max-players": "Maximum number of players allowed online at the same time.",
    "pvp": "Lets players damage each other. Turn it off for a peaceful/build server.",
    "difficulty": "How hard the world is: peaceful, easy, normal or hard.",
    "gamemode": "The game mode given to new players: survival, creative, adventure or spectator.",
    "level-seed": "The world generation seed. Leave it empty for a random world.",
    "level-type": "The kind of world generated (default, flat, large biomes, abandoned).",
    "spawn-protection": "Radius around spawn where only operators can build. 0 disables it.",
    "view-distance": "How many chunks are sent around each player. Higher values use more RAM and CPU.",
    "simulation-distance": "How far from players mobs and redstone keep working. Lower values save CPU.",
    "online-mode": "Checks player accounts with Mojang. Keep it on for public servers.",
    "allow-flight": "Allows flying without a plugin; may let players bypass anti-cheat checks.",
    "enable-command-block": "Lets command blocks run. Needed only if you use command blocks.",
    "enable-query": "Crafty turns this on to read the online players. See the note above.",
    "query.port": "UDP port used by the Query protocol. Crafty manages it for player tracking.",
    "generate-structures": "Generates villages, temples and other structures in new chunks.",
    "spawn-animals": "Whether animals spawn naturally.",
    "spawn-monsters": "Whether hostile mobs spawn at night or in dark places.",
    "spawn-npcs": "Whether villagers spawn in generated villages.",
    "allow-nether": "Enables travel to and from the Nether.",
    "hardcore": "Hard difficulty with one life; death puts the player in spectator mode.",
    "white-list": "Only players on the whitelist may join. Use the console to manage it.",
    "whitelist": "Only whitelisted players may join. Add names in the Whitelist tab.",
    "enforce-whitelist": "Kicks players who are already online but no longer on the whitelist.",
    "resource-pack": "URL of a resource pack automatically offered to players.",
    "resource-pack-prompt": "Message shown when players are asked to use the resource pack.",
    "require-resource-pack": "Disconnects players who refuse the resource pack.",
    "network-compression-threshold": "Packets larger than this are compressed. -1 disables compression.",
    "max-tick-time": "Milliseconds a tick may take before the server is stopped as unresponsive.",
    "sync-chunk-writes": "Writes chunks synchronously; safer but can cause slowdowns.",
    "use-native-transport": "Uses an optimized networking backend on supported systems.",
    "entity-broadcast-range-percentage": "Scales how far entity updates are sent. Lower values save bandwidth.",
    "prevent-proxy-connections": "Blocks connections through proxies and VPNs.",
    "rate-limit": "Maximum number of messages a player may send before being kicked.",
    "enable-rcon": "Lets remote tools run server commands. Keep it off unless you use a control panel.",
    "rcon.port": "TCP port used by RCON. Keep it private; never expose it to the internet.",
    "rcon.password": "Password RCON clients must enter. Use a long, unique password.",
    "redstone-implementation": "VANILLA matches vanilla redstone. ALT and EIGENCRAFT are faster but can behave differently.",
    # Spigot / Bukkit / Paper
    "settings.allow-end": "Enables the End dimension and its portal.",
    "settings.warn-on-overload": "Warns the console when the server can't keep up with ticks.",
    "settings.bungeecord": "Marks the server as behind a proxy. Only enable with BungeeCord/Velocity.",
    "spawn-limits.monsters": "Maximum number of monsters kept alive by Spigot per world.",
    "spawn-limits.animals": "Maximum number of passive animals kept alive by Spigot.",
    "spawn-limits.water-animals": "Maximum number of water mobs kept alive by Spigot.",
    "bukkit.yml.spawn-limits": "Per-world mob caps handled by Bukkit.",
    "world-settings.default.verbose": "How much detail Paper writes about world-gen optimizations.",
    "world-settings.default.optimized-despawn": "Despawns mobs sooner using Paper's optimized logic.",
    # Fork-specific
    "purpur.yml.use-alternate-despawn-distance": "Purpur's alternative mob despawn distance.",
    "config/purpur-global.yml": "Global Purpur tuning that applies to every world.",
    "config/purpur-world-defaults.yml": "Default Purpur settings applied to each world.",
    "pufferfish.yml": "Pufferfish performance options, mostly related to AI and ticking.",
    "leaves.yml": "Leaves-specific performance and gameplay tweaks.",
    "config/folia-global.yml": "Global Folia settings for its region-based scheduler.",
    "config/folia-world-defaults.yml": "Default Folia settings applied to each region/world.",
    "config/fml.toml": "Forge Mod Loader options (screen, catalog and early loading).",
    "config/forge-common.toml": "Shared Forge settings used by all mods.",
    "config/neoforge-common.toml": "Shared NeoForge settings used by all mods.",
    "config/magma.toml": "Magma-specific options for its Forge + Bukkit bridge.",
    "config/fabric.properties": "Fabric Loader settings such as the entrypoint and game jar path.",
    "quilt.yml": "Quilt Loader options for this server.",
}

# Words used to build a fallback sentence for unknown keys.
_WORD_HELP = {
    "enabled": "Turns this feature on or off.",
    "enable": "Turns this feature on or off.",
    "timeout": "How long the server waits before giving up (in milliseconds unless noted).",
    "limit": "Sets an upper bound; lowering it usually saves resources.",
    "distance": "Controls how far this effect reaches, in blocks or chunks.",
    "range": "Controls how far this effect reaches, in blocks or chunks.",
    "delay": "Sets a waiting time before the action happens.",
    "debug": "Adds extra diagnostic output; useful only while troubleshooting.",
    "cache": "Controls temporary storage used to speed things up.",
    "thread": "Controls how many background workers are used.",
    "spawn": "Controls where or whether entities appear.",
    "chunk": "Relates to the 16x16 blocks sections loaded around players.",
    "tick": "Relates to the server's 20 updates per second.",
    "log": "Controls what is written to the console and log files.",
    "message": "Controls the text shown to players.",
    "port": "The network port used for this service.",
    "compression": "Controls how much network data is compressed.",
}


def _humanize(key: str) -> str:
    text = re.sub(r"\[\d+\]", " item", key)
    text = text.replace("/", " ").replace(".", " ").replace("_", " ").replace("-", " ")
    words = text.split()
    return " ".join(word[:1].upper() + word[1:] for word in words) or key


def description(filename: str, path: str, server_type=None) -> str:
    """Explanation for a config key shown in ``filename``."""
    del server_type  # reserved for fork-specific overrides
    key = path.strip()
    lowered = key.lower()

    for candidate in (
        f"{filename}.{lowered}",
        lowered,
        lowered.rsplit(".", 1)[-1],
    ):
        if candidate in KEY_HELP:
            return _(KEY_HELP[candidate])

    name = _humanize(key)
    words = re.split(r"[^a-z]+", lowered)
    for word in words:
        if word in _WORD_HELP:
            return _("Controls {name}. {hint}", name=name, hint=_( _WORD_HELP[word]))
    return _("Controls {name}. Leave the default unless you know what it changes.", name=name)
