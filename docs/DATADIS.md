# Contador de la luz (Datadis)

La tarjeta **Contador** de la vista Consumo enseña lo que mide el contador de la distribuidora (i-DE), que es lo que
luego se factura. Lo baja de [Datadis](https://datadis.es), la plataforma común de las distribuidoras, con su API
privada (la misma cuenta con la que se entra en la web).

| Qué | De dónde |
|---|---|
| kWh de este mes y del anterior, y su reparto por periodos (valle, llano, punta) | Consumo horario del contador |
| € de la energía | Cada hora × PVPC de esa hora (REE) × impuesto eléctrico × IVA |
| Factura estimada del mes (opcional) | La energía llevada al mes entero + los términos fijos de config.yaml, con impuestos |
| Potencia máxima de cada mes en P1 (punta y llano) y P2 (valle) | Maxímetro del contador |
| Potencia contratada | Contrato en Datadis, o `datadis.potencia_contratada` de config.yaml (manda) |

**No es tiempo real.** La distribuidora sube las lecturas con uno o dos días de retraso, y a veces un día sale primero
como *estimado* y se corrige después (la tarjeta dice «con días estimados»). Para lo de ahora están las otras
tarjetas de Consumo (Shelly y V2C).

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
     termino_potencia_eur_kw_dia: {p1: 0.0, p2: 0.0}   # de la factura, sin impuestos: activa la factura estimada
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
