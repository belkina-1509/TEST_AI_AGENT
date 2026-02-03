"""
Инструменты агента: поиск, погода, крипта, курсы валют, QR-код, файлы, терминал, память, HTTP API.
"""
import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import requests
from langchain_core.tools import tool

PROJECT_ROOT = Path(__file__).resolve().parent
MEMORY_PATH = PROJECT_ROOT / "memory.json"
logger = logging.getLogger("agent.tools")

ALLOWED_TERMINAL_COMMANDS = {
    "dir", "ls", "pwd", "cd", "echo", "type", "cat", "whoami",
    "date", "time", "python", "pip", "git", "node", "npm",
}
FORBIDDEN_PATTERNS = [
    r"\|\s*rm\s", r"\|\s*del\s", r"&&\s*rm\s", r"&&\s*del\s",
    r";\s*rm\s", r";\s*del\s", r">\s*/", r"<\s*", r"`", r"\$\(.*\)",
]


def _load_memory() -> dict:
    if not MEMORY_PATH.exists():
        return {"history": [], "summary": ""}
    try:
        with open(MEMORY_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {"history": [], "summary": ""}


def _save_memory(data: dict) -> None:
    with open(MEMORY_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# --- Web Search ---
def _run_web_search(query: str, max_results: int = 8) -> list:
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            return list(ddgs.text(query=query, max_results=max_results))
    except ImportError:
        try:
            from duckduckgo_search import DDGS
            with DDGS() as ddgs:
                return list(ddgs.text(query, max_results=max_results))
        except Exception:
            pass
    return []


@tool
def web_search(query: str) -> str:
    """Поиск в интернете. Для новостей и актуальных событий — всегда используй этот инструмент. Параметр: поисковый запрос."""
    try:
        results = _run_web_search(query, max_results=8)
        logger.info("web_search: запрос=%r, найдено=%s", query, len(results))
        if not results:
            return "По запросу ничего не найдено."
        lines = []
        for r in results[:8]:
            lines.append(f"[{r.get('title', '')}]\n{r.get('body', '')}\nИсточник: {r.get('href', '')}")
        return "\n\n---\n\n".join(lines)
    except Exception as e:
        return f"Ошибка поиска: {e}"


# --- Weather (Open-Meteo) ---
_CITY_RU_TO_API = {
    "\u043c\u043e\u0441\u043a\u0432\u0430": "Moscow",
    "\u0441\u0430\u043d\u043a\u0442-\u043f\u0435\u0442\u0435\u0440\u0431\u0443\u0440\u0433": "Saint Petersburg",
    "\u043f\u0435\u0442\u0435\u0440\u0431\u0443\u0440\u0433": "Saint Petersburg",
    "\u0441\u043f\u0431": "Saint Petersburg",
}
_CITY_LATIN_TO_API = {"moscow": "Moscow", "saint petersburg": "Saint Petersburg", "st petersburg": "Saint Petersburg", "spb": "Saint Petersburg"}


def _city_to_coords(city: str) -> Optional[tuple]:
    name = city.strip()
    name_lower = name.lower()
    search_name = _CITY_RU_TO_API.get(name_lower) or _CITY_LATIN_TO_API.get(name_lower) or name
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {"name": search_name, "count": 10}
    try:
        r = requests.get(url, params=params, timeout=10)
        r.raise_for_status()
        data = r.json()
        results = data.get("results", [])
        if not results and len(name_lower) == 6 and ord(name_lower[0]) in (0x43C, 0x6D):
            params["name"] = "Moscow"
            r = requests.get(url, params=params, timeout=10)
            r.raise_for_status()
            data = r.json()
            results = data.get("results", [])
        if not results:
            return None
        for res in results:
            if str(res.get("country_code", "")).upper() == "RU" or (res.get("country") or "").lower() == "russia":
                logger.info("get_weather geocoding: %s, %s", res.get("name"), res.get("country"))
                return (res["latitude"], res["longitude"])
        first = results[0]
        return (first["latitude"], first["longitude"])
    except Exception:
        return None


@tool
def get_weather(city: str) -> str:
    """Получить текущую погоду по названию города. Обязательно вызывай для вопросов «погода в X». Вход: название города (Москва, London и т.д.)."""
    logger.info("get_weather: city=%s", city)
    coords = _city_to_coords(city)
    if not coords:
        return f"Город «{city}» не найден."
    lat, lon = coords
    try:
        r = requests.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "current_weather": "true"}, timeout=10)
        r.raise_for_status()
        cur = r.json().get("current_weather", {})
        temp_raw = cur.get("temperature")
        try:
            temp_str = f"{float(temp_raw):+.1f}"
        except (TypeError, ValueError):
            temp_str = str(temp_raw) if temp_raw is not None else "—"
        wind = cur.get("windspeed", "—")
        code = cur.get("weathercode", 0)
        desc = {0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность", 3: "пасмурно", 45: "туман", 61: "дождь", 71: "снег"}.get(code, "различные условия")
        return f"Погода в {city}: температура {temp_str} °C, ветер {wind} км/ч, {desc}."
    except Exception as e:
        return f"Ошибка погоды: {e}"


# --- Crypto (CoinGecko) ---
@tool
def get_crypto_price(coin: str, currency: str = "usd") -> str:
    """Текущий курс криптовалюты. Обязательно вызывай для «курс биткоина» и т.п. coin: bitcoin, ethereum. currency: usd, eur, rub."""
    coin_id = coin.strip().lower().replace(" ", "-")
    curr = currency.strip().lower()
    logger.info("get_crypto_price: coin=%s currency=%s", coin_id, curr)
    try:
        r = requests.get("https://api.coingecko.com/api/v3/simple/price", params={"ids": coin_id, "vs_currencies": curr}, timeout=10)
        r.raise_for_status()
        data = r.json()
        if coin_id not in data or curr not in data[coin_id]:
            return f"Монета или валюта не найдена. Попробуй: bitcoin, ethereum; usd, eur, rub."
        price = data[coin_id][curr]
        return f"{coin_id}: {price} {curr.upper()}"
    except Exception as e:
        return f"Ошибка: {e}"


# --- Курсы валют ---
# Основной: api.exchangerate.host (нужен ACCESS_KEY). Fallback: open.er-api.com (бесплатно, без ключа).
EXCHANGERATE_API_KEY = os.getenv("ACCESS_KEY")
EXCHANGERATE_API_URL = os.getenv("EXCHANGERATE_API_URL", "http://api.exchangerate.host/convert")
FREE_RATES_URL = "https://open.er-api.com/v6/latest"  # без ключа, обновление раз в сутки
_exchange_rate_cache: Dict[Tuple[str, str], Tuple[float, float]] = {}
_rates_cache: Dict[str, Tuple[dict, float]] = {}  # base -> (rates dict, timestamp)
_last_exchange_request_time = 0.0


def _fetch_rates_free(base: str) -> Optional[dict]:
    """Получить курсы от базы base (USD, EUR, RUB...) через open.er-api.com. Возвращает {'USD': 1, 'RUB': 95, ...} или None."""
    base = base.upper()
    now = time.time()
    if base in _rates_cache:
        data, t = _rates_cache[base]
        if now - t < 300:  # 5 мин кэш
            return data
    try:
        r = requests.get(f"{FREE_RATES_URL}/{base}", timeout=10)
        r.raise_for_status()
        data = r.json()
        if data.get("result") == "success" and "rates" in data:
            _rates_cache[base] = (data["rates"], time.time())
            return data["rates"]
    except Exception as e:
        logger.debug("Free rates API error for %s: %s", base, e)
    return None


def _convert_currency_api(amount: float, from_currency: str, to_currency: str) -> Optional[float]:
    fc, tc = from_currency.upper(), to_currency.upper()
    if fc == tc:
        return amount
    # Сначала пробуем платный API с ключом
    if EXCHANGERATE_API_KEY:
        global _last_exchange_request_time
        now = time.time()
        if now - _last_exchange_request_time < 1.0:
            time.sleep(1.0 - (now - _last_exchange_request_time))
        try:
            r = requests.get(
                EXCHANGERATE_API_URL,
                params={"access_key": EXCHANGERATE_API_KEY, "from": fc, "to": tc, "amount": amount},
                timeout=10,
            )
            if r.status_code != 429:
                r.raise_for_status()
                data = r.json()
                if data.get("success") and "result" in data:
                    _last_exchange_request_time = time.time()
                    return float(data["result"])
        except Exception:
            pass
    # Fallback: бесплатный API (open.er-api.com)
    rates = _fetch_rates_free(fc)
    if rates and tc in rates:
        result = amount * rates[tc]
        logger.info("convert_currency: использован бесплатный API, %s %s = %s %s", amount, fc, result, tc)
        return result
    return None


def _get_exchange_rate(from_currency: str, to_currency: str) -> Optional[float]:
    """Курс: 1 to_currency = rate from_currency. Например 1 USD = 95 RUB → rate=95."""
    fc, tc = from_currency.upper(), to_currency.upper()
    if fc == tc:
        return 1.0
    key = (tc, fc)
    if key in _exchange_rate_cache:
        rate, t = _exchange_rate_cache[key]
        if time.time() - t < 300:
            return rate
    # Платный API возвращает result = amount в to_currency при amount=1 в from_currency, т.е. 1 fc = result tc → 1 tc = 1/result fc
    # Нам нужно: 1 tc = ? fc. То есть rate = fc за 1 tc. Запрашиваем 1 tc в fc: convert(1, tc, fc) → сколько fc в 1 tc.
    # Либо через бесплатный API: база tc, rates[fc] = сколько fc за 1 tc.
    rates = _fetch_rates_free(tc)
    if rates and fc in rates:
        rate = rates[fc]
        _exchange_rate_cache[key] = (rate, time.time())
        logger.info("get_currency_rate: использован бесплатный API, 1 %s = %s %s", tc, rate, fc)
        return rate
    # Пробуем платный API: 1 from_currency в to_currency
    conv = _convert_currency_api(1.0, tc, fc)
    if conv is not None:
        rate = conv  # 1 tc = conv fc
        _exchange_rate_cache[key] = (rate, time.time())
        return rate
    return None


@tool
def get_currency_rate(from_currency: str, to_currency: str) -> str:
    """Текущий курс валют (фиат). ВСЕГДА вызывай при вопросе «какой курс рубля/доллара/евро», «курс X к Y». from_currency, to_currency: коды USD, EUR, RUB, TRY и т.д. Работает без ключа (бесплатный источник)."""
    rate = _get_exchange_rate(from_currency.strip(), to_currency.strip())
    if rate is None:
        return f"Не удалось получить курс {from_currency} → {to_currency}. Проверь коды валют (USD, EUR, RUB, TRY)."
    return f"1 {to_currency.upper()} = {rate:.4f} {from_currency.upper()}"


@tool
def convert_currency(amount: float, from_currency: str, to_currency: str) -> str:
    """Конвертировать сумму из одной валюты в другую (фиат). ВСЕГДА вызывай для «сколько будет X рублей в долларах» и т.п. Коды: USD, EUR, RUB, TRY. Работает без ключа."""
    result = _convert_currency_api(amount, from_currency.strip(), to_currency.strip())
    if result is None:
        return f"Не удалось сконвертировать {amount} {from_currency} в {to_currency}."
    return f"{amount} {from_currency.upper()} = {result:.2f} {to_currency.upper()}"


# --- QR-код (qrcoder.co.uk API v4) ---
QRCODER_API_KEY = os.getenv("QRCODER_API_KEY")
QRCODER_API_URL = os.getenv("QRCODER_API_URL", "https://www.qrcoder.co.uk/api/v4/")


@tool
def generate_qr_code(text: str) -> str:
    """Сгенерировать QR-код с текстом или URL. Сохраняет qr_code.png в папке агента. Параметр: текст или ссылка. Нужен QRCODER_API_KEY в .env."""
    if not QRCODER_API_KEY:
        return "Генерация QR недоступна: задайте QRCODER_API_KEY в .env (qrcoder.co.uk)."
    if not text or not text.strip():
        return "Укажи текст или ссылку для QR-кода."
    from urllib.parse import quote
    encoded = quote(text.strip(), safe="")
    url = f"{QRCODER_API_URL.rstrip('/')}/?key={QRCODER_API_KEY}&text={encoded}"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        out_path = PROJECT_ROOT / "qr_code.png"
        with open(out_path, "wb") as f:
            f.write(r.content)
        logger.info("generate_qr_code: сохранён %s", out_path)
        return f"QR-код сохранён: {out_path}. Текст: {text.strip()[:60]}... Ссылка: {url}"
    except Exception as e:
        return f"Ошибка API QR: {e}"


# --- HTTP API ---
@tool
def http_request(method: str, url: str, body: Optional[str] = None) -> str:
    """Выполнить HTTP-запрос. method: GET, POST, PUT, DELETE. url: полный URL. body: опционально JSON для POST/PUT."""
    method = method.strip().upper()
    if method not in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        return "Метод должен быть GET, POST, PUT, PATCH или DELETE."
    try:
        kwargs = {"timeout": 15}
        if body and method in ("POST", "PUT", "PATCH"):
            kwargs["json"] = json.loads(body)
        r = requests.request(method, url, **kwargs)
        try:
            return json.dumps(r.json(), ensure_ascii=False, indent=2)
        except Exception:
            return f"Status: {r.status_code}\n{r.text[:2000]}"
    except Exception as e:
        return f"Ошибка: {e}"


# --- File I/O ---
def _resolve_file_path(file_path: str) -> Path:
    p = Path(file_path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p.resolve()


@tool
def file_read(file_path: str) -> str:
    """Прочитать файл. Путь относительно папки агента или абсолютный. Для company.txt при отсутствии пробует сompany.txt (кириллическая с)."""
    path = _resolve_file_path(file_path)
    if not path.exists() and path.name == "company.txt":
        alt = path.parent / "сompany.txt"
        if alt.exists():
            path = alt
    try:
        if not path.exists():
            return f"Файл не найден: {path}"
        if path.is_dir():
            return "Указан каталог."
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception as e:
        return f"Ошибка чтения: {e}"


@tool
def file_write(file_path: str, content: str) -> str:
    """Записать текст в файл. Путь относительно папки агента или абсолютный."""
    path = _resolve_file_path(file_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Записано в {path}"
    except Exception as e:
        return f"Ошибка записи: {e}"


# --- Terminal ---
def _is_safe_command(cmd: str) -> bool:
    first = (cmd.strip().lower().split() or [""])[0]
    if first not in ALLOWED_TERMINAL_COMMANDS:
        return False
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, cmd, re.IGNORECASE):
            return False
    return True


@tool
def terminal_run(command: str) -> str:
    """Выполнить одну безопасную команду в терминале. Разрешены: dir, ls, pwd, echo, type, python, pip, git и т.п."""
    if not _is_safe_command(command):
        return "Команда не разрешена. Используй только: dir, ls, pwd, echo, type, python, pip, git."
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30, cwd=PROJECT_ROOT)
        out = result.stdout or result.stderr or ""
        return out[:3000] if out else f"Exit: {result.returncode}"
    except subprocess.TimeoutExpired:
        return "Таймаут 30 с."
    except Exception as e:
        return f"Ошибка: {e}"


# --- Memory ---
@tool
def memory_read() -> str:
    """Прочитать сохранённую память диалога (история и резюме)."""
    data = _load_memory()
    summary = data.get("summary", "")
    history = data.get("history", [])
    lines = [f"Резюме: {summary}"] if summary else []
    for h in history[-10:]:
        lines.append(f"- {h.get('role', '')}: {str(h.get('content', ''))[:200]}")
    return "\n".join(lines) if lines else "Память пуста."


@tool
def memory_append(summary: str) -> str:
    """Добавить или обновить резюме диалога в память."""
    data = _load_memory()
    data["summary"] = summary
    _save_memory(data)
    return "Память обновлена."


@tool
def memory_add_turn(role: str, content: str) -> str:
    """Добавить ход диалога в историю (role: user или assistant, content: текст)."""
    data = _load_memory()
    data.setdefault("history", []).append({"role": role, "content": content})
    data["history"] = data["history"][-50:]
    _save_memory(data)
    return "Ход добавлен."


def get_all_tools():
    return [
        web_search,
        get_weather,
        get_crypto_price,
        get_currency_rate,
        convert_currency,
        generate_qr_code,
        http_request,
        file_read,
        file_write,
        terminal_run,
        memory_read,
        memory_append,
        memory_add_turn,
    ]
