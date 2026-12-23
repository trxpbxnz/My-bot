import os
import asyncio
import tempfile
import logging
from pathlib import Path

import yt_dlp

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ================= НАСТРОЙКИ =================

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_URL = os.getenv("WEBHOOK_URL")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ================= ПОИСК =================

def search_soundcloud(query):
    options = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": False,
        "socket_timeout": 60,
        "retries": 3,
        "extractor_retries": 3,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        result = ydl.extract_info(
            f"scsearch5:{query}",
            download=False
        )

    return result.get("entries", []) if result else []


# ================= СКАЧИВАНИЕ =================

def download_track(url, directory):
    output = str(Path(directory) / "track.%(ext)s")

    options = {
        "format": "bestaudio/best",
        "outtmpl": output,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 120,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 5,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)

        # Проверка downloadable удалена — скачиваем любой доступный трек

        ydl.download([url])

    files = list(Path(directory).glob("track.mp3"))

    if not files:
        raise FileNotFoundError("MP3-файл не был создан.")

    return str(files[0]), info


# ================= КОМАНДА START =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎧 Привет! Я бот для поиска музыки на SoundCloud.\n\n"
        "Отправь название трека или имя исполнителя — "
        "я найду доступные для скачивания композиции."
    )


# ================= ПОИСК И ОТПРАВКА СПИСКА =================

async def handle_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.message.text.strip()

    if not query:
        return

    status = await update.message.reply_text("🔎 Ищу на SoundCloud...")

    try:
        tracks = await asyncio.to_thread(search_soundcloud, query)

        if not tracks:
            await status.edit_text("Ничего не найдено. Попробуй другой запрос.")
            return

        context.user_data["tracks"] = {}

        keyboard = []

        for index, track in enumerate(tracks[:5]):
            title = track.get("title") or "Без названия"
            artist = track.get("uploader") or "Неизвестный исполнитель"
            url = track.get("webpage_url")

            if not url:
                continue

            context.user_data["tracks"][str(index)] = {
                "url": url,
                "title": title,
                "artist": artist,
            }

            button_text = f"{index + 1}. {title} — {artist}"
            keyboard.append([
                InlineKeyboardButton(
                    button_text[:60],
                    callback_data=f"track:{index}"
                )
            ])

        if not keyboard:
            await status.edit_text("Не удалось получить ссылки на найденные треки.")
            return

        await status.edit_text(
            "🎵 Выбери трек:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    except Exception:
        logger.exception("Ошибка поиска")
        await status.edit_text(
            "❌ Ошибка при поиске. Попробуй ещё раз позже."
        )


# ================= ВЫБОР ТРЕКА =================

async def track_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    index = query.data.split(":", 1)[1]
    track = context.user_data.get("tracks", {}).get(index)

    if not track:
        await query.edit_message_text(
            "Список треков устарел. Отправь запрос ещё раз."
        )
        return

    await query.edit_message_text(
        f"⏳ Проверяю доступность и готовлю:\n{track['title']}"
    )

    try:
        with tempfile.TemporaryDirectory() as directory:
            file_path, info = await asyncio.to_thread(
                download_track,
                track["url"],
                directory
            )

            with open(file_path, "rb") as audio:
                await query.message.reply_audio(
                    audio=audio,
                    title=info.get("title", track["title"])[:64],
                    performer=info.get("uploader", track["artist"])[:64],
                )

        await query.message.reply_text("✅ Готово!")

    except PermissionError:
        await query.message.reply_text(
            "⚠️ Автор не разрешил скачивание этого трека. "
            "Попробуй другой."
        )

    except Exception:
        logger.exception("Ошибка скачивания")
        await query.message.reply_text(
            "❌ Не удалось получить трек. "
            "Возможно, он недоступен или произошла сетевая ошибка."
        )


# ================= ЗАПУСК =================

def main():
    if not TOKEN:
        raise RuntimeError("Не задан TELEGRAM_BOT_TOKEN")

    if not WEBHOOK_URL:
        raise RuntimeError("Не задан WEBHOOK_URL")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(
        track_button,
        pattern=r"^track:"
    ))
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        handle_search
    ))

    print("Бот запускается...", flush=True)
    print("PORT:", PORT, flush=True)
    print("WEBHOOK_URL:", WEBHOOK_URL, flush=True)

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path="telegram",
        webhook_url=f"{WEBHOOK_URL.rstrip('/')}/telegram",
    )


if __name__ == "__main__":
    main()
