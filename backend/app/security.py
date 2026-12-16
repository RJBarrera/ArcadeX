from datetime import datetime, timedelta, timezone
from uuid import UUID
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from .config import get_settings

hasher = PasswordHasher()

def hash_password(password: str) -> str:
    return hasher.hash(password)

def verify_password(password: str, encoded: str) -> bool:
    try:
        return hasher.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False

# Equalize work for nonexistent accounts; generated once per process.
DUMMY_HASH = hash_password('arcadex-invalid-account-placeholder')

def issue_token(user_id: UUID) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub': str(user_id), 'iat': now, 'exp': now + timedelta(minutes=settings.access_token_minutes), 'iss': 'arcadex', 'aud': 'arcadex-web'}, settings.jwt_secret, algorithm='HS256')

def decode_token(token: str) -> UUID:
    claims = jwt.decode(token, get_settings().jwt_secret, algorithms=['HS256'], issuer='arcadex', audience='arcadex-web', options={'require':['sub','iat','exp','iss','aud']})
    return UUID(claims['sub'])
