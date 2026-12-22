"""Offline regression tests. No token, network or production data."""

import hashlib
import main as m

m.APP_URL = ""
m.ui.RICH_MENU = (
    False  # Exercise the native keyboard fallback. See test_menu.py for rich menus.
)
from itertools import count

A, U, V = 101, 202, 303
m.OWNER_HASH = hashlib.sha256(str(A).encode()).hexdigest()
db = m.connect(":memory:")
ids = count(1)
log = []


def api(method, **kw):
    log.append((method, kw))
    return {"message_id": len(log)}


m.call = api
m.time.sleep = lambda _: None


def act(uid, body="", action=None, reply=None, photo=None, seq=None):
    msg = {
        "from": {"id": uid},
        "chat": {"id": uid, "type": "private"},
        "message_id": 100,
        "text": body,
    }
    if photo:
        msg.update(photo=[{"file_id": photo}], caption=body)
        msg.pop("text")
    if reply:
        msg["reply_to_message"] = {"message_id": reply}
    update = {"update_id": seq or next(ids), "message": msg}
    if action:
        update["callback_query"] = {
            "from": {"id": uid},
            "data": action,
            "id": "x",
            "message": msg,
        }
    m.handle(db, update, "bot")
    return log[-1][1]


def click(uid, a):
    return act(uid, action=a)


def drain():
    m.deliver(db)


def num(sql):
    return db.execute(sql).fetchone()[0]


assert "Админ-панель" not in str(act(U, "/start"))
assert "Нет доступа" in act(U, "/admin")["text"]
assert "Нет доступа" in click(U, "a:on")["text"]
assert "паузе" in click(U, "shop")["text"]
click(U, "help")
act(U, "<question>", photo="file-id", seq=501)
drain()
assert num("select count(*) from queue where uid is null") == 1
act(A, "/start")
drain()
assert log[-1][0] == "sendPhoto" and log[-1][1]["chat_id"] == A
assert "&lt;question&gt;" in log[-1][1]["caption"]
mid = len(log)
act(U, "<question>", photo="file-id", seq=501)
assert num("select count(*) from replies") == 1
act(A, "response", reply=mid)
drain()
assert log[-1][1]["chat_id"] == U and "response" in log[-1][1]["text"]
act(U, "followup", reply=len(log))
drain()
assert log[-1][1]["chat_id"] == A and "followup" in log[-1][1]["text"]
click(A, "a:reply:1")
act(A, "second response")
drain()
assert log[-1][1]["chat_id"] == U
click(A, "a:close:1")
assert num("select status from tickets") == "closed"
click(A, "a:on")


def confirm(page):
    return page["reply_markup"]["inline_keyboard"][0][0]["callback_data"]


assert "0 шт." in str(click(U, "shop"))
assert "pay:plus" in str(click(U, "item:plus"))
click(A, "a:m:add:plus")
assert "первый товар" in act(A, "2")["text"]
assert "Нужен текст" in act(A, "")["text"]
assert "2 из 2" in act(A, "one")["text"]
assert m.total(db, 0, "plus") == 0
key = confirm(act(A, "two"))
assert "Нет доступа" in click(U, key)["text"]
click(A, key)
click(A, key)
assert m.total(db, 0, "plus") == 2
assert "url" not in str(click(U, "item:plus")["reply_markup"])
assert "2 шт." in str(click(U, "shop"))
act(V, "/start ref_202")
assert "1" in click(U, "ref")["text"]
act(V, "/stop")
click(A, "a:post")
act(A, "cancel this")
click(A, "a:cancel:1")
click(A, "a:send:1")
assert num("select count(*) from queue where aid=1") == 0
click(A, "a:post")
assert "Получателей: <b>1" in act(A, "News")["text"]
click(V, "a:send:2")
assert num("select count(*) from queue where aid=2") == 0
click(A, "a:send:2")
click(A, "a:send:2")
drain()
assert num("select count(*) from queue where aid=2 and status='sent'") == 1
assert log[-1][1]["chat_id"] == U
assert "принято: 1" in click(A, "a:stats")["text"]
assert "AI tools" in str(click(U, "en"))
assert "No" not in click(U, "profile")["text"]
print(
    "PASS: access, support, photos, delayed admin start, replies, deduplication, pause, referrals, broadcasts, languages"
)
import review

for lang in ("ru", "en"):
    start = click(U, lang)
    assert "Platega test" in start["text"]
    assert "/prices" in start["text"]
    assert "prices" in str(click(U, "profile")["reply_markup"])
    for key in ["privacy", "terms", "help"]:
        assert key in str(start["reply_markup"])
    for key in ["privacy", "terms"]:
        response = act(U, "/" + key)
        content = (
            response["rich_message"]["html"] if key == "terms" else response["text"]
        )
        assert review.DATE in content and "/support" in content
    assert all(str(n) in act(U, "/prices")["text"] for n in (250, 320, 70))
assert review.check_amount(1000000) == 1000000
for bad in (1000001, -1, 0, True, 1.1):
    try:
        review.check_amount(bad)
    except ValueError:
        continue
    raise AssertionError(bad)
print("PASS: review documents, prices, limits")

click(U, "ru")
original = m.total(db, U)
assert "topup" in str(click(U, "balance")["reply_markup"])
assert "10 000 ₽" in click(U, "topup")["text"]
for invalid in ("0", "-1", "10000,01", "10001", "1e3", "100.001"):
    assert "Недопустимая сумма" in act(U, invalid)["text"]
assert "Сумма допустима" in act(U, "10 000,00")["text"]
assert m.total(db, U) == original
print("PASS: chat top-up fallback validates without crediting funds")

click(A, "a:m:find")
assert "202" in act(A, "202")["text"]


def change(action, text, entries=None):
    click(A, "a:m:" + action)
    page = act(A, text)
    for entry in entries or []:
        page = act(A, entry)
    key = confirm(page)
    assert key.startswith("a:m:ok:")
    click(A, key)
    click(A, key)


change("credit:202", "50,23")
change("debit:202", "10.01")
assert m.total(db, U) == 4022 and m.total(db, V) == 0
click(A, "a:m:debit:202")
assert "Недостаточно" in act(A, "41")["text"]
click(A, "a:m:credit:202")
assert "Допустимо" in act(A, "10001")["text"]
change("set:plus", "3", ["three"])
change("sub:plus", "2")
change("send:202:plus", "voucher <test>")
assert m.total(db, 0, "plus") == 0 and m.total(db, U) == 4022
assert "недоступна" in click(A, "a:m:send:202:plus")["text"]
drain()
assert (
    sum(
        1
        for _, args in log
        if args.get("chat_id") == U and "voucher &lt;test&gt;" in args.get("text", "")
    )
    == 1
)
assert num("select count(*) from queue where body like '%voucher%'") == 0
assert "отправлено" in click(A, "a:m:log")["text"]
print("PASS: ledger, delivery, stock, owner, replay")


def reject(*args, **kwargs):
    raise m.APIError(403)


def timeout(*args, **kwargs):
    raise m.requests.Timeout()


change("add:plus", "1", ["four"])
for failure, expected in [(reject, 1), (timeout, 0)]:
    change("send:202:plus", "test")
    m.call = failure
    m.deliver(db, 1)
    m.call = api
    drain()
    assert m.total(db, 0, "plus") == expected
print("PASS: failed delivery rollback and ambiguous timeout")

assert "item:bundle" in str(click(U, "section:chatgpt"))
assert "item:activation" not in str(click(U, "section:chatgpt"))
assert "item:activation" in str(click(U, "section:codex"))
for lang in ("ru", "en"):
    click(U, lang)
    for sku in m.PRODUCTS:
        card = click(U, "item:" + sku)
        assert "url" not in str(card["reply_markup"])
        start = len(log)
        alert = click(U, "pay:" + sku)
        assert (
            len(log) == start + 1 and alert["show_alert"] and "Platega" in alert["text"]
        )
assert "Нет доступа" in click(V, "a:install")["text"]


def icons_api(method, **kw):
    if method == "getStickerSet":
        return {"stickers": [{"custom_emoji_id": "123"}, {"custom_emoji_id": "456"}]}
    return api(method, **kw)


m.call = icons_api
assert "123" in str(click(A, "a:install"))
assert "456" in str(click(U, "section:codex"))


def restricted(method, **kw):
    if "icon_custom_emoji_id" in str(kw):
        raise m.APIError(400)
    return api(method, **kw)


m.call = restricted
assert "icon_custom_emoji_id" not in str(click(U, "shop"))
assert m.pref(db, "logos") == "off"
print("PASS: sections, payment alerts, logo permissions and fallback")

from unittest.mock import patch

with patch.object(m, "TOKEN", "fake"), patch.object(
    m.http, "post"
) as upload, patch.object(
    m,
    "call",
    side_effect=[
        m.APIError(400),
        {"stickers": [{"custom_emoji_id": "123"}, {"custom_emoji_id": "456"}]},
    ],
):
    upload.return_value.json.return_value = {"ok": True}
    assert m.install_icons("ExampleBot", A)["codex"] == "456"
    for _, png, _ in upload.call_args.kwargs["files"].values():
        assert png[16:24] == bytes.fromhex("0000006400000064")
    assert upload.call_args.kwargs["data"]["sticker_type"] == "custom_emoji"
print("PASS: custom emoji upload payload")

m.call = api
click(U, "ru")
for sku in m.PRODUCTS:
    page = click(U, "item:" + sku + ":5")
    rows = page["reply_markup"]["inline_keyboard"]
    assert all(len(r) == 1 for r in rows)
    assert all("style" not in b for line in rows for b in line)
    assert str(5 * review.PRICES[sku] // 100) in rows[0][0]["text"]
    assert "item:" + sku + ":6" in str(click(U, rows[1][0]["callback_data"]))
    assert "1 ×" in str(click(U, "item:" + sku + ":0"))
assert "31 ×" in str(click(U, "item:bundle:99999"))
assert "Нет доступа" in click(U, "a:icon:balance")["text"]
click(A, "a:icon:balance")
m.handle(
    db,
    {
        "update_id": next(ids),
        "message": {
            "from": {"id": A},
            "chat": {"id": A, "type": "private"},
            "text": "x",
            "entities": [{"type": "custom_emoji", "custom_emoji_id": "123456789"}],
        },
    },
    "bot",
)
assert "123456789" in str(click(U, "home")["reply_markup"])
assert "123456789" in str(click(U, "item:plus")["reply_markup"])
print("PASS: quantity layout, price preview, menu emoji")

click(U, "ru")
for sku in m.PRODUCTS:
    card = click(U, "details:" + sku)["text"]
    assert (
        review.DESCRIPTIONS[sku][0] in card and "4 часа" in card and "24 часов" in card
    )
for lang in ("ru", "en"):
    click(U, lang)
    for action in ("privacy", "terms", "terms:2"):
        result = click(U, action)
        content = result.get("text") or result["rich_message"]["html"]
        assert "/support" in content and "terms:2" not in str(result["reply_markup"])
        if action != "privacy":
            assert (
                review.delivery(review.PRICES) in content
                and "7.4." in content
                and "10.1." in content
            )
            assert content.count("/support") == 1 and "24 часов" in content
        assert "ваш сайт" not in content and "Укажите актуальную" not in content
print("PASS: warranty, descriptions, document pages and refund window")

click(U, "ru")
assert "Нет доступа" in click(U, "a:m:price:plus")["text"]
for sku in m.PRODUCTS:
    assert "Изменить цену" in str(click(A, "a:m:item:" + sku))
    change("price:" + sku, "459,75")
    assert "459,75 ₽" in str(click(U, "item:" + sku))
    assert "919,50 ₽" in str(click(U, "item:" + sku + ":2"))
    assert "459,75 ₽" in click(U, "prices")["text"]
    assert "459,75 ₽" in click(U, "terms")["rich_message"]["html"]
click(A, "a:m:price:plus")
assert "Допустимая" in act(A, "10000.01")["text"]
assert m.price_list(db)["plus"] == 45975
print("PASS: owner-only synchronized prices, fractional amounts, cap")

for user, actions in [
    (
        U,
        [
            "home",
            "shop",
            "section:chatgpt",
            "item:bundle",
            "qty:plus:2",
            "details:plus",
            "help",
            "prices",
            "privacy",
            "terms",
            "terms:2",
            "profile",
            "lang",
            "balance",
        ],
    ),
    (
        A,
        [
            "a:panel",
            "a:m:stock",
            "a:m:item:plus",
            "a:icons",
            "a:list:0",
            "a:view:1",
            "a:reply:1",
        ],
    ),
]:
    for action in actions:
        result = click(user, action)
        assert log[-1][0] == "editMessageText", action
        rows = result["reply_markup"]["inline_keyboard"]
        if action == "home":
            assert list(map(len, rows)) == [1, 2, 2, 1, 1, 1]
        elif action in ("profile", "lang", "a:panel", "a:icons", "currency"):
            assert (
                2 in map(len, rows) and max(map(len, rows)) == 2 and len(rows[-1]) == 1
            )
        else:
            assert all(len(row) == 1 for row in rows), action
        if action != "home":
            assert "style" not in rows[-1][0], action
        for line in rows:
            assert "  ·" not in line[0]["text"]
            assert "·  " not in line[0]["text"]
for who in (A, U):
    rows = click(who, "ru")["reply_markup"]["inline_keyboard"]
    assert list(map(len, rows)) == [1, 2, 2, 1, 1, 1] + ([1] if who == A else [])
    assert rows[0][0]["text"] == "Открыть магазин" and rows[0][0]["style"] == "success"
    assert rows[4][0]["text"] == "Политика конфиденциальности"
    assert rows[5][0]["text"] == "Пользовательское соглашение"
    assert [b["callback_data"] for b in rows[1]] == ["profile", "help"]
    assert [b["callback_data"] for b in rows[2]] == ["balance", "lang"]
    assert rows[3][0]["callback_data"] == "ref"
    assert "USDT" not in str(rows)
print("PASS: paired home shortcuts, full document labels and in-place navigation")

click(U, "ru")
rows = click(U, "shop")["reply_markup"]["inline_keyboard"]
assert [r[0]["callback_data"] for r in rows] == [
    "item:plus",
    "item:bundle",
    "item:activation",
    "home",
]
assert rows[0][0]["text"] == "ChatGPT Plus · 459,75 ₽ · 0 шт."
assert "style" not in rows[-1][0]
change("add:bundle", "2", ["five", "six"])
rows = click(U, "shop")["reply_markup"]["inline_keyboard"]
assert all("style" not in b for line in rows for b in line)
assert rows[1][0]["text"] == "ChatGPT Plus + Codex · 459,75 ₽ · 2 шт."
print("PASS: live price and stock rows, mixed availability")


def legacy(method, **kwargs):
    if "rich_message" in kwargs:
        raise m.APIError(400)
    return api(method, **kwargs)


m.call = legacy
click(U, "terms")
assert [x[0] for x in log[-2:]] == ["editMessageText", "sendMessage"]
assert all(len(x[1]["text"]) <= 4096 for x in log[-2:])
assert "1.1." in log[-2][1]["text"] and "10.1." in log[-1][1]["text"]
print("PASS: complete terms in one rich message or automatic fallback")

for _, payload in log:
    for line in payload.get("reply_markup", {}).get("inline_keyboard", []):
        for b in line:
            if "style" in b:
                assert b["style"] == "success" and b["text"] in (
                    "Открыть магазин",
                    "Open store",
                )
print("PASS: green storefront, neutral secondary actions")

unit = confirm(click(A, "a:m:labels:bundle"))
assert "five" in click(A, unit)["text"]
assert "Нет доступа" in click(U, unit)["text"]
click(A, "a:m:add:plus")
act(A, "2")
act(A, "unfinished")
click(A, "a:panel")
assert num("select count(*) from intake") == 0
assert num("select count(*) from stock_labels where used_by is null") == 2
change("add:activation", "2", ["service one", "service two"])
print("PASS: item details, permissions, cancellation, service stock")

m.call = api
assert "a:roles" in str(act(A, "/admin"))
click(A, "a:roles:add")
assert "защищены" in act(A, str(A))["text"]
click(A, "a:roles:add")
grant = confirm(act(A, str(V)))
assert "Нет доступа" in click(V, grant)["text"]
click(A, grant)
assert m.can_manage(db, V) and m.owner(db) == A
assert "a:m:stock" in str(act(V, "/admin")) and "a:roles" not in str(act(V, "/admin"))
for action in ["a:roles", "a:roles:add", "a:roles:remove", grant]:
    assert "Только владелец" in click(V, action)["text"]
assert not m.can_manage(db, U)
click(V, "a:m:price:bundle")
staff_key = confirm(act(V, "123"))
click(A, "a:m:price:plus")
own_key = confirm(act(A, "222"))
click(V, staff_key)
click(A, own_key)
assert m.price_list(db)["plus"] == 22200 and m.price_list(db)["bundle"] == 12300
click(V, "a:m:price:plus")
stale = confirm(act(V, "333"))
click(A, "a:roles:remove")
remove = confirm(act(A, str(V)))
click(A, remove)
click(A, grant)
assert not m.can_manage(db, V) and m.owner(db) == A
assert "Нет доступа" in click(V, stale)["text"]
assert "Нет доступа" in act(V, "/admin")["text"]
assert m.price_list(db)["plus"] == 22200
print(
    "PASS: owner-only grant/revoke, replay, independent operations and revoked access"
)

assert (
    num(
        "SELECT count(*) FROM queue JOIN panel_notice ON queue.id=panel_notice.qid WHERE status='queued'"
    )
    == 0
)
click(A, "a:roles:add")
fresh = confirm(act(A, str(V)))
click(A, fresh)
click(A, fresh)
m.deliver(db, 1)
assert log[-1][1]["chat_id"] == V and confirm(log[-1][1]) == "a:panel"
drain()
assert any(
    x.get("chat_id") == A and "Telegram принял" in x.get("text", "") for _, x in log
)
assert "a:m:stock" in str(click(V, "a:panel"))
assert "a:m:stock" in str(act(V, "/start admin"))
assert "a:m:stock" not in str(act(U, "/start admin"))
assert "Только владелец" in click(V, "a:roles:resend:303")["text"]
assert "a:roles:resend:303" in str(click(A, "a:roles"))
click(A, "a:roles:resend:303")
m.call = reject
m.deliver(db, 1)
m.call = api
drain()
assert "отклонил" in log[-1][1]["text"] and m.can_manage(db, V)
print(
    "PASS: instant panel, revoke before delivery, duplicate grant, owner feedback, direct access"
)

import re

click(A, "a:m:add:plus")
assert "1 из 10" in act(A, "10")["text"]
for i in range(10):
    page = act(A, f"Описание {i}\nДополнение <{i}>", seq=80000 + i)
    if i < 9:
        assert f"{i+2} из 10" in page["text"]
assert m.total(db, 0, "plus") == 0
key = confirm(page)
result = click(A, key)
codes = re.findall(r"[A-Z][0-9]{4}", result["text"])
assert len(set(codes)) == 10
click(A, key)
assert m.total(db, 0, "plus") == 10
assert "Дополнение &lt;0&gt;" in click(A, confirm(click(A, "a:m:labels:plus")))["text"]
assert (
    num(
        "select count(*) from stock_details join stock_labels on id=unit where used_by is null"
    )
    == 14
)
assert (
    num(
        "select count(*) from stock_details join stock_labels on id=unit where used_by is not null"
    )
    == 1
)
click(A, "a:m:add:bundle")
act(A, "2")
act(A, "one", seq=90000)
act(A, "one", seq=90000)
assert num("select json_array_length(items) from intake") == 1
click(A, "home")
print("PASS: 10 separate entries, multiline data, unique numbers, no double submit")
for legacy_action in ("home", "profile", "currency", "USDT", "RUB"):
    page = str(click(U, legacy_action))
    assert "USDT" not in page and "Валюта" not in page and "currency" not in page
for action in ("a:lookup", "a:low:3", "a:metrics:7"):
    assert "Нет доступа" in click(U, action)["text"]
click(A, "a:lookup")
assert "не найден" in act(A, "xyz")["text"]
order = act(A, codes[0].lower())["text"]
assert "На складе" in order and codes[0] in order and "Описание" not in order
click(A, "a:low:5")
assert m.pref(db, f"threshold:{A}") == "5"
assert "5 шт." in click(A, "a:low")["text"]
for days in (1, 7, 30):
    assert "Успешные выдачи" in click(A, f"a:metrics:{days}")["text"]
assert "a:lookup" in str(click(A, "a:panel"))
url = "https://example.org/"
expected = {"type": "web_app", "text": "Магазин", "web_app": {"url": url}}
with patch.object(
    m, "call", side_effect=[{"type": "default"}, True, expected]
) as telegram:
    assert m.sync_chat_menu(url)
    assert telegram.call_args_list[1].args == ("setChatMenuButton",)
    assert telegram.call_args_list[1].kwargs == {"menu_button": expected}
with patch.object(m, "call", return_value=expected) as telegram:
    assert m.sync_chat_menu(url)
    assert telegram.call_count == 1
print("PASS: currency removed, order lookup, low stock, metrics, verified default menu")

with patch.object(
    m,
    "call",
    side_effect=[
        {"type": "default"},
        True,
        {"type": "default"},
        dict(expected, web_app={"url": url.rstrip("/")}),
    ],
) as telegram:
    assert not m.sync_chat_menu(url)
    assert m.sync_chat_menu(url, update=False)
    assert telegram.call_count == 4
