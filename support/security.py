from __future__ import annotations

from datetime import datetime, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User

settings = get_settings()
serializer = URLSafeTimedSerializer(settings.session_secret, salt="egor_davydov.session")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


def create_session_token(user: User) -> str:
    return serializer.dumps({"user_id": user.id, "issued_at": datetime.now(timezone.utc).isoformat()})


def read_session_token(token: str | None) -> int | None:
    if not token:
        return None
    try:
        payload = serializer.loads(token, max_age=60 * 60 * 24 * 14)
    except (BadSignature, SignatureExpired):
        return None
    user_id = payload.get("user_id")
    return user_id if isinstance(user_id, int) else None


def current_user_optional(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = read_session_token(request.cookies.get(settings.session_cookie))
    return db.get(User, user_id) if user_id is not None else None


def current_user(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Требуется вход в систему")
    return user


def support_user(user: User = Depends(current_user)) -> User:
    if user.role != "support":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Операция доступна только сотруднику поддержки")
    return user
