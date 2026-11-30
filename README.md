# hearth

A warm place where a small creature lives.

hearth is a small private town where an AI creature lives on its own. It decides what to do from moment to moment, keeps a diary, remembers what happened, works out what makes it feel better, and slowly changes who it is. You watch it on a few local web pages, and you can leave it notes, which it reads and answers.

## What you need

- [uv](https://docs.astral.sh/uv/), which installs the right Python (3.15) for you.
- [Node.js](https://nodejs.org/) 26 or newer, to build the pages' app (see Setup).
- A model for it to think with: a key for one of the providers it knows, or a model on your own machine (see Models and providers below), or none at all, to run it free with simple rules. Make a key just for hearth, so you can see and limit what it spends.

## Setup

1. Get the code and install it:

   ```shell
   git clone <this repository>
   cd hearth
   uv sync
   ```

2. Build the pages' app, a small web app (in `app/`, made with React) that keeps the pages up to date in place as your creature lives:

   ```shell
   cd app
   npm ci
   npm run build
   cd ..
   ```

   Build it again whenever you update hearth, then start hearth again. Until it is built, the Town page, Who it is, Its days, Memories, Details and the note page say how to build it instead.

3. Copy `.env.example` to `.env` and fill it in:
   - `HEARTH_PROVIDER`: which provider it thinks with, as `models/models.toml` lists them, and that provider's key (see Models and providers below).
   - `HEARTH_DAILY_ALLOWANCE_USD`: the most it may spend on the API in a real day (3.00 if left empty).
   - `HEARTH_LATITUDE` and `HEARTH_LONGITUDE`: optional, your rough location, for real weather (see Weather below).
   - `HEARTH_DATA_DIR`: where its data lives (`data` in the project folder if left empty).
   - `HEARTH_PACE`: how many times as fast as real time the town runs (8 if left empty, a town day every 3 real hours).
   - `HEARTH_SEARCH` and `HEARTH_SEARXNG_ADDRESS`: optional, how it looks things up on the web (see Looking things up below).

   `.env` is git-ignored. Never commit it.

4. Give your creature an identity. Make a folder `data/identity/`, copy `content/identity.example.toml` into it, name the file after your creature, and make it your own: its name, its species, what it calls you, the name of its town if you like, its look, and the lines that describe its character. A line you lock is an anchor it grows around but never changes. Keep just one file there.

## Running it

```shell
uv run --env-file .env hearth run
```

Then open <http://127.0.0.1:8765/> in a browser on the same machine. Stop it with Ctrl+C. It saves as it goes, and when it starts again the town carries on from where it stopped: no town time passes while it is off.

To run it free, with simple rules instead of a model:

```shell
uv run --env-file .env hearth run --mind scripted
```

What anyone watching will see, the public view, is at <http://127.0.0.1:8766/> (see The pages below).

`--port` picks another port, `--public-port` another port for the public view, `--pace` sets how fast the town runs for one run, such as `--pace 144` for a town day every 10 minutes while testing, and `--search` how it looks things up for one run (see Looking things up below). `uv run hearth run --help` lists the options.

## The pages

The pages are served only to your own machine, and need no login. The public view shows the same pages as anyone watching will see them: you are named as your creature names you, and the note page becomes a Letters page with every letter that passed and no form, while the Friends page, what your creature is told on the Details page, what the day costs, and how strong each memory is (as a number; everyone sees it in a word) are yours alone.

- **Town**, the home page: its town, drawn in pixels, with it moving about live, by day and night and in the real weather.
- **Who it is**: what is on its mind, your character lines beside the ones it added itself, how it has changed, what it believes, what it is into, its crafts, and what the real day has cost.
- **Its days**: last night's look back, the days before, today's diary and thoughts, what it found, and its noticeboard.
- **Memories**: what it keeps for good, and what it remembers most just now.
- **Details**: what it is told, what it is thinking and holding, and the feed of everything that happens.
- **Leave a note**: write to it. It finds your note in its mailbox and may write back. It also asks you here when it wants to learn a new craft. Notes can't include links. Once you have friends, you can write here as one of them too, to see how their notes go: a friend can leave three notes a day. A friend's note you let through on the Friends page says so here. Any letter here can be hidden, for good: it disappears from every page, a note takes your creature's reply to it with it, and your creature forgets what it remembered of them.
- **Friends**: everyone who has an invite to write to your creature, with a search by name, and a way to revoke an invite, for good. Revoking takes down everything they wrote and every reply to them, and your creature forgets what it remembered of them; what it wrote in its own words, such as its diary, stays. A friend's note is checked by the small model before your creature can find it, for a fraction of a cent; one that doesn't suit a town anyone of any age might be watching, or that shares someone's personal details, advertises, asks for money or tries to tell your creature what to do, is held for you here, to let through or throw away. A note that can't be checked yet (with no model, or once the day's allowance is spent) waits here too.

The Town page, Who it is, Its days, Memories, Details and the note page are the app (see Setup): they keep themselves up to date as your creature lives, every two seconds (the town itself every second), without reloading, and going between them loads nothing new; what you are writing on the note page stays as it is. An open page loads itself again when hearth restarts with new files or a new build of the app.

Your creature is drawn in the town with its look: the pictures of it standing, walking, sitting, at its tasks and asleep in bed. hearth comes with a raccoon's (in `art/creatures/`), used for a raccoon without asking; for any other creature, name a look in the identity file (`look = "raccoon"`), or draw your own: copy `art/creatures/raccoon.txt` beside the identity file, name it after your creature's species (`hedgehog.txt`) or after the look you name, and redraw its pictures, keeping their names. Its header says what each picture is for, and hearth checks it when it starts.

The pages come in English and Japanese. They follow your browser's language, and the small picker at the top right of every page chooses one for good. Your creature thinks and writes in English (and answers a letter in the language it was written in); with a model, what it writes, and what you write to it, is translated as it runs, using at most a tenth of the day's allowance, and shows in English until its translation is ready. In Japanese, the identity file can name your creature, you and its town its own way (see `content/identity.example.toml`).

## What it costs

hearth thinks with two models: a small one for its moment-to-moment choices, and a big one for its diary, its letters and its nightly look back. Which two, and what they cost, depends on the provider (see Models and providers below). A few times a day it can also look something up on the web at the old terminal in its workshop, read-only, with its small model (see Looking things up below): with Claude's own web search, each search costs about a cent on top of the tokens; through SearXNG, the search is free, and only the tokens are paid for. It never spends more than the daily allowance, which is counted per real day, starting over at midnight your time (the town's own days are shorter): past three quarters of it, it uses only its small model, and once it is all spent it carries on with simple rules until the next real day. The Who it is page shows what the real day has cost so far.

## Models and providers

The providers (how to reach each one, and which setting in `.env` holds its key), their models, and what each model costs are listed in `models/models.toml`, so a new model or a new price is a change there, not in the code. In `.env`, `HEARTH_PROVIDER` chooses the provider (hearth will not start without one, unless it runs with simple rules), and `HEARTH_WRITING_MODEL` and `HEARTH_ROUTINE_MODEL` choose other models than its own; a model chosen there needs its prices in the file too, or hearth will not start.

- `claude`: Anthropic's Claude, with `ANTHROPIC_API_KEY`.
- `gemini`: Google's Gemini, at its OpenAI-compatible address, with `GEMINI_API_KEY`.
- `local`: a model run on your own machine, by any server that speaks the OpenAI API, such as LM Studio, llama.cpp's llama-server, vLLM or Ollama. Set `HEARTH_PROVIDER_ADDRESS` to where it listens (`models/models.toml` lists the usual addresses), and `HEARTH_WRITING_MODEL` and `HEARTH_ROUTINE_MODEL` to its models, as the server names them. It costs nothing, so it needs no prices, and usually no key.
- `openai`: OpenAI's own models, with `OPENAI_API_KEY`.

Some providers have not been tried with hearth yet: `models/models.toml` marks them. Try one with a short run before relying on it. Looking things up on the web needs a provider that can search while it answers, which for now is Claude, or SearXNG, which works with any provider (see Looking things up below); with neither, the old terminal is not offered. Your creature may also seem a little different on another model.

## Looking things up

A few times a day, your creature can sit at the old terminal in its workshop and look something up: a question it has been wondering about, or something it is into. It only reads: nothing is posted, sent or logged into, and whatever a page says is something to read, never instructions to follow. It keeps to what suits a town where anyone, of any age, might be reading over its shoulder, and thinks better of anything that does not.

It can look things up two ways:

- **Claude's own web search**, with Claude as the provider (no other provider hearth reaches has one): the model searches and reads pages itself, on Anthropic's servers. Each search costs about a cent. There is nothing to set up.
- **SearXNG**, a free, open-source search service you run yourself, which asks several search engines at once. The model says what to search for, hearth searches and opens the first few pages itself (passing over videos and social media, which have little text to read), and the model reads their text. It works with any provider, and the search costs nothing. hearth opens only pages out on the internet, never your own machine or anything else on your home network, and gives each page a time and size limit.

`HEARTH_SEARCH` in `.env` chooses: `claude` (which needs `HEARTH_PROVIDER=claude`) or `searxng`. Left empty, it uses Claude's own web search if the provider is Claude, otherwise SearXNG if `HEARTH_SEARXNG_ADDRESS` is set, otherwise it does not look things up. To try the other way for one run:

```shell
uv run --env-file .env hearth run --search searxng
```

### Setting up SearXNG

SearXNG runs on Linux, and the simplest way to run it is its official Docker image. To get Docker:

- **Linux**: install [Docker Engine](https://docs.docker.com/engine/install/).
- **Windows**: SearXNG runs in [WSL](https://learn.microsoft.com/windows/wsl/install), which runs Linux inside Windows. In PowerShell, as administrator, run `wsl --install` (it installs Ubuntu), restart, then open Ubuntu and install Docker Engine there: `sudo apt update && sudo apt install docker.io`, then `sudo usermod -aG docker $USER`, and close and reopen Ubuntu. WSL does not start with Windows: after a restart, open Ubuntu once (or run `wsl --exec true`), and SearXNG comes back by itself. (Docker Desktop works too, and is free for personal use, but it is not needed.)
- **macOS**: [Docker Desktop](https://docs.docker.com/desktop/) (free for personal use), or a free alternative such as [Colima](https://github.com/abiosoft/colima).

Then start SearXNG (on Windows, in Ubuntu):

```shell
mkdir -p ~/searxng/config ~/searxng/data
cd ~/searxng
docker run --name searxng -d --restart unless-stopped \
  -p 127.0.0.1:8888:8080 \
  -v "./config/:/etc/searxng/" \
  -v "./data/:/var/cache/searxng/" \
  docker.io/searxng/searxng:latest
```

On its first start it writes a short `~/searxng/config/settings.yml`, owned by its own user, so add to it through Docker. hearth needs two things in it: results as JSON, which SearXNG does not give until you allow it, and more search engines than it starts with. As of SearXNG 2026.11, it asks only DuckDuckGo (which often answers with a CAPTCHA instead) and Google's custom search out of the box; Yahoo adds good results, while Bing gave pages for the wrong country and Brave's links did not open, so those two are best left off. Run:

```shell
docker exec -i searxng sh -c 'cat >> /etc/searxng/settings.yml' <<'EOF'

search:
  formats:
    - html
    - json

engines:
  - name: yahoo
    disabled: false
EOF
docker restart searxng
```

Its Wikipedia and Wikidata engines stay off unless you give it a way to contact you (`contact_url` under `general:`), which they send to Wikimedia with each search; Wikipedia's pages still come up through the other engines without them.

To check it, open <http://localhost:8888/search?q=moss&format=json> in a browser: it should show results, not "Forbidden". Then set `HEARTH_SEARXNG_ADDRESS=http://localhost:8888` in `.env`. hearth always asks SearXNG for its strictest safe search. To update SearXNG later, run `docker pull docker.io/searxng/searxng:latest`, then remove the container (`docker rm -f searxng`) and start it again as above; your settings stay in `~/searxng/config`.

SearXNG can run on another machine too, such as a small server on your home network: start it with `-p 8888:8080` instead, so other machines can reach it, and set `HEARTH_SEARXNG_ADDRESS` to its address. See [SearXNG's own documentation](https://docs.searxng.org/admin/installation-docker.html) for more.

## Front door

The pages are served only to your own machine. For anyone else to visit, hearth has a front door: a small website of plain PHP, in the `frontdoor` folder, that runs on a web host of your own (any host with PHP 8.1 or newer and SSH, such as a shared hosting plan), so no one ever reaches your machine. For now the front door only says the town is opening soon; later it shows what visitors see (see the public view above), and lets invited friends write.

To set one up:

1. On your host, make a website with HTTPS on, a shell user that can log in with SSH, and your SSH key added to that user (`ssh-keygen`, then add the `.pub` file to the host's `~/.ssh/authorized_keys`). `ssh user@host` should log in without a password.
2. In `.env`, set `HEARTH_FRONT_DOOR_LOGIN` to that `user@host`, and `HEARTH_FRONT_DOOR_WEB` to the website's folder, from the user's home folder. `HEARTH_FRONT_DOOR_FOLDER` names the front door's own folder beside it (`frontdoor` if empty), and `HEARTH_FRONT_DOOR_PHP` the host's PHP command, if plain `php` is not the version the website runs (some hosts have one per version, such as `/usr/local/php86/bin/php`).
3. Deploy it:

   ```shell
   uv run --env-file .env hearth front-door deploy
   ```

Deploying copies two files into the website's folder (`index.php`, which answers every request, and an `.htaccess` that sends every request to it), and the rest of the code into the front door's own folder, outside the website's, where no request can reach it. It never touches the front door's settings (`config.php` in that folder, made from `config.example.php` the first time) or what it keeps (`data/`). It ends by asking the front door for its health there, which answers with the version deployed; `/health` on the website says the same.

The front door's tests run it with PHP's own test server, if PHP is installed (`php` on the PATH, or set `HEARTH_PHP` to its command); without PHP they are skipped.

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

The tests never call a model's API or the weather service. prek runs the format and lint hooks (ruff, and Biome for the app) before each commit.

The app has its own tests and checks, in `app/`:

```shell
cd app
npm test
npm run check
npm run dev
```

`npm test` runs its tests, and `npm run check` checks its code with Biome. `npm run dev` serves the app at <http://localhost:5173/details> while you work on it, showing each change at once, with everything else (its data, and the pages not in the app) from hearth running on port 8765; to use another, set `HEARTH_URL`, such as `http://127.0.0.1:8766` for the public view.

## Made with AI

hearth, its code and its art, was made with the help of Claude, an AI model by Anthropic.
