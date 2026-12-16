# The data folder

Everything your creature lives through is in the data folder: `data/` in hearth's folder, unless `HEARTH_DATA_DIR` in `.env` says otherwise. It is git-ignored. Never commit it.

| What | What it holds |
| --- | --- |
| `hearth.sqlite3` | The database: its memories, character, beliefs, needs, letters, friends, works, the feed, and the town's time. `hearth.sqlite3-wal` and `hearth.sqlite3-shm` beside it are SQLite's own, while it is open. |
| `hearth.lock` | Held while hearth runs, so only one hearth runs on the folder at a time. |
| `identity/` | Your creature's identity file, its lines, and a look of your own (see [Configuration](configuration.md)). |
| `diary/` | Its diary: a plain-text file for each town day, in a folder for the real year. |
| `works/` | The pictures of its paintings. What it writes and plays is in the database. |
| `books/` | The books for its bookshelf, once fetched. |
| `logs/` | hearth's log, a file for each real day, in a folder for the year. |
| `backups/` | Its backups (below). |
| `front-door-secret` | The secret hearth signs everything it sends the front door with. |
| `frontdoor/` | What the front door keeps when you run it on this machine. |

## Backups

While it runs, hearth backs up the data folder once a real day, at its first moment of the day, into `backups/`, in a folder named for the day, such as `2026-12-17`. Each holds:

- the database, copied safely while hearth writes to it, leaving out friends' notes still waiting to be checked
- `identity/`, `diary/` and `works/`

The books (which can be fetched again), the logs, the secret and the front door's folder are not backed up. The newest seven days are kept.

Before a new version of hearth upgrades the database, it also keeps a copy of it in `backups/`, named for its version and the day, such as `version-3-before-upgrade-2026-12-17.sqlite3`. These are kept until you delete them.

To restore one, see [Restore a backup](../how-to/restore-a-backup.md).
