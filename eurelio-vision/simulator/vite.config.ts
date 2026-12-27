import { copyFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import { viteSingleFile } from 'vite-plugin-singlefile'

// Un solo index.html con todo adentro (modelo, fuentes y núcleo): se abre con doble clic, sin servidor ni internet.
export default defineConfig({
  base: './',
  plugins: [
    viteSingleFile(),
    {
      // Copia lista para usar, junto a exports/: quien solo tiene un teléfono no necesita Node.
      name: 'pagina-lista',
      closeBundle: () => copyFileSync(resolve(import.meta.dirname, 'dist/index.html'), resolve(import.meta.dirname, '../simulador.html')),
    },
  ],
  assetsInclude: ['**/*.glb'],
  build: { assetsInlineLimit: 100_000_000, chunkSizeWarningLimit: 6000 },
  server: { fs: { allow: ['..'] } },
})
