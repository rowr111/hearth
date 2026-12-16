# Update hearth

1. Stop hearth (Ctrl+C).
2. Get the new version:

   ```shell
   git pull
   ```

3. Build the pages again:

   ```shell
   cd app
   npm ci
   npm run build
   cd ..
   ```

4. Start hearth again. `uv run` brings everything else up to date as it starts.

If the new version changes how its database is laid out, hearth upgrades the database as it starts, keeping a copy of the old one first in `data/backups/` (see [Restore a backup](restore-a-backup.md)). Any page left open reloads itself once hearth is back.

If hearth starts with your machine, see [Run hearth at startup](deploy/run-at-startup.md) for how to stop and start it. If you have a front door, deploy it again after updating: see [Set up the front door](deploy/set-up-the-front-door.md).
