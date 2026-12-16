# Run hearth at startup

On a machine kept for your creature, hearth can start by itself whenever the machine does, before anyone logs in, and start again if it ever stops. These steps are for Windows, with Task Scheduler.

## Give hearth a user of its own

Run hearth as a standard Windows user, not an administrator, kept just for it. It needs no GitHub login and never runs git, and no one needs to sign in as it day to day. Your own account keeps the hearth folder, and gets new versions of it.

1. Make a local standard user for hearth (here called `hearth`).
2. From an administrator's terminal, give it Modify rights on the hearth folder:

   ```shell
   icacls C:\path\to\hearth /grant "hearth:(OI)(CI)M"
   ```

3. Make sure it can run uv. If uv was installed for everyone with WinGet, its files keep the permissions of the administrator who installed it, and other users cannot run it. After each install or upgrade of uv, run this from an administrator's terminal:

   ```shell
   icacls "C:\Program Files\WinGet\Packages" /reset /T /Q
   ```

4. As hearth's user, make its own Python environment and build the app: `uv sync`, then the build in step 2 of [the tutorial](../../tutorials/try-it-locally.md#2-build-the-pages). If your own account made `.venv` or `app/node_modules` before, delete them first, as hearth's user cannot replace them. To open a terminal as hearth's user without signing in as it, use `runas /user:hearth powershell`.

The user also needs the "Log on as a batch job" right to run the task; if the task does not run, that is the first thing to check.

## Set up the task

From an administrator's account, open Task Scheduler:

1. Choose **Create Task** (not Create Basic Task).
2. **General**: name it `hearth`. Under "When running the task, use the following user account", choose hearth's user, then choose "Run whether user is logged on or not", leaving "Do not store password" off.
3. **Triggers**: add a trigger, "At startup", with "Repeat task every" 5 minutes "for a duration of" Indefinitely, so a hearth that stopped is started again.
4. **Actions**: add an action, "Start a program":
   - Program: uv's full path, as hearth's user finds it (`where.exe uv` shows it)
   - Arguments: `run --env-file .env hearth run`
   - Start in: hearth's folder
5. **Conditions**: turn off "Start the task only if the computer is on AC power".
6. **Settings**: turn off "Stop the task if it runs longer than", and keep "Do not start a new instance" for a task already running.
7. Press OK, and give hearth's user's password.

Set the machine never to sleep while it is plugged in, or hearth sleeps with it.

## Check it

Right-click the task and choose **Run**. While hearth runs, its Status says Running.

Then restart the machine and, without logging in, wait a minute or two. hearth's own pages are at <http://127.0.0.1:8765/> on that machine, and the data folder's `logs/` has the day's log.

## Stop it

1. In Task Scheduler, **Disable** the task, so it does not start hearth again within 5 minutes.
2. **End** the task.
3. Ending the task does not stop hearth itself. In Task Manager, under **Details**, end the `python.exe` whose user is hearth's.

To start it again, **Enable** the task and choose **Run**.

If a hearth from before is still running, a new one stops at once, saying another hearth is running, and the old one goes on serving the old pages. So if your pages look out of date after an update, check for an old `python.exe` first.

## Update it

1. Stop hearth, as above.
2. From your own account, get the new version: `git pull` in hearth's folder.
3. As hearth's user, build the app again, as in [Update hearth](../update-hearth.md).
4. **Enable** the task and choose **Run**. `uv run` brings everything else up to date as it starts.
