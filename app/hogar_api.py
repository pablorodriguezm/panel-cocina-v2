"""Las rutas de la casa completa (app/hogar.py, docs/CASA-COMPLETA.md). Todas piden haber entrado, menos la entrada.

GET  /api/hogar-completo                 → estancias, entidades, favoritos y ocultos
GET  /api/hogar-completo/cambios         → lo que cambia, al momento (Server-Sent Events)
GET  /api/hogar-completo/todo            → todas las entidades de Home Assistant con su estado
GET  /api/hogar-completo/historial/{id}  → sus últimas 24 h
GET  /api/hogar-completo/camara/{id} y /caratula/{id} → imágenes, bajadas por el servidor
POST /api/hogar-completo/orden           → {entidad, accion, valor…}
POST /api/hogar-completo/apagar-luces    → {estancia} o toda la casa
POST /api/hogar-completo/favorito y /ocultar → {entidad, puesto}
POST /api/hogar-completo/entrar {usuario, clave} y /salir
"""
from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import config, demo, hogar, sources

log = logging.getLogger("hogar")
router = APIRouter(prefix="/api/hogar-completo")
PRIVATE = {"Cache-Control": "no-store"}


def _home(request: Request) -> hogar.Hogar:
    return request.app.state.hogar


def user(request: Request) -> str:
    h = _home(request)
    if not h.door.configured():
        raise HTTPException(503, "Falta CASA_CLAVE_… en Portainer (al menos 8 caracteres)")
    who = h.door.who(request.cookies.get(hogar.COOKIE))
    if not who:
        raise HTTPException(401, "Hay que entrar")
    return who


@router.post("/entrar")
async def enter(body: dict, request: Request):
    h = _home(request)
    if not h.door.configured():
        raise HTTPException(503, "Falta CASA_CLAVE_… en Portainer (al menos 8 caracteres)")
    try:
        cookie = h.door.enter(body.get("usuario"), body.get("clave") or "")
    except PermissionError as e:
        raise HTTPException(429, str(e))
    if not cookie:
        raise HTTPException(401, "Clave incorrecta")
    # Detrás del proxy del Synology el panel se sirve por http: si por fuera es https, la cookie va solo por https
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"
    res = JSONResponse({"ok": True})
    res.set_cookie(hogar.COOKIE, cookie, max_age=hogar.SESSION_S, httponly=True, samesite="lax", secure=secure, path="/api/hogar-completo")
    return res


@router.post("/salir")
async def leave():
    res = JSONResponse({"ok": True})
    res.delete_cookie(hogar.COOKIE, path="/api/hogar-completo")
    return res


@router.get("")
async def home(request: Request, who: str = Depends(user)):
    return JSONResponse(_home(request).full_view(who), headers=PRIVATE)


@router.get("/cambios")
async def changes(request: Request, _: str = Depends(user)):
    # X-Accel-Buffering: que el proxy inverso (nginx del Synology) no se guarde los cambios
    return StreamingResponse(_home(request).stream(), media_type="text/event-stream",
                             headers={**PRIVATE, "X-Accel-Buffering": "no"})


@router.get("/todo")
async def everything(request: Request, _: str = Depends(user)):
    return JSONResponse({"entidades": _home(request).everything()}, headers=PRIVATE)


@router.get("/historial/{eid}")
async def history(eid: str, request: Request, _: str = Depends(user)):
    h = _home(request)
    if eid not in h.states:
        raise HTTPException(404, "Esa entidad no existe")
    start, end = hogar.day_range()
    try:
        rows = await h.ha.history(eid, start, end) if h.ha else demo.hogar_history(h.states[eid], start, end)
    except httpx.HTTPError as e:
        raise HTTPException(502, "Home Assistant no da el historial") from e
    return JSONResponse(hogar.history_view(rows, start, end), headers=PRIVATE)


@router.get("/caratula/{eid}")
async def cover(eid: str, request: Request, _: str = Depends(user)):
    h = _home(request)
    if not eid.startswith("media_player.") or eid not in h.catalog() or not h.ha:
        raise HTTPException(404, "Sin carátula")
    try:
        got = await sources.music_cover(h.ha, h.states.get(eid))
    except httpx.HTTPError:
        got = None
    if not got:
        raise HTTPException(404, "Sin carátula")
    return Response(got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=3600"})


@router.get("/camara/{eid}")
async def camera(eid: str, request: Request, _: str = Depends(user)):
    h = _home(request)
    if not eid.startswith("camera.") or eid not in h.catalog():
        raise HTTPException(404, "Esa cámara no existe")
    if not h.ha:
        return Response(demo.HOGAR_CAMERA, media_type="image/svg+xml", headers=PRIVATE)
    try:
        r = await h.ha.client.get(f"{h.ha._base}/api/camera_proxy/{eid}", headers=h.ha._headers(), timeout=sources.TIMEOUT)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise HTTPException(502, "La cámara no contesta") from e
    kind = r.headers.get("content-type", "").split(";")[0]
    if kind not in ("image/jpeg", "image/png", "image/webp"):
        raise HTTPException(502, "La cámara no ha dado una imagen")
    return Response(r.content, media_type=kind, headers=PRIVATE)


async def _send(h: hogar.Hogar, domain: str, service: str, data: dict) -> None:
    if not h.ha:
        demo.hogar_command(h, domain, service, data)
        return
    try:
        await h.ha.call(domain, service, data)
    except httpx.HTTPError as e:
        log.warning("Orden %s.%s sin hacer: %s", domain, service, type(e).__name__)
        raise HTTPException(502, "Home Assistant no ha podido hacerlo") from e


@router.post("/orden")
async def order(body: dict, request: Request, who: str = Depends(user)):
    h = _home(request)
    try:
        domain, service, data = hogar.command(body, h.states, h.catalog())
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    await _send(h, domain, service, data)
    log.info("%s: %s.%s %s", who, domain, service, data["entity_id"])
    return {"ok": True}


@router.post("/apagar-luces")
async def lights_off(body: dict, request: Request, _: str = Depends(user)):
    h = _home(request)
    ids = hogar.lights_on(h.states, h.catalog(), body.get("estancia"))
    if ids:
        await _send(h, "light", "turn_off", {"entity_id": ids})
    return {"ok": True, "apagadas": len(ids)}


@router.post("/favorito")
async def favorite(body: dict, request: Request, who: str = Depends(user)):
    try:
        _home(request).set_favorite(who, str(body.get("entidad")), body.get("puesto") is True)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/ocultar")
async def hide(body: dict, request: Request, _: str = Depends(user)):
    try:
        _home(request).set_hidden(str(body.get("entidad")), body.get("puesto") is True)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


def users_ready() -> list[str]:
    """Quién tiene clave puesta (para el registro y la salud, sin la clave)."""
    ready = hogar.passwords()
    return [u["nombre"] for u in config.public_users() if u["id"] in ready]
