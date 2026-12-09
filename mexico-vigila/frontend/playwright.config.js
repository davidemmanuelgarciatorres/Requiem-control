import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, '..');
const py = process.env.MV_PYTHON || path.join(root, 'backend/.venv/bin/python');
const varDir = path.join(here, 'test-results/e2e-var');

// Pruebas de extremo a extremo con datos FICTICIOS: levanta la API real (SQLite temporal) y la interfaz compilada.
export default defineConfig({
  testDir: './e2e',
  timeout: 45_000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:4173', trace: 'off' },
  globalSetup: './e2e/global-setup.js',
  projects: [
    { name: 'android', use: { ...devices['Pixel 7'] } },
    { name: 'escritorio', use: { ...devices['Desktop Chrome'] } },
  ],
  webServer: [
    {
      command: `rm -rf ${varDir} && mkdir -p ${varDir} && cd ${root}/backend && ${py} -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log`,
      url: 'http://127.0.0.1:8000/api/health',
      env: { MV_DB_PATH: `${varDir}/e2e.sqlite3`, MV_STORAGE_DIR: `${varDir}/evidencias`, MV_DEMO_DATA: 'true', MV_ENV: 'development' },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    { command: 'npm run preview', url: 'http://127.0.0.1:4173', reuseExistingServer: false, timeout: 60_000 },
  ],
});
