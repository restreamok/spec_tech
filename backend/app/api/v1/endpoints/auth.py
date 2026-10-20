from datetime import timedelta
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, get_db
from app.core.config import settings
from app.core.rate_limit import login_limiter, refresh_limiter, register_limiter
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    verify_password,
)
from app.models.user import User, UserRole
from app.schemas.token import RefreshTokenRequest, Token, TokenPayload
from app.schemas.user import UserCreate, UserLogin, UserResponse, UserUpdate

router = APIRouter()


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Регистрация нового пользователя",
    description="Создает учетную запись клиента (физического или юридического лица) с ролью CUSTOMER.",
    dependencies=[Depends(register_limiter)]
)
async def register(
    user_in: UserCreate,
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Регистрация нового пользователя."""
    # Проверка уникальности email
    query = select(User).where(func.lower(User.email) == user_in.email.lower())
    existing_user = (await db.execute(query)).scalar_one_or_none()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Пользователь с таким адресом электронной почты уже зарегистрирован"
        )
    
    # Создание нового пользователя
    user = User(
        email=user_in.email,
        hashed_password=get_password_hash(user_in.password),
        full_name_or_company=user_in.full_name_or_company,
        phone=user_in.phone,
        customer_type=user_in.customer_type,
        company_name=user_in.company_name,
        unp=user_in.unp,
        role=UserRole.CUSTOMER,
        is_active=True
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@router.post(
    "/login",
    response_model=Token,
    summary="Вход в систему (JSON body)",
    description="Авторизует пользователя по email и паролю, возвращает JWT Access и Refresh токены.",
    dependencies=[Depends(login_limiter)]
)
async def login(
    login_data: UserLogin,
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Авторизация по JSON-данным (для frontend Next.js)."""
    query = select(User).where(func.lower(User.email) == login_data.email.lower())
    user = (await db.execute(query)).scalar_one_or_none()

    if not user or not verify_password(login_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный email или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Учетная запись деактивирована"
        )

    # Генерация пары токенов
    access_token = create_access_token(
        subject=user.id,
        extra_claims={"email": user.email, "role": user.role.value}
    )
    refresh_token = create_refresh_token(subject=user.id)

    return Token(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user)
    )


@router.post(
    "/login/access-token",
    response_model=Token,
    summary="Вход в систему (OAuth2 Form)",
    description="Эндпоинт для работы интерактивной кнопки 'Authorize' в Swagger UI документации.",
    dependencies=[Depends(login_limiter)]
)
async def login_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """OAuth2 совместимый вход для формы Swagger UI."""
    query = select(User).where(func.lower(User.email) == form_data.username.lower())
    user = (await db.execute(query)).scalar_one_or_none()

    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный логин (email) или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Учетная запись деактивирована"
        )

    access_token = create_access_token(
        subject=user.id,
        extra_claims={"email": user.email, "role": user.role.value}
    )
    refresh_token = create_refresh_token(subject=user.id)

    return Token(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user)
    )


@router.post(
    "/refresh",
    response_model=Token,
    summary="Обновление пары токенов",
    description="Принимает действующий Refresh Token и выдает обновленную пару токенов.",
    dependencies=[Depends(refresh_limiter)]
)
async def refresh_token(
    req: RefreshTokenRequest,
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Обновление сессии по Refresh токену."""
    try:
        payload = decode_token(req.refresh_token)
        token_data = TokenPayload(**payload)
        if token_data.type != "refresh" or not token_data.sub:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Недействительный тип токена (требуется refresh token)"
            )
    except (jwt.PyJWTError, Exception):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный или истекший refresh токен"
        )

    # Проверка пользователя в БД
    user_id = int(token_data.sub)
    query = select(User).where(User.id == user_id)
    user = (await db.execute(query)).scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Пользователь не найден или деактивирован"
        )

    # Выдача новой пары токенов
    new_access_token = create_access_token(
        subject=user.id,
        extra_claims={"email": user.email, "role": user.role.value}
    )
    new_refresh_token = create_refresh_token(subject=user.id)

    return Token(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    )


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Получение профиля текущего пользователя",
    description="Возвращает данные профиля авторизованного пользователя по его Bearer JWT токену."
)
async def get_me(
    current_user: User = Depends(get_current_active_user)
) -> Any:
    """Возвращает текущего авторизованного пользователя."""
    return current_user


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Обновление профиля текущего пользователя",
    description="Позволяет пользователю обновить свое имя, телефон, компанию, УНП или пароль."
)
async def update_me(
    update_data: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Обновление данных профиля."""
    if update_data.full_name_or_company is not None:
        current_user.full_name_or_company = update_data.full_name_or_company
    if update_data.phone is not None:
        current_user.phone = update_data.phone
    if update_data.company_name is not None:
        current_user.company_name = update_data.company_name
    if update_data.unp is not None:
        current_user.unp = update_data.unp
    if update_data.password is not None:
        current_user.hashed_password = get_password_hash(update_data.password)

    await db.commit()
    await db.refresh(current_user)
    return current_user
