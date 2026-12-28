# Tickets del súper

La vista **Tickets** enseña lo gastado cada mes en Mercadona y en DÍA y guarda los PDF para abrirlos en la tablet.

| | Cómo llega |
|---|---|
| Mercadona | Solo. Manda el ticket por correo y el servidor abre el buzón cada 30 minutos (IMAP) y se queda con el PDF |
| DÍA | Solo, si DÍA lo permite. Una vez al día el servidor entra en tu cuenta de dia.es y lee tus compras. Vía no oficial |

## En la pantalla

- **Súper · mes:** el total, lo de cada súper y lo del mes anterior. Tocar un súper deja solo sus tickets en la lista.
- **Mes a mes:** los últimos 12 meses; tocar uno lo enseña.
- **Tickets:** tocar uno abre el PDF. La tablet no sabe enseñar un PDF dentro de una web, así que el servidor lo
  convierte en imagen; en el móvil hay además un enlace al PDF.

## Conectar el correo de Mercadona

Tres variables en Portainer (nunca en el repositorio, que es público):

| Variable | Qué es |
|---|---|
| `TICKETS_IMAP_SERVIDOR` | `imap.gmail.com` (Gmail), `imap.mail.me.com` (iCloud) o el de tu proveedor. Siempre por el puerto 993, cifrado |
| `TICKETS_IMAP_USUARIO` | La dirección (en iCloud, si no entra, solo lo de antes de la arroba) |
| `TICKETS_IMAP_CLAVE` | Una **contraseña de aplicación**, no la de la cuenta: en Gmail, Seguridad → Verificación en dos pasos → Contraseñas de aplicación; en Apple, account.apple.com → Contraseñas específicas de app |

Una contraseña de aplicación da acceso a **todo** el buzón, no solo a los tickets. El panel lo abre en solo lectura
(no marca, no mueve, no borra) y solo baja los correos cuyo remitente contiene «mercadona». Si prefieres no dársela,
haz un buzón aparte y una regla que le reenvíe esos correos, y conecta ese.

La primera vez recupera los tickets de los últimos 12 meses que sigan en el buzón. Opcional, en config.yaml:

```yaml
tickets:
  carpeta: INBOX             # si una regla los mueve a otra carpeta, su nombre
  remitentes: [mercadona]    # texto que lleva la dirección de quien los envía
```

## Conectar la cuenta de DÍA

`DIA_USUARIO` (el correo con el que entras en dia.es) y `DIA_CLAVE`, en Portainer.

- DÍA no manda los tickets por correo ni tiene una API pública. El panel pide lo mismo que la página «Mis tickets» de su
  web: la lista (fecha, tienda y total) y los productos de cada compra nueva del último año.
- **El PDF lo hace el panel** con esos datos, y lo dice al pie: no es la factura.
- Entra con la clave como mucho **una vez al día**, también si falla o se reinicia, para no bloquear la cuenta; si
  cambias el usuario o la clave, prueba otra vez al momento. La sesión (no la clave) se guarda en `/data/dia.json`.
- La web de DÍA lleva protección contra programas. El panel se identifica como tal: si DÍA no le deja entrar, sale en
  Avisos y no se intenta saltar. Entonces queda enviar el ticket a mano.

## Enviar un ticket suelto

`POST /api/tickets` con el PDF como cuerpo y la cabecera `X-Panel-Token` (la misma del Atajo de Recordatorios). En un
Atajo: «Obtener contenido de URL», método POST, cuerpo «Archivo». Añade `?super=dia` si el PDF no dice de qué súper es.
Enviarlo dos veces no lo duplica. El
que comparte la app de DÍA es una imagen sin texto: se guarda con `?super=dia`, pero «sin importe».

## Qué se guarda

- Los PDF, en `/data/tickets/`, y la lista en `/data/tickets.json`. **No se borran nunca** y entran en la copia de
  seguridad nocturna (`docs/COPIAS.md`).
- De cada ticket: súper, fecha, número de factura y total. No los productos.
- Como el resto de la tablet, la vista no pide clave: la ve cualquiera que abra el panel en la red de casa.

## Si algo no cuadra

| Qué se ve | Qué pasa |
|---|---|
| «sin importe» | El PDF está, pero no se ha encontrado el total (formato nuevo). No suma en el mes, y se dice |
| «N PDF del correo no se han reconocido» | Un correo traía un PDF que no parece de ninguno de los dos súper |
| Aviso «No llegan los tickets de DÍA» | Lo dice el propio aviso: la clave, que DÍA no deja entrar o que su web ha cambiado |
| Aviso «No llegan los tickets del súper» | 12 horas sin poder leer el buzón: suele ser la contraseña de aplicación |

El estado, en `/api/salud` → `tickets`.
