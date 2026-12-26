# ARCHITECTURE — REQUIEM CONTROL

## 1. Visión lógica (objetivo)

```
                 ┌──────────────────────────────┐
  Navegador ───▶ │ Frontend SPA (React + TS)    │  estático (CDN)        ← EXISTE
                 └──────────────┬───────────────┘
                                │ HTTPS / JSON (cookie de sesión, CSRF)
                 ┌──────────────▼───────────────┐
                 │ Backend Python (FastAPI)     │  monolito modular      ← EXISTE (Fase 2)
                 │  ├─ api/ auth, orgs, planes  │  ← EXISTE
                 │  ├─ ingestion/ CSV, XLSX     │  ← EXISTE (Fase 3)
                 │  ├─ agents/ orquestación     │  ← EXISTE (Fase 4)
                 │  ├─ providers IA (mock+Claude)│  ← EXISTE (Fase 4)
                 │  ├─ reporting/               │  ← Fase 5
                 │  └─ integrations/ OAuth      │  ← Fase 6
                 └───────┬──────────────┬───────┘
                         │              │ cola de trabajos (tabla PG → worker)
                 ┌───────▼──────┐ ┌─────▼────────────────┐
                 │ PostgreSQL   │ │ Worker(s) Python     │  análisis y agentes largos (Fase 3+)
                 │ (+ RLS)      │ │ (mismo código base)  │
                 └──────────────┘ └──────────────────────┘
```

Principios: el frontend **nunca** ve credenciales de base de datos ni claves de IA; el backend valida cada
operación, permiso, organización y límite de plan; los procesos pesados salen de la petición síncrona hacia
workers; la separación en servicios solo ocurre cuando la demanda real lo justifique.

## 2. Estructura del repositorio (actual)

```
/
├─ README.md, PROJECT_AUDIT.md, IMPLEMENTATION_PLAN.md, PROJECT_STATUS.md, ARCHITECTURE.md, SECURITY.md
├─ .env.example          plantilla de variables (sin secretos)
├─ backend/
│  ├─ pyproject.toml, requirements*.txt, alembic.ini
│  ├─ app/
│  │  ├─ main.py           FastAPI: middleware de seguridad, manejo de errores, /api/health
│  │  ├─ config.py         configuración por variables de entorno (pydantic-settings)
│  │  ├─ db.py             motor, sesión por petición, set_tenant_context() para RLS
│  │  ├─ models.py         modelo SQLAlchemy 2 tipado
│  │  ├─ schemas.py        contratos Pydantic (entrada estricta: extra="forbid")
│  │  ├─ services.py       sesiones, organizaciones, membresías
│  │  ├─ entitlements.py   límites del plan (servidor)
│  │  ├─ audit.py          registro de auditoría
│  │  ├─ errors.py         errores {"error": {code, message}}
│  │  ├─ security/         passwords (Argon2id), tokens (SHA-256), rate_limit
│  │  ├─ agents/           providers.py, tools.py, data_analyst.py, financial_analyst.py, runner.py, approvals.py
│  │  ├─ ingestion/        validation.py (seguridad), parsing.py (CSV/XLSX), analysis.py (tipos y calidad), service.py
│  │  └─ api/              deps (auth, CSRF, permisos), auth.py, organizations.py, datasets.py, agents.py, serializers.py
│  ├─ migrations/versions/0001_identity_tenancy.py   DDL + políticas RLS + semillas
│  ├─ migrations/versions/0002_data_ingestion.py     archivos, conjuntos y filas (RLS)
│  ├─ migrations/versions/0003_agents.py             agentes, ejecuciones, aprobaciones (RLS)
│  ├─ scripts/init_dev_db.sh                          roles y bases locales
│  └─ tests/               pytest contra PostgreSQL real (API, permisos, aislamiento, RLS)
└─ frontend/
   ├─ index.html, vite.config.ts, playwright.config.ts, eslint.config.js, tsconfig*.json
   ├─ e2e/               pruebas Playwright (ciclo ambiental, responsivo, navegación)
   └─ src/
      ├─ main.tsx, App.tsx, AppRoutes.tsx
      ├─ app/            navigation.ts · preferences.tsx (idioma, movimiento) · auth.tsx (sesión, organización activa)
      ├─ config/         ambient.ts  ← AMBIENT_CYCLE_SECONDS = 120 (fuente única)
      ├─ i18n/           es.ts (fuente, tipada) · en.ts (misma forma, verificada por TS)
      ├─ lib/            api.ts (cliente HTTP + CSRF) · useApi.ts · format.ts (Intl) · storage.ts
      ├─ components/
      │  ├─ layout/      AppShell, Sidebar, MobileDrawer, TopBar, GlobalSearch, AmbientBackground, NavList, Brand
      │  ├─ ui/          Card, Button, Badge/DemoBadge, Popover, ProgressRing, States (Skeleton/Empty/Error)
      │  └─ charts/      AreaChart, Sparkline, Gauge, Heatmap (SVG, accesibles)
      ├─ features/
      │  ├─ dashboard/   DashboardPage, EmptyDashboard, DemoDashboardView, DashboardSkeleton, useDashboardData, demoData
      │  ├─ agents/      catalog.ts (vista previa de especificaciones), AgentsPage
      │  ├─ modules/     ModulePage (plantilla para módulos planificados), PageHeader, NotFoundPage
      │  ├─ auth/        LoginPage, RegisterPage, RequireAuth, errores traducidos
      │  ├─ settings/    preferencias + cuenta, organización, miembros, plan, auditoría, datos
      │  ├─ integrations/, design-system/
      ├─ styles/         tokens.css · base.css · ambient.css · components.css · layout.css · dashboard.css · pages.css
      └─ test/           setup y utilidades de render
```

Módulos previstos en `backend/app/` para fases siguientes (se crearán al implementarlas): `agents/`, `providers/`, `orchestration/`, `reporting/`, `integrations/`.

## 3. Frontend — decisiones clave

- **Rutas** (`react-router-dom`): `AppShell` es el layout; cada ítem de `NAV_SECTIONS` declara `status`
  (`live`/`planned`) y `phase`. Los módulos planificados usan `ModulePage`, que explica qué hará el módulo y cuándo,
  sin simular funcionalidad.
- **Datos del panel**: `useDashboardData(demo, lang, loader)` devuelve `empty | loading | error | ready`. En la
  Fase 1 el estado por defecto es `empty`; solo `?view=demo` carga datos ficticios. En la Fase 2 el `loader`
  se sustituirá por una llamada a la API de la organización activa, sin cambiar los componentes.
- **i18n**: `t` es el diccionario tipado (`t.dashboard.kpi.revenue`); no hay cadenas sueltas en componentes.
- **Diseño**: tokens en `tokens.css`; clases con prefijo `rc-`. Vidrio en tres intensidades (`rc-glass`,
  `--strong`, `--subtle`) con respaldo opaco si no hay `backdrop-filter`.
- **Responsivo**: móvil primero; puntos de corte 640 / 768 / 1024 / 1200 px.

## 4. Fondo ambiental: un planeta girando (la Tierra, Saturno o Marte; 120 s por vuelta)

`config/ambient.ts` (`AMBIENT_CYCLE_SECONDS = 120`, planetas, inclinaciones, anillos de Saturno, tamaño del planeta,
dirección del sol, fps máximos) → `components/planets/PlanetGlobe.tsx` (WebGL2, un solo motor para los tres) +
`specs.ts` (qué dibuja cada planeta) + `earthShader.ts` / `saturnShader.ts` / `marsShader.ts` + `glsl.ts` (piezas
compartidas: triángulo, rotaciones, muestreo equirectangular, ruido) + `planetMath.ts` (fase de rotación y geometría
de la vista, la misma que usan los shaders; la comprueban las pruebas).

- **Elección**: Configuración → «Fondo» (Tierra / Saturno / Marte). Preferencia de interfaz en este navegador
  (`rc.planet`, como el idioma y el movimiento); la Tierra es la predeterminada. `AmbientBackground` monta de nuevo
  el planeta (`key`) al cambiarlo.
- **Sin dependencias**: un único triángulo a pantalla completa; el fragment shader calcula por píxel la intersección
  con el planeta y deshace la inclinación y la rotación diaria. Evitamos three.js (~170 kB) porque no se necesita una
  escena 3D completa.
- **La Tierra**: texturas equirectangulares de la NASA sin costura (`textureGrad`), sol fijo (arriba a la derecha),
  nubes, brillo especular del océano, atmósfera (Fresnel + halo) y **luces de ciudad solo en el lado nocturno**
  (`nightFactor`, con crepúsculo gradual). Sin luz adicional en pantalla.
- **Saturno** (sin imágenes): al iniciar, un shader pinta una vez en la GPU el mapa de nubes (bandas con los colores
  de las fotografías de Cassini, turbulencia estirada en el sentido de los vientos, tormentas que hacen visible el
  giro y el vórtice del polo sur). Cada fotograma: elipsoide achatado (0.098), anillos con sus límites reales
  (C, B, división de Cassini, A, división de Encke) y estructura fina sin moiré, sombra de los anillos sobre el
  planeta y del planeta sobre los anillos, oclusión correcta (delante/detrás) y vista del lado iluminado (≈ 22° de
  apertura). Se ve desde el sur con el eje inclinado hacia la izquierda: la parte más brillante de los anillos cruza
  las esquinas superior derecha e inferior izquierda y deja los títulos de página (arriba a la izquierda) sobre cielo
  oscuro. Lienzo apaisado 16:10 para que quepan los anillos.
- **Marte** (sin imágenes): mapa generado una vez en la GPU con ocres y óxidos, regiones oscuras de albedo, cuencas
  (Hellas, Argyre, Isidis), volcanes de Tharsis y monte Olimpo, Valles Marineris, cráteres y casquetes polares; la
  altura (canal alfa) inclina la normal para que el relieve responda al sol. Bruma rojiza en el borde.
- **Luz que emiten Saturno y Marte**: una capa CSS (`.rc-ambient__glow`) en toda la pantalla, púrpura o rojo óxido,
  que nace en el borde del planeta (no lo tiñe), se suma en modo `screen` sobre el fondo (detrás del contenido) y
  respira despacio (10 s). Tenue: en la esquina más lejana aclara el fondo menos de 30 niveles de 255 (lo mide una
  prueba e2e).
- **Rotación**: fase = `(Date.now() mod 120 000) / 120 000`, igual en los tres. Hacia el este.
- **Rendimiento**: máximo 30 fps, `devicePixelRatio` limitado a 1.5, pausa con la pestaña oculta. Texturas WebP de la
  Tierra (~380 kB, en `public/earth/`, cargadas después del primer render); Saturno y Marte no descargan nada (su
  superficie se genera una vez: 1024×512 y 2048×1024 con mipmaps) y cada fotograma solo la muestrea.
- **Movimiento reducido** (SO o Configuración): un único fotograma fijo, sin bucle, y la luz no respira.
- **Respaldo**: sin WebGL2 o si fallan las texturas o los shaders, un disco estático en CSS con el color de cada
  planeta; la app sigue funcionando.
- Capas CSS estáticas: estrellas, destello solar alineado con `SUN_DIRECTION` (posición según el tamaño de cada
  planeta), viñeta para la legibilidad.

## 4 bis. Tema negro o blanco, con el cambio «líquido»

- **Preferencia** `theme` (`'dark'` predeterminado o `'light'`) en `app/preferences.tsx`, guardada en este navegador
  (`rc.theme`, como el idioma). `applyTheme` pone `data-theme="light"` en `<html>` y actualiza las etiquetas
  `color-scheme` y `theme-color`. Un script en línea de `index.html` lo aplica antes de dibujar (sin destello del otro
  tema). Se cambia con el botón sol/luna de la barra superior (también en el teléfono) o en Configuración → «Tema».
- **Colores**: solo tokens. `styles/tokens.css` define el negro en `:root` y el blanco en `:root[data-theme='light']`
  (contraste AA del texto). Los velos y líneas usan `rgb(var(--rc-ink-rgb) / α)` (blanco en el negro, casi negro en el
  blanco); paneles, telones y sombras de texto tienen su token (`--rc-panel-bg`, `--rc-backdrop`, `--rc-text-shadow`…).
  Las gráficas usan `var(--…)` en sus atributos SVG. El fondo en blanco: cielo nacarado sin estrellas, el planeta como
  acuarela (40 %), viñeta clara y la luz de Saturno y Marte por multiplicación (`multiply`; en `screen` no se vería).
- **Hoja de cálculo**: en blanco la hoja es una página blanca y los estilos de tabla se dibujan con los colores exactos
  de Excel (`tableLook(..., { paint: 'paper' })`, lo mismo que la impresión); en negro, con la corrección de contraste
  (`'screen'`).
- **Cambio animado** (`lib/themeTransition.ts` + `lib/liquid.ts`): el color nuevo se esparce como un líquido desde el
  botón que se tocó, con la orilla ondulada (ondas y «lenguas» que se adelantan), salpicaduras que salen por delante y
  gotas del color anterior que quedan atrás y se secan. `lib/liquid.ts` calcula, puro y con semilla, un trazado SVG por
  instante (mancha + salpicaduras con el mismo sentido de giro + gotas con el sentido contrario, regla «nonzero»), todos
  con los mismos comandos para que el navegador interpole. Con la API View Transitions la página nueva se muestra
  recortada por esa figura (`clip-path: path(...)` animado con WAAPI sobre `::view-transition-new(root)`, 1.2 s; `flushSync`
  dentro de la transición). Sin ella, un lienzo pinta el fondo del tema nuevo con la misma figura, cambia el tema al
  cubrir la pantalla y se desvanece. Con movimiento reducido (sistema o Configuración), cambio inmediato. Tocar de nuevo
  mientras corre termina el cambio en curso y aplica el nuevo.

## 5. Backend (Fase 2)

### Flujo de una petición autenticada
1. Middleware: verifica `Origin` (si existe) contra `ALLOWED_ORIGINS`, exige `application/json` y tamaño máximo en
   métodos que cambian estado; añade cabeceras de seguridad.
2. `get_auth`: lee la cookie `rc_session`, busca `sha256(token)` en `user_sessions`, comprueba expiración y usuario
   activo, y en POST/PATCH/DELETE compara `X-CSRF-Token` con el token de la sesión (tiempo constante).
3. `set_tenant_context`: `set_config('app.current_user_id' / 'app.current_org_id', …, true)` con alcance de transacción.
4. Se carga la membresía en la organización activa → rol → permisos. `require_permission("…")` protege cada endpoint.
5. Una transacción por petición: commit al final o rollback ante error. El commit ocurre **antes** de enviar la
   respuesta (`Depends(get_db, scope="function")` en todas las rutas, verificado por `tests/test_db_scope.py`):
   el cliente nunca recibe «guardado» de algo que aún no está en la base, y su siguiente petición siempre lo ve.

### Modelo de datos
```
users ─┬─< organization_members >─┬─ organizations ─┬─ subscriptions ── plans
       │            │             │                 ├─< audit_logs
       │            └── roles ──< role_permissions >── permissions
       └─< user_sessions (active_organization_id)   ├─< usage_records
                                                     ├─< uploaded_files ─< datasets ─< dataset_rows
                                                     ├─< agent_executions ─< approvals
                                                     └─< reports (instantánea JSONB de una ejecución)
users ─< user_floaters (RLS por usuario)
organizations ─< assistant_messages (RLS por organización Y usuario)
organizations ─< integrations (tokens cifrados) · oauth_states (state de un solo uso, RLS por usuario)
```
Todas las tablas con `organization_id` tienen RLS. Políticas clave: `organizations` visibles si son la activa o si el
usuario es miembro; `organization_members` visibles si son de la org activa o del propio usuario (para listar sus
organizaciones); escritura solo en la org activa; `audit_logs` de solo anexado (sin UPDATE/DELETE para la API).

### Endpoints
| Método y ruta | Permiso |
|---|---|
| `GET /api/health` · `GET /api/plans` | público |
| `POST /api/auth/register` · `POST /api/auth/login` | público (límite de intentos) |
| `GET/PATCH /api/auth/me` · `POST /api/auth/logout` · `POST /api/auth/switch-organization` | sesión |
| `GET/POST /api/organizations` | sesión |
| `GET /api/organizations/current` · `PATCH` · `DELETE` | `org.read` · `org.update` · `org.delete` |
| `GET/POST /api/organizations/current/members` · `PATCH/DELETE …/{id}` | `members.read` · `members.manage` |
| `GET /api/organizations/current/subscription` | `billing.read` |
| `GET /api/organizations/current/audit-logs` · `GET …/export` | `audit.read` · `org.export` |

| `POST /api/datasets/uploads` (multipart) · `GET …/uploads` · `GET/DELETE …/uploads/{id}` | `data.write` · `data.read` |
| `POST /api/datasets/uploads/{id}/confirm` | `data.write` |
| `GET /api/datasets` · `GET …/{id}` · `GET …/{id}/rows` · `DELETE …/{id}` | `data.read` · `data.write` |

| `GET /api/agents` · `GET /api/agents/provider` · `PUT /api/agents/{id}/activation` | `org.read` · `agents.manage` |
| `POST /api/agents/{id}/executions` (202) · `GET …/executions[/{id}]` · `POST …/executions/{id}/cancel` | `agents.run` · `data.read` |
| `GET /api/approvals` · `POST /api/approvals/{id}/decision` | `data.read` · `approvals.decide` |

| `POST /api/reports` · `GET /api/reports[/{id}]` · `GET …/{id}/export.csv` · `DELETE …/{id}` | `data.read` · `data.write` (borrar) |
| `GET /api/datasets/{id}/export.csv` · `GET /api/dashboard/summary` | `data.read` |
| `GET /api/finance/overview?dataset_id&period_a&period_b` | `data.read` |
| `POST /api/assistant/messages` · `GET /api/assistant/conversations[/{id}]` · `DELETE …/{id}` | `data.read` (solo conversaciones propias) |
| `GET /api/integrations` | `org.read` |
| `POST /api/integrations/google/connect` · `POST …/disconnect` · `GET …/callback` | `integrations.manage` |
| `GET …/google/sheets[/{id}]` · `POST …/google/sheets/import` · `GET …/google/drive/recent` · `GET …/google/gmail/recent` | `data.read` · `data.write` (importar) |
| `GET/POST /api/me/floaters` (multipart) · `GET …/{id}/image` · `DELETE …/{id}` · `PATCH /api/me/preferences` | sesión (solo datos propios) |

Documentación interactiva (solo fuera de producción): `/api/docs`.

### Agentes (Fase 4)
`POST …/executions` valida (agente activo, límite mensual, idempotencia), crea la ejecución (`created → queued`),
**confirma la transacción** y encola `runner.run_execution` como tarea en segundo plano de la API. La tarea abre su
propia sesión con el contexto RLS de la organización, marca `running`, ejecuta el agente con un `ToolContext` que solo
permite las herramientas de su definición, pide al proveedor un resumen a partir de **hechos agregados** (nunca filas),
y termina en `completed`, `awaiting_approval` (si propuso acciones) o `failed` (con código). Las aprobaciones se
deciden con un `UPDATE … WHERE status = 'pending'` atómico y el servidor ejecuta la acción una sola vez.

### Reportes (Fase 5)
`app/reports.py` copia el resultado de una ejecución completada a `reports.content` (instantánea: no cambia si los
datos cambian después), calcula la comparación con el reporte anterior del mismo agente al leerlo y arma las filas
CSV; `app/exports.py` neutraliza fórmulas y añade BOM UTF-8. El PDF se obtiene con la impresión del navegador y una
hoja `@media print` (sin servicio externo). `GET /api/dashboard/summary` agrega datos reales para el panel.

### Integraciones (Fase 6)
`app/integrations/google.py`: `start` crea el `state` (hash) y el verificador PKCE cifrado y devuelve la URL de Google;
`finish` (callback, mismo dominio para que viaje la cookie `SameSite=Lax`) valida el `state`, intercambia el código con
el verificador, comprueba los permisos concedidos y guarda los tokens cifrados. `_call` renueva el token si caduca y ante
un 401; los errores se guardan en `last_error` (confirmados aunque la petición falle). La importación de Sheets genera un
CSV y usa `ingestion.create_upload`, así hereda todas las validaciones.

### Asistente (Fase 4)
`app/assistant.py`: `build_context` resume datos, finanzas, reportes, agentes y aprobaciones (agregados); con el proveedor
simulado responde `rule_based_answer`; con uno real se usa `provider.complete()` (Claude o Gemini) y `parse_tagged`
separa las partes etiquetadas.

### Ingesta (Fase 3)
`validation.detect` (firma de bytes, paquete OOXML, macros, cifrado, zip-bomb, codificación) → `parsing.parse`
(todo como texto; XLSX solo valores) → `analysis.analyze` (inferencia de tipos, hallazgos con filas de evidencia,
estadísticas por columna) → vista previa. Al confirmar se vuelve a leer el archivo **guardado** (no se confía en lo
que reenvía el cliente), se aplica el mapeo, se convierten los valores y se insertan las filas en lotes de 1,000.
Cada fila guarda el número de fila del archivo original para trazar cualquier cifra a su origen.

### Business Reality Engine (`app/reality/`)
Un solo modelo del negocio compartido por el asistente, las simulaciones y los planes (no hay «agentes» con
versiones distintas de la empresa):

```
OBSERVAR (importación, finanzas, inventario, clientes, perfil)
   → MODELO UNIFICADO (model.py: hechos con procedencia, entidades, grafo de impulsores, instantáneas versionadas)
   → SIMULAR (simulation.py: palancas genéricas + plantillas, escenarios por rangos explícitos, sensibilidad,
              Monte Carlo solo con ≥ 6 meses de historia, versiones inmutables con semilla)
   → DECIDIR (planning.py: plan editable, recomendación, recursos, tareas, riesgos, KPIs; aprobación humana)
   → EJECUTAR (acciones por nivel 1–6 con permiso por nivel, idempotencia y auditoría)
   → APRENDER (resultados reales vs. la simulación ORIGINAL; calibraciones que se sugieren, no se aplican solas)
```
- Todo en PostgreSQL con RLS (`business_*`, `simulation*`, `decision_plans`, `plan_*`, `model_calibrations`).
  Sin base de grafos: las relaciones del modelo son pocas y estables; se representan en código (`RELATIONS`).
- La IA interpreta y explica; las cifras siempre salen de cálculos deterministas.

### REQUIEM Spreadsheet (`app/sheets/`, `features/spreadsheet/`)
Libros → hojas → celdas dispersas (`sheet_cells`, solo lo que tiene contenido o formato) con RLS. Todo cambio es un
lote de operaciones validado que se aplica en una transacción y devuelve su inversa (deshacer = aplicar la inversa);
cada lote sube la revisión del libro y queda en `workbook_ops`. La interfaz pide solo los bloques visibles (100×26)
y dibuja una cuadrícula virtualizada. Las fórmulas se calculan solo en el servidor (`app/sheets/calc/`: lexer →
parser → evaluador con 191 funciones); el grafo de dependencias vive en `sheet_formula_refs` y cada lote recalcula
solo lo afectado, dentro de la misma transacción. Los nombres definidos se guardan con el libro (`workbooks.names`)
y cada fórmula registra los que usa (`sheet_formulas.names`, índice GIN) para recalcular solo lo necesario cuando
cambia uno. Importar y exportar (`app/sheets/files/`) pasa por un modelo intermedio (`BookData`) común a todos los
formatos. Buscar recorre las celdas en el servidor por lotes (`app/sheets/search.py`, comodines de Excel sin
expresiones regulares que puedan volverse lentas) y reemplazar es una operación más, con su inversa. Ordenar
(`app/sheets/sorting.py`) compara con el orden de Excel en el servidor y mueve filas o columnas completas con una
sola operación `sort`, cuya inversa es una `permute` compacta. Filtrar (`app/sheets/filtering.py`) guarda un filtro
por hoja en `workbook_sheets.auto_filter` (rango, criterio por columna y filas que oculta, aparte de las ocultas a mano);
el servidor decide qué filas pasan y la cuadrícula solo salta las que vienen ocultas; en XLSX y ODS el filtro se lee y
se escribe como lo guardan Excel y LibreOffice (`app/sheets/files/autofilter.py`, `odf_filter.py`), ya con las
celdas calculadas. La validación de datos (`app/sheets/validation.py`) guarda las reglas de cada hoja en
`workbook_sheets.validations`, cada una con sus rangos y sus fórmulas escritas desde su primera celda; el servidor
revisa lo que se escribe (`set_cells` con `check`), así que la interfaz no puede saltarse una regla, y las reglas se
mueven con sus celdas como las fórmulas. En XLSX se leen del XML de cada hoja (openpyxl pierde el orden de los rangos
y la extensión `x14`) y en ODS de `table:content-validations` (`app/sheets/files/validations.py`,
`odf_validations.py`); toda regla importada pasa por la misma revisión que las del cuadro. El formato condicional
(`app/sheets/condformat.py`) guarda las reglas de cada hoja en `workbook_sheets.cond_formats`, en orden de prioridad,
y comparte con la validación la geometría de rangos (`app/sheets/ranged.py`: ancla, mover con las celdas, juntar y
recortar). El servidor calcula lo que se ve de cada bloque (`cond-formats/marks`: el formato que se suma, la barra y el
icono), con los valores de todas las celdas de una regla guardados en memoria por revisión del libro; en XLSX las
reglas se leen y escriben con sus formatos diferenciales y la extensión `x14` (`app/sheets/files/condformats.py`) y en
ODS como LibreOffice (`calcext:conditional-formats`, o `style:map` de ODF 1.2 al leer; `odf_condformats.py`), y toda
regla importada pasa por la misma revisión que las del cuadro. Insertar y eliminar celdas desplazando
(`insert_cells` / `delete_cells`) reutiliza el motor de insertar y eliminar filas y columnas (`_dims` en
`app/sheets/ops.py`) limitado a una franja de columnas (o filas): el SQL mueve solo esa franja, y el ajuste de
fórmulas y nombres (`rw.insert`/`rw.delete`) y de reglas (`ranged.shift`) recibe la misma franja, así que todo lo que
sigue a las celdas lo hace con una sola implementación. El subíndice y el superíndice, el texto girado o vertical y
«Reducir hasta ajustar» son claves del formato de la celda (`ts`, `rot`, `vt`, `sh` en `app/sheets/styles.py`, con
girado y vertical como una sola propiedad, igual que el `textRotation` de Excel); cada lector y escritor de archivos
las traduce, y en el navegador las dibujan `CellText.tsx` y `measure.ts`, que comparten la cuadrícula y la impresión
(la caja del texto girado se mide con la fuente de la hoja y se alinea en la celda como en Excel). Las tablas con
formato se guardan por hoja en
`workbook_sheets.tables` (`app/sheets/tables.py`: nombre, rango, encabezado, totales, estilo, columnas y su propio
filtro, `autofilter`) y se cambian con operaciones de
estructura (`table_add` / `table_update` / `table_delete`, inversa `table_restore`); insertar y eliminar filas,
columnas o celdas las mueve con el mismo `_dims` (`tables.shift` con la franja), y al final de cada lote
`Applier.sync_tables()` vuelve a leer los encabezados y la fila de totales que el lote tocó, antes de recalcular y
de revisar la validación. Las referencias a tablas (`Tabla1[Monto]`, `[@Monto]`) son un token más del lexer
(`app/sheets/calc/structured.py` las lee y dice qué celdas leen); el nombre de la tabla entra en `sheet_formulas.names`
como un nombre definido, y el lote compara la forma de las tablas al empezar y al terminar: las que cambiaron se
tratan como nombres cambiados (se vuelven a indexar y recalcular sus fórmulas). Renombrar una tabla o una columna,
convertirla en rango, copiar fuera de ella o duplicar la hoja reescriben el texto de las fórmulas y de los nombres a
nivel de tokens (`rewrite.py`), con su inversa. El estilo de una tabla no se guarda celda por celda: el navegador lo
calcula al dibujar (`model/tables.ts`, con los 60 estilos de Excel generados desde el estándar ECMA-376 por
`scripts/table_styles.py` y la misma regla de contraste para la pantalla oscura; en papel, colores exactos) y queda
debajo del formato propio de la celda. Solo «Convertir en rango» lo escribe en las celdas, en el servidor
(`app/sheets/table_looks.py` con los mismos datos en `table_style_data.py` y el tema de Office de `theme.py`, que también
usa el importador de XLSX), dentro de la misma operación `table_delete` y con su inversa `restore_cells`; y al
descargar en los formatos sin tablas (ODS, XML de Excel 2003, HTML) se calcula con colores exactos y va en el formato de
las celdas del archivo, sin tocar lo guardado. En XLSX las tablas viajan como partes de tabla de Excel
(`app/sheets/files/xlsx_tables.py`, en los dos sentidos), con las referencias en la forma del archivo
(`rewrite.file_form` al escribir, `rewrite.short_this_row` al leer) y el tema de Office 2013 en el archivo. El filtro
de una tabla usa el mismo motor que el de la hoja (`filtering.py`, con `filter_column` / `filter_apply` que llevan el
identificador de la tabla e inversa `table_filter_restore`); todo lo que salta lo filtrado (SUBTOTALES, bandas,
ordenar, borrar lo visible, imprimir) lee la unión de los tramos de la hoja y de cada tabla (`filtering.filtered_spans`,
que lee el JSON de la hoja sin importar `tables.py`, así no hay ciclo de importación; en el navegador,
`filteredRowsOf` hace lo mismo y `filtersOf` da a la cuadrícula los botones de todos los filtros). El menú
«Diseño de tabla» es un menú contextual de la barra: aparece solo con la celda activa dentro de una tabla. El filtro
avanzado (`app/sheets/advanced_filter.py`, operación `advanced_filter`) evalúa el rango de criterios con el mismo
comparador de CONTAR.SI y, para los criterios calculados, el evaluador de fórmulas desplazado a cada fila; en el lugar
se guarda como el filtro de la hoja con `advanced` (criterios, su hoja, únicos) y sin columnas, así todo lo que salta
lo filtrado lo respeta sin cambios; copiar a otro lugar escribe celdas con inversa `restore_cells`. Los estilos de celda
(`app/sheets/cell_styles.py`, que genera también `model/cellStyleData.ts` para la hoja) son los 47 integrados de
Excel; la operación `cell_style` cambia solo las partes del formato que incluye cada estilo y deja el nombre en la
clave `cn` de la celda, que XLSX guarda como estilo con nombre y `builtinId` (`files/xlsx_cell_styles.py`, que lee los
nombres directamente de `styles.xml` porque openpyxl los renumera) y ODS como estilo común «Excel Built-in …» del que
hereda la celda, igual que LibreOffice (`files/odf_cell_styles.py`). Los hipervínculos viven en el formato de la
celda (clave `lk`: una dirección o un lugar del libro, con su información en pantalla), así que se mueven con ella sin
código propio en ordenar, insertar o copiar; `app/sheets/links.py` admite solo http, https, mailto, ftp y tel (lo
revisa también cualquier cambio de formato), la operación `link` pone o quita el vínculo con el aspecto de Excel y,
con una sola celda, su texto literal, y los lectores de archivos dejan como texto (con aviso) los vínculos a archivos o
programas; la hoja vuelve a revisar la dirección antes de abrirla en otra pestaña con `noopener noreferrer`. El esquema
(Agrupar) se guarda por hoja en `workbook_sheets.outline` (`app/sheets/outline.py`: el nivel de cada fila y columna en
tramos, los grupos contraídos y dónde van los resúmenes); contraer y los botones de nivel cambian las filas ocultas en
la misma operación, y la cuadrícula solo dibuja el margen (`OutlineGutter.tsx`). Insertar o eliminar en varios lugares
de una vez es la operación `rows_many` (`_dims_many` en `ops.py`): `refs.Steps` compone los cambios (abajo hacia
arriba, en coordenadas originales) y con eso las fórmulas se reescriben una sola vez y las celdas se mueven con un
solo UPDATE, en lugar de una pasada por fila; su inversa es otra `rows_many`. Subtotales (`app/sheets/subtotals.py`)
la usa para insertar todas las filas de resumen juntas (1,000 grupos en menos de un segundo) y escribe las fórmulas
SUBTOTALES y el esquema. «Evaluar fórmula» (`app/sheets/calc/steps.py`) usa el mismo evaluador que el recálculo: el
analizador puede guardar dónde empieza y termina cada nodo (`Spans`, sin costo cuando no se pide) y los pasos se arman
recorriendo el árbol en el orden de Excel, reescribiendo el texto con los valores ya calculados; el cliente solo los
muestra (`model/evaluate.ts`) y pide los de otra celda al entrar. Las inspecciones se guardan por hoja en
`workbook_sheets.watches` (`app/sheets/watches.py`, operación `watches` con deshacer) y se mueven en el mismo ciclo que
las demás estructuras al insertar o eliminar; sus valores se leen juntos en una consulta (`GET …/watches`). Los objetos de dibujo viven en `workbook_sheets.meta.objects` (`app/sheets/drawings.py`, operaciones `objects_put`, `objects_delete` y `objects_order` con deshacer) anclados a una celda, así que se mueven con las filas y columnas en el mismo ciclo; las imágenes se guardan una vez por libro en `workbook_images` (`app/sheets/images.py`, revisadas y limpiadas con Pillow) y se sirven con caché inmutable. En el navegador una capa `aria-hidden` los dibuja sobre la cuadrícula (`DrawingLayer.tsx`) y el teclado de la cuadrícula los maneja (`useDrawings.ts`); los archivos los traducen a dibujos de Excel (`files/xlsx_drawings.py`) y a marcos de ODS (`files/odf_drawings.py`). Los gráficos son objetos de dibujo (`kind: "chart"`, `app/sheets/charts.py`) cuyas series guardan rangos como fórmulas con la hoja, reescritos por el mismo motor de referencias al insertar, eliminar, renombrar, mover o duplicar; sus valores, intervalos, acumulados y líneas de tendencia los calcula el servidor desde las celdas (`app/sheets/chart_data.py`, `GET …/charts` y `POST …/charts/preview`, con un límite de celdas por petición) y el navegador solo los dibuja en SVG (`ChartView.tsx`, `chartPlots.tsx`), pidiéndolos de nuevo con cada revisión del libro. En XLSX se escriben como partes `xl/charts/chartN.xml` armadas con las clases de openpyxl (`files/xlsx_charts.py`, enganchadas al escritor del dibujo) y se leen del XML con su tema (`files/xlsx_chart_read.py`, también los `chartEx` de Office 2016). Las tablas dinámicas viven en `workbook_sheets.pivots` (`app/sheets/pivots.py`): su origen se lee con `pivot_source.py` y se calcula en `pivot_engine.py` (sin base de datos: agrupar, resumir, mostrar como, diseñar) y las operaciones `pivot_put`, `pivot_refresh` y `pivot_delete` escriben el resultado en las celdas con deshacer; `_write` impide escribir a mano en ellas y el origen se reescribe con el mismo motor de referencias que los gráficos. El servidor también deja en cada tabla dinámica dónde van sus botones (`marks`), así que el navegador no recalcula nada: `usePivots.tsx` arma los menús «Analizar» y «Diseño», la lista de campos (`PivotPane.tsx`) y los cuadros (`PivotDialogs.tsx`), y cada cambio es un `pivot_put` con la definición completa (crear en una hoja nueva va en el mismo lote que su `sheet_add`, con `sheet: "new"`). En XLSX (`files/xlsx_pivots.py`) cada tabla dinámica se escribe con su caché y registros, marcada para actualizarse al abrir; al importar se lee del XML (openpyxl ya no las lee) y `Applier.adopt_pivots` la vuelve a calcular con los datos del libro, o deja los valores del archivo con aviso si usa algo que REQUIEM no reproduce. Un gráfico dinámico es un gráfico con `pivot` (`app/sheets/pivot_charts.py`): cada vez que su tabla dinámica se calcula, el servidor vuelve a armar sus series desde lo que el motor dejó en `chart` (filas de elementos y columnas de elementos), conservando el formato de cada serie; en XLSX lleva `pivotSource` y al importar se une a su tabla dinámica después de calcularla. Una segmentación de datos es un objeto de dibujo (`kind: "slicer"`) de un campo de una tabla dinámica o de una columna de una tabla; lo elegido no se guarda en el objeto sino en el filtro de ese campo o columna (operación `slicer_select`), y sus botones los arma el servidor (`app/sheets/slicers.py`, `GET …/slicers`); el navegador solo los dibuja (`SlicerView.tsx`, en la capa de objetos) y `useSlicers.tsx` convierte cada clic en un `slicer_select`, con una lista con casillas para el teclado (`SlicerDialogs.tsx`). En XLSX (`files/xlsx_slicers.py`) se escriben como Excel 2010 y 2013 (cachés, partes `slicers` y marcos `sle:slicer` con un rectángulo de respaldo) agregando sus partes al paquete que escribió openpyxl, que no las tiene; al leer, `xlsx_drawings` deja un objeto provisional por marco y `xlsx_slicers` lo completa con su caché (la tabla dinámica conserva desde el archivo el identificador que usan sus segmentaciones). Detalle, los 14 motores y el registro de funciones: [SPREADSHEET.md](SPREADSHEET.md).

Las herramientas de datos de la hoja (Fase 5) son operaciones del mismo motor: `remove_duplicates`, `text_to_columns`,
`clean_text` y `consolidate` en `ops.py`, con su lógica pura en `textcols.py`, `cleanup.py`, `column_stats.py` y
`consolidate.py`; las lecturas `GET …/cleanup` y `GET …/column-stats` no cambian nada. En el navegador, `useDataTools.tsx`
abre los cuadros y arma cada operación. Relleno rápido busca el patrón en el navegador (`model/flashfill.ts`, sin IA)
y escribe con `set_cells`, así que pasa por las mismas validaciones y se deshace igual.

La IA de la hoja (Fase 6, `app/sheets/ai/`) no tiene una vía propia para escribir: `runs.py` contesta con reglas (y con
el modelo del plan, a través de `app/ai_gateway.py`, si hay uno) y guarda la propuesta como operaciones del motor en
`workbook_ai_runs` (migración `0032`, con RLS). Al aceptarla una persona con permiso de edición, pasan por el mismo
`Applier` y `service.commit` que cualquier cambio; si el libro cambió antes, se rechaza. `guard.py` quita del texto del
modelo las cifras que no están en los hechos calculados. `spelling.py` revisa la ortografía con diccionarios Hunspell
incluidos en `app/sheets/dictionaries` (spylls, MPL 2.0), sin servicios externos.

### Frontend ↔ API
Mismo origen: Vite (dev y preview) reenvía `/api` a FastAPI, así la cookie es de primera parte y no hace falta CORS.
En producción, el CDN/proxy debe enrutar `/api` al backend del mismo dominio. `AuthProvider` carga `/api/auth/me`
al iniciar (`loading → authenticated | anonymous | unreachable`) y guarda el token CSRF solo en memoria.

## 6. Contratos futuros (borrador)

- Agente: `id, name, version, purpose, input_schema, output_schema, allowed_tools[], data_scope,
  required_permissions[], limits {max_rows, max_tokens}, timeout_s, retry_policy, approval_required`.
- Ejecución: `id, organization_id, user_id, agent_id, input_refs, status, started_at, completed_at, output,
  error, usage, approvals[]`, con transición de estados validada en el servidor.
- Proveedor de IA: `complete(request) -> response` con validación, timeout, reintentos acotados, uso y costo;
  `MockProvider` siempre marca sus respuestas como simuladas.
