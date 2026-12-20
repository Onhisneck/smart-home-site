"""Запуск FastAPI, адреса запросов и раздача файлов сайта."""

import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from .schemas import Application
from .services import Weather, notify_pending
from .storage import Storage

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", interpolate=False)


def create_app(database: Path = ROOT / "local/requests.sqlite3") -> FastAPI:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    telegram_enabled = bool(token and chat_id)
    weather = Weather(database.with_name("weather.json"))

    @asynccontextmanager
    async def lifespan(app):
        """При запуске открываем базу и при необходимости запускаем уведомления."""
        app.state.storage = Storage(database)
        async with httpx.AsyncClient() as client:
            app.state.client = client
            if telegram_enabled:
                task = asyncio.create_task(
                    notify_pending(app.state.storage, client, token, chat_id)
                )
            try:
                yield
            finally:
                if telegram_enabled:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
                app.state.storage.engine.dispose()

    app = FastAPI(title="SmartVision", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid_form(request: Request, error: RequestValidationError):
        # Не возвращаем введённые персональные данные в описании ошибки.
        return JSONResponse({"detail": "Проверьте поля формы"}, status_code=422)

    # FastAPI передаёт сюда только те данные, которые прошли проверку в schemas.py.
    @app.post("/api/requests", status_code=201)
    def accept(data: Application):
        try:
            # Добавляем запись в SQLite и получаем её номер.
            number = app.state.storage.add(data, telegram_enabled)
        except ValueError:
            raise HTTPException(409, "Конфликт номера заявки") from None
        except SQLAlchemyError:
            raise HTTPException(503, "Не удалось сохранить заявку") from None
        return {"id": number, "message": "Заявка отправлена, мы свяжемся с вами"}

    @app.get("/api/weather")
    async def forecast():
        current = await weather.get(app.state.client)
        if current is None:
            raise HTTPException(503, "Нет данных о погоде")
        return current

    @app.get("/api/contacts")
    def contacts():
        return {
            key: os.getenv("PUBLIC_" + key.upper(), "").strip()
            for key in ("phone", "email", "telegram", "address")
        }

    # Браузеру доступны только файлы из public. Настройки и база лежат отдельно.
    app.mount("/", StaticFiles(directory=ROOT / "public", html=True), name="site")
    return app


app = create_app()
