# Tickets del súper

La vista **Tickets** enseña lo gastado cada mes en Mercadona y en DÍA y guarda los PDF para abrirlos en la tablet.

| | Cómo llega |
|---|---|
| Mercadona | Solo. Manda el ticket por correo y el servidor abre el buzón cada 30 minutos (IMAP) y se queda con el PDF |
| DÍA | Se comparte cada ticket desde su app a una carpeta del iPhone; el iPhone envía la carpeta solo al llegar a casa |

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

## Los tickets de DÍA y la carpeta del iPhone

DÍA no manda los tickets por correo, no tiene una API pública y **su web no deja entrar a un programa** (comprobado el
28 de diciembre de 2026: «Access Denied» antes de mirar el usuario). No se sortea. Lo que queda a mano es un toque por
compra: compartir el ticket desde la app. El resto va solo.

La misma carpeta vale para Mercadona: si ya tienes un Atajo que guarda sus PDF, no hace falta conectar el correo.

**Atajo «Guardar ticket»** (en sus detalles, «Mostrar en hoja para compartir», tipo de entrada: archivos y PDF):

1. **Guardar archivo** → *Entrada del atajo*, en la carpeta `Tickets` de iCloud Drive, sin «Preguntar dónde guardar».
   Si el nombre se repite, que no lo sobrescriba.

Para usarlo: app de DÍA → el ticket → descargar o compartir → «Guardar ticket». Vale también en la tienda.

**Atajo «Enviar tickets al panel»:**

1. **Obtener contenido de carpeta** → `Tickets`.
2. **Repetir con cada** elemento → **Obtener contenido de URL**: `http://<ip-de-zimaos>:8090/api/tickets`, método
   **POST**, cabecera `X-Panel-Token` (la misma del Atajo de Recordatorios), cuerpo **Archivo** → *Elemento de repetición*.

**Automatización:** Wi-Fi → la red de casa → **Ejecutar inmediatamente** → «Enviar tickets al panel».

Se envía la carpeta entera cada vez; lo que ya está no se duplica. Si un envío falla, va en el siguiente.

- El PDF de DÍA es una **imagen**: el servidor la lee (Tesseract) y saca la fecha, el número y el total. El total solo se
  da por bueno si aparece dos veces o si cuadra con las cuentas del ticket (lo que costaba sin promociones menos los
  descuentos, o la suma de las formas de pago); si no, «sin importe». Los que queden así se vuelven a leer al
  arrancar el servidor.
- Cuenta lo pagado de verdad: el «Total a pagar», ya con los descuentos, menos lo que salga del monedero de DÍA.
- Con `?super=dia` en la dirección se guarda aunque no se reconozca de qué súper es.

## Estadísticas de la compra

En la casa completa (`/casa` → Inicio → **La compra**), que pide clave: lo que más se compra (por veces o por gasto), el
gasto por categorías, lo que ha subido de precio y el total de cada año, en este mes, 3 meses o 12. En la tablet no sale ningún producto; solo el total
del año, en «Mes a mes» (`app/compra.py`).

- Los productos se leen de cada PDF. Los de los tickets ya guardados se leen solos al arrancar el servidor.
- Un producto se reconoce por su nombre en el ticket. El mismo en Mercadona y en DÍA cuenta por separado, y si el súper le
  cambia el nombre, también.
- Los de DÍA salen de una imagen: si la suma no cuadra con el total del ticket, la página lo dice.
- El gasto por producto no descuenta el monedero de DÍA; lo gastado y el total del año, sí.
- **En qué se va:** el gasto por categorías, con su evolución de 12 meses. La categoría sale de las palabras del nombre
  (`app/categorias.yaml`); si no acierta, toca el producto y elige otra. Se guarda en `/data/tickets.json` y vale también
  para las próximas compras.
- **Ha subido:** lo comprado al menos tres veces en 12 meses cuya última compra, de hace menos de 30 días, costó más que
  todas las anteriores (un 2 % o más). Que acabe una oferta no cuenta. También se avisa en Inicio de la casa completa.
- **Os puede faltar:** lo que se compra con un ritmo claro (al menos cuatro días distintos en 12 meses) y ya toca. Si la
  última vez se llevó más cantidad de la normal, se espera más. No sale si después se compró algo parecido en el otro
  súper (misma primera palabra y categoría), ni si ya se ha ido cuatro veces sin llevárselo. «Añadir» lo pasa a la Compra y
  el Atajo lo lleva a Recordatorios ([RECORDATORIOS.md](RECORDATORIOS.md)); la ✕ lo quita hasta que se vuelva a comprar.
  Lo que ya está apuntado sale como «En la Compra». Depende de que lleguen los tickets: sin el último, avisa de más.
- «Cambios de precio» compara la primera y la última compra del periodo. Los de más del doble o menos de la mitad no
  salen: suelen ser una cifra mal leída.

## Qué se guarda

- Los PDF, en `/data/tickets/`, y la lista en `/data/tickets.json`. **No se borran nunca** y entran en la copia de
  seguridad nocturna (`docs/COPIAS.md`).
- De cada ticket: súper, fecha, número de factura, total y productos (los productos solo los da la casa completa).
- Como el resto de la tablet, la vista no pide clave: la ve cualquiera que abra el panel en la red de casa.

## Si algo no cuadra

| Qué se ve | Qué pasa |
|---|---|
| «sin importe» | El PDF está, pero no se ha encontrado el total (formato nuevo) o, en una imagen, no se lee con seguridad. No suma en el mes, y se dice |
| «N PDF del correo no se han reconocido» | Un correo traía un PDF que no parece de ninguno de los dos súper |
| Aviso «No llegan los tickets del súper» | 12 horas sin poder leer el buzón: suele ser la contraseña de aplicación |

El estado, en `/api/salud` → `tickets`.
