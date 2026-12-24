# BOOTHS

Asistente personal con carácter propio: conversa, recuerda lo que le pides, organiza proyectos, investiga con fuentes comprobadas y actúa en tu teléfono pidiendo permiso cuando toca. Su cerebro es Gemini Flash-Lite en el nivel gratuito; también admite un modelo local, Claude (de pago) o un modo limitado sin IA.

```
teléfono Android ─┐
navegador (web) ──┼── HTTPS o red privada ──► servidor BOOTHS (tu equipo) ──► Gemini / Ollama / Claude / nada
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

**¿Solo tienes un teléfono?** El servidor también funciona ahí: [docs/SOLO_TELEFONO.md](docs/SOLO_TELEFONO.md).

Para el teléfono, el APK, Gemini, Ollama y las copias: **[docs/INSTALACION.md](docs/INSTALACION.md)**.

- [docs/ESTADO.md](docs/ESTADO.md): qué está comprobado, qué no, y qué falta. Léelo antes de confiar en algo.
- [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md): motores, decisiones y seguridad.
- [docs/COSTES.md](docs/COSTES.md): cuánto puede costar y cómo se limita.

BOOTHS vive aislado en esta carpeta: no comparte código, base de datos ni configuración con Requiem Control.
