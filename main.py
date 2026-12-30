import asyncio
import logging
import os

from playwright.async_api import async_playwright
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

PAGE_URL = "https://yadonor.ru/donorstvo/gde-sdat/where?region_id=79&city_id=112"
API_PART = "/api/blood_stations/list"


async def fetch_centers_via_playwright():
    """Открывает страницу в headless-браузере и перехватывает JSON blood_stations/list."""
    captured = {}

    async def on_response(response):
        if API_PART in response.url and response.status == 200:
            try:
                captured["data"] = await response.json()
                logger.info(f"Перехвачен API: {response.url}")
            except Exception as e:
                logger.error(f"Не удалось разобрать JSON: {e}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"],
        )
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/159.0.0.0 Safari/537.36"
            )
        )
        page = await context.new_page()
        page.on("response", on_response)

        try:
            await page.goto(PAGE_URL, wait_until="networkidle", timeout=30000)
        except Exception as e:
            logger.error(f"Ошибка загрузки страницы: {e}")

        # Даём время на перехват
        await asyncio.sleep(2)
        await browser.close()

    data = captured.get("data")
    if isinstance(data, dict):
        items = data.get("data", [])
    elif isinstance(data, list):
        items = data
    else:
        items = []

    logger.info(f"Всего центров: {len(items)}")
    if items:
        logger.info(f"Первый объект API: {items[0]}")
    return items


def run_check_sync(blood_group, rh):
    """Синхронная обёртка для вызова из async-кода."""
    try:
        centers = asyncio.run(fetch_centers_via_playwright())
    except Exception as e:
        logger.error(f"Ошибка Playwright: {e}")
        return "❌ Не удалось получить данные о центрах."

    if not centers:
        return "❌ Не удалось получить данные о центрах. Возможно, сайт временно недоступен."

    lines = [f"🩸 *Центры Санкт-Петербурга* ({len(centers)}):"]
    for c in centers[:10]:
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
            result = await asyncio.to_thread(run_check_sync, blood_group, rh_display)
            await query.edit_message_text(result, parse_mode="Markdown")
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
