"""Extensive sales, funnel, cohort, language, UTM, and CSV analytics styled with TgAndroidIcons."""
from __future__ import annotations

import csv
import html
import io
import time
from datetime import UTC, datetime
from typing import Any

from . import icons as ic
from .i18n import LANGUAGE_NAMES, LANGUAGES, format_date
from .store import Store

PERIODS: tuple[str, ...] = ("today", "7d", "30d", "all")
PERIOD_LABELS: dict[str, str] = {
    "today": "Сегодня",
    "7d": "7 дней",
    "30d": "30 дней",
    "all": "Всё время",
}


def period_since(period: str, now: int | None = None) -> int:
    now = int(time.time()) if now is None else int(now)
    if period == "today":
        dt = datetime.fromtimestamp(now, UTC)
        return int(datetime(dt.year, dt.month, dt.day, tzinfo=UTC).timestamp())
    if period == "7d":
        return now - 7 * 86400
    if period == "30d":
        return now - 30 * 86400
    return 0


def _pct(part: float, whole: float) -> str:
    if not whole:
        return "0%"
    return f"{(part / whole) * 100:.1f}%"


def overview_data(store: Store, period: str = "all", now: int | None = None) -> dict[str, Any]:
    now = int(time.time()) if now is None else int(now)
    since = period_since(period, now)
    rate = store.get_float_setting("stars_usd_rate", 0.013)

    with store._lock:
        conn = store._connection
        gross_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt,
                   COALESCE(SUM(stars), 0) AS stars,
                   COALESCE(SUM(discount_stars), 0) AS discounts,
                   COALESCE(SUM(CASE WHEN is_renewal = 1 THEN 1 ELSE 0 END), 0) AS renewals,
                   COUNT(DISTINCT user_id) AS buyers
            FROM payments WHERE paid_at >= ?
            """,
            (since,),
        ).fetchone()
        refund_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(stars), 0) AS stars
            FROM payments WHERE paid_at >= ? AND refunded_at IS NOT NULL
            """,
            (since,),
        ).fetchone()
        net_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt,
                   COALESCE(SUM(stars), 0) AS stars,
                   COUNT(DISTINCT user_id) AS buyers
            FROM payments WHERE paid_at >= ? AND refunded_at IS NULL
            """,
            (since,),
        ).fetchone()

        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        new_users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE created_at >= ?", (since,)
        ).fetchone()[0]
        blocked_users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE is_blocked = 1"
        ).fetchone()[0]
        dau = conn.execute(
            "SELECT COUNT(*) FROM users WHERE last_seen >= ?", (now - 86400,)
        ).fetchone()[0]
        wau = conn.execute(
            "SELECT COUNT(*) FROM users WHERE last_seen >= ?", (now - 7 * 86400,)
        ).fetchone()[0]
        mau = conn.execute(
            "SELECT COUNT(*) FROM users WHERE last_seen >= ?", (now - 30 * 86400,)
        ).fetchone()[0]

        active_subs = conn.execute(
            "SELECT COUNT(*) FROM subscriptions WHERE expires_at > ?", (now,)
        ).fetchone()[0]
        active_subscribers = conn.execute(
            "SELECT COUNT(DISTINCT user_id) FROM subscriptions WHERE expires_at > ?", (now,)
        ).fetchone()[0]
        expiring_24h = conn.execute(
            "SELECT COUNT(*) FROM subscriptions WHERE expires_at > ? AND expires_at <= ?",
            (now, now + 86400),
        ).fetchone()[0]
        expiring_7d = conn.execute(
            "SELECT COUNT(*) FROM subscriptions WHERE expires_at > ? AND expires_at <= ?",
            (now, now + 7 * 86400),
        ).fetchone()[0]
        abandoned_orders = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE created_at >= ? AND status = 'pending'", (since,)
        ).fetchone()[0]

    net_payments = int(net_row["cnt"])
    net_stars = int(net_row["stars"])
    net_buyers = int(net_row["buyers"])
    gross_payments = int(gross_row["cnt"])
    renewals = int(gross_row["renewals"])
    first_purchases = max(0, gross_payments - renewals)
    avg_check = round(net_stars / net_payments, 1) if net_payments else 0.0
    arppu = round(net_stars / net_buyers, 1) if net_buyers else 0.0
    user_base = int(new_users if period != "all" else total_users)
    arpu = round(net_stars / user_base, 2) if user_base else 0.0

    return {
        "period": period,
        "gross_payments": gross_payments,
        "gross_stars": int(gross_row["stars"]),
        "net_payments": net_payments,
        "net_stars": net_stars,
        "net_usd": round(net_stars * rate, 2),
        "refund_count": int(refund_row["cnt"]),
        "refund_stars": int(refund_row["stars"]),
        "discounts_stars": int(gross_row["discounts"]),
        "first_purchases": first_purchases,
        "renewals": renewals,
        "buyers": net_buyers,
        "avg_check": avg_check,
        "arppu": arppu,
        "arpu": arpu,
        "total_users": int(total_users),
        "new_users": int(new_users),
        "blocked_users": int(blocked_users),
        "dau": int(dau),
        "wau": int(wau),
        "mau": int(mau),
        "active_subs": int(active_subs),
        "active_subscribers": int(active_subscribers),
        "expiring_24h": int(expiring_24h),
        "expiring_7d": int(expiring_7d),
        "abandoned_orders": int(abandoned_orders),
    }


def render_overview(store: Store, period: str = "all", now: int | None = None) -> str:
    d = overview_data(store, period, now)
    label = PERIOD_LABELS.get(period, period)
    base_users = d["new_users"] if period != "all" else d["total_users"]
    return (
        f"{ic.BAR_CHART} <b>Обзор статистики · {label}</b>\n\n"
        f"{ic.MONEY} <b>Финансы</b>\n"
        f"<blockquote>"
        f"• Чистая выручка: <b>{d['net_stars']} ⭐</b> (~${d['net_usd']:.2f})\n"
        f"• Оплат: <b>{d['net_payments']}</b> (новых: {d['first_purchases']} / продлений: {d['renewals']})\n"
        f"• Повторные покупки: <b>{_pct(d['renewals'], d['gross_payments'])}</b>\n"
        f"• Ср. чек: <b>{d['avg_check']} ⭐</b> | ARPPU: <b>{d['arppu']} ⭐</b> | ARPU: <b>{d['arpu']} ⭐</b>\n"
        f"• Конверсия в покупку: <b>{_pct(d['buyers'], base_users)}</b>\n"
        f"• Скидки: <b>{d['discounts_stars']} ⭐</b> | Возвраты: <b>{d['refund_count']}</b> ({d['refund_stars']} ⭐)\n"
        f"• Неоплаченных чекаутов: <b>{d['abandoned_orders']}</b>"
        f"</blockquote>\n\n"
        f"{ic.USERS} <b>Аудитория</b>\n"
        f"<blockquote>"
        f"• Всего пользователей: <b>{d['total_users']}</b> (новых: +{d['new_users']})\n"
        f"• DAU / WAU / MAU: <b>{d['dau']}</b> / <b>{d['wau']}</b> / <b>{d['mau']}</b>\n"
        f"• Заблокировали бота: <b>{d['blocked_users']}</b>"
        f"</blockquote>\n\n"
        f"{ic.KEY} <b>Подписки (сейчас)</b>\n"
        f"<blockquote>"
        f"• Активных: <b>{d['active_subs']}</b> (уникальных: {d['active_subscribers']})\n"
        f"• Истекают за 24ч / 7д: <b>{d['expiring_24h']}</b> / <b>{d['expiring_7d']}</b>"
        f"</blockquote>"
    )


def funnel_data(store: Store, period: str = "30d", now: int | None = None) -> list[tuple[str, str, int]]:
    since = period_since(period, now)
    steps: list[tuple[str, tuple[str, ...]]] = [
        ("start", ("start",)),
        ("catalog", ("catalog",)),
        ("view", ("view_channel", "view_bundle")),
        ("checkout", ("checkout",)),
        ("paid", ("paid",)),
        ("joined", ("joined",)),
    ]
    labels = {
        "start": "1. Запуск (/start)",
        "catalog": "2. Открыли каталог",
        "view": "3. Открыли канал/VIP",
        "checkout": "4. Открыли оплату",
        "paid": "5. Оплатили",
        "joined": "6. Вступили в канал",
    }
    results: list[tuple[str, str, int]] = []
    with store._lock:
        conn = store._connection
        for key, ev_names in steps:
            placeholders = ",".join("?" for _ in ev_names)
            count = conn.execute(
                f"SELECT COUNT(DISTINCT user_id) FROM events WHERE event IN ({placeholders}) AND created_at >= ?",
                [*ev_names, since],
            ).fetchone()[0]
            if key == "paid" and count == 0:
                count = conn.execute(
                    "SELECT COUNT(DISTINCT user_id) FROM payments WHERE paid_at >= ? AND refunded_at IS NULL",
                    (since,),
                ).fetchone()[0]
            results.append((key, labels[key], int(count)))
    return results


def render_funnel(store: Store, period: str = "30d", now: int | None = None) -> str:
    rows = funnel_data(store, period, now)
    label = PERIOD_LABELS.get(period, period)
    body: list[str] = []
    first_count = rows[0][2] if rows else 0
    prev_count = 0
    for idx, (_key, title, count) in enumerate(rows):
        if idx == 0:
            body.append(f"{title}: <b>{count}</b>")
        else:
            step_cr = _pct(count, prev_count)
            total_cr = _pct(count, first_count)
            body.append(f"{title}: <b>{count}</b> ({step_cr} · от старта {total_cr})")
        prev_count = count
    return (
        f"{ic.LINE_CHART} <b>Воронка конверсии · {label}</b>\n\n"
        f"<blockquote>" + "\n".join(body) + "</blockquote>\n\n"
        "<i>Учитываются уникальные пользователи на каждом шаге за период.</i>"
    )


def render_products(store: Store, period: str = "all", now: int | None = None) -> str:
    now = int(time.time()) if now is None else int(now)
    since = period_since(period, now)
    label = PERIOD_LABELS.get(period, period)
    channels = {c.chat_id: c for c in store.channels(include_hidden=True)}
    bundles = {b.id: b for b in store.bundles(include_hidden=True)}

    with store._lock:
        conn = store._connection
        total_stars = conn.execute(
            "SELECT COALESCE(SUM(stars), 0) FROM payments WHERE paid_at >= ? AND refunded_at IS NULL",
            (since,),
        ).fetchone()[0]
        ch_rows = conn.execute(
            """
            SELECT chat_id, COUNT(*) AS cnt, COALESCE(SUM(stars), 0) AS stars
            FROM payments
            WHERE bundle_id IS NULL AND paid_at >= ? AND refunded_at IS NULL
            GROUP BY chat_id
            ORDER BY stars DESC
            """,
            (since,),
        ).fetchall()
        bd_rows = conn.execute(
            """
            SELECT bundle_id, COUNT(*) AS cnt, COALESCE(SUM(stars), 0) AS stars
            FROM payments
            WHERE bundle_id IS NOT NULL AND paid_at >= ? AND refunded_at IS NULL
            GROUP BY bundle_id
            ORDER BY stars DESC
            """,
            (since,),
        ).fetchall()
        tariff_rows = conn.execute(
            """
            SELECT days, COUNT(*) AS cnt, COALESCE(SUM(stars), 0) AS stars
            FROM payments
            WHERE paid_at >= ? AND refunded_at IS NULL
            GROUP BY days
            ORDER BY cnt DESC, stars DESC
            LIMIT 6
            """,
            (since,),
        ).fetchall()
        active_by_ch = {
            int(r["chat_id"]): int(r["cnt"])
            for r in conn.execute(
                "SELECT chat_id, COUNT(*) AS cnt FROM subscriptions WHERE expires_at > ? GROUP BY chat_id",
                (now,),
            ).fetchall()
        }

    lines = [f"{ic.CHANNEL} <b>Каналы, VIP-пакеты и тарифы · {label}</b>\n"]
    ch_lines: list[str] = []
    if not ch_rows and not channels:
        ch_lines.append("• Нет данных")
    else:
        seen: set[int] = set()
        for r in ch_rows:
            cid = int(r["chat_id"])
            seen.add(cid)
            title = html.escape(channels[cid].title) if cid in channels else str(cid)
            act = active_by_ch.get(cid, 0)
            ch_lines.append(
                f"• <b>{title}</b>: {r['stars']} ⭐ ({_pct(r['stars'], total_stars)}) · "
                f"{r['cnt']} опл. · акт. {act}"
            )
        for cid, ch in channels.items():
            if cid not in seen:
                act = active_by_ch.get(cid, 0)
                ch_lines.append(f"• {html.escape(ch.title)}: 0 ⭐ · 0 опл. · акт. {act}")
    lines.append("<b>Каналы:</b>\n<blockquote>" + "\n".join(ch_lines) + "</blockquote>")

    if bd_rows or bundles:
        bd_lines: list[str] = []
        seen_b: set[int] = set()
        for r in bd_rows:
            bid = int(r["bundle_id"])
            seen_b.add(bid)
            title = html.escape(bundles[bid].title) if bid in bundles else f"VIP #{bid}"
            bd_lines.append(
                f"• <b>{title}</b>: {r['stars']} ⭐ ({_pct(r['stars'], total_stars)}) · {r['cnt']} опл."
            )
        for bid, b in bundles.items():
            if bid not in seen_b:
                bd_lines.append(f"• {html.escape(b.title)}: 0 ⭐ · 0 опл.")
        lines.append(f"\n{ic.VIP} <b>VIP-пакеты:</b>\n<blockquote>" + "\n".join(bd_lines) + "</blockquote>")

    t_lines = [
        f"• {r['days']} дн.: <b>{r['cnt']}</b> опл. — {r['stars']} ⭐"
        for r in tariff_rows
    ] or ["• Нет оплат за период"]
    lines.append(f"\n{ic.CARD} <b>Топ тарифов:</b>\n<blockquote>" + "\n".join(t_lines) + "</blockquote>")
    return "\n".join(lines)


def render_languages(store: Store, period: str = "all", now: int | None = None) -> str:
    since = period_since(period, now)
    label = PERIOD_LABELS.get(period, period)
    with store._lock:
        conn = store._connection
        user_rows = {
            str(r["lang"]): int(r["cnt"])
            for r in conn.execute(
                "SELECT lang, COUNT(*) AS cnt FROM users WHERE created_at >= ? GROUP BY lang",
                (since,),
            ).fetchall()
        }
        pay_rows = {
            str(r["lang"]): (int(r["buyers"]), int(r["stars"]))
            for r in conn.execute(
                """
                SELECT COALESCE(p.lang, u.lang, 'en') AS lang,
                       COUNT(DISTINCT p.user_id) AS buyers,
                       COALESCE(SUM(p.stars), 0) AS stars
                FROM payments p
                LEFT JOIN users u ON u.user_id = p.user_id
                WHERE p.paid_at >= ? AND p.refunded_at IS NULL
                GROUP BY COALESCE(p.lang, u.lang, 'en')
                """,
                (since,),
            ).fetchall()
        }

    total_users = sum(user_rows.values())
    rows: list[str] = []
    for lang in LANGUAGES:
        u_cnt = user_rows.get(lang, 0)
        buyers, stars = pay_rows.get(lang, (0, 0))
        rows.append(
            f"• {LANGUAGE_NAMES[lang]}: <b>{u_cnt}</b> ({_pct(u_cnt, total_users)}) · "
            f"пок. {buyers} ({_pct(buyers, u_cnt)}) · <b>{stars} ⭐</b>"
        )
    return f"{ic.GLOBE} <b>Статистика по языкам · {label}</b>\n\n<blockquote>" + "\n".join(rows) + "</blockquote>"


def render_utm_and_referrals(store: Store, period: str = "all", now: int | None = None) -> str:
    since = period_since(period, now)
    label = PERIOD_LABELS.get(period, period)
    with store._lock:
        conn = store._connection
        utm_rows = conn.execute(
            """
            SELECT COALESCE(u.utm_source, '(органика)') AS src,
                   COUNT(DISTINCT u.user_id) AS users,
                   COUNT(DISTINCT CASE WHEN p.refunded_at IS NULL THEN p.user_id END) AS buyers,
                   COALESCE(SUM(CASE WHEN p.refunded_at IS NULL THEN p.stars ELSE 0 END), 0) AS stars
            FROM users u
            LEFT JOIN payments p ON p.user_id = u.user_id AND p.paid_at >= ?
            WHERE u.created_at >= ?
            GROUP BY COALESCE(u.utm_source, '(органика)')
            ORDER BY stars DESC, users DESC
            LIMIT 10
            """,
            (since, since),
        ).fetchall()

        ref_invited = conn.execute(
            "SELECT COUNT(*) FROM referrals WHERE created_at >= ?", (since,)
        ).fetchone()[0]
        ref_rewarded = conn.execute(
            "SELECT COUNT(*) FROM referrals WHERE rewarded_at IS NOT NULL AND created_at >= ?",
            (since,),
        ).fetchone()[0]
        ref_days = conn.execute(
            "SELECT COALESCE(SUM(reward_days), 0) FROM referrals WHERE created_at >= ?",
            (since,),
        ).fetchone()[0]
        top_refs = conn.execute(
            """
            SELECT r.referrer_id, u.username, u.first_name,
                   COUNT(*) AS invited,
                   SUM(CASE WHEN r.rewarded_at IS NOT NULL THEN 1 ELSE 0 END) AS buyers
            FROM referrals r
            LEFT JOIN users u ON u.user_id = r.referrer_id
            WHERE r.created_at >= ?
            GROUP BY r.referrer_id
            ORDER BY buyers DESC, invited DESC
            LIMIT 5
            """,
            (since,),
        ).fetchall()

    utm_lines: list[str] = []
    if not utm_rows:
        utm_lines.append("• Нет данных")
    else:
        for r in utm_rows:
            src = html.escape(str(r["src"]))
            users_cnt = int(r["users"])
            buyers_cnt = int(r["buyers"])
            stars_val = int(r["stars"])
            arpu = round(stars_val / users_cnt, 1) if users_cnt else 0.0
            utm_lines.append(
                f"• <code>{src}</code>: {users_cnt} юз. → {buyers_cnt} пок. "
                f"({_pct(buyers_cnt, users_cnt)}) · <b>{stars_val} ⭐</b> (ARPU {arpu})"
            )

    ref_lines = [
        (
            f"• Приглашено: <b>{ref_invited}</b> · Оплатили: <b>{ref_rewarded}</b> "
            f"({_pct(ref_rewarded, ref_invited)}) · Выдано: <b>{ref_days} дн.</b>"
        )
    ]
    for r in top_refs:
        name = (
            f"@{r['username']}"
            if r["username"]
            else html.escape(str(r["first_name"] or r["referrer_id"]))
        )
        ref_lines.append(f"• {name} (<code>{r['referrer_id']}</code>): {r['invited']} пригл. / {r['buyers']} пок.")

    return (
        f"{ic.NETWORK} <b>UTM-источники и Рефералы · {label}</b>\n\n"
        f"<b>Источники трафика (?start=метка):</b>\n<blockquote>" + "\n".join(utm_lines) + "</blockquote>\n\n"
        f"{ic.USER_PLUS} <b>Реферальная программа:</b>\n<blockquote>" + "\n".join(ref_lines) + "</blockquote>"
    )


def render_promo_stats(store: Store, period: str = "all", now: int | None = None) -> str:
    since = period_since(period, now)
    label = PERIOD_LABELS.get(period, period)
    with store._lock:
        conn = store._connection
        total_codes = conn.execute("SELECT COUNT(*) FROM promocodes").fetchone()[0]
        active_codes = conn.execute("SELECT COUNT(*) FROM promocodes WHERE enabled = 1").fetchone()[0]
        redemptions = conn.execute(
            "SELECT COUNT(*) FROM promo_redemptions WHERE redeemed_at >= ?", (since,)
        ).fetchone()[0]
        discounts = conn.execute(
            "SELECT COALESCE(SUM(discount_stars), 0) FROM payments WHERE paid_at >= ? AND refunded_at IS NULL",
            (since,),
        ).fetchone()[0]
        top_codes = conn.execute(
            """
            SELECT pr.code, COUNT(*) AS uses, p.kind, p.value
            FROM promo_redemptions pr
            LEFT JOIN promocodes p ON p.code = pr.code
            WHERE pr.redeemed_at >= ?
            GROUP BY pr.code
            ORDER BY uses DESC
            LIMIT 8
            """,
            (since,),
        ).fetchall()

    summary = (
        f"• Всего кодов: <b>{total_codes}</b> (активных: {active_codes})\n"
        f"• Активаций за период: <b>{redemptions}</b>\n"
        f"• Сумма скидок: <b>{discounts} ⭐</b>"
    )
    parts = [f"{ic.TAG} <b>Статистика промокодов · {label}</b>\n\n<blockquote>{summary}</blockquote>"]
    if top_codes:
        top_lines = []
        for r in top_codes:
            kind_str = {"percent": f"{r['value']}%", "stars": f"{r['value']} ⭐", "trial": f"{r['value']} дн."}.get(
                str(r["kind"]), ""
            )
            top_lines.append(f"• <code>{html.escape(str(r['code']))}</code> ({kind_str}): <b>{r['uses']}</b> исп.")
        parts.append("\n<b>Популярные промокоды:</b>\n<blockquote>" + "\n".join(top_lines) + "</blockquote>")
    return "\n".join(parts)


# ------------------------------------------------------------------
# CSV Exporters (UTF-8 with BOM for clean Excel Cyrillic support)
# ------------------------------------------------------------------


def _csv_safe(value: Any) -> Any:
    """Neutralize spreadsheet formula prefixes (=, +, -, @, tab, CR) on untrusted strings."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_payments_csv(store: Store) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "charge_id",
            "paid_at_utc",
            "user_id",
            "username",
            "chat_id",
            "bundle_id",
            "days",
            "stars",
            "discount_stars",
            "promo_code",
            "is_renewal",
            "utm_source",
            "lang",
            "refunded_at_utc",
        ]
    )
    with store._lock:
        rows = store._connection.execute(
            """
            SELECT p.*, u.username FROM payments p
            LEFT JOIN users u ON u.user_id = p.user_id
            ORDER BY p.paid_at DESC
            """
        ).fetchall()
    for r in rows:
        writer.writerow(
            [
                r["telegram_charge_id"],
                format_date(int(r["paid_at"]), "en"),
                r["user_id"],
                _csv_safe(r["username"] or ""),
                r["chat_id"],
                r["bundle_id"] or "",
                r["days"],
                r["stars"],
                r["discount_stars"] or 0,
                _csv_safe(r["promo_code"] or ""),
                int(bool(r["is_renewal"])),
                _csv_safe(r["utm_source"] or ""),
                r["lang"] or "",
                format_date(int(r["refunded_at"]), "en") if r["refunded_at"] else "",
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def export_users_csv(store: Store, now: int | None = None) -> bytes:
    now = int(time.time()) if now is None else int(now)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "user_id",
            "username",
            "first_name",
            "lang",
            "tg_language_code",
            "utm_source",
            "referrer_id",
            "created_at_utc",
            "last_seen_utc",
            "active_subs",
            "total_payments",
            "total_stars",
            "is_blocked",
        ]
    )
    with store._lock:
        rows = store._connection.execute(
            """
            SELECT u.*,
                   (SELECT COUNT(*) FROM subscriptions s WHERE s.user_id = u.user_id AND s.expires_at > ?) AS active_subs,
                   (SELECT COUNT(*) FROM payments p WHERE p.user_id = u.user_id AND p.refunded_at IS NULL) AS total_payments,
                   (SELECT COALESCE(SUM(p.stars), 0) FROM payments p WHERE p.user_id = u.user_id AND p.refunded_at IS NULL) AS total_stars
            FROM users u
            ORDER BY u.created_at DESC
            """,
            (now,),
        ).fetchall()
    for r in rows:
        writer.writerow(
            [
                r["user_id"],
                _csv_safe(r["username"] or ""),
                _csv_safe(r["first_name"] or ""),
                r["lang"] or "",
                r["language_code"] or "",
                _csv_safe(r["utm_source"] or ""),
                r["referrer_id"] or "",
                format_date(int(r["created_at"] or r["last_seen"]), "en"),
                format_date(int(r["last_seen"]), "en"),
                r["active_subs"],
                r["total_payments"],
                r["total_stars"],
                int(bool(r["is_blocked"])),
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
