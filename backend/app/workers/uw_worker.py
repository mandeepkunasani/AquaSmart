"""Background worker: claims one queued underwater video at a time. Heavy work stays out of the API request path."""
import logging

from sqlalchemy import select, update

from app.core.database import SessionLocal
from app.cv import pipeline
from app.models import UwVideo

log = logging.getLogger("aquasmart.uw.worker")


def process_one() -> str | None:
    db = SessionLocal()
    try:
        vid = db.scalar(select(UwVideo.id).where(UwVideo.status == "queued").order_by(UwVideo.created_at).limit(1))
        if vid is None:
            return None
        claimed = db.execute(update(UwVideo).where(UwVideo.id == vid, UwVideo.status == "queued").values(status="processing"))
        db.commit()
        if claimed.rowcount != 1:
            return None
        pipeline.run_video(db, vid)
        return vid
    except Exception:
        log.exception("underwater worker failure")
        db.rollback()
        return None
    finally:
        db.close()


def recover_interrupted():
    """On start-up, videos left 'processing' by a crash are re-queued."""
    db = SessionLocal()
    try:
        db.execute(update(UwVideo).where(UwVideo.status == "processing").values(status="queued", progress=0.0))
        db.commit()
    finally:
        db.close()
