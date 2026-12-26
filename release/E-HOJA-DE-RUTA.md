# E. Hoja de ruta después del lanzamiento

La visión de largo plazo no cambia: **REQUIEM como motor de la realidad del negocio** (Business Reality Engine), una
sola plataforma donde los datos del negocio, el cálculo, la simulación de decisiones y la ejecución aprobada por
personas viven juntos. Esta lista ordena lo que falta, de lo más cercano a lo más lejano. Nada de esto está activo
hoy salvo que se diga.

## 1. Inmediato (en cuanto haya servidor y cuentas de servicios)

| Paso | Quién | Notas |
|---|---|---|
| Contratar el VPS y el dominio, y publicar con `deploy/push-to-server.sh` | Propietario (tiene costo) | DEPLOYMENT.md §3 |
| Correo SMTP con dominio verificado (SPF/DKIM) | Propietario | Sin él no hay recuperación de contraseña, confirmación ni invitaciones |
| Completar `LEGAL_*` y **revisión de un abogado** del aviso de privacidad y los términos | Propietario + abogado | |
| Datos bancarios para cobrar por transferencia (SPEI) | Propietario | Activa la contratación de Premium |
| Clave de Gemini (capa gratuita) para IA real, con presupuesto | Propietario | Hasta entonces la IA es simulada y etiquetada |
| Prueba en vivo de cada servicio externo al conectarlo (correo, Gemini, Google, Stripe, Facturapi) | Propietario + desarrollo | Ninguno se ha probado contra el servicio real |
| Monitor externo de `/api/health` y respaldo copiado fuera del servidor | Propietario | DEPLOYMENT.md §6–7 |

## 2. Corto plazo (producto)

- Botón para **eliminar la cuenta personal** (hoy se hace por solicitud escrita; la organización sí se elimina desde
  Configuración).
- Pedir el código de la sección al mismo tiempo que la sesión al abrir un enlace directo (hoy va después: sesión →
  código de la sección → datos), y bajar el trabajo del planeta animado cuando la pestaña compite por la CPU.
- Cargar solo el idioma activo de la interfaz (hoy los dos diccionarios viajan en la carga inicial, dentro de un fragmento de ~116 KB comprimidos).
- Google: verificación de la app ante Google para ofrecer Gmail a clientes externos.
- Stripe en modo de prueba de punta a punta y después en modo real.
- Rotación de `INTEGRATIONS_ENCRYPTION_KEY` sin reconectar.

## 3. REQUIEM Spreadsheet (plan de 12 fases)

| Fase | Contenido | Estado |
|---|---|---|
| 0–3 | Auditoría, núcleo, cálculo, compatibilidad | ✅ Terminadas |
| 4 | Análisis | ✅ Terminada (auditoría en `G-AUDITORIA-FASE-4.md`) |
| 4m | ~~«Ir a especial» y la selección de varias áreas~~ (✅ 22 de diciembre), ~~dividir ventana y vistas personalizadas~~ (✅ 22 de diciembre; las vistas en XLSX, después), ~~colores alternos~~ (✅ 22 de diciembre), ~~casilla, símbolo e imagen en celda~~ (✅ 22 de diciembre), ~~comprobador de accesibilidad~~ (✅ 22 de diciembre). Quedan como «Próximamente»: temas del libro, fondo de hoja, ecuación, dibujo y diagrama | ✅ Cerrada |
| 5 | Datos (duplicados, texto en columnas, limpieza, estadísticas, consolidar, relleno rápido) | ✅ Terminada (auditoría en `H-AUDITORIA-FASE-5.md`); transformar datos y conexiones guardadas, «Próximamente» |
| 6 | IA en la hoja y ortografía | ✅ Terminada (auditoría en `I-AUDITORIA-FASE-6.md`); usar un modelo real necesita la clave del proveedor |
| 7 | BI | Pendiente |
| 8 | Bases de datos (chips inteligentes) | Pendiente |
| 9 | Simulaciones en la hoja | Pendiente |
| 10 | Automatización y agentes (funciones con nombre, formularios) | Pendiente |
| 11 | Colaboración y seguridad (compartir, comentarios, notas, versiones, proteger libro) | Pendiente |

Cada fase termina con su informe de 10 puntos y su registro de funciones en SPREADSHEET.md.

## 4. Mediano plazo (motor de la realidad del negocio)

- Más fuentes de datos conectadas (además de archivos y Google Sheets) para que el modelo del negocio se actualice
  solo.
- Calibración automática de las simulaciones con los resultados reales que ya se registran.
- Antivirus de archivos si se aceptan formatos distintos de hojas de cálculo y CSV.
- Proceso de trabajo con límites de CPU y memoria por ejecución cuando crezca el uso.

Ninguna de estas mejoras requiere cambiar de proveedor de hosting ni contratar servicios de pago sin la autorización
del propietario.
