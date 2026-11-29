# hearth

A warm place where a small creature lives.

hearth is a small private town where an AI creature lives on its own. It decides what to do from moment to moment, keeps a diary, remembers what happened, works out what makes it feel better, and slowly changes who it is. You watch it on a few local web pages, and you can leave it notes, which it reads and answers.

## What you need

- [uv](https://docs.astral.sh/uv/), which installs the right Python (3.15) for you.
- A model for it to think with: a key for one of the providers it knows, or a model on your own machine (see Models and providers below), or none at all, to run it free with simple rules. Make a key just for hearth, so you can see and limit what it spends.

## Setup

1. Get the code and install it:

   ```shell
   git clone <this repository>
   cd hearth
   uv sync
   ```

2. Copy `.env.example` to `.env` and fill it in:
   - `HEARTH_PROVIDER`: which provider it thinks with, as `models/models.toml` lists them, and that provider's key (see Models and providers below).
   - `HEARTH_DAILY_ALLOWANCE_USD`: the most it may spend on the API in a real day (3.00 if left empty).
   - `HEARTH_LATITUDE` and `HEARTH_LONGITUDE`: optional, your rough location, for real weather (see Weather below).
   - `HEARTH_DATA_DIR`: where its data lives (`data` in the project folder if left empty).
   - `HEARTH_PACE`: how many times as fast as real time the town runs (8 if left empty, a town day every 3 real hours).

   `.env` is git-ignored. Never commit it.

3. Give your creature an identity. Make a folder `data/identity/`, copy `content/identity.example.toml` into it, name the file after your creature, and make it your own: its name, its species, what it calls you, the name of its town if you like, its look, and the lines that describe its character. A line you lock is an anchor it grows around but never changes. Keep just one file there.

## Running it

```shell
uv run --env-file .env hearth run
```

Then open <http://127.0.0.1:8765/> in a browser on the same machine. Stop it with Ctrl+C. It saves as it goes, and when it starts again the town carries on from where it stopped: no town time passes while it is off.

To run it free, with simple rules instead of a model:

```shell
uv run --env-file .env hearth run --mind scripted
```

`--port` picks another port, and `--pace` sets how fast the town runs for one run, such as `--pace 144` for a town day every 10 minutes while testing. `uv run hearth run --help` lists the options.

## The pages

The pages are served only to your own machine, and need no login.

- **Town**, the home page: its town, drawn in pixels, with it moving about live, by day and night and in the real weather.
- **Who it is**: what is on its mind, your character lines beside the ones it added itself, how it has changed, what it believes, what it is into, its crafts, and what the real day has cost.
- **Its days**: last night's look back, the days before, today's diary, what it found, and its noticeboard.
- **Memories**: what it keeps for good, and what it remembers most just now.
- **Details**: the weather, how well its needs are met, what it is told, what it is thinking and holding, and the feed of everything that happens.
- **Leave a note**: write to it. It finds your note in its mailbox and may write back. It also asks you here when it wants to learn a new craft.

Your creature is drawn in the town with its look: the pictures of it standing, walking, sitting, at its tasks and asleep in bed. hearth comes with a raccoon's (in `art/creatures/`), used for a raccoon without asking; for any other creature, name a look in the identity file (`look = "raccoon"`), or draw your own: copy `art/creatures/raccoon.txt` beside the identity file, name it after your creature's species (`hedgehog.txt`) or after the look you name, and redraw its pictures, keeping their names. Its header says what each picture is for, and hearth checks it when it starts.

The pages come in English and Japanese. They follow your browser's language, and the small picker at the top right of every page chooses one for good. Your creature thinks and writes in English (and answers a letter in the language it was written in); with a model, what it writes, and what you write to it, is translated as it runs, using at most a tenth of the day's allowance, and shows in English until its translation is ready. In Japanese, the identity file can name your creature, you and its town its own way (see `content/identity.example.toml`).

## What it costs

hearth thinks with two models: a small one for its moment-to-moment choices, and a big one for its diary, its letters and its nightly look back. Which two, and what they cost, depends on the provider (see Models and providers below). With Claude, a few times a day it can also look something up on the web at the old terminal in its workshop, read-only, with its small model: each web search costs about a cent on top of the tokens. It never spends more than the daily allowance, which is counted per real day, starting over at midnight your time (the town's own days are shorter): past three quarters of it, it uses only its small model, and once it is all spent it carries on with simple rules until the next real day. The Who it is page shows what the real day has cost so far.

## Models and providers

The providers (how to reach each one, and which setting in `.env` holds its key), their models, and what each model costs are listed in `models/models.toml`, so a new model or a new price is a change there, not in the code. In `.env`, `HEARTH_PROVIDER` chooses the provider (hearth will not start without one, unless it runs with simple rules), and `HEARTH_WRITING_MODEL` and `HEARTH_ROUTINE_MODEL` choose other models than its own; a model chosen there needs its prices in the file too, or hearth will not start.

- `claude`: Anthropic's Claude, with `ANTHROPIC_API_KEY`.
- `gemini`: Google's Gemini, at its OpenAI-compatible address, with `GEMINI_API_KEY`.
- `local`: a model run on your own machine, by any server that speaks the OpenAI API, such as LM Studio, llama.cpp's llama-server, vLLM or Ollama. Set `HEARTH_PROVIDER_ADDRESS` to where it listens (`models/models.toml` lists the usual addresses), and `HEARTH_WRITING_MODEL` and `HEARTH_ROUTINE_MODEL` to its models, as the server names them. It costs nothing, so it needs no prices, and usually no key.
- `openai`: OpenAI's own models, with `OPENAI_API_KEY`.

Some providers have not been tried with hearth yet: `models/models.toml` marks them. Try one with a short run before relying on it. Looking things up on the web needs a provider that can search while it answers, which for now is Claude; with the others, the old terminal stays quiet. Your creature may also seem a little different on another model.

## Weather

If you set your location, hearth asks [Open-Meteo](https://open-meteo.com/) for the weather once an hour, sending only your location, rounded to about 10 km. Your creature is told the weather, gets wet in the rain, and can be woken by a storm. Without a location there is no weather, and the sky always counts as clear. Weather data by Open-Meteo, under CC BY 4.0.

## Where things live

Everything your creature lives through is in the data folder (`data/` by default): its database, its diary, its identity and the logs. The data folder is git-ignored. Never commit it, or `.env`.

The town itself is in `content/`: `places.toml` holds the places, what can be done in each and how they connect, `finds.toml` the things it can come across, and `happenings.toml` the small things that can happen to it now and then. Those last two are what it finds, and what happens, when it runs on simple rules: with a model, the model makes them up as they come, from where it is, the time and the weather, and the lists fill in when the model cannot be asked. What it keeps goes on the shelf in its home, which holds twelve things: to keep a thirteenth, it chooses one to put back. Each file explains its fields at the top, and you can change them. The models it can think with, and their prices, are in `models/models.toml` (see Models and providers above).

## Development

```shell
uv run pytest
uv run prek install
```

The tests never call a model's API or the weather service. prek runs the format and lint hooks (ruff) before each commit.

## Made with AI

hearth, its code and its art, was made with the help of Claude, an AI model by Anthropic.
