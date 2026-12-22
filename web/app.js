"use strict";
const $ = (s) => document.querySelector(s);
const dlg = $("dialog"),
  body = $("#body"),
  list = $("#list"),
  query = $("#query");
const sorts = [
  "По умолчанию",
  "Сначала дешевле",
  "Сначала дороже",
  "Сначала в наличии",
];
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const icon = (id) => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const rub = (n) =>
  (n / 100).toLocaleString("ru-RU", {
    minimumFractionDigits: n % 100 ? 2 : 0,
  }) + " ₽";
let openTopup = new URLSearchParams(location.search).get("topup") === "1";
let tg,
  data,
  tab = openTopup ? "profile" : "shop",
  filter = "all",
  order = 0,
  product,
  quantity,
  fetching = false,
  profileRequest = 0;
let saved = new Set();
try {
  saved = new Set(JSON.parse(localStorage.getItem("soul.saved.v1") || "[]"));
} catch {}
const pick = (id) => data.items.find((p) => p.id === id);
const logo = (p) =>
  `<span class="logo ${p.id}"><img src="/${p.category}.png" alt="">${p.id === "bundle" ? icon("star") : ""}</span>`;
const status = (p) =>
  `<span class="stock ${p.stock > 0 ? "live" : ""}">${p.stock > 0 ? `В наличии · ${p.stock} шт.` : "Нет в наличии"}</span>`;
const save = (p) =>
  `<button class="save" data-save="${p.id}" aria-pressed="${saved.has(p.id)}" aria-label="В избранное · ${esc(p.name)}">${icon("heart")}</button>`;
const link = (route, title, i = "help", cls = "solid") =>
  `<a class="${cls}" href="https://t.me/${data.bot}?start=${route}" data-link>${icon(i)}${title}</a>`;
const support = () => link("support", "Написать в поддержку");
const action = (a, text, i) =>
  `<button data-action="${a}">${icon(i)}${text}${icon("next")}</button>`;
const docs = () =>
  `<div class="choices">${action("privacy", "Политика конфиденциальности", "shield")}${action("terms", "Пользовательское соглашение", "doc")}</div>`;
const error = `<div class="box empty"><b>Не удалось загрузить данные</b><p>Проверьте соединение и попробуйте ещё раз.</p><button class="secondary" data-action="retry">Повторить</button></div>`;

function backButton() {
  if (tg?.isVersionAtLeast("6.1"))
    tg.BackButton[
      dlg.open || tab !== "shop" || !$("#find").hidden ? "show" : "hide"
    ]();
}
function back() {
  if (dlg.open) dlg.close();
  else if (tab !== "shop") navigate("shop");
  else clearSearch();
}
function initTelegram() {
  if (tg || !window.Telegram?.WebApp) return;
  tg = window.Telegram.WebApp;
  tg.ready();
  tg.expand();
  if (tg.isVersionAtLeast("6.9")) {
    tg.setHeaderColor("#090910");
    tg.setBackgroundColor("#090910");
  }
  if (tg.isVersionAtLeast("7.10")) tg.setBottomBarColor("#090910");
  if (tg.isVersionAtLeast("6.1")) tg.BackButton.onClick(back);
  backButton();
  if (tab === "profile" && data) profile();
}
initTelegram();
window.addEventListener("load", initTelegram);
dlg.addEventListener("close", () => {
  product = null;
  backButton();
});
dlg.addEventListener("click", (e) => {
  if (e.target === dlg) dlg.close();
});
function modal(html) {
  body.innerHTML = html;
  if (!dlg.open) dlg.showModal();
  dlg.scrollTop = 0;
  backButton();
}
async function api(route, headers = {}, payload) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 9000);
  try {
    const res = await fetch("/api/" + route, {
      headers,
      method: payload === undefined ? "GET" : "POST",
      body: payload,
      signal: controller.signal,
      cache: "no-store",
    });
    if (!res.ok) throw Error(String(res.status));
    return await res.json();
  } finally {
    clearTimeout(timeout);
  }
}
function drawList() {
  if (!data) return;
  const needle = query.value.trim().toLowerCase();
  const items = data.items.filter((p) =>
    tab === "saved"
      ? saved.has(p.id)
      : (filter === "all" || filter === p.category) &&
        p.name.toLowerCase().includes(needle),
  );
  if (order)
    items.sort((a, b) =>
      order === 1
        ? a.price - b.price
        : order === 2
          ? b.price - a.price
          : b.stock - a.stock,
    );
  list.innerHTML =
    items
      .map(
        (
          p,
        ) => `<article class="card"><button class="item" data-item="${p.id}">${logo(p)}
 <span class="info"><b>${esc(p.name)}</b>${status(p)}<span class="price">${rub(p.price)}</span></span></button>${save(p)}</article>`,
      )
      .join("") ||
    (tab === "saved"
      ? `<div class="box empty">${icon("heart")}<b>Здесь появятся любимые товары</b><p>Нажмите на сердце в каталоге. Список хранится на этом устройстве.</p><button class="solid" data-tab="shop">Открыть каталог</button></div>`
      : `<div class="box empty">${icon("search")}<b>Ничего не найдено</b><button class="secondary" data-action="reset">Сбросить фильтры</button></div>`);
}
function details(id, qty = 1) {
  const p = pick(id);
  product = id;
  const max = Math.floor(data.limit / p.price);
  quantity = Math.max(1, Math.min(qty, max));
  modal(`${logo(p)}${save(p)}<div><h2 id="modalName">${esc(p.name)}</h2>${status(p)}</div>
 <p>${esc(p.description)}</p><div class="box"><div class="line"><b>${rub(p.price)} / шт.</b>
 <div class="actions"><button aria-label="Уменьшить" class="step" data-delta="-1" ${quantity === 1 ? "disabled" : ""}>−</button>
 <b>${quantity}</b><button aria-label="Увеличить" class="step" data-delta="1" ${quantity === max ? "disabled" : ""}>+</button></div></div>
 <div class="line"><p>Итого</p><strong>${rub(quantity * p.price)}</strong></div>
 ${p.stock && quantity > p.stock ? "<p>Выбрано больше, чем есть в наличии.</p>" : ""}</div>
 <p>${esc(data.warranty)}</p><button class="solid" data-action="pay">${icon("wallet")}Оплата недоступна</button>${link("support", "Задать вопрос", "help", "secondary")}`);
}
function help() {
  $("#helpPage").innerHTML =
    `<h2>Помощь</h2><div class="box accent"><h2>Есть вопрос?</h2><p>Отправьте боту сообщение или фото с подписью. Ответ придёт в тот же чат.</p>${support()}</div>
 <details class="box"><summary>Как выбрать товар?</summary>Откройте карточку и сверьте состав. В комплекте Plus + Codex уже есть активация. Для отдельной активации нужен свой аккаунт.</details>
 <details class="box"><summary>Как пополнить баланс?</summary>В профиле нажмите «Пополнить баланс». Выберите готовую сумму или введите свою от 0,01 до ${rub(data.limit)} за одно пополнение. Пока можно только проверить сумму. Оплата отключена.</details>
 <details class="box"><summary>Гарантия и возврат</summary>${esc(data.warranty)} ${esc(data.refund)}</details>${docs()}`;
}
function topup(initial = "") {
  const limit = rub(data.limit);
  const presets = [100, 500, 1000, 2000, 5000, data.limit / 100];
  modal(`<h2 id="modalName">Пополнить баланс</h2>
    <form id="topup" novalidate>
      <label for="amount">Сумма пополнения</label>
      <div class="amount-field">
        <input id="amount" type="text" inputmode="decimal" autocomplete="off" placeholder="0,00" aria-describedby="range amountError">
        <span>₽</span>
      </div>
      <p id="range">От 0,01 до ${limit} за одно пополнение</p>
      <div class="presets">${presets.map((n) => `<button type="button" data-rubles="${n}">${rub(n * 100)}</button>`).join("")}</div>
      <p id="amountError" role="alert" hidden></p>
      <button type="submit" class="solid">Проверить сумму</button>
      <p class="note">Оплата пока отключена. Баланс не изменится.</p>
    </form>`);
  const form = $("#topup"),
    input = $("#amount"),
    message = $("#amountError"),
    submit = form.querySelector('[type="submit"]');
  const buttons = form.querySelectorAll("[data-rubles]");
  const showError = (text) => {
    message.textContent = text;
    message.hidden = !text;
  };
  function validate() {
    const raw = input.value.trim();
    const parts =
      /^([0-9]{1,5}|[1-9][0-9]?[ \u00a0\u202f][0-9]{3})(?:[.,]([0-9]{1,2}))?$/.exec(
        raw,
      );
    let error = "",
      amount = 0;
    if (parts) {
      amount =
        Number(parts[1].replace(/\s/g, "")) * 100 +
        Number((parts[2] || "").padEnd(2, "0"));
      if (!amount) error = "Минимальная сумма — 0,01 ₽.";
      else if (amount > data.limit) error = `Сумма превышает лимит ${limit}.`;
    } else if (raw) {
      error = `Введите от 0,01 до ${limit} с точностью до копейки.`;
    }
    for (const button of buttons)
      button.setAttribute(
        "aria-pressed",
        Number(button.dataset.rubles) * 100 === amount,
      );
    input.setAttribute("aria-invalid", Boolean(error));
    showError(error);
    submit.disabled = !raw || Boolean(error);
    return !submit.disabled;
  }
  for (const button of buttons)
    button.onclick = () => {
      input.value = button.dataset.rubles;
      validate();
    };
  input.value = initial;
  input.oninput = validate;
  validate();
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (input.disabled || !validate()) return;
    const value = input.value.trim();
    for (const control of form.elements) control.disabled = true;
    submit.textContent = "Проверяем…";
    try {
      const result = await api(
        "topup/preview",
        { "X-Telegram-Init-Data": tg.initData },
        value,
      );
      if (!dlg.open || !form.isConnected) return;
      modal(`<h2 id="modalName">Сумма в пределах лимита</h2>
        <div class="box accent"><div class="line">Пополнение<strong>${rub(result.kopecks)}</strong></div>
        <p>Лимит за одну операцию — ${limit}.</p></div>
        <p>Оплата пока отключена. Деньги не списаны, баланс не изменился.</p>
        <button class="solid" id="changeAmount">Изменить сумму</button>
        <button class="secondary" data-action="close">Вернуться в профиль</button>`);
      $("#changeAmount").onclick = () => topup(value);
    } catch (e) {
      for (const control of form.elements) control.disabled = false;
      submit.textContent = "Проверить сумму";
      if (e.message === "401")
        showError("Откройте магазин заново через Telegram.");
      else if (e.message === "400")
        showError(`Введите от 0,01 до ${limit} с точностью до копейки.`);
      else showError("Не удалось проверить сумму. Попробуйте ещё раз.");
    }
  };
}
async function profile() {
  const el = $("#profile"),
    request = ++profileRequest;
  let card = `<div class="box accent"><h2>Войдите через Telegram</h2><p>Чтобы увидеть свой баланс и историю, откройте Mini App кнопкой в чате с ботом.</p>${link("profile", "Перейти в бот", "person")}</div>`;
  if (tg?.initData) {
    el.innerHTML = '<div class="loading"></div>';
    try {
      const me = await api("me", { "X-Telegram-Init-Data": tg.initData });
      card = `<div class="box accent"><h2>${esc(me.name)}</h2><p>ID ${esc(me.id)} ${me.joined ? " · с " + esc(me.joined) : ""}</p><div class="line">Баланс<strong>${rub(me.balance)}</strong></div>
 <button class="solid" data-action="topup">${icon("wallet")}Пополнить баланс</button></div>
 <div class="box"><b>Последние операции</b><p class="document">${me.history === "—" ? "Операций пока нет" : esc(me.history)}</p></div>${link("profile", "Настройки в боте", "person", "secondary")}`;
      if (openTopup && request === profileRequest && tab === "profile") {
        openTopup = false;
        if (!dlg.open) topup();
      }
    } catch (e) {
      if (e.message !== "401") card = error;
    }
  }
  if (request === profileRequest)
    el.innerHTML = `<h2>Профиль</h2>${card}${docs()}`;
}
function navigate(id) {
  if (id !== "profile") openTopup = false;
  if (dlg.open) dlg.close();
  tab = id;
  document
    .querySelectorAll(".page")
    .forEach((el) => (el.hidden = el.id !== id));
  document
    .querySelectorAll("nav button")
    .forEach((el) =>
      el.dataset.tab === id
        ? el.setAttribute("aria-current", "page")
        : el.removeAttribute("aria-current"),
    );
  list.hidden = !!data && !(tab === "shop" || tab === "saved");
  if (data) {
    if (tab === "profile") profile();
    if (tab === "helpPage") help();
    if (!list.hidden) drawList();
  }
  window.scrollTo(0, 0);
  backButton();
}
async function load() {
  if (fetching) return;
  fetching = true;
  try {
    const next = await api("catalog");
    const first = !data;
    const changed = JSON.stringify(next) !== JSON.stringify(data);
    data = next;
    $("#brand").textContent = document.title = data.brand;
    $("footer").textContent = [
      data.paused ? "Заказы на паузе" : "Оплата отключена",
      data.review ? "Platega test" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    if (first) navigate(tab);
    else if (changed) {
      drawList();
      if (product && dlg.open && pick(product)) details(product, quantity);
    }
  } catch {
    if (!data) {
      list.hidden = false;
      list.innerHTML = error;
    } else
      $("footer").textContent =
        "Нет связи · цены и остатки могут быть устаревшими";
  } finally {
    fetching = false;
  }
}
function selectFilter(value) {
  filter = value;
  document
    .querySelectorAll("#chips button")
    .forEach((b) => b.setAttribute("aria-pressed", b.dataset.filter === value));
  drawList();
}
function clearSearch() {
  $("#find").hidden = true;
  query.value = "";
  drawList();
  backButton();
}
async function documentPage(id) {
  const title =
    id === "terms"
      ? "Пользовательское соглашение"
      : "Политика конфиденциальности";
  product = null;
  modal(
    `<h2 id="modalName">${title}</h2><div class="document">Загрузка…</div>`,
  );
  const target = body.querySelector(".document");
  try {
    target.textContent = (await api(id)).text;
  } catch {
    target.innerHTML = `<button class="secondary" data-action="${id}">Повторить загрузку</button>`;
  }
}
const actions = {
  topup,
  close: () => dlg.close(),
  retry: () => (tab === "profile" && data ? profile() : load()),
  reset: () => {
    selectFilter("all");
    clearSearch();
  },
  search: () => {
    navigate("shop");
    $("#find").hidden = false;
    query.focus();
    backButton();
  },
  clear: clearSearch,
  sort: () =>
    modal(
      `<h2 id="modalName">Сортировка</h2><div class="choices">${sorts.map((v, i) => `<button data-order="${i}" aria-pressed="${order === i}">${v}${order === i ? icon("check") : ""}</button>`).join("")}</div>`,
    ),
  guide: () =>
    modal(
      `<h2 id="modalName">Как это работает</h2><div class="box"><b>01 · Выберите товар</b><p>Фильтры помогут найти нужный раздел. Откройте карточку, чтобы сравнить состав и цену.</p><b>02 · Сохраните на потом</b><p>Нажмите на сердце. Избранное останется на этом устройстве.</p><b>03 · Уточните детали</b><p>Оплата пока отключена. С вопросами можно обратиться в чат поддержки.</p></div><button class="solid" data-tab="helpPage">Перейти в помощь</button>`,
    ),
  pay: () => {
    product = null;
    modal(
      `<h2 id="modalName">Оплата недоступна</h2><p>Оплата через Platega уже настраивается. Деньги не списаны.</p><button class="solid" data-action="close">Понятно</button>`,
    );
  },
  privacy: () => documentPage("privacy"),
  terms: () => documentPage("terms"),
};
query.addEventListener("input", drawList);
document.addEventListener("click", (e) => {
  const b = e.target.closest("button,a");
  if (!b) return;
  const d = b.dataset;
  if (tg?.isVersionAtLeast("6.1")) tg.HapticFeedback.selectionChanged();
  if ("link" in d && tg?.initData && tg.isVersionAtLeast("6.1")) {
    e.preventDefault();
    tg.openTelegramLink(b.href);
    tg.close();
  }
  if (d.tab) navigate(d.tab);
  if (d.action) actions[d.action]();
  if (d.filter) selectFilter(d.filter);
  if (d.item) details(d.item);
  if (d.delta) details(product, quantity + Number(d.delta));
  if (d.order !== undefined) {
    order = Number(d.order);
    $(".sort span").textContent = sorts[order];
    drawList();
    dlg.close();
  }
  if (d.save) {
    const id = d.save;
    if (saved.has(id)) saved.delete(id);
    else saved.add(id);
    try {
      localStorage.setItem("soul.saved.v1", JSON.stringify([...saved]));
    } catch {
      $("footer").textContent = "Избранное сохранено только до закрытия окна";
    }
    document
      .querySelectorAll("[data-save]")
      .forEach((el) =>
        el.setAttribute("aria-pressed", saved.has(el.dataset.save)),
      );
    if (tab === "saved") drawList();
  }
});
load();
setInterval(() => {
  if (!document.hidden) load();
}, 30000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    load();
    if (tab === "profile" && data) profile();
  }
});
