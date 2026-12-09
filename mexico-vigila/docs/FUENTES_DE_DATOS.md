# Fuentes de datos

**No existen conexiones gubernamentales en tiempo real.** Las fuentes se consultan en sus publicaciones oficiales,
se descargan manualmente o con scripts, y se cargan con su fecha de corte. Desde el entorno donde se desarrolló esta
versión los sitios gubernamentales no eran accesibles, por lo que **ningún dato oficial viene precargado**: la
plataforma usa datos ficticios hasta que alguien ejecute la ingesta.

| Fuente | Qué aporta | Acceso público | Estado en MÉXICO VIGILA |
|---|---|---|---|
| SESNSP — Incidencia delictiva del fuero común (estatal y municipal) | Homicidios, extorsiones, robos, etc. por mes | Datos abiertos (CSV) en el portal del Secretariado Ejecutivo y datos.gob.mx | `scripts/ingest_sesnsp.py` lo convierte. |
| Comisión Nacional de Búsqueda — RNPDNO (versión pública) | Personas desaparecidas y no localizadas | Consulta web; no ofrece un CSV con el formato del SESNSP | Requiere normalizar a `state_code,year,month,count,source` y pasar con `--desapariciones`. |
| INEGI — Censo de Población y Vivienda; CONAPO — proyecciones | Población por estado (denominador de tasas) | Descarga de tabulados | CSV `state_code,year,population,source` para `--poblacion`. |
| INEGI — Marco Geoestadístico | Límites oficiales estatales y municipales | Descarga (shapefile) | Se usa Natural Earth simplificado; el marco oficial puede sustituirlo con `scripts/build_geojson.py` adaptado. |
| INEGI — ENVIPE | Cifra negra y percepción | Tabulados | Pendiente (citada en la metodología). |
| FGR, fiscalías estatales | Informes, comunicados | Sitios oficiales | Importación manual al módulo de documentos. |
| Diario Oficial de la Federación | Normativa | Sitio oficial | Importación manual de documentos. |
| Auditoría Superior de la Federación | Informes de auditoría | Sitio oficial | Documentos + registros de transparencia (CSV). |
| Plataforma Nacional de Transparencia | Contratos, solicitudes | Consulta web y descargas | Registros de transparencia (CSV). |
| Gobiernos estatales | Informes y presupuestos | Sitios oficiales | Documentos + transparencia. |
| Natural Earth | Geometría de estados | Dominio público | Incluida (`data/geo`). |
| OpenStreetMap | Mapa base | ODbL, política de uso de mosaicos | Mosaicos con atribución; para tráfico alto use un servidor propio o un proveedor gratuito compatible. |

## Ingesta del SESNSP

```bash
# 1. Descargue el CSV estatal oficial (nueva metodología) a data/raw/
# 2. Prepare el CSV de población
python scripts/ingest_sesnsp.py \
  --estatal data/raw/IDEFC_NM.csv \
  --poblacion data/raw/poblacion.csv \
  --corte 2026-11-20 --url "https://(URL oficial de descarga)"
# 3. Reinicie la API: se usarán los datos oficiales y desaparecerá el aviso de demostración.
```

El mapeo de indicadores (por ejemplo, «Homicidio doloso» = subtipo *Homicidio doloso*) está en `MAPPING` dentro del
script. Si el SESNSP cambia nombres de columnas, el script se detiene con un mensaje explicativo.
