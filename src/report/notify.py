"""Telegram bildirimi (opsiyonel; .env'de TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID doluysa)."""
from __future__ import annotations

import requests

from src.config import env, get_logger

log = get_logger("notify")


def send_telegram(text: str) -> bool:
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    try:
        for i in range(0, len(text), 3900):
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              data={"chat_id": chat, "text": text[i:i + 3900], "disable_web_page_preview": True},
                              timeout=20)
            r.raise_for_status()
        return True
    except Exception as e:
        log.warning("Telegram gönderilemedi: %s", e)
        return False
