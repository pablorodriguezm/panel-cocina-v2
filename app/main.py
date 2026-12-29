"""Panel de cocina: API de solo lectura para la tablet y la propia web.

GET  /api/hogar           → lo común: tiempo, luz (y si calentar con gas o aire), calendario (y festivos, F1 y fútbol),
                            recordatorios, coche, cuentas atrás y «Ahora importa» (docs/AHORA.md)
POST /api/ahora/visto     → «Ya lo he visto» de un chip de «Ahora importa» con quitable (los «ha terminado») {id}
GET  /api/wifi            → QR de la wifi de invitados (docs/WIFI.md); 404 si no está configurada
GET  /api/wifi/invitados  → quién espera en el portal de UniFi; POST /api/wifi/invitados/{id}/autorizar lo deja entrar
POST /api/recordatorios   → el Atajo del iPhone envía las listas de Recordatorios (cabecera X-Panel-Token)
POST /api/recordatorios/recoger → el Atajo recoge lo pasado a la compra y lo marcado como comprado (X-Panel-Token)
POST /api/recordatorios/marcar  → la tablet marca (o desmarca) algo de la compra como comprado
GET  /api/menu?semana=0   → menú de la semana (0 esta, 1 la siguiente) y sus ingredientes
GET  /api/tv              → canales de la pestaña TV
GET  /api/tv/hls?u=…&s=…  → intermediario de vídeo: solo direcciones firmadas por el panel (?k=… si llevan la clave IPTV)
GET  /api/tv/iptv         → «Mi lista»: grupos y canales en directo de la lista IPTV privada
GET  /api/tv/iptv/{id}    → la emisión de un canal de «Mi lista» (sin que su dirección con la clave salga de aquí)
GET  /api/podcasts        → podcasts de Overcast: «para seguir» y tus podcasts (docs/PODCASTS.md)
GET  /api/podcasts/podcast?ruta=…  → capítulos de un podcast
GET  /api/podcasts/episodio/{id}   → audio y por dónde ibas de un capítulo
POST /api/podcasts/progreso        → guarda en Overcast por dónde vas {id, segundos, terminado}
POST /api/podcasts/fijar           → fija un podcast arriba de la lista o lo quita {ruta, fijado}
GET  /api/cocina          → temporizadores y estado del fogón (docs/COCINA.md)
POST /api/cocina/temporizadores            → nuevo temporizador {minutos, nombre}
POST /api/cocina/temporizadores/{id}/sumar → suma minutos {minutos}
DELETE /api/cocina/temporizadores/{id}     → lo quita (o lo para si está sonando)
POST /api/cocina/fogon/visto               → la tablet deja de sonar por el aviso actual del fogón
GET  /api/notas           → el tablón de notas de Tareas; POST {texto, autor, color} deja una, DELETE /api/notas/{id} la quita
POST /api/notas/vistas    → quien ha entrado ha visto las notas {usuario, hasta}: ya no se le avisa de ellas
GET  /api/mantenimiento   → lo que se repite en casa (docs/MANTENIMIENTO.md); POST {nombre, cada, unidad, proxima} añade una
PUT/DELETE /api/mantenimiento/{id} → la cambia o la quita
POST /api/mantenimiento/{id}/{hecho|deshacer|posponer} → hecho hoy {usuario}, quitar la última vez o una semana más
POST /api/copias/ok       → el stack «copias» avisa de que la copia de seguridad ha terminado (X-Panel-Token)
POST /api/menu/cambiar    → cambia la comida o la cena de un día por otro plato del mismo tipo
POST /api/menu/compra     → pasa un ingrediente del menú a la compra (o lo quita si el Atajo aún no lo ha recogido)
GET  /api/casa            → calefacción, aire, temperaturas, interruptores y música
GET  /api/musica          → «Sonando ahora»: lo que suena en el Echo de la cocina; GET /api/musica/caratula, su carátula
GET  /api/casa/historial  → ayer y hoy de cada estancia: gráfica del día, «vs. ayer» y rango de 24 h
GET  /api/tickets         → tickets del súper y lo gastado cada mes (docs/TICKETS.md); GET /api/tickets/{id}/pdf, el PDF, y
                            /api/tickets/{id}/pagina/{n}, una página como imagen; POST (el PDF, X-Panel-Token) guarda uno
GET  /api/consumo         → potencia de ahora, por aparato y consumo de hoy por horas
GET  /api/gas             → gasto de gas en directo: horas de caldera de Netatmo, kWh y € (docs/GAS.md)
POST /api/casa/{orden}    → consigna, preset, modo, corriente, interruptor o musica, solo sobre las entidades de config.yaml
GET /api/usuario/{id}     → lo de cada uno: su trayecto
GET /api/fotos            → fotos del bloqueo, de un álbum de Immich (docs/FOTOS.md); GET /api/fotos/{clave}, una, y
                            /api/fotos/avatar/{usuario}, la de un avatar (se pone en /casa)
GET /api/usuarios         → avatares de la pantalla de bloqueo y ajustes de pantalla
/api/hogar-completo/…     → la casa completa (/casa), con clave: app/hogar_api.py
GET /api/salud            → estado de cada fuente (para depurar)
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

import asyncio

from . import ahora, aire, avisos, bosch, unifi, calefaccion, calendarios, cargador, cocina, config, copias, cuentas, datadis, gas, hogar, hogar_api, iptv, mantenimiento, notas, podcasts, tv, demo, energy, fotos, house, menu, prevision, reminders, shelly, sources, tickets, wifi
from .cache import Cached

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx apunta cada dirección que pide, con su token o clave dentro (Shelly, IPTV): fuera del registro
logging.getLogger("httpx").setLevel(logging.WARNING)
WEB = Path(__file__).resolve().parent.parent / "web"

DEMO = os.environ.get("PANEL_DEMO", "").lower() in {"1", "true", "si", "sí"}

state: dict = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    client = httpx.AsyncClient(follow_redirects=True)
    ha = sources.HomeAssistant(client)
    state["ha"] = ha
    if DEMO:
        logging.getLogger("panel").info("Modo demostración: datos ficticios")
    src = demo if DEMO else None
    state["weather"] = Cached("tiempo", 30 * 60, src.weather if src else lambda: sources.weather(client))
    state["prices"] = Cached("luz", 30 * 60, src.prices if src else lambda: sources.prices(client))
    state["calendar"] = Cached("calendario", 5 * 60, src.calendar_events if src else lambda: sources.calendar_events(ha))
    state["extra"] = demo if DEMO else calendarios.Extra(client)
    state["reminders"] = reminders.Store()
    state["menu"] = menu.Store()
    state["marks"] = reminders.Marks()
    state["backups"] = copias.Store()
    state["notes"] = notas.Store()
    state["photos"] = fotos.Album(demo=demo.photos() if DEMO else None)
    state["maintenance"] = mantenimiento.Store()
    state["tv"] = tv.TV(client)
    state["iptv"] = iptv.IPTV(client, state["tv"])
    state["podcasts"] = podcasts.Overcast()
    if DEMO and not state["reminders"].lists:
        state["reminders"].lists = demo.reminders()
    state["car"] = Cached("coche", 2 * 60, src.car if src else lambda: sources.car(ha))
    state["commute"] = {}
    async def _consumption():
        prices = (await state["prices"].get())["data"] or []
        return await (demo.consumption(prices) if DEMO else sources.consumption(ha, prices))
    state["consumption"] = Cached("consumo", 30, _consumption)
    # Sensores de temperatura exterior para «¿gas o aire?» (estados crudos; los combina app/calefaccion.py)
    async def _outdoor():
        ids = [s["entidad"] for s in calefaccion.cfg().get("sensores_exterior") or [] if isinstance(s, dict) and s.get("entidad")]
        if DEMO:
            return demo.outdoor_states(ids)
        return list((await ha.states(ids)).items()) if ids else []
    state["outdoor"] = Cached("exterior", 5 * 60, _outdoor)
    state["house"] = Cached("casa", 20, (lambda: demo.house()) if DEMO else (lambda: sources.house(ha)))
    # «Sonando ahora»: solo el Echo, cada pocos segundos (también con la tablet bloqueada)
    state["music"] = Cached("musica", 5, (lambda: demo.music_state()) if DEMO else (lambda: sources.music_state(ha)))
    state["cover"] = None  # (clave, bytes, tipo) de la última carátula bajada
    state["house_history"] = Cached("casa-historial", 5 * 60,
                                    (lambda: demo.house_history()) if DEMO else (lambda: sources.house_history(ha)))
    # Consumo real del aire (circuito de climatización): cada 10 minutos
    state["air_store"] = aire.Store()
    async def _air():
        if DEMO:
            return demo.air_real()
        return await sources.air_real(ha, client, state["air_store"], (await state["prices"].get())["data"] or [],
                                      (await state["weather"].get())["data"])
    state["air"] = Cached("aire", 10 * 60, _air)
    # Precio de cada hora a la «Tarifa en vivo» de Shelly Cloud (solo con SHELLY_TARIFA_URL y fuera de la demo)
    async def _prices():
        return (await state["prices"].get())["data"] or []
    state["shelly"] = shelly.Sender(client, _prices)
    task = asyncio.create_task(state["shelly"].run()) if shelly.url() and not DEMO else None
    # Previsión del precio de los próximos días: en segundo plano, porque el primer día baja tres meses de precios
    state["outlook"] = prevision.Outlook(client)
    if DEMO:
        demo.outlook(state["outlook"], await demo.prices())
    outlook_task = asyncio.create_task(state["outlook"].run()) if not DEMO else None
    # Cuentas atrás: un año de calendario, en segundo plano para que una consulta larga no retrase lo demás
    state["countdowns"] = cuentas.Countdowns(ha)
    if DEMO:
        demo.countdowns(state["countdowns"])
        demo.maintenance(state["maintenance"])
    else:
        try:
            state["maintenance"].seed(_today())
        except OSError as e:  # sin poder escribir en /data, el panel arranca igual
            logging.getLogger("panel").warning("No se ha podido guardar la lista de mantenimiento: %s", e)
    countdown_task = asyncio.create_task(state["countdowns"].run()) if state["countdowns"].configured() and not DEMO else None
    # Temporizadores y fogón olvidado: cada 30 s, también con la tablet bloqueada (en la demo, sin Home Assistant)
    state["kitchen"] = cocina.Kitchen(None if DEMO else ha)
    kitchen_task = asyncio.create_task(state["kitchen"].run())
    # Cargador del coche: lo pausa y lo reanuda según el tramo del coche de «Mejores horas» (cada 30 s), directo al
    # Trydan y, si no contesta, por Home Assistant
    async def _car_data():
        return (await state["car"].get())["data"]

    async def _car_rec():
        luz = _energy_view(await state["prices"].get(), (await state["car"].get())["data"])
        return next((r for r in (luz["data"] or {}).get("recommendations", []) if r["id"] == "coche"), None)
    state["charger"] = cargador.Charger(None if DEMO else ha, _car_rec, client=None if DEMO else client,
                                        car=_car_data)
    if DEMO:
        state["charger"].plugged, state["charger"].paused = True, True
    charger_task = asyncio.create_task(state["charger"].run())
    # Lo que mide el contador (Datadis): una vez al día, solo con DATADIS_USUARIO y DATADIS_CLAVE
    state["datadis"] = datadis.Datadis(None if DEMO else client)
    datadis_task = asyncio.create_task(state["datadis"].run()) if state["datadis"].configured() and not DEMO else None
    # El gasto de gas en directo: horas de caldera de Netatmo cada 10 min, solo con NETATMO_* en Portainer
    state["gas"] = gas.Gas(None if DEMO else client)
    gas_task = asyncio.create_task(state["gas"].run()) if state["gas"].configured() and not DEMO else None
    # Tickets del súper: los PDF que manda Mercadona al correo, cada media hora, solo con TICKETS_IMAP_* en Portainer
    state["tickets"] = tickets.Tickets()
    if DEMO:
        demo.tickets(state["tickets"])
    retry_task = asyncio.create_task(asyncio.to_thread(state["tickets"].store.retry)) if not DEMO else None
    tickets_task = asyncio.create_task(state["tickets"].run()) if state["tickets"].configured() and not DEMO else None
    # «Ahora importa»: la potencia de los aparatos de ahora.ciclos cada 30 s, para avisar al terminar un ciclo
    state["cycles"] = ahora.Cycles(None if DEMO else ha)
    if DEMO:
        demo.finished_cycle(state["cycles"])
    cycles_task = asyncio.create_task(state["cycles"].run()) if ahora.cycle_devices() and not DEMO else None
    # Electrodomésticos Bosch (Home Connect): se descubren solos y se leen cada 30 s; el horno, también para el fogón
    state["unifi"] = unifi.UniFi(demo=DEMO)
    state["bosch"] = bosch.Bosch(None if DEMO else ha, announce=state["kitchen"].announce)
    if not DEMO:  # en la demo el horno «encendido» acabaría haciendo sonar el aviso de horno olvidado
        state["kitchen"].oven = state["bosch"].oven
    if DEMO:
        await demo.bosch(state["bosch"])
    bosch_task = asyncio.create_task(state["bosch"].run()) if bosch.cfg()["activo"] and not DEMO else None
    # Una comprobación de Atresplayer al arrancar, para que salga en el registro sin esperar a abrir la TV
    atres_task = asyncio.create_task(state["tv"].atres_check()) if not DEMO else None
    # Casa completa (/casa): todo Home Assistant por su websocket. Solo si hay alguna clave CASA_CLAVE_…
    if DEMO:
        app.state.hogar = hogar.Hogar(None, door=hogar.Door(lambda: {u["id"]: demo.HOGAR_KEY for u in config.public_users()}))
        demo.hogar_load(app.state.hogar)
    else:
        app.state.hogar = hogar.Hogar(ha)
    # El gas de la casa completa: los segundos de caldera por día, o None si Netatmo no está configurado
    app.state.receipts = lambda: state["tickets"].store
    # Para «Os puede faltar» de la casa completa: la lista de la Compra y dónde se apunta lo que se le pasa
    app.state.shopping_list = lambda: next((l["items"] for l in _lists() if l["nombre"] == menu.shopping_list_name()), [])
    app.state.to_shopping = state["menu"]
    app.state.gas_days = demo.gas_days if DEMO else (lambda: state["gas"].store.days if state["gas"].configured() else None)
    hogar_task = asyncio.create_task(app.state.hogar.run()) if app.state.hogar.door.configured() and not DEMO else None
    if hogar_task:
        logging.getLogger("hogar").info("Casa completa: entran %s", ", ".join(hogar_api.users_ready()))
    yield
    if hogar_task:
        hogar_task.cancel()
    if atres_task:
        atres_task.cancel()
    if bosch_task:
        bosch_task.cancel()
    if cycles_task:
        cycles_task.cancel()
    if datadis_task:
        datadis_task.cancel()
    if tickets_task:
        tickets_task.cancel()
    if gas_task:
        gas_task.cancel()
    if countdown_task:
        countdown_task.cancel()
    charger_task.cancel()
    kitchen_task.cancel()
    if outlook_task:
        outlook_task.cancel()
    if task:
        task.cancel()
    await client.aclose()


app = FastAPI(title="Panel de cocina", lifespan=lifespan, docs_url=None, redoc_url=None)


async def _heating() -> dict:
    """¿Gas o aire? Con el precio de la luz y la previsión del tiempo que ya tiene el panel."""
    prices, weather = await state["prices"].get(), await state["weather"].get()
    now = datetime.now(config.zone())
    internet = ((weather["data"] or {}).get("current") or {}).get("temperature_2m")
    sensors = (await state["outdoor"].get())["data"] or []
    outdoor = calefaccion.combine_outdoor(internet, calefaccion.sensor_readings(dict(sensors), now))
    data = calefaccion.forecast(prices["data"] or [], weather["data"], now, outdoor)
    if data:
        data["real"] = (await state["air"].get())["data"]
    return {"data": data, "stale": prices["stale"] or weather["stale"], "error": None}


def _energy_view(cached: dict, car: dict | None = None) -> dict:
    prices = cached["data"] or []
    now = datetime.now(config.zone()).replace(tzinfo=None)
    recs = config.load()["energia"]["recomendaciones"]
    c = config.load().get("coche") or {}
    need = energy.car_need(car, float(c.get("bateria_kwh", 75)), float(c.get("eficiencia_carga", 0.9)))
    return {**cached, "data": energy.summary(prices, now, recs, holidays=calendarios.national_holidays(),
                                             tax_factor=calefaccion.electricity_with_taxes(1.0), car=need) if prices else None}


def _outlook_view(luz: dict | None) -> dict | None:
    """Los próximos días de luz y, si el consejo es esperar, los euros que se ahorra el coche con lo que le falta."""
    data = state["outlook"].view(datetime.now(config.zone()).replace(tzinfo=None))
    if not data:
        return None
    car = next((r for r in (luz or {}).get("recommendations", []) if r["id"] == "coche"), {})
    need = (car.get("carga") or {}).get("falta_kwh")
    advice = data["consejo"]
    eur = calefaccion.electricity_with_taxes(advice["ahorro"]) * need if need and advice["esperar"] else None
    return {**data, "consejo": {**advice, "ahorro_coche": round(eur, 2) if eur else None}}


@app.get("/api/usuarios")
async def users():
    people = [{**u, "foto": fotos.avatar_url(u["id"])} for u in config.public_users()]
    return {"usuarios": people, **config.screen()}


# Una foto no cambia nunca con la misma dirección: la tablet puede guardársela
PHOTO = {"Cache-Control": "private, max-age=604800", "X-Content-Type-Options": "nosniff"}


@app.get("/api/fotos")
async def photos():
    return await state["photos"].view()


@app.get("/api/fotos/avatar/{user_id}")
def avatar(user_id: str):
    data = fotos.avatar(user_id)
    if data is None:
        raise HTTPException(404, "Sin foto")
    return Response(data, media_type="image/jpeg", headers=PHOTO)


@app.get("/api/fotos/{key}")
async def photo(key: str):
    try:
        data, kind = await state["photos"].photo(key)
    except KeyError:
        raise HTTPException(404, "Esa foto no está en el álbum")
    except httpx.HTTPError:
        raise HTTPException(502, "Immich no da la foto")
    return Response(data, media_type=kind, headers=PHOTO)


def _lists() -> list[dict]:
    """Las listas de Recordatorios, con lo pasado a la compra desde el panel que aún no ha vuelto del iPhone y lo
    marcado como comprado en la tablet que el Atajo aún no ha completado."""
    lists = state["menu"].merge_into(state["reminders"].view(config.reminder_lists()))
    return state["marks"].apply(lists, menu.shopping_list_name())


def _check_token(given: str | None) -> None:
    expected = config.panel_token()
    if not expected:
        raise HTTPException(503, "Falta PANEL_TOKEN en .env")
    if not given or not hmac.compare_digest(given, expected):
        raise HTTPException(401, "Token incorrecto")


@app.get("/api/hogar")
async def home():
    now = datetime.now(config.zone())
    luz, car, weather = _energy_view(await state["prices"].get(), (await state["car"].get())["data"]), \
        await state["car"].get(), await state["weather"].get()
    return {
        "ahora": now.isoformat(timespec="seconds"),
        "tiempo": weather,
        "luz": luz,
        "luz_dias": _outlook_view(luz["data"]),
        "calefaccion": await _heating(),
        "calendario": await state["calendar"].get(),
        "calendarios_extra": {"data": (await state["extra"].get())["data"], "stale": False, "error": None},
        "recordatorios": {"data": _lists(), "stale": False, "error": None},
        "coche": car,
        "cargador": state["charger"].view(),
        "avisos": await _alerts(),
        "cuentas_atras": state["countdowns"].view(),
        "trayecto_hoy": config.shows_commute(now.hour * 60 + now.minute, calendarios.is_workday(now.date())),
        "importa": ahora.build(now, luz=luz["data"], car=car["data"], weather=weather["data"], cycles=state["cycles"], bosch=state["bosch"],
                               maintenance=mantenimiento.chips(state["maintenance"], now.date())),
    }


@app.post("/api/ahora/visto")
async def now_seen(body: dict):
    """«Ya lo he visto»: quita un chip de «Ahora importa» que se puede quitar (los de «… ha terminado»)."""
    chip = str(body.get("id") or "")
    if not (state["cycles"].dismiss(chip) or state["bosch"].dismiss(chip)):
        raise HTTPException(404, "Ese aviso ya no está")
    return {"ok": True}


@app.get("/api/wifi")
async def guest_wifi():
    """La wifi de invitados: nombre, clave y el QR en SVG para escanearlo con la cámara."""
    data = wifi.view(DEMO)
    if not data:
        raise HTTPException(404, "Sin wifi de invitados: falta wifi_invitados.ssid en config.yaml o WIFI_INVITADOS_CLAVE")
    return {**data, "unifi": state["unifi"].status()["configurado"]}


@app.get("/api/wifi/invitados")
async def guests_waiting():
    """Los móviles que esperan en el portal de la red de invitados (con la consola UniFi configurada)."""
    u = state["unifi"]
    if not u.status()["configurado"]:
        return {"configurado": False, "esperando": [], "error": None}
    return {"configurado": True, "esperando": await u.waiting(), "error": u.error}


@app.post("/api/wifi/invitados/{guest_id}/autorizar")
async def guest_authorize(guest_id: str):
    """«Dejar entrar»: autoriza en el portal de UniFi a un invitado que está esperando."""
    u = state["unifi"]
    if not u.status()["configurado"]:
        raise HTTPException(404, "Sin consola UniFi: falta wifi_invitados.unifi.url o UNIFI_API_KEY")
    try:
        await u.authorize(guest_id)
    except KeyError:
        raise HTTPException(404, "Ese invitado ya no está esperando")
    except (httpx.HTTPError, RuntimeError) as e:
        raise HTTPException(502, f"UniFi: {unifi._describe(e)}")
    return {"configurado": True, "esperando": await u.waiting(force=True), "error": u.error}


async def _alerts() -> list[dict]:
    return avisos.build(datetime.now(config.zone()),
                        sources={k: await state[k].get() for k in avisos.NOMBRES},
                        extra=(await state["extra"].get())["fuentes"],
                        lists=state["reminders"].view(config.reminder_lists()),
                        shelly=state["shelly"].status, backups=state["backups"].status(),
                        iptv=state["iptv"].status(), kitchen=state["kitchen"].health(),
                        podcasts=state["podcasts"].status(), charger=state["charger"].health(),
                        meter=state["datadis"].health(), gas=state["gas"].health(), bosch=state["bosch"], guests=state["unifi"].status(),
                        receipts=state["tickets"].status(), photos=state["photos"].status(),
                        car=(await state["car"].get())["data"])


@app.get("/api/usuario/{user_id}")
async def user(user_id: str):
    if config.user(user_id) is None:
        raise HTTPException(404, "Usuario desconocido")
    cache = state["commute"].setdefault(
        user_id, Cached(f"trayecto-{user_id}", 5 * 60,
                        (lambda: demo.commute(user_id)) if DEMO else (lambda: sources.commute(state["ha"], user_id))))
    return {"usuario": next(u for u in config.public_users() if u["id"] == user_id), "trayecto": await cache.get()}


@app.get("/api/casa")
async def home_house():
    return await state["house"].get()


@app.get("/api/musica")
async def music_now():
    """«Sonando ahora» (Hoy y el bloqueo): lo que suena en el Echo de la cocina."""
    c = await state["music"].get()
    return {**c, "data": demo.music() if DEMO else house.music_view(c["data"])}


@app.get("/api/musica/caratula")
async def music_picture():
    """La carátula de lo que suena ahora; ?v=<clave> solo sirve para que la tablet no use una copia vieja."""
    st = (await state["music"].get())["data"]
    view = None if DEMO else house.music_view(st)
    key = (view or {}).get("caratula")
    if not key:
        raise HTTPException(404, "No hay carátula")
    if not state["cover"] or state["cover"][0] != key:
        try:
            got = await sources.music_cover(state["ha"], st)
        except (httpx.HTTPError, RuntimeError) as e:
            raise HTTPException(502, f"Carátula: {e}")
        if not got:
            raise HTTPException(404, "No hay carátula")
        state["cover"] = (key, *got)
    return Response(state["cover"][1], media_type=state["cover"][2], headers={"Cache-Control": "max-age=86400"})


@app.get("/api/casa/historial")
async def home_house_history():
    return await state["house_history"].get()


@app.get("/api/consumo")
async def home_consumption():
    return await state["consumption"].get()


@app.get("/api/gas")
async def gas_spend():
    """Lo que se va gastando de gas: horas de caldera (Netatmo) × kWh por hora + agua caliente, en kWh y €."""
    return {"data": demo.gas_spend() if DEMO else state["gas"].view()}


@app.get("/api/contador")
async def meter():
    """Lo que mide el contador según Datadis: consumo por día y periodo, € y potencias máximas."""
    return {"data": demo.meter() if DEMO else state["datadis"].view()}


@app.post("/api/casa/{action}")
async def house_command(action: str, request: Request):
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "El cuerpo no es JSON")
    entity = body.get("entidad") if isinstance(body, dict) else None
    try:
        if DEMO:
            demo.house_command(action, body)
        else:
            if house.wants_discovery() and not house.valves():  # recién arrancado: aún no se han descubierto
                house.discover(await state["ha"].all_states())
            states = await state["ha"].states([entity]) if entity in house.climate_entities() | house.switch_entities() else {}
            domain, service, data = house.command(action, body, states)
            await state["ha"].call(domain, service, data)
            await asyncio.sleep(1.5)  # que Home Assistant recoja el cambio antes de volver a leer
    except ValueError as e:
        raise HTTPException(400, str(e))
    state["house"].invalidate()
    if action == "musica":
        state["music"].invalidate()
    return await state["house"].get()


@app.post("/api/cargador")
async def charger_mode(body: dict):
    """{"modo": "automatico" | "cargar_ya" | "manual"}"""
    try:
        await state["charger"].set_mode(str(body.get("modo")))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except (httpx.HTTPError, RuntimeError) as e:
        raise HTTPException(502, f"Cargador: {e}")
    return state["charger"].view()


@app.get("/api/salud")
async def health():
    out = {}
    for key in ("weather", "prices", "calendar", "car", "house", "consumption"):
        c = await state[key].get()
        out[key] = {"ok": not c["stale"] and c["data"] is not None, "error": c["error"], "updated": c["updated"]}
    out["recordatorios"] = {l["nombre"]: {"elementos": len(l["items"]), "updated": l["updated"]}
                            for l in state["reminders"].view(config.reminder_lists())}
    out["cuentas_atras"] = state["countdowns"].status()
    out["fotos"] = state["photos"].status()
    out["menu_a_la_compra"] = state["menu"].status()
    out["compra_marcados"] = state["marks"].status()
    out["calendarios_extra"] = (await state["extra"].get())["fuentes"]
    gas_warning = calefaccion.stale_gas_price(datetime.now(config.zone()).date())
    out["precio_gas"] = {"ok": gas_warning is None, "error": gas_warning}
    out["shelly_tarifa"] = state["shelly"].status
    out["casa_completa"] = app.state.hogar.health()
    out["copias"] = state["backups"].status()
    out["tv_mi_lista"] = state["iptv"].status()
    await state["tv"].atres_check()
    out["tv_atresplayer"] = state["tv"].atres_status()
    out["cocina"] = state["kitchen"].health()
    out["cargador"] = state["charger"].health()
    out["datadis"] = state["datadis"].health()
    out["gas_netatmo"] = state["gas"].health()
    out["tickets"] = state["tickets"].status()
    car = (await state["car"].get())["data"] or {}
    out["coche_datos"] = {k: car.get(k) for k in ("bateria", "limite_carga", "enchufado", "en_casa", "ubicacion", "no_existen")}
    out["podcasts"] = state["podcasts"].status()
    out["ahora_ciclos"] = {"aparatos": [d["entidad"] for d in ahora.cycle_devices()], "error": state["cycles"].error,
                           "en_marcha": list(state["cycles"].track)}
    out["bosch"] = state["bosch"].status()
    out["unifi"] = state["unifi"].status()
    out["avisos"] = await _alerts()
    return out


@app.post("/api/recordatorios")
async def push_reminders(request: Request, x_panel_token: str | None = Header(default=None)):
    _check_token(x_panel_token)
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "El cuerpo no es JSON")
    try:
        updated = state["reminders"].update(payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if menu.shopping_list_name() in updated:
        [shop] = state["reminders"].view([menu.shopping_list_name()])
        titles = [i["titulo"] for i in shop["items"]]
        state["menu"].shopping_list_arrived(titles)
        state["marks"].list_arrived(titles)
    unknown = [n for n in updated if n not in config.reminder_lists()]
    return {"ok": True, "actualizadas": updated,
            "aviso": f"Listas que el panel no enseña (añádelas en config.yaml): {', '.join(unknown)}" if unknown else None}


@app.get("/api/tv")
async def tv_channels():
    """Los canales de la pestaña TV, con su emisión (a través del intermediario), su reproductor incrustado o su web."""
    await state["tv"].refresh()
    await state["tv"].atres_check()
    return {"canales": state["tv"].channels(), "error": state["tv"].list_error, "mi_lista": state["iptv"].configured,
            "podcasts": state["podcasts"].configured}


def _podcasts():
    if not state["podcasts"].configured:
        raise HTTPException(404, "Sin podcasts: faltan OVERCAST_EMAIL y OVERCAST_CLAVE")
    return state["podcasts"]


@app.get("/api/podcasts")
async def podcasts_library():
    return await _podcasts().library()


@app.get("/api/podcasts/podcast")
async def podcasts_feed(ruta: str):
    try:
        return {"ruta": ruta, "capitulos": await _podcasts().feed(ruta)}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except (httpx.HTTPError, podcasts.NotLoggedIn) as e:
        state["podcasts"]._fail(e)
        raise HTTPException(502, state["podcasts"].error)


@app.get("/api/podcasts/episodio/{episode_id}")
async def podcasts_episode(episode_id: str):
    try:
        return await _podcasts().episode(episode_id)
    except ValueError as e:
        state["podcasts"]._fail(e)
        raise HTTPException(400 if "desconocido" in str(e) else 502, str(e))
    except (httpx.HTTPError, podcasts.NotLoggedIn) as e:
        state["podcasts"]._fail(e)
        raise HTTPException(502, state["podcasts"].error)


@app.post("/api/podcasts/fijar")
async def podcasts_pin(body: dict):
    try:
        return {"fijados": _podcasts().pin(str(body.get("ruta") or ""), bool(body.get("fijado", True)))}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/podcasts/progreso")
async def podcasts_progress(body: dict):
    try:
        v = await _podcasts().progress(str(body.get("id")), float(body.get("segundos") or 0), bool(body.get("terminado")))
    except KeyError:
        raise HTTPException(404, "Ese capítulo no se ha abierto en el panel")
    except (TypeError, ValueError):
        raise HTTPException(400, "Se esperaba {id, segundos, terminado}")
    except (httpx.HTTPError, podcasts.NotLoggedIn) as e:
        state["podcasts"]._fail(e)
        raise HTTPException(502, state["podcasts"].error)
    return {"ok": True, "version": v}


@app.get("/api/tv/iptv")
async def tv_my_list():
    """«Mi lista»: grupos y canales en directo de la lista IPTV privada (sin sus direcciones)."""
    if not state["iptv"].configured:
        raise HTTPException(404, "Sin lista IPTV: faltan IPTV_SERVIDOR, IPTV_USUARIO e IPTV_CLAVE")
    await state["iptv"].refresh()
    return state["iptv"].listing()


@app.get("/api/tv/iptv/{stream_id}")
async def tv_my_list_stream(stream_id: int):
    """La emisión de un canal de «Mi lista», a través del intermediario."""
    url = state["iptv"].stream_url(stream_id)
    if not url:
        raise HTTPException(404, "Canal desconocido")
    if not state["tv"].public(url):  # el servidor de la lista tampoco puede estar en la red de casa
        raise HTTPException(403, "Dirección no permitida")
    return await _tv_send(url)


@app.get("/api/tv/hls")
async def tv_proxy(u: str | None = None, s: str | None = None, k: str | None = None):
    """Intermediario de vídeo: solo direcciones que ha dado el propio panel (firmadas o cifradas, ver app/tv.py)."""
    if k:
        url = state["tv"].unhide(k)
        if not url:
            raise HTTPException(403, "Dirección no válida")
        if not state["tv"].public(url):
            raise HTTPException(403, "Dirección no permitida")
    elif u:
        url = u
        if not state["tv"].permitted(url, s):
            raise HTTPException(403, "Dirección no permitida")
    else:
        raise HTTPException(400, "Falta la dirección")
    return await _tv_send(url)


async def _tv_send(u: str):
    log = logging.getLogger("panel.tv")
    where = state["tv"].redact(u)[:200]  # sin la clave de la lista IPTV
    try:
        body, ctype = await state["tv"].fetch(u)
    except PermissionError as e:
        log.warning("TV: %s → %s", where, e)
        raise HTTPException(403, str(e))
    except httpx.HTTPStatusError as e:
        final = state["tv"].redact(str(e.request.url))[:200]
        log.warning("TV: %s → la cadena responde %s (%s)", where, e.response.status_code, final)
        raise HTTPException(502, f"La cadena responde {e.response.status_code}")
    except httpx.HTTPError as e:
        log.warning("TV: %s → la cadena no responde: %s %s", where, e.__class__.__name__, state["tv"].redact(str(e))[:200])
        raise HTTPException(502, f"La cadena no responde: {e.__class__.__name__}")
    headers = {"Cache-Control": "no-store"}
    if isinstance(body, str):
        return Response(body, media_type=ctype, headers=headers)

    async def chunks():
        try:
            async for part in body.aiter_bytes():
                yield part
        finally:
            await body.aclose()
    return StreamingResponse(chunks(), media_type=ctype, headers=headers)


@app.get("/api/cocina")
async def kitchen_view():
    return state["kitchen"].view()


@app.post("/api/cocina/temporizadores")
async def kitchen_add_timer(body: dict):
    try:
        state["kitchen"].add_timer(float(body.get("minutos")), body.get("nombre"))
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e) or "Se esperaba {minutos, nombre}")
    return state["kitchen"].view()


@app.post("/api/cocina/temporizadores/{timer_id}/sumar")
async def kitchen_add_time(timer_id: str, body: dict):
    try:
        state["kitchen"].add_time(timer_id, float(body.get("minutos", 1)))
    except KeyError:
        raise HTTPException(404, "No existe ese temporizador")
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e))
    return state["kitchen"].view()


@app.delete("/api/cocina/temporizadores/{timer_id}")
async def kitchen_remove_timer(timer_id: str):
    try:
        state["kitchen"].remove_timer(timer_id)
    except (KeyError, ValueError):
        raise HTTPException(404, "No existe ese temporizador")
    return state["kitchen"].view()


@app.post("/api/cocina/fogon/visto")
async def kitchen_seen():
    state["kitchen"].mark_seen()
    return state["kitchen"].view()


@app.get("/api/notas")
async def notes_view():
    return state["notes"].view()


@app.post("/api/notas")
async def notes_add(request: Request):
    try:
        body = await request.json()
        state["notes"].add(body.get("texto"), body.get("autor"), body.get("color"))
    except (ValueError, AttributeError) as e:
        raise HTTPException(400, str(e) or "Se esperaba {texto, autor, color}")
    return state["notes"].view()


@app.post("/api/notas/vistas")
async def notes_seen(request: Request):
    """Quien ha entrado ha visto el tablón, hasta la nota más nueva que tenía en pantalla (`hasta`)."""
    try:
        body = await request.json()
        state["notes"].mark_seen(body.get("usuario"), body.get("hasta"))
    except (ValueError, TypeError, AttributeError) as e:
        raise HTTPException(400, str(e) or "Se esperaba {usuario, hasta}")
    return state["notes"].view()


@app.delete("/api/notas/{note_id}")
async def notes_remove(note_id: str):
    try:
        state["notes"].remove(note_id)
    except KeyError:
        raise HTTPException(404, "No existe esa nota")
    return state["notes"].view()


def _today() -> date:
    return datetime.now(config.zone()).date()


async def _body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(400, "El cuerpo no es JSON")
    if not isinstance(body, dict):
        raise HTTPException(400, "Se esperaba un objeto")
    return body


@app.get("/api/tickets")
async def receipts_view():
    return state["tickets"].view(_today())


@app.post("/api/tickets")
async def receipts_add(request: Request, super: str | None = None, x_panel_token: str | None = Header(default=None)):
    """Un ticket suelto: el cuerpo es el PDF. ?super=dia si el texto no dice de qué súper es."""
    _check_token(x_panel_token)
    if super is not None and super not in tickets.SUPERS:
        raise HTTPException(400, f"«super» es uno de: {', '.join(tickets.SUPERS)}")
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > tickets.MAX_PDF:
            raise HTTPException(413, "El PDF pesa demasiado")
    try:
        ticket, new = await asyncio.to_thread(state["tickets"].store.add, bytes(data), None, super)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "nuevo": new, "ticket": ticket}


# Un ticket no cambia nunca (su id sale del contenido): la tablet puede guardarse la imagen
RECEIPT = {"Cache-Control": "private, max-age=604800"}


def _receipt(ticket_id: str) -> bytes:
    try:
        return state["tickets"].store.pdf(ticket_id)
    except KeyError:
        raise HTTPException(404, "No existe ese ticket")


@app.get("/api/tickets/{ticket_id}/pdf")
def receipt_pdf(ticket_id: str):
    return Response(_receipt(ticket_id), media_type="application/pdf",
                    headers={**RECEIPT, "Content-Disposition": f'inline; filename="ticket-{ticket_id}.pdf"'})


@app.get("/api/tickets/{ticket_id}/pagina/{number}")
def receipt_page(ticket_id: str, number: int):
    """La página como imagen (Android no enseña PDF dentro de la web); X-Paginas dice cuántas hay."""
    try:
        png, pages = tickets.pdf_page(_receipt(ticket_id), number)
    except IndexError:
        raise HTTPException(404, "No hay más páginas")
    return Response(png, media_type="image/png", headers={**RECEIPT, "X-Paginas": str(pages)})


@app.get("/api/mantenimiento")
async def maintenance_view():
    return state["maintenance"].view()


@app.post("/api/mantenimiento")
async def maintenance_add(request: Request):
    b = await _body(request)
    try:
        state["maintenance"].add(b.get("nombre"), b.get("cada"), b.get("unidad"), b.get("proxima"), _today())
    except ValueError as e:
        raise HTTPException(400, str(e))
    return state["maintenance"].view()


@app.put("/api/mantenimiento/{item_id}")
async def maintenance_edit(item_id: str, request: Request):
    b = await _body(request)
    try:
        state["maintenance"].edit(item_id, b.get("nombre"), b.get("cada"), b.get("unidad"), b.get("proxima"), _today())
    except KeyError:
        raise HTTPException(404, "Ya no está en la lista")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return state["maintenance"].view()


@app.delete("/api/mantenimiento/{item_id}")
async def maintenance_remove(item_id: str):
    try:
        state["maintenance"].remove(item_id)
    except KeyError:
        raise HTTPException(404, "Ya no está en la lista")
    return state["maintenance"].view()


@app.post("/api/mantenimiento/{item_id}/{action}")
async def maintenance_action(item_id: str, action: str, request: Request):
    """«hecho» {usuario}: hecho hoy; «deshacer»: quita la última vez; «posponer»: una semana más."""
    store = state["maintenance"]
    try:
        if action == "hecho":
            store.done(item_id, (await _body(request)).get("usuario"), _today())
        elif action == "deshacer":
            store.undo(item_id)
        elif action == "posponer":
            store.postpone(item_id, _today())
        else:
            raise HTTPException(404, "Orden desconocida")
    except KeyError:
        raise HTTPException(404, "Ya no está en la lista")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return store.view()


@app.post("/api/copias/ok")
async def backup_done(x_panel_token: str | None = Header(default=None)):
    """El stack «copias» avisa de que la copia de seguridad de esta noche ha terminado bien."""
    _check_token(x_panel_token)
    state["backups"].ok()
    return {"ok": True}


@app.post("/api/recordatorios/recoger")
async def collect_pending(x_panel_token: str | None = Header(default=None)):
    """Para el Atajo: lo que hay que añadir a Recordatorios («items») y lo que hay que completar («completar»)
    antes de enviar la lista."""
    _check_token(x_panel_token)
    items, done = state["menu"].collect(), state["marks"].collect()
    return {"lista": menu.shopping_list_name(), "items": items, "texto": "\n".join(items),
            "completar": done, "texto_completar": "\n".join(done)}


@app.post("/api/recordatorios/marcar")
async def mark_bought(body: dict):
    """{"titulo": "Leche"}: marca como comprado (o desmarca) algo de la lista de la compra. Se queda tachado hasta
    que el Atajo lo completa en Recordatorios. Lo pasado desde el menú que el Atajo aún no ha recogido se quita sin más."""
    title = str(body.get("titulo") or "").strip()
    name = menu.shopping_list_name()
    [shop] = [l for l in _lists() if l["nombre"] == name] or [{"items": []}]
    item = next((i for i in shop["items"] if menu.norm(i["titulo"]) == menu.norm(title)), None)
    if item is None:
        raise HTTPException(404, "Eso no está en la lista de la compra")
    dropped = state["menu"].drop(item["titulo"]) if item.get("panel") else None
    # Si el Atajo ya lo había recogido, puede estar en Recordatorios: también hay que completarlo allí
    if dropped is None or dropped["entregado"]:
        state["marks"].toggle(item["titulo"])
    return {"ok": True, "recordatorios": {"data": _lists(), "stale": False, "error": None}}


def _week(semana) -> date:
    try:
        offset = max(0, min(1, int(semana)))
    except (TypeError, ValueError):
        raise HTTPException(400, "«semana» es 0 (esta) o 1 (la siguiente)")
    return menu.monday(datetime.now(config.zone()).date()) + timedelta(weeks=offset)


def _menu_view(week) -> dict:
    name = menu.shopping_list_name()
    titles = [i["titulo"] for l in _lists() if l["nombre"] == name for i in l["items"] if not i.get("marcado")]
    return menu.week_view(week, state["menu"], titles)


@app.get("/api/menu")
async def weekly_menu(semana: int = 0):
    return _menu_view(_week(semana))


@app.post("/api/menu/compra")
async def menu_to_shopping(request: Request):
    try:
        body = await request.json()
        week, clave = _week(body.get("semana", 0)), str(body["clave"])
    except (ValueError, KeyError, AttributeError):
        raise HTTPException(400, "Se esperaba {semana, clave}")
    item = next((i for s in menu.shopping(state["menu"].plan(week)) for i in s["items"] if i["clave"] == clave), None)
    if item is None:
        raise HTTPException(404, "Ese ingrediente no está en el menú de esa semana")
    # Si estaba tachado y vuelve a hacer falta, se destacha; si aún sigue en Recordatorios, no hay que añadirlo otra vez
    moved = clave in state["menu"].moved(week.isoformat())
    if moved or not state["marks"].forget(item["nombre"]):
        state["menu"].toggle(week.isoformat(), item)
    return _menu_view(week)


@app.post("/api/menu/cambiar")
async def menu_swap(request: Request):
    """Cambia la comida o la cena de un día (de esta semana o la siguiente) por otro plato del mismo tipo."""
    try:
        body = await request.json()
        fecha, meal = date.fromisoformat(str(body["fecha"])), str(body["momento"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(400, "Se esperaba {fecha, momento}")
    today = datetime.now(config.zone()).date()
    if meal not in menu.TOMAS or not 0 <= (menu.monday(fecha) - menu.monday(today)).days <= 7:
        raise HTTPException(400, "Solo la comida o la cena de esta semana o la siguiente")
    if not state["menu"].swap(fecha, meal):
        raise HTTPException(409, "No hay otro plato de ese tipo esta semana")
    return _menu_view(menu.monday(fecha))


app.include_router(hogar_api.router)


# El navegador pregunta siempre si hay versión nueva: tras desplegar no mezcla el estilo de antes con el código de ahora
FRESH = {"Cache-Control": "no-cache"}


class Web(StaticFiles):
    def file_response(self, full_path, *args, **kwargs):
        res = super().file_response(full_path, *args, **kwargs)
        if Path(full_path).suffix in (".html", ".js", ".css") or Path(full_path).name.startswith("casa"):
            res.headers.update(FRESH)
        return res


def _page(name: str) -> HTMLResponse:
    """La página con la versión de cada .js y .css en su dirección: un navegador con una copia vieja (Safari las
    conserva aunque el servidor cambie) no puede mezclarla con el HTML nuevo."""
    def versioned(m: re.Match) -> str:
        file = WEB / m.group(2).lstrip("/")
        return f'{m.group(1)}{m.group(2)}?v={hashlib.sha256(file.read_bytes()).hexdigest()[:10]}"'
    html = re.sub(r'((?:src|href)=")(/?[\w./-]+\.(?:js|css))"', versioned, (WEB / name).read_text(encoding="utf-8"))
    return HTMLResponse(html, headers=FRESH)


@app.get("/casa")
async def full_house():
    return _page("casa.html")


@app.get("/")
async def index():
    return _page("index.html")


app.mount("/", Web(directory=WEB), name="web")
