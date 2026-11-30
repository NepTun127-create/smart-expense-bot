# Smart Expense Bot — Розгортання на Staging

Покрокова інструкція розгортання застосунку на staging-сервері через
Docker Compose, опис CI-пайплайну та діаграма розгортання.

---

## 1. Передумови

- Сервер з ОС Linux (Ubuntu 22.04+ / Debian 12+).
- Встановлені **Docker** (≥ 24) та **Docker Compose** (v2).
- Доступ до репозиторію GitHub.
- Токен Telegram-бота від **@BotFather**.
- (Опційно) API-ключ **OpenRouter** для розпізнавання фото/сканів.

---

## 2. Покрокове розгортання

### 2.1. Клонування репозиторію

```bash
git clone https://github.com/NepTun127-create/smart-expense-bot.git
cd smart-expense-bot
```

### 2.2. Налаштування змінних оточення

```bash
cp .env.example .env
```

Відредагуйте `.env` та заповніть реальні значення:

```ini
BOT_TOKEN=1234567890:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<сильний-пароль>
POSTGRES_DB=smart_expense
OPENROUTER_API_KEY=<ваш-ключ>   # можна залишити порожнім — увімкнеться fallback
```

> **Важливо:** `DB_URL` усередині контейнера перевизначається автоматично
> (див. `docker-compose.yml`) на `postgresql+asyncpg://...@postgres:5432/...`,
> тому в `.env` його можна не змінювати для Docker-розгортання.

### 2.3. Збірка та запуск

```bash
docker compose up -d --build
```

Перевірка стану контейнерів:

```bash
docker compose ps
docker compose logs -f bot
```

Очікуваний результат: контейнер `smart-expense-db` переходить у стан
`healthy`, після чого стартує `smart-expense-bot` (завдяки
`depends_on: condition: service_healthy`).

### 2.4. Перевірка працездатності

1. Відкрийте бота в Telegram.
2. Надішліть `/start` — має з'явитися головне меню.
3. Надішліть тестовий чек (фото або PDF).

### 2.5. Оновлення та зупинка

```bash
# Оновлення до нової версії
git pull
docker compose up -d --build

# Зупинка (без видалення даних)
docker compose down

# Повна зупинка з видаленням томів (обережно!)
docker compose down -v
```

---

## 3. CI-пайплайн (GitHub Actions)

Файл: `.github/workflows/ci.yml`.

Пайплайн запускається на `push` та `pull_request` у гілку `main`:

1. **Checkout** — отримання коду.
2. **Setup Python 3.11** — встановлення інтерпретатора.
3. **Install deps** — `requirements.txt` + `requirements-dev.txt`.
4. **Lint** — `ruff check src/ tests/`.
5. **Test** — `pytest -v`.

Пайплайн не потребує реального PostgreSQL чи OpenRouter: тести використовують
in-memory SQLite та моки.

---

## 4. Діаграма розгортання

```mermaid
flowchart TB
    subgraph Dev["Розробник"]
        DEV[Розробник]
    end

    subgraph GH["GitHub"]
        REPO[Репозиторій smart-expense-bot]
        CI[GitHub Actions CI<br/>lint + pytest]
        PR[Pull Request + Code Review]
    end

    subgraph Staging["Staging-контур (Docker Compose)"]
        BOT[Контейнер bot<br/>aiogram + OCR + matplotlib]
        DB[(Контейнер postgres:16<br/>PostgreSQL)]
        VOL[(Volume postgres_data)]
    end

    TG[Telegram API]
    OR[OpenRouter Vision LLM]

    DEV -->|push / PR| REPO
    REPO --> CI
    CI -->|зелений статус| PR
    PR -->|merge у main| REPO
    REPO -->|git pull + docker compose up| Staging

    BOT -->|long-polling| TG
    BOT -->|Vision LLM| OR
    BOT -->|asyncpg| DB
    DB --> VOL

    TG -->|повідомлення| DEV
```

---

## 5. Змінні оточення

| Змінна | Обов'язкова | Опис |
| --- | --- | --- |
| `BOT_TOKEN` | Так | Токен Telegram-бота |
| `DB_URL` | Так | Рядок підключення PostgreSQL (asyncpg) |
| `POSTGRES_USER` | Так | Користувач PostgreSQL |
| `POSTGRES_PASSWORD` | Так | Пароль PostgreSQL |
| `POSTGRES_DB` | Так | Назва бази даних |
| `LOG_LEVEL` | Ні | Рівень логування (за замовч. `INFO`) |
| `LOCALE` | Ні | Локалізація (за замовч. `uk`) |
| `OPENROUTER_API_KEY` | Ні | Ключ OpenRouter (порожній — fallback) |
| `OPENROUTER_MODEL` | Ні | Модель Vision LLM |
| `OPENROUTER_BASE_URL` | Ні | Базовий URL OpenRouter API |
