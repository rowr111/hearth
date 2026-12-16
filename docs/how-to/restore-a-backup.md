# Restore a backup

While it runs, hearth backs up the data folder once a real day, into `data/backups/`, in a folder named for the day, such as `2026-12-17`. The newest seven days are kept. See [The data folder](../reference/data-folder.md) for what a backup holds.

## Restore a day

1. Stop hearth.
2. In the data folder, delete `hearth.sqlite3-wal` and `hearth.sqlite3-shm`, if they are there.
3. Copy everything in that day's backup folder into the data folder, replacing what is there.
4. Start hearth.

Your creature carries on from that day, as if what came after had not happened.

## Restore the database from before an upgrade

When a new version of hearth upgrades the database, it first keeps a copy of the old one in `data/backups/`, named for its version and the day, such as `version-3-before-upgrade-2026-12-17.sqlite3`. These are kept until you delete them.

To go back to one, follow the steps above, but in step 3 copy only that file into the data folder, named `hearth.sqlite3`. If you start the same version of hearth again, it upgrades the database again; to keep it as it was, go back to the version of hearth it came from first.
