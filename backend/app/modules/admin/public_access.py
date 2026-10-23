from fastapi import APIRouter, Depends, Request
from app.core.links import application_origin
from app.core.public_links import public_link_state
from app.modules.auth.dependencies import require_admin

router = APIRouter(prefix="/api/v1/admin/public-access", tags=["Public access"], dependencies=[Depends(require_admin)])


@router.get("")
def status():
    return {**public_link_state(), "application_origin": application_origin()}


@router.post("/start")
async def start(request: Request):
    return await request.app.state.quick_tunnel.start()


@router.post("/stop")
async def stop(request: Request):
    return await request.app.state.quick_tunnel.stop()
