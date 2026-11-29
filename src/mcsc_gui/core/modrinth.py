"""Modrinth browser for server plugins and mods.

The app keeps its own UI: this module only provides the search, version and
install operations used by the Mods and Plugins pages. Downloads are verified
with the SHA-512 hash published by Modrinth before they are added to the server.

A project is returned only when it has a real file for the server's Minecraft
version *and* loader. A Purpur server will therefore never offer a plugin that
only publishes a Folia build, for example.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

import requests

from mcsc import MinecraftServer, ServerType
from mcsc.download import download_file
from mcsc.exceptions import DownloadError

API_BASE = "https://api.modrinth.com/v2"
USER_AGENT = "ryoxzdevz-byte/crafty/3.4.0 (CraftIP fusion)"

# Sidecar marker written next to an addon when the user asks to uninstall it.
# The jar/zip itself is left alone until the server next starts or stops.
PENDING_SUFFIX = ".crafty-remove"

MODDED_TYPES = frozenset({
    ServerType.FORGE,
    ServerType.FABRIC,
    ServerType.NEOFORGE,
    ServerType.QUILT,
    ServerType.MOHIST,
    ServerType.MAGMA,
})

# Mohist and Magma run both Forge mods and Bukkit plugins.
HYBRID_TYPES = frozenset({ServerType.MOHIST, ServerType.MAGMA})

MOD_LOADERS: dict[ServerType, tuple[str, ...]] = {
    ServerType.FORGE: ("forge",),
    ServerType.FABRIC: ("fabric",),
    ServerType.NEOFORGE: ("neoforge",),
    ServerType.QUILT: ("quilt",),
    ServerType.MOHIST: ("forge",),
    ServerType.MAGMA: ("forge",),
}

# Modrinth has no loader tag for Pufferfish/Leaves: they are Paper-compatible.
PLUGIN_LOADERS: dict[ServerType, tuple[str, ...]] = {
    ServerType.PAPER: ("paper",),
    ServerType.PURPUR: ("purpur", "paper"),
    ServerType.PUFFERFISH: ("paper",),
    ServerType.LEAVES: ("paper",),
    ServerType.FOLIA: ("folia",),
    ServerType.SPIGOT: ("spigot",),
    ServerType.CRAFTBUKKIT: ("bukkit",),
    ServerType.MOHIST: ("bukkit",),
    ServerType.MAGMA: ("bukkit",),
}


@dataclass(frozen=True)
class AddonVersion:
    """One installable file from a Modrinth project."""

    id: str
    name: str
    version_number: str
    game_version: str
    loader: str
    file_name: str
    download_url: str
    sha512: str | None = None
    kind: str = ""


@dataclass(frozen=True)
class AddonResult:
    """One project returned by a Modrinth search."""

    id: str
    title: str
    description: str
    downloads: int = 0
    project_type: str = ""
    icon_url: str | None = None
    kind: str = ""
    compatible_versions: tuple[AddonVersion, ...] = ()
    image_url: str | None = None  # featured gallery image, preferred over icon_url


@dataclass(frozen=True)
class InstalledAddon:
    """A plugin/mod file already present in the server folder."""

    file_name: str
    size: int
    path: Path


def _server_type(server_type: int | ServerType | str) -> ServerType:
    if isinstance(server_type, ServerType):
        return server_type
    if isinstance(server_type, int):
        return ServerType(server_type)
    return ServerType[server_type.upper()]


def supports_mods(server_type: int | ServerType | str) -> bool:
    """True for modded servers (mods/), false for plugin servers (plugins/)."""
    return _server_type(server_type) in MODDED_TYPES


def project_kind(server_type: int | ServerType | str) -> str:
    """Default Modrinth project type to search for a server fork."""
    return "mod" if supports_mods(server_type) else "plugin"


def available_kinds(server_type: int | ServerType | str) -> tuple[str, ...]:
    """Kinds this fork can actually load, in display order."""
    kind = _server_type(server_type)
    if kind in HYBRID_TYPES:
        return ("plugin", "mod")
    if kind == ServerType.VANILLA:
        return ()  # a vanilla server can't load plugins or mods
    return (project_kind(kind),)


def loaders_for(server_type: int | ServerType | str, kind: str | None = None) -> tuple[str, ...]:
    """Modrinth loader ids compatible with ``server_type`` for ``kind``."""
    kind = kind or project_kind(server_type)
    table = MOD_LOADERS if kind == "mod" else PLUGIN_LOADERS
    return table.get(_server_type(server_type), ())


def loader_for(server_type: int | ServerType | str, kind: str | None = None) -> str:
    """Primary Modrinth loader id (kept for callers that expect one string)."""
    loaders = loaders_for(server_type, kind)
    return loaders[0] if loaders else ""


def addon_dir(server_type: int | ServerType | str, server_dir: Path,
              kind: str | None = None) -> Path:
    """Folder where ``server_type`` loads plugins or mods."""
    kind = kind or project_kind(server_type)
    return Path(server_dir) / ("mods" if kind == "mod" else "plugins")


def describe_kind(server_type: int | ServerType | str) -> str:
    """Short label for the fork and the kind it loads."""
    return f"{_server_type(server_type).label} · {project_kind(server_type)}"


def _get_json(endpoint: str, params: dict | None = None, *, timeout: float) -> object:
    headers = {"User-Agent": USER_AGENT}
    try:
        response = requests.get(
            f"{API_BASE}/{endpoint.lstrip('/')}", params=params, headers=headers,
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as e:
        raise DownloadError(f"Can't load data from Modrinth: {e}") from e


def _array(values: list[str]) -> str:
    """Modrinth expects JSON-encoded arrays in query parameters."""
    return json.dumps(values)


def _gallery_image(hit: dict) -> str | None:
    """First URL in a search hit's ``featured_gallery`` (string or object items)."""
    gallery = hit.get("featured_gallery")
    if not isinstance(gallery, list):
        return None
    for item in gallery:
        if isinstance(item, str) and item:
            return item
        if isinstance(item, dict):
            url = item.get("url") or item.get("image_url")
            if isinstance(url, str) and url:
                return url
    return None


def _facets(kind: str, version: str, loaders: tuple[str, ...]) -> str:
    facets: list[list[str]] = [[f"project_type:{kind}"]]
    if version:
        facets.append([f"versions:{version}"])
    if loaders:
        facets.append([f"categories:{loader}" for loader in loaders])
    return _array(facets)


def search(query: str, server_type: int | ServerType | str, version: str, *,
           limit: int = 20, timeout: float = 15, kind: str | None = None,
           popular: bool = False) -> list[AddonResult]:
    """Search plugins/mods that really have a file for this server."""
    kind = kind or project_kind(server_type)
    loaders = loaders_for(server_type, kind)
    if not loaders:
        return []

    params: dict = {
        "limit": max(1, min(limit, 100)),
        "index": "downloads" if popular or not query else "relevance",
        "facets": _facets(kind, version, loaders),
    }
    if query:
        params["query"] = query

    payload = _get_json("search", params, timeout=timeout)
    hits = payload.get("hits", []) if isinstance(payload, dict) else []
    found: list[AddonResult] = []
    for hit in hits if isinstance(hits, list) else []:
        if not isinstance(hit, dict):
            continue
        project_id = str(hit.get("project_id") or "")
        if not project_id:
            continue
        found.append(AddonResult(
            id=project_id,
            title=str(hit.get("title") or project_id),
            description=str(hit.get("description") or ""),
            downloads=int(hit.get("downloads") or 0),
            project_type=str(hit.get("project_type") or kind),
            icon_url=hit.get("icon_url") or None,
            kind=kind,
            image_url=_gallery_image(hit),
        ))

    # Search facets are project-wide: check the actual version files before
    # showing a project. The fetch runs in parallel so the page stays quick.
    compatible: list[AddonResult] = []
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(found)))) as pool:
        futures = {
            pool.submit(versions, result.id, server_type, version, kind=kind,
                        timeout=timeout): result
            for result in found
        }
        for future, result in futures.items():
            try:
                found_versions = future.result()
            except DownloadError:
                continue
            if found_versions:
                compatible.append(replace(result, compatible_versions=tuple(found_versions)))
    return compatible


def popular(server_type: int | ServerType | str, version: str, *,
            limit: int = 12, timeout: float = 15,
            kind: str | None = None) -> list[AddonResult]:
    """Most downloaded compatible projects, shown without a search query."""
    return search("", server_type, version, limit=limit, timeout=timeout,
                  kind=kind, popular=True)


def versions(project_id: str, server_type: int | ServerType | str, version: str, *,
             timeout: float = 15, kind: str | None = None) -> list[AddonVersion]:
    """Installable versions of ``project_id`` for the server loader/version."""
    kind = kind or project_kind(server_type)
    allowed = loaders_for(server_type, kind)
    if not allowed:
        return []
    params: dict = {"loaders": _array(list(allowed))}
    if version:
        params["game_versions"] = _array([version])
    payload = _get_json(f"project/{project_id}/version", params, timeout=timeout)
    if not isinstance(payload, list):
        raise DownloadError("Invalid versions response from Modrinth")

    result: list[AddonVersion] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        game_versions = [str(v) for v in item.get("game_versions", [])]
        if version and version not in game_versions:
            continue
        item_loaders = [str(v) for v in item.get("loaders", [])]
        if not any(loader in allowed for loader in item_loaders):
            continue
        files = [f for f in item.get("files", []) if isinstance(f, dict) and f.get("url")]
        if not files:
            continue
        file = next((f for f in files if f.get("primary")), files[0])
        hashes = file.get("hashes") if isinstance(file, dict) else None
        result.append(AddonVersion(
            id=str(item.get("id") or ""),
            name=str(item.get("name") or "Version"),
            version_number=str(item.get("version_number") or ""),
            game_version=", ".join(game_versions),
            loader=", ".join(item_loaders),
            file_name=str(file.get("filename") or "addon.jar"),
            download_url=str(file["url"]),
            sha512=str(hashes.get("sha512")) if isinstance(hashes, dict) and hashes.get("sha512") else None,
            kind=kind,
        ))
    return result


def _sanitize_file_name(name: str) -> str:
    cleaned = "".join("_" if c in '\\/:*?"<>|' else c for c in name).strip()
    return cleaned or "addon.jar"


def _sha512(path: Path) -> str:
    digest = hashlib.sha512()
    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install(server: MinecraftServer, addon: AddonVersion, *, timeout: float = 30) -> Path:
    """Download one addon into the server's plugins/mods folder, verifying its hash."""
    folder = addon_dir(server.config.server_type, server.server_dir, addon.kind or None)
    folder.mkdir(parents=True, exist_ok=True)
    name = _sanitize_file_name(addon.file_name)
    if not name.lower().endswith((".jar", ".zip")):
        name += ".jar"
    target = folder / name
    tmp = target.with_name(target.name + ".modrinth.tmp")
    try:
        download_file(addon.download_url, tmp, timeout=timeout)
        if addon.sha512 and not hmac.compare_digest(
                addon.sha512.lower(), _sha512(tmp)):
            raise DownloadError(f"SHA-512 mismatch for {name}; the file was not installed")
        # Re-installing cancels a previous deferred uninstall.
        target.with_name(target.name + PENDING_SUFFIX).unlink(missing_ok=True)
        os.replace(tmp, target)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    return target


def _target_path(addon: Path | InstalledAddon) -> Path:
    """Accept either an :class:`InstalledAddon` or its path in the queue helpers."""
    return Path(addon.path if isinstance(addon, InstalledAddon) else addon)


def _marker_for(path: Path) -> Path:
    return path.with_name(path.name + PENDING_SUFFIX)


def queue_uninstall(server: MinecraftServer, addon: Path | InstalledAddon) -> Path:
    """Mark an installed file for removal without touching the jar/zip itself."""
    target = _target_path(addon)
    marker = _marker_for(target)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(target.name, encoding="utf-8")
    return marker


def is_pending(path: Path | str) -> bool:
    """True when a deferred-uninstall marker sits next to ``path``."""
    return _marker_for(Path(path)).exists()


def flush_uninstalls(server: MinecraftServer) -> list[Path]:
    """Delete all queued addons (and their markers) in ``plugins/`` and ``mods/``.

    Missing files and filesystem errors are ignored so a server can always
    start or stop; the processed target paths are returned.
    """
    removed: list[Path] = []
    for kind in ("plugin", "mod"):
        folder = addon_dir(server.config.server_type, server.server_dir, kind)
        if not folder.is_dir():
            continue
        try:
            markers = list(folder.glob(f"*{PENDING_SUFFIX}"))
        except OSError:
            continue
        for marker in markers:
            name = marker.name
            if not name.endswith(PENDING_SUFFIX):
                continue
            target = marker.with_name(name[:-len(PENDING_SUFFIX)])
            try:
                if target.suffix.lower() in {".jar", ".zip"}:
                    target.unlink(missing_ok=True)
                marker.unlink(missing_ok=True)
            except OSError:
                continue
            removed.append(target)
    return removed


def installed(server: MinecraftServer, kind: str | None = None) -> list[InstalledAddon]:
    """Plugin/mod files already in the server folder, sorted by name."""
    folder = addon_dir(server.config.server_type, server.server_dir, kind)
    if not folder.is_dir():
        return []
    result = []
    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in {".jar", ".zip"} and not is_pending(path):
            result.append(InstalledAddon(path.name, path.stat().st_size, path))
    return sorted(result, key=lambda addon: addon.file_name.lower())
