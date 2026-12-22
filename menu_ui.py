"""Adaptive Telegram Bot API UI. No framework required."""

import os
import re
import html

RICH_MENU = os.getenv("MENU_MODE", "rich").lower() != "inline"
# Shared fallback symbols for Telegram custom emoji, not part of button labels.
MENU_SYMBOLS = {
    "shop": "🛍",
    "profile": "↗️",
    "help": "✋",
    "balance": "👛",
    "lang": "⚙️",
    "privacy": "📥",
    "admin": "🛡",
    "back": "⬅️",
}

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


def storefront(label, url):
    target = {"web_app": {"url": url}} if url else {"callback_data": "shop"}
    return {"text": label, "style": "success", **target}


def rich_button(item):
    if "web_app" in item:
        kind, attr, value = "web_app", "url", item["web_app"]["url"]
    elif "url" in item:
        kind, attr, value = "url", "url", item["url"]
    else:
        kind, attr, value = "callback_data", "data", item["callback_data"]
    style = ' style="success"' if item.get("style") == "success" else ""
    label = html.escape(item["text"])
    if icon := item.get("icon_custom_emoji_id"):
        key = item.get("callback_data", "shop")
        if key == "terms":
            key = "privacy"
        elif key == "a:panel":
            key = "admin"
        elif key == "home" or label.startswith(("Назад", "Back")):
            key = "back"
        fallback = MENU_SYMBOLS.get(key, "🔹")
        label = (
            f'<tg-emoji emoji-id="{html.escape(icon)}">{fallback}</tg-emoji> {label}'
        )
    return f'<tg-button type="{kind}" {attr}="{html.escape(value)}"{style}>{label}</tg-button>'


def rich_menu(text, rows, with_cover=False):
    """Use Telegram's in-message buttons. No row alignment means full width."""
    blocks = []
    rich = {}
    if with_cover:
        blocks.append('<img src="tg://photo?id=cover"/>')
        rich["media"] = [
            {"id": "cover", "media": {"type": "photo", "media": "attach://cover"}}
        ]
    for part in re.split(r"(<blockquote>.*?</blockquote>)", text, flags=re.S):
        part = part.strip().replace("\n", "<br>")
        if part:
            blocks.append(part if part.startswith("<blockquote>") else f"<p>{part}</p>")
    for line in rows:
        buttons = "".join(rich_button(item) for item in line)
        blocks.append(f"<tg-button-row>{buttons}</tg-button-row>")
    rich["html"] = "".join(blocks)
    return rich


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


class Grid(list):
    """Preserve explicit groups on dashboard and settings screens."""


def layout(rows):
    if isinstance(rows, Grid):
        return {"inline_keyboard": list(rows)}
    return keyboard(*(item for line in rows for item in line))
