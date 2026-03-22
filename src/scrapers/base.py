import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class Listing:
    listing_id: str
    source: str
    title: str
    price: str
    url: str
    location: str = ""
    year: str = ""
    mileage: str = ""
    fuel_type: str = ""
    image_url: str = ""


def parse_price(price_str: str) -> Optional[float]:
    """Extract numeric value from a price string like 'USD 8,750' -> 8750.0."""
    if not price_str:
        return None
    cleaned = re.sub(r"[^\d.]", "", price_str.replace(",", ""))
    try:
        return float(cleaned) if cleaned else None
    except ValueError:
        return None


def parse_year(year_str: str) -> Optional[int]:
    """Extract a 4-digit year from a string like '2018' or '2018 model'."""
    if not year_str:
        return None
    match = re.search(r"((?:19|20)\d{2})", year_str)
    return int(match.group(1)) if match else None


class BaseScraper(ABC):
    SOURCE_NAME: str = ""
    SOURCE_ID: str = ""

    @abstractmethod
    def scrape(self) -> List[Listing]:
        """Scrape the website and return all current listings."""
        pass
