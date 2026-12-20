"""SQLAlchemy отвечает за создание таблицы, запись заявки и очередь уведомлений."""

from pathlib import Path
from time import time

from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .schemas import Application


class Base(DeclarativeBase):
    pass


class Lead(Base):
    """Одна строка таблицы requests соответствует одной заявке."""

    __tablename__ = "requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    phone: Mapped[str]
    property_type: Mapped[str]
    comment: Mapped[str]
    consent: Mapped[bool]
    created_at: Mapped[int] = mapped_column(default=lambda: int(time()))
    status: Mapped[str] = mapped_column(default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    retry_at: Mapped[int] = mapped_column(default=0)


class Storage:
    def __init__(self, path: Path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 5})
        Base.metadata.create_all(self.engine)

    def add(self, data: Application, notify: bool) -> int:
        """Сохраняем заявку и возвращаем её номер, в том числе при повторе запроса."""
        values = data.model_dump(mode="json")
        lead = Lead(**values, status="pending" if notify else "local")
        with Session(self.engine, expire_on_commit=False) as session:
            session.add(lead)
            try:
                session.commit()  # Записываем изменения в файл базы данных.
                return lead.id
            except IntegrityError:
                # После обрыва связи браузер может повторить тот же запрос.
                session.rollback()
                previous = session.scalar(
                    select(Lead).where(Lead.reference == values["reference"])
                )
                if previous is None:
                    raise
                if any(
                    getattr(previous, key) != value for key, value in values.items()
                ):
                    raise ValueError(
                        "Повтор идентификатора с другими данными"
                    ) from None
                return previous.id

    def pending(self):
        query = (
            select(Lead)
            .where(Lead.status == "pending", Lead.retry_at <= int(time()))
            .order_by(Lead.id)
            .limit(10)
        )
        with Session(self.engine) as session:
            return session.scalars(query).all()

    def record_attempt(self, lead_id: int, sent: bool):
        with Session(self.engine) as session:
            lead = session.get(Lead, lead_id)
            lead.attempts += 1
            if sent:
                lead.status = "sent"
            elif lead.attempts >= 6:
                lead.status = "failed"
            else:
                # После каждой ошибки удваиваем паузу, начиная с 15 секунд.
                lead.retry_at = int(time()) + 15 * 2 ** (lead.attempts - 1)
            session.commit()
