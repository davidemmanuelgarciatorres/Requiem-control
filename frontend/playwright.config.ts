import { defineConfig, devices } from '@playwright/test';

/**
 * Pruebas end-to-end: build de producción (vite preview, con proxy /api) + API real
 * (FastAPI) sobre una base de datos PostgreSQL dedicada `requiem_control_e2e`.
 * Requisitos: backend/.venv instalado y la base migrada (ver README).
 * Ejecutar: npm run build && npm run e2e
 */
const E2E_DB = process.env.E2E_DATABASE_URL ?? 'postgresql+psycopg://requiem_app:requiem_app_dev@localhost:5432/requiem_control_e2e';
export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  reporter: [['list']],
  // Cada comprobación espera hasta 10 s (no 5): con dos procesos en paralelo, varias pestañas dibujan el planeta con
  // WebGL por software y se reparten la CPU del contenedor; tras recargar, Configuración llegó a tardar 4.8 s aunque
  // cada petición respondía en milisegundos. Las pruebas revisan el estado, no la velocidad.
  expect: { timeout: 10_000 },
  use: {
    baseURL: 'http://localhost:4173',
    trace: 'off',
    locale: 'es-MX',
    // Idioma del sistema en UTF-8, como en cualquier computadora o teléfono: sin él, Chromium descarta los nombres
    // de archivo con acentos al descargar («Libro sin título.xlsx» → «download»).
    launchOptions: { env: { ...process.env, LANG: 'C.UTF-8', LC_ALL: 'C.UTF-8' } },
  },
  webServer: [
    {
      command: '.venv/bin/uvicorn app.main:app --port 8000',
      cwd: '../backend',
      url: 'http://localhost:8000/api/health',
      reuseExistingServer: false,
      timeout: 60_000,
      // Límite de intentos alto: las pruebas registran muchas cuentas desde la misma IP.
      // Clave de cifrado SOLO para pruebas (habilita 2FA en e2e); no es un secreto real.
      env: { DATABASE_URL: E2E_DB, ENVIRONMENT: 'test', LOGIN_RATE_LIMIT: '10000', CONTACT_RATE_LIMIT: '10000', INTEGRATIONS_ENCRYPTION_KEY: 'T1GyC1Ohd2HcNI2tGWXXOJJ3LB6RfE7IuPkjlHvzFTI=' , PLATFORM_ADMIN_EMAILS: 'ops-e2e@example.com', PAYMENT_TRANSFER_BANK: 'Banco de Prueba', PAYMENT_TRANSFER_HOLDER: 'Titular de Prueba', PAYMENT_TRANSFER_CLABE: '002180000123456789' },
    },
    {
      command: 'npm run preview',
      url: 'http://localhost:4173',
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
});
