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

If the computer's name has a space or another character that ActivityWatch can't use, the character becomes `-` and a short code follows: `Laptop 1` becomes `Laptop-1-a178aad5-manictime`. Two computers with exactly the same name count as one, so don't import both.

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

## If you used the version from before 2027

Version 0.1.0 only worked if you gave it `ManicTimeReports.db` yourself. It stored the programs under your local time as if it were UTC, so they are off by your time zone, and it left out the tags. Import again with the current version; it needs Python 3.11, which `uvx` fetches for you.

The old data is in buckets of its own, which the importer never changes or deletes. To clean up, open ActivityWatch's **Data** page and find these two under the device `imported`:

- `aw-import-manictime_applications`
- `aw-import-manictime_tags`

The menu next to each has **Export…**, if you want to keep a copy, and **Delete bucket**. Don't use **Delete all buckets for this host** there: other importers may have put their data under `imported`, too.

| Old option | Now |
|---|---|
| `--apps-bucket`, `--tags-bucket` | Gone. Every computer has its own buckets, with fixed names. |
| `--skip-apps` | Gone. The Activity page needs the programs. |
| `preview --schema` | Gone. `preview` shows every timeline. |

If you imported on 1 January 2027 and your computer's name has a space or a similar character, the next import goes to a new device with the short code in its name. Once it's there, delete the three buckets of the device without the code, unless another computer really has that name.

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
