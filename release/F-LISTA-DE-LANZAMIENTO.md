# F. Lista de verificación para el lanzamiento público

Cada punto dice qué lo respalda. «Verificado» significa que se ejecutó una prueba en esta revisión; nada se marcó
como listo sin haberlo comprobado.

## ✅ Verificado y listo

- [x] El servidor pasa toda su batería de pruebas (ver el conteo en el reporte A).
- [x] La interfaz compila para producción y pasa tipos, lint y pruebas unitarias.
- [x] Pruebas de punta a punta en escritorio y en Pixel 7 contra la API real y PostgreSQL.
- [x] Registro, inicio y cierre de sesión, persistencia de la sesión al recargar.
- [x] Aislamiento entre organizaciones (RLS + barrido de rutas con identificador).
- [x] Permisos por rango validados en el servidor.
- [x] Límites del plan aplicados en el servidor (402 con mensaje claro).
- [x] Importar CSV/XLSX con validación por contenido; archivos disfrazados, con macros, bombas zip y XML con
      entidades rechazados.
- [x] Análisis, reportes, exportación CSV protegida contra inyección, imprimir/PDF.
- [x] Errores: mensajes claros; una página que falla no deja la aplicación en blanco.
- [x] Sin errores de consola, sin desbordes horizontales y sin violaciones graves de accesibilidad (axe) en todas las
      pantallas, en tema oscuro y claro.
- [x] La página pública solo promete lo que el servidor tiene conectado.
- [x] Datos de demostración siempre etiquetados; la IA simulada siempre etiquetada.
- [x] Ningún secreto en el repositorio ni en el paquete del navegador.
- [x] 0 vulnerabilidades conocidas en dependencias (pip-audit, npm audit).
- [x] Primera carga más ligera: las secciones se descargan al abrirlas.
- [x] **Despliegue de producción probado completo en local** (Caddy HTTPS, nginx, API, worker, migraciones,
      PostgreSQL) con `ENVIRONMENT=production`: encabezados de seguridad, cookie `Secure`/`HttpOnly`, rechazo de
      orígenes ajenos, roles sin `BYPASSRLS`, contenedor no root, recorrido de cuenta nueva en escritorio y Pixel 7
      sin errores de consola (reporte D §3).
- [x] Respaldo y restauración ensayados con los scripts del repositorio (restauración en una base nueva, mismos
      datos y las 48 políticas RLS).
- [x] Recorrido de una cuenta nueva con datos ficticios revisado pantalla por pantalla; se corrigieron los textos
      que no correspondían a lo que pasaba (panel «sin datos» tras importar, «−$0», etiquetas encimadas en el
      teléfono, «gráficos próximamente» cuando ya funcionan, pedir confirmar un correo que no se puede enviar).

## 🟡 Listo con limitaciones (se publica; la app lo dice en pantalla)

- [ ] **IA real**: sin clave de Gemini/Claude se usa el proveedor simulado, etiquetado. Las cifras siempre las calcula
      el servidor.
- [ ] **Google (Sheets, Drive, Gmail)**: sin credenciales OAuth aparece «No conectado» y en la página pública
      «Próximamente».
- [ ] **Pagos**: sin Stripe ni datos bancarios, la contratación de Premium aparece como «próximamente»; la prueba
      Premium de 14 días sí funciona.
- [ ] **Facturas CFDI**: apagadas sin `FACTURAPI_KEY`.
- [ ] **Spreadsheet**: 115 opciones de menú de fases posteriores aparecen desactivadas con «Próximamente».
- [ ] **Eliminar la cuenta personal**: por solicitud escrita (la organización sí se elimina desde Configuración).

## 🧑‍⚖️ Requiere revisión humana

- [ ] **Aviso de privacidad y términos**: son plantillas; un abogado debe revisarlos (LFPDPPP en México).
- [ ] **Precios**: Premium MXN $400/mes en la base de datos; confirmar que es el precio comercial deseado y que
      coincide con lo que se cobrará (Stripe o transferencia) y con los límites de cada plan.
- [ ] **Impuestos y facturación**: con un contador (IVA incluido, clave de producto, régimen).
- [ ] **Pagos**: probar Stripe en modo de prueba de punta a punta antes de activar el modo real.
- [ ] **Servicios externos**: una prueba real con cada uno al conectarlo (ninguno se ha probado en vivo).
- [ ] **Google**: verificación de la app antes de ofrecer Gmail a clientes externos.
- [ ] **Textos comerciales** de la página pública: revisar que el tono y lo que se promete sean los deseados.

## ⛔ Debe resolverse antes de abrir al público

- [ ] **Servidor y dominio**: contratar el VPS y el dominio (tiene costo; requiere tu autorización) y publicar con
      `deploy/push-to-server.sh`. Hoy no hay ninguna instalación pública.
- [ ] **Correo saliente (SMTP)** con dominio verificado: sin él nadie puede recuperar su contraseña ni confirmar su
      correo, ni invitar miembros. La app ya lo dice honestamente, pero para un lanzamiento público es indispensable.
- [ ] **Datos legales** `LEGAL_ENTITY_NAME`, `LEGAL_ADDRESS`, `LEGAL_CONTACT_EMAIL`, `LEGAL_UPDATED_ON`: mientras falten,
      el aviso de privacidad muestra marcadores como `[RAZÓN SOCIAL]`, y la ley exige identificar al responsable.
- [ ] **Correo del operador** en `PLATFORM_ADMIN_EMAILS`, registrado, verificado y con 2FA.
- [ ] **Respaldos nocturnos** copiados fuera del servidor y una restauración ensayada en el servidor real (los
      scripts ya se ensayaron en local; falta hacerlo donde vivirán los datos).
- [ ] **Monitor** externo de `/api/health`.
