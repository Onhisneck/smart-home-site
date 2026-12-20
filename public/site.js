"use strict";

// Мобильное меню.
const menu = document.querySelector("#menu");
const nav = document.querySelector("#nav");

function setMenu(open) {
  menu.setAttribute("aria-expanded", String(open));
  nav.classList.toggle("open", open);
}

menu.addEventListener("click", () => setMenu(!nav.classList.contains("open")));
document.addEventListener("click", (event) => {
  if (!menu.contains(event.target)) setMenu(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && nav.classList.contains("open")) {
    setMenu(false);
    menu.focus();
  }
});

const form = document.querySelector("#form");
const fields = form.elements;
const result = document.querySelector("#result");
const submitButton = form.querySelector("button[type=submit]");
const preview = location.protocol === "file:";

// Номер для звонка берём из настроек сайта.
function showPhone(number) {
  if (!number) return;
  const phone = document.querySelector("#contact-phone");
  phone.href = "tel:+" + number.replace(/\D/g, "");
  phone.querySelector("span").textContent = number;
  phone.hidden = false;
}

// В автономном предпросмотре нет доступа к API.
if (preview) {
  const script = document.createElement("script");
  script.src = "phone.local.js";
  document.head.append(script);
} else {
  fetch("/api/contacts")
    .then((response) => response.json())
    .then((contacts) => showPhone(contacts.phone))
    .catch(() => console.warn("Телефон временно недоступен"));
}

const previewHint =
  "Для отправки заявки откройте «Запустить сайт.command» в папке SmartVision.";
result.textContent = preview ? previewHint : "";

const dialog = document.querySelector("#policy");

document.querySelector("#show-policy").addEventListener("click", () => dialog.showModal());

// При выборе пакета сохраняем комментарий, который посетитель уже написал.
document.querySelectorAll("#prices a").forEach((link) => {
  link.addEventListener("click", () => {
    if (submitButton.disabled) return;
    const title = link.closest("article").querySelector("h3").textContent;
    const comment = fields.comment;
    const text = comment.value.replace(/^Интересует пакет «[^»]+»\.\s*/, "");
    const updated = "Интересует пакет «" + title + "». " + text;
    if (updated.length <= comment.maxLength) {
      comment.value = updated;
      result.textContent = "Пакет добавлен в комментарий.";
    } else {
      result.textContent = "Для названия пакета не хватает места. Сократите комментарий.";
    }
  });
});

// Сразу подсказываем, какие поля нужно исправить. Сервер проверит их ещё раз.
fields.name.addEventListener("input", () => {
  const name = fields.name.value.trim();
  const valid = /^[а-яёa-z]+(?:[ '’-][а-яёa-z]+)*$/i.test(name) && name.length >= 2;
  fields.name.setCustomValidity(
    !fields.name.value || valid ? "" : "Проверьте имя. Например, Анна",
  );
});

fields.phone.addEventListener("input", () => {
  const number = fields.phone.value.trim();
  const valid =
    /^\+?[0-9 ()-]+$/.test(number) && /^[78]\d{10}$/.test(number.replace(/\D/g, ""));
  fields.phone.setCustomValidity(
    valid || !fields.phone.value ? "" : "Введите 11 цифр, начиная с 7 или 8",
  );
});

// При редактировании скрываем результат предыдущей отправки.
form.addEventListener("input", () => {
  result.textContent = preview ? previewHint : "";
});

// Если ответ потерялся, повторяем отправку с тем же номером.
let reference;
let previousData;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submitButton.disabled) return;
  if (preview) {
    result.textContent = previewHint;
    return;
  }

  // Собираем данные из полей формы.
  const data = {
    name: fields.name.value.trim(),
    phone: fields.phone.value.trim(),
    property_type: fields.property_type.value,
    comment: fields.comment.value.trim(),
    consent: fields.consent.checked,
  };

  const currentData = JSON.stringify(data);
  if (previousData !== currentData) {
    reference = crypto.randomUUID();
    previousData = currentData;
  }

  // Пока ждём ответ, блокируем повторное нажатие.
  for (const field of fields) field.disabled = true;
  result.textContent = "Отправляем заявку…";

  try {
    const response = await fetch("/api/requests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...data, reference }),
      signal: AbortSignal.timeout(12000),
    });
    const answer = await response.json();

    if (response.ok && answer.id) {
      // Очищаем форму только после подтверждения из базы.
      result.textContent = answer.message;
      form.reset();
      previousData = null;
    } else {
      result.textContent = answer.detail || "Не удалось сохранить заявку. Попробуйте ещё раз.";
    }
  } catch {
    result.textContent = "Нет ответа от сервера. Проверьте соединение и повторите отправку.";
  } finally {
    for (const field of fields) field.disabled = false;
  }
});

// Уличную температуру получаем через наш сервер. +22 °C в доме — пример.
const outdoor = document.querySelector("#outdoor");
const weatherTime = document.querySelector("#weather-time");

let lastWeather;
let weatherTimer;
let loadingWeather = false;

function displayWeather(weather, saved) {
  const sign = weather.temperature > 0 ? "+" : "";
  outdoor.textContent = sign + weather.temperature + " °C";
  // Время приходит в часовом поясе Иркутска.
  const [date, time] = weather.time.split("T");
  const label = saved ? "Последние данные" : "На";
  weatherTime.textContent = label + " " + date.split("-").reverse().join(".") + " " + time;
}

async function showWeather() {
  if (loadingWeather) return;
  loadingWeather = true;
  clearTimeout(weatherTimer);
  let retryAfter = 60 * 1000;

  try {
    // Даём серверу время на обе попытки запроса к Open-Meteo.
    const response = await fetch("/api/weather", { signal: AbortSignal.timeout(20000) });
    if (!response.ok) throw new Error("Погода недоступна");

    const weather = await response.json();
    displayWeather(weather, weather.stale);
    lastWeather = weather;
    if (!weather.stale) retryAfter = 15 * 60 * 1000;
  } catch {
    if (lastWeather) {
      displayWeather(lastWeather, true);
    } else {
      outdoor.textContent = "—";
      weatherTime.textContent = "Нет данных";
    }
  } finally {
    loadingWeather = false;
    weatherTimer = setTimeout(showWeather, retryAfter);
  }
}

if (preview) {
  weatherTime.textContent = "Нужен запуск сайта";
} else {
  showWeather();
  window.addEventListener("online", showWeather);
}
