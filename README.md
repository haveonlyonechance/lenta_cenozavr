Парсер каталога [lenta.com](https://lenta.com/) на Go с обходом Qrator anti-bot.

## Архитектура

Гибрид: **patchright** (Python, для Qrator challenge) + **bogdanfinn/tls-client** (Go, для API через прокси).

```
┌──────────────────┐                ┌────────────────────────────┐
│ challenge_solver │ ──cookies────► │ lenta-go/cmd/parser        │
│   (Python +      │                │  ├─ tls-client (Chrome131) │
│    patchright)   │                │  ├─ proxy-pool (round-robin) │
│                  │                │  └─ catalog API клиент      │
└──────────────────┘                └────────────────────────────┘
   реальный Chrome                       чистый Go, через прокси
   1 раз / 5.5 часов                     постоянная работа
```

## Почему гибрид, а не чистый Go

В ТЗ было указано "Реализация на языке golang". Я начал с попытки решить всё на Go, но не получилось обойти Qrator. По убыванию пройденного пути:

1. **Полный статический реверс шифра.** Декомпилировал `qauth.js` (227KB), идентифицировал шифр (MD5 + repeating-XOR + PoW), сделал byte-for-byte воспроизведение payload. **Не сработало**: текущий Qrator отправляет 41-полевой payload с anti-debug stack traces типа `TypeError: ... at qauth.js:1:207318` - column number зависит от per-load обфусцированного скрипта, hardcode-реверс инвалидируется на следующей загрузке. Также GPU-fingerprint (canvas/WebGL hashes) и Navigator dump со source-strings нативных функций - требуется V8 + точная версия Chrome.

2. **`chromedp`** с базовыми anti-detection флагами (`disable-blink-features=AutomationControlled` и т.п.). **Не сработало**: Qrator детектит, не выдаёт `qrator_jsid` за 60 сек таймаута.

3. **`go-rod/rod` + `go-rod/stealth`** (community stealth-патчи). **Не сработало**: тот же таймаут.

4. **`patchright`** (Python) - единственный вариант что прошёл. Patchright делает binary-level патчи Chromium, аналогов на Go я найти не смог.

Если в команде есть проверенный stealth-стек на Go - `challenge_solver.py` подменяется одним файлом (`internal/solver/`), без изменений в API-клиенте и output-слое.

## Как все работает

1. **Решает Qrator challenge** через subprocess `challenge_solver.py` (patchright) -> получает `qrator_jsid` cookie + полный набор session cookies
2. **Сообщает API выбранный магазин** через `POST /api-gateway/v1/delivery/mode/set`.
3. **Тянет каталог** через `POST /api-gateway/v1/catalog/items` с пагинацией.
4. **Сохраняет** результат в JSON и CSV (`output/lenta_cat{ID}_{timestamp}.{json,csv}`).

Cookie `qrator_jsid` живёт 5.5 часов, так что Chrome поднимается редко.

## Зависимости

- **Go ≥ 1.22** - для парсера
- **Python ≥ 3.11** + venv с `patchright` - для challenge_solver
- **Google Chrome** установлен в системе (patchright использует его как backend)

## Установка

```pwsh
# Python зависимости (venv)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
patchright install chrome    # установит/найдёт Chrome

# Go зависимости
cd lenta-go
go mod download
```

## Запуск

```pwsh
cd lenta-go

# Минимум 2 категории
go run ./cmd/parser -categories=777,755

# Запуск с прокси
go run ./cmd/parser -categories=777 -proxies=..\proxies.txt

# Опции
go run ./cmd/parser --help
```

### Флаги

| Флаг             | Дефолт     | Описание                                            |
| ---------------- | ---------- | --------------------------------------------------- |
| `-categories`    | (required) | comma-separated ID категорий, например `777,755`    |
| `-store-id`      | `3149`     | Lenta store ID (3149 = ТК124 в Москве)              |
| `-proxies`       | (нет)      | путь к `proxies.txt` (по строке на прокси)          |
| `-out-dir`       | `output`   | куда писать JSON/CSV                                |
| `-headless`      | `false`    | Chrome headless mode (менее устойчив против Qrator) |
| `-limit`         | `40`       | размер страницы                                     |
| `-max-items`     | `0`        | стоп после N товаров на категорию (0 = без лимита)  |
| `-python`        | auto       | путь к python (по умолчанию ищет `.venv`)           |
| `-solver-script` | auto       | путь к `challenge_solver.py`                        |

### Примеры категорий

| ID | Категория | Slug |
|---|---|---|
| 754 | Колбаса, сосиски (родительская) | kolbasa-sosiski-754 |
| 777 | Сосиски, сардельки | sosiski-sardelki |
| 755 | Вареная колбаса | varenaya-kolbasa |
| 759 | Варено-копчёная | vareno-kopchenaya |
| 782 | Сырокопчёная | syrokopchenaya |

Полный список можно получить через `GET /api-gateway/v1/catalog/categories`, реализация в парсер добавляется просто.

## Формат прокси

`proxies.txt`, по одному прокси на строку:

```
http://user:pass@host:port
socks5://host:port
host:port           # схема http:// добавится автоматически
```

Round-robin распределение между challenge_solver'ом и API-клиентом.

## Структура проекта

```
lenta_cenozavr/
├── README.md                       — этот файл
├── requirements.txt                — Python deps
├── challenge_solver.py             — Python wrapper над patchright (Qrator solver)
├── solver_proto.py                 — research-артефакт: реверс шифра Qrator (MD5+XOR+PoW)
├── recon_out/                      — research-материалы
│   ├── qrator-reverse.md           — отчёт по исследованию Qrator
│   ├── qauth.js                    — оригинальный обфусцированный qauth.js Qrator
│   ├── qauth_decoded.js            — деобфусцированный (synchrony + custom @babel/traverse replacer)
│   └── ref_payload_decoded_v2.json — расшифрованный 41-полевой эталонный payload
└── lenta-go/                       — Go-парсер
    ├── cmd/parser/main.go          — entrypoint
    └── internal/
        ├── solver/subprocess.go    — вызов challenge_solver.py
        ├── api/{lenta,types}.go    — клиент API на bogdanfinn/tls-client
        ├── proxy/pool.go           — round-robin proxy pool
        └── store/output.go         — выгрузка JSON+CSV
```


Это первый production-парсер, который пишу на Go, основной опыт в парсинг у меня на Python. Go изучал в основном под бэкенд, поэтому общие особенности языка знаю, но в специфике стелс-автоматизации и сетевого тулинга глубже не копал. Архитектурные решения в этом тестовом это - компромисс под сроки.

Где при большем времени / опыте копнул бы глубже:

- **Альтернативный stealth для `chromedp`/`rod`** - override 30+ navigator props, plugins, mimeTypes, chrome.app, permissions API (полный набор как в puppeteer-extra-stealth). Возможно, удалось бы обойтись без Python в гибриде.
- **Worker pool на `tls-client`** с round-robin по проксям и cookie warehouse (Redis или файл) с TTL-проверкой `qrator_jsid`. Сейчас реализация sequential, для масштабирования нужно дорабатывать.
- **Retry-middleware** с exponential backoff на 4xx/5xx и автоматической ротацией прокси на ошибках.

Не стал тащить всё в тестовое т.к приоритет был показать reverse engineering и работающий e2e, а не закрыть все production-кейсы.
