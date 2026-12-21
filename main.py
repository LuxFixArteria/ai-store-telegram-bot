"""Small Telegram storefront. All payments and delivery take place on FunPay."""
import os, json, time, sqlite3, logging, html
import requests

SHOP = "https://funpay.com/users/12088170/"
BRAND = html.escape(os.getenv("STORE_NAME", "Falling Soul Shop")[:60])
TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TOKEN")
DB = os.getenv("DB_PATH", "store.sqlite3")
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
    unavailable=tr("Оплата временно недоступна","Payments temporarily unavailable")
    if action=="shop":
        keys=[[b(f"{item[0 if lang=='ru' else 1]}  ·  {item[2]} ₽","item:"+sku)]
              for sku,item in PRODUCTS.items()]
        return f"<b>{BRAND}  /  {tr('Каталог','Catalog')}</b>\n\n{unavailable}",keys+[back]
    if action.startswith("item:") and action[5:] in PRODUCTS:
        sku=action[5:]
        ru,en,rub=PRODUCTS[sku]
        title=tr(ru,en)
        return (f"<b>{title}</b>\n\n{tr('Цена','Price')}: <b>{rub} ₽</b>\n"
                f"{tr('Способ оплаты','Payment method')}: Telegram Stars\n\n{unavailable}",
                [[b("☆  "+unavailable,"stars:"+sku)],[b(tr("‹ Каталог","‹ Catalog"),"shop")],back])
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
        "balance":f"<b>{account}: {balance}</b>\n\n"+tr("Пополнение и оплата временно недоступны.","Top-ups and payments are temporarily unavailable."),
        "help":tr("Выберите товар в каталоге. Оплата через Telegram Stars пока отключена. Никому не сообщайте пароль или код входа.",
                  "Select a product. Telegram Stars payments are disabled. Never share passwords or login codes."),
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
    "plus":("ChatGPT Plus","ChatGPT Plus",250),
    "bundle":("ChatGPT Plus + Codex","ChatGPT Plus + Codex",320),
    "activation":("Активация Codex","Codex activation",70),
}


def stars_invoice(uid,sku,amount_xtr,order_id):
    """Build only. The live bot does not issue invoices or approve checkout."""
    if type(amount_xtr) is not int or amount_xtr<=0:
        raise ValueError("Set a positive integer price in Stars")
    title=PRODUCTS[sku][0]
    return dict(chat_id=uid,title=title,description=title,
                payload=f"order:{order_id}:{uid}:{sku}",currency="XTR",
                provider_token="",prices=[dict(label=title,amount=amount_xtr)])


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
    if cb.get("data","").startswith("stars:"):
        lang=db.execute("SELECT lang FROM users WHERE uid=?",(uid,)).fetchone()
        call("answerCallbackQuery",callback_query_id=cb["id"],show_alert=True,
             text="Payments temporarily unavailable" if lang and lang[0]=="en" else "Оплата временно недоступна")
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
