"""Small command-line interface for running and checking the bot."""

import argparse
import asyncio
import os
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Study journal bot")
    parser.add_argument("command", choices=["run", "check"])
    args = parser.parse_args()
    if args.command == "run":
        from study_journal.telegram.handlers import main as bot_main

        asyncio.run(bot_main())
        return
    required = ("TELEGRAM_BOT_TOKEN", "MODEL_API_BASE", "MODEL_ID")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        parser.error("Missing environment variables: " + ", ".join(missing))
    if not os.environ["MODEL_API_BASE"].startswith(("http://", "https://")):
        parser.error("MODEL_API_BASE must be an HTTP URL")
    database = Path(os.getenv("DATABASE_PATH", "data/journal.db"))
    print(f"Configuration valid; database path: {database}")


if __name__ == "__main__":
    main()
