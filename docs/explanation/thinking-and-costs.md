# Thinking and costs

## Two models

Your creature thinks with two models from the same provider:

- **A big one**, for what takes the most thought: its diary, its letters, its writing, painting and tunes, and its nightly look back.
- **A small one**, for everything else: its moment-to-moment choices, reading, looking things up, checking notes and paintings, translating, and making up the day's gifts and the small things that happen in the town.

Each provider in `models/models.toml` has its own two. On simple rules, neither is used, and nothing costs anything.

## The allowance

hearth never spends more than its daily allowance (`HEARTH_DAILY_ALLOWANCE_USD`), counted per real day and starting over at midnight your time, not by the town's shorter days. It counts what every call costs, from the prices in `models/models.toml`, and as the day's spending grows:

- Past three quarters of the allowance, it stops using the big model, so the small one always has the rest. It writes with the small model instead, and does not paint or make up tunes until the next day.
- Once the allowance is all spent, it carries on with simple rules until the next day.

Translating the pages may use at most a tenth of it, so it never crowds out your creature's own thinking.

A model on your own machine costs nothing, so the allowance does not apply.

## What costs the most

The big model's work costs the most, and painting and making up tunes the most of all, at several cents a go with the big models hearth has been tried with. The small model's work costs a fraction of a cent a go. Providers cache the parts of a request that repeat, where they can, which makes them cheaper.

Prices differ between providers and models, and change over time. The **Who it is** page shows what the day has really cost so far, and how many calls it took.

## When it cannot think

If a call fails, or the allowance is spent, your creature does not stop: its choices fall back to simple rules, and what it would have written is not written. Friends' notes wait, unseen, until a model can check them.
