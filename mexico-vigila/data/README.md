# Datos

| Carpeta | Contenido | ¿En Git? |
|---|---|---|
| `demo/` | Datos **FICTICIOS** de demostración (estadísticas, alertas, verificación, documentos, transparencia). Generados con `scripts/generate_demo_data.py` o escritos a mano; todos dicen «ficticio» o «DEMOSTRACIÓN». | Sí |
| `directory/` | Directorio de instituciones. Los contactos solo se publican cuando su estado es `verificado` o `referencia_publica`. | Sí |
| `geo/` | Geometría simplificada de las 32 entidades (Natural Earth, dominio público). | Sí |
| `raw/` | Archivos oficiales descargados. | **No** |
| `processed/` | Datos oficiales normalizados por los scripts de ingesta. | **No** |

Nunca coloque en esta carpeta reportes ciudadanos, evidencias ni datos personales.
