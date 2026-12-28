"""
機顏 Discord 機器人：自動回覆 + 播歌 + AI 聊天（選填）+ RPG 打怪升級
- 指令前綴：!
- 自動回覆：見 replies.json，可自己加關鍵字
- AI 回覆：私訊或 @機顏 時，沒有命中關鍵字就用 AI 回，需在 .env 填 AI_API_KEY
- 播歌：!play <歌名或 YouTube 連結>，需機器人在語音頻道
- RPG：!角色、!打怪、!休息、!排行榜，資料存在 rpg.json；在伺服器聊天也能拿經驗（15 秒一次，+1~3 經驗）
- Token 請放在 .env 的 DISCORD_TOKEN，絕對不要寫死在程式裡、也不要傳給別人
"""
import asyncio
from types import SimpleNamespace
from datetime import datetime, timezone, timedelta
import math
import json
import os
import random
import re
import time
from pathlib import Path

import aiohttp
import discord
import yt_dlp
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
# AI 回覆（選填）：沒有填就不會用 AI，只用 replies.json 的關鍵字回覆
# OpenAI：去 platform.openai.com 拿 key，AI_MODEL=gpt-4o-mini（要儲值付費）
# Gemini（免費額度）：去 aistudio.google.com 拿 key，
#   AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
#   AI_MODEL=gemini-3.5-flash-lite
AI_API_KEY = os.getenv("AI_API_KEY") or os.getenv("OPENAI_API_KEY")
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
AI_MODEL = os.getenv("AI_MODEL", "gemini-3.5-flash-lite")
BASE = Path(__file__).parent
# 角色／抽獎資料存放位置：Railway 掛 Volume 時設 DATA_DIR=/data，
# 沒設就跟以前一樣放在程式旁邊。Volume 裡的檔案重新部署也不會被清掉。
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE)))
DATA_DIR.mkdir(parents=True, exist_ok=True)

with open(BASE / "replies.json", encoding="utf-8") as f:
    REPLIES = json.load(f)

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.voice_states = True

bot = commands.Bot(command_prefix=commands.when_mentioned_or("!"), intents=intents)

# 每個伺服器一條播放佇列
queues: dict[int, list[dict]] = {}
now_playing: dict[int, dict] = {}

CITIES = ["台北", "桃園", "花蓮", "台中", "台南", "高雄", "新竹", "基隆", "宜蘭", "台東"]


async def ai_reply(user_text: str) -> str | None:
    """用 OpenAI 相容的 API 回覆；沒有設定 AI_API_KEY 就回 None。"""
    if not AI_API_KEY:
        return None
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{AI_BASE_URL}/chat/completions",
                headers={"Authorization": f"Bearer {AI_API_KEY}"},
                json={
                    "model": AI_MODEL,
                    "messages": [
                        {
                            "role": "system",
                            "content": "你是 機顏，一個 Discord 機器人，銀色長髮、貓耳、藍眼睛。用繁體中文回覆，可愛、親切、簡短，1 到 3 句話就好。不知道的事就說不知道，不要亂編別人的私事或性向，也不要編不存在的事實。",
                        },
                        {"role": "user", "content": user_text},
                    ],
                    "temperature": 0.8,
                    "max_tokens": 300,
                },
                timeout=30,
            ) as r:
                if r.status != 200:
                    body = await r.text()
                    print(f"AI 失敗：{r.status} {body[:500]}")
                    return None
                data = await r.json()
        reply = data["choices"][0]["message"]["content"].strip()
        return reply[:1900] if reply else None
    except Exception as e:
        print(f"AI 失敗：{e}")
        return None


async def fetch_weather(city: str) -> str | None:
    """用 wttr.in 查天氣，不用申請 API key。"""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://wttr.in/{city}?format=j1&lang=zh-tw", timeout=10) as r:
                if r.status != 200:
                    return None
                data = await r.json()
        cur = data["current_condition"][0]
        area = data["nearest_area"][0]["areaName"][0]["value"]
        return (
            f"{area}現在 {cur['temp_C']} 度，{cur['lang_zh-tw'][0]['value']}，"
            f"體感 {cur['FeelsLikeC']} 度，濕度 {cur['humidity']}%，"
            f"今天最高 {data['weather'][0]['maxtempC']} 度、最低 {data['weather'][0]['mintempC']} 度"
        )
    except Exception:
        return None


@bot.event
async def on_ready():
    print(f"已上線：{bot.user}（{bot.user.id}）")
    try:
        await bot.tree.sync()
        print("斜線指令已同步")
    except Exception as e:
        print(f"斜線指令同步失敗：{e}")


@bot.tree.command(name="頭貼", description="顯示頭貼")
@app_commands.describe(使用者="想看誰的頭貼，沒填就看自己的")
async def avatar_command(interaction: discord.Interaction, 使用者: discord.Member | None = None):
    user = 使用者 or interaction.user
    embed = discord.Embed(title=f"{user.display_name} 的頭貼", color=0xFFB6C1)
    embed.set_image(url=user.display_avatar.url)
    await interaction.response.send_message(embed=embed)


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    text = message.content.strip()

    # 指令優先：! 開頭、或是 @機顏 後面接 ! 指令時，直接跑指令，不要先回自動回覆
    # 只去掉開頭 @機顏 的那一個提及，內容裡要 @ 別人要留著，不然 !說話 @人會失效
    clean = re.sub(r"^<@!?\d+>\s*", "", text, count=1).strip()
    # 聊天加經驗：不是指令的訊息才算，15 秒最多一次，升級了會在頻道說一聲
    if not clean.startswith("!"):
        level_up = grant_chat_xp(message)
        if level_up:
            await message.channel.send(level_up)
    if clean.startswith("!"):
        # 把 @ 拿掉後再跑指令，這樣 @機顏 !play 也能用
        message.content = clean
        await bot.process_commands(message)
        return

    # 天氣問句優先處理：例如「台北天氣如何」「花蓮天氣」
    if "天氣" in text:
        city = next((c for c in CITIES if c in text), "台北")
        weather = await fetch_weather(city)
        if weather:
            await message.channel.send(weather + "喔")
        else:
            await message.channel.send("抱歉，我現在查不到天氣，晚點再問我一次喔")
        return

    # replies.json 的關鍵字自動回覆
    for keyword, reply in REPLIES.get("keywords", {}).items():
        if keyword in text:
            await message.channel.send(reply)
            break
    else:
        # 沒有命中關鍵字時，若是私訊或被 @，先用 AI 回（有設 AI_API_KEY 才用），
        # 沒有 AI 就回一句通用回覆
        if isinstance(message.channel, discord.DMChannel) or bot.user in message.mentions:
            reply = await ai_reply(clean or text)
            await message.channel.send(reply or REPLIES.get("fallback", "嗨，我在喔，你想聊什麼呢？"))

    # 指令已經在上面處理過了，這裡不用再跑一次，不然 @機顏 玩 這種話會被誤當成指令


# ---------- 播歌 ----------

# YouTube cookies（可選）：Railway 被 YouTube 當機器人擋時才需要
# 做法：把瀏覽器匯出的 cookies.txt 轉成 base64，填到 Railway Variables 的 YOUTUBE_COOKIES_B64
import base64 as _b64
_COOKIES_B64 = os.environ.get("YOUTUBE_COOKIES_B64", "").strip()
if _COOKIES_B64:
    try:
        with open("/tmp/cookies.txt", "wb") as _f:
            _f.write(_b64.b64decode(_COOKIES_B64))
        print("已載入 YouTube cookies")
    except Exception as _e:
        print(f"YouTube cookies 載入失敗：{_e}")

YTDL_OPTS = {
    "format": "bestaudio/best",
    "quiet": True,
    "noplaylist": True,
    "default_search": "ytsearch",
    "extract_flat": False,
    # yt-dlp 解 YouTube JS 驗證需要 JS runtime，deno 和 node 都試
    "js_runtimes": {"deno": {}, "node": {}},
    # YouTube 現在要解 JS 驗證才拿得到音訊，沒開這個會卡在「正在找」
    "remote_components": ["ejs:github"],
}
if os.path.exists("/tmp/cookies.txt"):
    YTDL_OPTS["cookiefile"] = "/tmp/cookies.txt"
FFMPEG_OPTS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}


def _try_search(opts: dict, query: str) -> dict | None:
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(query, download=False)
    if "entries" in info:
        entries = [e for e in info["entries"] if e]
        # 搜尋結果一個一個試，第一個拿不到音訊就換下一個
        for entry in entries[:5]:
            url = entry.get("url")
            if url:
                return {"title": entry.get("title", query), "url": url, "webpage": entry.get("webpage_url", ""), "id": entry.get("id", "")}
        return None
    url = info.get("url")
    if not url:
        return None
    return {"title": info.get("title", query), "url": url, "webpage": info.get("webpage_url", ""), "id": info.get("id", "")}


def download_track(track: dict) -> str | None:
    """先把音訊下載成本機檔案再播：串流網址在 Railway 上常常播出靜音，下載成本機檔最穩"""
    import glob
    vid = (track.get("id") or "song").replace("/", "_")
    outdir = "/tmp/music"
    os.makedirs(outdir, exist_ok=True)
    existing = glob.glob(f"{outdir}/{vid}.*")
    if existing:
        return existing[0]
    opts = dict(YTDL_OPTS)
    opts["format"] = "bestaudio/best"
    opts["outtmpl"] = f"{outdir}/{vid}.%(ext)s"
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([track.get("webpage") or track["url"]])
    except Exception as e:
        print(f"下載失敗：{track.get('title')} {e}")
        return None
    files = glob.glob(f"{outdir}/{vid}.*")
    if not files:
        print(f"下載失敗：{track.get('title')} 找不到檔案")
        return None
    print(f"下載完成：{track.get('title')} -> {files[0]}")
    return files[0]


def search_track(query: str) -> dict | None:
    # Railway 的 IP 常被 YouTube 當機器人擋，一種 player_client 被擋就換下一種
    attempts = [
        dict(YTDL_OPTS),
        {**YTDL_OPTS, "extractor_args": {"youtube": {"player_client": ["web", "tv"]}}},
        {**YTDL_OPTS, "extractor_args": {"youtube": {"player_client": ["tv"]}}},
    ]
    last_err = None
    for opts in attempts:
        try:
            result = _try_search(opts, query)
            if result:
                return result
            print(f"找歌失敗：{query} 這種方式沒有音訊網址")
        except Exception as e:
            last_err = e
            print(f"找歌失敗：{query} {e}")
    if last_err:
        print(f"找歌全部失敗：{query} {last_err}")
    return None


async def play_next(ctx: commands.Context):
    guild_id = ctx.guild.id if ctx.guild else 0
    queue = queues.get(guild_id, [])
    if not queue:
        now_playing.pop(guild_id, None)
        return
    track = queue.pop(0)
    now_playing[guild_id] = track
    voice = ctx.voice_client
    if not voice:
        return

    def _after(e):
        if e:
            print(f"播放出錯：{e}")
        asyncio.run_coroutine_threadsafe(play_next(ctx), bot.loop)

    # 先下載成本機檔案再播，串流直接播在 Railway 上會沒聲音
    filepath = await asyncio.to_thread(download_track, track)
    src = filepath or track["url"]
    if filepath:
        print(f"用本機檔案播放：{filepath}")
    else:
        print("下載失敗，改用串流網址播放")
    # 本機檔案不能用 -reconnect（那是給網路串流的，ffmpeg 會報 Option not found 直接開不了檔案）
    # 下載的 webm 本身就是 opus，改用 FFmpegOpusAudio 直接傳 opus 封包，
    # 跳過 PCM 再轉 Opus 那一步（Railway 上那步可能在出靜音）
    try:
        if filepath:
            source = await discord.FFmpegOpusAudio.from_probe(filepath, method="fallback")
            print(f"用 Opus 直傳播放：{filepath}")
        else:
            source = discord.FFmpegPCMAudio(src, **FFMPEG_OPTS)
        voice.play(source, after=_after)
        print(f"開始播放：{track['title']}，語音連線中：{voice.is_connected()}，正在播：{voice.is_playing()}")
    except Exception as e:
        print(f"播放失敗：{track['title']} {e}")
        await ctx.send(f"播放失敗：{track['title']}，換一首試試")
        return
    await ctx.send(f"正在播放：{track['title']}")


@bot.command(name="join")
async def join(ctx: commands.Context):
    """!join：機器人加入你所在的語音頻道"""
    if not ctx.author.voice:
        await ctx.send("你先進一個語音頻道，我再過去喔")
        return
    await ctx.author.voice.channel.connect()
    await ctx.send("我來了！")


@bot.command(name="play")
async def play(ctx: commands.Context, *, query: str):
    """!play <歌名或連結>：加入佇列並播放"""
    if not ctx.guild:
        await ctx.send("播歌要在伺服器的語音頻道用喔")
        return
    if not ctx.voice_client:
        if not ctx.author.voice:
            await ctx.send("你先進一個語音頻道，我再過去播歌喔")
            return
        await ctx.author.voice.channel.connect()
    await ctx.send(f"正在找：{query}")
    track = await asyncio.to_thread(search_track, query)
    if not track:
        await ctx.send("找不到這首歌，換個關鍵字試試")
        return
    queues.setdefault(ctx.guild.id, []).append(track)
    if ctx.voice_client.is_playing() or ctx.voice_client.is_paused():
        await ctx.send(f"已加入佇列：{track['title']}")
    else:
        await play_next(ctx)


@bot.command(name="skip")
async def skip(ctx: commands.Context):
    """!skip：跳過目前這首"""
    if ctx.voice_client and ctx.voice_client.is_playing():
        ctx.voice_client.stop()
        await ctx.send("跳過囉")
    else:
        await ctx.send("現在沒有在播歌")


@bot.command(name="queue")
async def show_queue(ctx: commands.Context):
    """!queue：看目前的播放佇列"""
    if not ctx.guild:
        return
    q = queues.get(ctx.guild.id, [])
    current = now_playing.get(ctx.guild.id)
    lines = []
    if current:
        lines.append(f"正在播：{current['title']}")
    for i, t in enumerate(q, 1):
        lines.append(f"{i}. {t['title']}")
    await ctx.send("\n".join(lines) if lines else "佇列是空的")


@bot.command(name="pause")
async def pause(ctx: commands.Context):
    if ctx.voice_client and ctx.voice_client.is_playing():
        ctx.voice_client.pause()
        await ctx.send("暫停了")


@bot.command(name="resume")
async def resume(ctx: commands.Context):
    if ctx.voice_client and ctx.voice_client.is_paused():
        ctx.voice_client.resume()
        await ctx.send("繼續播")


@bot.command(name="stop")
async def stop(ctx: commands.Context):
    """!stop：停止並清空佇列"""
    if not ctx.guild:
        return
    queues[ctx.guild.id] = []
    if ctx.voice_client:
        ctx.voice_client.stop()
    await ctx.send("停了，佇列也清掉了")


@bot.command(name="leave")
async def leave(ctx: commands.Context):
    """!leave：機器人離開語音頻道"""
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
        await ctx.send("掰掰～")


# ---------- RPG 打怪升級 ----------

RPG_FILE = DATA_DIR / "rpg.json"
MONSTERS = [
    {"name": "史萊姆", "hp": 20, "atk": 3, "xp": 20, "gold": 10},
    {"name": "哥布林", "hp": 35, "atk": 5, "xp": 35, "gold": 20},
    {"name": "野狼", "hp": 50, "atk": 7, "xp": 50, "gold": 30},
    {"name": "骷髏兵", "hp": 80, "atk": 10, "xp": 80, "gold": 50},
    {"name": "巨魔", "hp": 120, "atk": 14, "xp": 120, "gold": 80},
    {"name": "巨龍", "hp": 200, "atk": 20, "xp": 200, "gold": 150},
]


def load_rpg() -> dict:
    try:
        with open(RPG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_rpg(data: dict) -> None:
    with open(RPG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def rpg_key(guild_id, user_id) -> str:
    return f"{guild_id or 0}:{user_id}"


def get_player(user_id, display_name, guild_id, data: dict) -> dict:
    key = rpg_key(guild_id, user_id)
    player = data.get(key)
    if not player:
        player = {
            "name": display_name,
            "level": 1, "xp": 0, "gold": 0,
            "hp": 100, "max_hp": 100, "atk": 10,
            "kills": 0, "deaths": 0, "last_fight": 0,
        }
        data[key] = player
    player["name"] = display_name
    return player


def grant_chat_xp(message: discord.Message) -> str | None:
    """在伺服器裡聊天拿經驗：每 15 秒最多一次，+1~3 經驗，升級跟打怪一樣加攻擊、血量、金幣"""
    if not message.guild:
        return None
    data = load_rpg()
    player = get_player(message.author.id, message.author.display_name, message.guild.id, data)
    now = time.time()
    if now - player.get("last_chat_xp", 0) < 15:
        return None
    player["last_chat_xp"] = now
    player["xp"] += random.randint(1, 3)
    leveled = False
    while player["xp"] >= xp_needed(player["level"]):
        player["xp"] -= xp_needed(player["level"])
        player["level"] += 1
        player["max_hp"] += 20
        player["atk"] += 3
        player["hp"] = player["max_hp"]
        player["gold"] += 20
        leveled = True
    save_rpg(data)
    if leveled:
        return f"🆙 {player['name']} 聊天升級了！現在 Lv.{player['level']}，攻擊 {player['atk']}、血量上限 {player['max_hp']}，+20 金幣"
    return None


def do_fight(player: dict) -> str:
    """Run one fight, mutate player, return the result text."""
    now = time.time()
    if now - player.get("last_fight", 0) < 15:
        return f"打太快了，再等 {int(15 - (now - player['last_fight']))} 秒喔"
    player["last_fight"] = now
    if player["hp"] <= 0:
        player["hp"] = player["max_hp"]
    pool = MONSTERS[: min(2 + player["level"] // 2, len(MONSTERS))]
    monster = dict(random.choice(pool))
    monster_hp = monster["hp"]
    logs = [f"⚔️ {player['name']} 遇到了 {monster['name']}！（血量 {monster_hp}，攻擊 {monster['atk']}）"]
    while player["hp"] > 0 and monster_hp > 0:
        dmg = max(1, player["atk"] + random.randint(0, 5))
        monster_hp -= dmg
        logs.append(f"你打了 {monster['name']} {dmg} 點傷害，牠剩 {max(0, monster_hp)} 血")
        if monster_hp <= 0:
            break
        mdmg = max(1, monster["atk"] + random.randint(0, 3))
        player["hp"] -= mdmg
        logs.append(f"{monster['name']} 打了你 {mdmg} 點傷害，你剩 {max(0, player['hp'])} 血")
    if monster_hp <= 0:
        player["kills"] += 1
        player["xp"] += monster["xp"]
        player["gold"] += monster["gold"]
        logs.append(f"🎉 打贏了！+{monster['xp']} 經驗、+{monster['gold']} 金幣")
        while player["xp"] >= xp_needed(player["level"]):
            player["xp"] -= xp_needed(player["level"])
            player["level"] += 1
            player["max_hp"] += 20
            player["atk"] += 3
            player["hp"] = player["max_hp"]
            player["gold"] += 20
            logs.append(f"🆙 升級了！現在 Lv.{player['level']}，攻擊 {player['atk']}、血量上限 {player['max_hp']}，+20 金幣")
    else:
        player["deaths"] += 1
        lost = min(10, player["gold"])
        player["gold"] -= lost
        player["hp"] = player["max_hp"]
        logs.append(f"💀 你被 {monster['name']} 打倒了……扣 {lost} 金幣，休息後血量回滿了")
    return "\n".join(logs[-12:]) + "\n" + fmt_player(player)


def rank_text(guild_id) -> str:
    data = load_rpg()
    gid = str(guild_id) if guild_id else "0"
    players = [p for k, p in data.items() if k.startswith(gid + ":")]
    if not players:
        return "還沒有人玩過，打 `/角色` 建立角色，再打 `/打怪` 開始吧！"
    players.sort(key=lambda p: (p["level"], p["xp"]), reverse=True)
    lines = ["🏆 排行榜"]
    for i, p in enumerate(players[:5], 1):
        lines.append(f"{i}. {p['name']}　Lv.{p['level']}　{p['xp']} 經驗　{p['gold']} 金幣　打敗 {p['kills']} 隻")
    return "\n".join(lines)


def xp_needed(level: int) -> int:
    return 100 * level


def fmt_player(p: dict) -> str:
    return (
        f"🎮 {p['name']}（Lv.{p['level']}）\n"
        f"❤️ 血量：{p['hp']}/{p['max_hp']}　⚔️ 攻擊：{p['atk']}\n"
        f"✨ 經驗：{p['xp']}/{xp_needed(p['level'])}　💰 金幣：{p['gold']}\n"
        f"⚔️ 打敗：{p['kills']} 隻　💀 陣亡：{p['deaths']} 次"
    )


@bot.command(name="角色", aliases=["char", "profile"])
async def rpg_profile(ctx: commands.Context):
    """!角色：查看或建立你的角色"""
    data = load_rpg()
    player = get_player(ctx.author.id, ctx.author.display_name, ctx.guild.id if ctx.guild else 0, data)
    save_rpg(data)
    await ctx.send(fmt_player(player))


@bot.command(name="打怪", aliases=["fight", "hunt"])
async def rpg_fight(ctx: commands.Context):
    """!打怪：打一隻怪，贏了拿經驗和金幣，輸了會扣金幣"""
    data = load_rpg()
    player = get_player(ctx.author.id, ctx.author.display_name, ctx.guild.id if ctx.guild else 0, data)
    result = do_fight(player)
    save_rpg(data)
    await ctx.send(result)


@bot.command(name="休息", aliases=["rest", "heal"])
async def rpg_rest(ctx: commands.Context):
    """!休息：血量回滿"""
    data = load_rpg()
    player = get_player(ctx.author.id, ctx.author.display_name, ctx.guild.id if ctx.guild else 0, data)
    player["hp"] = player["max_hp"]
    save_rpg(data)
    await ctx.send(f"😴 {player['name']} 休息好了，血量回滿了！（{player['hp']}/{player['max_hp']}）")


@bot.command(name="排行榜", aliases=["rank", "top"])
async def rpg_rank(ctx: commands.Context):
    """!排行榜：這個伺服器前 5 名"""
    await ctx.send(rank_text(ctx.guild.id if ctx.guild else 0))


# ---------- RPG 斜線指令：/角色、/打怪、/休息、/排行榜（跟 ! 指令共用同一份 rpg.json） ----------

@bot.tree.command(name="角色", description="查看或建立你的角色")
async def slash_profile(interaction: discord.Interaction):
    data = load_rpg()
    player = get_player(interaction.user.id, interaction.user.display_name, interaction.guild.id if interaction.guild else 0, data)
    save_rpg(data)
    await interaction.response.send_message(fmt_player(player))


@bot.tree.command(name="打怪", description="打一隻怪，贏了拿經驗和金幣")
async def slash_fight(interaction: discord.Interaction):
    data = load_rpg()
    player = get_player(interaction.user.id, interaction.user.display_name, interaction.guild.id if interaction.guild else 0, data)
    result = do_fight(player)
    save_rpg(data)
    await interaction.response.send_message(result)


@bot.tree.command(name="休息", description="血量回滿")
async def slash_rest(interaction: discord.Interaction):
    data = load_rpg()
    player = get_player(interaction.user.id, interaction.user.display_name, interaction.guild.id if interaction.guild else 0, data)
    player["hp"] = player["max_hp"]
    save_rpg(data)
    await interaction.response.send_message(f"😴 {player['name']} 休息好了，血量回滿了！（{player['hp']}/{player['max_hp']}）")


@bot.tree.command(name="排行榜", description="這個伺服器前 5 名")
async def slash_rank(interaction: discord.Interaction):
    await interaction.response.send_message(rank_text(interaction.guild.id if interaction.guild else 0))


def synthesis_text(amount: int, rate_pct: float, target: int) -> str:
    """Calculate synthesis odds: 5 base petals per try, rate_pct% success each try."""
    if amount < 5:
        return f"你只有 {amount} 個花瓣，合成一次要 5 個，還差 {5 - amount} 個喔"
    rate = rate_pct / 100
    tries = amount // 5
    leftover = amount % 5
    expected = tries * rate
    prob_one = 1 - (1 - rate) ** tries
    # P(at least `target` successes) via binomial
    prob_target = 0.0
    for k in range(target, tries + 1):
        prob_target += math.comb(tries, k) * (rate ** k) * ((1 - rate) ** (tries - k))
    need_for_target = math.ceil(target * 5 / rate) if rate > 0 else 0
    lines = [
        f"🌸 合成計算：{amount} 個花瓣，成功率 {rate_pct:g}%",
        f"可以合成 {tries} 次（用掉 {tries * 5} 個，剩 {leftover} 個）",
        f"大概可以合出 {expected:.2f} 個（期望值）",
        f"至少合出 1 個的機率：{prob_one * 100:.2f}%",
        f"至少合出 {target} 個的機率：{prob_target * 100:.2f}%",
        f"想穩穩拿到 {target} 個，大概需要 {need_for_target} 個花瓣",
    ]
    return "\n".join(lines)


@bot.command(name="合成", aliases=["synth", "craft"])
async def synth_prefix(ctx: commands.Context, amount: int = 0, rate: float = 2.0, target: int = 1):
    """!合成 <花瓣數量> [成功率%] [目標數量]"""
    if amount <= 0:
        await ctx.send("用法：`!合成 <花瓣數量> [成功率%] [目標數量]`，例如：`!合成 215 2` 或 `!合成 215 2 3`")
        return
    await ctx.send(synthesis_text(amount, rate, target))


@bot.tree.command(name="合成", description="算算合成大概可以合出幾個")
@app_commands.describe(數量="你現在有多少個花瓣", 成功率="每次合成的成功率 %，預設 2", 目標="想合出幾個，預設 1")
async def slash_synth(interaction: discord.Interaction, 數量: int, 成功率: float = 2.0, 目標: int = 1):
    await interaction.response.send_message(synthesis_text(數量, 成功率, 目標))


FORTUNE_FILE = DATA_DIR / "fortune.json"


def today_str() -> str:
    # 用台北時間的日期，每天 00:00 重置
    return (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d")


def load_fortune() -> dict:
    try:
        with open(FORTUNE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_fortune(data: dict) -> None:
    with open(FORTUNE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def draw_fortune_for(user_id, guild_id):
    """每天只能抽一次，回傳 (文字, 是否為今天第一次抽)"""
    data = load_fortune()
    key = f"{guild_id or 0}:{user_id}"
    today = today_str()
    entry = data.get(key)
    if entry and entry.get("date") == today:
        return f"你今天已經抽過了喔，明天再來吧喵～\n今天的運勢是：\n{entry['result']}", False
    result = draw_fortune()
    data[key] = {"date": today, "result": result}
    save_fortune(data)
    return result, True


FORTUNES = [
    ("🎉 大吉", "今天運氣爆棚！想做的事都去試試吧，抽卡、打怪、合成都會順順的喵～"),
    ("✨ 中吉", "運氣不錯喔，今天適合出門打怪、挑戰一下平常不敢做的事"),
    ("🌸 小吉", "小小的好運在等你，今天會有開心的小事發生"),
    ("🍀 吉", "平穩順利的一天，照著平常的節奏走就好"),
    ("🌙 末吉", "運氣普普通通，慢慢來也沒關係，好事在後頭"),
    ("🌧️ 凶", "今天要小心一點喔，重要的事先緩緩，休息一下再出發"),
    ("💥 大凶", "嗚…今天運氣不太好，別灰心，明天會更好的，喵陪你"),
]


def draw_fortune() -> str:
    # 完全隨機：7 種運勢機率一樣，沒有固定權重
    pick = random.choice(FORTUNES)
    return f"{pick[0]}！\n{pick[1]}"


@bot.command(name="抽獎", aliases=["fortune", "omikuji"])
async def fortune_prefix(ctx: commands.Context):
    """!抽獎：抽一個今日運勢，每天一次"""
    result, _ = draw_fortune_for(ctx.author.id, ctx.guild.id if ctx.guild else 0)
    await ctx.send(f"{ctx.author.display_name} 的今日運勢：\n{result}")


@bot.tree.command(name="抽獎", description="抽一個今日運勢，大吉還是大凶？")
async def slash_fortune(interaction: discord.Interaction):
    result, _ = draw_fortune_for(interaction.user.id, interaction.guild.id if interaction.guild else 0)
    await interaction.response.send_message(f"{interaction.user.display_name} 的今日運勢：\n{result}")


@bot.command(name="說話", aliases=["say", "speak"])
async def say_prefix(ctx: commands.Context, *, text: str = ""):
    """!說話 <內容>：讓機顏替你說出這句話"""
    if not text.strip():
        await ctx.send("用法：`!說話 <內容>`，例如：`!說話 大家早安！`")
        return
    try:
        await ctx.message.delete()
    except Exception:
        pass
    await ctx.send(text[:1900])


@bot.tree.command(name="說話", description="讓機顏替你說話")
@app_commands.describe(內容="想讓機顏說的話", 提及="想 @ 的人，選了會在開頭 @ 他")
async def slash_say(interaction: discord.Interaction, 內容: str, 提及: discord.Member | None = None):
    text = f"{提及.mention} {內容}" if 提及 else 內容
    await interaction.response.send_message(text[:1900])


@bot.tree.command(name="play", description="播歌：輸入歌名或 YouTube 影片網址")
@app_commands.describe(歌曲="歌名或 YouTube 影片網址")
async def slash_play(interaction: discord.Interaction, 歌曲: str):
    if not interaction.guild:
        await interaction.response.send_message("播歌要在伺服器的語音頻道用喔")
        return
    if not interaction.user.voice:
        await interaction.response.send_message("你先進一個語音頻道，我再過去播歌喔")
        return
    await interaction.response.defer()
    voice = interaction.guild.voice_client
    if not voice:
        voice = await interaction.user.voice.channel.connect()
    await interaction.followup.send(f"正在找：{歌曲}")
    track = await asyncio.to_thread(search_track, 歌曲)
    if not track:
        await interaction.followup.send("找不到這首歌，換個歌名或 YouTube 連結試試")
        return
    queues.setdefault(interaction.guild.id, []).append(track)
    if voice.is_playing() or voice.is_paused():
        await interaction.followup.send(f"已加入佇列：{track['title']}")
    else:
        # 重用原本 !play 的播放邏輯，用一個簡單的物件代替 ctx
        fake_ctx = SimpleNamespace(
            guild=interaction.guild,
            voice_client=voice,
            send=interaction.followup.send,
        )
        await play_next(fake_ctx)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("找不到 DISCORD_TOKEN，請先在 .env 填好 Token 再執行")
    bot.run(TOKEN)
