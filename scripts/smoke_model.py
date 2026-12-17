"""Real Compose network/API smoke test; no Telegram message is sent."""

import asyncio
import json
import os
import tempfile
from pathlib import Path

from study_journal.core.journal import Questions, Store


async def main():
    with tempfile.TemporaryDirectory() as directory:
        store = Store()
        await store.open(str(Path(directory) / "smoke.db"))
        questions = Questions(
            store, os.environ["MODEL_API_BASE"], os.environ["MODEL_ID"], os.environ.get("MODEL_API_KEY", "")
        )
        questions.start()
        try:
            future = await questions.submit(1, "I studied Python lists for 20 minutes and wrote three examples.")
            answer = await asyncio.wait_for(future, 40)
            if not answer:
                raise RuntimeError("Model request failed")
            print(json.dumps({"answer": answer, "stats": await store.stats(1)}))
        finally:
            await questions.close()
            await store.close()


if __name__ == "__main__":
    asyncio.run(main())
