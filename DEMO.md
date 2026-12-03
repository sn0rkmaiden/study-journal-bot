# Course demo checklist

Current working copy: C:\Users\Alice\Documents\Codex\study-journal. The earlier OneDrive copy is unchanged and does not include bucket 3.

## Verified locally

- Docker Compose bot image builds.
- All 15 tests pass on Windows and in a temporary Linux Docker container.
- Real aiogram update routing tested with simulated updates, fake Telegram transport and mocked model HTTP. Commands tested: /start, /reflection, /schedule (set/show/invalid/off), /stats, unknown command; also text entries, private-user isolation and ignored group messages.
- Fixed same-second reflection omission by preserving subsecond window boundaries in SQLite comparisons.

## Live demo, not yet performed

1. Put a real BotFather token into `.env` locally. Do not send or commit the token.
2. Follow README model setup and Compose startup instructions. Model downloads may require the transfer approach established in earlier trials.
3. Send /start, then a short study entry. Confirm the saved notice and a model question.
4. Send /reflection. Confirm the entry appears immediately.
5. Configure /schedule with your timezone and a time a few minutes ahead on today's weekday; check automatic delivery.
6. Restart the bot; confirm saved entries, schedule and usage persist and the same scheduled delivery is not repeated.
7. Test /skip and /stats, then set the intended weekly schedule.

Historical bucket-3 checkpoint: the full Compose stack with real Ollama and live Telegram was subsequently tested on 20 November 2026. A revised locked-dependency bot image was built and smoke-tested against Ollama on 3 December 2026. Automatic scheduled delivery remains untested live. No publication occurred.

Paused at bucket 3 review checkpoint.
