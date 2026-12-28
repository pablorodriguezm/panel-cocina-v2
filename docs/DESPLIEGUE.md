# Despliegue: GitHub → ZimaOS

```
 rama de trabajo ──PR──► main ──► GitHub Actions: pruebas + imagen sha-xxxxxxx en ghcr.io
                                                   └─► commit en deploy/portainer-compose.yml con esa etiqueta
                                                                              │
                                    Portainer en ZimaOS (sondea el repo) ◄────┘  ve el commit y redespliega
```

Nadie entra en el servidor para desplegar: se trabaja en ramas, se fusiona a `main` y Portainer se actualiza solo.

## Ramas

- `main` es lo que está en la tablet. No se trabaja directamente en ella.
- Cada cambio, en su rama (`feature/…`, o `claude/…` si la crea Claude Code) con su pull request.
- Las pruebas se ejecutan en cada push y en cada PR; la imagen solo se construye al fusionar en `main`.
- Recomendado: en GitHub → Settings → Branches, protege `main` y exige que pasen las pruebas antes de fusionar.

## Una sola vez

### 1. Configuración en el servidor

Por SSH en ZimaOS (o con el gestor de archivos):

```sh
mkdir -p /DATA/AppData/panel-cocina/config
# copia ahí config/config.example.yaml como config.yaml y ajústalo
```

### 2. La imagen

Al primer push a `main`, GitHub Actions publica `ghcr.io/<usuario>/panel-cocina`. Si el repositorio es privado,
la imagen también: o la haces pública (GitHub → tu perfil → Packages → panel-cocina → Package settings →
Change visibility; no lleva secretos), o añades en Portainer el registro `ghcr.io` con tu usuario y un token con
permiso `read:packages`.

### 3. El stack en Portainer

Stacks → **Add stack** → **Repository**:

- Repository URL: `https://github.com/<usuario>/panel-cocina`
- Reference: `refs/heads/main`
- Compose path: `deploy/portainer-compose.yml`
- Si el repositorio es privado: **Authentication** con tu usuario y un token de GitHub de solo lectura
  (fine-grained, solo este repositorio, permiso *Contents: Read*).
- **Environment variables:** `HA_TOKEN`, `PANEL_TOKEN`, `PANEL_PORT=8090` y, opcionales, `SHELLY_TARIFA_URL`
  (precio de la luz para la app de Shelly, ver [SHELLY.md](SHELLY.md)) e `IPTV_SERVIDOR`, `IPTV_USUARIO` e
  `IPTV_CLAVE` («Mi lista» de la pestaña TV, ver [TV.md](TV.md)), y `OVERCAST_EMAIL` y `OVERCAST_CLAVE` (podcasts,
  ver [PODCASTS.md](PODCASTS.md)), y `DATADIS_USUARIO` y `DATADIS_CLAVE` (lo que mide el contador de la luz,
  ver [DATADIS.md](DATADIS.md)), y `NETATMO_CLIENT_ID`, `NETATMO_CLIENT_SECRET` y `NETATMO_REFRESH_TOKEN` (gasto de
  gas con las horas de caldera, ver [GAS.md](GAS.md)), y `CASA_CLAVE_PABLO` y `CASA_CLAVE_RIM` (la casa completa en
  `/casa`, ver [CASA-COMPLETA.md](CASA-COMPLETA.md)), y `TICKETS_IMAP_SERVIDOR`, `TICKETS_IMAP_USUARIO` y
  `TICKETS_IMAP_CLAVE` (los tickets de Mercadona del correo), y `DIA_USUARIO` y `DIA_CLAVE` (los de DÍA, ver [TICKETS.md](TICKETS.md)).
- **GitOps updates:** activado, **Polling** cada 5 minutos.

Portainer CE no tiene «Re-pull image» (es de la edición Business), así que con una etiqueta fija como `latest`
nunca se enteraría de una imagen nueva. Por eso el workflow, después de publicar la imagen, escribe su etiqueta
concreta (`sha-xxxxxxx`) en la línea `image:` de `deploy/portainer-compose.yml` y hace commit con `[skip ci]`.
Portainer ve ese commit en el siguiente sondeo y redespliega. No edites esa línea a mano.

## Sin Portainer

Con la app de ZimaOS (App Store → «+» → Instalar app personalizada) importando `deploy/portainer-compose.yml`
con las variables puestas a mano. Para actualizar: botón de actualizar la app, o por SSH
`docker compose pull && docker compose up -d`.

## Comprobar

- `http://<ip-de-zimaos>:8090/api/salud`: qué fuente funciona y cuál no.
- En Portainer → Containers → panel-cocina → Logs.
