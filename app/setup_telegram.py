"""Однократная настройка бота на компьютере владельца SmartVision."""

import re
import secrets
from getpass import getpass
from pathlib import Path

import httpx
from dotenv import set_key

ENV = Path(__file__).resolve().parents[1] / ".env"


def private_chat(updates, code):
    # Не выбираем первого написавшего. Принимаем только код из личного чата.
    for update in updates:
        message = update.get("message", {})
        chat = message.get("chat", {})
        if chat.get("type") == "private" and message.get("text", "").strip() == code:
            return chat["id"]
    return None


def telegram(client, method, **params):
    response = client.post(method, json=params)
    if response.status_code in (401, 404):
        raise ValueError(
            "Telegram не принял токен. Скопируйте его целиком у BotFather."
        )
    if response.status_code == 409:
        raise ValueError(
            "Этот бот уже подключён к другому сервису. Нужен отдельный бот."
        )
    response.raise_for_status()
    return response.json()["result"]


def connect():
    print("SmartVision · Уведомления в личные сообщения")
    print("Скопируйте токен у BotFather. Вставьте через ⌘V и нажмите Enter.")
    token = getpass("Токен (ввод скрыт) → ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        print("Нужен только токен из сообщения BotFather. Начните заново.")
        return

    with httpx.Client(
        base_url=f"https://api.telegram.org/bot{token}/", timeout=12
    ) as client:
        bot = telegram(client, "getMe")
        code = secrets.token_hex(4)
        print(f"\nОткройте в Telegram своего бота @{bot['username']}.")
        print("Нажмите «Запустить» и отправьте ему отдельным сообщением этот код")
        print(f"\n    {code}\n")
        while True:
            input("Когда отправите код, нажмите Enter здесь. Для отмены — Ctrl+C. ")
            chat_id = private_chat(telegram(client, "getUpdates", timeout=3), code)
            if chat_id:
                break
            print("Код не найден. Проверьте, что отправили его именно своему боту.")

        input(
            "Для отправки тестового сообщения и подключения новых заявок нажмите Enter. "
        )
        telegram(
            client,
            "sendMessage",
            chat_id=chat_id,
            text="SmartVision подключён. Новые заявки будут приходить в этот чат.",
        )

    # Сохраняем обе настройки вместе. Сайт не раздаёт файлы из корня проекта.
    temp = ENV.with_name(".env.tmp")
    try:
        temp.write_bytes(ENV.read_bytes() if ENV.exists() else b"")
        temp.chmod(0o600)
        set_key(temp, "TELEGRAM_BOT_TOKEN", token)
        set_key(temp, "TELEGRAM_CHAT_ID", str(chat_id))
        temp.replace(ENV)
    finally:
        temp.unlink(missing_ok=True)

    print("\nГотово! Проверьте сообщение от бота.")
    print("Если сайт уже запущен, остановите его через Ctrl+C в окне сервера.")
    print("Затем откройте «Запустить сайт.command» и отправьте тестовую заявку.")


if __name__ == "__main__":
    try:
        connect()
    except (KeyboardInterrupt, EOFError):
        print("\nНастройка отменена.")
    except (httpx.HTTPError, KeyError):
        # Ошибка HTTP может содержать токен в адресе, не выводим её целиком.
        print("Нет ответа от Telegram. Проверьте соединение и повторите настройку.")
    except ValueError as error:
        print(error)
    except OSError:
        print("Не удалось записать настройки. Проверьте права на папку проекта.")
