# AI Store

Python 3.11+, Telegram Bot API, long polling, SQLite.

Bothost: main branch, main.py, python main.py. Install requirements.txt.
Use BOT_TOKEN in the hosting panel. Never commit tokens. Use one process and no webhook.
Optional STORE_NAME (default Falling Soul Shop), DB_PATH (default store.sqlite3). Use a persistent volume for DB_PATH.
Commands: /start, /shop, /profile, /help. To test offline run python test_store.py.

Catalog prices are in RUB only. Stars invoices are not sent. All checkout queries are rejected. Set separate XTR prices and implement verified fulfillment before enabling payments. No wallet top-ups, payments, referral payouts or delivery inside Telegram. The currency switch changes display only.

