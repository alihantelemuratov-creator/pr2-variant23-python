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
