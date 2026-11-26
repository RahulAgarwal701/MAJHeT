from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import COOKIE, get_current_user, hash_password, set_session_cookie, verify_password
from app.db import get_db
from app.models import User
from app.schemas import UserOut
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, response: Response, db: Session = Depends(get_db)) -> User:
    email = body.email.lower()
    existing = db.scalar(select(User).where(func.lower(User.email) == email))
    if existing is not None:
        if existing.password_hash:
            raise HTTPException(409, "An account with this email already exists. Please log in")
        # A profile made before accounts existed: claim it by setting a password.
        user = existing
        user.full_name = body.full_name
    else:
        user = User(full_name=body.full_name, email=email)
        db.add(user)
    user.password_hash = hash_password(body.password)
    db.flush()
    audit.record(db, actor="user", action="auth.registered", entity_type="user", entity_id=user.id, user_id=user.id)
    db.commit()
    set_session_cookie(response, user.id)
    return user


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    audit.record(db, actor="user", action="auth.login", entity_type="user", entity_id=user.id, user_id=user.id)
    db.commit()
    set_session_cookie(response, user.id)
    return user


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
