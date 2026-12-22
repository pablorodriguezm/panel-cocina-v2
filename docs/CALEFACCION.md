# Calefacción: ¿gas o aire?

La pestaña **Energía** dice en cada momento qué sale más barato para calentar la casa, si la caldera de gas o el aire
acondicionado en modo calor, y la previsión hora a hora hasta donde haya precio de la luz (hoy, y mañana desde que
REE lo publica, sobre las 20:15). Solo aconseja: no enciende nada.

## Cómo se calcula

Se compara lo que cuesta **cada kWh de calor que entra en casa**, solo con lo que depende del uso. El término fijo
del gas y la potencia contratada de la luz se pagan igual se use o no.

| | € por kWh de calor |
|---|---|
| Caldera | (término variable TUR + impuesto sobre el gas) × 1,21 ÷ rendimiento de la caldera |
| Aire | PVPC de esa hora × (1 + impuesto eléctrico) × 1,21 ÷ COP con la temperatura exterior de esa hora |

- **Precio de la luz:** el PVPC de REE que ya usa el panel (energía, peajes y cargos, sin impuestos), más el
  impuesto eléctrico (5,11 %) y el IVA.
- **Temperatura:** la de ahora combina Internet con los sensores de casa (ver abajo); las horas siguientes, la
  previsión horaria de Open-Meteo con esa corrección diluyéndose.
- **Precio del gas:** `app/gas.yaml`, el término variable de la TUR por trimestre (BOE), más el impuesto sobre
  hidrocarburos y el IVA. El impuesto también va por fechas: normalmente 0,65 €/GJ (0,00234 €/kWh); en 2026 lo
  rebajaron a 0,30 €/GJ desde el 22 de marzo (RDL 7/2026) y volvió por escalones hasta octubre (RDL 18/2026). La
  factura aplica el tipo del día en que se emite a todo su consumo. Comprobado con las facturas de Curenergía desde octubre
  de 2025.
- **Hora a hora:** al tocar una barra sale su hora, la temperatura prevista, lo que cuesta el kWh de calor con cada uno
  y cuánto más barato es el mejor. El porcentaje es la diferencia sobre el más caro, igual que el de ahora.
- **Precio de empate:** el PVPC por encima del cual empieza a compensar el gas con la temperatura de ahora.

## Temperatura exterior: Internet y los sensores de casa

La temperatura de Internet es la de una rejilla de varios kilómetros, y cada sensor de casa puede fallar a su manera:
el de la terraza (estación Netatmo) marca de más al sol, y el del Daikin se dispara al descongelar o se queda sin
lectura cuando la máquina no tiene corriente. Por eso se combinan las tres:

| Fuentes válidas | Qué se hace |
|---|---|
| Tres | Se calcula la mediana y se descarta la que se aleje más de 3 °C (`max_diferencia_exterior`); media del resto |
| Dos | La media; si se llevan más de 3 °C, la tarjeta avisa de que discrepan (sin una tercera no se sabe cuál falla) |
| Una | Esa |

- No cuentan las lecturas de más de 2 h (`minutos_sensor_exterior`), las que no son un número (`unavailable`) ni las
  imposibles (fuera de −40 a 55 °C).
- La diferencia entre la temperatura combinada y la previsión de esta hora se aplica a la hora en curso y se diluye en
  las 6 siguientes (`horas_correccion`); a partir de ahí, la previsión tal cual.
- Debajo del resumen, la tarjeta dice de dónde sale la temperatura («media de Internet 4,1° y Daikin 3,8°»), cuál se
  ha descartado y por qué, y qué sensor no tiene lectura.

Los sensores se cambian en `config.yaml`:

```yaml
calefaccion:
  sensores_exterior:
    - {entidad: sensor.weather_station_outdoor_module_temperatura, nombre: Terraza}
    - {entidad: sensor.daikinap69395_climatecontrol_outdoor_temperature, nombre: Daikin}
```

Si una entidad no existe en Home Assistant, la tarjeta lo dice («no existe en Home Assistant») y se ignora.

## Los equipos de casa

| Equipo | Dato | Fuente |
|---|---|---|
| Caldera Bosch Condens 2300i W | Rendimiento estacional ηs 94 % (etiqueta ErP); se usa **0,90** porque con radiadores a 70-80 °C condensa menos | Ficha del fabricante |
| Aire Daikin ADEAS100A (ADEA100A + AZAS100MV), de conductos: salón y tres habitaciones | COP **4,63 a 7 °C** (10,8 kW con 2,33 kW) y **2,42 a −10 °C**; SCOP 3,81 | Certificado Eurovent |

El COP de cada hora sale de la recta entre los dos puntos del fabricante (con un máximo de 5) por un **factor de uso
real de 0,90** (pérdidas en los conductos y desescarches).

| Fuera | COP real | El gas compensa con la luz (PVPC) por encima de |
|---|---|---|
| 7 °C | 4,2 | 0,24 €/kWh |
| 0 °C | 3,4 | 0,19 €/kWh |
| −5 °C | 2,8 | 0,16 €/kWh |

En Madrid el aire gana casi siempre; el gas solo compensa en horas punta caras de días fríos.

## Ajustes

Todo es opcional en `config.yaml`; sin la sección se usan los valores de arriba:

```yaml
calefaccion:
  tarifa_gas: TUR.1             # la de app/gas.yaml (TUR.1 hasta 5.000 kWh/año, TUR.2 hasta 15.000)
  # precio_gas_eur_kwh: 0.0525  # o un precio a mano (sin impuestos), si no es TUR
  rendimiento_caldera: 0.90
  cop: [[-10, 2.42], [7, 4.63]] # puntos (°C, COP) del fabricante
  factor_real: 0.90
  max_diferencia_exterior: 3    # °C; ver «Temperatura exterior»
  minutos_sensor_exterior: 120
  horas_correccion: 6
```

## Mantenimiento

**Cada trimestre** (1 de enero, abril, julio y octubre) hay que añadir el precio nuevo de la TUR a `app/gas.yaml`:
sale en el BOE y en la primera factura del trimestre («Energía facturada … €/kWh»). Si pasan más de 95 días sin
actualizarlo, `/api/salud` lo avisa en `precio_gas`.

Si cambia el impuesto sobre hidrocarburos (sale en la factura: «Impuesto sobre gas natural … €/kWh»), se añade una
línea con su fecha a `impuesto_gas_eur_kwh` en el mismo fichero.

## Gasto real del aire

El Shelly Pro 3EM mide el circuito de climatización, que solo lleva el Daikin (el aparato «Climatización» de
`consumo.aparatos`; otro nombre, con `calefaccion.aparato_aire`). El panel apunta cada día, en el volumen de datos
(`aire.json`), lo que ha gastado de verdad:

| Dato | Cómo sale |
|---|---|
| kWh del día | Historial de potencia del circuito en Home Assistant, integrado por horas |
| € del día | kWh de cada hora × PVPC de esa hora, con impuestos |
| Temperatura media y grados-día | Open-Meteo; grados-día = lo que la media de cada hora queda por debajo de 18 °C |

La tarjeta lo enseña debajo de la previsión: hoy, ayer y los últimos 7 días. La primera vez rellena la última semana
con el historial de Home Assistant.

### Para qué sirve: afinar el COP

El Shelly mide la luz que entra al aire, no el calor que da: **el COP no se puede medir directamente**. Lo que sí
sale, a partir de 7 días con calefacción, son los **kWh de luz por grado-día** (cuánta luz pide la casa por cada
grado de frío). Para convertirlo en un rendimiento real hace falta la misma cuenta con gas:

1. Un periodo de solo caldera (sin aire): kWh de gas de la factura ÷ grados-día de ese periodo × 0,90 = calor por
   grado-día que necesita la casa.
2. COP real ≈ ese calor por grado-día ÷ los kWh de luz por grado-día del aire.
3. `factor_real` = COP real ÷ COP de catálogo a la temperatura media de esos días.

Es una aproximación (el sol, el viento y la temperatura de consigna cambian de un periodo a otro), y solo vale con
periodos claros de «solo aire» y «solo caldera». El paso 1 aún no está automatizado: se hace con una factura.

### Facturas de gas y horas de caldera

Lo que se va gastando de gas, estimado con estas cuentas, está en Consumo: [GAS.md](GAS.md).

Para el paso 1. La TUR.1 de Curenergía (lectura real salvo la de verano) y las horas de caldera encendida del
termostato Netatmo (API de Netatmo, `getmeasure` con `sum_boiler_on` por día; coinciden con las de su app). El agua
caliente gasta muy poco: 0,4–1,5 kWh al día sin calefacción.

| Periodo | Días | kWh de gas | Horas de caldera | kWh de gas por hora* |
|---|---|---|---|---|
| 07/10 – 03/12/2025 | 57 | 337 | 35,5 | 8,4 |
| 03/12/2025 – 05/02/2026 | 64 | 1.657 | 207,9 | 7,8 |
| 05/02 – 06/04/2026 | 60 | 595 | 70,8 | 7,8 |
| 06/04 – 03/06/2026 | 58 | 85 | 0 | — (solo agua caliente: 1,5 kWh/día) |
| 03/06 – 11/08/2026 | 69 | 74 | 0 | — (lectura estimada) |
| 11/08 – 01/10/2026 | 51 | 21 | 0,2 | — (solo agua caliente: 0,4 kWh/día) |
| 01/10 – 03/12/2026 | 63 | 358 | 37,9 | 8,3 |

\* Restando 0,7 kWh/día de agua caliente; con 1,2 kWh/día baja unas 0,3. Sale **unos 8 kWh de gas por hora de
caldera** (≈ 7 kWh de calor con el rendimiento de 0,90), muy estable de un invierno a otro.
