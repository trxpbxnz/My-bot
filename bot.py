import os
import asyncio
import tempfile
import shutil
import yt_dlp
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, ConversationHandler, filters
)

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
PORT = int(os.environ.get("PORT", 10000))
WEBHOOK_URL = os.environ.get("WEBHOOK_URL")

WAIT_SONG = 1
WAIT_RANDOM = 2

def main_menu():
    keyboard = [
        [InlineKeyboardButton("🎵 Найти песню", callback_data="find_song")],
        [InlineKeyboardButton("🎲 Случайный трек", callback_data="random_song")],
        [InlineKeyboardButton("❓ Помощь", callback_data="help")],
    ]
    return InlineKeyboardMarkup(keyboard)

def back_menu():
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data="back")]]
    return InlineKeyboardMarkup(keyboard)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я музыкальный бот 🎵\nВыбери действие:",
        reply_markup=main_menu()
    )

async def menu_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "help":
        await query.edit_message_text(
            "Нажми «🎵 Найти песню» и напиши название с исполнителем.\n"
            "Пример: Кино Группа крови\n\n"
            "Кнопка «🎲 Случайный трек» — попросит жанр или слово и найдёт случайное.",
            reply_markup=back_menu()
        )
        return ConversationHandler.END

    if query.data == "back":
        await query.edit_message_text("Выбери действие:", reply_markup=main_menu())
        return ConversationHandler.END

    if query.data == "find_song":
        await query.edit_message_text("Напиши название песни и исполнителя:", reply_markup=back_menu())
        return WAIT_SONG

    if query.data == "random_song":
        await query.edit_message_text("Напиши слово/жанр для случайного поиска (например: рок):", reply_markup=back_menu())
        return WAIT_RANDOM

    return ConversationHandler.END

async def send_song(update: Update, context: ContextTypes.DEFAULT_TYPE, query_text: str, status):
    tmp_dir = tempfile.mkdtemp()
    cookies_path = "/etc/secrets/cookies.txt"
    writable_cookies = os.path.join(tmp_dir, "cookies.txt")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(tmp_dir, "%(title)s.%(ext)s"),
        "quiet": True,
        "noplaylist": True,
        "default_search": "ytsearch1",
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }

    try:
        # Копируем куки в доступное для записи место
        if os.path.exists(cookies_path):
            shutil.copyfile(cookies_path, writable_cookies)
            ydl_opts["cookiefile"] = writable_cookies

        loop = asyncio.get_running_loop()

        def download():
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                return ydl.extract_info(f"ytsearch1:{query_text}", download=True)

        await loop.run_in_executor(None, download)

        files = [f for f in os.listdir(tmp_dir) if f.endswith(".mp3")]
        if not files:
            await status.edit_text("Не удалось скачать аудио 😢", reply_markup=back_menu())
            return

        filepath = os.path.join(tmp_dir, files[0])
        title = os.path.splitext(files[0])[0]

        await status.edit_text("Отправляю...")
        with open(filepath, "rb") as audio:
            await update.message.reply_audio(audio, title=title)

        await status.delete()
        await update.message.reply_text("Готово! Хочешь ещё?", reply_markup=main_menu())

    except Exception as e:
        await status.edit_text(f"Ошибка: {str(e)[:200]}", reply_markup=back_menu())

    finally:
        for f in os.listdir(tmp_dir):
            try:
                os.remove(os.path.join(tmp_dir, f))
            except Exception:
                pass
        try:
            os.rmdir(tmp_dir)
        except Exception:
            pass

async def receive_song_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query_text = update.message.text.strip()
    status = await update.message.reply_text(f"Ищу «{query_text}»...", reply_markup=back_menu())
    await send_song(update, context, query_text, status)
    return ConversationHandler.END

async def receive_random_query(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query_text = update.message.text.strip()
    status = await update.message.reply_text(f"Ищу случайный трек по «{query_text}»...", reply_markup=back_menu())
    await send_song(update, context, f"{query_text} random", status)
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Отменено.", reply_markup=main_menu())
    return ConversationHandler.END

def main():
    app = Application.builder().token(TOKEN).build()

    conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(menu_button, pattern="^find_song$"),
            CallbackQueryHandler(menu_button, pattern="^random_song$"),
        ],
        states={
            WAIT_SONG: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_song_name)],
            WAIT_RANDOM: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_random_query)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", start))
    app.add_handler(CallbackQueryHandler(menu_button, pattern="^(help|back)$"))
    app.add_handler(conv)

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path="",
        webhook_url=WEBHOOK_URL,
    )

if __name__ == "__main__":
    main()
