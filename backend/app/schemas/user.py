from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator
from app.models.user import UserRole, CustomerType


class UserBase(BaseModel):
    """Базовые атрибуты профиля пользователя."""
    email: EmailStr = Field(..., description="Электронная почта (логин)")
    full_name_or_company: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="ФИО контактного лица или полное наименование компании"
    )
    phone: Optional[str] = Field(
        None,
        max_length=25,
        description="Контактный номер телефона (+375XXXXXXXXX)"
    )
    customer_type: Optional[CustomerType] = Field(
        default=CustomerType.INDIVIDUAL,
        description="Тип заказчика: individual (физлицо) или legal_entity (юрлицо)"
    )
    company_name: Optional[str] = Field(
        None,
        max_length=255,
        description="Наименование организации (для юридических лиц)"
    )
    unp: Optional[str] = Field(
        None,
        min_length=9,
        max_length=9,
        description="УНП (9 цифр, обязательно для юрлиц в РБ)"
    )

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        """Email — регистронезависимый логин: храним и сравниваем в нижнем регистре."""
        return str(value).strip().lower()

    @model_validator(mode="after")
    def validate_legal_entity(self):
        """Для юридического лица обязательны название компании и УНП."""
        if self.customer_type == CustomerType.LEGAL_ENTITY:
            if not (self.company_name or "").strip():
                raise ValueError("Для юридического лица необходимо указать company_name")
            if not (self.unp or "").strip():
                raise ValueError("Для юридического лица необходимо указать УНП (unp)")
        return self


class UserCreate(UserBase):
    """Схема регистрации нового пользователя."""
    password: str = Field(
        ...,
        min_length=6,
        max_length=128,
        description="Пароль (минимум 6 символов)"
    )


class UserLogin(BaseModel):
    """Схема входа в систему (JSON body)."""
    email: EmailStr = Field(..., description="Электронная почта")
    password: str = Field(..., description="Пароль")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class UserUpdate(BaseModel):
    """Схема частичного обновления профиля пользователя."""
    full_name_or_company: Optional[str] = Field(None, min_length=2, max_length=255)
    phone: Optional[str] = Field(None, max_length=25)
    company_name: Optional[str] = Field(None, max_length=255)
    unp: Optional[str] = Field(None, min_length=9, max_length=9)
    password: Optional[str] = Field(None, min_length=6)


class UserResponse(BaseModel):
    """Схема публичного представления пользователя в ответах API."""
    id: int
    email: str
    phone: Optional[str] = None
    role: UserRole
    customer_type: Optional[CustomerType] = None
    full_name_or_company: str
    company_name: Optional[str] = None
    unp: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
