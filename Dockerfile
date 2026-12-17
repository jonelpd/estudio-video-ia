# Versión web: docker build -t estudio-video-ia . && docker run -p 8765:8765 -e APP_PASSWORD=... estudio-video-ia
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu fonts-liberation \
    fonts-noto-color-emoji espeak-ng && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV APP_MODE=web ESTUDIO_DATA=/data PORT=8765
VOLUME /data
EXPOSE 8765
CMD ["python", "app.py"]
