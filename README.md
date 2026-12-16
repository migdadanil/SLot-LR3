# SLot — ЛР №3

Отдельный учебный модуль учёта количества оборудования. Не заменяет Django SLot из ЛР1/ЛР2, не использует его SQLite и не переносит пользователей/бронирования. Реализован по архитектуре методички: FastAPI + FastAPI + PostgreSQL.

## Запуск (macOS)

Открыть Docker Desktop, затем терминал в папке с `compose.yaml`:

```bash
cp .env.example .env
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

`.env` — локальный учебный пароль. При необходимости поменять до первого запуска; используйте буквы, цифры и дефис (URL подключения). Не публикуйте `.env` или вывод `docker compose config` с паролем. Если .env уже есть, не перезаписывайте его при повторном запуске.

Открыть http://localhost:8000/docs — Swagger UI (ресурсы интерфейса могут требовать интернет); сами API работают локально. http://localhost:8000/api/items — JSON, первоначально пустой. http://localhost:8000/api/status — состояние цепочки.

## Архитектура

```text
Клиент -> localhost:8000 -> gateway:8000 -> catalog:8000 -> db:5432
                             FastAPI         FastAPI       PostgreSQL 17
                                                            |
                                                          pgdata
```

Публичен только gateway. У catalog и db нет ports. DNS Compose разрешает имена сервисов. Два Dockerfile отдельно собирают Python-образы. База создаёт таблицу items при первом запуске catalog. Для хранения — именованный том pgdata. SQL-параметры передаются отдельно от SQL. Валидация на двух API и CHECK в БД. Количество ограничено диапазоном INTEGER PostgreSQL. Кэш ответов не используется, чтобы отключение catalog всегда обнаруживалось.

## Проверка вручную (macOS)

```bash
curl -i http://localhost:8000/healthz
curl -i http://localhost:8000/api/items
curl -i -X POST http://localhost:8000/api/items -H 'Content-Type: application/json' -d '{"name":"Проектор","quantity":3}'
```

Подставьте полученный id вместо 1:

```bash
curl -i -X PATCH http://localhost:8000/api/items/1 -H 'Content-Type: application/json' -d '{"quantity":7}'
curl -i 'http://localhost:8000/api/items?min_quantity=5'
curl -i -X POST http://localhost:8000/api/items -H 'Content-Type: application/json' -d '{"name":"Ноутбук","quantity":-1}'
curl -i -X PATCH http://localhost:8000/api/items/0 -H 'Content-Type: application/json' -d '{"quantity":7}'
curl -i 'http://localhost:8000/api/items?min_quantity=-1'
docker compose exec gateway python -c "import urllib.request; print(urllib.request.urlopen('http://catalog:8000/items').status)"
docker compose stop catalog
curl -i http://localhost:8000/api/items
curl -i http://localhost:8000/api/status
curl -i http://localhost:8000/healthz
docker compose logs --tail=50 gateway
docker compose start catalog
# Дождаться готовности catalog (docker compose ps), затем:
curl -i http://localhost:8000/api/items
docker compose restart gateway
docker compose down
docker compose up -d
# После готовности сервисов:
curl -i http://localhost:8000/api/items
```

Ожидаемые коды: GET 200, POST 201, PATCH 200, неизвестный ID 404, отрицательное количество/фильтр 422, отключённый catalog 503. Gateway /healthz при отключённом catalog остаётся 200, /api/status — 503. После down/up запись должна остаться. Не использовать down -v.

## Проверка всех 12 пунктов

```bash
python3 scripts/verify.py
```

Скрипт использует реальный Docker Compose и HTTP; останавливает catalog, затем весь **этот** проект и поднимает снова. Запись для проверки остаётся в БД. Запускайте только в учебном окружении. Не удаляет том. Печатает PASS только после успешной проверки. Локальные тесты gateway с MockTransport (не проверяют настоящую БД): `python -m pytest -q tests` после установки gateway/requirements.txt и pytest в виртуальное окружение.

## Что изменять на защите

- Только перезапустить шлюз: `docker compose restart gateway`.
- После правки Python: `docker compose up --build -d`.
- Пересобрать только шлюз: `docker compose up --build -d --no-deps gateway`.
- Последняя строка логов: `docker compose logs --tail=1 gateway`.
- PATCH и фильтрация реализованы в обоих main.py; SQL выполняется только в catalog/main.py.
- Тайм-аут HTTP 5 секунд, ошибки транспорта/тайм-аута — 503, некорректный JSON от catalog — 502. В логах не печатаются строки подключения и исключения с секретами.
