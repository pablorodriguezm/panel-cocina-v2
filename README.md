# Panel de cocina 🏠

Panel familiar para una tablet en la cocina: la hora y el tiempo, el calendario compartido, la lista de la compra, el menú de la semana, la calefacción, el coche eléctrico y las mejores horas para gastar luz. Es una web servida por **un contenedor Docker en casa**; la tablet solo la abre en modo quiosco.

<p align="center"><img src="docs/capturas/hoy.png" width="90%" alt="Vista Hoy: hora, tiempo, próxima cita, avisos, semana con el menú y resúmenes"></p>

<p align="center"><sub>Todas las capturas usan el modo de demostración: personas, citas y consumos son inventados.</sub></p>

## Qué hace

| Vista | Qué enseña |
|---|---|
| **Hoy** | Hora y tiempo, lo próximo con cuenta atrás, los siete días siguientes y los resúmenes de trayecto o menú, compra, luz y coche. Los eventos con ⏳ llevan su **cuenta atrás** ([CUENTAS-ATRAS](docs/CUENTAS-ATRAS.md)). **«Ahora importa»** avisa solo cuando toca: la lavadora ha terminado, el horno ya está caliente, va a llover… ([AHORA](docs/AHORA.md), [BOSCH](docs/BOSCH.md)) |
| **Calendario** | Esta semana y la siguiente, con el tiempo, el menú, los festivos, la Fórmula 1 y los partidos de tus equipos ([CALENDARIOS](docs/CALENDARIOS.md)) |
| **TV** | Canales en abierto, tu lista IPTV y tus podcasts de Overcast, que siguen sonando al cambiar de vista ([TV](docs/TV.md), [PODCASTS](docs/PODCASTS.md)) |
| **Tiempo** | La curva de temperaturas por horas y los próximos días |
| **Casa** | Calefacción por habitaciones, aire acondicionado, temperaturas, música y el QR de la wifi de invitados ([HOME-ASSISTANT](docs/HOME-ASSISTANT.md), [WIFI](docs/WIFI.md)) |
| **Energía** | Precio de la luz hora a hora (PVPC), mejores horas, previsión de los próximos días, si sale más barato calentar con gas o con aire, coche y trayectos ([PREVISION](docs/PREVISION.md), [CALEFACCION](docs/CALEFACCION.md), [CARGADOR](docs/CARGADOR.md)) |
| **Tickets** | Lo gastado cada mes en Mercadona y en DÍA y los tickets en PDF ([TICKETS](docs/TICKETS.md)) |
| **Consumo** | Lo que gasta la casa ahora y por aparato, el contador y el gas ([DATADIS](docs/DATADIS.md), [GAS](docs/GAS.md), [SHELLY](docs/SHELLY.md)) |
| **Tareas** | Las listas de Recordatorios, los ingredientes del menú, un tablón de notas y el mantenimiento de la casa ([RECORDATORIOS](docs/RECORDATORIOS.md), [MENU](docs/MENU.md), [NOTAS](docs/NOTAS.md), [MANTENIMIENTO](docs/MANTENIMIENTO.md)) |

En cualquier vista, el botón ⏲️ pone temporizadores, y el panel avisa si la placa o el horno se quedan encendidos ([COCINA](docs/COCINA.md)).

**Mejores horas** busca el tramo seguido más barato que queda hoy o mañana para cargar el coche y poner el lavavajillas o la lavadora. Con un cargador V2C Trydan, además, pausa la carga fuera de ese tramo y la reanuda al empezar.

<table>
  <tr>
    <td width="50%"><img src="docs/capturas/calendario.png" alt="Calendario de dos semanas con el menú"><br><sub>Calendario</sub></td>
    <td width="50%"><img src="docs/capturas/casa.png" alt="Calefacción, aire, temperaturas, wifi de invitados y música"><br><sub>Casa</sub></td>
  </tr>
  <tr>
    <td><img src="docs/capturas/energia.png" alt="Precio de la luz, mejores horas, gas o aire y coche"><br><sub>Energía</sub></td>
    <td><img src="docs/capturas/consumo.png" alt="Consumo de ahora, gas, contador y aparatos"><br><sub>Consumo</sub></td>
  </tr>
  <tr>
    <td><img src="docs/capturas/tareas.png" alt="Tareas, notas, ingredientes del menú, compra y mantenimiento"><br><sub>Tareas</sub></td>
    <td><img src="docs/capturas/tiempo.png" alt="Temperatura por horas y próximos días"><br><sub>Tiempo</sub></td>
  </tr>
</table>

### Pantalla de bloqueo

El cielo cambia de color con la hora. Tocar un avatar abre el panel, sin PIN, y vuelve solo al bloqueo tras un rato sin tocar. Por la noche pasa a un reloj tenue, y si el servidor se reinicia sigue dando la hora hasta que vuelve ([TABLET](docs/TABLET.md)). De fondo puede llevar las fotos de un álbum de Immich, y cada avatar, la suya ([FOTOS](docs/FOTOS.md)).

<p align="center"><img src="docs/capturas/bloqueo.png" width="70%" alt="Pantalla de bloqueo con el reloj, el tiempo, los avisos y los avatares"></p>

### Casa completa

En `/casa`, con una clave por persona, todo Home Assistant ordenado por estancias para el móvil, la tablet y el ordenador ([CASA-COMPLETA](docs/CASA-COMPLETA.md)).

<p align="center"><img src="docs/capturas/casa-completa.png" alt="Casa completa en el móvil: inicio, estancia, clima, energía, seguridad y todo"></p>

## Cómo funciona

```
 Calendario de iCloud ─► Home Assistant (CalDAV) ─────┐
 Coche, trayectos, clima, música ─► Home Assistant ───┤
 Recordatorios de Apple ─► Atajo del iPhone ──────────┼─► panel-cocina (Docker) ─► tablet (Fully Kiosk)
 Precio de la luz ─► Red Eléctrica ───────────────────┤                         └► móvil y ordenador
 Tiempo ─► Open-Meteo ────────────────────────────────┘
```

- El calendario y las listas se siguen gestionando en **Calendario y Recordatorios de Apple**; el panel los enseña. Los Recordatorios los envía un Atajo porque Apple no deja leerlos desde un servidor.
- **Home Assistant** une casi todo lo demás. La tablet nunca habla con él: solo con este servicio.
- Si una fuente falla, se sigue viendo el último dato.
- Cada integración es opcional: lo que no se configura no estorba.

## Puesta en marcha

1. **Home Assistant:** prepara las integraciones y un token ([docs/HOME-ASSISTANT.md](docs/HOME-ASSISTANT.md)).
2. **Configuración:** copia la plantilla y pon tu URL de Home Assistant, coordenadas, entidades, usuarios y listas.
   ```sh
   cp config/config.example.yaml config/config.yaml
   ```
3. **Secretos:** crea un fichero `.env` junto a `docker-compose.yml`.
   ```sh
   HA_TOKEN=token-de-larga-duracion-de-home-assistant
   PANEL_TOKEN=clave-inventada-para-el-atajo-del-iphone
   ```
4. **Arranca:**
   ```sh
   docker compose up -d --build
   ```
   El panel queda en `http://<ip-del-servidor>:8090`, y en `/api/salud` se ve qué fuente falla.
5. **Recordatorios y tablet:** crea el Atajo ([docs/RECORDATORIOS.md](docs/RECORDATORIOS.md)) y configura el modo quiosco ([docs/TABLET.md](docs/TABLET.md)).

Para desplegar desde GitHub con Portainer, sin entrar en el servidor: [docs/DESPLIEGUE.md](docs/DESPLIEGUE.md). Las copias de seguridad, en [docs/COPIAS.md](docs/COPIAS.md).

### Probarlo sin Home Assistant

Con datos de ejemplo, en cualquier ordenador con Python 3.12:

```sh
pip install -r requirements.txt
PANEL_CONFIG=config/config.example.yaml PANEL_DATA=/tmp/panel PANEL_DEMO=1 uvicorn app.main:app --port 8090
```

La clave de `/casa` en la demostración es `demo-demo`.

## Estructura

| Ruta | Qué es |
|---|---|
| `app/main.py` | Servidor (FastAPI): la API y la web |
| `app/sources.py`, `app/cache.py` | Lectura de las fuentes y caché que aguanta sus fallos |
| `app/energy.py`, `app/cargador.py` | Precio de la luz, mejores horas y pausa del cargador |
| `app/house.py`, `app/hogar*.py` | La vista Casa y la casa completa |
| `app/*.yaml` | Datos que se mantienen a mano: festivos, tarifa del gas, recetario y menús |
| `app/demo.py` | Datos de ejemplo (`PANEL_DEMO=1`) |
| `web/` | La interfaz: HTML, CSS y JS sin compilar |
| `config/config.example.yaml` | Plantilla de configuración, comentada |
| `deploy/` | Despliegue con Portainer y copias de seguridad |
| `tests/` | `python -m pytest -q` |

El resto de `app/` es un módulo por función, con su documento en `docs/`.

## Seguridad

- Está pensado para la red de casa: la tablet entra **sin clave**. No lo publiques en Internet; desde fuera, usa una VPN.
- Los secretos van en `.env` o en las variables de Portainer, y los datos de tu casa en `config/config.yaml`. Git ignora los dos ficheros.
- Usa un usuario de Home Assistant propio para el panel, sin permisos de administrador.
- El panel de cocina solo da órdenes a las entidades de `config.yaml` y a las válvulas que descubre, con valores acotados. La casa completa maneja más cosas, siempre con clave; cerraduras, alarma, garaje y coches son de solo ver.

## Créditos

Diseño y lógica basados en [eusonlito/Planify-Dashboard](https://github.com/eusonlito/Planify-Dashboard) y en su evolución [leontdi/marco-familiar-dashboard](https://github.com/leontdi/marco-familiar-dashboard). En [docs/DECISIONES.md](docs/DECISIONES.md) está qué se ha tomado de cada uno y por qué esto es una web y no una app Android. Ideas para seguir, en [docs/IDEAS.md](docs/IDEAS.md).
