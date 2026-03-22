"""Run the scraper locally to test that listings are being parsed correctly.

This does NOT require AWS credentials or DynamoDB — it only tests the scraper.

Usage:
    pip install -r requirements.txt
    python run_local.py
"""

import sys
import io

if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from src.scrapers.olx_lebanon import OLXLebanonScraper


def main():
    scraper = OLXLebanonScraper()
    listings = scraper.scrape()

    print(f"\nFound {len(listings)} listings:\n")
    for i, listing in enumerate(listings, 1):
        print(f"  {i}. {listing.title}")
        if listing.price:
            print(f"     Price: {listing.price}")
        details = [d for d in (listing.year, listing.mileage, listing.fuel_type) if d]
        if details:
            print(f"     {' · '.join(details)}")
        if listing.location:
            print(f"     Location: {listing.location}")
        print(f"     URL: {listing.url}")
        print()


if __name__ == "__main__":
    main()
