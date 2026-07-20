import sys
sys.stdout.reconfigure(line_buffering=True)
import logging
import requests
from bs4 import BeautifulSoup
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# ========== КОНФИГУРАЦИЯ ==========
TOKEN = "8952431847:AAGFZ6HoC_eMIgVlBvNjt41WriCOab8Nppg"  # Замените на ваш токен от @BotFather

# === НАСТРОЙКА PROXY (SOCKS5) ===
# Укажите здесь адрес вашего SOCKS5 прокси
# Если прокси без логина/пароля:
# PROXY = "socks5://адрес:порт"
# Если с логином/паролем:
# PROXY = "socks5://логин:пароль@адрес:порт"
# Если прокси не нужен, оставьте пустым: PROXY = ""
PROXY = ""  # Пример (замените  на свой)
# =================================

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

def get_centers_list():
    """Получает список центров через HTTP-запрос с прокси"""
    url = "https://yadonor.ru/donorstvo/gde-sdat/where?region_id=79&city_id=112"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    # Настраиваем прокси, если он указан
    proxies = {}
    if PROXY:
        proxies = {"http": PROXY, "https": PROXY}
    
    try:
        response = requests.get(url, headers=headers, proxies=proxies, timeout=15)
        soup = BeautifulSoup(response.text, 'html.parser')
    except Exception as e:
        logger.error(f"Ошибка загрузки списка центров: {e}")
        return []
    
    centers = []
    for card in soup.select('.section-search__clinic'):
        name_elem = card.select_one('.section-search__clinic-name')
        name = name_elem.text.strip() if name_elem else "Название не найдено"
        href = card.get('href')
        if href:
            full_url = "https://yadonor.ru" + href if href.startswith("/") else href
            centers.append((name, full_url))
    return centers

def check_center_urgent(url, blood_group, rh):
    """Проверяет статус для одного центра через HTTP-запрос с прокси"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    proxies = {}
    if PROXY:
        proxies = {"http": PROXY, "https": PROXY}
    
    try:
        response = requests.get(url, headers=headers, proxies=proxies, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')
        group_blocks = soup.select('.station-dashboard__data-col')
        for block in group_blocks:
            group_elem = block.select_one('.station-dashboard__data-group')
            if not group_elem or blood_group not in group_elem.text:
                continue
            rh_indicators = block.select('.station-dashboard__data-value')
            for indicator in rh_indicators:
                if rh not in indicator.text:
                    continue
                if 'red' in indicator.get('class', []):
                    return True
        return False
    except Exception as e:
        logger.error(f"Ошибка проверки центра {url}: {e}")
        return False

def run_check(blood_group, rh):
    """Основная функция проверки"""
    centers = get_centers_list()
    total = len(centers)
    if total == 0:
        return "❌ Не удалось найти центры. Возможно, сайт временно недоступен или прокси не работает."
    
    result = []
    for name, url in centers:
        display_name = name[:40] + "..." if len(name) > 40 else name
        if check_center_urgent(url, blood_group, rh):
            result.append(f"🩸 {display_name}\n   {url}")
    
    if result:
        return f"🔴 **Острая потребность в {blood_group} {rh}**\n\n" + "\n\n".join(result)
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
        reply_markup=reply_markup
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🩸 **Как использовать бота**\n\n"
        "1. Нажми 'Проверить группу крови'\n"
        "2. Выбери свою группу (0, A, B, AB)\n"
        "3. Выбери резус (+ или -)\n"
        "4. Бот проверит все центры и пришлет результат\n\n"
        "⏱ Время ожидания: 5-10 секунд"
    )

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    if query.data == "help":
        await query.edit_message_text(
            "🩸 **Как использовать бота**\n\n"
            "1. Нажми 'Проверить группу крови'\n"
            "2. Выбери свою группу (0, A, B, AB)\n"
            "3. Выбери резус (+ или -)\n"
            "4. Бот проверит все центры и пришлет результат\n\n"
            "⏱ Время ожидания: 5-10 секунд"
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
        await query.edit_message_text("🩸 **Выбери группу крови:**", reply_markup=reply_markup)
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
                f"🩸 **Группа: {group_map[key]}**\n\nТеперь выбери резус-фактор:",
                reply_markup=reply_markup
            )
        return
    
    if query.data.startswith("rh_"):
        rh = query.data.replace("rh_", "")
        rh_display = "Rh+" if rh == "+" else "Rh-"
        blood_group = context.user_data.get("blood_group", "не указана")
        
        await query.edit_message_text(
            f"🩸 **Проверка для {blood_group} {rh_display}**\n\n"
            "⏳ Начинаю поиск... Это займет 5-10 секунд.\n"
            "Пожалуйста, подожди."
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
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(
            "👋 Привет! Я помогу найти учреждения, где срочно нужна твоя кровь.\n\n"
            "Выбери действие:",
            reply_markup=reply_markup
        )
        return

# ========== ЗАПУСК ==========
def main():
    if TOKEN == "ВАШ_ТОКЕН":
        print("⚠️ Вставьте ваш токен в переменную TOKEN в коде!")
        return
    
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    
    print("🤖 Бот запущен. Нажмите Ctrl+C для остановки.")
    app.run_polling(allowed_updates=Update.ALL_TYPES, timeout=60)

if __name__ == "__main__":
    main()
