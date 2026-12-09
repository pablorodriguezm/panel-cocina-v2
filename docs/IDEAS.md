# Ideas para el panel

Recopilación (diciembre de 2026) de lo mejor que hacen los paneles de cocina comerciales (Skylight, Hearth, DAKboard,
Cozyla, Mango), los paneles de pared de la comunidad de Home Assistant y los gestores de cocina autoalojados (Mealie,
Grocy, KitchenOwl), filtrado por lo que este panel **todavía no tiene** y adaptado a su forma de trabajar.

Nada de esto está decidido, salvo lo marcado como **hecho**. Las ideas que chocan con algo de «Decisiones» en
`CLAUDE.md` lo dicen en la columna «Decidir antes».

Esfuerzo: **S** una tarde · **M** un fin de semana · **L** más.

## Resumen

| # | Idea | Nivel | Esfuerzo | Decidir antes |
|---|---|---|---|---|
| 1 | «Ahora importa»: avisos que solo salen cuando tocan (**hecho**) | 1 | M | — |
| 2 | Pantalla nocturna y despertar por movimiento (pendiente) | 1 | S | — |
| 3 | Fotos en el bloqueo y en los avatares (pendiente) | 1 | M | Synology o Immich |
| 4 | Qué llevarse hoy, por persona | 1 | S | — |
| 5 | Buenos días hablado | 1 | S | Nuevo texto del Echo |
| 6 | QR de la wifi de invitados (**hecho**) | 1 | S | — |
| 7 | Captura mágica (foto → eventos, compra, platos) | 2 | L | Servicio externo de IA |
| 8 | Modo cocina paso a paso | 2 | M | — |
| 9 | Mantenimiento de la casa | 2 | M | — |
| 10 | «Sonando ahora» automático | 2 | S | — |
| 11 | Aviso de timbre o de puerta | 2 | M | Si hay timbre en HA |
| 12 | Cuentas atrás | 2 | S | — |
| 13 | Arranque sin servidor y caché del shell | 3 | S | — |
| 14 | Avisos al momento (SSE) | 3 | M | — |
| 15 | Toque o desplazamiento en la tablet | 3 | S | — |
| 16 | Presupuesto de avisos y silencio nocturno | 3 | S | — |
| — | Tachar la compra desde la tablet | — | M | **Ya pendiente y sin decidir** |

---

## Nivel 1: encajan ya, mucho efecto, poco coste

### 1. «Ahora importa»

**Hecho** (PR #46, 9 de diciembre de 2026): `app/ahora.py`, detalle en `docs/AHORA.md`. Al final los chips van
en `/api/hogar` (clave `importa`) y no en un `GET /api/ahora` aparte; de esta lista salieron el Tesla bajo y sin
enchufar, el lavavajillas y la lavadora terminados (`ahora.ciclos`), la luz barata a punto y la lluvia en las próximas
horas (no la del trayecto de cada uno). Copias y fuentes siguen solo en «Avisos».

Una franja en **Hoy** (y una versión mínima en el bloqueo) con chips que **solo aparecen cuando aplican**, ordenados
por las cuatro preguntas que propone el hilo del foro de Home Assistant: ¿algo va mal?, ¿viene algo?, ¿ha terminado
algo?, ¿tengo que hacer algo? Si no hay nada, la franja no ocupa sitio.

Ejemplos con datos que el panel ya tiene:

- 🍽️ / 🧺 **Lavavajillas o lavadora terminado**, si tienen sensor de potencia en `consumo:` (patrón del hilo
  «practical main tablet dashboard»: «ciclo real» solo tras X min por encima de N W, terminado al bajar de N W un rato;
  de propina, ciclos del mes).
- ⚡ **Empieza el tramo barato** en 15 min (lavavajillas o lavadora; el coche ya lo lleva el cargador).
- 🚗 **Tesla por debajo del X %** y sin enchufar al llegar a casa.
- ☔ **Lluvia a la hora del trayecto** de quien ha entrado (Open-Meteo hora a hora + el `trayecto` de cada usuario).
- 💾 **Copia atrasada** y 🔌 **fuente caída**: lo que ya sale en Avisos, en pequeño aquí.

Dónde: `app/ahora.py`, que solo lee las cachés que ya hay (`app/cache.py`) y devuelve una lista de chips con
prioridad y caducidad → `GET /api/ahora`; datos en `app/demo.py`; franja en `web/app.js` (vista Hoy) con colores por
variables CSS. Umbrales en `config.yaml` (`ahora:`).

Fuente: [Are we thinking about wall tablets the wrong way?](https://community.home-assistant.io/t/are-we-thinking-about-wall-tablets-the-wrong-way/1019690),
[My practical main tablet dashboard](https://community.home-assistant.io/t/my-practical-main-tablet-dashboard/1018681).

### 2. Pantalla nocturna y despertar por movimiento

Ya está en «Pendiente». La página puede hacerlo sola con la **API JavaScript de Fully** (objeto `fully`, solo existe
dentro de Fully Kiosk; fuera no hace nada):

- De noche, en vez de apagar, un **reloj grande y tenue** sobre fondo `#171411` con `fully.setScreenBrightness(…)` bajo.
- `fully.bind('onMotion', …)` (detección por cámara, activarla en Fully) sube el brillo y vuelve a la vista normal.
- Sin movimiento durante N min, apaga (`fully.turnScreenOff()`), salvo con la tele o un temporizador en marcha,
  como ya hace el bloqueo.

Dónde: solo `web/app.js` + claves nuevas en `pantalla:` (`noche: "23:30-7:00"`, `brillo_noche`, `apagar_tras_min`).
Detalle en `docs/TABLET.md`. Ojo: si Android apaga la pantalla por su cuenta, el movimiento ya no la enciende; el
tiempo de pantalla de Android tiene que ser mayor que el de Fully.

Fuente: [Fully Kiosk: motion detection](https://www.fully-kiosk.com/docs/en/features/motion-detection).

### 3. Fotos en el bloqueo y en los avatares

Ya está en «Pendiente».

- **Avatares:** `web/app.js` ya pinta `foto:` (`faceStyle`). Falta solo servir las imágenes: una carpeta
  `/data/fotos/` con `GET /api/fotos/avatar/{id}` (no URLs de fuera en la config).
- **Bloqueo:** fondo con una foto que cambia cada pocos minutos (fundido lento, sin tapar hora ni tiempo), y de noche
  sin fotos. El servidor baja y redimensiona; la tablet solo ve `/api/fotos/…`.
- **Decidir antes:** de dónde salen. Synology Photos (álbum compartido) era lo previsto; **Immich**, que ya corre en
  ZimaOS, tiene una API documentada de álbumes y miniaturas y puede ser más sencillo.

Fuente: idea común a Skylight, Hearth, DAKboard y Mango ([comparativa](https://mangodisplay.com/blog/best-digital-calendar/)).

### 4. Qué llevarse hoy, por persona

Al entrar con tu avatar, una tarjeta con lo que toca llevarse según **tus eventos de hoy**: reglas en `config.yaml`
del tipo `pádel → raqueta, agua, toalla`, `viaje → cargador, DNI`, más el paraguas si llueve a la hora del trayecto.
Encaja con «Más cosas por persona». Se calcula en el servidor y cambia al cambiar el calendario.

Dónde: `app/llevar.py` + `llevar:` en `config.yaml`; tarjeta en Hoy.

Fuente: [Our kitchen screen: a Pi 4 kiosk dashboard the whole family uses](https://community.home-assistant.io/t/our-kitchen-screen-a-pi-4-kiosk-dashboard-the-whole-family-uses/1034722).

### 5. Buenos días hablado

La primera vez que alguien entra por la mañana (o el primer movimiento tras la noche, con la idea 2), el Echo de la
cocina dice en una frase: temperatura y lluvia, el primer evento, las horas baratas de luz y si hoy hay F1 o partido.

Dónde: `app/cocina.py` ya habla con `notify.alexa_media`; solo un texto nuevo y una vez al día.
**Decidir antes:** CLAUDE.md fija que el Echo solo dice avisos de cocina y temporizadores; esto añade un texto.

### 6. QR de la wifi de invitados

**Hecho** (PR #46, 9 de diciembre de 2026): `app/wifi.py`, detalle en `docs/WIFI.md`. La red de invitados de
UniFi va abierta y con portal cautivo de contraseña fija, así que el QR solo conecta (`WIFI:T:nopass`) y la tarjeta
enseña la contraseña del portal (`WIFI_INVITADOS_PORTAL`). Solo en Casa, no en el bloqueo.

En Casa (y opcional en el bloqueo), un QR con la red de invitados para escanearlo con la cámara. Se genera en el
servidor (formato `WIFI:T:WPA;S:…;P:…;;`) a partir de una variable de Portainer, para que la clave no esté en
`config.yaml`.

---

## Nivel 2: lo que distingue a los comerciales

### 7. Captura mágica

Lo que vende Skylight (Magic Import / Sidekick): **foto de una circular, una invitación, un ticket o una receta** →
propuesta de eventos, cosas para la compra o platos, que alguien **revisa antes de guardar**.

Encaje con lo que ya hay:

- Captura desde el iPhone con un **Atajo**, igual que Recordatorios: `POST /api/captura` con la imagen y `PANEL_TOKEN`.
- El servidor pide a un modelo con visión (p. ej. Claude, `claude-sonnet-5-5`) un JSON con eventos, compras y platos.
- En Tareas, una bandeja «Para revisar»: aceptar o descartar. Lo aceptado no se escribe en Apple: igual que el menú,
  las compras se pasan a «Compra» y el Atajo las recoge (`/api/recordatorios/recoger`); los eventos, como enlace
  `.ics` para abrir en el iPhone.

**Decidir antes:** manda imágenes a un servicio externo y necesita una clave nueva (`ANTHROPIC_API_KEY` en Portainer).

Fuente: [comparativa de calendarios familiares (Nori)](https://heynori.com/article/family-operations-system/best-digital-smart-family-calendars-with-displays).

### 8. Modo cocina paso a paso

Tocar un plato del menú de hoy abre la receta de `app/recetario.yaml` **a pantalla completa, un paso por pantalla**
(como las rutinas de Hearth), con letra grande para leerla de lejos:

- Si un paso dice «25 min», botón para crear ese temporizador (los de `app/cocina.py`).
- Mientras está abierto, la pantalla no se bloquea ni baja el brillo.
- Cantidades para 2 (ya están así), con un selector para más comensales.

Mealie sería la alternativa si algún día el recetario crece mucho, pero hoy el menú sale de los planes nutricionales
(`app/planes.yaml`) y no conviene cambiar de fuente.

### 9. Mantenimiento de la casa

La versión adulta de las «tareas» de Skylight y Grocy: cosas que se repiten cada N días o meses y se olvidan:
descalcificar la cafetera, filtro de la campana, filtro del Daikin, purgar radiadores, revisión del Tesla, cambiar el
agua del humidificador… Cada una con su próxima fecha, quién la hizo la última vez y un botón «Hecho» (con la persona
que ha entrado, como las notas). Lo vencido sale en «Ahora importa».

Dónde: `app/mantenimiento.py`, lista en `config.yaml`, estado en `/data/mantenimiento.json`; sección en Tareas.

Fuente: [Grocy](https://grocy.info/) (chores) y Skylight Calendar Plus.

### 10. «Sonando ahora» automático

Cuando el Echo de la cocina empieza a sonar, una tarjeta grande con carátula y controles en Hoy (o en el bloqueo);
al parar, desaparece. Reutiliza los datos de la música de Casa.

Fuente: comentario de mirekmal en el hilo del foro de Home Assistant (idea 1).

### 11. Aviso de timbre o de puerta

Si hay timbre o sensor de puerta en Home Assistant: ventana con la imagen o el aviso, una X grande y cierre solo a
los 2 min; el Echo lo anuncia con un pequeño retraso para no pisar la música.

Fuente: hilo «Pi 4 kitchen screen» (idea 4).

### 12. Cuentas atrás

Cumpleaños, aniversario, próximo viaje, vacaciones: «faltan 12 días» en Hoy. Desde una lista en `config.yaml` o
desde eventos del calendario con una palabra clave.

---

## Nivel 3: calidad técnica

### 13. Arranque sin servidor

Si ZimaOS reinicia, Fully enseña un error. Una página de espera, con un **service worker** que guarda el shell
(`index.html`, `app.js`, `styles.css`, fuentes), dice «Conectando…» y reintenta cada 3 s; entra sola cuando
`/api/salud` contesta.

Fuente: hilo «Pi 4 kitchen screen».

### 14. Avisos al momento (SSE)

`GET /api/eventos` con Server-Sent Events para lo que tiene prisa (fin de temporizador, fogón olvidado, notas
nuevas, timbre), en vez de esperar al siguiente sondeo. FastAPI lo hace con `StreamingResponse`; el resto sigue igual.

### 15. Toque o desplazamiento en la tablet

En las listas largas (canales, compra, recetas), distinguir tocar de desplazar con *pointer events* y un umbral de
unos px, para que un dedo que arrastra no abra el elemento.

Fuente: hilo «Pi 4 kitchen screen».

### 16. Presupuesto de avisos

Cuantos más avisos hay, menos se miran. Un límite por hora para el Echo y silencio de noche (salvo fogón olvidado),
centralizado en un sitio para que cada módulo nuevo no decida por su cuenta.

Fuente: comentario de biggiebytes en el hilo del foro de Home Assistant (idea 1).

---

## Referencia: qué hacen los comerciales

| Producto | Lo que mejor hace | Precio orientativo |
|---|---|---|
| Skylight Calendar 2 | Perfiles por color, tareas con recompensas, menú semanal, Magic Import / Sidekick | ~600 $ + 79 $/año (Plus) |
| Hearth Display | 27″ vertical, rutinas visuales paso a paso, recompensas, menú | 400–700 $ + suscripción |
| DAKboard | El más personalizable; funciona en tu propio hardware | Software + pantallas desde ~600 $ |
| Cozyla Calendar Plus 2 | Android abierto (apps propias), CalDAV en ambos sentidos, sin suscripción obligatoria | ~200–350 $ |

Los precios salen de comparativas escritas por competidores (Mango, Nori, DAKboard): tómalos como orientación.

## Fuentes

- [Are we thinking about wall tablets the wrong way? (foro de Home Assistant)](https://community.home-assistant.io/t/are-we-thinking-about-wall-tablets-the-wrong-way/1019690)
- [Our kitchen screen: a Pi 4 kiosk dashboard the whole family uses (foro de Home Assistant)](https://community.home-assistant.io/t/our-kitchen-screen-a-pi-4-kiosk-dashboard-the-whole-family-uses/1034722)
- [My practical main tablet dashboard (foro de Home Assistant)](https://community.home-assistant.io/t/my-practical-main-tablet-dashboard/1018681)
- [Best Digital Calendars in 2026 (Mango Display)](https://mangodisplay.com/blog/best-digital-calendar/)
- [Best digital smart family calendars with displays (Nori)](https://heynori.com/article/family-operations-system/best-digital-smart-family-calendars-with-displays)
- [DAKboard vs Skylight](https://dakboard.com/c/comparisons/dakboard-vs-skylight/) · [DAKboard vs Hearth](https://dakboard.com/c/comparisons/dakboard-vs-hearth/)
- [Fully Kiosk: motion detection](https://www.fully-kiosk.com/docs/en/features/motion-detection) · [todas las funciones](https://www.fully-kiosk.com/docs/en/features/all)
- [Tandoor vs Mealie vs KitchenOwl (Cooklang)](https://cooklang.org/blog/42-tandoor-vs-mealie-vs-kitchenowl/) · [Grocy](https://grocy.info/)
