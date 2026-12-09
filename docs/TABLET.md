# La tablet (Redmi Pad Pro)

La tablet solo muestra la web del panel a pantalla completa. Se recomienda **Fully Kiosk Browser** (Play Store).
Algunas opciones, como el bloqueo total del quiosco, son de la versión PLUS, de pago único.

## Fully Kiosk Browser

- **Start URL:** `http://<ip-de-zimaos>:8090`
- **Web Content Settings:** sin zoom, sin barra de direcciones.
- **Device Management:** mantener la pantalla encendida, arrancar al encender la tablet y volver a primer plano si se sale.
- **Kiosk Mode (PLUS):** bloquea la barra de estado y los botones con un PIN de administrador.
- **Start URL por https** (`https://panel.pablorodriguezm.es`) si se puede: hace falta para Antena 3 y laSexta y para
  el arranque sin servidor (más abajo).
- **Advanced Web Settings → Enable JavaScript Interface:** activado. Sin él no hay brillo de noche, apagado ni
  despertar por movimiento (el reloj nocturno sale igual, pero con el brillo de siempre). Puede pedir la versión PLUS.
- **Motion Detection → Enable Visual Motion Detection:** activado (cámara frontal). Con eso, el movimiento quita el
  reloj nocturno y enciende la pantalla si el panel la había apagado.
- **Screen Off Timer / Scheduler:** déjalos sin usar: el horario de la pantalla lo lleva el panel (`pantalla.noche`).
- **Android:** el tiempo de espera de la pantalla de HyperOS, en el máximo (o «Nunca»). Si Android apaga la pantalla
  por su cuenta, el movimiento ya no la vuelve a encender.
- **Remote Administration (opcional):** permite controlarla desde Home Assistant con la integración Fully Kiosk Browser.

## HyperOS

Si HyperOS cierra la app en segundo plano:

- Ajustes → Apps → Fully Kiosk → **Ahorro de batería: Sin restricciones** y **Inicio automático** activado.
- En la multitarea, bloquea la tarjeta de Fully Kiosk (mantener pulsado → candado).

## Red

- Reserva en el router una IP fija para ZimaOS: la tablet apunta a ella.
- La tablet tiene que estar en la misma red que ZimaOS (o llegar a ella).
- Si siempre está enchufada, activa en Ajustes → Batería la **protección de batería** (carga hasta el 80 %) si tu versión de HyperOS la tiene.

## Reloj nocturno y despertar por movimiento

En `config.yaml` (sección `pantalla`):

| Clave | Por defecto | Qué hace |
|---|---|---|
| `noche` | (sin noche) | Franja de noche, p. ej. `"23:30-7:00"` (puede cruzar la medianoche). Sin ella, o mal escrita, no hay reloj nocturno |
| `brillo_noche` | `10` | Brillo de la tablet con el reloj nocturno (Fully: 0 a 255) |
| `apagar_tras_min` | `10` | De noche, sin movimiento ni toques, apaga la pantalla tras estos minutos (`0`: nunca) |
| `volver_al_bloqueo_s` | `120` | Lo de siempre (del panel al bloqueo) y, de noche, lo que tarda el bloqueo en pasar al reloj |

Cómo funciona, de noche:

1. Tras `volver_al_bloqueo_s` sin tocar, el panel vuelve al bloqueo; tras otro tanto en el bloqueo, sale el **reloj
   nocturno** (hora grande y tenue, fecha y temperatura sobre negro) y el brillo baja a `brillo_noche`.
   **Dormir**, de noche, va directo al reloj.
2. Un **toque** o **movimiento** delante de la cámara lo quitan: vuelve el bloqueo con el brillo que había.
3. Sin movimiento ni toques durante `apagar_tras_min`, **apaga la pantalla**; el movimiento la vuelve a encender.
4. Con la **tele**, un **podcast** o un **temporizador** en marcha no hay reloj ni apagado; una **alarma de cocina**
   (temporizador acabado, fogón olvidado) enciende la pantalla y quita el reloj.
5. Al acabar la franja, la pantalla se enciende sola y vuelve el brillo de antes.

Brillo, apagado y movimiento van por la API JavaScript de Fully Kiosk (`fully.setScreenBrightness`,
`fully.turnScreenOff`, `fully.turnScreenOn` y `fully.bind('onMotion', …)`); en otro navegador (el iPhone) no hace
nada más que enseñar el reloj.

## Arranque sin servidor

Si ZimaOS reinicia o el contenedor se está actualizando, el panel no se queda en un error:

- Con la página ya abierta, sigue con los últimos datos y el aviso «Sin conexión con el servidor».
- Si la tablet recarga en ese rato, un **service worker** (`web/sw.js`) sirve la copia guardada de la página, y el
  bloqueo enseña la hora y «Conectando con el panel…» en el sitio de los avatares; reintenta cada 3 s y entra solo
  cuando el servidor contesta. Primero pide siempre a la red (cada despliegue se ve al momento) y solo usa la copia
  si no contesta en 6 s. Los datos (`/api/…`) nunca se guardan.
- Los navegadores solo dejan usar service workers por **https** (o localhost): por `http://192.168.1.34:8090` el
  panel funciona igual, pero sin esa copia, así que tras un reinicio Fully enseña su error hasta que recargue.

## Problemas

| Síntoma | Causa | Solución |
|---|---|---|
| De noche sale el reloj pero el brillo no baja | La API JavaScript de Fully está apagada, o no es Fully | Fully → Advanced Web Settings → Enable JavaScript Interface |
| El movimiento no quita el reloj ni enciende la pantalla | Visual Motion Detection apagada, o Android apagó la pantalla por su cuenta | Activarla en Fully; tiempo de pantalla de Android al máximo |
| No sale nunca el reloj nocturno | Falta `pantalla.noche` o está mal escrita (`"23:30-7:00"`, con comillas) | Corregir `config.yaml` y recargar la tablet |
| Tras reiniciar ZimaOS, Fully enseña un error | Panel abierto por http: sin service worker | Abrirlo por `https://panel.pablorodriguezm.es`, o en Fully activar la recarga tras un error de página |
