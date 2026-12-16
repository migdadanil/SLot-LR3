#!/usr/bin/env python3
"""Проверяет 12 пунктов методички на реальных контейнерах. Том не удаляет."""
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:8000"


def compose(*args, quiet=False):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True,
                          stdout=subprocess.DEVNULL if quiet else None)


def request(path, method="GET", data=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=None if data is None else json.dumps(data).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, json.load(res)
    except urllib.error.HTTPError as err:
        return err.code, json.load(err)


def wait_ready():
    for _ in range(60):
        try:
            if request("/api/status")[0] == 200:
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError("Сервисы не готовы: проверьте docker compose logs")


def check(number, text, condition):
    if not condition:
        raise RuntimeError(f"FAIL {number}: {text}")
    print(f"PASS {number}: {text}", flush=True)


def main():
    compose("config", "--quiet")
    check(1, "compose config", True)
    compose("up", "-d", "--build")
    wait_ready()
    compose("ps")
    check(2, "сервисы готовы", request("/api/status")[0] == 200)
    check(3, "healthz 200", request("/healthz") == (200, {"status": "ok"}))
    code, items = request("/api/items")
    check(4, "GET массив", code == 200 and isinstance(items, list))
    name = "Проверка " + uuid.uuid4().hex[:8]
    code, created = request("/api/items", "POST", {"name": name, "quantity": 3})
    check(5, "POST 201", code == 201 and created["quantity"] == 3 and created in request("/api/items")[1])
    path = f"/api/items/{created['id']}"
    bad_name = name + " invalid"
    code, _ = request("/api/items", "POST", {"name": bad_name, "quantity": -1})
    check(6, "POST 422, запись не создана", code == 422 and all(i["name"] != bad_name for i in request("/api/items")[1]))
    code, updated = request(path, "PATCH", {"quantity": 7})
    check(7, "PATCH сохраняется", code == 200 and updated["quantity"] == 7 and updated in request("/api/items")[1]
          and request(path, "PATCH", {"quantity": -1})[0] == 422)
    check(8, "PATCH неизвестного ID 404", request("/api/items/0", "PATCH", {"quantity": 1})[0] == 404)
    code, filtered = request("/api/items?min_quantity=7")
    high_code, high = request("/api/items?min_quantity=8")
    check(9, "фильтр и валидация", code == 200 and updated in filtered and all(i["quantity"] >= 7 for i in filtered)
          and high_code == 200 and updated not in high and request("/api/items?min_quantity=-1")[0] == 422)
    compose("stop", "catalog")
    try:
        check(10, "catalog остановлен: 503, gateway healthz 200", request("/api/items")[0] == 503
              and request("/api/status")[0] == 503 and request("/healthz")[0] == 200)
        compose("logs", "--tail=15", "gateway")
    finally:
        compose("start", "catalog")
    wait_ready()
    check(11, "доступ восстановлен", updated in request("/api/items")[1])
    compose("down")
    compose("up", "-d")
    wait_ready()
    check(12, "данные сохранились", updated in request("/api/items")[1])
    print("Все 12 проверок пройдены. Тестовая запись сохранена:", updated)


if __name__ == "__main__":
    main()
