# B. Inventario de funciones y estado final para el lanzamiento

Fecha: 2026-12-21 · Rama: `claude/requiem-control-spec-f0630a`

Clasificación pedida por la misión de lanzamiento:

- **A — Crítica para el lanzamiento**: el recorrido principal de una persona nueva; tiene que funcionar.
- **B — Importante y se conserva**: funciona y está probada; se publica.
- **C — Incompleta pero se conserva**: el código se queda; en pantalla aparece como «Próximamente», desactivada
  o depende de que el operador conecte un servicio. Nunca se presenta como si funcionara.
- **D — Insegura o engañosa**: no debe mostrarse como si funcionara. Aquí se listan las que se encontraron en la
  auditoría y cómo se resolvieron.

Ninguna función se eliminó. Todas las decisiones de abajo se tomaron sin borrar código.

«Depende del servidor» significa que la función existe y está probada, pero solo opera si quien instala REQUIEM
configura el servicio externo (correo SMTP, Google, Stripe, Gemini/Claude, Facturapi). Sin él, la aplicación lo dice
y no finge.

## A — Críticas para el lanzamiento

| Función | Estado final | Pruebas que lo respaldan |
|---|---|---|
| Página pública: qué es REQUIEM, funciones, cómo empezar, seguridad, precios reales del servidor, contacto | ✅ Lista. Ahora solo promete Google/Gmail, IA real, contacto y pago de Premium si el servidor los tiene (`GET /api/public/capabilities`, solo sí/no) | Vitest (`landing.test.tsx`, ambos estados) + pytest (`test_permissions.py`) + e2e con axe |
| Aviso de privacidad y términos | ✅ Listos como plantilla con marcadores visibles mientras falten los datos `LEGAL_*`. **Requieren revisión de un abogado** | Vitest + e2e |
| Registro (persona + organización + plan gratuito, atómico) | ✅ Listo. **Corregido** un error 500 poco frecuente al registrar un negocio con el mismo nombre que otro | pytest (`test_auth.py`, nueva prueba de colisión) + e2e |
| Inicio y cierre de sesión, cookie `HttpOnly`/`SameSite`, CSRF, límite de intentos | ✅ Listo | pytest + e2e |
| Recuperar contraseña y confirmar correo | ✅ Listo · depende del servidor (SMTP). **Corregido**: sin correo configurado ya no dice «te enviamos un enlace»; avisa que no está disponible | pytest (`test_accounts.py`) + Vitest + e2e |
| Organizaciones: crear, cambiar, renombrar, exportar (JSON), eliminar con confirmación | ✅ Listo | pytest + e2e |
| Miembros, rangos y permisos validados en el servidor | ✅ Listo (invitar por correo depende de SMTP; sin él responde «no disponible») | pytest (barrido de rutas y de aislamiento) + e2e |
| Aislamiento entre organizaciones (RLS en PostgreSQL + permisos en cada ruta) | ✅ Listo | pytest (`test_isolation_sweep.py`, `test_route_sweep.py`, SQL directo) |
| Límites del plan aplicados en el servidor | ✅ Listo | pytest |
| Panel inicial con datos reales y primeros pasos | ✅ Listo. **Corregido**: tras importar ya no dice «todavía no hay datos»; cifras en dos columnas en el teléfono; «Confirma tu correo» solo aparece si el servidor envía correos | Vitest (`dashboard.test.tsx`, `gettingStarted.test.tsx`, `accountFlows.test.tsx`) + e2e |
| Importar CSV/XLSX con validación por contenido, mapeo, hallazgos explicables | ✅ Listo | pytest + Vitest + e2e |
| Análisis y reportes (instantánea, comparación, CSV protegido contra inyección, imprimir/PDF) | ✅ Listo | pytest + e2e |
| Configuración: perfil, idioma, apariencia, contraseña, organización | ✅ Listo. **Corregido**: el tema claro se aplicaba antes de pintar con un script que la CSP de producción bloqueaba; ahora es un archivo propio | pytest + Vitest (`contentSecurity.test.ts`) + e2e + prueba en el despliegue de producción |
| Ayuda: primeros pasos y preguntas frecuentes | ✅ Listo | e2e con axe |
| Errores: mensajes claros; una página que falla ya no deja la aplicación en blanco (nuevo `PageBoundary`); tras publicar una versión nueva pide recargar | ✅ Listo | Vitest (`pageBoundary.test.tsx`) |
| Teléfono (Pixel 7, 360 px) y escritorio | ✅ Listo | e2e en ambos proyectos + revisión manual |

## B — Importantes y se conservan

| Función | Estado final | Pruebas |
|---|---|---|
| REQUIEM Spreadsheet (hojas de cálculo): fórmulas en el servidor (191 funciones), formato, tablas, filtros, ordenar, validación, formato condicional, gráficos, tablas dinámicas, segmentaciones, dibujos, nombres, impresión, XLSX/ODS/CSV y más | ✅ Se publica. Ahora se descarga solo al abrir la sección. **Corregido**: un aviso podía desaparecer al instante si llegaba justo cuando vencía el anterior, y un cuadro podía quedarse «ocupado» si el libro cambiaba en otra ventana | pytest (941 casos de hojas y fórmulas) + Vitest (`useToast.test.ts`, `useWorkbook.test.ts` y más) + e2e escritorio y Pixel 7 con LibreOffice como verificador |
| Inteligencia financiera con la fórmula visible de cada indicador | ✅ **Corregido**: un archivo sin gastos mostraba «−$0» | pytest (cifras exactas, `test_income_only_file_reports_zero_expenses_not_negative_zero`) + Vitest (`format.test.ts`) + e2e |
| Realidad del negocio, simulaciones (determinista, escenarios, sensibilidad, Monte Carlo solo con ≥ 6 meses) y planes de decisión con aprobación | ✅ Los supuestos y la procedencia de cada dato están a la vista; pide datos faltantes en vez de inventarlos | pytest (cálculos verificados a mano) + e2e |
| Agentes de IA (analista de datos, financiero, inventario, clientes, correo) con aprobaciones humanas | ✅ Sin clave de IA usan el proveedor **simulado, etiquetado en pantalla**; las cifras las calcula el servidor, nunca la IA | pytest + e2e |
| Asistente IA (partes etiquetadas: verificado / estimación / sugerencia) | ✅ Igual que arriba | pytest + e2e |
| Automatizaciones con zona horaria y el proceso de trabajo (cola en PostgreSQL) | ✅ | pytest + e2e |
| Verificación en dos pasos (TOTP), sesiones abiertas, transferir el rango de Líder | ✅ | pytest + e2e |
| Registro de auditoría | ✅ | pytest |
| Prueba Premium de 14 días (una vez, sin tarjeta) | ✅ | pytest |
| Pago de Premium por transferencia (SPEI) confirmado por el operador | ✅ · depende del servidor (datos bancarios) | pytest + e2e |
| Imágenes flotantes, temas claro/oscuro, fondo de planetas | ✅ | Vitest + e2e |
| Panel interno de la plataforma (solo correos de operador verificados) | ✅ | pytest + e2e |
| Conteo anónimo de visitas (sin cookies ni IP) | ✅ | pytest + e2e |

## C — Incompletas pero se conservan (visibles como «Próximamente» o dependientes del operador)

| Función | Cómo se muestra | Qué falta |
|---|---|---|
| Integraciones con Google (Sheets, Drive, Gmail; borradores en Gmail) | Código completo y probado con un Google simulado. Sin credenciales: «No conectado» y botón deshabilitado; la página pública las marca «Próximamente» | Credenciales OAuth de Google del operador y la verificación de la app en Google. **Nunca se probó contra Google real** |
| Pagos con Stripe (Checkout, portal, webhooks) | Sin claves: «Los pagos en línea todavía no están disponibles»; en la página pública, «La contratación de Premium estará disponible próximamente» si tampoco hay transferencia | Cuenta de Stripe del propietario. **Nunca se probó contra Stripe real** |
| IA real (Gemini; Claude listo como proveedor adicional) | Sin clave: proveedor simulado con insignia | Clave del proveedor (capa gratuita de Gemini o de pago). **Nunca se hizo una llamada real** |
| Facturas CFDI (Facturapi) | Apagada sin `FACTURAPI_KEY` | Cuenta de Facturapi y revisión fiscal |
| Spreadsheet: «Ir a especial» y varias áreas | ✅ Terminado después de la candidata (22 de diciembre): el cuadro, los atajos de «Buscar y seleccionar», Ctrl+clic y Ctrl+Enter; probado en servidor, Vitest y Playwright (escritorio y teléfono) | Notas y «Matriz actual» (la hoja aún no tiene notas ni fórmulas de matriz) |
| Spreadsheet: 115 opciones de menú de fases posteriores (compartir, comentarios, versiones, relleno rápido, transformar datos, macros, etc.) | Desactivadas con «Próximamente»; una prueba exige que cada opción disponible haga algo | Fases 4m a 11 del plan de Spreadsheet |
| Spreadsheet: gráficos en ODS, Superficie, Mapa, Minigráficos; configuración de página en ODS; PDF en el servidor | «Próximamente» o documentado | Ver SPREADSHEET.md |
| Eliminar la cuenta personal (no la organización) | Por solicitud escrita (derechos ARCO, como dice el aviso de privacidad) | Botón en Configuración |

## D — Inseguras o engañosas encontradas en la auditoría (todas resueltas)

| Hallazgo | Riesgo | Resolución |
|---|---|---|
| La página pública prometía Google Sheets, Gmail, «IA» e «Integraciones con Google» aunque el servidor no los tuviera | Promesa falsa a quien todavía no se registra | Capacidades públicas (sí/no) y textos alternativos; «Próximamente» donde corresponde |
| «Contraseñas… guardadas cifradas» | Inexacto: se guardan con hash Argon2id | Texto corregido en español e inglés |
| La nota de configuración de la IA («falta GEMINI_API_KEY…») se mostraba a todos los miembros | Detalle de operación visible a quien no administra | Solo la ve quien tiene `org.update` (prueba nueva) |
| «Olvidé mi contraseña» decía que había enviado un correo aunque el servidor no pudiera enviarlo | La persona espera un correo que nunca llega | 503 `email.not_configured` (misma respuesta para cualquier cuenta) y aviso en pantalla |
| El formulario de contacto fallaba solo después de escribir el mensaje | Mala experiencia y mensaje perdido | Sin destino o sin correo, muestra «no disponible» antes |
| El aviso «confirma tu correo» aparecía aunque no hubiera forma de enviar el correo | Pide algo imposible | Se oculta si el servidor no envía correos |
| Una página con un error dejaba toda la aplicación en blanco | Pérdida del menú y de la navegación | `PageBoundary` alrededor de cada página |

No quedó ninguna función de la clase D expuesta como si funcionara.
