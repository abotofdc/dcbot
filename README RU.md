# 🌴 WoW Matchmaking — Discord-бот (Python)

Полнофункциональный Discord-бот для торговли в World of Warcraft (WoW) с системой тикетов, обработкой донатов, проверкой правил и полным управлением сервером.

---

## 📋 Функции

### Пользовательские функции
- **`/menu`** — Главное интерактивное меню с кнопками и выпадающими списками.
- **`/account`** — Просмотр профиля (уровень доната, сделки, лимиты, язык).
- **`/review`** — Просмотр отзывов и рейтинга.
- **`/ping`** — Проверка, работает ли бот.

### Торговая система
- **Создание объявлений** — Используйте `/menu` -> выберите WoW Forever US или EU -> заполните Realm, Faction, Amount, Rate, Method и Details.
- **Тикеты** — Нажмите зеленую галочку (✔) на объявлении, чтобы открыть приватный канал тикета.
- **Названия тикетов** — Автоматически формируются как `ticket-username-category-id`.
- **Диспуты** — Открытие/закрытие спора в тикете. Бот пингует вторую сторону и пишет сообщение в канал.
- **Завершение сделок** — Нажмите `Mark Completed`, чтобы завершить сделку и оставить отзыв.

### Проверка правил (Rules Gate)
- **`/setup_rules`** — Отправляет полные правила сервера с кнопкой `Agree to rules` в `#rules`.
- **`/setup_start`** — Отправляет главную панель с меню в `#start`.
- **Авто-верификация** — Новые участники получают роль `@Unverified`. Нажатие `Agree` снимает `@Unverified` и выдает `@Member`.

### Донаты
- **`/setup_donate`** — Открывает окно для ввода текста о донатах с зеленой кнопкой `Donate` в `#donate-and-subs`.
- **Кнопка Donate** — Создает приватный тикет для обсуждения доната.
- **Логи донатов** — При создании донат-тикета бот пишет лог в `#donation-logs`.

### Админ-команды (Настройка)
- **`/setup_channels`** — Привязывает все каналы по ID (переименование не сломает бота).
- **`/set_channel`** — Вручную привязать или изменить канал к функции бота.
- **`/setup_ideas`** — Отправляет панель идей с кнопками `✅ Agree` / `❌ Disagree`.
- **`/setup_memes`** — Отправляет информацию в канал мемов.
- **`/setup_scammer_reports`** — Отправляет инструкцию в канал жалоб на скамеров.
- **`/setup_dev_logs`** — Отправляет информацию в канал логов.
- **`/setup_trade_banned`** — Отправляет инструкцию в канал банов.

---

## 🚀 Установка (Docker)

### Требования
- **Docker Desktop** установлен на вашем ПК.
- **Токен Discord-бота** (из Discord Developer Portal).

### Шаг 1: Клонируйте репозиторий
```bash
git clone https://github.com/abotofdc/dcbot.git
cd dcbot
```

### Шаг 2: Настройте бота
1. Скопируйте `dc_bot_container_example.json` в `dc_bot.json`.
2. Откройте `dc_bot.json` и заполните:
   - `"discord_bot_token": "ВАШ_ТОКЕН"`
   - `"guild_id": ID_ВАШЕГО_СЕРВЕРА`
   - `"admin_ids": [ВАШ_DISCORD_ID]`

### Шаг 3: Соберите Docker-образ
```bash
docker build -t dcbot .
```

### Шаг 4: Запустите бота
```bash
docker run -d --name dcbot --restart always -p 8888:8888 -v /path/to/data:/data -v /path/to/config:/etc/dc_bot dcbot
```

### Шаг 5: Выполните команды настройки в Discord
1. `/setup_channels` — Привязать все каналы.
2. `/setup_rules` — Отправить правила в `#rules`.
3. `/setup_start` — Отправить меню в `#start`.
4. `/setup_ideas`, `/setup_memes` и т.д. — Отправить все панели.

---

## 🛠️ Обновление бота

Чтобы обновить бота, выполните эту команду в терминале Docker:

```powershell
cd D:\docker_mapped\dcbot; Remove-Item -Recurse -Force bot.zip, dcbot-main -ErrorAction SilentlyContinue; curl.exe -L https://ghproxy.net/https://github.com/abotofdc/dcbot/archive/refs/heads/main.zip -o bot.zip; tar -xf bot.zip; cd dcbot-main; (Get-Content Dockerfile) -replace '^FROM .*', 'FROM dcbot-x86_64:0.0.1' | Set-Content Dockerfile; docker build --no-cache -t dcbot:new .; docker rm -f dcbot; docker run -d --name dcbot --restart always -p 8888:8888 -v D:\docker_mapped\dcbot\data:/data -v D:\docker_mapped\dcbot\conf:/etc/dc_bot dcbot:new
```

---

## 📁 Структура проекта

```
dcbot/
├── admin/          # Админ-панель (веб)
├── application/    # Задачи синхронизации (по расписанию)
├── common/         # Общие типы и форматтеры
├── domain/         # Бизнес-логика (объявления, тикеты, донаты)
├── infrastructure/ # Discord API, база данных, локализация
├── presentation/   # Команды, контроллеры, панели UI
└── main.py         # Точка входа
```

---

## 🧠 Как это работает

1. **Новый пользователь заходит** -> Бот выдает `@Unverified`. Пользователь видит только `#rules` и `#donate-and-subs`.
2. **Пользователь нажимает Agree** -> Бот снимает `@Unverified`, выдает `@Member`. `#start` и все торговые каналы открываются.
3. **Пользователь создает объявление** -> Использует `/menu` -> выбирает Realm/Faction -> заполняет форму -> объявление появляется в `#currency-wtb` (или аналоге).
4. **Другой пользователь принимает** -> Нажимает ✔ на объявлении -> Бот создает приватный тикет `#ticket-username-category-id`.
5. **Сделка завершена** -> Оба нажимают `Mark Completed` -> Бот архивирует тикет, публикует отзыв в `#reviews` и логирует сделку.

---

## 🤝 Поддержка

По вопросам багов, обновления текстов или новых функций — обращайтесь к **ApplePlay2222** на FunPay или в Discord AppleMen.

---

## 📄 Лицензия

Проект является собственностью **WoW Matchmaking**. Распространение без разрешения запрещено.
