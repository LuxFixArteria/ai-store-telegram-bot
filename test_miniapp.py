"""Offline checks with a temporary store. No contact with Telegram."""

from pathlib import Path
from io import BytesIO
from tempfile import TemporaryDirectory
import hmac
import json
import time
from urllib.parse import urlencode

import main
import miniapp


def signed(uid, age=0):
    data = {
        "user": json.dumps({"id": uid, "first_name": "Demo"}),
        "auth_date": str(int(time.time()) - age),
    }
    key = hmac.digest(b"WebAppData", b"offline", "sha256")
    body = f"auth_date={data['auth_date']}\nuser={data['user']}"
    return urlencode(dict(data, hash=hmac.digest(key, body.encode(), "sha256").hex()))


def run():
    with TemporaryDirectory() as temp:
        path = Path(temp) / "preview.db"
        db = main.connect(path)
        with db:
            db.execute("INSERT INTO users(uid) VALUES (10)")
            db.execute(
                "INSERT INTO movements(customer,target,sku,delta) VALUES (10,10,'',3525),(11,11,'',54321),(0,0,'plus',2)"
            )
            db.execute(
                "INSERT INTO stock_details(unit,body) VALUES (1,'private inventory')"
            )
            db.execute(
                "INSERT INTO queue(body,status) VALUES ('private ticket','sending')"
            )
        app = miniapp.application(main, path, "examplebot", "offline")

        def fetch(route, status=200, raw="", method="GET", data=b"", mime="text/plain"):
            result = []
            body = b"".join(
                app(
                    dict(
                        PATH_INFO=route,
                        REQUEST_METHOD=method,
                        HTTP_X_TELEGRAM_INIT_DATA=raw,
                        CONTENT_LENGTH=str(len(data)),
                        CONTENT_TYPE=mime,
                        **{"wsgi.input": BytesIO(data)},
                    ),
                    lambda s, h: result.append((s, dict(h))),
                )
            )
            assert int(result[0][0][:3]) == status, (route, result)
            if route.startswith("/api/"):
                assert result[0][1]["Cache-Control"] == "no-store"
                assert b"private" not in body
            return json.loads(body) if body and route.startswith("/api/") else body

        for file in miniapp.FILES:
            assert fetch(file)
        for file in ("/.env", "/main.py", "/preview.db", "/../main.py", "/api/admin"):
            fetch(file, 404)
        fetch("/api/catalog", 405, method="POST")
        item = fetch("/api/catalog")["items"][0]
        assert item["price"] == 25000 and item["stock"] == 2
        with db:
            main.put(db, "price:plus", "45550")
            db.execute(
                "INSERT INTO movements(customer,target,sku,delta) VALUES (0,0,'plus',-1)"
            )
        item = fetch("/api/catalog")["items"][0]
        assert item["price"] == 45550 and item["stock"] == 1
        assert "455,50" in fetch("/api/terms")["text"]
        assert "/support" in fetch("/api/privacy")["text"]
        assert db.execute("SELECT status FROM queue").fetchone()[0] == "sending"
        raw = signed(10)
        me = fetch("/api/me", raw=raw)
        assert me["balance"] == 3525 and me["id"] == "10"
        preview = "/api/topup/preview"
        movements = db.execute("SELECT * FROM movements ORDER BY id").fetchall()
        assert fetch("/api/catalog")["limit"] == 1_000_000
        assert "от 0,01 до 10 000 ₽" in fetch("/api/terms")["text"]
        fetch(preview, 405, raw)
        fetch(preview, 415, raw, "POST", b"100", "application/json")
        for value, expected in (
            ("0,01", 1),
            ("10.1", 1010),
            ("500", 50000),
            ("9999.99", 999999),
            ("10 000", 1000000),
            ("10\u00a0000,00", 1000000),
            ("10000.00", 1000000),
        ):
            result = fetch(
                preview, 200, raw, "POST", value.encode(), "text/plain;charset=UTF-8"
            )
            assert result == {"kopecks": expected}
        for invalid in (
            b"",
            b" ",
            b"0",
            b"0.0",
            b"0,00",
            b"-1",
            b"+500",
            b"10000.01",
            b"10 000,01",
            b"10001",
            b"99999",
            b"100000",
            b"0.001",
            b"1,234",
            b"1e3",
            b"NaN",
            b"Infinity",
            b"1,0.0",
            b"1\n2",
            b"1 0",
            b"\xff",
            b"9" * 100,
            b"10000.00000000001",
            b'{"amount":1,"id":11}',
        ):
            fetch(preview, 400, raw, "POST", invalid)
        assert fetch("/api/me", raw=raw) == me
        assert db.execute("SELECT * FROM movements ORDER BY id").fetchall() == movements
        for invalid in (
            "",
            raw[:-1],
            raw + "&user=other",
            signed(10, 4000),
            signed(10, -500),
            raw + "&id=11",
        ):
            fetch("/api/me", 401, invalid)
            fetch(preview, 401, invalid, "POST", b"100")
        assert fetch("/health") == b'{"ok":true}'
        assert miniapp.configured_url({}) == ""
        assert (
            miniapp.configured_url({"DOMAIN": "store.bothost.tech"})
            == "https://store.bothost.tech/"
        )
        assert (
            miniapp.configured_url({"DOMAIN": "https://store.bothost.ru/"})
            == "https://store.bothost.ru/"
        )
        assert miniapp.configured_url({"DOMAIN": "user@malformed.test"}) == ""
        main.APP_URL = miniapp.configured_url(
            {"MINI_APP_URL": "https://example.org", "DOMAIN": "other.example"}
        )
        main.ui.RICH_MENU = False
        body, rows = main.accepted(db, 10, None, {"text": "/balance"}, "examplebot")
        assert "10 000 ₽" in body
        assert rows[0][0]["text"] == "Пополнить баланс"
        assert rows[0][0]["web_app"]["url"] == "https://example.org/?topup=1"
        main.BRAND = "Falling Soul Shop"
        calls = []
        main.call = lambda method, **kwargs: calls.append((method, kwargs))
        msg = dict(chat={"id": 10, "type": "private"}, message_id=123, text="/start")
        msg["from"] = {"id": 10}
        main.handle(db, {"update_id": 1, "message": msg}, "examplebot")
        method, params = calls[-1]
        assert method == "sendPhoto" and params["photo"].is_file()
        assert (
            params["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"]
            == "https://example.org/"
        )
        msg["photo"] = [{"file_id": "test"}]
        main.handle(
            db,
            {
                "update_id": 2,
                "callback_query": {
                    "id": "a",
                    "message": msg,
                    "from": msg["from"],
                    "data": "item:plus",
                },
            },
            "examplebot",
        )
        assert (
            calls[-1][0] == "editMessageCaption" and "455,50" in calls[-1][1]["caption"]
        )
        main.accepted(db, 10, None, {"text": "/start support"}, "examplebot")
        assert (
            db.execute("SELECT action FROM draft WHERE uid=10").fetchone()[0] == "help"
        )
        assert (
            "35,25"
            in main.accepted(db, 10, None, {"text": "/start profile"}, "examplebot")[0]
        )
        db.close()
    print(
        "PASS: Mini App assets, isolation, live prices and stock, signed profile, banner, caption editing, support and top-up limits"
    )


if __name__ == "__main__":
    run()
