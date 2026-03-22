import logging
from typing import List

import requests

from src.scrapers.base import Listing

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}"


class TelegramNotifier:
    def __init__(self, config):
        self.token = config.TELEGRAM_BOT_TOKEN
        self.api_url = TELEGRAM_API.format(token=self.token)

    def send_message(self, chat_id: str, text: str, parse_mode: str = "HTML"):
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
        try:
            resp = requests.post(
                f"{self.api_url}/sendMessage", json=payload, timeout=10
            )
            if not resp.ok:
                logger.error("Telegram API %d: %s", resp.status_code, resp.text)
        except Exception as exc:
            logger.error("Failed to send message to %s: %s", chat_id, exc)

    def send_listings(
        self, chat_id: str, listings: List[Listing], source_name: str
    ):
        """Format and send listings in batches of 5 to stay under message limits."""
        batch_size = 5
        header = f"🚗 <b>{len(listings)} new listing(s)</b> from {source_name}\n"

        for i in range(0, len(listings), batch_size):
            batch = listings[i : i + batch_size]
            parts: list[str] = []

            if i == 0:
                parts.append(header)

            for listing in batch:
                lines = [f"<b>{_esc(listing.title)}</b>"]
                if listing.price:
                    lines.append(f"💰 {_esc(listing.price)}")
                details = [
                    d for d in (listing.year, listing.mileage, listing.fuel_type) if d
                ]
                if details:
                    lines.append(" · ".join(_esc(d) for d in details))
                if listing.location:
                    lines.append(f"📍 {_esc(listing.location)}")
                lines.append(f'🔗 <a href="{listing.url}">View listing</a>')
                parts.append("\n".join(lines))

            self.send_message(chat_id, "\n\n".join(parts))


def _esc(text: str) -> str:
    """Escape HTML special chars for Telegram's HTML parse mode."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
