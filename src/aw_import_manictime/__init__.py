"""Import ManicTime's history into ActivityWatch.

ManicTime for Windows keeps two databases in %LOCALAPPDATA%\\Finkit\\ManicTime.
The readable one is ManicTimeReports.db; ManicTimeCore.db holds the same history
in an internal format. Three of its timelines are imported:

  - ManicTime/Applications:  the program in front and its window title
  - ManicTime/ComputerUsage: active, away, locked, off
  - ManicTime/Tags:          time the person tagged by hand
"""

import hashlib
import json
import os
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

app = typer.Typer(help="Import ManicTime's history into ActivityWatch")
console = Console()

AW_API = "http://localhost:5600/api"
REPORTS_DB = "ManicTimeReports.db"
CHUNK = 5000

# ManicTime timeline -> (name in the bucket ID, bucket type).
# The first two types are those of aw-watcher-window and aw-watcher-afk: the
# Activity page shows a device only if it has both.
TIMELINES = {
    "ManicTime/Applications": ("window", "currentwindow"),
    "ManicTime/ComputerUsage": ("afk", "afkstatus"),
    "ManicTime/Tags": ("tags", "manictime.tag"),
}

# Tags belong to a list of groups, not to one group, so the group is optional.
QUERY_ACTIVITIES = """
SELECT
    a.Name,
    a.StartUtcTime,
    a.EndUtcTime,
    a.Notes,
    COALESCE(a.IsBillable, 0) AS IsBillable,
    g.Name                    AS GroupName,
    g.[Key]                   AS GroupKey,
    g.Other                   AS GroupOther,
    t.SchemaName,
    COALESCE(e.DeviceName, e.DeviceDisplayName, 'computer') AS Device
FROM Ar_Activity a
JOIN Ar_Timeline t         ON t.ReportId = a.ReportId
LEFT JOIN Ar_Group g       ON g.ReportId = a.ReportId AND g.GroupId = a.GroupId
LEFT JOIN Ar_Environment e ON e.EnvironmentId = t.EnvironmentId
WHERE t.SchemaName IN ('ManicTime/Applications', 'ManicTime/ComputerUsage', 'ManicTime/Tags')
ORDER BY a.StartUtcTime
"""


def _parse_time(value: str) -> datetime:
    """A time in UTC, cut to milliseconds: aw-server keeps no more than that."""
    time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if time.tzinfo is None:
        time = time.replace(tzinfo=timezone.utc)
    return time.replace(microsecond=time.microsecond // 1000 * 1000)


def _device_id(name: str) -> str:
    """The device's name as it can stand in a host name and a bucket ID.

    aw-server-rust refuses host names with spaces; "/" and "#" break the URL. A name
    that had to change gets a code made from the original. Otherwise "Laptop 1" and
    "Laptop-1" would share a bucket, and importing one would delete the other's events.
    """
    name = name.strip() or "computer"
    safe = re.sub(r"[^\w.-]+", "-", name)
    if safe == name:
        return name
    return f"{safe}-{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def _event_data(row: sqlite3.Row) -> dict:
    name = row["Name"].strip()
    group = (row["GroupName"] or "").strip()
    if row["SchemaName"] == "ManicTime/Applications":
        # The file name, such as chrome.exe, is what aw-watcher-window records on
        # Windows, so old and new time count as the same program.
        file_name = json.loads(row["GroupOther"] or "{}").get("fileName")
        return {"app": file_name or group or "unknown", "title": name}
    if row["SchemaName"] == "ManicTime/ComputerUsage":
        active = row["GroupKey"] == "ManicTime/Active"
        return {"status": "not-afk" if active else "afk"}
    return {
        "title": name,
        "notes": (row["Notes"] or "").strip(),
        "billable": bool(row["IsBillable"]),
    }


def load_activities(db_path: Path) -> dict[tuple[str, str], list[dict]]:
    """Read the events of every timeline, by (device, timeline)."""
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(QUERY_ACTIVITIES).fetchall()
    finally:
        conn.close()

    timelines = defaultdict(list)
    for row in rows:
        start = _parse_time(row["StartUtcTime"])
        duration = (_parse_time(row["EndUtcTime"]) - start).total_seconds()
        if duration > 0:
            timelines[_device_id(row["Device"]), row["SchemaName"]].append(
                {
                    "timestamp": start.isoformat(),
                    "duration": duration,
                    "data": _event_data(row),
                }
            )
    return dict(timelines)


def _format_duration(seconds: float) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m}m" if h else f"{m}m {s}s"


def _find_db(db_file: Path | None) -> Path:
    """The database to read: the given one, or ManicTime's own on this computer."""
    path = db_file or (Path(os.environ.get("LOCALAPPDATA", ".")) / "Finkit" / "ManicTime" / REPORTS_DB)
    if path.is_dir():
        path = path / REPORTS_DB
    if path.name == "ManicTimeCore.db":
        path = path.with_name(REPORTS_DB)
    if not path.is_file():
        console.print(
            f"[red]Database not found: {path}[/red]\n"
            "ManicTime usually keeps it in %LOCALAPPDATA%\\Finkit\\ManicTime; if yours is "
            "elsewhere, add that folder to the command. If the folder has only "
            "ManicTimeCore.db, start ManicTime: it writes the other file again."
        )
        raise typer.Exit(1)
    return path


def _load(db_file: Path | None) -> dict[tuple[str, str], list[dict]]:
    path = _find_db(db_file)
    try:
        timelines = load_activities(path)
    except sqlite3.Error as e:
        console.print(f"[red]Cannot read {path} as a ManicTime database: {e}[/red]")
        raise typer.Exit(1)
    if not timelines:
        console.print(f"[yellow]{path} has no recorded activities.[/yellow]")
        raise typer.Exit(1)
    return timelines


def _key(event: dict) -> tuple[datetime, float, str]:
    data = json.dumps(event["data"], sort_keys=True)
    return _parse_time(event["timestamp"]), round(event["duration"], 2), data


def _import_timeline(
    aw_url: str,
    bucket: str,
    bucket_type: str,
    host: str,
    events: list[dict],
    span: tuple[datetime, datetime],
) -> tuple[int, int]:
    """Make the bucket equal to ManicTime's timeline within the time its database covers.

    Returns how many events were added and removed. Events from before or after
    that time stay, so a shortened ManicTime database takes nothing away.
    """
    url = f"{aw_url}/0/buckets/{bucket}"
    body = {"client": "aw-import-manictime", "type": bucket_type, "hostname": host}
    resp = requests.post(url, json=body, timeout=10)
    if resp.status_code != 304:  # 304: the bucket exists
        resp.raise_for_status()

    resp = requests.get(f"{url}/events", params={"limit": -1}, timeout=300)
    resp.raise_for_status()
    first, last = span
    stored = defaultdict(list)
    for event in resp.json():
        if first <= _parse_time(event["timestamp"]) <= last:
            stored[_key(event)].append(event["id"])

    new = []
    for event in events:
        same = stored[_key(event)]
        if same:
            same.pop()
        else:
            new.append(event)
    outdated = [id for ids in stored.values() for id in ids]

    for i in range(0, len(new), CHUNK):
        requests.post(f"{url}/events", json=new[i : i + CHUNK], timeout=300).raise_for_status()
    for id in outdated:
        requests.delete(f"{url}/events/{id}", timeout=10).raise_for_status()
    return len(new), len(outdated)


def _span(events: list[dict]) -> tuple[datetime, datetime]:
    starts = [_parse_time(e["timestamp"]) for e in events]
    return min(starts), max(starts)


@app.command()
def preview(
    db_file: Path = typer.Argument(None, help=f"Path to {REPORTS_DB}"),
    json_out: bool = typer.Option(False, "--json", help="Print all events as JSON"),
    limit: int = typer.Option(20, "--limit", help="Rows per timeline"),
) -> None:
    """Show what would be imported, without importing it."""
    timelines = _load(db_file)
    if json_out:
        print(json.dumps({f"{d}: {s}": ev for (d, s), ev in timelines.items()}, indent=2))
        return
    for (device, schema), events in timelines.items():
        total = _format_duration(sum(e["duration"] for e in events))
        table = Table(title=f"{schema} on {device}: {len(events)} events, {total}")
        table.add_column("Start")
        table.add_column("Duration")
        columns = list(events[0]["data"])
        for column in columns:
            table.add_column(column)
        for e in events[:limit]:
            start = datetime.fromisoformat(e["timestamp"]).astimezone()
            table.add_row(
                f"{start:%Y-%m-%d %H:%M}",
                _format_duration(e["duration"]),
                *(escape(str(e["data"][c])[:50]) for c in columns),
            )
        console.print(table)


@app.command()
def import_data(
    db_file: Path = typer.Argument(None, help=f"Path to {REPORTS_DB}"),
    aw_url: str = typer.Option(AW_API, "--aw-url", help="ActivityWatch API URL"),
    skip_tags: bool = typer.Option(False, "--skip-tags", help="Leave the tags out"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Count only, import nothing"),
) -> None:
    """Import ManicTime's history. Run it again to bring it up to date."""
    timelines = _load(db_file)
    first, last = _span([e for events in timelines.values() for e in events])
    for (device, schema), events in timelines.items():
        name, bucket_type = TIMELINES[schema]
        if name == "tags" and skip_tags:
            continue
        # A device of its own, so that the history never hides what ActivityWatch records.
        host = f"{device}-manictime"
        bucket = f"aw-import-manictime-{name}_{host}"
        if dry_run:
            console.print(f"{schema} on {device}: {len(events)} events, nothing imported")
            continue
        try:
            # The start is the timeline's own: another timeline that reaches further back
            # must not make this bucket drop history that ManicTime has since forgotten.
            start = _span(events)[0]
            added, removed = _import_timeline(aw_url, bucket, bucket_type, host, events, (start, last))
        except requests.ConnectionError:
            console.print(f"[red]Cannot connect to ActivityWatch at {aw_url}. Is it running?[/red]")
            raise typer.Exit(1)
        except requests.RequestException as e:
            console.print(f"[red]Import into {bucket} failed: {e}[/red]")
            raise typer.Exit(1)
        console.print(
            f"[green]{schema} on {device}: {len(events)} events, "
            f"{added} added, {removed} outdated ones removed[/green]"
        )
    if not dry_run:
        console.print(
            "Done. In ActivityWatch, click Activity, choose the device ending in -manictime, "
            f"and go to a day between {first.astimezone():%Y-%m-%d} and {last.astimezone():%Y-%m-%d}."
        )
