import gzip
import os
from types import SimpleNamespace

from mcsc_gui.core import logs


def test_list_log_files_is_newest_first_and_reads_rotated_logs(tmp_path):
    app_dir = tmp_path / "app-logs"
    app_dir.mkdir()
    old = app_dir / "logs_2026-11-28.log"
    old.write_text("old\n", encoding="utf-8")
    new = app_dir / "logs_2026-11-29.log"
    new.write_text("first\nsecond\nthird\n", encoding="utf-8")
    os.utime(old, (1000, 1000))
    os.utime(new, (2000, 2000))

    server_dir = tmp_path / "server"
    (server_dir / "logs").mkdir(parents=True)
    latest = server_dir / "logs" / "latest.log"
    latest.write_text("a\nb\n", encoding="utf-8")
    rotated = server_dir / "logs" / "2026-11-28-1.log.gz"
    with gzip.open(rotated, "wt", encoding="utf-8") as handle:
        handle.write("gz line\n")
    os.utime(latest, (3000, 3000))
    os.utime(rotated, (1500, 1500))
    server = SimpleNamespace(server_dir=server_dir,
                             config=SimpleNamespace(name="Alpha"))

    files = logs.list_log_files([server], log_dir=app_dir)

    assert [item.name for item in files] == [
        "latest.log", "logs_2026-11-29.log", "2026-11-28-1.log.gz",
        "logs_2026-11-28.log",
    ]
    assert [item.source for item in files] == [
        "Alpha", "Crafty", "Alpha", "Crafty",
    ]
    assert files[1].read_lines() == ["third", "second", "first"]
    assert files[2].read_lines() == ["gz line"]


def test_list_log_files_accepts_an_empty_missing_directory(tmp_path):
    assert logs.list_log_files([], log_dir=tmp_path / "missing") == []
