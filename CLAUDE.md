# Contexto para Claude Code

Lee esto antes de tocar nada. Resume lo decidido en las conversaciones previas; el detalle está en `docs/`.

## Qué es

Panel para la tablet de la cocina de Pablo y Rim (Redmi Pad Pro, horizontal, ~1280×800 CSS px, Fully Kiosk Browser).
Web servida por un contenedor en ZimaOS (repositorio pablorodriguezm/panel-cocina-v2), desplegado con Portainer desde este repositorio (`docs/DESPLIEGUE.md`).

## Decisiones (no las cambies sin preguntar)

- **Web en Docker, no app Android.** Los repos de referencia (Planify-Dashboard de eusonlito y
  marco-familiar-dashboard de leontdi) son apps Kotlin para un marco de 1 GB; aquí no hace falta. Ver `docs/DECISIONES.md`.
- **Calendario y Recordatorios de Apple** siguen siendo donde se gestiona todo; el panel solo los enseña.
  - Calendario compartido «RIM Y PABLO»: iCloud → integración CalDAV de Home Assistant → este servicio.
  - Recordatorios (listas «Compra», «Casa»…): no están en CalDAV desde iOS 13, ningún servidor puede leerlos.
    Los envía un Atajo del iPhone a `POST /api/recordatorios` (`docs/RECORDATORIOS.md`). No propongas pyicloud.
- **Home Assistant** es el pegamento (calendario, Tesla, trayectos con Waze), salvo el cargador V2C y las horas de caldera de Netatmo (directos). La tablet nunca habla con HA.
- **Luz:** tarifa PVPC por horas. Precio de la API pública de REE; recomendaciones de mejores horas (coche 4 h,
  lavavajillas y lavadora 2 h). Lavavajillas y lavadora solo aconsejan; el coche sí se programa (ver «Cargador»). Cada tramo dice lo que costaría con impuestos:
  el coche a la potencia de cada periodo de la 2.0TD (7 kW en valle, cargador y potencia contratada; 4,5 kW en llano y punta) y los
  electrodomésticos con 0,65 kWh por ciclo. El tramo del coche dura lo que le falta a la batería hasta su límite de
  carga (Model Y Gran Autonomía, 75 kWh); sin datos del coche, 4 h fijas.
- **Previsión de la luz** (app/prevision.py, `docs/PREVISION.md`): en Energía, «Próximos días»: las 5 horas más baratas
  de hoy y los seis días siguientes, y si compensa esperar para cargar. Lo publicado, del PVPC; mañana antes de las 20:30, a partir
  del precio mayorista (REE lo da desde las 14:00); el resto, un ajuste propio, hora a hora, con el viento y el sol previstos
  (Open-Meteo) y el día de la semana, recalculado con los últimos 90 días; «suele fallar» cuenta también lo previsto de verdad. Solo aconseja: el cargador sigue usando
  solo precios publicados.
- **Coche:** solo el Tesla.
- **Cargador** (app/cargador.py, `docs/CARGADOR.md`): con el coche enchufado, el panel pausa el V2C Trydan fuera del
  tramo del coche de «Mejores horas» y lo reanuda al empezar: directo por la API local del Trydan (`cargador.ip`,
  192.168.1.227, `/write/Paused=1|0`; si está bloqueado, al reanudar también `/write/Locked=0`) y, si no contesta, por el interruptor «Pausar sesión» de la integración V2C de
  HA (`cargador.pausa`). Excepción a que todo pase por HA (la otra: las horas de caldera de Netatmo). El tramo se recalcula hasta que empieza y luego queda fijo. Solo manda orden
  cuando cambia lo que quiere (no se pelea con la app de V2C); al desenchufar quita su pausa. En automático solo
  con el Tesla en casa (`coche.entidades.ubicacion` en `home` y su cable puesto); con otro coche no toca nada. Botones «Cargar ya» y
  «Manual» en «Mejores horas».
- **Aire:** solo el Daikin «climate.daikinap69395_room_temperature» (a veces sin corriente); los de Salón y H. Diego no van.
- **Precio de la luz:** el PVPC de REE coincide con el sensor `sensor.esios_pvpc` de HA. El día del cambio de hora
  hay 25 horas (dos «02:00»). En la interfaz, el precio de ahora tiene que verse antes que la media.
- **Casa** (app/house.py): calefacción Netatmo (termostato de la caldera y válvulas: una tarjeta por habitación con la
  gráfica de hoy, consigna, «vs. ayer», Pausa y Boost), aire Daikin, temperaturas de las estancias (rango de 24 h en
  una escala común), la luz de la cocina y la ventilación forzada (`casa.interruptores`: solo encender y apagar) y la música del Echo Dot de la cocina (`docs/HOME-ASSISTANT.md`). Es lo único del panel de cocina que da órdenes a Home Assistant (además de los
  anuncios de la cocina y la pausa del cargador): solo a las entidades de config.yaml (y a las válvulas Netatmo que descubre `valvulas: auto`), con consigna acotada, modos y presets permitidos (Pausa = modo off de la válvula),
  reproducir/pausar/volumen, y la corriente del Daikin (`corriente: switch.encendido_aire_acondicionado_switch_0` en su
  equipo de config.yaml; no se corta con el aire en marcha sin confirmarlo).
- **Casa completa** (app/hogar.py, app/hogar_datos.py, app/hogar_api.py, web/casa.*, `docs/CASA-COMPLETA.md`): segunda versión del panel en
  `/casa`, para iPhone, iPad y ordenador (columnas desde 700, 1000 y 1600 px; compruébalo en todos), con todo HA por estancias (descubiertas por el websocket de HA, con los cambios al momento por
  SSE). Con clave por persona (`CASA_CLAVE_PABLO` y `CASA_CLAVE_RIM`; sin ellas no se abre); la tablet sigue sin clave.
  Es la excepción a «solo las entidades de config.yaml»: manda sobre luces, enchufes, persianas, clima, música y escenas
  que descubre `catalog`, validadas en `command`. Cerraduras, alarma, garaje, coches, NAS, Pi-hole y la cámara Eufy
  (graba en iCloud por Apple Home; no la quites de ahí): solo ver. Lo que no es de esta casa (el Volvo y lo de Galicia:
  los Daikin de Salón y H. Diego y la cámara del garaje) no sale en ningún sitio, ni en «Todo» (`away`). El cargador
  y los Bosch no salen (los llevan sus módulos). En «Todo» están todas las entidades de HA, con ficha; ahí se manejan también
  automatizaciones, botones, ajustes y selectores que no sean de solo ver. Secciones: Inicio, Clima, Energía, Seguridad
  y Todo. Favoritos por persona; ocultos, comunes. Su estilo es propio (fotos de referencia del usuario): fondo casi
  blanco `#FAF9F7`, tarjetas blancas, iconos de línea, acento terracota `#A3541F` y las luces como regulador de fila
  entera; no le apliques la paleta crema de la tablet.
- **Usuarios:** pantalla de bloqueo con avatar de Pablo y de Rim, **sin PIN**. Lo común igual para los dos;
  lo personal (de momento el trayecto al trabajo, cada uno a un destino distinto) según quién entra.
- **Menú semanal** (app/menu.py, `docs/MENU.md`): por defecto, los dos planes nutricionales de Pablo
  (`app/planes.yaml`, 23 de enero y 27 de febrero) tal cual y en semanas alternas, con las cinco tomas (desayuno,
  media mañana, comida, merienda y cena); las cantidades, para 2, en `app/recetario.yaml` (recetas `plan-`). Los
  platos con jamón o lomo se quedan (Rim no come cerdo y los adapta). Con `menu.modo: recetario`, comida y cena
  sorteadas del recetario con un plan equilibrado por día. Cada plato se puede cambiar por otro del mismo tipo
  tocándolo. Solo se enseña en el panel (Hoy, Calendario y Tareas), no se escribe en el calendario de Apple. Sus
  ingredientes de la semana se pasan a la Compra tocándolos; el Atajo los recoge (`POST /api/recordatorios/recoger`)
  y los añade a Recordatorios.
- **Tachar la compra** (app/reminders.py, `Marks`): en Tareas se toca algo de la Compra para tacharlo. Se queda
  tachado hasta que el Atajo lo recoge (`completar` en `/api/recordatorios/recoger`), lo completa en Recordatorios y
  envía la lista sin ello; si sigue viniendo, vuelve a pendiente. Lo del menú aún sin recoger se quita sin más.
- **Notas** (app/notas.py, `docs/NOTAS.md`): tablón de recados en Tareas, debajo de la lista «Casa». Se guardan en el
  servidor (`notas.json`), con la persona que había entrado y un color de pósit; se escriben en una ventana arriba
  (el teclado de la tablet no la tapa) y se quitan con dos toques. Solo en el panel, no van a Recordatorios. Las
  notas de la otra persona sin ver salen con un 📌 en su avatar del bloqueo, en un aviso al entrar («Ver» o
  «Luego») y con un número en el icono de Tareas; cuentan como vistas al abrir Tareas, por persona y en el
  servidor (`POST /api/notas/vistas`), así que vale en todos los aparatos.
- **Mantenimiento** (app/mantenimiento.py, `docs/MANTENIMIENTO.md`): en Tareas, debajo de la Compra, lo que se repite en
  casa (filtros, caldera…). La primera vez sale con la lista de `app/mantenimiento.yaml` (los aparatos de la casa, casi
  todos con fechas estimadas); después se añade, se cambia y se da por hecho desde el panel, no en config.yaml, y vive en
  `mantenimiento.json`. «Hecho» cuenta la próxima desde hoy y se puede deshacer; lo que toca sale en «Ahora importa» en
  un solo chip.
- **Cuentas atrás** (app/cuentas.py, `docs/CUENTAS-ATRAS.md`): en Hoy, los eventos de «RIM Y PABLO» con ⏳ en el título,
  un año por delante. Se ponen en Apple; el panel solo los lee, en segundo plano.
- **Abajo en Hoy:** «Al trabajo» solo en las mañanas laborables (`pantalla.trayecto`, sin los festivos de Madrid); el
  resto del tiempo, en su sitio va lo próximo del menú.
- **Cocina** (app/cocina.py, `docs/COCINA.md`): temporizadores en el servidor (botón ⏲️, también sobre el bloqueo) y
  aviso de fogón u horno olvidado con el circuito «Cocina» del Shelly: encendido con más de 150 W de media en 10 min;
  aviso a la 1 h, fuerte a las 2 h, y de 0:00 a 6:00 fuerte a los 15 min; con un temporizador en marcha no avisa.
  Con el horno en Home Connect se sabe si es el horno o la placa.
  El Echo de la cocina anuncia los avisos, el final de los temporizadores y el horno precalentado (Bosch) (`notify.alexa_media`): es la única orden a
  HA fuera de la vista Casa, con servicio y altavoz fijos y textos del panel.
- **Calefacción: ¿gas o aire?** (app/calefaccion.py, `docs/CALEFACCION.md`): en Energía, qué sale más barato por
  kWh de calor, ahora y hora a hora: gas TUR.1 (`app/gas.yaml`, hay que añadir cada trimestre) ÷ rendimiento de la
  caldera Bosch Condens 2300i W, frente a PVPC con impuestos ÷ COP del Daikin ADEAS100A de conductos con la
  temperatura de esa hora. Solo coste de uso, sin términos fijos. Solo aconseja, no enciende nada. Debajo, el gasto
  real del aire (app/aire.py): kWh y € diarios del circuito «Climatización» del Shelly, con los grados-día, para
  afinar el COP con el tiempo (el Shelly mide luz, no calor: el COP no se mide directamente). La temperatura
  exterior de ahora combina Internet, la estación Netatmo de la terraza y el sensor exterior del Daikin (mediana,
  descartando la que se aleje más de 3 °C); la corrección se diluye en las 6 h siguientes de la previsión.
- **Tarifa en vivo de Shelly** (app/shelly.py, `docs/SHELLY.md`): cada hora el panel manda el PVPC de esa hora
  (con impuestos) a Shelly Cloud, para que la app de Shelly calcule los costes con el precio real. Solo con
  `SHELLY_TARIFA_URL`.
- **Contador de la luz** (app/datadis.py, `docs/DATADIS.md`): en Consumo, la tarjeta «Contador» con lo que mide el
  contador de i-DE según la API privada de Datadis (DATADIS_USUARIO y DATADIS_CLAVE en Portainer): kWh del mes por
  periodo (o por factura con `dia_inicio_factura`), € con el PVPC de cada hora e impuestos, factura estimada si están
  los términos fijos en config.yaml (con fecha: `desde`, cada día con su precio), y la
  potencia máxima de cada mes en P1 y P2 frente a la contratada. Llega con 1–2 días de retraso; una consulta al día.
  El CUPS no sale del servidor.
- **Gasto de gas** (app/gas.py, `docs/GAS.md`): en Consumo, la tarjeta «Gas» con lo gastado hoy, ayer, este mes y
  desde la última lectura (`gas.lectura`). Estimado: horas de caldera del termostato Netatmo (API de Netatmo
  directa, `getmeasure` `sum_boiler_on`, cada 10 min; NETATMO_CLIENT_ID, NETATMO_CLIENT_SECRET y NETATMO_REFRESH_TOKEN
  en Portainer, de una app propia en dev.netatmo.com) × 8 kWh por hora + 1 kWh/día de agua caliente, con la TUR y el
  impuesto de `app/gas.yaml`. Solo lee; el token de refresco que rota se guarda en `/data/gas.json`. La calefacción de
  Casa sigue por HA.
- **Tickets del súper** (app/tickets.py, `docs/TICKETS.md`): vista «Tickets» con lo gastado cada mes en Mercadona y DÍA y
  los PDF (12 meses de resumen; los PDF no se borran). Mercadona los manda por correo y el servidor los recoge por IMAP
  en solo lectura (`TICKETS_IMAP_*`); el usuario quiere que sea autónomo, sin pasarlos él. DÍA: su web rechaza
  a los programas y no se sortea; el usuario comparte el PDF desde su app a una carpeta del iPhone y un Atajo la envía en casa
  (`POST /api/tickets`). Ese PDF es una imagen: se lee con Tesseract, y cuenta lo pagado sin el monedero de DÍA. No quiere registrar pagos con Apple Pay. Si
  no se encuentra el total, «sin importe»: nunca se inventa. Las estadísticas de productos
  (app/compra.py: lo más comprado, categorías de `app/categorias.yaml` corregibles a mano, subidas de precio y «Os puede faltar», que pasa a la Compra lo que se toca) van solo en la casa completa, con clave: el usuario no las quiere en la tablet; ahí, solo el total del año. El repositorio es público: ni tickets ni datos suyos en él.
- **Copias de seguridad** (`deploy/copias-compose.yml`, `docs/COPIAS.md`): un stack aparte copia cada noche al
  Synology (SMB, carpeta `copias-zimaos`) los volcados de todas las bases PostgreSQL, `/DATA/AppData` y los volúmenes
  de Docker, sin las fotos de Immich. Avisa al panel al terminar (`POST /api/copias/ok`); si falta día y medio, sale
  en Avisos.
- **Calendarios extra** (app/calendarios.py, `docs/CALENDARIOS.md`): festivos de Madrid capital
  (`app/festivos.yaml`, hay que añadir cada año), Fórmula 1 (todas las sesiones, API Jolpica) y partidos del
  Real Madrid y del Barça (todas las competiciones, un .ics por equipo). Solo en el panel, no en el calendario de
  Apple; «Lo próximo» sigue siendo solo de «RIM Y PABLO».
- **TV** (app/tv.py, `docs/TV.md`): canales principales dentro del panel. RTVE y TVG en m3u8 abierto (lista de
  TDTChannels, con reserva fija) por el intermediario `/api/tv/hls`, que solo pide a los servidores de esas listas y
  nunca a la red de casa; Antena 3 y laSexta con el reproductor de Atresplayer incrustado; La Séptima por YouTube;
  Telecinco y Cuatro solo con enlace (Mediaset no deja incrustar). Con la tele puesta no se bloquea la pantalla, y al
  cambiar de pestaña sigue en pequeño en una esquina (#tv-player fuera de las vistas: solo cambia de posición, no se recarga);
  esa ventana se arrastra por su barra a cualquier zona (sin tapar la barra de navegación) y cambia de tamaño con ⇲,
  y cada aparato recuerda dónde la dejó en cada pestaña (`localStorage` «tvMini»).
  «Mi lista» (app/iptv.py): la lista IPTV privada (Xtream: servidor, usuario y clave en variables de Portainer), solo
  canales en directo, con buscador y grupos. La clave nunca sale del servidor: la tablet recibe ids y fichas opacas.
  Para Antena 3 y laSexta (DRM) el panel se abre por https (proxy inverso del Synology, solo red de casa).
  «Podcasts» (app/podcasts.py, `docs/PODCASTS.md`): la cuenta de Overcast del usuario (OVERCAST_EMAIL y OVERCAST_CLAVE
  en Portainer). Overcast no deja meter su web (X-Frame-Options: DENY), así que el servidor hace lo que su web:
  inicia sesión, lee catálogo y capítulos y guarda el progreso con `/podcasts/set_progress` (vía no oficial). El audio
  sigue sonando al cambiar de vista, con una pastilla 🎧 para pausar.
- **«Ahora importa»** (app/ahora.py, `docs/AHORA.md`): chips en Hoy y en el bloqueo que solo salen cuando aplican,
  por colores: rojo algo va mal (Tesla bajo y sin enchufar, error de un Bosch), verde algo ha terminado (los Bosch por
  Home Connect; si no, con la potencia de `ahora.ciclos` leída cada 30 s y un mínimo para que sea un ciclo de verdad), ámbar algo está a punto
  (luz barata del lavavajillas o la lavadora, lluvia). Solo lee de HA. Mientras aplican salen siempre y con el texto entero;
  tocarlos no los quita: abre la lista de la campana «Avisos» (con los de mantenimiento debajo), donde solo los «ha
  terminado» tienen «Ya lo he visto».
- **«Sonando ahora»** (app/house.py `music_view`, `GET /api/musica`): cuando suena el Echo de la cocina, una cuarta
  tarjeta abajo en Hoy y otra arriba a la derecha en el bloqueo, con carátula, ⏯ y ⏭ (las mismas órdenes de música de
  Casa); en pausa se queda 3 min y luego desaparece. La carátula la baja el servidor (`/api/musica/caratula`): la
  dirección de HA lleva un token y la tablet solo recibe una clave opaca.
- **Reloj nocturno** (web/app.js, `docs/TABLET.md`): en la franja `pantalla.noche` («23:30-7:00»), tras
  `volver_al_bloqueo_s` en el bloqueo sin tocar, un reloj grande y tenue (#0B0907, fijo, no sigue el tema) con el
  brillo a `brillo_noche`; un toque o el movimiento (cámara de Fully, `fully.bind('onMotion')`) lo quitan, y sin nadie
  apaga la pantalla tras `apagar_tras_min`. Nunca con la tele, un podcast, un temporizador o una alarma de cocina (que
  la despiertan). Al acabar la noche se enciende sola. Solo con la API JavaScript de Fully; fuera, solo el reloj.
- **Arranque sin servidor** (web/sw.js): service worker con el shell (primero la red, la copia si no contesta en 6 s;
  `/api/` nunca); mientras `/api/usuarios` no conteste, el bloqueo enseña la hora y «Conectando…» y reintenta cada 3 s.
  Los service workers solo van por https (`https://panel.pablorodriguezm.es`) o localhost.
- **Wifi de invitados** (app/wifi.py, `docs/WIFI.md`): QR en Casa con segno para la red de invitados de UniFi, abierta
  y con portal cautivo de contraseña fija: el QR solo conecta y la tarjeta enseña la contraseña del portal
  (`WIFI_INVITADOS_PORTAL`). Nombre en config.yaml; si la red tuviera clave, `WIFI_INVITADOS_CLAVE`. Las dos llegan a
  la tablet: solo de la red de invitados. **«Dejar entrar»** (app/unifi.py): con la consola UniFi
  (`wifi_invitados.unifi.url` y `UNIFI_API_KEY`), la tablet ve quién espera en el portal y lo autoriza con un botón
  (en cualquier vista y en el bloqueo), así el invitado no escribe nada. Es la única orden del panel a UniFi; la
  tablet recibe claves opacas, nunca MACs ni la clave de API. API oficial y, si no da los datos, la clásica.
- **Electrodomésticos Bosch** (app/bosch.py, `docs/BOSCH.md`): lavavajillas, lavadora y horno por Home Connect en HA,
  descubiertos solos (registro de entidades por websocket o, si no, por la forma de los estados). En «Ahora
  importa»: «termina a las…», «ha terminado» (hasta abrir la puerta), errores y «el horno ya está a 180°» (que el Echo
  anuncia); sus avisos (sal, abrillantador, i-DOS) en Avisos; y el horno en el aviso de horno olvidado. Solo lee. Un
  aparato de Home Connect no usa su potencia de `ahora.ciclos`, que queda de reserva. Los eventos de Home Connect
  vienen desactivados en HA: hay que activarlos.
- **Fotos** (app/fotos.py, `docs/FOTOS.md`): de fondo en el bloqueo, un álbum de Immich (`fotos` en config.yaml y
  `IMMICH_API_KEY`, solo de leer) que cambia cada 5 min; de noche, sin fotos, y sin álbum o si falla, el cielo. La tablet
  recibe claves opacas y solo puede pedir fotos de ese álbum. Los avatares los pone cada uno en `/casa` → Ajustes, con
  su clave, ya recortados en el móvil (`/data/fotos`). Nunca fotos suyas en el repositorio.
- **Estructura como el marco original:** barra de navegación a la derecha (avatar, Hoy, Calendario, TV, Tiempo,
  Casa, Energía, Consumo, Tickets, Tareas, Actualizar, Dormir y la hora) con una vista por sección. Las capturas de referencia están en
  github.com/pablorodriguezm/panel-cocina/tree/main/docs/capturas. No volver a una sola pantalla.
- **Estilo:** paleta y tipografía de los repos de referencia (crema `#F7EEE2`, tarjetas `#FFFDF9`, Geist,
  cabecera con el cielo según la hora). Al usuario le gustan; mantenlos. Del atardecer al amanecer pasa solo a un
  **modo oscuro** (misma paleta de acentos sobre fondo `#171411`; `pantalla.modo_oscuro`: auto, siempre o nunca).
  Los colores van por variables CSS (`:root[data-theme="dark"]`): no pongas neutros fijos en el JS.

## Cómo se trabaja

- Español en código, comentarios, commits y documentación.
- Nunca se trabaja en `main`: rama + pull request. Al fusionar, GitHub Actions publica la imagen en ghcr.io,
  escribe su etiqueta en `deploy/portainer-compose.yml` (commit `[skip ci]`) y Portainer CE redespliega al verlo.
  No toques a mano la línea `image:` de ese fichero.
- Despliegue real: ZimaOS en 192.168.1.34 (Portainer :9000, panel :8090), Home Assistant en 192.168.1.202.
  La configuración vive en el servidor en /DATA/AppData/panel-cocina/config/config.yaml.
- Secretos solo en variables de Portainer o `.env` (ignorado): `HA_TOKEN`, `PANEL_TOKEN`, `SHELLY_TARIFA_URL`,
  `IPTV_SERVIDOR`, `IPTV_USUARIO`, `IPTV_CLAVE`, `OVERCAST_EMAIL`, `OVERCAST_CLAVE`, `DATADIS_USUARIO`, `DATADIS_CLAVE`, `NETATMO_CLIENT_ID`, `NETATMO_CLIENT_SECRET`, `NETATMO_REFRESH_TOKEN`, `TICKETS_IMAP_SERVIDOR`, `TICKETS_IMAP_USUARIO`, `TICKETS_IMAP_CLAVE`, `WIFI_INVITADOS_CLAVE`, `WIFI_INVITADOS_PORTAL`, `UNIFI_API_KEY`, `IMMICH_API_KEY`, `CASA_CLAVE_PABLO`, `CASA_CLAVE_RIM` y,
  en el stack de copias, `SMB_USER` y `SMB_PASSWORD`
  (copia en Bitwarden → ZIMA_OS). `config/config.yaml`
  tampoco se sube.
- Antes de un PR: `python -m pytest -q`. Para ver la interfaz sin Home Assistant:
  `PANEL_CONFIG=config/config.example.yaml PANEL_DATA=/tmp/panel PANEL_DEMO=1 uvicorn app.main:app --port 8090`
- Cambios visuales: comprueba a 1280×800 y enseña capturas. También se abre desde el iPhone: comprueba que nada
  se corte a 390×844 (vertical) y 844×390 (horizontal). Lo del móvil va en `@media` al final de `web/styles.css`;
  la tablet en horizontal no entra en ninguna de esas reglas.

## Wiki (Outline)

El resumen para casa está en wiki.pablorodriguezm.es → colección «Repositorio Docker» → «Panel de cocina», con una
página hija por tema (Despliegue y operación, Configuración, Consumo eléctrico, Integración con Recordatorios, Menú
semanal, Acceso desde el móvil y Registro de cambios). Tono de documentación técnica: ficha inicial, resumen,
tablas y resolución de problemas; sin secretos. Tras fusionar un cambio, actualiza «Registro de cambios» y la página
del tema con la API de Outline (`documents.search` para encontrarla, `documents.update`; clave en `OUTLINE_API_KEY`).

## Pendiente

- Más cosas por persona.
