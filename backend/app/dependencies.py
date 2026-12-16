from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Organization, User
from .security import decode_token

Db = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)


def denied():
    return HTTPException(
        status_code=401,
        detail='Credenciales o sesión no válidas.',
        headers={'WWW-Authenticate': 'Bearer'},
    )


def current_user(
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    if not credentials:
        raise denied()
    try:
        user_id = decode_token(credentials.credentials)
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise denied()
    result = db.execute(
        select(User, Organization)
        .join(Organization, User.organization_id == Organization.id)
        .where(
            User.id == user_id,
            User.active.is_(True),
            Organization.active.is_(True),
        )
    ).one_or_none()
    if result is None:
        raise denied()
    return result


Identity = Annotated[tuple[User, Organization], Depends(current_user)]
