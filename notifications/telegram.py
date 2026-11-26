"""Telegram notification sender."""
import logging
import re
import requests
from typing import Optional, List
from dataclasses import dataclass

from parser.models import ParsedAd
from config.settings import TelegramConfig
from notifications.formatters import (
    format_ad_message,
    format_summary_message,
    format_help_message,
    format_settings_message,
    escape_html,
)

logger = logging.getLogger(__name__)

# Optional SOCKS5 support
try:
    import socks
    from requests.adapters import HTTPAdapter
    SOCKS_AVAILABLE = True
except ImportError:
    SOCKS_AVAILABLE = False


@dataclass
class SendResult:
    """Result of sending a message."""
    success: bool
    message_id: Optional[int] = None
    error: Optional[str] = None


class TelegramNotifier:
    """Send notifications to Telegram chats."""

    def __init__(self, config: TelegramConfig):
        self.config = config
        self.base_url = f"https://api.telegram.org/bot{config.bot_token}"
        self.session = requests.Session()

        # Setup proxy if configured
        if config.proxy:
            proxy = config.proxy
            proxy_type = getattr(config, 'proxy_type', 'http')

            if proxy_type == "socks5":
                if not SOCKS_AVAILABLE:
                    logger.warning("SOCKS5 proxy requested but python-socks not installed. Install: pip install python-socks")
                else:
                    # Parse proxy string: [user:pass@]host:port
                    match = re.match(r'(?:(\w+):(\w+)@)?([\w.-]+):(\d+)', proxy)
                    if match:
                        user, password, host, port = match.groups()
                        port = int(port)

                        class SOCKS5Adapter(HTTPAdapter):
                            def init_poolmanager(self, *args, **kwargs):
                                import socks
                                kwargs['proxy_url'] = f"socks5://{user}:{password}@{host}:{port}" if user else f"socks5://{host}:{port}"
                                return super().init_poolmanager(*args, **kwargs)

                        adapter = SOCKS5Adapter()
                        self.session.mount("http://", adapter)
                        self.session.mount("https://", adapter)
                        logger.info(f"SOCKS5 proxy configured: {host}:{port}")
                    else:
                        logger.error(f"Invalid SOCKS5 proxy format: {proxy}")
            else:
                # HTTP/HTTPS proxy
                proxy_url = f"http://{proxy}"
                self.session.proxies = {
                    "http": proxy_url,
                    "https": proxy_url
                }
                logger.info(f"HTTP proxy configured: {proxy}")

    def _send_request(self, method: str, data: dict, files: dict = None) -> requests.Response:
        """Send request to Telegram API with retries."""
        url = f"{self.base_url}/{method}"

        for attempt in range(3):
            try:
                if files:
                    response = self.session.post(url, data=data, files=files, timeout=30)
                else:
                    response = self.session.post(url, json=data, timeout=10)

                if response.status_code == 200:
                    return response

                # Handle rate limiting
                if response.status_code == 429:
                    import time
                    retry_after = response.json().get("parameters", {}).get("retry_after", 1)
                    logger.warning(f"Rate limited, waiting {retry_after}s")
                    time.sleep(retry_after)
                    continue

                logger.error(f"Telegram API error: {response.status_code} - {response.text}")

            except requests.exceptions.RequestException as e:
                logger.error(f"Request error (attempt {attempt + 1}/3): {e}")
                import time
                time.sleep(2 ** attempt)

        raise requests.exceptions.RequestException("Failed to send after retries")

    def send_message(
        self,
        chat_id: int,
        text: str,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
        reply_markup: dict = None
    ) -> SendResult:
        """Send a text message."""
        try:
            data = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": disable_web_page_preview,
            }
            if reply_markup:
                data["reply_markup"] = reply_markup

            response = self._send_request("sendMessage", data)
            result = response.json()
            return SendResult(
                success=True,
                message_id=result.get("result", {}).get("message_id")
            )
        except Exception as e:
            logger.error(f"Failed to send message to {chat_id}: {e}")
            return SendResult(success=False, error=str(e))

    def send_photo(
        self,
        chat_id: int,
        photo_url: str,
        caption: str = "",
        parse_mode: str = "HTML"
    ) -> SendResult:
        """Send a photo with caption."""
        try:
            # Try sending by URL first
            data = {
                "chat_id": chat_id,
                "photo": photo_url,
                "caption": caption,
                "parse_mode": parse_mode,
            }

            response = self._send_request("sendPhoto", data)
            result = response.json()

            # If failed with 400 (bad URL), try downloading and uploading
            if response.status_code == 400:
                return self._send_photo_bytes(chat_id, photo_url, caption, parse_mode)

            return SendResult(
                success=True,
                message_id=result.get("result", {}).get("message_id")
            )
        except Exception as e:
            logger.error(f"Failed to send photo to {chat_id}: {e}")
            return SendResult(success=False, error=str(e))

    def _send_photo_bytes(
        self,
        chat_id: int,
        photo_url: str,
        caption: str,
        parse_mode: str
    ) -> SendResult:
        """Download photo and send as multipart."""
        try:
            # Download image
            img_response = self.session.get(photo_url, timeout=15)
            img_response.raise_for_status()
            image_bytes = img_response.content

            # Send as multipart
            data = {
                "chat_id": chat_id,
                "caption": caption,
                "parse_mode": parse_mode,
            }
            files = {"photo": ("photo.jpg", image_bytes, "image/jpeg")}

            response = self._send_request("sendPhoto", data, files)
            result = response.json()
            return SendResult(
                success=True,
                message_id=result.get("result", {}).get("message_id")
            )
        except Exception as e:
            logger.warning(f"Multipart upload failed, falling back to text: {e}")
            # Fallback to text only
            return self.send_message(chat_id, caption, parse_mode=parse_mode)

    def send_ad(self, chat_id: int, ad: ParsedAd, index: int = 0, total: int = 0) -> SendResult:
        """Send a formatted ad message."""
        message = format_ad_message(ad, index, total)

        if self.config.only_text or not ad.image_url:
            return self.send_message(chat_id, message)

        # Try sending with photo
        result = self.send_photo(chat_id, ad.image_url, message)
        return result

    def send_ad_list(self, chat_id: int, ads: List[ParsedAd]) -> List[SendResult]:
        """Send multiple ads."""
        results = []
        for i, ad in enumerate(ads, 1):
            result = self.send_ad(chat_id, ad, i, len(ads))
            results.append(result)
            # Small delay between messages to avoid rate limits
            if i < len(ads):
                import time
                time.sleep(0.5)
        return results

    def send_summary(self, chat_id: int, ads: List[ParsedAd], stats: dict) -> SendResult:
        """Send parsing summary."""
        message = format_summary_message(ads, stats)
        return self.send_message(chat_id, message)

    def send_help(self, chat_id: int) -> SendResult:
        """Send help message."""
        message = format_help_message()
        return self.send_message(chat_id, message)

    def send_settings(self, chat_id: int, config) -> SendResult:
        """Send current settings."""
        message = format_settings_message(config)
        return self.send_message(chat_id, message)

    def send_status(self, chat_id: int, status: dict) -> SendResult:
        """Send parser status."""
        lines = [
            "📊 <b>Статус парсера</b>",
            "",
            f"🟢 Статус: <b>{'Работает' if status.get('running') else 'Остановлен'}</b>",
            f"🔄 Цикл: <b>{status.get('cycle', 0)}</b>",
            f"📝 Обработано URL: <b>{status.get('processed_urls', 0)}/{status.get('total_urls', 0)}</b>",
            f"✅ Найдено объявлений: <b>{status.get('total_ads', 0)}</b>",
            f"🆕 Новых за цикл: <b>{status.get('new_ads', 0)}</b>",
            f"❌ Ошибок: <b>{status.get('errors', 0)}</b>",
            f"⏱ Последний запуск: <b>{status.get('last_run', 'Никогда')}</b>",
            f"⏱ Следующий запуск: <b>{status.get('next_run', 'N/A')}</b>",
        ]

        if status.get('current_url'):
            lines.append(f"🔗 Текущий URL: <code>{escape_html(status['current_url'])}</code>")

        message = "\n".join(lines)
        return self.send_message(chat_id, message)

    def broadcast(self, message: str, parse_mode: str = "HTML") -> List[SendResult]:
        """Send message to all allowed chats."""
        results = []
        for chat_id in self.config.allowed_chat_ids:
            result = self.send_message(chat_id, message, parse_mode)
            results.append(result)
        return results

    def close(self) -> None:
        """Close the session."""
        self.session.close()