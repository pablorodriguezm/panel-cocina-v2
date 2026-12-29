"""Las rutas de la casa completa (app/hogar.py, docs/CASA-COMPLETA.md). Todas piden haber entrado, menos la entrada.

GET  /api/hogar-completo                 → estancias, entidades, favoritos y ocultos
GET  /api/hogar-completo/cambios         → lo que cambia, al momento (Server-Sent Events)
GET  /api/hogar-completo/todo            → todas las entidades de Home Assistant con su estado
GET  /api/hogar-completo/entidad/{id}    → la ficha de cualquiera, con sus atributos (y lo pendiente de una lista)
GET  /api/hogar-completo/historial/{id}  → sus últimas 24 h
GET  /api/hogar-completo/energia?que=casa|coche|red|gas&periodo=dia|semana|mes|ano&dia=AAAA-MM-DD
GET  /api/hogar-completo/compra?periodo=mes|3m|12m → qué se compra más, por los tickets del súper (app/compra.py)
GET  /api/hogar-completo/calefaccion     → curva de hoy, sesiones y cambios de consigna de cada habitación
GET  /api/hogar-completo/detecciones     → movimiento, puertas y cerraduras de ayer y hoy
GET  /api/hogar-completo/camara/{id} y /caratula/{id} → imágenes, bajadas por el servidor
POST /api/hogar-completo/orden           → {entidad, accion, valor…}
POST /api/hogar-completo/apagar-luces    → {estancia} o toda la casa
POST /api/hogar-completo/favorito y /ocultar → {entidad, puesto}
POST /api/hogar-completo/compra/categoria → {producto, categoria}; sin categoria, la automática
POST /api/hogar-completo/compra/pasar y /compra/saltar → {clave}: algo que puede faltar, a la Compra o descartado
POST /api/hogar-completo/foto             → la foto de avatar de quien ha entrado (el cuerpo es la imagen); /foto/quitar
POST /api/hogar-completo/entrar {usuario, clave} y /salir
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import compra, config, demo, energy, fotos, hogar, hogar_datos, house, menu, sources, tickets
from .cache import Cached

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


@router.post("/foto")
async def set_photo(request: Request, who: str = Depends(user)):
    """La foto de avatar de quien ha entrado: solo la suya."""
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > fotos.MAX_AVATAR:
            raise HTTPException(413, "La foto pesa demasiado")
    try:
        await asyncio.to_thread(fotos.save_avatar, who, bytes(data))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except OSError as e:
        log.warning("No se puede guardar la foto: %s", e)
        raise HTTPException(500, "No se puede guardar la foto")
    return {"foto": fotos.avatar_url(who)}


@router.post("/foto/quitar")
async def remove_photo(who: str = Depends(user)):
    fotos.delete_avatar(who)
    return {"foto": None}


@router.get("/cambios")
async def changes(request: Request, _: str = Depends(user)):
    # X-Accel-Buffering: que el proxy inverso (nginx del Synology) no se guarde los cambios
    return StreamingResponse(_home(request).stream(), media_type="text/event-stream",
                             headers={**PRIVATE, "X-Accel-Buffering": "no"})


@router.get("/todo")
async def everything(request: Request, _: str = Depends(user)):
    return JSONResponse({"entidades": _home(request).everything()}, headers=PRIVATE)


@router.get("/entidad/{eid}")
async def entity(eid: str, request: Request, _: str = Depends(user)):
    h = _home(request)
    if eid not in h.states:
        raise HTTPException(404, "Esa entidad no existe")
    out = h.detail(eid)
    if eid.startswith("todo.") and h.ha:
        try:
            items = (await h.request({"type": "todo/item/list", "entity_id": eid})).get("items") or []
            out["pendientes"] = [str(i.get("summary"))[:200] for i in items if i.get("status") != "completed"][:100]
        except (ConnectionError, RuntimeError, asyncio.TimeoutError) as e:
            log.info("Sin los elementos de %s: %s", eid, e)
    return JSONResponse(out, headers=PRIVATE)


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


_prices: dict[date, dict[datetime, float]] = {}  # el PVPC de cada día ya pedido (los pasados no cambian)


async def _pvpc(h: hogar.Hogar, first: date, last: date) -> dict[datetime, float]:
    if not h.ha:
        return demo.hogar_prices(first, last)
    today = datetime.now(config.zone()).date()
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    missing = [d for d in days if d not in _prices]
    if missing:
        try:
            r = await h.ha.client.get(energy.REE_URL, params=energy.ree_params(missing[0], missing[-1]), timeout=sources.TIMEOUT)
            r.raise_for_status()
            got: dict[date, dict[datetime, float]] = {}
            for p in energy.parse_ree(r.json(), config.zone()):
                got.setdefault(p.time.date(), {}).setdefault(p.time, p.eur_kwh)
            _prices.update({d: v for d, v in got.items() if d <= today})
        except (httpx.HTTPError, ValueError, KeyError) as e:
            log.warning("Sin el PVPC de %s a %s: %s", missing[0], missing[-1], type(e).__name__)
    return {t: v for d in days for t, v in _prices.get(d, {}).items()}


@router.get("/energia")
async def energy_use(request: Request, que: str = "casa", periodo: str = "dia", dia: str | None = None, _: str = Depends(user)):
    h, now = _home(request), datetime.now(config.zone())
    try:
        day = min(date.fromisoformat(dia), now.date()) if dia else now.date()
    except ValueError:
        raise HTTPException(400, "Fecha incorrecta")
    if que not in ("casa", "coche", "red", "gas") or periodo not in hogar_datos.PERIODS or day.year < 2020:
        raise HTTPException(400, "Se esperaba que, periodo y dia")
    if que == "gas":
        return JSONResponse(hogar_datos.gas_view(request.app.state.gas_days(), periodo, day, now), headers=PRIVATE)

    async def prices(first: date, last: date):
        return await _pvpc(h, first, last)
    try:
        data = await hogar_datos.energy_view(que, periodo, day, now, h.statistics if h.ha else demo.hogar_statistics, prices)
    except (ConnectionError, RuntimeError, asyncio.TimeoutError) as e:
        log.warning("Sin estadísticas de energía: %s", e)
        raise HTTPException(502, "Home Assistant no da las estadísticas de energía") from e
    return JSONResponse(data, headers=PRIVATE)


DESDE = "tickets"  # en lo pasado a la Compra (menu.Store), en vez de la semana del menú


async def _missing(request: Request) -> list[dict]:
    """Lo que puede faltar, con lo que ya está en la Compra señalado. Lo tachado en la tablet se acaba de comprar: no sale."""
    store, today = request.app.state.receipts(), datetime.now(config.zone()).date()
    found = await asyncio.to_thread(compra.missing, list(store.items), today, store.categories, store.skipped)
    items, pending = request.app.state.shopping_list(), request.app.state.to_shopping.pending
    bought = [i["titulo"] for i in items if i.get("marcado")]
    names, mine = [i["titulo"] for i in items], {p["clave"] for p in pending if p["semana"] == DESDE and not p["entregado"]}
    return [{**p, "pasado": p["clave"] in mine, "en_lista": p["clave"] in mine or compra.listed(p["nombre"], names)}
            for p in found if p["clave"] in mine or not compra.listed(p["nombre"], bought)]


async def _missing_item(body: dict, request: Request) -> dict:
    item = next((p for p in await _missing(request) if p["clave"] == body.get("clave")), None)
    if item is None:
        raise HTTPException(404, "Eso ya no está en «Os puede faltar»")
    return item


@router.get("/compra")
async def shopping(request: Request, periodo: str = "12m", _: str = Depends(user)):
    if periodo not in compra.PERIODOS:
        raise HTTPException(400, "Se esperaba periodo: mes, 3m o 12m")
    store, today = request.app.state.receipts(), datetime.now(config.zone()).date()
    return JSONResponse({"supers": {k: {"nombre": s["nombre"], "color": s["color"]} for k, s in tickets.SUPERS.items()},
                         **await asyncio.to_thread(compra.stats, list(store.items), today, periodo, store.categories),
                         "faltan": await _missing(request)}, headers=PRIVATE)


@router.post("/compra/categoria")
async def product_category(body: dict, request: Request, _: str = Depends(user)):
    name, to = body.get("producto"), body.get("categoria")
    if not isinstance(name, str) or not (to is None or isinstance(to, str)):
        raise HTTPException(400, "Se esperaba producto y categoria")
    try:
        await asyncio.to_thread(request.app.state.receipts().set_category, name, to)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/compra/pasar")
async def product_to_shopping(body: dict, request: Request, _: str = Depends(user)):
    """Pasa algo que puede faltar a la Compra, o lo quita si el Atajo aún no lo ha recogido."""
    item = await _missing_item(body, request)
    if item["pasado"] or not item["en_lista"]:
        request.app.state.to_shopping.toggle(DESDE, {"clave": item["clave"], "recordatorio": item["nombre"]})
    return {"faltan": await _missing(request)}


@router.post("/compra/saltar")
async def product_skip(body: dict, request: Request, _: str = Depends(user)):
    item = await _missing_item(body, request)
    await asyncio.to_thread(request.app.state.receipts().skip, item["clave"], item["ultima"])
    return {"faltan": await _missing(request)}


async def _heating(h: hogar.Hogar) -> dict:
    zone = config.zone()
    now = datetime.now(zone)
    since = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    ids = h.heated_rooms()

    async def one(eid: str) -> list[dict]:
        if not h.ha:
            return demo.hogar_heating(h.states[eid], since, now)
        try:
            return await h.ha.history(eid, since - timedelta(hours=1), now, attributes=True)
        except httpx.HTTPError as e:
            log.warning("Historial de %s: %s", eid, type(e).__name__)
            return []
    rows = dict(zip(ids, await asyncio.gather(*(one(e) for e in ids))))
    done, targets = hogar_datos.sessions(rows, since, now)
    return {"salas": {e: {"curva": house.history_summary(rows[e], now, zone, True) if rows[e] else None, "consignas": targets[e]} for e in ids},
            "sesiones": done}


@router.get("/calefaccion")
async def heating(request: Request, _: str = Depends(user)):
    h = _home(request)
    if h.heating is None:
        h.heating = Cached("casa-calefaccion", 3 * 60, lambda: _heating(h))
    got = await h.heating.get()
    if got["data"] is None:
        raise HTTPException(502, "Home Assistant no da el historial")
    return JSONResponse(got["data"], headers=PRIVATE)


@router.get("/detecciones")
async def detections(request: Request, _: str = Depends(user)):
    h, now = _home(request), datetime.now(config.zone())
    since = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    ids = h.watched()
    try:
        rows = await h.ha.histories(ids, since, now) if h.ha else demo.hogar_detections(ids, since, now)
    except httpx.HTTPError as e:
        raise HTTPException(502, "Home Assistant no da el historial") from e
    return JSONResponse({"detecciones": hogar_datos.detections(rows, since)}, headers=PRIVATE)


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
        eid = body.get("entidad")
        cat = {eid: h.meta(eid)} if isinstance(eid, str) and eid in h.states else {}
        domain, service, data = hogar.command(body, h.states, cat)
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
