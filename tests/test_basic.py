"""Tests against the tables as ManicTime 2026.3.3 creates them (only the columns we read)."""

import json
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from aw_import_manictime import app, load_activities
from typer.testing import CliRunner

SCHEMA = """
CREATE TABLE Ar_Timeline (ReportId int not null primary key, SchemaName text not null, EnvironmentId text not null);
CREATE TABLE Ar_Environment (EnvironmentId text not null primary key, DeviceDisplayName text not null, DeviceName text null);
CREATE TABLE Ar_Group (ReportId int not null, GroupId int not null, [Key] text not null, Name text not null, Other text null, primary key (ReportId, GroupId));
CREATE TABLE Ar_Activity (
    ReportId int not null, ActivityId int not null, Name text not null, GroupId int null, GroupListId int null,
    IsBillable int null, StartLocalTime datetime not null, StartUtcTime datetime not null,
    EndLocalTime datetime not null, EndUtcTime datetime not null, Notes text null,
    primary key (ReportId, ActivityId)
);
INSERT INTO Ar_Environment VALUES ('env', 'Office', 'PC');
INSERT INTO Ar_Timeline VALUES (1, 'ManicTime/Tags', 'env'), (2, 'ManicTime/ComputerUsage', 'env'),
    (3, 'ManicTime/Applications', 'env'), (4, 'ManicTime/Documents', 'env');
INSERT INTO Ar_Group VALUES (2, 1, 'ManicTime/Active', 'Aktiv', '{"name":"Aktiv"}'), (2, 2, 'ManicTime/Away', 'Abwesend', null),
    (3, 1, 'notepad.exe;microsoft windows', 'Editor', '{"fileName":"notepad.exe","name":"Editor"}'),
    (3, 2, 'old', 'Old program', '{"name":"Old program"}'), (4, 1, 'a.txt', 'a.txt', null);
"""

ACTIVITY = """INSERT INTO Ar_Activity
    (ReportId, ActivityId, Name, GroupId, GroupListId, IsBillable, Notes,
     StartLocalTime, StartUtcTime, EndLocalTime, EndUtcTime)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


def add(
    db: Path, report: int, id: int, name: str, group: int | None, end_utc: str, start="14:00:00", **tag
) -> None:
    """An activity that began at 09:00 in New York, which is 14:00 UTC."""
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM Ar_Activity WHERE ReportId = ? AND ActivityId = ?", (report, id))
        conn.execute(
            ACTIVITY,
            (report, id, name, group, tag.get("list"), tag.get("billable"), tag.get("notes"),
             "2026-12-01 09:00:00", f"2026-12-01 {start}", "2026-12-01 09:30:00", end_utc),
        )  # fmt: skip


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "ManicTimeReports.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA)
    add(path, 1, 1, "Client A, Design", None, "2026-12-01 14:30:00", list=1, billable=1, notes="draft")
    add(path, 2, 1, "Aktiv", 1, "2026-12-01 14:30:00")
    add(path, 2, 2, "Abwesend", 2, "2026-12-01 14:30:00")
    add(path, 3, 1, "a.txt - Notepad", 1, "2026-12-01 14:30:00.25")
    add(path, 4, 1, "a.txt", 1, "2026-12-01 14:30:00")
    return path


def test_times_are_utc_and_every_timeline_is_read(db: Path) -> None:
    timelines = load_activities(db)
    assert {k[1] for k in timelines} == {
        "ManicTime/Applications",
        "ManicTime/ComputerUsage",
        "ManicTime/Tags",
    }

    (window,) = timelines["PC", "ManicTime/Applications"]
    assert window == {
        "timestamp": "2026-12-01T14:00:00+00:00",
        "duration": 1800.25,
        "data": {"app": "notepad.exe", "title": "a.txt - Notepad"},
    }


def test_program_without_a_file_name(db: Path) -> None:
    add(db, 3, 1, "x", 2, "2026-12-01 14:30:00")
    add(db, 3, 2, "y", None, "2026-12-01 14:30:00")
    apps = [e["data"]["app"] for e in load_activities(db)["PC", "ManicTime/Applications"]]
    assert sorted(apps) == ["Old program", "unknown"]


def test_computer_usage_in_any_language(db: Path) -> None:
    usage = load_activities(db)["PC", "ManicTime/ComputerUsage"]
    assert [e["data"]["status"] for e in usage] == ["not-afk", "afk"]


def test_tags_have_no_group(db: Path) -> None:
    (tag,) = load_activities(db)["PC", "ManicTime/Tags"]
    assert tag["data"] == {"title": "Client A, Design", "notes": "draft", "billable": True}


@pytest.fixture
def server():
    """The four requests of the ActivityWatch API that the importer uses."""
    buckets: dict[str, dict] = {}

    class Handler(BaseHTTPRequestHandler):
        def answer(self, status: int, body=None) -> None:
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            name, *rest = self.path.removeprefix("/api/0/buckets/").split("/")
            if rest:
                events = buckets[name]["events"]
                events += [
                    {"id": i, **e} for i, e in enumerate(body, 1 + max((e["id"] for e in events), default=0))
                ]
            elif name in buckets:
                return self.answer(304)
            else:
                buckets[name] = {**body, "events": []}
            self.answer(200)

        def do_GET(self) -> None:
            self.answer(200, buckets[self.path.split("/")[4]]["events"])

        def do_DELETE(self) -> None:
            _, _, _, _, name, _, id = self.path.split("/")
            buckets[name]["events"] = [e for e in buckets[name]["events"] if e["id"] != int(id)]
            self.answer(200)

        def log_message(self, *args) -> None:
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/api", buckets
    httpd.shutdown()


def run(*args: str):
    return CliRunner().invoke(app, args)


def test_the_activity_page_finds_the_device(db: Path, server) -> None:
    url, buckets = server
    assert run("import-data", str(db), "--aw-url", url).exit_code == 0
    assert {(b["type"], b["hostname"]) for b in buckets.values()} == {
        ("currentwindow", "PC-manictime"),
        ("afkstatus", "PC-manictime"),
        ("manictime.tag", "PC-manictime"),
    }


def test_importing_again_adds_only_what_is_new(db: Path, server) -> None:
    url, buckets = server
    run("import-data", str(db), "--aw-url", url)
    add(db, 3, 1, "a.txt - Notepad", 1, "2026-12-01 14:45:00")  # was still going on
    result = run("import-data", str(db), "--aw-url", url)
    assert "ManicTime/Tags on PC: 1 events, 0 added, 0 outdated" in " ".join(result.output.split())
    (window,) = buckets["aw-import-manictime-window_PC-manictime"]["events"]
    assert window["duration"] == 2700


def test_importing_again_follows_corrections(db: Path, server) -> None:
    url, buckets = server
    end = "2026-12-01 16:00:00"
    for id, start in (
        (1, "13:00:00"),
        (2, "14:00:00"),
        (3, "14:00:00"),
        (4, "15:00:00.1239"),
        (5, "15:30:00"),
    ):
        add(db, 1, id, f"tag {id}", None, end, start)
    add(db, 2, 3, "Aktiv", 1, end, "15:40:00")
    run("import-data", str(db), "--aw-url", url)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "DELETE FROM Ar_Activity WHERE ReportId = 1 AND ActivityId = 1"
        )  # before the rest: stays
        conn.execute("DELETE FROM Ar_Activity WHERE ReportId = 1 AND ActivityId IN (3, 5)")
    add(db, 1, 2, "renamed", None, end)
    run("import-data", str(db), "--aw-url", url)
    (tags,) = [b["events"] for b in buckets.values() if b["type"] == "manictime.tag"]
    assert sorted(e["data"]["title"] for e in tags) == ["renamed", "tag 1", "tag 4"]


def test_an_older_timeline_does_not_make_another_one_lose_history(db: Path, server) -> None:
    url, buckets = server
    with sqlite3.connect(db) as conn:  # a tag from before everything else
        conn.execute(ACTIVITY, (1, 2, "old tag", None, None, None, None,
                                "2026-11-01 10:00:00", "2026-11-01 15:00:00",
                                "2026-11-01 10:30:00", "2026-11-01 15:30:00"))  # fmt: skip
    run("import-data", str(db), "--aw-url", url)
    (window,) = [b for b in buckets.values() if b["type"] == "currentwindow"]
    window["events"].append(  # imported earlier, since gone from ManicTime's Applications
        {"id": 99, "timestamp": "2026-11-15T10:00:00+00:00", "duration": 60, "data": {"app": "old"}}
    )
    result = run("import-data", str(db), "--aw-url", url)
    assert result.exit_code == 0
    assert [e["id"] for e in window["events"]].count(99) == 1


def test_odd_names(db: Path, server) -> None:
    url, buckets = server
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE Ar_Environment SET DeviceName = 'My PC #1/B'")
    add(db, 3, 1, "[/home/me] vim", 1, "2026-12-01 14:30:00")
    assert "[/home/me] vim" in run("preview", str(db)).output
    assert run("import-data", str(db), "--aw-url", url).exit_code == 0
    (host,) = {b["hostname"] for b in buckets.values()}
    assert re.fullmatch(r"My-PC-1-B-[0-9a-f]{8}-manictime", host)


def titles(buckets: dict) -> dict[str, list[str]]:
    """The window titles of every device."""
    return {
        b["hostname"]: [e["data"]["title"] for e in b["events"]]
        for b in buckets.values()
        if b["type"] == "currentwindow"
    }


def test_similar_device_names_in_one_database_stay_apart(db: Path, server) -> None:
    url, buckets = server
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            UPDATE Ar_Environment SET DeviceName = 'Laptop 1';
            INSERT INTO Ar_Environment VALUES ('env2', 'Other', 'Laptop-1'), ('env3', 'Third', 'Laptop#1');
            INSERT INTO Ar_Timeline VALUES (5, 'ManicTime/Applications', 'env2'), (6, 'ManicTime/Applications', 'env3');
        """)
    add(db, 5, 1, "second", None, "2026-12-01 14:30:00")
    add(db, 6, 1, "third", None, "2026-12-01 14:30:00")
    for _ in range(2):
        assert run("import-data", str(db), "--aw-url", url).exit_code == 0
        assert sorted(titles(buckets).values()) == [["a.txt - Notepad"], ["second"], ["third"]]
    assert titles(buckets)["Laptop-1-manictime"] == ["second"]  # a name that needs no change keeps its bucket


@pytest.mark.parametrize("names", [("Laptop 1", "Laptop-1"), ("Laptop-1", "Laptop 1"), ("PC", "PC ")])
def test_similar_device_names_in_two_databases_stay_apart(db: Path, server, names) -> None:
    url, buckets = server
    other = db.with_name("other.db")
    other.write_bytes(db.read_bytes())
    add(other, 3, 1, "other computer", 1, "2026-12-01 14:30:00")
    for path, name in zip((db, other), names):
        with sqlite3.connect(path) as conn:
            conn.execute("UPDATE Ar_Environment SET DeviceName = ?", (name,))
    for path in (db, other, db):
        assert run("import-data", str(path), "--aw-url", url).exit_code == 0
    assert sorted(titles(buckets).values()) == [["a.txt - Notepad"], ["other computer"]]


def test_buckets_of_the_first_version_are_left_alone(db: Path, server) -> None:
    url, buckets = server
    for name in ("applications", "tags"):
        buckets[f"aw-import-manictime_{name}"] = {
            "type": f"manictime.{name}",
            "hostname": "imported",
            "events": [{"id": 1, "timestamp": "2026-12-01T14:10:00+00:00", "duration": 60, "data": {}}],
        }
    before = json.dumps(buckets)
    assert run("import-data", str(db), "--aw-url", url).exit_code == 0
    assert json.dumps({k: buckets[k] for k in json.loads(before)}) == before
    assert len(buckets) == 5


@pytest.mark.parametrize("name", ["", "ManicTimeCore.db", "ManicTimeReports.db"])
def test_the_folder_or_either_database_will_do(db: Path, name: str) -> None:
    (db.parent / "ManicTimeCore.db").touch()
    assert run("preview", str(db.parent / name)).exit_code == 0


def test_no_traceback_for_a_wrong_file(tmp_path: Path) -> None:
    wrong = tmp_path / "other.db"
    sqlite3.connect(wrong).execute("CREATE TABLE a (b)")
    for path in (wrong, tmp_path / "missing.db"):
        result = run("preview", str(path))
        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit)
