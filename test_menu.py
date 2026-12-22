"""Rich message menu regression tests using simulated Bot API replies."""

from itertools import count
from unittest.mock import patch
import hashlib
import json
import re
import main as m


def run():
    owner, buyer = 100, 200
    db = m.connect(":memory:")
    events = count(1)
    results = []
    m.OWNER_HASH = hashlib.sha256(str(owner).encode()).hexdigest()
    m.APP_URL = "https://test.bothost.tech/"
    m.BRAND = "Falling Soul Shop"
    m.ui.RICH_MENU = True
    with patch.object(m, "TOKEN", "fake"), patch.object(m.http, "post") as upload:
        upload.return_value.json.return_value = {"ok": True, "result": True}
        m.call(
            "sendRichMessage",
            chat_id=buyer,
            rich_message=m.ui.rich_menu("Demo", [], True),
        )
        args = upload.call_args.kwargs
        assert args["files"]["cover"][0] == "banner.jpg"
        assert (
            json.loads(args["data"]["rich_message"])["media"][0]["media"]["media"]
            == "attach://cover"
        )
        symbols = list(m.ui.MENU_SYMBOLS)
        pack = {
            "stickers": [
                {"custom_emoji_id": str(1000 + i)} for i in range(len(symbols))
            ]
        }
        with patch.object(m, "call", side_effect=[m.APIError(400), pack]):
            icons = m.install_icons("ExampleBot", owner, True)
        files = upload.call_args.kwargs["files"]
        assert set(files) == set(symbols)
        assert all(
            png[16:24] == bytes.fromhex("0000006400000064")
            for _, png, _ in files.values()
        )
        assert upload.call_args.kwargs["data"]["needs_repainting"] == "true"
        assert icons["terms"] == icons["privacy"]

    def api(method, **kw):
        if method == "getStickerSet":
            return pack
        results.append((method, kw))
        return {"message_id": 25}

    m.call = api

    def act(uid, text):
        event = {"update_id": next(events)}
        message = {
            "message_id": 25,
            "chat": {"type": "private", "id": uid},
            "from": {"id": uid},
        }
        if text.startswith("/"):
            event["message"] = dict(message, text=text)
        else:
            event["callback_query"] = {
                "id": "cb",
                "from": message["from"],
                "message": message,
                "data": text,
            }
        m.handle(db, event, "ExampleBot")
        return results[-1]

    assert "Нет доступа" in str(act(buyer, "a:menuicons"))
    assert "Нет доступа" in str(act(buyer, "/app"))
    assert "test.bothost.tech/health" in str(act(owner, "/app"))
    act(owner, "a:menuicons")
    method, reply = act(buyer, "/start")
    assert method == "sendRichMessage"
    rich = reply["rich_message"]["html"]
    rows = re.findall(r"<tg-button-row>(.*?)</tg-button-row>", rich)
    assert [row.count("<tg-button ") for row in rows] == [1, 2, 2, 1, 1, 1]
    assert 'type="web_app" url="https://test.bothost.tech/" style="success"' in rows[0]
    assert rich.count("style=") == 1 and rich.count("<tg-emoji ") == 7
    assert "a:panel" not in rich and "a:panel" in str(act(owner, "/start"))
    for data in (
        "profile",
        "lang",
        "currency",
        "home",
        "ref",
        "shop",
        "item:plus",
        "qty:plus:2",
        "balance",
        "help",
    ):
        method, reply = act(buyer, data)
        assert method == "editMessageText" and reply["message_id"] == 25
        assert "<tg-button-row>" in reply["rich_message"]["html"]
    rich = act(buyer, "balance")[1]["rich_message"]["html"]
    assert "Пополнить баланс" in rich and "10 000 ₽" in rich
    assert 'type="web_app" url="https://test.bothost.tech/?topup=1"' in rich
    m.APP_URL = ""
    assert 'type="callback_data" data="shop"' in str(act(buyer, "/start"))

    def legacy(method, **params):
        if "rich_message" in params:
            raise m.APIError(400)
        return api(method, **params)

    m.call = legacy
    method, reply = act(buyer, "/start")
    assert method == "sendPhoto"
    button = reply["reply_markup"]["inline_keyboard"][0][0]
    assert button["style"] == "success" and button["icon_custom_emoji_id"] == "1000"

    def no_icons(method, **params):
        if "tg-emoji" in str(params) or "icon_custom_emoji_id" in str(params):
            raise m.APIError(400)
        return api(method, **params)

    m.call = no_icons
    method, reply = act(buyer, "/start")
    assert method == "sendRichMessage" and "tg-emoji" not in str(reply)
    assert "success" in str(reply) and m.pref(db, "logos") == "off"
    db.close()
    print(
        "PASS: rich buttons, owner-only pack, Mini App and chat navigation, legacy and icon fallbacks"
    )


if __name__ == "__main__":
    run()
