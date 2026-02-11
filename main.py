#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram Bot Game - Питомец Ваня
Игра по уходу за виртуальным питомцем
"""

import os
import logging
import random
import sqlite3
from datetime import datetime, time, timedelta
import pytz
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Константы
MOSCOW_TZ = pytz.timezone('Europe/Moscow')
DB_FILE = 'pet_game.db'

# ====== БАЗА ДАННЫХ ======
def init_db():
    """Инициализация базы данных"""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            pet_name TEXT,
            total_experience INTEGER DEFAULT 0,
            days_lived INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_stats (
            user_id INTEGER,
            date TEXT,
            morning_fed INTEGER DEFAULT 0,
            lunch_fed INTEGER DEFAULT 0,
            dinner_fed INTEGER DEFAULT 0,
            morning_walk INTEGER DEFAULT 0,
            evening_walk INTEGER DEFAULT 0,
            total_feedings INTEGER DEFAULT 0,
            total_walks INTEGER DEFAULT 0,
            anger_scale REAL DEFAULT 0,
            hunger_scale REAL DEFAULT 0,
            is_sick BOOLEAN DEFAULT 0,
            in_boycott BOOLEAN DEFAULT 0,
            boycott_start TIMESTAMP,
            sick_start TIMESTAMP,
            last_updated TIMESTAMP,
            PRIMARY KEY (user_id, date)
        )
    ''')
    
    conn.commit()
    conn.close()

def get_or_create_user(user_id: int, username: str = None) -> dict:
    """Получение или создание пользователя"""
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    
    if not user:
        pet_name = f"Ваня_{username}" if username else f"Ваня_{user_id}"
        cursor.execute('''
            INSERT INTO users (user_id, username, pet_name)
            VALUES (?, ?, ?)
        ''', (user_id, username, pet_name))
        conn.commit()
        cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        user = cursor.fetchone()
    
    conn.close()
    
    return {
        'user_id': user[0],
        'username': user[1],
        'pet_name': user[2],
        'total_experience': user[3],
        'days_lived': user[4]
    }

def get_today_stats(user_id: int) -> dict:
    """Получение статистики за сегодня"""
    moscow_now = datetime.now(MOSCOW_TZ)
    today = moscow_now.date().isoformat()
    
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    cursor.execute('SELECT * FROM daily_stats WHERE user_id = ? AND date = ?', (user_id, today))
    stats = cursor.fetchone()
    
    if not stats:
        cursor.execute('''
            INSERT INTO daily_stats (user_id, date, last_updated)
            VALUES (?, ?, ?)
        ''', (user_id, today, moscow_now.isoformat()))
        conn.commit()
        cursor.execute('SELECT * FROM daily_stats WHERE user_id = ? AND date = ?', (user_id, today))
        stats = cursor.fetchone()
    
    conn.close()
    
    return {
        'user_id': stats[0],
        'date': stats[1],
        'morning_fed': stats[2],
        'lunch_fed': stats[3],
        'dinner_fed': stats[4],
        'morning_walk': stats[5],
        'evening_walk': stats[6],
        'total_feedings': stats[7],
        'total_walks': stats[8],
        'anger_scale': stats[9],
        'hunger_scale': stats[10],
        'is_sick': bool(stats[11]),
        'in_boycott': bool(stats[12]),
        'boycott_start': stats[13],
        'sick_start': stats[14],
        'last_updated': stats[15]
    }

def update_stats(user_id: int, **kwargs):
    """Обновление статистики"""
    moscow_now = datetime.now(MOSCOW_TZ)
    today = moscow_now.date().isoformat()
    
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    fields = ', '.join([f"{k} = ?" for k in kwargs.keys()])
    fields += ", last_updated = ?"
    values = list(kwargs.values()) + [moscow_now.isoformat(), user_id, today]
    
    cursor.execute(f'''
        UPDATE daily_stats 
        SET {fields}
        WHERE user_id = ? AND date = ?
    ''', values)
    
    conn.commit()
    conn.close()

# ====== ИГРОВАЯ ЛОГИКА ======

def calculate_anger_penalty(missed_feedings: int, missed_walks: int) -> float:
    """Расчет штрафа к шкале негодования"""
    anger = 0
    
    if missed_feedings >= 1:
        anger += random.randint(28, 30)
    if missed_feedings >= 2:
        anger += random.randint(20, 22)
    if missed_feedings >= 3:
        anger += random.randint(32, 34)
    
    if missed_walks >= 1:
        anger += random.randint(16, 20)
    if missed_walks >= 2:
        anger += random.randint(16, 20)
    
    return anger

def calculate_hunger_penalty(stats: dict) -> float:
    """Расчет штрафа к шкале голода"""
    hunger = 0
    
    if not stats['morning_fed']:
        hunger += 20
    if not stats['morning_walk']:
        hunger += 20
    if not stats['lunch_fed']:
        hunger += 20
    if not stats['dinner_fed']:
        hunger += 20
    if not stats['evening_walk']:
        hunger += 20
    
    return hunger

def check_criminal_encounter() -> bool:
    """Проверка встречи с преступниками (вечером <1%)"""
    moscow_now = datetime.now(MOSCOW_TZ)
    if moscow_now.hour >= 19:
        return random.random() < 0.01
    return False

# ====== КОМАНДЫ БОТА ======

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /start"""
    user = update.effective_user
    user_data = get_or_create_user(user.id, user.username)
    
    welcome_text = f"""
🐕 **Добро пожаловать в игру "Питомец Ваня"!**

Ваш питомец: **{user_data['pet_name']}**

📋 **Правила игры:**
• Кормите питомца **3 раза в день**
• Выгуливайте **2 раза в день**
• Следите за здоровьем и настроением

⏰ **Рекомендуемый график (МСК):**
• 09:00 - 🍳 Завтрак + 🚶 Прогулка
• 14:00 - 🍲 Обед
• 19:00 - 🍕 Ужин + 🚶 Прогулка

⚠️ **Важно:**
• Не перекармливайте! (максимум 2 раза за прием)
• Не пропускайте кормления
• Вечером могут быть опасности!
• Сброс в 00:00 МСК каждый день

🎮 **Команды:**
/feed - Покормить
/walk - Выгулять
/status - Статистика
/schedule - График
"""
    
    keyboard = [
        [
            InlineKeyboardButton("🍖 Покормить", callback_data='feed'),
            InlineKeyboardButton("🚶 Выгулять", callback_data='walk')
        ],
        [
            InlineKeyboardButton("📊 Статус", callback_data='status'),
            InlineKeyboardButton("📅 График", callback_data='schedule')
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(welcome_text, reply_markup=reply_markup, parse_mode='Markdown')

async def feed_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /feed - покормить питомца"""
    query = update.callback_query
    user_id = update.effective_user.id if not query else query.from_user.id
    
    user_data = get_or_create_user(user_id)
    stats = get_today_stats(user_id)
    moscow_now = datetime.now(MOSCOW_TZ)
    
    # Проверка бойкота
    if stats['in_boycott'] and stats['boycott_start']:
        boycott_time = datetime.fromisoformat(stats['boycott_start'])
        elapsed = (moscow_now - boycott_time).total_seconds()
        
        if elapsed < 7200:
            remaining = int((7200 - elapsed) / 60)
            message = f"😤 **{user_data['pet_name']}** в бойкоте!\n⏰ Осталось: {remaining} мин"
            
            if query:
                await query.answer("Питомец в бойкоте!", show_alert=True)
                await query.edit_message_text(message, parse_mode='Markdown')
            else:
                await update.message.reply_text(message, parse_mode='Markdown')
            return
        else:
            update_stats(user_id, in_boycott=0, boycott_start=None)
            stats['in_boycott'] = False
    
    # Определяем время приема пищи
    current_hour = moscow_now.hour
    
    if 6 <= current_hour < 12:
        meal_time, meal_name, fed_count = 'morning', '🍳 Завтрак', stats['morning_fed']
    elif 12 <= current_hour < 17:
        meal_time, meal_name, fed_count = 'lunch', '🍲 Обед', stats['lunch_fed']
    else:
        meal_time, meal_name, fed_count = 'dinner', '🍕 Ужин', stats['dinner_fed']
    
    # Проверка переедания
    if fed_count >= 2:
        message = f"⚠️ **{user_data['pet_name']}** уже наелся!\n🤢 Переедание вредно!"
        
        exp_loss = 0
        if random.random() < 0.7:
            exp_loss = 2
            message += f"\n🤮 Питомец блюёт! **-{exp_loss} опыта**"
        
        if random.random() < 0.01:
            update_stats(user_id, is_sick=1, sick_start=moscow_now.isoformat())
            message += "\n🤒 Заболел от переедания!"
            exp_loss += 3
        
        if exp_loss > 0:
            conn = sqlite3.connect(DB_FILE)
            cursor = conn.cursor()
            new_exp = max(0, user_data['total_experience'] - exp_loss)
            cursor.execute('UPDATE users SET total_experience = ? WHERE user_id = ?', (new_exp, user_id))
            conn.commit()
            conn.close()
        
        if query:
            await query.answer("Переедание!", show_alert=True)
            await query.edit_message_text(message, parse_mode='Markdown')
        else:
            await update.message.reply_text(message, parse_mode='Markdown')
        return
    
    # Проверка болезни
    if stats['is_sick'] and stats['sick_start']:
        sick_time = datetime.fromisoformat(stats['sick_start'])
        elapsed = (moscow_now - sick_time).total_seconds()
        
        if elapsed < 7200:
            remaining = int((7200 - elapsed) / 60)
            message = f"🤒 **{user_data['pet_name']}** болеет!\n⏰ Выздоровление: {remaining} мин"
            
            if query:
                await query.answer("Питомец болен!", show_alert=True)
                await query.edit_message_text(message, parse_mode='Markdown')
            else:
                await update.message.reply_text(message, parse_mode='Markdown')
            return
        else:
            update_stats(user_id, is_sick=0, sick_start=None)
    
    # Кормим
    new_fed_count = fed_count + 1
    total_feedings = stats['total_feedings'] + 1
    
    update_stats(user_id, **{f'{meal_time}_fed': new_fed_count, 'total_feedings': total_feedings})
    
    emojis = ['😋', '🍖', '🥩', '🍗', '🦴']
    message = f"{random.choice(emojis)} **{user_data['pet_name']}** покормлен!\n\n"
    message += f"🍽️ {meal_name}: {new_fed_count}/2\n"
    message += f"📊 Сегодня: {total_feedings}/3\n"
    message += f"⭐ Опыт: +1 (всего: {user_data['total_experience'] + 1})"
    
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET total_experience = total_experience + 1 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()
    
    if query:
        await query.answer("Покормлен! +1 опыт")
        await query.edit_message_text(message, parse_mode='Markdown')
    else:
        await update.message.reply_text(message, parse_mode='Markdown')

async def walk_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /walk - выгулять питомца"""
    query = update.callback_query
    user_id = update.effective_user.id if not query else query.from_user.id
    
    user_data = get_or_create_user(user_id)
    stats = get_today_stats(user_id)
    moscow_now = datetime.now(MOSCOW_TZ)
    
    # Проверка бойкота
    if stats['in_boycott'] and stats['boycott_start']:
        boycott_time = datetime.fromisoformat(stats['boycott_start'])
        elapsed = (moscow_now - boycott_time).total_seconds()
        
        if elapsed < 7200:
            remaining = int((7200 - elapsed) / 60)
            message = f"😤 **{user_data['pet_name']}** в бойкоте!\n⏰ Осталось: {remaining} мин"
            
            if query:
                await query.answer("Питомец в бойкоте!", show_alert=True)
                await query.edit_message_text(message, parse_mode='Markdown')
            else:
                await update.message.reply_text(message, parse_mode='Markdown')
            return
        else:
            update_stats(user_id, in_boycott=0, boycott_start=None)
    
    # Проверка максимума
    if stats['total_walks'] >= 2:
        message = f"😴 **{user_data['pet_name']}** устал!\n🐕 Не любит гулять больше 2 раз!"
        
        if query:
            await query.answer("Устал!", show_alert=True)
            await query.edit_message_text(message, parse_mode='Markdown')
        else:
            await update.message.reply_text(message, parse_mode='Markdown')
        return
    
    # Время прогулки
    current_hour = moscow_now.hour
    
    if 6 <= current_hour < 15:
        walk_time, walk_name, walk_count = 'morning', '🌅 Утро', stats['morning_walk']
    else:
        walk_time, walk_name, walk_count = 'evening', '🌆 Вечер', stats['evening_walk']
    
    if walk_count >= 1:
        message = f"🐕 **{user_data['pet_name']}** уже гулял!"
        
        if query:
            await query.answer("Уже гулял!", show_alert=True)
            await query.edit_message_text(message, parse_mode='Markdown')
        else:
            await update.message.reply_text(message, parse_mode='Markdown')
        return
    
    # Проверка болезни
    if stats['is_sick'] and stats['sick_start']:
        sick_time = datetime.fromisoformat(stats['sick_start'])
        elapsed = (moscow_now - sick_time).total_seconds()
        
        if elapsed < 7200:
            remaining = int((7200 - elapsed) / 60)
            message = f"🤒 **{user_data['pet_name']}** болеет!\n⏰ Выздоровление: {remaining} мин"
            
            if query:
                await query.answer("Болен!", show_alert=True)
                await query.edit_message_text(message, parse_mode='Markdown')
            else:
                await update.message.reply_text(message, parse_mode='Markdown')
            return
        else:
            update_stats(user_id, is_sick=0, sick_start=None)
    
    # Прогулка
    total_walks = stats['total_walks'] + 1
    update_stats(user_id, **{f'{walk_time}_walk': 1, 'total_walks': total_walks})
    
    criminal = False
    if walk_time == 'evening' and check_criminal_encounter():
        criminal = True
    
    emojis = ['🐕', '🦮', '🐕‍🦺', '🐩']
    message = f"{random.choice(emojis)} **{user_data['pet_name']}** погулял!\n\n"
    message += f"🚶 {walk_name}\n💧 Пописал на прогулке\n"
    message += f"📊 Сегодня: {total_walks}/2\n"
    
    if criminal:
        message += "\n⚠️ Были подозрительные люди!\n🏃 Успели убежать!"
    
    message += f"\n⭐ Опыт: +1 (всего: {user_data['total_experience'] + 1})"
    
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET total_experience = total_experience + 1 WHERE user_id = ?', (user_id,))
    conn.commit()
    conn.close()
    
    if query:
        await query.answer("Погуляли! +1")
        await query.edit_message_text(message, parse_mode='Markdown')
    else:
        await update.message.reply_text(message, parse_mode='Markdown')

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /status"""
    query = update.callback_query
    user_id = update.effective_user.id if not query else query.from_user.id
    
    user_data = get_or_create_user(user_id)
    stats = get_today_stats(user_id)
    
    missed_feedings = 3 - stats['total_feedings']
    missed_walks = 2 - stats['total_walks']
    
    anger = calculate_anger_penalty(missed_feedings, missed_walks)
    hunger = calculate_hunger_penalty(stats)
    
    message = f"📊 **{user_data['pet_name']}**\n\n"
    message += f"👤 {user_data['username'] or 'Аноним'}\n"
    message += f"📅 Дней: {user_data['days_lived']}\n"
    message += f"⭐ Опыт: {user_data['total_experience']}\n\n"
    
    message += "**Сегодня:**\n"
    message += f"🍖 Кормлений: {stats['total_feedings']}/3\n"
    message += f"  • Завтрак: {stats['morning_fed']}/2\n"
    message += f"  • Обед: {stats['lunch_fed']}/2\n"
    message += f"  • Ужин: {stats['dinner_fed']}/2\n\n"
    
    message += f"🚶 Прогулок: {stats['total_walks']}/2\n"
    message += f"  • Утро: {'✅' if stats['morning_walk'] else '❌'}\n"
    message += f"  • Вечер: {'✅' if stats['evening_walk'] else '❌'}\n\n"
    
    anger_emoji = "😊" if anger < 50 else "😐" if anger < 80 else "😠"
    hunger_emoji = "😋" if hunger < 50 else "😐" if hunger < 80 else "😵"
    
    message += f"**Состояние:**\n"
    message += f"{anger_emoji} Негодование: {min(int(anger), 100)}/100\n"
    message += f"{hunger_emoji} Голод: {min(int(hunger), 100)}/100\n\n"
    
    if stats['in_boycott']:
        message += "⚠️ **БОЙКОТ**\n"
    if stats['is_sick']:
        message += "🤒 **БОЛЕН**\n"
    
    keyboard = [
        [
            InlineKeyboardButton("🍖 Покормить", callback_data='feed'),
            InlineKeyboardButton("🚶 Выгулять", callback_data='walk')
        ],
        [InlineKeyboardButton("🔄 Обновить", callback_data='status')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if query:
        await query.answer()
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')
    else:
        await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='Markdown')

async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /schedule"""
    query = update.callback_query
    
    message = "📅 **График кормления**\n\n"
    message += "⏰ **МСК**\n\n"
    message += "🍳 **09:00 - Завтрак**\n   + 🚶 Прогулка\n\n"
    message += "🍲 **14:00 - Обед**\n\n"
    message += "🍕 **19:00 - Ужин**\n   + 🚶 Прогулка\n   ⚠️ Опасности (<1%)\n\n"
    message += "💡 Можно кормить вне графика\n"
    message += "⚠️ Не больше 2 раз за прием!\n"
    message += "📅 Сброс в 00:00 МСК"
    
    keyboard = [[InlineKeyboardButton("◀️ Назад", callback_data='status')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    if query:
        await query.answer()
        await query.edit_message_text(message, reply_markup=reply_markup, parse_mode='Markdown')
    else:
        await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='Markdown')

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик кнопок"""
    query = update.callback_query
    
    if query.data == 'feed':
        await feed_command(update, context)
    elif query.data == 'walk':
        await walk_command(update, context)
    elif query.data == 'status':
        await status_command(update, context)
    elif query.data == 'schedule':
        await schedule_command(update, context)

def main():
    """Запуск бота"""
    TOKEN = os.getenv('BOT_TOKEN')
    
    if not TOKEN:
        logger.error("BOT_TOKEN не найден!")
        logger.info("Создайте .env: BOT_TOKEN=ваш_токен")
        return
    
    init_db()
    logger.info("БД инициализирована")
    
    application = Application.builder().token(TOKEN).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("feed", feed_command))
    application.add_handler(CommandHandler("walk", walk_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("schedule", schedule_command))
    application.add_handler(CallbackQueryHandler(button_callback))
    
    logger.info("Бот запущен!")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
