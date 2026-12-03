"""Shared FastAPI dependencies."""
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_role
from app.database.session import get_db
from app.models import User

DB = Annotated[Session, Depends(get_db)]
Viewer = Annotated[User, Depends(get_current_user)]
Engineer = Annotated[User, Depends(require_role("engineer"))]
Admin = Annotated[User, Depends(require_role("admin"))]
