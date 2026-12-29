# Home Assistant: lo que necesita el panel

El panel lee de Home Assistant con un token de larga duración. Todo lo que aparece aquí se configura en HA; el
panel solo necesita saber el nombre de cada entidad (`config/config.yaml`).

## Usuario y token

1. Ajustes → Personas → Usuarios → **Añadir usuario** `panel-cocina`, sin administrador.
2. Inicia sesión con él, ve a Perfil → Seguridad → **Tokens de acceso de larga duración** y crea uno.
3. Pégalo en `.env` como `HA_TOKEN=…`.

## Calendario de Apple («RIM Y PABLO»)

Integración **CalDAV** (Ajustes → Dispositivos y servicios → Añadir integración → CalDAV):

- URL: `https://caldav.icloud.com`
- Usuario: el Apple ID
- Contraseña: una **contraseña específica de app** (appleid.apple.com → Inicio de sesión y seguridad), nunca la del Apple ID.

Crea una entidad por calendario. Busca la del compartido (algo como `calendar.rim_y_pablo`) y ponla en
`calendario.entidad`.

## Lista de la compra y tareas

No pasan por Home Assistant: los Recordatorios de Apple no se pueden leer desde un servidor. Los envía un Atajo del
iPhone directamente al panel. Ver [RECORDATORIOS.md](RECORDATORIOS.md).

## Tesla

Cualquiera de las integraciones del coche sirve (Tesla Fleet, Teslemetry, Tessie…). Los nombres de las entidades
cambian según la integración y el nombre del coche: míralos en Ajustes → Dispositivos → el coche, y cópialos en
`coche.entidades`. Lo que no exista, déjalo vacío.

| Clave | Qué espera |
|---|---|
| `bateria` | % de batería |
| `autonomia` | km |
| `cargando` | `on`/`charging` mientras carga |
| `enchufado` | `on` si el cable está conectado |
| `potencia_carga` | kW (o W, se convierte) |
| `limite_carga` | % del límite de carga |
| `cuentakilometros` | km |
| `ruedas` | presión de cada rueda |

## Trayectos al trabajo

Integración **Waze Travel Time**, una por persona: origen casa, destino su trabajo. Cada una crea un sensor en minutos
(p. ej. `sensor.trayecto_pablo`), que va en `usuarios[].trayecto`. El panel enseña los minutos y la ruta.

En **Hoy** la tarjeta «Al trabajo» sale solo de lunes a viernes, sin contar los festivos de Madrid, de 5:00 a 14:00. El
resto del tiempo, en su sitio está lo próximo del menú (la comida, la cena o la comida de mañana). En **Energía** los
trayectos de los dos están siempre. La franja se cambia en config.yaml:

```yaml
pantalla:
  trayecto: "5:00-14:00"   # o «siempre», para que no se quite nunca
```

## Calefacción y temperaturas (vista Casa)

Integración **Netatmo**: el termostato (la caldera) y cada válvula salen como un `climate.*` por habitación. Van en
`casa → calefaccion` de config.yaml (`termostato` y `valvulas`); las estancias sin válvula, con un sensor de
temperatura en `casa → temperaturas`.

Con `valvulas: auto` no hay que escribir las válvulas: el panel lee todos los estados de HA y coge cada `climate.*`
con los presets propios de Netatmo (`schedule` y `frost_guard`), con el nombre que tiene en HA, menos el termostato y
los aires. Una habitación nueva en Netatmo aparece sola. Para ajustar alguna, se escribe en la lista junto a `auto`
(las escritas van primero y mandan):

```yaml
valvulas: [auto, {entidad: climate.ninos, icono: 🦄, humedad: sensor.ninos_humedad}]
```

La columna de calefacción enseña una tarjeta por habitación (termostato y válvulas):

| Parte | De dónde sale |
| --- | --- |
| Temperatura y consigna de ahora | atributos `current_temperature` y `temperature` del climate |
| Humedad (opcional) | `humedad: sensor.x` en la válvula, o `humedad_termostato` para el termostato |
| Gráfica de hoy | historial de HA (`/api/history/period`, con atributos, por `last_updated`), de 10 en 10 minutos; la consigna, discontinua, y ayer entero en una línea tenue |
| Franja bajo la gráfica | cuándo ha calentado (`hvac_action: heating`), más intensa cuanto más abre la válvula (`heating_power_request`) |
| «Vs. ayer» | diferencia con ayer a esta misma hora, y de la media de las 00:00 a ahora frente a la de ayer en ese tramo |
| Pausa / Reanudar | Termostato: `climate.set_hvac_mode` off. Válvulas de Netatmo (en HA no tienen off): consigna al mínimo (7 °C, manual). Reanudar: modo auto, el programa |
| Boost | `climate.set_preset_mode` boost en esa habitación; tocarlo otra vez vuelve al programa (auto). Solo si `boost` está en `presets` |

Arriba quedan los modos de toda la casa (Programa, Fuera, Antihielo). La tarjeta «Temperaturas» pone las estancias
de dentro en una escala común y las de fuera (terraza, jardín, balcón, patio, exterior… por el nombre, o
`exterior: true|false` en el sensor) aparte, con la suya, para que el frío de la terraza no aplaste las de dentro:
barra clara del mínimo al máximo de las últimas 24 h, parte oscura donde ha estado la mitad del tiempo (cuartiles) y
el punto, ahora (azul por debajo de 18 °C, terracota por encima). Tocar una estancia
enseña su mínima, media y máxima, y en las que tienen válvula, «Ver ›» lleva a su tarjeta. Un sensor de una estancia
que ya tiene válvula no se repite: se reconoce por el nombre («Habitación entrada» = «H. Entrada» = «Entrada») o se
indica con `valvula: climate.x` en el sensor de `temperaturas`. Si Netatmo llama a la habitación de otra forma
(«Dormitorio secundario» frente al sensor «H. Rim»), o se pone `valvula:` en el sensor, o se renombra la válvula
(`valvulas: [auto, {entidad: climate.x, nombre: H. Rim}]`) y ya coinciden.

En las gráficas, un corte de Netatmo de menos de una hora («unavailable») o un estado sin temperatura o sin consigna
no rompe las líneas: sigue valiendo el último valor. Solo se ve el hueco si el corte dura más, y la consigna solo
desaparece con la habitación apagada. El historial se pide a HA cada 5 minutos (`GET /api/casa/historial`). El icono de cada
estancia sale de su nombre; se cambia con `icono:`.

## Luz de la cocina y ventilación (vista Casa)

Encima de la música, una tarjeta tiene un botón por cada elemento de `casa → interruptores`, en el orden en que se
escriben. Sin esa lista, la tarjeta no sale.

```yaml
casa:
  interruptores:
    - {entidad: light.cocina, nombre: Luz de la cocina, icono: 💡}
    - {entidad: switch.ventilacion_forzada, nombre: Ventilación forzada, icono: 🌀}
```

Admite `light`, `switch`, `fan` e `input_boolean`, y solo los enciende o los apaga. El nombre exacto de cada entidad
está en HA (Herramientas para desarrolladores → Estados). Si el botón dice «no está en Home Assistant», el nombre de
config.yaml está mal; «no responde» es que el aparato está sin conexión. Tras cambiar config.yaml, reinicia el contenedor.

## Consumo de la casa

Pon los **mismos sensores que el panel de Energía** de HA (Ajustes → Paneles → Energía → «Consumo de la red
eléctrica»): así el panel da los mismos kWh. Si son varios, van en lista y se suman.

En casa son dos, porque el cargador no pasa por el Shelly del cuadro:

| | Potencia (W) → `potencia_total` | Energía (kWh) → `energia_total` |
|---|---|---|
| Shelly (la casa sin el cargador) | su sensor de potencia | su sensor de energía |
| V2C Trydan (el coche) | `charge_power` | `charge_energy` |

El `charge_energy` del Trydan vuelve a cero en cada carga; el panel no lo cuenta como consumo negativo. Ojo con el
`house_power` del Trydan: no incluye la carga del coche, así que solo no da el total.

Si no hay `energia_total`, «Hoy, hora a hora» se calcula integrando el historial de la potencia (el recorder de HA
tiene que guardar esos sensores, como hace por defecto). La potencia de carga también puede ir en `aparatos`.

## Precio de la luz y tiempo

No pasan por Home Assistant: el panel pide el PVPC a Red Eléctrica y el tiempo a Open-Meteo, las dos sin clave.
