# Study Journal Bot

An English-language Telegram study journal. Users record study notes, receive an optional contextual question from Qwen2.5-1.5B-Instruct, and request or schedule factual weekly reflections. The model generates questions; SQLite and application code handle message history, schedules, counts, and delivery records.

## Architecture and decisions

```text
Telegram ↔ aiogram bot ── SQLite (messages, usage, schedules, deliveries)
                    │
                    └─ bounded, single-worker queue → OpenAI-compatible HTTP API → Ollama CPU
```

SQLite keeps the course demo simple and persists state across restarts. One worker bounds CPU inference; a per-user cooldown reduces bursts. The model endpoint and ID come from environment variables, so another compatible service can replace Ollama without code changes. Weekly summaries use saved text and code-derived counts because model-written factual summaries were unreliable in testing.

## One-command demo after setup

Prerequisites: Docker Compose v2, internet for the first image/model download, a Telegram bot token from @BotFather, and a CPU machine with up to 24 GB RAM. Copy `.env.example` to `.env` and set `TELEGRAM_BOT_TOKEN` locally. Keep `.env` private. The model is installed into the Compose volume once with the setup steps below. Thereafter, run:

```powershell
docker compose up -d --build
```

Open your bot in Telegram; use `/start`, send a study entry, then try `/reflection`, `/stats`, and `/schedule sun 19:00 Europe/Moscow`. Docker Compose retains the database and model in named volumes. To stop: `docker compose down` (without `-v`). On this machine, prefix shell commands with `rtk` per local instructions.

## Weekly reflections

- `/reflection` returns a factual review of the preceding seven local days ending now (start inclusive, end exclusive). A five-second cooldown applies to manual requests.
- `/schedule sun 19:00 Europe/Moscow` enables weekly delivery. Use any mon–sun weekday, 24-hour HH:MM, and IANA timezone. `/schedule` displays settings and next delivery; `/schedule off` disables delivery. Manual reviews use UTC if no schedule is configured.
- Counts include all saved user messages, including follow-up replies, not inferred study sessions. The review reports days with messages and quotes at most five recent excerpts. It does not infer study duration from free text. A fixed reflection question closes the review; daily entry questions remain LLM-generated.
- Empty weeks are handled without the LLM. Settings, next due time, and delivery records persist in SQLite. Scheduler checks every 30 seconds while the bot runs. After downtime, one catch-up review covers the seven days preceding recovery; missed older weeks are not sent separately.
- DST: nonexistent wall-clock times move forward by the clock gap; repeated times use the first occurrence. Delivery can be delayed by polling or Telegram network latency.
- Delivery is claimed before sending to suppress duplicates across restarts. Failed or interrupted sends are recorded/left claimed and are not automatically retried that week; `/reflection` provides manual recovery. This course version favors avoiding duplicate messages over guaranteed delivery. Run one bot process per database.

## Run locally with Docker Compose

The bot image is also available on [Docker Hub](https://hub.docker.com/r/sn0rkmaiden/study-journal-bot):

```powershell
docker pull sn0rkmaiden/study-journal-bot:latest
```

The Compose steps below build the bot locally and run it alongside Ollama. The published image contains the bot, not the Qwen model; Ollama downloads the model separately.

Copy `.env.example` to `.env` and fill in your Telegram bot token. Never commit it. For the first run, start Docker Desktop and run these commands from the project folder:

```powershell
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5:1.5b
docker compose exec ollama ollama create journal-qwen-t4 -f /setup/Modelfile
docker compose up -d --build bot
```

The model setup is needed only once because the model volume persists. For later runs, use `docker compose up -d --build`.

The bot reads MODEL_API_BASE and MODEL_ID exclusively from environment variables. Optional MODEL_API_KEY supports authenticated endpoints. Compose uses CPU-only Ollama, four model threads, one inference worker, and persistent model/database volumes. Services have a combined configured RAM cap of 20.5 GiB; runtime memory depends on the host and Docker. No GPU is required. The Ollama image tag is currently `latest`; pin it for a strictly reproducible final submission.

## View saved data

The live SQLite database is `/data/journal.db` in the bot container, stored in the `journal-data` volume. From the project folder, make a consistent local copy for [DB Browser for SQLite](https://sqlitebrowser.org/dl/):

```powershell
docker compose stop bot
docker compose cp bot:/data/journal.db .\journal-view.db
docker compose up -d bot
```

Open `journal-view.db` in DB Browser, then select **Browse Data → messages**. Rows with `role` set to `user` are study notes and replies; `assistant` rows are generated questions. The copy is a snapshot, so repeat these commands to see newer messages. Do not upload the database: it contains personal journal text. The `*.db*` Git ignore rule excludes this copy.

## Developer commands

```powershell
uv sync --frozen
uv run study-journal check
uv run pytest --cov=journal --cov=reflections --cov-report=term-missing --cov-fail-under=70
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pre-commit install
```

`study-journal run` starts Telegram polling. `check` validates required environment settings without contacting Telegram. The lock file fixes Python dependencies. GitHub Actions runs tests, coverage, lint, type checks, and Docker image build on pushes and pull requests.

## Behavior and limits

- Plain text is stored, including answers to follow-ups. Last six saved messages form dialogue context; each user message is limited to 1,000 characters. These can still exceed a model context budget, so long conversations may lose older context.
- Five-second per-user cooldown rejects rapid messages without saving. Queue overload saves the message but omits its question. One request per user may be pending; queue capacity is eight waiting jobs, plus one active job.
- `/skip` suppresses a pending reply but cannot stop an already-running server inference. Saved content remains. Rate-limit state and queue are in memory and reset on restart. Entries and usage persist in SQLite.
- Model HTTP failures preserve entries and show a friendly notice. Model timeout is 30 seconds. There are no automatic retries.
- JSON application events record queue wait, queue depth, latency and error type, without diary content or tokens. SQLite stores request success/failure and reported token usage; missing usage is not treated as a measured zero.
- SQLite contains personal diary text unencrypted. Use synthetic entries for the course demo or protect the local volume appropriately.
- Generated questions may be awkward or mistaken. This is a course prototype, not academic assessment.

## Checks

Tests run with pytest, including existing unittest-style fixtures and mocked HTTP/Telegram boundaries. Local live Telegram and real Ollama were demonstrated on 20 November 2026 for entry, model question, `/reflection`, and `/stats`. On 3 December 2026, the revised locked-dependency image built, passed its CLI check and a real Ollama request, and replaced the local bot container. Automatic scheduled delivery was tested in code but not live. The source repository and bot image are published on GitHub and Docker Hub, respectively.
