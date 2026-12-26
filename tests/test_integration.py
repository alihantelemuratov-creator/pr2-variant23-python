"""Интеграционные тесты HTTP, базы и фоновых вычислений."""

import asyncio
import json
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from src import worker
from src.client import APIClient
from src.model import DataModel, SQLiteRepository
from src.server import make_server

PAYLOAD = json.dumps({"numbers": [1, 2, 3, 4, 5]})
SECOND = json.dumps({"numbers": [-10, -5, 0, 5, 10]})


@pytest.fixture
def api(tmp_path):
    """Настоящий HTTP-сервер с постоянной временной SQLite."""
    path = tmp_path / "test.sqlite3"
    model = DataModel(SQLiteRepository(path))
    server = make_server("127.0.0.1", 0, model)
    thread = Thread(target=server.serve_forever,
                    kwargs={"poll_interval": 0.02})
    thread.start()
    client = APIClient(f"http://127.0.0.1:{server.server_port}")
    client.save_member(1)
    yield client, model, path
    server.shutdown()
    server.server_close()
    thread.join()


def test_enqueue_and_two_examples(api):
    """Не выполнять PUT; выполнить два файла по порядку."""
    client, model, path = api
    first = client.save_task(101, 1, PAYLOAD, "one")
    second = client.save_task(102, 1, SECOND, "two")
    for item in (first, second):
        assert item["completed"] == item["launched"] == 0
        assert client.collect_response(item["uid"]) == []
    separate = DataModel(SQLiteRepository(path))
    assert worker.process_pending(separate) == 2
    assert worker.process_pending(separate) == 0
    assert model.pending_tasks() == []
    for uid, total in ((101, 15), (102, 0)):
        task = client.read_task(uid)
        assert task["completed"] == 1 and task["launched"] > 0
        result, = client.collect_response(uid)
        assert result["status"] == "ok" and result["duration"] >= 0
        assert json.loads(result["response"])["sum"] == total
        assert client.read_response(result["uid"]) == result
    assert [row["tags"] for row in client.collect_report()] == ["one", "two"]


def test_async_real_process(api):
    """Асинхронный клиент и worker в другом процессе ОС."""
    client, _, path = api
    process = subprocess.Popen(
        [sys.executable, "-m", "src.worker", "--db", str(path),
         "--interval", "0.05"],
        stdout=subprocess.DEVNULL,
    )
    try:
        answer = asyncio.run(
            client.execute_task(201, 1, PAYLOAD, timeout=5)
        )
        assert json.loads(answer["response"])["average"] == 3
        assert answer["status"] == "ok"
        failed = asyncio.run(
            client.execute_task(202, 1, '{"numbers":[]}', timeout=5)
        )
        assert failed["status"] == "failed"
        assert failed["failure"] and client.read_task(202)["completed"] == 1
    finally:
        process.terminate()
        process.wait(timeout=5)


def test_long_poll_waits_for_completion(api):
    """Проверить ожидание открытого запроса до завершения."""
    client, model, _ = api
    client.save_task(301, 1, PAYLOAD)
    started = monotonic()

    def delayed():
        """Выполнить после паузы, пока HTTP-запрос открыт."""
        sleep(0.15)
        worker.process_pending(model)

    thread = Thread(target=delayed)
    thread.start()
    task = client.read_task(301, wait=2)
    thread.join()
    assert task["completed"] == 1 and monotonic() - started >= 0.1


def test_pending_poll_and_timeout(api):
    """Ожидать до истечения wait и общего тайм-аута."""
    client, _, _ = api
    client.save_task(401, 1, PAYLOAD)
    started = monotonic()
    assert client.read_task(401, wait=0.1)["completed"] == 0
    assert monotonic() - started >= 0.08
    with pytest.raises(TimeoutError):
        asyncio.run(client.execute_task(402, 1, PAYLOAD, timeout=0.1))
    with pytest.raises(ValueError):
        asyncio.run(client.execute_task(403, 1, PAYLOAD, timeout=0))


def test_api_queries(api):
    """Проверить CRUD, фильтрацию, отчёт и идемпотентность."""
    client, _, _ = api
    member = client._request("PUT", "/api/save/member/2",
                             ip="10.0.0.1", locale="en", datetime=42)
    assert member["datetime"] == 42
    assert client.read_member(2) == member
    assert client.read_member(99) is None
    assert client.collect_member(uid=2, ip="10.0.0.1",
                                 datetime=42, ignored="x") == [member]
    assert len(client.collect_member()) == 2
    assert client.collect_member(uid=99) == []
    task = client._request("PUT", "/api/save/task/501", member=2,
                           input=PAYLOAD, tags="label", datetime=100)
    assert task["datetime"] == 100
    assert client.save_task(501, 2, PAYLOAD, "label") == task
    assert client.collect_task(2, tags="label") == [task]
    assert client.collect_task(2) == [task]
    assert client.read_task(999, wait=1) is None
    assert client.read_response(999) is None
    assert client.collect_report() == []


@pytest.mark.parametrize("headers,status", [
    ({}, 406),
    ({"Accept": "text/json"}, 406),
    ({"Accept": "text/json", "Accept-Language": "ru"}, 404),
])
def test_bad_headers_and_route(api, headers, status):
    """Отсутствующие заголовки и неизвестный маршрут."""
    client, _, _ = api
    request = Request(client.base_url + "/unknown", headers=headers)
    with pytest.raises(HTTPError) as error:
        urlopen(request, timeout=2)
    assert error.value.code == status


def test_bad_parameters(api):
    """Ошибочные поля и конфликт UID возвращают HTTP 400."""
    client, _, _ = api
    client.save_task(601, 1, PAYLOAD)
    calls = [
        lambda: client.save_task(602, 99, PAYLOAD),
        lambda: client.save_task(601, 1, SECOND),
        lambda: client._request("GET", "/api/read/member"),
        lambda: client.read_task(601, wait=6),
        lambda: client._request("GET", "/api/read/task", uid="bad"),
    ]
    for call in calls:
        with pytest.raises(HTTPError) as error:
            call()
        assert error.value.code == 400
