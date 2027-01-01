# aw-import-manictime

Import [ManicTime](https://www.manictime.com/) data into [ActivityWatch](https://activitywatch.net/).

ManicTime is a popular time tracking tool for Windows that automatically records application usage and lets you tag time blocks. This tool migrates your historical data into ActivityWatch so you can continue tracking without losing your history.

## What Gets Imported

| ManicTime timeline | ActivityWatch bucket | Type |
|---|---|---|
| Applications: program and window title | `aw-import-manictime-window_<computer>-manictime` | `currentwindow` |
| Computer usage: active, away, locked, off | `aw-import-manictime-afk_<computer>-manictime` | `afkstatus` |
| Tags, with notes and billable flag | `aw-import-manictime-tags_<computer>-manictime` | `manictime.tag` |

The history appears as a device of its own, `<computer>-manictime`, next to the one ActivityWatch records.

## Usage

You need ActivityWatch running, and [uv](https://docs.astral.sh/uv/), which fetches everything else. On Windows, open PowerShell and install uv:

```powershell
winget install astral-sh.uv
```

Close PowerShell and open it again. Then look at what would be imported:

```powershell
uvx --from https://github.com/TimeToBuildBob/aw-import-manictime/archive/refs/heads/master.zip aw-import-manictime preview
```

And import it:

```powershell
uvx --from https://github.com/TimeToBuildBob/aw-import-manictime/archive/refs/heads/master.zip aw-import-manictime import-data
```

In ActivityWatch, click **Activity**, choose the device ending in `-manictime`, and go to a day on which ManicTime ran. Your categories apply to it, too. Tags are shown on the **Timeline** page.

You can run the import again later. It adds what is new and follows your corrections in ManicTime, for the time its database covers; anything older that you imported before stays.

On Windows, the tool finds ManicTime's database by itself (`%LOCALAPPDATA%\Finkit\ManicTime\ManicTimeReports.db`). If yours is somewhere else, for example with the portable version, add the folder at the end of the command: `import-data "D:\ManicTime\Data"`.

More options for `import-data`: `--skip-tags`, `--dry-run`, and `--aw-url` for another ActivityWatch server.

## Notes

- Times are imported in UTC, as ManicTime stores them, so ActivityWatch shows them at the hour they happened.
- The database is opened read-only. ManicTime may keep running.
- To undo an import, delete the three buckets on ActivityWatch's **Data** page.
- Not imported: the Documents timeline (files and websites) and screenshots.
- Made for the database of ManicTime for Windows, tried with version 2026.3.3.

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
