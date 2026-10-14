from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class CategoryBase(BaseModel):
    """Базовые атрибуты категории спецтехники."""
    name: str = Field(..., min_length=2, max_length=100, description="Название категории")
    slug: str = Field(..., min_length=2, max_length=100, description="URL-slug категории")
    description: Optional[str] = Field(None, description="Описание категории техники")
    image_url: Optional[str] = Field(None, description="Ссылка на иконку или изображение категории")


class CategoryCreate(CategoryBase):
    """Схема создания новой категории."""
    pass


class CategoryUpdate(BaseModel):
    """Схема частичного обновления категории."""
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    slug: Optional[str] = Field(None, min_length=2, max_length=100)
    description: Optional[str] = None
    image_url: Optional[str] = None


class CategoryResponse(CategoryBase):
    """Схема категории для ответов API."""
    id: int
    created_at: datetime
    equipment_count: Optional[int] = Field(default=0, description="Количество единиц техники в категории")

    model_config = ConfigDict(from_attributes=True)
