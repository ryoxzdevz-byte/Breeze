"""Pre-start repair of config values that the guided editor used to stringify."""

import json
import zipfile
from pathlib import Path

import yaml

from mcsc import PaperServer, ServerConfig, ServerType

from mcsc_gui.core import config_autofix as autofix
from mcsc_gui.core import server_manager as sm
from mcsc_gui.core import user_settings
from mcsc_gui.core.notifier import set_notifier


class Recorder:
    def __init__(self):
        self.messages = []

    def info(self, message):
        self.messages.append(("info", message))

    def success(self, message):
        self.messages.append(("success", message))

    def warning(self, message):
        self.messages.append(("warning", message))

    def error(self, message):
        self.messages.append(("error", message))


def make_server(tmp_path: Path) -> PaperServer:
    folder = tmp_path / "srv"
    folder.mkdir(parents=True, exist_ok=True)
    return PaperServer(ServerConfig(
        "Test", "1.21.4", ServerType.PAPER, ram_gb=2, id="srv", path=folder))


def global_config(server: PaperServer) -> Path:
    path = server.config_file_path("config/paper-global.yml")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def test_setting_round_trips_as_a_boolean():
    assert "auto_config_fix" in user_settings.KNOWN_SETTINGS
    assert user_settings.TYPES_CONVERTION["auto_config_fix"]("false") is False
    assert user_settings.TYPES_CONVERTION["auto_config_fix"]("true") is True


def test_repairs_stringified_registry_lists_and_keeps_comments(tmp_path):
    server = make_server(tmp_path)
    path = global_config(server)
    original = (
        "# Purpur global config\n"
        "unsupported-settings:\n"
        "  oversized-item-component-sanitizer:\n"
        "    dont-sanitize: '[]' # keep me\n"
        "anticheat:\n"
        "  obfuscation:\n"
        "    items:\n"
        "      model-overrides:\n"
        "        'minecraft:elytra':\n"
        "          dont-obfuscate: '[''minecraft:damage'']'\n"
        "      all-models:\n"
        "        dont-obfuscate: '[''minecraft:lodestone_tracker'']'\n"
        "misc:\n"
        "  redstone-implementation: VANILLA\n"
    )
    path.write_text(original, encoding="utf-8")

    report = autofix.repair(server)
    assert len(report.applied) == 3
    assert not report.skipped
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert data["unsupported-settings"]["oversized-item-component-sanitizer"][
        "dont-sanitize"] == []
    assert data["anticheat"]["obfuscation"]["items"]["model-overrides"][
        "minecraft:elytra"]["dont-obfuscate"] == ["minecraft:damage"]
    assert data["anticheat"]["obfuscation"]["items"]["all-models"][
        "dont-obfuscate"] == ["minecraft:lodestone_tracker"]
    assert data["misc"]["redstone-implementation"] == "VANILLA"

    updated = path.read_text(encoding="utf-8")
    assert updated.startswith("# Purpur global config\n")
    assert "# keep me" in updated

    backups = list(path.parent.glob(f"{path.name}.{autofix.BACKUP_TAG}-*.bak"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == original

    # A second start is a no-op: no rewrite, no extra backup, no user report.
    assert not autofix.repair(server).changed
    assert len(list(path.parent.glob(f"{path.name}.{autofix.BACKUP_TAG}-*.bak"))) == 1


def test_unknown_values_are_never_rewritten(tmp_path):
    server = make_server(tmp_path)
    path = global_config(server)
    original = "a: '[''not a registry key'']'\nb: [1, 2]\nc: plain text\nd: 4\n"
    path.write_text(original, encoding="utf-8")

    assert not autofix.repair(server).fixes
    assert path.read_text(encoding="utf-8") == original
    assert not list(path.parent.glob(f"{path.name}.{autofix.BACKUP_TAG}-*.bak"))


def test_duplicate_keys_and_invalid_port_are_repaired(tmp_path):
    server = make_server(tmp_path)
    path = server.config_file_path("server.properties")
    path.write_text(
        "# header\nserver-port=abc\nmotd=Hello\nserver-port=25566\n", encoding="utf-8")

    report = autofix.repair(server)
    assert len(report.applied) == 2
    assert path.read_text(encoding="utf-8") == (
        "# header\nserver-port=25565\nmotd=Hello\n")
    assert any(fix.filename == "server.properties" for fix in report.applied)
    assert not autofix.repair(server).changed


def test_empty_yaml_is_normalized_and_stale_jar_is_recovered(tmp_path):
    server = make_server(tmp_path)
    config = global_config(server)
    config.write_text("", encoding="utf-8")
    incomplete = server.server_dir / "server.jar.part"
    with zipfile.ZipFile(incomplete, "w") as archive:
        archive.writestr("version.json", "{}")

    report = autofix.repair(server)
    assert len(report.applied) == 2
    assert yaml.safe_load(config.read_text(encoding="utf-8")) == {}
    assert (server.server_dir / "server.jar").exists()
    assert not incomplete.exists()


def build_settings(tmp_path: Path, *, enabled: bool, monkeypatch) -> None:
    settings = tmp_path / "user_settings.json"
    settings.write_text(json.dumps({"auto_config_fix": enabled}), encoding="utf-8")
    monkeypatch.setattr(user_settings, "USER_SETTINGS_PATH", str(settings))


async def test_autofix_notifies_once_and_can_be_disabled(tmp_path, monkeypatch):
    server = make_server(tmp_path)
    path = global_config(server)
    broken = "unsupported-settings:\n  list: '[''minecraft:damage'']'\n"
    recorder = Recorder()
    set_notifier(recorder)
    try:
        build_settings(tmp_path, enabled=True, monkeypatch=monkeypatch)
        path.write_text(broken, encoding="utf-8")
        report = await autofix.autofix_before_start(server)
        assert len(report.applied) == 1
        assert len(recorder.messages) == 1
        assert recorder.messages[0][0] == "warning"
        assert "Crafty fixed config issues in Test before start: 1 fixed" in \
            recorder.messages[0][1]
        assert "minecraft:damage" in path.read_text(encoding="utf-8")

        recorder.messages.clear()
        build_settings(tmp_path, enabled=False, monkeypatch=monkeypatch)
        path.write_text(broken, encoding="utf-8")
        assert not (await autofix.autofix_before_start(server)).changed
        assert not recorder.messages
        assert path.read_text(encoding="utf-8") == broken
    finally:
        set_notifier(None)


async def test_autofix_failure_does_not_break_start(tmp_path, monkeypatch):
    server = make_server(tmp_path)
    recorder = Recorder()
    set_notifier(recorder)

    def broken_repair(_server):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(autofix, "repair", broken_repair)
    try:
        build_settings(tmp_path, enabled=True, monkeypatch=monkeypatch)
        report = await autofix.autofix_before_start(server)
        assert not report.fixes
        assert len(recorder.messages) == 1
        assert "could not check the server config" in recorder.messages[0][1]
    finally:
        set_notifier(None)


async def test_start_server_runs_autofix_before_launch(tmp_path, monkeypatch):
    server = make_server(tmp_path)
    calls = []

    async def fake_autofix(target):
        calls.append(("fix", target.id))

    async def fake_start():
        calls.append(("start", server.id))

    async def fake_tunnel(_server):
        return None

    monkeypatch.setattr(sm, "effective_backup_policy", lambda _server: "never")
    monkeypatch.setattr(sm, "player_tracking_enabled", lambda _server: False)
    monkeypatch.setattr(autofix, "autofix_before_start", fake_autofix)
    monkeypatch.setattr(sm._craftip(), "start_tunnel", fake_tunnel)  # pylint: disable=protected-access
    monkeypatch.setattr(server, "start", fake_start)

    await sm.start_server(server)
    assert calls == [("fix", server.id), ("start", server.id)]
