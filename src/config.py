import os


class Config:
    TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    DYNAMODB_SUBSCRIBERS_TABLE = os.environ.get(
        "DYNAMODB_SUBSCRIBERS_TABLE", "ProductNotifierSubscribers"
    )
    DYNAMODB_LISTINGS_TABLE = os.environ.get(
        "DYNAMODB_LISTINGS_TABLE", "ProductNotifierListings"
    )
    LISTING_TTL_DAYS = int(os.environ.get("LISTING_TTL_DAYS", "7"))
