# Previsión de la luz: «Próximos días»

Tarjeta de la vista Energía: el precio de hoy y los seis días siguientes, y si compensa esperar para cargar el coche.
Código en `app/prevision.py`. No hay que configurar nada ni hace falta ninguna clave.

Cada barra es la media de las **5 horas más baratas** de ese día, en €/kWh de PVPC sin impuestos, como en «Luz hoy».
De hoy solo cuentan las horas que quedan.

## De dónde sale cada día

| Día | Origen | En la tarjeta |
|---|---|---|
| Hoy, y mañana desde las 20:30 | PVPC publicado por REE | Barra lisa |
| Mañana, entre las 14:00 y las 20:30 | Precio mayorista, que REE da en la misma consulta | Rayada, con `~` |
| El resto | Previsión propia | Rayada, con `~` |

- **Del mayorista al PVPC:** se ajusta con las dos últimas semanas: precio mayorista de la hora, media del día (una
  parte del PVPC va a precio de futuros) y peajes del periodo.
- **Previsión:** lo que más mueve el precio es cuánto viento y sol hay y si es laborable. Para cada hora se prevé el
  precio mayorista con el viento en 8 zonas de parques eólicos, el sol en 6 zonas de plantas solares, sábado, y domingo o
  festivo; después se pasa a PVPC con los peajes de esa hora. Se ajusta con los últimos 90 días, y lo reciente pesa más
  (un día de hace diez pesa la mitad). El tiempo, pasado y previsto, viene de Open-Meteo.

## El consejo

«Mejor esperar: el domingo» solo sale si ese día baja del mejor precio ya conocido (hoy o mañana) más de lo que la
previsión suele fallar, y nunca por menos de 1 céntimo. «Suele fallar» es el mayor de dos errores de las cuatro últimas
semanas:

- El de rehacer lo que se habría previsto cada día con los precios de entonces. Usa el tiempo que hizo, no el que se
  esperaba, así que sale optimista.
- El de las previsiones que el panel enseñó de verdad: guarda la primera de cada día y la compara con el precio
  publicado. Cuenta desde que hay 20 cumplidas (algo más de una semana).

Solo aconseja. El cargador (`docs/CARGADOR.md`) sigue con el tramo de «Mejores horas», que solo usa precios
publicados: si quieres esperar, no enchufes el coche o ponlo en «Manual» y páusalo en la app de V2C.

## Cuánto acierta

Prueba con los precios reales de diciembre de 2025 a diciembre de 2026 (375 días), previendo de 2 a 6 días vista. En vez
del tiempo se usó la producción eólica y solar real, con un error añadido que crece cada día. Céntimos/kWh:

| | Primera versión (por días) | Ahora (por horas) |
|---|---|---|
| Error medio | 2,0 | 1,8 |
| Sábados, domingos y festivos | 2,0 | 1,8 |
| Desde el 10 de noviembre de 2026 (precios altos) | 3,7 | 2,9 |
| Lo que se paga de más por no elegir el mejor día | 0,7 | 0,7 |

### Frente a V2C

Previsiones de la tarde del 23 de diciembre de 2026 (lunes y martes, precio estimado con el mayorista):

| | Real | V2C | Panel (primera versión) | Panel (ahora) |
|---|---|---|---|---|
| Vie 25 | 0,102 | 0,08 | 0,15 | 0,14 |
| Sáb 26 | 0,110 | 0,11 | 0,14 | 0,15 |
| Dom 27 | 0,063 | 0,06 | 0,13 | 0,13 |
| Lun 28 | 0,094 | 0,15 | 0,13 | 0,15 |
| Mar 29 | 0,116 | 0,19 | 0,17 | 0,18 |
| Error medio (céntimos) | | 3,1 | 4,7 | 5,4 |

La versión por horas no arregla esa semana, que fue más barata de lo que explicaban el viento y el sol.

### Probado y descartado

- Un índice de demanda con las bajadas de Navidad de 2024 y 2025: no mejora nada, tampoco en Navidad.
- Ajustar el precio a la demanda que no cubren el viento y el sol: igual o peor.
- Corregir con el error de los últimos días: mejora esa semana, pero no el año.
- Más variables para pasar del mayorista al PVPC: de 0,44 a 0,41 céntimos de error, no compensa.

## Funcionamiento

Corre en segundo plano cada 30 minutos; el tiempo, cada 3 horas. Los precios y lo previsto se guardan en `/data/precios.json`: la
primera vez baja tres meses de REE, y hasta que acaba la tarjeta no sale. Si Open-Meteo no contesta, salen solo los
días con precio y «Sin previsión todavía». Los fallos van al registro como `panel.prevision`.
