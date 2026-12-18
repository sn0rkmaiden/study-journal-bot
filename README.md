# Study Journal Bot

A Telegram bot for recording study notes. It saves each text message and uses Qwen2.5-1.5B-Instruct to ask one short question about it. Every reply is saved as another journal message; the bot does not grade answers or distinguish replies from new entries.

## Commands

- Send text to save a note and request a model-generated question.
- `/reflection` shows a factual review of the past seven days: message count, days with messages, and up to five excerpts.
- `/schedule sun 19:00 Europe/Moscow` sends that review every Sunday at 19:00 Moscow time. `/schedule` shows the setting; `/schedule off` disables it.
- `/stats` shows saved message and model usage counts. `/position` shows your place in the model queue while a question is pending. `/skip` cancels a pending question. `/myid` shows your Telegram user ID.

The weekly review is built from SQLite data. The model generates questions after notes; it does not write the review's counts or excerpts.

## How it works

```text
Telegram → aiogram bot → SQLite (messages, usage, schedules)
                       → Redis (allowed users, rate limits)
                       → bounded queue → OpenAI-compatible HTTP API → Ollama
```

The bot runs asynchronously. SQLite keeps conversations and weekly settings across restarts. Redis keeps the allowed-user list, per-user token buckets, and a lease for the active bot instance. One worker sends model requests in order, limiting CPU load. `MODEL_API_BASE` and `MODEL_ID` set the OpenAI-compatible model endpoint and model. Docker Compose runs the bot, Redis, and CPU-only Ollama; no GPU is required.

Code is grouped under `study_journal/telegram/` and `study_journal/core/`. Tests are in `tests/`; diagnostics and the load simulation are in `scripts/`.

## Run with Docker Compose

You need Docker Compose, a Telegram token from @BotFather, and a machine with up to 24 GB RAM. From the project folder:

```powershell
Copy-Item .env.example .env
```

Edit `.env`: set `TELEGRAM_BOT_TOKEN` and, if you know it, your numeric ID in `ALLOWED_USER_IDS`. Keep `.env` private. Start Docker Desktop, then run:

```powershell
docker compose up -d redis ollama
docker compose exec ollama ollama pull qwen2.5:1.5b
docker compose exec ollama ollama create journal-qwen-t4 -f /setup/Modelfile
docker compose up -d --build bot
```

The Ollama pull and create commands are needed only the first time. Later, use `docker compose up -d --build`. Stop with `docker compose down`; leave off `-v` to retain the database, Redis state, and model.

For two bot instances on the same Compose host, run `docker compose up -d --build --scale bot=2`. A Redis lease makes one instance handle Telegram polling, model requests, and scheduled reviews; the other waits and takes over if the first stops. Both use the same SQLite volume. This provides failover, not more model throughput.

If you do not know your ID, send `/myid` after starting the bot, then allow it:

```powershell
docker compose exec redis redis-cli SADD bot:allowlist 123456789
```

Replace `123456789` with your ID. Once your ID is allowed, send `/start` and a study note. To remove an ID, use `SREM` instead of `SADD` and also remove it from `ALLOWED_USER_IDS` so the next start does not add it again. Other messages from users outside the Redis allowlist are rejected.

## Rate limit and queue

Each allowed message uses one token from that user's Redis bucket. By default, the bucket holds three tokens and refills one every five seconds. When it is empty, the message is rejected before saving. The Redis check is atomic, so simultaneous messages share the same limit. The queue holds eight waiting model requests plus one active request. The bot reports a queue number after accepting a note; `/position` shows it again until the question arrives. The active request is number 1. If the queue is full, the note is saved but no question is generated for it, so it has no queue position. Change `RATE_LIMIT_BURST`, `RATE_LIMIT_SECONDS`, and `QUEUE_SIZE` in `.env`.

## Load simulation

Install the locked dependencies, then run the mock scenario:

```powershell
uv sync --frozen
uv run python -m scripts.load_test --sweep --messages 2
```

It runs separate scenarios with 1, 2, 3, 5, and 10 concurrent users, each sending two messages through the Redis access check, SQLite, and model queue. It uses an in-memory Redis test server and a mock model delayed by 150 ms; no Telegram or Ollama service is contacted. The report gives rate-limited and queue-overload counts, saved messages, successful model responses, median and 95th-percentile response times, 95th-percentile queue wait, and throughput. It uses a one-token bucket with a 60-second refill to make rate limiting visible. Timings vary by machine and do not represent real model speed.

Results from one local run of the command above:

| Users | Messages | Rate limited | Queue full | Model responses | Median response | P95 response | P95 queue wait | Responses/s |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 1 | 0 | 1 | 156 ms | 156 ms | 0 ms | 5.32 |
| 2 | 4 | 2 | 0 | 2 | 250 ms | 320 ms | 164 ms | 6.10 |
| 3 | 6 | 3 | 0 | 3 | 329 ms | 469 ms | 312 ms | 6.00 |
| 5 | 10 | 5 | 0 | 5 | 469 ms | 763 ms | 594 ms | 6.16 |
| 10 | 20 | 10 | 1 | 9 | 797 ms | 1,360 ms | 1,203 ms | 6.19 |

These timings include the simulated 150 ms model delay and should not be used as Ollama benchmarks.

## View saved messages

The live database is `/data/journal.db` in the bot container. Make a consistent local copy:

```powershell
docker compose stop bot
docker compose cp bot:/data/journal.db .\journal-view.db
docker compose up -d bot
```

Open `journal-view.db` in [DB Browser for SQLite](https://sqlitebrowser.org/dl/) and select **Browse Data → messages**. `user` rows are notes and replies; `assistant` rows are generated questions. The copy is a snapshot and contains personal text. Git ignores `*.db*` files.

## Checks and limits

```powershell
uv run pytest --cov=study_journal.core.journal --cov=study_journal.core.reflections --cov-report=term-missing --cov-fail-under=70
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`. GitHub Actions also checks tests, coverage, lint, types, and the Docker build.

Messages are limited to 1,000 characters; the model sees the last six saved messages and has a 30-second request timeout. Generated questions may be inaccurate. SQLite stores journal text without encryption. The two-instance mode requires the shared SQLite volume on one Compose host. A queued question may be lost during takeover because the queue is in memory. Scheduled delivery was tested in code, but not in a live Telegram demonstration; a failed scheduled send is not automatically retried. The published Docker Hub image belongs to the earlier `main` version and does not include this branch's Redis changes.
