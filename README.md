# Product Notifier

Serverless car listing notifier that scrapes websites hourly and sends new listings to subscribers via a Telegram bot. Built entirely on AWS free tier.

Currently scrapes [OLX Lebanon](https://www.olx.com.lb/vehicles/cars-for-sale/), with an extensible architecture for adding more websites.

## Architecture

```
EventBridge (hourly cron)
         |
         v
┌──────────────────┐     ┌────────────────┐     ┌──────────────┐
│  Scraper Lambda  │ --> │    DynamoDB    │ --> │   Telegram   │
│ (scrape + diff)  │     │ (dedup store)  │     │   Bot API    │
└──────────────────┘     └────────────────┘     └──────────────┘

Telegram user --> Bot Lambda (Function URL) --> DynamoDB (subscribers)
```

| AWS Service         | Role                                | Cost                       |
|---------------------|-------------------------------------|----------------------------|
| Lambda              | Scraper + bot webhook handler       | Always free                |
| EventBridge         | Hourly cron trigger                 | Free                       |
| DynamoDB            | Stores listings + subscribers       | Always free                |
| Lambda Function URL | HTTPS endpoint for Telegram webhook | Free (included in Lambda)  |

## Project Structure

```
product_notifier/
├── src/
│   ├── scrapers/
│   │   ├── base.py              # Listing model, parse_price/parse_year, abstract scraper
│   │   └── olx_lebanon.py       # OLX Lebanon scraper (API + HTML fallback, pagination)
│   ├── notifiers/
│   │   └── telegram.py          # Telegram message formatting + sending
│   ├── storage/
│   │   └── dynamodb.py          # DynamoDB operations (subscribers + listings)
│   └── config.py                # Environment-based configuration
├── handler.py                   # Lambda entry points (scrape_handler, bot_handler)
├── template.yaml                # AWS SAM infrastructure-as-code
├── requirements.txt
├── run_local.py                 # Test the scraper locally (no AWS needed)
└── scripts/
    └── set_webhook.py           # Register Telegram webhook after deploy
```

## Prerequisites

- **Python 3.12+**
- **AWS CLI** configured with credentials (`aws configure`)
- **AWS SAM CLI** ([install guide](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html))
- **Telegram bot token** (see below)

## Setup

### 1. Create a Telegram Bot

1. Open Telegram and search for **@BotFather**
2. Send `/newbot`
3. Choose a display name (e.g. "Car Notifier LB")
4. Choose a username (must end in `bot`, e.g. `car_notifier_lb_bot`)
5. Copy the API token — you'll need it for deployment

### 2. Set Up Virtual Environment

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 3. Test the Scraper Locally

```bash
python run_local.py
```

This runs the OLX Lebanon scraper and prints results to the console. No AWS credentials needed.

### 4. Deploy to AWS

```bash
sam build
sam deploy --guided
```

During guided deploy, you'll be prompted for:
- **Stack name**: `product-notifier` (or anything you like)
- **AWS Region**: your preferred region
- **TelegramBotToken**: paste the token from step 1
- **Confirm changes**: yes
- **Allow SAM to create IAM roles**: yes
- **BotFunction Function Url without auth**: yes

SAM will output the **BotWebhookUrl** — copy it for the next step.

### 5. Register the Telegram Webhook

```bash
python scripts/set_webhook.py <YOUR_BOT_TOKEN> <BotWebhookUrl from deploy output>
```

This tells Telegram to forward all messages sent to your bot to the Lambda Function URL.

### 6. Subscribe

Open your bot in Telegram and send `/start`. You'll receive new car listings every hour.

### Updating

After making code changes, redeploy with:

```bash
sam build && sam deploy
```

No need to delete the stack — SAM updates in place, preserving your DynamoDB data.

## Bot Commands

| Command              | Example              | Description                          |
|----------------------|----------------------|--------------------------------------|
| `/start`             |                      | Subscribe to notifications           |
| `/stop`              |                      | Unsubscribe                          |
| `/status`            |                      | Check subscription and active filters|
| `/minprice <amount>` | `/minprice 10000`    | Set minimum price (USD)              |
| `/maxprice <amount>` | `/maxprice 30000`    | Set maximum price (USD)              |
| `/clearprice`        |                      | Remove price filter                  |
| `/minyear <year>`    | `/minyear 2015`      | Set minimum model year               |
| `/maxyear <year>`    | `/maxyear 2020`      | Set maximum model year               |
| `/clearyear`         |                      | Remove year filter                   |
| `/help`              |                      | Show list of commands                |

Filters are per-subscriber and can be combined. For example, setting `/minprice 10000` and `/maxyear 2020` will only notify you about cars under USD 10,000+ from 2020 or older.

## Adding More Websites

1. Create a new scraper in `src/scrapers/` that extends `BaseScraper`
2. Implement the `scrape()` method returning a list of `Listing` objects
3. Add it to the `SCRAPERS` list in `handler.py`

```python
from src.scrapers.my_new_scraper import MyNewScraper

SCRAPERS = [
    OLXLebanonScraper(),
    MyNewScraper(),
]
```

## Configuration

All configuration is via environment variables (set in `template.yaml`):

| Variable                      | Default                        | Description                      |
|-------------------------------|--------------------------------|----------------------------------|
| `TELEGRAM_BOT_TOKEN`         | —                              | Bot token from @BotFather        |
| `DYNAMODB_SUBSCRIBERS_TABLE` | `ProductNotifierSubscribers`   | DynamoDB table for subscribers   |
| `DYNAMODB_LISTINGS_TABLE`    | `ProductNotifierListings`      | DynamoDB table for listings      |
| `LISTING_TTL_DAYS`           | `7`                            | Auto-delete listings after N days|

## Changing the Schedule

Edit the `Schedule` property in `template.yaml`:

```yaml
# Every 30 minutes
Schedule: rate(30 minutes)

# Every 2 hours
Schedule: rate(2 hours)

# Specific cron (e.g. 9am-9pm every hour, UTC)
Schedule: cron(0 9-21 * * ? *)
```

Then redeploy with `sam build && sam deploy`.

## Cleanup

To tear down all AWS resources:

```bash
sam delete --stack-name product-notifier
```

To remove the Telegram bot, send `/deletebot` to @BotFather.

## DynamoDB Schema

### Subscribers Table

| Field          | Type    | Key | Description                      |
|----------------|---------|-----|----------------------------------|
| `chat_id`      | String  | PK  | Telegram chat ID                 |
| `username`     | String  |     | Telegram username                |
| `subscribed_at`| String  |     | ISO timestamp                    |
| `is_active`    | Boolean |     | Receiving notifications          |
| `price_min`    | Number  |     | Min price filter (optional)      |
| `price_max`    | Number  |     | Max price filter (optional)      |
| `year_min`     | Number  |     | Min year filter (optional)       |
| `year_max`     | Number  |     | Max year filter (optional)       |

### Listings Table

| Field        | Type   | Key | Description                         |
|--------------|--------|-----|-------------------------------------|
| `listing_id` | String | PK  | Unique ID from listing URL          |
| `source`     | String | SK  | Website identifier (e.g. `olx_lb`) |
| `title`      | String |     | Listing title                       |
| `price`      | String |     | Listed price                        |
| `url`        | String |     | Direct link to listing              |
| `location`   | String |     | Seller location                     |
| `year`       | String |     | Model year                          |
| `mileage`    | String |     | Odometer reading                    |
| `fuel_type`  | String |     | Fuel type                           |
| `scraped_at` | String |     | When the listing was first seen     |
| `ttl`        | Number | TTL | Auto-deletes after 7 days           |

## License

MIT
