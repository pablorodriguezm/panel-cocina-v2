# Contador de la luz (Datadis)

La tarjeta **Contador** de la vista Consumo enseña lo que mide el contador de la distribuidora (i-DE), que es lo que
luego se factura. Lo baja de [Datadis](https://datadis.es), la plataforma común de las distribuidoras, con su API
privada (la misma cuenta con la que se entra en la web).

| Qué | De dónde |
|---|---|
| kWh del periodo en curso y del anterior, y su reparto por periodos (valle, llano, punta) | Consumo horario del contador |
| € de la energía | Cada hora × PVPC de esa hora (REE) × impuesto eléctrico × IVA |
| Factura estimada (opcional) | La energía + los términos fijos de config.yaml, con impuestos: la del periodo anterior completa y la del de ahora llevada al cierre |
| Potencia máxima de cada mes en P1 (punta y llano) y P2 (valle) | Maxímetro del contador |
| Potencia contratada | Contrato en Datadis, o `datadis.potencia_contratada` de config.yaml (manda) |

**No es tiempo real.** La distribuidora sube las lecturas con uno o dos días de retraso, y a veces un día sale primero
como *estimado* y se corrige después (la tarjeta dice «días estimados»). Para lo de ahora están las otras
tarjetas de Consumo (Shelly y V2C).

## Por meses o por facturas

Sin más, la tarjeta compara **este mes** con el **mes pasado** (meses naturales). Con `datadis.dia_inicio_factura`
compara la **factura en curso** con la **última factura**, de ese día del mes al anterior del mes siguiente
(con 25: del 25 de noviembre al 24 de diciembre), para poner las cifras al lado de cada factura.

Datadis no da las fechas de lectura, así que el día es fijo: si la distribuidora lee un día antes o después (la
factura del 27/11/2026 iba del 26 de octubre al 24 de noviembre), el periodo se desvía ese día. Un 31 en un mes más
corto es su último día.

Con los términos fijos en config.yaml, cada bloque dice además la factura entera:

- **Última factura: «≈ X € con fijos».** Es la cuenta de la factura con los días que tiene Datadis, para comparar con
  la de verdad. Con la del 27/11/2026 da 132,78 € frente a 132,83 €: el bono social también paga impuesto eléctrico y
  aquí va en `otros_eur_dia`, sin él.
- **Factura en curso: «≈ X € al cierre».** La energía de los días que van, llevada a todo el periodo, más los fijos.

Los términos fijos están en la página 2 de la factura («Desglose»):

| Clave | Qué sumar de la factura |
|---|---|
| `termino_potencia_eur_kw_dia.p1` | Peajes potencia P1 + cargos potencia P1 + margen de comercialización fijo (€/kW día) |
| `termino_potencia_eur_kw_dia.p2` | Peajes potencia P2 + cargos potencia P2 (€/kW día) |
| `otros_eur_dia` | Bono social (€/día) + alquiler del contador (€/día) |

### Al cambiar de precio, normalmente en enero

No borres el precio viejo: añade el nuevo con la fecha desde la que vale. Cada día se cuenta con el suyo, así que la
factura que empieza en diciembre y acaba en enero sale bien, y la anterior no cambia.

```yaml
datadis:
  termino_potencia_eur_kw_dia:
    - {p1: 0.084432, p2: 0.001988}                      # sin «desde»: el que valía hasta ahora
    - {desde: 2027-01-01, p1: 0.0, p2: 0.0}             # el nuevo, de la primera factura de 2027
  otros_eur_dia:
    - {eur: 0.051318}
    - {desde: 2027-01-01, eur: 0.0}
```

Un solo valor, como hasta ahora, sigue valiendo para todas las fechas. Si a un periodo le falta el precio de algún día,
no sale su factura estimada.

## Potencia máxima

Cada fila (P1 y P2) enseña el pico del mes, cuándo fue, y una raya con la potencia contratada:

- **verde**: por debajo del 90 % de la contratada;
- **ámbar**: entre el 90 % y el 100 %;
- **rojo**: por encima. Con contador inteligente se tolera algo de exceso un rato antes de cortar, pero si pasa a
  menudo conviene subir la potencia de ese periodo (o que el V2C regule más abajo).

Debajo, los picos de los dos meses anteriores. `/api/contador` trae también `potencia_12m`, el pico de cada periodo
en el último año: es lo que hay que mirar antes de **bajar** la potencia contratada.

## Puesta en marcha

1. En Portainer, en el stack del panel, añade las variables `DATADIS_USUARIO` (el NIF del titular) y
   `DATADIS_CLAVE` (la clave de datadis.es). Son secretos: solo en Portainer (copia en Bitwarden).
2. Opcional, en config.yaml:

   ```yaml
   datadis:
     # cups: ES00...                          # solo si la cuenta tiene más de un suministro
     # potencia_contratada: {p1: 4.5, p2: 7}  # kW; si no, la del contrato en Datadis
     dia_inicio_factura: 25                     # comparar por facturas y no por meses naturales
     termino_potencia_eur_kw_dia: {p1: 0.0, p2: 0.0}   # de la factura, sin impuestos: activa la factura estimada (ver arriba)
     otros_eur_dia: 0.0                                # alquiler del contador y bono social, € al día
   ```

3. Redespliega. La primera vez baja el último año (tarda: Datadis es lento).

## Cómo se pide

- Inicio de sesión: `POST https://datadis.es/nikola-auth/tokens/login` con `username` y `password`; devuelve el token
  que va en `Authorization: Bearer` en lo demás. Si caduca (401), se entra otra vez.
- `api-private/api/get-supplies` (CUPS, distribuidora y tipo de punto), `get-contract-detail` (potencias),
  `get-consumption-data` (`measurementType=0`, horario; fechas `AAAA/MM`) y `get-max-power`.
- Una vez al día, a partir de las 7:00 (cuando suele estar el día anterior). Pide el mes en curso y, hasta el día 5,
  también el anterior, que se cierra tarde. Si falla, reintenta a la hora.
- Datadis da la hora en la que **acaba** cada lectura («01:00» es de 00:00 a 01:00) y el maxímetro en W.
- Lo bajado se guarda en `/data/datadis.json` (400 días). El CUPS no sale del servidor: ni en `/api/contador` ni en
  `/api/salud`.

## Problemas

| Síntoma | Qué mirar |
|---|---|
| No sale la tarjeta | Faltan `DATADIS_USUARIO` o `DATADIS_CLAVE` en Portainer. |
| «Datadis no acepta el usuario o la clave» | Entra en datadis.es con ellos; si cambiaste la clave, actualízala en Portainer. |
| «demasiadas consultas» | Datadis limita las consultas por suministro; espera y se reintenta solo. |
| Aviso «No llegan los datos del contador» | Más de 2 días sin poder bajar nada. `/api/salud` → `datadis`. |
| Los € salen vacíos | Falta el PVPC de alguna hora (REE no contestó): se recalcula en la siguiente descarga. |
| Potencia contratada rara | Ponla en `datadis.potencia_contratada`. |
