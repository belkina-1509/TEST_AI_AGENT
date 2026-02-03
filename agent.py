"""
Логика AI-агента: PROXI API (OpenAI-совместимый), LangGraph ReAct, выбор и выполнение инструментов.
"""
import logging
import os
from typing import Any, Optional

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, AIMessage, BaseMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from tools import get_all_tools, memory_add_turn

load_dotenv()

# Логгер (файл логирования настраивается в run.py при запуске CLI)
logger = logging.getLogger("agent.agent")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.proxyapi.ru/openai/v1")
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4o-mini")
MAX_TOKENS = int(os.getenv("MAX_COMPLETION_TOKENS", "1500"))


def get_llm():
    """ChatOpenAI с настройками PROXI."""
    if not OPENAI_API_KEY:
        raise ValueError("OPENAI_API_KEY не задан. Добавьте в .env")
    return ChatOpenAI(
        model=CHAT_MODEL,
        openai_api_key=OPENAI_API_KEY,
        openai_api_base=OPENAI_BASE_URL,
        temperature=0.3,
        max_tokens=MAX_TOKENS,
        timeout=60,
    )


SYSTEM_PROMPT = """Ты — полезный AI-агент с доступом к инструментам.

ВАЖНО про новости и актуальность:
- На запросы про «последние новости», «новости сегодня», «актуальные события», «новости с сайта X» — ВСЕГДА вызывай web_search. Твои знания до 2023 — не выдумывай новости.
- Для новостей с конкретного сайта передавай в web_search запрос вида «название сайта новости сегодня». НЕ используй оператор site: в запросе.
- Сначала выполни web_search, потом по результатам сформулируй ответ.

ВАЖНО про погоду:
- На вопросы «какая погода в X», «погода в Москве» и т.п. — ВСЕГДА вызывай get_weather (название города). Не отвечай из своих знаний.

ВАЖНО про курсы валют (фиат: доллар, евро, рубль, лира и т.д.):
- На ЛЮБОЙ вопрос про курс валют («какой курс рубля к доллару», «курс доллара», «рубль к лире» и т.п.) — СНАЧАЛА вызови get_currency_rate или convert_currency. Никогда не отвечай «у меня нет доступа к данным» без вызова инструмента.
- get_currency_rate(from_currency, to_currency): курс «1 to_currency = X from_currency». Пример: «курс рубля к доллару» → get_currency_rate(from_currency="RUB", to_currency="USD"); «курс рубля к турецкой лире» → get_currency_rate(from_currency="RUB", to_currency="TRY").
- Для конвертации суммы («сколько 1000 рублей в долларах») → convert_currency(amount=1000, from_currency="RUB", to_currency="USD").
- Коды валют: USD, EUR, RUB, TRY (лира), GBP, CNY и т.д.

ВАЖНО про криптовалюты (bitcoin, ethereum и т.д.):
- На вопросы «курс биткоина», «сколько стоит bitcoin/ethereum» — ВСЕГДА вызывай get_crypto_price (coin, currency). Не отвечай из своих знаний.

Выбор инструмента:
- Новости, актуальные факты → web_search (обязательно)
- Погода в городе → get_weather (обязательно для «погода в X»)
- Курс криптовалюты → get_crypto_price (обязательно для bitcoin/ethereum)
- Курс валют фиат → get_currency_rate или convert_currency (обязательно)
- Генерация QR-кода (текст или ссылка) → generate_qr_code (text). Нужен QRCODER_API_KEY в .env.
- HTTP API → http_request
- Файлы → file_read, file_write
- Терминал → terminal_run (только безопасные команды)
- Память диалога → memory_read, memory_append, memory_add_turn

Если не хватает данных — спроси уточнение. Отвечай кратко и по-русски. После вызова инструмента дай итог пользователю.
"""


def create_agent():
    """Создать скомпилированный ReAct-агент (LangGraph) с инструментами и PROXI LLM."""
    llm = get_llm()
    tools = get_all_tools()
    agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=SYSTEM_PROMPT,
    )
    return agent


def _last_ai_content(messages: list) -> str:
    """Взять текст последнего ответа ассистента из списка сообщений."""
    for m in reversed(messages):
        if isinstance(m, AIMessage) and hasattr(m, "content") and m.content:
            return m.content if isinstance(m.content, str) else str(m.content)
    return ""


def run_agent(
    user_input: str,
    chat_history: Optional[list] = None,
    executor: Optional[Any] = None,
) -> str:
    """Выполнить запрос пользователя через агента."""
    if executor is None:
        executor = create_agent()
    history: list[BaseMessage] = list(chat_history or [])
    messages = history + [HumanMessage(content=user_input)]
    logger.info("run_agent: запрос (длина %s)", len(user_input))
    try:
        result = executor.invoke({"messages": messages})
        out_messages = result.get("messages", [])
        output = _last_ai_content(out_messages)
        logger.info("run_agent: ответ получен, сообщений в цепочке %s", len(out_messages))
        try:
            memory_add_turn.invoke({"role": "user", "content": user_input})
            memory_add_turn.invoke({"role": "assistant", "content": output})
        except Exception as ex:
            logger.warning("run_agent: не удалось сохранить в память: %s", ex)
        return output or "Нет ответа от агента."
    except Exception as e:
        logger.exception("run_agent: ошибка агента")
        return f"Ошибка агента: {e}"


if __name__ == "__main__":
    import sys
    from pathlib import Path
    log_file = Path(__file__).resolve().parent / "agent.log"
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            handlers=[logging.FileHandler(log_file, mode="a", encoding="utf-8")],
        )
    q = sys.argv[1] if len(sys.argv) > 1 else "Какая погода в Москве?"
    print(run_agent(q))
