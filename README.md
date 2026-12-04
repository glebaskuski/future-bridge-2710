# Telegram AI Bot

Бот на python-telegram-bot (long polling) с ответами через OpenAI API. Запуск 24/7 на Railway как worker, без веб-сервера.

## Переменные окружения
- `TELEGRAM_BOT_TOKEN` — токен от @BotFather (обязательно)
- `OPENAI_API_KEY` — ключ OpenAI (обязательно)
- `OPENAI_MODEL`, `MAX_OUTPUT_TOKENS`, `MAX_HISTORY` — необязательно

## Локальный запуск
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN=...
export OPENAI_API_KEY=...
python bot.py
```

## Railway
New Project -> Deploy from GitHub repo -> Variables: добавить две переменные. Домен создавать не нужно.

Важно: OpenAI API платный по использованию. Задайте usage limit в настройках OpenAI.
