# Практическая работа №3 — вариант №23

РТУ МИРЭА, ИКБО-71-24. Прикладная разработка серверных частей
веб-приложений на языке Питон. Основание: сборник ПР3, с. 72–74.

Продолжение ПР2: сохранены HTTP API, CLI и пример вычисления
статистики числового массива. SQLite заменяет TinyDB для безопасной
работы двух независимых процессов. Старые JSON-базы не импортируются.
CLI из ПР2 — демонстрационная вычислительная задача; для привязки
к иной теме курсовой потребуется заменить только модуль вычислений.

## Этап 1 — асинхронные вычисления

PUT /api/save/task/:uid сохраняет Task (completed=0, launched=0)
и сразу возвращает запись. Worker выбирает все незавершённые задачи,
устанавливает launched (Unix-время), передаёт JSON во временном файле
утилите CLI, получает stdout и stderr. Response и completed=1
сохраняются в одной транзакции. При ошибке статус failed, поле failure
содержит причину, а completed=1 означает окончание попытки.
При пустой очереди worker ждёт N секунд. Лог выводится в stdout.
Рассчитано на один worker для одной БД.

## Запуск (Python 3.10+)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m src.server --interval 1
```

Сервер запускает отдельный дочерний процесс worker.
Альтернативно: `python -m src.server --no-worker --db data/demo.sqlite3`
и в другом терминале
`python -m src.worker --db data/demo.sqlite3 --interval 1`.
Остановить Ctrl+C. Не запускайте второй worker для той же базы.

Параметры сервера: --host (127.0.0.1), --port (8000),
--db (data/variant23.sqlite3), --interval/-N (1 с), --no-worker.
У worker: --db (обязательный), --interval (1 с).

## Этап 2 — асинхронный клиент

`APIClient.execute_task(uid, member, task_input, tags="", timeout=30)`
— корутина. Создаёт Task и отправляет GET /api/read/task?uid=X&wait=1.
HTTP-запрос остаётся открытым до завершения либо истечения wait;
при отсутствии результата клиент повторяет Long Polling до общего
тайм-аута. При завершении возвращает объект Response, включая ошибки.

```python
import asyncio
import json
from src.client import APIClient

client = APIClient("http://127.0.0.1:8000")
client.save_member(1)
result = asyncio.run(client.execute_task(
    1, 1, json.dumps({"numbers": [1, 2, 3, 4, 5]}), "demo"
))
print(result)
```

Все HTTP-запросы сохраняют заголовки ПР2: Accept: text/json,
Accept-Language: ru. Методы API:

| Метод | Маршрут | Параметры запроса |
|---|---|---|
| PUT | /api/save/member/:uid | ip, locale, datetime |
| POST | /api/collect/member | uid, datetime, ip, locale (необяз.) |
| GET | /api/read/member | uid |
| PUT | /api/save/task/:uid | member, input, tags, datetime |
| POST | /api/collect/task/:member | tags (необяз.) |
| GET | /api/read/task | uid, wait (0–5 секунд) |
| POST | /api/collect/response/:task | — |
| GET | /api/read/response | uid |
| POST | /api/collect/report | — |

Ответы имеют вид {"data": ...}; ошибки — {"error": ...}
(400 — неверные параметры, 404 — маршрут, 406 — заголовки).

## Этап 3 — интеграционное тестирование

```bash
python -m coverage erase
python -m coverage run --branch -m pytest -q
python -m coverage report -m
python -m coverage html
```

Конфигурация .coveragerc измеряет весь src, включая CLI, обработчики
HTTP, модель, клиент и worker, без исключений. fail_under=100
делает неполное покрытие ошибкой. Проверяются настоящие HTTP-запросы,
другая SQLite-сессия, независимый процесс worker, успешные расчёты,
ошибки CLI, Long Polling, тайм-ауты и неверные запросы.
Откройте htmlcov/index.html для детализации. Скрипт демонстрации
в examples не входит в исходный серверный пакет src.

## Два примера

В первом терминале: `python -m src.server --interval 1`.
Во втором: `python -m examples.demo --start 100`.
Для повторной демонстрации укажите новый --start (например, 200).

| Вход | count | sum | average | minimum | maximum |
|---|---:|---:|---:|---:|---:|
| [1,2,3,4,5] | 5 | 15 | 3 | 1 | 5 |
| [-10,-5,0,5,10] | 5 | 0 | 0 | -10 | 10 |

## Структура

- src/model.py — сущности и SQL-операции.
- src/server.py — HTTP API, проверка заголовков и Long Polling.
- src/worker.py — фоновые вычисления, запуск CLI, журнал.
- src/client.py — HTTP-клиент, корутина execute_task.
- src/cli.py, src/computation.py — утилита ПР2.
- examples/ — входные файлы и демонстрационный сценарий.
- tests/ — проверки CLI, интеграционные тесты и проверки исключений.
- run.bat / run.sh — запуск сервера с worker.

Не добавляйте в Git базу, журналы, виртуальное окружение и htmlcov.
