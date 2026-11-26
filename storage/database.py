"""SQLite database for tracking viewed ads."""
import sqlite3
import logging
from pathlib import Path
from typing import List, Optional
from contextlib import contextmanager

from parser.models import Item

logger = logging.getLogger(__name__)


class SQLiteDBHandler:
    """Handle SQLite database for viewed ads tracking."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _get_connection(self):
        """Get database connection with context management."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        """Initialize database tables."""
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS viewed_ads (
                    id INTEGER PRIMARY KEY,
                    ad_id INTEGER NOT NULL,
                    price INTEGER NOT NULL,
                    title TEXT,
                    url TEXT,
                    viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(ad_id, price)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_viewed_ad_id ON viewed_ads(ad_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_viewed_price ON viewed_ads(price)
            """)
            conn.commit()
        logger.info(f"Database initialized at {self.db_path}")

    def record_exists(self, ad_id: int, price: int) -> bool:
        """Check if ad with given ID and price was already viewed."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT 1 FROM viewed_ads WHERE ad_id = ? AND price = ?",
                (ad_id, price)
            )
            return cursor.fetchone() is not None

    def add_record(self, ad_id: int, price: int, title: str = "", url: str = "") -> None:
        """Add a viewed ad record."""
        with self._get_connection() as conn:
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO viewed_ads (ad_id, price, title, url) VALUES (?, ?, ?, ?)",
                    (ad_id, price, title, url)
                )
                conn.commit()
            except sqlite3.Error as e:
                logger.error(f"Error adding record: {e}")

    def add_records_batch(self, ads: List[Item]) -> int:
        """Add multiple ad records at once."""
        added = 0
        with self._get_connection() as conn:
            for ad in ads:
                if not ad.id:
                    continue
                price = ad.get_price()
                try:
                    cursor = conn.execute(
                        "INSERT OR IGNORE INTO viewed_ads (ad_id, price, title, url) VALUES (?, ?, ?, ?)",
                        (ad.id, price, ad.title or "", ad.get_url())
                    )
                    if cursor.rowcount > 0:
                        added += 1
                except sqlite3.Error as e:
                    logger.error(f"Error adding record for ad {ad.id}: {e}")
            conn.commit()
        return added

    def get_viewed_count(self) -> int:
        """Get total count of viewed ads."""
        with self._get_connection() as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM viewed_ads")
            return cursor.fetchone()[0]

    def cleanup_old_records(self, days: int = 30) -> int:
        """Remove records older than specified days."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "DELETE FROM viewed_ads WHERE viewed_at < datetime('now', ?)",
                (f"-{days} days",)
            )
            conn.commit()
            return cursor.rowcount

    def get_recent_ads(self, limit: int = 100) -> List[dict]:
        """Get recently viewed ads."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT ad_id, price, title, url, viewed_at FROM viewed_ads "
                "ORDER BY viewed_at DESC LIMIT ?",
                (limit,)
            )
            return [dict(row) for row in cursor.fetchall()]