# aw-import-manictime

Import [ManicTime](https://www.manictime.com/) data into [ActivityWatch](https://activitywatch.net/).

ManicTime is a popular time tracking tool for Windows that automatically records application usage and lets you tag time blocks. This tool migrates your historical data into ActivityWatch so you can continue tracking without losing your history.

## What Gets Imported

- **Application timeline** (`ManicTime/Applications`) — which apps you used and for how long, mapped to window title + application name events
- **Tags timeline** (`ManicTime/Tags`) — manually tagged time blocks, with project, billable flag, and notes

## Installation

```bash
uv tool install git+https://github.com/TimeToBuildBob/aw-import-manictime
```

Or with pip:
```bash
pip install git+https://github.com/TimeToBuildBob/aw-import-manictime
```

## Usage

### 1. Locate your ManicTime database

ManicTime stores data in a SQLite database:

```
Windows: C:\Users\<username>\AppData\Local\Finkit\ManicTime\ManicTimeCore.db
```

The tool tries to find it automatically on Windows. On other platforms, pass the path explicitly.

### 2. Preview your data

```bash
# Preview application events
aw-import-manictime preview

# Preview tag events
aw-import-manictime preview --schema tags

# Preview from explicit path
aw-import-manictime preview C:\Users\you\AppData\Local\Finkit\ManicTime\ManicTimeCore.db
```

### 3. Import into ActivityWatch

Make sure ActivityWatch is running, then:

```bash
# Import everything (applications + tags)
aw-import-manictime import-data

# Dry run to see what would be imported
aw-import-manictime import-data --dry-run

# Import only application timeline
aw-import-manictime import-data --skip-tags

# Import from explicit path
aw-import-manictime import-data C:\Users\you\AppData\Local\Finkit\ManicTime\ManicTimeCore.db
```

## ActivityWatch Buckets Created

| Bucket | Type | Contents |
|--------|------|----------|
| `aw-import-manictime_applications` | `manictime.application` | App usage (app name + window title) |
| `aw-import-manictime_tags` | `manictime.tag` | Manual time tags with project + notes |

## Notes

- ManicTime stores times in **local time** without timezone info. Events are imported with UTC timestamps — if your ManicTime data and ActivityWatch are in the same timezone, the timeline will align correctly.
- Duplicate prevention: ActivityWatch will reject events if you import the same file twice (identical timestamps). Safe to re-run with `--dry-run` to verify counts.
- The database is read-only — this tool never modifies your ManicTime data.

## Related Tools

- [aw-import-toggl](https://github.com/TimeToBuildBob/aw-import-toggl) — Import from Toggl Track
- [aw-import-rescuetime](https://github.com/TimeToBuildBob/aw-import-rescuetime) — Import from RescueTime
- [aw-import-wakatime](https://github.com/0xbrayo/aw-import-wakatime) — Import from WakaTime (by @0xbrayo)
- [aw-import-screentime](https://github.com/ActivityWatch/aw-import-screentime) — Import from Apple Screen Time
- [aw-import-ical](https://github.com/ActivityWatch/aw-import-ical) — Import from iCal/Google Calendar

## Contributing

Issues and PRs welcome. If you have a ManicTime export with a different schema or column names, please open an issue with a sanitized sample.

## License

MIT
