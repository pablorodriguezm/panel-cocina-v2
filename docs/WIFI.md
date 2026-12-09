# Wifi de invitados

En **Casa**, arriba de la música, una tarjeta con un QR de la red de invitados y, debajo del nombre, la contraseña
del portal. Al tocar la tarjeta, el QR sale en grande con los pasos.

Está pensado para la red de invitados de **UniFi con portal cautivo** (Hotspot) y contraseña fija:

1. El invitado apunta con la cámara del móvil (iPhone o Android, sin app) y toca el aviso: se conecta a la red, que
   va abierta.
2. El móvil abre solo la página del portal de UniFi, que pide la contraseña: la tiene escrita en la tarjeta.

También vale para una red con clave WPA (el QR lleva la clave) y para una abierta sin portal.

## Configuración

1. En `config.yaml`, el nombre de la red:

   ```yaml
   wifi_invitados:
     ssid: Casa invitados
     cifrado: nopass     # abierta, lo normal con portal · WPA (vale para WPA2 y WPA3) · WEP
     # oculta: true      # si la red no se anuncia
   ```

2. En Portainer (o `.env`):
   - `WIFI_INVITADOS_PORTAL`: la contraseña del portal (UniFi Network → Hotspot / Portal → contraseña). Sin ella, la
     tarjeta enseña solo el QR.
   - `WIFI_INVITADOS_CLAVE`: solo si la wifi tiene clave (`cifrado: WPA`). Sin ella, en ese caso la tarjeta no sale.

Si cambias la contraseña del portal en UniFi, cámbiala también en Portainer y redespliega; la tablet la vuelve a pedir
al abrir Casa (la guarda media hora).

## Seguridad

Las contraseñas llegan a la tablet: la del portal va escrita en la tarjeta y la de la wifi, dentro del QR. Por eso
son **solo de la red de invitados**, nunca de la de casa. Como los demás secretos, no están en `config.yaml` ni en
el repositorio.

## Por dentro

- `app/wifi.py` arma el texto estándar que leen las cámaras (`WIFI:T:nopass;S:<red>;;`, o con `T:WPA;P:<clave>`, con
  `\ ; , : "` escapados) y lo convierte en un QR SVG con [segno](https://pypi.org/project/segno/), sin depender de
  nada más.
- `GET /api/wifi` → `{ssid, clave, portal, svg}`, o 404 si no está configurada. La tablet lo pide al abrir Casa.
- El QR va negro sobre blanco y con margen también en modo oscuro: las cámaras leen mal un QR invertido.
- En la demo (`PANEL_DEMO=1`) sale una red abierta de mentira con contraseña en el portal.

## Más adelante

Si algún día el portal pasa a **vales** (un código por invitado), el panel podría crear uno desde la tablet con la
API oficial de UniFi Network (clave de API). Con contraseña fija no hace falta.
