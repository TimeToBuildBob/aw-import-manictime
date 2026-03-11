"""Basic tests for aw-import-manictime."""

import sqlite3
import tempfile
from pathlib import Path

from aw_import_manictime import _parse_dt, load_activities


def make_test_db(path: Path) -> None:
    """Create a minimal ManicTime-like SQLite database for testing."""
    conn = sqlite3.connect(path)
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE Ar_Timeline (
            ReportId    INTEGER PRIMARY KEY,
            OwnerId     INTEGER,
            EnvironmentId INTEGER,
            SchemaName  TEXT
        );
        CREATE TABLE Ar_CommonGroup (
            CommonId    INTEGER PRIMARY KEY,
            Name        TEXT
        );
        CREATE TABLE Ar_Activity (
            ActivityId      INTEGER PRIMARY KEY,
            Name            TEXT,
            StartLocalTime  TEXT,
            EndLocalTime    TEXT,
            CommonGroupId   INTEGER,
            ReportId        INTEGER,
            Notes           TEXT,
            IsBillable      INTEGER
        );

        INSERT INTO Ar_Timeline VALUES (1, 1, 1, 'ManicTime/Applications');
        INSERT INTO Ar_Timeline VALUES (2, 1, 1, 'ManicTime/Tags');

        INSERT INTO Ar_CommonGroup VALUES (10, 'Visual Studio Code');
        INSERT INTO Ar_CommonGroup VALUES (11, 'Project Alpha');

        INSERT INTO Ar_Activity VALUES
            (1, 'README.md - vscode', '2024-03-01 09:00:00', '2024-03-01 09:30:00',
             10, 1, NULL, 0);
        INSERT INTO Ar_Activity VALUES
            (2, 'Deep Work', '2024-03-01 09:00:00', '2024-03-01 09:30:00',
             11, 2, 'focus session', 1);
    """)
    conn.commit()
    conn.close()


def test_parse_dt_space() -> None:
    dt = _parse_dt("2024-03-01 09:30:00")
    assert dt.year == 2024
    assert dt.month == 3
    assert dt.hour == 9
    assert dt.minute == 30


def test_parse_dt_t_separator() -> None:
    dt = _parse_dt("2024-03-01T09:30:00")
    assert dt.hour == 9


def test_load_activities() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "ManicTimeCore.db"
        make_test_db(db_path)

        app_events, tag_events = load_activities(db_path)

    assert len(app_events) == 1
    assert app_events[0]["data"]["app"] == "Visual Studio Code"
    assert app_events[0]["data"]["title"] == "README.md - vscode"
    assert app_events[0]["duration"] == 1800.0

    assert len(tag_events) == 1
    assert tag_events[0]["data"]["tag"] == "Deep Work"
    assert tag_events[0]["data"]["project"] == "Project Alpha"
    assert tag_events[0]["data"]["billable"] is True
    assert tag_events[0]["data"]["notes"] == "focus session"
