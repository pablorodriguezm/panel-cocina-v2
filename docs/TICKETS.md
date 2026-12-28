# Tickets del súper

La vista **Tickets** enseña lo gastado cada mes en Mercadona y en DÍA y guarda los PDF para abrirlos en la tablet.

| | Cómo llega |
|---|---|
| Mercadona | Solo. Manda el ticket por correo y el servidor abre el buzón cada 30 minutos (IMAP) y se queda con el PDF |
| DÍA | De momento, a mano: su ticket está en «Mi cuenta» de la app y de la web, no se ha encontrado que lo mande por correo ni que tenga una API pública. `POST /api/tickets` admite el PDF |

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

## Enviar un ticket suelto

`POST /api/tickets` con el PDF como cuerpo y la cabecera `X-Panel-Token` (la misma del Atajo de Recordatorios). En un
Atajo: «Obtener contenido de URL», método POST, cuerpo «Archivo». Añade `?super=dia` si el PDF no dice de qué súper es.
Enviarlo dos veces no lo duplica.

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
| Aviso «No llegan los tickets del súper» | 12 horas sin poder leer el buzón: suele ser la contraseña de aplicación |

El estado, en `/api/salud` → `tickets`.
