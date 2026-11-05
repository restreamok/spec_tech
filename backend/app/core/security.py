from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Union
import uuid
import bcrypt
import jwt
from app.core.config import settings

# In-memory store для отозванных токенов (jti).
# Для одного процесса Uvicorn этого достаточно; при рестарте или нескольких
# воркерах реестр теряется — для production нужен Redis/БД.
REVOKED_TOKENS: set[str] = set()


def revoke_token(jti: str) -> None:
    """Добавляет идентификатор jti в черный список отозванных токенов."""
    if jti:
        REVOKED_TOKENS.add(str(jti))


def is_token_revoked(jti: Optional[str]) -> bool:
    """Проверяет, был ли данный jti отозван."""
    if not jti:
        return False
    return str(jti) in REVOKED_TOKENS


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Проверяет соответствие открытого пароля хешу."""
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def get_password_hash(password: str) -> str:
    """Генерирует криптографический bcrypt-хеш для пароля."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def create_access_token(
    subject: Union[str, int],
    expires_delta: Optional[timedelta] = None,
    extra_claims: Optional[Dict[str, Any]] = None
) -> str:
    """Генерирует JWT Access Token с коротким временем жизни."""
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    payload: Dict[str, Any] = {
        "sub": str(subject),
        "exp": expire,
        "iat": now,
        "type": "access"
    }
    if extra_claims:
        payload.update(extra_claims)
    
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(
    subject: Union[str, int],
    expires_delta: Optional[timedelta] = None
) -> str:
    """Генерирует JWT Refresh Token с длительным временем жизни для продления сессии."""
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    
    payload: Dict[str, Any] = {
        "sub": str(subject),
        "exp": expire,
        "iat": now,
        "type": "refresh",
        "jti": uuid.uuid4().hex
    }
    
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Dict[str, Any]:
    """Декодирует и проверяет подпись JWT-токена."""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
