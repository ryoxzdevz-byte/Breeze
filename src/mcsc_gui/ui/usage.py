"""Recent resource usage samples per server, for the detail page sparklines."""

from __future__ import annotations

from collections import deque

from mcsc import MinecraftServer, ResourceUsage

HISTORY_SIZE = 60


import re

# Paper/Spigot: "TPS from last 1m, 5m, 15m: 20.0, 20.0, 20.0"
_TPS_RE = re.compile(r"TPS from last 1m, 5m, 15m:\s*([*]?\d+(?:\.\d+)?)", re.IGNORECASE)
# Spark and Forge/NeoForge: "TPS: 20.0", "Mean TPS: 20.000"
_TPS_COLON_RE = re.compile(r"\bTPS\b\s*[:=]\s*([*]?\d+(?:\.\d+)?)", re.IGNORECASE)
# Forge: "Mean tick time: 12.345 ms", Spigot: "MSPT: 12.3"
_MSPT_RE = re.compile(r"\b(?:MSPT|mean tick time)\b\s*[:=]\s*([*]?\d+(?:\.\d+)?)",
                      re.IGNORECASE)
# Vanilla /tick query: "Average time per tick: 1.234 ms"
_AVG_TICK_RE = re.compile(r"Average time per tick:\s*([*]?\d+(?:\.\d+)?)\s*ms",
                          re.IGNORECASE)
# Vanilla /tick query: "Target tick rate: 20.0 per second"
_TICK_RATE_RE = re.compile(r"Target tick rate:\s*([*]?\d+(?:\.\d+)?)", re.IGNORECASE)


class UsageHistory:
    """Keeps the last :data:`HISTORY_SIZE` samples of each server (UI thread only)."""

    def __init__(self, size: int = HISTORY_SIZE) -> None:
        self._size = size
        self._samples: dict[str, deque[ResourceUsage]] = {}
        self._players: dict[str, deque[float]] = {}
        self._tps: dict[str, deque[float]] = {}
        self._mspt: dict[str, deque[float]] = {}
        self._last_tps: dict[str, float] = {}
        self._last_mspt: dict[str, float] = {}

    def sample(self, server: MinecraftServer, players: int | None = None) -> ResourceUsage:
        """Read ``server.monitor.usage`` and store it (only while the server is active).

        ``players`` (online count, ``None`` = unknown) is stored with it, for the
        Players tile sparkline.
        """
        usage = server.monitor.usage
        if server.is_active:
            self._samples.setdefault(server.id, deque(maxlen=self._size)).append(usage)
            self._players.setdefault(server.id, deque(maxlen=self._size)).append(
                float(players or 0))
        return usage

    def get(self, server_id: str) -> list[ResourceUsage]:
        return list(self._samples.get(server_id, ()))

    def series(self, server_id: str, field: str) -> list[float]:
        if field == "players":
            return list(self._players.get(server_id, ()))
        if field == "tps":
            return list(self._tps.get(server_id, ()))
        if field == "mspt":
            return list(self._mspt.get(server_id, ()))
        return [getattr(u, field) for u in self._samples.get(server_id, ())]

    def observe_output(self, server_id: str, lines: list[str]) -> float | None:
        """Read a TPS/tick line from new output (newest first). Returns the TPS."""
        for raw in reversed(lines):
            line = str(raw)
            m = _TPS_RE.search(line) or _TPS_COLON_RE.search(line)
            if m:
                try:
                    tps = min(20.0, max(0.0, float(m.group(1).replace("*", ""))))
                except ValueError:
                    continue
                self._last_tps[server_id] = tps
                self._tps.setdefault(server_id, deque(maxlen=self._size)).append(tps)
                # Forge/NeoForge print both values on the same line
                mspt = _MSPT_RE.search(line)
                if mspt:
                    try:
                        ms = float(mspt.group(1).replace("*", ""))
                    except ValueError:
                        pass
                    else:
                        self._last_mspt[server_id] = ms
                        self._mspt.setdefault(
                            server_id, deque(maxlen=self._size)).append(ms)
                return tps
            tick_rate = _TICK_RATE_RE.search(line)
            if tick_rate:
                try:
                    tps = min(20.0, max(0.0, float(tick_rate.group(1).replace("*", ""))))
                except ValueError:
                    continue
                self._last_tps[server_id] = tps
                self._tps.setdefault(server_id, deque(maxlen=self._size)).append(tps)
                return tps
            mspt = _AVG_TICK_RE.search(line) or _MSPT_RE.search(line)
            if mspt:
                try:
                    ms = float(mspt.group(1).replace("*", ""))
                    tps = min(20.0, max(0.0, 1000.0 / ms)) if ms > 0 else 20.0
                except ValueError:
                    continue
                self._last_tps[server_id] = tps
                self._last_mspt[server_id] = ms
                self._tps.setdefault(server_id, deque(maxlen=self._size)).append(tps)
                self._mspt.setdefault(server_id, deque(maxlen=self._size)).append(ms)
                return tps
        return None

    def latest_tps(self, server_id: str) -> float | None:
        return self._last_tps.get(server_id)

    def latest_mspt(self, server_id: str) -> float | None:
        return self._last_mspt.get(server_id)

    def reset(self, server_id: str) -> None:
        self._samples.pop(server_id, None)
        self._players.pop(server_id, None)
        self._tps.pop(server_id, None)
        self._mspt.pop(server_id, None)
        self._last_tps.pop(server_id, None)
        self._last_mspt.pop(server_id, None)


usage_history = UsageHistory()
