"""Review copy. No payment gateway or live checkout."""

import html
import os

LIMIT_KOPECKS = 1_000_000
REVIEW = os.getenv("PLATEGA_REVIEW", "1") == "1"
SELLER = html.escape(os.getenv("SELLER_DETAILS", "").strip()[:500])
DATE = "21.12.2026"
PRICES = {"plus": 25000, "bundle": 32000, "activation": 7000}


def check_amount(kopecks):
    if type(kopecks) is not int or not 0 < kopecks <= LIMIT_KOPECKS:
        raise ValueError("Сумма должна быть от 0,01 до 10 000 ₽")
    return kopecks


def prices(ru):
    names = [
        "ChatGPT Plus",
        "ChatGPT Plus + Codex",
        "Активация Codex" if ru else "Codex activation",
    ]
    lines = [
        f"{name}   <b>{check_amount(PRICES[k]) // 100} ₽</b>"
        for k, name in zip(("plus", "bundle", "activation"), names)
    ]
    note = (
        "Цены проекта за одну позицию. Разница между комплектом и базовым вариантом — 70 ₽. "
        "Codex уже входит в Plus. Состав отдельной услуги активации уточняется. "
        "До уточнения условий продажа недоступна.\n\nЛимит одной операции — 10 000 ₽. "
        "Пополнение и оплата в боте отключены."
        if ru
        else "Project prices per item. The bundle costs 70 RUB more. Codex is already included in Plus. "
        "The separate activation service is pending clarification. Sales are unavailable until the terms are confirmed.\n\n"
        "Limit per transaction: 10,000 RUB. No top-ups or payments in this bot."
    )
    return "\n\n".join(lines) + "\n\n" + note


def document(key, ru, bot):
    project = f"Falling Soul Shop · @{html.escape(bot)}"
    details = SELLER or (
        "Проект документа. Сведения о продавце ещё не указаны."
        if ru
        else "Draft. Seller details are pending."
    )
    header = f"{project}\n{DATE}\n{details}\n\n"
    if key == "privacy":
        return header + (
            """<b>1. Какие данные мы получаем</b>
При запуске бот сохраняет числовой Telegram ID, дату регистрации, язык, выбранную валюту и, при переходе по приглашению, ID пригласившего. Также сохраняется выбор о получении объявлений.

<b>2. Как используются данные</b>
Эти сведения нужны для профиля, подсчёта приглашений, доставки объявлений и ответов. Для работы поддержки сохраняются текст, подписи, идентификаторы фото в Telegram, время, статус и история обращения. Мы также храним технические идентификаторы сообщений и статусы доставки для защиты от повторов.

<b>3. Кто имеет доступ</b>
Администратор проекта получает обращения в личном чате с ботом. Сообщения проходят через Telegram. База размещена на сервере BotHost. Не отправляйте реквизиты карты, пароли, коды входа или документы. Бот не запрашивает платёжные данные.

<b>4. Срок и управление данными</b>
Автоматического удаления по сроку нет. Для запроса доступа, исправления или удаления данных обратитесь через /support. Удаление переписки в Telegram само по себе не удаляет записи в базе проекта. Копии сообщений в Telegram регулируются правилами платформы.

<b>5. Уведомления</b>
Отключить объявления можно через /stop или в профиле. Это не отключает ответы на ваши обращения. Текущая редакция доступна по /privacy."""
            if ru
            else """<b>Data and purpose</b>
We store your Telegram ID, join date, language, currency, referral link attribution and notification preference for your profile, referrals and announcements. Support history includes texts, captions, Telegram photo IDs, timestamps and ticket status. Message IDs and delivery records prevent duplicates.

<b>Access</b>
Telegram handles messages. BotHost hosts the database. Tickets are sent to the administrator in a private bot chat. Do not send passwords, codes, identity documents or card details. The bot does not request payment credentials.

<b>Retention and choices</b>
There is no automatic expiration. Use /support to request access, correction or deletion. Deleting your Telegram chat does not delete database records. Telegram copies are subject to platform rules. Use /stop to disable announcements without disabling support. See /privacy for the current text."""
        )
    return header + (
        """<b>1. Назначение сервиса</b>
Бот показывает каталог цифровых предложений и принимает обращения. Он не является официальным приложением OpenAI. Доступ к функциям сторонних сервисов регулируют их собственные условия.

<b>2. Цены и заказы</b>
Цены проекта указаны в рублях в /prices. Показ цены не подтверждает наличие товара. Внутри бота нет оплаты, пополнения баланса или автоматического оформления заказа. Лимит одной операции — 10 000 ₽. Просмотр каталога и обращение в поддержку бесплатны.

<b>3. Сторонние площадки</b>
При переходе на внешнюю площадку проверьте продавца, итоговую сумму, срок доступа, наличие и способ выдачи. Условия внешнего предложения могут отличаться. Не оплачивайте заказ, если условия неясны.

<b>4. Помощь и возвраты</b>
По вопросам ранее оформленного заказа отправьте через /support номер заказа, описание проблемы и ожидаемое решение. Для заказа с внешней площадки также используйте её механизм обращения или спора. Условия возврата определяются применимыми правилами и законом. Это соглашение не ограничивает обязательные права покупателя.

<b>5. Использование бота</b>
Не рассылайте спам и не передавайте чужие данные. Приглашения учитываются без денежных выплат. Текущая версия доступна по /terms."""
        if ru
        else """<b>Service</b>
This independent catalog and support bot is not an official OpenAI application. Third-party terms apply to their services.

<b>Pricing</b>
Project prices in RUB are listed at /prices and do not guarantee availability. No orders, payments or top-ups are processed in the bot. The transaction limit is 10,000 RUB. Browsing and support are free.

<b>External offers and refunds</b>
Check the seller, total, availability, access duration and delivery method before ordering elsewhere. External terms may differ. For an existing order send its number and issue to /support. You can also use the original platform's dispute process. Applicable law and platform rules govern refunds. Mandatory consumer rights remain unaffected.

<b>Use</b>
Do not spam or submit other people's data. Referrals have no cash rewards. The current text is available at /terms."""
    )
