# Smart Expense Bot 🤖💸

Telegram-бот для автоматизованого обліку особистих витрат. Надсилаєте фото або
PDF-чек — бот розпізнає суму, магазин і категорію, зберігає витрату та будує
наочну аналітику з круговими діаграмами.

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![aiogram](https://img.shields.io/badge/aiogram-3.x-2AABEE?logo=telegram&logoColor=white)](https://aiogram.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)](https://www.sqlalchemy.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](https://github.com/NepTun127-create/smart-expense-bot/actions)

---

## Що вміє бот

### Спринт 1 — Реєстрація та прийом чеків
- 🧾 **Реєстрація через `/start`** — автоматичне створення/оновлення запису в
  таблиці `users` (`telegram_id`, `username`, `full_name`) та зручне меню
  українською мовою.
- 📷 **Прийом фото чеків** (JPEG, PNG) та **PDF-квитанцій** (Monobank, Приват24,
  фіскальні чеки, скановані PDF).

### Спринт 2 — Гібридне розпізнавання (OCR + Vision LLM)
- 🧠 **Гібридне розпізнавання** — текст із цифрових PDF читається напряму через
  `pdfplumber`; фото та скановані PDF обробляє OpenRouter Vision LLM
  (`pdf2image` + `json-repair` для відновлення відповіді).
- 🛡 **Надійний FSM-fallback** — якщо немає `OPENROUTER_API_KEY`, стався таймаут
  або модель повернула невалідний JSON, бот не падає, а переводить користувача
  в ручне введення суми.
- 🔢 **Сувора валідація сум** — підтримка роздільників `.` і `,`, точність до
  копійок, відхилення нуля, від'ємних чисел і тексту.

### Спринт 3 — Аналітика та історія
- 📊 **Аналітика за періодами** — текстові зведення (тиждень / місяць / весь час)
  та кругова діаграма `matplotlib` (бекенд `Agg`).
- 🕓 **Історія витрат** — перегляд останніх записів і видалення помилкових.
- 🔤 **Нормалізація даних** — очищення категорій від емодзі та зайвих пробілів,
  автозаповнення дати витрати.
- 🛡 **Захист від подвійного кліку** — ідемпотентні callback-хендлери без
  дублікатів витрат.

---

## Технологічний стек

| Сфера | Технології |
| --- | --- |
| Мова | Python 3.11+ |
| Бот-фреймворк | aiogram 3.x (async, FSM, роутери, middleware) |
| ORM + БД | SQLAlchemy 2.0 Async + PostgreSQL 16 + asyncpg |
| OCR / Vision | pdfplumber · pdf2image · Pillow · OpenRouter API · json-repair |
| Аналітика | matplotlib (бекенд `Agg`) |
| Конфігурація | pydantic-settings · python-dotenv |
| Тестування | pytest · pytest-asyncio · aiosqlite · ruff |
| Інфраструктура | Docker · Docker Compose · GitHub Actions |

---

## Структура проєкту

```
smart-expense-bot/
├── src/
│   ├── bot/            # Хендлери, клавіатури, FSM-стани, middleware
│   │   ├── handlers/   # start, receipts, analytics
│   │   ├── keyboards/  # reply та inline-клавіатури
│   │   └── middlewares/# ін'єкція сесії БД
│   ├── db/             # ORM-моделі (users → receipts → expenses), сесія
│   ├── services/       # OCR, витрати, аналітика
│   ├── utils/          # парсинг сум, нормалізація категорій
│   ├── config.py       # налаштування (pydantic-settings)
│   └── main.py         # точка входу
├── tests/              # unit- та інтеграційні тести (pytest)
├── docs/               # технічна документація
├── .github/            # CI-пайплайн, шаблон PR, CODEOWNERS
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── requirements-dev.txt
└── pytest.ini
```

---

## Швидкий запуск

### Варіант 1 — Docker Compose (рекомендовано)

**Передумови:** Docker + Docker Compose v2.

```bash
# 1. Клонуємо репозиторій
git clone https://github.com/NepTun127-create/smart-expense-bot.git
cd smart-expense-bot

# 2. Налаштовуємо змінні оточення
cp .env.example .env
#    → заповніть BOT_TOKEN та (опційно) OPENROUTER_API_KEY

# 3. Збираємо та запускаємо (PostgreSQL + бот)
docker compose up -d --build

# 4. Перевіряємо логи
docker compose logs -f bot
```

### Варіант 2 — Локальний запуск

**Передумови:** Python 3.11+, Docker (для PostgreSQL).

```bash
# 1. Створюємо віртуальне середовище
python -m venv .venv
source .venv/bin/activate

# 2. Встановлюємо залежності
pip install -r requirements.txt

# 3. Налаштовуємо .env
cp .env.example .env

# 4. Запускаємо PostgreSQL
docker compose up -d postgres

# 5. Запускаємо бота
python -m src.main
```

---

## Змінні оточення (`.env`)

| Змінна | Обов'язкова | Опис | Приклад |
| --- | --- | --- | --- |
| `BOT_TOKEN` | Так | Токен Telegram-бота від @BotFather | `1234567890:AA...` |
| `DB_URL` | Так | Рядок підключення PostgreSQL (asyncpg) | `postgresql+asyncpg://postgres:postgres@localhost:5432/smart_expense` |
| `LOG_LEVEL` | Ні | Рівень логування | `INFO` |
| `LOCALE` | Ні | Локалізація інтерфейсу | `uk` |
| `POSTGRES_USER` | Так* | Користувач PostgreSQL (для Compose) | `postgres` |
| `POSTGRES_PASSWORD` | Так* | Пароль PostgreSQL (для Compose) | `postgres` |
| `POSTGRES_DB` | Так* | Назва бази даних | `smart_expense` |
| `OPENROUTER_API_KEY` | Ні | Ключ OpenRouter (порожній — fallback) | `sk-or-...` |
| `OPENROUTER_MODEL` | Ні | Модель Vision LLM | `nvidia/nemotron-3.5-super-vl:free` |
| `OPENROUTER_BASE_URL` | Ні | Базовий URL OpenRouter API | `https://openrouter.ai/api/v1` |

\* — потрібні лише для запуску через Docker Compose.

---

## Запуск тестів

```bash
# Встановлення dev-залежностей
pip install -r requirements-dev.txt

# Запуск усіх тестів
pytest -v

# Лінтер
ruff check src/ tests/
```

Тести не потребують реального PostgreSQL чи OpenRouter: використовуються
in-memory SQLite (`aiosqlite`) та моки.

---

## Документація

| Документ | Опис |
| --- | --- |
| [docs/TECHNICAL_OVERVIEW.md](docs/TECHNICAL_OVERVIEW.md) | Технічний опис: стек, архітектура, модель даних |
| [docs/USE_CASES.md](docs/USE_CASES.md) | Специфікація Use Cases (UC-01 … UC-07) |
| [docs/DEPLOYMENT_STAGING.md](docs/DEPLOYMENT_STAGING.md) | Розгортання на staging, CI-пайплайн, діаграма |

---

## Чесно про статус

Це **MVP**, створений у межах навчального/портфоліо-проєкту. Код виконує
основну задачу — облік витрат із розпізнаванням чеків, — але є куди рости:

- **Alembic-міграції** — зараз схема створюється через `Base.metadata.create_all`.
- **Redis для FSM** — замінити `MemoryStorage` на персистентне сховище станів.
- **Мультивалютність** — підтримка кількох валют.

PR і пропозиції — вітаються.
