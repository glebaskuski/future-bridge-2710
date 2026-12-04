import logging
import os
import sys

from openai import AsyncOpenAI, OpenAIError
from openai import APIConnectionError, APITimeoutError, RateLimitError
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# --- Логирование -----------------------------------------------------------
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
    stream=sys.stdout,
)
# httpx пишет в лог полные URL запросов, а в них есть токен бота
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("bot")

# --- Настройки -------------------------------------------------------------
# Модель и лимиты можно менять без правки кода (необязательные переменные)
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "500"))
MAX_HISTORY = int(os.environ.get("MAX_HISTORY", "10"))  # сообщений в памяти
MAX_INPUT_CHARS = 2000
TELEGRAM_LIMIT = 4096

SYSTEM_PROMPT = (
    "Ты дружелюбный и полезный ассистент в Telegram. "
    "Отвечай кратко и по делу, на языке пользователя."
)


def require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        logger.critical("Не задана переменная окружения %s", name)
        sys.exit(1)
    return value


TELEGRAM_BOT_TOKEN = require_env("TELEGRAM_BOT_TOKEN")
OPENAI_API_KEY = require_env("OPENAI_API_KEY")

openai_client = AsyncOpenAI(api_key=OPENAI_API_KEY, timeout=60, max_retries=2)


# --- Вспомогательные функции -----------------------------------------------
def split_text(text: str, limit: int = TELEGRAM_LIMIT):
    """Делит длинный ответ на части под лимит Telegram."""
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        yield text[:cut]
        text = text[cut:].lstrip("\n")
    if text:
        yield text


async def ask_openai(history: list) -> str:
    response = await openai_client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, *history],
        max_completion_tokens=MAX_OUTPUT_TOKENS,
    )
    return (response.choices[0].message.content or "").strip()


# --- Обработчики -----------------------------------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Привет! Напиши мне что-нибудь, и я отвечу.\n"
        "/reset — очистить историю диалога."
    )


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.chat_data["history"] = []
    await update.message.reply_text("История диалога очищена.")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message or not message.text:
        return

    text = message.text[:MAX_INPUT_CHARS]
    history = context.chat_data.setdefault("history", [])
    history.append({"role": "user", "content": text})
    del history[:-MAX_HISTORY]  # храним только последние N сообщений

    await context.bot.send_chat_action(message.chat_id, ChatAction.TYPING)

    try:
        answer = await ask_openai(history)
        if not answer:
            answer = "Не получилось сформировать ответ, попробуй переформулировать."
    except RateLimitError:
        logger.warning("OpenAI: лимит запросов или закончился баланс")
        history.pop()
        await message.reply_text("Сервис ИИ сейчас недоступен (лимит). Попробуй позже.")
        return
    except (APIConnectionError, APITimeoutError):
        logger.warning("OpenAI: проблемы с соединением")
        history.pop()
        await message.reply_text("Не удалось связаться с ИИ. Попробуй ещё раз.")
        return
    except OpenAIError:
        logger.exception("Ошибка OpenAI API")
        history.pop()
        await message.reply_text("Ошибка при обращении к ИИ. Попробуй позже.")
        return

    history.append({"role": "assistant", "content": answer})
    del history[:-MAX_HISTORY]

    for part in split_text(answer):
        await message.reply_text(part)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Необработанная ошибка", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "Произошла внутренняя ошибка. Попробуй ещё раз."
            )
        except Exception:
            logger.exception("Не удалось отправить сообщение об ошибке")


# --- Запуск ----------------------------------------------------------------
def main() -> None:
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_error_handler(error_handler)

    logger.info("Бот запущен (long polling), модель: %s", OPENAI_MODEL)
    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
