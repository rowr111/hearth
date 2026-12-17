# Commands

Run each from hearth's folder as `uv run --env-file .env hearth <command>`. Add `--help` to any command for its options.

## run

Runs your creature, with your pages at <http://127.0.0.1:8765/> and the public view at <http://127.0.0.1:8766/>, until Ctrl+C.

| Option | What it does |
| --- | --- |
| `--mind model` | Thinks with the provider `HEARTH_PROVIDER` chooses, within the daily allowance. The default. |
| `--mind scripted` | Follows simple rules instead, for free. |
| `--port PORT` | Your pages' port (8765). |
| `--public-port PORT` | The public view's port (8766). |
| `--pace PACE` | How many times as fast as real time the town runs, for this run (`HEARTH_PACE`, or 8). 144 is a town day every 10 minutes. |
| `--search claude` or `--search searxng` | How it looks things up, for this run (`HEARTH_SEARCH`). |
| `--front-door URL` | The front door to send what visitors see to, for this run (`HEARTH_FRONT_DOOR_URL`). |

## books fetch

Fetches the books listed in `content/books.toml` into the data folder, a few seconds apart. Books already fetched are left as they are, so run it again to fetch any that failed or were added.

## front-door

| Command | What it does |
| --- | --- |
| `front-door deploy` | Copies the front door to its web host over SSH, as the `HEARTH_FRONT_DOOR_*` settings say, and prints the version deployed. |
| `front-door serve` | Runs the front door on this machine, at <http://127.0.0.1:8780/>, until Ctrl+C. `--port` picks another port. |
| `front-door owner-link` | Makes your link to the front door on this machine, and prints it. The link before stops, and every device it logged in is logged out. `--host` makes it on the front door on your web host instead. |
| `front-door pair-device NAME` | Makes a code, good for ten minutes, to pair a device by that name (see [Pair your devices](../how-to/deploy/pair-your-devices.md)). |
| `front-door devices` | Lists the paired devices, and any codes still waiting to be typed in. |
| `front-door forget-device NAME` | Forgets a paired device: its forms are refused from then on. |

## The app's scripts

Run these in `app/`.

| Command | What it does |
| --- | --- |
| `npm ci` | Installs the app's packages. |
| `npm run build` | Builds the app, for hearth to serve. |
| `npm test` | Runs the app's tests. |
| `npm run check` | Checks the app's code with Biome. |
| `npm run typecheck` | Checks the app's types with TypeScript. |
| `npm run dev` | Serves the app at <http://localhost:5173/> while you work on it (see [Work on hearth](../how-to/work-on-hearth.md)). |
