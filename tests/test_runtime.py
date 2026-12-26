"""Проверка исключительных случаев CLI и управляющих циклов."""

import subprocess
from unittest.mock import Mock

import pytest

from src import cli, server, worker
from src.computation import calculate, process_file
from src.model import DataModel, SQLiteRepository


@pytest.mark.parametrize("payload", [
    {}, {"numbers": []}, {"numbers": "bad"}, {"numbers": [True]},
])
def test_invalid_payload(payload):
    """Входные данные должны быть непустым массивом чисел."""
    with pytest.raises(ValueError):
        calculate(payload)


def test_cli_main(tmp_path, capsys):
    """Проверить коды возврата и stdout/stderr CLI."""
    valid = tmp_path / "valid.json"
    valid.write_text('{"numbers":[3,4]}', encoding="utf-8")
    assert cli.main([str(valid)]) == 0
    assert '"sum": 7' in capsys.readouterr().out
    invalid = tmp_path / "invalid.json"
    invalid.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        process_file(invalid)
    assert cli.main([str(invalid)]) == 1
    assert "Ошибка" in capsys.readouterr().err
    assert cli.main([str(tmp_path / "missing.json")]) == 1


@pytest.mark.parametrize("error", [
    OSError("no process"), subprocess.TimeoutExpired("cli", 15),
])
def test_worker_cli_error(monkeypatch, error):
    """Сбой запуска или тайм-аут не теряют статус task."""
    monkeypatch.setattr(worker.subprocess, "run", Mock(side_effect=error))
    output, status, failure = worker.run_cli("{}")
    assert output == "" and status == "failed" and failure


def test_worker_cycle(monkeypatch, tmp_path):
    """Выполнить непустую очередь, затем дождаться пустой."""
    model = DataModel(SQLiteRepository(tmp_path / "worker.db"))
    model.save_member(1, "127.0.0.1", "ru")
    model.save_task(1, 1, '{"numbers":[2]}')
    sleeper = Mock(side_effect=KeyboardInterrupt)
    monkeypatch.setattr(worker, "sleep", sleeper)
    with pytest.raises(KeyboardInterrupt):
        worker.run_forever(model, 0.1)
    sleeper.assert_called_once_with(0.1)
    assert model.read_task(1)["completed"] == 1


def test_worker_main(monkeypatch, tmp_path):
    """Запуск worker, штатное прерывание и валидация N."""
    args = ["--db", str(tmp_path / "worker.db")]
    monkeypatch.setattr(worker, "run_forever",
                        Mock(side_effect=KeyboardInterrupt))
    worker.main(args)
    with pytest.raises(SystemExit):
        worker.main(args + ["--interval", "0"])


@pytest.mark.parametrize("no_worker", [True, False])
def test_server_main(monkeypatch, tmp_path, no_worker):
    """Проверить запуск сервера, завершение и аргументы worker."""
    http = Mock(server_port=8888)
    http.serve_forever.side_effect = KeyboardInterrupt
    process = Mock()
    monkeypatch.setattr(server, "make_server", Mock(return_value=http))
    popen = Mock(return_value=process)
    monkeypatch.setattr(server.subprocess, "Popen", popen)
    args = ["--db", str(tmp_path / "data" / "server.db"), "-N", "2"]
    if no_worker:
        args.append("--no-worker")
    server.main(args)
    http.server_close.assert_called_once()
    if no_worker:
        popen.assert_not_called()
    else:
        assert popen.call_args.args[0][-2:] == ["--interval", "2.0"]
        process.terminate.assert_called_once()
        process.wait.assert_called_once()
    with pytest.raises(SystemExit):
        server.main(["--interval", "-1"])


def test_module_entrypoints(monkeypatch, tmp_path):
    """Проверить точки входа python -m всех трёх модулей."""
    import http.server
    import runpy
    import sys
    import time

    payload = tmp_path / "input.json"
    payload.write_text('{"numbers":[2,4]}', encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["src.cli", str(payload)])
    monkeypatch.delitem(sys.modules, "src.cli", raising=False)
    with pytest.raises(SystemExit) as result:
        runpy.run_module("src.cli", run_name="__main__")
    assert result.value.code == 0
    monkeypatch.setattr(time, "sleep", Mock(side_effect=KeyboardInterrupt))
    db = str(tmp_path / "entry.db")
    monkeypatch.setattr(sys, "argv", ["src.worker", "--db", db])
    monkeypatch.delitem(sys.modules, "src.worker", raising=False)
    runpy.run_module("src.worker", run_name="__main__")
    fake_http = Mock(server_port=8888)
    fake_http.serve_forever.side_effect = KeyboardInterrupt
    monkeypatch.setattr(http.server, "ThreadingHTTPServer",
                        Mock(return_value=fake_http))
    monkeypatch.setattr(sys, "argv",
                        ["src.server", "--db", db, "--no-worker"])
    monkeypatch.delitem(sys.modules, "src.server", raising=False)
    runpy.run_module("src.server", run_name="__main__")
    fake_http.server_close.assert_called_once()
