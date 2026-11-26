"""Ad filters for Avito parser."""
import re
import logging
from typing import List, Callable, Optional

from parser.models import Item
from config.settings import ParserConfig

logger = logging.getLogger(__name__)


class AdsFilter:
    """Filter ads based on various criteria."""

    def __init__(
        self,
        config: ParserConfig,
        is_viewed_fn: Optional[Callable[[Item], bool]] = None
    ):
        self.config = config
        self.is_viewed_fn = is_viewed_fn

        # Compile regex patterns for keywords
        self.whitelist_patterns = [
            re.compile(re.escape(kw), re.IGNORECASE)
            for kw in config.keywords_whitelist
        ]
        self.blacklist_patterns = [
            re.compile(re.escape(kw), re.IGNORECASE)
            for kw in config.keywords_blacklist
        ]

    def apply(self, ads: List[Item]) -> List[Item]:
        """Apply all filters to ads list."""
        filtered = ads

        # Filter by viewed status
        if self.is_viewed_fn:
            filtered = [ad for ad in filtered if not self.is_viewed_fn(ad)]
            logger.info(f"After viewed filter: {len(filtered)} ads")

        # Filter by price
        filtered = self._filter_by_price(filtered)
        logger.info(f"After price filter: {len(filtered)} ads")

        # Filter by keywords (whitelist)
        if self.config.keywords_whitelist:
            filtered = self._filter_by_keywords_whitelist(filtered)
            logger.info(f"After whitelist filter: {len(filtered)} ads")

        # Filter by keywords (blacklist)
        if self.config.keywords_blacklist:
            filtered = self._filter_by_keywords_blacklist(filtered)
            logger.info(f"After blacklist filter: {len(filtered)} ads")

        # Filter by seller blacklist
        if self.config.seller_blacklist:
            filtered = self._filter_by_seller_blacklist(filtered)
            logger.info(f"After seller blacklist: {len(filtered)} ads")

        # Filter by promotion status
        if self.config.ignore_promoted:
            filtered = [ad for ad in filtered if not ad.isPromotion]
            logger.info(f"After promoted filter: {len(filtered)} ads")

        # Filter by reserved status
        if self.config.ignore_reserved:
            filtered = [ad for ad in filtered if not ad.isReserved]
            logger.info(f"After reserved filter: {len(filtered)} ads")

        # Filter by age
        if self.config.max_age_seconds > 0:
            filtered = self._filter_by_age(filtered)
            logger.info(f"After age filter: {len(filtered)} ads")

        return filtered

    def _filter_by_price(self, ads: List[Item]) -> List[Item]:
        """Filter ads by price range."""
        return [
            ad for ad in ads
            if self.config.min_price <= ad.get_price() <= self.config.max_price
        ]

    def _filter_by_keywords_whitelist(self, ads: List[Item]) -> List[Item]:
        """Filter ads - at least one whitelist keyword must match."""
        if not self.whitelist_patterns:
            return ads

        def matches_whitelist(ad: Item) -> bool:
            text = f"{ad.title or ''} {ad.description or ''}"
            return any(pattern.search(text) for pattern in self.whitelist_patterns)

        return [ad for ad in ads if matches_whitelist(ad)]

    def _filter_by_keywords_blacklist(self, ads: List[Item]) -> List[Item]:
        """Filter ads - exclude if any blacklist keyword matches."""
        if not self.blacklist_patterns:
            return ads

        def matches_blacklist(ad: Item) -> bool:
            text = f"{ad.title or ''} {ad.description or ''}"
            return any(pattern.search(text) for pattern in self.blacklist_patterns)

        return [ad for ad in ads if not matches_blacklist(ad)]

    def _filter_by_seller_blacklist(self, ads: List[Item]) -> List[Item]:
        """Filter ads by seller blacklist."""
        blacklist_set = set(s.lower() for s in self.config.seller_blacklist)

        def is_blacklisted(ad: Item) -> bool:
            if ad.sellerId and ad.sellerId.lower() in blacklist_set:
                return True
            # Also check in userLogo link
            if ad.userLogo and ad.userLogo.link:
                if any(bad in ad.userLogo.link.lower() for bad in blacklist_set):
                    return True
            return False

        return [ad for ad in ads if not is_blacklisted(ad)]

    def _filter_by_age(self, ads: List[Item]) -> List[Item]:
        """Filter ads by maximum age."""
        return [
            ad for ad in ads
            if ad.is_recent(self.config.max_age_seconds)
        ]