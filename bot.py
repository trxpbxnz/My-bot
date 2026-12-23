print("TOKEN:", bool(TOKEN), flush=True)
print("WEBHOOK_URL:", WEBHOOK_URL, flush=True)
print("PORT:", PORT, flush=True)def download_track(url, directory):
    options = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(
            directory, "%(title)s.%(ext)s"
        ),
        "quiet": True,
        "no_warnings": False,
        "noplaylist": True,

        # Увеличиваем время ожидания
        "socket_timeout": 120,

        # Повторные попытки
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 5,

        # Пауза между запросами
        "retry_sleep_functions": {
            "http": lambda n: min(5 * n, 30),
            "fragment": lambda n: min(5 * n, 30),
            "extractor": lambda n: min(5 * n, 30),
        },

        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "192",
        }],
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])
