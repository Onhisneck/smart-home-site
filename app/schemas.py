import re
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


class Application(BaseModel):
    """Обязательные поля и правила проверки заявки на сервере."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    reference: UUID = Field(default_factory=uuid4)
    name: str = Field(min_length=2, max_length=70)
    phone: str = Field(max_length=30)
    property_type: Literal["Квартира", "Дом", "Офис"]
    comment: str = Field(default="", max_length=800)
    consent: StrictBool

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        if not re.fullmatch(r"[а-яёА-ЯЁa-zA-Z]+(?:[ '’-][а-яёА-ЯЁa-zA-Z]+)*", value):
            raise ValueError("Проверьте имя")
        return value

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value):
        if not re.fullmatch(r"\+?[0-9 ()-]+", value):
            raise ValueError("Некорректный номер")
        digits = re.sub(r"\D", "", value)
        if not re.fullmatch(r"[78][0-9]{10}", digits):
            raise ValueError("Введите 11 цифр с 7 или 8")
        # Номера с 8 и +7 сохраняем в одном формате.
        return "+7" + digits[1:]

    @field_validator("consent")
    @classmethod
    def validate_consent(cls, value):
        if not value:
            raise ValueError("Требуется согласие")
        return value
