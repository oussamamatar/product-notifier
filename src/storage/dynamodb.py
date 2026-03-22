import logging
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import boto3

from src.scrapers.base import Listing

logger = logging.getLogger(__name__)


class DynamoDBStorage:
    def __init__(self, config):
        self.dynamodb = boto3.resource("dynamodb")
        self.subscribers_table = self.dynamodb.Table(config.DYNAMODB_SUBSCRIBERS_TABLE)
        self.listings_table = self.dynamodb.Table(config.DYNAMODB_LISTINGS_TABLE)
        self.ttl_days = config.LISTING_TTL_DAYS

    # ── Subscribers ──────────────────────────────────────────────

    def add_subscriber(self, chat_id: str, username: str = ""):
        self.subscribers_table.put_item(
            Item={
                "chat_id": chat_id,
                "username": username,
                "subscribed_at": datetime.now(timezone.utc).isoformat(),
                "is_active": True,
            }
        )
        logger.info("Subscriber added: %s (%s)", chat_id, username)

    def remove_subscriber(self, chat_id: str):
        self.subscribers_table.update_item(
            Key={"chat_id": chat_id},
            UpdateExpression="SET is_active = :val",
            ExpressionAttributeValues={":val": False},
        )
        logger.info("Subscriber deactivated: %s", chat_id)

    def get_subscriber(self, chat_id: str) -> Optional[Dict]:
        resp = self.subscribers_table.get_item(Key={"chat_id": chat_id})
        return resp.get("Item")

    def get_active_subscribers(self) -> List[Dict]:
        resp = self.subscribers_table.scan(
            FilterExpression="is_active = :val",
            ExpressionAttributeValues={":val": True},
        )
        return resp.get("Items", [])

    def set_filter(self, chat_id: str, field: str, value):
        self.subscribers_table.update_item(
            Key={"chat_id": chat_id},
            UpdateExpression=f"SET {field} = :val",
            ExpressionAttributeValues={":val": value},
        )
        logger.info("Filter %s=%s for %s", field, value, chat_id)

    def clear_price_filter(self, chat_id: str):
        self.subscribers_table.update_item(
            Key={"chat_id": chat_id},
            UpdateExpression="REMOVE price_min, price_max",
        )
        logger.info("Price filter cleared for %s", chat_id)

    def clear_year_filter(self, chat_id: str):
        self.subscribers_table.update_item(
            Key={"chat_id": chat_id},
            UpdateExpression="REMOVE year_min, year_max",
        )
        logger.info("Year filter cleared for %s", chat_id)

    # ── Listings ─────────────────────────────────────────────────

    def filter_new_listings(self, listings: List[Listing]) -> List[Listing]:
        """Return only listings we haven't seen before."""
        new: List[Listing] = []
        for listing in listings:
            resp = self.listings_table.get_item(
                Key={"listing_id": listing.listing_id, "source": listing.source},
                ProjectionExpression="listing_id",
            )
            if "Item" not in resp:
                new.append(listing)
        return new

    def save_listings(self, listings: List[Listing]):
        ttl = int(time.time()) + (self.ttl_days * 86400)
        now = datetime.now(timezone.utc).isoformat()

        with self.listings_table.batch_writer() as batch:
            for listing in listings:
                batch.put_item(
                    Item={
                        "listing_id": listing.listing_id,
                        "source": listing.source,
                        "title": listing.title,
                        "price": listing.price,
                        "url": listing.url,
                        "location": listing.location,
                        "year": listing.year,
                        "mileage": listing.mileage,
                        "fuel_type": listing.fuel_type,
                        "scraped_at": now,
                        "ttl": ttl,
                    }
                )
        logger.info("Saved %d listings to DynamoDB", len(listings))
