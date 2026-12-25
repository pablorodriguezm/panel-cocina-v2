# Mantenimiento de la casa

En **Tareas**, debajo de la Compra, la tarjeta **🔧 Mantenimiento** lleva lo que se repite cada tantos meses y se olvida:
el filtro de la campana, los del aire, la revisión de la caldera… Todo se hace desde el panel (tablet o móvil): no hay
nada que poner en config.yaml.

## Lista de partida

La primera vez que arranca, el panel pone la lista de `app/mantenimiento.yaml`, hecha con los aparatos de la casa:

| Qué | Cada | De dónde sale |
|---|---|---|
| Filtro de la campana (metálico) | 1 mes | Bosch y Siemens |
| Limpiar el lavavajillas (limpiamáquinas) | 2 meses | [Bosch](https://www.bosch-home.es/servicio-oficial/garantias-y-asistencia/limpiar-tu-lavavajillas): de 6 a 12 semanas |
| Limpiar la lavadora (tambor) | 3 meses | [Bosch](https://www.bosch-home.com/mt/service/get-support/clean-the-washing-machine-drum) |
| Filtros del aire | 6 meses | [Guía de Daikin para los ADEA](https://manualshive.com/en/manual/daikin/adea35a2veb/3707956?page=7) |
| Diferenciales del cuadro | 6 meses | Schneider, en un sitio limpio y seco |
| Desagüe de la lavadora (filtro) | 6 meses | Estimación |
| Copias de seguridad ([COPIAS.md](COPIAS.md)) | 6 meses | Estimación |
| Tesla: rotar los neumáticos | 1 año | [Tesla](https://www.tesla.com/ownersmanual/modely/en_eu/GUID-E95DAAD9-646E-4249-9930-B109ED7B1D91.html): cada 10.000 km. El año es una estimación |
| Tesla: filtro del habitáculo | 2 años | [Tesla](https://www.tesla.com/es_es/support/vehicle-maintenance) |
| Tesla: líquido de frenos | 4 años | Tesla: comprobarlo |
| Tesla: pasar la ITV | 2 años | RD 920/2017: la primera, a los 4 años de matricularlo; cada 2 hasta que cumple 10 y después cada año |
| Purgar los radiadores | 1 año | Estimación, antes de encender la calefacción |
| Revisión de la caldera | 2 años | [RITE](https://boe.es/buscar/pdf/2007/BOE-A-2007-15820-consolidado.pdf), IT 3.3: el mínimo en viviendas |
| Revisión del aire por un técnico | 4 años | RITE, IT 3.3: el mínimo en viviendas hasta 12 kW |

Las **fechas son estimadas**, repartidas para que no toque todo a la vez, menos las de la caldera y el Tesla, que salen de
su última revisión y de su matriculación. La ficha lo dice («Fecha estimada») hasta que se cambia o se da por hecha.

Después manda lo que se cambie desde el panel. Lo que se quita no vuelve, y cambiar el fichero ya no hace nada. No están
la inspección del gas, que avisa la distribuidora cada 5 años, ni las pilas de Netatmo, que avisa Netatmo.

## Uso

| Qué | Cómo |
|---|---|
| Añadir | «＋ Añadir» → el nombre (o tocar una de las ideas) → cada cuánto → cuándo toca la próxima vez → «Guardar» |
| Cuándo toca | La lista va por fecha. «hoy» en ámbar y lo pasado («hace 3 días») en rojo |
| Darlo por hecho | «Hecho» en la lista, cuando ya toca, o «Hecho hoy» en su ficha en cualquier momento. Apunta quién había entrado y cuenta la próxima **desde hoy**, no desde la fecha en que tocaba |
| Si ha sido sin querer | Tras «Hecho» sale su ficha con «Deshacer «Hecho»», que vuelve a la fecha de antes. Se puede deshacer durante una semana |
| Dejarlo para luego | «Una semana más», en la ficha de lo que toca en los próximos 7 días o ya ha pasado |
| Cambiar o quitar | En la ficha (tocando su nombre). Quitar pide un segundo toque |

La ficha enseña también de dónde sale el plazo, en las cosas de la lista de partida.

## Aviso

El día que toca, y mientras no se haga o se posponga, sale un chip ámbar en **«Ahora importa»** (Hoy y el bloqueo):
«🔧 Filtro de la campana: toca hoy». Si hay varias cosas, un solo chip con todas. Desde la lista de la campana, «Ver en
Tareas». No lo anuncia el Echo.

## Dónde se guarda

En el servidor, en `mantenimiento.json` de la carpeta de datos del panel (`/data` en el contenedor): sigue tras una
actualización y entra en la copia de seguridad nocturna ([COPIAS.md](COPIAS.md)). Como mucho 60 cosas, con las 20 últimas
veces de cada una.

## API

| Llamada | Qué hace |
|---|---|
| `GET /api/mantenimiento` | Las cosas por fecha: `id`, `nombre`, `cada`, `unidad` (`semanas` o `meses`), `proxima` y `hechos` |
| `POST /api/mantenimiento` `{nombre, cada, unidad, proxima}` | Añade una. Sin `proxima`, dentro de un intervalo desde hoy |
| `PUT /api/mantenimiento/{id}` | La cambia, con los mismos campos; lo ya hecho se queda |
| `DELETE /api/mantenimiento/{id}` | La quita |
| `POST /api/mantenimiento/{id}/hecho` `{usuario}` | Hecho hoy |
| `POST /api/mantenimiento/{id}/deshacer` | Quita la última vez y vuelve a la fecha en que tocaba |
| `POST /api/mantenimiento/{id}/posponer` | Una semana más: desde hoy si ya tocaba, o desde su fecha |

Como las notas, no piden token: solo se llega desde la red de casa.
