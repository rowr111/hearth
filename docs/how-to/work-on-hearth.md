# Work on hearth

## Keep your creature out of your experiments

Run your creature from one copy of hearth, and work in another: a second clone, with its own `.env` and its own creature in its `data/` folder. Run that one on simple rules, fast:

```shell
uv run --env-file .env hearth run --mind scripted --pace 144
```

## Run the tests

```shell
uv run pytest -n auto
```

The tests never call a model's API or the weather service. The front door's tests run it with PHP's own server: they need PHP 8.3 or newer, as `php` on the PATH or with the `HEARTH_PHP` environment variable set to its command, and are skipped without it.

## Turn on the hooks

```shell
uv run prek install
```

The hooks format and check the code before each commit: ruff for Python, Biome and a type check for the app (both need the app's packages, from `npm ci` in `app/`). Ruff is one of the dev dependencies, so the hooks, `uv run ruff check` and an editor's Ruff extension all run the same version. To run them on everything now, use `uv run prek run --all-files`; files git does not track yet are left out of that, so name them with `--files` instead.

## Work on the pages

The pages are a React app in `app/`, with its own tests and checks:

```shell
cd app
npm test
npm run check
npm run typecheck
npm run dev
```

`npm test` runs its tests, `npm run check` checks its code with Biome, and `npm run typecheck` checks its types. `npm run dev` serves the app at <http://localhost:5173/> while you work on it, showing each change at once, with its data from hearth running on port 8765. To use another, set `HEARTH_URL`, such as `http://127.0.0.1:8766` for the public view.

Build it again (`npm run build`) for hearth itself to serve your changes.
