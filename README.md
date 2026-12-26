# Coco Discord 機器人：自動回覆 + 播歌

## 這個機器人會什麼

- 自動回覆：有人打招呼、問「你是誰」、問天氣（台北、桃園、花蓮、台中、台南、高雄、新竹、基隆、宜蘭、台東）都會自動回，規則在 `replies.json`，自己加關鍵字就行
- 播歌（語音頻道）：
  - `!join` 加入語音頻道
  - `!play <歌名或 YouTube 連結>` 搜尋並播放，例如 `!play 周杰倫 稻香`
  - `!queue` 看佇列、`!skip` 跳歌、`!pause` / `!resume` 暫停/繼續、`!stop` 停止並清空、`!leave` 離開

注意：這是新的機器人帳號，不是把 Coco 的個人帳號（ohooo4521）轉成機器人。名字可以再取 Coco，頭像也可以再用同一張。

## 第一步：在 Discord 建立機器人（約 5 分鐘）

1. 打開 https://discord.com/developers/applications ，登入你的 Discord 帳號
2. 點 New Application，名字填 Coco，點 Create
3. 左邊點 Bot，點 Reset Token，複製那組 Token（只會顯示一次，不要貼在聊天室、不要給別人）
4. 同一頁往下，Privileged Gateway Intents 打開這三個：Presence Intent、Server Members Intent、Message Content Intent，點 Save Changes
5. 左邊點 OAuth2 > URL Generator，Scopes 勾 `bot`，Bot Permissions 勾：Send Messages、Read Message History、Connect、Speak、Use Voice Activity、Embed Links
6. 把下面產生的連結複製到瀏覽器打開，選你要放機器人的伺服器，點授權（你必須是那個伺服器的管理員）

## 第二步：在電腦上執行

需要 Python 3.10 以上，和 FFmpeg（播歌用）。

```bash
cd discord-bot
pip install -r requirements.txt
cp .env.example .env
```

打開 `.env`，把 Token 貼在 `DISCORD_TOKEN=` 後面，不要加引號，存檔。

```bash
python bot.py
```

看到 `已上線：Coco#xxxx` 就成功了。之後電腦關機或關掉程式，機器人就會離線，要一直開著才會一直回。

想讓它 24 小時都在線，要把它放到一台一直開著的電腦或雲端主機（例如 Railway、Replit、自己的 VPS）上跑，這一步要另外架，告訴我你要用哪種我就幫你寫。

## RPG 打怪升級

- `!角色`：建立 / 查看你的角色（等級、血量、攻擊、經驗、金幣）
- `!打怪`：打一隻怪，贏了拿經驗和金幣，經驗滿了就升級（攻擊 +3、血量上限 +20、+20 金幣），輸了扣 10 金幣，血量回滿；每 15 秒才能打一次
- `!休息`：血量回滿
- `!排行榜`：這個伺服器前 5 名

怪有史萊姆、哥布林、野狼、骷髏兵、巨魔、巨龍，等級越高遇到的怪越強。資料存在 `rpg.json`，不要刪掉，刪了角色就沒了。

## 改成 AI 回覆

現在的 bot 只會照 `replies.json` 的關鍵字回，沒對到的問題就回通用那句。想讓它像聊天一樣自由回，要接一個 AI API：

**推薦用 Gemini（有免費額度）：**
1. 打開 https://aistudio.google.com ，登入 Google 帳號，點 Get API Key，建一把 key，複製起來
2. 打開 `discord-bot` 資料夾裡的 `.env`，在下面加這三行，存檔：
```
AI_API_KEY=貼上你的 Gemini API Key
AI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
AI_MODEL=gemini-3.5-flash-lite
```
3. 重開 bot（`Ctrl + C`，再 `python bot.py`）

之後私訊它或 `@Coco` 問問題，沒命中關鍵字的時候就會用 AI 回了。關鍵字、天氣、`!play` 還是優先照舊。

**也可以用 OpenAI（要儲值付費）：** key 去 https://platform.openai.com 拿，`.env` 改成 `AI_BASE_URL=https://api.openai.com/v1`、`AI_MODEL=gpt-4o-mini`。

注意：API Key 跟 Token 一樣是密碼，不要貼在聊天室、不要給別人。

## 改自動回覆

打開 `replies.json`，在 `keywords` 裡加一行，例如：

```json
"聖誕快樂": "聖誕快樂！"
```

存檔後重跑 `python bot.py` 就生效。

## 指令總覽

| 指令 | 作用 |
| --- | --- |
| `!join` | 加入語音頻道 |
| `!play 歌名` | 播放 / 加入佇列 |
| `!queue` | 看佇列 |
| `!skip` | 跳歌 |
| `!pause` / `!resume` | 暫停 / 繼續 |
| `!stop` | 停止並清空佇列 |
| `!leave` | 離開語音頻道 |

## 24 小時在線（Railway）
1. 把這個資料夾推到 GitHub，絕對不要上傳 .env（已在 .gitignore）。
2. 到 Railway 開 New Project → Deploy from GitHub，選這個 repo。
3. 在 Variables 加 DISCORD_TOKEN（還有 AI_API_KEY、AI_BASE_URL、AI_MODEL，選填）。
4. Deploy 後看 Logs 出現「已上線：Coco#8553」就成功了。
注意：rpg.json 存在本機檔案，Railway 重新部署會重設角色資料，要長期保存需加 Volume 或改用資料庫。播歌需要 FFmpeg 和 Node，Dockerfile 已裝好，但 YouTube 播歌在雲端主機上仍可能不穩。
