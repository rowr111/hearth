# Set up SearXNG

A few times a day, your creature can sit at the old terminal in its workshop and look something up. [SearXNG](https://docs.searxng.org/) is a free, open-source search service you run yourself, which lets it search with any provider, and the searches cost nothing. hearth searches through it, opens the first few pages itself, and has the model read their text.

## 1. Get Docker

SearXNG runs on Linux, and the simplest way to run it is its official Docker image.

- **Linux**: install [Docker Engine](https://docs.docker.com/engine/install/).
- **Windows**: run it in [WSL](https://learn.microsoft.com/windows/wsl/install). In PowerShell, as administrator, run `wsl --install` (it installs Ubuntu) and restart. Then open Ubuntu and install Docker there: `sudo apt update && sudo apt install docker.io`, then `sudo usermod -aG docker $USER`, and close and reopen Ubuntu.
- **macOS**: [Docker Desktop](https://docs.docker.com/desktop/), or a free alternative such as [Colima](https://github.com/abiosoft/colima).

## 2. Start SearXNG

On Windows, do this in Ubuntu:

```shell
mkdir -p ~/searxng/config ~/searxng/data
cd ~/searxng
docker run --name searxng -d --restart unless-stopped \
  -p 127.0.0.1:8888:8080 \
  -v "./config/:/etc/searxng/" \
  -v "./data/:/var/cache/searxng/" \
  docker.io/searxng/searxng:latest
```

## 3. Set it up for hearth

hearth needs SearXNG's results as JSON, which it does not give until you allow it. Out of the box it also asks only a few search engines; turning on Yahoo gives better results. Add both to its settings, through Docker, as the settings file belongs to SearXNG's own user:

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

Open <http://localhost:8888/search?q=moss&format=json> in a browser. It should show results, not "Forbidden".

## 4. Point hearth at it

In `.env`, set:

```shell
HEARTH_SEARXNG_ADDRESS=http://localhost:8888
```

Then restart hearth. With `HEARTH_SEARCH` left empty, hearth uses SearXNG whenever its address is set, unless the provider is `claude`, which uses its own web search instead (about a cent a search). To use SearXNG with `claude` too, set `HEARTH_SEARCH=searxng`. To try it for one run, start hearth with `--search searxng`.

hearth always asks SearXNG for its strictest safe search.

## After a restart, on Windows

WSL does not start with Windows. After a restart, open Ubuntu once (or run `wsl --exec true`), and SearXNG comes back by itself.

## Update SearXNG

```shell
docker pull docker.io/searxng/searxng:latest
docker rm -f searxng
```

Then start it again as in step 2. Your settings stay in `~/searxng/config`.

## Run it on another machine

SearXNG can run on another machine on your home network, such as a small server. Start it with `-p 8888:8080` instead of `-p 127.0.0.1:8888:8080`, so other machines can reach it, and set `HEARTH_SEARXNG_ADDRESS` to its address. See [SearXNG's own documentation](https://docs.searxng.org/admin/installation-docker.html) for more.
