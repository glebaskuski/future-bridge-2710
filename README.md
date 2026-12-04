# Telegram AI Bot (Gemini)

Бот на python-telegram-bot (long polling) с ответами через Google Gemini API (библиотека `google-genai`).
Запуск 24/7 на Railway как worker, без веб-сервера.

## Переменные окружения
| Переменная | Обязательно | Описание |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | да | токен от @BotFather |
| `GEMINI_API_KEY` | да | ключ из Google AI Studio |
| `GEMINI_MODEL` | нет | модель, по умолчанию `gemini-3.5-flash-lite` |
| `MAX_OUTPUT_TOKENS` | нет | лимит ответа, по умолчанию 1024 (включает «мысли» модели) |
| `MAX_HISTORY` | нет | сообщений в памяти диалога, по умолчанию 10 |

## Как получить ключ Gemini
1. Открой https://aistudio.google.com и войди в Google-аккаунт.
2. Раздел **API keys** -> **Create API key**.
3. Не привязывай платёжный аккаунт (Cloud Billing): без него проект остаётся на бесплатном тарифе.

## Бесплатный тариф: что важно знать
- По официальной странице цен Google (ai.google.dev/gemini-api/docs/pricing) `gemini-3.5-flash-lite` на бесплатном тарифе имеет токены без оплаты. Список бесплатных моделей меняется, перед запуском сверяйся со страницей.
- Есть лимиты: запросов в минуту, токенов в минуту и запросов в день. Они считаются на проект и зависят от модели. Актуальные числа для твоего проекта смотри в Google AI Studio (раздел Rate limits). Дневной лимит обновляется в полночь по тихоокеанскому времени.
- При превышении лимита бот ответит понятным сообщением, никакого автоматического перехода на платный тариф нет.
- На бесплатном тарифе Google может использовать содержимое запросов и ответов для улучшения своих продуктов. Не отправляй боту личные и секретные данные.
- Доступность зависит от региона: запросы идут с сервера Railway, а не с твоего телефона. Список регионов: https://ai.google.dev/gemini-api/docs/available-regions
- Это не безлимитный сервис, нагрузка с большим числом пользователей быстро упрётся в лимиты.

## Локальный запуск
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN=...
export GEMINI_API_KEY=...
python bot.py
```

## Railway
New Project -> Deploy from GitHub repo -> Variables: добавить `TELEGRAM_BOT_TOKEN` и `GEMINI_API_KEY`
(при желании `GEMINI_MODEL`). Домен создавать не нужно. Команда запуска: `python bot.py` (Procfile и railway.json).
