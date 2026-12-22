"""Falling Soul Shop • private chat only, no in-bot payments."""

from contextlib import ExitStack
import json
from pathlib import Path
import secrets
import hashlib
import html
import logging
import os
import re
import sqlite3
import time
import requests
import review
import miniapp
import sys
import menu_ui as ui
from menu_ui import button, row

BRAND = html.escape(os.getenv("STORE_NAME", "Falling Soul Shop")[:60])
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TOKEN")
DB = os.getenv("DB_PATH") or os.path.join(os.getenv("DATA_DIR") or ".", "store.sqlite3")
APP_URL = miniapp.configured_url(os.environ)
BANNER = Path(__file__).parent / "web" / "banner.jpg"
http = requests.Session()
OWNER_HASH = "6f262f25493e434013e14261c416e18871c1e05c328ade7e6c97f71385b44fd3"
PRODUCTS = {
    "plus": ("ChatGPT Plus", "chatgpt"),
    "bundle": ("ChatGPT Plus + Codex", "chatgpt"),
    "activation": ("Активация Codex", "codex"),
}


def admin(uid):
    return hashlib.sha256(str(uid).encode()).hexdigest() == OWNER_HASH


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY, lang TEXT DEFAULT 'ru',
        currency TEXT DEFAULT 'RUB', parent INTEGER, joined TEXT DEFAULT CURRENT_DATE);
    CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY, offset INTEGER);
    CREATE TABLE IF NOT EXISTS prefs(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS draft(uid INTEGER PRIMARY KEY, action TEXT, expires INTEGER);
    CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY, uid INTEGER, status TEXT, updated INTEGER);
    CREATE TABLE IF NOT EXISTS replies(id INTEGER PRIMARY KEY, tid INTEGER, sender INTEGER,
        body TEXT, photo TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS announcements(id INTEGER PRIMARY KEY, body TEXT, status TEXT);
    CREATE TABLE IF NOT EXISTS audience(aid INTEGER, uid INTEGER, PRIMARY KEY(aid,uid));
    CREATE TABLE IF NOT EXISTS muted(uid INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY, uid INTEGER, body TEXT, photo TEXT,
        tid INTEGER, aid INTEGER, status TEXT DEFAULT 'queued', retry INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS waiting ON queue(status,retry);
    CREATE TABLE IF NOT EXISTS links(mid INTEGER PRIMARY KEY, tid INTEGER);
    CREATE TABLE IF NOT EXISTS customer_links(uid INTEGER,mid INTEGER,PRIMARY KEY(uid,mid));
    CREATE TABLE IF NOT EXISTS processed(id INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS movements(id INTEGER PRIMARY KEY,customer INTEGER,target INTEGER,sku TEXT,delta INTEGER,qid INTEGER,stamp TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS totals ON movements(customer,sku);
    CREATE TABLE IF NOT EXISTS stock_labels(id INTEGER PRIMARY KEY,sku TEXT NOT NULL,label TEXT NOT NULL UNIQUE,used_by INTEGER);
    CREATE TABLE IF NOT EXISTS stock_details(unit INTEGER PRIMARY KEY,body TEXT NOT NULL);
    CREATE UNIQUE INDEX IF NOT EXISTS order_numbers ON stock_labels(upper(label)) WHERE label GLOB '[A-Z][0-9][0-9][0-9][0-9]';
    CREATE TEMP TABLE intake(actor INTEGER PRIMARY KEY,sku TEXT,expected INTEGER,initial INTEGER,items TEXT,expires INTEGER);
    CREATE INDEX IF NOT EXISTS available_labels ON stock_labels(sku,used_by,id);
    CREATE TABLE IF NOT EXISTS panel_notice(qid INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS staff(uid INTEGER PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS broadcast_owner(aid INTEGER PRIMARY KEY, actor INTEGER);
    CREATE TABLE IF NOT EXISTS staff_pending(actor INTEGER,token TEXT PRIMARY KEY,target INTEGER,sku TEXT,delta INTEGER,before_value INTEGER,payload TEXT,expires INTEGER);
    UPDATE queue SET status='unknown' WHERE status='sending';
    UPDATE queue SET body='' WHERE id IN (SELECT qid FROM movements WHERE sku!='') AND status!='queued';
    CREATE TABLE IF NOT EXISTS pending(token TEXT PRIMARY KEY);
    DELETE FROM pending;
    DELETE FROM staff_pending;

    """)
    return db


def pref(db, k, default=""):
    r = db.execute("SELECT v FROM prefs WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def put(db, k, v):
    db.execute("REPLACE INTO prefs VALUES(?,?)", (k, v))


def owner(db):
    value = int(pref(db, "owner", "0"))
    return value if admin(value) else None


def screen(title, note, *rows):
    return (
        f"<b>{html.escape(title)}</b>  ·  <i>{BRAND}</i>"
        + ("\n\n" + note if note else ""),
        list(rows),
    )


def paired(title, note, *rows):
    body, keys = screen(title, note, *rows)
    return body, ui.Grid(keys)


def waiting(db, uid, action):
    db.execute(
        "REPLACE INTO draft VALUES(?,?,?)", (uid, action, int(time.time()) + 1800)
    )


def enqueue(db, uid, body, tid=None, photo=None, aid=None):
    db.execute(
        "INSERT INTO queue(uid,body,photo,tid,aid) VALUES(?,?,?,?,?)",
        (uid, body, photo, tid, aid),
    )


def card(tid):
    return [
        [
            button("Ответить", "a:reply:" + str(tid), "primary"),
            button("Открыть №" + str(tid), "a:view:" + str(tid)),
        ]
    ]


def can_manage(db, uid):
    return admin(uid) or bool(
        db.execute("SELECT 1 FROM staff WHERE uid=?", (uid,)).fetchone()
    )


def accepted(db, uid, action, msg, bot):
    text = msg.get("text", "")
    raw = text if action is None else ""
    if admin(uid):
        put(db, "owner", str(uid))
    ref = re.fullmatch(r"/start ref_([0-9]{1,17})", raw)
    parent = int(ref[1]) if ref else None
    if (
        parent == uid
        or not db.execute("SELECT 1 FROM users WHERE uid=?", (parent,)).fetchone()
    ):
        parent = None
    db.execute("INSERT OR IGNORE INTO users(uid,parent) VALUES(?,?)", (uid, parent))
    user = db.execute("SELECT * FROM users WHERE uid=?", (uid,)).fetchone()

    def tr(ru, en):
        return ru if user["lang"] == "ru" else en

    home = row(tr("Назад · Меню", "Back · Menu"), "home")
    cancel = row(tr("Отмена", "Cancel"), "home")
    helpbtn = row(tr("Написать в поддержку", "Contact support"), "help", "primary")
    active = pref(db, "open") == "yes"
    draft = db.execute(
        "SELECT action FROM draft WHERE uid=? AND expires>?", (uid, int(time.time()))
    ).fetchone()
    db.execute("DELETE FROM draft WHERE uid=?", (uid,))
    typing = False
    if action is None:
        reply = msg.get("reply_to_message", {}).get("message_id")
        link = (
            db.execute("SELECT tid FROM links WHERE mid=?", (reply,)).fetchone()
            if admin(uid)
            else None
        )
        if raw == "/start admin" and can_manage(db, uid):
            action = "a:panel"
        elif raw in ("/start support", "/start profile"):
            action = raw.split()[1]
        elif raw.startswith("/"):
            action = {
                "/admin": "a:panel",
                "/app": "a:app",
                "/support": "help",
                "/help": "help",
                "/shop": "shop",
                "/privacy": "privacy",
                "/terms": "terms",
                "/prices": "prices",
                "/profile": "profile",
                "/balance": "balance",
                "/stop": "mute",
            }.get(raw.split()[0], "home")
        elif (
            not admin(uid)
            and reply
            and db.execute(
                "SELECT 1 FROM customer_links WHERE uid=? AND mid=?", (uid, reply)
            ).fetchone()
        ):
            action = "help"
            typing = True
        elif link or draft:
            action = "a:reply:" + str(link[0]) if link else draft[0]
            typing = True
        else:
            action = "home"
    db.execute("DELETE FROM intake WHERE expires<=?", (time.time(),))
    if not (typing and action == "a:m:batch"):
        db.execute("DELETE FROM intake WHERE actor=?", (uid,))
    if action.startswith("a:") and not can_manage(db, uid):
        return screen("403", tr("Нет доступа.", "Access denied."), home)
    if can_manage(db, uid) and not action.startswith(("a:m:ok:", "a:roles:ok:")):
        db.execute("DELETE FROM staff_pending WHERE actor=?", (uid,))
    if action in ("ru", "en"):
        db.execute("UPDATE users SET lang=? WHERE uid=?", (action, uid))
        action = "home"
    if action in ("mute", "unmute"):
        db.execute(
            (
                "INSERT OR IGNORE INTO muted VALUES(?)"
                if action == "mute"
                else "DELETE FROM muted WHERE uid=?"
            ),
            (uid,),
        )
        action = "profile"
    if action == "profile":
        muted = db.execute("SELECT 1 FROM muted WHERE uid=?", (uid,)).fetchone()
        switch = (
            row(tr("Включить объявления", "Enable announcements"), "unmute")
            if muted
            else row(tr("Отключить объявления", "Mute announcements"), "mute")
        )
        return paired(
            tr("Профиль", "Profile"),
            f"<blockquote>{tr('Баланс', 'Balance')}   <b>{money(total(db, uid))}</b>\nID   <code>{uid}</code></blockquote>\n{tr('С нами с', 'Joined')}   {user['joined']}",
            [
                button(tr("Каталог", "Catalog"), "shop"),
                button(tr("Цены и тарифы", "Prices"), "prices"),
            ],
            row(tr("Язык", "Language"), "lang"),
            switch,
            home,
        )
    if action == "ref":
        count = db.execute(
            "SELECT count(*) FROM users WHERE parent=?", (uid,)
        ).fetchone()[0]
        return screen(
            tr("Приглашения", "Invites"),
            tr("Друзей по вашей ссылке", "Friends invited")
            + f"   <b>{count}</b>\n\nhttps://t.me/{bot}?start=ref_{uid}",
            home,
        )
    if action in ("help", "support"):
        if can_manage(db, uid):
            return admin_page(db, uid, "a:panel", {}, False)
        if not typing:
            waiting(db, uid, "help")
            return screen(
                tr("Поддержка", "Support"),
                tr(
                    "Опишите вопрос одним сообщением. Можно приложить фото с подписью. Бот передаст обращение администратору. Не отправляйте пароли и коды входа.",
                    "Send a question or a photo with a caption. It will go to the administrator. Never send passwords or login codes.",
                ),
                cancel,
            )
        body = msg.get("text", msg.get("caption", "")).strip()
        photo = msg.get("photo", [{}])[-1].get("file_id")
        if not (body or photo) or len(body) > (800 if photo else 3500):
            waiting(db, uid, "help")
            return screen(
                tr("Поддержка", "Support"),
                tr(
                    "Нужен текст до 3500 знаков или фото с подписью до 800 знаков.",
                    "Send text up to 3500 characters or a photo with a caption up to 800.",
                ),
                cancel,
            )
        now = int(time.time())
        t = db.execute(
            "SELECT id FROM tickets WHERE uid=? AND status!='closed' ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        tid = (
            t[0]
            if t
            else db.execute(
                "INSERT INTO tickets(uid,status,updated) VALUES(?,'open',?)", (uid, now)
            ).lastrowid
        )
        db.execute("UPDATE tickets SET status='open',updated=? WHERE id=?", (now, tid))
        db.execute(
            "INSERT INTO replies(tid,sender,body,photo,created) VALUES(?,?,?,?,?)",
            (tid, uid, body, photo, now),
        )
        enqueue(
            db,
            owner(db),
            f"<b>Поддержка  /  №{tid}</b>\nID   <code>{uid}</code>\n\n"
            + html.escape(body),
            tid,
            photo,
        )
        return screen(
            tr("Обращение", "Ticket") + f" №{tid}",
            tr(
                "Вопрос принят. Ответ придёт в этот чат.",
                "Received. The reply will appear here.",
            ),
            helpbtn,
            home,
        )
    if action.startswith("a:"):
        return admin_page(db, uid, action, msg, typing)
    if action == "shop" or action.startswith(
        ("section:", "item:", "stars:", "qty:", "details:")
    ):
        ru = user["lang"] == "ru"
        key = action.partition(":")[2]
        sku, _, raw_qty = key.partition(":")
        if action.startswith(("item:", "qty:", "details:")) and sku in PRODUCTS:
            name, group = PRODUCTS[sku]
            if sku == "activation" and not ru:
                name = "Codex activation"
            n = total(db, 0, sku)
            unit = price_list(db)[sku]
            cap = review.LIMIT_KOPECKS // unit
            qty = (
                min(cap, max(1, int(raw_qty)))
                if re.fullmatch("[0-9]{1,6}", raw_qty)
                else 1
            )

            def pick(value):
                return f"item:{sku}:{min(cap,max(1,value))}"

            price = review.rub(unit * qty)
            catalog = tr("Каталог", "Catalog")
            path = ui.title(catalog, GROUPS[group], name)
            back_item = row(tr("Назад · К товару", "Back · Product"), pick(qty))
            if action.startswith("details:"):
                i = int(not ru)
                return "\n\n".join(
                    [
                        path,
                        review.DESCRIPTIONS[sku][i],
                        review.WARRANTY[i],
                        review.REFUND[i],
                    ]
                ), [helpbtn, back_item]
            if action.startswith("qty:"):
                values = sorted(
                    {
                        v
                        for v in (1, 2, 5, 10, 20, qty - 1, qty, qty + 1)
                        if 1 <= v <= cap
                    }
                )
                return path + " → " + ui.title(tr("Количество", "Quantity")), [
                    *[
                        row(
                            f"{v} " + tr("шт.", "units") + " · " + review.rub(v * unit),
                            pick(v),
                            "success" if v <= n else "danger",
                        )
                        for v in values
                    ],
                    back_item,
                ]
            stock = (
                tr("В наличии", "Available") + f" · {n}"
                if n
                else tr("Нет в наличии", "Sold out")
            )
            summary = (
                f"{path}\n\n{review.DESCRIPTIONS[sku][int(not ru)]}\n\n"
                f"<blockquote>{stock}\n{qty} × {review.rub(unit)}   ·   <b>{price}</b></blockquote>"
            )
            return summary, [
                row(
                    tr("Оплата недоступна", "Payment disabled") + " · " + price,
                    "pay:" + sku,
                    "danger",
                ),
                row(
                    tr("Количество", "Quantity") + f" · {qty} × {review.rub(unit)}",
                    f"qty:{sku}:{qty}",
                    "primary",
                ),
                row(
                    tr("Гарантия и возврат", "Warranty and returns"),
                    f"details:{sku}:{qty}",
                    "success" if n >= qty else "danger",
                ),
                row(tr("Баланс", "Balance") + " · " + money(total(db, uid)), "balance"),
                row(tr("Поддержка", "Support"), "help"),
                row(tr("Назад", "Back") + " · " + GROUPS[group], "section:" + group),
            ]
        if action.startswith("section:") and key in GROUPS:
            return ui.title(tr("Каталог", "Catalog"), GROUPS[key]), [
                *inventory(db, "item:", ru, key),
                row(tr("Назад · Меню", "Back · Menu"), "home"),
            ]
        path = ui.title(tr("Каталог", "Catalog"), tr("Все товары", "All products"))
        path += "\n" + tr("Гарантия магазина · 4 часа", "Store warranty · 4 hours")
        if not active:
            path += " · " + tr("Заказы на паузе", "Orders paused")
        return path, [*inventory(db, "item:", ru), home]
    if action == "terms:2":
        action = "terms"
    if action in ("privacy", "terms", "info", "prices"):
        ru = user["lang"] == "ru"
        if action in ("prices", "info"):
            return screen(
                tr("Цены и тарифы", "Prices"),
                review.prices(ru, price_list(db)),
                helpbtn,
                home,
            )
        title = (
            tr("Политика конфиденциальности", "Privacy policy")
            if action == "privacy"
            else tr("Пользовательское соглашение", "Terms of use")
        )
        return screen(title, review.document(action, bot, price_list(db)), home)
    if action == "balance":
        label = tr("Пополнить баланс", "Top up balance")
        topup = (
            [ui.storefront(label, APP_URL + "?topup=1")]
            if APP_URL
            else row(label, "topup")
        )
        return screen(
            tr("Баланс", "Balance"),
            money(total(db, uid))
            + "\n"
            + tr(
                "За одно пополнение — от 0,01 до 10 000 ₽.\nОплата пока отключена.",
                "From 0.01 to 10,000 ₽ per top-up.\nPayments are currently disabled.",
            )
            + "\n\n"
            + ledger(db, uid),
            topup,
            helpbtn,
            home,
        )
    if action == "topup":
        # Text fallback for installations without a Mini App domain.
        title = tr("Пополнить баланс", "Top up balance")
        back = row(tr("Назад · Баланс", "Back · Balance"), "balance")
        prompt = tr(
            "Введите сумму от 0,01 до 10 000 ₽ за одно пополнение.",
            "Enter an amount from 0.01 to 10,000 ₽ per top-up.",
        )
        if typing:
            try:
                amount = review.parse_amount(text)
            except ValueError:
                prompt = tr("Недопустимая сумма. ", "Invalid amount. ") + prompt
            else:
                return screen(
                    title,
                    money(amount)
                    + "\n"
                    + tr(
                        "Сумма допустима. Оплата отключена, баланс не изменился.",
                        "Valid amount. Payments are disabled, balance unchanged.",
                    ),
                    row(tr("Изменить сумму", "Change amount"), "topup"),
                    back,
                )
        waiting(db, uid, "topup")
        return screen(
            title, prompt + "\n" + tr("Оплата отключена.", "Payments disabled."), back
        )
    if action == "lang":
        return paired(
            tr("Язык", "Language"),
            tr("Выбран русский", "English selected"),
            [button("Русский", "ru"), button("English", "en")],
            home,
        )
    ru = db.execute("SELECT lang FROM users WHERE uid=?", (uid,)).fetchone()[0] == "ru"

    def t(r, e):
        return r if ru else e

    keys = ui.Grid(
        [
            [ui.storefront(t("Открыть магазин", "Open store"), APP_URL)],
            [
                button(t("Профиль", "Profile"), "profile"),
                button(t("Помощь", "Help"), "help"),
            ],
            [
                button(t("Баланс", "Balance"), "balance"),
                button(t("Язык", "Language"), "lang"),
            ],
            row(t("Реферальная программа", "Referral program"), "ref"),
            row(t("Политика конфиденциальности", "Privacy policy"), "privacy"),
            row(t("Пользовательское соглашение", "Terms of use"), "terms"),
        ]
    )
    if can_manage(db, uid):
        keys.append(row("Админ-панель", "a:panel"))
    status = (
        t("Заказы на паузе", "Orders paused")
        if not active
        else t("Оплата отключена", "Payment disabled")
    )
    return (
        f"<b>{BRAND}</b>  ·  "
        + t("Нейросети и подписки", "AI tools and subscriptions")
        + "\n"
        + t("Баланс", "Balance")
        + f"   <b>{money(total(db,uid))}</b>    ·    /prices"
        + "\n<i>"
        + status
        + (" · Platega test" if review.REVIEW else "")
        + "</i>",
        keys,
    )


def price_list(db):
    return {
        sku: review.check_amount(int(pref(db, "price:" + sku, default)))
        for sku, default in review.PRICES.items()
    }


def money(n):
    return ("−" if n < 0 else "") + f"{abs(n)//100},{abs(n)%100:02d} ₽"


def total(db, customer=0, sku=""):
    return db.execute(
        "SELECT coalesce(sum(delta),0) FROM movements WHERE customer=? AND sku=?",
        (customer, sku),
    ).fetchone()[0]


def inventory(db, prefix, ru=True, group=None):
    rows = []
    prices = price_list(db)
    for sku, (name, category) in PRODUCTS.items():
        if group and group != category:
            continue
        n = total(db, 0, sku)
        label = str(n) + " шт." if ru else str(n) + " left"

        if not ru and sku == "activation":
            name = "Codex activation"
        amount = money(prices[sku])
        rows.append(
            row(
                f"{name} · {amount} · {label}",
                prefix + sku,
                "success" if n else "danger",
            )
        )
    return rows


def ledger(db, customer=None):
    lines = []
    for r in db.execute(
        """SELECT m.*,q.status FROM movements m LEFT JOIN queue q ON m.qid=q.id
        WHERE ? IS NULL OR (m.target=? AND (m.sku='' OR q.status='sent')) ORDER BY m.id DESC LIMIT 10""",
        (customer, customer),
    ):
        value = (
            PRODUCTS[r["sku"]][0] + (f' {r["delta"]:+}' if customer is None else " × 1")
            if r["sku"]
            else money(r["delta"])
        )
        dest = f' · {r["target"]}' if r["target"] and customer is None else ""
        state = {
            "sent": "отправлено",
            "queued": "в очереди",
            "sending": "отправка",
            "unknown": "проверить вручную",
            "failed": "ошибка",
        }.get(r["status"], "")
        if customer is not None:
            state = ""
        lines.append(f'№{r["id"]}  {r["stamp"][5:16]}  {value}{dest} {state}')
    return "\n".join(lines) or "—"


def order_numbers(db, count):
    """Allocate distinct references inside the same transaction as the stock update."""
    start = secrets.randbelow(260000)
    numbers = []
    for offset in range(260000):
        letter, digits = divmod((start + offset) % 260000, 10000)
        code = f"{chr(65+letter)}{digits:04d}"
        if db.execute(
            "SELECT 1 FROM stock_labels WHERE label IN (?,?)", (code, code.lower())
        ).fetchone():
            continue
        numbers.append(code)
        if len(numbers) == count:
            return numbers
    return []


def intake_prompt(db, uid, sku, index, count, error=""):
    waiting(db, uid, "a:m:batch")
    prompt = "Пополните первый товар" if index == 1 else f"Пополните товар №{index}"
    return screen(
        PRODUCTS[sku][0],
        error
        + f"<b>{prompt} · {index} из {count}</b>\nОтправьте данные одного товара текстом. Можно в несколько строк. Не указывайте пароли и коды входа.",
        row("Отмена", "a:m:item:" + sku),
    )


def manage(db, uid, action, msg, typing):

    panel = row("Назад · Управление", "a:panel")
    back = row("Назад · Склад", "a:m:stock")
    text = msg.get("text", "").strip()
    parts = action.split(":")[2:]
    op = parts[0]

    def ask(title, body):
        waiting(db, uid, action)
        return screen(title, body, row("Отмена", "a:panel"))

    if op == "unit" and re.fullmatch("[0-9]{1,18}", parts[-1]):
        item = db.execute(
            "SELECT sku,label,body FROM stock_labels JOIN stock_details ON unit=id WHERE id=? AND used_by IS NULL",
            (int(parts[-1]),),
        ).fetchone()
        if not item:
            return screen("Склад", "Запись недоступна.", back)
        return screen(
            "Заказ №" + item["label"],
            html.escape(item["body"]),
            row("Назад · Заказы", "a:m:labels:" + item["sku"]),
        )
    if op == "labels" and parts[1] in PRODUCTS:
        sku = parts[1]
        offset = (
            int(parts[2])
            if len(parts) == 3 and re.fullmatch("[0-9]{1,6}", parts[2])
            else 0
        )
        items = db.execute(
            "SELECT id,label FROM stock_labels JOIN stock_details ON unit=id WHERE sku=? AND used_by IS NULL ORDER BY id LIMIT 11 OFFSET ?",
            (sku, offset),
        ).fetchall()
        rows = [row("Заказ №" + code, f"a:m:unit:{unit}") for unit, code in items[:10]]
        if offset:
            rows.append(row("Предыдущие", f"a:m:labels:{sku}:{max(0,offset-10)}"))
        if len(items) > 10:
            rows.append(row("Следующие", f"a:m:labels:{sku}:{offset+10}"))
        return screen(
            PRODUCTS[sku][0],
            "Новые записи склада" if items else "Новых записей нет.",
            *rows,
            row("Назад · Товар", "a:m:item:" + sku),
        )
    if action == "a:m:batch" and typing:
        batch = db.execute("SELECT * FROM intake WHERE actor=?", (uid,)).fetchone()
        if not batch:
            return screen("Склад", "Начните пополнение заново.", back)
        sku = batch["sku"]
        delta = batch["expected"]
        before = batch["initial"]
        items = json.loads(batch["items"])
        if not text or len(text) > 1500:
            return intake_prompt(
                db,
                uid,
                sku,
                len(items) + 1,
                delta,
                "Нужен текст от 1 до 1500 символов.\n",
            )
        items.append(text)
        if len(items) < delta:
            db.execute(
                "UPDATE intake SET items=?,expires=? WHERE actor=?",
                (json.dumps(items, ensure_ascii=False), int(time.time()) + 1800, uid),
            )
            return intake_prompt(db, uid, sku, len(items) + 1, delta)
        db.execute("DELETE FROM intake WHERE actor=?", (uid,))
        token = secrets.token_hex(12)
        db.execute(
            "INSERT INTO staff_pending VALUES(?,?,?,?,?,?,?,?)",
            (
                uid,
                token,
                0,
                sku,
                delta,
                before,
                json.dumps(items, ensure_ascii=False),
                int(time.time()) + 600,
            ),
        )
        return screen(
            PRODUCTS[sku][0],
            f"Заполнено {delta} из {delta} · Склад {before} → {before+delta}\nНомера заказов появятся после подтверждения.",
            row("Подтвердить", "a:m:ok:" + token),
            row("Отмена", "a:m:item:" + sku),
        )
    if op == "log":
        return screen(
            "Журнал",
            "Последние 10 операций · UTC\n\n" + ledger(db),
            row("Обновить", action),
            panel,
        )
    if op == "stock":
        return screen(
            "Склад",
            f"Всего единиц   <b>{sum(total(db,0,k) for k in PRODUCTS)}</b>\nВыберите позицию для изменения остатка.",
            *inventory(db, "a:m:item:"),
            panel,
        )
    if op == "find":
        if not typing:
            recent = [
                row(f"ID {i}  ·  {money(total(db,i))}", f"a:m:user:{i}")
                for i, in db.execute(
                    "SELECT uid FROM users WHERE uid!=? ORDER BY joined DESC,uid DESC LIMIT 5",
                    (uid,),
                )
            ]
            waiting(db, uid, action)
            return screen(
                "Клиенты", "Введите Telegram ID или выберите клиента.", *recent, panel
            )
        if not re.fullmatch("[1-9][0-9]{0,16}", text):
            return ask("Клиенты", "Введите числовой Telegram ID.")
        parts = ["user", text]
        op = "user"
    if op == "price" and parts[-1] in PRODUCTS:
        sku = parts[-1]
        old = price_list(db)[sku]
        title = PRODUCTS[sku][0]
        if not typing or not re.fullmatch(r"[0-9]{1,5}([.,][0-9]{1,2})?", text):
            return ask(
                title,
                f"Сейчас {review.rub(old)}. Введите новую цену от 0,01 до 10 000 ₽.",
            )
        whole, _, fraction = text.replace(",", ".").partition(".")
        amount = int(whole) * 100 + int(fraction.ljust(2, "0"))
        if not 0 < amount <= review.LIMIT_KOPECKS:
            return ask(title, "Допустимая цена от 0,01 до 10 000 ₽.")
        token = secrets.token_hex(12)
        db.execute(
            "INSERT INTO staff_pending VALUES(?,?,?,?,?,?,?,?)",
            (uid, token, -1, sku, amount - old, old, "price", int(time.time()) + 600),
        )
        return screen(
            title,
            f"Новая цена для всех покупателей\n{review.rub(old)} → <b>{review.rub(amount)}</b>",
            row("Сохранить цену", "a:m:ok:" + token, "success"),
            row("Отмена", "a:m:item:" + sku),
        )
    if op == "ok":
        p = db.execute(
            "SELECT * FROM staff_pending WHERE actor=? AND token=? AND sku!='role' AND expires>?",
            (uid, parts[-1], time.time()),
        ).fetchone()
        db.execute("DELETE FROM staff_pending WHERE actor=?", (uid,))
        if not p:
            return screen(
                "Операция закрыта",
                "Подтверждение уже использовано или устарело.",
                panel,
            )
        target, sku, delta = p["target"], p["sku"], p["delta"]
        if target == -1 and p["payload"] == "price":
            old = price_list(db)[sku]
            if old != p["before_value"]:
                return screen("Отменено", "Цена уже изменилась.", back)
            amount = review.check_amount(old + delta)
            put(db, "price:" + sku, str(amount))
            return screen(
                PRODUCTS[sku][0],
                "Цена сохранена · " + review.rub(amount),
                row("Открыть карточку", "item:" + sku, "primary"),
                back,
            )
        customer = 0 if sku else target
        before = total(db, customer, sku)
        after = before + delta
        if before != p["before_value"] or after < 0:
            return screen("Отменено", "Остаток изменился. Проверьте данные.", panel)
        codes = []
        if sku and delta > 0:
            items = json.loads(p["payload"] or "[]")
            if target or len(items) != delta:
                return screen("Склад", "Неверное количество записей.", back)
            codes = order_numbers(db, delta)
            if not codes:
                return screen("Склад", "Свободных номеров недостаточно.", back)
            for code, body in zip(codes, items):
                unit = db.execute(
                    "INSERT INTO stock_labels(sku,label) VALUES(?,?)", (sku, code)
                ).lastrowid
                db.execute("INSERT INTO stock_details VALUES(?,?)", (unit, body))
        qid = None
        if target:
            ru = (
                db.execute("SELECT lang FROM users WHERE uid=?", (target,)).fetchone()[
                    0
                ]
                == "ru"
            )
            if sku:
                body = (
                    ("<b>Ваша выдача" if ru else "<b>Delivery")
                    + " · "
                    + PRODUCTS[sku][0]
                    + "</b>\n\n"
                    + html.escape(p["payload"])
                )
            else:
                body = (
                    ("<b>Изменение баланса</b>" if ru else "<b>Balance update</b>")
                    + "  "
                    + money(delta)
                    + "\n"
                    + ("Баланс" if ru else "Balance")
                    + "  "
                    + money(after)
                )
            enqueue(db, target, body)
            qid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        mid = db.execute(
            "INSERT INTO movements(customer,target,sku,delta,qid) VALUES(?,?,?,?,?)",
            (customer, target, sku, delta, qid),
        ).lastrowid
        if sku and delta < 0:
            db.execute(
                "UPDATE stock_labels SET used_by=? WHERE id IN (SELECT id FROM stock_labels WHERE sku=? AND used_by IS NULL ORDER BY id LIMIT ?)",
                (mid, sku, -delta),
            )
        if sku and delta < 0 and not target:
            db.execute(
                "DELETE FROM stock_details WHERE unit IN (SELECT id FROM stock_labels WHERE used_by=?)",
                (mid,),
            )
        return screen(
            f"Операция №{mid}",
            ("Остаток   " + str(after) + " шт." if sku else "Баланс   " + money(after))
            + ("\nНомера заказов\n" + " · ".join(codes) if codes else "")
            + ("\nСообщение в очереди. Статус доступен в журнале." if target else ""),
            row("Журнал", "a:m:log"),
            (
                row("Клиент", f"a:m:user:{target}")
                if target
                else row("Склад", "a:m:stock")
            ),
            panel,
        )
    target = 0
    sku = ""
    payload = ""
    if (
        op in ("user", "credit", "debit", "give", "send")
        and len(parts) >= 2
        and re.fullmatch("[1-9][0-9]{0,16}", parts[1])
    ):
        target = int(parts[1])
        if not db.execute("SELECT 1 FROM users WHERE uid=?", (target,)).fetchone():
            return screen(
                "Клиент не найден",
                "Пользователь должен сначала открыть бота и нажать /start.",
                row("Найти", "a:m:find"),
                panel,
            )
    if op == "user" and target:
        return screen(
            f"Клиент · {target}",
            f"Баланс   <b>{money(total(db,target))}</b>\n\nПоследние операции · UTC\n"
            + ledger(db, target),
            [
                button("＋ Начислить", f"a:m:credit:{target}", "success"),
                button("− Списать", f"a:m:debit:{target}", "danger"),
            ],
            row("Выдать товар", f"a:m:give:{target}", "primary"),
            panel,
        )
    if op == "give" and target:
        return screen(
            "Ручная выдача",
            f"Получатель   <code>{target}</code>\nС баланса ничего не спишется.",
            *inventory(db, f"a:m:send:{target}:"),
            panel,
        )
    if op in ("item", "add", "sub", "set", "send") and parts[-1] in PRODUCTS:
        sku = parts[-1]
        name = PRODUCTS[sku][0]
        before = total(db, 0, sku)
        if op == "item":
            return screen(
                name,
                f"В наличии   <b>{before} шт.</b>   ·   {review.rub(price_list(db)[sku])}",
                row("Изменить цену", "a:m:price:" + sku, "primary"),
                [
                    button("Пополнить", "a:m:add:" + sku, "success"),
                    button("− Убрать", "a:m:sub:" + sku, "danger"),
                ],
                row("Задать количество", "a:m:set:" + sku),
                row("Заказы на складе", "a:m:labels:" + sku),
                back,
            )
        if op == "send":
            if not target or not before:
                return screen(name, "Выдача недоступна.", back)
            if not typing or not 0 < len(text) <= 2000:
                return ask(
                    name,
                    f"Для ID {target} отправьте текст выдачи до 2000 символов. Не передавайте пароли и коды входа.",
                )
            payload = text
            delta = -1
            label = db.execute(
                "SELECT label FROM stock_labels WHERE sku=? AND used_by IS NULL ORDER BY id LIMIT 1",
                (sku,),
            ).fetchone()
            if label:
                name += " · " + label[0]
        else:
            title = {"set": "Новый остаток", "add": "Добавить", "sub": "Убрать"}[op]
            if not typing or not re.fullmatch("[0-9]{1,6}", text):
                if op == "add":
                    return ask(
                        "Пополнить · " + name,
                        "Сколько товаров добавить? Введите число от 1 до 50.",
                    )
                return ask(
                    title,
                    f"{name} · сейчас {before} шт.\nВведите целое количество от 0 до 999999.",
                )
            delta = (
                int(text) - before
                if op == "set"
                else int(text) * (1 if op == "add" else -1)
            )
        if delta > 0:
            if delta > 50:
                return ask(name, "До 50 товаров за раз. Введите количество заново.")
            db.execute(
                "INSERT OR REPLACE INTO intake VALUES(?,?,?,?,?,?)",
                (uid, sku, delta, before, "[]", int(time.time()) + 1800),
            )
            return intake_prompt(db, uid, sku, 1, delta)
        note = f"{name}\nСклад   {before} → <b>{before+delta} шт.</b>"
    elif op in ("credit", "debit") and target:
        title = "Начисление" if op == "credit" else "Списание"
        if not typing or not re.fullmatch("[0-9]{1,5}([.,][0-9]{1,2})?", text):
            return ask(title, f"ID {target} · введите сумму от 0,01 до 10 000 ₽.")
        whole, _, fraction = text.replace(",", ".").partition(".")
        amount = int(whole) * 100 + int(fraction.ljust(2, "0"))
        if not 0 < amount <= review.LIMIT_KOPECKS:
            return ask(title, "Допустимо от 0,01 до 10 000 ₽.")
        delta = amount if op == "credit" else -amount
        before = total(db, target)
        note = f"{title} · {money(amount)}\nБаланс   {money(before)} → <b>{money(before+delta)}</b>"
    else:
        return screen("Управление", "Выберите действие заново.", panel)
    if before + delta < 0 or not delta:
        return screen(
            "Без изменений",
            "Недостаточно средств или товара либо количество не изменилось.",
            panel,
        )
    token = secrets.token_hex(12)
    db.execute(
        "INSERT INTO staff_pending VALUES(?,?,?,?,?,?,?,?)",
        (uid, token, target, sku, delta, before, payload, int(time.time()) + 600),
    )
    if target:
        note = f"Клиент   <code>{target}</code>\n" + note
    if payload:
        note += "\nБез списания с баланса\n\n" + html.escape(payload)
    return screen(
        "Проверка",
        note,
        row(
            "Выдать" if payload else "Подтвердить",
            "a:m:ok:" + token,
            "danger" if delta < 0 else "success",
        ),
        row("Отмена", "a:panel"),
    )


def queue_panel(db, target):
    db.execute(
        "UPDATE queue SET status='skip' WHERE uid=? AND status='queued' AND id IN (SELECT qid FROM panel_notice)",
        (target,),
    )
    enqueue(
        db,
        target,
        "<b>Доступ администратора активен</b>\nОткройте панель кнопкой ниже или командой /admin.",
    )
    db.execute("INSERT INTO panel_notice VALUES(last_insert_rowid())")


def roles(db, uid, action, msg, typing):
    if not admin(uid):
        raise PermissionError
    back = row("Назад · Администраторы", "a:roles")
    resend = re.fullmatch(r"a:roles:resend:([1-9][0-9]{0,15})", action)
    if resend:
        target = int(resend[1])
        if not db.execute("SELECT 1 FROM staff WHERE uid=?", (target,)).fetchone():
            return screen("Доступ", "Права отозваны.", back)
        queue_panel(db, target)
        return screen("Доступ", f"Повторная отправка панели · {target}", back)
    if action.startswith("a:roles:ok:"):
        change = db.execute(
            "SELECT * FROM staff_pending WHERE actor=? AND token=? AND sku='role' AND expires>?",
            (uid, action.split(":")[-1], time.time()),
        ).fetchone()
        if not change:
            return screen("Доступ", "Подтверждение устарело.", back)
        db.execute("DELETE FROM staff_pending WHERE actor=?", (uid,))
        target = change["target"]
        if admin(target):
            return screen("Доступ", "Права владельца защищены.", back)
        grant = change["delta"] == 1
        if grant:
            queue_panel(db, target)
        else:
            db.execute(
                "UPDATE queue SET status='skip' WHERE uid=? AND status='queued' AND id IN (SELECT qid FROM panel_notice)",
                (target,),
            )
        db.execute(
            (
                "INSERT OR IGNORE INTO staff VALUES(?)"
                if grant
                else "DELETE FROM staff WHERE uid=?"
            ),
            (target,),
        )
        db.execute("DELETE FROM intake WHERE actor=?", (target,))
        db.execute("DELETE FROM draft WHERE uid=?", (target,))
        db.execute("DELETE FROM staff_pending WHERE actor=?", (target,))
        db.execute(
            "UPDATE announcements SET status='cancel' WHERE status='preview' AND id IN (SELECT aid FROM broadcast_owner WHERE actor=?)",
            (target,),
        )
        return screen(
            "Доступ",
            f"ID {target} · "
            + (
                "Доступ выдан. Команда /admin доступна." if grant else "Доступ отозван."
            ),
            back,
        )
    if action in ("a:roles:add", "a:roles:remove"):
        grant = action.endswith(":add")
        title = "Выдать доступ" if grant else "Отозвать доступ"
        raw = msg.get("text", "").strip()
        if not typing or not re.fullmatch("[1-9][0-9]{0,15}", raw) or int(raw) >= 2**52:
            waiting(db, uid, action)
            return screen(title, "Введите числовой Telegram user ID.", back)
        target = int(raw)
        if admin(target):
            return screen(title, "Права владельца защищены.", back)
        if can_manage(db, target) == grant:
            return screen(
                title,
                "Уже администратор." if grant else "Нет прав администратора.",
                *(
                    [row("Отправить панель повторно", f"a:roles:resend:{target}")]
                    if grant
                    else []
                ),
                back,
            )
        token = secrets.token_hex(12)
        db.execute(
            "INSERT INTO staff_pending VALUES(?,?,?,?,?,?,?,?)",
            (
                uid,
                token,
                target,
                "role",
                1 if grant else -1,
                0,
                "",
                int(time.time()) + 600,
            ),
        )
        note = (
            "Будут доступны клиенты, балансы, склад, выдачи, цены, поддержка, рассылки и настройки магазина. Назначать администраторов сможете только вы."
            if grant
            else "Старые кнопки управления перестанут работать."
        )
        return screen(
            title,
            f"Telegram ID · <code>{target}</code>\n\n" + note,
            row(title, "a:roles:ok:" + token),
            back,
        )
    match = re.fullmatch(r"a:roles:page:([0-9]{1,8})", action)
    offset = int(match[1]) if match else 0
    users = db.execute(
        "SELECT uid FROM staff ORDER BY uid LIMIT 21 OFFSET ?", (offset,)
    ).fetchall()
    lines = [f"<code>{r[0]}</code>" for r in users[:20]]
    nav = []
    if offset:
        nav.append(row("Предыдущие", f"a:roles:page:{max(0,offset-20)}"))
    if len(users) > 20:
        nav.append(row("Следующие", f"a:roles:page:{offset+20}"))
    return screen(
        "Администраторы",
        "\n".join(lines) or "Назначенных администраторов нет.",
        row("Выдать по ID", "a:roles:add"),
        row("Отозвать по ID", "a:roles:remove"),
        *[
            row(f"Отправить панель · {r[0]}", f"a:roles:resend:{r[0]}")
            for r in users[:20]
        ],
        *nav,
        row("Назад · Управление", "a:panel"),
    )


def metrics(db, days, panel):
    # The registration date is stored as a UTC date, so use whole calendar days.
    start = db.execute("SELECT date('now',?)", (f"-{days-1} days",)).fetchone()[0]
    users, invited = db.execute(
        "SELECT count(*), count(parent) FROM users WHERE joined>=?", (start,)
    ).fetchone()
    deliveries = dict(
        db.execute(
            """SELECT m.sku, count(*) FROM movements m JOIN queue q ON m.qid=q.id
           WHERE m.sku!='' AND m.target>0 AND m.stamp>=? AND q.status='sent'
           GROUP BY m.sku""",
            (start,),
        )
    )
    issues = db.execute(
        """SELECT count(*) FROM movements m JOIN queue q ON m.qid=q.id
           WHERE m.sku!='' AND m.target>0 AND m.stamp>=? AND q.status IN ('failed','unknown')""",
        (start,),
    ).fetchone()[0]
    periods = {1: "Сегодня", 7: "7 дней", 30: "30 дней"}
    stats = [
        f"{periods[days]} · с {start} UTC",
        f"Новых пользователей   <b>{users}</b>   ·   По приглашению   <b>{invited}</b>",
        f"\nУспешные выдачи   <b>{sum(deliveries.values())}</b>",
        *[f"{name}   ·   {deliveries.get(k,0)}" for k, (name, _) in PRODUCTS.items()],
        f"\nОшибки или неизвестный статус   <b>{issues}</b>",
    ]
    return paired(
        "Аналитика",
        "\n".join(stats),
        [button(label, f"a:metrics:{n}") for n, label in periods.items()],
        row("Обновить", f"a:metrics:{days}"),
        panel,
    )


def stock_watch(db, uid, action, panel):
    key = f"threshold:{uid}"
    if action in ("a:low:0", "a:low:1", "a:low:3", "a:low:5"):
        put(db, key, action.split(":")[-1])
    limit = int(pref(db, key, "1"))
    low = sorted((total(db, 0, k), k) for k in PRODUCTS)
    options = [
        row(f"{PRODUCTS[k][0]} · {n} шт.", "a:m:item:" + k)
        for n, k in low
        if n <= limit
    ]
    return paired(
        "Мало товара",
        f"Ваш порог   ·   <b>{limit} шт.</b>\n"
        + (
            "Выберите товар, чтобы изменить остаток или цену."
            if options
            else "Все остатки выше порога."
        ),
        *options,
        [button(f"≤ {n}", f"a:low:{n}") for n in (0, 1, 3, 5)],
        row("Обновить", "a:low"),
        panel,
    )


def order_lookup(db, uid, msg, typing, panel):
    code = msg.get("text", "").strip().lstrip("№#").upper()
    result = None
    if typing and re.fullmatch("[A-Z][0-9]{4}", code):
        result = db.execute(
            """SELECT s.sku,s.used_by,m.target,m.stamp,q.status
               FROM stock_labels s LEFT JOIN movements m ON s.used_by=m.id
               LEFT JOIN queue q ON m.qid=q.id WHERE upper(s.label)=?""",
            (code,),
        ).fetchone()
    if not result:
        waiting(db, uid, "a:lookup")
        return screen(
            "Поиск заказа",
            ("Заказ не найден. " if typing else "")
            + "Введите номер со склада, например A1234.",
            panel,
        )
    status = "На складе" if result["used_by"] is None else "Списан со склада"
    if result["target"]:
        status = {
            "sent": "Выдача отправлена",
            "queued": "В очереди",
            "sending": "Отправляется",
            "failed": "Ошибка отправки",
            "unknown": "Проверьте доставку вручную",
        }.get(result["status"], "Статус неизвестен")
    details = [PRODUCTS[result["sku"]][0], f"Статус   ·   <b>{status}</b>"]
    if result["stamp"]:
        details.append(f"Операция   ·   {result['stamp']} UTC")
    if result["target"]:
        details.append(f"Получатель   ·   <code>{result['target']}</code>")
    return screen(
        "Заказ №" + code,
        "\n".join(details),
        row("Найти другой", "a:lookup"),
        row("Карточка товара", "a:m:item:" + result["sku"]),
        panel,
    )


def admin_page(db, uid, action, msg, typing):
    if not can_manage(db, uid):
        raise PermissionError
    if action.startswith("a:roles"):
        if not admin(uid):
            return screen(
                "403",
                "Только владелец может управлять доступом.",
                row("Назад", "a:panel"),
            )
        return roles(db, uid, action, msg, typing)
    panel = row("Назад · Управление", "a:panel")
    home = row("Назад · Меню", "home")
    cancel = row("Отмена", "a:panel")
    inbox = row("Все обращения", "a:list:0")
    count = lambda sql, *params: db.execute(sql, params).fetchone()[0]
    if action in ("a:metrics:1", "a:metrics:7", "a:metrics:30"):
        return metrics(db, int(action.split(":")[-1]), panel)
    if action == "a:low" or action.startswith("a:low:"):
        return stock_watch(db, uid, action, panel)
    if action == "a:lookup":
        return order_lookup(db, uid, msg, typing, panel)
    if action.startswith("a:m:"):
        return manage(db, uid, action, msg, typing)
    if action.startswith("a:icon:"):
        target = action.split(":")[-1]
        if target not in ICONS:
            return screen("Значки", "Выберите кнопку.", panel)
        ids = [
            e.get("custom_emoji_id")
            for e in msg.get("entities", [])
            if e.get("type") == "custom_emoji"
        ]
        if not typing or len(ids) != 1 or not re.fullmatch("[0-9]{1,20}", str(ids[0])):
            waiting(db, uid, action)
            return screen(
                ICONS[target],
                "Отправьте одно кастомное эмодзи. Бот сам получит его ID.",
                row("Отмена", "a:icons"),
            )
        put(db, "icon:" + target, str(ids[0]))
        put(db, "logos", "on")
        return screen(
            "Предпросмотр",
            "Значок сохранён.",
            row(ICONS[target], "iconpreview:" + target, "primary"),
            row("Назад · Значки", "a:icons"),
        )
    if action == "a:app":
        info = (
            (
                "Адрес витрины\n<code>"
                + html.escape(APP_URL)
                + "</code>\n\nПроверка сервера\n"
                + html.escape(APP_URL)
                + "health"
            )
            if APP_URL
            else (
                "Публичный адрес не задан. Включите автоматический домен на Bothost и пересоберите проект. Если адрес не подставился, укажите его в MINI_APP_URL."
            )
        )
        if APP_URL:
            verified = pref(db, "menu_verified") == APP_URL
            info += "\n\nКнопка «Магазин»   ·   " + (
                "подтверждена Telegram" if verified else "ожидает подтверждения"
            )
        return screen(
            "Mini App",
            info,
            [ui.storefront("Открыть магазин", APP_URL)],
            row("Обновить статус", "a:app"),
            panel,
        )
    if action == "a:icons":
        return paired(
            "Логотипы",
            "Подключите значки меню или логотипы каталога. Бот создаст выбранный набор от имени владельца или подключит существующий. Для показа нужны права Telegram на кастомные эмодзи.",
            *(
                [
                    row("Подключить значки меню", "a:menuicons"),
                    row("Подключить ChatGPT и Codex", "a:install"),
                ]
                if admin(uid)
                else []
            ),
            *[
                [button(ICONS[k], "a:icon:" + k) for k in list(ICONS)[i : i + 2]]
                for i in range(0, len(ICONS), 2)
            ],
            row("Выключить значки", "a:plain", "danger"),
            panel,
        )
    if action == "a:plain":
        put(db, "logos", "off")
        return screen("Логотипы", "Значки выключены.", panel)
    if action == "a:panel":
        active = pref(db, "open") == "yes"
        clients = count("SELECT count(*) FROM users")
        tickets = count("SELECT count(*) FROM tickets WHERE status='open'")
        queued = count("SELECT count(*) FROM queue WHERE status='queued'")
        status = "Каталог открыт" if active else "Заказы на паузе"
        return paired(
            "Управление",
            f"<blockquote>{status}   ·   Оплата отключена\nКлиенты   <b>{clients}</b>    Обращения   <b>{tickets}</b>    Очередь   <b>{queued}</b></blockquote>",
            [
                button(f"Клиенты · {clients}", "a:m:find", "primary"),
                button("Склад", "a:m:stock", "primary"),
            ],
            [button("Поиск заказа", "a:lookup"), button("Мало товара", "a:low")],
            [button("Аналитика", "a:metrics:7"), button("Журнал", "a:m:log")],
            row(f"Входящие · {tickets}", "a:list:0"),
            *([row("Администраторы", "a:roles")] if admin(uid) else []),
            [button("Значки", "a:icons"), button("Mini App", "a:app")],
            [
                button("Объявление", "a:post"),
                button("Отчёты рассылок", "a:stats"),
            ],
            row(
                "Приостановить заказы" if active else "Открыть каталог",
                "a:pause" if active else "a:enable",
                "danger" if active else "success",
            ),
            home,
        )
    if action in ("a:pause", "a:enable"):
        enable = action == "a:enable"
        return screen(
            "Статус магазина",
            "Изменить доступ к каталогу для всех?",
            row(
                "Открыть каталог" if enable else "Поставить на паузу",
                "a:on" if enable else "a:off",
                "primary",
            ),
            cancel,
        )
    if action in ("a:on", "a:off"):
        put(db, "open", "yes" if action == "a:on" else "no")
        return admin_page(db, uid, "a:panel", {}, False)
    if action == "a:stats":
        stats = []
        for (aid,) in db.execute(
            "SELECT id FROM announcements WHERE status='sent' ORDER BY id DESC LIMIT 5"
        ):
            totals = dict(
                db.execute(
                    "SELECT status,count(*) FROM queue WHERE aid=? GROUP BY status",
                    (aid,),
                )
            )
            stats.append(
                f"№{aid}   принято: {totals.get('sent', 0)}   в очереди: {totals.get('queued', 0)}   ошибки: {totals.get('failed', 0)}   неизвестно: {totals.get('unknown', 0)}   пропуск: {totals.get('skip', 0)}"
            )
        return screen("Отчёты", "\n".join(stats) or "Объявлений пока нет.", panel)
    if action == "a:post":
        if not typing:
            waiting(db, uid, action)
            return screen(
                "Объявление",
                "Отправьте текст до 3500 знаков. Сначала вы увидите предпросмотр.",
                cancel,
            )
        body = msg.get("text", "").strip()
        if not 1 <= len(body) <= 3500:
            waiting(db, uid, action)
            return screen("Объявление", "Нужен текст от 1 до 3500 знаков.", cancel)
        db.execute(
            "UPDATE announcements SET status='cancel' WHERE status='preview' AND id IN (SELECT aid FROM broadcast_owner WHERE actor=?)",
            (uid,),
        )
        aid = db.execute(
            "INSERT INTO announcements(body,status) VALUES(?,'preview')", (body,)
        ).lastrowid
        db.execute("INSERT INTO broadcast_owner VALUES(?,?)", (aid, uid))
        db.execute(
            "INSERT INTO audience SELECT ?,uid FROM users WHERE uid!=? AND uid NOT IN (SELECT uid FROM muted)",
            (aid, uid),
        )
        n = count("SELECT count(*) FROM audience WHERE aid=?", aid)
        return screen(
            "Предпросмотр",
            html.escape(body) + f"\n\nПолучателей: <b>{n}</b>",
            row("Отправить всем · " + str(n), f"a:send:{aid}", "success"),
            row("Отмена", f"a:cancel:{aid}"),
        )
    m = re.fullmatch(r"a:(send|cancel|list|view|reply|close):(\d{1,15})", action)
    if not m:
        return screen("Управление", "Действие недоступно.", panel)
    verb, num = m[1], int(m[2])
    if verb in ("send", "cancel"):
        if not db.execute(
            "SELECT 1 FROM broadcast_owner WHERE actor=? AND aid=?", (uid, num)
        ).fetchone():
            return screen("Объявление", "Чужой или устаревший черновик.", panel)
        status = "sent" if verb == "send" else "cancel"
        if not db.execute(
            "UPDATE announcements SET status=? WHERE id=? AND status='preview'",
            (status, num),
        ).rowcount:
            return screen("Объявление", "Этот черновик уже обработан.", panel)
        if verb == "cancel":
            return screen("Объявление", "Рассылка отменена.", panel)
        body = db.execute(
            "SELECT body FROM announcements WHERE id=?", (num,)
        ).fetchone()[0]
        db.execute(
            """INSERT INTO queue(uid,body,aid) SELECT uid,?,aid FROM audience
                      WHERE aid=? AND uid NOT IN (SELECT uid FROM muted)""",
            (f"<b>{BRAND}</b>\n\n" + html.escape(body), num),
        )
        return screen(
            "Объявление",
            f"Рассылка №{num} поставлена в очередь.",
            row("Отчёты", "a:stats"),
            panel,
        )
    if verb == "list":
        results = db.execute(
            """SELECT * FROM tickets ORDER BY CASE status WHEN 'open' THEN 0
            WHEN 'answered' THEN 1 ELSE 2 END,updated DESC,id DESC LIMIT 7 OFFSET ?""",
            (num,),
        ).fetchall()
        names = {"open": "Ждёт ответа", "answered": "Отвечено", "closed": "Закрыто"}
        keys = [
            row(
                f"№{t['id']}  ·  {names[t['status']]}  ·  {t['uid']}",
                f"a:view:{t['id']}",
            )
            for t in results[:6]
        ]
        nav = []
        if num:
            nav.append(button("Предыдущая страница", f"a:list:{max(0, num - 6)}"))
        if len(results) > 6:
            nav.append(button("Далее", f"a:list:{num + 6}"))
        if nav:
            keys.append(nav)
        return screen(
            "Поддержка",
            (
                "Сначала показаны обращения без ответа."
                if results
                else "Пока нет обращений."
            ),
            *keys,
            panel,
        )
    t = db.execute("SELECT * FROM tickets WHERE id=?", (num,)).fetchone()
    if not t:
        return screen("Поддержка", "Обращение не найдено.", panel)
    title = f"Обращение №{num}"
    if verb == "view":
        lines = []
        for r in db.execute(
            "SELECT * FROM replies WHERE tid=? ORDER BY id DESC LIMIT 6", (num,)
        ):
            who = "Вы" if r["sender"] == uid else "Клиент"
            lines.append(
                f"<b>{who}</b>  "
                + ("[фото] " if r["photo"] else "")
                + html.escape(r["body"][:480])
            )
        actions = (
            []
            if t["status"] == "closed"
            else [
                [
                    button("Ответить", f"a:reply:{num}", "primary"),
                    button("Закрыть", f"a:close:{num}", "danger"),
                ]
            ]
        )
        return screen(
            title,
            f"ID   <code>{t['uid']}</code>\n\n" + "\n\n".join(reversed(lines)),
            *actions,
            row("Карточка клиента", f"a:m:user:{t['uid']}"),
            inbox,
            panel,
        )
    if t["status"] == "closed":
        return screen(title, "Уже закрыто.", inbox)
    if verb == "close":
        db.execute(
            "UPDATE tickets SET status='closed',updated=? WHERE id=?",
            (int(time.time()), num),
        )
        return screen(title, "Обращение закрыто.", inbox, panel)
    body = msg.get("text", "").strip() if typing else ""
    if not 1 <= len(body) <= 3500:
        waiting(db, uid, action)
        return screen(
            title,
            f"Напишите ответ для ID {t['uid']} одним текстом до 3500 знаков.",
            cancel,
        )
    now = int(time.time())
    db.execute(
        "INSERT INTO replies(tid,sender,body,created) VALUES(?,?,?,?)",
        (num, uid, body, now),
    )
    db.execute("UPDATE tickets SET status='answered',updated=? WHERE id=?", (now, num))
    lang = db.execute("SELECT lang FROM users WHERE uid=?", (t["uid"],)).fetchone()[0]
    header = "Ответ поддержки" if lang == "ru" else "Support reply"
    enqueue(db, t["uid"], f"<b>{header}  /  №{num}</b>\n\n" + html.escape(body), num)
    return screen(title, "Ответ в очереди на отправку.", inbox, panel)


class APIError(Exception):
    pass


def call(method, **params):
    url = "https://api.telegram.org/bot" + TOKEN + "/" + method
    cover = params.get("rich_message", {}).get("media")
    if cover or (method == "sendPhoto" and isinstance(params.get("photo"), Path)):
        key = "cover" if cover else "photo"
        file = BANNER if cover else params.pop("photo")
        field = "rich_message" if cover else "reply_markup"
        params[field] = json.dumps(params[field], ensure_ascii=False)
        with file.open("rb") as stream:
            response = http.post(
                url,
                data=params,
                files={key: (file.name, stream, "image/jpeg")},
                timeout=(8, 45),
            )
    else:
        response = http.post(url, json=params, timeout=(8, 45))
    data = response.json()
    if not data.get("ok"):
        if "message is not modified" in data.get("description", ""):
            return None
        if data.get("error_code") == 429:
            time.sleep(data.get("parameters", {}).get("retry_after", 5))
        raise APIError(data.get("error_code"))
    return data["result"]


def deliver(db, limit=12):
    recipient = owner(db)
    with db:
        if recipient:
            db.execute(
                "UPDATE queue SET uid=? WHERE uid IS NULL AND tid IS NOT NULL",
                (recipient,),
            )
    for r in db.execute(
        "SELECT * FROM queue WHERE status='queued' AND uid IS NOT NULL AND retry<=? ORDER BY id IN (SELECT qid FROM panel_notice) DESC, aid IS NOT NULL,id LIMIT ?",
        (int(time.time()), limit),
    ).fetchall():
        with db:
            if not db.execute(
                "UPDATE queue SET status='sending' WHERE id=? AND status='queued'",
                (r["id"],),
            ).rowcount:
                continue
        uid = r["uid"]
        notice = db.execute(
            "SELECT 1 FROM panel_notice WHERE qid=?", (r["id"],)
        ).fetchone()
        if notice and not can_manage(db, uid):
            with db:
                db.execute("UPDATE queue SET status='skip' WHERE id=?", (r["id"],))
            continue
        status = "sent"
        result = None
        if (
            r["aid"]
            and db.execute("SELECT 1 FROM muted WHERE uid=?", (uid,)).fetchone()
        ):
            status = "skip"
        else:
            args = dict(chat_id=uid, parse_mode="HTML")
            if notice:
                args["reply_markup"] = ui.keyboard(
                    button("Открыть админ-панель", "a:panel")
                )
            if r["tid"]:
                keys = (
                    card(r["tid"])
                    if admin(uid)
                    else [row("Поддержка / Support", "help", "primary")]
                )
                args["reply_markup"] = ui.layout(keys)
            try:
                if r["photo"]:
                    result = call(
                        "sendPhoto", photo=r["photo"], caption=r["body"], **args
                    )
                else:
                    result = call(
                        "sendMessage",
                        text=r["body"],
                        link_preview_options={"is_disabled": True},
                        **args,
                    )
            except APIError as exc:
                status = "queued" if exc.args[0] == 429 else "failed"
            except (requests.RequestException, ValueError):
                status = "unknown"
        with db:
            db.execute(
                "UPDATE queue SET status=?,retry=? WHERE id=?",
                (status, int(time.time()) + 5, r["id"]),
            )
            if status == "sent":
                db.execute(
                    "DELETE FROM stock_details WHERE unit IN (SELECT s.id FROM stock_labels s JOIN movements m ON s.used_by=m.id WHERE m.qid=?)",
                    (r["id"],),
                )
            if notice and status != "queued" and recipient:
                info = {
                    "sent": "Telegram принял сообщение с кнопкой.",
                    "failed": "Telegram отклонил сообщение. Проверьте ID и попросите пользователя открыть бота, разблокировать его и нажать /start.",
                    "unknown": "Доставка не подтверждена. Проверьте /admin перед повторной отправкой.",
                }
                enqueue(db, recipient, f"Администратор · {uid}\n" + info[status])
            if status in ("failed", "unknown"):
                delivery = db.execute(
                    "SELECT id,sku FROM movements WHERE qid=? AND sku!=''", (r["id"],)
                ).fetchone()
                if delivery:
                    mid, sku = delivery
                    if status == "failed":
                        db.execute(
                            "UPDATE stock_labels SET used_by=NULL WHERE used_by=?",
                            (mid,),
                        )
                        db.execute(
                            "INSERT INTO movements(customer,target,sku,delta) VALUES(0,0,?,1)",
                            (sku,),
                        )
                        note = (
                            "Telegram отклонил сообщение. Единица возвращена на склад."
                        )
                    else:
                        note = "Статус неизвестен. Проверьте вручную перед повторной выдачей."
                    enqueue(
                        db,
                        recipient,
                        f"Выдача №{mid} · ID {uid} · {PRODUCTS[sku][0]}\n{note}",
                    )
            if status != "queued":
                db.execute(
                    "UPDATE queue SET body='' WHERE id=? AND EXISTS(SELECT 1 FROM movements WHERE qid=? AND sku!='')",
                    (r["id"], r["id"]),
                )
            if result and r["tid"] and admin(uid):
                db.execute(
                    "REPLACE INTO links VALUES(?,?)", (result["message_id"], r["tid"])
                )
            if result and r["tid"] and not admin(uid):
                db.execute(
                    "INSERT OR IGNORE INTO customer_links VALUES(?,?)",
                    (uid, result["message_id"]),
                )
            if (
                status in ("failed", "unknown")
                and r["tid"]
                and recipient
                and uid != recipient
            ):
                db.execute(
                    "UPDATE tickets SET status='open' WHERE id=? AND status='answered'",
                    (r["tid"],),
                )
                enqueue(
                    db,
                    recipient,
                    f"№{r['tid']} · Доставка ответа не подтверждена. Проверьте перед повтором.",
                )
        time.sleep(0.06)


GROUPS = {"chatgpt": "ChatGPT", "codex": "Codex"}


def install_icons(bot, uid, menu=False):
    if not admin(uid):
        raise PermissionError
    name = ("FS_Menu_by_" if menu else "FS_AI_by_") + bot
    folder = Path(__file__).parent / "icons"
    symbols = {"chatgpt": "🤖", "codex": "💻"}
    if menu:
        folder = folder / "menu"
        symbols = ui.MENU_SYMBOLS
    try:
        pack = call("getStickerSet", name=name)
    except APIError as exc:
        if exc.args[0] != 400:
            raise
        stickers = [
            {"sticker": "attach://" + k, "format": "static", "emoji_list": [e]}
            for k, e in symbols.items()
        ]
        files = {
            k: (
                k + ".png",
                (folder / (k + ".png")).read_bytes(),
                "image/png",
            )
            for k in symbols
        }
        result = http.post(
            "https://api.telegram.org/bot" + TOKEN + "/createNewStickerSet",
            data=dict(
                user_id=uid,
                name=name,
                title="Falling Soul · Menu" if menu else "Falling Soul · AI",
                needs_repainting="true" if menu else "false",
                sticker_type="custom_emoji",
                stickers=json.dumps(stickers),
            ),
            files=files,
            timeout=(8, 45),
        ).json()
        if not result.get("ok"):
            raise APIError(result.get("error_code"))
        pack = call("getStickerSet", name=name)
    if len(pack["stickers"]) != len(symbols):
        raise ValueError
    ids = {k: x["custom_emoji_id"] for k, x in zip(symbols, pack["stickers"])}
    if menu:
        ids["terms"] = ids["privacy"]
    return ids


ICONS = {
    **GROUPS,
    "shop": "Все товары",
    "balance": "Баланс",
    "profile": "Профиль",
    "help": "Поддержка",
    "prices": "Цены",
    "pay": "Оплата",
    "lang": "Настройки",
    "ref": "Приглашения",
    "terms": "Соглашение",
    "privacy": "Конфиденциальность",
    "back": "Назад",
    "admin": "Управление",
    "quantity": "Количество",
    "details": "Описание",
}


def decorate(db, keys):
    if pref(db, "logos", "on") != "on":
        return
    for line in keys:
        for b in line:
            data = b.get("callback_data", "")
            sku = data.split(":")[-1]
            if (
                b["text"].startswith(("Назад", "Back", "‹ ", "Отмена", "Cancel"))
                or data == "home"
            ):
                group = "back"
            elif data == "topup" or b.get("web_app", {}).get("url", "").endswith(
                "?topup=1"
            ):
                group = "balance"
            elif "web_app" in b:
                group = "shop"
            elif data == "a:panel":
                group = "admin"
            elif data.startswith("qty:"):
                group = "quantity"
            elif data.startswith("details:"):
                group = "details"
            elif data in ICONS:
                group = data
            elif data.startswith(("iconpreview:", "a:icon:")):
                group = sku
            elif data.startswith("pay:"):
                group = "pay"
            elif data.startswith("section:"):
                group = sku
            elif (
                data.startswith(("item:", "a:m:item:", "a:m:send:")) and sku in PRODUCTS
            ):
                group = PRODUCTS[sku][1]
            else:
                continue
            icon = pref(db, "icon:" + group, ui.ICON_IDS.get(group, ""))
            if group in ICONS and re.fullmatch("[0-9]{1,20}", icon):
                b["icon_custom_emoji_id"] = icon


def display(uid, body, markup, message, rich_page=False):
    rows = markup["inline_keyboard"]
    home = any(
        b.get("callback_data") == "privacy" for row in rows for b in row
    ) and bool(rows and rows[0] and rows[0][0].get("style") == "success")
    banner = (
        BANNER if home and BRAND == "Falling Soul Shop" and BANNER.is_file() else None
    )
    if ui.RICH_MENU and (home or rich_page) and not (message and message.get("photo")):
        method = "editMessageText" if message else "sendRichMessage"
        args = {"chat_id": uid}
        if message:
            args["message_id"] = message["message_id"]
        # The media field is optional. Retry only after explicit API rejection.
        for with_cover in ([True, False] if banner else [False]):
            try:
                return call(
                    method, rich_message=ui.rich_menu(body, rows, with_cover), **args
                )
            except APIError as exc:
                if exc.args[0] == 404:
                    break
                if exc.args[0] != 400:
                    raise
    if not message and banner and len(body) < 900:
        try:
            return call(
                "sendPhoto",
                chat_id=uid,
                photo=banner,
                caption=body,
                parse_mode="HTML",
                reply_markup=markup,
            )
        except APIError as exc:
            if exc.args[0] != 400:
                raise
            # A client/server that rejects the image still gets a usable menu.

    if len(body) <= 4096:
        return ui.render(call, uid, body, markup, message)
    rich = {
        "html": "".join("<p>" + line + "</p>" for line in body.splitlines() if line)
    }
    args = dict(chat_id=uid, rich_message=rich, reply_markup=markup)
    edit = message and not message.get("photo")
    if edit:
        args["message_id"] = message["message_id"]
    try:
        return call("editMessageText" if edit else "sendRichMessage", **args)
    except APIError as exc:
        if exc.args[0] not in (400, 404):
            raise
    # Older Bot API servers only accept ordinary messages.
    boundary = body.rfind("\n", 0, 3900)
    if boundary < 1 or len(body) - boundary > 4096:
        raise ValueError("Document too long")
    ui.render(call, uid, body[:boundary], {"inline_keyboard": []}, message)
    return ui.render(call, uid, body[boundary + 1 :], markup)


def handle(db, u, bot):
    if "pre_checkout_query" in u:
        call(
            "answerPreCheckoutQuery",
            pre_checkout_query_id=u["pre_checkout_query"]["id"],
            ok=False,
            error_message="Оплата отключена",
        )
        return
    cb = u.get("callback_query", {})
    msg = cb.get("message") or u.get("message", {})
    uid = (cb or msg).get("from", {}).get("id")
    chat = msg.get("chat", {})
    if not uid or chat.get("type") != "private" or uid != chat.get("id"):
        return
    data = cb.get("data", "")
    if data.startswith("iconpreview:") and admin(uid):
        call(
            "answerCallbackQuery",
            callback_query_id=cb["id"],
            text="Предпросмотр значка",
        )
        return
    if data.startswith(("pay:", "stars:")):
        lang = db.execute("SELECT lang FROM users WHERE uid=?", (uid,)).fetchone()
        alert = (
            "Payment via Platega is being set up. Payments are currently disabled."
            if lang and lang[0] == "en"
            else "Оплата через Platega уже настраивается. Сейчас оплатить нельзя."
        )
        try:
            call(
                "answerCallbackQuery",
                callback_query_id=cb["id"],
                show_alert=True,
                text=alert,
            )
        except (APIError, requests.RequestException):
            pass
        return
    if cb:
        try:
            call("answerCallbackQuery", callback_query_id=cb["id"])
        except (APIError, requests.RequestException):
            pass
    with db:
        if not db.execute(
            "INSERT OR IGNORE INTO processed VALUES(?)", (u["update_id"],)
        ).rowcount:
            return
        body, keys = accepted(db, uid, cb.get("data") if cb else None, msg, bot)
    if data in ("a:install", "a:menuicons") and admin(uid):
        try:
            menu = data == "a:menuicons"
            icons = install_icons(bot, uid, menu)
            with db:
                for k, v in icons.items():
                    put(db, "icon:" + k, v)
                put(db, "logos", "on")
            body, keys = screen(
                "Логотипы",
                "Набор подключён. Проверьте кнопки.",
                *(
                    [row("Открыть меню", "home")]
                    if menu
                    else [row(v, "section:" + k) for k, v in GROUPS.items()]
                ),
                row("Назад · Управление", "a:panel"),
            )
        except (APIError, requests.RequestException, OSError, ValueError, KeyError):
            body, keys = screen(
                "Логотипы",
                "Не удалось подключить набор. Проверьте доступ и повторите позже.",
                row("Назад · Управление", "a:panel"),
            )
    decorate(db, keys)
    markup = ui.layout(keys)
    message = msg if cb else None
    rich_page = data in (
        "shop",
        "profile",
        "help",
        "lang",
        "balance",
        "ref",
        "prices",
    ) or data.startswith(("section:", "item:", "qty:", "details:"))
    if not cb and msg.get("text") in ("/shop", "/profile", "/start profile", "/prices"):
        rich_page = True
    if data == "help" and can_manage(db, uid):
        rich_page = False
    try:
        display(uid, body, markup, message, rich_page)
    except APIError as exc:
        if exc.args[0] != 400 or not any(
            "icon_custom_emoji_id" in b for line in keys for b in line
        ):
            raise
        for line in keys:
            for b in line:
                b.pop("icon_custom_emoji_id", None)
        if data in ("a:install", "a:menuicons") or any(
            b.get("callback_data", "").startswith("iconpreview:")
            for line in keys
            for b in line
        ):
            body = "Telegram не разрешил показ значков. Проверьте Premium владельца."
        display(uid, body, markup, message, rich_page)
        with db:
            put(db, "logos", "off")


def main():
    if not TOKEN:
        raise SystemExit("Set BOT_TOKEN")
    with ExitStack() as cleanup:
        db = connect(DB)
        cleanup.callback(db.close)
        cleanup.callback(http.close)
        poll(db, cleanup)


def sync_chat_menu(url, *, update=True):
    """Check only the public fields we control, allowing Telegram's URL normalization."""
    wanted = {"type": "web_app", "text": "Магазин", "web_app": {"url": url}}

    def matches():
        current = call("getChatMenuButton")
        return (
            current.get("type") == "web_app"
            and current.get("text") == wanted["text"]
            and current.get("web_app", {}).get("url", "").rstrip("/") == url.rstrip("/")
        )

    if not matches():
        if not update:
            return False
        call("setChatMenuButton", menu_button=wanted)
        # A successful write can be followed by a stale read on a different server.
        if not matches():
            return False
    print("Telegram menu · web_app verified", flush=True)
    return True


def poll(db, cleanup):
    bot = None
    server = None
    next_menu_sync = 0 if APP_URL else None
    menu_attempt = 0
    pause = 2
    while True:
        try:
            if not bot:
                bot = call("getMe")["username"]
                print(f"Started @{bot} | catalog-v16.2 | payments off", flush=True)
            if (APP_URL or (os.getenv("BOT_ID") and os.getenv("PORT"))) and not server:
                try:
                    server = miniapp.serve(sys.modules[__name__], DB, bot, TOKEN)
                    cleanup.callback(server.task_dispatcher.shutdown)
                    cleanup.callback(server.close)
                    print(
                        "Mini App URL:",
                        APP_URL or "set DOMAIN or MINI_APP_URL",
                        flush=True,
                    )
                except (OSError, ValueError, ImportError) as err:
                    raise SystemExit(f"Mini App failed to start: {err}") from err
            if next_menu_sync is not None and time.monotonic() >= next_menu_sync:
                try:
                    verified = sync_chat_menu(
                        APP_URL, update=menu_attempt not in (1, 2)
                    )
                except (APIError, requests.RequestException, ValueError) as err:
                    logging.warning("Menu API: %s", type(err).__name__)
                    verified = False
                with db:
                    put(db, "menu_verified", APP_URL if verified else "")
                if verified:
                    next_menu_sync = None
                else:
                    delay = (15, 60, 300)[min(menu_attempt, 2)]
                    menu_attempt += 1
                    logging.info(
                        "Menu verification pending, next check in %s seconds", delay
                    )
                    next_menu_sync = time.monotonic() + delay
            deliver(db)
            offset = db.execute("SELECT offset FROM state WHERE id=1").fetchone()
            busy = db.execute(
                "SELECT 1 FROM queue WHERE status='queued' AND uid IS NOT NULL"
            ).fetchone()
            for u in call(
                "getUpdates",
                offset=offset[0] if offset else 0,
                timeout=1 if busy else 15,
                allowed_updates=["message", "callback_query", "pre_checkout_query"],
            ):
                try:
                    handle(db, u, bot)
                except APIError as e:
                    if e.args[0] not in (400, 403):
                        raise
                with db:
                    db.execute("REPLACE INTO state VALUES(1,?)", (u["update_id"] + 1,))
                deliver(db, 2)
            pause = 2
        except Exception as e:
            logging.warning("Retry: %s", type(e).__name__)
            time.sleep(pause)
            pause = min(60, pause * 2)


if __name__ == "__main__":
    main()
