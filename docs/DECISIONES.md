# Decisiones

## Por qué web en Docker y no la app Android del repositorio original

Los dos repositorios de referencia son una app nativa (Kotlin + Jetpack Compose) pensada para un marco de 1920×1200
con Android 10 y 1 GB de RAM. Allí se descartó una web por memoria y calor. La Redmi Pad Pro no tiene esos límites,
y una web en ZimaOS tiene ventajas:

- Un único sitio que mantener: un cambio en el servidor llega a la tablet sin compilar ni instalar APKs.
- Los secretos (token de Home Assistant) se quedan en el servidor; la tablet no guarda nada.
- Se puede abrir desde cualquier navegador para probar.

## Qué se ha tomado de cada repositorio

| De | Qué | Dónde |
|---|---|---|
| Planify-Dashboard (Lito) | Paleta crema, tarjetas casi blancas, fuente Geist, color solo donde informa | `web/styles.css` |
| Planify-Dashboard (Lito) | Caché «stale-if-error»: con un fallo se sigue viendo lo último | `app/cache.py` |
| Planify-Dashboard (Lito) | Modo demostración con fechas relativas a hoy | `app/demo.py` |
| marco-familiar-dashboard | Cabecera con el cielo según la hora (noche, amanecer, día, atardecer) | `web/app.js`, `styles.css` |
| marco-familiar-dashboard | PVPC desde REE y «mejores horas» (coche 4 h, lavavajillas y lavadora 2 h, tramo a evitar) | `app/energy.py` |
| marco-familiar-dashboard | Batería del coche como un «gauge» de Home Assistant, azul mientras carga | `web/app.js` |
| marco-familiar-dashboard | Home Assistant como pegamento y el panel sin acceso directo a él | `app/sources.py` |

## Qué no se ha tomado

La preparación del marco (eMMC, quiosco con Device Owner, cortafuegos, ADB), Planify, los turnos de Shifter, el menú
del cole, los partidos, TaskMate y el espejo Alexa ⇄ Bring!.

## Usuarios

Ninguno de los dos repositorios tiene usuarios como tal: lo más parecido son los niños de TaskMate (círculos de
color con la inicial). Aquí se añade una pantalla de bloqueo con un avatar por persona, sin PIN. Lo común se ve
igual para los dos; lo de cada uno (de momento, el trayecto) depende de quién ha entrado.

## Calendario y Recordatorios de Apple

Se gestionan en las apps de Apple y el panel solo los enseña.

- **Calendario:** iCloud sigue sirviendo los calendarios por CalDAV, así que Home Assistant los lee con su
  integración CalDAV y el panel los toma de ahí.
- **Recordatorios:** desde iOS 13 no están en CalDAV y no hay forma de leerlos desde un servidor. Por eso los envía
  un Atajo del iPhone a `POST /api/recordatorios`, y el panel guarda la última copia de cada lista en disco.
  Se descartaron `pyicloud` y similares: usan APIs no oficiales, piden 2FA cada cierto tiempo y se rompen.

## Cargador del coche: del consejo a la orden

«Mejores horas» empezó solo aconsejando. Desde diciembre de 2026, con el coche enchufado, el panel pausa el V2C
Trydan fuera del tramo del coche y lo reanuda al empezar (`docs/CARGADOR.md`). Habla directo con el Trydan por su
API local (así no depende de que Home Assistant esté en pie) y, si no contesta, por el interruptor «Pausar sesión»
de la integración V2C de HA. Es una excepción a «HA es el pegamento»: el cargador está en la misma red y su API no
pide clave. Pausar y reanudar, y no el temporizador del Trydan: el horario cambia cada día. Lavavajillas y lavadora siguen siendo solo consejo.

## Contador de la luz: Datadis, no tiempo real

Desde diciembre de 2026 la vista Consumo enseña también lo que mide el contador de la distribuidora, de la API
privada de Datadis (`docs/DATADIS.md`): kWh por día y periodo, € de la energía con el PVPC de cada hora y el
maxímetro de P1 y P2 frente a la potencia contratada. Llega con uno o dos días de retraso, así que no sustituye al
Shelly ni al V2C para lo de ahora: es la referencia de lo que se factura. Habla directo con Datadis (no hay
integración de HA que dé el maxímetro), una vez al día y guardando lo bajado, porque Datadis limita las consultas.

## Gas: horas de caldera directas de Netatmo, no por Home Assistant

El contador de gas está bajo llave y la distribuidora lo lee cada dos meses, así que el gasto de gas de Consumo
(`docs/GAS.md`) se estima con las horas de caldera encendida del termostato Netatmo. Se piden directamente a la API
de Netatmo (`getmeasure`, `sum_boiler_on`) y no al `hvac_action` del termostato en Home Assistant: HA solo consulta
Netatmo cada pocos minutos, de modo que las horas serían aproximadas, y su historial dura unos 10 días, mientras que
Netatmo da las horas exactas (las de su app) y el histórico entero, necesario para cruzarlo con las facturas.
Es otra excepción a «HA es el pegamento», solo de lectura.
