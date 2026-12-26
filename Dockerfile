FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg nodejs curl unzip && rm -rf /var/lib/apt/lists/* && ([ -e /usr/bin/node ] || ln -sf /usr/bin/nodejs /usr/bin/node) && node --version && curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh && deno --version
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot.py replies.json .env.example ./
CMD ["python", "bot.py"]
