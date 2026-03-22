import logging
import sqlite3
import asyncio
from datetime import datetime, time
from typing import Tuple, Optional
import zoneinfo

from telegram import Bot, Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes
from telegram.constants import ParseMode
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

# ==================== КОНФИГУРАЦИЯ ====================
TOKEN = "8753929728:AAEdlfMq9E_60O68YdwREgfraao9BsLJPrI"
YOUR_USER_ID = 7137923679  # Ваш Telegram ID для получения отчетов
TIMEZONE = zoneinfo.ZoneInfo("Europe/Moscow")  # Московское время

# Настройка логирования
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)


# ==================== РАБОТА С БАЗОЙ ДАННЫХ ====================
class ChatDatabase:
    """Класс для работы с SQLite базой данных чатов"""
    
    def __init__(self, db_path="chats.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._create_table()
    
    def _create_table(self):
        """Создание таблицы для хранения чатов"""
        cursor = self.conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chats (
                chat_id INTEGER PRIMARY KEY,
                chat_title TEXT,
                chat_username TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.commit()
    
    def add_chat(self, chat_id: int, chat_title: str = None, chat_username: str = None):
        """Добавление чата в базу"""
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO chats (chat_id, chat_title, chat_username) VALUES (?, ?, ?)",
                (chat_id, chat_title, chat_username)
            )
            self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"Ошибка добавления чата {chat_id}: {e}")
            return False
    
    def remove_chat(self, chat_id: int):
        """Удаление чата из базы"""
        try:
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM chats WHERE chat_id = ?", (chat_id,))
            self.conn.commit()
            return True
        except Exception as e:
            logger.error(f"Ошибка удаления чата {chat_id}: {e}")
            return False
    
    def get_all_chats(self):
        """Получение всех чатов"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT chat_id, chat_title, chat_username, added_at FROM chats")
        return cursor.fetchall()
    
    def chat_exists(self, chat_id: int) -> bool:
        """Проверка, есть ли чат в базе"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT 1 FROM chats WHERE chat_id = ?", (chat_id,))
        return cursor.fetchone() is not None
    
    def get_chat_info(self, chat_id: int):
        """Получение информации о чате"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT chat_id, chat_title, chat_username, added_at FROM chats WHERE chat_id = ?", (chat_id,))
        return cursor.fetchone()
    
    def close(self):
        """Закрытие соединения с БД"""
        self.conn.close()


# ==================== ФУНКЦИИ ДЛЯ ОТПРАВКИ ОТЧЕТОВ ====================
async def send_report_to_admin(bot: Bot, db: ChatDatabase, event_type: str, chat_id: int = None, chat_title: str = None):
    """
    Отправляет отчет администратору о подключенных чатах
    event_type: 'add', 'remove', 'daily', 'startup'
    """
    chats = db.get_all_chats()
    
    if event_type == "add" and chat_id:
        # Отчет о добавлении нового чата
        message = (
            f"🔵 <b>Новый чат подключен!</b>\n\n"
            f"📊 <b>Всего чатов:</b> {len(chats)}\n"
            f"🆔 <b>ID чата:</b> <code>{chat_id}</code>\n"
            f"📝 <b>Название:</b> {chat_title or 'Неизвестно'}\n"
            f"🔗 <b>Ссылка:</b> {get_chat_link(chat_id, chat_title)}"
        )
        await bot.send_message(chat_id=YOUR_USER_ID, text=message, parse_mode=ParseMode.HTML)
    
    elif event_type == "remove" and chat_id:
        # Отчет об удалении чата
        message = (
            f"🔴 <b>Чат отключен!</b>\n\n"
            f"📊 <b>Осталось чатов:</b> {len(chats)}\n"
            f"🆔 <b>ID чата:</b> <code>{chat_id}</code>\n"
            f"📝 <b>Название:</b> {chat_title or 'Неизвестно'}"
        )
        await bot.send_message(chat_id=YOUR_USER_ID, text=message, parse_mode=ParseMode.HTML)
    
    elif event_type == "daily" or event_type == "startup":
        # Ежедневный отчет или отчет при запуске
        if not chats:
            message = "📭 <b>Нет подключенных чатов</b>\n\nДобавьте бота в чаты, чтобы начать получать уведомления."
        else:
            message = f"📊 <b>Статистика подключенных чатов</b>\n\n"
            message += f"📈 <b>Всего чатов:</b> {len(chats)}\n\n"
            message += "<b>Список чатов:</b>\n"
            
            for chat_id, chat_title, chat_username, added_at in chats:
                chat_link = get_chat_link(chat_id, chat_title or chat_username)
                added_date = added_at.split()[0] if added_at else "неизвестно"
                message += f"• {chat_link}\n"
                message += f"  🆔 <code>{chat_id}</code> | 📅 {added_date}\n"
        
        if event_type == "startup":
            message = "🚀 <b>Бот запущен!</b>\n\n" + message
        
        await bot.send_message(chat_id=YOUR_USER_ID, text=message, parse_mode=ParseMode.HTML)


# ==================== ФУНКЦИИ ДЛЯ РАБОТЫ С ЧАТАМИ ====================
def get_chat_link(chat_id: int, chat_title: str = None) -> str:
    """
    Создает кликабельную ссылку на чат.
    """
    if not chat_title:
        chat_title = "чат"
    
    # Если есть username (публичная группа/канал)
    if chat_title.startswith("@"):
        return f'<a href="https://t.me/{chat_title[1:]}">{chat_title}</a>'
    
    # Для приватных супергрупп используем ссылку по ID
    chat_id_positive = abs(chat_id)
    return f'<a href="https://t.me/c/{chat_id_positive}">{chat_title}</a>'


def get_time_period() -> Tuple[str, Tuple[time, time], str, str]:
    """
    Определяет текущий период дня
    Возвращает: (название, (начало, конец), эмодзи, сообщение)
    """
    now = datetime.now(TIMEZONE).time()
    
    # Утро: 06:00 - 12:00
    if time(6, 0) <= now < time(12, 0):
        return "утро", (time(6, 0), time(12, 0)), "🌄", (
            "Желаем приятно провести этот прекрасный день!"
        )
    # День: 12:00 - 16:00
    elif time(12, 0) <= now < time(16, 0):
        return "день", (time(12, 0), time(16, 0)), "☀️", (
            "Желаем приятно провести этот прекрасный день!"
        )
    # Вечер: 16:00 - 00:00
    elif time(16, 0) <= now:
        return "вечер", (time(16, 0), time(0, 0)), "🌇", (
            "Желаем приятно провести этот вечер!"
        )
    # Ночь: 00:00 - 06:00
    else:
        return "ночь", (time(0, 0), time(6, 0)), "🌃", (
            "Желаем приятных снов в эту незабываемую ночь!"
        )


def format_time_range(start: time, end: time) -> str:
    """Форматирует временной интервал"""
    start_str = start.strftime("%H:%M")
    # Для полуночи показываем 00:00
    if end == time(0, 0):
        end_str = "00:00"
    else:
        end_str = end.strftime("%H:%M")
    return f"<b>{start_str} - {end_str}</b>"


async def send_periodic_message(bot: Bot, db: ChatDatabase):
    """
    Отправляет сообщение о текущем времени суток во все чаты
    """
    period, time_range, emoji, greeting = get_time_period()
    start_time, end_time = time_range
    time_range_formatted = format_time_range(start_time, end_time)
    
    # Получаем список всех чатов
    chats = db.get_all_chats()
    
    if not chats:
        logger.info("Нет чатов для рассылки")
        return
    
    logger.info(f"Отправка сообщения о {period} в {len(chats)} чатов")
    
    for chat_id, chat_title, chat_username, _ in chats:
        try:
            # Получаем актуальное название чата, если его нет в БД
            if not chat_title and not chat_username:
                try:
                    chat = await bot.get_chat(chat_id)
                    chat_title = chat.title or chat.username or f"чат {chat_id}"
                    chat_username = chat.username
                    db.add_chat(chat_id, chat_title, chat_username)
                except Exception as e:
                    logger.warning(f"Не удалось получить название чата {chat_id}: {e}")
                    chat_title = f"чат {chat_id}"
            
            # Создаем кликабельную ссылку на бота
            bot_link = '<a href="https://t.me/SmartCloudsBot">☁ Cloud Bot</a>'
            # Создаем кликабельную ссылку на чат
            chat_link = get_chat_link(chat_id, chat_title or chat_username)
            
            # Формируем сообщение
            message = (
                f"{bot_link} сообщает:\n\n"
                f"{emoji} В чате {chat_link} наступил {period}!\n"
                f"{time_range_formatted}\n\n"
                f"{greeting}"
            )
            
            await bot.send_message(
                chat_id=chat_id,
                text=message,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=False
            )
            logger.info(f"Сообщение отправлено в чат {chat_id}")
            await asyncio.sleep(0.1)  # Небольшая задержка между отправками
            
        except Exception as e:
            logger.error(f"Ошибка отправки в чат {chat_id}: {e}")
            # Если бот удален из чата, удаляем его из базы
            if "bot was blocked" in str(e) or "chat not found" in str(e) or "Forbidden" in str(e):
                chat_info = db.get_chat_info(chat_id)
                chat_title = chat_info[1] if chat_info else None
                db.remove_chat(chat_id)
                # Отправляем отчет об удалении
                await send_report_to_admin(bot, db, "remove", chat_id, chat_title)
                logger.info(f"Чат {chat_id} удален из базы")


# ==================== ОБРАБОТЧИКИ СООБЩЕНИЙ ====================
async def handle_private_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка личных сообщений боту"""
    user_id = update.effective_user.id
    
    # Если это админ, отправляем статистику
    if user_id == YOUR_USER_ID:
        db = context.bot_data["db"]
        await send_report_to_admin(context.bot, db, "daily")
    else:
        await update.message.reply_text(
            "☁ Cloud Bot работает только в чатах.\n\n"
            "Добавьте меня в группу, и я буду автоматически сообщать о наступлении:\n"
            "🌄 Утра (06:00-12:00)\n"
            "☀️ Дня (12:00-16:00)\n"
            "🌇 Вечера (16:00-00:00)\n"
            "🌃 Ночи (00:00-06:00)",
            parse_mode=ParseMode.HTML
        )


async def handle_group_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработка сообщений в группах.
    Бот не отвечает на сообщения, только молча добавляет чат в базу при необходимости.
    """
    chat = update.effective_chat
    db = context.bot_data["db"]
    
    # Если чат еще не в базе, добавляем его
    if not db.chat_exists(chat.id):
        chat_title = chat.title
        chat_username = chat.username
        db.add_chat(chat.id, chat_title, chat_username)
        logger.info(f"Чат {chat.id} ({chat_title}) добавлен в базу после получения сообщения")
        
        # Отправляем отчет админу
        await send_report_to_admin(context.bot, db, "add", chat.id, chat_title or chat_username)
    
    # Бот НЕ отвечает на сообщения в группе
    # Просто игнорируем


async def handle_new_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик добавления бота в новый чат"""
    for member in update.message.new_chat_members:
        if member.id == context.bot.id:
            # Бота добавили в чат
            chat = update.effective_chat
            chat_title = chat.title
            chat_username = chat.username
            db = context.bot_data["db"]
            db.add_chat(chat.id, chat_title, chat_username)
            
            logger.info(f"Бот добавлен в чат: {chat_title} (ID: {chat.id})")
            
            # Отправляем отчет админу
            await send_report_to_admin(context.bot, db, "add", chat.id, chat_title or chat_username)
            
            # Отправляем приветственное сообщение (только один раз при добавлении)
            await update.message.reply_text(
                f"☁ Cloud Bot активирован!\n\n"
                f"Я буду автоматически сообщать о наступлении:\n"
                f"🌄 Утра (06:00-12:00)\n"
                f"☀️ Дня (12:00-16:00)\n"
                f"🌇 Вечера (16:00-00:00)\n"
                f"🌃 Ночи (00:00-06:00)",
                parse_mode=ParseMode.HTML
            )
            break


async def handle_left_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик удаления бота из чата"""
    if update.message.left_chat_member and update.message.left_chat_member.id == context.bot.id:
        chat_id = update.effective_chat.id
        db = context.bot_data["db"]
        
        # Получаем информацию о чате перед удалением
        chat_info = db.get_chat_info(chat_id)
        chat_title = chat_info[1] if chat_info else None
        
        db.remove_chat(chat_id)
        
        # Отправляем отчет админу
        await send_report_to_admin(context.bot, db, "remove", chat_id, chat_title)
        
        logger.info(f"Бот удален из чата {chat_id}, удаляем из базы")


# ==================== ЗАПУСК БОТА ====================
async def startup_report(application: Application):
    """Отправка отчета при запуске бота"""
    await asyncio.sleep(2)  # Ждем, пока бот полностью инициализируется
    db = application.bot_data["db"]
    await send_report_to_admin(application.bot, db, "startup")


async def setup_scheduler(application: Application):
    """Настройка планировщика после запуска"""
    db = application.bot_data["db"]
    
    # Создаем планировщик
    scheduler = AsyncIOScheduler(timezone=TIMEZONE)
    
    # Добавляем задачи
    scheduler.add_job(
        send_periodic_message,
        CronTrigger(hour=16, minute=0, timezone=TIMEZONE),
        args=[application.bot, db]
    )
    scheduler.add_job(
        send_periodic_message,
        CronTrigger(hour=0, minute=0, timezone=TIMEZONE),
        args=[application.bot, db]
    )
    scheduler.add_job(
        send_periodic_message,
        CronTrigger(hour=6, minute=0, timezone=TIMEZONE),
        args=[application.bot, db]
    )
    scheduler.add_job(
        send_periodic_message,
        CronTrigger(hour=12, minute=0, timezone=TIMEZONE),
        args=[application.bot, db]
    )
    scheduler.add_job(
        send_report_to_admin,
        CronTrigger(hour=20, minute=0, timezone=TIMEZONE),
        args=[application.bot, db, "daily"]
    )
    
    # Запускаем планировщик
    scheduler.start()
    
    # Сохраняем в bot_data для доступа при остановке
    application.bot_data["scheduler"] = scheduler
    
    logger.info("Планировщик запущен")


def main():
    """Запуск бота"""
    # Инициализация базы данных
    db = ChatDatabase("chats.db")
    
    # Создание приложения
    application = Application.builder().token(TOKEN).build()
    
    # Сохраняем базу данных в bot_data
    application.bot_data["db"] = db
    
    # Обработчики сообщений
    application.add_handler(MessageHandler(
        filters.TEXT & filters.ChatType.PRIVATE, 
        handle_private_message
    ))
    application.add_handler(MessageHandler(
        filters.TEXT & filters.ChatType.GROUPS, 
        handle_group_message
    ))
    application.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS, 
        handle_new_chat_member
    ))
    application.add_handler(MessageHandler(
        filters.StatusUpdate.LEFT_CHAT_MEMBER, 
        handle_left_chat_member
    ))
    
    # Запускаем планировщик после старта бота
    application.job_queue.run_once(setup_scheduler, 1)
    
    # Отправляем отчет при запуске
    application.job_queue.run_once(startup_report, 3)
    
    # Запускаем бота
    logger.info("☁ Cloud Bot запущен и готов к работе!")
    logger.info("Бот будет отправлять сообщения о времени суток в чаты")
    logger.info(f"Отчеты будут отправляться администратору: {YOUR_USER_ID}")
    
    application.run_polling()
    
    # При завершении закрываем базу данных
    if "scheduler" in application.bot_data:
        application.bot_data["scheduler"].shutdown()
    db.close()


if __name__ == "__main__":
    main()