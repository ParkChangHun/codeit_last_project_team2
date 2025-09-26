# backend/auth.py
import os, jwt, traceback
from fastapi import APIRouter, Depends, HTTPException, status, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from authlib.integrations.starlette_client import OAuth
from starlette.requests import Request as StarletteRequest
from jwt.exceptions import InvalidTokenError
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret")
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8501")

if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
    raise RuntimeError("GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET 환경변수를 설정하세요.")

router = APIRouter(tags=["Auth"])

# --- JWT ---
security = HTTPBearer(auto_error=False)

def get_current_user(creds: HTTPAuthorizationCredentials = Depends(security)):
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing auth token")
    token = creds.credentials
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        return payload
    except InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid auth token")

# --- OAuth ---
oauth = OAuth()
oauth.register(
    name="google",
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)

@router.get("/auth/google/login")
async def login(request: StarletteRequest):
    redirect_uri = request.url_for("auth_google_callback")
    return await oauth.google.authorize_redirect(request, redirect_uri)

@router.get("/auth/google/callback")
async def auth_google_callback(request: StarletteRequest):
    try:
        token = await oauth.google.authorize_access_token(request)
        user_info = token.get("userinfo")
        if not user_info:
            raise HTTPException(status_code=400, detail="Google OAuth failed")

        sub = user_info["sub"]
        email = user_info["email"]
        name = user_info.get("name", "")

        payload = {
            "sub": sub,
            "email": email,
            "name": name,
            "iss": "adgen-api",
            "iat": int(datetime.now().timestamp()),
            "exp": int(datetime.now().timestamp()) + 7200,
        }
        app_jwt = jwt.encode(payload, JWT_SECRET, algorithm="HS256")
        target = f"{FRONTEND_URL}/?token={app_jwt}&name={name}&email={email}"
        return RedirectResponse(url=target)
    except Exception:
        print("GOOGLE CALLBACK ERROR:\n", traceback.format_exc())
        return JSONResponse({"error": "OAuth callback failed"}, status_code=500)

@router.get("/me")
async def me(user=Depends(get_current_user)):
    return user

@router.post("/auth/logout")
async def logout(response: Response):
    return {"ok": True}

# ==== [로컬 회원가입/로그인 추가] ============================================
from typing import Optional
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from passlib.context import CryptContext

from backend.models.user_model import Base as UserBase, LocalUser

# ---- DB 연결 (SQLite 기본) ----
DB_URL = os.getenv("DB_URL", "sqlite:///./app.db")
engine = create_engine(
    DB_URL,
    connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
UserBase.metadata.create_all(bind=engine)

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def _hash_pw(p: str) -> str:
    return pwd_ctx.hash(p)

def _verify_pw(p: str, h: str) -> bool:
    return pwd_ctx.verify(p, h)

def _create_access_token(email: str, name: Optional[str] = None):
    payload = {
        "sub": email,          # subject = email
        "email": email,        # ✅ 구글과 동일하게 email 포함
        "name": name or "",    # ✅ name도 포함
        "iss": "adgen-api",
        "iat": int(datetime.now().timestamp()),
        "exp": int(datetime.now().timestamp()) + 60 * 120,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

# ---- Pydantic Schemas ----
class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    name: Optional[str] = None

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"

# ---- Endpoints ----
@router.post("/auth/signup", response_model=TokenOut, tags=["Auth"])
def signup(payload: SignupIn, db: Session = Depends(get_db)):
    # 이미 존재하는지 확인
    exists = db.query(LocalUser).filter(LocalUser.email == payload.email).first()
    if exists:
        raise HTTPException(status_code=400, detail="이미 가입된 이메일입니다.")
    user = LocalUser(
        email=payload.email,
        password_hash=_hash_pw(payload.password),
        name=payload.name,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = _create_access_token(email=user.email, name=user.name)
    return {"access_token": token, "token_type": "bearer"}

@router.post("/auth/login", response_model=TokenOut, tags=["Auth"])
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(LocalUser).filter(LocalUser.email == payload.email).first()
    if not user or not _verify_pw(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 올바르지 않습니다.")
    token = _create_access_token(email=user.email, name=user.name)
    return {"access_token": token, "token_type": "bearer"}
# ========================================================================
