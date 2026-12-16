# Deploy hearth

Once you have tried hearth on your own computer (see [the tutorial](../../tutorials/try-it-locally.md)), you can give your creature a home that stays up, with a website where anyone can watch and friends can write to it.

A full deploy has two parts:

- **hearth itself**, on a machine of yours that stays on. It is never reachable from outside: nothing on the internet connects to it.
- **The front door**, a small website of plain PHP on a web host of yours. hearth sends it what visitors see, and fetches what friends leave there.

## What you need

- A machine that can stay on, with hearth set up on it as in the tutorial. It can be the one you tried it on.
- A web host with PHP 8.3 or newer (with PDO SQLite), SSH access and HTTPS, such as a shared hosting plan.
- A model to think with, with an allowance (see [Use a model](../use-a-model.md)). Friends' notes are checked by the model before your creature sees them, so without one they wait.

## Steps

1. [Run hearth at startup](run-at-startup.md), so it starts with the machine and comes back if it stops.
2. [Set up the front door](set-up-the-front-door.md), and log in to it yourself.
3. [Pair your devices](pair-your-devices.md), so the front door takes your forms from them.
4. [Invite friends](invite-friends.md).

To keep it up to date, see [Update hearth](../update-hearth.md).
