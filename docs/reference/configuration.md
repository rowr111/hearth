# Configuration

Each file below explains its own settings at its top. hearth reads them as it starts, and checks them: a mistake stops it with a message saying what is wrong. Restart hearth after changing any of them.

## Settings: `.env`

Copied from `.env.example`, which describes every setting and its default. They cover:

- the provider your creature thinks with, its key, and other models than its own
- the daily allowance
- where the data folder is
- your rough location, for the weather, and what the About page calls the place
- how it looks things up on the web
- how fast the town runs
- the front door's web host, its address, and where hearth sends it what visitors see
- how many notes and gifts each friend may leave a day
- the PHP command, for the front door on this machine

`.env` is git-ignored. Never commit it.

## Your creature: `data/identity/`

| File | What it holds |
| --- | --- |
| The identity file, such as `thistle.toml` | Its name, species, what it calls you, its town, its look, what it is into from the start, and how all of these are written in Japanese. See `content/identity.example.toml`. |
| `lines.toml` | Your lines about its character, read once, when its database is new. See `content/lines.example.toml`. |
| A look of your own, such as `hedgehog.txt` | Its pictures, if you draw your own (see [Draw your creature](../how-to/draw-your-creature.md)). |

## Models: `models/models.toml`

The providers hearth can think with, how each is reached, their big and small models, and what every model costs.

## The town: `content/`

| File | What it holds |
| --- | --- |
| `places.toml` | The places, what can be done in each, and how they connect. |
| `map.toml` | The town seen from above, as the Town page draws it, and the poses for each activity. |
| `rooms.toml` | Inside each indoor place, as the Town page draws it. |
| `finds.toml` | Things it can come across, when it runs on simple rules or the model cannot be asked. |
| `happenings.toml` | Small things that can happen to it, likewise. |
| `gifts.toml` | Gifts visitors may leave, likewise. |
| `books.toml` | The books on its bookshelf. |
| `ja/books.toml`, `ja/town.toml` | The books' and the town's own words in Japanese. |

## Its art: `art/`

| File | What it holds |
| --- | --- |
| `palette.toml` | Every color the town shows. |
| `tiles.txt`, `objects.txt`, `sprites.txt` | The town's ground, its furniture and buildings, and what moves in it. |
| `creatures/` | The looks hearth comes with. |

## The front door: `config.php`

On your web host, in the front door's own folder, made from `frontdoor/config.example.php` the first time you deploy. It holds hearth's secret: see [The front door](front-door.md).

## Ports

All of these answer only on the machine itself.

| Port | What answers |
| --- | --- |
| 8765 | Your pages (`--port`) |
| 8766 | The public view (`--public-port`) |
| 8780 | The front door on this machine (`front-door serve --port`) |
| 5173 | The app's dev server (`npm run dev`) |
