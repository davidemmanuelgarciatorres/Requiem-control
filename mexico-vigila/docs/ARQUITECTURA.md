# Arquitectura

```
          Teléfono / navegador
                 │  HTTPS
   ┌─────────────▼──────────────┐        ┌──────────────────────────────┐
   │ Interfaz React (Vite)      │        │ Versión estática (Pages)     │
   │ HashRouter · Leaflet · OSM │        │ mismo código, VITE_STATIC_MODE│
   └─────────────┬──────────────┘        │ lee /static-api/*.json       │
                 │ /api (JSON)            └──────────────▲───────────────┘
   ┌─────────────▼──────────────┐                       │ scripts/export_static.py
   │ API FastAPI                │───────────────────────┘ (solo información pública)
   │  api/      rutas           │
   │  core/     config, cifrado, BD, seguridad, retención, evidencias
   │  analysis/ estadística, riesgo, documentos, clasificador, límites éticos
   └──────┬─────────────┬───────┘
          │             │
   SQLite (WAL, FTS5)   Evidencias cifradas (MV_STORAGE_DIR, fuera del repo)
   campos sensibles cifrados
          ▲
   data/processed (CSV oficiales normalizados)  ◄── scripts/ingest_sesnsp.py ◄── datos abiertos SESNSP
   data/demo      (FICTICIO, etiquetado)
```

## Módulos del servidor (`backend/app`)

| Archivo | Responsabilidad |
|---|---|
| `main.py` | Crea la aplicación, CORS, encabezados de seguridad, límite de tamaño, manejo de errores sin eco de datos. |
| `core/config.py` | Variables de entorno `MV_*`. |
| `core/crypto.py` | Cifrado Fernet, huella HMAC de códigos de seguimiento, generación de códigos. |
| `core/db.py` | SQLite con migraciones versionadas (`PRAGMA user_version`), `secure_delete`, transacciones. |
| `core/security.py` | Contraseñas (scrypt), sesiones (token aleatorio, guardado como hash), límite de frecuencia, auditoría, saneamiento. |
| `core/evidence.py` | Detección de tipo por contenido, limpieza de metadatos, cifrado y borrado seguro. |
| `core/retention.py` | Política de retención. |
| `core/catalogs.py` | Catálogos cerrados (estados INEGI, categorías, estados del reporte, calificaciones…). |
| `core/seed.py` | Carga de la demostración ficticia (`is_demo = 1`). |
| `api/reports.py` | Registro, seguimiento, agregados con k-anonimato y moderación. |
| `api/public.py` | Catálogos, directorio filtrado, estadísticas, riesgo, series, municipal, alertas. |
| `api/documents.py` | Importación, análisis, búsqueda FTS5, comparación. |
| `api/verifications.py` | Verificador con lista obligatoria, fuentes, revisiones y asistente. |
| `api/transparency.py` | Registros, importación CSV, comparación de periodos. |
| `api/auth.py` | Inicio de sesión, bloqueo por intentos, cuentas, auditoría, retención. |
| `analysis/*` | Estadística (Pandas/NumPy), riesgo territorial, análisis documental, clasificador de reportes, límites éticos. |

## Modelo de datos

`users`, `sessions` (hash del token), `audit_log` · `reports` (campos `*_enc` cifrados, `followup_hash`),
`report_history`, `evidence` · `documents`, `document_pages`, `document_fts` (FTS5) · `verifications`,
`verification_sources`, `verification_revisions` · `transparency_records` · `alerts`.

## Roles

| Rol | Puede |
|---|---|
| `moderador` | Ver y cambiar el estado de reportes, descargar evidencias (auditado). |
| `editor` | Verificaciones, documentos, alertas oficiales, transparencia. |
| `admin` | Todo lo anterior, cuentas, bitácora y retención. |

La ciudadanía no necesita cuenta.

## Interfaz (`frontend/src`)

`api/client.js` (cliente y modo estático) · `components/` (diseño, mapa, leyenda, fuente) · `pages/` (una por
módulo; `pages/staff/` para el panel) · `lib/` (validación, formato, paleta de riesgo, catálogos) · carga diferida por
página para teléfonos.

## Decisiones

- **SQLite** en lugar de PostgreSQL: cero costo y cero servicios; adecuado para el volumen esperado. La capa de datos usa
  SQL estándar parametrizado para facilitar migrar a PostgreSQL cuando exista infraestructura gratuita.
- **Análisis por reglas y estadística local** en lugar de modelos de lenguaje de pago: explicable, reproducible y sin
  enviar datos a terceros.
- **HashRouter**: funciona en GitHub Pages sin configuración del servidor.
