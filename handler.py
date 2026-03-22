import json
import logging

from src.config import Config
from src.notifiers.telegram import TelegramNotifier
from src.scrapers.base import parse_price, parse_year
from src.scrapers.olx_lebanon import OLXLebanonScraper
from src.storage.dynamodb import DynamoDBStorage

logger = logging.getLogger()
logger.setLevel(logging.INFO)

config = Config()
storage = DynamoDBStorage(config)
notifier = TelegramNotifier(config)

SCRAPERS = [
    OLXLebanonScraper(),
]


def _filter_listings(listings, subscriber):
    """Filter listings by a subscriber's price and year preferences."""
    p_min = subscriber.get("price_min")
    p_max = subscriber.get("price_max")
    y_min = subscriber.get("year_min")
    y_max = subscriber.get("year_max")

    if all(v is None for v in (p_min, p_max, y_min, y_max)):
        return listings

    filtered = []
    for listing in listings:
        if p_min is not None or p_max is not None:
            price = parse_price(listing.price)
            if price is not None:
                if p_min and price < float(p_min):
                    continue
                if p_max and price > float(p_max):
                    continue

        if y_min is not None or y_max is not None:
            year = parse_year(listing.year)
            if year is not None:
                if y_min and year < int(y_min):
                    continue
                if y_max and year > int(y_max):
                    continue

        filtered.append(listing)
    return filtered


def scrape_handler(event, context):
    """EventBridge hourly trigger — scrape every source and notify subscribers."""
    logger.info("Scrape triggered")
    total_new = 0
    subscribers = storage.get_active_subscribers()

    if not subscribers:
        logger.info("No active subscribers — skipping notifications")

    for scraper in SCRAPERS:
        try:
            listings = scraper.scrape()
            logger.info("%s: scraped %d listings", scraper.SOURCE_NAME, len(listings))

            new_listings = storage.filter_new_listings(listings)
            logger.info("%s: %d are new", scraper.SOURCE_NAME, len(new_listings))

            if not new_listings:
                continue

            storage.save_listings(new_listings)
            total_new += len(new_listings)

            for sub in subscribers:
                filtered = _filter_listings(new_listings, sub)
                if filtered:
                    notifier.send_listings(
                        sub["chat_id"], filtered, scraper.SOURCE_NAME
                    )
        except Exception:
            logger.exception("Error scraping %s", scraper.SOURCE_NAME)

    return {
        "statusCode": 200,
        "body": json.dumps({"new_listings": total_new}),
    }


def bot_handler(event, context):
    """Lambda Function URL — handle Telegram bot commands via webhook."""
    try:
        body = json.loads(event.get("body", "{}"))
        message = body.get("message")
        if not message:
            return {"statusCode": 200}

        chat_id = str(message["chat"]["id"])
        username = message["chat"].get("username", "")
        first_name = message["chat"].get("first_name", "")
        text = (message.get("text") or "").strip()

        if text == "/start":
            storage.add_subscriber(chat_id, username)
            notifier.send_message(
                chat_id,
                f"👋 Welcome{', ' + first_name if first_name else ''}!\n\n"
                "You're now subscribed to car listing notifications from "
                "<b>OLX Lebanon</b>.\n\n"
                "You'll receive new listings every hour.\n\n"
                "<b>Commands:</b>\n"
                "/stop — Unsubscribe\n"
                "/status — Check your subscription\n"
                "/minprice — Set minimum price\n"
                "/maxprice — Set maximum price\n"
                "/clearprice — Remove price filter\n"
                "/minyear — Set minimum year\n"
                "/maxyear — Set maximum year\n"
                "/clearyear — Remove year filter",
            )

        elif text == "/stop":
            storage.remove_subscriber(chat_id)
            notifier.send_message(
                chat_id,
                "🔕 You've been unsubscribed.\nSend /start anytime to resubscribe.",
            )

        elif text.startswith("/minprice"):
            parts = text.split()
            if len(parts) != 2:
                notifier.send_message(chat_id, "Usage: <code>/minprice 10000</code>")
            else:
                try:
                    val = int(float(parts[1]))
                    storage.set_filter(chat_id, "price_min", val)
                    notifier.send_message(
                        chat_id, f"💰 Min price set: <b>USD {val:,}</b>"
                    )
                except ValueError:
                    notifier.send_message(chat_id, "Please provide a valid number.")

        elif text.startswith("/maxprice"):
            parts = text.split()
            if len(parts) != 2:
                notifier.send_message(chat_id, "Usage: <code>/maxprice 30000</code>")
            else:
                try:
                    val = int(float(parts[1]))
                    storage.set_filter(chat_id, "price_max", val)
                    notifier.send_message(
                        chat_id, f"💰 Max price set: <b>USD {val:,}</b>"
                    )
                except ValueError:
                    notifier.send_message(chat_id, "Please provide a valid number.")

        elif text == "/clearprice":
            storage.clear_price_filter(chat_id)
            notifier.send_message(
                chat_id, "💰 Price filter removed. You'll receive all listings."
            )

        elif text.startswith("/minyear"):
            parts = text.split()
            if len(parts) != 2:
                notifier.send_message(chat_id, "Usage: <code>/minyear 2015</code>")
            else:
                try:
                    val = int(parts[1])
                    storage.set_filter(chat_id, "year_min", val)
                    notifier.send_message(
                        chat_id, f"📅 Min year set: <b>{val}</b>"
                    )
                except ValueError:
                    notifier.send_message(chat_id, "Please provide a valid year.")

        elif text.startswith("/maxyear"):
            parts = text.split()
            if len(parts) != 2:
                notifier.send_message(chat_id, "Usage: <code>/maxyear 2020</code>")
            else:
                try:
                    val = int(parts[1])
                    storage.set_filter(chat_id, "year_max", val)
                    notifier.send_message(
                        chat_id, f"📅 Max year set: <b>{val}</b>"
                    )
                except ValueError:
                    notifier.send_message(chat_id, "Please provide a valid year.")

        elif text == "/clearyear":
            storage.clear_year_filter(chat_id)
            notifier.send_message(
                chat_id, "📅 Year filter removed. You'll receive all model years."
            )

        elif text == "/status":
            sub = storage.get_subscriber(chat_id)
            if sub and sub.get("is_active"):
                p_min = sub.get("price_min")
                p_max = sub.get("price_max")
                lo_p = f"USD {int(p_min):,}" if p_min else "Any"
                hi_p = f"USD {int(p_max):,}" if p_max else "Any"

                y_min = sub.get("year_min")
                y_max = sub.get("year_max")
                lo_y = str(int(y_min)) if y_min else "Any"
                hi_y = str(int(y_max)) if y_max else "Any"

                notifier.send_message(
                    chat_id,
                    f"📊 <b>Status:</b> Active\n"
                    f"📅 Subscribed since: {sub['subscribed_at'][:10]}\n\n"
                    f"💰 Min price: {lo_p}\n"
                    f"💰 Max price: {hi_p}\n"
                    f"📅 Min year: {lo_y}\n"
                    f"📅 Max year: {hi_y}",
                )
            else:
                notifier.send_message(
                    chat_id,
                    "📊 <b>Status:</b> Not subscribed\nSend /start to subscribe.",
                )

        elif text == "/help":
            notifier.send_message(
                chat_id,
                "🚗 <b>Car Listing Notifier</b>\n\n"
                "<b>Commands:</b>\n"
                "/start — Subscribe to notifications\n"
                "/stop — Unsubscribe\n"
                "/status — Check your subscription\n"
                "/minprice — Set minimum price\n"
                "/maxprice — Set maximum price\n"
                "/clearprice — Remove price filter\n"
                "/minyear — Set minimum year\n"
                "/maxyear — Set maximum year\n"
                "/clearyear — Remove year filter\n"
                "/help — Show this list",
            )

        else:
            notifier.send_message(
                chat_id,
                "Unknown command. Send /help for a list of commands.",
            )

        return {"statusCode": 200}

    except Exception:
        logger.exception("Error handling bot update")
        return {"statusCode": 200}
