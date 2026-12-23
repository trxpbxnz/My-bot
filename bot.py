
import os
import asyncio
import tempfile
import glob

import yt_dlp

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
PORT = int(os.getenv("PORT", 10000))
WEBHOOK_URL = os.getenv("WEBHOOK_URL")

MAX_FILE_SIZE = 49 * 1024 * 1024
MAX_RESULTS = 5


def main_menu():
    keyboard = [
        [InlineKeyboardButton("🔎 Найти трек", callback_data="search")],
        [InlineKeyboardButton("❓ Помощь", callback_data="help")]
    ]
    return InlineKeyboardMarkup(keyboard)


def search_results_keyboard(results):
    keyboard = []

    for i, track in enumerate(results):
        title = track.get("title", "Без названия")
        artist = track.get("uploader", "Неизвестный артист")

        text = f"🎵 {artist} — {title}"

        keyboard.append([
            InlineKeyboardButton(
                text[:60],
                callback_data=f"track_{i}"
            )
        ])

    keyboard.append([
        InlineKeyboardButton("🔙 В меню", callback_data="menu")
    ])

    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎧 SoundCloud Music Bot\n\n"
        "Ищи музыку по исполнителю или названию.\n"
        "Также можешь отправить прямую ссылку на трек.",
        reply_markup=main_menu()
    )


async def menu_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "help":
        await query.edit_message_text(
            "Отправь название песни или исполнителя.\n\n"
            "Например: Fakemink\n"
            "Или отправь ссылку SoundCloud.",
            reply_markup=main_menu()
        )

    elif query.data == "menu":
        await query.edit_message_text(
            "🎧 Главное меню",
            reply_markup=main_menu()
        )

    elif query.data == "search":
        await query.edit_message_text(
            "🔎 Напиши название трека или исполнителя."
        )


def search_soundcloud(query_text):
    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "noplaylist": True,
        "socket_timeout": 20,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(
            f"scsearch{MAX_RESULTS}:{query_text}",
            download=False
        )

    return info.get("entries", [])


def download_track(url, directory):
    options = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(directory, "%(title)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }]
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)

        # Не загружаем треки, если автор не разрешил скачивание
        if info.get("downloadable") is not True:
            raise PermissionError(
                "Автор не разрешил скачивание этого трека."
            )

        ydl.download([url])


async def search_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query_text = update.message.text.strip()

    if len(query_text) < 2:
        await update.message.reply_text("Напиши более точный запрос.")
        return

    if len(query_text) > 200:
        await update.message.reply_text("Слишком длинный запрос.")
        return

    status = await update.message.reply_text(
        f"🔎 Ищу: {query_text}..."
    )

    try:
        loop = asyncio.get_running_loop()

        results = await loop.run_in_executor(
            None,
            search_soundcloud,
            query_text
        )

        results = [
            track for track in results
            if track and track.get("webpage_url")
        ]

        if not results:
            await status.edit_text("Ничего не найдено.")
            return

        context.user_data["sc_results"] = results

        await status.edit_text(
            f"🎵 Найдено треков: {len(results)}\n\n"
            "Выбери нужный:",
            reply_markup=search_results_keyboard(results)
        )

    except Exception as e:
        await status.edit_text(
            f"Ошибка поиска: {str(e)[:250]}"
        )


async def track_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query
    await query.answer()

    try:
        index = int(query.data.split("_")[1])
        results = context.user_data.get("sc_results", [])

        if index >= len(results):
            await query.edit_message_text("Результат устарел. Сделай новый поиск.")
            return

        track = results[index]
        url = track["webpage_url"]

        title = track.get("title", "Без названия")
        artist = track.get("uploader", "Неизвестный артист")
        thumbnail = track.get("thumbnail")

        if track.get("duration") and track["duration"] > 3600:
            await query.edit_message_text(
                "Трек слишком длинный для этой версии бота."
            )
            return

        status = await query.edit_message_text(
            f"⏳ Проверяю доступность:\n{artist} — {title}"
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            loop = asyncio.get_running_loop()

            try:
                await loop.run_in_executor(
                    None,
                    download_track,
                    url,
                    tmp_dir
                )

            except PermissionError as e:
                await status.edit_text(
                    f"⛔ {e}\n\n"
                    "Попробуй другой трек.",
                    reply_markup=main_menu()
                )
                return

            files = glob.glob(os.path.join(tmp_dir, "*.mp3"))

            if not files:
                await status.edit_text("Не удалось получить MP3.")
                return

            filepath = files[0]

            if os.path.getsize(filepath) > MAX_FILE_SIZE:
                await status.edit_text(
                    "Файл превышает лимит Telegram (49 МБ)."
                )
                return

            await status.edit_text("📤 Отправляю аудио...")

            with open(filepath, "rb") as audio:
                await query.message.reply_audio(
                    audio=audio,
                    title=title[:64],
                    performer=artist[:64],
                    caption=f"🎧 {artist} — {title}"
                )

        await status.delete()

    except Exception as e:
        await query.message.reply_text(
            f"Не удалось обработать трек:\n{str(e)[:250]}",
            reply_markup=main_menu()
        )


async def direct_link_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    text = update.message.text.strip()

    if "soundcloud.com/" not in text:
        await search_handler(update, context)
        return

    status = await update.message.reply_text(
        "⏳ Проверяю ссылку SoundCloud..."
    )

    try:
        loop = asyncio.get_running_loop()

        with tempfile.TemporaryDirectory() as tmp_dir:
            await loop.run_in_executor(
                None,
                download_track,
                text,
                tmp_dir
            )

            files = glob.glob(os.path.join(tmp_dir, "*.mp3"))

            if not files:
                await status.edit_text("MP3 не найден.")
                return

            filepath = files[0]

            if os.path.getsize(filepath) > MAX_FILE_SIZE:
                await status.edit_text("Файл слишком большой.")
                return

            with open(filepath, "rb") as audio:
                await update.message.reply_audio(audio=audio)

        await status.delete()

    except PermissionError as e:
        await status.edit_text(f"⛔ {e}")

    except Exception as e:
        await status.edit_text(
            f"Ошибка: {str(e)[:250]}"
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан TELEGRAM_BOT_TOKEN")

    if not WEBHOOK_URL:
        raise RuntimeError("Не задан WEBHOOK_URL")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("menu", start))

    app.add_handler(
        CallbackQueryHandler(
            menu_button,
            pattern="^(help|menu|search)$"
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            track_button,
            pattern=r"^track_\d+$"
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            direct_link_handler
        )
    )

    print("SoundCloud Bot started!")

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path="",
        webhook_url=WEBHOOK_URL
    )


if __name__ == "__main__":
    main()
