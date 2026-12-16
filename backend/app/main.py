from typing import Annotated
import jwt
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from .config import get_settings
from .db import get_db
from .models import Organization, User
from .security import DUMMY_HASH, decode_token, issue_token, verify_password

app = FastAPI(title='ArcadeX API', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=False, allow_methods=['GET','POST'], allow_headers=['Authorization','Content-Type'])
Db = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'


def denied():
    return HTTPException(status_code=401, detail='Credenciales o sesión no válidas.', headers={'WWW-Authenticate':'Bearer'})


def current_user(db: Db, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not credentials:
        raise denied()
    try:
        user_id = decode_token(credentials.credentials)
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise denied()
    result = db.execute(select(User, Organization).join(Organization, User.organization_id == Organization.id).where(User.id == user_id, User.active.is_(True), Organization.active.is_(True))).one_or_none()
    if result is None:
        raise denied()
    return result

Identity = Annotated[tuple[User, Organization], Depends(current_user)]

@app.get('/health')
def health():
    return {'status':'ok','version':'0.1.0'}

@app.post('/auth/login', response_model=TokenResponse)
def login(data: LoginRequest, db: Db):
    result = db.execute(select(User, Organization).join(Organization, User.organization_id == Organization.id).where(User.email == str(data.email).lower())).one_or_none()
    valid = verify_password(data.password, result[0].password_hash if result else DUMMY_HASH)
    if not result or not valid or not result[0].active or not result[1].active:
        raise denied()
    return TokenResponse(access_token=issue_token(result[0].id))

@app.get('/auth/me')
def me(identity: Identity):
    user, org = identity
    return {'id':user.id,'name':user.name,'email':user.email,'role':user.role,'organization':{'id':org.id,'name':org.name}}

@app.get('/dashboard')
def dashboard(identity: Identity):
    _, org = identity
    # Operational modules do not exist yet; do not report fabricated or zero data.
    return {'organization_id':org.id,'modules':{'machines':'planned','locations':'planned','routes':'planned','collections':'planned'},'metrics':None}
