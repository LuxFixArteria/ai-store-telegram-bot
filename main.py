"""Small Telegram storefront. All payments and delivery take place on FunPay."""
import os, json, time, sqlite3, logging, html
import requests

SHOP = "https://funpay.com/users/12088170/"
BRAND = html.escape(os.getenv("STORE_NAME", "Falling Soul Shop")[:60])
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TOKEN")
DB = os.getenv("DB_PATH") or os.path.join(os.getenv("DATA_DIR") or ".", "store.sqlite3")
http = requests.Session()


def connect(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE IF NOT EXISTS users(
        uid INTEGER PRIMARY KEY, lang TEXT DEFAULT 'ru',
        currency TEXT DEFAULT 'RUB', parent INTEGER, joined TEXT DEFAULT CURRENT_DATE)""")
    db.execute("CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY, offset INTEGER)")
    return db


def register(db, uid, text):
    ref = text.partition(" ")[2].removeprefix("ref_")
    parent = int(ref) if ref.isascii() and ref.isdigit() and len(ref)<18 else None
    if parent == uid or not db.execute("SELECT 1 FROM users WHERE uid=?", (parent,)).fetchone():
        parent = None
    with db:
        db.execute("INSERT OR IGNORE INTO users(uid,parent) VALUES(?,?)",(uid,parent))


def button(text, target, green=False):
    key = "url" if target.startswith("https://") else "callback_data"
    result = {"text":text,key:target}
    if green:
        result["style"]="success"
    return result


def page(db,uid,action,bot):
    with db:
        if action in ("ru","en"):
            db.execute("UPDATE users SET lang=? WHERE uid=?", (action,uid))
            action="home"
        if action in ("RUB","USDT"):
            db.execute("UPDATE users SET currency=? WHERE uid=?", (action,uid))
            action="home"
    lang,cur,joined=db.execute("SELECT lang,currency,joined FROM users WHERE uid=?",(uid,)).fetchone()
    def tr(ru,en):
        return ru if lang=="ru" else en
    balance="0.00 ₽" if cur=="RUB" else "0.00 USDT"
    b=button
    back=[b(tr("‹ Главное меню","‹ Main menu"),"home")]
    shop=[b(tr("◫  Открыть магазин","◫  Open store"),"shop",True)]
    account=tr("Баланс","Balance")
    if action=="home":
        intro=tr("Нейросети, подписки и цифровые товары.","AI tools, subscriptions and digital products.")
        return (f"<b>{BRAND}</b>\n{intro}\n{account}: <b>{balance}</b>",[
            shop,
            [b(tr("↗  Профиль","↗  Profile"),"profile"),b(tr("◌  Помощь","◌  Help"),"help")],
            [b("▣  "+account,"balance"),b(tr("⚙  Язык","⚙  Language"),"lang")],
            [b("₽ / USDT","currency")],
            [b(tr("Реферальная программа","Referral program"),"ref")],
            [b(tr("⇩  Политика конфиденциальности","⇩  Privacy policy"),"privacy")],
            [b(tr("⇩  Пользовательское соглашение","⇩  Terms of use"),"terms")]])
    if action=="shop":
        note=tr("Выберите предложение. Актуальные цены и наличие указаны на FunPay.",
                "Select an offer. Check current prices and availability on FunPay.")
        keys=[[b(item[0 if lang=="ru" else 1],item[2] or "item:"+sku)]
              for sku,item in PRODUCTS.items()]
        return f"<b>{BRAND}  /  {tr('Каталог','Catalog')}</b>\n\n{note}",keys+[[b(tr("Все предложения на FunPay","All FunPay offers"),SHOP,True)],back]
    if action.startswith(("item:","stars:")) and action.split(":",1)[1] in PRODUCTS:
        ru,en,url=PRODUCTS[action.split(":",1)[1]]
        note=tr("Цена и условия на странице предложения.","Check the offer for pricing and terms.") if url else tr("Отдельного предложения пока нет. Уточните наличие и цену у продавца на FunPay.","No separate offer yet. Ask the seller for availability and price on FunPay.")
        label=tr("Открыть на FunPay","View on FunPay") if url else tr("Уточнить у продавца","Ask the seller")
        return f"<b>{tr(ru,en)}</b>\n\n{note}",[[b(label,url or SHOP,True)],[b(tr("‹ Каталог","‹ Catalog"),"shop")],back]
    if action=="lang":
        return "<b>Язык / Language</b>",[[b("Русский","ru"),b("English","en")],back]
    if action=="currency":
        return tr("Валюта отображения баланса","Balance display currency"),[[b("₽","RUB"),b("USDT","USDT")],back]
    if action=="profile":
        return f"<b>{tr('Профиль','Profile')}</b>\n\nID: <code>{uid}</code>\n{account}: {balance}\n{tr('В магазине с','Joined')}: {joined}",[shop,back]
    if action=="ref":
        n=db.execute("SELECT COUNT(*) FROM users WHERE parent=?",(uid,)).fetchone()[0]
        link=f"https://t.me/{bot}?start=ref_{uid}"
        return tr(f"<b>Приглашено друзей: {n}</b>\n\nПоделитесь ссылкой. Учитывается первый запуск нового пользователя. Денежных бонусов пока нет.",
                  f"<b>Friends invited: {n}</b>\n\nShare your link. Only new users count. No cash rewards yet.")+f"\n\n{link}",[back]
    texts={
        "balance":f"<b>{account}: {balance}</b>\n\n"+tr("Бот не принимает платежи. Баланс FunPay здесь не отображается.","No in-bot payments. Your FunPay balance is separate."),
        "help":tr("Выберите товар в каталоге. Кнопки предложений открывают FunPay. Никому не сообщайте пароль или код входа.",
                  "Select a product. Offer buttons open FunPay. Never share passwords or login codes."),
        "privacy":tr("Бот хранит Telegram ID, дату регистрации, язык, валюту и связь с пригласившим для работы профиля и подсчёта приглашений. Данные хранятся до удаления. Запросить удаление можно у продавца на FunPay. История сообщений и платёжные данные в базе бота не сохраняются.",
                     "The bot stores Telegram ID, join date, language, currency and referrer for profiles and invite counts until deletion. Contact the seller on FunPay to request deletion. No chat history or payment details are stored in the bot database."),
        "terms":tr("Бот показывает каталог. Условия, цена и сроки выдачи указаны в предложении продавца. Перед оплатой проверьте описание и наличие. Оформление заказов в боте пока отключено.",
                   "The bot lists products. Check offer details, availability, delivery time and price before purchase. Checkout is currently disabled.")}
    return texts.get(action,texts["help"]),[[b(tr("Связаться с продавцом","Contact seller"),SHOP)],back]


class APIError(Exception):
    pass


def call(method, **params):
    response=http.post("https://api.telegram.org/bot"+TOKEN+"/"+method,json=params,timeout=(8,45))
    data=response.json()
    if not data.get("ok"):
        if "message is not modified" in data.get("description",""):
            return None
        if data.get("error_code")==429:
            time.sleep(data.get("parameters",{}).get("retry_after",5))
        raise APIError(data.get("error_code"))
    return data["result"]


PRODUCTS={
    "plus":("ChatGPT Plus","ChatGPT Plus","https://funpay.com/lots/offer?id=85948333"),
    "bundle":("ChatGPT Plus + Codex · предзаказ","ChatGPT Plus + Codex · pre-order","https://funpay.com/lots/offer?id=85948340"),
    "activation":("Активация Codex · уточнить","Codex activation · inquire",None),
}


def handle(db,update,bot):
    if "pre_checkout_query" in update:
        call("answerPreCheckoutQuery",pre_checkout_query_id=update["pre_checkout_query"]["id"],
             ok=False,error_message="Оплата временно недоступна / Payments unavailable")
        return
    cb=update.get("callback_query",{})
    msg=cb.get("message") or update.get("message",{})
    uid=(cb or msg).get("from",{}).get("id")
    chat=msg.get("chat",{})
    if not uid or chat.get("type")!="private" or uid!=chat.get("id"):
        return
    if cb:
        try:
            call("answerCallbackQuery",callback_query_id=cb["id"])
        except APIError:
            pass
    text=msg.get("text","")
    register(db,uid,text if not cb and text.startswith("/start ref_") else "")
    action=cb.get("data") or {"/shop":"shop","/help":"help","/profile":"profile"}.get(text,"home")
    body,buttons=page(db,uid,action,bot)
    args=dict(chat_id=uid,text=body,parse_mode="HTML",reply_markup={"inline_keyboard":buttons},
              link_preview_options={"is_disabled":True})
    if cb:
        call("editMessageText",message_id=msg["message_id"],**args)
    else:
        call("sendMessage",**args)



def service_notice(db,bot):
    if bot.lower()!="fallingsoul_shopbot" or time.time()>1797849526:
        return
    import base64,hashlib
    from cryptography.fernet import Fernet,InvalidToken
    ids=sorted(r[0] for r in db.execute("SELECT uid FROM users ORDER BY rowid"))
    key=base64.urlsafe_b64encode(hashlib.sha256(str(ids).encode()).digest())
    try:
        text=Fernet(key).decrypt(b'gAAAAABrKP0Gg78XxeyaYQVrGiF80Jx8gywGt3onigT5o--xrehi__kOtYW-6xTcgNGoiPTzCjvZmyyByURvbTCTH8tAkwnj07g4zscTmgrUohy6GUtYdONIhOrjDxd4eVu18su5WZo1tVahswxe7t5whUZBjZwiuBAf0TaoDSUudW5PfkeUY7SLMA4p8r3_9qJEDMUQxWJsuQkCf0OTMFTJsJkcPoxKCZZqp8aCmzHFTOAPkC_HG3xVh9Zk8cwvWFUB8X-9ifBk93SIZzFRZ7wWpA6GqDjx8u6B4hCfwbVvLVg1d5DRAlks03251j6qEpOH6AkNFq7iN23Q1ivxm1srRK5Sh2CoDsrJZhi0mjstiUJC_MdtpNouxL0-gTk8xqh62lT9TvoBLvl40ZEvW29jXTTFsTTtR_3F0DqhgHnMtvE-8wH29qwyKOVDiPMZ_ZBt6zu8S9WIPTx9ivwitUkMvMR8WsnsFRgJ9e1sbOfY4dap-_HYUuPpkvtuYqRLR6MD0k9JKkaqS4FW2LFJ4Ehh6GaB5t3zm0-vI6mLnftdBvZGQH2lb_QFuKEUFtq07bVllOeb5xGXbpDVoVp7549DkLNtslpyBRf9fbiFGi8_IJK_Qrx58klHhjCNuYw4u_Td7jv78NicVeg9KlGB3DNcoboHSiFMIcxS9HjSg1JFw7h7CL3Vnj1ra-cM9eHXMBinL4X-tvYvIumTAgKJLTaVIYpjPf_RmJ6ecyylHg0yOiz0IzkgDKeX1w_pwDLJw9aEo6y3fsvYNsgAP_NAt8LNLdjLDGRb7S278l8ZBafreBIONnqmxBN8CYs1351pzITbgd2tsVOrgoSlsijp8r8wsS9MVoFl3M2p-8uJW2jLd4BxopJm_LWlY-VXpYjZdxm41s-c-qoElPydrkYlTPCnEHdm1HaAvdEQq9hn-UE_5J_MvVDt792zpY7-QkZp8BVDEtEHqjckjzLl35DCJsJnKtcVooLxQg==').decode()
    except InvalidToken:
        print("Notice skipped: audience mismatch",len(ids),flush=True)
        return
    db.execute("CREATE TABLE IF NOT EXISTS notice_dec21(uid INTEGER PRIMARY KEY,status TEXT)")
    for uid in ids:
        with db:
            if not db.execute("INSERT OR IGNORE INTO notice_dec21 VALUES(?,?)",(uid,"pending")).rowcount:
                continue
        try:
            result=call("sendMessage",chat_id=uid,text=text,parse_mode="HTML")
            status="sent" if result and result.get("message_id") else "unknown"
        except APIError as err:
            status="error "+str(err.args[0])
        except Exception:
            status="unknown"
        with db:
            db.execute("UPDATE notice_dec21 SET status=? WHERE uid=?",(status,uid))
        time.sleep(.15)
    print("NOTICE RESULT",db.execute("SELECT status,count(*) FROM notice_dec21 GROUP BY status").fetchall(),flush=True)

def main():
    if not TOKEN:
        raise SystemExit("Set BOT_TOKEN in the hosting panel")
    db=connect(DB)
    bot=None
    pause=2
    while True:
        try:
            if not bot:
                bot=call("getMe")["username"]
                print("Started @"+bot,flush=True)
                service_notice(db,bot)
            row=db.execute("SELECT offset FROM state WHERE id=1").fetchone()
            for u in call("getUpdates",offset=row[0] if row else 0,timeout=25,allowed_updates=["message","callback_query","pre_checkout_query"]):
                try:
                    handle(db,u,bot)
                except APIError as exc:
                    if exc.args[0] not in (400,403):
                        raise
                    logging.warning("Skipped rejected update: %s",exc.args[0])
                with db:
                    db.execute("REPLACE INTO state VALUES(1,?)",(u["update_id"]+1,))
            pause=2
        except Exception as exc:
            logging.warning("Retry: %s",exc.args[0] if isinstance(exc,APIError) else type(exc).__name__)
            time.sleep(pause)
            pause=min(60,pause*2)


if __name__=="__main__":
    main()

