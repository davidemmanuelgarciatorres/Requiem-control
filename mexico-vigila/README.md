# MÉXICO VIGILA

> **Prevenir antes que lamentar. Información para proteger vidas.**

Plataforma ciudadana **independiente, gratuita, sin fines de lucro y de código abierto** para la prevención de la
violencia, la protección de personas vulnerables, la consulta de información oficial y la transparencia
gubernamental en México.

> ⚠️ **En una emergencia llame al 911.** Denuncia anónima: **089**. MÉXICO VIGILA no es una autoridad, no atiende
> emergencias y un registro en la plataforma **no** es una denuncia formal.

## Misión

Que la ciudadanía tenga acceso a información confiable, pueda comunicar señales de peligro y encuentre mecanismos de
protección antes de que una situación termine en tragedia. Prioridades, en orden: protección de vidas, prevención
temprana, protección de denunciantes, información verificable, transparencia, independencia política, acceso gratuito
y código abierto.

## Funcionalidades

| Módulo | Qué hace | Estado |
|---|---|---|
| **Inicio (dashboard)** | Indicadores nacionales con series, mapa de riesgo, alertas oficiales, reportes, verificaciones, documentos y últimas actualizaciones. Cada bloque muestra fuente y fecha. | Funcional |
| **Reportes ciudadanos** | Registro anónimo (10 categorías), sin exigir pruebas; evidencias (foto, video, PDF) con limpieza de metadatos; código de seguimiento; aviso de emergencia; cifrado en reposo; nada se publica. | Funcional |
| **Moderación** | Panel con cuentas y roles; ciclo *Información inicial → Pendiente de verificación → Corroborada → Canalizada → Cerrada*; notas públicas e internas; descarga de evidencias auditada. | Funcional |
| **Directorio** | 911, 089, FGR, CNB, CEAV, Protección Civil, 32 fiscalías estatales y 32 comisiones locales de búsqueda, con competencia, procedimiento y cobertura. **Solo se muestran contactos verificados.** | Funcional · contactos por verificar |
| **Mapa nacional** | Leaflet + OpenStreetMap + GeoJSON de 32 estados. Capas: homicidios, desapariciones, extorsiones, robos, alertas oficiales, protección civil, estadísticas municipales. Filtros: estado, periodo, tipo de delito, institución de origen. Riesgo estadístico bajo / moderado / elevado / información insuficiente, con explicación. | Funcional |
| **Inteligencia documental** | Importar PDF/TXT, extraer texto por página, fechas, cifras, resumen con citas, clasificación, comparación entre documentos, búsqueda de texto completo y detección de información faltante. | Funcional |
| **Verificador** | Proceso obligatorio de 8 pasos, 6 calificaciones, opiniones no calificables, fuentes con página, historial público de correcciones y asistente que busca evidencia en los documentos. | Funcional |
| **Transparencia** | Presupuestos, contratos, auditorías, informes; comparación entre periodos sin interpretar variaciones como irregularidades. | Funcional |
| **Versión estática** | Exportación de lo público para GitHub Pages / Cloudflare Pages (consulta sin servidor). | Funcional |

Mientras no se carguen datos oficiales, la plataforma usa **datos de demostración FICTICIOS**, señalados en toda la
interfaz. Ver [Limitaciones](docs/LIMITACIONES.md).

## Tecnologías (todas gratuitas y libres)

- **Interfaz:** React 19, JavaScript, HTML, CSS, Vite, React Router, Leaflet, OpenStreetMap.
- **Servidor:** Python 3.11+, FastAPI, SQLite (FTS5), Pydantic, cryptography (Fernet), Pillow, pypdf.
- **Análisis:** Pandas, NumPy y reglas locales (sin servicios de IA de pago).
- **Pruebas:** pytest, Vitest, Testing Library, Playwright, axe-core.
- **Infraestructura:** GitHub, GitHub Actions, GitHub Pages o Cloudflare Pages.

## Estructura

```
mexico-vigila/
├── backend/            API FastAPI (app/api, app/core, app/analysis)
├── frontend/           Interfaz React + Leaflet (src/, e2e/)
├── data/               demo (ficticio), directory, geo; raw/processed fuera de Git
├── docs/               arquitectura, metodología, fuentes, seguridad, despliegue, limitaciones
├── tests/backend/      pruebas del servidor (pytest)
├── scripts/            ingesta oficial, demo, usuarios, retención, exportación, revisión de secretos
└── .github/workflows/  integración continua y publicación manual en Pages
```

## Instalación y ejecución local

Requisitos: Python ≥ 3.11 y Node.js ≥ 20.

```bash
# 1) Servidor
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp ../.env.example ../.env        # opcional; sin MV_ENCRYPTION_KEY se crea una clave SOLO de desarrollo en var/
.venv/bin/uvicorn app.main:app --reload --port 8000 --no-access-log
# Documentación interactiva: http://localhost:8000/api/docs

# 2) Interfaz (otra terminal)
cd frontend
npm install
npm run dev                       # http://localhost:5173 (proxy /api → :8000)

# 3) Cuenta del equipo (moderación / edición / administración)
backend/.venv/bin/python scripts/create_user.py admin1 admin
```

`--no-access-log` evita que el servidor registre direcciones IP de quien reporta.

## Configuración

Todas las variables están en [`.env.example`](.env.example). Las más importantes:

| Variable | Uso |
|---|---|
| `MV_ENCRYPTION_KEY` | Clave Fernet para cifrar reportes y evidencias. **Obligatoria en producción.** |
| `MV_DEMO_DATA` | `true` carga datos ficticios de demostración; use `false` en producción. |
| `MV_DB_PATH`, `MV_STORAGE_DIR` | Base de datos y evidencias cifradas, siempre fuera del repositorio. |
| `MV_RETENTION_DAYS` | Días que se conserva un reporte cerrado antes de eliminarse. |

Datos oficiales: descargue el archivo de incidencia delictiva del SESNSP y ejecute
`scripts/ingest_sesnsp.py` (ver [docs/FUENTES_DE_DATOS.md](docs/FUENTES_DE_DATOS.md)).

## Pruebas

```bash
cd backend  && .venv/bin/ruff check app && .venv/bin/python -m pytest        # 86 pruebas
cd frontend && npm run lint && npm test && npm run build                      # 22 pruebas
cd frontend && npm run e2e         # 31 pruebas en Android (Pixel 7) y escritorio, con axe (WCAG 2 AA)
bash scripts/check_secrets.sh      # revisión previa a publicar
```

Las pruebas usan únicamente datos ficticios.

## Contribuir

Lea [CONTRIBUTING.md](CONTRIBUTING.md) y el [Código de conducta](CODE_OF_CONDUCT.md). Para vulnerabilidades, **no abra un
issue público**: siga [SECURITY.md](SECURITY.md).

## Limitaciones

Resumen (detalle en [docs/LIMITACIONES.md](docs/LIMITACIONES.md)):

- No hay conexiones gubernamentales en tiempo real; los datos se cargan desde publicaciones oficiales con su fecha de corte.
- Los contactos del directorio, salvo 911 y 089, están **pendientes de verificación** humana y por eso no se muestran.
- El análisis automatizado es local y por reglas: puede equivocarse, indica su confianza y nunca acusa a personas.
- Los videos no se limpian de metadatos automáticamente; los PDF escaneados requieren OCR (no incluido).
- La versión estática (Pages) solo permite consultar: los reportes requieren el servidor.

## Documentación

[Arquitectura](docs/ARQUITECTURA.md) · [Metodología](docs/METODOLOGIA.md) · [Fuentes de datos](docs/FUENTES_DE_DATOS.md) ·
[Seguridad y privacidad](docs/SEGURIDAD_Y_PRIVACIDAD.md) · [Despliegue gratuito](docs/DESPLIEGUE.md) ·
[Plan y fases](docs/PLAN_DE_IMPLEMENTACION.md) · [Limitaciones](docs/LIMITACIONES.md)

## Licencia

[MIT](LICENSE). Datos geográficos: Natural Earth (dominio público). Mapa base: © colaboradores de OpenStreetMap (ODbL).
