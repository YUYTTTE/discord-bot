FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg nodejs && rm -rf /var/lib/apt/lists/* && ([ -e /usr/bin/node ] || ln -sf /usr/bin/nodejs /usr/bin/node) && node --version
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot.py replies.json .env.example ./
CMD ["python", "bot.py"]
