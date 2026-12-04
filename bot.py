import logging
import os
import sys

from google import genai
from google.genai import errors, types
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
# Название модели берётся из переменной GEMINI_MODEL (можно менять в Railway).
# Значение по умолчанию: модель с бесплатным тарифом по официальной странице цен Google.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
# В лимит токенов ответа входят и "мысли" модели, поэтому запас побольше
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "1024"))
MAX_HISTORY = max(2, int(os.environ.get("MAX_HISTORY", "10")))  # максимум сообщений в памяти
MAX_HISTORY = MAX_HISTORY - (MAX_HISTORY % 2)  # храним только целое число пар user/model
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
GEMINI_API_KEY = require_env("GEMINI_API_KEY")

# Таймаут задаётся в миллисекундах
gemini_client = genai.Client(
    api_key=GEMINI_API_KEY,
    http_options=types.HttpOptions(timeout=60_000),
)

MSG_QUOTA = (
    "Достигнут лимит бесплатного тарифа Gemini (запросов в минуту или в день). "
    "Подожди немного и попробуй снова. Дневной лимит обновляется в полночь по тихоокеанскому времени."
)
MSG_KEY = "Ключ Gemini API недействителен или не имеет доступа. Администратору бота нужно проверить GEMINI_API_KEY."
MSG_REGION = "Gemini API недоступен из региона, где запущен бот. Администратору нужно сменить регион сервера."
MSG_MODEL = "Модель Gemini не найдена или недоступна. Администратору нужно проверить переменную GEMINI_MODEL."
MSG_SERVER = "Сервис Gemini временно перегружен или недоступен. Попробуй через минуту."
MSG_GENERIC = "Ошибка при обращении к Gemini. Попробуй позже."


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


def trim_history(history: list) -> None:
    """Оставляет последние полные пары user/model и возможный новый user в конце.

    Gemini ожидает историю, начинающуюся с user, с чередованием ролей.
    Пока ответ на последнее сообщение ещё не получен, допускается один
    незакрытый user в самом конце.
    """
    pairs = []
    pending_user = None
    index = 0

    while index < len(history):
        item = history[index]
        role = item.get("role")

        if role != "user":
            # Отбрасываем model без предшествующего user.
            index += 1
            continue

        if index + 1 < len(history) and history[index + 1].get("role") == "model":
            pairs.append([item, history[index + 1]])
            index += 2
        else:
            # Незакрытый user допустим только в конце (ожидаем ответ API).
            if index == len(history) - 1:
                pending_user = item
            index += 1

    max_pairs = MAX_HISTORY // 2
    kept_pairs = pairs[-max_pairs:]
    history[:] = [message for pair in kept_pairs for message in pair]
    if pending_user is not None:
        history.append(pending_user)


def build_contents(history: list) -> list:
    """Преобразует проверенную историю в формат Gemini (роли: user / model)."""
    trim_history(history)
    return [
        types.Content(role=item["role"], parts=[types.Part.from_text(text=item["text"])])
        for item in history
    ]


def describe_api_error(exc: errors.APIError) -> str:
    """Подбирает понятное сообщение для пользователя по ошибке Gemini API."""
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    message = str(getattr(exc, "message", "") or exc).lower()

    if code == 429 or status == "RESOURCE_EXHAUSTED":
        return MSG_QUOTA
    if "location is not supported" in message or "not available in your country" in message:
        return MSG_REGION
    if code in (401, 403) or "api key" in message:
        return MSG_KEY
    if code == 404 or status == "NOT_FOUND":
        return MSG_MODEL
    if isinstance(code, int) and code >= 500:
        return MSG_SERVER
    return MSG_GENERIC


async def ask_gemini(history: list) -> str:
    response = await gemini_client.aio.models.generate_content(
        model=GEMINI_MODEL,
        contents=build_contents(history),
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        ),
    )

    text = (response.text or "").strip()
    if text:
        return text

    # Пустой ответ: выясняем причину, чтобы объяснить пользователю
    feedback = getattr(response, "prompt_feedback", None)
    if feedback and getattr(feedback, "block_reason", None):
        logger.warning("Запрос заблокирован: %s", feedback.block_reason)
        return "Gemini не смог ответить на этот запрос из-за ограничений безопасности. Попробуй переформулировать."

    candidates = getattr(response, "candidates", None) or []
    reason = str(getattr(candidates[0], "finish_reason", "")) if candidates else ""
    logger.warning("Пустой ответ Gemini, finish_reason=%s", reason)
    if "MAX_TOKENS" in reason:
        return "Ответ получился слишком длинным для лимита. Попробуй задать вопрос короче или конкретнее."
    return "Не получилось сформировать ответ, попробуй переформулировать."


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
    trim_history(history)
    history.append({"role": "user", "text": text})
    trim_history(history)

    await context.bot.send_chat_action(message.chat_id, ChatAction.TYPING)

    try:
        answer = await ask_gemini(history)
    except errors.APIError as exc:
        logger.warning(
            "Ошибка Gemini API: code=%s status=%s", getattr(exc, "code", None), getattr(exc, "status", None)
        )
        history.pop()  # не оставляем вопрос без ответа в истории
        await message.reply_text(describe_api_error(exc))
        return
    except Exception:
        logger.exception("Непредвиденная ошибка при обращении к Gemini")
        history.pop()
        await message.reply_text("Не удалось связаться с Gemini. Попробуй ещё раз.")
        return

    history.append({"role": "model", "text": answer})
    trim_history(history)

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

    logger.info("Бот запущен (long polling), модель: %s", GEMINI_MODEL)
    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
