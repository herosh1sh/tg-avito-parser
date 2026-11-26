"""Telegram bot for controlling Avito parser."""
import logging
import threading
from typing import Optional, List
from dataclasses import dataclass

import requests
from config.settings import Config, TelegramConfig
from parser.avito_parser import AvitoParser, ParserStats
from notifications import TelegramNotifier

# Optional SOCKS5 support
try:
    import socks
    from requests.adapters import HTTPAdapter
    SOCKS_AVAILABLE = True
except ImportError:
    SOCKS_AVAILABLE = False

logger = logging.getLogger(__name__)


@dataclass
class BotCommand:
    """Parsed bot command."""
    command: str
    args: List[str]
    chat_id: int
    user_id: int
    message_id: int
    raw_text: str


class AvitoParserBot:
    """Telegram bot for Avito parser management."""

    def __init__(self, config: Config, parser: AvitoParser):
        self.config = config
        self.parser = parser
        self.telegram_config = config.telegram
        self.notifier = TelegramNotifier(self.telegram_config)

        self.base_url = f"https://api.telegram.org/bot{self.telegram_config.bot_token}"
        self.session = requests.Session()

        # Setup proxy if configured
        if self.telegram_config.proxy:
            proxy = self.telegram_config.proxy
            proxy_type = getattr(self.telegram_config, 'proxy_type', 'http')

            if proxy_type == "socks5":
                if not SOCKS_AVAILABLE:
                    logger.warning("SOCKS5 proxy requested but python-socks not installed. Install: pip install python-socks")
                else:
                    # Parse proxy string: [user:pass@]host:port
                    import re
                    match = re.match(r'(?:(\w+):(\w+)@)?([\w.-]+):(\d+)', proxy)
                    if match:
                        user, password, host, port = match.groups()
                        port = int(port)
                        # Create SOCKS5 adapter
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
                self.session.proxies = {"http": proxy_url, "https": proxy_url}
                logger.info(f"HTTP proxy configured: {proxy}")

        # Bot state
        self._stop_event = threading.Event()
        self._poll_thread: Optional[threading.Thread] = None
        self._offset = 0

        # Command handlers
        self.commands = {
            "start": self.cmd_start,
            "help": self.cmd_help,
            "status": self.cmd_status,
            "addurl": self.cmd_addurl,
            "delurl": self.cmd_delurl,
            "listurls": self.cmd_listurls,
            "startparse": self.cmd_startparse,
            "stopparse": self.cmd_stopparse,
            "parseonce": self.cmd_parseonce,
            "settings": self.cmd_settings,
            "setprice": self.cmd_setprice,
            "setkeywords": self.cmd_setkeywords,
            "setblacklist": self.cmd_setblacklist,
            "setpages": self.cmd_setpages,
            "setpause": self.cmd_setpause,
            "pause": self.cmd_pause,
            "resume": self.cmd_resume,
            "stats": self.cmd_stats,
        }

        # Admin-only commands
        self.admin_commands = {
            "addurl", "delurl", "startparse", "stopparse", "parseonce",
            "setprice", "setkeywords", "setblacklist", "setpages", "setpause",
            "pause", "resume"
        }

    def _is_admin(self, chat_id: int) -> bool:
        """Check if chat is admin."""
        return chat_id in self.telegram_config.admin_chat_ids

    def _is_allowed(self, chat_id: int) -> bool:
        """Check if chat is allowed to use bot."""
        return chat_id in self.telegram_config.allowed_chat_ids

    def _send_message(self, chat_id: int, text: str, **kwargs) -> bool:
        """Send message to chat."""
        try:
            data = {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
                **kwargs
            }
            response = self.session.post(
                f"{self.base_url}/sendMessage",
                json=data,
                timeout=10
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            return False

    def _get_updates(self) -> List[dict]:
        """Get updates from Telegram."""
        try:
            response = self.session.get(
                f"{self.base_url}/getUpdates",
                params={"offset": self._offset, "timeout": 30, "allowed_updates": ["message"]},
                timeout=35
            )
            if response.status_code == 200:
                return response.json().get("result", [])
        except Exception as e:
            logger.error(f"Failed to get updates: {e}")
        return []

    def _parse_command(self, update: dict) -> Optional[BotCommand]:
        """Parse command from update."""
        message = update.get("message")
        if not message:
            return None

        text = message.get("text", "").strip()
        if not text.startswith("/"):
            return None

        chat_id = message["chat"]["id"]
        user_id = message["from"]["id"]
        message_id = message["message_id"]

        parts = text.split()
        command = parts[0][1:].lower()  # Remove /
        args = parts[1:] if len(parts) > 1 else []

        return BotCommand(
            command=command,
            args=args,
            chat_id=chat_id,
            user_id=user_id,
            message_id=message_id,
            raw_text=text
        )

    def _handle_command(self, cmd: BotCommand) -> None:
        """Handle a parsed command."""
        # Check permissions
        if not self._is_allowed(cmd.chat_id):
            self._send_message(cmd.chat_id, "⛔ У вас нет доступа к этому боту.")
            return

        # Check admin commands
        if cmd.command in self.admin_commands and not self._is_admin(cmd.chat_id):
            self._send_message(cmd.chat_id, "⛔ Эта команда доступна только администраторам.")
            return

        # Execute command
        handler = self.commands.get(cmd.command)
        if handler:
            try:
                handler(cmd)
            except Exception as e:
                logger.error(f"Error handling command {cmd.command}: {e}")
                self._send_message(cmd.chat_id, f"❌ Ошибка: {e}")
        else:
            self._send_message(cmd.chat_id, f"❓ Неизвестная команда: /{cmd.command}\nИспользуйте /help для списка команд.")

    # Command handlers
    def cmd_start(self, cmd: BotCommand) -> None:
        """Start command."""
        welcome = """
🤖 <b>Avito Parser Bot</b>

Добро пожаловать! Этот бот парсит объявления с Авито и присылает их вам в Telegram.

<b>Доступные команды:</b>
/help - Показать справку
/status - Статус парсера
/listurls - Список отслеживаемых URL
/settings - Текущие настройки

<b>Для администраторов:</b>
/addurl <ссылка> - Добавить URL
/delurl <номер> - Удалить URL
/startparse - Запустить парсинг
/stopparse - Остановить парсинг
/parseonce - Однократный парсинг
        """.strip()
        self._send_message(cmd.chat_id, welcome)

    def cmd_help(self, cmd: BotCommand) -> None:
        """Help command."""
        from notifications.formatters import format_help_message
        self._send_message(cmd.chat_id, format_help_message())

    def cmd_status(self, cmd: BotCommand) -> None:
        """Status command."""
        status = self.parser.get_status()
        self.notifier.send_status(cmd.chat_id, status)

    def cmd_addurl(self, cmd: BotCommand) -> None:
        """Add URL command."""
        if not cmd.args:
            self._send_message(cmd.chat_id, "❌ Укажите URL: <code>/addurl https://www.avito.ru/...</code>")
            return

        url = cmd.args[0]
        if not url.startswith("http"):
            self._send_message(cmd.chat_id, "❌ Неверный формат URL")
            return

        if self.parser.add_url(url):
            self._send_message(cmd.chat_id, f"✅ URL добавлен:\n<code>{url}</code>")
        else:
            self._send_message(cmd.chat_id, "❌ URL уже существует или невалиден")

    def cmd_delurl(self, cmd: BotCommand) -> None:
        """Delete URL command."""
        if not cmd.args:
            self._send_message(cmd.chat_id, "❌ Укажите номер URL: <code>/delurl 1</code>")
            return

        try:
            index = int(cmd.args[0])
        except ValueError:
            self._send_message(cmd.chat_id, "❌ Номер должен быть числом")
            return

        if self.parser.remove_url(index):
            self._send_message(cmd.chat_id, f"✅ URL #{index} удален")
        else:
            self._send_message(cmd.chat_id, "❌ Неверный номер URL")

    def cmd_listurls(self, cmd: BotCommand) -> None:
        """List URLs command."""
        urls = self.config.parser.urls
        if not urls:
            self._send_message(cmd.chat_id, "📋 Список URL пуст. Добавьте через /addurl")
            return

        lines = ["📋 <b>Отслеживаемые URL:</b>", ""]
        for i, url in enumerate(urls, 1):
            lines.append(f"{i}. <code>{url}</code>")

        self._send_message(cmd.chat_id, "\n".join(lines))

    def cmd_startparse(self, cmd: BotCommand) -> None:
        """Start parsing command."""
        if self.parser.status.running:
            self._send_message(cmd.chat_id, "⚠️ Парсер уже запущен")
            return

        if not self.config.parser.urls:
            self._send_message(cmd.chat_id, "❌ Нет URL для парсинга. Добавьте через /addurl")
            return

        if self.parser.start():
            self._send_message(cmd.chat_id, "🟢 Парсер запущен!")
        else:
            self._send_message(cmd.chat_id, "❌ Не удалось запустить парсер")

    def cmd_stopparse(self, cmd: BotCommand) -> None:
        """Stop parsing command."""
        if not self.parser.status.running:
            self._send_message(cmd.chat_id, "⚠️ Парсер не запущен")
            return

        self.parser.stop()
        self._send_message(cmd.chat_id, "🔴 Парсер остановлен")

    def cmd_parseonce(self, cmd: BotCommand) -> None:
        """Run parsing once command."""
        if self.parser.status.running:
            self._send_message(cmd.chat_id, "⚠️ Парсер уже работает. Остановите его сначала (/stopparse)")
            return

        if not self.config.parser.urls:
            self._send_message(cmd.chat_id, "❌ Нет URL для парсинга. Добавьте через /addurl")
            return

        self._send_message(cmd.chat_id, "🔄 Запускаю однократный парсинг...")

        # Run in background thread
        def run_parse():
            try:
                stats = self.parser.parse_once()
                summary = {
                    "total_checked": stats.total_checked,
                    "new_ads": stats.new_ads,
                    "duplicates": stats.duplicates,
                    "filtered": stats.filtered,
                    "errors": stats.errors,
                    "duration": str(stats.start_time)  # placeholder
                }
                self.notifier.send_summary(cmd.chat_id, [], summary)
            except Exception as e:
                logger.error(f"Parse once error: {e}")
                self._send_message(cmd.chat_id, f"❌ Ошибка парсинга: {e}")

        threading.Thread(target=run_parse, daemon=True).start()

    def cmd_settings(self, cmd: BotCommand) -> None:
        """Settings command."""
        self.notifier.send_settings(cmd.chat_id, self.config)

    def cmd_setprice(self, cmd: BotCommand) -> None:
        """Set price range command."""
        if len(cmd.args) < 2:
            self._send_message(cmd.chat_id, "❌ Укажите мин и макс цену: <code>/setprice 100000 5000000</code>")
            return

        try:
            min_price = int(cmd.args[0])
            max_price = int(cmd.args[1])
        except ValueError:
            self._send_message(cmd.chat_id, "❌ Цены должны быть числами")
            return

        self.config.parser.min_price = min_price
        self.config.parser.max_price = max_price
        self._send_message(cmd.chat_id, f"✅ Ценовой диапазон: {min_price:,} - {max_price:,} ₽".replace(',', ' '))

    def cmd_setkeywords(self, cmd: BotCommand) -> None:
        """Set keywords whitelist command."""
        if not cmd.args:
            self.config.parser.keywords_whitelist = []
            self._send_message(cmd.chat_id, "✅ Ключевые слова очищены")
            return

        keywords = [kw.strip() for kw in " ".join(cmd.args).split(",") if kw.strip()]
        self.config.parser.keywords_whitelist = keywords
        self._send_message(cmd.chat_id, f"✅ Ключевые слова: {', '.join(keywords) or 'не заданы'}")

    def cmd_setblacklist(self, cmd: BotCommand) -> None:
        """Set keywords blacklist command."""
        if not cmd.args:
            self.config.parser.keywords_blacklist = []
            self._send_message(cmd.chat_id, "✅ Стоп-слова очищены")
            return

        keywords = [kw.strip() for kw in " ".join(cmd.args).split(",") if kw.strip()]
        self.config.parser.keywords_blacklist = keywords
        self._send_message(cmd.chat_id, f"✅ Стоп-слова: {', '.join(keywords) or 'не заданы'}")

    def cmd_setpages(self, cmd: BotCommand) -> None:
        """Set max pages command."""
        if not cmd.args:
            self._send_message(cmd.chat_id, f"❌ Укажите число страниц: <code>/setpages 10</code>")
            return

        try:
            pages = int(cmd.args[0])
            if pages < 1 or pages > 100:
                raise ValueError
        except ValueError:
            self._send_message(cmd.chat_id, "❌ Страниц должно быть от 1 до 100")
            return

        self.config.parser.max_pages = pages
        self._send_message(cmd.chat_id, f"✅ Макс. страниц: {pages}")

    def cmd_setpause(self, cmd: BotCommand) -> None:
        """Set pause between cycles command."""
        if not cmd.args:
            self._send_message(cmd.chat_id, f"❌ Укажите паузу в секундах: <code>/setpause 60</code>")
            return

        try:
            pause = int(cmd.args[0])
            if pause < 10:
                raise ValueError
        except ValueError:
            self._send_message(cmd.chat_id, "❌ Пауза должна быть числом (мин. 10 сек)")
            return

        self.config.parser.pause_general = pause
        self._send_message(cmd.chat_id, f"✅ Пауза между циклами: {pause} сек")

    def cmd_pause(self, cmd: BotCommand) -> None:
        """Pause parser command."""
        self.parser.pause()
        self._send_message(cmd.chat_id, "⏸ Парсер приостановлен")

    def cmd_resume(self, cmd: BotCommand) -> None:
        """Resume parser command."""
        self.parser.resume()
        self._send_message(cmd.chat_id, "▶️ Парсер продолжен")

    def cmd_stats(self, cmd: BotCommand) -> None:
        """Show statistics command."""
        stats = self.parser.get_stats()
        lines = [
            "📊 <b>Статистика парсера</b>",
            "",
            f"🔍 Всего проверено: <b>{stats['total_checked']}</b>",
            f"✅ Новых объявлений: <b>{stats['new_ads']}</b>",
            f"⏭ Дубликатов: <b>{stats['duplicates']}</b>",
            f"🚫 Отфильтровано: <b>{stats['filtered']}</b>",
            f"❌ Ошибок: <b>{stats['errors']}</b>",
            f"🔄 Циклов: <b>{stats['cycles']}</b>",
            f"⏱ Время работы: <b>{stats['uptime']}</b>",
        ]
        self._send_message(cmd.chat_id, "\n".join(lines))

    def start_polling(self) -> None:
        """Start polling for updates."""
        logger.info("Starting bot polling...")
        self._stop_event.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()

    def _poll_loop(self) -> None:
        """Main polling loop."""
        while not self._stop_event.is_set():
            try:
                updates = self._get_updates()
                for update in updates:
                    self._offset = update["update_id"] + 1
                    cmd = self._parse_command(update)
                    if cmd:
                        self._handle_command(cmd)
            except Exception as e:
                logger.error(f"Polling error: {e}")
                import time
                time.sleep(5)

    def stop_polling(self) -> None:
        """Stop polling."""
        logger.info("Stopping bot polling...")
        self._stop_event.set()
        if self._poll_thread:
            self._poll_thread.join(timeout=5)

    def send_message(self, chat_id: int, text: str) -> bool:
        """Send message to chat (public method)."""
        return self._send_message(chat_id, text)

    def broadcast(self, message: str) -> None:
        """Send message to all allowed chats."""
        for chat_id in self.telegram_config.allowed_chat_ids:
            self._send_message(chat_id, message)

    def close(self) -> None:
        """Clean up."""
        self.stop_polling()
        self.session.close()
        self.notifier.close()