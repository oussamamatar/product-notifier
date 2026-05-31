import json
import logging
import re
from typing import List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .base import BaseScraper, Listing

logger = logging.getLogger(__name__)


class OLXLebanonScraper(BaseScraper):
    SOURCE_NAME = "OLX Lebanon"
    SOURCE_ID = "olx_lb"
    BASE_URL = "https://www.olx.com.lb"
    SEARCH_URL = "https://www.olx.com.lb/vehicles/cars-for-sale/"
    MAX_PAGES = 3

    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }

    def scrape(self) -> List[Listing]:
        """Scrape listings from the search pages' embedded Next.js data."""
        logger.info("Starting OLX Lebanon scrape")

        listings = self._scrape_via_html()
        if listings:
            logger.info("OLX Lebanon scrape returned %d listings", len(listings))
        else:
            logger.warning("OLX Lebanon scrape returned 0 results")
        return listings

    # ── Search pages → embedded Next.js JSON ─────────────────────

    def _scrape_via_html(self) -> List[Listing]:
        all_listings: List[Listing] = []

        for page_num in range(1, self.MAX_PAGES + 1):
            url = (
                self.SEARCH_URL if page_num == 1
                else f"{self.SEARCH_URL}?page={page_num}"
            )
            try:
                resp = requests.get(url, headers=self.HEADERS, timeout=15)
                resp.raise_for_status()
                soup = BeautifulSoup(resp.text, "html.parser")

                next_data = soup.find("script", id="__NEXT_DATA__")
                page_listings: List[Listing] = []
                if next_data and next_data.string:
                    page_listings = self._parse_next_data(next_data.string)

                # Fall back to raw HTML cards if the embedded data is missing.
                if not page_listings:
                    items = (
                        soup.select("[data-aut-id='itemBox']")
                        or soup.select("[data-testid='listing-card']")
                        or soup.select("li[data-aut-id]")
                        or soup.select("article")
                    )
                    page_listings = [
                        listing
                        for el in items
                        if (listing := self._parse_html_element(el)) is not None
                    ]

                logger.info("OLX page %d: %d listings", page_num, len(page_listings))
                if not page_listings:
                    if page_num == 1:
                        logger.warning(
                            "No listings found on page 1. Page title: %s",
                            soup.title.string if soup.title else "N/A",
                        )
                    break

                all_listings.extend(page_listings)

            except Exception as exc:
                logger.error("Scrape failed on page %d: %s", page_num, exc, exc_info=True)
                break

        return all_listings

    def _parse_next_data(self, script_content: str) -> List[Listing]:
        """Extract listings from a Next.js __NEXT_DATA__ script tag.

        Listings live at props.pageProps.initialState.search.ads.hits — an
        Algolia-style payload where the organic results are under ``hits``
        (paid Elite/Featured placements are in separate ``eliteAds`` /
        ``featuredAds`` arrays, so ``hits`` needs no promo filtering).
        """
        try:
            data = json.loads(script_content)
            search = (
                data.get("props", {})
                .get("pageProps", {})
                .get("initialState", {})
                .get("search", {})
            )
            hits = search.get("ads", {}).get("hits", [])
            if not hits:
                return []

            return [
                listing
                for hit in hits
                if (listing := self._parse_hit(hit)) is not None
            ]
        except Exception as exc:
            logger.debug("__NEXT_DATA__ parsing failed: %s", exc)
            return []

    def _parse_hit(self, hit: dict) -> Optional[Listing]:
        """Parse a single search hit from the embedded Algolia payload."""
        try:
            if hit.get("state") not in (None, "active"):
                return None

            listing_id = str(hit.get("externalID") or hit.get("id") or "")
            if not listing_id:
                return None

            # Per-attribute display values, e.g. {"year": "2016", "price": "10,500"}.
            fields = {
                f.get("attribute"): f.get("formattedValue")
                for f in hit.get("formattedExtraFields", [])
            }

            # The top-level `price` field reads "0.00"; the real price is here.
            price_val = fields.get("price")
            price = f"USD {price_val}" if price_val else ""

            mileage_val = fields.get("mileage")
            mileage = f"{mileage_val} km" if mileage_val else ""

            # Location is a list of levels (country → region → city);
            # skip the country level and show the most specific parts.
            location = ", ".join(
                loc["name"]
                for loc in hit.get("location", [])
                if isinstance(loc, dict) and loc.get("level", 0) >= 1 and loc.get("name")
            )

            slug = hit.get("slug", "")
            url = urljoin(self.BASE_URL, f"/ad/{slug}-ID{listing_id}.html")

            return Listing(
                listing_id=listing_id,
                source=self.SOURCE_ID,
                title=hit.get("title", ""),
                price=price,
                url=url,
                location=location,
                year=str(fields.get("year", "")),
                mileage=mileage,
                fuel_type=fields.get("petrol", "") or "",
            )
        except Exception as exc:
            logger.debug("Failed to parse hit: %s", exc)
            return None

    @staticmethod
    def _is_promoted_html(el) -> bool:
        """Detect Elite/Featured badge elements inside a listing card."""
        for node in el.find_all(string=True):
            text = node.strip().lower()
            if text in ("elite", "featured"):
                parent_label = (node.parent or el).get("aria-label", "")
                if parent_label not in ("Title", "Subtitle"):
                    return True
        return False

    def _parse_html_element(self, el) -> Optional[Listing]:
        """Parse a single listing card from raw HTML, skipping promoted ads."""
        try:
            if self._is_promoted_html(el):
                return None

            link = el.find("a", href=True)
            if not link:
                return None

            href = link["href"]
            url = urljoin(self.BASE_URL, href)

            id_match = re.search(r"ID(\d+)", href)
            listing_id = id_match.group(1) if id_match else href

            title_el = el.select_one("[aria-label=Title] h2")
            title = title_el.get_text(strip=True) if title_el else ""

            price_el = el.select_one("[aria-label=Price] span")
            price = price_el.get_text(strip=True) if price_el else ""

            year_el = el.select_one("[aria-label=Year]")
            year = year_el.get_text(strip=True) if year_el else ""

            mileage_el = el.select_one("[aria-label=Mileage]")
            mileage = mileage_el.get_text(strip=True) if mileage_el else ""

            fuel_el = el.select_one("[aria-label=FuelType]")
            fuel_type = fuel_el.get_text(strip=True) if fuel_el else ""

            location = ""
            loc_el = el.select_one("[aria-label=Location]")
            if loc_el:
                location = loc_el.get_text(strip=True).split("•")[0].strip()

            if not title:
                return None

            return Listing(
                listing_id=str(listing_id),
                source=self.SOURCE_ID,
                title=title,
                price=price,
                url=url,
                location=location,
                year=year,
                mileage=mileage,
                fuel_type=fuel_type,
            )
        except Exception as exc:
            logger.debug("Failed to parse HTML element: %s", exc)
            return None
