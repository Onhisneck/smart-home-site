"""Внешние сервисы. Погода и доставка уведомлений не блокируют приём заявок."""

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.exc import SQLAlchemyError

from .storage import Lead

logger = logging.getLogger(__name__)


class Weather:
    """Температура в Иркутске. Последнее измерение сохраняем между запусками."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.current = self.load_saved()
        self.refresh_at = 0
        self.lock = asyncio.Lock()

    @staticmethod
    def reading(temperature, timestamp):
        # Одинаково проверяем ответ Open-Meteo и данные из файла.
        if type(temperature) not in (int, float) or not -90 <= temperature <= 65:
            raise ValueError("Некорректная температура")
        measured_at = datetime.fromisoformat(timestamp)
        return {
            "temperature": round(temperature),
            "time": measured_at.isoformat(timespec="minutes"),
        }

    def load_saved(self):
        if self.path is None:
            return None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            return self.reading(saved["temperature"], saved["time"])
        except (OSError, KeyError, TypeError, ValueError):
            return None

    def save(self, reading):
        if self.path is None:
            return
        try:
            # При прерывании записи прежний файл останется целым.
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(reading), encoding="utf-8")
            temp.replace(self.path)
        except OSError:
            logger.warning("Не удалось сохранить погоду на диске")

    async def download(self, client):
        params = {
            "latitude": 52.29,
            "longitude": 104.28,
            "current": "temperature_2m",
            "timezone": "Asia/Irkutsk",
        }
        # Две попытки по 8 секунд. Остальные части сайта работают независимо.
        for attempt in range(2):
            try:
                async with asyncio.timeout(8):
                    response = await client.get(
                        "https://api.open-meteo.com/v1/forecast",
                        params=params,
                        timeout=8,
                    )
                response.raise_for_status()
                data = response.json()["current"]
                return self.reading(data["temperature_2m"], data["time"])
            except (TimeoutError, httpx.HTTPError, KeyError, TypeError, ValueError):
                if attempt == 0:
                    await asyncio.sleep(0.5)
        return None

    async def get(self, client):
        # Если страницу открыли несколько человек, погоду запрашиваем один раз.
        async with self.lock:
            if monotonic() < self.refresh_at:
                return self.current

            reading = await self.download(client)
            if reading is not None:
                self.current = reading
                self.save(reading)
                self.refresh_at = monotonic() + 15 * 60
            else:
                # Через минуту разрешаем новый запрос. Старые показания помечаем.
                self.refresh_at = monotonic() + 60
                if self.current is not None:
                    self.current["stale"] = True
            return self.current


def message(lead: Lead) -> str:
    created = datetime.fromtimestamp(lead.created_at, ZoneInfo("Asia/Irkutsk"))
    return (
        f"SmartVision · Заявка №{lead.id}\n"
        f"{lead.name} · {lead.phone}\n"
        f"Объект — {lead.property_type}\n"
        f"Комментарий — {lead.comment or '—'}\n"
        f"{created:%d.%m.%Y %H:%M} (Иркутск)"
    )


async def deliver(client, token, chat_id, lead: Lead) -> bool:
    try:
        response = await client.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message(lead),
                "link_preview_options": {"is_disabled": True},
            },
            timeout=6,
        )
        return response.is_success and response.json().get("ok") is True
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


async def notify_pending(storage, client, token, chat_id):
    """Фоновая задача отправляет только ожидающие уведомления из SQLite."""
    while True:
        try:
            for lead in await asyncio.to_thread(storage.pending):
                sent = await deliver(client, token, chat_id, lead)
                await asyncio.to_thread(storage.record_attempt, lead.id, sent)
        except SQLAlchemyError:
            logger.warning("Ошибка доступа к очереди заявок")
        await asyncio.sleep(1)
