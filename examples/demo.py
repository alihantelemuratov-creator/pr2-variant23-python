"""Демонстрация двух входных файлов через асинхронный API."""

import argparse
import asyncio
import json
from pathlib import Path

from src.client import APIClient


async def demo(client, start):
    """Отправить два примера и показать фактические ответы."""
    client.save_member(1)
    directory = Path(__file__).parent
    for number in (1, 2):
        uid = start + number
        source = (directory / f"input{number}.json").read_text(
            encoding="utf-8"
        )
        saved = client.save_task(uid, 1, source, f"example{number}")
        print(f"PUT Task {uid}: {json.dumps(saved, ensure_ascii=False)}")
        answer = await client.execute_task(
            uid, 1, source, f"example{number}"
        )
        print(f"Response: {json.dumps(answer, ensure_ascii=False)}")
        print(f"Task state: {client.read_task(uid)}")


def main():
    """Запустить демонстрацию на работающем сервере."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--start", type=int, default=100)
    args = parser.parse_args()
    asyncio.run(demo(APIClient(args.url), args.start))


if __name__ == "__main__":
    main()
