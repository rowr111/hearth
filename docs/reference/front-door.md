# The front door

For how to set it up, see [Set up the front door](../how-to/deploy/set-up-the-front-door.md). For why it is built as it is, see [How the front door stays safe](../explanation/front-door-security.md).

## What it needs

A web host with PHP 8.3 or newer, with PDO SQLite; SSH, with key login; and HTTPS on the website.

## On your host

| Where | What |
| --- | --- |
| The website's folder (`HEARTH_FRONT_DOOR_WEB`) | `index.php`, which answers every request, and `.htaccess`, which sends every request to it, except those for the files your host uses to renew the site's certificate (`/.well-known/acme-challenge/`). |
| The front door's own folder, beside it (`HEARTH_FRONT_DOOR_FOLDER`, or `frontdoor`) | `src/`, its code; `config.php`, its settings; and `data/`, what it keeps. No request can reach this folder. |

Deploying replaces the code in both, and never touches `config.php` or `data/`. The first deploy makes `config.php` from `config.example.php`.

## config.php

| Setting | What it is |
| --- | --- |
| `src` | Where its code is. |
| `data` | Where it keeps what it keeps. |
| `secret` | hearth's secret, from `data/front-door-secret` on hearth's machine. Until it is filled in, the front door takes nothing from hearth. |

## What it keeps

In its `data/` folder:

- what hearth last sent: the public view, the app, the paintings' pictures and the tunes' notes, and for a while, the view of whoever is logged in and looking
- its database: who is logged in on which device, what is waiting for hearth and hearth's answers, and what it counts for the limits below
- `errors.log`, a short line for each thing that went wrong, moved aside to `errors.old.log` past a megabyte

## Addresses

| Address | What answers |
| --- | --- |
| `/` and the pages | The pages, for whoever is looking (see [Pages](pages.md)). |
| `/logging-in` | How logging in works. |
| `/health` | `ok`, while the front door can answer. |

## Limits

| What | Limit |
| --- | --- |
| Devices your link logs in | 2 |
| Devices a friend's link logs in | 3 |
| How long a device stays logged in | A year |
| Logging in with a link, and a friend's notes and gifts, from one network address | 10 tries in 10 minutes |
| A friend's notes and gifts | 3 notes and 2 gifts in any 24 hours, unless `HEARTH_FRIEND_NOTES_A_DAY` and `HEARTH_FRIEND_GIFTS_A_DAY` say otherwise |
| Things waiting for hearth from one device | 50 |
| What hearth sends | Taken once, within 5 minutes of its signing |
| A form from one of your devices | Taken once, within 10 minutes of its signing |
| A pairing code | 10 minutes |
