"""Grouped ``server.properties`` settings shown on the server Settings page.

The keys here are a safe, Play-Hosting-style subset of the vanilla properties
file. Crafty-managed keys (``enable-query`` / ``query.port``) are deliberately
absent: they are rewritten at every start while player tracking is on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Source strings: translate() is applied when the page is built, so a language
# change at runtime is picked up without reloading this module.
BOOL = "bool"
INT = "int"
TEXT = "text"
CHOICE = "choice"


@dataclass(frozen=True)
class SettingSpec:
    """One editable ``server.properties`` key and its vanilla default."""

    key: str
    label: str
    kind: str
    default: Any
    choices: tuple[str, ...] = ()
    minimum: int | None = None
    maximum: int | None = None

    def parse(self, raw: Any) -> Any:
        """Value of the right type for the control (fallback: vanilla default)."""
        if self.kind == BOOL:
            text = str(raw).strip().lower()
            if text in ("true", "1", "yes", "on"):
                return True
            if text in ("false", "0", "no", "off"):
                return False
            return bool(self.default)
        if self.kind == INT:
            try:
                value = int(str(raw).strip())
            except (TypeError, ValueError):
                value = int(self.default)
            if self.minimum is not None:
                value = max(self.minimum, value)
            if self.maximum is not None:
                value = min(self.maximum, value)
            return value
        if self.kind == CHOICE:
            text = str(raw).strip()
            return text or str(self.default)
        return str(raw) if raw is not None else ""

    def as_property(self, value: Any) -> str:
        """Write back the exact string format used in ``server.properties``."""
        if self.kind == BOOL:
            return "true" if value else "false"
        if self.kind == INT:
            return str(int(value))
        return str(value)


@dataclass(frozen=True)
class SettingGroup:
    """A card of related properties."""

    title: str
    specs: tuple[SettingSpec, ...]


GROUPS: tuple[SettingGroup, ...] = (
    SettingGroup("MOB", (
        SettingSpec("spawn-animals", "Spawn animals", BOOL, True),
        SettingSpec("spawn-monsters", "Spawn monsters", BOOL, True),
        SettingSpec("spawn-npcs", "Spawn NPCs", BOOL, True),
        SettingSpec("entity-broadcast-range-percentage", "Entity broadcast range (%)",
                    INT, 100, minimum=0, maximum=1000),
    )),
    SettingGroup("TICK", (
        SettingSpec("max-tick-time", "Max tick time (ms)", INT, 60000,
                    minimum=0, maximum=2_000_000_000),
    )),
    SettingGroup("REDSTONE", (
        SettingSpec("simulation-distance", "Simulation distance", INT, 10,
                    minimum=0, maximum=32),
    )),
    SettingGroup("WORLD", (
        SettingSpec("difficulty", "Difficulty", CHOICE, "easy",
                    choices=("peaceful", "easy", "normal", "hard")),
        SettingSpec("gamemode", "Game mode", CHOICE, "survival",
                    choices=("survival", "creative", "adventure", "spectator")),
        SettingSpec("level-seed", "Level seed", TEXT, ""),
        SettingSpec("generate-structures", "Generate structures", BOOL, True),
        SettingSpec("allow-nether", "Allow Nether", BOOL, True),
        SettingSpec("spawn-protection", "Spawn protection", INT, 16,
                    minimum=0, maximum=1000),
        SettingSpec("view-distance", "View distance", INT, 10, minimum=1, maximum=32),
        SettingSpec("hardcore", "Hardcore", BOOL, False),
        SettingSpec("enable-command-block", "Enable command block", BOOL, False),
    )),
    SettingGroup("PLAYERS", (
        SettingSpec("motd", "MOTD", TEXT, "A Minecraft Server"),
        SettingSpec("max-players", "Max players", INT, 20, minimum=1, maximum=1000),
        SettingSpec("pvp", "PvP", BOOL, True),
        SettingSpec("online-mode", "Online mode", BOOL, True),
        SettingSpec("allow-flight", "Allow flight", BOOL, False),
        SettingSpec("white-list", "White list", BOOL, False),
        SettingSpec("enforce-whitelist", "Enforce whitelist", BOOL, False),
        SettingSpec("resource-pack", "Resource pack URL", TEXT, ""),
        SettingSpec("require-resource-pack", "Require resource pack", BOOL, False),
        SettingSpec("network-compression-threshold", "Network compression threshold",
                    INT, 256, minimum=-1, maximum=100000),
    )),
)


def default_values() -> dict[str, Any]:
    """Typed vanilla defaults, keyed by property name."""
    return {spec.key: spec.default for group in GROUPS for spec in group.specs}
