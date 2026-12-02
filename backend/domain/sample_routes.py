"""Lender authorization endpoints for borrowed wash-volume samples."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain import sample_shares

router = APIRouter(tags=["Sample lending"])


@router.get("/stops/{stop_id}/sample-authorization")
def get_authorization(stop_id: int, _=Depends(allow())):
    with transaction() as conn:
        return sample_shares.authorization(conn, stop_id)


@router.post("/stops/{stop_id}/sample-authorization")
def authorize(stop_id: int, user=Depends(allow("admin"))):
    with transaction() as conn:
        return sample_shares.authorize(conn, stop_id, user["id"])


@router.delete("/stops/{stop_id}/sample-authorization")
def revoke(stop_id: int, user=Depends(allow("admin"))):
    with transaction() as conn:
        return sample_shares.revoke(conn, stop_id, user["id"])
