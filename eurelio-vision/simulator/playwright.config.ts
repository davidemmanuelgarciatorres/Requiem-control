import { defineConfig } from '@playwright/test'

// Dibuja WebGL por software: las pruebas corren también en servidores sin tarjeta gráfica.
export default defineConfig({
  testDir: 'tests',
  timeout: 45_000,
  workers: 2,
  fullyParallel: true,
  reporter: 'list',
  use: { launchOptions: { args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'] } },
  projects: [
    { name: 'computadora', use: { viewport: { width: 1280, height: 800 } } },
    { name: 'telefono', use: { viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true } },
  ],
})
