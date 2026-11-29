"""Automatic, allowlisted repair of known-bad server config values before start.

The guided editor used to stringify YAML lists (``str([])`` -> ``"[]"``). Paper
and Purpur try to read those strings as sets of registry keys and crash during
``initializeGlobalConfiguration``. This module repairs that class of damage
before the process is launched: it backs up the file, writes a valid value and
verifies the result. It only touches values that look exactly like a Python
list literal of registry keys, so it never invents settings or deletes config.

No Qt imports: this runs in the asyncio bridge thread.
"""

from __future__ import annotations

import ast
import asyncio
import copy
import datetime
import logging
import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from mcsc_gui.core.notifier import notify_warning
from mcsc_gui.core.translations import translate as _
from mcsc_gui.core.user_settings import DEFAULT_AUTO_CONFIG_FIX, UserSettings

logger = logging.getLogger(__name__)

BACKUP_TAG = "crafty-autofix"
MAX_BACKUPS = 5
_RESOURCE_KEY = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_/.-]+$")
_PLAIN_KEY = re.compile(r"^[a-z0-9_.-]+$")


@dataclass(frozen=True)
class Fix:
    """One repair (or one issue that could not be repaired safely)."""

    filename: str
    message: str
    before: Any = None
    after: Any = None
    backup: Path | None = None
    skipped: bool = False


@dataclass(frozen=True)
class Report:
    """Result of a pre-start repair pass."""

    fixes: tuple[Fix, ...] = ()

    @property
    def applied(self) -> tuple[Fix, ...]:
        return tuple(fix for fix in self.fixes if not fix.skipped)

    @property
    def skipped(self) -> tuple[Fix, ...]:
        return tuple(fix for fix in self.fixes if fix.skipped)

    @property
    def changed(self) -> bool:
        return bool(self.applied)


def _wanted_list(value: Any) -> list[str] | None:
    """Return the list hidden in a stringified/list-wrapped literal, if safe."""
    candidate = value
    if isinstance(candidate, list) and len(candidate) == 1:
        candidate = candidate[0]
    if not isinstance(candidate, str):
        return None
    text = candidate.strip()
    if not (text.startswith("[") and text.endswith("]")):
        return None
    try:
        parsed = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return None
    if not isinstance(parsed, (list, tuple)):
        return None
    items = list(parsed)
    if not all(isinstance(item, str)
               and (_RESOURCE_KEY.match(item) or _PLAIN_KEY.match(item))
               for item in items):
        return None
    return items


def _walk(data: dict[str, Any], prefix: tuple[str, ...] = ()):
    for key, value in data.items():
        path = prefix + (str(key),)
        yield path, value
        if isinstance(value, dict):
            yield from _walk(value, path)


def _set_path(data: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    current = data
    for part in path[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            return
        current = child
    current[path[-1]] = value


def _node_at(root: yaml.Node, path: tuple[str, ...]) -> yaml.Node | None:
    """YAML node at ``path``, used to patch only the broken value token."""
    node = root
    for part in path:
        if not isinstance(node, yaml.MappingNode):
            return None
        # PyYAML's safe_load keeps the last duplicate key: match that choice.
        found = None
        for key, value in node.value:
            if str(key.value) == part:
                found = value
        if found is None:
            return None
        node = found
    return node


def _backup(path: Path) -> Path:
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = path.with_name(f"{path.name}.{BACKUP_TAG}-{stamp}.bak")
    shutil.copy2(path, backup)
    old = sorted(path.parent.glob(f"{path.name}.{BACKUP_TAG}-*.bak"))
    for extra in old[:-MAX_BACKUPS]:
        try:
            extra.unlink()
        except OSError:
            logger.warning("Can't prune old autofix backup %s", extra)
    return backup


def _atomic_write(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".crafty-tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _fix_yaml(path: Path, filename: str) -> tuple[list[Fix], dict[str, Any] | None]:
    """Repair one YAML config by splicing only the broken value tokens.

    ``safe_dump`` would discard every comment in a generated Paper/Purpur file,
    so detection uses ``safe_load`` while the edit uses node marks from
    ``compose``. Replacements run back-to-front to keep offsets valid.
    """
    original = path.read_text(encoding="utf-8")
    if not original.strip():
        backup = _backup(path)
        _atomic_write(path, "{}\n")
        return [Fix(filename, "Rebuilt an empty YAML config", after={}, backup=backup)], {}

    data = yaml.safe_load(original)
    if not isinstance(data, dict):
        return [Fix(filename, "Skipped: YAML root is not a map", skipped=True)], None
    root = yaml.compose(original)
    if not isinstance(root, yaml.MappingNode):
        return [Fix(filename, "Skipped: can't locate YAML values", skipped=True)], None

    fixes: list[Fix] = []
    edits: list[tuple[int, int, str]] = []
    expected = copy.deepcopy(data)
    for key_path, value in list(_walk(data)):
        wanted = _wanted_list(value)
        if wanted is None:
            continue
        node = _node_at(root, key_path)
        if node is None:
            continue
        replacement = yaml.safe_dump(
            wanted, default_flow_style=True, allow_unicode=True).strip()
        edits.append((node.start_mark.index, node.end_mark.index, replacement))
        _set_path(expected, key_path, wanted)
        fixes.append(Fix(
            filename, f"Fixed {'.'.join(key_path)}", before=value, after=wanted))
    if not fixes:
        return [], None

    backup = _backup(path)
    updated = original
    for start, end, replacement in sorted(edits, key=lambda edit: edit[0], reverse=True):
        updated = updated[:start] + replacement + updated[end:]
    _atomic_write(path, updated)
    try:
        check = yaml.safe_load(updated)
        if check != expected:
            raise ValueError("verification failed")
    except (OSError, yaml.YAMLError, ValueError):
        shutil.copy2(backup, path)
        for fix in fixes:
            object.__setattr__(fix, "skipped", True)
        logger.warning("Rolled back autofix of %s after verification failed", path)
        return fixes, None
    for fix in fixes:
        object.__setattr__(fix, "backup", backup)
    return fixes, check


def _fix_properties(path: Path, filename: str, server) -> list[Fix]:
    original = path.read_text(encoding="utf-8")
    kept: list[str] = []
    seen: set[str] = set()
    fixes: list[Fix] = []
    default_port = int(getattr(server.config, "port", 25565))
    for line in original.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "!")):
            kept.append(line)
            continue
        key, separator, value = line.partition("=")
        if not separator:
            kept.append(line)
            continue
        key = key.strip()
        if key in seen:
            fixes.append(Fix(filename, f"Removed duplicate {key}", before=line))
            continue
        seen.add(key)
        if key == "server-port":
            try:
                port = int(value.strip())
            except ValueError:
                port = 0
            if not 1 <= port <= 65535:
                line = f"server-port={default_port}"
                fixes.append(Fix(filename, "Fixed invalid server-port",
                                 before=value, after=str(default_port)))
        kept.append(line)
    if not fixes:
        return []
    updated = "\n".join(kept) + ("\n" if original.endswith("\n") else "")
    backup = _backup(path)
    _atomic_write(path, updated)
    for fix in fixes:
        object.__setattr__(fix, "backup", backup)
    return fixes


def _fix_stale_jars(root: Path, server) -> list[Fix]:
    fixes: list[Fix] = []
    for suffix in (".part", ".tmp"):
        for temporary in sorted(root.glob(f"*{suffix}")):
            target = temporary.with_suffix("")
            name = temporary.name
            if target.suffix.lower() != ".jar":
                continue  # never touch Modrinth's own .modrinth.tmp staging files
            if target.exists():
                temporary.unlink(missing_ok=True)
                fixes.append(Fix(name, "Removed a stale download temp file"))
                continue
            if zipfile.is_zipfile(temporary):
                os.replace(temporary, target)
                fixes.append(Fix(name, "Recovered an interrupted jar download",
                                 after=target.name))
            else:
                temporary.unlink(missing_ok=True)
                fixes.append(Fix(name, "Removed a corrupt download temp file"))
    return fixes


def autofix_enabled() -> bool:
    """False when the user turned automatic config repair off in App Settings."""
    value = UserSettings().user_settings.get("auto_config_fix", DEFAULT_AUTO_CONFIG_FIX)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def repair(server) -> Report:
    """Repair known-bad values in one server. Never raises to the caller."""
    fixes: list[Fix] = []
    root = Path(server.server_dir)
    for filename in server.CONFIG_FILES:
        path = server.config_file_path(filename)
        if not path.is_file():
            continue
        try:
            if path.suffix.lower() in (".yml", ".yaml"):
                repaired, _ = _fix_yaml(path, filename)
                fixes.extend(repaired)
            elif path.suffix.lower() == ".properties":
                fixes.extend(_fix_properties(path, filename, server))
        except (OSError, ValueError, yaml.YAMLError) as exc:
            logger.warning("Autofix skipped %s: %s", path, exc)
            fixes.append(Fix(filename, f"Skipped: {exc}", skipped=True))
    try:
        fixes.extend(_fix_stale_jars(root, server))
    except OSError as exc:
        logger.warning("Autofix skipped stale jar cleanup: %s", exc)
        fixes.append(Fix("server folder", f"Skipped: {exc}", skipped=True))
    for fix in fixes:
        (logger.warning if fix.skipped else logger.info)(
            "[config-autofix] %s: %s", fix.filename, fix.message)
    return Report(tuple(fixes))


async def autofix_before_start(server) -> Report:
    """Run the repair off the event loop and report it without blocking start."""
    if not autofix_enabled():
        return Report()
    try:
        report = await asyncio.to_thread(repair, server)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.exception("Autofix failed for server %s", server.id)
        notify_warning(_("Crafty could not check the server config: {error}",
                         error=str(exc)))
        return Report()
    applied = len(report.applied)
    skipped = len(report.skipped)
    if applied or skipped:
        if applied and skipped:
            message = _("Crafty fixed config issues in {name} before start: {count} "
                        "fixed, {failed} could not be fixed. Backups were saved next "
                        "to the edited files.", count=applied, name=server.config.name,
                        failed=skipped)
        elif applied:
            message = _("Crafty fixed config issues in {name} before start: {count} "
                        "fixed. Backups were saved next to the edited files.",
                        count=applied, name=server.config.name)
        else:
            message = _("Crafty found config issues it could not fix in {name}: "
                        "{count} skipped. See the app log.", count=skipped,
                        name=server.config.name)
        notify_warning(message)
    return report
