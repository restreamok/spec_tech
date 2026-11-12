import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
import jwt
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, get_db
from app.core.config import settings
from app.core.rate_limit import (
    email_send_limiter,
    email_verify_limiter,
    login_limiter,
    refresh_limiter,
    register_limiter,
    sms_send_limiter,
    sms_verify_limiter,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_password_hash,
    is_token_revoked,
    revoke_token,
    verify_password,
)
from app.models.phone_verification import PhoneVerificationCode
from app.models.email_verification import EmailVerificationCode
from app.models.user import User, UserRole
from app.schemas.email import (
    EmailSendCodeResponse,
    EmailStatusResponse,
    EmailVerifyRequest,
    EmailVerifyResponse,
)
from app.schemas.phone import (
    PhoneSendCodeRequest,
    PhoneSendCodeResponse,
    PhoneStatusResponse,
    PhoneVerifyRequest,
    PhoneVerifyResponse,
)
from app.schemas.token import RefreshTokenRequest, Token, TokenPayload
from app.schemas.user import UserCreate, UserLogin, UserResponse, UserUpdate
from app.services.email import send_verification_code as send_email_verification_code
from app.services.sms import send_verification_code

logger = logging.getLogger(__name__)

router = APIRouter()


def _hash_code(code: str) -> str:
    """Хеш кода с секретом приложения: утечка БД не раскрывает коды."""
    return hashlib.sha256(f"{settings.SECRET_KEY}:{code}".encode("utf-8")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    """Приводит значение из БД к timezone-aware UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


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
    "/phone/send-code",
    response_model=PhoneSendCodeResponse,
    summary="Отправить код подтверждения телефона",
    dependencies=[Depends(sms_send_limiter)],
)
async def send_phone_code(
    payload: PhoneSendCodeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Отправляет одноразовый код на номер.

    Защита: пауза между отправками, лимит на номер в сутки, лимит на IP
    (rate limiter) и запрет привязки номера к чужому подтверждённому аккаунту.
    """
    phone = payload.phone
    now = datetime.now(timezone.utc)

    if current_user.phone == phone and current_user.phone_verified_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Этот номер уже подтверждён",
        )

    other_user = await db.execute(
        select(User.id)
        .where(
            User.phone == phone,
            User.phone_verified_at.is_not(None),
            User.id != current_user.id,
        )
        .limit(1)
    )
    if other_user.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Этот номер уже привязан к другому аккаунту",
        )

    last_code = (
        await db.execute(
            select(PhoneVerificationCode)
            .where(PhoneVerificationCode.phone == phone)
            .order_by(PhoneVerificationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if last_code is not None:
        elapsed = (now - _as_utc(last_code.created_at)).total_seconds()
        if elapsed < settings.SMS_RESEND_COOLDOWN_SECONDS:
            retry_after = max(1, int(settings.SMS_RESEND_COOLDOWN_SECONDS - elapsed))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Код уже отправлен. Повторите через {retry_after} сек.",
                headers={"Retry-After": str(retry_after)},
            )

    day_ago = now - timedelta(days=1)
    sent_today = await db.scalar(
        select(func.count())
        .select_from(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.phone == phone,
            PhoneVerificationCode.created_at >= day_ago,
        )
    )
    if (sent_today or 0) >= settings.SMS_MAX_PER_PHONE_PER_DAY:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много запросов кода на этот номер. Попробуйте завтра.",
        )

    # Старые неиспользованные коды гасим: активным считается только последний.
    await db.execute(
        update(PhoneVerificationCode)
        .where(
            PhoneVerificationCode.phone == phone,
            PhoneVerificationCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )

    code = f"{secrets.randbelow(1_000_000):06d}"
    record = PhoneVerificationCode(
        phone=phone,
        code_hash=_hash_code(code),
        expires_at=now + timedelta(seconds=settings.SMS_CODE_TTL_SECONDS),
        attempts=0,
        max_attempts=settings.SMS_MAX_ATTEMPTS,
        ip_address=request.client.host if request.client else None,
    )
    db.add(record)
    await db.commit()

    try:
        await send_verification_code(phone, code)
    except Exception:
        logger.exception("Не удалось отправить SMS на %s", phone)
        record.consumed_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Не удалось отправить SMS. Попробуйте позже.",
        )

    debug_code = None
    if settings.SMS_DEBUG_RETURN_CODE or settings.SMS_PROVIDER.lower() == "console":
        debug_code = code

    return PhoneSendCodeResponse(
        message="Код отправлен",
        retry_after=settings.SMS_RESEND_COOLDOWN_SECONDS,
        debug_code=debug_code,
    )


@router.post(
    "/phone/verify",
    response_model=PhoneVerifyResponse,
    summary="Подтвердить номер телефона кодом",
    dependencies=[Depends(sms_verify_limiter)],
)
async def verify_phone_code(
    payload: PhoneVerifyRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Проверяет код и привязывает подтверждённый номер к аккаунту."""
    now = datetime.now(timezone.utc)

    record = (
        await db.execute(
            select(PhoneVerificationCode)
            .where(
                PhoneVerificationCode.phone == payload.phone,
                PhoneVerificationCode.consumed_at.is_(None),
            )
            .order_by(PhoneVerificationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Код не найден. Запросите новый код.",
        )
    if _as_utc(record.expires_at) < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Срок действия кода истёк. Запросите новый код.",
        )
    if record.attempts >= record.max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много неверных попыток. Запросите новый код.",
        )

    if not hmac.compare_digest(record.code_hash, _hash_code(payload.code)):
        record.attempts += 1
        await db.commit()
        attempts_left = max(0, record.max_attempts - record.attempts)
        if attempts_left == 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Слишком много неверных попыток. Запросите новый код.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Неверный код. Осталось попыток: {attempts_left}",
        )

    other_user = await db.execute(
        select(User.id)
        .where(
            User.phone == payload.phone,
            User.phone_verified_at.is_not(None),
            User.id != current_user.id,
        )
        .limit(1)
    )
    if other_user.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Этот номер уже привязан к другому аккаунту",
        )

    record.consumed_at = now
    current_user.phone = payload.phone
    current_user.phone_verified_at = now
    await db.commit()

    return PhoneVerifyResponse(verified=True, phone=payload.phone)


@router.get(
    "/phone/status",
    response_model=PhoneStatusResponse,
    summary="Статус подтверждения телефона",
)
async def phone_status(
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Возвращает номер и признак подтверждения для текущего пользователя."""
    return PhoneStatusResponse(
        phone=current_user.phone,
        verified=current_user.phone_verified_at is not None,
    )


@router.post(
    "/email/send-code",
    response_model=EmailSendCodeResponse,
    summary="Отправить код подтверждения email",
    dependencies=[Depends(email_send_limiter)],
)
async def send_email_code(
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Отправляет одноразовый код строго на email текущего пользователя.

    Email в теле запроса не принимается: исключаем подмену адреса и перебор
    чужих ящиков. Действуют пауза между отправками, суточный лимит на
    пользователя и rate limiter по IP.
    """
    now = datetime.now(timezone.utc)

    if current_user.email_verified_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email уже подтверждён",
        )

    last_code = (
        await db.execute(
            select(EmailVerificationCode)
            .where(EmailVerificationCode.user_id == current_user.id)
            .order_by(EmailVerificationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if last_code is not None:
        elapsed = (now - _as_utc(last_code.created_at)).total_seconds()
        if elapsed < settings.EMAIL_RESEND_COOLDOWN_SECONDS:
            retry_after = max(1, int(settings.EMAIL_RESEND_COOLDOWN_SECONDS - elapsed))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Код уже отправлен. Повторите через {retry_after} сек.",
                headers={"Retry-After": str(retry_after)},
            )

    day_ago = now - timedelta(days=1)
    sent_today = await db.scalar(
        select(func.count())
        .select_from(EmailVerificationCode)
        .where(
            EmailVerificationCode.user_id == current_user.id,
            EmailVerificationCode.created_at >= day_ago,
        )
    )
    if (sent_today or 0) >= settings.EMAIL_MAX_PER_USER_PER_DAY:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много запросов кода. Попробуйте позже.",
        )

    # Активным считается только последний код: старые гасим.
    await db.execute(
        update(EmailVerificationCode)
        .where(
            EmailVerificationCode.user_id == current_user.id,
            EmailVerificationCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )

    code = f"{secrets.randbelow(1_000_000):06d}"
    record = EmailVerificationCode(
        user_id=current_user.id,
        code_hash=_hash_code(code),
        expires_at=now + timedelta(seconds=settings.EMAIL_CODE_TTL_SECONDS),
        attempts=0,
        max_attempts=settings.EMAIL_MAX_ATTEMPTS,
        ip_address=request.client.host if request.client else None,
    )
    db.add(record)
    await db.commit()

    try:
        await send_email_verification_code(current_user.email, code)
    except Exception:
        logger.exception("Не удалось отправить письмо на %s", current_user.email)
        record.consumed_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Не удалось отправить письмо. Попробуйте позже.",
        )

    debug_code = None
    if settings.EMAIL_PROVIDER.lower() == "console":
        debug_code = code

    return EmailSendCodeResponse(
        message=f"Код отправлен на {current_user.email}",
        retry_after=settings.EMAIL_RESEND_COOLDOWN_SECONDS,
        debug_code=debug_code,
    )


@router.post(
    "/email/verify",
    response_model=EmailVerifyResponse,
    summary="Подтвердить email кодом",
    dependencies=[Depends(email_verify_limiter)],
)
async def verify_email_code(
    payload: EmailVerifyRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Проверяет код и помечает email текущего пользователя подтверждённым."""
    now = datetime.now(timezone.utc)

    record = (
        await db.execute(
            select(EmailVerificationCode)
            .where(
                EmailVerificationCode.user_id == current_user.id,
                EmailVerificationCode.consumed_at.is_(None),
            )
            .order_by(EmailVerificationCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Код не найден. Запросите новый код.",
        )
    if _as_utc(record.expires_at) < now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Срок действия кода истёк. Запросите новый код.",
        )
    if record.attempts >= record.max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много неверных попыток. Запросите новый код.",
        )

    if not hmac.compare_digest(record.code_hash, _hash_code(payload.code)):
        record.attempts += 1
        await db.commit()
        attempts_left = max(0, record.max_attempts - record.attempts)
        if attempts_left == 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Слишком много неверных попыток. Запросите новый код.",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Неверный код. Осталось попыток: {attempts_left}",
        )

    record.consumed_at = now
    current_user.email_verified_at = now
    await db.commit()

    return EmailVerifyResponse(verified=True, email=current_user.email)


@router.get(
    "/email/status",
    response_model=EmailStatusResponse,
    summary="Статус подтверждения email",
)
async def email_status(
    current_user: User = Depends(get_current_active_user),
) -> Any:
    """Возвращает email и признак подтверждения для текущего пользователя."""
    return EmailStatusResponse(
        email=current_user.email,
        verified=current_user.email_verified_at is not None,
    )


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
        jti = payload.get("jti")
        if is_token_revoked(jti):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Данный refresh токен был отозван"
            )
    except (jwt.PyJWTError, Exception) as exc:
        if isinstance(exc, HTTPException):
            raise exc
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный или истекший refresh токен"
        )

    # Отзываем использованный токен для обеспечения ротации
    if jti:
        revoke_token(jti)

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


@router.post(
    "/logout",
    summary="Выход из системы и отзыв refresh токена",
    description="Отзывает переданный refresh токен."
)
async def logout(
    req: RefreshTokenRequest,
) -> Any:
    """Отзыв refresh токена при выходе из аккаунта."""
    try:
        payload = decode_token(req.refresh_token)
        jti = payload.get("jti")
        if jti:
            revoke_token(jti)
    except Exception:
        pass
    return {"message": "Успешный выход из системы"}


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

    new_pwd = update_data.new_password or update_data.password
    if new_pwd is not None:
        if not update_data.current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Для изменения пароля необходимо указать текущий пароль (current_password)"
            )
        if not verify_password(update_data.current_password, current_user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Неверный текущий пароль"
            )
        current_user.hashed_password = get_password_hash(new_pwd)

    await db.commit()
    await db.refresh(current_user)
    return current_user
