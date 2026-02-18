# Emoji ID Parser Bot (aiogram)

Бот принимает `custom emoji` и `sticker`, возвращает их ID и ссылку на пак.

Также бот сохраняет в SQLite:
- `first_name`
- `user_id`
- `username`
- `pack_link`
- историю отправленных emoji/sticker

Есть админка в самом Telegram-боте (`/admin`), где можно посмотреть:
- список пользователей
- последние отправленные emoji со связкой пользователь + id + pack link

## Ограничения
- максимум `10` custom emoji в одном сообщении
- опционально обязательная подписка на канал через `REQUIRE_CHANNEL` + `REQUIRED_CHANNEL`

## Стек
- Python 3.12
- aiogram 3
- SQLite (aiosqlite)
- Docker / docker-compose

## Переменные окружения
- `BOT_TOKEN` — токен бота
- `ADMIN_IDS` — id админов через запятую
- `DB_PATH` — путь к SQLite БД
- `REQUIRE_CHANNEL` — `true/false`, включить обязательную подписку
- `REQUIRED_CHANNEL` — канал для проверки подписки, например `@try2hidevpn`

## Запуск локально

```bash
cp .env.example .env
# заполни BOT_TOKEN и ADMIN_IDS
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m bot.main
```

## Запуск через Docker Compose (прод)

```bash
cp .env.example .env
# заполни BOT_TOKEN и ADMIN_IDS
docker compose up -d --build
```

БД хранится в `./data/bot.db` (volume подключен в compose).

## Как пользоваться
- `/start` — краткая справка
- отправь custom emoji в тексте -> бот вернёт `custom_emoji_id` + ссылку `https://t.me/addemoji/...`
- отправь sticker -> бот вернёт `custom_emoji_id` (если есть) или `file_id`, и ссылку на пак
- `/admin` (только для `ADMIN_IDS`) — админ-панель

## Важно для проверки подписки
Если `REQUIRE_CHANNEL=true`, добавь бота в канал из `REQUIRED_CHANNEL`, иначе Telegram API не сможет корректно проверить подписку пользователей.

## Примечание
Обычные Unicode emoji (например 🙂) не имеют Telegram `id`, бот это сообщает отдельно.
