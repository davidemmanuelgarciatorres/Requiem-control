# Despliegue con costo cero

> No se ha activado ningún servicio. Todo lo siguiente es opcional y debe hacerlo una persona responsable con su
> propia cuenta. No contrate planes de pago ni active facturación automática.

## A. Solo consulta pública (gratis): GitHub Pages o Cloudflare Pages

Publica tablero, mapa, directorio, verificaciones, documentos (lista) y transparencia, **sin** reportes ni panel.

1. En el repositorio: *Settings → Pages → Source: GitHub Actions*.
2. Ejecute manualmente el flujo **«Publicar versión estática»** (`.github/workflows/pages.yml`). Exporta solo
   información pública (`scripts/export_static.py`) y compila con `VITE_STATIC_MODE=true`.
3. Cloudflare Pages (alternativa): comando de compilación
   `pip install -r backend/requirements.txt && python scripts/export_static.py && cd frontend && npm ci && npm run build:static`,
   carpeta de salida `frontend/dist`.

## B. Plataforma completa (con reportes)

Requiere un servidor que ejecute Python y conserve archivos. Opciones sin costo (verifique sus condiciones vigentes;
cambian con frecuencia y algunas exigen tarjeta):

- Una computadora propia o de una organización aliada, con HTTPS mediante un túnel gratuito.
- Un nivel gratuito de máquina virtual de algún proveedor de nube (revise límites y que no haya cargos automáticos).

Pasos generales:

```bash
git clone <repo> && cd mexico-vigila/backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt
export MV_ENV=production MV_DEMO_DATA=false \
       MV_ENCRYPTION_KEY="<clave generada y guardada en un gestor de secretos>" \
       MV_DB_PATH=/srv/mexico-vigila/db.sqlite3 MV_STORAGE_DIR=/srv/mexico-vigila/evidencias \
       MV_ALLOWED_ORIGINS=https://su-dominio
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log --proxy-headers
```

- Sirva `frontend/dist` (compilado con `VITE_API_URL=https://api.su-dominio`) con cualquier servidor estático.
- Coloque un proxy con HTTPS delante de la API.
- Cree cuentas con `scripts/create_user.py`; programe `scripts/purge_expired.py` diariamente.
- Respaldos: copie la base y la carpeta de evidencias **cifradas**; la clave se respalda aparte.

## C. Publicar el código en GitHub

Este proyecto se desarrolló dentro de otro repositorio, en la carpeta `mexico-vigila/`. Para crear el repositorio
público independiente `mexico-vigila` conservando el historial:

```bash
bash scripts/extract_repo.sh            # crea ../mexico-vigila-repo con solo esta carpeta como raíz
cd ../mexico-vigila-repo
bash scripts/check_secrets.sh           # revisión previa
git remote add origin https://github.com/<cuenta>/mexico-vigila.git
git push -u origin main
```

Antes de hacerlo público: confirme la cuenta, active *Private vulnerability reporting* y la protección de la rama
`main`, y revise que el flujo de CI pase.
