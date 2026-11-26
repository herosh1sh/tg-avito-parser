"""HTTP client with retry logic and proxy support."""
import time
import random
import logging
from typing import Optional, Dict, Any
from dataclasses import dataclass

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config.settings import ProxyConfig, ParserConfig


logger = logging.getLogger(__name__)


@dataclass
class ProxyInfo:
    """Proxy information."""
    http: str
    https: str
    change_ip_url: Optional[str] = None


class HttpClient:
    """HTTP client with retries, proxy rotation, and block detection."""

    def __init__(self, config: ParserConfig):
        self.config = config
        self.session = requests.Session()
        self.proxy_info: Optional[ProxyInfo] = None
        self.block_count = 0
        self.request_count = 0

        # Setup proxy if configured
        if config.proxy:
            self._setup_proxy(config.proxy)

        # Setup retry strategy
        self._setup_retries()

        # Default headers
        self.session.headers.update({
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br, zstd",
            "Connection": "keep-alive",
            "Origin": "https://www.avito.ru",
            "Pragma": "no-cache",
            "Cache-Control": "no-cache",
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "Sec-GPC": "1",
            "TE": "trailers",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:152.0) Gecko/20100101 Firefox/152.0",
        })

    def _setup_proxy(self, proxy_config: ProxyConfig) -> None:
        """Setup proxy configuration."""
        if proxy_config.proxy_string:
            proxy_url = f"http://{proxy_config.proxy_string}"
            self.proxy_info = ProxyInfo(
                http=proxy_url,
                https=proxy_url,
                change_ip_url=proxy_config.change_ip_url
            )
            self.session.proxies = {
                "http": proxy_url,
                "https": proxy_url
            }
            logger.info(f"Proxy configured: {proxy_config.proxy_string}")

    def _setup_retries(self) -> None:
        """Setup retry strategy for the session."""
        retry_strategy = Retry(
            total=self.config.max_retries,
            backoff_factor=self.config.retry_delay,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "OPTIONS"],
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    def change_ip(self) -> bool:
        """Request IP change from proxy provider."""
        if not self.proxy_info or not self.proxy_info.change_ip_url:
            logger.warning("No proxy change IP URL configured")
            return False

        try:
            response = requests.get(
                self.proxy_info.change_ip_url,
                timeout=10
            )
            if response.status_code == 200:
                logger.info("Successfully changed proxy IP")
                self.block_count = 0
                return True
            else:
                logger.warning(f"Failed to change IP: {response.status_code}")
                return False
        except Exception as e:
            logger.error(f"Error changing IP: {e}")
            return False

    def _check_block(self, response: requests.Response) -> bool:
        """Check if response indicates a block."""
        # Check for common block indicators
        if response.status_code == 429:
            return True

        if response.status_code == 403:
            return True

        # Check for captcha or challenge pages
        content_type = response.headers.get("Content-Type", "")
        if "text/html" in content_type:
            text = response.text.lower()
            if any(keyword in text for keyword in [
                "captcha", "подтвердите", "вы не робот", "доступ ограничен",
                "слишком много запросов", "попробуйте позже", "firewallpow",
                "geetest", "qrater"
            ]):
                return True

        return False

    def request(
        self,
        method: str,
        url: str,
        **kwargs
    ) -> requests.Response:
        """Make HTTP request with retry and block handling."""
        self.request_count += 1

        # Set default timeout
        kwargs.setdefault("timeout", self.config.timeout)

        # Add referer for Avito requests
        if "avito.ru" in url:
            kwargs.setdefault("headers", {})
            kwargs["headers"]["Referer"] = "https://www.avito.ru/"

        last_exception = None

        for attempt in range(self.config.max_retries + 1):
            try:
                response = self.session.request(method, url, **kwargs)

                # Check for blocks
                if self._check_block(response):
                    self.block_count += 1
                    logger.warning(
                        f"Block detected (count: {self.block_count}), "
                        f"attempt {attempt + 1}/{self.config.max_retries + 1}"
                    )

                    # Try to change IP if we have proxy
                    if self.block_count >= self.config.block_threshold:
                        if self.change_ip():
                            time.sleep(self.config.retry_delay * 2)
                            continue

                    if attempt < self.config.max_retries:
                        wait_time = self.config.retry_delay * (attempt + 1) + random.uniform(1, 3)
                        logger.info(f"Waiting {wait_time:.1f}s before retry...")
                        time.sleep(wait_time)
                        continue

                # Reset block count on success
                if response.status_code == 200:
                    self.block_count = 0

                return response

            except requests.exceptions.Timeout:
                last_exception = f"Timeout after {self.config.timeout}s"
                logger.warning(f"Request timeout: {url}")

            except requests.exceptions.ConnectionError as e:
                last_exception = str(e)
                logger.warning(f"Connection error: {e}")

            except requests.exceptions.RequestException as e:
                last_exception = str(e)
                logger.error(f"Request error: {e}")

            # Wait before retry
            if attempt < self.config.max_retries:
                wait_time = self.config.retry_delay * (attempt + 1) + random.uniform(0.5, 2)
                time.sleep(wait_time)

        # All retries exhausted
        raise requests.exceptions.RequestException(
            f"Request failed after {self.config.max_retries + 1} attempts. "
            f"Last error: {last_exception}"
        )

    def get(self, url: str, **kwargs) -> requests.Response:
        """GET request."""
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> requests.Response:
        """POST request."""
        return self.request("POST", url, **kwargs)

    def fetch_item_data(self, item_id: int) -> Dict[str, Any]:
        """Fetch detailed item data by ID."""
        url = f"https://www.avito.ru/web/1/item/{item_id}"
        response = self.get(url)
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        """Close the session."""
        self.session.close()


class CookieManager:
    """Manage cookies for authenticated requests."""

    def __init__(self, cookies_path: str):
        self.cookies_path = cookies_path
        self.cookies: Dict[str, str] = {}
        self.load()

    def load(self) -> None:
        """Load cookies from file."""
        import json
        try:
            with open(self.cookies_path, "r", encoding="utf-8") as f:
                self.cookies = json.load(f)
            logger.info(f"Loaded {len(self.cookies)} cookies")
        except FileNotFoundError:
            logger.info("No cookies file found")
        except Exception as e:
            logger.error(f"Error loading cookies: {e}")

    def save(self) -> None:
        """Save cookies to file."""
        import json
        try:
            with open(self.cookies_path, "w", encoding="utf-8") as f:
                json.dump(self.cookies, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"Error saving cookies: {e}")

    def apply_to_session(self, session: requests.Session) -> None:
        """Apply cookies to a session."""
        for name, value in self.cookies.items():
            session.cookies.set(name, value, domain=".avito.ru")

    def update_from_session(self, session: requests.Session) -> None:
        """Update cookies from session."""
        for cookie in session.cookies:
            if "avito" in cookie.domain:
                self.cookies[cookie.name] = cookie.value
        self.save()