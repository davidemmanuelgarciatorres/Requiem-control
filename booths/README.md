# BOOTHS

Asistente personal con carácter propio: conversa, recuerda lo que le pides, organiza proyectos, investiga con fuentes comprobadas y actúa en tu teléfono pidiendo permiso cuando toca. Claude es su cerebro principal; sin Claude funciona con un modelo local gratuito o en modo limitado, sin IA y sin gasto.

```
teléfono Android ─┐
navegador (web) ──┼── HTTPS o red privada ──► servidor BOOTHS (tu equipo) ──► Claude / Ollama / nada
otros equipos ────┘                            SQLite, permisos, costes, memoria
```

| Carpeta | Qué es |
|---|---|
| `server/` | Servidor en Python (FastAPI, SQLite) y la aplicación web instalable |
| `app/shared/` | Cliente Kotlin Multiplatform: modelos, API, streaming |
| `app/android/` | App Android (Jetpack Compose) |

## Empezar en 3 pasos

```bash
cd booths/server
pip install .          # Python 3.12 o posterior
booths serve           # muestra la dirección y un código para emparejar
```

Abre `http://127.0.0.1:8765`, escribe el código y ya está. No hace falta ninguna clave: arranca en modo limitado.

Para el teléfono, el APK, Claude, Ollama y las copias: **[docs/INSTALACION.md](docs/INSTALACION.md)**.

- [docs/ESTADO.md](docs/ESTADO.md): qué está comprobado, qué no, y qué falta. Léelo antes de confiar en algo.
- [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md): motores, decisiones y seguridad.
- [docs/COSTES.md](docs/COSTES.md): cuánto puede costar y cómo se limita.

BOOTHS vive aislado en esta carpeta: no comparte código, base de datos ni configuración con Requiem Control.
