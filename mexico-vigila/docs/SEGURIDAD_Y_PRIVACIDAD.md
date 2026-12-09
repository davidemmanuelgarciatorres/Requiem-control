# Seguridad y privacidad

## Principios

1. **Minimizar:** no se pide nombre, teléfono ni correo de quien reporta; no se guardan IP; el nombre original de los
   archivos se descarta.
2. **Cifrar:** todo lo sensible se guarda cifrado; sin la clave, la base y las evidencias son ilegibles.
3. **No publicar:** ningún reporte, nombre, foto ni documento se publica automáticamente.
4. **Auditar:** toda acción del equipo queda registrada, sin contenido sensible en la bitácora.
5. **Borrar:** la información no se conserva más de lo necesario.

## Controles implementados

| Riesgo | Control | Dónde |
|---|---|---|
| Lectura de la base de datos robada | Fernet (AES-128-CBC + HMAC) en descripción, municipio, localidad, notas; evidencias cifradas en disco | `core/crypto.py`, `api/reports.py`, `core/evidence.py` |
| Código de seguimiento filtrado de la base | Solo se guarda HMAC-SHA256 con clave derivada | `core/crypto.py` |
| Inyección SQL | Solo consultas parametrizadas; nombres de columnas de listas cerradas; consulta FTS5 saneada | todo `api/` |
| XSS | La API responde JSON; React escapa texto; ESLint prohíbe `dangerouslySetInnerHTML`/`innerHTML`; CSP estricta; tooltips del mapa con nodos de texto | `frontend/` |
| Archivos maliciosos | Tipo por números mágicos, lista blanca, límite de tamaño y número, re-codificación de imágenes, protección contra bombas de descompresión, descarga siempre como adjunto con `nosniff` | `core/evidence.py` |
| Ubicación en fotos | Se eliminan EXIF/GPS/XMP re-codificando píxeles; PDF sin metadatos | `core/evidence.py` |
| Fuerza bruta | Límite por IP en memoria (HMAC con sal diaria, nunca en disco), bloqueo de cuenta tras 5 fallos, tiempos iguales para usuarios inexistentes | `core/security.py`, `api/auth.py` |
| Acceso indebido | Sesiones con token aleatorio (hash en BD), expiración, roles `moderador`/`editor`/`admin` | `api/deps.py` |
| Caché de datos sensibles | `Cache-Control: no-store` en rutas sensibles | `main.py` |
| Clickjacking, sniffing, referer | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy` | `main.py`, `index.html` |
| Eco de datos en errores | Errores de validación sin el valor recibido | `main.py` |
| Secretos en el repositorio | `.gitignore` completo, `.env.example` sin secretos, `scripts/check_secrets.sh` en CI | raíz |
| Retención | Reportes cerrados se eliminan tras `MV_RETENTION_DAYS` (365); inactivos tras el doble; `secure_delete` de SQLite y sobrescritura de archivos | `core/retention.py` |
| Publicación accidental | Agregados con k-anonimato (k = 5); la exportación estática nunca incluye reportes; producción sin `/api/docs` | `api/reports.py`, `scripts/export_static.py` |
| Clave ausente en producción | El servidor no arranca sin `MV_ENCRYPTION_KEY` | `core/crypto.py` |

## Operación segura

- Ejecute uvicorn con `--no-access-log` y detrás de HTTPS.
- Guarde `MV_ENCRYPTION_KEY` en un gestor de secretos (no en el servidor de archivos ni en Git). Respalde la clave por
  separado de la base: si se pierde, los datos cifrados son irrecuperables.
- Programe `scripts/purge_expired.py` diariamente.
- Revise la bitácora (`/api/admin/audit`) periódicamente.
- Cuentas del equipo personales, contraseñas ≥ 12 caracteres; desactive cuentas al terminar la colaboración.

## Limitaciones conocidas

- Los **videos** conservan sus metadatos (requiere ffmpeg); la interfaz lo advierte antes de enviar.
- La sobrescritura de archivos no garantiza el borrado físico en SSD; por eso todo está cifrado.
- El límite de frecuencia vive en memoria: con varios procesos, cada uno lleva su cuenta.
- El token de sesión del equipo se guarda en `sessionStorage` (se borra al cerrar la pestaña); la CSP y la ausencia de
  HTML crudo mitigan XSS.
