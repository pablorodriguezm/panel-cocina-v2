# Fotos en el bloqueo y en los avatares

## Avatares

Cada uno pone la suya desde el móvil, en la **casa completa** (`/casa`), con su clave:

1. Entra en `/casa` y toca tu círculo, arriba a la derecha (**Ajustes**).
2. **Elegir foto**, encuádrala (se arrastra y se amplía) y **Guardar**.

Sale en el bloqueo, en la barra y en `/casa`; la tablet la coge sola en un minuto. **Quitar** vuelve a la inicial.

Del móvil solo sale el recorte: ni la foto entera ni dónde se hizo. Se guarda en `/data/fotos/{usuario}.jpg` (384 px),
dentro de la copia de seguridad, y nunca en el repositorio.

## Bloqueo

De fondo, las fotos de un álbum de **Immich**, al azar y cambiando cada pocos minutos con un fundido. Las verticales
salen enteras a la derecha, sobre ellas mismas desenfocadas. De noche (`pantalla.noche`) no hay fotos. Sin álbum, o si
Immich no contesta, queda el cielo de siempre.

### Configuración

1. En Immich, crea un álbum (por ejemplo «Panel») con las fotos que queráis ver. Los vídeos se ignoran.
2. En Immich → tu avatar → **Ajustes de la cuenta → Claves API**, crea una clave solo con estos permisos:
   `album.read`, `asset.read` y `asset.view`.
3. En Portainer, ponla en `IMMICH_API_KEY` (y una copia en Bitwarden → ZIMA_OS).
4. En `config.yaml`:

   ```yaml
   fotos:
     url: http://192.168.1.34:2283   # Immich, visto desde el contenedor
     album: Panel                    # el nombre del álbum (o su id)
     cada_min: 5                     # cada cuánto cambia la foto
   ```

5. Redespliega el stack. Las fotos que se añadan o se quiten del álbum se ven en media hora.

### Seguridad

La clave no sale del servidor. La tablet recibe claves opacas y solo puede pedir fotos de ese álbum, ya reducidas
(la vista previa de Immich). El panel no tiene PIN: **quien pueda abrirlo ve esas fotos**, así que pon en el álbum solo
las que no os importe tener a la vista.

## Problemas

| Síntoma | Causa | Solución |
|---|---|---|
| Aviso «Immich no acepta la clave» | `IMMICH_API_KEY` mal copiada o borrada en Immich | Crear otra y ponerla en Portainer |
| Aviso «le falta un permiso» | La clave no tiene los tres permisos | Editarla en Immich |
| Aviso «no hay ningún álbum…» | El nombre no coincide, o el álbum es de otra persona y no está compartido | Corregir `fotos.album` o compartirlo con el dueño de la clave |
| Aviso «Immich no contesta» | Dirección o puerto mal, o Immich parado | Abrir `fotos.url` desde el navegador |
| Sale el cielo y no hay ningún aviso | Falta `fotos` en `config.yaml` o `IMMICH_API_KEY` | Revisar los dos; `GET /api/salud` → `fotos` |
| «Esa foto no se puede abrir aquí» al elegir avatar | El navegador no lee ese formato (HEIC en el ordenador) | Hacerlo desde el iPhone o con un JPEG |
