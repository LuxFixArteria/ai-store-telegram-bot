# AI Store

Python 3.11+, Telegram Bot API, long polling, SQLite.

Bothost: main branch, main.py, python main.py. Install requirements.txt.
Use BOT_TOKEN in the hosting panel. Never commit tokens. Use one process and no webhook.
Optional STORE_NAME (default DEWSTORE), DB_PATH (default store.sqlite3). Use a persistent volume for DB_PATH.
Commands: /start, /shop, /profile, /help. To test offline run python test_store.py.

The catalog links to FunPay. Check offer IDs in main.py regularly. No wallet top-ups, payments, referral payouts or delivery inside Telegram. The currency switch changes display only.
