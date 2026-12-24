
import os
import asyncio
import tempfile
import logging
from pathlib import Path
from urllib.parse import quote_plus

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

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_URL = os.getenv("WEBHOOK_URL")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


# ================= ПОИСК =================

def search_tracks(query, source):
    prefixes = {
        "sc": "scsearch5:",
        "yt": "ytsearch5:",
    }

    options = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "socket_timeout": 60,
        "retries": 3,
    }

    if source not in prefixes:
        return []

    with yt_dlp.YoutubeDL(options) as ydl:
        result = ydl.extract_info(
            prefixes[source] + query,
            download=False,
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
        "retries": 3,
        "fragment_retries": 3,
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

        # SoundCloud: проверяем разрешение автора.
        if "soundcloud.com" in url:
            if info.get("downloadable") is not True:
                raise PermissionError(
                    "Автор запретил скачивание."
                )

        ydl.download([url])

    files = list(Path(directory).glob("track.mp3"))

    if not files:
        raise FileNotFoundError("MP3 не создан.")

    return str(files[0]), info


# ================= ПОИСК VK =================

def vk_search_url(query):
    return (
        "https://vk.com/audio?act=search&q="
        + quote_plus(query)
    )


# ================= START =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎧 Музыкальный бот\n\n"
        "Отправь название песни или исполнителя.\n\n"
        "Источники:\n"
        "1. SoundCloud\n"
        "2. YouTube\n"
        "3. VK"
    )


# ================= ПОИСК =================

async def handle_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if not text:
        return

    status = await update.message.reply_text(
        "🔎 Ищу на SoundCloud..."
    )

    results = []

    for source, label in [
        ("sc", "SoundCloud"),
        ("yt", "YouTube"),
    ]:
        try:
            if source == "yt":
                await status.edit_text(
                    "🔎 Дополнительно ищу на YouTube..."
                )

            tracks = await asyncio.to_thread(
                search_tracks,
                text,
                source,
            )

            for track in tracks[:5]:
                url = track.get("url")
                if not url:
                    video_id = track.get("id")
                    if source == "yt" and video_id:
                        url = (
                            "https://www.youtube.com/watch?v="
                            + video_id
                        )

                if not url:
                    continue

                results.append({
                    "title": track.get("title") or "Без названия",
                    "url": url,
                    "source": source,
                    "artist": track.get("uploader") or label,
                })

        except Exception:
            logger.exception("Ошибка поиска %s", label)

    context.user_data["tracks"] = {}

    keyboard = []

    for index, track in enumerate(results[:10]):
        context.user_data["tracks"][str(index)] = track

        source_name = (
            "SC" if track["source"] == "sc" else "YT"
        )

        keyboard.append([
            InlineKeyboardButton(
                f"{source_name} | {track['title']}"[:60],
                callback_data=f"track:{index}",
            )
        ])

    keyboard.append([
        InlineKeyboardButton(
            "🔍 Искать во VK",
            url=vk_search_url(text),
        )
    ])

    if not results:
        await status.edit_text(
            "Не нашёл результатов на SoundCloud и YouTube.\n"
            "Попробуй поиск во VK:",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    await status.edit_text(
        "🎵 Выбери найденный трек:\n\n"
        "SC — SoundCloud\n"
        "YT — YouTube\n"
        "VK — отдельный поиск",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


# ================= ВЫБОР =================

async def track_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    index = query.data.split(":", 1)[1]
    track = context.user_data.get("tracks", {}).get(index)

    if not track:
        await query.edit_message_text(
            "Список устарел. Выполни поиск ещё раз."
        )
        return

    await query.edit_message_text(
        f"⏳ Проверяю доступность:\n{track['title']}"
    )

    try:
        with tempfile.TemporaryDirectory() as directory:
            file_path, info = await asyncio.to_thread(
                download_track,
                track["url"],
                directory,
            )

            with open(file_path, "rb") as audio:
                await query.message.reply_audio(
                    audio=audio,
                    title=info.get("title", track["title"])[:64],
                    performer=info.get(
                        "uploader",
                        track["artist"],
                    )[:64],
                )

        await query.message.reply_text("✅ Готово!")

    except Exception:
        logger.exception("Ошибка скачивания")

        await query.message.reply_text(
            "⚠️ Не удалось получить аудио с этого источника.\n"
            "Попробуй другой результат."
        )


# ================= ЗАПУСК =================

def main():
    if not TOKEN:
        raise RuntimeError("Не задан TELEGRAM_BOT_TOKEN")

    if not WEBHOOK_URL:
        raise RuntimeError("Не задан WEBHOOK_URL")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(
        CallbackQueryHandler(
            track_button,
            pattern=r"^track:",
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_search,
        )
    )

    print("Бот запускается...", flush=True)

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path="telegram",
        webhook_url=f"{WEBHOOK_URL.rstrip('/')}/telegram",
    )


if __name__ == "__main__":
    main()

