"""
Telegram-бот: интерфейс к AI-агенту (PROXI, инструменты: поиск, погода, крипта, файлы и т.д.).
Используй aiogram. Запуск: python bot.py
"""
import asyncio
import logging
import os
import sys
import warnings
from pathlib import Path

# Убрать предупреждение Pydantic про protected namespace "model_" в типах Telegram (aiogram)
warnings.filterwarnings(
    "ignore",
    message=r".*protected namespace.*model_.*",
    category=UserWarning,
    module="pydantic",
)

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import Message
from dotenv import load_dotenv

# Корень проекта agent
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from agent import create_agent, run_agent

# --- Конфигурация ---
BOT_TOKEN = os.getenv("BOT_TOKEN")
AGENT_TIMEOUT = int(os.getenv("AGENT_TIMEOUT", "120"))  # макс. время ответа агента (сек)
LOG_FILE = ROOT / "agent.log"
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")],
)
logger = logging.getLogger("agent.bot")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN не задан. Добавьте BOT_TOKEN в .env (получить у @BotFather)")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
router = Router()

# Один экземпляр агента на бота (переиспользуем)
_agent_executor = None


def get_agent():
    global _agent_executor
    if _agent_executor is None:
        _agent_executor = create_agent()
    return _agent_executor


WELCOME = (
    "Привет! Я AI-агент с доступом к поиску, погоде, курсам крипты, файлам и другим инструментам.\n\n"
    "Напиши запрос на естественном языке, например:\n"
    "• Какая погода в Москве?\n"
    "• Сколько стоит Bitcoin?\n"
    "• Последние новости России\n"
    "• Прочитай файл company.txt и сделай резюме"
)


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(WELCOME)


@router.message(F.text)
async def on_text(message: Message) -> None:
    user_text = (message.text or "").strip()
    if not user_text:
        await message.answer("Напиши текст запроса.")
        return

    user_id = message.from_user.id if message.from_user else 0
    logger.info("Запрос (user_id=%s): %s", user_id, user_text[:200])

    # Отправляем «печатает…», чтобы пользователь видел, что бот обрабатывает
    status = await message.answer("Обрабатываю…")
    executor = get_agent()

    try:
        # run_agent синхронный — выполняем в пуле потоков с таймаутом, чтобы не зависать
        answer = await asyncio.wait_for(
            asyncio.to_thread(run_agent, user_text, None, executor),
            timeout=AGENT_TIMEOUT,
        )
    except asyncio.TimeoutError:
        logger.warning("Таймаут агента (%s с) для запроса: %s", AGENT_TIMEOUT, user_text[:100])
        answer = f"Превышено время ожидания ({AGENT_TIMEOUT} с). Попробуй короче запрос или позже."
    except Exception as e:
        logger.exception("Ошибка агента")
        answer = f"Ошибка: {e}"

    # Удаляем «Обрабатываю…» и отправляем ответ
    try:
        await status.delete()
    except Exception:
        pass

    # Telegram лимит сообщения 4096 символов — разбиваем при необходимости
    if len(answer) > 4000:
        for i in range(0, len(answer), 4000):
            chunk = answer[i : i + 4000]
            await message.answer(chunk)
    else:
        await message.answer(answer)

    logger.info("Ответ отправлен, длина %s", len(answer))


async def main() -> None:
    dp.include_router(router)
    logger.info("Telegram-бот агента запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
