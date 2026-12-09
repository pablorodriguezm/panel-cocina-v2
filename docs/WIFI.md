# Wifi de invitados

En **Casa**, arriba de la música, una tarjeta con un QR de la red de invitados y, debajo del nombre, la contraseña
del portal. Al tocar la tarjeta, el QR sale en grande con los pasos.

Está pensado para la red de invitados de **UniFi con portal cautivo** (Hotspot) y contraseña fija:

1. El invitado apunta con la cámara del móvil (iPhone o Android, sin app) y toca el aviso: se conecta a la red, que
   va abierta.
2. El móvil abre solo la página del portal de UniFi. Con la consola UniFi configurada (más abajo), en la tablet sale
   «iPhone de Ana · Quiere entrar en la wifi de invitados» con **Dejar entrar**: al tocarlo, el panel lo autoriza en
   UniFi y el portal se abre solo, sin escribir nada. Sin consola, o si se prefiere, la contraseña del portal sigue
   escrita en la tarjeta.

Un QR de wifi solo puede llevar el nombre de la red y su clave, no la contraseña de un portal: por eso el último paso
lo da la tablet.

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

3. Para «Dejar entrar», la consola UniFi:
   - En UniFi Network → Ajustes → Control Plane → Integraciones (o «API Keys», según la versión), crea una **clave
     de API** y ponla en Portainer como `UNIFI_API_KEY`.
   - En `config.yaml`:

     ```yaml
     wifi_invitados:
       unifi:
         url: https://192.168.1.1   # la consola (UDM, Cloud Key…)
         sitio: default
         minutos: 1440              # cuánto dura el acceso del invitado
     ```

   La consola suele tener un certificado propio: el panel no lo comprueba salvo con `verificar_tls: true` (solo va
   por la red de casa). Con un controlador UniFi Network suelto (no una consola UniFi OS), `ruta: ""`.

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

## «Dejar entrar» por dentro (`app/unifi.py`)

- `GET /api/wifi/invitados` → `{configurado, esperando: [{id, nombre, desde}], error}`. La tablet lo pide cada 6 s
  (también en el bloqueo) y, si hay alguien, enseña el aviso abajo; «Ahora no» lo esconde en esa tablet. Un invitado
  nuevo enciende la pantalla de noche.
- `POST /api/wifi/invitados/{id}/autorizar` → lo autoriza durante `minutos`. Solo a quien está esperando en ese
  momento: el servidor lo vuelve a comprobar. La tablet recibe una clave opaca de cada invitado, nunca su MAC, y la
  clave de API no sale del servidor.
- Primero la **API oficial** de UniFi Network (`/proxy/network/integration/v1`): clientes con acceso de invitado sin
  autorizar y la acción `AUTHORIZE_GUEST_ACCESS`. Si la consola no da esos datos, la **API clásica**
  (`/proxy/network/api/s/<sitio>/stat/sta` con `is_guest` y `authorized`, y `cmd/stamgr` → `authorize-guest`) con la
  misma clave. `/api/salud` → `unifi` dice cuál usa (`modo`) y el último error, que también sale en Avisos.
- **Sin probar contra una consola real:** las dos API están escritas según su documentación y probadas con una
  consola simulada. Si `/api/salud` → `unifi.error` dice algo, es por aquí.
- Es la única orden del panel a UniFi: dejar entrar a un invitado del portal. No toca nada más de la red.

## Problemas

| Síntoma | Causa | Solución |
|---|---|---|
| No sale nunca «Dejar entrar» | Falta `wifi_invitados.unifi.url` o `UNIFI_API_KEY` | Configurarlos y redesplegar; mirar `/api/salud` → `unifi` |
| Avisos: «la consola rechaza la clave de API» | Clave mal copiada o borrada en UniFi | Crear otra y cambiarla en Portainer |
| Avisos: «no se llega a la consola» | URL mal escrita o la consola apagada | Comprobar la URL desde el navegador de casa |
| Sale el aviso pero «Dejar entrar» da error | La consola no acepta la autorización por esa API | Mirar `unifi.modo` y `unifi.error` en `/api/salud`; mientras, la contraseña del portal sigue en la tarjeta |

