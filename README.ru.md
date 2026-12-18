<div align="center">

<p>
  <a href="README.md">English</a> · <b>Русский</b>
</p>

<h1>Stars Access</h1>

Self-hosted бот для продажи подписок на закрытые Telegram-каналы и VIP-пакеты за Telegram Stars.
Работает на Python 3.12, aiogram 3 и SQLite WAL, готов к запуску в Docker.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![aiogram](https://img.shields.io/badge/aiogram-3.34-2CA5E0?style=flat-square&logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white)](compose.yaml)
[![Tests](https://img.shields.io/badge/tests-98_passed-2ea44f?style=flat-square)](#тесты)
[![License](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)

<img src="docs/preview/overview.png" alt="Карточка Stars Access" width="820" />

</div>

## О проекте

Stars Access продаёт доступ в приватные Telegram-каналы и VIP-пакеты через Telegram Stars (`XTR`). Всё работает в одном inline-сообщении без Mini App, внешней БД и брокера очередей.

Несколько владельцев (`OWNER_IDS`) управляют каналами, тарифами, экранами, промокодами, рассылками, авто-дожимами и бэкапами базы прямо из `/admin`.

## Возможности

| Возможность | Подробности |
|---|---|
| **Оплата Telegram Stars (`XTR`)** | Чекаут в чате для отдельных каналов и VIP-пакетов, проверка `pre_checkout_query`, идемпотентная выдача, возврат Stars в 1 клик (`refundStarPayment`) |
| **Inline-интерфейс** | Навигация в одном сообщении с переключением текст/фото/видео/GIF, цветные кнопки Bot API 9.4 и кастомные иконки `TgAndroidIcons` с фоллбэком |
| **8 языков** | Встроенные `EN` (по умолчанию), `RU`, `ES`, `DE`, `FR`, `PT`, `ID` и RTL `AR`. Автоопределение по `language_code`, ручной выбор через `/lang` |
| **Батч-перевод** | Переводит экраны, карточки каналов, пакеты и кнопки сразу на 7 остальных языков одним JSON-запросом в DeepSeek, проверяет HTML/`<tg-emoji>`/`{переменные}` и при ошибке откатывается по языкам на DeepL / Google Translate |
| **Контроль доступа** | Персональные join-request ссылки на 15 минут, авто-одобрение оплаченных заявок, отказ неоплаченным, напоминание за 24 часа и исключение после окончания срока |
| **Промокоды и рефералка** | Скидки в `%` и `⭐`, атомарная 100%-бесплатная активация, пробные дни, `?start=ref_<id>` со скидкой другу и бонусными днями рефереру |
| **Авто-дожимы** | Напоминания по брошенным оплатам (2ч) и возврат истёкших подписчиков (3д) с опциональной личной скидкой на 1 использование и статистикой возвратов за 30 дней |
| **Статистика и CSV** | Разделы за `сегодня`, `7д`, `30д` и `всё время` (выручка Stars/USD, воронка, продукты, языки, UTM/рефералы, промокоды) и экспорт UTF-8 CSV |
| **WAL-бэкапы** | Онлайн-снимки SQLite (`connection.backup()` → `.sqlite3.gz`) в личку всем владельцам по расписанию или кнопкой + локальная ротация 7 копий |

## Панель владельца (`/admin`)

Отправьте `/admin` в личку бота с любого аккаунта из `OWNER_IDS`:

- **Каналы и VIP-пакеты:** добавление пересылкой поста или по ID `-100...`, проверка прав администратора (`can_invite_users` + `can_restrict_members`), настройка тарифов и локализация на 8 языков с живым превью.
- **Редактор интерфейса:** настройка всех 18 экранов (HTML, премиум-эмодзи, медиа под каждый язык, URL-кнопки) и 17 системных кнопок (текст, иконка, цвет).
- **Подписчики и возвраты:** поиск по ID или `@username`, ручная выдача/продление/отзыв доступа, возвраты Stars по стабильному SQLite `rowid`.
- **Рассылки:** сегменты `всем`, `активным`, `истёкшим`, `без покупок`, по языку или каналу с обработкой флуд-лимитов и учётом заблокировавших бота.
- **Автоматика:** настройки задержек/скидок дожима, расписание бэкапов (`12ч`, `24ч`, `3д`, `7д`) и ручная отправка копии БД.

Премиум-эмодзи в тексте и на кнопках требуют Telegram Premium у владельца бота (или Fragment-юзернейм). Если Telegram их отклонит, `bot/rich.py` автоматически переключится на обычные эмодзи.

## Схема работы

```text
/start -> каталог -> карточка (+ промо) -> счёт Stars (XTR) -> pre_checkout -> оплачено
                                                                                  |
   напоминание 24ч <-- подписка <-- авто-одобрение заявки <-- ссылка 15 мин <----+
        |
     истекла -> исключение -> дожим через 3д (личный промокод -10%)
```

```mermaid
flowchart LR
    subgraph Telegram
        U["Пользователи · 8 яз."]
        O["Владельцы · /admin"]
        CH["Приватные каналы"]
    end

    subgraph Core
        R["Роутеры aiogram 3<br/>user · payments · admin · access"]
        DB[("SQLite WAL<br/>BEGIN IMMEDIATE")]
        AUTO["Фоновый цикл<br/>истечения · напоминания · дожимы · бэкап"]
    end

    subgraph External
        AI["DeepSeek API<br/>DeepL · Google фоллбэк"]
        STARS["Telegram Stars XTR"]
    end

    U <--> R
    O <--> R
    R <--> DB
    R <--> STARS
    R --> CH
    O -->|перевод| AI
    AUTO <--> DB
    AUTO -->|дожимы и напоминания| U
    AUTO -->|бэкап .sqlite3.gz| O
    AUTO -->|контроль доступа| CH
```

## Быстрый старт

1. Получите токен у [@BotFather](https://t.me/BotFather) и добавьте бота администратором в приватные каналы с правами **Пригласительные ссылки** и **Блокировка пользователей**.
2. Скопируйте и заполните `.env`:

```bash
cp .env.example .env
```

Укажите `BOT_TOKEN` и `OWNER_IDS` (опционально `DEEPSEEK_API_KEY`).

3. Запуск в Docker Compose:

```bash
docker compose up -d --build
docker compose logs -f bot
```

База SQLite и `.sqlite3.gz` бэкапы хранятся в томе `bot_data` (`/app/data`).

Либо локально через venv:

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## Команды и диплинки

| Команда / ссылка | Кто | Назначение |
|---|---|---|
| `/start` | Пользователи | Главный экран |
| `/catalog` | Пользователи | Каналы и VIP-пакеты |
| `/subs` | Пользователи | Активные подписки, свежие ссылки, продление |
| `/lang` | Пользователи | Выбор языка (8 языков) |
| `/help` | Пользователи | Локализованный FAQ |
| `/cancel` | Все | Отмена текущего ввода |
| `/admin` | Владельцы | Панель управления (только в ЛС) |
| `?start=ref_<id>` | Пользователи | Реферальный переход |
| `?start=promo_<CODE>` | Пользователи | Авто-применение скидки или триала |
| `?start=ch_<chat_id>` | Пользователи | Прямой переход в карточку канала |
| `?start=bd_<bundle_id>` | Пользователи | Прямой переход в карточку VIP-пакета |
| `?start=<utm_tag>` | Пользователи | Метка источника для аналитики |

## Переменные окружения

| Переменная | Обяз. | По умолчанию | Назначение |
|---|:---:|---|---|
| `BOT_TOKEN` | Да | - | Токен от BotFather |
| `OWNER_IDS` | Да | - | ID владельцев через запятую или пробел (`OWNER_ID` тоже работает) |
| `DATABASE_PATH` | Нет | `data/bot.sqlite3` | Путь к SQLite (WAL включается автоматически) |
| `DEEPSEEK_API_KEY` | Нет | - | Ключ DeepSeek для батч-перевода |
| `DEEPSEEK_MODEL` | Нет | `deepseek-chat` | Переопределение модели |
| `DEEPSEEK_BASE_URL` | Нет | `https://api.deepseek.com` | Переопределение URL |
| `DEEPL_API_KEY` | Нет | - | Опциональный фоллбэк DeepL |
| `LOG_LEVEL` | Нет | `INFO` | Уровень логирования Python |

## Надёжность и безопасность

- Явные транзакции `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` (`Store._tx()`) в режиме SQLite WAL (`busy_timeout=5000`, `foreign_keys=ON`).
- Атомарное списание промокода через `try_redeem_promo()` до выдачи бесплатного доступа; идемпотентная обработка Stars по `telegram_payment_charge_id`.
- Возвраты привязаны к неизменяемому SQLite `rowid`, а не к индексу списка.
- Все хендлеры, FSM-состояния и коллбэки админки проверяют ЛС + `OWNER_IDS`; цикл истечений никогда не исключает владельцев.
- Экспорт CSV экранирует формулы (`=`, `+`, `-`, `@`); бэкапы делаются через онлайн-API `connection.backup()`.

## Тесты

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

98 тестов в 6 модулях прогоняются автоматически в [GitHub Actions](.github/workflows/ci.yml):
- `tests/test_e2e_user_payments.py`: 42 E2E-теста через полный Dispatcher (8 языков, сток EN, диплинки, медиа, гонки промокодов, оплата Stars, рефералка, заявки).
- `tests/test_e2e_admin_security.py`: 15 E2E-тестов (мульти-владелец, изоляция групп и обычных юзеров, локализация, возвраты, рассылки, CSV, фаззинг коллбэков).
- `tests/test_automation.py`: авто-дожимы, личные промокоды, конверсии, целостность `.sqlite3.gz`, локальная ротация.
- `tests/test_features.py`, `tests/test_admin.py`, `tests/test_access.py`: миграции, валидация и фоллбэк DeepSeek, RTL/HTML, ссылки, проверка каналов.

## Структура

```text
main.py                        Точка входа, polling, фоновый цикл и автоматика
bot/
  access.py                    Join-request ссылки, одобрение, напоминания, исключение
  admin.py                     Каналы, VIP-пакеты и локализация на 8 языков
  admin_custom.py              18 экранов, медиа, URL-кнопки, 17 системных кнопок
  admin_ops.py                 Статистика, CSV, подписчики, возвраты, промо, рассылки, бэкапы
  analytics.py                 Аналитика выручки, воронки, языков, UTM и экспорт CSV
  automation.py                Авто-дожимы и расписание WAL-бэкапов
  i18n.py                      8 языков и автоопределение локали (сток EN)
  icons.py                     Каталог ID премиум-эмодзи TgAndroidIcons
  owners.py                    Парсер и нормализатор списка владельцев
  payments.py                  Чекаут Stars, pre-checkout и реферальные бонусы
  rich.py                      Хелперы HTML/медиа/кнопок с фоллбэком Bot API 9.4
  store.py                     SQLite WAL, миграции и онлайн-бэкап
  translator.py                Батч-переводчик DeepSeek + DeepL / Google
  ui.py                        Сборка экранов и превью в админке
  user.py                      Навигация, диплинки, промокоды и смена языка
compose.yaml, Dockerfile       Сборка контейнера под непривилегированным пользователем
pyproject.toml                 Метаданные, pytest и ruff
```

## Лицензия

[MIT](LICENSE)
