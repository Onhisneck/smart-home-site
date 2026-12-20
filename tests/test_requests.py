"""Запуск из папки SmartVision: .venv/bin/python -m unittest discover -s tests"""

import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.main import create_app


class RequestTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Тесты не используют настоящую базу и не отправляют уведомления.
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "test.sqlite3"
        with patch.dict(os.environ, TELEGRAM_BOT_TOKEN="", TELEGRAM_CHAT_ID=""):
            self.app = create_app(self.path)
        await self.enterAsyncContext(self.app.router.lifespan_context(self.app))
        self.client = await self.enterAsyncContext(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app), base_url="http://test"
            )
        )
        self.data = {
            "reference": str(uuid4()),
            "name": "  Мария  ",
            "phone": "8 (000) 000-00-00",
            "property_type": "Дом",
            "comment": "Свет в прихожей",
            "consent": True,
        }

    def rows(self):
        db = sqlite3.connect(self.path)
        try:
            return db.execute(
                "SELECT name, phone, property_type, comment, consent FROM requests"
            ).fetchall()
        finally:
            db.close()

    async def test_saved_in_database(self):
        response = await self.client.post("/api/requests", json=self.data)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.json()["message"], "Заявка отправлена, мы свяжемся с вами"
        )
        self.assertEqual(
            self.rows(), [("Мария", "+70000000000", "Дом", "Свет в прихожей", 1)]
        )

    async def test_optional_comment(self):
        del self.data["comment"]
        for kind in ("Квартира", "Офис"):
            self.data.update(property_type=kind, reference=str(uuid4()))
            response = await self.client.post("/api/requests", json=self.data)
            self.assertEqual(response.status_code, 201)
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(self.rows()[0][3], "")

    async def test_invalid_input(self):
        for changes in [
            {"name": "  "},
            {"name": "123"},
            {"phone": "123"},
            {"phone": "+7abc1234567890"},
            {"property_type": "Гараж"},
            {"comment": "я" * 801},
            {"consent": False},
            {"consent": "true"},
            {"status": "sent"},
        ]:
            with self.subTest(field=next(iter(changes))):
                response = await self.client.post(
                    "/api/requests", json=self.data | changes
                )
                self.assertEqual(response.status_code, 422)
                self.assertNotIn(self.data["phone"], response.text)
        self.assertEqual(self.rows(), [])

    async def test_repeated_request(self):
        first = await self.client.post("/api/requests", json=self.data)
        second = await self.client.post("/api/requests", json=self.data)
        self.assertEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(len(self.rows()), 1)
        self.data["name"] = "Другой"
        conflict = await self.client.post("/api/requests", json=self.data)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.rows()[0][0], "Мария")

    async def test_failed_write(self):
        with patch.object(self.app.state.storage, "add", side_effect=SQLAlchemyError):
            response = await self.client.post("/api/requests", json=self.data)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.rows(), [])

    async def test_no_public_access(self):
        for path in (
            "/local/requests.sqlite3",
            "/local/weather.json",
            "/.env",
            "/.env.tmp",
            "/.git/config",
            "/api/requests",
        ):
            response = await self.client.get(path)
            self.assertIn(response.status_code, (404, 405))

    async def test_contacts_contain_only_public_fields(self):
        response = await self.client.get("/api/contacts")
        self.assertEqual(
            set(response.json()), {"phone", "address", "telegram", "email"}
        )
