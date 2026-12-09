# Notas: el tablón de la cocina

En **Tareas**, debajo de la lista «Casa», la tarjeta **📌 Notas** sirve para dejarse recados entre Pablo y Rim:
«hay lentejas en la nevera», «el fontanero viene el jueves»… Se escriben y se quitan desde el panel (tablet o
móvil); no van a Recordatorios ni al calendario de Apple.

## Uso

| Qué | Cómo |
|---|---|
| Dejar una nota | «＋ Nota» → escribir → elegir color (amarillo, rosa, verde o azul) → «Dejar nota». La ventana sale arriba para que el teclado de la tablet no la tape |
| Quién la ha dejado | La inicial de quien había entrado en el panel al escribirla, con su color, y cuándo («hace 5 min», «ayer», «lun 7») |
| Quitar una nota | ✕ y, en 4 segundos, «¿Quitar?» otra vez. Cualquiera de los dos puede quitar cualquier nota |
| Orden | Las más nuevas, primero, en dos columnas |

Lo que se está escribiendo se guarda si se cierra la ventana sin querer (se recupera al volver a abrirla) y se
borra al volver al bloqueo. Las notas se ven igual en la tablet y en el móvil: el panel las vuelve a pedir cada
30 s, también con la pantalla bloqueada.

## Aviso de notas nuevas

Como cada nota sabe quién la dejó, el panel avisa a la otra persona de que existe:

| Qué | Cómo |
|---|---|
| En el bloqueo | Un 📌 con el número encima del avatar de quien tiene notas de la otra persona sin ver: se sabe sin entrar |
| Al entrar | Si la otra persona ha dejado notas que aún no has visto, sale arriba «Nota nueva de Rim» (o «2 notas nuevas de Rim») con la más reciente, y «Ver» (abre Tareas) o «Luego». Si nadie lo toca, se quita a los 30 s |
| Con el panel abierto | Si llega una nota nueva (por ejemplo, desde el móvil), el mismo aviso en menos de 30 s |
| Número en Tareas | El icono de Tareas lleva cuántas notas te quedan por ver |
| Cuándo cuentan como vistas | Al abrir Tareas. Las que eran nuevas salen con un borde de su color mientras sigues ahí. «Luego» no las da por vistas: al volver a entrar se avisa otra vez |
| Las tuyas | Nunca se avisa de las notas que deja uno mismo |

Lo visto se guarda en el servidor, por persona: lo que Rim lee en el móvil ya no se le avisa en la tablet. Para no
dar por vista una nota que llega justo al abrir Tareas, cuenta hasta la nota más nueva que había en pantalla.

## Dónde se guardan

En el servidor, en `notas.json` de la carpeta de datos del panel (`PANEL_DATA`, `/data` en el contenedor), así que
siguen tras un reinicio o una actualización y entran en la copia de seguridad nocturna ([COPIAS.md](COPIAS.md)).
Como mucho 40 notas de 300 caracteres; con 40, hay que quitar alguna antes de dejar otra.

## API

| Llamada | Qué hace |
|---|---|
| `GET /api/notas` | Las notas (`id`, `texto`, `autor`, `color`, `creada`), las más nuevas primero, y `vistas`: por usuario, la hora de la nota más nueva que ha visto |
| `POST /api/notas` `{texto, autor, color}` | Deja una. `autor` es el id de un usuario de config.yaml (si no existe, queda sin autor); un color desconocido pasa a amarillo |
| `DELETE /api/notas/{id}` | La quita |
| `POST /api/notas/vistas` `{usuario, hasta}` | `usuario` ha visto las notas hasta la creada a la hora `hasta` (sin `hasta`, hasta ahora). Nunca hacia atrás |

Como los temporizadores, no piden token: solo se llega desde la red de casa.

## Problemas

| Síntoma | Causa y solución |
|---|---|
| «Ya hay 40 notas: quita alguna antes» | Es el límite. Quita las que ya no hagan falta |
| «Sin conexión con el servidor» al dejar la nota | El panel no responde. El texto sigue en la ventana: vuelve a probar cuando vuelva |
| Una nota del móvil no sale en la tablet | Tarda hasta 30 s, o entra y sal de Tareas |
| No sale el aviso al entrar | Solo avisa de notas de la otra persona que no has visto: si ya abriste Tareas (también en el móvil), ya cuentan como vistas |
