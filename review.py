"""Review copy. No payment gateway or live checkout."""

import html
import re
from pathlib import Path
import os

LIMIT_KOPECKS = 1_000_000
REVIEW = os.getenv("PLATEGA_REVIEW", "1") == "1"
SELLER = html.escape(os.getenv("SELLER_DETAILS", "").strip()[:500])
DATE = "22.12.2026"
PRICES = {"plus": 25000, "bundle": 32000, "activation": 7000}


def check_amount(kopecks):
    if type(kopecks) is not int or not 0 < kopecks <= LIMIT_KOPECKS:
        raise ValueError("Сумма должна быть от 0,01 до 10 000 ₽")
    return kopecks


def parse_amount(value):
    """Parse rubles exactly, including amounts pasted with a thousands separator."""
    match = re.fullmatch(
        r"([0-9]{1,5}|[1-9][0-9]?[ \u00a0\u202f][0-9]{3})(?:[.,]([0-9]{1,2}))?",
        value.strip(),
    )
    if not match:
        raise ValueError("Введите сумму в рублях с точностью до копейки")
    whole = int("".join(match[1].split()))
    fraction = int((match[2] or "").ljust(2, "0"))
    return check_amount(whole * 100 + fraction)


DESCRIPTIONS = {
    "plus": (
        "Аккаунт с ChatGPT Plus для работы с текстами, файлами и идеями. Codex не активирован.",
        "A ChatGPT Plus account for writing, files and brainstorming. Codex setup is excluded.",
    ),
    "bundle": (
        "Аккаунт с ChatGPT Plus и активированным Codex для работы с кодом.",
        "A ChatGPT Plus account with Codex activated for coding.",
    ),
    "activation": (
        "Активация Codex по номеру телефона для уже имеющегося аккаунта. Подойдёт, если нужен только этот шаг. Новый аккаунт и подписка в стоимость не входят.",
        "Phone-based Codex activation for an existing account. A new account and subscription are excluded.",
    ),
}
DELIVERY = "После оплаты покупатель получает в зависимости от выбранной позиции аккаунт с ChatGPT Plus без активированного Codex ({plus}), аккаунт с ChatGPT Plus и активированным Codex ({bundle}) или услугу активации Codex по номеру телефона на имеющемся аккаунте без предоставления новой подписки ({activation}). Гарантия магазина для каждой позиции составляет 4 часа с момента выдачи товара или завершения услуги."
WARRANTY = (
    "Гарантия магазина · 4 часа с выдачи товара или завершения услуги.",
    "Store warranty · 4 hours from delivery or service completion.",
)
REFUND = (
    "По вопросу возврата обратитесь в поддержку в течение 24 часов с оплаты (п. 7.4).",
    "For refund requests contact support within 24 hours of payment (§7.4).",
)


def rub(n):
    n = check_amount(n)
    return (str(n // 100) if n % 100 == 0 else f"{n//100},{n%100:02d}") + " ₽"


def delivery(values):
    return DELIVERY.format(**{k: rub(v) for k, v in values.items()})


def prices(ru, values):
    i = 0 if ru else 1
    names = [
        "ChatGPT Plus",
        "ChatGPT Plus + Codex",
        "Активация Codex" if ru else "Codex activation",
    ]
    lines = [
        f"<b>{name}   ·   {rub(values[k])}</b>\n{DESCRIPTIONS[k][i]}"
        for k, name in zip(PRICES, names)
    ]
    lines.extend(
        [
            WARRANTY[i],
            REFUND[i],
            (
                "Оплата отключена. Лимит операции — 10 000 ₽."
                if ru
                else "Payment disabled. Transaction limit is 10,000 ₽."
            ),
        ]
    )
    return "\n\n".join(lines)


def document(kind, bot, values):
    if kind not in ("privacy", "terms"):
        raise ValueError
    project = os.getenv("STORE_NAME", "Falling Soul Shop")[:60] + " (@" + bot + ")"
    source = Path(__file__).with_name(kind + ".txt").read_text("utf8")
    content = source.format(project=project, date=DATE, delivery=delivery(values))
    contact = f"Поддержка · @{html.escape(bot)} · /support"
    if SELLER:
        contact += "\n" + SELLER
    lines = []
    for raw in content.splitlines():
        line = html.escape(raw)
        if re.match(r"^\d+\. ", line):
            line = "\n<b>" + line + "</b>"
        lines.append(line)
    return "\n".join(lines) + "\n\n" + contact
