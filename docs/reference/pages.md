# Pages

Your pages are at <http://127.0.0.1:8765/>, and the public view, as anyone watching sees them, at <http://127.0.0.1:8766/>. At the front door, each visitor sees the view for who they are: you see yours, a friend sees the public view with what friends can do, and anyone else sees the public view.

| Page | Address | What it shows |
| --- | --- | --- |
| Town | `/` | The town, drawn in pixels, with your creature moving about in it, by day and night and in the weather; how its needs are met; its newest thought and what just happened; ways to leave a note and a gift. Clicking something in the town shows what it is. |
| Who it is | `/self` | What is on its mind, its character lines, how it has changed, what it believes, what it is into, and its crafts. |
| Its days | `/days` | Last night's look back, its diary, what it wrote, painted and played, what it found, and its noticeboard. |
| Memories | `/memories` | What it keeps for good, and what it remembers most just now. |
| Details | `/details` | What it is thinking and holding, and everything that happens. |
| Leave a note | `/note` | Yours alone: writing to it, your conversations with it, and everyone else's letters. |
| Letters | `/letters` | Everyone else's in place of Leave a note: the letters, and for a friend, their own conversations and a way to write. |
| Friends | `/friends` | Yours alone: everyone with an invite, and at the front door, making invites and pairing your devices. |
| About | `/about` | Answers to what anyone watching may ask: who it is, how it changes, how to interact with it, safety, the town's time and weather, and what is kept about visitors. |
| How logging in works | `/logging-in` | At the front door only: how links and logging in work, and what the front door keeps. |

## What only you see

| | You | A friend | Anyone else |
| --- | --- | --- | --- |
| Leave a note, and Friends | Yes | No | No |
| Writing on Letters | (on Leave a note) | Yes | No |
| Leaving a gift | Yes | Yes | No |
| What it is told, on Details | Yes | No | No |
| What the day has cost, on Who it is | Yes | No | No |
| How strong each memory is | As a number | In a word | In a word |

In the public view you are named as your creature names you, such as "the Keeper".

## Languages

The pages come in English and Japanese. They follow the browser's language, and the picker at the top right of every page chooses one for good. Your creature thinks and writes in English, and answers a letter in the language it was written in. With a model, what it writes, and what is written to it, is translated as it runs, and shows in the language it was written in until its translation is ready.

## Staying up to date

The pages keep themselves up to date as your creature lives, every few seconds, without reloading. A page left open reloads itself when hearth restarts with a new version.
