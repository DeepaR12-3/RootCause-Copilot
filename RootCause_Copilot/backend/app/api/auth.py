"""Login and user management."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import DB, Admin, Viewer
from app.core.responses import ok
from app.core.security import create_token, hash_password, login_limiter, verify_password
from app.models import User
from app.remediation.service import audit
from app.schemas import UserCreate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def login(request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DB) -> dict:
    """Returns a standard OAuth2 token response, so the docs page's Authorize button works."""
    client = request.client.host if request.client else "unknown"
    if not login_limiter.allow(client):
        raise HTTPException(429, "Too many login attempts; try again in a minute")
    user = db.query(User).filter(User.username == form.username).one_or_none()
    if user is None or not user.is_active or not verify_password(form.password, user.password_hash):
        audit(db, form.username[:64], "auth.login_failed", None, {"client": client})
        db.commit()
        raise HTTPException(401, "Incorrect username or password")
    audit(db, user.username, "auth.login", None, {"client": client})
    db.commit()
    return {"access_token": create_token(user), "token_type": "bearer", "username": user.username, "role": user.role}


@router.get("/me")
def me(user: Viewer) -> dict:
    return ok({"username": user.username, "role": user.role})


@router.get("/users")
def list_users(_: Admin, db: DB) -> dict:
    return ok([{"id": u.id, "username": u.username, "role": u.role, "is_active": u.is_active} for u in db.query(User).order_by(User.username)])


@router.post("/users", status_code=201)
def create_user(body: UserCreate, admin: Admin, db: DB) -> dict:
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(409, "Username already exists")
    user = User(username=body.username, password_hash=hash_password(body.password), role=body.role)
    db.add(user)
    audit(db, admin.username, "user.created", body.username, {"role": body.role})
    db.commit()
    return ok({"id": user.id, "username": user.username, "role": user.role})
