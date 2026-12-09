# Cómo colaborar con MÉXICO VIGILA

Gracias por querer ayudar. Este proyecto trata información delicada: cada contribución debe proteger primero a las personas.

## Reglas que no se negocian

1. **Nunca** suba reportes reales, evidencias, datos personales, contraseñas, claves ni bases de datos. Use solo datos
   ficticios, claramente marcados como tales.
2. **Nunca** agregue funciones que identifiquen, perfilen, sigan o expongan a personas (reconocimiento facial, perfiles
   criminales, inferencias por apariencia, empleo o estado civil, acusaciones automáticas). Están prohibidas en
   `backend/app/analysis/guardrails.py` y en las pruebas.
3. **Nunca** publique un contacto del directorio sin verificarlo contra el sitio oficial (`scripts/verify_directory.py`).
4. **Nunca** invente documentos, cifras ni referencias. Toda cifra lleva fuente y fecha.
5. **Neutralidad política:** se evalúan afirmaciones con datos, no personas ni partidos.
6. **Presupuesto cero:** no agregue dependencias comerciales obligatorias ni servicios que puedan generar cargos.

## Flujo de trabajo

1. Abra un *issue* describiendo el problema o la mejora (salvo vulnerabilidades: vea `SECURITY.md`).
2. Cree una rama desde `main`: `git checkout -b mejora/descripcion-corta`.
3. Haga cambios pequeños y enfocados, con pruebas.
4. Ejecute todo antes de abrir el *pull request*:
   ```bash
   cd backend && .venv/bin/ruff check app && .venv/bin/python -m pytest
   cd frontend && npm run lint && npm test && npm run build && npm run e2e
   bash scripts/check_secrets.sh
   ```
5. En el *pull request* explique qué cambia, por qué y cómo lo probó.

## Estilo

- Python: `ruff` (configuración en `backend/pyproject.toml`). Solo consultas SQL parametrizadas.
- JavaScript/React: `eslint` (incluye reglas de accesibilidad y prohíbe `dangerouslySetInnerHTML`).
- Interfaz en español claro, accesible (WCAG 2 AA), usable en teléfonos Android de gama baja.
- Toda pantalla nueva necesita: estado de carga, estado de error, fuente y fecha de los datos.

## Áreas donde se necesita ayuda

- Verificación humana de los contactos del directorio (fiscalías y comisiones de búsqueda estatales).
- Ingesta de datos oficiales: RNPDNO (personas desaparecidas), estadísticas municipales, población de CONAPO/INEGI.
- OCR gratuito (Tesseract) para PDF escaneados.
- Traducciones a lenguas indígenas nacionales.
- Revisión de seguridad y accesibilidad.
