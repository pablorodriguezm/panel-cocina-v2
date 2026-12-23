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
- **Previsión:** lo que más mueve el precio es cuánto viento y sol hay y si es laborable. Se ajusta con los últimos 90 días
  (los recientes pesan más): viento en 8 zonas de parques eólicos, sol en 6 zonas de plantas solares, sábado, y
  domingo o festivo. El tiempo, pasado y previsto, viene de Open-Meteo.

## El consejo

«Mejor esperar: el domingo» solo sale si ese día baja del mejor precio ya conocido (hoy o mañana) más de lo que la
previsión suele fallar, y nunca por menos de 1 céntimo. «Suele fallar» se calcula con las cuatro últimas semanas:
qué habría previsto cada día con los precios que se sabían entonces. Usa el tiempo que hizo de verdad, así que a varios
días vista el error real es algo mayor.

Solo aconseja. El cargador (`docs/CARGADOR.md`) sigue con el tramo de «Mejores horas», que solo usa precios
publicados: si quieres esperar, no enchufes el coche o ponlo en «Manual» y páusalo en la app de V2C.

## Cuánto acierta

Prueba con los precios reales del 30 de diciembre de 2025 al 16 de diciembre de 2026 (352 días), prediciendo cada día
a las 15:00 solo con lo que se sabía. En vez del tiempo se usó la producción eólica y solar real, con un error añadido
que crece cada día (8 % del viento y 4 % del sol por día):

| | Resultado |
|---|---|
| Error en mañana (con el mayorista) | 0,5 céntimos |
| Error a 2 días / a 6 días | 1,8 / 2,5 céntimos (precio medio: 8,4) |
| Sábado a las 15:00, ¿el domingo es más barato? | acierta el 88 %; el 100 % de los 37 sábados con más de 1 céntimo de diferencia |
| Cuando aconseja esperar a un día previsto | acierta el 90 %; ahorra 4,1 céntimos/kWh de media; el peor caso, 6,7 más caro |

Falta repetirla con el viento y el sol de Open-Meteo, que es lo que usa el panel: puede fallar algo más.

## Funcionamiento

Corre en segundo plano cada 30 minutos; el tiempo, cada 3 horas. Los precios se guardan en `/data/precios.json`: la
primera vez baja tres meses de REE, y hasta que acaba la tarjeta no sale. Si Open-Meteo no contesta, salen solo los
días con precio y «Sin previsión todavía». Los fallos van al registro como `panel.prevision`.
