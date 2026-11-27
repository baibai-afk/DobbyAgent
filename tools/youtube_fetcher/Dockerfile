# Headless YouTube fetcher — no browser, no GUI libs.
# ffmpeg is a hard runtime dependency: yt-dlp needs it to merge MP4 streams.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    YTF_HOST=0.0.0.0 \
    YTF_PORT=8080 \
    YTF_DOWNLOAD_DIR=/data/downloads

# Debian slim ships the essentials build; ffprobe comes with it.
# nodejs is a runtime dependency too: yt-dlp needs a JS engine to solve
# YouTube's n-sig challenge, otherwise the API returns no format URLs.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates nodejs \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY youtube_fetcher ./youtube_fetcher
RUN pip install --no-cache-dir .

# Run unprivileged; /data is the volume downstream jobs read from.
RUN useradd --uid 10001 --create-home app \
 && mkdir -p /data/downloads \
 && chown -R app:app /data
USER 10001
VOLUME ["/data"]

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "youtube_fetcher.api:app", "--host", "0.0.0.0", "--port", "8080"]
