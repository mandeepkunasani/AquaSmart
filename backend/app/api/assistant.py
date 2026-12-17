from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import User
from app.services import assistant

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class Ask(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@router.post("")
def ask(body: Ask, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return assistant.answer(db, user, body.message)


@router.get("/examples")
def examples(user: User = Depends(get_current_user)):
    return assistant.EXAMPLES
