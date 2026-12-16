# Try hearth on your own computer

In this tutorial you set up hearth on your own computer, give it a creature of your own, and watch it live through a day in its town. It costs nothing: your creature runs on simple rules to begin with, and only at the end, if you like, do you give it a model to think with.

Everything here stays on your computer. Nobody else can see your town, and you don't need a web host, a spare machine or an account anywhere. Running hearth for good, on a machine that stays on and with a website for friends to visit, is a separate step for later: see [Deploy hearth](../how-to/deploy/README.md).

## What you need

- [git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/), which installs the right Python for hearth by itself
- [Node.js](https://nodejs.org/) 26 or newer, to build hearth's pages
- A web browser

The commands below work in PowerShell on Windows and in a terminal on macOS or Linux.

## 1. Get hearth

```shell
git clone <this repository's address> hearth
cd hearth
uv sync
```

`uv sync` installs the right Python, if you don't have it yet, and everything else hearth needs.

## 2. Build the pages

hearth's pages are a small web app, which has to be built before hearth can show them:

```shell
cd app
npm ci
npm run build
cd ..
```

## 3. Make your settings file

```shell
cp .env.example .env
```

`.env` holds your settings, and later your API key. You don't need to fill anything in yet. It is git-ignored: never commit it.

## 4. Give your creature an identity

Your creature's identity lives in the data folder, `data/`, which is also where hearth keeps everything your creature lives through. Make a folder for the identity and copy in the two examples:

```shell
mkdir -p data/identity
cp content/identity.example.toml data/identity/thistle.toml
cp content/lines.example.toml data/identity/lines.toml
```

Open both files in a text editor and make them your own.

- `thistle.toml` is who your creature is: its name, its species, what it calls you, and the name of its town. Rename the file after your creature if you like.
- `lines.toml` holds a few lines about its character. A line marked `locked` is an anchor it will always keep. The others are a starting point: in time it may reword them, or let them go.

hearth only has a raccoon's look so far, so whatever species you choose is drawn as a raccoon. To draw your own, see [Draw your creature](../how-to/draw-your-creature.md).

Choose the lines with care: hearth reads them once, the first time it starts, and from then on they belong to your creature.

## 5. Start it

```shell
uv run --env-file .env hearth run --mind scripted --pace 144
```

- `--mind scripted` has your creature follow simple rules instead of a model, so it costs nothing.
- `--pace 144` runs the town fast, a town day every 10 minutes, so you can see a whole day in one sitting.

Open <http://127.0.0.1:8765/> in your browser. Your creature wakes up at home, in the morning of its first day.

## 6. Look around

- **Town**: watch it go about its day. Anything with a "?" over it can be clicked, in the town and inside its buildings. Click "Outside" to see the rest of the town.
- **Who it is**: its character, with the lines you wrote, and how it changes over time.
- **Its days**: its diary, and what it wrote, painted and played today. Give it a few town hours to fill up.
- **Details**: everything that happens, as it happens.

## 7. Write to it

Click **Leave a note** beside the town, write your creature a note, and leave it in the mailbox. Your creature finds it the next time it checks the mailbox, and writes back. On simple rules, its reply is only a plain thank-you; with a model, it writes for real.

Under it, **Leave a gift** offers you a few gifts each day to leave in the old willow's hollow, for your creature to find.

## 8. See what visitors would see

Open <http://127.0.0.1:8766/>. This is the public view: the same town as anyone watching would see it. It has a Letters page, where visitors read the letters, instead of Friends, and no way to leave a gift. Later, your front door shows visitors this view.

## 9. Stop it and start it again

Press Ctrl+C in the terminal to stop hearth. Then start it again with the same command as in step 5. The town carries on from where it stopped: no town time passes while hearth is off.

## 10. Give it real weather (optional, free)

Your creature can live in your weather. In `.env`, set `HEARTH_LATITUDE` and `HEARTH_LONGITUDE` to your rough location, in decimal degrees, then restart hearth. It asks [Open-Meteo](https://open-meteo.com/) for the weather once an hour, sending only your location, rounded to about 10 km.

## 11. Fill its bookshelf (optional, free)

Your creature has a bookshelf in its den, with old public-domain books to read. Fetch them once:

```shell
uv run --env-file .env hearth books fetch
```

It takes a few minutes. Reading never touches the web after this.

## 12. Give it a mind (optional)

On simple rules your creature is a sketch of itself. With a model it decides for itself, writes its own diary and letters, and paints and makes up tunes of its own.

hearth can think with any of these:

| Where the model runs | `HEARTH_PROVIDER` | The key, in `.env` |
| --- | --- | --- |
| Anthropic | `claude` | `ANTHROPIC_API_KEY` |
| Google | `gemini` | `GEMINI_API_KEY` |
| OpenAI | `openai` | `OPENAI_API_KEY` |
| Your own machine, with LM Studio, llama.cpp, vLLM or Ollama | `local` | usually none |

Any other service that speaks the OpenAI API can be added: see [Use a model](../how-to/use-a-model.md).

A provider's API costs money, for what your creature uses. A model on your own machine is free, but needs a capable machine and a little more setting up: for that, follow [Use a model](../how-to/use-a-model.md) instead of steps 1 and 2 below. So far only `claude` has been tried with hearth, so with another, start with a short run.

1. Choose a provider and get an API key from it. Make a key just for hearth, so you can see and limit what it spends.
2. In `.env`, set `HEARTH_PROVIDER` to the provider's name from the table, put your key in the setting beside it, and set `HEARTH_DAILY_ALLOWANCE_USD` to a small allowance to start with, such as `1.00`. The allowance is the most hearth may spend in a real day. It never goes over: once the day's allowance is spent, your creature carries on with simple rules until the next day.
3. Start hearth without `--mind scripted`. Leave out `--pace` too, for the usual pace of a town day every 3 real hours:

   ```shell
   uv run --env-file .env hearth run
   ```

The **Who it is** page shows what the day has cost so far.

## Starting over

To start your creature again from nothing, stop hearth and delete everything in `data/` except the `identity` folder. The next time it starts, it reads your lines again and wakes on its first day.

## Where next

- [The how-to guides](../README.md#how-to-guides), for things to change or add: another model, web search, your creature's look.
- [How your creature lives](../explanation/how-it-lives.md), for what it is doing and why.
- [Deploy hearth](../how-to/deploy/README.md), when you want it running for good, with a website for friends to visit.
