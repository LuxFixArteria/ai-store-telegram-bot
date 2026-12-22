"""Small, read-only WSGI surface shared by the bot and the local preview."""

from contextlib import closing
import html
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import parse_qsl, urlsplit

import review

ROOT = Path(__file__).parent
FILES = {
    "/": "web/index.html",
    "/index.html": "web/index.html",
    "/app.js": "web/app.js",
    "/app.css": "web/app.css",
    "/soul.webp": "web/soul.webp",
    "/chatgpt.png": "icons/chatgpt.png",
    "/codex.png": "icons/codex.png",
    "/latin.woff2": "web/manrope-latin-wght-normal.woff2",
    "/cyrillic.woff2": "web/manrope-cyrillic-wght-normal.woff2",
}
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css",
    ".js": "text/javascript",
    ".webp": "image/webp",
    ".png": "image/png",
    ".woff2": "font/woff2",
}


def public_url(value):
    if not value:
        return ""
    url = urlsplit(value)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or re.search(r"\s|\\", value)
    ):
        raise ValueError(
            "MINI_APP_URL must be an HTTPS origin, e.g. https://shop.example.org"
        )
    return "https://" + url.netloc + "/"


def configured_url(env):
    """Bothost exports DOMAIN without a scheme. An explicit HTTPS URL takes precedence."""
    explicit = env.get("MINI_APP_URL", "").strip()
    if explicit:
        return public_url(explicit)
    host = env.get("DOMAIN", "").strip().rstrip("/")
    if not host or "." not in host:
        return ""
    if not re.fullmatch(r"(?:https://)?[a-zA-Z0-9.-]+", host):
        return ""
    return public_url(host if host.startswith("https://") else "https://" + host)


def identity(raw, token):
    """Only accept Telegram-signed launch data for this bot, for one hour."""
    if not token or not raw or len(raw) > 10000:
        return None
    try:
        pairs = parse_qsl(
            raw, strict_parsing=True, keep_blank_values=True, max_num_fields=32
        )
        fields = dict(pairs)
        if len(pairs) != len(fields):
            return None
        signature = fields.pop("hash")
        data = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
        key = hmac.digest(b"WebAppData", token.encode(), "sha256")
        expected = hmac.digest(key, data.encode(), "sha256").hex()
        if (
            not hmac.compare_digest(expected, signature)
            or not -30 <= time.time() - int(fields["auth_date"]) <= 3600
        ):
            return None
        user = json.loads(fields["user"])
        uid = user["id"]
        if type(uid) is int and 0 < uid < 2**63:
            return uid, str(user.get("first_name") or "Telegram")[:64]
    except (KeyError, ValueError, TypeError, RecursionError):
        return None


def application(store, path, bot, token=None):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    assets = {
        url: (TYPES[Path(file).suffix], (ROOT / file).read_bytes())
        for url, file in FILES.items()
    }

    def query(db, route, actor):
        if route == "/api/me":
            uid, name = actor
            row = db.execute("SELECT joined FROM users WHERE uid=?", (uid,)).fetchone()
            return dict(
                name=name,
                joined=row[0] if row else None,
                balance=store.total(db, uid),
                history=store.ledger(db, uid),
                id=str(uid),
            )
        prices = store.price_list(db)
        if route != "/api/catalog":
            content = review.document(route.split("/")[-1], bot, prices)
            return {"text": html.unescape(re.sub("</?b>", "", content))}
        items = [
            dict(
                id=sku,
                name=name,
                category=category,
                price=prices[sku],
                stock=store.total(db, 0, sku),
                description=review.DESCRIPTIONS[sku][0],
            )
            for sku, (name, category) in store.PRODUCTS.items()
        ]
        return dict(
            brand=html.unescape(store.BRAND),
            bot=bot,
            items=items,
            review=review.REVIEW,
            warranty=review.WARRANTY[0],
            refund=review.REFUND[0],
            limit=review.LIMIT_KOPECKS,
            paused=store.pref(db, "open") != "yes",
        )

    def app(env, start):
        route = env["PATH_INFO"]

        def send(status, body=b"", mime="application/json; charset=utf-8"):
            cache = "no-store" if route.startswith("/api/") else "no-cache"
            start(
                status,
                [
                    ("Content-Type", mime),
                    ("Content-Length", str(len(body))),
                    ("Cache-Control", cache),
                    ("X-Content-Type-Options", "nosniff"),
                    ("Referrer-Policy", "no-referrer"),
                    (
                        "Content-Security-Policy",
                        "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'",
                    ),
                ],
            )
            return [body] if env["REQUEST_METHOD"] != "HEAD" else []

        if route == "/api/topup/preview":
            # Only validate the amount. This endpoint never creates a payment
            # or writes to the balance, even if review labels are turned off.
            if env["REQUEST_METHOD"] != "POST":
                return send("405 Method Not Allowed")
            if not identity(env.get("HTTP_X_TELEGRAM_INIT_DATA"), token):
                return send("401 Unauthorized")
            if env.get("CONTENT_TYPE", "").split(";")[0].lower() != "text/plain":
                return send("415 Unsupported Media Type")
            try:
                length = int(env.get("CONTENT_LENGTH") or "0")
                if not 1 <= length <= 64:
                    return send("400 Bad Request")
                raw = env["wsgi.input"].read(length)
                if len(raw) != length:
                    return send("400 Bad Request")
                amount = review.parse_amount(raw.decode("utf-8"))
            except ValueError:
                return send("400 Bad Request")
            return send("200 OK", json.dumps({"kopecks": amount}).encode())

        if env["REQUEST_METHOD"] not in ("GET", "HEAD"):
            return send("405 Method Not Allowed")
        if route == "/health":
            return send("200 OK", b'{"ok":true}')
        if route in assets:
            mime, data = assets[route]
            return send("200 OK", data, mime)
        if route not in ("/api/catalog", "/api/me", "/api/privacy", "/api/terms"):
            return send("404 Not Found")
        actor = None
        if route == "/api/me":
            actor = identity(env.get("HTTP_X_TELEGRAM_INIT_DATA"), token)
            if not actor:
                return send("401 Unauthorized")
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                db.execute("BEGIN")
                payload = query(db, route, actor)
        except (sqlite3.Error, ValueError, OSError):
            return send("503 Service Unavailable")
        return send("200 OK", json.dumps(payload, ensure_ascii=False).encode())

    return app


def serve(store, path, bot, token=None, preview=False):
    from waitress import create_server
    import threading

    port = int(os.getenv("PORT", "8080"))
    server = create_server(
        application(store, path, bot, token),
        host="127.0.0.1" if preview else "0.0.0.0",
        port=port,
        threads=4,
        max_request_body_size=16384,
    )
    print(f"Mini App · http://127.0.0.1:{port}", flush=True)
    if preview:
        server.run()
    else:
        threading.Thread(target=server.run, daemon=True, name="miniapp").start()
    return server


if __name__ == "__main__":
    from tempfile import TemporaryDirectory
    import main

    with TemporaryDirectory() as folder:
        path = Path(folder) / "preview.db"
        main.connect(path).close()
        serve(main, path, "fallingsoul_shopbot", preview=True)
