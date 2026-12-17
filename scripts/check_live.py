import os

import httpx

try:
    data = httpx.get("https://api.telegram.org/bot" + os.environ["TELEGRAM_BOT_TOKEN"] + "/getMe", timeout=15).json()
    print("Telegram authentication:", bool(data.get("ok")))
    if data.get("ok"):
        print("Username:", data["result"]["username"])
except Exception as exc:
    print("Telegram check failed:", type(exc).__name__)
