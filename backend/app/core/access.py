"""Strict account-level data isolation.

farmer      -> only farms they own (read + write)
technician  -> read-only on farms with a service request assigned to them that is not closed/cancelled
super_admin -> everything
Unauthorised resources return 404 (not 403) so their existence is not revealed."""
from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import Aerator, Camera, Device, Farm, Role, ServiceRequest, Tank, User

ACTIVE_JOB = ("assigned", "accepted", "in_progress")


def technician_farm_ids(db: Session, user: User) -> list[str]:
    return list(db.scalars(select(ServiceRequest.farm_id).where(ServiceRequest.technician_id == user.id,
                                                                ServiceRequest.status.in_(ACTIVE_JOB))).all())


def visible_farm_ids(db: Session, user: User) -> list[str] | None:
    """None means 'all farms' (admin)."""
    if user.role == Role.SUPER_ADMIN:
        return None
    if user.role == Role.FARMER:
        return list(db.scalars(select(Farm.id).where(Farm.owner_id == user.id)).all())
    return technician_farm_ids(db, user)


def scope(stmt: Select, column, db: Session, user: User) -> Select:
    ids = visible_farm_ids(db, user)
    return stmt if ids is None else stmt.where(column.in_(ids or ["__none__"]))


def _not_found(what: str):
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def get_farm(db: Session, user: User, farm_id: str, write: bool = False) -> Farm:
    farm = db.get(Farm, farm_id)
    if farm is None:
        raise _not_found("Farm")
    if user.role == Role.SUPER_ADMIN:
        return farm
    if user.role == Role.FARMER and farm.owner_id == user.id:
        return farm
    if user.role == Role.TECHNICIAN and not write and farm.id in technician_farm_ids(db, user):
        return farm
    raise _not_found("Farm")


def get_tank(db: Session, user: User, tank_id: str, write: bool = False) -> Tank:
    tank = db.get(Tank, tank_id)
    if tank is None:
        raise _not_found("Tank")
    get_farm(db, user, tank.farm_id, write)
    return tank


def get_owned(db: Session, user: User, model, obj_id: str, write: bool = False):
    obj = db.get(model, obj_id)
    if obj is None:
        raise _not_found(model.__name__)
    get_farm(db, user, obj.farm_id, write)
    return obj


def get_device(db, user, i, write=False) -> Device:
    return get_owned(db, user, Device, i, write)


def get_aerator(db, user, i, write=False) -> Aerator:
    return get_owned(db, user, Aerator, i, write)


def get_camera(db, user, i, write=False) -> Camera:
    return get_owned(db, user, Camera, i, write)
