"""Отдельный процесс, последовательно обрабатывающий очередь задач."""

import argparse
import logging
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic, sleep

from src.model import DataModel, SQLiteRepository

CLI_TIMEOUT = 15
DEFAULT_INTERVAL = 1.0
ZERO = 0
LOGGER = logging.getLogger("worker")


def run_cli(source):
    """Передать параметры CLI через файл и забрать stdout/stderr."""
    try:
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "input.json"
            filename.write_text(source, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-m", "src.cli", str(filename)],
                capture_output=True, text=True, encoding="utf-8",
                timeout=CLI_TIMEOUT, check=False,
            )
        status = "ok" if result.returncode == ZERO else "failed"
        return result.stdout.strip(), status, result.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", "failed", str(exc)


def execute_task(model, task):
    """Зафиксировать запуск, выполнить CLI и сохранить результат."""
    uid = task["uid"]
    model.launch_task(uid)
    LOGGER.info("Task %s: launched", uid)
    started = monotonic()
    LOGGER.info("Task %s: CLI started", uid)
    output, status, failure = run_cli(task["input"])
    duration = int((monotonic() - started) * 1000)
    LOGGER.info("Task %s: CLI finished, status=%s", uid, status)
    model.finish_task(uid, output, status, failure, duration)
    LOGGER.info("Task %s: Response saved, completed=1", uid)


def process_pending(model):
    """Обработать снимок очереди в порядке UID."""
    tasks = model.pending_tasks()
    LOGGER.info("Pending tasks: %s", len(tasks))
    for task in tasks:
        execute_task(model, task)
    return len(tasks)


def run_forever(model, interval):
    """Ожидать N секунд только при отсутствии задач."""
    while True:
        if process_pending(model) == ZERO:
            LOGGER.info("Queue empty, waiting %s s", interval)
            sleep(interval)


def main(argv=None):
    """Запустить отдельный фоновый процесс."""
    parser = argparse.ArgumentParser(description="Worker for variant 23")
    parser.add_argument("--db", required=True)
    parser.add_argument("--interval", type=float, default=DEFAULT_INTERVAL)
    args = parser.parse_args(argv)
    if args.interval <= ZERO:
        parser.error("--interval must be positive")
    logging.basicConfig(
        level=logging.INFO, stream=sys.stdout,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    model = DataModel(SQLiteRepository(args.db))
    try:
        run_forever(model, args.interval)
    except KeyboardInterrupt:
        LOGGER.info("Worker stopped")


if __name__ == "__main__":
    main()
