"""Main Avito parser class."""
import time
import random
import logging
import threading
from datetime import datetime
from typing import List, Optional, Dict, Any, Callable, Protocol
from dataclasses import dataclass, field

from config.settings import ParserConfig, Config
from parser.models import Item, ParsedAd, ItemsResponse
from parser.url_converter import AvitoUrlConverter
from parser.http_client import HttpClient
from parser.filters import AdsFilter
from storage.database import SQLiteDBHandler


class NotifierProtocol(Protocol):
    """Protocol for notifier interface."""
    def send_ad(self, chat_id: int, ad: ParsedAd, index: int = 0, total: int = 0) -> Any: ...
    def send_summary(self, chat_id: int, ads: List[ParsedAd], stats: dict) -> Any: ...
    def close(self) -> None: ...

logger = logging.getLogger(__name__)


@dataclass
class ParserStats:
    """Parser statistics."""
    total_checked: int = 0
    new_ads: int = 0
    duplicates: int = 0
    filtered: int = 0
    errors: int = 0
    start_time: datetime = field(default_factory=datetime.now)
    last_cycle_time: Optional[datetime] = None
    cycle_count: int = 0


@dataclass
class ParserStatus:
    """Current parser status."""
    running: bool = False
    cycle: int = 0
    processed_urls: int = 0
    total_urls: int = 0
    total_ads: int = 0
    new_ads: int = 0
    errors: int = 0
    last_run: Optional[str] = None
    next_run: Optional[str] = None
    current_url: Optional[str] = None


class AvitoParser:
    """Main Avito parser with Telegram bot integration."""

    def __init__(self, config: Config, notifier: NotifierProtocol):
        self.config = config
        self.notifier = notifier
        self.parser_config = config.parser

        # Initialize components
        self.url_converter = AvitoUrlConverter()
        self.http_client = HttpClient(self.parser_config)
        self.db_handler = SQLiteDBHandler(self.parser_config.db_path)
        self.ads_filter = AdsFilter(self.parser_config, is_viewed_fn=self._is_viewed)

        # State
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self.stats = ParserStats()
        self.status = ParserStatus()
        self.api_urls: Dict[str, str] = {}

        # Callbacks
        self.on_ad_found: Optional[Callable[[ParsedAd], None]] = None
        self.on_cycle_complete: Optional[Callable[[ParserStats], None]] = None
        self.on_error: Optional[Callable[[Exception], None]] = None

    def _is_viewed(self, ad: Item) -> bool:
        """Check if ad was already viewed."""
        price = ad.get_price()
        return self.db_handler.record_exists(ad.id, price)

    def _save_viewed(self, ads: List[Item]) -> int:
        """Save viewed ads to database."""
        return self.db_handler.add_records_batch(ads)

    def prepare_urls(self) -> bool:
        """Convert web URLs to API URLs."""
        self.api_urls = {}
        success = True

        for url in self.parser_config.urls:
            try:
                api_url = self.url_converter.convert(url)
                self.api_urls[url] = api_url
                logger.info(f"Converted: {url} -> {api_url}")
            except Exception as e:
                logger.error(f"Failed to convert URL {url}: {e}")
                success = False

        return success

    def parse_url(self, source_url: str, api_url: str) -> List[ParsedAd]:
        """Parse a single URL across all pages."""
        new_ads = []

        for page in range(1, self.parser_config.max_pages + 1):
            if self._stop_event.is_set():
                break

            # Check for pause
            while self._pause_event.is_set() and not self._stop_event.is_set():
                time.sleep(1)

            if self._stop_event.is_set():
                break

            self.status.current_url = f"{source_url} (стр. {page})"

            try:
                # Fetch page data
                page_url = self.url_converter.get_api_url_for_page(api_url, page)
                response = self.http_client.get(page_url)

                if response.status_code != 200:
                    logger.warning(f"Page {page}: HTTP {response.status_code}")
                    self.stats.errors += 1
                    if page == 1:
                        break
                    continue

                # Parse JSON response
                try:
                    data = response.json()
                except Exception as e:
                    logger.error(f"Failed to parse JSON: {e}")
                    self.stats.errors += 1
                    continue

                # Extract items
                items = self._extract_items(data)
                if not items:
                    logger.info(f"Page {page}: No items found, stopping")
                    break

                self.stats.total_checked += len(items)

                # Process items
                page_new_ads = self._process_items(items)
                new_ads.extend(page_new_ads)

                # Pause between pages
                if page < self.parser_config.max_pages:
                    time.sleep(random.uniform(1, 3))

            except Exception as e:
                logger.error(f"Error parsing page {page}: {e}")
                self.stats.errors += 1
                if self.on_error:
                    self.on_error(e)
                time.sleep(self.parser_config.retry_delay)

        return new_ads

    def _extract_items(self, data: dict) -> List[Item]:
        """Extract items from API response."""
        # Try different response structures
        catalog = None

        # Structure 1: {catalog: {items: [...]}, ...}
        if isinstance(data.get("catalog"), dict) and isinstance(data["catalog"].get("items"), list):
            catalog = data["catalog"]

        # Structure 2: {result: {catalog: {items: [...]}}}
        elif isinstance(data.get("result"), dict):
            result = data["result"]
            if isinstance(result.get("catalog"), dict) and isinstance(result["catalog"].get("items"), list):
                catalog = result["catalog"]
            elif isinstance(result.get("items"), list):
                # Sometimes items are directly in result
                try:
                    return ItemsResponse(items=result["items"]).items
                except Exception:
                    pass

        # Structure 3: items directly in root
        elif isinstance(data.get("items"), list):
            try:
                return ItemsResponse(items=data["items"]).items
            except Exception:
                pass

        if catalog and isinstance(catalog.get("items"), list):
            try:
                return ItemsResponse(items=catalog["items"]).items
            except Exception as e:
                logger.error(f"Failed to validate items: {e}")

        return []

    def _process_items(self, items: List[Item]) -> List[ParsedAd]:
        """Process and filter items."""
        # Clean null items
        items = [item for item in items if item.id]

        # Add seller info
        items = self._add_seller_info(items)

        # Add promotion info
        items = self._add_promotion_info(items)

        # Apply filters
        filtered = self.ads_filter.apply(items)
        self.stats.filtered += len(items) - len(filtered)

        # Check for duplicates and save new
        new_ads = []
        for item in filtered:
            if self._is_viewed(item):
                self.stats.duplicates += 1
                continue

            # Convert to ParsedAd
            parsed_ad = ParsedAd.from_item(item)
            new_ads.append(parsed_ad)
            self.stats.new_ads += 1

            # Notify callback
            if self.on_ad_found:
                self.on_ad_found(parsed_ad)

        # Save viewed ads
        if filtered:
            self._save_viewed(filtered)

        return new_ads

    def _add_seller_info(self, items: List[Item]) -> List[Item]:
        """Extract seller ID from items."""
        import re
        for item in items:
            # Try to find seller ID in various fields
            seller_id = None

            # Check userLogo link
            if item.userLogo and item.userLogo.link:
                match = re.search(r"/brands/([^/?#]+)", item.userLogo.link)
                if match:
                    seller_id = match.group(1)

            # Check in iva data
            if not seller_id and item.iva:
                for step_list in item.iva.values():
                    for step in step_list:
                        if step.payload:
                            match = re.search(r"/brands/([^/?#]+)", str(step.payload))
                            if match:
                                seller_id = match.group(1)
                                break

            if seller_id:
                item.sellerId = seller_id

        return items

    def _add_promotion_info(self, items: List[Item]) -> List[Item]:
        """Detect promoted ads."""
        for item in items:
            if item.iva:
                for step_list in item.iva.values():
                    for step in step_list:
                        payload = step.payload or {}
                        vas = payload.get("vas", [])
                        for v in vas:
                            if isinstance(v, dict) and v.get("title") == "Продвинуто":
                                item.isPromotion = True
                                break
                        if item.isPromotion:
                            break
        return items

    def enrich_ads(self, ads: List[ParsedAd]) -> List[ParsedAd]:
        """Enrich ads with additional data (views, description, phone)."""
        if not self.parser_config.parse_views and not self.parser_config.parse_description:
            return ads

        enriched = []
        for ad in ads:
            if self._stop_event.is_set():
                break

            try:
                item_data = self.http_client.fetch_item_data(ad.id)

                # Extract views
                if self.parser_config.parse_views:
                    views = self._extract_views(item_data)
                    if views:
                        ad.views_total, ad.views_today = views

                # Extract description
                if self.parser_config.parse_description and not ad.description:
                    desc = self._extract_description(item_data)
                    if desc:
                        ad.description = desc

                # Extract phone (placeholder for future)
                if self.parser_config.parse_phone:
                    pass  # TODO: implement phone parsing

            except Exception as e:
                logger.warning(f"Failed to enrich ad {ad.id}: {e}")

            enriched.append(ad)
            time.sleep(random.uniform(0.2, 0.8))

        return enriched

    def _extract_views(self, data: dict) -> Optional[tuple]:
        """Extract views from item data."""
        try:
            def nested_get(d, *keys):
                for k in keys:
                    if not isinstance(d, dict):
                        return None
                    d = d.get(k)
                return d

            mobile = nested_get(data, "success", "mobile")
            if mobile:
                stats = nested_get(mobile, "stats", "views")
                if stats:
                    total = stats.get("total")
                    today = stats.get("today")
                    return (int(total) if total else None, int(today) if today else None)

            # Try card params
            card_params = nested_get(data, "success", "view", "scenario", "beduin", "main", "params")
            if card_params:
                meta = nested_get(card_params, "metaDataAndStats", "views")
                if meta:
                    total = meta.get("total")
                    today = meta.get("today") or meta.get("todayViews") or meta.get("today_views")
                    return (int(total) if total else None, int(today) if today else None)

        except Exception as e:
            logger.debug(f"Error extracting views: {e}")

        return None

    def _extract_description(self, data: dict) -> Optional[str]:
        """Extract full description from item data."""
        try:
            def nested_get(d, *keys):
                for k in keys:
                    if not isinstance(d, dict):
                        return None
                    d = d.get(k)
                return d

            # Try mobile description
            mobile = nested_get(data, "success", "mobile")
            if mobile:
                desc = mobile.get("description")
                if desc:
                    return desc.strip()

            # Try card params
            card_params = nested_get(data, "success", "view", "scenario", "beduin", "main", "params")
            if card_params:
                desc_segments = nested_get(card_params, "description", "segments")
                if isinstance(desc_segments, list):
                    return "".join(
                        s.get("text", "").replace(" ", "\n")
                        for s in desc_segments
                        if isinstance(s, dict)
                    ).strip()

        except Exception as e:
            logger.debug(f"Error extracting description: {e}")

        return None

    def run_cycle(self) -> ParserStats:
        """Run one parsing cycle for all URLs."""
        if not self.api_urls:
            self.prepare_urls()

        self.status.running = True
        self.status.cycle += 1
        self.status.total_urls = len(self.api_urls)
        self.status.processed_urls = 0
        self.stats.cycle_count = self.status.cycle
        self.stats.last_cycle_time = datetime.now()
        self.status.last_run = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        all_new_ads = []

        for idx, (source_url, api_url) in enumerate(self.api_urls.items(), 1):
            if self._stop_event.is_set():
                break

            self.status.processed_urls = idx
            logger.info(f"Parsing URL {idx}/{len(self.api_urls)}: {source_url}")

            new_ads = self.parse_url(source_url, api_url)

            if new_ads:
                # Enrich with additional data
                new_ads = self.enrich_ads(new_ads)
                all_new_ads.extend(new_ads)

                # Send notifications
                for ad in new_ads:
                    for chat_id in self.config.telegram.allowed_chat_ids:
                        self.notifier.send_ad(chat_id, ad)
                        time.sleep(0.3)  # Rate limiting

            # Pause between URLs
            if idx < len(self.api_urls):
                time.sleep(self.parser_config.pause_between_links)

        self.stats.total_ads = len(all_new_ads)
        self.status.total_ads += len(all_new_ads)
        self.status.new_ads = len(all_new_ads)

        # Send cycle summary
        if self.on_cycle_complete:
            self.on_cycle_complete(self.stats)

        # Calculate next run time
        next_run = datetime.now().timestamp() + self.parser_config.pause_general
        self.status.next_run = datetime.fromtimestamp(next_run).strftime("%H:%M:%S")

        self.status.running = False
        return self.stats

    def run_continuous(self) -> None:
        """Run parser continuously until stopped."""
        logger.info("Starting continuous parsing...")
        self._stop_event.clear()

        while not self._stop_event.is_set():
            try:
                self.run_cycle()

                # Wait for next cycle
                for _ in range(self.parser_config.pause_general):
                    if self._stop_event.is_set():
                        break
                    time.sleep(1)

            except Exception as e:
                logger.error(f"Error in parsing cycle: {e}")
                self.stats.errors += 1
                if self.on_error:
                    self.on_error(e)
                time.sleep(self.parser_config.retry_delay)

        logger.info("Parser stopped")

    def start(self) -> bool:
        """Start parser in background thread."""
        if self._worker_thread and self._worker_thread.is_alive():
            logger.warning("Parser already running")
            return False

        if not self.api_urls:
            if not self.prepare_urls():
                logger.error("Failed to prepare URLs")
                return False

        self._stop_event.clear()
        self._worker_thread = threading.Thread(target=self.run_continuous, daemon=True)
        self._worker_thread.start()
        logger.info("Parser started")
        return True

    def stop(self) -> None:
        """Stop parser."""
        logger.info("Stopping parser...")
        self._stop_event.set()

        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=10)

        logger.info("Parser stopped")

    def pause(self) -> None:
        """Pause parser."""
        self._pause_event.set()
        logger.info("Parser paused")

    def resume(self) -> None:
        """Resume parser."""
        self._pause_event.clear()
        logger.info("Parser resumed")

    def parse_once(self) -> ParserStats:
        """Run a single parsing cycle (blocking)."""
        return self.run_cycle()

    def add_url(self, url: str) -> bool:
        """Add a new URL to parse."""
        if url in self.parser_config.urls:
            return False

        try:
            api_url = self.url_converter.convert(url)
            self.parser_config.urls.append(url)
            self.api_urls[url] = api_url
            logger.info(f"Added URL: {url}")
            return True
        except Exception as e:
            logger.error(f"Failed to add URL {url}: {e}")
            return False

    def remove_url(self, index: int) -> bool:
        """Remove URL by index (1-based)."""
        if 1 <= index <= len(self.parser_config.urls):
            url = self.parser_config.urls.pop(index - 1)
            self.api_urls.pop(url, None)
            logger.info(f"Removed URL: {url}")
            return True
        return False

    def get_stats(self) -> dict:
        """Get parser statistics."""
        return {
            "total_checked": self.stats.total_checked,
            "new_ads": self.stats.new_ads,
            "duplicates": self.stats.duplicates,
            "filtered": self.stats.filtered,
            "errors": self.stats.errors,
            "uptime": str(datetime.now() - self.stats.start_time),
            "cycles": self.stats.cycle_count,
            "last_cycle": self.stats.last_cycle_time.isoformat() if self.stats.last_cycle_time else None,
        }

    def get_status(self) -> dict:
        """Get current parser status."""
        return {
            "running": self.status.running,
            "cycle": self.status.cycle,
            "processed_urls": self.status.processed_urls,
            "total_urls": self.status.total_urls,
            "total_ads": self.status.total_ads,
            "new_ads": self.status.new_ads,
            "errors": self.status.errors,
            "last_run": self.status.last_run,
            "next_run": self.status.next_run,
            "current_url": self.status.current_url,
        }

    def close(self) -> None:
        """Clean up resources."""
        self.stop()
        self.http_client.close()
        self.notifier.close()