from typing import Callable, Generator, List, Optional, Union
from fastapi import Depends, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import decode_token
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.token import TokenPayload

# Схема извлечения Bearer токена из заголовка Authorization
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login/access-token",
    description="Введите JWT Access Token в формате Bearer <token>"
)

oauth2_scheme_optional = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login/access-token",
    auto_error=False
)


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    token: str = Depends(oauth2_scheme)
) -> User:
    """Извлекает и валидирует текущего пользователя из JWT Access Token."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Недействительный или просроченный токен авторизации",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        payload = decode_token(token)
        token_data = TokenPayload(**payload)
        
        # Защита: токен должен быть строго типа access
        if token_data.type != "access" or not token_data.sub:
            raise credentials_exception
            
    except (jwt.PyJWTError, Exception):
        raise credentials_exception

    # Поиск пользователя по id или email
    user_id_or_email = token_data.sub
    if user_id_or_email.isdigit():
        query = select(User).where(User.id == int(user_id_or_email))
    else:
        query = select(User).where(User.email == user_id_or_email)
        
    result = await db.execute(query)
    user = result.scalar_one_or_none()

    if user is None:
        raise credentials_exception

    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """Проверяет, активна ли учетная запись пользователя."""
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Учетная запись деактивирована администратором"
        )
    return current_user


def require_roles(*roles: UserRole) -> Callable:
    """Фабрика зависимостей для проверки ролей пользователя (RBAC)."""
    async def role_checker(
        current_user: User = Depends(get_current_active_user)
    ) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Недостаточно прав доступа. Требуемые роли: {[r.value for r in roles]}"
            )
        return current_user
    return role_checker


# Быстрые алиасы для частых проверок
require_admin = require_roles(UserRole.ADMIN)
require_staff = require_roles(UserRole.ADMIN, UserRole.MANAGER)


async def get_current_user_flexible(
    token_query: Optional[str] = Query(None, alias="token"),
    token_header: Optional[str] = Depends(oauth2_scheme_optional),
    db: AsyncSession = Depends(get_db)
) -> User:
    """Извлекает и валидирует пользователя из Authorization Header либо Query-параметра token (для открытия PDF в новой вкладке браузера)."""
    token = token_header or token_query
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Недействительный или просроченный токен авторизации",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception

    try:
        payload = decode_token(token)
        token_data = TokenPayload(**payload)
        if token_data.type != "access" or not token_data.sub:
            raise credentials_exception
    except Exception:
        raise credentials_exception

    user_id_or_email = token_data.sub
    if user_id_or_email.isdigit():
        query = select(User).where(User.id == int(user_id_or_email))
    else:
        query = select(User).where(User.email == user_id_or_email)

    result = await db.execute(query)
    user = result.scalar_one_or_none()

    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Учетная запись деактивирована администратором"
        )
    return user

