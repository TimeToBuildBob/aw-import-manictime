"""Import ManicTime database into ActivityWatch.

ManicTime stores data in a SQLite database (ManicTimeCore.db) at:
  Windows: C:\\Users\\<username>\\AppData\\Local\\Finkit\\ManicTime\\
  macOS/Linux: varies (if using ManicTime for Teams or personal edition)

Two timeline types are supported:
  - ManicTime/Applications: tracks app usage (app name + window title)
  - ManicTime/Tags: tracks manually tagged time blocks
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Import ManicTime database into ActivityWatch")
console = Console()

AW_API = "http://localhost:5600/api"

# ManicTime timeline schema names
SCHEMA_APPLICATIONS = "ManicTime/Applications"
SCHEMA_TAGS = "ManicTime/Tags"

# AW bucket IDs
BUCKET_APPLICATIONS = "aw-import-manictime_applications"
BUCKET_TAGS = "aw-import-manictime_tags"

# SQL: fetch all activities with their group name and timeline type
QUERY_ACTIVITIES = """
SELECT
    a.Name         AS title,
    a.StartLocalTime,
    a.EndLocalTime,
    a.Notes,
    COALESCE(a.IsBillable, 0) AS billable,
    cg.Name        AS group_name,
    t.SchemaName   AS schema
FROM Ar_Activity a
JOIN Ar_CommonGroup cg ON a.CommonGroupId = cg.CommonId
JOIN Ar_Timeline t     ON a.ReportId = t.ReportId
WHERE a.StartLocalTime IS NOT NULL
  AND a.EndLocalTime   IS NOT NULL
ORDER BY a.StartLocalTime
"""


def _parse_dt(value: str) -> datetime:
    """Parse ManicTime datetime string to UTC datetime.

    ManicTime stores local times in ISO 8601-like format:
      "2024-01-15 09:30:00" or "2024-01-15T09:30:00"
    Since it's stored as local time we treat it as-is and mark it UTC
    (the user's local time IS what ended up in the DB).
    """
    value = value.replace("T", " ").split(".")[0]
    dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    return dt.replace(tzinfo=timezone.utc)


def _format_duration(seconds: float) -> str:
    td = timedelta(seconds=int(seconds))
    h, rem = divmod(int(td.total_seconds()), 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m {s}s"


def load_activities(db_path: Path) -> tuple[list[dict], list[dict]]:
    """Load activities from ManicTime SQLite DB.

    Returns (app_events, tag_events) where each event is ready for AW.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(QUERY_ACTIVITIES).fetchall()
    finally:
        conn.close()

    app_events: list[dict] = []
    tag_events: list[dict] = []

    for row in rows:
        try:
            start = _parse_dt(row["StartLocalTime"])
            end = _parse_dt(row["EndLocalTime"])
        except (ValueError, TypeError):
            continue

        duration = (end - start).total_seconds()
        if duration <= 0:
            continue

        schema = row["schema"] or ""
        title = (row["title"] or "").strip()
        group = (row["group_name"] or "").strip()

        if schema == SCHEMA_APPLICATIONS:
            app_events.append(
                {
                    "timestamp": start.isoformat(),
                    "duration": duration,
                    "data": {
                        "app": group,
                        "title": title,
                    },
                }
            )
        elif schema == SCHEMA_TAGS:
            tag_events.append(
                {
                    "timestamp": start.isoformat(),
                    "duration": duration,
                    "data": {
                        "tag": title,
                        "project": group,
                        "billable": bool(row["billable"]),
                        "notes": (row["Notes"] or "").strip(),
                    },
                }
            )

    return app_events, tag_events


def _create_bucket_and_insert(
    aw_url: str,
    bucket_id: str,
    bucket_type: str,
    events: list[dict],
) -> None:
    """Create an AW bucket (if needed) and bulk-insert events."""
    bucket_url = f"{aw_url}/0/buckets/{bucket_id}"
    try:
        resp = requests.post(
            bucket_url,
            json={
                "client": "aw-import-manictime",
                "type": bucket_type,
                "hostname": "imported",
            },
            timeout=5,
        )
        if resp.status_code not in (200, 304):
            console.print(
                f"[red]Failed to create bucket '{bucket_id}': "
                f"{resp.status_code} {resp.text}[/red]"
            )
            raise typer.Exit(1)
    except requests.ConnectionError:
        console.print(f"[red]Cannot connect to ActivityWatch at {aw_url}[/red]")
        raise typer.Exit(1)

    events_url = f"{aw_url}/0/buckets/{bucket_id}/events"
    resp = requests.post(events_url, json=events, timeout=60)
    if resp.status_code == 200:
        console.print(
            f"[green]✓ Inserted {len(events)} events into bucket '{bucket_id}'[/green]"
        )
    else:
        console.print(
            f"[red]Insert failed for '{bucket_id}': {resp.status_code} {resp.text}[/red]"
        )
        raise typer.Exit(1)


def _default_db_path() -> Path:
    """Best-guess path for ManicTime database on Windows/macOS."""
    import os

    # Windows
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if local_app_data:
        candidate = Path(local_app_data) / "Finkit" / "ManicTime" / "ManicTimeCore.db"
        if candidate.exists():
            return candidate

    # Fallback: current directory
    return Path("ManicTimeCore.db")


@app.command()
def preview(
    db_file: Path = typer.Argument(None, help="Path to ManicTimeCore.db"),
    json_out: bool = typer.Option(False, "--json", help="Output as JSON"),
    limit: int = typer.Option(20, "--limit", help="Max rows per section"),
    schema: str = typer.Option(
        "apps",
        "--schema",
        help="Which timeline to preview: 'apps' (default) or 'tags'",
    ),
) -> None:
    """Preview ManicTime data without importing."""
    db_path = db_file or _default_db_path()
    if not db_path.exists():
        console.print(
            f"[red]Database not found: {db_path}\n"
            "Pass the path explicitly: aw-import-manictime preview /path/to/ManicTimeCore.db[/red]"
        )
        raise typer.Exit(1)

    app_events, tag_events = load_activities(db_path)

    if json_out:
        payload = {"applications": app_events, "tags": tag_events}
        print(json.dumps(payload[:limit] if isinstance(payload, list) else payload, indent=2))
        return

    if schema in ("apps", "applications"):
        events = app_events
        title = f"ManicTime Applications ({len(events)} events)"
        table = Table(title=title)
        table.add_column("Timestamp")
        table.add_column("Duration")
        table.add_column("App")
        table.add_column("Window Title")
        for e in events[:limit]:
            table.add_row(
                e["timestamp"][:16],
                _format_duration(e["duration"]),
                e["data"]["app"][:30],
                e["data"]["title"][:50],
            )
        console.print(table)

        # App summary
        by_app: dict[str, float] = {}
        for e in events:
            by_app[e["data"]["app"]] = by_app.get(e["data"]["app"], 0) + e["duration"]
        summary = Table(title="Time by App (top 10)")
        summary.add_column("App")
        summary.add_column("Total")
        for app_name, secs in sorted(by_app.items(), key=lambda x: -x[1])[:10]:
            summary.add_row(app_name, _format_duration(secs))
        console.print(summary)

    else:
        events = tag_events
        title = f"ManicTime Tags ({len(events)} events)"
        table = Table(title=title)
        table.add_column("Timestamp")
        table.add_column("Duration")
        table.add_column("Tag")
        table.add_column("Project")
        table.add_column("Billable")
        for e in events[:limit]:
            table.add_row(
                e["timestamp"][:16],
                _format_duration(e["duration"]),
                e["data"]["tag"][:30],
                e["data"]["project"][:30],
                "✓" if e["data"]["billable"] else "",
            )
        console.print(table)


@app.command()
def import_data(
    db_file: Path = typer.Argument(None, help="Path to ManicTimeCore.db"),
    aw_url: str = typer.Option(AW_API, "--aw-url", help="ActivityWatch API URL"),
    apps_bucket: str = typer.Option(
        BUCKET_APPLICATIONS, "--apps-bucket", help="Bucket ID for application events"
    ),
    tags_bucket: str = typer.Option(
        BUCKET_TAGS, "--tags-bucket", help="Bucket ID for tag events"
    ),
    skip_apps: bool = typer.Option(False, "--skip-apps", help="Skip application timeline"),
    skip_tags: bool = typer.Option(False, "--skip-tags", help="Skip tags timeline"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview counts without importing"),
) -> None:
    """Import ManicTime activities into ActivityWatch."""
    db_path = db_file or _default_db_path()
    if not db_path.exists():
        console.print(
            f"[red]Database not found: {db_path}\n"
            "Pass the path explicitly: aw-import-manictime import /path/to/ManicTimeCore.db[/red]"
        )
        raise typer.Exit(1)

    app_events, tag_events = load_activities(db_path)

    console.print(
        f"Found [bold]{len(app_events)}[/bold] application events "
        f"and [bold]{len(tag_events)}[/bold] tag events"
    )

    if dry_run:
        console.print("[yellow]Dry run — no data written.[/yellow]")
        return

    if not skip_apps and app_events:
        _create_bucket_and_insert(aw_url, apps_bucket, "manictime.application", app_events)

    if not skip_tags and tag_events:
        _create_bucket_and_insert(aw_url, tags_bucket, "manictime.tag", tag_events)

    console.print("[bold green]Import complete![/bold green]")
