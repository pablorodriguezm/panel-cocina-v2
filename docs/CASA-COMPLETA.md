# Casa completa (`/casa`)

Todo Home Assistant por estancias, para no tener que abrir su interfaz. Está pensada para el iPhone y vive en el mismo
contenedor que el panel de cocina, que no cambia.

![Entrada, inicio, estancia, detalle de una luz y clima](capturas/casa-completa.png)

## Ponerla en marcha

1. En Portainer, en las variables del stack: `CASA_CLAVE_PABLO` y `CASA_CLAVE_RIM`, de 8 caracteres o más. Sin ninguna,
   `/casa` no se abre. El nombre es `CASA_CLAVE_` y el `id` de cada usuario de config.yaml en mayúsculas.
2. En el iPhone, abre `https://panel.pablorodriguezm.es/casa` en Safari y entra.
3. Compartir → **Añadir a pantalla de inicio**. La sesión dura un año; al cambiar la clave hay que volver a entrar.

Hace falta estar en la wifi de casa o en la VPN. No la publiques en Internet.

## Qué se ve

| Sección | Qué tiene |
| --- | --- |
| Inicio | Luces encendidas (tocar: apagarlas todas), cerraduras, favoritos, lo que suena y las estancias |
| Estancias | Luces, escenas, persianas, clima, música y TV, enchufes, cámara y sensores de cada una |
| Clima | La calefacción y el aire, y las temperaturas, humedad y CO₂ |
| Todo | Buscador de todas las entidades de HA con su estado y sus últimas 24 h. Solo consulta |

Tocar una luz o un enchufe lo enciende o lo apaga; «⋯» abre el detalle (brillo, blanco, color, favorito, ocultar). Los
favoritos son de cada persona. Lo oculto vale para los dos y se recupera en Ajustes (el avatar).

## Qué se maneja y qué no

- **Solo ver:** cerraduras, alarma, todo lo de la estancia Garaje, los coches, el NAS y Pi-hole. Lo comprueba el servidor.
- **No sale en las estancias:** lo oculto en HA, los ajustes y diagnósticos, los interruptores de los Echo y los Sonos, los
  de los Bosch, el cargador (lo lleva [CARGADOR.md](CARGADOR.md)), el Volvo, y los aires de Salón y H. Diego. Está en «Todo».
- **Repetidos:** una luz que también es interruptor sale una vez, como luz; una tele con varias entidades, la que esté en marcha.
- La corriente del aire no se corta en marcha sin confirmarlo.
- En las habitaciones de Netatmo solo salen «Programa» y «Boost»: Fuera y Antihielo valen para toda la casa y están en
  el termostato.

## Ajustes en config.yaml (opcional)

La sección `casa_completa` de `config/config.example.yaml`: `orden`, `estancias`, `nombres`, `favoritos`, `ocultar` y
`solo_ver`. Las estancias salen de Home Assistant: lo mejor es asignarlas allí (se releen cada 10 minutos).

## Cómo funciona

El servidor abre el websocket de HA con `HA_TOKEN`: estados, estancias, dispositivos y cambios. Al móvil le llegan por
Server-Sent Events. El token, las direcciones de las cámaras y las carátulas no salen del servidor. Lo que se guarda va en
`/data`: `hogar.json` (favoritos y ocultos) y `hogar-clave.bin` (con lo que se firman las sesiones).

## Si algo falla

| Qué pasa | Por qué | Qué hacer |
| --- | --- | --- |
| «Falta CASA_CLAVE_…» | No hay clave, o tiene menos de 8 caracteres | Ponla en Portainer y redespliega |
| «Demasiados intentos» | 8 claves mal en 5 minutos | Espera 5 minutos |
| «Sin conexión con Home Assistant» | HA reiniciando, o el token no vale | `casa_completa` en `/api/salud` dice el error |
| Todo sale en «Sin estancia» | HA no da los registros a ese usuario | Mira «no da el registro» en el registro del contenedor |
| Los cambios tardan hasta 1 minuto | El proxy inverso retiene los avisos | Desactiva el almacenamiento en búfer (buffering) en el proxy |
