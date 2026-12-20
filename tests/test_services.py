"""Проверки на тестовых данных. Интернет и настоящий бот не нужны."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from dotenv import dotenv_values
from sqlalchemy.orm import Session

from app import setup_telegram
from app.schemas import Application
from app.services import Weather, deliver
from app.storage import Lead, Storage


class WeatherTests(unittest.IsolatedAsyncioTestCase):
    async def test_temperature_and_cache(self):
        weather = Weather()
        calls = []

        def forecast(request):
            calls.append(request)
            return httpx.Response(
                200,
                json={"current": {"temperature_2m": -13.1, "time": "2026-12-17T21:45"}},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(forecast)) as client:
            reading = await weather.get(client)
            self.assertEqual(reading, {"temperature": -13, "time": "2026-12-17T21:45"})
            self.assertEqual(await weather.get(client), reading)
            self.assertEqual(len(calls), 1)

    async def test_weather_offline(self):
        def offline(request):
            raise httpx.ConnectError("Нет сети")

        async with httpx.AsyncClient(transport=httpx.MockTransport(offline)) as client:
            self.assertIsNone(await Weather().get(client))

    async def test_weather_recovers_after_timeout(self):
        calls = []

        def forecast(request):
            calls.append(request)
            if len(calls) == 1:
                raise httpx.ReadTimeout("Слишком долгий ответ")
            return httpx.Response(
                200,
                json={"current": {"temperature_2m": 0.1, "time": "2026-12-20T08:15"}},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(forecast)) as client:
            reading = await Weather().get(client)
        self.assertEqual(len(calls), 2)
        self.assertEqual(reading["temperature"], 0)

    async def test_saved_weather_after_restart(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        cache = Path(folder) / "weather.json"
        current = {"temperature_2m": -9, "time": "2026-12-20T10:00"}

        def forecast(request):
            return httpx.Response(200, json={"current": current})

        async with httpx.AsyncClient(transport=httpx.MockTransport(forecast)) as client:
            initial = await Weather(cache).get(client)

        # При следующем запуске сервис недоступен. Сайт показывает дату старого измерения.
        weather = Weather(cache)
        offline = httpx.MockTransport(lambda request: httpx.Response(503))
        async with httpx.AsyncClient(transport=offline) as client:
            self.assertEqual(await weather.get(client), {**initial, "stale": True})

        # Когда сеть вернулась, новое значение заменяет сохранённое.
        current.update(temperature_2m=-5, time="2026-12-20T10:30")
        weather.refresh_at = 0
        async with httpx.AsyncClient(transport=httpx.MockTransport(forecast)) as client:
            updated = await weather.get(client)
        self.assertEqual(updated, {"temperature": -5, "time": "2026-12-20T10:30"})
        self.assertEqual(Weather(cache).current, updated)

    async def test_bad_response_does_not_replace_valid_reading(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        cache = Path(folder) / "weather.json"
        cache.write_text("{", encoding="utf-8")
        self.assertIsNone(Weather(cache).current)
        valid = {"temperature": -10, "time": "2026-12-20T10:00"}
        Weather(cache).save(valid)

        def invalid(request):
            return httpx.Response(
                200,
                json={"current": {"time": "2026-12-20T10:15", "temperature_2m": 999}},
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(invalid)) as client:
            self.assertEqual(await Weather(cache).get(client), {**valid, "stale": True})
        self.assertEqual(Weather(cache).current, valid)


class TelegramTests(unittest.IsolatedAsyncioTestCase):
    def test_only_confirmed_private_chat(self):
        updates = [
            {"message": {"chat": {"type": "group", "id": -1}, "text": "код"}},
            {"message": {"chat": {"type": "private", "id": 2}, "text": "чужой код"}},
        ]
        self.assertIsNone(setup_telegram.private_chat(updates, "код"))
        updates.append(
            {"message": {"chat": {"type": "private", "id": 3}, "text": "код"}}
        )
        self.assertEqual(setup_telegram.private_chat(updates, "код"), 3)

    def test_connection(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(folder) / ".env"
        path.write_text("PUBLIC_ADDRESS=Иркутск\nTELEGRAM_CHAT_ID=\n")
        self.enterContext(patch.object(setup_telegram, "ENV", path))
        self.enterContext(
            patch.object(setup_telegram, "getpass", return_value="123:test")
        )
        self.enterContext(patch("secrets.token_hex", return_value="код"))
        self.enterContext(patch("builtins.input", return_value=""))
        self.enterContext(patch("builtins.print"))
        responses = [
            {"username": "test_bot"},
            [{"message": {"chat": {"type": "private", "id": 3}, "text": "код"}}],
            {"message_id": 1},
        ]
        with patch.object(setup_telegram, "telegram", side_effect=responses):
            setup_telegram.connect()
        self.assertEqual(
            dotenv_values(path),
            {
                "PUBLIC_ADDRESS": "Иркутск",
                "TELEGRAM_CHAT_ID": "3",
                "TELEGRAM_BOT_TOKEN": "123:test",
            },
        )
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    async def test_retry_after_network_error(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        storage = Storage(Path(folder) / "test.sqlite3")
        self.addCleanup(storage.engine.dispose)
        data = Application(
            name="Тест", phone="80000000000", property_type="Дом", consent=True
        )
        number = storage.add(data, notify=True)
        attempts = []

        def fake_telegram(request):
            self.assertEqual(request.url.path, "/bot123:test/sendMessage")
            payload = json.loads(request.content)
            self.assertEqual(payload["chat_id"], "3")
            self.assertIn("Тест", payload["text"])
            attempts.append(payload)
            if len(attempts) == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={"ok": True})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(fake_telegram)
        ) as client:
            lead = storage.pending()[0]
            sent = await deliver(client, "123:test", "3", lead)
            self.assertFalse(sent)
            storage.record_attempt(number, sent)
            self.assertEqual(storage.pending(), [])
            # Переносим время вперёд без ожидания.
            with patch("app.storage.time", return_value=lead.created_at + 20):
                lead = storage.pending()[0]
                sent = await deliver(client, "123:test", "3", lead)
                storage.record_attempt(number, sent)
        with Session(storage.engine) as session:
            saved = session.get(Lead, number)
            self.assertEqual(saved.status, "sent")
            self.assertEqual(saved.attempts, 2)
