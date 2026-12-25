# Mantenimiento de la casa

En **Tareas**, debajo de la Compra, la tarjeta **🔧 Mantenimiento** lleva lo que se repite cada tantos meses y se olvida:
el filtro de la campana, los del aire, la revisión de la caldera… Todo se hace desde el panel (tablet o móvil): no hay
nada que poner en config.yaml.

## Uso

| Qué | Cómo |
|---|---|
| Añadir | «＋ Añadir» → el nombre (o tocar una de las ideas) → cada cuánto → cuándo toca la próxima vez → «Guardar» |
| Cuándo toca | La lista va por fecha. «hoy» en ámbar y lo pasado («hace 3 días») en rojo |
| Darlo por hecho | «Hecho» en la lista, cuando ya toca, o «Hecho hoy» en su ficha en cualquier momento. Apunta quién había entrado y cuenta la próxima **desde hoy**, no desde la fecha en que tocaba |
| Si ha sido sin querer | Tras «Hecho» sale su ficha con «Deshacer «Hecho»», que vuelve a la fecha de antes. Se puede deshacer durante una semana |
| Dejarlo para luego | «Una semana más», en la ficha de lo que toca en los próximos 7 días o ya ha pasado |
| Cambiar o quitar | En la ficha (tocando su nombre). Quitar pide un segundo toque |

Los intervalos de las ideas son orientativos: se cambian en el mismo formulario.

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
