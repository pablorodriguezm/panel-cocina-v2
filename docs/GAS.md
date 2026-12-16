# Gasto de gas en directo

En **Consumo**, la tarjeta «🔥 Gas» dice lo que se lleva gastado de gas hoy, ayer y este mes (y, si se sabe la
última lectura de la factura, desde ella), en € y en kWh. No hay contador de gas que se pueda leer (está bajo llave y
la distribuidora lo lee cada dos meses), así que el panel lo **estima** con las horas de caldera del termostato
Netatmo.

| | Cómo sale |
|---|---|
| Horas de caldera | API de Netatmo: `getmeasure` del termostato (NATherm1), `sum_boiler_on` por día. Las mismas que la app de Netatmo; el panel las pide cada 10 minutos |
| kWh de gas | horas × `kwh_por_hora` (8) + `agua_caliente_kwh_dia` (1). Hoy, el agua caliente en proporción a lo que va de día |
| € | kWh × (término variable de la TUR + impuesto sobre hidrocarburos de ese día, de `app/gas.yaml`) × 1,21 |
| «con fijos» | más el término fijo de la TUR (`fijo_eur_mes` en `app/gas.yaml`) y el alquiler del contador, con IVA, por días |

Los 8 kWh por hora salen de cruzar las facturas de 2025-2026 con las horas de Netatmo: 7,8–8,4 en los cuatro periodos
con calefacción (tabla en [CALEFACCION.md](CALEFACCION.md#facturas-de-gas-y-horas-de-caldera)). Cuando llegue cada
factura se puede comprobar: «desde la lectura» debería dar cerca de sus kWh.

Es la única llamada del panel directamente a Netatmo; la calefacción de la vista Casa sigue yendo por Home
Assistant. Solo lee (permiso `read_thermostat`).

## Puesta en marcha

1. En [dev.netatmo.com](https://dev.netatmo.com) → *My apps* → **Create**, una app nueva solo para el panel (p. ej.
   «Panel cocina»). Mejor no reutilizar la de Home Assistant: cada app lleva sus propios tokens y así no se pisan.
2. En la página de la app, apunta el *client ID* y el *client secret*.
3. Más abajo, **Token generator**: marca solo `read_thermostat` → *Generate Token* → acepta en la ventana de Netatmo.
   Copia el **refresh token** (el *access token* caduca a las 3 horas; no hace falta).
4. En Portainer, en el stack del panel: `NETATMO_CLIENT_ID`, `NETATMO_CLIENT_SECRET` y `NETATMO_REFRESH_TOKEN`
   (copia en Bitwarden → ZIMA_OS). Actualiza el stack.

La primera vez baja el último año y pico de horas; luego, cada 10 minutos, los dos últimos días.

Netatmo cambia el token de refresco al usarlo. El panel guarda el último en `/data/gas.json` (solo lo lee el
contenedor) y lo usa a partir de ahí; si en Portainer se pone otro distinto, vuelve a empezar con ese. La tablet
nunca recibe tokens ni identificadores de los aparatos.

## Ajustes

Todo opcional en `config.yaml`:

```yaml
gas:
  kwh_por_hora: 8.0               # kWh de gas por hora de caldera encendida
  agua_caliente_kwh_dia: 1.0      # 0,4–1,5 según las facturas de verano
  alquiler_contador_eur_mes: 0.58 # «Alquiler equipos de medida» de la factura
  lectura: 2026-12-03             # última lectura de la factura: añade «desde la lectura»
```

`lectura` se cambia con cada factura (cada dos meses, la fecha de «Lectura actual»).

## Resolución de problemas

| Síntoma | Qué pasa |
|---|---|
| No sale la tarjeta | Faltan las tres variables NETATMO_* en Portainer |
| «Netatmo no acepta el token de refresco o la app» | El token se ha revocado (p. ej. al generar otro en otra parte) o el client ID/secret no son de la misma app: genera otro en *Token generator* y cámbialo en Portainer |
| «el token necesita el permiso read_thermostat» | Se generó sin ese permiso |
| «No hay termostato Netatmo (NATherm1)» | La cuenta no tiene el termostato de la caldera |

El estado está en `/api/salud` → `gas_netatmo`; si falla más de 6 horas, sale en Avisos.
