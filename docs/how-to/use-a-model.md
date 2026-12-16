# Use a model

With a model, your creature decides for itself, and writes, paints and makes up tunes of its own. Without one it follows simple rules (`--mind scripted`), for free.

## Use a provider's API

1. Choose a provider:

   | Where the model runs | `HEARTH_PROVIDER` | The key, in `.env` |
   | --- | --- | --- |
   | Anthropic | `claude` | `ANTHROPIC_API_KEY` |
   | Google | `gemini` | `GEMINI_API_KEY` |
   | OpenAI | `openai` | `OPENAI_API_KEY` |

   Each comes with a big model and a small one already chosen, listed in `models/models.toml`. So far only `claude` has been tried with hearth, so with another, start with a short run.
2. Get an API key from the provider. Make a key just for hearth, so you can see and limit what it spends.
3. In `.env`, set `HEARTH_PROVIDER` to the provider's name, put your key in the setting beside it, and set `HEARTH_DAILY_ALLOWANCE_USD` (see below).
4. Start hearth without `--mind scripted`:

   ```shell
   uv run --env-file .env hearth run
   ```

## Set the allowance

`HEARTH_DAILY_ALLOWANCE_USD` is the most hearth may spend in a real day, starting over at midnight your time (3.00 if left empty). Past three quarters of it, your creature uses only its small model; once it is all spent, it carries on with simple rules until the next day. The **Who it is** page shows what the day has cost so far. For what costs what, see [Thinking and costs](../explanation/thinking-and-costs.md).

## Choose other models

Set `HEARTH_WRITING_MODEL` (the big model, for its writing and making) and `HEARTH_ROUTINE_MODEL` (the small one, for everything else) in `.env`, as the provider names them. A model chosen there needs its prices in `models/models.toml`, which the file's top explains, or hearth will not start: the allowance counts every call.

## Run a model on your own machine

A model on your own machine costs nothing, so the allowance does not apply.

1. Run a server that speaks the OpenAI API, and load a model in it. These listen here by default:

   | Server | Address |
   | --- | --- |
   | LM Studio | `http://localhost:1234/v1` |
   | llama.cpp's llama-server | `http://localhost:8080/v1` |
   | Ollama | `http://localhost:11434/v1` |
   | vLLM | `http://localhost:8000/v1` |

2. In `.env`, set:
   - `HEARTH_PROVIDER=local`
   - `HEARTH_PROVIDER_ADDRESS` to the server's address
   - `HEARTH_WRITING_MODEL` and `HEARTH_ROUTINE_MODEL` to its models, spelled as the server names them (one model can be both)
3. Start hearth without `--mind scripted`.

A model that thinks before answering keeps thinking, which is slower. To turn its thinking off, add the server's own field for it under `extra` in `[providers.local]` in `models/models.toml`.

## Add another service

Any other service that speaks the OpenAI API, such as DeepSeek, Mistral, Qwen or OpenRouter, can be added in `models/models.toml`, with no change to hearth's code:

```toml
[providers.deepseek]
api = "openai"
address = "<its API address, from its documentation>"
key = "DEEPSEEK_API_KEY"
writing = "<its big model>"
routine = "<its small model>"

[prices."<its big model>"]
input = 0.00
output = 0.00

[prices."<its small model>"]
input = 0.00
output = 0.00
```

Fill in the prices, in US dollars per million tokens. If the service differs from OpenAI's own, the top of `models/models.toml` explains the settings for it: `effort = false` for one that rejects `reasoning_effort`, `length = "max_tokens"` for one that uses `max_tokens`, and `extra` for any field it needs.

Then, in `.env`, set `HEARTH_PROVIDER=deepseek` and `DEEPSEEK_API_KEY` to your key, and start hearth.

## What a model needs

Whichever you use, check that the model can do these:

- **Answer in a set shape.** Most of hearth's calls ask for JSON in an exact shape (structured output, such as the OpenAI API's `json_schema` response format). A server that cannot do this fails those calls, and your creature does without them: its choices fall back to simple rules, and what it would have written is not written.
- **See pictures.** After painting, the big model looks at the picture, and the small one checks it before it is kept. With a model that only reads text, no painting is ever kept.
- **Search the web, if you want it to look things up.** Only `claude` can search by itself. With any provider, [SearXNG](set-up-searxng.md) searches for free.
