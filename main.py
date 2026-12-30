import logging
import os
import urllib.parse

import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/159.0.0.0 Safari/537.36"
    ),
    "Referer": "https://yadonor.ru/donorstvo/gde-sdat/where?region_id=79&city_id=112",
    "Accept": "application/json, text/plain, */*",
    "X-Requested-With": "XMLHttpRequest",
}

PAGE_URL = "https://yadonor.ru/donorstvo/gde-sdat/where?region_id=79&city_id=112"
API_URL = "https://yadonor.ru/api/blood_stations/list?region_id=79&city_id=112"


def _make_session():
    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        session.get(PAGE_URL, timeout=15)
        xsrf = session.cookies.get("XSRF-TOKEN")
        if xsrf:
            session.headers["X-Xsrf-Token"] = urllib.parse.unquote(xsrf)
    except Exception as e:
        logger.error(f"Не удалось получить XSRF-токен: {e}")
    return session


def get_centers():
    session = _make_session()
    try:
        response = session.get(API_URL, timeout=15)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        logger.error(f"Ошибка загрузки списка центров: {e}")
        return []

    items = data.get("data", []) if isinstance(data, dict) else []
    logger.info(f"Всего центров: {len(items)}")
    if items:
        logger.info(f"Первый объект API: {items[0]}")
    return items


def run_check(blood_group, rh):
    centers = get_centers()
    if not centers:
        return "❌ Не удалось получить данные о центрах. Возможно, сайт временно недоступен."

    lines = [f"🩸 Центры Санкт-Петербурга ({len(centers)}):"]
    for c in centers[:10]:  # первые 10, чтобы не превысить лимит сообщения
        title = c.get("title", "Без названия")
        address = c.get("address", "")
        href = c.get("href", "")
        link = f"https://yadonor.ru/donor/{href}" if href else ""
        display = title[:50] + "..." if len(title) > 50 else title
        lines.append(f"• {display}\n  {address}" + (f"\n  {link}" if link else ""))

    lines.append(
        f"\n⚠️ Статусы «светофора» для {blood_group} {rh} пока не подключены — "
        "нужен отдельный запрос к API."
    )
    return "\n".join(lines)


# ========== КОМАНДЫ БОТА ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🩸 Проверить группу крови", callback_data="check_blood")],
        [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
    ]
    await update.message.reply_text(
        "👋 Привет! Я помогу найти учреждения, где срочно нужна твоя кровь.\n\nВыбери действие:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🩸 *Как использовать бота*\n\n"
        "1. Нажми 'Проверить группу крови'\n"
        "2. Выбери свою группу (0, A, B, AB)\n"
        "3. Выбери резус (+ или -)\n"
        "4. Бот проверит центры и пришлет результат",
        parse_mode="Markdown",
    )


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "help":
        await query.edit_message_text(
            "🩸 *Как использовать бота*\n\n"
            "1. Нажми 'Проверить группу крови'\n"
            "2. Выбери свою группу (0, A, B, AB)\n"
            "3. Выбери резус (+ или -)\n"
            "4. Бот проверит центры и пришлет результат",
            parse_mode="Markdown",
        )
        return

    if query.data == "check_blood":
        keyboard = [
            [InlineKeyboardButton("0 (I)", callback_data="group_0")],
            [InlineKeyboardButton("A (II)", callback_data="group_A")],
            [InlineKeyboardButton("B (III)", callback_data="group_B")],
            [InlineKeyboardButton("AB (IV)", callback_data="group_AB")],
            [InlineKeyboardButton("🔙 Назад", callback_data="back")],
        ]
        await query.edit_message_text(
            "🩸 *Выбери группу крови:*",
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode="Markdown",
        )
        return

    if query.data.startswith("group_"):
        group_map = {"0": "0 (I)", "A": "A (II)", "B": "B (III)", "AB": "AB (IV)"}
        key = query.data.replace("group_", "")
        if key in group_map:
            context.user_data["blood_group"] = group_map[key]
            keyboard = [
                [InlineKeyboardButton("Rh+ (+)", callback_data="rh_+")],
                [InlineKeyboardButton("Rh- (-)", callback_data="rh_-")],
                [InlineKeyboardButton("🔙 Назад", callback_data="check_blood")],
            ]
            await query.edit_message_text(
                f"🩸 *Группа: {group_map[key]}*\n\nТеперь выбери резус-фактор:",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode="Markdown",
            )
        return

    if query.data.startswith("rh_"):
        rh = query.data.replace("rh_", "")
        rh_display = "Rh+" if rh == "+" else "Rh-"
        blood_group = context.user_data.get("blood_group", "не указана")

        await query.edit_message_text(
            f"🩸 *Проверка для {blood_group} {rh_display}*\n\n⏳ Начинаю поиск...",
            parse_mode="Markdown",
        )

        try:
            result = run_check(blood_group, rh_display)
            await query.edit_message_text(result)
        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка при проверке: {e}")
        return

    if query.data == "back":
        keyboard = [
            [InlineKeyboardButton("🩸 Проверить группу крови", callback_data="check_blood")],
            [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
        ]
        await query.edit_message_text(
            "👋 Привет! Я помогу найти учреждения, где срочно нужна твоя кровь.\n\nВыбери действие:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return


def main():
    if not TOKEN:
        print("⚠️ Токен не задан. Установите переменную окружения TELEGRAM_BOT_TOKEN.")
        return

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(button_handler))

    print("🤖 Бот запущен.")
    app.run_polling(allowed_updates=Update.ALL_TYPES, timeout=60)


if __name__ == "__main__":
    main()
