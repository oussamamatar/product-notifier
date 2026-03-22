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
        """Try API first, then embedded JSON, then raw HTML parsing."""
        logger.info("Starting OLX Lebanon scrape")

        for strategy in (
            self._scrape_via_api,
            self._scrape_via_html,
        ):
            listings = strategy()
            if listings:
                logger.info(
                    "%s returned %d listings", strategy.__name__, len(listings)
                )
                return listings

        logger.warning("All scraping strategies returned 0 results")
        return []

    # ── Strategy 1: internal REST API ────────────────────────────

    def _scrape_via_api(self) -> List[Listing]:
        api_url = f"{self.BASE_URL}/api/relevance/v4/search"
        all_listings: List[Listing] = []

        for page in range(self.MAX_PAGES):
            params = {
                "category": "84",
                "location": "1000001",
                "page": str(page),
                "platform": "web-desktop",
                "sorting": "desc-creation",
            }
            try:
                resp = requests.get(
                    api_url, params=params, headers=self.HEADERS, timeout=15
                )
                if resp.status_code != 200:
                    logger.info("API returned status %d on page %d", resp.status_code, page)
                    break

                data = resp.json()
                items = data.get("data", [])
                if not items:
                    logger.info("API returned no items on page %d — end of results", page)
                    break

                page_listings = [
                    listing
                    for item in items
                    if (listing := self._parse_api_item(item)) is not None
                ]
                all_listings.extend(page_listings)
                logger.info("API page %d: %d listings", page, len(page_listings))

                if len(items) < 40:
                    break

            except Exception as exc:
                logger.info("API scrape failed on page %d: %s", page, exc)
                break

        return all_listings

    @staticmethod
    def _is_promoted(item: dict) -> bool:
        """Return True if an API item is a paid Elite/Featured placement."""
        if item.get("promoted"):
            return True
        if item.get("featured"):
            return True
        badge = item.get("badge", item.get("badge_type", ""))
        if badge and str(badge).lower() in ("elite", "featured", "premium"):
            return True
        highlights = item.get("highlights", [])
        if any(
            str(h.get("type", h) if isinstance(h, dict) else h).lower()
            in ("elite", "featured", "premium")
            for h in highlights
        ):
            return True
        return False

    def _parse_api_item(self, item: dict) -> Optional[Listing]:
        try:
            if self._is_promoted(item):
                return None

            listing_id = str(item.get("id", ""))
            if not listing_id:
                return None

            title = item.get("title", "No title")

            price_obj = item.get("price", {})
            if isinstance(price_obj, dict):
                val = price_obj.get("value", {})
                price = val.get("display", "") if isinstance(val, dict) else str(val)
            else:
                price = str(price_obj)

            url_obj = item.get("url", {})
            raw_url = url_obj.get("url", "") if isinstance(url_obj, dict) else str(url_obj)
            url = urljoin(self.BASE_URL, raw_url) if raw_url else ""

            location_obj = item.get("location", {})
            location = ""
            if isinstance(location_obj, dict):
                parts = filter(None, [
                    location_obj.get("city_name", ""),
                    location_obj.get("region_name", ""),
                ])
                location = ", ".join(parts)

            year, mileage, fuel_type = "", "", ""
            for param in item.get("parameters", []):
                key = param.get("key", "")
                if key == "year":
                    year = str(param.get("value", param.get("value_label", "")))
                elif key in ("mileage", "kilometers"):
                    mileage = param.get("value_label", str(param.get("value", "")))
                elif key in ("fuel", "fuel_type"):
                    fuel_type = param.get("value_label", str(param.get("value", "")))

            image_url = ""
            photos = item.get("photos", [])
            if photos and isinstance(photos[0], dict):
                image_url = photos[0].get("url", "")
            elif photos:
                image_url = str(photos[0])

            return Listing(
                listing_id=listing_id,
                source=self.SOURCE_ID,
                title=title,
                price=price,
                url=url,
                location=location,
                year=year,
                mileage=mileage,
                fuel_type=fuel_type,
                image_url=image_url,
            )
        except Exception as exc:
            logger.debug("Failed to parse API item: %s", exc)
            return None

    # ── Strategy 2: HTML / embedded JSON ─────────────────────────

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

                # Try Next.js embedded data (first page only)
                if page_num == 1:
                    next_data = soup.find("script", id="__NEXT_DATA__")
                    if next_data and next_data.string:
                        listings = self._parse_next_data(next_data.string)
                        if listings:
                            return listings

                items = (
                    soup.select("[data-aut-id='itemBox']")
                    or soup.select("[data-testid='listing-card']")
                    or soup.select("li[data-aut-id]")
                    or soup.select("article")
                )

                if not items:
                    if page_num == 1:
                        logger.warning(
                            "No listing elements found. Page title: %s",
                            soup.title.string if soup.title else "N/A",
                        )
                    break

                page_listings = [
                    listing
                    for el in items
                    if (listing := self._parse_html_element(el)) is not None
                ]
                all_listings.extend(page_listings)
                logger.info("HTML page %d: %d listings", page_num, len(page_listings))

                if not page_listings:
                    break

            except Exception as exc:
                logger.error("HTML scrape failed on page %d: %s", page_num, exc, exc_info=True)
                break

        return all_listings

    def _parse_next_data(self, script_content: str) -> List[Listing]:
        """Extract listings from a Next.js __NEXT_DATA__ script tag."""
        try:
            data = json.loads(script_content)
            page_props = data.get("props", {}).get("pageProps", {})

            items = (
                page_props.get("listings")
                or page_props.get("ads")
                or page_props.get("items")
                or page_props.get("searchResult", {}).get("items", [])
            )
            if not items:
                return []

            listings: List[Listing] = []
            for item in items:
                if self._is_promoted(item):
                    continue

                lid = str(
                    item.get("id", item.get("listingId", item.get("adId", "")))
                )
                if not lid:
                    continue

                title = item.get("title", item.get("name", ""))

                price_raw = item.get("price", "")
                if isinstance(price_raw, dict):
                    price = str(price_raw.get("display", price_raw.get("value", "")))
                else:
                    price = str(price_raw)

                raw_url = item.get("url", item.get("absoluteUrl", ""))
                url = urljoin(self.BASE_URL, raw_url) if raw_url else ""

                loc_raw = item.get("location", "")
                if isinstance(loc_raw, dict):
                    location = loc_raw.get("name", loc_raw.get("city", ""))
                else:
                    location = str(loc_raw)

                listings.append(
                    Listing(
                        listing_id=lid,
                        source=self.SOURCE_ID,
                        title=title,
                        price=price,
                        url=url,
                        location=str(location),
                        year=str(item.get("year", "")),
                        mileage=str(
                            item.get("mileage", item.get("kilometers", ""))
                        ),
                        fuel_type=str(
                            item.get("fuelType", item.get("fuel", ""))
                        ),
                    )
                )
            return listings
        except Exception as exc:
            logger.debug("__NEXT_DATA__ parsing failed: %s", exc)
            return []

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
