# Casa completa (`/casa`)

Todo Home Assistant por estancias, para no tener que abrir su interfaz. Se adapta al iPhone, al iPad y al ordenador, y vive en el mismo
contenedor que el panel de cocina, que no cambia.

![Inicio, estancia, clima, energía, seguridad y todo](capturas/casa-completa.png)

## Ponerla en marcha

1. En Portainer, en las variables del stack: `CASA_CLAVE_PABLO` y `CASA_CLAVE_RIM`, de 8 caracteres o más. Sin ninguna,
   `/casa` no se abre. El nombre es `CASA_CLAVE_` y el `id` de cada usuario de config.yaml en mayúsculas.
2. En el iPhone, abre `https://panel.pablorodriguezm.es/casa` en Safari y entra.
3. Compartir → **Añadir a pantalla de inicio**. La sesión dura un año; al cambiar la clave hay que volver a entrar.

Hace falta estar en la wifi de casa o en la VPN. No la publiques en Internet.

## Qué se ve

| Sección | Qué tiene |
| --- | --- |
| Inicio | Luces encendidas (tocar: apagarlas todas), puertas abiertas, consumo de ahora, quién está en casa, baterías bajas, favoritos, lo que suena y las estancias |
| Estancias | Luces, escenas, clima, persianas, enchufes, música y TV, cámara y sensores. En «Más aquí», el resto de sus aparatos |
| Clima | Una pestaña por habitación: consigna, curva de hoy frente a ayer, sesiones de calefacción, cambios de consigna y gas del mes. Debajo, el aire y los sensores |
| Energía | Casa, Coche, Red y Gas por día, semana, mes o año, en kWh y €, con quién lo ha gastado |
| La compra | Desde Inicio: lo que más se compra, el gasto por categorías, lo que ha subido de precio, lo que os puede faltar (con un toque pasa a la Compra) y lo gastado cada año, por los tickets del súper ([TICKETS.md](TICKETS.md)). La tablet no lo enseña |
| Seguridad | Cámaras, puertas y ventanas, cerraduras, garaje y coche, y las detecciones de ayer y hoy |
| Todo | Todas las entidades de HA por categorías, con buscador |

- **Luces y estor:** la fila es el regulador. Arrastrar cambia el brillo, tocar enciende o apaga, y el icono de la derecha
  abre el blanco y el color.
- **Ficha:** mantener pulsado (o tocar, en lo que no se enciende; con ratón, también el botón derecho) abre los mandos, las últimas 24 h y todos los datos de
  HA. Ahí se añade a favoritos (de cada persona) o se oculta (para los dos; se recupera en Ajustes, «⋮» o el avatar).

Según el ancho de la ventana (también con la pantalla partida del iPad):

![En el ordenador y en el iPad vertical](capturas/casa-completa-pantallas.png)

| Ancho | Dónde | Cómo se reparte |
| --- | --- | --- |
| Menos de 700 px | iPhone vertical, iPad partido | Una columna, barra abajo |
| Desde 700 px | iPad vertical, iPhone tumbado | Barra a la derecha; estancias y clima en dos columnas |
| Desde 1000 px | iPad tumbado, tablet | Todo en dos bloques. En Inicio, además, el consumo de hoy y la cámara; en «Todo», las categorías a la izquierda |
| Desde 1600 px | Ordenador, 27 pulgadas | Tres columnas y gráficas más grandes |

De dónde salen las cifras de Energía:

- **Casa, Coche y Red:** las estadísticas de HA de los contadores de `consumo` de config.yaml. Los € son el PVPC de cada
  hora con impuestos, sin términos fijos. «Usado por» solo separa los circuitos que se miden; lo demás es «Resto».
- **Gas:** estimado con las horas de caldera ([GAS.md](GAS.md)), por días; por eso no tiene vista de un solo día.
- **Sesiones de calefacción:** calculadas con el historial de las válvulas (ayer y hoy). «Baja», «Media» y «Alta» es
  cuánto calor pide cada una.

## Cámaras

Sale sola cualquier cámara que esté en Home Assistant, con una foto cada 10 segundos.

- **Netatmo (terraza):** por la integración de Netatmo.
- **Eufy:** por [ha-eufy-sdk](https://github.com/mega-yfue/ha-eufy-sdk) (integración) y su
  [puente](https://github.com/mega-yfue/ha-eufy-sdk-addon) (aplicación de HA), no oficiales, con una segunda cuenta de Eufy
  que tiene la cámara compartida. Entra como la app de Eufy, sin quitarla de Apple Home. Graba en iCloud, y sus
  interruptores y ajustes podrían cortarlo: por eso el panel no los maneja. Si deja de grabar, para el puente.
- **Aqara G2H Pro:** no está en el panel. Graba en iCloud y no se ha encontrado cómo llevar su imagen a HA sin quitarla de
  Apple Home.

## Qué se maneja y qué no

- **Solo ver:** cerraduras, alarma, todo lo de la estancia Garaje, los coches, el NAS, Pi-hole, el cargador, los Bosch, la
  cámara Eufy con todos sus ajustes y las actualizaciones. Lo comprueba el servidor.
- **Se maneja desde «Todo»:** automatizaciones (activar y ejecutar), scripts, botones (piden confirmación), ajustes
  numéricos y selectores de los demás aparatos.
- **No sale en las estancias:** lo oculto en HA, los ajustes y diagnósticos, los interruptores de los Echo y los Sonos, los
  de los Bosch, el cargador (lo lleva [CARGADOR.md](CARGADOR.md)) y el pestillo del cable del Tesla. Está en «Todo».
- **No sale en ningún sitio, ni en «Todo»:** lo que está en HA pero no es de esta casa: el Volvo y lo de Galicia (los
  aires de Salón y H. Diego y la cámara del garaje). Con cada uno se va su aparato entero: sensores, ajustes y unidad
  exterior. De los Daikin solo se queda `climate.daikinap69395_room_temperature`, y no sale ninguna cámara que se llame
  «garaje» o esté en esa estancia. Para quitar algo más, su entidad en `casa_completa.fuera` de config.yaml.
- **Repetidos:** una luz que también es interruptor sale una vez, como luz; una tele con varias entidades, la que esté en marcha.
- La corriente del aire no se corta en marcha sin confirmarlo.
- En las habitaciones de Netatmo solo salen «Programa» y «Boost»: Fuera y Antihielo valen para toda la casa y están en
  el termostato.

## Ajustes en config.yaml (opcional)

La sección `casa_completa` de `config/config.example.yaml`: `orden`, `estancias`, `nombres`, `favoritos`, `ocultar`,
`solo_ver` y `fuera`. Las estancias salen de Home Assistant: lo mejor es asignarlas allí (se releen cada 10 minutos).

## Cómo funciona

`app/hogar.py` lleva las entidades y las órdenes; `app/hogar_datos.py`, la energía, las sesiones y las detecciones;
`app/hogar_api.py`, la API. El servidor abre el websocket de HA con `HA_TOKEN`: estados, estancias, dispositivos y cambios. Al móvil le llegan por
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
