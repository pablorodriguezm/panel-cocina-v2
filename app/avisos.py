"""Avisos de mantenimiento: lo que necesita atención y que, si no, solo se vería abriendo /api/salud.

Cada aviso es {"id", "texto"}. Salen en un botón de la barra que solo aparece cuando hay alguno.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from . import calefaccion, calendarios, config

NOMBRES = {"weather": "el tiempo", "prices": "el precio de la luz", "calendar": "el calendario"}
LISTA_SIN_LLEGAR_S = 24 * 3600
IPTV_CADUCA_DIAS = 10
DATADIS_DIAS = 2   # sin datos del contador más de esto, sale en Avisos
TICKETS_HORAS = 12 # sin poder leer el correo de los tickets más de esto, sale en Avisos
FOTOS_HORAS = 12   # sin poder leer el álbum de Immich más de esto, sale en Avisos
GAS_HORAS = 6      # sin horas de caldera de Netatmo más de esto, sale en Avisos


def build(now: datetime, *, sources: dict[str, dict], extra: dict[str, dict], lists: list[dict], shelly: dict,
          backups: dict | None = None, iptv: dict | None = None, kitchen: dict | None = None,
          podcasts: dict | None = None, charger: dict | None = None, car: dict | None = None,
          meter: dict | None = None, bosch=None, guests: dict | None = None, gas: dict | None = None,
          receipts: dict | None = None, photos: dict | None = None) -> list[dict]:
    """`sources`: bloques de caché por clave; `extra`: fuentes de los calendarios extra; `lists`: las de
    Recordatorios; `shelly`: el estado del envío de la tarifa; `iptv`: el de «Mi lista» de la pestaña TV."""
    out = []
    price = calefaccion.stale_gas_price(now.date())
    if price:
        out.append({"id": "gas", "texto": f"{price}. La tarjeta «¿gas o aire?» usa el último precio."})
    for name, f in extra.items():
        if not f.get("ok"):
            out.append({"id": f"calendario:{name}", "texto": f"Calendario «{name}»: {f.get('error') or 'sin datos'}"})
    for key, label in NOMBRES.items():
        c = sources.get(key)
        if c and (c["stale"] or c["data"] is None):
            out.append({"id": key, "texto": f"No se actualiza {label}: {c['error'] or 'sin datos'}"})
    for l in lists:
        if l["updated"] and time.time() - l["updated"] > LISTA_SIN_LLEGAR_S:
            dias = int((time.time() - l["updated"]) // 86400)
            out.append({"id": f"lista:{l['nombre']}", "texto": f"La lista «{l['nombre']}» no llega desde el iPhone desde hace "
                                                               f"{dias} día{'s' if dias != 1 else ''}. Revisa el Atajo."})
    if shelly.get("activo") and shelly.get("error"):
        out.append({"id": "shelly", "texto": f"No se envía el precio a Shelly: {shelly['error'].splitlines()[0]}"})
    if backups and not backups["ok"]:
        out.append({"id": "copias", "texto": f"{backups['error']}. Mira el stack «copias» en Portainer."})
    if config.duplicates:
        out.append({"id": "config:repetidas", "texto": "config.yaml tiene claves repetidas y solo vale la última: "
                    + ", ".join(config.duplicates) + ". Junta cada una en un solo bloque."})
    if car and car.get("no_existen"):
        n = len(car["no_existen"])
        out.append({"id": "coche:entidades", "texto": f"{n} entidad{'es' if n != 1 else ''} del coche de config.yaml no "
                    f"existe{'n' if n != 1 else ''} en Home Assistant: {', '.join(car['no_existen'])}"})
    if charger and charger.get("configurado") and charger.get("error"):
        out.append({"id": "cargador", "texto": f"El panel no puede programar el cargador: {charger['error'].splitlines()[0]}"})
    elif charger and charger.get("configurado") and charger.get("error_directo"):
        out.append({"id": "cargador:directo", "texto": f"El Trydan no contesta en la red ({charger['error_directo'].splitlines()[0]}): "
                                                       "se programa por Home Assistant."})
    if meter and meter.get("configurado") and meter.get("error"):
        last = meter.get("actualizado")
        if not last or now - datetime.fromisoformat(last).replace(tzinfo=now.tzinfo) > timedelta(days=DATADIS_DIAS):
            out.append({"id": "datadis", "texto": f"No llegan los datos del contador (Datadis): {meter['error'].splitlines()[0]}"})
    if gas and gas.get("configurado") and gas.get("error"):
        last = gas.get("actualizado")
        if not last or now - datetime.fromisoformat(last).replace(tzinfo=now.tzinfo) > timedelta(hours=GAS_HORAS):
            out.append({"id": "gas:netatmo", "texto": f"No llegan las horas de caldera de Netatmo: {gas['error'].splitlines()[0]}"})
    if receipts and receipts.get("configurado") and receipts.get("error"):
        if not receipts.get("actualizado") or time.time() - receipts["actualizado"] > TICKETS_HORAS * 3600:
            out.append({"id": "tickets", "texto": f"No llegan los tickets del súper. {receipts['error'].splitlines()[0]}"})
    if photos and photos.get("configurado") and photos.get("error"):
        if not photos.get("actualizado") or time.time() - photos["actualizado"] > FOTOS_HORAS * 3600:
            out.append({"id": "fotos", "texto": f"Fotos del bloqueo: {photos['error']}."})
    if kitchen:
        if kitchen.get("error_sensor"):
            out.append({"id": "cocina:sensor", "texto": f"Sin el sensor de la cocina, no hay aviso de fogón olvidado: "
                                                         f"{kitchen['error_sensor'].splitlines()[0]}"})
        elif not kitchen.get("sensor"):
            out.append({"id": "cocina:sensor", "texto": "No hay sensor de potencia de la cocina (cocina.potencia o el aparato "
                                                         "«Cocina» de consumo): no hay aviso de fogón olvidado."})
        if kitchen.get("error_anuncio"):
            out.append({"id": "cocina:echo", "texto": f"El Echo no anuncia los avisos de la cocina: {kitchen['error_anuncio'].splitlines()[0]}"})
    if guests and guests.get("configurado") and guests.get("error"):
        out.append({"id": "unifi", "texto": f"Wifi de invitados: el panel no puede dejar entrar desde la tablet ({guests['error']})."})
    if bosch is not None:
        out += bosch.alerts()  # sal, abrillantador, i-DOS… de los electrodomésticos de Home Connect
    if podcasts and podcasts.get("configurado") and podcasts.get("error"):
        out.append({"id": "podcasts", "texto": f"Podcasts: {podcasts['error']}"})
    if iptv and iptv.get("configurada"):
        if iptv.get("error"):
            out.append({"id": "iptv", "texto": f"TV: {iptv['error']}"})
        elif iptv.get("caduca"):
            dias = (datetime.fromisoformat(iptv["caduca"]).date() - now.date()).days
            if dias <= IPTV_CADUCA_DIAS:
                cuando = "ha caducado" if dias < 0 else "caduca hoy" if dias == 0 else f"caduca en {dias} día{'s' if dias != 1 else ''}"
                out.append({"id": "iptv", "texto": f"TV: la suscripción de «Mi lista» {cuando} ({iptv['caduca']})."})
    return out
