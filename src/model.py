"""Модель и SQLite-хранилище для независимых процессов."""

import sqlite3
from contextlib import contextmanager
from time import time

REPORT_WINDOW = 9 * 60
PENDING = 0
COMPLETE = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS Member (
    uid INTEGER PRIMARY KEY, datetime INTEGER NOT NULL,
    ip TEXT NOT NULL, locale TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS Task (
    uid INTEGER PRIMARY KEY, datetime INTEGER NOT NULL,
    input TEXT NOT NULL, member INTEGER NOT NULL REFERENCES Member(uid),
    tags TEXT NOT NULL, completed INTEGER NOT NULL,
    launched INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS Response (
    uid INTEGER PRIMARY KEY, datetime INTEGER NOT NULL,
    response TEXT NOT NULL, status TEXT NOT NULL, failure TEXT NOT NULL,
    task INTEGER NOT NULL UNIQUE REFERENCES Task(uid),
    duration INTEGER NOT NULL
);
"""


def utc_seconds():
    """Получить время UTC в секундах."""
    return int(time())


class SQLiteRepository:
    """Общая база данных с отдельным соединением для каждой операции."""

    def __init__(self, path):
        self.path = str(path)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        """Открыть короткую транзакцию и гарантированно закрыть соединение."""
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def save_member(self, item):
        """Создать или обновить участника."""
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO Member VALUES (:uid,:datetime,:ip,:locale) "
                "ON CONFLICT(uid) DO UPDATE SET datetime=excluded.datetime,"
                "ip=excluded.ip, locale=excluded.locale", item,
            )
        return item

    def enqueue(self, item):
        """Сохранить задачу; повторный PUT не запускает её заново."""
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO Task VALUES "
                "(:uid,:datetime,:input,:member,:tags,:completed,:launched) "
                "ON CONFLICT(uid) DO NOTHING", item,
            )
            row = conn.execute(
                "SELECT * FROM Task WHERE uid=?", (item["uid"],)
            ).fetchone()
        saved = dict(row)
        keys = ("input", "member", "tags")
        if tuple(saved[k] for k in keys) != tuple(item[k] for k in keys):
            raise ValueError("UID уже занят другой задачей")
        return saved

    def rows(self, sql, args=()):
        """Выполнить SELECT и вернуть список словарей."""
        with self.connection() as conn:
            return [dict(row) for row in conn.execute(sql, args)]

    def read(self, table, uid):
        """Прочитать строку по UID."""
        rows = self.rows(f"SELECT * FROM {table} WHERE uid=?", (uid,))
        return rows[0] if rows else None

    def collect(self, table, **filters):
        """Выбрать строки по заданным критериям."""
        where = " AND ".join(f"{key}=?" for key in filters)
        suffix = " WHERE " + where if where else ""
        return self.rows(
            f"SELECT * FROM {table}{suffix} ORDER BY uid",
            tuple(filters.values()),
        )

    def launch(self, uid):
        """Записать время начала выполнения."""
        with self.connection() as conn:
            conn.execute("UPDATE Task SET launched=? WHERE uid=?",
                         (utc_seconds(), uid))

    def finish(self, item):
        """Атомарно сохранить Response и завершить Task."""
        with self.connection() as conn:
            cursor = conn.execute(
                "INSERT INTO Response "
                "(datetime,response,status,failure,task,duration) VALUES "
                "(:datetime,:response,:status,:failure,:task,:duration)",
                item,
            )
            conn.execute("UPDATE Task SET completed=? WHERE uid=?",
                         (COMPLETE, item["task"]))
        return dict(item, uid=cursor.lastrowid)

    def report(self):
        """Вернуть проекцию отчёта ПР2 за последние девять минут."""
        return self.rows(
            "SELECT m.ip, r.duration, t.tags FROM Response r "
            "JOIN Task t ON t.uid=r.task JOIN Member m ON m.uid=t.member "
            "WHERE r.datetime>? ORDER BY r.uid",
            (utc_seconds() - REPORT_WINDOW,),
        )


class DataModel:
    """Совместимые операции HTTP API и фонового процесса."""

    def __init__(self, repository):
        self.repository = repository

    def save_member(self, uid, ip, locale, datetime_value=None):
        """Создать участника."""
        date = utc_seconds() if datetime_value is None else datetime_value
        return self.repository.save_member(
            dict(uid=uid, datetime=date, ip=ip, locale=locale)
        )

    def collect_member(self, **criteria):
        """Найти участников."""
        return self.repository.collect("Member", **criteria)

    def read_member(self, uid):
        """Прочитать участника."""
        return self.repository.read("Member", uid)

    def save_task(self, uid, member, task_input, tags="", date=None):
        """Добавить задачу в очередь, не выполняя расчёт."""
        if self.read_member(member) is None:
            raise ValueError("Участник с таким member не найден")
        return self.repository.enqueue(dict(
            uid=uid, datetime=utc_seconds() if date is None else date,
            input=task_input, member=member, tags=tags,
            completed=PENDING, launched=PENDING,
        ))

    def pending_tasks(self):
        """Выбрать незавершённые задачи."""
        return self.repository.collect("Task", completed=PENDING)

    def launch_task(self, uid):
        """Записать время начала."""
        self.repository.launch(uid)

    def finish_task(self, uid, response, status, failure, duration):
        """Записать результат, в том числе ошибку, и завершить задачу."""
        return self.repository.finish(dict(
            datetime=utc_seconds(), response=response, status=status,
            failure=failure, task=uid, duration=duration,
        ))

    def collect_task(self, member, **criteria):
        """Найти задачи участника."""
        return self.repository.collect("Task", member=member, **criteria)

    def read_task(self, uid):
        """Прочитать задачу."""
        return self.repository.read("Task", uid)

    def collect_response(self, task):
        """Найти результаты задачи."""
        return self.repository.collect("Response", task=task)

    def read_response(self, uid):
        """Прочитать результат."""
        return self.repository.read("Response", uid)

    def collect_report(self):
        """Выполнить запрос отчёта."""
        return self.repository.report()
