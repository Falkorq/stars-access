<div align="center">

<p>
  <b>English</b> · <a href="README.ru.md">Русский</a>
</p>

<h1>Stars Access</h1>

Self-hosted Telegram Stars subscription bot for private channels and VIP bundles.
Runs on Python 3.12, aiogram 3, and SQLite WAL with Docker support.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![aiogram](https://img.shields.io/badge/aiogram-3.34-2CA5E0?style=flat-square&logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?style=flat-square&logo=docker&logoColor=white)](compose.yaml)
[![Tests](https://img.shields.io/badge/tests-101_passed-2ea44f?style=flat-square)](#tests)
[![License](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)

<img src="docs/preview/overview.png" alt="Stars Access cover card" width="820" />

</div>

## Overview

Stars Access manages paid access to private Telegram channels and multi-channel VIP bundles using Telegram Stars (`XTR`). Everything runs inside a single inline chat interface without a Mini App, external database, or message broker.

Multiple owners (`OWNER_IDS`) manage channels, tariffs, texts, promo codes, broadcasts, win-back nudges, and database backups directly from `/admin`.

## Features

| Feature | Details |
|---|---|
| **Telegram Stars (`XTR`)** | Native checkout for single channels and VIP bundles, `pre_checkout_query` checks, idempotent delivery, one-tap refunds via `refundStarPayment` |
| **Inline interface** | Single-message navigation with text/photo/video/GIF switching, Bot API 9.4 colored buttons, and `TgAndroidIcons` custom emoji with automatic fallback |
| **8 languages** | Built-in `EN` (default), `RU`, `ES`, `DE`, `FR`, `PT`, `ID`, and RTL `AR`. Auto-detected from Telegram `language_code`, switchable via `/lang` |
| **Batch translation** | Translates screens, channel cards, bundles, and button labels into the other 7 languages in one DeepSeek JSON request, validates HTML/`<tg-emoji>`/`{placeholders}`, and falls back per language to DeepL or Google Translate |
| **Join-request access** | 15-minute per-user `creates_join_request` links, automatic approval for paid users, decline for unpaid users, 24h expiry reminders, automatic kick on expiry |
| **Promos and referrals** | Percent and fixed-Star discounts, atomic 100%-free redemptions, free trials, `?start=ref_<id>` referrals with invitee discount and referrer bonus days |
| **Win-back nudges** | Configurable reminders for abandoned checkouts (default 2h) and expired subscribers (default 3d) with optional personal 1-use promo codes and 30-day conversion tracking |
| **Analytics and CSV** | Dashboard across `today`, `7d`, `30d`, and `all` (Stars/USD revenue, funnel, products, languages, UTM/referrals, promos) plus formula-safe UTF-8 CSV exports |
| **WAL backups** | Online SQLite `connection.backup()` snapshots compressed to `.sqlite3.gz`, sent to every owner's DM on schedule or on demand, plus 7-copy local rotation |

## Owner panel (`/admin`)

Send `/admin` in a private chat from any account listed in `OWNER_IDS`:

- **Channels and bundles:** add private channels by forwarding a post or sending `-100...`, check bot admin permissions (`can_invite_users` + `can_restrict_members`), edit tariffs and 8-language descriptions, preview cards live.
- **Screen and button editor:** customize all 18 screens (HTML, custom emoji, per-language photo/video/GIF, URL buttons) and 17 system buttons (text, custom emoji, color style).
- **Subscribers and refunds:** search by user ID or `@username`, grant/extend/revoke access, issue Stars refunds pinned to SQLite `rowid`.
- **Broadcasts:** target `all`, `active`, `expired`, `non_buyers`, a language, or a channel with rate-limit backoff and blocked-user tracking.
- **Automation:** configure win-back delays/discounts and backup schedules (`12h`, `24h`, `3d`, `7d`) or trigger an immediate backup.

Custom emoji in text and buttons require Telegram Premium on the bot owner account (or a Fragment collectible username). If Telegram rejects them, `bot/rich.py` falls back to standard emoji automatically.

## Flow

```text
/start -> catalog -> card (+ promo) -> Stars invoice (XTR) -> pre_checkout -> paid
                                                                                |
   24h reminder <-- active sub <-- auto-approve join request <-- 15m link <----+
        |
     expired -> auto-kick -> +3d win-back nudge (-10% personal code)
```

```mermaid
flowchart LR
    subgraph Telegram
        U["Users · 8 langs"]
        O["Owners · /admin"]
        CH["Private Channels"]
    end

    subgraph Core
        R["aiogram 3 Routers<br/>user · payments · admin · access"]
        DB[("SQLite WAL<br/>BEGIN IMMEDIATE")]
        AUTO["Background Loop<br/>expiry · reminders · win-back · backup"]
    end

    subgraph External
        AI["DeepSeek API<br/>DeepL · Google fallback"]
        STARS["Telegram Stars XTR"]
    end

    U <--> R
    O <--> R
    R <--> DB
    R <--> STARS
    R --> CH
    O -->|translate| AI
    AUTO <--> DB
    AUTO -->|nudges & reminders| U
    AUTO -->|.sqlite3.gz backup| O
    AUTO -->|expire / kick| CH
```

## Quick start

1. Get a token from [@BotFather](https://t.me/BotFather) and add the bot as administrator to your private channel(s) with **Invite users via link** and **Ban users** permissions.
2. Copy and edit `.env`:

```bash
cp .env.example .env
```

Set `BOT_TOKEN` and `OWNER_IDS` (optionally `DEEPSEEK_API_KEY`).

3. Run with Docker Compose:

```bash
docker compose up -d --build
docker compose logs -f bot
```

SQLite data and rolling `.sqlite3.gz` backups persist in the `bot_data` volume at `/app/data`.

Or run locally in a virtualenv:

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## Commands and deep links

| Command / Link | Who | Purpose |
|---|---|---|
| `/start` | Users | Home screen |
| `/catalog` | Users | Channels and VIP bundles |
| `/subs` | Users | Active plans, fresh invite links, renewal |
| `/lang` | Users | Switch language (8 languages) |
| `/help` | Users | Localized FAQ |
| `/cancel` | Everyone | Cancel active input state |
| `/admin` | Owners | Owner control panel (private chat only) |
| `?start=ref_<id>` | Users | Referral signup |
| `?start=promo_<CODE>` | Users | Auto-apply discount or trial promo |
| `?start=ch_<chat_id>` | Users | Open channel card directly |
| `?start=bd_<bundle_id>` | Users | Open VIP bundle card directly |
| `?start=<utm_tag>` | Users | Acquisition source tracking |

## Configuration

| Variable | Required | Default | Purpose |
|---|:---:|---|---|
| `BOT_TOKEN` | Yes | - | BotFather token |
| `OWNER_IDS` | Yes | - | Comma/space-separated owner IDs (`OWNER_ID` also supported) |
| `DATABASE_PATH` | No | `data/bot.sqlite3` | SQLite file path (WAL enabled automatically) |
| `DEEPSEEK_API_KEY` | No | - | DeepSeek key for batch JSON translation |
| `DEEPSEEK_MODEL` | No | `deepseek-chat` | Model override |
| `DEEPSEEK_BASE_URL` | No | `https://api.deepseek.com` | Base URL override |
| `DEEPL_API_KEY` | No | - | Optional DeepL fallback |
| `LOG_LEVEL` | No | `INFO` | Python logging level |

## Reliability and safety

- Explicit `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` transactions (`Store._tx()`) in SQLite WAL mode with `busy_timeout=5000` and `foreign_keys=ON`.
- Atomic promo redemption via `try_redeem_promo()` before granting 100%-free or trial access; idempotent Stars fulfillment keyed by `telegram_payment_charge_id`.
- Refunds pin payments to immutable SQLite `rowid`s instead of list indices.
- Every admin handler, FSM state, and callback checks private chat + `OWNER_IDS`; expiry sweeps skip owners.
- CSV export neutralizes spreadsheet formula prefixes (`=`, `+`, `-`, `@`); backups use SQLite's online `connection.backup()` API.

## Tests

```bash
pip install -r requirements-dev.txt
ruff check .
pytest -q
```

101 tests across 6 suites run automatically in [GitHub Actions](.github/workflows/ci.yml):
- `tests/test_e2e_user_payments.py`: 42 full-Dispatcher E2E tests (8 languages, EN default, deep links, media switching, promo races, Stars checkout, referrals, join requests, sweeps).
- `tests/test_e2e_admin_security.py`: 15 full-Dispatcher E2E tests (multi-owner access, group/non-owner isolation, 8-lang editing, refunds, broadcasts, CSV, callback fuzzing).
- `tests/test_automation.py`: win-back nudges, personal promo issuance, conversion stats, `.sqlite3.gz` integrity, local retention.
- `tests/test_features.py`, `tests/test_admin.py`, `tests/test_access.py`: legacy migrations, DeepSeek validation/fallback, RTL/HTML balance, invite links, channel inspection.

## Project layout

```text
main.py                        Entrypoint, polling, sweeper and automation loop
bot/
  access.py                    Join-request links, approval, reminders, expiry kick
  admin.py                     Channels, VIP bundles, 8-language localization
  admin_custom.py              18 screens, media, URL links, 17 buttons, custom emoji
  admin_ops.py                 Stats, CSV, subscribers, refunds, promos, broadcasts, backups
  analytics.py                 Revenue, funnel, language, UTM analytics and CSV export
  automation.py                Win-back nudges and scheduled WAL backups
  i18n.py                      8-language strings and locale detection (EN default)
  icons.py                     TgAndroidIcons custom emoji IDs
  owners.py                    Multi-owner ID parser
  payments.py                  Stars checkout, pre-checkout, referral rewards
  rich.py                      HTML/media/button helpers with Bot API 9.4 fallback
  store.py                     SQLite WAL store, migrations, online backup API
  translator.py                DeepSeek batch translator + DeepL / Google fallback
  ui.py                        Inline screen builders and admin previews
  user.py                      User navigation, deep links, promos, language switcher
compose.yaml, Dockerfile       Non-root container setup
pyproject.toml                 Package metadata, pytest and ruff config
```

## License

[MIT](LICENSE)
