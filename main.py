#!/usr/bin/env python3
"""Avito Parser Telegram Bot - Main entry point."""
import sys
import logging
import signal
import argparse
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from config.settings import load_config, create_example_config, Config
from parser.avito_parser import AvitoParser
from notifications import TelegramNotifier
from bot.bot import AvitoParserBot

# Setup logging
def setup_logging(level: str = "INFO") -> None:
    """Configure logging."""
    log_format = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format=log_format,
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("logs/avito_parser.log", encoding="utf-8")
        ]
    )

    # Reduce noise from libraries
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Avito Parser Telegram Bot")
    parser.add_argument(
        "-c", "--config",
        default="config.toml",
        help="Path to config file (default: config.toml)"
    )
    parser.add_argument(
        "--create-config",
        action="store_true",
        help="Create example config file and exit"
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level"
    )
    args = parser.parse_args()

    # Create logs directory
    Path("logs").mkdir(exist_ok=True)

    # Setup logging
    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    config_path = Path(args.config)

    # Create example config if requested
    if args.create_config:
        create_example_config(config_path)
        return

    # Load configuration
    try:
        config = load_config(config_path)
    except FileNotFoundError:
        logger.error(f"Config file not found: {config_path}")
        logger.info("Run with --create-config to create example config")
        sys.exit(1)
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        sys.exit(1)

    # Validate config
    if not config.telegram.bot_token or config.telegram.bot_token == "YOUR_BOT_TOKEN_HERE":
        logger.error("Bot token not configured! Edit config.toml")
        sys.exit(1)

    if not config.telegram.admin_chat_ids:
        logger.warning("No admin chat IDs configured. Bot commands will not work.")

    if not config.parser.urls:
        logger.warning("No URLs configured for parsing. Add them via /addurl command.")

    # Initialize components
    logger.info("Initializing components...")

    notifier = TelegramNotifier(config.telegram)
    avito_parser = AvitoParser(config, notifier)
    bot = AvitoParserBot(config, avito_parser)

    # Setup signal handlers
    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}, shutting down...")
        bot.close()
        avito_parser.close()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # Send startup notification
    startup_msg = """
🤖 <b>Avito Parser Bot запущен</b>

Используйте /help для списка команд.
    """.strip()
    bot.broadcast(startup_msg)

    logger.info("Bot started. Press Ctrl+C to stop.")

    try:
        # Start bot polling (blocks until stopped)
        bot.start_polling()

        # Keep main thread alive
        import threading
        while threading.main_thread().is_alive():
            import time
            time.sleep(1)

    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    finally:
        logger.info("Shutting down...")
        bot.close()
        avito_parser.close()
        logger.info("Goodbye!")


if __name__ == "__main__":
    main()