# AI-агент (PROXI API + LangChain)

Локальный AI-агент с доступом к инструментам: поиск в интернете, погода, крипто и валюты, QR-коды, файлы, терминал, память диалога, HTTP-запросы. Работает через PROXI API (OpenAI-совместимый) и LangGraph ReAct.

## Установка

```bash
cd agent
pip install -r requirements.txt
```

## Настройка

1. Скопируйте шаблон переменных окружения:
   ```bash
   copy env_template.txt .env
   ```
2. Откройте `.env` и укажите:
   - **OPENAI_API_KEY** — ключ PROXI API (или OpenAI). Без него агент не запустится.
   - **BOT_TOKEN** — токен Telegram-бота, если планируете запускать бота.

Остальные переменные опциональны (модель, лимиты, курсы валют, QR API и т.д.). Их можно добавить по мере необходимости.

## Запуск

### Командная строка (CLI)

```bash
python run.py
```

Интерактивный режим: вводите сообщения, агент отвечает с использованием инструментов. Логи пишутся в `agent.log`.

### Telegram-бот

```bash
python bot.py
```

В `.env` должен быть указан `BOT_TOKEN`. Бот отвечает на сообщения в Telegram, вызывая того же агента.

## Инструменты агента

| Инструмент | Описание |
|------------|----------|
| `web_search` | Поиск в интернете (новости, актуальные события) |
| `get_weather` | Погода по городу (Open-Meteo) |
| `get_crypto_price` | Цена криптовалюты (CoinGecko) |
| `get_currency_rate` / `convert_currency` | Курсы и конвертация валют |
| `generate_qr_code` | Генерация QR-кода (нужен QRCODER_API_KEY) |
| `file_read` / `file_write` | Чтение и запись файлов в папке проекта |
| `terminal_run` | Выполнение разрешённых команд в терминале |
| `memory_read` / `memory_append` / `memory_add_turn` | Память диалога (memory.json) |
| `http_request` | GET/POST/PUT/DELETE запросы к API |

## Файлы проекта

- **agent.py** — логика агента (LangGraph ReAct, PROXI API)
- **tools.py** — реализация всех инструментов
- **run.py** — CLI
- **bot.py** — Telegram-бот (aiogram)
- **memory.json** — долговременная память диалога
- **env_template.txt** — шаблон для `.env`
- **.env** — ваши ключи (не коммитить)

## Логирование

Логи агента и вызовов инструментов записываются в `agent.log` в папке проекта.
