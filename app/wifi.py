"""Wifi de invitados: un QR para entrar en la red apuntando con la cámara del móvil (docs/WIFI.md).

Pensado para la red de invitados de UniFi con portal cautivo: la wifi va abierta (`cifrado: nopass`), el QR solo
conecta, y luego el portal pide una contraseña fija, que la tarjeta enseña a la vista. También vale para una red con
clave WPA, con o sin portal.

El nombre de la red va en config.yaml (`wifi_invitados.ssid`); las contraseñas, en variables como los demás secretos:
WIFI_INVITADOS_CLAVE (la de la wifi, si tiene) y WIFI_INVITADOS_PORTAL (la del portal cautivo). Las dos llegan a la
tablet (van en el QR o escritas en la tarjeta): por eso son solo de la red de invitados, nunca de la de casa.
"""
from __future__ import annotations

import os

import segno

from . import config

CIFRADOS = {"WPA", "WEP", "nopass"}
# La demo imita la red de casa: abierta y con contraseña en el portal
DEMO = {"ssid": "Casa invitados", "clave": None, "cifrado": "nopass", "oculta": False, "portal": "demo-1234"}


def _escape(value: str) -> str:
    """El formato WIFI: del QR reserva \\ ; , : y las comillas."""
    return "".join("\\" + c if c in '\\;,:"' else c for c in value)


def payload(ssid: str, clave: str | None, cifrado: str = "WPA", oculta: bool = False) -> str:
    """El texto que leen las cámaras de iPhone y Android: WIFI:T:WPA;S:<red>;P:<clave>;;"""
    if cifrado == "nopass" or not clave:
        return f"WIFI:T:nopass;S:{_escape(ssid)};{'H:true;' if oculta else ''};"
    return f"WIFI:T:{cifrado};S:{_escape(ssid)};P:{_escape(clave)};{'H:true;' if oculta else ''};"


def settings(demo: bool = False) -> dict | None:
    """La red de invitados de config.yaml con sus contraseñas, o None si no hay (en la demo, una de mentira)."""
    c = config.load().get("wifi_invitados") or {}
    ssid = str(c.get("ssid") or "").strip()
    if not ssid:
        return dict(DEMO) if demo else None
    cifrado = str(c.get("cifrado") or "nopass")
    if cifrado not in CIFRADOS:
        cifrado = "WPA"  # WPA2 y WPA3 se anuncian igual en el QR
    clave = os.environ.get("WIFI_INVITADOS_CLAVE") or None
    portal = os.environ.get("WIFI_INVITADOS_PORTAL") or (DEMO["portal"] if demo else None)
    if cifrado != "nopass" and not clave:
        if not demo:
            return None  # sin la clave de la wifi el QR no serviría: mejor no enseñar nada
        clave = "demo-1234"
    return {"ssid": ssid, "clave": clave if cifrado != "nopass" else None, "cifrado": cifrado,
            "oculta": bool(c.get("oculta")), "portal": portal}


def view(demo: bool = False) -> dict | None:
    s = settings(demo)
    if not s:
        return None
    qr = segno.make(payload(s["ssid"], s["clave"], s["cifrado"], s["oculta"]), error="m")
    # Negro sobre blanco y con margen también en modo oscuro: las cámaras leen mal un QR invertido
    svg = qr.svg_inline(scale=1, border=3, dark="#221D18", light="#FFFFFF", omitsize=True)
    return {"ssid": s["ssid"], "clave": s["clave"], "portal": s["portal"], "svg": svg}
