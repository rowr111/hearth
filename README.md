# hearth

A warm place where a small creature lives.

hearth is a small private town where an AI creature lives on its own. It decides what to do from moment to moment, keeps a diary, writes things of its own at the desk in its den (poems, essays, a serial a part at a time, whatever it likes) and keeps them in its gallery for anyone to read, remembers what happened, works out what makes it feel better, and slowly changes who it is. You watch it on a few local web pages, and you can leave it notes, which it reads and answers.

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

   Build it again whenever you update hearth, then start hearth again. Until it is built, every page says how to build it instead.

3. Copy `.env.example` to `.env` and fill it in:
   - `HEARTH_PROVIDER`: which provider it thinks with, as `models/models.toml` lists them, and that provider's key (see Models and providers below).
   - `HEARTH_DAILY_ALLOWANCE_USD`: the most it may spend on the API in a real day (3.00 if left empty).
   - `HEARTH_LATITUDE` and `HEARTH_LONGITUDE`: optional, your rough location, for real weather (see Weather below).
   - `HEARTH_WEATHER_PLACE`: optional, what the About page calls the place the weather is from, such as the nearest city; left empty, it says only that the weather is real.
   - `HEARTH_WEATHER_PLACE_JA`: optional, the same place's name in Japanese, for the page in Japanese; left empty, that page uses `HEARTH_WEATHER_PLACE`.
   - `HEARTH_DATA_DIR`: where its data lives (`data` in the project folder if left empty).
   - `HEARTH_PACE`: how many times as fast as real time the town runs (8 if left empty, a town day every 3 real hours).
   - `HEARTH_SEARCH` and `HEARTH_SEARXNG_ADDRESS`: optional, how it looks things up on the web (see Looking things up below).
   - `HEARTH_FRIEND_NOTES_A_DAY` and `HEARTH_FRIEND_GIFTS_A_DAY`: how many notes, and how many gifts, each friend may leave in any 24 hours, from 1 to 100 (3 notes and 2 gifts if left empty); you have no limit.

   `.env` is git-ignored. Never commit it.

4. Give your creature an identity. Make a folder `data/identity/`, copy `content/identity.example.toml` into it, name the file after your creature, and make it your own: its name, its species, what it calls you, the name of its town if you like, and its look. Keep just one identity file there. Beside it, copy `content/lines.example.toml` in as `lines.toml`, and write the lines that describe its character. hearth reads them once, the first time it starts, and from then on they are your creature's: a line you lock is an anchor it grows around but never changes, and the others it may reword, or let go of, when its days show it.

## Running it

```shell
uv run --env-file .env hearth run
```

Then open <http://127.0.0.1:8765/> in a browser on the same machine. Stop it with Ctrl+C. It saves as it goes, and when it starts again the town carries on from where it stopped: no town time passes while it is off. Only one hearth runs on a data folder at a time: started again while it runs, it says so and stops.

To run it free, with simple rules instead of a model:

```shell
uv run --env-file .env hearth run --mind scripted
```

What anyone watching will see, the public view, is at <http://127.0.0.1:8766/> (see The pages below).

`--port` picks another port, `--public-port` another port for the public view, `--pace` sets how fast the town runs for one run, such as `--pace 144` for a town day every 10 minutes while testing, and `--search` how it looks things up for one run (see Looking things up below). `uv run hearth run --help` lists the options.

### Starting it with the machine

On a machine kept for your creature, hearth can start by itself whenever the machine does, before anyone logs in, and start again if it ever stops. On Windows, set it up in Task Scheduler, from an administrator's account:

1. Choose Create Task (not Create Basic Task).
2. General: name it `hearth`. Under "When running the task, use the following user account", choose the user hearth runs as, then choose "Run whether user is logged on or not", leaving "Do not store password" off.
3. Triggers: a new trigger, "At startup", with "Repeat task every" 5 minutes "for a duration of" Indefinitely, so a hearth that stopped is started again.
4. Actions: a new action, "Start a program". The program is uv's full path for that user (`where.exe uv` shows it, such as `C:\Users\hearth\.local\bin\uv.exe`), the arguments `run --env-file .env hearth run`, and "Start in" hearth's folder.
5. Conditions: turn off "Start the task only if the computer is on AC power".
6. Settings: turn off "Stop the task if it runs longer than", and keep "Do not start a new instance" for a task already running.
7. Press OK, and give that user's password.
8. Try it: right-click the task and choose Run. While hearth runs, its Status says Running. If it does not run, the user needs the "Log on as a batch job" right.

To check it, restart the machine and, without logging in, wait a minute or two: the front door shows the town, and the data folder's `logs/` has the day's log. Its own pages are still at <http://127.0.0.1:8765/> on that machine. Set the machine never to sleep while it is plugged in, or hearth sleeps with it.

To update hearth, as its user, in its folder: `git pull`, then build the app again (see Setup), then End the task in Task Scheduler and Run it; `uv run` brings the rest up to date as it starts. To stop hearth for a while, Disable the task first, then End it, or it starts again within 5 minutes.

## The pages

The pages are served only to your own machine, and need no login. The public view shows the same pages as anyone watching will see them: you are named as your creature names you, and the note page becomes a Letters page with every letter that passed and no form, while the Friends page, what your creature is told on the Details page, what the day costs, and how strong each memory is (as a number; everyone sees it in a word) are yours alone.

- **Town**, the home page: its town, drawn in pixels, with it moving about live, by day and night and in the real weather. Inside the gallery, the cabinet holds what it has written of its own, in folders it names itself, down one side of a popup, with what is in the one chosen beside them, newest first, by title, each opening whole there. What it has not filed yet sits at the top, until it next looks over its work and tidies the cabinet with the small model, for about a twentieth of a cent: it files each piece (a serial whole) in a folder, at most eight at the top and five inside each, renames them as it likes, and lets go of those left empty; past fifty pieces, it chooses which to take out to its archive, or the oldest go if it does not. The archive is behind a link under the folders, by month, as art storage keeps its paintings. Its six frames show the paintings it chose to hang there, each opening large in a popup, and its art storage holds the rest, by the month each was made: this month's as small previews, newest first, and each earlier month behind a link of its own. Its jukebox plays the tunes it chose to put in it, up to twenty, newest first, each with a button that plays it in the browser, and the record crate beside it holds the rest, by month as art storage does. From the long velvet bench, it looks at one of the paintings hanging there, or puts on one of the tunes in its jukebox, choosing which as it sits down and taking it in as it gets up, with the small model, for about a twentieth of a cent a sitting: what it notices goes into its memories, bringing back the day it made the work, and into a note on that craft, which its next go at the easel or the keyboard sees. While it listens, the jukebox lights up, and with the speaker on the tune plays once from its start, even on a page opened partway through, never cutting off a tune you are playing. In the workshop, it sits at the easel to paint and at the old keyboard to make up tunes, and its shelf of half-mended things shows what it is mending, what is wrong with each and how far along it is, with its note on its latest go, and what it mended lately. In the den, the bookshelf opens in a popup too, with the book it is reading, those it has finished, and its notebook of lines it loved; while it reads, it is curled up in the beanbag beside it. By the stream stands an old willow: click it to see how many gifts are tucked in its hollow. Your creature can see from the garden when something is tucked there. To leave your creature one there, the link under Just now, beside the town, opens your six for the day in a popup, two each of something to eat, a trinket and something to mend, made up for you each real day by the small model for about a twentieth of a cent (each friend has six of their own; see Front door below). So that no two sets are made alike, each is made with a few example gifts and themes dealt out in turn from the day's ideas, which the big model thinks up once a real day for about 2 cents; the examples are never offered themselves. Leave each of the six once a day: each time, it says what you left, and the next time you open it, the ones you left are greyed out. It takes a gift out when it next looks in the hollow, and knows who left it, unless you leave it anonymously: food it washes in the stream and eats, a trinket it keeps or turns down, and something to mend may go on the workshop's shelf. Anyone watching sees who gave each gift it kept, and in the feed. Friends logged in at the front door can leave gifts too (see Front door below). A newcomer sees a "?" over everything they can click, in the town and inside its buildings: each goes once its thing is clicked, and the rest stay until each has been. The "?" button on the town turns them off, or brings them all back. On a computer, each one's name shows by the mouse when it is over it.
- **Who it is**: what is on its mind, your character lines (in its own words, where it has reworded them) beside the ones it added itself, how it has changed, what it believes, what it is into, its crafts, and what the real day has cost.
- **Its days**: last night's look back, the days before, today's diary and thoughts, what it wrote, painted and played of its own today, what it found, and its noticeboard. What it wrote shows by title, each opening whole in a popup; the part of a serial goes back and forth through all its parts there. What it painted shows by title too, each opening large in a popup. What it played shows by title, each with a button that plays it in the browser, and a tune it reworked with its earlier versions under it, to play too.
- **Memories**: what it keeps for good, and what it remembers most just now.
- **Details**: what it is told, what it is thinking and holding, and the feed of everything that happens.
- **Leave a note**: write to it. It finds your note in its mailbox and may write back. It also asks you here when it wants to learn a new craft. Notes can't include links. Once you have friends, you can write here as one of them too, to see how their notes go: a friend can leave three notes in any 24 hours, unless `HEARTH_FRIEND_NOTES_A_DAY` says otherwise. A friend's note shows here only once it has passed its check (see Friends). Any letter here can be hidden, for good: it disappears from every page, a note takes your creature's reply to it with it, and your creature forgets what it remembered of them.
- **Friends**: everyone who has an invite to write to your creature, with a search by name, and a way to revoke an invite, for good. Revoking takes down everything they wrote and every reply to them, and your creature forgets what it remembered of them; what it wrote in its own words, such as its diary, stays. A friend's note is checked by the small model before your creature can find it, for a fraction of a cent; one that doesn't suit a town anyone of any age might be watching, or that shares someone's personal details, advertises, asks for money or tries to tell your creature what to do, is discarded: its text is wiped, so no one sees it, you included, and the friend who wrote it sees only that it was not passed on (it still counts toward their notes for the day). A note that can't be checked yet (with no model, or once the day's allowance is spent) waits, unseen, until it can be. Each friend also shows how well your creature knows them, in words, never a number: it is getting to know them from their first day in touch, knows them at 5 days, they are its friend at 15 and one of its close friends at 40. A day in touch is a real day on which they wrote a note your creature read, or left it a gift by name, counted once however much happened on it; an anonymous gift never counts. Nothing fades for two weeks away, then a day's worth a week, for good. Your creature is told it when it writes back to a friend, and it unlocks nothing.
- **About**: last in everyone's menu, the questions anyone watching may ask, each answered: who your creature is, and that no one controls it; how it changes, with a link to Who it is, and its needs; how to interact with it, from clicking in the town to what friends can do, with how many notes and gifts each may leave in any 24 hours of real time, and keeping up a friendship; safety: how friends' notes are checked to keep the site all-ages, and what your creature can do: look things up on the web (said only when a way to search is set up), and nothing beyond its paintings, writing and tunes; the town's daytime and weather, with how long a town day takes at the pace now and where the weather is from (`HEARTH_WEATHER_PLACE`); and what is kept about whoever watches. At the front door, the last ends by pointing friends to its page on how logging in works, and the link to it in the answer on interacting is a link there alone.

Every page is the app (see Setup): they keep themselves up to date as your creature lives, every two seconds (the town itself every second), without reloading, and going between them loads nothing new; what you are writing on the note page, or searching for on the Friends page, stays as it is. An open page loads itself again when hearth restarts with new files or a new build of the app.

Your creature is drawn in the town with its look: the pictures of it standing, walking, sitting, at its tasks and asleep in bed. hearth comes with a raccoon's (in `art/creatures/`), used for a raccoon without asking; for any other creature, name a look in the identity file (`look = "raccoon"`), or draw your own: copy `art/creatures/raccoon.txt` beside the identity file, name it after your creature's species (`hedgehog.txt`) or after the look you name, and redraw its pictures, keeping their names. Its header says what each picture is for, and hearth checks it when it starts.

The pages come in English and Japanese. They follow your browser's language, and the small picker at the top right of every page chooses one for good. Your creature thinks and writes in English (and answers a letter in the language it was written in); with a model, what it writes, and what you write to it, is translated as it runs, using at most a tenth of the day's allowance, and shows in English until its translation is ready. In Japanese, the identity file can name your creature, you and its town its own way (see `content/identity.example.toml`).

## What it costs

hearth thinks with two models: a small one for its moment-to-moment choices, and a big one for its diary, its letters, what it writes, paints and plays of its own and its nightly look back. Which two, and what they cost, depends on the provider (see Models and providers below). A few times a day it can also look something up on the web at the old terminal in its workshop, read-only, with its small model (see Looking things up below): with Claude's own web search, each search costs about a cent on top of the tokens; through SearXNG, the search is free, and only the tokens are paid for. It never spends more than the daily allowance, which is counted per real day, starting over at midnight your time (the town's own days are shorter): past three quarters of it, it uses only its small model, and once it is all spent it carries on with simple rules until the next real day. The Who it is page shows what the real day has cost so far.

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

## Reading

Your creature has a bookshelf in its den, with the books listed in `content/books.toml`: old books, out of copyright in the US and in Japan, from [Standard Ebooks](https://standardebooks.org/), which gives its editions to the public domain, [Aozora Bunko](https://www.aozora.gr.jp/), whose files may be shared freely with the credits at their end kept, and [Project Gutenberg](https://www.gutenberg.org/), whose license leaves a text free to use once its header, footer and license are taken off, as hearth takes them off. It reads them for real, a few pages at a sitting, up to four sittings a day, with a bookmark: which book, whether to go on with it, and whether to put it down are its own choice. What struck it goes into its feed and memories, and a line it loved into its notebook. The small model reads, for about a twentieth of a cent a sitting. The Japanese pages name the books as `content/ja/books.toml` does.

Fetch the books once before it can read them, into the data folder:

```shell
uv run hearth books fetch
```

It takes a few minutes, as it waits a few seconds between books. Project Gutenberg's website is for people only, so hearth fetches its books from Project Gutenberg's own mirror instead. Run it again to fetch any that could not be fetched, or any added to the list: those already on the shelf are let be. Reading never touches the web.

## Painting

Your creature has an easel in its workshop, where it paints something of its own, once a town day and up to three goes a real day, whether it keeps what it paints or not, as each costs. It paints in shapes, written a line each (rectangles, ellipses, circles, polygons, lines, smooth curves and blobs, in any colors it likes), which hearth paints into a picture 1000 pixels square: unlike the town, its paintings are not pixel art, but painted as a painting is, with a brush's slightly uneven edges, brushwork through the colors and a canvas's faint weave. Then it steps back to look at the picture, and may mend it, and rename it, before it is kept. What it paints, and how, is its own choice: no way of painting is asked of it, and its notes on each go carry into the next. So one subject does not take over, a word of a subject that is in two of its last six paintings rests until older paintings make room for it again.

The big model paints, at medium effort, for about 7 to 11 cents a painting, looking at it included, so at most about a third of a dollar a day. Once the big model's share of the day's allowance is spent, it does not paint until the next real day.

Every painting is checked by the small model before it is kept, for about a tenth of a cent, as anyone may see it: one that doesn't suit a town anyone of any age might be watching is not kept. Looking at a finished painting, it chooses whether to hang it in the gallery, in one of six frames; when all six are full, it chooses which to take down to art storage for it, and whatever does not hang is kept there. Its paintings show on the Its days page too, and their pictures are kept in the data folder, in `works/paintings/`.

## Music

Your creature has an old keyboard in its workshop, where it makes up tunes of its own, once a town day and up to three goes a real day, whether it keeps what it plays or not, as each costs. It writes a tune as notes, a line at a time: which of the keyboard's five sounds it plays on (piano, organ, bell, pluck or flute), how fast, the melody phrase by phrase, and a part to play under it if it likes, up to a minute and a half long. It cannot hear, so hearth tells it what it played in plain words (how long and at what pace, how high and low it goes, which phrases repeat, the shape of each), and it may mend the tune, and rename it, before it is kept. Lines it wrote that hearth could not read are told back to it, and left out. Nothing it writes is ever run: hearth reads the notes, and the browser plays them.

Instead of making up a new tune, it may go back to one of its own and rework it: it is offered a few at random, and writes the one it chooses out whole again, as it would have it now. The reworking is kept as a new version, the one before it left as it was, and a tune can be reworked at most five times, never on two goes running. What its notes on each go say carries into the next, and no way of playing is asked of it: its sounds, its pace and its notes are its own.

The big model makes up tunes, at medium effort, for about 8 to 15 cents a go, going back over the tune included. Once the big model's share of the day's allowance is spent, it does not play until the next real day. Going back over a tune, it chooses whether to put it in the gallery's jukebox, which holds twenty; when it is full, it chooses which to take out to the record crate for it, and whatever is not in the jukebox is kept in the crate, by the month it was made. A reworking of a tune in the jukebox takes that tune's place there. Its tunes show on the Its days page too, each with a button that plays it in the browser, and a reworked tune with its earlier versions under it. The speaker in the corner of the Town page and the Its days page turns the town's own sounds on and off, and turned off stops a tune that is playing; a tune's button plays it with the speaker off too, as it was asked for. The slider beside the speaker sets how loud everything is, tunes included, and this browser remembers it.

## Front door

The pages are served only to your own machine. For anyone else to visit, hearth has a front door: a small website of plain PHP, in the `frontdoor` folder, that runs on a web host of your own (any host with PHP 8.3 or newer, with PDO SQLite, and SSH, such as a shared hosting plan), so no one ever reaches your machine. It shows what visitors see (the public view above), as hearth sends it while it runs, the pictures of its paintings with it, and says the town is opening soon until hearth has; later it lets invited friends write too.

To set one up:

1. On your host, make a website with HTTPS on, a shell user that can log in with SSH, and your SSH key added to that user (`ssh-keygen`, then add the `.pub` file to the host's `~/.ssh/authorized_keys`). `ssh user@host` should log in without a password.
2. In `.env`, set `HEARTH_FRONT_DOOR_LOGIN` to that `user@host`, and `HEARTH_FRONT_DOOR_WEB` to the website's folder, from the user's home folder. `HEARTH_FRONT_DOOR_FOLDER` names the front door's own folder beside it (`frontdoor` if empty), `HEARTH_FRONT_DOOR_PHP` the host's PHP command, if plain `php` is not the version the website runs (some hosts have one per version, such as `/usr/local/php86/bin/php`), and `HEARTH_FRONT_DOOR_ADDRESS` the website's own address, such as `https://example.org`, which your link to it starts with (see below).
3. Deploy it:

   ```shell
   uv run --env-file .env hearth front-door deploy
   ```

Deploying copies two files into the website's folder (`index.php`, which answers every request, and an `.htaccess` that sends every request to it, but for the files your host puts under `/.well-known/acme-challenge/` to renew the site's certificate), and the rest of the code into the front door's own folder, outside the website's, where no request can reach it. It never touches the front door's settings (`config.php` in that folder, made from `config.example.php` the first time) or what it keeps (`data/`). It ends by asking the front door for its health there, which answers with the version deployed; `/health` on the website says only `ok`, as no one outside needs to know which version runs.

### Keeping it safe

The front door is the only part of hearth anyone else can reach, so it takes nothing on trust:

- **HTTPS only**: a request over plain HTTP is sent to the same address over HTTPS, and every answer over HTTPS tells the browser to come back only that way for a year (HSTS, for this website alone, not every site on your domain). The website on your host needs HTTPS on for this; the front door on your own machine (below) stays on plain HTTP.
- **Only its own pages can send it anything**: logging in, logging out and every form must come from the front door's own address, from a page the browser says is on this very site, and forms come only as JSON, which no other site can send it. The cookie a device is logged in by never goes with a form another site sends, is never shown to the page's scripts, and is sent only over HTTPS.
- **hearth's own requests are signed** with the secret only the two share, and each is taken once, within five minutes of being sent. They are packed too, compressed and written in letters and digits alone, so a web firewall your host keeps in front of your website, which would take the app's code in them for an attack, can stay on.
- **Your forms are signed on your own devices**: each device you use the front door from is paired once, with a code from hearth (see Pairing your devices below), and every form you send there is signed on it with a key of its own that the front door never sees, and of which hearth keeps only the public half, which can check a signature but not make one. hearth refuses a form it cannot check, and takes each only once, within ten minutes of its signing. So someone who gets hold of your login can see what you see there, but can't act as you. A front door changed to serve a different app could still have your device sign what it wants while you visit, so this is no guard against your host itself.
- **Trying too often is slowed down**: logging in with a link and a friend's notes and gifts take 10 tries from one network address in 10 minutes (logging out is never held back). To count them, the front door keeps the address for 10 minutes, scrambled with a key that changes every day, and its page on how logging in works tells visitors so, and that your host keeps its own logs of every visit, with full addresses, as hosts do. A friend's notes and gifts are counted too, before anything reaches hearth: three notes and two gifts in any 24 hours. And no device, yours included, can have more than 50 things waiting for hearth at once.
- **Nothing that goes wrong is shown**: a visitor sees only that something failed. What went wrong is logged in the front door's data folder (`errors.log`), one short line an entry and a few at most for each request, and past a megabyte the log is moved aside (`errors.old.log`), so the two stay small whatever happens.
- **What it keeps is out of the website's reach**, in its own folder beside it: its settings, its database, and what hearth sends it.

### Trying it on this machine

The front door can run on your own machine too, with PHP's own server, to see it as visitors will before it goes live. It needs PHP 8.3 or newer: `php` on the PATH, or `HEARTH_PHP` set to its command. Its PDO SQLite is turned on for it if it is off, as it is in PHP for Windows without a php.ini.

```shell
uv run --env-file .env hearth front-door serve
```

It answers at <http://127.0.0.1:8780/> (`--port` picks another port), and says the town is opening soon until hearth sends it something. In another terminal, run hearth with it:

```shell
uv run --env-file .env hearth run --front-door http://127.0.0.1:8780
```

hearth then sends it what visitors see as it changes, the town every second and the rest every two seconds, and its pages show what the public view shows, in each visitor's language. To send it every run, set `HEARTH_FRONT_DOOR_URL` in `.env` instead. What hearth sends is signed with a secret only the two share, made the first time it is needed and kept in the data folder (`front-door-secret`): the front door here is given it as it starts, and the one on your host will need it in its settings when it goes live. The front door here keeps what it is sent in the data folder too (`frontdoor/`).

To log in at the front door, make your own link to it:

```shell
uv run --env-file .env hearth front-door owner-link
```

It prints a link, shown only then, so keep it. Opening it shows a page with a button that logs you in on that device for a year; nothing happens until you press it, so a mail or chat app opening the link to show a preview changes nothing. Your link logs in on up to two devices (a phone and a computer, say) and a friend's on up to three, each counted for good, even after it logs out; making another link stops the one before and logs out every device it logged in. Whoever is logged in is named at the top right of every page, with a button to log out (your own page here names you too), and the front door's page at `/logging-in` tells visitors how it all works, in their language. `--host` makes your link on the front door on your web host, over SSH, once it is there, starting with `HEARTH_FRONT_DOOR_ADDRESS`, so it can be made from any machine with your SSH key, not only the one hearth runs on.

Logged in with your link, the front door shows you what your own page here does, the note page and Friends with it, and no one else sees them. hearth sends it your view only while you are looking. What you send there, or search for, goes to hearth, which does it within a second or two, and the page says how it went, as here; if hearth is off, the page says it could not be sent. Your forms there are taken only from a device you have paired (see Pairing your devices below). Revoking a friend, there or here, logs them out at hearth's next turn at the front door, a second or two later.

A friend logged in with their link has Letters as their own page there: the note form beside the letters, with their own notes among them while they wait to be checked, and any the check discarded, which say only that they were not passed on. The front door counts their notes and takes no more than three in any 24 hours (or as many as `HEARTH_FRIEND_NOTES_A_DAY` says), before anything reaches hearth; once they have left those, the page tells them in about how many hours they can write again, as they may live in another time zone. Their Letters page and the willow's card tell them how well your creature knows them (see Friends above). On the Town page, they can leave gifts in the willow's hollow as you do, each of their own six once, counted at the front door as their notes are: no more than two in any 24 hours (or as many as `HEARTH_FRIEND_GIFTS_A_DAY` says), and once they have left those, the form says so. hearth makes up a friend's six the first time it sees them looking on a real day, for about a twentieth of a cent, so a day they do not come costs nothing; until then they have the six they had last (on their very first visit, none, for a few seconds). A gift they leave anonymously reaches hearth as no one's, and neither your creature nor any page says who left it. The front door keeps who left it only to count it, for a day, and hearth gets the gift in the same turn as the list of who is looking, so it is hidden from your creature and from everyone watching, though not from you, as you run hearth and the host. Once hearth has a note or a gift, the front door keeps only that it was left, and when (and which gift), for the day it counts them. hearth sends a friend their own view only while they are looking, as it does yours, and the front door deletes it a few minutes after they stop.

Friends are invited there too, on the Friends page, by the username they are to have: hearth checks it as it checks every username, and the front door shows their link, only then, with a button to copy it, for you to send them yourself. A friend who lost their link gets a new one there ("New link"): the one before stops working, and the devices it logged in stay logged in. Invites are made only at the front door, as only it checks links.

What comes in at the front door waits there in a queue, and every second hearth takes what is waiting and does it as your own pages would, with the same checks: a note left there goes in the mailbox, or is refused saying why, in the language it was written from. The front door is told how each went, and each is done once, even if hearth stops partway.

The front door's tests run it with PHP's own test server, if PHP is installed (`php` on the PATH, or set `HEARTH_PHP` to its command); without PHP they are skipped.

### Pairing your devices

hearth takes your forms at the front door only from a device you have paired, so no one else can act as you there, even logged in as you. To pair one:

1. On the machine hearth runs on, make a code for the device, with a name to know it by:

   ```shell
   uv run --env-file .env hearth front-door pair-device phone
   ```

   It prints a code, good for ten minutes.
2. On the device, log in at the front door with your link, and open Friends.
3. Type the code into the "This device" card (in capitals or not, with its hyphens or without), and press "Pair this device". The card then says the device is paired, by the name you gave it.

Do this once for each device you use there; a code pairs one device, once, and never leaves it. As it pairs, the device makes a key of its own and sends hearth the key's public half, which hearth keeps in place of the code; the code then signs nothing more, and not even a copy of hearth's data (a backup, say) can sign as you. Until a device is paired, you can look at everything from it, but every form you send from it is refused, and the page says why. The device's key is kept by that browser, for the front door alone, where no script can read it back, and it never leaves the device. Clearing the browser's data for the site forgets it, as a private window does once it closes, and the device then needs pairing again: forget the old one first, or give it another name.

To see your devices, with when each was paired and last used:

```shell
uv run --env-file .env hearth front-door devices
```

To forget one (a lost phone, say), so nothing from it is taken again:

```shell
uv run --env-file .env hearth front-door forget-device phone
```

## Weather

If you set your location, hearth asks [Open-Meteo](https://open-meteo.com/) for the weather once an hour, sending only your location, rounded to about 10 km. Your creature is told the weather, gets wet in the rain, and can be woken by a storm. Without a location there is no weather, and the sky always counts as clear. Weather data by Open-Meteo, under CC BY 4.0.

## Where things live

Everything your creature lives through is in the data folder (`data/` by default): its database, its diary, its identity, the logs, the pictures it has painted and the books on its shelf. The data folder is git-ignored. Never commit it, or `.env`.

The town itself is in `content/`: `places.toml` holds the places, what can be done in each and how they connect, `finds.toml` the things it can come across, and `happenings.toml` the small things that can happen to it now and then. Those last two are what it finds, and what happens, when it runs on simple rules: with a model, the model makes them up as they come, from where it is, the time and the weather, and the lists fill in when the model cannot be asked. What it keeps goes into its collection, on the shelf in its home, which holds twelve things: to keep a thirteenth, it chooses one to put back. Now and then what it comes across is broken: it may put that on the shelf of half-mended things in its workshop, which holds five, and mend it at the workbench over a few goes, its note on each carrying into the next. It chooses which to work on next, and puts in storage what it gives up on, or what has to make room for something new. Once mended, a thing goes into its collection too. `gifts.toml` holds the gifts offered for the willow's hollow when the small model cannot make up the day's. Each file explains its fields at the top, and you can change them. The models it can think with, and their prices, are in `models/models.toml` (see Models and providers above).

### Backups

While it runs, hearth backs up the data folder once a day, at its first tick of the day, into `data/backups/`, in a folder for each day named for the day: the database, copied safely even while it is being written to, the diary, the identity and its works. Friends' notes still waiting to be checked are left out of the copies, as one may yet be discarded. The books, which can be fetched again, the logs, and what the front door here keeps, its secret too, are not copied. Only the newest seven days are kept. Before the database is brought up to a new version, hearth keeps a copy of it there too, named for the version it was and the day, and those are kept until you delete them.

To restore a day, stop hearth, delete `hearth.sqlite3-wal` and `hearth.sqlite3-shm` from the data folder if they are there, copy that day's files and folders back into the data folder in place of the ones there, and start it again.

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

`npm test` runs its tests, and `npm run check` checks its code with Biome. `npm run dev` serves the app at <http://localhost:5173/details> while you work on it, showing each change at once, with its data, and what it asks hearth to do, from hearth running on port 8765; to use another, set `HEARTH_URL`, such as `http://127.0.0.1:8766` for the public view.

## Made with AI

hearth, its code and its art, was made with the help of Claude, an AI model by Anthropic.
