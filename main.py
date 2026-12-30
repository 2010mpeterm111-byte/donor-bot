import logging
import os
import urllib.parse

import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# ========== КОНФИГУРАЦИЯ ==========
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
# =================================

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
    """Создаёт сессию с заголовками и XSRF-токеном."""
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
    """Получает список центров через JSON API."""
    session = _make_session()
    try:
        response = session.get(API_URL, timeout=15)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        logger.error(f"Ошибка загрузки списка центров: {e}")
        return []

    # API может вернуть список сразу или обёрнутый в {"data": [...]}
    if isinstance(data, dict):
        items = data.get("data") or data.get("items") or data.get("results") or []
    elif isinstance(data, list):
        items = data
    else:
        items = []

    if items:
        logger.info(f"Первый объект API: {items[0]}")
        logger.info(f"Всего центров: {len(items)}")
    else:
        logger.warning(f"API вернул пустой список или неожиданную структуру: {str(data)[:500]}")
    return items


def _get_field(obj, *names, default=None):
    """Ищет поле по нескольким возможным именам."""
    for name in names:
        if isinstance(obj, dict) and name in obj and obj[name] is not None:
            return obj[name]
    return default


def check_center_urgent(center, blood_group, rh):
    """Проверяет, нужна ли кровь данной группы в центре.

    Точная логика зависит от структуры JSON. Здесь — адаптивная проверка:
    ищем в данных центра группы крови и резус, проверяем признак 'red'/urgent.
    """
    # Вариант 1: у центра есть список групп/статусов
    groups = _get_field(center, "blood_groups", "groups", "blood_group_data", "dashboard", "statuses")
    if isinstance(groups, list):
        for g in groups:
            group_name = _get_field(g, "group", "blood_group", "name", "title", default="")
            rh_name = _get_field(g, "rh", "rhesus", "rh_factor", default="")
            urgent = _get_field(g, "urgent", "is_urgent", "red", "status", default=False)

            if blood_group.split()[0] not in str(group_name):
                continue
            rh_clean = rh.replace("Rh", "").strip()
            if rh_clean not in str(rh_name):
                continue
            if urgent in (True, "red", "urgent", "critical", 1, "1"):
                return True
        return False

    # Вариант 2: плоские поля прямо в объекте центра
    group_name = str(_get_field(center, "blood_group", "group", default=""))
    rh_name = str(_get_field(center, "rh", "rhesus", default=""))
    urgent = _get_field(center, "urgent", "is_urgent", "status", default=False)
    if blood_group.split()[0] in group_name:
        rh_clean = rh.replace("Rh", "").strip()
        if rh_clean in rh_name and urgent in (True, "red", "urgent", "critical", 1, "1"):
            return True
    return False


def run_check(blood_group, rh):
    """Основная функция проверки."""
    centers = get_centers()
    if not centers:
        return "❌ Не удалось получить данные о центрах. Возможно, сайт временно недоступен."

    result = []
    for center in centers:
        name = str(_get_field(center, "name", "title", "clinic_name", default="Название не найдено"))
        url = str(_get_field(center, "url", "link", "href", default=""))
        display_name = name[:40] + "..." if len(name) > 40 else name

        if check_center_urgent(center, blood_group, rh):
            result.append(f"🩸 {display_name}\n   {url}")

    if result:
        return (
            f"🔴 *Острая потребность в {blood_group} {rh}*\n\n"
            + "\n\n".join(result)
        )
    else:
        return f"✅ К сожалению, центров с острой потребностью {blood_group} {rh} не найдено."


# ========== КОМАНДЫ БОТА ==========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("🩸 Проверить группу крови", callback_data="check_blood")],
        [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(
        "👋 Привет! Я помогу найти учреждения, где срочно нужна твоя кровь.\n\n"
        "Выбери действие:",
        reply_markup=reply_markup,
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🩸 *Как использовать бота*\n\n"
        "1. Нажми 'Проверить группу крови'\n"
        "2. Выбери свою группу (0, A, B, AB)\n"
        "3. Выбери резус (+ или -)\n"
        "4. Бот проверит все центры и пришлет результат\n\n"
        "⏱ Время ожидания: 5-10 секунд",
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
            "4. Бот проверит все центры и пришлет результат\n\n"
            "⏱ Время ожидания: 5-10 секунд",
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
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            "🩸 *Выбери группу крови:*",
            reply_markup=reply_markup,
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
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(
                f"🩸 *Группа: {group_map[key]}*\n\nТеперь выбери резус-фактор:",
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )
        return

    if query.data.startswith("rh_"):
        rh = query.data.replace("rh_", "")
        rh_display = "Rh+" if rh == "+" else "Rh-"
        blood_group = context.user_data.get("blood_group", "не указана")

        await query.edit_message_text(
            f"🩸 *Проверка для {blood_group} {rh_display}*\n\n"
            "⏳ Начинаю поиск... Это займет 5-10 секунд.\n"
            "Пожалуйста, подожди.",
            parse_mode="Markdown",
        )

        try:
            result = run_check(blood_group, rh_display)
            await query.edit_message_text(result, parse_mode="Markdown")
        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка при проверке: {e}")
        return

    if query.data == "back":
        keyboard = [
            [InlineKeyboardButton("🩸 Проверить группу крови", callback_data="check_blood")],
            [InlineKeyboardButton("ℹ️ Помощь", callback_data="help")],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            "👋 Привет! Я помогу найти учреждения, где срочно нужна твоя кровь.\n\n"
            "Выбери действие:",
            reply_markup=reply_markup,
        )
        return


# ========== ЗАПУСК ==========
def main():
    if not TOKEN:
        print("⚠️ Токен не задан. Установите переменную окружения TELEGRAM_BOT_TOKEN.")
        return

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(button_handler))

    print("🤖 Бот запущен. Нажмите Ctrl+C для остановки.")
    app.run_polling(allowed_updates=Update.ALL_TYPES, timeout=60)


if __name__ == "__main__":
    main()
