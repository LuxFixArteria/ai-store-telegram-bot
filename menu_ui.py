"""Adaptive Telegram Bot API UI. No framework required."""

import os
import re
import html

# Optional numeric Telegram IDs, e.g. ICON_SHOP. Admin settings override these.
ICON_IDS = {
    key: os.getenv("ICON_" + key.upper(), "")
    for key in (
        "shop",
        "chatgpt",
        "codex",
        "balance",
        "profile",
        "help",
        "prices",
        "pay",
        "lang",
        "ref",
        "privacy",
        "terms",
        "back",
        "admin",
        "quantity",
        "details",
    )
}


def button(text, target, style=None, icon=None):
    item = {
        "text": re.sub(r"\s*·\s*", " · ", text.strip()),
        "url" if target.startswith("https://") else "callback_data": target,
    }
    if style is not None:
        if style not in ("primary", "success", "danger"):
            raise ValueError(style)
        # Keep legacy style arguments compatible, but use the neutral Telegram theme everywhere.
    if icon:
        if not re.fullmatch("[0-9]{1,20}", str(icon)):
            raise ValueError("Invalid emoji ID")
        item["icon_custom_emoji_id"] = str(icon)
    return item


def row(*args, **kwargs):
    return [button(*args, **kwargs)]


def keyboard(*items, back=None):
    rows = [[item] for item in items]
    if back:
        label, target = back
        rows.append(row(label, target, icon=ICON_IDS["back"]))
    return {"inline_keyboard": rows}


def title(*path):
    return " → ".join(f"<b>{html.escape(label)}</b>" for label in path)


def render(call, chat_id, text, markup, message=None):
    args = dict(chat_id=chat_id, parse_mode="HTML", reply_markup=markup)
    if message and message.get("photo"):
        if len(text.encode("utf-16-le")) <= 2048:
            return call(
                "editMessageCaption",
                message_id=message["message_id"],
                caption=text,
                **args,
            )
        # A long ticket or document cannot fit the Telegram caption limit.
        message = None
    if message:
        args["message_id"] = message["message_id"]
    return call(
        "editMessageText" if message else "sendMessage",
        text=text,
        link_preview_options={"is_disabled": True},
        **args,
    )


class HomeRows(list):
    """Keep the paired shortcuts on the home screen intact."""


def layout(rows):
    if isinstance(rows, HomeRows):
        return {"inline_keyboard": list(rows)}
    return keyboard(*(item for line in rows for item in line))
