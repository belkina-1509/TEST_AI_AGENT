"""
CLI для запуска AI-агента из терминала.
Использование:
  python run.py
  python run.py "Какая погода в Москве?"
"""
import logging
import sys
from pathlib import Path

from dotenv import load_dotenv

# Корень проекта agent
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Загрузить .env из папки agent (иначе при запуске из другой директории ключи не подхватятся)
load_dotenv(ROOT / ".env")

# Логирование только в файл (в терминал — только ответы агента)
LOG_FILE = ROOT / "agent.log"
LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")],
)
logger = logging.getLogger("agent.run")

from agent import create_agent, run_agent


def main():
    logger.info("Сессия запущена")
    print("AI-агент (PROXI). Введите запрос или 'exit' для выхода.\n")
    executor = create_agent()

    if len(sys.argv) > 1:
        query = " ".join(sys.argv[1:])
        logger.info("Запрос (CLI): %s", query[:200])
        print(f">> {query}\n")
        answer = run_agent(query, executor=executor)
        logger.info("Ответ получен, длина %s символов", len(answer))
        print("\n--- Ответ ---\n")
        print(answer)
        logger.info("Сессия завершена")
        return

    while True:
        try:
            user_input = input(">> ").strip()
        except (EOFError, KeyboardInterrupt):
            logger.info("Сессия завершена (exit/ctrl+c)")
            print("\nВыход.")
            break
        if not user_input:
            continue
        if user_input.lower() in ("exit", "quit", "выход", "q"):
            logger.info("Сессия завершена (команда выхода)")
            print("Выход.")
            break
        logger.info("Запрос: %s", user_input[:200])
        answer = run_agent(user_input, executor=executor)
        logger.info("Ответ получен, длина %s символов", len(answer))
        print("\n--- Ответ ---\n")
        print(answer)
        print()

    logger.info("Сессия завершена")


if __name__ == "__main__":
    main()
