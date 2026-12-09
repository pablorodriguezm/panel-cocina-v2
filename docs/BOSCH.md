# Electrodomésticos Bosch (Home Connect)

El lavavajillas, la lavadora y el horno tienen wifi y están en Home Assistant con la integración **Home Connect**.
El panel los lee de ahí (nunca les da órdenes) y sabe su estado exacto, sin adivinarlo por la potencia.

| Ficha | |
|---|---|
| Código | `app/bosch.py` |
| Fuente | Integración Home Connect de Home Assistant |
| Cada cuánto | 30 s; vuelve a buscar los aparatos cada hora |
| Configuración | Ninguna: los descubre solo (`bosch: false` en `config.yaml` lo apaga) |
| Escribe | Nada. Solo el anuncio del Echo al precalentar el horno |

## Qué enseña

En **«Ahora importa»** (Hoy y el bloqueo, `docs/AHORA.md`):

| Chip | Cuándo | Se quita |
|---|---|---|
| 🍽️ «Lavavajillas: termina a las 14:35 (faltan 25 min)» (ámbar) | En marcha, con hora de fin | Al terminar, o tocándolo |
| «Lavadora programada: termina a las 7:10» (ámbar) | Con inicio diferido | Al empezar |
| 🔥 «Horno encendido, a 180° · acaba a las 14:00» (ámbar) | Horno en marcha | Al apagarlo |
| 🔥 «Horno: ya está a 180°» (verde) | Ha terminado de precalentar; **el Echo lo anuncia** una vez | Al apagar el horno |
| «Lavavajillas: ha terminado, hace 7 min» (verde) | Programa terminado | Al **abrir la puerta** (el aparato pasa a «listo»), tocándolo o a las 4 h |
| «Lavadora: error…» / «necesita que hagas algo» (rojo) | Estado de error o de acción necesaria | Cuando el aparato sale de ese estado |

En **Avisos** (la campana de la barra): los avisos del aparato que estén activos, con el nombre que les da Home
Assistant: «Lavavajillas: Sal casi agotada», «Abrillantador casi agotado», «Lavadora: Nivel bajo de i-DOS 1»…

**Horno olvidado** (`docs/COCINA.md`): con el horno en Home Connect, el aviso sabe si es el horno o la placa
(«El horno lleva 1 h encendido») y cuenta el horno encendido aunque el circuito del Shelly no llegue a la media.

Un aparato que va por Home Connect ya no usa su sensor de potencia de `ahora.ciclos` para el «terminado». La potencia
queda de reserva: si Home Assistant no contesta, vuelve a avisar por la potencia.

## Puesta en marcha en Home Assistant

1. La integración **Home Connect** configurada, con los tres aparatos.
2. **Activar los avisos** (vienen desactivados): Ajustes → Dispositivos → cada aparato → entidades ocultas o
   desactivadas → activar las de evento que interesen: *Programa terminado*, *Precalentamiento terminado* (horno),
   *Sal casi agotada* y *Abrillantador casi agotado* (lavavajillas), *Nivel bajo de i-DOS* (lavadora)…
   El estado de funcionamiento, la hora de finalización y la temperatura del horno ya vienen activados.
3. Reiniciar el panel (o esperar una hora) para que los encuentre. En `/api/salud` → `bosch` sale lo encontrado.

## Por dentro

- **Descubrir:** por el websocket de Home Assistant (`config/entity_registry/list_for_display`) el panel sabe de cada
  entidad su integración, su aparato y su clave («operation_state», «program_finish_time», «door»,
  «oven_current_cavity_temperature», «salt_nearly_empty»…), que no dependen del idioma. Si el websocket no va, por la
  forma de los estados: el estado de funcionamiento es el único sensor con «delayedstart» y «finished» entre sus
  opciones, y los avisos tienen las opciones «present», «off» y «confirmed»; el aparato de cada uno sale del principio
  del nombre («Lavavajillas …»).
- **Nombre y tipo:** el nombre del aparato en Home Assistant; el tipo (y el emoji) por el nombre o, si no lo dice, por
  sus entidades (temperatura del horno → horno; sal → lavavajillas; i-DOS → lavadora).
- **Estados:** «inactive», «ready», «delayedstart», «run», «pause», «actionrequired», «finished», «error»,
  «aborting» (los antiguos «BSH.Common.EnumType.OperationState.Run» se leen igual).
- **Avisos:** un evento está activo con el estado «present». «Programa terminado» y «Precalentamiento terminado» los
  usa el panel para los chips; «Programa cancelado», alarmas y botones favoritos no se enseñan.
- En la demo (`PANEL_DEMO=1`) hay un lavavajillas en marcha que pide sal y un horno a 180°.

## Problemas

| Síntoma | Causa | Solución |
|---|---|---|
| No sale ningún chip de Bosch | No ha encontrado los aparatos | `/api/salud` → `bosch`: `aparatos` vacío y `error`. Revisar la integración en HA |
| No avisa de la sal ni del precalentado | Esos avisos vienen desactivados en HA | Activar las entidades de evento (paso 2) |
| `bosch.modo` es «estados» | El websocket no deja leer el registro (usuario sin permisos) | Funciona igual; si algún aparato falta, revisar que sus nombres empiecen igual |
| Sale dos veces «terminado» (potencia y Home Connect) | El nombre del aparato en `ahora.ciclos` no dice qué es | Llamarlo «Lavavajillas», «Lavadora»… en `ciclos` |
