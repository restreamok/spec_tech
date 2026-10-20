"""Утилиты безопасной работы с загружаемыми файлами."""
from __future__ import annotations


def safe_upload_filename(filename: str) -> str:
    """Убирает путь из имени загружаемого файла (защита от path traversal).

    Клиент может прислать `../../evil.pdf` или `..\\..\\evil.pdf` — оставляем
    только последний компонент имени.
    """
    normalized = (filename or "file").replace("\\", "/")
    name = normalized.rsplit("/", 1)[-1].strip()
    return name or "file"
