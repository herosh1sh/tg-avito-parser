"""Format ads for beautiful Telegram messages."""
import re
from typing import Optional
from html import escape

from parser.models import ParsedAd


def escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return escape(text, quote=False)


def truncate(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """Truncate text to max length."""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix


def format_price(price_str: str) -> str:
    """Format price with bold and proper spacing."""
    # Add thousand separators
    try:
        # Extract numbers
        numbers = re.findall(r'\d+', price_str.replace(' ', ''))
        if numbers:
            value = int(''.join(numbers))
            formatted = f"{value:,}".replace(',', ' ')
            # Keep currency symbol
            if '₽' in price_str or 'руб' in price_str.lower():
                return f"<b>{formatted} ₽</b>"
            return f"<b>{formatted}</b>"
    except (ValueError, AttributeError):
        pass
    return f"<b>{escape_html(price_str)}</b>"


def format_ad_message(ad: ParsedAd, index: int = 0, total: int = 0) -> str:
    """Format a single ad as a beautiful HTML message for Telegram."""
    lines = []

    # Header with index
    if total > 0:
        lines.append(f"📋 <b>Объявление {index}/{total}</b>")
    else:
        lines.append("📋 <b>Новое объявление</b>")

    lines.append("")  # Empty line

    # Title with link
    title = escape_html(ad.title)
    url = ad.url
    lines.append(f"🏷 <a href=\"{url}\">{title}</a>")

    lines.append("")

    # Price
    lines.append(f"💰 Цена: {format_price(ad.price)}")

    # Location
    if ad.location:
        lines.append(f"📍 {escape_html(ad.location)}")

    # Category
    if ad.category:
        lines.append(f"📂 {escape_html(ad.category)}")

    # Views
    if ad.views_total is not None:
        views_str = f"👁 Просмотров: <b>{ad.views_total:,}</b>".replace(',', ' ')
        if ad.views_today is not None:
            views_str += f" (сегодня: <b>{ad.views_today}</b>)"
        lines.append(views_str)

    # Promotion/Reserved badges
    badges = []
    if ad.is_promoted:
        badges.append("⭐ <b>Продвинуто</b>")
    if ad.is_reserved:
        badges.append("🔒 <b>В резерве</b>")
    if badges:
        lines.append(" | ".join(badges))

    # Seller
    if ad.seller_id:
        lines.append(f"👤 Продавец: <code>{escape_html(ad.seller_id)}</code>")

    # Description preview
    if ad.description:
        desc = escape_html(truncate(ad.description, 200))
        lines.append("")
        lines.append(f"📝 {desc}")

    # URL at the bottom
    lines.append("")
    lines.append(f"🔗 <a href=\"{url}\">Открыть на Авито</a>")

    return "\n".join(lines)


def format_ad_compact(ad: ParsedAd) -> str:
    """Format ad in compact form for lists."""
    parts = []

    # Title with link
    title = escape_html(truncate(ad.title, 60))
    parts.append(f"🏷 <a href=\"{ad.url}\">{title}</a>")

    # Price
    parts.append(f"💰 {format_price(ad.price)}")

    # Location
    if ad.location:
        parts.append(f"📍 {escape_html(ad.location)}")

    # Views
    if ad.views_total is not None:
        parts.append(f"👁 {ad.views_total:,}".replace(',', ' '))

    # Badges
    badges = []
    if ad.is_promoted:
        badges.append("⭐")
    if ad.is_reserved:
        badges.append("🔒")
    if badges:
        parts.append(" ".join(badges))

    return " | ".join(parts)


def format_summary_message(ads: list, stats: dict) -> str:
    """Format a summary message with parsing statistics."""
    lines = [
        "📊 <b>Результаты парсинга</b>",
        "",
        f"🔍 Всего проверено: <b>{stats.get('total_checked', 0)}</b>",
        f"✅ Новых объявлений: <b>{stats.get('new_ads', 0)}</b>",
        f"⏭ Пропущено (дубликаты): <b>{stats.get('duplicates', 0)}</b>",
        f"🚫 Отфильтровано: <b>{stats.get('filtered', 0)}</b>",
    ]

    if stats.get('errors', 0) > 0:
        lines.append(f"❌ Ошибок: <b>{stats['errors']}</b>")

    lines.append("")
    lines.append(f"⏱ Время: {stats.get('duration', 'N/A')}")

    if ads:
        lines.append("")
        lines.append("📋 <b>Последние объявления:</b>")
        for i, ad in enumerate(ads[:5], 1):
            lines.append(f"{i}. {format_ad_compact(ad)}")

    return "\n".join(lines)


def format_help_message() -> str:
    """Format help message for bot commands."""
    return """
🤖 <b>Avito Parser Bot - Помощь</b>

<b>Основные команды:</b>
/start - Запустить бота и показать меню
/help - Показать это сообщение
/status - Статус парсера и статистика

<b>Управление URL:</b>
/addurl <ссылка> - Добавить URL для парсинга
/delurl <номер> - Удалить URL по номеру
/listurls - Список отслеживаемых URL

<b>Управление парсингом:</b>
/startparse - Запустить парсинг
/stopparse - Остановить парсинг
/parseonce - Однократный запуск парсинга

<b>Настройки (только админы):</b>
/settings - Показать текущие настройки
/setprice <min> <max> - Установить ценовой диапазон
/setkeywords <слова через запятую> - Ключевые слова (whitelist)
/setblacklist <слова через запятую> - Стоп-слова (blacklist)
/setpages <число> - Макс. страниц на URL
/setpause <секунды> - Пауза между циклами

<b>Примеры:</b>
<code>/addurl https://www.avito.ru/moskva/kvartiry/prodam</code>
<code>/setprice 1000000 5000000</code>
<code>/setkeywords новая, срочно, от владельца</code>

<b>Примечания:</b>
• Бот парсит объявления по расписанию
• Новые объявления присылаются в чат автоматически
• Используйте фильтры для получения только релевантных объявлений
""".strip()


def format_settings_message(config) -> str:
    """Format current settings as a message."""
    lines = [
        "⚙️ <b>Текущие настройки</b>",
        "",
        f"📄 URL для парсинга (<b>{len(config.parser.urls)}</b>):",
    ]

    for i, url in enumerate(config.parser.urls, 1):
        lines.append(f"  {i}. <code>{escape_html(url)}</code>")

    if not config.parser.urls:
        lines.append("  <i>Не настроено</i>")

    lines.extend([
        "",
        f"📑 Страниц на URL: <b>{config.parser.max_pages}</b>",
        f"💰 Цена: <b>{config.parser.min_price:,} - {config.parser.max_price:,} ₽</b>".replace(',', ' '),
        f"🔑 Ключевые слова: <b>{', '.join(config.parser.keywords_whitelist) or 'не заданы'}</b>",
        f"🚫 Стоп-слова: <b>{', '.join(config.parser.keywords_blacklist) or 'не заданы'}</b>",
        f"👤 Игнорировать продавцов: <b>{len(config.parser.seller_blacklist)}</b>",
        f"⏱ Пауза между циклами: <b>{config.parser.pause_general} сек</b>",
        f"⏱ Пауза между URL: <b>{config.parser.pause_between_links} сек</b>",
        f"🔄 Макс. попыток: <b>{config.parser.max_retries}</b>",
        f"⏰ Таймаут запроса: <b>{config.parser.timeout} сек</b>",
        f"📅 Макс. возраст: <b>{config.parser.max_age_seconds // 3600} ч</b>",
        f"🚫 Игнорировать продвинутые: <b>{'Да' if config.parser.ignore_promoted else 'Нет'}</b>",
        f"🔒 Игнорировать в резерве: <b>{'Да' if config.parser.ignore_reserved else 'Нет'}</b>",
        f"👁 Парсить просмотры: <b>{'Да' if config.parser.parse_views else 'Нет'}</b>",
        f"📝 Парсить описание: <b>{'Да' if config.parser.parse_description else 'Нет'}</b>",
    ])

    if config.parser.proxy:
        lines.append(f"🌐 Прокси: <b>Настроен</b>")
    else:
        lines.append(f"🌐 Прокси: <b>Не настроен</b>")

    return "\n".join(lines)