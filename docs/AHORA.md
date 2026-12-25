# «Ahora importa»

Una franja de chips en **Hoy** (debajo de la hora y de «Lo próximo») y en el **bloqueo** (debajo del tiempo) con lo
que pide atención en este momento. Solo sale lo que aplica: sin nada, la franja no ocupa sitio.

Sigue las cuatro preguntas de los paneles de pared que se usan de verdad: ¿algo va mal?, ¿ha terminado algo?, ¿viene
algo? Por eso cada chip tiene un color:

| Color | Tipo | Chips |
|---|---|---|
| Rojo | Algo va mal | 🔋 «Tesla al 22 % y sin enchufar» |
| Verde | Algo ha terminado | 🍽️ «Lavavajillas terminado, hace 12 min» |
| Ámbar | Algo está a punto | ⚡ «Luz barata en 10 min para lavavajillas y lavadora: 14:00–16:00» · ☔ «Lluvia a las 18:00 (70 %): paraguas» · 🔧 «Filtro de la campana: toca hoy» |

Mientras un chip está vigente sale **siempre**, en Hoy y en el bloqueo, con el texto entero (baja de línea si no cabe;
nada se corta con «…»). Con avisos, el reloj del bloqueo se encoge para que quepan sin tapar los avatares.

Tocar un chip **no lo quita**: abre la lista de «Ahora importa», la misma que la campana **Avisos** de la barra, que
sale en cualquier vista mientras haya algo (en ámbar si solo hay «Ahora importa»; en rojo si hay avisos de
mantenimiento, que van debajo, en «Para revisar»). En la lista, cada chip tiene sus botones:

- **Ver en Energía / Ver el tiempo**, si tiene una vista con más detalle (no en el bloqueo, donde no ha entrado nadie).
- **Ya lo he visto**, solo en los de «ha terminado»: lo quita para todos. Si nadie lo hace, se van solos a las 3 horas
  (o al abrir la puerta, con Home Connect).

Los demás («termina a las…», luz barata, lluvia, coche, mantenimiento) no se pueden quitar: se van cuando dejan de aplicar.

## Cuándo sale cada uno

- **Coche:** batería por debajo de `coche_bajo` (30 %), el coche dice que **no** está enchufado y no se sabe que esté
  fuera de casa. Con el Tesla dormido (sin dato de enchufado) no sale.
- **Luz barata:** desde `tramo_aviso_min` (15) minutos antes de que empiece el tramo de «Mejores horas» del
  lavavajillas o la lavadora hasta 15 minutos después. El del coche no, que ya lo programa el cargador. Si los dos
  tramos empiezan a la vez, van en un solo chip.
- **Lluvia:** la primera hora de las próximas `lluvia.horas` (12) con probabilidad de al menos `lluvia.umbral` (60 %).
- **Mantenimiento:** lo de la tarjeta de Tareas que ya toca, hasta que se hace o se pospone
  ([MANTENIMIENTO.md](MANTENIMIENTO.md)). Varias cosas van en un solo chip.
- **Electrodomésticos Bosch:** con Home Connect, «termina a las…», «ha terminado» (hasta abrir la puerta), «el horno
  ya está a 180°» y los errores, con el estado exacto del aparato ([BOSCH.md](BOSCH.md)). Un aparato que va por Home
  Connect no usa su potencia de `ciclos`, salvo si Home Assistant no contesta.
- **Terminado:** los aparatos de `ahora.ciclos`, con un sensor de potencia en W en Home Assistant (un enchufe Shelly
  o el circuito del cuadro). El servidor los lee cada 30 s:
  - en marcha por encima de `umbral_w` (10 W);
  - solo cuenta como ciclo si ha estado en marcha `minimo_min` (10) minutos en total: un piloto o un pico no avisan;
  - terminado tras `pausa_min` (15) minutos seguidos por debajo del umbral. El lavavajillas tiene pausas largas a 0 W
    durante el secado: con menos de 15 min avisaría a mitad. La lavadora, con 5 suele bastar.

  El seguimiento vive en memoria: si el contenedor se reinicia a mitad de un ciclo, ese ciclo no avisa.

## Configuración

Todo es opcional (`config/config.example.yaml`). Sin la sección `ahora:` salen coche, luz y lluvia con los valores de
arriba; 0 quita cada uno. Los aparatos de `ciclos` no tienen valor por defecto.

```yaml
ahora:
  coche_bajo: 30
  tramo_aviso_min: 15
  lluvia: {umbral: 60, horas: 12}
  terminado_dura_h: 3
  ciclos:
    - {entidad: sensor.lavavajillas_potencia, nombre: Lavavajillas, emoji: "🍽️"}
    - {entidad: sensor.lavadora_potencia, nombre: Lavadora, emoji: "🧺", pausa_min: 5}
```

## Por dentro

- `app/ahora.py`: cada chip sale de una función con los datos que ya tiene el panel (luz, coche, tiempo) y de
  `Cycles`, que sigue la potencia de los aparatos. Solo lee de Home Assistant, nunca le da órdenes.
- Llegan a la tablet en `GET /api/hogar` (clave `importa`), cada minuto como el resto, con `quitable` en los que se
  pueden dar por vistos. `POST /api/ahora/visto {id}` quita un «terminado».
- `/api/salud` → `ahora_ciclos`: aparatos configurados, los que están en marcha y el último error al leerlos.
- En la demo (`PANEL_DEMO=1`) sale un «Lavavajillas terminado» de mentira.

## Problemas

| Qué pasa | Por qué | Qué hacer |
|---|---|---|
| «Terminado» a mitad de ciclo | Una pausa del programa es más larga que `pausa_min` | Subir `pausa_min` de ese aparato |
| No avisa nunca | El sensor no está en W, o el ciclo no llega a `minimo_min` | Mirar `ahora_ciclos` en `/api/salud` y el sensor en HA |
| Avisa sin haberlo puesto | El aparato tira más de `umbral_w` en espera | Subir `umbral_w` |
