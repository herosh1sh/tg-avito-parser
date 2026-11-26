"""Configuration management for Avito Parser Telegram Bot."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

try:
    import tomllib
except ImportError:
    import tomli as tomllib


@dataclass
class ProxyConfig:
    """Proxy configuration."""
    proxy_string: Optional[str] = None
    change_ip_url: Optional[str] = None


@dataclass
class TelegramConfig:
    """Telegram bot configuration."""
    bot_token: str
    admin_chat_ids: List[int] = field(default_factory=list)
    allowed_chat_ids: List[int] = field(default_factory=list)
    proxy: Optional[str] = None          # HTTP/HTTPS proxy: "user:pass@host:port"
    proxy_type: str = "http"             # "http" | "socks5" (MTProto proxies often work as SOCKS5)
    only_text: bool = False


@dataclass
class ParserConfig:
    """Avito parser configuration."""
    urls: List[str] = field(default_factory=list)
    max_pages: int = 5
    min_price: int = 0
    max_price: int = 999_999_999
    keywords_whitelist: List[str] = field(default_factory=list)
    keywords_blacklist: List[str] = field(default_factory=list)
    seller_blacklist: List[str] = field(default_factory=list)
    max_age_seconds: int = 24 * 60 * 60
    pause_general: int = 60
    pause_between_links: int = 5
    max_retries: int = 5
    retry_delay: int = 5
    timeout: int = 20
    ignore_reserved: bool = True
    ignore_promoted: bool = False
    parse_views: bool = False
    parse_description: bool = False
    parse_phone: bool = False
    use_bypass_api: bool = False
    bypass_api_key: Optional[str] = None
    use_own_cookies: bool = False
    cookies_path: Path = Path("storage/cookies.json")
    db_path: Path = Path("storage/viewed_ads.db")
    proxy: Optional[ProxyConfig] = None


@dataclass
class Config:
    """Main configuration container."""
    telegram: TelegramConfig
    parser: ParserConfig


def load_config(config_path: Path = Path("config.toml")) -> Config:
    """Load configuration from TOML file."""
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path, "rb") as f:
        data = tomllib.load(f)

    # Telegram config
    tg_data = data.get("telegram", {})
    telegram = TelegramConfig(
        bot_token=tg_data.get("bot_token", ""),
        admin_chat_ids=[int(x) for x in tg_data.get("admin_chat_ids", [])],
        allowed_chat_ids=[int(x) for x in tg_data.get("allowed_chat_ids", [])],
        proxy=tg_data.get("proxy"),
        proxy_type=tg_data.get("proxy_type", "http"),
        only_text=tg_data.get("only_text", False),
    )

    # Parser config
    p_data = data.get("parser", {})
    proxy_data = p_data.get("proxy", {})
    proxy = None
    if proxy_data.get("proxy_string") or proxy_data.get("change_ip_url"):
        proxy = ProxyConfig(
            proxy_string=proxy_data.get("proxy_string"),
            change_ip_url=proxy_data.get("change_ip_url"),
        )

    parser = ParserConfig(
        urls=p_data.get("urls", []),
        max_pages=p_data.get("max_pages", 5),
        min_price=p_data.get("min_price", 0),
        max_price=p_data.get("max_price", 999_999_999),
        keywords_whitelist=p_data.get("keywords_whitelist", []),
        keywords_blacklist=p_data.get("keywords_blacklist", []),
        seller_blacklist=p_data.get("seller_blacklist", []),
        max_age_seconds=p_data.get("max_age_seconds", 24 * 60 * 60),
        pause_general=p_data.get("pause_general", 60),
        pause_between_links=p_data.get("pause_between_links", 5),
        max_retries=p_data.get("max_retries", 5),
        retry_delay=p_data.get("retry_delay", 5),
        timeout=p_data.get("timeout", 20),
        ignore_reserved=p_data.get("ignore_reserved", True),
        ignore_promoted=p_data.get("ignore_promoted", False),
        parse_views=p_data.get("parse_views", False),
        parse_description=p_data.get("parse_description", False),
        parse_phone=p_data.get("parse_phone", False),
        use_bypass_api=p_data.get("use_bypass_api", False),
        bypass_api_key=p_data.get("bypass_api_key"),
        use_own_cookies=p_data.get("use_own_cookies", False),
        cookies_path=Path(p_data.get("cookies_path", "storage/cookies.json")),
        db_path=Path(p_data.get("db_path", "storage/viewed_ads.db")),
        proxy=proxy,
    )

    return Config(telegram=telegram, parser=parser)


def create_example_config(config_path: Path = Path("config.toml")) -> None:
    """Create an example configuration file."""
    example = """# Avito Parser Telegram Bot Configuration
# Rename this file to config.toml and fill in your values

[telegram]
# Bot token from @BotFather
bot_token = "YOUR_BOT_TOKEN_HERE"

# Chat IDs that can control the bot (admin commands: add/remove URLs, start/stop)
admin_chat_ids = [123456789, 987654321]

# Chat IDs that will receive parsed ads (can be same as admin_chat_ids)
allowed_chat_ids = [123456789, 987654321]

# Optional proxy for Telegram API
# HTTP/HTTPS proxy: "user:pass@host:port" (default)
# SOCKS5 proxy (MTProto proxies often work as SOCKS5): "user:pass@host:port"
# proxy = "user:pass@host:port"
# proxy_type = "http"  # "http" | "socks5"

# Send only text messages without photos
only_text = false

[parser]
# URLs to parse (Avito search/category URLs)
urls = [
    "https://www.avito.ru/moskva/kvartiry/prodam",
    "https://www.avito.ru/sankt-peterburg/avtomobili"
]

# Maximum pages to parse per URL
max_pages = 5

# Price filters
min_price = 0
max_price = 10000000

# Keyword filters (whitelist - at least one must match)
keywords_whitelist = ["новое", "срочно"]

# Keyword filters (blacklist - exclude if matches)
keywords_blacklist = ["битый", "для запчастей"]

# Seller blacklist (seller IDs or usernames to exclude)
seller_blacklist = ["bad_seller_123"]

# Maximum age of ads in seconds (24 hours default)
max_age_seconds = 86400

# Pause between parsing cycles (seconds)
pause_general = 60

# Pause between different URLs (seconds)
pause_between_links = 5

# HTTP request settings
max_retries = 5
retry_delay = 5
timeout = 20

# Ad filters
ignore_reserved = true
ignore_promoted = false

# Additional parsing options
parse_views = false
parse_description = false
parse_phone = false

# Bypass API (requires proxy)
use_bypass_api = false
bypass_api_key = ""

# Use own cookies (requires manual login)
use_own_cookies = false
cookies_path = "storage/cookies.json"

# Database for tracking viewed ads
db_path = "storage/viewed_ads.db"

# Proxy configuration (optional)
[parser.proxy]
# proxy_string = "user:pass@host:port"
# change_ip_url = "https://api.proxy.example.com/change-ip"
"""

    config_path.write_text(example, encoding="utf-8")
    print(f"Example config created at {config_path}")
    print("Please edit it with your settings!")