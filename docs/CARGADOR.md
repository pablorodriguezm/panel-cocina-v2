# Cargador V2C Trydan

Con el coche enchufado, el panel carga el Tesla en el tramo que enseña «Mejores horas» (vista Energía): pausa el
cargador fuera del tramo y lo reanuda al empezar. Código en `app/cargador.py`.

## Cómo habla con el cargador

1. **Directo al Trydan** (`cargador.ip`, 192.168.1.227): su API local, sin clave, la misma que usa la integración de
   Home Assistant por dentro.
   - `GET http://192.168.1.227/RealTimeData` → `ChargeState` (0 sin coche, 1 conectado, 2 cargando) y `Paused`.
   - `GET http://192.168.1.227/write/Paused=1` pausa; `Paused=0` reanuda.
   - Si está bloqueado (`Locked: 1`, «Bloquear EVSE»), no carga aunque no esté en pausa: al reanudar, el panel
     también lo desbloquea con `/write/Locked=0`. Para esperar solo pausa: nunca lo bloquea.
     En casa, el Trydan se bloquea solo al desconectar el cable, para que nadie más pueda cargar: el bloqueo vuelve
     en cuanto se desenchufa el coche.
2. **Respaldo por Home Assistant** (`cargador.pausa`): si el Trydan no contesta, el interruptor «Pausar sesión» de la
   integración V2C (y, si está bloqueado, apaga «Bloquear EVSE», `cargador.bloqueo`). Sale un aviso («El Trydan no
   contesta en la red…»).

La batería y el límite de carga del Tesla siguen viniendo de Home Assistant: sin ellos, el tramo es de 4 h fijas.
La IP tiene que estar fija (reserva DHCP en el router).

## Solo con el Tesla

En automático, el panel solo actúa si lo enchufado es el Tesla en casa:

- `coche.entidades.ubicacion` (el `device_tracker` del Tesla) en `home`, y
- `coche.entidades.enchufado` (el cable según el propio Tesla) encendido.

Si no consta (otro coche, o el Tesla fuera o sin datos), no toca nada: ni pausa ni desbloquea, y el Trydan sigue
bloqueado. «Cargar ya» sí vale para cualquier coche, porque lo pulsa alguien: es el puente para una visita con el
Tesla fuera de casa. En ese caso el botón se llama «Cargar este coche», sale también en «Manual» y desbloquea el
Trydan; vale hasta desenchufar. Una vez confirmado, vale hasta
desenchufar: el Tesla dormido puede dejar de dar datos a mitad de la noche. Sin ninguna de esas dos entidades en
`config.yaml`, se da por hecho que es el Tesla.

## Qué hace

| Situación | Cargador |
|---|---|
| Enchufado, el tramo aún no ha empezado | En pausa. El tramo se recalcula hasta que empieza (a las 20:30 sale el precio de mañana y puede haber uno mejor). |
| Dentro del tramo (hasta su final + `margen_min`) | Sin pausa. El tramo queda fijo. Si se configura `despertar`, enciende la carga del Tesla. |
| Acaba el tramo y aún le falta | Busca el siguiente tramo barato (puede ser el de ahora mismo). |
| Sin tramo barato (tarde, sin el precio de mañana) | En pausa, esperando. |
| Batería en su límite | En pausa. |
| Desenchufado | Quita la pausa que haya puesto él y olvida el plan y «Cargar ya». Si el panel se cae, el coche carga como siempre. |
| Sensor sin datos | No toca nada. |
| Enchufado, pero no consta que sea el Tesla en casa | No toca nada («No consta que sea el Tesla»). |

El tramo es el mismo de «Mejores horas»: lo que le falta a la batería hasta su límite (75 kWh, eficiencia 0,9), a
7 kW en valle y 4,5 kW en llano y punta, y solo si sale por debajo de la media del día.

Solo manda una orden cuando cambia lo que quiere. Si alguien pausa o reanuda desde la app de V2C, el panel lo respeta
hasta el siguiente cambio (empieza o acaba el tramo, o se desenchufa).

## Botones (en «Mejores horas», fila 🔌)

- **Cargar ya:** carga sin esperar al tramo, hasta desenchufar. «Esperar al tramo» lo deshace.
- **Manual:** el panel deja de tocar el cargador (y quita la pausa que hubiera puesto). «Automático» lo devuelve.

`POST /api/cargador` con `{"modo": "automatico" | "cargar_ya" | "manual"}`. El estado se guarda en
`/data/cargador.json` y sobrevive a un reinicio.

## Configuración

```yaml
cargador:
  nombre: V2C Trydan
  ip: 192.168.1.227                             # directo (API local del Trydan)
  pausa: switch.evse_192_168_1_227_pausar_sesion        # respaldo: «Pausar sesión» de la integración V2C, encendido = en pausa
  conectado: binary_sensor.evse_192_168_1_227_conectado # respaldo; sin él, coche.entidades.enchufado
  bloqueo: switch.evse_192_168_1_227_bloquear_evse      # respaldo: «Bloquear EVSE»
  margen_min: 10
  # despertar: switch.tesla_charge              # opcional
```

Sin `ip` ni `pausa` no hace nada; con solo `ip`, no hay respaldo. Los nombres de entidad, en Home Assistant → Ajustes → Dispositivos → V2C Trydan.

## Problemas

| Síntoma | Causa probable |
|---|---|
| Aviso «El panel no puede programar el cargador» | Ni el Trydan ni Home Assistant contestan. Mira `/api/salud` → `cargador`. |
| Aviso «El Trydan no contesta en la red» | El Trydan cambió de IP o se quedó sin wifi. Funciona por HA mientras tanto. Prueba `curl http://192.168.1.227/RealTimeData` desde ZimaOS. |
| Pone «bloqueado» en «Mejores horas» | «Bloquear EVSE» activado (desde la app de V2C o HA) | El panel lo desbloquea al empezar el tramo o con «Cargar ya». En «Manual» no lo toca. |
| «No consta que sea el Tesla» con el Tesla enchufado | El `device_tracker` no está en `home` (zona de casa en HA demasiado pequeña) o el sensor del cable del Tesla no ha cambiado aún | Revisar las dos entidades en HA; el coche refresca cada 2 min. «Cargar ya» mientras tanto. |
| El panel no sabe la batería del Tesla y calcula 4 h fijas | `coche:` o `entidades:` repetido en `config.yaml` (solo vale el último bloque) o entidades con otro nombre | Sale en Avisos; `/api/salud` → `coche_datos` dice qué llega y qué no existe |
| Se reanuda pero el Tesla no carga | El coche se durmió durante la pausa: configura `despertar` con el interruptor de carga del Tesla. |
| Pone «Sin datos del cargador» | El sensor `conectado` (o el del coche) está `unavailable`. |
