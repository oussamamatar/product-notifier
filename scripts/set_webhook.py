"""Register the Lambda Function URL as the Telegram bot webhook.

Usage:
    python scripts/set_webhook.py <BOT_TOKEN> <WEBHOOK_URL>

BOT_TOKEN   — from @BotFather on Telegram
WEBHOOK_URL — the BotWebhookUrl output from `sam deploy`
"""

import sys

import requests


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)

    token, webhook_url = sys.argv[1], sys.argv[2]
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/setWebhook",
        json={"url": webhook_url},
    )
    data = resp.json()

    if data.get("ok"):
        print(f"Webhook set successfully: {webhook_url}")
    else:
        print(f"Failed to set webhook: {data}")
        sys.exit(1)


if __name__ == "__main__":
    main()
