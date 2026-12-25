# Cuentas atrás

En **Hoy**, abajo, la tarjeta **⏳ Cuenta atrás** dice cuántos días faltan para lo que esperáis: un viaje, un
cumpleaños, unas vacaciones. Sale solo si hay alguna.

## Cómo se pone una

En la app Calendario del iPhone, en el calendario compartido «RIM Y PABLO», pon **⏳** en el título del evento:
«⏳ Viaje a Lisboa». Vale en cualquier sitio del título. Para quitarla, borra el ⏳.

- En el teclado de emojis, busca «reloj de arena». Valen los dos, ⏳ y ⌛.
- La tarjeta enseña las dos más cercanas; al tocarla, todas (hasta 12), con su fecha.
- Se mira un año por delante. De algo que se repite, como un cumpleaños, cuenta la próxima vez.
- El día del evento pone «Hoy»; al día siguiente desaparece, aunque dure varios días.
- El panel vuelve a mirar el calendario cada 15 minutos, además de lo que tarde Home Assistant en recibirlo de iCloud.

El panel solo lee: los eventos se siguen gestionando en Apple.

## Configuración

Opcional, en config.yaml:

```yaml
cuentas_atras:
  marcas: ["⏳", "⌛"]   # lo que hay que poner en el título; puede ser un texto, como "#faltan"
  dias: 365              # hasta dónde se mira
# cuentas_atras: false   # para quitarlas
```

## Problemas

| Síntoma | Qué mirar |
|---|---|
| No sale | `/api/salud` → `cuentas_atras`: cuántos eventos ha encontrado y el último error. El evento tiene que estar en el calendario de `calendario.entidad` |
| Tarda en salir | iCloud → Home Assistant → panel: puede pasar un rato hasta que llegue |
| Error de tiempo agotado | Un año de calendario puede tardar en contestar; se reintenta cada 5 minutos. Si sigue, baja `dias` |
