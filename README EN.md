# 🌴 WoW Matchmaking — Discord Bot (Python)

A fully-featured Discord trading bot for World of Warcraft (WoW) trading, with ticket systems, donation handling, rule gating, and full server management.

---

## 📋 Features

### User Features
- **`/menu`** — Main interactive menu with buttons and dropdowns.
- **`/account`** — View your profile (donation tier, trades, limits, language).
- **`/review`** — View your trade reviews and star ratings.
- **`/ping`** — Check if the bot is online.

### Trading System
- **Create Trade Ads** — Use `/menu` -> select WoW Forever US or EU -> fill in Realm, Faction, Amount, Rate, Method, and Details.
- **Tickets** — Click the green checkmark (✔) on any ad to open a private ticket channel.
- **Ticket Names** — Auto-formatted as `ticket-username-category-id`.
- **Disputes** — Open/close disputes in tickets. The bot pings the other party and posts a message in the channel.
- **Complete Trades** — Click `Mark Completed` to finish a trade and leave a review.

### Rules Gate (Verification)
- **`/setup_rules`** — Posts the full server rules with an `Agree to rules` button in `#rules`.
- **`/setup_start`** — Posts the main interactive menu panel in `#start`.
- **Auto-Verification** — New members receive `@Unverified` role. Clicking `Agree` removes `@Unverified` and gives `@Member`.

### Donations
- **`/setup_donate`** — Opens a popup to post custom donation text with a green `Donate` button in `#donate-and-subs`.
- **Donate Button** — Creates a private ticket for donation discussions.
- **Donation Logs** — When a donation ticket is created, the bot logs it in `#donation-logs`.

### Admin Commands (Setup)
- **`/setup_channels`** — Binds all channels by ID (so renaming won't break anything).
- **`/set_channel`** — Manually link or change any channel to a bot function.
- **`/setup_ideas`** — Posts the Ideas & Suggestions panel with `✅ Agree` / `❌ Disagree` buttons.
- **`/setup_memes`** — Posts the Memes channel info.
- **`/setup_scammer_reports`** — Posts the Scammer Reports instructions.
- **`/setup_dev_logs`** — Posts the Server Changelog info.
- **`/setup_trade_banned`** — Posts the Trade Bans instructions.

---

## 🚀 Installation Guide (Docker)

### Prerequisites
- **Docker Desktop** installed on your machine.
- **Discord Bot Token** (from Discord Developer Portal).

### Step 1: Clone the Repository
```bash
git clone https://github.com/abotofdc/dcbot.git
cd dcbot
```

### Step 2: Configure the Bot
1. Copy `dc_bot_container_example.json` to `dc_bot.json`.
2. Open `dc_bot.json` and fill in:
   - `"discord_bot_token": "YOUR_BOT_TOKEN"`
   - `"guild_id": YOUR_SERVER_ID`
   - `"admin_ids": [YOUR_DISCORD_ID]`

### Step 3: Build the Docker Image
```bash
docker build -t dcbot .
```

### Step 4: Run the Bot
```bash
docker run -d --name dcbot --restart always -p 8888:8888 -v /path/to/data:/data -v /path/to/config:/etc/dc_bot dcbot
```

### Step 5: Run Setup Commands in Discord
1. `/setup_channels` — Bind all channels.
2. `/setup_rules` — Post rules in `#rules`.
3. `/setup_start` — Post the menu in `#start`.
4. `/setup_ideas`, `/setup_memes`, etc. — Post all panel messages.

---

## 🛠️ Updating the Bot

To update the bot, run this command in Docker Terminal:

```powershell
cd D:\docker_mapped\dcbot; Remove-Item -Recurse -Force bot.zip, dcbot-main -ErrorAction SilentlyContinue; curl.exe -L https://ghproxy.net/https://github.com/abotofdc/dcbot/archive/refs/heads/main.zip -o bot.zip; tar -xf bot.zip; cd dcbot-main; (Get-Content Dockerfile) -replace '^FROM .*', 'FROM dcbot-x86_64:0.0.1' | Set-Content Dockerfile; docker build --no-cache -t dcbot:new .; docker rm -f dcbot; docker run -d --name dcbot --restart always -p 8888:8888 -v D:\docker_mapped\dcbot\data:/data -v D:\docker_mapped\dcbot\conf:/etc/dc_bot dcbot:new
```

---

## 📁 Project Structure

```
dcbot/
├── admin/          # Admin panel (web)
├── application/    # Sync tasks (scheduled jobs)
├── common/         # Shared types and formatters
├── domain/         # Business logic (listing, ticket, donation)
├── infrastructure/ # Discord API, database, i18n
├── presentation/   # Commands, controllers, UI panels
└── main.py         # Entry point
```

---

## 🧠 How It Works

1. **New User Joins** -> Bot gives `@Unverified`. User sees only `#rules` and `#donate-and-subs`.
2. **User Clicks Agree** -> Bot removes `@Unverified`, gives `@Member`. `#start` and all trading channels unlock.
3. **User Posts Ad** -> Uses `/menu` -> selects Realm/Faction -> fills out form -> ad is posted in `#currency-wtb` (or similar).
4. **Another User Accepts** -> Clicks ✔ on the ad -> Bot creates a private ticket `#ticket-username-category-id`.
5. **Trade Completed** -> Both click `Mark Completed` -> Bot archives the ticket, posts a review in `#reviews`, and logs the trade.

---

## 🤝 Support

For bug fixes, text updates, or new features — contact **ApplePlay2222** on FunPay or Discord Applemen.

---

## 📄 License

This project is proprietary and created for **WoW Matchmaking**. Redistribution is not allowed without permission.
